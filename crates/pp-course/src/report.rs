//! Automated course review sheets: top-down grade map SVG, elevation profile SVG,
//! JSON metrics/findings/tour-stops bundle, and deterministic multi-act tour stop planning.

use std::fmt::Write as _;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};

use serde::Serialize;

use crate::course::{Course, LandmarkSide, NamedSegmentKind};
use crate::lint::{
    CourseLintReport, CourseMetrics, LintFinding, collect_pacing_beats, format_duration,
    interpolate_trace_time, simulate_200w_trace,
};

const GRADE_DOWNHILL_HEX: &str = "#56a8e8";
const GRADE_GENTLE_HEX: &str = "#6cc28e";
const GRADE_MODERATE_HEX: &str = "#f2b84b";
const GRADE_STEEP_HEX: &str = "#e85d4a";

/// One planned camera stop for automated visual inspection of a [`Course`].
#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct TourStop {
    /// Short filename-safe stop slug (e.g. `"01-start"`).
    pub name: String,
    /// Distance along the 3D centerline in metres.
    pub distance_m: f64,
    /// Camera mode name (`"chase"`, `"helicopter"`, etc.).
    pub camera: &'static str,
    /// Human-readable rationale for what to inspect at this stop.
    pub note: String,
}

/// Paths of the files written by [`write_review_sheet`].
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ReviewSheetFiles {
    /// Sanitized course filename slug used as prefix.
    pub slug: String,
    /// Top-down grade-coloured map SVG (`<slug>-map.svg`).
    pub map_svg: PathBuf,
    /// Elevation and 200 W ride-time profile SVG (`<slug>-profile.svg`).
    pub profile_svg: PathBuf,
    /// Combined metrics, lint findings, and planned tour stops JSON (`<slug>-metrics.json`).
    pub metrics_json: PathBuf,
    /// Line-oriented `name,distance_m,camera` tour stop list (`<slug>-stops.txt`).
    pub stops_txt: PathBuf,
}

/// Turn a course display name into a deterministic, filename-safe lowercase slug.
#[must_use]
pub fn course_slug(name: &str) -> String {
    let mut slug = String::with_capacity(name.len());
    let mut prev_sep = true;
    for ch in name.chars() {
        if ch.is_ascii_alphanumeric() {
            slug.push(ch.to_ascii_lowercase());
            prev_sep = false;
        } else if !prev_sep {
            slug.push('_');
            prev_sep = true;
        }
    }
    let trimmed = slug.trim_matches('_');
    if trimmed.is_empty() {
        "course".to_owned()
    } else {
        trimmed.to_owned()
    }
}

/// Deterministically select up to 6 high-value rider's-eye and aerial inspection stops.
#[must_use]
pub fn plan_tour_stops(course: &Course) -> Vec<TourStop> {
    let length = course.length_m();
    if !length.is_finite() || length <= 0.0 {
        return Vec::new();
    }

    let clamp_or_wrap = |d: f64| -> f64 {
        if course.is_closed() {
            d.rem_euclid(length)
        } else {
            d.clamp(0.0, length)
        }
    };

    // Sample elevation and grade at 10 m resolution for deterministic climb/summit/descent picks.
    let step_m = 10.0_f64.min((length / 20.0).max(0.5));
    let steps = (length / step_m).ceil() as usize;
    let mut min_y = f64::INFINITY;
    let mut max_y = f64::NEG_INFINITY;
    let mut min_d = 0.0_f64;
    let mut max_d = 0.0_f64;

    for i in 0..=steps {
        let d = (i as f64 * step_m).min(length);
        let y = f64::from(course.elevation_at(d));
        if y < min_y {
            min_y = y;
            min_d = d;
        }
        if y > max_y {
            max_y = y;
            max_d = d;
        }
    }
    let relief_m = (max_y - min_y).max(0.0);

    // 01-start: 20 m past start line.
    let start_d = 20.0_f64.min(length * 0.5);
    let stop_start = TourStop {
        name: "01-start".to_owned(),
        distance_m: round_tenth(start_d),
        camera: "chase",
        note: "Start arch, launch framing, and initial forward sightline".to_owned(),
    };

    // 02-mid-climb: midpoint of the largest sustained climb (or 25% on flat routes).
    let (climb_d, climb_note) = find_main_climb_midpoint(course, length, step_m, min_d)
        .unwrap_or_else(|| {
            (
                length * 0.25,
                "Flat route 25% corridor and horizon check".to_owned(),
            )
        });
    let stop_climb = TourStop {
        name: "02-mid-climb".to_owned(),
        distance_m: round_tenth(clamp_or_wrap(climb_d)),
        camera: "chase",
        note: climb_note,
    };

    // 03-tightest-bend: 35 m before the tightest horizontal arc (or 40% if no arcs).
    let (bend_d, bend_note) = find_tightest_bend_approach(course, length).unwrap_or_else(|| {
        (
            length * 0.40,
            "No horizontal arcs; 40% straight check".to_owned(),
        )
    });
    let stop_bend = TourStop {
        name: "03-tightest-bend".to_owned(),
        distance_m: round_tenth(clamp_or_wrap(bend_d)),
        camera: "chase",
        note: bend_note,
    };

    // 04-summit-crest: highest elevation point (or 50% if flat).
    let (summit_d, summit_note) = if relief_m >= 10.0 {
        (
            max_d,
            format!("Highest point ({max_y:.0} m): inspect crest reward, summit vista, and hut"),
        )
    } else {
        (
            length * 0.50,
            "Flat route midpoint (50%): inspect mid-course landmark and framing".to_owned(),
        )
    };
    let stop_summit = TourStop {
        name: "04-summit-crest".to_owned(),
        distance_m: round_tenth(clamp_or_wrap(summit_d)),
        camera: "chase",
        note: summit_note,
    };

    // 05-fast-descent: midpoint of the steepest sustained descent (or 75% if flat).
    let (descent_d, descent_note) = find_main_descent_midpoint(course, length, step_m, max_d)
        .unwrap_or_else(|| {
            (
                length * 0.75,
                "Flat route 75% return-leg sightline check".to_owned(),
            )
        });
    let stop_descent = TourStop {
        name: "05-fast-descent".to_owned(),
        distance_m: round_tenth(clamp_or_wrap(descent_d)),
        camera: "chase",
        note: descent_note,
    };

    // 06-aerial-overview: highest point (or midpoint), helicopter camera.
    let (aerial_d, aerial_note) = if relief_m >= 10.0 {
        (
            max_d,
            format!("Aerial overview from summit ({max_y:.0} m) of road ribbon and terrain"),
        )
    } else {
        (
            length * 0.50,
            "Aerial overview from course midpoint of road ribbon and terrain".to_owned(),
        )
    };
    let stop_aerial = TourStop {
        name: "06-aerial-overview".to_owned(),
        distance_m: round_tenth(clamp_or_wrap(aerial_d)),
        camera: "helicopter",
        note: aerial_note,
    };

    vec![
        stop_start,
        stop_climb,
        stop_bend,
        stop_summit,
        stop_descent,
        stop_aerial,
    ]
}

fn find_main_climb_midpoint(
    course: &Course,
    length: f64,
    step_m: f64,
    lowest_d: f64,
) -> Option<(f64, String)> {
    let steps = (length / step_m).ceil() as usize;
    let start_offset = if course.is_closed() { lowest_d } else { 0.0 };

    let mut low_s = 0.0_f64;
    let mut low_y = f64::from(course.elevation_at(start_offset));
    let mut peak_s = 0.0_f64;
    let mut peak_y = low_y;

    let mut best: Option<(f64, f64, f64)> = None; // (gain, start_s, end_s)

    for i in 1..=steps {
        let rel_s = (i as f64 * step_m).min(length);
        let raw_d = start_offset + rel_s;
        let d = if course.is_closed() {
            raw_d.rem_euclid(length)
        } else {
            raw_d.min(length)
        };
        let y = f64::from(course.elevation_at(d));

        if y > peak_y {
            peak_y = y;
            peak_s = rel_s;
        } else if peak_y - y >= 20.0 {
            let gain = peak_y - low_y;
            if gain >= 15.0 && best.is_none_or(|(bg, _, _)| gain > bg) {
                best = Some((gain, low_s, peak_s));
            }
            low_s = rel_s;
            low_y = y;
            peak_s = rel_s;
            peak_y = y;
        }
        if y < low_y {
            low_s = rel_s;
            low_y = y;
            peak_s = rel_s;
            peak_y = y;
        }
    }
    let final_gain = peak_y - low_y;
    if final_gain >= 15.0 && best.is_none_or(|(bg, _, _)| final_gain > bg) {
        best = Some((final_gain, low_s, peak_s));
    }

    let (gain, s0, s1) = best?;
    let mid_d = start_offset + 0.5 * (s0 + s1);
    let wrapped = if course.is_closed() {
        mid_d.rem_euclid(length)
    } else {
        mid_d.clamp(0.0, length)
    };
    let grade = course.grade_pct_at(wrapped);
    Some((
        wrapped,
        format!("Midpoint of primary climb (+{gain:.0} m gain, {grade:+.1}% grade)"),
    ))
}

fn find_main_descent_midpoint(
    course: &Course,
    length: f64,
    step_m: f64,
    highest_d: f64,
) -> Option<(f64, String)> {
    let steps = (length / step_m).ceil() as usize;
    let start_offset = if course.is_closed() { highest_d } else { 0.0 };

    // Prefer sustained fast downhill spans (<= -2.5%), falling back to gentler drops (<= -1.5%).
    for threshold in [-2.5_f32, -1.5_f32] {
        let mut span_start: Option<(f64, f64)> = None; // (rel_s, y)
        let mut best: Option<(f64, f64, f64, f64)> = None; // (score, s0, s1, drop_m)

        let mut finish_span = |s0: f64, y0: f64, s1: f64, y1: f64| {
            let drop = y0 - y1;
            let span_len = (s1 - s0).max(1.0);
            let avg_slope = drop / span_len;
            // Weight both total vertical drop and steepness so the headline fast descent wins.
            let score = drop * (1.0 + avg_slope * 8.0);
            if drop >= 15.0 && best.is_none_or(|(bs, _, _, _)| score > bs) {
                best = Some((score, s0, s1, drop));
            }
        };

        for i in 0..=steps {
            let rel_s = (i as f64 * step_m).min(length);
            let raw_d = start_offset + rel_s;
            let d = if course.is_closed() {
                raw_d.rem_euclid(length)
            } else {
                raw_d.min(length)
            };
            let g = course.grade_pct_at(d);
            let y = f64::from(course.elevation_at(d));

            if g <= threshold {
                if span_start.is_none() {
                    span_start = Some((rel_s, y));
                }
            } else if let Some((s0, y0)) = span_start.take() {
                finish_span(s0, y0, rel_s, y);
            }
        }
        if let Some((s0, y0)) = span_start.take() {
            let end_d = if course.is_closed() {
                (start_offset + length).rem_euclid(length)
            } else {
                length
            };
            let end_y = f64::from(course.elevation_at(end_d));
            finish_span(s0, y0, length, end_y);
        }

        if let Some((_, s0, s1, drop)) = best {
            let mid_d = start_offset + 0.5 * (s0 + s1);
            let wrapped = if course.is_closed() {
                mid_d.rem_euclid(length)
            } else {
                mid_d.clamp(0.0, length)
            };
            let grade = course.grade_pct_at(wrapped);
            return Some((
                wrapped,
                format!("Midpoint of steepest descent (-{drop:.0} m drop, {grade:+.1}% grade)"),
            ));
        }
    }

    None
}

fn find_tightest_bend_approach(course: &Course, length: f64) -> Option<(f64, String)> {
    let mut tightest: Option<(f64, f64, f64)> = None; // (radius, abs_deg, start_s3d)
    for seg in course.raw_segments() {
        let Some((radius, angle)) = seg.arc else {
            continue;
        };
        let deg = angle.abs().to_degrees();
        let better = match tightest {
            None => true,
            Some((best_r, best_deg, _)) => {
                radius < best_r - 1.0e-6 || ((radius - best_r).abs() <= 1.0e-6 && deg > best_deg)
            }
        };
        if better {
            tightest = Some((radius, deg, seg.s_3d0));
        }
    }

    let (radius, deg, start_s3d) = tightest?;
    let lead_in = 35.0_f64.min(length * 0.25);
    let approach = if course.is_closed() {
        (start_s3d - lead_in).rem_euclid(length)
    } else {
        (start_s3d - lead_in).max(0.0)
    };
    Some((
        approach,
        format!(
            "35 m before tightest bend (R={radius:.0} m, {deg:.0} deg): inspect easement, outside vista, and signage"
        ),
    ))
}

/// Render a `960 x 720` dark-slate travel-poster top-down course map SVG.
#[must_use]
pub fn render_map_svg(course: &Course, report: &CourseLintReport) -> String {
    const W: f64 = 960.0;
    const H: f64 = 720.0;
    const CARD_X: f64 = 20.0;
    const CARD_Y: f64 = 88.0;
    const CARD_W: f64 = 920.0;
    const CARD_H: f64 = 566.0;
    const PAD: f64 = 42.0;

    let length = course.length_m();
    let samples = ((length / 16.0).round() as usize).clamp(320, 1_500);
    let mut pts = Vec::with_capacity(samples + 1);
    let mut min_x = f64::INFINITY;
    let mut max_x = f64::NEG_INFINITY;
    let mut min_z = f64::INFINITY;
    let mut max_z = f64::NEG_INFINITY;

    for i in 0..=samples {
        let d = if i == samples {
            if course.is_closed() { 0.0 } else { length }
        } else {
            length * (i as f64) / (samples as f64)
        };
        let p = course.position_at(d);
        let x = f64::from(p[0]);
        let z = f64::from(p[2]);
        let g = course.grade_pct_at(d);
        min_x = min_x.min(x);
        max_x = max_x.max(x);
        min_z = min_z.min(z);
        max_z = max_z.max(z);
        pts.push((x, z, g));
    }

    let span_x = (max_x - min_x).max(1.0);
    let span_z = (max_z - min_z).max(1.0);
    let inner_w = CARD_W - 2.0 * PAD;
    let inner_h = CARD_H - 2.0 * PAD;
    let scale = (inner_w / span_x).min(inner_h / span_z);
    let used_w = span_x * scale;
    let used_h = span_z * scale;
    let ox = CARD_X + PAD + (inner_w - used_w) * 0.5;
    let oy = CARD_Y + PAD + (inner_h - used_h) * 0.5;

    // +X is East (right), +Z is North (up -> smaller SVG y).
    let map_xy =
        |x: f64, z: f64| -> (f64, f64) { (ox + (x - min_x) * scale, oy + (max_z - z) * scale) };
    let map_tangent = |d: f64| -> (f64, f64) {
        let t = course.tangent_at(d);
        let dx = f64::from(t[0]);
        let dy = -f64::from(t[2]);
        let norm = dx.hypot(dy).max(1.0e-6);
        (dx / norm, dy / norm)
    };

    let mut out = String::with_capacity(64 * 1024);
    let _ = writeln!(
        out,
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"{W}\" height=\"{H}\" viewBox=\"0 0 {W} {H}\">"
    );
    out.push_str("<defs><marker id=\"startArrow\" markerWidth=\"8\" markerHeight=\"8\" refX=\"6\" refY=\"3\" orient=\"auto\"><path d=\"M0,0 L7,3 L0,6 Z\" fill=\"#f8fafc\"/></marker></defs>\n");

    // Dark-slate travel-poster backdrop & header bar.
    let _ = writeln!(out, "<rect width=\"{W}\" height=\"{H}\" fill=\"#12171e\"/>");
    let _ = writeln!(
        out,
        "<rect x=\"0\" y=\"0\" width=\"{W}\" height=\"76\" fill=\"#18202b\"/>"
    );
    let _ = writeln!(
        out,
        "<line x1=\"0\" y1=\"76\" x2=\"{W}\" y2=\"76\" stroke=\"#293445\" stroke-width=\"1\"/>"
    );

    let title = xml_escape(course.name());
    let m = &report.metrics;
    let min_r_str = if m.min_radius_m.is_finite() {
        format!("{:.0} m", m.min_radius_m)
    } else {
        "n/a".to_owned()
    };
    let _ = writeln!(
        out,
        "<text x=\"24\" y=\"33\" font-family=\"sans-serif\" font-size=\"22\" font-weight=\"700\" fill=\"#f1f5f9\">{title}</text>"
    );
    let _ = writeln!(
        out,
        "<text x=\"24\" y=\"57\" font-family=\"sans-serif\" font-size=\"13\" fill=\"#94a3b8\">{:.2} km  &#183;  +{:.0} m ascent  &#183;  200 W lap {}  &#183;  min R {}  &#183;  theme: {}</text>",
        m.length_m / 1000.0,
        m.total_ascent_m,
        format_duration(m.sim_lap_time_s),
        min_r_str,
        xml_escape(course.theme()),
    );
    write_status_badge(&mut out, report, 796.0, 20.0, 140.0, 34.0);

    // Map card + subtle coordinate grid.
    let _ = writeln!(
        out,
        "<rect x=\"{CARD_X}\" y=\"{CARD_Y}\" width=\"{CARD_W}\" height=\"{CARD_H}\" rx=\"10\" fill=\"#161d27\" stroke=\"#293445\" stroke-width=\"1\"/>"
    );
    for col in 1..4 {
        let gx = CARD_X + CARD_W * (col as f64) / 4.0;
        let _ = writeln!(
            out,
            "<line x1=\"{gx:.1}\" y1=\"{CARD_Y}\" x2=\"{gx:.1}\" y2=\"{:.1}\" stroke=\"#1f2937\" stroke-width=\"1\"/>",
            CARD_Y + CARD_H
        );
    }
    for row in 1..3 {
        let gy = CARD_Y + CARD_H * (row as f64) / 3.0;
        let _ = writeln!(
            out,
            "<line x1=\"{CARD_X}\" y1=\"{gy:.1}\" x2=\"{:.1}\" y2=\"{gy:.1}\" stroke=\"#1f2937\" stroke-width=\"1\"/>",
            CARD_X + CARD_W
        );
    }

    // Road outer dark casing & inner rim.
    let mut poly_points = String::with_capacity(pts.len() * 12);
    for &(x, z, _) in &pts {
        let (px, py) = map_xy(x, z);
        let _ = write!(poly_points, "{px:.1},{py:.1} ");
    }
    let _ = writeln!(
        out,
        "<polyline fill=\"none\" stroke=\"#090d12\" stroke-width=\"8.5\" stroke-linejoin=\"round\" stroke-linecap=\"round\" points=\"{poly_points}\"/>"
    );
    let _ = writeln!(
        out,
        "<polyline fill=\"none\" stroke=\"#283445\" stroke-width=\"5.8\" stroke-linejoin=\"round\" stroke-linecap=\"round\" points=\"{poly_points}\"/>"
    );

    // Grade-coloured road segments.
    for win in pts.windows(2) {
        let (x0, y0) = map_xy(win[0].0, win[0].1);
        let (x1, y1) = map_xy(win[1].0, win[1].1);
        let color = grade_bucket_color(win[0].2);
        let _ = writeln!(
            out,
            "<line x1=\"{x0:.1}\" y1=\"{y0:.1}\" x2=\"{x1:.1}\" y2=\"{y1:.1}\" stroke=\"{color}\" stroke-width=\"3.6\" stroke-linecap=\"round\"/>"
        );
    }

    // Zone start ticks.
    for zone in course.zones() {
        let start_d = zone_travel_range(course, zone.start_m, zone.end_m).0;
        let p = course.position_at(start_d);
        let (px, py) = map_xy(f64::from(p[0]), f64::from(p[2]));
        let (tx, ty) = map_tangent(start_d);
        let (nx, ny) = (-ty, tx);
        let _ = writeln!(
            out,
            "<line x1=\"{:.1}\" y1=\"{:.1}\" x2=\"{:.1}\" y2=\"{:.1}\" stroke=\"#94a3b8\" stroke-width=\"1.6\"/>",
            px - nx * 7.0,
            py - ny * 7.0,
            px + nx * 7.0,
            py + ny * 7.0,
        );
        let lx = (px + nx * 12.0).clamp(CARD_X + 12.0, CARD_X + CARD_W - 60.0);
        let ly = (py + ny * 12.0).clamp(CARD_Y + 14.0, CARD_Y + CARD_H - 10.0);
        let _ = writeln!(
            out,
            "<text x=\"{lx:.1}\" y=\"{ly:.1}\" font-family=\"sans-serif\" font-size=\"9.5\" fill=\"#94a3b8\">{}</text>",
            xml_escape(&zone.id),
        );
    }

    // Crossings (bridge/viaduct paired brackets).
    for crossing in course.crossings() {
        let start = course.crossing_travel_start(crossing);
        let mid = start + crossing.length_m * 0.5;
        let end = start + crossing.length_m;
        for d in [start, end] {
            let p = course.position_at(d);
            let (px, py) = map_xy(f64::from(p[0]), f64::from(p[2]));
            let (tx, ty) = map_tangent(d);
            let (nx, ny) = (-ty, tx);
            let _ = writeln!(
                out,
                "<line x1=\"{:.1}\" y1=\"{:.1}\" x2=\"{:.1}\" y2=\"{:.1}\" stroke=\"#38bdf8\" stroke-width=\"2.2\" stroke-linecap=\"round\"/>",
                px - nx * 7.5,
                py - ny * 7.5,
                px + nx * 7.5,
                py + ny * 7.5,
            );
        }
        let pm = course.position_at(mid);
        let (mx, my) = map_xy(f64::from(pm[0]), f64::from(pm[2]));
        let _ = writeln!(
            out,
            "<circle cx=\"{mx:.1}\" cy=\"{my:.1}\" r=\"3.2\" fill=\"#38bdf8\" stroke=\"#0f172a\" stroke-width=\"1\"/>"
        );
    }

    // Pinned landmarks (gold diamonds + id).
    for lm in course.landmarks() {
        let d = course.landmark_distance(lm);
        let p = course.position_at(d);
        let (px, py) = map_xy(f64::from(p[0]), f64::from(p[2]));
        let (tx, ty) = map_tangent(d);
        // Rider right in SVG (+X right, -Z down) is (-ty, tx) when +Z is up.
        let side_sign = match lm.side {
            LandmarkSide::Left => -1.0,
            LandmarkSide::Right | LandmarkSide::Vista => 1.0,
            LandmarkSide::Span => 0.0,
        };
        let (nx, ny) = (-ty * side_sign, tx * side_sign);
        let dx = (px + nx * 13.0).clamp(CARD_X + 12.0, CARD_X + CARD_W - 12.0);
        let dy = (py + ny * 13.0).clamp(CARD_Y + 12.0, CARD_Y + CARD_H - 12.0);
        let r = 5.5;
        let _ = writeln!(
            out,
            "<polygon points=\"{dx:.1},{:.1} {:.1},{dy:.1} {dx:.1},{:.1} {:.1},{dy:.1}\" fill=\"#fbbf24\" stroke=\"#12171e\" stroke-width=\"1.4\"/>",
            dy - r,
            dx + r,
            dy + r,
            dx - r,
        );
        let lx = (dx + 8.0).clamp(CARD_X + 10.0, CARD_X + CARD_W - 68.0);
        let ly = (dy + 3.5).clamp(CARD_Y + 14.0, CARD_Y + CARD_H - 8.0);
        let _ = writeln!(
            out,
            "<text x=\"{lx:.1}\" y=\"{ly:.1}\" font-family=\"sans-serif\" font-size=\"10\" font-weight=\"600\" fill=\"#fde68a\">{}</text>",
            xml_escape(&lm.id),
        );
    }

    // Start/Finish marker (S, white ring + travel arrow).
    let p0 = course.position_at(0.0);
    let (sx0, sy0) = map_xy(f64::from(p0[0]), f64::from(p0[2]));
    let (stx, sty) = map_tangent(0.0);
    let _ = writeln!(
        out,
        "<line x1=\"{sx0:.1}\" y1=\"{sy0:.1}\" x2=\"{:.1}\" y2=\"{:.1}\" stroke=\"#f8fafc\" stroke-width=\"2.2\" marker-end=\"url(#startArrow)\"/>",
        sx0 + stx * 28.0,
        sy0 + sty * 28.0,
    );
    let _ = writeln!(
        out,
        "<circle cx=\"{sx0:.1}\" cy=\"{sy0:.1}\" r=\"10\" fill=\"#0f172a\" stroke=\"#f8fafc\" stroke-width=\"2.5\"/>"
    );
    let _ = writeln!(
        out,
        "<text x=\"{sx0:.1}\" y=\"{:.1}\" text-anchor=\"middle\" font-family=\"sans-serif\" font-size=\"11\" font-weight=\"700\" fill=\"#f8fafc\">S</text>",
        sy0 + 4.0,
    );

    // Tour stop numbered badges (1..6).
    let stops = plan_tour_stops(course);
    let mut placed_badges: Vec<(f64, f64)> = Vec::with_capacity(stops.len());
    for (idx, stop) in stops.iter().enumerate() {
        let p = course.position_at(stop.distance_m);
        let (rx, ry) = map_xy(f64::from(p[0]), f64::from(p[2]));
        let (tx, ty) = map_tangent(stop.distance_m);
        let mut nx = -ty;
        let mut ny = tx;
        let mut bx = rx + nx * 21.0;
        let mut by = ry + ny * 21.0;

        // Flip to the opposite normal side if colliding with an earlier badge (e.g. stops 4 & 6).
        if placed_badges
            .iter()
            .any(|&(px, py)| (bx - px).hypot(by - py) < 22.0)
        {
            nx = -nx;
            ny = -ny;
            bx = rx + nx * 21.0;
            by = ry + ny * 21.0;
        }
        bx = bx.clamp(CARD_X + 16.0, CARD_X + CARD_W - 16.0);
        by = by.clamp(CARD_Y + 16.0, CARD_Y + CARD_H - 16.0);
        placed_badges.push((bx, by));

        let fill = if stop.camera == "helicopter" {
            "#38bdf8"
        } else {
            "#f8fafc"
        };
        let _ = writeln!(
            out,
            "<line x1=\"{rx:.1}\" y1=\"{ry:.1}\" x2=\"{bx:.1}\" y2=\"{by:.1}\" stroke=\"{fill}\" stroke-width=\"1.2\" stroke-opacity=\"0.75\"/>"
        );
        let _ = writeln!(
            out,
            "<circle cx=\"{rx:.1}\" cy=\"{ry:.1}\" r=\"3\" fill=\"{fill}\" stroke=\"#0f172a\" stroke-width=\"1\"/>"
        );
        let _ = writeln!(
            out,
            "<circle cx=\"{bx:.1}\" cy=\"{by:.1}\" r=\"10\" fill=\"{fill}\" stroke=\"#0f172a\" stroke-width=\"2\"/>"
        );
        let _ = writeln!(
            out,
            "<text x=\"{bx:.1}\" y=\"{:.1}\" text-anchor=\"middle\" font-family=\"sans-serif\" font-size=\"11\" font-weight=\"700\" fill=\"#0f172a\">{}</text>",
            by + 4.0,
            idx + 1,
        );
    }

    // Scale bar (bottom-left of map card) and North arrow (top-right of map card).
    let bar_m = nice_bar(span_x.max(span_z));
    let bar_px = (bar_m * scale).clamp(32.0, 220.0);
    let bx = CARD_X + 18.0;
    let by = CARD_Y + CARD_H - 18.0;
    let _ = writeln!(
        out,
        "<line x1=\"{bx:.1}\" y1=\"{by:.1}\" x2=\"{:.1}\" y2=\"{by:.1}\" stroke=\"#cbd5e1\" stroke-width=\"2.2\"/>",
        bx + bar_px,
    );
    let _ = writeln!(
        out,
        "<line x1=\"{bx:.1}\" y1=\"{:.1}\" x2=\"{bx:.1}\" y2=\"{:.1}\" stroke=\"#cbd5e1\" stroke-width=\"2\"/>",
        by - 4.0,
        by + 4.0,
    );
    let _ = writeln!(
        out,
        "<line x1=\"{:.1}\" y1=\"{:.1}\" x2=\"{:.1}\" y2=\"{:.1}\" stroke=\"#cbd5e1\" stroke-width=\"2\"/>",
        bx + bar_px,
        by - 4.0,
        bx + bar_px,
        by + 4.0,
    );
    let _ = writeln!(
        out,
        "<text x=\"{bx:.1}\" y=\"{:.1}\" font-family=\"sans-serif\" font-size=\"11\" fill=\"#cbd5e1\">{}</text>",
        by - 7.0,
        bar_label(bar_m),
    );

    let nx_pos = CARD_X + CARD_W - 24.0;
    let ny_pos = CARD_Y + 26.0;
    let _ = writeln!(
        out,
        "<polygon points=\"{nx_pos:.1},{:.1} {:.1},{:.1} {:.1},{:.1}\" fill=\"#cbd5e1\"/>",
        ny_pos - 12.0,
        nx_pos - 5.0,
        ny_pos + 2.0,
        nx_pos + 5.0,
        ny_pos + 2.0,
    );
    let _ = writeln!(
        out,
        "<text x=\"{nx_pos:.1}\" y=\"{:.1}\" text-anchor=\"middle\" font-family=\"sans-serif\" font-size=\"10\" font-weight=\"700\" fill=\"#94a3b8\">N</text>",
        ny_pos + 15.0,
    );

    // Bottom legend bar.
    let ly = 688.0;
    let legend_items = [
        (GRADE_DOWNHILL_HEX, "< -3%"),
        (GRADE_GENTLE_HEX, "-3%..+2.5%"),
        (GRADE_MODERATE_HEX, "+2.5%..+7%"),
        (GRADE_STEEP_HEX, "> +7%"),
    ];
    let mut lx = 24.0;
    for (color, label) in legend_items {
        let _ = writeln!(
            out,
            "<rect x=\"{lx:.1}\" y=\"{:.1}\" width=\"18\" height=\"6\" rx=\"3\" fill=\"{color}\"/>",
            ly - 6.0,
        );
        let _ = writeln!(
            out,
            "<text x=\"{:.1}\" y=\"{ly:.1}\" font-family=\"sans-serif\" font-size=\"11.5\" fill=\"#cbd5e1\">{label}</text>",
            lx + 24.0,
        );
        lx += 112.0;
    }

    // Annotation legend items on the right side of the footer.
    let _ = writeln!(
        out,
        "<circle cx=\"542\" cy=\"{:.1}\" r=\"6\" fill=\"#0f172a\" stroke=\"#f8fafc\" stroke-width=\"1.8\"/><text x=\"542\" y=\"{:.1}\" text-anchor=\"middle\" font-family=\"sans-serif\" font-size=\"8\" font-weight=\"700\" fill=\"#f8fafc\">S</text><text x=\"554\" y=\"{ly:.1}\" font-family=\"sans-serif\" font-size=\"11\" fill=\"#94a3b8\">Start</text>",
        ly - 3.5,
        ly - 0.5,
    );
    let _ = writeln!(
        out,
        "<line x1=\"602\" y1=\"{:.1}\" x2=\"602\" y2=\"{:.1}\" stroke=\"#38bdf8\" stroke-width=\"2.2\"/><line x1=\"608\" y1=\"{:.1}\" x2=\"608\" y2=\"{:.1}\" stroke=\"#38bdf8\" stroke-width=\"2.2\"/><text x=\"616\" y=\"{ly:.1}\" font-family=\"sans-serif\" font-size=\"11\" fill=\"#94a3b8\">Bridge</text>",
        ly - 9.0,
        ly + 2.0,
        ly - 9.0,
        ly + 2.0,
    );
    let _ = writeln!(
        out,
        "<polygon points=\"676,{:.1} 681,{:.1} 676,{:.1} 671,{:.1}\" fill=\"#fbbf24\"/><text x=\"688\" y=\"{ly:.1}\" font-family=\"sans-serif\" font-size=\"11\" fill=\"#94a3b8\">Landmark</text>",
        ly - 8.5,
        ly - 3.5,
        ly + 1.5,
        ly - 3.5,
    );
    let _ = writeln!(
        out,
        "<circle cx=\"766\" cy=\"{:.1}\" r=\"6.5\" fill=\"#f8fafc\" stroke=\"#0f172a\" stroke-width=\"1.2\"/><text x=\"766\" y=\"{:.1}\" text-anchor=\"middle\" font-family=\"sans-serif\" font-size=\"8.5\" font-weight=\"700\" fill=\"#0f172a\">1</text><text x=\"778\" y=\"{ly:.1}\" font-family=\"sans-serif\" font-size=\"11\" fill=\"#94a3b8\">Tour stops (6=aerial)</text>",
        ly - 3.5,
        ly - 0.5,
    );

    out.push_str("</svg>\n");
    out
}

/// Render a `960 x 360` dark-slate elevation and 200 W ride-time profile SVG.
#[must_use]
pub fn render_profile_svg(course: &Course, report: &CourseLintReport) -> String {
    const W: f64 = 960.0;
    const H: f64 = 360.0;
    const LEFT: f64 = 66.0;
    const RIGHT: f64 = 936.0;
    const TOP: f64 = 66.0;
    const BOTTOM: f64 = 286.0;
    const PLOT_W: f64 = RIGHT - LEFT;
    const PLOT_H: f64 = BOTTOM - TOP;

    let length = course.length_m().max(1.0);
    let step_m = (length / 480.0).clamp(2.0, 80.0);
    let profile = course.profile(step_m);
    let trace = simulate_200w_trace(course);

    let mut min_e = f64::INFINITY;
    let mut max_e = f64::NEG_INFINITY;
    for pt in &profile {
        let e = f64::from(pt.elevation_m);
        min_e = min_e.min(e);
        max_e = max_e.max(e);
    }
    if !min_e.is_finite() || !max_e.is_finite() {
        min_e = 0.0;
        max_e = 100.0;
    }

    let raw_span = (max_e - min_e).max(20.0);
    let y_tick = nice_elev_step(raw_span);
    let y_min = (min_e.min(0.0) / y_tick).floor() * y_tick;
    let y_max = ((max_e + raw_span * 0.22) / y_tick).ceil() * y_tick;
    let y_span = (y_max - y_min).max(y_tick);

    let x_of = |d: f64| -> f64 { LEFT + (d.clamp(0.0, length) / length) * PLOT_W };
    let y_of = |e: f64| -> f64 { BOTTOM - ((e - y_min) / y_span).clamp(0.0, 1.0) * PLOT_H };

    let mut out = String::with_capacity(48 * 1024);
    let _ = writeln!(
        out,
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"{W}\" height=\"{H}\" viewBox=\"0 0 {W} {H}\">"
    );
    out.push_str("<defs><linearGradient id=\"elevFill\" x1=\"0\" y1=\"0\" x2=\"0\" y2=\"1\"><stop offset=\"0%\" stop-color=\"#3b5370\" stop-opacity=\"0.82\"/><stop offset=\"100%\" stop-color=\"#151e29\" stop-opacity=\"0.96\"/></linearGradient></defs>\n");

    // Backdrop & header.
    let _ = writeln!(out, "<rect width=\"{W}\" height=\"{H}\" fill=\"#12171e\"/>");
    let _ = writeln!(
        out,
        "<rect x=\"0\" y=\"0\" width=\"{W}\" height=\"54\" fill=\"#18202b\"/>"
    );
    let _ = writeln!(
        out,
        "<line x1=\"0\" y1=\"54\" x2=\"{W}\" y2=\"54\" stroke=\"#293445\" stroke-width=\"1\"/>"
    );
    let _ = writeln!(
        out,
        "<text x=\"24\" y=\"33\" font-family=\"sans-serif\" font-size=\"17\" font-weight=\"700\" fill=\"#f1f5f9\">{} &#8212; Elevation Profile</text>",
        xml_escape(course.name()),
    );
    let _ = writeln!(
        out,
        "<text x=\"784\" y=\"33\" text-anchor=\"end\" font-family=\"sans-serif\" font-size=\"12\" fill=\"#94a3b8\">{:.0}..{:.0} m  &#183;  +{:.0} m  &#183;  200 W {}</text>",
        min_e,
        max_e,
        report.metrics.total_ascent_m,
        format_duration(report.metrics.sim_lap_time_s),
    );
    write_status_badge(&mut out, report, 796.0, 12.0, 140.0, 30.0);

    // Plot card.
    let _ = writeln!(
        out,
        "<rect x=\"{LEFT}\" y=\"{TOP}\" width=\"{PLOT_W}\" height=\"{PLOT_H}\" fill=\"#161d27\" stroke=\"#293445\" stroke-width=\"1\"/>"
    );

    // Horizontal elevation gridlines + Y labels.
    let mut grid_e = y_min;
    while grid_e <= y_max + 1.0e-6 {
        let gy = y_of(grid_e);
        let _ = writeln!(
            out,
            "<line x1=\"{LEFT}\" y1=\"{gy:.1}\" x2=\"{RIGHT}\" y2=\"{gy:.1}\" stroke=\"#243041\" stroke-width=\"1\" stroke-dasharray=\"3 4\"/>"
        );
        let _ = writeln!(
            out,
            "<text x=\"{:.1}\" y=\"{:.1}\" text-anchor=\"end\" font-family=\"sans-serif\" font-size=\"10.5\" fill=\"#94a3b8\">{grid_e:.0} m</text>",
            LEFT - 8.0,
            gy + 3.5,
        );
        grid_e += y_tick;
    }

    // Named segment shaded bands.
    for seg in course.named_segments() {
        let (s0, s1) = zone_travel_range(course, seg.start_m, seg.end_m);
        let x0 = x_of(s0.min(s1));
        let x1 = x_of(s0.max(s1));
        let bw = (x1 - x0).max(2.0);
        let (fill, label_color) = match seg.kind {
            NamedSegmentKind::Climb => ("#f2b84b", "#fcd34d"),
            NamedSegmentKind::Sprint => ("#38bdf8", "#7dd3fc"),
        };
        let _ = writeln!(
            out,
            "<rect x=\"{x0:.1}\" y=\"{TOP}\" width=\"{bw:.1}\" height=\"{PLOT_H}\" fill=\"{fill}\" fill-opacity=\"0.14\"/>"
        );
        let label = match &seg.category {
            Some(cat) if !cat.is_empty() => format!("{} ({})", seg.name, cat),
            _ => seg.name.clone(),
        };
        let _ = writeln!(
            out,
            "<text x=\"{:.1}\" y=\"{:.1}\" font-family=\"sans-serif\" font-size=\"10\" font-weight=\"600\" fill=\"{label_color}\">{}</text>",
            (x0 + 4.0).min(RIGHT - 60.0),
            TOP + 13.0,
            xml_escape(&label),
        );
    }

    // Red translucent highlight bands for ride-time-pacing dead-stretch findings.
    let dead_bands = dead_stretch_bands(course, report);
    for (d0, d1) in dead_bands {
        let x0 = x_of(d0);
        let x1 = x_of(d1);
        let bw = (x1 - x0).max(4.0);
        let _ = writeln!(
            out,
            "<rect x=\"{x0:.1}\" y=\"{TOP}\" width=\"{bw:.1}\" height=\"{PLOT_H}\" fill=\"#e85d4a\" fill-opacity=\"0.22\" stroke=\"#e85d4a\" stroke-opacity=\"0.65\" stroke-width=\"1\" stroke-dasharray=\"4 3\"/>"
        );
        let _ = writeln!(
            out,
            "<text x=\"{:.1}\" y=\"{:.1}\" font-family=\"sans-serif\" font-size=\"9.5\" font-weight=\"600\" fill=\"#fca5a5\">dead stretch</text>",
            (x0 + 4.0).min(RIGHT - 64.0),
            TOP + 25.0,
        );
    }

    // Filled matte elevation silhouette.
    if !profile.is_empty() {
        let mut path = format!("M {LEFT:.1} {BOTTOM:.1}");
        for pt in &profile {
            let px = x_of(pt.distance_m);
            let py = y_of(f64::from(pt.elevation_m));
            let _ = write!(path, " L {px:.1} {py:.1}");
        }
        let _ = write!(path, " L {RIGHT:.1} {BOTTOM:.1} Z");
        let _ = writeln!(out, "<path d=\"{path}\" fill=\"url(#elevFill)\"/>");

        // Grade-coloured ridge stroke along the top of the silhouette.
        for win in profile.windows(2) {
            let x0 = x_of(win[0].distance_m);
            let y0 = y_of(f64::from(win[0].elevation_m));
            let x1 = x_of(win[1].distance_m);
            let y1 = y_of(f64::from(win[1].elevation_m));
            let mid_d = 0.5 * (win[0].distance_m + win[1].distance_m);
            let color = grade_bucket_color(course.grade_pct_at(mid_d));
            let _ = writeln!(
                out,
                "<line x1=\"{x0:.1}\" y1=\"{y0:.1}\" x2=\"{x1:.1}\" y2=\"{y1:.1}\" stroke=\"{color}\" stroke-width=\"2.6\" stroke-linecap=\"round\"/>"
            );
        }
    }

    // Vertical markers for crossings.
    for crossing in course.crossings() {
        let mid = course.crossing_travel_start(crossing) + crossing.length_m * 0.5;
        let cx = x_of(mid);
        let cy = y_of(f64::from(course.elevation_at(mid)));
        let _ = writeln!(
            out,
            "<line x1=\"{cx:.1}\" y1=\"{cy:.1}\" x2=\"{cx:.1}\" y2=\"{BOTTOM:.1}\" stroke=\"#38bdf8\" stroke-width=\"1.2\" stroke-dasharray=\"3 3\" stroke-opacity=\"0.8\"/>"
        );
        let _ = writeln!(
            out,
            "<rect x=\"{:.1}\" y=\"{:.1}\" width=\"6\" height=\"6\" fill=\"#38bdf8\" stroke=\"#0f172a\" stroke-width=\"1\"/>",
            cx - 3.0,
            cy - 3.0,
        );
    }

    // Vertical markers for pinned landmarks.
    for lm in course.landmarks() {
        let d = course.landmark_distance(lm);
        let lx = x_of(d);
        let ly = y_of(f64::from(course.elevation_at(d)));
        let _ = writeln!(
            out,
            "<line x1=\"{lx:.1}\" y1=\"{ly:.1}\" x2=\"{lx:.1}\" y2=\"{BOTTOM:.1}\" stroke=\"#fbbf24\" stroke-width=\"1\" stroke-dasharray=\"2 3\" stroke-opacity=\"0.75\"/>"
        );
        let _ = writeln!(
            out,
            "<polygon points=\"{lx:.1},{:.1} {:.1},{ly:.1} {lx:.1},{:.1} {:.1},{ly:.1}\" fill=\"#fbbf24\" stroke=\"#12171e\" stroke-width=\"1\"/>",
            ly - 4.5,
            lx + 4.5,
            ly + 4.5,
            lx - 4.5,
        );
        let _ = writeln!(
            out,
            "<text x=\"{:.1}\" y=\"{:.1}\" font-family=\"sans-serif\" font-size=\"9.5\" fill=\"#fde68a\">{}</text>",
            (lx + 5.0).min(RIGHT - 56.0),
            (ly - 6.0).max(TOP + 12.0),
            xml_escape(&lm.id),
        );
    }

    // Numbered tour-stop pins (1..6).
    let stops = plan_tour_stops(course);
    let mut placed_pins: Vec<(f64, f64)> = Vec::with_capacity(stops.len());
    for (idx, stop) in stops.iter().enumerate() {
        let sx = x_of(stop.distance_m);
        let sy = y_of(f64::from(course.elevation_at(stop.distance_m)));
        let mut pin_y = (sy - 24.0).max(TOP + 14.0);
        if placed_pins
            .iter()
            .any(|&(px, py)| (sx - px).abs() < 22.0 && (pin_y - py).abs() < 22.0)
        {
            pin_y = if pin_y > TOP + 38.0 {
                pin_y - 24.0
            } else {
                (pin_y + 24.0).min(BOTTOM - 14.0)
            };
        }
        placed_pins.push((sx, pin_y));

        let fill = if stop.camera == "helicopter" {
            "#38bdf8"
        } else {
            "#f8fafc"
        };
        let _ = writeln!(
            out,
            "<line x1=\"{sx:.1}\" y1=\"{sy:.1}\" x2=\"{sx:.1}\" y2=\"{pin_y:.1}\" stroke=\"{fill}\" stroke-width=\"1.3\" stroke-opacity=\"0.85\"/>"
        );
        let _ = writeln!(
            out,
            "<circle cx=\"{sx:.1}\" cy=\"{sy:.1}\" r=\"2.8\" fill=\"{fill}\" stroke=\"#0f172a\" stroke-width=\"1\"/>"
        );
        let _ = writeln!(
            out,
            "<circle cx=\"{sx:.1}\" cy=\"{pin_y:.1}\" r=\"9\" fill=\"{fill}\" stroke=\"#0f172a\" stroke-width=\"1.8\"/>"
        );
        let _ = writeln!(
            out,
            "<text x=\"{sx:.1}\" y=\"{:.1}\" text-anchor=\"middle\" font-family=\"sans-serif\" font-size=\"10\" font-weight=\"700\" fill=\"#0f172a\">{}</text>",
            pin_y + 3.5,
            idx + 1,
        );
    }

    // X-axis ticks: distance (km) AND simulated 200 W ride time (mm:ss).
    let _ = writeln!(
        out,
        "<text x=\"{:.1}\" y=\"308\" text-anchor=\"end\" font-family=\"sans-serif\" font-size=\"10\" fill=\"#64748b\">dist</text>",
        LEFT - 8.0,
    );
    let _ = writeln!(
        out,
        "<text x=\"{:.1}\" y=\"325\" text-anchor=\"end\" font-family=\"sans-serif\" font-size=\"10\" fill=\"#38bdf8\">200W</text>",
        LEFT - 8.0,
    );

    let tick_step = nice_dist_step(length);
    let mut ticks = Vec::new();
    let mut d = 0.0;
    while d < length - tick_step * 0.35 {
        ticks.push(d);
        d += tick_step;
    }
    ticks.push(length);

    for dist_m in ticks {
        let tx = x_of(dist_m);
        let anchor = if dist_m <= 1.0e-6 {
            "start"
        } else if (dist_m - length).abs() <= 1.0e-6 {
            "end"
        } else {
            "middle"
        };
        let _ = writeln!(
            out,
            "<line x1=\"{tx:.1}\" y1=\"{BOTTOM:.1}\" x2=\"{tx:.1}\" y2=\"{:.1}\" stroke=\"#475569\" stroke-width=\"1.2\"/>",
            BOTTOM + 5.0,
        );
        let km = dist_m / 1000.0;
        let dist_label = if (km - km.round()).abs() < 0.05 {
            format!("{:.0} km", km.round())
        } else {
            format!("{km:.1} km")
        };
        let t_s = interpolate_trace_time(&trace, dist_m);
        let _ = writeln!(
            out,
            "<text x=\"{tx:.1}\" y=\"308\" text-anchor=\"{anchor}\" font-family=\"sans-serif\" font-size=\"11\" fill=\"#cbd5e1\">{dist_label}</text>"
        );
        let _ = writeln!(
            out,
            "<text x=\"{tx:.1}\" y=\"325\" text-anchor=\"{anchor}\" font-family=\"sans-serif\" font-size=\"10.5\" fill=\"#7dd3fc\">{}</text>",
            format_duration(t_s),
        );
    }

    let _ = writeln!(
        out,
        "<text x=\"{LEFT}\" y=\"348\" font-family=\"sans-serif\" font-size=\"10\" fill=\"#64748b\">Tour stops: 1 Start  &#183;  2 Mid-climb  &#183;  3 Tightest bend  &#183;  4 Summit crest  &#183;  5 Fast descent  &#183;  6 Aerial overview</text>"
    );

    out.push_str("</svg>\n");
    out
}

#[derive(Serialize)]
struct ReviewMetricsBundle<'a> {
    course_name: &'a str,
    slug: &'a str,
    ok: bool,
    error_count: usize,
    warning_count: usize,
    metrics: &'a CourseMetrics,
    findings: &'a [LintFinding],
    tour_stops: &'a [TourStop],
}

/// Write `<slug>-map.svg`, `<slug>-profile.svg`, `<slug>-metrics.json`, and `<slug>-stops.txt`
/// into `out_dir`.
///
/// # Errors
///
/// Returns any filesystem error encountered while creating `out_dir` or writing files.
pub fn write_review_sheet(
    course: &Course,
    report: &CourseLintReport,
    out_dir: &Path,
) -> io::Result<ReviewSheetFiles> {
    fs::create_dir_all(out_dir)?;

    let slug = course_slug(course.name());
    let map_svg = out_dir.join(format!("{slug}-map.svg"));
    let profile_svg = out_dir.join(format!("{slug}-profile.svg"));
    let metrics_json = out_dir.join(format!("{slug}-metrics.json"));
    let stops_txt = out_dir.join(format!("{slug}-stops.txt"));

    let stops = plan_tour_stops(course);

    fs::write(&map_svg, render_map_svg(course, report))?;
    fs::write(&profile_svg, render_profile_svg(course, report))?;

    let bundle = ReviewMetricsBundle {
        course_name: &report.course_name,
        slug: &slug,
        ok: report.is_ok(),
        error_count: report.error_count(),
        warning_count: report.warning_count(),
        metrics: &report.metrics,
        findings: &report.findings,
        tour_stops: &stops,
    };
    let json = serde_json::to_string_pretty(&bundle).map_err(io::Error::other)?;
    fs::write(&metrics_json, format!("{json}\n"))?;

    let mut stops_body = String::new();
    for stop in &stops {
        let _ = writeln!(
            stops_body,
            "{},{:.1},{}",
            stop.name, stop.distance_m, stop.camera
        );
    }
    fs::write(&stops_txt, stops_body)?;

    Ok(ReviewSheetFiles {
        slug,
        map_svg,
        profile_svg,
        metrics_json,
        stops_txt,
    })
}

fn dead_stretch_bands(course: &Course, report: &CourseLintReport) -> Vec<(f64, f64)> {
    let pacing_findings: Vec<&LintFinding> = report
        .findings
        .iter()
        .filter(|f| f.rule == "ride-time-pacing")
        .collect();
    if pacing_findings.is_empty() {
        return Vec::new();
    }

    let length = course.length_m();
    let beats = collect_pacing_beats(course);
    let mut bands = Vec::with_capacity(pacing_findings.len());

    for finding in pacing_findings {
        let Some(mid) = finding.distance_m else {
            continue;
        };
        let matched = beats
            .windows(2)
            .find(|pair| pair[1] - pair[0] >= 1.0 && mid >= pair[0] - 1.0 && mid <= pair[1] + 1.0);
        if let Some(pair) = matched {
            bands.push((pair[0].clamp(0.0, length), pair[1].clamp(0.0, length)));
        } else {
            let half = (length * 0.03).clamp(100.0, 400.0);
            bands.push(((mid - half).max(0.0), (mid + half).min(length)));
        }
    }
    bands
}

fn zone_travel_range(course: &Course, start_m: f64, end_m: f64) -> (f64, f64) {
    let length = course.length_m();
    if !course.is_reversed() {
        (start_m.clamp(0.0, length), end_m.clamp(0.0, length))
    } else {
        (
            (length - end_m).clamp(0.0, length),
            (length - start_m).clamp(0.0, length),
        )
    }
}

fn write_status_badge(out: &mut String, report: &CourseLintReport, x: f64, y: f64, w: f64, h: f64) {
    let errors = report.error_count();
    let warnings = report.warning_count();
    let (bg, border, fg, text) = if !report.is_ok() {
        (
            "#451a1a",
            "#e85d4a",
            "#fecaca",
            format!("FAIL ({errors} err)"),
        )
    } else if warnings > 0 {
        (
            "#3d2f14",
            "#f2b84b",
            "#fde68a",
            format!("PASS ({warnings} warn)"),
        )
    } else {
        ("#143927", "#6cc28e", "#bbf7d0", "PASS".to_owned())
    };
    let _ = writeln!(
        out,
        "<rect x=\"{x:.1}\" y=\"{y:.1}\" width=\"{w:.1}\" height=\"{h:.1}\" rx=\"7\" fill=\"{bg}\" stroke=\"{border}\" stroke-width=\"1.4\"/>"
    );
    let _ = writeln!(
        out,
        "<text x=\"{:.1}\" y=\"{:.1}\" text-anchor=\"middle\" font-family=\"sans-serif\" font-size=\"12\" font-weight=\"700\" fill=\"{fg}\">{text}</text>",
        x + w * 0.5,
        y + h * 0.5 + 4.5,
    );
}

fn grade_bucket_color(grade_pct: f32) -> &'static str {
    if grade_pct < -3.0 {
        GRADE_DOWNHILL_HEX
    } else if grade_pct <= 2.5 {
        GRADE_GENTLE_HEX
    } else if grade_pct <= 7.0 {
        GRADE_MODERATE_HEX
    } else {
        GRADE_STEEP_HEX
    }
}

fn round_tenth(v: f64) -> f64 {
    (v * 10.0).round() / 10.0
}

fn nice_bar(span_m: f64) -> f64 {
    for bar in [100.0, 200.0, 500.0, 1_000.0, 2_000.0, 5_000.0, 10_000.0] {
        if bar >= span_m * 0.16 {
            return bar;
        }
    }
    10_000.0
}

fn bar_label(meters: f64) -> String {
    if meters >= 1000.0 {
        format!("{} km", (meters / 1000.0).round())
    } else {
        format!("{meters:.0} m")
    }
}

fn nice_elev_step(span_m: f64) -> f64 {
    for step in [10.0, 20.0, 25.0, 50.0, 100.0, 200.0, 250.0, 500.0] {
        if span_m / step <= 5.5 {
            return step;
        }
    }
    500.0
}

fn nice_dist_step(length_m: f64) -> f64 {
    for step in [
        200.0, 500.0, 1_000.0, 2_000.0, 2_500.0, 5_000.0, 10_000.0, 20_000.0,
    ] {
        if length_m / step <= 8.5 {
            return step;
        }
    }
    20_000.0
}

fn xml_escape(text: &str) -> String {
    text.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
}

#[cfg(test)]
mod tests {
    use std::str::FromStr;

    use serde_json::json;

    use super::*;
    use crate::lint::lint_course;

    #[test]
    fn tour_stops_for_penguin_pass_are_deterministic_and_cover_six_acts() {
        let course = Course::penguin_pass();
        let stops_a = plan_tour_stops(&course);
        let stops_b = plan_tour_stops(&course);
        assert_eq!(stops_a, stops_b);
        assert_eq!(stops_a.len(), 6);

        let names: Vec<&str> = stops_a.iter().map(|s| s.name.as_str()).collect();
        assert_eq!(
            names,
            vec![
                "01-start",
                "02-mid-climb",
                "03-tightest-bend",
                "04-summit-crest",
                "05-fast-descent",
                "06-aerial-overview",
            ]
        );
        assert_eq!(stops_a[0].distance_m, 20.0);
        assert_eq!(stops_a[0].camera, "chase");
        assert_eq!(stops_a[5].camera, "helicopter");
        assert_eq!(stops_a[3].distance_m, stops_a[5].distance_m);

        for stop in &stops_a {
            assert!(
                (0.0..=course.length_m()).contains(&stop.distance_m),
                "stop {} out of range: {}",
                stop.name,
                stop.distance_m
            );
            assert!(!stop.note.is_empty());
        }
        // Summit elevation should be near the top of Penguin Pass (~750..850 m).
        let summit_y = course.elevation_at(stops_a[3].distance_m);
        assert!(summit_y > 700.0, "expected high summit, got {summit_y} m");
        // Descent stop should sit on a genuine downhill.
        let desc_g = course.grade_pct_at(stops_a[4].distance_m);
        assert!(
            desc_g < -2.0,
            "expected downhill at descent stop, got {desc_g}%"
        );
    }

    #[test]
    fn tour_stops_for_lonely_road_are_deterministic_and_valid() {
        let course = Course::lonely_road();
        let stops_a = plan_tour_stops(&course);
        let stops_b = plan_tour_stops(&course);
        assert_eq!(stops_a, stops_b);
        assert_eq!(stops_a.len(), 6);
        assert_eq!(stops_a[0].distance_m, 20.0);
        assert_eq!(stops_a[5].camera, "helicopter");
        assert_eq!(stops_a[3].distance_m, stops_a[5].distance_m);
        for stop in &stops_a {
            assert!((0.0..=course.length_m()).contains(&stop.distance_m));
            assert!(!stop.note.is_empty());
        }
    }

    #[test]
    fn tour_stops_for_dead_flat_course_use_percentage_fallbacks() {
        let doc = json!({
            "name": "Salt Flats",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [{"type": "line", "length_m": 2_000.0}],
            "grade": [{"type": "hold", "length_m": 2_000.0, "grade_pct": 0.0}]
        });
        let course = Course::from_str(&doc.to_string()).expect("flat course");
        let stops = plan_tour_stops(&course);
        assert_eq!(stops.len(), 6);
        assert_eq!(stops[0].distance_m, 20.0);
        assert!((stops[1].distance_m - 500.0).abs() < 0.2);
        assert!((stops[2].distance_m - 800.0).abs() < 0.2);
        assert!((stops[3].distance_m - 1_000.0).abs() < 0.2);
        assert!((stops[4].distance_m - 1_500.0).abs() < 0.2);
        assert!((stops[5].distance_m - 1_000.0).abs() < 0.2);
        assert_eq!(stops[5].camera, "helicopter");
    }

    #[test]
    fn map_and_profile_svgs_are_valid_and_include_annotations() {
        let course = Course::penguin_pass();
        let report = lint_course(&course);

        let map = render_map_svg(&course, &report);
        assert!(map.starts_with("<?xml"));
        assert!(map.contains("<svg "));
        assert!(map.contains("width=\"960\" height=\"720\""));
        assert!(map.contains("</svg>"));
        assert!(map.contains("<polyline "));
        assert!(map.contains("Penguin Pass"));
        assert!(map.contains(GRADE_DOWNHILL_HEX));
        assert!(map.contains(GRADE_STEEP_HEX));

        let profile = render_profile_svg(&course, &report);
        assert!(profile.starts_with("<?xml"));
        assert!(profile.contains("<svg "));
        assert!(profile.contains("width=\"960\" height=\"360\""));
        assert!(profile.contains("</svg>"));
        assert!(profile.contains("<path d=\"M "));
        assert!(profile.contains("200W"));
        assert!(profile.contains("Elevation Profile"));
    }

    #[test]
    fn profile_and_map_render_zones_landmarks_segments_and_dead_stretches() {
        let doc = json!({
            "name": "Annotated & Tested",
            "closed": false,
            "start": {"x": 0.0, "z": 0.0, "heading_rad": 0.0},
            "segments": [
                {"type": "line", "length_m": 2_400.0},
                {"type": "arc", "radius_m": 250.0, "angle_rad": 0.6},
                {"type": "line", "length_m": 600.0}
            ],
            "grade": [
                {"type": "hold", "length_m": 2_400.0, "grade_pct": 0.0},
                {"type": "hold", "length_m": 750.0, "grade_pct": 5.0}
            ],
            "zones": [
                {"id": "valley_lane", "start_m": 0.0, "end_m": 400.0}
            ],
            "landmarks": [
                {"id": "chapel", "distance_m": 200.0, "side": "right"}
            ],
            "named_segments": [
                {
                    "id": "final_kick",
                    "name": "Final Kick",
                    "kind": "climb",
                    "start_m": 2_400.0,
                    "end_m": 3_100.0,
                    "category": "Cat 4"
                }
            ]
        });
        let course = Course::from_str(&doc.to_string()).expect("annotated course");
        let report = lint_course(&course);
        assert!(
            report.findings.iter().any(|f| f.rule == "ride-time-pacing"),
            "expected dead-stretch finding on 2400 m flat straight"
        );

        let map = render_map_svg(&course, &report);
        assert!(map.contains("Annotated &amp; Tested"));
        assert!(map.contains("valley_lane"));
        assert!(map.contains("chapel"));

        let profile = render_profile_svg(&course, &report);
        assert!(profile.contains("Final Kick (Cat 4)"));
        assert!(profile.contains("chapel"));
        assert!(profile.contains("dead stretch"));
    }

    #[test]
    fn write_review_sheet_creates_all_four_files_cleanly() {
        let course = Course::penguin_pass();
        let report = lint_course(&course);
        let dir =
            std::env::temp_dir().join(format!("pp_course_report_test_{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);

        let files = write_review_sheet(&course, &report, &dir).expect("write review sheet");
        assert_eq!(files.slug, "penguin_pass");
        assert!(files.map_svg.is_file());
        assert!(files.profile_svg.is_file());
        assert!(files.metrics_json.is_file());
        assert!(files.stops_txt.is_file());

        let map_text = fs::read_to_string(&files.map_svg).expect("read map");
        assert!(map_text.contains("</svg>"));

        let profile_text = fs::read_to_string(&files.profile_svg).expect("read profile");
        assert!(profile_text.contains("</svg>"));

        let json_text = fs::read_to_string(&files.metrics_json).expect("read metrics json");
        let parsed: serde_json::Value = serde_json::from_str(&json_text).expect("valid json");
        assert_eq!(parsed["course_name"], "Penguin Pass");
        assert_eq!(parsed["tour_stops"].as_array().map(Vec::len), Some(6));

        let stops_text = fs::read_to_string(&files.stops_txt).expect("read stops txt");
        let lines: Vec<&str> = stops_text.lines().collect();
        assert_eq!(lines.len(), 6);
        for line in lines {
            let parts: Vec<&str> = line.split(',').collect();
            assert_eq!(parts.len(), 3, "expected name,distance_m,camera: {line}");
            assert!(parts[1].parse::<f64>().is_ok(), "bad distance: {line}");
        }

        let _ = fs::remove_dir_all(&dir);
    }
}
