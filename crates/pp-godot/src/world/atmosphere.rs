//! Applies an [`pp_atmosphere::AtmosphereState`] to the sun, sky, fog, road, and rider.
//!
//! [`Atmosphere::default_atmosphere`] is clear noon for the loaded theme.
//! [`build_environment`] applies it so a ride that never calls in stays on
//! the theme's daytime look.

use godot::classes::directional_light_3d::SkyMode;
use godot::classes::geometry_instance_3d::ShadowCastingSetting;
use godot::classes::gpu_particles_3d::TransformAlign;
use godot::classes::light_3d::Param as LightParam;
use godot::classes::mesh::{ArrayType, PrimitiveType};
use godot::classes::multi_mesh::TransformFormat;
use godot::classes::particle_process_material::{EmissionShape, Parameter};
use godot::classes::{
    ArrayMesh, DirectionalLight3D, GpuParticles3D, Material, Mesh, MeshInstance3D, MultiMesh,
    MultiMeshInstance3D, Node3D, ParticleProcessMaterial, ProceduralSkyMaterial, QuadMesh,
    ShaderMaterial, Sky, SphereMesh, SpotLight3D, WorldEnvironment,
};
use std::cell::RefCell;

use godot::obj::{Base, Gd, InstanceId, WithBaseField};
use godot::prelude::*;
use pp_atmosphere::{
    AtmosphereState, PrecipKind, TimeOfDay, Weather, atmosphere_at_theme, hour_at,
    rainbow_sun_factor,
};
use pp_course::Course;

use super::terrain::load_world_shader;

#[derive(Clone)]
struct RoadHazeLive {
    haze: Color,
    horizon: Color,
    ridge_start: f32,
    ridge_strength: f32,
}

#[derive(Default)]
struct WeatherMaterialRegistry {
    snapshot_wet: f32,
    snapshot_snow: f32,
    applied_wet: f32,
    applied_snow: f32,
    materials: Vec<(InstanceId, bool, bool)>,
    latest_road_haze: Option<RoadHazeLive>,
}

impl WeatherMaterialRegistry {
    fn record_snapshot(&mut self, wet: f32, snow: f32) {
        self.snapshot_wet = wet;
        self.snapshot_snow = snow;
    }

    fn weather_unchanged(&self, wet: f32, snow: f32) -> bool {
        (wet - self.applied_wet).abs() < 0.001 && (snow - self.applied_snow).abs() < 0.001
    }

    fn prune_entries(&mut self) {
        self.materials
            .retain(|(id, _, _)| Gd::<ShaderMaterial>::try_from_instance_id(*id).is_ok());
    }

    fn apply_new_material(
        &self,
        material: &mut Gd<ShaderMaterial>,
        takes_wetness: bool,
        takes_haze: bool,
    ) {
        if takes_wetness {
            material.set_shader_parameter("wetness", &self.snapshot_wet.to_variant());
        }
        material.set_shader_parameter("snow_cover", &self.snapshot_snow.to_variant());
        if takes_haze && let Some(live) = self.latest_road_haze.as_ref() {
            apply_road_haze_to_material(material, live);
        }
    }

    fn push_all(&mut self, wet: f32, snow: f32) {
        let wet_v = wet.to_variant();
        let snow_v = snow.to_variant();
        self.materials.retain_mut(|(id, takes_wetness, _)| {
            let Ok(mut material) = Gd::<ShaderMaterial>::try_from_instance_id(*id) else {
                return false;
            };
            if *takes_wetness {
                material.set_shader_parameter("wetness", &wet_v);
            }
            material.set_shader_parameter("snow_cover", &snow_v);
            true
        });
        self.applied_wet = wet;
        self.applied_snow = snow;
    }

    fn push_road_haze(&mut self) {
        let Some(live) = self.latest_road_haze.clone() else {
            return;
        };
        self.materials.retain_mut(|(id, _, takes_haze)| {
            let Ok(mut material) = Gd::<ShaderMaterial>::try_from_instance_id(*id) else {
                return false;
            };
            if *takes_haze {
                apply_road_haze_to_material(&mut material, &live);
            }
            true
        });
    }
}

fn apply_road_haze_to_material(material: &mut Gd<ShaderMaterial>, live: &RoadHazeLive) {
    material.set_shader_parameter("haze_color", &live.haze.to_variant());
    material.set_shader_parameter("horizon_color", &live.horizon.to_variant());
    material.set_shader_parameter("ridge_haze_start", &live.ridge_start.to_variant());
    material.set_shader_parameter("ridge_haze_strength", &live.ridge_strength.to_variant());
}

thread_local! {
    static WEATHER_MATERIAL_REGISTRY: RefCell<WeatherMaterialRegistry> =
        RefCell::new(WeatherMaterialRegistry::default());
}

/// Remember a road or street paving material for live wetness and snow updates.
pub(crate) fn register_weather_material(material: &Gd<ShaderMaterial>, takes_wetness: bool) {
    WEATHER_MATERIAL_REGISTRY.with(|registry| {
        let mut registry = registry.borrow_mut();
        registry.prune_entries();
        let id = material.instance_id();
        if registry
            .materials
            .iter()
            .any(|(existing, _, _)| *existing == id)
        {
            return;
        }
        let mut mat = material.clone();
        registry.apply_new_material(&mut mat, takes_wetness, false);
        registry.materials.push((id, takes_wetness, false));
    });
}

/// Opt a [`RoadMaterials`] entry into live haze colours from terrain atmosphere.
pub(crate) fn register_road_haze_material(material: &Gd<ShaderMaterial>) {
    WEATHER_MATERIAL_REGISTRY.with(|registry| {
        let mut registry = registry.borrow_mut();
        registry.prune_entries();
        let id = material.instance_id();
        if let Some((_, _, takes_haze)) = registry
            .materials
            .iter_mut()
            .find(|(existing, _, _)| *existing == id)
        {
            *takes_haze = true;
        } else {
            let mut mat = material.clone();
            registry.apply_new_material(&mut mat, false, true);
            registry.materials.push((id, false, true));
            return;
        }
        if let Some(live) = registry.latest_road_haze.clone() {
            let mut mat = material.clone();
            apply_road_haze_to_material(&mut mat, &live);
        }
    });
}

pub(crate) fn apply_road_haze_colors(
    haze: Color,
    horizon: Color,
    ridge_start: f32,
    ridge_strength: f32,
) {
    WEATHER_MATERIAL_REGISTRY.with(|registry| {
        let mut registry = registry.borrow_mut();
        registry.latest_road_haze = Some(RoadHazeLive {
            haze,
            horizon,
            ridge_start,
            ridge_strength,
        });
        registry.push_road_haze();
    });
}

const PRECIP_COUNT: u32 = 640;
const VOL_X: f32 = 22.0;
const VOL_Y: f32 = 12.0;
const VOL_Z: f32 = 22.0;
const SNOW_VOL_X: f32 = 18.0;
const SNOW_VOL_Y: f32 = 10.5;
const SNOW_VOL_Z: f32 = 18.0;
const DUST_VOL_X: f32 = 20.0;
const DUST_VOL_Y: f32 = 5.5;
const DUST_VOL_Z: f32 = 18.0;
const PRECIP_SPEED_MIN: f32 = 0.85;
const PRECIP_SPEED_MAX: f32 = 1.25;
const RAIN_FALL_MPS: f32 = 17.5;
const SNOW_FALL_MPS: f32 = 1.75;
const DUST_DRIFT_MPS: f32 = 5.0;
const PRECIP_RAIN: &str = "PrecipRain";
const PRECIP_SNOW: &str = "PrecipSnow";
const PRECIP_DUST: &str = "PrecipDust";
const CLOUD_DOME_RADIUS_M: f32 = 12_500.0;
const CLOUD_AZIMUTH_SEGS: u32 = 36;
const CLOUD_ELEV_RINGS: u32 = 14;
const WISP_BOX_M: f32 = 6_400.0;
const WISP_COUNT: u32 = 10;
const RAINBOW_DIST_M: f32 = 850.0;
const RAINBOW_INNER_R_M: f32 = 300.0;
const RAINBOW_OUTER_R_M: f32 = 385.0;
const RAINBOW_PRIMARY_R_M: f32 = 325.0;
const RAINBOW_SEGMENTS: u32 = 72;
const SUN_DIST_M: f32 = 14_000.0;
const SUN_DISC_SIZE_M: f32 = 1_450.0;
const SUN_HALO_SIZE_M: f32 = 5_400.0;
const MOON_DIST_M: f32 = 13_500.0;
const MOON_RADIUS_M: f32 = 580.0;
const MOON_HALO_SIZE_M: f32 = 2_850.0;
const STAR_DIST_M: f32 = 14_800.0;
const STAR_COUNT: u32 = 420;
const POST_RAIN_FADE_IN_S: f32 = 4.0;
const POST_RAIN_HOLD_S: f32 = 28.0;
const POST_RAIN_FADE_OUT_S: f32 = 18.0;
const POST_RAIN_TOTAL_S: f32 = POST_RAIN_FADE_IN_S + POST_RAIN_HOLD_S + POST_RAIN_FADE_OUT_S;
/// Minimum vertical clearance between the rider's road and the height-fog ceiling
/// in clear/cloudy air. Keeps asphalt, lane lines, and oncoming descents clear even
/// on courses whose road drops below `BASE_MAP_DATUM_M` (such as `welcome_to_the_jungle`).
pub(crate) const RIDER_HEIGHT_FOG_CLEARANCE_M: f32 = 22.0;
/// Tighter clearance in dense Fog weather so valley banks pool with pea-soup mist
/// while the road immediately under and ahead of the rider stays readable.
const FOG_WEATHER_CLEARANCE_M: f32 = 10.0;
/// Maximum rise above a course's lowest point for the valley height-fog deck.
const VALLEY_FOG_MAX_RISE_M: f32 = 65.0;

/// Godot `Environment::fog_height_density` derived from live `AtmosphereState`.
///
/// Follows both `valley_cloud_opacity` (biome + weather valley mist) and
/// `fog_density` (clear light haze -> thicker cloudy/rain/snow -> thick valley
/// pea soup in Fog weather, tracking any live `pp-atmosphere` fog variation).
#[must_use]
pub(crate) fn height_fog_density(state: &AtmosphereState) -> f32 {
    let valley = state.valley_cloud_opacity.clamp(0.0, 1.0);
    let weather_boost = (state.fog_density.max(0.0) * 18.0).clamp(0.0, 0.14);
    let base = valley * 0.035;
    (base + weather_boost * (0.35 + 0.65 * valley)).clamp(0.0, 0.18)
}

fn rider_height_fog_clearance_m(state: &AtmosphereState) -> f32 {
    let fog_t = smoothstep(0.0006, 0.0022, state.fog_density);
    RIDER_HEIGHT_FOG_CLEARANCE_M - fog_t * (RIDER_HEIGHT_FOG_CLEARANCE_M - FOG_WEATHER_CLEARANCE_M)
}

#[derive(Clone, Copy)]
struct LastTerrainHaze {
    fog_color: [f32; 3],
    sky_horizon: [f32; 3],
    snow_cover: f32,
    fog_density: f32,
    terrain_children: i32,
}

#[derive(Clone, Copy)]
struct LastCloudStatic {
    sun_dir: Vector3,
    cloud_lit: [f32; 3],
    cloud_shadow: [f32; 3],
    sky_horizon: [f32; 3],
    sun_tint: [f32; 3],
    sun_scatter: f32,
    coverage: f32,
    density: f32,
    opacity: f32,
    show: bool,
    cloud_seed: f32,
}

#[derive(Clone, Copy)]
struct LastSunVisual {
    sun_elevation_deg: f32,
    sun_azimuth_deg: f32,
    sun_color: [f32; 3],
    fog_density: f32,
    precip_intensity: f32,
}

#[derive(Clone, Copy)]
struct LastMoonVisual {
    moon_elevation_deg: f32,
    moon_azimuth_deg: f32,
    moon_illumination: f32,
    sun_elevation_deg: f32,
    sun_azimuth_deg: f32,
    stars: f32,
    fog_density: f32,
    precip_intensity: f32,
    sky_zenith: [f32; 3],
}

#[derive(Clone, Copy)]
struct LastSkyState {
    fog_color: [f32; 3],
    fog_energy: f32,
    fog_density: f32,
    fog_aerial: f32,
    fog_height: f32,
    fog_height_density: f32,
    ambient_color: [f32; 3],
    ambient_energy: f32,
    tonemap_exposure: f32,
    sky_zenith: [f32; 3],
    sky_horizon: [f32; 3],
    sky_ground: [f32; 3],
    ground_bottom: [f32; 3],
    sky_curve: f32,
    sky_energy: f32,
    clear_day: bool,
}

/// Sky, sun, headlight, clouds, rainbow, and precipitation for one course.
#[derive(GodotClass)]
#[class(base = Node3D)]
pub struct Atmosphere {
    base: Base<Node3D>,
    procedural: Option<Gd<ProceduralSkyMaterial>>,
    saved_sky: Option<Gd<Material>>,
    last_sky: Option<LastSkyState>,
    shown_wet: f32,
    shown_snow_cover: f32,
    shown_precip: f32,
    shown_rainbow: f32,
    rainbow_dir: Option<Vector3>,
    was_raining: bool,
    post_rain_elapsed: Option<f32>,
    shown_precip_kind: PrecipKind,
    cloud_time: f32,
    shown_cloud_coverage: f32,
    shown_cloud_density: f32,
    cloud_wind_offset: Vector2,
    cloud_seed: f32,
    last_haze: Option<LastTerrainHaze>,
    last_cloud_static: Option<LastCloudStatic>,
    last_cloud_anim_time: f32,
    last_sun_visual: Option<LastSunVisual>,
    last_moon_visual: Option<LastMoonVisual>,
    effects_ready: bool,
    valley_wisp_deck_y: f32,
    valley_fog_ceiling_y: f32,
    rider_covered: bool,
}

#[godot_api]
impl INode3D for Atmosphere {
    fn init(base: Base<Node3D>) -> Self {
        let cloud_seed = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map_or(42.0, |duration| {
                let nanos = duration.as_nanos() as u64;
                let hash = nanos.wrapping_mul(747_796_405).wrapping_add(2_891_336_453);
                let mixed = (hash >> 16) ^ hash;
                1.0 + (mixed % 996_000) as f32 / 1_000.0
            });
        Self {
            base,
            procedural: None,
            saved_sky: None,
            last_sky: None,
            shown_wet: 0.0,
            shown_snow_cover: 0.0,
            shown_precip: 0.0,
            shown_rainbow: 0.0,
            rainbow_dir: None,
            was_raining: false,
            post_rain_elapsed: None,
            shown_precip_kind: PrecipKind::None,
            cloud_time: 0.0,
            shown_cloud_coverage: 0.16,
            shown_cloud_density: 0.34,
            cloud_wind_offset: Vector2::ZERO,
            cloud_seed,
            last_haze: None,
            last_cloud_static: None,
            last_cloud_anim_time: f32::NEG_INFINITY,
            last_sun_visual: None,
            last_moon_visual: None,
            effects_ready: false,
            valley_wisp_deck_y: 445.0,
            valley_fog_ceiling_y: pp_ground::BASE_MAP_DATUM_M,
            rider_covered: false,
        }
    }
}

#[godot_api]
impl Atmosphere {
    /// Drive the look from the inspection script.
    ///
    /// `weather` is `clear`, `cloudy`, `rain`, `snow`, `fog`, `auto`, or
    /// `rainbow` / `after-rain` (post-rain clearing with rainbow).
    /// A call snaps. The rider vectors are world space.
    #[func]
    #[allow(clippy::too_many_arguments)]
    fn apply_named(
        &mut self,
        theme: GString,
        hour: f64,
        weather: GString,
        x: f32,
        y: f32,
        z: f32,
        fx: f32,
        fy: f32,
        fz: f32,
    ) {
        let weather_str = weather.to_string();
        let (loaded, _) = crate::theme::load_named(theme.to_string().as_str());
        let mut state = atmosphere_at_theme(&loaded, hour as f32, parse_weather(&weather_str));
        if matches!(weather_str.as_str(), "rainbow" | "after-rain") {
            state.wetness = 0.42;
            state.rainbow = 0.92 * rainbow_sun_factor(state.sun_elevation_deg);
        }
        self.rider_covered = false;
        self.apply_atmosphere(&state, Vector3::new(x, y, z), Vector3::new(fx, fy, fz), 0.0);
    }
}

impl Atmosphere {
    /// Whether the rider is under a gallery roof or covered bridge span.
    pub fn set_rider_covered(&mut self, covered: bool) {
        self.rider_covered = covered;
    }

    /// Clear noon for `theme`. Matches the loaded daytime look.
    #[must_use]
    pub fn default_atmosphere(theme: &crate::theme::Theme) -> AtmosphereState {
        atmosphere_at_theme(theme, hour_at(TimeOfDay::Day, 0.0), Weather::Clear)
    }

    /// World-space altitude for the valley cloud deck (~445 m on high passes).
    #[must_use]
    pub fn valley_wisp_deck_world_y(max_course_elevation_m: f32) -> f32 {
        if max_course_elevation_m < 300.0 {
            let blend = (max_course_elevation_m / 300.0).clamp(0.0, 1.0);
            return 120.0 + blend * 180.0;
        }
        445.0
    }

    /// World-space ceiling for valley height fog, anchored to the course's low floor.
    #[must_use]
    pub fn valley_fog_ceiling_world_y(
        min_course_elevation_m: f32,
        max_course_elevation_m: f32,
    ) -> f32 {
        let span = (max_course_elevation_m - min_course_elevation_m).max(0.0);
        min_course_elevation_m + (span * 0.34).clamp(0.0, VALLEY_FOG_MAX_RISE_M)
    }

    fn course_elevation_bounds_m(course: &Course) -> (f32, f32) {
        let steps = (course.length_m() / 50.0).ceil().max(1.0) as i32;
        let mut min_y = f32::INFINITY;
        let mut max_y = f32::NEG_INFINITY;
        for index in 0..=steps {
            let distance = course.length_m() * f64::from(index) / f64::from(steps.max(1));
            let y = course.elevation_at(distance);
            min_y = min_y.min(y);
            max_y = max_y.max(y);
        }
        if min_y.is_finite() && max_y.is_finite() {
            (min_y, max_y)
        } else {
            (pp_ground::BASE_MAP_DATUM_M, pp_ground::BASE_MAP_DATUM_M)
        }
    }

    /// Tune wispy valley clouds and valley height-fog ceiling from course elevation range.
    pub fn configure_valley_clouds_for_course(&mut self, course: &Course) {
        let (min_y, max_y) = Self::course_elevation_bounds_m(course);
        self.valley_wisp_deck_y = Self::valley_wisp_deck_world_y(max_y.max(0.0));
        self.valley_fog_ceiling_y = Self::valley_fog_ceiling_world_y(min_y, max_y);
        self.invalidate_mesh_shader_caches();
    }

    fn invalidate_mesh_shader_caches(&mut self) {
        self.last_haze = None;
        self.last_sky = None;
        self.last_cloud_static = None;
        self.last_cloud_anim_time = f32::NEG_INFINITY;
        self.last_sun_visual = None;
        self.last_moon_visual = None;
    }

    /// Push `state` onto the sun, sky, fog, wet road, headlight, and precipitation.
    ///
    /// `dt_s` eases wetness and precipitation. Zero snaps, which is what the
    /// world build and the inspection pictures use.
    pub fn apply_atmosphere(
        &mut self,
        state: &AtmosphereState,
        rider_pos: Vector3,
        rider_forward: Vector3,
        dt_s: f32,
    ) {
        let blend = if dt_s <= 0.0 {
            1.0
        } else {
            (dt_s * 2.5).clamp(0.0, 1.0)
        };
        let snow_blend = if dt_s <= 0.0 {
            1.0
        } else {
            (dt_s * 1.2).clamp(0.0, 1.0)
        };
        let dt_clamped = dt_s.clamp(0.0, 0.1);
        self.shown_wet += (state.wetness - self.shown_wet) * blend;
        self.shown_snow_cover += (state.snow_cover - self.shown_snow_cover) * snow_blend;
        self.shown_precip += (state.precip_intensity - self.shown_precip) * blend;
        self.shown_cloud_coverage += (state.cloud_coverage - self.shown_cloud_coverage) * blend;
        self.shown_cloud_density += (state.cloud_density - self.shown_cloud_density) * blend;
        self.cloud_wind_offset +=
            Vector2::new(state.cloud_wind_mps[0], state.cloud_wind_mps[1]) * dt_clamped;
        let manual_rainbow = self.step_post_rain_rainbow(state, dt_s, dt_clamped);
        let target_rainbow = state.rainbow.max(manual_rainbow);
        self.shown_rainbow += (target_rainbow - self.shown_rainbow) * blend;
        self.cloud_time += dt_clamped;
        self.ensure_effects();
        let forward = unit(rider_forward, Vector3::new(0.0, 0.0, -1.0));
        if self.base().is_inside_tree() {
            self.base_mut().set_global_position(rider_pos);
        }
        self.update_sun(state);
        self.update_sun_visual(state);
        self.update_sky(state, rider_pos.y);
        self.update_terrain_haze(state);
        self.update_clouds(state, rider_pos);
        self.update_rainbow(state, forward);
        self.update_headlight(state, rider_pos, forward);
        self.update_precip(state, forward);
        self.update_stars(state);
        self.update_moon(state);
        self.update_road();
    }

    /// Keep rain, snow, and dust in the tree, hidden, so particle pipelines compile
    /// before weather turns them on. Does not change the live precip look.
    pub fn warm_hidden_precip(&mut self) {
        self.ensure_effects();
        for kind in [PrecipKind::Rain, PrecipKind::Snow, PrecipKind::Dust] {
            let Some(mut precip) = self
                .base()
                .try_get_node_as::<GpuParticles3D>(precip_node_name(kind))
            else {
                continue;
            };
            precip.set_visible(false);
            precip.set_emitting(true);
        }
        self.hide_precip();
    }

    fn step_post_rain_rainbow(
        &mut self,
        state: &AtmosphereState,
        dt_s: f32,
        dt_clamped: f32,
    ) -> f32 {
        if dt_s <= 0.0 {
            self.was_raining =
                state.precipitation == PrecipKind::Rain && state.precip_intensity > 0.25;
            self.post_rain_elapsed = None;
            return 0.0;
        }
        if state.precipitation == PrecipKind::Rain && state.precip_intensity > 0.25 {
            self.was_raining = true;
            self.post_rain_elapsed = None;
            return 0.0;
        }
        if state.precipitation == PrecipKind::None {
            if self.was_raining {
                self.was_raining = false;
                self.post_rain_elapsed = Some(0.0);
            }
            if let Some(elapsed) = self.post_rain_elapsed.as_mut() {
                *elapsed += dt_clamped;
                if *elapsed >= POST_RAIN_TOTAL_S {
                    self.post_rain_elapsed = None;
                }
            }
            post_rain_envelope(self.post_rain_elapsed)
                * 0.92
                * rainbow_sun_factor(state.sun_elevation_deg)
        } else {
            self.was_raining = false;
            self.post_rain_elapsed = None;
            0.0
        }
    }

    fn ensure_effects(&mut self) {
        if self.effects_ready {
            return;
        }
        self.effects_ready = true;
        let mut root = self.base_mut();
        let mut headlight = SpotLight3D::new_alloc();
        headlight.set_name("Headlight");
        headlight.set_shadow(false);
        headlight.set_param(LightParam::SPOT_ANGLE, 34.0);
        headlight.set_param(LightParam::SPOT_ATTENUATION, 0.7);
        headlight.set_param(LightParam::RANGE, 42.0);
        headlight.set_param(LightParam::ENERGY, 0.0);
        headlight.set_color(Color::from_rgb(1.0, 0.94, 0.82));
        headlight.set_visible(false);
        root.add_child(&headlight);

        root.add_child(&build_starfield());

        let sun_disc = build_sun_disc();
        root.add_child(&sun_disc);

        let sun_halo = build_sun_halo();
        root.add_child(&sun_halo);

        let moon = build_moon();
        root.add_child(&moon);

        let moon_halo = build_moon_halo();
        root.add_child(&moon_halo);

        root.add_child(&build_precip_emitter(PrecipKind::Rain));
        root.add_child(&build_precip_emitter(PrecipKind::Snow));
        root.add_child(&build_precip_emitter(PrecipKind::Dust));

        let clouds = build_cloud_dome();
        root.add_child(&clouds);

        let wisps = build_wisp_ring();
        root.add_child(&wisps);

        let rainbow = build_rainbow();
        root.add_child(&rainbow);
    }

    fn update_sun(&self, state: &AtmosphereState) {
        let Some(mut sun) = child_as::<DirectionalLight3D>(self.base().get_parent(), "Sun") else {
            return;
        };
        sun.set_sky_mode(SkyMode::LIGHT_ONLY);
        if state.sun_energy > 0.001 {
            sun.set_rotation_degrees(Vector3::new(
                -state.sun_elevation_deg,
                state.sun_azimuth_deg,
                0.0,
            ));
            sun.set_color(rgb(state.sun_color));
            sun.set_param(LightParam::ENERGY, state.sun_energy);
        } else if state.moon_energy > 0.001 {
            sun.set_rotation_degrees(Vector3::new(
                -state.moon_elevation_deg,
                state.moon_azimuth_deg,
                0.0,
            ));
            sun.set_color(Color::from_rgb(0.64, 0.76, 0.96));
            sun.set_param(LightParam::ENERGY, state.moon_energy);
        } else {
            sun.set_param(LightParam::ENERGY, 0.0);
        }
    }

    fn update_sun_visual(&mut self, state: &AtmosphereState) {
        if let Some(prev) = self.last_sun_visual {
            let floats_close = |a: f32, b: f32| (a - b).abs() < 1e-4;
            if floats_close(prev.sun_elevation_deg, state.sun_elevation_deg)
                && floats_close(prev.sun_azimuth_deg, state.sun_azimuth_deg)
                && floats_close(prev.fog_density, state.fog_density)
                && floats_close(prev.precip_intensity, state.precip_intensity)
                && colors_close(prev.sun_color, state.sun_color)
            {
                return;
            }
        }
        let Some(mut disc) = self.base().try_get_node_as::<MeshInstance3D>("SunDisc") else {
            return;
        };
        let sun_dir = celestial_direction(state.sun_elevation_deg, state.sun_azimuth_deg);
        let horizon_fade = smoothstep(-2.5, 2.0, state.sun_elevation_deg);
        let weather_clear = (1.0 - (state.fog_density * 700.0).clamp(0.0, 0.85))
            * (1.0 - state.precip_intensity * 0.78);
        let disc_opacity = (horizon_fade * weather_clear).clamp(0.0, 1.0);
        let horizon_warmth = 1.0 - smoothstep(2.0, 22.0, state.sun_elevation_deg);
        let show_disc = disc_opacity > 0.01;
        disc.set_visible(show_disc);
        if show_disc {
            disc.set_position(sun_dir * SUN_DIST_M);
            if let Some(material) = disc.get_surface_override_material(0)
                && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
            {
                shader_mat.set_shader_parameter("opacity", &disc_opacity.to_variant());
                shader_mat.set_shader_parameter("sun_color", &rgb(state.sun_color).to_variant());
                shader_mat.set_shader_parameter("horizon_warmth", &horizon_warmth.to_variant());
            }
        }
        let Some(mut halo) = self.base().try_get_node_as::<MeshInstance3D>("SunHalo") else {
            return;
        };
        let halo_opacity =
            (horizon_fade * weather_clear * (0.42 + 0.55 * horizon_warmth)).clamp(0.0, 1.0);
        let show_halo = halo_opacity > 0.01;
        halo.set_visible(show_halo);
        if show_halo {
            halo.set_position(sun_dir * (SUN_DIST_M + 150.0));
            if let Some(material) = halo.get_surface_override_material(0)
                && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
            {
                shader_mat.set_shader_parameter("opacity", &halo_opacity.to_variant());
                let warm = rgb(state.sun_color);
                let halo_color = Color::from_rgb(
                    (warm.r * 0.92 + 0.08).min(1.0),
                    (warm.g * 0.88 + 0.04).min(1.0),
                    (warm.b * 0.72).max(0.0),
                );
                shader_mat.set_shader_parameter("halo_color", &halo_color.to_variant());
            }
        }
        self.last_sun_visual = Some(LastSunVisual {
            sun_elevation_deg: state.sun_elevation_deg,
            sun_azimuth_deg: state.sun_azimuth_deg,
            sun_color: state.sun_color,
            fog_density: state.fog_density,
            precip_intensity: state.precip_intensity,
        });
    }

    fn update_sky(&mut self, state: &AtmosphereState, rider_y: f32) {
        let Some(env_node) =
            child_as::<WorldEnvironment>(self.base().get_parent(), "WorldEnvironment")
        else {
            return;
        };
        let Some(mut env) = env_node.get_environment() else {
            return;
        };
        let fog_height = self
            .valley_fog_ceiling_y
            .min(rider_y - rider_height_fog_clearance_m(state));
        let fog_height_density = height_fog_density(state);
        let tonemap_exposure = 1.08 + 0.06 * state.headlight;
        let clear_day = state.headlight < 0.02
            && state.precip_intensity < 0.02
            && state.wetness < 0.02
            && state.stars < 0.02
            && state.sun_elevation_deg > 28.0
            && state.sun_energy > 1.0;
        if let Some(prev) = self.last_sky {
            let fog_height_close = (prev.fog_height - fog_height).abs() < 0.25;
            let floats_close = |a: f32, b: f32| (a - b).abs() < 1e-4;
            if fog_height_close
                && floats_close(prev.fog_energy, state.fog_energy)
                && floats_close(prev.fog_density, state.fog_density)
                && floats_close(prev.fog_aerial, state.fog_aerial)
                && floats_close(prev.fog_height_density, fog_height_density)
                && floats_close(prev.ambient_energy, state.ambient_energy)
                && floats_close(prev.tonemap_exposure, tonemap_exposure)
                && floats_close(prev.sky_curve, state.sky_curve)
                && floats_close(prev.sky_energy, state.sky_energy)
                && prev.clear_day == clear_day
                && colors_close(prev.fog_color, state.fog_color)
                && colors_close(prev.ambient_color, state.ambient_color)
                && colors_close(prev.sky_zenith, state.sky_zenith)
                && colors_close(prev.sky_horizon, state.sky_horizon)
                && colors_close(prev.sky_ground, state.sky_ground)
                && colors_close(prev.ground_bottom, state.ground_bottom)
            {
                return;
            }
        }
        let prev_clear_day = self.last_sky.map(|s| s.clear_day);
        let clear_day_changed = self.last_sky.is_none() || prev_clear_day != Some(clear_day);
        env.set_fog_light_color(rgb(state.fog_color));
        env.set_fog_light_energy(state.fog_energy);
        env.set_fog_density(state.fog_density);
        env.set_fog_aerial_perspective(state.fog_aerial);
        let fog_sky = 0.02 + 0.20 * smoothstep(0.00018, 0.0020, state.fog_density);
        env.set_fog_sky_affect(fog_sky);
        env.set_fog_sun_scatter(0.14);
        env.set_fog_height(fog_height);
        env.set_fog_height_density(fog_height_density);
        env.set_ambient_light_color(rgb(state.ambient_color));
        env.set_ambient_light_sky_contribution(0.62);
        env.set_ambient_light_energy(state.ambient_energy);
        env.set_tonemap_exposure(tonemap_exposure);
        let Some(mut sky) = env.get_sky() else {
            return;
        };
        if clear_day_changed {
            if clear_day {
                if let Some(saved) = &self.saved_sky {
                    sky.set_material(saved);
                }
                if let Some(material) = sky.get_material()
                    && let Ok(mut procedural) = material.try_cast::<ProceduralSkyMaterial>()
                {
                    paint_sky(&mut procedural, state);
                }
            } else {
                let mut procedural = self.procedural_sky(&mut sky);
                paint_sky(&mut procedural, state);
            }
            env.set_sky(&sky);
        } else if clear_day {
            if let Some(material) = sky.get_material()
                && let Ok(mut procedural) = material.try_cast::<ProceduralSkyMaterial>()
            {
                paint_sky(&mut procedural, state);
            }
        } else if let Some(mut procedural) = self.procedural.clone() {
            paint_sky(&mut procedural, state);
        }
        self.last_sky = Some(LastSkyState {
            fog_color: state.fog_color,
            fog_energy: state.fog_energy,
            fog_density: state.fog_density,
            fog_aerial: state.fog_aerial,
            fog_height,
            fog_height_density,
            ambient_color: state.ambient_color,
            ambient_energy: state.ambient_energy,
            tonemap_exposure,
            sky_zenith: state.sky_zenith,
            sky_horizon: state.sky_horizon,
            sky_ground: state.sky_ground,
            ground_bottom: state.ground_bottom,
            sky_curve: state.sky_curve,
            sky_energy: state.sky_energy,
            clear_day,
        });
    }

    fn procedural_sky(&mut self, sky: &mut Gd<Sky>) -> Gd<ProceduralSkyMaterial> {
        if self.procedural.is_none() {
            if self.saved_sky.is_none() {
                self.saved_sky = sky.get_material();
            }
            let mut created = ProceduralSkyMaterial::new_gd();
            created.set_sun_angle_max(6.0);
            created.set_sun_curve(0.16);
            created.set_ground_curve(0.05);
            created.set_use_debanding(true);
            self.procedural = Some(created);
        }
        let procedural = self.procedural.clone().expect("procedural sky");
        sky.set_material(&procedural.clone().upcast::<Material>());
        procedural
    }

    fn update_headlight(&self, state: &AtmosphereState, rider_pos: Vector3, forward: Vector3) {
        let Some(mut light) = self.base().try_get_node_as::<SpotLight3D>("Headlight") else {
            return;
        };
        let on = state.headlight > 0.05;
        light.set_visible(on);
        light.set_param(LightParam::ENERGY, state.headlight * 14.0);
        if !on {
            return;
        }
        let right = unit(Vector3::UP.cross(forward), Vector3::RIGHT);
        let up = unit(forward.cross(right), Vector3::UP);
        let pos = rider_pos + up * 1.2 + forward * 0.7;
        let aim = pos + forward * 14.0 - up * 1.6;
        light.look_at_from_position(pos, aim);
    }

    fn update_precip(&mut self, state: &AtmosphereState, forward: Vector3) {
        let intensity = self.shown_precip;
        let show =
            intensity > 0.04 && state.precipitation != PrecipKind::None && !self.rider_covered;
        if !show {
            self.hide_precip();
            return;
        }
        let kind = state.precipitation;
        let restart = self.shown_precip_kind != kind;
        self.shown_precip_kind = kind;
        self.hide_precip_except(kind);

        let intensity_scale = intensity.clamp(0.35, 1.0);
        let amount_ratio = (intensity / 0.5).clamp(0.20, 1.0);
        let (tint, ahead, lift) = match kind {
            PrecipKind::Snow => (
                Color::from_rgba(0.95, 0.97, 1.0, 0.88 * intensity_scale),
                5.8,
                3.8,
            ),
            PrecipKind::Dust => (
                Color::from_rgba(0.86, 0.74, 0.56, 0.42 * intensity_scale),
                6.5,
                2.8,
            ),
            _ => (
                Color::from_rgba(0.85, 0.91, 0.97, 0.48 * intensity_scale),
                6.5,
                4.5,
            ),
        };
        let Some(mut precip) = self
            .base()
            .try_get_node_as::<GpuParticles3D>(precip_node_name(kind))
        else {
            return;
        };
        if let Some(material) = precip.get_material_override()
            && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
        {
            shader_mat.set_shader_parameter("tint", &tint.to_variant());
        }
        let right = unit(Vector3::UP.cross(forward), Vector3::RIGHT);
        let up = unit(forward.cross(right), Vector3::UP);
        precip.set_position(forward * ahead + up * lift);
        precip.set_amount_ratio(amount_ratio);
        precip.set_visible(true);
        if restart || !precip.is_emitting() {
            precip.restart();
        }
        precip.set_emitting(true);
    }

    fn hide_precip(&mut self) {
        self.shown_precip_kind = PrecipKind::None;
        self.hide_precip_except(PrecipKind::None);
    }

    fn hide_precip_except(&self, keep: PrecipKind) {
        for kind in [PrecipKind::Rain, PrecipKind::Snow, PrecipKind::Dust] {
            if kind == keep {
                continue;
            }
            let Some(mut precip) = self
                .base()
                .try_get_node_as::<GpuParticles3D>(precip_node_name(kind))
            else {
                continue;
            };
            precip.set_emitting(false);
            precip.set_visible(false);
        }
    }

    fn update_stars(&self, state: &AtmosphereState) {
        let Some(mut stars) = self.base().try_get_node_as::<MultiMeshInstance3D>("Stars") else {
            return;
        };
        let storm_clear = (1.0 - (state.fog_density * 700.0).clamp(0.0, 0.90))
            * (1.0 - state.precip_intensity * 0.85);
        let opacity = (state.stars * 0.95 * storm_clear).clamp(0.0, 1.0);
        let show = opacity > 0.02;
        stars.set_visible(show);
        if !show {
            return;
        }
        let pole = celestial_direction(56.0, 118.0);
        let angle = -((state.hour - 12.0) / 24.0) * std::f32::consts::TAU;
        stars.set_basis(Basis::from_axis_angle(pole, angle));
        if let Some(material) = stars.get_material_override()
            && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
        {
            shader_mat.set_shader_parameter("opacity", &opacity.to_variant());
            shader_mat.set_shader_parameter("star_time", &self.cloud_time.to_variant());
        }
    }

    fn update_moon(&mut self, state: &AtmosphereState) {
        if let Some(prev) = self.last_moon_visual {
            let floats_close = |a: f32, b: f32| (a - b).abs() < 1e-4;
            if floats_close(prev.moon_elevation_deg, state.moon_elevation_deg)
                && floats_close(prev.moon_azimuth_deg, state.moon_azimuth_deg)
                && floats_close(prev.moon_illumination, state.moon_illumination)
                && floats_close(prev.sun_elevation_deg, state.sun_elevation_deg)
                && floats_close(prev.sun_azimuth_deg, state.sun_azimuth_deg)
                && floats_close(prev.stars, state.stars)
                && floats_close(prev.fog_density, state.fog_density)
                && floats_close(prev.precip_intensity, state.precip_intensity)
                && colors_close(prev.sky_zenith, state.sky_zenith)
            {
                return;
            }
        }
        let Some(mut moon) = self.base().try_get_node_as::<MeshInstance3D>("Moon") else {
            return;
        };
        let moon_dir = celestial_direction(state.moon_elevation_deg, state.moon_azimuth_deg);
        let sun_dir = celestial_direction(state.sun_elevation_deg, state.sun_azimuth_deg);
        let horizon_fade = smoothstep(-2.5, 2.0, state.moon_elevation_deg);
        let night = state.stars.clamp(0.0, 1.0);
        let twilight = smoothstep(22.0, 2.0, state.sun_elevation_deg);
        let storm_clear = (1.0 - (state.fog_density * 650.0).clamp(0.0, 0.88))
            * (1.0 - state.precip_intensity * 0.85);
        let day_vis = 0.42 * (0.25 + 0.75 * state.moon_illumination.clamp(0.0, 1.0));
        let base_opacity = (day_vis + (0.78 - day_vis) * twilight + 0.22 * night).clamp(0.0, 1.0);
        let opacity = (base_opacity * horizon_fade * storm_clear).clamp(0.0, 1.0);
        let show = state.moon_elevation_deg > -3.5 && opacity > 0.02;
        moon.set_visible(show);
        if let Some(mut halo) = self.base().try_get_node_as::<MeshInstance3D>("MoonHalo") {
            let halo_opacity = ((night * 0.85 + twilight * 0.30)
                * horizon_fade
                * storm_clear
                * (0.15 + 0.85 * state.moon_illumination.clamp(0.0, 1.0)))
            .clamp(0.0, 1.0);
            let show_halo = show && halo_opacity > 0.02;
            halo.set_visible(show_halo);
            if show_halo {
                halo.set_position(moon_dir * (MOON_DIST_M + 150.0));
                if let Some(material) = halo.get_surface_override_material(0)
                    && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
                {
                    shader_mat.set_shader_parameter("opacity", &halo_opacity.to_variant());
                }
            } else {
                halo.set_visible(false);
            }
        }
        if !show {
            self.last_moon_visual = Some(LastMoonVisual {
                moon_elevation_deg: state.moon_elevation_deg,
                moon_azimuth_deg: state.moon_azimuth_deg,
                moon_illumination: state.moon_illumination,
                sun_elevation_deg: state.sun_elevation_deg,
                sun_azimuth_deg: state.sun_azimuth_deg,
                stars: state.stars,
                fog_density: state.fog_density,
                precip_intensity: state.precip_intensity,
                sky_zenith: state.sky_zenith,
            });
            return;
        }
        let pos = moon_dir * MOON_DIST_M;
        let z_axis = -moon_dir;
        let x_axis = unit(Vector3::UP.cross(z_axis), Vector3::RIGHT);
        let y_ortho = unit(z_axis.cross(x_axis), Vector3::UP);
        moon.set_transform(Transform3D::new(
            Basis::from_cols(x_axis, y_ortho, z_axis),
            pos,
        ));
        let local_sun = unit(
            Vector3::new(
                sun_dir.dot(x_axis),
                sun_dir.dot(y_ortho),
                sun_dir.dot(z_axis),
            ),
            Vector3::new(0.68, 0.26, 0.68),
        );
        let daylight_blend = (1.0 - night).clamp(0.0, 1.0);
        if let Some(material) = moon.get_surface_override_material(0)
            && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
        {
            shader_mat.set_shader_parameter("opacity", &opacity.to_variant());
            shader_mat.set_shader_parameter("daylight_blend", &daylight_blend.to_variant());
            shader_mat.set_shader_parameter("sky_tint", &rgb(state.sky_zenith).to_variant());
            shader_mat.set_shader_parameter("sun_light_dir", &local_sun.to_variant());
        }
        self.last_moon_visual = Some(LastMoonVisual {
            moon_elevation_deg: state.moon_elevation_deg,
            moon_azimuth_deg: state.moon_azimuth_deg,
            moon_illumination: state.moon_illumination,
            sun_elevation_deg: state.sun_elevation_deg,
            sun_azimuth_deg: state.sun_azimuth_deg,
            stars: state.stars,
            fog_density: state.fog_density,
            precip_intensity: state.precip_intensity,
            sky_zenith: state.sky_zenith,
        });
    }

    fn update_road(&mut self) {
        WEATHER_MATERIAL_REGISTRY.with(|registry| {
            let mut registry = registry.borrow_mut();
            registry.record_snapshot(self.shown_wet, self.shown_snow_cover);
            if registry.weather_unchanged(self.shown_wet, self.shown_snow_cover) {
                return;
            }
            registry.push_all(self.shown_wet, self.shown_snow_cover);
        });
    }

    fn update_terrain_haze(&mut self, state: &AtmosphereState) {
        let Some(terrain) = child_as::<Node3D>(self.base().get_parent(), "Terrain") else {
            return;
        };
        let count = terrain.get_child_count();
        if let Some(prev) = self.last_haze
            && colors_close(prev.fog_color, state.fog_color)
            && colors_close(prev.sky_horizon, state.sky_horizon)
            && (prev.snow_cover - self.shown_snow_cover).abs() < 0.002
            && (prev.fog_density - state.fog_density).abs() < 0.00001
            && prev.terrain_children == count
        {
            return;
        }
        let (ridge_start_m, ridge_strength_f, horizon_strength_f) = terrain_ridge_haze(state);
        let params = TerrainHazeParams {
            haze: rgb(state.fog_color).to_variant(),
            horizon: rgb(state.sky_horizon).to_variant(),
            snow_cover: self.shown_snow_cover.to_variant(),
            ridge_start: ridge_start_m.to_variant(),
            ridge_strength: ridge_strength_f.to_variant(),
            horizon_strength: horizon_strength_f.to_variant(),
        };
        let mut applied = super::trough::update_light(&terrain, state, self.shown_snow_cover);
        if !applied {
            apply_road_haze_colors(
                rgb(state.fog_color),
                rgb(state.sky_horizon),
                ridge_start_m,
                ridge_strength_f,
            );
        }
        let mut seen = Vec::new();
        for index in 0..if applied { 0 } else { count } {
            let Some(child) = terrain.get_child(index) else {
                continue;
            };
            if let Ok(mesh) = child.clone().try_cast::<MeshInstance3D>() {
                applied |= apply_haze_to_mesh(&mesh, &params, &mut seen);
            } else if let Ok(group) = child.try_cast::<Node3D>() {
                if group.get_name() == "CorridorProxies" {
                    if let Some(sub_node) = group.get_child(0)
                        && let Ok(mesh) = sub_node.try_cast::<MeshInstance3D>()
                    {
                        applied |= apply_haze_to_mesh(&mesh, &params, &mut seen);
                    }
                } else {
                    let nested = group.get_child_count();
                    for sub in 0..nested {
                        if let Some(sub_node) = group.get_child(sub)
                            && let Ok(mesh) = sub_node.try_cast::<MeshInstance3D>()
                        {
                            applied |= apply_haze_to_mesh(&mesh, &params, &mut seen);
                        }
                    }
                }
            }
        }
        if applied {
            self.last_haze = Some(LastTerrainHaze {
                fog_color: state.fog_color,
                sky_horizon: state.sky_horizon,
                snow_cover: self.shown_snow_cover,
                fog_density: state.fog_density,
                terrain_children: count,
            });
        }
    }

    fn update_rainbow(&mut self, state: &AtmosphereState, forward: Vector3) {
        let Some(mut rainbow) = self.base().try_get_node_as::<MeshInstance3D>("Rainbow") else {
            return;
        };
        let opacity = self.shown_rainbow.clamp(0.0, 1.0);
        let show = opacity > 0.01;
        rainbow.set_visible(show);
        if !show {
            self.rainbow_dir = None;
            return;
        }
        let dir = match self.rainbow_dir {
            Some(saved) => saved,
            None => {
                let sun_dir = celestial_direction(state.sun_elevation_deg, state.sun_azimuth_deg);
                let anti_horiz = unit(
                    Vector3::new(-sun_dir.x, 0.0, -sun_dir.z),
                    Vector3::new(0.7, 0.0, -0.7),
                );
                let fwd_horiz = unit(
                    Vector3::new(forward.x, 0.0, forward.z),
                    Vector3::new(0.0, 0.0, -1.0),
                );
                let chosen = if anti_horiz.dot(fwd_horiz) >= 0.65 {
                    anti_horiz
                } else {
                    let right = unit(Vector3::UP.cross(fwd_horiz), Vector3::RIGHT);
                    let side_sign = if anti_horiz.dot(right) >= 0.0 {
                        1.0
                    } else {
                        -1.0
                    };
                    unit(fwd_horiz + right * (0.20 * side_sign), fwd_horiz)
                };
                self.rainbow_dir = Some(chosen);
                chosen
            }
        };
        let apex_elev_deg = (30.0 - state.sun_elevation_deg * 0.35).clamp(14.0, 19.0);
        let apex_y = RAINBOW_DIST_M * apex_elev_deg.to_radians().tan();
        let center_y = apex_y - RAINBOW_PRIMARY_R_M;
        let pos = dir * RAINBOW_DIST_M + Vector3::new(0.0, center_y, 0.0);
        let z_axis = -dir;
        let y_axis = Vector3::UP;
        let x_axis = unit(y_axis.cross(z_axis), Vector3::RIGHT);
        rainbow.set_transform(Transform3D::new(
            Basis::from_cols(x_axis, y_axis, z_axis),
            pos,
        ));
        if let Some(material) = rainbow.get_surface_override_material(0)
            && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
        {
            shader_mat.set_shader_parameter("opacity", &opacity.to_variant());
            shader_mat.set_shader_parameter("sun_tint", &rgb(state.sun_color).to_variant());
        }
    }

    fn update_clouds(&mut self, state: &AtmosphereState, rider_pos: Vector3) {
        let sun_dir = if state.sun_energy <= 0.001 && state.moon_energy > 0.001 {
            celestial_direction(state.moon_elevation_deg, state.moon_azimuth_deg)
        } else {
            celestial_direction(state.sun_elevation_deg, state.sun_azimuth_deg)
        };
        let lit = rgb(state.cloud_lit).to_variant();
        let shadow = rgb(state.cloud_shadow).to_variant();
        let horizon = rgb(state.sky_horizon).to_variant();

        let (sun_tint, sun_scatter_strength) =
            if state.sun_energy <= 0.001 && state.moon_energy > 0.001 {
                (
                    Color::from_rgb(0.68, 0.80, 1.0),
                    0.28 * state.moon_illumination,
                )
            } else if state.sun_energy > 0.001 {
                let horizon_warmth = 1.0 - smoothstep(2.0, 22.0, state.sun_elevation_deg);
                let scatter =
                    (0.36 + 0.62 * horizon_warmth) * smoothstep(-3.0, 6.0, state.sun_elevation_deg);
                (rgb(state.sun_color), scatter)
            } else {
                (Color::from_rgb(1.0, 0.96, 0.88), 0.0)
            };

        let effective_wind = Vector2::new(
            rider_pos.x * 0.65 - self.cloud_wind_offset.x,
            rider_pos.z * 0.65 - self.cloud_wind_offset.y,
        );

        if let Some(mut clouds) = self.base().try_get_node_as::<MeshInstance3D>("Clouds") {
            let show = state.cloud_opacity > 0.02;
            let sun_tint_rgb = [sun_tint.r, sun_tint.g, sun_tint.b];
            let static_now = LastCloudStatic {
                sun_dir,
                cloud_lit: state.cloud_lit,
                cloud_shadow: state.cloud_shadow,
                sky_horizon: state.sky_horizon,
                sun_tint: sun_tint_rgb,
                sun_scatter: sun_scatter_strength,
                coverage: self.shown_cloud_coverage,
                density: self.shown_cloud_density,
                opacity: state.cloud_opacity,
                show,
                cloud_seed: self.cloud_seed,
            };
            let floats_close = |a: f32, b: f32| (a - b).abs() < 1e-4;
            let static_changed = self.last_cloud_static.is_none_or(|prev| {
                !vec3_close(prev.sun_dir, sun_dir)
                    || !colors_close(prev.cloud_lit, state.cloud_lit)
                    || !colors_close(prev.cloud_shadow, state.cloud_shadow)
                    || !colors_close(prev.sky_horizon, state.sky_horizon)
                    || !colors_close(prev.sun_tint, sun_tint_rgb)
                    || !floats_close(prev.sun_scatter, sun_scatter_strength)
                    || !floats_close(prev.coverage, self.shown_cloud_coverage)
                    || !floats_close(prev.density, self.shown_cloud_density)
                    || !floats_close(prev.opacity, state.cloud_opacity)
                    || prev.show != show
                    || !floats_close(prev.cloud_seed, self.cloud_seed)
            });
            if static_changed {
                clouds.set_visible(show);
                if show
                    && let Some(material) = clouds.get_surface_override_material(0)
                    && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
                {
                    shader_mat.set_shader_parameter("sun_dir", &sun_dir.to_variant());
                    shader_mat.set_shader_parameter("lit_color", &lit);
                    shader_mat.set_shader_parameter("shadow_color", &shadow);
                    shader_mat.set_shader_parameter("horizon_color", &horizon);
                    shader_mat.set_shader_parameter("sun_tint", &sun_tint.to_variant());
                    shader_mat
                        .set_shader_parameter("coverage", &self.shown_cloud_coverage.to_variant());
                    shader_mat.set_shader_parameter(
                        "density_scale",
                        &self.shown_cloud_density.to_variant(),
                    );
                    shader_mat.set_shader_parameter("opacity", &state.cloud_opacity.to_variant());
                    shader_mat.set_shader_parameter(
                        "sun_scatter_strength",
                        &sun_scatter_strength.to_variant(),
                    );
                    shader_mat.set_shader_parameter("cloud_seed", &self.cloud_seed.to_variant());
                }
                self.last_cloud_static = Some(static_now);
            }
            let anim_due = self.last_cloud_anim_time.is_infinite()
                || static_changed
                || (self.cloud_time - self.last_cloud_anim_time).abs() >= 0.033;
            if show
                && anim_due
                && let Some(material) = clouds.get_surface_override_material(0)
                && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
            {
                shader_mat.set_shader_parameter("wind_offset", &effective_wind.to_variant());
                shader_mat.set_shader_parameter("morph_time", &self.cloud_time.to_variant());
                self.last_cloud_anim_time = self.cloud_time;
            }
        }

        if let Some(mut wisps) = self
            .base()
            .try_get_node_as::<MultiMeshInstance3D>("CloudWisps")
        {
            let show = state.valley_cloud_opacity > 0.35;
            wisps.set_visible(show);
            if show {
                wisps.set_rotation(Vector3::ZERO);
                update_valley_wisp_instances(
                    &mut wisps,
                    state,
                    rider_pos,
                    self.valley_wisp_deck_y,
                    self.cloud_wind_offset,
                );
                if let Some(material) = wisps.get_material_override()
                    && let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>()
                {
                    shader_mat.set_shader_parameter("lit_color", &lit);
                    shader_mat.set_shader_parameter("shadow_color", &shadow);
                    shader_mat
                        .set_shader_parameter("opacity", &state.valley_cloud_opacity.to_variant());
                }
            }
        }
    }
}

struct TerrainHazeParams {
    haze: Variant,
    horizon: Variant,
    snow_cover: Variant,
    ridge_start: Variant,
    ridge_strength: Variant,
    horizon_strength: Variant,
}

fn terrain_ridge_haze(state: &AtmosphereState) -> (f32, f32, f32) {
    let haze_t = smoothstep(0.00010, 0.00045, state.fog_density);
    let start = 420.0 - haze_t * (420.0 - 240.0);
    let strength = 0.18 + haze_t * (0.42 - 0.18);
    let horizon_strength = 0.14 + haze_t * (0.24 - 0.14);
    (start, strength, horizon_strength)
}

fn apply_haze_to_mesh(
    mesh: &Gd<MeshInstance3D>,
    params: &TerrainHazeParams,
    seen: &mut Vec<godot::obj::InstanceId>,
) -> bool {
    let Some(material) = mesh.get_surface_override_material(0) else {
        return false;
    };
    let Ok(mut shader_mat) = material.try_cast::<ShaderMaterial>() else {
        return false;
    };
    let id = shader_mat.instance_id();
    if seen.contains(&id) {
        return true;
    }
    seen.push(id);
    shader_mat.set_shader_parameter("haze_color", &params.haze);
    shader_mat.set_shader_parameter("horizon_color", &params.horizon);
    shader_mat.set_shader_parameter("snow_cover", &params.snow_cover);
    shader_mat.set_shader_parameter("ridge_haze_start", &params.ridge_start);
    let is_horizon = mesh.get_name() == "HorizonPeak";
    shader_mat.set_shader_parameter(
        "ridge_haze_strength",
        if is_horizon {
            &params.horizon_strength
        } else {
            &params.ridge_strength
        },
    );
    true
}

fn build_rainbow() -> Gd<MeshInstance3D> {
    let mut node = MeshInstance3D::new_alloc();
    node.set_name("Rainbow");
    node.set_mesh(&build_rainbow_mesh());
    node.set_surface_override_material(0, &rainbow_shader_material().upcast::<Material>());
    node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    node.set_extra_cull_margin(4_000.0);
    node.set_visible(false);
    node
}

fn build_rainbow_mesh() -> Gd<ArrayMesh> {
    let mut positions = PackedVector3Array::new();
    let mut uvs = PackedVector2Array::new();
    let mut indices = PackedInt32Array::new();
    let half_arc = 98.0_f32.to_radians();
    for step in 0..=RAINBOW_SEGMENTS {
        let v = step as f32 / RAINBOW_SEGMENTS as f32;
        let theta = -half_arc + v * (2.0 * half_arc);
        let sin_t = theta.sin();
        let cos_t = theta.cos();
        positions.push(Vector3::new(
            RAINBOW_INNER_R_M * sin_t,
            RAINBOW_INNER_R_M * cos_t,
            0.0,
        ));
        uvs.push(Vector2::new(0.0, v));
        positions.push(Vector3::new(
            RAINBOW_OUTER_R_M * sin_t,
            RAINBOW_OUTER_R_M * cos_t,
            0.0,
        ));
        uvs.push(Vector2::new(1.0, v));
        if step < RAINBOW_SEGMENTS {
            let base = (step * 2) as i32;
            indices.push(base);
            indices.push(base + 1);
            indices.push(base + 2);
            indices.push(base + 1);
            indices.push(base + 3);
            indices.push(base + 2);
        }
    }
    let mut arrays = VarArray::new();
    arrays.resize(ArrayType::MAX.ord() as usize, &Variant::nil());
    arrays.set(ArrayType::VERTEX.ord() as usize, &positions.to_variant());
    arrays.set(ArrayType::TEX_UV.ord() as usize, &uvs.to_variant());
    arrays.set(ArrayType::INDEX.ord() as usize, &indices.to_variant());
    let mut mesh = ArrayMesh::new_gd();
    mesh.add_surface_from_arrays(PrimitiveType::TRIANGLES, &arrays);
    mesh
}

fn rainbow_shader_material() -> Gd<ShaderMaterial> {
    let shader = load_world_shader("rainbow.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material
}

fn post_rain_envelope(elapsed: Option<f32>) -> f32 {
    let Some(t) = elapsed else {
        return 0.0;
    };
    if t <= 0.0 || t >= POST_RAIN_TOTAL_S {
        return 0.0;
    }
    if t < POST_RAIN_FADE_IN_S {
        let u = (t / POST_RAIN_FADE_IN_S).clamp(0.0, 1.0);
        u * u * (3.0 - 2.0 * u)
    } else if t < POST_RAIN_FADE_IN_S + POST_RAIN_HOLD_S {
        1.0
    } else {
        let u =
            ((t - POST_RAIN_FADE_IN_S - POST_RAIN_HOLD_S) / POST_RAIN_FADE_OUT_S).clamp(0.0, 1.0);
        1.0 - u * u * (3.0 - 2.0 * u)
    }
}

fn build_cloud_dome() -> Gd<MeshInstance3D> {
    let mut node = MeshInstance3D::new_alloc();
    node.set_name("Clouds");
    node.set_mesh(&build_cloud_dome_mesh());
    node.set_surface_override_material(0, &volumetric_cloud_shader_material().upcast::<Material>());
    node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    node.set_extra_cull_margin(16_000.0);
    node
}

fn build_cloud_dome_mesh() -> Gd<ArrayMesh> {
    let elev_min = -4.0_f32.to_radians();
    let elev_max = std::f32::consts::FRAC_PI_2;
    let radius = CLOUD_DOME_RADIUS_M;

    let mut positions = PackedVector3Array::new();
    let mut indices = PackedInt32Array::new();

    let azimuth_count = CLOUD_AZIMUTH_SEGS + 1;
    let ring_count = CLOUD_ELEV_RINGS + 1;

    for ring in 0..ring_count {
        let t = ring as f32 / CLOUD_ELEV_RINGS as f32;
        let elev = elev_min + t * (elev_max - elev_min);
        let cos_e = elev.cos();
        let sin_e = elev.sin();
        for seg in 0..azimuth_count {
            let azim = seg as f32 / CLOUD_AZIMUTH_SEGS as f32 * std::f32::consts::TAU;
            let cos_a = azim.cos();
            let sin_a = azim.sin();
            positions.push(Vector3::new(
                radius * cos_e * sin_a,
                radius * sin_e,
                radius * cos_e * cos_a,
            ));
        }
    }

    for ring in 0..CLOUD_ELEV_RINGS {
        for seg in 0..CLOUD_AZIMUTH_SEGS {
            let current = (ring * azimuth_count + seg) as i32;
            let next = (ring * azimuth_count + seg + 1) as i32;
            let below = ((ring + 1) * azimuth_count + seg) as i32;
            let below_next = ((ring + 1) * azimuth_count + seg + 1) as i32;
            indices.push(current);
            indices.push(below);
            indices.push(next);
            indices.push(next);
            indices.push(below);
            indices.push(below_next);
        }
    }

    let mut arrays = VarArray::new();
    arrays.resize(ArrayType::MAX.ord() as usize, &Variant::nil());
    arrays.set(ArrayType::VERTEX.ord() as usize, &positions.to_variant());
    arrays.set(ArrayType::INDEX.ord() as usize, &indices.to_variant());
    let mut mesh = ArrayMesh::new_gd();
    mesh.add_surface_from_arrays(PrimitiveType::TRIANGLES, &arrays);
    mesh
}

fn volumetric_cloud_shader_material() -> Gd<ShaderMaterial> {
    let shader = load_world_shader("volumetric_cloud.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material.set_render_priority(0);
    material
}

fn wrap_wisp_offset(offset: f32, span: f32) -> f32 {
    let half = span * 0.5;
    ((offset + half).rem_euclid(span)) - half
}

fn update_valley_wisp_instances(
    wisps: &mut Gd<MultiMeshInstance3D>,
    state: &AtmosphereState,
    rider_pos: Vector3,
    valley_wisp_deck_y: f32,
    cloud_wind_offset: Vector2,
) {
    let Some(mut multi) = wisps.get_multimesh() else {
        return;
    };
    let drift = cloud_wind_offset * 0.55;
    let wind = Vector2::new(state.cloud_wind_mps[0], state.cloud_wind_mps[1]);
    let wind_len = wind.length();
    let wind_dir = if wind_len > 0.01 {
        wind / wind_len
    } else {
        Vector2::new(1.0, 0.0)
    };
    let base_yaw = wind_dir.x.atan2(wind_dir.y) + std::f32::consts::FRAC_PI_2;
    let heavy_fog = state.valley_cloud_opacity > 0.5;
    let min_clearance = if heavy_fog { 900.0 } else { 1_650.0 };
    let half_box = WISP_BOX_M * 0.5;

    for index in 0..WISP_COUNT {
        let seed_x = hash01(index.wrapping_add(211));
        let seed_z = hash01(index.wrapping_add(227));
        let mut local_x = wrap_wisp_offset(seed_x * WISP_BOX_M - half_box + drift.x, WISP_BOX_M);
        let mut local_z = wrap_wisp_offset(seed_z * WISP_BOX_M - half_box + drift.y, WISP_BOX_M);
        let planar_dist = (local_x * local_x + local_z * local_z).sqrt();
        if planar_dist < min_clearance && planar_dist > 0.01 {
            let push = min_clearance / planar_dist;
            local_x *= push;
            local_z *= push;
        }
        let y_jitter = (hash01(index.wrapping_add(241)) - 0.5) * 50.0;
        let y = valley_wisp_deck_y - rider_pos.y + y_jitter;

        let width = 460.0 + hash01(index.wrapping_add(257)) * 340.0;
        let tall = 70.0 + hash01(index.wrapping_add(271)) * 40.0;
        let depth = 160.0 + hash01(index.wrapping_add(283)) * 110.0;
        let yaw = base_yaw + (hash01(index.wrapping_add(301)) - 0.5) * 0.35;
        let basis = Basis::from_euler(EulerOrder::YXZ, Vector3::new(0.0, yaw, 0.0))
            * Basis::from_scale(Vector3::new(width, tall, depth));
        multi.set_instance_transform(
            index as i32,
            Transform3D::new(basis, Vector3::new(local_x, y, local_z)),
        );
    }
}

fn build_wisp_ring() -> Gd<MultiMeshInstance3D> {
    let mesh = build_wisp_mesh();
    let mut multi = MultiMesh::new_gd();
    multi.set_transform_format(TransformFormat::TRANSFORM_3D);
    multi.set_mesh(&mesh.upcast::<Mesh>());
    multi.set_instance_count(WISP_COUNT as i32);

    for index in 0..WISP_COUNT {
        let frac = index as f32 / WISP_COUNT as f32;
        let angle =
            frac * std::f32::consts::TAU + 0.35 + (hash01(index.wrapping_add(211)) - 0.5) * 0.3;
        let radius = 1_850.0 + hash01(index.wrapping_add(227)) * 1_350.0;
        let height = -25.0 + hash01(index.wrapping_add(241)) * 50.0;
        let pos = Vector3::new(angle.sin() * radius, height, angle.cos() * radius);

        let width = 460.0 + hash01(index.wrapping_add(257)) * 340.0;
        let tall = 70.0 + hash01(index.wrapping_add(271)) * 40.0;
        let depth = 160.0 + hash01(index.wrapping_add(283)) * 110.0;
        let basis = Basis::from_euler(EulerOrder::YXZ, Vector3::new(0.0, angle, 0.0))
            * Basis::from_scale(Vector3::new(width, tall, depth));
        multi.set_instance_transform(index as i32, Transform3D::new(basis, pos));
    }

    let mut node = MultiMeshInstance3D::new_alloc();
    node.set_name("CloudWisps");
    node.set_multimesh(&multi);
    node.set_material_override(&wisp_shader_material().upcast::<Material>());
    node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    node.set_extra_cull_margin(5_000.0);
    node
}

/// Thin elongated faceted cloud band for distant valley wisps.
fn build_wisp_mesh() -> Gd<ArrayMesh> {
    let base = [
        (Vector3::new(-0.55, 0.0, 0.0), 0.15_f32),
        (Vector3::new(-0.18, 0.0, -0.14), 0.25),
        (Vector3::new(0.22, 0.0, -0.12), 0.25),
        (Vector3::new(0.55, 0.0, 0.0), 0.15),
        (Vector3::new(0.20, 0.0, 0.14), 0.25),
        (Vector3::new(-0.20, 0.0, 0.14), 0.25),
    ];
    let apex = (Vector3::new(0.0, 0.065, 0.0), 0.95_f32);
    let bottom = (Vector3::new(0.0, -0.015, 0.0), 0.05_f32);
    let center = Vector3::new(0.0, 0.02, 0.0);

    let mut positions = PackedVector3Array::new();
    let mut normals = PackedVector3Array::new();
    let mut colors = PackedColorArray::new();
    for i in 0..base.len() {
        let next = (i + 1) % base.len();
        push_outward_tri(
            &mut positions,
            &mut normals,
            &mut colors,
            apex,
            base[i],
            base[next],
            center,
        );
        push_outward_tri(
            &mut positions,
            &mut normals,
            &mut colors,
            bottom,
            base[next],
            base[i],
            center,
        );
    }
    upload_cloud_arrays(positions, normals, colors)
}

fn push_outward_tri(
    positions: &mut PackedVector3Array,
    normals: &mut PackedVector3Array,
    colors: &mut PackedColorArray,
    a: (Vector3, f32),
    mut b: (Vector3, f32),
    mut c: (Vector3, f32),
    center: Vector3,
) {
    let centroid = (a.0 + b.0 + c.0) / 3.0;
    let mut normal = (c.0 - a.0).cross(b.0 - a.0);
    if normal.dot(centroid - center) < 0.0 {
        std::mem::swap(&mut b, &mut c);
        normal = -normal;
    }
    let normal = unit(normal, Vector3::UP);
    for (pos, shade) in [a, b, c] {
        positions.push(pos);
        normals.push(normal);
        colors.push(Color::from_rgba(shade, shade, shade, 1.0));
    }
}

fn upload_cloud_arrays(
    positions: PackedVector3Array,
    normals: PackedVector3Array,
    colors: PackedColorArray,
) -> Gd<ArrayMesh> {
    let mut arrays = VarArray::new();
    arrays.resize(ArrayType::MAX.ord() as usize, &Variant::nil());
    arrays.set(ArrayType::VERTEX.ord() as usize, &positions.to_variant());
    arrays.set(ArrayType::NORMAL.ord() as usize, &normals.to_variant());
    arrays.set(ArrayType::COLOR.ord() as usize, &colors.to_variant());
    let mut mesh = ArrayMesh::new_gd();
    mesh.add_surface_from_arrays(PrimitiveType::TRIANGLES, &arrays);
    mesh
}

fn wisp_shader_material() -> Gd<ShaderMaterial> {
    let shader = load_world_shader("wisp.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material
}

fn celestial_direction(elevation_deg: f32, azimuth_deg: f32) -> Vector3 {
    let elev = elevation_deg.to_radians();
    let azim = azimuth_deg.to_radians();
    unit(
        Vector3::new(elev.cos() * azim.sin(), elev.sin(), elev.cos() * azim.cos()),
        Vector3::new(0.45, 0.56, 0.69),
    )
}

fn colors_close(a: [f32; 3], b: [f32; 3]) -> bool {
    (a[0] - b[0]).abs() < 0.002 && (a[1] - b[1]).abs() < 0.002 && (a[2] - b[2]).abs() < 0.002
}

fn vec3_close(a: Vector3, b: Vector3) -> bool {
    let close = |x: f32, y: f32| (x - y).abs() < 1e-4;
    close(a.x, b.x) && close(a.y, b.y) && close(a.z, b.z)
}

fn paint_sky(sky: &mut Gd<ProceduralSkyMaterial>, state: &AtmosphereState) {
    sky.set_sky_top_color(rgb(state.sky_zenith));
    sky.set_sky_horizon_color(rgb(state.sky_horizon));
    sky.set_ground_horizon_color(rgb(state.sky_ground));
    sky.set_ground_bottom_color(rgb(state.ground_bottom));
    sky.set_sky_curve(state.sky_curve);
    sky.set_energy_multiplier(state.sky_energy);
}
fn build_sun_disc() -> Gd<MeshInstance3D> {
    let mut disc = MeshInstance3D::new_alloc();
    disc.set_name("SunDisc");
    let mut quad = QuadMesh::new_gd();
    quad.set_size(Vector2::new(SUN_DISC_SIZE_M, SUN_DISC_SIZE_M));
    disc.set_mesh(&quad);
    disc.set_surface_override_material(0, &sun_disc_shader_material().upcast::<Material>());
    disc.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    disc.set_extra_cull_margin(16_000.0);
    disc.set_visible(false);
    disc
}

fn build_sun_halo() -> Gd<MeshInstance3D> {
    let mut halo = MeshInstance3D::new_alloc();
    halo.set_name("SunHalo");
    let mut quad = QuadMesh::new_gd();
    quad.set_size(Vector2::new(SUN_HALO_SIZE_M, SUN_HALO_SIZE_M));
    halo.set_mesh(&quad);
    halo.set_surface_override_material(0, &sun_halo_shader_material().upcast::<Material>());
    halo.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    halo.set_extra_cull_margin(16_000.0);
    halo.set_visible(false);
    halo
}

fn sun_disc_shader_material() -> Gd<ShaderMaterial> {
    let shader = load_world_shader("sun_disc.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material.set_render_priority(-2);
    material
}

fn sun_halo_shader_material() -> Gd<ShaderMaterial> {
    let shader = load_world_shader("sun_halo.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material.set_render_priority(-3);
    material
}

fn build_starfield() -> Gd<MultiMeshInstance3D> {
    let mut quad = QuadMesh::new_gd();
    quad.set_size(Vector2::new(1.0, 1.0));
    let mut multi = MultiMesh::new_gd();
    multi.set_transform_format(TransformFormat::TRANSFORM_3D);
    multi.set_use_colors(true);
    multi.set_mesh(&quad.upcast::<Mesh>());
    multi.set_instance_count(STAR_COUNT as i32);

    let golden = std::f32::consts::PI * (3.0 - 5.0_f32.sqrt());
    for index in 0..STAR_COUNT {
        let fi = index as f32;
        let y = 1.0 - (fi + 0.5) / STAR_COUNT as f32 * 2.0;
        let ring = (1.0 - y * y).max(0.0).sqrt();
        let theta = golden * fi + (hash01(index.wrapping_add(19)) - 0.5) * 0.38;
        let dir = unit(
            Vector3::new(ring * theta.cos(), y, ring * theta.sin()),
            Vector3::UP,
        );
        let mut scale = 70.0 + hash01(index.wrapping_add(37)) * 95.0;
        if hash01(index.wrapping_add(3)) > 0.93 {
            scale = 165.0 + hash01(index.wrapping_add(41)) * 30.0;
        }
        let basis = Basis::from_scale(Vector3::new(scale, scale, scale));
        multi.set_instance_transform(index as i32, Transform3D::new(basis, dir * STAR_DIST_M));

        let hue = hash01(index.wrapping_add(5));
        let (r, g, b) = if hue < 0.55 {
            (0.98, 0.97, 0.94)
        } else if hue < 0.82 {
            (0.88, 0.92, 1.0)
        } else {
            (1.0, 0.92, 0.78)
        };
        let twinkle_seed = 0.2 + hash01(index.wrapping_add(11)) * 0.8;
        multi.set_instance_color(index as i32, Color::from_rgba(r, g, b, twinkle_seed));
    }

    let mut stars = MultiMeshInstance3D::new_alloc();
    stars.set_name("Stars");
    stars.set_multimesh(&multi);
    let mut star_mat = star_shader_material();
    star_mat.set_render_priority(-4);
    stars.set_material_override(&star_mat.upcast::<Material>());
    stars.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    stars.set_extra_cull_margin(16_000.0);
    stars.set_visible(false);
    stars
}

fn star_shader_material() -> Gd<ShaderMaterial> {
    let shader = load_world_shader("star.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material
}

fn build_moon() -> Gd<MeshInstance3D> {
    let mut moon = MeshInstance3D::new_alloc();
    moon.set_name("Moon");
    let mut sphere = SphereMesh::new_gd();
    sphere.set_radius(MOON_RADIUS_M);
    sphere.set_height(MOON_RADIUS_M * 2.0);
    sphere.set_radial_segments(48);
    sphere.set_rings(24);
    moon.set_mesh(&sphere);
    moon.set_surface_override_material(0, &moon_shader_material().upcast::<Material>());
    moon.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    moon.set_extra_cull_margin(16_000.0);
    moon.set_visible(false);
    moon
}

fn build_moon_halo() -> Gd<MeshInstance3D> {
    let mut halo = MeshInstance3D::new_alloc();
    halo.set_name("MoonHalo");
    let mut quad = QuadMesh::new_gd();
    quad.set_size(Vector2::new(MOON_HALO_SIZE_M, MOON_HALO_SIZE_M));
    halo.set_mesh(&quad);
    halo.set_surface_override_material(0, &moon_halo_shader_material().upcast::<Material>());
    halo.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    halo.set_extra_cull_margin(16_000.0);
    halo.set_visible(false);
    halo
}

fn moon_shader_material() -> Gd<ShaderMaterial> {
    let shader = load_world_shader("moon.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material.set_render_priority(-1);
    material
}

fn moon_halo_shader_material() -> Gd<ShaderMaterial> {
    let shader = load_world_shader("moon_halo.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material.set_render_priority(-2);
    material
}

fn smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

fn precip_node_name(kind: PrecipKind) -> &'static str {
    match kind {
        PrecipKind::Snow => PRECIP_SNOW,
        PrecipKind::Dust => PRECIP_DUST,
        _ => PRECIP_RAIN,
    }
}

fn build_precip_emitter(kind: PrecipKind) -> Gd<GpuParticles3D> {
    let (name, mode, quad_size, lifetime, aabb) = match kind {
        PrecipKind::Snow => (
            PRECIP_SNOW,
            1,
            Vector2::new(0.072, 0.072),
            (SNOW_VOL_Y / SNOW_FALL_MPS) as f64,
            Aabb::new(
                Vector3::new(
                    -SNOW_VOL_X * 0.5 - 4.0,
                    -SNOW_VOL_Y - 4.0,
                    -SNOW_VOL_Z * 0.5 - 4.0,
                ),
                Vector3::new(SNOW_VOL_X + 8.0, SNOW_VOL_Y * 2.0 + 8.0, SNOW_VOL_Z + 8.0),
            ),
        ),
        PrecipKind::Dust => (
            PRECIP_DUST,
            2,
            Vector2::new(0.62, 0.14),
            (DUST_VOL_X / DUST_DRIFT_MPS) as f64,
            Aabb::new(
                Vector3::new(
                    -DUST_VOL_X * 0.5 - 6.0,
                    -DUST_VOL_Y - 4.0,
                    -DUST_VOL_Z * 0.5 - 4.0,
                ),
                Vector3::new(DUST_VOL_X + 12.0, DUST_VOL_Y * 2.0 + 8.0, DUST_VOL_Z + 8.0),
            ),
        ),
        _ => (
            PRECIP_RAIN,
            0,
            Vector2::new(0.016, 0.66),
            (VOL_Y / RAIN_FALL_MPS) as f64,
            Aabb::new(
                Vector3::new(-VOL_X * 0.5 - 4.0, -VOL_Y - 4.0, -VOL_Z * 0.5 - 4.0),
                Vector3::new(VOL_X + 8.0, VOL_Y * 2.0 + 8.0, VOL_Z + 8.0),
            ),
        ),
    };

    let mut quad = QuadMesh::new_gd();
    quad.set_size(quad_size);
    let mut shader_mat = precip_shader_material();
    shader_mat.set_shader_parameter("mode", &mode.to_variant());
    quad.set_material(&shader_mat.clone().upcast::<Material>());

    let mut process = ParticleProcessMaterial::new_gd();
    configure_precip_process(&mut process, kind);

    let mut particles = GpuParticles3D::new_alloc();
    particles.set_name(name);
    particles.set_amount(PRECIP_COUNT as i32);
    particles.set_lifetime(lifetime);
    particles.set_pre_process_time(lifetime);
    particles.set_one_shot(false);
    particles.set_explosiveness_ratio(0.0);
    particles.set_randomness_ratio(0.12);
    particles.set_use_local_coordinates(true);
    particles.set_interpolate(true);
    particles.set_transform_align(TransformAlign::DISABLED);
    particles.set_draw_passes(1);
    particles.set_draw_pass_mesh(0, &quad.upcast::<Mesh>());
    particles.set_process_material(&process.upcast::<Material>());
    particles.set_material_override(&shader_mat.upcast::<Material>());
    particles.set_visibility_aabb(aabb);
    particles.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    particles.set_extra_cull_margin(64.0);
    particles.set_emitting(false);
    particles.set_visible(false);
    particles
}

fn configure_precip_process(process: &mut ParticleProcessMaterial, kind: PrecipKind) {
    process.set_emission_shape(EmissionShape::BOX);
    process.set_gravity(Vector3::ZERO);
    process.set_flatness(0.0);
    process.set_use_scale_3d(false);
    process.set_color(Color::WHITE);
    process.set_param(Parameter::LINEAR_ACCEL, Vector2::ZERO);
    process.set_param(Parameter::DAMPING, Vector2::ZERO);
    process.set_turbulence_enabled(false);
    match kind {
        PrecipKind::Snow => {
            process.set_emission_shape_offset(Vector3::new(0.0, 4.6, 0.0));
            process.set_emission_box_extents(Vector3::new(SNOW_VOL_X * 0.5, 1.0, SNOW_VOL_Z * 0.5));
            process.set_direction(Vector3::new(-0.18, -1.0, 0.0));
            process.set_spread(12.0);
            process.set_param(
                Parameter::INITIAL_LINEAR_VELOCITY,
                Vector2::new(
                    SNOW_FALL_MPS * PRECIP_SPEED_MIN,
                    SNOW_FALL_MPS * PRECIP_SPEED_MAX,
                ),
            );
            process.set_param(Parameter::SCALE, Vector2::new(0.68, 1.42));
        }
        PrecipKind::Dust => {
            process.set_emission_shape_offset(Vector3::new(DUST_VOL_X * 0.5, 0.5, 0.0));
            process.set_emission_box_extents(Vector3::new(1.5, DUST_VOL_Y * 0.5, DUST_VOL_Z * 0.5));
            process.set_direction(Vector3::new(-1.0, -0.04, 0.0));
            process.set_spread(8.0);
            process.set_param(
                Parameter::INITIAL_LINEAR_VELOCITY,
                Vector2::new(
                    DUST_DRIFT_MPS * PRECIP_SPEED_MIN,
                    DUST_DRIFT_MPS * PRECIP_SPEED_MAX,
                ),
            );
            process.set_param(Parameter::SCALE, Vector2::new(0.65, 1.45));
        }
        _ => {
            process.set_emission_shape_offset(Vector3::new(0.8, 6.0, 0.4));
            process.set_emission_box_extents(Vector3::new(VOL_X * 0.5, 1.0, VOL_Z * 0.5));
            let rain_dir = Vector3::new(-1.6, -RAIN_FALL_MPS, -0.8);
            process.set_direction(rain_dir);
            process.set_spread(2.5);
            process.set_param(
                Parameter::INITIAL_LINEAR_VELOCITY,
                Vector2::new(
                    RAIN_FALL_MPS * PRECIP_SPEED_MIN,
                    RAIN_FALL_MPS * PRECIP_SPEED_MAX,
                ),
            );
            process.set_param(Parameter::SCALE, Vector2::new(0.68, 1.32));
        }
    }
}

fn precip_shader_material() -> Gd<ShaderMaterial> {
    let shader = load_world_shader("precip.gdshader");
    let mut material = ShaderMaterial::new_gd();
    material.set_shader(&shader);
    material
}

fn hash01(index: u32) -> f32 {
    let mut value = index.wrapping_mul(747796405).wrapping_add(2_891_336_453);
    value = (value >> 16) ^ value;
    (value % 10_000) as f32 / 10_000.0
}

fn unit(vector: Vector3, fallback: Vector3) -> Vector3 {
    if vector.length_squared() < 1.0e-8 {
        fallback
    } else {
        vector.normalized()
    }
}

fn rgb(color: [f32; 3]) -> Color {
    Color::from_rgb(color[0], color[1], color[2])
}

fn parse_weather(name: &str) -> Weather {
    match name {
        "auto" => Weather::Auto,
        "clear" | "sunny" => Weather::Clear,
        "light-clouds" | "light" => Weather::LightClouds,
        "cloudy" | "medium-clouds" | "medium" => Weather::Cloudy,
        "heavy-clouds" | "heavy" | "overcast" => Weather::HeavyClouds,
        "rain" => Weather::Rain,
        "snow" => Weather::Snow,
        "fog" => Weather::Fog,
        _ => Weather::Clear,
    }
}

fn child_as<T>(parent: Option<Gd<Node>>, name: &str) -> Option<Gd<T>>
where
    T: GodotClass + Inherits<Node>,
{
    let parent = parent?;
    let node = parent.get_node_or_null(name)?;
    node.try_cast::<T>().ok()
}
