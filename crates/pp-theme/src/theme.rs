//! Theme file: colours, scatter rules, and how the ground rises into mountains.
//!
//! A theme that fails to parse or fails the checks is rejected. The game then
//! uses [`Theme::builtin`] and keeps running.

use serde::{Deserialize, Serialize};

/// Nothing is scattered inside this distance from the centreline.
pub const ROAD_KEEP_OUT_M: f32 = 3.8;

/// Default start/finish arch asset id when a theme omits `start_arch_id`.
pub const DEFAULT_START_ARCH_ID: &str = "pp_start_arch";

/// Default roadside sign material style when a theme omits `sign_style`.
pub const DEFAULT_SIGN_STYLE: &str = "wood";

/// Minimum road wear / sun-baking level (freshly laid blacktop).
pub const MIN_ROAD_WEAR: u8 = 1;

/// Maximum road wear / sun-baking level (heavily sun-baked and cracked backroad).
pub const MAX_ROAD_WEAR: u8 = 10;

/// Default road wear / sun-baking level when a theme omits `road_wear`.
pub const DEFAULT_ROAD_WEAR: u8 = 5;

/// `true` when `name` can be a theme file stem: 1 to 32 lower-case ASCII
/// letters, digits, `-`, or `_`. Anything else (a path, an empty string)
/// is not looked for on disk.
pub fn is_theme_name(name: &str) -> bool {
    (1..=32).contains(&name.len())
        && name
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-' || b == b'_')
}

/// How the morning is lit, what gets scattered, and the skyline.
#[derive(Clone, Debug)]
pub struct Theme {
    /// Theme name from the file, or `"alpine"` for the built-in copy.
    pub name: String,
    /// Master seed mixed into every scatter layer and the relief.
    pub seed: u32,
    /// Procedural sky colours.
    pub sky: SkyLook,
    /// Sun direction and energy.
    pub sun: SunLook,
    /// Exponential fog.
    pub fog: FogLook,
    /// Ground layers, blended by altitude and slope.
    pub ground: Vec<GroundLayer>,
    /// What to instance beside the road.
    pub scatter: Vec<ScatterLayer>,
    /// How the ground rises into ridges away from the road.
    pub relief: crate::relief::Relief,
    /// Display name. Missing files use the capitalised theme stem.
    pub label: String,
    /// Crowd climate and desert snow-to-dust.
    pub climate: Climate,
    /// Terrain shader detail branch (`alpine_meadow`, `farmland_crops`, …).
    pub ground_style: String,
    /// Roadside verge albedo, 0..1 RGB.
    pub verge_color: [f32; 3],
    /// Asphalt wear / sun-baked scale (`1` freshly laid .. `10` heavily sun-baked & cracked).
    pub road_wear: u8,
    /// Trail material tint. `"desert"` is today's desert trail boolean.
    pub trail_tint: String,
    /// Distant skyline recipe.
    pub horizon: Horizon,
    /// Water tint and shoreline kit ids.
    pub water: Water,
    /// Ambience bed and loop ids.
    pub audio: Audio,
    /// Course-linter caps that belong to the biome.
    pub lint: Lint,
    /// Atmosphere look extras. Missing keys keep today's name tables.
    pub atmosphere: AtmosphereLook,
    /// Start/finish arch asset id. Defaults to `"pp_start_arch"`.
    pub start_arch_id: String,
    /// Roadside sign material style. Defaults to `"wood"`.
    pub sign_style: String,
    /// Auto-placement table from the theme JSON `landmarks` array.
    pub landmarks: Vec<ThemeLandmark>,
}

/// Sky gradient.
#[derive(Clone, Debug)]
pub struct SkyLook {
    /// Overhead colour, 0..1 RGB.
    pub top: [f32; 3],
    /// Horizon colour.
    pub horizon: [f32; 3],
    /// Ground-plane colour at the horizon.
    pub ground_horizon: [f32; 3],
    /// Ground-plane colour at the nadir.
    pub ground_bottom: [f32; 3],
    /// Sky curve.
    pub curve: f32,
    /// Sky energy.
    pub energy: f32,
    /// Catalog sky id. Empty keeps the catalog panorama. `"none"` is the
    /// procedural gradient, so a desert morning is not the alpine HDR.
    pub panorama: String,
}

/// Directional sun.
#[derive(Clone, Debug)]
pub struct SunLook {
    /// Pitch in degrees, negative is above the horizon.
    pub pitch: f32,
    /// Yaw in degrees.
    pub yaw: f32,
    /// Light energy.
    pub energy: f32,
    /// Light colour.
    pub color: [f32; 3],
    /// Directional shadow distance, in meters.
    pub shadow_distance: f32,
}

/// Aerial fog.
#[derive(Clone, Debug)]
pub struct FogLook {
    /// Exponential density.
    pub density: f32,
    /// Aerial perspective amount.
    pub aerial: f32,
    /// Fog colour.
    pub color: [f32; 3],
    /// Fog light energy.
    pub energy: f32,
}

/// One ground material band.
#[derive(Clone, Debug)]
pub struct GroundLayer {
    /// Layer name (`meadow`, `forest`, `rock`, `snow`, or anything else).
    pub name: String,
    /// Albedo, 0..1 RGB. Used when `texture` is empty.
    pub color: [f32; 3],
    /// Albedo texture id from the asset manifest.
    pub texture: String,
    /// Normal texture id. The terrain shader currently uses albedo only.
    pub normal: String,
    /// Altitude window, meters.
    pub altitude: [f32; 2],
    /// Slope window. 0 is flat, 1 is vertical.
    pub slope: [f32; 2],
    /// Blend width. Meters for altitude layers, slope units for rock.
    pub blend: f32,
}

/// One scatter rule. Placement is a function of chunk coordinates and seed.
#[derive(Clone, Debug)]
pub struct ScatterLayer {
    /// Placeholder mesh key: `tree`, `bush`, `grass`, or `rock`.
    pub kind: String,
    /// Optional asset-manifest ids. Empty means the built-in mesh for `kind`.
    pub ids: Vec<String>,
    /// Instances per hectare before the cluster test.
    pub density_per_ha: f32,
    /// Altitude window, meters.
    pub altitude: [f32; 2],
    /// Reject steeper than this. 0 is flat, 1 is vertical.
    pub max_slope: f32,
    /// Closest the instance may sit to the road centreline, meters.
    pub min_road_m: f32,
    /// Farthest it is placed from the centreline, meters.
    pub max_road_m: f32,
    /// Uniform scale range.
    pub scale: [f32; 2],
    /// Random yaw around Y.
    pub random_yaw: bool,
    /// Base yaw in degrees around Y when `random_yaw` is false (e.g. prevailing wind bearing).
    pub wind_yaw_deg: f32,
    /// Symmetric ±yaw jitter in degrees around `wind_yaw_deg` when `random_yaw` is false.
    pub yaw_jitter_deg: f32,
    /// Tip the instance a little with the slope.
    pub tilt_to_slope: bool,
    /// 0 scatters evenly. 1 keeps only the densest noise peaks.
    pub cluster: f32,
    /// Cluster noise frequency, cycles per meter.
    pub cluster_frequency: f32,
    /// Layer seed, mixed with the theme seed and the chunk.
    pub seed: u32,
    /// MultiMesh visibility end, meters.
    pub visibility_m: f32,
}

/// Crowd climate and whether snow weather becomes dust.
#[derive(Clone, Debug)]
pub struct Climate {
    /// `"temperate"` or `"hot"`. Elevation can still raise `"cold"`.
    pub base: String,
    /// Alpine crowds turn cold at this elevation, metres. `None` never does.
    pub cold_above_m: Option<f32>,
    /// Desert snow weather paints dust instead of snow cover.
    pub snow_becomes_dust: bool,
}

/// Distant skyline recipe.
#[derive(Clone, Debug)]
pub struct Horizon {
    /// `"amphitheatre"`, `"mesa_volcano"`, `"ridge"`, or `"none"`.
    pub kind: String,
    /// Hero mesh id. Empty when the skyline has no hero.
    pub hero_id: String,
    /// Hero uniform scale. Alpine Mount Penguin sits near 4.4.
    pub hero_scale: f32,
    /// Massif mesh ids framing the hero.
    pub massif_ids: Vec<String>,
    /// Inner massif ring count.
    pub inner_ring: u32,
    /// Outer massif ring count.
    pub outer_ring: u32,
    /// Desert caldera volcano and plume.
    pub has_volcano: bool,
    /// Compass direction of the horizon peak, radians from +X toward +Z.
    pub bearing_rad: f32,
}

/// Water tint and shoreline kit ids.
#[derive(Clone, Debug)]
pub struct Water {
    /// Deep / centre water colour, 0..1 RGB.
    pub deep_color: [f32; 3],
    /// Bank water colour, 0..1 RGB.
    pub bank_color: [f32; 3],
    /// Dock tree mesh id.
    pub dock_tree_id: String,
    /// Companion bank tree for river docks; empty uses the legacy willow or oasis pair.
    pub dock_tree_pair_id: String,
    /// Shore reed mesh id.
    pub shore_reed_id: String,
}

/// One altitude window and its ride-music palette spec.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MusicAltitudeBand {
    /// Inclusive lower bound in metres; `None` means unbounded below.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub min_m: Option<f32>,
    /// Exclusive upper bound in metres; `None` means unbounded above.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub max_m: Option<f32>,
    /// Music palette spec (`silent`, a legacy course mood, or comma-separated granular moods).
    pub music: String,
}

const GRANULAR_MOODS: &[&str] = &[
    "still", "village", "bright", "whimsy", "cruise", "drive", "heroic", "chase", "void",
];

const LEGACY_COURSE_MOODS: &[&str] = &["solitary", "cruising", "energetic"];

const TRACK_SPEC_PREFIX: &str = "track:";

fn is_valid_track_music_spec(trimmed: &str) -> bool {
    if trimmed.len() < TRACK_SPEC_PREFIX.len() {
        return false;
    }
    if !trimmed
        .as_bytes()
        .get(..TRACK_SPEC_PREFIX.len())
        .is_some_and(|prefix| prefix.eq_ignore_ascii_case(TRACK_SPEC_PREFIX.as_bytes()))
    {
        return false;
    }
    let filename = trimmed[TRACK_SPEC_PREFIX.len()..].trim();
    if filename.is_empty()
        || filename.contains('/')
        || filename.contains('\\')
        || filename.contains("..")
    {
        return false;
    }
    let lower_name = filename.to_ascii_lowercase();
    let allowed_ext = [".mp3", ".ogg", ".wav"];
    if !allowed_ext.iter().any(|ext| lower_name.ends_with(ext)) {
        return false;
    }
    let ext_len = 4;
    let stem = &filename[..filename.len() - ext_len];
    !stem.is_empty()
}

/// `true` when `spec` is a valid theme music palette string.
pub fn is_valid_music_spec(spec: &str) -> bool {
    let trimmed = spec.trim();
    if trimmed.is_empty() {
        return false;
    }
    if !trimmed.contains(',') {
        let token = trimmed.to_ascii_lowercase();
        return token == "silent"
            || LEGACY_COURSE_MOODS.contains(&token.as_str())
            || GRANULAR_MOODS.contains(&token.as_str())
            || is_valid_track_music_spec(trimmed);
    }
    let tokens: Vec<&str> = trimmed.split(',').map(str::trim).collect();
    if tokens.is_empty() || tokens.iter().any(|token| token.is_empty()) {
        return false;
    }
    tokens.iter().all(|token| {
        let lower = token.to_ascii_lowercase();
        GRANULAR_MOODS.contains(&lower.as_str())
    })
}

/// Reject non-finite bounds, inverted windows, and invalid music specs.
pub fn validate_music_altitude_bands(bands: &[MusicAltitudeBand]) -> Result<(), String> {
    for (index, band) in bands.iter().enumerate() {
        if let Some(min) = band.min_m
            && !min.is_finite()
        {
            return Err(format!("audio.music_altitude[{index}] min_m is not finite"));
        }
        if let Some(max) = band.max_m
            && !max.is_finite()
        {
            return Err(format!("audio.music_altitude[{index}] max_m is not finite"));
        }
        if let (Some(min), Some(max)) = (band.min_m, band.max_m)
            && min >= max
        {
            return Err(format!(
                "audio.music_altitude[{index}] min_m must be less than max_m"
            ));
        }
        if !is_valid_music_spec(&band.music) {
            return Err(format!(
                "audio.music_altitude[{index}] music spec is invalid"
            ));
        }
    }
    Ok(())
}

/// Ambience bed and loop ids.
#[derive(Clone, Debug)]
pub struct Audio {
    /// Bed profile id: `"alpine"`, `"desert"`, or `"tropical"`.
    pub ambience: String,
    /// Wind / breeze loop id.
    pub wind_loop: String,
    /// Birds or insects loop id.
    pub extra_loop: String,
    /// Altitude bands that pick ride-music palette specs.
    pub music_altitude: Vec<MusicAltitudeBand>,
}

/// Course-linter caps that belong to the biome.
#[derive(Clone, Debug)]
pub struct Lint {
    /// Straight-run cap, metres.
    pub max_straight_m: f32,
}

/// Atmosphere look extras that `look_for` currently hardcodes by theme name.
///
/// Sky, sun, and fog stay on [`Theme`]. These are the remaining Look numbers.
#[derive(Clone, Debug)]
pub struct AtmosphereLook {
    /// Ambient fill colour, 0..1 RGB.
    pub ambient_color: [f32; 3],
    /// Ambient fill energy.
    pub ambient: f32,
    /// Lit cloud colour.
    pub cloud_lit: [f32; 3],
    /// Shadowed cloud colour.
    pub cloud_shadow: [f32; 3],
    /// Cloud opacity.
    pub cloud_opacity: f32,
    /// Valley cloud opacity.
    pub valley_cloud_opacity: f32,
    /// Cloud coverage.
    pub cloud_coverage: f32,
    /// Cloud density.
    pub cloud_density: f32,
    /// Cloud wind, metres per second.
    pub cloud_wind_mps: [f32; 2],
}

/// One auto-placement row from the theme JSON `landmarks` array.
#[derive(Clone, Debug)]
pub struct ThemeLandmark {
    /// Composer id (`village`, `barn`, …).
    pub id: String,
    /// When false, the row suppresses a default of the same id.
    pub enabled: bool,
    /// Footprint radius, metres.
    pub footprint_m: f32,
    /// Preferred distance from the road, metres.
    pub road_m: f32,
    /// Site kind name (`straight`, `valley`, `bend`, …).
    pub site: String,
    /// Placement rarity weight.
    pub rarity: f32,
    /// True when the composer spans the road.
    pub spans_road: bool,
}

#[derive(Deserialize)]
struct ThemeFile {
    name: String,
    seed: u32,
    sky: SkyFile,
    sun: SunFile,
    fog: FogFile,
    ground: Vec<GroundFile>,
    scatter: Vec<ScatterFile>,
    /// Old files still carry this. It is ignored; a ring of triangles is not
    /// a mountain range. Present so a leftover section is not a parse error.
    #[serde(default)]
    backdrop: serde_json::Value,
    #[serde(default)]
    relief: ReliefFile,
    #[serde(default)]
    label: Option<String>,
    #[serde(default)]
    climate: Option<ClimateFile>,
    #[serde(default)]
    ground_style: Option<String>,
    #[serde(default)]
    verge_color: Option<[f32; 3]>,
    #[serde(default)]
    road_wear: Option<u8>,
    #[serde(default)]
    trail_tint: Option<String>,
    #[serde(default)]
    horizon: Option<HorizonFile>,
    #[serde(default)]
    water: Option<WaterFile>,
    #[serde(default)]
    audio: Option<AudioFile>,
    #[serde(default)]
    lint: Option<LintFile>,
    #[serde(default)]
    atmosphere: Option<AtmosphereFile>,
    #[serde(default)]
    start_arch_id: Option<String>,
    #[serde(default)]
    sign_style: Option<String>,
    #[serde(default)]
    landmarks: Vec<LandmarkFile>,
}

#[derive(Deserialize, Default)]
struct ClimateFile {
    #[serde(default)]
    base: Option<String>,
    #[serde(default)]
    cold_above_m: Option<f32>,
    #[serde(default)]
    snow_becomes_dust: Option<bool>,
}

#[derive(Deserialize, Default)]
struct HorizonFile {
    #[serde(default)]
    kind: Option<String>,
    #[serde(default)]
    hero_id: Option<String>,
    #[serde(default)]
    hero_scale: Option<f32>,
    #[serde(default)]
    massif_ids: Option<Vec<String>>,
    #[serde(default)]
    inner_ring: Option<u32>,
    #[serde(default)]
    outer_ring: Option<u32>,
    #[serde(default)]
    has_volcano: Option<bool>,
    #[serde(default)]
    bearing_rad: Option<f32>,
}

#[derive(Deserialize, Default)]
struct WaterFile {
    #[serde(default)]
    deep_color: Option<[f32; 3]>,
    #[serde(default)]
    bank_color: Option<[f32; 3]>,
    #[serde(default)]
    dock_tree_id: Option<String>,
    #[serde(default)]
    dock_tree_pair_id: Option<String>,
    #[serde(default)]
    shore_reed_id: Option<String>,
}

#[derive(Deserialize, Default)]
struct AudioFile {
    #[serde(default)]
    ambience: Option<String>,
    #[serde(default)]
    wind_loop: Option<String>,
    #[serde(default)]
    extra_loop: Option<String>,
    #[serde(default)]
    music_altitude: Option<Vec<MusicAltitudeBand>>,
}

#[derive(Deserialize, Default)]
struct LintFile {
    #[serde(default)]
    max_straight_m: Option<f32>,
}

#[derive(Deserialize, Default)]
struct AtmosphereFile {
    #[serde(default)]
    ambient_color: Option<[f32; 3]>,
    #[serde(default)]
    ambient: Option<f32>,
    #[serde(default)]
    cloud_lit: Option<[f32; 3]>,
    #[serde(default)]
    cloud_shadow: Option<[f32; 3]>,
    #[serde(default)]
    cloud_opacity: Option<f32>,
    #[serde(default)]
    valley_cloud_opacity: Option<f32>,
    #[serde(default)]
    cloud_coverage: Option<f32>,
    #[serde(default)]
    cloud_density: Option<f32>,
    #[serde(default)]
    cloud_wind_mps: Option<[f32; 2]>,
}

#[derive(Deserialize)]
struct LandmarkFile {
    id: String,
    #[serde(default = "default_landmark_enabled")]
    enabled: bool,
    footprint_m: f32,
    road_m: f32,
    site: String,
    #[serde(default = "default_landmark_rarity")]
    rarity: f32,
    #[serde(default)]
    spans_road: bool,
}

fn default_landmark_enabled() -> bool {
    true
}

fn default_landmark_rarity() -> f32 {
    1.0
}

#[derive(Deserialize)]
struct SkyFile {
    top: [f32; 3],
    horizon: [f32; 3],
    ground_horizon: [f32; 3],
    ground_bottom: [f32; 3],
    curve: f32,
    energy: f32,
    #[serde(default)]
    panorama: String,
}

#[derive(Deserialize)]
struct SunFile {
    pitch: f32,
    yaw: f32,
    energy: f32,
    color: [f32; 3],
    shadow_distance: f32,
}

#[derive(Deserialize)]
struct FogFile {
    density: f32,
    aerial: f32,
    color: [f32; 3],
    energy: f32,
}

#[derive(Deserialize)]
struct GroundFile {
    name: String,
    color: [f32; 3],
    #[serde(default)]
    texture: String,
    #[serde(default)]
    normal: String,
    altitude: [f32; 2],
    slope: [f32; 2],
    blend: f32,
}

#[derive(Deserialize)]
struct ScatterFile {
    kind: String,
    #[serde(default)]
    ids: Vec<String>,
    density_per_ha: f32,
    altitude: [f32; 2],
    max_slope: f32,
    min_road_m: f32,
    max_road_m: f32,
    scale: [f32; 2],
    random_yaw: bool,
    #[serde(default)]
    wind_yaw_deg: f32,
    #[serde(default)]
    yaw_jitter_deg: f32,
    tilt_to_slope: bool,
    cluster: f32,
    cluster_frequency: f32,
    seed: u32,
    visibility_m: f32,
}

#[derive(Deserialize, Default)]
struct ReliefFile {
    #[serde(default)]
    amplitude_m: Option<f32>,
    #[serde(default)]
    wavelength_m: Option<f32>,
    #[serde(default)]
    octaves: Option<u32>,
    #[serde(default)]
    snow_line_m: Option<f32>,
    #[serde(default)]
    terraced: Option<bool>,
    #[serde(default)]
    terrace_m: Option<f32>,
    #[serde(default)]
    side_m: Option<f32>,
    #[serde(default)]
    valley_floor_m: Option<f32>,
    #[serde(default)]
    foothill_rise_m: Option<f32>,
}

impl Theme {
    /// Alpine morning used when the file is missing or invalid.
    pub fn builtin() -> Self {
        Self::parse(Self::shipped_json("alpine").expect("built-in alpine theme is embedded"))
            .expect("built-in alpine theme is valid")
    }

    /// Parse and validate theme JSON.
    pub fn parse(text: &str) -> Result<Self, String> {
        let file: ThemeFile = serde_json::from_str(text).map_err(|error| error.to_string())?;
        validate(&file)?;
        let defaults = crate::relief::Relief::default();
        let file_relief = file.relief;
        let _old_backdrop = file.backdrop;
        let name_defaults = NameDefaults::for_name(&file.name);
        Ok(Self {
            name: file.name,
            seed: file.seed,
            sky: SkyLook {
                top: file.sky.top,
                horizon: file.sky.horizon,
                ground_horizon: file.sky.ground_horizon,
                ground_bottom: file.sky.ground_bottom,
                curve: file.sky.curve,
                energy: file.sky.energy,
                panorama: file.sky.panorama,
            },
            sun: SunLook {
                pitch: file.sun.pitch,
                yaw: file.sun.yaw,
                energy: file.sun.energy,
                color: file.sun.color,
                shadow_distance: file.sun.shadow_distance,
            },
            fog: FogLook {
                density: file.fog.density,
                aerial: file.fog.aerial,
                color: file.fog.color,
                energy: file.fog.energy,
            },
            ground: file
                .ground
                .into_iter()
                .map(|layer| GroundLayer {
                    name: layer.name,
                    color: layer.color,
                    texture: layer.texture,
                    normal: layer.normal,
                    altitude: layer.altitude,
                    slope: layer.slope,
                    blend: layer.blend,
                })
                .collect(),
            scatter: file
                .scatter
                .into_iter()
                .map(|layer| ScatterLayer {
                    kind: layer.kind,
                    ids: layer.ids,
                    density_per_ha: layer.density_per_ha,
                    altitude: layer.altitude,
                    max_slope: layer.max_slope,
                    min_road_m: layer.min_road_m.max(ROAD_KEEP_OUT_M),
                    max_road_m: layer.max_road_m,
                    scale: layer.scale,
                    random_yaw: layer.random_yaw,
                    wind_yaw_deg: layer.wind_yaw_deg,
                    yaw_jitter_deg: layer.yaw_jitter_deg.clamp(0.0, 180.0),
                    tilt_to_slope: layer.tilt_to_slope,
                    cluster: layer.cluster.clamp(0.0, 1.0),
                    cluster_frequency: layer.cluster_frequency,
                    seed: layer.seed,
                    visibility_m: layer.visibility_m,
                })
                .collect(),
            relief: crate::relief::Relief {
                amplitude_m: file_relief
                    .amplitude_m
                    .unwrap_or(defaults.amplitude_m)
                    .clamp(0.0, 800.0),
                wavelength_m: file_relief
                    .wavelength_m
                    .unwrap_or(defaults.wavelength_m)
                    .clamp(400.0, 4_000.0),
                octaves: file_relief.octaves.unwrap_or(defaults.octaves).clamp(1, 5),
                snow_line_m: file_relief.snow_line_m.unwrap_or(defaults.snow_line_m),
                terraced: file_relief.terraced.unwrap_or(false),
                terrace_m: file_relief
                    .terrace_m
                    .unwrap_or(defaults.terrace_m)
                    .clamp(8.0, 120.0),
                rise_near_m: defaults.rise_near_m,
                rise_far_m: defaults.rise_far_m,
                side_m: file_relief
                    .side_m
                    .unwrap_or(defaults.side_m)
                    .clamp(0.0, 80.0),
                valley_floor_m: file_relief.valley_floor_m.filter(|v| v.is_finite()),
                foothill_rise_m: file_relief
                    .foothill_rise_m
                    .unwrap_or(defaults.foothill_rise_m)
                    .max(20.0),
            },
            label: file.label.unwrap_or(name_defaults.label),
            climate: resolve_climate(file.climate, &name_defaults.climate),
            ground_style: file.ground_style.unwrap_or(name_defaults.ground_style),
            verge_color: file.verge_color.unwrap_or(name_defaults.verge_color),
            road_wear: file.road_wear.unwrap_or(name_defaults.road_wear),
            trail_tint: file.trail_tint.unwrap_or(name_defaults.trail_tint),
            horizon: resolve_horizon(file.horizon, name_defaults.horizon),
            water: resolve_water(file.water, name_defaults.water),
            audio: resolve_audio(file.audio, name_defaults.audio),
            lint: Lint {
                max_straight_m: file
                    .lint
                    .and_then(|lint| lint.max_straight_m)
                    .unwrap_or(name_defaults.lint.max_straight_m),
            },
            atmosphere: resolve_atmosphere(file.atmosphere, name_defaults.atmosphere),
            start_arch_id: file
                .start_arch_id
                .map(|id| id.trim().to_string())
                .filter(|id| !id.is_empty())
                .unwrap_or_else(|| DEFAULT_START_ARCH_ID.to_string()),
            sign_style: file
                .sign_style
                .map(|style| style.trim().to_string())
                .filter(|style| !style.is_empty())
                .unwrap_or_else(|| DEFAULT_SIGN_STYLE.to_string()),
            landmarks: file
                .landmarks
                .into_iter()
                .map(|entry| ThemeLandmark {
                    id: entry.id,
                    enabled: entry.enabled,
                    footprint_m: entry.footprint_m,
                    road_m: entry.road_m,
                    site: entry.site,
                    rarity: entry.rarity,
                    spans_road: entry.spans_road,
                })
                .collect(),
        })
    }

    /// Start/finish arch asset id, falling back to `"pp_start_arch"` when empty.
    pub fn start_arch_id(&self) -> &str {
        let id = self.start_arch_id.trim();
        if id.is_empty() {
            DEFAULT_START_ARCH_ID
        } else {
            id
        }
    }

    /// Roadside sign material style, falling back to `"wood"` when empty.
    pub fn sign_style(&self) -> &str {
        let style = self.sign_style.trim();
        if style.is_empty() {
            DEFAULT_SIGN_STYLE
        } else {
            style
        }
    }

    /// Normalised road wear in `0.0..=1.0` (`road_wear == 1` -> `0.0`, `10` -> `1.0`).
    #[must_use]
    pub fn road_wear_unit(&self) -> f32 {
        let clamped = self.road_wear.clamp(MIN_ROAD_WEAR, MAX_ROAD_WEAR);
        f32::from(clamped - MIN_ROAD_WEAR) / f32::from(MAX_ROAD_WEAR - MIN_ROAD_WEAR)
    }
}

struct NameDefaults {
    label: String,
    climate: Climate,
    ground_style: String,
    verge_color: [f32; 3],
    road_wear: u8,
    trail_tint: String,
    horizon: Horizon,
    water: Water,
    audio: Audio,
    lint: Lint,
    atmosphere: AtmosphereLook,
}

impl NameDefaults {
    fn for_name(name: &str) -> Self {
        let water = Water {
            deep_color: [0.192, 0.463, 0.533],
            bank_color: [0.282, 0.557, 0.588],
            dock_tree_id: if name == "desert" {
                "pp_palm_oasis_2".to_string()
            } else {
                "pp_willow_2".to_string()
            },
            dock_tree_pair_id: String::new(),
            shore_reed_id: "pp_reeds".to_string(),
        };
        let audio = if name == "desert" {
            Audio {
                ambience: "desert".to_string(),
                wind_loop: "desert-wind".to_string(),
                extra_loop: "desert-insects".to_string(),
                music_altitude: Vec::new(),
            }
        } else {
            Audio {
                ambience: "alpine".to_string(),
                wind_loop: "alpine-breeze".to_string(),
                extra_loop: "alpine-birds".to_string(),
                music_altitude: Vec::new(),
            }
        };
        match name {
            "alpine" => Self {
                label: "Alpine".to_string(),
                climate: Climate {
                    base: "temperate".to_string(),
                    cold_above_m: Some(180.0),
                    snow_becomes_dust: false,
                },
                ground_style: "alpine_meadow".to_string(),
                verge_color: [0.49, 0.46, 0.39],
                road_wear: DEFAULT_ROAD_WEAR,
                trail_tint: "default".to_string(),
                horizon: Horizon {
                    kind: "amphitheatre".to_string(),
                    hero_id: "pp_mount_penguin".to_string(),
                    hero_scale: 4.4,
                    massif_ids: vec![
                        "pp_massif_wall".to_string(),
                        "pp_massif_cirque".to_string(),
                        "pp_massif_ridge".to_string(),
                        "pp_massif_horn".to_string(),
                    ],
                    inner_ring: 9,
                    outer_ring: 10,
                    has_volcano: false,
                    bearing_rad: default_horizon_bearing_rad("alpine"),
                },
                water,
                audio,
                lint: Lint {
                    max_straight_m: 950.0,
                },
                atmosphere: alpine_atmosphere(),
            },
            "desert" => Self {
                label: "Desert".to_string(),
                climate: Climate {
                    base: "hot".to_string(),
                    cold_above_m: None,
                    snow_becomes_dust: true,
                },
                ground_style: "desert_sand".to_string(),
                verge_color: [0.66, 0.53, 0.39],
                road_wear: 8,
                trail_tint: "desert".to_string(),
                horizon: Horizon {
                    kind: "mesa_volcano".to_string(),
                    hero_id: String::new(),
                    hero_scale: 0.0,
                    massif_ids: Vec::new(),
                    inner_ring: 0,
                    outer_ring: 0,
                    has_volcano: true,
                    bearing_rad: default_horizon_bearing_rad("desert"),
                },
                water,
                audio,
                lint: Lint {
                    max_straight_m: 2_500.0,
                },
                atmosphere: desert_atmosphere(),
            },
            "farmland" => Self {
                label: "Farmland".to_string(),
                climate: Climate {
                    base: "temperate".to_string(),
                    cold_above_m: None,
                    snow_becomes_dust: false,
                },
                ground_style: "farmland_crops".to_string(),
                verge_color: [0.55, 0.47, 0.35],
                road_wear: 7,
                trail_tint: "default".to_string(),
                horizon: Horizon {
                    kind: "none".to_string(),
                    hero_id: String::new(),
                    hero_scale: 0.0,
                    massif_ids: Vec::new(),
                    inner_ring: 0,
                    outer_ring: 0,
                    has_volcano: false,
                    bearing_rad: default_horizon_bearing_rad("farmland"),
                },
                water,
                audio,
                lint: Lint {
                    max_straight_m: 2_500.0,
                },
                atmosphere: farmland_atmosphere(),
            },
            _ => Self {
                label: display_label(name),
                climate: Climate {
                    base: "temperate".to_string(),
                    cold_above_m: None,
                    snow_becomes_dust: false,
                },
                ground_style: "alpine_meadow".to_string(),
                verge_color: [0.49, 0.46, 0.39],
                road_wear: DEFAULT_ROAD_WEAR,
                trail_tint: "default".to_string(),
                horizon: Horizon {
                    kind: "ridge".to_string(),
                    hero_id: "pp_ridge_hero_peak".to_string(),
                    hero_scale: 3.1,
                    massif_ids: Vec::new(),
                    inner_ring: 0,
                    outer_ring: 0,
                    has_volcano: false,
                    bearing_rad: default_horizon_bearing_rad(name),
                },
                water,
                audio,
                lint: Lint {
                    max_straight_m: 1_500.0,
                },
                atmosphere: alpine_atmosphere(),
            },
        }
    }
}

fn display_label(name: &str) -> String {
    name.split('_')
        .filter(|part| !part.is_empty())
        .map(|part| {
            let mut chars = part.chars();
            match chars.next() {
                None => String::new(),
                Some(first) => first
                    .to_uppercase()
                    .chain(chars.flat_map(char::to_lowercase))
                    .collect(),
            }
        })
        .collect::<Vec<_>>()
        .join(" ")
}

fn alpine_atmosphere() -> AtmosphereLook {
    AtmosphereLook {
        ambient_color: [0.20, 0.28, 0.38],
        ambient: 0.92,
        cloud_lit: [0.95, 0.97, 0.99],
        cloud_shadow: [0.71, 0.80, 0.86],
        cloud_opacity: 0.90,
        valley_cloud_opacity: 0.22,
        cloud_coverage: 0.16,
        cloud_density: 0.34,
        cloud_wind_mps: [14.0, -6.0],
    }
}

fn desert_atmosphere() -> AtmosphereLook {
    AtmosphereLook {
        ambient_color: [0.47, 0.29, 0.24],
        ambient: 0.88,
        cloud_lit: [0.96, 0.93, 0.88],
        cloud_shadow: [0.80, 0.74, 0.68],
        cloud_opacity: 0.30,
        valley_cloud_opacity: 0.0,
        cloud_coverage: 0.08,
        cloud_density: 0.24,
        cloud_wind_mps: [18.0, -7.0],
    }
}

fn farmland_atmosphere() -> AtmosphereLook {
    AtmosphereLook {
        ambient_color: [0.24, 0.34, 0.44],
        ambient: 0.90,
        cloud_lit: [0.96, 0.96, 0.94],
        cloud_shadow: [0.74, 0.80, 0.86],
        cloud_opacity: 0.84,
        valley_cloud_opacity: 0.0,
        cloud_coverage: 0.18,
        cloud_density: 0.36,
        cloud_wind_mps: [16.0, -5.0],
    }
}

fn resolve_climate(file: Option<ClimateFile>, defaults: &Climate) -> Climate {
    let Some(file) = file else {
        return defaults.clone();
    };
    Climate {
        base: file.base.unwrap_or_else(|| defaults.base.clone()),
        cold_above_m: file.cold_above_m.or(defaults.cold_above_m),
        snow_becomes_dust: file.snow_becomes_dust.unwrap_or(defaults.snow_becomes_dust),
    }
}

fn resolve_horizon(file: Option<HorizonFile>, defaults: Horizon) -> Horizon {
    let Some(file) = file else {
        return defaults;
    };
    Horizon {
        kind: file.kind.unwrap_or(defaults.kind),
        hero_id: file.hero_id.unwrap_or(defaults.hero_id),
        hero_scale: file.hero_scale.unwrap_or(defaults.hero_scale),
        massif_ids: file.massif_ids.unwrap_or(defaults.massif_ids),
        inner_ring: file.inner_ring.unwrap_or(defaults.inner_ring),
        outer_ring: file.outer_ring.unwrap_or(defaults.outer_ring),
        has_volcano: file.has_volcano.unwrap_or(defaults.has_volcano),
        bearing_rad: file.bearing_rad.unwrap_or(defaults.bearing_rad),
    }
}

fn default_horizon_bearing_rad(name: &str) -> f32 {
    match name {
        "desert" => 3.6,
        "alpine" => 0.7,
        _ => 1.2,
    }
}

fn resolve_water(file: Option<WaterFile>, defaults: Water) -> Water {
    let Some(file) = file else {
        return defaults;
    };
    Water {
        deep_color: file.deep_color.unwrap_or(defaults.deep_color),
        bank_color: file.bank_color.unwrap_or(defaults.bank_color),
        dock_tree_id: file.dock_tree_id.unwrap_or(defaults.dock_tree_id),
        dock_tree_pair_id: file.dock_tree_pair_id.unwrap_or(defaults.dock_tree_pair_id),
        shore_reed_id: file.shore_reed_id.unwrap_or(defaults.shore_reed_id),
    }
}

fn normalize_music_spec(spec: &str) -> String {
    let trimmed = spec.trim();
    if !trimmed.contains(',') {
        return trimmed.to_ascii_lowercase();
    }
    trimmed
        .split(',')
        .map(|token| token.trim().to_ascii_lowercase())
        .collect::<Vec<_>>()
        .join(",")
}

fn resolve_music_altitude_bands(
    file: Option<Vec<MusicAltitudeBand>>,
    defaults: &[MusicAltitudeBand],
) -> Vec<MusicAltitudeBand> {
    let Some(bands) = file else {
        return defaults.to_vec();
    };
    bands
        .into_iter()
        .map(|band| MusicAltitudeBand {
            min_m: band.min_m,
            max_m: band.max_m,
            music: normalize_music_spec(&band.music),
        })
        .collect()
}

fn resolve_audio(file: Option<AudioFile>, defaults: Audio) -> Audio {
    let Some(file) = file else {
        return defaults;
    };
    Audio {
        ambience: file.ambience.unwrap_or(defaults.ambience),
        wind_loop: file.wind_loop.unwrap_or(defaults.wind_loop),
        extra_loop: file.extra_loop.unwrap_or(defaults.extra_loop),
        music_altitude: resolve_music_altitude_bands(file.music_altitude, &defaults.music_altitude),
    }
}

fn resolve_atmosphere(file: Option<AtmosphereFile>, defaults: AtmosphereLook) -> AtmosphereLook {
    let Some(file) = file else {
        return defaults;
    };
    AtmosphereLook {
        ambient_color: file.ambient_color.unwrap_or(defaults.ambient_color),
        ambient: file.ambient.unwrap_or(defaults.ambient),
        cloud_lit: file.cloud_lit.unwrap_or(defaults.cloud_lit),
        cloud_shadow: file.cloud_shadow.unwrap_or(defaults.cloud_shadow),
        cloud_opacity: file.cloud_opacity.unwrap_or(defaults.cloud_opacity),
        valley_cloud_opacity: file
            .valley_cloud_opacity
            .unwrap_or(defaults.valley_cloud_opacity),
        cloud_coverage: file.cloud_coverage.unwrap_or(defaults.cloud_coverage),
        cloud_density: file.cloud_density.unwrap_or(defaults.cloud_density),
        cloud_wind_mps: file.cloud_wind_mps.unwrap_or(defaults.cloud_wind_mps),
    }
}

fn validate(file: &ThemeFile) -> Result<(), String> {
    if file.name.trim().is_empty() {
        return Err("theme name is empty".to_string());
    }
    if file.ground.is_empty() {
        return Err("theme has no ground layers".to_string());
    }
    for layer in &file.ground {
        check_window(&layer.name, "altitude", layer.altitude)?;
        check_window(&layer.name, "slope", layer.slope)?;
        if layer.blend < 0.0 {
            return Err(format!("{} blend is negative", layer.name));
        }
    }
    for layer in &file.scatter {
        if layer.kind.trim().is_empty() {
            return Err("scatter kind is empty".to_string());
        }
        if layer.density_per_ha < 0.0 {
            return Err(format!("{} density is negative", layer.kind));
        }
        check_window(&layer.kind, "altitude", layer.altitude)?;
        if layer.min_road_m < 0.0 || layer.max_road_m < layer.min_road_m {
            return Err(format!("{} road distance range is invalid", layer.kind));
        }
        if layer.scale[0] <= 0.0 || layer.scale[1] < layer.scale[0] {
            return Err(format!("{} scale range is invalid", layer.kind));
        }
        if layer.visibility_m <= 0.0 {
            return Err(format!("{} visibility is not positive", layer.kind));
        }
    }
    for landmark in &file.landmarks {
        if landmark.id.trim().is_empty() {
            return Err("landmark id is empty".to_string());
        }
        if landmark.footprint_m < 0.0 || landmark.road_m < 0.0 {
            return Err(format!("{} landmark distances are negative", landmark.id));
        }
        if landmark.rarity < 0.0 {
            return Err(format!("{} landmark rarity is negative", landmark.id));
        }
    }
    if let Some(amplitude) = file.relief.amplitude_m
        && !(0.0..=800.0).contains(&amplitude)
    {
        return Err("relief amplitude is out of range".to_string());
    }
    if let Some(wear) = file.road_wear
        && !(MIN_ROAD_WEAR..=MAX_ROAD_WEAR).contains(&wear)
    {
        return Err(format!(
            "road_wear must be between {MIN_ROAD_WEAR} and {MAX_ROAD_WEAR}"
        ));
    }
    if let Some(audio) = &file.audio
        && let Some(bands) = &audio.music_altitude
    {
        validate_music_altitude_bands(bands)?;
    }
    Ok(())
}

fn check_window(name: &str, label: &str, window: [f32; 2]) -> Result<(), String> {
    if window[1] < window[0] {
        Err(format!("{name} {label} range is inverted"))
    } else {
        Ok(())
    }
}

#[cfg(test)]
#[path = "theme_tests.rs"]
mod tests;
