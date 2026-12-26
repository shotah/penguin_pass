//! Scatter placement. Chunk coordinates and a ground sample in, instances out.
//!
//! The Godot side supplies the height and the road distance. The rules here
//! are what the checksum covers.

use pp_theme::ScatterLayer;

/// What the world knows about one ground point.
#[derive(Clone, Copy, Debug)]
pub struct Ground {
    /// Metres to the road centreline.
    pub road_m: f32,
    /// Metres of elevation.
    pub height: f32,
    /// 0 is flat, 1 is vertical.
    pub slope: f32,
}

/// One placed prop, in metres.
#[derive(Clone, Copy, Debug)]
pub struct Placed {
    /// World X.
    pub x: f32,
    /// World Y.
    pub y: f32,
    /// World Z.
    pub z: f32,
    /// Radians around Y.
    pub yaw: f32,
    /// Uniform scale.
    pub scale: f32,
    /// Ground slope at `(x, z)` (0 is flat, 1 is vertical).
    pub slope: f32,
}

const CHUNK_M: f32 = 128.0;
const TREE_TAPER_MIN_SPAN_M: f32 = 30.0;
const TREE_TAPER_START_FRAC: f32 = 0.65;
const TREE_TAPER_WARP_FRAC: f32 = 0.18;
const TREE_GROVE_WAVELENGTH_M: f32 = 90.0;

/// Instances for one layer in one chunk.
pub fn plan_chunk(
    theme_seed: u32,
    layer: &ScatterLayer,
    cx: i32,
    cz: i32,
    mut sample: impl FnMut(f32, f32) -> Ground,
) -> Vec<Placed> {
    if layer.density_per_ha <= 0.0 {
        return Vec::new();
    }
    let spacing = (10_000.0 / layer.density_per_ha).sqrt().clamp(1.2, 40.0);
    let origin_x = cx as f32 * CHUNK_M;
    let origin_z = cz as f32 * CHUNK_M;
    let steps = (CHUNK_M / spacing).floor() as i32;
    let span = layer.max_road_m - layer.min_road_m;
    let organic_tree_taper = layer.kind == "tree" && span > TREE_TAPER_MIN_SPAN_M;
    let outer_limit = if organic_tree_taper {
        layer.max_road_m + span * TREE_TAPER_WARP_FRAC
    } else {
        layer.max_road_m
    };
    let mut placed = Vec::new();
    for iz in 0..steps.max(1) {
        for ix in 0..steps.max(1) {
            let jitter = hash32(mix_seed(theme_seed, layer.seed, cx, cz, ix, iz));
            let x = origin_x + (ix as f32 + jitter.0) * spacing;
            let z = origin_z + (iz as f32 + jitter.1) * spacing;
            if x < origin_x || z < origin_z || x >= origin_x + CHUNK_M || z >= origin_z + CHUNK_M {
                continue;
            }
            let ground = sample(x, z);
            if ground.road_m < layer.min_road_m || ground.road_m > outer_limit {
                continue;
            }
            if ground.height < layer.altitude[0] || ground.height > layer.altitude[1] {
                continue;
            }
            if ground.slope > layer.max_slope {
                continue;
            }
            let cluster_n = detail_cluster(x, z, layer.cluster_frequency);
            if cluster_n < layer.cluster {
                continue;
            }
            if organic_tree_taper && !keeps_organic_tree_edge(layer, x, z, ground.road_m) {
                continue;
            }
            let scale = layer.scale[0] + (layer.scale[1] - layer.scale[0]) * jitter.0;
            let yaw = if layer.random_yaw {
                jitter.1 * std::f32::consts::TAU
            } else {
                0.0
            };
            placed.push(Placed {
                x,
                y: ground.height,
                z,
                yaw,
                scale,
                slope: ground.slope,
            });
        }
    }
    placed
}

/// Deterministic organic outer-edge taper for `tree` layers.
///
/// Warps `road_m` by low-frequency world-space grove noise (`±18%` of span,
/// ~90 m wavelength) and smoothly tapers keep probability from `1.0` at
/// `taper_start` (`65%` of span) down to `0.0` at `max_road_m`, erasing hard
/// parallel forest cutoff lines while leaving `min_road_m` untouched.
fn keeps_organic_tree_edge(layer: &ScatterLayer, x: f32, z: f32, road_m: f32) -> bool {
    let span = layer.max_road_m - layer.min_road_m;
    let taper_start = layer.min_road_m + span * TREE_TAPER_START_FRAC;
    let warp_m = grove_noise(x, z, layer.seed) * span * TREE_TAPER_WARP_FRAC;
    let effective_road_m = road_m + warp_m;
    if effective_road_m <= taper_start {
        return true;
    }
    if effective_road_m >= layer.max_road_m {
        return false;
    }
    let u = ((effective_road_m - taper_start) / (layer.max_road_m - taper_start)).clamp(0.0, 1.0);
    let keep_prob = 1.0 - u * u * (3.0 - 2.0 * u);
    let mix = layer.seed.wrapping_mul(0x045D_9F3B) ^ 0x5441_5052;
    let (roll, _) = hash32(position_seed(x, z, mix));
    roll < keep_prob
}

/// Smooth two-octave world-space grove noise in `[-1.0, 1.0]` (~90 m wavelength).
fn grove_noise(x: f32, z: f32, seed: u32) -> f32 {
    let primary = smooth_value_noise(
        x / TREE_GROVE_WAVELENGTH_M,
        z / TREE_GROVE_WAVELENGTH_M,
        seed.wrapping_add(101),
    );
    let detail = smooth_value_noise(
        (x + 17.3) / (TREE_GROVE_WAVELENGTH_M * 0.48),
        (z - 29.1) / (TREE_GROVE_WAVELENGTH_M * 0.48),
        seed.wrapping_add(211),
    );
    (primary * 0.72 + detail * 0.28).clamp(-1.0, 1.0)
}

fn smooth_value_noise(x: f32, z: f32, seed: u32) -> f32 {
    let x0 = x.floor() as i32;
    let z0 = z.floor() as i32;
    let fx = x - x0 as f32;
    let fz = z - z0 as f32;
    let ux = fx * fx * (3.0 - 2.0 * fx);
    let uz = fz * fz * (3.0 - 2.0 * fz);
    let a = lattice_signed(x0, z0, seed);
    let b = lattice_signed(x0 + 1, z0, seed);
    let c = lattice_signed(x0, z0 + 1, seed);
    let d = lattice_signed(x0 + 1, z0 + 1, seed);
    let ab = a + (b - a) * ux;
    let cd = c + (d - c) * ux;
    ab + (cd - ab) * uz
}

fn lattice_signed(ix: i32, iz: i32, seed: u32) -> f32 {
    let mut n = seed
        .wrapping_mul(374_761_393)
        .wrapping_add((ix as u32).wrapping_mul(668_265_263))
        .wrapping_add((iz as u32).wrapping_mul(2_146_121_005));
    n = (n ^ (n >> 13)).wrapping_mul(1_274_126_177);
    n ^= n >> 16;
    (n as f32) / (u32::MAX as f32) * 2.0 - 1.0
}

/// Which library mesh an instance uses. Stable for a position.
pub fn variant_index(x: f32, z: f32, count: usize) -> usize {
    let bits = x.to_bits() ^ z.to_bits().rotate_left(7);
    (bits as usize) % count.max(1)
}

/// Deterministic per-axis scale jitter for rock props (`±16%` X/Z, `±14%` Y) so
/// a compact set of meshes reads as many distinct boulders.
pub fn rock_scale_xyz(x: f32, z: f32, scale: f32) -> [f32; 3] {
    let seed = x.to_bits().wrapping_mul(0x9E37_79B1) ^ z.to_bits().rotate_left(13);
    let (u, v) = hash32(seed);
    let (w, _) = hash32(seed ^ 0x85EB_CA77);
    let sx = scale * (0.84 + 0.32 * u);
    let sy = scale * (0.86 + 0.28 * v);
    let sz = scale * (0.84 + 0.32 * w);
    [sx, sy, sz]
}

/// Downward embed distance in metres for a rock sitting on `slope` so downhill
/// corners stay rooted in the terrain instead of floating.
pub fn rock_slope_sink_m(slope: f32, scale: f32) -> f32 {
    (0.06 + slope.clamp(0.0, 1.2) * 0.50) * scale.max(0.0)
}

/// Minimum elevation for automatic outside-of-bend vista clearing, in metres.
pub const VISTA_MIN_ELEVATION_M: f32 = 140.0;

/// Minimum heading change for an elevated bend to open a vista window, in radians (`32°`).
pub const VISTA_MIN_TURN_RAD: f32 = 32.0 * std::f32::consts::PI / 180.0;

/// Default outside-hemisphere clearing radius for a [`VistaWindow`], in metres.
pub const VISTA_DEFAULT_RADIUS_M: f32 = 95.0;

/// Fraction of trees cleared on the outside hemisphere of a [`VistaWindow`].
pub const VISTA_CLEAR_FRACTION: f32 = 0.85;

/// Minimum lateral clearance from the centreline for tall trees in a
/// [`ScatterEnclosure::VillageLane`] zone, in metres.
pub const VILLAGE_LANE_TREE_CLEAR_M: f32 = 16.0;

/// Elevated outside-of-bend overlook where tall trees are thinned to keep
/// valley and stacked-road panoramas open.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct VistaWindow {
    /// Bend apex world X, metres.
    pub x: f32,
    /// Bend apex world Z, metres.
    pub z: f32,
    /// Unit outward normal X pointing toward the outside of the bend.
    pub out_x: f32,
    /// Unit outward normal Z pointing toward the outside of the bend.
    pub out_z: f32,
    /// Clearing radius from `(x, z)` along the outside hemisphere, metres.
    pub radius_m: f32,
}

/// Lateral enclosure style for zone-based scatter filtering.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum ScatterEnclosure {
    /// Unobstructed default scatter.
    #[default]
    Open,
    /// Dense forest corridor; preserves full near-road forest density (no vista thinning).
    ForestTunnel,
    /// Steep rock or earth walls on both sides.
    CanyonCut,
    /// Open valley view to the rider's left (`side_signed_m < 0`).
    OpenLeft,
    /// Open valley view to the rider's right (`side_signed_m > 0`).
    OpenRight,
    /// Village lane; keeps tall trees back (`|side_signed_m| >= 16 m`).
    VillageLane,
}

/// One sampled road-side zone scatter rule along a course centreline.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ZoneScatterRule {
    /// Sample world X on the road centreline.
    pub x: f32,
    /// Sample world Z on the road centreline.
    pub z: f32,
    /// Unit right-hand vector X in travel order.
    pub right_x: f32,
    /// Unit right-hand vector Z in travel order.
    pub right_z: f32,
    /// Lateral enclosure style for this zone.
    pub enclosure: ScatterEnclosure,
    /// Relative scatter density multiplier (`0.0..=3.0`, default `1.0`).
    pub scatter_density: f32,
}

/// Whether a scatter instance of `kind` at `(x, z)` keeps elevated outside-of-bend
/// vista windows open.
///
/// Clears ~85% of `tree` instances inside the outside hemisphere of each
/// [`VistaWindow`] while keeping low props (`grass`, `flower`, `bush`, `rock`, etc.)
/// and inside-of-bend trees intact.
#[must_use]
pub fn keeps_vista_open(kind: &str, x: f32, z: f32, vistas: &[VistaWindow]) -> bool {
    if kind != "tree" || vistas.is_empty() {
        return true;
    }
    for vista in vistas {
        if vista.radius_m <= 0.0 {
            continue;
        }
        let dx = x - vista.x;
        let dz = z - vista.z;
        if dx * dx + dz * dz >= vista.radius_m * vista.radius_m {
            continue;
        }
        let out_proj = dx * vista.out_x + dz * vista.out_z;
        if out_proj <= 0.0 {
            continue;
        }
        let (u, _) = hash32(position_seed(x, z, 0x5649_5354));
        if u < VISTA_CLEAR_FRACTION {
            return false;
        }
    }
    true
}

/// Whether a scatter instance of `kind` at `(x, z)` passes an authored zone's
/// enclosure and `scatter_density` rules.
///
/// `side_signed_m` is the signed lateral offset from the road centreline in
/// travel order (negative on the rider's left, positive on the rider's right).
#[must_use]
pub fn keeps_zone_scatter(
    kind: &str,
    x: f32,
    z: f32,
    side_signed_m: f32,
    enclosure: ScatterEnclosure,
    scatter_density: f32,
) -> bool {
    if !scatter_density.is_finite() || scatter_density <= 0.0 {
        return false;
    }
    if kind == "tree" {
        match enclosure {
            ScatterEnclosure::OpenLeft if side_signed_m < 0.0 => return false,
            ScatterEnclosure::OpenRight if side_signed_m > 0.0 => return false,
            ScatterEnclosure::VillageLane if side_signed_m.abs() < VILLAGE_LANE_TREE_CLEAR_M => {
                return false;
            }
            ScatterEnclosure::Open
            | ScatterEnclosure::ForestTunnel
            | ScatterEnclosure::CanyonCut
            | ScatterEnclosure::OpenLeft
            | ScatterEnclosure::OpenRight
            | ScatterEnclosure::VillageLane => {}
        }
    }
    if scatter_density < 1.0 {
        let (u, _) = hash32(position_seed(x, z, 0x5A4F_4E45));
        if u >= scatter_density {
            return false;
        }
    }
    true
}

// Hash mix for placement, not a cryptographic salt.
fn position_seed(x: f32, z: f32, mix: u32) -> u32 {
    x.to_bits().wrapping_mul(0x9E37_79B1).wrapping_add(mix)
        ^ z.to_bits().rotate_left(13).wrapping_mul(0x85EB_CA77)
}

/// Order-independent mix of one instance. The smoke checksum adds these up.
pub fn instance_hash(kind: &str, x: f32, y: f32, z: f32) -> i64 {
    let x = (x * 100.0) as i64;
    let y = (y * 100.0) as i64;
    let z = (z * 100.0) as i64;
    let kind = kind.bytes().fold(0_i64, |acc, byte| {
        acc.wrapping_mul(131).wrapping_add(i64::from(byte))
    });
    kind.wrapping_mul(1_000_003)
        .wrapping_add(x.wrapping_mul(1_000_033))
        .wrapping_add(y.wrapping_mul(1_000_037))
        .wrapping_add(z)
}

fn detail_cluster(x: f32, z: f32, frequency: f32) -> f32 {
    let scale = frequency.max(0.001);
    let ix = (x * scale).floor();
    let iz = (z * scale).floor();
    let n = ix.to_bits().wrapping_mul(1_597_334_677) ^ iz.to_bits().wrapping_mul(3_812_015_801);
    (n >> 8) as f32 / 16_777_216.0
}

fn hash32(seed: u32) -> (f32, f32) {
    let a = seed.wrapping_mul(747_796_405).wrapping_add(2_891_336_453);
    let b = a.wrapping_mul(2_246_822_519).wrapping_add(3_266_489_917);
    (
        (a >> 8) as f32 / 16_777_216.0,
        (b >> 8) as f32 / 16_777_216.0,
    )
}

fn mix_seed(theme: u32, layer: u32, cx: i32, cz: i32, ix: i32, iz: i32) -> u32 {
    theme
        .wrapping_mul(0x9E37_79B1)
        .wrapping_add(layer)
        .wrapping_mul(0x85EB_CA77)
        .wrapping_add(cx as u32)
        .wrapping_mul(0xC2B2_AE3D)
        .wrapping_add(cz as u32)
        .wrapping_add((ix as u32) << 16 | iz as u32)
}

#[cfg(test)]
mod tests {
    use super::*;
    use pp_theme::Theme;

    fn open_ground(_: f32, _: f32) -> Ground {
        Ground {
            road_m: 20.0,
            height: 40.0,
            slope: 0.1,
        }
    }

    #[test]
    fn the_same_chunk_places_the_same_props_and_keeps_off_the_road() {
        let theme = Theme::builtin();
        let layer = &theme.scatter[0];
        let once = plan_chunk(theme.seed, layer, 1, -2, open_ground);
        let twice = plan_chunk(theme.seed, layer, 1, -2, open_ground);
        assert_eq!(once.len(), twice.len());
        assert!(
            once.iter()
                .all(|prop| prop.x.is_finite() && prop.scale > 0.0)
        );
        let blocked = plan_chunk(theme.seed, layer, 1, -2, |_, _| Ground {
            road_m: 1.0,
            height: 40.0,
            slope: 0.1,
        });
        assert!(blocked.is_empty());
    }

    #[test]
    fn variant_and_hash_are_stable() {
        assert_eq!(variant_index(1.5, 2.5, 3), variant_index(1.5, 2.5, 3));
        assert!(variant_index(1.5, 2.5, 3) < 3);
        assert_eq!(variant_index(1.0, 2.0, 0), 0);
        assert_eq!(
            instance_hash("tree", 1.0, 2.0, 3.0),
            instance_hash("tree", 1.0, 2.0, 3.0)
        );
        assert_ne!(
            instance_hash("tree", 1.0, 2.0, 3.0),
            instance_hash("rock", 1.0, 2.0, 3.0)
        );
    }

    #[test]
    fn rock_scale_jitter_and_slope_sink_are_bounded_and_stable() {
        let a = rock_scale_xyz(12.5, -44.25, 1.5);
        let b = rock_scale_xyz(12.5, -44.25, 1.5);
        assert_eq!(a, b);
        assert!(a[0] >= 1.5 * 0.84 && a[0] <= 1.5 * 1.16);
        assert!(a[1] >= 1.5 * 0.86 && a[1] <= 1.5 * 1.14);
        assert!(a[2] >= 1.5 * 0.84 && a[2] <= 1.5 * 1.16);

        let flat = rock_slope_sink_m(0.0, 1.0);
        let steep = rock_slope_sink_m(0.8, 1.0);
        assert!(flat > 0.0 && steep > flat);
        assert_eq!(rock_slope_sink_m(0.5, 0.0), 0.0);
    }

    #[test]
    fn keeps_vista_open_clears_outside_trees_but_preserves_inside_and_low_props() {
        let vistas = [VistaWindow {
            x: 100.0,
            z: 200.0,
            out_x: 1.0,
            out_z: 0.0,
            radius_m: 80.0,
        }];
        let mut outside_kept = 0usize;
        let mut outside_total = 0usize;
        for iz in -5..=5 {
            for ix in 1..=10 {
                let x = 100.0 + ix as f32 * 6.0;
                let z = 200.0 + iz as f32 * 6.0;
                if (x - 100.0).hypot(z - 200.0) >= 80.0 {
                    continue;
                }
                outside_total += 1;
                let keep = keeps_vista_open("tree", x, z, &vistas);
                assert_eq!(keep, keeps_vista_open("tree", x, z, &vistas));
                if keep {
                    outside_kept += 1;
                }
                // Low props and rocks always stay open on the outside too.
                assert!(keeps_vista_open("grass", x, z, &vistas));
                assert!(keeps_vista_open("flower", x, z, &vistas));
                assert!(keeps_vista_open("rock", x, z, &vistas));
                assert!(keeps_vista_open("bush", x, z, &vistas));
            }
        }
        let cleared_ratio = 1.0 - (outside_kept as f32 / outside_total as f32);
        assert!(
            (0.70..=0.98).contains(&cleared_ratio),
            "expected ~85% of outside trees cleared, got {:.1}% ({outside_kept}/{outside_total} kept)",
            cleared_ratio * 100.0
        );
        // Inside hemisphere (dx < 0) keeps 100% of trees.
        for i in 1..=20 {
            assert!(keeps_vista_open(
                "tree",
                100.0 - i as f32 * 3.0,
                200.0,
                &vistas
            ));
        }
        // Far outside radius keeps 100% of trees.
        assert!(keeps_vista_open("tree", 250.0, 200.0, &vistas));
    }

    #[test]
    fn keeps_zone_scatter_enforces_enclosure_and_density() {
        // OpenLeft clears trees on the left (side < 0), keeps trees on the right and rocks on left.
        assert!(!keeps_zone_scatter(
            "tree",
            10.0,
            20.0,
            -12.0,
            ScatterEnclosure::OpenLeft,
            1.0
        ));
        assert!(keeps_zone_scatter(
            "tree",
            10.0,
            20.0,
            12.0,
            ScatterEnclosure::OpenLeft,
            1.0
        ));
        assert!(keeps_zone_scatter(
            "rock",
            10.0,
            20.0,
            -12.0,
            ScatterEnclosure::OpenLeft,
            1.0
        ));

        // OpenRight clears trees on the right (side > 0), keeps trees on the left.
        assert!(!keeps_zone_scatter(
            "tree",
            10.0,
            20.0,
            15.0,
            ScatterEnclosure::OpenRight,
            1.0
        ));
        assert!(keeps_zone_scatter(
            "tree",
            10.0,
            20.0,
            -15.0,
            ScatterEnclosure::OpenRight,
            1.0
        ));

        // VillageLane keeps tall trees >= 16 m from centreline.
        assert!(!keeps_zone_scatter(
            "tree",
            10.0,
            20.0,
            12.0,
            ScatterEnclosure::VillageLane,
            1.0
        ));
        assert!(!keeps_zone_scatter(
            "tree",
            10.0,
            20.0,
            -15.9,
            ScatterEnclosure::VillageLane,
            1.0
        ));
        assert!(keeps_zone_scatter(
            "tree",
            10.0,
            20.0,
            16.5,
            ScatterEnclosure::VillageLane,
            1.0
        ));
        assert!(keeps_zone_scatter(
            "flower",
            10.0,
            20.0,
            7.0,
            ScatterEnclosure::VillageLane,
            1.0
        ));

        // ForestTunnel keeps near-road trees at full density.
        assert!(keeps_zone_scatter(
            "tree",
            10.0,
            20.0,
            8.0,
            ScatterEnclosure::ForestTunnel,
            1.0
        ));

        // scatter_density = 0.0 clears all scatter.
        assert!(!keeps_zone_scatter(
            "grass",
            10.0,
            20.0,
            8.0,
            ScatterEnclosure::Open,
            0.0
        ));

        // scatter_density = 0.35 deterministically keeps ~35%.
        let mut kept = 0usize;
        let total = 400usize;
        for i in 0..total {
            let x = i as f32 * 3.7;
            let z = (i % 19) as f32 * 5.3;
            let keep = keeps_zone_scatter("tree", x, z, 20.0, ScatterEnclosure::Open, 0.35);
            assert_eq!(
                keep,
                keeps_zone_scatter("tree", x, z, 20.0, ScatterEnclosure::Open, 0.35)
            );
            if keep {
                kept += 1;
            }
        }
        let ratio = kept as f32 / total as f32;
        assert!(
            (0.25..=0.45).contains(&ratio),
            "expected ~35% kept at scatter_density=0.35, got {:.1}%",
            ratio * 100.0
        );
    }

    #[test]
    fn tree_layers_taper_organically_across_outer_span_and_stay_deterministic() {
        let mut tree = Theme::builtin().scatter[0].clone();
        tree.kind = "tree".to_owned();
        tree.density_per_ha = 88.0;
        tree.min_road_m = 10.0;
        tree.max_road_m = 110.0;
        tree.cluster = 0.0;
        tree.altitude = [-50.0, 500.0];
        tree.max_slope = 1.0;

        let count_at = |layer: &ScatterLayer, road_m: f32| -> usize {
            let mut total = 0_usize;
            for cz in -1..=1 {
                for cx in -1..=1 {
                    total += plan_chunk(7, layer, cx, cz, |_, _| Ground {
                        road_m,
                        height: 50.0,
                        slope: 0.1,
                    })
                    .len();
                }
            }
            total
        };

        // Hard min_road_m keep-out is strictly preserved.
        assert_eq!(count_at(&tree, 9.9), 0);

        // Inside min_road_m..taper_start (with margin from inward warp) density stays full.
        let inner_near = count_at(&tree, 20.0);
        let inner_mid = count_at(&tree, 45.0);
        assert!(
            inner_near > 500,
            "expected dense inner forest, got {inner_near}"
        );
        assert_eq!(
            inner_near, inner_mid,
            "inner forest before taper band should stay at full density"
        );

        // Density tapers smoothly across taper_start (75 m) .. max_road_m (110 m)
        // and fades cleanly to zero beyond max_road_m + 18% warp (128 m).
        let at_85 = count_at(&tree, 85.0);
        let at_100 = count_at(&tree, 100.0);
        let at_115 = count_at(&tree, 115.0);
        let past_edge = count_at(&tree, 130.0);
        assert!(
            inner_mid > at_85 && at_85 > at_100 && at_100 > at_115 && at_115 > 0,
            "expected smooth monotonic outer tree taper: inner={inner_mid}, 85m={at_85}, 100m={at_100}, 115m={at_115}"
        );
        assert_eq!(past_edge, 0, "no trees past warped outer bound");

        // Non-tree layers keep their sharp max_road_m cutoff untouched.
        let mut rock = tree.clone();
        rock.kind = "rock".to_owned();
        assert_eq!(count_at(&rock, 20.0), count_at(&rock, 109.5));
        assert_eq!(count_at(&rock, 110.5), 0);

        // Repeated runs produce identical placement coordinates.
        let sample = |x: f32, z: f32| Ground {
            road_m: 70.0 + ((x + z) * 0.05).sin() * 40.0,
            height: 50.0,
            slope: 0.1,
        };
        let first = plan_chunk(7, &tree, 2, -1, sample);
        let second = plan_chunk(7, &tree, 2, -1, sample);
        assert_eq!(first.len(), second.len());
        for (a, b) in first.iter().zip(second.iter()) {
            assert_eq!(a.x.to_bits(), b.x.to_bits());
            assert_eq!(a.z.to_bits(), b.z.to_bits());
            assert_eq!(a.scale.to_bits(), b.scale.to_bits());
        }
    }
}
