//! Seven fake connecting spur roads (`branch_roads`) weaving Penguin Pass into a believable
//! alpine road network (village lane, farm track, valley forks, winter-closed high passes).

use pp_course::Course;
use serde_json::{Value, json};

use crate::Built;
use crate::elevation::{Span, h_to_3d};

struct BranchSpec {
    at_m: f64,
    side: &'static str,
    angle_deg: f64,
    length_m: f64,
    width_m: f64,
    surface: &'static str,
    grade_pct: f64,
    closed_gate: bool,
    label: &'static str,
}

fn branch_json(spec: &BranchSpec) -> Value {
    json!({
        "at_m": (spec.at_m * 10.0).round() / 10.0,
        "side": spec.side,
        "angle_deg": spec.angle_deg,
        "length_m": spec.length_m,
        "width_m": spec.width_m,
        "surface": spec.surface,
        "grade_pct": spec.grade_pct,
        "closed_gate": spec.closed_gate,
        "label": spec.label,
    })
}

pub fn build_branch_roads(
    built: &Built,
    spans: &[Span],
    course: &Course,
) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let m3d = |name: &str| -> Result<f64, String> { Ok(h_to_3d(spans, total, built.mark(name)?)) };

    let s_flat1 = m3d("flat1_end")?;
    let s_climb = m3d("climb_start")?;
    let s_p1 = m3d("pitch1_end")?;
    let s_h2_0 = m3d("hairpin2_start")?;
    let s_ridge = m3d("ridge_start")?;
    let s_descent = m3d("descent_start")?;
    let s_v3_1 = m3d("viaduct3_end")?;
    let s_c2 = m3d("desc_chute2_end")?;
    let s_flat2 = m3d("flat2_start")?;

    let specs = [
        // #1 Act 1: Village Side Street near ~250 m
        BranchSpec {
            at_m: 250.0,
            side: "right",
            angle_deg: 74.0,
            length_m: 55.0,
            width_m: 5.2,
            surface: "cobblestones-soft",
            grade_pct: 1.5,
            closed_gate: false,
            label: "Village Side Street",
        },
        // #2 Act 1: Meadow Farm Lane near ~1,100 m
        BranchSpec {
            at_m: (s_flat1 + (s_climb - s_flat1) * 0.62).round(),
            side: "left",
            angle_deg: 62.0,
            length_m: 65.0,
            width_m: 4.8,
            surface: "gravel",
            grade_pct: 2.0,
            closed_gate: false,
            label: "Meadow Farm Lane",
        },
        // #3 Act 2: Forest Valley Fork
        BranchSpec {
            at_m: (s_p1 - 120.0).round(),
            side: "left",
            angle_deg: 55.0,
            length_m: 85.0,
            width_m: 5.4,
            surface: "gravel",
            grade_pct: -3.5,
            closed_gate: false,
            label: "Forest Valley Fork",
        },
        // #4 Act 3: Lift Access / Winter-Closed Pass Spur near gondola terminal
        BranchSpec {
            at_m: (s_h2_0 - 95.0).round(),
            side: "right",
            angle_deg: 58.0,
            length_m: 75.0,
            width_m: 5.6,
            surface: "smooth",
            grade_pct: 6.5,
            closed_gate: true,
            label: "Lift Access — Winter Closed",
        },
        // #5 Act 4: Closed Glacier Road on the high snow ridge
        BranchSpec {
            at_m: (s_ridge + (s_descent - s_ridge) * 0.44).round(),
            side: "right",
            angle_deg: 64.0,
            length_m: 85.0,
            width_m: 5.6,
            surface: "smooth",
            grade_pct: 4.0,
            closed_gate: true,
            label: "Glacier Road — Winter Closed",
        },
        // #6 Act 5: Side-Valley Road on the lower canyon descent
        BranchSpec {
            at_m: (s_v3_1 + (s_c2 - s_v3_1) * 0.56).round(),
            side: "left",
            angle_deg: 52.0,
            length_m: 90.0,
            width_m: 5.8,
            surface: "smooth",
            grade_pct: -4.5,
            closed_gate: false,
            label: "East Side-Valley Road",
        },
        // #7 Act 6: Village Bypass on the meadow return
        BranchSpec {
            at_m: (s_c2 + (s_flat2 - s_c2) * 0.66).round(),
            side: "right",
            angle_deg: 58.0,
            length_m: 70.0,
            width_m: 5.6,
            surface: "smooth",
            grade_pct: -1.5,
            closed_gate: false,
            label: "Village Bypass",
        },
    ];

    Ok(specs.iter().map(branch_json).collect())
}
