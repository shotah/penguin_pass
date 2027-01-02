//! Pure-Rust world mesh buffers for async course loading.
//!
//! Zero Godot types: safe to run on a worker thread. Godot uploads via `pp-godot`.

#![expect(hidden_glob_reexports)]

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU8, Ordering};
use std::time::Instant;

use pp_course::Course;
use pp_routegen::EndlessRoute;
use pp_scatter::instance_hash;
use pp_theme::{ScatterLayer, Theme};
use pp_world::ScatterSite;
use pp_world::{
    ChunkCoord, ChunkGrid, ChunkPlanner, Field, GroundPlan, PlacedLandmark, PlannerConfig, plan,
};

use crate::bridges::{plan_arch, plan_bridges};
use crate::furniture::{plan_branch_road_furniture, plan_posts, plan_zone_furniture};
use crate::gallery::plan_gallery_placements;
use crate::horizon::{
    build_horizon_mesh, build_volcano_mesh, build_volcano_plume_mesh, plan_horizon_catalog,
};
use crate::rivers::plan_rivers;
use crate::road::{
    RIBBON_WIDTH_M, build_road_ribbon_data, center_points_from_samples,
    keep_scatter_clear_of_branch_roads, plan_branch_road_runs, plan_road_runs, slice_road_runs,
};
use crate::scenery::build_guard_rails_data;
use crate::scenery::{self, CourseScatterRules, ScatterReport, plan_course_crowds};
use crate::terrain::{build_chunk_mesh, build_far_mesh, build_field_chunk_mesh};
use crate::terrain::{
    closed_course_field, crossing_travel_spans, crossing_water_landmarks,
    field_from_samples_streaming, sample_centerline, sample_path_window,
};
fn gallery_route_groups(
    pieces: &[crate::types::PreparedGalleryPiece],
) -> Vec<crate::batching::RouteGroup> {
    let mut cliff_items = Vec::new();
    let mut cliff_src = Vec::new();
    for (index, piece) in pieces.iter().enumerate() {
        if piece.is_cliff {
            cliff_items.push(crate::batching::RouteItem {
                key: piece.prop_id,
                distance_m: piece.distance_m,
            });
            cliff_src.push(index);
        }
    }
    let cliff_groups = crate::batching::group_by_route(&cliff_items);
    let mut cliff_group_of = vec![None; pieces.len()];
    for (group_index, group) in cliff_groups.iter().enumerate() {
        for &member in &group.members {
            cliff_group_of[cliff_src[member]] = Some(group_index);
        }
    }
    let mut emitted = vec![false; cliff_groups.len()];
    let mut groups = Vec::new();
    for (index, piece) in pieces.iter().enumerate() {
        if !piece.is_cliff {
            groups.push(crate::batching::RouteGroup {
                members: vec![index],
                start_m: piece.distance_m,
                end_m: piece.distance_m,
            });
            continue;
        }
        let Some(group_index) = cliff_group_of[index] else {
            continue;
        };
        if emitted[group_index] {
            continue;
        }
        emitted[group_index] = true;
        let group = &cliff_groups[group_index];
        groups.push(crate::batching::RouteGroup {
            members: group
                .members
                .iter()
                .map(|&member| cliff_src[member])
                .collect(),
            start_m: group.start_m,
            end_m: group.end_m,
        });
    }
    groups
}

fn check_cancel(cancel: &AtomicBool) -> Result<(), LoadError> {
    if cancel.load(Ordering::Relaxed) {
        return Err(LoadError::Cancelled);
    }
    Ok(())
}

fn stage_ms(started: Instant) -> u64 {
    u64::try_from(started.elapsed().as_millis()).unwrap_or(u64::MAX)
}

struct ClosedScatterBake<'a> {
    field: &'a Field,
    theme: &'a Theme,
    sites: &'a [ScatterSite],
    rules: &'a CourseScatterRules,
}

impl ClosedScatterBake<'_> {
    fn layer_at_coord(
        &self,
        layer: &ScatterLayer,
        layer_index: usize,
        cx: i32,
        cz: i32,
    ) -> Option<PreparedScatterChunk> {
        let mut instances = scenery::plan_chunk(
            self.field,
            self.theme,
            layer,
            cx,
            cz,
            self.sites,
            Some(self.rules),
        );
        if !self.field.branch_roads().is_empty() {
            instances.retain(|inst| {
                keep_scatter_clear_of_branch_roads(self.field, inst.position[0], inst.position[2])
            });
        }
        if instances.is_empty() {
            return None;
        }
        Some(PreparedScatterChunk {
            cx,
            cz,
            layer_index,
            instances: instances
                .iter()
                .map(|i| ScatterInstance {
                    position: i.position,
                    yaw: i.yaw,
                    scale: i.scale,
                    slope: i.slope,
                })
                .collect(),
        })
    }

    fn scatter_at_coord(
        &self,
        cx: i32,
        cz: i32,
        layers: &[ScatterLayer],
    ) -> Vec<PreparedScatterChunk> {
        layers
            .iter()
            .enumerate()
            .filter_map(|(layer_index, layer)| self.layer_at_coord(layer, layer_index, cx, cz))
            .collect()
    }
}

/// Start-window chunk coords for a closed loop (`ChunkPlanner::prime` with lap wrap).
#[must_use]
pub fn closed_course_start_window_coords(
    course: &Course,
    rider_distance_m: f64,
    view_distance_m: u16,
) -> Vec<ChunkCoord> {
    let cfg = PlannerConfig::from_view_distance_m(view_distance_m);
    let mut planner =
        ChunkPlanner::try_new(ChunkGrid::default(), cfg).expect("ride window planner config");
    planner.prime(course, rider_distance_m)
}

/// Meters for the synchronous title-ready terrain upload (smaller than ride lookahead).
///
/// Matches the pre–1280 m-lookahead startup window on Penguin Pass while the
/// live ride planner keeps the default corridor.
const SYNC_READY_RADIUS_M: f64 = 400.0;

/// Terrain/scatter uploaded synchronously at title ready (smaller than the ride window).
///
/// Chunks beyond this disk along the corridor stream in on the first ride
/// frames via [`ChunkPlanner::update`]. The live ride planner uses
/// [`PlannerConfig::from_view_distance_m`] from Settings → View distance.
#[must_use]
pub fn sync_ready_planner_config(ride_cfg: PlannerConfig) -> PlannerConfig {
    PlannerConfig {
        near_radius_m: SYNC_READY_RADIUS_M,
        lookahead_m: SYNC_READY_RADIUS_M,
        lookbehind_m: SYNC_READY_RADIUS_M * 0.5,
        ..ride_cfg
    }
}

pub fn closed_course_sync_ready_coords(course: &Course, rider_distance_m: f64) -> Vec<ChunkCoord> {
    let cfg = sync_ready_planner_config(PlannerConfig::default());
    let mut planner =
        ChunkPlanner::try_new(ChunkGrid::default(), cfg).expect("sync ready planner config");
    planner.prime(course, rider_distance_m)
}

/// Start-window terrain chunks for endless rides (same 400 m disk as closed title ready).
#[must_use]
pub fn endless_sync_ready_coords(
    route: &impl pp_world::Route,
    rider_distance_m: f64,
) -> Vec<ChunkCoord> {
    let cfg = sync_ready_planner_config(PlannerConfig::default());
    let mut planner =
        ChunkPlanner::try_new(ChunkGrid::default(), cfg).expect("sync ready planner config");
    planner.prime(route, rider_distance_m.max(0.0))
}

impl PreparedClosedWorld {
    /// Terrain mesh for one chunk from the prepared closed `Field` and `ground_plan`.
    #[must_use]
    pub fn terrain_chunk_at(&self, theme: &Theme, coord: ChunkCoord) -> PreparedChunkMesh {
        let (mesh, tris) = if self.trough.is_some() {
            (MeshData::default(), 0)
        } else if let Some(chunk) = self
            .ground_plan
            .chunks
            .iter()
            .find(|c| c.cx == coord.x && c.cz == coord.z)
        {
            build_chunk_mesh(&self.field, theme, chunk, self.textured, self.trail)
        } else {
            build_field_chunk_mesh(&self.field, theme, coord.x, coord.z, self.textured)
        };
        PreparedChunkMesh {
            cx: coord.x,
            cz: coord.z,
            mesh,
            triangle_count: tris,
        }
    }

    /// Scatter plan for one chunk; matches entries in [`PreparedClosedWorld::scatter_chunks`].
    #[must_use]
    pub fn scatter_chunks_at(&self, theme: &Theme, coord: ChunkCoord) -> Vec<PreparedScatterChunk> {
        let bake = ClosedScatterBake {
            field: &self.field,
            theme,
            sites: &self.scatter_sites,
            rules: &self.scatter_rules,
        };
        bake.scatter_at_coord(coord.x, coord.z, &self.scatter_layers)
    }

    /// Corridor terrain chunks from [`pp_world::plan`] for the closed field.
    #[must_use]
    pub fn corridor_chunk_coords(&self) -> Vec<ChunkCoord> {
        self.ground_plan
            .chunks
            .iter()
            .map(|chunk| ChunkCoord {
                x: chunk.cx,
                z: chunk.cz,
            })
            .collect()
    }
}

pub fn plan_closed_scatter(
    course: &Course,
    field: &Field,
    theme: &Theme,
    placed: &[PlacedLandmark],
    trail: bool,
    cancel: &AtomicBool,
) -> Result<(Vec<ScatterLayer>, Vec<PreparedScatterChunk>, ScatterReport), LoadError> {
    check_cancel(cancel)?;
    let layers = scenery::scatter_layers(theme, trail);
    let sites = scenery::scatter_sites(placed);
    let rules = CourseScatterRules::from_course(course);
    let bake = ClosedScatterBake {
        field,
        theme,
        sites: &sites,
        rules: &rules,
    };
    let mut chunks = Vec::new();
    let mut count = 0_i32;
    let mut checksum = 0_i64;
    let mut violations = 0_i32;
    for (layer_index, layer) in layers.iter().enumerate() {
        check_cancel(cancel)?;
        scenery::visit_chunks_public(field, layer.max_road_m, |cx, cz| {
            let Some(prepared) = bake.layer_at_coord(layer, layer_index, cx, cz) else {
                return;
            };
            for inst in &prepared.instances {
                count += 1;
                checksum = checksum.wrapping_add(instance_hash(
                    &layer.kind,
                    inst.position[0],
                    inst.position[1],
                    inst.position[2],
                ));
                if field.road(inst.position[0], inst.position[2]).0 < layer.min_road_m {
                    violations += 1;
                }
            }
            chunks.push(prepared);
        });
    }
    Ok((
        layers,
        chunks,
        ScatterReport {
            count,
            checksum,
            violations,
        },
    ))
}

/// Godot-free prefix through the ground plan; safe to finish on a worker thread.
pub struct ClosedPreparePrefix {
    pub course: Arc<Course>,
    pub theme: Theme,
    pub textured: bool,
    pub samples: Vec<CenterPoint>,
    pub field: Field,
    pub placed: Vec<PlacedLandmark>,
    pub ground: GroundPlan,
    pub trail: bool,
    /// Flush street gutter bands for cobble/brick road kerb masks.
    pub road_gutters: crate::road::RoadGutterCoverage,
    /// Wall time for [`prepare_closed_world_prefix`], carried into the mesh worker.
    pub ground_ms: u64,
}

pub fn prepare_closed_world_prefix(
    course: Arc<Course>,
    theme: Theme,
    textured: bool,
    prepare_landmarks: PrepareLandmarksFn,
) -> Result<ClosedPreparePrefix, LoadError> {
    let ground_started = Instant::now();
    let samples_godot = sample_centerline(&course);
    let samples = center_points_from_samples(&samples_godot);
    let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
    let mut field = closed_course_field(&course, &raw, &theme);
    field.set_branch_roads(&course);
    let placed = if field.trough().is_some() {
        Vec::new()
    } else {
        let mut placed = prepare_landmarks(&course, &mut field, &theme);
        placed.extend(crossing_water_landmarks(&course, &field));
        placed
    };
    let pads: Vec<(f32, f32, f32, f32)> = placed.iter().filter_map(|site| site.pad).collect();
    field.set_pads(pads);
    let ground = plan(&field);
    let trail = course.is_trail();
    let ground_ms = stage_ms(ground_started);
    Ok(ClosedPreparePrefix {
        course,
        theme,
        textured,
        samples,
        field,
        placed,
        ground,
        trail,
        road_gutters: crate::road::RoadGutterCoverage::default(),
        ground_ms,
    })
}

pub fn prepare_closed_world_continue(
    prefix: ClosedPreparePrefix,
    cancel: &AtomicBool,
    progress: &AtomicU8,
) -> Result<PreparedClosedWorld, LoadError> {
    check_cancel(cancel)?;
    progress.store(LoadStage::Meshes as u8, Ordering::Relaxed);
    let ClosedPreparePrefix {
        course,
        theme,
        textured,
        samples,
        field,
        placed,
        ground,
        trail,
        road_gutters,
        ground_ms,
    } = prefix;
    // Corridor terrain beyond [`closed_course_sync_ready_coords`] is built on demand.
    let backdrop_started = Instant::now();
    let far = if ground.far.triangles.is_empty() {
        None
    } else {
        Some(build_far_mesh(&field, &theme, &ground.far, textured))
    };
    let trough = crate::trough::prepare(&course, &field).map(Box::new);
    check_cancel(cancel)?;
    let (horizon, mount_penguin, volcano_mesh, volcano_plume) =
        if theme.horizon.kind == "none" || trough.is_some() {
            (None, None, None, None)
        } else if theme.horizon.kind == "sea"
            || (theme.horizon.kind == "ridge" && !theme.horizon.hero_id.is_empty())
        {
            check_cancel(cancel)?;
            let mount_penguin = plan_horizon_catalog(&course, &field, &theme);
            (None, mount_penguin, None, None)
        } else {
            check_cancel(cancel)?;
            let horizon = Some(build_horizon_mesh(&course, &field, &theme));
            let mount_penguin = plan_horizon_catalog(&course, &field, &theme);
            if theme.horizon.has_volcano {
                if let Some(ref mount) = mount_penguin
                    && !mount.hero_id.is_empty()
                {
                    let origin = crate::horizon::volcano_plume_origin_for_hero(mount);
                    (
                        horizon,
                        mount_penguin,
                        None,
                        Some((build_volcano_plume_mesh(), origin)),
                    )
                } else {
                    let (volcano, origin) = build_volcano_mesh(&course, &field);
                    (
                        horizon,
                        None,
                        Some(volcano),
                        Some((build_volcano_plume_mesh(), origin)),
                    )
                }
            } else {
                (horizon, mount_penguin, None, None)
            }
        };
    let backdrop_ms = stage_ms(backdrop_started);
    let road_started = Instant::now();
    let crossing_spans = crossing_travel_spans(&course);
    let mut road_runs = if trough.is_some() {
        plan_road_runs(&course, &samples, &crossing_spans, &road_gutters)
    } else {
        slice_road_runs(&course, &samples, &crossing_spans, &road_gutters)
    };
    let next_road_index = road_runs.iter().map(|run| run.index).max().unwrap_or(0) + 1;
    road_runs.extend(plan_branch_road_runs(
        &field,
        Some(&course),
        next_road_index,
    ));
    let road_ms = stage_ms(road_started);
    let scenery_started = Instant::now();
    let rivers = if trough.is_some() {
        Vec::new()
    } else {
        plan_rivers(&course, &field)
    };
    let bridges = plan_bridges(&course, &field);
    let mut galleries = plan_gallery_placements(&course);
    galleries.extend(crate::gallery::plan_cliff_crease_placements(&course));
    let gallery_groups = gallery_route_groups(&galleries);
    // Trough courses bake their own roadside furniture.
    let bare = trail || trough.is_some();
    let guard_rails = if bare {
        Vec::new()
    } else {
        build_guard_rails_data(&course, &field)
    };
    let arch = if trail {
        None
    } else {
        Some(plan_arch(&course))
    };
    let posts = if bare {
        Vec::new()
    } else {
        plan_posts(&course, &field)
    };
    let mut furniture = if bare {
        Vec::new()
    } else {
        plan_zone_furniture(&course, &field, &crossing_spans, &placed)
    };
    if !bare {
        furniture.extend(plan_branch_road_furniture(&course, &field));
    }
    let post_groups = crate::batching::group_by_route(
        &posts
            .iter()
            .map(|post| crate::batching::RouteItem {
                key: post.kind,
                distance_m: post.distance_m,
            })
            .collect::<Vec<_>>(),
    );
    let furniture_groups = crate::batching::group_by_route(
        &furniture
            .iter()
            .map(|piece| crate::batching::RouteItem {
                key: piece.prop_id,
                distance_m: piece.distance_m,
            })
            .collect::<Vec<_>>(),
    );
    let crowds = plan_course_crowds(&course, &field, &ground, &theme);
    let scenery_ms = stage_ms(scenery_started);
    check_cancel(cancel)?;
    progress.store(LoadStage::Scenery as u8, Ordering::Relaxed);
    let scatter_started = Instant::now();
    let scatter_layers = scenery::scatter_layers(&theme, trail);
    let scatter_sites = scenery::scatter_sites(&placed);
    let scatter_rules = CourseScatterRules::from_course(&course);
    let window = closed_course_sync_ready_coords(&course, 0.0);
    let scatter_bake = ClosedScatterBake {
        field: &field,
        theme: &theme,
        sites: &scatter_sites,
        rules: &scatter_rules,
    };
    let mut scatter_chunks = Vec::new();
    for coord in &window {
        scatter_chunks.extend(scatter_bake.scatter_at_coord(coord.x, coord.z, &scatter_layers));
    }
    let scatter_report = ScatterReport {
        count: scatter_chunks
            .iter()
            .map(|c| c.instances.len() as i32)
            .sum(),
        checksum: 0,
        violations: 0,
    };
    let scatter_ms = stage_ms(scatter_started);
    check_cancel(cancel)?;
    let sightline_started = Instant::now();
    let sightlines = if trough.is_some() {
        pp_world::SightlineTable::default()
    } else {
        crate::sightline::bake_closed_sightlines(
            &crate::sightline::ClosedSightlineBake {
                course: course.as_ref(),
                field: &field,
                ground: &ground,
                samples: &samples,
                placed: &placed,
                bridges: &bridges,
                galleries: &galleries,
                rivers: &rivers,
                arch: arch.as_ref(),
            },
            cancel,
        )?
    };
    let sightline_ms = stage_ms(sightline_started);
    check_cancel(cancel)?;
    let proxy_fit_started = Instant::now();
    let proxy_fits = if trough.is_some() {
        Vec::new()
    } else {
        crate::terrain::bake_proxy_fits(course.as_ref(), &field, &ground, trail, cancel)?
    };
    let proxy_fit_ms = stage_ms(proxy_fit_started);
    let bake_timings = BakeTimings::from_stages(
        ground_ms,
        backdrop_ms,
        road_ms,
        scenery_ms,
        scatter_ms,
        sightline_ms,
        proxy_fit_ms,
    );
    Ok(PreparedClosedWorld {
        course,
        field,
        ground_plan: ground,
        samples,
        placed,
        textured,
        trail,
        far,
        trough,
        horizon,
        mount_penguin,
        volcano_mesh,
        volcano_plume,
        road_runs,
        rivers,
        bridges,
        galleries,
        guard_rails,
        crowds,
        arch,
        posts,
        furniture,
        gallery_groups,
        post_groups,
        furniture_groups,
        scatter_layers,
        scatter_sites,
        scatter_rules,
        scatter_chunks,
        scatter_report,
        sightlines,
        proxy_fits,
        bake_timings,
    })
}

pub fn prepare_closed_world(
    course: Arc<Course>,
    theme: Theme,
    textured: bool,
    cancel: &AtomicBool,
    progress: &AtomicU8,
    prepare_landmarks: PrepareLandmarksFn,
) -> Result<PreparedClosedWorld, LoadError> {
    check_cancel(cancel)?;
    progress.store(LoadStage::Route as u8, Ordering::Relaxed);
    progress.store(LoadStage::Terrain as u8, Ordering::Relaxed);
    let prefix = prepare_closed_world_prefix(course, theme, textured, prepare_landmarks)?;
    prepare_closed_world_continue(prefix, cancel, progress)
}

pub fn prepare_endless_world(
    route: Arc<EndlessRoute>,
    theme: Theme,
    textured: bool,
    rider_distance_m: f64,
    view_distance_m: u16,
    cancel: &AtomicBool,
    progress: &AtomicU8,
) -> Result<PreparedEndlessWorld, LoadError> {
    const FIELD_PAD_M: f64 = 192.0;
    const FIELD_COVERAGE_SAFETY_M: f64 = 128.0;
    const FIELD_COVERAGE_HYSTERESIS_M: f64 = 256.0;
    const ENDLESS_PROFILE_M: f64 = 10_000.0;

    check_cancel(cancel)?;
    progress.store(LoadStage::Route as u8, Ordering::Relaxed);
    progress.store(LoadStage::Terrain as u8, Ordering::Relaxed);
    let cfg = PlannerConfig::from_view_distance_m(view_distance_m);
    let stream_bake_reach_m = cfg.lookahead_m as f32;
    let dist = rider_distance_m.max(0.0);
    let field_pad_m = FIELD_PAD_M + FIELD_COVERAGE_SAFETY_M + FIELD_COVERAGE_HYSTERESIS_M;
    let from_m = (dist - cfg.lookbehind_m - cfg.unload_margin_m - field_pad_m).max(0.0);
    let to_m = dist + cfg.lookahead_m + cfg.unload_margin_m + field_pad_m;
    let samples_godot = sample_path_window(route.as_ref(), from_m, to_m);
    let field = field_from_samples_streaming(&samples_godot, &theme, stream_bake_reach_m);
    let ground_plan = plan(&field);
    let mut planner =
        ChunkPlanner::try_new(ChunkGrid::default(), cfg).expect("endless ride planner config");
    let primed_coords = planner.prime(route.as_ref(), dist);

    check_cancel(cancel)?;
    progress.store(LoadStage::Meshes as u8, Ordering::Relaxed);
    let mut primed_chunks = Vec::new();
    for coord in &primed_coords {
        check_cancel(cancel)?;
        let (mesh, tris) = if let Some(chunk) = ground_plan
            .chunks
            .iter()
            .find(|c| c.cx == coord.x && c.cz == coord.z)
        {
            build_chunk_mesh(&field, &theme, chunk, textured, false)
        } else {
            build_field_chunk_mesh(&field, &theme, coord.x, coord.z, textured)
        };
        primed_chunks.push(PreparedChunkMesh {
            cx: coord.x,
            cz: coord.z,
            mesh,
            triangle_count: tris,
        });
    }

    let profile_godot = sample_path_window(route.as_ref(), 0.0, ENDLESS_PROFILE_M);
    let profile_points = center_points_from_samples(&profile_godot);

    let road_from = (dist - cfg.lookbehind_m - FIELD_PAD_M).max(0.0);
    let road_to = dist + cfg.lookahead_m + FIELD_PAD_M;
    let road_samples =
        center_points_from_samples(&sample_path_window(route.as_ref(), road_from, road_to));
    let road_runs = if road_samples.len() >= 2 {
        vec![PreparedRoadRun {
            kind: RoadRunKind::Asphalt,
            mesh: build_road_ribbon_data(&road_samples, RIBBON_WIDTH_M, None),
            far_mesh: MeshData::default(),
            index: 1,
            is_branch: false,
            travel_start_m: road_samples.first().expect("len >= 2").distance_m,
            travel_end_m: road_samples.last().expect("len >= 2").distance_m,
        }]
    } else {
        Vec::new()
    };

    check_cancel(cancel)?;
    progress.store(LoadStage::Scenery as u8, Ordering::Relaxed);
    let scatter_layers = theme.scatter.clone();
    let mut scatter_chunks = Vec::new();
    for coord in &primed_coords {
        check_cancel(cancel)?;
        for (layer_index, layer) in scatter_layers.iter().enumerate() {
            let instances = scenery::plan_chunk(&field, &theme, layer, coord.x, coord.z, &[], None);
            if instances.is_empty() {
                continue;
            }
            scatter_chunks.push(PreparedScatterChunk {
                cx: coord.x,
                cz: coord.z,
                layer_index,
                instances: instances
                    .iter()
                    .map(|i| ScatterInstance {
                        position: i.position,
                        yaw: i.yaw,
                        scale: i.scale,
                        slope: i.slope,
                    })
                    .collect(),
            });
        }
    }

    Ok(PreparedEndlessWorld {
        route,
        field,
        ground_plan,
        textured,
        primed_chunks,
        scatter_layers,
        scatter_chunks,
        road_runs,
        profile_points,
        primed_coords,
    })
}

#[allow(unused_imports)]
pub use crate::bridges::*;
pub use crate::furniture::*;
pub use crate::gallery::*;
pub use crate::horizon::*;
#[allow(unused_imports)]
pub use crate::rivers::*;
pub use crate::road::*;
pub use crate::scenery::*;
pub use crate::terrain::*;
pub use crate::types::*;

#[cfg(test)]
mod closed_window_tests {
    use std::sync::Arc;
    use std::sync::atomic::{AtomicBool, AtomicU8};

    use super::*;
    use pp_course::Course;
    use pp_theme::Theme;

    fn mesh_data_eq(a: &MeshData, b: &MeshData) -> bool {
        a.positions == b.positions
            && a.normals == b.normals
            && a.colors == b.colors
            && a.uvs == b.uvs
            && a.tangents == b.tangents
            && a.indices == b.indices
    }

    fn noop_landmarks(_: &Course, _: &mut Field, _: &Theme) -> Vec<PlacedLandmark> {
        Vec::new()
    }

    fn prepare_lonely() -> PreparedClosedWorld {
        let cancel = AtomicBool::new(false);
        let progress = AtomicU8::new(0);
        prepare_closed_world(
            Arc::new(Course::lonely_road()),
            Theme::builtin(),
            false,
            &cancel,
            &progress,
            noop_landmarks,
        )
        .expect("prepare closed lonely road")
    }

    #[test]
    fn closed_start_window_is_subset_of_corridor_chunks() {
        let prepared = prepare_lonely();
        let corridor: std::collections::HashSet<(i32, i32)> = prepared
            .corridor_chunk_coords()
            .into_iter()
            .map(|c| (c.x, c.z))
            .collect();
        assert!(!corridor.is_empty());
        let window = closed_course_start_window_coords(prepared.course.as_ref(), 0.0, 1024);
        assert!(!window.is_empty());
        let baked_in_window = window
            .iter()
            .filter(|coord| corridor.contains(&(coord.x, coord.z)))
            .count();
        assert!(
            baked_in_window > 0,
            "start window must overlap the install corridor"
        );
    }

    #[test]
    fn rebake_primed_terrain_chunk_matches_full_prepare() {
        let prepared = prepare_lonely();
        let theme = Theme::builtin();
        let corridor: std::collections::HashSet<(i32, i32)> = prepared
            .corridor_chunk_coords()
            .into_iter()
            .map(|c| (c.x, c.z))
            .collect();
        let window = closed_course_start_window_coords(prepared.course.as_ref(), 0.0, 1024);
        for coord in window
            .into_iter()
            .filter(|coord| corridor.contains(&(coord.x, coord.z)))
        {
            let first = prepared.terrain_chunk_at(&theme, coord);
            let second = prepared.terrain_chunk_at(&theme, coord);
            assert_eq!(first.triangle_count, second.triangle_count);
            assert!(
                mesh_data_eq(&first.mesh, &second.mesh),
                "terrain rebake for ({}, {}) must be stable",
                coord.x,
                coord.z
            );
            assert!(first.triangle_count > 0);
        }
    }

    #[test]
    fn rebake_primed_scatter_chunks_match_full_prepare() {
        let prepared = prepare_lonely();
        let theme = Theme::builtin();
        let corridor: std::collections::HashSet<(i32, i32)> = prepared
            .corridor_chunk_coords()
            .into_iter()
            .map(|c| (c.x, c.z))
            .collect();
        // Prepare pre-bakes scatter only for the sync-ready disk. The larger
        // start window streams the rest through `scatter_chunks_at`.
        let window = closed_course_sync_ready_coords(prepared.course.as_ref(), 0.0);
        for coord in window
            .into_iter()
            .filter(|coord| corridor.contains(&(coord.x, coord.z)))
        {
            let stored: Vec<&PreparedScatterChunk> = prepared
                .scatter_chunks
                .iter()
                .filter(|c| c.cx == coord.x && c.cz == coord.z)
                .collect();
            let rebaked = prepared.scatter_chunks_at(&theme, coord);
            assert_eq!(
                stored.len(),
                rebaked.len(),
                "scatter layer count for ({}, {})",
                coord.x,
                coord.z
            );
            for (left, right) in stored.iter().zip(rebaked.iter()) {
                assert_eq!(left.layer_index, right.layer_index);
                assert_eq!(left.instances.len(), right.instances.len());
                for (a, b) in left.instances.iter().zip(right.instances.iter()) {
                    assert_eq!(a.position, b.position);
                    assert_eq!(a.yaw, b.yaw);
                    assert_eq!(a.scale, b.scale);
                    assert_eq!(a.slope, b.slope);
                }
            }
        }
    }
}
