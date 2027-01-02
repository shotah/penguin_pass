//! Flush street gutter coverage for cobble/brick road ribbon kerb masks.

use pp_course::Course;
use pp_world::PlacedLandmark;
use pp_world::street::{
    STREET_FLUSH_LIFT_MAX_M, STREET_INNER_EDGE_M, StreetFrame, StreetLayout, StreetPavingBand,
};

use crate::road::ribbon::ROAD_CROSS_SECTION;
use crate::types::{CenterPoint, MeshData};

const GUTTER_FULL_WIDTH_M: f64 = 0.6;
const DISTANCE_EPS_M: f64 = 0.05;

/// One flush gutter band in road coordinates anchored at a landmark site.
#[derive(Debug, Clone)]
pub struct RoadGutterBand {
    pub frame: StreetFrame,
    pub band: StreetPavingBand,
}

/// Collected flush gutters used when planning cobble/brick road ribbons.
#[derive(Debug, Clone, Default)]
pub struct RoadGutterCoverage {
    bands: Vec<RoadGutterBand>,
}

impl RoadGutterCoverage {
    /// Build from pre-filtered gutter bands.
    #[must_use]
    pub fn from_bands(bands: Vec<RoadGutterBand>) -> Self {
        Self { bands }
    }

    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.bands.is_empty()
    }

    /// Collect flush gutter bands from placed landmarks and their street kit layouts.
    #[must_use]
    pub fn collect(
        course: &Course,
        placed: &[PlacedLandmark],
        layout_for_site: impl Fn(&PlacedLandmark) -> Option<&StreetLayout>,
    ) -> Self {
        let mut bands = Vec::new();
        for site in placed {
            let Some(layout) = layout_for_site(site) else {
                continue;
            };
            let frame = StreetFrame::new(course, site);
            for band in &layout.paving {
                if is_flush_gutter_band(band) {
                    bands.push(RoadGutterBand {
                        frame,
                        band: band.clone(),
                    });
                }
            }
        }
        Self { bands }
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum RoadEdgeSide {
    Left,
    Right,
}

fn is_flush_gutter_band(band: &StreetPavingBand) -> bool {
    let inner = band.inner.max(STREET_INNER_EDGE_M);
    inner <= STREET_INNER_EDGE_M + 1.0e-3 && band_lift_max(band) <= STREET_FLUSH_LIFT_MAX_M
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

fn band_width_at(band: &StreetPavingBand, along: f64) -> f64 {
    let (inner, outer) = band_edges_at(band, along);
    (outer - inner).max(0.0)
}

fn travel_distance_close(course: &Course, left: f64, right: f64) -> bool {
    if course.is_closed() {
        let len = course.length_m();
        if len <= 1.0e-6 {
            return true;
        }
        let delta = (left - right).rem_euclid(len);
        delta <= DISTANCE_EPS_M || (len - delta) <= DISTANCE_EPS_M
    } else {
        (left - right).abs() <= DISTANCE_EPS_M
    }
}

fn street_along_in_band(
    frame: StreetFrame,
    course: &Course,
    band: &StreetPavingBand,
    distance_m: f64,
) -> Option<f64> {
    let from = f64::from(band.from);
    let to = f64::from(band.to);
    let pin = frame.pin_distance_m();
    let sign = frame.along_sign();
    let along = (distance_m - pin) * sign;
    let mut candidates = vec![along];
    if course.is_closed() {
        let len = course.length_m();
        candidates.push(along + len * sign);
        candidates.push(along - len * sign);
    }
    for candidate in candidates {
        if candidate + 1.0e-6 < from || candidate - 1.0e-6 > to {
            continue;
        }
        let clamped = candidate.clamp(from, to);
        let resolved = frame.resolve_distance_m(course, clamped);
        if travel_distance_close(course, distance_m, resolved) {
            return Some(clamped);
        }
    }
    None
}

fn band_road_side(frame: StreetFrame, course: &Course, along: f64) -> RoadEdgeSide {
    let (ox, oz) = frame.outward_dir_at(course, along);
    let d = frame.resolve_distance_m(course, along);
    let (rx, rz) = StreetFrame::road_right_at(course, d);
    if ox * rx + oz * rz >= 0.0 {
        RoadEdgeSide::Right
    } else {
        RoadEdgeSide::Left
    }
}

impl RoadGutterCoverage {
    fn coverage_at(&self, course: &Course, distance_m: f64, side: RoadEdgeSide) -> f32 {
        let mut max_cov = 0.0_f32;
        for entry in &self.bands {
            let Some(along) = street_along_in_band(entry.frame, course, &entry.band, distance_m)
            else {
                continue;
            };
            if band_lift_at(&entry.band, along) > STREET_FLUSH_LIFT_MAX_M + 1.0e-4 {
                continue;
            }
            if band_road_side(entry.frame, course, along) != side {
                continue;
            }
            let width = band_width_at(&entry.band, along);
            let cov = (width / GUTTER_FULL_WIDTH_M).clamp(0.0, 1.0) as f32;
            max_cov = max_cov.max(cov);
        }
        max_cov
    }

    fn ring_coverages(&self, course: &Course, run_points: &[CenterPoint]) -> Vec<(f32, f32)> {
        run_points
            .iter()
            .map(|sample| {
                let d = sample.distance_m;
                (
                    self.coverage_at(course, d, RoadEdgeSide::Left),
                    self.coverage_at(course, d, RoadEdgeSide::Right),
                )
            })
            .collect()
    }
}

/// Paint cobble/brick ribbon `COLOR.r` (1 = keep kerb, 0 = drop) from gutter coverage.
pub fn fill_cobble_brick_gutter_kerb_colors(
    mesh: &mut MeshData,
    run_points: &[CenterPoint],
    course: &Course,
    gutters: &RoadGutterCoverage,
) {
    if gutters.is_empty() || run_points.len() < 2 {
        return;
    }
    let rings = gutters.ring_coverages(course, run_points);
    if !rings
        .iter()
        .any(|(left, right)| *left > 0.0 || *right > 0.0)
    {
        return;
    }
    let strips = ROAD_CROSS_SECTION.len() - 1;
    let cross = ROAD_CROSS_SECTION;
    let verts_per_seg = strips * 6;
    debug_assert_eq!(mesh.positions.len(), (run_points.len() - 1) * verts_per_seg);
    mesh.colors.clear();
    mesh.colors.reserve(mesh.positions.len());
    for index in 0..run_points.len() - 1 {
        let next = index + 1;
        for col in 0..strips {
            let corners = [
                (index, col),
                (next, col),
                (index, col + 1),
                (next, col),
                (next, col + 1),
                (index, col + 1),
            ];
            for (ring, point) in corners {
                let u = cross[point].0;
                let (left_cov, right_cov) = rings[ring];
                let coverage = if u + 1.0e-4 < 0.5 {
                    left_cov
                } else if u - 1.0e-4 > 0.5 {
                    right_cov
                } else {
                    left_cov.max(right_cov)
                };
                let kerb_r = 1.0 - coverage;
                mesh.colors.push([kerb_r, 1.0, 1.0, 1.0]);
            }
        }
    }
    debug_assert_eq!(mesh.colors.len(), mesh.positions.len());
}

#[cfg(test)]
#[path = "gutter_cover_tests.rs"]
mod tests;
