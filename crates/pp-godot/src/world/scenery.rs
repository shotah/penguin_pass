//! Scatter, guard rails, posts, and the start arch.
//!
//! Scatter is planned per chunk from the theme seed. Two runs with the same
//! course and theme produce the same instances. Road courses keep props
//! outside 5 m of the centreline. A trail also grows grass tufts on the
//! shoulders, from just outside the tyre line.

use std::collections::HashMap;

use godot::classes::base_material_3d::Flags;
use godot::classes::geometry_instance_3d::{ShadowCastingSetting, VisibilityRangeFadeMode};
use godot::classes::mesh::PrimitiveType;
use godot::classes::multi_mesh::TransformFormat;
use godot::classes::{ArrayMesh, MultiMesh, MultiMeshInstance3D, StandardMaterial3D, SurfaceTool};
use godot::obj::Gd;
use godot::prelude::*;
use pp_course::{Course, ZoneEnclosure};
use pp_view::scatter::{
    ScatterEnclosure, VISTA_DEFAULT_RADIUS_M, VISTA_MIN_ELEVATION_M, VISTA_MIN_TURN_RAD,
    VistaWindow, ZoneScatterRule, keeps_vista_open, keeps_zone_scatter,
};
use pp_world::{PlacedLandmark, ScatterSite, keeps_scatter};

use crate::assets::{Catalog, ScatterProp};
use crate::theme::{ScatterLayer, Theme};
use crate::world::terrain::Field;

const ZONE_CELL_M: f32 = 128.0;
const ZONE_MAX_RANGE_M: f32 = 135.0;

/// Precomputed outside-of-bend vista windows and authored zone scatter rules for a course.
#[derive(Clone, Copy, Debug)]
struct GalleryScatterDot {
    x: f32,
    z: f32,
}

#[derive(Clone, Debug, Default)]
pub struct CourseScatterRules {
    vistas: Vec<VistaWindow>,
    zone_samples: Vec<ZoneScatterRule>,
    zone_cells: HashMap<(i32, i32), Vec<usize>>,
    gallery_dots: Vec<GalleryScatterDot>,
}

impl CourseScatterRules {
    /// Extract deterministic vista windows and zone scatter samples from `course`.
    #[must_use]
    pub fn from_course(course: &Course) -> Self {
        let vistas = vista_windows_for_course(course);
        let mut zone_samples = Vec::new();
        let mut zone_cells: HashMap<(i32, i32), Vec<usize>> = HashMap::new();
        let length = course.length_m();
        if length > 0.0 && !course.zones().is_empty() {
            let step = 16.0_f64;
            let mut d = 0.0;
            while d < length {
                if let Some(zone) = course.zone_at(d) {
                    let pos = course.position_at(d);
                    let tangent = course.tangent_at(d);
                    let mut right_x = -tangent[2];
                    let mut right_z = tangent[0];
                    let span = right_x.hypot(right_z);
                    if span > 1.0e-4 {
                        right_x /= span;
                        right_z /= span;
                    } else {
                        right_x = 1.0;
                        right_z = 0.0;
                    }
                    let idx = zone_samples.len();
                    let sample = ZoneScatterRule {
                        x: pos[0],
                        z: pos[2],
                        right_x,
                        right_z,
                        enclosure: to_scatter_enclosure(zone.enclosure),
                        scatter_density: zone.scatter_density,
                    };
                    let key = (zone_cell_of(sample.x), zone_cell_of(sample.z));
                    zone_cells.entry(key).or_default().push(idx);
                    zone_samples.push(sample);
                }
                d += step;
            }
        }
        let mut gallery_dots = Vec::new();
        for gallery in course.galleries() {
            let mut d = gallery.start_m - 6.0;
            let end = gallery.start_m + gallery.length_m + 6.0;
            while d <= end {
                let pos = course.position_at(d);
                gallery_dots.push(GalleryScatterDot {
                    x: pos[0],
                    z: pos[2],
                });
                d += 4.0;
            }
        }
        Self {
            vistas,
            zone_samples,
            zone_cells,
            gallery_dots,
        }
    }

    fn vistas_for_chunk(&self, cx: i32, cz: i32) -> Vec<VistaWindow> {
        if self.vistas.is_empty() {
            return Vec::new();
        }
        let center_x = (cx as f32 + 0.5) * CHUNK_M;
        let center_z = (cz as f32 + 0.5) * CHUNK_M;
        // Half-diagonal of a 128 m chunk is ~90.5 m.
        let chunk_pad = CHUNK_M * 0.75;
        self.vistas
            .iter()
            .copied()
            .filter(|vista| {
                let limit = vista.radius_m + chunk_pad;
                let dx = vista.x - center_x;
                let dz = vista.z - center_z;
                dx * dx + dz * dz <= limit * limit
            })
            .collect()
    }

    fn zone_at_world(&self, x: f32, z: f32) -> Option<(f32, ScatterEnclosure, f32)> {
        if self.zone_samples.is_empty() {
            return None;
        }
        let gx = zone_cell_of(x);
        let gz = zone_cell_of(z);
        let mut best_dist2 = ZONE_MAX_RANGE_M * ZONE_MAX_RANGE_M;
        let mut best: Option<&ZoneScatterRule> = None;
        for ox in -1..=1 {
            for oz in -1..=1 {
                let Some(indices) = self.zone_cells.get(&(gx + ox, gz + oz)) else {
                    continue;
                };
                for &idx in indices {
                    let sample = &self.zone_samples[idx];
                    let dx = x - sample.x;
                    let dz = z - sample.z;
                    let d2 = dx * dx + dz * dz;
                    if d2 < best_dist2 {
                        best_dist2 = d2;
                        best = Some(sample);
                    }
                }
            }
        }
        let sample = best?;
        let side_signed_m = (x - sample.x) * sample.right_x + (z - sample.z) * sample.right_z;
        Some((side_signed_m, sample.enclosure, sample.scatter_density))
    }

    fn has_zones(&self) -> bool {
        !self.zone_samples.is_empty()
    }

    fn keeps(&self, kind: &str, x: f32, z: f32, chunk_vistas: &[VistaWindow]) -> bool {
        if !self.gallery_dots.is_empty()
            && (kind == "tree"
                || kind == "rock"
                || kind == "bush"
                || kind == "post"
                || kind == "clutter")
        {
            let limit_sq = 11.0_f32 * 11.0_f32;
            for dot in &self.gallery_dots {
                let dx = x - dot.x;
                let dz = z - dot.z;
                if dx * dx + dz * dz <= limit_sq {
                    return false;
                }
            }
        }
        if !self.zone_samples.is_empty()
            && let Some((side_signed_m, enclosure, scatter_density)) = self.zone_at_world(x, z)
        {
            if !keeps_zone_scatter(kind, x, z, side_signed_m, enclosure, scatter_density) {
                return false;
            }
            if enclosure == ScatterEnclosure::ForestTunnel {
                return true;
            }
        }
        if chunk_vistas.is_empty() {
            return true;
        }
        keeps_vista_open(kind, x, z, chunk_vistas)
    }
}

fn zone_cell_of(coord: f32) -> i32 {
    (coord / ZONE_CELL_M).floor() as i32
}

fn to_scatter_enclosure(enclosure: ZoneEnclosure) -> ScatterEnclosure {
    match enclosure {
        ZoneEnclosure::Open => ScatterEnclosure::Open,
        ZoneEnclosure::ForestTunnel => ScatterEnclosure::ForestTunnel,
        ZoneEnclosure::CanyonCut => ScatterEnclosure::CanyonCut,
        ZoneEnclosure::OpenLeft => ScatterEnclosure::OpenLeft,
        ZoneEnclosure::OpenRight => ScatterEnclosure::OpenRight,
        ZoneEnclosure::VillageLane => ScatterEnclosure::VillageLane,
    }
}

fn vista_windows_for_course(course: &Course) -> Vec<VistaWindow> {
    let length = course.length_m();
    if length < 120.0 {
        return Vec::new();
    }
    let closed = course.is_closed();
    let step = 20.0_f64;
    let half_window = 50.0_f64;
    let min_gap_m = 35.0_f64;
    let mut vistas = Vec::new();
    let mut last_d = -min_gap_m;
    let mut d = 0.0;
    while d < length {
        if course.elevation_at(d) >= VISTA_MIN_ELEVATION_M && d - last_d >= min_gap_m {
            let d_before = if closed {
                (d - half_window).rem_euclid(length)
            } else {
                (d - half_window).max(0.0)
            };
            let d_after = if closed {
                (d + half_window).rem_euclid(length)
            } else {
                (d + half_window).min(length)
            };
            let before = course.tangent_at(d_before);
            let after = course.tangent_at(d_after);
            let cross = before[0] * after[2] - before[2] * after[0];
            let dot = before[0] * after[0] + before[2] * after[2];
            let turn = cross.atan2(dot);
            if turn.abs() >= VISTA_MIN_TURN_RAD {
                let pos = course.position_at(d);
                let tan = course.tangent_at(d);
                let right_x = -tan[2];
                let right_z = tan[0];
                let span = right_x.hypot(right_z);
                if span > 1.0e-4 {
                    let outside = if turn >= 0.0 { -1.0 } else { 1.0 };
                    vistas.push(VistaWindow {
                        x: pos[0],
                        z: pos[2],
                        out_x: (right_x / span) * outside,
                        out_z: (right_z / span) * outside,
                        radius_m: VISTA_DEFAULT_RADIUS_M,
                    });
                    last_d = d;
                }
            }
        }
        d += step;
    }
    vistas
}

/// One placed prop. Coordinates are meters.
#[derive(Clone, Copy)]
pub struct Instance {
    /// World position.
    pub position: Vector3,
    /// Radians around Y, then a small pitch if the layer asks for it.
    pub yaw: f32,
    /// Uniform scale.
    pub scale: f32,
    /// Ground slope at `position` (0 is flat, 1 is vertical).
    pub slope: f32,
}

/// Counts and a checksum of every accepted instance.
#[derive(Clone, Debug)]
pub struct ScatterReport {
    /// Instances actually placed.
    pub count: i32,
    /// Order-independent mix of positions.
    pub checksum: i64,
    /// Instances that landed inside the road keep-out. Must stay zero.
    pub violations: i32,
}

/// Plan every chunk again and checksum it. Used to prove the seed is stable.
pub fn recompute_checksum(
    course: &Course,
    field: &Field,
    theme: &Theme,
    placed: &[PlacedLandmark],
    trail: bool,
) -> (i32, i64, i32) {
    let sites = scatter_sites(placed);
    let rules = CourseScatterRules::from_course(course);
    let mut count = 0;
    let mut checksum = 0_i64;
    let mut violations = 0;
    for layer in scatter_layers(theme, trail) {
        visit_chunks(field, layer.max_road_m, |cx, cz| {
            for instance in plan_chunk(field, theme, &layer, cx, cz, &sites, Some(&rules)) {
                count += 1;
                checksum = checksum.wrapping_add(instance_hash(&layer, &instance));
                if field.road(instance.position.x, instance.position.z).0 < layer.min_road_m {
                    violations += 1;
                }
            }
        });
    }
    (count, checksum, violations)
}

/// Theme layers, plus grass tufts on the shoulders of a trail.
///
/// Roads keep the 5 m keep-out. A trail adds a second grass layer from just
/// outside the tyre line out past the banks, so the verge is real tufts.
pub(crate) fn scatter_layers(theme: &Theme, trail: bool) -> Vec<ScatterLayer> {
    let mut layers = theme.scatter.clone();
    if trail {
        let shoulders: Vec<ScatterLayer> =
            theme.scatter.iter().filter_map(shoulder_grass).collect();
        layers.extend(shoulders);
    }
    layers
}

fn shoulder_grass(layer: &ScatterLayer) -> Option<ScatterLayer> {
    if layer.kind != "grass" {
        return None;
    }
    let mut tuft = layer.clone();
    tuft.min_road_m = 1.2;
    tuft.max_road_m = 2.4;
    tuft.density_per_ha = 900.0;
    tuft.scale = [0.22, 0.42];
    tuft.cluster = 0.22;
    tuft.seed = layer.seed.wrapping_add(91);
    tuft.visibility_m = 40.0;
    Some(tuft)
}

fn scatter_sites(placed: &[PlacedLandmark]) -> Vec<ScatterSite> {
    placed
        .iter()
        .map(|site| ScatterSite {
            x: site.x,
            z: site.z,
            footprint_m: site.footprint_m,
            reveal_x: site.reveal_x,
            reveal_z: site.reveal_z,
        })
        .collect()
}

/// Field, theme, and landmark keep-outs for one chunk scatter pass.
pub struct ChunkScatterPlan<'a> {
    pub field: &'a Field,
    pub theme: &'a Theme,
    pub sites: &'a [ScatterSite],
}

/// MultiMesh props for one terrain chunk and scatter layer. `sites` may be empty on endless roads.
pub fn spawn_chunk_scatter(
    parent: &mut Gd<Node3D>,
    plan: &ChunkScatterPlan<'_>,
    layer: &ScatterLayer,
    cx: i32,
    cz: i32,
    library: &[ScatterProp],
    fallback: Option<&ScatterProp>,
) -> (i32, i32, i64, i32) {
    if !chunk_within_scatter_range(plan.field, layer.max_road_m, cx, cz) {
        return (0, 0, 0, 0);
    }
    let planned = plan_chunk(plan.field, plan.theme, layer, cx, cz, plan.sites, None);
    if planned.is_empty() {
        return (0, 0, 0, 0);
    }
    let mut count = 0;
    let mut trees = 0;
    let mut checksum = 0_i64;
    let mut violations = 0;
    for instance in &planned {
        count += 1;
        if layer.kind == "tree" {
            trees += 1;
        }
        checksum = checksum.wrapping_add(instance_hash(layer, instance));
        if plan.field.road(instance.position.x, instance.position.z).0 < layer.min_road_m {
            violations += 1;
        }
    }
    if library.is_empty() {
        if let Some(prop) = fallback {
            spawn_chunk(parent, prop, layer, cx, cz, 0, &planned);
        }
        return (count, trees, checksum, violations);
    }
    let mut groups: Vec<Vec<Instance>> = vec![Vec::new(); library.len()];
    for instance in planned {
        let index = variant_index(&instance, library.len());
        groups[index].push(instance);
    }
    for (index, group) in groups.iter().enumerate() {
        if group.is_empty() {
            continue;
        }
        spawn_chunk(parent, &library[index], layer, cx, cz, index as i32, group);
    }
    (count, trees, checksum, violations)
}

/// Placeholder prop meshes reused while streaming scatter.
pub struct ScatterMeshCache {
    pub(crate) meshes: HashMapKind,
}

impl ScatterMeshCache {
    #[must_use]
    pub fn new() -> Self {
        Self {
            meshes: placeholder_meshes(),
        }
    }
}

/// Every scatter layer for one chunk coordinate (endless streaming).
pub fn spawn_chunk_props(
    parent: &mut Gd<Node3D>,
    plan: &ChunkScatterPlan<'_>,
    catalog: &Catalog,
    meshes: &ScatterMeshCache,
    cx: i32,
    cz: i32,
) {
    for layer in &plan.theme.scatter {
        let library = catalog.props_for(layer);
        let fallback = meshes
            .meshes
            .get(layer.kind.as_str())
            .map(|mesh| ScatterProp {
                mesh: mesh.clone().upcast(),
                lift: 0.0,
                footprint_radius_m: 0.0,
            });
        if library.is_empty() && fallback.is_none() {
            continue;
        }
        let _ = spawn_chunk_scatter(parent, plan, layer, cx, cz, &library, fallback.as_ref());
    }
}

fn chunk_within_scatter_range(field: &Field, max_road_m: f32, cx: i32, cz: i32) -> bool {
    let limit = max_road_m + CHUNK_M;
    let x = (cx as f32 + 0.5) * CHUNK_M;
    let z = (cz as f32 + 0.5) * CHUNK_M;
    field.road(x, z).0 <= limit
}

pub(crate) fn visit_chunks_public<F: FnMut(i32, i32)>(
    field: &Field,
    max_road_m: f32,
    mut visit: F,
) {
    visit_chunks(field, max_road_m, &mut visit);
}

const CORRIDOR_SCATTER_MAX_M: f32 = 260.0;
const FAR_SCATTER_MAX_M: f32 = 640.0;

fn visit_chunks(field: &Field, max_road_m: f32, mut visit: impl FnMut(i32, i32)) {
    let reach = max_road_m.min(FAR_SCATTER_MAX_M);
    let limit = reach + CHUNK_M;
    if reach <= CORRIDOR_SCATTER_MAX_M {
        field.each_corridor_chunk(|cx, cz| {
            let x = (cx as f32 + 0.5) * CHUNK_M;
            let z = (cz as f32 + 0.5) * CHUNK_M;
            if field.road(x, z).0 > limit {
                return;
            }
            visit(cx, cz);
        });
        return;
    }
    let (min_x, max_x, min_z, max_z) = field.spans();
    let cx0 = ((min_x - limit) / CHUNK_M).floor() as i32;
    let cx1 = ((max_x + limit) / CHUNK_M).floor() as i32;
    let cz0 = ((min_z - limit) / CHUNK_M).floor() as i32;
    let cz1 = ((max_z + limit) / CHUNK_M).floor() as i32;
    for cz in cz0..=cz1 {
        for cx in cx0..=cx1 {
            let x = (cx as f32 + 0.5) * CHUNK_M;
            let z = (cz as f32 + 0.5) * CHUNK_M;
            if field.road(x, z).0 <= limit {
                visit(cx, cz);
            }
        }
    }
}

const CHUNK_M: f32 = 128.0;

/// Minimum dry-bank clearance above a course's flat valley water table before
/// terrestrial scatter (trees, bushes, grass, flowers, rocks, crops, posts,
/// clutter) may spawn.
const WATER_TABLE_DRY_MARGIN_M: f32 = 0.45;

fn is_terrestrial_scatter(kind: &str) -> bool {
    matches!(
        kind,
        "tree" | "bush" | "grass" | "flower" | "rock" | "wheat" | "cactus" | "post" | "clutter"
    )
}

/// Instances for one layer in one chunk. Depends only on that chunk's coordinates.
pub fn plan_chunk(
    field: &Field,
    theme: &Theme,
    layer: &ScatterLayer,
    cx: i32,
    cz: i32,
    sites: &[ScatterSite],
    rules: Option<&CourseScatterRules>,
) -> Vec<Instance> {
    let chunk_vistas = if layer.kind == "tree" {
        rules.map_or_else(Vec::new, |r| r.vistas_for_chunk(cx, cz))
    } else {
        Vec::new()
    };
    let active_rules = rules.filter(|r| r.has_zones() || !chunk_vistas.is_empty());
    let span = layer.max_road_m - layer.min_road_m;
    let outer_limit = if layer.kind == "tree" && span > 30.0 {
        layer.max_road_m + span * 0.18 + 1.0
    } else {
        layer.max_road_m + 1.0
    };
    let water_dry_floor_y = is_terrestrial_scatter(&layer.kind)
        .then(|| {
            field
                .water_table_y()
                .map(|wy| wy + WATER_TABLE_DRY_MARGIN_M)
        })
        .flatten();
    pp_view::scatter::plan_chunk(theme.seed, layer, cx, cz, |x, z| {
        let road_m = field.road(x, z).0;
        if road_m < layer.min_road_m || road_m > outer_limit {
            return pp_view::scatter::Ground {
                road_m,
                height: 0.0,
                slope: 0.0,
            };
        }
        let height = field.height(x, z);
        if height < layer.altitude[0] || height > layer.altitude[1] {
            return pp_view::scatter::Ground {
                road_m,
                height,
                slope: 0.0,
            };
        }
        if water_dry_floor_y.is_some_and(|floor_y| height <= floor_y) {
            return pp_view::scatter::Ground {
                road_m,
                height: layer.altitude[0] - 1.0,
                slope: f32::INFINITY,
            };
        }
        pp_view::scatter::Ground {
            road_m,
            height,
            slope: slope_at(field, x, z),
        }
    })
    .into_iter()
    .filter(|placed| {
        keeps_scatter(&layer.kind, placed.x, placed.z, sites)
            && keep_out_of_river(field, &layer.kind, placed.x, placed.y, placed.z)
            && keep_outer_tree(layer, field, placed.x, placed.z)
            && active_rules.is_none_or(|r| r.keeps(&layer.kind, placed.x, placed.z, &chunk_vistas))
    })
    .map(|placed| Instance {
        position: Vector3::new(placed.x, placed.y, placed.z),
        yaw: placed.yaw,
        scale: placed.scale,
        slope: placed.slope,
    })
    .collect()
}

/// Reject terrestrial scatter inside carved rivers or at/below the valley water table.
fn keep_out_of_river(field: &Field, kind: &str, x: f32, y: f32, z: f32) -> bool {
    if !is_terrestrial_scatter(kind) {
        return true;
    }
    if field.is_in_river(x, z, 0.8) {
        return false;
    }
    if field
        .water_table_y()
        .is_some_and(|wy| y <= wy + WATER_TABLE_DRY_MARGIN_M)
    {
        return false;
    }
    true
}

/// Full density near the road. Past 120 m, keep about three fifths of near-road
/// individual tree layers so the outer hillside stays a forest without a solid
/// wall of trunks. Distant clump layers (`min_road_m >= 80 m`) are already
/// density-calibrated for far hillsides and skip this extra 120 m cutoff.
fn keep_outer_tree(layer: &ScatterLayer, field: &Field, x: f32, z: f32) -> bool {
    if layer.kind != "tree" || layer.min_road_m >= 80.0 {
        return true;
    }
    if field.road(x, z).0 < 120.0 {
        return true;
    }
    let bits = x.to_bits().wrapping_mul(0x9E37_79B1).rotate_left(11) ^ z.to_bits();
    bits % 5 < 3
}

pub(crate) fn variant_index(instance: &Instance, count: usize) -> usize {
    pp_view::scatter::variant_index(instance.position.x, instance.position.z, count)
}

pub(crate) fn spawn_chunk(
    parent: &mut Gd<Node3D>,
    prop: &ScatterProp,
    layer: &ScatterLayer,
    cx: i32,
    cz: i32,
    variant: i32,
    planned: &[Instance],
) {
    let mut multi = MultiMesh::new_gd();
    multi.set_transform_format(TransformFormat::TRANSFORM_3D);
    multi.set_mesh(&prop.mesh);
    multi.set_instance_count(planned.len() as i32);
    for (index, instance) in planned.iter().enumerate() {
        let mut basis = Basis::IDENTITY.rotated(Vector3::UP, instance.yaw);
        if layer.tilt_to_slope {
            basis = basis.rotated(Vector3::RIGHT, (instance.yaw * 0.15).clamp(-0.2, 0.2));
        }
        let (sx, sy, sz, sink) = if layer.kind == "rock" {
            let [x, y, z] = pp_view::scatter::rock_scale_xyz(
                instance.position.x,
                instance.position.z,
                instance.scale,
            );
            let sink = pp_view::scatter::rock_slope_sink_m(instance.slope, instance.scale);
            (x, y, z, sink)
        } else {
            (instance.scale, instance.scale, instance.scale, 0.0)
        };
        basis = basis.scaled(Vector3::new(sx, sy, sz));
        let position = instance.position + Vector3::UP * (prop.lift * sy - sink);
        multi.set_instance_transform(index as i32, Transform3D::new(basis, position));
    }
    let mut node = MultiMeshInstance3D::new_alloc();
    node.set_name(&format!(
        "{}_{}_{cx}_{cz}_{variant}",
        layer.kind, layer.seed
    ));
    node.set_multimesh(&multi);
    if layer.kind == "tree" {
        // Real models out to the theme distance. They fade into the fog.
        // Shadows on this ring tripled the start-straight frame, so they stay off.
        node.set_visibility_range_end(layer.visibility_m);
        let fade_margin = if layer.visibility_m > 600.0 {
            180.0
        } else {
            80.0
        };
        node.set_visibility_range_end_margin(fade_margin);
        node.set_visibility_range_fade_mode(VisibilityRangeFadeMode::SELF);
    } else if layer.visibility_m > 600.0 {
        node.set_visibility_range_end(layer.visibility_m);
        node.set_visibility_range_end_margin(160.0);
        node.set_visibility_range_fade_mode(VisibilityRangeFadeMode::SELF);
    } else {
        node.set_visibility_range_end(layer.visibility_m);
    }
    node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    parent.add_child(&node);
}

fn placeholder_meshes() -> HashMapKind {
    let mut meshes = HashMapKind::default();
    meshes.insert("tree", tree_mesh());
    meshes.insert("bush", bush_mesh());
    meshes.insert("grass", tuft_mesh(Color::from_rgb(0.35, 0.58, 0.22)));
    meshes.insert("flower", tuft_mesh(Color::from_rgb(0.86, 0.72, 0.28)));
    meshes.insert("rock", rock_mesh());
    meshes
}

pub(crate) struct HashMapKind {
    pairs: Vec<(&'static str, Gd<ArrayMesh>)>,
}

impl HashMapKind {
    fn default() -> Self {
        Self { pairs: Vec::new() }
    }

    fn insert(&mut self, kind: &'static str, mesh: Gd<ArrayMesh>) {
        self.pairs.push((kind, mesh));
    }

    pub(crate) fn get(&self, kind: &str) -> Option<&Gd<ArrayMesh>> {
        self.pairs
            .iter()
            .find(|(name, _)| *name == kind)
            .map(|(_, mesh)| mesh)
    }
}

fn tree_mesh() -> Gd<ArrayMesh> {
    let mut tool = SurfaceTool::new_gd();
    tool.begin(PrimitiveType::TRIANGLES);
    cone(
        &mut tool,
        1.3,
        5.2,
        1.35,
        Color::from_rgb(0.08, 0.32, 0.14),
        8,
    );
    cone(
        &mut tool,
        0.7,
        3.4,
        1.15,
        Color::from_rgb(0.12, 0.40, 0.16),
        8,
    );
    cylinder(
        &mut tool,
        0.0,
        1.5,
        0.18,
        Color::from_rgb(0.36, 0.22, 0.12),
        6,
    );
    finish_mesh(tool)
}

fn bush_mesh() -> Gd<ArrayMesh> {
    let mut tool = SurfaceTool::new_gd();
    tool.begin(PrimitiveType::TRIANGLES);
    cone(
        &mut tool,
        0.15,
        1.3,
        0.9,
        Color::from_rgb(0.16, 0.42, 0.18),
        7,
    );
    finish_mesh(tool)
}

fn tuft_mesh(color: Color) -> Gd<ArrayMesh> {
    let mut tool = SurfaceTool::new_gd();
    tool.begin(PrimitiveType::TRIANGLES);
    cone(&mut tool, 0.0, 0.55, 0.22, color, 4);
    finish_mesh(tool)
}

fn rock_mesh() -> Gd<ArrayMesh> {
    let mut tool = SurfaceTool::new_gd();
    tool.begin(PrimitiveType::TRIANGLES);
    cone(
        &mut tool,
        0.0,
        0.7,
        0.55,
        Color::from_rgb(0.45, 0.44, 0.42),
        5,
    );
    finish_mesh(tool)
}

fn finish_mesh(mut tool: Gd<SurfaceTool>) -> Gd<ArrayMesh> {
    let mut mesh = tool.commit().unwrap_or_else(ArrayMesh::new_gd);
    let mut material = StandardMaterial3D::new_gd();
    material.set_flag(Flags::ALBEDO_FROM_VERTEX_COLOR, true);
    material.set_roughness(0.9);
    mesh.surface_set_material(0, &material);
    mesh
}

fn cone(tool: &mut Gd<SurfaceTool>, y0: f32, y1: f32, radius: f32, color: Color, sides: i32) {
    let tip = Vector3::new(0.0, y1, 0.0);
    for i in 0..sides {
        let a0 = i as f32 / sides as f32 * std::f32::consts::TAU;
        let a1 = (i + 1) as f32 / sides as f32 * std::f32::consts::TAU;
        let p0 = Vector3::new(a0.cos() * radius, y0, a0.sin() * radius);
        let p1 = Vector3::new(a1.cos() * radius, y0, a1.sin() * radius);
        let normal = ((p0 + p1) * 0.5 + Vector3::UP).normalized();
        for vertex in [p0, p1, tip] {
            tool.set_normal(normal);
            tool.set_color(color);
            tool.add_vertex(vertex);
        }
    }
}

fn cylinder(tool: &mut Gd<SurfaceTool>, y0: f32, y1: f32, radius: f32, color: Color, sides: i32) {
    for i in 0..sides {
        let a0 = i as f32 / sides as f32 * std::f32::consts::TAU;
        let a1 = (i + 1) as f32 / sides as f32 * std::f32::consts::TAU;
        let b0 = Vector3::new(a0.cos() * radius, y0, a0.sin() * radius);
        let b1 = Vector3::new(a1.cos() * radius, y0, a1.sin() * radius);
        let t0 = Vector3::new(a0.cos() * radius, y1, a0.sin() * radius);
        let t1 = Vector3::new(a1.cos() * radius, y1, a1.sin() * radius);
        let normal = Vector3::new(a0.cos(), 0.0, a0.sin());
        for vertex in [b0, b1, t1, b0, t1, t0] {
            tool.set_normal(normal);
            tool.set_color(color);
            tool.add_vertex(vertex);
        }
    }
}

fn slope_at(field: &Field, x: f32, z: f32) -> f32 {
    let step = 2.0;
    let dx = field.height(x + step, z) - field.height(x - step, z);
    let dz = field.height(x, z + step) - field.height(x, z - step);
    ((dx * dx + dz * dz).sqrt() / (2.0 * step)).min(2.0)
}

fn instance_hash(layer: &ScatterLayer, instance: &Instance) -> i64 {
    pp_view::scatter::instance_hash(
        &layer.kind,
        instance.position.x,
        instance.position.y,
        instance.position.z,
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sloped_road_field() -> Field {
        let samples: Vec<[f32; 3]> = (0..=64)
            .map(|i| {
                let z = i as f32 * 2.0;
                let y = (z / 128.0) * 30.0;
                [64.0, y, z]
            })
            .collect();
        Field::new(&samples, 1)
    }

    #[test]
    fn water_table_rejects_terrestrial_scatter_in_keep_out_of_river() {
        let mut field = sloped_road_field();
        let water_y = 5.0_f32;
        field.set_water_table_y(Some(water_y));

        for kind in [
            "tree", "bush", "grass", "flower", "rock", "wheat", "cactus", "post", "clutter",
        ] {
            assert!(
                !keep_out_of_river(&field, kind, 40.0, water_y - 1.0, 40.0),
                "{kind} below water table should be rejected"
            );
            assert!(
                !keep_out_of_river(&field, kind, 40.0, water_y, 40.0),
                "{kind} on water table should be rejected"
            );
            assert!(
                !keep_out_of_river(&field, kind, 40.0, water_y + WATER_TABLE_DRY_MARGIN_M, 40.0),
                "{kind} at water table dry margin should be rejected"
            );
            assert!(
                keep_out_of_river(
                    &field,
                    kind,
                    40.0,
                    water_y + WATER_TABLE_DRY_MARGIN_M + 0.05,
                    40.0,
                ),
                "{kind} above water table dry margin should be kept"
            );
        }

        assert!(
            keep_out_of_river(&field, "boat", 40.0, water_y, 40.0),
            "non-terrestrial kinds should not be blocked by the water table"
        );

        field.set_water_table_y(None);
        for kind in [
            "tree", "bush", "grass", "flower", "rock", "wheat", "cactus", "post", "clutter",
        ] {
            assert!(
                keep_out_of_river(&field, kind, 40.0, water_y - 1.0, 40.0),
                "{kind} should be allowed when no water table is configured"
            );
        }
    }

    #[test]
    fn plan_chunk_rejects_scatter_at_or_below_water_table() {
        let mut field = sloped_road_field();
        let theme = Theme::builtin();
        let water_y = 12.0_f32;
        let dry_floor_y = water_y + WATER_TABLE_DRY_MARGIN_M;

        for kind in ["tree", "bush", "grass", "flower", "rock"] {
            let layer = ScatterLayer {
                kind: kind.to_string(),
                ids: Vec::new(),
                density_per_ha: 80.0,
                altitude: [-50.0, 100.0],
                max_slope: 2.0,
                min_road_m: 5.0,
                max_road_m: 25.0,
                scale: [1.0, 1.0],
                random_yaw: false,
                tilt_to_slope: false,
                cluster: 0.0,
                cluster_frequency: 0.02,
                seed: 11,
                visibility_m: 200.0,
            };

            field.set_water_table_y(None);
            let baseline = plan_chunk(&field, &theme, &layer, 0, 0, &[], None);
            let wet_count = baseline
                .iter()
                .filter(|instance| instance.position.y <= dry_floor_y)
                .count();
            let dry_count = baseline
                .iter()
                .filter(|instance| instance.position.y > dry_floor_y)
                .count();
            assert!(
                wet_count > 0 && dry_count > 0,
                "expected wet ({wet_count}) and dry ({dry_count}) {kind} candidates"
            );

            field.set_water_table_y(Some(water_y));
            let filtered = plan_chunk(&field, &theme, &layer, 0, 0, &[], None);
            assert_eq!(
                filtered.len(),
                dry_count,
                "{kind} dry scatter above the water table should be preserved"
            );
            assert!(
                filtered
                    .iter()
                    .all(|instance| instance.position.y > dry_floor_y),
                "{kind} instance spawned at or below water_table_y + WATER_TABLE_DRY_MARGIN_M"
            );
        }
    }
}
