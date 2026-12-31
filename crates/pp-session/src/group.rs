//! Bots, the workout runner, and the Strava link.
//!
//! Strava is opened only when a settings directory is known. The default
//! endpoints are the real site, and nothing is requested until the rider
//! connects or a ride is uploaded.

use std::path::Path;

use pp_bots::{BotConfig, Peloton, PlayerInput, sanitize_power_scale};
use pp_course::{Course, CourseMeta};
use pp_strava::{Endpoints, StravaEvent, StravaLink, StravaState, UploadMeta};
use pp_workout::{
    ErgGuide, Library, Workout, WorkoutEvent, WorkoutResult, WorkoutRun, WorkoutView,
    personalize_workout,
};

use crate::coach::PeakPowerCurve;
use crate::course_sel::CourseChoice;
use crate::events::RideEvent;
use crate::play::{WorkoutBar, WorkoutSummary};

/// What the trainer should do with ERG this frame.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum ErgSend {
    /// Keep the previous mode.
    Keep,
    /// Send this target and do not send grade.
    Hold(u16),
    /// Stop ERG and send grade again.
    Release,
}

pub(crate) struct Group {
    peloton: Option<Peloton>,
    peloton_count: u8,
    peloton_all_riders: bool,
    peloton_seed: u64,
    peloton_len: f64,
    peloton_power_scale: f32,
    workout_id: Option<String>,
    workout_name: Option<String>,
    profile: Vec<WorkoutBar>,
    run: Option<WorkoutRun>,
    erg: ErgGuide,
    erg_hold: bool,
    erg_w: Option<u16>,
    result: Option<WorkoutResult>,
    strava: Option<StravaLink>,
    endpoints: Endpoints,
    uploaded: bool,
}

impl Group {
    pub(crate) fn new() -> Self {
        Self {
            peloton: None,
            peloton_count: u8::MAX,
            peloton_all_riders: false,
            peloton_seed: 0,
            peloton_len: -1.0,
            peloton_power_scale: f32::NAN,
            workout_id: None,
            workout_name: None,
            profile: Vec::new(),
            run: None,
            erg: ErgGuide::default(),
            erg_hold: false,
            erg_w: None,
            result: None,
            strava: None,
            endpoints: Endpoints::strava(),
            uploaded: false,
        }
    }

    pub(crate) fn on_ride_start(
        &mut self,
        course: &Course,
        choice: &CourseChoice,
        bots: BotConfig,
        ftp_w: u16,
        peaks: &PeakPowerCurve,
        dir: Option<&Path>,
    ) {
        self.peloton_count = u8::MAX;
        self.sync_count(course, choice, bots);
        self.restart_run(ftp_w, peaks, &load_workouts(dir));
    }

    pub(crate) fn on_ride_start_endless(
        &mut self,
        ftp_w: u16,
        peaks: &PeakPowerCurve,
        dir: Option<&Path>,
    ) {
        self.peloton_count = 0;
        self.peloton = None;
        self.restart_run(ftp_w, peaks, &load_workouts(dir));
    }

    pub(crate) fn sync_count(&mut self, course: &Course, choice: &CourseChoice, bots: BotConfig) {
        let count = if !course.bots() {
            0
        } else {
            bots.count.min(24)
        };
        let seed = seed_of(choice, course.meta());
        let len = course.length_m();
        let scale = sanitize_power_scale(bots.power_scale);
        let layout_same = self.peloton_count == count
            && self.peloton_all_riders == bots.all_riders
            && self.peloton_seed == seed
            && (self.peloton_len - len).abs() < 1.0e-3;
        if layout_same {
            if power_scales_match(self.peloton_power_scale, scale) {
                return;
            }
            if let Some(peloton) = &mut self.peloton {
                peloton.set_power_scale(scale);
            }
            self.peloton_power_scale = scale;
            return;
        }
        self.rebuild_peloton(
            course,
            seed,
            BotConfig {
                count,
                all_riders: bots.all_riders,
                power_scale: scale,
            },
        );
    }

    pub(crate) fn draft_factor(&self, player: &PlayerInput) -> f32 {
        self.peloton
            .as_ref()
            .map(|peloton| peloton.draft_factor(player))
            .unwrap_or(1.0)
    }

    pub(crate) fn tick_bots(&mut self, dt_s: f32, player: &PlayerInput) {
        if let Some(peloton) = &mut self.peloton {
            let _ = peloton.tick(dt_s, player);
        }
    }

    pub(crate) fn bots(&self) -> Vec<pp_bots::BotState> {
        self.peloton
            .as_ref()
            .map(|peloton| peloton.riders().to_vec())
            .unwrap_or_default()
    }

    pub(crate) fn workouts(dir: Option<&Path>) -> Vec<WorkoutSummary> {
        load_workouts(dir)
            .iter()
            .map(|workout| WorkoutSummary {
                id: workout.id.clone(),
                name: workout.name.clone(),
                description: workout.description.clone(),
                duration_s: workout.duration_s(),
                ramp_test: workout.ramp_test,
                profile: bars(workout),
            })
            .collect()
    }

    pub(crate) fn selected_workout_id(&self) -> Option<&str> {
        self.workout_id.as_deref()
    }

    pub(crate) fn select(
        &mut self,
        id: Option<&str>,
        dir: Option<&Path>,
        ftp_w: u16,
        peaks: &PeakPowerCurve,
    ) {
        let Some(id) = id else {
            self.clear_workout();
            return;
        };
        let workouts = load_workouts(dir);
        let Some(workout) = workouts.into_iter().find(|workout| workout.id == id) else {
            return;
        };
        self.workout_id = Some(workout.id.clone());
        self.start_run(&workout, ftp_w, peaks);
    }

    pub(crate) fn set_bias(&mut self, percent: i8) {
        if let Some(run) = &mut self.run {
            run.set_bias(percent);
        }
    }

    pub(crate) fn skip(&mut self) -> (Vec<RideEvent>, ErgSend) {
        if let Some(run) = &mut self.run {
            run.skip_step();
        }
        self.tick_workout(0.0, 0.0, None)
    }

    pub(crate) fn tick_workout(
        &mut self,
        dt_s: f32,
        power_w: f32,
        cadence_rpm: Option<f32>,
    ) -> (Vec<RideEvent>, ErgSend) {
        let packed = {
            let Some(run) = &mut self.run else {
                return (Vec::new(), ErgSend::Keep);
            };
            let raw = run.tick(dt_s, power_w, cadence_rpm);
            let mut events = Vec::new();
            let mut finished = None;
            for event in raw {
                match event {
                    WorkoutEvent::StepStarted {
                        label, target_w, ..
                    } => {
                        events.push(RideEvent::WorkoutStepStarted { label, target_w });
                    }
                    WorkoutEvent::StepEndingSoon { seconds } => {
                        events.push(RideEvent::WorkoutStepEndingSoon { seconds });
                    }
                    WorkoutEvent::Cue { text } => events.push(RideEvent::WorkoutCue { text }),
                    WorkoutEvent::Finished => {
                        let result = run.result();
                        let ramp_test_ftp_w = rounded_ftp(result.ramp_test_ftp_w);
                        finished = Some(result);
                        events.push(RideEvent::WorkoutFinished { ramp_test_ftp_w });
                    }
                }
            }
            (events, run.target_w(), finished)
        };
        let (events, target, finished) = packed;
        if let Some(result) = finished {
            self.result = Some(result);
        }
        let pedaling = match cadence_rpm {
            Some(rpm) => rpm >= 5.0,
            None => power_w >= 15.0,
        };
        let command = self.erg.update(dt_s, target, pedaling);
        let send = if command.send {
            match command.watts {
                Some(watts) => ErgSend::Hold(watts),
                None => ErgSend::Release,
            }
        } else {
            ErgSend::Keep
        };
        (events, send)
    }

    pub(crate) fn note_erg(&mut self, sent: Option<u16>) {
        match sent {
            Some(watts) => {
                self.erg_hold = true;
                self.erg_w = Some(watts);
            }
            None => {
                self.erg_hold = false;
                self.erg_w = None;
            }
        }
    }

    pub(crate) fn holding_erg(&self) -> bool {
        self.erg_hold
    }

    pub(crate) fn workout_view(&self) -> Option<WorkoutView> {
        self.run.as_ref().map(WorkoutRun::view)
    }

    pub(crate) fn workout_name(&self) -> Option<&str> {
        self.workout_name.as_deref()
    }

    pub(crate) fn workout_profile(&self) -> Vec<WorkoutBar> {
        self.profile.clone()
    }

    pub(crate) fn erg_w(&self) -> Option<u16> {
        self.erg_w
    }

    pub(crate) fn workout_result(&self) -> Option<WorkoutResult> {
        self.result.clone()
    }

    pub(crate) fn set_endpoints(&mut self, endpoints: Endpoints) {
        self.endpoints = endpoints;
        self.strava = None;
    }

    pub(crate) fn ensure_strava(&mut self, dir: &Path) {
        if self.strava.is_none() {
            self.open_strava(dir);
        }
    }

    pub(crate) fn strava_state(&self) -> StravaState {
        self.strava
            .as_ref()
            .map(StravaLink::state)
            .unwrap_or(StravaState::NoKeys)
    }

    pub(crate) fn begin_strava_connect(&mut self) -> Option<String> {
        self.strava.as_ref().and_then(StravaLink::begin_connect)
    }

    pub(crate) fn cancel_strava_connect(&mut self) {
        if let Some(link) = &self.strava {
            link.cancel_connect();
        }
    }

    pub(crate) fn disconnect_strava(&mut self) {
        if let Some(link) = &self.strava {
            link.disconnect();
        }
    }

    pub(crate) fn drain_strava(&mut self) -> Vec<RideEvent> {
        let Some(link) = &self.strava else {
            return Vec::new();
        };
        let mut events = Vec::new();
        for event in link.drain_events() {
            match event {
                StravaEvent::Connected { athlete } => {
                    events.push(RideEvent::StravaConnected { athlete });
                }
                StravaEvent::ConnectFailed { reason } => {
                    events.push(RideEvent::StravaConnectFailed { reason });
                }
                StravaEvent::UploadStarted { .. } => events.push(RideEvent::StravaUploadStarted),
                StravaEvent::Uploaded {
                    activity_id, url, ..
                } => {
                    self.uploaded = true;
                    events.push(RideEvent::StravaUploaded { activity_id, url });
                }
                StravaEvent::UploadFailed {
                    reason, duplicate, ..
                } => {
                    events.push(RideEvent::StravaUploadFailed { reason, duplicate });
                }
                StravaEvent::KeysSaved | StravaEvent::Disconnected => {}
            }
        }
        events
    }

    pub(crate) fn maybe_auto_upload(&self, path: &Path, enabled: bool, course_name: &str) {
        if !enabled {
            return;
        }
        self.upload_file(path, course_name, true);
    }

    pub(crate) fn upload_file(&self, path: &Path, course_name: &str, require_connected: bool) {
        let Some(link) = &self.strava else {
            return;
        };
        if require_connected && !matches!(link.state(), StravaState::Connected { .. }) {
            return;
        }
        if link.was_uploaded(path) {
            return;
        }
        link.upload(
            path.to_path_buf(),
            UploadMeta {
                name: format!("{course_name} — Penguin Pass"),
                description: format!(
                    "Ridden in Penguin Pass on {course_name}.\nhttps://shotah.github.io/penguin_pass/"
                ),
            },
        );
    }

    pub(crate) fn strava_uploaded(&self) -> bool {
        self.uploaded
    }

    /// Clear the per-process upload latch for the ride summary and menu.
    ///
    /// Per-file `was_uploaded` in `strava.toml` is unchanged.
    pub(crate) fn clear_uploaded(&mut self) {
        self.uploaded = false;
    }

    fn rebuild_peloton(&mut self, course: &Course, seed: u64, bots: BotConfig) {
        let scale = sanitize_power_scale(bots.power_scale);
        self.peloton_count = bots.count.min(24);
        self.peloton_all_riders = bots.all_riders;
        self.peloton_seed = seed;
        self.peloton_len = course.length_m();
        self.peloton_power_scale = scale;
        self.peloton = if bots.count == 0 {
            None
        } else {
            Some(Peloton::new(
                course,
                seed,
                BotConfig {
                    power_scale: scale,
                    ..bots
                },
            ))
        };
    }

    fn restart_run(&mut self, ftp_w: u16, peaks: &PeakPowerCurve, workouts: &[Workout]) {
        let Some(id) = self.workout_id.clone() else {
            self.run = None;
            self.workout_name = None;
            self.erg = ErgGuide::default();
            self.erg_hold = false;
            self.erg_w = None;
            self.result = None;
            return;
        };
        let Some(workout) = workouts.iter().find(|workout| workout.id == id) else {
            self.clear_workout();
            return;
        };
        self.start_run(workout, ftp_w, peaks);
    }

    fn clear_workout(&mut self) {
        self.workout_id = None;
        self.workout_name = None;
        self.profile.clear();
        self.run = None;
        self.erg = ErgGuide::default();
        self.erg_hold = false;
        self.erg_w = None;
        self.result = None;
    }

    fn start_run(&mut self, workout: &Workout, ftp_w: u16, peaks: &PeakPowerCurve) {
        let personalized = personalize_workout(
            workout,
            f32::from(ftp_w),
            peaks.peak_5s_w.map(f32::from),
            peaks.peak_1m_w.map(f32::from),
            peaks.peak_5m_w.map(f32::from),
        );
        self.workout_name = Some(workout.name.clone());
        self.profile = bars(&personalized);
        self.run = Some(WorkoutRun::new(&personalized, f32::from(ftp_w)));
        self.erg = ErgGuide::default();
        self.erg_hold = false;
        self.erg_w = None;
        self.result = None;
    }

    fn open_strava(&mut self, dir: &Path) {
        self.strava = Some(StravaLink::open(
            dir.join("strava.toml"),
            self.endpoints.clone(),
        ));
    }
}

fn power_scales_match(stored: f32, scale: f32) -> bool {
    stored.is_finite() && (stored - scale).abs() < f32::EPSILON * 8.0_f32.max(scale.abs())
}

fn load_workouts(dir: Option<&Path>) -> Vec<Workout> {
    let mut workouts = Library::builtin().workouts;
    if let Some(dir) = dir
        && let Ok(extra) = Library::load_dir(dir.join("workouts"))
    {
        workouts.extend(extra.workouts);
    }
    workouts
}

fn bars(workout: &Workout) -> Vec<WorkoutBar> {
    workout
        .profile()
        .into_iter()
        .map(|bar| WorkoutBar {
            duration_s: bar.duration_s,
            start_ftp: bar.start_power.unwrap_or(0.0),
            end_ftp: bar.end_power.unwrap_or(0.0),
            open: bar.open,
        })
        .collect()
}

pub(crate) fn saving_pct(factor: f32) -> u8 {
    if !factor.is_finite() {
        return 0;
    }
    let pct = ((1.0 - factor) * 100.0).round();
    if pct <= 0.0 {
        0
    } else if pct >= 40.0 {
        40
    } else {
        pct as u8
    }
}

fn rounded_ftp(watts: Option<f32>) -> Option<u16> {
    let watts = watts.filter(|watts| watts.is_finite() && *watts >= 0.0)?;
    let rounded = watts.round();
    if rounded >= f32::from(u16::MAX) {
        Some(u16::MAX)
    } else {
        Some(rounded as u16)
    }
}

fn seed_of(choice: &CourseChoice, meta: &CourseMeta) -> u64 {
    if let Some(seed) = choice.layout_seed_for(meta) {
        return seed;
    }
    match choice {
        CourseChoice::Generated { seed, .. }
        | CourseChoice::Trail { seed, .. }
        | CourseChoice::Endless { seed } => *seed,
        _ => 0,
    }
}

#[cfg(test)]
#[path = "group_strava_tests.rs"]
mod strava_uploaded_flag;

#[cfg(test)]
#[path = "group_tests.rs"]
mod tests;
