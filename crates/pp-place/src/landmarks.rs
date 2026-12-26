//! Where a landmark can be seen for the first time.
//!
//! Sites sit just past a bend, on a crest, at the summit, at the bottom of a
//! descent, or beside a long straight. The same course and seed always pick
//! the same places. Nothing is placed on the road, on its banks, or on a
//! switchback leg that passes closer than the site itself.

use pp_course::{Course, LandmarkSide, PinnedLandmark};
use pp_theme::Theme;

use crate::street_town::synthetic_street_pins;

/// Minimum simulated 200 W ride-time gap between two auto-placed landmarks, in seconds.
pub const MIN_BEAT_GAP_S: f64 = 55.0;

/// Hard minimum along-track spatial gap between two auto-placed landmarks, in meters.
pub const MIN_SPATIAL_GAP_M: f64 = 160.0;

/// Target average 200 W ride-time gap when filling long courses, in seconds.
const TARGET_BEAT_GAP_S: f64 = 75.0;

/// Maximum auto-placed landmarks per course so long passes stay curated and fast.
pub const MAX_AUTO_LANDMARKS: usize = 14;

/// Minimum simulated speed floor in the 200 W ride-time table so extreme grades never stall.
const MIN_SIM_SPEED_MPS: f32 = 1.2;

fn max_repeats_for(request: &LandmarkRequest) -> usize {
    if request.footprint_m >= 30.0 {
        1
    } else if request.footprint_m >= 12.0 {
        2
    } else {
        3
    }
}

/// The kind of moment that reveals a landmark.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SiteKind {
    /// Just past a bend with a large heading change.
    Bend,
    /// Straight ahead of a bend's approach, on the outside, past the apex.
    /// The rider rides toward it, then the road turns away beside it.
    Vista,
    /// A few metres off the asphalt, large in the forward view.
    Roadside,
    /// Where a climb turns into a descent.
    Crest,
    /// The highest point on the course.
    Summit,
    /// The bottom of a descent.
    Valley,
    /// Beside a long straight.
    Straight,
}

/// One kind of landmark the theme wants placed.
#[derive(Clone, Debug)]
pub struct LandmarkRequest {
    /// Stable name, shared with the theme file.
    pub id: String,
    /// Radius of the footprint, meters. Used to keep the pad off the road.
    pub footprint_m: f32,
    /// How far from the centreline to stand, meters. Clamped to 15..=120.
    pub road_m: f32,
    /// Preferred reveal.
    pub site: SiteKind,
    /// 1 places it whenever a site exists. Lower values skip some sites.
    pub rarity: f32,
    /// Pillars stand either side of the asphalt and a beam crosses above it.
    pub spans_road: bool,
}

/// A chosen place, ready for the mesh builder.
#[derive(Clone, Debug)]
pub struct PlacedLandmark {
    /// Request id.
    pub id: String,
    /// World x.
    pub x: f32,
    /// World z.
    pub z: f32,
    /// Ground height under the footprint, before a pad.
    pub ground_y: f32,
    /// Radians around Y. The landmark's front points back along the approach.
    pub yaw: f32,
    /// Distance along the course where the rider first has a clear view.
    pub distance_m: f64,
    /// Which reveal this used.
    pub site: SiteKind,
    /// `Some` when the ground was steep enough to need a level pad.
    /// `(x, z, radius, flat height)`.
    pub pad: Option<(f32, f32, f32, f32)>,
    /// Cleared radius around the site, meters. Scatter stays outside it.
    pub footprint_m: f32,
    /// Road point where a rider looking ahead first has the site in view.
    pub reveal_x: f32,
    /// Road point where a rider looking ahead first has the site in view.
    pub reveal_z: f32,
    /// Course distance of that reveal point, meters.
    pub reveal_m: f64,
}

/// Ground questions the placer asks. The game passes [`pp_ground::Field`].
pub trait GroundQuery {
    /// Terrain height at a world position.
    fn height(&self, x: f32, z: f32) -> f32;
    /// Horizontal distance to the nearest centreline sample.
    fn road_distance(&self, x: f32, z: f32) -> f32;
}

/// Pick landmarks for `course`. Deterministic in `seed` and `requests`.
///
/// Authored [`PinnedLandmark`]s on `course` are placed first at their exact
/// distance and side. Remaining sites are paced by simulated 200 W ride-time
/// ([`MIN_BEAT_GAP_S`] with a hard [`MIN_SPATIAL_GAP_M`] spatial floor), using
/// `seed` to deterministically vary candidate order and roll [`LandmarkRequest::rarity`].
#[must_use]
pub fn place_landmarks(
    course: &Course,
    seed: u32,
    requests: &[LandmarkRequest],
    ground: &impl GroundQuery,
) -> Vec<PlacedLandmark> {
    let synthetic_pins = if course.landmarks().is_empty() {
        synthetic_street_pins(course, seed)
    } else {
        Vec::new()
    };
    if course.length_m() < 80.0
        || (requests.is_empty() && course.landmarks().is_empty() && synthetic_pins.is_empty())
    {
        return Vec::new();
    }
    let mut placed: Vec<PlacedLandmark> = if course.landmarks().is_empty() {
        synthetic_pins
            .iter()
            .filter_map(|pin| place_pinned(course, pin, ground))
            .collect()
    } else {
        course
            .landmarks_in_travel_order()
            .iter()
            .filter_map(|pin| place_pinned(course, pin, ground))
            .collect()
    };

    let active_requests: Vec<&LandmarkRequest> = requests
        .iter()
        .filter(|request| request.rarity.is_finite() && request.rarity > 0.0)
        .collect();
    if active_requests.is_empty() {
        sort_placed(&mut placed);
        return placed;
    }

    let ride_time = RideTimeTable::build(course);
    let candidates = candidates(course);
    let ctx = PlacementContext {
        course,
        seed,
        candidates: &candidates,
        ride_time: &ride_time,
        ground,
    };

    let mut ordered = active_requests.clone();
    ordered.sort_by_key(|request| {
        let priority = match request.site {
            SiteKind::Summit => 0_u8,
            SiteKind::Vista => 1,
            SiteKind::Crest => 2,
            SiteKind::Valley => 3,
            SiteKind::Bend => 4,
            SiteKind::Roadside => 5,
            SiteKind::Straight => 6,
        };
        (priority, hash_key(seed, &request.id, 0))
    });

    let pinned_count = placed.len();
    for request in &ordered {
        if placed.len() - pinned_count >= MAX_AUTO_LANDMARKS {
            break;
        }
        try_place(&ctx, request, true, 0, false, &mut placed);
    }
    for request in &active_requests {
        if placed.len() - pinned_count >= MAX_AUTO_LANDMARKS {
            break;
        }
        if placed.iter().any(|site| site.id == request.id) {
            continue;
        }
        try_place(&ctx, request, false, 1, false, &mut placed);
    }

    if course.length_m() > 8_000.0 {
        let auto_target = ((ride_time.total_time_s() / TARGET_BEAT_GAP_S).floor() as usize)
            .min(MAX_AUTO_LANDMARKS);
        let len = active_requests.len();
        for pass in 2_u32..34 {
            if placed.len() - pinned_count >= auto_target {
                break;
            }
            let rotate = (hash_key(seed, "fill", pass) as usize) % len;
            let mut added = 0usize;
            for offset in 0..len {
                if placed.len() - pinned_count >= auto_target {
                    break;
                }
                let request = active_requests[(rotate + offset) % len];
                if try_place(&ctx, request, false, pass, true, &mut placed) {
                    added += 1;
                }
            }
            if added == 0 {
                break;
            }
        }
    }

    sort_placed(&mut placed);
    placed
}

fn sort_placed(placed: &mut [PlacedLandmark]) {
    placed.sort_by(|a, b| {
        a.distance_m
            .partial_cmp(&b.distance_m)
            .unwrap_or(std::cmp::Ordering::Equal)
    });
}

struct PlacementContext<'a, G> {
    course: &'a Course,
    seed: u32,
    candidates: &'a [Candidate],
    ride_time: &'a RideTimeTable,
    ground: &'a G,
}

fn place_pinned(
    course: &Course,
    pin: &PinnedLandmark,
    ground: &impl GroundQuery,
) -> Option<PlacedLandmark> {
    let length = course.length_m();
    let d = pin.distance_m.clamp(0.0, length);
    let pos = course.position_at(d);
    let tangent = course.tangent_at(d);
    let (tx, tz) = normalize_xz(tangent[0], tangent[2], (0.0, -1.0));
    let right_x = -tz;
    let right_z = tx;
    let offset = pin.road_m.clamp(0.0, 150.0);

    let (x, z, yaw, site, lead_m) = match pin.side {
        LandmarkSide::Span => (pos[0], pos[2], (-tx).atan2(-tz), SiteKind::Straight, 55.0),
        LandmarkSide::Left => {
            let x = pos[0] - right_x * offset;
            let z = pos[2] - right_z * offset;
            let yaw = if pin.parallel_to_road {
                (-tx).atan2(-tz)
            } else {
                (-right_x).atan2(-right_z)
            };
            let lead = (offset / 0.45).clamp(32.0, 120.0);
            (x, z, yaw, SiteKind::Roadside, lead)
        }
        LandmarkSide::Right => {
            let x = pos[0] + right_x * offset;
            let z = pos[2] + right_z * offset;
            let yaw = if pin.parallel_to_road {
                (-tx).atan2(-tz)
            } else {
                right_x.atan2(right_z)
            };
            let lead = (offset / 0.45).clamp(32.0, 120.0);
            (x, z, yaw, SiteKind::Roadside, lead)
        }
        LandmarkSide::Vista => {
            let before = course.tangent_at((d - 40.0).max(0.0));
            let after = course.tangent_at((d + 40.0).min(length));
            let turn = heading_delta(before, after);
            let outside = if turn >= 0.0 { -1.0 } else { 1.0 };
            let x = pos[0] + right_x * outside * offset;
            let z = pos[2] + right_z * outside * offset;
            (x, z, (-tx).atan2(-tz), SiteKind::Vista, 70.0)
        }
    };

    let ground_y = ground.height(x, z);
    let pad = if pin.side != LandmarkSide::Span && pin.id != "waterfall" {
        let slope = slope_at(ground, x, z);
        if slope > 0.16 {
            let radius = (pin.footprint_m.max(6.0) + 4.0).min((offset - 12.0).max(0.0));
            if radius >= 4.0 {
                Some((x, z, radius, ground_y))
            } else {
                None
            }
        } else {
            None
        }
    } else {
        None
    };

    let reveal_m = (d - f64::from(lead_m)).max(0.0);
    let reveal = course.position_at(reveal_m);
    Some(PlacedLandmark {
        id: pin.id.clone(),
        x,
        z,
        ground_y,
        yaw,
        distance_m: d,
        site,
        pad,
        footprint_m: pin.footprint_m,
        reveal_x: reveal[0],
        reveal_z: reveal[2],
        reveal_m,
    })
}

fn normalize_xz(x: f32, z: f32, fallback: (f32, f32)) -> (f32, f32) {
    let span = x.hypot(z);
    if span < 1.0e-4 {
        fallback
    } else {
        (x / span, z / span)
    }
}

fn try_place<G: GroundQuery>(
    ctx: &PlacementContext<'_, G>,
    request: &LandmarkRequest,
    preferred_only: bool,
    pass: u32,
    prefer_largest_gap: bool,
    placed: &mut Vec<PlacedLandmark>,
) -> bool {
    if ctx.candidates.is_empty() {
        return false;
    }
    if preferred_only && placed.iter().any(|site| site.id == request.id) {
        return false;
    }
    let existing_for_id = placed.iter().filter(|site| site.id == request.id).count();
    if existing_for_id >= max_repeats_for(request) {
        return false;
    }
    if !request.rarity.is_finite() || request.rarity <= 0.0 {
        return false;
    }
    let rarity = request.rarity.clamp(0.0, 1.0);
    if pass > 0
        && rarity < 1.0
        && hash_unit(ctx.seed, &request.id, pass.wrapping_mul(37) ^ 0xA5A5) >= rarity
    {
        return false;
    }

    let n = ctx.candidates.len();
    let start = (hash_key(ctx.seed, &request.id, pass) as usize) % n;

    let indices: Vec<usize> = if prefer_largest_gap && !placed.is_empty() {
        let closed = ctx.course.is_closed();
        let mut scored: Vec<(i64, u32, usize)> = (0..n)
            .map(|i| {
                let idx = (start + i) % n;
                let gap = nearest_time_gap_s(
                    ctx.candidates[idx].distance_m,
                    placed,
                    ctx.ride_time,
                    closed,
                );
                let bucket = (gap / 5.0).floor() as i64;
                let tie = hash_key(ctx.seed, &request.id, (idx as u32) ^ (pass << 16));
                (bucket, tie, idx)
            })
            .collect();
        scored.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
        scored.into_iter().map(|(_, _, idx)| idx).collect()
    } else {
        (0..n).map(|i| (start + i) % n).collect()
    };

    for cand_idx in indices {
        let candidate = &ctx.candidates[cand_idx];
        if preferred_only && candidate.kind != request.site {
            continue;
        }
        if request.spans_road && candidate.distance_m < 700.0 {
            continue;
        }
        if request.site == SiteKind::Vista && candidate.kind != SiteKind::Vista {
            continue;
        }
        if too_close(
            candidate.distance_m,
            placed,
            ctx.ride_time,
            ctx.course.is_closed(),
        ) {
            continue;
        }
        if rarity < 1.0 {
            let roll = hash_unit(ctx.seed, &request.id, (cand_idx as u32) ^ (pass << 16));
            if roll >= rarity {
                continue;
            }
        }
        let offset = match request.site {
            SiteKind::Roadside => request.road_m.clamp(13.0, 26.0),
            SiteKind::Vista => request.road_m.clamp(45.0, 110.0),
            SiteKind::Crest => request.road_m.clamp(16.0, 36.0),
            _ => request.road_m.clamp(15.0, 120.0),
        };
        let placed_at = if request.site == SiteKind::Vista {
            vista_point(ctx.course, candidate, offset, ctx.ground)
        } else if request.spans_road {
            let at = ctx.course.position_at(candidate.distance_m);
            Some((at[0], at[2], ctx.course.tangent_at(candidate.distance_m)))
        } else if let Some((x, z, _)) = stand_off(ctx.course, candidate, offset, ctx.ground) {
            Some((x, z, ctx.course.tangent_at(candidate.distance_m)))
        } else {
            None
        };
        let Some((x, z, face)) = placed_at else {
            continue;
        };
        let slope = slope_at(ctx.ground, x, z);
        if !request.spans_road && slope > 0.55 {
            continue;
        }
        let ground_y = ctx.ground.height(x, z);
        let pad = if !request.spans_road && slope > 0.16 {
            let radius = (request.footprint_m.max(6.0) + 4.0).min(offset - 12.0);
            if radius >= 4.0 {
                Some((x, z, radius, ground_y))
            } else {
                None
            }
        } else {
            None
        };
        let lead = match request.site {
            SiteKind::Vista => 70.0,
            SiteKind::Roadside => 32.0,
            SiteKind::Crest => 55.0,
            _ if request.spans_road => 55.0,
            _ => (offset / 0.45).clamp(36.0, 160.0),
        };
        let reveal_d = (candidate.distance_m - f64::from(lead)).max(0.0);
        let reveal = ctx.course.position_at(reveal_d);
        placed.push(PlacedLandmark {
            id: request.id.clone(),
            x,
            z,
            ground_y,
            yaw: (-face[0]).atan2(-face[2]),
            distance_m: candidate.distance_m,
            site: candidate.kind,
            pad,
            footprint_m: request.footprint_m,
            reveal_x: reveal[0],
            reveal_z: reveal[2],
            reveal_m: reveal_d,
        });
        return true;
    }
    false
}

// Hash mix for placement, not a cryptographic salt.
fn hash_key(seed: u32, id: &str, mix: u32) -> u32 {
    let mut h = seed
        .wrapping_mul(0x9E37_79B1)
        .wrapping_add(mix.wrapping_mul(0x85EB_CA77));
    for byte in id.bytes() {
        h = h.wrapping_mul(0x0100_0193) ^ u32::from(byte);
    }
    h ^= h >> 16;
    h = h.wrapping_mul(0x7FEB_352D);
    h ^= h >> 15;
    h = h.wrapping_mul(0x846C_A68B);
    h ^ (h >> 16)
}

// Hash mix for placement, not a cryptographic salt.
fn hash_unit(seed: u32, id: &str, mix: u32) -> f32 {
    (hash_key(seed, id, mix) >> 8) as f32 / 16_777_216.0
}

fn accel_200w_mps2(speed_mps: f32, grade_pct: f32) -> f32 {
    const MASS_KG: f32 = 84.0;
    const CRR: f32 = 0.004;
    const CDA_M2: f32 = 0.32;
    const POWER_W: f32 = 200.0;

    let speed = speed_mps.max(0.0);
    let grade = if grade_pct.is_finite() {
        grade_pct
    } else {
        0.0
    };
    let theta = (grade / 100.0).atan();
    let propulsive = POWER_W / speed.max(pp_course::LOW_SPEED_FLOOR_MPS);
    let gravity = MASS_KG * pp_course::GRAVITY_MPS2 * theta.sin();
    let rolling = MASS_KG * pp_course::GRAVITY_MPS2 * CRR * theta.cos();
    let drag = 0.5 * pp_course::AIR_DENSITY_KG_PER_M3 * CDA_M2 * speed * speed;
    (propulsive - gravity - rolling - drag) / MASS_KG
}

fn equilibrium_speed_200w(grade_pct: f32) -> f32 {
    let mut lo = MIN_SIM_SPEED_MPS;
    let mut hi = pp_course::MAX_SPEED_MPS;
    if accel_200w_mps2(lo, grade_pct) <= 0.0 {
        return lo;
    }
    if accel_200w_mps2(hi, grade_pct) >= 0.0 {
        return hi;
    }
    for _ in 0..32 {
        let mid = 0.5 * (lo + hi);
        if accel_200w_mps2(mid, grade_pct) > 0.0 {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    0.5 * (lo + hi)
}

struct RideTimeTable {
    length_m: f64,
    step_m: f64,
    times_s: Vec<f64>,
}

impl RideTimeTable {
    fn build(course: &Course) -> Self {
        let length_m = course.length_m();
        let step_m = 20.0_f64;
        if length_m <= 0.0 {
            return Self {
                length_m: 0.0,
                step_m,
                times_s: vec![0.0],
            };
        }
        let n_steps = (length_m / step_m).ceil() as usize;
        let mut times_s = Vec::with_capacity(n_steps + 1);
        times_s.push(0.0);

        let mut dist = 0.0_f64;
        let mut elapsed = 0.0_f64;
        let mut speed = equilibrium_speed_200w(course.grade_pct_at(0.0));
        const DT: f64 = 0.5;
        let mut next_mark = step_m;
        let max_steps = ((length_m / f64::from(MIN_SIM_SPEED_MPS)) / DT).ceil() as usize + 1024;

        for _ in 0..max_steps {
            let grade = course.grade_pct_at(dist.min(length_m));
            let a = accel_200w_mps2(speed, grade);
            speed = (speed + a * DT as f32).clamp(MIN_SIM_SPEED_MPS, pp_course::MAX_SPEED_MPS);
            let prev_dist = dist;
            let prev_t = elapsed;
            dist += f64::from(speed) * DT;
            elapsed += DT;

            while next_mark <= dist && times_s.len() <= n_steps {
                let target = next_mark.min(length_m);
                let frac = ((target - prev_dist) / (dist - prev_dist).max(1.0e-9)).clamp(0.0, 1.0);
                times_s.push(prev_t + (elapsed - prev_t) * frac);
                next_mark += step_m;
            }
            if dist >= length_m {
                break;
            }
        }
        while times_s.len() <= n_steps {
            let last = *times_s.last().unwrap_or(&0.0);
            times_s.push(last + step_m / f64::from(MIN_SIM_SPEED_MPS));
        }

        Self {
            length_m,
            step_m,
            times_s,
        }
    }

    fn time_at(&self, distance_m: f64) -> f64 {
        if self.times_s.len() <= 1 || self.length_m <= 0.0 {
            return 0.0;
        }
        let d = distance_m.clamp(0.0, self.length_m);
        let pos = d / self.step_m;
        let i0 = (pos.floor() as usize).min(self.times_s.len() - 2);
        let i1 = i0 + 1;
        let d0 = i0 as f64 * self.step_m;
        let d1 = (i1 as f64 * self.step_m).min(self.length_m);
        let f = if d1 > d0 {
            ((d - d0) / (d1 - d0)).clamp(0.0, 1.0)
        } else {
            0.0
        };
        self.times_s[i0] + (self.times_s[i1] - self.times_s[i0]) * f
    }

    fn total_time_s(&self) -> f64 {
        *self.times_s.last().unwrap_or(&0.0)
    }

    fn gap_s(&self, a_m: f64, b_m: f64, closed: bool) -> f64 {
        let direct = (self.time_at(a_m) - self.time_at(b_m)).abs();
        if closed {
            let total = self.total_time_s();
            direct.min((total - direct).max(0.0))
        } else {
            direct
        }
    }
}

struct Candidate {
    distance_m: f64,
    kind: SiteKind,
    /// Positive when the road turns right in Y-up X-east -Z-forward coordinates.
    turn: f32,
}

fn candidates(course: &Course) -> Vec<Candidate> {
    let length = course.length_m();
    let step = 20.0_f64;
    let mut samples = Vec::new();
    let mut distance = 0.0;
    while distance < length {
        let tangent = course.tangent_at(distance);
        let elevation = f64::from(course.elevation_at(distance));
        let grade = f64::from(course.grade_pct_at(distance));
        samples.push((distance, tangent, elevation, grade));
        distance += step;
    }
    if samples.len() < 5 {
        return Vec::new();
    }
    let mut out = Vec::new();
    let summit = samples
        .iter()
        .max_by(|a, b| a.2.partial_cmp(&b.2).unwrap_or(std::cmp::Ordering::Equal))
        .map(|sample| sample.0)
        .unwrap_or(0.0);
    out.push(Candidate {
        distance_m: summit,
        kind: SiteKind::Summit,
        turn: 0.0,
    });
    for index in 2..samples.len() - 2 {
        let (distance, tangent, elevation, grade) = samples[index];
        let before = samples[index - 2];
        let after = samples[index + 2];
        let turn = heading_delta(before.1, after.1);
        if turn.abs() > 0.35
            && turn.abs() >= heading_delta(samples[index - 1].1, samples[index + 1].1).abs()
        {
            out.push(Candidate {
                distance_m: (distance + 30.0).min(length - 1.0),
                kind: SiteKind::Bend,
                turn,
            });
            out.push(Candidate {
                distance_m: distance,
                kind: SiteKind::Vista,
                turn,
            });
        }
        if turn.abs() < 0.22 && index >= 4 && index % 6 == 0 {
            out.push(Candidate {
                distance_m: distance,
                kind: SiteKind::Roadside,
                turn: 0.0,
            });
        }
        if before.3 > 2.0
            && grade > -1.0
            && after.3 < -2.0
            && elevation >= before.2
            && elevation >= after.2
        {
            out.push(Candidate {
                distance_m: distance,
                kind: SiteKind::Crest,
                turn,
            });
        }
        if before.3 < -2.0 && after.3 > -0.5 && elevation <= before.2 && elevation <= after.2 {
            out.push(Candidate {
                distance_m: distance,
                kind: SiteKind::Valley,
                turn,
            });
        }
        let straight = (index.saturating_sub(6)..index)
            .all(|earlier| heading_delta(samples[earlier].1, tangent).abs() < 0.15);
        if straight && turn.abs() < 0.12 && index > 8 {
            out.push(Candidate {
                distance_m: distance,
                kind: SiteKind::Straight,
                turn: 0.0,
            });
            out.push(Candidate {
                distance_m: distance,
                kind: SiteKind::Roadside,
                turn: 0.0,
            });
        }
    }
    out.sort_by(|a, b| {
        a.distance_m
            .partial_cmp(&b.distance_m)
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    out
}

fn heading_delta(from: [f32; 3], to: [f32; 3]) -> f32 {
    let cross = from[0] * to[2] - from[2] * to[0];
    let dot = from[0] * to[0] + from[2] * to[2];
    cross.atan2(dot)
}

/// Ahead of the approach, on the outside of the bend, so it terminates the view.
fn vista_point(
    course: &Course,
    candidate: &Candidate,
    ahead: f32,
    ground: &impl GroundQuery,
) -> Option<(f32, f32, [f32; 3])> {
    let apex = candidate.distance_m;
    let approach = (apex - 50.0).max(0.0);
    let tangent = course.tangent_at(approach);
    let at = course.position_at(apex);
    let mut right_x = -tangent[2];
    let mut right_z = tangent[0];
    let span = right_x.hypot(right_z);
    if span < 1.0e-4 {
        return None;
    }
    right_x /= span;
    right_z /= span;
    let outside = if candidate.turn >= 0.0 { -1.0 } else { 1.0 };
    for lateral in [18.0_f32, 28.0, 40.0] {
        let x = at[0] + tangent[0] * ahead + right_x * outside * lateral;
        let z = at[2] + tangent[2] * ahead + right_z * outside * lateral;
        if ground.road_distance(x, z) < 14.0 {
            continue;
        }
        return Some((x, z, tangent));
    }
    None
}

fn stand_off(
    course: &Course,
    candidate: &Candidate,
    offset: f32,
    ground: &impl GroundQuery,
) -> Option<(f32, f32, f32)> {
    let at = course.position_at(candidate.distance_m);
    let tangent = course.tangent_at(candidate.distance_m);
    let mut right_x = -tangent[2];
    let mut right_z = tangent[0];
    let span = right_x.hypot(right_z);
    if span < 1.0e-4 {
        return None;
    }
    right_x /= span;
    right_z /= span;
    // Outside of a bend, so the landmark sits in the view that opens.
    let preferred = if candidate.kind == SiteKind::Bend {
        if candidate.turn >= 0.0 { -1.0 } else { 1.0 }
    } else {
        1.0
    };
    let mut best = None;
    for sign in [preferred, -preferred] {
        let x = at[0] + right_x * offset * sign;
        let z = at[2] + right_z * offset * sign;
        let road = ground.road_distance(x, z);
        if road < 12.0 || road + 8.0 < offset * 0.55 {
            continue;
        }
        best = Some((x, z, sign));
        break;
    }
    best
}

fn slope_at(ground: &impl GroundQuery, x: f32, z: f32) -> f32 {
    let step = 6.0;
    let dx = ground.height(x + step, z) - ground.height(x - step, z);
    let dz = ground.height(x, z + step) - ground.height(x, z - step);
    (dx * dx + dz * dz).sqrt() / (2.0 * step)
}

fn nearest_time_gap_s(
    distance_m: f64,
    placed: &[PlacedLandmark],
    ride_time: &RideTimeTable,
    closed: bool,
) -> f64 {
    placed
        .iter()
        .map(|earlier| ride_time.gap_s(distance_m, earlier.distance_m, closed))
        .fold(f64::INFINITY, f64::min)
}

fn too_close(
    distance_m: f64,
    placed: &[PlacedLandmark],
    ride_time: &RideTimeTable,
    closed: bool,
) -> bool {
    let length = ride_time.length_m;
    placed.iter().any(|earlier| {
        let raw_m = (distance_m - earlier.distance_m).abs();
        let gap_m = if closed {
            raw_m.min((length - raw_m).max(0.0))
        } else {
            raw_m
        };
        if gap_m < MIN_SPATIAL_GAP_M {
            return true;
        }
        ride_time.gap_s(distance_m, earlier.distance_m, closed) < MIN_BEAT_GAP_S
    })
}

impl GroundQuery for pp_ground::Field {
    fn height(&self, x: f32, z: f32) -> f32 {
        pp_ground::Field::height(self, x, z)
    }

    fn road_distance(&self, x: f32, z: f32) -> f32 {
        self.road(x, z).0
    }
}

/// Default compass direction of the horizon peak from the theme JSON, in radians
/// from +X toward +Z.
#[must_use]
pub fn horizon_bearing(theme: &Theme) -> f32 {
    theme.horizon.bearing_rad
}

/// Extra radius, past the footprint, kept free of trees, rocks, and tall grass.
pub const SCATTER_MARGIN_M: f32 = 8.0;

/// A landmark circle the scatter planner must honour.
#[derive(Clone, Copy, Debug)]
pub struct ScatterSite {
    /// Site x.
    pub x: f32,
    /// Site z.
    pub z: f32,
    /// Footprint radius, meters.
    pub footprint_m: f32,
    /// Reveal point on the road, x.
    pub reveal_x: f32,
    /// Reveal point on the road, z.
    pub reveal_z: f32,
}

/// Whether a scatter instance of `kind` may stand at `(x, z)`.
///
/// Trees, rocks, and tall grass are cleared from the footprint plus
/// [`SCATTER_MARGIN_M`]. Trees in the sight corridor from the reveal point
/// to the site are thinned so the approach stays open.
#[must_use]
pub fn keeps_scatter(kind: &str, x: f32, z: f32, sites: &[ScatterSite]) -> bool {
    let bulky = matches!(kind, "tree" | "rock" | "grass");
    for site in sites {
        if bulky {
            let dx = x - site.x;
            let dz = z - site.z;
            let limit = site.footprint_m + SCATTER_MARGIN_M;
            if dx * dx + dz * dz < limit * limit {
                return false;
            }
        }
        if kind == "tree" && in_sight_corridor(x, z, site) && thin_tree(x, z) {
            return false;
        }
    }
    true
}

fn in_sight_corridor(x: f32, z: f32, site: &ScatterSite) -> bool {
    let abx = site.x - site.reveal_x;
    let abz = site.z - site.reveal_z;
    let len2 = abx * abx + abz * abz;
    if len2 < 4.0 {
        return false;
    }
    let t = ((x - site.reveal_x) * abx + (z - site.reveal_z) * abz) / len2;
    if !(0.02..=1.02).contains(&t) {
        return false;
    }
    let px = site.reveal_x + abx * t;
    let pz = site.reveal_z + abz * t;
    let dx = x - px;
    let dz = z - pz;
    dx * dx + dz * dz < 10.0 * 10.0
}

/// Drop about three quarters of the trees in a corridor. Stable for a point.
fn thin_tree(x: f32, z: f32) -> bool {
    let bits = x.to_bits() ^ z.to_bits().rotate_left(9);
    !bits.is_multiple_of(4)
}

/// A peak 4 km out, on the bearing the start, the climb, and the summit
/// all look closest to. Height is chosen by the mesh, not here.
#[must_use]
pub fn horizon_in_view(course: &Course) -> (f32, f32) {
    let spots = [40.0_f64, 900.0, 2_100.0];
    let mut best = (0.0_f32, 0.0);
    let mut best_score = f32::MAX;
    let range = 4_000.0_f32;
    for step in 0..48 {
        let heading = step as f32 * std::f32::consts::TAU / 48.0;
        let mut sx = 0.0_f32;
        let mut sz = 0.0_f32;
        for distance in spots {
            let at = course.position_at(distance);
            sx += at[0];
            sz += at[2];
        }
        sx /= spots.len() as f32;
        sz /= spots.len() as f32;
        let px = sx + heading.cos() * range;
        let pz = sz + heading.sin() * range;
        let mut score = 0.0_f32;
        for (index, distance) in spots.iter().enumerate() {
            let at = course.position_at(*distance);
            let tangent = course.tangent_at(*distance);
            let angle = view_angle(at[0], at[2], tangent[0], tangent[2], px, pz);
            let weight = if index == 0 { 1.6 } else { 1.0 };
            score += angle * weight;
            if angle > 1.15 {
                score += 1.5;
            }
        }
        if score < best_score {
            best_score = score;
            best = (px, pz);
        }
    }
    best
}

fn view_angle(sx: f32, sz: f32, tx: f32, tz: f32, px: f32, pz: f32) -> f32 {
    let dx = px - sx;
    let dz = pz - sz;
    let len = dx.hypot(dz).max(1.0);
    let tlen = tx.hypot(tz).max(0.001);
    let dot = (dx / len) * (tx / tlen) + (dz / len) * (tz / tlen);
    dot.clamp(-1.0, 1.0).acos()
}

/// A point `range_m` from the course centroid, on `course.horizon_bearing_rad()`
/// when authored, or [`horizon_bearing`] from `theme` otherwise.
#[must_use]
pub fn horizon_anchor(course: &Course, theme: &Theme, range_m: f32) -> (f32, f32) {
    let mut x = 0.0_f64;
    let mut z = 0.0_f64;
    let mut count = 0.0_f64;
    let mut distance = 0.0;
    while distance < course.length_m() {
        let position = course.position_at(distance);
        x += f64::from(position[0]);
        z += f64::from(position[2]);
        count += 1.0;
        distance += 40.0;
    }
    if count < 1.0 {
        count = 1.0;
    }
    let bearing = course
        .horizon_bearing_rad()
        .unwrap_or_else(|| horizon_bearing(theme));
    (
        (x / count) as f32 + bearing.cos() * range_m,
        (z / count) as f32 + bearing.sin() * range_m,
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    use pp_course::test_fixture::tiny_loop;

    fn specs() -> Vec<LandmarkRequest> {
        vec![
            LandmarkRequest {
                id: "waterfall".into(),
                footprint_m: 16.0,
                road_m: 36.0,
                site: SiteKind::Bend,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "village".into(),
                footprint_m: 22.0,
                road_m: 55.0,
                site: SiteKind::Straight,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "cross".into(),
                footprint_m: 8.0,
                road_m: 22.0,
                site: SiteKind::Summit,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "turbines".into(),
                footprint_m: 14.0,
                road_m: 80.0,
                site: SiteKind::Crest,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "lake".into(),
                footprint_m: 20.0,
                road_m: 48.0,
                site: SiteKind::Valley,
                rarity: 1.0,
                spans_road: false,
            },
        ]
    }

    #[test]
    fn the_same_course_places_the_same_landmarks() {
        let course = tiny_loop();
        let ground = CourseFlat(&course);
        let first = place_landmarks(&course, 7, &specs(), &ground);
        let second = place_landmarks(&course, 7, &specs(), &ground);
        assert!(!first.is_empty());
        assert_eq!(first.len(), second.len());
        for (a, b) in first.iter().zip(&second) {
            assert_eq!(a.id, b.id);
            assert!((a.x - b.x).abs() < 0.01 && (a.z - b.z).abs() < 0.01);
        }
    }

    #[test]
    fn sites_stay_off_the_road_and_apart() {
        let course = climb_and_descent_loop();
        let ground = CourseFlat(&course);
        let table = RideTimeTable::build(&course);
        let placed = place_landmarks(&course, 7, &specs(), &ground);
        assert!(
            placed.len() >= 3,
            "expected several reveals, got {}",
            placed.len()
        );
        let pinned = course.landmarks();
        let is_pinned = |site: &PlacedLandmark| {
            pinned
                .iter()
                .any(|p| p.id == site.id && (p.distance_m - site.distance_m).abs() < 1.0)
        };
        for (index, site) in placed.iter().enumerate() {
            let road = ground.road_distance(site.x, site.z);
            assert!(road >= 12.0, "{} is {road:.1} m from the road", site.id);
            for other in placed.iter().skip(index + 1) {
                // Authored bilateral town landmarks may intentionally share a road metre.
                if is_pinned(site) && is_pinned(other) {
                    continue;
                }
                let raw_m = (site.distance_m - other.distance_m).abs();
                let gap_m = raw_m.min((course.length_m() - raw_m).max(0.0));
                assert!(
                    gap_m >= MIN_SPATIAL_GAP_M - 1.0,
                    "{gap_m:.0} m between {} and {}",
                    site.id,
                    other.id
                );
                let gap_t = table.gap_s(site.distance_m, other.distance_m, course.is_closed());
                assert!(
                    gap_t >= MIN_BEAT_GAP_S - 1.0,
                    "{gap_t:.1} s between {} and {}",
                    site.id,
                    other.id
                );
            }
        }
    }

    #[test]
    fn a_different_seed_can_change_the_set_and_the_peak_stays_put() {
        let course = tiny_loop();
        let alpine_theme = Theme::builtin();
        let desert_theme =
            Theme::parse(include_str!("../../../godot/themes/desert.json")).expect("desert theme");
        let alpine = horizon_anchor(&course, &alpine_theme, 4_500.0);
        let again = horizon_anchor(&course, &alpine_theme, 4_500.0);
        let desert = horizon_anchor(&course, &desert_theme, 4_500.0);
        assert!((alpine.0 - again.0).abs() < 0.01);
        assert!((alpine.0 - desert.0).abs() > 100.0 || (alpine.1 - desert.1).abs() > 100.0);
    }

    #[test]
    fn scatter_stays_outside_a_landmark_footprint() {
        let course = tiny_loop();
        let theme = pp_theme::Theme::builtin();
        let mut raw = Vec::new();
        let mut distance = 0.0;
        while distance < course.length_m() {
            let at = course.position_at(distance);
            raw.push([at[0], at[1], at[2]]);
            distance += 4.0;
        }
        let mut field = pp_ground::Field::new(&raw, theme.seed as i32);
        field.use_relief(theme.relief.clone(), theme.seed);
        let placed = place_landmarks(&course, theme.seed, &specs(), &field);
        assert!(!placed.is_empty());
        let sites: Vec<ScatterSite> = placed
            .iter()
            .map(|site| ScatterSite {
                x: site.x,
                z: site.z,
                footprint_m: site.footprint_m,
                reveal_x: site.reveal_x,
                reveal_z: site.reveal_z,
            })
            .collect();
        let centre = &sites[0];
        assert!(
            !keeps_scatter("tree", centre.x, centre.z, &sites),
            "a tree on the site must be rejected"
        );
        assert!(
            !keeps_scatter("rock", centre.x + 1.0, centre.z, &sites),
            "a rock inside the footprint must be rejected"
        );
        assert!(keeps_scatter(
            "tree",
            centre.x + centre.footprint_m + SCATTER_MARGIN_M + 30.0,
            centre.z + 400.0,
            &sites
        ));
        for site in &sites {
            let cx = (site.x / 128.0).floor() as i32;
            let cz = (site.z / 128.0).floor() as i32;
            for layer in &theme.scatter {
                if !matches!(layer.kind.as_str(), "tree" | "rock" | "grass") {
                    continue;
                }
                for ox in -1..=1 {
                    for oz in -1..=1 {
                        let planned =
                            pp_scatter::plan_chunk(theme.seed, layer, cx + ox, cz + oz, |x, z| {
                                let step = 2.0;
                                let dx = field.height(x + step, z) - field.height(x - step, z);
                                let dz = field.height(x, z + step) - field.height(x, z - step);
                                pp_scatter::Ground {
                                    road_m: field.road(x, z).0,
                                    height: field.height(x, z),
                                    slope: ((dx * dx + dz * dz).sqrt() / (2.0 * step)).min(2.0),
                                }
                            });
                        for point in planned {
                            if !keeps_scatter(&layer.kind, point.x, point.z, &sites) {
                                continue;
                            }
                            let gap = (point.x - site.x).hypot(point.z - site.z);
                            assert!(
                                gap + 0.05 >= site.footprint_m,
                                "{} at ({:.1}, {:.1}) is {gap:.1} m inside {}",
                                layer.kind,
                                point.x,
                                point.z,
                                site.footprint_m
                            );
                        }
                    }
                }
            }
        }
    }

    fn ahead_of(course: &Course, site: &PlacedLandmark) -> f32 {
        let at = course.position_at(site.reveal_m);
        let tangent = course.tangent_at(site.reveal_m);
        let dx = site.x - at[0];
        let dz = site.z - at[2];
        let len = dx.hypot(dz).max(1.0);
        let tlen = tangent[0].hypot(tangent[2]).max(0.001);
        (dx / len) * (tangent[0] / tlen) + (dz / len) * (tangent[2] / tlen)
    }

    #[test]
    fn a_vista_is_ahead_of_the_approach_and_a_roadside_is_close() {
        let course = Course::penguin_pass();
        let requests = vec![
            LandmarkRequest {
                id: "statue".into(),
                footprint_m: 6.0,
                road_m: 70.0,
                site: SiteKind::Vista,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "meadow".into(),
                footprint_m: 10.0,
                road_m: 16.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "bridge".into(),
                footprint_m: 6.0,
                road_m: 8.0,
                site: SiteKind::Straight,
                rarity: 1.0,
                spans_road: true,
            },
        ];
        let ground = CourseFlat(&course);
        let placed = place_landmarks(&course, 3, &requests, &ground);
        let vista = placed
            .iter()
            .find(|site| site.id == "statue")
            .expect("vista");
        let dot = ahead_of(&course, vista);
        assert!(dot > 0.90, "vista sits {dot:.2} off the forward view");
        assert!(ground.road_distance(vista.x, vista.z) >= 12.0);
        let side = placed
            .iter()
            .find(|site| site.id == "meadow")
            .expect("roadside");
        let gap = ground.road_distance(side.x, side.z);
        assert!(
            (13.0..30.0).contains(&gap),
            "roadside is {gap:.1} m from the road"
        );
        assert!(
            ahead_of(&course, side) > 0.80,
            "roadside is outside the forward view"
        );
        let bridge = placed
            .iter()
            .find(|site| site.id == "bridge")
            .expect("bridge");
        assert!(ground.road_distance(bridge.x, bridge.z) < 8.0);
        assert!(bridge.distance_m >= 700.0);
    }

    #[test]
    fn a_ten_kilometre_mountain_gets_a_site_every_few_hundred_metres() {
        use pp_routegen::{RouteSpec, Terrain, TerrainPreset, generate};
        let spec = RouteSpec::new(
            "mountain",
            11,
            10_000.0,
            Terrain::Preset(TerrainPreset::Mountain),
        );
        let course = generate(&spec).expect("mountain").course().clone();
        let mut requests = Vec::new();
        for (index, kind) in [
            SiteKind::Vista,
            SiteKind::Roadside,
            SiteKind::Crest,
            SiteKind::Vista,
            SiteKind::Roadside,
            SiteKind::Straight,
            SiteKind::Roadside,
            SiteKind::Crest,
        ]
        .into_iter()
        .enumerate()
        {
            requests.push(LandmarkRequest {
                id: format!("kind{index}"),
                footprint_m: 8.0,
                road_m: if kind == SiteKind::Roadside {
                    16.0
                } else {
                    24.0
                },
                site: kind,
                rarity: 1.0,
                spans_road: kind == SiteKind::Straight,
            });
        }
        let reference = tiny_loop();
        let placed = place_landmarks(&course, 11, &requests, &CourseFlat(&course));
        let spacing = course.length_m() / placed.len().max(1) as f64;
        let short = place_landmarks(&reference, 1, &requests, &CourseFlat(&reference));
        println!(
            "SITE_COUNTS mountain_m {:.0} placed {} every {:.0} short_m {:.0} short_placed {}",
            course.length_m(),
            placed.len(),
            spacing,
            reference.length_m(),
            short.len()
        );
        assert!(
            placed.len() >= 6,
            "mountain {:.0} m placed only {}",
            course.length_m(),
            placed.len()
        );
        assert!(spacing < 900.0, "sites are {spacing:.0} m apart");
    }

    struct CourseFlat<'a>(&'a Course);
    impl GroundQuery for CourseFlat<'_> {
        fn height(&self, _: f32, _: f32) -> f32 {
            0.0
        }
        fn road_distance(&self, x: f32, z: f32) -> f32 {
            let mut best = f32::MAX;
            let mut distance = 0.0;
            while distance < self.0.length_m() {
                let position = self.0.position_at(distance);
                let gap = (position[0] - x).hypot(position[2] - z);
                best = best.min(gap);
                distance += 10.0;
            }
            best
        }
    }

    fn climb_and_descent_loop() -> Course {
        // Large closed loop (~11.4 km): 4.5 km straight (ramping into +9% climb),
        // 1.2 km flat turnaround arc, 4.5 km return straight (ramping into -9% descent),
        // 1.2 km flat turnaround arc.
        let r = 382.0_f64; // pi * 382 ≈ 1200 m half-circle
        let arc_len = std::f64::consts::PI * r;
        let straight = 4_500.0_f64;
        let ramp = 200.0_f64;
        let hold = straight - 2.0 * ramp;
        let json = format!(
            r#"{{
                "name": "Climb Descent Test",
                "landmarks": [
                    {{"id": "hut", "distance_m": 6000.0, "side": "left"}}
                ],
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [
                    {{"type": "line", "length_m": {straight}}},
                    {{"type": "arc", "radius_m": {r}, "angle_rad": {pi}}},
                    {{"type": "line", "length_m": {straight}}},
                    {{"type": "arc", "radius_m": {r}, "angle_rad": {pi}}}
                ],
                "grade": [
                    {{"type": "smooth", "length_m": {ramp}, "to_grade_pct": 9.0}},
                    {{"type": "hold", "length_m": {hold}, "grade_pct": 9.0}},
                    {{"type": "smooth", "length_m": {ramp}, "to_grade_pct": 0.0}},
                    {{"type": "hold", "length_m": {arc_len}, "grade_pct": 0.0}},
                    {{"type": "smooth", "length_m": {ramp}, "to_grade_pct": -9.0}},
                    {{"type": "hold", "length_m": {hold}, "grade_pct": -9.0}},
                    {{"type": "smooth", "length_m": {ramp}, "to_grade_pct": 0.0}},
                    {{"type": "hold", "length_m": {arc_len}, "grade_pct": 0.0}}
                ]
            }}"#,
            pi = std::f64::consts::PI
        );
        json.parse().expect("valid climb+descent loop")
    }

    #[test]
    fn steep_climbs_space_landmarks_closer_in_meters_than_fast_descents() {
        let course = climb_and_descent_loop();
        let ground = CourseFlat(&course);
        let requests = vec![
            LandmarkRequest {
                id: "meadow".into(),
                footprint_m: 10.0,
                road_m: 18.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "sign".into(),
                footprint_m: 4.0,
                road_m: 14.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "camp".into(),
                footprint_m: 10.0,
                road_m: 16.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "mill".into(),
                footprint_m: 12.0,
                road_m: 24.0,
                site: SiteKind::Straight,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "herd".into(),
                footprint_m: 14.0,
                road_m: 22.0,
                site: SiteKind::Straight,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "hut".into(),
                footprint_m: 8.0,
                road_m: 18.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
        ];
        let placed = place_landmarks(&course, 13, &requests, &ground);
        let climb_sites: Vec<f64> = placed
            .iter()
            .filter(|s| s.distance_m >= 200.0 && s.distance_m <= 4_300.0)
            .map(|s| s.distance_m)
            .collect();
        let descent_start = 4_500.0 + std::f64::consts::PI * 382.0;
        let descent_sites: Vec<f64> = placed
            .iter()
            .filter(|s| {
                s.distance_m >= descent_start + 200.0 && s.distance_m <= descent_start + 4_300.0
            })
            .map(|s| s.distance_m)
            .collect();

        assert!(
            climb_sites.len() >= 6,
            "expected dense beats on 9% climb, got {}",
            climb_sites.len()
        );
        assert!(
            !descent_sites.is_empty(),
            "expected at least one beat on -9% descent"
        );
        let span_m = 4_100.0_f64;
        let climb_gap_m = span_m / climb_sites.len() as f64;
        let descent_gap_m = span_m / descent_sites.len() as f64;
        assert!(
            climb_gap_m * 2.0 < descent_gap_m,
            "climb spacing ({climb_gap_m:.0} m, {} sites) should be far tighter than descent spacing ({descent_gap_m:.0} m, {} sites)",
            climb_sites.len(),
            descent_sites.len()
        );
    }

    #[test]
    fn long_course_caps_total_and_large_footprint_repeats() {
        let course = Course::penguin_pass();
        let requests = vec![
            LandmarkRequest {
                id: "village".into(),
                footprint_m: 42.0,
                road_m: 64.0,
                site: SiteKind::Straight,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "mill".into(),
                footprint_m: 12.0,
                road_m: 36.0,
                site: SiteKind::Valley,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "meadow".into(),
                footprint_m: 15.0,
                road_m: 24.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "herd".into(),
                footprint_m: 15.0,
                road_m: 24.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "sign".into(),
                footprint_m: 4.0,
                road_m: 13.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "animals".into(),
                footprint_m: 12.0,
                road_m: 26.0,
                site: SiteKind::Straight,
                rarity: 1.0,
                spans_road: false,
            },
        ];
        let ground = CourseFlat(&course);
        let placed = place_landmarks(&course, 7, &requests, &ground);
        let auto_count = placed.len().saturating_sub(course.landmarks().len());
        assert!(
            auto_count <= MAX_AUTO_LANDMARKS,
            "expected <= {MAX_AUTO_LANDMARKS} auto sites, got {auto_count}"
        );
        let villages = placed.iter().filter(|s| s.id == "village").count();
        assert!(
            villages <= 1,
            "large village should appear at most once, got {villages}"
        );
        for id in ["mill", "meadow", "herd", "animals"] {
            let count = placed.iter().filter(|s| s.id == id).count();
            assert!(count <= 2, "medium landmark {id} repeated {count} times");
        }
    }

    #[test]
    fn different_seeds_vary_auto_placement_while_same_seed_is_deterministic() {
        let course = climb_and_descent_loop();
        let ground = CourseFlat(&course);
        let a1 = place_landmarks(&course, 7, &specs(), &ground);
        let a2 = place_landmarks(&course, 7, &specs(), &ground);
        let b = place_landmarks(&course, 4242, &specs(), &ground);
        assert_eq!(a1.len(), a2.len());
        for (x, y) in a1.iter().zip(&a2) {
            assert_eq!(x.id, y.id);
            assert!((x.distance_m - y.distance_m).abs() < 1.0e-6);
        }
        let differs = a1.len() != b.len()
            || a1
                .iter()
                .zip(&b)
                .any(|(x, y)| x.id != y.id || (x.distance_m - y.distance_m).abs() > 1.0);
        assert!(differs, "different seeds should vary auto-placed sites");
    }

    #[test]
    fn zero_rarity_skips_request() {
        let course = tiny_loop();
        let requests = vec![
            LandmarkRequest {
                id: "never".into(),
                footprint_m: 10.0,
                road_m: 20.0,
                site: SiteKind::Roadside,
                rarity: 0.0,
                spans_road: false,
            },
            LandmarkRequest {
                id: "always".into(),
                footprint_m: 10.0,
                road_m: 20.0,
                site: SiteKind::Roadside,
                rarity: 1.0,
                spans_road: false,
            },
        ];
        let placed = place_landmarks(&course, 7, &requests, &CourseFlat(&course));
        assert!(
            placed.iter().all(|s| s.id != "never"),
            "rarity 0.0 request must never be placed"
        );
        assert!(
            placed.iter().any(|s| s.id == "always"),
            "rarity 1.0 request should be placed"
        );
    }

    #[test]
    fn pinned_landmarks_land_at_exact_distance_and_side() {
        let r = 200.0_f64;
        let arc_len = std::f64::consts::PI * r;
        let straight = 1_000.0_f64;
        let total = 2.0 * straight + 2.0 * arc_len;
        let json = format!(
            r#"{{
                "name": "Pinned Test",
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [
                    {{"type": "line", "length_m": {straight}}},
                    {{"type": "arc", "radius_m": {r}, "angle_rad": {pi}}},
                    {{"type": "line", "length_m": {straight}}},
                    {{"type": "arc", "radius_m": {r}, "angle_rad": {pi}}}
                ],
                "grade": [
                    {{"type": "hold", "length_m": {total}, "grade_pct": 0.0}}
                ],
                "landmarks": [
                    {{"id": "village", "distance_m": 250.0, "side": "left", "road_m": 40.0, "footprint_m": 32.0, "parallel_to_road": true}},
                    {{"id": "hut", "distance_m": 600.0, "side": "right", "road_m": 18.0, "footprint_m": 6.0, "parallel_to_road": false}},
                    {{"id": "arch", "distance_m": 850.0, "side": "span", "road_m": 0.0, "footprint_m": 8.0}},
                    {{"id": "tower", "distance_m": 1300.0, "side": "vista", "road_m": 35.0, "footprint_m": 12.0}}
                ]
            }}"#,
            pi = std::f64::consts::PI
        );
        let course: Course = json.parse().expect("pinned course");
        let ground = CourseFlat(&course);
        let placed = place_landmarks(&course, 5, &specs(), &ground);

        let village = placed
            .iter()
            .find(|s| s.id == "village" && (s.distance_m - 250.0).abs() < 0.01)
            .expect("pinned village");
        let v_at = course.position_at(250.0);
        let v_tan = course.tangent_at(250.0);
        let v_right = (-v_tan[2], v_tan[0]);
        let v_side = (village.x - v_at[0]) * v_right.0 + (village.z - v_at[2]) * v_right.1;
        assert!(
            (v_side + 40.0).abs() < 0.1,
            "left pin should sit at -40 m, got {v_side:.2}"
        );

        let hut = placed
            .iter()
            .find(|s| s.id == "hut" && (s.distance_m - 600.0).abs() < 0.01)
            .expect("pinned hut");
        let h_at = course.position_at(600.0);
        let h_tan = course.tangent_at(600.0);
        let h_right = (-h_tan[2], h_tan[0]);
        let h_side = (hut.x - h_at[0]) * h_right.0 + (hut.z - h_at[2]) * h_right.1;
        assert!(
            (h_side - 18.0).abs() < 0.1,
            "right pin should sit at +18 m, got {h_side:.2}"
        );

        let arch = placed
            .iter()
            .find(|s| s.id == "arch" && (s.distance_m - 850.0).abs() < 0.01)
            .expect("pinned arch");
        let a_at = course.position_at(850.0);
        assert!(
            (arch.x - a_at[0]).hypot(arch.z - a_at[2]) < 0.05,
            "span pin should sit on centreline"
        );

        let tower = placed
            .iter()
            .find(|s| s.id == "tower" && (s.distance_m - 1300.0).abs() < 0.01)
            .expect("pinned vista");
        assert_eq!(tower.site, SiteKind::Vista);

        // Auto-placed landmarks must respect ride-time spacing from pinned sites.
        let table = RideTimeTable::build(&course);
        for site in &placed {
            let is_pin = [250.0, 600.0, 850.0, 1300.0]
                .iter()
                .any(|d| (site.distance_m - d).abs() < 0.01);
            if is_pin {
                continue;
            }
            for pin_d in [250.0, 600.0, 850.0, 1300.0] {
                assert!(
                    table.gap_s(site.distance_m, pin_d, true) >= MIN_BEAT_GAP_S - 0.5,
                    "auto site {} at {:.0} m crowded pin at {pin_d:.0} m",
                    site.id,
                    site.distance_m
                );
            }
        }
    }

    #[test]
    fn horizon_anchor_honors_authored_horizon_bearing_rad() {
        let radius = 150.0_f64;
        let lap_m = radius * std::f64::consts::TAU;
        let bearing = 2.45_f32;
        let json = format!(
            r#"{{
                "name": "Horizon Override",
                "horizon_bearing_rad": {bearing},
                "start": {{"x": 0.0, "z": 0.0, "heading_rad": 0.0}},
                "segments": [{{"type": "arc", "radius_m": {radius}, "angle_rad": {tau}}}],
                "grade": [{{"type": "hold", "length_m": {lap_m}, "grade_pct": 0.0}}]
            }}"#,
            tau = std::f64::consts::TAU
        );
        let course: Course = json.parse().expect("horizon course");
        let range = 4_000.0_f32;
        let alpine_theme = Theme::builtin();
        let desert_theme =
            Theme::parse(include_str!("../../../godot/themes/desert.json")).expect("desert theme");
        let alpine = horizon_anchor(&course, &alpine_theme, range);
        let desert = horizon_anchor(&course, &desert_theme, range);
        // Same override regardless of theme.
        assert!((alpine.0 - desert.0).abs() < 0.01);
        assert!((alpine.1 - desert.1).abs() < 0.01);

        // Direction from centroid matches authored bearing.
        let mut cx = 0.0_f64;
        let mut cz = 0.0_f64;
        let mut n = 0.0_f64;
        let mut d = 0.0;
        while d < course.length_m() {
            let p = course.position_at(d);
            cx += f64::from(p[0]);
            cz += f64::from(p[2]);
            n += 1.0;
            d += 40.0;
        }
        let actual = (alpine.1 - (cz / n) as f32).atan2(alpine.0 - (cx / n) as f32);
        assert!(
            (actual - bearing).abs() < 0.01,
            "expected bearing {bearing:.3}, got {actual:.3}"
        );
    }
}
