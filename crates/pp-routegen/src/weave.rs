//! Side-to-side bends along long trail straights.
//!
//! Only [`CourseKind::Trail`](pp_course::CourseKind::Trail) paths call this.
//! Roads keep the plan from [`plan::build`](crate::plan::build).

#[cfg(test)]
use crate::geom::horiz;
use crate::geom::{Role, Seg, angle_diff, end_pose};
use crate::plan::Plan;
use crate::rng::{self, Stream};

/// Straights longer than this become a weave (flat runs are excluded).
pub(crate) const WEAVE_STRAIGHT_MIN_M: f64 = 40.0;

/// Smallest arc radius on a trail centerline.
pub(crate) const TRAIL_RADIUS_FLOOR_M: f64 = 14.0;

/// Cell arc radius, in meters.
const CELL_RADIUS_M: f64 = 26.0;

/// Minimum and maximum sweep magnitude per arc in a cell, in radians.
const SWEEP_LO: f64 = 0.34;
const SWEEP_HI: f64 = 0.72;

/// Target forward metres per cell when picking a cell count.
const TARGET_CELL_CHORD_M: f64 = 50.0;

/// Maximum tail straight appended to hit the chord budget, in meters.
const MAX_TAIL_LINE_M: f64 = 8.0;

/// Replace long non-flat straights with oscillating arcs and short lines.
///
/// `sweep_cap` scales the maximum sweep down from [`SWEEP_HI`] toward
/// [`SWEEP_LO`] when clearance is tight. Per-straight `flip` uses `seed` and
/// the segment index so retries do not advance the main route stream.
pub fn apply(plan: &mut Plan, seed: u64, sweep_cap: f64) -> Result<(), String> {
    let sweep_hi = sweep_max(sweep_cap);
    let mut out = Vec::with_capacity(plan.segs.len() * 4);
    for (index, seg) in plan.segs.iter().copied().enumerate() {
        match seg {
            Seg::Line { length, role }
                if role != Role::Flat && length > WEAVE_STRAIGHT_MIN_M + 1.0e-6 =>
            {
                let mut local = Stream::new(rng::mix_attempt(
                    seed.wrapping_add(0x7E4A_7E15_7E4A_7E15),
                    (index as u32).saturating_add(1),
                ));
                let flip = if local.coin() { 1.0 } else { -1.0 };
                let woven = tri_arc_weave(length, role, flip, sweep_hi)?;
                out.extend(woven);
            }
            other => out.push(other),
        }
    }
    plan.segs = out;
    Ok(())
}

fn sweep_max(sweep_cap: f64) -> f64 {
    let t = sweep_cap.clamp(0.28, 1.0);
    SWEEP_LO + (SWEEP_HI - SWEEP_LO) * t
}

/// One three-arc cell: `+s`, `-2s`, `+s`, ending on the spine (heading 0, z 0).
fn cell_segments(sweep: f64, flip: f64, role: Role) -> [Seg; 3] {
    [
        Seg::arc(CELL_RADIUS_M, flip * sweep, role),
        Seg::arc(CELL_RADIUS_M, flip * -2.0 * sweep, role),
        Seg::arc(CELL_RADIUS_M, flip * sweep, role),
    ]
}

fn cell_advance(sweep: f64, role: Role) -> f64 {
    let segs = cell_segments(sweep, 1.0, role);
    end_pose(&segs, 0.0).0
}

fn cell_closes(sweep: f64, flip: f64, role: Role) -> bool {
    let segs = cell_segments(sweep, flip, role);
    let (x, z, h) = end_pose(&segs, 0.0);
    x > 0.0 && z.abs() < 1.0e-6 && angle_diff(h, 0.0).abs() < 1.0e-6
}

fn solve_sweep_for_advance(target: f64, role: Role, sweep_hi: f64) -> Option<f64> {
    if sweep_hi + 1.0e-9 < SWEEP_LO {
        return None;
    }
    let adv_lo = cell_advance(SWEEP_LO, role);
    let adv_hi = cell_advance(sweep_hi, role);
    if target < adv_lo - 1.0e-6 || target > adv_hi + 1.0e-6 {
        return None;
    }
    let mut lo = SWEEP_LO;
    let mut hi = sweep_hi;
    for _ in 0..48 {
        let mid = 0.5 * (lo + hi);
        let adv = cell_advance(mid, role);
        if (adv - target).abs() < 1.0e-6 {
            return Some(mid);
        }
        if adv < target {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    let mid = 0.5 * (lo + hi);
    if (cell_advance(mid, role) - target).abs() < 1.0e-3 {
        Some(mid)
    } else {
        None
    }
}

fn tri_arc_weave(
    length: f64,
    role: Role,
    flip_first: f64,
    sweep_hi: f64,
) -> Result<Vec<Seg>, String> {
    if !cell_closes(0.5 * (SWEEP_LO + sweep_hi), flip_first, role) {
        return Err("weave cell does not close".to_string());
    }
    let n0 = isize::max(1, (length / TARGET_CELL_CHORD_M).round() as isize);
    for delta in 0..24_i32 {
        let step = if delta == 0 {
            0
        } else {
            ((delta + 1) / 2) * if delta % 2 == 0 { -1 } else { 1 }
        };
        let n = (n0 + step as isize).max(1) as usize;
        let target = length / n as f64;
        let Some(sweep) = solve_sweep_for_advance(target, role, sweep_hi) else {
            continue;
        };
        if !cell_closes(sweep, flip_first, role) {
            continue;
        }
        let mut segs = Vec::with_capacity(n * 3 + 1);
        let mut flip = flip_first;
        for _ in 0..n {
            segs.extend_from_slice(&cell_segments(sweep, flip, role));
            flip = -flip;
        }
        let mut pose = end_pose(&segs, 0.0);
        let mut diff = length - pose.0;
        if diff > 1.0e-3 {
            if diff > MAX_TAIL_LINE_M {
                continue;
            }
            segs.push(Seg::line(diff, role));
            pose = end_pose(&segs, 0.0);
            diff = length - pose.0;
        }
        if diff < -1.0e-3 {
            continue;
        }
        let (x, z, h) = pose;
        if z.abs() > 1.0e-3 || angle_diff(h, 0.0).abs() > 1.0e-4 {
            continue;
        }
        if (x - length).abs() > 1.0e-3 {
            continue;
        }
        return Ok(segs);
    }
    Err(format!("could not weave a {length:.1} m straight"))
}

/// Every arc at least [`TRAIL_RADIUS_FLOOR_M`], including hairpins.
pub fn radii_ok_trail(segs: &[Seg]) -> Result<(), String> {
    for seg in segs {
        let (Some(radius), Some(_angle)) = (seg.radius(), seg.angle()) else {
            continue;
        };
        if radius + 1.0e-4 < TRAIL_RADIUS_FLOOR_M {
            return Err(format!(
                "arc radius {radius:.2} m is under the trail floor {TRAIL_RADIUS_FLOOR_M:.2} m"
            ));
        }
    }
    Ok(())
}

/// Fraction of horizontal length that lies on arcs (0..1).
#[cfg(test)]
#[must_use]
fn arc_length_fraction(segs: &[Seg]) -> f64 {
    let total = horiz(segs);
    if total <= 0.0 {
        return 0.0;
    }
    let arcs: f64 = segs
        .iter()
        .filter_map(|seg| match *seg {
            Seg::Arc { radius, angle, .. } => Some(radius * angle.abs()),
            Seg::Line { .. } => None,
        })
        .sum();
    arcs / total
}

/// Longest straight that is not tagged flat in the plan.
#[must_use]
pub fn longest_non_flat_line(segs: &[Seg]) -> f64 {
    segs.iter()
        .filter_map(|seg| match *seg {
            Seg::Line { length, role } if role != Role::Flat => Some(length),
            _ => None,
        })
        .fold(0.0, f64::max)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::geom::closure_error;

    #[test]
    fn tri_cell_closes_on_spine() {
        for &s in &[0.34, 0.5, 0.72] {
            assert!(cell_closes(s, 1.0, Role::Valley), "s={s}");
            assert!(cell_closes(s, -1.0, Role::Valley), "s={s} neg");
        }
    }

    #[test]
    fn weave_straight_length_and_closure() {
        for &length in &[120.0, 620.0, 956.0] {
            let segs = tri_arc_weave(length, Role::Valley, 1.0, SWEEP_HI).expect("weave");
            let (x, z, h) = end_pose(&segs, 0.0);
            assert!(z.abs() < 1.0e-3, "z={z} at {length}");
            assert!(angle_diff(h, 0.0).abs() < 1.0e-4);
            assert!((x - length).abs() < 1.0e-3);
            assert!(horiz(&segs) > length);
            assert!(longest_non_flat_line(&segs) <= MAX_TAIL_LINE_M + 1.0e-3);
        }
    }

    #[test]
    fn weave_preserves_plan_closure() {
        use crate::plan::{Style, build};
        use crate::spec::TerrainPreset;
        let mut rng = Stream::new(17);
        let params = TerrainPreset::Desert.params();
        let mut plan = build(&mut rng, 9_800.0, &params, Style::Desert).expect("plan");
        apply(&mut plan, 17, 1.0).expect("weave");
        let after = closure_error(&plan.segs, plan.h0);
        assert!(after.0 < 1.0e-4, "gap {}", after.0);
        assert!(after.1 < 1.0e-6);
        assert!(longest_non_flat_line(&plan.segs) < WEAVE_STRAIGHT_MIN_M + 1.0);
        assert!(arc_length_fraction(&plan.segs) > 0.5);
    }
}
