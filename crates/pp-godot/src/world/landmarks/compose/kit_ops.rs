use godot::prelude::*;
use pp_world::{
    AnimalSpecies, CrowdClimate, KitOp, KitTile, KitWallAssetMeta, KitWallOpenings, LandmarkKit,
    PastureBounds,
};

use crate::world::animals;
use crate::world::crowds;

use super::super::placer::{
    ABANDONED_FENCE_TILE, ABANDONED_WALL_TILE, FENCE_TILE, LandmarkPlacer, STONE_WALL_TILE,
    TileSpec, build_connecting_road, build_fence_pen, build_fence_run, build_stone_wall_run,
    build_tiled_run, build_village_wall_run, connect_to_main_road, manifest_paving_prop,
    manifest_prop, reeds_cluster, road_edge_local_from, sidewalk_curb_local_z, spawn_world_prop,
    wheat_cluster,
};
use super::super::{WATER_TABLE_LANDMARK_DRY_MARGIN_M, is_below_water_table};
use pp_world::landmark_layout::{
    NearestRiverBank, RIVER_DOCK_MAX_RIVER_DIST_M, find_dry_willow_local, gondola_cableway_plan,
    nearest_river_bank, oasis_shoreline_reed_locals, world_to_site_local_xz,
};

use super::super::{probe_water_table_crossing_local_z, water_table_shoreline};
use super::props::site_seed;
use super::street;

struct CatalogKitWallMeta<'a>(&'a crate::assets::Catalog);

impl KitWallAssetMeta for CatalogKitWallMeta<'_> {
    fn is_door_building(&self, prop_id: &str) -> bool {
        self.0.is_kit_door_building(prop_id)
    }

    fn door_corridor_half_width_m(&self, prop_id: &str) -> f32 {
        self.0.kit_door_corridor_half_width_m(prop_id)
    }
}

fn tile_spec(tile: KitTile) -> TileSpec {
    match tile {
        KitTile::Fence => FENCE_TILE,
        KitTile::StoneWall => STONE_WALL_TILE,
        KitTile::AbandonedFence => ABANDONED_FENCE_TILE,
        KitTile::AbandonedWall => ABANDONED_WALL_TILE,
    }
}

fn connect_dir(dir_x: Option<f32>, dir_z: Option<f32>) -> Option<(f32, f32)> {
    match (dir_x, dir_z) {
        (Some(x), Some(z)) => Some((x, z)),
        _ => None,
    }
}

pub(crate) fn execute_kit_ops(placer: &mut LandmarkPlacer<'_>, kit: &LandmarkKit) {
    let wall_meta = CatalogKitWallMeta(placer.catalog);
    let wall_openings = KitWallOpenings::from_kit_with_meta(kit, &wall_meta);
    for op in &kit.ops {
        match op {
            KitOp::StoneWallRun {
                name,
                x,
                y,
                z,
                dir_x,
                dir_z,
                count,
            } => build_stone_wall_run(
                placer,
                &wall_openings,
                name,
                Vector3::new(*x, *y, *z),
                *dir_x,
                *dir_z,
                *count,
            ),
            KitOp::FenceRun {
                name,
                x,
                y,
                z,
                dir_x,
                dir_z,
                count,
            } => build_fence_run(
                placer,
                &wall_openings,
                name,
                Vector3::new(*x, *y, *z),
                *dir_x,
                *dir_z,
                *count,
            ),
            KitOp::FencePen {
                name,
                cols,
                rows,
                gate_col,
            } => build_fence_pen(placer, &wall_openings, name, *cols, *rows, *gate_col),
            KitOp::TiledRun {
                name,
                tile,
                x,
                y,
                z,
                dir_x,
                dir_z,
                count,
            } => build_tiled_run(
                placer,
                &wall_openings,
                name,
                tile_spec(*tile),
                Vector3::new(*x, *y, *z),
                *dir_x,
                *dir_z,
                *count,
            ),
            KitOp::ConnectRoad {
                name,
                cobble,
                width_m,
                x,
                y,
                z,
                dir_x,
                dir_z,
            } => connect_to_main_road(
                placer,
                name,
                *cobble,
                *width_m,
                Vector3::new(*x, *y, *z),
                connect_dir(*dir_x, *dir_z),
            ),
            KitOp::ConnectingRoad {
                name,
                cobble,
                width_m,
                x0,
                y0,
                z0,
                x1,
                y1,
                z1,
            } => build_connecting_road(
                placer,
                name,
                *cobble,
                *width_m,
                Vector3::new(*x0, *y0, *z0),
                Vector3::new(*x1, *y1, *z1),
            ),
            KitOp::WheatCluster { name, x, z, yaw } => {
                wheat_cluster(placer, name, *x, *z, *yaw);
            }
            KitOp::ReedsCluster { name, x, z } => reeds_cluster(placer, name, *x, *z),
            KitOp::PavingProp {
                name,
                id,
                x,
                y,
                z,
                yaw,
                scale,
            } => manifest_paving_prop(placer, name, id, Vector3::new(*x, *y, *z), *yaw, *scale),
            KitOp::Herd {
                species,
                species_variants,
                min_x,
                max_x,
                min_z,
                max_z,
                obstacles,
                skip_below_water,
            } => {
                if *skip_below_water
                    && is_below_water_table(
                        placer.field,
                        placer.site.ground_y,
                        WATER_TABLE_LANDMARK_DRY_MARGIN_M,
                    )
                {
                    continue;
                }
                let bounds = PastureBounds {
                    min_x: *min_x,
                    max_x: *max_x,
                    min_z: *min_z,
                    max_z: *max_z,
                    obstacles: obstacles.clone(),
                };
                let seed = site_seed(placer.site);
                let species_slice: Vec<AnimalSpecies> = if !species_variants.is_empty() {
                    let index = (seed % species_variants.len() as u64) as usize;
                    species_variants[index].clone()
                } else {
                    species.clone()
                };
                animals::spawn_herd(
                    placer.root,
                    placer.field,
                    placer.ground_plan,
                    placer.course.is_trail(),
                    placer.site,
                    placer.catalog,
                    seed,
                    &species_slice,
                    bounds,
                );
            }
            KitOp::Crowd { seed_xor } => {
                crowds::spawn_village_crowd(
                    placer.root,
                    placer.field,
                    placer.ground_plan,
                    placer.course.is_trail(),
                    placer.site,
                    placer.catalog,
                    CrowdClimate::for_theme(placer.theme, placer.site.ground_y),
                    site_seed(placer.site) ^ seed_xor,
                );
            }
            KitOp::SidewalkStrip {
                xs,
                yaw,
                name_prefix,
            } => {
                let Some(road_edge_z) = sidewalk_curb_local_z(placer.field, placer.site) else {
                    continue;
                };
                let prefix = name_prefix.as_deref().unwrap_or("Sidewalk");
                for (i, &x) in xs.iter().enumerate() {
                    manifest_paving_prop(
                        placer,
                        &format!("{prefix}{i}"),
                        "pp_sidewalk_slab",
                        Vector3::new(x, 0.0, road_edge_z + 2.75),
                        *yaw,
                        1.0,
                    );
                }
            }
            KitOp::PlazaPad {
                name,
                rows,
                cols,
                yaw,
            } => {
                let Some(road_edge_z) = sidewalk_curb_local_z(placer.field, placer.site) else {
                    continue;
                };
                for (row_i, row) in rows.iter().enumerate() {
                    let [dz, y_off] = *row;
                    for (col_i, &x) in cols.iter().enumerate() {
                        manifest_paving_prop(
                            placer,
                            &format!("{name}R{row_i}C{col_i}"),
                            "pp_plaza_slab",
                            Vector3::new(x, y_off, road_edge_z + dz),
                            *yaw,
                            1.0,
                        );
                    }
                }
            }
            KitOp::CurbProp {
                name,
                id,
                x,
                y,
                dz,
                fallback_curb_z,
                yaw,
                scale,
            } => {
                let curb_z =
                    sidewalk_curb_local_z(placer.field, placer.site).unwrap_or(*fallback_curb_z);
                manifest_prop(
                    placer,
                    name,
                    id,
                    Vector3::new(*x, *y, curb_z + *dz),
                    *yaw,
                    *scale,
                );
            }
            KitOp::PropVariants {
                variants,
                fallback_curb_z,
                curb_relative,
                jitter_z,
            } => {
                if variants.is_empty() {
                    continue;
                }
                let seed = site_seed(placer.site);
                let kit = &variants[(seed as usize) % variants.len()];
                let curb_z = if *curb_relative {
                    Some(
                        sidewalk_curb_local_z(placer.field, placer.site)
                            .unwrap_or(*fallback_curb_z),
                    )
                } else {
                    None
                };
                for (i, item) in kit.iter().enumerate() {
                    let mut z = if let Some(cz) = curb_z {
                        cz + item.dz.unwrap_or(0.0)
                    } else {
                        item.z
                    };
                    if *jitter_z && curb_z.is_some() {
                        let jitter =
                            (((seed.wrapping_add(i as u64 * 13) % 9) as f32) / 8.0 - 0.5) * 0.8;
                        z += jitter;
                    }
                    manifest_prop(
                        placer,
                        &item.name,
                        &item.id,
                        Vector3::new(item.x, item.y, z),
                        item.yaw,
                        item.scale,
                    );
                }
            }
            KitOp::VillageWallRun {
                name,
                x,
                z_start,
                z_end,
            } => build_village_wall_run(placer, &wall_openings, name, *x, *z_start, *z_end),
            KitOp::RoadEdgeRoad {
                name,
                cobble,
                width_m,
                from_x,
                from_y,
                from_z,
                to_x,
                to_y,
                to_z,
                dir_x,
                dir_z,
            } => {
                let dir = match (dir_x, dir_z) {
                    (Some(dx), Some(dz)) => Some((*dx, *dz)),
                    _ => Some((0.0, -1.0)),
                };
                let Some(alley_start) = road_edge_local_from(
                    placer.field,
                    placer.site,
                    Vector3::new(*from_x, *from_y, *from_z),
                    dir,
                ) else {
                    continue;
                };
                build_connecting_road(
                    placer,
                    name,
                    *cobble,
                    *width_m,
                    alley_start,
                    Vector3::new(*to_x, *to_y, *to_z),
                );
            }
            KitOp::DryPalm {
                name,
                id,
                x,
                z,
                yaw,
            } => {
                let mut placed = Vec::new();
                spawn_dry_palm(placer, name, id, (*x, *z), *yaw, &mut placed);
            }
            KitOp::DryPalmVariants { variants } => {
                if variants.is_empty() {
                    continue;
                }
                let seed = site_seed(placer.site);
                let group = &variants[(seed as usize) % variants.len()];
                let mut placed = Vec::new();
                for palm in group {
                    spawn_dry_palm(
                        placer,
                        &palm.name,
                        &palm.id,
                        (palm.x, palm.z),
                        palm.yaw,
                        &mut placed,
                    );
                }
            }
            KitOp::GondolaCableway => execute_gondola_cableway(placer),
            KitOp::RiverWatermill => execute_river_watermill(placer),
            KitOp::RiverDock => execute_river_dock(placer),
            KitOp::WillowGrove => execute_willow_grove(placer),
            KitOp::OasisPalms => execute_oasis_palms(placer),
            KitOp::Noop => {}
            KitOp::Street(layout) => street::execute_street(placer, layout),
        }
    }
}

fn spawn_dry_palm(
    placer: &mut LandmarkPlacer<'_>,
    name: &str,
    id: &str,
    local: (f32, f32),
    yaw: f32,
    placed_local: &mut Vec<(f32, f32)>,
) {
    let radius = placer
        .catalog
        .prop(id)
        .map_or(0.0, |prop| prop.footprint_radius_m);
    let Some((lx, lz)) = find_dry_willow_local(
        placer.field,
        placer.site,
        local,
        placer.clearance_m,
        radius,
        placed_local,
    ) else {
        return;
    };
    placed_local.push((lx, lz));
    manifest_prop(placer, name, id, Vector3::new(lx, 0.0, lz), yaw, 1.0);
}

fn execute_gondola_cableway(placer: &mut LandmarkPlacer<'_>) {
    let (station_yaw, pylons) = gondola_cableway_plan(placer.field, placer.site);
    manifest_prop(
        placer,
        "GondolaStation",
        "pp_gondola_station",
        Vector3::ZERO,
        station_yaw,
        1.0,
    );
    let (sin_s, cos_s) = station_yaw.sin_cos();
    let bench_lx = -7.2 * cos_s + (-1.5) * sin_s;
    let bench_lz = -(-7.2) * sin_s + (-1.5) * cos_s;
    manifest_prop(
        placer,
        "BoardingBench",
        "pp_ski_rack_bench",
        Vector3::new(bench_lx, 0.0, bench_lz),
        station_yaw + std::f32::consts::FRAC_PI_2,
        1.0,
    );
    for (i, (lx, lz, yaw)) in pylons.into_iter().enumerate() {
        let pylon_id = if i == 1 {
            "pp_gondola_pylon"
        } else {
            "pp_gondola_pylon_bare"
        };
        manifest_prop(
            placer,
            &format!("GondolaPylon{i}"),
            pylon_id,
            Vector3::new(lx, 0.0, lz),
            yaw,
            1.0,
        );
    }
}

fn dock_tree_partner_id(water: &pp_theme::Water) -> &str {
    if !water.dock_tree_pair_id.is_empty() {
        return water.dock_tree_pair_id.as_str();
    }
    if water.dock_tree_id == "pp_palm_oasis_2" {
        "pp_palm_oasis_1"
    } else {
        "pp_willow_1"
    }
}

fn river_edge_tree_uses_dry_bank(placer: &LandmarkPlacer<'_>, id: &str) -> bool {
    if matches!(id, "pp_willow_1" | "pp_willow_2") {
        return true;
    }
    let water = &placer.theme.water;
    id == water.dock_tree_id.as_str()
        || (!water.dock_tree_pair_id.is_empty() && id == water.dock_tree_pair_id.as_str())
}

fn spawn_river_edge_prop(
    placer: &mut LandmarkPlacer<'_>,
    name: &str,
    id: &str,
    bank: &NearestRiverBank,
    from_center_m: f32,
    along_flow_m: f32,
    yaw: f32,
) {
    let wx = bank.center_x + bank.to_site_x * from_center_m + bank.flow_x * along_flow_m;
    let wz = bank.center_z + bank.to_site_z * from_center_m + bank.flow_z * along_flow_m;
    let (mut lx, mut lz) = world_to_site_local_xz(placer.site, wx, wz);
    if river_edge_tree_uses_dry_bank(placer, id) {
        let radius = placer
            .catalog
            .prop(id)
            .map_or(0.0, |prop| prop.footprint_radius_m);
        let Some((dry_lx, dry_lz)) = find_dry_willow_local(
            placer.field,
            placer.site,
            (lx, lz),
            placer.clearance_m,
            radius,
            &[],
        ) else {
            return;
        };
        lx = dry_lx;
        lz = dry_lz;
    }
    manifest_prop(placer, name, id, Vector3::new(lx, 0.0, lz), yaw, 1.0);
}

fn execute_river_watermill(placer: &mut LandmarkPlacer<'_>) {
    if let Some(bank) = nearest_river_bank(placer.field, placer.site.x, placer.site.z, 60.0) {
        let half_w = bank.width_m * 0.5;
        let mill_x = bank.center_x + bank.to_site_x * (half_w + 2.2);
        let mill_z = bank.center_z + bank.to_site_z * (half_w + 2.2);
        let mill_y = bank.water_y + 0.45;
        let mill_yaw = bank.to_site_z.atan2(-bank.to_site_x);
        spawn_world_prop(
            placer,
            "Mill",
            "pp_watermill",
            mill_x,
            mill_y,
            mill_z,
            mill_yaw,
            1.0,
        );
        let yard_x = mill_x + bank.to_site_x * 2.5;
        let yard_z = mill_z + bank.to_site_z * 2.5;
        let (yard_lx, yard_lz) = world_to_site_local_xz(placer.site, yard_x, yard_z);
        connect_to_main_road(
            placer,
            "MillDriveway",
            false,
            3.8,
            Vector3::new(yard_lx, 0.0, yard_lz),
            None,
        );
        spawn_river_edge_prop(
            placer,
            "Willow",
            "pp_willow_1",
            &bank,
            half_w + 1.8,
            9.5,
            0.3,
        );
        for (i, (off_bank, along)) in [(0.7_f32, -7.5_f32), (1.3, -6.0), (0.8, 6.5), (1.4, 8.0)]
            .iter()
            .enumerate()
        {
            spawn_river_edge_prop(
                placer,
                &format!("Reeds{i}"),
                "pp_reeds",
                &bank,
                half_w + *off_bank,
                *along,
                i as f32 * 0.45,
            );
        }
        return;
    }

    connect_to_main_road(
        placer,
        "MillDriveway",
        false,
        3.8,
        Vector3::new(6.0, 0.0, 0.0),
        None,
    );
    manifest_prop(
        placer,
        "Mill",
        "pp_watermill",
        Vector3::new(8.0, 0.0, 0.0),
        -std::f32::consts::FRAC_PI_2,
        1.0,
    );
    let wall_meta = CatalogKitWallMeta(placer.catalog);
    let mut wall_openings = KitWallOpenings::default();
    wall_openings.push_connect_road(6.0, 0.0, 3.8, None, None);
    wall_openings.push_door_prop(
        &wall_meta,
        "pp_watermill",
        8.0,
        0.0,
        -std::f32::consts::FRAC_PI_2,
        1.0,
    );
    build_stone_wall_run(
        placer,
        &wall_openings,
        "Wall",
        Vector3::new(4.0, 0.0, -6.0),
        0.0,
        1.0,
        3,
    );
    manifest_prop(
        placer,
        "Willow",
        "pp_willow_1",
        Vector3::new(2.0, 0.0, 7.0),
        0.3,
        1.0,
    );
    reeds_cluster(placer, "Reeds", 0.5, 9.0);
}

fn execute_river_dock(placer: &mut LandmarkPlacer<'_>) {
    if let Some(bank) = nearest_river_bank(
        placer.field,
        placer.site.x,
        placer.site.z,
        RIVER_DOCK_MAX_RIVER_DIST_M,
    ) {
        let half_w = bank.width_m * 0.5;
        let bank_x = bank.center_x + bank.to_site_x * (half_w - 0.5);
        let bank_z = bank.center_z + bank.to_site_z * (half_w - 0.5);
        let dock_yaw = bank.to_site_x.atan2(bank.to_site_z);
        spawn_world_prop(
            placer,
            "Dock",
            "pp_dock_boat",
            bank_x,
            bank.water_y,
            bank_z,
            dock_yaw,
            1.0,
        );
        let abut_x = bank.center_x + bank.to_site_x * (half_w + 2.2);
        let abut_z = bank.center_z + bank.to_site_z * (half_w + 2.2);
        let (abut_lx, abut_lz) = world_to_site_local_xz(placer.site, abut_x, abut_z);
        connect_to_main_road(
            placer,
            "DockLane",
            false,
            3.8,
            Vector3::new(abut_lx, 0.0, abut_lz),
            None,
        );
        let tree_b = placer.theme.water.dock_tree_id.as_str();
        let tree_a = dock_tree_partner_id(&placer.theme.water);
        spawn_river_edge_prop(placer, "WillowA", tree_a, &bank, half_w + 2.0, -7.5, 0.35);
        spawn_river_edge_prop(placer, "WillowB", tree_b, &bank, half_w + 2.2, 7.5, 0.9);
        for (i, (off_bank, along)) in [
            (0.6_f32, -4.5_f32),
            (1.2, -3.2),
            (0.7, 4.2),
            (1.4, 5.5),
            (0.9, 9.0),
        ]
        .iter()
        .enumerate()
        {
            spawn_river_edge_prop(
                placer,
                &format!("Reeds{i}"),
                "pp_reeds",
                &bank,
                half_w + *off_bank,
                *along,
                i as f32 * 0.4,
            );
        }
        return;
    }

    if let Some(shore) = water_table_shoreline(placer.field, placer.site) {
        spawn_world_prop(
            placer,
            "Dock",
            "pp_dock_boat",
            shore.shore_x,
            shore.water_y,
            shore.shore_z,
            shore.dock_yaw,
            1.0,
        );
        let landing_local = Vector3::new(0.0, 0.0, shore.landing_local_z);
        if let Some(start_local) =
            road_edge_local_from(placer.field, placer.site, landing_local, Some((0.0, -1.0)))
                .or_else(|| road_edge_local_from(placer.field, placer.site, landing_local, None))
        {
            build_connecting_road(placer, "DockLane", false, 3.8, start_local, landing_local);
        }
        for (i, (along_x, shore_off_z)) in [
            (-11.5_f32, -0.2_f32),
            (-8.2, 0.15),
            (-5.4, -0.15),
            (5.6, -0.1),
            (8.6, 0.2),
            (11.8, -0.25),
        ]
        .iter()
        .enumerate()
        {
            let flank_lz = probe_water_table_crossing_local_z(
                placer.field,
                placer.site,
                shore.water_y,
                *along_x,
                shore.probe_start_local_z,
                shore.probe_end_local_z,
            )
            .unwrap_or(shore.shore_local_z);
            manifest_prop(
                placer,
                &format!("Reeds{i}"),
                "pp_reeds",
                Vector3::new(*along_x, 0.0, flank_lz + *shore_off_z),
                i as f32 * 0.55,
                1.0,
            );
        }
        return;
    }

    connect_to_main_road(
        placer,
        "DockLane",
        false,
        3.8,
        Vector3::new(4.0, 0.0, 0.0),
        None,
    );
    manifest_prop(
        placer,
        "Dock",
        "pp_dock_boat",
        Vector3::new(6.0, 0.0, 0.0),
        -std::f32::consts::FRAC_PI_2,
        1.0,
    );
    let dock_tree = placer.theme.water.dock_tree_id.as_str();
    manifest_prop(
        placer,
        "Willow",
        dock_tree,
        Vector3::new(-2.0, 0.0, 5.0),
        0.6,
        1.0,
    );
    reeds_cluster(placer, "Reeds", 3.0, -3.0);
}

fn execute_willow_grove(placer: &mut LandmarkPlacer<'_>) {
    let mut placed_local: Vec<(f32, f32)> = Vec::new();
    for (name, id, x, z, yaw) in [
        ("WillowA", "pp_willow_1", -4.0_f32, 0.0_f32, 0.2_f32),
        ("WillowB", "pp_willow_2", 5.0_f32, 4.0_f32, 0.7_f32),
    ] {
        let radius = placer
            .catalog
            .prop(id)
            .map_or(0.0, |prop| prop.footprint_radius_m);
        let Some((lx, lz)) = find_dry_willow_local(
            placer.field,
            placer.site,
            (x, z),
            placer.clearance_m,
            radius,
            &placed_local,
        ) else {
            continue;
        };
        placed_local.push((lx, lz));
        manifest_prop(placer, name, id, Vector3::new(lx, 0.0, lz), yaw, 1.0);
    }
    reeds_cluster(placer, "ReedsA", -1.0, 8.0);
    reeds_cluster(placer, "ReedsB", 3.5, -5.0);
    reeds_cluster(placer, "ReedsC", 8.0, 2.0);
}

fn execute_oasis_palms(placer: &mut LandmarkPlacer<'_>) {
    let seed = site_seed(placer.site);
    let yaw_base = ((seed % 64) as f32 / 64.0) * std::f32::consts::TAU;
    let mut placed_local: Vec<(f32, f32)> = Vec::new();
    let specs: [(&str, &str, (f32, f32), f32); 5] = [
        ("PalmA", "pp_palm_oasis_1", (-1.5, -10.0), 0.25),
        ("PalmB", "pp_palm_oasis_2", (1.2, -4.2), 1.15),
        ("PalmC", "pp_palm_oasis_1", (-2.0, 1.4), 2.20),
        ("PalmD", "pp_palm_oasis_2", (0.8, 6.8), 3.35),
        ("PalmE", "pp_palm_oasis_1", (-1.2, 11.8), 4.60),
    ];
    for (name, id, local, yaw_off) in specs {
        spawn_dry_palm(
            placer,
            name,
            id,
            local,
            yaw_base + yaw_off,
            &mut placed_local,
        );
    }

    const REED_ALONG: [f32; 6] = [-12.0, -7.2, -2.6, 2.4, 7.0, 11.8];
    let shore_pts = road_edge_local_from(placer.field, placer.site, Vector3::ZERO, None)
        .map(|edge| (edge.x, edge.z))
        .map(|edge_local| {
            oasis_shoreline_reed_locals(placer.field, placer.site, edge_local, &REED_ALONG)
        })
        .unwrap_or_default();
    if !shore_pts.is_empty() {
        for (i, (lx, lz)) in shore_pts.into_iter().enumerate() {
            manifest_prop(
                placer,
                &format!("ShoreReeds{i}A"),
                "pp_reeds",
                Vector3::new(lx, 0.0, lz),
                i as f32 * 0.55,
                1.0,
            );
            manifest_prop(
                placer,
                &format!("ShoreReeds{i}B"),
                "pp_reeds",
                Vector3::new(lx + 0.6, 0.0, lz + 0.8),
                i as f32 * 0.55 + 0.8,
                1.0,
            );
        }
    } else {
        reeds_cluster(placer, "ReedsA", -2.0, -6.0);
        reeds_cluster(placer, "ReedsB", -3.0, 1.5);
        reeds_cluster(placer, "ReedsC", -2.0, 8.0);
    }
}
