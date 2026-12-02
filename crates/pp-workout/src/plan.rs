//! Multi-week training plans and individualized supra-threshold scaling.

use crate::model::{Step, Workout};

/// One scheduled workout inside a [`TrainingPlan`].
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PlanSession {
    /// Week number, starting at 1.
    pub week: u8,
    /// Day within the week, starting at 1 (Monday-style ordering).
    pub day_in_week: u8,
    /// Id of a built-in or imported workout.
    pub workout_id: &'static str,
    /// Short label for the session focus.
    pub focus: &'static str,
}

/// A fixed multi-week schedule of workouts.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct TrainingPlan {
    /// Stable id used in progress tracking.
    pub id: &'static str,
    /// Title shown in the plan list.
    pub name: &'static str,
    /// One or two sentences describing the block.
    pub summary: &'static str,
    /// Length of the plan in weeks.
    pub weeks: u8,
    /// Sessions in calendar order.
    pub sessions: &'static [PlanSession],
}

/// Which sessions in a plan the rider has finished.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct PlanProgress {
    /// Matches [`TrainingPlan::id`].
    pub plan_id: String,
    /// Indices into [`TrainingPlan::sessions`], sorted and deduplicated.
    pub completed: Vec<usize>,
}

impl PlanProgress {
    /// First session index not yet in [`Self::completed`].
    #[must_use]
    pub fn next_session<'a>(&self, plan: &'a TrainingPlan) -> Option<(usize, &'a PlanSession)> {
        plan.sessions
            .iter()
            .enumerate()
            .find(|(index, _)| !self.completed.contains(index))
    }

    /// Record a finished session. Duplicate marks are ignored; order is kept sorted.
    pub fn mark_completed(&mut self, index: usize) {
        if self.completed.contains(&index) {
            return;
        }
        self.completed.push(index);
        self.completed.sort_unstable();
        self.completed.dedup();
    }

    /// Share of sessions finished, from `0.0` through `1.0`.
    #[must_use]
    pub fn completion_fraction(&self, plan: &TrainingPlan) -> f32 {
        if plan.sessions.is_empty() {
            return 1.0;
        }
        self.completed.len() as f32 / plan.sessions.len() as f32
    }

    /// `true` when every session index is in [`Self::completed`].
    #[must_use]
    pub fn is_complete(&self, plan: &TrainingPlan) -> bool {
        plan.sessions
            .iter()
            .enumerate()
            .all(|(index, _)| self.completed.contains(&index))
    }
}

/// Every built-in four-week plan, in list order.
#[must_use]
pub fn builtin_plans() -> &'static [TrainingPlan] {
    static PLANS: [TrainingPlan; 4] = [
        base_builder_plan(),
        alpine_climber_plan(),
        ftp_booster_plan(),
        sprint_punch_plan(),
    ];
    &PLANS
}

/// Look up a built-in plan by id.
#[must_use]
pub fn find_plan(id: &str) -> Option<&'static TrainingPlan> {
    builtin_plans().iter().find(|plan| plan.id == id)
}

const fn session(
    week: u8,
    day_in_week: u8,
    workout_id: &'static str,
    focus: &'static str,
) -> PlanSession {
    PlanSession {
        week,
        day_in_week,
        workout_id,
        focus,
    }
}

const BASE_BUILDER_SESSIONS: &[PlanSession] = &[
    session(1, 1, "easy-spin", "Active recovery"),
    session(1, 3, "endurance-20", "Aerobic base"),
    session(1, 5, "easy-spin", "Cadence"),
    session(1, 7, "endurance-base-90", "Long aerobic"),
    session(2, 2, "endurance-20", "Endurance"),
    session(2, 4, "sweet-spot-3x10", "Tempo"),
    session(2, 6, "easy-spin", "Recovery"),
    session(3, 1, "endurance-base-90", "Volume"),
    session(3, 3, "sweet-spot-3x10", "Sweet spot"),
    session(3, 5, "threshold-2x20", "Threshold touch"),
    session(3, 7, "easy-spin", "Absorb"),
    session(4, 2, "easy-spin", "Unload"),
    session(4, 5, "endurance-20", "Re-test prep"),
    session(4, 7, "ramp-test", "FTP check"),
];

const fn base_builder_plan() -> TrainingPlan {
    TrainingPlan {
        id: "base-builder",
        name: "Base Builder",
        summary: "Four weeks building aerobic endurance, cadence, and tempo before a recovery week and FTP check.",
        weeks: 4,
        sessions: BASE_BUILDER_SESSIONS,
    }
}

const ALPINE_CLIMBER_SESSIONS: &[PlanSession] = &[
    session(1, 1, "easy-spin", "Opener"),
    session(1, 3, "sweet-spot-3x10", "Climbing tempo"),
    session(1, 6, "climb-pyramid", "Climb repeats"),
    session(2, 2, "endurance-20", "Aerobic support"),
    session(2, 4, "sweet-spot-3x10", "Sweet spot"),
    session(2, 6, "threshold-2x20", "Threshold"),
    session(3, 1, "climb-pyramid", "Climb endurance"),
    session(3, 3, "over-unders", "Surges"),
    session(3, 5, "threshold-2x20", "Hold FTP"),
    session(3, 7, "easy-spin", "Recovery"),
    session(4, 2, "easy-spin", "Unload"),
    session(4, 4, "endurance-20", "Active rest"),
    session(4, 7, "ramp-test", "FTP check"),
];

const fn alpine_climber_plan() -> TrainingPlan {
    TrainingPlan {
        id: "alpine-climber",
        name: "Alpine Climber",
        summary: "Sweet spot, threshold, and climb-specific endurance for sustained uphill efforts.",
        weeks: 4,
        sessions: ALPINE_CLIMBER_SESSIONS,
    }
}

const FTP_BOOSTER_SESSIONS: &[PlanSession] = &[
    session(1, 1, "ramp-test", "Baseline FTP"),
    session(1, 3, "sweet-spot-3x10", "Sweet spot"),
    session(1, 6, "endurance-20", "Recovery volume"),
    session(2, 2, "sweet-spot-3x10", "Sweet spot"),
    session(2, 4, "over-unders", "Muscular endurance"),
    session(2, 7, "easy-spin", "Absorb"),
    session(3, 1, "over-unders-3x9", "Over-unders"),
    session(3, 3, "threshold-2x20", "Threshold"),
    session(3, 5, "over-unders", "Tune-up"),
    session(3, 7, "easy-spin", "Recovery"),
    session(4, 2, "easy-spin", "Unload"),
    session(4, 5, "endurance-20", "Open legs"),
    session(4, 7, "ramp-test", "Re-test FTP"),
];

const fn ftp_booster_plan() -> TrainingPlan {
    TrainingPlan {
        id: "ftp-booster",
        name: "FTP Booster",
        summary: "Ramp test, progressive sweet spot and over-unders, then threshold work and a final re-test.",
        weeks: 4,
        sessions: FTP_BOOSTER_SESSIONS,
    }
}

const SPRINT_PUNCH_SESSIONS: &[PlanSession] = &[
    session(1, 1, "easy-spin", "Opener"),
    session(1, 3, "micro-bursts-30-30", "Anaerobic"),
    session(1, 6, "vo2-5x3", "VO2 intro"),
    session(2, 2, "thirties", "30/30s"),
    session(2, 4, "vo2max-4x4", "VO2 blocks"),
    session(2, 6, "endurance-20", "Aerobic buffer"),
    session(3, 1, "sprints", "Neuromuscular"),
    session(3, 3, "pyramid", "Variable VO2"),
    session(3, 5, "micro-bursts-30-30", "Punch"),
    session(3, 7, "easy-spin", "Recovery"),
    session(4, 2, "easy-spin", "Unload"),
    session(4, 4, "endurance-20", "Spin out"),
    session(4, 7, "sprints", "Sharp legs"),
];

const fn sprint_punch_plan() -> TrainingPlan {
    TrainingPlan {
        id: "sprint-punch",
        name: "Sprint & Punch",
        summary: "Short VO2, anaerobic bursts, and sprints with a light fourth week to stay fresh.",
        weeks: 4,
        sessions: SPRINT_PUNCH_SESSIONS,
    }
}

/// Scale supra-threshold targets from the rider's peak power curve.
///
/// Ramp tests and sub-threshold work are unchanged. When `ftp_w` is missing or
/// invalid, the workout is returned unchanged.
#[must_use]
pub fn personalize_workout(
    workout: &Workout,
    ftp_w: f32,
    peak_5s_w: Option<f32>,
    peak_1m_w: Option<f32>,
    peak_5m_w: Option<f32>,
) -> Workout {
    if workout.ramp_test || ftp_w <= 0.0 || !ftp_w.is_finite() {
        return workout.clone();
    }
    let mut out = workout.clone();
    for step in &mut out.steps {
        match step {
            Step::Steady(steady) => {
                steady.power = scale_fraction(
                    steady.power,
                    steady.duration_s,
                    ftp_w,
                    peak_5s_w,
                    peak_1m_w,
                    peak_5m_w,
                );
            }
            Step::Intervals(intervals) => {
                if intervals.on_power > 1.05 {
                    intervals.on_power = scale_fraction(
                        intervals.on_power,
                        intervals.on_s,
                        ftp_w,
                        peak_5s_w,
                        peak_1m_w,
                        peak_5m_w,
                    );
                }
            }
            Step::Warmup(_)
            | Step::Cooldown(_)
            | Step::Ramp(_)
            | Step::FreeRide(_)
            | Step::MaxEffort(_) => {}
        }
    }
    out
}

fn scale_fraction(
    original: f32,
    duration_s: f32,
    ftp_w: f32,
    peak_5s_w: Option<f32>,
    peak_1m_w: Option<f32>,
    peak_5m_w: Option<f32>,
) -> f32 {
    if original <= 1.05 || duration_s <= 0.0 || !duration_s.is_finite() {
        return original;
    }
    let scaled = if duration_s <= 20.0 {
        peak_5s_w
            .filter(|peak| *peak > ftp_w)
            .map(|peak| ideal_fraction(0.80, peak, ftp_w))
    } else if duration_s <= 90.0 {
        peak_1m_w
            .filter(|peak| *peak > ftp_w)
            .map(|peak| ideal_fraction(0.90, peak, ftp_w))
    } else if duration_s <= 360.0 {
        peak_5m_w
            .filter(|peak| *peak > ftp_w)
            .map(|peak| ideal_fraction(0.95, peak, ftp_w))
    } else {
        None
    };
    match scaled {
        Some(ideal) => clamp_to_band(ideal, original),
        None => original,
    }
}

fn ideal_fraction(weight: f32, peak_w: f32, ftp_w: f32) -> f32 {
    weight * peak_w / ftp_w
}

fn clamp_to_band(ideal: f32, original: f32) -> f32 {
    let low = original * 0.85;
    let high = original * 1.25;
    ideal.clamp(low, high)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::library::Library;
    use crate::model::{IntervalStep, OpenStep, RampStep, SteadyStep};

    #[test]
    fn every_plan_workout_exists_in_the_builtin_library() {
        let ids: std::collections::HashSet<String> = Library::builtin()
            .workouts
            .into_iter()
            .map(|workout| workout.id)
            .collect();
        for plan in builtin_plans() {
            for session in plan.sessions {
                assert!(
                    ids.contains(session.workout_id),
                    "plan {} references missing workout {}",
                    plan.id,
                    session.workout_id
                );
            }
        }
    }

    #[test]
    fn plan_progress_advances_and_completes() {
        let plan = find_plan("base-builder").expect("base builder");
        let mut progress = PlanProgress {
            plan_id: plan.id.to_owned(),
            completed: Vec::new(),
        };
        assert!(!progress.is_complete(plan));
        assert_eq!(progress.completion_fraction(plan), 0.0);
        let (first, session) = progress.next_session(plan).expect("first session");
        assert_eq!(first, 0);
        assert_eq!(session.workout_id, "easy-spin");

        for index in 0..plan.sessions.len() {
            let (next_index, _) = progress.next_session(plan).expect("next");
            assert_eq!(next_index, index);
            progress.mark_completed(index);
            progress.mark_completed(index);
        }
        assert!(progress.is_complete(plan));
        assert_eq!(progress.completion_fraction(plan), 1.0);
        assert!(progress.next_session(plan).is_none());
        assert_eq!(progress.completed.len(), plan.sessions.len());
    }

    fn sprint_workout() -> Workout {
        Workout {
            id: "t-sprint".to_owned(),
            name: "T".to_owned(),
            description: String::new(),
            steps: vec![
                Step::Steady(SteadyStep {
                    duration_s: 600.0,
                    power: 0.60,
                    cadence_rpm: None,
                    cues: Vec::new(),
                    label: Some("Endurance".to_owned()),
                }),
                Step::Intervals(IntervalStep {
                    repeat: 4,
                    on_s: 15.0,
                    off_s: 120.0,
                    on_power: 2.00,
                    off_power: 0.50,
                    on_cadence: None,
                    off_cadence: None,
                    cues: Vec::new(),
                    on_label: None,
                    off_label: None,
                }),
            ],
            ramp_test: false,
        }
    }

    #[test]
    fn personalize_leaves_ramp_tests_and_endurance_unchanged() {
        let ramp = Library::builtin()
            .workouts
            .into_iter()
            .find(|workout| workout.id == "ramp-test")
            .expect("ramp");
        let unchanged = personalize_workout(&ramp, 250.0, Some(1_200.0), Some(600.0), Some(350.0));
        assert_eq!(unchanged, ramp);

        let base = sprint_workout();
        let tailored = personalize_workout(&base, 250.0, None, None, None);
        assert_eq!(tailored.steps[0], base.steps[0]);
        let steady = match &tailored.steps[0] {
            Step::Steady(step) => step.power,
            _ => panic!("steady"),
        };
        assert!((steady - 0.60).abs() < 1e-6);

        let threshold_only = Workout {
            id: "t-th".to_owned(),
            name: "T".to_owned(),
            description: String::new(),
            steps: vec![Step::Steady(SteadyStep {
                duration_s: 1_200.0,
                power: 1.00,
                cadence_rpm: None,
                cues: Vec::new(),
                label: None,
            })],
            ramp_test: false,
        };
        let th = personalize_workout(
            &threshold_only,
            250.0,
            Some(1_500.0),
            Some(700.0),
            Some(400.0),
        );
        assert_eq!(th, threshold_only);
    }

    #[test]
    fn personalize_raises_sprints_for_a_sprinter_and_lowers_for_a_climber() {
        let base = sprint_workout();
        let ftp = 250.0_f32;

        let sprinter = personalize_workout(&base, ftp, Some(1_200.0), Some(700.0), Some(400.0));
        let on_spr = interval_on_power(&sprinter);
        assert!(on_spr > 2.00);
        assert!((on_spr - 2.50).abs() < 1e-4);

        let climber = personalize_workout(&base, ftp, Some(500.0), Some(400.0), Some(320.0));
        let on_climb = interval_on_power(&climber);
        assert!(on_climb < 2.00);
        assert!((on_climb - 1.70).abs() < 1e-4);
    }

    #[test]
    fn personalize_respects_the_safety_clamp() {
        let workout = Workout {
            id: "t-clamp".to_owned(),
            name: "T".to_owned(),
            description: String::new(),
            steps: vec![Step::Intervals(IntervalStep {
                repeat: 1,
                on_s: 15.0,
                off_s: 60.0,
                on_power: 2.00,
                off_power: 0.50,
                on_cadence: None,
                off_cadence: None,
                cues: Vec::new(),
                on_label: None,
                off_label: None,
            })],
            ramp_test: false,
        };
        let ftp = 200.0_f32;
        let extreme = personalize_workout(&workout, ftp, Some(2_000.0), None, None);
        let on = interval_on_power(&extreme);
        assert!((on - 2.50).abs() < 1e-4);

        let mild = personalize_workout(&workout, ftp, Some(410.0), None, None);
        let on_mild = interval_on_power(&mild);
        assert!((on_mild - 1.70).abs() < 1e-4);
    }

    #[test]
    fn personalize_does_not_touch_recovery_intervals_or_ramps() {
        let workout = Workout {
            id: "t-mix".to_owned(),
            name: "T".to_owned(),
            description: String::new(),
            steps: vec![
                Step::Warmup(RampStep {
                    duration_s: 300.0,
                    power_low: 0.40,
                    power_high: 0.70,
                    cadence_rpm: None,
                    cues: Vec::new(),
                }),
                Step::Intervals(IntervalStep {
                    repeat: 2,
                    on_s: 180.0,
                    off_s: 180.0,
                    on_power: 1.20,
                    off_power: 0.50,
                    on_cadence: None,
                    off_cadence: None,
                    cues: Vec::new(),
                    on_label: None,
                    off_label: None,
                }),
                Step::FreeRide(OpenStep {
                    duration_s: 60.0,
                    cues: Vec::new(),
                    show_power: None,
                }),
            ],
            ramp_test: false,
        };
        let before_off = match &workout.steps[1] {
            Step::Intervals(step) => step.off_power,
            _ => panic!("intervals"),
        };
        let tailored = personalize_workout(&workout, 250.0, Some(900.0), Some(500.0), Some(340.0));
        let warmup = match &tailored.steps[0] {
            Step::Warmup(step) => (step.power_low, step.power_high),
            _ => panic!("warmup"),
        };
        assert!((warmup.0 - 0.40).abs() < 1e-6);
        assert!((warmup.1 - 0.70).abs() < 1e-6);
        let off = match &tailored.steps[1] {
            Step::Intervals(step) => step.off_power,
            _ => panic!("intervals"),
        };
        assert_eq!(off, before_off);
    }

    fn interval_on_power(workout: &Workout) -> f32 {
        match workout
            .steps
            .iter()
            .find(|step| matches!(step, Step::Intervals(_)))
        {
            Some(Step::Intervals(step)) => step.on_power,
            _ => panic!("intervals"),
        }
    }
}
