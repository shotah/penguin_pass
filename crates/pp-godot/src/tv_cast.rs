//! Offscreen TV-resolution viewport, Deck casting card, and frame capture.

use godot::builtin::Side;
use godot::classes::control::{LayoutPreset, MouseFilter};
use godot::classes::image::Format as ImageFormat;
use godot::classes::rendering_device::DataFormat;
use godot::classes::rendering_device::TextureUsageBits;
use godot::classes::sub_viewport::UpdateMode;
use godot::classes::viewport::Msaa;
use godot::classes::{
    Camera3D, CanvasLayer, ColorRect, Label, Node, Node3D, RenderingServer, SubViewport,
    VBoxContainer,
};
use godot::obj::Gd;
use godot::prelude::*;
use pp_core::Telemetry;
use pp_session::{CastPhase, CastSnapshot, CastVideoFrame, VideoPixelFormat};

use crate::hud::Hud;
use crate::ui_style::{self, Role};

/// Owns the Cast sub-viewport, the local Deck card, and async readback pacing.
pub struct TvCastRig {
    sub_viewport: Option<Gd<SubViewport>>,
    cast_camera: Option<Gd<Camera3D>>,
    size: (u32, u32),
    card_layer: Option<Gd<CanvasLayer>>,
    card_headline: Option<Gd<Label>>,
    card_stats: Option<Gd<Label>>,
    card_hint: Option<Gd<Label>>,
    accum_s: f64,
    in_flight: Option<(u32, u32, VideoPixelFormat)>,
    hud_reparented: bool,
    disabled_main_3d: bool,
}

impl TvCastRig {
    pub fn new() -> Self {
        Self {
            sub_viewport: None,
            cast_camera: None,
            size: (0, 0),
            card_layer: None,
            card_headline: None,
            card_stats: None,
            card_hint: None,
            accum_s: 0.0,
            in_flight: None,
            hud_reparented: false,
            disabled_main_3d: false,
        }
    }

    /// Keep the TV viewport, HUD, and capture path aligned with Cast session state.
    #[allow(clippy::too_many_arguments)]
    pub fn sync(
        &mut self,
        game_node: &mut Gd<Node3D>,
        game_gd: &Gd<crate::game::Game>,
        hud: Option<&mut Gd<Hud>>,
        camera_state: Option<(Transform3D, f32, f32, f32)>,
        cast: &CastSnapshot,
        telemetry: &Telemetry,
        dt: f64,
    ) -> Option<CastVideoFrame> {
        let target = cast_target_size(cast);
        if target.is_none() {
            if self.is_active() {
                self.deactivate(game_node, hud);
            }
            return None;
        }
        let (w, h) = target.unwrap_or((0, 0));
        self.ensure_sub_viewport(game_node, hud, w, h);
        self.ensure_casting_card(game_node);
        if let Some(mut main_vp) = game_node.get_viewport()
            && !self.disabled_main_3d
        {
            main_vp.set_disable_3d(true);
            self.disabled_main_3d = true;
        }
        self.update_casting_card(cast, telemetry);
        if let (Some(cam), Some((xf, fov, near, far))) = (self.cast_camera.as_mut(), camera_state) {
            cam.set_global_transform(xf);
            cam.set_fov(fov);
            cam.set_near(near);
            cam.set_far(far);
        }

        self.accum_s += dt;
        if self.accum_s < 1.0 / 30.0 || self.in_flight.is_some() {
            return None;
        }
        self.accum_s = 0.0;
        self.capture_frame(game_gd)
    }

    /// Finish an async GPU readback started by [`Self::sync`].
    pub fn on_frame_data(&mut self, data: PackedByteArray) -> Option<CastVideoFrame> {
        let (width, height, format) = self.in_flight.take()?;
        if data.is_empty() {
            return None;
        }
        Some(CastVideoFrame {
            width,
            height,
            format,
            data: data.to_vec(),
        })
    }

    /// Tear down the TV viewport, restore the main view, and hide the Deck card.
    pub fn deactivate(&mut self, game_node: &mut Gd<Node3D>, hud: Option<&mut Gd<Hud>>) {
        if self.disabled_main_3d {
            if let Some(mut main_vp) = game_node.get_viewport() {
                main_vp.set_disable_3d(false);
            }
            self.disabled_main_3d = false;
        }
        if self.hud_reparented {
            if let (Some(hud), Some(parent)) = (hud, Some(game_node.clone())) {
                let mut node: Gd<Node> = hud.clone().upcast();
                node.reparent(&parent);
            }
            self.hud_reparented = false;
        }
        if let Some(layer) = self.card_layer.as_mut() {
            layer.set_visible(false);
        }
        if let Some(mut vp) = self.sub_viewport.take() {
            vp.queue_free();
        }
        self.cast_camera = None;
        self.size = (0, 0);
        self.in_flight = None;
        self.accum_s = 0.0;
    }

    fn is_active(&self) -> bool {
        self.sub_viewport.is_some()
            || self.disabled_main_3d
            || self.hud_reparented
            || self.card_layer.as_ref().is_some_and(|l| l.is_visible())
    }

    fn ensure_sub_viewport(
        &mut self,
        game_node: &mut Gd<Node3D>,
        hud: Option<&mut Gd<Hud>>,
        width: u32,
        height: u32,
    ) {
        if self.sub_viewport.is_none() {
            let mut sub_vp = SubViewport::new_alloc();
            sub_vp.set_name("TvCastViewport");
            sub_vp.set_size(Vector2i::new(width as i32, height as i32));
            sub_vp.set_update_mode(UpdateMode::ALWAYS);
            sub_vp.set_msaa_3d(Msaa::MSAA_2X);
            sub_vp.set_use_debanding(true);
            if let Some(main_vp) = game_node.get_viewport()
                && let Some(world) = main_vp.get_world_3d()
            {
                sub_vp.set_world_3d(&world);
            }
            let mut camera = Camera3D::new_alloc();
            camera.set_name("TvCastCamera");
            camera.set_current(true);
            sub_vp.add_child(&camera);
            game_node.add_child(&sub_vp);
            self.cast_camera = Some(camera);
            self.sub_viewport = Some(sub_vp);
            self.size = (width, height);
        } else if let Some(sub_vp) = self.sub_viewport.as_mut() {
            sub_vp.set_size(Vector2i::new(width as i32, height as i32));
            self.size = (width, height);
        }

        if !self.hud_reparented
            && let (Some(hud), Some(sub_vp)) = (hud, self.sub_viewport.as_ref())
        {
            let mut node: Gd<Node> = hud.clone().upcast();
            node.reparent(sub_vp);
            self.hud_reparented = true;
        }
    }

    fn ensure_casting_card(&mut self, game_node: &mut Gd<Node3D>) {
        if self.card_layer.is_some() {
            if let Some(layer) = self.card_layer.as_mut() {
                layer.set_visible(true);
            }
            return;
        }
        let mut layer = CanvasLayer::new_alloc();
        layer.set_name("CastingCard");
        layer.set_layer(15);
        layer.set_visible(true);

        let mut backdrop = ColorRect::new_alloc();
        backdrop.set_name("Backdrop");
        backdrop.set_anchors_preset(LayoutPreset::FULL_RECT);
        backdrop.set_color(ui_style::DUSK);
        backdrop.set_mouse_filter(MouseFilter::IGNORE);
        layer.add_child(&backdrop);

        let mut column = VBoxContainer::new_alloc();
        column.set_name("Lines");
        column.set_anchors_preset(LayoutPreset::CENTER);
        column.set_offset(Side::LEFT, -280.0);
        column.set_offset(Side::TOP, -72.0);
        column.set_offset(Side::RIGHT, 280.0);
        column.set_offset(Side::BOTTOM, 72.0);
        column.add_theme_constant_override("separation", 12);

        let headline = ui_style::label("", Role::Title);
        let stats = ui_style::label("", Role::Row);
        let mut hint = ui_style::label("", Role::Body);
        hint.add_theme_color_override("font_color", ui_style::MIST);
        column.add_child(&headline);
        column.add_child(&stats);
        column.add_child(&hint);
        layer.add_child(&column);
        game_node.add_child(&layer);

        self.card_headline = Some(headline);
        self.card_stats = Some(stats);
        self.card_hint = Some(hint);
        self.card_layer = Some(layer);
    }

    fn update_casting_card(&mut self, cast: &CastSnapshot, telemetry: &Telemetry) {
        let (headline, stats, hint) = pp_view::menu::cast_card_lines(
            cast,
            telemetry.power_w,
            telemetry.speed_kph(),
            telemetry.grade_pct,
        );
        if let Some(label) = self.card_headline.as_mut() {
            label.set_text(&headline);
        }
        if let Some(label) = self.card_stats.as_mut() {
            label.set_text(&stats);
        }
        if let Some(label) = self.card_hint.as_mut() {
            label.set_text(&hint);
        }
    }

    fn capture_frame(&mut self, game_gd: &Gd<crate::game::Game>) -> Option<CastVideoFrame> {
        let sub_vp = self.sub_viewport.as_ref()?;
        let rs = RenderingServer::singleton();
        if let Some(mut rd) = rs.get_rendering_device() {
            let vp_tex = rs.viewport_get_texture(sub_vp.get_viewport_rid());
            let rd_tex = rs.texture_get_rd_texture(vp_tex);
            if rd_tex.is_valid()
                && let Some(fmt) = rd.texture_get_format(rd_tex)
            {
                let width = fmt.get_width();
                let height = fmt.get_height();
                let copy_from = TextureUsageBits::CAN_COPY_FROM_BIT.ord();
                if width > 0
                    && height > 0
                    && (fmt.get_usage_bits().ord() & copy_from) != 0
                    && let Some(format) = rd_format_to_video(fmt.get_format())
                {
                    let cb = Callable::from_object_method(game_gd, "on_tv_cast_frame");
                    if rd.texture_get_data_async(rd_tex, 0, &cb) == godot::global::Error::OK {
                        self.in_flight = Some((width, height, format));
                        return None;
                    }
                }
            }
        }

        let texture = sub_vp.get_texture()?;
        let image = texture.get_image()?;
        if image.is_empty() || image.get_width() <= 0 || image.get_height() <= 0 {
            return None;
        }
        let mut image = image;
        let format = match image.get_format() {
            ImageFormat::RGB8 => VideoPixelFormat::Rgb8,
            ImageFormat::RGBA8 => VideoPixelFormat::Rgba8,
            _ => {
                image.convert(ImageFormat::RGB8);
                VideoPixelFormat::Rgb8
            }
        };
        let width = image.get_width() as u32;
        let height = image.get_height() as u32;
        Some(CastVideoFrame {
            width,
            height,
            format,
            data: image.get_data().to_vec(),
        })
    }
}

fn cast_target_size(cast: &CastSnapshot) -> Option<(u32, u32)> {
    match &cast.phase {
        CastPhase::Connecting { .. } => Some(cast.quality.dimensions()),
        CastPhase::Casting { width, height, .. } => Some((*width, *height)),
        _ => None,
    }
}

fn rd_format_to_video(format: DataFormat) -> Option<VideoPixelFormat> {
    match format {
        DataFormat::R8G8B8A8_UNORM | DataFormat::R8G8B8A8_SRGB => Some(VideoPixelFormat::Rgba8),
        DataFormat::B8G8R8A8_UNORM | DataFormat::B8G8R8A8_SRGB => Some(VideoPixelFormat::Bgra8),
        DataFormat::R8G8B8_UNORM | DataFormat::R8G8B8_SRGB => Some(VideoPixelFormat::Rgb8),
        DataFormat::B8G8R8_UNORM | DataFormat::B8G8R8_SRGB => Some(VideoPixelFormat::Bgr8),
        _ => None,
    }
}
