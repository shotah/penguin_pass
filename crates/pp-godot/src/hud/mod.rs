//! Ride HUD. One console on the bottom edge, drawn in code.

mod chrome;
mod console_board;
mod elevation;
mod overlay;

pub use chrome::RideChrome;
pub(crate) use console_board::ConsoleBoard;
pub use elevation::ElevationStrip;

use std::f32::consts::TAU;

use godot::classes::control::MouseFilter;
use godot::classes::{CanvasLayer, ColorRect, ICanvasLayer, ShaderMaterial};
use godot::obj::{Base, Gd, WithBaseField};
use godot::prelude::*;
use pp_core::Telemetry;
use pp_session::{DEFAULT_FTP_W, Session};
use pp_view::arcade::BoostVisual;
use pp_view::console::{
    Chip, ChipKind, ConsoleInput, ConsoleModel, refresh, write_connection, write_status_line,
};
use pp_view::minimap::{MapMark, MapSegmentSpan, MiniMap, MinimapFrame};

use crate::hud_minimap::{self, HudMinimapDraw, MAP_WELL, MinimapBoard, fill_minimap_control};

// Keep `format`'s re-exports referenced. Callers outside this file still use those names.
#[allow(unused_imports)]
use crate::format::{
    format_cadence_rpm, format_distance_km, format_elapsed, format_elevation_m, format_grade_pct,
    format_heart_rate, format_lap, format_power_w, format_speed_kph, grade_rgb,
};
use crate::ui_style::release;

use console_board::fill_control;
use overlay::make_boost_overlay;

/// Top edge of the trainer and menu chips, in design pixels.
/// The climb and sprint panel shares this edge.
pub(crate) const TOP_ROW_Y: f32 = 32.0;
/// Height of those top chips, in design pixels.
pub(crate) const TOP_CHIP_H: f32 = 36.0;
/// Climb and sprint panel height, in design pixels.
pub(crate) const SEGMENT_H: f32 = 64.0;

/// Controller chip beside the trainer name.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PadBadge {
    /// The setting is off. Draw nothing.
    Off,
    /// Scanning or connecting.
    Scanning,
    /// How many controllers are connected.
    Count(u8),
    /// Bluetooth is off, or the link failed.
    Unavailable,
}

/// Full-screen HUD layer.
#[derive(GodotClass)]
#[class(base = CanvasLayer)]
pub struct Hud {
    base: Base<CanvasLayer>,
    model: ConsoleModel,
    last: ConsoleInput,
    chip: Chip,
    scratch: String,
    status: String,
    have_connection: bool,
    dirty: bool,
    profile_dirty: bool,
    ahead_dirty: bool,
    built: bool,
    is_loop: bool,
    length_m: f64,
    marker_m: f64,
    ahead_at: f64,
    spin: f32,
    hint_base: Option<f32>,
    hint_hidden: bool,
    show_lane: bool,
    show_brake: bool,
    fish_text: String,
    prompts: pp_view::prompts::RidePrompts,
    chrome: RideChrome,
    card_s: f32,
    pad: PadBadge,
    /// Compared in [`Self::present`] when the course picker swaps the route.
    course_name: String,
    points: Vec<(f64, f32)>,
    /// Reused `fill_ahead` buffer. Only [`Self::present`] fills it.
    ahead: Vec<pp_session::AheadPoint>,
    ahead_samples: Vec<(f64, f32)>,
    applied: Option<Telemetry>,
    boost_overlay: Option<Gd<ColorRect>>,
    boost_mat: Option<Gd<ShaderMaterial>>,
    board: Option<Gd<ConsoleBoard>>,
    minimap_board: Option<Gd<MinimapBoard>>,
    strip: Option<Gd<ElevationStrip>>,
    minimap: MiniMap,
    minimap_draw: HudMinimapDraw,
    /// Session-only directional map; restart returns to heading-up.
    minimap_heading_up: bool,
    /// Last north-up rider mark from [`MiniMap::project`] (refresh gate only).
    minimap_sync_mark: Option<MapMark>,
    minimap_sync_lap_m: f64,
    minimap_sync_heading_up: bool,
    /// Set by [`Self::flip_minimap_orientation`]; forces the next sync.
    minimap_orient_dirty: bool,
}

#[godot_api]
impl ICanvasLayer for Hud {
    fn init(base: Base<CanvasLayer>) -> Self {
        let (model, last, chip, scratch) = blank_model();
        Self {
            base,
            model,
            last,
            chip,
            scratch,
            status: String::new(),
            have_connection: false,
            dirty: true,
            profile_dirty: false,
            ahead_dirty: false,
            built: false,
            is_loop: true,
            length_m: 1.0,
            marker_m: 0.0,
            ahead_at: f64::MAX,
            spin: 0.0,
            hint_base: None,
            hint_hidden: false,
            show_lane: true,
            show_brake: true,
            fish_text: String::new(),
            prompts: pp_view::prompts::ride_prompts(
                pp_view::prompts::InputMode::Keyboard,
                false,
                false,
            ),
            chrome: RideChrome::default(),
            card_s: 0.0,
            pad: PadBadge::Off,
            course_name: String::new(),
            points: Vec::new(),
            ahead: Vec::new(),
            ahead_samples: Vec::new(),
            applied: None,
            boost_overlay: None,
            boost_mat: None,
            board: None,
            minimap_board: None,
            strip: None,
            minimap: MiniMap::default(),
            minimap_draw: HudMinimapDraw::default(),
            minimap_heading_up: true,
            minimap_sync_mark: None,
            minimap_sync_lap_m: 0.0,
            minimap_sync_heading_up: true,
            minimap_orient_dirty: false,
        }
    }

    fn ready(&mut self) {
        if self.built {
            return;
        }
        self.built = true;
        self.build();
    }

    fn exit_tree(&mut self) {
        release();
    }
}

#[godot_api]
impl Hud {
    /// Power digits currently on screen.
    ///
    /// This is the instantaneous wattage. The hero number draws the 3-second
    /// average once [`Self::present`] has one, so the two can differ for a
    /// few seconds after a hard change. The smoke test needs `210` within
    /// 0.4 s of the fake trainer connecting, which a 3-second window cannot do.
    #[func]
    pub fn power_text(&mut self) -> GString {
        GString::from(self.model.power_instant.as_str())
    }

    /// Speed digits currently on screen.
    #[func]
    pub fn speed_text(&mut self) -> GString {
        GString::from(self.model.speed.as_str())
    }

    /// Cadence digits, or an em dash.
    #[func]
    pub fn cadence_text(&mut self) -> GString {
        GString::from(self.model.cadence.as_str())
    }

    /// Heart-rate digits, or an em dash.
    #[func]
    pub fn heart_text(&mut self) -> GString {
        GString::from(self.model.heart.as_str())
    }

    /// Grade digits currently on screen.
    ///
    /// Negative grades are drawn with U+2212. This getter maps that back to
    /// an ASCII hyphen so GDScript `float()` can parse it.
    #[func]
    pub fn grade_text(&mut self) -> GString {
        GString::from(self.model.grade_ascii.as_str())
    }

    /// Distance digits currently on screen.
    #[func]
    pub fn distance_text(&mut self) -> GString {
        GString::from(self.model.distance.as_str())
    }

    /// Lap digits currently on screen.
    #[func]
    pub fn lap_text(&mut self) -> GString {
        GString::from(self.model.last_value.as_str())
    }

    /// Elapsed time currently on screen.
    #[func]
    pub fn elapsed_text(&mut self) -> GString {
        GString::from(self.model.elapsed.as_str())
    }

    /// Elevation digits currently on screen.
    #[func]
    pub fn elevation_text(&mut self) -> GString {
        GString::from(self.model.elevation.as_str())
    }

    /// Trainer status line.
    #[func]
    pub fn status_text(&mut self) -> GString {
        GString::from(self.status.as_str())
    }

    /// How many samples the elevation strip is holding.
    #[func]
    pub fn profile_point_count(&self) -> i32 {
        self.strip
            .as_ref()
            .map(|strip| strip.bind().point_count())
            .unwrap_or(self.points.len() as i32)
    }
}

impl Hud {
    /// Left click on the ride menu chip opens the pause menu.
    pub fn bind_menu_chip(&mut self, game: &Gd<crate::game::Game>) {
        let Some(board) = self.board.as_mut() else {
            return;
        };
        let click = Callable::from_object_method(game, "on_menu_chip");
        let _ = board.connect(&StringName::from("menu_pressed"), &click);
        if let Some(minimap) = self.minimap_board.as_mut() {
            let orient = Callable::from_object_method(game, "on_minimap_orient_toggle");
            let _ = minimap.connect(&StringName::from("minimap_orient_toggle"), &orient);
        }
    }

    /// Click on the map `D`/`N` letter toggles heading-up vs north-up for this ride.
    pub fn flip_minimap_orientation(&mut self) {
        self.minimap_heading_up = !self.minimap_heading_up;
        self.minimap_orient_dirty = true;
    }

    /// Telemetry fields and elevation strip marker without recomputing the console.
    pub fn apply_telemetry_deferred(&mut self, telemetry: &Telemetry) {
        self.set_telemetry_fields(telemetry);
        if let Some(strip) = self.strip.as_mut() {
            strip
                .bind_mut()
                .set_marker(telemetry.lap_distance_m, telemetry.grade_pct);
        }
    }

    /// Frame path: telemetry, status, and one console refresh via [`Self::present`].
    pub fn present_telemetry(
        &mut self,
        telemetry: &Telemetry,
        status: &str,
        session: &Session,
        dt: f64,
    ) {
        self.apply_telemetry_deferred(telemetry);
        self.set_status(status);
        self.present(session, dt);
    }

    fn set_telemetry_fields(&mut self, telemetry: &Telemetry) {
        self.applied = Some(*telemetry);
        self.marker_m = telemetry.lap_distance_m;
        self.last.power_w = Some(telemetry.power_w);
        self.last.power_3s_w = None;
        self.last.cadence_rpm = telemetry.cadence_rpm;
        self.last.heart_rate_bpm = telemetry.heart_rate_bpm;
        self.last.speed_kph = telemetry.speed_kph();
        self.last.grade_pct = telemetry.grade_pct;
        self.last.distance_m = telemetry.distance_m;
        self.last.elevation_m = telemetry.elevation_m;
        self.last.elapsed_s = telemetry.elapsed_s;
        self.last.lap = telemetry.lap;
        self.last.distance_left_m = (self.length_m - telemetry.lap_distance_m).max(0.0);
        self.last.is_loop = self.is_loop;
        self.note_hint(Some(telemetry.power_w), telemetry.elapsed_s);
    }

    /// Pull zone, connection, and the road ahead from the session.
    ///
    /// Call this every frame after [`Self::apply_telemetry_deferred`]. A `None` sensor
    /// on the telemetry just applied stays a dash, so a forged missing
    /// cadence is not overwritten by a live sample. `dt` advances the
    /// reconnecting spinner.
    pub fn present(&mut self, session: &Session, dt: f64) {
        if self.card_s > 0.0 {
            self.card_s = (self.card_s - dt as f32).max(0.0);
            if self.card_s == 0.0 {
                self.chrome.card_title.clear();
                self.chrome.card_line.clear();
            }
            self.sync_board();
        }
        self.note_course(session);
        self.sync_minimap(session);
        let readout = session.readout();
        let telemetry = session.telemetry();
        let cadence = merge_missing(
            self.applied.map(|frame| frame.cadence_rpm),
            readout.cadence_rpm,
        );
        let heart = merge_missing(
            self.applied.map(|frame| frame.heart_rate_bpm),
            readout.heart_rate_bpm,
        );
        self.applied = None;
        self.have_connection = true;
        let connection = session.connection();
        let _ = write_connection(&mut self.chip, &connection);
        self.last.power_w = readout.power_w;
        self.last.power_3s_w = readout.power_3s_w;
        self.last.cadence_rpm = cadence;
        self.last.heart_rate_bpm = heart;
        self.last.speed_kph = telemetry.speed_kph();
        self.last.grade_pct = telemetry.grade_pct;
        self.last.distance_m = telemetry.distance_m;
        self.last.elevation_m = telemetry.elevation_m;
        self.last.elapsed_s = telemetry.elapsed_s;
        self.last.lap = telemetry.lap;
        self.last.ftp_w = session.settings().ftp_w;
        self.last.heart_profile = session.effective_heart_profile();
        self.last.distance_left_m = session.distance_left_m();
        self.last.is_loop = self.is_loop;
        self.last.w_prime_fraction = session.w_prime_fraction();
        self.last.braking = session.is_braking();
        self.marker_m = telemetry.lap_distance_m;
        if (self.marker_m - self.ahead_at).abs() >= 2.5 {
            session.fill_ahead(1000.0, 1000.0 / 48.0, &mut self.ahead);
            self.ahead_samples.clear();
            for point in &self.ahead {
                self.ahead_samples.push((point.ahead_m, point.elevation_m));
            }
            self.ahead_at = self.marker_m;
            self.ahead_dirty = true;
        }
        if self.chip.kind.spins() {
            self.spin = (self.spin + dt as f32 * TAU) % TAU;
        }
        self.note_hint(readout.power_w, telemetry.elapsed_s);
        self.recompute();
    }

    fn note_hint(&mut self, power: Option<f32>, elapsed_s: f64) {
        if self.chip.kind != ChipKind::Simulated {
            self.hint_hidden = false;
            self.hint_base = None;
            return;
        }
        let Some(power) = power else {
            return;
        };
        // The first second is the ride spinning up. Treat that power as the
        // baseline so the hint stays until the rider actually changes it.
        if elapsed_s < 1.0 {
            self.hint_base = Some(power);
            return;
        }
        match self.hint_base {
            None => self.hint_base = Some(power),
            Some(base) if (power - base).abs() >= 1.0 => self.hint_hidden = true,
            Some(_) => {}
        }
    }

    /// Replace the lap profile. `lap_length_m` is the distance at the right edge.
    pub fn set_profile(&mut self, points: &[(f64, f32)], lap_length_m: f64) {
        self.points.clear();
        self.points.extend_from_slice(points);
        self.length_m = lap_length_m.max(1.0);
        self.profile_dirty = true;
        self.ahead_at = f64::MAX;
        if let Some(strip) = self.strip.as_mut() {
            strip.bind_mut().set_profile(points, lap_length_m);
        }
        self.sync_board();
    }

    /// Trainer status line. Pass the whole sentence.
    pub fn set_status(&mut self, text: &str) {
        if self.status != text {
            self.status.clear();
            self.status.push_str(text);
        }
        if !self.have_connection && write_status_line(&mut self.chip, text) {
            self.recompute();
        }
    }

    /// Controller chip. `Off` draws nothing. `--no-hud` hides the whole layer.
    pub fn set_pad_badge(&mut self, badge: PadBadge) {
        if self.pad != badge {
            self.pad = badge;
            self.sync_board();
        }
    }

    /// Segment panel, ghost chip, powerup slot, and the finish card.
    pub fn set_chrome(&mut self, chrome: RideChrome) {
        let card_title = self.chrome.card_title.clone();
        let card_line = self.chrome.card_line.clone();
        let mut next = chrome;
        if self.card_s > 0.0 {
            next.card_title = card_title;
            next.card_line = card_line;
        }
        if self.chrome != next {
            self.chrome = next;
            self.sync_board();
        }
    }

    /// Update the under-HUD active-boost periphery shader from `visual`.
    pub fn set_boost_visual(&mut self, visual: BoostVisual) {
        let Some(overlay) = self.boost_overlay.as_mut() else {
            return;
        };
        if !visual.is_visible() {
            if overlay.is_visible() {
                overlay.set_visible(false);
            }
            return;
        }
        if !overlay.is_visible() {
            overlay.set_visible(true);
        }
        if let Some(mat) = self.boost_mat.as_mut() {
            let [ar, ag, ab] = visual.accent_rgb;
            let [sr, sg, sb] = visual.secondary_rgb;
            mat.set_shader_parameter("accent_color", &Color::from_rgb(ar, ag, ab).to_variant());
            mat.set_shader_parameter("secondary_color", &Color::from_rgb(sr, sg, sb).to_variant());
            mat.set_shader_parameter("intensity", &visual.intensity.to_variant());
            mat.set_shader_parameter("pulse", &visual.pulse.to_variant());
            mat.set_shader_parameter("phase", &visual.phase_s.to_variant());
            mat.set_shader_parameter("flow_speed", &visual.flow_speed.to_variant());
            mat.set_shader_parameter("vignette_alpha", &visual.vignette_alpha.to_variant());
            mat.set_shader_parameter("streak_alpha", &visual.streak_alpha.to_variant());
            mat.set_shader_parameter("mode", &i32::from(visual.kind).to_variant());
        }
    }

    /// Drop the finish card. A seek should not keep the previous result up.
    pub fn clear_finish(&mut self) {
        self.card_s = 0.0;
        self.chrome.card_title.clear();
        self.chrome.card_line.clear();
        self.sync_board();
    }

    /// Two-second result after a segment finish.
    pub fn show_finish(&mut self, title: &str, line: &str) {
        self.chrome.card_title = title.to_owned();
        self.chrome.card_line = line.to_owned();
        self.card_s = 2.0;
        self.sync_board();
    }

    /// Ride chips for the device used last.
    pub fn set_prompts(&mut self, prompts: pp_view::prompts::RidePrompts) {
        if self.prompts != prompts {
            self.prompts = prompts;
            self.sync_board();
        }
    }

    /// Fish counter. Empty hides it. `arcade` off passes an empty string.
    pub fn set_fish_text(&mut self, text: &str) {
        if self.fish_text != text {
            self.fish_text = text.to_owned();
            self.sync_board();
        }
    }

    /// Lane hint beside the power hint. Stays up until the first lane change.
    pub fn set_lane_hint(&mut self, show: bool) {
        if self.show_lane != show {
            self.show_lane = show;
            self.sync_board();
        }
    }

    /// Brake hint beside the lane hint. Stays up until the first brake use.
    pub fn set_brake_hint(&mut self, show: bool) {
        if self.show_brake != show {
            self.show_brake = show;
            self.sync_board();
        }
    }

    /// Replace the trainer chip text for a screenshot. The next `present` overwrites it.
    pub fn debug_trainer_text(&mut self, name: &str, detail: &str) {
        self.chip.name.clear();
        self.chip.name.push_str(name);
        self.chip.detail.clear();
        self.chip.detail.push_str(detail);
        self.recompute();
    }

    pub fn restore_power_hint(&mut self) {
        if pp_view::prompts::show_control_hints(self.last.elapsed_s) {
            self.hint_hidden = false;
            self.hint_base = None;
        }
        self.sync_board();
    }

    fn recompute(&mut self) {
        let input = self.last;
        if refresh(&mut self.model, &mut self.scratch, &input, &self.chip) {
            self.dirty = true;
        }
        self.sync_board();
    }

    fn note_course(&mut self, session: &Session) {
        let facts = session.course_facts();
        let length = facts.length_m;
        let changed = facts.name != self.course_name || (length - self.length_m).abs() > 0.5;
        if !changed && !self.points.is_empty() {
            return;
        }
        self.minimap = MiniMap::default();
        self.minimap_sync_mark = None;
        self.minimap_sync_lap_m = 0.0;
        self.is_loop = facts.is_loop;
        self.last.is_loop = facts.is_loop;
        self.course_name.clear();
        self.course_name.push_str(&facts.name);
        let points = if let Some(course) = session.course() {
            course
                .profile(20.0)
                .into_iter()
                .map(|point| (point.distance_m, point.elevation_m))
                .collect()
        } else {
            crate::world::stream::endless_profile_points(session.path())
        };
        self.set_profile(&points, length);
    }

    fn sync_minimap(&mut self, session: &Session) {
        let path = session.path();
        let lap_distance_m = session.telemetry().lap_distance_m;
        let heading_up = self.minimap_heading_up;
        if !session.settings().minimap {
            if self.minimap_draw.visible {
                self.minimap = MiniMap::default();
                self.minimap_draw = HudMinimapDraw::default();
                self.minimap_sync_mark = None;
                self.push_minimap_board();
            }
            return;
        }
        let rebuild = self.minimap.line.len() < 2 || self.minimap.needs_rebuild(lap_distance_m);
        if rebuild {
            self.minimap = MiniMap::build(path, MAP_WELL, lap_distance_m);
        }
        let orient_changed =
            self.minimap_orient_dirty || self.minimap_sync_heading_up != heading_up;
        let visibility_changed = !self.minimap_draw.visible;
        let rider_changed = hud_minimap::rider_map_needs_refresh(
            self.minimap_sync_mark,
            path,
            &self.minimap,
            lap_distance_m,
        );
        if !rebuild && !orient_changed && !visibility_changed && !rider_changed {
            return;
        }
        let spans: Vec<MapSegmentSpan> = session
            .play()
            .segments
            .iter()
            .map(|segment| MapSegmentSpan {
                id: Some(segment.id.clone()),
                kind: segment.kind,
                start_m: segment.start_m,
                end_m: segment.end_m,
            })
            .collect();
        let bot_distances: Vec<f64> = session
            .play()
            .bots
            .iter()
            .map(|bot| bot.total_distance_m)
            .collect();
        let mut frame = MinimapFrame {
            line: self.minimap.line.clone(),
            split: self.minimap.split_ridden_ahead(path, lap_distance_m),
            rider: self.minimap.project(path, lap_distance_m),
            start: self.minimap.start_mark(path),
            finish: self.minimap.finish_mark(path),
            segment_ticks: self.minimap.segment_ticks(&spans, false),
            rider_dots: self.minimap.rider_dots(path, &bot_distances),
        };
        let rider_north_up = frame.rider;
        if heading_up && let Some(mark) = rider_north_up {
            frame.orient_heading_up(MAP_WELL, mark.heading_x, mark.heading_y);
        }
        let next = HudMinimapDraw {
            visible: true,
            heading_up,
            line: frame.line,
            split: frame.split,
            rider: frame.rider,
            start: frame.start,
            finish: frame.finish,
            segment_ticks: frame.segment_ticks,
            rider_dots: frame.rider_dots,
        };
        self.minimap_orient_dirty = false;
        self.minimap_sync_mark = rider_north_up;
        self.minimap_sync_lap_m = lap_distance_m;
        self.minimap_sync_heading_up = heading_up;
        if self.minimap_draw != next {
            self.minimap_draw = next;
            self.push_minimap_board();
        }
    }

    fn push_minimap_board(&mut self) {
        let Some(board) = self.minimap_board.as_mut() else {
            return;
        };
        let mut board = board.bind_mut();
        let show = self.minimap_draw.visible;
        if board.base().is_visible() != show {
            board.base_mut().set_visible(show);
        }
        if !show {
            board.set_draw(HudMinimapDraw::default());
            board.base_mut().queue_redraw();
            return;
        }
        board.set_draw(self.minimap_draw.clone());
        board.base_mut().queue_redraw();
    }

    fn sync_board(&mut self) {
        if self.board.is_none() {
            return;
        }
        let dirty = self.dirty;
        let model = dirty.then(|| self.model.clone());
        let spin = self.spin;
        let profile = self
            .profile_dirty
            .then(|| (self.points.clone(), self.length_m));
        let ahead = self.ahead_dirty.then(|| self.ahead_samples.clone());
        let marker = self.marker_m;
        let hints_open = pp_view::prompts::show_control_hints(self.last.elapsed_s);
        let show_hint = hints_open && !self.hint_hidden && self.chip.kind == ChipKind::Simulated;
        let board = self.board.as_mut().expect("board");
        let mut board = board.bind_mut();
        let mut redraw = false;
        if let Some(model) = model {
            board.model = model;
            board.spin = spin;
            redraw = true;
        }
        if let Some((points, length)) = profile {
            board.points = points;
            board.length_m = length;
            board.geo = board.geo.wrapping_add(1);
            redraw = true;
        }
        if let Some(ahead) = ahead {
            board.ahead = ahead;
            board.geo = board.geo.wrapping_add(1);
            redraw = true;
        }
        if !board.laid_out || (board.marker_m - marker).abs() >= 2.5 {
            board.marker_m = marker;
            redraw = true;
        }
        if board.show_hint != show_hint {
            board.show_hint = show_hint;
            redraw = true;
        }
        let show_lane = hints_open && self.show_lane;
        if board.show_lane != show_lane {
            board.show_lane = show_lane;
            redraw = true;
        }
        let show_brake = hints_open && self.show_brake;
        if board.show_brake != show_brake {
            board.show_brake = show_brake;
            redraw = true;
        }
        if board.fish_text != self.fish_text {
            board.fish_text.clone_from(&self.fish_text);
            redraw = true;
        }
        if board.prompts != self.prompts {
            board.prompts = self.prompts.clone();
            redraw = true;
        }
        if board.chrome != self.chrome {
            board.chrome = self.chrome.clone();
            redraw = true;
        }
        if board.pad != self.pad {
            board.pad = self.pad;
            redraw = true;
        }
        if board.minimap_visible != self.minimap_draw.visible {
            board.minimap_visible = self.minimap_draw.visible;
            redraw = true;
        }
        if board.spin != spin {
            board.spin = spin;
            if board.model.chip.kind.spins() {
                redraw = true;
            }
        }
        if redraw {
            board.base_mut().queue_redraw();
        }
        drop(board);
        self.dirty = false;
        self.profile_dirty = false;
        self.ahead_dirty = false;
    }

    fn build(&mut self) {
        // Under-HUD periphery shader sits behind ConsoleBoard so the console
        // panel, typography, and chips stay crisp and untouched.
        let (overlay, boost_mat) = make_boost_overlay();
        self.base_mut().add_child(&overlay);
        self.boost_overlay = Some(overlay);
        self.boost_mat = Some(boost_mat);

        let mut board = ConsoleBoard::new_alloc();
        board.set_name("Console");
        fill_control(&mut board);
        self.base_mut().add_child(&board);
        self.board = Some(board);

        let mut minimap_board = MinimapBoard::new_alloc();
        minimap_board.set_name("Minimap");
        fill_minimap_control(&mut minimap_board);
        self.base_mut().add_child(&minimap_board);
        self.minimap_board = Some(minimap_board);

        let mut strip = ElevationStrip::new_alloc();
        strip.set_name("Elevation");
        strip.set_visible(false);
        strip.set_mouse_filter(MouseFilter::IGNORE);
        self.base_mut().add_child(&strip);
        self.strip = Some(strip);
        if !self.points.is_empty() {
            self.profile_dirty = true;
        }
        self.dirty = true;
        self.sync_board();
    }
}

fn blank_model() -> (ConsoleModel, ConsoleInput, Chip, String) {
    let input = ConsoleInput {
        power_w: None,
        power_3s_w: None,
        cadence_rpm: None,
        heart_rate_bpm: None,
        speed_kph: 0.0,
        grade_pct: 0.0,
        distance_m: 0.0,
        elevation_m: 0.0,
        elapsed_s: 0.0,
        lap: 0,
        ftp_w: DEFAULT_FTP_W,
        heart_profile: pp_session::HeartProfile::default(),
        distance_left_m: 0.0,
        is_loop: true,
        w_prime_fraction: 1.0,
        braking: false,
    };
    let mut chip = Chip::default();
    chip.name.push_str("Simulated rider");
    let mut model = ConsoleModel::default();
    let mut scratch = String::new();
    let _ = refresh(&mut model, &mut scratch, &input, &chip);
    (model, input, chip, scratch)
}

fn merge_missing<T: Copy>(applied: Option<Option<T>>, readout: Option<T>) -> Option<T> {
    match applied {
        Some(None) => None,
        Some(Some(_)) | None => readout,
    }
}
