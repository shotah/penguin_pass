//! Road centerline for closed loops and finite open courses.
//!
//! A course is a horizontal path of straight segments and circular arcs, plus
//! a grade profile along horizontal distance. Sampling takes 3D arc length.
//! Built-in loops are embedded from `godot/routes/<id>/route.json`.

use std::fmt;
use std::sync::OnceLock;

use glam::DVec3;
use pp_core::RoadSurface;
use serde::{Deserialize, Serialize};

/// Course-picker and world metadata carried in route JSON.
#[derive(Clone, Debug, PartialEq)]
pub struct CourseMeta {
    /// Theme file stem under `godot/themes/<theme>.json` (default `"alpine"`).
    pub theme: String,
    /// Music mood (`"energetic"`, `"cruising"`, or `"solitary"`; default `"energetic"`).
    pub mood: String,
    /// Short course-picker description (default empty).
    pub description: String,
    /// Whether pacing bots ride this course (default `true`).
    pub bots: bool,
    /// Optional horizon peak bearing in radians from +X toward +Z.
    pub horizon_bearing_rad: Option<f32>,
}

impl Default for CourseMeta {
    fn default() -> Self {
        Self {
            theme: "alpine".to_owned(),
            mood: "energetic".to_owned(),
            description: String::new(),
            bots: true,
            horizon_bearing_rad: None,
        }
    }
}

/// Whether `id` is safe to use as a route folder or settings slug.
#[must_use]
pub fn is_route_id(id: &str) -> bool {
    if id.is_empty() || id.len() > 64 || id.starts_with('-') {
        return false;
    }
    id.bytes()
        .all(|byte| matches!(byte, b'a'..=b'z' | b'0'..=b'9' | b'_' | b'-'))
}

/// One sample of the elevation chart used by the HUD and the companion dashboard.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ProfilePoint {
    /// Distance along the 3D centerline from the start line, in meters.
    pub distance_m: f64,
    /// Elevation above the course datum, in meters.
    pub elevation_m: f32,
}

/// Whether the course is a paved road or an unpaved trail.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CourseKind {
    /// Paved road (today's default).
    Road,
    /// Gravel and dirt bed with no paved road.
    Trail,
}

/// A gravel or dirt span along the stored forward centerline.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct SurfaceSpan {
    /// 3D metres along the stored forward centerline. Same measure as [`Crossing::start_m`].
    pub start_m: f64,
    /// Length along the centerline, metres.
    pub length_m: f64,
    /// Bed surface for this span.
    pub surface: RoadSurface,
}

/// Bridge or viaduct mesh style for a [`Crossing`].
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum CrossingStyle {
    /// Classic stone arch deck (default when `style` is omitted).
    #[default]
    StoneArch,
    /// Multi-span stone viaduct.
    Viaduct,
    /// Timber covered bridge.
    CoveredWood,
    /// Riveted iron truss.
    IronTruss,
}

/// A bridge or similar opening along the stored forward centerline.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Crossing {
    /// 3D metres along the stored (forward) centerline. The near end when riding forward.
    pub start_m: f64,
    /// Length along the centerline, metres.
    pub length_m: f64,
    /// Metres the opening hangs below the deck. The mesh origin sits this far under the road.
    pub drop_m: f64,
    /// Surface under the wheels for this span. A wooden bridge is [`RoadSurface::WoodenBoards`].
    pub surface: RoadSurface,
    /// Prop and structure style for Godot bridge placement.
    pub style: CrossingStyle,
}

/// One horizontal waypoint on an authored river centerline.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct RiverPoint {
    /// Easting, metres.
    pub x: f32,
    /// Northing, metres.
    pub z: f32,
    /// Water surface elevation at this point, metres.
    pub water_y: f32,
}

/// Sample of the nearest point on a [`CourseRiver`] centerline.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct RiverSample {
    /// Absolute distance from the query point to the centerline, metres.
    pub lateral_distance_m: f32,
    /// Signed lateral offset from the centerline: positive is to the left of downstream flow.
    pub signed_offset_m: f32,
    /// Interpolated water surface elevation at the closest centerline point, metres.
    pub water_y: f32,
    /// Unit horizontal flow direction `(dx, dz)` along the river at the sample.
    pub flow_tangent_xz: (f32, f32),
}

/// A continuous river path for terrain carving and water rendering.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct CourseRiver {
    /// Non-empty river identifier.
    pub id: String,
    /// Channel width at the water surface, metres.
    pub width_m: f32,
    /// Channel depth below the water surface, metres.
    pub depth_m: f32,
    /// Centerline polyline in the horizontal plane, at least two points.
    pub points: Vec<RiverPoint>,
}

impl CourseRiver {
    /// Closest point on the river centerline to `(x, z)` in the horizontal plane.
    ///
    /// Each segment is a straight line; `water_y` and the flow tangent interpolate
    /// along the segment that wins the minimum squared distance.
    #[must_use]
    pub fn closest_sample(&self, x: f32, z: f32) -> Option<RiverSample> {
        if self.points.len() < 2 {
            return None;
        }
        if !x.is_finite() || !z.is_finite() {
            return None;
        }
        let mut best_dist_sq = f32::INFINITY;
        let mut best = None;
        for window in self.points.windows(2) {
            let p0 = window[0];
            let p1 = window[1];
            let ax = p1.x - p0.x;
            let az = p1.z - p0.z;
            let len_sq = ax * ax + az * az;
            if len_sq <= 1.0e-12 || !len_sq.is_finite() {
                continue;
            }
            let apx = x - p0.x;
            let apz = z - p0.z;
            let t = ((apx * ax + apz * az) / len_sq).clamp(0.0, 1.0);
            let cx = p0.x + t * ax;
            let cz = p0.z + t * az;
            let dx = x - cx;
            let dz = z - cz;
            let dist_sq = dx * dx + dz * dz;
            if dist_sq < best_dist_sq {
                best_dist_sq = dist_sq;
                let seg_len = len_sq.sqrt();
                let flow_dx = ax / seg_len;
                let flow_dz = az / seg_len;
                let left_x = -flow_dz;
                let left_z = flow_dx;
                let signed = dx * left_x + dz * left_z;
                let water_y = p0.water_y + t * (p1.water_y - p0.water_y);
                best = Some(RiverSample {
                    lateral_distance_m: dist_sq.sqrt(),
                    signed_offset_m: signed,
                    water_y,
                    flow_tangent_xz: (flow_dx, flow_dz),
                });
            }
        }
        best
    }
}

/// Lateral visual framing and foliage canopy character along a [`CourseZone`].
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum ZoneEnclosure {
    /// Unobstructed sides.
    #[default]
    Open,
    /// Tight tree canopy enclosing both sides.
    ForestTunnel,
    /// Steep rock or earth walls on both sides.
    CanyonCut,
    /// Open view to the left, enclosed or walled on the right.
    OpenLeft,
    /// Open view to the right, enclosed or walled on the left.
    OpenRight,
    /// Village walls, houses, or lanes framing the road.
    VillageLane,
}

impl ZoneEnclosure {
    /// Mirror left/right enclosure when travelling the course in reverse.
    #[must_use]
    pub fn flipped(self) -> Self {
        match self {
            Self::OpenLeft => Self::OpenRight,
            Self::OpenRight => Self::OpenLeft,
            other => other,
        }
    }
}

/// Which side of the road cuts into a rising hillside (the opposite side drops into a valley).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum CutSide {
    /// Natural undirected terrain relief.
    #[default]
    None,
    /// Rising hillside wall on the rider's left, open valley drop-off on the right.
    Left,
    /// Rising hillside wall on the rider's right, open valley drop-off on the left.
    Right,
    /// Rising canyon or gorge walls on both sides.
    Both,
}

impl CutSide {
    /// Mirror left/right hillside cuts when travelling the course in reverse.
    #[must_use]
    pub fn flipped(self) -> Self {
        match self {
            Self::Left => Self::Right,
            Self::Right => Self::Left,
            other => other,
        }
    }
}

/// Roadside spectator crowd density along a [`CourseZone`].
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum CrowdDensity {
    /// Standard spectator placement.
    #[default]
    Normal,
    /// No roadside spectators.
    None,
    /// Sparse roadside spectators.
    Low,
    /// Dense climb or finish-line crowds.
    High,
}

/// Roadside edge barrier or furniture style along a [`CourseZone`].
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum RoadFurniture {
    /// No special roadside barrier.
    #[default]
    None,
    /// Low alpine stone wall.
    StoneWall,
    /// Timber post-and-rail fence.
    WoodFence,
    /// Masonry balcony or cliff parapet.
    Parapet,
    /// Metal highway guardrail.
    Guardrail,
    /// Granite riverbank quay wall with optional railing.
    QuayWall,
    /// Forged-iron town street lamps along the curb.
    TownLamps,
    /// High-alpine timber snow-drift fence along the windward verge.
    SnowFence,
    /// Orange-and-black alpine winter snow-depth marker poles along the verge.
    SnowPoles,
}

fn default_scatter_density() -> f32 {
    1.0
}

/// An authored scenery, enclosure, and terrain zone along the stored forward centerline.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct CourseZone {
    /// Non-empty zone identifier (e.g. `"village"`, `"pine_gorge"`, `"balcony"`).
    pub id: String,
    /// Start distance along the 3D centerline in metres (`0 <= start_m < end_m <= length_m`).
    pub start_m: f64,
    /// End distance along the 3D centerline in metres.
    pub end_m: f64,
    /// Lateral enclosure style for scatter and scenery.
    #[serde(default)]
    pub enclosure: ZoneEnclosure,
    /// Directed hillside cut side for terrain relief.
    #[serde(default)]
    pub cut_side: CutSide,
    /// Relative scatter density multiplier (`0.0..=3.0`, default `1.0`).
    #[serde(default = "default_scatter_density")]
    pub scatter_density: f32,
    /// Spectator crowd density along this zone.
    #[serde(default)]
    pub crowds: CrowdDensity,
    /// Roadside furniture or barrier style.
    #[serde(default)]
    pub furniture: RoadFurniture,
}

/// Which side of the road a [`PinnedLandmark`] stands on.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum LandmarkSide {
    /// On the rider's right (default).
    #[default]
    Right,
    /// On the rider's left.
    Left,
    /// On the outside of a bend or scenic overlook line.
    Vista,
    /// Spans directly across the road (e.g. an arch or gate).
    Span,
}

impl LandmarkSide {
    /// Mirror left/right side when travelling the course in reverse.
    #[must_use]
    pub fn flipped(self) -> Self {
        match self {
            Self::Left => Self::Right,
            Self::Right => Self::Left,
            other => other,
        }
    }
}

fn default_landmark_road_m() -> f32 {
    24.0
}

fn default_landmark_footprint_m() -> f32 {
    14.0
}

/// An authored landmark pinned to a specific distance along the stored forward centerline.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct PinnedLandmark {
    /// Non-empty landmark kind identifier (e.g. `"village"`, `"hut"`, `"waterfall"`, `"arch"`).
    pub id: String,
    /// Distance along the 3D centerline in metres (`0.0 <= distance_m <= length_m`).
    pub distance_m: f64,
    /// Which side of the road the landmark occupies.
    #[serde(default)]
    pub side: LandmarkSide,
    /// Lateral offset from the road centerline in metres (`0.0..=150.0`, default `24.0`).
    #[serde(default = "default_landmark_road_m")]
    pub road_m: f32,
    /// Cleared footprint radius in metres (`1.0..=80.0`, default `14.0`).
    #[serde(default = "default_landmark_footprint_m")]
    pub footprint_m: f32,
    /// Whether the landmark aligns parallel to the road instead of facing the approach.
    #[serde(default)]
    pub parallel_to_road: bool,
}

/// Whether an authored [`NamedSegment`] is a timed climb or sprint.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum NamedSegmentKind {
    /// Timed uphill climb segment.
    Climb,
    /// Timed flat or fast sprint segment.
    Sprint,
}

/// An authored timed climb or sprint segment along the stored forward centerline.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct NamedSegment {
    /// Non-empty stable slug identifier.
    pub id: String,
    /// Non-empty rider-facing display name (e.g. `"Col du Pingouin"`).
    pub name: String,
    /// Climb or sprint segment kind.
    pub kind: NamedSegmentKind,
    /// Start distance along the 3D centerline in metres (`0.0 <= start_m <= length_m`).
    pub start_m: f64,
    /// End distance along the 3D centerline in metres (`0.0 <= end_m <= length_m`, `start_m != end_m`).
    pub end_m: f64,
    /// Optional climb category label (e.g. `"HC"`, `"Cat 1"`, `"Cat 2"`, `"Cat 3"`, `"Cat 4"`).
    #[serde(default)]
    pub category: Option<String>,
}

fn default_gallery_open_side() -> LandmarkSide {
    LandmarkSide::Right
}

/// Overhead alpine structure covering a stretch of road.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum GalleryKind {
    /// Open-sided pillared snowshed anchored into a mountainside cliff.
    AvalancheGallery,
    /// Carved stone barrel-vault tunnel bored through a rocky spur.
    RockTunnel,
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

/// A fake connecting side-road branching off the main centerline (pass fork, village spur).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct BranchRoad {
    /// Distance along the forward centerline in metres (`0.0 <= at_m < length_m`).
    pub at_m: f64,
    /// Which side of the main road the spur branches toward (`Left` or `Right` only).
    pub side: LandmarkSide,
    /// Branching angle away from the forward road tangent in degrees (`20.0..=160.0`, default `65.0`).
    #[serde(default = "default_branch_angle_deg")]
    pub angle_deg: f32,
    /// Length of the spur road in metres (`15.0..=250.0`, default `70.0`).
    #[serde(default = "default_branch_length_m")]
    pub length_m: f32,
    /// Carriageway plus shoulder ribbon width in metres (`3.0..=9.0`, default `5.8`).
    #[serde(default = "default_branch_width_m")]
    pub width_m: f32,
    /// Surface type of the spur road (default smooth pavement).
    #[serde(default = "default_branch_surface")]
    pub surface: RoadSurface,
    /// Average longitudinal grade of the spur away from the main road, percent (`-18.0..=18.0`).
    #[serde(default)]
    pub grade_pct: f32,
    /// When `true`, place a closed-pass barrier gate across the spur ~16 m down the branch.
    #[serde(default)]
    pub closed_gate: bool,
    /// Optional route or destination note for debugging and route clarity.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub label: Option<String>,
}

/// One overhead alpine avalanche gallery or rock tunnel along the course.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct CourseGallery {
    /// Distance along the centerline where the structure starts, metres.
    pub start_m: f64,
    /// Total covered length along the road, metres (`>= 8.0`).
    pub length_m: f64,
    /// Avalanche snowshed or enclosed rock tunnel.
    pub kind: GalleryKind,
    /// Which side opens onto the valley view for [`GalleryKind::AvalancheGallery`]
    /// (ignored for [`GalleryKind::RockTunnel`]).
    #[serde(default = "default_gallery_open_side")]
    pub open_side: LandmarkSide,
}

/// Why [`FromStr`](std::str::FromStr) rejected a description.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CourseError {
    message: String,
}

impl CourseError {
    fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }
}

impl fmt::Display for CourseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message)
    }
}

impl std::error::Error for CourseError {}

/// A road centerline from JSON or built-in routes.
///
/// Coordinates are meters, right-handed, Y up: index 0 is x (east), index 1
/// is elevation, index 2 is z (north). Heading zero points toward +x, and a
/// positive turn is toward +z. Distance arguments are meters along the 3D
/// centerline. On a closed course they wrap with Euclidean remainder, so
/// negative distances and distances past the lap length are valid. Open
/// courses clamp into `[0, length_m]`.
///
/// The datum is the start line: elevation is 0 m at distance 0. Grade is
/// rise over horizontal run, in percent, positive uphill in the direction
/// of travel.
///
/// [`Course::reversed`] walks the same loop backwards. Distance 0 is still
/// the start line, because the lap closes. Position and elevation come from
/// the stored centerline at the mirrored arc length. Tangent and grade
/// change sign, so the direction of travel points the other way and uphill
/// becomes downhill. Calling it again restores the forward course, including
/// the name and the lap length.
///
/// Parse a description with [`str::parse`] or [`std::str::FromStr::from_str`].
/// [`CourseError`] is the error type. See `docs/course.md` for the JSON shape.
#[derive(Clone)]
pub struct Course {
    name: String,
    meta: CourseMeta,
    /// When false the path has a start and end and does not wrap.
    closed: bool,
    /// Travel runs against the stored centerline when this is set.
    reversed: bool,
    length_m: f64,
    horizontal_m: f64,
    total_ascent_m: f32,
    placed: Vec<Placed>,
    grade: Vec<GradeSpan>,
    kind: CourseKind,
    surfaces: Vec<SurfaceSpan>,
    crossings: Vec<Crossing>,
    zones: Vec<CourseZone>,
    landmarks: Vec<PinnedLandmark>,
    named_segments: Vec<NamedSegment>,
    galleries: Vec<CourseGallery>,
    branch_roads: Vec<BranchRoad>,
    rivers: Vec<CourseRiver>,
    water_table_y: Option<f32>,
    /// Horizontal distance at uniform 3D-distance samples.
    ///
    /// `s_h_at_s3d[i]` is the horizontal distance at 3D distance
    /// `i * length_m / (len - 1)`.
    s_h_at_s3d: Vec<f64>,
}

impl fmt::Debug for Course {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Course")
            .field("name", &self.name)
            .field("closed", &self.closed)
            .field("reversed", &self.reversed)
            .field("length_m", &self.length_m)
            .field("total_ascent_m", &self.total_ascent_m)
            .finish()
    }
}

impl Course {
    /// The built-in Penguin Pass loop.
    ///
    /// The description is embedded in the binary and parsed once. A corrupt
    /// embed is a programming error and panics. [`FromStr`](std::str::FromStr)
    /// is the fallible entry point for any other text.
    #[must_use]
    pub fn penguin_pass() -> Self {
        static COURSE: OnceLock<Course> = OnceLock::new();
        COURSE
            .get_or_init(|| {
                parse_course(include_str!(
                    "../../../godot/routes/penguin_pass/route.json"
                ))
                .expect("built-in Penguin Pass course is valid")
            })
            .clone()
    }

    /// The built-in Lonely Road loop.
    #[must_use]
    pub fn lonely_road() -> Self {
        static COURSE: OnceLock<Course> = OnceLock::new();
        COURSE
            .get_or_init(|| {
                parse_course(include_str!("../../../godot/routes/lonely_road/route.json"))
                    .expect("built-in Lonely Road course is valid")
            })
            .clone()
    }

    /// The built-in Millbrook Crossing loop.
    #[must_use]
    pub fn millbrook_crossing() -> Self {
        static COURSE: OnceLock<Course> = OnceLock::new();
        COURSE
            .get_or_init(|| {
                parse_course(include_str!(
                    "../../../godot/routes/millbrook_crossing/route.json"
                ))
                .expect("built-in Millbrook Crossing course is valid")
            })
            .clone()
    }

    /// The built-in Redrock Caldera loop.
    #[must_use]
    pub fn redrock_caldera() -> Self {
        static COURSE: OnceLock<Course> = OnceLock::new();
        COURSE
            .get_or_init(|| {
                parse_course(include_str!(
                    "../../../godot/routes/redrock_caldera/route.json"
                ))
                .expect("built-in Redrock Caldera course is valid")
            })
            .clone()
    }

    /// Course name, as given in the description.
    ///
    /// Reversing the course does not change the name. Direction is
    /// [`Course::is_reversed`].
    #[must_use]
    pub fn name(&self) -> &str {
        &self.name
    }

    /// Metadata from the route JSON (theme, mood, picker copy, bots).
    #[must_use]
    pub fn meta(&self) -> &CourseMeta {
        &self.meta
    }

    /// Replace metadata, for generated routes built outside JSON.
    #[must_use]
    pub fn with_meta(mut self, meta: CourseMeta) -> Self {
        self.meta = meta;
        self
    }

    /// Theme file stem under `godot/themes/`.
    #[must_use]
    pub fn theme(&self) -> &str {
        &self.meta.theme
    }

    /// Bundled ride-music mood id.
    #[must_use]
    pub fn mood(&self) -> &str {
        &self.meta.mood
    }

    /// Course-picker description.
    #[must_use]
    pub fn description(&self) -> &str {
        &self.meta.description
    }

    /// Whether pacing bots should ride this course.
    #[must_use]
    pub fn bots(&self) -> bool {
        self.meta.bots
    }

    /// Optional horizon peak bearing in radians from +X toward +Z.
    #[must_use]
    pub fn horizon_bearing_rad(&self) -> Option<f32> {
        self.meta.horizon_bearing_rad
    }

    /// Road or trail bed kind from the route JSON.
    #[must_use]
    pub fn kind(&self) -> CourseKind {
        self.kind
    }

    /// Whether this course is a trail rather than a paved road.
    #[must_use]
    pub fn is_trail(&self) -> bool {
        matches!(self.kind, CourseKind::Trail)
    }

    /// Gravel and dirt spans on the stored forward centerline.
    ///
    /// [`Course::reversed`] does not rewrite these spans; use [`Course::surface_at`]
    /// for the active direction of travel.
    #[must_use]
    pub fn surfaces(&self) -> &[SurfaceSpan] {
        &self.surfaces
    }

    /// A copy that travels the loop in the opposite direction.
    ///
    /// The stored centerline is unchanged. Queries honor the flipped
    /// direction, and calling this again returns a course that samples like
    /// `self`.
    #[must_use]
    pub fn reversed(&self) -> Self {
        let mut course = self.clone();
        course.reversed = !course.reversed;
        if !course.galleries.is_empty() {
            let total_length = course.length_m;
            for gallery in &mut course.galleries {
                gallery.start_m =
                    (total_length - (gallery.start_m + gallery.length_m)).clamp(0.0, total_length);
                gallery.open_side = gallery.open_side.flipped();
            }
            course
                .galleries
                .sort_by(|a, b| a.start_m.total_cmp(&b.start_m));
        }
        if !course.branch_roads.is_empty() {
            let total_length = course.length_m;
            for branch in &mut course.branch_roads {
                branch.at_m = (total_length - branch.at_m).rem_euclid(total_length);
                branch.side = branch.side.flipped();
                branch.angle_deg = 180.0 - branch.angle_deg;
            }
            course
                .branch_roads
                .sort_by(|a, b| a.at_m.total_cmp(&b.at_m));
        }
        course
    }

    /// Whether [`Course::reversed`] has been applied an odd number of times.
    #[must_use]
    pub fn is_reversed(&self) -> bool {
        self.reversed
    }

    /// Whether the path closes into a loop and wraps distance.
    #[must_use]
    pub fn is_closed(&self) -> bool {
        self.closed
    }

    /// Lap length along the 3D centerline, in meters.
    ///
    /// The same lap, forward or reversed.
    #[must_use]
    pub fn length_m(&self) -> f64 {
        self.length_m
    }

    /// Centerline position at `distance_m`, in meters, as `[x, y, z]`.
    ///
    /// `y` is elevation. Non-finite distances sample the start line. On a
    /// reversed course this is the stored position at the mirrored distance.
    #[must_use]
    pub fn position_at(&self, distance_m: f64) -> [f32; 3] {
        let s_h = self.s_h_at(self.forward_distance(distance_m));
        let (x, z, _) = self.pose_at(s_h);
        let y = self.elevation_at_h(s_h);
        [x as f32, y as f32, z as f32]
    }

    /// Unit tangent at `distance_m`, pointing in the direction of travel.
    ///
    /// Components are dimensionless. The vector is normalized in `f32`.
    /// A reversed course reports the negation of the stored tangent, which
    /// stays unit length and points backward along the loop.
    #[must_use]
    pub fn tangent_at(&self, distance_m: f64) -> [f32; 3] {
        let s_h = self.s_h_at(self.forward_distance(distance_m));
        let (_, _, heading) = self.pose_at(s_h);
        let grade = self.grade_at_h(s_h) / 100.0;
        let cos_theta = 1.0 / (1.0 + grade * grade).sqrt();
        let tangent = unit_f32(DVec3::new(
            heading.cos() * cos_theta,
            grade * cos_theta,
            heading.sin() * cos_theta,
        ));
        if self.reversed {
            [-tangent[0], -tangent[1], -tangent[2]]
        } else {
            tangent
        }
    }

    /// Signed horizontal curvature `κ = d(heading)/ds` at `distance_m`, in `rad/m`.
    ///
    /// Sign convention in Penguin Pass's right-handed Y-up world (where
    /// `flat_right(tangent) = [-tangent.z, 0, tangent.x]`):
    /// - Positive (`> 0`): turning RIGHT (apex on the rider's right `+side`).
    /// - Negative (`< 0`): turning LEFT (apex on the rider's left `-side`).
    /// - Zero (`0.0`): straight.
    ///
    /// Sampled symmetrically across `distance_m ± 1.5 m` (clamped at open-course
    /// endpoints and wrapped seamlessly across the start/finish line on closed
    /// loops), honoring [`Course::reversed`]. Non-finite distances return `0.0`.
    #[must_use]
    pub fn signed_curvature_at(&self, distance_m: f64) -> f32 {
        if !distance_m.is_finite() || self.length_m <= 1.0e-6 {
            return 0.0;
        }
        let half = 1.5_f64.min(self.length_m * 0.25);
        let (d0, d1, span) = if self.closed {
            (distance_m - half, distance_m + half, 2.0 * half)
        } else {
            let clamped = distance_m.clamp(0.0, self.length_m);
            let d0 = (clamped - half).max(0.0);
            let d1 = (clamped + half).min(self.length_m);
            (d0, d1, d1 - d0)
        };
        if span <= 1.0e-6 {
            return 0.0;
        }
        let (_, _, h0) = self.pose_at(self.s_h_at(self.forward_distance(d0)));
        let (_, _, h1) = self.pose_at(self.s_h_at(self.forward_distance(d1)));
        (angle_diff(h1, h0) / span) as f32
    }

    /// Elevation above the course datum at `distance_m`, in meters.
    ///
    /// On a reversed course this is the stored elevation at the mirrored
    /// distance. The start line is still the datum, so distance 0 and the
    /// lap length are both 0 m.
    #[must_use]
    pub fn elevation_at(&self, distance_m: f64) -> f32 {
        self.elevation_at_h(self.s_h_at(self.forward_distance(distance_m))) as f32
    }

    /// Grade at `distance_m`, in percent.
    ///
    /// Positive is uphill in the direction of travel. The value is rise over
    /// horizontal run, not rise over 3D distance: `100 * tan(theta)`.
    /// A reversed course reports the negation of the stored grade at the
    /// mirrored distance. Grade is continuous across span boundaries, so
    /// that negation is the slope of [`Course::elevation_at`] along
    /// increasing distance, including when a sample lands on a boundary.
    #[must_use]
    pub fn grade_pct_at(&self, distance_m: f64) -> f32 {
        let grade = self.grade_at_h(self.s_h_at(self.forward_distance(distance_m))) as f32;
        if self.reversed { -grade } else { grade }
    }

    /// Bridge crossings on the stored forward centerline.
    ///
    /// [`Course::reversed`] does not rewrite these spans; use
    /// [`Course::crossing_travel_start`] and [`Course::surface_at`] for the
    /// active direction of travel.
    #[must_use]
    pub fn crossings(&self) -> &[Crossing] {
        &self.crossings
    }

    /// Authored river paths for terrain carving and water meshes.
    ///
    /// [`Course::reversed`] keeps these polylines unchanged; flow direction is
    /// defined by the stored point order, not ride direction.
    #[must_use]
    pub fn rivers(&self) -> &[CourseRiver] {
        &self.rivers
    }

    /// Optional constant valley water-table elevation, in meters.
    ///
    /// When `Some(y)`, the renderer emits a single flat water plane at `y`
    /// across the river corridor while the terrain carves channels below `y`
    /// and keeps dry valley ground above it. Preserved across [`Course::reversed`].
    #[must_use]
    pub fn water_table_y(&self) -> Option<f32> {
        self.water_table_y
    }

    /// Travel distance of the near end of `crossing` in the current direction.
    ///
    /// Forward courses return [`Crossing::start_m`]. A reversed closed loop
    /// uses `(lap_length - (start_m + length_m)).rem_euclid(lap_length)`; an
    /// open road uses `lap_length - (start_m + length_m)`.
    #[must_use]
    pub fn crossing_travel_start(&self, crossing: &Crossing) -> f64 {
        if !self.reversed {
            crossing.start_m
        } else if self.closed {
            (self.length_m - (crossing.start_m + crossing.length_m)).rem_euclid(self.length_m)
        } else {
            self.length_m - (crossing.start_m + crossing.length_m)
        }
    }

    /// Deck or bed surface when `distance_m` lies on a crossing or surface span.
    ///
    /// `distance_m` is 3D centerline metres in the direction of travel.
    /// The sample uses the same wrap and direction-mirror rules as
    /// [`Course::grade_pct_at`], but the crossing and surface intervals are
    /// measured on the stored 3D distance. A crossing wins over a surface
    /// span when both cover the point. Non-finite distances return `None`.
    #[must_use]
    pub fn surface_at(&self, distance_m: f64) -> Option<RoadSurface> {
        if !distance_m.is_finite() || self.length_m <= 0.0 {
            return None;
        }
        let stored = self.forward_distance(distance_m);
        if !stored.is_finite() {
            return None;
        }
        let along = if self.closed {
            stored.rem_euclid(self.length_m)
        } else {
            stored.clamp(0.0, self.length_m)
        };
        for crossing in &self.crossings {
            let end = crossing.start_m + crossing.length_m;
            if along >= crossing.start_m && along < end {
                return Some(crossing.surface);
            }
        }
        for span in &self.surfaces {
            let end = span.start_m + span.length_m;
            if along >= span.start_m && along < end {
                return Some(span.surface);
            }
        }
        None
    }

    /// Authored zones on the stored forward centerline, ordered by `start_m`.
    ///
    /// [`Course::reversed`] does not rewrite these spans; use [`Course::zone_at`]
    /// for the active direction of travel.
    #[must_use]
    pub fn zones(&self) -> &[CourseZone] {
        &self.zones
    }

    /// Zone covering `distance_m` in the active direction of travel.
    ///
    /// On a reversed course, distances mirror to travel order and left/right
    /// attributes ([`CourseZone::cut_side`] and [`CourseZone::enclosure`]) flip.
    /// Non-finite distances return `None`.
    #[must_use]
    pub fn zone_at(&self, distance_m: f64) -> Option<CourseZone> {
        if !distance_m.is_finite() || self.length_m <= 0.0 || self.zones.is_empty() {
            return None;
        }
        let along = if self.closed {
            distance_m.rem_euclid(self.length_m)
        } else {
            distance_m.clamp(0.0, self.length_m)
        };
        if !self.reversed {
            for zone in &self.zones {
                let at_open_end = !self.closed
                    && (along - self.length_m).abs() < 1.0e-9
                    && (zone.end_m - self.length_m).abs() < 1.0e-9;
                if (along >= zone.start_m && along < zone.end_m) || at_open_end {
                    return Some(zone.clone());
                }
            }
        } else {
            for zone in self.zones.iter().rev() {
                let travel_start = (self.length_m - zone.end_m).max(0.0);
                let travel_end = (self.length_m - zone.start_m).min(self.length_m);
                let at_open_end = !self.closed
                    && (along - self.length_m).abs() < 1.0e-9
                    && (travel_end - self.length_m).abs() < 1.0e-9;
                if (along >= travel_start && along < travel_end) || at_open_end {
                    return Some(CourseZone {
                        id: zone.id.clone(),
                        start_m: travel_start,
                        end_m: travel_end,
                        enclosure: zone.enclosure.flipped(),
                        cut_side: zone.cut_side.flipped(),
                        scatter_density: zone.scatter_density,
                        crowds: zone.crowds,
                        furniture: zone.furniture,
                    });
                }
            }
        }
        None
    }

    /// Authored pinned landmarks on the stored forward centerline, ordered by `distance_m`.
    ///
    /// [`Course::reversed`] does not rewrite this slice; use
    /// [`Course::landmark_distance`] or [`Course::landmarks_in_travel_order`]
    /// for the active direction of travel.
    #[must_use]
    pub fn landmarks(&self) -> &[PinnedLandmark] {
        &self.landmarks
    }

    /// Travel distance of `landmark` in the current direction of travel.
    #[must_use]
    pub fn landmark_distance(&self, landmark: &PinnedLandmark) -> f64 {
        if !self.reversed {
            landmark.distance_m
        } else if self.closed {
            (self.length_m - landmark.distance_m).rem_euclid(self.length_m)
        } else {
            (self.length_m - landmark.distance_m).clamp(0.0, self.length_m)
        }
    }

    /// Pinned landmarks ordered in the active direction of travel.
    ///
    /// On a reversed course, each landmark's `distance_m` is mirrored and
    /// [`LandmarkSide::Left`] / [`LandmarkSide::Right`] are swapped.
    #[must_use]
    pub fn landmarks_in_travel_order(&self) -> Vec<PinnedLandmark> {
        if !self.reversed {
            return self.landmarks.clone();
        }
        let mut out: Vec<PinnedLandmark> = self
            .landmarks
            .iter()
            .map(|landmark| PinnedLandmark {
                id: landmark.id.clone(),
                distance_m: self.landmark_distance(landmark),
                side: landmark.side.flipped(),
                road_m: landmark.road_m,
                footprint_m: landmark.footprint_m,
                parallel_to_road: landmark.parallel_to_road,
            })
            .collect();
        out.sort_by(|a, b| a.distance_m.total_cmp(&b.distance_m));
        out
    }

    /// Authored timed climb and sprint segments on the stored forward centerline.
    #[must_use]
    pub fn named_segments(&self) -> &[NamedSegment] {
        &self.named_segments
    }

    /// Overhead avalanche galleries and rock tunnels in the active direction of
    /// travel, ordered by `start_m`.
    ///
    /// [`Course::reversed`] mirrors each gallery's `start_m`, flips
    /// `Left`/`Right` on `open_side`, and sorts by `start_m` ascending.
    #[must_use]
    pub fn galleries(&self) -> &[CourseGallery] {
        &self.galleries
    }

    /// Fake connecting side-road spurs on the stored forward centerline, ordered by `at_m`.
    ///
    /// [`Course::reversed`] mirrors each branch's `at_m`, flips `Left`/`Right` on
    /// `side`, replaces `angle_deg` with `180.0 - angle_deg`, and sorts by `at_m`
    /// ascending so the physical spur heading in the world stays the same when
    /// riding the loop backward.
    #[must_use]
    pub fn branch_roads(&self) -> &[BranchRoad] {
        &self.branch_roads
    }

    /// Overhead gallery or rock tunnel covering `distance_m` in the active
    /// direction of travel.
    ///
    /// Wraps `distance_m` on closed loops and clamps on open courses.
    /// Returns the gallery with `start_m <= d <= start_m + length_m`, or
    /// `None` if no gallery covers that distance (or `distance_m` is non-finite).
    #[must_use]
    pub fn gallery_at(&self, distance_m: f64) -> Option<&CourseGallery> {
        if !distance_m.is_finite() || self.length_m <= 0.0 || self.galleries.is_empty() {
            return None;
        }
        let along = if self.closed {
            distance_m.rem_euclid(self.length_m)
        } else {
            distance_m.clamp(0.0, self.length_m)
        };
        self.galleries
            .iter()
            .find(|g| along >= g.start_m && along <= g.start_m + g.length_m)
    }

    /// Elevation chart from the start line to the lap length.
    ///
    /// `step_m` is the 3D spacing in meters, walked in the direction of
    /// travel. The result always includes distance 0 and the lap length when
    /// `step_m` is finite and at least one micrometer, and the chart would
    /// contain at most 100_000 points. Otherwise the result is empty.
    ///
    /// A reversed course uses the same distances and the mirrored elevations,
    /// so the chart is the forward profile flipped along distance.
    #[must_use]
    pub fn profile(&self, step_m: f64) -> Vec<ProfilePoint> {
        if !step_m.is_finite() || step_m < 1.0e-6 || self.length_m <= 0.0 {
            return Vec::new();
        }
        let count = (self.length_m / step_m).ceil() as usize + 1;
        if count > 100_000 {
            return Vec::new();
        }
        let mut out = Vec::with_capacity(count);
        let mut distance = 0.0;
        loop {
            out.push(ProfilePoint {
                distance_m: distance,
                elevation_m: self.elevation_at(distance),
            });
            if distance >= self.length_m - 1.0e-9 {
                break;
            }
            let mut next = distance + step_m;
            // Snap a short closing sample onto the lap length so the chart
            // does not end with two points a fraction of a millimeter apart.
            if next >= self.length_m - 1.0e-3 {
                next = self.length_m;
            }
            if next <= distance {
                break;
            }
            distance = next;
        }
        out
    }

    /// Total ascent over one lap, in meters.
    ///
    /// This is the sum of the upward vertical travel. On a closed loop it
    /// equals the total descent, so reversing the course does not change it:
    /// climbing backward is the forward descent.
    #[must_use]
    pub fn total_ascent_m(&self) -> f32 {
        self.total_ascent_m
    }

    /// Raw horizontal/3D segments in the active direction of travel, for linting.
    pub(crate) fn raw_segments(&self) -> Vec<RawSegment> {
        if !self.reversed {
            self.placed
                .iter()
                .map(|seg| {
                    let len_h = horizontal_len(&seg.kind);
                    let s_3d0 = self.s_3d_at_h(seg.s0);
                    let s_3d1 = self.s_3d_at_h(seg.s0 + len_h);
                    let (end_heading, arc) = match seg.kind {
                        SegKind::Line { .. } => (seg.heading, None),
                        SegKind::Arc { radius, angle } => {
                            (seg.heading + angle, Some((radius, angle)))
                        }
                    };
                    RawSegment {
                        s_3d0,
                        length_3d: (s_3d1 - s_3d0).max(0.0),
                        length_h: len_h,
                        start_heading: seg.heading,
                        end_heading,
                        arc,
                    }
                })
                .collect()
        } else {
            self.placed
                .iter()
                .rev()
                .map(|seg| {
                    let len_h = horizontal_len(&seg.kind);
                    let fwd_s_h1 = seg.s0 + len_h;
                    let fwd_s_3d0 = self.s_3d_at_h(seg.s0);
                    let fwd_s_3d1 = self.s_3d_at_h(fwd_s_h1);
                    let s_3d0 = (self.length_m - fwd_s_3d1).max(0.0);
                    let (start_heading, end_heading, arc) = match seg.kind {
                        SegKind::Line { .. } => {
                            let h = seg.heading + std::f64::consts::PI;
                            (h, h, None)
                        }
                        SegKind::Arc { radius, angle } => (
                            seg.heading + angle + std::f64::consts::PI,
                            seg.heading + std::f64::consts::PI,
                            Some((radius, -angle)),
                        ),
                    };
                    RawSegment {
                        s_3d0,
                        length_3d: (fwd_s_3d1 - fwd_s_3d0).max(0.0),
                        length_h: len_h,
                        start_heading,
                        end_heading,
                        arc,
                    }
                })
                .collect()
        }
    }

    /// Horizontal turn radius at `distance_m` (`None` on a straight segment).
    pub(crate) fn radius_at(&self, distance_m: f64) -> Option<f64> {
        let s_h = self.s_h_at(self.forward_distance(distance_m));
        let s = if s_h.is_finite() {
            s_h.clamp(0.0, self.horizontal_m)
        } else {
            0.0
        };
        let first = self.placed.first()?;
        let mut chosen = first;
        for seg in &self.placed {
            if s + 1.0e-9 >= seg.s0 {
                chosen = seg;
            } else {
                break;
            }
        }
        match chosen.kind {
            SegKind::Line { .. } => None,
            SegKind::Arc { radius, .. } => Some(radius),
        }
    }

    fn s_3d_at_h(&self, s_h: f64) -> f64 {
        let n = self.s_h_at_s3d.len().saturating_sub(1);
        if n == 0 || self.length_m <= 0.0 || self.horizontal_m <= 0.0 {
            return 0.0;
        }
        let clamped = s_h.clamp(0.0, self.horizontal_m);
        let idx = self.s_h_at_s3d.partition_point(|&h| h < clamped).min(n);
        if idx == 0 {
            return 0.0;
        }
        let h0 = self.s_h_at_s3d[idx - 1];
        let h1 = self.s_h_at_s3d[idx];
        let t = if h1 > h0 {
            ((clamped - h0) / (h1 - h0)).clamp(0.0, 1.0)
        } else {
            0.0
        };
        let step = self.length_m / n as f64;
        ((idx - 1) as f64 + t) * step
    }

    // 3D distance on the stored centerline for a travel distance.
    //
    // Forward courses return `distance_m` unchanged, including non-finite
    // values, so `s_h_at` keeps its wrap and start-line rules. A reversed
    // course maps `d` through `wrap(d) = d.rem_euclid(length)` to
    // `(length - wrap(d)).rem_euclid(length)`. Distance 0 stays on the start
    // line, and increasing distance walks backward along the loop.
    fn forward_distance(&self, distance_m: f64) -> f64 {
        if !self.reversed || !distance_m.is_finite() || self.length_m <= 0.0 {
            return distance_m;
        }
        let along = if self.closed {
            distance_m.rem_euclid(self.length_m)
        } else {
            distance_m.clamp(0.0, self.length_m)
        };
        if self.closed {
            (self.length_m - along).rem_euclid(self.length_m)
        } else {
            self.length_m - along
        }
    }

    fn s_h_at(&self, distance_m: f64) -> f64 {
        let n = self.s_h_at_s3d.len().saturating_sub(1);
        if n == 0 || self.length_m <= 0.0 {
            return 0.0;
        }
        let wrapped = if !distance_m.is_finite() {
            0.0
        } else if self.closed {
            distance_m.rem_euclid(self.length_m)
        } else {
            distance_m.clamp(0.0, self.length_m)
        };
        let step = self.length_m / n as f64;
        let x = wrapped / step;
        let mut index = x.floor() as usize;
        if index >= n {
            index = n - 1;
        }
        let t = (x - index as f64).clamp(0.0, 1.0);
        let s0 = self.s_h_at_s3d[index];
        let s1 = self.s_h_at_s3d[index + 1];
        s0 + (s1 - s0) * t
    }

    fn pose_at(&self, s_h: f64) -> (f64, f64, f64) {
        let s = if s_h.is_finite() {
            s_h.clamp(0.0, self.horizontal_m)
        } else {
            0.0
        };
        let Some(first) = self.placed.first() else {
            return (0.0, 0.0, 0.0);
        };
        let mut chosen = first;
        for seg in &self.placed {
            if s + 1.0e-9 >= seg.s0 {
                chosen = seg;
            } else {
                break;
            }
        }
        let ds = (s - chosen.s0).max(0.0);
        match chosen.kind {
            SegKind::Line { length } => {
                sample_line(chosen.x, chosen.z, chosen.heading, ds.min(length))
            }
            SegKind::Arc { radius, angle } => {
                let max_d = radius * angle.abs();
                sample_arc(
                    chosen.x,
                    chosen.z,
                    chosen.heading,
                    radius,
                    angle,
                    ds.min(max_d),
                )
            }
        }
    }

    fn grade_at_h(&self, s_h: f64) -> f64 {
        let s = s_h.clamp(0.0, self.horizontal_m);
        let mut cursor = 0.0;
        for (index, span) in self.grade.iter().enumerate() {
            let len = span.length();
            let end = cursor + len;
            let last = index + 1 == self.grade.len();
            if s <= end + 1.0e-9 || last {
                return span.grade_at((s - cursor).clamp(0.0, len));
            }
            cursor = end;
        }
        0.0
    }

    fn elevation_at_h(&self, s_h: f64) -> f64 {
        let s = s_h.clamp(0.0, self.horizontal_m);
        let mut cursor = 0.0;
        let mut elevation = 0.0;
        for span in &self.grade {
            let len = span.length();
            let end = cursor + len;
            if s <= end + 1.0e-12 {
                return elevation + span.elev_gain((s - cursor).clamp(0.0, len));
            }
            elevation += span.elev_gain(len);
            cursor = end;
        }
        elevation
    }
}

impl std::str::FromStr for Course {
    type Err = CourseError;

    /// Parses a course description.
    ///
    /// The text is JSON. Validation failures return [`CourseError`] instead
    /// of panicking: bad JSON, an empty name, non-positive lengths, a path
    /// that does not close, a grade discontinuity, grade steeper than 100%,
    /// or a net elevation change.
    fn from_str(data: &str) -> Result<Self, Self::Err> {
        parse_course(data)
    }
}

fn unit_f32(v: DVec3) -> [f32; 3] {
    let mut out = [v.x as f32, v.y as f32, v.z as f32];
    let mag = (out[0] * out[0] + out[1] * out[1] + out[2] * out[2]).sqrt();
    if mag > 0.0 {
        out = [out[0] / mag, out[1] / mag, out[2] / mag];
    } else {
        out = [1.0, 0.0, 0.0];
    }
    out
}

fn sample_line(x: f64, z: f64, heading: f64, distance: f64) -> (f64, f64, f64) {
    (
        x + distance * heading.cos(),
        z + distance * heading.sin(),
        heading,
    )
}

/// Point and heading `distance` meters along a circular arc.
///
/// `angle` is the full signed sweep of the arc in radians, positive to the
/// left. `distance` runs from 0 to `radius * angle.abs()`.
fn sample_arc(
    x: f64,
    z: f64,
    heading: f64,
    radius: f64,
    angle: f64,
    distance: f64,
) -> (f64, f64, f64) {
    let dir = if angle >= 0.0 { 1.0 } else { -1.0 };
    let travelled = dir * distance / radius;
    let normal = heading + dir * std::f64::consts::FRAC_PI_2;
    let cx = x + radius * normal.cos();
    let cz = z + radius * normal.sin();
    let start_from_center = heading - dir * std::f64::consts::FRAC_PI_2;
    let a = start_from_center + travelled;
    (
        cx + radius * a.cos(),
        cz + radius * a.sin(),
        heading + travelled,
    )
}

pub(crate) fn angle_diff(a: f64, b: f64) -> f64 {
    let d = (a - b).rem_euclid(std::f64::consts::TAU);
    if d > std::f64::consts::PI {
        d - std::f64::consts::TAU
    } else {
        d
    }
}

/// Read-only segment summary in the active travel direction for course linting.
#[derive(Clone, Copy, Debug)]
pub(crate) struct RawSegment {
    pub(crate) s_3d0: f64,
    pub(crate) length_3d: f64,
    pub(crate) length_h: f64,
    pub(crate) start_heading: f64,
    pub(crate) end_heading: f64,
    pub(crate) arc: Option<(f64, f64)>,
}

fn smoothstep(t: f64) -> f64 {
    let t = t.clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

fn smoothstep_integral(t: f64) -> f64 {
    let t = t.clamp(0.0, 1.0);
    let t3 = t * t * t;
    t3 - 0.5 * t3 * t
}

#[derive(Clone)]
struct Placed {
    s0: f64,
    x: f64,
    z: f64,
    heading: f64,
    kind: SegKind,
}

#[derive(Clone, Copy)]
enum SegKind {
    Line { length: f64 },
    Arc { radius: f64, angle: f64 },
}

#[derive(Clone)]
enum GradeSpan {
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
    fn length(&self) -> f64 {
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

    fn grade_at(&self, s: f64) -> f64 {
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

    fn elev_gain(&self, s: f64) -> f64 {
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

    fn ascent_descent(&self) -> (f64, f64) {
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
    horizon_bearing_rad: Option<f32>,
    start: StartFile,
    segments: Vec<SegmentFile>,
    grade: Vec<GradeFile>,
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
    named_segments: Vec<NamedSegmentFile>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    galleries: Vec<CourseGalleryFile>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    branch_roads: Vec<BranchRoadFile>,
    #[serde(default)]
    rivers: Vec<CourseRiverFile>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    water_table_y: Option<f32>,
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
struct CourseRiverFile {
    id: String,
    width_m: f32,
    depth_m: f32,
    points: Vec<RiverPoint>,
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

fn parse_course(data: &str) -> Result<Course, CourseError> {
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
    if let Some(bearing) = file.horizon_bearing_rad
        && !bearing.is_finite()
    {
        return Err(CourseError::new("horizon_bearing_rad must be finite"));
    }
    if let Some(wy) = file.water_table_y
        && !wy.is_finite()
    {
        return Err(CourseError::new("water_table_y must be finite"));
    }
    let meta = CourseMeta {
        theme: theme.to_owned(),
        mood: mood.to_owned(),
        description,
        bots,
        horizon_bearing_rad: file.horizon_bearing_rad,
    };
    let kind = parse_kind(file.kind.as_deref())?;
    if !file.start.x.is_finite() || !file.start.z.is_finite() || !file.start.heading_rad.is_finite()
    {
        return Err(CourseError::new("start pose is not finite"));
    }
    if file.segments.is_empty() {
        return Err(CourseError::new("course needs at least one segment"));
    }
    if file.grade.is_empty() {
        return Err(CourseError::new("course needs a grade profile"));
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

    let grade = parse_grade(&file.grade, horizontal_m, closed)?;
    let mut ascent = 0.0;
    let mut descent = 0.0;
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
        kind,
        surfaces: Vec::new(),
        crossings: Vec::new(),
        zones: Vec::new(),
        landmarks: Vec::new(),
        named_segments: Vec::new(),
        galleries: Vec::new(),
        branch_roads: Vec::new(),
        rivers: Vec::new(),
        water_table_y: file.water_table_y,
        s_h_at_s3d: Vec::new(),
    };
    let (length_m, s_h_at_s3d) = build_arc_table(&draft);
    let crossings = parse_crossings(&file.crossings, length_m)?;
    let surfaces = parse_surfaces(&file.surfaces, length_m, kind)?;
    let zones = parse_zones(&file.zones, length_m)?;
    let landmarks = parse_landmarks(&file.landmarks, length_m)?;
    let named_segments = parse_named_segments(&file.named_segments, length_m)?;
    let galleries = parse_galleries(&file.galleries, length_m)?;
    let branch_roads = parse_branch_roads(&file.branch_roads, length_m)?;
    let rivers = parse_rivers(&file.rivers)?;
    Ok(Course {
        length_m,
        s_h_at_s3d,
        crossings,
        surfaces,
        zones,
        landmarks,
        named_segments,
        galleries,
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
        if entry.end_m > lap_length_m + 1.0e-9 {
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
        zones.push(CourseZone {
            id: id.to_owned(),
            start_m: entry.start_m,
            end_m: entry.end_m,
            enclosure: entry.enclosure,
            cut_side: entry.cut_side,
            scatter_density: entry.scatter_density,
            crowds: entry.crowds,
            furniture: entry.furniture,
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
        if !entry.distance_m.is_finite()
            || entry.distance_m < 0.0
            || entry.distance_m > lap_length_m + 1.0e-9
        {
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
            distance_m: entry.distance_m,
            side: entry.side,
            road_m: entry.road_m,
            footprint_m: entry.footprint_m,
            parallel_to_road: entry.parallel_to_road,
        });
    }
    landmarks.sort_by(|a, b| a.distance_m.total_cmp(&b.distance_m));
    Ok(landmarks)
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
        if entry.end_m < 0.0 || entry.end_m > lap_length_m + 1.0e-9 {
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
        segments.push(NamedSegment {
            id: id.to_owned(),
            name: name.to_owned(),
            kind: entry.kind,
            start_m: entry.start_m,
            end_m: entry.end_m,
            category,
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
        let end = entry.start_m + entry.length_m;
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
        let end = entry.start_m + entry.length_m;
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
        let end = entry.start_m + entry.length_m;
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

fn parse_rivers(file: &[CourseRiverFile]) -> Result<Vec<CourseRiver>, CourseError> {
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
            points: entry.points.clone(),
        });
    }
    Ok(rivers)
}

fn horizontal_len(kind: &SegKind) -> f64 {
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

    use super::*;

    fn pos_dist(a: [f32; 3], b: [f32; 3]) -> f32 {
        let dx = a[0] - b[0];
        let dy = a[1] - b[1];
        let dz = a[2] - b[2];
        (dx * dx + dy * dy + dz * dz).sqrt()
    }

    fn heading_of(tangent: [f32; 3]) -> f64 {
        f64::from(tangent[2]).atan2(f64::from(tangent[0]))
    }

    #[test]
    fn left_quarter_circle_ends_north_of_east() {
        let (x, z, h) = sample_arc(
            0.0,
            0.0,
            0.0,
            10.0,
            std::f64::consts::FRAC_PI_2,
            10.0 * std::f64::consts::FRAC_PI_2,
        );
        assert!((x - 10.0).abs() < 1e-9, "{x}");
        assert!((z - 10.0).abs() < 1e-9, "{z}");
        assert!((h - std::f64::consts::FRAC_PI_2).abs() < 1e-9, "{h}");
    }

    #[test]
    fn right_hairpin_from_west_offsets_north() {
        let r = 36.0;
        let (x, z, h) = sample_arc(
            0.0,
            0.0,
            std::f64::consts::PI,
            r,
            -std::f64::consts::PI,
            r * std::f64::consts::PI,
        );
        assert!(x.abs() < 1e-8, "{x}");
        assert!((z - 2.0 * r).abs() < 1e-8, "{z}");
        assert!(angle_diff(h, 0.0).abs() < 1e-8, "{h}");
    }

    #[test]
    fn smoothstep_full_integral_is_half() {
        assert!((smoothstep_integral(1.0) - 0.5).abs() < 1e-12);
    }

    #[test]
    fn wave_ascent_matches_the_closed_form() {
        let length = 800.0;
        let span = GradeSpan::Wave {
            length,
            amplitude_pct: 5.0,
            cycles: 2,
        };
        let (up, down) = span.ascent_descent();
        let expected = 0.05 * length / std::f64::consts::PI;
        assert!((up - expected).abs() < 1e-9, "{up} vs {expected}");
        assert!((down - expected).abs() < 1e-9);
        assert!(span.elev_gain(length).abs() < 1e-9);
    }

    #[test]
    fn lonely_road_loads_closes_and_reverses() {
        let course = Course::lonely_road();
        assert_eq!(course.name(), "Lonely Road");
        let length = course.length_m();
        assert!((length - 18_000.0).abs() <= 100.0, "lap length {length} m");

        let p0 = course.position_at(0.0);
        let p_end = course.position_at(length);
        assert!(pos_dist(p0, p_end) < 1e-2, "seam {p0:?} vs {p_end:?}");
        assert!(course.elevation_at(0.0).abs() < 1e-2);
        assert!(course.elevation_at(length).abs() < 1e-2);

        let mut min_g = f32::MAX;
        let mut max_g = f32::MIN;
        let mut d = 0.0;
        while d <= length {
            let g = course.grade_pct_at(d);
            min_g = min_g.min(g);
            max_g = max_g.max(g);
            d += 10.0;
        }
        assert!(max_g <= 3.8, "max grade {max_g}%");
        assert!(min_g >= -3.5, "min grade {min_g}%");
        assert!(f64::from(course.total_ascent_m()) >= 100.0);
        assert!(f64::from(course.total_ascent_m()) <= 150.0);

        let mut longest_straight = 0.0_f64;
        let mut run = 0.0_f64;
        let mut prev = heading_of(course.tangent_at(0.0));
        let step = 5.0;
        let mut dist = 0.0;
        while dist < length {
            dist += step;
            let h = heading_of(course.tangent_at(dist));
            let dh = angle_diff(h, prev).abs();
            if dh < 1.0e-4 {
                run += step;
            } else {
                longest_straight = longest_straight.max(run);
                run = 0.0;
            }
            prev = h;
        }
        longest_straight = longest_straight.max(run);
        assert!(
            (800.0..=1_850.0).contains(&longest_straight),
            "longest near-straight run {longest_straight} m"
        );

        let backward = course.reversed();
        assert!(backward.is_reversed());
        let mirrored = (length - length * 0.42).rem_euclid(length);
        let gap = (backward.elevation_at(length * 0.42) - course.elevation_at(mirrored)).abs();
        assert!(gap < 1.0e-2_f32, "{gap}");
        let back = backward.reversed();
        assert!(!back.is_reversed());
        assert!((back.length_m() - length).abs() < 1e-6);
    }

    #[test]
    fn penguin_pass_is_closed_by_default() {
        let course = Course::penguin_pass();
        assert!(course.is_closed());
    }

    #[test]
    fn open_course_json_parses_without_closing() {
        let json = r#"{
            "name": "Open stub",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 1200.0}],
            "grade": [
                {"type": "hold", "length_m": 600.0, "grade_pct": 2.0},
                {"type": "hold", "length_m": 600.0, "grade_pct": -1.0}
            ]
        }"#;
        let course = Course::from_str(json).expect("open course");
        assert!(!course.is_closed());
        assert!((course.length_m() - 1200.0).abs() < 0.5);
        assert!((course.position_at(0.0)[0] - 0.0).abs() < 1e-3);
        let end = course.position_at(course.length_m());
        assert!((end[0] - 1200.0).abs() < 1.0, "end {end:?}");
    }

    #[test]
    fn open_course_clamps_distance_past_the_end() {
        let json = r#"{
            "name": "Open",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 400.0}],
            "grade": [{"type": "hold", "length_m": 400.0, "grade_pct": 0.0}]
        }"#;
        let course = Course::from_str(json).unwrap();
        let at_end = course.position_at(400.0);
        let past = course.position_at(900.0);
        assert_eq!(at_end, past);
    }

    #[test]
    fn closed_course_still_rejects_an_open_polyline() {
        let json = r#"{
            "name": "Broken",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 500.0}],
            "grade": [{"type": "hold", "length_m": 500.0, "grade_pct": 0.0}]
        }"#;
        let err = Course::from_str(json).unwrap_err();
        assert!(err.to_string().contains("path does not close"), "{}", err);
    }

    #[test]
    fn penguin_pass_length_seam_and_tangent() {
        let course = Course::penguin_pass();
        assert_eq!(course.name(), "Penguin Pass");
        let length = course.length_m();
        assert!(
            (length - 16_500.0).abs() <= 10.0,
            "lap length {length} m is outside 16500 ± 10"
        );

        let p0 = course.position_at(0.0);
        let p_end = course.position_at(length);
        let p_neg = course.position_at(-length);
        assert!(
            pos_dist(p0, p_end) < 1e-2,
            "seam position {p0:?} vs {p_end:?}"
        );
        assert!(pos_dist(p0, p_neg) < 1e-2, "negative wrap {p_neg:?}");

        let t0 = course.tangent_at(0.0);
        let t_end = course.tangent_at(length);
        let dot = t0[0] * t_end[0] + t0[1] * t_end[1] + t0[2] * t_end[2];
        assert!(
            dot > 0.9999,
            "seam heading dot {dot}, t0 {t0:?} t_end {t_end:?}"
        );

        // 1 m of parameter is 1 m of road, including across the start line.
        let steps = length.floor() as usize;
        for i in 0..steps {
            let d0 = i as f64;
            let d1 = d0 + 1.0;
            let dist = pos_dist(course.position_at(d0), course.position_at(d1));
            assert!((dist - 1.0).abs() < 0.01, "3D step at {d0} m was {dist} m");
        }
    }

    #[test]
    fn penguin_pass_grade_ascent_and_datum() {
        let course = Course::penguin_pass();
        let length = course.length_m();
        let mut min_g = f32::MAX;
        let mut max_g = f32::MIN;
        let mut max_jump = 0.0f32;
        let mut up = 0.0f64;
        let mut down = 0.0f64;
        let mut min_elev = f32::MAX;
        let mut d = 0.0;
        let mut prev_g = course.grade_pct_at(0.0);
        while d < length {
            let g = course.grade_pct_at(d);
            assert!(
                (-12.0..=12.0).contains(&g),
                "grade {g}% at {d} m is outside ±12%"
            );
            min_g = min_g.min(g);
            max_g = max_g.max(g);
            let elev = course.elevation_at(d);
            min_elev = min_elev.min(elev);
            let d2 = (d + 1.0).min(length);
            let g2 = course.grade_pct_at(d2);
            let jump = (g2 - prev_g).abs();
            max_jump = max_jump.max(jump);
            let dy = f64::from(course.elevation_at(d2) - elev);
            if dy >= 0.0 {
                up += dy;
            } else {
                down -= dy;
            }
            prev_g = g2;
            if d2 <= d {
                break;
            }
            d = d2;
        }
        assert!(
            max_jump <= 1.5,
            "grade jump {max_jump}% exceeds 1.5% per meter (range {min_g}..{max_g})"
        );
        // Samples telescope around a closed loop, so the positive and
        // negative elevation changes differ only by rounding.
        assert!(
            (up - down).abs() < 0.05,
            "ascent {up} m vs descent {down} m"
        );
        let ascent = f64::from(course.total_ascent_m());
        assert!(
            (620.0..=680.0).contains(&ascent),
            "total ascent {ascent} m is outside 620..=680"
        );
        assert!(
            (ascent - up).abs() < 0.5,
            "analytic ascent {ascent} vs sampled {up}"
        );
        assert!(
            min_elev >= -0.05,
            "road drops below the start datum: {min_elev} m"
        );
        assert!(course.elevation_at(0.0).abs() < 1e-3);
    }

    #[test]
    fn penguin_pass_turn_radius_is_at_least_12m() {
        let course = Course::penguin_pass();
        let steps = course.length_m().floor() as usize;
        let mut min_radius = f64::MAX;
        for i in 0..steps {
            let d0 = i as f64;
            let d1 = d0 + 1.0;
            let p0 = course.position_at(d0);
            let p1 = course.position_at(d1);
            let horiz = f64::hypot(f64::from(p1[0] - p0[0]), f64::from(p1[2] - p0[2]));
            let dh = angle_diff(
                heading_of(course.tangent_at(d1)),
                heading_of(course.tangent_at(d0)),
            )
            .abs();
            if horiz < 1e-3 || dh < 1e-6 {
                continue;
            }
            let radius = horiz / dh;
            min_radius = min_radius.min(radius);
        }
        assert!(
            min_radius >= 36.0,
            "minimum horizontal radius {min_radius} m is under 36 m"
        );
    }

    #[test]
    fn penguin_pass_clearance_and_footprint() {
        let course = Course::penguin_pass();
        let length = course.length_m();
        // Points farther than this along the centerline (the short way
        // around the loop) are not a consecutive stretch. 220 m exceeds one
        // 180-degree R=60 m hairpin arc (~188.5 m) so points along the same
        // turn are not flagged, while parallel switchback legs (120 m apart)
        // are checked rather than exempted.
        let consecutive_m = 220.0;
        let n = length.round() as usize;
        let step = length / n as f64;
        let points: Vec<(f64, f64)> = (0..n)
            .map(|i| {
                let p = course.position_at(i as f64 * step);
                (f64::from(p[0]), f64::from(p[2]))
            })
            .collect();
        let mut min_sq = f64::MAX;
        let mut min_pair = (0usize, 0usize);
        for i in 0..n {
            for j in (i + 1)..n {
                let along = (j - i) as f64 * step;
                let short = along.min(length - along);
                if short <= consecutive_m {
                    continue;
                }
                let dx = points[j].0 - points[i].0;
                let dz = points[j].1 - points[i].1;
                let dsq = dx * dx + dz * dz;
                if dsq < min_sq {
                    min_sq = dsq;
                    min_pair = (i, j);
                }
            }
        }
        let min_clear = min_sq.sqrt();
        let (i, j) = min_pair;
        assert!(
            min_clear >= 110.0,
            "plan clearance {min_clear} m between {i} m and {j} m (limit 110 m, ignoring stretches within {consecutive_m} m)"
        );

        let mut min_x = f64::MAX;
        let mut max_x = f64::MIN;
        let mut min_z = f64::MAX;
        let mut max_z = f64::MIN;
        for (x, z) in points {
            min_x = min_x.min(x);
            max_x = max_x.max(x);
            min_z = min_z.min(z);
            max_z = max_z.max(z);
        }
        let dx = max_x - min_x;
        let dz = max_z - min_z;
        assert!(dx <= 8_200.0 && dz <= 8_200.0, "footprint {dx} m by {dz} m");
        let cx = 0.5 * (min_x + max_x);
        let cz = 0.5 * (min_z + max_z);
        assert!(
            cx.abs() < 15.0 && cz.abs() < 15.0,
            "footprint center ({cx}, {cz}) is far from the origin"
        );
    }

    #[test]
    fn sampling_wraps_and_grade_matches_elevation() {
        let course = Course::penguin_pass();
        let length = course.length_m();
        let mut d = 0.0;
        while d <= length {
            let p = course.position_at(d);
            let wrapped = course.position_at(d + 2.0 * length);
            let negative = course.position_at(d - length);
            assert!(pos_dist(p, wrapped) < 1e-2, "wrap at {d}");
            assert!(pos_dist(p, negative) < 1e-2, "negative at {d}");
            assert!((p[1] - course.elevation_at(d)).abs() < 1e-4);

            let t = course.tangent_at(d);
            let mag = (t[0] * t[0] + t[1] * t[1] + t[2] * t[2]).sqrt();
            assert!((mag - 1.0).abs() < 1e-5, "tangent mag {mag} at {d}");

            let ahead = course.position_at(d + 1.0);
            let dx = ahead[0] - p[0];
            let dy = ahead[1] - p[1];
            let dz = ahead[2] - p[2];
            let step = (dx * dx + dy * dy + dz * dz).sqrt();
            let dot = t[0] * dx + t[1] * dy + t[2] * dz;
            assert!(step > 0.5 && dot / step > 0.99, "tangent diverges at {d}");

            // Centered difference over 1 m of 3D distance. Grade changes
            // slowly, so this agrees with the analytic rise/run to well
            // under a tenth of a percent.
            let eps = 0.5;
            let y0 = course.elevation_at(d - eps);
            let y1 = course.elevation_at(d + eps);
            let p0 = course.position_at(d - eps);
            let p1 = course.position_at(d + eps);
            let horiz = f64::hypot(f64::from(p1[0] - p0[0]), f64::from(p1[2] - p0[2]));
            assert!(horiz > 0.2, "horizontal step collapsed at {d}");
            let finite = 100.0 * f64::from(y1 - y0) / horiz;
            let grade = f64::from(course.grade_pct_at(d));
            assert!(
                (grade - finite).abs() < 0.05,
                "grade {grade}% vs finite difference {finite}% at {d} m"
            );

            d += 100.0;
        }

        let profile = course.profile(250.0);
        assert!(profile.len() > 10);
        assert!(profile[0].distance_m.abs() < 1e-9);
        let last = profile.last().expect("profile has a point");
        assert!((last.distance_m - length).abs() < 1e-6);
        for window in profile.windows(2) {
            assert!(window[1].distance_m > window[0].distance_m);
            // The last segment closes the lap, so it can be a hair longer
            // than the requested step when the length is not a multiple.
            assert!(window[1].distance_m - window[0].distance_m <= 250.0 + 1e-3);
            let elev = course.elevation_at(window[0].distance_m);
            assert!((elev - window[0].elevation_m).abs() < 1e-4);
        }
        assert!(course.profile(0.0).is_empty());
        assert!(course.profile(f64::NAN).is_empty());
    }

    #[test]
    fn invalid_descriptions_are_errors() {
        let err = Course::from_str("{").unwrap_err();
        assert!(err.to_string().contains("invalid JSON"), "{err}");

        let err = Course::from_str(
            r#"{"name":"  ","start":{"x":0,"z":0,"heading_rad":0},"segments":[{"type":"line","length_m":10}],"grade":[{"type":"hold","length_m":10,"grade_pct":0}]}"#,
        )
        .unwrap_err();
        assert!(err.to_string().contains("name"), "{err}");

        let open = serde_json::json!({
            "name": "Open",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 100.0}],
            "grade": [{"type": "hold", "length_m": 100.0, "grade_pct": 0.0}]
        });
        let err = Course::from_str(&open.to_string()).unwrap_err();
        assert!(err.to_string().contains("does not close"), "{err}");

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

        let climbed = serde_json::json!({
            "name": "Net climb",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": radius, "angle_rad": angle}],
            "grade": [
                {"type": "smooth", "length_m": length / 2.0, "to_grade_pct": 4.0},
                {"type": "smooth", "length_m": length / 2.0, "to_grade_pct": 0.0}
            ]
        });
        let err = Course::from_str(&climbed.to_string()).unwrap_err();
        assert!(err.to_string().contains("net elevation"), "{err}");
    }

    fn grade_samples(course: &Course) -> Vec<(f64, f32)> {
        let steps = course.length_m().floor() as usize;
        (0..steps)
            .map(|i| {
                let distance = i as f64;
                (distance, course.grade_pct_at(distance))
            })
            .collect()
    }

    /// Climb from the first sustained rise through the kick, stopping where
    /// the grade falls away onto the ridge.
    fn climb_bounds(samples: &[(f64, f32)]) -> (f64, f64) {
        let start = samples
            .iter()
            .find(|(_, grade)| *grade > 2.0)
            .map(|(distance, _)| *distance)
            .expect("climb starts");
        let mut seen_kick = false;
        let mut end = start;
        for (distance, grade) in samples.iter().copied().filter(|(d, _)| *d >= start) {
            if grade >= 9.0 {
                seen_kick = true;
            }
            if seen_kick && grade < 1.0 {
                end = distance;
                break;
            }
        }
        (start, end)
    }

    fn descent_bounds(samples: &[(f64, f32)], climb_end: f64) -> (f64, f64) {
        // The ridge wave also dips below -2%. The descent is the first stretch
        // that stays steeper than -8% for 40 m.
        let start = samples
            .windows(40)
            .find(|window| {
                window[0].0 >= climb_end && window.iter().all(|(_, grade)| *grade < -8.0)
            })
            .map(|window| window[0].0)
            .expect("descent starts");
        let mut end = samples
            .last()
            .map(|(distance, _)| *distance)
            .unwrap_or(start);
        for (distance, grade) in samples.iter().copied().filter(|(d, _)| *d >= start) {
            if grade > -1.0 {
                end = distance;
                break;
            }
        }
        (start, end)
    }

    fn stddev(values: &[f32]) -> f64 {
        let n = values.len() as f64;
        let mean = values.iter().map(|value| f64::from(*value)).sum::<f64>() / n;
        let variance = values
            .iter()
            .map(|value| {
                let delta = f64::from(*value) - mean;
                delta * delta
            })
            .sum::<f64>()
            / n;
        variance.sqrt()
    }

    /// Runs where the grade stays inside a 0.3 point band for at least `min_len` meters.
    fn plateaus(samples: &[(f64, f32)], min_len: f64) -> Vec<(f64, f64, f32)> {
        let mut found = Vec::new();
        let mut index = 0;
        while index < samples.len() {
            let origin = samples[index].1;
            let mut end = index;
            while end + 1 < samples.len()
                && (samples[end + 1].1 - origin).abs() <= 0.3
                && samples[end + 1].0 - samples[index].0 <= 5_000.0
            {
                end += 1;
            }
            let length = samples[end].0 - samples[index].0;
            if length >= min_len {
                let mean = samples[index..=end]
                    .iter()
                    .map(|(_, grade)| f64::from(*grade))
                    .sum::<f64>()
                    / (end - index + 1) as f64;
                found.push((samples[index].0, samples[end].0, mean as f32));
                index = end + 1;
            } else {
                index += 1;
            }
        }
        found
    }

    fn distinct_pitches(means: &[f32], gap: f32) -> usize {
        let mut ordered = means.to_vec();
        ordered.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        let mut count = 1usize;
        let mut last = ordered[0];
        for value in ordered.iter().skip(1).copied() {
            if value - last >= gap {
                count += 1;
                last = value;
            }
        }
        count
    }

    fn longest_in_band(samples: &[(f64, f32)], lo: f32, hi: f32) -> Option<(f64, f64)> {
        let mut best: Option<(f64, f64)> = None;
        let mut run_start: Option<f64> = None;
        for (distance, grade) in samples {
            if (lo..=hi).contains(grade) {
                if run_start.is_none() {
                    run_start = Some(*distance);
                }
            } else if let Some(start) = run_start.take() {
                best = longer_run(best, start, *distance);
            }
        }
        if let Some(start) = run_start
            && let Some((last, _)) = samples.last()
        {
            best = longer_run(best, start, *last);
        }
        best
    }

    fn longer_run(best: Option<(f64, f64)>, start: f64, end: f64) -> Option<(f64, f64)> {
        match best {
            Some((open, close)) if close - open >= end - start => best,
            _ => Some((start, end)),
        }
    }

    #[test]
    fn penguin_pass_climb_is_not_one_pitch() {
        let course = Course::penguin_pass();
        let samples = grade_samples(&course);
        let (start, end) = climb_bounds(&samples);
        let climb: Vec<(f64, f32)> = samples
            .iter()
            .copied()
            .filter(|(distance, _)| *distance >= start && *distance < end)
            .collect();
        let pitches: Vec<f32> = plateaus(&climb, 80.0)
            .into_iter()
            .map(|(_, _, mean)| mean)
            .filter(|mean| *mean > 2.0)
            .collect();
        let distinct = distinct_pitches(&pitches, 1.5);
        assert!(
            distinct >= 4,
            "climb plateaus {pitches:?} collapse to {distinct} pitches; a constant ramp would be 1"
        );
        let values: Vec<f32> = climb.iter().map(|(_, grade)| *grade).collect();
        let spread = stddev(&values);
        // A single 8% ramp stays near 0.5 once the opening transition is
        // excluded by the plateau count; the spread here is the whole climb,
        // including transitions, and a flat ramp still lands well under 1.2.
        assert!(
            spread > 1.2,
            "climb grade standard deviation {spread:.2} is too small for a varied pitch (bounds {start:.0}..{end:.0})"
        );
    }

    #[test]
    fn penguin_pass_climb_has_a_breather_and_a_kick() {
        let course = Course::penguin_pass();
        let samples = grade_samples(&course);
        let (start, end) = climb_bounds(&samples);
        let span = end - start;
        let climb: Vec<(f64, f32)> = samples
            .iter()
            .copied()
            .filter(|(distance, _)| *distance >= start && *distance < end)
            .collect();
        let breather = longest_in_band(&climb, 1.5, 2.5).expect("breather run");
        let breather_len = breather.1 - breather.0;
        let breather_mid = (breather.0 + breather.1) * 0.5;
        assert!(
            (400.0..=850.0).contains(&breather_len),
            "breather length {breather_len:.0} m ({breather:?})"
        );
        let breather_fraction = (breather_mid - start) / span;
        assert!(
            (0.25..=0.60).contains(&breather_fraction),
            "breather sits at {breather_fraction:.2} of the climb, not around the middle"
        );
        let kick = longest_in_band(&climb, 10.2, 11.0).expect("kick run");
        let kick_len = kick.1 - kick.0;
        let kick_mid = (kick.0 + kick.1) * 0.5;
        assert!(
            (450.0..=1_600.0).contains(&kick_len),
            "kick length {kick_len:.0} m ({kick:?})"
        );
        let kick_fraction = (kick_mid - start) / span;
        assert!(
            kick_fraction >= 0.66,
            "kick midpoint is at {kick_fraction:.2} of the climb, not in the upper third"
        );
    }

    #[test]
    fn penguin_pass_descent_changes_pitch() {
        let course = Course::penguin_pass();
        let samples = grade_samples(&course);
        let (climb_start, climb_end) = climb_bounds(&samples);
        let (descent_start, descent_end) = descent_bounds(&samples, climb_end);
        let descent: Vec<(f64, f32)> = samples
            .iter()
            .copied()
            .filter(|(distance, _)| *distance >= descent_start && *distance < descent_end)
            .collect();
        let values: Vec<f32> = descent.iter().map(|(_, grade)| *grade).collect();
        let spread = stddev(&values);
        assert!(
            spread > 1.0,
            "descent grade standard deviation {spread:.2} still looks like one ramp"
        );
        let easing = longest_in_band(&descent, -7.5, -4.5).expect("descent easing");
        assert!(
            easing.1 - easing.0 >= 80.0,
            "descent easing is only {:.0} m",
            easing.1 - easing.0
        );
        let steep = longest_in_band(&descent, -12.0, -9.0).expect("steep descent");
        assert!(
            steep.1 - steep.0 >= 100.0,
            "steep descent run is only {:.0} m",
            steep.1 - steep.0
        );
        let ridge: Vec<f32> = samples
            .iter()
            .filter(|(distance, _)| *distance >= climb_end && *distance < descent_start)
            .map(|(_, grade)| *grade)
            .collect();
        let ridge_max = ridge.iter().copied().fold(f32::MIN, f32::max);
        let ridge_min = ridge.iter().copied().fold(f32::MAX, f32::min);
        assert!(
            ridge_max > 2.0 && ridge_min < -3.0,
            "ridge between {climb_end:.0} and {descent_start:.0} spans {ridge_min:.1}..{ridge_max:.1}, climb started at {climb_start:.0}"
        );
    }

    #[test]
    fn reversed_toggles_and_round_trips() {
        let course = Course::penguin_pass();
        assert!(!course.is_reversed());
        assert_eq!(course.name(), "Penguin Pass");
        let backward = course.reversed();
        assert!(backward.is_reversed());
        assert_eq!(backward.name(), course.name());
        assert_eq!(backward.length_m(), course.length_m());
        assert_eq!(backward.total_ascent_m(), course.total_ascent_m());
        let restored = backward.reversed();
        assert!(!restored.is_reversed());
        let length = course.length_m();
        for i in 0..500 {
            let d = length * i as f64 / 500.0;
            assert_eq!(
                course.position_at(d),
                restored.position_at(d),
                "position at {d}"
            );
            assert_eq!(course.elevation_at(d), restored.elevation_at(d));
            assert_eq!(course.tangent_at(d), restored.tangent_at(d));
            assert_eq!(course.grade_pct_at(d), restored.grade_pct_at(d));
        }
    }

    #[test]
    fn reversed_start_line_is_the_datum() {
        let course = Course::penguin_pass().reversed();
        let length = course.length_m();
        assert_eq!(course.position_at(0.0), course.position_at(length));
        assert_eq!(course.elevation_at(0.0), 0.0);
        assert_eq!(course.elevation_at(length), 0.0);
    }

    #[test]
    fn reversed_tangent_matches_the_chord() {
        let course = Course::penguin_pass().reversed();
        let length = course.length_m();
        let n = 200;
        for i in 0..n {
            let d = length * i as f64 / n as f64;
            let t = course.tangent_at(d);
            let mag = (t[0] * t[0] + t[1] * t[1] + t[2] * t[2]).sqrt();
            assert!((mag - 1.0).abs() < 1e-5, "tangent mag {mag} at {d}");
            let behind = course.position_at(d - 0.5);
            let ahead = course.position_at(d + 0.5);
            let dx = ahead[0] - behind[0];
            let dy = ahead[1] - behind[1];
            let dz = ahead[2] - behind[2];
            let chord = (dx * dx + dy * dy + dz * dz).sqrt();
            assert!(chord > 0.5, "chord {chord} at {d}");
            let dot = (t[0] * dx + t[1] * dy + t[2] * dz) / chord;
            assert!(dot > 0.999, "tangent dot {dot} at {d} m, tangent {t:?}");
        }
    }

    #[test]
    fn reversed_grade_matches_elevation_slope() {
        let forward = Course::penguin_pass();
        let course = forward.reversed();
        let length = course.length_m();
        let steps = length.floor() as usize;
        for i in 0..steps {
            let d = i as f64;
            let wrapped = d.rem_euclid(length);
            let d_fwd = (length - wrapped).rem_euclid(length);
            let stored = -forward.grade_pct_at(d_fwd);
            assert_eq!(course.grade_pct_at(d), stored, "grade sign at {d}");

            let y0 = course.elevation_at(d - 1.0);
            let y1 = course.elevation_at(d + 1.0);
            let p0 = course.position_at(d - 1.0);
            let p1 = course.position_at(d + 1.0);
            let horiz = f64::hypot(f64::from(p1[0] - p0[0]), f64::from(p1[2] - p0[2]));
            assert!(horiz > 0.4, "horizontal step collapsed at {d}");
            // Half the horizontal chord, so `2 * horizontal_step` is the run.
            let horizontal_step = horiz / 2.0;
            let slope = f64::from(y1 - y0) / (2.0 * horizontal_step);
            let grade = f64::from(course.grade_pct_at(d)) / 100.0;
            assert!(
                (grade - slope).abs() < 5.0e-4,
                "grade {grade} vs slope {slope} at {d} m"
            );
        }
    }

    #[test]
    fn reversed_profile_mirrors_forward() {
        let course = Course::penguin_pass();
        let forward = course.profile(64.0);
        let backward = course.reversed().profile(64.0);
        assert_eq!(forward.len(), backward.len());
        assert!(forward.len() > 2);
        let length = course.length_m();
        for (fwd, rev) in forward.iter().zip(&backward) {
            assert!((fwd.distance_m - rev.distance_m).abs() < 1e-9);
            let wrapped = fwd.distance_m.rem_euclid(length);
            let d_fwd = (length - wrapped).rem_euclid(length);
            assert_eq!(
                rev.elevation_m,
                course.elevation_at(d_fwd),
                "profile at {} m",
                fwd.distance_m
            );
        }
    }

    #[test]
    fn reversed_ascent_matches_integrated_climbs() {
        let forward = Course::penguin_pass();
        let course = forward.reversed();
        let length = course.length_m();
        let mut up = 0.0_f64;
        let mut down = 0.0_f64;
        let mut d = 0.0;
        while d < length {
            let d2 = (d + 1.0).min(length);
            let dy = f64::from(course.elevation_at(d2) - course.elevation_at(d));
            if dy >= 0.0 {
                up += dy;
            } else {
                down -= dy;
            }
            if d2 <= d {
                break;
            }
            d = d2;
        }
        assert!(
            (up - down).abs() < 0.05,
            "ascent {up} m vs descent {down} m"
        );
        let ascent = f64::from(course.total_ascent_m());
        assert_eq!(course.total_ascent_m(), forward.total_ascent_m());
        assert!(
            (ascent - up).abs() < 0.5,
            "analytic ascent {ascent} vs sampled {up}"
        );
    }

    #[test]
    fn route_metadata_defaults_and_validation() {
        let radius = 40.0;
        let length = radius * std::f64::consts::TAU;
        let minimal = serde_json::json!({
            "name": "Tiny",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
            "grade": [{"type": "hold", "length_m": length, "grade_pct": 0.0}]
        });
        let course = Course::from_str(&minimal.to_string()).expect("minimal");
        assert_eq!(course.theme(), "alpine");
        assert_eq!(course.mood(), "energetic");
        assert_eq!(course.description(), "");
        assert!(course.bots());

        let full = serde_json::json!({
            "name": "Custom",
            "description": " A desert loop ",
            "theme": "desert",
            "mood": "solitary",
            "bots": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
            "grade": [{"type": "hold", "length_m": length, "grade_pct": 0.0}]
        });
        let course = Course::from_str(&full.to_string()).expect("full");
        assert_eq!(course.theme(), "desert");
        assert_eq!(course.mood(), "solitary");
        assert_eq!(course.description(), "A desert loop");
        assert!(!course.bots());
        let reversed = course.reversed();
        assert_eq!(reversed.theme(), "desert");
        assert_eq!(reversed.mood(), "solitary");
        assert_eq!(reversed.description(), "A desert loop");
        assert!(!reversed.bots());

        let mut bad_mood = minimal.clone();
        bad_mood.as_object_mut().unwrap().insert(
            "mood".to_owned(),
            serde_json::Value::String("jazz".to_owned()),
        );
        assert!(Course::from_str(&bad_mood.to_string()).is_err());

        let mut bad_theme = minimal.clone();
        let bad = bad_theme.as_object_mut().unwrap();
        bad.insert(
            "theme".to_owned(),
            serde_json::Value::String("../bad".to_owned()),
        );
        assert!(Course::from_str(&bad_theme.to_string()).is_err());
    }

    #[test]
    fn built_in_routes_expose_json_metadata() {
        let pass = Course::penguin_pass();
        assert_eq!(pass.theme(), "alpine");
        assert_eq!(pass.mood(), "energetic");
        assert!(!pass.description().is_empty());
        assert!(pass.bots());

        let lonely = Course::lonely_road();
        assert_eq!(lonely.theme(), "farmland");
        assert_eq!(lonely.mood(), "solitary");
        assert!(!lonely.description().is_empty());
        assert!(!lonely.bots());
    }

    #[test]
    fn is_route_id_rejects_bad_slugs() {
        assert!(is_route_id("valley_loop"));
        assert!(is_route_id("route-2"));
        assert!(!is_route_id(""));
        assert!(!is_route_id("-bad"));
        assert!(!is_route_id("../bad"));
        assert!(!is_route_id("UPPER"));
    }

    fn tiny_loop_json() -> serde_json::Value {
        let radius = 40.0;
        let length = radius * std::f64::consts::TAU;
        serde_json::json!({
            "name": "Tiny",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::TAU}],
            "grade": [{"type": "hold", "length_m": length, "grade_pct": 0.0}]
        })
    }

    fn tiny_trail_json(lap_m: f64) -> serde_json::Value {
        let radius = 40.0;
        let half = radius * std::f64::consts::PI;
        let half_lap = lap_m / 2.0;
        serde_json::json!({
            "name": "Tiny trail",
            "kind": "trail",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::PI},
                {"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::PI}
            ],
            "grade": [
                {"type": "hold", "length_m": half, "grade_pct": 0.0},
                {"type": "hold", "length_m": half, "grade_pct": 0.0}
            ],
            "surfaces": [
                {"start_m": 0.0, "length_m": half_lap, "surface": "gravel"},
                {"start_m": half_lap, "length_m": half_lap, "surface": "off-road"}
            ]
        })
    }

    fn tiny_trail_lap_m() -> f64 {
        let radius = 40.0;
        let half = radius * std::f64::consts::PI;
        let closed_arc = serde_json::json!({
            "name": "Measure",
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::PI},
                {"type": "arc", "radius_m": radius, "angle_rad": std::f64::consts::PI}
            ],
            "grade": [
                {"type": "hold", "length_m": half, "grade_pct": 0.0},
                {"type": "hold", "length_m": half, "grade_pct": 0.0}
            ]
        });
        Course::from_str(&closed_arc.to_string())
            .expect("measure lap")
            .length_m()
    }

    #[test]
    fn built_in_routes_are_roads_without_surface_spans() {
        let pass = Course::penguin_pass();
        assert_eq!(pass.kind(), CourseKind::Road);
        assert!(!pass.is_trail());
        assert!(pass.surfaces().is_empty());

        let lonely = Course::lonely_road();
        assert_eq!(lonely.kind(), CourseKind::Road);
        assert!(!lonely.is_trail());
        assert!(lonely.surfaces().is_empty());

        let millbrook = Course::millbrook_crossing();
        assert_eq!(millbrook.kind(), CourseKind::Road);
        assert!(!millbrook.is_trail());
        assert!(!millbrook.surfaces().is_empty());

        let redrock = Course::redrock_caldera();
        assert_eq!(redrock.kind(), CourseKind::Road);
        assert!(!redrock.is_trail());
        assert!(!redrock.surfaces().is_empty());
    }

    #[test]
    fn trail_surface_spans_cover_the_lap() {
        use pp_core::RoadSurface;

        let lap_m = tiny_trail_lap_m();
        let course = Course::from_str(&tiny_trail_json(lap_m).to_string()).expect("trail");
        assert!(course.is_trail());
        assert_eq!(course.surfaces().len(), 2);

        let lap = course.length_m();
        let half = lap / 2.0;
        assert_eq!(course.surface_at(10.0), Some(RoadSurface::Gravel));
        assert_eq!(course.surface_at(half - 1.0), Some(RoadSurface::Gravel));
        assert_eq!(course.surface_at(half + 1.0), Some(RoadSurface::OffRoad));
        assert_eq!(course.surface_at(lap - 1.0), Some(RoadSurface::OffRoad));
    }

    #[test]
    fn reversed_trail_mirrors_surface_spans() {
        use pp_core::RoadSurface;

        let lap_m = tiny_trail_lap_m();
        let forward = Course::from_str(&tiny_trail_json(lap_m).to_string()).expect("trail");
        let lap = forward.length_m();
        let near_end = lap - 5.0;
        assert_eq!(forward.surface_at(near_end), Some(RoadSurface::OffRoad));

        let backward = forward.reversed();
        assert_eq!(backward.surface_at(5.0), Some(RoadSurface::OffRoad));
    }

    #[test]
    fn trail_crossing_wins_over_bed_surface() {
        use pp_core::RoadSurface;

        let lap_m = tiny_trail_lap_m();
        let mut json = tiny_trail_json(lap_m);
        json.as_object_mut().unwrap().insert(
            "crossings".to_owned(),
            serde_json::json!([{
                "start_m": lap_m / 2.0 + 2.0,
                "length_m": 6.0,
                "drop_m": 1.0,
                "surface": "wooden-boards"
            }]),
        );
        let course = Course::from_str(&json.to_string()).expect("trail");
        let sample = lap_m / 2.0 + 4.0;
        assert_eq!(course.surface_at(sample), Some(RoadSurface::WoodenBoards));
        assert_eq!(course.surface_at(sample - 3.0), Some(RoadSurface::OffRoad));
    }

    #[test]
    fn surface_span_validation_errors() {
        let lap = tiny_trail_lap_m();
        let half = lap / 2.0;

        let mut unknown_kind = tiny_loop_json();
        unknown_kind.as_object_mut().unwrap().insert(
            "kind".to_owned(),
            serde_json::Value::String("singletrack".to_owned()),
        );
        let err = Course::from_str(&unknown_kind.to_string()).unwrap_err();
        assert!(err.to_string().contains("kind"), "{err}");

        let mut trail_gap = tiny_trail_json(lap);
        trail_gap.as_object_mut().unwrap()["surfaces"] = serde_json::json!([
            {"start_m": 0.0, "length_m": half - 5.0, "surface": "gravel"},
            {"start_m": half + 5.0, "length_m": half - 5.0, "surface": "off-road"}
        ]);
        let err = Course::from_str(&trail_gap.to_string()).unwrap_err();
        assert!(err.to_string().contains("gap"), "{err}");

        let mut overlap = tiny_loop_json();
        overlap.as_object_mut().unwrap().insert(
            "surfaces".to_owned(),
            serde_json::json!([
                {"start_m": 10.0, "length_m": 20.0, "surface": "gravel"},
                {"start_m": 25.0, "length_m": 5.0, "surface": "off-road"}
            ]),
        );
        let err = Course::from_str(&overlap.to_string()).unwrap_err();
        assert!(err.to_string().contains("overlap"), "{err}");

        let mut smooth_trail = tiny_trail_json(lap);
        smooth_trail.as_object_mut().unwrap()["surfaces"] = serde_json::json!([
            {"start_m": 0.0, "length_m": lap, "surface": "smooth"}
        ]);
        let err = Course::from_str(&smooth_trail.to_string()).unwrap_err();
        assert!(err.to_string().contains("trail"), "{err}");

        let mut past_end = tiny_loop_json();
        past_end.as_object_mut().unwrap().insert(
            "surfaces".to_owned(),
            serde_json::json!([{
                "start_m": lap - 5.0,
                "length_m": 20.0,
                "surface": "gravel"
            }]),
        );
        let err = Course::from_str(&past_end.to_string()).unwrap_err();
        assert!(err.to_string().contains("past"), "{err}");
    }

    #[test]
    fn penguin_pass_crossing_surface_and_travel_start() {
        use pp_core::RoadSurface;

        let course = Course::penguin_pass();
        assert_eq!(course.crossings().len(), 4);
        let valley = course
            .crossings()
            .iter()
            .find(|crossing| crossing.length_m < 20.0)
            .expect("valley creek bridge");
        assert!((valley.start_m - 120.0).abs() < 1.0e-9);
        assert!((valley.length_m - 11.6).abs() < 1.0e-9);
        assert!((valley.drop_m - 2.15).abs() < 1.0e-9);
        assert_eq!(valley.surface, RoadSurface::WoodenBoards);
        assert_eq!(
            course.surface_at(valley.start_m + 1.0),
            Some(RoadSurface::WoodenBoards)
        );
        assert_eq!(course.surface_at(125.0), Some(RoadSurface::WoodenBoards));

        for viaduct in course
            .crossings()
            .iter()
            .filter(|crossing| crossing.length_m > 20.0)
        {
            assert!((viaduct.length_m - 44.0).abs() < 1.0e-9);
            assert!((viaduct.drop_m - 26.0).abs() < 1.0e-9);
            assert_eq!(viaduct.surface, RoadSurface::Smooth);
            let mid = viaduct.start_m + viaduct.length_m * 0.5;
            assert!(
                course.grade_pct_at(mid).abs() <= 3.5,
                "viaduct grade at {mid} m"
            );
        }

        let reversed = course.reversed();
        let travel_start = reversed.crossing_travel_start(valley);
        assert_eq!(
            reversed.surface_at(travel_start + 1.0),
            Some(RoadSurface::WoodenBoards)
        );
    }

    #[test]
    fn lonely_road_has_no_crossings() {
        assert!(Course::lonely_road().crossings().is_empty());
    }

    #[test]
    fn crossing_style_defaults_to_stone_arch() {
        let course = Course::from_str(&tiny_loop_json().to_string()).expect("loop");
        assert!(course.crossings().is_empty());
        for crossing in Course::penguin_pass().crossings() {
            assert_eq!(crossing.style, CrossingStyle::StoneArch);
        }
    }

    #[test]
    fn crossing_style_parses_from_json() {
        let mut base = tiny_loop_json();
        base.as_object_mut().unwrap().insert(
            "crossings".to_owned(),
            serde_json::json!([{
                "start_m": 10.0,
                "length_m": 5.0,
                "drop_m": 1.0,
                "surface": "wooden-boards",
                "style": "covered-wood"
            }]),
        );
        let course = Course::from_str(&base.to_string()).expect("crossing style");
        assert_eq!(course.crossings().len(), 1);
        assert_eq!(course.crossings()[0].style, CrossingStyle::CoveredWood);
    }

    #[test]
    fn road_furniture_parses_quay_and_lamps() {
        let lap = Course::from_str(&tiny_loop_json().to_string())
            .expect("loop")
            .length_m();
        let mut json = tiny_loop_json();
        json.as_object_mut().unwrap().insert(
            "zones".to_owned(),
            serde_json::json!([
                {
                    "id": "promenade",
                    "start_m": 0.0,
                    "end_m": lap / 2.0,
                    "furniture": "quay-wall"
                },
                {
                    "id": "old_town",
                    "start_m": lap / 2.0,
                    "end_m": lap,
                    "furniture": "town-lamps"
                }
            ]),
        );
        let course = Course::from_str(&json.to_string()).expect("furniture");
        assert_eq!(course.zones()[0].furniture, RoadFurniture::QuayWall);
        assert_eq!(course.zones()[1].furniture, RoadFurniture::TownLamps);
    }

    #[test]
    fn road_furniture_alpine_snow_fence_and_poles_round_trip() {
        for (furniture, variant) in [
            ("snow-fence", RoadFurniture::SnowFence),
            ("snow-poles", RoadFurniture::SnowPoles),
        ] {
            let zone: CourseZone = serde_json::from_value(serde_json::json!({
                "id": "high_alpine",
                "start_m": 0.0,
                "end_m": 500.0,
                "furniture": furniture,
            }))
            .unwrap_or_else(|_| panic!("deserialize {furniture}"));
            assert_eq!(zone.furniture, variant);
            let encoded = serde_json::to_string(&zone).expect("serialize zone");
            assert!(
                encoded.contains(furniture),
                "serialized zone should contain {furniture}: {encoded}"
            );
            let again: CourseZone =
                serde_json::from_str(&encoded).expect("round-trip deserialize zone");
            assert_eq!(again, zone);
        }
    }

    #[test]
    fn rivers_parse_validate_and_query() {
        let mut json = tiny_loop_json();
        json.as_object_mut().unwrap().insert(
            "rivers".to_owned(),
            serde_json::json!([{
                "id": "millbrook",
                "width_m": 12.0,
                "depth_m": 2.5,
                "points": [
                    {"x": 0.0, "z": 0.0, "water_y": 10.0},
                    {"x": 100.0, "z": 0.0, "water_y": 10.0},
                    {"x": 100.0, "z": 50.0, "water_y": 11.0}
                ]
            }]),
        );
        let course = Course::from_str(&json.to_string()).expect("rivers");
        assert_eq!(course.rivers().len(), 1);
        let river = &course.rivers()[0];
        assert_eq!(river.id, "millbrook");
        let sample = river.closest_sample(50.0, 5.0).expect("on segment");
        assert!((sample.lateral_distance_m - 5.0).abs() < 1.0e-4);
        assert!((sample.signed_offset_m - 5.0).abs() < 1.0e-4);
        assert!((sample.water_y - 10.0).abs() < 1.0e-4);
        assert!((sample.flow_tangent_xz.0 - 1.0).abs() < 1.0e-4);

        let mut empty_id = json.clone();
        empty_id["rivers"][0]["id"] = serde_json::json!("  ");
        assert!(Course::from_str(&empty_id.to_string()).is_err());

        let mut one_point = json.clone();
        one_point["rivers"][0]["points"] =
            serde_json::json!([{"x": 0.0, "z": 0.0, "water_y": 1.0}]);
        assert!(Course::from_str(&one_point.to_string()).is_err());
    }

    #[test]
    fn reversed_preserves_rivers() {
        let mut json = tiny_loop_json();
        json.as_object_mut().unwrap().insert(
            "rivers".to_owned(),
            serde_json::json!([{
                "id": "brook",
                "width_m": 8.0,
                "depth_m": 1.5,
                "points": [
                    {"x": -10.0, "z": 0.0, "water_y": 5.0},
                    {"x": 10.0, "z": 0.0, "water_y": 5.0}
                ]
            }]),
        );
        let forward = Course::from_str(&json.to_string()).expect("rivers");
        let reversed = forward.reversed();
        assert_eq!(forward.rivers(), reversed.rivers());
    }

    #[test]
    fn water_table_y_round_trips_and_survives_reverse() {
        let base = Course::from_str(&tiny_loop_json().to_string()).expect("base");
        assert_eq!(base.water_table_y(), None);

        let mut json = tiny_loop_json();
        json.as_object_mut()
            .unwrap()
            .insert("water_table_y".to_owned(), serde_json::json!(-2.4));
        let serialized = serde_json::to_string(&json).expect("serialize");
        let forward = Course::from_str(&serialized).expect("water table course");
        assert_eq!(forward.water_table_y(), Some(-2.4));
        let reversed = forward.reversed();
        assert_eq!(reversed.water_table_y(), Some(-2.4));
    }

    #[test]
    fn crossings_json_validation() {
        let mut base = tiny_loop_json();
        base.as_object_mut().unwrap().insert(
            "crossings".to_owned(),
            serde_json::json!([{
                "start_m": 10.0,
                "length_m": 5.0,
                "drop_m": 1.0,
                "surface": "not-a-surface"
            }]),
        );
        assert!(Course::from_str(&base.to_string()).is_err());

        let lap = Course::from_str(&tiny_loop_json().to_string())
            .expect("tiny loop")
            .length_m();
        let mut overlap = tiny_loop_json();
        overlap.as_object_mut().unwrap().insert(
            "crossings".to_owned(),
            serde_json::json!([
                {"start_m": 10.0, "length_m": 20.0, "drop_m": 1.0, "surface": "wooden-boards"},
                {"start_m": 25.0, "length_m": 5.0, "drop_m": 1.0, "surface": "wooden-boards"}
            ]),
        );
        assert!(Course::from_str(&overlap.to_string()).is_err());

        let mut past_end = tiny_loop_json();
        past_end.as_object_mut().unwrap().insert(
            "crossings".to_owned(),
            serde_json::json!([{
                "start_m": lap - 5.0,
                "length_m": 20.0,
                "drop_m": 1.0,
                "surface": "wooden-boards"
            }]),
        );
        assert!(Course::from_str(&past_end.to_string()).is_err());

        assert!(Course::from_str(&tiny_loop_json().to_string()).is_ok());
    }

    #[test]
    fn authored_course_logic_defaults_when_omitted() {
        let course = Course::from_str(&tiny_loop_json().to_string()).expect("tiny loop");
        assert_eq!(course.horizon_bearing_rad(), None);
        assert_eq!(course.meta().horizon_bearing_rad, None);
        assert!(course.zones().is_empty());
        assert!(course.zone_at(10.0).is_none());
        assert!(course.landmarks().is_empty());
        assert!(course.landmarks_in_travel_order().is_empty());
        assert!(course.named_segments().is_empty());
    }

    #[test]
    fn authored_zones_landmarks_segments_and_horizon_parse_and_reverse() {
        let mut doc = tiny_loop_json();
        let lap = Course::from_str(&doc.to_string())
            .expect("measure")
            .length_m();
        let obj = doc.as_object_mut().unwrap();
        obj.insert("horizon_bearing_rad".to_owned(), serde_json::json!(1.25));
        obj.insert(
            "zones".to_owned(),
            serde_json::json!([
                {
                    "id": "balcony",
                    "start_m": 100.0,
                    "end_m": 200.0,
                    "enclosure": "open-right",
                    "cut_side": "left",
                    "scatter_density": 0.4,
                    "crowds": "high",
                    "furniture": "parapet"
                },
                {
                    "id": "village",
                    "start_m": 0.0,
                    "end_m": 80.0
                }
            ]),
        );
        obj.insert(
            "landmarks".to_owned(),
            serde_json::json!([
                {
                    "id": "hut",
                    "distance_m": 180.0,
                    "side": "left",
                    "road_m": 30.0,
                    "footprint_m": 18.0,
                    "parallel_to_road": true
                },
                {
                    "id": "village",
                    "distance_m": 20.0
                }
            ]),
        );
        obj.insert(
            "named_segments".to_owned(),
            serde_json::json!([
                {
                    "id": "col_du_pingouin",
                    "name": "Col du Pingouin",
                    "kind": "climb",
                    "start_m": 50.0,
                    "end_m": 210.0,
                    "category": "Cat 2"
                },
                {
                    "id": "village_sprint",
                    "name": "Village Sprint",
                    "kind": "sprint",
                    "start_m": 0.0,
                    "end_m": 45.0
                }
            ]),
        );

        let course = Course::from_str(&doc.to_string()).expect("authored course");
        assert_eq!(course.horizon_bearing_rad(), Some(1.25));

        // Zones sorted by start_m, defaults filled on minimal entry.
        assert_eq!(course.zones().len(), 2);
        let z0 = &course.zones()[0];
        assert_eq!(z0.id, "village");
        assert_eq!(z0.enclosure, ZoneEnclosure::Open);
        assert_eq!(z0.cut_side, CutSide::None);
        assert_eq!(z0.scatter_density, 1.0);
        assert_eq!(z0.crowds, CrowdDensity::Normal);
        assert_eq!(z0.furniture, RoadFurniture::None);

        let z1 = &course.zones()[1];
        assert_eq!(z1.id, "balcony");
        assert_eq!(z1.enclosure, ZoneEnclosure::OpenRight);
        assert_eq!(z1.cut_side, CutSide::Left);
        assert!((z1.scatter_density - 0.4).abs() < 1e-6);
        assert_eq!(z1.crowds, CrowdDensity::High);
        assert_eq!(z1.furniture, RoadFurniture::Parapet);

        assert_eq!(course.zone_at(10.0).unwrap().id, "village");
        assert!(course.zone_at(90.0).is_none());
        let hit = course.zone_at(150.0).unwrap();
        assert_eq!(hit.id, "balcony");
        assert_eq!(hit.cut_side, CutSide::Left);
        assert_eq!(hit.enclosure, ZoneEnclosure::OpenRight);

        // Landmarks sorted by distance_m with defaults filled.
        assert_eq!(course.landmarks().len(), 2);
        assert_eq!(course.landmarks()[0].id, "village");
        assert_eq!(course.landmarks()[0].side, LandmarkSide::Right);
        assert_eq!(course.landmarks()[0].road_m, 24.0);
        assert_eq!(course.landmarks()[0].footprint_m, 14.0);
        assert!(!course.landmarks()[0].parallel_to_road);
        assert_eq!(course.landmarks()[1].id, "hut");
        assert_eq!(course.landmarks()[1].side, LandmarkSide::Left);
        assert!(course.landmarks()[1].parallel_to_road);

        // Named segments parsed.
        assert_eq!(course.named_segments().len(), 2);
        assert_eq!(course.named_segments()[0].kind, NamedSegmentKind::Climb);
        assert_eq!(
            course.named_segments()[0].category.as_deref(),
            Some("Cat 2")
        );
        assert_eq!(course.named_segments()[1].kind, NamedSegmentKind::Sprint);
        assert_eq!(course.named_segments()[1].category, None);

        // Reversed course mirrors distances and flips Left <-> Right.
        let rev = course.reversed();
        let rev_balcony_mid = lap - 150.0;
        let rev_hit = rev.zone_at(rev_balcony_mid).expect("reversed balcony");
        assert_eq!(rev_hit.id, "balcony");
        assert_eq!(rev_hit.cut_side, CutSide::Right);
        assert_eq!(rev_hit.enclosure, ZoneEnclosure::OpenLeft);
        assert!((rev_hit.start_m - (lap - 200.0)).abs() < 1e-6);
        assert!((rev_hit.end_m - (lap - 100.0)).abs() < 1e-6);
        assert!(rev.zone_at(lap - 90.0).is_none());

        let rev_lms = rev.landmarks_in_travel_order();
        assert_eq!(rev_lms.len(), 2);
        assert_eq!(rev_lms[0].id, "hut");
        assert!((rev_lms[0].distance_m - (lap - 180.0)).abs() < 1e-6);
        assert_eq!(rev_lms[0].side, LandmarkSide::Right);
        assert_eq!(rev_lms[1].id, "village");
        assert!((rev_lms[1].distance_m - (lap - 20.0)).abs() < 1e-6);
        assert_eq!(rev_lms[1].side, LandmarkSide::Left);
    }

    #[test]
    fn authored_course_logic_validation_errors() {
        let lap = Course::from_str(&tiny_loop_json().to_string())
            .expect("measure")
            .length_m();

        // Non-finite horizon_bearing_rad (overflows f32 to inf).
        let mut bad_horizon = tiny_loop_json();
        bad_horizon
            .as_object_mut()
            .unwrap()
            .insert("horizon_bearing_rad".to_owned(), serde_json::json!(1.0e50));
        assert!(Course::from_str(&bad_horizon.to_string()).is_err());

        // Overlapping zones.
        let mut overlap = tiny_loop_json();
        overlap.as_object_mut().unwrap().insert(
            "zones".to_owned(),
            serde_json::json!([
                {"id": "a", "start_m": 10.0, "end_m": 60.0},
                {"id": "b", "start_m": 50.0, "end_m": 90.0}
            ]),
        );
        let err = Course::from_str(&overlap.to_string()).unwrap_err();
        assert!(err.to_string().contains("overlaps"), "{err}");

        // Out-of-range scatter_density.
        let mut bad_density = tiny_loop_json();
        bad_density.as_object_mut().unwrap().insert(
            "zones".to_owned(),
            serde_json::json!([
                {"id": "a", "start_m": 10.0, "end_m": 60.0, "scatter_density": 3.5}
            ]),
        );
        let err = Course::from_str(&bad_density.to_string()).unwrap_err();
        assert!(err.to_string().contains("scatter_density"), "{err}");

        // Empty zone id.
        let mut empty_zone_id = tiny_loop_json();
        empty_zone_id.as_object_mut().unwrap().insert(
            "zones".to_owned(),
            serde_json::json!([{"id": "  ", "start_m": 0.0, "end_m": 20.0}]),
        );
        assert!(Course::from_str(&empty_zone_id.to_string()).is_err());

        // Landmark past end of lap.
        let mut bad_lm = tiny_loop_json();
        bad_lm.as_object_mut().unwrap().insert(
            "landmarks".to_owned(),
            serde_json::json!([{"id": "hut", "distance_m": lap + 5.0}]),
        );
        assert!(Course::from_str(&bad_lm.to_string()).is_err());

        // Landmark road_m out of range.
        let mut bad_lm_road = tiny_loop_json();
        bad_lm_road.as_object_mut().unwrap().insert(
            "landmarks".to_owned(),
            serde_json::json!([{"id": "hut", "distance_m": 20.0, "road_m": 200.0}]),
        );
        assert!(Course::from_str(&bad_lm_road.to_string()).is_err());

        // Landmark footprint_m out of range.
        let mut bad_lm_fp = tiny_loop_json();
        bad_lm_fp.as_object_mut().unwrap().insert(
            "landmarks".to_owned(),
            serde_json::json!([{"id": "hut", "distance_m": 20.0, "footprint_m": 0.5}]),
        );
        assert!(Course::from_str(&bad_lm_fp.to_string()).is_err());

        // Named segment with start == end.
        let mut bad_seg = tiny_loop_json();
        bad_seg.as_object_mut().unwrap().insert(
            "named_segments".to_owned(),
            serde_json::json!([{
                "id": "s1",
                "name": "Zero",
                "kind": "sprint",
                "start_m": 50.0,
                "end_m": 50.0
            }]),
        );
        assert!(Course::from_str(&bad_seg.to_string()).is_err());

        // Named segment past lap length.
        let mut past_seg = tiny_loop_json();
        past_seg.as_object_mut().unwrap().insert(
            "named_segments".to_owned(),
            serde_json::json!([{
                "id": "s1",
                "name": "Far",
                "kind": "climb",
                "start_m": 10.0,
                "end_m": lap + 10.0
            }]),
        );
        assert!(Course::from_str(&past_seg.to_string()).is_err());
    }

    #[test]
    fn galleries_parse_wrap_reverse_and_keep_v1_compat() {
        // Without "galleries" field: backwards-compatible empty slice.
        let plain = Course::from_str(&tiny_loop_json().to_string()).expect("plain loop");
        assert!(plain.galleries().is_empty());
        assert!(plain.gallery_at(25.0).is_none());

        let lap = plain.length_m();

        // Valid galleries (unsorted input gets sorted ascending by start_m; default open_side = Right).
        let mut with_galleries = tiny_loop_json();
        with_galleries.as_object_mut().unwrap().insert(
            "galleries".to_owned(),
            serde_json::json!([
                {
                    "start_m": 120.0,
                    "length_m": 30.0,
                    "kind": "rock-tunnel",
                    "open_side": "left"
                },
                {
                    "start_m": 20.0,
                    "length_m": 40.0,
                    "kind": "avalanche-gallery"
                }
            ]),
        );
        let course = Course::from_str(&with_galleries.to_string()).expect("galleries parse");
        assert_eq!(course.galleries().len(), 2);
        assert_eq!(course.galleries()[0].kind, GalleryKind::AvalancheGallery);
        assert_eq!(course.galleries()[0].open_side, LandmarkSide::Right);
        assert!((course.galleries()[0].start_m - 20.0).abs() < 1e-9);
        assert_eq!(course.galleries()[1].kind, GalleryKind::RockTunnel);
        assert_eq!(course.galleries()[1].open_side, LandmarkSide::Left);

        // gallery_at covers inclusive [start_m, start_m + length_m] and wraps on closed loops.
        assert!(course.gallery_at(19.9).is_none());
        assert_eq!(
            course.gallery_at(20.0).map(|g| g.kind),
            Some(GalleryKind::AvalancheGallery)
        );
        assert_eq!(
            course.gallery_at(60.0).map(|g| g.kind),
            Some(GalleryKind::AvalancheGallery)
        );
        assert_eq!(
            course.gallery_at(20.0 + lap).map(|g| g.kind),
            Some(GalleryKind::AvalancheGallery)
        );
        assert_eq!(
            course.gallery_at(135.0 - lap).map(|g| g.kind),
            Some(GalleryKind::RockTunnel)
        );
        assert!(course.gallery_at(f64::NAN).is_none());

        // Reversed course mirrors start_m, flips Left <-> Right, and sorts ascending.
        let rev = course.reversed();
        assert_eq!(rev.galleries().len(), 2);
        assert_eq!(rev.galleries()[0].kind, GalleryKind::RockTunnel);
        assert_eq!(rev.galleries()[0].open_side, LandmarkSide::Right);
        assert!((rev.galleries()[0].start_m - (lap - 150.0)).abs() < 1e-9);
        assert_eq!(rev.galleries()[1].kind, GalleryKind::AvalancheGallery);
        assert_eq!(rev.galleries()[1].open_side, LandmarkSide::Left);
        assert!((rev.galleries()[1].start_m - (lap - 60.0)).abs() < 1e-9);
        assert_eq!(
            rev.gallery_at(lap - 40.0).map(|g| g.open_side),
            Some(LandmarkSide::Left)
        );

        // Double reversal restores forward galleries identically.
        let back = rev.reversed();
        assert_eq!(back.galleries().len(), 2);
        assert_eq!(back.galleries()[0].kind, GalleryKind::AvalancheGallery);
        assert_eq!(back.galleries()[0].open_side, LandmarkSide::Right);
        assert!((back.galleries()[0].start_m - 20.0).abs() < 1e-9);
        assert_eq!(back.galleries()[1].kind, GalleryKind::RockTunnel);
        assert_eq!(back.galleries()[1].open_side, LandmarkSide::Left);
        assert!((back.galleries()[1].start_m - 120.0).abs() < 1e-9);

        // Validation errors: length_m < 8.0, negative start_m, past lap, overlapping.
        let mut short_gal = tiny_loop_json();
        short_gal.as_object_mut().unwrap().insert(
            "galleries".to_owned(),
            serde_json::json!([{"start_m": 10.0, "length_m": 6.0, "kind": "rock-tunnel"}]),
        );
        assert!(Course::from_str(&short_gal.to_string()).is_err());

        let mut neg_gal = tiny_loop_json();
        neg_gal.as_object_mut().unwrap().insert(
            "galleries".to_owned(),
            serde_json::json!([{"start_m": -5.0, "length_m": 20.0, "kind": "rock-tunnel"}]),
        );
        assert!(Course::from_str(&neg_gal.to_string()).is_err());

        let mut past_gal = tiny_loop_json();
        past_gal.as_object_mut().unwrap().insert(
            "galleries".to_owned(),
            serde_json::json!([{"start_m": lap - 10.0, "length_m": 20.0, "kind": "rock-tunnel"}]),
        );
        assert!(Course::from_str(&past_gal.to_string()).is_err());

        let mut overlap_gal = tiny_loop_json();
        overlap_gal.as_object_mut().unwrap().insert(
            "galleries".to_owned(),
            serde_json::json!([
                {"start_m": 10.0, "length_m": 30.0, "kind": "avalanche-gallery"},
                {"start_m": 35.0, "length_m": 20.0, "kind": "rock-tunnel"}
            ]),
        );
        assert!(Course::from_str(&overlap_gal.to_string()).is_err());
    }

    #[test]
    fn branch_roads_parse_defaults_compat_reverse_and_validate() {
        use pp_core::RoadSurface;

        let plain = Course::from_str(&tiny_loop_json().to_string()).expect("plain loop");
        assert!(plain.branch_roads().is_empty());

        let lap = plain.length_m();

        let mut with_branches = tiny_loop_json();
        with_branches.as_object_mut().unwrap().insert(
            "branch_roads".to_owned(),
            serde_json::json!([
                {
                    "at_m": 120.0,
                    "side": "left",
                    "angle_deg": 55.0,
                    "grade_pct": 4.0,
                    "surface": "gravel",
                    "closed_gate": true,
                    "label": " Col du Neige "
                },
                {
                    "at_m": 30.0,
                    "side": "right"
                }
            ]),
        );
        let course = Course::from_str(&with_branches.to_string()).expect("branch roads parse");
        assert_eq!(course.branch_roads().len(), 2);

        let minimal = &course.branch_roads()[0];
        assert!((minimal.at_m - 30.0).abs() < 1e-9);
        assert_eq!(minimal.side, LandmarkSide::Right);
        assert!((minimal.angle_deg - 65.0).abs() < 1e-6);
        assert!((minimal.length_m - 70.0).abs() < 1e-6);
        assert!((minimal.width_m - 5.8).abs() < 1e-6);
        assert_eq!(minimal.surface, RoadSurface::Smooth);
        assert!((minimal.grade_pct).abs() < 1e-6);
        assert!(!minimal.closed_gate);
        assert_eq!(minimal.label, None);

        let full = &course.branch_roads()[1];
        assert!((full.at_m - 120.0).abs() < 1e-9);
        assert_eq!(full.side, LandmarkSide::Left);
        assert!((full.angle_deg - 55.0).abs() < 1e-6);
        assert_eq!(full.surface, RoadSurface::Gravel);
        assert!((full.grade_pct - 4.0).abs() < 1e-6);
        assert!(full.closed_gate);
        assert_eq!(full.label.as_deref(), Some("Col du Neige"));

        let rev = course.reversed();
        assert_eq!(rev.branch_roads().len(), 2);
        assert!((rev.branch_roads()[0].at_m - (lap - 120.0)).abs() < 1e-9);
        assert_eq!(rev.branch_roads()[0].side, LandmarkSide::Right);
        assert!((rev.branch_roads()[0].angle_deg - 125.0).abs() < 1e-6);
        assert_eq!(rev.branch_roads()[0].surface, RoadSurface::Gravel);
        assert!(rev.branch_roads()[0].closed_gate);
        assert_eq!(rev.branch_roads()[0].label.as_deref(), Some("Col du Neige"));
        assert!((rev.branch_roads()[1].at_m - (lap - 30.0)).abs() < 1e-9);
        assert_eq!(rev.branch_roads()[1].side, LandmarkSide::Left);
        assert!((rev.branch_roads()[1].angle_deg - 115.0).abs() < 1e-6);

        let back = rev.reversed();
        assert_eq!(back.branch_roads(), course.branch_roads());

        let err_cases: &[(&str, serde_json::Value)] = &[
            (
                "at_m past lap",
                serde_json::json!([{"at_m": lap, "side": "left"}]),
            ),
            (
                "negative at_m",
                serde_json::json!([{"at_m": -1.0, "side": "left"}]),
            ),
            (
                "vista side",
                serde_json::json!([{"at_m": 20.0, "side": "vista"}]),
            ),
            (
                "span side",
                serde_json::json!([{"at_m": 20.0, "side": "span"}]),
            ),
            (
                "angle_deg low",
                serde_json::json!([{"at_m": 20.0, "side": "left", "angle_deg": 19.0}]),
            ),
            (
                "angle_deg high",
                serde_json::json!([{"at_m": 20.0, "side": "left", "angle_deg": 160.1}]),
            ),
            (
                "length_m low",
                serde_json::json!([{"at_m": 20.0, "side": "left", "length_m": 14.0}]),
            ),
            (
                "width_m high",
                serde_json::json!([{"at_m": 20.0, "side": "left", "width_m": 9.5}]),
            ),
            (
                "grade_pct high",
                serde_json::json!([{"at_m": 20.0, "side": "left", "grade_pct": 19.0}]),
            ),
            (
                "empty label",
                serde_json::json!([{"at_m": 20.0, "side": "left", "label": "   "}]),
            ),
        ];
        for (name, branches) in err_cases {
            let mut doc = tiny_loop_json();
            doc.as_object_mut()
                .unwrap()
                .insert("branch_roads".to_owned(), branches.clone());
            assert!(
                Course::from_str(&doc.to_string()).is_err(),
                "expected err for {name}"
            );
        }
    }

    #[test]
    fn signed_curvature_sign_convention_matches_right_handed_world() {
        // Open S-curve: straight -> right arc (R=100 m) -> straight -> left arc (R=80 m).
        // Heading starts along -Z (-PI/2) so rider's right is +X (flat_right(0, 0, -1) = (+1, 0, 0)).
        let r_right = 100.0;
        let r_left = 80.0;
        let arc_right = r_right * std::f64::consts::FRAC_PI_2;
        let arc_left = r_left * std::f64::consts::FRAC_PI_2;
        let total = 50.0 + arc_right + 50.0 + arc_left;
        let doc = serde_json::json!({
            "name": "S-Bend",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": -std::f64::consts::FRAC_PI_2},
            "segments": [
                {"type": "line", "length_m": 50.0},
                {"type": "arc", "radius_m": r_right, "angle_rad": std::f64::consts::FRAC_PI_2},
                {"type": "line", "length_m": 50.0},
                {"type": "arc", "radius_m": r_left, "angle_rad": -std::f64::consts::FRAC_PI_2}
            ],
            "grade": [{"type": "hold", "length_m": total, "grade_pct": 0.0}]
        });
        let course = Course::from_str(&doc.to_string()).expect("s-bend");

        // Straight segment has zero curvature.
        assert!(course.signed_curvature_at(25.0).abs() < 1e-6);

        // First arc turns from -Z toward +X (rider's right, +side): curvature must be +1 / 100.
        let t_entry = course.tangent_at(50.0);
        let t_mid = course.tangent_at(50.0 + arc_right * 0.5);
        let flat_right_entry = [-t_entry[2], 0.0, t_entry[0]];
        let dot_right = flat_right_entry[0] * t_mid[0] + flat_right_entry[2] * t_mid[2];
        assert!(dot_right > 0.5, "first arc must turn toward rider's right");
        let k_right = course.signed_curvature_at(50.0 + arc_right * 0.5);
        assert!(
            (k_right - (1.0 / r_right as f32)).abs() < 1e-4,
            "expected +{}, got {k_right}",
            1.0 / r_right
        );

        // Second arc turns toward rider's left (-side): curvature must be -1 / 80.
        let k_left = course.signed_curvature_at(50.0 + arc_right + 50.0 + arc_left * 0.5);
        assert!(
            (k_left - (-1.0 / r_left as f32)).abs() < 1e-4,
            "expected -{}, got {k_left}",
            1.0 / r_left
        );

        // Reversing flips the sign of curvature at the mirrored position.
        let rev = course.reversed();
        let mirrored_first_mid = course.length_m() - (50.0 + arc_right * 0.5);
        let k_rev = rev.signed_curvature_at(mirrored_first_mid);
        assert!(
            (k_rev + k_right).abs() < 1e-4,
            "reversed curvature {k_rev} should negate forward {k_right}"
        );

        // Non-finite distances return 0.0.
        assert_eq!(course.signed_curvature_at(f64::NAN), 0.0);
    }
}
