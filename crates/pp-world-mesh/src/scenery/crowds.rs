//! Roadside cheer crowd placement for a closed course (Godot-free).

use std::f32::consts::TAU;

use pp_course::{Course, CrowdDensity, LandmarkSide, RoadFurniture};
use pp_theme::Theme;
use pp_world::{
    ClimbCueKind, CrowdClimate, FanPlacement, FanVariant, Field, GroundPlan, plan_climb_cues,
    roadside_fan_spot, sustained_climb_spans,
};

use crate::furniture::zone_has_barrier_on_side;
use crate::terrain::{crossing_travel_spans, drawn_terrain_y};

/// Maximum number of roadside cheer pockets per course (climb moments + sprinkled).
const MAX_ROADSIDE_POCKETS: usize = 18;

/// Minimum separation between two roadside cheer pockets, in metres.
const MIN_POCKET_SEPARATION_M: f64 = 220.0;

/// Sink fan soles slightly into the drawn terrain mesh.
pub const FAN_SOLE_SINK_M: f32 = 0.03;

/// One baked roadside crowd cluster: local fan placements relative to [`Self::origin`].
#[derive(Clone, Debug, PartialEq)]
pub struct PreparedCrowd {
    pub name: String,
    pub distance_m: f64,
    pub origin: [f32; 3],
    pub seed: u64,
    pub fans: Vec<FanPlacement>,
}

/// Plan Start/Finish and sprinkled roadside cheer pockets for a closed course.
#[must_use]
pub fn plan_course_crowds(
    course: &Course,
    field: &Field,
    ground_plan: &GroundPlan,
    theme: &Theme,
) -> Vec<PreparedCrowd> {
    let crossings = crossing_travel_spans(course);
    let trail = course.is_trail();
    let theme_seed = u64::from(theme.seed);
    let mut rng = CrowdRng::new(theme_seed ^ 0x4352_4F57_4453_0001);
    let mut crowds = Vec::new();

    // A) Start / Finish festival crowd flanking the start arch (unless zone disables crowds).
    if crowd_density_at(course, 18.0) != CrowdDensity::None {
        let start_pos = course.position_at(18.0);
        let start_origin = [start_pos[0], start_pos[1], start_pos[2]];
        let mut start_placements = Vec::new();
        let (distances, lat_front, lat_back, min_road_dist): (&[f64], (f32, f32), (f32, f32), f32) =
            if trail {
                (&[10.0, 14.5, 19.5, 25.0], (3.6, 4.1), (4.2, 4.9), 3.8)
            } else {
                (
                    &[5.0, 8.5, 12.0, 24.0, 27.5, 31.5, 35.5, 40.0],
                    (4.2, 4.7),
                    (5.0, 5.7),
                    4.0,
                )
            };

        for (row_idx, &base_dist) in distances.iter().enumerate() {
            for (side_idx, &side) in [-1.0_f32, 1.0_f32].iter().enumerate() {
                let dist = (base_dist + f64::from(rng.range_f32(-0.9, 0.9))).max(1.5);
                if dist >= course.length_m() - 1.0 || in_crossing(dist, &crossings) {
                    continue;
                }
                let (lat_lo, lat_hi) = if (row_idx + side_idx).is_multiple_of(2) {
                    lat_front
                } else {
                    lat_back
                };
                let lateral = rng.range_f32(lat_lo, lat_hi);
                if let Some(p) = try_roadside_fan(
                    course,
                    field,
                    ground_plan,
                    trail,
                    theme,
                    start_origin,
                    dist,
                    side,
                    lateral,
                    min_road_dist,
                    0.58,
                    &mut rng,
                ) {
                    start_placements.push(p);
                }
            }
        }

        if !trail {
            const SECOND_ROW: [(f64, f32); 4] =
                [(9.5, -1.0), (13.5, 1.0), (25.5, -1.0), (33.0, 1.0)];
            for &(base_dist, side) in &SECOND_ROW {
                let dist = (base_dist + f64::from(rng.range_f32(-0.8, 0.8))).max(1.5);
                if dist >= course.length_m() - 1.0 || in_crossing(dist, &crossings) {
                    continue;
                }
                let lateral = rng.range_f32(5.3, 6.1);
                if let Some(p) = try_roadside_fan(
                    course,
                    field,
                    ground_plan,
                    trail,
                    theme,
                    start_origin,
                    dist,
                    side,
                    lateral,
                    min_road_dist,
                    0.58,
                    &mut rng,
                ) {
                    start_placements.push(p);
                }
            }
        }

        if !start_placements.is_empty() {
            crowds.push(PreparedCrowd {
                name: "StartFinishCrowd".to_string(),
                distance_m: 18.0,
                origin: start_origin,
                seed: theme_seed ^ 0x5354_4152_5443_5257,
                fans: start_placements,
            });
        }
    }

    // B) High-value climb moments and sprinkled roadside cheer pockets.
    let length_m = course.length_m();
    if length_m > 600.0 {
        let mut pocket_idx = 0usize;
        let mut placed_dists: Vec<f64> = Vec::new();
        let min_road_dist = if trail { 3.8 } else { 4.0 };
        let (lat_lo, lat_hi) = if trail { (3.4, 4.5) } else { (4.3, 5.8) };

        let climb_spans = sustained_climb_spans(course);
        let cues = plan_climb_cues(course, &climb_spans);
        for cue in &cues {
            if pocket_idx >= MAX_ROADSIDE_POCKETS {
                break;
            }
            let candidate_dist = match cue.kind {
                ClimbCueKind::KickCheer => cue.distance_m,
                ClimbCueKind::Hairpin { .. } => cue.distance_m + 35.0,
                ClimbCueKind::SummitCountdown { .. } => continue,
            };
            if candidate_dist < 220.0 || candidate_dist > length_m - 200.0 {
                continue;
            }
            if too_close_to_existing(candidate_dist, &placed_dists) {
                continue;
            }
            if let Some(pocket) = plan_roadside_pocket(
                course,
                field,
                ground_plan,
                trail,
                theme,
                &crossings,
                candidate_dist,
                pocket_idx,
                theme_seed,
                min_road_dist,
                (lat_lo, lat_hi),
                true,
                &mut rng,
            ) {
                placed_dists.push(candidate_dist);
                pocket_idx += 1;
                crowds.push(pocket);
            }
        }

        let mut cursor = 280.0;
        let max_dist = length_m - 220.0;
        while cursor <= max_dist && pocket_idx < MAX_ROADSIDE_POCKETS {
            let jittered =
                (cursor + f64::from(rng.range_f32(-180.0, 180.0))).clamp(240.0, length_m - 200.0);
            let center_dist = nudge_toward_climb(course, jittered, 120.0);
            cursor += 900.0;

            if too_close_to_existing(center_dist, &placed_dists) {
                continue;
            }

            if let Some(pocket) = plan_roadside_pocket(
                course,
                field,
                ground_plan,
                trail,
                theme,
                &crossings,
                center_dist,
                pocket_idx,
                theme_seed,
                min_road_dist,
                (lat_lo, lat_hi),
                false,
                &mut rng,
            ) {
                placed_dists.push(center_dist);
                pocket_idx += 1;
                crowds.push(pocket);
            }
        }
    }

    crowds
}

#[allow(clippy::too_many_arguments)]
fn plan_roadside_pocket(
    course: &Course,
    field: &Field,
    ground_plan: &GroundPlan,
    trail: bool,
    theme: &Theme,
    crossings: &[(f64, f64)],
    center_dist: f64,
    pocket_idx: usize,
    theme_seed: u64,
    min_road_dist: f32,
    lateral_range: (f32, f32),
    climb_highlight: bool,
    rng: &mut CrowdRng,
) -> Option<PreparedCrowd> {
    if in_crossing(center_dist, crossings) {
        return None;
    }
    let density = crowd_density_at(course, center_dist);
    let base_count = if climb_highlight || rng.next_u32().is_multiple_of(2) {
        5
    } else {
        4
    };
    let fan_count = scaled_fan_count(base_count, density);
    if fan_count == 0 {
        return None;
    }

    let length_m = course.length_m();
    let cpos = course.position_at(center_dist);
    let origin = [cpos[0], cpos[1], cpos[2]];
    let both_sides =
        density == CrowdDensity::High || climb_highlight || !rng.next_u32().is_multiple_of(3);
    let primary_side = if rng.next_u32().is_multiple_of(2) {
        1.0_f32
    } else {
        -1.0_f32
    };
    let half_spread = if density == CrowdDensity::High {
        7.5_f32
    } else {
        6.0_f32
    };

    let mut placements = Vec::with_capacity(fan_count);
    for i in 0..fan_count {
        let spread = if fan_count > 1 {
            let frac = i as f32 / (fan_count - 1) as f32;
            -half_spread + frac * (half_spread * 2.0) + rng.range_f32(-0.8, 0.8)
        } else {
            0.0
        };
        let dist = (center_dist + f64::from(spread)).clamp(200.0, length_m - 180.0);
        if in_crossing(dist, crossings) || crowd_density_at(course, dist) == CrowdDensity::None {
            continue;
        }
        let side = if both_sides && i % 2 == 1 {
            -primary_side
        } else {
            primary_side
        };
        let lateral = rng.range_f32(lateral_range.0, lateral_range.1);
        let fan = try_roadside_fan(
            course,
            field,
            ground_plan,
            trail,
            theme,
            origin,
            dist,
            side,
            lateral,
            min_road_dist,
            0.55,
            rng,
        )
        .or_else(|| {
            try_roadside_fan(
                course,
                field,
                ground_plan,
                trail,
                theme,
                origin,
                dist,
                -side,
                lateral,
                min_road_dist,
                0.55,
                rng,
            )
        });
        if let Some(p) = fan {
            placements.push(p);
        }
    }

    if placements.is_empty() {
        return None;
    }

    Some(PreparedCrowd {
        name: format!("Pocket_{pocket_idx}"),
        distance_m: center_dist,
        origin,
        seed: theme_seed ^ (0x504F_434B_4554_0000_u64 + pocket_idx as u64),
        fans: placements,
    })
}

fn crowd_density_at(course: &Course, distance_m: f64) -> CrowdDensity {
    course
        .zone_at(distance_m)
        .map_or(CrowdDensity::Normal, |zone| {
            if zone.furniture == RoadFurniture::PavedStreet {
                CrowdDensity::None
            } else {
                zone.crowds
            }
        })
}

fn scaled_fan_count(base: usize, density: CrowdDensity) -> usize {
    match density {
        CrowdDensity::None => 0,
        CrowdDensity::Low => (base / 2).max(2),
        CrowdDensity::Normal => base,
        CrowdDensity::High => (base.saturating_mul(3) / 2).clamp(6, 8),
    }
}

fn too_close_to_existing(dist: f64, placed: &[f64]) -> bool {
    placed
        .iter()
        .any(|&other| (dist - other).abs() < MIN_POCKET_SEPARATION_M)
}

#[allow(clippy::too_many_arguments)]
fn try_roadside_fan(
    course: &Course,
    field: &Field,
    ground_plan: &GroundPlan,
    trail: bool,
    theme: &Theme,
    origin: [f32; 3],
    dist: f64,
    side: f32,
    lateral: f32,
    min_road_dist: f32,
    max_slope: f32,
    rng: &mut CrowdRng,
) -> Option<FanPlacement> {
    let fan_side = if side < 0.0 {
        LandmarkSide::Left
    } else {
        LandmarkSide::Right
    };
    if zone_has_barrier_on_side(course, dist, fan_side) {
        return None;
    }

    let [wx, ground_y, wz] = roadside_fan_spot(
        course,
        field,
        dist,
        side,
        lateral,
        min_road_dist,
        max_slope,
        |x, z| drawn_terrain_y(field, ground_plan, x, z, trail),
    )?;

    let pos = course.position_at(dist);
    let wy = ground_y - FAN_SOLE_SINK_M;
    let climate = CrowdClimate::for_theme(theme, ground_y);
    let dx = pos[0] - wx;
    let dz = pos[2] - wz;
    let base_yaw_rad = (-dx).atan2(-dz) + rng.range_f32(-0.22, 0.22);

    Some(make_fan_placement(
        wx - origin[0],
        wy - origin[1],
        wz - origin[2],
        base_yaw_rad,
        climate,
        rng,
    ))
}

#[must_use]
pub fn make_fan_placement(
    x: f32,
    y: f32,
    z: f32,
    base_yaw_rad: f32,
    climate: CrowdClimate,
    rng: &mut CrowdRng,
) -> FanPlacement {
    let pool = FanVariant::for_climate(climate);
    let variant = pool[(rng.next_u32() as usize) % pool.len()];
    let scale = rng.range_f32(0.94, 1.06);
    let phase_offset = rng.range_f32(0.0, TAU);
    FanPlacement {
        x,
        y,
        z,
        base_yaw_rad,
        variant,
        scale,
        phase_offset,
    }
}

fn in_crossing(dist: f64, spans: &[(f64, f64)]) -> bool {
    const MARGIN_M: f64 = 12.0;
    spans
        .iter()
        .any(|&(start, end)| dist >= start - MARGIN_M && dist <= end + MARGIN_M)
}

fn nudge_toward_climb(course: &Course, base_dist: f64, window_m: f64) -> f64 {
    let length_m = course.length_m();
    let mut best_dist = base_dist;
    let mut best_grade = course.grade_pct_at(base_dist);
    let mut offset = -window_m;
    while offset <= window_m {
        let d = (base_dist + offset).clamp(220.0, length_m - 200.0);
        let grade = course.grade_pct_at(d);
        if grade > best_grade {
            best_grade = grade;
            best_dist = d;
        }
        offset += 20.0;
    }
    if best_grade >= 3.5 {
        best_dist
    } else {
        base_dist
    }
}

/// Deterministic crowd placement RNG (SplitMix-style warm-up, xorshift stream).
pub struct CrowdRng {
    state: u64,
}

impl CrowdRng {
    #[must_use]
    pub fn new(seed: u64) -> Self {
        let mut z = seed.wrapping_add(0x9E37_79B9_7F4A_7C15);
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        let state = z ^ (z >> 31);
        Self {
            state: if state == 0 {
                0xA5A5_A5A5_A5A5_A5A5
            } else {
                state
            },
        }
    }

    pub fn next_u64(&mut self) -> u64 {
        let mut x = self.state;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.state = x;
        x
    }

    pub fn next_u32(&mut self) -> u32 {
        (self.next_u64() >> 32) as u32
    }

    fn unit(&mut self) -> f32 {
        let bits = self.next_u64() >> 40;
        (bits as f32) * (1.0 / ((1_u32 << 24) as f32))
    }

    pub fn range_f32(&mut self, lo: f32, hi: f32) -> f32 {
        lo + (hi - lo) * self.unit()
    }
}

#[cfg(test)]
#[path = "crowds_tests.rs"]
mod crowds_tests;
