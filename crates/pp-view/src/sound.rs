//! Ride audio levels. No Godot types: the player node applies the mix.
//!
//! Each layer has a target loudness and pitch from the ride, then a short
//! slew so nothing clicks when a threshold is crossed. The freewheel is the
//! coasting rule: rolling faster than a walk, with the legs quiet, and it
//! fades in and out over a fifth of a second.

/// How long a layer takes to fade between silent and full, in seconds.
pub const FADE_SECS: f32 = 0.2;
/// Speed, in m/s, above which coasting may begin. A walk is about 1.4.
pub const COAST_SPEED_ON: f32 = 2.0;
/// Speed, in m/s, below which coasting ends.
pub const COAST_SPEED_OFF: f32 = 1.3;
/// Cadence, in rpm, at or above which the legs are clearly turning.
pub const COAST_CADENCE_OFF: f32 = 18.0;
/// Cadence, in rpm, below which the cranks count as stopped.
pub const COAST_CADENCE_ON: f32 = 8.0;
/// Power, in watts, at or above which the rider is pushing.
pub const COAST_POWER_OFF: f32 = 20.0;
/// Power, in watts, below which the rider is not driving the chain.
pub const COAST_POWER_ON: f32 = 8.0;
/// Wind in the ears starts here, in m/s. 30 km/h.
pub const WIND_RUSH_MPS: f32 = 30.0 / 3.6;

/// Which landscape the ambience follows.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Ambience {
    /// Birds, a light breeze, a distant bell, a stream.
    Alpine,
    /// Dry wind, insects, and a hawk when a recording is loaded.
    Desert,
    /// Humid canopy and wildlife loops; same bed layout as alpine, no cowbell.
    Tropical,
}

/// Mix curve for the two bed loops. New beds add clip ids, not enum arms.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BedProfile {
    /// `extra_loop` is treated as birds; `wind_loop` as open breeze.
    Alpine,
    /// `wind_loop` as desert wind; `extra_loop` as insects.
    Desert,
    /// Same two-loop layout as alpine; scheduled cowbell is off.
    Tropical,
}

/// Loop stems from [`Theme::audio`](pp_theme::Theme::audio) (`wind_loop`, `extra_loop`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct AmbienceBed {
    /// Level layout and scheduled one-shots (alpine cowbell, desert hawk).
    pub profile: BedProfile,
    /// Clip id for the wind / breeze layer, without `.ogg`.
    pub wind_loop_id: String,
    /// Clip id for the birds / insects layer, without `.ogg`.
    pub extra_loop_id: String,
}

impl AmbienceBed {
    /// Built-in stems for [`Ambience`]. Used when loop overrides on [`RideInput`] are empty.
    #[must_use]
    pub fn from_ambience(theme: Ambience) -> Self {
        match theme {
            Ambience::Alpine => Self {
                profile: BedProfile::Alpine,
                wind_loop_id: "alpine-breeze".to_string(),
                extra_loop_id: "alpine-birds".to_string(),
            },
            Ambience::Desert => Self {
                profile: BedProfile::Desert,
                wind_loop_id: "desert-wind".to_string(),
                extra_loop_id: "desert-insects".to_string(),
            },
            Ambience::Tropical => Self {
                profile: BedProfile::Tropical,
                wind_loop_id: "jungle-canopy".to_string(),
                extra_loop_id: "jungle-wildlife".to_string(),
            },
        }
    }
}

/// Mix bed from [`pp_theme::Theme::audio`].
///
/// Reads `audio.ambience`: `"desert"`, `"tropical"`, and `"alpine"` pick the
/// matching bed. An empty or unknown id defaults to [`Ambience::Alpine`].
#[must_use]
pub fn ambience_for_theme(theme: &pp_theme::Theme) -> Ambience {
    ambience_from_audio(&theme.audio.ambience)
}

/// Loop ids and mix profile from `Theme.audio`.
#[must_use]
pub fn bed_for_theme(theme: &pp_theme::Theme) -> AmbienceBed {
    let profile = bed_profile_from_ambience_id(&theme.audio.ambience);
    let fallback = AmbienceBed::from_ambience(ambience_from_audio(&theme.audio.ambience));
    AmbienceBed {
        profile,
        wind_loop_id: non_empty_clip_id(&theme.audio.wind_loop, &fallback.wind_loop_id),
        extra_loop_id: non_empty_clip_id(&theme.audio.extra_loop, &fallback.extra_loop_id),
    }
}

/// Map a theme-pack `audio.ambience` id onto [`Ambience`].
#[must_use]
pub fn ambience_from_audio(ambience: &str) -> Ambience {
    match ambience {
        "desert" => Ambience::Desert,
        "tropical" => Ambience::Tropical,
        _ => Ambience::Alpine,
    }
}

/// Mix layout from `audio.ambience`. Unknown ids use the alpine curve.
#[must_use]
pub fn bed_profile_from_ambience_id(ambience: &str) -> BedProfile {
    match ambience {
        "desert" => BedProfile::Desert,
        "tropical" => BedProfile::Tropical,
        _ => BedProfile::Alpine,
    }
}

/// Apply `Theme.audio` loop overrides onto a [`RideInput`].
pub fn apply_theme_audio(input: &mut RideInput, theme: &pp_theme::Theme) {
    let bed = bed_for_theme(theme);
    input.theme = ambience_from_audio(&theme.audio.ambience);
    input.wind_loop_id = bed.wind_loop_id;
    input.extra_loop_id = bed.extra_loop_id;
}

fn effective_bed(input: &RideInput) -> AmbienceBed {
    let mut bed = AmbienceBed::from_ambience(input.theme);
    if !input.wind_loop_id.is_empty() {
        bed.wind_loop_id = input.wind_loop_id.clone();
    }
    if !input.extra_loop_id.is_empty() {
        bed.extra_loop_id = input.extra_loop_id.clone();
    }
    bed
}

fn non_empty_clip_id(id: &str, fallback: &str) -> String {
    let trimmed = id.trim();
    if trimmed.is_empty() {
        fallback.to_string()
    } else {
        trimmed.to_string()
    }
}

/// What the player can start.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Clip {
    /// Alpine birdsong loop.
    AlpineBirds,
    /// Alpine breeze loop.
    AlpineBreeze,
    /// Desert wind loop.
    DesertWind,
    /// Desert insect loop.
    DesertInsects,
    /// Freewheel clicks while coasting.
    Ratchet,
    /// Air in the ears at speed.
    WindRush,
    /// The rider breathing.
    Breath,
    /// One distant cowbell.
    Cowbell,
    /// A short stretch of stream.
    Stream,
    /// A hawk, when the file was found. Playback skips a missing file.
    Hawk,
    /// Fish collected. Pitch rises with the combo.
    Fish,
    /// Golden fish.
    FishGold,
    /// The combo ended.
    ComboBreak,
    /// A powerup was awarded.
    PowerupAward,
    /// A powerup started.
    PowerupOn,
    /// A powerup ran out.
    PowerupOff,
    /// A segment was entered.
    SegmentEnter,
    /// A segment was finished, and it was not a record.
    SegmentFinish,
    /// A segment record.
    Record,
    /// The ghost was beaten.
    Ghost,
    /// A badge was earned.
    Badge,
    /// Lap completed.
    LapBell,
    /// The ride started.
    RideStart,
    /// The ride was paused.
    Pause,
    /// The ride was saved.
    RideSaved,
    /// The menu highlight moved.
    UiMove,
    /// The menu confirmed a row.
    UiSelect,
    /// The menu stepped back.
    UiBack,
    /// Roadside crowd cheer one-shot.
    CrowdCheer,
    /// Roadside crowd applause one-shot.
    CrowdApplause,
    /// Roadside spectator murmur loop.
    CrowdAmbience,
}

impl Clip {
    /// Every clip the game tries to load. Order is the index.
    pub const ALL: [Clip; 31] = [
        Clip::AlpineBirds,
        Clip::AlpineBreeze,
        Clip::DesertWind,
        Clip::DesertInsects,
        Clip::Ratchet,
        Clip::WindRush,
        Clip::Breath,
        Clip::Cowbell,
        Clip::Stream,
        Clip::Hawk,
        Clip::Fish,
        Clip::FishGold,
        Clip::ComboBreak,
        Clip::PowerupAward,
        Clip::PowerupOn,
        Clip::PowerupOff,
        Clip::SegmentEnter,
        Clip::SegmentFinish,
        Clip::Record,
        Clip::Ghost,
        Clip::Badge,
        Clip::LapBell,
        Clip::RideStart,
        Clip::Pause,
        Clip::RideSaved,
        Clip::UiMove,
        Clip::UiSelect,
        Clip::UiBack,
        Clip::CrowdCheer,
        Clip::CrowdApplause,
        Clip::CrowdAmbience,
    ];

    /// File name under `res://assets/sfx/`.
    #[must_use]
    pub fn file(self) -> &'static str {
        match self {
            Clip::AlpineBirds => "alpine-birds.ogg",
            Clip::AlpineBreeze => "alpine-breeze.ogg",
            Clip::DesertWind => "desert-wind.ogg",
            Clip::DesertInsects => "desert-insects.ogg",
            Clip::Ratchet => "ratchet.ogg",
            Clip::WindRush => "wind-rush.ogg",
            Clip::Breath => "breath.ogg",
            Clip::Cowbell => "cowbell.ogg",
            Clip::Stream => "stream.ogg",
            Clip::Hawk => "hawk.ogg",
            Clip::Fish => "fish.ogg",
            Clip::FishGold => "fish-gold.ogg",
            Clip::ComboBreak => "combo-break.ogg",
            Clip::PowerupAward => "powerup-award.ogg",
            Clip::PowerupOn => "powerup-on.ogg",
            Clip::PowerupOff => "powerup-off.ogg",
            Clip::SegmentEnter => "segment-enter.ogg",
            Clip::SegmentFinish => "segment-finish.ogg",
            Clip::Record => "record.ogg",
            Clip::Ghost => "ghost.ogg",
            Clip::Badge => "badge.ogg",
            Clip::LapBell => "lap-bell.ogg",
            Clip::RideStart => "ride-start.ogg",
            Clip::Pause => "pause.ogg",
            Clip::RideSaved => "ride-saved.ogg",
            Clip::UiMove => "ui-move.ogg",
            Clip::UiSelect => "ui-select.ogg",
            Clip::UiBack => "ui-back.ogg",
            Clip::CrowdCheer => "crowd-cheer.ogg",
            Clip::CrowdApplause => "crowd-applause.ogg",
            Clip::CrowdAmbience => "crowd-ambience.ogg",
        }
    }

    /// Loops stay up for the whole ride. One-shots play once.
    #[must_use]
    pub fn loops(self) -> bool {
        matches!(
            self,
            Clip::AlpineBirds
                | Clip::AlpineBreeze
                | Clip::DesertWind
                | Clip::DesertInsects
                | Clip::Ratchet
                | Clip::WindRush
                | Clip::Breath
                | Clip::Stream
                | Clip::CrowdAmbience
        )
    }

    /// Ambience bus, or the effects bus.
    #[must_use]
    pub fn ambient(self) -> bool {
        matches!(
            self,
            Clip::AlpineBirds
                | Clip::AlpineBreeze
                | Clip::DesertWind
                | Clip::DesertInsects
                | Clip::Cowbell
                | Clip::Stream
                | Clip::Hawk
                | Clip::CrowdCheer
                | Clip::CrowdApplause
                | Clip::CrowdAmbience
        )
    }

    /// A missing hawk is reported and skipped. Every other clip is required.
    #[must_use]
    pub fn required(self) -> bool {
        !matches!(self, Clip::Hawk)
    }
}

/// A continuous layer.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Layer {
    /// Alpine birds.
    Birds,
    /// Alpine breeze. Louder with height and grade.
    Breeze,
    /// Desert wind.
    DesertWind,
    /// Crickets or cicadas.
    Insects,
    /// Tyre and road. The recording may be absent; the level is still computed.
    Tyre,
    /// Drivetrain while pedalling. Same caveat as [`Layer::Tyre`].
    Drivetrain,
    /// Freewheel.
    Ratchet,
    /// Wind rush above 30 km/h.
    WindRush,
    /// Breathing.
    Breath,
    /// Running water under a bridge or crossing.
    Stream,
    /// Roadside spectators and finish-line crowds.
    Crowd,
}

const LAYER_COUNT: usize = Layer::ALL.len();

impl Layer {
    /// Draw order, and the index into a mix.
    pub const ALL: [Layer; 11] = [
        Layer::Birds,
        Layer::Breeze,
        Layer::DesertWind,
        Layer::Insects,
        Layer::Tyre,
        Layer::Drivetrain,
        Layer::Ratchet,
        Layer::WindRush,
        Layer::Breath,
        Layer::Stream,
        Layer::Crowd,
    ];

    /// Short name for the log line.
    #[must_use]
    pub fn name(self) -> &'static str {
        match self {
            Layer::Birds => "birds",
            Layer::Breeze => "breeze",
            Layer::DesertWind => "desert-wind",
            Layer::Insects => "insects",
            Layer::Tyre => "tyre",
            Layer::Drivetrain => "drivetrain",
            Layer::Ratchet => "ratchet",
            Layer::WindRush => "wind-rush",
            Layer::Breath => "breath",
            Layer::Stream => "stream",
            Layer::Crowd => "crowd",
        }
    }

    /// Clip for this layer, when a recording ships with the game.
    #[must_use]
    pub fn clip(self) -> Option<Clip> {
        match self {
            Layer::Birds => Some(Clip::AlpineBirds),
            Layer::Breeze => Some(Clip::AlpineBreeze),
            Layer::DesertWind => Some(Clip::DesertWind),
            Layer::Insects => Some(Clip::DesertInsects),
            Layer::Tyre => None,
            Layer::Drivetrain => None,
            Layer::Ratchet => Some(Clip::Ratchet),
            Layer::WindRush => Some(Clip::WindRush),
            Layer::Breath => Some(Clip::Breath),
            Layer::Stream => Some(Clip::Stream),
            Layer::Crowd => Some(Clip::CrowdAmbience),
        }
    }

    fn index(self) -> usize {
        self as usize
    }
}

/// Something that just happened.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SoundEvent {
    /// A fish was collected.
    Fish {
        /// Golden fish use a different clip.
        golden: bool,
        /// Combo length, including this fish.
        combo: u32,
    },
    /// The combo reset.
    ComboBroken,
    /// A powerup landed in the slot.
    PowerupAwarded,
    /// The rider started the held powerup.
    PowerupActivated,
    /// A powerup's time ran out.
    PowerupExpired,
    /// A segment start line.
    SegmentEntered,
    /// A segment finish. `record` picks the record clip.
    SegmentFinished {
        /// This finish beat the stored best.
        record: bool,
    },
    /// The first lap beat the ghost.
    GhostBeaten,
    /// A badge was earned.
    BadgeEarned,
    /// A lap was completed.
    LapCompleted,
    /// The ride file was written.
    RideSaved,
    /// The highlight moved.
    MenuMove,
    /// A row was confirmed.
    MenuSelect,
    /// The menu stepped back.
    MenuBack,
}

/// One frame of the ride, already gathered by the game.
#[derive(Clone, Debug, PartialEq)]
pub struct RideInput {
    /// Game speed, in meters per second.
    pub speed_mps: f32,
    /// Cadence. `None` when the sensor is not reporting.
    pub cadence_rpm: Option<f32>,
    /// Power, in watts.
    pub power_w: f32,
    /// Coggan zone, 1 to 7, as the HUD already shows it.
    pub zone: u8,
    /// Heart rate, when a strap is connected.
    pub heart_bpm: Option<u8>,
    /// Grade, in percent. Positive is uphill.
    pub grade_pct: f32,
    /// Elevation above the course datum, in meters.
    pub elevation_m: f32,
    /// Mix bed profile. [`ambience_for_theme`] fills this from `Theme.audio`.
    ///
    /// Loop stems come from [`AmbienceBed::from_ambience`] until the Godot caller
    /// passes overrides via [`Self::wind_loop_id`] and [`Self::extra_loop_id`].
    pub theme: Ambience,
    /// Theme `audio.wind_loop` stem. Empty keeps the [`Self::theme`] default.
    pub wind_loop_id: String,
    /// Theme `audio.extra_loop` stem. Empty keeps the [`Self::theme`] default.
    pub extra_loop_id: String,
    /// On the road, including the pause menu over a ride.
    pub riding: bool,
    /// Pause, the end-ride confirm, or the settings page.
    pub paused: bool,
    /// The rider-breathing setting.
    pub breathing: bool,
    /// Nearest water crossing, 0 (far) to 1 (on the bridge).
    pub water_proximity: f32,
    /// Nearest roadside crowd, 0 (far) to 1 (beside the fans).
    pub crowd_proximity: f32,
}

/// Target the player should be at, after smoothing.
#[derive(Clone, Debug, PartialEq)]
pub struct LayerOut {
    /// Which layer.
    pub layer: Layer,
    /// Linear loudness, 0 to 1, before the bus slider.
    pub level: f32,
    /// Playback rate.
    pub pitch: f32,
    /// Theme `wind_loop` / `extra_loop` stem for this bed layer, without `.ogg`.
    pub loop_clip_id: Option<String>,
}

/// One sound to start this frame.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Cue {
    /// Which file.
    pub clip: Clip,
    /// Linear loudness, 0 to 1.
    pub gain: f32,
    /// Playback rate. Fish rises with the combo.
    pub pitch: f32,
}

/// The frame's mix. Cues are the ones that should start now.
#[derive(Clone, Debug, PartialEq)]
pub struct Mix {
    layers: [LayerOut; LAYER_COUNT],
    cues: [Option<Cue>; 4],
    /// How many of [`Self::cues`] are filled.
    cue_count: usize,
    /// The coasting gate, after hysteresis. The ratchet level lags this.
    coasting: bool,
}

impl Mix {
    /// One layer.
    #[must_use]
    pub fn layer(&self, layer: Layer) -> LayerOut {
        self.layers[layer.index()].clone()
    }

    /// One-shots and stingers for this frame.
    #[must_use]
    pub fn cues(&self) -> &[Option<Cue>] {
        &self.cues[..self.cue_count]
    }

    /// The freewheel gate. The audible level fades toward this.
    #[must_use]
    pub fn coasting(&self) -> bool {
        self.coasting
    }
}

/// Maps the ride to a mix. The same seed schedules the same one-shots.
#[derive(Clone, Debug)]
pub struct Director {
    levels: [f32; LAYER_COUNT],
    pitches: [f32; LAYER_COUNT],
    coasting: bool,
    was_riding: bool,
    was_paused: bool,
    rng: u64,
    /// Cowbell and hawk. Seconds until the next try.
    wait: [f32; 2],
    crowd_cheer_cooldown: f32,
    crowd_cheer_alt: u32,
    pending: [Option<Cue>; 8],
    pending_len: usize,
}

impl Director {
    /// Start silent. `seed` picks the ambience one-shots.
    #[must_use]
    pub fn new(seed: u64) -> Self {
        let mut rng = seed | 1;
        let wait = [
            interval(&mut rng, 12.0, 28.0),
            interval(&mut rng, 16.0, 32.0),
        ];
        Self {
            levels: [0.0; LAYER_COUNT],
            pitches: [1.0; LAYER_COUNT],
            coasting: false,
            was_riding: false,
            was_paused: false,
            rng,
            wait,
            crowd_cheer_cooldown: 0.0,
            crowd_cheer_alt: 0,
            pending: [None; 8],
            pending_len: 0,
        }
    }

    /// Queue a stinger. A full queue drops the oldest.
    pub fn push(&mut self, event: SoundEvent) {
        self.enqueue(cue_for(event));
        if matches!(
            event,
            SoundEvent::SegmentFinished { .. } | SoundEvent::LapCompleted
        ) && self.crowd_cheer_cooldown <= 6.0
        {
            self.crowd_cheer_cooldown = 12.0;
            self.enqueue(Cue {
                clip: Clip::CrowdCheer,
                gain: 0.62,
                pitch: 1.0,
            });
        }
    }

    /// Advance one frame.
    pub fn step(&mut self, input: &RideInput, dt: f32) -> Mix {
        let dt = if dt.is_finite() {
            dt.clamp(0.0, 0.1)
        } else {
            0.0
        };
        self.update_coast(input);
        self.edges(input);
        self.schedule(input, dt);
        let targets = targets(input, self.coasting);
        for (index, target) in targets.iter().enumerate() {
            self.levels[index] = slew(self.levels[index], target.level, dt, FADE_SECS);
            self.pitches[index] = slew(self.pitches[index], target.pitch, dt, FADE_SECS);
        }
        let mut layers = std::array::from_fn(|index| LayerOut {
            layer: Layer::ALL[index],
            level: 0.0,
            pitch: 1.0,
            loop_clip_id: None,
        });
        for (index, layer) in Layer::ALL.iter().enumerate() {
            layers[index] = LayerOut {
                layer: *layer,
                level: self.levels[index],
                pitch: self.pitches[index],
                loop_clip_id: targets[index].loop_clip_id.clone(),
            };
        }
        let mut cues = [None; 4];
        let mut cue_count = 0;
        while cue_count < cues.len() {
            let Some(cue) = self.pop_cue() else {
                break;
            };
            cues[cue_count] = Some(cue);
            cue_count += 1;
        }
        Mix {
            layers,
            cues,
            cue_count,
            coasting: self.coasting,
        }
    }

    /// The gate, for tests and the log.
    #[must_use]
    pub fn coasting(&self) -> bool {
        self.coasting
    }

    fn update_coast(&mut self, input: &RideInput) {
        let speed = finite(input.speed_mps).max(0.0);
        let power = finite(input.power_w).max(0.0);
        let cadence = input.cadence_rpm.filter(|rpm| rpm.is_finite());
        let rolling = if self.coasting {
            speed >= COAST_SPEED_OFF
        } else {
            speed > COAST_SPEED_ON
        };
        // Unknown cadence is not "near zero": only the watts decide then.
        let quiet = match cadence {
            Some(rpm) if self.coasting => rpm < COAST_CADENCE_OFF || power < COAST_POWER_OFF,
            Some(rpm) => rpm < COAST_CADENCE_ON || power < COAST_POWER_ON,
            None if self.coasting => power < COAST_POWER_OFF,
            None => power < COAST_POWER_ON,
        };
        // Leaving needs both the cranks and the power back, and the speed down
        // uses its own threshold. Entering needs either quiet legs or a soft
        // pedal, while already rolling.
        self.coasting = rolling && quiet;
    }

    fn edges(&mut self, input: &RideInput) {
        if input.riding && !self.was_riding {
            self.enqueue(Cue {
                clip: Clip::RideStart,
                gain: 0.7,
                pitch: 1.0,
            });
        }
        if input.paused && !self.was_paused && input.riding {
            self.enqueue(Cue {
                clip: Clip::Pause,
                gain: 0.55,
                pitch: 1.0,
            });
        }
        self.was_riding = input.riding;
        self.was_paused = input.paused;
    }

    fn schedule(&mut self, input: &RideInput, dt: f32) {
        let bed = effective_bed(input);
        let slots: [(Clip, BedProfile); 2] = [
            (Clip::Cowbell, BedProfile::Alpine),
            (Clip::Hawk, BedProfile::Desert),
        ];
        for (index, (clip, profile)) in slots.iter().enumerate() {
            self.wait[index] -= dt;
            if self.wait[index] > 0.0 {
                continue;
            }
            let (min, span) = match clip {
                Clip::Cowbell => (22.0, 36.0),
                _ => (24.0, 34.0),
            };
            self.wait[index] = interval(&mut self.rng, min, span);
            if bed.profile == *profile {
                self.enqueue(Cue {
                    clip: *clip,
                    gain: 0.45,
                    pitch: 1.0,
                });
            }
        }
        if input.riding && !input.paused {
            self.crowd_cheer_cooldown = (self.crowd_cheer_cooldown - dt).max(0.0);
            let crowd = finite(input.crowd_proximity).clamp(0.0, 1.0);
            if crowd >= 0.45 && self.crowd_cheer_cooldown <= 0.0 {
                let clip = if self.crowd_cheer_alt.is_multiple_of(2) {
                    Clip::CrowdCheer
                } else {
                    Clip::CrowdApplause
                };
                let pitch = 0.96 + (self.crowd_cheer_alt % 5) as f32 * 0.0225;
                self.crowd_cheer_alt = self.crowd_cheer_alt.wrapping_add(1);
                self.crowd_cheer_cooldown = 12.0;
                self.enqueue(Cue {
                    clip,
                    gain: (0.48 + 0.34 * crowd).min(0.85),
                    pitch,
                });
            }
        }
    }

    fn enqueue(&mut self, cue: Cue) {
        if self.pending_len == self.pending.len() {
            self.pending.copy_within(1.., 0);
            self.pending_len -= 1;
        }
        self.pending[self.pending_len] = Some(cue);
        self.pending_len += 1;
    }

    fn pop_cue(&mut self) -> Option<Cue> {
        if self.pending_len == 0 {
            return None;
        }
        let cue = self.pending[0].take();
        self.pending.copy_within(1.., 0);
        self.pending_len -= 1;
        cue
    }
}

/// Clip, gain, and pitch for one event. Fish pitch rises with the combo.
#[must_use]
pub fn cue_for(event: SoundEvent) -> Cue {
    match event {
        SoundEvent::Fish { golden, combo } => {
            let steps = combo.min(8) as f32;
            if golden {
                Cue {
                    clip: Clip::FishGold,
                    gain: 0.7,
                    pitch: 1.0 + steps * 0.04,
                }
            } else {
                Cue {
                    clip: Clip::Fish,
                    gain: 0.62,
                    pitch: 1.0 + steps * 0.06,
                }
            }
        }
        SoundEvent::ComboBroken => Cue {
            clip: Clip::ComboBreak,
            gain: 0.5,
            pitch: 1.0,
        },
        SoundEvent::PowerupAwarded => Cue {
            clip: Clip::PowerupAward,
            gain: 0.6,
            pitch: 1.0,
        },
        SoundEvent::PowerupActivated => Cue {
            clip: Clip::PowerupOn,
            gain: 0.62,
            pitch: 1.0,
        },
        SoundEvent::PowerupExpired => Cue {
            clip: Clip::PowerupOff,
            gain: 0.45,
            pitch: 1.0,
        },
        SoundEvent::SegmentEntered => Cue {
            clip: Clip::SegmentEnter,
            gain: 0.55,
            pitch: 1.0,
        },
        SoundEvent::SegmentFinished { record: true } => Cue {
            clip: Clip::Record,
            gain: 0.7,
            pitch: 1.0,
        },
        SoundEvent::SegmentFinished { record: false } => Cue {
            clip: Clip::SegmentFinish,
            gain: 0.6,
            pitch: 1.0,
        },
        SoundEvent::GhostBeaten => Cue {
            clip: Clip::Ghost,
            gain: 0.65,
            pitch: 1.0,
        },
        SoundEvent::BadgeEarned => Cue {
            clip: Clip::Badge,
            gain: 0.65,
            pitch: 1.0,
        },
        SoundEvent::LapCompleted => Cue {
            clip: Clip::LapBell,
            gain: 0.7,
            pitch: 1.0,
        },
        SoundEvent::RideSaved => Cue {
            clip: Clip::RideSaved,
            gain: 0.55,
            pitch: 1.0,
        },
        SoundEvent::MenuMove => Cue {
            clip: Clip::UiMove,
            gain: 0.35,
            pitch: 1.0,
        },
        SoundEvent::MenuSelect => Cue {
            clip: Clip::UiSelect,
            gain: 0.5,
            pitch: 1.0,
        },
        SoundEvent::MenuBack => Cue {
            clip: Clip::UiBack,
            gain: 0.4,
            pitch: 0.96,
        },
    }
}

/// Shortest horizontal distance to running water (crossing centre or river edge), metres.
#[must_use]
pub fn nearest_stream_distance_m(
    crossing_distance_m: f32,
    river_edge_distance_m: Option<f32>,
) -> f32 {
    let mut nearest = crossing_distance_m;
    if let Some(edge_m) = river_edge_distance_m.filter(|value| value.is_finite()) {
        nearest = nearest.min(edge_m.max(0.0));
    }
    nearest
}

/// Stream layer loudness from crossing and river-edge distances.
#[must_use]
pub fn stream_water_proximity(crossing_distance_m: f32, river_edge_distance_m: Option<f32>) -> f32 {
    water_proximity(nearest_stream_distance_m(
        crossing_distance_m,
        river_edge_distance_m,
    ))
}

/// Loudness from horizontal distance to the nearest crossing, metres.
#[must_use]
pub fn water_proximity(distance_m: f32) -> f32 {
    if !distance_m.is_finite() || distance_m >= 55.0 {
        return 0.0;
    }
    if distance_m <= 8.0 {
        return 1.0;
    }
    let t = (distance_m - 8.0) / (55.0 - 8.0);
    1.0 - t * t * (3.0 - 2.0 * t)
}

/// Loudness from horizontal distance to the nearest roadside crowd, metres.
#[must_use]
pub fn crowd_proximity(distance_m: f32) -> f32 {
    if !distance_m.is_finite() || distance_m >= 54.0 {
        return 0.0;
    }
    if distance_m <= 16.0 {
        return 1.0;
    }
    ((54.0 - distance_m) / (54.0 - 16.0)).clamp(0.0, 1.0)
}

/// How open the slope and the height are, from 0 to 1. Cheap on purpose.
#[must_use]
pub fn exposure(elevation_m: f32, grade_pct: f32) -> f32 {
    let height = (finite(elevation_m) / 180.0).clamp(0.0, 1.0);
    let slope = (finite(grade_pct).abs() / 10.0).clamp(0.0, 1.0);
    height * 0.65 + slope * 0.35
}

/// Scripted ride used by the capture: pedal, sprint, coast, pause.
#[derive(Clone, Debug)]
pub struct Demo {
    /// Seconds since the script started.
    pub t: f32,
    fish_sent: bool,
}

impl Demo {
    /// Start at the pedal.
    #[must_use]
    pub fn new() -> Self {
        Self {
            t: 0.0,
            fish_sent: false,
        }
    }

    /// The scripted state, and a fish once the coast has begun.
    pub fn advance(&mut self, dt: f32) -> (RideInput, Option<SoundEvent>) {
        let dt = if dt.is_finite() { dt.max(0.0) } else { 0.0 };
        let previous = self.t;
        self.t += dt;
        let event = if !self.fish_sent && previous < 5.2 && self.t >= 5.2 {
            self.fish_sent = true;
            Some(SoundEvent::Fish {
                golden: false,
                combo: 3,
            })
        } else {
            None
        };
        (demo_input(self.t), event)
    }
}

impl Default for Demo {
    fn default() -> Self {
        Self::new()
    }
}

/// The ride state at `t` seconds into [`Demo`].
#[must_use]
pub fn demo_input(t: f32) -> RideInput {
    if t < 2.5 {
        ride(6.0, Some(80.0), 160.0, 3, Some(130), 3.0, 40.0, false)
    } else if t < 4.5 {
        ride(11.0, Some(105.0), 420.0, 6, Some(168), 6.0, 90.0, false)
    } else if t < 7.5 {
        ride(14.0, Some(0.0), 0.0, 1, Some(150), -8.0, 140.0, false)
    } else {
        ride(0.0, Some(0.0), 0.0, 1, None, 0.0, 140.0, true)
    }
}

/// Length of [`Demo`], in seconds.
pub const DEMO_SECS: f32 = 9.0;

#[allow(clippy::too_many_arguments)]
fn ride(
    speed_mps: f32,
    cadence_rpm: Option<f32>,
    power_w: f32,
    zone: u8,
    heart_bpm: Option<u8>,
    grade_pct: f32,
    elevation_m: f32,
    paused: bool,
) -> RideInput {
    RideInput {
        speed_mps,
        cadence_rpm,
        power_w,
        zone,
        heart_bpm,
        grade_pct,
        elevation_m,
        theme: Ambience::Alpine,
        wind_loop_id: String::new(),
        extra_loop_id: String::new(),
        riding: true,
        paused,
        breathing: true,
        water_proximity: 0.0,
        crowd_proximity: 0.0,
    }
}

#[derive(Clone, Debug, PartialEq)]
struct LayerTarget {
    level: f32,
    pitch: f32,
    loop_clip_id: Option<String>,
}

fn targets(input: &RideInput, coasting: bool) -> [LayerTarget; LAYER_COUNT] {
    let speed = finite(input.speed_mps).max(0.0);
    let power = finite(input.power_w).max(0.0);
    let cadence = input
        .cadence_rpm
        .filter(|rpm| rpm.is_finite())
        .unwrap_or(0.0)
        .max(0.0);
    let open = exposure(input.elevation_m, input.grade_pct);
    let place = if !input.riding {
        0.42
    } else if input.paused {
        0.38
    } else {
        1.0
    };
    let on_bike = input.riding && !input.paused;
    let water = finite(input.water_proximity).clamp(0.0, 1.0);
    let crowd = finite(input.crowd_proximity).clamp(0.0, 1.0);
    let bed = effective_bed(input);
    let mut out = std::array::from_fn(|_| LayerTarget {
        level: 0.0,
        pitch: 1.0,
        loop_clip_id: None,
    });
    match bed.profile {
        BedProfile::Alpine | BedProfile::Tropical => {
            out[Layer::Birds.index()] = LayerTarget {
                level: 0.58 * (1.0 - 0.22 * open) * place,
                pitch: 1.0,
                loop_clip_id: Some(bed.extra_loop_id.clone()),
            };
            out[Layer::Breeze.index()] = LayerTarget {
                level: (0.2 + 0.5 * open) * place,
                pitch: 0.96 + 0.08 * open,
                loop_clip_id: Some(bed.wind_loop_id.clone()),
            };
        }
        BedProfile::Desert => {
            out[Layer::DesertWind.index()] = LayerTarget {
                level: (0.28 + 0.55 * open) * place,
                pitch: 0.94 + 0.1 * open,
                loop_clip_id: Some(bed.wind_loop_id.clone()),
            };
            out[Layer::Insects.index()] = LayerTarget {
                level: 0.46 * place,
                pitch: 1.0,
                loop_clip_id: Some(bed.extra_loop_id.clone()),
            };
        }
    }
    if on_bike {
        let tyre = ((speed - 1.2) / 10.0).clamp(0.0, 1.0);
        out[Layer::Tyre.index()] = LayerTarget {
            level: tyre * 0.7,
            pitch: (0.8 + speed * 0.035).clamp(0.75, 1.7),
            loop_clip_id: None,
        };
        if !coasting && cadence > 20.0 && power > 15.0 {
            let cad = (cadence / 95.0).clamp(0.0, 1.3);
            let effort = (power / 280.0).clamp(0.0, 1.0);
            out[Layer::Drivetrain.index()] = LayerTarget {
                level: cad * 0.5 * (0.35 + 0.65 * effort),
                pitch: (0.75 + cadence / 150.0).clamp(0.7, 1.45),
                loop_clip_id: None,
            };
        }
        if coasting {
            out[Layer::Ratchet.index()] = LayerTarget {
                level: 0.62,
                pitch: (0.55 + speed * 0.07).clamp(0.5, 2.0),
                loop_clip_id: None,
            };
        }
        let rush = wind_rush(speed, input.grade_pct);
        out[Layer::WindRush.index()] = LayerTarget {
            level: rush,
            pitch: (0.9 + (speed - WIND_RUSH_MPS).max(0.0) * 0.04).clamp(0.85, 1.6),
            loop_clip_id: None,
        };
        if input.breathing {
            let effort = breath_effort(input.zone, input.heart_bpm);
            out[Layer::Breath.index()] = LayerTarget {
                level: effort * 0.42,
                pitch: 0.92 + effort * 0.2,
                loop_clip_id: None,
            };
        }
    }
    out[Layer::Stream.index()] = LayerTarget {
        level: water * 0.72 * place,
        pitch: 1.0,
        loop_clip_id: None,
    };
    out[Layer::Crowd.index()] = LayerTarget {
        level: crowd * 0.62 * place,
        pitch: 1.0,
        loop_clip_id: None,
    };
    out
}

fn wind_rush(speed_mps: f32, grade_pct: f32) -> f32 {
    if speed_mps <= WIND_RUSH_MPS {
        return 0.0;
    }
    let amount = ((speed_mps - WIND_RUSH_MPS) / 7.0).clamp(0.0, 1.0);
    let descent = if grade_pct < -1.0 { 1.3 } else { 1.0 };
    (amount * descent).min(1.0)
}

fn breath_effort(zone: u8, heart_bpm: Option<u8>) -> f32 {
    let from_zone = match zone {
        0 | 1 => 0.12,
        2 => 0.22,
        3 => 0.36,
        4 => 0.5,
        5 => 0.66,
        6 => 0.82,
        _ => 1.0,
    };
    match heart_bpm {
        Some(bpm) => {
            let from_heart = ((f32::from(bpm) - 85.0) / 85.0).clamp(0.0, 1.0);
            from_zone * 0.5 + from_heart * 0.5
        }
        None => from_zone,
    }
}

fn slew(current: f32, target: f32, dt: f32, seconds: f32) -> f32 {
    let step = dt / seconds.max(0.001);
    let delta = (target - current).clamp(-step, step);
    current + delta
}

fn finite(value: f32) -> f32 {
    if value.is_finite() { value } else { 0.0 }
}

fn interval(rng: &mut u64, min: f32, span: f32) -> f32 {
    let unit = (xorshift(rng) % 10_000) as f32 / 10_000.0;
    min + unit * span
}

fn xorshift(state: &mut u64) -> u64 {
    let mut x = *state | 1;
    x ^= x << 13;
    x ^= x >> 7;
    x ^= x << 17;
    *state = x;
    x
}

#[cfg(test)]
mod tests {
    use super::*;

    fn alpine() -> RideInput {
        ride(0.0, Some(0.0), 0.0, 1, None, 0.0, 20.0, false)
    }

    fn settled(input: &RideInput, coasting: bool) -> Mix {
        let mut director = Director::new(1);
        director.coasting = coasting;
        let mut mix = director.step(input, 0.0);
        // One long step would clamp dt to 0.1. Walk the fade in.
        for _ in 0..30 {
            mix = director.step(input, 0.1);
        }
        mix
    }

    #[test]
    fn coasting_has_hysteresis_and_the_ratchet_fades() {
        let mut director = Director::new(3);
        let mut rolling = alpine();
        rolling.speed_mps = 1.6;
        rolling.cadence_rpm = Some(0.0);
        rolling.power_w = 0.0;
        director.step(&rolling, 0.05);
        assert!(!director.coasting());
        rolling.speed_mps = 2.4;
        director.step(&rolling, 0.05);
        assert!(director.coasting());
        // Still rolling, cadence in the gap, power in the gap: stay on.
        rolling.speed_mps = 1.5;
        rolling.cadence_rpm = Some(12.0);
        rolling.power_w = 12.0;
        director.step(&rolling, 0.05);
        assert!(director.coasting());
        rolling.cadence_rpm = Some(30.0);
        rolling.power_w = 40.0;
        director.step(&rolling, 0.05);
        assert!(!director.coasting());
        // Power alone is enough to enter, once the speed is back up.
        rolling.speed_mps = 3.0;
        rolling.cadence_rpm = Some(70.0);
        rolling.power_w = 4.0;
        director.step(&rolling, 0.05);
        assert!(director.coasting());

        let mut director = Director::new(3);
        let mut coast = alpine();
        coast.speed_mps = 8.0;
        coast.cadence_rpm = Some(0.0);
        coast.power_w = 0.0;
        let mid = director.step(&coast, 0.1);
        let level = mid.layer(Layer::Ratchet).level;
        assert!(level > 0.35 && level < 0.62, "{level}");
        let full = director.step(&coast, 0.1);
        assert!((full.layer(Layer::Ratchet).level - 0.62).abs() < 0.02);
        coast.speed_mps = 0.2;
        let falling = director.step(&coast, 0.1);
        assert!(falling.layer(Layer::Ratchet).level > 0.05);
        assert!(falling.layer(Layer::Ratchet).level < 0.3);
    }

    #[test]
    fn pitch_follows_speed_and_cadence_and_wind_waits_for_thirty() {
        let pedal = ride(6.0, Some(85.0), 180.0, 3, None, 2.0, 30.0, false);
        let mix = settled(&pedal, false);
        assert!(mix.layer(Layer::Tyre).level > 0.2);
        assert_eq!(mix.layer(Layer::WindRush).level, 0.0);
        assert!(mix.layer(Layer::Drivetrain).level > 0.2);
        assert!(mix.layer(Layer::Ratchet).level < 0.05);
        let fast = mix.layer(Layer::Drivetrain).pitch;
        let easy = settled(
            &ride(6.0, Some(50.0), 80.0, 2, None, 2.0, 30.0, false),
            false,
        );
        assert!(fast > easy.layer(Layer::Drivetrain).pitch);

        let descent = ride(14.0, Some(0.0), 0.0, 1, None, -8.0, 100.0, false);
        let mix = settled(&descent, true);
        assert!(mix.layer(Layer::WindRush).level > 0.7);
        assert!(mix.layer(Layer::Ratchet).pitch > 1.2);
        let flat = settled(
            &ride(14.0, Some(90.0), 200.0, 4, None, 1.0, 100.0, false),
            false,
        );
        assert!(mix.layer(Layer::WindRush).level > flat.layer(Layer::WindRush).level);
    }

    #[test]
    fn ambience_follows_theme_audio() {
        let mut theme = pp_theme::Theme::builtin();
        assert_eq!(ambience_for_theme(&theme), Ambience::Alpine);

        theme.audio.ambience = "desert".to_string();
        assert_eq!(ambience_for_theme(&theme), Ambience::Desert);

        theme.name = "farmland".to_string();
        theme.audio.ambience = "alpine".to_string();
        assert_eq!(ambience_for_theme(&theme), Ambience::Alpine);

        theme.name = "desert".to_string();
        theme.audio.ambience.clear();
        assert_eq!(ambience_for_theme(&theme), Ambience::Alpine);

        theme.name = "jungle".to_string();
        theme.audio.ambience = "canopy".to_string();
        assert_eq!(ambience_for_theme(&theme), Ambience::Alpine);

        assert_eq!(ambience_from_audio("desert"), Ambience::Desert);
        assert_eq!(ambience_from_audio("alpine"), Ambience::Alpine);
        assert_eq!(ambience_from_audio(""), Ambience::Alpine);

        theme.audio.ambience = "desert".to_string();
        theme.audio.wind_loop = "desert-wind".to_string();
        theme.audio.extra_loop = "desert-insects".to_string();
        let desert_bed = bed_for_theme(&theme);
        assert_eq!(desert_bed.profile, BedProfile::Desert);
        assert_eq!(desert_bed.wind_loop_id, "desert-wind");
        assert_eq!(desert_bed.extra_loop_id, "desert-insects");

        theme.audio.ambience = "canopy".to_string();
        theme.audio.wind_loop = "jungle-hum".to_string();
        theme.audio.extra_loop = "jungle-birds".to_string();
        let canopy_bed = bed_for_theme(&theme);
        assert_eq!(canopy_bed.profile, BedProfile::Alpine);
        assert_eq!(canopy_bed.wind_loop_id, "jungle-hum");
        assert_eq!(canopy_bed.extra_loop_id, "jungle-birds");

        theme.audio.ambience = "tropical".to_string();
        theme.audio.wind_loop = "jungle-canopy".to_string();
        theme.audio.extra_loop = "jungle-wildlife".to_string();
        let tropical_bed = bed_for_theme(&theme);
        assert_eq!(tropical_bed.profile, BedProfile::Tropical);
        assert_eq!(ambience_for_theme(&theme), Ambience::Tropical);
        assert_eq!(tropical_bed.wind_loop_id, "jungle-canopy");
        assert_eq!(tropical_bed.extra_loop_id, "jungle-wildlife");
        assert_eq!(
            bed_profile_from_ambience_id("tropical"),
            BedProfile::Tropical
        );
        assert_eq!(ambience_from_audio("tropical"), Ambience::Tropical);

        let tropical_default = AmbienceBed::from_ambience(Ambience::Tropical);
        assert_eq!(tropical_default.profile, BedProfile::Tropical);
        assert_eq!(tropical_default.wind_loop_id, "jungle-canopy");
        assert_eq!(tropical_default.extra_loop_id, "jungle-wildlife");
    }

    #[test]
    fn bed_loop_ids_reach_layer_out() {
        let mut theme = pp_theme::Theme::builtin();
        theme.audio.wind_loop = "alpine-breeze".to_string();
        theme.audio.extra_loop = "alpine-birds".to_string();
        let mut input = alpine();
        apply_theme_audio(&mut input, &theme);
        let mix = settled(&input, false);
        assert_eq!(
            mix.layer(Layer::Breeze).loop_clip_id.as_deref(),
            Some("alpine-breeze")
        );
        assert_eq!(
            mix.layer(Layer::Birds).loop_clip_id.as_deref(),
            Some("alpine-birds")
        );
    }

    #[test]
    fn breeze_rises_with_height_and_the_desert_uses_its_own_bed() {
        let low = settled(&ride(0.0, Some(0.0), 0.0, 1, None, 0.0, 0.0, false), false);
        let high = settled(
            &ride(0.0, Some(0.0), 0.0, 1, None, 8.0, 200.0, false),
            false,
        );
        assert!(high.layer(Layer::Breeze).level > low.layer(Layer::Breeze).level + 0.2);
        assert!(low.layer(Layer::Birds).level > 0.3);
        assert_eq!(low.layer(Layer::Insects).level, 0.0);

        let mut desert = alpine();
        desert.theme = Ambience::Desert;
        desert.elevation_m = 40.0;
        let mix = settled(&desert, false);
        assert!(mix.layer(Layer::DesertWind).level > 0.2);
        assert!(mix.layer(Layer::Insects).level > 0.3);
        assert!(mix.layer(Layer::Birds).level < 0.05);
    }

    #[test]
    fn breathing_follows_effort_and_can_be_switched_off() {
        let easy = settled(
            &ride(5.0, Some(70.0), 100.0, 1, None, 1.0, 10.0, false),
            false,
        );
        let hard = settled(
            &ride(5.0, Some(95.0), 400.0, 7, Some(175), 4.0, 10.0, false),
            false,
        );
        assert!(hard.layer(Layer::Breath).level > easy.layer(Layer::Breath).level + 0.15);
        let mut quiet = ride(5.0, Some(95.0), 400.0, 7, Some(175), 4.0, 10.0, false);
        quiet.breathing = false;
        let mix = settled(&quiet, false);
        assert!(mix.layer(Layer::Breath).level < 0.02);
        let paused = settled(
            &ride(5.0, Some(95.0), 400.0, 7, Some(175), 4.0, 10.0, true),
            false,
        );
        assert!(paused.layer(Layer::Breath).level < 0.02);
        assert!(paused.layer(Layer::Tyre).level < 0.05);
        assert!(paused.layer(Layer::Birds).level > 0.1);
    }

    #[test]
    fn title_keeps_a_quiet_bed_and_drops_the_bike() {
        let mut title = alpine();
        title.riding = false;
        title.speed_mps = 8.0;
        title.power_w = 200.0;
        title.cadence_rpm = Some(90.0);
        let mix = settled(&title, false);
        assert!(mix.layer(Layer::Birds).level > 0.1);
        assert!(mix.layer(Layer::Birds).level < 0.4);
        assert!(mix.layer(Layer::Tyre).level < 0.05);
    }

    #[test]
    fn events_pick_a_clip_and_the_fish_rises() {
        let one = cue_for(SoundEvent::Fish {
            golden: false,
            combo: 1,
        });
        let four = cue_for(SoundEvent::Fish {
            golden: false,
            combo: 4,
        });
        assert_eq!(one.clip, Clip::Fish);
        assert!(four.pitch > one.pitch);
        assert_eq!(
            cue_for(SoundEvent::Fish {
                golden: true,
                combo: 2,
            })
            .clip,
            Clip::FishGold
        );
        assert_eq!(
            cue_for(SoundEvent::SegmentFinished { record: true }).clip,
            Clip::Record
        );
        assert_eq!(
            cue_for(SoundEvent::SegmentFinished { record: false }).clip,
            Clip::SegmentFinish
        );
        assert_eq!(cue_for(SoundEvent::LapCompleted).clip, Clip::LapBell);
        assert_eq!(cue_for(SoundEvent::MenuBack).clip, Clip::UiBack);
        assert!(Clip::ALL.iter().any(|clip| clip.file() == "fish.ogg"));
        assert!(!Clip::Hawk.required());
        assert!(Clip::Stream.required());
        assert!(Clip::Stream.loops());
        assert_eq!(Layer::ALL.len(), 11);
        assert!(Clip::Fish.required());
    }

    #[test]
    fn crowd_clips_are_loaded_with_expected_flags() {
        assert_eq!(Clip::ALL.len(), 31);
        assert!(Clip::ALL.contains(&Clip::CrowdAmbience));
        assert!(Clip::ALL.contains(&Clip::CrowdCheer));
        assert!(Clip::ALL.contains(&Clip::CrowdApplause));

        assert_eq!(Clip::CrowdAmbience.file(), "crowd-ambience.ogg");
        assert_eq!(Clip::CrowdCheer.file(), "crowd-cheer.ogg");
        assert_eq!(Clip::CrowdApplause.file(), "crowd-applause.ogg");

        assert!(Clip::CrowdAmbience.loops());
        assert!(!Clip::CrowdCheer.loops());
        assert!(!Clip::CrowdApplause.loops());

        for clip in [Clip::CrowdAmbience, Clip::CrowdCheer, Clip::CrowdApplause] {
            assert!(clip.ambient());
            assert!(clip.required());
        }
        assert_eq!(Layer::Crowd.name(), "crowd");
        assert_eq!(Layer::Crowd.clip(), Some(Clip::CrowdAmbience));
    }

    #[test]
    fn crowd_proximity_distance_curve() {
        assert_eq!(crowd_proximity(-5.0), 1.0);
        assert_eq!(crowd_proximity(0.0), 1.0);
        assert_eq!(crowd_proximity(16.0), 1.0);
        assert_eq!(crowd_proximity(54.0), 0.0);
        assert_eq!(crowd_proximity(120.0), 0.0);
        assert_eq!(crowd_proximity(f32::NAN), 0.0);
        assert_eq!(crowd_proximity(f32::INFINITY), 0.0);
        let mid = crowd_proximity(35.0);
        assert!((mid - 0.5).abs() < 0.01, "{mid}");
        assert!(crowd_proximity(20.0) > crowd_proximity(40.0));
    }

    #[test]
    fn crowd_layer_follows_crowd_proximity() {
        let mut by_fans = alpine();
        by_fans.crowd_proximity = 1.0;
        let loud = settled(&by_fans, false);
        assert!((loud.layer(Layer::Crowd).level - 0.62).abs() < 0.02);

        let mut paused = by_fans;
        paused.paused = true;
        let ducked = settled(&paused, false);
        assert!(ducked.layer(Layer::Crowd).level < loud.layer(Layer::Crowd).level * 0.5);

        let mut alone = alpine();
        alone.crowd_proximity = 0.0;
        let quiet = settled(&alone, false);
        assert!(quiet.layer(Layer::Crowd).level < 0.05);
    }

    #[test]
    fn entering_crowd_triggers_cheer_with_cooldown() {
        let mut director = Director::new(5);
        let mut input = alpine();
        input.crowd_proximity = 0.4;
        // Below threshold: no crowd cheer.
        for _ in 0..20 {
            let mix = director.step(&input, 0.1);
            assert!(
                !mix.cues()
                    .iter()
                    .flatten()
                    .any(|cue| matches!(cue.clip, Clip::CrowdCheer | Clip::CrowdApplause))
            );
        }

        // Cross threshold: first cheer fires immediately.
        input.crowd_proximity = 0.8;
        let first_mix = director.step(&input, 0.1);
        let first_cue = first_mix
            .cues()
            .iter()
            .flatten()
            .find(|cue| matches!(cue.clip, Clip::CrowdCheer | Clip::CrowdApplause))
            .copied()
            .expect("first crowd cheer");
        assert_eq!(first_cue.clip, Clip::CrowdCheer);
        assert!(first_cue.gain >= 0.48 && first_cue.gain <= 0.85);
        assert!(first_cue.pitch >= 0.96 && first_cue.pitch <= 1.05);

        // During the 12s cooldown, no second crowd one-shot fires.
        for _ in 0..115 {
            let mix = director.step(&input, 0.1);
            assert!(
                !mix.cues()
                    .iter()
                    .flatten()
                    .any(|cue| matches!(cue.clip, Clip::CrowdCheer | Clip::CrowdApplause))
            );
        }

        // Once cooldown elapses, the next one-shot alternates to CrowdApplause.
        let mut second_cue = None;
        for _ in 0..10 {
            let mix = director.step(&input, 0.1);
            if let Some(cue) = mix
                .cues()
                .iter()
                .flatten()
                .find(|cue| matches!(cue.clip, Clip::CrowdCheer | Clip::CrowdApplause))
                .copied()
            {
                second_cue = Some(cue);
                break;
            }
        }
        let second_cue = second_cue.expect("second crowd cue after cooldown");
        assert_eq!(second_cue.clip, Clip::CrowdApplause);

        // SegmentFinished & LapCompleted add a celebratory CrowdCheer when cooldown <= 6s.
        let mut finish_director = Director::new(7);
        finish_director.push(SoundEvent::SegmentFinished { record: false });
        let mix = finish_director.step(&alpine(), 0.1);
        let clips: Vec<Clip> = mix.cues().iter().flatten().map(|cue| cue.clip).collect();
        assert!(clips.contains(&Clip::SegmentFinish));
        assert!(clips.contains(&Clip::CrowdCheer));

        let mut lap_director = Director::new(8);
        lap_director.push(SoundEvent::LapCompleted);
        let mix = lap_director.step(&alpine(), 0.1);
        let clips: Vec<Clip> = mix.cues().iter().flatten().map(|cue| cue.clip).collect();
        assert!(clips.contains(&Clip::LapBell));
        assert!(clips.contains(&Clip::CrowdCheer));
    }

    #[test]
    fn stream_water_proximity_uses_nearest_river_or_crossing() {
        assert_eq!(nearest_stream_distance_m(40.0, Some(6.0)), 6.0);
        assert_eq!(nearest_stream_distance_m(5.0, Some(80.0)), 5.0);
        assert!(stream_water_proximity(120.0, Some(4.0)) > 0.95);
        assert_eq!(stream_water_proximity(120.0, None), 0.0);
        assert_eq!(
            stream_water_proximity(f32::INFINITY, Some(4.0)),
            water_proximity(4.0)
        );
    }

    #[test]
    fn water_proximity_fades_from_the_bridge() {
        assert_eq!(water_proximity(0.0), 1.0);
        assert_eq!(water_proximity(8.0), 1.0);
        assert_eq!(water_proximity(55.0), 0.0);
        assert_eq!(water_proximity(120.0), 0.0);
        assert_eq!(water_proximity(f32::NAN), 0.0);
        let mid = water_proximity(31.5);
        assert!((mid - 0.5).abs() < 0.02, "{mid}");
        assert!(water_proximity(20.0) > water_proximity(40.0));
    }

    #[test]
    fn stream_layer_follows_water_proximity() {
        let mut on_bridge = alpine();
        on_bridge.water_proximity = 1.0;
        let loud = settled(&on_bridge, false);
        assert!(loud.layer(Layer::Stream).level > 0.65);

        let mut dry = alpine();
        dry.water_proximity = 0.0;
        let quiet = settled(&dry, false);
        assert!(quiet.layer(Layer::Stream).level < 0.05);
    }

    #[test]
    fn one_shots_follow_the_theme_and_the_seed() {
        let run = |seed, theme| {
            let mut director = Director::new(seed);
            let mut input = alpine();
            input.theme = theme;
            let mut heard = Vec::new();
            // `step` clamps a frame to a tenth of a second, so this is
            // eighty seconds of ride time.
            let mut t = 0.0;
            while t < 80.0 {
                for cue in director.step(&input, 0.1).cues().iter().flatten() {
                    if matches!(cue.clip, Clip::Cowbell | Clip::Hawk) {
                        heard.push(cue.clip);
                    }
                }
                t += 0.1;
            }
            heard
        };
        assert_eq!(run(9, Ambience::Alpine), run(9, Ambience::Alpine));
        let alpine_heard = run(9, Ambience::Alpine);
        assert!(alpine_heard.contains(&Clip::Cowbell));
        assert!(!alpine_heard.contains(&Clip::Stream));
        assert!(!alpine_heard.contains(&Clip::Hawk));
        let desert = run(9, Ambience::Desert);
        assert!(desert.contains(&Clip::Hawk));
        assert!(!desert.contains(&Clip::Cowbell));
        assert!(!desert.contains(&Clip::Stream));
        let tropical = run(9, Ambience::Tropical);
        assert!(!tropical.contains(&Clip::Cowbell));
        assert!(!tropical.contains(&Clip::Hawk));
    }

    #[test]
    fn the_demo_coasts_sprints_and_collects_one_fish() {
        let mut demo = Demo::new();
        let mut director = Director::new(2);
        let mut saw_fish = false;
        let mut coast_ratchet: f32 = 0.0;
        let mut pedal_ratchet: f32 = 1.0;
        let mut sprint_wind: f32 = 0.0;
        while demo.t < DEMO_SECS {
            let (input, event) = demo.advance(0.05);
            if let Some(event) = event {
                assert!(matches!(
                    event,
                    SoundEvent::Fish {
                        golden: false,
                        combo: 3
                    }
                ));
                director.push(event);
                saw_fish = true;
            }
            let mix = director.step(&input, 0.05);
            if (2.8..3.2).contains(&demo.t) {
                pedal_ratchet = pedal_ratchet.min(mix.layer(Layer::Ratchet).level);
                sprint_wind = sprint_wind.max(mix.layer(Layer::WindRush).level);
            }
            if (6.0..6.4).contains(&demo.t) {
                coast_ratchet = coast_ratchet.max(mix.layer(Layer::Ratchet).level);
            }
            if mix
                .cues()
                .iter()
                .flatten()
                .any(|cue| cue.clip == Clip::Fish)
            {
                saw_fish = true;
            }
        }
        assert!(saw_fish);
        assert!(pedal_ratchet < 0.08, "{pedal_ratchet}");
        assert!(coast_ratchet > 0.5, "{coast_ratchet}");
        assert!(sprint_wind > 0.2, "{sprint_wind}");
    }
}
