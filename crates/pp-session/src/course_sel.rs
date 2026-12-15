//! Ride phase and the course the rider picked.
//!
//! A new session still starts [`RidePhase::Riding`] so an existing game keeps
//! moving. The title screen calls [`crate::Session::hold_at_start`] and later
//! [`crate::Session::begin_ride`].

use std::sync::Arc;
use std::sync::mpsc::{self, Receiver};
use std::sync::{Mutex, OnceLock};
use std::thread::JoinHandle;

use pp_course::{Course, CourseMeta, PathSample, is_route_id};
use pp_routegen::{EndlessRoute, RouteSpec, Terrain, TerrainPreset, generate};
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

/// Built-in loop, a custom JSON route, or a generated route.
///
/// Stored in the settings file. A missing key loads as [`Self::PenguinPass`].
#[derive(Clone, Debug, Default, PartialEq)]
pub enum CourseChoice {
    /// The built-in Penguin Pass loop.
    #[default]
    PenguinPass,
    /// The built-in Lonely Road loop.
    LonelyRoad,
    /// The built-in Millbrook Crossing town circuit.
    MillbrookCrossing,
    /// The built-in Redrock Caldera desert circuit.
    RedrockCaldera,
    /// A JSON route registered at runtime (folder name under `routes/`).
    Custom {
        /// Route id (e.g. `valley_loop`).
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
    },
    /// Gravel and dirt on the same terrain plan, with steeper grade caps.
    Trail {
        /// Terrain preset (shape and theme).
        terrain: TerrainPreset,
        /// Target length, in kilometres.
        distance_km: u16,
        /// Seed. The same seed and distance rebuild the same trail.
        seed: u64,
    },
    /// Seed-stable open road with no lap (`pp_routegen::EndlessRoute`).
    Endless {
        /// Seed. Same seed → same road forever.
        seed: u64,
    },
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
    /// `desert` for [`TerrainPreset::Desert`], otherwise `alpine`.
    #[must_use]
    pub fn theme_name(&self) -> &'static str {
        match self {
            Self::LonelyRoad => "farmland",
            Self::RedrockCaldera => "desert",
            Self::Generated {
                terrain: TerrainPreset::Desert,
                ..
            }
            | Self::Trail {
                terrain: TerrainPreset::Desert,
                ..
            } => "desert",
            Self::Custom { .. } | Self::Endless { .. } => "alpine",
            _ => "alpine",
        }
    }

    /// Short name for a menu row, such as `Penguin Pass` or `Desert 10 km`.
    #[must_use]
    pub fn label(&self) -> String {
        match self {
            Self::PenguinPass => Course::penguin_pass().name().to_owned(),
            Self::LonelyRoad => Course::lonely_road().name().to_owned(),
            Self::MillbrookCrossing => Course::millbrook_crossing().name().to_owned(),
            Self::RedrockCaldera => Course::redrock_caldera().name().to_owned(),
            Self::Custom { id } => id.replace('_', " ").to_owned(),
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
    #[must_use]
    pub fn is_solitary(&self) -> bool {
        matches!(self, Self::LonelyRoad | Self::Endless { .. })
    }

    /// Stable route id when this choice refers to a JSON route.
    #[must_use]
    pub fn route_id(&self) -> Option<&str> {
        match self {
            Self::PenguinPass => Some("penguin_pass"),
            Self::LonelyRoad => Some("lonely_road"),
            Self::MillbrookCrossing => Some("millbrook_crossing"),
            Self::RedrockCaldera => Some("redrock_caldera"),
            Self::Custom { id } => Some(id),
            Self::Generated { .. } | Self::Trail { .. } | Self::Endless { .. } => None,
        }
    }

    /// Bundled ride-music mood id (`energetic`, `cruising`, or `solitary`).
    #[must_use]
    pub fn mood_name(&self) -> &'static str {
        match self {
            Self::LonelyRoad => "solitary",
            Self::PenguinPass | Self::MillbrookCrossing | Self::RedrockCaldera => "energetic",
            Self::Generated {
                terrain: TerrainPreset::Mountain,
                ..
            }
            | Self::Trail {
                terrain: TerrainPreset::Mountain,
                ..
            } => "energetic",
            Self::Generated {
                terrain: TerrainPreset::Flat | TerrainPreset::Rolling | TerrainPreset::Desert,
                ..
            }
            | Self::Trail {
                terrain: TerrainPreset::Flat | TerrainPreset::Rolling | TerrainPreset::Desert,
                ..
            } => "cruising",
            Self::Custom { .. } => "energetic",
            Self::Endless { .. } => "cruising",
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
    #[must_use]
    pub fn description(&self) -> &'static str {
        match self {
            Self::PenguinPass => {
                "Hand-built 5 km alpine climb with steady hairpins to the pass, a rolling ridge, and a fast plunge back to the valley."
            }
            Self::LonelyRoad => {
                "An 18 km solitary highway across open wheatfields, red barns, and vast flat horizons — no bots, just you and the road."
            }
            Self::MillbrookCrossing => {
                "A 5.8 km alpine valley town circuit with cobbled streets, gravel towpath, a cobbled koppenberg kicker, and a flat waterfront sprint across three river bridges."
            }
            Self::RedrockCaldera => {
                "A 9.5 km desert Figure-8 circuit: Arroyo Oasis Town, a natural sandstone arch framing the horizon volcano, red-dirt badlands, a rock tunnel under a mesa overpass, the El Mirador canyon climb, and an oasis promenade sprint."
            }
            Self::Generated {
                terrain: TerrainPreset::Flat,
                ..
            } => {
                "Fast, level roads with sweeping bends built for steady tempo cruises, sprints, and big-ring spins."
            }
            Self::Generated {
                terrain: TerrainPreset::Rolling,
                ..
            } => {
                "Undulating country hills and punchy short climbs winding through green meadows and pine valleys."
            }
            Self::Generated {
                terrain: TerrainPreset::Mountain,
                ..
            } => {
                "Sustained alpine climbing, tight switchbacks, and high mountain ridges with sweeping descents."
            }
            Self::Generated {
                terrain: TerrainPreset::Desert,
                ..
            } => {
                "Sun-baked red rock straights, wide canyon bends, and long desert drags beneath open skies."
            }
            Self::Trail {
                terrain: TerrainPreset::Rolling,
                ..
            } => {
                "A gravel and dirt trail through hills and pines, a little steeper than the rolling road, with sharper descents."
            }
            Self::Trail {
                terrain: TerrainPreset::Desert,
                ..
            } => {
                "A gravel and dirt trail across the desert, a little steeper than the desert road, with sharper descents."
            }
            Self::Trail { .. } => {
                "A gravel and dirt trail, a little steeper than the paved road, with sharper descents."
            }
            Self::Custom { .. } => "",
            Self::Endless { .. } => {
                "An unbounded eastbound road over rolling hills with no finish line and no lap to count."
            }
        }
    }

    pub(crate) fn from_toml(value: &toml::Value) -> Option<Self> {
        if let Some(text) = value.as_str() {
            return match text {
                "penguin_pass" => Some(Self::PenguinPass),
                "lonely_road" => Some(Self::LonelyRoad),
                "millbrook_crossing" => Some(Self::MillbrookCrossing),
                "redrock_caldera" => Some(Self::RedrockCaldera),
                _ if is_route_id(text) => Some(Self::Custom {
                    id: text.to_owned(),
                }),
                _ => None,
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
        if table.get("kind").and_then(toml::Value::as_str) == Some("trail") {
            Some(Self::Trail {
                terrain,
                distance_km,
                seed,
            })
        } else {
            Some(Self::Generated {
                terrain,
                distance_km,
                seed,
            })
        }
    }
}

impl Serialize for CourseChoice {
    fn serialize<S>(&self, serializer: S) -> Result<S::Ok, S::Error>
    where
        S: Serializer,
    {
        match self {
            Self::PenguinPass => serializer.serialize_str("penguin_pass"),
            Self::LonelyRoad => serializer.serialize_str("lonely_road"),
            Self::MillbrookCrossing => serializer.serialize_str("millbrook_crossing"),
            Self::RedrockCaldera => serializer.serialize_str("redrock_caldera"),
            Self::Custom { id } => serializer.serialize_str(id),
            Self::Generated {
                terrain,
                distance_km,
                seed,
            } => {
                let mut map = serializer.serialize_map(Some(3))?;
                map.serialize_entry("terrain", terrain.as_str())?;
                map.serialize_entry("distance_km", distance_km)?;
                map.serialize_entry("seed", seed)?;
                map.end()
            }
            Self::Trail {
                terrain,
                distance_km,
                seed,
            } => {
                let mut map = serializer.serialize_map(Some(4))?;
                map.serialize_entry("terrain", terrain.as_str())?;
                map.serialize_entry("distance_km", distance_km)?;
                map.serialize_entry("seed", seed)?;
                map.serialize_entry("kind", "trail")?;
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
        Ok(Self::from_toml(&value).unwrap_or(Self::PenguinPass))
    }
}

/// One row of the course picker.
#[derive(Clone, Debug)]
pub struct CourseOption {
    /// Choice passed to [`crate::Session::set_course`].
    pub choice: CourseChoice,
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

/// Documented rolling seed. See `docs/route-generator.md`.
const ROLLING_SEED: u64 = 3;
/// Documented mountain seed.
const MOUNTAIN_SEED: u64 = 11;
/// Documented desert seed.
const DESERT_SEED: u64 = 7;
/// Rolling gravel trail seed.
const ROLLING_TRAIL_SEED: u64 = 13;
/// Desert gravel trail seed.
const DESERT_TRAIL_SEED: u64 = 17;
/// Flat seed from the 2 km fingerprint, used here for the 10 km row.
const FLAT_SEED: u64 = 1;
/// Default endless picker row and saved-settings seed.
const ENDLESS_SEED: u64 = 1;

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

pub(crate) fn route_spec_for_choice(choice: &CourseChoice) -> Result<RouteSpec, String> {
    match choice {
        CourseChoice::Generated {
            terrain,
            distance_km,
            seed,
        }
        | CourseChoice::Trail {
            terrain,
            distance_km,
            seed,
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

pub(crate) fn build_course(choice: &CourseChoice, custom: &[RouteEntry]) -> Result<Course, String> {
    match choice {
        CourseChoice::PenguinPass => Ok(Course::penguin_pass()),
        CourseChoice::LonelyRoad => Ok(Course::lonely_road()),
        CourseChoice::MillbrookCrossing => Ok(Course::millbrook_crossing()),
        CourseChoice::RedrockCaldera => Ok(Course::redrock_caldera()),
        CourseChoice::Custom { id } => custom
            .iter()
            .find(|entry| entry.id == *id)
            .map(|entry| entry.course.clone())
            .ok_or_else(|| format!("unknown route '{id}'")),
        CourseChoice::Generated { .. } | CourseChoice::Trail { .. } => {
            let spec = route_spec_for_choice(choice)?;
            generate(&spec)
                .map(|route| route.course().clone())
                .map_err(|err| format!("could not build {}: {err}", choice.label()))
                .map(|course| {
                    let bots = !matches!(choice, CourseChoice::Trail { .. });
                    course.with_meta(CourseMeta {
                        theme: choice.theme_name().to_owned(),
                        mood: choice.mood_name().to_owned(),
                        description: choice.description().to_owned(),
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
                theme: choice.theme_name().to_owned(),
                mood: choice.mood_name().to_owned(),
                description: choice.description().to_owned(),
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
                    CourseChoice::PenguinPass,
                    Some(detail),
                )
            }
        }
    }
}

pub(crate) fn option_from_course(choice: CourseChoice, course: &Course) -> CourseOption {
    let (min_grade_pct, max_grade_pct) = grade_span(course);
    CourseOption {
        choice: choice.clone(),
        name: course.name().to_owned(),
        length_m: course.length_m(),
        ascent_m: f64::from(course.total_ascent_m()),
        min_grade_pct,
        max_grade_pct,
        theme: course.theme().to_owned(),
        mood: course.mood().to_owned(),
        bots: course.bots(),
        profile: thumbnail(course),
        description: course.description().to_owned(),
        map_points: route_map(course),
    }
}

pub(crate) fn course_option(
    choice: &CourseChoice,
    custom: &[RouteEntry],
) -> Result<CourseOption, String> {
    match build_road(choice, false, custom)? {
        BuiltRoad::Course(course) => Ok(option_from_course(choice.clone(), &course)),
        BuiltRoad::Endless { route, name, meta } => {
            Ok(option_from_endless(choice.clone(), &route, &name, &meta))
        }
    }
}

fn option_from_endless(
    choice: CourseChoice,
    route: &EndlessRoute,
    name: &str,
    meta: &CourseMeta,
) -> CourseOption {
    let (min_grade_pct, max_grade_pct) = grade_span_path(route, ENDLESS_PREVIEW_M);
    CourseOption {
        choice,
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

fn default_choices() -> [CourseChoice; 14] {
    [
        CourseChoice::PenguinPass,
        CourseChoice::MillbrookCrossing,
        CourseChoice::RedrockCaldera,
        CourseChoice::Generated {
            terrain: TerrainPreset::Rolling,
            distance_km: 5,
            seed: ROLLING_SEED,
        },
        CourseChoice::Generated {
            terrain: TerrainPreset::Rolling,
            distance_km: 10,
            seed: ROLLING_SEED,
        },
        CourseChoice::Trail {
            terrain: TerrainPreset::Rolling,
            distance_km: 10,
            seed: ROLLING_TRAIL_SEED,
        },
        CourseChoice::Generated {
            terrain: TerrainPreset::Mountain,
            distance_km: 10,
            seed: MOUNTAIN_SEED,
        },
        CourseChoice::Generated {
            terrain: TerrainPreset::Desert,
            distance_km: 10,
            seed: DESERT_SEED,
        },
        CourseChoice::Trail {
            terrain: TerrainPreset::Desert,
            distance_km: 10,
            seed: DESERT_TRAIL_SEED,
        },
        CourseChoice::Generated {
            terrain: TerrainPreset::Flat,
            distance_km: 10,
            seed: FLAT_SEED,
        },
        CourseChoice::Generated {
            terrain: TerrainPreset::Rolling,
            distance_km: 20,
            seed: ROLLING_SEED,
        },
        CourseChoice::Generated {
            terrain: TerrainPreset::Desert,
            distance_km: 20,
            seed: DESERT_SEED,
        },
        // Endless row: open road, no lap; sits with the generated set before Lonely Road.
        CourseChoice::Endless { seed: ENDLESS_SEED },
        CourseChoice::LonelyRoad,
    ]
}

fn build_default_catalog() -> Vec<CourseOption> {
    default_choices()
        .into_iter()
        .map(|choice| {
            course_option(&choice, &[])
                .unwrap_or_else(|err| panic!("proof-of-concept route: {err}"))
        })
        .collect()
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
        let choice = CourseChoice::PenguinPass;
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
        assert_eq!(catalog.len(), 14);
        assert_eq!(catalog[1].name, "Millbrook Crossing");
        assert_eq!(catalog[1].theme, "alpine");
        assert_eq!(catalog[2].name, "Redrock Caldera");
        assert_eq!(catalog[2].theme, "desert");
        assert_eq!(catalog[5].name, "Rolling gravel 10 km");
        assert_eq!(catalog[5].theme, "alpine");
        assert!(!catalog[5].bots);
        assert_eq!(catalog[8].name, "Desert gravel 10 km");
        assert_eq!(catalog[8].theme, "desert");
        assert!(!catalog[8].bots);
        assert_eq!(catalog[10].name, "Rolling 20 km");
        assert_eq!(catalog[11].name, "Desert 20 km");
        assert_eq!(catalog[11].theme, "desert");
        assert_eq!(catalog[12].name, "Endless Road");
        assert_eq!(catalog[12].theme, "alpine");
        assert!(!catalog[12].bots);
        assert_eq!(catalog[13].name, "Lonely Road");
        assert_eq!(catalog[13].theme, "farmland");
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
        assert_eq!(CourseChoice::LonelyRoad.mood_name(), "solitary");
        assert_eq!(CourseChoice::PenguinPass.mood_name(), "energetic");
        assert_eq!(
            CourseChoice::Generated {
                terrain: TerrainPreset::Mountain,
                distance_km: 10,
                seed: MOUNTAIN_SEED,
            }
            .mood_name(),
            "energetic"
        );
        for terrain in [
            TerrainPreset::Desert,
            TerrainPreset::Flat,
            TerrainPreset::Rolling,
        ] {
            assert_eq!(
                CourseChoice::Generated {
                    terrain,
                    distance_km: 10,
                    seed: 1,
                }
                .mood_name(),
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
        let choice = CourseChoice::Trail {
            terrain: TerrainPreset::Rolling,
            distance_km: 10,
            seed: ROLLING_TRAIL_SEED,
        };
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
        let pass = prepare_road(&CourseChoice::PenguinPass, false, &[]).expect("pass");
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
        let lonely = CourseChoice::LonelyRoad;
        assert!(lonely.is_solitary());
        assert!(!lonely.is_rerollable());
        assert!(!CourseChoice::PenguinPass.is_solitary());
        assert!(
            CourseChoice::Generated {
                terrain: TerrainPreset::Flat,
                distance_km: 10,
                seed: 1,
            }
            .is_rerollable()
        );

        let value = toml::Value::try_from(&lonely).expect("serialize");
        assert_eq!(value.as_str(), Some("lonely_road"));
        let back = CourseChoice::from_toml(&value).expect("parse");
        assert_eq!(back, lonely);
        assert_eq!(back.theme_name(), "farmland");
    }
}
