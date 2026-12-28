//! One TV-resolution ride, presented locally and captured for Cast.

use std::collections::VecDeque;

use godot::classes::control::MouseFilter;
use godot::classes::image::Format as ImageFormat;
use godot::classes::rendering_device::DataFormat;
use godot::classes::rendering_device::TextureUsageBits;
use godot::classes::sub_viewport::UpdateMode;
use godot::classes::viewport::{Msaa, Scaling3DMode};
use godot::classes::{
    Camera3D, INode, Node, Node3D, RenderingServer, SubViewport, SubViewportContainer, Viewport,
};
use godot::obj::{Base, Gd};
use godot::prelude::*;
use pp_session::{CastPhase, CastSnapshot, CastVideoFrame, VideoPixelFormat};

use crate::hud::Hud;

/// Godot node for async GPU readback callbacks. Never bound during [`crate::game::Game::process`].
#[derive(GodotClass)]
#[class(base = Node)]
struct TvCastReadbackSink {
    base: Base<Node>,
    queued: VecDeque<PackedByteArray>,
}

#[godot_api]
impl INode for TvCastReadbackSink {
    fn init(base: Base<Node>) -> Self {
        Self {
            base,
            queued: VecDeque::new(),
        }
    }
}

#[godot_api]
impl TvCastReadbackSink {
    #[func]
    fn on_readback(&mut self, data: PackedByteArray) {
        self.queued.push_back(data);
    }

    fn clear_queued(&mut self) {
        self.queued.clear();
    }

    fn take_queued(&mut self) -> VecDeque<PackedByteArray> {
        std::mem::take(&mut self.queued)
    }
}

/// Owns the shared viewport, its interactive local mirror and readback pacing.
#[derive(Default)]
pub struct TvCastRig {
    sub_viewport: Option<Gd<SubViewport>>,
    cast_camera: Option<Gd<Camera3D>>,
    readback_sink: Option<Gd<TvCastReadbackSink>>,
    size: (u32, u32),
    mirror: Option<Gd<SubViewportContainer>>,
    accum_s: f64,
    in_flight: VecDeque<(u32, u32, VideoPixelFormat)>,
    hud_reparented: bool,
    disabled_main_3d: bool,
}

impl TvCastRig {
    /// Keep the TV viewport, HUD, and capture path aligned with Cast session state.
    /// Turn queued async readbacks into frames. Call before [`Self::sync`].
    pub fn drain_completed_frames(&mut self) -> Vec<CastVideoFrame> {
        let queued = match self.readback_sink.as_mut() {
            Some(sink) => sink.bind_mut().take_queued(),
            None => return Vec::new(),
        };
        let mut frames = Vec::new();
        for data in queued {
            if self.in_flight.is_empty() {
                continue;
            }
            if let Some(frame) = self.on_frame_data(data) {
                frames.push(frame);
            }
        }
        frames
    }

    pub fn sync(
        &mut self,
        game_node: &mut Gd<Node3D>,
        hud: Option<&mut Gd<Hud>>,
        camera_state: Option<(Transform3D, f32, f32, f32)>,
        cast: &CastSnapshot,
        dt: f64,
    ) -> Option<CastVideoFrame> {
        let Some((w, h)) = cast_target_size(cast) else {
            if self.is_active() {
                self.deactivate(game_node, hud);
            }
            return None;
        };
        self.ensure_sub_viewport(game_node, hud, w, h);
        if let Some(mut main_vp) = game_node.get_viewport()
            && let Some(mirror) = &mut self.mirror
        {
            if !self.disabled_main_3d {
                main_vp.set_disable_3d(true);
                self.disabled_main_3d = true;
            }
            // Keep the TV's aspect ratio and map pointer input through the
            // same transform. Menus remain above this in the main viewport.
            let window = main_vp.get_visible_rect().size;
            let size = Vector2::new(w as f32, h as f32);
            let scale = (window.x / size.x).min(window.y / size.y);
            mirror.set_scale(Vector2::splat(scale));
            mirror.set_position((window - size * scale) * 0.5);
        }
        if let (Some(cam), Some((xf, fov, near, far))) = (self.cast_camera.as_mut(), camera_state) {
            cam.set_global_transform(xf);
            cam.set_fov(fov);
            cam.set_near(near);
            cam.set_far(far);
        }

        self.accum_s += dt;
        let interval = 1.0 / f64::from(cast.quality.fps());
        // A readback spans multiple render frames. Allow the next one to
        // start before the previous callback, without queuing a backlog.
        if self.accum_s < interval || self.in_flight.len() >= 3 {
            return None;
        }
        self.accum_s %= interval;
        self.capture_frame()
    }

    /// Finish an async GPU readback started by [`Self::sync`].
    pub fn on_frame_data(&mut self, data: PackedByteArray) -> Option<CastVideoFrame> {
        let (width, height, format) = self.in_flight.pop_front()?;
        if data.is_empty() || self.size != (width, height) {
            return None;
        }
        Some(CastVideoFrame {
            width,
            height,
            format,
            data: data.to_vec(),
        })
    }

    /// Tear down the mirror and return the HUD to the local viewport.
    pub fn deactivate(&mut self, game_node: &mut Gd<Node3D>, hud: Option<&mut Gd<Hud>>) {
        if self.disabled_main_3d {
            if let Some(mut main_vp) = game_node.get_viewport() {
                main_vp.set_disable_3d(false);
            }
            self.disabled_main_3d = false;
        }
        if self.hud_reparented {
            if let Some(hud) = hud {
                let mut node: Gd<Node> = hud.clone().upcast();
                node.reparent(&*game_node);
            }
            self.hud_reparented = false;
        }
        if let Some(mut mirror) = self.mirror.take() {
            mirror.queue_free();
        }
        self.sub_viewport = None;
        self.cast_camera = None;
        self.size = (0, 0);
        self.accum_s = 0.0;
        self.in_flight.clear();
        if let Some(sink) = self.readback_sink.as_mut() {
            sink.bind_mut().clear_queued();
        }
    }

    pub fn is_active(&self) -> bool {
        self.sub_viewport.is_some()
    }

    fn ensure_sub_viewport(
        &mut self,
        game_node: &mut Gd<Node3D>,
        hud: Option<&mut Gd<Hud>>,
        width: u32,
        height: u32,
    ) {
        if self.readback_sink.is_none() {
            let mut sink = TvCastReadbackSink::new_alloc();
            sink.set_name("TvCastReadbackSink");
            game_node.add_child(&sink);
            self.readback_sink = Some(sink);
        }
        if self.sub_viewport.is_none() {
            let mut sub_vp = SubViewport::new_alloc();
            sub_vp.set_name("TvCastViewport");
            sub_vp.set_size(Vector2i::new(width as i32, height as i32));
            sub_vp.set_update_mode(UpdateMode::ALWAYS);
            sub_vp.set_use_debanding(true);
            if let Some(main_vp) = game_node.get_viewport() {
                apply_cast_aa(&mut sub_vp, &main_vp);
                if let Some(world) = main_vp.get_world_3d() {
                    sub_vp.set_world_3d(&world);
                }
            } else {
                apply_cast_aa_defaults(&mut sub_vp);
            }
            let mut camera = Camera3D::new_alloc();
            camera.set_name("TvCastCamera");
            camera.set_current(true);
            sub_vp.add_child(&camera);
            let mut mirror = SubViewportContainer::new_alloc();
            mirror.set_name("CastMirror");
            mirror.set_mouse_filter(MouseFilter::PASS);
            mirror.add_child(&sub_vp);
            game_node.add_child(&mirror);
            self.mirror = Some(mirror);
            self.cast_camera = Some(camera);
            self.sub_viewport = Some(sub_vp);
            self.size = (width, height);
        } else if self.size != (width, height)
            && let Some(sub_vp) = self.sub_viewport.as_mut()
        {
            sub_vp.set_size(Vector2i::new(width as i32, height as i32));
            self.size = (width, height);
        }

        if let Some(sub_vp) = self.sub_viewport.as_mut() {
            if let Some(main_vp) = game_node.get_viewport() {
                apply_cast_aa(sub_vp, &main_vp);
            } else {
                apply_cast_aa_defaults(sub_vp);
            }
        }

        if !self.hud_reparented
            && let (Some(hud), Some(sub_vp)) = (hud, self.sub_viewport.as_ref())
        {
            let mut node: Gd<Node> = hud.clone().upcast();
            node.reparent(sub_vp);
            self.hud_reparented = true;
        }
    }

    fn capture_frame(&mut self) -> Option<CastVideoFrame> {
        let sub_vp = self.sub_viewport.as_ref()?;
        let sink = self.readback_sink.as_ref()?;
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
                    let cb = Callable::from_object_method(sink, "on_readback");
                    if rd.texture_get_data_async(rd_tex, 0, &cb) == godot::global::Error::OK {
                        self.in_flight.push_back((width, height, format));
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

fn apply_cast_aa(sub_vp: &mut Gd<SubViewport>, ride: &Gd<Viewport>) {
    sub_vp.set_msaa_3d(ride.get_msaa_3d());
    sub_vp.set_use_debanding(true);
    let forward_plus =
        RenderingServer::singleton().get_current_rendering_method() == "forward_plus";
    sub_vp.set_use_taa(forward_plus && ride.is_using_taa());
    sub_vp.set_scaling_3d_mode(ride.get_scaling_3d_mode());
    sub_vp.set_scaling_3d_scale(ride.get_scaling_3d_scale());
}

fn apply_cast_aa_defaults(sub_vp: &mut Gd<SubViewport>) {
    sub_vp.set_msaa_3d(Msaa::MSAA_2X);
    sub_vp.set_use_debanding(true);
    sub_vp.set_use_taa(false);
    sub_vp.set_scaling_3d_mode(Scaling3DMode::BILINEAR);
    sub_vp.set_scaling_3d_scale(1.0);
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
