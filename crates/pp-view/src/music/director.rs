//! Director, rotation, scene decisions, and volume helpers.

use super::library::{CourseMood, Library, MusicPalette, TrackInfo, track_matches_file};

/// Crossfade when the scene changes, in seconds.
pub const SCENE_CROSSFADE_SECS: f32 = 1.5;
/// Crossfade when a ride track hands off to the next one, in seconds.
pub const TRACK_CROSSFADE_SECS: f32 = 0.5;
/// Outgoing fade when an altitude or area zone changes.
pub const ZONE_FADE_OUT_SECS: f32 = 2.0;
/// Incoming fade after a zone change.
pub const ZONE_FADE_IN_SECS: f32 = 2.2;
/// Gap before the incoming zone track rises.
pub const ZONE_INCOMING_DELAY_SECS: f32 = 1.2;
/// Crossfade when a timed segment swaps the palette.
pub const SEGMENT_CROSSFADE_SECS: f32 = 1.1;
/// Fade when ambience should own the ride.
pub const SILENT_FADE_SECS: f32 = 2.5;
/// Slider position used when the rider has not chosen one.
pub const DEFAULT_VOLUME_PERCENT: u8 = 60;
/// How far the pause menu pulls the music back, in decibels.
pub const DUCK_DB: f32 = -12.0;
/// Lighter duck while the coach speaks. Pause duck wins when both apply.
pub const VOICE_DUCK_DB: f32 = -6.0;

/// Staggered fade-out, optional delay, then fade-in.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct FadeShape {
    /// Seconds for the outgoing stream to fade down to silence.
    pub out_secs: f32,
    /// Seconds to wait before the incoming stream starts fading in.
    pub in_delay_secs: f32,
    /// Seconds for the incoming stream to fade up to full level.
    pub in_secs: f32,
}

impl FadeShape {
    #[must_use]
    pub const fn instant() -> Self {
        Self {
            out_secs: 0.0,
            in_delay_secs: 0.0,
            in_secs: 0.0,
        }
    }

    #[must_use]
    pub const fn crossfade(secs: f32) -> Self {
        Self {
            out_secs: secs,
            in_delay_secs: 0.0,
            in_secs: secs,
        }
    }

    #[must_use]
    pub const fn zone_transition() -> Self {
        Self {
            out_secs: ZONE_FADE_OUT_SECS,
            in_delay_secs: ZONE_INCOMING_DELAY_SECS,
            in_secs: ZONE_FADE_IN_SECS,
        }
    }

    #[must_use]
    pub const fn fade_in(secs: f32) -> Self {
        Self {
            out_secs: 0.0,
            in_delay_secs: 0.0,
            in_secs: secs,
        }
    }

    #[must_use]
    pub fn total_secs(self) -> f32 {
        self.out_secs.max(self.in_delay_secs + self.in_secs)
    }
}

/// Where the music should sit.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MusicScene {
    /// Title, course list, and the summary.
    Title,
    /// The ride itself. Pause ducks this; it does not switch back to the title.
    Ride,
}

/// What to start, and how long the crossfade should be.
#[derive(Clone, Debug, PartialEq)]
pub struct PlayRequest {
    /// Track to load.
    pub track: TrackInfo,
    /// Title loops. Ride tracks play once.
    pub looping: bool,
    /// Outgoing, delay, and incoming fade timings.
    pub fade: FadeShape,
}

/// What the player node should do. `Hold` leaves the current stream alone.
#[derive(Clone, Debug, PartialEq)]
pub enum Decision {
    /// Keep playing. Volume may still have changed.
    Hold,
    /// Start this track. Crossfade when another stream is already up.
    Play(PlayRequest),
    /// Fade out. The library has nothing for this scene.
    Stop,
    /// Fade the current stream down without starting another.
    FadeOut { fade_secs: f32 },
}

/// Slider percent to bus decibels.
///
/// The gain is the square of the slider fraction, then converted with
/// `20 log10`. Equal steps on the slider then land closer to equal loudness
/// than a straight gain would, and 100 is unity (0 dB). Zero is silent:
/// the player stops the streams instead of feeding a huge negative gain.
#[must_use]
pub fn volume_db(percent: u8) -> Option<f32> {
    let percent = percent.min(100);
    if percent == 0 {
        return None;
    }
    let amplitude = (f32::from(percent) / 100.0).powi(2);
    Some(20.0 * amplitude.log10())
}

/// Bus gain with pause and/or coach-voice duck applied. Silence stays silence.
#[must_use]
pub fn bus_db(percent: u8, pause_ducked: bool, voice_ducked: bool) -> Option<f32> {
    let db = volume_db(percent)?;
    let duck = if pause_ducked {
        DUCK_DB
    } else if voice_ducked {
        VOICE_DUCK_DB
    } else {
        0.0
    };
    Some(db + duck)
}

/// Seeded ride order. The same seed and the same calls produce the same tracks.
#[derive(Clone, Debug)]
pub struct Rotation {
    seed: u64,
    cycle: u64,
    queue: Vec<String>,
    last: Option<String>,
}

impl Rotation {
    /// `seed` picks the shuffle. Zero is allowed.
    #[must_use]
    pub fn new(seed: u64) -> Self {
        Self {
            seed,
            cycle: 0,
            queue: Vec::new(),
            last: None,
        }
    }

    /// Next id from `ids`. `None` when `ids` is empty.
    ///
    /// Ids that disappeared since the last call are dropped. A fresh cycle
    /// never starts with [`Self`]'s previous id when at least two ids remain.
    pub fn next(&mut self, ids: &[String]) -> Option<String> {
        if ids.is_empty() {
            self.queue.clear();
            return None;
        }
        self.queue
            .retain(|id| ids.iter().any(|candidate| candidate == id));
        if self.queue.is_empty() {
            self.deal(ids);
        }
        let id = self.queue.remove(0);
        self.last = Some(id.clone());
        Some(id)
    }

    fn deal(&mut self, ids: &[String]) {
        let mut order = ids.to_vec();
        order.sort();
        let mut rng = Rng::new(self.seed ^ self.cycle.wrapping_mul(0x9E37_79B9_7F4A_7C15));
        shuffle(&mut order, &mut rng);
        if order.len() >= 2
            && self
                .last
                .as_ref()
                .is_some_and(|last| order.first() == Some(last))
        {
            order.swap(0, 1);
        }
        self.cycle = self.cycle.wrapping_add(1);
        self.queue = order;
    }
}

fn shuffle(items: &mut [String], rng: &mut Rng) {
    if items.len() < 2 {
        return;
    }
    for index in (1..items.len()).rev() {
        let swap = rng.index(index + 1);
        items.swap(index, swap);
    }
}

/// Small deterministic generator. Not for anything cryptographic.
struct Rng(u64);

impl Rng {
    fn new(seed: u64) -> Self {
        // A zero state would stick at zero. Force a nonzero odd state.
        Self(
            seed.wrapping_mul(0x9E37_79B9_7F4A_7C15)
                .wrapping_add(0xA24B_1C6D)
                | 1,
        )
    }

    fn next_u64(&mut self) -> u64 {
        let mut x = self.0;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.0 = x;
        x
    }

    fn index(&mut self, n: usize) -> usize {
        (self.next_u64() % u64::try_from(n).unwrap_or(1)) as usize
    }
}

/// Decides the stream. The Godot node only loads, fades, and reports finish.
#[derive(Clone, Debug)]
pub struct Director {
    scene: MusicScene,
    mood: CourseMood,
    zone_palette: Option<MusicPalette>,
    pause_ducked: bool,
    voice_ducked: bool,
    volume: u8,
    bundled: Library,
    user: Vec<TrackInfo>,
    rotation: Rotation,
    current_id: Option<String>,
    current_name: Option<String>,
    current_scene: Option<MusicScene>,
    failed: Vec<String>,
}

impl Director {
    /// Start silent, on the title, at [`DEFAULT_VOLUME_PERCENT`].
    #[must_use]
    pub fn new(bundled: Library, seed: u64) -> Self {
        Self {
            scene: MusicScene::Title,
            mood: CourseMood::default(),
            zone_palette: None,
            pause_ducked: false,
            voice_ducked: false,
            volume: DEFAULT_VOLUME_PERCENT,
            bundled,
            user: Vec::new(),
            rotation: Rotation::new(seed),
            current_id: None,
            current_name: None,
            current_scene: None,
            failed: Vec::new(),
        }
    }

    /// Replace the bundled library without clearing a folder the rider already set.
    pub fn install_bundled(&mut self, bundled: Library, seed: u64) {
        self.bundled = bundled;
        self.rotation = Rotation::new(seed);
    }

    /// Scene change. The same scene twice is [`Decision::Hold`], so a pause
    /// menu that sets `Ride` again does not restart the track.
    pub fn set_scene(&mut self, scene: MusicScene) -> Decision {
        let same =
            self.scene == scene && self.current_scene == Some(scene) && self.current_id.is_some();
        self.scene = scene;
        if same {
            return Decision::Hold;
        }
        self.failed.clear();
        match scene {
            MusicScene::Title => {
                let fade = if self.current_id.is_some() {
                    FadeShape::crossfade(SCENE_CROSSFADE_SECS)
                } else {
                    FadeShape::instant()
                };
                self.play_title(fade)
            }
            MusicScene::Ride => {
                if self.effective_palette() == MusicPalette::Silent {
                    if self.current_id.is_some() {
                        self.clear_current();
                        return Decision::FadeOut {
                            fade_secs: SCENE_CROSSFADE_SECS,
                        };
                    }
                    return Decision::Hold;
                }
                let fade = if self.current_id.is_some() {
                    FadeShape::crossfade(SCENE_CROSSFADE_SECS)
                } else {
                    FadeShape::instant()
                };
                self.play_ride(fade)
            }
        }
    }

    /// Course mood. On the ride, crossfades when the current track is not in
    /// the new playlist. A custom folder ignores mood filtering.
    pub fn set_mood(&mut self, mood: CourseMood) -> Decision {
        if self.mood == mood {
            return Decision::Hold;
        }
        self.mood = mood;
        self.failed.clear();
        if self.scene != MusicScene::Ride || self.current_id.is_none() {
            return Decision::Hold;
        }
        if !self.user.is_empty() {
            return Decision::Hold;
        }
        if self.zone_palette.is_some() {
            return Decision::Hold;
        }
        let ride_ids = self.ride_ids();
        if self
            .current_id
            .as_ref()
            .is_some_and(|id| ride_ids.iter().any(|candidate| candidate == id))
        {
            return Decision::Hold;
        }
        self.play_ride(FadeShape::crossfade(SCENE_CROSSFADE_SECS))
    }

    /// Altitude, area, or segment palette. `prompt` uses the faster segment crossfade.
    pub fn set_zone_palette(&mut self, palette: Option<MusicPalette>, prompt: bool) -> Decision {
        if self.zone_palette == palette {
            return Decision::Hold;
        }
        let old_effective = self.effective_palette();
        self.zone_palette = palette;
        let new_effective = self.effective_palette();
        if old_effective == new_effective {
            return Decision::Hold;
        }
        self.failed.clear();
        if self.scene != MusicScene::Ride || !self.user.is_empty() {
            return Decision::Hold;
        }
        if new_effective == MusicPalette::Silent {
            if self.current_id.is_some() {
                self.clear_current();
                return Decision::FadeOut {
                    fade_secs: SILENT_FADE_SECS,
                };
            }
            return Decision::Hold;
        }
        if self
            .current_id
            .as_ref()
            .is_some_and(|id| self.ride_ids().iter().any(|candidate| candidate == id))
        {
            return Decision::Hold;
        }
        let fade = if self.current_id.is_none() {
            FadeShape::fade_in(if prompt {
                SEGMENT_CROSSFADE_SECS
            } else {
                SILENT_FADE_SECS
            })
        } else if prompt {
            FadeShape::crossfade(SEGMENT_CROSSFADE_SECS)
        } else {
            FadeShape::zone_transition()
        };
        self.play_ride(fade)
    }

    /// Pause menu. Does not change the track.
    pub fn set_pause_ducked(&mut self, ducked: bool) {
        self.pause_ducked = ducked;
    }

    /// Coach speech. Lighter than pause; pause still wins on the bus.
    pub fn set_voice_ducked(&mut self, ducked: bool) {
        self.voice_ducked = ducked;
    }

    /// `percent` is clamped to 0–100.
    pub fn set_volume(&mut self, percent: u8) {
        self.volume = percent.min(100);
    }

    /// Ride tracks from the rider's folder. An empty list uses the bundled rides.
    ///
    /// The title track is unchanged. On the ride, a list that no longer
    /// contains the current file crossfades to the new rotation.
    pub fn set_user_tracks(&mut self, tracks: Vec<TrackInfo>) -> Decision {
        let same = ids_of(&self.user) == ids_of(&tracks);
        self.user = tracks;
        if same {
            return Decision::Hold;
        }
        self.failed.clear();
        if self.scene != MusicScene::Ride || self.current_id.is_none() {
            return Decision::Hold;
        }
        let ride_ids = self.ride_ids();
        if self
            .current_id
            .as_ref()
            .is_some_and(|id| ride_ids.iter().any(|candidate| candidate == id))
        {
            return Decision::Hold;
        }
        self.play_ride(FadeShape::crossfade(SCENE_CROSSFADE_SECS))
    }

    /// The current stream ended, or the ride reached the crossfade point.
    pub fn on_finished(&mut self) -> Decision {
        self.failed.clear();
        match self.scene {
            MusicScene::Title => self.play_title(FadeShape::instant()),
            MusicScene::Ride => {
                if self.user.is_empty() && self.effective_palette() == MusicPalette::Silent {
                    return Decision::Hold;
                }
                self.play_ride(FadeShape::crossfade(TRACK_CROSSFADE_SECS))
            }
        }
    }

    /// Skip to the next ride track. On the title this is [`Decision::Hold`].
    pub fn next_track(&mut self) -> Decision {
        if self.scene != MusicScene::Ride {
            return Decision::Hold;
        }
        self.failed.clear();
        if self.user.is_empty() && self.effective_palette() == MusicPalette::Silent {
            return Decision::Hold;
        }
        self.play_ride(FadeShape::crossfade(TRACK_CROSSFADE_SECS))
    }

    /// The loader could not read `id`. Try another file, then stop.
    pub fn skip_failed(&mut self, id: &str) -> Decision {
        if !self.failed.iter().any(|failed| failed == id) {
            self.failed.push(id.to_owned());
        }
        if self.current_id.as_deref() == Some(id) {
            self.current_id = None;
            self.current_name = None;
            self.current_scene = None;
        }
        match self.scene {
            MusicScene::Title => self.play_title(FadeShape::instant()),
            MusicScene::Ride => self.play_ride(FadeShape::instant()),
        }
    }

    /// Display name of the current track.
    #[must_use]
    pub fn now_playing(&self) -> Option<&str> {
        self.current_name.as_deref()
    }

    /// How many tracks the ride rotation currently has.
    #[must_use]
    pub fn track_count(&self) -> usize {
        self.ride_tracks().len()
    }

    /// False at volume 0. The player pauses the streams so they stop decoding.
    #[must_use]
    pub fn audible(&self) -> bool {
        self.volume > 0
    }

    /// Bus decibels, or silence when the slider is at 0.
    #[must_use]
    pub fn bus_db(&self) -> Option<f32> {
        bus_db(self.volume, self.pause_ducked, self.voice_ducked)
    }

    /// Current slider position.
    #[must_use]
    pub fn volume_percent(&self) -> u8 {
        self.volume
    }

    fn effective_palette(&self) -> MusicPalette {
        self.zone_palette
            .clone()
            .unwrap_or_else(|| MusicPalette::from_course_mood(self.mood))
    }

    fn play_title(&mut self, fade: FadeShape) -> Decision {
        let Some(track) = self.bundled.title.clone() else {
            self.clear_current();
            return Decision::Stop;
        };
        if self.failed.iter().any(|id| id == &track.id) {
            self.clear_current();
            return Decision::Stop;
        }
        self.accept(&track);
        Decision::Play(PlayRequest {
            track,
            looping: true,
            fade,
        })
    }

    fn play_ride(&mut self, fade: FadeShape) -> Decision {
        let count = self.ride_tracks().len();
        if count == 0 {
            self.clear_current();
            if self.user.is_empty() && self.effective_palette() == MusicPalette::Silent {
                return Decision::FadeOut {
                    fade_secs: SILENT_FADE_SECS,
                };
            }
            return Decision::Stop;
        }
        for _ in 0..count {
            let ids = self.ride_ids();
            let Some(id) = self.rotation.next(&ids) else {
                break;
            };
            if self.failed.iter().any(|failed| failed == &id) {
                continue;
            }
            let Some(track) = self.find_track(&id) else {
                continue;
            };
            self.accept(&track);
            return Decision::Play(PlayRequest {
                track,
                looping: false,
                fade,
            });
        }
        self.clear_current();
        Decision::Stop
    }

    fn accept(&mut self, track: &TrackInfo) {
        self.current_id = Some(track.id.clone());
        self.current_name = Some(track.display_name.clone());
        self.current_scene = Some(self.scene);
    }

    fn clear_current(&mut self) {
        self.current_id = None;
        self.current_name = None;
        self.current_scene = None;
    }

    fn ride_tracks(&self) -> Vec<TrackInfo> {
        if !self.user.is_empty() {
            return self.user.clone();
        }
        let palette = self.effective_palette();
        if palette == MusicPalette::Silent {
            return Vec::new();
        }
        if let MusicPalette::Track(file) = palette {
            if let Some(track) = self.find_bundled_track_file(&file) {
                return vec![track];
            }
            let fallback = MusicPalette::from_course_mood(self.mood);
            return filter_bundled(&self.bundled.rides, &fallback);
        }
        let filtered = filter_bundled(&self.bundled.rides, &palette);
        if filtered.is_empty() {
            self.bundled.rides.clone()
        } else {
            filtered
        }
    }

    fn ride_ids(&self) -> Vec<String> {
        self.ride_tracks()
            .iter()
            .map(|track| track.id.clone())
            .collect()
    }

    fn find_track(&self, id: &str) -> Option<TrackInfo> {
        self.ride_tracks()
            .into_iter()
            .find(|track| track.id == id)
            .or_else(|| {
                self.bundled
                    .rides
                    .iter()
                    .find(|track| track.id == id)
                    .cloned()
            })
            .or_else(|| self.user.iter().find(|track| track.id == id).cloned())
    }

    fn find_bundled_track_file(&self, file: &str) -> Option<TrackInfo> {
        self.bundled
            .rides
            .iter()
            .find(|track| track_matches_file(track, file))
            .cloned()
            .or_else(|| {
                self.bundled.title.as_ref().and_then(|track| {
                    if track_matches_file(track, file) {
                        Some(track.clone())
                    } else {
                        None
                    }
                })
            })
    }
}

fn filter_bundled(rides: &[TrackInfo], palette: &MusicPalette) -> Vec<TrackInfo> {
    rides
        .iter()
        .filter(|track| palette.allows(track))
        .cloned()
        .collect()
}

fn ids_of(tracks: &[TrackInfo]) -> Vec<&str> {
    tracks.iter().map(|track| track.id.as_str()).collect()
}
