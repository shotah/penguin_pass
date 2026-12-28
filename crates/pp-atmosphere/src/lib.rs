//! Time of day and weather, with no Godot types.
//!
//! Owns [`TimeOfDay`], [`Weather`], and [`AtmosphereState`]. [`hour_at`] turns a
//! [`TimeOfDay`] and ride time into a clock hour.
//! [`resolve_weather`] turns [`Weather::Auto`] into a slow blend. [`atmosphere_at`]
//! paints one hour and one concrete weather into an [`AtmosphereState`] the
//! renderer can apply. Hours interpolate, so dawn, day, sunset, and night do
//! not pop.
//!
//! [`atmosphere_at_theme`] reads sky, sun, fog, [`pp_theme::Theme::atmosphere`],
//! and [`pp_theme::Climate::snow_becomes_dust`]. The `theme_name` wrappers load
//! `godot/themes/<stem>.json` through [`pp_theme::Theme`] when a pack is embedded
//! or reachable on disk; otherwise they fall back to embedded built-ins or
//! [`pp_theme::Theme::builtin`].

#![warn(missing_docs)]
#![forbid(unsafe_code)]

/// One full day of [`TimeOfDay::Auto`], in seconds of ride time.
pub const AUTO_DAY_SECONDS: f32 = 30.0 * 60.0;

/// Clock hour where [`TimeOfDay::Auto`] starts. Morning.
pub const AUTO_START_HOUR: f32 = 8.0;

/// Clock hour of [`TimeOfDay::Day`]. Noon, matching the built-in sun pitch.
pub const DAY_HOUR: f32 = 12.0;

/// Default waxing-gibous phase (~86% lit). Rises mid-afternoon, high at night, sets ~03:00.
pub const DEFAULT_MOON_PHASE: f32 = 0.38;

/// Independent lunar synodic cycle length in solar days during [`TimeOfDay::Auto`].
pub const LUNAR_SYNODIC_DAYS: f32 = 8.0;

/// Seconds per step in [`Weather::Auto`].
const AUTO_CYCLE_S: f32 = 6.0 * 60.0;

/// Concrete weathers walked by [`Weather::Auto`].
const AUTO_STATES: [Weather; 8] = [
    Weather::Clear,
    Weather::HeavyClouds,
    Weather::Rain,
    Weather::LightClouds,
    Weather::Cloudy,
    Weather::Snow,
    Weather::Fog,
    Weather::LightClouds,
];

/// How the ride clock is chosen.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TimeOfDay {
    /// A full day every [`AUTO_DAY_SECONDS`] of ride time, starting in the morning.
    Auto,
    /// Low warm sun, just after sunrise.
    Dawn,
    /// The built-in daytime look.
    Day,
    /// Low warm sun, before dusk.
    Sunset,
    /// Dark sky. The headlight is on.
    Night,
}

/// Weather the rider is in.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Weather {
    /// Drift between concrete weathers over minutes of ride time.
    Auto,
    /// The built-in look.
    Clear,
    /// Light scattered cumulus and bright sunshine.
    LightClouds,
    /// Grey light, medium cloud cover, no precipitation.
    Cloudy,
    /// Heavy overcast sky, dense cloud deck, muted diffused light.
    HeavyClouds,
    /// Rain and a wet road.
    Rain,
    /// Snow, or dust on a desert theme.
    Snow,
    /// Valley fog, from a light mist to thick soup. Little precipitation.
    Fog,
}

/// What is falling, if anything.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PrecipKind {
    /// Nothing falling.
    None,
    /// Rain streaks.
    Rain,
    /// Snowflakes.
    Snow,
    /// Desert dust. Used when a desert theme is asked for snow.
    Dust,
}

/// A slow blend between two concrete weathers.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct WeatherMix {
    /// Weather at the start of the blend. Never [`Weather::Auto`].
    pub from: Weather,
    /// Weather at the end of the blend. Never [`Weather::Auto`].
    pub to: Weather,
    /// 0 keeps `from`. 1 is `to`.
    pub t: f32,
}

/// Everything the renderer needs for one moment.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct AtmosphereState {
    /// Clock hour in `0.0..24.0`.
    pub hour: f32,
    /// Degrees above the horizon. Negative is night.
    pub sun_elevation_deg: f32,
    /// Godot yaw degrees. Noon matches the theme sun.
    pub sun_azimuth_deg: f32,
    /// Sun colour (sRGB 0..1).
    pub sun_color: [f32; 3],
    /// Directional light energy.
    pub sun_energy: f32,
    /// Degrees above the horizon. Negative is below the horizon.
    pub moon_elevation_deg: f32,
    /// Godot yaw degrees in world sky coordinates.
    pub moon_azimuth_deg: f32,
    /// `0.0..1.0`: new, first quarter, full, last quarter at 0, 0.25, 0.5, 0.75.
    pub moon_phase: f32,
    /// `0.0..1.0` lit fraction from phase.
    pub moon_illumination: f32,
    /// Soft cool moonlight energy when the sun is down and the moon is up.
    pub moon_energy: f32,
    /// Sky top colour (sRGB 0..1).
    pub sky_zenith: [f32; 3],
    /// Sky horizon colour (sRGB 0..1).
    pub sky_horizon: [f32; 3],
    /// Ground-horizon colour (sRGB 0..1).
    pub sky_ground: [f32; 3],
    /// Ground-bottom colour (sRGB 0..1).
    pub ground_bottom: [f32; 3],
    /// Procedural sky curve.
    pub sky_curve: f32,
    /// Exponential fog density.
    pub fog_density: f32,
    /// Fog colour (sRGB 0..1).
    pub fog_color: [f32; 3],
    /// Fog light energy.
    pub fog_energy: f32,
    /// Aerial perspective amount.
    pub fog_aerial: f32,
    /// Ambient shadow tint colour (sRGB 0..1).
    pub ambient_color: [f32; 3],
    /// Ambient light energy.
    pub ambient_energy: f32,
    /// Sky energy multiplier.
    pub sky_energy: f32,
    /// Sunlit top-facet colour for stylized sky clouds (sRGB 0..1).
    pub cloud_lit: [f32; 3],
    /// Shadow/underside colour for stylized sky clouds (sRGB 0..1).
    pub cloud_shadow: [f32; 3],
    /// Opacity multiplier for high stylized clouds (`0..1`).
    pub cloud_opacity: f32,
    /// Opacity multiplier for lower valley cloud wisps (`0..1`).
    pub valley_cloud_opacity: f32,
    /// `0.0..1.0` fraction of sky covered by volumetric clouds.
    pub cloud_coverage: f32,
    /// `0.0..1.0` vertical thickness / optical density of volumetric clouds.
    pub cloud_density: f32,
    /// Linear world-space wind `[east_mps, north_mps]` driving volumetric cloud travel.
    pub cloud_wind_mps: [f32; 2],
    /// 0 hides stars. 1 is a full night sky.
    pub stars: f32,
    /// What is falling.
    pub precipitation: PrecipKind,
    /// 0 is dry air. 1 is a heavy fall.
    pub precip_intensity: f32,
    /// 0 is the dry road. 1 is a glossy wet road.
    pub wetness: f32,
    /// 0 is bare ground/road. 1 is full winter snow dusting (0 on desert dust).
    pub snow_cover: f32,
    /// 0 hides the rainbow. 1 is full post-rain rainbow strength.
    pub rainbow: f32,
    /// 0 is off. 1 is the night headlight.
    pub headlight: f32,
}

/// Clock hour for `time` after `ride_s` seconds of riding.
#[must_use]
pub fn hour_at(time: TimeOfDay, ride_s: f32) -> f32 {
    let hour = match time {
        TimeOfDay::Auto => AUTO_START_HOUR + (ride_s / AUTO_DAY_SECONDS) * 24.0,
        TimeOfDay::Dawn => 7.1,
        TimeOfDay::Day => DAY_HOUR,
        TimeOfDay::Sunset => 16.9,
        TimeOfDay::Night => 22.5,
    };
    wrap_hour(hour)
}

/// Resolve `weather` at `ride_s`. A concrete weather stays put.
///
/// [`Weather::Auto`] walks a fixed cycle and blends across the last part of each
/// step. `seed` rotates where
/// the cycle starts. The same seed and time always return the same mix.
#[must_use]
pub fn resolve_weather(weather: Weather, ride_s: f32, seed: u32) -> WeatherMix {
    if weather != Weather::Auto {
        let concrete = concrete(weather);
        return WeatherMix {
            from: concrete,
            to: concrete,
            t: 0.0,
        };
    }
    let (index, frac) = auto_weather_cycle(ride_s, seed);
    WeatherMix {
        from: AUTO_STATES[index],
        to: AUTO_STATES[(index + 1) % AUTO_STATES.len()],
        t: smoothstep(0.55, 1.0, frac),
    }
}

/// Sun elevation factor for a post-rain rainbow (`0..1`).
#[must_use]
pub fn rainbow_sun_factor(sun_elevation_deg: f32) -> f32 {
    smoothstep(1.5, 10.0, sun_elevation_deg) * (1.0 - smoothstep(42.0, 58.0, sun_elevation_deg))
}

/// Atmosphere for one theme, one hour, one weather, and one moon phase.
///
/// [`Weather::Auto`] is treated as clear. Use [`resolve_weather`] and
/// [`mix_atmosphere`] to drift. When theme JSON loads, look numbers and
/// snow→dust come from the parsed [`pp_theme::Theme`]; missing files fall back
/// to embedded built-ins or [`pp_theme::Theme::builtin`].
#[must_use]
pub fn atmosphere_at_lunar(
    theme_name: &str,
    hour: f32,
    weather: Weather,
    moon_phase: f32,
) -> AtmosphereState {
    if let Some(theme) = theme_for_stem(theme_name) {
        atmosphere_at_lunar_theme(&theme, hour, weather, moon_phase)
    } else {
        let theme = fallback_theme_for_stem(theme_name);
        atmosphere_at_lunar_theme(&theme, hour, weather, moon_phase)
    }
}

/// Atmosphere for one [`pp_theme::Theme`], one hour, one weather, and one moon phase.
///
/// Look numbers come from the theme sky, sun, fog, and [`pp_theme::Theme::atmosphere`].
/// Snow becomes dust when [`pp_theme::Climate::snow_becomes_dust`] is true.
#[must_use]
pub fn atmosphere_at_lunar_theme(
    theme: &pp_theme::Theme,
    hour: f32,
    weather: Weather,
    moon_phase: f32,
) -> AtmosphereState {
    atmosphere_from_look(
        look_for_theme(theme),
        snow_becomes_dust(theme),
        hour,
        weather,
        moon_phase,
    )
}

fn atmosphere_from_look(
    look: Look,
    desert: bool,
    hour: f32,
    weather: Weather,
    moon_phase: f32,
) -> AtmosphereState {
    let hour = wrap_hour(hour);
    let sun_ha = (hour - DAY_HOUR) / 24.0 * std::f32::consts::TAU;
    let (elevation, azimuth) = celestial_angles(sun_ha, 0.0, look.elevation, look.azimuth);
    let moon_phase = wrap_unit(moon_phase);
    let moon_illumination = 0.5 * (1.0 - (moon_phase * std::f32::consts::TAU).cos());
    let moon_hour = wrap_hour(hour - moon_phase * 24.0);
    let moon_ha = (moon_hour - DAY_HOUR) / 24.0 * std::f32::consts::TAU;
    let moon_decl_deg = 10.0 * (moon_phase * std::f32::consts::TAU + 0.7).sin();
    let (moon_elevation_deg, moon_azimuth_deg) =
        celestial_angles(moon_ha, moon_decl_deg, look.elevation, look.azimuth);
    let day_t = smoothstep(8.0, 26.0, elevation);
    let warm_t = smoothstep(-1.0, 7.0, elevation) * (1.0 - smoothstep(12.0, 28.0, elevation));
    let night_sun = [0.35, 0.42, 0.62];
    let (warm_sun, warm_zenith, warm_horizon, warm_ground, warm_fog, warm_ambient) = if desert {
        if hour < 12.0 {
            (
                [1.0, 0.78, 0.56],
                [0.42, 0.52, 0.68],
                [0.95, 0.72, 0.50],
                [0.72, 0.50, 0.36],
                [0.86, 0.66, 0.54],
                [0.34, 0.25, 0.34],
            )
        } else {
            // Desert sunset palette from art-direction.md:
            // zenith #2E3566, horizon #F59B56, haze #C96D7B, plum-indigo shadow #2A2347.
            (
                [1.0, 0.58, 0.36],
                [0.18, 0.21, 0.40],
                [0.96, 0.61, 0.34],
                [0.42, 0.20, 0.28],
                [0.79, 0.43, 0.48],
                [0.16, 0.14, 0.28],
            )
        }
    } else if hour < 12.0 {
        // Alpine/farmland golden dawn palette from art-direction.md:
        // zenith #486684, horizon #F0D095, haze #C69DA4, cool slate shadow #2E3D59.
        (
            [1.0, 0.80, 0.56],
            [0.28, 0.40, 0.52],
            [0.94, 0.82, 0.58],
            [0.54, 0.46, 0.44],
            [0.78, 0.62, 0.64],
            [0.18, 0.24, 0.35],
        )
    } else {
        // Alpine/farmland golden sunset palette from art-direction.md:
        (
            [1.0, 0.72, 0.46],
            [0.28, 0.40, 0.52],
            [0.94, 0.74, 0.48],
            [0.46, 0.38, 0.40],
            [0.78, 0.60, 0.62],
            [0.18, 0.24, 0.35],
        )
    };
    let sun_color = lerp3(lerp3(night_sun, look.sun_color, day_t), warm_sun, warm_t);
    let sun_energy = look.sun_energy * smoothstep(-1.5, 18.0, elevation);
    let night_moon_gate = smoothstep(-1.5, -7.5, elevation);
    let moon_elev_factor = smoothstep(0.0, 22.0, moon_elevation_deg);
    let moon_energy = 0.24 * night_moon_gate * moon_elev_factor * (0.12 + 0.88 * moon_illumination);
    let sky_t = smoothstep(-6.0, 14.0, elevation);
    let night_zenith = [0.04, 0.06, 0.14];
    let night_horizon = [0.09, 0.11, 0.20];
    let night_ambient = [0.12, 0.16, 0.26];
    let zenith = lerp3(
        lerp3(night_zenith, look.zenith, sky_t),
        warm_zenith,
        warm_t * 0.85,
    );
    let horizon = lerp3(
        lerp3(night_horizon, look.horizon, sky_t),
        warm_horizon,
        warm_t * 0.92,
    );
    let ground = lerp3(
        lerp3([0.05, 0.06, 0.11], look.ground, sky_t),
        warm_ground,
        warm_t * 0.75,
    );
    let ground_bottom = lerp3(
        lerp3([0.03, 0.04, 0.08], look.ground_bottom, sky_t),
        warm_ambient,
        warm_t * 0.70,
    );
    let ambient_color = lerp3(
        lerp3(night_ambient, look.ambient_color, sky_t),
        warm_ambient,
        warm_t * 0.85,
    );
    let night_cloud_lit = [0.18, 0.23, 0.34];
    let night_cloud_shadow = [0.09, 0.12, 0.20];
    let (warm_cloud_lit, warm_cloud_shadow) = if desert && hour >= 12.0 {
        ([0.98, 0.68, 0.46], [0.48, 0.28, 0.47])
    } else {
        ([0.99, 0.88, 0.66], [0.66, 0.56, 0.64])
    };
    let cloud_lit = lerp3(
        lerp3(night_cloud_lit, look.cloud_lit, sky_t),
        warm_cloud_lit,
        warm_t * 0.90,
    );
    let cloud_shadow = lerp3(
        lerp3(night_cloud_shadow, look.cloud_shadow, sky_t),
        warm_cloud_shadow,
        warm_t * 0.85,
    );
    let cloud_opacity = lerp(0.42, look.cloud_opacity, sky_t);
    let valley_cloud_opacity = lerp(0.10, look.valley_cloud_opacity, sky_t);
    let mut state = AtmosphereState {
        hour,
        sun_elevation_deg: elevation,
        sun_azimuth_deg: azimuth,
        sun_color,
        sun_energy,
        moon_elevation_deg,
        moon_azimuth_deg,
        moon_phase,
        moon_illumination,
        moon_energy,
        sky_zenith: zenith,
        sky_horizon: horizon,
        sky_ground: ground,
        ground_bottom,
        sky_curve: look.sky_curve,
        fog_density: look.fog_density * (1.0 + (1.0 - sky_t) * 0.6),
        fog_color: lerp3(
            lerp3([0.07, 0.09, 0.16], look.fog_color, sky_t),
            warm_fog,
            warm_t * 0.88,
        ),
        fog_energy: look.fog_energy,
        fog_aerial: look.fog_aerial,
        ambient_color,
        ambient_energy: lerp(0.24, look.ambient, sky_t),
        sky_energy: lerp(0.16, look.sky_energy, sky_t),
        cloud_lit,
        cloud_shadow,
        cloud_opacity,
        valley_cloud_opacity,
        cloud_coverage: look.cloud_coverage,
        cloud_density: look.cloud_density,
        cloud_wind_mps: look.cloud_wind_mps,
        stars: smoothstep(1.0, -12.0, elevation),
        precipitation: PrecipKind::None,
        precip_intensity: 0.0,
        wetness: 0.0,
        snow_cover: 0.0,
        rainbow: 0.0,
        headlight: smoothstep(8.0, -2.0, elevation),
    };
    apply_weather(&mut state, concrete(weather), desert);
    state
}

/// Atmosphere for one theme, one hour, and one weather.
///
/// Uses [`DEFAULT_MOON_PHASE`]. See [`atmosphere_at_lunar`].
#[must_use]
pub fn atmosphere_at(theme_name: &str, hour: f32, weather: Weather) -> AtmosphereState {
    atmosphere_at_lunar(theme_name, hour, weather, DEFAULT_MOON_PHASE)
}

/// Atmosphere for one [`pp_theme::Theme`], one hour, and one weather.
///
/// Uses [`DEFAULT_MOON_PHASE`]. See [`atmosphere_at_lunar_theme`].
#[must_use]
pub fn atmosphere_at_theme(
    theme: &pp_theme::Theme,
    hour: f32,
    weather: Weather,
) -> AtmosphereState {
    atmosphere_at_lunar_theme(theme, hour, weather, DEFAULT_MOON_PHASE)
}

/// Blend two atmospheres. Precipitation switches at the midpoint so rain and
/// snow are not drawn together.
#[must_use]
pub fn mix_atmosphere(from: &AtmosphereState, to: &AtmosphereState, t: f32) -> AtmosphereState {
    let t = t.clamp(0.0, 1.0);
    let mut mixed = AtmosphereState {
        hour: lerp(from.hour, to.hour, t),
        sun_elevation_deg: lerp(from.sun_elevation_deg, to.sun_elevation_deg, t),
        sun_azimuth_deg: lerp_angle_deg(from.sun_azimuth_deg, to.sun_azimuth_deg, t),
        sun_color: lerp3(from.sun_color, to.sun_color, t),
        sun_energy: lerp(from.sun_energy, to.sun_energy, t),
        moon_elevation_deg: lerp(from.moon_elevation_deg, to.moon_elevation_deg, t),
        moon_azimuth_deg: lerp_angle_deg(from.moon_azimuth_deg, to.moon_azimuth_deg, t),
        moon_phase: lerp_unit(from.moon_phase, to.moon_phase, t),
        moon_illumination: lerp(from.moon_illumination, to.moon_illumination, t),
        moon_energy: lerp(from.moon_energy, to.moon_energy, t),
        sky_zenith: lerp3(from.sky_zenith, to.sky_zenith, t),
        sky_horizon: lerp3(from.sky_horizon, to.sky_horizon, t),
        sky_ground: lerp3(from.sky_ground, to.sky_ground, t),
        ground_bottom: lerp3(from.ground_bottom, to.ground_bottom, t),
        sky_curve: lerp(from.sky_curve, to.sky_curve, t),
        fog_density: lerp(from.fog_density, to.fog_density, t),
        fog_color: lerp3(from.fog_color, to.fog_color, t),
        fog_energy: lerp(from.fog_energy, to.fog_energy, t),
        fog_aerial: lerp(from.fog_aerial, to.fog_aerial, t),
        ambient_color: lerp3(from.ambient_color, to.ambient_color, t),
        ambient_energy: lerp(from.ambient_energy, to.ambient_energy, t),
        sky_energy: lerp(from.sky_energy, to.sky_energy, t),
        cloud_lit: lerp3(from.cloud_lit, to.cloud_lit, t),
        cloud_shadow: lerp3(from.cloud_shadow, to.cloud_shadow, t),
        cloud_opacity: lerp(from.cloud_opacity, to.cloud_opacity, t),
        valley_cloud_opacity: lerp(from.valley_cloud_opacity, to.valley_cloud_opacity, t),
        cloud_coverage: lerp(from.cloud_coverage, to.cloud_coverage, t),
        cloud_density: lerp(from.cloud_density, to.cloud_density, t),
        cloud_wind_mps: lerp2(from.cloud_wind_mps, to.cloud_wind_mps, t),
        stars: lerp(from.stars, to.stars, t),
        precipitation: PrecipKind::None,
        precip_intensity: 0.0,
        wetness: lerp(from.wetness, to.wetness, t),
        snow_cover: lerp(from.snow_cover, to.snow_cover, t),
        rainbow: lerp(from.rainbow, to.rainbow, t),
        headlight: lerp(from.headlight, to.headlight, t),
    };
    if t < 0.5 {
        mixed.precipitation = from.precipitation;
        mixed.precip_intensity = from.precip_intensity * (1.0 - t * 2.0);
    } else {
        mixed.precipitation = to.precipitation;
        mixed.precip_intensity = to.precip_intensity * ((t - 0.5) * 2.0);
    }
    mixed
}

/// Hour, weather, and theme in one call. This is the entry the game should use.
#[must_use]
pub fn ride_atmosphere(
    theme_name: &str,
    time: TimeOfDay,
    weather: Weather,
    ride_s: f32,
    seed: u32,
) -> AtmosphereState {
    if let Some(theme) = theme_for_stem(theme_name) {
        ride_atmosphere_theme(&theme, time, weather, ride_s, seed)
    } else {
        let hour = hour_at(time, ride_s);
        let moon_phase = match time {
            TimeOfDay::Auto => {
                wrap_unit(DEFAULT_MOON_PHASE + (ride_s / AUTO_DAY_SECONDS) / LUNAR_SYNODIC_DAYS)
            }
            _ => DEFAULT_MOON_PHASE,
        };
        let mix = resolve_weather(weather, ride_s, seed);
        let from = atmosphere_at_lunar(theme_name, hour, mix.from, moon_phase);
        let to = atmosphere_at_lunar(theme_name, hour, mix.to, moon_phase);
        finish_ride_atmosphere(from, to, mix.t, weather, ride_s, seed)
    }
}

/// Hour, weather, and [`pp_theme::Theme`] in one call.
#[must_use]
pub fn ride_atmosphere_theme(
    theme: &pp_theme::Theme,
    time: TimeOfDay,
    weather: Weather,
    ride_s: f32,
    seed: u32,
) -> AtmosphereState {
    let hour = hour_at(time, ride_s);
    let moon_phase = match time {
        TimeOfDay::Auto => {
            wrap_unit(DEFAULT_MOON_PHASE + (ride_s / AUTO_DAY_SECONDS) / LUNAR_SYNODIC_DAYS)
        }
        _ => DEFAULT_MOON_PHASE,
    };
    let mix = resolve_weather(weather, ride_s, seed);
    let from = atmosphere_at_lunar_theme(theme, hour, mix.from, moon_phase);
    let to = atmosphere_at_lunar_theme(theme, hour, mix.to, moon_phase);
    finish_ride_atmosphere(from, to, mix.t, weather, ride_s, seed)
}

fn finish_ride_atmosphere(
    from: AtmosphereState,
    to: AtmosphereState,
    t: f32,
    weather: Weather,
    ride_s: f32,
    seed: u32,
) -> AtmosphereState {
    let mut state = mix_atmosphere(&from, &to, t);
    if weather == Weather::Auto {
        state.rainbow = 0.92
            * auto_rainbow_strength(ride_s, seed)
            * rainbow_sun_factor(state.sun_elevation_deg);
    }
    state
}

fn auto_weather_cycle(ride_s: f32, seed: u32) -> (usize, f32) {
    let shift = (seed % AUTO_STATES.len() as u32) as f32;
    let pos = (ride_s / AUTO_CYCLE_S + shift).rem_euclid(AUTO_STATES.len() as f32);
    let index = pos.floor() as usize % AUTO_STATES.len();
    let frac = pos - index as f32;
    (index, frac)
}

/// Post-rain rainbow strength from the auto-weather cycle alone (`0..1`).
fn auto_rainbow_strength(ride_s: f32, seed: u32) -> f32 {
    let (index, frac) = auto_weather_cycle(ride_s, seed);
    match index {
        2 => smoothstep(0.78, 1.0, frac),
        3 if frac < 0.28 => 1.0,
        3 => 1.0 - smoothstep(0.28, 0.55, frac),
        _ => 0.0,
    }
}

fn concrete(weather: Weather) -> Weather {
    if weather == Weather::Auto {
        Weather::Clear
    } else {
        weather
    }
}

fn apply_weather(state: &mut AtmosphereState, weather: Weather, desert: bool) {
    match weather {
        Weather::Clear | Weather::Auto => {
            // Keep clear skies open even on humid biomes; thicker valley mist returns in Fog/overcast.
            state.valley_cloud_opacity *= 0.45;
        }
        Weather::LightClouds => {
            state.sun_energy *= 0.88;
            state.moon_energy *= 0.88;
            state.sky_energy *= 0.94;
            state.sky_zenith = lerp3(state.sky_zenith, [0.34, 0.48, 0.62], 0.18);
            state.sky_horizon = lerp3(state.sky_horizon, [0.74, 0.78, 0.82], 0.16);
            state.fog_density *= 1.65;
            state.fog_aerial = state.fog_aerial.max(0.36);
            state.cloud_coverage = 0.38;
            state.cloud_density = 0.52;
            state.cloud_wind_mps = [22.0, -9.0];
            state.cloud_opacity = (state.cloud_opacity + 0.04).min(0.95);
            state.valley_cloud_opacity = (state.valley_cloud_opacity + 0.04).min(0.32);
        }
        Weather::Cloudy => {
            state.sun_energy *= 0.62;
            state.moon_energy *= 0.68;
            state.sky_energy *= 0.80;
            state.sky_zenith = lerp3(state.sky_zenith, [0.42, 0.48, 0.56], 0.45);
            state.sky_horizon = lerp3(state.sky_horizon, [0.64, 0.68, 0.72], 0.4);
            state.fog_density = state.fog_density * 3.4 + 0.00006;
            state.fog_aerial = state.fog_aerial.max(0.45);
            state.fog_color = lerp3(state.fog_color, [0.62, 0.66, 0.72], 0.45);
            state.ambient_color = lerp3(state.ambient_color, [0.28, 0.34, 0.44], 0.4);
            state.ambient_energy *= 0.90;
            state.cloud_lit = lerp3(state.cloud_lit, [0.76, 0.80, 0.84], 0.55);
            state.cloud_shadow = lerp3(state.cloud_shadow, [0.50, 0.56, 0.64], 0.55);
            state.cloud_opacity = (state.cloud_opacity + 0.08).min(0.96);
            state.valley_cloud_opacity = (state.valley_cloud_opacity + 0.12).min(0.42);
            state.cloud_coverage = 0.64;
            state.cloud_density = 0.72;
            state.cloud_wind_mps = [30.0, -12.0];
        }
        Weather::HeavyClouds => {
            state.sun_energy *= 0.38;
            state.moon_energy *= 0.42;
            state.sky_energy *= 0.68;
            state.sky_zenith = lerp3(state.sky_zenith, [0.28, 0.33, 0.41], 0.62);
            state.sky_horizon = lerp3(state.sky_horizon, [0.48, 0.53, 0.59], 0.58);
            state.sun_color = lerp3(state.sun_color, [0.76, 0.80, 0.86], 0.42);
            state.fog_density = state.fog_density * 4.4 + 0.00012;
            state.fog_aerial = state.fog_aerial.max(0.50);
            state.fog_color = lerp3(state.fog_color, [0.50, 0.55, 0.62], 0.58);
            state.ambient_color = lerp3(state.ambient_color, [0.22, 0.28, 0.38], 0.55);
            state.ambient_energy *= 0.80;
            state.cloud_lit = lerp3(state.cloud_lit, [0.60, 0.65, 0.72], 0.72);
            state.cloud_shadow = lerp3(state.cloud_shadow, [0.32, 0.37, 0.45], 0.72);
            state.cloud_opacity = (state.cloud_opacity + 0.10).min(0.98);
            state.valley_cloud_opacity = (state.valley_cloud_opacity + 0.18).min(0.48);
            state.cloud_coverage = 0.88;
            state.cloud_density = 0.94;
            state.cloud_wind_mps = [38.0, -16.0];
        }
        Weather::Rain => {
            state.sun_energy *= 0.36;
            state.moon_energy *= 0.42;
            state.sky_energy *= 0.66;
            state.sky_zenith = lerp3(state.sky_zenith, [0.22, 0.28, 0.36], 0.55);
            state.sky_horizon = lerp3(state.sky_horizon, [0.42, 0.48, 0.54], 0.5);
            state.sun_color = lerp3(state.sun_color, [0.72, 0.78, 0.84], 0.4);
            state.fog_density = state.fog_density * 5.2 + 0.00020;
            state.fog_aerial = state.fog_aerial.max(0.52);
            state.fog_color = lerp3(state.fog_color, [0.46, 0.52, 0.58], 0.55);
            state.ambient_color = lerp3(state.ambient_color, [0.20, 0.26, 0.36], 0.55);
            state.ambient_energy *= 0.75;
            state.cloud_lit = lerp3(state.cloud_lit, [0.52, 0.57, 0.64], 0.75);
            state.cloud_shadow = lerp3(state.cloud_shadow, [0.30, 0.35, 0.42], 0.75);
            state.cloud_opacity = (state.cloud_opacity + 0.08).min(0.96);
            state.valley_cloud_opacity = (state.valley_cloud_opacity + 0.16).min(0.45);
            state.precipitation = PrecipKind::Rain;
            state.precip_intensity = 0.72;
            state.wetness = 0.78;
            state.cloud_coverage = 0.92;
            state.cloud_density = 0.96;
            state.cloud_wind_mps = [44.0, -18.0];
        }
        Weather::Snow if desert => {
            state.snow_cover = 0.0;
            state.sun_energy *= 0.66;
            state.moon_energy *= 0.75;
            state.sky_zenith = lerp3(state.sky_zenith, [0.64, 0.56, 0.46], 0.25);
            state.sky_horizon = lerp3(state.sky_horizon, [0.80, 0.66, 0.48], 0.35);
            state.fog_density = state.fog_density * 4.8 + 0.00016;
            state.fog_aerial = state.fog_aerial.max(0.48);
            state.fog_color = lerp3(state.fog_color, [0.78, 0.64, 0.48], 0.5);
            state.cloud_lit = lerp3(state.cloud_lit, [0.84, 0.72, 0.58], 0.6);
            state.cloud_shadow = lerp3(state.cloud_shadow, [0.62, 0.48, 0.38], 0.6);
            state.precipitation = PrecipKind::Dust;
            state.precip_intensity = 0.5;
            state.wetness = 0.0;
            state.cloud_coverage = 0.25;
            state.cloud_density = 0.35;
            state.cloud_wind_mps = [48.0, -12.0];
        }
        Weather::Snow => {
            state.snow_cover = 0.78;
            state.sun_energy *= 0.64;
            state.moon_energy *= 0.72;
            state.sky_energy *= 0.84;
            state.sky_zenith = lerp3(state.sky_zenith, [0.55, 0.63, 0.74], 0.35);
            state.sky_horizon = lerp3(state.sky_horizon, [0.78, 0.82, 0.86], 0.4);
            state.fog_density = state.fog_density * 4.8 + 0.00016;
            state.fog_aerial = state.fog_aerial.max(0.50);
            state.fog_color = lerp3(state.fog_color, [0.72, 0.78, 0.84], 0.45);
            state.ambient_color = lerp3(state.ambient_color, [0.34, 0.42, 0.54], 0.55);
            state.ambient_energy = (state.ambient_energy * 1.12).min(1.15);
            state.cloud_lit = lerp3(state.cloud_lit, [0.86, 0.89, 0.93], 0.55);
            state.cloud_shadow = lerp3(state.cloud_shadow, [0.62, 0.68, 0.76], 0.55);
            state.valley_cloud_opacity = (state.valley_cloud_opacity + 0.14).min(0.45);
            state.precipitation = PrecipKind::Snow;
            state.precip_intensity = 0.82;
            state.wetness = 0.18;
            state.cloud_coverage = 0.84;
            state.cloud_density = 0.86;
            state.cloud_wind_mps = [28.0, -14.0];
        }
        Weather::Fog => {
            state.sun_energy *= 0.36;
            state.moon_energy *= 0.42;
            state.sky_energy *= 0.66;
            state.sky_zenith = lerp3(state.sky_zenith, state.fog_color, 0.55);
            state.sky_horizon = lerp3(state.sky_horizon, [0.70, 0.74, 0.78], 0.6);
            // Keep the hour- and theme-scaled haze, then thicken it. A dry noon
            // stays a light mist; night and misty themes reach valley soup.
            let sky_t = smoothstep(-6.0, 14.0, state.sun_elevation_deg);
            state.fog_density = (state.fog_density * 16.5 + 0.00036).min(0.0038);
            state.fog_color = lerp3(state.fog_color, [0.70, 0.74, 0.78], 0.7);
            state.fog_aerial = 0.55;
            state.ambient_energy *= 0.85;
            state.cloud_opacity *= 0.35;
            let day_valley = (state.valley_cloud_opacity + 0.24).clamp(0.36, 0.52);
            state.valley_cloud_opacity = lerp(0.58, day_valley, sky_t);
            state.wetness = 0.08;
            state.cloud_coverage = 0.72;
            state.cloud_density = 0.65;
            state.cloud_wind_mps = [10.0, -4.0];
        }
    }
}

struct Look {
    zenith: [f32; 3],
    horizon: [f32; 3],
    ground: [f32; 3],
    ground_bottom: [f32; 3],
    sky_energy: f32,
    sky_curve: f32,
    sun_color: [f32; 3],
    sun_energy: f32,
    azimuth: f32,
    elevation: f32,
    fog_color: [f32; 3],
    fog_density: f32,
    fog_energy: f32,
    fog_aerial: f32,
    ambient_color: [f32; 3],
    ambient: f32,
    cloud_lit: [f32; 3],
    cloud_shadow: [f32; 3],
    cloud_opacity: f32,
    valley_cloud_opacity: f32,
    cloud_coverage: f32,
    cloud_density: f32,
    cloud_wind_mps: [f32; 2],
}

fn embedded_theme_text(name: &str) -> Option<&'static str> {
    match name {
        "alpine" => Some(include_str!("../../../godot/themes/alpine.json")),
        "desert" => Some(include_str!("../../../godot/themes/desert.json")),
        "farmland" => Some(include_str!("../../../godot/themes/farmland.json")),
        "jungle" => Some(include_str!("../../../godot/themes/jungle.json")),
        _ => None,
    }
}

fn discover_themes_dir() -> Option<std::path::PathBuf> {
    let mut dir = std::env::current_dir().ok()?;
    loop {
        let candidate = dir.join("godot").join("themes");
        if candidate.is_dir() {
            return Some(candidate);
        }
        if !dir.pop() {
            break;
        }
    }
    None
}

fn theme_for_stem(name: &str) -> Option<pp_theme::Theme> {
    if let Some(text) = embedded_theme_text(name) {
        return pp_theme::Theme::parse(text).ok();
    }
    if pp_theme::is_theme_name(name)
        && let Some(themes_dir) = discover_themes_dir()
    {
        let path = themes_dir.join(format!("{name}.json"));
        if let Ok(text) = std::fs::read_to_string(&path) {
            return pp_theme::Theme::parse(&text).ok();
        }
    }
    None
}

/// Built-in theme JSON when [`theme_for_stem`] cannot load a file.
fn fallback_theme_for_stem(name: &str) -> pp_theme::Theme {
    if let Some(text) = embedded_theme_text(name) {
        pp_theme::Theme::parse(text).unwrap_or_else(|_| pp_theme::Theme::builtin())
    } else {
        pp_theme::Theme::builtin()
    }
}

fn snow_becomes_dust(theme: &pp_theme::Theme) -> bool {
    theme.climate.snow_becomes_dust
}

fn look_for_theme(theme: &pp_theme::Theme) -> Look {
    Look {
        zenith: theme.sky.top,
        horizon: theme.sky.horizon,
        ground: theme.sky.ground_horizon,
        ground_bottom: theme.sky.ground_bottom,
        sky_energy: theme.sky.energy,
        sky_curve: theme.sky.curve,
        sun_color: theme.sun.color,
        sun_energy: theme.sun.energy,
        azimuth: theme.sun.yaw,
        elevation: -theme.sun.pitch,
        fog_color: theme.fog.color,
        fog_density: theme.fog.density,
        fog_energy: theme.fog.energy,
        fog_aerial: theme.fog.aerial,
        ambient_color: theme.atmosphere.ambient_color,
        ambient: theme.atmosphere.ambient,
        cloud_lit: theme.atmosphere.cloud_lit,
        cloud_shadow: theme.atmosphere.cloud_shadow,
        cloud_opacity: theme.atmosphere.cloud_opacity,
        valley_cloud_opacity: theme.atmosphere.valley_cloud_opacity,
        cloud_coverage: theme.atmosphere.cloud_coverage,
        cloud_density: theme.atmosphere.cloud_density,
        cloud_wind_mps: theme.atmosphere.cloud_wind_mps,
    }
}

fn celestial_angles(
    hour_angle_rad: f32,
    decl_deg: f32,
    noon_elev_deg: f32,
    noon_azim_deg: f32,
) -> (f32, f32) {
    let alpha = noon_elev_deg.to_radians();
    let decl = decl_deg.to_radians();
    let west = decl.cos() * hour_angle_rad.sin();
    let up = decl.cos() * hour_angle_rad.cos() * alpha.sin() + decl.sin() * alpha.cos();
    let south = decl.cos() * hour_angle_rad.cos() * alpha.cos() - decl.sin() * alpha.sin();
    let elev_deg = up.clamp(-1.0, 1.0).asin().to_degrees();
    let azim_deg = wrap_deg(noon_azim_deg - west.atan2(south).to_degrees());
    (elev_deg, azim_deg)
}

fn wrap_deg(deg: f32) -> f32 {
    if !deg.is_finite() {
        return 0.0;
    }
    let mut wrapped = deg % 360.0;
    if wrapped > 180.0 {
        wrapped -= 360.0;
    }
    if wrapped < -180.0 {
        wrapped += 360.0;
    }
    wrapped
}

fn wrap_unit(x: f32) -> f32 {
    if !x.is_finite() {
        return 0.0;
    }
    let mut wrapped = x % 1.0;
    if wrapped < 0.0 {
        wrapped += 1.0;
    }
    wrapped
}

fn lerp_angle_deg(a: f32, b: f32, t: f32) -> f32 {
    let a = wrap_deg(a);
    let b = wrap_deg(b);
    let mut diff = b - a;
    if diff > 180.0 {
        diff -= 360.0;
    }
    if diff < -180.0 {
        diff += 360.0;
    }
    wrap_deg(a + diff * t)
}

fn lerp_unit(a: f32, b: f32, t: f32) -> f32 {
    let a = wrap_unit(a);
    let b = wrap_unit(b);
    let mut diff = b - a;
    if diff > 0.5 {
        diff -= 1.0;
    }
    if diff < -0.5 {
        diff += 1.0;
    }
    wrap_unit(a + diff * t)
}

fn wrap_hour(hour: f32) -> f32 {
    if !hour.is_finite() {
        return DAY_HOUR;
    }
    let mut wrapped = hour % 24.0;
    if wrapped < 0.0 {
        wrapped += 24.0;
    }
    wrapped
}

fn smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

fn lerp(a: f32, b: f32, t: f32) -> f32 {
    a + (b - a) * t
}

fn lerp3(a: [f32; 3], b: [f32; 3], t: f32) -> [f32; 3] {
    [
        lerp(a[0], b[0], t),
        lerp(a[1], b[1], t),
        lerp(a[2], b[2], t),
    ]
}

fn lerp2(a: [f32; 2], b: [f32; 2], t: f32) -> [f32; 2] {
    [lerp(a[0], b[0], t), lerp(a[1], b[1], t)]
}

#[cfg(test)]
mod tests {
    use super::*;

    fn close(a: f32, b: f32) -> bool {
        (a - b).abs() < 0.02
    }

    #[test]
    fn auto_starts_in_the_morning_and_loops_a_day_every_half_hour() {
        assert!(close(hour_at(TimeOfDay::Auto, 0.0), 8.0));
        assert!(close(
            hour_at(TimeOfDay::Auto, AUTO_DAY_SECONDS * 0.5),
            20.0
        ));
        assert!(close(hour_at(TimeOfDay::Auto, AUTO_DAY_SECONDS), 8.0));
        assert!(close(hour_at(TimeOfDay::Day, 999.0), DAY_HOUR));
    }

    #[test]
    fn clear_noon_matches_the_built_in_themes() {
        let alpine = atmosphere_at("alpine", DAY_HOUR, Weather::Clear);
        assert!(close(alpine.sun_elevation_deg, 34.0));
        assert!(close(alpine.sun_azimuth_deg, -62.0));
        assert!(close(alpine.sun_energy, 1.56));
        assert!(close(alpine.sky_zenith[0], 0.20));
        assert!(close(alpine.sky_zenith[2], 0.74));
        assert!(close(alpine.sky_horizon[2], 0.93));
        assert!(close(alpine.fog_density, 0.00011));
        assert!(close(alpine.ambient_energy, 0.92));
        assert!(alpine.ambient_color[2] > alpine.ambient_color[0]);
        assert!(close(alpine.sky_energy, 1.24));
        assert!(alpine.cloud_lit[2] > 0.9);
        assert!(alpine.cloud_opacity > 0.8);
        assert!(alpine.valley_cloud_opacity < 0.15);
        assert_eq!(alpine.precipitation, PrecipKind::None);
        assert!(alpine.headlight < 0.02);
        assert!(alpine.stars < 0.02);
        assert!(alpine.wetness < 0.02);

        let desert = atmosphere_at("desert", DAY_HOUR, Weather::Clear);
        assert!(close(desert.sun_elevation_deg, 32.0));
        assert!(close(desert.sun_azimuth_deg, -48.0));
        assert!(close(desert.sun_energy, 1.52));
        assert!(close(desert.sky_zenith[2], 0.84));
        assert!(close(desert.sky_horizon[0], 0.89));
        assert!(close(desert.fog_density, 0.00010));
        assert!(desert.valley_cloud_opacity < 0.01);

        let farmland = atmosphere_at("farmland", DAY_HOUR, Weather::Clear);
        assert!(close(farmland.sun_elevation_deg, 29.0));
        assert!(close(farmland.sun_azimuth_deg, -54.0));
        assert!(close(farmland.sun_energy, 1.56));
        assert!(close(farmland.sky_zenith[0], 0.22));
        assert!(close(farmland.fog_density, 0.00009));
        assert!(close(farmland.ambient_energy, 0.90));
        assert_eq!(farmland.precipitation, PrecipKind::None);

        let jungle = atmosphere_at("jungle", DAY_HOUR, Weather::Clear);
        assert!(close(jungle.sun_energy, 1.64));
        assert!(close(jungle.fog_density, 0.00017));
        assert!(jungle.valley_cloud_opacity < 0.35);
    }

    #[test]
    fn night_lights_the_headlight_and_dawn_stays_warm() {
        let night = atmosphere_at("alpine", hour_at(TimeOfDay::Night, 0.0), Weather::Clear);
        assert!(night.headlight > 0.85);
        assert!(night.stars > 0.85);
        assert!(night.sun_energy < 0.2);
        assert!(night.sun_elevation_deg < -10.0);
        assert!(night.cloud_lit[0] < 0.30);

        let dawn = atmosphere_at("alpine", hour_at(TimeOfDay::Dawn, 0.0), Weather::Clear);
        let sunset = atmosphere_at("alpine", hour_at(TimeOfDay::Sunset, 0.0), Weather::Clear);
        assert!(dawn.sun_color[0] > dawn.sun_color[2]);
        assert!(sunset.sun_color[0] > sunset.sun_color[2]);
        assert!(dawn.sky_horizon[0] > dawn.sky_horizon[2]);
        assert!(dawn.cloud_lit[0] > dawn.cloud_lit[2]);
        assert!(dawn.ambient_color[2] > dawn.ambient_color[0]);
        assert!(dawn.sun_elevation_deg > 0.0 && dawn.sun_elevation_deg < 20.0);
        assert!(sunset.sun_elevation_deg > 0.0 && sunset.sun_elevation_deg < 20.0);
        assert!(dawn.headlight < 0.15);

        let desert_sunset =
            atmosphere_at("desert", hour_at(TimeOfDay::Sunset, 0.0), Weather::Clear);
        assert!(desert_sunset.sky_zenith[2] > desert_sunset.sky_zenith[0]);
        assert!(desert_sunset.sky_horizon[0] > 0.85);
        assert!(desert_sunset.ambient_color[2] > desert_sunset.ambient_color[1]);
    }

    #[test]
    fn rain_wets_the_road_and_desert_snow_is_dust() {
        let rain = atmosphere_at("alpine", DAY_HOUR, Weather::Rain);
        assert_eq!(rain.precipitation, PrecipKind::Rain);
        assert!(rain.precip_intensity > 0.5);
        assert!(rain.wetness > 0.6);
        assert!(rain.sun_energy < 1.0);

        let snow = atmosphere_at("alpine", DAY_HOUR, Weather::Snow);
        assert_eq!(snow.precipitation, PrecipKind::Snow);
        let dust = atmosphere_at("desert", DAY_HOUR, Weather::Snow);
        assert_eq!(dust.precipitation, PrecipKind::Dust);
        assert!(dust.wetness < 0.02);
    }

    #[test]
    fn neighbouring_hours_do_not_pop() {
        let mut hour = 0.0;
        let mut previous = atmosphere_at("alpine", hour, Weather::Clear);
        while hour < 24.0 {
            hour += 0.1;
            let next = atmosphere_at("alpine", hour, Weather::Clear);
            for channel in 0..3 {
                let jump = (next.sky_zenith[channel] - previous.sky_zenith[channel]).abs();
                assert!(jump < 0.12, "zenith jumped {jump} at hour {hour}");
                let sun = (next.sun_color[channel] - previous.sun_color[channel]).abs();
                assert!(sun < 0.12, "sun jumped {sun} at hour {hour}");
            }
            let elev = (next.sun_elevation_deg - previous.sun_elevation_deg).abs();
            assert!(elev < 1.2, "elevation jumped {elev} at hour {hour}");
            previous = next;
        }
    }

    #[test]
    fn auto_weather_is_stable_and_eventually_changes() {
        let start = resolve_weather(Weather::Auto, 0.0, 3);
        let again = resolve_weather(Weather::Auto, 0.0, 3);
        assert_eq!(start.from, again.from);
        assert!(close(start.t, again.t));
        assert_ne!(start.from, Weather::Auto);
        let later = resolve_weather(Weather::Auto, 6.0 * 60.0, 3);
        assert_ne!(later.from, start.from);
        let rain = resolve_weather(Weather::Rain, 500.0, 9);
        assert_eq!(rain.from, Weather::Rain);
        assert!(close(rain.t, 0.0));
    }

    #[test]
    fn rainbow_sun_factor_matches_daylight_windows() {
        assert!(close(rainbow_sun_factor(-5.0), 0.0));
        assert!(rainbow_sun_factor(10.0) > 0.9);
        assert!(rainbow_sun_factor(12.0) > 0.9);
        assert!(rainbow_sun_factor(29.0) > 0.9);
        assert!(rainbow_sun_factor(34.0) > 0.9);
        assert!(rainbow_sun_factor(55.0) < 0.25);
    }

    #[test]
    fn snow_cover_follows_weather_and_theme() {
        let alpine_snow = atmosphere_at("alpine", DAY_HOUR, Weather::Snow);
        assert!(alpine_snow.snow_cover > 0.5);
        assert!(close(alpine_snow.precip_intensity, 0.82));

        let farmland_snow = atmosphere_at("farmland", DAY_HOUR, Weather::Snow);
        assert!(farmland_snow.snow_cover > 0.5);

        let desert_snow = atmosphere_at("desert", DAY_HOUR, Weather::Snow);
        assert!(close(desert_snow.snow_cover, 0.0));

        let clear = atmosphere_at("alpine", DAY_HOUR, Weather::Clear);
        assert!(close(clear.snow_cover, 0.0));
        let rain = atmosphere_at("alpine", DAY_HOUR, Weather::Rain);
        assert!(close(rain.snow_cover, 0.0));
    }

    #[test]
    fn auto_rainbow_after_rain_in_daylight() {
        for weather in [
            Weather::Clear,
            Weather::Cloudy,
            Weather::Rain,
            Weather::Snow,
            Weather::Fog,
        ] {
            let state = ride_atmosphere("alpine", TimeOfDay::Day, weather, 754.0, 1);
            assert!(close(state.rainbow, 0.0), "rainbow for {weather:?}");
        }

        let post_rain = ride_atmosphere("alpine", TimeOfDay::Day, Weather::Auto, 754.0, 1);
        let (index, _) = auto_weather_cycle(754.0, 1);
        assert_eq!(index, 3);
        assert!(post_rain.rainbow > 0.75);

        let later = ride_atmosphere("alpine", TimeOfDay::Day, Weather::Auto, 0.0, 0);
        assert!(close(later.rainbow, 0.0));

        let faded = ride_atmosphere("alpine", TimeOfDay::Day, Weather::Auto, 936.0, 1);
        let (index_faded, frac_faded) = auto_weather_cycle(936.0, 1);
        assert_eq!(index_faded, 3);
        assert!(frac_faded > 0.55);
        assert!(close(faded.rainbow, 0.0));

        let night_post_rain = ride_atmosphere("alpine", TimeOfDay::Night, Weather::Auto, 754.0, 1);
        assert!(close(night_post_rain.rainbow, 0.0));
    }

    fn azimuth_at_hour(hour: f32) -> f32 {
        atmosphere_at("alpine", hour, Weather::Clear).sun_azimuth_deg
    }

    fn unwrap_azimuth_along(hours: &[f32]) -> Vec<f32> {
        let mut out = Vec::with_capacity(hours.len());
        let mut prev = azimuth_at_hour(hours[0]);
        out.push(prev);
        for &hour in &hours[1..] {
            let next = azimuth_at_hour(hour);
            let step = wrap_deg(next - prev);
            prev = out.last().copied().unwrap() + step;
            out.push(prev);
        }
        out
    }

    #[test]
    fn sun_azimuth_sweeps_east_through_north_without_popping() {
        let key_hours = [6.0_f32, 12.0, 18.0, 24.0];
        let unwrapped = unwrap_azimuth_along(&key_hours);
        for window in unwrapped.windows(2) {
            assert!(
                window[1] < window[0],
                "azimuth should march east→south→west→north: {:?}",
                unwrapped
            );
        }

        let mut hour = 0.0;
        let mut prev = azimuth_at_hour(hour);
        while hour < 24.0 {
            hour += 0.25;
            let next = azimuth_at_hour(hour);
            let step = wrap_deg(next - prev);
            assert!(
                step.abs() < 45.0,
                "azimuth popped {prev} -> {next} at hour {hour}"
            );
            assert!(
                step < 0.01,
                "azimuth should advance around the horizon at hour {hour}"
            );
            prev = next;
        }
    }

    #[test]
    fn moon_advances_independently_during_auto_day() {
        let ride_start = ride_atmosphere("alpine", TimeOfDay::Auto, Weather::Clear, 0.0, 0);
        let ride_end = ride_atmosphere(
            "alpine",
            TimeOfDay::Auto,
            Weather::Clear,
            AUTO_DAY_SECONDS,
            0,
        );
        assert!(close(
            ride_start.sun_elevation_deg,
            ride_end.sun_elevation_deg
        ));
        assert!(close(ride_start.sun_azimuth_deg, ride_end.sun_azimuth_deg));
        let phase_step = wrap_unit(ride_end.moon_phase - ride_start.moon_phase);
        assert!(
            close(phase_step, 1.0 / LUNAR_SYNODIC_DAYS),
            "phase step {phase_step}"
        );
        assert!(
            (ride_end.moon_azimuth_deg - ride_start.moon_azimuth_deg).abs() > 0.5
                || (ride_end.moon_elevation_deg - ride_start.moon_elevation_deg).abs() > 0.5,
            "moon sky position should shift across one auto day"
        );
    }

    #[test]
    fn default_moon_visible_at_sunset_and_night() {
        let sunset = atmosphere_at_lunar(
            "alpine",
            hour_at(TimeOfDay::Sunset, 0.0),
            Weather::Clear,
            DEFAULT_MOON_PHASE,
        );
        let night = atmosphere_at_lunar(
            "alpine",
            hour_at(TimeOfDay::Night, 0.0),
            Weather::Clear,
            DEFAULT_MOON_PHASE,
        );
        assert!(sunset.moon_elevation_deg > 0.0);
        assert!(night.moon_elevation_deg > 5.0);
        assert!(night.moon_energy > 0.02);
        assert!(sunset.moon_illumination > 0.75);

        let day = atmosphere_at_lunar("alpine", DAY_HOUR, Weather::Clear, DEFAULT_MOON_PHASE);
        assert!(close(day.moon_energy, 0.0));

        let new_moon_night = atmosphere_at_lunar(
            "alpine",
            hour_at(TimeOfDay::Night, 0.0),
            Weather::Clear,
            0.0,
        );
        assert!(new_moon_night.moon_energy < day.moon_energy + 0.001);

        let below_horizon =
            atmosphere_at_lunar("alpine", hour_at(TimeOfDay::Day, 0.0), Weather::Clear, 0.75);
        assert!(below_horizon.moon_elevation_deg < 0.0);
        assert!(close(below_horizon.moon_energy, 0.0));
    }

    #[test]
    fn sun_and_moon_energy_never_overlap() {
        let mut hour = 0.0;
        while hour < 24.0 {
            let state = atmosphere_at("alpine", hour, Weather::Clear);
            assert!(
                state.sun_energy < 1e-6 || state.moon_energy < 1e-6,
                "both lit at hour {hour}: sun {} moon {}",
                state.sun_energy,
                state.moon_energy
            );
            hour += 0.1;
        }
    }

    #[test]
    fn celestial_noon_matches_zero_declination() {
        let elev34 = celestial_angles(0.0, 0.0, 34.0, -62.0);
        assert!(close(elev34.0, 34.0));
        assert!(close(elev34.1, -62.0));
    }

    #[test]
    fn moon_illumination_follows_phase() {
        let full = atmosphere_at_lunar("alpine", DAY_HOUR, Weather::Clear, 0.5);
        assert!(close(full.moon_illumination, 1.0));
        let new = atmosphere_at_lunar("alpine", DAY_HOUR, Weather::Clear, 0.0);
        assert!(close(new.moon_illumination, 0.0));
    }

    #[test]
    fn volumetric_cloud_coverage_and_density_progress_with_weather() {
        let clear = atmosphere_at("alpine", DAY_HOUR, Weather::Clear);
        let light = atmosphere_at("alpine", DAY_HOUR, Weather::LightClouds);
        let cloudy = atmosphere_at("alpine", DAY_HOUR, Weather::Cloudy);
        let heavy = atmosphere_at("alpine", DAY_HOUR, Weather::HeavyClouds);
        let rain = atmosphere_at("alpine", DAY_HOUR, Weather::Rain);

        assert!(clear.cloud_coverage < light.cloud_coverage);
        assert!(light.cloud_coverage < cloudy.cloud_coverage);
        assert!(cloudy.cloud_coverage < heavy.cloud_coverage);
        assert!(heavy.cloud_coverage <= rain.cloud_coverage);

        assert!(clear.cloud_density < light.cloud_density);
        assert!(light.cloud_density < cloudy.cloud_density);
        assert!(cloudy.cloud_density < heavy.cloud_density);
        assert!(heavy.cloud_density <= rain.cloud_density);
    }

    #[test]
    fn sun_energy_drops_through_cloud_gradations() {
        let clear = atmosphere_at("alpine", DAY_HOUR, Weather::Clear);
        let light = atmosphere_at("alpine", DAY_HOUR, Weather::LightClouds);
        let cloudy = atmosphere_at("alpine", DAY_HOUR, Weather::Cloudy);
        let heavy = atmosphere_at("alpine", DAY_HOUR, Weather::HeavyClouds);

        assert!(clear.sun_energy > light.sun_energy);
        assert!(light.sun_energy > cloudy.sun_energy);
        assert!(cloudy.sun_energy > heavy.sun_energy);
    }

    #[test]
    fn fog_raises_mist_and_keeps_gentle_wind() {
        let clear = atmosphere_at("alpine", DAY_HOUR, Weather::Clear);
        let fog = atmosphere_at("alpine", DAY_HOUR, Weather::Fog);

        assert!(fog.fog_density > clear.fog_density);
        assert!(fog.fog_density > 0.0010);
        assert!(fog.fog_density < 0.0038);
        assert!(fog.valley_cloud_opacity > clear.valley_cloud_opacity);
        assert!(fog.valley_cloud_opacity >= 0.35);
        assert!(fog.valley_cloud_opacity <= 0.58);
        assert!(close(fog.cloud_wind_mps[0], 10.0));
        assert!(close(fog.cloud_wind_mps[1], -4.0));
        assert!(fog.cloud_wind_mps[0].abs() < 20.0);
    }

    #[test]
    fn fog_density_varies_with_hour_and_theme() {
        let alpine_noon = atmosphere_at("alpine", DAY_HOUR, Weather::Fog);
        let alpine_night = atmosphere_at("alpine", hour_at(TimeOfDay::Night, 0.0), Weather::Fog);
        let farmland_noon = atmosphere_at("farmland", DAY_HOUR, Weather::Fog);
        let jungle_noon = atmosphere_at("jungle", DAY_HOUR, Weather::Fog);
        let clear_noon = atmosphere_at("alpine", DAY_HOUR, Weather::Clear);

        assert!(clear_noon.fog_density < 0.0004);
        assert!(
            (alpine_noon.fog_density - alpine_night.fog_density).abs() > 0.0002,
            "Fog density stayed frozen across hour: noon {} night {}",
            alpine_noon.fog_density,
            alpine_night.fog_density
        );
        assert!(alpine_night.fog_density > alpine_noon.fog_density);
        assert!(
            (alpine_noon.fog_density - farmland_noon.fog_density).abs() > 0.0001,
            "Fog density stayed frozen across theme: alpine {} farmland {}",
            alpine_noon.fog_density,
            farmland_noon.fog_density
        );
        assert!(jungle_noon.fog_density > farmland_noon.fog_density);
        assert!(farmland_noon.fog_density < alpine_noon.fog_density);
        assert!(alpine_night.fog_density > 0.0020);
        assert!(alpine_night.valley_cloud_opacity > alpine_noon.valley_cloud_opacity);
        assert!(alpine_night.valley_cloud_opacity > 0.50);
        assert!(jungle_noon.valley_cloud_opacity > farmland_noon.valley_cloud_opacity);
    }

    #[test]
    fn mix_atmosphere_blends_volumetric_cloud_fields() {
        let clear = atmosphere_at("alpine", DAY_HOUR, Weather::Clear);
        let rainy = atmosphere_at("alpine", DAY_HOUR, Weather::Rain);
        let mid = mix_atmosphere(&clear, &rainy, 0.5);

        assert!(mid.cloud_coverage > clear.cloud_coverage);
        assert!(mid.cloud_coverage < rainy.cloud_coverage);
        assert!(mid.cloud_density > clear.cloud_density);
        assert!(mid.cloud_density < rainy.cloud_density);
        assert!(mid.cloud_wind_mps[0] > clear.cloud_wind_mps[0]);
        assert!(mid.cloud_wind_mps[0] < rainy.cloud_wind_mps[0]);
        assert!(mid.cloud_wind_mps[1] < clear.cloud_wind_mps[1]);
        assert!(mid.cloud_wind_mps[1] > rainy.cloud_wind_mps[1]);
    }

    fn builtin(name: &str) -> pp_theme::Theme {
        theme_for_stem(name).expect("built-in theme JSON")
    }

    fn looks_match(from_name: &AtmosphereState, from_theme: &AtmosphereState) {
        assert!(close(
            from_name.sun_elevation_deg,
            from_theme.sun_elevation_deg
        ));
        assert!(close(from_name.sun_azimuth_deg, from_theme.sun_azimuth_deg));
        assert!(close(from_name.sun_energy, from_theme.sun_energy));
        assert!(close(from_name.sky_zenith[0], from_theme.sky_zenith[0]));
        assert!(close(from_name.sky_zenith[2], from_theme.sky_zenith[2]));
        assert!(close(from_name.sky_horizon[0], from_theme.sky_horizon[0]));
        assert!(close(from_name.fog_density, from_theme.fog_density));
        assert!(close(from_name.ambient_energy, from_theme.ambient_energy));
        assert_eq!(from_name.precipitation, from_theme.precipitation);
        assert!(close(from_name.snow_cover, from_theme.snow_cover));
        assert!(close(from_name.wetness, from_theme.wetness));
    }

    #[test]
    fn theme_looks_match_the_name_wrappers() {
        for name in ["alpine", "desert", "farmland"] {
            let theme = builtin(name);
            looks_match(
                &atmosphere_at(name, DAY_HOUR, Weather::Clear),
                &atmosphere_at_theme(&theme, DAY_HOUR, Weather::Clear),
            );
            looks_match(
                &atmosphere_at(name, hour_at(TimeOfDay::Sunset, 0.0), Weather::Clear),
                &atmosphere_at_theme(&theme, hour_at(TimeOfDay::Sunset, 0.0), Weather::Clear),
            );
            looks_match(
                &atmosphere_at(name, DAY_HOUR, Weather::Snow),
                &atmosphere_at_theme(&theme, DAY_HOUR, Weather::Snow),
            );
        }
    }

    #[test]
    fn theme_snow_becomes_dust_from_climate() {
        let desert = builtin("desert");
        assert!(desert.climate.snow_becomes_dust);
        let dust = atmosphere_at_theme(&desert, DAY_HOUR, Weather::Snow);
        assert_eq!(dust.precipitation, PrecipKind::Dust);
        assert!(dust.wetness < 0.02);
        assert!(close(dust.snow_cover, 0.0));

        let alpine = builtin("alpine");
        assert!(!alpine.climate.snow_becomes_dust);
        let snow = atmosphere_at_theme(&alpine, DAY_HOUR, Weather::Snow);
        assert_eq!(snow.precipitation, PrecipKind::Snow);
        assert!(snow.snow_cover > 0.5);

        let farmland = builtin("farmland");
        assert!(!farmland.climate.snow_becomes_dust);
        let farmland_snow = atmosphere_at_theme(&farmland, DAY_HOUR, Weather::Snow);
        assert_eq!(farmland_snow.precipitation, PrecipKind::Snow);
        assert!(farmland_snow.snow_cover > 0.5);
    }
}
