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

    let desert_sunset = atmosphere_at("desert", hour_at(TimeOfDay::Sunset, 0.0), Weather::Clear);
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
    pp_theme::Theme::from_stem(name).expect("built-in theme JSON")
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
