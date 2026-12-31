//! Camera-space personal-record celebration: edge-aligned confetti bursts,
//! a spinning extruded PR, and a spinning championship gold trophy with a
//! framed PR medallion on the cup.
//!
//! [`PrCelebrate`] follows the ride camera and compensates for lens FOV and
//! viewport aspect so the emblem always sits below the finish card and above
//! the rider. The overlay is a `Node3D` only: it does not take input or pause
//! the ride.

use godot::classes::base_material_3d::{
    CullMode, DepthDrawMode, Feature, Flags, ShadingMode, Transparency,
};
use godot::classes::geometry_instance_3d::ShadowCastingSetting;
use godot::classes::gpu_particles_3d::TransformAlign;
use godot::classes::gradient::InterpolationMode;
use godot::classes::light_3d::Param as LightParam;
use godot::classes::node::PhysicsInterpolationMode;
use godot::classes::particle_process_material::{EmissionShape, Parameter};
use godot::classes::text_server::AutowrapMode;
use godot::classes::{
    CylinderMesh, Font, GpuParticles3D, Gradient, GradientTexture1D, Material, Mesh,
    MeshInstance3D, Node3D, OmniLight3D, ParticleProcessMaterial, QuadMesh, StandardMaterial3D,
    TextMesh, Texture2D, TorusMesh,
};
use godot::global::{HorizontalAlignment, VerticalAlignment};
use godot::obj::Gd;
use godot::prelude::*;
use pp_view::celebrate::{
    PrCelebration, PrEmblem, pr_blue_deep_rgb, pr_blue_rgb, pr_gold_rgb, pr_ink_rgb, pr_snow_rgb,
    pr_yellow_rgb,
};

use crate::theme::rgb;

/// Reference vertical FOV (chase base), degrees. Framing stays invariant across FOVs.
const REF_FOV_DEG: f32 = 65.0;
/// Reference viewport aspect (1280×800), used when no viewport size is available.
const REF_ASPECT: f32 = 1.6;
/// Confetti pieces per emitter. Side stacks plus the upper corners, not a fountain.
const CONFETTI_AMOUNT: i32 = 64;
/// Particle lifetime, seconds. Emission plus this span finishes near the 3 s celebration.
const CONFETTI_LIFETIME_S: f64 = 2.65;
/// Share of the lifetime spent emitting. High values make a punchy launch burst.
const CONFETTI_EXPLOSIVENESS: f32 = 0.92;
/// Camera-local mid-emitter Y, metres. Slightly above the lens centre so pieces stay off the HUD.
const EMITTER_Y_M: f32 = 0.16;
/// Camera-local low-emitter Y, metres. Still above the HUD console.
const EMITTER_LOW_Y_M: f32 = -0.02;
/// Camera-local high-emitter Y, metres. Upper side edge, beside the finish card.
const EMITTER_HIGH_Y_M: f32 = 0.42;
/// Camera-local upper-corner emitter Y, metres. Top of the view, beside the finish card.
const EMITTER_UPPER_Y_M: f32 = 0.76;
/// Margin outside the viewport edge where side confetti cannons sit, metres.
const EMITTER_SIDE_OUTSET_M: f32 = 0.13;
/// Fraction of half-width where upper-corner emitters sit.
const EMITTER_UPPER_X_FRAC: f32 = 0.74;
/// Camera-local emitter Z, metres. Camera looks down -Z, so this sits in front of the lens.
const EMITTER_Z_M: f32 = -1.22;
/// Confetti quad width, metres. Reads cleanly as tumbling foil strips without hiding the road.
const CONFETTI_WIDTH_M: f32 = 0.044;
/// Confetti quad height, metres.
const CONFETTI_HEIGHT_M: f32 = 0.024;
/// Emission-box half-width, metres. Wide enough that a side stack is a curtain, not a clump.
const EMISSION_EXTENT_X_M: f32 = 0.09;
/// Emission-box half-height, metres. Each stacked emitter covers a band of the side edge.
const EMISSION_EXTENT_Y_M: f32 = 0.13;
/// Emission-box half-depth, metres.
const EMISSION_EXTENT_Z_M: f32 = 0.06;
/// Cone spread, degrees. Wide enough that pieces fan across the outer thirds of the view.
const CONFETTI_SPREAD_DEG: f32 = 42.0;
/// Slowest launch speed, metres per second. Brisk entry from the edge, then slowed by drag.
const CONFETTI_SPEED_MIN_M_S: f32 = 1.05;
/// Fastest launch speed, metres per second. Caps inward travel so the road stays readable.
const CONFETTI_SPEED_MAX_M_S: f32 = 1.68;
/// Camera-local emblem Z at reference FOV, metres.
const EMBLEM_Z_M: f32 = -1.55;
/// Camera-local letter X, metres. Pair sits on the lens centre line.
const LETTER_X_M: f32 = 0.0;
/// Camera-local letter Y, metres. Clears the stacked finish card (y<=194) and the rider's helmet.
const LETTER_Y_M: f32 = 0.31;
/// TextMesh font size. Godot recommends keeping this at or below 63.
const LETTER_FONT_SIZE: i32 = 58;
/// Metres per font pixel. Crisp athletic caps on 1280×800 and 1920×1080.
const LETTER_PIXEL_SIZE: f32 = 0.0062;
/// Extrusion depth, metres. Thick enough that the spin shows chunky 3D sides.
const LETTER_DEPTH_M: f32 = 0.115;
/// Gap between the P and R ink boxes, metres.
const LETTER_GAP_M: f32 = 0.026;
/// Bézier step in font pixels. Lower than the TextMesh default so the caps stay smooth.
const LETTER_CURVE_STEP: f32 = 0.35;
/// Fallback ink width when a glyph mesh is empty, metres.
const LETTER_FALLBACK_W_M: f32 = 0.16;
/// Camera-local trophy X, metres. Cup sits on the lens centre line.
const TROPHY_X_M: f32 = 0.0;
/// Camera-local trophy Y, metres. Clears the stacked finish card above and the rider's helmet below.
const TROPHY_Y_M: f32 = 0.27;
/// Uniform trophy base scale before the celebration's entrance/exit curve.
const TROPHY_SCALE: f32 = 0.86;
/// Trophy satin-gold metallic. Warm championship metal, short of harsh chrome.
const TROPHY_METALLIC: f32 = 0.56;
/// Trophy roughness. Sculpted satin highlight without blowing out the foot.
const TROPHY_ROUGHNESS: f32 = 0.36;
/// Trophy gold emission energy at full opacity. Soft night readability without killing shading.
const TROPHY_EMISSION: f32 = 0.09;
/// Dark alpine-ink plinth & medallion roughness. Satin slate contrast against gold.
const INK_ROUGHNESS: f32 = 0.52;
/// Painted-letter satin metallic. Catches crisp highlights on the extruded 3D flanks.
const LETTER_METALLIC: f32 = 0.20;
/// Painted-letter roughness. Soft enough to avoid harsh hotspot glare on the front faces.
const LETTER_ROUGHNESS: f32 = 0.36;
/// Painted-letter emission energy at full opacity. Keeps letters vivid in shadow and at night.
const LETTER_EMISSION: f32 = 0.10;
/// Draw layers for emblem meshes: default camera layer plus the celebration light layer.
const EMBLEM_DRAW_LAYERS: u32 = 1 | EMBLEM_LIGHT_LAYER;
/// Light cull bit so the celebration studio lamps shade emblems and leave the world alone.
const EMBLEM_LIGHT_LAYER: u32 = 1 << 2;
/// Warm key lamp energy. Shades tops and left flanks cleanly day and night.
const KEY_LIGHT_ENERGY: f32 = 2.1;
/// Cool rim lamp energy. Separates right/back contours during the 3D spin.
const RIM_LIGHT_ENERGY: f32 = 1.35;
/// Studio lamp range, metres. Covers both emblems in front of the lens.
const CELEBRATE_LIGHT_RANGE_M: f32 = 3.2;
/// Studio lamp attenuation. Soft falloff across the spinning form.
const CELEBRATE_LIGHT_ATTENUATION: f32 = 1.0;
/// Cup radial segments. Smooth enough to spin without a heavy mesh.
const TROPHY_RADIAL_SEGMENTS: i32 = 32;
/// Handle and rim torus rings.
const TROPHY_TORUS_RINGS: i32 = 26;
/// Handle and rim torus ring segments.
const TROPHY_TORUS_RING_SEGMENTS: i32 = 14;
/// PR mark font size on the cup medallion.
const TROPHY_PR_FONT_SIZE: i32 = 52;
/// Metres per font pixel. PR fills the medallion cleanly on 1280×800.
const TROPHY_PR_PIXEL_SIZE: f32 = 0.0023;
/// PR extrusion depth on the cup medallion, metres.
const TROPHY_PR_DEPTH_M: f32 = 0.010;
/// Cup-local medallion Y, metres. Mid-cup so the framed mark reads clearly.
const TROPHY_PR_Y_M: f32 = 0.088;
/// Cup-local medallion Z, metres. Anchors into the flared cup wall while keeping the face clear.
const TROPHY_PR_Z_M: f32 = 0.156;
/// Outward tilt of the cup medallion to follow the cup's conical flare, radians (~15.5 deg).
const TROPHY_PR_TILT_RAD: f32 = 0.27;

/// Painter for a running [`PrCelebration`]. Owns a `Node3D` root parented by [`Self::new`].
pub(crate) struct PrCelebrate {
    root: Gd<Node3D>,
    confetti_root: Gd<Node3D>,
    emblem_root: Gd<Node3D>,
    left: Gd<GpuParticles3D>,
    left_low: Gd<GpuParticles3D>,
    left_high: Gd<GpuParticles3D>,
    left_upper: Gd<GpuParticles3D>,
    right: Gd<GpuParticles3D>,
    right_low: Gd<GpuParticles3D>,
    right_high: Gd<GpuParticles3D>,
    right_upper: Gd<GpuParticles3D>,
    letters: Gd<Node3D>,
    trophy: Gd<Node3D>,
    material: Gd<StandardMaterial3D>,
    letter_blue: Gd<StandardMaterial3D>,
    letter_yellow: Gd<StandardMaterial3D>,
    trophy_gold: Gd<StandardMaterial3D>,
    trophy_trim: Gd<StandardMaterial3D>,
    trophy_ink: Gd<StandardMaterial3D>,
    trophy_interior: Gd<StandardMaterial3D>,
    trophy_blue: Gd<StandardMaterial3D>,
    trophy_yellow: Gd<StandardMaterial3D>,
    key_light: Gd<OmniLight3D>,
    rim_light: Gd<OmniLight3D>,
    last_generation: u64,
}

impl PrCelebrate {
    /// Parent a hidden overlay under `parent`. Call [`Self::sync`] each frame.
    pub(crate) fn new(parent: &mut Gd<Node3D>) -> Self {
        let mut root = Node3D::new_alloc();
        root.set_name("PrCelebrate");
        root.set_visible(false);
        root.set_physics_interpolation_mode(PhysicsInterpolationMode::OFF);
        parent.add_child(&root);

        let mut confetti_root = Node3D::new_alloc();
        confetti_root.set_name("ConfettiStage");
        root.add_child(&confetti_root);

        let mut emblem_root = Node3D::new_alloc();
        emblem_root.set_name("EmblemStage");
        root.add_child(&emblem_root);

        let material = confetti_material();
        let initial_ramp = confetti_color_ramp();
        let life_ramp = confetti_life_ramp();
        let (side_x, upper_x) = emitter_x_offsets(REF_ASPECT);

        let mut left = build_confetti_emitter(
            "ConfettiLeft",
            Vector3::new(-side_x, EMITTER_Y_M, EMITTER_Z_M),
            Vector3::new(0.92, 0.48, -0.14),
            &material,
            &initial_ramp,
            &life_ramp,
        );
        let mut left_low = build_confetti_emitter(
            "ConfettiLeftLow",
            Vector3::new(-side_x, EMITTER_LOW_Y_M, EMITTER_Z_M),
            Vector3::new(0.84, 0.66, -0.12),
            &material,
            &initial_ramp,
            &life_ramp,
        );
        let mut left_high = build_confetti_emitter(
            "ConfettiLeftHigh",
            Vector3::new(-side_x, EMITTER_HIGH_Y_M, EMITTER_Z_M),
            Vector3::new(0.98, 0.28, -0.10),
            &material,
            &initial_ramp,
            &life_ramp,
        );
        let mut left_upper = build_confetti_emitter(
            "ConfettiLeftUpper",
            Vector3::new(-upper_x, EMITTER_UPPER_Y_M, EMITTER_Z_M),
            Vector3::new(0.58, -0.22, -0.08),
            &material,
            &initial_ramp,
            &life_ramp,
        );
        let mut right = build_confetti_emitter(
            "ConfettiRight",
            Vector3::new(side_x, EMITTER_Y_M, EMITTER_Z_M),
            Vector3::new(-0.92, 0.48, -0.14),
            &material,
            &initial_ramp,
            &life_ramp,
        );
        let mut right_low = build_confetti_emitter(
            "ConfettiRightLow",
            Vector3::new(side_x, EMITTER_LOW_Y_M, EMITTER_Z_M),
            Vector3::new(-0.84, 0.66, -0.12),
            &material,
            &initial_ramp,
            &life_ramp,
        );
        let mut right_high = build_confetti_emitter(
            "ConfettiRightHigh",
            Vector3::new(side_x, EMITTER_HIGH_Y_M, EMITTER_Z_M),
            Vector3::new(-0.98, 0.28, -0.10),
            &material,
            &initial_ramp,
            &life_ramp,
        );
        let mut right_upper = build_confetti_emitter(
            "ConfettiRightUpper",
            Vector3::new(upper_x, EMITTER_UPPER_Y_M, EMITTER_Z_M),
            Vector3::new(-0.58, -0.22, -0.08),
            &material,
            &initial_ramp,
            &life_ramp,
        );
        confetti_root.add_child(&left);
        confetti_root.add_child(&left_low);
        confetti_root.add_child(&left_high);
        confetti_root.add_child(&left_upper);
        confetti_root.add_child(&right);
        confetti_root.add_child(&right_low);
        confetti_root.add_child(&right_high);
        confetti_root.add_child(&right_upper);

        let mut letters = empty_emblem("PrLetters");
        letters.set_position(Vector3::new(LETTER_X_M, LETTER_Y_M, EMBLEM_Z_M));
        let (letter_blue, letter_yellow) = fill_pr_letters(&mut letters);

        let mut trophy = empty_emblem("PrTrophy");
        trophy.set_position(Vector3::new(TROPHY_X_M, TROPHY_Y_M, EMBLEM_Z_M));
        trophy.set_scale(Vector3::splat(TROPHY_SCALE));
        let trophy_mats = fill_pr_trophy(&mut trophy);

        emblem_root.add_child(&letters);
        emblem_root.add_child(&trophy);
        let key_light = studio_light(
            "PrCelebrateKeyLight",
            Vector3::new(-0.62, 1.18, -1.08),
            Color::from_rgb(1.0, 0.96, 0.89),
            KEY_LIGHT_ENERGY,
        );
        let rim_light = studio_light(
            "PrCelebrateRimLight",
            Vector3::new(0.74, -0.28, -1.94),
            Color::from_rgb(0.78, 0.91, 1.0),
            RIM_LIGHT_ENERGY,
        );
        emblem_root.add_child(&key_light);
        emblem_root.add_child(&rim_light);

        left.set_visible(false);
        left_low.set_visible(false);
        left_high.set_visible(false);
        left_upper.set_visible(false);
        right.set_visible(false);
        right_low.set_visible(false);
        right_high.set_visible(false);
        right_upper.set_visible(false);
        letters.set_visible(false);
        trophy.set_visible(false);

        Self {
            root,
            confetti_root,
            emblem_root,
            left,
            left_low,
            left_high,
            left_upper,
            right,
            right_low,
            right_high,
            right_upper,
            letters,
            trophy,
            material,
            letter_blue,
            letter_yellow,
            trophy_gold: trophy_mats.gold,
            trophy_trim: trophy_mats.trim,
            trophy_ink: trophy_mats.ink,
            trophy_interior: trophy_mats.interior,
            trophy_blue: trophy_mats.blue,
            trophy_yellow: trophy_mats.yellow,
            key_light,
            rim_light,
            last_generation: 0,
        }
    }

    /// Place the root on the camera, keep framing invariant across FOV and aspect,
    /// and show or hide confetti and the active emblem for this frame.
    ///
    /// `camera_global` is the ride `Camera3D` transform: local -Z is look, +X is
    /// right, +Y is up. Each new [`PrCelebration::generation`] fires one clean
    /// burst after transforms are in place.
    pub(crate) fn sync(
        &mut self,
        celebration: &PrCelebration,
        camera_global: Transform3D,
        fov_deg: f32,
        viewport_aspect: f32,
    ) {
        self.root.set_global_transform(camera_global);
        if !celebration.active() {
            self.hide();
            return;
        }

        self.apply_lens_framing(fov_deg, viewport_aspect);
        self.root.set_visible(true);
        self.set_confetti_visible(true);
        self.apply_opacity(celebration.opacity());

        let generation = celebration.generation();
        if generation != self.last_generation {
            self.last_generation = generation;
            self.burst();
        }

        let bob_m = celebration.bob_m();
        let scale = celebration.scale().max(0.01);
        let spin_rad = celebration.spin_rad();
        match celebration.emblem() {
            Some(PrEmblem::Letters) => {
                self.letters.set_visible(true);
                self.letters
                    .set_position(Vector3::new(LETTER_X_M, LETTER_Y_M + bob_m, EMBLEM_Z_M));
                self.letters.set_scale(Vector3::splat(scale));
                self.letters.set_rotation(Vector3::new(0.0, spin_rad, 0.0));
                self.trophy.set_visible(false);
            }
            Some(PrEmblem::Trophy) => {
                self.letters.set_visible(false);
                self.trophy.set_visible(true);
                self.trophy
                    .set_position(Vector3::new(TROPHY_X_M, TROPHY_Y_M + bob_m, EMBLEM_Z_M));
                self.trophy.set_scale(Vector3::splat(TROPHY_SCALE * scale));
                self.trophy.set_rotation(Vector3::new(0.0, spin_rad, 0.0));
            }
            None => {
                self.letters.set_visible(false);
                self.trophy.set_visible(false);
            }
        }
    }

    /// Restart every one-shot emitter so a new trigger sprays again.
    pub(crate) fn burst(&mut self) {
        self.for_each_confetti(restart_emitter);
        self.root.set_visible(true);
    }

    fn apply_lens_framing(&mut self, fov_deg: f32, viewport_aspect: f32) {
        let depth_scale = fov_depth_scale(fov_deg);
        self.confetti_root
            .set_position(Vector3::new(0.0, 0.0, EMITTER_Z_M * (depth_scale - 1.0)));
        self.emblem_root
            .set_position(Vector3::new(0.0, 0.0, EMBLEM_Z_M * (depth_scale - 1.0)));

        let (side_x, upper_x) = emitter_x_offsets(viewport_aspect);
        self.left
            .set_position(Vector3::new(-side_x, EMITTER_Y_M, EMITTER_Z_M));
        self.left_low
            .set_position(Vector3::new(-side_x, EMITTER_LOW_Y_M, EMITTER_Z_M));
        self.left_high
            .set_position(Vector3::new(-side_x, EMITTER_HIGH_Y_M, EMITTER_Z_M));
        self.left_upper
            .set_position(Vector3::new(-upper_x, EMITTER_UPPER_Y_M, EMITTER_Z_M));
        self.right
            .set_position(Vector3::new(side_x, EMITTER_Y_M, EMITTER_Z_M));
        self.right_low
            .set_position(Vector3::new(side_x, EMITTER_LOW_Y_M, EMITTER_Z_M));
        self.right_high
            .set_position(Vector3::new(side_x, EMITTER_HIGH_Y_M, EMITTER_Z_M));
        self.right_upper
            .set_position(Vector3::new(upper_x, EMITTER_UPPER_Y_M, EMITTER_Z_M));
    }

    fn hide(&mut self) {
        self.for_each_confetti(|particles| {
            particles.set_emitting(false);
            particles.set_visible(false);
        });
        self.letters.set_visible(false);
        self.trophy.set_visible(false);
        self.root.set_visible(false);
        self.apply_opacity(0.0);
    }

    fn set_confetti_visible(&mut self, visible: bool) {
        self.for_each_confetti(|particles| particles.set_visible(visible));
    }

    fn for_each_confetti(&mut self, mut f: impl FnMut(&mut Gd<GpuParticles3D>)) {
        f(&mut self.left);
        f(&mut self.left_low);
        f(&mut self.left_high);
        f(&mut self.left_upper);
        f(&mut self.right);
        f(&mut self.right_low);
        f(&mut self.right_high);
        f(&mut self.right_upper);
    }

    fn apply_opacity(&mut self, opacity: f32) {
        let opacity = opacity.clamp(0.0, 1.0);
        set_material_opacity(&mut self.material, opacity);
        set_material_opacity(&mut self.letter_blue, opacity);
        set_material_opacity(&mut self.letter_yellow, opacity);
        set_material_opacity(&mut self.trophy_gold, opacity);
        set_material_opacity(&mut self.trophy_trim, opacity);
        set_material_opacity(&mut self.trophy_ink, opacity);
        set_material_opacity(&mut self.trophy_interior, opacity);
        set_material_opacity(&mut self.trophy_blue, opacity);
        set_material_opacity(&mut self.trophy_yellow, opacity);
        self.letter_blue
            .set_emission_energy_multiplier(LETTER_EMISSION * opacity);
        self.letter_yellow
            .set_emission_energy_multiplier(LETTER_EMISSION * opacity);
        self.trophy_gold
            .set_emission_energy_multiplier(TROPHY_EMISSION * opacity);
        self.trophy_trim
            .set_emission_energy_multiplier(TROPHY_EMISSION * 1.3 * opacity);
        self.trophy_blue
            .set_emission_energy_multiplier(LETTER_EMISSION * 1.2 * opacity);
        self.trophy_yellow
            .set_emission_energy_multiplier(LETTER_EMISSION * 1.2 * opacity);
        self.key_light
            .set_param(LightParam::ENERGY, KEY_LIGHT_ENERGY * opacity);
        self.rim_light
            .set_param(LightParam::ENERGY, RIM_LIGHT_ENERGY * opacity);
    }
}

struct TrophyMaterials {
    gold: Gd<StandardMaterial3D>,
    trim: Gd<StandardMaterial3D>,
    ink: Gd<StandardMaterial3D>,
    interior: Gd<StandardMaterial3D>,
    blue: Gd<StandardMaterial3D>,
    yellow: Gd<StandardMaterial3D>,
}

fn fov_depth_scale(fov_deg: f32) -> f32 {
    let fov = if fov_deg.is_finite() {
        fov_deg.clamp(30.0, 110.0)
    } else {
        REF_FOV_DEG
    };
    let ref_tan = (REF_FOV_DEG.to_radians() * 0.5).tan();
    let cur_tan = (fov.to_radians() * 0.5).tan();
    ref_tan / cur_tan
}

fn emitter_x_offsets(viewport_aspect: f32) -> (f32, f32) {
    let aspect = if viewport_aspect.is_finite() && viewport_aspect > 0.0 {
        viewport_aspect.clamp(1.1, 2.6)
    } else {
        REF_ASPECT
    };
    let half_h = (-EMITTER_Z_M) * (REF_FOV_DEG.to_radians() * 0.5).tan();
    let half_w = half_h * aspect;
    (
        half_w + EMITTER_SIDE_OUTSET_M,
        half_w * EMITTER_UPPER_X_FRAC,
    )
}

fn set_material_opacity(material: &mut Gd<StandardMaterial3D>, opacity: f32) {
    let mut albedo = material.get_albedo();
    albedo.a = opacity;
    material.set_albedo(albedo);
}

fn empty_emblem(name: &str) -> Gd<Node3D> {
    let mut node = Node3D::new_alloc();
    node.set_name(name);
    node.set_visible(false);
    node
}

fn fill_pr_letters(parent: &mut Gd<Node3D>) -> (Gd<StandardMaterial3D>, Gd<StandardMaterial3D>) {
    let font = crate::ui_style::font_text(crate::ui_style::Weight::Bold);
    let letter_blue = letter_material(pr_blue_deep_rgb());
    let letter_yellow = letter_material(pr_gold_rgb());
    let (mut p, p_aabb) = letter_mesh("PrLetterP", "P", &font, &letter_blue);
    let (mut r, r_aabb) = letter_mesh("PrLetterR", "R", &font, &letter_yellow);
    let p_w = ink_width(p_aabb);
    let r_w = ink_width(r_aabb);
    let left = -(p_w + LETTER_GAP_M + r_w) * 0.5;
    place_letter(&mut p, p_aabb, left + p_w * 0.5);
    place_letter(&mut r, r_aabb, left + p_w + LETTER_GAP_M + r_w * 0.5);
    parent.add_child(&p);
    parent.add_child(&r);
    (letter_blue, letter_yellow)
}

fn letter_mesh(
    name: &str,
    text: &str,
    font: &Gd<Font>,
    material: &Gd<StandardMaterial3D>,
) -> (Gd<MeshInstance3D>, Aabb) {
    let mesh = text_letter_mesh(text, font);
    let aabb = mesh.get_aabb();
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_mesh(&mesh);
    node.set_material_override(&material.clone().upcast::<Material>());
    mark_emblem_mesh(&mut node);
    (node, aabb)
}

fn text_letter_mesh(text: &str, font: &Gd<Font>) -> Gd<Mesh> {
    let mut mesh = TextMesh::new_gd();
    mesh.set_text(text);
    mesh.set_font(font);
    mesh.set_font_size(LETTER_FONT_SIZE);
    mesh.set_pixel_size(LETTER_PIXEL_SIZE);
    mesh.set_depth(LETTER_DEPTH_M);
    mesh.set_curve_step(LETTER_CURVE_STEP);
    mesh.set_horizontal_alignment(HorizontalAlignment::CENTER);
    mesh.set_vertical_alignment(VerticalAlignment::CENTER);
    mesh.set_autowrap_mode(AutowrapMode::OFF);
    mesh.upcast::<Mesh>()
}

fn letter_material(color: [f32; 3]) -> Gd<StandardMaterial3D> {
    let mut material = StandardMaterial3D::new_gd();
    let c = rgb(color);
    material.set_albedo(c);
    material.set_shading_mode(ShadingMode::PER_PIXEL);
    material.set_metallic(LETTER_METALLIC);
    material.set_roughness(LETTER_ROUGHNESS);
    material.set_feature(Feature::EMISSION, true);
    material.set_emission(c);
    material.set_emission_energy_multiplier(LETTER_EMISSION);
    // Alpha without a depth prepass lets the world composite through the letter bodies.
    material.set_transparency(Transparency::ALPHA_DEPTH_PRE_PASS);
    material.set_depth_draw_mode(DepthDrawMode::ALWAYS);
    material.set_flag(Flags::DISABLE_FOG, true);
    material.set_flag(Flags::DONT_RECEIVE_SHADOWS, true);
    material.set_render_priority(5);
    material
}

fn mark_emblem_mesh(node: &mut Gd<MeshInstance3D>) {
    node.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    node.set_layer_mask(EMBLEM_DRAW_LAYERS);
}

fn studio_light(name: &str, position: Vector3, color: Color, energy: f32) -> Gd<OmniLight3D> {
    let mut light = OmniLight3D::new_alloc();
    light.set_name(name);
    light.set_position(position);
    light.set_color(color);
    light.set_param(LightParam::ENERGY, energy);
    light.set_param(LightParam::RANGE, CELEBRATE_LIGHT_RANGE_M);
    light.set_param(LightParam::ATTENUATION, CELEBRATE_LIGHT_ATTENUATION);
    light.set_shadow(false);
    light.set_cull_mask(EMBLEM_LIGHT_LAYER);
    light
}

fn ink_width(aabb: Aabb) -> f32 {
    if aabb.size.x > 1.0e-4 {
        aabb.size.x
    } else {
        LETTER_FALLBACK_W_M
    }
}

fn place_letter(node: &mut Gd<MeshInstance3D>, aabb: Aabb, center_x: f32) {
    let mesh_cx = aabb.position.x + aabb.size.x * 0.5;
    let mesh_cy = aabb.position.y + aabb.size.y * 0.5;
    let mesh_cz = aabb.position.z + aabb.size.z * 0.5;
    node.set_position(Vector3::new(center_x - mesh_cx, -mesh_cy, -mesh_cz));
}

fn fill_pr_trophy(parent: &mut Gd<Node3D>) -> TrophyMaterials {
    let gold = trophy_gold_material(pr_gold_rgb(), TROPHY_EMISSION);
    let trim = trophy_gold_material(pr_yellow_rgb(), TROPHY_EMISSION * 1.3);
    let ink = trophy_ink_material(pr_ink_rgb());
    let interior = trophy_ink_material([0.14, 0.10, 0.06]);
    let blue = letter_material(pr_blue_rgb());
    let yellow = letter_material(pr_yellow_rgb());

    // Dark glossy alpine-ink stepped plinth with bright gold shoulder trim.
    add_trophy_cylinder(
        parent,
        "PrTrophyPlinth",
        0.144,
        0.156,
        0.044,
        Vector3::new(0.0, -0.192, 0.0),
        &ink,
    );
    add_trophy_torus(
        parent,
        "PrTrophyPlinthTrim",
        0.134,
        0.148,
        Vector3::new(0.0, -0.170, 0.0),
        Vector3::ZERO,
        Vector3::ONE,
        &trim,
    );
    add_trophy_cylinder(
        parent,
        "PrTrophyPlinthCap",
        0.126,
        0.140,
        0.016,
        Vector3::new(0.0, -0.162, 0.0),
        &ink,
    );

    // Sculpted satin-gold foot, baluster stem, central knop, and flared calyx.
    add_trophy_cylinder(
        parent,
        "PrTrophyGoldFoot",
        0.072,
        0.118,
        0.022,
        Vector3::new(0.0, -0.143, 0.0),
        &gold,
    );
    add_trophy_cylinder(
        parent,
        "PrTrophyStemLower",
        0.028,
        0.048,
        0.044,
        Vector3::new(0.0, -0.112, 0.0),
        &gold,
    );
    add_trophy_torus(
        parent,
        "PrTrophyKnop",
        0.022,
        0.052,
        Vector3::new(0.0, -0.090, 0.0),
        Vector3::ZERO,
        Vector3::ONE,
        &trim,
    );
    add_trophy_cylinder(
        parent,
        "PrTrophyStemUpper",
        0.054,
        0.028,
        0.040,
        Vector3::new(0.0, -0.072, 0.0),
        &gold,
    );
    add_trophy_cylinder(
        parent,
        "PrTrophyCalyx",
        0.108,
        0.052,
        0.044,
        Vector3::new(0.0, -0.032, 0.0),
        &gold,
    );

    // Two-stage flared championship chalice cup with rolled lip and dark hollow interior.
    add_trophy_cylinder(
        parent,
        "PrTrophyCupLower",
        0.146,
        0.108,
        0.100,
        Vector3::new(0.0, 0.038, 0.0),
        &gold,
    );
    add_trophy_cylinder(
        parent,
        "PrTrophyCupUpper",
        0.172,
        0.146,
        0.096,
        Vector3::new(0.0, 0.135, 0.0),
        &gold,
    );
    add_trophy_torus(
        parent,
        "PrTrophyRim",
        0.156,
        0.184,
        Vector3::new(0.0, 0.183, 0.0),
        Vector3::ZERO,
        Vector3::ONE,
        &trim,
    );
    add_trophy_cylinder(
        parent,
        "PrTrophyCupInterior",
        0.158,
        0.148,
        0.012,
        Vector3::new(0.0, 0.176, 0.0),
        &interior,
    );

    // Sculpted vertical-oval ear handles anchored neatly into the cup waist and upper bell.
    let handle_tilt = Vector3::new(std::f32::consts::FRAC_PI_2, 0.0, 0.0);
    let handle_scale = Vector3::new(0.86, 1.0, 1.16);
    add_trophy_torus(
        parent,
        "PrTrophyHandleL",
        0.048,
        0.070,
        Vector3::new(-0.168, 0.092, 0.0),
        handle_tilt,
        handle_scale,
        &gold,
    );
    add_trophy_torus(
        parent,
        "PrTrophyHandleR",
        0.048,
        0.070,
        Vector3::new(0.168, 0.092, 0.0),
        handle_tilt,
        handle_scale,
        &gold,
    );

    let font = crate::ui_style::font_text(crate::ui_style::Weight::Bold);
    add_trophy_mark(
        parent,
        "PrTrophyMarkFront",
        &font,
        &ink,
        &trim,
        &blue,
        &yellow,
        TROPHY_PR_Z_M,
        0.0,
    );
    add_trophy_mark(
        parent,
        "PrTrophyMarkBack",
        &font,
        &ink,
        &trim,
        &blue,
        &yellow,
        -TROPHY_PR_Z_M,
        std::f32::consts::PI,
    );
    TrophyMaterials {
        gold,
        trim,
        ink,
        interior,
        blue,
        yellow,
    }
}

fn trophy_gold_material(color: [f32; 3], emission: f32) -> Gd<StandardMaterial3D> {
    let mut material = StandardMaterial3D::new_gd();
    let c = rgb(color);
    material.set_albedo(c);
    material.set_shading_mode(ShadingMode::PER_PIXEL);
    material.set_metallic(TROPHY_METALLIC);
    material.set_roughness(TROPHY_ROUGHNESS);
    material.set_feature(Feature::EMISSION, true);
    material.set_emission(c);
    material.set_emission_energy_multiplier(emission);
    material.set_transparency(Transparency::ALPHA_DEPTH_PRE_PASS);
    material.set_depth_draw_mode(DepthDrawMode::ALWAYS);
    material.set_flag(Flags::DISABLE_FOG, true);
    material.set_flag(Flags::DONT_RECEIVE_SHADOWS, true);
    material.set_render_priority(5);
    material
}

fn trophy_ink_material(color: [f32; 3]) -> Gd<StandardMaterial3D> {
    let mut material = StandardMaterial3D::new_gd();
    material.set_albedo(rgb(color));
    material.set_shading_mode(ShadingMode::PER_PIXEL);
    material.set_metallic(0.06);
    material.set_roughness(INK_ROUGHNESS);
    material.set_transparency(Transparency::ALPHA_DEPTH_PRE_PASS);
    material.set_depth_draw_mode(DepthDrawMode::ALWAYS);
    material.set_flag(Flags::DISABLE_FOG, true);
    material.set_flag(Flags::DONT_RECEIVE_SHADOWS, true);
    material.set_render_priority(5);
    material
}

fn add_trophy_cylinder(
    parent: &mut Gd<Node3D>,
    name: &str,
    top_radius: f32,
    bottom_radius: f32,
    height: f32,
    position: Vector3,
    material: &Gd<StandardMaterial3D>,
) {
    let mut mesh = CylinderMesh::new_gd();
    mesh.set_top_radius(top_radius);
    mesh.set_bottom_radius(bottom_radius);
    mesh.set_height(height);
    mesh.set_radial_segments(TROPHY_RADIAL_SEGMENTS);
    add_trophy_mesh(
        parent,
        name,
        mesh.upcast::<Mesh>(),
        material,
        position,
        Vector3::ZERO,
        Vector3::ONE,
    );
}

#[allow(clippy::too_many_arguments)]
fn add_trophy_torus(
    parent: &mut Gd<Node3D>,
    name: &str,
    inner_radius: f32,
    outer_radius: f32,
    position: Vector3,
    rotation: Vector3,
    scale: Vector3,
    material: &Gd<StandardMaterial3D>,
) {
    let mut mesh = TorusMesh::new_gd();
    mesh.set_inner_radius(inner_radius);
    mesh.set_outer_radius(outer_radius);
    mesh.set_rings(TROPHY_TORUS_RINGS);
    mesh.set_ring_segments(TROPHY_TORUS_RING_SEGMENTS);
    add_trophy_mesh(
        parent,
        name,
        mesh.upcast::<Mesh>(),
        material,
        position,
        rotation,
        scale,
    );
}

fn add_trophy_mesh(
    parent: &mut Gd<Node3D>,
    name: &str,
    mesh: Gd<Mesh>,
    material: &Gd<StandardMaterial3D>,
    position: Vector3,
    rotation: Vector3,
    scale: Vector3,
) {
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_mesh(&mesh);
    node.set_material_override(&material.clone().upcast::<Material>());
    mark_emblem_mesh(&mut node);
    node.set_position(position);
    node.set_rotation(rotation);
    node.set_scale(scale);
    parent.add_child(&node);
}

#[allow(clippy::too_many_arguments)]
fn add_trophy_mark(
    parent: &mut Gd<Node3D>,
    name: &str,
    font: &Gd<Font>,
    ink: &Gd<StandardMaterial3D>,
    trim: &Gd<StandardMaterial3D>,
    blue: &Gd<StandardMaterial3D>,
    yellow: &Gd<StandardMaterial3D>,
    z: f32,
    yaw: f32,
) {
    let mut face = Node3D::new_alloc();
    face.set_name(name);
    face.set_position(Vector3::new(0.0, TROPHY_PR_Y_M, z));
    face.set_rotation(Vector3::new(0.0, yaw, 0.0));

    // Tilt the medallion outward along the flared cup wall so neither plaque nor
    // raised PR glyphs clip into the upper chalice cone.
    let mut plaque = Node3D::new_alloc();
    plaque.set_name("Plaque");
    plaque.set_rotation(Vector3::new(TROPHY_PR_TILT_RAD, 0.0, 0.0));

    let mut backing = CylinderMesh::new_gd();
    backing.set_top_radius(0.074);
    backing.set_bottom_radius(0.074);
    backing.set_height(0.018);
    backing.set_radial_segments(TROPHY_RADIAL_SEGMENTS);
    add_trophy_mesh(
        &mut plaque,
        "Medallion",
        backing.upcast::<Mesh>(),
        ink,
        Vector3::new(0.0, 0.0, -0.004),
        Vector3::new(std::f32::consts::FRAC_PI_2, 0.0, 0.0),
        Vector3::new(1.26, 1.0, 0.80),
    );
    add_trophy_torus(
        &mut plaque,
        "MedallionRim",
        0.070,
        0.080,
        Vector3::new(0.0, 0.0, 0.002),
        Vector3::new(std::f32::consts::FRAC_PI_2, 0.0, 0.0),
        Vector3::new(1.26, 1.0, 0.80),
        trim,
    );

    let (mut p, p_aabb) = trophy_letter_mesh("P", "P", font, blue);
    let (mut r, r_aabb) = trophy_letter_mesh("R", "R", font, yellow);
    let p_w = ink_width(p_aabb);
    let r_w = ink_width(r_aabb);
    let gap = TROPHY_PR_PIXEL_SIZE * 4.0;
    let left = -(p_w + gap + r_w) * 0.5;
    place_trophy_letter(&mut p, p_aabb, left + p_w * 0.5, 0.010);
    place_trophy_letter(&mut r, r_aabb, left + p_w + gap + r_w * 0.5, 0.010);
    plaque.add_child(&p);
    plaque.add_child(&r);
    face.add_child(&plaque);
    parent.add_child(&face);
}

fn trophy_letter_mesh(
    name: &str,
    text: &str,
    font: &Gd<Font>,
    material: &Gd<StandardMaterial3D>,
) -> (Gd<MeshInstance3D>, Aabb) {
    let mut mesh = TextMesh::new_gd();
    mesh.set_text(text);
    mesh.set_font(font);
    mesh.set_font_size(TROPHY_PR_FONT_SIZE);
    mesh.set_pixel_size(TROPHY_PR_PIXEL_SIZE);
    mesh.set_depth(TROPHY_PR_DEPTH_M);
    mesh.set_curve_step(LETTER_CURVE_STEP);
    mesh.set_horizontal_alignment(HorizontalAlignment::CENTER);
    mesh.set_vertical_alignment(VerticalAlignment::CENTER);
    mesh.set_autowrap_mode(AutowrapMode::OFF);
    let mesh = mesh.upcast::<Mesh>();
    let aabb = mesh.get_aabb();
    let mut node = MeshInstance3D::new_alloc();
    node.set_name(name);
    node.set_mesh(&mesh);
    node.set_material_override(&material.clone().upcast::<Material>());
    mark_emblem_mesh(&mut node);
    (node, aabb)
}

fn place_trophy_letter(node: &mut Gd<MeshInstance3D>, aabb: Aabb, center_x: f32, z_offset: f32) {
    let mesh_cx = aabb.position.x + aabb.size.x * 0.5;
    let mesh_cy = aabb.position.y + aabb.size.y * 0.5;
    let mesh_cz = aabb.position.z + aabb.size.z * 0.5;
    node.set_position(Vector3::new(
        center_x - mesh_cx,
        -mesh_cy,
        z_offset - mesh_cz,
    ));
}

fn confetti_material() -> Gd<StandardMaterial3D> {
    let mut material = StandardMaterial3D::new_gd();
    material.set_albedo(Color::WHITE);
    material.set_shading_mode(ShadingMode::UNSHADED);
    material.set_cull_mode(CullMode::DISABLED);
    material.set_transparency(Transparency::ALPHA);
    material.set_flag(Flags::ALBEDO_FROM_VERTEX_COLOR, true);
    material.set_flag(Flags::SRGB_VERTEX_COLOR, true);
    material.set_flag(Flags::DISABLE_FOG, true);
    material.set_flag(Flags::DONT_RECEIVE_SHADOWS, true);
    material.set_render_priority(4);
    material
}

fn confetti_color_ramp() -> Gd<Texture2D> {
    let blue = rgb(pr_blue_rgb());
    let yellow = rgb(pr_yellow_rgb());
    let gold = rgb(pr_gold_rgb());
    let snow = rgb(pr_snow_rgb());
    let mut gradient = Gradient::new_gd();
    gradient.set_interpolation_mode(InterpolationMode::CONSTANT);
    let offsets: PackedFloat32Array = [0.0_f32, 0.38, 0.72, 0.90].into_iter().collect();
    let colors: PackedColorArray = [blue, yellow, gold, snow].into_iter().collect();
    gradient.set_offsets(&offsets);
    gradient.set_colors(&colors);
    let mut texture = GradientTexture1D::new_gd();
    texture.set_gradient(&gradient);
    texture.set_width(64);
    texture.upcast::<Texture2D>()
}

fn confetti_life_ramp() -> Gd<Texture2D> {
    let mut gradient = Gradient::new_gd();
    let offsets: PackedFloat32Array = [0.0_f32, 0.80, 1.0].into_iter().collect();
    let colors: PackedColorArray = [
        Color::WHITE,
        Color::WHITE,
        Color::from_rgba(1.0, 1.0, 1.0, 0.0),
    ]
    .into_iter()
    .collect();
    gradient.set_offsets(&offsets);
    gradient.set_colors(&colors);
    let mut texture = GradientTexture1D::new_gd();
    texture.set_gradient(&gradient);
    texture.set_width(32);
    texture.upcast::<Texture2D>()
}

fn build_confetti_emitter(
    name: &str,
    position: Vector3,
    direction: Vector3,
    material: &Gd<StandardMaterial3D>,
    initial_ramp: &Gd<Texture2D>,
    life_ramp: &Gd<Texture2D>,
) -> Gd<GpuParticles3D> {
    let draw_mat = material.clone().upcast::<Material>();
    let mut quad = QuadMesh::new_gd();
    quad.set_size(Vector2::new(CONFETTI_WIDTH_M, CONFETTI_HEIGHT_M));
    quad.set_material(&draw_mat);

    let mut process = ParticleProcessMaterial::new_gd();
    process.set_emission_shape(EmissionShape::BOX);
    process.set_emission_box_extents(Vector3::new(
        EMISSION_EXTENT_X_M,
        EMISSION_EXTENT_Y_M,
        EMISSION_EXTENT_Z_M,
    ));
    process.set_direction(direction);
    process.set_spread(CONFETTI_SPREAD_DEG);
    process.set_flatness(0.12);
    process.set_gravity(Vector3::new(0.0, -0.72, 0.0));
    process.set_param(
        Parameter::INITIAL_LINEAR_VELOCITY,
        Vector2::new(CONFETTI_SPEED_MIN_M_S, CONFETTI_SPEED_MAX_M_S),
    );
    process.set_param(Parameter::DAMPING, Vector2::new(0.42, 0.78));
    process.set_param(Parameter::SCALE, Vector2::new(0.78, 1.20));
    process.set_color(Color::WHITE);
    process.set_color_initial_ramp(initial_ramp);
    process.set_color_ramp(life_ramp);
    process.set_use_rotation_3d(true);
    process.set_rotation_3d_min(Vector3::new(-180.0, -180.0, -180.0));
    process.set_rotation_3d_max(Vector3::new(180.0, 180.0, 180.0));
    process.set_using_rotation_velocity_3d(true);
    process.set_rotation_velocity_3d_min(Vector3::new(-520.0, -380.0, -520.0));
    process.set_rotation_velocity_3d_max(Vector3::new(520.0, 380.0, 520.0));
    process.set_turbulence_enabled(true);
    process.set_turbulence_noise_strength(0.35);
    process.set_turbulence_noise_scale(3.4);
    process.set_turbulence_noise_speed(Vector3::new(0.20, 0.24, 0.20));
    process.set_param(Parameter::TURB_VEL_INFLUENCE, Vector2::new(0.04, 0.09));

    let mut particles = GpuParticles3D::new_alloc();
    particles.set_name(name);
    particles.set_position(position);
    particles.set_amount(CONFETTI_AMOUNT);
    particles.set_lifetime(CONFETTI_LIFETIME_S);
    particles.set_pre_process_time(0.0);
    particles.set_one_shot(true);
    particles.set_explosiveness_ratio(CONFETTI_EXPLOSIVENESS);
    particles.set_randomness_ratio(0.28);
    particles.set_use_local_coordinates(true);
    particles.set_interpolate(true);
    particles.set_transform_align(TransformAlign::DISABLED);
    particles.set_draw_passes(1);
    particles.set_draw_pass_mesh(0, &quad.upcast::<Mesh>());
    particles.set_process_material(&process.upcast::<Material>());
    particles.set_material_override(&draw_mat);
    particles.set_cast_shadows_setting(ShadowCastingSetting::OFF);
    particles.set_visibility_aabb(Aabb::new(
        Vector3::new(-3.8, -2.4, -2.2),
        Vector3::new(7.6, 4.6, 3.8),
    ));
    particles.set_extra_cull_margin(2.0);
    particles.set_emitting(false);
    particles.set_visible(false);
    particles
}

fn restart_emitter(particles: &mut Gd<GpuParticles3D>) {
    particles.set_visible(true);
    particles.restart();
    particles.set_emitting(true);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fov_depth_scale_keeps_screen_height_invariant() {
        let base_half_h = (-EMBLEM_Z_M) * (REF_FOV_DEG.to_radians() * 0.5).tan();
        for fov in [48.0_f32, 56.0, 65.0, 72.0, 78.0, 86.0] {
            let z = EMBLEM_Z_M * fov_depth_scale(fov);
            let half_h = (-z) * (fov.to_radians() * 0.5).tan();
            assert!(
                (half_h - base_half_h).abs() < 1.0e-5,
                "fov {fov}: half_h {half_h} vs {base_half_h}"
            );
        }
        assert!((fov_depth_scale(f32::NAN) - 1.0).abs() < 1.0e-5);
    }

    #[test]
    fn emitter_x_tracks_viewport_aspect_cleanly() {
        let (side_16_10, upper_16_10) = emitter_x_offsets(16.0 / 10.0);
        let (side_16_9, upper_16_9) = emitter_x_offsets(16.0 / 9.0);
        assert!(side_16_9 > side_16_10);
        assert!(upper_16_9 > upper_16_10);
        assert!(upper_16_10 < side_16_10);
    }
}
