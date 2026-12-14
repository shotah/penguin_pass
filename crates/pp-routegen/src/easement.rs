//! Compound 3-arc corner easements that preserve exact entry/exit tangents and loop closure.
//!
//! Pure circular arcs jump instantaneously from curvature `0` on a straight to
//! `1 / R` at the tangent point. Replacing a tight arc `(R, θ)` with a symmetric
//! 3-arc compound curve `(R_e, θ_e) -> (R_a, θ_a) -> (R_e, θ_e)` where
//! `2 θ_e + θ_a = θ` and `R_e >= 2.0 * R_a` smooths the curvature ramp so the
//! chase camera and rider lean transition cleanly into and out of bends.
//!
//! ## Exact closure identity
//!
//! Let `α = |θ|`, `u = α / 2`, `α_a = α - 2 α_e`, and `v = α_a / 2`. Both the
//! forward and lateral displacements of `(Δt, arc(R, θ), Δt)` equal those of
//! `(arc(R_e, θ_e), arc(R_a, θ_a), arc(R_e, θ_e))` if and only if:
//!
//! ```text
//! R_e * sin(u) + (R_a - R_e) * sin(v) = Δt * cos(u) + R * sin(u)
//! ```
//!
//! When `cos(u)` is positive and flanking straights can spare `Δt`, keeping
//! `R_a = R` solves `Δt` in closed form with zero position error and zero
//! heading error. Near `180°` hairpins (where `cos(u) ≈ 0`) or when flanking
//! straights are short, setting `Δt` to the available margin (down to `0`) and
//! solving for `R_a` and `R_e = ratio * R_a` likewise preserves exact start and
//! end poses to floating-point precision.

use crate::geom::{Role, Seg, closure_error};

/// Maximum easement arc radius recognized by `pp_course::lint` (`<= 400 m`).
const MAX_EASEMENT_RADIUS_M: f64 = 395.0;

/// Maximum transition sweep when the easement arc itself is under `100 m`, so
/// the easement arc never triggers the `>= 35 deg` tight-corner lint rule.
const MAX_TIGHT_EASEMENT_SWEEP_RAD: f64 = 33.0 * std::f64::consts::PI / 180.0;

/// Parameters controlling compound corner easing.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct EasementConfig {
    /// Arcs tighter than this radius (in metres) are eased.
    pub tight_threshold_m: f64,
    /// Minimum absolute sweep angle (in radians) for an arc to be eased.
    pub min_sweep_rad: f64,
    /// Target ratio `R_e / R_a` for the flanking easement arcs (`>= 2.0`).
    pub radius_ratio: f64,
    /// Fraction of the total bend sweep assigned to each transition arc (`0.12..=0.25`).
    pub transition_fraction: f64,
    /// Minimum remaining length on a non-flat straight after tangent shortening, in metres.
    pub min_remaining_line_m: f64,
    /// Minimum remaining length on a `Role::Flat` straight piece after shortening, in metres.
    pub min_flat_side_m: f64,
    /// Minimum allowable apex radius `R_a` if the apex must tighten to fit available margin.
    pub min_apex_radius_m: f64,
}

impl Default for EasementConfig {
    fn default() -> Self {
        Self {
            tight_threshold_m: 120.0,
            min_sweep_rad: 30.0_f64.to_radians(),
            radius_ratio: 2.2,
            transition_fraction: 0.18,
            min_remaining_line_m: 15.0,
            min_flat_side_m: 80.0,
            min_apex_radius_m: 26.0,
        }
    }
}

/// Solved 3-arc compound bend replacing one circular arc and shortening each
/// flanking straight by [`Self::tangent_shorten_m`].
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CompoundArc {
    /// Radius of the symmetric entry and exit easement arcs, in metres.
    pub entry_radius_m: f64,
    /// Signed sweep of each entry/exit easement arc, in radians.
    pub entry_angle_rad: f64,
    /// Radius of the central apex arc, in metres.
    pub apex_radius_m: f64,
    /// Signed sweep of the central apex arc, in radians.
    pub apex_angle_rad: f64,
    /// Exact length subtracted from BOTH flanking straights, in metres.
    pub tangent_shorten_m: f64,
}

impl CompoundArc {
    /// Expand this compound bend into three [`Seg::Arc`] pieces with `role`.
    #[must_use]
    pub fn to_segs(self, role: Role) -> [Seg; 3] {
        [
            Seg::arc(self.entry_radius_m, self.entry_angle_rad, role),
            Seg::arc(self.apex_radius_m, self.apex_angle_rad, role),
            Seg::arc(self.entry_radius_m, self.entry_angle_rad, role),
        ]
    }
}

/// Compute an exact symmetric 3-arc compound easement for `(radius_m, angle_rad)`.
///
/// `max_shorten_m` is the maximum length that may be subtracted from **each**
/// flanking straight. Pass `0.0` when the bend does not sit between two
/// straights (or when straight shortening is disallowed).
///
/// Returns `None` if no valid compound curve satisfies `R_e >= 2.0 * R_a`,
/// `R_e <= 395 m`, and `R_a >= config.min_apex_radius_m`.
#[must_use]
pub fn solve_compound_arc(
    radius_m: f64,
    angle_rad: f64,
    max_shorten_m: f64,
    config: &EasementConfig,
) -> Option<CompoundArc> {
    let alpha = angle_rad.abs();
    if !radius_m.is_finite()
        || !alpha.is_finite()
        || radius_m <= 0.0
        || alpha < 1.0e-4
        || alpha >= std::f64::consts::TAU - 1.0e-4
    {
        return None;
    }

    let dir = if angle_rad >= 0.0 { 1.0 } else { -1.0 };
    let u = 0.5 * alpha;
    let sin_u = u.sin();
    let cos_u = u.cos();
    if sin_u <= 1.0e-6 {
        return None;
    }

    let base_ratio = config.radius_ratio.max(2.0);
    let frac = config.transition_fraction.clamp(0.12, 0.25);

    // Try the configured ratio first, then fall back to 2.0 if needed to keep
    // R_e <= 395 m or R_a above the radius floor.
    let candidate_ratios = [base_ratio, 2.0];
    for &ratio in &candidate_ratios {
        // Compute transition sweep alpha_e; cap under 33 deg if R_e could be < 100 m
        // so the easement arc itself never triggers the corner-easement linter rule.
        let mut alpha_e = alpha * frac;
        let est_re = ratio * radius_m;
        if est_re < 105.0 && alpha_e > MAX_TIGHT_EASEMENT_SWEEP_RAD {
            alpha_e = MAX_TIGHT_EASEMENT_SWEEP_RAD;
        }
        let alpha_a = alpha - 2.0 * alpha_e;
        if alpha_e < 1.0e-4 || alpha_a < 1.0e-4 {
            continue;
        }
        let v = 0.5 * alpha_a;
        let sin_v = v.sin();

        // Mode A: keep R_a = radius_m and shorten flanking straights by delta_t.
        let r_e_keep = ratio * radius_m;
        if cos_u > 0.08 && r_e_keep <= MAX_EASEMENT_RADIUS_M && radius_m >= config.min_apex_radius_m
        {
            let delta_t = (r_e_keep - radius_m) * (sin_u - sin_v) / cos_u;
            if delta_t >= 0.0 && delta_t <= max_shorten_m + 1.0e-9 {
                let delta_t = delta_t.min(max_shorten_m.max(0.0));
                // Re-solve R_a with the clamped delta_t so closure is exact to machine precision.
                if let Some(solved) = solve_given_delta_t(
                    radius_m,
                    dir,
                    alpha_e,
                    alpha_a,
                    sin_u,
                    cos_u,
                    sin_v,
                    ratio,
                    delta_t,
                    config.min_apex_radius_m,
                ) {
                    return Some(solved);
                }
            }
        }

        // Mode B: use available straight margin (or 0.0 for near-180 deg hairpins)
        // and solve for R_a and R_e = ratio * R_a directly.
        let delta_t = if cos_u > 0.08 {
            max_shorten_m.max(0.0)
        } else {
            0.0
        };
        if let Some(solved) = solve_given_delta_t(
            radius_m,
            dir,
            alpha_e,
            alpha_a,
            sin_u,
            cos_u,
            sin_v,
            ratio,
            delta_t,
            config.min_apex_radius_m,
        ) {
            return Some(solved);
        }
    }

    None
}

#[allow(clippy::too_many_arguments)]
fn solve_given_delta_t(
    radius_m: f64,
    dir: f64,
    alpha_e: f64,
    alpha_a: f64,
    sin_u: f64,
    cos_u: f64,
    sin_v: f64,
    ratio: f64,
    delta_t: f64,
    min_apex_radius_m: f64,
) -> Option<CompoundArc> {
    let k = ratio * sin_u + (1.0 - ratio) * sin_v;
    if k <= 1.0e-6 {
        return None;
    }
    let rhs = radius_m * sin_u + delta_t * cos_u;
    if rhs <= 0.0 {
        return None;
    }
    let r_a = rhs / k;
    let r_e = ratio * r_a;

    if !r_a.is_finite() || !r_e.is_finite() {
        return None;
    }
    if r_a + 1.0e-6 < min_apex_radius_m || r_e > MAX_EASEMENT_RADIUS_M {
        return None;
    }
    if r_e < 100.0 && alpha_e >= 34.5_f64.to_radians() {
        return None;
    }

    Some(CompoundArc {
        entry_radius_m: r_e,
        entry_angle_rad: dir * alpha_e,
        apex_radius_m: r_a,
        apex_angle_rad: dir * alpha_a,
        tangent_shorten_m: delta_t,
    })
}

/// Upgrade tight circular arcs in `segs` into smooth 3-arc compound easements.
///
/// Any arc with `radius < tight_threshold_m` and `|angle| >= min_sweep_rad`
/// that is not already flanked on both sides by wider same-sign arcs is
/// replaced with `(R_e, θ_e) -> (R_a, θ_a) -> (R_e, θ_e)` using default
/// [`EasementConfig`] settings (`R_e = 2.2 * R_a`, `18%` transition sweep).
///
/// Bends whose flanking straights cannot absorb the tangent shortening (and
/// cannot be eased in-place without dropping below the apex radius floor) are
/// left unchanged. Loop closure is preserved to `< 1e-6 m`.
#[must_use]
pub fn apply_easements(segs: &[Seg], tight_threshold_m: f64, min_sweep_rad: f64) -> Vec<Seg> {
    let config = EasementConfig {
        tight_threshold_m,
        min_sweep_rad,
        ..EasementConfig::default()
    };
    apply_easements_with_config(segs, &config)
}

/// Upgrade tight circular arcs in `segs` into 3-arc compound easements with an
/// explicit [`EasementConfig`].
#[must_use]
pub fn apply_easements_with_config(segs: &[Seg], config: &EasementConfig) -> Vec<Seg> {
    let n = segs.len();
    if n == 0 {
        return Vec::new();
    }

    let (gap, herr) = closure_error(segs, 0.0);
    let closed = gap < 1.0e-2 && herr < 1.0e-3;

    let prev_of = |i: usize| -> Option<usize> {
        if i > 0 {
            Some(i - 1)
        } else if closed {
            Some(n - 1)
        } else {
            None
        }
    };
    let next_of = |i: usize| -> Option<usize> {
        if i + 1 < n {
            Some(i + 1)
        } else if closed {
            Some(0)
        } else {
            None
        }
    };

    let has_easement_neighbor = |idx: Option<usize>, radius: f64, sign: f64| -> bool {
        let Some(j) = idx else {
            return false;
        };
        let Seg::Arc {
            radius: r2,
            angle: a2,
            ..
        } = segs[j]
        else {
            return false;
        };
        let s2 = if a2 >= 0.0 { 1.0 } else { -1.0 };
        s2 * sign > 0.0 && r2 > radius && r2 <= 400.0
    };

    // Identify which arcs need easing.
    let mut needs_ease = vec![false; n];
    for (i, seg) in segs.iter().enumerate() {
        let Seg::Arc { radius, angle, .. } = *seg else {
            continue;
        };
        if radius >= config.tight_threshold_m || angle.abs() < config.min_sweep_rad {
            continue;
        }
        let sign = if angle >= 0.0 { 1.0 } else { -1.0 };
        if has_easement_neighbor(prev_of(i), radius, sign)
            && has_easement_neighbor(next_of(i), radius, sign)
        {
            continue;
        }
        needs_ease[i] = true;
    }

    // Count how many eased arcs touch each straight so shared straights split
    // their available margin fairly between both ends.
    let mut line_claims = vec![0u8; n];
    for (i, &want) in needs_ease.iter().enumerate() {
        if !want {
            continue;
        }
        if let (Some(p), Some(nx)) = (prev_of(i), next_of(i))
            && matches!(segs[p], Seg::Line { .. })
            && matches!(segs[nx], Seg::Line { .. })
        {
            line_claims[p] = line_claims[p].saturating_add(1);
            line_claims[nx] = line_claims[nx].saturating_add(1);
        }
    }

    // Working copy of straight lengths after tangent shortening.
    let mut line_lengths: Vec<f64> = segs
        .iter()
        .map(|s| match *s {
            Seg::Line { length, .. } => length,
            Seg::Arc { .. } => 0.0,
        })
        .collect();

    let min_floor_for = |seg: Seg| -> f64 {
        match seg {
            Seg::Line {
                role: Role::Flat, ..
            } => config.min_flat_side_m,
            Seg::Line { .. } => config.min_remaining_line_m,
            Seg::Arc { .. } => 0.0,
        }
    };

    let mut replacements: Vec<Option<CompoundArc>> = vec![None; n];

    for i in 0..n {
        if !needs_ease[i] {
            continue;
        }
        let Seg::Arc { radius, angle, .. } = segs[i] else {
            continue;
        };

        let p_opt = prev_of(i);
        let nx_opt = next_of(i);
        let both_lines = match (p_opt, nx_opt) {
            (Some(p), Some(nx)) if p != nx => {
                matches!(segs[p], Seg::Line { .. }) && matches!(segs[nx], Seg::Line { .. })
            }
            _ => false,
        };

        let max_shorten = if both_lines {
            let p = p_opt.unwrap();
            let nx = nx_opt.unwrap();
            let spare_p = (line_lengths[p] - min_floor_for(segs[p])).max(0.0)
                / f64::from(line_claims[p].max(1));
            let spare_nx = (line_lengths[nx] - min_floor_for(segs[nx])).max(0.0)
                / f64::from(line_claims[nx].max(1));
            spare_p.min(spare_nx)
        } else {
            0.0
        };

        if let Some(compound) = solve_compound_arc(radius, angle, max_shorten, config) {
            if both_lines && compound.tangent_shorten_m > 0.0 {
                let p = p_opt.unwrap();
                let nx = nx_opt.unwrap();
                line_lengths[p] -= compound.tangent_shorten_m;
                line_lengths[nx] -= compound.tangent_shorten_m;
            }
            replacements[i] = Some(compound);
        }
    }

    let mut out = Vec::with_capacity(n + replacements.iter().flatten().count() * 2);
    for (i, seg) in segs.iter().copied().enumerate() {
        if let Some(compound) = replacements[i] {
            out.extend_from_slice(&compound.to_segs(seg.role()));
        } else if let Seg::Line { role, .. } = seg {
            out.push(Seg::line(line_lengths[i], role));
        } else {
            out.push(seg);
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use std::f64::consts::{FRAC_PI_2, PI};
    use std::str::FromStr;

    use pp_course::{Course, lint_course};
    use serde_json::{Value, json};

    use super::*;
    use crate::geom::{end_pose, horiz};

    fn to_course(name: &str, segs: &[Seg]) -> Course {
        let total_h = horiz(segs);
        let seg_json: Vec<Value> = segs
            .iter()
            .map(|s| match *s {
                Seg::Line { length, .. } => json!({"type": "line", "length_m": length}),
                Seg::Arc { radius, angle, .. } => {
                    json!({"type": "arc", "radius_m": radius, "angle_rad": angle})
                }
            })
            .collect();
        let doc = json!({
            "name": name,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": seg_json,
            "grade": [{"type": "hold", "length_m": total_h, "grade_pct": 0.0}],
        });
        Course::from_str(&doc.to_string()).expect("course parses")
    }

    #[test]
    fn single_bend_replacement_matches_exact_pose() {
        let cfg = EasementConfig::default();
        for &(r, deg) in &[
            (60.0, 90.0_f64),
            (45.0, -75.0),
            (80.0, 50.0),
            (55.0, 145.0),
            (50.0, 180.0),
            (42.0, -180.0),
        ] {
            let angle = deg.to_radians();
            let orig = [
                Seg::line(200.0, Role::Valley),
                Seg::arc(r, angle, Role::Valley),
                Seg::line(200.0, Role::Valley),
            ];
            let compound = solve_compound_arc(r, angle, 150.0, &cfg).expect("solves");
            assert!(
                compound.entry_radius_m >= 2.0 * compound.apex_radius_m - 1.0e-9,
                "ratio too small: {} / {}",
                compound.entry_radius_m,
                compound.apex_radius_m
            );
            assert!(compound.entry_radius_m <= 400.0);
            assert!(compound.apex_radius_m >= cfg.min_apex_radius_m - 1.0e-9);

            let mut eased = vec![Seg::line(200.0 - compound.tangent_shorten_m, Role::Valley)];
            eased.extend_from_slice(&compound.to_segs(Role::Valley));
            eased.push(Seg::line(200.0 - compound.tangent_shorten_m, Role::Valley));

            let (x0, z0, h0) = end_pose(&orig, 0.37);
            let (x1, z1, h1) = end_pose(&eased, 0.37);
            assert!(
                (x1 - x0).hypot(z1 - z0) < 1.0e-9,
                "pose mismatch for R={r}, deg={deg}: ({x0},{z0}) vs ({x1},{z1})"
            );
            assert!((h1 - h0).abs() < 1.0e-12);
        }
    }

    #[test]
    fn easements_preserve_closed_loop_and_eliminate_corner_warnings() {
        // Rounded non-convex closed loop with tight 55-80 m corners that trigger
        // `corner-easement` warnings before easing.
        let r = 65.0;
        let segs = vec![
            Seg::line(200.0, Role::Flat),
            Seg::arc(r, FRAC_PI_2, Role::Valley),
            Seg::line(260.0, Role::Valley),
            Seg::arc(r, -FRAC_PI_2, Role::Valley),
            Seg::line(240.0, Role::Valley),
            Seg::arc(r, FRAC_PI_2, Role::Valley),
            Seg::line(260.0, Role::Valley),
            Seg::arc(r, FRAC_PI_2, Role::Valley),
            Seg::line(440.0 + 2.0 * r, Role::Valley),
            Seg::arc(r, FRAC_PI_2, Role::Valley),
            Seg::line(520.0 + 2.0 * r, Role::Valley),
            Seg::arc(r, FRAC_PI_2, Role::Valley),
            Seg::line(200.0, Role::Flat),
        ];
        // Verify original is closed (adjusting the two return sides exactly).
        let (x, z, h) = end_pose(&segs, 0.0);
        // Fix exact closure by adjusting the two long opposite sides.
        let mut closed = segs;
        closed[8] = Seg::line(440.0 + 2.0 * r + x, Role::Valley);
        closed[10] = Seg::line(520.0 + 2.0 * r + z, Role::Valley);
        let (gap0, herr0) = closure_error(&closed, 0.0);
        assert!(gap0 < 1.0e-9 && herr0 < 1.0e-9, "orig gap={gap0} h={h}");

        let before = lint_course(&to_course("Before Easement", &closed));
        assert!(
            before.findings.iter().any(|f| f.rule == "corner-easement"),
            "expected corner-easement warnings before easing"
        );

        let eased = apply_easements(&closed, 120.0, 30.0_f64.to_radians());
        let (gap1, herr1) = closure_error(&eased, 0.0);
        assert!(gap1 < 1.0e-6, "closure gap after easing: {gap1}");
        assert!(herr1 < 1.0e-9, "heading error after easing: {herr1}");

        let after = lint_course(&to_course("After Easement", &eased));
        assert!(
            !after.findings.iter().any(|f| f.rule == "corner-easement"),
            "expected zero corner-easement warnings, got: {:?}",
            after.findings
        );
    }

    #[test]
    fn hairpin_180_eases_with_zero_shortening_and_zero_warnings() {
        // Stadium with two 180-deg tight R=55 m hairpins.
        let segs = vec![
            Seg::line(150.0, Role::Flat),
            Seg::arc(55.0, PI, Role::Climb),
            Seg::line(300.0, Role::Descent),
            Seg::arc(55.0, PI, Role::Descent),
            Seg::line(150.0, Role::Flat),
        ];
        let eased = apply_easements(&segs, 120.0, 30.0_f64.to_radians());
        let (gap, herr) = closure_error(&eased, 0.0);
        assert!(gap < 1.0e-9 && herr < 1.0e-9, "gap={gap}, herr={herr}");
        let report = lint_course(&to_course("Eased Hairpins", &eased));
        assert!(
            !report.findings.iter().any(|f| f.rule == "corner-easement"),
            "unexpected corner-easement findings: {:?}",
            report.findings
        );
    }

    #[test]
    fn skips_short_straight_when_apex_would_breach_floor() {
        let cfg = EasementConfig {
            min_apex_radius_m: 50.0,
            ..EasementConfig::default()
        };
        let segs = vec![
            Seg::line(18.0, Role::Valley),
            Seg::arc(52.0, FRAC_PI_2, Role::Valley),
            Seg::line(18.0, Role::Valley),
        ];
        let out = apply_easements_with_config(&segs, &cfg);
        assert_eq!(out, segs);
    }
}
