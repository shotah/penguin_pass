//! Conservative landmark-kit probe points for `road-model` occupancy.

#![allow(clippy::too_many_arguments)]

use std::collections::{HashMap, HashSet};
use std::env;
use std::fs;
use std::path::PathBuf;
use std::sync::OnceLock;

use pp_ground::Field;
use pp_world::street::ShippedPropFootprints;
use pp_world::{
    KitOp, KitTile, KitWallOpenings, LandmarkKit, PlacedLandmark,
    landmark_layout::{
        LocalPoint, ROAD_CORRIDOR_CLEARANCE_M, find_dry_willow_local, gondola_cableway_plan,
        nearest_river_bank, oasis_shoreline_reed_locals, road_edge_local_from,
        sidewalk_curb_local_z, site_seed, world_to_site_local_xz,
    },
};

/// Default probe radius when a kit has no solid props, metres.
const SITE_FALLBACK_PROBE_RADIUS_M: f32 = 4.0;
/// Manifest-missing prop radius, metres.
const DEFAULT_PROP_RADIUS_M: f32 = 1.5;
const CROWD_FAN_RADIUS_M: f32 = 0.8;
const HERD_ANIMAL_RADIUS_M: f32 = 2.0;
const FENCE_TILE_STEP_M: f32 = 4.0;
const STONE_WALL_TILE_STEP_M: f32 = 6.0;
const PROP_JITTER_Z_M: f32 = 0.4;

#[derive(Debug, Clone)]
pub(crate) struct OccupancyProbe {
    pub prop_id: String,
    pub label: String,
    pub local_x: f32,
    pub local_z: f32,
    pub radius_m: f32,
    /// When true, Godot skips the prop if kit `clearance_m` is not met (curb lamps, stalls).
    pub curb_spawn: bool,
}

fn is_ground_surface_prop(id: &str) -> bool {
    matches!(
        id,
        "pp_sidewalk_slab" | "pp_plaza_slab" | "pp_coast_quay_deck"
    )
}

fn manifest_radius(id: &str, scale: f32) -> f32 {
    manifest_footprints()
        .get(id)
        .copied()
        .unwrap_or(DEFAULT_PROP_RADIUS_M)
        * scale.max(0.1)
}

fn push_prop(
    out: &mut Vec<OccupancyProbe>,
    label: &str,
    id: &str,
    local_x: f32,
    local_z: f32,
    scale: f32,
) {
    if is_ground_surface_prop(id) || prop_spans_carriageway_lint(id) {
        return;
    }
    out.push(OccupancyProbe {
        prop_id: id.to_owned(),
        label: label.to_owned(),
        local_x,
        local_z,
        radius_m: manifest_radius(id, scale),
        curb_spawn: false,
    });
}

fn prop_spans_carriageway_lint(prop_id: &str) -> bool {
    matches!(
        prop_id,
        "pp_start_arch"
            | "pp_bridge"
            | "pp_bridge_half"
            | "pp_bridge_covered"
            | "pp_bridge_truss"
            | "pp_viaduct"
            | "pp_sandstone_arch"
            | "pp_rock_tunnel_portal"
            | "pp_avalanche_gallery"
            | "pp_avalanche_gallery_bay"
            | "pp_avalanche_gallery_cap"
            | "pp_avalanche_gallery_roof"
            | "pp_rock_tunnel_bay"
    )
}

fn tile_asset(tile: KitTile) -> &'static str {
    match tile {
        KitTile::Fence | KitTile::AbandonedFence => "pp_fence",
        KitTile::StoneWall | KitTile::AbandonedWall => "pp_stone_wall",
    }
}

fn tile_step(tile: KitTile) -> f32 {
    match tile {
        KitTile::Fence | KitTile::AbandonedFence => FENCE_TILE_STEP_M,
        KitTile::StoneWall | KitTile::AbandonedWall => STONE_WALL_TILE_STEP_M,
    }
}

fn push_tiled_run(
    out: &mut Vec<OccupancyProbe>,
    openings: &KitWallOpenings,
    prefix: &str,
    asset_id: &str,
    x: f32,
    z: f32,
    dir_x: f32,
    dir_z: f32,
    count: usize,
    step: f32,
) {
    let len = dir_x.hypot(dir_z);
    let (dx, dz) = if len > f32::EPSILON {
        (dir_x / len, dir_z / len)
    } else {
        (1.0, 0.0)
    };
    for i in 0..count {
        let along = step * (i as f32 + 0.5);
        let tile_x = x + dx * along;
        let tile_z = z + dz * along;
        if openings.skip_tile(tile_x, tile_z, dir_x, dir_z) {
            continue;
        }
        push_prop(out, &format!("{prefix}{i}"), asset_id, tile_x, tile_z, 1.0);
    }
}

fn push_fence_pen(
    out: &mut Vec<OccupancyProbe>,
    openings: &KitWallOpenings,
    prefix: &str,
    cols: usize,
    rows: usize,
) {
    let step = FENCE_TILE_STEP_M;
    let w = cols as f32 * step;
    let d = rows as f32 * step;
    let half_w = w * 0.5;
    let half_d = d * 0.5;
    push_tiled_run(
        out,
        openings,
        &format!("{prefix}S"),
        "pp_fence",
        -half_w,
        half_d,
        1.0,
        0.0,
        cols,
        step,
    );
    push_tiled_run(
        out,
        openings,
        &format!("{prefix}N"),
        "pp_fence",
        -half_w,
        -half_d,
        1.0,
        0.0,
        cols,
        step,
    );
    push_tiled_run(
        out,
        openings,
        &format!("{prefix}W"),
        "pp_fence",
        -half_w,
        -half_d,
        0.0,
        1.0,
        rows,
        step,
    );
    push_tiled_run(
        out,
        openings,
        &format!("{prefix}E"),
        "pp_fence",
        half_w,
        -half_d,
        0.0,
        1.0,
        rows,
        step,
    );
}

fn push_village_wall_run(
    out: &mut Vec<OccupancyProbe>,
    openings: &KitWallOpenings,
    prefix: &str,
    x: f32,
    z_start: f32,
    z_end: f32,
) {
    const TILE_M: f32 = STONE_WALL_TILE_STEP_M;
    let mut index = 0usize;
    let mut z = z_start;
    while z < z_end - TILE_M * 0.25 {
        let tile_z = z + TILE_M * 0.5;
        if !openings.skip_tile(x, tile_z, 0.0, 1.0) {
            push_prop(
                out,
                &format!("{prefix}{index}"),
                "pp_stone_wall",
                x,
                tile_z,
                1.0,
            );
        }
        z += TILE_M;
        index += 1;
    }
}

fn push_wheat_cluster(out: &mut Vec<OccupancyProbe>, prefix: &str, x: f32, z: f32) {
    for (i, (ox, oz)) in [(0.0, 0.0), (1.2, 0.8), (-0.9, 1.1), (1.5, -0.6)]
        .iter()
        .enumerate()
    {
        push_prop(
            out,
            &format!("{prefix}{i}"),
            "pp_wheat",
            x + ox,
            z + oz,
            1.65,
        );
    }
}

fn push_reeds_cluster(out: &mut Vec<OccupancyProbe>, prefix: &str, x: f32, z: f32) {
    for (i, (ox, oz)) in [(0.0_f32, 0.0), (1.4, 0.9), (-1.1, 1.2)].iter().enumerate() {
        push_prop(
            out,
            &format!("{prefix}{i}"),
            "pp_reeds",
            x + ox,
            z + oz,
            1.0,
        );
    }
}

fn push_curb_prop(
    out: &mut Vec<OccupancyProbe>,
    field: &Field,
    site: &PlacedLandmark,
    name: &str,
    id: &str,
    x: f32,
    dz: f32,
    fallback_curb_z: f32,
    scale: f32,
) {
    let curb_z = sidewalk_curb_local_z(field, site).unwrap_or(fallback_curb_z);
    push_prop(out, name, id, x, curb_z + dz, scale);
    if let Some(last) = out.last_mut() {
        last.curb_spawn = true;
    }
}

fn push_prop_variants(
    out: &mut Vec<OccupancyProbe>,
    field: &Field,
    site: &PlacedLandmark,
    variants: &[Vec<pp_world::PropVariantItem>],
    fallback_curb_z: f32,
    curb_relative: bool,
    jitter_z: bool,
) {
    let curb_z = if curb_relative {
        Some(sidewalk_curb_local_z(field, site).unwrap_or(fallback_curb_z))
    } else {
        None
    };
    for variant in variants {
        for item in variant {
            let base_z = if let Some(cz) = curb_z {
                cz + item.dz.unwrap_or(0.0)
            } else {
                item.z
            };
            let jitters: &[f32] = if jitter_z && curb_z.is_some() {
                &[-PROP_JITTER_Z_M, 0.0, PROP_JITTER_Z_M]
            } else {
                &[0.0]
            };
            for &jz in jitters {
                push_prop(out, &item.name, &item.id, item.x, base_z + jz, item.scale);
                if curb_z.is_some()
                    && let Some(last) = out.last_mut()
                {
                    last.curb_spawn = true;
                }
            }
        }
    }
}

fn push_dry_palm_candidates(
    out: &mut Vec<OccupancyProbe>,
    field: &Field,
    site: &PlacedLandmark,
    kit: &LandmarkKit,
    name: &str,
    id: &str,
    local: (f32, f32),
    yaw: f32,
    placed: &mut Vec<(f32, f32)>,
) {
    let clearance = kit.clearance_m.unwrap_or(ROAD_CORRIDOR_CLEARANCE_M);
    let radius = manifest_radius(id, 1.0);
    if let Some((lx, lz)) = find_dry_willow_local(field, site, local, clearance, radius, placed) {
        placed.push((lx, lz));
        push_prop(out, name, id, lx, lz, 1.0);
        let _ = yaw;
    } else {
        push_prop(out, name, id, local.0, local.1, 1.0);
    }
}

fn execute_river_watermill_probes(
    out: &mut Vec<OccupancyProbe>,
    field: &Field,
    site: &PlacedLandmark,
) {
    if let Some(bank) = nearest_river_bank(field, site.x, site.z, 60.0) {
        let half_w = bank.width_m * 0.5;
        let mill_x = bank.center_x + bank.to_site_x * (half_w + 2.2);
        let mill_z = bank.center_z + bank.to_site_z * (half_w + 2.2);
        let (lx, lz) = world_to_site_local_xz(site, mill_x, mill_z);
        push_prop(out, "Mill", "pp_watermill", lx, lz, 1.0);
        push_prop(out, "Willow", "pp_willow_1", lx + 2.0, lz + 9.0, 1.0);
        return;
    }
    push_prop(out, "Mill", "pp_watermill", 8.0, 0.0, 1.0);
    push_prop(out, "Willow", "pp_willow_1", 2.0, 7.0, 1.0);
    push_reeds_cluster(out, "Reeds", 0.5, 9.0);
}

fn execute_willow_grove_probes(
    out: &mut Vec<OccupancyProbe>,
    field: &Field,
    site: &PlacedLandmark,
    kit: &LandmarkKit,
) {
    let mut placed = Vec::new();
    for (name, id, x, z, yaw) in [
        ("WillowA", "pp_willow_1", -4.0_f32, 0.0_f32, 0.2_f32),
        ("WillowB", "pp_willow_2", 5.0_f32, 4.0_f32, 0.7_f32),
    ] {
        push_dry_palm_candidates(out, field, site, kit, name, id, (x, z), yaw, &mut placed);
    }
    push_reeds_cluster(out, "ReedsA", -1.0, 8.0);
    push_reeds_cluster(out, "ReedsB", 3.5, -5.0);
    push_reeds_cluster(out, "ReedsC", 8.0, 2.0);
}

fn execute_oasis_palms_probes(
    out: &mut Vec<OccupancyProbe>,
    field: &Field,
    site: &PlacedLandmark,
    kit: &LandmarkKit,
) {
    let seed = site_seed(site);
    let yaw_base = ((seed % 64) as f32 / 64.0) * std::f32::consts::TAU;
    let mut placed = Vec::new();
    let specs: [(&str, &str, (f32, f32), f32); 5] = [
        ("PalmA", "pp_palm_oasis_1", (-1.5, -10.0), 0.25),
        ("PalmB", "pp_palm_oasis_2", (1.2, -4.2), 1.15),
        ("PalmC", "pp_palm_oasis_1", (-2.0, 1.4), 2.20),
        ("PalmD", "pp_palm_oasis_2", (0.8, 6.8), 3.35),
        ("PalmE", "pp_palm_oasis_1", (-1.2, 11.8), 4.60),
    ];
    for (name, id, local, yaw_off) in specs {
        push_dry_palm_candidates(
            out,
            field,
            site,
            kit,
            name,
            id,
            local,
            yaw_base + yaw_off,
            &mut placed,
        );
    }
    if let Some(edge) = road_edge_local_from(field, site, LocalPoint { x: 0.0, z: 0.0 }, None) {
        for (i, (lx, lz)) in
            oasis_shoreline_reed_locals(field, site, (edge.x, edge.z), &[-12.0, -2.6, 2.4, 11.8])
                .into_iter()
                .enumerate()
        {
            push_prop(out, &format!("Reeds{i}"), "pp_reeds", lx, lz, 1.0);
        }
    }
}

fn execute_gondola_probes(out: &mut Vec<OccupancyProbe>, field: &Field, site: &PlacedLandmark) {
    let (station_yaw, pylons) = gondola_cableway_plan(field, site);
    push_prop(out, "GondolaStation", "pp_gondola_station", 0.0, 0.0, 1.0);
    let (sin_s, cos_s) = station_yaw.sin_cos();
    let bench_lx = -7.2 * cos_s + (-1.5) * sin_s;
    let bench_lz = -(-7.2) * sin_s + (-1.5) * cos_s;
    push_prop(
        out,
        "BoardingBench",
        "pp_ski_rack_bench",
        bench_lx,
        bench_lz,
        1.0,
    );
    for (i, (lx, lz, _yaw)) in pylons.into_iter().enumerate() {
        let pylon_id = if i == 1 {
            "pp_gondola_pylon"
        } else {
            "pp_gondola_pylon_bare"
        };
        push_prop(out, &format!("GondolaPylon{i}"), pylon_id, lx, lz, 1.0);
    }
}

fn execute_crowd_probes(out: &mut Vec<OccupancyProbe>) {
    const SPOTS: [(f32, f32); 5] = [
        (-3.6, -5.0),
        (3.8, -2.5),
        (-3.8, 9.5),
        (3.6, 11.5),
        (-3.5, 1.5),
    ];
    for (i, (lx, lz)) in SPOTS.iter().enumerate() {
        out.push(OccupancyProbe {
            prop_id: "pp_crowd_fan".to_owned(),
            label: format!("Crowd{i}"),
            local_x: *lx,
            local_z: *lz,
            radius_m: CROWD_FAN_RADIUS_M,
            curb_spawn: false,
        });
    }
}

fn push_herd_probes(out: &mut Vec<OccupancyProbe>, min_x: f32, max_x: f32, min_z: f32, max_z: f32) {
    let cx = 0.5 * (min_x + max_x);
    let cz = 0.5 * (min_z + max_z);
    for (lx, lz) in [
        (cx, cz),
        (min_x, min_z),
        (max_x, min_z),
        (min_x, max_z),
        (max_x, max_z),
    ] {
        out.push(OccupancyProbe {
            prop_id: "pp_pasture_animal".to_owned(),
            label: "Herd".to_owned(),
            local_x: lx,
            local_z: lz,
            radius_m: HERD_ANIMAL_RADIUS_M,
            curb_spawn: false,
        });
    }
}

/// Every conservative solid-model probe for one placed landmark site.
#[must_use]
pub(crate) fn landmark_occupancy_probes(
    field: &Field,
    site: &PlacedLandmark,
    kit: Option<&LandmarkKit>,
) -> Vec<OccupancyProbe> {
    let Some(kit) = kit else {
        return vec![OccupancyProbe {
            prop_id: site.id.clone(),
            label: site.id.clone(),
            local_x: 0.0,
            local_z: 0.0,
            radius_m: SITE_FALLBACK_PROBE_RADIUS_M,
            curb_spawn: false,
        }];
    };
    if kit.spans_road {
        return Vec::new();
    }

    let mut out = Vec::new();
    let wall_openings = KitWallOpenings::from_kit_for_site(kit, field, site);
    for prop in &kit.props {
        push_prop(&mut out, &prop.name, &prop.id, prop.x, prop.z, prop.scale);
    }

    for op in &kit.ops {
        match op {
            KitOp::StoneWallRun {
                name,
                x,
                z,
                dir_x,
                dir_z,
                count,
                ..
            } => push_tiled_run(
                &mut out,
                &wall_openings,
                name,
                "pp_stone_wall",
                *x,
                *z,
                *dir_x,
                *dir_z,
                *count,
                STONE_WALL_TILE_STEP_M,
            ),
            KitOp::FenceRun {
                name,
                x,
                z,
                dir_x,
                dir_z,
                count,
                ..
            } => push_tiled_run(
                &mut out,
                &wall_openings,
                name,
                "pp_fence",
                *x,
                *z,
                *dir_x,
                *dir_z,
                *count,
                FENCE_TILE_STEP_M,
            ),
            KitOp::FencePen {
                name, cols, rows, ..
            } => push_fence_pen(&mut out, &wall_openings, name, *cols, *rows),
            KitOp::TiledRun {
                name,
                tile,
                x,
                z,
                dir_x,
                dir_z,
                count,
                ..
            } => push_tiled_run(
                &mut out,
                &wall_openings,
                name,
                tile_asset(*tile),
                *x,
                *z,
                *dir_x,
                *dir_z,
                *count,
                tile_step(*tile),
            ),
            KitOp::ConnectRoad { .. }
            | KitOp::ConnectingRoad { .. }
            | KitOp::RoadEdgeRoad { .. }
            | KitOp::SidewalkStrip { .. }
            | KitOp::PlazaPad { .. }
            | KitOp::Noop => {}
            KitOp::WheatCluster { name, x, z, .. } => push_wheat_cluster(&mut out, name, *x, *z),
            KitOp::ReedsCluster { name, x, z } => push_reeds_cluster(&mut out, name, *x, *z),
            KitOp::PavingProp {
                name,
                id,
                x,
                z,
                scale,
                ..
            } => push_prop(&mut out, name, id, *x, *z, *scale),
            KitOp::Herd {
                min_x,
                max_x,
                min_z,
                max_z,
                skip_below_water,
                ..
            } => {
                if *skip_below_water
                    && field
                        .water_table_y()
                        .is_some_and(|wy| site.ground_y <= wy + 0.45)
                {
                    continue;
                }
                push_herd_probes(&mut out, *min_x, *max_x, *min_z, *max_z);
            }
            KitOp::Crowd { .. } => execute_crowd_probes(&mut out),
            KitOp::CurbProp {
                name,
                id,
                x,
                dz,
                fallback_curb_z,
                scale,
                ..
            } => push_curb_prop(
                &mut out,
                field,
                site,
                name,
                id,
                *x,
                *dz,
                *fallback_curb_z,
                *scale,
            ),
            KitOp::PropVariants {
                variants,
                fallback_curb_z,
                curb_relative,
                jitter_z,
            } => push_prop_variants(
                &mut out,
                field,
                site,
                variants,
                *fallback_curb_z,
                *curb_relative,
                *jitter_z,
            ),
            KitOp::VillageWallRun {
                name,
                x,
                z_start,
                z_end,
            } => push_village_wall_run(&mut out, &wall_openings, name, *x, *z_start, *z_end),
            KitOp::DryPalm {
                name,
                id,
                x,
                z,
                yaw,
            } => {
                let mut placed = Vec::new();
                push_dry_palm_candidates(
                    &mut out,
                    field,
                    site,
                    kit,
                    name,
                    id,
                    (*x, *z),
                    *yaw,
                    &mut placed,
                );
            }
            KitOp::DryPalmVariants { variants } => {
                let mut placed = Vec::new();
                for group in variants {
                    for palm in group {
                        push_dry_palm_candidates(
                            &mut out,
                            field,
                            site,
                            kit,
                            &palm.name,
                            &palm.id,
                            (palm.x, palm.z),
                            palm.yaw,
                            &mut placed,
                        );
                    }
                }
            }
            KitOp::GondolaCableway => execute_gondola_probes(&mut out, field, site),
            KitOp::RiverWatermill => execute_river_watermill_probes(&mut out, field, site),
            KitOp::RiverDock => {
                push_prop(&mut out, "Dock", "pp_dock_boat", 6.0, 0.0, 1.0);
            }
            KitOp::WillowGrove => execute_willow_grove_probes(&mut out, field, site, kit),
            KitOp::OasisPalms => execute_oasis_palms_probes(&mut out, field, site, kit),
            KitOp::Street(_) => {}
        }
    }

    if out.is_empty() && kit.street_layout().is_none() {
        out.push(OccupancyProbe {
            prop_id: kit.id.clone(),
            label: kit.id.clone(),
            local_x: 0.0,
            local_z: 0.0,
            radius_m: SITE_FALLBACK_PROBE_RADIUS_M,
            curb_spawn: false,
        });
    }
    out
}

/// Manifest footprints for [`crate::street_lint`], walking up from the cwd.
pub(crate) struct StreetLintFootprints {
    footprints: ShippedPropFootprints,
    known_ids: HashSet<String>,
}

impl StreetLintFootprints {
    /// Footprint table consumed by [`pp_world::street::plan_street`].
    #[must_use]
    pub fn footprints(&self) -> &ShippedPropFootprints {
        &self.footprints
    }

    /// True when `prop_id` appears in a shipped manifest with footprint data.
    #[must_use]
    pub fn known_manifest_id(&self, prop_id: &str) -> bool {
        self.known_ids.contains(prop_id)
    }
}

/// Load shipped manifest footprints from [`discover_manifests_dir`].
#[must_use]
pub(crate) fn street_lint_footprints() -> StreetLintFootprints {
    let mut footprints = ShippedPropFootprints::default();
    let mut known_ids = HashSet::new();
    let Some(dir) = discover_manifests_dir() else {
        return StreetLintFootprints {
            footprints,
            known_ids,
        };
    };
    let Ok(entries) = fs::read_dir(&dir) else {
        return StreetLintFootprints {
            footprints,
            known_ids,
        };
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if path.extension().is_some_and(|ext| ext == "json")
            && let Ok(text) = fs::read_to_string(&path)
        {
            footprints.merge_manifest_text(&text);
            collect_manifest_prop_ids(&text, &mut known_ids);
        }
    }
    StreetLintFootprints {
        footprints,
        known_ids,
    }
}

fn collect_manifest_prop_ids(text: &str, out: &mut HashSet<String>) {
    let Ok(file) = serde_json::from_str::<serde_json::Value>(text) else {
        return;
    };
    let Some(assets) = file.get("assets").and_then(|value| value.as_array()) else {
        return;
    };
    for asset in assets {
        let Some(id) = asset.get("id").and_then(|value| value.as_str()) else {
            continue;
        };
        let has_aabb = asset.get("aabb_min_m").is_some() && asset.get("aabb_size_m").is_some();
        let has_radius = asset
            .get("footprint_radius_m")
            .and_then(|value| value.as_f64())
            .is_some_and(|radius| radius > 0.0);
        if has_aabb || has_radius {
            out.insert(id.to_owned());
        }
    }
}

fn manifest_footprints() -> &'static HashMap<String, f32> {
    static MAP: OnceLock<HashMap<String, f32>> = OnceLock::new();
    MAP.get_or_init(load_manifest_footprints)
}

fn load_manifest_footprints() -> HashMap<String, f32> {
    let mut map = HashMap::new();
    let Some(dir) = discover_manifests_dir() else {
        return map;
    };
    let Ok(entries) = fs::read_dir(&dir) else {
        return map;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if path.extension().is_some_and(|ext| ext == "json")
            && let Ok(text) = fs::read_to_string(&path)
        {
            merge_manifest_file(&mut map, &text);
        }
    }
    map
}

fn merge_manifest_file(map: &mut HashMap<String, f32>, text: &str) {
    let Ok(file) = serde_json::from_str::<serde_json::Value>(text) else {
        return;
    };
    let Some(assets) = file.get("assets").and_then(|value| value.as_array()) else {
        return;
    };
    for asset in assets {
        let Some(id) = asset.get("id").and_then(|value| value.as_str()) else {
            continue;
        };
        let radius = asset
            .get("footprint_radius_m")
            .and_then(|value| value.as_f64())
            .unwrap_or(0.0) as f32;
        if radius > 0.0 {
            map.insert(id.to_owned(), radius);
        }
    }
}

fn discover_manifests_dir() -> Option<PathBuf> {
    let mut dir = env::current_dir().ok()?;
    loop {
        let candidate = dir.join("godot").join("assets").join("manifests");
        if candidate.is_dir() {
            return Some(candidate);
        }
        if !dir.pop() {
            break;
        }
    }
    None
}
