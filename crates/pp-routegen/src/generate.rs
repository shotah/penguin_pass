//! Turn a [`RouteSpec`](crate::RouteSpec) into a closed course.

use std::f64::consts::TAU;
use std::str::FromStr;

use pp_course::{Course, CourseKind, bake_centerline_into_route_with, route_json_text};
use serde_json::{Value, json};

use crate::error::RouteGenError;
use crate::geom::{self, Seg};
use crate::grade::{self, Span};
use crate::plan::{self, Style};
use crate::rng::{self, Stream};
use crate::spec::{self, RouteSpec, TerrainParams, ascent_tolerance_m, trail_grade_params};
use crate::weave::{self, TRAIL_RADIUS_FLOOR_M};

/// Sample spacing for a generated `[x, y, z]` centreline, in metres.
///
/// Denser than the built-in 10 m bake so Catmull-Rom keeps generated bends
/// inside the ridden radius floors.
const GENERATED_CENTERLINE_SAMPLE_STEP_M: f64 = 5.0;

/// Douglas-Peucker tolerance for a generated centreline, in metres.
const GENERATED_CENTERLINE_SIMPLIFY_M: f64 = 0.02;

/// Coordinate rounding for a generated centreline, in metres.
const GENERATED_CENTERLINE_ROUND_M: f64 = 0.001;

/// A course produced by [`generate`].
#[derive(Clone)]
pub struct GeneratedRoute {
    spec: RouteSpec,
    json: String,
    course: Course,
    attempts: u32,
    min_radius_m: f64,
}

impl GeneratedRoute {
    /// Construct a `GeneratedRoute` from validated parts (crate-internal).
    #[must_use]
    #[allow(dead_code)]
    pub(crate) fn from_parts(
        spec: RouteSpec,
        json: String,
        course: Course,
        attempts: u32,
        min_radius_m: f64,
    ) -> Self {
        Self {
            spec,
            json,
            course,
            attempts,
            min_radius_m,
        }
    }

    /// The spec that produced this route.
    #[must_use]
    pub fn spec(&self) -> &RouteSpec {
        &self.spec
    }

    /// Course JSON, including the trailing newline.
    ///
    /// The bytes are a compatibility promise for this spec.
    #[must_use]
    pub fn json(&self) -> &str {
        &self.json
    }

    /// The parsed course. This is the same text as [`Self::json`].
    #[must_use]
    pub fn course(&self) -> &Course {
        &self.course
    }

    /// How many candidates were built, including the one that was kept.
    #[must_use]
    pub fn attempts(&self) -> u32 {
        self.attempts
    }

    /// Tightest arc radius in the plan, in meters, after scaling.
    #[must_use]
    pub fn min_radius_m(&self) -> f64 {
        self.min_radius_m
    }
}

impl std::fmt::Debug for GeneratedRoute {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("GeneratedRoute")
            .field("name", &self.course.name())
            .field("length_m", &self.course.length_m())
            .field("attempts", &self.attempts)
            .finish()
    }
}

/// Build a closed, rideable course for `spec`.
///
/// The result parses with `Course::from_str`. Length is within 1 m of
/// `spec.distance_m`. The same spec always returns byte-identical JSON.
///
/// # Errors
///
/// Returns [`RouteGenError::Spec`](crate::RouteGenError::Spec) for a bad spec
/// and [`RouteGenError::Exhausted`](crate::RouteGenError::Exhausted) when
/// every candidate fails a rideability check.
pub fn generate(spec: &RouteSpec) -> Result<GeneratedRoute, RouteGenError> {
    spec.validate()?;
    let params = spec.terrain.params();
    let grade_params = if spec.kind == CourseKind::Trail {
        trail_grade_params(params)
    } else {
        params
    };
    let style = Style::of(spec.terrain);
    let mut last = String::from("no attempt");
    for attempt in 0..spec::MAX_ATTEMPTS {
        let seed = rng::mix_attempt(spec.seed, attempt);
        match try_once(spec, &params, &grade_params, style, seed, attempt + 1) {
            Ok(route) => return Ok(route),
            Err(reason) => last = reason,
        }
    }
    Err(RouteGenError::Exhausted {
        attempts: spec::MAX_ATTEMPTS,
        last_reason: last,
    })
}

fn try_once(
    spec: &RouteSpec,
    params: &TerrainParams,
    grade_params: &TerrainParams,
    style: Style,
    seed: u64,
    attempts: u32,
) -> Result<GeneratedRoute, String> {
    let mut rng = Stream::new(seed);
    let h_target = spec.distance_m / 1.004;
    let mut plan = plan::build(&mut rng, h_target, params, style)?;
    let h = geom::horiz(&plan.segs);
    if !h.is_finite() || h <= 50.0 {
        return Err("plan is too short to scale".to_string());
    }
    geom::scale(&mut plan.segs, h_target / h);
    let mut trail_woven = false;
    if spec.kind == CourseKind::Trail {
        let base = plan.segs.clone();
        let mut sweep_cap = 1.0;
        loop {
            plan.segs.clone_from(&base);
            weave::apply(&mut plan, seed, sweep_cap)?;
            let (gap, herr) = geom::closure_error(&plan.segs, plan.h0);
            if gap > 1.0e-4 || herr > 1.0e-6 {
                return Err(format!(
                    "trail weave broke closure (gap {gap:.6} m, heading {herr:.3e} rad)"
                ));
            }
            weave::radii_ok_trail_floor(&plan.segs, TRAIL_RADIUS_FLOOR_M)?;
            if weave::longest_non_flat_line(&plan.segs) > weave::MAX_TRAIL_STRAIGHT_M + 1.0e-3 {
                return Err(format!(
                    "a {:.0} m straight exceeds trail weave cap",
                    weave::longest_non_flat_line(&plan.segs)
                ));
            }
            match plan::check_shape(&plan.segs, plan.h0, spec.distance_m, TRAIL_RADIUS_FLOOR_M) {
                Ok(()) => {
                    trail_woven = true;
                    break;
                }
                Err(reason) => {
                    sweep_cap *= 0.86;
                    if sweep_cap < 0.28 {
                        return Err(reason);
                    }
                }
            }
        }
    } else {
        plan::radii_ok(&plan.segs, params)?;
        let floor = params.switchback_radius_m.min(params.min_radius_m);
        plan::check_shape(&plan.segs, plan.h0, spec.distance_m, floor)?;
    }

    let target = params.ascent_per_km * spec.distance_m / 1000.0;
    let mut spans = grade::build(&plan.segs, target, grade_params, style, &mut rng)?;
    fit_3d(&mut plan.segs, &mut spans, spec.distance_m)?;
    let radius_floor = if spec.kind == CourseKind::Trail && trail_woven {
        TRAIL_RADIUS_FLOOR_M
    } else {
        params.switchback_radius_m.min(params.min_radius_m)
    };
    if spec.kind == CourseKind::Trail && trail_woven {
        weave::radii_ok_trail_floor(&plan.segs, TRAIL_RADIUS_FLOOR_M)?;
    } else {
        plan::radii_ok(&plan.segs, params)?;
    }
    plan::check_shape(&plan.segs, plan.h0, spec.distance_m, radius_floor)?;

    let turn = rng.range(0.0, TAU);
    let mut placed = place_json(spec, &plan.segs, &spans, plan.h0, turn)?;
    if (placed.course.length_m() - spec.distance_m).abs() > 0.4 {
        let k = spec.distance_m / placed.course.length_m();
        geom::scale(&mut plan.segs, k);
        grade::scale_lengths(&mut spans, k);
        grade::sync_length(&mut spans, geom::horiz(&plan.segs))?;
        if spec.kind == CourseKind::Trail && trail_woven {
            weave::radii_ok_trail_floor(&plan.segs, TRAIL_RADIUS_FLOOR_M)?;
        } else {
            plan::radii_ok(&plan.segs, params)?;
        }
        plan::check_shape(&plan.segs, plan.h0, spec.distance_m, radius_floor)?;
        placed = place_json(spec, &plan.segs, &spans, plan.h0, turn)?;
    }
    if (placed.course.length_m() - spec.distance_m).abs() > 1.0 {
        return Err(format!("length is {:.3} m", placed.course.length_m()));
    }
    let mut placed = finish_json(spec, placed)?;
    if (placed.course.length_m() - spec.distance_m).abs() > 0.4 {
        let k = spec.distance_m / placed.course.length_m();
        geom::scale(&mut plan.segs, k);
        grade::scale_lengths(&mut spans, k);
        grade::sync_length(&mut spans, geom::horiz(&plan.segs))?;
        if spec.kind == CourseKind::Trail && trail_woven {
            weave::radii_ok_trail_floor(&plan.segs, TRAIL_RADIUS_FLOOR_M)?;
        } else {
            plan::radii_ok(&plan.segs, params)?;
        }
        plan::check_shape(&plan.segs, plan.h0, spec.distance_m, radius_floor)?;
        placed = place_json(spec, &plan.segs, &spans, plan.h0, turn)?;
        placed = finish_json(spec, placed)?;
    }
    if (placed.course.length_m() - spec.distance_m).abs() > 1.0 {
        return Err(format!("length is {:.3} m", placed.course.length_m()));
    }
    ridden_radius_ok(spec, &placed.course, params)?;
    let ascent = f64::from(placed.course.total_ascent_m());
    let tol = ascent_tolerance_m(target);
    if target > 1.0 && (ascent - target).abs() > tol {
        return Err(format!("ascent {ascent:.1} m vs target {target:.1} m"));
    }
    Ok(GeneratedRoute {
        spec: spec.clone(),
        json: placed.json,
        course: placed.course,
        attempts,
        min_radius_m: geom::min_radius(&plan.segs),
    })
}

pub(crate) struct Placed {
    pub(crate) json: String,
    pub(crate) course: Course,
}

fn place_json(
    spec: &RouteSpec,
    segs: &[Seg],
    spans: &[Span],
    h0: f64,
    turn: f64,
) -> Result<Placed, String> {
    let (x, z, heading) = geom::place(segs, h0, turn);
    let json = course_json(spec.course_name(), x, z, heading, segs, spans);
    let course = Course::from_str(&json).map_err(|err| err.to_string())?;
    Ok(Placed { json, course })
}

pub(crate) fn fit_3d(segs: &mut [Seg], spans: &mut [Span], distance_m: f64) -> Result<(), String> {
    for _ in 0..3 {
        let h = geom::horiz(segs);
        grade::sync_length(spans, h)?;
        let len3 = grade::length_3d_m(h, spans);
        if !len3.is_finite() || len3 <= 1.0 {
            return Err("3D length collapsed".to_string());
        }
        let k = distance_m / len3;
        if (k - 1.0).abs() < 2.0e-5 {
            break;
        }
        geom::scale(segs, k);
        grade::scale_lengths(spans, k);
    }
    grade::sync_length(spans, geom::horiz(segs))?;
    Ok(())
}

fn surface_rng_seed(spec: &RouteSpec) -> u64 {
    rng::mix_attempt(spec.seed.wrapping_add(0x5EED_5EED_5EED_5EED), 0)
}

pub(crate) fn finish_json(spec: &RouteSpec, placed: Placed) -> Result<Placed, String> {
    let mut value: Value = serde_json::from_str(&placed.json).map_err(|err| err.to_string())?;
    bake_centerline_into_route_with(
        &placed.course,
        &mut value,
        GENERATED_CENTERLINE_SAMPLE_STEP_M,
        GENERATED_CENTERLINE_SIMPLIFY_M,
        GENERATED_CENTERLINE_ROUND_M,
    )?;
    let json = route_json_text(&value)?;
    let course = Course::from_str(&json).map_err(|err| err.to_string())?;
    if spec.kind != CourseKind::Trail {
        return Ok(Placed { json, course });
    }
    let spans = build_trail_surfaces(course.length_m(), surface_rng_seed(spec))?;
    let json = inject_trail(&json, &spans)?;
    let course = Course::from_str(&json).map_err(|err| err.to_string())?;
    if !course.is_trail() {
        return Err("generated course is not a trail".to_string());
    }
    Ok(Placed { json, course })
}

fn ridden_radius_floor_m(spec: &RouteSpec, params: &TerrainParams) -> f64 {
    if spec.kind == CourseKind::Trail {
        TRAIL_RADIUS_FLOOR_M
    } else {
        params.switchback_radius_m.min(params.min_radius_m)
    }
}

pub(crate) fn ridden_radius_ok(
    spec: &RouteSpec,
    course: &Course,
    params: &TerrainParams,
) -> Result<(), String> {
    let floor_m = ridden_radius_floor_m(spec, params);
    let length = course.length_m();
    let step = 2.0;
    let mut d = 0.0;
    while d + step < length {
        let p0 = course.position_at(d);
        let p1 = course.position_at(d + step);
        let horiz = f64::from(p1[0] - p0[0]).hypot(f64::from(p1[2] - p0[2]));
        let t0 = course.tangent_at(d);
        let t1 = course.tangent_at(d + step);
        let h0 = f64::from(t0[2]).atan2(f64::from(t0[0]));
        let h1 = f64::from(t1[2]).atan2(f64::from(t1[0]));
        let dh = geom::angle_diff(h1, h0).abs();
        if dh > 1.0e-3 && horiz > 0.2 {
            let radius = horiz / dh;
            if radius + 0.8 < floor_m {
                return Err(format!(
                    "ridden radius {radius:.1} m under {floor_m:.1} at {d:.0} m"
                ));
            }
        }
        d += step;
    }
    Ok(())
}

struct SurfacePiece {
    length_m: f64,
    gravel: bool,
}

fn build_trail_surfaces(length_m: f64, seed: u64) -> Result<Vec<SurfacePiece>, String> {
    if length_m < 2_000.0 {
        return Err("trail surface spans need at least 2 km".to_string());
    }
    let mut rng = Stream::new(seed);
    let mut pieces = Vec::new();
    let mut cursor = 0.0;
    let mut gravel = true;
    while cursor + 1.0e-9 < length_m {
        let remain = length_m - cursor;
        let len = if remain <= 250.0 {
            remain
        } else {
            let want = rng.range(250.0, 600.0);
            if want >= remain || remain - want < 80.0 {
                remain
            } else {
                want
            }
        };
        pieces.push(SurfacePiece {
            length_m: len,
            gravel,
        });
        cursor += len;
        gravel = !gravel;
    }
    let sum: f64 = pieces.iter().map(|piece| piece.length_m).sum();
    if (sum - length_m).abs() > 1.0e-3 {
        return Err(format!("surface spans sum {sum} m, lap is {length_m} m"));
    }
    if pieces.len() >= 2
        && let Some(tail) = pieces.pop_if(|piece| piece.length_m < 80.0)
        && let Some(last) = pieces.last_mut()
    {
        last.length_m += tail.length_m;
    }
    ensure_both_surfaces(&mut pieces);
    let again: f64 = pieces.iter().map(|piece| piece.length_m).sum();
    if (again - length_m).abs() > 1.0e-3
        && let Some(last) = pieces.last_mut()
    {
        last.length_m += length_m - again;
    }
    Ok(pieces)
}

fn ensure_both_surfaces(pieces: &mut Vec<SurfacePiece>) {
    let has_gravel = pieces.iter().any(|piece| piece.gravel);
    let has_dirt = pieces.iter().any(|piece| !piece.gravel);
    if has_gravel && has_dirt {
        return;
    }
    let Some((index, _)) = pieces.iter().enumerate().max_by(|a, b| {
        a.1.length_m
            .partial_cmp(&b.1.length_m)
            .unwrap_or(std::cmp::Ordering::Equal)
    }) else {
        return;
    };
    if pieces[index].length_m < 160.0 {
        return;
    }
    let half = pieces[index].length_m * 0.5;
    let tail = pieces[index].length_m - half;
    pieces[index].length_m = half;
    let alt = SurfacePiece {
        length_m: tail,
        gravel: !pieces[index].gravel,
    };
    pieces.insert(index + 1, alt);
}

fn inject_trail(json: &str, pieces: &[SurfacePiece]) -> Result<String, String> {
    let mut value: Value = serde_json::from_str(json).map_err(|err| err.to_string())?;
    let map = value
        .as_object_mut()
        .ok_or_else(|| "course json root is not an object".to_string())?;
    map.insert("kind".to_owned(), json!("trail"));
    let mut start = 0.0;
    let surfaces: Vec<Value> = pieces
        .iter()
        .map(|piece| {
            let entry = json!({
                "start_m": start,
                "length_m": piece.length_m,
                "surface": if piece.gravel { "gravel" } else { "off-road" },
            });
            start += piece.length_m;
            entry
        })
        .collect();
    map.insert("surfaces".to_owned(), Value::Array(surfaces));
    route_json_text(&value)
}

fn course_json(
    name: &str,
    start_x: f64,
    start_z: f64,
    heading: f64,
    segs: &[Seg],
    spans: &[Span],
) -> String {
    let segments: Vec<Value> = segs
        .iter()
        .map(|seg| match *seg {
            Seg::Line { length, .. } => json!({
                "type": "line",
                "length_m": length,
            }),
            Seg::Arc { radius, angle, .. } => json!({
                "type": "arc",
                "radius_m": radius,
                "angle_rad": angle,
            }),
        })
        .collect();
    let grade: Vec<Value> = spans.iter().copied().map(Span::to_json).collect();
    let value = json!({
        "name": name,
        "start": { "x": start_x, "z": start_z, "heading_rad": heading },
        "segments": segments,
        "grade": grade,
    });
    let mut text = serde_json::to_string_pretty(&value).unwrap_or_else(|_| "{}".to_string());
    text.push('\n');
    text
}
