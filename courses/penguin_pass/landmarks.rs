//! Pinned 6-act hero landmarks for the 16.5 km Penguin Pass Grand Tour.
//!
//! Keeps `"village"` and `"hut"` pinned (suppressing legacy fallbacks while satisfying
//! road-corridor clearance checks) alongside the Alpine Showcase landmarks:
//!   - Layered bilateral launch street (`shop_row`, `alpine_resort_village`, chalet rows,
//!     `town_square`, back-lane `"village"`) and matching finish-entry chalet / shop rows
//!   - Bilateral `"alpine_resort_village"` on the Km 0 launch & finish street
//!   - Swiss `"hay_barn"` in Act 1 meadow and Act 6 valley return
//!   - `"alpine_chapel"` overlooking the Act 3 pass climb past Hairpin 1
//!   - `"gondola_terminal"` along the upper alpine traverse before Hairpin 2
//!   - `"pass_summit"` ("Col du Pingouin" obelisk plaza) right at the summit saddle crest
//!   - `"hut"` alpine pass refuge along the snowy Act 4 ridge

use pp_course::Course;
use serde_json::{Value, json};

use crate::Built;
use crate::elevation::{Span, h_to_3d};

fn landmark(
    id: &str,
    distance_m: f64,
    side: &str,
    road_m: f64,
    footprint_m: f64,
    parallel_to_road: bool,
) -> Value {
    json!({
        "id": id,
        "distance_m": distance_m.round(),
        "side": side,
        "road_m": road_m,
        "footprint_m": footprint_m,
        "parallel_to_road": parallel_to_road,
    })
}

pub fn build_landmarks(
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
    let s_v1_0 = m3d("viaduct1_start")?;
    let s_h1_1 = m3d("hairpin1_end")?;
    let s_h2_0 = m3d("hairpin2_start")?;
    let s_ridge = m3d("ridge_start")?;
    let s_descent = m3d("descent_start")?;
    let s_c1 = m3d("desc_chute1_end")?;
    let s_e0 = m3d("desc_ease_start")?;
    let s_e1 = m3d("desc_ease_end")?;
    let s_v3_1 = m3d("viaduct3_end")?;
    let s_c2 = m3d("desc_chute2_end")?;
    let s_flat2 = m3d("flat2_start")?;

    let barn1_m = (s_flat1 + (s_climb - s_flat1) * 0.42).round();
    let winery1_m = (s_flat1 + (s_climb - s_flat1) * 0.82).round();
    let meadow_m = (s_p1 + 320.0).round();
    let cabin_forest_m = (s_p1 + (s_v1_0 - s_p1) * 0.56).round();
    let herd_m = (s_v1_0 - 110.0).round();
    let chapel_m = (s_h1_1 + 190.0).round();
    let gondola_m = (s_h2_0 - 210.0).round();
    let summit_m = (s_ridge + 95.0).round();
    let cabin_summit_m = (summit_m + 310.0).min(s_descent - 680.0).round();
    let hut_m = (crest_m.max(s_ridge + 650.0))
        .min(s_descent - 380.0)
        .round();
    let desc_bothy_m = (s_descent + (s_c1 - s_descent) * 0.58).round();
    let desc_lookout_m = (s_e0 + (s_e1 - s_e0) * 0.48).round();
    let desc_pasture_m = (s_v3_1 + (s_c2 - s_v3_1) * 0.34).round();
    let barn2_m = (s_c2 + (s_flat2 - s_c2) * 0.35).round();
    let farm_return_m = (s_c2 + (s_flat2 - s_c2) * 0.72).round();
    let finish_entry_m = (total - 120.0).round();
    let finish_lodge_m = (total - 55.0).round();

    Ok(vec![
        // Act 1 (0..340 m): layered bilateral alpine village — launch street, main street,
        // creek watermill, back-lane neighborhood, exit chalet rows (wayfinder at ~292 m right).
        landmark("shop_row", 52.0, "left", 16.0, 18.0, false),
        landmark("alpine_resort_village", 45.0, "right", 16.0, 18.0, false),
        landmark("watermill", 162.0, "left", 24.0, 14.0, false),
        landmark("alpine_chalet_row", 176.0, "right", 16.0, 18.0, false),
        landmark("village", 215.0, "right", 54.0, 38.0, true),
        landmark("town_square", 232.0, "left", 16.0, 18.0, false),
        landmark("shop_row", 240.0, "right", 16.0, 18.0, false),
        landmark("alpine_chalet_row", 295.0, "left", 16.0, 18.0, false),
        landmark("alpine_chalet_row", 318.0, "right", 16.0, 18.0, false),
        landmark("hay_barn", barn1_m, "right", 20.0, 12.0, false),
        landmark("mill", winery1_m, "left", 22.0, 14.0, false),
        // Act 2: Pine Forest Gorge, Timber Log Cabin & Viaduct 1 Balcony
        landmark("meadow", meadow_m, "right", 22.0, 15.0, false),
        landmark("alpine_cabin", cabin_forest_m, "left", 18.0, 13.0, false),
        landmark("herd", herd_m, "left", 24.0, 15.0, false),
        // Act 3: Stacked Pass Climb, Cliffside Chapel & Gondola Terminal
        landmark("alpine_chapel", chapel_m, "left", 18.0, 12.0, false),
        landmark("gondola_terminal", gondola_m, "right", 22.0, 16.0, false),
        // Act 4: Col du Pingouin High-Alpine Summit Ridge (Snowmen Plaza, Log Cabin & Refuge)
        landmark("pass_summit", summit_m, "left", 15.0, 10.0, false),
        landmark("alpine_cabin", cabin_summit_m, "right", 18.0, 13.0, false),
        landmark("hut", hut_m, "left", 16.0, 8.0, false),
        // Act 5: Fast Carving Canyon Descent (high shelter, canyon lookout, valley pasture)
        landmark("alpine_bothy", desc_bothy_m, "right", 18.0, 10.0, false),
        landmark("alpine_lookout", desc_lookout_m, "left", 20.0, 12.0, false),
        landmark("pasture", desc_pasture_m, "right", 24.0, 16.0, false),
        // Act 6: meadow return, finish-entry bilateral street, then lodge church & chalet row.
        landmark("hay_barn", barn2_m, "left", 20.0, 12.0, false),
        landmark("farmstead", farm_return_m, "right", 24.0, 18.0, false),
        landmark(
            "alpine_chalet_row",
            finish_entry_m,
            "left",
            16.0,
            18.0,
            false,
        ),
        landmark("shop_row", finish_entry_m, "right", 16.0, 18.0, false),
        landmark("town_church", finish_lodge_m, "left", 16.0, 18.0, false),
        landmark(
            "alpine_chalet_row",
            finish_lodge_m,
            "right",
            16.0,
            18.0,
            false,
        ),
    ])
}
