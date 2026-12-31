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
/// Local `-Z` front-apron reach of amphitheatre horizon hero meshes (`pp_mount_penguin`, `pp_jungle_hero_peak`), metres.
const HORIZON_HERO_FRONT_APRON_M: f32 = 240.15;
/// Nominal radial fraction on the amphitheatre horizon ring where horizon heroes sit.
const HORIZON_HERO_RIM_RADIAL: f32 = 0.56;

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

fn alpine_mount_penguin_angle(
    course: &Course,
    theme: &Theme,
    center_x: f32,
    center_z: f32,
    bound_r: f32,
) -> f32 {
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
    // Intersect the Km 0 forward sightline ray with the hero's target horizon
    // ring so amphitheatre heroes tower dead-center at the end of the start
    // straight without snapping off-axis onto a procedural peak.
    let nominal_rim_offset =
        (ALPINE_HORIZON_OUTER_PAD_M - ALPINE_HORIZON_INNER_PAD_M) * HORIZON_HERO_RIM_RADIAL;
    let target_r = bound_r
        + ALPINE_HORIZON_INNER_PAD_M
        + (HORIZON_HERO_FRONT_APRON_M * theme.horizon.hero_scale).max(nominal_rim_offset);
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

/// Distant backdrop mesh: mesa, amphitheatre/fjord wall ring, or the ridge fallthrough.
pub fn build_horizon_mesh(course: &Course, field: &Field, theme: &Theme) -> MeshData {
    let mesa = theme.horizon.kind == "mesa_volcano";
    let volcanic_mesa = mesa && theme.ground_style == "cinder_ash";
    let fjord_ring = theme.horizon.kind == "fjord";
    let amphitheatre = theme.horizon.kind == "amphitheatre" || fjord_ring;
    let amphitheatre_palette = amphitheatre.then(|| AmphitheatrePalette::from_theme(theme));
    let (center_x, center_z) = if amphitheatre {
        course_center_xz(course)
    } else if volcanic_mesa {
        let (cx, cz) = course_center_xz(course);
        let bound_r = course_bounding_radius(course, cx, cz);
        let bearing = course
            .horizon_bearing_rad()
            .unwrap_or(theme.horizon.bearing_rad)
            - 0.65;
        let range = (bound_r + 2_600.0).max(4_000.0);
        (cx + bearing.cos() * range, cz + bearing.sin() * range)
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
    let mount_angle = if fjord_ring {
        Some(
            course
                .horizon_bearing_rad()
                .unwrap_or(theme.horizon.bearing_rad),
        )
    } else if amphitheatre {
        Some(alpine_mount_penguin_angle(
            course, theme, center_x, center_z, bound_r,
        ))
    } else {
        None
    };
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
            let y = if fjord_ring {
                // Seat the fjord horizon wall directly at the fjord waterline so the
                // far-shore cliffs plunge cleanly into the water with zero floating gap.
                let water_anchor = course.water_table_y().unwrap_or(ground).min(ground);
                let seam_drop = -48.0 * (1.0 - smoothstep(0.0, 0.16, radial));
                water_anchor + h * 0.72 + seam_drop
            } else if amphitheatre {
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
                let color = if volcanic_mesa {
                    let height = above_ground[i00];
                    let band = ((height / peak_h) * 6.0).floor() as i32;
                    if band % 2 == 0 {
                        [0.23, 0.25, 0.29, 1.0]
                    } else {
                        [0.34, 0.29, 0.27, 1.0]
                    }
                } else if mesa {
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
    Some(
        if hero_id == "pp_mount_penguin" || theme.horizon.kind == "amphitheatre" {
            plan_mount_penguin_placement(course, field, theme, hero_id)
        } else {
            plan_catalog_horizon_hero(course, field, theme, hero_id)
        },
    )
}

/// Seat an amphitheatre horizon hero (`pp_mount_penguin`, `pp_jungle_hero_peak`, …)
/// on the dipped horizon saddle aligned with `course.horizon_bearing_rad()` or the
/// Km 0 forward sightline. Non-amphitheatre catalogue heroes use [`plan_catalog_horizon_hero`].
fn plan_mount_penguin_placement(
    course: &Course,
    field: &Field,
    theme: &Theme,
    hero_id: String,
) -> PreparedMountPenguin {
    let (center_x, center_z) = course_center_xz(course);
    let bound_r = course_bounding_radius(course, center_x, center_z);
    let start = course.position_at(0.0);
    let best_angle = alpine_mount_penguin_angle(course, theme, center_x, center_z, bound_r);

    // Keep the front apron outside the inner horizon rim and embed the
    // `-100 m * scale` bedrock apron >= 40 m below ground so the crown reads at Km 0.
    let hero_scale = theme.horizon.hero_scale;
    let scale = (hero_scale + peak_hash(best_angle, bound_r) * 0.2)
        .clamp(hero_scale - 0.2, hero_scale + 0.2);
    let min_rim_r = bound_r + ALPINE_HORIZON_INNER_PAD_M + HORIZON_HERO_FRONT_APRON_M * scale;
    let rim_r = alpine_horizon_radius(bound_r, best_angle, HORIZON_HERO_RIM_RADIAL).max(min_rim_r);
    let px = center_x + best_angle.cos() * rim_r;
    let pz = center_z + best_angle.sin() * rim_r;
    let ground = field.height(px, pz);
    let py = ground + (MOUNT_PENGUIN_APRON_DEPTH_M * scale - MOUNT_PENGUIN_BURY_MARGIN_M);
    // Local `-Z` aims toward the Km 0 / course-center midpoint for the hero front face.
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

/// Generic non-amphitheatre catalogue hero (`course.horizon_bearing_rad()` else
/// `theme.horizon.bearing_rad`).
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
    let min_rim_r = bound_r + ALPINE_HORIZON_INNER_PAD_M + HORIZON_HERO_FRONT_APRON_M * scale;
    let rim_r = alpine_horizon_radius(bound_r, best_angle, HORIZON_HERO_RIM_RADIAL).max(min_rim_r);
    let px = center_x + best_angle.cos() * rim_r;
    let pz = center_z + best_angle.sin() * rim_r;
    let ground = field.height(px, pz);
    let py = if theme.horizon.kind == "fjord" {
        // Seat the hero fjord wall right at the fjord waterline so its -100 m apron
        // plunges below the water plane instead of hovering above the sea horizon.
        course.water_table_y().unwrap_or(ground).min(ground)
    } else {
        ground + (MOUNT_PENGUIN_APRON_DEPTH_M * scale - MOUNT_PENGUIN_BURY_MARGIN_M)
    };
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
    let sea_horizon = theme.horizon.kind == "sea";
    let fjord_horizon = theme.horizon.kind == "fjord";
    let waterline_horizon = sea_horizon || fjord_horizon;

    let mut massifs = Vec::with_capacity(inner_ring + outer_ring);
    let mut push_massif = |prop_id: String, angle: f32, r: f32, scale: f32, yaw_salt: f32| {
        let x = center_x + angle.cos() * r;
        let z = center_z + angle.sin() * r;
        let ground = field.height(x, z);
        let y = if waterline_horizon {
            course.water_table_y().unwrap_or(ground).min(ground)
        } else {
            ground
        };
        // Hero front faces of `pp_massif_*` point along local `-Z`; aim broadly inward.
        let face_x = center_x - x;
        let face_z = center_z - z;
        let inward_yaw = (-face_x).atan2(-face_z);
        let yaw = inward_yaw + peak_hash(yaw_salt, angle) * 0.42;
        massifs.push(PreparedMassif {
            prop_id,
            position: [x, y, z],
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
        let scale = if sea_horizon {
            1.18
        } else if fjord_horizon {
            1.35
        } else {
            1.48
        };
        push_massif(prop_id, flank_left, bound_r + 960.0, scale, 11.3);
    }
    if inner_ring >= 2
        && let Some(prop_id) = flank_right_id
    {
        let scale = if sea_horizon {
            1.24
        } else if fjord_horizon {
            1.42
        } else {
            1.56
        };
        push_massif(prop_id, flank_right, bound_r + 1_020.0, scale, 13.7);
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
        let scale = if sea_horizon {
            1.05 + scale_t * 0.40
        } else if fjord_horizon {
            1.25 + scale_t * 0.45
        } else {
            1.38 + scale_t * 0.74
        };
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
            let scale = if sea_horizon {
                1.20 + scale_t * 0.45
            } else if fjord_horizon {
                1.55 + scale_t * 0.55
            } else {
                2.15 + scale_t * 1.00
            };
            let r =
                (bound_r + 1_620.0 + scale_t * 680.0 + peak_hash(index as f32 + 20.0, 8.3) * 55.0)
                    .clamp(bound_r + 1_450.0, bound_r + 2_350.0);
            let prop_id = massif_ids[index % massif_ids.len()].clone();
            push_massif(prop_id, angle, r, scale, 41.0 + index as f32);
        }
    }

    massifs
}

/// World-space caldera vent origin for a catalog volcano horizon hero (`pp_volcano_hero` / `pp_volcano_desert`).
#[must_use]
pub fn volcano_plume_origin_for_hero(mount: &PreparedMountPenguin) -> [f32; 3] {
    [
        mount.position[0],
        mount.position[1] + 178.0 * mount.scale,
        mount.position[2],
    ]
}

#[must_use]
pub fn build_volcano_mesh(course: &Course, field: &Field) -> (MeshData, [f32; 3]) {
    let (center_x, center_z) = course_center_xz(course);
    let bound_r = course_bounding_radius(course, center_x, center_z);
    let bearing = course.horizon_bearing_rad().unwrap_or(3.6);
    let range = bound_r + 1_850.0;
    let x0 = center_x + bearing.cos() * range;
    let z0 = center_z + bearing.sin() * range;
    let peak_h = 920.0;
    let base_r = 960.0;
    let rings = 24_i32;
    let sectors = 40_i32;
    let mut grid = Vec::new();
    for ir in 0..=rings {
        let radial = ir as f32 / rings as f32;
        for ia in 0..=sectors {
            let angle = ia as f32 / sectors as f32 * std::f32::consts::TAU;
            let crater = if radial < 0.16 {
                (1.0 - radial / 0.16) * 0.18
            } else {
                0.0
            };
            let rib = (1.0 - (angle * 3.5 + 0.4).sin().abs()).powf(1.5)
                * 0.08
                * smoothstep(0.12, 0.28, radial)
                * (1.0 - smoothstep(0.70, 0.95, radial));
            let cone = (1.0 - radial).powf(1.42) + rib;
            let r = base_r * radial.powf(0.95);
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
            let hot = smoothstep(peak_h * 0.68, peak_h * 0.88, height);
            let color = lerp_rgb([0.24, 0.23, 0.25], [0.42, 0.32, 0.28], hot);
            for (a, b, c) in [(i00, i11, i10), (i00, i01, i11)] {
                push_flat_triangle(&mut mesh, grid[a], grid[b], grid[c], color);
            }
        }
    }
    let ground = field.height(x0, z0);
    let origin = [x0, ground + peak_h * 0.80, z0];
    (mesh, origin)
}

/// Multi-plane crossed billowing volcanic plume column that reads softly from every azimuth.
#[must_use]
pub fn build_volcano_plume_mesh() -> MeshData {
    const PLANES: usize = 3;
    const STEPS: usize = 14;
    const TALL_M: f32 = 1_380.0;
    const BASE_HALF_W: f32 = 240.0;
    const TOP_HALF_W: f32 = 920.0;
    const DRIFT_X_M: f32 = 820.0;
    const DRIFT_Z_M: f32 = 400.0;

    let mut mesh = MeshData::default();
    for plane in 0..PLANES {
        let angle = plane as f32 * (std::f32::consts::PI / PLANES as f32);
        let (sa, ca) = angle.sin_cos();
        let nx = -sa;
        let nz = ca;
        for step in 0..STEPS {
            let t0 = step as f32 / STEPS as f32;
            let t1 = (step + 1) as f32 / STEPS as f32;
            let row = |t: f32| -> ([f32; 3], [f32; 3], f32) {
                let y = t * TALL_M;
                let drift = t.powf(1.55);
                let cx = DRIFT_X_M * drift;
                let cz = DRIFT_Z_M * drift;
                let hw = BASE_HALF_W + (TOP_HALF_W - BASE_HALF_W) * t.powf(0.85);
                let left = [cx - ca * hw, y, cz - sa * hw];
                let right = [cx + ca * hw, y, cz + sa * hw];
                // UV.y = 0 at top, 1 at crater base (matching shader dissipation direction)
                (left, right, 1.0 - t)
            };
            let (l0, r0, v0) = row(t0);
            let (l1, r1, v1) = row(t1);
            let normal = [nx, 0.0, nz];
            for (p, uv) in [
                (l0, [0.0, v0]),
                (r1, [1.0, v1]),
                (r0, [1.0, v0]),
                (l0, [0.0, v0]),
                (l1, [0.0, v1]),
                (r1, [1.0, v1]),
            ] {
                mesh.positions.push(p);
                mesh.normals.push(normal);
                mesh.uvs.push(uv);
            }
        }
    }
    mesh
}

#[cfg(test)]
#[allow(unused_imports)]
#[path = "horizon_tests.rs"]
mod horizon_mesh_tests;
