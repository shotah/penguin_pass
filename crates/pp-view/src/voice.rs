//! Coach voice director: triggers, priority, cooldown, and line pick.
//!
//! No audio playback — returns [`Speak`] handles for `pp-godot` to play.

use std::collections::VecDeque;

use pp_session::{ActiveSegment, RideEvent, SegmentInfo, SegmentKind, WorkoutView};

const LOOK_AHEAD_M: f64 = 100.0;
const HAIRPIN_APPROACH_M: f64 = 40.0;
const GRADE_HOLD_S: f32 = 2.0;
const COOLDOWN_MIN_S: f32 = 60.0;
const COOLDOWN_MAX_S: f32 = 240.0;
const REDUCED_COOLDOWN_MIN_S: f32 = 120.0;
const REDUCED_COOLDOWN_MAX_S: f32 = 360.0;

const REMAIN_MARKS_M: [f64; 4] = [2000.0, 1000.0, 500.0, 50.0];

/// One baked clip to play under `godot/assets/sfx/voice/{folder}/`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Speak {
    /// `puck` or `zephyr`.
    pub folder: &'static str,
    /// File stem without `.ogg`.
    pub line_id: String,
}

/// Per-frame ride context for ambient triggers and remaining-distance marks.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct VoiceTickInput {
    /// The ride clock is running and the bike is on course.
    pub riding: bool,
    /// Pause or another overlay that should stay silent.
    pub paused: bool,
    /// `off`, `male`, `male_reduced`, `female`, or `female_reduced` from settings.
    pub announcer: String,
    /// Metres along the current lap from the start line.
    pub lap_distance_m: f64,
    /// Lap length, in metres.
    pub lap_length_m: f64,
    /// Endless road — no [`Cue::CourseEnd`] or lap remain marks to finish line.
    pub endless: bool,
    /// Road grade under the bike, in percent.
    pub grade_pct: f32,
    /// Ground speed, in m/s.
    pub speed_mps: f32,
    /// Trainer cadence when known.
    pub cadence_rpm: Option<f32>,
    /// Rider power when known.
    pub power_w: Option<f32>,
    /// Segment banners for this lap.
    pub segments: Vec<SegmentInfo>,
    /// Open climb, sprint, or lap segment.
    pub active_segment: Option<ActiveSegment>,
    /// Current workout step, if any.
    pub workout: Option<WorkoutView>,
    /// Lap-metre positions of climb hairpin cues.
    pub hairpin_distances_m: Vec<f64>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Cue {
    PersonalRecord,
    GhostBeaten,
    CourseEnd,
    PersonalRecordMissed,
    WorkoutEnd,
    Remain50m,
    ClimbEnd,
    SprintEnd,
    WorkoutSoon,
    WorkoutHard,
    WorkoutEasy,
    Remain500m,
    Remain1km,
    Remain2km,
    CourseStart,
    ClimbStart,
    SprintStart,
    Hairpin,
    ClimbSteep,
    Climb,
    CadenceDrop,
    Descent,
    KeepGoing,
}

impl Cue {
    const fn priority(self) -> u8 {
        match self {
            Self::PersonalRecord => 100,
            Self::GhostBeaten => 92,
            Self::CourseEnd => 90,
            Self::PersonalRecordMissed => 88,
            Self::WorkoutEnd => 87,
            Self::Remain50m => 75,
            Self::ClimbEnd | Self::SprintEnd => 70,
            Self::WorkoutSoon => 66,
            Self::WorkoutHard => 65,
            Self::WorkoutEasy => 64,
            Self::Remain500m => 62,
            Self::Remain1km => 60,
            Self::Remain2km => 55,
            Self::CourseStart => 50,
            Self::ClimbStart | Self::SprintStart => 46,
            Self::Hairpin => 35,
            Self::ClimbSteep => 30,
            Self::Climb => 25,
            Self::CadenceDrop => 20,
            Self::Descent => 15,
            Self::KeepGoing => 10,
        }
    }

    const fn urgent(self) -> bool {
        matches!(
            self,
            Self::PersonalRecord
                | Self::PersonalRecordMissed
                | Self::GhostBeaten
                | Self::CourseEnd
                | Self::ClimbEnd
                | Self::SprintEnd
                | Self::WorkoutEnd
                | Self::Remain50m
        )
    }

    const fn lines(self) -> &'static [&'static str] {
        match self {
            Self::CourseStart => COURSE_START_LINES,
            Self::CourseEnd => COURSE_END_LINES,
            Self::ClimbStart => CLIMB_START_LINES,
            Self::ClimbEnd => CLIMB_END_LINES,
            Self::SprintStart => SPRINT_START_LINES,
            Self::SprintEnd => SPRINT_END_LINES,
            Self::PersonalRecord => PERSONAL_RECORD_LINES,
            Self::PersonalRecordMissed => PERSONAL_RECORD_MISSED_LINES,
            Self::GhostBeaten => GHOST_BEATEN_LINES,
            Self::KeepGoing => KEEP_GOING_LINES,
            Self::CadenceDrop => CADENCE_DROP_LINES,
            Self::Climb => CLIMB_LINES,
            Self::ClimbSteep => CLIMB_STEEP_LINES,
            Self::Descent => DESCENT_LINES,
            Self::Hairpin => HAIRPIN_LINES,
            Self::WorkoutHard => WORKOUT_HARD_LINES,
            Self::WorkoutEasy => WORKOUT_EASY_LINES,
            Self::WorkoutSoon => WORKOUT_SOON_LINES,
            Self::WorkoutEnd => WORKOUT_END_LINES,
            Self::Remain2km => REMAIN_2KM_LINES,
            Self::Remain1km => REMAIN_1KM_LINES,
            Self::Remain500m => REMAIN_500M_LINES,
            Self::Remain50m => REMAIN_50M_LINES,
        }
    }
}

macro_rules! cue_lines {
    ($name:ident, $($id:literal),+ $(,)?) => {
        const $name: &[&str] = &[$( $id ),+];
    };
}

cue_lines!(
    COURSE_START_LINES,
    "course-start-1",
    "course-start-2",
    "course-start-3"
);
cue_lines!(
    COURSE_END_LINES,
    "course-end-1",
    "course-end-2",
    "course-end-3"
);
cue_lines!(
    CLIMB_START_LINES,
    "climb-start-1",
    "climb-start-2",
    "climb-start-3"
);
cue_lines!(CLIMB_END_LINES, "climb-end-1", "climb-end-2", "climb-end-3");
cue_lines!(
    SPRINT_START_LINES,
    "sprint-start-1",
    "sprint-start-2",
    "sprint-start-3"
);
cue_lines!(
    SPRINT_END_LINES,
    "sprint-end-1",
    "sprint-end-2",
    "sprint-end-3"
);
cue_lines!(
    PERSONAL_RECORD_LINES,
    "personal-record-1",
    "personal-record-2",
    "personal-record-3",
    "personal-record-4",
    "personal-record-5"
);
cue_lines!(
    PERSONAL_RECORD_MISSED_LINES,
    "personal-record-missed-1",
    "personal-record-missed-2",
    "personal-record-missed-3",
    "personal-record-missed-4"
);
cue_lines!(
    GHOST_BEATEN_LINES,
    "ghost-beaten-1",
    "ghost-beaten-2",
    "ghost-beaten-3"
);
cue_lines!(
    KEEP_GOING_LINES,
    "keep-going-1",
    "keep-going-2",
    "keep-going-3",
    "keep-going-4",
    "keep-going-5"
);
cue_lines!(
    CADENCE_DROP_LINES,
    "cadence-drop-1",
    "cadence-drop-2",
    "cadence-drop-3",
    "cadence-drop-4"
);
cue_lines!(CLIMB_LINES, "climb-1", "climb-2", "climb-3");
cue_lines!(
    CLIMB_STEEP_LINES,
    "climb-steep-1",
    "climb-steep-2",
    "climb-steep-3"
);
cue_lines!(DESCENT_LINES, "descent-1", "descent-2", "descent-3");
cue_lines!(HAIRPIN_LINES, "hairpin-1", "hairpin-2", "hairpin-3");
cue_lines!(
    WORKOUT_HARD_LINES,
    "workout-hard-1",
    "workout-hard-2",
    "workout-hard-3"
);
cue_lines!(
    WORKOUT_EASY_LINES,
    "workout-easy-1",
    "workout-easy-2",
    "workout-easy-3"
);
cue_lines!(WORKOUT_SOON_LINES, "workout-soon-1", "workout-soon-2");
cue_lines!(
    WORKOUT_END_LINES,
    "workout-end-1",
    "workout-end-2",
    "workout-end-3"
);
cue_lines!(REMAIN_2KM_LINES, "remain-2km-1", "remain-2km-2");
cue_lines!(REMAIN_1KM_LINES, "remain-1km-1", "remain-1km-2");
cue_lines!(REMAIN_500M_LINES, "remain-500m-1", "remain-500m-2");
cue_lines!(REMAIN_50M_LINES, "remain-50m-1", "remain-50m-2");

#[derive(Debug)]
struct Rng(u64);

impl Rng {
    fn new(seed: u64) -> Self {
        Self(seed.max(1))
    }

    fn next_u64(&mut self) -> u64 {
        // SplitMix64
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }

    fn range_f32(&mut self, min: f32, max: f32) -> f32 {
        let unit = (self.next_u64() >> 11) as f32 / ((1u64 << 53) as f32);
        min + unit * (max - min)
    }

    fn pick_index(&mut self, len: usize) -> usize {
        (self.next_u64() as usize) % len.max(1)
    }
}

/// Decides when the coach speaks and which line id to play.
#[derive(Debug)]
pub struct Director {
    rng: Rng,
    announcer: &'static str,
    reduced: bool,
    speaking: bool,
    ride_events: VecDeque<RideEvent>,
    pending: Option<Cue>,
    cooldown_s: f32,
    last_line: [(Cue, String); 24],
    last_line_len: usize,
    course_start_done: bool,
    was_riding: bool,
    remain_fired: [bool; 4],
    hairpin_fired: Vec<bool>,
    climb_hold_s: f32,
    steep_hold_s: f32,
    descent_hold_s: f32,
    cadence_hold_s: f32,
    on_descent: bool,
}

impl Director {
    /// `seed` stabilises cooldown draws and line picks in tests.
    #[must_use]
    pub fn new(seed: u64) -> Self {
        Self {
            rng: Rng::new(seed),
            announcer: "off",
            reduced: false,
            speaking: false,
            ride_events: VecDeque::new(),
            pending: None,
            cooldown_s: 0.0,
            last_line: std::array::from_fn(|_| (Cue::KeepGoing, String::new())),
            last_line_len: 0,
            course_start_done: false,
            was_riding: false,
            remain_fired: [false; 4],
            hairpin_fired: Vec::new(),
            climb_hold_s: 0.0,
            steep_hold_s: 0.0,
            descent_hold_s: 0.0,
            cadence_hold_s: 0.0,
            on_descent: false,
        }
    }

    /// Matches settings persistence: `off`, `male`, `male_reduced`, `female`, or `female_reduced`.
    pub fn set_announcer(&mut self, mode: &str) {
        let (folder, reduced) = match mode {
            "male" => ("puck", false),
            "male_reduced" => ("puck", true),
            "female" => ("zephyr", false),
            "female_reduced" => ("zephyr", true),
            _ => ("off", false),
        };
        self.announcer = folder;
        self.reduced = reduced;
    }

    /// `true` while Godot is playing a clip.
    #[must_use]
    pub fn speaking(&self) -> bool {
        self.speaking
    }

    /// Call when the current clip finishes.
    pub fn note_finished(&mut self) {
        self.speaking = false;
    }

    /// Queue cues from ride events. Segment names resolve on the next [`Self::tick`].
    pub fn note_event(&mut self, event: &RideEvent) {
        if matches!(
            event,
            RideEvent::SegmentEntered { .. }
                | RideEvent::SegmentFinished { .. }
                | RideEvent::LapCompleted { .. }
                | RideEvent::GhostBeaten { .. }
                | RideEvent::WorkoutStepStarted { .. }
                | RideEvent::WorkoutStepEndingSoon { .. }
                | RideEvent::WorkoutFinished { .. }
        ) {
            self.ride_events.push_back(event.clone());
        }
    }

    /// Advance timers and maybe return the next clip.
    pub fn tick(&mut self, input: &VoiceTickInput, dt: f32) -> Option<Speak> {
        self.sync_announcer(&input.announcer);
        if self.speaking {
            return None;
        }
        if !input.riding {
            self.end_ride_session();
            return None;
        }
        if input.paused || self.announcer == "off" {
            self.clear_idle_state();
            self.pending = self.pending.filter(|cue| cue.urgent());
            return None;
        }

        if !self.was_riding {
            self.was_riding = true;
            self.cooldown_s = 0.0;
            if !self.course_start_done {
                self.offer(Cue::CourseStart);
                self.course_start_done = true;
            }
            self.reset_remain_marks();
            self.reset_hairpins(input.hairpin_distances_m.len());
        }

        self.drain_events(input);
        self.tick_remain_marks(input);
        self.tick_hairpins(input);
        self.tick_grade_chatter(input, dt);

        if self.cooldown_s > 0.0 {
            self.cooldown_s = (self.cooldown_s - dt).max(0.0);
        }

        if !self.scripted_within_look_ahead(input) {
            self.maybe_keep_going();
        } else if self.pending == Some(Cue::KeepGoing) {
            self.pending = None;
        }

        let cue = self.take_highest_pending(input)?;
        self.start_speaking(cue)
    }

    fn sync_announcer(&mut self, mode: &str) {
        self.set_announcer(mode);
    }

    fn offer(&mut self, cue: Cue) {
        match self.pending {
            None => self.pending = Some(cue),
            Some(existing) if cue.priority() > existing.priority() => self.pending = Some(cue),
            _ => {}
        }
    }

    fn drain_events(&mut self, input: &VoiceTickInput) {
        while let Some(event) = self.ride_events.pop_front() {
            match event {
                RideEvent::SegmentEntered { name } => {
                    let Some(kind) = segment_kind_by_name(&name, &input.segments) else {
                        continue;
                    };
                    match kind {
                        SegmentKind::Climb => {
                            self.offer(Cue::ClimbStart);
                            self.reset_remain_marks();
                        }
                        SegmentKind::Sprint => {
                            self.offer(Cue::SprintStart);
                            self.reset_remain_marks();
                        }
                        SegmentKind::Lap => {}
                    }
                }
                RideEvent::SegmentFinished {
                    name,
                    previous_best_s,
                    record,
                    ..
                } => {
                    let Some(kind) = segment_kind_by_name(&name, &input.segments) else {
                        continue;
                    };
                    let cue = if record {
                        Some(Cue::PersonalRecord)
                    } else if previous_best_s.is_some() {
                        Some(Cue::PersonalRecordMissed)
                    } else {
                        match kind {
                            SegmentKind::Climb => Some(Cue::ClimbEnd),
                            SegmentKind::Sprint => Some(Cue::SprintEnd),
                            SegmentKind::Lap => None,
                        }
                    };
                    if let Some(cue) = cue {
                        self.offer(cue);
                    }
                }
                RideEvent::LapCompleted { .. } => {
                    if !input.endless {
                        self.offer(Cue::CourseEnd);
                    }
                }
                RideEvent::GhostBeaten { .. } => {
                    if self.pending == Some(Cue::CourseEnd) {
                        self.pending = Some(Cue::GhostBeaten);
                    } else {
                        self.offer(Cue::GhostBeaten);
                    }
                }
                RideEvent::WorkoutStepStarted { target_w, .. } => {
                    let cue = if target_w.is_some() {
                        Cue::WorkoutHard
                    } else {
                        Cue::WorkoutEasy
                    };
                    self.offer(cue);
                }
                RideEvent::WorkoutStepEndingSoon { .. } => self.offer(Cue::WorkoutSoon),
                RideEvent::WorkoutFinished { .. } => self.offer(Cue::WorkoutEnd),
                _ => {}
            }
        }
    }

    fn take_highest_pending(&mut self, input: &VoiceTickInput) -> Option<Cue> {
        let cue = self.pending.take()?;
        if cue == Cue::CourseEnd && input.endless {
            return None;
        }
        if self.reduced && cue == Cue::KeepGoing {
            return None;
        }
        if !cue.urgent() && self.cooldown_s > 0.0 {
            return None;
        }
        Some(cue)
    }

    fn start_speaking(&mut self, cue: Cue) -> Option<Speak> {
        let line_id = self.pick_line(cue);
        self.speaking = true;
        let (min_s, max_s) = if self.reduced {
            (REDUCED_COOLDOWN_MIN_S, REDUCED_COOLDOWN_MAX_S)
        } else {
            (COOLDOWN_MIN_S, COOLDOWN_MAX_S)
        };
        self.cooldown_s = self.rng.range_f32(min_s, max_s);
        self.remember_line(cue, &line_id);
        Some(Speak {
            folder: self.announcer,
            line_id,
        })
    }

    fn pick_line(&mut self, cue: Cue) -> String {
        let lines = cue.lines();
        let last = self.last_id_for(cue).to_owned();
        if lines.len() <= 1 {
            return lines[0].to_owned();
        }
        let mut idx = self.rng.pick_index(lines.len());
        if lines[idx] == last {
            idx = (idx + 1) % lines.len();
        }
        lines[idx].to_owned()
    }

    fn remember_line(&mut self, cue: Cue, id: &str) {
        if let Some(slot) = self.last_line[..self.last_line_len]
            .iter_mut()
            .find(|(c, _)| *c == cue)
        {
            slot.1.clear();
            slot.1.push_str(id);
            return;
        }
        if self.last_line_len < self.last_line.len() {
            self.last_line[self.last_line_len] = (cue, id.to_owned());
            self.last_line_len += 1;
        }
    }

    fn last_id_for(&self, cue: Cue) -> &str {
        self.last_line[..self.last_line_len]
            .iter()
            .find(|(c, _)| *c == cue)
            .map(|(_, id)| id.as_str())
            .unwrap_or("")
    }

    fn maybe_keep_going(&mut self) {
        if self.reduced || self.cooldown_s > 0.0 {
            return;
        }
        self.offer(Cue::KeepGoing);
    }

    fn clear_idle_state(&mut self) {
        self.climb_hold_s = 0.0;
        self.steep_hold_s = 0.0;
        self.descent_hold_s = 0.0;
        self.cadence_hold_s = 0.0;
        self.on_descent = false;
    }

    fn end_ride_session(&mut self) {
        self.was_riding = false;
        self.course_start_done = false;
        self.remain_fired = [false; 4];
        self.hairpin_fired.clear();
        self.clear_idle_state();
        self.pending = None;
    }

    fn reset_remain_marks(&mut self) {
        self.remain_fired = [false; 4];
    }

    fn reset_hairpins(&mut self, count: usize) {
        self.hairpin_fired.resize(count, false);
        self.hairpin_fired.fill(false);
    }

    fn effort_bounds(input: &VoiceTickInput) -> (f64, f64, f64) {
        let lap_len = input.lap_length_m.max(0.0);
        if let Some(active) = &input.active_segment
            && let Some(seg) = input
                .segments
                .iter()
                .find(|s| s.name == active.name || s.id == active.id)
            && (seg.kind == SegmentKind::Climb || seg.kind == SegmentKind::Sprint)
        {
            let len = segment_length_m(seg.start_m, seg.end_m, lap_len);
            return (seg.start_m, seg.end_m, len);
        }
        (0.0, lap_len, lap_len)
    }

    fn tick_remain_marks(&mut self, input: &VoiceTickInput) {
        if input.endless {
            return;
        }
        let lap_len = input.lap_length_m;
        if !(lap_len.is_finite() && lap_len > 0.0) {
            return;
        }
        let (start_m, end_m, effort_len) = Self::effort_bounds(input);
        if effort_len <= 0.0 {
            return;
        }
        let remaining = remaining_to_finish_m(input.lap_distance_m, start_m, end_m, lap_len);
        if remaining < 0.0 {
            return;
        }
        for (idx, mark) in REMAIN_MARKS_M.iter().enumerate() {
            if self.remain_fired[idx] {
                continue;
            }
            if effort_len < *mark {
                continue;
            }
            if remaining <= *mark {
                self.remain_fired[idx] = true;
                let cue = match idx {
                    0 => Cue::Remain2km,
                    1 => Cue::Remain1km,
                    2 => Cue::Remain500m,
                    3 => Cue::Remain50m,
                    _ => continue,
                };
                self.offer(cue);
            }
        }
    }

    fn tick_hairpins(&mut self, input: &VoiceTickInput) {
        if input.hairpin_distances_m.is_empty() {
            return;
        }
        if self.hairpin_fired.len() != input.hairpin_distances_m.len() {
            self.reset_hairpins(input.hairpin_distances_m.len());
        }
        let lap = input.lap_length_m;
        if !(lap.is_finite() && lap > 0.0) {
            return;
        }
        for (idx, pin) in input.hairpin_distances_m.iter().enumerate() {
            if self.hairpin_fired[idx] {
                continue;
            }
            let dist = forward_distance_m(input.lap_distance_m, *pin, lap);
            if dist > 0.0 && dist <= HAIRPIN_APPROACH_M {
                self.hairpin_fired[idx] = true;
                self.offer(Cue::Hairpin);
            }
        }
    }

    fn tick_grade_chatter(&mut self, input: &VoiceTickInput, dt: f32) {
        let grade = input.grade_pct;
        let steep = grade >= 10.0;
        let climbing = (5.0..10.0).contains(&grade);
        let descent = grade <= -3.0 && input.speed_mps > 2.0;

        if steep {
            self.steep_hold_s += dt;
            self.climb_hold_s = 0.0;
        } else if climbing {
            self.climb_hold_s += dt;
            self.steep_hold_s = 0.0;
        } else {
            self.climb_hold_s = 0.0;
            self.steep_hold_s = 0.0;
        }

        if descent {
            self.descent_hold_s += dt;
            self.on_descent = true;
        } else {
            self.descent_hold_s = 0.0;
            self.on_descent = false;
        }

        if self.steep_hold_s >= GRADE_HOLD_S {
            self.offer(Cue::ClimbSteep);
        } else if self.climb_hold_s >= GRADE_HOLD_S {
            self.offer(Cue::Climb);
        }

        if self.descent_hold_s >= GRADE_HOLD_S {
            self.offer(Cue::Descent);
        }

        let cadence = input.cadence_rpm;
        let power = input.power_w;
        let low_cadence = cadence.is_some_and(|rpm| (20.0..60.0).contains(&rpm));
        let pushing = power.is_some_and(|w| w >= 20.0);
        if low_cadence && pushing && !self.on_descent {
            self.cadence_hold_s += dt;
        } else {
            self.cadence_hold_s = 0.0;
        }
        if self.cadence_hold_s >= GRADE_HOLD_S {
            self.offer(Cue::CadenceDrop);
        }
    }

    fn scripted_within_look_ahead(&self, input: &VoiceTickInput) -> bool {
        if input.endless {
            return self.segment_line_within(input, LOOK_AHEAD_M);
        }
        let lap_len = input.lap_length_m;
        if !(lap_len.is_finite() && lap_len > 0.0) {
            return false;
        }
        let (start_m, end_m, effort_len) = Self::effort_bounds(input);
        let remaining = remaining_to_finish_m(input.lap_distance_m, start_m, end_m, lap_len);
        if remaining <= LOOK_AHEAD_M {
            return true;
        }
        for (idx, mark) in REMAIN_MARKS_M.iter().enumerate() {
            if self.remain_fired[idx] || effort_len < *mark {
                continue;
            }
            let dist_to_mark = remaining - mark;
            if (0.0..=LOOK_AHEAD_M).contains(&dist_to_mark) {
                return true;
            }
        }
        self.segment_line_within(input, LOOK_AHEAD_M)
    }

    fn segment_line_within(&self, input: &VoiceTickInput, window_m: f64) -> bool {
        let lap = input.lap_length_m;
        if !(lap.is_finite() && lap > 0.0) {
            return false;
        }
        for seg in &input.segments {
            if seg.kind == SegmentKind::Lap {
                continue;
            }
            let to_start = forward_distance_m(input.lap_distance_m, seg.start_m, lap);
            if to_start > 0.0 && to_start <= window_m {
                return true;
            }
            let rem = remaining_to_finish_m(input.lap_distance_m, seg.start_m, seg.end_m, lap);
            if rem >= 0.0 && rem <= window_m {
                return true;
            }
        }
        false
    }
}

fn segment_kind_by_name(name: &str, segments: &[SegmentInfo]) -> Option<SegmentKind> {
    segments.iter().find(|s| s.name == name).map(|s| s.kind)
}

fn segment_length_m(start_m: f64, end_m: f64, lap_len: f64) -> f64 {
    if end_m >= start_m {
        end_m - start_m
    } else {
        lap_len - start_m + end_m
    }
}

fn forward_distance_m(from: f64, to: f64, lap_len: f64) -> f64 {
    if lap_len <= 0.0 {
        return 0.0;
    }
    let mut d = to - from;
    if d < 0.0 {
        d += lap_len;
    }
    d
}

fn remaining_to_finish_m(lap_pos: f64, start_m: f64, end_m: f64, lap_len: f64) -> f64 {
    let len = segment_length_m(start_m, end_m, lap_len);
    if len <= 0.0 {
        return -1.0;
    }
    let along = distance_along_m(lap_pos, start_m, end_m, lap_len);
    if along < 0.0 {
        return -1.0;
    }
    len - along
}

fn distance_along_m(lap_pos: f64, start_m: f64, end_m: f64, lap_len: f64) -> f64 {
    if end_m >= start_m {
        if lap_pos + 1.0e-6 < start_m || lap_pos > end_m + 1.0e-6 {
            return -1.0;
        }
        lap_pos - start_m
    } else if lap_pos >= start_m {
        lap_pos - start_m
    } else if lap_pos <= end_m {
        lap_len - start_m + lap_pos
    } else {
        -1.0
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use pp_session::RideEvent;

    fn riding_input() -> VoiceTickInput {
        VoiceTickInput {
            riding: true,
            paused: false,
            announcer: "male".to_owned(),
            lap_distance_m: 0.0,
            lap_length_m: 10_000.0,
            endless: false,
            grade_pct: 0.0,
            speed_mps: 8.0,
            cadence_rpm: Some(90.0),
            power_w: Some(150.0),
            segments: Vec::new(),
            active_segment: None,
            workout: None,
            hairpin_distances_m: Vec::new(),
        }
    }

    fn climb_segment() -> SegmentInfo {
        SegmentInfo {
            id: "climb".to_owned(),
            name: "Test climb".to_owned(),
            kind: SegmentKind::Climb,
            start_m: 1000.0,
            end_m: 5000.0,
            category: None,
            best_s: None,
        }
    }

    #[test]
    fn off_never_speaks() {
        let mut director = Director::new(1);
        let mut input = riding_input();
        input.announcer = "off".to_owned();
        assert!(director.tick(&input, 0.0).is_none());
        director.note_event(&RideEvent::SegmentFinished {
            name: "Test climb".to_owned(),
            time_s: 100.0,
            previous_best_s: None,
            record: true,
            capture: false,
        });
        assert!(director.tick(&input, 1.0).is_none());
    }

    #[test]
    fn course_start_once() {
        let mut director = Director::new(42);
        let input = riding_input();
        let first = director.tick(&input, 0.0).expect("course start");
        assert!(first.line_id.starts_with("course-start"));
        director.note_finished();
        let second = director.tick(&input, 1.0);
        assert!(second.is_none() || !second.unwrap().line_id.starts_with("course-start"));
        director.note_finished();
        assert!(director.tick(&input, 2.0).is_none());
    }

    #[test]
    fn record_finish_uses_personal_record() {
        let mut director = Director::new(7);
        let mut input = riding_input();
        input.segments = vec![climb_segment()];
        director.tick(&input, 0.0);
        director.note_finished();
        let _ = director.tick(&input, 300.0);
        director.note_finished();
        director.note_event(&RideEvent::SegmentFinished {
            name: "Test climb".to_owned(),
            time_s: 400.0,
            previous_best_s: Some(500.0),
            record: true,
            capture: false,
        });
        let speak = director.tick(&input, 0.0).expect("record line");
        assert!(
            speak.line_id.starts_with("personal-record"),
            "{}",
            speak.line_id
        );
    }

    #[test]
    fn missed_record_line() {
        let mut director = Director::new(8);
        let mut input = riding_input();
        input.segments = vec![climb_segment()];
        director.tick(&input, 0.0);
        director.note_finished();
        let _ = director.tick(&input, 300.0);
        director.note_finished();
        director.note_event(&RideEvent::SegmentFinished {
            name: "Test climb".to_owned(),
            time_s: 500.0,
            previous_best_s: Some(400.0),
            record: false,
            capture: false,
        });
        let speak = director.tick(&input, 0.0).expect("missed pr");
        assert!(speak.line_id.starts_with("personal-record-missed"));
    }

    #[test]
    fn remain_50m_once() {
        let mut director = Director::new(9);
        let mut input = riding_input();
        input.lap_length_m = 10_000.0;
        input.lap_distance_m = 100.0;
        director.tick(&input, 0.0);
        director.note_finished();
        input.lap_distance_m = 9_960.0;
        let a = director.tick(&input, 300.0).expect("50m");
        assert!(a.line_id.starts_with("remain-50m"));
        director.note_finished();
        let _ = director.tick(&input, 300.0);
        director.note_finished();
        let b = director.tick(&input, 0.0);
        assert!(b.is_none() || !b.unwrap().line_id.starts_with("remain-50m"));
    }

    #[test]
    fn keep_going_suppressed_near_remain_mark() {
        let mut director = Director::new(10);
        let mut input = riding_input();
        input.lap_length_m = 10_000.0;
        input.lap_distance_m = 8_950.0;
        director.tick(&input, 0.0);
        director.note_finished();
        let line = director.tick(&input, 300.0);
        assert!(
            line.is_none()
                || !line
                    .as_ref()
                    .is_some_and(|speak| speak.line_id.starts_with("keep-going")),
            "lookahead should block idle encouragement"
        );
    }

    #[test]
    fn reduced_skips_keep_going_and_uses_puck() {
        let mut director = Director::new(4);
        let mut input = riding_input();
        input.announcer = "male_reduced".to_owned();
        let start = director.tick(&input, 0.0).expect("course start");
        assert_eq!(start.folder, "puck");
        director.note_finished();
        director.cooldown_s = 0.0;
        director.pending = Some(Cue::KeepGoing);
        assert!(director.tick(&input, 0.0).is_none());
    }

    #[test]
    fn cooldown_blocks_keep_going() {
        let mut director = Director::new(11);
        let input = riding_input();
        director.tick(&input, 0.0);
        director.note_finished();
        assert!(director.tick(&input, 10.0).is_none());
    }

    #[test]
    fn pause_is_silent() {
        let mut director = Director::new(12);
        let mut input = riding_input();
        director.tick(&input, 0.0);
        director.note_finished();
        input.paused = true;
        director.note_event(&RideEvent::SegmentFinished {
            name: "Test climb".to_owned(),
            time_s: 1.0,
            previous_best_s: None,
            record: true,
            capture: false,
        });
        assert!(director.tick(&input, 0.0).is_none());
    }

    #[test]
    fn pause_resume_does_not_refire_remain_mark() {
        let mut director = Director::new(13);
        let mut input = riding_input();
        input.lap_length_m = 10_000.0;
        input.lap_distance_m = 100.0;
        director.tick(&input, 0.0);
        director.note_finished();
        input.lap_distance_m = 9_960.0;
        let fired = director.tick(&input, 300.0).expect("50m");
        assert!(fired.line_id.starts_with("remain-50m"));
        director.note_finished();
        director.cooldown_s = 0.0;
        input.paused = true;
        assert!(director.tick(&input, 0.0).is_none());
        input.paused = false;
        let after = director.tick(&input, 300.0);
        assert!(
            after.is_none()
                || !after
                    .as_ref()
                    .is_some_and(|speak| speak.line_id.starts_with("remain-50m")),
            "remain mark should stay fired across pause"
        );
    }

    #[test]
    fn new_ride_speaks_course_start_again() {
        let mut director = Director::new(14);
        let mut input = riding_input();
        let first = director.tick(&input, 0.0).expect("first course start");
        assert!(first.line_id.starts_with("course-start"));
        director.note_finished();
        input.riding = false;
        assert!(director.tick(&input, 0.0).is_none());
        input.riding = true;
        let second = director.tick(&input, 0.0).expect("second course start");
        assert!(second.line_id.starts_with("course-start"));
    }

    #[test]
    fn no_immediate_line_repeat() {
        let mut director = Director::new(99);
        let input = riding_input();
        director.tick(&input, 0.0);
        director.note_finished();
        let first = director.tick(&input, 300.0).expect("keep going").line_id;
        assert!(first.starts_with("keep-going"));
        director.note_finished();
        let second = director
            .tick(&input, 300.0)
            .expect("keep going again")
            .line_id;
        assert_ne!(first, second);
    }

    #[test]
    fn catalog_ids_match_json() {
        let json: serde_json::Value = serde_json::from_str(include_str!(
            "../../../godot/assets/sfx/voice/voice-cues.json"
        ))
        .expect("json");
        let cues = json["cues"].as_object().expect("cues object");
        for cue in all_cues() {
            let key = cue_json_key(cue);
            let entry = cues.get(key).unwrap_or_else(|| panic!("missing cue {key}"));
            let ids: Vec<String> = entry["lines"]
                .as_array()
                .expect("lines")
                .iter()
                .map(|line| line["id"].as_str().expect("id").to_owned())
                .collect();
            let table: Vec<&str> = cue.lines().to_vec();
            assert_eq!(ids.len(), table.len(), "{key} line count");
            for (a, b) in ids.iter().zip(table.iter()) {
                assert_eq!(a, *b, "{key}");
            }
        }
    }

    fn all_cues() -> [Cue; 23] {
        [
            Cue::CourseStart,
            Cue::CourseEnd,
            Cue::ClimbStart,
            Cue::ClimbEnd,
            Cue::SprintStart,
            Cue::SprintEnd,
            Cue::PersonalRecord,
            Cue::PersonalRecordMissed,
            Cue::GhostBeaten,
            Cue::KeepGoing,
            Cue::CadenceDrop,
            Cue::Climb,
            Cue::ClimbSteep,
            Cue::Descent,
            Cue::Hairpin,
            Cue::WorkoutHard,
            Cue::WorkoutEasy,
            Cue::WorkoutSoon,
            Cue::WorkoutEnd,
            Cue::Remain2km,
            Cue::Remain1km,
            Cue::Remain500m,
            Cue::Remain50m,
        ]
    }

    fn cue_json_key(cue: Cue) -> &'static str {
        match cue {
            Cue::CourseStart => "course_start",
            Cue::CourseEnd => "course_end",
            Cue::ClimbStart => "climb_start",
            Cue::ClimbEnd => "climb_end",
            Cue::SprintStart => "sprint_start",
            Cue::SprintEnd => "sprint_end",
            Cue::PersonalRecord => "personal_record",
            Cue::PersonalRecordMissed => "personal_record_missed",
            Cue::GhostBeaten => "ghost_beaten",
            Cue::KeepGoing => "keep_going",
            Cue::CadenceDrop => "cadence_drop",
            Cue::Climb => "climb",
            Cue::ClimbSteep => "climb_steep",
            Cue::Descent => "descent",
            Cue::Hairpin => "hairpin",
            Cue::WorkoutHard => "workout_hard",
            Cue::WorkoutEasy => "workout_easy",
            Cue::WorkoutSoon => "workout_soon",
            Cue::WorkoutEnd => "workout_end",
            Cue::Remain2km => "remain_2km",
            Cue::Remain1km => "remain_1km",
            Cue::Remain500m => "remain_500m",
            Cue::Remain50m => "remain_50m",
        }
    }
}
