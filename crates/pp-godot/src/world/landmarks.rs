//! Landmarks the rider can aim at along the course.
//!
//! The places come from [`pp_world::place_landmarks`].

use godot::classes::MeshInstance3D;
use godot::obj::Gd;
use godot::prelude::*;
use pp_course::Course;
use pp_world::{
    AnimalSpecies, LandmarkRequest, ObstacleDisc, PastureBounds, PlacedLandmark, SiteKind,
    place_landmarks,
};
use serde::Deserialize;

use crate::assets::Catalog;
use crate::theme::Theme;
use crate::world::animals;
use crate::world::terrain::Field;

#[derive(Deserialize)]
struct ThemeLandmarkFile {
    #[serde(default)]
    landmarks: Vec<ThemeLandmarkEntry>,
}

#[derive(Deserialize)]
struct ThemeLandmarkEntry {
    id: String,
    #[serde(default = "default_landmark_enabled")]
    enabled: bool,
    footprint_m: f32,
    road_m: f32,
    site: String,
    #[serde(default = "default_landmark_rarity")]
    rarity: f32,
    #[serde(default)]
    spans_road: bool,
}

fn default_landmark_enabled() -> bool {
    true
}

fn default_landmark_rarity() -> f32 {
    1.0
}

fn parse_site_kind(site: &str) -> SiteKind {
    match site {
        "bend" => SiteKind::Bend,
        "vista" => SiteKind::Vista,
        "roadside" => SiteKind::Roadside,
        "crest" => SiteKind::Crest,
        "summit" => SiteKind::Summit,
        "valley" => SiteKind::Valley,
        _ => SiteKind::Straight,
    }
}

fn theme_json_text(theme_name: &str) -> Option<&'static str> {
    match theme_name {
        "alpine" => Some(include_str!("../../../../godot/themes/alpine.json")),
        "desert" => Some(include_str!("../../../../godot/themes/desert.json")),
        "farmland" => Some(include_str!("../../../../godot/themes/farmland.json")),
        "jungle" => Some(include_str!("../../../../godot/themes/jungle.json")),
        _ => None,
    }
}

fn merge_theme_landmarks(
    mut defaults: Vec<LandmarkRequest>,
    entries: &[ThemeLandmarkEntry],
) -> Vec<LandmarkRequest> {
    if !entries.iter().any(|entry| entry.enabled) {
        return defaults;
    }
    for entry in entries {
        if !entry.enabled {
            defaults.retain(|req| req.id != entry.id);
            continue;
        }
        let req = LandmarkRequest {
            id: entry.id.clone(),
            footprint_m: entry.footprint_m,
            road_m: entry.road_m,
            site: parse_site_kind(&entry.site),
            rarity: entry.rarity,
            spans_road: entry.spans_road,
        };
        if let Some(existing) = defaults.iter_mut().find(|item| item.id == entry.id) {
            *existing = req;
        } else {
            defaults.push(req);
        }
    }
    defaults
}

pub(crate) fn requests_for_theme(theme_name: &str) -> Vec<LandmarkRequest> {
    let defaults: Vec<LandmarkRequest> = kinds_for(theme_name)
        .into_iter()
        .map(|kind| LandmarkRequest {
            id: kind.id.to_owned(),
            footprint_m: kind.footprint_m,
            road_m: kind.road_m,
            site: kind.site,
            rarity: kind.rarity,
            spans_road: kind.spans_road,
        })
        .collect();
    let Some(text) = theme_json_text(theme_name) else {
        return defaults;
    };
    let Ok(parsed) = serde_json::from_str::<ThemeLandmarkFile>(text) else {
        return defaults;
    };
    merge_theme_landmarks(defaults, &parsed.landmarks)
}

struct Kind {
    id: &'static str,
    footprint_m: f32,
    road_m: f32,
    site: SiteKind,
    rarity: f32,
    spans_road: bool,
}

fn kinds_for(theme: &str) -> Vec<Kind> {
    if theme == "farmland" {
        return vec![
            Kind {
                id: "barn",
                footprint_m: 16.0,
                road_m: 26.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "silo_row",
                footprint_m: 18.0,
                road_m: 38.0,
                site: SiteKind::Straight,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "farmstead",
                footprint_m: 24.0,
                road_m: 44.0,
                site: SiteKind::Straight,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "pasture",
                footprint_m: 18.0,
                road_m: 28.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "windmill",
                footprint_m: 10.0,
                road_m: 20.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "hay_yard",
                footprint_m: 14.0,
                road_m: 18.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
        ];
    }
    if theme == "desert" {
        return vec![
            Kind {
                id: "ruins",
                footprint_m: 22.0,
                road_m: 70.0,
                site: SiteKind::Vista,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "cactus",
                footprint_m: 10.0,
                road_m: 15.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "cactus_b",
                footprint_m: 10.0,
                road_m: 18.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "wreck",
                footprint_m: 8.0,
                road_m: 14.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "tower",
                footprint_m: 14.0,
                road_m: 22.0,
                site: SiteKind::Crest,
                rarity: 1.0,
                spans_road: false,
            },
            Kind {
                id: "arch",
                footprint_m: 8.0,
                road_m: 8.0,
                site: SiteKind::Straight,
                rarity: 1.0,
                spans_road: true,
            },
        ];
    }
    vec![
        Kind {
            id: "village",
            footprint_m: 42.0,
            road_m: 64.0,
            site: SiteKind::Straight,
            rarity: 1.0,
            spans_road: false,
        },
        Kind {
            id: "mill",
            footprint_m: 12.0,
            road_m: 36.0,
            site: SiteKind::Valley,
            rarity: 1.0,
            spans_road: false,
        },
        Kind {
            id: "meadow",
            footprint_m: 15.0,
            road_m: 24.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        Kind {
            id: "herd",
            footprint_m: 15.0,
            road_m: 24.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        Kind {
            id: "camp",
            footprint_m: 10.0,
            road_m: 14.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        Kind {
            id: "sign",
            footprint_m: 4.0,
            road_m: 13.0,
            site: SiteKind::Roadside,
            rarity: 1.0,
            spans_road: false,
        },
        Kind {
            id: "tower",
            footprint_m: 16.0,
            road_m: 22.0,
            site: SiteKind::Crest,
            rarity: 1.0,
            spans_road: false,
        },
    ]
}

/// Choose sites and level pads into `field` before the ground mesh is built.
pub fn prepare(course: &Course, field: &mut Field, theme: &Theme) -> Vec<PlacedLandmark> {
    let requests = requests_for_theme(&theme.name);
    let mut placed = place_landmarks(course, theme.seed, &requests, field);
    for site in &mut placed {
        if site.id == "waterfall" {
            site.pad = None;
        }
    }
    let pads: Vec<(f32, f32, f32, f32)> = placed.iter().filter_map(|site| site.pad).collect();
    field.set_pads(pads);
    placed
}

/// Minimum clearance from road centreline to the outer edge of any non-spanning landmark prop:
/// 4.5 m road ribbon half-width + 3.0 m verge/shoulder buffer.
pub(crate) const ROAD_CORRIDOR_CLEARANCE_M: f32 = 7.5;

/// World-space `(x, z)` of a child prop offset inside a landmark site rotated by `site.yaw`.
#[must_use]
pub(crate) fn child_world_xz(site: &PlacedLandmark, local_x: f32, local_z: f32) -> (f32, f32) {
    let (sin_y, cos_y) = site.yaw.sin_cos();
    (
        site.x + local_x * cos_y + local_z * sin_y,
        site.z - local_x * sin_y + local_z * cos_y,
    )
}

/// Hard road-corridor invariant: non-spanning landmark props must never encroach on the road or shoulder.
#[must_use]
pub(crate) fn child_clears_road(field: &Field, wx: f32, wz: f32, footprint_radius_m: f32) -> bool {
    field.road_segment_distance(wx, wz) >= ROAD_CORRIDOR_CLEARANCE_M + footprint_radius_m.max(0.0)
}

struct LandmarkPlacer<'a> {
    catalog: &'a Catalog,
    field: &'a Field,
    site: &'a PlacedLandmark,
    spans_road: bool,
    root: &'a mut Gd<Node3D>,
}

/// Build the landmark meshes. Pads are already in `field`.
pub fn spawn(
    parent: &mut Gd<Node3D>,
    _course: &Course,
    field: &Field,
    _theme: &Theme,
    placed: &[PlacedLandmark],
    catalog: &Catalog,
) {
    let mut group = Node3D::new_alloc();
    group.set_name("Landmarks");
    for (index, site) in placed.iter().enumerate() {
        spawn_site(&mut group, site, index, field, _theme, catalog);
    }
    parent.add_child(&group);
}

/// One landmark site for incremental staging upload.
pub(crate) fn spawn_site(
    group: &mut Gd<Node3D>,
    site: &PlacedLandmark,
    index: usize,
    field: &Field,
    _theme: &Theme,
    catalog: &Catalog,
) {
    spawn_one(group, site, index, field, catalog);
    godot_print!(
        "PENGUIN_PASS_LANDMARK id={} dist={:.0} x={:.1} z={:.1} yaw={:.2}",
        site.id,
        site.distance_m,
        site.x,
        site.z,
        site.yaw
    );
}

fn spawn_one(
    parent: &mut Gd<Node3D>,
    site: &PlacedLandmark,
    index: usize,
    field: &Field,
    catalog: &Catalog,
) {
    let mut root = Node3D::new_alloc();
    root.set_name(&format!("Landmark_{}_{index}", site.id));
    root.set_position(Vector3::new(site.x, site.ground_y, site.z));
    root.set_rotation(Vector3::new(0.0, site.yaw, 0.0));
    root.set_meta("reveal_m", &site.reveal_m.to_variant());
    let spans_road = matches!(site.id.as_str(), "arch");
    let mut placer = LandmarkPlacer {
        catalog,
        field,
        site,
        spans_road,
        root: &mut root,
    };
    match site.id.as_str() {
        "village" => build_village_models(&mut placer),
        "mill" => build_mill(&mut placer),
        "statue" => build_statue(&mut placer),
        "arch" => build_arch(&mut placer),
        "meadow" | "herd" | "animals" => build_animals(&mut placer),
        "camp" => build_camp(&mut placer),
        "sign" => {
            manifest_prop(
                &mut placer,
                "Milestone",
                "pp_milestone",
                Vector3::ZERO,
                0.0,
                1.0,
            );
        }
        "tower" => build_castle(&mut placer),
        "waterfall" => build_waterfall_models(&mut placer),
        "cactus" | "cactus_b" => build_cacti(&mut placer),
        "ruins" | "temple" => build_temple_models(&mut placer),
        "ruin" => build_ruin(&mut placer),
        "wreck" => build_wreck(&mut placer),
        "barn" => build_barn(&mut placer),
        "silo_row" => build_silo_row(&mut placer),
        "farmstead" => build_farmstead(&mut placer),
        "pasture" => build_pasture(&mut placer),
        "windmill" => build_windmill(&mut placer),
        "hay_yard" => build_hay_yard(&mut placer),
        "abandoned_barn" => build_abandoned_barn(&mut placer),
        "abandoned_house" => build_abandoned_house(&mut placer),
        "abandoned_wooden_house" => build_abandoned_wooden_house(&mut placer),
        "abandoned_shed" => build_abandoned_shed(&mut placer),
        "abandoned_farmstead" => build_abandoned_farmstead(&mut placer),
        "hut" => {
            manifest_prop(&mut placer, "Hut", "pp_hut", Vector3::ZERO, 0.0, 1.0);
        }
        "bridge" => {}
        _ => {}
    }
    parent.add_child(&root);
}

#[derive(Copy, Clone)]
struct TileSpec {
    asset_id: &'static str,
    step: f32,
    end_post_id: Option<&'static str>,
}

const FENCE_TILE: TileSpec = TileSpec {
    asset_id: "pp_fence",
    step: 4.0,
    end_post_id: Some("pp_fence_post"),
};
const ABANDONED_FENCE_TILE: TileSpec = TileSpec {
    asset_id: "pp_abandoned_fence",
    step: 4.0,
    end_post_id: None,
};
const STONE_WALL_TILE: TileSpec = TileSpec {
    asset_id: "pp_stone_wall",
    step: 6.0,
    end_post_id: None,
};
const ABANDONED_WALL_TILE: TileSpec = TileSpec {
    asset_id: "pp_abandoned_wall",
    step: 6.0,
    end_post_id: None,
};

fn manifest_prop(
    placer: &mut LandmarkPlacer<'_>,
    name: &str,
    id: &str,
    position: Vector3,
    yaw: f32,
    scale: f32,
) {
    let Some(prop) = placer.catalog.prop(id) else {
        godot_error!("Penguin Pass: manifest prop missing {id}");
        return;
    };
    let (wx, wz) = child_world_xz(placer.site, position.x, position.z);
    if !placer.spans_road
        && !child_clears_road(placer.field, wx, wz, prop.footprint_radius_m * scale)
    {
        return;
    }
    let ground_delta = if placer.spans_road {
        0.0
    } else {
        placer.field.height(wx, wz) - placer.site.ground_y
    };
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_mesh(&prop.mesh);
    node.set_position(Vector3::new(
        position.x,
        position.y + ground_delta + prop.lift,
        position.z,
    ));
    node.set_rotation(Vector3::new(0.0, yaw, 0.0));
    node.set_scale(Vector3::new(scale, scale, scale));
    placer.root.add_child(&node);
}

fn build_tiled_run(
    placer: &mut LandmarkPlacer<'_>,
    prefix: &str,
    spec: TileSpec,
    start: Vector3,
    dir_x: f32,
    dir_z: f32,
    count: usize,
) {
    let step = spec.step;
    let len = (dir_x * dir_x + dir_z * dir_z).sqrt();
    let (dx, dz) = if len > f32::EPSILON {
        (dir_x / len, dir_z / len)
    } else {
        (1.0, 0.0)
    };
    let yaw = (-dz).atan2(dx);
    for i in 0..count {
        let along = step * (i as f32 + 0.5);
        manifest_prop(
            placer,
            &format!("{prefix}{i}"),
            spec.asset_id,
            Vector3::new(start.x + dx * along, start.y, start.z + dz * along),
            yaw,
            1.0,
        );
    }
    if let Some(post_id) = spec.end_post_id {
        manifest_prop(placer, &format!("{prefix}PostA"), post_id, start, yaw, 1.0);
        manifest_prop(
            placer,
            &format!("{prefix}PostB"),
            post_id,
            Vector3::new(
                start.x + dx * step * count as f32,
                start.y,
                start.z + dz * step * count as f32,
            ),
            yaw,
            1.0,
        );
    }
}

fn build_fence_run(
    placer: &mut LandmarkPlacer<'_>,
    prefix: &str,
    start: Vector3,
    dir_x: f32,
    dir_z: f32,
    count: usize,
) {
    build_tiled_run(placer, prefix, FENCE_TILE, start, dir_x, dir_z, count);
}

fn build_fence_pen(
    placer: &mut LandmarkPlacer<'_>,
    prefix: &str,
    cols: usize,
    rows: usize,
    gate_col: Option<usize>,
) {
    let step = FENCE_TILE.step;
    let w = cols as f32 * step;
    let d = rows as f32 * step;
    let half_w = w * 0.5;
    let half_d = d * 0.5;
    let south = Vector3::new(-half_w, 0.0, half_d);
    if let Some(gate) = gate_col {
        if gate > 0 {
            build_fence_run(placer, &format!("{prefix}S"), south, 1.0, 0.0, gate);
        }
        if gate + 1 < cols {
            let skip = step * (gate as f32 + 1.0);
            build_fence_run(
                placer,
                &format!("{prefix}Sg"),
                Vector3::new(south.x + skip, south.y, south.z),
                1.0,
                0.0,
                cols - gate - 1,
            );
        }
    } else {
        build_fence_run(placer, &format!("{prefix}S"), south, 1.0, 0.0, cols);
    }
    build_fence_run(
        placer,
        &format!("{prefix}N"),
        Vector3::new(-half_w, 0.0, -half_d),
        1.0,
        0.0,
        cols,
    );
    build_fence_run(
        placer,
        &format!("{prefix}W"),
        Vector3::new(-half_w, 0.0, -half_d),
        0.0,
        1.0,
        rows,
    );
    build_fence_run(
        placer,
        &format!("{prefix}E"),
        Vector3::new(half_w, 0.0, -half_d),
        0.0,
        1.0,
        rows,
    );
}

fn build_stone_wall_run(
    placer: &mut LandmarkPlacer<'_>,
    prefix: &str,
    start: Vector3,
    dir_x: f32,
    dir_z: f32,
    count: usize,
) {
    build_tiled_run(placer, prefix, STONE_WALL_TILE, start, dir_x, dir_z, count);
}

fn wheat_cluster(placer: &mut LandmarkPlacer<'_>, prefix: &str, x: f32, z: f32, yaw: f32) {
    for (i, (ox, oz)) in [(0.0, 0.0), (1.2, 0.8), (-0.9, 1.1), (1.5, -0.6)]
        .iter()
        .enumerate()
    {
        manifest_prop(
            placer,
            &format!("{prefix}{i}"),
            "pp_wheat",
            Vector3::new(x + ox, 0.0, z + oz),
            yaw + i as f32 * 0.3,
            1.65,
        );
    }
}

fn build_village_wall_run(
    placer: &mut LandmarkPlacer<'_>,
    prefix: &str,
    x: f32,
    z_start: f32,
    z_end: f32,
) {
    const TILE_M: f32 = 6.0;
    const WALL_YAW: f32 = std::f32::consts::FRAC_PI_2;
    let mut index = 0usize;
    let mut z = z_start;
    while z < z_end - TILE_M * 0.25 {
        manifest_prop(
            placer,
            &format!("{prefix}{index}"),
            "pp_stone_wall",
            Vector3::new(x, 0.0, z + TILE_M * 0.5),
            WALL_YAW,
            1.0,
        );
        z += TILE_M;
        index += 1;
    }
}

fn build_village_models(placer: &mut LandmarkPlacer<'_>) {
    const HOUSE_IDS: [&str; 4] = ["pp_house_1", "pp_house_2", "pp_farmhouse", "pp_winery"];
    const HOUSE_X: f32 = 12.5;
    const LANE_Z: [f32; 4] = [-21.0, -7.0, 7.0, 21.0];

    let mut pick = 0usize;
    for (lane_i, &z) in LANE_Z.iter().enumerate() {
        for side in [-1.0_f32, 1.0] {
            let id = HOUSE_IDS[pick % HOUSE_IDS.len()];
            pick += 1;
            let yaw = if side < 0.0 {
                std::f32::consts::FRAC_PI_2 + lane_i as f32 * 0.04
            } else {
                -std::f32::consts::FRAC_PI_2 - lane_i as f32 * 0.04
            };
            manifest_prop(
                placer,
                &format!("House{lane_i}_{}", if side < 0.0 { "L" } else { "R" }),
                id,
                Vector3::new(side * HOUSE_X, 0.0, z),
                yaw,
                1.0,
            );
        }
    }

    manifest_prop(
        placer,
        "Church",
        "pp_church",
        Vector3::new(0.0, 0.0, 32.0),
        0.15,
        1.0,
    );
    manifest_prop(
        placer,
        "Fountain",
        "pp_fountain",
        Vector3::new(0.0, 0.0, 4.0),
        0.35,
        1.0,
    );
    build_village_wall_run(placer, "WallL", -5.5, -24.0, 24.0);
    build_village_wall_run(placer, "WallR", 5.5, -24.0, 24.0);
    for (i, (x, z)) in [(-14.0, -18.0), (14.5, 16.0), (-13.0, 12.0)]
        .iter()
        .enumerate()
    {
        manifest_prop(
            placer,
            &format!("Tree{i}"),
            if i % 2 == 0 {
                "pp_broadleaf_1"
            } else {
                "pp_broadleaf_2"
            },
            Vector3::new(*x, 0.0, *z),
            i as f32 * 0.5,
            1.0,
        );
    }
    super::crowds::spawn_village_crowd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        site_seed(placer.site) ^ 0x5649_4C4C,
    );
}

fn build_mill(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(placer, "Mill", "pp_winery", Vector3::ZERO, 0.2, 1.0);
    build_stone_wall_run(placer, "Wall", Vector3::new(-9.0, 0.0, -6.0), 0.0, 1.0, 4);
    manifest_prop(
        placer,
        "Tree",
        "pp_broadleaf_1",
        Vector3::new(8.0, 0.0, 4.0),
        0.4,
        1.0,
    );
}

fn build_statue(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Crag",
        "pp_rock_crag_granite",
        Vector3::new(0.0, 0.0, 1.0),
        0.1,
        1.15,
    );
    manifest_prop(
        placer,
        "Cliff",
        "pp_cliff_granite_a",
        Vector3::new(-6.0, 0.0, -2.0),
        0.5,
        0.9,
    );
    build_stone_wall_run(placer, "Plinth", Vector3::new(-3.0, 0.0, 5.0), 1.0, 0.0, 3);
}

fn build_arch(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(placer, "Arch", "pp_desert_arch", Vector3::ZERO, 0.0, 1.0);
}

fn site_seed(site: &PlacedLandmark) -> u64 {
    let mut hash: u64 = 0x517C_C1B7_2722_0A95;
    for value in [
        u64::from(site.x.to_bits()),
        u64::from(site.z.to_bits()),
        site.distance_m.to_bits(),
    ] {
        hash = hash.wrapping_mul(0x9E37_79B9_7F4A_7C15) ^ value;
    }
    for byte in site.id.as_bytes() {
        hash = hash.wrapping_mul(0x9E37_79B9_7F4A_7C15) ^ u64::from(*byte);
    }
    hash
}

fn build_animals(placer: &mut LandmarkPlacer<'_>) {
    build_fence_pen(placer, "Pen", 7, 5, Some(3));
    manifest_prop(
        placer,
        "Fountain",
        "pp_fountain",
        Vector3::new(0.0, 0.0, 0.0),
        0.2,
        1.0,
    );
    manifest_prop(
        placer,
        "FlowersA",
        "pp_flowers_alpine_a",
        Vector3::new(-4.0, 0.0, 3.0),
        0.3,
        1.0,
    );
    manifest_prop(
        placer,
        "FlowersB",
        "pp_flowers_alpine_b",
        Vector3::new(3.5, 0.0, -2.5),
        0.8,
        1.0,
    );
    manifest_prop(
        placer,
        "Tree",
        "pp_broadleaf_2",
        Vector3::new(6.0, 0.0, 5.0),
        0.5,
        1.0,
    );
    let species: &[AnimalSpecies] = if placer.site.id == "herd" {
        &[
            AnimalSpecies::CowBrown,
            AnimalSpecies::CowBrown,
            AnimalSpecies::CowHolstein,
            AnimalSpecies::CowBrown,
            AnimalSpecies::CowHolstein,
        ]
    } else {
        &[
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::CowBrown,
            AnimalSpecies::CowBrown,
        ]
    };
    let bounds = PastureBounds {
        min_x: -12.6,
        max_x: 12.6,
        min_z: -8.6,
        max_z: 8.6,
        obstacles: vec![
            ObstacleDisc {
                x: 0.0,
                z: 0.0,
                radius_m: 2.4,
            },
            ObstacleDisc {
                x: 6.0,
                z: 5.0,
                radius_m: 1.8,
            },
        ],
    };
    animals::spawn_herd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        site_seed(placer.site),
        species,
        bounds,
    );
}

fn build_camp(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Hut",
        "pp_hut",
        Vector3::new(-2.0, 0.0, 0.5),
        0.35,
        1.0,
    );
    manifest_prop(
        placer,
        "Rocks",
        "pp_rock_cluster_granite",
        Vector3::new(3.5, 0.0, -1.0),
        0.8,
        1.0,
    );
    manifest_prop(
        placer,
        "PineA",
        "pp_pine_1",
        Vector3::new(-5.0, 0.0, 4.0),
        0.2,
        1.0,
    );
    manifest_prop(
        placer,
        "PineB",
        "pp_pine_2",
        Vector3::new(5.5, 0.0, 3.0),
        1.1,
        1.0,
    );
}

fn build_cacti(placer: &mut LandmarkPlacer<'_>) {
    let models = [
        ("SaguaroA", "pp_saguaro_1", -3.0_f32, 0.0, 0.0),
        ("SaguaroB", "pp_saguaro_2", 1.5, 2.0, 0.4),
        ("SaguaroC", "pp_saguaro_1", 4.0, -1.0, 0.9),
        ("Sage", "pp_desert_sage", -1.0, 4.0, 0.2),
        ("Rock", "pp_rock_block_a_sandstone", 3.0, 5.0, 1.4),
    ];
    for (name, id, x, z, yaw) in models {
        manifest_prop(placer, name, id, Vector3::new(x, 0.0, z), yaw, 1.0);
    }
}

fn build_ruin(placer: &mut LandmarkPlacer<'_>) {
    for (i, (id, x, z, yaw, scale)) in [
        ("pp_rock_crag_sandstone", -6.0_f32, 0.0, 0.0, 1.0),
        ("pp_cliff_sandstone_a", -2.0, 2.0, 0.9, 0.75),
        ("pp_rock_slab_sandstone", 3.0, -1.0, 0.2, 1.05),
        ("pp_stone_wall", 6.5, 2.5, 1.4, 1.0),
    ]
    .iter()
    .enumerate()
    {
        manifest_prop(
            placer,
            &format!("Ruin{i}"),
            id,
            Vector3::new(*x, 0.0, *z),
            *yaw,
            *scale,
        );
    }
}

fn build_wreck(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "RockA",
        "pp_rock_block_b_sandstone",
        Vector3::new(0.0, 0.0, 0.0),
        0.6,
        1.1,
    );
    manifest_prop(
        placer,
        "RockB",
        "pp_rock_cluster_sandstone",
        Vector3::new(2.5, 0.0, 1.2),
        1.2,
        0.95,
    );
}

fn build_castle(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Keep",
        "pp_cliff_granite_b",
        Vector3::new(0.0, 0.0, 2.0),
        0.2,
        1.0,
    );
    manifest_prop(
        placer,
        "FlankL",
        "pp_cliff_granite_a",
        Vector3::new(-8.0, 0.0, -2.0),
        0.4,
        0.95,
    );
    manifest_prop(
        placer,
        "FlankR",
        "pp_cliff_sandstone_a",
        Vector3::new(7.0, 0.0, -1.0),
        1.1,
        0.9,
    );
    build_stone_wall_run(placer, "Wall", Vector3::new(-6.0, 0.0, -5.0), 1.0, 0.0, 4);
    manifest_prop(
        placer,
        "Rubble",
        "pp_rock_crag_granite",
        Vector3::new(5.0, 0.0, 3.0),
        0.8,
        1.0,
    );
}

fn build_temple_models(placer: &mut LandmarkPlacer<'_>) {
    for row in 0..2 {
        for index in 0..4 {
            manifest_prop(
                placer,
                &format!("Rock{row}{index}"),
                if index % 2 == 0 {
                    "pp_rock_crag_sandstone"
                } else {
                    "pp_rock_slab_sandstone"
                },
                Vector3::new(-9.0 + index as f32 * 6.0, 0.0, row as f32 * 7.0),
                0.15 * index as f32,
                1.0,
            );
        }
    }
    manifest_prop(
        placer,
        "Arch",
        "pp_desert_arch",
        Vector3::new(0.0, 0.0, -4.0),
        0.0,
        0.85,
    );
    build_stone_wall_run(placer, "WallL", Vector3::new(-10.0, 0.0, 10.0), 0.0, 1.0, 4);
    build_stone_wall_run(placer, "WallR", Vector3::new(4.0, 0.0, 10.0), 0.0, 1.0, 4);
}

fn build_waterfall_models(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Falls",
        "pp_waterfall",
        Vector3::new(0.0, 0.0, 0.0),
        0.0,
        1.0,
    );
    manifest_prop(
        placer,
        "Pool",
        "pp_pond",
        Vector3::new(0.0, 0.0, 6.0),
        0.0,
        1.0,
    );
    manifest_prop(
        placer,
        "Crag",
        "pp_rock_crag_granite",
        Vector3::new(-3.5, 0.0, 1.0),
        0.5,
        1.1,
    );
}

fn build_barn(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Barn",
        "pp_farmhouse",
        Vector3::new(-2.0, 0.0, 0.0),
        0.1,
        1.0,
    );
    build_fence_run(placer, "Fence", Vector3::new(-10.0, 0.0, -7.0), 0.0, 1.0, 6);
    let bounds = PastureBounds {
        min_x: 4.5,
        max_x: 11.5,
        min_z: -5.5,
        max_z: 5.5,
        obstacles: vec![ObstacleDisc {
            x: -2.0,
            z: 0.0,
            radius_m: 5.5,
        }],
    };
    animals::spawn_herd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        site_seed(placer.site),
        &[AnimalSpecies::Pig, AnimalSpecies::Pig, AnimalSpecies::Pig],
        bounds,
    );
}

fn build_silo_row(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "SiloL",
        "pp_farmhouse",
        Vector3::new(-6.0, 0.0, 0.0),
        0.0,
        0.95,
    );
    manifest_prop(
        placer,
        "SiloR",
        "pp_hut",
        Vector3::new(6.0, 0.0, 0.0),
        0.2,
        1.0,
    );
    wheat_cluster(placer, "Hay", 0.0, -4.0, 0.1);
    build_stone_wall_run(placer, "Wall", Vector3::new(-9.0, 0.0, 5.0), 1.0, 0.0, 4);
}

fn build_farmstead(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Farm",
        "pp_farmhouse",
        Vector3::new(-5.0, 0.0, 3.0),
        0.25,
        1.0,
    );
    manifest_prop(
        placer,
        "House",
        "pp_house_1",
        Vector3::new(6.0, 0.0, 2.0),
        -0.35,
        1.0,
    );
    manifest_prop(
        placer,
        "Fountain",
        "pp_fountain",
        Vector3::new(1.0, 0.0, -1.0),
        0.4,
        1.0,
    );
    build_stone_wall_run(placer, "Wall", Vector3::new(-8.0, 0.0, -6.0), 1.0, 0.0, 5);
    let bounds = PastureBounds {
        min_x: -7.5,
        max_x: 8.5,
        min_z: -4.5,
        max_z: 9.5,
        obstacles: vec![
            ObstacleDisc {
                x: -5.0,
                z: 3.0,
                radius_m: 5.5,
            },
            ObstacleDisc {
                x: 6.0,
                z: 2.0,
                radius_m: 5.5,
            },
            ObstacleDisc {
                x: 1.0,
                z: -1.0,
                radius_m: 2.4,
            },
        ],
    };
    animals::spawn_herd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        site_seed(placer.site),
        &[
            AnimalSpecies::CowHolstein,
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::Pig,
        ],
        bounds,
    );
}

fn build_pasture(placer: &mut LandmarkPlacer<'_>) {
    build_fence_pen(placer, "Pasture", 9, 6, Some(4));
    manifest_prop(
        placer,
        "Fountain",
        "pp_fountain",
        Vector3::new(0.0, 0.0, 0.0),
        0.1,
        1.0,
    );
    manifest_prop(
        placer,
        "Flowers",
        "pp_flowers_alpine_a",
        Vector3::new(-5.0, 0.0, 4.0),
        0.5,
        1.0,
    );
    manifest_prop(
        placer,
        "Tree",
        "pp_broadleaf_2",
        Vector3::new(7.0, 0.0, -3.0),
        0.9,
        1.0,
    );
    let seed = site_seed(placer.site);
    let species: &[AnimalSpecies] = match seed % 3 {
        0 => &[
            AnimalSpecies::CowHolstein,
            AnimalSpecies::CowHolstein,
            AnimalSpecies::CowBrown,
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
        ],
        1 => &[
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::Sheep,
            AnimalSpecies::Pig,
            AnimalSpecies::Pig,
        ],
        _ => &[
            AnimalSpecies::CowBrown,
            AnimalSpecies::CowHolstein,
            AnimalSpecies::Pig,
            AnimalSpecies::Pig,
            AnimalSpecies::Pig,
            AnimalSpecies::Sheep,
        ],
    };
    let bounds = PastureBounds {
        min_x: -16.6,
        max_x: 16.6,
        min_z: -10.6,
        max_z: 10.6,
        obstacles: vec![
            ObstacleDisc {
                x: 0.0,
                z: 0.0,
                radius_m: 2.4,
            },
            ObstacleDisc {
                x: 7.0,
                z: -3.0,
                radius_m: 1.8,
            },
        ],
    };
    animals::spawn_herd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        seed,
        species,
        bounds,
    );
}

fn build_windmill(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Shed",
        "pp_hut",
        Vector3::new(0.0, 0.0, 0.0),
        0.15,
        1.0,
    );
    wheat_cluster(placer, "Crop", 5.0, 2.0, 0.6);
    build_stone_wall_run(placer, "Wall", Vector3::new(4.0, 0.0, -4.0), 0.0, 1.0, 4);
}

fn dead_bush_accents(placer: &mut LandmarkPlacer<'_>, prefix: &str) {
    manifest_prop(
        placer,
        &format!("{prefix}BushA"),
        "pp_dead_bush_desert_1",
        Vector3::new(5.5, 0.0, 4.5),
        0.4,
        1.0,
    );
    manifest_prop(
        placer,
        &format!("{prefix}BushB"),
        "pp_dead_bush_desert_2",
        Vector3::new(-4.5, 0.0, 5.5),
        0.9,
        1.0,
    );
}

fn build_abandoned_barn(placer: &mut LandmarkPlacer<'_>) {
    const PI: f32 = std::f32::consts::PI;
    manifest_prop(
        placer,
        "Barn",
        "pp_abandoned_barn",
        Vector3::new(-1.0, 0.0, 0.0),
        PI + 0.28,
        1.0,
    );
    build_tiled_run(
        placer,
        "Fence",
        ABANDONED_FENCE_TILE,
        Vector3::new(6.8, 0.0, -2.5),
        1.0,
        0.0,
        3,
    );
    manifest_prop(
        placer,
        "DeadTree",
        "pp_dead_tree_desert_2",
        Vector3::new(9.5, 0.0, -3.5),
        0.35,
        1.0,
    );
    dead_bush_accents(placer, "Yard");
}

fn build_abandoned_house(placer: &mut LandmarkPlacer<'_>) {
    const PI: f32 = std::f32::consts::PI;
    manifest_prop(
        placer,
        "House",
        "pp_abandoned_house",
        Vector3::ZERO,
        PI - 0.26,
        1.0,
    );
    manifest_prop(
        placer,
        "Well",
        "pp_abandoned_well",
        Vector3::new(-6.8, 0.0, -2.0),
        PI + 0.22,
        1.0,
    );
    build_tiled_run(
        placer,
        "Wall",
        ABANDONED_WALL_TILE,
        Vector3::new(6.8, 0.0, -3.0),
        1.0,
        0.0,
        2,
    );
    manifest_prop(
        placer,
        "DeadTree",
        "pp_dead_tree_alpine_2",
        Vector3::new(-8.0, 0.0, 2.5),
        0.2,
        1.0,
    );
    dead_bush_accents(placer, "Yard");
}

fn build_abandoned_wooden_house(placer: &mut LandmarkPlacer<'_>) {
    const PI: f32 = std::f32::consts::PI;
    manifest_prop(
        placer,
        "Cabin",
        "pp_abandoned_wooden_house",
        Vector3::new(-2.0, 0.0, 0.0),
        PI + 0.24,
        1.0,
    );
    manifest_prop(
        placer,
        "Shed",
        "pp_abandoned_shed",
        Vector3::new(7.5, 0.0, 2.5),
        PI - 0.35,
        1.0,
    );
    manifest_prop(
        placer,
        "Well",
        "pp_abandoned_well",
        Vector3::new(3.8, 0.0, -2.5),
        PI - 0.18,
        1.0,
    );
    build_tiled_run(
        placer,
        "Fence",
        ABANDONED_FENCE_TILE,
        Vector3::new(-16.5, 0.0, -2.5),
        1.0,
        0.0,
        3,
    );
    manifest_prop(
        placer,
        "BushA",
        "pp_dead_bush_desert_2",
        Vector3::new(4.0, 0.0, 6.0),
        0.5,
        1.0,
    );
    manifest_prop(
        placer,
        "BushB",
        "pp_dead_bush_desert_2",
        Vector3::new(-6.5, 0.0, 5.0),
        1.1,
        1.0,
    );
}

fn build_abandoned_shed(placer: &mut LandmarkPlacer<'_>) {
    const PI: f32 = std::f32::consts::PI;
    manifest_prop(
        placer,
        "Shed",
        "pp_abandoned_shed",
        Vector3::ZERO,
        PI + 0.30,
        1.0,
    );
    dead_bush_accents(placer, "Yard");
    build_tiled_run(
        placer,
        "Fence",
        ABANDONED_FENCE_TILE,
        Vector3::new(4.2, 0.0, -1.0),
        1.0,
        0.0,
        2,
    );
}

fn build_abandoned_farmstead(placer: &mut LandmarkPlacer<'_>) {
    const PI: f32 = std::f32::consts::PI;
    manifest_prop(
        placer,
        "Barn",
        "pp_abandoned_barn",
        Vector3::new(-7.5, 0.0, 2.0),
        PI + 0.30,
        1.0,
    );
    if site_seed(placer.site).is_multiple_of(2) {
        manifest_prop(
            placer,
            "House",
            "pp_abandoned_house",
            Vector3::new(7.5, 0.0, 1.5),
            PI - 0.30,
            1.0,
        );
    } else {
        manifest_prop(
            placer,
            "Cabin",
            "pp_abandoned_wooden_house",
            Vector3::new(7.5, 0.0, 1.5),
            PI - 0.30,
            1.0,
        );
    }
    manifest_prop(
        placer,
        "Shed",
        "pp_abandoned_shed",
        Vector3::new(0.5, 0.0, 9.5),
        PI + 0.25,
        1.0,
    );
    manifest_prop(
        placer,
        "Well",
        "pp_abandoned_well",
        Vector3::new(0.2, 0.0, 0.5),
        PI + 0.18,
        1.0,
    );
    build_tiled_run(
        placer,
        "Wall",
        ABANDONED_WALL_TILE,
        Vector3::new(-19.5, 0.0, -2.5),
        1.0,
        0.0,
        2,
    );
    build_tiled_run(
        placer,
        "Fence",
        ABANDONED_FENCE_TILE,
        Vector3::new(12.5, 0.0, -2.0),
        1.0,
        0.0,
        2,
    );
    manifest_prop(
        placer,
        "DeadTree",
        "pp_dead_tree_desert_2",
        Vector3::new(11.0, 0.0, -4.0),
        0.45,
        1.0,
    );
    dead_bush_accents(placer, "Homestead");
}

fn build_hay_yard(placer: &mut LandmarkPlacer<'_>) {
    manifest_prop(
        placer,
        "Shed",
        "pp_farmhouse",
        Vector3::new(-5.0, 0.0, 0.0),
        0.0,
        0.9,
    );
    wheat_cluster(placer, "Hay", 1.0, 0.0, 0.2);
    build_fence_run(placer, "Fence", Vector3::new(5.0, 0.0, -4.0), 0.0, 1.0, 5);
    let bounds = PastureBounds {
        min_x: -2.0,
        max_x: 4.0,
        min_z: -5.0,
        max_z: 7.0,
        obstacles: vec![
            ObstacleDisc {
                x: -5.0,
                z: 0.0,
                radius_m: 5.2,
            },
            ObstacleDisc {
                x: 1.0,
                z: 0.0,
                radius_m: 2.4,
            },
        ],
    };
    animals::spawn_herd(
        placer.root,
        placer.field,
        placer.site,
        placer.catalog,
        site_seed(placer.site),
        &[AnimalSpecies::Pig, AnimalSpecies::Pig, AnimalSpecies::Sheep],
        bounds,
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::world::terrain::{penguin_pass_hut_landmark, penguin_pass_km0_village_landmark};

    #[test]
    fn km0_village_children_clear_the_road_corridor() {
        let course = Course::penguin_pass();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }
        let field = Field::new(&raw, 1);
        let placed = place_landmarks(&course, 1, &requests_for_theme("alpine"), &field);
        let site = placed
            .iter()
            .find(|s| s.id == "village")
            .cloned()
            .or_else(|| penguin_pass_km0_village_landmark(&course, &field))
            .expect("km0 village");
        let checks = [
            ("house_l_front", -12.5_f32, -21.0_f32, 6.5_f32),
            ("house_r_front", 12.5, -21.0, 6.5),
            ("house_r_back", 12.5, 21.0, 6.5),
            ("church", 0.0, 32.0, 7.5),
            ("fountain", 0.0, 4.0, 2.5),
        ];
        for (name, lx, lz, radius) in checks {
            let (wx, wz) = child_world_xz(&site, lx, lz);
            assert!(
                child_clears_road(&field, wx, wz, radius),
                "{name} at ({wx:.1}, {wz:.1}) encroaches on road (dist={:.1} m)",
                field.road_segment_distance(wx, wz)
            );
        }
        let hut = placed
            .iter()
            .find(|s| s.id == "hut")
            .cloned()
            .or_else(|| penguin_pass_hut_landmark(&course, &field))
            .expect("penguin pass hut");
        assert!(
            child_clears_road(&field, hut.x, hut.z, 2.62),
            "hut at ({:.1}, {:.1}) encroaches on road (dist={:.1} m)",
            hut.x,
            hut.z,
            field.road_segment_distance(hut.x, hut.z)
        );
    }

    #[test]
    fn theme_json_landmarks_merge_without_starving_themes() {
        let alpine = requests_for_theme("alpine");
        assert!(alpine.iter().any(|r| r.id == "village"));
        assert!(alpine.iter().any(|r| r.id == "animals"));
        assert!(alpine.iter().any(|r| r.id == "meadow"));
        // Disabled in alpine.json
        assert!(alpine.iter().all(|r| r.id != "camp" && r.id != "tower"));

        let farmland = requests_for_theme("farmland");
        let pasture = farmland
            .iter()
            .find(|r| r.id == "pasture")
            .expect("farmland pasture");
        assert!((pasture.road_m - 22.0).abs() < 0.01);
        assert!((pasture.footprint_m - 16.0).abs() < 0.01);

        // desert.json currently disables all entries, so fallback defaults keep it populated.
        let desert = requests_for_theme("desert");
        assert!(desert.len() >= 5);
        assert!(desert.iter().any(|r| r.id == "arch" && r.spans_road));
    }

    #[test]
    fn pinned_village_and_hut_suppress_penguin_pass_fallbacks() {
        let radius = 200.0_f64;
        let lap_m = radius * std::f64::consts::TAU;
        let json = format!(
            r#"{{
                "name": "Penguin Pass",
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
                "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}],
                "landmarks": [
                    {{"id": "village", "distance_m": 45.0, "side": "left", "road_m": 42.0, "footprint_m": 42.0, "parallel_to_road": true}},
                    {{"id": "hut", "distance_m": 500.0, "side": "left", "road_m": 15.0, "footprint_m": 6.0}}
                ]
            }}"#,
            tau = std::f64::consts::TAU
        );
        let course: Course = json.parse().expect("course");
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let field = Field::new(&raw, 1);
        assert!(penguin_pass_km0_village_landmark(&course, &field).is_none());
        assert!(penguin_pass_hut_landmark(&course, &field).is_none());
    }

    fn abandoned_clearance_checks(id: &str, seed: u64) -> Vec<(&'static str, f32, f32, f32)> {
        match id {
            "abandoned_barn" => vec![
                ("barn", -1.0, 0.0, 7.75),
                ("fence0", 8.8, -2.5, 2.0),
                ("fence1", 12.8, -2.5, 2.0),
                ("fence2", 16.8, -2.5, 2.0),
                ("dead_tree", 9.5, -3.5, 2.78),
                ("bush_a", 5.5, 4.5, 1.01),
                ("bush_b", -4.5, 5.5, 1.11),
            ],
            "abandoned_house" => vec![
                ("house", 0.0, 0.0, 6.36),
                ("well", -6.8, -2.0, 1.88),
                ("wall0", 9.8, -3.0, 3.04),
                ("wall1", 15.8, -3.0, 3.04),
                ("dead_tree", -8.0, 2.5, 2.42),
                ("bush_a", 5.5, 4.5, 1.01),
                ("bush_b", -4.5, 5.5, 1.11),
            ],
            "abandoned_wooden_house" => vec![
                ("cabin", -2.0, 0.0, 6.24),
                ("shed", 7.5, 2.5, 3.96),
                ("well", 3.8, -2.5, 1.88),
                ("fence0", -14.5, -2.5, 2.0),
                ("fence1", -10.5, -2.5, 2.0),
                ("fence2", -6.5, -2.5, 2.0),
                ("bush_a", 4.0, 6.0, 1.11),
                ("bush_b", -6.5, 5.0, 1.11),
            ],
            "abandoned_shed" => vec![
                ("shed", 0.0, 0.0, 3.96),
                ("fence0", 6.2, -1.0, 2.0),
                ("fence1", 10.2, -1.0, 2.0),
                ("bush_a", 5.5, 4.5, 1.01),
                ("bush_b", -4.5, 5.5, 1.11),
            ],
            "abandoned_farmstead" => {
                let house_r = if seed.is_multiple_of(2) { 6.36 } else { 6.24 };
                vec![
                    ("barn", -7.5, 2.0, 7.75),
                    ("house", 7.5, 1.5, house_r),
                    ("shed", 0.5, 9.5, 3.96),
                    ("well", 0.2, 0.5, 1.88),
                    ("wall0", -16.5, -2.5, 3.04),
                    ("wall1", -10.5, -2.5, 3.04),
                    ("fence0", 14.5, -2.0, 2.0),
                    ("fence1", 18.5, -2.0, 2.0),
                    ("dead_tree", 11.0, -4.0, 2.78),
                    ("bush_a", 5.5, 4.5, 1.01),
                    ("bush_b", -4.5, 5.5, 1.11),
                ]
            }
            _ => vec![],
        }
    }

    #[test]
    fn lonely_road_abandoned_landmarks_clear_the_road_corridor() {
        let course = Course::lonely_road();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 2.0;
        }
        let field = Field::new(&raw, 1);
        let placed = place_landmarks(&course, 1, &[], &field);
        let pinned_abandoned = course
            .landmarks()
            .iter()
            .filter(|pin| pin.id.starts_with("abandoned_"))
            .count();
        assert!(
            pinned_abandoned > 0,
            "lonely road should pin abandoned landmarks"
        );
        let abandoned: Vec<_> = placed
            .iter()
            .filter(|s| s.id.starts_with("abandoned_"))
            .collect();
        assert_eq!(
            abandoned.len(),
            pinned_abandoned,
            "every pinned abandoned landmark should place"
        );
        for site in abandoned {
            let seed = site_seed(site);
            let checks = abandoned_clearance_checks(&site.id, seed);
            assert!(
                !checks.is_empty(),
                "missing clearance checks for {}",
                site.id
            );
            for (name, lx, lz, radius) in checks {
                let (wx, wz) = child_world_xz(site, lx, lz);
                assert!(
                    child_clears_road(&field, wx, wz, radius),
                    "{} {name} at ({wx:.1}, {wz:.1}) encroaches on road (dist={:.1} m)",
                    site.id,
                    field.road_segment_distance(wx, wz)
                );
            }
        }
    }
}
