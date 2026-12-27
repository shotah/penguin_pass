//! Segments, the ghost, fish, powerups, and the badge profile.
//!
//! `pp-segments` has no assisted flag on an effort. A segment or a first lap
//! ridden while a powerup effect was active is still timed for the HUD, and it
//! is not stored as a best or as the ghost.

use std::collections::HashSet;
use std::path::PathBuf;
use std::sync::mpsc;
use std::time::{SystemTime, UNIX_EPOCH};

use pp_arcade::{
    AwardReason, Badge, FishField, FishRun, LocalDate, PhysicsModifiers, PowerupEvent, PowerupKind,
    PowerupSlot, Profile, RideOutcome,
};
use pp_core::Telemetry;
use pp_course::{Course, CourseMeta};
use pp_segments::{
    GhostRecorder, GhostTrace, Records, Segment, SegmentEvent, SegmentKind, SegmentTimer, detect,
};

use crate::course_sel::CourseChoice;
use crate::events::RideEvent;
use crate::stats::SegmentResult;

/// Fish drawn when they are at most this far ahead of the rider, in meters.
const FISH_AHEAD_M: f64 = 150.0;

/// How many paved lane slots the fish field uses on a road course.
const FISH_SLOTS: u8 = 8;

/// One lap of segments, for the banners.
#[derive(Debug, Clone, PartialEq)]
pub struct SegmentInfo {
    /// Stable id.
    pub id: String,
    /// Banner name.
    pub name: String,
    /// Climb, sprint, or the whole lap.
    pub kind: SegmentKind,
    /// Start line, in meters along the lap.
    pub start_m: f64,
    /// Finish line, in meters along the lap. A sprint may wrap past the start.
    pub end_m: f64,
    /// Optional climb category label (for example `"HC"`, `"Cat 1"`).
    pub category: Option<String>,
    /// Stored best, in seconds. `None` when the rider has no best yet.
    pub best_s: Option<f64>,
}

/// The segment the rider is in.
#[derive(Debug, Clone, PartialEq)]
pub struct ActiveSegment {
    /// Stable id.
    pub id: String,
    /// Banner name.
    pub name: String,
    /// Seconds since the start line.
    pub elapsed_s: f64,
    /// `0.0` at the start line and `1.0` at the finish.
    pub fraction: f32,
    /// Seconds ahead of the stored best. Positive means this attempt is ahead.
    pub split_s: Option<f64>,
}

/// The stored ghost, on the same distance scale as the ride.
///
/// `gap_m` and `gap_s` are positive when the rider is ahead of the ghost.
#[derive(Debug, Clone, PartialEq)]
pub struct GhostView {
    /// Ghost distance from the start of the ride, in meters.
    pub total_distance_m: f64,
    /// Rider distance minus the ghost's distance, in meters.
    pub gap_m: f64,
    /// Seconds the rider is ahead of the ghost.
    pub gap_s: f64,
}

/// A fish still ahead of the rider.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct FishView {
    /// Index into this course's fish. The same fish has the same index every lap.
    pub index: u32,
    /// Distance from the start of the ride to the fish, in meters.
    pub total_distance_m: f64,
    /// Lane slot, `0..=4`.
    pub slot: u8,
    /// The fish is golden.
    pub golden: bool,
}

/// A powerup that is currently running.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ActivePowerup {
    /// Which effect.
    pub kind: PowerupKind,
    /// Seconds left.
    pub remaining_s: f32,
    /// Seconds the effect runs in total.
    pub duration_s: f32,
}

/// What the game draws each frame.
#[derive(Debug, Clone, PartialEq)]
pub struct PlayView {
    /// One lap's segments, for the banners.
    pub segments: Vec<SegmentInfo>,
    /// The open climb or sprint, or the lap when that is the only one open.
    pub active_segment: Option<ActiveSegment>,
    /// The stored ghost. `None` when ghost display is off or no ghost is stored.
    pub ghost: Option<GhostView>,
    /// Fish within about 150 m ahead.
    pub fish_ahead: Vec<FishView>,
    /// Fish collected on this ride.
    pub fish_count: u32,
    /// Golden fish collected on this ride.
    pub golden_count: u32,
    /// Consecutive collects since the last miss.
    pub combo: u32,
    /// The powerup waiting to be used.
    pub powerup_held: Option<PowerupKind>,
    /// The powerup that is running.
    pub powerup_active: Option<ActivePowerup>,
    /// Bots on the road. Empty when bots are off.
    pub bots: Vec<pp_bots::BotState>,
    /// Drag saved by drafting, from 0 to 40.
    pub draft_saving_pct: u8,
    /// The workout step on screen. `None` on a free ride.
    pub workout: Option<pp_workout::WorkoutView>,
    /// Bars for the workout graph. Empty on a free ride.
    pub workout_profile: Vec<WorkoutBar>,
    /// Last ERG target sent to the trainer, while ERG is holding one.
    pub workout_erg_w: Option<u16>,
}

/// Built-in Ramp test workout id. The FTP test entry selects this plan.
pub const FTP_TEST_WORKOUT_ID: &str = "ramp-test";

/// Built-in Tuning Loop route id. The FTP test entry loads this course.
pub const FTP_TEST_ROUTE_ID: &str = "tuning_loop";

/// True when the next ride is the paired FTP test: Ramp test on Tuning Loop.
#[must_use]
pub fn ftp_test_selected(workout_id: Option<&str>, route_id: Option<&str>) -> bool {
    workout_id == Some(FTP_TEST_WORKOUT_ID) && route_id == Some(FTP_TEST_ROUTE_ID)
}

/// One workout in the picker.
#[derive(Debug, Clone, PartialEq)]
pub struct WorkoutSummary {
    /// Stable id.
    pub id: String,
    /// Name shown in the list.
    pub name: String,
    /// One or two sentences.
    pub description: String,
    /// Planned length, in seconds.
    pub duration_s: f32,
    /// The plan is the ramp test.
    pub ramp_test: bool,
    /// Flattened bars for the preview graph.
    pub profile: Vec<WorkoutBar>,
}

/// One bar of a workout graph.
#[derive(Debug, Clone, PartialEq)]
pub struct WorkoutBar {
    /// Width of the bar, in seconds.
    pub duration_s: f32,
    /// Fraction of FTP at the left edge.
    pub start_ftp: f32,
    /// Fraction of FTP at the right edge.
    pub end_ftp: f32,
    /// Free ride or max effort. The trainer does not hold a target.
    pub open: bool,
}

/// One badge on the profile screen.
#[derive(Debug, Clone, PartialEq)]
pub struct BadgeView {
    /// Stable id.
    pub id: String,
    /// Short name.
    pub name: String,
    /// One line.
    pub description: String,
    /// The rider has earned it.
    pub earned: bool,
    /// Progress toward the badge, in the badge's own unit.
    pub current: f64,
    /// The value that earns the badge.
    pub target: f64,
    /// Kit unlocked when the badge is earned.
    pub kit: Option<String>,
}

/// Lifetime totals, arcade stats, badges, and remembered courses.
#[derive(Debug, Clone, PartialEq)]
pub struct ProfileView {
    /// Finished rides of at least a minute.
    pub rides: u32,
    /// Total distance of counted rides, in meters.
    pub distance_m: f64,
    /// Total ascent of counted rides, in meters.
    pub ascent_m: f64,
    /// Total time of counted rides, in seconds.
    pub time_s: f64,
    /// Fish collected on counted rides.
    pub fish: u64,
    /// Golden fish collected on counted rides.
    pub golden_fish: u64,
    /// Best fish combo on any counted ride.
    pub best_combo: u32,
    /// Counted rides that stored a clean segment best.
    pub segment_records: u32,
    /// Course ids remembered from counted rides.
    pub courses: Vec<String>,
    /// Consecutive local days with a ride of at least ten minutes.
    pub streak_days: u32,
    /// Every badge, earned or not.
    pub badges: Vec<BadgeView>,
    /// Kits unlocked by earned badges.
    pub unlocked_kits: Vec<String>,
}

struct CourseRun {
    key: String,
    badge_id: String,
    length_m: f64,
    penguin: bool,
    segments: Vec<Segment>,
    timer: SegmentTimer,
    ghost: GhostRecorder,
    stored: Option<GhostTrace>,
    fish: FishRun,
    power: PowerupSlot,
    prev_distance_m: f64,
    tainted: HashSet<String>,
    ghost_dirty: bool,
    results: Vec<SegmentResult>,
    record_fell: bool,
    opening: Vec<SegmentEvent>,
    /// The next climb or sprint finish should ask for a screenshot when `true`.
    capture_pending: bool,
}

type RecordsSaverHandle = (
    mpsc::Sender<(PathBuf, Records)>,
    std::thread::JoinHandle<()>,
);

struct RecordsSaver {
    inner: Option<RecordsSaverHandle>,
}

impl RecordsSaver {
    fn new() -> Self {
        Self { inner: None }
    }

    fn spawn_worker(&mut self) -> &mpsc::Sender<(PathBuf, Records)> {
        if self.inner.is_none() {
            let (tx, rx) = mpsc::channel::<(PathBuf, Records)>();
            let handle = std::thread::Builder::new()
                .name("pp-records-saver".into())
                .spawn(move || {
                    while let Ok((mut path, mut records)) = rx.recv() {
                        while let Ok((p, r)) = rx.try_recv() {
                            path = p;
                            records = r;
                        }
                        if let Err(err) = records.save(&path) {
                            eprintln!("pp-session: records not saved: {err}");
                        }
                    }
                })
                .expect("spawn pp-records-saver");
            self.inner = Some((tx, handle));
        }
        &self.inner.as_ref().expect("worker just spawned").0
    }

    fn enqueue(&mut self, path: PathBuf, records: Records) {
        if self
            .inner
            .as_ref()
            .is_some_and(|(tx, _)| tx.send((path.clone(), records.clone())).is_ok())
        {
            return;
        }
        if let Some((tx, handle)) = self.inner.take() {
            drop(tx);
            let _ = handle.join();
        }
        let _ = self.spawn_worker().send((path, records));
    }

    fn flush(&mut self) {
        if let Some((tx, handle)) = self.inner.take() {
            drop(tx);
            let _ = handle.join();
        }
    }
}

pub(crate) struct Play {
    records: Records,
    profile: Profile,
    dir: Option<PathBuf>,
    lane: f32,
    closed: bool,
    assisted: bool,
    store_progress: bool,
    run: Option<CourseRun>,
    records_saver: RecordsSaver,
}

impl Drop for Play {
    fn drop(&mut self) {
        self.records_saver.flush();
    }
}

impl Play {
    pub(crate) fn new() -> Self {
        Self {
            records: Records::default(),
            profile: Profile::default(),
            dir: None,
            lane: 6.0,
            closed: false,
            assisted: false,
            store_progress: true,
            run: None,
            records_saver: RecordsSaver::new(),
        }
    }

    pub(crate) fn set_store_progress(&mut self, store: bool) {
        self.store_progress = store;
    }

    pub(crate) fn has_dir(&self) -> bool {
        self.dir.is_some()
    }

    pub(crate) fn attach(
        &mut self,
        dir: PathBuf,
        course: &Course,
        choice: &CourseChoice,
        arcade: bool,
    ) {
        if self.dir.as_ref() == Some(&dir) {
            return;
        }
        self.records = Records::load(dir.join("records.toml"));
        self.profile = Profile::load(dir.join("arcade.toml"));
        self.dir = Some(dir);
        if self.run.is_some() {
            self.open(course, choice, arcade, course.is_reversed());
        }
    }

    pub(crate) fn attach_endless(&mut self, dir: PathBuf, _choice: &CourseChoice, _arcade: bool) {
        if self.dir.as_ref() == Some(&dir) {
            return;
        }
        self.records = Records::load(dir.join("records.toml"));
        self.profile = Profile::load(dir.join("arcade.toml"));
        self.dir = Some(dir);
        self.run = None;
    }

    pub(crate) fn open_endless(&mut self, _choice: &CourseChoice, _arcade: bool) {
        self.closed = false;
        self.assisted = false;
        self.run = None;
    }

    pub(crate) fn open(
        &mut self,
        course: &Course,
        choice: &CourseChoice,
        arcade: bool,
        reversed: bool,
    ) {
        self.closed = false;
        self.assisted = false;
        let length_m = course.length_m();
        let meta = course.meta();
        let key = records_key(choice, meta, reversed);
        let segments = detect(course);
        let efforts = self.records.efforts(&key, length_m);
        let stored = self.records.ghost(&key, length_m);
        let mut timer = SegmentTimer::new(segments.clone(), &efforts);
        let mut ghost = GhostRecorder::new(length_m, stored.clone());
        let opening = timer.tick(0.0, 0.0);
        let _ = ghost.tick(0.0, 0.0);
        let seed = layout_seed(choice, meta);
        let slots = if !arcade {
            0
        } else if course.is_trail() {
            3
        } else {
            FISH_SLOTS
        };
        let field = FishField::generate(
            length_m,
            |distance| course.grade_pct_at(distance),
            seed,
            slots,
        );
        self.run = Some(CourseRun {
            key,
            badge_id: badge_course(choice, meta),
            length_m,
            penguin: choice.route_id() == Some("penguin_pass"),
            segments,
            timer,
            ghost,
            stored,
            fish: FishRun::new(&field),
            power: PowerupSlot::new(seed),
            prev_distance_m: 0.0,
            tainted: HashSet::new(),
            ghost_dirty: false,
            results: Vec::new(),
            record_fell: false,
            opening,
            capture_pending: true,
        });
    }

    pub(crate) fn set_lane(&mut self, slot: f32) {
        if slot.is_finite() {
            self.lane = slot.clamp(0.0, 7.0);
        }
    }

    pub(crate) fn lane(&self) -> f32 {
        self.lane
    }

    pub(crate) fn modifiers(&self) -> PhysicsModifiers {
        self.run
            .as_ref()
            .map(|run| run.power.modifiers())
            .unwrap_or(PhysicsModifiers::IDENTITY)
    }

    pub(crate) fn set_assisted(&mut self, assisted: bool) {
        self.assisted = assisted;
        if assisted && let Some(run) = &mut self.run {
            run.ghost_dirty = true;
        }
    }

    pub(crate) fn activate(&mut self) -> Option<PowerupKind> {
        let run = self.run.as_mut()?;
        match run.power.activate() {
            Some(PowerupEvent::Activated { kind }) => Some(kind),
            _ => None,
        }
    }

    pub(crate) fn after_step(
        &mut self,
        frame: &Telemetry,
        dt: f64,
        arcade: bool,
    ) -> Vec<RideEvent> {
        if self.closed || self.run.is_none() {
            return Vec::new();
        }
        let assisted = self.assisted;
        self.assisted = false;
        let mut events = Vec::new();
        self.expire_powerup(dt, arcade, &mut events);
        if arcade {
            self.tick_fish(frame, &mut events);
        }
        self.tick_segments(frame, assisted, arcade, &mut events);
        self.tick_ghost(frame, &mut events);
        if let Some(run) = &mut self.run {
            run.prev_distance_m = frame.distance_m;
        }
        events
    }

    pub(crate) fn finish(
        &mut self,
        frame: &Telemetry,
        ascent_m: f32,
        offset_s: i32,
    ) -> Vec<RideEvent> {
        if self.closed {
            return Vec::new();
        }
        self.closed = true;
        if !self.store_progress {
            return Vec::new();
        }
        self.write_records_sync();
        let outcome = self.outcome(frame, ascent_m);
        let earned = self.profile.apply_ride(&outcome, local_date(offset_s));
        self.write_profile();
        earned
            .into_iter()
            .filter_map(|id| {
                let badge = Badge::get(id.as_str())?;
                Some(RideEvent::BadgeEarned {
                    name: badge.name.to_owned(),
                    kit: badge.kit.map(str::to_owned),
                })
            })
            .collect()
    }

    pub(crate) fn view(&self, arcade: bool, ghost: bool, frame: &Telemetry) -> PlayView {
        let Some(run) = &self.run else {
            return empty_view();
        };
        let efforts = run.timer.efforts();
        let segments = run
            .segments
            .iter()
            .map(|segment| SegmentInfo {
                id: segment.id.clone(),
                name: segment.name.clone(),
                kind: segment.kind,
                start_m: segment.start_m,
                end_m: segment.end_m,
                category: segment.category.clone(),
                best_s: efforts
                    .iter()
                    .find(|effort| effort.segment_id == segment.id)
                    .map(|effort| effort.time_s),
            })
            .collect();
        PlayView {
            segments,
            active_segment: active_segment(run),
            ghost: if ghost { ghost_view(run, frame) } else { None },
            fish_ahead: if arcade {
                fish_ahead(run, frame.distance_m)
            } else {
                Vec::new()
            },
            fish_count: if arcade { run.fish.count() } else { 0 },
            golden_count: if arcade { run.fish.golden_count() } else { 0 },
            combo: if arcade { run.fish.combo() } else { 0 },
            powerup_held: if arcade { run.power.held() } else { None },
            powerup_active: if arcade { active_powerup(run) } else { None },
            bots: Vec::new(),
            draft_saving_pct: 0,
            workout: None,
            workout_profile: Vec::new(),
            workout_erg_w: None,
        }
    }

    pub(crate) fn profile_view(&self) -> ProfileView {
        let badges = Badge::catalog()
            .iter()
            .map(|badge| {
                let (current, target) = self.profile.progress(badge);
                BadgeView {
                    id: badge.id.to_owned(),
                    name: badge.name.to_owned(),
                    description: badge.description.to_owned(),
                    earned: self.profile.has_badge(badge.id),
                    current,
                    target,
                    kit: badge.kit.map(str::to_owned),
                }
            })
            .collect();
        ProfileView {
            rides: self.profile.rides(),
            distance_m: self.profile.distance_m(),
            ascent_m: self.profile.ascent_m(),
            time_s: self.profile.time_s(),
            fish: self.profile.fish(),
            golden_fish: self.profile.golden_fish(),
            best_combo: self.profile.best_combo(),
            segment_records: self.profile.segment_records(),
            courses: self.profile.courses().to_vec(),
            streak_days: self.profile.streak_days(),
            badges,
            unlocked_kits: self.profile.kits().into_iter().map(str::to_owned).collect(),
        }
    }

    /// Every course in the loaded records file, for metrics and progress screens.
    #[must_use]
    pub(crate) fn stored_records(&self) -> Vec<pp_segments::StoredCourse> {
        self.records.stored()
    }

    pub(crate) fn summary_bits(&self) -> (u32, u32, Vec<SegmentResult>) {
        let Some(run) = &self.run else {
            return (0, 0, Vec::new());
        };
        (run.fish.count(), run.fish.best_combo(), run.results.clone())
    }

    fn expire_powerup(&mut self, dt: f64, arcade: bool, events: &mut Vec<RideEvent>) {
        if !arcade {
            return;
        }
        let Some(run) = &mut self.run else {
            return;
        };
        let dt_s = if dt.is_finite() && dt > 0.0 {
            dt as f32
        } else {
            0.0
        };
        if let Some(PowerupEvent::Expired { kind }) = run.power.tick(dt_s) {
            events.push(RideEvent::PowerupExpired { kind });
        }
    }

    fn tick_fish(&mut self, frame: &Telemetry, events: &mut Vec<RideEvent>) {
        let grade = frame.grade_pct;
        let Some(happened) = self.run.as_mut().map(|run| {
            run.fish
                .tick(run.prev_distance_m, frame.distance_m, self.lane)
        }) else {
            return;
        };
        for event in happened {
            match event {
                pp_arcade::FishEvent::Collected { golden, combo, .. } => {
                    events.push(RideEvent::FishCollected { golden, combo });
                    if golden {
                        self.award(AwardReason::GoldenFish, grade, events);
                    }
                    if combo > 0 && combo % 10 == 0 {
                        self.award(AwardReason::Combo, grade, events);
                    }
                }
                pp_arcade::FishEvent::Missed { .. } => events.push(RideEvent::FishMissed),
            }
        }
    }

    fn tick_segments(
        &mut self,
        frame: &Telemetry,
        assisted: bool,
        arcade: bool,
        events: &mut Vec<RideEvent>,
    ) {
        let Some(run) = &mut self.run else {
            return;
        };
        let mut raw = std::mem::take(&mut run.opening);
        raw.extend(run.timer.tick(frame.elapsed_s, frame.distance_m));
        if assisted {
            for event in &raw {
                if let SegmentEvent::Finished { segment_id, .. } = event {
                    run.tainted.insert(segment_id.clone());
                }
            }
            for progress in run.timer.in_progress() {
                run.tainted.insert(progress.segment_id.clone());
            }
        }
        let grade = frame.grade_pct;
        let mut awards = Vec::new();
        let mut save_now = false;
        for event in raw {
            match event {
                SegmentEvent::Entered { segment_id } => {
                    events.push(RideEvent::SegmentEntered {
                        name: segment_name(run, &segment_id),
                    });
                }
                SegmentEvent::Finished {
                    segment_id,
                    time_s,
                    previous_best_s,
                    record,
                } => {
                    let stored =
                        record && !run.tainted.contains(&segment_id) && self.store_progress;
                    if stored {
                        run.record_fell = true;
                        save_now = true;
                    }
                    let name = segment_name(run, &segment_id);
                    let kind = segment_kind(run, &segment_id);
                    let capture = match kind {
                        Some(SegmentKind::Climb | SegmentKind::Sprint) => {
                            let shot = run.capture_pending;
                            run.capture_pending = !run.capture_pending;
                            shot
                        }
                        _ => false,
                    };
                    run.results.push(SegmentResult {
                        name: name.clone(),
                        time_s,
                        record: stored,
                    });
                    events.push(RideEvent::SegmentFinished {
                        name,
                        time_s,
                        previous_best_s,
                        record: stored,
                        capture,
                    });
                    match kind {
                        Some(SegmentKind::Climb | SegmentKind::Sprint) => {
                            awards.push(AwardReason::Segment);
                        }
                        Some(SegmentKind::Lap) => awards.push(AwardReason::Lap),
                        None => {}
                    }
                }
            }
        }
        if arcade {
            for reason in awards {
                self.award(reason, grade, events);
            }
        }
        if save_now {
            self.write_records_async();
        }
    }

    fn tick_ghost(&mut self, frame: &Telemetry, events: &mut Vec<RideEvent>) {
        let save = {
            let Some(run) = &mut self.run else {
                return;
            };
            let Some(lap) = run.ghost.tick(frame.elapsed_s, frame.distance_m) else {
                return;
            };
            let save = lap.record && !run.ghost_dirty && self.store_progress;
            if save && lap.previous_s.is_some() {
                events.push(RideEvent::GhostBeaten {
                    time_s: lap.time_s,
                    previous_s: lap.previous_s,
                });
            }
            save
        };
        if save {
            self.write_records_async();
        }
    }

    fn award(&mut self, reason: AwardReason, grade: f32, events: &mut Vec<RideEvent>) {
        let Some(run) = &mut self.run else {
            return;
        };
        if let Some(PowerupEvent::Awarded { kind, .. }) = run.power.award(reason, grade) {
            events.push(RideEvent::PowerupAwarded { kind });
        }
    }

    fn outcome(&self, frame: &Telemetry, ascent_m: f32) -> RideOutcome {
        let Some(run) = &self.run else {
            return RideOutcome {
                duration_s: frame.elapsed_s,
                distance_m: frame.distance_m,
                ascent_m: f64::from(ascent_m),
                fish: 0,
                golden_fish: 0,
                best_combo: 0,
                course_id: "penguin_pass".to_owned(),
                penguin_pass_laps: 0,
                segment_record: false,
            };
        };
        RideOutcome {
            duration_s: frame.elapsed_s,
            distance_m: frame.distance_m,
            ascent_m: f64::from(ascent_m),
            fish: u64::from(run.fish.count()),
            golden_fish: u64::from(run.fish.golden_count()),
            best_combo: run.fish.best_combo(),
            course_id: run.badge_id.clone(),
            penguin_pass_laps: if run.penguin {
                frame.lap.saturating_sub(1)
            } else {
                0
            },
            segment_record: run.record_fell,
        }
    }

    fn sync_records(&mut self) {
        if !self.store_progress {
            return;
        }
        let Some(run) = self.run.as_ref() else {
            return;
        };
        let efforts = run
            .timer
            .efforts()
            .into_iter()
            .filter(|effort| !run.tainted.contains(&effort.segment_id))
            .collect::<Vec<_>>();
        let ghost = if run.ghost_dirty {
            None
        } else {
            run.ghost.trace().cloned()
        };
        let key = run.key.clone();
        let length_m = run.length_m;
        for effort in efforts {
            let _ = self.records.set_effort(&key, length_m, effort);
        }
        if let Some(trace) = ghost {
            let _ = self.records.set_ghost(&key, length_m, trace);
        }
    }

    fn write_records_async(&mut self) {
        self.sync_records();
        let Some(dir) = &self.dir else {
            return;
        };
        self.records_saver
            .enqueue(dir.join("records.toml"), self.records.clone());
    }

    fn write_records_sync(&mut self) {
        self.records_saver.flush();
        self.sync_records();
        let Some(dir) = &self.dir else {
            return;
        };
        if let Err(err) = self.records.save(dir.join("records.toml")) {
            eprintln!("pp-session: records not saved: {err}");
        }
    }

    fn write_profile(&self) {
        if !self.store_progress {
            return;
        }
        let Some(dir) = &self.dir else {
            return;
        };
        if let Err(err) = self.profile.save(dir.join("arcade.toml")) {
            eprintln!("pp-session: profile not saved: {err}");
        }
    }
}

fn empty_view() -> PlayView {
    PlayView {
        segments: Vec::new(),
        active_segment: None,
        ghost: None,
        fish_ahead: Vec::new(),
        fish_count: 0,
        golden_count: 0,
        combo: 0,
        powerup_held: None,
        powerup_active: None,
        bots: Vec::new(),
        draft_saving_pct: 0,
        workout: None,
        workout_profile: Vec::new(),
        workout_erg_w: None,
    }
}

fn active_segment(run: &CourseRun) -> Option<ActiveSegment> {
    let progress = run.timer.in_progress();
    let chosen = progress
        .iter()
        .find(|item| segment_kind(run, &item.segment_id) != Some(SegmentKind::Lap))
        .or_else(|| progress.first())?;
    Some(ActiveSegment {
        id: chosen.segment_id.clone(),
        name: segment_name(run, &chosen.segment_id),
        elapsed_s: chosen.elapsed_s,
        fraction: chosen.fraction as f32,
        split_s: chosen.split_s,
    })
}

fn active_powerup(run: &CourseRun) -> Option<ActivePowerup> {
    let kind = run.power.active()?;
    Some(ActivePowerup {
        kind,
        remaining_s: run.power.remaining_s(),
        duration_s: kind.duration_s(),
    })
}

fn ghost_view(run: &CourseRun, frame: &Telemetry) -> Option<GhostView> {
    let trace = run.stored.as_ref()?;
    let gap = trace.gap(frame.elapsed_s, frame.distance_m)?;
    Some(GhostView {
        total_distance_m: trace.distance_at(frame.elapsed_s)?,
        gap_m: gap.meters,
        gap_s: gap.seconds,
    })
}

fn fish_ahead(run: &CourseRun, distance_m: f64) -> Vec<FishView> {
    run.fish
        .ahead(distance_m, FISH_AHEAD_M)
        .into_iter()
        .map(|fish| FishView {
            index: u32::try_from(fish.index).unwrap_or(u32::MAX),
            total_distance_m: distance_m + fish.ahead_m,
            slot: fish.slot,
            golden: fish.golden,
        })
        .collect()
}

fn segment_name(run: &CourseRun, id: &str) -> String {
    run.segments
        .iter()
        .find(|segment| segment.id == id)
        .map(|segment| segment.name.clone())
        .unwrap_or_else(|| id.to_owned())
}

fn segment_kind(run: &CourseRun, id: &str) -> Option<SegmentKind> {
    run.segments
        .iter()
        .find(|segment| segment.id == id)
        .map(|segment| segment.kind)
}

fn records_key(choice: &CourseChoice, meta: &CourseMeta, reversed: bool) -> String {
    if let Some(key) = choice.records_key_for(meta, reversed) {
        return key;
    }
    let key = match choice {
        CourseChoice::Generated {
            terrain,
            distance_km,
            seed,
            ..
        } => format!("{}-{distance_km}-{seed}", terrain.as_str()),
        CourseChoice::Trail {
            terrain,
            distance_km,
            seed,
            ..
        } => format!("{}-gravel-{distance_km}-{seed}", terrain.as_str()),
        CourseChoice::Endless { seed } => format!("endless-{seed}"),
        _ => String::new(),
    };
    if reversed { format!("{key}:rev") } else { key }
}

fn badge_course(choice: &CourseChoice, meta: &CourseMeta) -> String {
    if let Some(id) = choice.badge_id_for(meta) {
        return id;
    }
    match choice {
        CourseChoice::Generated { terrain, .. } => terrain.as_str().to_owned(),
        CourseChoice::Trail { terrain, .. } => format!("{}-gravel", terrain.as_str()),
        CourseChoice::Endless { .. } => "endless".to_owned(),
        _ => String::new(),
    }
}

fn layout_seed(choice: &CourseChoice, meta: &CourseMeta) -> u64 {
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

/// Local calendar day as `YYYY-MM-DD`, using the same clock as badge streaks.
#[must_use]
pub(crate) fn local_date_iso() -> String {
    let date = local_date(0);
    format!("{:04}-{:02}-{:02}", date.year, date.month, date.day)
}

fn local_date(offset_s: i32) -> LocalDate {
    let unix = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|elapsed| elapsed.as_secs())
        .unwrap_or(0);
    let local = i64::try_from(unix)
        .unwrap_or(i64::MAX)
        .saturating_add(i64::from(offset_s))
        .max(0);
    let (year, month, day) = civil_ymd(local / 86_400);
    LocalDate::new(year, month, day)
        .unwrap_or_else(|| LocalDate::new(1970, 1, 1).expect("1970-01-01 is a real day"))
}

/// Howard Hinnant's civil calendar, days after 1970-01-01.
fn civil_ymd(days: i64) -> (i32, u8, u8) {
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146_096) / 365;
    let y = yoe as i64 + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = if month <= 2 { y + 1 } else { y };
    (year as i32, month as u8, day as u8)
}

#[cfg(test)]
#[path = "play_tests.rs"]
mod tests;
