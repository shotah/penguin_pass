//! Organic, lint-clean closed route generator (`generate_organic`).
//!
//! Unlike v1 [`crate::generate`] (whose output bytes remain permanently locked
//! for seed compatibility), [`generate_organic`] builds non-convex,
//! terrain-coherent routes designed against `docs/course-design.md`:
//!
//! - **Flat / Rolling / Desert:** non-convex closed loops with macro corridor
//!   S-meanders, varied straight lengths, mixed left/right turn balance
//!   (`minority_turn_fraction >= 0.25`), and 3-arc compound corner easements.
//! - **Mountain:** asymmetric, skewed-heading 2–3 hairpin clusters with varied
//!   radii separated by scenic traverses, an earned panoramic crest breather,
//!   and a fast flowing sweeping descent (never a parallel East-West comb).
//! - **Coupled grades:** varied [`ClimbPersonality`] archetypes with automatic
//!   uphill hairpin breathers and tight-descent pre-easing.
//! - **Quality gate:** every candidate is verified with
//!   [`pp_course::lint::lint_course`] and accepted only with zero errors.

use std::f64::consts::{PI, TAU};
use std::str::FromStr;

use pp_course::{Course, CourseKind, Severity, lint_course};

use crate::blueprint::{
    ClimbPersonality, CourseMeta, GradePlan, build_coupled_grade, emit_course_json, meander_bay,
    meander_wave,
};
use crate::easement::{EasementConfig, apply_easements_with_config};
use crate::error::RouteGenError;
use crate::generate::{GeneratedRoute, Placed, finish_json, fit_3d};
use crate::geom::{
    self, Role, Seg, angle_diff, closest_approach, closure_error, end_pose, flat_lengths,
    footprint, heading_at, horiz, min_radius, sample_xy,
};
use crate::grade;
use crate::plan::{self, Style};
use crate::rng::{self, Stream};
use crate::spec::{
    CENTERLINE_CLEARANCE_M, CLEARANCE_WINDOW_M, MAX_FOOTPRINT_FRACTION, MIN_FOOTPRINT_FRACTION,
    RouteSpec, TerrainParams, ascent_tolerance_m, trail_grade_params,
};
use crate::weave::{self, TRAIL_RADIUS_FLOOR_M};

/// Maximum organic attempts before returning [`RouteGenError::Exhausted`].
const ORGANIC_MAX_ATTEMPTS: u32 = 48;

/// Build a closed, organic, lint-clean course for `spec`.
///
/// The result parses with `Course::from_str`, matches `spec.distance_m` within
/// `1 m`, satisfies `pp_course::lint::lint_course` with **zero errors**, and is
/// deterministic for a given `RouteSpec`.
///
/// # Errors
///
/// Returns [`RouteGenError::Spec`] for an invalid spec or
/// [`RouteGenError::Exhausted`] if no candidate passes all geometry, ascent,
/// and lint checks.
pub fn generate_organic(spec: &RouteSpec) -> Result<GeneratedRoute, RouteGenError> {
    spec.validate()?;
    let params = spec.terrain.params();
    let grade_params = if spec.kind == CourseKind::Trail {
        trail_grade_params(params)
    } else {
        params
    };
    let style = Style::of(spec.terrain);

    let mut last = String::from("no attempt");
    for attempt in 0..ORGANIC_MAX_ATTEMPTS {
        let seed = rng::mix_attempt(spec.seed ^ 0x0A6A_1C00_5EED_0002, attempt);
        match try_organic_once(spec, &params, &grade_params, style, seed, attempt + 1) {
            Ok(route) => return Ok(route),
            Err(reason) => last = reason,
        }
    }
    Err(RouteGenError::Exhausted {
        attempts: ORGANIC_MAX_ATTEMPTS,
        last_reason: last,
    })
}

fn theme_for_style(style: Style) -> &'static str {
    match style {
        Style::Mountain => "alpine",
        Style::Desert => "desert",
        Style::Flat => "farmland",
        Style::Rolling => "alpine",
    }
}

fn try_organic_once(
    spec: &RouteSpec,
    params: &TerrainParams,
    grade_params: &TerrainParams,
    style: Style,
    seed: u64,
    attempts: u32,
) -> Result<GeneratedRoute, String> {
    let mut rng = Stream::new(seed);
    let h_target = spec.distance_m / 1.004;

    let (mut segs, h0) = match style {
        Style::Mountain => build_organic_mountain(&mut rng, h_target, params)?,
        Style::Flat | Style::Rolling | Style::Desert => {
            build_organic_non_mountain(&mut rng, h_target, params, style)?
        }
    };

    let h_raw = horiz(&segs);
    if !h_raw.is_finite() || h_raw <= 50.0 {
        return Err("organic plan collapsed".to_string());
    }
    geom::scale(&mut segs, h_target / h_raw);

    // On climbs, break any straight > 235 m after scaling with a gentle contour sweep so
    // simulated 200 W ride-time between visual beats stays brisk even on +9% pitches.
    if style == Style::Mountain {
        let mut paced = Vec::with_capacity(segs.len() + 8);
        let mut sign = 1.0_f64;
        for seg in segs {
            if let Seg::Line { length, role } = seg
                && role == Role::Climb
                && length > 235.0
            {
                let amp = (length * 0.16).clamp(32.0, 72.0);
                paced.extend(meander_wave(length, sign * amp, role));
                sign = -sign;
            } else {
                paced.push(seg);
            }
        }
        segs = paced;
    }

    // Ensure the start/finish flat stays >= 180 m after scaling.
    let (f1, f2) = flat_lengths(&segs);
    if f1 + f2 < 165.0 {
        return Err(format!("start flat {:.1} m too short", f1 + f2));
    }

    // Apply compound easements for road routes (and before trail weave).
    let radius_floor = params.switchback_radius_m.min(params.min_radius_m);
    let ease_cfg = EasementConfig {
        tight_threshold_m: 115.0,
        min_sweep_rad: 30.0_f64.to_radians(),
        radius_ratio: 2.2,
        transition_fraction: 0.18,
        min_remaining_line_m: 14.0,
        min_flat_side_m: 82.0,
        min_apex_radius_m: radius_floor.max(24.0),
    };
    segs = apply_easements_with_config(&segs, &ease_cfg);

    let mut trail_woven = false;
    if spec.kind == CourseKind::Trail {
        let base = segs.clone();
        let mut sweep_cap = 0.85;
        loop {
            let mut plan = plan::Plan {
                segs: base.clone(),
                h0,
            };
            weave::apply(&mut plan, seed, sweep_cap)?;
            let (gap, herr) = closure_error(&plan.segs, h0);
            if gap > 1.0e-4 || herr > 1.0e-6 {
                return Err(format!(
                    "trail weave broke closure (gap {gap:.6} m, heading {herr:.3e} rad)"
                ));
            }
            weave::radii_ok_trail(&plan.segs)?;
            match check_organic_shape(&plan.segs, h0, spec.distance_m, TRAIL_RADIUS_FLOOR_M) {
                Ok(()) => {
                    segs = plan.segs;
                    trail_woven = true;
                    break;
                }
                Err(reason) => {
                    sweep_cap *= 0.84;
                    if sweep_cap < 0.28 {
                        return Err(reason);
                    }
                }
            }
        }
    } else {
        check_organic_shape(&segs, h0, spec.distance_m, radius_floor)?;
    }

    // Re-scale close to h_target after easements/weave before grade fitting.
    let h_after = horiz(&segs);
    if (h_after - h_target).abs() > 1.0 {
        geom::scale(&mut segs, h_target / h_after);
    }

    // Pick a varied climb personality deterministically from rng.
    let personality = pick_personality(&mut rng, style);
    let target_ascent = params.ascent_per_km * spec.distance_m / 1000.0;
    let hills = pick_hill_count(spec.distance_m, target_ascent, style, &segs);

    let grade_plan = GradePlan {
        target_ascent_m: target_ascent,
        personality,
        max_up_grade_pct: grade_params.max_up_grade_pct,
        max_down_grade_pct: grade_params.max_down_grade_pct,
        max_grade_rate: grade_params.max_grade_rate,
        hills,
        ease_hairpins: true,
        ease_tight_descents: true,
        crest_breather_m: if style == Style::Mountain {
            135.0
        } else {
            110.0
        },
    };

    let mut spans = build_coupled_grade(&segs, &grade_plan)?;
    fit_3d(&mut segs, &mut spans, spec.distance_m)?;

    let check_floor = if spec.kind == CourseKind::Trail && trail_woven {
        TRAIL_RADIUS_FLOOR_M
    } else {
        radius_floor
    };
    check_organic_shape(&segs, h0, spec.distance_m, check_floor)?;

    let turn = rng.range(0.0, TAU);
    let meta = CourseMeta {
        theme: Some(theme_for_style(style)),
        ..CourseMeta::default()
    };

    let mut json = emit_course_json(spec.course_name(), &segs, &spans, h0, turn, &meta);
    let mut course = Course::from_str(&json).map_err(|err| err.to_string())?;

    if (course.length_m() - spec.distance_m).abs() > 0.4 {
        let k = spec.distance_m / course.length_m();
        geom::scale(&mut segs, k);
        grade::scale_lengths(&mut spans, k);
        grade::sync_length(&mut spans, horiz(&segs))?;
        check_organic_shape(&segs, h0, spec.distance_m, check_floor)?;
        json = emit_course_json(spec.course_name(), &segs, &spans, h0, turn, &meta);
        course = Course::from_str(&json).map_err(|err| err.to_string())?;
    }

    if (course.length_m() - spec.distance_m).abs() > 1.0 {
        return Err(format!("length is {:.3} m", course.length_m()));
    }

    let placed = finish_json(spec, Placed { json, course })?;

    // Check ascent tolerance.
    let ascent = f64::from(placed.course.total_ascent_m());
    let tol = ascent_tolerance_m(target_ascent);
    if target_ascent > 1.0 && (ascent - target_ascent).abs() > tol {
        return Err(format!(
            "ascent {ascent:.1} m vs target {target_ascent:.1} m (tol ±{tol:.1} m)"
        ));
    }

    // Quality gate: lint the final parsed course!
    let report = lint_course(&placed.course);
    if report.error_count() > 0 {
        let first_err = report
            .findings
            .iter()
            .find(|f| f.severity == Severity::Error)
            .map_or_else(
                || "lint error".to_string(),
                |f| format!("{}: {}", f.rule, f.message),
            );
        return Err(format!("lint failed: {first_err}"));
    }

    // Enforce organic non-convex turn balance (>= 0.25 on >= 3 km, >= 0.22 on 2 km).
    let min_minority = if spec.distance_m < 3_000.0 {
        0.22
    } else {
        0.25
    };
    if report.metrics.minority_turn_fraction < min_minority {
        return Err(format!(
            "minority turn share {:.1}% below {:.0}%",
            report.metrics.minority_turn_fraction * 100.0,
            min_minority * 100.0
        ));
    }

    // Never allow any anti-comb finding (error or warning) on organic routes.
    if report.findings.iter().any(|f| f.rule == "anti-comb") {
        return Err("candidate triggered anti-comb finding".to_string());
    }

    // On paved road routes, enforce zero corner-easement warnings.
    if spec.kind == CourseKind::Road && report.findings.iter().any(|f| f.rule == "corner-easement")
    {
        return Err("candidate has un-eased tight corner".to_string());
    }

    // Keep ride-time pacing lively (prefer <= 125 s dead stretch when possible).
    if report.metrics.max_dead_stretch_s > 135.0 {
        return Err(format!(
            "dead stretch {:.0} s exceeds organic target",
            report.metrics.max_dead_stretch_s
        ));
    }

    Ok(GeneratedRoute::from_parts(
        spec.clone(),
        placed.json,
        placed.course,
        attempts,
        min_radius(&segs),
    ))
}

fn pick_personality(rng: &mut Stream, style: Style) -> ClimbPersonality {
    match style {
        Style::Mountain => {
            let pool = [
                ClimbPersonality::Staircase,
                ClimbPersonality::Progressive,
                ClimbPersonality::FalseFlatWall,
                ClimbPersonality::SteadyTempo,
            ];
            pool[rng.index(pool.len() as u32) as usize]
        }
        Style::Rolling => {
            let pool = [
                ClimbPersonality::PunchyRollers,
                ClimbPersonality::Staircase,
                ClimbPersonality::Progressive,
                ClimbPersonality::SteadyTempo,
            ];
            pool[rng.index(pool.len() as u32) as usize]
        }
        Style::Desert => {
            let pool = [
                ClimbPersonality::FalseFlatWall,
                ClimbPersonality::Progressive,
                ClimbPersonality::SteadyTempo,
            ];
            pool[rng.index(pool.len() as u32) as usize]
        }
        Style::Flat => {
            let pool = [
                ClimbPersonality::PunchyRollers,
                ClimbPersonality::SteadyTempo,
                ClimbPersonality::Progressive,
            ];
            pool[rng.index(pool.len() as u32) as usize]
        }
    }
}

fn pick_hill_count(distance_m: f64, target_ascent: f64, style: Style, segs: &[Seg]) -> usize {
    let roles = geom::role_lengths(segs);
    match style {
        Style::Mountain => {
            if target_ascent <= 750.0 && roles.climb >= 250.0 && roles.descent >= 250.0 {
                1
            } else {
                (target_ascent / 680.0).ceil().clamp(2.0, 5.0) as usize
            }
        }
        Style::Desert => (distance_m / 4_500.0).round().clamp(1.0, 4.0) as usize,
        Style::Rolling => (distance_m / 2_000.0).round().clamp(1.0, 8.0) as usize,
        Style::Flat => (distance_m / 2_600.0).round().clamp(1.0, 6.0) as usize,
    }
}

fn check_organic_shape(
    segs: &[Seg],
    h0: f64,
    distance_m: f64,
    radius_floor_m: f64,
) -> Result<(), String> {
    let (gap, herr) = closure_error(segs, h0);
    if gap > 1.0e-4 || herr > 1.0e-6 {
        return Err(format!(
            "plan does not close (gap {gap:.6} m, heading {herr:.3e} rad)"
        ));
    }
    let radius = min_radius(segs);
    if radius + 1.0e-4 < radius_floor_m {
        return Err(format!(
            "radius {radius:.2} m is under the floor {radius_floor_m:.2} m"
        ));
    }
    let (flat1, flat2) = flat_lengths(segs);
    if flat1 + flat2 < 155.0 {
        return Err(format!("start straight is {:.1} m", flat1 + flat2));
    }
    let step = 4.0;
    let pts = sample_xy(segs, h0, step);
    let length = horiz(segs);
    let along_step = length / pts.len() as f64;
    let gap_m = closest_approach(&pts, along_step, length, CLEARANCE_WINDOW_M);
    if gap_m < CENTERLINE_CLEARANCE_M + 8.0 {
        return Err(format!("centerlines approach within {gap_m:.1} m"));
    }
    let (east, north) = footprint(&pts);
    let long = east.max(north);
    let short = east.min(north);
    if long > MAX_FOOTPRINT_FRACTION * distance_m {
        return Err(format!(
            "footprint {long:.0} m is too wide for {distance_m:.0} m"
        ));
    }
    if long < MIN_FOOTPRINT_FRACTION * distance_m {
        return Err(format!("footprint {long:.0} m is too tight"));
    }
    if short < 45.0 || long > short * 5.5 {
        return Err(format!("footprint {east:.0} by {north:.0} m is too skinny"));
    }
    Ok(())
}

// ============================================================================
// Non-mountain organic loop (Flat / Rolling / Desert)
// ============================================================================

fn build_organic_non_mountain(
    rng: &mut Stream,
    h_target: f64,
    params: &TerrainParams,
    style: Style,
) -> Result<(Vec<Seg>, f64), String> {
    let loop_sign = if rng.coin() { 1.0 } else { -1.0 };

    // Choose base polygon corner count so macro sides are substantial enough for
    // sweeping S-meanders without collapsing.
    let n = if h_target < 3_500.0 {
        5
    } else if h_target < 8_000.0 {
        5 + rng.index(2) as usize
    } else {
        6 + rng.index(3) as usize
    };

    // Sample base exterior turn angles summing to exact TAU, all same sign.
    let min_a = (TAU / n as f64) * 0.45;
    let max_a = (TAU / n as f64) * 1.55;
    let angles = sample_sum_angles(rng, n, min_a, max_a, TAU)
        .ok_or_else(|| "base angles failed".to_string())?;
    let angles: Vec<f64> = angles.into_iter().map(|a| a * loop_sign).collect();

    // Keep base corner radii crisp (<= 190 m) so corners register as >= 35 deg visual beats.
    let r_lo = (params.min_radius_m * 1.15).max(52.0);
    let r_hi = (params.min_radius_m * 2.15).clamp(r_lo + 15.0, 195.0);
    let radii: Vec<f64> = (0..n).map(|_| rng.range(r_lo, r_hi)).collect();

    // Size the base skeleton at ~80% of target length so macro meanders expand it cleanly.
    let skeleton_h = h_target * 0.80;
    let arc_sum: f64 = radii.iter().zip(&angles).map(|(r, a)| r * a.abs()).sum();
    let flat = (skeleton_h * 0.055).clamp(185.0, 420.0);
    let min_line = (skeleton_h * 0.03).clamp(55.0, 220.0);
    let line_budget = skeleton_h - arc_sum;
    if line_budget < flat + min_line * (n - 1) as f64 {
        return Err("base skeleton too tight for meanders".to_string());
    }

    let rest = sample_varied_lengths(rng, n - 1, line_budget - flat, min_line, 0.78)?;
    let mut lines = Vec::with_capacity(n);
    lines.push(flat);
    lines.extend(rest);

    let mut base = Vec::with_capacity(n * 2 + 1);
    base.push(Seg::line(lines[0] * 0.5, Role::Flat));
    for i in 0..n {
        base.push(Seg::arc(radii[i], angles[i], Role::Valley));
        if i + 1 == n {
            base.push(Seg::line(lines[0] * 0.5, Role::Flat));
        } else {
            base.push(Seg::line(lines[i + 1], Role::Valley));
        }
    }

    let h0 = 0.0;
    let max_line = skeleton_h * 0.42;
    if !close_two_non_parallel(&mut base, h0, n, min_line, max_line) {
        return Err("organic base skeleton did not close".to_string());
    }

    // Verify base skeleton clearance before carving meanders.
    let base_pts = sample_xy(&base, h0, 8.0);
    let base_len = horiz(&base);
    let base_gap = closest_approach(
        &base_pts,
        base_len / base_pts.len() as f64,
        base_len,
        CLEARANCE_WINDOW_M,
    );
    let min_base_gap = if h_target < 3_500.0 { 38.0 } else { 65.0 };
    if base_gap < min_base_gap {
        return Err(format!(
            "base skeleton clearance {base_gap:.1} m too narrow"
        ));
    }

    // Carve macro corridor S-meanders into non-flat straights while preserving exact closure!
    let max_straight = match style {
        Style::Desert => 780.0,
        Style::Flat => 620.0,
        Style::Rolling => 480.0,
        Style::Mountain => 450.0,
    };

    let mut out = Vec::with_capacity(base.len() * 6);
    let mut wave_idx = 0usize;
    for seg in base {
        match seg {
            Seg::Line { length, role } if role != Role::Flat => {
                let carved = carve_organic_straight(
                    rng,
                    length,
                    role,
                    params,
                    style,
                    loop_sign,
                    max_straight,
                    &mut wave_idx,
                );
                out.extend(carved);
            }
            other => out.push(other),
        }
    }

    let (gap, herr) = closure_error(&out, h0);
    if gap > 1.0e-4 || herr > 1.0e-6 {
        return Err(format!(
            "meander carving broke closure (gap {gap:.5} m, heading {herr:.2e})"
        ));
    }

    Ok((out, h0))
}

#[allow(clippy::too_many_arguments)]
fn carve_organic_straight(
    rng: &mut Stream,
    length: f64,
    role: Role,
    params: &TerrainParams,
    style: Style,
    loop_sign: f64,
    max_straight: f64,
    wave_idx: &mut usize,
) -> Vec<Seg> {
    let r_floor = (params.min_radius_m * 1.12).max(52.0);
    let min_bay_chord = (4.0 * r_floor * 0.58_f64.sin() + 30.0).max(175.0);

    if length < min_bay_chord {
        return vec![Seg::line(length, role)];
    }

    // Subdivide long straights into varied sub-chords so no straight ever exceeds max_straight
    // and straight lengths naturally achieve high CV (>= 0.30).
    let pieces = ((length / max_straight).ceil() as usize).max(1);
    let sub_chords = if pieces == 1 {
        vec![length]
    } else {
        sample_varied_lengths(
            rng,
            pieces,
            length,
            min_bay_chord.min(length / pieces as f64 * 0.8),
            0.55,
        )
        .unwrap_or_else(|_| vec![length / pieces as f64; pieces])
    };

    let mut out = Vec::new();
    for chord in sub_chords {
        if chord < min_bay_chord {
            out.push(Seg::line(chord, role));
            continue;
        }
        // Bias outward bays (-loop_sign) 70% of the time so lobes push into open exterior space
        // with minimal self-approach risk, while still alternating inward bays for organic variety.
        let swing_dir = if (*wave_idx).is_multiple_of(3) {
            loop_sign
        } else {
            -loop_sign
        };
        *wave_idx += 1;

        let r_max = match style {
            Style::Desert => (r_floor * 1.75).min(190.0),
            Style::Flat => (r_floor * 2.1).min(185.0),
            Style::Rolling => (r_floor * 2.4).min(170.0),
            Style::Mountain => (r_floor * 2.0).min(165.0),
        };
        let r = rng.range(r_floor, r_max.max(r_floor + 5.0));
        let sweep = rng.range(0.66, 1.05); // 38..60 deg — crisp pacing beat + rich minority turn!

        // Compute diagonal and top-straight lengths that fit cleanly inside `chord`.
        let base_4r = 4.0 * r * sweep.sin();
        if base_4r < chord - 24.0 {
            let room = chord - base_4r;
            let d_diag = if rng.f64() < 0.72 {
                rng.range(12.0, (room * 0.22).clamp(12.0, 95.0))
            } else {
                0.0
            };
            let after_diag = (chord - base_4r - 2.0 * d_diag * sweep.cos()).max(0.0);
            let d_top = if after_diag > 35.0 && rng.f64() < 0.65 {
                rng.range(18.0, (after_diag * 0.45).clamp(18.0, 150.0))
            } else {
                0.0
            };
            if let Some(bay) = meander_bay(chord, r, sweep, d_diag, d_top, swing_dir, role) {
                out.extend(bay);
                continue;
            }
        }

        // Compact fallback: exact 3-arc smooth wave fitting the chord.
        let amp = (chord * rng.range(0.16, 0.24)).min(160.0);
        out.extend(meander_wave(chord, swing_dir * amp, role));
    }

    out
}

// ============================================================================
// Organic Mountain Pass (Skewed Switchback Clusters + Flowing Sweeping Descent)
// ============================================================================

fn build_organic_mountain(
    rng: &mut Stream,
    h_target: f64,
    params: &TerrainParams,
) -> Result<(Vec<Seg>, f64), String> {
    let mirror = if rng.coin() { 1.0 } else { -1.0 };

    // Build canonical counter-clockwise mountain circuit (climb North on East flank,
    // crest West along North ridge, flowing descent South on West flank, valley return East),
    // then mirror all arc signs by `mirror` at the end.
    let h0 = 0.0;
    let flat1 = (h_target * 0.024).clamp(95.0, 240.0);
    let flat2 = (h_target * 0.024).clamp(95.0, 240.0);

    let mut segs: Vec<Seg> = Vec::new();
    let mut x = 0.0_f64;
    let mut z = 0.0_f64;
    let mut h = h0;

    let push_line =
        |segs: &mut Vec<Seg>, x: &mut f64, z: &mut f64, h: f64, len: f64, role: Role| {
            if len > 1.0e-4 {
                segs.push(Seg::line(len, role));
                *x += len * h.cos();
                *z += len * h.sin();
            }
        };
    let push_arc = |segs: &mut Vec<Seg>,
                    x: &mut f64,
                    z: &mut f64,
                    h: &mut f64,
                    radius: f64,
                    angle: f64,
                    role: Role| {
        if angle.abs() > 1.0e-5 {
            segs.push(Seg::arc(radius, angle, role));
            let (nx, nz, nh) = geom::sample_arc(*x, *z, *h, radius, angle, radius * angle.abs());
            *x = nx;
            *z = nz;
            *h = nh;
        }
    };

    // Act 1: Flat start launch + gentle valley lead-in into the climb flank.
    push_line(&mut segs, &mut x, &mut z, h, flat1, Role::Flat);
    let entry_sweep = rng.range(0.30, 0.54);
    let entry_r = rng.range(95.0, 155.0);
    push_arc(
        &mut segs,
        &mut x,
        &mut z,
        &mut h,
        entry_r,
        entry_sweep,
        Role::Climb,
    );
    let lead_leg = (h_target * 0.025).clamp(90.0, 230.0);
    push_line(&mut segs, &mut x, &mut z, h, lead_leg, Role::Climb);

    // Act 2: Asymmetric skewed switchback clusters separated by scenic balcony traverses.
    // Grow clusters until the climb occupies ~44-48% of `h_target`, keeping individual climb
    // legs <= 210 m so 200 W ride-time between bends stays well under 90 s even at +9% grade.
    let want_climb = h_target * 0.45;
    let mut climb_len = lead_leg + entry_r * entry_sweep;
    let max_clusters = ((h_target / 1_400.0).ceil() as usize).clamp(1, 18);

    let leg_lo = (h_target * 0.015).clamp(90.0, 130.0);
    let leg_hi = (h_target * 0.024).clamp(145.0, 205.0);

    let mut min_climb_x = x;
    let mut next_left = true;
    let mut prev_r = 0.0_f64;

    for cluster in 0..max_clusters {
        let hp_in_cluster = if h_target >= 15_000.0 && cluster % 2 == 1 {
            3
        } else {
            2
        };
        for _ in 0..hp_in_cluster {
            // Distinct hairpin radius (42..92 m, varying >= 22% from previous hairpin).
            let r_lo = (params.switchback_radius_m * 1.55).max(42.0);
            let r_hi = (r_lo * 2.15).min(94.0);
            let mut r = rng.range(r_lo, r_hi);
            if prev_r > 1.0 && ((r - prev_r).abs() / r.max(prev_r)) < 0.22 {
                r = if prev_r > 0.5 * (r_lo + r_hi) {
                    rng.range(r_lo, r_lo + (r_hi - r_lo) * 0.35)
                } else {
                    rng.range(r_lo + (r_hi - r_lo) * 0.65, r_hi)
                };
            }
            prev_r = r;

            // Skewed target heading so consecutive legs are NEVER parallel (skew >= 15..32 deg!).
            let target_h = if next_left {
                PI - rng.range(0.28, 0.58)
            } else {
                rng.range(0.26, 0.56)
            };
            let turn_angle = if next_left {
                let mut d = target_h - h;
                while d <= 0.6 {
                    d += TAU;
                }
                while d > PI * 1.15 {
                    d -= TAU;
                }
                d
            } else {
                let mut d = target_h - h;
                while d >= -0.6 {
                    d -= TAU;
                }
                while d < -PI * 1.15 {
                    d += TAU;
                }
                d
            };

            push_arc(
                &mut segs,
                &mut x,
                &mut z,
                &mut h,
                r,
                turn_angle,
                Role::Climb,
            );
            climb_len += r * turn_angle.abs();
            min_climb_x = min_climb_x.min(x);

            let leg = rng.range(leg_lo, leg_hi);
            push_line(&mut segs, &mut x, &mut z, h, leg, Role::Climb);
            climb_len += leg;
            min_climb_x = min_climb_x.min(x);

            next_left = !next_left;
        }

        if climb_len >= want_climb * 0.86 || cluster + 1 >= max_clusters {
            break;
        }

        // Between clusters, insert a sweeping scenic balcony traverse stepping Northward
        // onto a new flank so consecutive clusters never form a uniform comb.
        let traverse_h = if next_left {
            rng.range(0.95, 1.28)
        } else {
            PI - rng.range(0.95, 1.28)
        };
        let delta = angle_diff(traverse_h, h);
        let r_trav = rng.range(95.0, 155.0);
        push_arc(
            &mut segs,
            &mut x,
            &mut z,
            &mut h,
            r_trav,
            delta,
            Role::Climb,
        );
        climb_len += r_trav * delta.abs();
        let trav_len = rng.range(leg_lo * 0.85, leg_hi * 0.95);
        push_line(&mut segs, &mut x, &mut z, h, trav_len, Role::Climb);
        climb_len += trav_len;
        min_climb_x = min_climb_x.min(x);

        let exit_h = if next_left {
            rng.range(0.28, 0.54)
        } else {
            PI - rng.range(0.28, 0.54)
        };
        let delta2 = angle_diff(exit_h, h);
        let r_trav2 = rng.range(95.0, 155.0);
        push_arc(
            &mut segs,
            &mut x,
            &mut z,
            &mut h,
            r_trav2,
            delta2,
            Role::Climb,
        );
        climb_len += r_trav2 * delta2.abs();
        let leg2 = rng.range(leg_lo * 0.75, leg_hi * 0.90);
        push_line(&mut segs, &mut x, &mut z, h, leg2, Role::Climb);
        climb_len += leg2;
        min_climb_x = min_climb_x.min(x);
    }

    // Act 3: Panoramic Crest / Saddle sweeping Westward clear of the climb flank.
    let crest_h = PI + rng.range(-0.10, 0.12);
    let to_crest = angle_diff(crest_h, h);
    let r_crest = rng.range(95.0, 150.0);
    push_arc(
        &mut segs,
        &mut x,
        &mut z,
        &mut h,
        r_crest,
        to_crest,
        Role::Crest,
    );

    // Reserve the final valley corner radius upfront so both ClosureA and ClosureB are
    // guaranteed positive and generous.
    let r_valley = rng.range(95.0, 145.0);
    let z_reserve = r_valley + 130.0;

    // Push the crest far enough West so the flowing descent stays >= 240 m clear of the climb
    // AND lands well West of `-flat2 - r_valley - 120 m` so ClosureB is always positive.
    let target_west_x = (min_climb_x - 250.0).min(-flat2 - r_valley - 200.0);
    let needed_west = (x - target_west_x).max(170.0);
    let crest_straight = needed_west / (-h.cos()).max(0.5);
    if crest_straight > 320.0 {
        let mut c_idx = 0usize;
        let carved = carve_organic_straight(
            rng,
            crest_straight,
            Role::Crest,
            params,
            Style::Mountain,
            1.0,
            320.0,
            &mut c_idx,
        );
        for seg in carved {
            match seg {
                Seg::Line { length, role } => push_line(&mut segs, &mut x, &mut z, h, length, role),
                Seg::Arc {
                    radius,
                    angle,
                    role,
                } => push_arc(&mut segs, &mut x, &mut z, &mut h, radius, angle, role),
            }
        }
    } else {
        push_line(&mut segs, &mut x, &mut z, h, crest_straight, Role::Crest);
    }

    // Act 4: Fast, flowing sweeping canyon descent heading South along the West flank.
    let south_base = 1.5 * PI;
    let to_south = positive_turn_to(h, south_base - rng.range(0.14, 0.34));
    let r_drop = rng.range(100.0, 165.0);
    push_arc(
        &mut segs,
        &mut x,
        &mut z,
        &mut h,
        r_drop,
        to_south,
        Role::Descent,
    );

    // Add flowing alternating canyon sweepers while z stays comfortably above `z_reserve`.
    let mut sweeper_sign = 1.0_f64;
    let max_sweepers = ((z / 260.0).ceil() as usize).clamp(2, 12);
    for _ in 0..max_sweepers {
        if z < z_reserve + 180.0 {
            break;
        }
        let leg = rng.range(leg_lo * 0.85, leg_hi * 1.15);
        if z + leg * h.sin() < z_reserve + 120.0 {
            break;
        }
        // Keep sweepers West of the climb flank.
        let target_h = south_base + sweeper_sign * rng.range(0.30, 0.58);
        let delta = angle_diff(target_h, h);
        let r_sw = rng.range(88.0, 175.0);
        let (x_after_leg, z_after_leg) = (x + leg * h.cos(), z + leg * h.sin());
        let (nx, nz, _) =
            geom::sample_arc(x_after_leg, z_after_leg, h, r_sw, delta, r_sw * delta.abs());
        if nz < z_reserve + 80.0 || nx > min_climb_x - 180.0 || nx > -flat2 - r_valley - 120.0 {
            sweeper_sign = -sweeper_sign;
            continue;
        }
        push_line(&mut segs, &mut x, &mut z, h, leg, Role::Descent);
        push_arc(
            &mut segs,
            &mut x,
            &mut z,
            &mut h,
            r_sw,
            delta,
            Role::Descent,
        );
        sweeper_sign = -sweeper_sign;
    }

    // Act 5: Analytical 2-straight return closure (South ClosureA -> wide bend -> East ClosureB -> flat2).
    let h_a = south_base + rng.range(-0.12, 0.12);
    let d_to_a = angle_diff(h_a, h);
    let r_to_a = rng.range(90.0, 150.0);
    push_arc(
        &mut segs,
        &mut x,
        &mut z,
        &mut h,
        r_to_a,
        d_to_a,
        Role::Descent,
    );

    let idx_a = segs.len();
    segs.push(Seg::line(0.0, Role::Descent));

    // Final corner turning from h_a (~270 deg) to exact TAU (360 deg = 0 deg East).
    let final_turn = TAU - h;
    push_arc(
        &mut segs,
        &mut x,
        &mut z,
        &mut h,
        r_valley,
        final_turn,
        Role::Descent,
    );

    let idx_b = segs.len();
    segs.push(Seg::line(0.0, Role::Descent));
    push_line(&mut segs, &mut x, &mut z, h, flat2, Role::Flat);

    // Exact 2x2 analytical closure for ClosureA (idx_a) and ClosureB (idx_b).
    let (ex, ez, eh) = end_pose(&segs, h0);
    if angle_diff(eh, h0).abs() > 1.0e-5 {
        return Err(format!("mountain heading error {eh:.4}"));
    }
    let ha = heading_at(&segs, idx_a, h0);
    let hb = heading_at(&segs, idx_b, h0);
    let det = ha.cos() * hb.sin() - ha.sin() * hb.cos();
    if det.abs() < 0.35 {
        return Err(format!("mountain closure ill-conditioned (det {det:.3})"));
    }
    let la = (-ex * hb.sin() + ez * hb.cos()) / det;
    let lb = (ha.cos() * (-ez) - ha.sin() * (-ex)) / det;
    if !la.is_finite() || !lb.is_finite() || la < 45.0 || lb < 60.0 {
        return Err(format!(
            "mountain closure unusable (la={la:.1} m, lb={lb:.1} m)"
        ));
    }
    segs[idx_a].set_line_length(la);
    segs[idx_b].set_line_length(lb);

    // Subdivide long ClosureA or ClosureB with exact collinear sweeping meanders so no straight
    // exceeds ~420 m and the return flows like a real valley road.
    let mut final_segs = Vec::with_capacity(segs.len() + 16);
    let mut m_idx = 0usize;
    for (i, seg) in segs.into_iter().enumerate() {
        if (i == idx_a || i == idx_b)
            && let Seg::Line { length, role } = seg
            && length > 420.0
        {
            let carved = carve_organic_straight(
                rng,
                length,
                role,
                params,
                Style::Mountain,
                1.0,
                420.0,
                &mut m_idx,
            );
            final_segs.extend(carved);
        } else {
            final_segs.push(seg);
        }
    }

    // Apply random left/right mirror symmetry.
    if mirror < 0.0 {
        for seg in &mut final_segs {
            if let Seg::Arc { angle, .. } = seg {
                *angle = -*angle;
            }
        }
    }

    let (gap, herr) = closure_error(&final_segs, h0);
    if gap > 1.0e-4 || herr > 1.0e-6 {
        return Err(format!(
            "mountain closure residual (gap {gap:.5} m, heading {herr:.2e})"
        ));
    }

    Ok((final_segs, h0))
}

fn positive_turn_to(from: f64, to: f64) -> f64 {
    let mut d = (to - from).rem_euclid(TAU);
    if d < 0.15 {
        d += TAU;
    }
    if d > PI * 1.4 {
        d -= TAU;
    }
    d
}

// ============================================================================
// Small shared sampling helpers
// ============================================================================

fn sample_sum_angles(
    rng: &mut Stream,
    n: usize,
    min_a: f64,
    max_a: f64,
    sum: f64,
) -> Option<Vec<f64>> {
    if n == 0 || (n as f64) * min_a > sum + 1.0e-9 || (n as f64) * max_a < sum - 1.0e-9 {
        return None;
    }
    let mut order: Vec<usize> = (0..n).collect();
    for i in (1..n).rev() {
        let j = rng.index(i as u32 + 1) as usize;
        order.swap(i, j);
    }
    let mut angles = vec![min_a; n];
    let mut remain = sum - (n as f64) * min_a;
    let cap = max_a - min_a;
    for (k, &slot) in order.iter().enumerate() {
        let slots_left = n - k;
        let min_take = (remain - cap * (slots_left - 1) as f64).max(0.0);
        let max_take = remain.min(cap);
        let take = if slots_left == 1 {
            remain
        } else {
            rng.range(min_take, max_take.max(min_take))
        };
        angles[slot] += take;
        remain -= take;
    }
    if remain.abs() > 1.0e-6 {
        return None;
    }
    Some(angles)
}

fn sample_varied_lengths(
    rng: &mut Stream,
    n: usize,
    total: f64,
    min_each: f64,
    contrast: f64,
) -> Result<Vec<f64>, String> {
    if n == 0 {
        return Ok(Vec::new());
    }
    if total < min_each * n as f64 {
        return Err("not enough length for straights".to_string());
    }
    let weights: Vec<f64> = (0..n)
        .map(|_| {
            let u = rng.f64();
            (1.0 - contrast) + contrast * u * u * 3.5
        })
        .collect();
    let wsum: f64 = weights.iter().sum();
    let extra = total - min_each * n as f64;
    let mut lens: Vec<f64> = weights
        .iter()
        .map(|w| min_each + extra * w / wsum)
        .collect();
    let sum: f64 = lens.iter().sum();
    if let Some(last) = lens.last_mut() {
        *last += total - sum;
    }
    Ok(lens)
}

fn close_two_non_parallel(
    segs: &mut [Seg],
    h0: f64,
    n_lines: usize,
    min_len: f64,
    max_len: f64,
) -> bool {
    let mut pairs = Vec::new();
    for i in 1..n_lines {
        for j in (i + 1)..n_lines {
            let ia = 2 * i;
            let ib = 2 * j;
            let ha = heading_at(segs, ia, h0);
            let hb = heading_at(segs, ib, h0);
            let det = ha.cos() * hb.sin() - hb.cos() * ha.sin();
            pairs.push((det.abs(), ia, ib));
        }
    }
    pairs.sort_by(|a, b| b.0.total_cmp(&a.0));
    for (_, ia, ib) in pairs.into_iter().take(10) {
        let (Some(old_a), Some(old_b)) = (segs[ia].line_length(), segs[ib].line_length()) else {
            continue;
        };
        segs[ia].set_line_length(0.0);
        segs[ib].set_line_length(0.0);
        let (x, z, _) = end_pose(segs, h0);
        let ha = heading_at(segs, ia, h0);
        let hb = heading_at(segs, ib, h0);
        let det = ha.cos() * hb.sin() - hb.cos() * ha.sin();
        if det.abs() < 0.22 {
            segs[ia].set_line_length(old_a);
            segs[ib].set_line_length(old_b);
            continue;
        }
        let solved_a = (-x * hb.sin() + z * hb.cos()) / det;
        let solved_b = (-z * ha.cos() + x * ha.sin()) / det;
        if solved_a.is_finite()
            && solved_b.is_finite()
            && (min_len..=max_len).contains(&solved_a)
            && (min_len..=max_len).contains(&solved_b)
        {
            segs[ia].set_line_length(solved_a);
            segs[ib].set_line_length(solved_b);
            let (gap, herr) = closure_error(segs, h0);
            if gap <= 1.0e-4 && herr <= 1.0e-6 {
                return true;
            }
        }
        segs[ia].set_line_length(old_a);
        segs[ib].set_line_length(old_b);
    }
    false
}

#[cfg(test)]
mod tests {
    use pp_course::lint_course;

    use super::*;
    use crate::spec::{Terrain, TerrainPreset};

    fn organic_spec(name: &str, seed: u64, dist_m: f64, preset: TerrainPreset) -> RouteSpec {
        RouteSpec::new(name, seed, dist_m, Terrain::Preset(preset))
    }

    #[test]
    fn organic_routes_pass_lint_across_all_presets_and_distances() {
        let presets = [
            TerrainPreset::Flat,
            TerrainPreset::Rolling,
            TerrainPreset::Mountain,
            TerrainPreset::Desert,
        ];
        let distances = [5_000.0, 10_000.0, 20_000.0];
        let seeds = [1_u64, 7, 19];

        for preset in presets {
            for &dist in &distances {
                for &seed in &seeds {
                    let name = format!("Organic {preset} {}km #{seed}", (dist / 1000.0) as u32);
                    let spec = organic_spec(&name, seed, dist, preset);
                    let route =
                        generate_organic(&spec).unwrap_or_else(|e| panic!("{name} failed: {e}"));
                    assert!(
                        (route.course().length_m() - dist).abs() < 1.0,
                        "{name} length {:.2} m",
                        route.course().length_m()
                    );
                    let report = lint_course(route.course());
                    assert_eq!(
                        report.error_count(),
                        0,
                        "{name} had lint errors:\n{}",
                        report.format_summary()
                    );
                    assert!(
                        report.metrics.minority_turn_fraction >= 0.22,
                        "{name} minority turn fraction {:.1}% < 22%",
                        report.metrics.minority_turn_fraction * 100.0
                    );
                    assert!(
                        !report.findings.iter().any(|f| f.rule == "anti-comb"),
                        "{name} triggered anti-comb:\n{}",
                        report.format_summary()
                    );
                    assert!(
                        !report.findings.iter().any(|f| f.rule == "corner-easement"),
                        "{name} triggered corner-easement:\n{}",
                        report.format_summary()
                    );
                }
            }
        }
    }

    #[test]
    fn organic_is_deterministic_and_supports_trails() {
        let road_spec = organic_spec(
            "Determinism Mountain",
            11,
            10_000.0,
            TerrainPreset::Mountain,
        );
        let a = generate_organic(&road_spec).expect("first");
        let b = generate_organic(&road_spec).expect("second");
        assert_eq!(a.json(), b.json());

        let trail_spec =
            organic_spec("Organic Gravel", 13, 8_000.0, TerrainPreset::Rolling).trail();
        let trail = generate_organic(&trail_spec).expect("trail");
        assert!(trail.course().is_trail());
        let report = lint_course(trail.course());
        assert_eq!(
            report.error_count(),
            0,
            "trail lint errors:\n{}",
            report.format_summary()
        );
        assert!(report.metrics.minority_turn_fraction >= 0.22);
    }

    #[test]
    fn sample_organic_reports_are_warning_free() {
        for (preset, seed, dist) in [
            (TerrainPreset::Flat, 7_u64, 10_000.0),
            (TerrainPreset::Rolling, 3, 10_000.0),
            (TerrainPreset::Mountain, 11, 10_000.0),
            (TerrainPreset::Desert, 7, 10_000.0),
        ] {
            let name = format!("Organic {preset} 10km (seed {seed})");
            let route = generate_organic(&organic_spec(&name, seed, dist, preset)).expect(&name);
            let report = lint_course(route.course());
            assert_eq!(
                report.error_count(),
                0,
                "errors on {name}:\n{}",
                report.format_summary()
            );
            assert_eq!(
                report.warning_count(),
                0,
                "warnings on {name}:\n{}",
                report.format_summary()
            );
            assert!(report.metrics.minority_turn_fraction >= 0.25);
            assert!(report.metrics.straight_length_cv >= 0.25);
            assert!(report.metrics.max_dead_stretch_s <= 120.0);
            assert!(report.metrics.min_clearance_m >= 30.0);
        }
    }
}
