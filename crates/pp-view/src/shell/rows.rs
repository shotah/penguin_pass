use pp_session::{
    CoachSnapshot, CourseChoice, CriticalPower, GeneratorField, HeartProfile, HeartZoneMethod,
    PeakPowerCurve, PlanProgress, RideLogEntry, RideSummary, TerrainPreset, builtin_plans,
    find_plan, generator_theme_label, heart_zone_bounds, power_zone,
};

use crate::format::{
    MISSING, format_clock, format_distance_km, format_elapsed, format_elevation_m, format_lap,
    format_power_w, format_speed_kph, format_summary_laps,
};

use super::types::{
    CourseCard, METRICS_ROW_CAP, MetricsSnapshot, ShellNet, ShellRow, TrendBar, TrendsChartData,
    WorkoutEntry,
};

pub(crate) const GENERATOR_FIELDS: [GeneratorField; 4] = [
    GeneratorField::Terrain,
    GeneratorField::Theme,
    GeneratorField::DistanceKm,
    GeneratorField::Seed,
];

/// One generator stepper line for the course picker.
#[must_use]
pub fn generator_field_row(field: GeneratorField, draft: &CourseChoice) -> ShellRow {
    row(
        generator_field_label(field),
        &generator_field_detail(field, draft),
    )
}

fn generator_field_label(field: GeneratorField) -> &'static str {
    match field {
        GeneratorField::Terrain => "Terrain",
        GeneratorField::Theme => "Theme",
        GeneratorField::DistanceKm => "Distance",
        GeneratorField::Seed => "Seed",
    }
}

fn generator_field_detail(field: GeneratorField, draft: &CourseChoice) -> String {
    let CourseChoice::Generated {
        terrain,
        distance_km,
        seed,
        theme,
        ..
    } = draft
    else {
        return String::new();
    };
    match field {
        GeneratorField::Terrain => format!("◀ {} ▶", terrain_preset_label(*terrain)),
        GeneratorField::Theme => format!("◀ {} ▶", generator_theme_label(theme)),
        GeneratorField::DistanceKm => format!("◀ {distance_km} km ▶"),
        GeneratorField::Seed => format!("◀ {seed} ▶"),
    }
}

fn terrain_preset_label(terrain: TerrainPreset) -> &'static str {
    match terrain {
        TerrainPreset::Flat => "Flat",
        TerrainPreset::Rolling => "Rolling",
        TerrainPreset::Mountain => "Mountain",
        TerrainPreset::Desert => "Desert",
    }
}

pub(crate) fn course_picker_row_count(courses: &[CourseCard], generator_editing: bool) -> usize {
    if generator_editing {
        GENERATOR_FIELDS.len() + 1
    } else {
        courses.len() + 1
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum TitleRow {
    StartRide,
    Course,
    Workout,
    CastTv,
    RiderBike,
    RideTogether,
    Trainer,
    HeartRate,
    Progress,
    Metrics,
    Trends,
    Settings,
    Quit,
}

impl TitleRow {
    pub(crate) const ALL: &[TitleRow] = &[
        TitleRow::StartRide,
        TitleRow::Course,
        TitleRow::Workout,
        TitleRow::CastTv,
        TitleRow::RiderBike,
        TitleRow::RideTogether,
        TitleRow::Trainer,
        TitleRow::HeartRate,
        TitleRow::Progress,
        TitleRow::Metrics,
        TitleRow::Trends,
        TitleRow::Settings,
        TitleRow::Quit,
    ];

    pub(crate) fn label(self) -> &'static str {
        match self {
            TitleRow::StartRide => "Start ride",
            TitleRow::Course => "Course",
            TitleRow::Workout => "Workout",
            TitleRow::CastTv => "Cast to TV",
            TitleRow::RiderBike => "Rider & bike",
            TitleRow::RideTogether => "Ride together",
            TitleRow::Trainer => "Trainer",
            TitleRow::HeartRate => "Heart rate",
            TitleRow::Progress => "Progress",
            TitleRow::Metrics => "Metrics",
            TitleRow::Trends => "Trends",
            TitleRow::Settings => "Settings",
            TitleRow::Quit => "Quit",
        }
    }

    pub(crate) fn group(self) -> Option<TitleGroup> {
        match self {
            TitleRow::RiderBike => Some(TitleGroup::Rider),
            TitleRow::Progress | TitleRow::Metrics | TitleRow::Trends => Some(TitleGroup::Stats),
            TitleRow::StartRide
            | TitleRow::Course
            | TitleRow::Workout
            | TitleRow::CastTv
            | TitleRow::Trainer
            | TitleRow::HeartRate
            | TitleRow::RideTogether
            | TitleRow::Settings
            | TitleRow::Quit => None,
        }
    }
}

/// Accordion parent on the title rail.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum TitleGroup {
    Rider,
    Stats,
}

impl TitleGroup {
    pub(crate) const ALL: &[TitleGroup] = &[TitleGroup::Rider, TitleGroup::Stats];

    pub(crate) fn label(self) -> &'static str {
        match self {
            TitleGroup::Rider => "Rider",
            TitleGroup::Stats => "Stats",
        }
    }

    pub(crate) fn children(self) -> &'static [TitleRow] {
        match self {
            TitleGroup::Rider => &[TitleRow::RiderBike],
            TitleGroup::Stats => &[TitleRow::Progress, TitleRow::Metrics, TitleRow::Trends],
        }
    }
}

/// One visible title line: a destination row or an accordion parent.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum TitleEntry {
    Row(TitleRow),
    Group(TitleGroup),
}

impl TitleEntry {
    #[expect(dead_code)]
    pub(crate) fn label(self) -> &'static str {
        match self {
            TitleEntry::Row(row) => row.label(),
            TitleEntry::Group(group) => group.label(),
        }
    }

    pub(crate) fn in_group(self, group: TitleGroup) -> bool {
        match self {
            TitleEntry::Group(parent) => parent == group,
            TitleEntry::Row(row) => row.group() == Some(group),
        }
    }
}

/// Visible title entries for the current accordion state. Groups start collapsed.
pub(crate) fn visible_title_entries(rider_open: bool, stats_open: bool) -> Vec<TitleEntry> {
    let mut entries = vec![
        TitleEntry::Row(TitleRow::StartRide),
        TitleEntry::Row(TitleRow::Course),
        TitleEntry::Row(TitleRow::Workout),
        TitleEntry::Row(TitleRow::CastTv),
        TitleEntry::Row(TitleRow::Trainer),
        TitleEntry::Row(TitleRow::HeartRate),
        TitleEntry::Group(TitleGroup::Rider),
    ];
    if rider_open {
        entries.extend(
            TitleGroup::Rider
                .children()
                .iter()
                .copied()
                .map(TitleEntry::Row),
        );
    }
    entries.push(TitleEntry::Row(TitleRow::RideTogether));
    entries.push(TitleEntry::Group(TitleGroup::Stats));
    if stats_open {
        entries.extend(
            TitleGroup::Stats
                .children()
                .iter()
                .copied()
                .map(TitleEntry::Row),
        );
    }
    entries.push(TitleEntry::Row(TitleRow::Settings));
    entries.push(TitleEntry::Row(TitleRow::Quit));
    entries
}

pub(crate) fn title_entry_for_label(label: &str) -> Option<TitleEntry> {
    if let Some(group) = TitleGroup::ALL
        .iter()
        .copied()
        .find(|group| group.label() == label)
    {
        return Some(TitleEntry::Group(group));
    }
    TitleRow::ALL
        .iter()
        .copied()
        .find(|row| row.label() == label)
        .map(TitleEntry::Row)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum PauseRow {
    Resume,
    Trainer,
    Heart,
    Settings,
    Riders,
    Invite,
    LeaveGroup,
    EndRide,
    Progress,
    IntensityDown,
    IntensityUp,
    SkipWorkout,
    RestartRide,
}

pub(crate) fn pause_row_kinds(net: &ShellNet, workout_active: bool) -> Vec<PauseRow> {
    let mut kinds = vec![PauseRow::Resume];
    if workout_active {
        kinds.extend([
            PauseRow::IntensityDown,
            PauseRow::IntensityUp,
            PauseRow::SkipWorkout,
        ]);
    }
    if net.in_group {
        kinds.push(PauseRow::Riders);
        if net.steam_invites {
            kinds.push(PauseRow::Invite);
        }
        kinds.push(PauseRow::LeaveGroup);
    }
    kinds.extend([
        PauseRow::Trainer,
        PauseRow::Heart,
        PauseRow::Settings,
        PauseRow::Progress,
    ]);
    if !net.in_group {
        kinds.push(PauseRow::RestartRide);
    }
    kinds.push(PauseRow::EndRide);
    kinds
}

pub(crate) fn pause_row_count(net: &ShellNet, workout_active: bool) -> usize {
    pause_row_kinds(net, workout_active).len()
}

pub fn pause_rows(
    trainer: &str,
    heart: &str,
    net: &ShellNet,
    workout_active: bool,
) -> Vec<ShellRow> {
    pause_row_kinds(net, workout_active)
        .into_iter()
        .map(|kind| match kind {
            PauseRow::Resume => row("Resume", ""),
            PauseRow::Trainer => row("Trainer", trainer),
            PauseRow::Heart => row("Heart rate", heart),
            PauseRow::Settings => row("Settings", ""),
            PauseRow::Riders => row("Riders", ""),
            PauseRow::Invite => row("Invite", ""),
            PauseRow::LeaveGroup => row("Leave group", ""),
            PauseRow::EndRide => row("End ride", ""),
            PauseRow::Progress => row("Progress", ""),
            PauseRow::IntensityDown => row("Intensity −5%", ""),
            PauseRow::IntensityUp => row("Intensity +5%", ""),
            PauseRow::SkipWorkout => row("Skip interval", ""),
            PauseRow::RestartRide => row("Restart ride", ""),
        })
        .collect()
}

pub(crate) fn pause_detail(net: &ShellNet) -> &'static str {
    if net.in_group {
        "The ride keeps going. Other riders do not pause."
    } else {
        "The ride keeps going underneath."
    }
}

/// Title glance when Ramp test and Tuning Loop are both selected.
#[must_use]
pub fn ftp_test_title(
    selected_workout_id: Option<&str>,
    course_route_id: Option<&str>,
) -> Option<&'static str> {
    pp_session::ftp_test_selected(selected_workout_id, course_route_id).then_some("FTP test")
}

/// Build workout picker rows: free ride, FTP test, plans, optional leave, then library workouts.
#[must_use]
pub fn plan_workout_rows(
    active_plan_id: Option<&str>,
    completed: &[usize],
    selected_workout_id: Option<&str>,
    workouts: &[(String, String, String)],
) -> (Vec<ShellRow>, Vec<WorkoutEntry>, Option<String>) {
    let mut rows = vec![ShellRow {
        label: "Free ride".to_owned(),
        detail: String::new(),
        header: false,
        disclosure: None,
        indent: false,
    }];
    let mut entries = vec![WorkoutEntry::FreeRide];
    rows.push(row("FTP test", "Ramp test · Tuning Loop"));
    entries.push(WorkoutEntry::FtpTest);
    let mut title_name = None;

    for plan in builtin_plans() {
        let active = active_plan_id == Some(plan.id);
        let total = plan.sessions.len();
        let done = completed.len();
        let detail = if active {
            let progress = PlanProgress {
                plan_id: plan.id.to_owned(),
                completed: completed.to_vec(),
            };
            if progress.is_complete(plan) {
                format!("Active · Complete ({total}/{total})")
            } else if let Some((_, next)) = progress.next_session(plan) {
                format!(
                    "Active · Wk {} ({}/{}) · {}",
                    next.week,
                    done + 1,
                    total,
                    next.focus
                )
            } else {
                format!("Active · Complete ({total}/{total})")
            }
        } else {
            format!("4 wk · {total} rides")
        };
        rows.push(ShellRow {
            label: format!("Plan · {}", plan.name),
            detail,
            header: false,
            disclosure: None,
            indent: false,
        });
        entries.push(WorkoutEntry::Plan(Some(plan.id.to_owned())));
    }

    if active_plan_id.is_some() {
        rows.push(ShellRow {
            label: "Leave training plan".to_owned(),
            detail: "Keep progress, switch off plan".to_owned(),
            header: false,
            disclosure: None,
            indent: false,
        });
        entries.push(WorkoutEntry::Plan(None));
    }

    for (name, detail, id) in workouts {
        rows.push(ShellRow {
            label: name.clone(),
            detail: detail.clone(),
            header: false,
            disclosure: None,
            indent: false,
        });
        entries.push(WorkoutEntry::Workout(id.clone()));
    }

    if let Some(plan_id) = active_plan_id
        && let Some(plan) = find_plan(plan_id)
    {
        let progress = PlanProgress {
            plan_id: plan_id.to_owned(),
            completed: completed.to_vec(),
        };
        if let Some((_, next)) = progress.next_session(plan)
            && selected_workout_id == Some(next.workout_id)
        {
            let total = plan.sessions.len();
            title_name = Some(format!(
                "{} · Wk {} ({}/{})",
                plan.name,
                next.week,
                completed.len() + 1,
                total
            ));
        }
    }

    (rows, entries, title_name)
}
pub(crate) fn row(label: &str, detail: &str) -> ShellRow {
    ShellRow {
        label: label.to_owned(),
        detail: detail.to_owned(),
        header: false,
        disclosure: None,
        indent: false,
    }
}

pub(crate) fn header_row(label: &str, detail: &str) -> ShellRow {
    ShellRow {
        label: label.to_owned(),
        detail: detail.to_owned(),
        header: true,
        disclosure: None,
        indent: false,
    }
}

/// Accordion parent. `open` chooses the expanded arrow.
pub(crate) fn disclosure_row(label: &str, detail: &str, open: bool) -> ShellRow {
    let mut row = row(label, detail);
    row.disclosure = Some(open);
    row
}

/// Child of an open accordion.
pub(crate) fn indent_row(label: &str, detail: &str) -> ShellRow {
    let mut row = row(label, detail);
    row.indent = true;
    row
}

fn effort_detail(time_s: f64, date: &str) -> String {
    let mut detail = format_clock(time_s);
    if !date.is_empty() {
        detail.push_str(" · ");
        detail.push_str(date);
    }
    detail
}

fn format_streak_days(days: u32) -> String {
    if days == 1 {
        "1 day".to_owned()
    } else {
        format!("{days} days")
    }
}

fn capitalize_words(text: &str) -> String {
    text.split('_')
        .map(|word| {
            let mut chars = word.chars();
            match chars.next() {
                None => String::new(),
                Some(first) => {
                    let mut out = first.to_uppercase().to_string();
                    out.push_str(chars.as_str());
                    out
                }
            }
        })
        .collect::<Vec<_>>()
        .join(" ")
}

/// Walk from the current directory toward the filesystem root and return the
/// first `godot/themes` directory that exists.
fn discover_themes_dir() -> Option<std::path::PathBuf> {
    let mut dir = std::env::current_dir().ok()?;
    loop {
        let candidate = dir.join("godot").join("themes");
        if candidate.is_dir() {
            return Some(candidate);
        }
        if !dir.pop() {
            return None;
        }
    }
}

/// Display name for a biome stem. Prefer [`pp_theme::Theme::label`] when
/// `godot/themes/<stem>.json` is reachable; otherwise capitalise the stem.
fn biome_display_label(stem: &str) -> String {
    if pp_theme::is_theme_name(stem)
        && let Some(themes_dir) = discover_themes_dir()
    {
        let path = themes_dir.join(format!("{stem}.json"));
        if let Ok(text) = std::fs::read_to_string(&path)
            && let Ok(theme) = pp_theme::Theme::parse(&text)
        {
            return theme.label;
        }
    }
    capitalize_words(stem)
}

pub(crate) fn metrics_route_label(route_id: &str) -> String {
    match route_id {
        "flat" => "Flat".to_owned(),
        "rolling" => "Rolling".to_owned(),
        "mountain" => "Mountain".to_owned(),
        "endless" => "Endless Road".to_owned(),
        stem if pp_theme::is_theme_name(stem) => biome_display_label(stem),
        other => capitalize_words(other),
    }
}

fn metrics_record_label(key: &str) -> String {
    let (base, reversed) = if let Some(stripped) = key.strip_suffix(":rev") {
        (stripped, true)
    } else {
        (key, false)
    };
    let name = metrics_record_base_name(base);
    if reversed {
        format!("{name}, reverse")
    } else {
        name
    }
}

pub(crate) fn metrics_record_base_name(base: &str) -> String {
    match base {
        _ if base.starts_with("endless-") => "Endless Road".to_owned(),
        _ if let Some(id) = base.strip_prefix("route:") => capitalize_words(id),
        _ => {
            let parts: Vec<&str> = base.split('-').collect();
            if parts.len() >= 2 {
                let terrain = parts[0];
                if matches!(terrain, "flat" | "rolling" | "mountain")
                    || pp_theme::is_theme_name(terrain)
                {
                    let terrain_name = match terrain {
                        "flat" => "Flat".to_owned(),
                        "rolling" => "Rolling".to_owned(),
                        "mountain" => "Mountain".to_owned(),
                        stem if pp_theme::is_theme_name(stem) => biome_display_label(stem),
                        _ => terrain.to_owned(),
                    };
                    return format!("{terrain_name} {} km", parts[1]);
                }
            }
            capitalize_words(base)
        }
    }
}

fn metrics_segment_label(segment_id: &str) -> String {
    match segment_id {
        "lap" => "Lap".to_owned(),
        "sprint" => "Sprint".to_owned(),
        _ if let Some(rest) = segment_id.strip_prefix("climb-") => {
            format!("Climb at {rest} m")
        }
        other => other.to_owned(),
    }
}

fn effort_sort_key(segment_id: &str) -> (u8, i32, String) {
    match segment_id {
        "lap" => (0, 0, String::new()),
        "sprint" => (1, 0, String::new()),
        id if id.starts_with("climb-") => {
            let metres = id
                .strip_prefix("climb-")
                .and_then(|value| value.parse::<i32>().ok())
                .unwrap_or(0);
            (2, metres, String::new())
        }
        other => (3, 0, other.to_owned()),
    }
}

fn heart_zone_method_label(method: HeartZoneMethod) -> &'static str {
    match method {
        HeartZoneMethod::Lthr => "LTHR",
        HeartZoneMethod::Karvonen => "HRR",
        HeartZoneMethod::MaxHr => "Max HR",
    }
}

fn coach_peak_watts(watts: Option<u16>) -> String {
    watts
        .map(|watts| format!("{watts} W"))
        .unwrap_or_else(|| "—".to_owned())
}

fn append_coach_peak_rows(rows: &mut Vec<ShellRow>, peaks: &PeakPowerCurve) {
    let any = peaks.peak_5s_w.is_some()
        || peaks.peak_15s_w.is_some()
        || peaks.peak_1m_w.is_some()
        || peaks.peak_5m_w.is_some()
        || peaks.peak_20m_w.is_some()
        || peaks.peak_60m_w.is_some();
    if !any {
        rows.push(row("Peak power", "Ride to build curve"));
        return;
    }
    if peaks.peak_5s_w.is_some() || peaks.peak_15s_w.is_some() || peaks.peak_1m_w.is_some() {
        let left = peaks.peak_5s_w.or(peaks.peak_15s_w);
        let right = peaks.peak_1m_w;
        rows.push(row(
            "Peaks 5s / 1m",
            &format!("{} · {}", coach_peak_watts(left), coach_peak_watts(right)),
        ));
    }
    if peaks.peak_5m_w.is_some() || peaks.peak_20m_w.is_some() || peaks.peak_60m_w.is_some() {
        rows.push(row(
            "Peaks 5m / 20m",
            &format!(
                "{} · {}",
                coach_peak_watts(peaks.peak_5m_w),
                coach_peak_watts(peaks.peak_20m_w)
            ),
        ));
    }
}

fn coach_heart_zones_detail(profile: HeartProfile) -> String {
    match heart_zone_bounds(profile) {
        Some((method, [z1, z2, z3, z4])) => {
            format!("{} ({z1}/{z2}/{z3}/{z4})", heart_zone_method_label(method))
        }
        None => "Set Max HR or pair strap".to_owned(),
    }
}

fn coach_critical_power_detail(cp: CriticalPower) -> String {
    let est = if cp.estimated_from_curve {
        ""
    } else {
        " (est.)"
    };
    format!(
        "{} W · W′ {:.1} kJ{est}",
        cp.cp_w,
        cp.w_prime_j as f32 / 1000.0
    )
}

fn append_physiology_rows(rows: &mut Vec<ShellRow>, coach: &CoachSnapshot) {
    rows.push(header_row("Physiology", ""));
    rows.push(row("Profile", coach.phenotype.label()));
    rows.push(row(
        "Critical power",
        &coach_critical_power_detail(coach.cp),
    ));
    append_coach_peak_rows(rows, &coach.peaks);
    rows.push(row(
        "Heart zones",
        &coach_heart_zones_detail(coach.heart_profile),
    ));
    if let Some(detail) = last_heart_zone_detail(&coach.recent_rides) {
        rows.push(row("Last HR zones", &detail));
    }
}

fn cardiac_drift_note(pct: f32) -> &'static str {
    if pct <= 5.0 {
        "steady"
    } else if pct <= 8.0 {
        "moderate"
    } else {
        "high"
    }
}

/// Watts for the summary **Use N W as FTP** row.
///
/// Only offered when the ride was saved. Unsaved virtual rides may still carry
/// workout metrics on [`RideSummary`], but they must not prompt an FTP write.
#[must_use]
pub fn summary_ftp_offer_w(summary: &RideSummary, ride_saved: bool) -> Option<u16> {
    if !ride_saved {
        return None;
    }
    summary
        .workout_result
        .as_ref()
        .and_then(|result| result.ramp_test_ftp_w)
        .filter(|watts| watts.is_finite() && *watts > 0.0)
        .map(|watts| watts.round() as u16)
        .or(summary.suggested_ftp_w)
}

/// One summary line for lap progress.
///
/// With no line-crossed laps the label is **Current lap** and the detail is
/// the lap number in progress. Otherwise **Laps** lists completed laps and the
/// best finished lap time.
#[must_use]
pub fn summary_lap_row(summary: &RideSummary) -> ShellRow {
    if summary.completed_laps == 0 {
        let current = summary.laps.iter().map(|lap| lap.lap).max().unwrap_or(1);
        return row("Current lap", &format_lap(current));
    }
    let completed_times: Vec<(u32, f64)> = summary
        .laps
        .iter()
        .filter(|lap| lap.lap <= summary.completed_laps)
        .map(|lap| (lap.lap, lap.time_s))
        .collect();
    row("Laps", &format_summary_laps(&completed_times))
}

/// Label/detail rows for the ride summary screen.
#[must_use]
pub fn summary_rows(summary: &RideSummary) -> Vec<ShellRow> {
    let speed = if summary.moving_s > 0.5 {
        format_speed_kph((summary.distance_m / summary.moving_s * 3.6) as f32)
    } else {
        MISSING.to_owned()
    };
    let mut rows = vec![
        row("Time", &format_elapsed(summary.elapsed_s)),
        row(
            "Distance",
            &format!("{} km", format_distance_km(summary.distance_m)),
        ),
        row(
            "Climbing",
            &format!("{} m", format_elevation_m(summary.ascent_m)),
        ),
        row(
            "Average power",
            &format!("{} W", format_power_w(summary.average_power_w)),
        ),
        row(
            "Best power",
            &format!("{} W", format_power_w(summary.max_power_w)),
        ),
        row(
            "Energy",
            &format!("{} kcal", format_power_w(summary.energy_kcal())),
        ),
        row("Average speed", &format!("{speed} km/h")),
        summary_lap_row(summary),
        row("Fish", &summary.fish.to_string()),
        row("Best combo", &summary.best_combo.to_string()),
    ];
    let lap_insert = rows
        .iter()
        .position(|line| line.label == "Current lap" || line.label == "Laps")
        .unwrap_or(rows.len());
    let mut hr_rows = Vec::new();
    if let Some(avg) = summary
        .average_heart_rate_bpm
        .filter(|value| value.is_finite())
    {
        hr_rows.push(row(
            "Avg heart rate",
            &format!("{} bpm", avg.round() as i32),
        ));
    }
    if let Some(max) = summary.max_heart_rate_bpm {
        hr_rows.push(row("Max heart rate", &format!("{max} bpm")));
    }
    if let Some(detail) = summary
        .heart_zone_s
        .as_ref()
        .and_then(heart_zone_time_detail)
    {
        hr_rows.push(row("HR time in zone", &detail));
    }
    if !hr_rows.is_empty() {
        rows.splice(lap_insert..lap_insert, hr_rows);
    }
    if let Some(result) = &summary.workout_result {
        rows.push(row(
            "Workout",
            &crate::extras::workout_result_line(result.in_range_fraction, result.average_power_w),
        ));
        if let Some(watts) = result.ramp_test_ftp_w.filter(|watts| watts.is_finite()) {
            rows.push(row(
                "Estimated FTP",
                &format!("{} W", format_power_w(watts)),
            ));
        }
    }
    for segment in &summary.segments {
        let mark = if segment.record { "record" } else { "" };
        rows.push(row(
            &segment.name,
            &format!("{}  {mark}", crate::arcade::segment_clock(segment.time_s)),
        ));
    }
    if let Some(pct) = summary.decoupling_pct.filter(|pct| pct.is_finite()) {
        let note = cardiac_drift_note(pct);
        rows.push(row("Cardiac drift", &format!("{pct:+.1}% ({note})")));
    }
    rows
}

fn cap_metrics_rows(mut rows: Vec<ShellRow>) -> Vec<ShellRow> {
    if rows.len() > METRICS_ROW_CAP {
        rows.truncate(METRICS_ROW_CAP - 1);
        rows.push(row("More", "Some saved lines are not shown."));
    }
    rows
}

fn short_date(date: &str) -> String {
    if date.len() >= 10
        && date.as_bytes().get(4) == Some(&b'-')
        && date.as_bytes().get(7) == Some(&b'-')
    {
        let month = &date[5..7];
        let day = &date[8..10];
        return format!("{month}/{day}");
    }
    if date.is_empty() {
        "—".to_owned()
    } else {
        date.to_owned()
    }
}

fn trend_date_short(date: &str, ordinal: usize) -> String {
    if date.len() >= 10
        && date.as_bytes().get(4) == Some(&b'-')
        && date.as_bytes().get(7) == Some(&b'-')
    {
        let month = &date[5..7];
        let day = &date[8..10];
        return format!("{month}/{day}");
    }
    format!("#{ordinal}")
}

fn short_course(course: &str) -> String {
    let trimmed = course.trim();
    if trimmed.len() <= 18 {
        trimmed.to_owned()
    } else {
        let mut out = trimmed[..18].to_owned();
        out.push('…');
        out
    }
}

fn format_moving_compact(moving_s: f64) -> String {
    let mins = (moving_s / 60.0).round() as i64;
    if mins >= 60 {
        let hours = mins / 60;
        let rem = mins % 60;
        format!("{hours}h{rem:02}m")
    } else {
        format!("{mins}m")
    }
}

fn normalize_ef_frac(value: f32, min: f32, max: f32) -> f32 {
    if !value.is_finite() {
        return 0.5;
    }
    if (max - min).abs() < f32::EPSILON {
        0.5
    } else {
        let t = ((value - min) / (max - min)).clamp(0.0, 1.0);
        0.25 + t * 0.6
    }
}

fn format_power_with_delta(power_w: f32, delta_w: Option<f32>) -> String {
    let base = format!("{} W", power_w.round() as i32);
    match delta_w.filter(|d| d.is_finite() && d.abs() >= 0.5) {
        Some(delta) => format!("{base} ({delta:+.0} W)"),
        None => base,
    }
}

fn format_tss_with_delta(tss: f32, delta_pct: Option<f32>) -> String {
    let base = format!("{} TSS", tss.round() as i32);
    match delta_pct.filter(|p| p.is_finite() && p.abs() >= 0.05) {
        Some(pct) => format!("{base} ({pct:+.0}%)"),
        None => base,
    }
}

fn format_ef_with_delta(ef: f32, delta_pct: Option<f32>) -> String {
    let base = format!("{ef:.2} W/bpm");
    match delta_pct.filter(|p| p.is_finite() && p.abs() >= 0.05) {
        Some(pct) => format!("{base} ({pct:+.1}%)"),
        None => base,
    }
}

fn format_hr_with_delta(hr_bpm: f32, delta_bpm: Option<f32>) -> String {
    let base = format!("{} bpm", hr_bpm.round() as i32);
    match delta_bpm.filter(|d| d.is_finite() && d.abs() >= 0.5) {
        Some(delta) => format!("{base} ({delta:+.0})"),
        None => base,
    }
}

fn heart_zone_time_detail(zone_s: &[f32; 5]) -> Option<String> {
    let mut parts = Vec::new();
    for (index, seconds) in zone_s.iter().enumerate() {
        if seconds.is_finite() && *seconds >= 1.0 {
            parts.push(format!(
                "Z{} {}",
                index + 1,
                format_clock(f64::from(*seconds))
            ));
        }
    }
    (!parts.is_empty()).then(|| parts.join(" · "))
}

fn last_heart_zone_detail(rides: &[RideLogEntry]) -> Option<String> {
    rides
        .iter()
        .rev()
        .find_map(|ride| ride.heart_zone_s.as_ref().and_then(heart_zone_time_detail))
}

fn recent_ride_detail(ride: &RideLogEntry) -> String {
    let watts = ride.average_power_w.round() as i32;
    let dist_km = ride.distance_m / 1000.0;
    if let Some(hr) = ride.average_heart_rate_bpm.filter(|v| v.is_finite()) {
        let hr = hr.round() as i32;
        let heart = match ride.max_heart_rate_bpm {
            Some(max) => format!("{hr}/{max}bpm"),
            None => format!("{hr}bpm"),
        };
        format!("{watts}W · {heart} · {dist_km:.1}km")
    } else if let Some(tss) = ride.tss.filter(|v| v.is_finite()) {
        let tss = tss.round() as i32;
        format!("{watts}W · {dist_km:.1}km · {tss} TSS")
    } else {
        format!(
            "{watts}W · {dist_km:.1}km · {}",
            format_moving_compact(ride.moving_s)
        )
    }
}

/// Build chart data for [`Screen::Trends`].
#[must_use]
pub fn trends_chart(coach: &CoachSnapshot, ftp_w: u16) -> TrendsChartData {
    let rides = &coach.recent_rides;
    if rides.is_empty() {
        return TrendsChartData {
            headline: coach.trends.headline.clone(),
            direction: coach.trends.direction,
            ftp_frac: None,
            ftp_w,
            max_power_w: (f32::from(ftp_w) * 1.15).max(100.0),
            bars: Vec::new(),
        };
    }
    let take = rides.len().min(10);
    let window = &rides[rides.len() - take..];
    let highest = window
        .iter()
        .map(|ride| ride.average_power_w)
        .fold(0.0f32, f32::max);
    let max_power_w = highest.max(f32::from(ftp_w) * 1.15).max(100.0);
    let ftp_frac = (f32::from(ftp_w) / max_power_w).clamp(0.05, 0.95);
    let ef_values: Vec<f32> = window
        .iter()
        .filter_map(|ride| ride.efficiency_factor.filter(|value| value.is_finite()))
        .collect();
    let ef_min = ef_values.iter().copied().reduce(f32::min).unwrap_or(0.0);
    let ef_max = ef_values.iter().copied().reduce(f32::max).unwrap_or(0.0);
    let bars = window
        .iter()
        .enumerate()
        .map(|(index, ride)| {
            let ef = ride.efficiency_factor.filter(|value| value.is_finite());
            TrendBar {
                date_short: trend_date_short(&ride.date, index + 1),
                power_w: ride.average_power_w,
                power_frac: (ride.average_power_w / max_power_w).clamp(0.0, 1.0),
                zone_index: power_zone(ride.average_power_w, ftp_w).index,
                ef,
                ef_frac: ef.map(|value| normalize_ef_frac(value, ef_min, ef_max)),
            }
        })
        .collect();
    TrendsChartData {
        headline: coach.trends.headline.clone(),
        direction: coach.trends.direction,
        ftp_frac: Some(ftp_frac),
        ftp_w,
        max_power_w,
        bars,
    }
}

/// Build scrollable trends lines for [`Screen::Trends`].
#[must_use]
pub fn trends_rows(coach: &CoachSnapshot) -> Vec<ShellRow> {
    let trends = &coach.trends;
    let mut rows = Vec::new();

    rows.push(header_row("Trend summary", ""));
    rows.push(row("Trend", trends.direction.label()));
    if trends.rides_count == 0 {
        rows.push(row("Status", "Finish 2 rides to unlock trends"));
    } else {
        if let Some(power) = trends.avg_power_w {
            rows.push(row(
                "Avg power",
                &format_power_with_delta(power, trends.power_delta_w),
            ));
        }
        if let Some(tss) = trends.avg_tss {
            rows.push(row(
                "Avg load",
                &format_tss_with_delta(tss, trends.tss_delta_pct),
            ));
        }
        if let Some(ef) = trends.avg_ef {
            rows.push(row(
                "Aerobic EF",
                &format_ef_with_delta(ef, trends.ef_delta_pct),
            ));
        }
        if let Some(hr) = trends.avg_hr_bpm {
            rows.push(row(
                "Avg heart rate",
                &format_hr_with_delta(hr, trends.hr_delta_bpm),
            ));
        }
        if let Some(detail) = last_heart_zone_detail(&coach.recent_rides) {
            rows.push(row("Last HR zones", &detail));
        }
        rows.push(row(
            "Recent volume",
            &format!(
                "{:.1} km · {}",
                trends.total_distance_m / 1000.0,
                format_elapsed(trends.total_moving_s)
            ),
        ));
        if trends.total_ascent_m >= 1.0 {
            rows.push(row(
                "Recent climbing",
                &format!(
                    "{} m · {} rides",
                    trends.total_ascent_m.round() as i64,
                    trends.rides_count
                ),
            ));
        }
    }

    rows.push(header_row("Recent rides", ""));
    if coach.recent_rides.is_empty() {
        rows.push(row("No rides yet", "Complete a ride over 1 min"));
    } else {
        for ride in coach.recent_rides.iter().rev().take(12) {
            rows.push(row(
                &format!(
                    "{} · {}",
                    short_date(&ride.date),
                    short_course(&ride.course)
                ),
                &recent_ride_detail(ride),
            ));
        }
    }

    cap_metrics_rows(rows)
}

/// Build scrollable metrics lines for [`Screen::Metrics`].
#[must_use]
pub fn metrics_rows(snapshot: &MetricsSnapshot) -> Vec<ShellRow> {
    let mut rows = Vec::new();

    rows.push(header_row("Totals", ""));
    rows.push(row("Rides", &snapshot.rides.to_string()));
    rows.push(row(
        "Distance",
        &format!("{} km", format_distance_km(snapshot.distance_m)),
    ));
    rows.push(row("Time", &format_elapsed(snapshot.time_s)));
    rows.push(row(
        "Ascent",
        &format!("{} m", snapshot.ascent_m.round() as i64),
    ));
    rows.push(row("Fish", &snapshot.fish.to_string()));
    rows.push(row("Golden fish", &snapshot.golden_fish.to_string()));
    rows.push(row("Best combo", &snapshot.best_combo.to_string()));
    rows.push(row("Streak", &format_streak_days(snapshot.streak_days)));
    rows.push(row("Record rides", &snapshot.segment_records.to_string()));

    if let Some(coach) = &snapshot.coach {
        append_physiology_rows(&mut rows, coach);
    }

    rows.push(header_row("Routes", ""));
    if snapshot.routes.is_empty() {
        rows.push(row("None yet", ""));
    } else {
        for route_id in &snapshot.routes {
            rows.push(row(&metrics_route_label(route_id), ""));
        }
    }

    rows.push(header_row("Records", ""));
    if snapshot.records.is_empty() {
        rows.push(row("None yet", ""));
    } else {
        for record in &snapshot.records {
            let length_km = record.length_m / 1000.0;
            rows.push(header_row(
                &metrics_record_label(&record.key),
                &format!("{length_km:.1} km"),
            ));
            let mut efforts: Vec<_> = record.efforts.iter().collect();
            efforts.sort_by(|left, right| {
                effort_sort_key(&left.segment_id).cmp(&effort_sort_key(&right.segment_id))
            });
            for effort in efforts {
                rows.push(row(
                    &metrics_segment_label(&effort.segment_id),
                    &effort_detail(effort.time_s, &effort.date),
                ));
            }
            if let Some(time_s) = record.standing_start_s {
                rows.push(row(
                    "Standing start",
                    &effort_detail(time_s, &record.standing_start_date),
                ));
            }
        }
    }

    cap_metrics_rows(rows)
}
