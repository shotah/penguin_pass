//! Ambience and effects. Levels come from [`pp_view::sound`]; this node only
//! loads files, keeps the buses, and starts the one-shots.

use godot::classes::audio_stream_player_3d::{AttenuationModel, DopplerTracking};
use godot::classes::{
    AudioEffect, AudioEffectCapture, AudioServer, AudioStream, AudioStreamOggVorbis,
    AudioStreamPlayer, AudioStreamPlayer3D, FileAccess, INode, Node, ProjectSettings,
};
use godot::obj::{Base, Gd, WithBaseField};
use godot::prelude::*;
use pp_session::{RideEvent, Session};
use pp_view::sound::{Clip, Cue, DEMO_SECS, Demo, Director, Layer, Mix, RideInput, SoundEvent};
use pp_view::voice::{Director as VoiceDirector, Speak, VoiceTickInput};
use std::collections::HashMap;

const POOL: usize = 6;
/// World one-shots: cowbell, jungle bird call, cheer, applause.
const WORLD_POOL: usize = 3;
/// Short bird-call excerpt carved out of the 50 s `jungle-bird.ogg` recording.
const JUNGLE_BIRD_CALL_SECS: f32 = 4.5;
const JUNGLE_BIRD_FADE_IN_SECS: f32 = 0.35;
const JUNGLE_BIRD_FADE_OUT_SECS: f32 = 0.75;
const JUNGLE_BIRD_OFFSETS_SECS: [f32; 5] = [2.0, 12.0, 22.0, 32.0, 41.0];
/// Extra gain on the coach player. Baked clips peak near 0.40.
const VOICE_MAKEUP_DB: f32 = 6.0;
/// Disable the distant low-pass so `pp-view` still owns loudness.
const SPATIAL_FILTER_OFF_HZ: f32 = 20_500.0;

#[derive(Clone, Copy, Debug)]
struct TimedWorldShot {
    elapsed: f32,
    duration: f32,
    fade_in: f32,
    fade_out: f32,
    base_gain: f32,
}

/// World positions for 3D emitters. Mix levels still come from `pp-view`.
#[derive(Clone, Copy, Debug, Default)]
pub struct WorldEmitters {
    /// Rider on the road, used when a world cue has no nearer site.
    pub rider: Option<Vector3>,
    /// Nearest running-water point (crossing midpoint or river edge).
    pub stream: Option<Vector3>,
    /// Nearest roadside crowd or finish-arch cue.
    pub crowd: Option<Vector3>,
    /// Roadside cowbell site beside the rider.
    pub cowbell: Option<Vector3>,
}

impl WorldEmitters {
    fn cue_origin(self, clip: Clip) -> Vector3 {
        match clip {
            Clip::Cowbell | Clip::JungleBird => {
                self.cowbell.or(self.rider).unwrap_or(Vector3::ZERO)
            }
            Clip::CrowdCheer | Clip::CrowdApplause => {
                self.crowd.or(self.rider).unwrap_or(Vector3::ZERO)
            }
            _ => self.rider.unwrap_or(Vector3::ZERO),
        }
    }
}

fn world_clip(clip: Clip) -> bool {
    matches!(
        clip,
        Clip::Cowbell | Clip::JungleBird | Clip::CrowdCheer | Clip::CrowdApplause
    )
}

fn spatial_layer(layer: Layer) -> bool {
    matches!(layer, Layer::Stream | Layer::Crowd)
}

/// Looping layers and a small pool of one-shots.
#[derive(GodotClass)]
#[class(base = Node)]
pub struct SoundPlayer {
    base: Base<Node>,
    director: Director,
    voice_director: VoiceDirector,
    voice_streams: HashMap<String, Gd<AudioStream>>,
    voice_player: Option<Gd<AudioStreamPlayer>>,
    voice_files_ok: i32,
    voice_files_missing: i32,
    streams: Vec<Option<Gd<AudioStream>>>,
    loop_streams: HashMap<String, Gd<AudioStream>>,
    layer_loop_id: Vec<Option<String>>,
    layers: Vec<Option<Gd<AudioStreamPlayer>>>,
    stream_player: Option<Gd<AudioStreamPlayer3D>>,
    crowd_player: Option<Gd<AudioStreamPlayer3D>>,
    pool: Vec<Gd<AudioStreamPlayer>>,
    pool_at: usize,
    world_pool: Vec<Gd<AudioStreamPlayer3D>>,
    world_pool_at: usize,
    world_pool_timers: [Option<TimedWorldShot>; WORLD_POOL],
    jungle_bird_index: usize,
    emitters: WorldEmitters,
    ambient_bus: StringName,
    effects_bus: StringName,
    voice_bus: StringName,
    ambient_index: i32,
    effects_index: i32,
    voice_index: i32,
    ambient_created: bool,
    effects_created: bool,
    voice_created: bool,
    ambient_percent: u8,
    effects_percent: u8,
    announcer_percent: u8,
    files_ok: i32,
    files_missing: i32,
    logged: [f32; Layer::ALL.len()],
    coast_logged: bool,
    demo: Option<Demo>,
    capture_path: Option<String>,
    capture_fx: Option<Gd<AudioEffectCapture>>,
    pcm: Vec<f32>,
    capture_done: bool,
    next_capture_log: f32,
    started: bool,
}

#[godot_api]
impl INode for SoundPlayer {
    fn init(base: Base<Node>) -> Self {
        Self {
            base,
            director: Director::new(1),
            voice_director: VoiceDirector::new(1),
            voice_streams: HashMap::new(),
            voice_player: None,
            voice_files_ok: 0,
            voice_files_missing: 0,
            streams: Vec::new(),
            loop_streams: HashMap::new(),
            layer_loop_id: Vec::new(),
            layers: Vec::new(),
            stream_player: None,
            crowd_player: None,
            pool: Vec::new(),
            pool_at: 0,
            world_pool: Vec::new(),
            world_pool_at: 0,
            world_pool_timers: [None; WORLD_POOL],
            jungle_bird_index: 0,
            emitters: WorldEmitters::default(),
            ambient_bus: StringName::from("Ambient"),
            effects_bus: StringName::from("Effects"),
            voice_bus: StringName::from("Voice"),
            ambient_index: -1,
            effects_index: -1,
            voice_index: -1,
            ambient_created: false,
            effects_created: false,
            voice_created: false,
            ambient_percent: 0,
            effects_percent: 0,
            announcer_percent: 0,
            files_ok: 0,
            files_missing: 0,
            logged: [0.0; Layer::ALL.len()],
            coast_logged: false,
            demo: None,
            capture_path: None,
            capture_fx: None,
            pcm: Vec::new(),
            capture_done: false,
            next_capture_log: 0.0,
            started: false,
        }
    }

    fn ready(&mut self) {
        if self.started {
            return;
        }
        self.ensure_buses();
        self.load_clips();
        self.load_voice_clips();
        self.make_layers();
        self.make_spatial_layers();
        self.make_pool();
        self.make_world_pool();
        self.make_voice_player();
        self.started = true;
        let line = self.report_line();
        eprintln!("{line}");
        eprintln!(
            "PENGUIN_PASS_VOICE files={} missing={}",
            self.voice_files_ok, self.voice_files_missing
        );
    }

    fn exit_tree(&mut self) {
        self.finish_capture();
        self.stop_record();
        for slot in &mut self.layers {
            free_player(slot.take());
        }
        free_player_3d(self.stream_player.take());
        free_player_3d(self.crowd_player.take());
        let pool = std::mem::take(&mut self.pool);
        for player in pool {
            free_player(Some(player));
        }
        let world_pool = std::mem::take(&mut self.world_pool);
        self.world_pool_timers = [None; WORLD_POOL];
        for player in world_pool {
            free_player_3d(Some(player));
        }
        free_player(self.voice_player.take());
        self.remove_buses();
    }
}

impl SoundPlayer {
    /// Slider positions, 0 to 100. Zero pauses that bus's streams.
    pub fn set_volumes(&mut self, ambient: u8, effects: u8, announcer: u8) {
        self.ambient_percent = ambient.min(100);
        self.effects_percent = effects.min(100);
        self.announcer_percent = announcer.min(100);
        if self.started {
            self.apply_buses();
        }
    }

    /// Record a scripted ride to `path`. The mix ignores the live ride.
    pub fn arm_capture(&mut self, path: &str) {
        self.capture_path = Some(path.to_owned());
        self.demo = Some(Demo::new());
        self.set_volumes(80, 80, 80);
        if self.started {
            self.start_record();
        }
    }

    /// World sites for the stream, crowd, and cowbell. Call before [`Self::sync`].
    pub fn set_world_emitters(&mut self, emitters: WorldEmitters) {
        self.emitters = emitters;
        self.place_spatial_layers();
    }

    /// Queue a stinger for the next frame. Ignored while a capture is running.
    pub fn push_event(&mut self, event: SoundEvent) {
        if self.demo.is_some() {
            return;
        }
        self.director.push(event);
    }

    /// Queue coach cues from a ride event. Ignored during capture demo playback.
    pub fn note_voice_event(&mut self, event: &RideEvent) {
        if self.demo.is_some() {
            return;
        }
        self.voice_director.note_event(event);
    }

    /// Advance the coach director and play the next line. Returns whether speech is active.
    pub fn sync_voice(&mut self, input: VoiceTickInput, dt: f32) -> bool {
        if !self.started {
            return false;
        }
        if self.demo.is_some() {
            self.stop_voice();
            return false;
        }
        if self.voice_director.speaking() {
            let playing = self
                .voice_player
                .as_ref()
                .is_some_and(|player| player.is_playing());
            if !playing {
                self.voice_director.note_finished();
            }
        }
        if !input.riding || input.paused || input.announcer == "off" {
            self.stop_voice();
        }
        if let Some(speak) = self.voice_director.tick(&input, dt) {
            self.play_speak(speak);
        }
        self.voice_director.speaking() && self.announcer_percent > 0
    }

    /// One frame. `true` when a capture has been written and the game should quit.
    pub fn sync(&mut self, input: RideInput, dt: f32, cast: Option<&Session>) -> bool {
        if !self.started {
            return false;
        }
        if self.capture_done {
            return true;
        }
        if self.demo.is_some() || cast.is_some() {
            self.start_record();
            let offset = self.pcm.len();
            self.drain_capture();
            if let Some(session) = cast {
                session.push_tv_cast_audio(self.pcm[offset..].as_chunks::<2>().0);
            }
            if self.demo.is_none() {
                self.pcm.clear();
            }
        } else {
            self.stop_record();
        }
        let (input, event) = if let Some(demo) = self.demo.as_mut() {
            let (input, event) = demo.advance(dt);
            (input, event)
        } else {
            (input, None)
        };
        if let Some(event) = event {
            self.director.push(event);
        }
        let mix = self.director.step(&input, dt);
        self.place_spatial_layers();
        if self.audible() {
            self.apply(&mix);
            self.log_changes(&mix);
        }
        self.tick_world_shots(dt);
        if self.demo.is_some() {
            let t = self.demo.as_ref().map(|demo| demo.t).unwrap_or(0.0);
            if t >= self.next_capture_log {
                self.log_capture(t, &mix);
                self.next_capture_log = t + 0.5;
            }
            if t >= DEMO_SECS {
                self.finish_capture();
                self.capture_done = true;
                return true;
            }
        }
        false
    }

    /// Power the scripted ride wants, while a capture is running.
    #[must_use]
    pub fn demo_power_w(&self) -> Option<f32> {
        self.demo
            .as_ref()
            .map(|demo| pp_view::sound::demo_input(demo.t).power_w)
    }

    /// `PENGUIN_PASS_SOUND files=<n> missing=<n>`.
    #[must_use]
    pub fn report_line(&self) -> String {
        format!(
            "PENGUIN_PASS_SOUND files={} missing={}",
            self.files_ok, self.files_missing
        )
    }

    fn audible(&self) -> bool {
        self.ambient_percent > 0 || self.effects_percent > 0
    }

    fn load_clips(&mut self) {
        self.streams.clear();
        self.files_ok = 0;
        self.files_missing = 0;
        for clip in Clip::ALL {
            match load_ogg(clip.file(), clip.loops()) {
                Some(stream) => {
                    self.streams.push(Some(stream));
                    self.files_ok += 1;
                }
                None => {
                    self.streams.push(None);
                    self.files_missing += 1;
                    eprintln!("PENGUIN_PASS_SOUND missing {}", clip.file());
                }
            }
        }
    }

    fn make_layers(&mut self) {
        for layer in Layer::ALL {
            let player = if spatial_layer(layer) {
                None
            } else {
                layer.clip().and_then(|clip| {
                    let stream = self.stream(clip)?;
                    let bus = if clip.ambient() {
                        self.ambient_bus.clone()
                    } else {
                        self.effects_bus.clone()
                    };
                    let mut player = self.spawn(&format!("Layer{}", layer.name()), &bus);
                    player.set_stream(&stream);
                    Some(player)
                })
            };
            self.layers.push(player);
            self.layer_loop_id.push(None);
        }
    }

    fn make_spatial_layers(&mut self) {
        self.stream_player = self.spawn_spatial_layer(Layer::Stream);
        self.crowd_player = self.spawn_spatial_layer(Layer::Crowd);
        self.place_spatial_layers();
    }

    fn spawn_spatial_layer(&mut self, layer: Layer) -> Option<Gd<AudioStreamPlayer3D>> {
        let clip = layer.clip()?;
        let stream = self.stream(clip)?;
        let bus = if clip.ambient() {
            self.ambient_bus.clone()
        } else {
            self.effects_bus.clone()
        };
        let mut player = self.spawn_3d(&format!("Layer{}", layer.name()), &bus);
        player.set_stream(&stream);
        Some(player)
    }

    fn make_pool(&mut self) {
        for index in 0..POOL {
            let name = format!("Shot{index}");
            let bus = self.effects_bus.clone();
            let player = self.spawn(&name, &bus);
            self.pool.push(player);
        }
    }

    fn make_world_pool(&mut self) {
        for index in 0..WORLD_POOL {
            let name = format!("WorldShot{index}");
            let bus = self.ambient_bus.clone();
            let player = self.spawn_3d(&name, &bus);
            self.world_pool.push(player);
        }
    }

    fn make_voice_player(&mut self) {
        let bus = self.voice_bus.clone();
        let mut player = self.spawn("Voice", &bus);
        player.set_volume_db(VOICE_MAKEUP_DB);
        self.voice_player = Some(player);
    }

    fn load_voice_clips(&mut self) {
        self.voice_streams.clear();
        self.voice_files_ok = 0;
        self.voice_files_missing = 0;
        for folder in ["puck", "zephyr"] {
            for line_id in voice_line_ids() {
                let file = format!("voice/{folder}/{line_id}.ogg");
                let key = format!("{folder}/{line_id}");
                match load_ogg(&file, false) {
                    Some(stream) => {
                        self.voice_streams.insert(key, stream);
                        self.voice_files_ok += 1;
                    }
                    None => {
                        self.voice_files_missing += 1;
                        eprintln!("PENGUIN_PASS_VOICE optional-missing {file}");
                    }
                }
            }
        }
    }

    fn play_speak(&mut self, speak: Speak) {
        if self.announcer_percent == 0 {
            self.voice_director.note_finished();
            return;
        }
        let key = format!("{}/{}", speak.folder, speak.line_id);
        let Some(stream) = self.voice_streams.get(&key).cloned() else {
            eprintln!("PENGUIN_PASS_VOICE missing {}", speak.line_id);
            self.voice_director.note_finished();
            return;
        };
        let Some(mut player) = self.voice_player.clone() else {
            self.voice_director.note_finished();
            return;
        };
        player.set_stream(&stream);
        player.set_stream_paused(false);
        player.play();
    }

    fn stop_voice(&mut self) {
        if let Some(mut player) = self.voice_player.clone()
            && player.is_playing()
        {
            player.stop();
        }
        if self.voice_director.speaking() {
            self.voice_director.note_finished();
        }
    }

    fn spawn(&mut self, name: &str, bus: &StringName) -> Gd<AudioStreamPlayer> {
        let mut player = AudioStreamPlayer::new_alloc();
        player.set_name(name);
        player.set_bus(bus);
        self.base_mut().add_child(&player);
        player
    }

    fn spawn_3d(&mut self, name: &str, bus: &StringName) -> Gd<AudioStreamPlayer3D> {
        let mut player = AudioStreamPlayer3D::new_alloc();
        player.set_name(name);
        player.set_bus(bus);
        // Mix curves in `pp-view` already fade with proximity. Godot pans.
        player.set_attenuation_model(AttenuationModel::DISABLED);
        player.set_attenuation_filter_cutoff_hz(SPATIAL_FILTER_OFF_HZ);
        player.set_doppler_tracking(DopplerTracking::DISABLED);
        player.set_panning_strength(1.0);
        self.base_mut().add_child(&player);
        player
    }

    fn place_spatial_layers(&mut self) {
        if let (Some(player), Some(origin)) = (self.stream_player.as_mut(), self.emitters.stream) {
            player.set_global_position(origin);
        }
        if let (Some(player), Some(origin)) = (self.crowd_player.as_mut(), self.emitters.crowd) {
            player.set_global_position(origin);
        }
    }

    fn apply(&mut self, mix: &Mix) {
        for (index, layer) in Layer::ALL.iter().enumerate() {
            let out = mix.layer(*layer);
            let loop_clip = out.loop_clip_id.as_deref().and_then(|id| {
                if self.layer_loop_id.get(index).and_then(Option::as_deref) == Some(id) {
                    return None;
                }
                self.loop_stream(id).map(|stream| (id.to_owned(), stream))
            });
            if spatial_layer(*layer) {
                self.apply_spatial_layer(*layer, out.level, out.pitch, loop_clip);
                continue;
            }
            let Some(player) = self.layers.get_mut(index).and_then(Option::as_mut) else {
                continue;
            };
            if let Some((id, stream)) = loop_clip {
                player.set_stream(&stream);
                if let Some(slot) = self.layer_loop_id.get_mut(index) {
                    *slot = Some(id);
                }
            }
            apply_flat_voice(player, out.level, out.pitch);
        }
        let cues: Vec<Cue> = mix.cues().iter().copied().flatten().collect();
        for cue in cues {
            self.play_cue(cue);
        }
    }

    fn apply_spatial_layer(
        &mut self,
        layer: Layer,
        level: f32,
        pitch: f32,
        loop_clip: Option<(String, Gd<AudioStream>)>,
    ) {
        let index = Layer::ALL.iter().position(|item| *item == layer);
        let player = match layer {
            Layer::Stream => self.stream_player.as_mut(),
            Layer::Crowd => self.crowd_player.as_mut(),
            _ => None,
        };
        let Some(player) = player else {
            return;
        };
        if let Some((_, stream)) = loop_clip.as_ref() {
            player.set_stream(stream);
        }
        apply_spatial_voice(player, level, pitch);
        if let Some((id, _)) = loop_clip
            && let Some(index) = index
            && let Some(slot) = self.layer_loop_id.get_mut(index)
        {
            *slot = Some(id);
        }
    }

    fn play_cue(&mut self, cue: Cue) {
        let Some(stream) = self.stream(cue.clip) else {
            return;
        };
        if world_clip(cue.clip) {
            self.play_world_cue(cue, stream);
            return;
        }
        if self.pool.is_empty() {
            return;
        }
        let index = self.pool_at % self.pool.len();
        self.pool_at = index + 1;
        let bus = if cue.clip.ambient() {
            self.ambient_bus.clone()
        } else {
            self.effects_bus.clone()
        };
        let mut player = self.pool[index].clone();
        player.set_bus(&bus);
        player.set_stream(&stream);
        player.set_pitch_scale(cue.pitch.max(0.05));
        player.set_volume_db(gain_db(cue.gain));
        player.set_stream_paused(false);
        player.play();
    }

    fn play_world_cue(&mut self, cue: Cue, stream: Gd<AudioStream>) {
        if self.world_pool.is_empty() {
            return;
        }
        let index = self.world_pool_at % self.world_pool.len();
        self.world_pool_at = index + 1;
        let bus = if cue.clip.ambient() {
            self.ambient_bus.clone()
        } else {
            self.effects_bus.clone()
        };
        let mut player = self.world_pool[index].clone();
        player.set_bus(&bus);
        player.set_stream(&stream);
        player.set_pitch_scale(cue.pitch.max(0.05));
        player.set_stream_paused(false);
        if cue.clip == Clip::JungleBird {
            let call = self.jungle_bird_index;
            self.jungle_bird_index = call.wrapping_add(1);
            let offset = JUNGLE_BIRD_OFFSETS_SECS[call % JUNGLE_BIRD_OFFSETS_SECS.len()];
            let base = self.emitters.cue_origin(cue.clip);
            let side = if call.is_multiple_of(2) {
                base
            } else if let (Some(rider), Some(side_site)) =
                (self.emitters.rider, self.emitters.cowbell)
            {
                rider + (rider - side_site)
            } else {
                base
            };
            player.set_global_position(side + Vector3::new(0.0, 5.0, 0.0));
            player.set_volume_db(gain_db(0.0));
            player.play_ex().from_position(offset).done();
            self.world_pool_timers[index] = Some(TimedWorldShot {
                elapsed: 0.0,
                duration: JUNGLE_BIRD_CALL_SECS,
                fade_in: JUNGLE_BIRD_FADE_IN_SECS,
                fade_out: JUNGLE_BIRD_FADE_OUT_SECS,
                base_gain: cue.gain,
            });
        } else {
            self.world_pool_timers[index] = None;
            player.set_volume_db(gain_db(cue.gain));
            player.set_global_position(self.emitters.cue_origin(cue.clip));
            player.play();
        }
    }

    fn tick_world_shots(&mut self, dt: f32) {
        let dt = if dt.is_finite() {
            dt.clamp(0.0, 0.1)
        } else {
            0.0
        };
        for (index, slot) in self.world_pool_timers.iter_mut().enumerate() {
            let Some(shot) = slot.as_mut() else {
                continue;
            };
            let Some(player) = self.world_pool.get_mut(index) else {
                *slot = None;
                continue;
            };
            shot.elapsed += dt;
            if shot.elapsed >= shot.duration || !player.is_playing() {
                if player.is_playing() {
                    player.stop();
                }
                *slot = None;
                continue;
            }
            let fade_in = if shot.fade_in > 0.0 {
                (shot.elapsed / shot.fade_in).clamp(0.0, 1.0)
            } else {
                1.0
            };
            let remain = (shot.duration - shot.elapsed).max(0.0);
            let fade_out = if shot.fade_out > 0.0 {
                (remain / shot.fade_out).clamp(0.0, 1.0)
            } else {
                1.0
            };
            let envelope = fade_in.min(fade_out);
            player.set_volume_db(gain_db(shot.base_gain * envelope));
        }
    }

    fn stream(&self, clip: Clip) -> Option<Gd<AudioStream>> {
        let index = Clip::ALL.iter().position(|item| *item == clip)?;
        self.streams.get(index).and_then(Clone::clone)
    }

    fn loop_stream(&mut self, id: &str) -> Option<Gd<AudioStream>> {
        if let Some(stream) = self.loop_streams.get(id) {
            return Some(stream.clone());
        }
        let file = format!("{id}.ogg");
        let stream = load_ogg(&file, true)?;
        self.loop_streams.insert(id.to_owned(), stream.clone());
        Some(stream)
    }

    fn log_changes(&mut self, mix: &Mix) {
        if mix.coasting() != self.coast_logged {
            self.coast_logged = mix.coasting();
            let bit = if self.coast_logged { 1 } else { 0 };
            eprintln!("PENGUIN_PASS_SOUND coasting={bit}");
        }
        for (index, layer) in Layer::ALL.iter().enumerate() {
            let level = mix.layer(*layer).level;
            let previous = self.logged[index];
            let crossed = (previous < 0.05 && level >= 0.05) || (previous >= 0.05 && level < 0.05);
            if crossed || (level - previous).abs() >= 0.1 {
                self.logged[index] = level;
                eprintln!(
                    "PENGUIN_PASS_SOUND {} level={:.2} pitch={:.2}",
                    layer.name(),
                    level,
                    mix.layer(*layer).pitch
                );
            }
        }
    }

    fn log_capture(&self, t: f32, mix: &Mix) {
        let mut ambient = 0.0;
        let mut effects = 0.0;
        for layer in Layer::ALL {
            let level = mix.layer(layer).level;
            match layer.clip() {
                Some(clip) if clip.ambient() => ambient += level,
                _ => effects += level,
            }
        }
        eprintln!(
            "PENGUIN_PASS_SOUND t={t:.1} ambient={ambient:.2} effects={effects:.2} ratchet={:.2} tyre={:.2} drivetrain={:.2} wind={:.2} breath={:.2}",
            mix.layer(Layer::Ratchet).level,
            mix.layer(Layer::Tyre).level,
            mix.layer(Layer::Drivetrain).level,
            mix.layer(Layer::WindRush).level,
            mix.layer(Layer::Breath).level,
        );
    }

    fn start_record(&mut self) {
        if self.capture_fx.is_some() {
            return;
        }
        let mut capture = AudioEffectCapture::new_gd();
        capture.set_buffer_length(if self.demo.is_some() { 12.0 } else { 0.25 });
        let effect = capture.clone().upcast::<AudioEffect>();
        AudioServer::singleton().add_bus_effect(0, &effect);
        self.capture_fx = Some(capture);
    }

    fn stop_record(&mut self) {
        let Some(capture) = self.capture_fx.take() else {
            return;
        };
        let mut server = AudioServer::singleton();
        for index in 0..server.get_bus_effect_count(0) {
            if server
                .get_bus_effect(0, index)
                .is_some_and(|effect| effect.instance_id() == capture.instance_id())
            {
                server.remove_bus_effect(0, index);
                break;
            }
        }
    }

    fn drain_capture(&mut self) {
        let available = self
            .capture_fx
            .as_ref()
            .map(|capture| capture.get_frames_available())
            .unwrap_or(0);
        if available <= 0 {
            return;
        }
        let Some(capture) = self.capture_fx.clone() else {
            return;
        };
        let frames = capture.get_buffer(available);
        for frame in frames.as_slice() {
            self.pcm.push(frame.x);
            self.pcm.push(frame.y);
        }
    }

    fn finish_capture(&mut self) {
        let Some(path) = self.capture_path.take() else {
            return;
        };
        if self.capture_fx.is_none() && self.pcm.is_empty() {
            return;
        }
        self.drain_capture();
        self.stop_record();
        let rate = AudioServer::singleton().get_mix_rate();
        match write_wav(&path, rate, &self.pcm) {
            Ok(peak) => eprintln!(
                "PENGUIN_PASS_SOUND capture={path} frames={} rate={rate:.0} peak={peak:.3}",
                self.pcm.len() / 2
            ),
            Err(err) => eprintln!("PENGUIN_PASS_SOUND capture={path} save={err}"),
        }
    }

    fn ensure_buses(&mut self) {
        self.ambient_index = ensure_bus("Ambient", &mut self.ambient_created);
        self.effects_index = ensure_bus("Effects", &mut self.effects_created);
        self.voice_index = ensure_bus("Voice", &mut self.voice_created);
        self.apply_buses();
    }

    fn apply_buses(&mut self) {
        apply_bus(self.ambient_index, self.ambient_percent);
        apply_bus(self.effects_index, self.effects_percent);
        apply_bus(self.voice_index, self.announcer_percent);
    }

    fn remove_buses(&mut self) {
        remove_bus(self.voice_index, self.voice_created);
        remove_bus(self.effects_index, self.effects_created);
        remove_bus(self.ambient_index, self.ambient_created);
        self.ambient_created = false;
        self.effects_created = false;
        self.voice_created = false;
    }
}

fn ensure_bus(label: &str, created: &mut bool) -> i32 {
    let mut server = AudioServer::singleton();
    let name = StringName::from(label);
    let existing = server.get_bus_index(&name);
    if existing >= 0 {
        *created = false;
        return existing;
    }
    server.add_bus();
    let index = server.get_bus_count() - 1;
    server.set_bus_name(index, label);
    server.set_bus_send(index, &StringName::from("Master"));
    *created = true;
    index
}

fn apply_bus(index: i32, percent: u8) {
    if index < 0 {
        return;
    }
    let mut server = AudioServer::singleton();
    match pp_view::music::volume_db(percent) {
        Some(db) => {
            server.set_bus_mute(index, false);
            server.set_bus_volume_db(index, db);
        }
        None => server.set_bus_mute(index, true),
    }
}

fn remove_bus(index: i32, created: bool) {
    if !created || index <= 0 {
        return;
    }
    let mut server = AudioServer::singleton();
    if index < server.get_bus_count() {
        let name = server.get_bus_name(index);
        if name == "Ambient" || name == "Effects" || name == "Voice" {
            server.remove_bus(index);
        }
    }
}

fn apply_flat_voice(player: &mut Gd<AudioStreamPlayer>, level: f32, pitch: f32) {
    player.set_volume_db(gain_db(level));
    player.set_pitch_scale(pitch.max(0.05));
    if level < 0.02 {
        if player.is_playing() {
            player.set_stream_paused(true);
        }
    } else if player.is_playing() {
        player.set_stream_paused(false);
    } else {
        player.play();
    }
}

fn apply_spatial_voice(player: &mut Gd<AudioStreamPlayer3D>, level: f32, pitch: f32) {
    player.set_volume_db(gain_db(level));
    player.set_pitch_scale(pitch.max(0.05));
    if level < 0.02 {
        if player.is_playing() {
            player.set_stream_paused(true);
        }
    } else if player.is_playing() {
        player.set_stream_paused(false);
    } else {
        player.play();
    }
}

fn free_player(player: Option<Gd<AudioStreamPlayer>>) {
    let Some(mut player) = player else {
        return;
    };
    if player.is_instance_valid() {
        player.set_stream_paused(false);
        player.stop();
        player.free();
    }
}

fn free_player_3d(player: Option<Gd<AudioStreamPlayer3D>>) {
    let Some(mut player) = player else {
        return;
    };
    if player.is_instance_valid() {
        player.set_stream_paused(false);
        player.stop();
        player.free();
    }
}

fn load_ogg(file: &str, looping: bool) -> Option<Gd<AudioStream>> {
    let path = format!("res://assets/sfx/{file}");
    let gpath = GString::from(path.as_str());
    if !FileAccess::file_exists(&gpath) {
        return None;
    }
    let mut clip =
        AudioStreamOggVorbis::load_from_file(&gpath).or_else(|| load_ogg_buffer(&path))?;
    clip.set_loop(looping);
    Some(clip.upcast())
}

fn load_ogg_buffer(path: &str) -> Option<Gd<AudioStreamOggVorbis>> {
    let global = ProjectSettings::singleton().globalize_path(path);
    let bytes = std::fs::read(global.to_string()).ok()?;
    AudioStreamOggVorbis::load_from_buffer(&PackedByteArray::from(bytes.as_slice()))
}

fn write_wav(path: &str, rate: f32, interleaved: &[f32]) -> Result<f32, String> {
    if interleaved.is_empty() {
        return Err("no frames from the capture effect".to_owned());
    }
    let mut peak = 0.0_f32;
    let mut body = Vec::with_capacity(interleaved.len() * 2);
    for sample in interleaved {
        peak = peak.max(sample.abs());
        let clamped = sample.clamp(-1.0, 1.0);
        let value = (clamped * 32767.0).round() as i16;
        body.extend_from_slice(&value.to_le_bytes());
    }
    let rate_u = u32::try_from(rate.round().max(1.0) as i64).unwrap_or(44100);
    let channels = 2_u16;
    let bits = 16_u16;
    let block = channels * bits / 8;
    let byte_rate = rate_u * u32::from(block);
    let data_len = u32::try_from(body.len()).unwrap_or(u32::MAX);
    let mut file = Vec::with_capacity(44 + body.len());
    file.extend_from_slice(b"RIFF");
    file.extend_from_slice(&(36 + data_len).to_le_bytes());
    file.extend_from_slice(b"WAVEfmt ");
    file.extend_from_slice(&16_u32.to_le_bytes());
    file.extend_from_slice(&1_u16.to_le_bytes());
    file.extend_from_slice(&channels.to_le_bytes());
    file.extend_from_slice(&rate_u.to_le_bytes());
    file.extend_from_slice(&byte_rate.to_le_bytes());
    file.extend_from_slice(&block.to_le_bytes());
    file.extend_from_slice(&bits.to_le_bytes());
    file.extend_from_slice(b"data");
    file.extend_from_slice(&data_len.to_le_bytes());
    file.extend_from_slice(&body);
    std::fs::write(path, file).map_err(|err| err.to_string())?;
    Ok(peak)
}

fn voice_line_ids() -> Vec<String> {
    let json: serde_json::Value = serde_json::from_str(include_str!(
        "../../../godot/assets/sfx/voice/voice-cues.json"
    ))
    .unwrap_or_default();
    let mut ids = Vec::new();
    let Some(cues) = json.get("cues").and_then(|value| value.as_object()) else {
        return ids;
    };
    for entry in cues.values() {
        let Some(lines) = entry.get("lines").and_then(|value| value.as_array()) else {
            continue;
        };
        for line in lines {
            if let Some(id) = line.get("id").and_then(|value| value.as_str())
                && !ids.iter().any(|existing| existing == id)
            {
                ids.push(id.to_owned());
            }
        }
    }
    ids.sort();
    ids
}

fn gain_db(amplitude: f32) -> f32 {
    if amplitude <= 0.000_1 {
        -80.0
    } else {
        20.0 * amplitude.clamp(0.0, 1.0).log10()
    }
}
