//! Horizon ring, catalogue hero, massifs, and volcano meshes.

use pp_course::Course;
use pp_theme::Theme;
use pp_world::{Field, horizon_anchor, horizon_in_view};

use crate::geom::{
    lerp_rgb, peak_hash, push_flat_triangle, smoothstep, vec3_cross, vec3_normalize, vec3_sub,
};
use crate::types::{MeshData, PreparedMassif, PreparedMountPenguin};

pub(crate) fn course_center_xz(course: &Course) -> (f32, f32) {
    const SAMPLES: i32 = 12;
    let mut sx = 0.0_f32;
    let mut sz = 0.0_f32;
    for index in 0..SAMPLES {
        let distance = course.length_m() * f64::from(index) / f64::from(SAMPLES);
        let at = course.position_at(distance);
        sx += at[0];
        sz += at[2];
    }
    (sx / SAMPLES as f32, sz / SAMPLES as f32)
}

pub(crate) fn course_bounding_radius(course: &Course, center_x: f32, center_z: f32) -> f32 {
    let mut radius = 420.0_f32;
    let mut distance = 0.0_f64;
    while distance < course.length_m() {
        let at = course.position_at(distance);
        let dx = at[0] - center_x;
        let dz = at[2] - center_z;
        radius = radius.max((dx * dx + dz * dz).sqrt());
        distance += 80.0;
    }
    radius
}

pub(crate) const ALPINE_HORIZON_PEAKS: i32 = 10;
pub(crate) const ALPINE_HORIZON_INNER_PAD_M: f32 = 520.0;
const ALPINE_HORIZON_OUTER_PAD_M: f32 = 2_250.0;

pub(crate) fn wrap_angle_delta(angle: f32, target: f32) -> f32 {
    let mut delta = angle - target;
    while delta > std::f32::consts::PI {
        delta -= std::f32::consts::TAU;
    }
    while delta < -std::f32::consts::PI {
        delta += std::f32::consts::TAU;
    }
    delta
}

pub(crate) fn alpine_peak_angle(index: i32) -> f32 {
    index as f32 / ALPINE_HORIZON_PEAKS as f32 * std::f32::consts::TAU
        + peak_hash(index as f32, 0.7) * 0.38
}

fn alpine_horizon_radius(bound_r: f32, angle: f32, radial: f32) -> f32 {
    let inner_r = bound_r + ALPINE_HORIZON_INNER_PAD_M;
    let outer_r = bound_r + ALPINE_HORIZON_OUTER_PAD_M;
    let shoulder = (angle * 3.0).sin() * 0.16 + (angle * 5.0).cos() * 0.07;
    let noise = peak_hash(angle, radial) * 0.08;
    let ring_bulge = (1.0 + shoulder * 0.24 + noise * 0.1).max(0.75);
    inner_r + (outer_r - inner_r) * radial * ring_bulge
}

fn alpine_mount_penguin_angle(course: &Course, center_x: f32, center_z: f32, bound_r: f32) -> f32 {
    if let Some(bearing) = course.horizon_bearing_rad() {
        return bearing;
    }
    let start = course.position_at(0.0);
    let tangent = course.tangent_at(0.0);
    let tlen = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
        .sqrt()
        .max(0.001);
    let tx = tangent[0] / tlen;
    let tz = tangent[2] / tlen;
    // Intersect the Km 0 forward sightline ray with Mount Penguin's target
    // horizon ring so Mount Penguin towers dead-center at the end of the
    // village straight without snapping off-axis onto a procedural peak.
    let target_r = bound_r + ALPINE_HORIZON_INNER_PAD_M + 240.15 * 4.4;
    let ox = start[0] - center_x;
    let oz = start[2] - center_z;
    let b = ox * tx + oz * tz;
    let c = ox * ox + oz * oz - target_r * target_r;
    let disc = (b * b - c).max(0.0);
    let hit_t = (-b + disc.sqrt()).max(1.0);
    let hit_x = start[0] + tx * hit_t;
    let hit_z = start[2] + tz * hit_t;
    (hit_z - center_z).atan2(hit_x - center_x)
}

pub(crate) fn alpine_peak_envelope(angle: f32, radial: f32, mount_angle: Option<f32>) -> f32 {
    let mut ridge = 0.0_f32;
    for index in 0..ALPINE_HORIZON_PEAKS {
        let peak_angle = alpine_peak_angle(index);
        let peak_top = 560.0 + peak_hash(index as f32, 1.9) * 210.0;
        let shoulder = 0.24 + peak_hash(index as f32, 2.6) * 0.28;
        let delta = wrap_angle_delta(angle, peak_angle);
        let ang = delta.abs() / shoulder;
        // Sharp concave pyramidal arête profile instead of smooth parabolic tents.
        let spike = (1.0 - ang).clamp(0.0, 1.0).powf(1.55);
        ridge = ridge.max(peak_top * spike);
    }
    // Multi-frequency ridged crease folds and radial spurs for cleaved alpine facets.
    let arete_a = (1.0 - (angle * 9.0 + radial * 3.6 + 0.4).sin().abs()).powf(1.65);
    let arete_b = (1.0 - (angle * 19.0 - radial * 5.1 + 1.7).sin().abs()).powf(1.85);
    let arete_c = (1.0 - (angle * 31.0 + radial * 2.5 - 0.9).sin().abs()).powf(2.0);
    let crease = arete_a * 0.54 + arete_b * 0.30 + arete_c * 0.16;
    let continuous_base = 210.0 + 170.0 * crease;
    let shaped = ridge.max(continuous_base) * (0.72 + 0.42 * crease);
    let rim = smoothstep(0.0, 0.38, radial) * (1.0 - smoothstep(0.78, 1.0, radial));
    let mut height = shaped * rim;

    // Dip the procedural horizon ridge into a low alpine saddle cradle
    // (~165..235 m) within `±0.22 rad` of Mount Penguin so his chiseled-granite
    // face, eye, and beak tower unobstructed in the Km 0 sightline while
    // flanking alpine peaks rise tall on his left and right.
    if let Some(target) = mount_angle {
        let delta = wrap_angle_delta(angle, target).abs();
        let cradle = smoothstep(0.36, 0.22, delta);
        let saddle_rim = smoothstep(0.0, 0.34, radial) * (1.0 - smoothstep(0.76, 1.0, radial));
        let saddle_h = (165.0 + 70.0 * crease) * saddle_rim;
        let dipped = height.min(saddle_h);
        height = height + (dipped - height) * cradle;
    }
    height
}

/// Upper bound of [`alpine_peak_envelope`] above ground (`peak_top <= 770 * 1.14`), metres.
const AMPHITHEATRE_MAX_PEAK_H_M: f32 = 880.0;
/// Offset below `theme.relief.snow_line_m` where amphitheatre snow begins above ground,
/// matching alpine's `580 m` snow line starting snow at `290 m` above the elevated rim.
const AMPHITHEATRE_SNOW_LEAD_M: f32 = 290.0;
/// Offset above `theme.relief.snow_line_m` where amphitheatre snow reaches full cover (`620 m` for alpine).
const AMPHITHEATRE_SNOW_TAIL_M: f32 = 40.0;

fn lerp_rgb3(a: [f32; 3], b: [f32; 3], t: f32) -> [f32; 3] {
    let t = t.clamp(0.0, 1.0);
    [
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
    ]
}

#[derive(Clone, Copy, Debug)]
struct AmphitheatrePalette {
    foothill: [f32; 3],
    rock_mid: [f32; 3],
    rock_dark: [f32; 3],
    crown_veg: [f32; 3],
    ridge_veil: [f32; 3],
    snow: Option<[f32; 3]>,
    snow_start_m: f32,
    snow_end_m: f32,
}

impl AmphitheatrePalette {
    fn from_theme(theme: &Theme) -> Self {
        let fallback = theme
            .ground
            .first()
            .map(|layer| layer.color)
            .unwrap_or([0.24, 0.33, 0.31]);
        let veg = theme
            .ground
            .iter()
            .filter(|layer| layer.name != "rock" && layer.name != "snow" && layer.slope[0] < 0.25)
            .max_by(|a, b| a.altitude[1].total_cmp(&b.altitude[1]))
            .map(|layer| layer.color)
            .unwrap_or(fallback);
        let low_veg = theme
            .ground
            .iter()
            .find(|layer| layer.name != "rock" && layer.name != "snow" && layer.slope[0] < 0.25)
            .map(|layer| layer.color)
            .unwrap_or(veg);
        let rock = theme
            .ground
            .iter()
            .find(|layer| layer.name == "rock")
            .or_else(|| theme.ground.iter().find(|layer| layer.slope[0] >= 0.25))
            .map(|layer| layer.color)
            .unwrap_or([
                (veg[0] * 0.82).clamp(0.0, 1.0),
                (veg[1] * 0.82).clamp(0.0, 1.0),
                (veg[2] * 0.82).clamp(0.0, 1.0),
            ]);
        let fog = theme.fog.color;
        let ambient = theme.atmosphere.ambient_color;

        let foothill = [
            (veg[0] * 0.68 + ambient[0] * 0.22 + fog[0] * 0.10).clamp(0.0, 1.0),
            (veg[1] * 0.68 + ambient[1] * 0.22 + fog[1] * 0.10).clamp(0.0, 1.0),
            (veg[2] * 0.68 + ambient[2] * 0.22 + fog[2] * 0.10).clamp(0.0, 1.0),
        ];
        let rock_mid = [
            (rock[0] * 0.66 + ambient[0] * 0.20 + fog[0] * 0.14).clamp(0.0, 1.0),
            (rock[1] * 0.66 + ambient[1] * 0.20 + fog[1] * 0.14).clamp(0.0, 1.0),
            (rock[2] * 0.66 + ambient[2] * 0.20 + fog[2] * 0.14).clamp(0.0, 1.0),
        ];
        let rock_shaded = [rock[0] * 0.78, rock[1] * 0.78, rock[2] * 0.78];
        let rock_dark = lerp_rgb3(rock_shaded, ambient, 0.62);
        let crown_veg = lerp_rgb3(lerp_rgb3(veg, low_veg, 0.45), fog, 0.28);
        let ridge_veil = lerp_rgb3(rock_mid, fog, 0.45);

        let snow_start_m = (theme.relief.snow_line_m - AMPHITHEATRE_SNOW_LEAD_M).max(120.0);
        let snow_end_m =
            (theme.relief.snow_line_m + AMPHITHEATRE_SNOW_TAIL_M).max(snow_start_m + 180.0);
        let snow = (snow_start_m < AMPHITHEATRE_MAX_PEAK_H_M)
            .then(|| {
                theme
                    .ground
                    .iter()
                    .find(|layer| layer.name == "snow")
                    .map(|layer| lerp_rgb3(layer.color, theme.sky.horizon, 0.08))
            })
            .flatten();

        Self {
            foothill,
            rock_mid,
            rock_dark,
            crown_veg,
            ridge_veil,
            snow,
            snow_start_m,
            snow_end_m,
        }
    }

    fn color(&self, height_above_ground: f32, flatness: f32) -> [f32; 4] {
        let flatness = flatness.clamp(0.0, 1.0);
        let steepness = 1.0 - flatness;
        let rock = lerp_rgb3(
            self.rock_mid,
            self.rock_dark,
            smoothstep(0.18, 0.62, steepness),
        );
        let base_blend = smoothstep(60.0, 240.0, height_above_ground);
        let grounded = lerp_rgb3(self.foothill, rock, base_blend);
        if let Some(snow_rgb) = self.snow {
            let snow_alt = smoothstep(self.snow_start_m, self.snow_end_m, height_above_ground);
            let snow_slope = smoothstep(0.46, 0.82, flatness);
            let snow = (snow_alt * snow_slope).clamp(0.0, 1.0);
            lerp_rgb(grounded, snow_rgb, snow)
        } else {
            let crown_slope = smoothstep(0.48, 0.86, flatness);
            let crown_alt = smoothstep(140.0, 440.0, height_above_ground);
            let mossy = lerp_rgb3(grounded, self.crown_veg, crown_slope * crown_alt * 0.62);
            let ridge_haze = smoothstep(240.0, 680.0, height_above_ground) * 0.30;
            lerp_rgb(mossy, self.ridge_veil, ridge_haze)
        }
    }
}

/// Distant backdrop mesh: mesa, amphitheatre, or the ridge fallthrough.
pub fn build_horizon_mesh(course: &Course, field: &Field, theme: &Theme) -> MeshData {
    let mesa = theme.horizon.kind == "mesa_volcano";
    let amphitheatre = theme.horizon.kind == "amphitheatre";
    let amphitheatre_palette = amphitheatre.then(|| AmphitheatrePalette::from_theme(theme));
    let (center_x, center_z) = if amphitheatre {
        course_center_xz(course)
    } else if course.horizon_bearing_rad().is_some() {
        horizon_anchor(course, theme, 4_000.0)
    } else {
        horizon_in_view(course)
    };
    let bound_r = if amphitheatre {
        course_bounding_radius(course, center_x, center_z)
    } else {
        0.0
    };
    let mount_angle =
        amphitheatre.then(|| alpine_mount_penguin_angle(course, center_x, center_z, bound_r));
    let peak_h = if mesa { 620.0 } else { 1_650.0 };
    let base_r = if mesa { 1_600.0 } else { 720.0 };
    let rings = if amphitheatre { 24_i32 } else { 26_i32 };
    let sectors = if amphitheatre { 128_i32 } else { 40_i32 };
    let mut grid: Vec<[f32; 3]> = Vec::with_capacity(((rings + 1) * (sectors + 1)) as usize);
    let mut above_ground: Vec<f32> = Vec::with_capacity(((rings + 1) * (sectors + 1)) as usize);
    for ir in 0..=rings {
        let radial = ir as f32 / rings as f32;
        for ia in 0..=sectors {
            let angle = ia as f32 / sectors as f32 * std::f32::consts::TAU;
            let shoulder = (angle * 3.0).sin() * 0.16 + (angle * 5.0).cos() * 0.07;
            let noise = peak_hash(angle, radial) * 0.08;
            let (r, h) = if mesa {
                let drop = smoothstep(0.64, 0.90, radial);
                (
                    base_r * radial * (1.0 + shoulder * 0.08),
                    peak_h * (1.0 - drop),
                )
            } else if amphitheatre {
                // Strictly exterior annular ring: zero triangles ever overlap the course.
                (
                    alpine_horizon_radius(bound_r, angle, radial),
                    alpine_peak_envelope(angle, radial, mount_angle),
                )
            } else {
                let cone = (1.0 - radial).powf(1.28);
                (
                    base_r * radial.powf(0.82) * (1.0 + shoulder * (0.35 + radial)),
                    peak_h * cone * (1.0 + noise + shoulder * 0.12 * radial),
                )
            };
            let x = center_x + angle.cos() * r;
            let z = center_z + angle.sin() * r;
            let ground = field.height(x, z);
            let y = if amphitheatre {
                let seam_drop = -28.0 * (1.0 - smoothstep(0.0, 0.14, radial));
                ground + h + seam_drop
            } else {
                let skirt = smoothstep(0.82, 1.0, radial);
                (ground + h * (1.0 - skirt)).max(ground)
            };
            grid.push([x, y, z]);
            above_ground.push(y - ground);
        }
    }
    let cols = sectors + 1;
    let mut mesh = MeshData::default();
    for ir in 0..rings {
        for ia in 0..sectors {
            let i00 = (ir * cols + ia) as usize;
            let i10 = i00 + 1;
            let i01 = i00 + cols as usize;
            let i11 = i01 + 1;
            for (a, b, c) in [(i00, i11, i10), (i00, i01, i11)] {
                let pa = grid[a];
                let pb = grid[b];
                let pc = grid[c];
                let color = if mesa {
                    let height = above_ground[i00];
                    let band = ((height / peak_h) * 6.0).floor() as i32;
                    if band % 2 == 0 {
                        [0.40, 0.28, 0.18, 1.0]
                    } else {
                        [0.62, 0.45, 0.28, 1.0]
                    }
                } else if let Some(palette) = amphitheatre_palette {
                    let tri_height = (above_ground[a] + above_ground[b] + above_ground[c]) / 3.0;
                    let normal = vec3_normalize(
                        vec3_cross(vec3_sub(pb, pa), vec3_sub(pc, pa)),
                        [0.0, 1.0, 0.0],
                    );
                    palette.color(tri_height, normal[1].abs())
                } else {
                    let height = above_ground[i00];
                    let snow = smoothstep(peak_h * 0.58, peak_h * 0.78, height);
                    lerp_rgb([0.40, 0.36, 0.32], [0.94, 0.96, 0.98], snow)
                };
                push_flat_triangle(&mut mesh, pa, pb, pc, color);
            }
        }
    }
    mesh
}

/// Depth of `pp_mount_penguin`'s buried concave bedrock apron below local `Y = 0`, metres.
pub(crate) const MOUNT_PENGUIN_APRON_DEPTH_M: f32 = 100.0;
/// Minimum depth the scaled bedrock apron stays buried below `field.height(px, pz)`, metres.
pub(crate) const MOUNT_PENGUIN_BURY_MARGIN_M: f32 = 40.0;

#[must_use]
pub fn plan_mount_penguin(
    course: &Course,
    field: &Field,
    theme: &Theme,
) -> Option<PreparedMountPenguin> {
    if theme.horizon.hero_id.is_empty() {
        return None;
    }
    let hero_id = theme.horizon.hero_id.clone();
    Some(if hero_id == "pp_mount_penguin" {
        plan_mount_penguin_placement(course, field, theme, hero_id)
    } else {
        plan_catalog_horizon_hero(course, field, theme, hero_id)
    })
}

/// Seat Pass 2 Mount Penguin (`aabb_min_m = [-326.8, -100.0, -240.15]`, …) on the
/// dipped horizon saddle. Other catalogue heroes use [`plan_catalog_horizon_hero`].
fn plan_mount_penguin_placement(
    course: &Course,
    field: &Field,
    theme: &Theme,
    hero_id: String,
) -> PreparedMountPenguin {
    let (center_x, center_z) = course_center_xz(course);
    let bound_r = course_bounding_radius(course, center_x, center_z);
    let start = course.position_at(0.0);
    let best_angle = alpine_mount_penguin_angle(course, center_x, center_z, bound_r);

    // `scale = 4.2..4.6` so the front apron stays outside the inner horizon rim,
    // the `-100 m * scale` apron embeds >= 40 m below ground, and the crown reads at Km 0.
    let hero_scale = theme.horizon.hero_scale;
    let scale = (hero_scale + peak_hash(best_angle, bound_r) * 0.2)
        .clamp(hero_scale - 0.2, hero_scale + 0.2);
    let radial = 0.56_f32;
    let min_rim_r = bound_r + ALPINE_HORIZON_INNER_PAD_M + 240.15 * scale;
    let rim_r = alpine_horizon_radius(bound_r, best_angle, radial).max(min_rim_r);
    let px = center_x + best_angle.cos() * rim_r;
    let pz = center_z + best_angle.sin() * rim_r;
    let ground = field.height(px, pz);
    let py = ground + (MOUNT_PENGUIN_APRON_DEPTH_M * scale - MOUNT_PENGUIN_BURY_MARGIN_M);
    // Local `-Z` aims toward the Km 0 / course-center midpoint for the penguin portrait.
    let face_x = start[0] * 0.5 + center_x * 0.5 - px;
    let face_z = start[2] * 0.5 + center_z * 0.5 - pz;
    let yaw = (-face_x).atan2(-face_z);
    PreparedMountPenguin {
        hero_id,
        position: [px, py, pz],
        yaw,
        scale,
        massifs: Vec::new(),
    }
}

/// Generic catalogue hero on the amphitheatre rim (`theme.horizon.bearing_rad`).
fn plan_catalog_horizon_hero(
    course: &Course,
    field: &Field,
    theme: &Theme,
    hero_id: String,
) -> PreparedMountPenguin {
    let (center_x, center_z) = course_center_xz(course);
    let bound_r = course_bounding_radius(course, center_x, center_z);
    let best_angle = course
        .horizon_bearing_rad()
        .unwrap_or(theme.horizon.bearing_rad);
    let hero_scale = theme.horizon.hero_scale;
    let scale = (hero_scale + peak_hash(best_angle, bound_r) * 0.2)
        .clamp(hero_scale - 0.2, hero_scale + 0.2);
    let radial = 0.56_f32;
    let rim_r = alpine_horizon_radius(bound_r, best_angle, radial);
    let px = center_x + best_angle.cos() * rim_r;
    let pz = center_z + best_angle.sin() * rim_r;
    let ground = field.height(px, pz);
    let py = ground + (MOUNT_PENGUIN_APRON_DEPTH_M * scale - MOUNT_PENGUIN_BURY_MARGIN_M);
    let face_x = center_x - px;
    let face_z = center_z - pz;
    let yaw = (-face_x).atan2(-face_z);
    PreparedMountPenguin {
        hero_id,
        position: [px, py, pz],
        yaw,
        scale,
        massifs: Vec::new(),
    }
}

#[must_use]
pub fn plan_horizon_catalog(
    course: &Course,
    field: &Field,
    theme: &Theme,
) -> Option<PreparedMountPenguin> {
    let hero = plan_mount_penguin(course, field, theme);
    let massifs = plan_alpine_massifs(course, field, theme, hero.as_ref());
    match (hero, massifs.is_empty()) {
        (None, true) => None,
        (Some(mut mount), _) => {
            mount.massifs = massifs;
            Some(mount)
        }
        (None, false) => Some(PreparedMountPenguin {
            hero_id: String::new(),
            position: [0.0; 3],
            yaw: 0.0,
            scale: 1.0,
            massifs,
        }),
    }
}

pub(crate) const HORIZON_HERO_CLEAR_RAD: f32 = 0.24;

/// Plan two overlapping exterior depth rings of sculpted Blender alpine massifs
/// (`pp_massif_*`) framing `pp_mount_penguin` without ever encroaching inside
/// `bound_r + 480 m`.
#[must_use]
pub fn plan_alpine_massifs(
    course: &Course,
    field: &Field,
    theme: &Theme,
    mount_penguin: Option<&PreparedMountPenguin>,
) -> Vec<PreparedMassif> {
    if theme.horizon.massif_ids.is_empty()
        || (theme.horizon.inner_ring == 0 && theme.horizon.outer_ring == 0)
    {
        return Vec::new();
    }
    let (center_x, center_z) = course_center_xz(course);
    let bound_r = course_bounding_radius(course, center_x, center_z);
    let mount_bearing =
        mount_penguin.map(|m| (m.position[2] - center_z).atan2(m.position[0] - center_x));
    let base_bearing = mount_bearing.unwrap_or(0.0);
    let massif_ids = &theme.horizon.massif_ids;
    let inner_ring = theme.horizon.inner_ring as usize;
    let outer_ring = theme.horizon.outer_ring as usize;

    let mut massifs = Vec::with_capacity(inner_ring + outer_ring);
    let mut push_massif = |prop_id: String, angle: f32, r: f32, scale: f32, yaw_salt: f32| {
        let x = center_x + angle.cos() * r;
        let z = center_z + angle.sin() * r;
        let ground = field.height(x, z);
        // Hero front faces of `pp_massif_*` point along local `-Z`; aim broadly inward.
        let face_x = center_x - x;
        let face_z = center_z - z;
        let inward_yaw = (-face_x).atan2(-face_z);
        let yaw = inward_yaw + peak_hash(yaw_salt, angle) * 0.42;
        massifs.push(PreparedMassif {
            prop_id,
            position: [x, ground, z],
            yaw,
            scale,
        });
    };

    // Inner/mid foothill & wall ring (r = bound_r + 680..1,150 m, scale 1.35..2.12).
    // Two lower cathedral flanking peaks frame Mount Penguin on either side while leaving
    // `±0.24 rad` strictly clear around its bearing.
    let flank_left_id = massif_ids
        .iter()
        .find(|id| id.as_str() == "pp_massif_horn")
        .cloned()
        .or_else(|| massif_ids.first().cloned());
    let flank_right_id = massif_ids
        .iter()
        .find(|id| id.as_str() == "pp_massif_ridge")
        .cloned()
        .or_else(|| {
            massif_ids
                .get(1)
                .cloned()
                .or_else(|| massif_ids.first().cloned())
        });
    let flank_left = base_bearing - 0.38;
    let flank_right = base_bearing + 0.38;
    if inner_ring >= 1
        && let Some(prop_id) = flank_left_id
    {
        push_massif(prop_id, flank_left, bound_r + 960.0, 1.48, 11.3);
    }
    if inner_ring >= 2
        && let Some(prop_id) = flank_right_id
    {
        push_massif(prop_id, flank_right, bound_r + 1_020.0, 1.56, 13.7);
    }

    let inner_arc_count = inner_ring.saturating_sub(2);
    let arc_start = base_bearing + 0.88;
    let arc_span = std::f32::consts::TAU - 1.76;
    for index in 0..inner_arc_count {
        let frac = (index as f32 + 0.5) / inner_arc_count as f32;
        let jitter = peak_hash(index as f32 + 1.0, 3.7) * 0.11;
        let angle = arc_start + frac * arc_span + jitter;
        if let Some(mb) = mount_bearing
            && wrap_angle_delta(angle, mb).abs() < HORIZON_HERO_CLEAR_RAD
        {
            continue;
        }
        let scale_t = (peak_hash(index as f32 + 1.0, 4.3) * 0.5 + 0.5).clamp(0.0, 1.0);
        let scale = 1.38 + scale_t * 0.74;
        let r = (bound_r + 740.0 + scale_t * 380.0 + peak_hash(index as f32 + 1.0, 5.1) * 35.0)
            .clamp(bound_r + 680.0, bound_r + 1_150.0);
        let prop_id = massif_ids[index % massif_ids.len()].clone();
        push_massif(prop_id, angle, r, scale, 21.0 + index as f32);
    }

    // Outer high alpine spire ring (r = bound_r + 1,450..2,350 m, scale 2.15..3.15).
    // Half-sector stagger from `base_bearing` frames Mount Penguin's silhouette against open sky
    // while rising dramatically in the saddles between inner-ring walls and cirques with clean
    // sky headroom across 1280x800 framing.
    if outer_ring > 0 {
        let outer_step = std::f32::consts::TAU / outer_ring as f32;
        for index in 0..outer_ring {
            let jitter = peak_hash(index as f32 + 20.0, 6.7) * 0.05;
            let angle = base_bearing + (index as f32 + 0.5) * outer_step + jitter;
            if let Some(mb) = mount_bearing
                && wrap_angle_delta(angle, mb).abs() < HORIZON_HERO_CLEAR_RAD
            {
                continue;
            }
            let scale_t = (peak_hash(index as f32 + 20.0, 7.1) * 0.5 + 0.5).clamp(0.0, 1.0);
            let scale = 2.15 + scale_t * 1.00;
            let r =
                (bound_r + 1_620.0 + scale_t * 680.0 + peak_hash(index as f32 + 20.0, 8.3) * 55.0)
                    .clamp(bound_r + 1_450.0, bound_r + 2_350.0);
            let prop_id = massif_ids[index % massif_ids.len()].clone();
            push_massif(prop_id, angle, r, scale, 41.0 + index as f32);
        }
    }

    massifs
}

#[must_use]
pub fn build_volcano_mesh(course: &Course, field: &Field) -> (MeshData, [f32; 3]) {
    let at = course.position_at(40.0);
    let tangent = course.tangent_at(40.0);
    let tlen = (tangent[0] * tangent[0] + tangent[2] * tangent[2])
        .sqrt()
        .max(0.001);
    let tx = tangent[0] / tlen;
    let tz = tangent[2] / tlen;
    let rx = -tz;
    let rz = tx;
    let range = 4_600.0;
    let x0 = at[0] + tx * range + rx * 700.0;
    let z0 = at[2] + tz * range + rz * 700.0;
    let peak_h = 980.0;
    let base_r = 780.0;
    let rings = 22_i32;
    let sectors = 32_i32;
    let mut grid = Vec::new();
    for ir in 0..=rings {
        let radial = ir as f32 / rings as f32;
        for ia in 0..=sectors {
            let angle = ia as f32 / sectors as f32 * std::f32::consts::TAU;
            let crater = if radial < 0.14 {
                (1.0 - radial / 0.14) * 0.16
            } else {
                0.0
            };
            let cone = (1.0 - radial).powf(1.15);
            let r = base_r * radial.powf(0.9);
            let h = peak_h * (cone - crater).max(0.0);
            let x = x0 + angle.cos() * r;
            let z = z0 + angle.sin() * r;
            let ground = field.height(x, z);
            let skirt = smoothstep(0.84, 1.0, radial);
            grid.push([x, ground + h * (1.0 - skirt), z]);
        }
    }
    let cols = sectors + 1;
    let mut mesh = MeshData::default();
    for ir in 0..rings {
        for ia in 0..sectors {
            let i00 = (ir * cols + ia) as usize;
            let i10 = i00 + 1;
            let i01 = i00 + cols as usize;
            let i11 = i01 + 1;
            let height = grid[i00][1] - field.height(grid[i00][0], grid[i00][2]);
            let hot = smoothstep(peak_h * 0.72, peak_h * 0.84, height);
            let color = lerp_rgb([0.22, 0.16, 0.13], [0.45, 0.22, 0.12], hot);
            for (a, b, c) in [(i00, i11, i10), (i00, i01, i11)] {
                push_flat_triangle(&mut mesh, grid[a], grid[b], grid[c], color);
            }
        }
    }
    let ground = field.height(x0, z0);
    let origin = [x0, ground + peak_h * 0.82, z0];
    (mesh, origin)
}

#[must_use]
pub fn build_volcano_plume_mesh() -> MeshData {
    let width = 80.0;
    let tall = 420.0;
    let mut mesh = MeshData::default();
    for (a, b, c, uv_a, uv_b, uv_c) in [
        (
            [-width, 0.0, 0.0],
            [width, tall, 40.0],
            [width, 0.0, 0.0],
            [0.0, 1.0],
            [1.0, 0.0],
            [1.0, 1.0],
        ),
        (
            [-width, 0.0, 0.0],
            [-width, tall, 40.0],
            [width, tall, 40.0],
            [0.0, 1.0],
            [1.0, 0.0],
            [1.0, 1.0],
        ),
    ] {
        let normal = vec3_normalize(vec3_cross(vec3_sub(b, a), vec3_sub(c, a)), [0.0, 1.0, 0.0]);
        for (p, uv) in [(a, uv_a), (b, uv_b), (c, uv_c)] {
            mesh.positions.push(p);
            mesh.normals.push(normal);
            mesh.uvs.push(uv);
        }
    }
    mesh
}

#[cfg(test)]
#[allow(unused_imports)]
mod horizon_mesh_tests {
    #[test]
    fn alpine_horizon_stays_strictly_outside_course_radius() {
        use super::*;
        use pp_course::Course;
        use pp_theme::Theme;
        use pp_world::Field;
        let course = Course::penguin_pass();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let field = Field::new(&raw, 1);
        let theme =
            Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");
        let (cx, cz) = course_center_xz(&course);
        let bound_r = course_bounding_radius(&course, cx, cz);
        let mesh = build_horizon_mesh(&course, &field, &theme);
        assert!(!mesh.positions.is_empty());
        for pos in &mesh.positions {
            let r = (pos[0] - cx).hypot(pos[2] - cz);
            assert!(
                r >= bound_r + 480.0,
                "horizon vertex at r={r:.1} encroaches inside course radius {bound_r:.1}"
            );
        }
    }

    #[test]
    fn mount_penguin_embeds_into_alpine_mountain_flank() {
        use super::*;
        let course = Course::penguin_pass();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let field = Field::new(&raw, 1);
        let alpine =
            Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");
        let desert =
            Theme::parse(include_str!("../../../godot/themes/desert.json")).expect("desert theme");
        assert!(plan_mount_penguin(&course, &field, &desert).is_none());

        let mount = plan_mount_penguin(&course, &field, &alpine).expect("alpine mount penguin");
        assert_eq!(mount.hero_id, "pp_mount_penguin");
        let (cx, cz) = course_center_xz(&course);
        let bound_r = course_bounding_radius(&course, cx, cz);
        let r = (mount.position[0] - cx).hypot(mount.position[2] - cz);
        assert!(
            r >= bound_r + ALPINE_HORIZON_INNER_PAD_M,
            "mount penguin at r={r:.1} is inside horizon inner ring"
        );
        // Front apron (`-240.15 m` local Z) must stay outside the inner horizon rim.
        assert!(
            r - 240.15 * mount.scale >= bound_r + ALPINE_HORIZON_INNER_PAD_M - 15.0,
            "mount penguin front apron encroaches inside horizon inner rim (r={r:.1}, scale={:.2})",
            mount.scale
        );
        assert!(
            (4.2..=4.6).contains(&mount.scale),
            "scale {} out of heroic range",
            mount.scale
        );
        let ground = field.height(mount.position[0], mount.position[2]);
        // Buried `-100 m` concave bedrock apron must extend well below ground (zero floating gap).
        let apron_bottom = mount.position[1] - MOUNT_PENGUIN_APRON_DEPTH_M * mount.scale;
        assert!(
            apron_bottom <= ground - MOUNT_PENGUIN_BURY_MARGIN_M + 0.01,
            "mount penguin apron bottom {apron_bottom:.1} should stay buried >= 40 m below ground {ground:.1}"
        );
        // Crown (`+226 m` local Y) rises commandingly above the alpine range.
        let summit_y = mount.position[1] + 226.0 * mount.scale;
        assert!(
            summit_y >= ground + 1_300.0,
            "mount penguin summit {summit_y:.1} should tower above ground {ground:.1}"
        );
        // Procedural horizon ridge dips into a low (~160..240 m) saddle cradle directly
        // in front of Mount Penguin (`±0.22 rad`) while flanking alpine peaks rise tall.
        let mount_bearing = (mount.position[2] - cz).atan2(mount.position[0] - cx);
        let mut cradle_max = 0.0_f32;
        for step in 0..=24 {
            let radial = step as f32 / 24.0;
            for offset in [-0.20_f32, 0.0, 0.20] {
                cradle_max = cradle_max.max(alpine_peak_envelope(
                    mount_bearing + offset,
                    radial,
                    Some(mount_bearing),
                ));
            }
        }
        assert!(
            (150.0..=245.0).contains(&cradle_max),
            "mount penguin saddle cradle max height {cradle_max:.1} should stay within 150..=245 m"
        );
        let mut flank_max = 0.0_f32;
        for index in 0..ALPINE_HORIZON_PEAKS {
            let peak_a = alpine_peak_angle(index);
            if wrap_angle_delta(peak_a, mount_bearing).abs() >= 0.40 {
                flank_max = flank_max.max(alpine_peak_envelope(peak_a, 0.50, Some(mount_bearing)));
            }
        }
        assert!(
            flank_max >= 420.0,
            "flanking alpine peaks should stay tall ({flank_max:.1} m)"
        );
        // Mount Penguin sits squarely down the Km 0 forward sightline.
        let start = course.position_at(0.0);
        let tangent = course.tangent_at(0.0);
        let tlen = tangent[0].hypot(tangent[2]).max(1.0e-5);
        let to_mp_x = mount.position[0] - start[0];
        let to_mp_z = mount.position[2] - start[2];
        let to_mp_len = to_mp_x.hypot(to_mp_z).max(1.0e-5);
        let sight_dot = (tangent[0] * to_mp_x + tangent[2] * to_mp_z) / (tlen * to_mp_len);
        assert!(
            sight_dot > 0.999,
            "mount penguin should frame straight down Km 0 village sightline (dot={sight_dot:.4})"
        );
        // Local `-Z` (hero 3/4 penguin portrait) aims cleanly toward the Km 0 / course-center midpoint.
        let target_x = start[0] * 0.5 + cx * 0.5 - mount.position[0];
        let target_z = start[2] * 0.5 + cz * 0.5 - mount.position[2];
        let target_len = target_x.hypot(target_z).max(1.0e-5);
        let (sin_y, cos_y) = mount.yaw.sin_cos();
        let face_dot = ((-sin_y) * target_x + (-cos_y) * target_z) / target_len;
        assert!(
            face_dot > 0.999,
            "mount penguin local -Z should face valley/viaduct midpoint (dot={face_dot:.4})"
        );
    }

    #[test]
    fn alpine_massifs_ring_the_course_in_two_depth_bands_and_clear_mount_penguin() {
        use super::*;
        let course = Course::penguin_pass();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let field = Field::new(&raw, 1);
        let alpine =
            Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");
        let desert =
            Theme::parse(include_str!("../../../godot/themes/desert.json")).expect("desert theme");
        assert!(plan_alpine_massifs(&course, &field, &desert, None).is_empty());

        let mount = plan_mount_penguin(&course, &field, &alpine).expect("alpine mount penguin");
        let massifs = plan_alpine_massifs(&course, &field, &alpine, Some(&mount));
        assert!(
            (16..=20).contains(&massifs.len()),
            "expected 16..=20 alpine massifs, got {}",
            massifs.len()
        );
        let (cx, cz) = course_center_xz(&course);
        let bound_r = course_bounding_radius(&course, cx, cz);
        let mount_bearing = (mount.position[2] - cz).atan2(mount.position[0] - cx);
        let mut inner = 0usize;
        let mut outer = 0usize;
        for massif in &massifs {
            let r = (massif.position[0] - cx).hypot(massif.position[2] - cz);
            assert!(
                r >= bound_r + 650.0,
                "massif {} at r={r:.1} encroaches too close to course radius {bound_r:.1}",
                massif.prop_id
            );
            let bearing = (massif.position[2] - cz).atan2(massif.position[0] - cx);
            assert!(
                wrap_angle_delta(bearing, mount_bearing).abs() >= HORIZON_HERO_CLEAR_RAD,
                "massif {} at bearing {bearing:.2} blocks Mount Penguin bearing {mount_bearing:.2}",
                massif.prop_id
            );
            if r <= bound_r + 1_200.0 {
                inner += 1;
                assert!(
                    (1.35..=2.15).contains(&massif.scale),
                    "inner massif scale {} out of range",
                    massif.scale
                );
            } else {
                outer += 1;
                assert!(
                    (2.10..=3.60).contains(&massif.scale),
                    "outer massif scale {} out of range",
                    massif.scale
                );
            }
        }
        assert!((8..=10).contains(&inner), "inner ring count {inner}");
        assert!((8..=10).contains(&outer), "outer ring count {outer}");
    }

    #[test]
    fn horizon_catalog_plans_generic_hero_id_and_massifs_without_hero() {
        use super::*;
        let course = Course::penguin_pass();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let field = Field::new(&raw, 1);
        let mut alpine =
            Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");

        alpine.horizon.hero_id = "pp_jungle_hero_peak".to_string();
        alpine.horizon.hero_scale = 3.8;
        alpine.horizon.bearing_rad = 1.2;
        let generic = plan_mount_penguin(&course, &field, &alpine).expect("generic hero");
        assert_eq!(generic.hero_id, "pp_jungle_hero_peak");
        assert!(
            (3.6..=4.0).contains(&generic.scale),
            "generic hero scale {}",
            generic.scale
        );

        alpine.horizon.hero_id = String::new();
        assert!(plan_mount_penguin(&course, &field, &alpine).is_none());
        let massifs_only = plan_horizon_catalog(&course, &field, &alpine).expect("massifs only");
        assert!(massifs_only.hero_id.is_empty());
        assert!(
            !massifs_only.massifs.is_empty(),
            "massif rings should plan without a hero mesh"
        );
    }

    #[test]
    fn alpine_amphitheatre_keeps_snowcaps_and_cool_alpine_palette() {
        use super::*;
        let course = Course::penguin_pass();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let field = Field::new(&raw, 1);
        let alpine =
            Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");
        let palette = AmphitheatrePalette::from_theme(&alpine);
        assert!(palette.snow.is_some(), "alpine theme must keep snow");
        assert!((palette.snow_start_m - 290.0).abs() < 1e-3);
        assert!((palette.snow_end_m - 620.0).abs() < 1e-3);

        // Foothills stay cool pine green, steep cliffs stay cool slate, high flats stay snow-white.
        let foothill = palette.color(20.0, 0.8);
        assert!(
            foothill[1] > foothill[0],
            "alpine foothill should stay green: {foothill:?}"
        );
        let cliff = palette.color(420.0, 0.25);
        assert!(
            cliff[2] > cliff[0],
            "alpine cliff should stay cool slate: {cliff:?}"
        );
        let peak = palette.color(640.0, 0.90);
        assert!(
            peak[0] > 0.84 && peak[1] > 0.88 && peak[2] > 0.90,
            "alpine peak should stay snow-bright: {peak:?}"
        );

        let mesh = build_horizon_mesh(&course, &field, &alpine);
        let snowy_verts = mesh
            .colors
            .iter()
            .filter(|c| c[0] > 0.80 && c[1] > 0.82 && c[2] > 0.85)
            .count();
        assert!(
            snowy_verts > 0,
            "alpine amphitheatre mesh should paint snow on high flat peaks"
        );
    }

    #[test]
    fn jungle_amphitheatre_with_high_snow_line_stays_snow_free_karst_jade() {
        use super::*;
        let course = Course::penguin_pass();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let field = Field::new(&raw, 1);
        let mut jungle =
            Theme::parse(include_str!("../../../godot/themes/jungle.json")).expect("jungle theme");
        jungle.horizon.kind = "amphitheatre".to_string();

        let palette = AmphitheatrePalette::from_theme(&jungle);
        assert!(
            palette.snow.is_none(),
            "jungle theme with snow_line_m=4000 must be snow-free"
        );

        let crown = palette.color(640.0, 0.90);
        assert!(
            crown[1] > crown[0] && crown[1] > crown[2],
            "jungle upper crown should read mossy jade rather than snow: {crown:?}"
        );
        let cliff = palette.color(520.0, 0.25);
        assert!(
            cliff[0] < 0.40 && cliff[1] < 0.50 && cliff[2] < 0.50,
            "jungle steep karst cliff should stay muted karst/jade: {cliff:?}"
        );

        let mesh = build_horizon_mesh(&course, &field, &jungle);
        assert!(!mesh.colors.is_empty());
        for c in &mesh.colors {
            assert!(
                c[0] < 0.60 && c[1] < 0.68 && c[2] < 0.65,
                "jungle amphitheatre should never paint snow-bright vertices: {c:?}"
            );
            let luma = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
            assert!(
                luma >= 0.18,
                "jungle amphitheatre vertex below matte sRGB luminance floor: {c:?} (luma={luma:.3})"
            );
        }
    }

    #[test]
    fn raising_snow_line_above_peaks_makes_amphitheatre_snow_free_even_with_snow_layer() {
        use super::*;
        let course = Course::penguin_pass();
        let mut raw = Vec::new();
        let mut d = 0.0_f64;
        while d < course.length_m() {
            let p = course.position_at(d);
            raw.push([p[0], p[1] + 0.08, p[2]]);
            d += 4.0;
        }
        let field = Field::new(&raw, 1);
        let mut alpine_warm =
            Theme::parse(include_str!("../../../godot/themes/alpine.json")).expect("alpine theme");
        alpine_warm.relief.snow_line_m = 4_000.0;

        let palette = AmphitheatrePalette::from_theme(&alpine_warm);
        assert!(
            palette.snow.is_none(),
            "snow_line_m=4000 must suppress amphitheatre snow even when a snow layer exists"
        );

        let mesh = build_horizon_mesh(&course, &field, &alpine_warm);
        for c in &mesh.colors {
            assert!(
                c[0] < 0.70 && c[1] < 0.75 && c[2] < 0.78,
                "raised snow_line_m should suppress snow-white peaks: {c:?}"
            );
        }
    }
}
