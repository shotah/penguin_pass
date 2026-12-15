# SPDX-License-Identifier: CC0-1.0
"""Targeted visual rework of pp_willow_1:
Graceful Leaning Riverbank Weeping Willow (Studio Ghibli / travel-poster matte style).

Outputs:
- godot/assets/penguin-pass/textures/willow_1_bark.png (512x512 seamless calm matte willow bark)
- godot/assets/penguin-pass/textures/willow_1_foliage.png (512x512 seamless calm matte sage-willow foliage)
- godot/assets/penguin-pass/models/pp_willow_1.gltf (+ pp_willow_1.bin)
- tools/models/previews/pp_willow_1.png (3-panel: side lean + 3/4 hero + 28-deg riverbank slope test)

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_willow_1.py"
"""

from __future__ import annotations

import json
import math
import os
import struct

import bmesh
import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_willow_1"
BARK_TEX_NAME = "willow_1_bark.png"
FOLIAGE_TEX_NAME = "willow_1_foliage.png"
TEX_SIZE = 512
ROOT_DEPTH_Z = -2.20  # Buried riverbank root buttress anchor depth (m)


# ---------------------------------------------------------------------------
# Math & deterministic noise helpers
# ---------------------------------------------------------------------------


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(x: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + seed * 311.7) * 43758.5453123)


def srgb_to_lin(c: float) -> float:
    c = clamp(c, 0.0, 1.0)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_linear_rgba(hex_str: str) -> tuple[float, float, float, float]:
    h = hex_str.lstrip("#")
    r = int(h[0:2], 16) / 255.0
    g = int(h[2:4], 16) / 255.0
    b = int(h[4:6], 16) / 255.0
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def smooth_step(edge0: float, edge1: float, x: float) -> float:
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def ortho_frame(tangent: Vector) -> tuple[Vector, Vector]:
    t = tangent.normalized()
    ref = Vector((0.0, 1.0, 0.0)) if abs(t.y) < 0.85 else Vector((1.0, 0.0, 0.0))
    u = t.cross(ref).normalized()
    v = t.cross(u).normalized()
    return u, v


def eval_cubic(p0: Vector, p1: Vector, p2: Vector, p3: Vector, t: float) -> Vector:
    mt = 1.0 - t
    return (
        p0 * (mt * mt * mt)
        + p1 * (3.0 * mt * mt * t)
        + p2 * (3.0 * mt * t * t)
        + p3 * (t * t * t)
    )


def eval_cubic_deriv(p0: Vector, p1: Vector, p2: Vector, p3: Vector, t: float) -> Vector:
    mt = 1.0 - t
    return (
        (p1 - p0) * (3.0 * mt * mt)
        + (p2 - p1) * (6.0 * mt * t)
        + (p3 - p2) * (3.0 * t * t)
    )


# ---------------------------------------------------------------------------
# Seamless 512x512 calm matte procedural textures (sRGB luma 0.18..0.88)
# ---------------------------------------------------------------------------


def _periodic_value_noise_2d(
    u: np.ndarray,
    v: np.ndarray,
    px: int,
    py: int,
    seed: int,
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    grid = rng.random((py, px), dtype=np.float32)

    x = (u * px) % px
    y = (v * py) % py
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)

    x0 = ix % px
    x1 = (ix + 1) % px
    y0 = iy % py
    y1 = (iy + 1) % py

    a = grid[y0, x0]
    b = grid[y0, x1]
    c = grid[y1, x0]
    d = grid[y1, x1]
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _fbm_periodic_2d(
    u: np.ndarray,
    v: np.ndarray,
    fx: int,
    fy: int,
    octaves: int,
    seed: int,
) -> np.ndarray:
    val = np.zeros_like(u, dtype=np.float32)
    amp = 0.5
    norm = 0.0
    for oi in range(octaves):
        val += amp * _periodic_value_noise_2d(u, v, fx * (1 << oi), fy * (1 << oi), seed + oi * 37)
        norm += amp
        amp *= 0.5
    return val / norm


def _save_srgb_png(rgb: np.ndarray, filepath: str) -> dict:
    """Save (H, W, 3) float32 sRGB array in [0, 1] as a PNG via Blender."""
    rgb = np.clip(rgb, 0.0, 1.0).astype(np.float32)
    h, w, _ = rgb.shape
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]

    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = rgb
    img = bpy.data.images.new(os.path.basename(filepath), w, h, alpha=False)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(rgba.ravel())
    img.file_format = "PNG"
    img.filepath_raw = filepath
    img.save()
    bpy.data.images.remove(img)
    return {
        "path": filepath,
        "luma_min": round(float(luma.min()), 4),
        "luma_max": round(float(luma.max()), 4),
        "luma_mean": round(float(luma.mean()), 4),
    }


def generate_willow_bark_texture(filepath: str) -> dict:
    """512x512 seamless calm weathered grey-brown vertical willow bark grain.
    Low-contrast, natural matte travel-poster bark (zero high-contrast stripes or plaid).
    """
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float32)
    u, v = np.meshgrid(lin, lin)

    # Gentle organic meandering of vertical bark fibers
    warp = (_fbm_periodic_2d(u, v, 3, 2, 2, seed=101) - 0.5) * 0.045
    uw = (u + warp) % 1.0

    # Soft, low-contrast vertical bark ridges & weathered plates (no harsh sine bands)
    broad_grain = _fbm_periodic_2d(uw, v, 10, 3, 3, seed=113)
    fine_fiber = _fbm_periodic_2d(uw, v, 22, 5, 2, seed=127)
    macro_tone = _fbm_periodic_2d(u, v, 4, 3, 2, seed=139)

    height = np.clip(0.54 * broad_grain + 0.28 * fine_fiber + 0.18 * macro_tone, 0.0, 1.0)
    # Soften contrast so bark reads calm and sculptural like pp_broadleaf_new.png
    height = 0.18 + 0.64 * height

    # Calm weathered grey-brown willow bark palette
    c_furrow = np.array([0.30, 0.25, 0.21], dtype=np.float32)
    c_mid = np.array([0.42, 0.36, 0.30], dtype=np.float32)
    c_ridge = np.array([0.52, 0.45, 0.38], dtype=np.float32)
    c_moss = np.array([0.36, 0.43, 0.31], dtype=np.float32)

    t1 = np.clip(height * 2.0, 0.0, 1.0)[..., None]
    t2 = np.clip((height - 0.5) * 2.0, 0.0, 1.0)[..., None]
    rgb = np.where(
        height[..., None] < 0.5,
        c_furrow * (1.0 - t1) + c_mid * t1,
        c_mid * (1.0 - t2) + c_ridge * t2,
    )

    # Very subtle muted riverside moss hint in select low-frequency patches
    moss_mask = (
        np.clip((0.44 - broad_grain) * 1.8, 0.0, 1.0)
        * np.clip(_fbm_periodic_2d(u, v, 4, 3, 2, seed=151) - 0.48, 0.0, 1.0)
        * 0.9
    )
    moss_mask = np.clip(moss_mask, 0.0, 0.24)[..., None]
    rgb = rgb * (1.0 - moss_mask) + c_moss * moss_mask

    return _save_srgb_png(rgb, filepath)


def generate_willow_foliage_texture(filepath: str) -> dict:
    """512x512 seamless calm, painterly matte sage-willow leaf-cluster texture.
    Matches foliage_broadleaf.png's gentle low-contrast organic gouache dappling
    with ZERO loud stripes, zebra lines, or noisy strokes so smooth lighting and
    COLOR_0 shading carry the cascading willow form.
    """
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float32)
    u, v = np.meshgrid(lin, lin)

    # Low-frequency painterly gouache leaf dappling (calm, seamless in U and V)
    macro = _fbm_periodic_2d(u, v, 4, 4, 2, seed=211)
    dab = _fbm_periodic_2d(u, v, 10, 8, 2, seed=241)
    # Very gentle soft vertical foliage drift (barely perceptible, never striped)
    soft_drift = _fbm_periodic_2d(u, v, 14, 5, 2, seed=277)

    # Smooth vertical value lift from shaded underside to sunlit top
    vert_grad = np.clip((v - 0.06) / 0.88, 0.0, 1.0)
    vert_grad = vert_grad * vert_grad * (3.0 - 2.0 * vert_grad)

    tone = np.clip(
        0.30
        + 0.36 * vert_grad
        + (macro - 0.5) * 0.26
        + (dab - 0.5) * 0.14
        + (soft_drift - 0.5) * 0.08,
        0.0,
        1.0,
    )

    # Calm travel-poster weeping willow palette:
    # cool river-moss shadow -> velvety sage-willow -> warm sunlit celadon-willow
    c_moss = np.array([0.29, 0.46, 0.29], dtype=np.float32)
    c_sage = np.array([0.42, 0.59, 0.33], dtype=np.float32)
    c_sun = np.array([0.55, 0.70, 0.40], dtype=np.float32)

    t1 = np.clip(tone / 0.50, 0.0, 1.0)[..., None]
    t2 = np.clip((tone - 0.50) / 0.50, 0.0, 1.0)[..., None]
    rgb = np.where(
        tone[..., None] < 0.50,
        c_moss * (1.0 - t1) + c_sage * t1,
        c_sage * (1.0 - t2) + c_sun * t2,
    )

    return _save_srgb_png(rgb, filepath)


# ---------------------------------------------------------------------------
# Smooth vertex color (sRGB values -> exported linear COLOR_0 >= 0.27)
# ---------------------------------------------------------------------------


def bark_vertex_color(pos: Vector, normal: Vector) -> tuple[float, float, float, float]:
    """Smooth sunlit-vs-shaded AO for willow bark in sRGB (>= 0.58 -> linear >= 0.29)."""
    sun_dir = Vector((0.45, -0.35, 0.82)).normalized()
    sun_dot = clamp(normal.dot(sun_dir), -1.0, 1.0)
    height_t = smooth_step(-1.8, 6.5, pos.z)
    v = 0.64 + 0.16 * height_t + 0.14 * (0.5 + 0.5 * sun_dot)
    v = clamp(v, 0.60, 0.96)
    r = clamp(v * 1.01, 0.59, 0.96)
    g = clamp(v * 1.00, 0.59, 0.96)
    b = clamp(v * 0.96, 0.58, 0.94)
    return (r, g, b, 1.0)


def foliage_vertex_color(
    pos: Vector,
    normal: Vector,
    tier: str,
    cascade_v: float = 0.5,
) -> tuple[float, float, float, float]:
    """Smooth continuous travel-poster shading for willow foliage (sRGB >= 0.58).
    Lets smooth lighting and warm sunlit tops / cool river-moss undersides carry the form.
    """
    sun_dir = Vector((0.42, -0.32, 0.85)).normalized()
    sun_dot = clamp(normal.dot(sun_dir), -1.0, 1.0)
    up_dot = clamp(normal.z, -1.0, 1.0)
    height_t = smooth_step(2.4, 10.6, pos.z)

    if tier == "crown":
        val = 0.76 + 0.10 * height_t + 0.10 * (0.5 + 0.5 * sun_dot) + 0.08 * (0.5 + 0.5 * up_dot)
        val = clamp(val, 0.64, 1.00)
        warm = clamp(0.55 * height_t + 0.45 * max(0.0, sun_dot), 0.0, 1.0)
        r = clamp(val * (0.96 + 0.07 * warm), 0.62, 1.00)
        g = clamp(val * (1.01 + 0.02 * warm), 0.65, 1.00)
        b = clamp(val * (0.93 - 0.05 * warm), 0.60, 0.96)
    elif tier == "shoulder":
        val = (
            0.69
            + 0.10 * height_t
            + 0.11 * (0.5 + 0.5 * sun_dot)
            + 0.09 * (0.5 + 0.5 * up_dot)
            + 0.04 * cascade_v
        )
        val = clamp(val, 0.61, 0.98)
        warm = clamp(0.45 * height_t + 0.55 * max(0.0, sun_dot), 0.0, 1.0)
        r = clamp(val * (0.94 + 0.08 * warm), 0.60, 0.99)
        g = clamp(val * (1.01 + 0.02 * warm), 0.63, 1.00)
        b = clamp(val * (0.95 - 0.04 * warm), 0.60, 0.95)
    elif tier == "veil":
        val = (
            0.66
            + 0.09 * height_t
            + 0.12 * (0.5 + 0.5 * sun_dot)
            + 0.08 * (0.5 + 0.5 * up_dot)
            + 0.05 * cascade_v
        )
        val = clamp(val, 0.59, 0.96)
        warm = clamp(0.38 * height_t + 0.62 * max(0.0, sun_dot), 0.0, 1.0)
        r = clamp(val * (0.93 + 0.08 * warm), 0.59, 0.97)
        g = clamp(val * (1.01 + 0.02 * warm), 0.62, 0.98)
        b = clamp(val * (0.96 - 0.04 * warm), 0.59, 0.94)
    else:  # 'inner' cool shaded river-moss depth cushions
        val = 0.58 + 0.06 * height_t + 0.07 * (0.5 + 0.5 * sun_dot) + 0.03 * cascade_v
        val = clamp(val, 0.58, 0.78)
        r = clamp(val * 0.92, 0.57, 0.74)
        g = clamp(val * 1.01, 0.60, 0.80)
        b = clamp(val * 0.99, 0.59, 0.78)
    return (r, g, b, 1.0)


# ---------------------------------------------------------------------------
# BMesh builders
# ---------------------------------------------------------------------------


def _set_face_props(
    bm: bmesh.types.BMesh,
    faces: list[bmesh.types.BMFace],
    mat_idx: int,
    uv_layer,
    col_layer,
    uv_map: dict[int, tuple[float, float]],
    col_fn,
) -> None:
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    for f in faces:
        for loop in f.loops:
            v = loop.vert
            loop[uv_layer].uv = uv_map.get(v.index, (0.5, 0.5))
            n = v.normal if v.normal.length > 1e-6 else f.normal
            loop[col_layer] = col_fn(v.co, n)


def add_branch_tube(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    p0: Vector,
    p1: Vector,
    p2: Vector,
    p3: Vector,
    r_start: float,
    r_end: float,
    n_sides: int = 7,
    n_steps: int = 6,
) -> list[Vector]:
    rings: list[list[bmesh.types.BMVert]] = []
    uvs: dict[bmesh.types.BMVert, tuple[float, float]] = {}
    centers: list[Vector] = []

    for i in range(n_steps + 1):
        t = i / n_steps
        c = eval_cubic(p0, p1, p2, p3, t)
        centers.append(c)
        tang = eval_cubic_deriv(p0, p1, p2, p3, t)
        if tang.length < 1e-6:
            tang = Vector((0.0, 0.0, 1.0))
        u_ax, v_ax = ortho_frame(tang)
        r = r_start * ((1.0 - t) ** 0.72) + r_end * t
        ring: list[bmesh.types.BMVert] = []
        for si in range(n_sides):
            ang = math.tau * si / n_sides
            flute = 1.0 + 0.04 * math.cos(3.0 * ang + 2.0 * t)
            pt = c + (u_ax * math.cos(ang) + v_ax * math.sin(ang)) * (r * flute)
            v = bm.verts.new(pt)
            ring.append(v)
            uvs[v] = (si / n_sides, t * 2.0)
        rings.append(ring)

    faces: list[bmesh.types.BMFace] = []
    for i in range(len(rings) - 1):
        r0 = rings[i]
        r1 = rings[i + 1]
        for si in range(n_sides):
            sn = (si + 1) % n_sides
            faces.append(bm.faces.new((r0[si], r0[sn], r1[sn], r1[si])))

    c0 = bm.verts.new(p0)
    c1 = bm.verts.new(p3 + eval_cubic_deriv(p0, p1, p2, p3, 1.0).normalized() * (r_end * 0.5))
    uvs[c0] = (0.5, 0.0)
    uvs[c1] = (0.5, 2.0)
    for si in range(n_sides):
        sn = (si + 1) % n_sides
        faces.append(bm.faces.new((rings[0][sn], rings[0][si], c0)))
        faces.append(bm.faces.new((rings[-1][si], rings[-1][sn], c1)))

    bm.verts.index_update()
    uv_map = {v.index: uv for v, uv in uvs.items()}
    _set_face_props(bm, faces, mat_idx, uv_layer, col_layer, uv_map, bark_vertex_color)
    return centers


def add_trunk_roots_and_boughs(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
) -> tuple[Vector, list[list[Vector]]]:
    """Build a graceful leaning riverbank trunk (~10.5 m tree), 6 smooth flaring root
    buttresses buried cleanly to Z = -2.20 m, plus overarching primary & secondary boughs.
    """
    n_sides = 10
    spine_pts = [
        (Vector((-0.05, 0.00, ROOT_DEPTH_Z)), 0.98, 0.00),
        (Vector((-0.03, 0.01, -1.25)), 0.86, 0.14),
        (Vector((-0.01, 0.01, -0.35)), 0.74, 0.26),
        (Vector((0.04, 0.02, 0.35)), 0.68, 0.36),
        (Vector((0.26, 0.05, 1.25)), 0.57, 0.48),
        (Vector((0.58, 0.08, 2.25)), 0.50, 0.60),
        (Vector((0.92, 0.12, 3.20)), 0.44, 0.72),  # Main fork hub
        (Vector((1.20, 0.16, 4.55)), 0.33, 0.82),  # Seamless continuation into high arch
        (Vector((1.50, 0.22, 6.20)), 0.22, 0.92),
        (Vector((1.85, 0.26, 7.95)), 0.11, 1.00),
    ]
    fork = Vector((0.92, 0.12, 3.20))

    rings: list[list[bmesh.types.BMVert]] = []
    uv_lookup: dict[bmesh.types.BMVert, tuple[float, float]] = {}

    for ri, (center, base_r, t) in enumerate(spine_pts):
        if ri == 0:
            tang = (spine_pts[1][0] - center).normalized()
        elif ri == len(spine_pts) - 1:
            tang = (center - spine_pts[ri - 1][0]).normalized()
        else:
            tang = (spine_pts[ri + 1][0] - spine_pts[ri - 1][0]).normalized()

        blend_t = smooth_step(0.18, 0.52, t)
        blended_tang = (Vector((0.0, 0.0, 1.0)) * (1.0 - blend_t) + tang * blend_t).normalized()
        u_ax, v_ax = ortho_frame(blended_tang)

        twist = 0.42 * t
        ring_verts: list[bmesh.types.BMVert] = []
        for si in range(n_sides):
            ang = math.tau * si / n_sides + twist
            flute_amp = 0.09 * (1.0 - 0.55 * smooth_step(0.0, 4.5, center.z))
            flute = 1.0 + flute_amp * math.cos(5.0 * (ang - twist * 0.5))
            gnarl = 1.0 + 0.03 * math.sin(3.0 * ang + 2.4 * t)
            r = base_r * flute * gnarl
            pt = center + (u_ax * math.cos(ang) + v_ax * math.sin(ang)) * r
            if ri == 0:
                pt.z = ROOT_DEPTH_Z
            v = bm.verts.new(pt)
            ring_verts.append(v)
            uv_lookup[v] = (si / n_sides * 1.4, (center.z - ROOT_DEPTH_Z) * 0.34)
        rings.append(ring_verts)

    trunk_faces: list[bmesh.types.BMFace] = []
    for ri in range(len(rings) - 1):
        r0 = rings[ri]
        r1 = rings[ri + 1]
        for si in range(n_sides):
            sn = (si + 1) % n_sides
            trunk_faces.append(bm.faces.new((r0[si], r0[sn], r1[sn], r1[si])))

    bot_center = bm.verts.new(Vector((spine_pts[0][0].x, spine_pts[0][0].y, ROOT_DEPTH_Z)))
    top_center = bm.verts.new(spine_pts[-1][0] + Vector((0.05, 0.0, 0.12)))
    uv_lookup[bot_center] = (0.5, 0.0)
    uv_lookup[top_center] = (0.5, 3.6)
    for si in range(n_sides):
        sn = (si + 1) % n_sides
        trunk_faces.append(bm.faces.new((rings[0][sn], rings[0][si], bot_center)))
        trunk_faces.append(bm.faces.new((rings[-1][si], rings[-1][sn], top_center)))

    bm.verts.index_update()
    uv_map = {v.index: uv for v, uv in uv_lookup.items()}
    _set_face_props(bm, trunk_faces, mat_idx, uv_layer, col_layer, uv_map, bark_vertex_color)

    # 6 smooth flaring riverbank root buttresses buried cleanly to Z = -2.20 m
    buttress_specs = [
        (162.0, 1.38, 1.70, 1.40, 0.35),  # Uphill anchor (-X, +Y)
        (206.0, 1.34, 1.66, 1.35, 0.34),  # Uphill anchor (-X, -Y)
        (108.0, 1.18, 1.46, 1.20, 0.31),  # Side bank (+Y)
        (256.0, 1.16, 1.44, 1.16, 0.31),  # Side bank (-Y)
        (36.0, 1.12, 1.40, 1.12, 0.29),   # River-side knee (+X, +Y)
        (322.0, 1.10, 1.38, 1.08, 0.29),  # River-side knee (+X, -Y)
    ]

    for ang_deg, r_gnd, r_bot, z_top, width in buttress_specs:
        ang = math.radians(ang_deg)
        dir_xy = Vector((math.cos(ang), math.sin(ang), 0.0))
        side_xy = Vector((-math.sin(ang), math.cos(ang), 0.0))

        z_levels = [z_top, z_top * 0.52, 0.20, -0.45, -1.35, ROOT_DEPTH_Z]
        n_seg = 6
        b_rings: list[list[bmesh.types.BMVert]] = []
        b_uvs: dict[bmesh.types.BMVert, tuple[float, float]] = {}

        for bi, zv in enumerate(z_levels):
            bt = bi / (len(z_levels) - 1)
            t_tr = clamp((zv - ROOT_DEPTH_Z) / (3.20 - ROOT_DEPTH_Z), 0.0, 1.0)
            tr_x = -0.05 + 0.97 * (t_tr ** 1.7)
            tr_y = 0.12 * (t_tr ** 1.5)
            tr_xy = Vector((tr_x, tr_y, 0.0))

            if zv >= 0.0:
                frac = 1.0 - zv / max(z_top, 0.1)
                outer_r = 0.42 + (r_gnd - 0.42) * (frac ** 1.40)
            else:
                depth_f = clamp(-zv / (-ROOT_DEPTH_Z), 0.0, 1.0)
                outer_r = r_gnd + (r_bot - r_gnd) * (depth_f ** 0.85)

            inner_r = 0.08
            mid_r = 0.5 * (inner_r + outer_r)
            half_radial = 0.5 * (outer_r - inner_r)
            half_w = width * (0.46 + 0.62 * bt)
            center_xy = tr_xy + dir_xy * mid_r

            ring: list[bmesh.types.BMVert] = []
            for si in range(n_seg):
                a = math.tau * si / n_seg
                pt = (
                    center_xy
                    + dir_xy * (math.cos(a) * half_radial)
                    + side_xy * (math.sin(a) * half_w)
                    + Vector((0.0, 0.0, zv))
                )
                if bi == len(z_levels) - 1:
                    pt.z = ROOT_DEPTH_Z
                v = bm.verts.new(pt)
                ring.append(v)
                b_uvs[v] = (si / n_seg, (zv - ROOT_DEPTH_Z) * 0.40)
            b_rings.append(ring)

        b_faces: list[bmesh.types.BMFace] = []
        for bi in range(len(b_rings) - 1):
            r0 = b_rings[bi]
            r1 = b_rings[bi + 1]
            for si in range(n_seg):
                sn = (si + 1) % n_seg
                b_faces.append(bm.faces.new((r0[si], r0[sn], r1[sn], r1[si])))

        top_c_pt = sum((v.co for v in b_rings[0]), Vector()) / n_seg + Vector((0.0, 0.0, 0.07))
        bot_c_pt = sum((v.co for v in b_rings[-1]), Vector()) / n_seg
        bot_c_pt.z = ROOT_DEPTH_Z
        tc = bm.verts.new(top_c_pt)
        bc = bm.verts.new(bot_c_pt)
        b_uvs[tc] = (0.5, 1.3)
        b_uvs[bc] = (0.5, 0.0)
        for si in range(n_seg):
            sn = (si + 1) % n_seg
            b_faces.append(bm.faces.new((b_rings[0][sn], b_rings[0][si], tc)))
            b_faces.append(bm.faces.new((b_rings[-1][si], b_rings[-1][sn], bc)))

        bm.verts.index_update()
        b_uv_map = {v.index: uv for v, uv in b_uvs.items()}
        _set_face_props(bm, b_faces, mat_idx, uv_layer, col_layer, b_uv_map, bark_vertex_color)

    # 4 overarching primary boughs emerging smoothly from inside the trunk fork
    primary_specs = [
        # Hero River-Reach Bough (+X, slight +Y)
        (
            Vector((-0.10, 0.02, -0.45)),
            Vector((0.80, 0.30, 1.90)),
            Vector((2.25, 0.80, 3.60)),
            Vector((3.20, 0.90, 2.95)),
            0.33,
            0.09,
        ),
        # Forward-River Arch (+X, -Y)
        (
            Vector((-0.10, -0.04, -0.40)),
            Vector((0.68, -0.58, 1.80)),
            Vector((1.88, -1.48, 3.30)),
            Vector((2.65, -1.75, 2.75)),
            0.30,
            0.08,
        ),
        # Mid-Left Bank Bough (-X, +Y)
        (
            Vector((-0.12, 0.04, -0.35)),
            Vector((-0.52, 0.82, 2.05)),
            Vector((-1.62, 2.00, 3.75)),
            Vector((-2.35, 2.50, 3.00)),
            0.29,
            0.08,
        ),
        # Counterbalance Back-Bank Bough (-X, -Y)
        (
            Vector((-0.12, -0.04, -0.42)),
            Vector((-0.72, -0.55, 1.80)),
            Vector((-1.95, -1.52, 3.30)),
            Vector((-2.60, -1.92, 2.65)),
            0.28,
            0.08,
        ),
    ]

    bough_pts: list[list[Vector]] = []
    for o0, o1, o2, o3, rs, re in primary_specs:
        pts = add_branch_tube(
            bm, uv_layer, col_layer, mat_idx,
            fork + o0, fork + o1, fork + o2, fork + o3,
            r_start=rs, r_end=re, n_sides=7, n_steps=6,
        )
        bough_pts.append(pts)

    # 4 secondary arching sub-limbs tucked naturally inside the weeping canopy
    secondary_specs = [
        (bough_pts[0][2], Vector((0.80, -0.42, 1.08)), Vector((1.30, -0.65, 0.85)), 0.16, 0.06),
        (bough_pts[1][3], Vector((0.60, -0.60, 0.90)), Vector((1.05, -0.95, 0.55)), 0.14, 0.05),
        (bough_pts[2][3], Vector((-0.50, 0.60, 0.98)), Vector((-0.95, 1.05, 0.60)), 0.14, 0.05),
        (bough_pts[3][3], Vector((-0.48, -0.56, 0.95)), Vector((-0.90, -0.95, 0.55)), 0.14, 0.05),
    ]
    for start, d1, d2, rs, re in secondary_specs:
        add_branch_tube(
            bm, uv_layer, col_layer, mat_idx,
            start, start + d1 * 0.55, start + d1, start + d2,
            r_start=rs, r_end=re, n_sides=5, n_steps=4,
        )

    return fork, bough_pts


def add_crown_cushion(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    center: Vector,
    rx: float,
    ry: float,
    rz: float,
    seed: float,
    tier: str = "crown",
) -> None:
    """Build a soft, overarching Ghibli-style willow crown cushion (12 sides x 5 rings,
    120 tris): broad sunlit umbrella dome with gently billowing lobes and a softly
    draping perimeter shoulder that flows seamlessly into the weeping cascades below.
    """
    n_sides = 12
    profile = [
        (0.18, 0.50, 0.91),
        (0.40, 0.88, 0.56),
        (0.64, 1.05, 0.06),
        (0.84, 0.96, -0.46),
        (0.95, 0.60, -0.80),
    ]

    p1 = hash1(seed, 1.7) * math.tau
    p2 = hash1(seed, 3.1) * math.tau

    rings: list[list[bmesh.types.BMVert]] = []
    uvs: dict[bmesh.types.BMVert, tuple[float, float]] = {}

    for pf, r_sc, z_sc in profile:
        ring: list[bmesh.types.BMVert] = []
        for si in range(n_sides):
            ang = math.tau * si / n_sides
            lobe = (
                1.0
                + 0.09 * math.cos(3.0 * ang + p1)
                + 0.06 * math.sin(5.0 * ang + p2)
            )
            # Soft overhanging skirt droop around the lower rim
            droop = -0.14 * max(0.0, pf - 0.52) * (0.75 + 0.25 * math.cos(3.0 * ang + p1))
            x = center.x + math.cos(ang) * rx * r_sc * lobe
            y = center.y + math.sin(ang) * ry * r_sc * lobe
            z = center.z + (z_sc + droop) * rz
            v = bm.verts.new(Vector((x, y, z)))
            ring.append(v)
            u_coord = 0.06 + 0.88 * (si / n_sides)
            v_coord = 0.08 + 0.84 * (1.0 - pf)
            uvs[v] = (u_coord, v_coord)
        rings.append(ring)

    faces: list[bmesh.types.BMFace] = []
    for ri in range(len(rings) - 1):
        r0 = rings[ri]
        r1 = rings[ri + 1]
        for si in range(n_sides):
            sn = (si + 1) % n_sides
            faces.append(bm.faces.new((r0[si], r0[sn], r1[sn], r1[si])))

    top_v = bm.verts.new(center + Vector((0.0, 0.0, rz)))
    bot_v = bm.verts.new(center + Vector((0.0, 0.0, -0.88 * rz)))
    uvs[top_v] = (0.5, 0.94)
    uvs[bot_v] = (0.5, 0.08)
    for si in range(n_sides):
        sn = (si + 1) % n_sides
        faces.append(bm.faces.new((rings[0][sn], rings[0][si], top_v)))
        faces.append(bm.faces.new((rings[-1][si], rings[-1][sn], bot_v)))

    bm.verts.index_update()
    uv_map = {v.index: uv for v, uv in uvs.items()}
    _set_face_props(
        bm,
        faces,
        mat_idx,
        uv_layer,
        col_layer,
        uv_map,
        lambda pos, n: foliage_vertex_color(pos, n, tier=tier, cascade_v=0.88),
    )


def add_weeping_cascade(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    anchor: Vector,
    length: float,
    thick_r: float,
    width_t: float,
    arch_out: float,
    sway_vec: Vector,
    yaw: float,
    seed: float,
    tier: str,
    n_sides: int = 8,
    detailed: bool = True,
) -> None:
    """Build a softly sculpted, billowing weeping-bough cascade skirt / veil cushion.
    Starts tucked smoothly into the overarching crown, arcs outward like a gentle
    waterfall of foliage, and finishes in a broad, softly rounded scalloped hem
    (NEVER a sharp spiky cone, jagged notch, or rigid vertical sausage!).
    """
    if detailed:
        # 5 rings: lush billowing shoulder + graceful draping skirt + clean rounded hem
        profile = [
            (0.10, 0.76, 0.74, 0.08),
            (0.32, 1.05, 1.00, -0.18),
            (0.58, 0.98, 0.84, -0.52),
            (0.82, 0.76, 0.58, -0.82),
            (0.94, 0.42, 0.32, -0.95),
        ]
    else:
        # 4 rings: clean airy weeping veil swag with softly rounded underside
        profile = [
            (0.12, 0.78, 0.76, 0.06),
            (0.38, 1.02, 0.94, -0.26),
            (0.72, 0.80, 0.62, -0.70),
            (0.92, 0.44, 0.34, -0.94),
        ]

    cy, sy = math.cos(yaw), math.sin(yaw)
    out_xy = Vector((cy, sy, 0.0))
    p1 = hash1(seed, 2.3) * math.tau
    p2 = hash1(seed, 5.7) * math.tau
    u_off = hash1(seed, 8.9) * 0.5

    rings: list[list[bmesh.types.BMVert]] = []
    uvs: dict[bmesh.types.BMVert, tuple[float, float]] = {}

    for ri, (s, w_sc, t_sc, z_frac) in enumerate(profile):
        z = anchor.z + z_frac * length
        # Smooth waterfall weeping arc: spills outward over the bough shoulder, then drapes down
        out_bow = arch_out * math.sin(s * math.pi * 0.78)
        cx = anchor.x + out_xy.x * out_bow + sway_vec.x * (s ** 1.35)
        cy_pos = anchor.y + out_xy.y * out_bow + sway_vec.y * (s ** 1.35)

        ring: list[bmesh.types.BMVert] = []
        # Scallop wave peaks on the lower skirt (s ~ 0.6..0.82) and settles smoothly before the cap
        scallop_env = smooth_step(0.32, 0.75, s) * (1.0 - smooth_step(0.84, 0.96, s))
        for si in range(n_sides):
            ang = math.tau * si / n_sides
            ca, sa = math.cos(ang), math.sin(ang)

            # Soft billowing pillow lobes (organic cushion fullness, zero spiky pleats)
            lobe = 1.0 + 0.08 * math.cos(2.0 * ang + p1) + 0.05 * math.sin(3.0 * ang + p2)

            # Gently concave inner face so cascades hug the canopy naturally while bulging outward
            outer_bulge = 1.12 if ca > 0.0 else 0.84
            lx = ca * thick_r * t_sc * lobe * outer_bulge
            ly = sa * width_t * w_sc * lobe

            wx = cx + lx * cy - ly * sy
            wy = cy_pos + lx * sy + ly * cy

            scallop_z = scallop_env * length * (
                0.06 * math.cos(2.0 * ang + p1) + 0.035 * math.sin(3.0 * ang + p2)
            )
            wz = z + scallop_z

            v = bm.verts.new(Vector((wx, wy, wz)))
            ring.append(v)
            u_coord = (u_off + si / n_sides * 0.85) % 1.0
            v_coord = clamp(0.10 + 0.82 * (1.0 - s), 0.06, 0.94)
            uvs[v] = (u_coord, v_coord)
        rings.append(ring)

    faces: list[bmesh.types.BMFace] = []
    for ri in range(len(rings) - 1):
        r0 = rings[ri]
        r1 = rings[ri + 1]
        for si in range(n_sides):
            sn = (si + 1) % n_sides
            faces.append(bm.faces.new((r0[si], r0[sn], r1[sn], r1[si])))

    # Softly rounded top shoulder cap & clean convex bottom pillow cap (never jagged or spiky)
    top_v = bm.verts.new(
        Vector((
            anchor.x + out_xy.x * (arch_out * 0.12),
            anchor.y + out_xy.y * (arch_out * 0.12),
            anchor.z + 0.16 * length,
        ))
    )
    bot_out = arch_out * math.sin(math.pi * 0.78)
    lowest_ring_z = min(v.co.z for v in rings[-1])
    bot_v = bm.verts.new(
        Vector((
            anchor.x + out_xy.x * bot_out + sway_vec.x,
            anchor.y + out_xy.y * bot_out + sway_vec.y,
            min(anchor.z - 1.00 * length, lowest_ring_z - 0.05 * length),
        ))
    )
    uvs[top_v] = (0.5, 0.94)
    uvs[bot_v] = (0.5, 0.08)
    for si in range(n_sides):
        sn = (si + 1) % n_sides
        faces.append(bm.faces.new((rings[0][sn], rings[0][si], top_v)))
        faces.append(bm.faces.new((rings[-1][si], rings[-1][sn], bot_v)))

    bm.verts.index_update()
    uv_map = {v.index: uv for v, uv in uvs.items()}
    _set_face_props(
        bm,
        faces,
        mat_idx,
        uv_layer,
        col_layer,
        uv_map,
        lambda pos, n: foliage_vertex_color(
            pos,
            n,
            tier=tier,
            cascade_v=clamp((pos.z - (anchor.z - length)) / max(length, 0.5), 0.0, 1.0),
        ),
    )


# ---------------------------------------------------------------------------
# Materials (100% OPAQUE single-sided matte textured PBR, specularFactor = 0.0)
# ---------------------------------------------------------------------------


def make_textured_matte_material(name: str, tex_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")

    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(tex_path, check_existing=True)
    tex.image.reload()

    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Col"

    mix = nodes.new(type="ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0

    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# Assemble pp_willow_1
# ---------------------------------------------------------------------------


def build_willow_1(bark_tex_path: str, foliage_tex_path: str) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    MAT_BARK = 0
    MAT_FOLIAGE = 1

    # 1. Graceful leaning riverbank trunk (~10.5 m tall tree), 6 buried root buttresses (-2.20 m),
    # and overarching boughs
    add_trunk_roots_and_boughs(bm, uv_layer, col_layer, MAT_BARK)

    # 2. Five soft overarching upper crown cushions (~10.55 m apex, leaning gently riverward +X)
    crown_cushions = [
        # (center, rx, ry, rz, seed)
        (Vector((1.60, 0.18, 9.25)), 2.35, 2.15, 1.32, 10.1),   # Hero apex dome (Z ~ 10.57 m)
        (Vector((2.95, 0.85, 8.28)), 2.05, 1.92, 1.20, 11.4),   # River-reach upper shoulder
        (Vector((2.60, -1.35, 7.98)), 1.95, 1.85, 1.16, 12.7),  # Forward-river shoulder
        (Vector((0.20, 1.75, 8.40)), 1.98, 1.88, 1.18, 13.9),   # Left-bank upper lobe
        (Vector((-0.55, -1.25, 8.05)), 1.92, 1.82, 1.14, 15.2), # Back-bank upper lobe
    ]
    for c, rx, ry, rz, seed in crown_cushions:
        add_crown_cushion(bm, uv_layer, col_layer, MAT_FOLIAGE, c, rx, ry, rz, seed, tier="crown")

    crown_cx, crown_cy = 1.48, 0.12

    # 3. Tier A: 9 Sweeping Cascading Shoulder Mantles (Ghibli-style waterfall foliage skirts
    # spilling smoothly off the upper crown domes into softly rounded scalloped drapes)
    n_shoulders = 9
    for i in range(n_shoulders):
        ang = math.tau * i / n_shoulders + 0.14 * math.sin(i * 2.1)
        ca, sa = math.cos(ang), math.sin(ang)
        river_bias = clamp(0.5 + 0.5 * ca, 0.0, 1.0)
        rad = 2.48 + 0.32 * math.cos(2.0 * ang - 0.3) + 0.22 * (hash1(i, 21.0) - 0.5)
        ax = crown_cx + ca * rad
        ay = crown_cy + sa * (rad * 0.93)
        az = 8.42 + 0.34 * math.sin(ang * 2.0 + 0.5) - 0.24 * river_bias

        length = 3.05 + 0.75 * river_bias + 0.45 * math.sin(i * 2.7 + 0.3)
        width_t = 1.38 + 0.28 * hash1(i, 29.0)
        thick_r = 0.68 + 0.14 * hash1(i, 31.0)
        arch_out = 0.85 + 0.24 * hash1(i, 37.0)
        sway = Vector((ca * 0.38 + 0.32, sa * 0.30, 0.0))

        add_weeping_cascade(
            bm, uv_layer, col_layer, MAT_FOLIAGE,
            anchor=Vector((ax, ay, az)),
            length=length,
            thick_r=thick_r,
            width_t=width_t,
            arch_out=arch_out,
            sway_vec=sway,
            yaw=ang,
            seed=40.0 + i * 2.3,
            tier="shoulder",
            n_sides=8,
            detailed=True,
        )

    # 4. Tier B: 10 Lower Outer Weeping Veil Swags (overlapping, varied sizes & staggered hems
    # from Z ~ 2.45 m over the +X river bank up to Z ~ 4.4 m on the -X side, leaving airy
    # windows underneath so the leaning trunk & overarching boughs remain clearly readable)
    n_veils = 10
    for i in range(n_veils):
        ang = math.tau * (i + 0.5) / n_veils + 0.12 * math.sin(i * 2.9)
        ca, sa = math.cos(ang), math.sin(ang)
        river_bias = clamp(0.5 + 0.5 * ca, 0.0, 1.0)
        rad = 3.22 + 0.36 * math.cos(2.0 * ang - 0.4) + 0.26 * (hash1(i, 51.0) - 0.5)
        ax = crown_cx + ca * rad
        ay = crown_cy + sa * (rad * 0.94)
        az = 6.82 + 0.40 * math.sin(ang * 2.0 + 1.1) - 0.30 * river_bias

        stagger = 0.72 * math.sin(i * 2.4 + 0.6) + 0.32 * (hash1(i, 57.0) - 0.5)
        length = 2.85 + 0.95 * river_bias + stagger
        min_tip_z = 2.45 if river_bias > 0.55 else 3.45
        if az - length < min_tip_z:
            length = az - min_tip_z
        length = clamp(length, 2.00, 4.10)

        width_t = 1.06 + 0.34 * hash1(i, 61.0)
        thick_r = 0.54 + 0.14 * hash1(i, 67.0)
        arch_out = 0.62 + 0.26 * hash1(i, 71.0)
        sway = Vector((ca * 0.42 + 0.38, sa * 0.32, 0.0))

        add_weeping_cascade(
            bm, uv_layer, col_layer, MAT_FOLIAGE,
            anchor=Vector((ax, ay, az)),
            length=length,
            thick_r=thick_r,
            width_t=width_t,
            arch_out=arch_out,
            sway_vec=sway,
            yaw=ang,
            seed=90.0 + i * 2.7,
            tier="veil",
            n_sides=8,
            detailed=False,
        )

    # 5. Tier C: 5 Inner Cool River-Moss Shaded Depth Cushions (tucked inside the canopy arch
    # to give lush multi-layered volume without blocking the leaning trunk silhouette)
    n_inner = 5
    for i in range(n_inner):
        ang = math.tau * i / n_inner + 0.35
        ca, sa = math.cos(ang), math.sin(ang)
        river_bias = clamp(0.5 + 0.5 * ca, 0.0, 1.0)
        rad = 1.90 + 0.28 * hash1(i, 81.0)
        ax = crown_cx + ca * rad
        ay = crown_cy + sa * (rad * 0.92)
        az = 7.35 - 0.18 * river_bias + 0.25 * hash1(i, 85.0)
        length = 2.45 + 0.55 * river_bias + 0.35 * hash1(i, 89.0)
        if az - length < 3.55:
            length = az - 3.55
        sway = Vector((ca * 0.24 + 0.20, sa * 0.18, 0.0))

        add_weeping_cascade(
            bm, uv_layer, col_layer, MAT_FOLIAGE,
            anchor=Vector((ax, ay, az)),
            length=length,
            thick_r=0.58 + 0.12 * hash1(i, 93.0),
            width_t=1.12 + 0.22 * hash1(i, 97.0),
            arch_out=0.38,
            sway_vec=sway,
            yaw=ang,
            seed=140.0 + i * 3.1,
            tier="inner",
            n_sides=8,
            detailed=False,
        )

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    if mesh.uv_layers:
        mesh.uv_layers.active = mesh.uv_layers[0]

    mat_bark = make_textured_matte_material("Willow_Bark", bark_tex_path)
    mat_foliage = make_textured_matte_material("Willow_Foliage", foliage_tex_path)
    mesh.materials.append(mat_bark)
    mesh.materials.append(mat_foliage)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------------------
# Export & glTF verification
# ---------------------------------------------------------------------------


def _read_vec3_accessor(doc: dict, blob: bytes, acc_idx: int) -> list[tuple[float, float, float]]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 12)
    return [struct.unpack_from("<3f", blob, start + i * stride) for i in range(acc["count"])]


def _read_indices_accessor(doc: dict, blob: bytes, acc_idx: int) -> list[int]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    ctype = acc["componentType"]
    if ctype == 5123:
        fmt, step = "<H", 2
    elif ctype == 5125:
        fmt, step = "<I", 4
    elif ctype == 5121:
        fmt, step = "<B", 1
    else:
        raise RuntimeError(f"Unsupported index componentType {ctype}")
    stride = bv.get("byteStride", step)
    return [struct.unpack_from(fmt, blob, start + i * stride)[0] for i in range(acc["count"])]


def _read_color0_accessor(doc: dict, blob: bytes, acc_idx: int) -> list[tuple[float, float, float]]:
    cacc = doc["accessors"][acc_idx]
    cbv = doc["bufferViews"][cacc["bufferView"]]
    cstart = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
    ctype = cacc["componentType"]
    comps = 4 if cacc["type"] == "VEC4" else 3
    out: list[tuple[float, float, float]] = []
    if ctype == 5123:
        cstride = cbv.get("byteStride", comps * 2)
        for i in range(cacc["count"]):
            vals = struct.unpack_from(f"<{comps}H", blob, cstart + i * cstride)
            out.append((vals[0] / 65535.0, vals[1] / 65535.0, vals[2] / 65535.0))
    elif ctype == 5126:
        cstride = cbv.get("byteStride", comps * 4)
        for i in range(cacc["count"]):
            vals = struct.unpack_from(f"<{comps}f", blob, cstart + i * cstride)
            out.append((vals[0], vals[1], vals[2]))
    elif ctype == 5121:
        cstride = cbv.get("byteStride", comps)
        for i in range(cacc["count"]):
            vals = struct.unpack_from(f"<{comps}B", blob, cstart + i * cstride)
            out.append((vals[0] / 255.0, vals[1] / 255.0, vals[2] / 255.0))
    return out


def export_and_inspect(obj: bpy.types.Object) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")

    bpy.ops.object.select_all(action="DESELECT")
    obj.hide_viewport = False
    obj.hide_render = False
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    kw = dict(
        filepath=path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
    )
    try:
        ret = bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_all_vertex_colors", None)
        ret = bpy.ops.export_scene.gltf(**kw)
    if ret != {"FINISHED"}:
        raise RuntimeError(f"glTF export failed: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        name_l = (img.get("name", "") + " " + old).lower()
        chosen = BARK_TEX_NAME if "bark" in name_l else FOLIAGE_TEX_NAME
        img["uri"] = f"../textures/{chosen}"
        img["name"] = chosen
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    exts_used = set(doc.get("extensionsUsed", []))
    exts_used.add("KHR_materials_specular")
    doc["extensionsUsed"] = sorted(exts_used)

    for mat in doc.get("materials", []):
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    total_tris = 0
    total_verts = 0
    c0_min = 1.0
    c0_max = 0.0
    has_uv = True
    has_c0 = True
    has_c1 = False

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            pts = _read_vec3_accessor(doc, blob, attrs["POSITION"])
            total_verts += len(pts)
            for p in pts:
                for k in range(3):
                    mins[k] = min(mins[k], p[k])
                    maxs[k] = max(maxs[k], p[k])
            if "indices" in prim:
                idxs = _read_indices_accessor(doc, blob, prim["indices"])
                total_tris += len(idxs) // 3
            else:
                total_tris += len(pts) // 3
            if "TEXCOORD_0" not in attrs:
                has_uv = False
            if "COLOR_0" in attrs:
                cols = _read_color0_accessor(doc, blob, attrs["COLOR_0"])
                for r, g, b in cols:
                    c0_min = min(c0_min, r, g, b)
                    c0_max = max(c0_max, r, g, b)
            else:
                has_c0 = False
            if "COLOR_1" in attrs:
                has_c1 = True

    return {
        "gltf_path": path,
        "textures": [img.get("uri") for img in doc.get("images", [])],
        "triangles": total_tris,
        "vertices": total_verts,
        "aabb_min_gltf_y_up": [round(v, 3) for v in mins],
        "aabb_max_gltf_y_up": [round(v, 3) for v in maxs],
        "width_x_m": round(maxs[0] - mins[0], 3),
        "depth_z_m": round(maxs[2] - mins[2], 3),
        "height_above_ground_m": round(maxs[1], 3),
        "buried_root_depth_m": round(mins[1], 3),
        "total_height_m": round(maxs[1] - mins[1], 3),
        "color0_linear_min": round(c0_min, 4),
        "color0_linear_max": round(c0_max, 4),
        "has_texcoord_0": has_uv,
        "has_color_0": has_c0,
        "has_color_1": has_c1,
    }


# ---------------------------------------------------------------------------
# 3-panel preview sheet: Side lean + 3/4 hero + 28-deg riverbank slope test
# ---------------------------------------------------------------------------


def _make_studio_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return mat


def _aim_camera(cam_obj: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam_obj.location = loc
    direction = (target - loc).normalized()
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _combine_horizontal(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p, check_existing=False) for p in paths]
    h = imgs[0].size[1]
    widths = [im.size[0] for im in imgs]
    if any(im.size[1] != h for im in imgs):
        raise RuntimeError("Height mismatch combining preview panels")

    arrays = [np.array(im.pixels[:], dtype=np.float32).reshape((h, im.size[0], 4)) for im in imgs]
    stacked = np.concatenate(arrays, axis=1)
    out_w = sum(widths)

    out_img = bpy.data.images.new("_prev_sheet", out_w, h, alpha=True)
    out_img.pixels.foreach_set(stacked.ravel())
    out_img.update()
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()

    bpy.data.images.remove(out_img)
    for im in imgs:
        bpy.data.images.remove(im)
    for p in paths:
        if os.path.isfile(p):
            os.remove(p)


def render_final_preview_sheet(obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    p_side = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p1_side.png")
    p_3q = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p2_3q.png")
    p_slope = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p3_slope.png")

    scene = bpy.context.scene
    scene.render.resolution_x = 540
    scene.render.resolution_y = 720
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True

    world = scene.world or bpy.data.worlds.new("WillowPreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.58, 0.74, 0.88, 1.0)
        bg.inputs[1].default_value = 0.78

    # Flat meadow studio ground at Z = 0.0
    bpy.ops.mesh.primitive_plane_add(size=44.0, location=(1.0, 0.0, 0.0))
    flat_gnd = bpy.context.active_object
    flat_gnd.name = "_prev_flat_ground"
    flat_gnd.data.materials.append(_make_studio_mat("_prev_meadow", hex_to_linear_rgba("#94A28E")))

    # 28-degree riverbank slope ground (dropping toward +X river side, passing through (0,0,0))
    bpy.ops.mesh.primitive_plane_add(size=44.0, location=(0.0, 0.0, 0.0))
    slope_gnd = bpy.context.active_object
    slope_gnd.name = "_prev_slope_ground"
    slope_gnd.rotation_euler = (0.0, math.radians(28.0), 0.0)
    slope_gnd.data.materials.append(_make_studio_mat("_prev_bank", hex_to_linear_rgba("#8A816B")))
    slope_gnd.hide_render = True

    # River water plane below the 28-degree bank at Z = -1.8 m
    bpy.ops.mesh.primitive_plane_add(size=44.0, location=(12.0, 0.0, -1.8))
    water_gnd = bpy.context.active_object
    water_gnd.name = "_prev_water"
    water_gnd.data.materials.append(_make_studio_mat("_prev_water_mat", hex_to_linear_rgba("#4E86A3")))
    water_gnd.hide_render = True

    # Daylight sun + cool sky fill
    sun_data = bpy.data.lights.new("_prev_sun", type="SUN")
    sun_data.energy = 3.2
    sun_data.angle = math.radians(3.0)
    sun = bpy.data.objects.new("_prev_sun", sun_data)
    sun.rotation_euler = (math.radians(48), math.radians(15), math.radians(-38))
    bpy.context.collection.objects.link(sun)

    fill_data = bpy.data.lights.new("_prev_fill", type="SUN")
    fill_data.energy = 0.95
    fill_data.color = (0.82, 0.90, 1.0)
    fill = bpy.data.objects.new("_prev_fill", fill_data)
    fill.rotation_euler = (math.radians(58), math.radians(-10), math.radians(135))
    bpy.context.collection.objects.link(fill)

    cam_data = bpy.data.cameras.new("_prev_cam")
    cam_data.lens = 42.0
    cam = bpy.data.objects.new("_prev_cam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    bpy.context.view_layer.update()
    target = Vector((1.35, 0.0, 5.05))

    # Panel 1: Side lean profile (flat ground Z=0)
    _aim_camera(cam, Vector((1.35, -23.0, 5.8)), target)
    scene.render.filepath = p_side
    bpy.ops.render.render(write_still=True)

    # Panel 2: 3/4 hero view (flat ground Z=0)
    _aim_camera(cam, Vector((15.2, -18.0, 8.6)), target)
    scene.render.filepath = p_3q
    bpy.ops.render.render(write_still=True)

    # Panel 3: 28-degree riverbank slope-grounding test
    flat_gnd.hide_render = True
    slope_gnd.hide_render = False
    water_gnd.hide_render = False
    _aim_camera(cam, Vector((9.8, -18.8, 4.4)), Vector((1.20, 0.0, 4.25)))
    scene.render.filepath = p_slope
    bpy.ops.render.render(write_still=True)

    _combine_horizontal([p_side, p_3q, p_slope], out_path)
    return out_path


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    os.makedirs(TEX_DIR, exist_ok=True)

    bark_tex_path = os.path.join(TEX_DIR, BARK_TEX_NAME)
    foliage_tex_path = os.path.join(TEX_DIR, FOLIAGE_TEX_NAME)

    bark_stats = generate_willow_bark_texture(bark_tex_path)
    foliage_stats = generate_willow_foliage_texture(foliage_tex_path)

    obj = build_willow_1(bark_tex_path, foliage_tex_path)
    gltf_stats = export_and_inspect(obj)
    preview_path = render_final_preview_sheet(obj)

    print("=== pp_willow_1 Rework Stats ===")
    print(
        json.dumps(
            {
                "bark_texture": bark_stats,
                "foliage_texture": foliage_stats,
                "gltf": gltf_stats,
                "preview": preview_path,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
