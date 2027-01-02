//! `route.json` parse and validation for [`Course`](crate::course::Course).

use pp_core::RoadSurface;
use pp_theme::{self, validate_music_altitude_bands};
use serde::Deserialize;

use crate::course::{
    BranchRoad, CatalogMeta, Course, CourseCliff, CourseError, CourseGallery, CourseKind,
    CourseMeta, CourseRiver, CourseZone, Crossing, CrossingStyle, CrowdDensity, CutSide,
    GalleryKind, LandmarkSide, NamedSegment, NamedSegmentKind, PinnedLandmark, RiverPoint,
    RoadFurniture, RoadSign, SignStyle, SurfaceSpan, ZoneEnclosure, angle_diff, is_route_id,
    sample_arc, sample_line,
};

fn clamp_lap_end(value: f64, lap_length_m: f64) -> f64 {
    if value > lap_length_m && value - lap_length_m <= 1.0 {
        lap_length_m
    } else {
        value
    }
}

fn smoothstep(t: f64) -> f64 {
    let t = t.clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

pub(crate) fn smoothstep_integral(t: f64) -> f64 {
    let t = t.clamp(0.0, 1.0);
    let t3 = t * t * t;
    t3 - 0.5 * t3 * t
}

#[derive(Clone)]
pub(crate) struct Placed {
    pub(crate) s0: f64,
    pub(crate) x: f64,
    pub(crate) z: f64,
    pub(crate) heading: f64,
    pub(crate) kind: SegKind,
}

#[derive(Clone, Copy)]
pub(crate) enum SegKind {
    Line { length: f64 },
    Arc { radius: f64, angle: f64 },
}

#[derive(Clone)]
pub(crate) enum GradeSpan {
    Hold {
        length: f64,
        grade_pct: f64,
    },
    Smooth {
        length: f64,
        from_pct: f64,
        to_pct: f64,
    },
    Wave {
        length: f64,
        amplitude_pct: f64,
        cycles: u32,
    },
}

impl GradeSpan {
    pub(crate) fn length(&self) -> f64 {
        match *self {
            Self::Hold { length, .. } | Self::Smooth { length, .. } | Self::Wave { length, .. } => {
                length
            }
        }
    }

    fn start_grade(&self) -> f64 {
        match *self {
            Self::Hold { grade_pct, .. } => grade_pct,
            Self::Smooth { from_pct, .. } => from_pct,
            Self::Wave { .. } => 0.0,
        }
    }

    fn end_grade(&self) -> f64 {
        match *self {
            Self::Hold { grade_pct, .. } => grade_pct,
            Self::Smooth { to_pct, .. } => to_pct,
            Self::Wave { .. } => 0.0,
        }
    }

    pub(crate) fn grade_at(&self, s: f64) -> f64 {
        match *self {
            Self::Hold { grade_pct, .. } => grade_pct,
            Self::Smooth {
                length,
                from_pct,
                to_pct,
            } => {
                let t = if length > 0.0 { s / length } else { 0.0 };
                from_pct + (to_pct - from_pct) * smoothstep(t)
            }
            Self::Wave {
                length,
                amplitude_pct,
                cycles,
            } => {
                let omega = std::f64::consts::TAU * f64::from(cycles) / length;
                amplitude_pct * (omega * s).sin()
            }
        }
    }

    pub(crate) fn elev_gain(&self, s: f64) -> f64 {
        match *self {
            Self::Hold { grade_pct, .. } => grade_pct / 100.0 * s,
            Self::Smooth {
                length,
                from_pct,
                to_pct,
            } => {
                let t = if length > 0.0 {
                    (s / length).clamp(0.0, 1.0)
                } else {
                    0.0
                };
                (from_pct / 100.0) * s
                    + ((to_pct - from_pct) / 100.0) * length * smoothstep_integral(t)
            }
            Self::Wave {
                length,
                amplitude_pct,
                cycles,
            } => {
                let omega = std::f64::consts::TAU * f64::from(cycles) / length;
                if omega == 0.0 {
                    0.0
                } else {
                    (amplitude_pct / 100.0) / omega * (1.0 - (omega * s).cos())
                }
            }
        }
    }

    pub(crate) fn ascent_descent(&self) -> (f64, f64) {
        match *self {
            Self::Hold { length, grade_pct } => {
                let dy = grade_pct / 100.0 * length;
                if dy >= 0.0 { (dy, 0.0) } else { (0.0, -dy) }
            }
            Self::Smooth {
                length,
                from_pct,
                to_pct,
            } => smooth_ascent_descent(length, from_pct, to_pct),
            Self::Wave {
                length,
                amplitude_pct,
                ..
            } => {
                let ascent = (amplitude_pct / 100.0).abs() * length / std::f64::consts::PI;
                (ascent, ascent)
            }
        }
    }
}

fn smooth_ascent_descent(length: f64, from_pct: f64, to_pct: f64) -> (f64, f64) {
    let span = GradeSpan::Smooth {
        length,
        from_pct,
        to_pct,
    };
    let dy_end = span.elev_gain(length);
    if from_pct * to_pct < 0.0 {
        let target = -from_pct / (to_pct - from_pct);
        let mut lo = 0.0;
        let mut hi = 1.0;
        for _ in 0..60 {
            let mid = 0.5 * (lo + hi);
            if smoothstep(mid) < target {
                lo = mid;
            } else {
                hi = mid;
            }
        }
        let s_root = 0.5 * (lo + hi) * length;
        let dy_root = span.elev_gain(s_root);
        if from_pct > 0.0 {
            (dy_root.max(0.0), (dy_root - dy_end).max(0.0))
        } else {
            ((dy_end - dy_root).max(0.0), (-dy_root).max(0.0))
        }
    } else if dy_end >= 0.0 {
        (dy_end, 0.0)
    } else {
        (0.0, -dy_end)
    }
}

const MAX_ABS_GRADE_PCT: f64 = 100.0;
const POSITION_TOL_M: f64 = 1.0e-3;
const HEADING_TOL_RAD: f64 = 1.0e-5;
const ELEVATION_TOL_M: f64 = 1.0e-3;
const GRADE_MATCH_TOL: f64 = 1.0e-3;
const SPAN_SUM_TOL_M: f64 = 1.0e-4;
const SURFACE_GAP_TOL_M: f64 = 1.0e-3;

fn default_true() -> bool {
    true
}

fn default_scatter_density() -> f32 {
    1.0
}

fn default_landmark_road_m() -> f32 {
    24.0
}

fn default_landmark_footprint_m() -> f32 {
    14.0
}

fn default_gallery_open_side() -> LandmarkSide {
    LandmarkSide::Right
}

fn default_branch_angle_deg() -> f32 {
    65.0
}

fn default_branch_length_m() -> f32 {
    70.0
}

fn default_branch_width_m() -> f32 {
    5.8
}

fn default_branch_surface() -> RoadSurface {
    RoadSurface::Smooth
}

fn optional_pack_key(value: Option<&str>, field: &str) -> Result<Option<String>, CourseError> {
    match value {
        None => Ok(None),
        Some(raw) => {
            let trimmed = raw.trim();
            if trimmed.is_empty() {
                Err(CourseError::new(format!("{field} must not be empty")))
            } else {
                Ok(Some(trimmed.to_owned()))
            }
        }
    }
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct CourseFile {
    name: String,
    #[serde(default = "default_true")]
    closed: bool,
    #[serde(default)]
    description: Option<String>,
    #[serde(default)]
    theme: Option<String>,
    #[serde(default)]
    mood: Option<String>,
    #[serde(default)]
    bots: Option<bool>,
    #[serde(default)]
    arcade: Option<bool>,
    #[serde(default)]
    horizon_bearing_rad: Option<f32>,
    #[serde(default)]
    road_wear: Option<u8>,
    start: StartFile,
    segments: Vec<SegmentFile>,
    #[serde(default)]
    grade: Vec<GradeFile>,
    #[serde(default)]
    centerline: Vec<[f64; 3]>,
    #[serde(default)]
    crossings: Vec<CrossingFile>,
    #[serde(default)]
    kind: Option<String>,
    #[serde(default)]
    surfaces: Vec<SurfaceSpanFile>,
    #[serde(default)]
    zones: Vec<CourseZoneFile>,
    #[serde(default)]
    landmarks: Vec<PinnedLandmarkFile>,
    #[serde(default)]
    signs: Vec<RoadSignFile>,
    #[serde(default)]
    named_segments: Vec<NamedSegmentFile>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    galleries: Vec<CourseGalleryFile>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    cliffs: Vec<CourseCliffFile>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    branch_roads: Vec<BranchRoadFile>,
    #[serde(default)]
    rivers: Vec<CourseRiverFile>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    water_table_y: Option<f32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    trough: Option<crate::Trough>,
    #[serde(default)]
    catalog: Option<CatalogFile>,
    #[serde(default)]
    records_key: Option<String>,
    #[serde(default)]
    badge_id: Option<String>,
    #[serde(default)]
    layout_seed: Option<u64>,
    #[serde(default)]
    music_altitude: Vec<pp_theme::MusicAltitudeBand>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct CatalogFile {
    #[serde(default)]
    builtin: Option<bool>,
    #[serde(default)]
    order: Option<i32>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct CourseZoneFile {
    id: String,
    start_m: f64,
    end_m: f64,
    #[serde(default)]
    enclosure: ZoneEnclosure,
    #[serde(default)]
    cut_side: CutSide,
    #[serde(default = "default_scatter_density")]
    scatter_density: f32,
    #[serde(default)]
    crowds: CrowdDensity,
    #[serde(default)]
    furniture: RoadFurniture,
    #[serde(default)]
    music: Option<String>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct PinnedLandmarkFile {
    id: String,
    distance_m: f64,
    #[serde(default)]
    side: LandmarkSide,
    #[serde(default = "default_landmark_road_m")]
    road_m: f32,
    #[serde(default = "default_landmark_footprint_m")]
    footprint_m: f32,
    #[serde(default)]
    parallel_to_road: bool,
}

fn default_sign_yaw_deg() -> f32 {
    12.0
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RoadSignFile {
    distance_m: f64,
    #[serde(default)]
    side: LandmarkSide,
    #[serde(default)]
    style: Option<SignStyle>,
    title: String,
    #[serde(default)]
    subtitle: Option<String>,
    #[serde(default)]
    back_title: Option<String>,
    #[serde(default)]
    back_subtitle: Option<String>,
    #[serde(default)]
    target_distance_m: Option<f64>,
    #[serde(default)]
    road_m: Option<f32>,
    #[serde(default = "default_sign_yaw_deg")]
    yaw_deg: f32,
    #[serde(default)]
    one_way: bool,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct NamedSegmentFile {
    id: String,
    name: String,
    kind: NamedSegmentKind,
    start_m: f64,
    end_m: f64,
    #[serde(default)]
    category: Option<String>,
    #[serde(default)]
    music: Option<String>,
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

fn parse_optional_music(raw: Option<&str>, context: &str) -> Result<Option<String>, CourseError> {
    match raw {
        None => Ok(None),
        Some(s) => {
            let trimmed = s.trim();
            if !pp_theme::is_valid_music_spec(trimmed) {
                return Err(CourseError::new(format!(
                    "{context} music '{s}' is not valid"
                )));
            }
            Ok(Some(normalize_music_spec(trimmed)))
        }
    }
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct CourseGalleryFile {
    start_m: f64,
    length_m: f64,
    kind: GalleryKind,
    #[serde(default = "default_gallery_open_side")]
    open_side: LandmarkSide,
}

/// Carriageway protection radius in metres; cliff `toe_m` must stay outside this.
const CARRIAGEWAY_FLAT_M: f32 = 5.2;

fn default_cliff_toe_m() -> f32 {
    7.2
}

fn default_cliff_crest_m() -> f32 {
    9.0
}

fn default_cliff_crest_height_m() -> f32 {
    16.0
}

fn default_cliff_slope_limit() -> f32 {
    20.0
}

fn default_cliff_fade_m() -> f32 {
    36.0
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct CourseCliffFile {
    start_m: f64,
    length_m: f64,
    side: LandmarkSide,
    #[serde(default = "default_cliff_toe_m")]
    toe_m: f32,
    #[serde(default = "default_cliff_crest_m")]
    crest_m: f32,
    #[serde(default = "default_cliff_crest_height_m")]
    crest_height_m: f32,
    #[serde(default = "default_cliff_slope_limit")]
    slope_limit: f32,
    #[serde(default = "default_cliff_fade_m")]
    fade_m: f32,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct BranchRoadFile {
    at_m: f64,
    side: LandmarkSide,
    #[serde(default = "default_branch_angle_deg")]
    angle_deg: f32,
    #[serde(default = "default_branch_length_m")]
    length_m: f32,
    #[serde(default = "default_branch_width_m")]
    width_m: f32,
    #[serde(default = "default_branch_surface")]
    surface: RoadSurface,
    #[serde(default)]
    grade_pct: f32,
    #[serde(default)]
    closed_gate: bool,
    #[serde(default)]
    label: Option<String>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct SurfaceSpanFile {
    start_m: f64,
    length_m: f64,
    surface: RoadSurface,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct CrossingFile {
    start_m: f64,
    length_m: f64,
    drop_m: f64,
    surface: RoadSurface,
    #[serde(default)]
    style: CrossingStyle,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CourseRiverFile {
    pub(crate) id: String,
    pub(crate) width_m: f32,
    pub(crate) depth_m: f32,
    #[serde(default)]
    pub(crate) valley_width_m: f32,
    pub(crate) points: Vec<RiverPoint>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct StartFile {
    x: f64,
    z: f64,
    heading_rad: f64,
}

#[derive(Debug, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
enum SegmentFile {
    Line { length_m: f64 },
    Arc { radius_m: f64, angle_rad: f64 },
}

#[derive(Debug, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
enum GradeFile {
    Hold {
        length_m: f64,
        grade_pct: f64,
    },
    Smooth {
        length_m: f64,
        to_grade_pct: f64,
    },
    Wave {
        length_m: f64,
        amplitude_pct: f64,
        cycles: u32,
    },
}

pub(crate) fn parse_course(data: &str) -> Result<Course, CourseError> {
    let file: CourseFile = serde_json::from_str(data)
        .map_err(|err| CourseError::new(format!("invalid JSON: {err}")))?;
    if file.name.trim().is_empty() {
        return Err(CourseError::new("name must not be empty"));
    }
    let theme = file.theme.as_deref().unwrap_or("alpine").trim();
    if theme.is_empty() || !is_route_id(theme) {
        return Err(CourseError::new(format!(
            "theme '{theme}' is not a valid theme name"
        )));
    }
    let mood = file.mood.as_deref().unwrap_or("energetic").trim();
    if !matches!(mood, "energetic" | "cruising" | "solitary") {
        return Err(CourseError::new(format!("mood '{mood}' is not valid")));
    }
    let description = file.description.as_deref().unwrap_or("").trim().to_owned();
    let bots = file.bots.unwrap_or(true);
    let arcade = file.arcade.unwrap_or(true);
    if let Some(bearing) = file.horizon_bearing_rad
        && !bearing.is_finite()
    {
        return Err(CourseError::new("horizon_bearing_rad must be finite"));
    }
    if let Some(wear) = file.road_wear
        && !(1..=10).contains(&wear)
    {
        return Err(CourseError::new("road_wear must be between 1 and 10"));
    }
    if let Some(wy) = file.water_table_y
        && !wy.is_finite()
    {
        return Err(CourseError::new("water_table_y must be finite"));
    }
    if let Some(trough) = &file.trough {
        trough.validate()?;
    }
    let records_key = optional_pack_key(file.records_key.as_deref(), "records_key")?;
    let badge_id = optional_pack_key(file.badge_id.as_deref(), "badge_id")?;
    let catalog = match &file.catalog {
        Some(catalog) => CatalogMeta {
            builtin: catalog.builtin,
            order: catalog.order,
        },
        None => CatalogMeta::default(),
    };
    let meta = CourseMeta {
        theme: theme.to_owned(),
        mood: mood.to_owned(),
        description,
        bots,
        arcade,
        horizon_bearing_rad: file.horizon_bearing_rad,
        road_wear: file.road_wear,
        catalog,
        records_key,
        badge_id,
        layout_seed: file.layout_seed,
    };
    let kind = parse_kind(file.kind.as_deref())?;
    if !file.start.x.is_finite() || !file.start.z.is_finite() || !file.start.heading_rad.is_finite()
    {
        return Err(CourseError::new("start pose is not finite"));
    }
    if file.segments.is_empty() {
        return Err(CourseError::new("course needs at least one segment"));
    }

    let placed = place_segments(&file)?;
    let horizontal_m = placed
        .last()
        .map(|seg| seg.s0 + horizontal_len(&seg.kind))
        .unwrap_or(0.0);
    if horizontal_m < 1.0 {
        return Err(CourseError::new("horizontal length must be at least 1 m"));
    }
    let closed = file.closed;
    if closed {
        let (end_x, end_z, end_h) = end_pose(&placed);
        let gap = (end_x - file.start.x).hypot(end_z - file.start.z);
        if gap > POSITION_TOL_M {
            return Err(CourseError::new(format!(
                "path does not close: gap is {gap} m"
            )));
        }
        let heading_gap = angle_diff(end_h, file.start.heading_rad).abs();
        if heading_gap > HEADING_TOL_RAD {
            return Err(CourseError::new(format!(
                "heading does not close: error is {heading_gap} rad"
            )));
        }
    }

    let centerline = if file.centerline.is_empty() {
        None
    } else {
        Some(std::sync::Arc::new(crate::centerline::Centerline::parse(
            &file.centerline,
            closed,
        )?))
    };
    let grade = if centerline.is_some() {
        Vec::new()
    } else if file.grade.is_empty() {
        vec![GradeSpan::Hold {
            length: horizontal_m,
            grade_pct: 0.0,
        }]
    } else {
        parse_grade(&file.grade, horizontal_m, closed)?
    };
    let mut ascent = 0.0;
    let mut descent = 0.0;
    if let Some(line) = &centerline {
        ascent = line.total_ascent_m();
    } else {
        for span in &grade {
            let (up, down) = span.ascent_descent();
            ascent += up;
            descent += down;
        }
        if closed {
            let net = ascent - descent;
            if net.abs() > ELEVATION_TOL_M {
                return Err(CourseError::new(format!(
                    "net elevation is {net} m; a closed loop must return to the datum"
                )));
            }
        }
    }

    let horizontal_m = centerline
        .as_ref()
        .map(|line| line.horizontal_m())
        .unwrap_or(horizontal_m);

    validate_music_altitude_bands(&file.music_altitude).map_err(CourseError::new)?;
    let music_altitude = file
        .music_altitude
        .into_iter()
        .map(|band| pp_theme::MusicAltitudeBand {
            min_m: band.min_m,
            max_m: band.max_m,
            music: normalize_music_spec(&band.music),
        })
        .collect();

    let draft = Course {
        name: file.name,
        meta,
        closed,
        reversed: false,
        length_m: 0.0,
        horizontal_m,
        total_ascent_m: ascent as f32,
        placed,
        grade,
        centerline,
        kind,
        surfaces: Vec::new(),
        crossings: Vec::new(),
        zones: Vec::new(),
        landmarks: Vec::new(),
        signs: Vec::new(),
        named_segments: Vec::new(),
        galleries: Vec::new(),
        cliffs: Vec::new(),
        branch_roads: Vec::new(),
        rivers: Vec::new(),
        water_table_y: file.water_table_y,
        trough: file.trough.clone().map(std::sync::Arc::new),
        music_altitude,
        s_h_at_s3d: Vec::new(),
    };
    let (length_m, s_h_at_s3d) = if let Some(line) = &draft.centerline {
        (line.length_m(), line.arc_table())
    } else {
        build_arc_table(&draft)
    };
    let crossings = parse_crossings(&file.crossings, length_m)?;
    let surfaces = parse_surfaces(&file.surfaces, length_m, kind)?;
    let zones = parse_zones(&file.zones, length_m)?;
    let landmarks = parse_landmarks(&file.landmarks, length_m)?;
    let signs = parse_signs(&file.signs, length_m)?;
    let named_segments = parse_named_segments(&file.named_segments, length_m)?;
    let galleries = parse_galleries(&file.galleries, length_m)?;
    let cliffs = parse_cliffs(&file.cliffs, length_m)?;
    let branch_roads = parse_branch_roads(&file.branch_roads, length_m)?;
    let rivers = parse_rivers(&file.rivers)?;
    Ok(Course {
        length_m,
        s_h_at_s3d,
        crossings,
        surfaces,
        zones,
        landmarks,
        signs,
        named_segments,
        galleries,
        cliffs,
        branch_roads,
        rivers,
        ..draft
    })
}

fn parse_zones(file: &[CourseZoneFile], lap_length_m: f64) -> Result<Vec<CourseZone>, CourseError> {
    let mut zones = Vec::with_capacity(file.len());
    for (index, entry) in file.iter().enumerate() {
        let id = entry.id.trim();
        if id.is_empty() {
            return Err(CourseError::new(format!(
                "zone {index} id must not be empty"
            )));
        }
        if !entry.start_m.is_finite() || !entry.end_m.is_finite() {
            return Err(CourseError::new(format!(
                "zone {index} distances must be finite"
            )));
        }
        if entry.start_m < 0.0 {
            return Err(CourseError::new(format!(
                "zone {index} start_m must be non-negative"
            )));
        }
        if entry.end_m <= entry.start_m {
            return Err(CourseError::new(format!(
                "zone {index} start_m must be less than end_m"
            )));
        }
        let end_m = clamp_lap_end(entry.end_m, lap_length_m);
        if end_m > lap_length_m + 1.0e-9 {
            return Err(CourseError::new(format!(
                "zone {index} ends at {} m past the {lap_length_m} m lap",
                entry.end_m
            )));
        }
        if !entry.scatter_density.is_finite() || !(0.0..=3.0).contains(&entry.scatter_density) {
            return Err(CourseError::new(format!(
                "zone {index} scatter_density {} must be within 0.0..=3.0",
                entry.scatter_density
            )));
        }
        let music = parse_optional_music(entry.music.as_deref(), &format!("zone {index}"))?;
        zones.push(CourseZone {
            id: id.to_owned(),
            start_m: entry.start_m,
            end_m,
            enclosure: entry.enclosure,
            cut_side: entry.cut_side,
            scatter_density: entry.scatter_density,
            crowds: entry.crowds,
            furniture: entry.furniture,
            music,
        });
    }
    let mut order: Vec<usize> = (0..zones.len()).collect();
    order.sort_by(|&a, &b| zones[a].start_m.total_cmp(&zones[b].start_m));
    for pair in order.windows(2) {
        let left = &zones[pair[0]];
        let right = &zones[pair[1]];
        if left.end_m > right.start_m + 1.0e-9 {
            return Err(CourseError::new(format!(
                "zone {} overlaps zone {}",
                pair[0], pair[1]
            )));
        }
    }
    Ok(order.into_iter().map(|i| zones[i].clone()).collect())
}

fn parse_landmarks(
    file: &[PinnedLandmarkFile],
    lap_length_m: f64,
) -> Result<Vec<PinnedLandmark>, CourseError> {
    let mut landmarks = Vec::with_capacity(file.len());
    for (index, entry) in file.iter().enumerate() {
        let id = entry.id.trim();
        if id.is_empty() {
            return Err(CourseError::new(format!(
                "landmark {index} id must not be empty"
            )));
        }
        let distance_m = clamp_lap_end(entry.distance_m, lap_length_m);
        if !distance_m.is_finite() || distance_m < 0.0 || distance_m > lap_length_m + 1.0e-9 {
            return Err(CourseError::new(format!(
                "landmark {index} distance_m {} must be within 0.0..={lap_length_m}",
                entry.distance_m
            )));
        }
        if !entry.road_m.is_finite() || !(0.0..=150.0).contains(&entry.road_m) {
            return Err(CourseError::new(format!(
                "landmark {index} road_m {} must be within 0.0..=150.0",
                entry.road_m
            )));
        }
        if !entry.footprint_m.is_finite() || !(1.0..=80.0).contains(&entry.footprint_m) {
            return Err(CourseError::new(format!(
                "landmark {index} footprint_m {} must be within 1.0..=80.0",
                entry.footprint_m
            )));
        }
        landmarks.push(PinnedLandmark {
            id: id.to_owned(),
            distance_m,
            side: entry.side,
            road_m: entry.road_m,
            footprint_m: entry.footprint_m,
            parallel_to_road: entry.parallel_to_road,
        });
    }
    landmarks.sort_by(|a, b| a.distance_m.total_cmp(&b.distance_m));
    Ok(landmarks)
}

fn sign_side_valid(side: LandmarkSide) -> bool {
    matches!(side, LandmarkSide::Left | LandmarkSide::Right)
}

fn parse_sign_copy_field(
    index: usize,
    field: &str,
    raw: &str,
    required: bool,
) -> Result<String, CourseError> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        if required {
            return Err(CourseError::new(format!(
                "sign {index} {field} must not be empty"
            )));
        }
        return Err(CourseError::new(format!(
            "sign {index} {field} must not be blank when present"
        )));
    }
    let chars = trimmed.chars().count();
    if chars > 28 {
        return Err(CourseError::new(format!(
            "sign {index} {field} has {chars} characters (limit 28)"
        )));
    }
    Ok(trimmed.to_owned())
}

fn parse_optional_sign_copy(
    index: usize,
    field: &str,
    raw: Option<&String>,
) -> Result<Option<String>, CourseError> {
    match raw {
        None => Ok(None),
        Some(s) => parse_sign_copy_field(index, field, s, false).map(Some),
    }
}

fn parse_signs(file: &[RoadSignFile], lap_length_m: f64) -> Result<Vec<RoadSign>, CourseError> {
    let mut signs = Vec::with_capacity(file.len());
    for (index, entry) in file.iter().enumerate() {
        let distance_m = clamp_lap_end(entry.distance_m, lap_length_m);
        if !distance_m.is_finite() || distance_m < 0.0 || distance_m > lap_length_m + 1.0e-9 {
            return Err(CourseError::new(format!(
                "sign {index} distance_m {} must be within 0.0..={lap_length_m}",
                entry.distance_m
            )));
        }
        if !sign_side_valid(entry.side) {
            return Err(CourseError::new(format!(
                "sign {index} side must be left or right"
            )));
        }
        let title = parse_sign_copy_field(index, "title", &entry.title, true)?;
        let subtitle = parse_optional_sign_copy(index, "subtitle", entry.subtitle.as_ref())?;
        let back_title = parse_optional_sign_copy(index, "back_title", entry.back_title.as_ref())?;
        let back_subtitle =
            parse_optional_sign_copy(index, "back_subtitle", entry.back_subtitle.as_ref())?;
        if let Some(target) = entry.target_distance_m {
            let target = clamp_lap_end(target, lap_length_m);
            if !target.is_finite() || target < 0.0 || target > lap_length_m + 1.0e-9 {
                return Err(CourseError::new(format!(
                    "sign {index} target_distance_m {} must be within 0.0..={lap_length_m}",
                    entry.target_distance_m.unwrap()
                )));
            }
        }
        if let Some(road_m) = entry.road_m
            && (!road_m.is_finite() || !(3.5..=12.0).contains(&road_m))
        {
            return Err(CourseError::new(format!(
                "sign {index} road_m {} must be within 3.5..=12.0",
                road_m
            )));
        }
        if !entry.yaw_deg.is_finite() || !(-35.0..=35.0).contains(&entry.yaw_deg) {
            return Err(CourseError::new(format!(
                "sign {index} yaw_deg {} must be within -35.0..=35.0",
                entry.yaw_deg
            )));
        }
        signs.push(RoadSign {
            distance_m,
            side: entry.side,
            style: entry.style,
            title,
            subtitle,
            back_title,
            back_subtitle,
            target_distance_m: entry
                .target_distance_m
                .map(|t| clamp_lap_end(t, lap_length_m)),
            road_m: entry.road_m,
            yaw_deg: entry.yaw_deg,
            one_way: entry.one_way,
        });
    }
    signs.sort_by(|a, b| a.distance_m.total_cmp(&b.distance_m));
    Ok(signs)
}

fn parse_named_segments(
    file: &[NamedSegmentFile],
    lap_length_m: f64,
) -> Result<Vec<NamedSegment>, CourseError> {
    let mut segments = Vec::with_capacity(file.len());
    for (index, entry) in file.iter().enumerate() {
        let id = entry.id.trim();
        if id.is_empty() {
            return Err(CourseError::new(format!(
                "named_segment {index} id must not be empty"
            )));
        }
        let name = entry.name.trim();
        if name.is_empty() {
            return Err(CourseError::new(format!(
                "named_segment {index} name must not be empty"
            )));
        }
        if !entry.start_m.is_finite() || !entry.end_m.is_finite() {
            return Err(CourseError::new(format!(
                "named_segment {index} distances must be finite"
            )));
        }
        if entry.start_m < 0.0 || entry.start_m > lap_length_m + 1.0e-9 {
            return Err(CourseError::new(format!(
                "named_segment {index} start_m {} must be within 0.0..={lap_length_m}",
                entry.start_m
            )));
        }
        let end_m = clamp_lap_end(entry.end_m, lap_length_m);
        if end_m < 0.0 || end_m > lap_length_m + 1.0e-9 {
            return Err(CourseError::new(format!(
                "named_segment {index} end_m {} must be within 0.0..={lap_length_m}",
                entry.end_m
            )));
        }
        if (entry.start_m - entry.end_m).abs() < 1.0e-6 {
            return Err(CourseError::new(format!(
                "named_segment {index} start_m and end_m must differ"
            )));
        }
        let category = match entry.category.as_deref() {
            Some(raw) => {
                let trimmed = raw.trim();
                if trimmed.is_empty() {
                    return Err(CourseError::new(format!(
                        "named_segment {index} category must not be empty"
                    )));
                }
                Some(trimmed.to_owned())
            }
            None => None,
        };
        let music =
            parse_optional_music(entry.music.as_deref(), &format!("named_segment {index}"))?;
        segments.push(NamedSegment {
            id: id.to_owned(),
            name: name.to_owned(),
            kind: entry.kind,
            start_m: entry.start_m,
            end_m,
            category,
            music,
        });
    }
    Ok(segments)
}

fn parse_galleries(
    file: &[CourseGalleryFile],
    lap_length_m: f64,
) -> Result<Vec<CourseGallery>, CourseError> {
    let mut galleries = Vec::with_capacity(file.len());
    for (index, entry) in file.iter().enumerate() {
        if !entry.start_m.is_finite() || !entry.length_m.is_finite() {
            return Err(CourseError::new(format!(
                "gallery {index} distances must be finite"
            )));
        }
        if entry.length_m < 8.0 {
            return Err(CourseError::new(format!(
                "gallery {index} length_m {} must be at least 8.0 m",
                entry.length_m
            )));
        }
        if entry.start_m < 0.0 {
            return Err(CourseError::new(format!(
                "gallery {index} start_m must be non-negative"
            )));
        }
        let end = clamp_lap_end(entry.start_m + entry.length_m, lap_length_m);
        if end > lap_length_m + 1.0e-9 {
            return Err(CourseError::new(format!(
                "gallery {index} ends at {end} m past the {lap_length_m} m lap"
            )));
        }
        galleries.push(CourseGallery {
            start_m: entry.start_m,
            length_m: entry.length_m,
            kind: entry.kind,
            open_side: entry.open_side,
        });
    }
    let mut order: Vec<usize> = (0..galleries.len()).collect();
    order.sort_by(|&a, &b| galleries[a].start_m.total_cmp(&galleries[b].start_m));
    for pair in order.windows(2) {
        let left = &galleries[pair[0]];
        let right = &galleries[pair[1]];
        if left.start_m + left.length_m > right.start_m + 1.0e-9 {
            return Err(CourseError::new(format!(
                "gallery {} overlaps gallery {}",
                pair[0], pair[1]
            )));
        }
    }
    Ok(order.into_iter().map(|i| galleries[i].clone()).collect())
}

fn cliff_side_valid(side: LandmarkSide) -> bool {
    matches!(side, LandmarkSide::Left | LandmarkSide::Right)
}

fn parse_cliffs(
    file: &[CourseCliffFile],
    lap_length_m: f64,
) -> Result<Vec<CourseCliff>, CourseError> {
    let mut cliffs = Vec::with_capacity(file.len());
    for (index, entry) in file.iter().enumerate() {
        if !entry.start_m.is_finite() || !entry.length_m.is_finite() {
            return Err(CourseError::new(format!(
                "cliff {index} distances must be finite"
            )));
        }
        if !cliff_side_valid(entry.side) {
            return Err(CourseError::new(format!(
                "cliff {index} side must be left or right"
            )));
        }
        if entry.length_m < 8.0 {
            return Err(CourseError::new(format!(
                "cliff {index} length_m {} must be at least 8.0 m",
                entry.length_m
            )));
        }
        if entry.start_m < 0.0 {
            return Err(CourseError::new(format!(
                "cliff {index} start_m must be non-negative"
            )));
        }
        let end = clamp_lap_end(entry.start_m + entry.length_m, lap_length_m);
        if end > lap_length_m + 1.0e-9 {
            return Err(CourseError::new(format!(
                "cliff {index} ends at {end} m past the {lap_length_m} m lap"
            )));
        }
        if !entry.toe_m.is_finite() || entry.toe_m <= CARRIAGEWAY_FLAT_M {
            return Err(CourseError::new(format!(
                "cliff {index} toe_m {} must be greater than {CARRIAGEWAY_FLAT_M} m",
                entry.toe_m
            )));
        }
        if !entry.crest_m.is_finite() || entry.crest_m <= entry.toe_m {
            return Err(CourseError::new(format!(
                "cliff {index} crest_m {} must be greater than toe_m {}",
                entry.crest_m, entry.toe_m
            )));
        }
        if !entry.crest_height_m.is_finite() || entry.crest_height_m <= 0.0 {
            return Err(CourseError::new(format!(
                "cliff {index} crest_height_m must be positive"
            )));
        }
        if !entry.slope_limit.is_finite() || entry.slope_limit <= 0.0 {
            return Err(CourseError::new(format!(
                "cliff {index} slope_limit must be positive"
            )));
        }
        if !entry.fade_m.is_finite() || entry.fade_m <= 0.0 {
            return Err(CourseError::new(format!(
                "cliff {index} fade_m must be positive"
            )));
        }
        cliffs.push(CourseCliff {
            start_m: entry.start_m,
            length_m: entry.length_m,
            side: entry.side,
            toe_m: entry.toe_m,
            crest_m: entry.crest_m,
            crest_height_m: entry.crest_height_m,
            slope_limit: entry.slope_limit,
            fade_m: entry.fade_m,
        });
    }
    cliffs.sort_by(|a, b| a.start_m.total_cmp(&b.start_m));
    Ok(cliffs)
}

fn branch_side_valid(side: LandmarkSide) -> bool {
    matches!(side, LandmarkSide::Left | LandmarkSide::Right)
}

fn parse_branch_roads(
    file: &[BranchRoadFile],
    lap_length_m: f64,
) -> Result<Vec<BranchRoad>, CourseError> {
    let mut branches = Vec::with_capacity(file.len());
    for (index, entry) in file.iter().enumerate() {
        if !entry.at_m.is_finite() {
            return Err(CourseError::new(format!(
                "branch_road {index} at_m must be finite"
            )));
        }
        if entry.at_m < 0.0 || entry.at_m >= lap_length_m - 1.0e-9 {
            return Err(CourseError::new(format!(
                "branch_road {index} at_m {} must be within 0.0..{lap_length_m}",
                entry.at_m
            )));
        }
        if !branch_side_valid(entry.side) {
            return Err(CourseError::new(format!(
                "branch_road {index} side must be left or right"
            )));
        }
        if !entry.angle_deg.is_finite() || !(20.0..=160.0).contains(&entry.angle_deg) {
            return Err(CourseError::new(format!(
                "branch_road {index} angle_deg {} must be within 20.0..=160.0",
                entry.angle_deg
            )));
        }
        if !entry.length_m.is_finite() || !(15.0..=250.0).contains(&entry.length_m) {
            return Err(CourseError::new(format!(
                "branch_road {index} length_m {} must be within 15.0..=250.0",
                entry.length_m
            )));
        }
        if !entry.width_m.is_finite() || !(3.0..=9.0).contains(&entry.width_m) {
            return Err(CourseError::new(format!(
                "branch_road {index} width_m {} must be within 3.0..=9.0",
                entry.width_m
            )));
        }
        if !entry.grade_pct.is_finite() || !(-18.0..=18.0).contains(&entry.grade_pct) {
            return Err(CourseError::new(format!(
                "branch_road {index} grade_pct {} must be within -18.0..=18.0",
                entry.grade_pct
            )));
        }
        let label = match entry.label.as_deref() {
            Some(raw) => {
                let trimmed = raw.trim();
                if trimmed.is_empty() {
                    return Err(CourseError::new(format!(
                        "branch_road {index} label must not be empty"
                    )));
                }
                Some(trimmed.to_owned())
            }
            None => None,
        };
        branches.push(BranchRoad {
            at_m: entry.at_m,
            side: entry.side,
            angle_deg: entry.angle_deg,
            length_m: entry.length_m,
            width_m: entry.width_m,
            surface: entry.surface,
            grade_pct: entry.grade_pct,
            closed_gate: entry.closed_gate,
            label,
        });
    }
    branches.sort_by(|a, b| a.at_m.total_cmp(&b.at_m));
    Ok(branches)
}

fn parse_kind(kind: Option<&str>) -> Result<CourseKind, CourseError> {
    match kind.map(str::trim).unwrap_or("road") {
        "road" => Ok(CourseKind::Road),
        "trail" => Ok(CourseKind::Trail),
        other => Err(CourseError::new(format!("kind '{other}' is not valid"))),
    }
}

fn parse_surfaces(
    file: &[SurfaceSpanFile],
    lap_length_m: f64,
    kind: CourseKind,
) -> Result<Vec<SurfaceSpan>, CourseError> {
    let mut surfaces = Vec::with_capacity(file.len());
    for (index, entry) in file.iter().enumerate() {
        if !entry.start_m.is_finite() || !entry.length_m.is_finite() {
            return Err(CourseError::new(format!(
                "surface span {index} distances must be finite"
            )));
        }
        if entry.length_m <= 0.0 {
            return Err(CourseError::new(format!(
                "surface span {index} length_m must be positive"
            )));
        }
        if entry.start_m < 0.0 {
            return Err(CourseError::new(format!(
                "surface span {index} start_m must be non-negative"
            )));
        }
        let end = clamp_lap_end(entry.start_m + entry.length_m, lap_length_m);
        if end > lap_length_m + 1.0e-9 {
            return Err(CourseError::new(format!(
                "surface span {index} ends at {end} m past the {lap_length_m} m lap"
            )));
        }
        if matches!(kind, CourseKind::Trail)
            && !matches!(entry.surface, RoadSurface::Gravel | RoadSurface::OffRoad)
        {
            return Err(CourseError::new(format!(
                "surface span {index} on a trail must be gravel or off-road"
            )));
        }
        surfaces.push(SurfaceSpan {
            start_m: entry.start_m,
            length_m: entry.length_m,
            surface: entry.surface,
        });
    }
    let mut order: Vec<usize> = (0..surfaces.len()).collect();
    order.sort_by(|&a, &b| {
        surfaces[a]
            .start_m
            .partial_cmp(&surfaces[b].start_m)
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    for pair in order.windows(2) {
        let left = surfaces[pair[0]];
        let right = surfaces[pair[1]];
        if left.start_m + left.length_m > right.start_m + 1.0e-9 {
            return Err(CourseError::new(format!(
                "surface span {} overlaps surface span {}",
                pair[0], pair[1]
            )));
        }
    }
    surfaces = order.into_iter().map(|index| surfaces[index]).collect();

    if matches!(kind, CourseKind::Trail) {
        if surfaces.is_empty() {
            return Err(CourseError::new(
                "trail needs surface spans that cover the lap",
            ));
        }
        let mut cursor = 0.0;
        for (index, span) in surfaces.iter().enumerate() {
            if span.start_m > cursor + SURFACE_GAP_TOL_M {
                return Err(CourseError::new(format!(
                    "surface span {index} leaves a gap before {} m on a trail",
                    span.start_m
                )));
            }
            cursor = (span.start_m + span.length_m).max(cursor);
        }
        if lap_length_m - cursor > SURFACE_GAP_TOL_M {
            return Err(CourseError::new(format!(
                "trail surface spans end at {cursor} m but the lap is {lap_length_m} m"
            )));
        }
    }
    Ok(surfaces)
}

fn parse_crossings(file: &[CrossingFile], lap_length_m: f64) -> Result<Vec<Crossing>, CourseError> {
    let mut crossings = Vec::with_capacity(file.len());
    for (index, entry) in file.iter().enumerate() {
        if !entry.start_m.is_finite() || !entry.length_m.is_finite() || !entry.drop_m.is_finite() {
            return Err(CourseError::new(format!(
                "crossing {index} distances must be finite"
            )));
        }
        if entry.length_m <= 0.0 {
            return Err(CourseError::new(format!(
                "crossing {index} length_m must be positive"
            )));
        }
        if entry.drop_m <= 0.0 {
            return Err(CourseError::new(format!(
                "crossing {index} drop_m must be positive"
            )));
        }
        if entry.start_m < 0.0 {
            return Err(CourseError::new(format!(
                "crossing {index} start_m must be non-negative"
            )));
        }
        let end = clamp_lap_end(entry.start_m + entry.length_m, lap_length_m);
        if end > lap_length_m + 1.0e-9 {
            return Err(CourseError::new(format!(
                "crossing {index} ends at {end} m past the {lap_length_m} m lap"
            )));
        }
        crossings.push(Crossing {
            start_m: entry.start_m,
            length_m: entry.length_m,
            drop_m: entry.drop_m,
            surface: entry.surface,
            style: entry.style,
        });
    }
    let mut order: Vec<usize> = (0..crossings.len()).collect();
    order.sort_by(|&a, &b| {
        crossings[a]
            .start_m
            .partial_cmp(&crossings[b].start_m)
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    for pair in order.windows(2) {
        let left = crossings[pair[0]];
        let right = crossings[pair[1]];
        if left.start_m + left.length_m > right.start_m + 1.0e-9 {
            return Err(CourseError::new(format!(
                "crossing {} overlaps crossing {}",
                pair[0], pair[1]
            )));
        }
    }
    Ok(crossings)
}

pub(crate) fn parse_rivers(file: &[CourseRiverFile]) -> Result<Vec<CourseRiver>, CourseError> {
    let mut rivers = Vec::with_capacity(file.len());
    for (index, entry) in file.iter().enumerate() {
        let id = entry.id.trim();
        if id.is_empty() {
            return Err(CourseError::new(format!(
                "river {index} id must not be empty"
            )));
        }
        if !entry.width_m.is_finite() || entry.width_m <= 0.0 {
            return Err(CourseError::new(format!(
                "river {index} width_m must be finite and positive"
            )));
        }
        if !entry.depth_m.is_finite() || entry.depth_m <= 0.0 {
            return Err(CourseError::new(format!(
                "river {index} depth_m must be finite and positive"
            )));
        }
        if !entry.valley_width_m.is_finite() || entry.valley_width_m < 0.0 {
            return Err(CourseError::new(format!(
                "river {index} valley_width_m must be finite and non-negative"
            )));
        }
        if entry.points.len() < 2 {
            return Err(CourseError::new(format!(
                "river {index} needs at least two points"
            )));
        }
        for (pt_index, point) in entry.points.iter().enumerate() {
            if !point.x.is_finite() || !point.z.is_finite() || !point.water_y.is_finite() {
                return Err(CourseError::new(format!(
                    "river {index} point {pt_index} coordinates must be finite"
                )));
            }
        }
        rivers.push(CourseRiver {
            id: id.to_owned(),
            width_m: entry.width_m,
            depth_m: entry.depth_m,
            valley_width_m: entry.valley_width_m,
            points: entry.points.clone(),
        });
    }
    Ok(rivers)
}

pub(crate) fn horizontal_len(kind: &SegKind) -> f64 {
    match *kind {
        SegKind::Line { length } => length,
        SegKind::Arc { radius, angle } => radius * angle.abs(),
    }
}

fn place_segments(file: &CourseFile) -> Result<Vec<Placed>, CourseError> {
    let mut placed = Vec::with_capacity(file.segments.len());
    let mut x = file.start.x;
    let mut z = file.start.z;
    let mut heading = file.start.heading_rad;
    let mut s = 0.0;
    for (index, segment) in file.segments.iter().enumerate() {
        let kind = match *segment {
            SegmentFile::Line { length_m } => {
                if !length_m.is_finite() || length_m <= 0.0 {
                    return Err(CourseError::new(format!(
                        "segment {index} line length must be finite and positive"
                    )));
                }
                SegKind::Line { length: length_m }
            }
            SegmentFile::Arc {
                radius_m,
                angle_rad,
            } => {
                if !radius_m.is_finite() || radius_m <= 0.1 {
                    return Err(CourseError::new(format!(
                        "segment {index} arc radius must be finite and greater than 0.1 m"
                    )));
                }
                if !angle_rad.is_finite()
                    || angle_rad.abs() < 1.0e-6
                    || angle_rad.abs() > std::f64::consts::TAU + 1.0e-4
                {
                    return Err(CourseError::new(format!(
                        "segment {index} arc angle must be finite, non-zero, and at most one turn"
                    )));
                }
                SegKind::Arc {
                    radius: radius_m,
                    angle: angle_rad,
                }
            }
        };
        placed.push(Placed {
            s0: s,
            x,
            z,
            heading,
            kind,
        });
        let len = horizontal_len(&placed[index].kind);
        let (nx, nz, nh) = match placed[index].kind {
            SegKind::Line { length } => sample_line(x, z, heading, length),
            SegKind::Arc { radius, angle } => {
                sample_arc(x, z, heading, radius, angle, radius * angle.abs())
            }
        };
        x = nx;
        z = nz;
        heading = nh;
        s += len;
    }
    Ok(placed)
}

fn end_pose(placed: &[Placed]) -> (f64, f64, f64) {
    let Some(last) = placed.last() else {
        return (0.0, 0.0, 0.0);
    };
    match last.kind {
        SegKind::Line { length } => sample_line(last.x, last.z, last.heading, length),
        SegKind::Arc { radius, angle } => sample_arc(
            last.x,
            last.z,
            last.heading,
            radius,
            angle,
            radius * angle.abs(),
        ),
    }
}

fn parse_grade(
    files: &[GradeFile],
    horizontal_m: f64,
    closed: bool,
) -> Result<Vec<GradeSpan>, CourseError> {
    let mut spans = Vec::with_capacity(files.len());
    let mut previous: Option<f64> = None;
    for (index, file) in files.iter().enumerate() {
        let span = match *file {
            GradeFile::Hold {
                length_m,
                grade_pct,
            } => {
                check_span_length(index, length_m)?;
                check_grade_value(index, grade_pct)?;
                if closed
                    && let Some(prev) = previous
                    && (prev - grade_pct).abs() > GRADE_MATCH_TOL
                {
                    return Err(CourseError::new(format!(
                        "grade jump at span {index}: {prev}% to {grade_pct}%"
                    )));
                }
                previous = Some(grade_pct);
                GradeSpan::Hold {
                    length: length_m,
                    grade_pct,
                }
            }
            GradeFile::Smooth {
                length_m,
                to_grade_pct,
            } => {
                check_span_length(index, length_m)?;
                check_grade_value(index, to_grade_pct)?;
                let from_pct = previous.unwrap_or(0.0);
                check_grade_value(index, from_pct)?;
                previous = Some(to_grade_pct);
                GradeSpan::Smooth {
                    length: length_m,
                    from_pct,
                    to_pct: to_grade_pct,
                }
            }
            GradeFile::Wave {
                length_m,
                amplitude_pct,
                cycles,
            } => {
                check_span_length(index, length_m)?;
                check_grade_value(index, amplitude_pct)?;
                check_grade_value(index, -amplitude_pct)?;
                if cycles == 0 || cycles > 64 {
                    return Err(CourseError::new(format!(
                        "grade span {index} wave cycles must be from 1 to 64"
                    )));
                }
                let from = previous.unwrap_or(0.0);
                if from.abs() > GRADE_MATCH_TOL {
                    return Err(CourseError::new(format!(
                        "grade span {index} wave must start from 0% grade, not {from}%"
                    )));
                }
                previous = Some(0.0);
                GradeSpan::Wave {
                    length: length_m,
                    amplitude_pct,
                    cycles,
                }
            }
        };
        spans.push(span);
    }
    let sum: f64 = spans.iter().map(GradeSpan::length).sum();
    if (sum - horizontal_m).abs() > SPAN_SUM_TOL_M {
        return Err(CourseError::new(format!(
            "grade spans cover {sum} m but the horizontal length is {horizontal_m} m"
        )));
    }
    if closed {
        let start = spans[0].start_grade();
        let end = spans.last().map(GradeSpan::end_grade).unwrap_or(start);
        if (start - end).abs() > GRADE_MATCH_TOL {
            return Err(CourseError::new(format!(
                "grade does not match across the start line: {end}% into {start}%"
            )));
        }
    }
    Ok(spans)
}

fn check_span_length(index: usize, length_m: f64) -> Result<(), CourseError> {
    if !length_m.is_finite() || length_m <= 0.0 {
        Err(CourseError::new(format!(
            "grade span {index} length must be finite and positive"
        )))
    } else {
        Ok(())
    }
}

fn check_grade_value(index: usize, grade_pct: f64) -> Result<(), CourseError> {
    if !grade_pct.is_finite() || grade_pct.abs() > MAX_ABS_GRADE_PCT {
        Err(CourseError::new(format!(
            "grade span {index} grade must be finite and within ±{MAX_ABS_GRADE_PCT}%"
        )))
    } else {
        Ok(())
    }
}

fn build_arc_table(course: &Course) -> (f64, Vec<f64>) {
    const DH: f64 = 0.05;
    let mut samples = Vec::new();
    let mut s_h = 0.0;
    let mut s_3d = 0.0;
    samples.push((0.0, 0.0));
    while s_h < course.horizontal_m - 1.0e-9 {
        let dh = DH.min(course.horizontal_m - s_h);
        let g0 = course.grade_at_h(s_h);
        let gm = course.grade_at_h(s_h + 0.5 * dh);
        let g1 = course.grade_at_h(s_h + dh);
        let factor = |grade: f64| (1.0 + (grade / 100.0).powi(2)).sqrt();
        let ds = dh / 6.0 * (factor(g0) + 4.0 * factor(gm) + factor(g1));
        s_h += dh;
        s_3d += ds;
        samples.push((s_h, s_3d));
    }
    if let Some(last) = samples.last_mut() {
        last.0 = course.horizontal_m;
    }
    let length = s_3d;
    let n = ((length / 0.25).round() as usize).max(8);
    let step = length / n as f64;
    let mut table = vec![0.0; n + 1];
    let mut j = 0;
    for (i, slot) in table.iter_mut().enumerate().skip(1).take(n - 1) {
        let target = i as f64 * step;
        while j + 1 < samples.len() && samples[j + 1].1 < target {
            j += 1;
        }
        let (h0, z0) = samples[j];
        let (h1, z1) = samples
            .get(j + 1)
            .copied()
            .unwrap_or((course.horizontal_m, length));
        let t = if z1 > z0 {
            ((target - z0) / (z1 - z0)).clamp(0.0, 1.0)
        } else {
            0.0
        };
        *slot = h0 + (h1 - h0) * t;
    }
    table[n] = course.horizontal_m;
    (length, table)
}

#[cfg(test)]
mod tests {
    use std::str::FromStr;

    use super::parse_course;
    use crate::course::Course;

    fn closed_circle_json(grade: Option<&str>) -> String {
        let angle = std::f64::consts::TAU;
        let radius = 40.0;
        let grade_field = match grade {
            Some(inner) => format!(",\"grade\":{inner}"),
            None => String::new(),
        };
        format!(
            r#"{{"name":"No grade","closed":true,"start":{{"x":0.0,"z":0.0,"heading_rad":0.0}},"segments":[{{"type":"arc","radius_m":{radius},"angle_rad":{angle}}}]{grade_field}}}"#
        )
    }

    #[test]
    fn omitted_grade_is_flat_placeholder() {
        let data = closed_circle_json(None);
        let course = parse_course(&data).expect("parse without grade key");
        assert!(course.grade_pct_at(10.0).abs() < 1.0e-6);
        assert!(course.grade_pct_at(course.horizontal_m * 0.5).abs() < 1.0e-6);
        let length = course.length_m();
        assert!(
            course.elevation_at(length - 1.0).abs() < 1.0e-4,
            "closed loop elevation should return to datum"
        );
    }

    #[test]
    fn empty_grade_array_is_flat_placeholder() {
        let data = closed_circle_json(Some("[]"));
        let course = parse_course(&data).expect("parse with empty grade");
        assert!(course.grade_pct_at(0.0).abs() < 1.0e-6);
        assert_eq!(course.grade.len(), 1);
        assert!((course.grade[0].length() - course.horizontal_m).abs() < 1.0e-6);
    }

    #[test]
    fn shipped_grade_profile_still_parses() {
        let course = Course::penguin_pass();
        assert!(course.total_ascent_m > 0.0);
        let err = parse_course(
            &serde_json::json!({
                "name": "Bad",
                "closed": false,
                "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
                "segments": [{"type": "line", "length_m": 100.0}],
                "grade": [
                    {"type": "hold", "length_m": 50.0, "grade_pct": 0.0},
                    {"type": "hold", "length_m": 60.0, "grade_pct": 0.0}
                ]
            })
            .to_string(),
        )
        .unwrap_err();
        assert!(err.to_string().contains("grade spans cover"), "{err}");
    }

    #[test]
    fn invalid_present_grade_still_errors() {
        let angle = std::f64::consts::TAU;
        let radius = 40.0;
        let length = radius * angle;
        let jumped = serde_json::json!({
            "name": "Jump",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": radius, "angle_rad": angle}],
            "grade": [
                {"type": "hold", "length_m": length / 2.0, "grade_pct": 0.0},
                {"type": "hold", "length_m": length / 2.0, "grade_pct": 5.0}
            ]
        });
        let err = Course::from_str(&jumped.to_string()).unwrap_err();
        assert!(err.to_string().contains("grade jump"), "{err}");
    }
}
