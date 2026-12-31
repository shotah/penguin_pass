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
//! packs through [`pp_theme::Theme::from_stem`]; when that returns `None` they use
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
/// snow→dust come from the parsed [`pp_theme::Theme`]; missing stems fall back to
/// [`pp_theme::Theme::builtin`].
#[must_use]
pub fn atmosphere_at_lunar(
    theme_name: &str,
    hour: f32,
    weather: Weather,
    moon_phase: f32,
) -> AtmosphereState {
    let theme = pp_theme::Theme::from_stem(theme_name).unwrap_or_else(pp_theme::Theme::builtin);
    atmosphere_at_lunar_theme(&theme, hour, weather, moon_phase)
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
    if let Some(theme) = pp_theme::Theme::from_stem(theme_name) {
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
#[path = "lib_tests.rs"]
mod tests;
