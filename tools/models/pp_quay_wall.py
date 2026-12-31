# SPDX-License-Identifier: CC0-1.0
"""Pass 2 Final Polish for `pp_quay_wall` (Riverbank Stone Quay Wall).

Modular waterfront promenade embankment wall tiled continuously along the
Millbrook Crossing riverside sprint.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Modular tile length: 8.000 m exact along Blender X (-4.000 m to +4.000 m),
  matching `pp_stone_wall`'s X-axis tiling convention so `landmarks.rs` /
  `scenery.rs` tile segments cleanly edge-to-edge without gaps or overlap.
- Width / thickness: ~1.20 m at promenade deck level (Blender Y = -0.60..+0.60 m),
  battering wider toward the riverbed on the water side (+Y) down to Z = -3.000 m
  with a closed bottom cap (`origin_at_base: false`, `lift_m: 0.0`).
- Promenade curb & coping: dressed granite coping slabs with beveled expansion
  joints reaching Z = +0.420 m (low parapet height for unobstructed river views).
- Waterfront railing & end piers: forged-iron rounded handrail + mid/lower rails,
  collared posts, and wrought-iron frieze rings reaching Z = +1.050 m, flanked by
  sturdy granite mooring piers with iron collar bands at X = +/-3.85 m, Z = +1.150 m.
- Seamless 512x512 procedural textures (`quay_wall_stone.png`, `quay_wall_iron.png`),
  opaque matte PBR (`roughness = 0.96`, `metallic = 0.0`, `specularFactor = 0.0`),
  default smooth shading with 44 deg `EDGE_SPLIT`, linear `COLOR_0 >= 0.27`,
  zero node transforms.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_quay_wall.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_quay_wall"
TILE_HALF_X = 4.00
BURIED_Z0 = -3.00
COPING_TOP_Z = 0.42
RAIL_TOP_Z = 1.05
PIER_TOP_Z = 1.15


# ---------------------------------------------------------------------------
# Colour & deterministic noise helpers
# ---------------------------------------------------------------------------


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def ao_col(
    v: float,
    cool: float = 0.0,
    warm: float = 0.0,
) -> tuple[float, float, float, float]:
    """Safe sRGB vertex AO colour (clamped >= 0.60 sRGB -> linear >= 0.31 >= 0.27)."""
    v = max(0.60, min(1.0, v))
    r = clamp01(v - cool * 0.055 + warm * 0.030)
    g = clamp01(v - cool * 0.015 + warm * 0.015)
    b = clamp01(v + cool * 0.040 - warm * 0.020)
    return (r, g, b, 1.0)


def _fract(x: float) -> float:
    return x - math.floor(x)


def _hash2(x: int, y: int, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def _vnoise(u: float, v: float, px: int, py: int, seed: float) -> float:
    x = u * px
    y = v * py
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0, x1 = ix % px, (ix + 1) % px
    y0, y1 = iy % py, (iy + 1) % py
    a = _hash2(x0, y0, seed)
    b = _hash2(x1, y0, seed)
    c = _hash2(x0, y1, seed)
    d = _hash2(x1, y1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _fbm(u: float, v: float, fx: int, fy: int, octaves: int, seed: float) -> float:
    val = 0.0
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        val += amp * _vnoise(u, v, fx, fy, seed + o * 13.7)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def _paint_png(filename: str, size: int, pixel_fn) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    img = bpy.data.images.new(filename, size, size, alpha=False)
    buf = [0.0] * (size * size * 4)
    lum_min = 1.0
    lum_max = 0.0
    lum_sum = 0.0
    for y in range(size):
        v = y / size
        for x in range(size):
            u = x / size
            r, g, b = pixel_fn(u, v)
            r, g, b = clamp01(r), clamp01(g), clamp01(b)
            lum = srgb_lum((r, g, b))
            if lum < lum_min:
                lum_min = lum
            if lum > lum_max:
                lum_max = lum
            lum_sum += lum
            i = (y * size + x) * 4
            buf[i : i + 4] = (r, g, b, 1.0)
    avg = lum_sum / (size * size)
    assert 0.18 <= lum_min and lum_max <= 0.88, (
        f"{filename}: sRGB luma [{lum_min:.4f}, {lum_max:.4f}] outside [0.18, 0.88]"
    )
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, filename)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} (luma min={lum_min:.3f} avg={avg:.3f} max={lum_max:.3f})")
    return path


# ---------------------------------------------------------------------------
# 512x512 seamless procedural textures (quay_wall_stone.png, quay_wall_iron.png)
# ---------------------------------------------------------------------------


def generate_textures() -> dict[str, str]:
    """Generate two 512x512 seamless matte stylized textures strictly within
    sRGB luminance 0.18..0.88."""
    # 1) quay_wall_stone.png: dressed heavy riverside granite ashlar blocks
    #    5 staggered courses, crisp mortar joints, subtle warm/cool alpine stone
    #    variation, gentle lichen warmth, and chiseled top-edge highlights.
    base_granite = hex_srgb(0x8D97A2)
    row_cuts = (
        (0.00, 0.34, 0.68, 1.00),
        (0.00, 0.18, 0.52, 0.84, 1.00),
        (0.00, 0.30, 0.64, 1.00),
        (0.00, 0.16, 0.48, 0.80, 1.00),
        (0.00, 0.36, 0.70, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = len(row_cuts)
        wob_v = (_fbm(u, v, 5, 5, 2, 1.7) - 0.5) * 0.014
        wob_u = (_fbm(u, v, 5, 5, 2, 8.3) - 0.5) * 0.012
        vv = (v + wob_v) % 1.0
        uu = (u + wob_u) % 1.0

        row = int(vv * rows) % rows
        v_loc = (vv * rows) % 1.0
        cuts = row_cuts[row]
        col = 0
        u0, u1 = 0.0, 1.0
        for ci in range(len(cuts) - 1):
            if cuts[ci] <= uu < cuts[ci + 1]:
                col = ci
                u0, u1 = cuts[ci], cuts[ci + 1]
                break

        blk_w = max(1e-4, u1 - u0)
        u_loc = (uu - u0) / blk_w
        h_blk = _hash2(col, row, 4.9)
        h_warm = _hash2(col + 7, row + 3, 9.2)

        # Dressed ashlar block tint (subtle warm/cool alpine granite)
        shade = 0.90 + h_blk * 0.18
        warm_t = (h_warm - 0.5) * 0.065
        grain = (_fbm(u, v, 10, 10, 3, 19.1) - 0.5) * 0.085
        speck = (_fbm(u, v, 24, 24, 2, 31.4) - 0.5) * 0.035

        # Subtle riverside moss/lichen warmth in quiet patches
        lichen = max(0.0, _fbm(u, v, 6, 6, 2, 47.2) - 0.62) * 0.32

        # Crisp mortar grooves + subtle dressed bevel highlight near top of block
        dv = min(v_loc, 1.0 - v_loc)
        du = min(u_loc, 1.0 - u_loc) * blk_w * rows
        mortar_v = 1.0 - clamp01((dv - 0.028) / 0.045)
        mortar_u = 1.0 - clamp01((du - 0.026) / 0.045)
        mortar = max(mortar_v, mortar_u)

        # Chiseled upper bevel catchlight & lower overhang shade
        bevel_hi = clamp01((v_loc - 0.80) / 0.16) * (1.0 - mortar) * 0.055
        bevel_lo = clamp01((0.18 - v_loc) / 0.16) * (1.0 - mortar) * 0.045

        r = base_granite[0] * shade + warm_t + grain + speck + bevel_hi - bevel_lo - lichen * 0.05
        g = base_granite[1] * shade + warm_t * 0.45 + grain + speck + bevel_hi - bevel_lo + lichen * 0.04
        b = base_granite[2] * shade - warm_t * 0.60 + grain + speck + bevel_hi - bevel_lo - lichen * 0.07

        # Blend recessed cool-slate mortar joint (luma ~0.34, safely >= 0.18)
        if mortar > 0.0:
            mr, mg, mb = (0.31, 0.35, 0.40)
            r = r * (1.0 - mortar) + mr * mortar
            g = g * (1.0 - mortar) + mg * mortar
            b = b * (1.0 - mortar) + mb * mortar

        return (clamp01(r), clamp01(g), clamp01(b))

    # 2) quay_wall_iron.png: matte forged dark slate-iron (#2A384E..#3A4B64)
    #    Strictly >= 0.18 sRGB luminance so iron reads rich and crisp at 1280x800.
    base_iron = hex_srgb(0x324259)

    def iron_px(u: float, v: float) -> tuple[float, float, float]:
        hammer = (_fbm(u, v, 10, 10, 3, 5.5) - 0.5) * 0.085
        brush = (_fbm(u, v, 4, 20, 2, 14.2) - 0.5) * 0.045
        patina = max(0.0, _fbm(u, v, 7, 7, 2, 27.8) - 0.58) * 0.09
        r = base_iron[0] + hammer + brush - patina * 0.15
        g = base_iron[1] + hammer + brush + patina * 0.25
        b = base_iron[2] + hammer * 1.1 + brush + patina * 0.35
        return (clamp01(r), clamp01(g), clamp01(b))

    return {
        "stone": _paint_png("quay_wall_stone.png", 512, stone_px),
        "iron": _paint_png("quay_wall_iron.png", 512, iron_px),
    }


# ---------------------------------------------------------------------------
# Matte PBR materials (texture * COLOR_0)
# ---------------------------------------------------------------------------

MAT_STONE = 0
MAT_IRON = 1


def make_textured_matte_material(name: str, image_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(image_path, check_existing=True)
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
# BMesh geometry helpers (default smooth shading + clean UVs + safe AO)
# ---------------------------------------------------------------------------


def _box_uv(p: Vector, n: Vector, uv_scale: float = 0.45) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x * uv_scale, p.y * uv_scale)
    if ax >= ay:
        return (p.y * uv_scale, p.z * uv_scale)
    return (p.x * uv_scale, p.z * uv_scale)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: list[Vector],
    mat_idx: int,
    cols: list[tuple[float, float, float, float]] | tuple[float, float, float, float],
    uv_scale: float = 0.45,
    smooth: bool = True,
) -> bmesh.types.BMFace:
    verts = [bm.verts.new(p) for p in pts]
    face = bm.faces.new(verts)
    face.material_index = mat_idx
    face.smooth = smooth
    face.normal_update()
    n = face.normal.copy()
    is_list = isinstance(cols, list)
    for i, loop in enumerate(face.loops):
        loop[uv_layer].uv = _box_uv(loop.vert.co, n, uv_scale)
        loop[col_layer] = cols[i] if is_list else cols
    return face


def add_prism(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0_bot: float,
    y1_bot: float,
    y0_top: float,
    y1_top: float,
    z0: float,
    z1: float,
    mat_idx: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    cap_bottom: bool = True,
    cap_top: bool = True,
    cap_ends: bool = True,
    uv_scale: float = 0.45,
) -> None:
    p000 = Vector((x0, y0_bot, z0))
    p100 = Vector((x1, y0_bot, z0))
    p110 = Vector((x1, y1_bot, z0))
    p010 = Vector((x0, y1_bot, z0))

    p001 = Vector((x0, y0_top, z1))
    p101 = Vector((x1, y0_top, z1))
    p111 = Vector((x1, y1_top, z1))
    p011 = Vector((x0, y1_top, z1))

    add_face(bm, uv_layer, col_layer, [p000, p100, p101, p001], mat_idx, [col_bot, col_bot, col_top, col_top], uv_scale)
    add_face(bm, uv_layer, col_layer, [p110, p010, p011, p111], mat_idx, [col_bot, col_bot, col_top, col_top], uv_scale)
    if cap_ends:
        add_face(bm, uv_layer, col_layer, [p010, p000, p001, p011], mat_idx, [col_bot, col_bot, col_top, col_top], uv_scale)
        add_face(bm, uv_layer, col_layer, [p100, p110, p111, p101], mat_idx, [col_bot, col_bot, col_top, col_top], uv_scale)
    if cap_top:
        add_face(bm, uv_layer, col_layer, [p001, p101, p111, p011], mat_idx, col_top, uv_scale)
    if cap_bottom:
        add_face(bm, uv_layer, col_layer, [p010, p110, p100, p000], mat_idx, col_bot, uv_scale)


def add_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    cap_bottom: bool = True,
    cap_top: bool = True,
    cap_ends: bool = True,
    uv_scale: float = 0.45,
) -> None:
    add_prism(
        bm, uv_layer, col_layer,
        x0, x1, y0, y1, y0, y1, z0, z1,
        mat_idx, col_bot, col_top,
        cap_bottom=cap_bottom, cap_top=cap_top, cap_ends=cap_ends,
        uv_scale=uv_scale,
    )


def add_frustum(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    hx0: float,
    hy0: float,
    hx1: float,
    hy1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    cap_bottom: bool = True,
    cap_top: bool = True,
    uv_scale: float = 0.45,
) -> None:
    b0 = Vector((cx - hx0, cy - hy0, z0))
    b1 = Vector((cx + hx0, cy - hy0, z0))
    b2 = Vector((cx + hx0, cy + hy0, z0))
    b3 = Vector((cx - hx0, cy + hy0, z0))

    t0 = Vector((cx - hx1, cy - hy1, z1))
    t1 = Vector((cx + hx1, cy - hy1, z1))
    t2 = Vector((cx + hx1, cy + hy1, z1))
    t3 = Vector((cx - hx1, cy + hy1, z1))

    add_face(bm, uv_layer, col_layer, [b0, b1, t1, t0], mat_idx, [col_bot, col_bot, col_top, col_top], uv_scale)
    add_face(bm, uv_layer, col_layer, [b1, b2, t2, t1], mat_idx, [col_bot, col_bot, col_top, col_top], uv_scale)
    add_face(bm, uv_layer, col_layer, [b2, b3, t3, t2], mat_idx, [col_bot, col_bot, col_top, col_top], uv_scale)
    add_face(bm, uv_layer, col_layer, [b3, b0, t0, t3], mat_idx, [col_bot, col_bot, col_top, col_top], uv_scale)
    if cap_top and hx1 > 1e-4 and hy1 > 1e-4:
        add_face(bm, uv_layer, col_layer, [t0, t1, t2, t3], mat_idx, col_top, uv_scale)
    if cap_bottom and hx0 > 1e-4 and hy0 > 1e-4:
        add_face(bm, uv_layer, col_layer, [b3, b2, b1, b0], mat_idx, col_bot, uv_scale)


def add_rounded_rail_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    cy: float,
    cz: float,
    ry: float,
    rz: float,
    segs: int,
    mat_idx: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
) -> None:
    """Smooth-shaded rounded horizontal rail running along X."""
    ring0: list[Vector] = []
    ring1: list[Vector] = []
    cols: list[tuple[float, float, float, float]] = []
    for i in range(segs):
        a = 2.0 * math.pi * i / segs
        ca, sa = math.cos(a), math.sin(a)
        ring0.append(Vector((x0, cy + ry * ca, cz + rz * sa)))
        ring1.append(Vector((x1, cy + ry * ca, cz + rz * sa)))
        t = 0.5 * (sa + 1.0)
        cols.append((
            col_bot[0] * (1.0 - t) + col_top[0] * t,
            col_bot[1] * (1.0 - t) + col_top[1] * t,
            col_bot[2] * (1.0 - t) + col_top[2] * t,
            1.0,
        ))
    for i in range(segs):
        j = (i + 1) % segs
        add_face(
            bm, uv_layer, col_layer,
            [ring0[i], ring0[j], ring1[j], ring1[i]],
            mat_idx, [cols[i], cols[j], cols[j], cols[i]],
            uv_scale=0.9, smooth=True,
        )


def add_beveled_buttress(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    chamfer: float,
    y_back_bot: float,
    y_front_bot: float,
    y_back_top: float,
    y_front_top: float,
    z0: float,
    z1: float,
    mat_idx: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    cap_bottom: bool = False,
    cap_top: bool = False,
    chamfer_left: bool = True,
    chamfer_right: bool = True,
) -> None:
    """Battered riverside stone buttress rib with chamfered front arrises."""
    cl = chamfer if chamfer_left else 0.0
    cr = chamfer if chamfer_right else 0.0

    def ring(yb: float, yf: float, z: float) -> list[Vector]:
        pts = [
            Vector((x0, yb, z)),
            Vector((x0, yf - cl, z)),
        ]
        if cl > 1e-4:
            pts.append(Vector((x0 + cl, yf, z)))
        if cr > 1e-4:
            pts.append(Vector((x1 - cr, yf, z)))
        pts.extend([
            Vector((x1, yf - cr, z)),
            Vector((x1, yb, z)),
        ])
        return pts

    rb = ring(y_back_bot, y_front_bot, z0)
    rt = ring(y_back_top, y_front_top, z1)
    n = len(rb)
    for i in range(n):
        j = (i + 1) % n
        # Reverse order so outward normal faces away from buttress center
        add_face(
            bm, uv_layer, col_layer,
            [rb[j], rb[i], rt[i], rt[j]],
            mat_idx, [col_bot, col_bot, col_top, col_top],
            uv_scale=0.45, smooth=True,
        )
    if cap_top:
        add_face(bm, uv_layer, col_layer, list(reversed(rt)), mat_idx, col_top, uv_scale=0.45, smooth=True)
    if cap_bottom:
        add_face(bm, uv_layer, col_layer, rb, mat_idx, col_bot, uv_scale=0.45, smooth=True)


def add_mooring_ring(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    wall_y: float,
    cz: float,
) -> None:
    """Smooth-shaded forged-iron mooring ring on beveled wall backplate + boss."""
    # Beveled backplate
    b_back = [
        Vector((cx - 0.125, wall_y - 0.02, cz - 0.125)),
        Vector((cx + 0.125, wall_y - 0.02, cz - 0.125)),
        Vector((cx + 0.125, wall_y - 0.02, cz + 0.125)),
        Vector((cx - 0.125, wall_y - 0.02, cz + 0.125)),
    ]
    b_front = [
        Vector((cx - 0.095, wall_y + 0.045, cz - 0.095)),
        Vector((cx + 0.095, wall_y + 0.045, cz - 0.095)),
        Vector((cx + 0.095, wall_y + 0.045, cz + 0.095)),
        Vector((cx - 0.095, wall_y + 0.045, cz + 0.095)),
    ]
    c_bk = ao_col(0.80, cool=0.2)
    c_fr = ao_col(0.95, cool=0.05)
    for i in range(4):
        j = (i + 1) % 4
        add_face(
            bm, uv_layer, col_layer,
            [b_back[j], b_back[i], b_front[i], b_front[j]],
            MAT_IRON, [c_bk, c_bk, c_fr, c_fr], uv_scale=1.0, smooth=True,
        )
    add_face(bm, uv_layer, col_layer, list(reversed(b_front)), MAT_IRON, c_fr, uv_scale=1.0, smooth=True)

    # Smooth 10x6 forged hanging ring in XZ plane
    ring_y = wall_y + 0.082
    ring_cz = cz - 0.112
    major_r = 0.112
    tube_r = 0.027
    n_ring = 10
    n_tube = 6
    rings: list[list[Vector]] = []
    for i in range(n_ring):
        a = 2.0 * math.pi * i / n_ring
        ca, sa = math.cos(a), math.sin(a)
        center = Vector((cx + major_r * ca, ring_y, ring_cz + major_r * sa))
        radial = Vector((ca, 0.0, sa))
        normal = Vector((0.0, 1.0, 0.0))
        sec = []
        for j in range(n_tube):
            b = 2.0 * math.pi * j / n_tube
            sec.append(center + radial * (tube_r * math.cos(b)) + normal * (tube_r * math.sin(b)))
        rings.append(sec)
    c_ring_hi = ao_col(0.98, cool=0.0)
    c_ring_lo = ao_col(0.82, cool=0.2)
    for i in range(n_ring):
        i2 = (i + 1) % n_ring
        t_z = 0.5 * (math.sin(2.0 * math.pi * i / n_ring) + 1.0)
        c_here = (
            c_ring_lo[0] * (1.0 - t_z) + c_ring_hi[0] * t_z,
            c_ring_lo[1] * (1.0 - t_z) + c_ring_hi[1] * t_z,
            c_ring_lo[2] * (1.0 - t_z) + c_ring_hi[2] * t_z,
            1.0,
        )
        for j in range(n_tube):
            j2 = (j + 1) % n_tube
            add_face(
                bm, uv_layer, col_layer,
                [rings[i][j], rings[i][j2], rings[i2][j2], rings[i2][j]],
                MAT_IRON, c_here, uv_scale=1.2, smooth=True,
            )


def add_frieze_ring(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    cz: float,
    major_r: float = 0.088,
    tube_r: float = 0.015,
) -> None:
    """Compact wrought-iron decorative ring accent in the upper railing frieze."""
    n_ring = 8
    n_tube = 4
    rings: list[list[Vector]] = []
    for i in range(n_ring):
        a = 2.0 * math.pi * i / n_ring
        ca, sa = math.cos(a), math.sin(a)
        center = Vector((cx + major_r * ca, cy, cz + major_r * sa))
        radial = Vector((ca, 0.0, sa))
        normal = Vector((0.0, 1.0, 0.0))
        sec = []
        for j in range(n_tube):
            b = 2.0 * math.pi * j / n_tube + math.pi * 0.25
            sec.append(center + radial * (tube_r * math.cos(b)) + normal * (tube_r * math.sin(b)))
        rings.append(sec)
    c_ring = ao_col(0.94, cool=0.05)
    for i in range(n_ring):
        i2 = (i + 1) % n_ring
        for j in range(n_tube):
            j2 = (j + 1) % n_tube
            add_face(
                bm, uv_layer, col_layer,
                [rings[i][j], rings[i][j2], rings[i2][j2], rings[i2][j]],
                MAT_IRON, c_ring, uv_scale=1.2, smooth=True,
            )


# ---------------------------------------------------------------------------
# Quay wall builder (Pass 2 final craftsmanship)
# ---------------------------------------------------------------------------


def build_quay_wall(
    mats: list[bpy.types.Material],
    asset_id: str = ASSET_ID,
    variant: str = "piers",
) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # ------------------------------------------------------------------
    # 1. Buried & waterline battered granite embankment (Z = -3.00..-0.06 m)
    #    Exact 8.000 m tile along X (-4.000..+4.000 m)
    #    Smooth continuous vertical AO: damp river base -> warm sunlit top
    # ------------------------------------------------------------------
    # Lower submerged footing (-3.00 to -1.55 m), closed bottom cap
    add_prism(
        bm, uv_layer, col_layer,
        -TILE_HALF_X, TILE_HALF_X,
        -0.70, 0.96,
        -0.64, 0.80,
        BURIED_Z0, -1.55,
        MAT_STONE,
        ao_col(0.62, cool=0.75),  # wet river-bed granite base (linear ~0.34 >= 0.27)
        ao_col(0.74, cool=0.45),  # waterline transition
        cap_bottom=True,
        cap_top=False,
        cap_ends=True,
        uv_scale=0.42,
    )

    # Mid embankment (-1.55 to -0.35 m)
    add_prism(
        bm, uv_layer, col_layer,
        -TILE_HALF_X, TILE_HALF_X,
        -0.64, 0.80,
        -0.59, 0.64,
        -1.55, -0.35,
        MAT_STONE,
        ao_col(0.74, cool=0.45),
        ao_col(0.90, cool=0.10),
        cap_bottom=False,
        cap_top=False,
        cap_ends=True,
        uv_scale=0.42,
    )

    # Upper embankment under-stringcourse shadow band (-0.35 to -0.06 m)
    add_prism(
        bm, uv_layer, col_layer,
        -TILE_HALF_X, TILE_HALF_X,
        -0.59, 0.64,
        -0.58, 0.60,
        -0.35, -0.06,
        MAT_STONE,
        ao_col(0.90, cool=0.10),
        ao_col(0.78, cool=0.22),  # crisp shadow tucked under stringcourse lip
        cap_bottom=False,
        cap_top=False,
        cap_ends=True,
        uv_scale=0.42,
    )

    # Projecting dressed granite stringcourse / quay fender band (-0.06 to +0.08 m)
    # Two-tier beveled profile for crisp travel-poster highlight
    add_prism(
        bm, uv_layer, col_layer,
        -TILE_HALF_X, TILE_HALF_X,
        -0.61, 0.67,
        -0.61, 0.67,
        -0.06, 0.03,
        MAT_STONE,
        ao_col(0.84, cool=0.15),
        ao_col(0.97, warm=0.10),
        cap_bottom=True,
        cap_top=False,
        cap_ends=True,
        uv_scale=0.48,
    )
    add_prism(
        bm, uv_layer, col_layer,
        -TILE_HALF_X, TILE_HALF_X,
        -0.61, 0.67,
        -0.57, 0.61,
        0.03, 0.08,
        MAT_STONE,
        ao_col(0.97, warm=0.10),
        ao_col(1.00, warm=0.15),
        cap_bottom=False,
        cap_top=True,
        cap_ends=True,
        uv_scale=0.48,
    )

    # 3 beveled battered granite buttress ribs on the riverside face (+Y)
    # Tile-end ribs stay flush at X = +/-4.000 m so adjacent tiles join into one wide pier rib
    buttress_specs = [
        (-TILE_HALF_X, -3.70, False, True),   # left tile-end rib (flush at -4.00)
        (-0.24, 0.24, True, True),            # central quay buttress rib
        (3.70, TILE_HALF_X, True, False),     # right tile-end rib (flush at +4.00)
    ]
    for bx0, bx1, ch_l, ch_r in buttress_specs:
        # Lower submerged buttress toe
        add_beveled_buttress(
            bm, uv_layer, col_layer,
            bx0, bx1, 0.055,
            0.78, 1.04,
            0.70, 0.88,
            BURIED_Z0, -1.55,
            MAT_STONE,
            ao_col(0.62, cool=0.70),
            ao_col(0.76, cool=0.40),
            cap_bottom=True,
            cap_top=False,
            chamfer_left=ch_l,
            chamfer_right=ch_r,
        )
        # Upper battered buttress shaft
        add_beveled_buttress(
            bm, uv_layer, col_layer,
            bx0, bx1, 0.050,
            0.70, 0.88,
            0.55, 0.72,
            -1.55, -0.14,
            MAT_STONE,
            ao_col(0.76, cool=0.40),
            ao_col(0.94, cool=0.05),
            cap_bottom=False,
            cap_top=False,
            chamfer_left=ch_l,
            chamfer_right=ch_r,
        )
        # Beveled buttress cap tucked cleanly under stringcourse (-0.14 to -0.06 m)
        add_beveled_buttress(
            bm, uv_layer, col_layer,
            bx0, bx1, 0.045,
            0.55, 0.72,
            0.54, 0.65,
            -0.14, -0.06,
            MAT_STONE,
            ao_col(0.94, cool=0.05),
            ao_col(0.84, cool=0.18),
            cap_bottom=False,
            cap_top=True,
            chamfer_left=ch_l,
            chamfer_right=ch_r,
        )

    # 2 smooth-shaded forged-iron mooring rings on the riverside face
    for rx in (-2.00, 2.00):
        add_mooring_ring(bm, uv_layer, col_layer, rx, 0.672, -0.58)

    # ------------------------------------------------------------------
    # 2. Low promenade parapet curb & beveled granite coping slabs
    #    Curb: Z = +0.08..+0.30 m with under-coping lip shadow
    #    6 dressed coping slabs with crisp beveled joint chamfers (top Z = +0.42 m)
    # ------------------------------------------------------------------
    add_box(
        bm, uv_layer, col_layer,
        -TILE_HALF_X, TILE_HALF_X,
        -0.56, 0.58,
        0.08, 0.30,
        MAT_STONE,
        ao_col(0.91, cool=0.08),
        ao_col(0.78, cool=0.20),  # crisp overhang AO directly beneath coping lip
        cap_bottom=False,
        cap_top=False,
        cap_ends=True,
        uv_scale=0.48,
    )

    n_slabs = 6
    x_span_start = -3.70
    x_span_end = 3.70
    slab_w = (x_span_end - x_span_start) / n_slabs
    joint_gap = 0.016
    for i in range(n_slabs):
        sx0 = x_span_start + i * slab_w + (joint_gap * 0.5 if i > 0 else 0.0)
        sx1 = x_span_start + (i + 1) * slab_w - (joint_gap * 0.5 if i < n_slabs - 1 else 0.0)
        # Main coping block body (Z = 0.30..0.375)
        add_box(
            bm, uv_layer, col_layer,
            sx0, sx1,
            -0.625, 0.645,
            0.30, 0.375,
            MAT_STONE,
            ao_col(0.84, cool=0.14),
            ao_col(0.97, warm=0.10),
            cap_bottom=True,
            cap_top=False,
            cap_ends=True,
            uv_scale=0.52,
        )
        # Crisp 4-sided beveled top chamfer on every slab (Z = 0.375..0.420 exact)
        # Bevels along both Y edges and X joint edges so slab joints catch light
        bx0 = sx0 + (0.022 if i > 0 else 0.008)
        bx1 = sx1 - (0.022 if i < n_slabs - 1 else 0.008)
        b0 = Vector((sx0, -0.625, 0.375))
        b1 = Vector((sx1, -0.625, 0.375))
        b2 = Vector((sx1, 0.645, 0.375))
        b3 = Vector((sx0, 0.645, 0.375))
        t0 = Vector((bx0, -0.580, COPING_TOP_Z))
        t1 = Vector((bx1, -0.580, COPING_TOP_Z))
        t2 = Vector((bx1, 0.600, COPING_TOP_Z))
        t3 = Vector((bx0, 0.600, COPING_TOP_Z))
        c_mid = ao_col(0.96, warm=0.08)
        c_top = ao_col(1.00, warm=0.18)
        add_face(bm, uv_layer, col_layer, [b0, b1, t1, t0], MAT_STONE, [c_mid, c_mid, c_top, c_top], 0.52)
        add_face(bm, uv_layer, col_layer, [b1, b2, t2, t1], MAT_STONE, [c_mid, c_mid, c_top, c_top], 0.52)
        add_face(bm, uv_layer, col_layer, [b2, b3, t3, t2], MAT_STONE, [c_mid, c_mid, c_top, c_top], 0.52)
        add_face(bm, uv_layer, col_layer, [b3, b0, t0, t3], MAT_STONE, [c_mid, c_mid, c_top, c_top], 0.52)
        add_face(bm, uv_layer, col_layer, [t0, t1, t2, t3], MAT_STONE, c_top, 0.52)

    # ------------------------------------------------------------------
    # 3. Sturdy granite mooring piers / bollards at both tile ends
    #    Centered at X = +/-3.85 m, strictly within X = [-4.000, +4.000],
    # ------------------------------------------------------------------
    # 3. End granite mooring piers (piers variant only) OR cast-iron harbour
    #    mooring bollard (bollard variant)
    # ------------------------------------------------------------------
    if variant == "piers":
        for side in (-1.0, 1.0):
            pcx = side * 3.85
            add_frustum(
                bm, uv_layer, col_layer,
                pcx, 0.02,
                0.15, 0.64,
                0.145, 0.60,
                0.30, 0.48,
                MAT_STONE,
                ao_col(0.84, cool=0.16),
                ao_col(0.96, warm=0.08),
                cap_bottom=True,
                cap_top=True,
                uv_scale=0.55,
            )
            add_frustum(
                bm, uv_layer, col_layer,
                pcx, 0.02,
                0.14, 0.56,
                0.13, 0.52,
                0.48, 0.96,
                MAT_STONE,
                ao_col(0.88, cool=0.10),
                ao_col(0.96, warm=0.06),
                cap_bottom=False,
                cap_top=False,
                uv_scale=0.55,
            )
            add_frustum(
                bm, uv_layer, col_layer,
                pcx, 0.02,
                0.142, 0.545,
                0.142, 0.545,
                0.89, 0.955,
                MAT_IRON,
                ao_col(0.84, cool=0.15),
                ao_col(0.96, cool=0.02),
                cap_bottom=True,
                cap_top=True,
                uv_scale=1.0,
            )
            add_frustum(
                bm, uv_layer, col_layer,
                pcx, 0.02,
                0.15, 0.585,
                0.15, 0.585,
                0.96, 1.05,
                MAT_STONE,
                ao_col(0.86, cool=0.12),
                ao_col(0.99, warm=0.12),
                cap_bottom=True,
                cap_top=False,
                uv_scale=0.55,
            )
            add_frustum(
                bm, uv_layer, col_layer,
                pcx, 0.02,
                0.15, 0.585,
                0.09, 0.44,
                1.05, PIER_TOP_Z,
                MAT_STONE,
                ao_col(0.97, warm=0.10),
                ao_col(1.00, warm=0.20),
                cap_bottom=False,
                cap_top=True,
                uv_scale=0.55,
            )

    if variant == "bollard":
        # Heavy cast-iron harbour mooring bollard centered in the open quay notch
        by = 0.14
        # Anchored octagonal iron deck plate (Z = 0.42..0.48 m)
        add_frustum(
            bm, uv_layer, col_layer,
            0.0, by,
            0.28, 0.28,
            0.24, 0.24,
            COPING_TOP_Z, 0.485,
            MAT_IRON,
            ao_col(0.80, cool=0.20),
            ao_col(0.94, cool=0.04),
            cap_bottom=True,
            cap_top=True,
            uv_scale=1.0,
        )
        # Waisted cast-iron bollard barrel (Z = 0.485..0.80 m)
        add_frustum(
            bm, uv_layer, col_layer,
            0.0, by,
            0.165, 0.165,
            0.135, 0.135,
            0.485, 0.72,
            MAT_IRON,
            ao_col(0.84, cool=0.14),
            ao_col(0.96, cool=0.02),
            cap_bottom=False,
            cap_top=False,
            uv_scale=1.0,
        )
        # Flared mooring lip / horn collar (Z = 0.72..0.85 m)
        add_frustum(
            bm, uv_layer, col_layer,
            0.0, by,
            0.135, 0.135,
            0.210, 0.210,
            0.72, 0.84,
            MAT_IRON,
            ao_col(0.86, cool=0.10),
            ao_col(0.99, warm=0.04),
            cap_bottom=False,
            cap_top=False,
            uv_scale=1.0,
        )
        # Beveled mushroom cap crowning the bollard (Z = 0.84..0.94 m)
        add_frustum(
            bm, uv_layer, col_layer,
            0.0, by,
            0.210, 0.210,
            0.120, 0.120,
            0.84, 0.94,
            MAT_IRON,
            ao_col(0.92, cool=0.04),
            ao_col(1.00, warm=0.08),
            cap_bottom=False,
            cap_top=True,
            uv_scale=1.0,
        )

    # ------------------------------------------------------------------
    # 4. Crisp forged-iron waterfront railing (Z = +0.42..+1.050 m)
    # ------------------------------------------------------------------
    rail_y = 0.22
    if variant == "piers":
        rail_spans = [(-3.72, 3.72, [-2.48, -1.24, 0.00, 1.24, 2.48])]
    elif variant == "railing":
        rail_spans = [(-4.00, 4.00, [-3.33, -2.00, -0.67, 0.67, 2.00, 3.33])]
    else:  # "bollard" — continuous outer rails framing a 2.3 m open harbour mooring notch
        rail_spans = [
            (-4.00, -1.15, [-3.30, -2.22, -1.15]),
            ( 1.15,  4.00, [ 1.15,  2.22,  3.30]),
        ]

    for rail_x0, rail_x1, post_xs in rail_spans:
        add_rounded_rail_x(
            bm, uv_layer, col_layer,
            rail_x0, rail_x1,
            rail_y, 1.018,
            0.038, 0.032,
            segs=8,
            mat_idx=MAT_IRON,
            col_bot=ao_col(0.84, cool=0.15),
            col_top=ao_col(1.00, cool=0.0),
        )
        add_rounded_rail_x(
            bm, uv_layer, col_layer,
            rail_x0, rail_x1,
            rail_y, 0.755,
            0.024, 0.020,
            segs=6,
            mat_idx=MAT_IRON,
            col_bot=ao_col(0.84, cool=0.15),
            col_top=ao_col(0.97, cool=0.0),
        )
        add_box(
            bm, uv_layer, col_layer,
            rail_x0, rail_x1,
            rail_y - 0.022, rail_y + 0.022,
            0.50, 0.532,
            MAT_IRON,
            ao_col(0.82, cool=0.18),
            ao_col(0.95, cool=0.05),
            uv_scale=0.9,
        )

        for px in post_xs:
            add_frustum(
                bm, uv_layer, col_layer,
                px, rail_y,
                0.068, 0.068,
                0.044, 0.044,
                COPING_TOP_Z, 0.485,
                MAT_IRON,
                ao_col(0.80, cool=0.22),
                ao_col(0.94, cool=0.06),
                cap_bottom=True,
                cap_top=True,
                uv_scale=1.0,
            )
            add_box(
                bm, uv_layer, col_layer,
                px - 0.032, px + 0.032,
                rail_y - 0.032, rail_y + 0.032,
                0.485, 0.99,
                MAT_IRON,
                ao_col(0.85, cool=0.14),
                ao_col(0.97, cool=0.02),
                cap_bottom=False,
                cap_top=False,
                uv_scale=1.0,
            )
            add_frustum(
                bm, uv_layer, col_layer,
                px, rail_y,
                0.048, 0.048,
                0.048, 0.048,
                0.725, 0.785,
                MAT_IRON,
                ao_col(0.86, cool=0.12),
                ao_col(0.98, cool=0.0),
                cap_bottom=True,
                cap_top=True,
                uv_scale=1.0,
            )
            add_frustum(
                bm, uv_layer, col_layer,
                px, rail_y,
                0.050, 0.050,
                0.042, 0.042,
                0.985, RAIL_TOP_Z,
                MAT_IRON,
                ao_col(0.90, cool=0.08),
                ao_col(1.00, cool=0.0),
                cap_bottom=True,
                cap_top=True,
                uv_scale=1.0,
            )

        bay_edges = [rail_x0] + [p for p in post_xs if p > rail_x0 + 0.05 and p < rail_x1 - 0.05] + [rail_x1]
        for i in range(len(bay_edges) - 1):
            bx0, bx1 = bay_edges[i], bay_edges[i + 1]
            if bx1 - bx0 < 0.45:
                continue
            for frac in (1.0 / 3.0, 2.0 / 3.0):
                bx = bx0 + (bx1 - bx0) * frac
                add_box(
                    bm, uv_layer, col_layer,
                    bx - 0.015, bx + 0.015,
                    rail_y - 0.015, rail_y + 0.015,
                    0.532, 0.99,
                    MAT_IRON,
                    ao_col(0.84, cool=0.16),
                    ao_col(0.96, cool=0.02),
                    cap_bottom=False,
                    cap_top=False,
                    uv_scale=1.0,
                )
            add_frieze_ring(bm, uv_layer, col_layer, 0.5 * (bx0 + bx1), rail_y, 0.878, major_r=0.092, tube_r=0.016)

    # All geometry helpers wind faces strictly outward; keep default smooth shading
    for f in bm.faces:
        f.smooth = True

    mesh = bpy.data.meshes.new(asset_id)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    for m in mats:
        mesh.materials.append(m)
    mesh.update()

    obj = bpy.data.objects.new(asset_id, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)

    # Selective sharp creases at 44 deg via EDGE_SPLIT (keeps curved rings/rails smooth)
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(44.0)
    mod.use_edge_sharp = False
    return obj


# ---------------------------------------------------------------------------
# glTF export & programmatic verification
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object, asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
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
        raise RuntimeError(f"glTF export failed for {asset_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Point external URIs strictly to ../textures/quay_wall_*.png and clean stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "iron" in raw:
            name = "quay_wall_iron.png"
        else:
            name = "quay_wall_stone.png"
        img["uri"] = f"../textures/{name}"
        img["name"] = name
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        exts = mat.setdefault("extensions", {})
        exts["KHR_materials_specular"] = {"specularFactor": 0.0}

    for node in doc.get("nodes", []):
        node.pop("translation", None)
        node.pop("rotation", None)
        node.pop("scale", None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


def _read_accessor(doc: dict, blob: bytes, index: int):
    acc = doc["accessors"][index]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    atype = acc["type"]
    ctype = acc["componentType"]
    if atype == "VEC3" and ctype == 5126:
        stride = bv.get("byteStride") or 12
        return [struct.unpack_from("<3f", blob, start + i * stride) for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5123:
        stride = bv.get("byteStride") or 2
        return [struct.unpack_from("<H", blob, start + i * stride)[0] for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5125:
        stride = bv.get("byteStride") or 4
        return [struct.unpack_from("<I", blob, start + i * stride)[0] for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5123:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 2)
        return [
            tuple(v / 65535.0 for v in struct.unpack_from(f"<{comps}H", blob, start + i * stride))
            for i in range(acc["count"])
        ]
    if atype in ("VEC3", "VEC4") and ctype == 5126:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 4)
        return [
            struct.unpack_from(f"<{comps}f", blob, start + i * stride)
            for i in range(acc["count"])
        ]
    raise RuntimeError(f"Unsupported accessor type={atype} componentType={ctype}")


def verify_gltf(path: str, expected_top_z: float = PIER_TOP_Z) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"unexpected node transform '{k}'"

    for img in doc.get("images", []):
        uri = img.get("uri", "")
        assert uri.startswith("../textures/quay_wall_"), f"bad texture URI: {uri}"
        disk = os.path.normpath(os.path.join(os.path.dirname(path), uri))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    surfaces = []

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"
            assert "COLOR_0" in attrs, "missing COLOR_0"
            assert "COLOR_1" not in attrs, "unexpected COLOR_1"
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            idx = _read_accessor(doc, blob, prim["indices"])
            tri_count = len(idx) // 3
            total_tris += tri_count
            mat_name = doc["materials"][prim["material"]]["name"]
            surfaces.append((mat_name, tri_count))
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
            cols = _read_accessor(doc, blob, attrs["COLOR_0"])
            for c in cols:
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    tile_len = mx[0] - mn[0]
    assert abs(tile_len - 8.0) < 1e-3, f"expected exact 8.000 m tile length, got {tile_len:.4f}"
    assert abs(mn[1] - BURIED_Z0) < 1e-3, f"expected buried depth {BURIED_Z0:.3f} m, got {mn[1]:.4f}"
    assert abs(mx[1] - expected_top_z) < 1e-3, f"expected top {expected_top_z:.3f} m, got {mx[1]:.4f}"
    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "tris": total_tris,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(doc.get("materials", [])),
        "surfaces": surfaces,
        "images": [img["uri"] for img in doc.get("images", [])],
    }


# ---------------------------------------------------------------------------
# 3-panel final preview sheet:
#   Top-left:  Riverside 3/4
#   Top-right: Promenade-side 3/4
#   Bottom:    2-tile seamless side-by-side tiling check (X = 0 & X = 8.0 m)
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam.location = loc
    forward = (target - loc).normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def _render_panel(
    obj: bpy.types.Object,
    placements: list[tuple[float, float, float, str]],
    out_path: str,
    res_x: int,
    res_y: int,
    cam_offset: Vector,
    target_z: float,
    pad_x: float = 1.12,
    pad_z: float = 1.38,
    plane_w: float = 22.0,
) -> None:
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    created = []
    for x_pos, y_pos, yaw_deg, name in placements:
        dup = obj.copy()
        dup.name = name
        dup.location = (x_pos, y_pos, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    # Translucent Z = 0 promenade datum & Z = -1.55 m river water plane
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (plane_w, 9.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("PromenadeDatum", (0.34, 0.42, 0.30, 1.0), alpha=0.32))
    created.append(gplane)

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, -1.55))
    wplane = bpy.context.active_object
    wplane.scale = (plane_w, 9.0, 1.0)
    wplane.data.materials.append(_make_simple_mat("WaterDatum", (0.14, 0.44, 0.58, 1.0), alpha=0.38))
    created.append(wplane)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -4.45, 0.0))
    dline = bpy.context.active_object
    dline.scale = (plane_w, 0.035, 0.035)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95))
    created.append(dline)

    bpy.context.view_layer.update()

    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for dup in created[: len(placements)]:
        for vert in dup.data.vertices:
            w = dup.matrix_world @ vert.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    centre = (mn + mx) * 0.5
    span = mx - mn

    scene = bpy.context.scene
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.48, 0.62, 0.74, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.6
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-28))

    bpy.ops.object.light_add(type="AREA", location=(8.0, -16.0, 7.0))
    fill = bpy.context.active_object
    fill.data.energy = 520.0
    fill.data.size = 14.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * pad_x
    height = span.z * pad_z
    vis_h = width * res_y / res_x
    if vis_h < height:
        width = height * res_x / res_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 160.0
    _aim_camera(
        cam,
        centre + cam_offset,
        Vector((centre.x, centre.y, target_z)),
    )
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 32
            bpy.ops.render.render(write_still=True)
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)


def render_final_preview(obj: bpy.types.Object) -> str:
    """Render 3-panel contact sheet:
      - Top row:  Riverside 3/4 (left) + Promenade-side 3/4 (right)
      - Bottom:   2-tile seamless side-by-side tiling check (X = 0.0 & X = 8.0 m)
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    top_path = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_top.png")
    bot_path = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_bot.png")

    w = 1600
    h_top = 560
    h_bot = 520
    bar = 6

    # Top row: Riverside 3/4 (left) + Promenade-side 3/4 (right)
    _render_panel(
        obj,
        [
            (-4.65, 0.0, 152.0, "riverside34"),
            (4.65, 0.0, -28.0, "promenade34"),
        ],
        top_path,
        w,
        h_top,
        cam_offset=Vector((0.0, -24.0, 4.2)),
        target_z=-0.55,
        pad_x=1.08,
        pad_z=1.32,
        plane_w=22.0,
    )

    # Bottom row: 2-tile seamless side-by-side tiling check (tiles at X = 0.0 & X = 8.0 m,
    # shifted by -4.0 m to center the seam at origin, turned slightly 3/4 on the riverside)
    yaw = math.radians(164.0)
    dx = 4.0 * math.cos(yaw)
    dy = 4.0 * math.sin(yaw)
    _render_panel(
        obj,
        [
            (-dx, -dy, 164.0, "tile_0"),
            (dx, dy, 164.0, "tile_1"),
        ],
        bot_path,
        w,
        h_bot,
        cam_offset=Vector((0.0, -28.0, 4.6)),
        target_z=-0.55,
        pad_x=1.06,
        pad_z=1.28,
        plane_w=24.0,
    )

    # Composite top + divider bar + bottom into final PNG
    img_top = bpy.data.images.load(top_path, check_existing=False)
    img_bot = bpy.data.images.load(bot_path, check_existing=False)
    total_h = h_bot + bar + h_top
    sheet = bpy.data.images.new(f"{ASSET_ID}_sheet", w, total_h, alpha=False)

    px_top = list(img_top.pixels[:])
    px_bot = list(img_bot.pixels[:])
    bar_row = [0.16, 0.22, 0.30, 1.0] * (w * bar)
    # Blender image pixels are bottom-to-top: bot first, then divider bar, then top
    sheet.pixels.foreach_set(px_bot + bar_row + px_top)
    sheet.update()
    sheet.filepath_raw = out_path
    sheet.file_format = "PNG"
    sheet.save()

    bpy.data.images.remove(img_top)
    bpy.data.images.remove(img_bot)
    bpy.data.images.remove(sheet)
    for tmp in (top_path, bot_path):
        if os.path.isfile(tmp):
            os.remove(tmp)

    print(f"rendered 3-panel preview {out_path} ({w}x{total_h})")
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def render_quay_variants_preview(
    q_railing: bpy.types.Object,
    q_bollard: bpy.types.Object,
    q_piers: bpy.types.Object,
) -> str:
    """Cycles render of all 3 quay wall variants chained end-to-end (24 m waterfront)."""
    out_path = os.path.join(PREVIEW_DIR, "pp_quay_wall_variants.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT") or o.name.startswith("Preview"):
            bpy.data.objects.remove(o, do_unlink=True)

    q_railing.location = Vector((-8.0, 0.0, 0.0))
    q_bollard.location = Vector((0.0, 0.0, 0.0))
    q_piers.location = Vector((8.0, 0.0, 0.0))

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 640
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = bpy.data.worlds.new("QuayVariantsWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.62, 0.78, 0.90, 1.0)
        bg.inputs["Strength"].default_value = 0.85

    sun_d = bpy.data.lights.new("SunQW", type="SUN")
    sun_d.energy = 3.0
    sun_d.color = (1.0, 0.96, 0.86)
    sun_o = bpy.data.objects.new("SunQW", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = Vector((-0.45, -0.55, -0.68)).normalized().to_track_quat("-Z", "Y").to_euler()

    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 18.0, -1.4))
    water = bpy.context.active_object
    water.name = "PreviewWaterQW"
    water.data.materials.append(_make_simple_mat("RiverWaterQW", (0.20, 0.42, 0.56, 1.0)))

    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, -40.55, 0.0))
    prom = bpy.context.active_object
    prom.name = "PreviewPromQW"
    prom.data.materials.append(_make_simple_mat("PromenadeQW", (0.48, 0.48, 0.46, 1.0)))

    cam_d = bpy.data.cameras.new("CamQW")
    cam_d.lens = 36.0
    cam_o = bpy.data.objects.new("CamQW", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    _aim_camera(cam_o, Vector((-10.0, 16.5, 4.2)), Vector((0.0, 0.0, 0.15)))

    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    for q in (q_railing, q_bollard, q_piers):
        q.location = Vector((0.0, 0.0, 0.0))
    return out_path


def main() -> int:
    clear_scene()
    stone_tex = os.path.join(TEX_DIR, "quay_wall_stone.png")
    iron_tex = os.path.join(TEX_DIR, "quay_wall_iron.png")
    if os.path.isfile(stone_tex) and os.path.isfile(iron_tex):
        tex_paths = {"stone": stone_tex, "iron": iron_tex}
    else:
        tex_paths = generate_textures()
    mats = [
        make_textured_matte_material("QuayStone", tex_paths["stone"]),
        make_textured_matte_material("QuayIron", tex_paths["iron"]),
    ]
    q_piers = build_quay_wall(mats, ASSET_ID, variant="piers")
    q_railing = build_quay_wall(mats, "pp_quay_wall_railing", variant="railing")
    q_bollard = build_quay_wall(mats, "pp_quay_wall_bollard", variant="bollard")

    for aid, obj, top_z in (
        (ASSET_ID, q_piers, PIER_TOP_Z),
        ("pp_quay_wall_railing", q_railing, RAIL_TOP_Z),
        ("pp_quay_wall_bollard", q_bollard, RAIL_TOP_Z),
    ):
        gltf_path = export_gltf(obj, aid)
        stats = verify_gltf(gltf_path, expected_top_z=top_z)
        mn = stats["aabb_min"]
        mx = stats["aabb_max"]
        sz = stats["size"]
        rad = max(math.hypot(mn[0], mn[2]), math.hypot(mx[0], mx[2]), math.hypot(mn[0], mx[2]), math.hypot(mx[0], mn[2]))
        print(
            f"VERIFIED {aid}: tris={stats['tris']} surfs={stats['surfaces']} "
            f"aabb_min={[round(v, 3) for v in mn]} aabb_size={[round(v, 3) for v in sz]} "
            f"rad={rad:.3f} c0=[{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}]"
        )

    preview_path = render_quay_variants_preview(q_railing, q_bollard, q_piers)
    print(f"PREVIEW: {preview_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
