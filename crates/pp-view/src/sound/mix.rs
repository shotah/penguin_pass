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
    /// Dry wind and insects.
    Desert,
    /// Humid canopy and wildlife loops with periodic jungle bird calls; no cowbell.
    Tropical,
}

/// Mix curve for the two bed loops. New beds add clip ids, not enum arms.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BedProfile {
    /// `extra_loop` is treated as birds; `wind_loop` as open breeze.
    Alpine,
    /// `wind_loop` as desert wind; `extra_loop` as insects.
    Desert,
    /// Humid canopy and wildlife mix with periodic jungle bird calls; cowbell is off.
    Tropical,
}

/// Loop stems from [`Theme::audio`](pp_theme::Theme::audio) (`wind_loop`, `extra_loop`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct AmbienceBed {
    /// Level layout and scheduled one-shots (alpine cowbell, tropical jungle birds).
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

pub(crate) fn effective_bed(input: &RideInput) -> AmbienceBed {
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
    /// Periodic tropical canopy bird call.
    JungleBird,
    /// A short stretch of stream.
    Stream,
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
    /// Stored personal-record trumpet fanfare.
    PrFanfare,
    /// Stored personal-record applause.
    PrApplause,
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
    pub const ALL: [Clip; 33] = [
        Clip::AlpineBirds,
        Clip::AlpineBreeze,
        Clip::DesertWind,
        Clip::DesertInsects,
        Clip::Ratchet,
        Clip::WindRush,
        Clip::Breath,
        Clip::Cowbell,
        Clip::JungleBird,
        Clip::Stream,
        Clip::Fish,
        Clip::FishGold,
        Clip::ComboBreak,
        Clip::PowerupAward,
        Clip::PowerupOn,
        Clip::PowerupOff,
        Clip::SegmentEnter,
        Clip::SegmentFinish,
        Clip::Record,
        Clip::PrFanfare,
        Clip::PrApplause,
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
            Clip::JungleBird => "jungle-bird.ogg",
            Clip::Stream => "stream.ogg",
            Clip::Fish => "fish.ogg",
            Clip::FishGold => "fish-gold.ogg",
            Clip::ComboBreak => "combo-break.ogg",
            Clip::PowerupAward => "powerup-award.ogg",
            Clip::PowerupOn => "powerup-on.ogg",
            Clip::PowerupOff => "powerup-off.ogg",
            Clip::SegmentEnter => "segment-enter.ogg",
            Clip::SegmentFinish => "segment-finish.ogg",
            Clip::Record => "record.ogg",
            Clip::PrFanfare => "pr-fanfare.ogg",
            Clip::PrApplause => "pr-applause.ogg",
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
                | Clip::JungleBird
                | Clip::Stream
                | Clip::CrowdCheer
                | Clip::CrowdApplause
                | Clip::CrowdAmbience
        )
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

pub(crate) const LAYER_COUNT: usize = Layer::ALL.len();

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

    pub(crate) fn index(self) -> usize {
        self as usize
    }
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
    pub(crate) layers: [LayerOut; LAYER_COUNT],
    pub(crate) cues: [Option<Cue>; 4],
    /// How many of [`Self::cues`] are filled.
    pub(crate) cue_count: usize,
    /// The coasting gate, after hysteresis. The ratchet level lags this.
    pub(crate) coasting: bool,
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

#[derive(Clone, Debug, PartialEq)]
pub(crate) struct LayerTarget {
    pub level: f32,
    pub pitch: f32,
    pub loop_clip_id: Option<String>,
}

pub(crate) fn place_gain(input: &RideInput) -> f32 {
    if !input.riding {
        0.42
    } else if input.paused {
        0.38
    } else {
        1.0
    }
}

pub(crate) fn targets(input: &RideInput, coasting: bool) -> [LayerTarget; LAYER_COUNT] {
    let speed = finite(input.speed_mps).max(0.0);
    let power = finite(input.power_w).max(0.0);
    let cadence = input
        .cadence_rpm
        .filter(|rpm| rpm.is_finite())
        .unwrap_or(0.0)
        .max(0.0);
    let open = exposure(input.elevation_m, input.grade_pct);
    let place = place_gain(input);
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
        BedProfile::Alpine => {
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
        BedProfile::Tropical => {
            out[Layer::Birds.index()] = LayerTarget {
                level: 0.66 * (1.0 - 0.14 * open) * place,
                pitch: 1.0,
                loop_clip_id: Some(bed.extra_loop_id.clone()),
            };
            out[Layer::Breeze.index()] = LayerTarget {
                level: (0.32 + 0.42 * open) * place,
                pitch: 0.97 + 0.06 * open,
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

pub(crate) fn slew(current: f32, target: f32, dt: f32, seconds: f32) -> f32 {
    let step = dt / seconds.max(0.001);
    let delta = (target - current).clamp(-step, step);
    current + delta
}

pub(crate) fn finite(value: f32) -> f32 {
    if value.is_finite() { value } else { 0.0 }
}
