# SPDX-License-Identifier: CC0-1.0
"""Stylized alpine saddle-notched log cabin (`pp_log_cabin`) for Penguin Pass.

Authors a chunky high-mountain timber refuge / log cabin in Blender 5.3 matching
Penguin Pass's Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/blender-assets.md`):
- Footprint: ~8.8 m wide (X) x ~8.2 m deep (Y), ~6.9 m ridge height, front porch
  facing Blender `+Y` -> glTF `-Z` (`export_yup=True`).
- Heavy battered granite fieldstone foundation plinth extending solidly down to
  Z = -3.20 m (closed bottom cap) so it never floats on steep alpine slopes
  (`origin_at_base: false`, `lift_m: 0.0`).
- Individual stacked chamfered-round horizontal timber logs with interlocking
  protruding saddle-notched corners on all 4 corners (`mat_alpine_wood.png`).
- Deep covered front porch with peeled-log posts, diagonal knee braces, split-log
  porch rails, buried timber-and-stone exterior sub-stairs descending cleanly below
  Z = 0.0 to Z = -1.80 m, stacked firewood cord rack, and leaned vintage skis.
- Warm glowing amber paned alpine windows (`lookout_tower_glass.png`) + heavy
  plank front door with forged-iron strap hinges (`mat_forged_iron.png`).
- Steep alpine slate gable roof (`mat_alpine_roof_slate.png`) crowned with sculpted
  pillowy snow drifts (`rock_snowline.png`) overhanging the eaves, plus a massive
  battered river-stone chimney rising along the +X gable wall with snow cap!
- Reuses shared read-only textures from `godot/assets/penguin-pass/textures/`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_log_cabin.py"
"""

from __future__ import annotations

import json
import math
import os
from collections import defaultdict

import bmesh
import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_log_cabin"
FOOT_Z0 = -3.20

SHARED_TEXTURES = {
    "stone": "mat_alpine_stone.png",
    "wood": "mat_alpine_wood.png",
    "roof": "mat_alpine_roof_slate.png",
    "snow": "rock_snowline.png",
    "glass": "lookout_tower_glass.png",
    "iron": "mat_forged_iron.png",
    "red": "bridge_covered_red.png",
}

MAT_STONE = 0
MAT_WOOD = 1
MAT_ROOF = 2
MAT_SNOW = 3
MAT_GLASS = 4
MAT_IRON = 5
MAT_SKI_RED = 6
MAT_GLOW = 7

MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("AlpineStone", "stone", None),
    ("AlpineLogWood", "wood", None),
    ("AlpineSlateRoof", "roof", None),
    ("AlpineSnowDrift", None, 0xEDF3F8),
    ("AlpineGlass", "glass", None),
    ("ForgedIron", "iron", None),
    ("VintageSkiRed", "red", None),
    ("WarmCabinWindow", None, 0xF0C36B),
]


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (((h >> 16) & 0xFF) / 255.0, ((h >> 8) & 0xFF) / 255.0, (h & 0xFF) / 255.0)


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(
    v: float, r_mul: float = 1.0, g_mul: float = 1.0, b_mul: float = 1.0
) -> tuple[float, float, float, float]:
    v = max(0.66, min(1.0, v))
    return (
        max(0.64, clamp01(v * r_mul)),
        max(0.64, clamp01(v * g_mul)),
        max(0.64, clamp01(v * b_mul)),
        1.0,
    )


def load_shared_textures() -> dict[str, str]:
    out: dict[str, str] = {}
    for k, fname in SHARED_TEXTURES.items():
        p = os.path.join(TEX_DIR, fname)
        if not os.path.isfile(p):
            raise FileNotFoundError(f"Missing shared texture: {p}")
        out[k] = p
    return out


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    img_cache: dict[str, bpy.types.Image] = {}
    for name, tex_key, flat_hex in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=name)
        mat.use_nodes = True
        mat.use_backface_culling = True
        nt = mat.node_tree
        nt.nodes.clear()
        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Col"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0

        if tex_key is not None:
            tex_n = nt.nodes.new("ShaderNodeTexImage")
            p = tex_paths[tex_key]
            if p not in img_cache:
                img = bpy.data.images.load(p, check_existing=True)
                img.colorspace_settings.name = "sRGB"
                img_cache[p] = img
            tex_n.image = img_cache[p]
            nt.links.new(tex_n.outputs["Color"], mix.inputs["A"])
        else:
            rgb = nt.nodes.new("ShaderNodeRGB")
            rgb.outputs["Color"].default_value = hex_lin_rgba(flat_hex or 0xCCCCCC)
            nt.links.new(rgb.outputs["Color"], mix.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        mats.append(mat)
    return mats


def _box_uv(p: Vector, n: Vector, scale: float = 0.35) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ax >= ay:
        return (p.y * scale, p.z * scale)
    return (p.x * scale, p.z * scale)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: list[bmesh.types.BMVert],
    expected_out: Vector,
    mat_idx: int,
    colors: list[tuple[float, float, float, float]],
    uv_scale: float = 0.35,
) -> bmesh.types.BMFace | None:
    if len(verts) < 3:
        return None
    n = (verts[1].co - verts[0].co).cross(verts[2].co - verts[0].co)
    if n.length_squared < 1e-12:
        return None
    if n.dot(expected_out) < 0.0:
        verts = list(reversed(verts))
        colors = list(reversed(colors))
        n = -n
    n = n.normalized()
    try:
        f = bm.faces.new(verts)
    except ValueError:
        return None
    f.material_index = mat_idx
    f.smooth = True
    for i, loop in enumerate(f.loops):
        loop[uv_layer].uv = _box_uv(loop.vert.co, n, uv_scale)
        loop[col_layer] = colors[i]
    return f


def add_box(
    bm, uv, col, x0, x1, y0, y1, z0, z1, mat_idx, c_bot, c_top, uv_scale: float = 0.35
) -> None:
    if x1 <= x0 + 1e-5 or y1 <= y0 + 1e-5 or z1 <= z0 + 1e-5:
        return
    pts = [
        Vector((x0, y0, z0)), Vector((x1, y0, z0)), Vector((x1, y1, z0)), Vector((x0, y1, z0)),
        Vector((x0, y0, z1)), Vector((x1, y0, z1)), Vector((x1, y1, z1)), Vector((x0, y1, z1)),
    ]
    vs = [bm.verts.new(p) for p in pts]
    cs = [c_bot] * 4 + [c_top] * 4
    for idxs, out_n in (
        ([0, 3, 2, 1], Vector((0, 0, -1))),
        ([4, 5, 6, 7], Vector((0, 0, 1))),
        ([0, 1, 5, 4], Vector((0, -1, 0))),
        ([1, 2, 6, 5], Vector((1, 0, 0))),
        ([2, 3, 7, 6], Vector((0, 1, 0))),
        ([3, 0, 4, 7], Vector((-1, 0, 0))),
    ):
        add_face(bm, uv, col, [vs[i] for i in idxs], out_n, mat_idx, [cs[i] for i in idxs], uv_scale)


def add_tapered_prism_z(
    bm, uv, col, x0_b, x1_b, y0_b, y1_b, z0, x0_t, x1_t, y0_t, y1_t, z1, mat_idx, c_bot, c_top, uv_scale: float = 0.30
) -> None:
    pts = [
        Vector((x0_b, y0_b, z0)), Vector((x1_b, y0_b, z0)), Vector((x1_b, y1_b, z0)), Vector((x0_b, y1_b, z0)),
        Vector((x0_t, y0_t, z1)), Vector((x1_t, y0_t, z1)), Vector((x1_t, y1_t, z1)), Vector((x0_t, y1_t, z1)),
    ]
    vs = [bm.verts.new(p) for p in pts]
    cs = [c_bot] * 4 + [c_top] * 4
    ctr = sum(pts, Vector((0, 0, 0))) / 8.0
    for idxs in ([0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]):
        fc = sum((pts[i] for i in idxs), Vector((0, 0, 0))) / 4.0
        add_face(bm, uv, col, [vs[i] for i in idxs], fc - ctr, mat_idx, [cs[i] for i in idxs], uv_scale)


def add_cylinder(
    bm, uv, col, p0: Vector, p1: Vector, r0: float, r1: float, segs: int, mat_idx: int, c_bot, c_top, uv_scale: float = 0.45
) -> None:
    d = p1 - p0
    if d.length < 1e-5:
        return
    ax = d.normalized()
    up = Vector((0, 0, 1)) if abs(ax.z) < 0.92 else Vector((1, 0, 0))
    u = ax.cross(up).normalized()
    v = ax.cross(u).normalized()
    ring0 = []
    ring1 = []
    for i in range(segs):
        ang = 2.0 * math.pi * i / segs
        ca, sa = math.cos(ang), math.sin(ang)
        ring0.append(bm.verts.new(p0 + (u * ca + v * sa) * r0))
        ring1.append(bm.verts.new(p1 + (u * ca + v * sa) * r1))
    add_face(bm, uv, col, list(reversed(ring0)), -ax, mat_idx, [c_bot] * segs, uv_scale)
    add_face(bm, uv, col, ring1, ax, mat_idx, [c_top] * segs, uv_scale)
    for i in range(segs):
        j = (i + 1) % segs
        ang = 2.0 * math.pi * (i + 0.5) / segs
        out_n = u * math.cos(ang) + v * math.sin(ang)
        add_face(bm, uv, col, [ring0[i], ring0[j], ring1[j], ring1[i]], out_n, mat_idx, [c_bot, c_bot, c_top, c_top], uv_scale)


def add_extruded_poly_y(
    bm, uv, col, ring_xz: list[tuple[float, float]], y0: float, y1: float, mat_idx: int, c_bot, c_top, uv_scale: float = 0.34
) -> None:
    n = len(ring_xz)
    zmin = min(z for _, z in ring_xz)
    zmax = max(z for _, z in ring_xz)
    dz = max(1e-5, zmax - zmin)

    def _col(z: float):
        t = clamp01((z - zmin) / dz)
        return tuple(c_bot[k] + (c_top[k] - c_bot[k]) * t for k in range(4))

    v0 = [bm.verts.new(Vector((x, y0, z))) for x, z in ring_xz]
    v1 = [bm.verts.new(Vector((x, y1, z))) for x, z in ring_xz]
    cr = [_col(z) for _, z in ring_xz]
    cx = sum(x for x, _ in ring_xz) / n
    cz = sum(z for _, z in ring_xz) / n
    add_face(bm, uv, col, list(reversed(v0)), Vector((0, -1, 0)), mat_idx, list(reversed(cr)), uv_scale)
    add_face(bm, uv, col, v1, Vector((0, 1, 0)), mat_idx, cr, uv_scale)
    for i in range(n):
        j = (i + 1) % n
        mx = 0.5 * (ring_xz[i][0] + ring_xz[j][0])
        mz = 0.5 * (ring_xz[i][1] + ring_xz[j][1])
        dx = ring_xz[j][0] - ring_xz[i][0]
        dze = ring_xz[j][1] - ring_xz[i][1]
        out_n = Vector((dze, 0.0, -dx))
        if out_n.dot(Vector((mx - cx, 0.0, mz - cz))) < 0.0:
            out_n = -out_n
        add_face(bm, uv, col, [v0[i], v0[j], v1[j], v1[i]], out_n, mat_idx, [cr[i], cr[j], cr[j], cr[i]], uv_scale)


def add_cabin_window(
    bm, uv, col, cx: float, cy: float, cz: float, w: float, h: float, axis: str, sign: float
) -> None:
    hw, hh = w * 0.5, h * 0.5
    c_wd_lo = ao_col(0.76, 0.96, 0.88, 0.78)
    c_wd_hi = ao_col(0.92, 0.98, 0.92, 0.84)
    c_gl_lo = ao_col(0.86, 1.00, 0.94, 0.80)
    c_gl_hi = ao_col(1.00, 1.00, 0.98, 0.88)

    def place(u0, u1, d0, d1, z0, z1, mat, cb, ct):
        if axis == "y":
            y0 = cy + sign * d0 if sign > 0 else cy + sign * d1
            y1 = cy + sign * d1 if sign > 0 else cy + sign * d0
            add_box(bm, uv, col, cx + u0, cx + u1, y0, y1, cz + z0, cz + z1, mat, cb, ct, 0.5)
        else:
            x0 = cx + sign * d0 if sign > 0 else cx + sign * d1
            x1 = cx + sign * d1 if sign > 0 else cx + sign * d0
            add_box(bm, uv, col, x0, x1, cy + u0, cy + u1, cz + z0, cz + z1, mat, cb, ct, 0.5)

    # Warm amber glowing alpine refuge pane
    place(-hw, hw, -0.02, 0.08, -hh, hh, MAT_GLOW, c_gl_lo, c_gl_hi)
    # Deep log-framed surround + mullions
    ft = 0.13
    place(-hw - ft, hw + ft, -0.04, 0.18, hh - 0.02, hh + ft, MAT_WOOD, c_wd_lo, c_wd_hi)
    place(-hw - ft - 0.05, hw + ft + 0.05, -0.04, 0.24, -hh - ft, -hh + 0.03, MAT_WOOD, c_wd_lo, c_wd_hi)
    place(-hw - ft, -hw + 0.02, -0.04, 0.17, -hh, hh, MAT_WOOD, c_wd_lo, c_wd_hi)
    place(hw - 0.02, hw + ft, -0.04, 0.17, -hh, hh, MAT_WOOD, c_wd_lo, c_wd_hi)
    place(-0.05, 0.05, 0.04, 0.14, -hh, hh, MAT_WOOD, c_wd_lo, c_wd_hi)
    place(-hw, hw, 0.04, 0.14, -0.05, 0.05, MAT_WOOD, c_wd_lo, c_wd_hi)


def build_log_cabin(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    c_st_deep = ao_col(0.74, 0.96, 0.98, 1.02)
    c_st_lo = ao_col(0.84, 0.98, 0.99, 1.01)
    c_st_hi = ao_col(0.98, 1.00, 1.00, 1.00)
    # Rich honey-cedar log tint
    c_log_lo = ao_col(0.80, 1.00, 0.90, 0.78)
    c_log_hi = ao_col(0.98, 1.00, 0.94, 0.84)
    c_dk_lo = ao_col(0.72, 0.96, 0.88, 0.80)
    c_dk_hi = ao_col(0.88, 0.98, 0.92, 0.84)
    c_rf_lo = ao_col(0.80, 0.96, 0.98, 1.02)
    c_rf_hi = ao_col(0.96, 0.98, 1.00, 1.02)
    c_sn_lo = ao_col(0.88, 0.95, 0.98, 1.00)
    c_sn_hi = ao_col(1.00, 1.00, 1.00, 1.00)

    # Cabin body bounds: X in [-3.40, +3.40] (6.8 m), Y in [-3.40, +1.90] (5.3 m)
    # Front covered porch: X in [-3.55, +3.55], Y in [+1.90, +3.95] (2.05 m deep!)
    # Front facade faces +Y!

    # 1) Battered Granite Fieldstone Foundation Plinth (Z = -3.20 .. +0.46 m)
    add_box(bm, uv, col, -4.05, 4.05, -3.95, 4.30, FOOT_Z0, -1.40, MAT_STONE, c_st_deep, c_st_lo, 0.28)
    add_tapered_prism_z(
        bm, uv, col,
        -4.05, 4.05, -3.95, 4.30, -1.40,
        -3.68, 3.68, -3.62, 4.02, 0.46,
        MAT_STONE, c_st_lo, c_st_hi, 0.28,
    )

    # 2) Stacked Interlocking Saddle-Notched Horizontal Timber Logs (Z = 0.46 .. 3.50 m)
    # Inner solid core prevents any daylight pinholes between rounded log seams
    add_box(bm, uv, col, -3.32, 3.32, -3.32, 1.82, 0.44, 3.55, MAT_WOOD, c_dk_lo, c_dk_hi, 0.40)

    log_r = 0.195
    log_step = 0.32
    n_courses = 9
    overhang = 0.62  # Signature alpine saddle-notched corner projection!
    for ci in range(n_courses):
        zc_x = 0.62 + ci * log_step
        zc_y = zc_x + 0.16  # Half-course saddle-notch stagger!
        # Subtle course-to-course warmth variation so stacked logs read individually
        warm = 0.94 + 0.06 * ((ci * 3) % 3) * 0.5
        cl_lo = ao_col(0.80 * warm, 1.00, 0.91, 0.79)
        cl_hi = ao_col(0.98 * warm, 1.00, 0.95, 0.85)

        # Front (+Y) and Rear (-Y) horizontal logs running along X with protruding ends
        for wy in (-3.32, 1.82):
            add_cylinder(
                bm, uv, col,
                Vector((-3.40 - overhang, wy, zc_x)),
                Vector((3.40 + overhang, wy, zc_x)),
                log_r, log_r, 8, MAT_WOOD, cl_lo, cl_hi, 0.45,
            )
        # Left (-X) and Right (+X) horizontal logs running along Y with protruding ends
        for wx in (-3.32, 3.32):
            add_cylinder(
                bm, uv, col,
                Vector((wx, -3.40 - overhang, zc_y)),
                Vector((wx, 1.90 + overhang, zc_y)),
                log_r, log_r, 8, MAT_WOOD, cl_lo, cl_hi, 0.45,
            )

    # Gable log walls on Front (+Y = 1.82) and Rear (-Y = -3.32) up to ridge Z = 6.55 m
    z_eave = 3.50
    z_ridge = 6.55
    gable_ring = [(-3.40, z_eave - 0.12), (3.40, z_eave - 0.12), (0.0, z_ridge - 0.12)]
    add_extruded_poly_y(bm, uv, col, gable_ring, -3.36, 1.86, MAT_WOOD, c_log_lo, c_log_hi, 0.36)
    # Horizontal decorative gable log courses protruding slightly on front & back gables
    for gi in range(7):
        gz = z_eave + 0.35 + gi * 0.36
        frac = max(0.0, 1.0 - (gz - z_eave) / (z_ridge - z_eave))
        half_w = max(0.45, 3.45 * frac)
        for wy in (-3.38, 1.88):
            add_cylinder(
                bm, uv, col,
                Vector((-half_w, wy, gz)), Vector((half_w, wy, gz)),
                0.15, 0.15, 8, MAT_WOOD, c_log_lo, c_log_hi, 0.45,
            )

    # 3) Deep Covered Front Porch (Y = 1.90..3.95 m) + Buried Sub-Stairs (Z = +0.46 down to -1.80 m!)
    add_box(bm, uv, col, -3.65, 3.65, 1.85, 4.02, 0.38, 0.56, MAT_WOOD, c_dk_lo, c_dk_hi, 0.42)
    # Buried stone-and-timber front steps descending from Z = +0.52 down to Z = -1.80 m!
    for si in range(4):
        sy0 = 3.96 + si * 0.34
        sy1 = sy0 + 0.38
        sz1 = 0.52 - si * 0.18
        add_box(bm, uv, col, -1.25, 1.25, sy0, sy1, -1.80, sz1, MAT_STONE, c_st_deep, c_st_hi, 0.36)
        add_box(bm, uv, col, -1.30, 1.30, sy0 - 0.02, sy1 + 0.02, sz1 - 0.08, sz1 + 0.04, MAT_WOOD, c_log_lo, c_log_hi, 0.45)

    # 4 peeled-log porch posts supporting the deep front gable roof overhang!
    for px in (-3.35, -1.35, 1.35, 3.35):
        add_cylinder(
            bm, uv, col,
            Vector((px, 3.78, 0.50)), Vector((px, 3.78, z_eave + 0.18)),
            0.15, 0.14, 8, MAT_WOOD, c_log_lo, c_log_hi, 0.45,
        )
        # Diagonal timber knee braces under porch header beam
        if px < 0:
            add_cylinder(bm, uv, col, Vector((px, 3.78, z_eave - 0.72)), Vector((px + 0.68, 3.78, z_eave - 0.02)), 0.085, 0.085, 6, MAT_WOOD, c_dk_lo, c_dk_hi, 0.5)
        else:
            add_cylinder(bm, uv, col, Vector((px, 3.78, z_eave - 0.72)), Vector((px - 0.68, 3.78, z_eave - 0.02)), 0.085, 0.085, 6, MAT_WOOD, c_dk_lo, c_dk_hi, 0.5)
    # Porch header log beam across front
    add_cylinder(bm, uv, col, Vector((-3.85, 3.78, z_eave - 0.02)), Vector((3.85, 3.78, z_eave - 0.02)), 0.18, 0.18, 8, MAT_WOOD, c_log_lo, c_log_hi, 0.45)

    # Split-log porch railings on left & right of central stair opening
    for rx0, rx1 in ((-3.35, -1.35), (1.35, 3.35)):
        add_cylinder(bm, uv, col, Vector((rx0, 3.78, 1.42)), Vector((rx1, 3.78, 1.42)), 0.085, 0.085, 6, MAT_WOOD, c_log_lo, c_log_hi, 0.5)
        add_cylinder(bm, uv, col, Vector((rx0, 3.78, 0.88)), Vector((rx1, 3.78, 0.88)), 0.070, 0.070, 6, MAT_WOOD, c_log_lo, c_log_hi, 0.5)
        # X-brace log struts
        add_cylinder(bm, uv, col, Vector((rx0 + 0.18, 3.78, 0.56)), Vector((rx1 - 0.18, 3.78, 1.40)), 0.06, 0.06, 6, MAT_WOOD, c_dk_lo, c_dk_hi, 0.5)
        add_cylinder(bm, uv, col, Vector((rx1 - 0.18, 3.78, 0.56)), Vector((rx0 + 0.18, 3.78, 1.40)), 0.06, 0.06, 6, MAT_WOOD, c_dk_lo, c_dk_hi, 0.5)
    # Side porch railings
    for sx in (-3.35, 3.35):
        add_cylinder(bm, uv, col, Vector((sx, 1.92, 1.42)), Vector((sx, 3.78, 1.42)), 0.085, 0.085, 6, MAT_WOOD, c_log_lo, c_log_hi, 0.5)
        add_cylinder(bm, uv, col, Vector((sx, 1.92, 0.88)), Vector((sx, 3.78, 0.88)), 0.070, 0.070, 6, MAT_WOOD, c_log_lo, c_log_hi, 0.5)

    # Heavy plank front door (centered X = 0.0, Y = 1.90) with forged-iron strap hinges
    add_box(bm, uv, col, -0.58, 0.58, 1.84, 2.04, 0.54, 2.66, MAT_WOOD, c_dk_lo, c_dk_hi, 0.5)
    add_box(bm, uv, col, -0.70, 0.70, 1.86, 2.10, 2.60, 2.78, MAT_WOOD, c_log_lo, c_log_hi, 0.5)
    add_box(bm, uv, col, -0.70, -0.56, 1.86, 2.10, 0.54, 2.66, MAT_WOOD, c_log_lo, c_log_hi, 0.5)
    add_box(bm, uv, col, 0.56, 0.70, 1.86, 2.10, 0.54, 2.66, MAT_WOOD, c_log_lo, c_log_hi, 0.5)
    for hz in (1.02, 2.18):
        add_box(bm, uv, col, -0.54, 0.14, 2.02, 2.08, hz - 0.045, hz + 0.045, MAT_IRON, ao_col(0.80), ao_col(0.96), 0.5)
    # Glowing upper door pane
    add_box(bm, uv, col, -0.32, 0.32, 2.00, 2.07, 1.78, 2.40, MAT_GLOW, ao_col(0.88), ao_col(1.00), 0.5)

    # Cozy porch details: stacked firewood cord rack on left porch + leaned vintage red skis on right!
    add_box(bm, uv, col, -3.12, -1.55, 2.04, 2.52, 0.56, 0.66, MAT_WOOD, c_dk_lo, c_dk_hi, 0.5)
    for row in range(4):
        for k in range(5):
            lx = -2.96 + k * 0.31 + (row % 2) * 0.08
            lz = 0.78 + row * 0.24
            add_cylinder(
                bm, uv, col,
                Vector((lx, 2.06, lz)), Vector((lx, 2.50, lz)),
                0.11, 0.10, 6, MAT_WOOD, c_log_lo, c_log_hi, 0.6,
            )
    # Pair of vintage red alpine skis leaned beside the door on the right porch!
    for sx in (1.02, 1.24):
        add_box(bm, uv, col, sx - 0.055, sx + 0.055, 2.12, 2.26, 0.56, 2.38, MAT_SKI_RED, ao_col(0.86), ao_col(1.00), 0.5)
        add_box(bm, uv, col, sx - 0.06, sx + 0.06, 2.08, 2.30, 1.38, 1.54, MAT_IRON, ao_col(0.80), ao_col(0.95), 0.5)

    # 4) Warm Glowing Cabin Windows on all sides
    add_cabin_window(bm, uv, col, -2.18, 1.92, 1.88, 1.05, 1.05, "y", 1.0)
    add_cabin_window(bm, uv, col, 2.18, 1.92, 1.88, 1.05, 1.05, "y", 1.0)
    add_cabin_window(bm, uv, col, 0.0, 1.88, 4.78, 0.96, 0.92, "y", 1.0)  # Loft gable window
    add_cabin_window(bm, uv, col, -3.40, -1.60, 1.88, 1.08, 1.05, "x", -1.0)
    add_cabin_window(bm, uv, col, -3.40, 0.35, 1.88, 1.08, 1.05, "x", -1.0)
    add_cabin_window(bm, uv, col, 3.40, 0.45, 1.88, 1.08, 1.05, "x", 1.0)
    add_cabin_window(bm, uv, col, -1.65, -3.40, 1.88, 1.08, 1.05, "y", -1.0)
    add_cabin_window(bm, uv, col, 1.65, -3.40, 1.88, 1.08, 1.05, "y", -1.0)

    # 5) Massive Battered River-Stone Fireplace Chimney along Right (-Y/+X) Wall!
    add_box(bm, uv, col, 3.25, 4.55, -2.45, -0.85, FOOT_Z0, -0.80, MAT_STONE, c_st_deep, c_st_lo, 0.30)
    add_tapered_prism_z(
        bm, uv, col,
        3.25, 4.55, -2.45, -0.85, -0.80,
        3.35, 4.42, -2.30, -1.00, 3.80,
        MAT_STONE, c_st_lo, c_st_hi, 0.30,
    )
    add_tapered_prism_z(
        bm, uv, col,
        3.35, 4.42, -2.30, -1.00, 3.80,
        3.48, 4.25, -2.14, -1.16, 7.15,
        MAT_STONE, c_st_lo, c_st_hi, 0.32,
    )
    # Chimney stone collar & snow-blanketed cap
    add_box(bm, uv, col, 3.38, 4.35, -2.24, -1.06, 7.05, 7.26, MAT_STONE, c_st_lo, c_st_hi, 0.34)
    add_box(bm, uv, col, 3.46, 4.27, -2.16, -1.14, 7.26, 7.46, MAT_SNOW, c_sn_lo, c_sn_hi, 0.35)

    # 6) Steep Alpine Slate Gable Roof + Thick Pillowy Snow Drifts Overhanging Eaves!
    # Roof runs full depth from Y = -4.55 (rear overhang) to Y = +4.85 (front porch overhang)
    y_rf0, y_rf1 = -4.55, 4.85
    x_eave = 4.65
    z_rf_eave = 3.12
    rt = 0.28
    # Left & Right slate roof slabs
    ring_l = [
        (0.0, z_ridge + rt),
        (-x_eave, z_rf_eave + rt * 0.85),
        (-x_eave, z_rf_eave - 0.08),
        (0.0, z_ridge - 0.04),
    ]
    add_extruded_poly_y(bm, uv, col, ring_l, y_rf0, y_rf1, MAT_ROOF, c_rf_lo, c_rf_hi, 0.32)
    ring_r = [
        (x_eave, z_rf_eave + rt * 0.85),
        (0.0, z_ridge + rt),
        (0.0, z_ridge - 0.04),
        (x_eave, z_rf_eave - 0.08),
    ]
    add_extruded_poly_y(bm, uv, col, ring_r, y_rf0, y_rf1, MAT_ROOF, c_rf_lo, c_rf_hi, 0.32)

    # Exposed heavy ridge beam & purlin logs projecting past front & rear gables!
    for px, pz in ((-3.05, 4.22), (-1.55, 5.28), (0.0, z_ridge - 0.08), (1.55, 5.28), (3.05, 4.22)):
        add_cylinder(
            bm, uv, col,
            Vector((px, y_rf0 + 0.12, pz)), Vector((px, y_rf1 - 0.12, pz)),
            0.14, 0.14, 8, MAT_WOOD, c_dk_lo, c_dk_hi, 0.45,
        )

    # Thick sculpted pillowy alpine snow blanket capping both roof slopes + rounded ridge crest!
    st = 0.32
    sn_l = [
        (0.0, z_ridge + rt + st + 0.06),
        (-x_eave - 0.14, z_rf_eave + rt * 0.85 + st * 0.85),
        (-x_eave - 0.14, z_rf_eave + rt * 0.55),
        (0.0, z_ridge + rt - 0.04),
    ]
    add_extruded_poly_y(bm, uv, col, sn_l, y_rf0 - 0.10, y_rf1 + 0.10, MAT_SNOW, c_sn_lo, c_sn_hi, 0.25)
    sn_r = [
        (x_eave + 0.14, z_rf_eave + rt * 0.85 + st * 0.85),
        (0.0, z_ridge + rt + st + 0.06),
        (0.0, z_ridge + rt - 0.04),
        (x_eave + 0.14, z_rf_eave + rt * 0.55),
    ]
    add_extruded_poly_y(bm, uv, col, sn_r, y_rf0 - 0.10, y_rf1 + 0.10, MAT_SNOW, c_sn_lo, c_sn_hi, 0.25)
    # Soft snow-drift ridge roll
    add_cylinder(
        bm, uv, col,
        Vector((0.0, y_rf0 - 0.12, z_ridge + rt + st - 0.02)),
        Vector((0.0, y_rf1 + 0.12, z_ridge + rt + st - 0.02)),
        0.26, 0.26, 8, MAT_SNOW, c_sn_lo, c_sn_hi, 0.28,
    )

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for m in mats:
        mesh.materials.append(m)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(48.0)
    mod.use_edge_sharp = True
    return obj


def export_gltf(obj: bpy.types.Object, asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    out_path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_attributes=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_texture_dir="../textures",
        export_keep_originals=True,
    )
    with open(out_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    images = data.get("images", [])
    uri_to_idx: dict[str, int] = {}
    remap: dict[int, int] = {}
    new_images = []
    for i, img in enumerate(images):
        rel = f"../textures/{os.path.basename(img.get('uri', ''))}"
        if rel not in uri_to_idx:
            uri_to_idx[rel] = len(new_images)
            ni = dict(img)
            ni["uri"] = rel
            new_images.append(ni)
        remap[i] = uri_to_idx[rel]
    if images:
        data["images"] = new_images
        for tex in data.get("textures", []):
            if "source" in tex and tex["source"] in remap:
                tex["source"] = remap[tex["source"]]
    used_ext = set(data.get("extensionsUsed", []))
    used_ext.add("KHR_materials_specular")
    data["extensionsUsed"] = sorted(used_ext)
    for m in data.get("materials", []):
        m["doubleSided"] = False
        m["alphaMode"] = "OPAQUE"
        m.pop("alphaCutoff", None)
        pbr = m.setdefault("pbrMetallicRoughness", {})
        pbr["roughnessFactor"] = 0.96
        pbr["metallicFactor"] = 0.0
        m.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}
    for mesh in data.get("meshes", []):
        for prim in mesh.get("primitives", []):
            prim.get("attributes", {}).pop("COLOR_1", None)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return out_path


def verify_gltf(gltf_path: str) -> dict:
    with open(gltf_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    with open(os.path.join(os.path.dirname(gltf_path), data["buffers"][0]["uri"]), "rb") as f:
        buf = f.read()

    def read_acc(idx: int) -> np.ndarray:
        acc = data["accessors"][idx]
        bv = data["bufferViews"][acc["bufferView"]]
        off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        ct_map = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
        comp_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
        dt = ct_map[acc["componentType"]]
        nc = comp_map[acc["type"]]
        arr = np.frombuffer(buf, dtype=dt, count=acc["count"] * nc, offset=off).reshape(acc["count"], nc)
        if acc.get("normalized") and dt == np.uint16:
            return arr.astype(np.float32) / 65535.0
        if acc.get("normalized") and dt == np.uint8:
            return arr.astype(np.float32) / 255.0
        return arr

    all_pos = []
    tris = 0
    min_c0, max_c0 = 1.0, 0.0
    inverted = 0
    closed = 0
    for mesh in data["meshes"]:
        for prim in mesh["primitives"]:
            pos = read_acc(prim["attributes"]["POSITION"])
            all_pos.append(pos)
            idx = read_acc(prim["indices"]).ravel()
            tris += len(idx) // 3
            if "COLOR_0" in prim["attributes"]:
                c0 = read_acc(prim["attributes"]["COLOR_0"])[:, :3]
                min_c0 = min(min_c0, float(c0.min()))
                max_c0 = max(max_c0, float(c0.max()))
            qpos = [tuple(np.round(p * 10000.0).astype(int)) for p in pos]
            tlist = idx.reshape(-1, 3)
            q_to_tris: dict[tuple, list[int]] = defaultdict(list)
            for ti, (a, b, c) in enumerate(tlist):
                for v in (qpos[a], qpos[b], qpos[c]):
                    q_to_tris[v].append(ti)
            seen = [False] * len(tlist)
            for ti in range(len(tlist)):
                if seen[ti]:
                    continue
                stack = [ti]
                seen[ti] = True
                vol6 = 0.0
                while stack:
                    cur = stack.pop()
                    a, b, c = tlist[cur]
                    vol6 += float(np.dot(pos[a], np.cross(pos[b], pos[c])))
                    for v in (qpos[a], qpos[b], qpos[c]):
                        for nb in q_to_tris[v]:
                            if not seen[nb]:
                                seen[nb] = True
                                stack.append(nb)
                closed += 1
                if vol6 < -1e-6:
                    inverted += 1
    cat = np.vstack(all_pos)
    return {
        "aabb_min": cat.min(axis=0).tolist(),
        "aabb_max": cat.max(axis=0).tolist(),
        "size": (cat.max(axis=0) - cat.min(axis=0)).tolist(),
        "tris": tris,
        "closed_shells": closed,
        "inverted_shells": inverted,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "textures": [img["uri"] for img in data.get("images", [])],
    }


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.95
    return m


def _aim_camera(cam, loc: Vector, target: Vector, lens: float = 36.0) -> None:
    cam.location = loc
    cam.data.lens = lens
    cam.rotation_euler = (target - loc).to_track_quat("-Z", "Y").to_euler()


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = []
    for p in paths:
        im = bpy.data.images.load(p)
        w, h = im.size[0], im.size[1]
        imgs.append(np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4))
        bpy.data.images.remove(im)
    h, w, _ = imgs[0].shape
    canvas = np.zeros((h * 2, w * 2, 4), dtype=np.float32)
    canvas[h:, :w] = imgs[0]
    canvas[h:, w:] = imgs[1]
    canvas[:h, :w] = imgs[2]
    canvas[:h, w:] = imgs[3]
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08
    out_img = bpy.data.images.new("_sheet", w * 2, h * 2, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)


def render_preview(obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    created = []
    bpy.ops.mesh.primitive_plane_add(size=100.0, location=(0, 0, 0))
    ground = bpy.context.active_object
    ground.data.materials.append(_make_simple_mat("Snowfield", hex_lin_rgba(0xDCE5EE)))
    created.append(ground)

    bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0, 0, 0))
    slope = bpy.context.active_object
    slope.rotation_euler = (math.radians(-24.0), 0.0, 0.0)
    slope.data.materials.append(_make_simple_mat("SlopeSnow", hex_lin_rgba(0xD5E1EC)))
    slope.hide_render = True
    created.append(slope)

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 640
    scene.render.resolution_y = 400
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_lin_rgba(0x7DA6C4)
        bg.inputs[1].default_value = 0.90

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.7
    sun.data.color = (1.0, 0.96, 0.90)
    sun.rotation_euler = (math.radians(44), 0.0, math.radians(140))
    created.append(sun)

    bpy.ops.object.light_add(type="AREA", location=(-14.0, 16.0, 10.0))
    fill = bpy.context.active_object
    fill.data.energy = 1000.0
    fill.data.size = 14.0
    fill.data.color = (0.82, 0.92, 1.0)
    created.append(fill)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    scene.camera = cam
    created.append(cam)

    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]
    shots = [
        (Vector((11.5, 14.0, 5.8)), Vector((0.0, 0.4, 3.1)), 35.0, False),
        (Vector((-12.0, 13.5, 5.5)), Vector((0.0, 0.4, 3.1)), 35.0, False),
        (Vector((11.5, -12.5, 6.2)), Vector((0.4, -0.4, 3.3)), 35.0, False),
        (Vector((10.5, 13.5, 4.2)), Vector((0.0, 1.0, 2.2)), 34.0, True),
    ]
    for i, (loc, tgt, lens, use_slope) in enumerate(shots):
        ground.hide_render = use_slope
        slope.hide_render = not use_slope
        _aim_camera(cam, loc, tgt, lens)
        scene.render.filepath = tmps[i]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)

    _stitch_2x2(tmps, out_path)
    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    tex_paths = load_shared_textures()
    mats = make_materials(tex_paths)
    obj = build_log_cabin(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_preview(obj)
    print(f"=== {ASSET_ID} Summary ===")
    print(f"glTF:       {gltf_path}")
    print(f"Preview:    {preview_path}")
    print(f"Textures:   {stats['textures']}")
    print(f"Size (Y-up): {[round(v, 3) for v in stats['size']]} min={[round(v, 3) for v in stats['aabb_min']]} max={[round(v, 3) for v in stats['aabb_max']]}")
    print(f"Tris:       {stats['tris']} | shells={stats['closed_shells']} (inverted={stats['inverted_shells']})")
    print(f"COLOR_0:    [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
