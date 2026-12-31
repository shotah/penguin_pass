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
                let base = layer.wind_yaw_deg.to_radians();
                let half = layer.yaw_jitter_deg.clamp(0.0, 180.0).to_radians();
                base + (jitter.1 * 2.0 - 1.0) * half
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
#[path = "lib_tests.rs"]
mod tests;
