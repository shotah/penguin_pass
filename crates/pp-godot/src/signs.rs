//! Roadside sign meshes and shaded `Label3D` layout (`docs/signs.md` S3).

use godot::classes::label_3d::DrawFlags;
use godot::classes::text_server::AutowrapMode;
use godot::classes::{Font, Label3D, Mesh, MeshInstance3D, Node3D};
use godot::obj::Gd;
use godot::prelude::*;
use pp_course::{LandmarkSide, RoadSign, SignStyle};
use pp_world::Field;

use crate::assets::Catalog;
use crate::road::flat_right;
use crate::ui_style::{self, Weight};
use crate::world::terrain::crossing_travel_spans;

/// Clearance around bridge crossings where roadside signs are omitted.
pub(crate) const CROSSING_EXCLUSION_M: f64 = 15.0;

/// Blender text-slot contract for one [`SignStyle`].
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct SignSpec {
    pub asset_id: &'static str,
    pub board_width_m: f32,
    pub board_height_m: f32,
    pub center_y_m: f32,
    pub front_face_z_m: f32,
    pub back_face_z_m: Option<f32>,
    pub max_lines: u8,
    pub ink: Color,
    pub outline: Color,
    pub outline_size: i32,
}

const WOOD_INK: Color = sign_hex(0x2D1F15);
const WOOD_OUTLINE: Color = sign_hex(0xD9C39E);
const BAMBOO_INK: Color = sign_hex(0x24201A);
const BAMBOO_OUTLINE: Color = sign_hex(0xEDE4D0);
const ROCK_INK: Color = sign_hex(0xEFE6D4);
const ROCK_OUTLINE: Color = sign_hex(0x1C2128);
const COAST_INK: Color = sign_hex(0x1E2D40);
const COAST_OUTLINE: Color = sign_hex(0xE6E2D8);
const WAYFINDER_INK: Color = sign_hex(0x1E2836);
const WAYFINDER_OUTLINE: Color = sign_hex(0xF7E8BC);

const fn sign_hex(rgb: u32) -> Color {
    Color::from_rgb(
        ((rgb >> 16) & 0xFF) as f32 / 255.0,
        ((rgb >> 8) & 0xFF) as f32 / 255.0,
        (rgb & 0xFF) as f32 / 255.0,
    )
}

const WOOD: SignSpec = SignSpec {
    asset_id: "pp_sign_wood",
    board_width_m: 1.90,
    board_height_m: 0.85,
    center_y_m: 1.85,
    front_face_z_m: 0.055,
    back_face_z_m: Some(-0.055),
    max_lines: 2,
    ink: WOOD_INK,
    outline: WOOD_OUTLINE,
    outline_size: 3,
};

const BAMBOO: SignSpec = SignSpec {
    asset_id: "pp_sign_bamboo",
    board_width_m: 1.80,
    board_height_m: 0.80,
    center_y_m: 1.85,
    front_face_z_m: 0.063,
    back_face_z_m: Some(-0.063),
    max_lines: 2,
    ink: BAMBOO_INK,
    outline: BAMBOO_OUTLINE,
    outline_size: 3,
};

const ROCK: SignSpec = SignSpec {
    asset_id: "pp_sign_rock",
    board_width_m: 1.50,
    board_height_m: 0.90,
    center_y_m: 1.45,
    front_face_z_m: 0.225,
    back_face_z_m: None,
    max_lines: 2,
    ink: ROCK_INK,
    outline: ROCK_OUTLINE,
    outline_size: 4,
};

const COAST: SignSpec = SignSpec {
    asset_id: "pp_sign_coast",
    board_width_m: 1.80,
    board_height_m: 0.80,
    center_y_m: 1.80,
    front_face_z_m: 0.057,
    back_face_z_m: Some(-0.057),
    max_lines: 2,
    ink: COAST_INK,
    outline: COAST_OUTLINE,
    outline_size: 3,
};

const WAYFINDER: SignSpec = SignSpec {
    asset_id: "pp_sign_wayfinder",
    board_width_m: 1.65,
    board_height_m: 0.50,
    center_y_m: 2.15,
    front_face_z_m: 0.120,
    back_face_z_m: Some(-0.120),
    max_lines: 2,
    ink: WAYFINDER_INK,
    outline: WAYFINDER_OUTLINE,
    outline_size: 3,
};

/// Measured glTF board contract for `style`.
#[must_use]
pub fn sign_spec(style: SignStyle) -> &'static SignSpec {
    match style {
        SignStyle::Wood => &WOOD,
        SignStyle::Bamboo => &BAMBOO,
        SignStyle::Rock => &ROCK,
        SignStyle::Coast => &COAST,
        SignStyle::Wayfinder => &WAYFINDER,
    }
}

/// Cached sign meshes from the asset catalog.
pub struct SignMeshSet {
    pub wood: Option<(Gd<Mesh>, f32)>,
    pub bamboo: Option<(Gd<Mesh>, f32)>,
    pub rock: Option<(Gd<Mesh>, f32)>,
    pub coast: Option<(Gd<Mesh>, f32)>,
    pub wayfinder: Option<(Gd<Mesh>, f32)>,
}

impl SignMeshSet {
    /// Load all five signboard meshes once from `catalog`.
    pub fn from_catalog(catalog: &Catalog) -> Self {
        Self {
            wood: mesh_entry(catalog, &WOOD),
            bamboo: mesh_entry(catalog, &BAMBOO),
            rock: mesh_entry(catalog, &ROCK),
            coast: mesh_entry(catalog, &COAST),
            wayfinder: mesh_entry(catalog, &WAYFINDER),
        }
    }

    fn mesh(&self, style: SignStyle) -> Option<&(Gd<Mesh>, f32)> {
        match style {
            SignStyle::Wood => self.wood.as_ref(),
            SignStyle::Bamboo => self.bamboo.as_ref(),
            SignStyle::Rock => self.rock.as_ref(),
            SignStyle::Coast => self.coast.as_ref(),
            SignStyle::Wayfinder => self.wayfinder.as_ref(),
        }
    }
}

fn mesh_entry(catalog: &Catalog, spec: &SignSpec) -> Option<(Gd<Mesh>, f32)> {
    catalog
        .prop(spec.asset_id)
        .map(|prop| (prop.mesh, prop.lift))
}

/// Pure-Rust label metrics before Godot refines widths.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct LabelFit {
    pub title_font_size: i32,
    pub subtitle_font_size: Option<i32>,
    pub pixel_size: f32,
    /// Metres above `center_y_m` for the title line centre.
    pub title_offset_y_m: f32,
    /// Metres below `center_y_m` for the subtitle line centre.
    pub subtitle_offset_y_m: Option<f32>,
}

const BASE_TITLE_PX: i32 = 56;
const BASE_SUBTITLE_PX: i32 = 40;
const WIDTH_MARGIN: f32 = 0.86;
const HEIGHT_MARGIN: f32 = 0.78;
const MIN_PIXEL_SIZE: f32 = 0.0015;
const MAX_PIXEL_SIZE: f32 = 0.018;
const CHAR_WIDTH_FACTOR: f32 = 0.54;
const LINE_HEIGHT_FACTOR: f32 = 1.12;
const TWO_LINE_GAP_FRAC: f32 = 0.14;

const fn two_line_gap_px() -> f32 {
    BASE_TITLE_PX as f32 * TWO_LINE_GAP_FRAC
}

/// Recentre title/subtitle offsets after `pixel_size` or font sizes change.
fn recompute_offsets(fit: &mut LabelFit) {
    let Some(sub_px) = fit.subtitle_font_size else {
        fit.title_offset_y_m = 0.0;
        fit.subtitle_offset_y_m = None;
        return;
    };
    let gap_px = two_line_gap_px();
    let line_h_title = fit.title_font_size as f32 * LINE_HEIGHT_FACTOR;
    let line_h_sub = sub_px as f32 * LINE_HEIGHT_FACTOR;
    let half = (line_h_title + gap_px + line_h_sub) * fit.pixel_size * 0.5;
    fit.title_offset_y_m = half - line_h_title * fit.pixel_size * 0.5;
    fit.subtitle_offset_y_m = Some(half - line_h_sub * fit.pixel_size * 0.5);
}

fn clamp_pixel_to_safe_box(max_w: f32, max_h: f32, w_px: f32, h_px: f32) -> f32 {
    (max_w / w_px.max(1.0))
        .min(max_h / h_px.max(1.0))
        .clamp(MIN_PIXEL_SIZE, MAX_PIXEL_SIZE)
}

/// Estimate font sizes and `pixel_size` so copy fits the board safe area.
#[must_use]
pub fn compute_label_fit(
    title: &str,
    subtitle: Option<&str>,
    board_width_m: f32,
    board_height_m: f32,
) -> LabelFit {
    let max_w = board_width_m * WIDTH_MARGIN;
    let max_h = board_height_m * HEIGHT_MARGIN;
    let subtitle_px = subtitle.map(|_| BASE_SUBTITLE_PX);
    let (w_px, h_px) = estimate_block_px(title, subtitle, BASE_TITLE_PX, subtitle_px);
    let pixel_size = clamp_pixel_to_safe_box(max_w, max_h, w_px, h_px);

    let mut fit = LabelFit {
        title_font_size: BASE_TITLE_PX,
        subtitle_font_size: subtitle_px,
        pixel_size,
        title_offset_y_m: 0.0,
        subtitle_offset_y_m: None,
    };
    recompute_offsets(&mut fit);
    fit
}

fn estimate_block_px(
    title: &str,
    subtitle: Option<&str>,
    title_px: i32,
    subtitle_px: Option<i32>,
) -> (f32, f32) {
    let title_w = estimate_line_width_px(title, title_px);
    match subtitle {
        None => (title_w, title_px as f32 * LINE_HEIGHT_FACTOR),
        Some(sub) => {
            let sub_px = subtitle_px.unwrap_or(BASE_SUBTITLE_PX);
            let sub_w = estimate_line_width_px(sub, sub_px);
            let w = title_w.max(sub_w);
            let gap_px = two_line_gap_px();
            let h =
                title_px as f32 * LINE_HEIGHT_FACTOR + gap_px + sub_px as f32 * LINE_HEIGHT_FACTOR;
            (w, h)
        }
    }
}

fn estimate_line_width_px(text: &str, font_size: i32) -> f32 {
    let chars = text.chars().count().max(1) as f32;
    chars * font_size as f32 * CHAR_WIDTH_FACTOR
}

/// Y rotation (radians) for inward toe-in on the sign root basis.
#[must_use]
pub fn toe_in_yaw_rad(side_sign: f32, yaw_deg: f32) -> f32 {
    -side_sign * yaw_deg.to_radians()
}

/// Extra Y rotation (radians) on the `Board` mesh only (`Label3D` children stay unrotated).
///
/// `pp_sign_wayfinder` is symmetric front-to-back with the arrow tip along `+X`;
/// a half-turn on the right shoulder points the arrow toward `-X` (inward).
#[must_use]
pub fn board_mesh_yaw_rad(style: SignStyle, side: LandmarkSide) -> f32 {
    if style == SignStyle::Wayfinder && side != LandmarkSide::Left {
        std::f32::consts::PI
    } else {
        0.0
    }
}

/// Spawn all course signs under `root`.
pub fn spawn_roadside_signs(
    root: &mut Gd<Node3D>,
    course: &pp_course::Course,
    meshes: &SignMeshSet,
    terrain: Option<(&Field, &pp_world::GroundPlan)>,
) {
    let theme_default = default_sign_style(course);
    let crossings = crossing_travel_spans(course);
    for (index, sign) in course.signs_in_travel_order().into_iter().enumerate() {
        if near_crossing(sign.distance_m, &crossings, course) {
            continue;
        }
        let Some((title, subtitle)) = pp_course::resolve_sign_copy(&sign, course) else {
            continue;
        };
        let style = sign.style.unwrap_or(theme_default);
        let spec = sign_spec(style);
        let Some((mesh, lift)) = meshes.mesh(style) else {
            continue;
        };
        spawn_one_sign(
            root,
            course,
            &sign,
            index,
            style,
            spec,
            mesh,
            *lift,
            &title,
            subtitle.as_deref(),
            terrain,
        );
    }
}

fn default_sign_style(course: &pp_course::Course) -> SignStyle {
    let (theme, _) = crate::theme::load_named(course.theme());
    SignStyle::from_str_opt(theme.sign_style()).unwrap_or(SignStyle::Wood)
}

#[allow(clippy::too_many_arguments)]
fn spawn_one_sign(
    root: &mut Gd<Node3D>,
    course: &pp_course::Course,
    sign: &RoadSign,
    index: usize,
    style: SignStyle,
    spec: &SignSpec,
    mesh: &Gd<Mesh>,
    lift_m: f32,
    title: &str,
    subtitle: Option<&str>,
    terrain: Option<(&Field, &pp_world::GroundPlan)>,
) {
    let distance_m = sign.distance_m;
    let position = course.position_at(distance_m);
    let tangent = course.tangent_at(distance_m);
    let flat_forward = Vector3::new(tangent[0], 0.0, tangent[2]);
    let forward = if flat_forward.length_squared() > 1.0e-8 {
        flat_forward.normalized()
    } else {
        Vector3::FORWARD
    };
    let right = flat_right(forward);
    let side_sign = match sign.side {
        LandmarkSide::Left => -1.0,
        _ => 1.0,
    };
    let lateral = sign
        .road_m
        .unwrap_or(if course.is_trail() { 4.2 } else { 4.5 });
    let x = position[0] + right.x * side_sign * lateral;
    let z = position[2] + right.z * side_sign * lateral;
    let y = terrain
        .map(|(field, _)| field.height(x, z))
        .unwrap_or(position[1]);

    let mut basis = Basis::from_cols(right, Vector3::UP, -forward);
    basis = basis.rotated(Vector3::UP, toe_in_yaw_rad(side_sign, sign.yaw_deg));
    let origin = Vector3::new(x, y, z);

    let mut node = Node3D::new_alloc();
    node.set_name(&format!("RoadSign_{index}"));
    node.set_transform(Transform3D::new(basis, origin));

    let mut instance = MeshInstance3D::new_alloc();
    instance.set_name("Board");
    instance.set_mesh(mesh);
    instance.set_position(Vector3::new(0.0, lift_m, 0.0));
    let board_yaw = board_mesh_yaw_rad(style, sign.side);
    if board_yaw != 0.0 {
        instance.set_rotation(Vector3::new(0.0, board_yaw, 0.0));
    }
    node.add_child(&instance);
    crate::world::shadows::apply(&mut instance, pp_world::ShadowKind::Prop);

    mount_face_labels(&mut node, spec, spec.front_face_z_m, 0.0, title, subtitle);

    if let Some(back_z) = spec.back_face_z_m {
        let back_copy = back_face_copy(sign, title, subtitle);
        if let Some((bt, bsub)) = back_copy {
            mount_face_labels(
                &mut node,
                spec,
                back_z,
                std::f32::consts::PI,
                &bt,
                bsub.as_deref(),
            );
        }
    }

    root.add_child(&node);
}

/// True when `distance_m` lies inside a bridge crossing exclusion band.
pub(crate) fn near_crossing(
    distance_m: f64,
    spans: &[(f64, f64)],
    course: &pp_course::Course,
) -> bool {
    let lap = course.length_m();
    let closed = course.is_closed();
    spans.iter().any(|&(start, end)| {
        let lo = start - CROSSING_EXCLUSION_M;
        let hi = end + CROSSING_EXCLUSION_M;
        if distance_m >= lo && distance_m <= hi {
            return true;
        }
        if closed && lap > 0.0 {
            if lo < 0.0 && distance_m >= lap + lo {
                return true;
            }
            if hi > lap && distance_m <= hi - lap {
                return true;
            }
        }
        false
    })
}

fn back_face_copy(
    sign: &RoadSign,
    front_title: &str,
    front_subtitle: Option<&str>,
) -> Option<(String, Option<String>)> {
    if let Some(bt) = &sign.back_title {
        return Some((bt.clone(), sign.back_subtitle.clone()));
    }
    if sign.target_distance_m.is_none() && !sign.one_way {
        return Some((front_title.to_owned(), front_subtitle.map(str::to_owned)));
    }
    None
}

fn mount_face_labels(
    node: &mut Gd<Node3D>,
    spec: &SignSpec,
    face_z: f32,
    yaw: f32,
    title: &str,
    subtitle: Option<&str>,
) {
    let mut fit = compute_label_fit(title, subtitle, spec.board_width_m, spec.board_height_m);
    refine_label_fit(
        &mut fit,
        title,
        subtitle,
        spec.board_width_m,
        spec.board_height_m,
    );

    let label_width_px = (spec.board_width_m * WIDTH_MARGIN / fit.pixel_size).clamp(120.0, 900.0);

    add_line_label(
        node,
        if yaw == 0.0 {
            "TitleFront"
        } else {
            "TitleBack"
        },
        title,
        spec.center_y_m + fit.title_offset_y_m,
        face_z,
        yaw,
        fit.title_font_size,
        fit.pixel_size,
        label_width_px,
        spec,
        Weight::Bold,
    );

    if let (Some(sub), Some(sub_off)) = (subtitle, fit.subtitle_offset_y_m) {
        let sub_px = fit.subtitle_font_size.unwrap_or(BASE_SUBTITLE_PX);
        add_line_label(
            node,
            if yaw == 0.0 {
                "SubtitleFront"
            } else {
                "SubtitleBack"
            },
            sub,
            spec.center_y_m - sub_off,
            face_z,
            yaw,
            sub_px,
            fit.pixel_size,
            label_width_px,
            spec,
            Weight::SemiBold,
        );
    }
}

fn refine_label_fit(
    fit: &mut LabelFit,
    title: &str,
    subtitle: Option<&str>,
    board_width_m: f32,
    board_height_m: f32,
) {
    let font_bold = ui_style::font_text(Weight::Bold);
    let font_sub = ui_style::font_text(Weight::SemiBold);
    let max_w = board_width_m * WIDTH_MARGIN;
    let max_h = board_height_m * HEIGHT_MARGIN;
    let w_px = measured_block_width_px(title, subtitle, fit, &font_bold, &font_sub);
    let h_px = block_height_px(fit);
    fit.pixel_size = clamp_pixel_to_safe_box(max_w, max_h, w_px, h_px);
    recompute_offsets(fit);
}

fn measured_block_width_px(
    title: &str,
    subtitle: Option<&str>,
    fit: &LabelFit,
    font_bold: &Gd<Font>,
    font_sub: &Gd<Font>,
) -> f32 {
    let title_w = font_line_width_px(font_bold, title, fit.title_font_size);
    let sub_w = subtitle.map_or(0.0, |sub| {
        let sub_px = fit.subtitle_font_size.unwrap_or(BASE_SUBTITLE_PX);
        font_line_width_px(font_sub, sub, sub_px)
    });
    title_w.max(sub_w)
}

fn block_height_px(fit: &LabelFit) -> f32 {
    match fit.subtitle_font_size {
        None => fit.title_font_size as f32 * LINE_HEIGHT_FACTOR,
        Some(sub_px) => {
            fit.title_font_size as f32 * LINE_HEIGHT_FACTOR
                + two_line_gap_px()
                + sub_px as f32 * LINE_HEIGHT_FACTOR
        }
    }
}

fn font_line_width_px(font: &Gd<Font>, text: &str, font_size: i32) -> f32 {
    font.get_string_size_ex(text).font_size(font_size).done().x
}

#[allow(clippy::too_many_arguments)]
fn add_line_label(
    parent: &mut Gd<Node3D>,
    node_name: &str,
    text: &str,
    y: f32,
    z: f32,
    yaw: f32,
    font_size: i32,
    pixel_size: f32,
    width_px: f32,
    spec: &SignSpec,
    weight: Weight,
) {
    let mut label = Label3D::new_alloc();
    label.set_name(node_name);
    label.set_text(text);
    let font = ui_style::font_text(weight);
    label.set_font(&font);
    label.set_font_size(font_size);
    label.set_pixel_size(pixel_size);
    label.set_line_spacing(-2.0);
    label.set_width(width_px);
    label.set_autowrap_mode(AutowrapMode::OFF);
    label.set_horizontal_alignment(godot::global::HorizontalAlignment::CENTER);
    label.set_vertical_alignment(godot::global::VerticalAlignment::CENTER);
    label.set_draw_flag(DrawFlags::DOUBLE_SIDED, false);
    label.set_draw_flag(DrawFlags::SHADED, true);
    label.set_position(Vector3::new(0.0, y, z));
    if yaw != 0.0 {
        label.set_rotation(Vector3::new(0.0, yaw, 0.0));
    }
    label.set_modulate(spec.ink);
    label.set_outline_modulate(spec.outline);
    label.set_outline_size(spec.outline_size);
    parent.add_child(&label);
}

#[cfg(test)]
mod tests {
    use super::*;
    use pp_course::{LandmarkSide, SignStyle};

    #[test]
    fn sign_spec_covers_every_style() {
        for style in [
            SignStyle::Wood,
            SignStyle::Bamboo,
            SignStyle::Rock,
            SignStyle::Coast,
            SignStyle::Wayfinder,
        ] {
            let spec = sign_spec(style);
            assert_eq!(spec.asset_id, sign_spec(style).asset_id);
            assert!(spec.board_width_m > 0.0);
            assert!(spec.board_height_m > 0.0);
            assert!(spec.front_face_z_m > 0.0);
            assert_eq!(spec.max_lines, 2);
        }
        assert_eq!(sign_spec(SignStyle::Wood).asset_id, "pp_sign_wood");
        assert_eq!(sign_spec(SignStyle::Rock).back_face_z_m, None);
        assert!(sign_spec(SignStyle::Coast).back_face_z_m.is_some());
    }

    fn analytical_bounds(
        fit: &LabelFit,
        board_width_m: f32,
        board_height_m: f32,
    ) -> (f32, f32, f32, f32) {
        let max_w = board_width_m * WIDTH_MARGIN;
        let max_h = board_height_m * HEIGHT_MARGIN;
        let (w_px, h_px) = estimate_block_px(
            "COL DU PINGOUIN",
            Some("2.5 KM"),
            fit.title_font_size,
            fit.subtitle_font_size,
        );
        let w_m = w_px * fit.pixel_size;
        let h_m = h_px * fit.pixel_size;
        (max_w, max_h, w_m, h_m)
    }

    #[test]
    fn compute_label_fit_short_and_long_titles() {
        let max_w = WOOD.board_width_m * WIDTH_MARGIN;
        let max_h = WOOD.board_height_m * HEIGHT_MARGIN;
        let short = compute_label_fit("PIN", None, WOOD.board_width_m, WOOD.board_height_m);
        assert!(short.pixel_size >= MIN_PIXEL_SIZE);
        assert!(short.pixel_size <= MAX_PIXEL_SIZE);
        assert!(short.subtitle_font_size.is_none());
        let (w_px, h_px) =
            estimate_block_px("PIN", None, short.title_font_size, short.subtitle_font_size);
        let w_m = w_px * short.pixel_size;
        let h_m = h_px * short.pixel_size;
        assert!(w_m <= max_w + 0.02);
        assert!(h_m <= max_h + 0.02);
        assert!(
            w_m / max_w >= 0.85 || h_m / max_h >= 0.85,
            "short copy should fill the board, not sit tiny"
        );

        let long_title = "A".repeat(28);
        let long = compute_label_fit(
            &long_title,
            None,
            WAYFINDER.board_width_m,
            WAYFINDER.board_height_m,
        );
        assert!(long.pixel_size <= MAX_PIXEL_SIZE);
        assert_eq!(long.title_font_size, BASE_TITLE_PX);
        let max_w_long = WAYFINDER.board_width_m * WIDTH_MARGIN;
        let max_h_long = WAYFINDER.board_height_m * HEIGHT_MARGIN;
        let (w_px, h_px) = estimate_block_px(
            &long_title,
            None,
            long.title_font_size,
            long.subtitle_font_size,
        );
        let w_m = w_px * long.pixel_size;
        let h_m = h_px * long.pixel_size;
        assert!(w_m <= max_w_long + 0.02);
        assert!(h_m <= max_h_long + 0.02);

        for spec in [&WOOD, &BAMBOO, &ROCK, &COAST, &WAYFINDER] {
            let pair = compute_label_fit(
                "COL DU PINGOUIN",
                Some("2.5 KM"),
                spec.board_width_m,
                spec.board_height_m,
            );
            assert!(pair.subtitle_font_size.is_some());
            assert!(pair.subtitle_offset_y_m.is_some());
            assert!(
                pair.title_offset_y_m + pair.subtitle_offset_y_m.unwrap() > 0.12,
                "title and subtitle should not overlap vertically"
            );
            let (max_w, max_h, w_m, h_m) =
                analytical_bounds(&pair, spec.board_width_m, spec.board_height_m);
            assert!(w_m <= max_w + 0.02);
            assert!(h_m <= max_h + 0.02);
            assert!(
                w_m / max_w >= 0.85 || h_m / max_h >= 0.85,
                "typical two-line copy should hug the safe area on at least one axis"
            );
        }
    }

    #[test]
    fn wayfinder_arrow_points_inward_by_side() {
        assert_eq!(
            board_mesh_yaw_rad(SignStyle::Wayfinder, LandmarkSide::Right),
            std::f32::consts::PI
        );
        assert_eq!(
            board_mesh_yaw_rad(SignStyle::Wayfinder, LandmarkSide::Left),
            0.0
        );
        assert_eq!(
            board_mesh_yaw_rad(SignStyle::Wood, LandmarkSide::Right),
            0.0
        );
        assert_eq!(
            board_mesh_yaw_rad(SignStyle::Coast, LandmarkSide::Left),
            0.0
        );
    }

    #[test]
    fn toe_in_yaw_faces_centerline() {
        let yaw = 12.0;
        let right_x = toe_in_yaw_rad(1.0, yaw).sin();
        let left_x = toe_in_yaw_rad(-1.0, yaw).sin();
        assert!(right_x < 0.0, "right shoulder should toe toward −X");
        assert!(left_x > 0.0, "left shoulder should toe toward +X");
        assert!((right_x.abs() - left_x.abs()).abs() < 1.0e-5);
    }
}
