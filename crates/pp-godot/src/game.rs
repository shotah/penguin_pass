//! Ride session. Owns the world, the rider, the camera, the HUD, and the menu.
//!
//! Each frame reads the trainer through [`pp_session::Session`], steps the
//! ride, publishes telemetry, then moves the bike and the HUD. The session
//! owns the physics, the trainer link, and the companion dashboard.

use std::collections::{HashMap, VecDeque};
use std::io::BufWriter;
use std::path::PathBuf;
use std::rc::Rc;
use std::sync::Arc;

use godot::classes::file_access::ModeFlags;
use godot::classes::image::Format as ImageFormat;
use godot::classes::input::MouseMode;
use godot::classes::node::PhysicsInterpolationMode;
use godot::classes::node::ProcessMode;
use godot::classes::rendering_device::DataFormat;
use godot::classes::rendering_device::TextureUsageBits;
use godot::classes::{
    FileAccess, INode3D, Input, InputEvent, InputEventJoypadButton, InputEventJoypadMotion,
    InputEventKey, InputEventMouseButton, InputEventMouseMotion, Node3D, RenderingServer, Time,
};
use godot::global::MouseButton;
use godot::obj::{Base, Gd, WithBaseField};
use godot::prelude::*;
use pp_core::{Telemetry, TrainerSample};
use pp_course::{Course, CrossingStyle, PathSample, is_route_id};
use pp_session::{Session, Settings};

use crate::camera::ChaseDynamics;
use crate::camera::{CameraRig, MenuFrame};
use crate::fake_trainer::FakeHub;
use crate::hud::Hud;
use crate::input_map;
use crate::launch::{self, Launch, TrainerMode};
use crate::menu::{self, Command, Effect, RideMenu};
use crate::music::{CourseMood, MusicPlayer, MusicScene};
use crate::rider::Rider;
use crate::screens::Screens;
use crate::sim::{self, SimRider};
use crate::world;
use pp_session::CourseChoice;
use pp_session::{JoinTarget, RideState, TogetherStatus, Visibility as NetVisibility};
use pp_view::camera::{
    self, CameraMode, ChaseContext, CrossingSpan, ExpFollow, ScenicSpot, TRAIL_CAMERA_YAW_TAU_S,
    TRAIL_TURN_TAU_S, YawFollow, road_corner_lean_rad,
};
use pp_view::shell::{
    CourseCard, CourseLoadStage, Screen, Shell, ShellEffect, course_loading_banner,
};
use pp_view::together::{
    self, NetNotice, NetTraceSnapshot, Page, Together, TogetherEffect, feed_from_status,
    net_status_line, net_trace_snapshot, rules_from_lobby, session_visibility, start_line_text,
    toast as net_toast,
};

#[derive(Clone, Copy)]
enum ScreenshotLayout {
    Rgb8,
    Rgba8,
    Bgr8,
    Bgra8,
}

impl ScreenshotLayout {
    fn bytes_per_pixel(self) -> usize {
        match self {
            Self::Rgb8 | Self::Bgr8 => 3,
            Self::Rgba8 | Self::Bgra8 => 4,
        }
    }
}

struct PendingScreenshot {
    path: PathBuf,
    width: u32,
    height: u32,
    layout: ScreenshotLayout,
}

impl PendingScreenshot {
    fn expected_bytes(&self) -> usize {
        self.width as usize * self.height as usize * self.layout.bytes_per_pixel()
    }
}

/// Which radio wrote a hold. One radio dropping must not clear the other.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum PadSource {
    Zwift,
    OpenBike,
}

/// Hold a radio can keep. Both radios release through this.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum PadHold {
    Up,
    Down,
    Brake,
    Steer,
    Look,
}

/// One radio's held power, brake, look, and steer.
#[derive(Clone, Copy, Debug, Default)]
struct PadSide {
    up: bool,
    down: bool,
    brake: bool,
    brake_amount: f32,
    /// Analog look yaw, `-1..=1`. Applied each riding frame.
    look: f32,
    /// Last analog steer side: `-1` left, `1` right, `0` dead zone.
    steer_dir: i8,
}

/// Held pad power and brake. Zwift and OpenBikeControl each keep a side.
#[derive(Clone, Copy, Debug, Default)]
struct PadHolds {
    zwift: PadSide,
    openbike: PadSide,
}

impl PadHolds {
    fn side(&self, source: PadSource) -> &PadSide {
        match source {
            PadSource::Zwift => &self.zwift,
            PadSource::OpenBike => &self.openbike,
        }
    }

    fn side_mut(&mut self, source: PadSource) -> &mut PadSide {
        match source {
            PadSource::Zwift => &mut self.zwift,
            PadSource::OpenBike => &mut self.openbike,
        }
    }

    fn up(&self) -> bool {
        self.zwift.up || self.openbike.up
    }

    fn down(&self) -> bool {
        self.zwift.down || self.openbike.down
    }

    fn brake(&self) -> bool {
        self.zwift.brake || self.openbike.brake
    }

    fn brake_amount(&self) -> f32 {
        self.zwift.brake_amount.max(self.openbike.brake_amount)
    }

    fn look(&self) -> f32 {
        if self.openbike.look != 0.0 {
            self.openbike.look
        } else {
            self.zwift.look
        }
    }

    fn steer_dir(&self, source: PadSource) -> i8 {
        self.side(source).steer_dir
    }

    fn set_up(&mut self, source: PadSource, held: bool) {
        self.side_mut(source).up = held;
    }

    fn set_down(&mut self, source: PadSource, held: bool) {
        self.side_mut(source).down = held;
    }

    fn set_brake(&mut self, source: PadSource, held: bool) {
        self.side_mut(source).brake = held;
    }

    fn set_brake_amount(&mut self, source: PadSource, amount: f32) {
        self.side_mut(source).brake_amount = amount;
    }

    fn set_look(&mut self, source: PadSource, look: f32) {
        self.side_mut(source).look = look;
    }

    fn set_steer_dir(&mut self, source: PadSource, dir: i8) {
        self.side_mut(source).steer_dir = dir;
    }

    fn clear(&mut self) {
        *self = Self::default();
    }

    fn clear_source(&mut self, source: PadSource) {
        *self.side_mut(source) = PadSide::default();
    }

    fn clear_brake(&mut self) {
        self.zwift.brake = false;
        self.zwift.brake_amount = 0.0;
        self.openbike.brake = false;
        self.openbike.brake_amount = 0.0;
    }

    fn clear_look_and_steer(&mut self) {
        self.zwift.look = 0.0;
        self.zwift.steer_dir = 0;
        self.openbike.look = 0.0;
        self.openbike.steer_dir = 0;
    }

    fn release_hold(&mut self, source: PadSource, hold: PadHold) {
        match hold {
            PadHold::Up => self.set_up(source, false),
            PadHold::Down => self.set_down(source, false),
            PadHold::Brake => {
                self.set_brake(source, false);
                self.set_brake_amount(source, 0.0);
            }
            PadHold::Steer => self.set_steer_dir(source, 0),
            PadHold::Look => self.set_look(source, 0.0),
        }
    }

    /// Release the hold this Zwift button was keeping.
    fn release_zwift(&mut self, button: pp_controllers::Button) {
        if matches!(
            button,
            pp_controllers::Button::Up
                | pp_controllers::Button::Plus
                | pp_controllers::Button::ShiftUp
                | pp_controllers::Button::ShiftUpRight
                | pp_controllers::Button::ShiftDownRight
                | pp_controllers::Button::PowerUpRight
        ) {
            self.release_hold(PadSource::Zwift, PadHold::Up);
        }
        if matches!(
            button,
            pp_controllers::Button::Down
                | pp_controllers::Button::Minus
                | pp_controllers::Button::ShiftDown
                | pp_controllers::Button::ShiftDownLeft
                | pp_controllers::Button::ShiftUpLeft
                | pp_controllers::Button::PowerUpLeft
        ) {
            self.release_hold(PadSource::Zwift, PadHold::Down);
        }
        if matches!(button, pp_controllers::Button::B) {
            self.release_hold(PadSource::Zwift, PadHold::Brake);
        }
    }

    /// Release the hold this OpenBikeControl ID was keeping.
    fn release_openbike(&mut self, button_id: u8) {
        if matches!(
            button_id,
            pp_controllers::ID_SHIFT_UP
                | pp_controllers::ID_UP
                | pp_controllers::ID_INCREASE_DIFFICULTY
        ) {
            self.release_hold(PadSource::OpenBike, PadHold::Up);
        }
        if matches!(
            button_id,
            pp_controllers::ID_SHIFT_DOWN
                | pp_controllers::ID_DOWN
                | pp_controllers::ID_DECREASE_DIFFICULTY
        ) {
            self.release_hold(PadSource::OpenBike, PadHold::Down);
        }
        if button_id == pp_controllers::ID_BRAKE {
            self.release_hold(PadSource::OpenBike, PadHold::Brake);
        }
        if button_id == pp_controllers::ID_STEER_ANGLE {
            self.release_hold(PadSource::OpenBike, PadHold::Steer);
        }
        if button_id == pp_controllers::ID_LOOK_AROUND {
            self.release_hold(PadSource::OpenBike, PadHold::Look);
        }
    }
}

/// BLE and mDNS OpenBikeControl links. The frame loop drains both.
struct OpenBikeHub {
    ble: Option<Box<dyn pp_controllers::OpenBikeLink>>,
    mdns: Option<Box<dyn pp_controllers::OpenBikeLink>>,
    /// Last battery percent reported by each connected remote.
    battery: HashMap<String, u8>,
}

impl OpenBikeHub {
    fn new() -> Self {
        Self {
            ble: None,
            mdns: None,
            battery: HashMap::new(),
        }
    }

    fn is_idle(&self) -> bool {
        self.ble.is_none() && self.mdns.is_none()
    }

    fn start(&mut self) {
        if self.ble.is_none()
            && let Ok(mut link) = pp_controllers::spawn_ble_openbike()
        {
            link.connect_all();
            self.ble = Some(link);
        }
        if self.mdns.is_none()
            && let Ok(mut link) = pp_controllers::spawn_mdns_openbike()
        {
            link.connect_all();
            self.mdns = Some(link);
        }
    }

    fn stop(&mut self) -> bool {
        let mut dropped = false;
        if let Some(mut link) = self.ble.take() {
            link.disconnect();
            dropped = true;
        }
        if let Some(mut link) = self.mdns.take() {
            link.disconnect();
            dropped = true;
        }
        self.battery.clear();
        dropped
    }

    fn state(&self) -> Option<pp_controllers::LinkState> {
        let ble = self.ble.as_ref().map(|link| link.state());
        let mdns = self.mdns.as_ref().map(|link| link.state());
        combine_link_state(ble.as_ref(), mdns.as_ref())
    }

    fn drain_events(&mut self) -> Vec<pp_controllers::OpenBikeEvent> {
        let mut events = Vec::new();
        if let Some(link) = self.ble.as_mut() {
            events.extend(link.drain_events());
        }
        if let Some(link) = self.mdns.as_mut() {
            events.extend(link.drain_events());
        }
        for event in &events {
            match event {
                pp_controllers::OpenBikeEvent::Battery { id, percent, .. } => {
                    self.battery.insert(id.clone(), *percent);
                }
                pp_controllers::OpenBikeEvent::Status { id, status } => {
                    if let Some(percent) = status.battery_percent {
                        self.battery.insert(id.clone(), percent);
                    }
                }
                pp_controllers::OpenBikeEvent::Disconnected { id, .. } => {
                    self.battery.remove(id);
                }
                _ => {}
            }
        }
        events
    }

    /// Lowest reported charge among connected remotes, when any have reported.
    fn battery_percent(&self) -> Option<u8> {
        self.battery.values().copied().min()
    }

    fn send_haptic(&mut self, id: &str, command: pp_controllers::HapticCommand) {
        if let Some(link) = self.ble.as_mut() {
            link.send_haptic(id, command);
        }
        if let Some(link) = self.mdns.as_mut() {
            link.send_haptic(id, command);
        }
    }
}

/// Root of the Penguin Pass scene. `main.tscn` is this one node.
#[derive(GodotClass)]
#[class(base = Node3D)]
pub struct Game {
    base: Base<Node3D>,
    session: Option<Session>,
    /// Keyboard repeat. Power itself lives on the session.
    keys: SimRider,
    hub: Option<Arc<FakeHub>>,
    launch: Option<Launch>,
    menu: Option<RideMenu>,
    /// Trainer or heart rate opened straight from Title or Pause.
    /// Back closes that page instead of returning to the main settings list.
    settings_direct: bool,
    shell: Shell,
    screens: Option<Screens>,
    music: Option<Gd<MusicPlayer>>,
    music_dialog: Option<Gd<godot::classes::FileDialog>>,
    music_scene: MusicScene,
    music_report: String,
    last_announced: Option<String>,
    play_step: u32,
    settings_warning: String,
    hud: Option<Gd<Hud>>,
    /// Runtime HUD hide. `--no-hud` still wins in [`Self::present`].
    hud_hidden: bool,
    rider: Option<Gd<Rider>>,
    camera: Option<Gd<CameraRig>>,
    camera_mode: CameraMode,
    trail_turn: ExpFollow,
    road_kappa: ExpFollow,
    trail_yaw: YawFollow,
    lane: pp_view::lane::Lane,
    controllers: Option<Box<dyn pp_controllers::ControllerLink>>,
    openbike: OpenBikeHub,
    pads: PadHolds,
    lane_moved: bool,
    brake_used: bool,
    pad_badge: crate::hud::PadBadge,
    input_mode: pp_view::prompts::InputMode,
    input_locked: bool,
    pad_preview: bool,
    trainer_preview: Option<(String, String)>,
    ride_file: Option<pp_view::rides::RideFileNote>,
    fish: Option<crate::fish::FishSchool>,
    fish_preview: bool,
    fish_count: u32,
    fish_combo: u32,
    banners: Option<crate::banners::Banners>,
    atmosphere: Option<Gd<crate::world::Atmosphere>>,
    bots: Option<crate::bots::BotField>,
    ghost_rider: Option<Gd<Rider>>,
    ghost_distance_m: f64,
    last: Telemetry,
    theme_name: String,
    active_theme: crate::theme::Theme,
    theme_fallback: bool,
    scatter_count: i32,
    scatter_checksum: i64,
    scatter_violations: i32,
    asset_models: i32,
    asset_textures: i32,
    asset_sky: i32,
    unknown_kind_empty: bool,
    menu_hold: pp_view::hold::MenuHold,
    /// Set when the world has been built, so `ready` is idempotent on reload.
    started: bool,
    /// Milliseconds from `ready` start to the parts line.
    ready_ms: u64,
    /// Millisecond clock when the process may quit. The audio server needs
    /// real time, not a handful of uncapped frames, to drop playbacks.
    quit_at_ms: u64,
    sound: Option<Gd<crate::sound::SoundPlayer>>,
    course_load: Option<world::loader::CourseLoadJob>,
    course_load_gen: u64,
    start_when_ready: bool,
    together: Option<Together>,
    find_refresh_s: f64,
    together_page: Page,
    net_script_active: bool,
    last_net_trace: Option<NetTraceSnapshot>,
    net_boot_applied: bool,
    last_summary_results: Vec<String>,
    /// Asset manifest and mesh cache, loaded once per run.
    catalog: Option<Rc<crate::assets::Catalog>>,
    cached_workout_plans: Vec<pp_workout::Workout>,
    cached_workout_summaries: Vec<pp_session::WorkoutSummary>,
    workout_cache_valid: bool,
    last_together_feed: Option<TogetherStatus>,
    together_feed_s: f64,
    together_view_dirty: bool,
    /// Course geometry for rendering without borrowing the session each frame.
    scene_course: Arc<Course>,
    scene_field: Option<pp_world::Field>,
    scenic_spots: Vec<ScenicSpot>,
    mouse_look_drag: bool,
    endless_world: Option<world::stream::EndlessWorld>,
    closed_world: Option<world::stream::ClosedWorld>,
    pending_screenshots: VecDeque<PendingScreenshot>,
    tv_cast: crate::tv_cast::TvCastRig,
    boost_visual: pp_view::arcade::BoostVisualState,
    debug_powerup_override: Option<pp_session::PowerupKind>,
    /// When set, the sky uses this time and weather instead of the session clock.
    debug_sky: Option<(String, String)>,
}

#[godot_api]
impl INode3D for Game {
    fn exit_tree(&mut self) {
        if let Some(job) = self.course_load.take() {
            job.cancel_and_cleanup();
        }
        let mut game_node = self.base_mut().clone();
        let mut hud = self.hud.clone();
        self.tv_cast.deactivate(&mut game_node, hud.as_mut());
    }

    fn init(base: Base<Node3D>) -> Self {
        Self {
            base,
            session: None,
            keys: SimRider::default(),
            hub: None,
            launch: None,
            menu: None,
            settings_direct: false,
            shell: Shell::new(false),
            screens: None,
            music: None,
            music_dialog: None,
            music_scene: MusicScene::Title,
            music_report: String::new(),
            last_announced: None,
            play_step: 0,
            settings_warning: String::new(),
            hud: None,
            hud_hidden: false,
            rider: None,
            camera: None,
            camera_mode: CameraMode::default(),
            trail_turn: ExpFollow::new(),
            road_kappa: ExpFollow::new(),
            trail_yaw: YawFollow::new(),
            lane: pp_view::lane::Lane::new(pp_view::lane::LaneSpec::right_lane(
                crate::road::ASPHALT_WIDTH_M * 0.5,
                crate::road::CENTER_LINE_HALF_M,
                crate::road::EDGE_LINE_M,
            )),
            controllers: None,
            openbike: OpenBikeHub::new(),
            pads: PadHolds::default(),
            lane_moved: false,
            brake_used: false,
            pad_badge: crate::hud::PadBadge::Off,
            input_mode: pp_view::prompts::InputMode::Keyboard,
            input_locked: false,
            pad_preview: false,
            trainer_preview: None,
            ride_file: None,
            fish: None,
            fish_preview: false,
            fish_count: 0,
            fish_combo: 0,
            banners: None,
            atmosphere: None,
            bots: None,
            ghost_rider: None,
            ghost_distance_m: 0.0,
            last: Telemetry::default(),
            theme_name: String::new(),
            active_theme: crate::theme::Theme::builtin(),
            theme_fallback: false,
            scatter_count: 0,
            scatter_checksum: 0,
            scatter_violations: 0,
            asset_models: 0,
            asset_textures: 0,
            asset_sky: 0,
            unknown_kind_empty: true,
            menu_hold: pp_view::hold::MenuHold::default(),
            started: false,
            ready_ms: 0,
            quit_at_ms: 0,
            sound: None,
            course_load: None,
            course_load_gen: 0,
            start_when_ready: false,
            together: None,
            find_refresh_s: 0.0,
            together_page: Page::Hub,
            net_script_active: false,
            last_net_trace: None,
            net_boot_applied: false,
            last_summary_results: Vec::new(),
            catalog: None,
            cached_workout_plans: Vec::new(),
            cached_workout_summaries: Vec::new(),
            workout_cache_valid: false,
            last_together_feed: None,
            together_feed_s: 0.0,
            together_view_dirty: false,
            scene_course: Arc::new(Course::penguin_pass()),
            scene_field: None,
            scenic_spots: Vec::new(),
            mouse_look_drag: false,
            endless_world: None,
            closed_world: None,
            pending_screenshots: VecDeque::new(),
            tv_cast: crate::tv_cast::TvCastRig::default(),
            boost_visual: pp_view::arcade::BoostVisualState::default(),
            debug_powerup_override: None,
            debug_sky: None,
        }
    }

    fn ready(&mut self) {
        if self.started {
            return;
        }
        self.started = true;
        let started_ms = Time::singleton().get_ticks_msec();
        let stamp = |mark: u64| Time::singleton().get_ticks_msec() - mark;
        input_map::install();
        self.base_mut().set_process_mode(ProcessMode::ALWAYS);
        if let Some(mut window) = self.base().get_window() {
            window.set_title("Penguin Pass");
        }
        Input::singleton().set_mouse_mode(MouseMode::VISIBLE);
        let preamble_ms = stamp(started_ms);

        let session_mark = Time::singleton().get_ticks_msec();
        let launch = Launch::from_engine();
        let skip_title = launch.skip_title;
        let loaded = Settings::load(&launch.settings_path);
        let load_warning = loaded.warning.clone();
        self.settings_warning = loaded.warning.clone().unwrap_or_default();
        if let Some(warning) = &loaded.warning {
            godot_warn!("Penguin Pass: {warning}");
        }
        let (mut session, hub) = launch::open_session(&launch, loaded.settings);
        self.shell = Shell::new(skip_title);
        if skip_title {
            session.set_sim_power(150);
            self.keys.set_target_power(150.0);
        } else {
            session.hold_at_start();
            session.set_sim_power(0);
            self.keys.set_target_power(0.0);
        }
        session.note_settings_load(&pp_session::LoadedSettings {
            settings: session.settings().clone(),
            warning: load_warning,
        });
        session.auto_connect();
        session.register_routes(crate::routes::load_all());
        menu::apply_window_mode(session.settings().fullscreen);
        let theme_stem = session.active_theme_name().to_owned();
        let course = session.course().cloned();
        let endless_route = session.endless_route();
        self.hub = hub;
        if let Some(mode) = launch.input_mode {
            self.input_mode = mode;
            self.input_locked = true;
        } else if !Input::singleton().get_connected_joypads().is_empty() {
            self.input_mode = pp_view::prompts::InputMode::Gamepad;
        }
        self.launch = Some(launch);
        self.session = Some(session);
        godot_print!("PENGUIN_PASS_SETTINGS {}", self.settings_path().display());
        let session_ms = stamp(session_mark);

        let assets_mark = Time::singleton().get_ticks_msec();
        let mut world_root = Node3D::new_alloc();
        world_root.set_name("World");
        self.ensure_catalog_loaded();
        let assets_ms = stamp(assets_mark);
        let world_mark = Time::singleton().get_ticks_msec();
        let (theme, fallback) = crate::theme::load_named(&theme_stem);
        self.active_theme = theme.clone();
        if let Some(course) = course.as_ref() {
            self.reset_lane_for_course(course);
        }
        let catalog = Rc::clone(self.catalog.as_ref().expect("catalog"));
        self.unknown_kind_empty = !catalog.has_models("not-a-real-kind", &[]);
        self.theme_name = theme.name.clone();
        self.theme_fallback = fallback;
        world::build_environment(&mut world_root, &theme, catalog.as_ref());
        let mut closed_prepare = None;
        if let Some(route) = endless_route {
            let lap_m = self.session().telemetry().lap_distance_m;
            self.endless_world = Some(world::build_endless(
                &mut world_root,
                route,
                &theme,
                catalog.as_ref(),
                lap_m,
                self.session().settings().view_distance_m,
            ));
            self.scatter_count = 0;
            self.scatter_checksum = 0;
            self.scatter_violations = 0;
            self.scenic_spots.clear();
        } else {
            self.endless_world = None;
            let course = course.expect("course");
            let lap_m = self.session().telemetry().lap_distance_m;
            let prefix =
                world::bake::prepare_closed_world_prefix(&course, &theme, catalog.as_ref());
            let handle = world::bake::spawn_closed_world_prepare_continue(prefix);
            closed_prepare = Some((handle, lap_m));
            self.scene_course = Arc::new(course);
        }

        let hud_mark = Time::singleton().get_ticks_msec();
        let catalog_rc = Rc::clone(self.catalog.as_ref().expect("catalog"));
        let mut rider = Rider::new_alloc();
        rider.set_name("Rider");
        rider.set_physics_interpolation_mode(PhysicsInterpolationMode::OFF);
        rider.bind_mut().set_catalog(Rc::clone(&catalog_rc));
        self.base_mut().add_child(&rider);
        let mut root = self.base_mut().clone();
        let (school, banners) = {
            let catalog = self.catalog.as_ref().expect("catalog");
            (
                crate::fish::FishSchool::new(&mut root, catalog),
                crate::banners::Banners::new(&mut root, catalog),
            )
        };
        self.fish = Some(school);
        self.banners = Some(banners);
        self.bots = Some(crate::bots::BotField::new(
            &mut root,
            Rc::clone(&catalog_rc),
        ));
        let mut ghost = Rider::new_alloc();
        ghost.set_name("Ghost");
        {
            let mut ghost = ghost.bind_mut();
            ghost.set_catalog(Rc::clone(&catalog_rc));
            ghost.mark_ghost();
        }
        ghost.set_visible(false);
        self.base_mut().add_child(&ghost);
        self.ghost_rider = Some(ghost);

        let mut camera = CameraRig::new_alloc();
        camera.set_name("CameraRig");
        camera.set_physics_interpolation_mode(PhysicsInterpolationMode::OFF);
        self.base_mut().add_child(&camera);

        let mut hud = Hud::new_alloc();
        hud.set_name("Hud");
        self.base_mut().add_child(&hud);

        {
            let mut hud = hud.bind_mut();
            if let Some(course) = self.session().course() {
                let profile: Vec<(f64, f32)> = course
                    .profile(20.0)
                    .iter()
                    .map(|point| (point.distance_m, point.elevation_m))
                    .collect();
                hud.set_profile(&profile, course.length_m());
            } else {
                let points = world::stream::endless_profile_points(self.session().path());
                hud.set_profile(&points, 0.0);
            }
            hud.set_status(sim::STATUS);
        }

        if !skip_title {
            hud.set_visible(false);
        }
        self.rider = Some(rider);
        self.camera = Some(camera);
        self.hud = Some(hud);
        let hud_ms = stamp(hud_mark);

        let title_mark = Time::singleton().get_ticks_msec();
        let mut parent = self.base_mut().clone();
        self.menu = Some(RideMenu::new(&mut parent));
        self.screens = Some(Screens::new(&mut parent));
        let game = self.to_gd();
        if let Some(menu) = self.menu.as_mut() {
            menu.bind_pointer(&game);
        }
        let no_hud = self.launch.as_ref().is_some_and(|launch| launch.no_hud);
        if let Some(screens) = self.screens.as_mut() {
            screens.set_toasts(!no_hud);
            screens.bind_pointer(&game);
        }
        if let Some(hud) = self.hud.as_mut() {
            hud.bind_mut().bind_menu_chip(&game);
        }
        let together = self.session().together();
        self.refresh_screens(&together);
        if let Some(launch) = self.launch.as_ref() {
            self.net_script_active = launch.net_host_port.is_some()
                || launch.net_join.is_some()
                || launch.net_fake_riders.is_some();
            if let Some(reason) = &launch.launch_error {
                godot_error!("Penguin Pass: {reason}");
                if let Some(screens) = self.screens.as_mut() {
                    screens.toast(reason, 8.0);
                }
            }
        }
        let title_ms = stamp(title_mark);

        let music_mark = Time::singleton().get_ticks_msec();
        self.start_music(skip_title);
        self.start_sound();
        let music_ms = stamp(music_mark);

        if let Some((handle, lap_m)) = closed_prepare {
            let prepared = handle
                .join()
                .expect("prepare thread")
                .expect("prepare closed world");
            let course = self.scene_course.clone();
            let (report, scenic_spots, closed) = world::install_prepared_closed_course(
                &mut world_root,
                prepared,
                course.as_ref(),
                catalog.as_ref(),
                &theme,
                lap_m,
                self.session().settings().view_distance_m,
                true,
            );
            self.closed_world = Some(closed);
            self.scatter_count = report.count;
            self.scatter_checksum = report.checksum;
            self.scatter_violations = report.violations;
            self.scenic_spots = scenic_spots;
        }
        self.atmosphere = world_root.try_get_node_as::<crate::world::Atmosphere>("Atmosphere");
        let asset_models = catalog.loaded_models();
        let asset_textures = catalog.loaded_textures();
        let asset_sky = catalog.loaded_sky();
        self.base_mut().add_child(&world_root);
        self.asset_models = asset_models;
        self.asset_textures = asset_textures;
        self.asset_sky = asset_sky;
        godot_print!(
            "PENGUIN_PASS_ASSETS models={} textures={} sky={}",
            self.asset_models,
            self.asset_textures,
            self.asset_sky
        );
        let world_ms = stamp(world_mark);

        let tail_mark = Time::singleton().get_ticks_msec();
        let telemetry = self.session().telemetry();
        let together = self.session().together();
        self.present(&telemetry, 0.0, &together);
        let tail_ms = stamp(tail_mark);
        let ready_ms = Time::singleton().get_ticks_msec() - started_ms;
        self.ready_ms = ready_ms;
        let other_ms = preamble_ms + tail_ms;
        godot_print!("PENGUIN_PASS_READY_MS {ready_ms}");
        godot_print!(
            "PENGUIN_PASS_READY_PARTS session={session_ms} assets={assets_ms} world={world_ms} hud={hud_ms} music={music_ms} title={title_ms} other={other_ms}"
        );
    }

    fn process(&mut self, delta: f64) {
        if self.quit_at_ms > 0 {
            if Time::singleton().get_ticks_msec() >= self.quit_at_ms {
                self.base().get_tree().quit();
            }
            return;
        }
        if self
            .launch
            .as_ref()
            .is_some_and(|launch| launch.quit_from_menu)
        {
            self.confirm_menu_quit();
            return;
        }
        self.advance_course_load();
        self.advance_play_through();
        self.apply_net_boot();
        // A stalled frame should not fling the bike. Hold-to-repeat uses the same cap.
        let dt = delta.clamp(0.0, 0.1);
        if self.shell.screen() == Screen::Riding {
            let up = Input::singleton().is_action_pressed("power_up");
            let down = Input::singleton().is_action_pressed("power_down");
            self.keys
                .poll_keys(dt, up || self.pads.up(), down || self.pads.down());
            if Input::singleton().is_action_just_pressed("lane_left") {
                self.lane.nudge(false);
                self.lane_moved = true;
            }
            if Input::singleton().is_action_just_pressed("lane_right") {
                self.lane.nudge(true);
                self.lane_moved = true;
            }
            if Input::singleton().is_action_just_pressed("activate_powerup") {
                self.activate_powerup();
            }
            if Input::singleton().is_action_just_pressed("gear_down") {
                self.shift_virtual_gear(-1);
            }
            if Input::singleton().is_action_just_pressed("gear_up") {
                self.shift_virtual_gear(1);
            }
            if self.session().play().workout.is_some() {
                if Input::singleton().is_action_just_pressed("workout_easier") {
                    self.nudge_workout(-5);
                }
                if Input::singleton().is_action_just_pressed("workout_harder") {
                    self.nudge_workout(5);
                }
            }
            let watts = self.keys.target_power_w().round() as u16;
            self.session_mut().set_sim_power(watts);
            let input = Input::singleton();
            let axis_x = input.get_axis("look_left", "look_right");
            let axis_y = input.get_axis("look_down", "look_up");
            let look_x = axis_x + self.pads.look();
            if (look_x != 0.0 || axis_y != 0.0)
                && let Some(camera) = self.camera.as_mut()
            {
                let yaw_delta = look_x * 2.1 * dt as f32;
                let pitch_delta = axis_y * 1.4 * dt as f32;
                camera.bind_mut().add_free_look(yaw_delta, pitch_delta);
            }
            if input.is_action_just_pressed("camera_reset")
                && let Some(camera) = self.camera.as_mut()
            {
                camera.bind_mut().reset_free_look();
            }
            if let Some(camera) = self.camera.as_mut() {
                camera
                    .bind_mut()
                    .set_looking_back(input.is_action_pressed("camera_look_back"));
            }
            let keyboard = Input::singleton().is_action_pressed("brake");
            let amount = f32::from(keyboard)
                .max(f32::from(self.pads.brake()))
                .max(self.pads.brake_amount())
                .clamp(0.0, 1.0);
            if amount > 0.0 {
                self.brake_used = true;
            }
            self.session_mut().set_brake(amount);
        } else {
            self.mouse_look_drag = false;
            if let Some(camera) = self.camera.as_mut() {
                camera.bind_mut().set_looking_back(false);
            }
            self.pads.clear_brake();
            self.pads.clear_look_and_steer();
            self.session_mut().set_brake(0.0);
            self.poll_shell(dt);
            if self.shell.holds_rider() {
                self.session_mut().set_sim_power(0);
            }
        }
        self.sync_rider_preset();
        self.sync_pads();
        self.poll_pads();
        self.show_events();
        let telemetry = self.step_ride(dt);
        if self.session().is_braking() && telemetry.speed_mps <= 0.0 {
            self.keys.set_target_power(0.0);
            self.session_mut().set_sim_power(0);
        }
        // After the tick so countdown, HUD neighbours, and lobby feed see this frame.
        let together = self.session().together();
        self.sync_together(dt, &together);
        self.try_net_autostart();
        self.update_shared_countdown(&together);
        self.maybe_print_net_line(&together);
        self.note_summary_results(&together);
        self.present(&telemetry, dt, &together);
        self.refresh_screens(&together);
        self.sync_music();
        self.sync_sound(dt);
        self.announce_track();
        if let Some(screens) = self.screens.as_mut() {
            screens.tick_toast(dt);
        }
    }

    fn unhandled_input(&mut self, event: Gd<InputEvent>) {
        self.note_device(&event);
        if event.is_echo() {
            return;
        }
        let riding = self.shell.screen() == Screen::Riding;
        if riding {
            if let Ok(button) = event.clone().try_cast::<InputEventMouseButton>() {
                let index = button.get_button_index();
                if button.is_pressed() {
                    if index == MouseButton::LEFT || index == MouseButton::RIGHT {
                        self.mouse_look_drag = true;
                    } else if index == MouseButton::MIDDLE
                        && let Some(camera) = self.camera.as_mut()
                    {
                        camera.bind_mut().reset_free_look();
                    }
                } else if index == MouseButton::LEFT || index == MouseButton::RIGHT {
                    self.mouse_look_drag = false;
                }
                if matches!(
                    index,
                    MouseButton::LEFT | MouseButton::RIGHT | MouseButton::MIDDLE
                ) {
                    if let Some(mut viewport) = self.base().get_viewport() {
                        viewport.set_input_as_handled();
                    }
                    return;
                }
            }
            if let Ok(motion) = event.clone().try_cast::<InputEventMouseMotion>()
                && self.mouse_look_drag
            {
                let rel = motion.get_relative();
                if let Some(camera) = self.camera.as_mut() {
                    camera
                        .bind_mut()
                        .add_free_look(rel.x * 0.0055, -rel.y * 0.0045);
                }
                if let Some(mut viewport) = self.base().get_viewport() {
                    viewport.set_input_as_handled();
                }
                return;
            }
        }
        if event.is_action_pressed("pause_menu")
            || (!riding && event.is_action_pressed("menu_back"))
        {
            self.on_menu_key();
        } else if event.is_action_pressed("toggle_camera") {
            if !riding {
                return;
            }
            self.cycle_camera();
        } else if event.is_action_pressed("toggle_fullscreen") {
            self.toggle_fullscreen();
        } else if event.is_action_pressed("music_next") && riding {
            self.skip_track();
        } else {
            return;
        }
        if let Some(mut viewport) = self.base().get_viewport() {
            viewport.set_input_as_handled();
        }
    }
}

#[godot_api]
impl Game {
    /// Session distance, in meters.
    #[func]
    pub fn distance_m(&self) -> f64 {
        self.session().telemetry().distance_m
    }

    /// Keyboard power target, in watts.
    #[func]
    pub fn power_w(&self) -> f64 {
        f64::from(self.session().sim_power_w())
    }

    /// Game speed, in kilometers per hour.
    #[func]
    pub fn speed_kph(&self) -> f64 {
        f64::from(self.session().telemetry().speed_kph())
    }

    /// Road grade, in percent.
    #[func]
    pub fn grade_pct(&self) -> f64 {
        f64::from(self.session().telemetry().grade_pct)
    }

    /// Lap length of the loaded course, in meters.
    #[func]
    pub fn course_length_m(&self) -> f64 {
        self.session().path().length_m().unwrap_or(0.0)
    }

    /// Where the course says the rider is, including the same lift as the mesh.
    #[func]
    pub fn course_position(&self) -> Vector3 {
        pose_path(
            self.session().path(),
            self.session().telemetry().lap_distance_m,
        )
        .0
    }

    /// Current lap. The first lap is 1.
    #[func]
    pub fn lap(&self) -> i64 {
        i64::from(self.last.lap.max(1))
    }

    /// `true` when the handlebar camera is active.
    #[func]
    pub fn camera_is_first_person(&self) -> bool {
        self.camera_mode == CameraMode::Handlebar
    }

    /// Rider origin, for a headless position check.
    #[func]
    pub fn rider_position(&mut self) -> Vector3 {
        self.rider
            .as_mut()
            .map(|rider| rider.bind_mut().rider_origin())
            .unwrap_or(Vector3::ZERO)
    }

    /// Power digits on the HUD.
    #[func]
    pub fn hud_power_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.power_text())
    }

    /// Speed digits on the HUD.
    #[func]
    pub fn hud_speed_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.speed_text())
    }

    /// Cadence digits on the HUD.
    #[func]
    pub fn hud_cadence_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.cadence_text())
    }

    /// Heart-rate digits on the HUD.
    #[func]
    pub fn hud_heart_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.heart_text())
    }

    /// Grade digits on the HUD.
    #[func]
    pub fn hud_grade_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.grade_text())
    }

    /// Distance digits on the HUD.
    #[func]
    pub fn hud_distance_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.distance_text())
    }

    /// Lap digits on the HUD.
    #[func]
    pub fn hud_lap_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.lap_text())
    }

    /// Elapsed-time text on the HUD.
    #[func]
    pub fn hud_elapsed_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.elapsed_text())
    }

    /// Elevation digits on the HUD.
    #[func]
    pub fn hud_elevation_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.elevation_text())
    }

    /// Status line.
    #[func]
    pub fn hud_status_text(&mut self) -> GString {
        self.hud_mut(|hud| hud.status_text())
    }

    /// Samples loaded into the elevation strip.
    #[func]
    pub fn profile_point_count(&self) -> i32 {
        self.hud
            .as_ref()
            .map(|hud| hud.bind().profile_point_count())
            .unwrap_or(0)
    }

    /// Clamp and store the keyboard power target.
    #[func]
    pub fn debug_set_target_power(&mut self, watts: f64) {
        let clamped = (watts as f32).clamp(0.0, 1500.0);
        self.keys.set_target_power(clamped);
        self.session_mut().set_sim_power(clamped.round() as u16);
    }

    /// Step the ride by `seconds` in fixed 1/60 s ticks, without drawing.
    #[func]
    pub fn debug_advance(&mut self, seconds: f64) {
        let mut left = seconds.max(0.0);
        while left > 0.0 {
            let dt = left.min(1.0 / 60.0);
            let telemetry = self.step_ride(dt);
            let together = self.session().together();
            self.present(&telemetry, dt, &together);
            left -= dt;
        }
    }

    /// Step physics, without drawing, until session distance reaches `distance_m`.
    ///
    /// `elapsed_s` is unused: the ride clock is whatever the steps accumulate.
    /// Power is the keyboard target used for every step.
    #[func]
    pub fn debug_seek(&mut self, distance_m: f64, power_w: f64, _elapsed_s: f64) {
        if let Some(mut hud) = self.hud.clone() {
            hud.bind_mut().clear_finish();
        }
        self.debug_set_target_power(power_w);
        let target = distance_m.max(0.0);
        if self.session().telemetry().distance_m > target + 0.5 {
            self.session_mut().restart();
            self.boost_visual.reset();
        }
        let mut guard = 0;
        while self.session().telemetry().distance_m + 0.4 < target && guard < 20_000 {
            self.integrate_ride(0.5, &self.keys.sample());
            guard += 1;
        }
        if self.session().telemetry().distance_m < 0.05 {
            self.integrate_ride(0.05, &self.keys.sample());
        }
        let telemetry = self.session().telemetry();
        let together = self.session().together();
        self.present(&telemetry, 0.0, &together);
    }

    /// Switch camera mode. `enabled` selects the handlebar view.
    #[func]
    pub fn debug_set_first_person(&mut self, enabled: bool) {
        self.camera_mode = if enabled {
            CameraMode::Handlebar
        } else {
            CameraMode::Chase
        };
        let last = self.last;
        let together = self.session().together();
        self.present(&last, 0.0, &together);
    }

    /// Set the ride camera by name (`chase`, `first`, `drone`, `helicopter`, …).
    #[func]
    pub fn debug_set_camera(&mut self, name: GString) {
        let Some(mode) = CameraMode::from_name(&name.to_string()) else {
            return;
        };
        self.camera_mode = mode;
        let last = self.last;
        let together = self.session().together();
        self.present(&last, 0.0, &together);
    }

    /// Push a snapshot whose cadence and heart rate are missing.
    #[func]
    pub fn debug_show_missing_cadence(&mut self) {
        let mut telemetry = self.session().telemetry();
        telemetry.cadence_rpm = None;
        telemetry.heart_rate_bpm = None;
        let together = self.session().together();
        self.present(&telemetry, 0.0, &together);
    }

    /// Loaded theme name.
    #[func]
    pub fn theme_name(&self) -> GString {
        GString::from(&self.theme_name)
    }

    /// glTF files that loaded. Zero when `godot/assets/` is absent.
    #[func]
    pub fn asset_model_count(&self) -> i32 {
        self.asset_models
    }

    /// The `PENGUIN_PASS_ASSETS` line, so the smoke test can read it back.
    #[func]
    pub fn asset_line(&self) -> GString {
        GString::from(
            format!(
                "PENGUIN_PASS_ASSETS models={} textures={} sky={}",
                self.asset_models, self.asset_textures, self.asset_sky
            )
            .as_str(),
        )
    }

    /// The `PENGUIN_PASS_SOUND` line, so the smoke test can read it back.
    #[func]
    pub fn sound_line(&self) -> GString {
        let line = self
            .sound
            .as_ref()
            .map(|sound| sound.bind().report_line())
            .unwrap_or_else(|| "PENGUIN_PASS_SOUND files=0 missing=1".to_owned());
        GString::from(line.as_str())
    }

    /// An unknown scatter kind names no library mesh, so the placeholder is used.
    #[func]
    pub fn unknown_kind_is_empty(&self) -> bool {
        self.unknown_kind_empty
    }

    /// True when the theme file was missing or rejected.
    #[func]
    pub fn theme_fell_back(&self) -> bool {
        self.theme_fallback
    }

    /// True when a broken theme document is rejected by the parser.
    #[func]
    pub fn debug_bad_theme_falls_back(&self) -> bool {
        crate::theme::parse("{").is_err()
    }

    /// Scatter instances placed beside the road.
    #[func]
    pub fn scatter_count(&self) -> i64 {
        i64::from(self.scatter_count)
    }

    /// Checksum of scatter transforms.
    #[func]
    pub fn scatter_checksum(&self) -> i64 {
        self.scatter_checksum
    }

    /// Recompute the checksum from the theme and course. Same seed, same value.
    #[func]
    pub fn debug_scatter_checksum_again(&self) -> i64 {
        let theme = if self.theme_fallback {
            crate::theme::Theme::builtin()
        } else {
            crate::theme::load_named(&self.theme_name).0
        };
        let session = self.session();
        if let Some(course) = session.course() {
            crate::world::scatter_checksum(course, &theme)
        } else {
            0
        }
    }

    /// Scatter instances that landed inside the road keep-out.
    #[func]
    pub fn scatter_road_violations(&self) -> i64 {
        i64::from(self.scatter_violations)
    }

    /// Wheel rotation in radians.
    #[func]
    pub fn wheel_angle(&mut self) -> f64 {
        self.rider
            .as_mut()
            .map(|rider| rider.bind_mut().wheel_angle())
            .unwrap_or(0.0)
    }

    /// Crank rotation in radians.
    #[func]
    pub fn crank_angle(&mut self) -> f64 {
        self.rider
            .as_mut()
            .map(|rider| rider.bind_mut().crank_angle())
            .unwrap_or(0.0)
    }

    /// Warning from the settings file, or empty when the file was fine.
    #[func]
    pub fn settings_warning(&self) -> GString {
        GString::from(self.settings_warning.as_str())
    }

    /// Absolute settings path this process is using.
    #[func]
    pub fn settings_file(&self) -> GString {
        GString::from(self.settings_path().display().to_string().as_str())
    }

    /// Open the settings menu.
    #[func]
    pub fn debug_menu_open(&mut self) {
        self.shell.open_settings();
        let mut menu = self.menu.take().expect("menu");
        menu.open(self.session_mut());
        self.menu = Some(menu);
    }

    /// Close the settings menu and return to the ride.
    #[func]
    pub fn debug_menu_close(&mut self) {
        if let Some(mut menu) = self.menu.take() {
            menu.close_with_session(self.session_mut());
            self.menu = Some(menu);
        }
        self.shell.close_menus();
        self.restore_power_hint();
        self.save_settings();
    }

    /// Which screen is up: title, ride, pause, settings, summary, course.
    #[func]
    pub fn debug_screen(&self) -> GString {
        let name = match self.shell.screen() {
            Screen::Title => "title",
            Screen::Riding => "ride",
            Screen::Pause => "pause",
            Screen::Settings => "settings",
            Screen::ConfirmEnd => "confirm-end",
            Screen::ConfirmQuit => "confirm-quit",
            Screen::Summary => "summary",
            Screen::Course => "course",
            Screen::Progress => "progress",
            Screen::Metrics => "metrics",
            Screen::Trends => "trends",
            Screen::Workout => "workout",
            Screen::NetRiders => "net-riders",
            Screen::RiderBike => "rider-bike",
            Screen::ConfirmRestart => "confirm-restart",
        };
        GString::from(name)
    }

    /// Whether the ride-together overlay is up.
    #[func]
    pub fn debug_together_open(&self) -> bool {
        self.together.is_some()
    }

    /// Ride-together screen title while the overlay is open.
    #[func]
    pub fn debug_together_title(&self) -> GString {
        self.together
            .as_ref()
            .map(|overlay| GString::from(overlay.view().title.as_str()))
            .unwrap_or_default()
    }

    /// Row labels on the ride-together screen.
    #[func]
    pub fn debug_together_rows(&self) -> PackedStringArray {
        let mut out = PackedStringArray::new();
        if let Some(overlay) = self.together.as_ref() {
            for row in &overlay.view().rows {
                out.push(&row.label);
            }
        }
        out
    }

    /// Return to the title at the start line.
    #[func]
    pub fn debug_show_title(&mut self) {
        self.session_mut().hold_at_start();
        self.session_mut().set_sim_power(0);
        self.fish_preview = false;
        self.shell = Shell::new(false);
        if let Some(mut menu) = self.menu.take() {
            menu.close_with_session(self.session_mut());
            self.menu = Some(menu);
        }
        self.settings_direct = false;
        self.sync_music();
    }

    /// Show the title menu without sending the rider back to the start.
    #[func]
    pub fn debug_park_title(&mut self) {
        self.fish_preview = false;
        self.shell = Shell::new(false);
        if let Some(mut menu) = self.menu.take() {
            menu.close_with_session(self.session_mut());
            self.menu = Some(menu);
        }
        self.settings_direct = false;
        self.sync_music();
    }

    /// Select a built-in workout by list index. Negative clears it.
    #[func]
    pub fn debug_select_workout(&mut self, index: i64) {
        if index < 0 {
            self.session_mut().select_workout(None);
            return;
        }
        let plans = self.session().workouts();
        if let Some(plan) = plans.get(index as usize) {
            let id = plan.id.clone();
            self.session_mut().select_workout(Some(&id));
        }
    }

    /// Wear this kit on the current rider. The id is saved with the settings.
    #[func]
    pub fn debug_set_kit(&mut self, id: GString) {
        let mut settings = self.session().settings().clone();
        settings.kit = id.to_string();
        self.session_mut().apply_settings(settings);
        self.sync_rider_preset();
    }

    /// Finish one fast lap so the next ride has a ghost and segment bests.
    #[func]
    pub fn debug_bank_best(&mut self) {
        self.debug_start_ride();
        self.debug_set_target_power(260.0);
        self.debug_seek(5300.0, 260.0, 0.0);
        self.session_mut().restart();
        self.ghost_distance_m = 0.0;
        self.boost_visual.reset();
        self.shell = pp_view::shell::Shell::new(true);
    }

    /// Use the held powerup. No menu.
    #[func]
    pub fn debug_activate_powerup(&mut self) {
        self.session_mut().activate_powerup();
    }

    /// Preview a specific powerup's visual state (`feather`, `aero`, `burst`, or empty to clear).
    #[func]
    pub fn debug_preview_powerup(&mut self, kind: GString) {
        let name = kind.to_string();
        self.debug_powerup_override = match name.as_str() {
            "feather" | "Feather" => Some(pp_session::PowerupKind::Feather),
            "aero" | "Aero" => Some(pp_session::PowerupKind::Aero),
            "burst" | "Burst" => Some(pp_session::PowerupKind::Burst),
            _ => None,
        };
        if self.debug_powerup_override.is_none() {
            self.boost_visual.reset();
        }
    }

    /// Leave the title and start the ride.
    #[func]
    pub fn debug_start_ride(&mut self) {
        if self.shell.screen() == Screen::Title {
            self.shell = Shell::new(false);
            self.shell_command(Command::Accept, true);
        }
    }

    /// Pin the sky for screenshot captures. `weather` may be `rainbow`.
    #[func]
    pub fn debug_set_sky(&mut self, time_of_day: GString, weather: GString) {
        self.debug_sky = Some((time_of_day.to_string(), weather.to_string()));
    }

    /// Load a generated course. Returns false until the session can swap courses.
    #[func]
    pub fn debug_load_course(&mut self, terrain: GString, distance_km: i64, seed: i64) -> bool {
        let terrain_name = terrain.to_string();
        if is_route_id(&terrain_name) {
            let choice = CourseChoice::json_route(&terrain_name);
            let custom = self.session().custom_route_for(&choice);
            if pp_session::prepare_road(&choice, false, &custom).is_ok() {
                return self.load_choice(choice);
            }
        }
        let Ok(distance_km) = u16::try_from(distance_km) else {
            return false;
        };
        let Ok(seed) = u64::try_from(seed) else {
            return false;
        };
        let choice = if terrain_name == "gravel" {
            pp_session::CourseChoice::trail_v1(
                pp_session::TerrainPreset::Rolling,
                distance_km,
                seed,
            )
        } else {
            let Some(preset) = pp_session::TerrainPreset::parse(terrain_name.as_str()) else {
                return false;
            };
            pp_session::CourseChoice::generated_v1(preset, distance_km, seed)
        };
        self.load_choice(choice)
    }

    /// One menu command: up, down, left, right, accept, back.
    #[func]
    pub fn debug_menu_action(&mut self, action: GString) {
        let command = match action.to_string().as_str() {
            "up" => Command::Up,
            "down" => Command::Down,
            "left" => Command::Left,
            "right" => Command::Right,
            "accept" => Command::Accept,
            "back" => Command::Back,
            _ => return,
        };
        if self.menu.as_ref().is_some_and(RideMenu::is_open) {
            if command == Command::Back {
                self.back_out_of_settings();
            } else {
                self.menu_command(command, true);
                self.leave_settings_if_menu_closed();
            }
        } else if self.together.is_some() {
            self.together_command(command, true);
        } else {
            self.shell_command(command, true);
            self.flush_course_load_sync();
        }
        if self.together.is_none() {
            let together = self.session().together();
            self.refresh_screens(&together);
        }
    }

    #[func]
    pub fn debug_is_course_loading(&self) -> bool {
        self.course_load.is_some()
    }

    #[func]
    pub fn debug_pick_course_async(&mut self, index: i64) {
        if index >= 0 {
            self.pick_course(index as usize);
        }
    }

    /// Title of the open menu page.
    #[func]
    pub fn debug_menu_title(&self) -> GString {
        self.menu
            .as_ref()
            .map(|menu| GString::from(menu.title().as_str()))
            .unwrap_or_default()
    }

    /// Explanation line under the menu rows.
    #[func]
    pub fn debug_menu_detail(&self) -> GString {
        self.menu
            .as_ref()
            .map(|menu| GString::from(menu.detail().as_str()))
            .unwrap_or_default()
    }

    /// Highlighted menu row.
    #[func]
    pub fn debug_menu_row(&self) -> GString {
        self.menu
            .as_ref()
            .map(|menu| GString::from(menu.selected_text().as_str()))
            .unwrap_or_default()
    }

    /// Whether the menu overlay is showing.
    #[func]
    pub fn debug_menu_open_state(&self) -> bool {
        self.menu.as_ref().is_some_and(RideMenu::is_open)
    }

    /// Whether the settings panel node is actually visible.
    #[func]
    pub fn debug_settings_visible(&self) -> bool {
        self.menu.as_ref().is_some_and(RideMenu::is_visible)
    }

    /// Drop a scan the trainer panel started, so the ride returns to the simulated rider.
    #[func]
    pub fn debug_clear_trainer(&mut self) {
        self.session_mut().disconnect();
    }

    /// Escape and the pad's B button both take this path.
    #[func]
    pub fn debug_press_back(&mut self) {
        self.on_menu_key();
    }

    /// Left click on the ride menu chip.
    #[func]
    fn on_menu_chip(&mut self) {
        if self.shell.screen() != Screen::Riding {
            return;
        }
        self.on_menu_key();
    }

    /// The pointer moved onto a title, pause, course, or summary row.
    #[func]
    fn on_screen_hover(&mut self, index: i64) {
        if index >= 0 {
            if self.together.is_some() {
                return;
            }
            self.shell.hover(index as usize);
            let together = self.session().together();
            self.refresh_screens(&together);
        }
    }

    /// The pointer moved onto a settings row.
    #[func]
    fn on_menu_hover(&mut self, index: i64) {
        if index < 0 {
            return;
        }
        let Some(mut menu) = self.menu.take() else {
            return;
        };
        menu.hover(index as usize);
        menu.refresh(self.session_mut());
        self.menu = Some(menu);
    }

    /// A left click on a title, pause, course, or summary row.
    #[func]
    fn on_screen_click(&mut self, event: Gd<InputEvent>, index: i64) {
        if index < 0 {
            return;
        }
        let Ok(button) = event.try_cast::<InputEventMouseButton>() else {
            return;
        };
        if !button.is_pressed() || button.get_button_index() != MouseButton::LEFT {
            return;
        }
        let screen = self.shell.screen();
        if matches!(screen, Screen::Riding | Screen::Settings) {
            return;
        }
        if self.together.is_some() {
            return;
        }
        self.shell.hover(index as usize);
        self.shell_command(Command::Accept, true);
        let together = self.session().together();
        self.refresh_screens(&together);
        self.stop_pointer_click();
    }

    /// A left click on a settings row.
    #[func]
    fn on_menu_click(&mut self, event: Gd<InputEvent>, index: i64) {
        if index < 0 {
            return;
        }
        let Ok(button) = event.try_cast::<InputEventMouseButton>() else {
            return;
        };
        if !button.is_pressed() || button.get_button_index() != MouseButton::LEFT {
            return;
        }
        if self.shell.screen() != Screen::Settings {
            return;
        }
        let Some(mut menu) = self.menu.take() else {
            return;
        };
        menu.hover(index as usize);
        menu.refresh(self.session_mut());
        self.menu = Some(menu);
        self.menu_command(Command::Accept, true);
        self.stop_pointer_click();
    }

    /// Lay a pattern of fish ahead of the rider, for pictures. No session field.
    #[func]
    pub fn debug_show_fish(&mut self) {
        self.fish_preview = true;
        self.fish_count = 7;
        self.fish_combo = 3;
    }

    /// Show a controller chip from [`pp_controllers::SimControllers`]. No radio.
    ///
    /// `mode` is `scanning`, `1`, `2`, or `unavailable`.
    #[func]
    pub fn debug_show_controllers(&mut self, mode: GString) {
        use pp_controllers::{
            ControllerLink, DeviceKind, DiscoveredController, Side, SimControllers,
        };
        let mut sim = SimControllers::new();
        let mode = mode.to_string();
        match mode.as_str() {
            "1" | "2" => {
                let count = if mode == "2" { 2 } else { 1 };
                let found = (0..count)
                    .map(|index| DiscoveredController {
                        id: format!("SIM:{index}"),
                        name: format!("Play {index}"),
                        rssi_dbm: Some(-40),
                        kind: DeviceKind::Play,
                        side: Some(if index == 0 { Side::Left } else { Side::Right }),
                    })
                    .collect();
                sim.set_discovered(found);
                sim.connect_all();
            }
            "unavailable" => sim.unavailable(),
            _ => {
                sim.connect_all();
            }
        }
        self.controllers = Some(Box::new(sim));
        self.pad_preview = true;
        self.sync_pads();
    }

    /// Trainer chip text for a screenshot of a long name.
    #[func]
    pub fn debug_trainer_label(&mut self, name: GString, detail: GString) {
        self.trainer_preview = Some((name.to_string(), detail.to_string()));
    }

    /// Put the rider in a lane slot and finish the ease.
    ///
    /// `0` is the left asphalt edge and `8` is the gravel right shoulder.
    #[func]
    pub fn debug_set_lane(&mut self, slot: i64) {
        let last = i64::from(pp_view::lane::SLOTS - 1);
        let target = slot.clamp(0, last) as u8;
        for _ in 0..pp_view::lane::SLOTS {
            self.lane.nudge(false);
        }
        for _ in 0..target {
            self.lane.nudge(true);
        }
        self.lane_moved = true;
        for _ in 0..12 {
            self.lane.step(0.05);
        }
    }

    /// Apply or release the bike brake (`0.0` to `1.0`), for smoke checks.
    #[func]
    pub fn debug_set_brake(&mut self, amount: f32) {
        if amount > 0.0 {
            self.brake_used = true;
        }
        self.session_mut().set_brake(amount);
    }

    /// Show the named rider preset.
    #[func]
    pub fn debug_set_rider(&mut self, id: GString) {
        let mut settings = self.session().settings().clone();
        settings.rider = id.to_string();
        self.session_mut().apply_settings(settings);
        self.sync_rider_preset();
    }

    /// Show the named cosmetic bicycle frame.
    #[func]
    pub fn debug_set_bike(&mut self, id: GString) -> bool {
        let id = id.to_string();
        if pp_rider::BikeKind::get(&id).id() != id {
            return false;
        }
        let mut settings = self.session().settings().clone();
        settings.bike = id;
        self.session_mut().apply_settings(settings);
        self.sync_rider_preset();
        true
    }

    /// Milliseconds spent in `ready`, matching `PENGUIN_PASS_READY_MS`.
    #[func]
    pub fn debug_ready_ms(&self) -> i64 {
        i64::try_from(self.ready_ms).unwrap_or(i64::MAX)
    }

    /// `title` or `ride`.
    #[func]
    pub fn debug_music_scene(&self) -> GString {
        GString::from(match self.music_scene {
            MusicScene::Title => "title",
            MusicScene::Ride => "ride",
        })
    }

    /// Ride tracks the player can start. Zero when the node is missing.
    #[func]
    pub fn debug_music_tracks(&self) -> i64 {
        self.music
            .as_ref()
            .map(|music| music.bind().track_count() as i64)
            .unwrap_or(0)
    }

    /// Music bus gain, in decibels.
    #[func]
    pub fn debug_music_bus_db(&self) -> f64 {
        let server = godot::classes::AudioServer::singleton();
        let index = server.get_bus_index("Music");
        if index < 0 {
            return -80.0;
        }
        f64::from(server.get_bus_volume_db(index))
    }

    /// Async GPU readback for a segment screenshot delivered the raw texels.
    #[func]
    fn on_screenshot_data(&mut self, data: PackedByteArray) {
        let Some(pending) = self.pending_screenshots.pop_front() else {
            return;
        };
        if data.len() < pending.expected_bytes() {
            return;
        }
        let raw = data.to_vec();
        spawn_png_write(
            pending.path,
            pending.width,
            pending.height,
            pending.layout,
            raw,
        );
        if let Some(screens) = self.screens.as_mut() {
            screens.toast("Screenshot saved", 2.5);
        }
    }

    /// Async GPU readback for a TV cast frame delivered the raw texels.
    #[func]
    fn on_tv_cast_frame(&mut self, data: PackedByteArray) {
        if let Some(frame) = self.tv_cast.on_frame_data(data) {
            self.session().push_tv_cast_frame(frame);
        }
    }

    /// The folder picker chose a directory.
    #[func]
    fn on_music_dir(&mut self, dir: GString) {
        let mut settings = self.session().settings().clone();
        settings.music_folder = Some(std::path::PathBuf::from(dir.to_string()));
        self.session_mut().apply_settings(settings);
        self.apply_music_settings();
        let path = self.settings_path().clone();
        let _ = self.session_mut().save_settings(&path);
    }

    /// Last grade sent to the fake trainer, or -1 when none has been sent.
    #[func]
    pub fn debug_fake_grade(&self) -> f64 {
        self.hub
            .as_ref()
            .and_then(|hub| hub.last_grade())
            .map(f64::from)
            .unwrap_or(-1.0)
    }

    /// How many grade commands the fake trainer has recorded.
    #[func]
    pub fn debug_fake_grade_count(&self) -> i64 {
        self.hub
            .as_ref()
            .map(|hub| i64::from(hub.grade_commands()))
            .unwrap_or(0)
    }

    /// Session status line, without the keyboard hint.
    #[func]
    pub fn debug_status_line(&self) -> GString {
        GString::from(self.session().status().line.as_str())
    }

    /// Names of discovered trainers, strongest first, separated by `|`.
    #[func]
    pub fn debug_discovered(&self) -> GString {
        let mut devices = self.session().discovered();
        devices.sort_by(|left, right| {
            right
                .rssi_dbm
                .unwrap_or(i16::MIN)
                .cmp(&left.rssi_dbm.unwrap_or(i16::MIN))
        });
        let names: Vec<String> = devices.into_iter().map(|device| device.name).collect();
        GString::from(names.join("|").as_str())
    }

    /// Rider mass the physics are using, in kilograms.
    #[func]
    pub fn debug_rider_mass_kg(&self) -> f64 {
        f64::from(self.session().rider().rider_mass_kg)
    }

    /// Trainer difficulty currently stored, as a fraction.
    #[func]
    pub fn debug_difficulty(&self) -> f64 {
        f64::from(self.session().settings().trainer_difficulty)
    }

    /// Whether resistance commands are enabled.
    #[func]
    pub fn debug_control_trainer(&self) -> bool {
        self.session().settings().control_trainer
    }

    /// Build a fresh session from the settings file, the way a second launch would.
    #[func]
    pub fn debug_reload_settings(&mut self) -> f64 {
        let launch = self.launch.clone().expect("launch");
        let loaded = Settings::load(&launch.settings_path);
        let (mut session, hub) = launch::open_session(&launch, loaded.settings);
        session.set_sim_power(self.keys.target_power_w().round() as u16);
        let mass = f64::from(session.rider().rider_mass_kg);
        self.session = Some(session);
        self.hub = hub;
        mass
    }

    /// Replace the session with one whose Bluetooth factory always fails.
    ///
    /// The world stays. The ride continues on the simulated rider.
    #[func]
    pub fn debug_use_no_bluetooth(&mut self) {
        let mut launch = self.launch.clone().expect("launch");
        launch.mode = TrainerMode::Off;
        let settings = self.session().settings().clone();
        let (session, _) = launch::open_session(&launch, settings);
        self.session = Some(session);
        self.hub = None;
        self.launch = Some(launch);
    }

    /// Point saves at `path` so a test can force a failed save.
    #[func]
    pub fn debug_set_settings_path(&mut self, path: GString) {
        if let Some(launch) = self.launch.as_mut() {
            launch.settings_path = PathBuf::from(path.to_string());
        }
    }
}

impl Game {
    /// One simulation step: sample, integrate, publish.
    fn step_ride(&mut self, dt: f64) -> Telemetry {
        let sample = self.read_trainer_sample();
        let telemetry = self.integrate_ride(dt, &sample);
        self.publish_telemetry(&telemetry);
        telemetry
    }

    /// Latest keyboard reading.
    ///
    /// The session reads the active trainer inside [`Session::tick`]. This
    /// seam stays so a later source can still be inspected before the step.
    /// The value returned here is what the simulated rider would report.
    fn read_trainer_sample(&mut self) -> TrainerSample {
        self.keys.sample()
    }

    /// Integrate `dt` seconds. The session applies the real trainer sample,
    /// sends the scaled grade, and publishes to the dashboard.
    fn integrate_ride(&mut self, dt: f64, _sample: &TrainerSample) -> Telemetry {
        self.advance_fake(dt as f32);
        self.session_mut().tick(dt)
    }

    /// Remember the snapshot. The dashboard publish happens inside the session tick.
    fn publish_telemetry(&mut self, telemetry: &Telemetry) {
        self.last = *telemetry;
    }

    fn advance_fake(&self, dt: f32) {
        if let Some(hub) = &self.hub {
            hub.advance(dt);
        }
    }

    fn session(&self) -> &Session {
        self.session.as_ref().expect("session")
    }

    fn session_mut(&mut self) -> &mut Session {
        self.session.as_mut().expect("session")
    }

    fn settings_path(&self) -> &PathBuf {
        &self.launch.as_ref().expect("launch").settings_path
    }

    fn ensure_catalog_loaded(&mut self) {
        if self.catalog.is_none() {
            self.catalog = Some(Rc::new(crate::assets::Catalog::load()));
        }
    }

    fn ensure_workout_cache(&mut self) {
        if self.workout_cache_valid {
            return;
        }
        self.cached_workout_plans = workout_plans(self.settings_path());
        self.cached_workout_summaries = self.session().workouts();
        self.workout_cache_valid = true;
    }

    fn invalidate_workout_cache(&mut self) {
        self.workout_cache_valid = false;
        self.cached_workout_plans.clear();
        self.cached_workout_summaries.clear();
    }

    fn sync_scene_course(&mut self) {
        if let Some(course) = self.session().course() {
            self.scene_course = Arc::new(course.clone());
        }
    }

    fn tick_endless_world(&mut self, distance: f64) {
        let view_distance_m = self.session().settings().view_distance_m;
        let Some(mut world_root) = self
            .base()
            .get_node_or_null("World")
            .and_then(|node| node.try_cast::<Node3D>().ok())
        else {
            return;
        };
        let Some(stream) = self.endless_world.as_mut() else {
            return;
        };
        let catalog = self.catalog.as_ref().expect("catalog");
        stream.tick(
            &mut world_root,
            distance,
            view_distance_m,
            &self.active_theme,
            catalog,
        );
    }

    fn tick_closed_world(&mut self, distance: f64) {
        let view_distance_m = self.session().settings().view_distance_m;
        let Some(stream) = self.closed_world.as_mut() else {
            return;
        };
        let catalog = self.catalog.as_ref().expect("catalog");
        stream.tick(distance, view_distance_m, &self.active_theme, catalog);
    }

    fn status_sentence(&self, telemetry: &Telemetry) -> String {
        let status = self.session().status();
        pp_view::hud::status_sentence(
            telemetry.elapsed_s,
            &status.line,
            &self.settings_warning,
            self.session().settings().last_trainer_id.is_none(),
        )
    }

    fn present(&mut self, telemetry: &Telemetry, dt: f64, together: &TogetherStatus) {
        self.last = *telemetry;
        let status = self.status_sentence(telemetry);
        let hide_hud = self.launch.as_ref().is_some_and(|launch| launch.no_hud) || self.hud_hidden;
        let show = self.shell.shows_hud() && !hide_hud;
        let hud_node = self.hud.clone();
        if let Some(mut hud_node) = hud_node {
            hud_node.set_visible(show);
            let mut hud = hud_node.bind_mut();
            hud.apply_telemetry(telemetry);
            hud.set_status(&status);
            hud.present(self.session(), dt);
            if let Some((name, detail)) = self.trainer_preview.clone() {
                hud.debug_trainer_text(&name, &detail);
            }
            // Up for the opening of the ride, and until the first lane change.
            hud.set_lane_hint(!self.lane_moved);
            hud.set_brake_hint(!self.brake_used);
            hud.set_pad_badge(self.pad_badge);
            let fish_line = if self.session().effective_arcade() && self.session().effective_fish()
            {
                pp_view::arcade::fish_counter(self.fish_count, self.fish_combo)
            } else {
                String::new()
            };
            hud.set_fish_text(&fish_line);
        }
        let distance = telemetry.lap_distance_m;
        let lane = self.lane.step(dt as f32);
        let lane_spec = self.lane.spec();
        let _slot = lane_spec.slot_fraction(lane.offset_m);
        self.session_mut()
            .set_lane_position(lane_spec.slot_fraction(lane.offset_m));
        let play = self.session().play();
        let arcade = self.session().effective_arcade();
        let fish_on = self.session().effective_fish();
        self.fish_count = play.fish_count;
        self.fish_combo = play.combo;
        let endless = self.session().endless_route().is_some();
        let lap_length_m = self.session().path().length_m().unwrap_or(0.0);
        let scene_course = Arc::clone(&self.scene_course);
        let course = &*scene_course;
        let (position, tangent) = if endless {
            pose_path(self.session().path(), distance)
        } else {
            pose(course, distance)
        };
        let ahead = if endless {
            self.session().path().tangent_at(distance + 8.0)
        } else {
            course.tangent_at(distance + 8.0)
        };
        let turn = tangent.x * ahead[2] - tangent.z * ahead[0];
        let spots = if self.fish_preview {
            preview_fish(telemetry.distance_m)
        } else if arcade && fish_on {
            play.fish_ahead
                .iter()
                .map(|fish| crate::fish::FishSpot {
                    index: fish.index,
                    distance_m: fish.total_distance_m,
                    slot: fish.slot,
                    golden: fish.golden,
                })
                .collect()
        } else {
            Vec::new()
        };
        let volume = f32::from(self.session().settings().music_volume) / 100.0;
        if !endless {
            if let Some(fish) = self.fish.as_mut() {
                fish.sync(
                    &spots,
                    course,
                    lane_spec,
                    dt as f32,
                    volume,
                    self.fish_combo,
                );
            }
            if let Some(banners) = self.banners.as_mut() {
                banners.sync(&play.segments, course);
            }
            place_ghost(
                &mut self.ghost_rider,
                &mut self.ghost_distance_m,
                &play,
                course,
                lane.slot,
                lane_spec,
                dt,
            );
        }
        let mut chrome = ride_chrome(&play, self.session().effective_powerups());
        if let Some(kind) = self.debug_powerup_override {
            chrome.power_name = pp_view::arcade::powerup_name(&format!("{kind:?}")).to_owned();
            chrome.power_kind = power_code(kind);
            chrome.power_active = true;
            chrome.power_fill = 0.78;
        }
        let boost_visual = self.boost_visual.step(
            chrome.power_kind,
            chrome.power_active && self.shell.screen() == Screen::Riding,
            chrome.power_fill,
            dt,
        );
        if let Some(mut hud) = self.hud.clone() {
            if together.room_open {
                let peers: Vec<together::PeerSample> = self
                    .session()
                    .room_peers()
                    .iter()
                    .map(|peer| together::PeerSample {
                        name: peer.name.clone(),
                        distance_m: peer.distance_m,
                        stale: peer.stale,
                    })
                    .collect();
                let lap_m = lap_length_m;
                let group = together::group_ride_hud(
                    true,
                    false,
                    peers.len(),
                    telemetry.distance_m,
                    lap_m,
                    &peers,
                );
                chrome.group_chip_label = group.chip_label;
                chrome.group_chip_detail = group.chip_detail;
                chrome.group_neighbours = group.neighbours;
            }
            let mut hud = hud.bind_mut();
            hud.set_chrome(chrome);
            hud.set_boost_visual(boost_visual);
        }
        self.push_prompts();
        let side = crate::road::flat_right(tangent);
        let lateral = lane.offset_m;
        const ROAD_KAPPA_TAU_S: f32 = 0.18;
        let bank_rad = if course.is_trail() {
            0.0
        } else {
            crate::road::smoothed_road_bank_rad(course, distance)
        };
        let smoothed_kappa = if course.is_trail() {
            0.0
        } else {
            let kappa = course.signed_curvature_at(distance);
            self.road_kappa.follow(kappa, dt, ROAD_KAPPA_TAU_S)
        };
        let lean = if course.is_trail() {
            let filtered = self.trail_turn.follow(turn, dt, TRAIL_TURN_TAU_S);
            camera::trail_corner_lean(filtered, telemetry.speed_mps, lane.lean_rad)
        } else {
            road_corner_lean_rad(smoothed_kappa, telemetry.speed_mps, lane.lean_rad)
        };
        let mut position = position + side * lateral;
        if course.is_trail() {
            position.y += crate::road::trail_tyre_lift_m(lateral);
        } else {
            position.y += crate::road::road_bank_tyre_dy(lateral, bank_rad);
        }
        let ftp_w = f32::from(self.session().settings().ftp_w);
        if let Some(rider) = self.rider.as_mut() {
            let mut rider = rider.bind_mut();
            rider.set_ride_state(
                telemetry.power_w,
                ftp_w,
                telemetry.grade_pct,
                telemetry.speed_mps,
            );
            rider.set_boost_visual(boost_visual);
            rider.place(
                position,
                tangent,
                telemetry.distance_m,
                telemetry.cadence_rpm,
                dt,
                lean,
            );
        }
        let humans = human_bot_metas(self.session());
        if !endless && let Some(bots) = self.bots.as_mut() {
            let input = crate::bots::BotSyncInput {
                bots: &play.bots,
                humans: &humans,
            };
            bots.sync(&input, course, lane_spec, telemetry.distance_m, dt);
        }
        if endless {
            self.tick_endless_world(distance);
        } else if self.closed_world.is_some() {
            self.tick_closed_world(distance);
        }
        self.apply_sky(position, tangent, telemetry.elapsed_s as f32, dt as f32);
        let rider_xf = self
            .rider
            .as_ref()
            .map(|rider| rider.get_global_transform());
        let camera_mode = self.camera_mode;
        let flat_heading = Vector3::new(tangent.x, 0.0, tangent.z);
        let (heading_x, heading_z) = if flat_heading.length_squared() > 1.0e-8 {
            let h = flat_heading.normalized();
            (h.x, h.z)
        } else {
            (0.0, -1.0)
        };
        let chase_ctx = build_chase_context(ChaseContextArgs {
            path: self.session().path(),
            course,
            endless,
            telemetry,
            dt,
            distance,
            heading_x,
            heading_z,
            scenic_spots: &self.scenic_spots,
        });
        if let (Some(camera), Some(transform)) = (self.camera.as_mut(), rider_xf) {
            let menu_frame = match self.shell.screen() {
                Screen::Title => MenuFrame::Title,
                Screen::RiderBike => MenuFrame::RiderShowcase,
                _ => MenuFrame::None,
            };
            let trail_camera = course.is_trail()
                && menu_frame == MenuFrame::None
                && matches!(
                    camera_mode,
                    CameraMode::Chase
                        | CameraMode::Scenic
                        | CameraMode::Drone
                        | CameraMode::Helicopter
                );
            let camera_transform = if trail_camera {
                let heading = Vector3::new(heading_x, 0.0, heading_z);
                let yaw_target = heading.x.atan2(heading.z);
                let yaw = self
                    .trail_yaw
                    .follow(yaw_target, dt, TRAIL_CAMERA_YAW_TAU_S);
                trail_camera_transform(transform.origin, yaw)
            } else {
                transform
            };
            let mut cam = camera.bind_mut();
            cam.set_boost_fov(boost_visual.fov_boost_deg);
            let dynamics = if course.is_trail() {
                None
            } else {
                Some(ChaseDynamics {
                    bank_rad,
                    corner_lean_rad: lean,
                    gallery_up_cap_m: gallery_chase_up_cap(course, distance),
                })
            };
            cam.follow(
                camera_transform,
                dt,
                camera_mode,
                menu_frame,
                &chase_ctx,
                dynamics,
            );
        }
        self.sync_tv_cast(dt);
    }

    fn sync_tv_cast(&mut self, dt: f64) {
        let cast = self.session().tv_cast_status();
        if let (Some(menu), Some(session)) = (&mut self.menu, &mut self.session) {
            menu.refresh_cast(&cast, session);
        }
        let camera_state = self
            .camera
            .as_ref()
            .and_then(|camera| camera.bind().active_camera_state());
        let game_gd = self.to_gd();
        let mut game_node = self.base_mut().clone();
        let mut hud = self.hud.clone();
        if let Some(frame) = self.tv_cast.sync(
            &mut game_node,
            &game_gd,
            hud.as_mut(),
            camera_state,
            &cast,
            dt,
        ) {
            self.session().push_tv_cast_frame(frame);
        }
    }

    fn apply_sky(&mut self, position: Vector3, forward: Vector3, ride_s: f32, dt: f32) {
        let Some(mut atmosphere) = self.atmosphere.clone() else {
            return;
        };
        let pinned = self.debug_sky.clone();
        let session = self.session();
        let (time_id, weather_id) = match pinned.as_ref() {
            Some((time, weather)) => (time.as_str(), weather.as_str()),
            None => (session.effective_time_of_day(), session.effective_weather()),
        };
        let rainbow = matches!(weather_id, "rainbow" | "after-rain");
        let mut state = pp_atmosphere::ride_atmosphere_theme(
            &self.active_theme,
            parse_time(time_id),
            parse_weather(if rainbow { "clear" } else { weather_id }),
            ride_s,
            1,
        );
        if rainbow {
            state.wetness = 0.42;
            state.rainbow = 0.92 * pp_atmosphere::rainbow_sun_factor(state.sun_elevation_deg);
        }
        atmosphere
            .bind_mut()
            .apply_atmosphere(&state, position, forward, dt);
    }

    fn nudge_workout(&mut self, delta: i8) {
        let current = self
            .session()
            .play()
            .workout
            .map(|workout| workout.bias_percent)
            .unwrap_or(0);
        let next = (i16::from(current) + i16::from(delta)).clamp(-25, 25) as i8;
        self.session_mut().set_workout_bias(next);
    }

    fn toggle_fullscreen(&mut self) {
        let mut settings = self.session().settings().clone();
        settings.fullscreen = !settings.fullscreen;
        menu::apply_window_mode(settings.fullscreen);
        self.session_mut().apply_settings(settings);
        self.save_settings();
    }

    fn confirm_menu_quit(&mut self) {
        if let Some(launch) = self.launch.as_mut() {
            launch.quit_from_menu = false;
        }
        if self.menu.as_ref().is_some_and(RideMenu::is_open) {
            let mut menu = self.menu.take().expect("menu");
            menu.close_with_session(self.session_mut());
            self.menu = Some(menu);
        }
        self.settings_direct = false;
        self.shell.open_quit_confirm();
        let together = self.session().together();
        self.refresh_screens(&together);
        self.sync_music();
    }

    /// Back from settings. A direct Trainer or Heart rate page closes the menu.
    fn back_out_of_settings(&mut self) {
        self.menu_command(Command::Back, true);
        if self.settings_direct && self.menu.as_ref().is_some_and(RideMenu::is_open) {
            let mut menu = self.menu.take().expect("menu");
            menu.close_with_session(self.session_mut());
            self.menu = Some(menu);
        }
        self.leave_settings_if_menu_closed();
    }

    fn leave_settings_if_menu_closed(&mut self) {
        if self.menu.as_ref().is_some_and(|menu| !menu.is_open()) {
            self.shell.leave_settings();
            self.settings_direct = false;
        }
    }

    /// Steam overlay invite while a room is open. Otherwise a short hint.
    fn invite_from_pause(&mut self) {
        let status = self.session().together();
        if status.caps.steam && status.room_open {
            // Peer id 0 opens the Steam invite dialog for the current lobby.
            self.session_mut().together_invite(0);
        } else if let Some(screens) = self.screens.as_mut() {
            screens.toast("Open Steam overlay to invite friends", 2.0);
        }
    }

    /// Step the saved rider, kit, or bike and redraw the parked rider immediately.
    fn apply_rider_step(&mut self, field: RiderBikeField, increase: bool) {
        let snap = menu_snapshot(self.session());
        let mut settings = snap.settings;
        match field {
            RiderBikeField::Rider => {
                settings.rider = step_named(&settings.rider, &snap.riders, increase);
            }
            RiderBikeField::Kit => {
                settings.kit = step_named(&settings.kit, &snap.kits, increase);
            }
            RiderBikeField::Bike => {
                settings.bike = step_named(&settings.bike, &snap.bikes, increase);
            }
        }
        self.session_mut().apply_settings(settings);
        self.sync_rider_preset();
        self.save_settings();
        let together = self.session().together();
        self.refresh_screens(&together);
    }

    fn on_menu_key(&mut self) {
        self.mouse_look_drag = false;
        if self.shell.screen() == Screen::Settings {
            self.back_out_of_settings();
            self.sync_music();
            let together = self.session().together();
            self.refresh_screens(&together);
            return;
        }
        if self.together.is_some() {
            self.together_command(Command::Back, true);
            self.sync_music();
            return;
        }
        self.shell_command(Command::Back, true);
        self.sync_music();
        let together = self.session().together();
        self.refresh_screens(&together);
    }

    fn poll_shell(&mut self, dt: f64) {
        if self.together.is_some() {
            self.poll_together(dt);
            return;
        }
        if self.shell.screen() == Screen::Settings {
            self.poll_menu(dt);
            self.leave_settings_if_menu_closed();
            return;
        }
        let input = Input::singleton();
        let fresh = if input.is_action_just_pressed("menu_accept") {
            Some(Command::Accept)
        } else if input.is_action_just_pressed("menu_up") {
            Some(Command::Up)
        } else if input.is_action_just_pressed("menu_down") {
            Some(Command::Down)
        } else if input.is_action_just_pressed("menu_left") {
            Some(Command::Left)
        } else if input.is_action_just_pressed("menu_right") {
            Some(Command::Right)
        } else {
            None
        };
        if let Some(command) = fresh {
            self.shell_command(command, true);
            return;
        }
        if let Some(command) = self.held_menu_step(dt) {
            self.shell_command(command, false);
        }
    }

    fn shell_command(&mut self, command: Command, fresh: bool) {
        let before = self.shell.screen();
        let courses = if before == Screen::Course {
            self.course_cards()
        } else {
            Vec::new()
        };
        let snap = menu_snapshot(self.session());
        self.note_ui(command, fresh);
        let effect = self.shell.handle(command, fresh, &snap, &courses);
        let after = self.shell.screen();
        if before != Screen::Workout && after == Screen::Workout {
            self.invalidate_workout_cache();
        }
        if before != Screen::Course && after == Screen::Course {
            let index = self.active_course_index();
            let reversed = self.session().course_reversed();
            self.shell.open_course_picker(index, reversed);
        }
        if before == Screen::Course && after == Screen::Title && matches!(command, Command::Back) {
            self.shell
                .show_course_reversed(self.session().course_reversed());
        }
        if matches!(command, Command::Back) && after == Screen::Title && self.start_when_ready {
            self.start_when_ready = false;
            if let Some(job) = self.course_load.as_ref() {
                let (stage, pct) = job.current_progress();
                self.paint_course_loading_banner(stage, pct);
            }
        }
        self.apply_shell(effect);
    }

    fn apply_shell(&mut self, effect: ShellEffect) {
        if matches!(effect, ShellEffect::BeginRide | ShellEffect::RideAgain)
            && self.course_load.is_some()
        {
            self.start_when_ready = true;
            self.shell.stay_on_title();
            if let Some(job) = self.course_load.as_ref() {
                let (stage, pct) = job.current_progress();
                self.paint_course_loading_banner(stage, pct);
            }
            let together = self.session().together();
            self.refresh_screens(&together);
            self.sync_music();
            return;
        }
        match effect {
            ShellEffect::None => {}
            ShellEffect::BeginRide | ShellEffect::RideAgain => {
                self.session_mut().hold_at_start();
                self.session_mut().begin_ride();
                self.keys.set_target_power(150.0);
                self.session_mut().set_sim_power(150);
                self.restore_power_hint();
            }
            ShellEffect::Resume => self.restore_power_hint(),
            ShellEffect::Quit => self.request_quit(),
            ShellEffect::EndRide => {
                self.session_mut().end_ride();
            }
            ShellEffect::BackToTitle => {
                self.session_mut().hold_at_start();
                self.session_mut().set_sim_power(0);
                self.keys.set_target_power(0.0);
            }
            ShellEffect::PickCourse(index) => self.pick_course(index),
            ShellEffect::ToggleCourseDirection => {}
            ShellEffect::Reroll(index) => {
                self.session_mut().reroll(index);
            }
            ShellEffect::OpenGeneratorEditor(index) => {
                if let Some(choice) = self
                    .session_mut()
                    .course_catalog()
                    .get(index)
                    .map(|option| option.choice.clone())
                {
                    self.shell.open_generator_editor(index, choice);
                }
            }
            ShellEffect::RefreshGenerator(choice) => {
                self.session_mut().refresh_generator_catalog(choice);
            }
            ShellEffect::CommitGenerator { index, choice } => {
                self.session_mut().refresh_generator_catalog(choice);
                self.pick_course(index);
            }
            ShellEffect::OpenRides => self.open_rides_folder(),
            ShellEffect::SelectWorkout(id) => {
                self.session_mut().select_workout(id.as_deref());
                self.invalidate_workout_cache();
            }
            ShellEffect::SelectPlan(plan_id) => {
                if let Some(id) = plan_id.as_deref() {
                    if let Some(plan) = pp_session::find_plan(id) {
                        let progress = pp_session::PlanProgress {
                            plan_id: id.to_owned(),
                            completed: self.session().coach_snapshot().completed_plan_sessions,
                        };
                        let next = progress.next_session(plan);
                        self.session_mut().select_training_plan(Some(id));
                        if let Some((_, session)) = next {
                            self.session_mut().select_workout(Some(session.workout_id));
                            let workout_name = self
                                .cached_workout_summaries
                                .iter()
                                .find(|w| w.id == session.workout_id)
                                .map(|w| w.name.as_str())
                                .unwrap_or(session.focus)
                                .to_owned();
                            if let Some(screens) = self.screens.as_mut() {
                                screens.toast(
                                    &format!("Plan: {} · Next: {workout_name}", plan.name),
                                    4.0,
                                );
                            }
                        } else if let Some(screens) = self.screens.as_mut() {
                            screens.toast(&format!("Plan: {}", plan.name), 4.0);
                        }
                    }
                } else {
                    self.session_mut().select_training_plan(None);
                    if let Some(screens) = self.screens.as_mut() {
                        screens.toast("Training plan cleared", 3.0);
                    }
                }
                self.invalidate_workout_cache();
            }
            ShellEffect::WorkoutBias(delta) => self.nudge_workout(delta),
            ShellEffect::SkipWorkout => self.session_mut().skip_workout_step(),
            ShellEffect::UploadStrava => self.session_mut().upload_last_ride_to_strava(),
            ShellEffect::AcceptFtp(watts) => self.session_mut().accept_ramp_ftp(watts),
            ShellEffect::OpenTogether => self.open_together(),
            ShellEffect::OpenNetRiders => {
                self.refresh_net_rider_rows();
            }
            ShellEffect::NetInvite => self.invite_from_pause(),
            ShellEffect::RestartRide => {
                self.session_mut().restart();
                self.ghost_distance_m = 0.0;
                self.boost_visual.reset();
                let telemetry = self.session().telemetry();
                let together = self.session().together();
                self.present(&telemetry, 0.0, &together);
                if let Some(screens) = self.screens.as_mut() {
                    screens.toast("Ride restarted", 2.0);
                }
            }
            ShellEffect::StepRider(increase) => {
                self.apply_rider_step(RiderBikeField::Rider, increase)
            }
            ShellEffect::StepKit(increase) => self.apply_rider_step(RiderBikeField::Kit, increase),
            ShellEffect::StepBike(increase) => {
                self.apply_rider_step(RiderBikeField::Bike, increase)
            }
            ShellEffect::LeaveNetGroup => {
                self.session_mut().together_leave();
                self.close_together();
            }
            ShellEffect::Menu(action) => {
                let mut menu = self.menu.take().expect("menu");
                self.settings_direct = matches!(
                    action,
                    pp_view::menu::Action::Scan | pp_view::menu::Action::OpenHeart
                );
                match action {
                    pp_view::menu::Action::Scan => {
                        self.session_mut().start_scan();
                        menu.open_pairing(self.session_mut());
                    }
                    pp_view::menu::Action::OpenHeart => {
                        menu.show_heart(self.session_mut());
                    }
                    _ => menu.open(self.session_mut()),
                }
                self.menu = Some(menu);
            }
        }
        if self.shell.screen() == Screen::Settings
            && self.menu.as_ref().is_some_and(|menu| !menu.is_open())
        {
            let mut menu = self.menu.take().expect("menu");
            menu.open(self.session_mut());
            self.menu = Some(menu);
            self.settings_direct = false;
        }
        self.sync_music();
    }

    fn refresh_screens(&mut self, _together: &TogetherStatus) {
        if self.together.is_some() {
            if self.together_view_dirty
                && let Some(screens) = self.screens.as_mut()
                && let Some(together) = self.together.as_ref()
            {
                screens.show_together(&together.view());
                self.together_view_dirty = false;
            }
            return;
        }
        self.shell
            .set_workout_active(self.session().play().workout.is_some());
        let facts = self.session().course_facts();
        let trainer = self.session().connection().trainer_name.unwrap_or_else(|| {
            if self.session().connection().phase == pp_session::LinkPhase::Searching {
                "Searching".to_owned()
            } else {
                "Not paired".to_owned()
            }
        });
        let detail = format!(
            "{:.1} km · {:.0} m ascent",
            facts.length_m / 1000.0,
            facts.total_ascent_m
        );
        if self.shell.screen() == Screen::Progress {
            let profile = self.session().profile();
            let page = progress_page(&profile);
            let rows = vec![
                pp_view::shell::ShellRow {
                    label: String::new(),
                    detail: String::new(),
                    header: false,
                };
                page.badges.len().max(1)
            ];
            self.shell.set_progress(rows, Vec::new());
            if let Some(screens) = self.screens.as_mut() {
                screens.set_progress_page(page);
            }
        }
        if self.shell.screen() == Screen::Metrics {
            let profile = self.session().profile();
            let snapshot = pp_view::shell::MetricsSnapshot {
                rides: profile.rides,
                distance_m: profile.distance_m,
                ascent_m: profile.ascent_m,
                time_s: profile.time_s,
                fish: profile.fish,
                golden_fish: profile.golden_fish,
                best_combo: profile.best_combo,
                streak_days: profile.streak_days,
                segment_records: profile.segment_records,
                routes: profile.courses,
                records: self
                    .session()
                    .stored_records()
                    .into_iter()
                    .map(|course| pp_view::shell::MetricsRecord {
                        key: course.key,
                        length_m: course.length_m,
                        efforts: course
                            .efforts
                            .into_iter()
                            .map(|effort| pp_view::shell::MetricsEffort {
                                segment_id: effort.segment_id,
                                time_s: effort.time_s,
                                date: effort.date,
                            })
                            .collect(),
                        standing_start_s: course.standing_start_s,
                        standing_start_date: course.standing_start_date,
                    })
                    .collect(),
                coach: Some(self.session().coach_snapshot()),
            };
            let rows = pp_view::shell::metrics_rows(&snapshot);
            self.shell.set_metrics(rows);
        }
        if self.shell.screen() == Screen::Trends {
            let coach = self.session().coach_snapshot();
            let ftp_w = self.session().settings().ftp_w;
            self.shell.set_trends(pp_view::shell::trends_rows(&coach));
            if let Some(screens) = self.screens.as_mut() {
                screens.set_trends_chart(pp_view::shell::trends_chart(&coach, ftp_w));
            }
        }
        let screen = self.shell.screen();
        let needs_workouts = matches!(screen, Screen::Title | Screen::Workout | Screen::Pause);
        if needs_workouts {
            self.ensure_workout_cache();
            let workouts = &self.cached_workout_summaries;
            let plans = &self.cached_workout_plans;
            let ftp_w = self.session().settings().ftp_w;
            let chosen = self.session().selected_workout_id();
            let coach = self.session().coach_snapshot();
            let workout_catalog: Vec<(String, String, String)> = workouts
                .iter()
                .map(|plan| {
                    (
                        plan.name.clone(),
                        workout_detail(plan, plans, ftp_w),
                        plan.id.clone(),
                    )
                })
                .collect();
            let (workout_rows, workout_entries, plan_title) = pp_view::shell::plan_workout_rows(
                coach.active_plan_id.as_deref(),
                &coach.completed_plan_sessions,
                chosen,
                &workout_catalog,
            );
            let workout_name = plan_title.unwrap_or_else(|| {
                chosen
                    .and_then(|id| workouts.iter().find(|plan| plan.id == id))
                    .map(|plan| plan.name.clone())
                    .unwrap_or_else(|| "Free ride".to_owned())
            });
            if screen == Screen::Workout {
                let plan_spark_count = pp_session::builtin_plans().len()
                    + 1
                    + usize::from(coach.active_plan_id.is_some());
                let mut samples = vec![Vec::new(); plan_spark_count];
                for plan in workouts {
                    samples.push(sample_bars(&plan.profile));
                }
                if let Some(screens) = self.screens.as_mut() {
                    screens.set_workout_samples(samples);
                }
            }
            self.shell
                .set_workouts(&workout_name, workout_rows, workout_entries);
        }
        let cards = self.course_cards();
        let totals = self.session().summary();
        let upload = matches!(
            self.session().strava_state(),
            pp_session::StravaState::Connected { .. }
        ) && self.ride_file.as_ref().is_some_and(|note| note.saved)
            && !totals.strava_uploaded;
        let ftp = totals
            .workout_result
            .as_ref()
            .and_then(|result| result.ramp_test_ftp_w)
            .filter(|watts| watts.is_finite() && *watts > 0.0)
            .map(|watts| watts.round() as u16)
            .or(totals.suggested_ftp_w);
        self.shell.set_summary_extra(upload, ftp);
        let summary_line = format!(
            "{:.0} s · {:.2} km · {:.0} m up · {:.0} W avg",
            totals.elapsed_s,
            totals.distance_m / 1000.0,
            totals.ascent_m,
            totals.average_power_w
        );
        if self.shell.screen() != Screen::Course {
            self.shell
                .show_course_reversed(self.session().course_reversed());
        }
        let course_label = self.session().active_course_label_with_direction();
        let snap = menu_snapshot(self.session());
        let rider_name = named_option(&snap.riders, &snap.settings.rider);
        let kit_name = named_option(&snap.kits, &snap.settings.kit);
        let bike_name = named_option(&snap.bikes, &snap.settings.bike);
        self.shell.set_rider_bike(rider_name, kit_name, bike_name);
        let net = pp_view::shell::ShellNet {
            in_group: snap.in_group,
            steam_invites: snap.steam_invites,
        };
        self.shell.set_net(net);
        if self.shell.screen() == Screen::NetRiders {
            self.refresh_net_rider_rows();
        }
        if !self.last_summary_results.is_empty() {
            self.shell
                .set_summary_results(self.last_summary_results.clone());
        }
        let view = self.shell.view(
            &course_label,
            &trainer,
            &detail,
            &cards,
            &summary_line,
            self.session()
                .heart_rate_name()
                .as_deref()
                .unwrap_or("Not paired"),
        );
        let profiles: Vec<Vec<(f32, f32)>> =
            cards.iter().map(|card| card.profile.clone()).collect();
        let figures = if self.shell.screen() == Screen::Summary {
            summary_figures(&totals)
        } else {
            Vec::new()
        };
        let course_previews = self.course_previews();
        let ride_file = self.ride_file.clone();
        if let Some(screens) = self.screens.as_mut() {
            screens.show(&view, &profiles, &figures, &course_previews);
            let note = (self.shell.screen() == Screen::Summary).then_some(ride_file.as_ref());
            screens.set_ride_file(note.flatten());
        }
    }

    fn course_previews(&mut self) -> Vec<crate::screens::CoursePreview> {
        if self.shell.screen() != Screen::Course {
            return Vec::new();
        }
        let reversed = self.shell.course_reversed();
        self.session_mut()
            .course_catalog()
            .iter()
            .map(|option| {
                let theme_label = theme_display_label(option.theme.as_str());
                let mood_label = CourseMood::parse(option.mood.as_str())
                    .unwrap_or_default()
                    .label();
                let bots = if !option.bots { " · No bots" } else { "" };
                let meta = format!(
                    "{theme_label} · {mood_label}{bots} · +{:.0} m · {:.1}% to {:.1}%",
                    option.ascent_m, option.min_grade_pct, option.max_grade_pct,
                );
                crate::screens::CoursePreview {
                    map_points: option.map_points.clone(),
                    description: option.description.clone(),
                    meta,
                    theme: option.theme.to_owned(),
                    reversed,
                }
            })
            .collect()
    }

    fn course_cards(&mut self) -> Vec<CourseCard> {
        if self.shell.screen() != Screen::Course {
            return Vec::new();
        }
        let reversed = self.shell.course_reversed();
        self.session_mut()
            .course_catalog()
            .iter()
            .map(|option| {
                let profile = if reversed {
                    mirrored_profile(&option.profile)
                } else {
                    option.profile.clone()
                };
                let max_grade_pct = if reversed {
                    (-option.min_grade_pct).max(0.0)
                } else {
                    option.max_grade_pct
                };
                CourseCard {
                    name: option.name.clone(),
                    length_m: option.length_m,
                    ascent_m: option.ascent_m as f32,
                    max_grade_pct,
                    profile,
                    rerollable: option.choice.is_rerollable(),
                    endless: matches!(option.choice, CourseChoice::Endless { .. }),
                    generator: option.generator_card,
                }
            })
            .collect()
    }

    fn active_course_index(&mut self) -> usize {
        let choice = self.session().course_choice().clone();
        self.session_mut()
            .course_catalog()
            .iter()
            .position(|option| option.choice == choice)
            .unwrap_or(0)
    }

    fn pick_course(&mut self, index: usize) {
        let Some(choice) = self
            .session_mut()
            .course_catalog()
            .get(index)
            .map(|option| option.choice.clone())
        else {
            return;
        };
        let reversed = if matches!(choice, CourseChoice::Endless { .. }) {
            false
        } else {
            self.shell.course_reversed()
        };
        if self.session().course_choice() == &choice && self.session().course_reversed() == reversed
        {
            self.shell
                .show_course_reversed(self.session().course_reversed());
            return;
        }
        if let Some(job) = self.course_load.take() {
            job.cancel_and_cleanup();
        }
        self.course_load_gen = self.course_load_gen.wrapping_add(1);
        self.start_when_ready = false;

        let label = choice.label_with_direction(reversed);
        let theme_stem = self.theme_stem_for_choice(&choice);
        let (theme, fallback) = crate::theme::load_named(&theme_stem);
        self.ensure_catalog_loaded();
        let catalog = self.catalog.as_ref().expect("catalog");
        let textured = catalog.has_ground_textures(&theme);
        let custom = self.session().custom_route_for(&choice);
        let rider_distance_m = if matches!(choice, CourseChoice::Endless { .. }) {
            pp_session::ENDLESS_START_M
        } else {
            self.session().telemetry().lap_distance_m
        };
        let load_gen = self.course_load_gen;
        self.course_load = Some(world::loader::CourseLoadJob::start_local(
            load_gen,
            label.clone(),
            theme.name.clone(),
            theme,
            fallback,
            choice,
            reversed,
            textured,
            custom,
            rider_distance_m,
            self.session().settings().view_distance_m,
        ));
        self.paint_course_loading_banner(CourseLoadStage::Route, 0);
    }

    fn theme_stem_for_choice(&self, choice: &CourseChoice) -> String {
        if let Some(id) = choice.route_id() {
            if self.session().course_choice().route_id() == Some(id) {
                if let Some(course) = self.session().course() {
                    return CourseChoice::theme_from_course(course).to_owned();
                }
                return self.session().active_theme_name().to_owned();
            }
            let custom = self.session().custom_route_for(choice);
            if let Ok(prepared) = pp_session::prepare_road(choice, false, &custom) {
                return prepared.theme_name().to_owned();
            }
        }
        choice.theme_name().to_owned()
    }

    fn paint_course_loading_banner(&mut self, stage: CourseLoadStage, percent: u8) {
        let label = self
            .course_load
            .as_ref()
            .map(|job| job.label().to_owned())
            .unwrap_or_default();
        let text = course_loading_banner(&label, stage, percent, self.start_when_ready);
        if let Some(screens) = self.screens.as_mut() {
            screens.set_loading_banner(&text);
        }
    }

    fn advance_course_load(&mut self) {
        let generation = self.course_load_gen;
        let Some(mut job) = self.course_load.take() else {
            return;
        };
        if job.generation() != generation {
            job.cancel_and_cleanup();
            return;
        }
        self.ensure_catalog_loaded();
        let catalog = self.catalog.as_ref().expect("catalog");
        let result = job.poll(catalog, world::loader::UPLOAD_BUDGET_US);
        match result {
            world::loader::PollResult::Idle => {
                self.course_load = Some(job);
            }
            world::loader::PollResult::InProgress(stage, pct) => {
                self.course_load = Some(job);
                self.paint_course_loading_banner(stage, pct);
                let together = self.session().together();
                self.refresh_screens(&together);
            }
            world::loader::PollResult::Ready(completed) => {
                self.finish_course_load(*completed);
            }
            world::loader::PollResult::Failed(err) => {
                godot_error!("Penguin Pass: {err}");
                if let Some(screens) = self.screens.as_mut() {
                    screens.toast(&err, 5.0);
                    screens.clear_loading_banner();
                }
                self.start_when_ready = false;
            }
            world::loader::PollResult::Cancelled => {
                if let Some(screens) = self.screens.as_mut() {
                    screens.clear_loading_banner();
                }
            }
        }
    }

    fn flush_course_load_sync(&mut self) {
        let Some(job) = self.course_load.take() else {
            return;
        };
        self.ensure_catalog_loaded();
        let catalog = self.catalog.as_ref().expect("catalog");
        match job.flush_sync(catalog) {
            Ok(completed) => self.finish_course_load(completed),
            Err(err) => {
                godot_error!("Penguin Pass: {err}");
                if let Some(screens) = self.screens.as_mut() {
                    screens.toast(&err, 5.0);
                    screens.clear_loading_banner();
                }
                self.start_when_ready = false;
            }
        }
    }

    fn finish_course_load(&mut self, mut completed: world::loader::CompletedWorld) {
        if let Some(catalog) = self.catalog.as_ref() {
            catalog.begin_upload_step_unlimited();
        }
        if let world::loader::CourseLoadSource::LocalPick { choice, reversed } = &completed.source {
            if let Some(road) = completed.prepared_road.take()
                && let Err(err) =
                    self.session_mut()
                        .install_prepared_road(choice.clone(), *reversed, road)
            {
                completed.staging_world.free();
                if let Some(screens) = self.screens.as_mut() {
                    screens.toast(&err, 5.0);
                }
                self.course_load = None;
                if let Some(screens) = self.screens.as_mut() {
                    screens.clear_loading_banner();
                }
                self.start_when_ready = false;
                return;
            }
            self.shell
                .show_course_reversed(self.session().course_reversed());
        }

        if let Some(mut node) = self
            .base()
            .get_node_or_null("World")
            .and_then(|n| n.try_cast::<Node3D>().ok())
        {
            node.set_name("WorldOld");
            node.queue_free();
        }
        self.endless_world = None;
        self.closed_world = None;
        self.scene_field = None;
        let mut staging = completed.staging_world;
        staging.set_name("World");
        self.base_mut().add_child(&staging);

        self.active_theme = completed.theme;
        self.theme_name = completed.theme_name;
        self.theme_fallback = completed.theme_fallback;
        self.scatter_count = completed.scatter_count;
        self.scatter_checksum = completed.scatter_checksum;
        self.scatter_violations = completed.scatter_violations;
        self.endless_world = completed.endless_world;
        self.closed_world = completed.closed_world;
        self.scenic_spots = completed.scenic_spots;
        self.scene_field = completed.scene_field;
        if let Some(course) = completed.scene_course {
            let length_m = course.length_m();
            let profile: Vec<(f64, f32)> = course
                .profile(20.0)
                .iter()
                .map(|point| (point.distance_m, point.elevation_m))
                .collect();
            self.reset_lane_for_course(&course);
            self.scene_course = course;
            if let Some(hud) = self.hud.as_mut() {
                hud.bind_mut().set_profile(&profile, length_m);
            }
        } else if self.endless_world.is_some() {
            self.scatter_count = 0;
            self.scatter_checksum = 0;
            self.scatter_violations = 0;
            let points = world::stream::endless_profile_points(self.session().path());
            if let Some(hud) = self.hud.as_mut() {
                hud.bind_mut().set_profile(&points, 0.0);
            }
            self.sync_scene_course();
        }
        self.atmosphere = staging.try_get_node_as::<crate::world::Atmosphere>("Atmosphere");
        self.sync_music_mood();
        self.course_load = None;
        if let Some(screens) = self.screens.as_mut() {
            screens.clear_loading_banner();
        }

        if self.start_when_ready && self.shell.screen() == Screen::Title {
            self.start_when_ready = false;
            self.session_mut().hold_at_start();
            self.session_mut().begin_ride();
            self.shell.enter_ride_screen();
            self.keys.set_target_power(150.0);
            self.session_mut().set_sim_power(150);
            self.restore_power_hint();
        }

        let together = self.session().together();
        self.refresh_screens(&together);
    }

    fn load_choice(&mut self, choice: pp_session::CourseChoice) -> bool {
        if let Err(err) = self.session_mut().set_course(choice) {
            godot_error!("Penguin Pass: {err}");
            return false;
        }
        let theme = self.session().active_theme_name().to_owned();
        self.rebuild_world(&theme);
        true
    }

    fn reset_lane_for_course(&mut self, course: &Course) {
        self.lane = pp_view::lane::Lane::new(lane_spec_for_course(course));
        self.trail_turn.reset();
        self.road_kappa.reset();
        self.trail_yaw.reset();
    }

    fn rebuild_world(&mut self, theme_name: &str) {
        if let Some(node) = self.base().get_node_or_null("World") {
            node.free();
        }
        self.endless_world = None;
        self.closed_world = None;
        let mut world_root = Node3D::new_alloc();
        world_root.set_name("World");
        let (theme, fallback) = crate::theme::load_named(theme_name);
        self.active_theme = theme.clone();
        self.ensure_catalog_loaded();
        self.theme_name = theme.name.clone();
        self.theme_fallback = fallback;
        let closed_course = if self.session().endless_route().is_some() {
            None
        } else {
            self.session().course().cloned()
        };
        if let Some(course) = closed_course.as_ref() {
            self.reset_lane_for_course(course);
        }
        let catalog = self.catalog.as_ref().expect("catalog");
        world::build_environment(&mut world_root, &theme, catalog);
        let lap_m = self.session().telemetry().lap_distance_m;
        if let Some(route) = self.session().endless_route() {
            self.endless_world = Some(world::build_endless(
                &mut world_root,
                route,
                &theme,
                catalog,
                lap_m,
                self.session().settings().view_distance_m,
            ));
            self.scatter_count = 0;
            self.scatter_checksum = 0;
            self.scatter_violations = 0;
            self.scenic_spots.clear();
            let points = world::stream::endless_profile_points(self.session().path());
            if let Some(hud) = self.hud.as_mut() {
                hud.bind_mut().set_profile(&points, 0.0);
            }
        } else {
            let course = closed_course.expect("course");
            let (report, scenic_spots, closed) = world::build_course(
                &mut world_root,
                &course,
                &theme,
                catalog,
                lap_m,
                self.session().settings().view_distance_m,
            );
            self.closed_world = Some(closed);
            self.scatter_count = report.count;
            self.scatter_checksum = report.checksum;
            self.scatter_violations = report.violations;
            self.scenic_spots = scenic_spots;
            let profile: Vec<(f64, f32)> = course
                .profile(20.0)
                .iter()
                .map(|point| (point.distance_m, point.elevation_m))
                .collect();
            if let Some(hud) = self.hud.as_mut() {
                hud.bind_mut().set_profile(&profile, course.length_m());
            }
            self.sync_scene_course();
        }
        self.atmosphere = world_root.try_get_node_as::<crate::world::Atmosphere>("Atmosphere");
        self.base_mut().add_child(&world_root);
        self.sync_music_mood();
    }

    fn sync_rider_preset(&mut self) {
        let id = self.session().settings().rider.clone();
        let kit = self.session().settings().kit.clone();
        let bike = self.session().settings().bike.clone();
        if let Some(rider) = self.rider.as_mut() {
            let mut rider = rider.bind_mut();
            if rider.preset_id() != id {
                rider.set_preset(&id);
            }
            rider.set_kit(&kit);
            if rider.bike_id() != bike {
                rider.set_bike(&bike);
            }
        }
    }

    fn sync_pads(&mut self) {
        if self.pad_preview {
            let state = self.controllers.as_ref().map(|link| link.state());
            self.pad_badge = pad_badge(true, state.as_ref());
            let status = pp_view::menu::ControllerStatus {
                zwift: state.as_ref().map(link_word).unwrap_or_default(),
                openbike: String::new(),
            };
            if let Some(menu) = self.menu.as_mut() {
                menu.set_controller_status(status);
            }
            return;
        }
        let zwift_on = self.session().settings().zwift_controllers;
        let openbike_on = self.session().settings().openbikecontrol;
        let real = self
            .launch
            .as_ref()
            .is_some_and(|launch| launch.mode == crate::launch::TrainerMode::Real);
        if zwift_on
            && real
            && self.controllers.is_none()
            && let Ok(mut link) = pp_controllers::spawn_ble_controllers()
        {
            link.connect_all();
            self.controllers = Some(link);
        }
        if real && openbike_on {
            self.openbike.start();
        }
        let mut zwift_dropped = false;
        let mut openbike_dropped = false;
        if (!zwift_on || !real)
            && let Some(mut link) = self.controllers.take()
        {
            link.disconnect();
            zwift_dropped = true;
        }
        if (!openbike_on || !real) && !self.openbike.is_idle() {
            openbike_dropped = self.openbike.stop();
        }
        if !real || (!zwift_on && !openbike_on) {
            self.clear_pad_holds();
        } else {
            if zwift_dropped {
                self.pads.clear_source(PadSource::Zwift);
            }
            if openbike_dropped {
                self.pads.clear_source(PadSource::OpenBike);
            }
        }
        let zwift_state = self.controllers.as_ref().map(|link| link.state());
        let openbike_state = self.openbike.state();
        self.pad_badge = combined_pad_badge(
            zwift_on,
            zwift_state.as_ref(),
            openbike_on,
            openbike_state.as_ref(),
            real,
        );
        let status = pad_status(
            zwift_on,
            zwift_state.as_ref(),
            openbike_on,
            openbike_state.as_ref(),
            real,
            self.openbike.battery_percent(),
        );
        if let Some(menu) = self.menu.as_mut() {
            menu.set_controller_status(status);
        }
    }

    fn note_device(&mut self, event: &Gd<InputEvent>) {
        if self.input_locked || event.is_echo() {
            return;
        }
        if event.clone().try_cast::<InputEventKey>().is_ok() {
            self.input_mode = pp_view::prompts::InputMode::Keyboard;
        } else if event.clone().try_cast::<InputEventJoypadButton>().is_ok() {
            self.input_mode = pp_view::prompts::InputMode::Gamepad;
        } else if let Ok(motion) = event.clone().try_cast::<InputEventJoypadMotion>()
            && motion.get_axis_value().abs() >= 0.5
        {
            self.input_mode = pp_view::prompts::InputMode::Gamepad;
        }
    }

    fn push_prompts(&mut self) {
        let play = self.session().play();
        let prompts = pp_view::prompts::ride_prompts(
            self.input_mode,
            play.powerup_held.is_some(),
            play.workout.is_some(),
        );
        if let Some(mut hud) = self.hud.clone() {
            hud.bind_mut().set_prompts(prompts);
        }
        let footer = pp_view::prompts::menu_footer(self.input_mode);
        if let Some(screens) = self.screens.as_mut() {
            screens.set_footer(&footer);
        }
        if let Some(menu) = self.menu.as_mut() {
            menu.set_footer(&footer);
        }
    }

    fn poll_pads(&mut self) {
        let mut toasts = Vec::new();
        if let Some(link) = self.controllers.as_mut() {
            let events = link.drain_events();
            if !self.input_locked
                && events
                    .iter()
                    .any(|event| matches!(event, pp_controllers::ControllerEvent::Pressed { .. }))
            {
                self.input_mode = pp_view::prompts::InputMode::Zwift;
            }
            let skip_shift = pp_view::controllers::batch_has_paddle(&events);
            let context = self.pad_context(skip_shift);
            toasts.extend(events.iter().filter_map(|event| {
                if let pp_controllers::ControllerEvent::Connected { name, .. } = event {
                    return Some(format!("{name} connected"));
                }
                if let pp_controllers::ControllerEvent::Disconnected { name, .. } = event {
                    return Some(format!("{name} disconnected"));
                }
                None
            }));
            for event in &events {
                if let pp_controllers::ControllerEvent::Released { button, .. } = event {
                    self.pads.release_zwift(*button);
                    continue;
                }
                let Some(action) = pp_view::controllers::map_event_with_context(event, &context)
                else {
                    continue;
                };
                self.apply_pad(action, PadSource::Zwift);
            }
        }
        let events = self.openbike.drain_events();
        if !self.input_locked
            && events
                .iter()
                .any(|event| matches!(event, pp_controllers::OpenBikeEvent::Press { .. }))
        {
            self.input_mode = pp_view::prompts::InputMode::OpenBike;
        }
        let context = self.pad_context(false);
        let mut index = 0;
        while index < events.len() {
            match &events[index] {
                pp_controllers::OpenBikeEvent::Connected { name, .. } => {
                    toasts.push(format!("{name} connected"));
                    index += 1;
                }
                pp_controllers::OpenBikeEvent::Disconnected { name, .. } => {
                    toasts.push(format!("{name} disconnected"));
                    self.pads.clear_source(PadSource::OpenBike);
                    index += 1;
                }
                pp_controllers::OpenBikeEvent::Release { button_id, .. } => {
                    self.pads.release_openbike(*button_id);
                    index += 1;
                }
                pp_controllers::OpenBikeEvent::Press { id, .. } => {
                    let device = id.clone();
                    let mut pairs = Vec::new();
                    while index < events.len() {
                        match &events[index] {
                            pp_controllers::OpenBikeEvent::Press {
                                id,
                                button_id,
                                state,
                            } if id == &device => {
                                pairs.push((*button_id, *state));
                                index += 1;
                            }
                            _ => break,
                        }
                    }
                    self.apply_openbike_press(&device, &pairs, &context);
                }
                _ => index += 1,
            }
        }
        for text in toasts {
            if let Some(screens) = self.screens.as_mut() {
                screens.toast(&text, 3.0);
            }
        }
    }

    fn pad_context(&self, skip_shift: bool) -> pp_view::controllers::PadContext {
        let riding = self.shell.screen() == Screen::Riding;
        let play = self.session().play();
        pp_view::controllers::PadContext {
            riding,
            menu_open: !riding,
            workout: play.workout.is_some(),
            powerup_held: play.powerup_held.is_some(),
            virtual_shifting: self.session().virtual_shifting_available(),
            sim_rider: matches!(
                self.session().status().source,
                pp_session::ActiveSource::Simulated
            ),
            skip_shift,
        }
    }

    fn apply_openbike_press(
        &mut self,
        device: &str,
        pairs: &[(u8, u8)],
        context: &pp_view::controllers::PadContext,
    ) {
        let press = pp_view::controllers::ObcPress::new(pairs);
        if let Some(amount) = press.brake_amount() {
            self.pads.set_brake_amount(PadSource::OpenBike, amount);
        }
        if pairs
            .iter()
            .any(|(id, state)| *id == pp_controllers::ID_BRAKE && *state == 0x01)
        {
            self.pads.set_brake(PadSource::OpenBike, true);
        }
        if context.riding && !context.menu_open {
            self.apply_openbike_steer(press.steer_angle());
            self.apply_openbike_look(press.look_around());
        }
        let Some(action) = press.map(context) else {
            return;
        };
        if action == pp_view::controllers::PadAction::Brake {
            return;
        }
        let shift = match action {
            pp_view::controllers::PadAction::ShiftUp if context.virtual_shifting => Some(1),
            pp_view::controllers::PadAction::ShiftDown if context.virtual_shifting => Some(-1),
            _ => None,
        };
        if let Some(delta) = shift {
            if self.shift_virtual_gear(delta) {
                self.openbike.send_haptic(
                    device,
                    pp_controllers::HapticCommand {
                        pattern: pp_controllers::HAPTIC_SHORT,
                        duration: 0,
                        intensity: 0,
                    },
                );
            }
            return;
        }
        if let pp_view::controllers::PadAction::GearSet(gear) = action {
            if self.set_virtual_gear(gear) {
                self.openbike.send_haptic(
                    device,
                    pp_controllers::HapticCommand {
                        pattern: pp_controllers::HAPTIC_SHORT,
                        duration: 0,
                        intensity: 0,
                    },
                );
            }
            return;
        }
        self.apply_pad(action, PadSource::OpenBike);
    }

    fn apply_openbike_steer(&mut self, angle: Option<pp_controllers::SteerAngle>) {
        let Some(angle) = angle else {
            return;
        };
        let dir = match angle {
            pp_controllers::SteerAngle::Unavailable | pp_controllers::SteerAngle::NoOp => 0,
            pp_controllers::SteerAngle::Degrees(degrees) => {
                match pp_view::controllers::steer_lane(degrees) {
                    Some(pp_view::controllers::PadAction::LaneLeft) => -1,
                    Some(pp_view::controllers::PadAction::LaneRight) => 1,
                    _ => 0,
                }
            }
        };
        if dir != 0 && dir != self.pads.steer_dir(PadSource::OpenBike) {
            if dir < 0 {
                self.apply_pad(
                    pp_view::controllers::PadAction::LaneLeft,
                    PadSource::OpenBike,
                );
            } else {
                self.apply_pad(
                    pp_view::controllers::PadAction::LaneRight,
                    PadSource::OpenBike,
                );
            }
        }
        self.pads.set_steer_dir(PadSource::OpenBike, dir);
    }

    fn apply_openbike_look(&mut self, look: Option<pp_controllers::LookAround>) {
        let Some(look) = look else {
            return;
        };
        match look {
            pp_controllers::LookAround::Released => self.pads.set_look(PadSource::OpenBike, 0.0),
            pp_controllers::LookAround::NoOp => {}
            pp_controllers::LookAround::Amount(amount) => {
                self.pads.set_look(PadSource::OpenBike, amount);
            }
        }
    }

    fn clear_pad_holds(&mut self) {
        self.pads.clear();
    }

    fn shift_virtual_gear(&mut self, delta: i8) -> bool {
        let Some(gear) = self.session_mut().shift_virtual_gear(delta) else {
            return false;
        };
        self.note_virtual_gear(gear);
        true
    }

    fn set_virtual_gear(&mut self, gear: u8) -> bool {
        let Some(gear) = self.session_mut().set_virtual_gear(gear) else {
            return false;
        };
        self.note_virtual_gear(gear);
        true
    }

    fn note_virtual_gear(&mut self, gear: u8) {
        if let Some(screens) = self.screens.as_mut() {
            screens.toast(&format!("Gear {gear} / 24"), 1.8);
        }
    }

    fn cycle_camera(&mut self) {
        self.camera_mode = self.camera_mode.next();
        if self.shell.screen() == Screen::Riding
            && let Some(screens) = self.screens.as_mut()
        {
            screens.toast(&format!("Camera: {}", self.camera_mode.label()), 1.8);
        }
        let last = self.last;
        let together = self.session().together();
        self.present(&last, 0.0, &together);
    }

    fn apply_pad(&mut self, action: pp_view::controllers::PadAction, source: PadSource) {
        use pp_view::controllers::PadAction;
        match action {
            PadAction::LaneLeft => {
                self.lane.nudge(false);
                self.lane_moved = true;
            }
            PadAction::LaneRight => {
                self.lane.nudge(true);
                self.lane_moved = true;
            }
            PadAction::ShiftUp => {
                if self.session().virtual_shifting_available() {
                    self.shift_virtual_gear(1);
                } else {
                    self.pads.set_up(source, true);
                }
            }
            PadAction::ShiftDown => {
                if self.session().virtual_shifting_available() {
                    self.shift_virtual_gear(-1);
                } else {
                    self.pads.set_down(source, true);
                }
            }
            PadAction::PowerUp => self.pads.set_up(source, true),
            PadAction::PowerDown => self.pads.set_down(source, true),
            PadAction::Brake => self.pads.set_brake(source, true),
            PadAction::Camera => self.cycle_camera(),
            PadAction::NextTrack => self.skip_track(),
            PadAction::Pause => self.on_menu_key(),
            PadAction::MenuUp => self.shell_command(Command::Up, true),
            PadAction::MenuDown => self.shell_command(Command::Down, true),
            PadAction::MenuLeft => self.shell_command(Command::Left, true),
            PadAction::MenuRight => self.shell_command(Command::Right, true),
            PadAction::Accept => self.shell_command(Command::Accept, true),
            PadAction::Back => self.on_menu_key(),
            PadAction::Activate => self.activate_powerup(),
            PadAction::SkipWorkout => self.session_mut().skip_workout_step(),
            PadAction::WorkoutEasier => self.nudge_workout(-5),
            PadAction::WorkoutHarder => self.nudge_workout(5),
            PadAction::GearSet(gear) => {
                self.set_virtual_gear(gear);
            }
            PadAction::Screenshot => self.save_segment_screenshot("openbike"),
            PadAction::ToggleHud => self.hud_hidden = !self.hud_hidden,
        }
    }

    fn show_events(&mut self) {
        let events = self.session_mut().drain_events();
        for event in events {
            self.note_sound_event(&event);
            let (text, seconds) = match event {
                pp_session::RideEvent::SettingsSaved => ("Settings saved".to_owned(), 3.0),
                pp_session::RideEvent::SettingsFileDamaged { .. } => (
                    "Settings file was damaged. Defaults are in use.".to_owned(),
                    6.0,
                ),
                pp_session::RideEvent::TrainerConnected { name } => {
                    (format!("{name} connected"), 3.0)
                }
                pp_session::RideEvent::TrainerLinkLost { name } => {
                    (format!("{name} disconnected. Reconnecting."), 6.0)
                }
                pp_session::RideEvent::TrainerReconnected { name } => {
                    (format!("{name} reconnected"), 3.0)
                }
                pp_session::RideEvent::ControlRefused { name } => {
                    (format!("{name} is read only"), 6.0)
                }
                pp_session::RideEvent::DashboardFailed { reason } => (reason, 6.0),
                pp_session::RideEvent::LapCompleted { lap, .. } => {
                    (format!("Lap {lap} complete"), 3.0)
                }
                pp_session::RideEvent::CourseSelected { name } => (format!("Course: {name}"), 3.0),
                pp_session::RideEvent::CourseUnavailable { detail } => (detail, 6.0),
                pp_session::RideEvent::HeartRateConnected { name } => {
                    (format!("{name} heart rate connected"), 3.0)
                }
                pp_session::RideEvent::HeartRateLost { name } => {
                    (format!("{name} heart rate lost"), 6.0)
                }
                pp_session::RideEvent::RideSaved { path } => {
                    let home = std::env::var_os("HOME").map(std::path::PathBuf::from);
                    self.ride_file = Some(pp_view::rides::saved_note(
                        &path,
                        home.as_deref(),
                        pp_view::rides::FOLDER_CHARS,
                    ));
                    if self.shell.screen() == Screen::Summary {
                        continue;
                    }
                    ("Ride saved".to_owned(), 4.0)
                }
                pp_session::RideEvent::RideNotSaved { reason } => {
                    self.ride_file = Some(pp_view::rides::unsaved_note(&reason));
                    if self.shell.screen() == Screen::Summary {
                        continue;
                    }
                    (reason, 6.0)
                }
                pp_session::RideEvent::SegmentEntered { name } => (name, 2.5),
                pp_session::RideEvent::SegmentFinished {
                    name,
                    time_s,
                    previous_best_s,
                    record,
                    capture,
                } => {
                    if capture {
                        self.save_segment_screenshot(&name);
                    }
                    let clock = pp_view::arcade::segment_clock(time_s);
                    let line = if record {
                        "New record".to_owned()
                    } else if let Some(best) = previous_best_s {
                        let (text, ahead) = pp_view::arcade::split_text(Some(best - time_s));
                        if ahead {
                            format!("{text}  ahead of your best")
                        } else {
                            format!("{text}  behind your best")
                        }
                    } else {
                        "First finish".to_owned()
                    };
                    if let Some(mut hud) = self.hud.clone() {
                        hud.bind_mut()
                            .show_finish(&format!("{name}  {clock}"), &line);
                    }
                    continue;
                }
                pp_session::RideEvent::FishCollected { .. } => continue,
                pp_session::RideEvent::FishMissed => continue,
                pp_session::RideEvent::PowerupAwarded { kind } => (
                    format!(
                        "{} ready",
                        pp_view::arcade::powerup_name(&format!("{kind:?}"))
                    ),
                    2.0,
                ),
                pp_session::RideEvent::PowerupActivated { kind } => (
                    format!("{} on", pp_view::arcade::powerup_name(&format!("{kind:?}"))),
                    1.5,
                ),
                pp_session::RideEvent::PowerupExpired { kind } => (
                    format!(
                        "{} ended",
                        pp_view::arcade::powerup_name(&format!("{kind:?}"))
                    ),
                    1.5,
                ),
                pp_session::RideEvent::BadgeEarned { name, .. } => (format!("Badge: {name}"), 4.0),
                pp_session::RideEvent::GhostBeaten { .. } => {
                    ("You beat your ghost".to_owned(), 4.0)
                }
                pp_session::RideEvent::WorkoutStepStarted { label, target_w } => {
                    let target = pp_view::extras::workout_target(target_w);
                    (format!("{label}  {target}"), 2.5)
                }
                pp_session::RideEvent::WorkoutStepEndingSoon { seconds } => {
                    (format!("{seconds} s left in this step"), 2.0)
                }
                pp_session::RideEvent::WorkoutCue { text } => (text, 3.0),
                pp_session::RideEvent::WorkoutFinished { ramp_test_ftp_w } => {
                    if let Some(watts) = ramp_test_ftp_w {
                        (format!("Estimated FTP  {watts} W"), 6.0)
                    } else {
                        ("Workout complete".to_owned(), 4.0)
                    }
                }
                pp_session::RideEvent::StravaConnected { athlete } => {
                    (format!("Strava  {athlete}"), 4.0)
                }
                pp_session::RideEvent::StravaConnectFailed { reason } => (reason, 6.0),
                pp_session::RideEvent::StravaUploadStarted => {
                    ("Uploading to Strava".to_owned(), 3.0)
                }
                pp_session::RideEvent::StravaUploaded { .. } => {
                    ("Uploaded to Strava".to_owned(), 4.0)
                }
                pp_session::RideEvent::StravaUploadFailed { reason, duplicate } => {
                    if duplicate {
                        ("Already on Strava".to_owned(), 4.0)
                    } else {
                        (reason, 6.0)
                    }
                }
                pp_session::RideEvent::RiderJoined { name } => {
                    (net_toast(&name, &NetNotice::Joined), 3.0)
                }
                pp_session::RideEvent::RiderLeft { name } => {
                    (net_toast(&name, &NetNotice::Left), 3.0)
                }
                pp_session::RideEvent::RiderLost { name } => {
                    (net_toast(&name, &NetNotice::Lost), 4.0)
                }
                pp_session::RideEvent::RideCountdown { .. } => {
                    let seconds = self
                        .session()
                        .together()
                        .start_in_s
                        .and_then(|remaining| together::countdown_seconds(remaining as f32))
                        .unwrap_or(10);
                    (net_toast("", &NetNotice::Countdown { seconds }), 4.0)
                }
                pp_session::RideEvent::RidingSolo => (net_toast("", &NetNotice::RidingSolo), 4.0),
                pp_session::RideEvent::RoomRefused { reason } => {
                    (net_toast("", &NetNotice::Refused(reason)), 6.0)
                }
                pp_session::RideEvent::HostLost => (net_toast("", &NetNotice::HostLost), 4.0),
                pp_session::RideEvent::RoomJoined => (net_toast("", &NetNotice::JoinedRide), 3.0),
                pp_session::RideEvent::RoomCourseInstalled { name: _ } => {
                    self.rebuild_world_for_room();
                    continue;
                }
                pp_session::RideEvent::LobbyFailed { reason } => (reason, 6.0),
                pp_session::RideEvent::RaceFinished { elapsed_ms } => {
                    (together::race_finished_toast(elapsed_ms), 4.0)
                }
                pp_session::RideEvent::RiderFinished { name } => {
                    (net_toast(&name, &NetNotice::Finished), 3.0)
                }
            };
            if let Some(screens) = self.screens.as_mut() {
                screens.toast(&text, seconds);
            }
        }
    }

    /// Segment-finish PNG of the current viewport. GPU readback and encoding stay off-thread.
    fn save_segment_screenshot(&mut self, segment: &str) {
        let Some(path) = self.session().screenshot_path(segment) else {
            return;
        };
        let Some(viewport) = self.base().get_viewport() else {
            return;
        };

        let rs = RenderingServer::singleton();
        if let Some(mut rd) = rs.get_rendering_device() {
            let vp_tex = rs.viewport_get_texture(viewport.get_viewport_rid());
            let rd_tex = rs.texture_get_rd_texture(vp_tex);
            if rd_tex.is_valid()
                && let Some(fmt) = rd.texture_get_format(rd_tex)
            {
                let width = fmt.get_width();
                let height = fmt.get_height();
                let copy_from = TextureUsageBits::CAN_COPY_FROM_BIT.ord();
                if width > 0 && height > 0 && (fmt.get_usage_bits().ord() & copy_from) != 0 {
                    let layout = match fmt.get_format() {
                        DataFormat::R8G8B8A8_UNORM | DataFormat::R8G8B8A8_SRGB => {
                            Some(ScreenshotLayout::Rgba8)
                        }
                        DataFormat::B8G8R8A8_UNORM | DataFormat::B8G8R8A8_SRGB => {
                            Some(ScreenshotLayout::Bgra8)
                        }
                        DataFormat::R8G8B8_UNORM | DataFormat::R8G8B8_SRGB => {
                            Some(ScreenshotLayout::Rgb8)
                        }
                        DataFormat::B8G8R8_UNORM | DataFormat::B8G8R8_SRGB => {
                            Some(ScreenshotLayout::Bgr8)
                        }
                        _ => None,
                    };
                    if let Some(layout) = layout {
                        let cb = Callable::from_object_method(&self.to_gd(), "on_screenshot_data");
                        if rd.texture_get_data_async(rd_tex, 0, &cb) == godot::global::Error::OK {
                            self.pending_screenshots.push_back(PendingScreenshot {
                                path,
                                width,
                                height,
                                layout,
                            });
                            return;
                        }
                    }
                }
            }
        }

        let Some(texture) = viewport.get_texture() else {
            return;
        };
        let Some(mut image) = texture.get_image() else {
            return;
        };
        if image.is_empty() || image.get_width() <= 0 || image.get_height() <= 0 {
            return;
        }
        let layout = match image.get_format() {
            ImageFormat::RGB8 => ScreenshotLayout::Rgb8,
            ImageFormat::RGBA8 => ScreenshotLayout::Rgba8,
            _ => {
                image.convert(ImageFormat::RGB8);
                ScreenshotLayout::Rgb8
            }
        };
        let width = image.get_width() as u32;
        let height = image.get_height() as u32;
        let raw = image.get_data().to_vec();
        spawn_png_write(path, width, height, layout, raw);
        if let Some(screens) = self.screens.as_mut() {
            screens.toast("Screenshot saved", 2.5);
        }
    }

    fn advance_play_through(&mut self) {
        let armed = self
            .launch
            .as_ref()
            .is_some_and(|launch| launch.play_through);
        if !armed {
            return;
        }
        self.play_step += 1;
        match self.play_step {
            8 => self.shell_command(Command::Accept, true),
            40 => {
                self.shell_command(Command::Back, true);
                self.shell_command(Command::Down, true);
                self.shell_command(Command::Down, true);
                self.shell_command(Command::Down, true);
                self.shell_command(Command::Down, true);
                self.shell_command(Command::Accept, true);
                self.shell_command(Command::Right, true);
                self.shell_command(Command::Accept, true);
            }
            70 => {
                self.shell_command(Command::Down, true);
                self.shell_command(Command::Accept, true);
            }
            90 => {
                for _ in 0..5 {
                    self.shell_command(Command::Down, true);
                }
                self.shell_command(Command::Accept, true);
                self.shell_command(Command::Right, true);
                self.shell_command(Command::Accept, true);
            }
            _ => {}
        }
    }

    fn poll_menu(&mut self, dt: f64) {
        let input = Input::singleton();
        let pressed = if input.is_action_just_pressed("menu_accept") {
            Some(Command::Accept)
        } else if input.is_action_just_pressed("menu_up") {
            Some(Command::Up)
        } else if input.is_action_just_pressed("menu_down") {
            Some(Command::Down)
        } else if input.is_action_just_pressed("menu_left") {
            Some(Command::Left)
        } else if input.is_action_just_pressed("menu_right") {
            Some(Command::Right)
        } else {
            None
        };
        if let Some(command) = pressed {
            self.menu_command(command, true);
        } else if let Some(command) = self.held_menu_step(dt) {
            self.menu_command(command, false);
        }
    }

    fn held_menu_step(&mut self, dt: f64) -> Option<Command> {
        let input = Input::singleton();
        let held = if input.is_action_pressed("menu_up") {
            Some(Command::Up)
        } else if input.is_action_pressed("menu_down") {
            Some(Command::Down)
        } else if input.is_action_pressed("menu_left") {
            Some(Command::Left)
        } else if input.is_action_pressed("menu_right") {
            Some(Command::Right)
        } else {
            None
        };
        let Some(command) = held else {
            self.menu_hold.poll(dt, false);
            return None;
        };
        self.menu_hold.poll(dt, true).then_some(command)
    }

    fn start_music(&mut self, skip_title: bool) {
        let mut music = MusicPlayer::new_alloc();
        music.set_name("Music");
        self.base_mut().add_child(&music);
        let scene = if skip_title {
            MusicScene::Ride
        } else {
            MusicScene::Title
        };
        self.music_scene = scene;
        let settings = self.session().settings().clone();
        let mute = self.launch.as_ref().is_some_and(|launch| launch.no_music);
        {
            let mut player = music.bind_mut();
            // Volume first, so a silent launch never reads a track.
            player.set_volume_percent(if mute { 0 } else { settings.music_volume });
            player.set_scene(scene);
            let report = player.set_user_folder(settings.music_folder.as_deref());
            self.music_report = report.summary();
            player.set_mood(self.course_mood());
        }
        self.music = Some(music);
        self.push_music_report();
    }

    fn apply_music_settings(&mut self) {
        let settings = self.session().settings().clone();
        let folder = settings.music_folder.clone();
        let volume = settings.music_volume;
        if let Some(music) = &mut self.music {
            let mut player = music.bind_mut();
            player.set_volume_percent(volume);
            let report = player.set_user_folder(folder.as_deref());
            self.music_report = report.summary();
        }
        self.push_music_report();
        self.apply_sound_settings();
    }

    fn push_music_report(&mut self) {
        let report = self.music_report.clone();
        if let Some(menu) = self.menu.as_mut() {
            menu.set_music_report(&report);
        }
    }

    fn sync_music(&mut self) {
        let screen = self.shell.screen();
        let duck = matches!(
            screen,
            Screen::Pause | Screen::ConfirmEnd | Screen::ConfirmRestart | Screen::Settings
        );
        if screen != Screen::Settings {
            let scene = match screen {
                Screen::Riding | Screen::Pause | Screen::ConfirmEnd | Screen::ConfirmRestart => {
                    MusicScene::Ride
                }
                // Title, course, rider and bike, summary, and the other menus.
                // Settings keeps whichever scene was already playing.
                _ => MusicScene::Title,
            };
            if scene != self.music_scene {
                self.music_scene = scene;
                if let Some(music) = &mut self.music {
                    music.bind_mut().set_scene(scene);
                }
            }
        }
        if let Some(music) = &mut self.music {
            music.bind_mut().set_ducked(duck);
        }
        self.sync_music_mood();
    }

    fn course_mood(&self) -> CourseMood {
        CourseMood::parse(self.session().active_mood_name()).unwrap_or_default()
    }

    fn sync_music_mood(&mut self) {
        let mood = self.course_mood();
        if let Some(music) = &mut self.music {
            music.bind_mut().set_mood(mood);
        }
    }

    fn skip_track(&mut self) {
        if let Some(music) = &mut self.music {
            music.bind_mut().next_track();
        }
        self.last_announced = None;
        self.announce_track();
    }

    fn announce_track(&mut self) {
        if self.launch.as_ref().is_some_and(|launch| launch.no_music) {
            return;
        }
        let title = self
            .music
            .as_ref()
            .and_then(|music| music.bind().now_playing());
        let Some(title) = title else {
            return;
        };
        if self.last_announced.as_deref() == Some(title.as_str()) {
            return;
        }
        self.last_announced = Some(title.clone());
        if let Some(screens) = self.screens.as_mut() {
            screens.toast(&format!("Now playing: {title}"), 3.0);
        }
    }

    fn attach_music_dialog(&mut self) {
        use godot::classes::file_dialog::{Access, FileMode};
        let mut dialog = godot::classes::FileDialog::new_alloc();
        dialog.set_name("MusicFolderDialog");
        dialog.set_file_mode(FileMode::OPEN_DIR);
        dialog.set_access(Access::FILESYSTEM);
        let server = godot::classes::DisplayServer::singleton();
        let headless = server.get_name() == "headless";
        dialog.set_use_native_dialog(!headless);
        dialog.set_title("Music folder");
        let callable = Callable::from_object_method(&self.to_gd(), "on_music_dir");
        dialog.connect(&StringName::from("dir_selected"), &callable);
        self.base_mut().add_child(&dialog);
        self.music_dialog = Some(dialog);
    }

    fn open_music_dialog(&mut self) {
        if self.music_dialog.is_none() {
            self.attach_music_dialog();
        }
        if let Some(dialog) = &mut self.music_dialog {
            dialog.set_size(Vector2i::new(720, 500));
            dialog.popup_centered();
        }
    }

    /// Stop the streams, free the player, then quit on a later frame.
    ///
    /// The audio server drops a playback on a later mix, not inside `free`.
    /// Quitting in the same call leaks the stream and the playback.
    fn request_quit(&mut self) {
        if self.quit_at_ms > 0 {
            return;
        }
        if let Some(job) = self.course_load.take() {
            job.cancel_and_cleanup();
        }
        self.release_music();
        self.quit_at_ms = Time::singleton().get_ticks_msec().saturating_add(400);
    }

    fn release_music(&mut self) {
        if let Some(music) = self.music.take()
            && music.is_instance_valid()
        {
            music.free();
        }
    }

    fn restore_power_hint(&mut self) {
        if let Some(hud) = self.hud.as_mut() {
            hud.bind_mut().restore_power_hint();
        }
    }

    fn start_sound(&mut self) {
        let mut sound = crate::sound::SoundPlayer::new_alloc();
        sound.set_name("Sound");
        self.base_mut().add_child(&sound);
        let settings = self.session().settings().clone();
        let capture = self
            .launch
            .as_ref()
            .and_then(|launch| launch.sound_capture.clone());
        let mute = capture.is_none() && self.launch.as_ref().is_some_and(|launch| launch.no_sound);
        {
            let mut player = sound.bind_mut();
            player.set_volumes(
                if mute { 0 } else { settings.ambient_volume },
                if mute { 0 } else { settings.effects_volume },
            );
            if let Some(path) = capture.as_ref() {
                player.arm_capture(&path.to_string_lossy());
            }
        }
        self.sound = Some(sound);
    }

    fn apply_sound_settings(&mut self) {
        if self
            .launch
            .as_ref()
            .is_some_and(|launch| launch.sound_capture.is_some())
        {
            return;
        }
        let settings = self.session().settings().clone();
        if let Some(sound) = self.sound.as_mut() {
            sound
                .bind_mut()
                .set_volumes(settings.ambient_volume, settings.effects_volume);
        }
    }

    fn sync_sound(&mut self, dt: f64) {
        let input = self.ride_sound_input();
        let cast = self.session.as_ref().filter(|_| self.tv_cast.is_active());
        let quit = self
            .sound
            .as_mut()
            .is_some_and(|sound| sound.bind_mut().sync(input, dt as f32, cast));
        if let Some(watts) = self
            .sound
            .as_ref()
            .and_then(|sound| sound.bind().demo_power_w())
        {
            let watts = watts.clamp(0.0, 1500.0).round() as u16;
            self.session_mut().set_sim_power(watts);
            self.keys.set_target_power(f32::from(watts));
        }
        if quit {
            self.request_quit();
        }
    }

    fn ride_sound_input(&self) -> pp_view::sound::RideInput {
        let telemetry = self.session().telemetry();
        let settings = self.session().settings();
        let screen = self.shell.screen();
        let course = self.session().course();
        let rider_pos = course.map(|course| course.position_at(telemetry.distance_m));
        let water_proximity = course
            .map(|course| {
                let rider = course.position_at(telemetry.distance_m);
                let mut crossing_m = f32::INFINITY;
                for crossing in course.crossings() {
                    let mid_m = course.crossing_travel_start(crossing) + crossing.length_m * 0.5;
                    let mid = course.position_at(mid_m);
                    let dx = rider[0] - mid[0];
                    let dz = rider[2] - mid[2];
                    crossing_m = crossing_m.min((dx * dx + dz * dz).sqrt());
                }
                let river_edge_m = self
                    .scene_field
                    .as_ref()
                    .or_else(|| {
                        self.closed_world
                            .as_ref()
                            .map(world::stream::ClosedWorld::terrain_field)
                    })
                    .or_else(|| {
                        self.endless_world
                            .as_ref()
                            .map(world::stream::EndlessWorld::terrain_field)
                    })
                    .and_then(|field| {
                        field
                            .river_edge_distance_m(rider[0], rider[2])
                            .map(|d| d.max(0.0))
                    });
                if !crossing_m.is_finite() && river_edge_m.is_none() {
                    return 0.0;
                }
                pp_view::sound::stream_water_proximity(crossing_m, river_edge_m)
            })
            .unwrap_or(0.0);
        let crowd_proximity = rider_pos
            .map(|rider| self.nearest_crowd_distance_m(rider[0], rider[2]))
            .map(pp_view::sound::crowd_proximity)
            .unwrap_or(0.0);
        pp_view::sound::RideInput {
            speed_mps: telemetry.speed_mps,
            cadence_rpm: telemetry.cadence_rpm,
            power_w: telemetry.power_w,
            zone: pp_session::power_zone(telemetry.power_w, settings.ftp_w).index,
            heart_bpm: telemetry.heart_rate_bpm,
            grade_pct: telemetry.grade_pct,
            elevation_m: telemetry.elevation_m,
            theme: pp_view::sound::ambience_for_theme(&self.active_theme),
            wind_loop_id: self.active_theme.audio.wind_loop.clone(),
            extra_loop_id: self.active_theme.audio.extra_loop.clone(),
            riding: matches!(
                screen,
                Screen::Riding | Screen::Pause | Screen::ConfirmEnd | Screen::ConfirmRestart
            ),
            paused: matches!(
                screen,
                Screen::Pause | Screen::ConfirmEnd | Screen::ConfirmRestart | Screen::Settings
            ),
            breathing: settings.rider_breathing,
            water_proximity,
            crowd_proximity,
        }
    }

    fn nearest_crowd_distance_m(&self, rider_x: f32, rider_z: f32) -> f32 {
        let mut nearest_m = f32::INFINITY;
        if let Some(crowds) = self.base().try_get_node_as::<Node3D>("World/Crowds") {
            let children = crowds.get_children();
            for child in children.iter_shared() {
                let Ok(node) = child.try_cast::<Node3D>() else {
                    continue;
                };
                let pos = node.get_global_position();
                let dx = rider_x - pos.x;
                let dz = rider_z - pos.z;
                nearest_m = nearest_m.min((dx * dx + dz * dz).sqrt());
            }
        }
        if let Some(banners) = self.base().try_get_node_as::<Node3D>("Banners") {
            let children = banners.get_children();
            for child in children.iter_shared() {
                let Ok(node) = child.try_cast::<Node3D>() else {
                    continue;
                };
                let name = node.get_name().to_string();
                if !name.starts_with("Finish")
                    && node
                        .try_get_node_as::<godot::classes::Node>("NameFront")
                        .is_some()
                {
                    continue;
                }
                let pos = node.get_global_position();
                let dx = rider_x - pos.x;
                let dz = rider_z - pos.z;
                nearest_m = nearest_m.min((dx * dx + dz * dz).sqrt());
            }
        }
        nearest_m
    }

    fn note_sound_event(&mut self, event: &pp_session::RideEvent) {
        use pp_session::RideEvent;
        use pp_view::sound::SoundEvent;
        let sound = match event {
            RideEvent::FishCollected { golden, combo } => SoundEvent::Fish {
                golden: *golden,
                combo: *combo,
            },
            RideEvent::FishMissed => SoundEvent::ComboBroken,
            RideEvent::PowerupAwarded { .. } => SoundEvent::PowerupAwarded,
            RideEvent::PowerupActivated { .. } => SoundEvent::PowerupActivated,
            RideEvent::PowerupExpired { .. } => SoundEvent::PowerupExpired,
            RideEvent::SegmentEntered { .. } => SoundEvent::SegmentEntered,
            RideEvent::SegmentFinished { record, .. } => {
                SoundEvent::SegmentFinished { record: *record }
            }
            RideEvent::GhostBeaten { .. } => SoundEvent::GhostBeaten,
            RideEvent::BadgeEarned { .. } => SoundEvent::BadgeEarned,
            RideEvent::LapCompleted { .. } => SoundEvent::LapCompleted,
            RideEvent::RideSaved { .. } => SoundEvent::RideSaved,
            _ => return,
        };
        self.push_sound(sound);
    }

    fn note_ui(&mut self, command: Command, fresh: bool) {
        use pp_view::sound::SoundEvent;
        let event = match command {
            Command::Up | Command::Down | Command::Left | Command::Right if fresh => {
                SoundEvent::MenuMove
            }
            Command::Accept => SoundEvent::MenuSelect,
            Command::Back => SoundEvent::MenuBack,
            _ => return,
        };
        self.push_sound(event);
    }

    fn push_sound(&mut self, event: pp_view::sound::SoundEvent) {
        if let Some(sound) = self.sound.as_mut() {
            sound.bind_mut().push_event(event);
        }
    }

    fn stop_pointer_click(&mut self) {
        if let Some(mut viewport) = self.base().get_viewport() {
            if let Some(mut hovered) = viewport.gui_get_hovered_control() {
                hovered.accept_event();
            } else {
                viewport.set_input_as_handled();
            }
        }
    }

    fn menu_command(&mut self, command: Command, fresh: bool) {
        self.note_ui(command, fresh);
        let path = self.settings_path().clone();
        let Some(mut menu) = self.menu.take() else {
            return;
        };
        let effect = menu.handle(command, self.session_mut(), &path);
        self.menu = Some(menu);
        if effect == Effect::Quit {
            self.request_quit();
        }
        if effect == Effect::Restarted {
            let telemetry = self.session().telemetry();
            let together = self.session().together();
            self.present(&telemetry, 0.0, &together);
        }
        if effect == Effect::ChooseMusicFolder {
            self.open_music_dialog();
        }
        if effect == Effect::OpenRides {
            self.open_rides_folder();
        }
        self.apply_music_settings();
    }

    fn activate_powerup(&mut self) {
        if self.shell.screen() != Screen::Riding {
            return;
        }
        self.session_mut().activate_powerup();
    }

    fn open_rides_folder(&mut self) {
        let dir = self.session().rides_dir();
        if let Err(err) = std::fs::create_dir_all(&dir) {
            godot_error!("Penguin Pass: could not create the rides folder: {err}");
            return;
        }
        let path = dir.display().to_string();
        let error = godot::classes::Os::singleton().shell_open(&GString::from(path.as_str()));
        if error != godot::global::Error::OK {
            godot_error!("Penguin Pass: could not open the rides folder");
        }
    }

    fn save_settings(&mut self) {
        let path = self.settings_path().clone();
        if let Err(err) = self.session().settings().save(&path) {
            godot_error!("Penguin Pass: could not save settings: {err}");
        }
    }

    fn hud_mut(&mut self, read: impl FnOnce(&mut Hud) -> GString) -> GString {
        match self.hud.as_mut() {
            Some(hud) => read(&mut hud.bind_mut()),
            None => GString::new(),
        }
    }

    fn net_caps(&self) -> pp_view::together::NetCaps {
        let status = self.session().together();
        pp_view::together::NetCaps {
            steam: status.caps.steam,
            direct: status.caps.direct,
        }
    }

    fn open_together(&mut self) {
        let caps = self.net_caps();
        self.together = Some(Together::new(caps));
        self.together_page = Page::Hub;
        self.find_refresh_s = 0.0;
        self.last_together_feed = None;
        self.together_feed_s = 0.0;
        self.feed_together();
        self.together_view_dirty = true;
        let together = self.session().together();
        self.refresh_screens(&together);
    }

    fn close_together(&mut self) {
        self.together = None;
        self.last_together_feed = None;
        self.together_feed_s = 0.0;
        self.together_view_dirty = false;
        if let Some(screens) = self.screens.as_mut() {
            screens.end_together();
        }
        let together = self.session().together();
        self.refresh_screens(&together);
    }

    fn together_kits(&self) -> Vec<pp_view::menu::RiderOption> {
        crate::menu::kit_options(self.session())
    }

    fn feed_together(&mut self) {
        let kits = self.together_kits();
        let kit = self.session().settings().kit.clone();
        let feed = feed_from_status(&self.session().together(), &kits, &kit);
        if let Some(together) = self.together.as_mut() {
            together.set_friends(feed.friends);
            together.set_rides(feed.rides);
            if let Some(model) = feed.lobby {
                together.set_lobby(model);
            }
        }
    }

    fn sync_together(&mut self, dt: f64, status: &TogetherStatus) {
        if self.together.is_some() {
            let changed = self.last_together_feed.as_ref() != Some(status);
            self.together_feed_s += dt;
            let periodic = self.together_feed_s >= 0.5;
            if changed || periodic {
                if periodic {
                    self.together_feed_s = 0.0;
                }
                self.last_together_feed = Some(status.clone());
                self.feed_together();
                self.together_view_dirty = true;
            }
            let page = self.together.as_ref().map_or(Page::Hub, Together::page);
            if page == Page::Find {
                if self.together_page != Page::Find {
                    self.session_mut().together_refresh_list();
                    self.find_refresh_s = 0.0;
                }
                self.find_refresh_s += dt;
                if self.find_refresh_s >= 2.0 {
                    self.find_refresh_s = 0.0;
                    self.session_mut().together_refresh_list();
                }
            }
            if page == Page::Find && self.together_page != Page::Find {
                self.session_mut().together_refresh_list();
            }
            self.together_page = page;
        }
    }

    fn poll_together(&mut self, dt: f64) {
        let input = Input::singleton();
        let fresh = if input.is_action_just_pressed("menu_accept") {
            Some(Command::Accept)
        } else if input.is_action_just_pressed("menu_up") {
            Some(Command::Up)
        } else if input.is_action_just_pressed("menu_down") {
            Some(Command::Down)
        } else if input.is_action_just_pressed("menu_left") {
            Some(Command::Left)
        } else if input.is_action_just_pressed("menu_right") {
            Some(Command::Right)
        } else {
            None
        };
        if let Some(command) = fresh {
            self.together_command(command, true);
            return;
        }
        if let Some(command) = self.held_menu_step(dt) {
            self.together_command(command, false);
        }
    }

    fn together_command(&mut self, command: Command, fresh: bool) {
        let Some(mut together) = self.together.take() else {
            return;
        };
        let before = together.page();
        self.note_ui(command, fresh);
        let effect = together.handle(command);
        self.together = Some(together);
        if before == Page::Find && effect == TogetherEffect::None && command == Command::Accept {
            let page = self.together.as_ref().map_or(Page::Hub, Together::page);
            if page == Page::Find {
                self.session_mut().together_refresh_list();
            }
        }
        self.apply_together_effect(effect);
        self.feed_together();
        let together = self.session().together();
        self.last_together_feed = Some(together.clone());
        self.together_view_dirty = true;
        self.refresh_screens(&together);
    }

    fn apply_together_effect(&mut self, effect: TogetherEffect) {
        match effect {
            TogetherEffect::None => {}
            TogetherEffect::Close => self.close_together(),
            TogetherEffect::Host => {
                let caps = self.net_caps();
                let visibility = if caps.steam {
                    NetVisibility::Friends
                } else {
                    NetVisibility::Open
                };
                self.session_mut().together_host(visibility);
            }
            TogetherEffect::RideNow => self.net_ride_now(),
            TogetherEffect::JoinFriend(index) => {
                let status = self.session().together();
                if let Some(friend) = status.friends.get(index) {
                    self.session_mut()
                        .together_join(JoinTarget::Friend(friend.id));
                }
            }
            TogetherEffect::JoinListed(index) => {
                let status = self.session().together();
                if let Some(row) = status.ride_list.get(index) {
                    self.session_mut()
                        .together_join(JoinTarget::Lobby(row.lobby));
                }
            }
            TogetherEffect::JoinAddress(address) => {
                self.session_mut()
                    .together_join(JoinTarget::Address(address));
            }
            TogetherEffect::Start => self.session_mut().start_together(),
            TogetherEffect::Invite => {
                let status = self.session().together();
                if let Some(friend) = status.friends.first() {
                    self.session_mut().together_invite(friend.id);
                }
            }
            TogetherEffect::Leave => {
                self.session_mut().together_leave();
                self.close_together();
            }
            TogetherEffect::SetMode(mode) => {
                self.patch_lobby_rules(|model| {
                    model.mode = mode;
                });
            }
            TogetherEffect::SetVisibility(visibility) => {
                self.session_mut()
                    .together_set_visibility(session_visibility(visibility));
            }
            TogetherEffect::SetLaps(laps) => {
                self.patch_lobby_rules(|model| model.laps = laps);
            }
            TogetherEffect::SetBots(bots) => {
                self.patch_lobby_rules(|model| model.bots = bots);
            }
            TogetherEffect::SetFish(fish) => {
                self.patch_lobby_rules(|model| model.fish = fish);
            }
            TogetherEffect::SetPowerups(on) => {
                self.patch_lobby_rules(|model| model.powerups = on);
            }
            TogetherEffect::SetTrainersOnly(on) => {
                self.patch_lobby_rules(|model| model.trainers_only = on);
            }
            TogetherEffect::RemoveRider(index) => {
                let status = self.session().together();
                if let Some(rider) = status.riders.get(index)
                    && let Err(reason) = self.session_mut().together_kick(rider.rider_id)
                {
                    self.net_toast_err(&reason);
                }
            }
            TogetherEffect::SetJersey(id) => {
                let mut settings = self.session().settings().clone();
                settings.kit = id;
                self.session_mut().apply_settings(settings);
                self.sync_rider_preset();
                self.save_settings();
            }
        }
    }

    fn patch_lobby_rules(&mut self, edit: impl FnOnce(&mut pp_view::together::LobbyModel)) {
        let base = self.session().together().rules;
        let kits = self.together_kits();
        let kit = self.session().settings().kit.clone();
        let Some(mut model) = feed_from_status(&self.session().together(), &kits, &kit).lobby
        else {
            return;
        };
        edit(&mut model);
        let rules = rules_from_lobby(&model, &base);
        if let Err(reason) = self.session_mut().together_set_rules(rules) {
            self.net_toast_err(&reason);
        }
    }

    fn net_ride_now(&mut self) {
        let status = self.session().together();
        if let Some(row) = status.ride_list.first() {
            self.session_mut()
                .together_join(JoinTarget::Lobby(row.lobby));
            return;
        }
        self.session_mut().together_host(NetVisibility::Open);
    }

    fn net_toast_err(&mut self, reason: &str) {
        if let Some(screens) = self.screens.as_mut() {
            screens.toast(reason, 6.0);
        }
    }

    fn apply_net_boot(&mut self) {
        if self.net_boot_applied {
            return;
        }
        let Some(launch) = self.launch.clone() else {
            return;
        };
        if launch.launch_error.is_some() {
            self.net_boot_applied = true;
            return;
        }
        if launch.net_fake_riders.is_some()
            || launch.net_host_port.is_some()
            || launch.net_join.is_some()
            || launch.net_steam_lobby.is_some()
        {
            self.net_boot_applied = true;
        }
        if let Some(count) = launch.net_fake_riders {
            self.session_mut().host_fake_riders(count);
            self.open_together();
        }
        if launch.net_host_port.is_some() {
            self.session_mut().together_host(NetVisibility::Open);
            self.open_together();
        }
        if let Some(address) = launch.net_join {
            self.session_mut()
                .together_join(JoinTarget::Address(address));
            self.open_together();
        }
        if let Some(lobby) = launch.net_steam_lobby {
            self.session_mut().together_join(JoinTarget::Lobby(lobby));
            self.open_together();
        }
    }

    fn try_net_autostart(&mut self) {
        let Some(launch) = self.launch.as_ref() else {
            return;
        };
        if !launch.net_autostart {
            return;
        }
        let status = self.session().together();
        if status.ride_state != RideState::Gathering || !status.room_open {
            return;
        }
        if !status.hosting {
            return;
        }
        let ready = status.riders.len() > 1 || launch.net_fake_riders.is_some();
        if ready {
            self.session_mut().start_together();
        }
    }

    fn update_shared_countdown(&mut self, status: &TogetherStatus) {
        let text = status
            .start_in_s
            .and_then(|seconds| start_line_text(seconds as f32));
        if let Some(screens) = self.screens.as_mut() {
            screens.set_countdown_center(text.as_deref());
        }
        if status.ride_state == RideState::Riding {
            if self.together.is_some() {
                self.close_together();
            }
            if self.course_load.is_some() {
                self.flush_course_load_sync();
            }
            if self.shell.screen() == Screen::Title {
                self.shell.enter_ride_screen();
                self.keys.set_target_power(150.0);
                self.session_mut().set_sim_power(150);
                self.restore_power_hint();
            }
        }
    }

    fn rebuild_world_for_room(&mut self) {
        if let Some(job) = self.course_load.take() {
            job.cancel_and_cleanup();
        }
        self.course_load_gen = self.course_load_gen.wrapping_add(1);
        self.start_when_ready = false;
        let Some(course) = self.session().course().cloned() else {
            return;
        };
        let theme_stem = self.session().active_theme_name().to_owned();
        let (theme, fallback) = crate::theme::load_named(&theme_stem);
        self.ensure_catalog_loaded();
        let catalog = self.catalog.as_ref().expect("catalog");
        let textured = catalog.has_ground_textures(&theme);
        let label = self.session().active_course_label_with_direction();
        let load_gen = self.course_load_gen;
        self.course_load = Some(world::loader::CourseLoadJob::start_room(
            load_gen,
            label,
            theme.name.clone(),
            theme,
            fallback,
            textured,
            Arc::new(course),
            self.session().settings().view_distance_m,
        ));
        self.paint_course_loading_banner(CourseLoadStage::Terrain, 0);
        self.shell
            .show_course_reversed(self.session().course_reversed());
        let together = self.session().together();
        self.refresh_screens(&together);
    }

    fn maybe_print_net_line(&mut self, status: &TogetherStatus) {
        if !self.net_script_active {
            return;
        }
        let bot_ids: Vec<u32> = self
            .session()
            .play()
            .bots
            .iter()
            .map(|bot| bot.id)
            .collect();
        let peer_nearby = together::peers_drawn(&bot_ids) > 0;
        let mut snapshot = net_trace_snapshot(status, &bot_ids, peer_nearby);
        if let Some(launch) = self.launch.as_ref() {
            if launch.net_host_port.is_some() || launch.net_fake_riders.is_some() {
                snapshot.role = together::NetRole::Host;
            } else if launch.net_join.is_some() {
                snapshot.role = together::NetRole::Guest;
            }
        }
        let changed = self
            .last_net_trace
            .as_ref()
            .is_none_or(|last| last != &snapshot);
        if !changed {
            return;
        }
        self.last_net_trace = Some(snapshot.clone());
        godot_print!("{}", net_status_line(&snapshot));
    }
    fn note_summary_results(&mut self, status: &TogetherStatus) {
        if status.results.is_empty() {
            return;
        }
        let lines = together::ordered_result_lines(&together::race_entries(&status.results));
        if lines != self.last_summary_results {
            self.last_summary_results = lines.clone();
            self.shell.set_summary_results(lines);
        }
    }

    fn refresh_net_rider_rows(&mut self) {
        let telemetry = self.session().telemetry();
        let lap_m = self.session().path().length_m().unwrap_or(0.0);
        let peers: Vec<together::PeerSample> = self
            .session()
            .room_peers()
            .iter()
            .map(|peer| together::PeerSample {
                name: peer.name.clone(),
                distance_m: peer.distance_m,
                stale: peer.stale,
            })
            .collect();
        let gaps = together::roster_gap_lines(telemetry.distance_m, lap_m, &peers);
        let rows = together::pause_roster_rows(&gaps)
            .into_iter()
            .map(|row| pp_view::shell::ShellRow {
                label: row.label,
                detail: row.detail,
                header: false,
            })
            .collect();
        self.shell.set_net_riders(rows);
    }
}

fn human_bot_metas(session: &Session) -> Vec<crate::bots::BotHumanMeta> {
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

enum RiderBikeField {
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

fn named_option<'a>(options: &'a [pp_view::menu::RiderOption], id: &'a str) -> &'a str {
    options
        .iter()
        .find(|option| option.id == id)
        .map(|option| option.name.as_str())
        .unwrap_or(id)
}

fn step_named(current: &str, options: &[pp_view::menu::RiderOption], increase: bool) -> String {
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

fn menu_snapshot(session: &Session) -> pp_view::menu::Snapshot {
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
        heart_line: String::new(),
        riders: rider_options(),
        kits: crate::menu::kit_options(session),
        bikes: crate::menu::bike_options(),
        strava: crate::menu::strava_row(&session.strava_state()),
        cast: session.tv_cast_status(),
        in_group: net.room_open && net.ride_state != RideState::Finished,
        steam_invites: net.caps.steam && net.room_open,
    }
}

fn summary_figures(totals: &pp_session::RideSummary) -> Vec<(String, String)> {
    let speed = if totals.elapsed_s > 0.5 {
        format!("{:.1}", totals.distance_m / totals.elapsed_s * 3.6)
    } else {
        "—".to_owned()
    };
    let lap_times: Vec<(u32, f64)> = totals
        .laps
        .iter()
        .map(|lap| (lap.lap, lap.time_s))
        .collect();
    let mut figures = vec![
        (
            "Time".to_owned(),
            pp_view::format::format_clock(totals.elapsed_s),
        ),
        (
            "Distance".to_owned(),
            format!("{:.2} km", totals.distance_m / 1000.0),
        ),
        ("Climbing".to_owned(), format!("{:.0} m", totals.ascent_m)),
        (
            "Average power".to_owned(),
            format!("{:.0} W", totals.average_power_w),
        ),
        (
            "Best power".to_owned(),
            format!("{:.0} W", totals.max_power_w),
        ),
        ("Average speed".to_owned(), format!("{speed} km/h")),
        (
            "Laps".to_owned(),
            pp_view::format::format_summary_laps(&lap_times),
        ),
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
                format!("{:.0} W", watts.round()),
            ));
        }
    }
    if let Some(row) = pp_view::shell::summary_rows(totals)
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

fn workout_plans(settings: &std::path::Path) -> Vec<pp_workout::Workout> {
    let mut workouts = pp_workout::Library::builtin().workouts;
    if let Some(dir) = settings.parent()
        && let Ok(extra) = pp_workout::Library::load_dir(dir.join("workouts"))
    {
        workouts.extend(extra.workouts);
    }
    workouts
}

fn workout_detail(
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

fn theme_display_label(theme: &str) -> String {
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
fn mirrored_profile(profile: &[(f32, f32)]) -> Vec<(f32, f32)> {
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

fn profile_elevation(profile: &[(f32, f32)], distance: f32) -> f32 {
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

fn sample_bars(profile: &[pp_session::WorkoutBar]) -> Vec<f32> {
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

fn progress_page(profile: &pp_session::ProfileView) -> crate::screens::ProgressPage {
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

fn ride_chrome(play: &pp_session::PlayView, powerups: bool) -> crate::hud::RideChrome {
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

fn place_ghost(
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
    // the left edge, so the ghost steps inboard. Slot 8 is the gravel
    // shoulder and stays clear for the player.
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

fn parse_time(id: &str) -> pp_atmosphere::TimeOfDay {
    match id {
        "day" => pp_atmosphere::TimeOfDay::Day,
        "dawn" => pp_atmosphere::TimeOfDay::Dawn,
        "sunset" => pp_atmosphere::TimeOfDay::Sunset,
        "night" => pp_atmosphere::TimeOfDay::Night,
        _ => pp_atmosphere::TimeOfDay::Auto,
    }
}

fn parse_weather(id: &str) -> pp_atmosphere::Weather {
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

fn power_code(kind: pp_session::PowerupKind) -> u8 {
    match kind {
        pp_session::PowerupKind::Feather => 1,
        pp_session::PowerupKind::Aero => 2,
        pp_session::PowerupKind::Burst => 3,
    }
}

fn pad_badge(on: bool, state: Option<&pp_controllers::LinkState>) -> crate::hud::PadBadge {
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

fn combined_pad_badge(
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

fn link_word(state: &pp_controllers::LinkState) -> String {
    match state {
        pp_controllers::LinkState::Connected(1) => "1 connected".to_owned(),
        pp_controllers::LinkState::Connected(count) => format!("{count} connected"),
        pp_controllers::LinkState::Unavailable | pp_controllers::LinkState::Failed(_) => {
            "unavailable".to_owned()
        }
        _ => "scanning".to_owned(),
    }
}

fn pad_status(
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

fn combine_link_state(
    left: Option<&pp_controllers::LinkState>,
    right: Option<&pp_controllers::LinkState>,
) -> Option<pp_controllers::LinkState> {
    match (left, right) {
        (None, None) => None,
        (Some(state), None) | (None, Some(state)) => Some(state.clone()),
        (Some(left), Some(right)) => Some(merge_link_state(left, right)),
    }
}

fn merge_link_state(
    left: &pp_controllers::LinkState,
    right: &pp_controllers::LinkState,
) -> pp_controllers::LinkState {
    let count = connected_count(left) + connected_count(right);
    if count > 0 {
        return pp_controllers::LinkState::Connected(count);
    }
    if link_live(left) || link_live(right) {
        return pp_controllers::LinkState::Scanning;
    }
    if matches!(left, pp_controllers::LinkState::Unavailable)
        || matches!(right, pp_controllers::LinkState::Unavailable)
    {
        return pp_controllers::LinkState::Unavailable;
    }
    match (left, right) {
        (pp_controllers::LinkState::Failed(reason), _)
        | (_, pp_controllers::LinkState::Failed(reason)) => {
            pp_controllers::LinkState::Failed(reason.clone())
        }
        _ => pp_controllers::LinkState::Unavailable,
    }
}

fn connected_count(state: &pp_controllers::LinkState) -> usize {
    match state {
        pp_controllers::LinkState::Connected(count) => *count,
        _ => 0,
    }
}

fn link_live(state: &pp_controllers::LinkState) -> bool {
    matches!(
        state,
        pp_controllers::LinkState::Idle
            | pp_controllers::LinkState::Scanning
            | pp_controllers::LinkState::Connecting
    )
}

fn preview_fish(distance_m: f64) -> Vec<crate::fish::FishSpot> {
    (0..3u8)
        .map(|slot| crate::fish::FishSpot {
            index: u32::from(slot),
            distance_m: distance_m + 18.0 + f64::from(slot) * 14.0,
            slot,
            golden: slot == 2,
        })
        .collect()
}

fn lane_spec_for_course(course: &Course) -> pp_view::lane::LaneSpec {
    if course.is_trail() {
        pp_view::lane::LaneSpec::trail()
    } else {
        pp_view::lane::LaneSpec::right_lane(
            crate::road::ASPHALT_WIDTH_M * 0.5,
            crate::road::CENTER_LINE_HALF_M,
            crate::road::EDGE_LINE_M,
        )
    }
}

/// Flat heading for trail chase cameras: world up, no roll or grade pitch.
fn flat_heading_xz(tangent: [f32; 3]) -> (f32, f32) {
    let len = (tangent[0] * tangent[0] + tangent[2] * tangent[2]).sqrt();
    if len < 1.0e-8 {
        (0.0, -1.0)
    } else {
        (tangent[0] / len, tangent[2] / len)
    }
}

fn signed_flat_turn(from_x: f32, from_z: f32, to_x: f32, to_z: f32) -> f32 {
    let cross = from_x * to_z - from_z * to_x;
    let dot = from_x * to_x + from_z * to_z;
    cross.atan2(dot)
}

struct ChaseContextArgs<'a> {
    path: &'a dyn PathSample,
    course: &'a Course,
    endless: bool,
    telemetry: &'a Telemetry,
    dt: f64,
    distance: f64,
    heading_x: f32,
    heading_z: f32,
    scenic_spots: &'a [ScenicSpot],
}

fn gallery_chase_up_cap(course: &Course, distance_m: f64) -> Option<f32> {
    let near_gallery = |d: f64| course.gallery_at(d).is_some();
    if near_gallery(distance_m)
        || near_gallery(distance_m - 12.0)
        || near_gallery(distance_m + 12.0)
    {
        return Some(3.85);
    }
    const CROSSING_HEADROOM_LEAD_M: f64 = 8.0;
    for crossing in course.crossings() {
        if !matches!(
            crossing.style,
            CrossingStyle::CoveredWood | CrossingStyle::IronTruss
        ) {
            continue;
        }
        let start = course.crossing_travel_start(crossing);
        let end = start + crossing.length_m;
        if distance_m >= start - CROSSING_HEADROOM_LEAD_M
            && distance_m <= end + CROSSING_HEADROOM_LEAD_M
        {
            return Some(3.85);
        }
    }
    None
}

fn build_chase_context(args: ChaseContextArgs<'_>) -> ChaseContext {
    let (ahead_x, ahead_z) = flat_heading_xz(args.path.tangent_at(args.distance + 28.0));
    let look_ahead_turn_rad = signed_flat_turn(args.heading_x, args.heading_z, ahead_x, ahead_z);
    let pos_now = args.path.position_at(args.distance);
    let pos_ahead = args.path.position_at(args.distance + 35.0);
    let look_ahead_rise_m = pos_ahead[1] - pos_now[1];
    let course_len = if args.endless {
        0.0
    } else {
        args.course.length_m()
    };
    let viaduct_weight = if args.endless {
        0.0
    } else {
        let spans: Vec<CrossingSpan> = args
            .course
            .crossings()
            .iter()
            .map(|crossing| CrossingSpan {
                start_m: args.course.crossing_travel_start(crossing),
                length_m: crossing.length_m,
                drop_m: crossing.drop_m as f32,
            })
            .collect();
        CrossingSpan::viaduct_weight_at(args.distance, course_len, &spans)
    };
    let landmark_yaw_rad = ScenicSpot::landmark_glance_yaw(
        pos_now[0],
        pos_now[2],
        args.heading_x,
        args.heading_z,
        args.distance,
        course_len,
        args.scenic_spots,
    );
    ChaseContext {
        grade_pct: args.telemetry.grade_pct,
        look_ahead_turn_rad,
        look_ahead_rise_m,
        speed_mps: args.telemetry.speed_mps,
        is_trail: args.course.is_trail(),
        viaduct_weight,
        landmark_yaw_rad,
        time_s: if args.dt > 0.0 {
            args.telemetry.elapsed_s as f32
        } else {
            0.0
        },
    }
}

fn trail_camera_transform(origin: Vector3, yaw_rad: f32) -> Transform3D {
    let forward = Vector3::new(yaw_rad.sin(), 0.0, yaw_rad.cos());
    let right = Vector3::new(-forward.z, 0.0, forward.x);
    Transform3D::new(Basis::from_cols(right, Vector3::UP, -forward), origin)
}

fn pose(course: &Course, lap_distance_m: f64) -> (Vector3, Vector3) {
    pose_path(course, lap_distance_m)
}

fn pose_path(path: &dyn PathSample, lap_distance_m: f64) -> (Vector3, Vector3) {
    let position = path.position_at(lap_distance_m);
    let tangent = path.tangent_at(lap_distance_m);
    (
        Vector3::new(position[0], position[1] + 0.06, position[2]),
        Vector3::new(tangent[0], tangent[1], tangent[2]),
    )
}

fn spawn_png_write(path: PathBuf, width: u32, height: u32, layout: ScreenshotLayout, raw: Vec<u8>) {
    let payload = Arc::new(std::sync::Mutex::new(Some((
        path, width, height, layout, raw,
    ))));
    let work_payload = Arc::clone(&payload);
    let work = move || {
        if let Some((path, width, height, layout, raw)) = work_payload.lock().unwrap().take() {
            write_screenshot_png(path, width, height, layout, raw);
        }
    };
    if std::thread::Builder::new()
        .name("pp-screenshot".to_owned())
        .spawn(work)
        .is_err()
        && let Some((path, width, height, layout, raw)) = payload.lock().unwrap().take()
    {
        let _ = std::thread::spawn(move || write_screenshot_png(path, width, height, layout, raw));
    }
}

fn write_screenshot_png(
    path: PathBuf,
    width: u32,
    height: u32,
    layout: ScreenshotLayout,
    raw: Vec<u8>,
) {
    let pixels = width as usize * height as usize;
    let expected = pixels.saturating_mul(layout.bytes_per_pixel());
    if raw.len() < expected || pixels == 0 {
        return;
    }
    let mut rgb = Vec::with_capacity(pixels.saturating_mul(3));
    match layout {
        ScreenshotLayout::Rgb8 => rgb.extend_from_slice(&raw[..expected]),
        ScreenshotLayout::Rgba8 => {
            for chunk in raw[..expected].as_chunks::<4>().0 {
                rgb.extend_from_slice(&chunk[0..3]);
            }
        }
        ScreenshotLayout::Bgr8 => {
            for chunk in raw[..expected].as_chunks::<3>().0 {
                rgb.extend_from_slice(&[chunk[2], chunk[1], chunk[0]]);
            }
        }
        ScreenshotLayout::Bgra8 => {
            for chunk in raw[..expected].as_chunks::<4>().0 {
                rgb.extend_from_slice(&[chunk[2], chunk[1], chunk[0]]);
            }
        }
    }
    if let Some(parent) = path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    let Ok(file) = std::fs::File::create(&path) else {
        return;
    };
    let writer = BufWriter::new(file);
    let mut encoder = png::Encoder::new(writer, width, height);
    encoder.set_color(png::ColorType::Rgb);
    encoder.set_depth(png::BitDepth::Eight);
    encoder.set_compression(png::Compression::Fast);
    let Ok(mut writer) = encoder.write_header() else {
        return;
    };
    let _ = writer.write_image_data(&rgb);
}
