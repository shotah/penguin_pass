//! Sky, sun, and the course world.
//!
//! [`build_environment`] is the alpine morning. [`build_course`] lays the road,
//! the heightfield, the trees, and the start line on top of a [`Course`].

use godot::classes::directional_light_3d::{ShadowMode, SkyMode};
use godot::classes::environment::{
    AmbientSource, BgMode, FogMode, GlowBlendMode, ReflectionSource, ToneMapper,
};
use godot::classes::geometry_instance_3d::ShadowCastingSetting;
use godot::classes::light_3d::Param as LightParam;
use godot::classes::{
    DirectionalLight3D, Environment, Material, MeshInstance3D, Node3D, ProceduralSkyMaterial, Sky,
    WorldEnvironment,
};
use godot::obj::Gd;
use godot::prelude::*;

pub(crate) mod animals;
pub(crate) mod atmosphere;
pub(crate) mod bake;
pub(crate) mod crowds;
pub(crate) mod landmarks;
pub(crate) mod loader;
pub(crate) mod scenery;
pub(crate) mod stream;
pub(crate) mod terrain;
pub(crate) mod upload;
pub(crate) mod water;

use crate::assets::Catalog;
use crate::road::{self, CenterSample};
use crate::theme::Theme;
use pp_course::Course;
use pp_view::camera::ScenicSpot;
use pp_world::{PlacedLandmark, SiteKind};

pub use atmosphere::Atmosphere;
pub use scenery::ScatterReport;

pub(crate) fn scenic_spots_from_placed(placed: &[PlacedLandmark]) -> Vec<ScenicSpot> {
    placed
        .iter()
        .filter_map(|site| {
            if site.id.starts_with("creek")
                || site.id.starts_with("water")
                || site.id.starts_with("crossing_")
            {
                return None;
            }
            let prominence = match site.site {
                SiteKind::Summit | SiteKind::Vista => 1.0,
                SiteKind::Crest => 0.85,
                SiteKind::Roadside => 0.75,
                SiteKind::Bend | SiteKind::Valley => 0.55,
                SiteKind::Straight => 0.45,
            };
            Some(ScenicSpot {
                x: site.x,
                z: site.z,
                distance_m: site.distance_m,
                reveal_m: site.reveal_m,
                prominence,
            })
        })
        .collect()
}

/// Alpine morning: procedural sky, a low sun, aerial fog, AgX so snow holds detail.
pub fn build_environment(parent: &mut Gd<Node3D>, theme: &Theme, catalog: &Catalog) {
    let mut sky_mat = ProceduralSkyMaterial::new_gd();
    sky_mat.set_sky_top_color(crate::theme::rgb(theme.sky.top));
    sky_mat.set_sky_horizon_color(crate::theme::rgb(theme.sky.horizon));
    sky_mat.set_sky_curve(theme.sky.curve);
    sky_mat.set_ground_horizon_color(crate::theme::rgb(theme.sky.ground_horizon));
    sky_mat.set_ground_bottom_color(crate::theme::rgb(theme.sky.ground_bottom));
    sky_mat.set_ground_curve(0.05);
    sky_mat.set_sun_angle_max(6.0);
    sky_mat.set_sun_curve(0.16);
    sky_mat.set_energy_multiplier(theme.sky.energy);
    sky_mat.set_use_debanding(true);

    let mut sky = Sky::new_gd();
    let use_photo = theme.sky.panorama != "none";
    if use_photo && let Some(panorama) = catalog.sky_texture() {
        let mut photo = godot::classes::PanoramaSkyMaterial::new_gd();
        photo.set_panorama(&panorama);
        photo.set_energy_multiplier(theme.sky.energy);
        sky.set_material(&photo.upcast::<Material>());
    } else {
        sky.set_material(&sky_mat.upcast::<Material>());
    }

    let mut env = Environment::new_gd();
    env.set_background(BgMode::SKY);
    env.set_sky(&sky);
    env.set_ambient_source(AmbientSource::SKY);
    env.set_ambient_light_color(crate::theme::rgb(theme.sky.ground_bottom));
    env.set_ambient_light_sky_contribution(0.62);
    env.set_ambient_light_energy(theme.atmosphere.ambient);
    env.set_reflection_source(ReflectionSource::SKY);
    env.set_tonemapper(ToneMapper::AGX);
    env.set_tonemap_exposure(1.08);
    env.set_fog_enabled(true);
    env.set_fog_mode(FogMode::EXPONENTIAL);
    env.set_fog_light_color(crate::theme::rgb(theme.fog.color));
    env.set_fog_light_energy(theme.fog.energy);
    env.set_fog_density(theme.fog.density);
    env.set_fog_aerial_perspective(theme.fog.aerial);
    env.set_fog_sky_affect(0.02);
    env.set_fog_sun_scatter(0.14);
    // Height fog pools valley mist below the course's low floor while
    // `Atmosphere::update_sky` keeps `fog_height` below the rider's road.
    // Exponential fog stays the distance haze; colour and energy follow `fog_light_*`.
    let default_state = Atmosphere::default_atmosphere(theme);
    env.set_fog_height(pp_ground::BASE_MAP_DATUM_M - atmosphere::RIDER_HEIGHT_FOG_CLEARANCE_M);
    env.set_fog_height_density(atmosphere::height_fog_density(&default_state));
    env.set_adjustment_enabled(true);
    env.set_adjustment_contrast(1.05);
    env.set_adjustment_saturation(1.07);
    env.set_glow_enabled(true);
    env.set_glow_blend_mode(GlowBlendMode::SCREEN);
    env.set_glow_hdr_bleed_threshold(1.30);
    env.set_glow_intensity(0.85);
    env.set_glow_strength(1.05);
    env.set_glow_bloom(0.05);
    env.set_glow_level(0, 0.35);
    env.set_glow_level(1, 0.75);
    env.set_glow_level(2, 0.90);
    env.set_glow_level(3, 0.55);
    env.set_glow_level(4, 0.20);

    let mut world_env = WorldEnvironment::new_alloc();
    world_env.set_name("WorldEnvironment");
    world_env.set_environment(&env);
    parent.add_child(&world_env);

    let mut sun = DirectionalLight3D::new_alloc();
    sun.set_name("Sun");
    sun.set_sky_mode(SkyMode::LIGHT_ONLY);
    sun.set_rotation_degrees(Vector3::new(theme.sun.pitch, theme.sun.yaw, 0.0));
    sun.set_color(crate::theme::rgb(theme.sun.color));
    sun.set_param(LightParam::ENERGY, theme.sun.energy);
    sun.set_param(LightParam::SPECULAR, 0.15);
    sun.set_shadow(true);
    sun.set_shadow_mode(ShadowMode::PARALLEL_2_SPLITS);
    sun.set_param(LightParam::SHADOW_BIAS, 0.04);
    sun.set_param(LightParam::SHADOW_NORMAL_BIAS, 1.4);
    sun.set_param(LightParam::SHADOW_BLUR, 0.6);
    sun.set_param(LightParam::SHADOW_MAX_DISTANCE, theme.sun.shadow_distance);
    sun.set_blend_splits(true);
    parent.add_child(&sun);

    let mut atmosphere = Atmosphere::new_alloc();
    atmosphere.set_name("Atmosphere");
    parent.add_child(&atmosphere);
    atmosphere.bind_mut().apply_atmosphere(
        &default_state,
        Vector3::ZERO,
        Vector3::new(0.0, 0.0, -1.0),
        0.0,
    );
}

/// Checksum of the scatter the world would build for this course and theme.
///
/// Uses the same centreline samples, the same ground drop under the ribbon,
/// and the same relief as [`build_course`], so it matches the live world.
pub fn scatter_checksum(course: &Course, theme: &Theme) -> i64 {
    let samples = terrain::sample_centerline(course);
    let raw: Vec<[f32; 3]> = samples
        .iter()
        .map(|sample| [sample.position.x, sample.position.y, sample.position.z])
        .collect();
    let mut field = terrain::closed_course_field(course, &raw, theme);
    field.set_branch_roads(course);
    let mut placed = landmarks::prepare(course, &mut field, theme);
    placed.extend(terrain::crossing_water_landmarks(course, &field));
    let pads: Vec<(f32, f32, f32, f32)> = placed.iter().filter_map(|site| site.pad).collect();
    field.set_pads(pads);
    scenery::recompute_checksum(course, &field, theme, &placed, course.is_trail()).1
}

/// Upload a prepared closed course into `parent`.
#[allow(clippy::too_many_arguments)]
pub fn install_prepared_closed_course(
    parent: &mut Gd<Node3D>,
    prepared: bake::PreparedClosedWorld,
    course: &Course,
    catalog: &Catalog,
    theme: &Theme,
    rider_distance_m: f64,
    view_distance_m: u16,
    title_ready: bool,
) -> (ScatterReport, Vec<ScenicSpot>, stream::ClosedWorld) {
    let started = godot::classes::Time::singleton().get_ticks_msec();
    let install = upload::install_closed_streaming(
        parent,
        prepared,
        catalog,
        theme,
        rider_distance_m,
        view_distance_m,
        title_ready,
    );
    if let Some(mut atmosphere) = parent.try_get_node_as::<Atmosphere>("Atmosphere") {
        atmosphere
            .bind_mut()
            .configure_valley_clouds_for_course(course);
    }
    let elapsed = godot::classes::Time::singleton().get_ticks_msec() - started;
    let stats = &install.stats;
    godot_print!(
        "PENGUIN_PASS_WORLD ms={} chunks={} terrain_tris={} fill_tris={} backdrop_tris={} road_tris={} samples={}",
        elapsed,
        stats.chunks,
        stats.terrain_tris,
        stats.fill_tris,
        stats.backdrop_tris,
        stats.road_tris,
        stats.sample_count
    );
    let scenic_spots = scenic_spots_from_placed(&install.closed_world.prepared.placed);
    (install.report, scenic_spots, install.closed_world)
}

/// Road, start-window terrain/scatter, backdrop, and scenery for a closed loop.
pub fn build_course(
    parent: &mut Gd<Node3D>,
    course: &Course,
    theme: &Theme,
    catalog: &Catalog,
    rider_distance_m: f64,
    view_distance_m: u16,
) -> (ScatterReport, Vec<ScenicSpot>, stream::ClosedWorld) {
    use std::sync::Arc;
    use std::sync::atomic::{AtomicBool, AtomicU8};

    let mut theme = theme.clone();
    if let Some(wear) = course.road_wear() {
        theme.road_wear = wear;
    }
    let (_, textured) = terrain::terrain_material_for(catalog, &theme);
    let cancel = AtomicBool::new(false);
    let progress = AtomicU8::new(0);
    let prepared = bake::prepare_closed_world(
        Arc::new(course.clone()),
        theme.clone(),
        textured,
        &cancel,
        &progress,
    )
    .expect("prepare closed world");
    install_prepared_closed_course(
        parent,
        prepared,
        course,
        catalog,
        &theme,
        rider_distance_m,
        view_distance_m,
        true,
    )
}

/// Sky and environment plus a streaming ground window for endless roads.
pub(crate) fn build_endless(
    parent: &mut Gd<Node3D>,
    route: std::sync::Arc<pp_session::EndlessRoute>,
    theme: &Theme,
    catalog: &Catalog,
    rider_distance_m: f64,
    view_distance_m: u16,
) -> stream::EndlessWorld {
    stream::EndlessWorld::install(
        parent,
        route,
        theme,
        catalog,
        rider_distance_m,
        view_distance_m,
    )
}

pub(crate) fn add_road(
    parent: &mut Gd<Node3D>,
    course: Option<&Course>,
    samples: &[CenterSample],
    catalog: &Catalog,
    crossing_spans: &[(f64, f64)],
    theme: &Theme,
) {
    if samples.len() < 2 {
        return;
    }
    if course.is_some_and(|course| course.is_trail()) {
        add_trail(
            parent,
            course.expect("trail branch"),
            samples,
            catalog,
            theme,
        );
        return;
    }
    let asphalt = road::road_material(catalog, theme);
    let cobble = road::road_cobble_material(catalog, theme);
    let brick = road::road_brick_material(catalog, theme);
    let road_gravel = road::road_gravel_material(catalog, theme);
    let road_dirt = road::road_dirt_material(catalog, theme);
    let road_salt = road::road_salt_material(catalog, theme);
    let mut run_start: Option<usize> = None;
    let mut run_kind = bake::RoadRunKind::Asphalt;
    let mut road_index = 1usize;
    for index in 0..samples.len() {
        if inside_crossing_span(samples[index].distance_m, crossing_spans) {
            if let Some(start) = run_start.take()
                && index - start >= 2
            {
                let material = road_run_material(
                    run_kind,
                    &asphalt,
                    &cobble,
                    &brick,
                    &road_gravel,
                    &road_dirt,
                    &road_salt,
                );
                add_road_run(
                    parent,
                    course,
                    &samples[start..index],
                    &material,
                    road_index,
                );
                road_index += 1;
            }
            continue;
        }
        if index > 0 && road::samples_gap(&samples[index - 1], &samples[index]) {
            if let Some(start) = run_start.take()
                && index - start >= 2
            {
                let material = road_run_material(
                    run_kind,
                    &asphalt,
                    &cobble,
                    &brick,
                    &road_gravel,
                    &road_dirt,
                    &road_salt,
                );
                add_road_run(
                    parent,
                    course,
                    &samples[start..index],
                    &material,
                    road_index,
                );
                road_index += 1;
            }
            run_start = Some(index);
            run_kind = course
                .map(|course| bake::road_surface_kind(course, samples[index].distance_m))
                .unwrap_or(bake::RoadRunKind::Asphalt);
            continue;
        }
        let kind = course
            .map(|course| bake::road_surface_kind(course, samples[index].distance_m))
            .unwrap_or(bake::RoadRunKind::Asphalt);
        match run_start {
            None => {
                run_start = Some(index);
                run_kind = kind;
            }
            Some(start) if kind != run_kind => {
                let end = index + 1;
                if end - start >= 2 {
                    let material = road_run_material(
                        run_kind,
                        &asphalt,
                        &cobble,
                        &brick,
                        &road_gravel,
                        &road_dirt,
                        &road_salt,
                    );
                    add_road_run(parent, course, &samples[start..end], &material, road_index);
                    road_index += 1;
                }
                run_start = Some(index);
                run_kind = kind;
            }
            Some(_) => {}
        }
    }
    if let Some(start) = run_start
        && samples.len() - start >= 2
    {
        let material = road_run_material(
            run_kind,
            &asphalt,
            &cobble,
            &brick,
            &road_gravel,
            &road_dirt,
            &road_salt,
        );
        add_road_run(parent, course, &samples[start..], &material, road_index);
    }
}

fn road_run_material(
    kind: bake::RoadRunKind,
    asphalt: &Gd<godot::classes::ShaderMaterial>,
    cobble: &Gd<godot::classes::ShaderMaterial>,
    brick: &Gd<godot::classes::ShaderMaterial>,
    road_gravel: &Gd<godot::classes::ShaderMaterial>,
    road_dirt: &Gd<godot::classes::ShaderMaterial>,
    road_salt: &Gd<godot::classes::ShaderMaterial>,
) -> Gd<godot::classes::ShaderMaterial> {
    match kind {
        bake::RoadRunKind::Cobble => cobble.clone(),
        bake::RoadRunKind::Brick => brick.clone(),
        bake::RoadRunKind::RoadGravel => road_gravel.clone(),
        bake::RoadRunKind::RoadDirt => road_dirt.clone(),
        bake::RoadRunKind::RoadSalt => road_salt.clone(),
        _ => asphalt.clone(),
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum TrailBed {
    Gravel,
    Dirt,
    Plank,
}

fn trail_bed(course: &Course, distance_m: f64) -> TrailBed {
    use pp_core::RoadSurface;
    match course.surface_at(distance_m) {
        Some(RoadSurface::Gravel) => TrailBed::Gravel,
        Some(RoadSurface::OffRoad) => TrailBed::Dirt,
        Some(_) => TrailBed::Plank,
        None => TrailBed::Dirt,
    }
}

fn add_trail(
    parent: &mut Gd<Node3D>,
    course: &Course,
    samples: &[CenterSample],
    catalog: &Catalog,
    theme: &Theme,
) {
    let desert = theme.trail_tint == "desert";
    let gravel = road::trail_gravel_material(catalog, desert);
    let dirt = road::trail_dirt_material(catalog, desert);
    let plank = road::trail_plank_material();
    let mut run_start = 0usize;
    let mut run_bed = trail_bed(course, samples[0].distance_m);
    let mut trail_index = 1usize;
    for index in 1..samples.len() {
        let gap = road::samples_gap(&samples[index - 1], &samples[index]);
        let bed = trail_bed(course, samples[index].distance_m);
        if gap || bed != run_bed {
            // Share the boundary sample so gravel and dirt meet. A real gap does not.
            let end = if gap { index } else { index + 1 };
            if end - run_start >= 2 {
                let material = trail_material(run_bed, &gravel, &dirt, &plank);
                add_trail_run(parent, &samples[run_start..end], &material, trail_index);
                trail_index += 1;
            }
            run_start = index;
            run_bed = bed;
        }
    }
    if samples.len() - run_start >= 2 {
        let material = trail_material(run_bed, &gravel, &dirt, &plank);
        add_trail_run(parent, &samples[run_start..], &material, trail_index);
    }
}

fn trail_material(
    bed: TrailBed,
    gravel: &Gd<godot::classes::ShaderMaterial>,
    dirt: &Gd<godot::classes::ShaderMaterial>,
    plank: &Gd<godot::classes::ShaderMaterial>,
) -> Gd<godot::classes::ShaderMaterial> {
    match bed {
        TrailBed::Gravel => gravel.clone(),
        TrailBed::Dirt => dirt.clone(),
        TrailBed::Plank => plank.clone(),
    }
}

fn add_trail_run(
    parent: &mut Gd<Node3D>,
    samples: &[CenterSample],
    material: &Gd<godot::classes::ShaderMaterial>,
    index: usize,
) {
    if samples.len() < 2 {
        return;
    }
    let mesh = road::build_trail_ribbon(samples, road::TRAIL_WIDTH_M);
    let mut trail = MeshInstance3D::new_alloc();
    if index == 1 {
        trail.set_name("Trail");
    } else {
        trail.set_name(&format!("Trail{index}"));
    }
    trail.set_mesh(&mesh);
    trail.set_surface_override_material(0, material);
    trail.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    trail.set_ignore_occlusion_culling(true);
    trail.set_position(Vector3::new(0.0, -pp_ground::ROAD_BED_CLEARANCE_M, 0.0));
    parent.add_child(&trail);
}

fn inside_crossing_span(distance_m: f64, spans: &[(f64, f64)]) -> bool {
    spans
        .iter()
        .any(|&(start, end)| distance_m > start && distance_m < end)
}

fn add_road_run(
    parent: &mut Gd<Node3D>,
    course: Option<&Course>,
    samples: &[CenterSample],
    material: &Gd<godot::classes::ShaderMaterial>,
    index: usize,
) {
    if samples.len() < 2 {
        return;
    }
    let bank_course = course.filter(|course| {
        !course.is_trail()
            && matches!(
                samples
                    .first()
                    .map(|sample| bake::road_surface_kind(course, sample.distance_m)),
                Some(bake::RoadRunKind::Asphalt)
            )
    });
    let mesh = road::build_ribbon(samples, road::RIBBON_WIDTH_M, bank_course);
    let mut road = MeshInstance3D::new_alloc();
    if index == 1 {
        road.set_name("Road");
    } else {
        road.set_name(&format!("Road{index}"));
    }
    road.set_mesh(&mesh);
    road.set_surface_override_material(0, material);
    // The ribbon sits 8 cm up. It does not cast, so it cannot shadow-acne itself.
    road.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    road.set_ignore_occlusion_culling(true);
    parent.add_child(&road);
}
