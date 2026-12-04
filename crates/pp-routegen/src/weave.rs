//! Side-to-side bends along long trail straights.
//!
//! Only [`CourseKind::Trail`](pp_course::CourseKind::Trail) paths call this.
//! Roads keep the plan from [`plan::build`](crate::plan::build).

#[cfg(test)]
use crate::geom::horiz;
use crate::geom::{Role, Seg, angle_diff, end_pose, sample_arc};
use crate::plan::Plan;
use crate::rng::{self, Stream};

/// Straights longer than this become a weave (flat runs are excluded).
pub(crate) const WEAVE_STRAIGHT_MIN_M: f64 = 40.0;

/// Smallest arc radius on a trail centerline.
pub(crate) const TRAIL_RADIUS_FLOOR_M: f64 = 14.0;

/// Upper bound for any non-flat straight segment produced by weaving.
pub(crate) const MAX_TRAIL_STRAIGHT_M: f64 = 220.0;

/// Minimum and maximum sweep magnitude per arc, in radians.
const SWEEP_LO: f64 = 0.20;
const SWEEP_HI: f64 = 0.70;

/// Lateral corridor half-width scale.
const Z_CAP_SCALE: f64 = 13.0;

/// Minimum arc radius when constructing weave pieces (before 3D scaling).
const WEAVE_RADIUS_MIN_M: f64 = 20.0;

/// Replace long non-flat straights with a seeded corridor random walk.
pub fn apply(plan: &mut Plan, seed: u64, sweep_cap: f64) -> Result<(), String> {
    let t = sweep_cap.clamp(0.28, 1.0);
    let sweep_hi = SWEEP_LO + (SWEEP_HI - SWEEP_LO) * t;
    let z_cap = Z_CAP_SCALE * t;
    let mut out = Vec::with_capacity(plan.segs.len() * 8);
    for (index, seg) in plan.segs.iter().copied().enumerate() {
        match seg {
            Seg::Line { length, role }
                if role != Role::Flat && length > WEAVE_STRAIGHT_MIN_M + 1.0e-6 =>
            {
                let mut local = Stream::new(rng::mix_attempt(
                    seed.wrapping_add(0x7E4A_7E15_7E4A_7E15),
                    (index as u32).saturating_add(1),
                ));
                let woven = corridor_weave(length, role, &mut local, sweep_hi, z_cap)?;
                out.extend(woven);
            }
            other => out.push(other),
        }
    }
    plan.segs = out;
    Ok(())
}

fn advance_seg(x: f64, z: f64, h: f64, seg: Seg) -> (f64, f64, f64) {
    match seg {
        Seg::Line { length, .. } => (x + length * h.cos(), z + length * h.sin(), h),
        Seg::Arc { radius, angle, .. } => {
            let (nx, nz, nh) = sample_arc(x, z, h, radius, angle, radius * angle.abs());
            (nx, nz, nh)
        }
    }
}

/// Walk `piece` from `(x0, z0, h0)`; returns end pose and peak `|z|`.
fn walk_piece(piece: &[Seg], x0: f64, z0: f64, h0: f64) -> (f64, f64, f64, f64) {
    let mut x = x0;
    let mut z = z0;
    let mut h = h0;
    let mut peak = z0.abs();
    for &seg in piece {
        if let Seg::Arc { radius, angle, .. } = seg
            && h * (h + angle) < 0.0
        {
            let (_, mid_z, _) = sample_arc(x, z, h, radius, angle, radius * h.abs());
            peak = peak.max(mid_z.abs());
        }
        (x, z, h) = advance_seg(x, z, h, seg);
        peak = peak.max(z.abs());
    }
    (x, z, h, peak)
}

fn return_jog_params(abs_z: f64, sweep_hi: f64) -> Option<(f64, f64)> {
    if abs_z < 1.0e-9 {
        return None;
    }
    let denom = 2.0 * (1.0 - sweep_hi.cos());
    let r = (abs_z / denom).max(WEAVE_RADIUS_MIN_M);
    let c = (1.0 - abs_z / (2.0 * r)).clamp(-1.0, 1.0);
    let s = c.acos();
    if s < 1.0e-4 {
        return None;
    }
    Some((r, s))
}

/// Symmetric 2-arc jog that returns lateral offset `z` to the spine.
fn return_jog_for_z(z: f64, sweep_hi: f64, role: Role) -> Option<(Vec<Seg>, f64)> {
    let sign_z = z.signum();
    let abs_z = z.abs();
    let (r, s) = return_jog_params(abs_z, sweep_hi)?;
    if s > sweep_hi + 1.0e-6 {
        return None;
    }
    let jog = [
        Seg::arc(r, -sign_z * s, role),
        Seg::arc(r, sign_z * s, role),
    ];
    let (dx, z1, h1, _) = walk_piece(&jog, 0.0, z, 0.0);
    if z1.abs() < 1.0e-4 && angle_diff(h1, 0.0).abs() < 1.0e-4 {
        Some((jog.to_vec(), dx))
    } else {
        None
    }
}

fn return_min_dx(abs_z: f64, sweep_hi: f64) -> f64 {
    let Some((r, s)) = return_jog_params(abs_z, sweep_hi) else {
        return 0.0;
    };
    2.0 * r * s.sin()
}

fn pick_dir(local: &mut Stream, z: f64, z_cap: f64, dir_hint: f64) -> f64 {
    let mut dir = if local.coin() { 1.0 } else { -1.0 };
    if z.abs() > 0.65 * z_cap {
        let toward = -z.signum();
        if toward != 0.0 && local.f64() < 0.75 {
            dir = toward;
        }
    }
    if dir_hint != 0.0 && local.f64() < 0.15 {
        dir = dir_hint;
    }
    dir
}

fn piece_fits(z: f64, h: f64, piece: &[Seg], z_cap: f64) -> bool {
    let (_, _, h1, peak) = walk_piece(piece, 0.0, z, h);
    peak <= z_cap + 1.0e-6
        && angle_diff(h1, 0.0).abs() < 1.0e-4
        && angle_diff(h, 0.0).abs() < 1.0e-4
}

fn sample_straight_len(local: &mut Stream) -> f64 {
    let u = local.f64();
    if u < 0.35 {
        local.range(22.0, 55.0)
    } else if u < 0.80 {
        local.range(55.0, 115.0)
    } else {
        local.range(115.0, 175.0)
    }
}

fn try_s_jog(
    local: &mut Stream,
    z: f64,
    h: f64,
    z_cap: f64,
    sweep_hi: f64,
    dir_hint: f64,
    role: Role,
) -> Option<(Vec<Seg>, f64)> {
    for _ in 0..14 {
        let mut dir = pick_dir(local, z, z_cap, dir_hint);
        let r1 = local.range(20.0, 54.0);
        let r2 = local.range(20.0, 54.0);
        let s = local.range(0.18, sweep_hi);
        let d_diag = if local.f64() < 0.30 {
            local.range(6.0, 18.0)
        } else {
            0.0
        };
        let mut segs = vec![Seg::arc(r1, dir * s, role), Seg::arc(r2, -dir * s, role)];
        if d_diag > 1.0e-6 {
            segs.insert(1, Seg::line(d_diag, role));
        }
        if !piece_fits(z, h, &segs, z_cap) {
            dir = -dir.signum();
            segs = vec![Seg::arc(r1, dir * s, role), Seg::arc(r2, -dir * s, role)];
            if d_diag > 1.0e-6 {
                segs.insert(1, Seg::line(d_diag, role));
            }
            if !piece_fits(z, h, &segs, z_cap) {
                continue;
            }
        }
        return Some((segs, dir));
    }
    None
}

fn try_chicane(
    local: &mut Stream,
    z: f64,
    h: f64,
    z_cap: f64,
    sweep_hi: f64,
    dir_hint: f64,
    role: Role,
) -> Option<(Vec<Seg>, f64)> {
    for _ in 0..14 {
        let mut dir = pick_dir(local, z, z_cap, dir_hint);
        let r1 = local.range(19.0, 50.0);
        let r2 = local.range(19.0, 50.0);
        let r3 = local.range(19.0, 50.0);
        let s1 = local.range(0.20, sweep_hi);
        let s2 = local.range(0.20, sweep_hi);
        let d1 = if local.f64() < 0.30 {
            local.range(6.0, 15.0)
        } else {
            0.0
        };
        let d2 = if local.f64() < 0.30 {
            local.range(6.0, 15.0)
        } else {
            0.0
        };
        let mut segs = vec![
            Seg::arc(r1, dir * s1, role),
            Seg::arc(r2, -dir * (s1 + s2), role),
            Seg::arc(r3, dir * s2, role),
        ];
        if d2 > 1.0e-6 {
            segs.insert(2, Seg::line(d2, role));
        }
        if d1 > 1.0e-6 {
            segs.insert(1, Seg::line(d1, role));
        }
        if !piece_fits(z, h, &segs, z_cap) {
            dir = -dir.signum();
            segs = vec![
                Seg::arc(r1, dir * s1, role),
                Seg::arc(r2, -dir * (s1 + s2), role),
                Seg::arc(r3, dir * s2, role),
            ];
            if d2 > 1.0e-6 {
                segs.insert(2, Seg::line(d2, role));
            }
            if d1 > 1.0e-6 {
                segs.insert(1, Seg::line(d1, role));
            }
            if !piece_fits(z, h, &segs, z_cap) {
                continue;
            }
        }
        return Some((segs, dir));
    }
    None
}

fn try_turn(
    local: &mut Stream,
    z: f64,
    h: f64,
    z_cap: f64,
    sweep_hi: f64,
    dir_hint: f64,
    role: Role,
) -> Option<(Vec<Seg>, f64)> {
    if local.f64() < 0.45 {
        try_chicane(local, z, h, z_cap, sweep_hi, dir_hint, role)
    } else {
        try_s_jog(local, z, h, z_cap, sweep_hi, dir_hint, role)
    }
}

fn try_compact_turn(
    local: &mut Stream,
    z: f64,
    h: f64,
    z_cap: f64,
    role: Role,
) -> Option<(Vec<Seg>, f64)> {
    let dir = -z.signum();
    if dir == 0.0 {
        return None;
    }
    for _ in 0..10 {
        let r1 = local.range(20.0, 30.0);
        let r2 = local.range(20.0, 30.0);
        let s = local.range(0.18, 0.38);
        let segs = vec![Seg::arc(r1, dir * s, role), Seg::arc(r2, -dir * s, role)];
        if piece_fits(z, h, &segs, z_cap) {
            return Some((segs, dir));
        }
    }
    None
}

fn append_segs(segs: &mut Vec<Seg>, piece: &[Seg]) {
    for &seg in piece {
        let role = seg.role();
        if let Some(len) = seg.line_length()
            && let Some(Seg::Line {
                length: last_len,
                role: last_role,
            }) = segs.last_mut()
            && *last_role == role
        {
            *last_len += len;
        } else if let Some(len) = seg.line_length() {
            segs.push(Seg::line(len, role));
        } else {
            segs.push(seg);
        }
    }
}

fn current_pose(segs: &[Seg]) -> (f64, f64, f64) {
    end_pose(segs, 0.0)
}

fn corridor_weave(
    length: f64,
    role: Role,
    local: &mut Stream,
    sweep_hi: f64,
    z_cap: f64,
) -> Result<Vec<Seg>, String> {
    let mut segs: Vec<Seg> = Vec::new();
    let mut after_straight = false;
    let mut last_dir = 0.0_f64;

    loop {
        let (x, z, h) = current_pose(&segs);
        if x + 1.0e-3 >= length {
            break;
        }
        let remaining = length - x;
        let want_turn = if after_straight {
            true
        } else if segs.is_empty() {
            local.f64() < 0.35
        } else {
            local.f64() >= 0.76
        };

        if want_turn {
            let mut placed = false;
            for attempt in 0..18 {
                let candidate = if attempt >= 12 {
                    try_compact_turn(local, z, h, z_cap, role)
                } else {
                    try_turn(local, z, h, z_cap, sweep_hi, last_dir, role)
                };
                let Some((piece, dir)) = candidate else {
                    break;
                };
                let (x1, z1, h1, _) = walk_piece(&piece, x, z, h);
                let need_return = return_min_dx(z1.abs(), sweep_hi);
                if x1 + need_return > length - 1.0e-3 {
                    continue;
                }
                if angle_diff(h1, 0.0).abs() > 1.0e-4 {
                    continue;
                }
                append_segs(&mut segs, &piece);
                last_dir = dir;
                after_straight = false;
                placed = true;
                break;
            }
            if placed {
                continue;
            }
            if after_straight {
                break;
            }
        }

        let need_return = return_min_dx(z.abs(), sweep_hi);
        let max_line = (length - x - need_return - 1.0e-3).max(0.0);
        if max_line < 1.0e-3 {
            break;
        }
        let mut straight_cap = sample_straight_len(local).min(175.0);
        if remaining > MAX_TRAIL_STRAIGHT_M + 1.0e-3 {
            straight_cap = straight_cap.min(MAX_TRAIL_STRAIGHT_M * 0.85);
        }
        let line_len = straight_cap.min(max_line);
        if line_len < 12.0 {
            if let Some((piece, dir)) = try_turn(local, z, h, z_cap, sweep_hi, last_dir, role) {
                let (x1, z1, h1, _) = walk_piece(&piece, x, z, h);
                let need_return = return_min_dx(z1.abs(), sweep_hi);
                if x1 + need_return <= length - 1.0e-3 && angle_diff(h1, 0.0).abs() < 1.0e-4 {
                    append_segs(&mut segs, &piece);
                    last_dir = dir;
                    after_straight = false;
                    continue;
                }
            }
            break;
        }
        append_segs(&mut segs, &[Seg::line(line_len, role)]);
        after_straight = true;
    }

    let (x, z, h) = current_pose(&segs);
    if z.abs() > 1.0e-6 || angle_diff(h, 0.0).abs() > 1.0e-4 {
        if angle_diff(h, 0.0).abs() > 1.0e-4 {
            return Err(format!(
                "cannot return to spine with heading {h:.4} rad at z={z:.4}"
            ));
        }
        let Some((jog, jog_dx)) = return_jog_for_z(z, sweep_hi, role) else {
            return Err(format!(
                "could not close lateral offset z={z:.4} on {length:.1} m chord"
            ));
        };
        if x + jog_dx > length + 1.0e-3 {
            return Err(format!(
                "return jog needs {jog_dx:.2} m but only {:.2} m remain on {length:.1} m chord",
                length - x
            ));
        }
        append_segs(&mut segs, &jog);
    }

    let (end_x, _end_z, _end_h) = current_pose(&segs);
    let rem = length - end_x;
    if rem > 1.0e-4 {
        if rem > MAX_TRAIL_STRAIGHT_M + 1.0e-3 {
            return Err(format!(
                "woven tail straight {rem:.1} m exceeds MAX_TRAIL_STRAIGHT_M on {length:.1} m chord"
            ));
        }
        if let Some(Seg::Line {
            length: last_len,
            role: last_role,
        }) = segs.last()
            && *last_role == role
            && *last_len + rem > MAX_TRAIL_STRAIGHT_M + 1.0e-3
        {
            return Err(format!(
                "merging {rem:.1} m tail would exceed MAX_TRAIL_STRAIGHT_M on {length:.1} m chord"
            ));
        }
        append_segs(&mut segs, &[Seg::line(rem, role)]);
    }

    let (end_x, end_z, end_h) = current_pose(&segs);
    if end_z.abs() > 1.0e-3 {
        return Err(format!("weave end z={end_z:.6}"));
    }
    if angle_diff(end_h, 0.0).abs() > 1.0e-4 {
        return Err(format!("weave end heading={end_h:.6}"));
    }
    if (end_x - length).abs() > 1.0e-3 {
        return Err(format!("weave end x={end_x:.4} vs length {length:.4}"));
    }
    for seg in &segs {
        if let Some(angle) = seg.angle()
            && angle.abs() < 1.0e-4
        {
            return Err("degenerate arc in weave".to_string());
        }
    }
    Ok(segs)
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

#[cfg(test)]
#[must_use]
fn distinct_arc_radii(segs: &[Seg]) -> usize {
    let mut radii = Vec::new();
    for seg in segs {
        if let Some(r) = seg.radius() {
            let rounded = (r * 10.0).round() / 10.0;
            if !radii.iter().any(|v: &f64| (*v - rounded).abs() < 0.5) {
                radii.push(rounded);
            }
        }
    }
    radii.len()
}

#[cfg(test)]
fn turn_directions_non_alternating(segs: &[Seg]) -> bool {
    let signs: Vec<f64> = segs
        .iter()
        .filter_map(|seg| seg.angle().map(|a| a.signum()))
        .collect();
    if signs.len() < 3 {
        return true;
    }
    let mut same_adjacent = 0;
    for w in signs.windows(2) {
        if w[0] == w[1] {
            same_adjacent += 1;
        }
    }
    same_adjacent > 0 || {
        let mut alt = true;
        for w in signs.windows(2) {
            if w[0] == 0.0 || w[1] == 0.0 || w[0] != -w[1] {
                alt = false;
                break;
            }
        }
        !alt
    }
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

    fn weave_chord(length: f64, role: Role) -> Vec<Seg> {
        let mut local = Stream::new(42);
        corridor_weave(length, role, &mut local, SWEEP_HI, Z_CAP_SCALE).expect("weave")
    }

    #[test]
    fn weave_straight_length_and_closure() {
        for &length in &[60.0, 120.0, 620.0, 956.0, 2_000.0] {
            let segs = weave_chord(length, Role::Valley);
            let (x, z, h) = end_pose(&segs, 0.0);
            assert!(z.abs() < 1.0e-3, "z={z} at {length}");
            assert!(angle_diff(h, 0.0).abs() < 1.0e-4);
            assert!((x - length).abs() < 1.0e-3);
            assert!(horiz(&segs) > length * 0.98);
            let longest = longest_non_flat_line(&segs);
            if length >= 80.0 {
                assert!(
                    longest > WEAVE_STRAIGHT_MIN_M - 1.0,
                    "longest {longest} at {length}"
                );
            }
            assert!(
                longest <= MAX_TRAIL_STRAIGHT_M + 1.0,
                "longest {longest} at {length}"
            );
        }
    }

    #[test]
    fn weave_mix_and_variety() {
        let segs = weave_chord(956.0, Role::Valley);
        let arc_frac = arc_length_fraction(&segs);
        assert!((0.25..=0.50).contains(&arc_frac), "arc fraction {arc_frac}");
        assert!(distinct_arc_radii(&segs) >= 3, "need varied radii");
        assert!(
            turn_directions_non_alternating(&segs),
            "turns should not strictly alternate"
        );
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
        let longest = longest_non_flat_line(&plan.segs);
        assert!(
            longest > WEAVE_STRAIGHT_MIN_M,
            "expected mixed straights, got {longest}"
        );
        assert!(longest <= MAX_TRAIL_STRAIGHT_M + 1.0);
        let arc_frac = arc_length_fraction(&plan.segs);
        assert!((0.20..=0.50).contains(&arc_frac), "arc fraction {arc_frac}");
    }
}
