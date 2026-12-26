//! Ride phase and the course the rider picked.
//!
//! A new session still starts [`RidePhase::Riding`] so an existing game keeps
//! moving. The title screen calls [`crate::Session::hold_at_start`] and later
//! [`crate::Session::begin_ride`].

use std::collections::{HashMap, HashSet};
use std::env;
use std::fs;
use std::path::PathBuf;
use std::str::FromStr;
use std::sync::Arc;
use std::sync::mpsc::{self, Receiver};
use std::sync::{Mutex, OnceLock};
use std::thread::JoinHandle;

use pp_course::{
    Course, CourseMeta, PathSample, badge_id_for, catalog_builtin_for, catalog_order_for,
    is_route_id, layout_seed_for, records_key_for,
};
use pp_routegen::{EndlessRoute, RouteSpec, Terrain, TerrainPreset, generate, generate_organic};
use serde::de::{self, Deserializer};
use serde::ser::{SerializeMap, Serializer};
use serde::{Deserialize, Serialize};

/// Where the ride is on the title screen, on the road, or on the summary.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RidePhase {
    /// At the start line. The trainer and the dashboard stay live.
    ///
    /// Distance, the ride clock, laps, and the summary do not advance, and
    /// the trainer is held at grade 0.
    Ready,
    /// The ride clock is running.
    Riding,
    /// [`crate::Session::end_ride`] has frozen the summary.
    Ended,
}

/// A route loaded from a JSON file (`res://routes/` or `user://routes/`).
#[derive(Clone, Debug)]
pub struct RouteEntry {
    /// Stable slug derived from folder or file stem (e.g. `"valley_loop"`).
    pub id: String,
    /// Validated course geometry and metadata.
    pub course: Course,
    /// Original route JSON when the entry was parsed from a file.
    ///
    /// The host sends this text in multiplayer when the course is custom.
    pub route_json: Option<String>,
    /// True when loaded from the user's custom routes directory.
    pub user_route: bool,
}

/// A JSON route, or a generated route.
///
/// Which closed-loop generator rebuilds a saved generated ride.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum GeneratedGeometry {
    /// Locked v1 [`generate`] fingerprints.
    #[default]
    V1,
    /// Lint-clean [`generate_organic`] routes from the generator card.
    Organic,
}

/// Stored in the settings file. A missing key loads as [`Self::json_route`]
/// `"penguin_pass"`. Folder-scanned loops, including shipped built-in ids, use
/// [`Self::Custom`] as the JSON-route representation ([`Self::json_route`]).
/// Settings strings stay the folder ids.
#[derive(Clone, Debug, PartialEq)]
pub enum CourseChoice {
    /// A JSON route (folder name under `routes/`), including shipped built-in ids.
    ///
    /// [`Self::json_route`] constructs this variant.
    Custom {
        /// Route id (e.g. `valley_loop` or `penguin_pass`).
        id: String,
    },
    /// A route from `pp-routegen`.
    Generated {
        /// Terrain preset.
        terrain: TerrainPreset,
        /// Target length, in kilometres. The generator accepts 2 to 100.
        distance_km: u16,
        /// Seed. The same seed and distance rebuild the same road.
        seed: u64,
        /// Theme file stem (`alpine`, `desert`, `farmland`).
        theme: String,
        /// v1 or organic generator.
        geometry: GeneratedGeometry,
    },
    /// Gravel and dirt on the same terrain plan, with steeper grade caps.
    Trail {
        /// Terrain preset (shape and theme).
        terrain: TerrainPreset,
        /// Target length, in kilometres.
        distance_km: u16,
        /// Seed. The same seed and distance rebuild the same trail.
        seed: u64,
        /// Theme file stem.
        theme: String,
        /// v1 or organic generator.
        geometry: GeneratedGeometry,
    },
    /// Seed-stable open road with no lap (`pp_routegen::EndlessRoute`).
    Endless {
        /// Seed. Same seed → same road forever.
        seed: u64,
    },
}

impl Default for CourseChoice {
    fn default() -> Self {
        Self::json_route("penguin_pass")
    }
}

/// A built-in loop, a generated course, or an endless centerline.
#[derive(Clone)]
pub(crate) enum BuiltRoad {
    Course(Box<Course>),
    Endless {
        route: Arc<EndlessRoute>,
        name: String,
        meta: CourseMeta,
    },
}

/// Route geometry built off the main thread. [`BuiltRoad`] wrapped for `Send` loading.
#[derive(Clone)]
pub struct PreparedRoad(pub(crate) BuiltRoad);

const _: () = {
    const fn assert_send<T: Send>() {}
    let _ = assert_send::<PreparedRoad>;
};

impl PreparedRoad {
    /// Loop or generated course, when this pick is not endless.
    #[must_use]
    pub fn course(&self) -> Option<&Course> {
        match &self.0 {
            BuiltRoad::Course(course) => Some(course.as_ref()),
            BuiltRoad::Endless { .. } => None,
        }
    }

    /// Endless centerline when the pick is [`CourseChoice::Endless`].
    #[must_use]
    pub fn endless_route(&self) -> Option<Arc<EndlessRoute>> {
        match &self.0 {
            BuiltRoad::Endless { route, .. } => Some(Arc::clone(route)),
            BuiltRoad::Course(_) => None,
        }
    }

    /// Theme id from course meta or endless meta (`alpine`, `desert`, `farmland`).
    #[must_use]
    pub fn theme_name(&self) -> &str {
        match &self.0 {
            BuiltRoad::Course(course) => course.theme(),
            BuiltRoad::Endless { meta, .. } => &meta.theme,
        }
    }

    /// True when the prepared road is an endless centerline.
    #[must_use]
    pub fn is_endless(&self) -> bool {
        matches!(self.0, BuiltRoad::Endless { .. })
    }
}

/// Build road geometry without installing it on a [`crate::Session`].
///
/// # Errors
///
/// Same errors as [`build_road`].
pub fn prepare_road(
    choice: &CourseChoice,
    reversed: bool,
    custom: &[RouteEntry],
) -> Result<PreparedRoad, String> {
    build_road(choice, reversed, custom).map(PreparedRoad)
}

impl CourseChoice {
    /// Default generator-card row in the course catalog.
    #[must_use]
    pub fn catalog_generator() -> Self {
        Self::Generated {
            terrain: TerrainPreset::Rolling,
            distance_km: 10,
            seed: 1,
            theme: "alpine".to_owned(),
            geometry: GeneratedGeometry::Organic,
        }
    }

    /// Locked v1 generated ride for tests and saved settings without `geometry`.
    #[must_use]
    pub fn generated_v1(terrain: TerrainPreset, distance_km: u16, seed: u64) -> Self {
        Self::Generated {
            terrain,
            distance_km,
            seed,
            theme: legacy_generated_theme(terrain),
            geometry: GeneratedGeometry::V1,
        }
    }

    /// Locked v1 gravel trail for saved settings and tests.
    #[must_use]
    pub fn trail_v1(terrain: TerrainPreset, distance_km: u16, seed: u64) -> Self {
        Self::Trail {
            terrain,
            distance_km,
            seed,
            theme: legacy_generated_theme(terrain),
            geometry: GeneratedGeometry::V1,
        }
    }

    /// Theme file stem.
    ///
    /// A JSON route reads [`Course::theme`] from the loaded pack.
    #[must_use]
    pub fn theme_name(&self) -> String {
        match self {
            Self::Generated { theme, .. } | Self::Trail { theme, .. } => theme.clone(),
            Self::Custom { id } => load_pack(id)
                .map(|course| course.theme().to_owned())
                .unwrap_or_else(|| "alpine".to_owned()),
            Self::Endless { .. } => "alpine".to_owned(),
        }
    }

    /// Short name for a menu row, such as `Penguin Pass` or `Desert 10 km`.
    #[must_use]
    pub fn label(&self) -> String {
        match self {
            Self::Custom { id } => load_pack(id)
                .map(|course| course.name().to_owned())
                .unwrap_or_else(|| id.replace('_', " ")),
            Self::Generated {
                terrain,
                distance_km,
                ..
            } => format!("{} {distance_km} km", terrain_title(*terrain)),
            Self::Trail {
                terrain,
                distance_km,
                ..
            } => format!("{} gravel {distance_km} km", terrain_title(*terrain)),
            Self::Endless { .. } => "Endless Road".to_owned(),
        }
    }

    /// [`Self::label`], with ` (Reverse)` appended when `reversed` is true.
    ///
    /// The menu row stays [`Self::label`]. The toast and the HUD use this so
    /// the active direction is visible.
    #[must_use]
    pub fn label_with_direction(&self, reversed: bool) -> String {
        let name = self.label();
        if reversed {
            format!("{name} (Reverse)")
        } else {
            name
        }
    }

    /// True when the course is ridden without pacing bots.
    ///
    /// A JSON route is solitary when the loaded pack sets [`Course::bots`]
    /// to false. Endless roads are always solitary.
    #[must_use]
    pub fn is_solitary(&self) -> bool {
        match self {
            Self::Endless { .. } => true,
            Self::Custom { id } => load_pack(id).is_some_and(|course| !course.bots()),
            Self::Generated { .. } | Self::Trail { .. } => false,
        }
    }

    /// JSON-route choice for a folder id.
    ///
    /// Returns [`Self::Custom`]. [`Self::from_toml`] maps shipped built-in
    /// settings strings and any other valid slug to this choice.
    #[must_use]
    pub fn json_route(id: impl Into<String>) -> Self {
        Self::Custom { id: id.into() }
    }

    /// True when this choice is a JSON folder route.
    ///
    /// [`Self::Custom`] returns true. Generated, trail, and endless picks
    /// return false.
    #[must_use]
    pub fn is_json_route(&self) -> bool {
        self.route_id().is_some()
    }

    /// Stable route id when this choice refers to a JSON route.
    ///
    /// [`Self::Custom`] returns the folder id (`penguin_pass`, `valley_loop`, …).
    #[must_use]
    pub fn route_id(&self) -> Option<&str> {
        match self {
            Self::Custom { id } => Some(id),
            Self::Generated { .. } | Self::Trail { .. } | Self::Endless { .. } => None,
        }
    }

    /// Theme stem from a loaded JSON [`Course`].
    #[must_use]
    pub fn theme_from_course(course: &Course) -> &str {
        course.theme()
    }

    /// Ride-music mood id from a loaded JSON [`Course`].
    #[must_use]
    pub fn mood_from_course(course: &Course) -> &str {
        course.mood()
    }

    /// Whether pacing bots ride a loaded JSON [`Course`].
    #[must_use]
    pub fn bots_from_course(course: &Course) -> bool {
        course.bots()
    }

    /// Display name from a loaded JSON [`Course`].
    #[must_use]
    pub fn label_from_course(course: &Course) -> String {
        course.name().to_owned()
    }

    /// Picker blurb from a loaded JSON [`Course`].
    #[must_use]
    pub fn description_from_course(course: &Course) -> &str {
        course.description()
    }

    /// Records key from C1 [`records_key_for`] when this choice has a route id.
    #[must_use]
    pub fn records_key_for(&self, meta: &CourseMeta, reversed: bool) -> Option<String> {
        self.route_id()
            .map(|id| records_key_for(id, meta, reversed))
    }

    /// Arcade badge course id from C1 [`badge_id_for`] when this choice has a route id.
    #[must_use]
    pub fn badge_id_for(&self, meta: &CourseMeta) -> Option<String> {
        self.route_id().map(|id| badge_id_for(id, meta))
    }

    /// Layout seed from C1 [`layout_seed_for`] when this choice has a route id.
    #[must_use]
    pub fn layout_seed_for(&self, meta: &CourseMeta) -> Option<u64> {
        self.route_id().map(|id| layout_seed_for(id, meta))
    }

    /// Built-in catalog flag from C1 [`catalog_builtin_for`] when this choice has a route id.
    #[must_use]
    pub fn catalog_builtin_for(&self, meta: &CourseMeta) -> Option<bool> {
        self.route_id().map(|id| catalog_builtin_for(id, meta))
    }

    /// Catalog order from C1 [`catalog_order_for`]. `None` when this choice has
    /// no route id, or when the pack appends after the built-in rows.
    #[must_use]
    pub fn catalog_order_for(&self, meta: &CourseMeta) -> Option<i32> {
        self.route_id().and_then(|id| catalog_order_for(id, meta))
    }

    /// Bundled ride-music mood id (`energetic`, `cruising`, or `solitary`).
    ///
    /// A JSON route reads [`Course::mood`] from the loaded pack.
    #[must_use]
    pub fn mood_name(&self) -> String {
        match self {
            Self::Generated {
                terrain: TerrainPreset::Mountain,
                ..
            }
            | Self::Trail {
                terrain: TerrainPreset::Mountain,
                ..
            } => "energetic".to_owned(),
            Self::Generated {
                terrain: TerrainPreset::Flat | TerrainPreset::Rolling | TerrainPreset::Desert,
                ..
            }
            | Self::Trail {
                terrain: TerrainPreset::Flat | TerrainPreset::Rolling | TerrainPreset::Desert,
                ..
            } => "cruising".to_owned(),
            Self::Custom { id } => load_pack(id)
                .map(|course| course.mood().to_owned())
                .unwrap_or_else(|| "energetic".to_owned()),
            Self::Endless { .. } => "cruising".to_owned(),
        }
    }

    /// True when the catalog row can be rerolled from the course picker.
    #[must_use]
    pub fn is_rerollable(&self) -> bool {
        matches!(
            self,
            Self::Generated { .. } | Self::Trail { .. } | Self::Endless { .. }
        )
    }

    /// One sentence for the course picker overview.
    ///
    /// A JSON route reads [`Course::description`] from the loaded pack.
    #[must_use]
    pub fn description(&self) -> String {
        match self {
            Self::Custom { id } => load_pack(id)
                .map(|course| course.description().to_owned())
                .unwrap_or_default(),
            Self::Generated {
                terrain: TerrainPreset::Flat,
                ..
            } => {
                "Fast, level roads with sweeping bends built for steady tempo cruises, sprints, and big-ring spins."
                    .to_owned()
            }
            Self::Generated {
                terrain: TerrainPreset::Rolling,
                ..
            } => {
                "Undulating country hills and punchy short climbs winding through green meadows and pine valleys."
                    .to_owned()
            }
            Self::Generated {
                terrain: TerrainPreset::Mountain,
                ..
            } => {
                "Sustained alpine climbing, tight switchbacks, and high mountain ridges with sweeping descents."
                    .to_owned()
            }
            Self::Generated {
                terrain: TerrainPreset::Desert,
                ..
            } => {
                "Sun-baked red rock straights, wide canyon bends, and long desert drags beneath open skies."
                    .to_owned()
            }
            Self::Trail {
                terrain: TerrainPreset::Rolling,
                ..
            } => {
                "A gravel and dirt trail through hills and pines, a little steeper than the rolling road, with sharper descents."
                    .to_owned()
            }
            Self::Trail {
                terrain: TerrainPreset::Desert,
                ..
            } => {
                "A gravel and dirt trail across the desert, a little steeper than the desert road, with sharper descents."
                    .to_owned()
            }
            Self::Trail { .. } => {
                "A gravel and dirt trail, a little steeper than the paved road, with sharper descents."
                    .to_owned()
            }
            Self::Endless { .. } => {
                "An unbounded eastbound road over rolling hills with no finish line and no lap to count."
                    .to_owned()
            }
        }
    }

    pub(crate) fn from_toml(value: &toml::Value) -> Option<Self> {
        if let Some(text) = value.as_str() {
            return if is_route_id(text) {
                Some(Self::json_route(text))
            } else {
                None
            };
        }
        let table = value.as_table()?;
        if table.get("endless").and_then(toml::Value::as_bool) == Some(true) {
            let seed = positive_int(table.get("seed")?)?;
            return Some(Self::Endless { seed });
        }
        let terrain = TerrainPreset::parse(table.get("terrain")?.as_str()?)?;
        let distance_km = u16::try_from(positive_int(table.get("distance_km")?)?).ok()?;
        let seed = positive_int(table.get("seed")?)?;
        let geometry = match table.get("geometry").and_then(toml::Value::as_str) {
            Some("organic") => GeneratedGeometry::Organic,
            _ => GeneratedGeometry::V1,
        };
        let theme = table
            .get("theme")
            .and_then(toml::Value::as_str)
            .filter(|name| generator_themes().iter().any(|stem| stem == name))
            .map(str::to_owned)
            .unwrap_or_else(|| legacy_generated_theme(terrain));
        if table.get("kind").and_then(toml::Value::as_str) == Some("trail") {
            Some(Self::Trail {
                terrain,
                distance_km,
                seed,
                theme,
                geometry,
            })
        } else {
            Some(Self::Generated {
                terrain,
                distance_km,
                seed,
                theme,
                geometry,
            })
        }
    }

    /// Step one generator-card field for the course picker.
    pub fn step_generator_field(&mut self, field: GeneratorField, increase: bool) {
        if let Self::Generated {
            terrain,
            distance_km,
            seed,
            theme,
            geometry,
        } = self
        {
            *geometry = GeneratedGeometry::Organic;
            match field {
                GeneratorField::Terrain => {
                    *terrain = step_terrain(*terrain, increase);
                    if !generator_themes().contains(&theme.as_str()) {
                        *theme = "alpine".to_owned();
                    }
                }
                GeneratorField::Theme => *theme = step_theme(theme, increase),
                GeneratorField::DistanceKm => {
                    *distance_km = step_distance_km(*distance_km, increase);
                }
                GeneratorField::Seed => {
                    *seed = if increase {
                        seed.wrapping_add(1)
                    } else {
                        seed.wrapping_sub(1)
                    };
                }
            }
        }
    }
}

impl Serialize for CourseChoice {
    fn serialize<S>(&self, serializer: S) -> Result<S::Ok, S::Error>
    where
        S: Serializer,
    {
        match self {
            Self::Custom { id } => serializer.serialize_str(id),
            Self::Generated {
                terrain,
                distance_km,
                seed,
                theme,
                geometry,
            } => {
                let extra = usize::from(*geometry != GeneratedGeometry::V1)
                    + usize::from(*theme != legacy_generated_theme(*terrain));
                let mut map = serializer.serialize_map(Some(3 + extra))?;
                map.serialize_entry("terrain", terrain.as_str())?;
                map.serialize_entry("distance_km", distance_km)?;
                map.serialize_entry("seed", seed)?;
                if *theme != legacy_generated_theme(*terrain) {
                    map.serialize_entry("theme", theme)?;
                }
                if *geometry != GeneratedGeometry::V1 {
                    map.serialize_entry("geometry", "organic")?;
                }
                map.end()
            }
            Self::Trail {
                terrain,
                distance_km,
                seed,
                theme,
                geometry,
            } => {
                let extra = usize::from(*geometry != GeneratedGeometry::V1)
                    + usize::from(*theme != legacy_generated_theme(*terrain));
                let mut map = serializer.serialize_map(Some(4 + extra))?;
                map.serialize_entry("terrain", terrain.as_str())?;
                map.serialize_entry("distance_km", distance_km)?;
                map.serialize_entry("seed", seed)?;
                map.serialize_entry("kind", "trail")?;
                if *theme != legacy_generated_theme(*terrain) {
                    map.serialize_entry("theme", theme)?;
                }
                if *geometry != GeneratedGeometry::V1 {
                    map.serialize_entry("geometry", "organic")?;
                }
                map.end()
            }
            Self::Endless { seed } => {
                let mut map = serializer.serialize_map(Some(2))?;
                map.serialize_entry("endless", &true)?;
                map.serialize_entry("seed", seed)?;
                map.end()
            }
        }
    }
}

impl<'de> Deserialize<'de> for CourseChoice {
    fn deserialize<D>(deserializer: D) -> Result<Self, D::Error>
    where
        D: Deserializer<'de>,
    {
        let value = toml::Value::deserialize(deserializer).map_err(de::Error::custom)?;
        Ok(Self::from_toml(&value).unwrap_or_else(|| Self::json_route("penguin_pass")))
    }
}

/// Generator-card stepper row in the course picker.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum GeneratorField {
    /// `flat`, `rolling`, `mountain`, or `desert`.
    Terrain,
    /// Theme JSON stem.
    Theme,
    /// Loop length 2–100 km.
    DistanceKm,
    /// Route seed.
    Seed,
}

/// One row of the course picker.
#[derive(Clone, Debug)]
pub struct CourseOption {
    /// Choice passed to [`crate::Session::set_course`].
    pub choice: CourseChoice,
    /// True on the lone generator-card catalog row.
    pub generator_card: bool,
    /// Menu name. Matches [`CourseChoice::label`].
    pub name: String,
    /// Lap length, in meters.
    pub length_m: f64,
    /// Total ascent of one lap, in meters.
    pub ascent_m: f64,
    /// Steepest downhill grade, in percent. Negative is downhill.
    pub min_grade_pct: f32,
    /// Steepest uphill grade, in percent.
    pub max_grade_pct: f32,
    /// Theme file stem from the route JSON or generator preset.
    pub theme: String,
    /// Ride-music mood id from the route JSON or generator preset.
    pub mood: String,
    /// Whether pacing bots ride this course.
    pub bots: bool,
    /// Thumbnail samples, `(distance_m, elevation_m)`, at most 64 points.
    pub profile: Vec<(f32, f32)>,
    /// Course picker blurb.
    pub description: String,
    /// Top-down route samples in `[0, 1] × [0, 1]`, `(x, z)`.
    pub map_points: Vec<(f32, f32)>,
}

/// Default endless picker row and saved-settings seed.
const ENDLESS_SEED: u64 = 1;

/// Theme stems offered on the generator card.
#[must_use]
pub fn generator_themes() -> &'static [&'static str] {
    &["alpine", "desert", "farmland"]
}

const THUMBNAIL_POINTS: usize = 64;
const MAP_POINTS: usize = 96;
/// Catalog map and profile sample the first 10 km of an endless road.
pub(crate) const ENDLESS_PREVIEW_M: f64 = 10_000.0;
/// Lap distance at endless spawn so lookbehind and the near radius leave road
/// and terrain behind the rider (`128 m + 384 m` planner defaults).
pub const ENDLESS_START_M: f64 = 512.0;

fn terrain_title(terrain: TerrainPreset) -> &'static str {
    match terrain {
        TerrainPreset::Flat => "Flat",
        TerrainPreset::Rolling => "Rolling",
        TerrainPreset::Mountain => "Mountain",
        TerrainPreset::Desert => "Desert",
    }
}

fn legacy_generated_theme(terrain: TerrainPreset) -> String {
    if terrain == TerrainPreset::Desert {
        "desert".to_owned()
    } else {
        "alpine".to_owned()
    }
}

fn step_terrain(terrain: TerrainPreset, increase: bool) -> TerrainPreset {
    const ORDER: [TerrainPreset; 4] = [
        TerrainPreset::Flat,
        TerrainPreset::Rolling,
        TerrainPreset::Mountain,
        TerrainPreset::Desert,
    ];
    let index = ORDER
        .iter()
        .position(|preset| *preset == terrain)
        .unwrap_or(1);
    let next = if increase {
        (index + 1) % ORDER.len()
    } else {
        (index + ORDER.len() - 1) % ORDER.len()
    };
    ORDER[next]
}

fn step_theme(theme: &str, increase: bool) -> String {
    let stems = generator_themes();
    let index = stems.iter().position(|stem| *stem == theme).unwrap_or(0);
    let next = if increase {
        (index + 1) % stems.len()
    } else {
        (index + stems.len() - 1) % stems.len()
    };
    stems[next].to_owned()
}

fn step_distance_km(distance_km: u16, increase: bool) -> u16 {
    if increase {
        distance_km.saturating_add(1).clamp(2, 100)
    } else {
        distance_km.saturating_sub(1).clamp(2, 100)
    }
}

/// Label for a generator stepper row (`◀ Alpine ▶` uses the title case stem).
#[must_use]
pub fn generator_theme_label(theme: &str) -> String {
    theme
        .split('_')
        .map(|part| {
            let mut chars = part.chars();
            match chars.next() {
                None => String::new(),
                Some(first) => first.to_uppercase().chain(chars).collect(),
            }
        })
        .collect::<Vec<_>>()
        .join(" ")
}

pub(crate) fn route_spec_for_choice(choice: &CourseChoice) -> Result<RouteSpec, String> {
    match choice {
        CourseChoice::Generated {
            terrain,
            distance_km,
            seed,
            ..
        }
        | CourseChoice::Trail {
            terrain,
            distance_km,
            seed,
            ..
        } => {
            let distance_m = f64::from(*distance_km) * 1_000.0;
            let mut spec =
                RouteSpec::new(choice.label(), *seed, distance_m, Terrain::Preset(*terrain));
            if matches!(choice, CourseChoice::Trail { .. }) {
                spec = spec.trail();
            }
            Ok(spec)
        }
        _ => Err("not a generated route".to_owned()),
    }
}

fn positive_int(value: &toml::Value) -> Option<u64> {
    let number = value.as_integer()?;
    u64::try_from(number).ok()
}

pub(crate) fn build_course_dir(
    choice: &CourseChoice,
    reversed: bool,
    custom: &[RouteEntry],
) -> Result<Course, String> {
    let course = build_course(choice, custom)?;
    Ok(if reversed { course.reversed() } else { course })
}

/// Walk from the current directory toward the root for `godot/routes`.
fn discover_builtin_routes_dir() -> Option<PathBuf> {
    let mut dir = env::current_dir().ok()?;
    loop {
        let candidate = dir.join("godot").join("routes");
        if candidate.is_dir() {
            return Some(candidate);
        }
        if !dir.pop() {
            return None;
        }
    }
}

fn builtin_routes_dir() -> Option<&'static PathBuf> {
    static DIR: OnceLock<Option<PathBuf>> = OnceLock::new();
    DIR.get_or_init(discover_builtin_routes_dir).as_ref()
}

/// Headless `include_str` loader for a shipped built-in folder id.
fn include_str_pack(id: &str) -> Option<Course> {
    match id {
        "penguin_pass" => Some(Course::penguin_pass()),
        "lonely_road" => Some(Course::lonely_road()),
        "millbrook_crossing" => Some(Course::millbrook_crossing()),
        "redrock_caldera" => Some(Course::redrock_caldera()),
        "welcome_to_the_jungle" => Some(Course::welcome_to_the_jungle()),
        _ => None,
    }
}

fn read_pack_file(id: &str) -> Option<Course> {
    let dir = builtin_routes_dir()?;
    let text = fs::read_to_string(dir.join(id).join("route.json")).ok()?;
    Course::from_str(&text).ok()
}

fn pack_cache() -> &'static Mutex<HashMap<String, Option<Course>>> {
    static CACHE: OnceLock<Mutex<HashMap<String, Option<Course>>>> = OnceLock::new();
    CACHE.get_or_init(|| Mutex::new(HashMap::new()))
}

/// Load `godot/routes/<id>/route.json`, then the shipped `include_str` helpers.
fn load_pack(id: &str) -> Option<Course> {
    if !is_route_id(id) {
        return None;
    }
    let mut cache = pack_cache().lock().unwrap_or_else(|err| err.into_inner());
    if let Some(cached) = cache.get(id) {
        return cached.clone();
    }
    let loaded = read_pack_file(id).or_else(|| include_str_pack(id));
    cache.insert(id.to_owned(), loaded.clone());
    loaded
}

fn remember_pack(id: String, course: Course) {
    let mut cache = pack_cache().lock().unwrap_or_else(|err| err.into_inner());
    cache.insert(id, Some(course));
}

fn scan_route_packs() -> Vec<(String, Course)> {
    let Some(dir) = builtin_routes_dir() else {
        return Vec::new();
    };
    let Ok(entries) = fs::read_dir(dir) else {
        return Vec::new();
    };
    let mut packs = Vec::new();
    for entry in entries.flatten() {
        let folder = entry.path();
        if !folder.is_dir() {
            continue;
        }
        let Some(id) = folder.file_name().and_then(|name| name.to_str()) else {
            continue;
        };
        if !is_route_id(id) {
            continue;
        }
        let route_json = folder.join("route.json");
        if !route_json.is_file() {
            continue;
        }
        let loaded = fs::read_to_string(&route_json)
            .ok()
            .and_then(|text| Course::from_str(&text).ok())
            .or_else(|| include_str_pack(id));
        if let Some(course) = loaded {
            remember_pack(id.to_owned(), course.clone());
            packs.push((id.to_owned(), course));
        }
    }
    packs
}

fn fallback_shipped_packs() -> Vec<(String, Course)> {
    [
        "penguin_pass",
        "millbrook_crossing",
        "redrock_caldera",
        "lonely_road",
        "welcome_to_the_jungle",
    ]
    .into_iter()
    .filter_map(|id| include_str_pack(id).map(|course| (id.to_owned(), course)))
    .collect()
}

fn catalog_packs() -> Vec<(String, Course)> {
    static PACKS: OnceLock<Vec<(String, Course)>> = OnceLock::new();
    PACKS
        .get_or_init(|| {
            let scanned = scan_route_packs();
            if scanned.is_empty() {
                fallback_shipped_packs()
            } else {
                scanned
            }
        })
        .clone()
}

pub(crate) fn build_course(choice: &CourseChoice, custom: &[RouteEntry]) -> Result<Course, String> {
    match choice {
        CourseChoice::Custom { id } => custom
            .iter()
            .find(|entry| entry.id == *id)
            .map(|entry| entry.course.clone())
            .or_else(|| load_pack(id))
            .ok_or_else(|| format!("unknown route '{id}'")),
        CourseChoice::Generated { geometry, .. } | CourseChoice::Trail { geometry, .. } => {
            let spec = route_spec_for_choice(choice)?;
            let built = match geometry {
                GeneratedGeometry::V1 => generate(&spec),
                GeneratedGeometry::Organic => generate_organic(&spec),
            };
            built
                .map(|route| route.course().clone())
                .map_err(|err| format!("could not build {}: {err}", choice.label()))
                .map(|course| {
                    let bots = !matches!(choice, CourseChoice::Trail { .. });
                    course.with_meta(CourseMeta {
                        theme: choice.theme_name(),
                        mood: choice.mood_name(),
                        description: choice.description(),
                        bots,
                        ..CourseMeta::default()
                    })
                })
        }
        CourseChoice::Endless { .. } => Err("endless road is not a course".to_owned()),
    }
}

pub(crate) fn build_road(
    choice: &CourseChoice,
    reversed: bool,
    custom: &[RouteEntry],
) -> Result<BuiltRoad, String> {
    match choice {
        CourseChoice::Endless { seed } => {
            let name = choice.label();
            let meta = CourseMeta {
                theme: choice.theme_name(),
                mood: choice.mood_name(),
                description: choice.description(),
                bots: false,
                ..CourseMeta::default()
            };
            Ok(BuiltRoad::Endless {
                route: Arc::new(EndlessRoute::new(*seed)),
                name,
                meta,
            })
        }
        _ => {
            let course = build_course_dir(choice, reversed, custom)?;
            Ok(BuiltRoad::Course(Box::new(course)))
        }
    }
}

pub(crate) fn open_course(
    choice: &CourseChoice,
    reversed: bool,
    custom: &[RouteEntry],
) -> (BuiltRoad, CourseChoice, Option<String>) {
    match build_road(choice, reversed, custom) {
        Ok(road) => (road, choice.clone(), None),
        Err(detail) => {
            let course = Course::penguin_pass();
            let course = if reversed { course.reversed() } else { course };
            if matches!(choice, CourseChoice::Custom { .. }) {
                (
                    BuiltRoad::Course(Box::new(course)),
                    choice.clone(),
                    Some(detail),
                )
            } else {
                (
                    BuiltRoad::Course(Box::new(course)),
                    CourseChoice::json_route("penguin_pass"),
                    Some(detail),
                )
            }
        }
    }
}

pub(crate) fn option_from_course(
    choice: CourseChoice,
    course: &Course,
    generator_card: bool,
) -> CourseOption {
    let (min_grade_pct, max_grade_pct) = grade_span(course);
    CourseOption {
        choice: choice.clone(),
        generator_card,
        name: if generator_card {
            "Random closed loop".to_owned()
        } else {
            course.name().to_owned()
        },
        length_m: course.length_m(),
        ascent_m: f64::from(course.total_ascent_m()),
        min_grade_pct,
        max_grade_pct,
        theme: course.theme().to_owned(),
        mood: course.mood().to_owned(),
        bots: course.bots(),
        profile: thumbnail(course),
        description: if generator_card {
            "Pick terrain, theme, distance, and seed for a new closed loop.".to_owned()
        } else {
            course.description().to_owned()
        },
        map_points: route_map(course),
    }
}

pub(crate) fn course_option(
    choice: &CourseChoice,
    custom: &[RouteEntry],
    generator_card: bool,
) -> Result<CourseOption, String> {
    match build_road(choice, false, custom)? {
        BuiltRoad::Course(course) => {
            Ok(option_from_course(choice.clone(), &course, generator_card))
        }
        BuiltRoad::Endless { route, name, meta } => Ok(option_from_endless(
            choice.clone(),
            &route,
            &name,
            &meta,
            false,
        )),
    }
}

/// Rebuild the generator-card catalog row after a picker edit.
///
/// # Errors
///
/// Same errors as [`course_option`].
pub fn refresh_generator_option(
    choice: CourseChoice,
    custom: &[RouteEntry],
) -> Result<CourseOption, String> {
    course_option(&choice, custom, true)
}

fn option_from_endless(
    choice: CourseChoice,
    route: &EndlessRoute,
    name: &str,
    meta: &CourseMeta,
    generator_card: bool,
) -> CourseOption {
    let (min_grade_pct, max_grade_pct) = grade_span_path(route, ENDLESS_PREVIEW_M);
    CourseOption {
        choice,
        generator_card,
        name: name.to_owned(),
        length_m: ENDLESS_PREVIEW_M,
        ascent_m: ascent_along_path(route, ENDLESS_PREVIEW_M),
        min_grade_pct,
        max_grade_pct,
        theme: meta.theme.clone(),
        mood: meta.mood.clone(),
        bots: meta.bots,
        profile: thumbnail_path(route, ENDLESS_PREVIEW_M),
        description: meta.description.clone(),
        map_points: route_map_path(route, ENDLESS_PREVIEW_M),
    }
}

fn catalog_tail() -> Vec<CourseChoice> {
    vec![
        CourseChoice::catalog_generator(),
        CourseChoice::Endless { seed: ENDLESS_SEED },
    ]
}

fn default_choices() -> Vec<CourseChoice> {
    let mut catalog = catalog_tail();
    let mut builtins: Vec<(Option<i32>, CourseChoice)> = catalog_packs()
        .into_iter()
        .filter(|(id, course)| catalog_builtin_for(id, course.meta()))
        .map(|(id, course)| {
            (
                catalog_order_for(&id, course.meta()),
                CourseChoice::json_route(id),
            )
        })
        .collect();
    builtins.sort_by(|left, right| {
        left.0.cmp(&right.0).then_with(|| {
            left.1
                .route_id()
                .unwrap_or("")
                .cmp(right.1.route_id().unwrap_or(""))
        })
    });
    for (order, choice) in builtins {
        match order {
            Some(order) if order >= 0 => {
                let index = (order as usize).min(catalog.len());
                catalog.insert(index, choice);
            }
            _ => catalog.push(choice),
        }
    }
    catalog
}

fn build_default_catalog() -> Vec<CourseOption> {
    default_choices()
        .into_iter()
        .map(|choice| {
            let generator_card = choice == CourseChoice::catalog_generator();
            course_option(&choice, &[], generator_card)
                .unwrap_or_else(|err| panic!("proof-of-concept route: {err}"))
        })
        .collect()
}

/// Index of the generator-card row in [`default_choices`], after builtins insert.
#[must_use]
pub fn default_generator_catalog_index(packs: &[(String, Course)]) -> usize {
    let mut catalog = catalog_tail();
    let mut builtins: Vec<(Option<i32>, CourseChoice)> = packs
        .iter()
        .filter(|(id, course)| catalog_builtin_for(id, course.meta()))
        .map(|(id, course)| {
            (
                catalog_order_for(id, course.meta()),
                CourseChoice::json_route(id),
            )
        })
        .collect();
    builtins.sort_by(|left, right| {
        left.0.cmp(&right.0).then_with(|| {
            left.1
                .route_id()
                .unwrap_or("")
                .cmp(right.1.route_id().unwrap_or(""))
        })
    });
    for (order, choice) in builtins {
        match order {
            Some(order) if order >= 0 => {
                let index = (order as usize).min(catalog.len());
                catalog.insert(index, choice);
            }
            _ => catalog.push(choice),
        }
    }
    catalog
        .iter()
        .position(|choice| *choice == CourseChoice::catalog_generator())
        .unwrap_or(0)
}

struct CatalogCache {
    ready: Option<Vec<CourseOption>>,
    rx: Option<Receiver<Vec<CourseOption>>>,
    _thread: Option<JoinHandle<()>>,
}

fn cache() -> &'static Mutex<CatalogCache> {
    static CACHE: OnceLock<Mutex<CatalogCache>> = OnceLock::new();
    CACHE.get_or_init(|| {
        let (tx, rx) = mpsc::channel();
        let spawned = std::thread::Builder::new()
            .name("pp-session-catalog".to_owned())
            .spawn(move || {
                let _ = tx.send(build_default_catalog());
            })
            .ok();
        Mutex::new(CatalogCache {
            ready: None,
            rx: spawned.as_ref().map(|_| rx),
            _thread: spawned,
        })
    })
}

/// Start the catalog build if it has not started. Does not wait.
pub(crate) fn warm_catalog() {
    let _ = cache();
}

/// Route ids owned by the default catalog's shipped built-in rows.
///
/// Matches [`default_choices`] pack entries with no preset generation.
pub(crate) fn default_catalog_route_ids() -> HashSet<String> {
    catalog_packs()
        .into_iter()
        .filter(|(id, course)| catalog_builtin_for(id, course.meta()))
        .map(|(id, _)| id)
        .collect()
}

pub(crate) fn shared_catalog() -> Vec<CourseOption> {
    let mut guard = cache().lock().unwrap_or_else(|err| err.into_inner());
    if let Some(ready) = &guard.ready {
        return ready.clone();
    }
    let built = match guard.rx.take() {
        Some(rx) => rx.recv().unwrap_or_else(|_| build_default_catalog()),
        None => build_default_catalog(),
    };
    if let Some(handle) = guard._thread.take() {
        let _ = handle.join();
    }
    guard.ready = Some(built.clone());
    built
}

fn grade_span(course: &Course) -> (f32, f32) {
    let length = course.length_m();
    if length <= 0.0 {
        return (0.0, 0.0);
    }
    let mut min_grade = f32::MAX;
    let mut max_grade = f32::MIN;
    let mut distance = 0.0;
    while distance <= length {
        let grade = course.grade_pct_at(distance);
        min_grade = min_grade.min(grade);
        max_grade = max_grade.max(grade);
        distance += 1.0;
    }
    (min_grade, max_grade)
}

fn route_map(course: &Course) -> Vec<(f32, f32)> {
    let length = course.length_m();
    if !length.is_finite() || length <= 0.0 {
        return vec![(0.5, 0.5)];
    }
    let steps = MAP_POINTS.saturating_sub(1).max(1);
    let raw: Vec<(f32, f32)> = (0..MAP_POINTS)
        .map(|index| {
            let distance = length * index as f64 / steps as f64;
            let position = course.position_at(distance);
            (position[0], position[2])
        })
        .collect();
    let min_x = raw
        .iter()
        .map(|point| point.0)
        .fold(f32::INFINITY, f32::min);
    let max_x = raw
        .iter()
        .map(|point| point.0)
        .fold(f32::NEG_INFINITY, f32::max);
    let min_z = raw
        .iter()
        .map(|point| point.1)
        .fold(f32::INFINITY, f32::min);
    let max_z = raw
        .iter()
        .map(|point| point.1)
        .fold(f32::NEG_INFINITY, f32::max);
    let span = (max_x - min_x).max(max_z - min_z).max(1.0);
    let center_x = (min_x + max_x) * 0.5;
    let center_z = (min_z + max_z) * 0.5;
    raw.into_iter()
        .map(|(x, z)| {
            let nx = 0.5 + (x - center_x) / span;
            let nz = 0.5 + (z - center_z) / span;
            (nx.clamp(0.0, 1.0), nz.clamp(0.0, 1.0))
        })
        .collect()
}

fn ascent_along_path(path: &dyn PathSample, length_m: f64) -> f64 {
    if !length_m.is_finite() || length_m <= 0.0 {
        return 0.0;
    }
    let step = (length_m / (THUMBNAIL_POINTS - 1) as f64).max(1.0);
    let mut ascent = 0.0;
    let mut prev = path.elevation_at(0.0);
    let mut distance = step;
    while distance <= length_m + 1.0e-6 {
        let elev = path.elevation_at(distance);
        let climb = elev - prev;
        if climb > 0.0 {
            ascent += climb;
        }
        prev = elev;
        distance += step;
    }
    ascent
}

fn grade_span_path(path: &dyn PathSample, length_m: f64) -> (f32, f32) {
    if !length_m.is_finite() || length_m <= 0.0 {
        return (0.0, 0.0);
    }
    let mut min_grade = f32::MAX;
    let mut max_grade = f32::MIN;
    let mut distance = 0.0;
    while distance <= length_m {
        let grade = path.grade_pct_at(distance) as f32;
        min_grade = min_grade.min(grade);
        max_grade = max_grade.max(grade);
        distance += 1.0;
    }
    (min_grade, max_grade)
}

fn route_map_path(path: &dyn PathSample, length_m: f64) -> Vec<(f32, f32)> {
    if !length_m.is_finite() || length_m <= 0.0 {
        return vec![(0.5, 0.5)];
    }
    let steps = MAP_POINTS.saturating_sub(1).max(1);
    let raw: Vec<(f32, f32)> = (0..MAP_POINTS)
        .map(|index| {
            let distance = length_m * index as f64 / steps as f64;
            let position = path.position_at(distance);
            (position[0], position[2])
        })
        .collect();
    let min_x = raw
        .iter()
        .map(|point| point.0)
        .fold(f32::INFINITY, f32::min);
    let max_x = raw
        .iter()
        .map(|point| point.0)
        .fold(f32::NEG_INFINITY, f32::max);
    let min_z = raw
        .iter()
        .map(|point| point.1)
        .fold(f32::INFINITY, f32::min);
    let max_z = raw
        .iter()
        .map(|point| point.1)
        .fold(f32::NEG_INFINITY, f32::max);
    let span = (max_x - min_x).max(max_z - min_z).max(1.0);
    let center_x = (min_x + max_x) * 0.5;
    let center_z = (min_z + max_z) * 0.5;
    raw.into_iter()
        .map(|(x, z)| {
            let nx = 0.5 + (x - center_x) / span;
            let nz = 0.5 + (z - center_z) / span;
            (nx.clamp(0.0, 1.0), nz.clamp(0.0, 1.0))
        })
        .collect()
}

fn thumbnail_path(path: &dyn PathSample, length_m: f64) -> Vec<(f32, f32)> {
    if !length_m.is_finite() || length_m <= 0.0 {
        return vec![(0.0, path.elevation_at(0.0) as f32)];
    }
    let step = (length_m / (THUMBNAIL_POINTS - 1) as f64).max(1.0);
    let mut points = Vec::with_capacity(THUMBNAIL_POINTS);
    let mut distance = 0.0;
    while points.len() < THUMBNAIL_POINTS && distance <= length_m + 1.0e-6 {
        points.push((distance as f32, path.elevation_at(distance) as f32));
        distance += step;
    }
    if points.is_empty() {
        points.push((0.0, path.elevation_at(0.0) as f32));
    }
    points
}

fn thumbnail(course: &Course) -> Vec<(f32, f32)> {
    let length = course.length_m();
    if !length.is_finite() || length <= 0.0 {
        return vec![(0.0, course.elevation_at(0.0))];
    }
    let step = (length / (THUMBNAIL_POINTS - 1) as f64).max(1.0);
    let mut points: Vec<(f32, f32)> = course
        .profile(step)
        .into_iter()
        .take(THUMBNAIL_POINTS)
        .map(|point| (point.distance_m as f32, point.elevation_m))
        .collect();
    if points.is_empty() {
        points.push((0.0, course.elevation_at(0.0)));
    }
    points
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Instant;

    #[test]
    fn reverse_label_and_build_flip_penguin_pass() {
        let choice = CourseChoice::json_route("penguin_pass");
        assert_eq!(choice.label(), "Penguin Pass");
        assert_eq!(choice.label_with_direction(false), "Penguin Pass");
        assert_eq!(choice.label_with_direction(true), "Penguin Pass (Reverse)");
        let forward = build_course_dir(&choice, false, &[]).expect("forward");
        let backward = build_course_dir(&choice, true, &[]).expect("reverse");
        assert!(!forward.is_reversed());
        assert!(backward.is_reversed());
        let length = forward.length_m();
        let sample = length * 0.37;
        let mirrored = (length - sample).rem_euclid(length);
        let gap = (backward.elevation_at(sample) - forward.elevation_at(mirrored)).abs();
        assert!(gap < 1.0e-3_f32, "{gap}");
    }

    #[test]
    fn fresh_catalog_cost() {
        let started = Instant::now();
        let catalog = build_default_catalog();
        let elapsed = started.elapsed();
        eprintln!("CATALOG_BUILD {elapsed:?}");
        assert_eq!(catalog.len(), 8);
        assert_eq!(catalog[0].name, "Penguin Pass");
        assert_eq!(catalog[1].name, "Millbrook Crossing");
        assert_eq!(catalog[2].name, "Redrock Caldera");
        assert_eq!(catalog[3].name, "Random closed loop");
        assert!(catalog[3].generator_card);
        assert_eq!(catalog[3].theme, "alpine");
        assert_eq!(catalog[4].name, "Endless Road");
        assert_eq!(catalog[5].name, "Lonely Road");
        assert_eq!(catalog[5].theme, "farmland");
        assert_eq!(catalog[6].name, "Welcome to the Jungle");
        assert_eq!(catalog[6].theme, "jungle");
        assert_eq!(catalog[7].name, "Tuning Loop");
        assert_eq!(catalog[7].theme, "farmland");
        assert!(catalog.iter().all(|row| !row.name.starts_with("Rolling 5")));
        for option in &catalog {
            eprintln!(
                "CATALOG_ROW {} len {:.1} ascent {:.1} grade {:.2}..{:.2} theme {} points {}",
                option.name,
                option.length_m,
                option.ascent_m,
                option.min_grade_pct,
                option.max_grade_pct,
                option.theme,
                option.profile.len()
            );
            assert!(option.profile.len() <= 64);
        }
    }

    #[test]
    fn catalog_descriptions_and_maps() {
        let catalog = build_default_catalog();
        for option in &catalog {
            assert!(!option.description.is_empty());
            assert!(option.map_points.len() >= 16);
            for &(x, z) in &option.map_points {
                assert!((0.0..=1.0).contains(&x), "{x}");
                assert!((0.0..=1.0).contains(&z), "{z}");
            }
        }
    }

    #[test]
    fn course_mood_names_match_playlists() {
        assert_eq!(
            CourseChoice::json_route("lonely_road").mood_name(),
            "solitary"
        );
        assert_eq!(
            CourseChoice::json_route("penguin_pass").mood_name(),
            "energetic"
        );
        assert_eq!(
            CourseChoice::generated_v1(TerrainPreset::Mountain, 10, 11).mood_name(),
            "energetic"
        );
        for terrain in [
            TerrainPreset::Desert,
            TerrainPreset::Flat,
            TerrainPreset::Rolling,
        ] {
            assert_eq!(
                CourseChoice::generated_v1(terrain, 10, 1).mood_name(),
                "cruising"
            );
        }
    }

    #[test]
    fn custom_route_serializes_as_plain_id() {
        let custom = CourseChoice::Custom {
            id: "valley_loop".to_owned(),
        };
        let value = toml::Value::try_from(&custom).expect("serialize");
        assert_eq!(value.as_str(), Some("valley_loop"));
        let back = CourseChoice::from_toml(&value).expect("parse");
        assert_eq!(back, custom);
        assert!(CourseChoice::from_toml(&toml::Value::String("bad id".to_owned())).is_none());
    }

    #[test]
    fn endless_choice_labels_reroll_and_toml() {
        let choice = CourseChoice::Endless { seed: 7 };
        assert_eq!(choice.label(), "Endless Road");
        assert!(choice.is_solitary());
        assert!(choice.is_rerollable());
        assert_eq!(choice.theme_name(), "alpine");
        assert_eq!(choice.mood_name(), "cruising");
        assert!(choice.route_id().is_none());
        let value = toml::Value::try_from(&choice).expect("serialize");
        let table = value.as_table().expect("table");
        assert_eq!(
            table.get("endless").and_then(toml::Value::as_bool),
            Some(true)
        );
        assert_eq!(table.get("seed").and_then(toml::Value::as_integer), Some(7));
        let back = CourseChoice::from_toml(&value).expect("parse");
        assert_eq!(back, choice);
    }

    #[test]
    fn build_road_endless_has_no_course_length() {
        let choice = CourseChoice::Endless { seed: 3 };
        let built = build_road(&choice, false, &[]).expect("endless");
        let BuiltRoad::Endless { route, .. } = built else {
            panic!("expected endless");
        };
        assert!(route.length_m().is_none());
        assert!(!route.wraps());
    }

    #[test]
    fn rolling_trail_serializes_and_has_no_bots() {
        let choice = CourseChoice::trail_v1(TerrainPreset::Rolling, 10, 13);
        assert_eq!(choice.label(), "Rolling gravel 10 km");
        assert_eq!(choice.mood_name(), "cruising");
        let value = toml::Value::try_from(&choice).expect("serialize");
        let table = value.as_table().expect("table");
        assert_eq!(
            table.get("kind").and_then(toml::Value::as_str),
            Some("trail")
        );
        let back = CourseChoice::from_toml(&value).expect("parse");
        assert_eq!(back, choice);
        let course = build_course(&choice, &[]).expect("rolling gravel");
        assert!(course.is_trail());
        assert!(!course.bots());
    }

    #[test]
    fn prepare_road_wraps_built_road() {
        let pass =
            prepare_road(&CourseChoice::json_route("penguin_pass"), false, &[]).expect("pass");
        assert!(pass.course().is_some());
        assert!(!pass.is_endless());
        assert_eq!(pass.theme_name(), "alpine");
        let endless =
            prepare_road(&CourseChoice::Endless { seed: 2 }, false, &[]).expect("endless");
        assert!(endless.endless_route().is_some());
        assert!(endless.is_endless());
    }

    #[test]
    fn lonely_road_serializes_and_flags() {
        let lonely = CourseChoice::json_route("lonely_road");
        assert!(lonely.is_solitary());
        assert!(!lonely.is_rerollable());
        assert!(!CourseChoice::json_route("penguin_pass").is_solitary());
        let lonely_course = build_course(&lonely, &[]).expect("lonely road");
        assert!(!lonely_course.bots());
        assert!(CourseChoice::generated_v1(TerrainPreset::Flat, 10, 1).is_rerollable());

        let value = toml::Value::try_from(&lonely).expect("serialize");
        assert_eq!(value.as_str(), Some("lonely_road"));
        let back = CourseChoice::from_toml(&value).expect("parse");
        assert_eq!(back, lonely);
        assert_eq!(back.theme_name(), "farmland");
    }

    #[test]
    fn json_route_helpers_keep_settings_strings() {
        let pass = CourseChoice::json_route("penguin_pass");
        assert_eq!(pass.route_id(), Some("penguin_pass"));
        assert!(pass.is_json_route());
        assert_eq!(
            pass,
            CourseChoice::Custom {
                id: "penguin_pass".to_owned(),
            }
        );
        assert_eq!(
            CourseChoice::json_route("lonely_road").route_id(),
            Some("lonely_road")
        );
        assert_eq!(
            CourseChoice::json_route("millbrook_crossing").route_id(),
            Some("millbrook_crossing")
        );
        assert_eq!(
            CourseChoice::json_route("redrock_caldera").route_id(),
            Some("redrock_caldera")
        );
        assert!(!CourseChoice::generated_v1(TerrainPreset::Flat, 10, 1).is_json_route());
        assert!(!CourseChoice::Endless { seed: 1 }.is_json_route());

        let loaded = CourseChoice::from_toml(&toml::Value::String("penguin_pass".to_owned()))
            .expect("penguin_pass");
        assert_eq!(loaded, CourseChoice::json_route("penguin_pass"));
        assert_eq!(
            CourseChoice::from_toml(&toml::Value::String("lonely_road".to_owned())),
            Some(CourseChoice::json_route("lonely_road"))
        );
        assert_eq!(
            CourseChoice::from_toml(&toml::Value::String("millbrook_crossing".to_owned())),
            Some(CourseChoice::json_route("millbrook_crossing"))
        );
        assert_eq!(
            CourseChoice::from_toml(&toml::Value::String("redrock_caldera".to_owned())),
            Some(CourseChoice::json_route("redrock_caldera"))
        );

        let penguin = toml::Value::try_from(&pass).expect("serialize");
        assert_eq!(penguin.as_str(), Some("penguin_pass"));
        let lonely =
            toml::Value::try_from(CourseChoice::json_route("lonely_road")).expect("serialize");
        assert_eq!(lonely.as_str(), Some("lonely_road"));
        let millbrook = toml::Value::try_from(CourseChoice::json_route("millbrook_crossing"))
            .expect("serialize");
        assert_eq!(millbrook.as_str(), Some("millbrook_crossing"));
        let redrock =
            toml::Value::try_from(CourseChoice::json_route("redrock_caldera")).expect("serialize");
        assert_eq!(redrock.as_str(), Some("redrock_caldera"));
        let json_pass = toml::Value::try_from(&pass).expect("serialize json");
        assert_eq!(json_pass.as_str(), Some("penguin_pass"));

        let defaults = default_choices();
        assert_eq!(defaults[0], CourseChoice::json_route("penguin_pass"));
        assert_eq!(defaults[1], CourseChoice::json_route("millbrook_crossing"));
        assert_eq!(defaults[2], CourseChoice::json_route("redrock_caldera"));
        assert_eq!(defaults[3], CourseChoice::catalog_generator());
        assert_eq!(defaults[4], CourseChoice::Endless { seed: ENDLESS_SEED });
        assert_eq!(defaults[5], CourseChoice::json_route("lonely_road"));
        assert_eq!(
            defaults[6],
            CourseChoice::json_route("welcome_to_the_jungle")
        );
        assert_eq!(defaults[7], CourseChoice::json_route("tuning_loop"));

        let built = build_course(&pass, &[]).expect("shipped json route");
        assert_eq!(built.name(), Course::penguin_pass().name());
        assert_eq!(CourseChoice::theme_from_course(&built), "alpine");
        assert_eq!(CourseChoice::mood_from_course(&built), "energetic");
        assert!(CourseChoice::bots_from_course(&built));
        assert_eq!(CourseChoice::label_from_course(&built), "Penguin Pass");
        assert!(!CourseChoice::description_from_course(&built).is_empty());

        let meta = built.meta();
        assert_eq!(
            pass.records_key_for(meta, false).as_deref(),
            Some("route:penguin_pass")
        );
        let lonely_meta = load_pack("lonely_road").expect("lonely road pack");
        assert_eq!(
            CourseChoice::json_route("lonely_road")
                .badge_id_for(lonely_meta.meta())
                .as_deref(),
            Some("lonely_road")
        );
        assert_eq!(pass.layout_seed_for(meta), Some(1));
        assert_eq!(pass.catalog_builtin_for(meta), Some(true));
        assert_eq!(pass.catalog_order_for(meta), Some(0));
        let default_meta = CourseMeta::default();
        assert_eq!(
            CourseChoice::json_route("valley_loop")
                .records_key_for(&default_meta, false)
                .as_deref(),
            Some("route:valley_loop")
        );
        assert!(
            CourseChoice::generated_v1(TerrainPreset::Flat, 10, 1)
                .records_key_for(meta, false)
                .is_none()
        );
    }

    #[test]
    fn legacy_generated_settings_load_as_v1_with_legacy_theme() {
        let table = toml::toml! {
            terrain = "desert"
            distance_km = 10
            seed = 7
        };
        let back = CourseChoice::from_toml(&toml::Value::Table(table)).expect("parse");
        assert_eq!(
            back,
            CourseChoice::generated_v1(TerrainPreset::Desert, 10, 7)
        );
        assert_eq!(back.theme_name(), "desert");
    }

    #[test]
    fn organic_generator_choice_builds_with_generate_organic() {
        let choice = CourseChoice::catalog_generator();
        let course = build_course(&choice, &[]).expect("organic route");
        assert!((course.length_m() - 10_000.0).abs() < 500.0);
    }

    #[test]
    fn generator_theme_steps_and_serializes() {
        let mut choice = CourseChoice::catalog_generator();
        choice.step_generator_field(GeneratorField::Theme, true);
        assert_eq!(choice.theme_name(), "desert");
        let value = toml::Value::try_from(&choice).expect("serialize");
        let table = value.as_table().expect("table");
        assert_eq!(
            table.get("geometry").and_then(toml::Value::as_str),
            Some("organic")
        );
        assert_eq!(
            table.get("theme").and_then(toml::Value::as_str),
            Some("desert")
        );
    }
}
