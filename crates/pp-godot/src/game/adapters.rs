use super::imports::*;
use super::pose;

pub(crate) fn human_bot_metas(session: &Session) -> Vec<crate::bots::BotHumanMeta> {
    const HUMAN_BOT: u32 = 0x8000_0000;
    session
        .room_peers()
        .iter()
        .map(|peer| crate::bots::BotHumanMeta {
            bot_id: HUMAN_BOT | u32::from(peer.rider_id),
            real_trainer: peer.real_trainer,
            stale: peer.stale,
            draw_alpha: pp_view::together::human_draw_alpha(peer.stale),
        })
        .collect()
}
pub(crate) enum RiderBikeField {
    Rider,
    Kit,
    Bike,
}

fn rider_options() -> Vec<pp_view::menu::RiderOption> {
    pp_rider::RiderPreset::all()
        .into_iter()
        .map(|preset| pp_view::menu::RiderOption {
            id: preset.id.to_owned(),
            name: preset.name.to_owned(),
        })
        .collect()
}

pub(crate) fn named_option<'a>(options: &'a [pp_view::menu::RiderOption], id: &'a str) -> &'a str {
    options
        .iter()
        .find(|option| option.id == id)
        .map(|option| option.name.as_str())
        .unwrap_or(id)
}

pub(crate) fn step_named(
    current: &str,
    options: &[pp_view::menu::RiderOption],
    increase: bool,
) -> String {
    if options.is_empty() {
        return current.to_owned();
    }
    let next = match options.iter().position(|option| option.id == current) {
        Some(index) if increase => (index + 1) % options.len(),
        Some(index) => (index + options.len() - 1) % options.len(),
        None if increase => 0,
        None => options.len() - 1,
    };
    options[next].id.clone()
}

pub(crate) fn menu_snapshot(session: &Session) -> pp_view::menu::Snapshot {
    let net = session.together();
    let status = session.status();
    pp_view::menu::Snapshot {
        settings: session.settings().clone(),
        status_line: status.line,
        dashboard: status.dashboard,
        dashboard_urls: status.dashboard_urls,
        dashboard_error: status.dashboard_error,
        devices: session
            .discovered()
            .into_iter()
            .map(|device| pp_view::menu::Device {
                id: device.id,
                name: device.name,
                rssi_dbm: device.rssi_dbm,
                power_only: !device.ftms && !device.fec,
                bars: 0,
                ftms: device.ftms,
                cycling_power: device.cycling_power,
                fec: device.fec,
                remembered: false,
            })
            .collect(),
        music_report: String::new(),
        phase: pp_session::LinkPhase::Idle,
        failure_reason: String::new(),
        connected_name: String::new(),
        controller_status: pp_view::menu::ControllerStatus::default(),
        straps: Vec::new(),
        heart_line: session.heart_rate_menu_line(),
        heart_radio_expected: session.heart_radio_enabled(),
        riders: rider_options(),
        kits: crate::menu::kit_options(session),
        bikes: crate::menu::bike_options(),
        strava: crate::menu::strava_row(&session.strava_state()),
        cast: session.tv_cast_status(),
        in_group: net.room_open && net.ride_state != RideState::Finished,
        steam_invites: net.caps.steam && net.room_open,
    }
}

pub(crate) fn summary_figures(totals: &pp_session::RideSummary) -> Vec<(String, String)> {
    let shell_rows = pp_view::shell::summary_rows(totals);
    let average_speed = shell_rows
        .iter()
        .find(|row| row.label == "Average speed")
        .expect("summary_rows always includes Average speed")
        .detail
        .clone();
    let lap_figure = shell_rows
        .iter()
        .find(|row| row.label == "Laps" || row.label == "Current lap")
        .expect("summary_rows always includes a lap row");
    let mut figures = vec![
        (
            "Time".to_owned(),
            pp_view::format::format_elapsed(totals.elapsed_s),
        ),
        (
            "Distance".to_owned(),
            format!(
                "{} km",
                pp_view::format::format_distance_km(totals.distance_m)
            ),
        ),
        (
            "Climbing".to_owned(),
            format!("{} m", pp_view::format::format_elevation_m(totals.ascent_m)),
        ),
        (
            "Average power".to_owned(),
            format!(
                "{} W",
                pp_view::format::format_power_w(totals.average_power_w)
            ),
        ),
        (
            "Best power".to_owned(),
            format!("{} W", pp_view::format::format_power_w(totals.max_power_w)),
        ),
        (
            "Energy".to_owned(),
            format!(
                "{} kcal",
                pp_view::format::format_power_w(totals.energy_kcal())
            ),
        ),
        ("Average speed".to_owned(), average_speed),
        (lap_figure.label.clone(), lap_figure.detail.clone()),
        ("Fish".to_owned(), totals.fish.to_string()),
        ("Best combo".to_owned(), totals.best_combo.to_string()),
    ];
    if let Some(result) = &totals.workout_result {
        figures.push((
            "Workout".to_owned(),
            pp_view::extras::workout_result_line(result.in_range_fraction, result.average_power_w),
        ));
        if let Some(watts) = result.ramp_test_ftp_w.filter(|watts| watts.is_finite()) {
            figures.push((
                "Estimated FTP".to_owned(),
                format!("{} W", pp_view::format::format_power_w(watts)),
            ));
        }
    }
    if let Some(row) = shell_rows
        .into_iter()
        .find(|row| row.label == "Cardiac drift")
    {
        figures.push((row.label, row.detail));
    }
    for segment in &totals.segments {
        let mark = if segment.record { "record" } else { "" };
        figures.push((
            segment.name.clone(),
            format!("{}  {mark}", pp_view::arcade::segment_clock(segment.time_s)),
        ));
    }
    figures
}

pub(crate) fn workout_plans(settings: &std::path::Path) -> Vec<pp_workout::Workout> {
    let mut workouts = pp_workout::Library::builtin().workouts;
    if let Some(dir) = settings.parent()
        && let Ok(extra) = pp_workout::Library::load_dir(dir.join("workouts"))
    {
        workouts.extend(extra.workouts);
    }
    workouts
}

pub(crate) fn workout_detail(
    plan: &pp_session::WorkoutSummary,
    plans: &[pp_workout::Workout],
    ftp_w: u16,
) -> String {
    let Some(workout) = plans.iter().find(|workout| workout.id == plan.id) else {
        return pp_view::extras::workout_length(plan.duration_s);
    };
    pp_view::extras::workout_metrics(
        workout.duration_s(),
        workout.tss(),
        workout.intensity_factor(),
        workout.estimated_kj(ftp_w),
    )
}

pub(crate) fn theme_display_label(theme: &str) -> String {
    if pp_theme::is_theme_name(theme)
        && let Some(label) = theme_label_from_pack(theme)
    {
        return label;
    }
    capitalize_theme_stem(theme)
}

fn theme_label_from_pack(name: &str) -> Option<String> {
    let path = format!("res://themes/{name}.json");
    let file = FileAccess::open(&path, ModeFlags::READ)?;
    let text = file.get_as_text().to_string();
    crate::theme::parse(&text).ok().map(|theme| theme.label)
}

fn capitalize_theme_stem(stem: &str) -> String {
    stem.split('_')
        .filter(|part| !part.is_empty())
        .map(|part| {
            let mut chars = part.chars();
            match chars.next() {
                None => String::new(),
                Some(first) => first
                    .to_uppercase()
                    .chain(chars.flat_map(char::to_lowercase))
                    .collect(),
            }
        })
        .collect::<Vec<_>>()
        .join(" ")
}

/// Forward thumbnail, flipped along the lap, matching a reversed course profile.
pub(crate) fn mirrored_profile(profile: &[(f32, f32)]) -> Vec<(f32, f32)> {
    let Some(length) = profile.last().map(|point| point.0) else {
        return Vec::new();
    };
    if profile.len() < 2 || length <= f32::EPSILON {
        return profile.to_vec();
    }
    profile
        .iter()
        .map(|(distance, _)| {
            let wrapped = distance.rem_euclid(length);
            let source = (length - wrapped).rem_euclid(length);
            (*distance, profile_elevation(profile, source))
        })
        .collect()
}

pub(crate) fn profile_elevation(profile: &[(f32, f32)], distance: f32) -> f32 {
    let mut elevation = profile[0].1;
    for window in profile.windows(2) {
        if distance <= window[1].0 {
            let width = (window[1].0 - window[0].0).max(0.001);
            let t = ((distance - window[0].0) / width).clamp(0.0, 1.0);
            return window[0].1 + (window[1].1 - window[0].1) * t;
        }
        elevation = window[1].1;
    }
    elevation
}

pub(crate) fn sample_bars(profile: &[pp_session::WorkoutBar]) -> Vec<f32> {
    if profile.is_empty() {
        return Vec::new();
    }
    let total = profile
        .iter()
        .map(|bar| bar.duration_s.max(0.0))
        .sum::<f32>()
        .max(0.001);
    (0..12)
        .map(|index| {
            let at = total * (index as f32 + 0.5) / 12.0;
            let mut cursor = 0.0;
            let mut value = if profile[0].open {
                -1.0
            } else {
                profile[0].start_ftp
            };
            for bar in profile {
                let next = cursor + bar.duration_s.max(0.0);
                value = if bar.open { -1.0 } else { bar.start_ftp };
                if at <= next {
                    break;
                }
                cursor = next;
            }
            value
        })
        .collect()
}

pub(crate) fn progress_page(profile: &pp_session::ProfileView) -> crate::screens::ProgressPage {
    let streak = if profile.streak_days == 1 {
        "1 day streak".to_owned()
    } else {
        format!("{} day streak", profile.streak_days)
    };
    let totals = format!(
        "{} rides    {:.0} km    {:.0} m up\n{}    {} fish    {streak}",
        profile.rides,
        profile.distance_m / 1000.0,
        profile.ascent_m,
        pp_view::format::format_elapsed(profile.time_s),
        profile.fish,
    );
    let badges = profile
        .badges
        .iter()
        .map(|badge| {
            let fraction = if badge.earned || badge.target <= 0.0 {
                1.0
            } else {
                (badge.current / badge.target).clamp(0.0, 1.0) as f32
            };
            let kit = badge
                .kit
                .as_deref()
                .map(|id| format!("Unlocks {} kit", pp_rider::Kit::get(id).name))
                .unwrap_or_default();
            crate::screens::ProgressBadge {
                name: badge.name.clone(),
                description: badge.description.clone(),
                earned: badge.earned,
                fraction,
                kit,
            }
        })
        .collect();
    crate::screens::ProgressPage { totals, badges }
}

pub(crate) fn ride_chrome(play: &pp_session::PlayView, powerups: bool) -> crate::hud::RideChrome {
    let mut chrome = crate::hud::RideChrome::default();
    if let Some(segment) = play
        .active_segment
        .as_ref()
        .filter(|segment| segment.id != "lap")
    {
        let (split, ahead) = pp_view::arcade::split_text(segment.split_s);
        chrome.segment_name.clone_from(&segment.name);
        chrome.segment_time = pp_view::arcade::segment_clock(segment.elapsed_s);
        chrome.segment_split = split;
        chrome.segment_ahead = ahead;
        chrome.segment_fraction = segment.fraction.clamp(0.0, 1.0);
    }
    if let Some(ghost) = &play.ghost
        && ghost.gap_m.abs() <= 300.0
    {
        chrome.ghost = pp_view::arcade::ghost_chip(ghost.gap_m as f32, ghost.gap_s as f32);
    }
    if powerups {
        if let Some(active) = play.powerup_active {
            chrome.power_name =
                pp_view::arcade::powerup_name(&format!("{:?}", active.kind)).to_owned();
            chrome.power_kind = power_code(active.kind);
            chrome.power_active = true;
            chrome.power_fill = if active.duration_s > 0.05 {
                (active.remaining_s / active.duration_s).clamp(0.0, 1.0)
            } else {
                0.0
            };
        } else if let Some(held) = play.powerup_held {
            chrome.power_name = pp_view::arcade::powerup_name(&format!("{held:?}")).to_owned();
            chrome.power_kind = power_code(held);
        }
    }
    if let Some(text) = pp_view::extras::draft_chip(play.draft_saving_pct) {
        chrome.draft = text;
    }
    if let Some(workout) = &play.workout {
        chrome.workout_title =
            pp_view::extras::workout_title(&workout.label, workout.step_index, workout.step_count);
        chrome.workout_target = pp_view::extras::workout_target(workout.target_w);
        chrome.workout_range = match workout.in_range {
            Some(true) => 1,
            Some(false) => 2,
            None => 3,
        };
        chrome.workout_clock = pp_view::extras::workout_clock(workout.step_remaining_s);
        chrome.workout_next =
            pp_view::extras::next_interval(workout.next_label.as_deref(), workout.next_target_w);
        chrome.workout_bias = pp_view::extras::bias_label(workout.bias_percent);
        chrome.workout_erg = play.workout_erg_w.is_some();
        chrome.workout_cue = workout.cue.clone().unwrap_or_default();
        chrome.workout_bars = play
            .workout_profile
            .iter()
            .map(|bar| if bar.open { -1.0 } else { bar.start_ftp })
            .collect();
        let span = workout.total_elapsed_s + workout.total_remaining_s;
        chrome.workout_cursor = if span > 0.05 {
            (workout.total_elapsed_s / span).clamp(0.0, 1.0)
        } else {
            0.0
        };
    }
    chrome
}

pub(crate) fn place_ghost(
    ghost_rider: &mut Option<Gd<Rider>>,
    ghost_distance_m: &mut f64,
    play: &pp_session::PlayView,
    course: &pp_course::Course,
    slot: u8,
    spec: pp_view::lane::LaneSpec,
    dt: f64,
) {
    let Some(view) = play
        .ghost
        .as_ref()
        .filter(|ghost| ghost.gap_m.abs() <= 300.0)
    else {
        if let Some(node) = ghost_rider.as_mut() {
            node.set_visible(false);
        }
        return;
    };
    if *ghost_distance_m <= 0.0 {
        *ghost_distance_m = view.total_distance_m;
    }
    let speed = if dt > 1.0e-3 {
        ((view.total_distance_m - *ghost_distance_m) / dt).abs() as f32
    } else {
        6.0
    };
    *ghost_distance_m = view.total_distance_m;
    // One slot to the rider's left, and always on the pavement. Slot 0 is
    // the left edge, so the ghost steps inboard.
    let paved_last = pp_view::lane::PAVED_SLOTS.saturating_sub(1);
    let ghost_slot = if slot == 0 {
        1.min(paved_last)
    } else {
        slot.saturating_sub(1).min(paved_last)
    };
    let offset = spec.offset_for_slot(ghost_slot);
    let (position, tangent) = pose(course, view.total_distance_m);
    let mut origin = position + crate::road::flat_right(tangent) * offset;
    if course.is_trail() {
        origin.y += crate::road::trail_tyre_lift_m(offset);
    } else {
        let bank = crate::road::smoothed_road_bank_rad(course, view.total_distance_m);
        origin.y += crate::road::road_bank_tyre_dy(offset, bank);
    }
    let ghost_lean = if course.is_trail() {
        0.0
    } else {
        let kappa = course.signed_curvature_at(view.total_distance_m);
        road_corner_lean_rad(kappa, speed.clamp(2.0, 20.0), 0.0)
    };
    let cadence = if speed < 0.8 {
        75.0
    } else {
        (speed * 11.0).clamp(50.0, 110.0)
    };
    if let Some(node) = ghost_rider.as_mut() {
        node.set_visible(true);
        let mut ghost = node.bind_mut();
        ghost.set_ride_state(160.0, 200.0, 0.0, speed.clamp(2.0, 20.0));
        ghost.place(
            origin,
            tangent,
            view.total_distance_m,
            Some(cadence),
            dt,
            ghost_lean,
        );
    }
}

pub(crate) fn parse_time(id: &str) -> pp_atmosphere::TimeOfDay {
    match id {
        "day" => pp_atmosphere::TimeOfDay::Day,
        "dawn" => pp_atmosphere::TimeOfDay::Dawn,
        "sunset" => pp_atmosphere::TimeOfDay::Sunset,
        "night" => pp_atmosphere::TimeOfDay::Night,
        _ => pp_atmosphere::TimeOfDay::Auto,
    }
}

pub(crate) fn parse_weather(id: &str) -> pp_atmosphere::Weather {
    match id {
        "auto" => pp_atmosphere::Weather::Auto,
        "light-clouds" | "light" => pp_atmosphere::Weather::LightClouds,
        "cloudy" | "medium-clouds" | "medium" => pp_atmosphere::Weather::Cloudy,
        "heavy-clouds" | "heavy" | "overcast" => pp_atmosphere::Weather::HeavyClouds,
        "rain" => pp_atmosphere::Weather::Rain,
        "snow" => pp_atmosphere::Weather::Snow,
        "fog" => pp_atmosphere::Weather::Fog,
        _ => pp_atmosphere::Weather::Clear,
    }
}

pub(crate) fn power_code(kind: pp_session::PowerupKind) -> u8 {
    match kind {
        pp_session::PowerupKind::Feather => 1,
        pp_session::PowerupKind::Aero => 2,
        pp_session::PowerupKind::Burst => 3,
    }
}

pub(crate) fn pad_badge(
    on: bool,
    state: Option<&pp_controllers::LinkState>,
) -> crate::hud::PadBadge {
    use pp_controllers::LinkState;
    if !on {
        return crate::hud::PadBadge::Off;
    }
    match state {
        Some(LinkState::Connected(count)) if *count > 0 => {
            crate::hud::PadBadge::Count(u8::try_from(*count).unwrap_or(u8::MAX))
        }
        Some(LinkState::Unavailable | LinkState::Failed(_)) | None => {
            crate::hud::PadBadge::Unavailable
        }
        _ => crate::hud::PadBadge::Scanning,
    }
}

pub(crate) fn combined_pad_badge(
    zwift_on: bool,
    zwift_state: Option<&pp_controllers::LinkState>,
    openbike_on: bool,
    openbike_state: Option<&pp_controllers::LinkState>,
    real: bool,
) -> crate::hud::PadBadge {
    if !zwift_on && !openbike_on {
        return crate::hud::PadBadge::Off;
    }
    if !real {
        return crate::hud::PadBadge::Unavailable;
    }
    let count = radio_count(zwift_on, zwift_state) + radio_count(openbike_on, openbike_state);
    if count > 0 {
        return crate::hud::PadBadge::Count(u8::try_from(count).unwrap_or(u8::MAX));
    }
    let zwift_dead = !zwift_on || radio_unavailable(zwift_state);
    let openbike_dead = !openbike_on || radio_unavailable(openbike_state);
    if zwift_dead && openbike_dead {
        crate::hud::PadBadge::Unavailable
    } else {
        crate::hud::PadBadge::Scanning
    }
}

fn radio_count(on: bool, state: Option<&pp_controllers::LinkState>) -> usize {
    if !on {
        return 0;
    }
    match state {
        Some(pp_controllers::LinkState::Connected(count)) => *count,
        _ => 0,
    }
}

fn radio_unavailable(state: Option<&pp_controllers::LinkState>) -> bool {
    matches!(
        state,
        Some(pp_controllers::LinkState::Unavailable | pp_controllers::LinkState::Failed(_)) | None
    )
}

pub(crate) fn link_word(state: &pp_controllers::LinkState) -> String {
    match state {
        pp_controllers::LinkState::Connected(1) => "1 connected".to_owned(),
        pp_controllers::LinkState::Connected(count) => format!("{count} connected"),
        pp_controllers::LinkState::Unavailable | pp_controllers::LinkState::Failed(_) => {
            "unavailable".to_owned()
        }
        _ => "scanning".to_owned(),
    }
}

pub(crate) fn pad_status(
    zwift_on: bool,
    zwift_state: Option<&pp_controllers::LinkState>,
    openbike_on: bool,
    openbike_state: Option<&pp_controllers::LinkState>,
    real: bool,
    openbike_battery: Option<u8>,
) -> pp_view::menu::ControllerStatus {
    pp_view::menu::ControllerStatus {
        zwift: radio_status(zwift_on, zwift_state, real, None),
        openbike: radio_status(openbike_on, openbike_state, real, openbike_battery),
    }
}

fn radio_status(
    on: bool,
    state: Option<&pp_controllers::LinkState>,
    real: bool,
    battery: Option<u8>,
) -> String {
    if !on {
        return String::new();
    }
    if !real {
        return "unavailable".to_owned();
    }
    let Some(state) = state else {
        return "unavailable".to_owned();
    };
    let mut word = link_word(state);
    if matches!(state, pp_controllers::LinkState::Connected(count) if *count > 0)
        && let Some(percent) = battery
    {
        word.push_str(&format!(" · {percent}%"));
    }
    word
}
pub(crate) fn preview_fish(distance_m: f64) -> Vec<crate::fish::FishSpot> {
    (0..3u8)
        .map(|slot| crate::fish::FishSpot {
            index: u32::from(slot),
            distance_m: distance_m + 18.0 + f64::from(slot) * 14.0,
            slot,
            golden: slot == 2,
        })
        .collect()
}
