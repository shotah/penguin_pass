//! Ride session. Owns the world, the rider, the camera, the HUD, and the menu.
//!
//! Each frame reads the trainer through [`pp_session::Session`], steps the
//! ride, publishes telemetry, then moves the bike and the HUD. The session
//! owns the physics, the trainer link, and the companion dashboard.

mod adapters;
mod chase;
mod course;
mod debug_menu;
mod events;
#[allow(unused_imports)]
mod imports;
mod menu_overlay;
mod music;
mod pads;
mod pads_game;
mod present;
mod screenshot;
mod session;
mod shell;
mod sound;
mod together_glue;

use std::collections::VecDeque;
use std::path::PathBuf;
use std::rc::Rc;
use std::sync::Arc;

use godot::obj::{Base, Gd};
#[allow(unused_imports)]
use godot::prelude::*;
use pp_core::Telemetry;
use pp_course::Course;
use pp_session::{Session, TogetherStatus};

use crate::camera::CameraRig;
use crate::fake_trainer::FakeHub;
use crate::hud::Hud;
use crate::launch::Launch;
use crate::menu::RideMenu;
use crate::music::{MusicPlayer, MusicScene};
use crate::rider::Rider;
use crate::screens::Screens;
use crate::sim::SimRider;
use crate::world;
use pp_view::camera::{CameraMode, ExpFollow, ScenicSpot, YawFollow};
use pp_view::shell::Shell;
use pp_view::together::{NetTraceSnapshot, Page, Together};

pub(crate) use adapters::{
    RiderBikeField, combined_pad_badge, human_bot_metas, link_word, menu_snapshot,
    mirrored_profile, named_option, pad_badge, pad_status, parse_time, parse_weather, place_ghost,
    power_code, preview_fish, progress_page, ride_chrome, sample_bars, step_named, summary_figures,
    theme_display_label, workout_detail, workout_plans,
};
pub(crate) use chase::{
    ChaseContextArgs, build_chase_context, chase_curvature_look_ahead, gallery_chase_up_cap,
    lane_spec_for_course, pose, pose_path, trail_camera_transform,
};
pub(crate) use pads::{OpenBikeHub, PadHolds, PadSource};
pub(crate) use screenshot::{PendingScreenshot, ScreenshotLayout, spawn_png_write};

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
    music_zones: pp_view::music::ZoneMusicTracker,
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
    sound_emitter_timer_s: f64,
    cached_sound_emitters: Option<crate::sound::WorldEmitters>,
    cached_crowd_sites: Vec<Vector3>,
    cached_crowd_revision_key: (u64, u64, u64),
    /// Announcer locked for the active ride (`male` / `female` variants).
    voice_ride_announcer: Option<String>,
    voice_hairpin_distances_m: Vec<f64>,
    course_load: Option<world::loader::CourseLoadJob>,
    course_load_gen: u64,
    /// Title **Start** / **Ride again** is waiting for the course load or a real trainer.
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
    banner_crowd_seat_pending: bool,
    crowd_seat_world_revision: u64,
    pending_screenshots: VecDeque<PendingScreenshot>,
    tv_cast: crate::tv_cast::TvCastRig,
    boost_visual: pp_view::arcade::BoostVisualState,
    pr_celebration: pp_view::celebrate::PrCelebration,
    pr_celebrate: Option<crate::celebrate::PrCelebrate>,
    debug_powerup_override: Option<pp_session::PowerupKind>,
    /// When set, the sky uses this time and weather instead of the session clock.
    debug_sky: Option<(String, String)>,
}

use imports::*;

include!("node.rs");
include!("godot_api.rs");
