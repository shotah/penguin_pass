//! Dense 6-act compression -> release scenery zones for the 16.5 km Penguin Pass Grand Tour.
//!
//! Defaults to `"none"` across open meadows, forest tunnels, and normal climbs/descents so
//! natural grass, rocks, pines, and fans meet the road shoulder. Keeps `"town-lamps"` in the
//! resort village, one brief single-sided `"wood-fence"` beside the Act 1 hay barn, one brief
//! single-sided `"stone-wall"` at the chapel overlook, three brief single-sided `"parapet"`
//! cliff balconies (spawn `pp_alpine_parapet`), brief `"pass-bollards"` on the two pass hairpins,
//! brief `"timber-rail"` on the forest gorge ledge and the post-tunnel canyon drop, three exposed
//! outer `"guardrail"` drops, airy `"snow-poles"` strictly
//! inside full alpine snow (`elevation >= 589 m`, four summit/upper-pass zones), and one brief
//! one-sided windward `"snow-fence"` drift cut on the snowy summit ridge (`glacier-ridge-west`).

use pp_course::Course;
use serde_json::{Value, json};

use crate::Built;
use crate::elevation::{Span, h_to_3d};

struct ZoneStyle {
    enclosure: &'static str,
    cut_side: &'static str,
    scatter_density: f64,
    crowds: &'static str,
    furniture: &'static str,
    music: &'static str,
}

fn zone_json(id: &str, start_m: f64, end_m: f64, style: &ZoneStyle) -> Value {
    json!({
        "id": id,
        "start_m": (start_m * 10.0).round() / 10.0,
        "end_m": (end_m * 10.0).round() / 10.0,
        "enclosure": style.enclosure,
        "cut_side": style.cut_side,
        "scatter_density": style.scatter_density,
        "crowds": style.crowds,
        "furniture": style.furniture,
        "music": style.music,
    })
}

pub fn build_zones(
    built: &Built,
    spans: &[Span],
    course: &Course,
    crest_m: f64,
) -> Result<Vec<Value>, String> {
    let total = course.length_m();
    let m3d = |name: &str| -> Result<f64, String> { Ok(h_to_3d(spans, total, built.mark(name)?)) };

    let s_flat1 = m3d("flat1_end")?;
    let s_climb = m3d("climb_start")?;
    let s_p1 = m3d("pitch1_end")?;
    let s_b0 = m3d("breather_start")?;
    let s_b1 = m3d("breather_end")?;
    let s_h1_0 = m3d("hairpin1_start")?;
    let s_h1_1 = m3d("hairpin1_end")?;
    let s_h2_0 = m3d("hairpin2_start")?;
    let s_h2_1 = m3d("hairpin2_end")?;
    let s_av0 = m3d("avalanche_straight_start")?;
    let s_av1 = m3d("avalanche_straight_end")?;
    let s_v2_0 = m3d("viaduct2_start")?;
    let s_v2_1 = m3d("viaduct2_end")?;
    let s_ridge = m3d("ridge_start")?;
    let s_descent = m3d("descent_start")?;
    let s_c1 = m3d("desc_chute1_end")?;
    let s_tun1 = m3d("tunnel_straight_end")?;
    let s_e0 = m3d("desc_ease_start")?;
    let s_v3_0 = m3d("viaduct3_start")?;
    let s_v3_1 = m3d("viaduct3_end")?;
    let s_c2 = m3d("desc_chute2_end")?;
    let s_flat2 = m3d("flat2_start")?;

    let mut zones: Vec<Value> = Vec::new();
    let mut cursor = 0.0_f64;
    let mut push = |id: &str,
                    end_m: f64,
                    enclosure: &'static str,
                    cut_side: &'static str,
                    scatter_density: f64,
                    crowds: &'static str,
                    furniture: &'static str,
                    music: &'static str| {
        let clamped = end_m.min(total);
        if clamped > cursor + 1.0 {
            let style = ZoneStyle {
                enclosure,
                cut_side,
                scatter_density,
                crowds,
                furniture,
                music,
            };
            zones.push(zone_json(id, cursor, clamped, &style));
            cursor = clamped;
        }
    };

    // --- Act 1: Bilateral Swiss Alpine Resort Village & Meadow Creek ---
    push(
        "resort-village-launch",
        360.0,
        "village-lane",
        "none",
        0.30,
        "high",
        "town-lamps",
        "village",
    );
    push(
        "meadow-creek-bends",
        s_flat1 + 380.0,
        "open",
        "none",
        0.80,
        "low",
        "none",
        "bright",
    );
    push(
        "meadow-pasture-approach",
        s_climb,
        "open-left",
        "right",
        0.90,
        "low",
        "wood-fence",
        "bright",
    );

    // --- Act 2: Pine Forest Gorge & Mid-Climb Stone Viaduct 1 ---
    let p1_span = s_p1 - s_climb;
    push(
        "lower-pine-gorge",
        s_climb + p1_span * 0.34,
        "forest-tunnel",
        "left",
        1.25,
        "normal",
        "none",
        "cruise",
    );
    push(
        "pine-gorge-clearing",
        s_climb + p1_span * 0.67,
        "open-left",
        "right",
        0.85,
        "normal",
        "none",
        "cruise",
    );
    push(
        "gorge-granite-cut",
        s_p1,
        "canyon-cut",
        "right",
        1.15,
        "normal",
        "none",
        "cruise",
    );

    let g_span = s_b0 - s_p1;
    let g_n = (g_span / 185.0).ceil().max(1.0) as usize;
    let g_styles = [
        (
            "spruce-corridor",
            "forest-tunnel",
            "right",
            1.25,
            "normal",
            "none",
        ),
        (
            "gorge-ledge-view",
            "open-left",
            "right",
            0.65,
            "high",
            "timber-rail",
        ),
        (
            "rock-chimney-climb",
            "canyon-cut",
            "both",
            1.10,
            "normal",
            "none",
        ),
        ("spruce-balcony", "open-right", "left", 0.70, "high", "none"),
        (
            "upper-pine-wall",
            "forest-tunnel",
            "left",
            1.20,
            "normal",
            "none",
        ),
        (
            "viaduct1-approach",
            "open-left",
            "right",
            0.65,
            "high",
            "none",
        ),
    ];
    for i in 0..g_n {
        let end = s_p1 + g_span * (i + 1) as f64 / g_n as f64;
        let (base_id, enc, cut, dens, crowds, furn) = g_styles[i % g_styles.len()];
        let id = if i < g_styles.len() {
            base_id.to_owned()
        } else {
            format!("{base_id}-{}", i + 1)
        };
        push(&id, end, enc, cut, dens, crowds, furn, "cruise");
    }

    // Mid-climb Viaduct 1 Balcony Breather
    push(
        "viaduct1-balcony-west",
        s_b0 + (s_b1 - s_b0) * 0.50,
        "open-left",
        "right",
        0.55,
        "high",
        "none",
        "bright,cruise",
    );
    push(
        "viaduct1-terrace",
        s_b1,
        "open-left",
        "right",
        0.55,
        "high",
        "parapet",
        "bright,cruise",
    );

    // --- Act 3: Stacked Pass Climb, Hairpins, Chapel, Gondola, Snowline & Avalanche Gallery ---
    let r1_span = s_h1_0 - s_b1;
    let r1_n = (r1_span / 170.0).ceil().max(1.0) as usize;
    let r1_styles = [
        (
            "pass-ramp-forest",
            "forest-tunnel",
            "right",
            1.10,
            "normal",
            "none",
        ),
        (
            "pass-ramp-balcony",
            "open-left",
            "right",
            0.60,
            "high",
            "none",
        ),
        (
            "hairpin1-approach",
            "open-left",
            "right",
            0.55,
            "high",
            "none",
        ),
    ];
    for i in 0..r1_n {
        let end = s_b1 + r1_span * (i + 1) as f64 / r1_n as f64;
        let (base_id, enc, cut, dens, crowds, furn) = r1_styles[i % r1_styles.len()];
        let id = if i < r1_styles.len() {
            base_id.to_owned()
        } else {
            format!("{base_id}-{}", i + 1)
        };
        push(&id, end, enc, cut, dens, crowds, furn, "drive");
    }

    // Hairpin 1 (+126 deg right turn): uphill cut on right, open valley view on left lined with Swiss pass bollards.
    push(
        "hairpin1-terrace",
        s_h1_1,
        "open-left",
        "right",
        0.50,
        "high",
        "pass-bollards",
        "drive",
    );

    // Traverse past Cliffside Chapel & Gondola Terminal to Hairpin 2
    let t_span = s_h2_0 - s_h1_1;
    let t_n = (t_span / 170.0).ceil().max(1.0) as usize;
    let t_styles = [
        (
            "chapel-bluff-overlook",
            "open-left",
            "right",
            0.55,
            "high",
            "stone-wall",
        ),
        (
            "cliff-cut-traverse",
            "canyon-cut",
            "right",
            0.80,
            "normal",
            "none",
        ),
        (
            "alpine-meadow-shelf",
            "open-left",
            "right",
            0.60,
            "high",
            "none",
        ),
        (
            "gondola-ridge-terrace",
            "open-right",
            "left",
            0.55,
            "high",
            "none",
        ),
        (
            "hairpin2-approach",
            "open-right",
            "left",
            0.50,
            "high",
            "none",
        ),
    ];
    for i in 0..t_n {
        let end = s_h1_1 + t_span * (i + 1) as f64 / t_n as f64;
        let (base_id, enc, cut, dens, crowds, base_furn) = t_styles[i % t_styles.len()];
        let furn = if i < t_styles.len() {
            base_furn
        } else {
            "none"
        };
        let id = if i < t_styles.len() {
            base_id.to_owned()
        } else {
            format!("{base_id}-{}", i + 1)
        };
        push(&id, end, enc, cut, dens, crowds, furn, "drive");
    }

    // Hairpin 2 (-140 deg left turn): subalpine rock ledge (~405..422 m, well below 589 m snowline).
    push(
        "hairpin2-cliff-terrace",
        s_h2_1,
        "open-right",
        "left",
        0.45,
        "high",
        "pass-bollards",
        "drive",
    );

    // Subalpine timberline climb up to the upper pass shelf (~422..502 m, below 544 m snow start).
    let sn_span = s_av0 - s_h2_1;
    let sn_n = (sn_span / 160.0).ceil().max(1.0) as usize;
    let sn_styles = [
        (
            "subalpine-timber-edge",
            "open-left",
            "right",
            0.55,
            "normal",
            "none",
        ),
        (
            "subalpine-cliff-cut",
            "open-left",
            "right",
            0.45,
            "high",
            "none",
        ),
        (
            "subalpine-vista-balcony",
            "open-left",
            "right",
            0.40,
            "high",
            "none",
        ),
        (
            "subalpine-pass-approach",
            "open-left",
            "right",
            0.40,
            "high",
            "none",
        ),
    ];
    for i in 0..sn_n {
        let end = s_h2_1 + sn_span * (i + 1) as f64 / sn_n as f64;
        let (base_id, enc, cut, dens, crowds, base_furn) = sn_styles[i % sn_styles.len()];
        let furn = if i < sn_styles.len() {
            base_furn
        } else {
            "none"
        };
        let id = if i < sn_styles.len() {
            base_id.to_owned()
        } else {
            format!("{base_id}-{}", i + 1)
        };
        push(&id, end, enc, cut, dens, crowds, furn, "heroic");
    }
    let av_mid = 0.5 * (s_av0 + s_av1);
    push(
        "upper-pass-cliff-shelf",
        av_mid,
        "open-left",
        "right",
        0.45,
        "high",
        "none",
        "heroic",
    );
    push(
        "upper-pass-granite-cut",
        s_av1,
        "canyon-cut",
        "right",
        0.45,
        "high",
        "none",
        "heroic",
    );
    let av_to_v2 = s_v2_0 - s_av1;
    push(
        "snowline-granite-cut",
        s_av1 + av_to_v2 * 0.50,
        "canyon-cut",
        "right",
        0.45,
        "high",
        "none",
        "heroic",
    );
    push(
        "viaduct2-snowline-approach",
        s_v2_0,
        "open-left",
        "right",
        0.40,
        "high",
        "none",
        "heroic",
    );

    // High Stone Viaduct 2 Gorge Balcony (~572..582 m, entering snowline)
    push(
        "viaduct2-snow-gorge",
        s_v2_1,
        "open-left",
        "right",
        0.45,
        "high",
        "parapet",
        "heroic",
    );

    // Steep Summit Kick up to Col du Pingouin Saddle (~582..641.5 m).
    // Crosses full white alpine snow (`snow_full_m = 589.0 m`) at ~7,835 m; keeps continuous
    // `cut_side = "right"` and `enclosure = "open-left"` for >350 m on both sides of the
    // high-snow Avalanche Gallery (~7,930..8,002 m, elev ~599..607 m) so the snowy alpine
    // cliff anchors continuously into the gallery roof with no isolated mound drop-offs.
    let k_span = s_ridge - s_v2_1;
    push(
        "summit-kick-snow-cut",
        s_v2_1 + k_span * 0.25,
        "open-left",
        "right",
        0.45,
        "high",
        "none",
        "heroic",
    );
    push(
        "avalanche-gallery-shelf",
        s_v2_1 + k_span * 0.50,
        "open-left",
        "right",
        0.40,
        "high",
        "none",
        "heroic",
    );
    push(
        "summit-kick-balcony",
        s_v2_1 + k_span * 0.75,
        "open-left",
        "right",
        0.40,
        "high",
        "snow-poles",
        "heroic",
    );
    push(
        "summit-crest-gate",
        s_ridge,
        "open-left",
        "right",
        0.40,
        "high",
        "none",
        "heroic",
    );

    // --- Act 4: Snowy "Col du Pingouin" High-Alpine Summit Ridge ---
    let saddle_end = (crest_m + 240.0).min(s_descent - 600.0);
    push(
        "col-du-pingouin-saddle",
        saddle_end,
        "open",
        "none",
        0.40,
        "high",
        "snow-poles",
        "still",
    );
    let ridge_span = s_descent - saddle_end;
    push(
        "glacier-ridge-west",
        saddle_end + ridge_span * 0.34,
        "open-left",
        "right",
        0.45,
        "normal",
        "snow-fence",
        "still",
    );
    push(
        "refuge-ridge-balcony",
        saddle_end + ridge_span * 0.68,
        "open-right",
        "left",
        0.45,
        "high",
        "snow-poles",
        "still",
    );
    push(
        "high-pass-overlook",
        s_descent,
        "open",
        "none",
        0.45,
        "normal",
        "none",
        "still",
    );

    // --- Act 5: Fast Carving Canyon Descent, Rock Tunnel & Gorge Viaduct 3 ---
    // Stop `"snow-poles"` strictly inside full white snow (`~600 m >= 589 m`) well before the
    // descent drops back through the alpine snowline into green grass (~589 -> 533 m).
    let snow_chute_end = (s_descent + 310.0).min(s_c1 - 150.0);
    push(
        "upper-snow-chute",
        snow_chute_end,
        "open-left",
        "right",
        0.55,
        "low",
        "snow-poles",
        "chase",
    );
    push(
        "upper-canyon-chute",
        s_c1,
        "open-left",
        "right",
        0.65,
        "low",
        "none",
        "chase",
    );
    push(
        "rock-tunnel-gorge",
        s_tun1,
        "canyon-cut",
        "both",
        0.85,
        "low",
        "none",
        "chase",
    );
    let canyon_timber_end = (s_tun1 + 280.0).min(s_e0);
    push(
        "canyon-plunge-rail",
        canyon_timber_end,
        "open-left",
        "right",
        0.75,
        "low",
        "timber-rail",
        "chase",
    );
    push(
        "canyon-plunge-shelf",
        s_e0,
        "open-left",
        "right",
        0.75,
        "low",
        "none",
        "chase",
    );
    push(
        "canyon-horseshoe-overlook",
        s_v3_0,
        "open-right",
        "left",
        0.65,
        "normal",
        "guardrail",
        "chase",
    );
    push(
        "viaduct3-canyon",
        s_v3_1 + 260.0,
        "canyon-cut",
        "both",
        0.85,
        "low",
        "none",
        "chase",
    );
    push(
        "lower-canyon-sweepers",
        s_c2,
        "open-left",
        "right",
        0.95,
        "low",
        "none",
        "chase",
    );

    // --- Act 6: Valley Meadow Sweep & Bilateral Resort Village Finish ---
    let finish_village_start = (s_flat2 - 140.0).max(s_c2 + 200.0);
    push(
        "valley-return-meadow",
        finish_village_start,
        "open",
        "none",
        0.80,
        "normal",
        "none",
        "bright",
    );
    push(
        "resort-village-finish",
        total,
        "village-lane",
        "none",
        0.30,
        "high",
        "town-lamps",
        "village",
    );

    if let Some(last) = zones.last_mut() {
        last["end_m"] = json!((total * 100.0).floor() / 100.0);
    }

    Ok(zones)
}
