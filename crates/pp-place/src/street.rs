//! Road-following street kit op: frame, paving grid, props, and fans.

use std::collections::HashMap;
use std::fs;
use std::path::Path;
use std::sync::OnceLock;

use pp_course::Course;
use pp_ground::Field;
use serde::Deserialize;

use crate::landmark_layout::{
    WATER_TABLE_LANDMARK_DRY_MARGIN_M, is_below_water_table, landmark_prop_water_allowed,
};
use crate::landmarks::PlacedLandmark;
use crate::paving::{
    PavingSurfaces, StreetPavingBounds, StreetPavingGrid, StreetPavingResolvedBand,
    StreetPavingVertex,
};

/// Road deck clearance above centreline `y`, metres.
pub const STREET_DECK_LIFT_M: f32 = 0.08;
/// Minimum paved top above raw terrain, metres.
pub const STREET_GROUND_CLEARANCE_M: f32 = 0.05;
/// Carriageway half-width reference and inner-edge floor, metres.
pub const STREET_INNER_EDGE_M: f32 = 2.4;
/// Sample spacing along the band, metres.
pub const STREET_ALONG_SAMPLE_M: f64 = 1.5;
/// Maximum column spacing across a band, metres.
pub const STREET_CROSS_SAMPLE_M: f64 = 2.5;
/// Road clearance for street props, metres.
pub const STREET_PROP_CLEARANCE_M: f32 = 3.0;
/// Maximum outward push when clearance fails, metres.
pub const STREET_PROP_MAX_PUSH_M: f32 = 3.0;
/// Outward push step, metres.
pub const STREET_PROP_PUSH_STEP_M: f32 = 0.25;
/// Minimum fan offset from the centreline, metres.
pub const STREET_FAN_MIN_OUT_M: f32 = 3.6;
/// Tolerance for authored fan `out` at the 3.6 m minimum, metres.
pub const STREET_FAN_MIN_OUT_TOLERANCE_M: f32 = 0.05;
/// Maximum lift treated as flush with the carriageway deck seam.
pub const STREET_FLUSH_LIFT_MAX_M: f32 = 0.02;
/// Perimeter sample spacing for prop clearance, metres.
const PROP_PERIMETER_SAMPLE_M: f32 = 1.0;

/// Parsed `street` op body (`paving`, `props`, `fans`).
#[derive(Debug, Clone, PartialEq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StreetLayout {
    /// Paved bands that follow road curvature.
    #[serde(default)]
    pub paving: Vec<StreetPavingBand>,
    /// Buildings and street furniture in road coordinates.
    #[serde(default)]
    pub props: Vec<StreetProp>,
    /// Spectator `[along, out]` pairs.
    #[serde(default)]
    pub fans: Vec<[f32; 2]>,
}

/// One continuous paved band in road coordinates.
#[derive(Debug, Clone, PartialEq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StreetPavingBand {
    /// Start `along`, metres.
    pub from: f32,
    /// End `along`, metres.
    pub to: f32,
    /// Road-side edge `out` (clamped to at least [`STREET_INNER_EDGE_M`]).
    #[serde(default = "default_inner")]
    pub inner: f32,
    /// Far edge `out` at `from`.
    pub outer: f32,
    /// Far edge `out` at `to`.
    #[serde(default)]
    pub outer_end: Option<f32>,
    /// Metres at each end where the band narrows to zero width.
    #[serde(default)]
    pub taper: f32,
    /// Deck lift for the paved top.
    #[serde(default)]
    pub lift: f32,
    /// Deck lift at `to` when ramping (smoothstep from `lift`).
    #[serde(default)]
    pub lift_end: Option<f32>,
    /// Manifest texture id.
    #[serde(default = "default_surface")]
    pub surface: String,
    /// RGB multiplier.
    #[serde(default = "default_tint")]
    pub tint: [f32; 3],
}

fn default_inner() -> f32 {
    STREET_INNER_EDGE_M
}

fn default_surface() -> String {
    "road_cobble".to_owned()
}

fn default_tint() -> [f32; 3] {
    [1.0, 1.0, 1.0]
}

/// One manifest prop in road coordinates.
#[derive(Debug, Clone, PartialEq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StreetProp {
    /// Scene node name.
    pub name: String,
    /// Manifest mesh id.
    pub id: String,
    /// Position `along`, metres.
    pub along: f32,
    /// Position `out`, metres.
    pub out: f32,
    /// Rotation relative to facing the road, degrees.
    #[serde(default)]
    pub turn_deg: f32,
    /// Extra height above paving or terrain.
    #[serde(default)]
    pub y: f32,
    /// Uniform scale.
    #[serde(default = "one_f32")]
    pub scale: f32,
    /// Optional model-space half extents `[half_x, half_z]`.
    #[serde(default)]
    pub footprint: Option<[f32; 2]>,
}

fn one_f32() -> f32 {
    1.0
}

/// Axis-aligned model-space footprint for clearance (metres).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PropFootprintRect {
    /// Minimum local X.
    pub min_x: f32,
    /// Maximum local X.
    pub max_x: f32,
    /// Minimum local Z.
    pub min_z: f32,
    /// Maximum local Z.
    pub max_z: f32,
}

impl PropFootprintRect {
    /// Square from manifest `footprint_radius_m`.
    #[must_use]
    pub fn from_radius(radius_m: f32) -> Self {
        let r = radius_m.max(0.0);
        Self {
            min_x: -r,
            max_x: r,
            min_z: -r,
            max_z: r,
        }
    }

    /// Build from manifest AABB fields when present.
    #[must_use]
    pub fn from_aabb(min: [f32; 3], size: [f32; 3]) -> Self {
        Self {
            min_x: min[0],
            max_x: min[0] + size[0],
            min_z: min[2],
            max_z: min[2] + size[2],
        }
    }

    /// Optional authored half extents override.
    #[must_use]
    pub fn from_halves(half_x: f32, half_z: f32) -> Self {
        Self {
            min_x: -half_x.abs(),
            max_x: half_x.abs(),
            min_z: -half_z.abs(),
            max_z: half_z.abs(),
        }
    }
}

/// Lookup footprint extents for a manifest id.
pub trait StreetPropFootprint {
    /// Model-space clearance rectangle for `prop_id`.
    fn footprint_rect(&self, prop_id: &str) -> PropFootprintRect;
}

/// Shipped manifest footprints from `godot/assets/manifests/*.json`.
#[derive(Debug, Default)]
pub struct ShippedPropFootprints {
    rects: HashMap<String, PropFootprintRect>,
}

impl StreetPropFootprint for ShippedPropFootprints {
    fn footprint_rect(&self, prop_id: &str) -> PropFootprintRect {
        self.rects
            .get(prop_id)
            .copied()
            .unwrap_or_else(|| PropFootprintRect::from_radius(4.0))
    }
}

impl ShippedPropFootprints {
    /// Merge every manifest JSON file under `godot/assets/manifests/`.
    #[must_use]
    pub fn load_shipped() -> Self {
        let mut out = Self::default();
        let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../godot/assets/manifests");
        if !dir.is_dir() {
            return out;
        }
        let Ok(entries) = fs::read_dir(&dir) else {
            return out;
        };
        for entry in entries.flatten() {
            let path = entry.path();
            if path.extension().is_some_and(|ext| ext == "json")
                && let Ok(text) = fs::read_to_string(&path)
            {
                merge_manifest_footprints(&mut out, &text);
            }
        }
        out
    }

    /// Parse one manifest family file.
    pub fn merge_manifest_text(&mut self, text: &str) {
        merge_manifest_footprints(self, text);
    }
}

fn merge_manifest_footprints(meta: &mut ShippedPropFootprints, text: &str) {
    let Ok(file) = serde_json::from_str::<serde_json::Value>(text) else {
        return;
    };
    let Some(assets) = file.get("assets").and_then(|value| value.as_array()) else {
        return;
    };
    for asset in assets {
        let Some(id) = asset.get("id").and_then(|value| value.as_str()) else {
            continue;
        };
        let rect = if let (Some(min), Some(size)) = (
            parse_vec3(asset.get("aabb_min_m")),
            parse_vec3(asset.get("aabb_size_m")),
        ) {
            PropFootprintRect::from_aabb(min, size)
        } else if let Some(radius) = asset
            .get("footprint_radius_m")
            .and_then(|value| value.as_f64())
            && radius > 0.0
        {
            PropFootprintRect::from_radius(radius as f32)
        } else {
            continue;
        };
        meta.rects.insert(id.to_owned(), rect);
    }
}

fn parse_vec3(value: Option<&serde_json::Value>) -> Option<[f32; 3]> {
    let arr = value?.as_array()?;
    if arr.len() != 3 {
        return None;
    }
    Some([
        arr[0].as_f64()? as f32,
        arr[1].as_f64()? as f32,
        arr[2].as_f64()? as f32,
    ])
}

/// Road coordinate frame anchored at a landmark site.
#[derive(Debug, Clone, Copy)]
pub struct StreetFrame {
    along_sign: f64,
    outward_sign: f32,
    pin_distance_m: f64,
}

impl StreetFrame {
    /// Build from course geometry and the placed site yaw.
    #[must_use]
    pub fn new(course: &Course, site: &PlacedLandmark) -> Self {
        let d = site.distance_m;
        let tan = course.tangent_at(d);
        let (tx, tz) = unit_xz(tan[0], tan[2]);
        let (sin_y, cos_y) = site.yaw.sin_cos();
        let sx = cos_y;
        let sz = -sin_y;
        let along_sign = if sx * tx + sz * tz >= 0.0 { 1.0 } else { -1.0 };
        let (rx, rz) = Self::road_right_at(course, d);
        let z_on_right = sin_y * rx + cos_y * rz;
        let outward_sign = if z_on_right.abs() >= 0.1 {
            if z_on_right >= 0.0 { 1.0 } else { -1.0 }
        } else {
            let pos = course.position_at(d);
            let offset = (site.x - pos[0]) * rx + (site.z - pos[2]) * rz;
            if offset >= 0.0 { 1.0 } else { -1.0 }
        };
        Self {
            along_sign,
            outward_sign,
            pin_distance_m: d,
        }
    }

    /// `+1` when +along follows increasing course distance.
    #[must_use]
    pub fn along_sign(self) -> f64 {
        self.along_sign
    }

    /// Course travel distance at the landmark pin, metres.
    #[must_use]
    pub fn pin_distance_m(self) -> f64 {
        self.pin_distance_m
    }

    /// Centreline travel distance for a street `along` offset from the pin.
    #[must_use]
    pub fn resolve_distance_m(self, course: &Course, along: f64) -> f64 {
        let d = self.pin_distance_m + along * self.along_sign;
        if course.is_closed() {
            d.rem_euclid(course.length_m())
        } else {
            d.clamp(0.0, course.length_m())
        }
    }

    /// Road unit right vector at travel distance `d`.
    #[must_use]
    pub fn road_right_at(course: &Course, d: f64) -> (f32, f32) {
        let tan = course.tangent_at(d);
        let (tx, tz) = unit_xz(tan[0], tan[2]);
        (-tz, tx)
    }

    /// World `(x, z)` for road coordinates.
    #[must_use]
    pub fn world_xz_at(self, course: &Course, along: f64, out: f64) -> (f32, f32) {
        let d = self.resolve_distance_m(course, along);
        let pos = course.position_at(d);
        let (rx, rz) = Self::road_right_at(course, d);
        let lateral = self.outward_sign;
        (
            pos[0] + rx * lateral * out as f32,
            pos[2] + rz * lateral * out as f32,
        )
    }

    /// Unit vector from the road toward the pinned side at `along`.
    #[must_use]
    pub fn outward_dir_at(self, course: &Course, along: f64) -> (f32, f32) {
        let d = self.resolve_distance_m(course, along);
        let (rx, rz) = Self::road_right_at(course, d);
        let lateral = self.outward_sign;
        (rx * lateral, rz * lateral)
    }

    /// Model yaw so glTF **+Z** faces the road, plus `turn_deg`.
    #[must_use]
    pub fn prop_yaw_rad(self, course: &Course, along: f64, turn_deg: f32) -> f32 {
        let (ox, oz) = self.outward_dir_at(course, along);
        let in_x = -ox;
        let in_z = -oz;
        in_x.atan2(in_z) + turn_deg.to_radians()
    }

    /// Fan root yaw (0 faces **-Z**) looking toward the road.
    #[must_use]
    pub fn fan_yaw_rad(self, course: &Course, along: f64) -> f32 {
        let (ox, oz) = self.outward_dir_at(course, along);
        ox.atan2(oz)
    }
}

/// One resolved prop instance.
#[derive(Debug, Clone, PartialEq)]
pub struct ResolvedStreetProp {
    /// Authored node name.
    pub name: String,
    /// Manifest id.
    pub id: String,
    /// World position.
    pub position: [f32; 3],
    /// World yaw radians.
    pub yaw: f32,
    /// Uniform scale.
    pub scale: f32,
    /// Metres pushed outward from authored `out`, if any.
    pub push_out_m: f32,
    /// Oriented model footprint perimeter in world XZ.
    pub footprint_perimeter: Vec<[f32; 2]>,
}

/// Why a street prop was dropped during planning.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StreetPropDropReason {
    /// Oriented footprint could not clear the road after pushing.
    RoadClearance,
    /// River or water-table placement rules rejected the spot.
    Water,
}

/// One prop removed while planning a street op.
#[derive(Debug, Clone, PartialEq)]
pub struct DroppedStreetProp {
    /// Manifest id.
    pub id: String,
    /// Authored node name.
    pub name: String,
    /// World position of the last attempted placement.
    pub position: [f32; 3],
    /// Why the prop was dropped.
    pub reason: StreetPropDropReason,
}

/// One resolved fan spot.
#[derive(Debug, Clone, PartialEq)]
pub struct ResolvedStreetFan {
    /// World position.
    pub position: [f32; 3],
    /// Root yaw radians (faces the road).
    pub yaw: f32,
}

/// Output of [`plan_street`].
#[derive(Debug, Clone)]
pub struct StreetPlan {
    /// Paving grid in world space with resolved tops.
    pub paving: StreetPavingGrid,
    /// Props that survived clearance and dry checks.
    pub props: Vec<ResolvedStreetProp>,
    /// Props dropped after push/clearance/water checks.
    pub dropped_props: Vec<DroppedStreetProp>,
    /// Fan spectator spots.
    pub fans: Vec<ResolvedStreetFan>,
    /// Fans dropped for clearance or water.
    pub dropped_fans: usize,
}

/// Validate numbers on a parsed [`StreetLayout`].
pub fn validate_street_layout(kit_id: &str, layout: &StreetLayout) -> Result<(), String> {
    for (index, band) in layout.paving.iter().enumerate() {
        validate_finite_band(kit_id, index, band)?;
    }
    for (index, prop) in layout.props.iter().enumerate() {
        if !prop.along.is_finite() || !prop.out.is_finite() {
            return Err(format!(
                "kit {kit_id:?}: street prop {index}: along and out must be finite"
            ));
        }
        if !prop.y.is_finite() || !prop.scale.is_finite() || !prop.turn_deg.is_finite() {
            return Err(format!(
                "kit {kit_id:?}: street prop {index}: y, scale, and turn_deg must be finite"
            ));
        }
    }
    for (index, fan) in layout.fans.iter().enumerate() {
        if fan.len() != 2 || !fan[0].is_finite() || !fan[1].is_finite() {
            return Err(format!(
                "kit {kit_id:?}: street fan {index}: expected finite [along, out]"
            ));
        }
    }
    Ok(())
}

fn validate_finite_band(kit_id: &str, index: usize, band: &StreetPavingBand) -> Result<(), String> {
    let fields = [
        ("from", band.from),
        ("to", band.to),
        ("inner", band.inner),
        ("outer", band.outer),
    ];
    for (name, value) in fields {
        if !value.is_finite() {
            return Err(format!(
                "kit {kit_id:?}: street paving {index}: {name} must be finite"
            ));
        }
    }
    if band.from >= band.to {
        return Err(format!(
            "kit {kit_id:?}: street paving {index}: from must be less than to"
        ));
    }
    let inner = band.inner.max(STREET_INNER_EDGE_M);
    let outer_end = band.outer_end.unwrap_or(band.outer);
    if band.outer < inner || outer_end < inner {
        return Err(format!(
            "kit {kit_id:?}: street paving {index}: outer and outer_end must not be less than inner"
        ));
    }
    if band.outer <= inner && outer_end <= inner {
        return Err(format!(
            "kit {kit_id:?}: street paving {index}: at least one end must be wider than inner"
        ));
    }
    if !outer_end.is_finite()
        || !band.taper.is_finite()
        || !band.lift.is_finite()
        || !band.tint[0].is_finite()
        || !band.tint[1].is_finite()
        || !band.tint[2].is_finite()
    {
        return Err(format!(
            "kit {kit_id:?}: street paving {index}: outer_end, taper, lift, and tint must be finite"
        ));
    }
    if let Some(lift_end) = band.lift_end
        && !lift_end.is_finite()
    {
        return Err(format!(
            "kit {kit_id:?}: street paving {index}: lift_end must be finite"
        ));
    }
    Ok(())
}

fn smoothstep01(t: f64) -> f64 {
    let t = t.clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

fn band_lift_at(band: &StreetPavingBand, along: f64) -> f32 {
    let lift_start = band.lift;
    let lift_end = band.lift_end.unwrap_or(band.lift);
    if (lift_start - lift_end).abs() <= 1.0e-6 {
        return lift_start;
    }
    let from = f64::from(band.from);
    let to = f64::from(band.to);
    let t = ((along - from) / (to - from)).clamp(0.0, 1.0);
    lift_start + (lift_end - lift_start) * smoothstep01(t) as f32
}

fn band_lift_max(band: &StreetPavingBand) -> f32 {
    band.lift.max(band.lift_end.unwrap_or(band.lift))
}

/// Plan paving, props, and fans for one `street` op.
pub fn plan_street(
    course: &Course,
    site: &PlacedLandmark,
    layout: &StreetLayout,
    field: &Field,
    footprints: &impl StreetPropFootprint,
    ground_y: impl Fn(f32, f32) -> f32,
) -> StreetPlan {
    let frame = StreetFrame::new(course, site);
    let paving = resolve_paving(course, &frame, layout, &ground_y);
    let mut dropped_props = Vec::new();
    let mut props = Vec::new();
    for prop in &layout.props {
        match resolve_prop(course, &frame, field, prop, footprints, &paving, &ground_y) {
            PropResolve::Placed(resolved) => props.push(resolved),
            PropResolve::Dropped(drop) => dropped_props.push(drop),
        }
    }
    let mut fans = Vec::new();
    let mut dropped_fans = 0;
    for fan in &layout.fans {
        if let Some(resolved) =
            resolve_fan(course, &frame, field, fan[0], fan[1], &paving, &ground_y)
        {
            fans.push(resolved);
        } else {
            dropped_fans += 1;
        }
    }
    StreetPlan {
        paving,
        props,
        dropped_props,
        fans,
        dropped_fans,
    }
}

/// Register resolved street paving on [`PavingSurfaces`] (once per `site_index`).
pub fn record_street_on_paving(paving: &mut PavingSurfaces, site_index: usize, plan: &StreetPlan) {
    paving.record_street(site_index, plan.paving.clone());
}

fn resolve_paving(
    course: &Course,
    frame: &StreetFrame,
    layout: &StreetLayout,
    ground_y: &impl Fn(f32, f32) -> f32,
) -> StreetPavingGrid {
    let mut grid = StreetPavingGrid::default();
    for band in &layout.paving {
        let resolved = build_resolved_band(course, frame, band, ground_y);
        grid.push_band(resolved);
    }
    grid
}

fn build_resolved_band(
    course: &Course,
    frame: &StreetFrame,
    band: &StreetPavingBand,
    ground_y: &impl Fn(f32, f32) -> f32,
) -> StreetPavingResolvedBand {
    let from = f64::from(band.from);
    let to = f64::from(band.to);
    let span = to - from;
    let inner_authored = band.inner.max(STREET_INNER_EDGE_M);
    let lift_end_val = band.lift_end.unwrap_or(band.lift);
    let ramped_lift = (band.lift - lift_end_val).abs() > 1.0e-6;
    let along_sample_m = if ramped_lift {
        0.5_f64
    } else {
        STREET_ALONG_SAMPLE_M
    };
    let along_count = if span <= f64::EPSILON {
        0
    } else {
        ((span / along_sample_m).ceil() as usize).max(1)
    };
    let band_lift_max = band_lift_max(band);
    let mut max_width = 0.0_f64;
    for step in 0..=along_count {
        let along = from + (step as f64 / along_count.max(1) as f64) * span;
        let (inner, outer) = band_edges_at(band, along);
        max_width = max_width.max((outer - inner).max(0.0));
    }
    let column_count = ((max_width / STREET_CROSS_SAMPLE_M).ceil() as usize).max(1) + 1;
    let mut rows = Vec::new();
    let mut bounds = StreetPavingBounds::default();
    let flush_inner =
        inner_authored <= STREET_INNER_EDGE_M + 1.0e-3 && band_lift_max <= STREET_FLUSH_LIFT_MAX_M;
    for step in 0..=along_count {
        let along = from + (step as f64 / along_count.max(1) as f64) * span;
        let along_f = along as f32;
        let local_lift = band_lift_at(band, along);
        let lift_fraction = if band_lift_max > 1.0e-6 {
            (local_lift / band_lift_max).clamp(0.0, 1.0)
        } else {
            1.0
        };
        let (inner, outer) = band_edges_at(band, along);
        let width = (outer - inner).max(0.0);
        let d = frame.resolve_distance_m(course, along);
        let road_y = course.position_at(d)[1];
        let deck_y = road_y + STREET_DECK_LIFT_M;
        let mut row = Vec::with_capacity(column_count);
        for col in 0..column_count {
            let frac = if column_count > 1 {
                col as f64 / (column_count - 1) as f64
            } else {
                0.0
            };
            let out = inner + frac * width;
            let edge_dist_m = (out - inner).min((outer - out).max(0.0)).max(0.0) as f32;
            let (wx, wz) = frame.world_xz_at(course, along, out);
            let mut top = (deck_y + local_lift).max(ground_y(wx, wz) + STREET_GROUND_CLEARANCE_M);
            if flush_inner && col == 0 {
                top = deck_y + local_lift;
            }
            bounds.absorb(wx, wz);
            row.push(StreetPavingVertex {
                position: [wx, top, wz],
                along: along_f,
                out: out as f32,
                edge_dist_m,
                lift_fraction,
            });
        }
        rows.push(row);
    }
    StreetPavingResolvedBand {
        surface: band.surface.clone(),
        tint: band.tint,
        lift: band_lift_max,
        inner: inner_authored,
        column_count,
        bounds,
        rows,
    }
}

fn band_edges_at(band: &StreetPavingBand, along: f64) -> (f64, f64) {
    let from = f64::from(band.from);
    let to = f64::from(band.to);
    let inner = f64::from(band.inner.max(STREET_INNER_EDGE_M));
    let outer_start = f64::from(band.outer);
    let outer_end = f64::from(band.outer_end.unwrap_or(band.outer));
    let t = ((along - from) / (to - from)).clamp(0.0, 1.0);
    let mut outer = outer_start + (outer_end - outer_start) * t;
    let taper = f64::from(band.taper.max(0.0));
    let mut factor = 1.0;
    if taper > 0.0 {
        if along < from + taper {
            factor = ((along - from) / taper).clamp(0.0, 1.0);
        } else if along > to - taper {
            factor = ((to - along) / taper).clamp(0.0, 1.0);
        }
    }
    outer = inner + (outer - inner) * factor;
    (inner, outer)
}

enum PropResolve {
    Placed(ResolvedStreetProp),
    Dropped(DroppedStreetProp),
}

#[allow(clippy::too_many_arguments)]
fn resolve_prop(
    course: &Course,
    frame: &StreetFrame,
    field: &Field,
    prop: &StreetProp,
    footprints: &impl StreetPropFootprint,
    paving: &StreetPavingGrid,
    ground_y: &impl Fn(f32, f32) -> f32,
) -> PropResolve {
    let along = f64::from(prop.along);
    let mut out = f64::from(prop.out);
    let rect = prop_footprint_rect(prop, footprints);
    let mut push_out_m = 0.0_f32;
    loop {
        let (wx, wz) = frame.world_xz_at(course, along, out);
        let yaw = frame.prop_yaw_rad(course, along, prop.turn_deg);
        let perimeter = footprint_perimeter_world(wx, wz, yaw, prop.scale, rect);
        if prop_clears_road(field, &perimeter) {
            let base_y = paving.top_y_at(wx, wz).unwrap_or_else(|| ground_y(wx, wz));
            let y = base_y + prop.y;
            if field.is_in_river(wx, wz, 0.5)
                || !landmark_prop_water_allowed(field, prop.id.as_str(), base_y)
            {
                return PropResolve::Dropped(DroppedStreetProp {
                    id: prop.id.clone(),
                    name: prop.name.clone(),
                    position: [wx, y, wz],
                    reason: StreetPropDropReason::Water,
                });
            }
            return PropResolve::Placed(ResolvedStreetProp {
                name: prop.name.clone(),
                id: prop.id.clone(),
                position: [wx, y, wz],
                yaw,
                scale: prop.scale,
                push_out_m,
                footprint_perimeter: perimeter,
            });
        }
        if push_out_m >= STREET_PROP_MAX_PUSH_M {
            return PropResolve::Dropped(DroppedStreetProp {
                id: prop.id.clone(),
                name: prop.name.clone(),
                position: [wx, y_from(wx, wz, paving, ground_y), wz],
                reason: StreetPropDropReason::RoadClearance,
            });
        }
        out += f64::from(STREET_PROP_PUSH_STEP_M);
        push_out_m += STREET_PROP_PUSH_STEP_M;
    }
}

fn y_from(wx: f32, wz: f32, paving: &StreetPavingGrid, ground_y: &impl Fn(f32, f32) -> f32) -> f32 {
    paving.top_y_at(wx, wz).unwrap_or_else(|| ground_y(wx, wz))
}

fn prop_footprint_rect(
    prop: &StreetProp,
    footprints: &impl StreetPropFootprint,
) -> PropFootprintRect {
    if let Some([hx, hz]) = prop.footprint {
        PropFootprintRect::from_halves(hx, hz)
    } else {
        footprints.footprint_rect(&prop.id)
    }
}

fn prop_clears_road(field: &Field, perimeter: &[[f32; 2]]) -> bool {
    perimeter
        .iter()
        .all(|point| field.road_segment_distance(point[0], point[1]) >= STREET_PROP_CLEARANCE_M)
}

fn footprint_perimeter_world(
    wx: f32,
    wz: f32,
    yaw: f32,
    scale: f32,
    rect: PropFootprintRect,
) -> Vec<[f32; 2]> {
    footprint_perimeter_samples(rect, scale)
        .into_iter()
        .map(|(lx, lz)| {
            let (px, pz) = model_to_world_xz(wx, wz, yaw, lx, lz);
            [px, pz]
        })
        .collect()
}

fn footprint_perimeter_samples(rect: PropFootprintRect, scale: f32) -> Vec<(f32, f32)> {
    let min_x = rect.min_x * scale;
    let max_x = rect.max_x * scale;
    let min_z = rect.min_z * scale;
    let max_z = rect.max_z * scale;
    let mut points = Vec::new();
    let walk_edge = |from: (f32, f32), to: (f32, f32), points: &mut Vec<(f32, f32)>| {
        let dx = to.0 - from.0;
        let dz = to.1 - from.1;
        let len = dx.hypot(dz);
        let steps = (len / PROP_PERIMETER_SAMPLE_M).ceil() as i32;
        let steps = steps.max(1);
        for i in 0..=steps {
            let t = i as f32 / steps as f32;
            points.push((from.0 + dx * t, from.1 + dz * t));
        }
    };
    walk_edge((min_x, min_z), (max_x, min_z), &mut points);
    walk_edge((max_x, min_z), (max_x, max_z), &mut points);
    walk_edge((max_x, max_z), (min_x, max_z), &mut points);
    walk_edge((min_x, max_z), (min_x, min_z), &mut points);
    points
}

fn model_to_world_xz(wx: f32, wz: f32, yaw: f32, lx: f32, lz: f32) -> (f32, f32) {
    let (sin_y, cos_y) = yaw.sin_cos();
    (wx + lx * cos_y + lz * sin_y, wz - lx * sin_y + lz * cos_y)
}

fn resolve_fan(
    course: &Course,
    frame: &StreetFrame,
    field: &Field,
    along: f32,
    out: f32,
    paving: &StreetPavingGrid,
    ground_y: &impl Fn(f32, f32) -> f32,
) -> Option<ResolvedStreetFan> {
    if out + STREET_FAN_MIN_OUT_TOLERANCE_M < STREET_FAN_MIN_OUT_M {
        return None;
    }
    let along = f64::from(along);
    let out = f64::from(out);
    let (wx, wz) = frame.world_xz_at(course, along, out);
    if field.road_segment_distance(wx, wz) + STREET_FAN_MIN_OUT_TOLERANCE_M < STREET_FAN_MIN_OUT_M {
        return None;
    }
    let base_y = paving.top_y_at(wx, wz).unwrap_or_else(|| ground_y(wx, wz));
    if field.is_in_river(wx, wz, 0.5)
        || is_below_water_table(field, base_y, WATER_TABLE_LANDMARK_DRY_MARGIN_M)
    {
        return None;
    }
    Some(ResolvedStreetFan {
        position: [wx, base_y, wz],
        yaw: frame.fan_yaw_rad(course, along),
    })
}

fn unit_xz(x: f32, z: f32) -> (f32, f32) {
    let len = x.hypot(z);
    if len > 1.0e-6 {
        (x / len, z / len)
    } else {
        (0.0, -1.0)
    }
}

fn shipped_footprints() -> &'static ShippedPropFootprints {
    static CACHE: OnceLock<ShippedPropFootprints> = OnceLock::new();
    CACHE.get_or_init(ShippedPropFootprints::load_shipped)
}

/// Default shipped footprint table (lazy-loaded from manifests).
#[must_use]
pub fn shipped_prop_footprints() -> &'static ShippedPropFootprints {
    shipped_footprints()
}

#[cfg(test)]
#[path = "street_tests.rs"]
mod tests;
