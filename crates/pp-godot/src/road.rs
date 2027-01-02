//! Flat road ribbon. Phase 2 feeds it the course centerline; phase 1 uses a straight line.

use godot::classes::{ArrayMesh, ShaderMaterial};
use godot::obj::Gd;
use godot::prelude::*;

use crate::world::terrain::load_world_shader;

/// One centerline sample. `tangent` need not be unit length.
pub struct CenterSample {
    /// Forward centreline distance in metres.
    pub distance_m: f64,
    /// Center of the road, in meters.
    pub position: Vector3,
    /// Direction of travel.
    pub tangent: Vector3,
}

#[allow(unused_imports)]
pub use pp_world_mesh::road::{
    RIBBON_WIDTH_M, SAMPLE_GAP_M, TRAIL_CROSS, TRAIL_WIDTH_M, trail_ground_sink_m,
};

/// Paved width. The shader keeps the asphalt inside the middle 4.8 m.
pub const ASPHALT_WIDTH_M: f32 = 4.8;

/// Half-width of the dashed centre line, in metres (`from_center < 0.008`).
pub const CENTER_LINE_HALF_M: f32 = 0.008 * RIBBON_WIDTH_M;

/// Solid edge line, metres from the centre (`from_center` 0.30).
pub const EDGE_LINE_M: f32 = 0.30 * RIBBON_WIDTH_M;

/// Gravel trail bed: full width, no lane paint.
pub fn trail_gravel_material(catalog: &crate::assets::Catalog, desert: bool) -> Gd<ShaderMaterial> {
    let shader = load_world_shader("trail_gravel.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    catalog.bind_trail_gravel(&mut material);
    set_trail_desert(&mut material, desert);
    material
}

/// Dirt and duff under trees: full width, no lane paint.
pub fn trail_dirt_material(catalog: &crate::assets::Catalog, desert: bool) -> Gd<ShaderMaterial> {
    let shader = load_world_shader("trail_dirt.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    catalog.bind_trail_duff(&mut material);
    set_trail_desert(&mut material, desert);
    material
}

fn set_trail_desert(material: &mut Gd<ShaderMaterial>, desert: bool) {
    material.set_shader_parameter(
        "desert",
        &(if desert { 1.0_f32 } else { 0.0_f32 }).to_variant(),
    );
}

/// Added to the paved pose (`course_y + 0.06`); tyre contact is the node plus 0.02 m.
#[must_use]
pub fn trail_tyre_lift_m(offset_m: f32) -> f32 {
    pp_ground::trail_contact_lift_m(trail_cross_drop_m(offset_m.abs()))
}

fn trail_cross_drop_m(lateral_m: f32) -> f32 {
    let edge = TRAIL_CROSS.last().expect("trail cross-section").0.abs();
    if lateral_m >= edge {
        return 0.12;
    }
    let center = TRAIL_CROSS.len() / 2;
    for idx in center..TRAIL_CROSS.len() - 1 {
        let (l0, d0) = TRAIL_CROSS[idx];
        let (l1, d1) = TRAIL_CROSS[idx + 1];
        let a0 = l0.abs();
        let a1 = l1.abs();
        if lateral_m >= a0 && lateral_m <= a1 {
            let span = a1 - a0;
            let t = if span.abs() < f32::EPSILON {
                0.0
            } else {
                (lateral_m - a0) / span
            };
            return d0 + (d1 - d0) * t;
        }
    }
    TRAIL_CROSS[center].1
}

/// Short bridge decks on trail routes.
pub fn trail_plank_material() -> Gd<ShaderMaterial> {
    let shader = load_world_shader("trail_plank.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material
}

fn stylized_road_material(
    catalog: &crate::assets::Catalog,
    road_style: i32,
    surface_id: &str,
) -> Gd<ShaderMaterial> {
    let shader = load_world_shader("road_stylized.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material.set_shader_parameter("road_style", &road_style.to_variant());
    catalog.bind_road_surface(&mut material, surface_id);
    material
}

fn verge_ground_color(theme: &crate::theme::Theme) -> [f32; 3] {
    let base = theme
        .ground
        .first()
        .map(|layer| layer.color)
        .unwrap_or(theme.verge_color);
    let mix = |a: [f32; 3], b: [f32; 3], t: f32| {
        [
            a[0] + (b[0] - a[0]) * t,
            a[1] + (b[1] - a[1]) * t,
            a[2] + (b[2] - a[2]) * t,
        ]
    };
    match theme.ground_style.as_str() {
        "desert_sand" | "cinder_ash" | "coast_strand" | "harbour_quay" => base,
        // Match the warm desert mesa sand (`s_mesa_sand`) for paved asphalt shoulders
        // on elevated mesa climbs; `road_salt_material` sets its own alkali/salt verge.
        "salt_playa" => [0.765, 0.595, 0.425],
        "farmland_crops" | "vineyard_rows" => mix(theme.verge_color, base, 0.35),
        "gorge_limestone" => mix(theme.verge_color, base, 0.45),
        "fjord_turf" => base,
        "jungle_canopy" => mix(base, [0.231, 0.478, 0.278], 0.25),
        _ => mix(base, [0.43, 0.55, 0.28], 0.40),
    }
}

fn set_stylized_verge(material: &mut Gd<ShaderMaterial>, theme: &crate::theme::Theme) {
    material.set_shader_parameter(
        "verge_color",
        &crate::theme::rgb(theme.verge_color).to_variant(),
    );
    material.set_shader_parameter(
        "verge_ground_color",
        &crate::theme::rgb(verge_ground_color(theme)).to_variant(),
    );
}

/// Town cobble carriageway with granite kerbs and a soft biome-matched verge.
pub fn road_cobble_material(
    catalog: &crate::assets::Catalog,
    theme: &crate::theme::Theme,
) -> Gd<ShaderMaterial> {
    let mut material = stylized_road_material(catalog, 0, "road_cobble");
    set_stylized_verge(&mut material, theme);
    let temple_weather = if theme.ground_style == "jungle_canopy" {
        1.0_f32
    } else {
        0.0_f32
    };
    material.set_shader_parameter("temple_weather", &temple_weather.to_variant());
    material
}

/// Brick-paved town street with stone kerbs and a soft biome-matched verge.
pub fn road_brick_material(
    catalog: &crate::assets::Catalog,
    theme: &crate::theme::Theme,
) -> Gd<ShaderMaterial> {
    let mut material = stylized_road_material(catalog, 1, "road_brick");
    set_stylized_verge(&mut material, theme);
    material
}

/// Full-width compacted gravel road with organic wheel ruts and biome-matched verge.
pub fn road_gravel_material(
    catalog: &crate::assets::Catalog,
    theme: &crate::theme::Theme,
) -> Gd<ShaderMaterial> {
    let mut material = stylized_road_material(catalog, 2, "road_gravel");
    set_stylized_verge(&mut material, theme);
    material
}

/// Full-width dirt road with organic wheel ruts and biome-matched verge.
pub fn road_dirt_material(
    catalog: &crate::assets::Catalog,
    theme: &crate::theme::Theme,
) -> Gd<ShaderMaterial> {
    let mut material = stylized_road_material(catalog, 3, "road_dirt");
    set_stylized_verge(&mut material, theme);
    material
}

/// Full-width compacted salt-flats track with layered tire tracks and seamless playa verge.
pub fn road_salt_material(
    catalog: &crate::assets::Catalog,
    theme: &crate::theme::Theme,
) -> Gd<ShaderMaterial> {
    let mut material = stylized_road_material(catalog, 4, "road_salt");
    set_stylized_verge(&mut material, theme);
    material
}

/// Weathered asphalt shader with wheel tracks, patches, tar snakes, worn lane paint,
/// and a biome-matched gravel shoulder.
///
/// `UV.x` runs across the road (0 left, 1 right). `UV.y` is distance in meters.
pub fn road_material(
    catalog: &crate::assets::Catalog,
    theme: &crate::theme::Theme,
) -> Gd<ShaderMaterial> {
    let shader = load_world_shader("road_asphalt.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    catalog.bind_road(&mut material);
    set_stylized_verge(&mut material, theme);
    material.set_shader_parameter("road_wear", &theme.road_wear_unit().to_variant());
    let nordic = if theme.ground_style == "fjord_turf" {
        1.0_f32
    } else {
        0.0
    };
    material.set_shader_parameter("nordic_style", &nordic.to_variant());
    material
}

/// Build a ribbon `width_m` wide. The paved carriageway stays flat across its width
/// while the outer gravel shoulders slope down to meet the terrain bed.
/// Re-export for rider/bot tyre contact and chase camera framing.
pub use crate::world::bake::{road_bank_tyre_dy, smoothed_road_bank_rad};

pub fn build_ribbon(
    samples: &[CenterSample],
    width_m: f32,
    course: Option<&pp_course::Course>,
) -> Gd<ArrayMesh> {
    if samples.len() < 2 {
        return ArrayMesh::new_gd();
    }
    let points: Vec<crate::world::bake::CenterPoint> = samples
        .iter()
        .map(|s| crate::world::bake::CenterPoint {
            distance_m: s.distance_m,
            position: [s.position.x, s.position.y, s.position.z],
            tangent: [s.tangent.x, s.tangent.y, s.tangent.z],
        })
        .collect();
    let data = crate::world::bake::build_road_ribbon_data(&points, width_m, course);
    crate::mesh_util::upload_mesh(&data)
}

/// Build a trail ribbon: tread at `TRAIL_WIDTH_M`, banks out to [`TRAIL_STRIP_WIDTH_M`].
///
/// The two edges move on their own. Straights stay narrower. The outside of a
/// bend pushes out and the inside tucks in, with a lumpy offset so the shape
/// is not a smooth blob.
pub fn build_trail_ribbon(samples: &[CenterSample], width_m: f32) -> Gd<ArrayMesh> {
    if samples.len() < 2 {
        return ArrayMesh::new_gd();
    }
    debug_assert!((width_m - TRAIL_WIDTH_M).abs() < f32::EPSILON);
    let points: Vec<crate::world::bake::CenterPoint> = samples
        .iter()
        .map(|s| crate::world::bake::CenterPoint {
            distance_m: s.distance_m,
            position: [s.position.x, s.position.y, s.position.z],
            tangent: [s.tangent.x, s.tangent.y, s.tangent.z],
        })
        .collect();
    let data = crate::world::bake::build_trail_ribbon_data(&points, width_m);
    crate::mesh_util::upload_mesh(&data)
}

#[cfg(test)]
fn raw_trail_edges(curvature: f32, distance_m: f32) -> (f32, f32) {
    let corner = (curvature.abs() / 0.035).clamp(0.0, 1.0);
    let base = 0.62 + corner * 0.02;
    let outside = corner * 0.14;
    let inside = corner * 0.02;
    let (mut left, mut right) = if curvature > 0.0 {
        (base - inside, base + outside)
    } else {
        (base + outside, base - inside)
    };
    let wander = 0.08 + corner * 0.02;
    left += wander * edge_wander(distance_m, 1.3);
    right += wander * edge_wander(distance_m, 4.9);
    (left.clamp(0.56, 0.82), right.clamp(0.56, 0.82))
}

/// Lumpy offset in about `-1..=1`. The two sines are not a single wave, so
/// the edge does not swell and shrink on a regular beat.
#[cfg(test)]
fn edge_wander(distance_m: f32, seed: f32) -> f32 {
    let along = distance_m;
    let a = (along * 0.37 + seed).sin();
    let b = (along * 0.13 + seed * 1.7).sin();
    let c = (along * 0.71 + seed * 0.41).sin();
    a * b * 0.65 + c * 0.35
}

fn unit_or(vector: Vector3, fallback: Vector3) -> Vector3 {
    if vector.length_squared() < 1.0e-8 {
        fallback
    } else {
        vector.normalized()
    }
}

/// True when two centre samples should not share one ribbon strip.
#[must_use]
pub fn samples_gap(left: &CenterSample, right: &CenterSample) -> bool {
    left.position.distance_to(right.position) > SAMPLE_GAP_M
}

/// Horizontal perpendicular to `tangent`, pointing to the rider's right.
pub fn flat_right(tangent: Vector3) -> Vector3 {
    let flat = Vector3::new(tangent.x, 0.0, tangent.z);
    let forward = unit_or(flat, Vector3::FORWARD);
    // forward × up, with up = +Y.
    Vector3::new(-forward.z, 0.0, forward.x)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sample_gap_splits_when_far_apart() {
        let left = CenterSample {
            distance_m: 0.0,
            position: Vector3::ZERO,
            tangent: Vector3::FORWARD,
        };
        let right = CenterSample {
            distance_m: 4.0,
            position: Vector3::new(4.0, 0.0, 0.0),
            tangent: Vector3::FORWARD,
        };
        assert!(samples_gap(&left, &right));
        let near = CenterSample {
            distance_m: 2.0,
            position: Vector3::new(2.0, 0.0, 0.0),
            tangent: Vector3::FORWARD,
        };
        assert!(!samples_gap(&left, &near));
    }

    #[test]
    fn trail_edges_narrow_on_a_straight_and_flare_outside_a_bend() {
        let (left, right) = raw_trail_edges(0.0, 40.0);
        assert!(left < 1.0 && right < 1.0, "straight {left} {right}");
        assert!((left - right).abs() > 0.01, "edges should not match");
        let (inside, outside) = raw_trail_edges(0.05, 40.0);
        assert!(outside > inside, "left turn should widen the right edge");
        let (wide_left, tight_right) = raw_trail_edges(-0.05, 40.0);
        assert!(
            wide_left > tight_right,
            "right turn should widen the left edge"
        );
    }

    #[test]
    fn trail_tyre_lift_centre_matches_tread() {
        assert!((trail_tyre_lift_m(0.0) - (-0.22)).abs() < 1.0e-5);
        assert!(
            (trail_tyre_lift_m(0.48) - (-0.22)).abs() < 0.02,
            "flat tread lift {}",
            trail_tyre_lift_m(0.48)
        );
        assert!((trail_tyre_lift_m(1.65) - (-0.34)).abs() < 1.0e-5);
    }

    #[test]
    fn trail_ground_sink_covers_segment_midpoint_and_fades_out() {
        let bank = trail_ground_sink_m(0.707);
        assert!((bank - 0.12).abs() < 0.02, "bank sink {bank}");
        assert!(trail_ground_sink_m(5.0).abs() < 1.0e-5);
        assert!(trail_ground_sink_m(6.0).abs() < 1.0e-5);
    }

    #[test]
    fn trail_cross_section_is_gently_crowned_not_v_shaped() {
        let center = trail_cross_drop_m(0.0);
        let mid_tread = trail_cross_drop_m(0.32);
        let tread_edge = trail_cross_drop_m(0.64);
        assert!(
            center <= mid_tread && mid_tread <= tread_edge,
            "crown ordering center={center} mid={mid_tread} edge={tread_edge}"
        );
        let mut min_drop = f32::MAX;
        let mut max_drop = f32::MIN;
        for step in 0..=24 {
            let lateral = step as f32 * 0.02;
            let drop = trail_cross_drop_m(lateral);
            min_drop = min_drop.min(drop);
            max_drop = max_drop.max(drop);
        }
        assert!(
            max_drop - min_drop < 0.02,
            "rideable tread variation {}",
            max_drop - min_drop
        );
    }

    #[test]
    fn road_shaders_declare_biome_verge_and_native_wetness() {
        let asphalt = include_str!("../../../godot/shaders/road_asphalt.gdshader");
        for token in [
            "uniform sampler2D asphalt_normal",
            "uniform sampler2D stamp_tex",
            "uniform sampler2D stamp_normal",
            "uniform float has_normal",
            "uniform float has_stamps",
            "uniform float road_wear",
            "uniform float wetness",
            "uniform float snow_cover",
            "uniform vec3 verge_color",
            "uniform vec3 verge_ground_color",
            "NORMAL_MAP",
        ] {
            assert!(
                asphalt.contains(token),
                "road_asphalt.gdshader missing {token}"
            );
        }
        let stylized = include_str!("../../../godot/shaders/road_stylized.gdshader");
        for token in [
            "uniform float wetness",
            "uniform float snow_cover",
            "uniform vec3 verge_color",
            "uniform vec3 verge_ground_color",
            "road_style == 4",
        ] {
            assert!(
                stylized.contains(token),
                "road_stylized.gdshader missing {token}"
            );
        }
    }
}
