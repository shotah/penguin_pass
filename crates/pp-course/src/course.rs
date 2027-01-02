//! Road centerline for closed loops and finite open courses.
//!
//! A course is a horizontal path of straight segments and circular arcs.
//! When the route stores a `[x, y, z]` centreline, elevation and grade are
//! read from those points. Legacy files may still carry a grade profile.
//! Sampling takes 3D arc length. Built-in loops are embedded from
//! `godot/routes/<id>/route.json`.

use std::fmt;

use glam::DVec3;
use pp_core::RoadSurface;
use serde::{Deserialize, Serialize};

use crate::parse::{GradeSpan, Placed, SegKind, horizontal_len};

/// Optional catalog placement carried in route JSON.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct CatalogMeta {
    /// When `Some`, overrides the default of `false`.
    pub builtin: Option<bool>,
    /// When `Some`, sets catalog order. Omitted routes return `None` so the picker can append.
    pub order: Option<i32>,
}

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
    /// Whether fish and powerups apply on this course (default `true`).
    pub arcade: bool,
    /// Optional horizon peak bearing in radians from +X toward +Z.
    pub horizon_bearing_rad: Option<f32>,
    /// Optional asphalt wear / sun-baking override (`1..=10`), overriding the theme's `road_wear`.
    pub road_wear: Option<u8>,
    /// Optional catalog placement. Omitted JSON fields stay `None` until a resolver runs.
    pub catalog: CatalogMeta,
    /// Optional records key. `None` means the resolver supplies the default for the route id.
    pub records_key: Option<String>,
    /// Optional arcade badge course id. `None` means the resolver supplies the default.
    pub badge_id: Option<String>,
    /// Optional fish and power-up layout seed. `None` means the resolver supplies the default.
    pub layout_seed: Option<u64>,
}

impl Default for CourseMeta {
    fn default() -> Self {
        Self {
            theme: "alpine".to_owned(),
            mood: "energetic".to_owned(),
            description: String::new(),
            bots: true,
            arcade: true,
            horizon_bearing_rad: None,
            road_wear: None,
            catalog: CatalogMeta::default(),
            records_key: None,
            badge_id: None,
            layout_seed: None,
        }
    }
}

fn fnv1a(text: &str) -> u64 {
    let mut hash = 0xcbf29ce484222325_u64;
    for byte in text.bytes() {
        hash ^= u64::from(byte);
        hash = hash.wrapping_mul(0x100000001b3);
    }
    hash
}

/// Records key for `route_id`. Explicit JSON wins; otherwise `route:{id}`.
/// Reverse appends `:rev`.
#[must_use]
pub fn records_key_for(route_id: &str, meta: &CourseMeta, reversed: bool) -> String {
    let key = if let Some(explicit) = meta.records_key.as_deref() {
        explicit.to_owned()
    } else {
        format!("route:{route_id}")
    };
    if reversed { format!("{key}:rev") } else { key }
}

/// Arcade badge course id for `route_id`. Explicit JSON wins; otherwise the
/// route id.
#[must_use]
pub fn badge_id_for(route_id: &str, meta: &CourseMeta) -> String {
    if let Some(explicit) = meta.badge_id.as_deref() {
        explicit.to_owned()
    } else {
        route_id.to_owned()
    }
}

/// Layout seed for `route_id`. Explicit JSON wins; otherwise FNV-1a of the
/// route id.
#[must_use]
pub fn layout_seed_for(route_id: &str, meta: &CourseMeta) -> u64 {
    if let Some(explicit) = meta.layout_seed {
        explicit
    } else {
        fnv1a(route_id)
    }
}

/// Whether `route_id` is a built-in catalog row. Explicit JSON wins; otherwise
/// false.
#[must_use]
pub fn catalog_builtin_for(_route_id: &str, meta: &CourseMeta) -> bool {
    meta.catalog.builtin.unwrap_or(false)
}

/// Catalog order for `route_id`. Explicit JSON wins; otherwise `None` so the
/// picker can append.
#[must_use]
pub fn catalog_order_for(_route_id: &str, meta: &CourseMeta) -> Option<i32> {
    meta.catalog.order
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
    /// Optional broad valley-wall carving width beyond each bank edge, metres;
    /// `0.0` uses the default narrow bank cut.
    #[serde(default)]
    pub valley_width_m: f32,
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
    /// Granite coping with pass-safety bollards along the open valley edge.
    PassBollards,
    /// Forged-iron and larch timber guardrail along the open valley edge.
    TimberRail,
    /// Kit-authored town street: no automatic zone furniture, posts, guardrails, crowds, or scatter near the road.
    PavedStreet,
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
    /// Optional ride-music palette override for this zone.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub music: Option<String>,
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

/// Biome-matched roadside signboard material variant.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum SignStyle {
    /// Weathered timber welcome board.
    Wood,
    /// Lashed bamboo plaque.
    Bamboo,
    /// Chiselled stone stele.
    Rock,
    /// Driftwood coastal plank.
    Coast,
    /// Directional arrow wayfinder post.
    Wayfinder,
}

impl SignStyle {
    /// Parse a style slug from route JSON or theme defaults.
    #[must_use]
    pub fn from_str_opt(s: &str) -> Option<Self> {
        match s.trim() {
            "wood" => Some(Self::Wood),
            "bamboo" => Some(Self::Bamboo),
            "rock" => Some(Self::Rock),
            "coast" => Some(Self::Coast),
            "wayfinder" => Some(Self::Wayfinder),
            _ => None,
        }
    }

    /// Kebab-case slug for manifests and theme JSON.
    #[must_use]
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Wood => "wood",
            Self::Bamboo => "bamboo",
            Self::Rock => "rock",
            Self::Coast => "coast",
            Self::Wayfinder => "wayfinder",
        }
    }
}

fn default_sign_yaw_deg() -> f32 {
    12.0
}

/// Course-authored roadside sign copy pinned to a centerline distance.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct RoadSign {
    /// Distance along the stored forward centerline in metres.
    pub distance_m: f64,
    /// Shoulder side in the forward direction of travel.
    #[serde(default)]
    pub side: LandmarkSide,
    /// Board material override; `None` inherits the course theme default.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub style: Option<SignStyle>,
    /// Primary rider-facing line.
    pub title: String,
    /// Optional second line.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub subtitle: Option<String>,
    /// Opposite-face primary line for reverse travel.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub back_title: Option<String>,
    /// Opposite-face second line.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub back_subtitle: Option<String>,
    /// Forward centerline target for a live distance countdown.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_distance_m: Option<f64>,
    /// Lateral offset from the road centerline in metres; spawner defaults when `None`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub road_m: Option<f32>,
    /// Inward toe-in toward the approaching rider in degrees.
    #[serde(default = "default_sign_yaw_deg")]
    pub yaw_deg: f32,
    /// When `true`, hide the sign on a reversed course.
    #[serde(default)]
    pub one_way: bool,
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
    /// Optional ride-music palette override for this segment.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub music: Option<String>,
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

/// One designed heightfield cliff face beside the carriageway.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct CourseCliff {
    /// Distance along the centerline where the face starts, metres.
    pub start_m: f64,
    /// Length along the road covered by the face, metres (`>= 8.0`).
    pub length_m: f64,
    /// Rider side of the steep face (`Left` or `Right`).
    pub side: LandmarkSide,
    /// Lateral distance where the face starts rising, metres (`> 5.2`).
    pub toe_m: f32,
    /// Lateral distance of the crest, metres (`> toe_m`).
    pub crest_m: f32,
    /// Crest height above road bed at full strength, metres (`> 0`).
    pub crest_height_m: f32,
    /// Maximum face slope as rise/run (`> 0`).
    pub slope_limit: f32,
    /// Back-bench length past the crest into the hill, metres (`> 0`).
    pub fade_m: f32,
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
    pub(crate) fn new(message: impl Into<String>) -> Self {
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
    pub(crate) name: String,
    pub(crate) meta: CourseMeta,
    /// When false the path has a start and end and does not wrap.
    pub(crate) closed: bool,
    /// Travel runs against the stored centerline when this is set.
    pub(crate) reversed: bool,
    pub(crate) length_m: f64,
    pub(crate) horizontal_m: f64,
    pub(crate) total_ascent_m: f32,
    pub(crate) placed: Vec<Placed>,
    pub(crate) grade: Vec<GradeSpan>,
    /// Authoritative `[x, y, z]` samples. Empty means elevation comes from `grade`.
    pub(crate) centerline: Option<std::sync::Arc<crate::centerline::Centerline>>,
    pub(crate) kind: CourseKind,
    pub(crate) surfaces: Vec<SurfaceSpan>,
    pub(crate) crossings: Vec<Crossing>,
    pub(crate) zones: Vec<CourseZone>,
    pub(crate) landmarks: Vec<PinnedLandmark>,
    pub(crate) signs: Vec<RoadSign>,
    pub(crate) named_segments: Vec<NamedSegment>,
    pub(crate) galleries: Vec<CourseGallery>,
    pub(crate) cliffs: Vec<CourseCliff>,
    pub(crate) branch_roads: Vec<BranchRoad>,
    pub(crate) rivers: Vec<CourseRiver>,
    pub(crate) water_table_y: Option<f32>,
    pub(crate) trough: Option<std::sync::Arc<crate::Trough>>,
    pub(crate) music_altitude: Vec<pp_theme::MusicAltitudeBand>,
    /// Horizontal distance at uniform 3D-distance samples.
    ///
    /// `s_h_at_s3d[i]` is the horizontal distance at 3D distance
    /// `i * length_m / (len - 1)`.
    pub(crate) s_h_at_s3d: Vec<f64>,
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
    /// Course name, as given in the description.
    ///
    /// Reversing the course does not change the name. Direction is
    /// [`Course::is_reversed`].
    #[must_use]
    pub fn name(&self) -> &str {
        &self.name
    }

    /// Metadata from the route JSON (theme, mood, picker copy, bots, arcade).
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

    /// Whether fish and powerups should run on this course.
    #[must_use]
    pub fn arcade(&self) -> bool {
        self.meta.arcade
    }

    /// Optional horizon peak bearing in radians from +X toward +Z.
    #[must_use]
    pub fn horizon_bearing_rad(&self) -> Option<f32> {
        self.meta.horizon_bearing_rad
    }

    /// Optional asphalt wear / sun-baking override (`1..=10`), overriding the theme default.
    #[must_use]
    pub fn road_wear(&self) -> Option<u8> {
        self.meta.road_wear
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
        if !course.cliffs.is_empty() {
            let total_length = course.length_m;
            for cliff in &mut course.cliffs {
                cliff.start_m =
                    (total_length - (cliff.start_m + cliff.length_m)).clamp(0.0, total_length);
                cliff.side = cliff.side.flipped();
            }
            course
                .cliffs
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

    /// Planform arc length in XZ along the stored forward path, in meters.
    ///
    /// Legacy JSON `grade` spans are measured along this distance.
    #[must_use]
    pub fn horizontal_length_m(&self) -> f64 {
        self.horizontal_m
    }

    /// East (`x`) and north (`z`) at horizontal distance `s_h` on the stored forward path.
    ///
    /// Non-finite `s_h` samples the start line. Closed courses wrap; open courses
    /// clamp into `[0, horizontal_length_m()]`.
    #[must_use]
    pub fn planform_xz_at_h(&self, s_h: f64) -> [f32; 2] {
        let s = if s_h.is_finite() {
            if self.closed {
                s_h.rem_euclid(self.horizontal_m)
            } else {
                s_h.clamp(0.0, self.horizontal_m)
            }
        } else {
            0.0
        };
        let (x, z, _) = self.pose_at(s);
        [x as f32, z as f32]
    }

    /// Horizontal planform distance corresponding to 3D travel distance `distance_m`.
    ///
    /// Uses the 3D↔horizontal table built from the stored centreline or legacy grade.
    #[must_use]
    pub fn horizontal_at_travel_distance_m(&self, distance_m: f64) -> f64 {
        self.s_h_at(self.forward_distance(distance_m))
    }

    /// 3D centerline travel distance at horizontal planform distance `horizontal_m`.
    ///
    /// Inverse of [`Course::horizontal_at_travel_distance_m`] along the stored
    /// grade-integrated arc-length table.
    #[must_use]
    pub fn travel_distance_at_horizontal_m(&self, horizontal_m: f64) -> f64 {
        self.s_3d_at_h(horizontal_m)
    }

    /// Centerline position at `distance_m`, in meters, as `[x, y, z]`.
    ///
    /// `y` is elevation. Non-finite distances sample the start line. On a
    /// reversed course this is the stored position at the mirrored distance.
    #[must_use]
    pub fn position_at(&self, distance_m: f64) -> [f32; 3] {
        if let Some(centerline) = &self.centerline {
            let p = centerline.position_at(self.stored_centerline_distance(distance_m));
            return [p[0] as f32, p[1] as f32, p[2] as f32];
        }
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
        let heading = if let Some(centerline) = &self.centerline {
            let d = self.stored_centerline_distance(distance_m);
            let eps = 0.5_f64.min(self.length_m * 0.25).max(0.05);
            let d0 = if self.closed {
                (d - eps).rem_euclid(self.length_m)
            } else {
                (d - eps).max(0.0)
            };
            let d1 = if self.closed {
                (d + eps).rem_euclid(self.length_m)
            } else {
                (d + eps).min(self.length_m)
            };
            let p0 = centerline.position_at(d0);
            let p1 = centerline.position_at(d1);
            (p1[2] - p0[2]).atan2(p1[0] - p0[0])
        } else {
            let s_h = self.s_h_at(self.forward_distance(distance_m));
            self.pose_at(s_h).2
        };
        let grade = if let Some(centerline) = &self.centerline {
            centerline.grade_pct_at(self.stored_centerline_distance(distance_m), self.closed)
                / 100.0
        } else {
            let s_h = self.s_h_at(self.forward_distance(distance_m));
            self.grade_at_h(s_h) / 100.0
        };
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
        if let Some(centerline) = &self.centerline {
            return centerline.elevation_at(self.stored_centerline_distance(distance_m)) as f32;
        }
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
        if let Some(centerline) = &self.centerline {
            let grade = centerline
                .grade_pct_at(self.stored_centerline_distance(distance_m), self.closed)
                as f32;
            return if self.reversed { -grade } else { grade };
        }
        let grade = self.grade_at_h(self.s_h_at(self.forward_distance(distance_m))) as f32;
        if self.reversed { -grade } else { grade }
    }

    /// Sample the current 3D road into `[x, y, z]` points for route JSON.
    #[must_use]
    pub fn sample_centerline_xyz(&self, step_m: f64) -> Vec<[f64; 3]> {
        let step = if step_m.is_finite() && step_m > 0.1 {
            step_m
        } else {
            crate::centerline::CENTERLINE_SAMPLE_STEP_M
        };
        let length = self.length_m();
        let mut points = Vec::new();
        let mut d = 0.0;
        while d < length - 1.0e-6 {
            let p = self.position_at(d);
            points.push([f64::from(p[0]), f64::from(p[1]), f64::from(p[2])]);
            d += step;
        }
        let end = self.position_at(if self.closed { 0.0 } else { length });
        if !self.closed {
            points.push([f64::from(end[0]), f64::from(end[1]), f64::from(end[2])]);
        }
        points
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

    /// Authored glacial trough landform, when the course carries one.
    #[must_use]
    pub fn trough(&self) -> Option<&crate::Trough> {
        self.trough.as_deref()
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

    /// Surface for a travel segment in the active direction, in 3D lap metres.
    ///
    /// Samples [`Self::surface_at`] at `to_m` when `from_m` and `to_m` are equal
    /// or invalid. Otherwise any crossing or bed span touched on
    /// [`from_m`, `to_m`] wins, with the same crossing-before-span rule as
    /// [`Self::surface_at`]. On a closed loop, `to_m < from_m` means the
    /// segment wrapped over the start line.
    #[must_use]
    pub fn surface_over_travel(&self, from_m: f64, to_m: f64) -> Option<RoadSurface> {
        if !from_m.is_finite() || !to_m.is_finite() || self.length_m <= 0.0 {
            return self.surface_at(to_m);
        }
        if (from_m - to_m).abs() < 1.0e-9 {
            return self.surface_at(to_m);
        }
        for (lo, hi) in self.travel_intervals(from_m, to_m) {
            for crossing in &self.crossings {
                let start = self.crossing_travel_start(crossing);
                let end = start + crossing.length_m;
                if lo < end && hi >= start {
                    return Some(crossing.surface);
                }
            }
            for span in &self.surfaces {
                let start = span.start_m;
                let end = start + span.length_m;
                if lo < end && hi >= start {
                    return Some(span.surface);
                }
            }
        }
        self.surface_at(to_m)
    }

    fn travel_intervals(&self, from_m: f64, to_m: f64) -> Vec<(f64, f64)> {
        if to_m >= from_m {
            return vec![(from_m, to_m)];
        }
        if self.closed {
            vec![(from_m, self.length_m), (0.0, to_m)]
        } else {
            vec![(from_m, to_m.max(0.0))]
        }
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
                        music: zone.music.clone(),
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

    /// Authored roadside signs on the stored forward centerline, ordered by `distance_m`.
    #[must_use]
    pub fn signs(&self) -> &[RoadSign] {
        &self.signs
    }

    /// Travel distance of `sign` in the current direction of travel.
    #[must_use]
    pub fn sign_distance(&self, sign: &RoadSign) -> f64 {
        if !self.reversed {
            sign.distance_m
        } else if self.closed {
            (self.length_m - sign.distance_m).rem_euclid(self.length_m)
        } else {
            (self.length_m - sign.distance_m).clamp(0.0, self.length_m)
        }
    }

    fn mirror_stored_distance(&self, distance_m: f64) -> f64 {
        if self.closed {
            (self.length_m - distance_m).rem_euclid(self.length_m)
        } else {
            (self.length_m - distance_m).clamp(0.0, self.length_m)
        }
    }

    /// Roadside signs ordered in the active direction of travel.
    #[must_use]
    pub fn signs_in_travel_order(&self) -> Vec<RoadSign> {
        if !self.reversed {
            let mut out = self.signs.clone();
            out.sort_by(|a, b| a.distance_m.total_cmp(&b.distance_m));
            return out;
        }
        let mut out = Vec::new();
        for sign in &self.signs {
            if sign.one_way {
                continue;
            }
            let had_target = sign.target_distance_m.is_some();
            if sign.back_title.is_none() && had_target {
                continue;
            }
            let mut mirrored = sign.clone();
            mirrored.distance_m = self.mirror_stored_distance(sign.distance_m);
            mirrored.side = sign.side.flipped();
            mirrored.target_distance_m = sign
                .target_distance_m
                .map(|target| self.mirror_stored_distance(target));
            if sign.back_title.is_some() {
                let title = sign.title.clone();
                let subtitle = sign.subtitle.clone();
                mirrored.title = sign.back_title.clone().unwrap_or_default();
                mirrored.subtitle = sign.back_subtitle.clone();
                mirrored.back_title = Some(title);
                mirrored.back_subtitle = subtitle;
                mirrored.target_distance_m = None;
            }
            out.push(mirrored);
        }
        out.sort_by(|a, b| a.distance_m.total_cmp(&b.distance_m));
        out
    }

    /// Authored timed climb and sprint segments on the stored forward centerline.
    #[must_use]
    pub fn named_segments(&self) -> &[NamedSegment] {
        &self.named_segments
    }

    /// Named climb or sprint segment with the given stable `id`.
    #[must_use]
    pub fn named_segment(&self, id: &str) -> Option<&NamedSegment> {
        self.named_segments.iter().find(|segment| segment.id == id)
    }

    /// Altitude windows that pick ride-music palette specs along the lap.
    #[must_use]
    pub fn music_altitude(&self) -> &[pp_theme::MusicAltitudeBand] {
        &self.music_altitude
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

    /// Designed cliff faces in the active direction of travel, ordered by `start_m`.
    ///
    /// [`Course::reversed`] mirrors each cliff's `start_m`, flips `left`/`right`
    /// on `side`, and sorts by `start_m` ascending.
    #[must_use]
    pub fn cliffs(&self) -> &[CourseCliff] {
        &self.cliffs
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

    /// True when overhead cover blocks rider-centred precipitation.
    ///
    /// Galleries and rock tunnels count as covered. Only [`CrossingStyle::CoveredWood`]
    /// counts among crossings; open trusses, stone arches, and viaducts do not.
    /// `distance_m` is centreline metres in the direction of travel, with the same
    /// wrap and clamp rules as [`Self::gallery_at`]. Non-finite distances are not covered.
    #[must_use]
    pub fn covered_at(&self, distance_m: f64) -> bool {
        if !distance_m.is_finite() || self.length_m <= 0.0 {
            return false;
        }
        if self.gallery_at(distance_m).is_some() {
            return true;
        }
        let along = if self.closed {
            distance_m.rem_euclid(self.length_m)
        } else {
            distance_m.clamp(0.0, self.length_m)
        };
        for crossing in &self.crossings {
            if crossing.style != CrossingStyle::CoveredWood {
                continue;
            }
            let start = self.crossing_travel_start(crossing);
            let end = start + crossing.length_m;
            if along >= start && along < end {
                return true;
            }
        }
        false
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
    fn stored_centerline_distance(&self, distance_m: f64) -> f64 {
        let d = self.forward_distance(distance_m);
        if !d.is_finite() || self.length_m <= 0.0 {
            return 0.0;
        }
        if self.closed {
            d.rem_euclid(self.length_m)
        } else {
            d.clamp(0.0, self.length_m)
        }
    }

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

    pub(crate) fn grade_at_h(&self, s_h: f64) -> f64 {
        if let Some(centerline) = &self.centerline {
            let d = centerline.distance_at_horizontal(s_h);
            return centerline.grade_pct_at(d, self.closed);
        }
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
        if let Some(centerline) = &self.centerline {
            let d = centerline.distance_at_horizontal(s_h);
            return centerline.elevation_at(d);
        }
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

/// Resolve the rider-facing title and subtitle for `sign` in active travel order.
///
/// Pass a sign from [`Course::signs_in_travel_order`]. When `target_distance_m` is
/// set, formats the live countdown; returns `None` when the target lies behind
/// the sign or is essentially zero distance ahead.
#[must_use]
pub fn resolve_sign_copy(sign: &RoadSign, course: &Course) -> Option<(String, Option<String>)> {
    let Some(target) = sign.target_distance_m else {
        return Some((sign.title.clone(), sign.subtitle.clone()));
    };
    if !target.is_finite() || !sign.distance_m.is_finite() {
        return None;
    }
    let length = course.length_m();
    let delta = if course.is_closed() {
        let d = (target - sign.distance_m).rem_euclid(length);
        if d < 1.0 {
            return None;
        }
        d
    } else if target <= sign.distance_m {
        return None;
    } else {
        target - sign.distance_m
    };
    let dist_str = format_sign_distance_m(delta);
    Some(assemble_sign_copy(
        &sign.title,
        sign.subtitle.as_deref(),
        &dist_str,
    ))
}

fn format_sign_distance_m(delta: f64) -> String {
    if delta < 1000.0 {
        let rounded = ((delta / 10.0).round() * 10.0).max(10.0);
        format!("{rounded:.0} M")
    } else {
        format!("{:.1} KM", delta / 1000.0)
    }
}

fn assemble_sign_copy(
    title: &str,
    subtitle: Option<&str>,
    dist_str: &str,
) -> (String, Option<String>) {
    match subtitle {
        None => (title.to_owned(), Some(dist_str.to_owned())),
        Some(sub) if sub.contains("{dist}") => {
            (title.to_owned(), Some(sub.replace("{dist}", dist_str)))
        }
        Some(sub) => (title.to_owned(), Some(format!("{dist_str} · {sub}"))),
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
        crate::parse::parse_course(data)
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

pub(crate) fn sample_line(x: f64, z: f64, heading: f64, distance: f64) -> (f64, f64, f64) {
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
pub(crate) fn sample_arc(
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

#[cfg(test)]
#[path = "course_tests.rs"]
mod tests;
