//! Text for the sky, the bots, workouts, and Strava.

const TIMES: [&str; 5] = ["auto", "day", "dawn", "sunset", "night"];
const WEATHERS: [&str; 8] = [
    "clear",
    "auto",
    "light-clouds",
    "cloudy",
    "heavy-clouds",
    "rain",
    "snow",
    "fog",
];
const BOT_COUNTS: [u8; 4] = [0, 4, 8, 12];
const ANNOUNCERS: [&str; 5] = ["off", "male", "male_reduced", "female", "female_reduced"];

/// Label for a time-of-day id. Unknown ids read as Auto.
#[must_use]
pub fn time_label(id: &str) -> &'static str {
    match id {
        "day" => "Day",
        "dawn" => "Dawn",
        "sunset" => "Sunset",
        "night" => "Night",
        _ => "Auto",
    }
}

/// The next or previous time-of-day id.
#[must_use]
pub fn cycle_time(id: &str, next: bool) -> &'static str {
    step(&TIMES[..], id, next, "auto")
}

/// Label for a weather id. Unknown ids read as Sunny.
#[must_use]
pub fn weather_label(id: &str) -> &'static str {
    match id {
        "auto" => "Auto",
        "light-clouds" => "Light clouds",
        "cloudy" => "Medium clouds",
        "heavy-clouds" => "Heavy clouds",
        "rain" => "Rain",
        "snow" => "Snow",
        "fog" => "Fog",
        _ => "Sunny",
    }
}

/// The next or previous weather id.
#[must_use]
pub fn cycle_weather(id: &str, next: bool) -> &'static str {
    step(&WEATHERS[..], id, next, "clear")
}

/// `Off`, `4`, `8`, or `12`.
#[must_use]
pub fn bots_label(count: u8) -> String {
    if count == 0 {
        "Off".to_owned()
    } else {
        count.to_string()
    }
}

/// Label for the Bot riders settings row.
#[must_use]
pub fn bot_riders_label(mode: &str) -> &'static str {
    if mode == "all" { "All" } else { "Classic" }
}

/// Label for the Announcer settings row.
#[must_use]
pub fn announcer_label(mode: &str) -> &'static str {
    match mode {
        "male" => "Male",
        "male_reduced" => "Male reduced",
        "female" => "Female",
        "female_reduced" => "Female reduced",
        "off" => "Off",
        _ => "Male",
    }
}

/// Step through Off, Male, Male reduced, Female, and Female reduced.
#[must_use]
pub fn cycle_announcer(mode: &str, next: bool) -> String {
    let canonical = match mode {
        "off" | "male" | "male_reduced" | "female" | "female_reduced" => mode,
        _ => "male",
    };
    step(&ANNOUNCERS[..], canonical, next, "male").to_owned()
}

/// Flip between classic and all computer-rider casts.
#[must_use]
pub fn toggle_bot_riders(mode: &str) -> String {
    if mode == "all" {
        "classic".to_owned()
    } else {
        "all".to_owned()
    }
}

/// Step the other-riders row through Off, 4, 8, and 12.
#[must_use]
pub fn cycle_bots(count: u8, next: bool) -> u8 {
    let pos = BOT_COUNTS
        .iter()
        .position(|value| *value == snapped_bots(count))
        .unwrap_or(2);
    let next_pos = if next {
        (pos + 1) % BOT_COUNTS.len()
    } else {
        (pos + BOT_COUNTS.len() - 1) % BOT_COUNTS.len()
    };
    BOT_COUNTS[next_pos]
}

/// Map a stored count onto the row's four choices.
#[must_use]
pub fn snapped_bots(count: u8) -> u8 {
    BOT_COUNTS
        .iter()
        .copied()
        .min_by_key(|value| value.abs_diff(count))
        .unwrap_or(8)
}

/// `Draft -24%` when the saving is at least 5. Otherwise nothing.
#[must_use]
pub fn draft_chip(percent: u8) -> Option<String> {
    if percent < 5 {
        None
    } else {
        Some(format!("Draft -{percent}%"))
    }
}

/// Floating name. Pace riders lead with watts per kilogram.
#[must_use]
pub fn bot_tag(name: &str, pace_wkg: Option<f32>) -> String {
    match pace_wkg {
        Some(wkg) if wkg.is_finite() => format!("{wkg:.1} W/kg — {name}"),
        _ => name.to_owned(),
    }
}

/// Distance (metres) where 3D rider nameplates begin fading out.
pub const RIDER_TAG_FADE_START_M: f64 = 26.0;
/// Distance (metres) beyond which 3D rider nameplates are hidden.
pub const RIDER_TAG_MAX_M: f64 = 48.0;

/// Opacity (`0.0..=1.0`) for a 3D rider nameplate at `gap_m` metres away.
///
/// Full opacity up to [`RIDER_TAG_FADE_START_M`], smooth linear fade to zero
/// at [`RIDER_TAG_MAX_M`], and zero for non-finite or out-of-range gaps.
#[must_use]
pub fn rider_tag_alpha(gap_m: f64) -> f32 {
    if !gap_m.is_finite() {
        return 0.0;
    }
    let d = gap_m.abs();
    if d <= RIDER_TAG_FADE_START_M {
        1.0
    } else if d >= RIDER_TAG_MAX_M {
        0.0
    } else {
        ((RIDER_TAG_MAX_M - d) / (RIDER_TAG_MAX_M - RIDER_TAG_FADE_START_M)) as f32
    }
}

/// Straight-line distance (metres) at which a hidden other rider becomes visible.
pub const RIDER_SHOW_M: f64 = 350.0;
/// Straight-line distance (metres) beyond which a visible other rider is hidden.
pub const RIDER_HIDE_M: f64 = 380.0;
/// Straight-line distance (metres) inside which other riders pose every frame.
pub const RIDER_POSE_NEAR_M: f64 = 150.0;
/// Pose interval (seconds) for other riders farther than [`RIDER_POSE_NEAR_M`].
pub const RIDER_POSE_INTERVAL_S: f64 = 0.05;

/// Whether a bot or remote human mesh should be drawn at `gap_m` metres away.
///
/// Uses [`RIDER_SHOW_M`] / [`RIDER_HIDE_M`] hysteresis so riders near the
/// cutoff do not flicker. Non-finite gaps are hidden.
#[must_use]
pub fn rider_visible(gap_m: f64, was_visible: bool) -> bool {
    if !gap_m.is_finite() {
        return false;
    }
    if was_visible {
        gap_m <= RIDER_HIDE_M
    } else {
        gap_m < RIDER_SHOW_M
    }
}

/// Straight-line distance in metres between two course positions.
#[must_use]
pub fn rider_gap_m(a: [f32; 3], b: [f32; 3]) -> f64 {
    let dx = f64::from(a[0] - b[0]);
    let dy = f64::from(a[1] - b[1]);
    let dz = f64::from(a[2] - b[2]);
    (dx * dx + dy * dy + dz * dz).sqrt()
}

/// Seconds of animation to apply this frame for an other rider's pose.
///
/// Within [`RIDER_POSE_NEAR_M`] the full `dt_s` (plus any banked time) is
/// returned. Beyond that, time accumulates until [`RIDER_POSE_INTERVAL_S`].
/// A non-positive or non-finite `dt_s` clears the accumulator and returns
/// `dt_s` so the mesh snaps on a seek or cut.
#[must_use]
pub fn rider_pose_step(gap_m: f64, accum_s: &mut f64, dt_s: f64) -> Option<f64> {
    if !dt_s.is_finite() || dt_s <= 0.0 {
        *accum_s = 0.0;
        return Some(dt_s);
    }
    if gap_m <= RIDER_POSE_NEAR_M {
        let step = dt_s + *accum_s;
        *accum_s = 0.0;
        return Some(step);
    }
    *accum_s += dt_s;
    if *accum_s >= RIDER_POSE_INTERVAL_S {
        let step = *accum_s;
        *accum_s = 0.0;
        Some(step)
    } else {
        None
    }
}

/// `Sweet spot  2 of 3` when the plan has more than one step.
#[must_use]
pub fn workout_title(label: &str, index: usize, count: usize) -> String {
    if count > 1 {
        format!("{label}  {} of {count}", index.saturating_add(1))
    } else if label.is_empty() {
        "Workout".to_owned()
    } else {
        label.to_owned()
    }
}

/// `176 W`, or `Open` when the step has no target.
#[must_use]
pub fn workout_target(watts: Option<f32>) -> String {
    match watts {
        Some(watts) if watts.is_finite() => format!("{:.0} W", watts.round()),
        _ => "Open".to_owned(),
    }
}

/// `m:ss` left in a step. Absurd values are an em dash.
#[must_use]
pub fn workout_clock(seconds: f32) -> String {
    if !seconds.is_finite() || seconds < 0.0 || seconds > 24.0 * 60.0 * 60.0 {
        return "—".to_owned();
    }
    let whole = seconds.round() as u32;
    format!("{}:{:02}", whole / 60, whole % 60)
}

/// `+5%` or `-5%`. Zero is empty.
#[must_use]
pub fn bias_label(percent: i8) -> String {
    if percent == 0 {
        String::new()
    } else if percent > 0 {
        format!("+{percent}%")
    } else {
        format!("{percent}%")
    }
}

/// `Next  Spin-up  120 W`.
#[must_use]
pub fn next_interval(label: Option<&str>, watts: Option<f32>) -> String {
    let Some(label) = label.filter(|label| !label.is_empty()) else {
        return String::new();
    };
    match watts {
        Some(watts) if watts.is_finite() => format!("Next  {label}  {:.0} W", watts.round()),
        _ => format!("Next  {label}"),
    }
}

/// Planned length for the picker, such as `45 min`.
#[must_use]
pub fn workout_length(seconds: f32) -> String {
    if !seconds.is_finite() || seconds <= 0.0 {
        return "—".to_owned();
    }
    let minutes = (seconds / 60.0).round().max(1.0) as u32;
    format!("{minutes} min")
}

/// Picker subtitle: `45 min · 58 TSS · IF 0.88 · 540 kJ`.
///
/// `tss`, `intensity_factor`, and `kj` come from the workout plan. `kj` is
/// the estimate at the rider's FTP.
#[must_use]
pub fn workout_metrics(duration_s: f32, tss: u16, intensity_factor: f32, kj: u16) -> String {
    let length = workout_length(duration_s);
    let factor = if intensity_factor.is_finite() {
        intensity_factor.max(0.0)
    } else {
        0.0
    };
    format!("{length} · {tss} TSS · IF {factor:.2} · {kj} kJ")
}

/// `72% in range  ·  186 W avg`.
#[must_use]
pub fn workout_result_line(in_range: f32, average_w: f32) -> String {
    let pct = if in_range.is_finite() {
        (in_range.clamp(0.0, 1.0) * 100.0).round() as u32
    } else {
        0
    };
    let watts = if average_w.is_finite() {
        average_w.round() as u32
    } else {
        0
    };
    format!("{pct}% in range    {watts} W avg")
}

/// What the Strava row should say.
#[derive(Clone, Debug, PartialEq, Eq)]
#[allow(clippy::large_enum_variant)]
pub enum StravaRow {
    /// No login yet.
    Connect,
    /// The browser page is open.
    Waiting,
    /// A saved athlete.
    Connected(String),
    /// The last attempt failed.
    Failed(String),
}

/// Settings line for the Strava row.
#[must_use]
pub fn strava_line(row: &StravaRow) -> String {
    match row {
        StravaRow::Connect => "Strava    Connect Strava".to_owned(),
        StravaRow::Waiting => "Strava    Waiting for browser...".to_owned(),
        StravaRow::Connected(name) => format!("Strava    Connected: {name} (Disconnect)"),
        StravaRow::Failed(reason) => format!("Strava    {reason}"),
    }
}

fn step(items: &[&'static str], id: &str, next: bool, fallback: &'static str) -> &'static str {
    let pos = items.iter().position(|item| *item == id).unwrap_or(0);
    let next_pos = if next {
        (pos + 1) % items.len()
    } else {
        (pos + items.len() - 1) % items.len()
    };
    items.get(next_pos).copied().unwrap_or(fallback)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn time_and_weather_step_and_wrap() {
        assert_eq!(time_label("dawn"), "Dawn");
        assert_eq!(time_label("nope"), "Auto");
        assert_eq!(cycle_time("night", true), "auto");
        assert_eq!(cycle_time("auto", false), "night");
        assert_eq!(weather_label("clear"), "Sunny");
        assert_eq!(weather_label("light-clouds"), "Light clouds");
        assert_eq!(weather_label("cloudy"), "Medium clouds");
        assert_eq!(weather_label("heavy-clouds"), "Heavy clouds");
        assert_eq!(weather_label("fog"), "Fog");
        assert_eq!(cycle_weather("auto", true), "light-clouds");
        assert_eq!(cycle_weather("light-clouds", true), "cloudy");
        assert_eq!(cycle_weather("cloudy", true), "heavy-clouds");
        assert_eq!(cycle_weather("heavy-clouds", true), "rain");
        assert_eq!(cycle_weather("fog", true), "clear");
        assert_eq!(cycle_weather("clear", false), "fog");
    }

    #[test]
    fn bot_riders_toggle_between_classic_and_all() {
        assert_eq!(bot_riders_label("classic"), "Classic");
        assert_eq!(bot_riders_label("all"), "All");
        assert_eq!(toggle_bot_riders("classic"), "all");
        assert_eq!(toggle_bot_riders("all"), "classic");
    }

    #[test]
    fn announcer_labels_and_cycle_wrap() {
        assert_eq!(announcer_label("off"), "Off");
        assert_eq!(announcer_label("male"), "Male");
        assert_eq!(announcer_label("male_reduced"), "Male reduced");
        assert_eq!(announcer_label("female"), "Female");
        assert_eq!(announcer_label("female_reduced"), "Female reduced");
        assert_eq!(announcer_label("puck"), "Male");
        assert_eq!(cycle_announcer("off", true), "male");
        assert_eq!(cycle_announcer("male", true), "male_reduced");
        assert_eq!(cycle_announcer("male_reduced", true), "female");
        assert_eq!(cycle_announcer("female", true), "female_reduced");
        assert_eq!(cycle_announcer("female_reduced", true), "off");
        assert_eq!(cycle_announcer("off", false), "female_reduced");
    }

    #[test]
    fn other_riders_use_four_stops_and_drafting_starts_at_five() {
        assert_eq!(bots_label(0), "Off");
        assert_eq!(bots_label(8), "8");
        assert_eq!(cycle_bots(8, true), 12);
        assert_eq!(cycle_bots(0, false), 12);
        assert_eq!(snapped_bots(6), 4);
        assert_eq!(snapped_bots(7), 8);
        assert_eq!(draft_chip(4), None);
        assert_eq!(draft_chip(24), Some("Draft -24%".to_owned()));
    }

    #[test]
    fn rider_visibility_uses_straight_line_hysteresis() {
        assert!(!rider_visible(f64::NAN, false));
        assert!(!rider_visible(400.0, false));
        assert!(rider_visible(349.0, false));
        assert!(!rider_visible(400.0, true));
        assert!(!rider_visible(381.0, true));
        assert!(rider_visible(380.0, true));
        assert!(rider_visible(365.0, true));
        assert!(!rider_visible(365.0, false));
    }

    #[test]
    fn rider_gap_m_is_straight_line_distance() {
        let a = [0.0, 0.0, 0.0];
        let b = [3.0, 0.0, 4.0];
        assert!((rider_gap_m(a, b) - 5.0).abs() < 1e-6);
    }

    #[test]
    fn rider_pose_step_nears_full_rate_and_far_throttles() {
        let mut accum = 0.0;
        assert_eq!(rider_pose_step(100.0, &mut accum, 0.016), Some(0.016));
        assert_eq!(accum, 0.0);

        accum = 0.03;
        assert_eq!(rider_pose_step(100.0, &mut accum, 0.01), Some(0.04));
        assert_eq!(accum, 0.0);

        accum = 0.0;
        assert_eq!(rider_pose_step(200.0, &mut accum, 0.01), None);
        assert!((accum - 0.01).abs() < 1e-9);
        assert_eq!(rider_pose_step(200.0, &mut accum, 0.04), Some(0.05));
        assert_eq!(accum, 0.0);

        accum = 1.0;
        assert_eq!(rider_pose_step(200.0, &mut accum, 0.0), Some(0.0));
        assert_eq!(accum, 0.0);
        assert!(
            rider_pose_step(200.0, &mut accum, f64::NAN)
                .unwrap()
                .is_nan()
        );
        assert_eq!(accum, 0.0);
    }

    #[test]
    fn switchback_route_gap_is_near_but_along_route_is_far() {
        use std::str::FromStr;

        use pp_session::Course;

        let leg_m = 250.0;
        let radius_m = 40.0;
        let angle = std::f64::consts::PI;
        let length_m = leg_m * 2.0 + radius_m * angle;
        let json = format!(
            "{{\"name\":\"Switchback\",\"closed\":false,\"start\":{{\"x\":0.0,\"z\":0.0,\"heading_rad\":0.0}},\"segments\":[{{\"type\":\"line\",\"length_m\":{leg_m}}},{{\"type\":\"arc\",\"radius_m\":{radius_m},\"angle_rad\":{angle}}},{{\"type\":\"line\",\"length_m\":{leg_m}}}],\"grade\":[{{\"type\":\"hold\",\"length_m\":{length_m},\"grade_pct\":0.0}}]}}"
        );
        let course = Course::from_str(&json).expect("switchback course");
        let along_route_m = 600.0;
        assert!(along_route_m < course.length_m());
        let player = course.position_at(0.0);
        let ahead = course.position_at(along_route_m);
        let gap = rider_gap_m(player, ahead);
        assert!(
            (gap - 80.0).abs() < 15.0,
            "expected ~80 m spatial gap, got {gap} m at {along_route_m} m along route"
        );
        assert!(
            rider_visible(gap, false),
            "rider {along_route_m} m along route but {gap} m in space must show"
        );
    }

    #[test]
    fn rider_tag_alpha_fades_with_distance() {
        assert_eq!(rider_tag_alpha(0.0), 1.0);
        assert_eq!(rider_tag_alpha(26.0), 1.0);
        assert!((rider_tag_alpha(37.0) - 0.5).abs() < f32::EPSILON);
        assert_eq!(rider_tag_alpha(48.0), 0.0);
        assert_eq!(rider_tag_alpha(60.0), 0.0);
        assert_eq!(rider_tag_alpha(-10.0), 1.0);
        assert_eq!(rider_tag_alpha(f64::NAN), 0.0);
    }

    #[test]
    fn workout_and_strava_text_stay_plain() {
        assert_eq!(bot_tag("Maya", Some(2.2)), "2.2 W/kg — Maya");
        assert_eq!(bot_tag("Noah", None), "Noah");
        assert_eq!(workout_title("Sweet spot", 1, 3), "Sweet spot  2 of 3");
        assert_eq!(workout_target(Some(176.4)), "176 W");
        assert_eq!(workout_target(None), "Open");
        assert_eq!(workout_clock(65.0), "1:05");
        assert_eq!(bias_label(0), "");
        assert_eq!(bias_label(5), "+5%");
        assert_eq!(bias_label(-5), "-5%");
        assert_eq!(
            next_interval(Some("Spin-up"), Some(120.0)),
            "Next  Spin-up  120 W"
        );
        assert_eq!(workout_length(45.0 * 60.0), "45 min");
        assert_eq!(
            workout_metrics(45.0 * 60.0, 58, 0.88, 540),
            "45 min · 58 TSS · IF 0.88 · 540 kJ"
        );
        assert_eq!(
            workout_metrics(0.0, 0, f32::NAN, 0),
            "— · 0 TSS · IF 0.00 · 0 kJ"
        );
        assert_eq!(
            workout_result_line(0.72, 186.2),
            "72% in range    186 W avg"
        );
        assert_eq!(
            strava_line(&StravaRow::Connected("Ada".to_owned())),
            "Strava    Connected: Ada (Disconnect)"
        );
        assert_eq!(
            strava_line(&StravaRow::Waiting),
            "Strava    Waiting for browser..."
        );
    }
}
