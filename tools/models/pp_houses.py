# SPDX-License-Identifier: CC0-1.0
"""Alpine valley village houses for Penguin Pass (Slice B of docs/alpine-village.md).

Authors two handcrafted alpine village houses in Blender 5.3 matching the
Stylized Graphic Travel-Poster art direction (`docs/art-direction.md`) and
Blender-to-Godot contract (`docs/blender-assets.md`):

1. `pp_house_1.gltf` — Classic Alpine Chalet (~8.0 x 6.8 m footprint, ~7.6 m
   above-ground height, 700-1,300 tris). Battered granite stone ground floor
   with buried footing to glTF Y = -1.20 m, recessed oak plank door with stone
   entry steps, warm cream plaster upper walls with chunky oak corner posts and
   horizontal beams, cantilevered front timber balcony with carved solid
   balusters and window flower boxes, recessed framed windows with sunlit panes
   and alpine-green shutters, deep overhanging weathered slate gable roof with
   exposed purlins, and a stout corbelled granite chimney.

2. `pp_house_2.gltf` — Tall Narrow Village Townhouse / Bakery (~6.4 x 8.2 m
   footprint, ~9.2 m above-ground height, 700-1,300 tris). Taller 2.5-story
   silhouette for village skyline rhythm. Battered granite ground floor with
   buried footing to glTF Y = -1.20 m, wide timber-framed bakery shop window
   under a cantilevered striped ember-and-cream awning canopy, recessed entry
   door with stone steps, half-timbered cream plaster upper stories and steep
   gable, steep pitched weathered slate roof with a crisp side roof dormer,
   recessed windows with ember and alpine-green shutters, and tall granite
   chimney.

Both houses have ground contact at Blender Z = 0.0 m (glTF Y = 0.0 m) and
solid battered granite foundations extending down to Z = -1.20 m (glTF Y =
-1.20 m). Manifest entries therefore use `origin_at_base: false`, `lift_m: 0.0`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_houses.py"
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

# ---------------------------------------------------------------------------
# Palette & colour conversion (sRGB <-> Linear, docs/alpine-village.md)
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


def srgb_to_lin(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def lin_to_srgb(c: float) -> float:
    c = clamp01(c)
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * (c ** (1.0 / 2.4)) - 0.055


# Average sRGB of house_plaster.png so vertex-tinted Plaster surfaces hit exact
# palette hues after linear multiplication (texture * COLOR_0).
PLASTER_AVG_SRGB = (0.878, 0.844, 0.782)
PLASTER_AVG_LIN = tuple(srgb_to_lin(v) for v in PLASTER_AVG_SRGB)


def plaster_tint(target_hex: int, scale: float = 1.0) -> tuple[float, float, float, float]:
    """Compute sRGB vertex colour for the Plaster material so that
    `house_plaster.png * COLOR_0` reproduces `target_hex` in linear space."""
    sr, sg, sb = hex_srgb(target_hex)
    out = []
    for ch, p_lin in zip((sr, sg, sb), PLASTER_AVG_LIN):
        t_lin = srgb_to_lin(clamp01(ch * scale))
        v_lin = clamp01(t_lin / max(p_lin, 1e-4))
        out.append(lin_to_srgb(v_lin))
    return (out[0], out[1], out[2], 1.0)


def ao_col(v: float, cool: float = 0.0) -> tuple[float, float, float, float]:
    """Neutral or subtly cool-tinted AO vertex colour (kept >= 0.68 sRGB)."""
    return (
        clamp01(v - cool * 0.04),
        clamp01(v - cool * 0.015),
        clamp01(v + cool * 0.03),
        1.0,
    )


# Shared village palette accents (all final rendered sRGB lumas strictly >= 0.18)
COL_GREEN_SHUTTER_B = plaster_tint(0x3E786B, 0.90)
COL_GREEN_SHUTTER_T = plaster_tint(0x3E786B, 1.04)
COL_EMBER_B = plaster_tint(0xF08A4B, 0.90)
COL_EMBER_T = plaster_tint(0xF08A4B, 1.02)
COL_CREAM_STRIPE_B = ao_col(0.92, 0.05)
COL_CREAM_STRIPE_T = ao_col(1.00, 0.0)
COL_GLASS_B = plaster_tint(0xF4D484, 0.86)
COL_GLASS_T = plaster_tint(0xF4D484, 1.02)
COL_INK_B = plaster_tint(0x28354A, 0.96)
COL_INK_T = plaster_tint(0x2E3E56, 1.04)
COL_LEAF_B = plaster_tint(0x3E786B, 0.86)
COL_LEAF_T = plaster_tint(0x4A7A42, 1.04)
COL_FLOWER_A = plaster_tint(0xF08A4B, 1.02)
COL_FLOWER_B = plaster_tint(0xFFD166, 1.00)

# Material slot indices (identical across both houses)
MAT_STONE = 0
MAT_PLASTER = 1
MAT_TIMBER = 2
MAT_ROOF = 3

# Shared buried foundation depth (Blender Z = -1.20 m -> glTF Y = -1.20 m)
FOOT_Z0 = -1.20

# World-aligned ashlar block size (4 courses across 512 px)
STONE_BLOCK_W = 0.48
STONE_BLOCK_H = 0.28


# ---------------------------------------------------------------------------
# Deterministic periodic noise & 512x512 seamless matte painterly textures
# ---------------------------------------------------------------------------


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
    min_lum = 1.0
    max_lum = 0.0
    sum_lum = 0.0
    for y in range(size):
        v = y / size
        for x in range(size):
            u = x / size
            r, g, b = pixel_fn(u, v)
            r, g, b = clamp01(r), clamp01(g), clamp01(b)
            lum = srgb_lum((r, g, b))
            min_lum = min(min_lum, lum)
            max_lum = max(max_lum, lum)
            sum_lum += lum
            i = (y * size + x) * 4
            buf[i : i + 4] = (r, g, b, 1.0)
    avg_lum = sum_lum / (size * size)
    assert 0.18 <= min_lum and max_lum <= 0.88, (
        f"{filename} luma [{min_lum:.3f}, {max_lum:.3f}] outside [0.18, 0.88]"
    )
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, filename)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} (luma min={min_lum:.3f} avg={avg_lum:.3f} max={max_lum:.3f})")
    return path


def generate_textures() -> dict[str, str]:
    """Generate four 512x512 seamless matte painterly textures (`house_*.png`)."""

    # 1) house_stone.png — Hand-dressed alpine granite ashlar (#7A838E - #98A2AD)
    base_stone = hex_srgb(0x88919B)
    row_cuts = (
        (0.00, 0.27, 0.53, 0.78, 1.00),
        (0.00, 0.20, 0.48, 0.73, 1.00),
        (0.00, 0.30, 0.57, 0.83, 1.00),
        (0.00, 0.17, 0.43, 0.74, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        wob_v = (_fbm(u, v, 4, 4, 2, 2.3) - 0.5) * 0.016
        wob_u = (_fbm(u, v, 4, 4, 2, 6.7) - 0.5) * 0.013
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

        h_blk = _hash2(col, row, 1.9)
        h_cool = _hash2(col + 13, row + 7, 3.3)
        h_warm = _hash2(col + 29, row + 11, 5.7)

        tone = 0.88 + 0.22 * h_blk
        cool = (h_cool - 0.5) * 0.042
        warm = (h_warm - 0.5) * 0.028

        n_broad = _fbm(u, v, 5, 5, 3, 4.8)
        n_facet = _fbm(u, v, 10, 10, 2, 12.1)
        grain = 0.92 + 0.11 * n_broad + 0.04 * (n_facet - 0.5)

        bevel = 1.0 + 0.065 * clamp01((v_loc - 0.82) / 0.13) - 0.065 * clamp01((0.15 - v_loc) / 0.11)

        edge_v = min(v_loc, 1.0 - v_loc)
        edge_u = min(uu - u0, u1 - uu) * rows
        mortar_w = 0.052
        m_fac = min(clamp01(edge_v / mortar_w), clamp01(edge_u / mortar_w))
        m_smooth = m_fac * m_fac * (3.0 - 2.0 * m_fac)

        sr = (base_stone[0] + warm - cool * 0.4) * tone * grain * bevel
        sg = (base_stone[1] + warm * 0.35) * tone * grain * bevel
        sb = (base_stone[2] + cool - warm * 0.25) * tone * grain * bevel

        mr, mg, mb = 0.35, 0.39, 0.44
        r = mr + (sr - mr) * m_smooth
        g = mg + (sg - mg) * m_smooth
        b = mb + (sb - mb) * m_smooth
        return (r, g, b)

    # 2) house_plaster.png — Warm cream alpine lime plaster (#EFE6D4 - #E5D6BC, luma <= 0.88)
    def plaster_px(u: float, v: float) -> tuple[float, float, float]:
        n_macro = _fbm(u, v, 4, 4, 3, 21.3)
        n_trowel = _fbm(u, v, 10, 6, 3, 37.1)
        n_fine = _fbm(u, v, 20, 20, 2, 53.9)
        tone = 0.962 + 0.046 * (n_macro - 0.5) + 0.032 * (n_trowel - 0.5) + 0.014 * (n_fine - 0.5)
        warm = (n_macro - 0.5) * 0.016
        r = PLASTER_AVG_SRGB[0] * tone + warm
        g = PLASTER_AVG_SRGB[1] * tone + warm * 0.45
        b = PLASTER_AVG_SRGB[2] * tone - warm * 0.40
        return (min(0.895, r), min(0.875, g), min(0.835, b))

    # 3) house_timber.png — Warm alpine oak / chestnut timber (#7C5334 - #9E6D44)
    base_oak = hex_srgb(0x94633B)

    def timber_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 4
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 5, 4.1)
        h2 = _hash2(plank + 17, 9, 8.3)

        tone = 0.89 + 0.19 * h1
        warm = (h2 - 0.5) * 0.036

        u_warp = (u + (_fbm(u, v, 4, 2, 2, 15.7) - 0.5) * 0.04) % 1.0
        fib_broad = _fbm(u_warp, v, 10, 2, 3, 19.9)
        fib_fine = _fbm(u_warp, v, 24, 4, 2, 28.1)
        grain = 0.89 + 0.16 * fib_broad + 0.05 * (fib_fine - 0.5)

        edge = min(u_loc, 1.0 - u_loc)
        seam = 0.78 + 0.22 * clamp01(edge / 0.05)

        weather = 0.95 + 0.05 * math.sin(v * 2.0 * math.pi + h1 * 4.5)
        scale = tone * grain * seam * weather
        r = (base_oak[0] + warm) * scale
        g = (base_oak[1] + warm * 0.45) * scale
        b = (base_oak[2] - warm * 0.30) * scale
        return (r, g, b)

    # 4) house_roof.png — Weathered alpine slate roof tiles (#3B485B - #4C5C73, strictly >= 0.18 luma)
    base_slate = hex_srgb(0x49586E)

    def roof_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 8
        cols = 8
        row = int(v * rows) % rows
        v_loc = (v * rows) % 1.0
        u_shift = (u + (0.5 / cols if row % 2 == 1 else 0.0)) % 1.0
        col = int(u_shift * cols) % cols
        u_loc = (u_shift * cols) % 1.0

        h_tone = _hash2(col, row, 9.1)
        h_cool = _hash2(col + 23, row + 11, 14.3)
        h_weath = _hash2(col + 41, row + 19, 27.7)

        tone = 0.86 + 0.28 * h_tone
        cool = (h_cool - 0.5) * 0.045

        # Broad painterly mineral variation across slates
        n_broad = _fbm(u, v, 6, 6, 3, 61.2)
        n_grain = _fbm(u, v, 16, 8, 2, 73.5)
        grain = 0.92 + 0.11 * n_broad + 0.04 * (n_grain - 0.5)

        # Horizontal overlap shadow at tile butt (v_loc near 0) and sunlit bevel
        if v_loc < 0.085:
            shade = 0.70 + 0.25 * (v_loc / 0.085)
        elif v_loc < 0.165:
            shade = 1.09 - 0.07 * ((v_loc - 0.085) / 0.08)
        else:
            shade = 1.02 - 0.12 * ((v_loc - 0.165) / 0.835)

        # Crisp vertical joint between adjacent slates (kept above 0.18 luma)
        gap = min(u_loc, 1.0 - u_loc)
        if gap < 0.038:
            shade *= 0.72 + 0.28 * (gap / 0.038)

        r = (base_slate[0] - cool * 0.35) * tone * grain * shade
        g = (base_slate[1] + cool * 0.10) * tone * grain * shade
        b = (base_slate[2] + cool * 0.55) * tone * grain * shade

        # Subtle pale-sage alpine patina on a few weathered slates
        if h_weath > 0.78 and v_loc < 0.34:
            m = (1.0 - v_loc / 0.34) * (h_weath - 0.78) * 1.15
            m = clamp01(min(0.28, m))
            r = r * (1.0 - m) + 0.38 * m
            g = g * (1.0 - m) + 0.44 * m
            b = b * (1.0 - m) + 0.40 * m

        # Guarantee strict >= 0.195 sRGB luminance floor even in shadow joints
        lum = srgb_lum((r, g, b))
        if lum < 0.195:
            boost = 0.195 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (r, g, b)

    return {
        "stone": _paint_png("house_stone.png", 512, stone_px),
        "plaster": _paint_png("house_plaster.png", 512, plaster_px),
        "timber": _paint_png("house_timber.png", 512, timber_px),
        "roof": _paint_png("house_roof.png", 512, roof_px),
    }


# ---------------------------------------------------------------------------
# Geometry helpers (outward CCW directly, world-aligned UVs, linear COLOR_0)
# ---------------------------------------------------------------------------


def _face_normal(pts: list[Vector]) -> Vector:
    a = pts[1] - pts[0]
    b = pts[2] - pts[0]
    n = a.cross(b)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _stone_uv(p: Vector, n: Vector) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x / (STONE_BLOCK_W * 4.0), p.y / (STONE_BLOCK_W * 4.0))
    if ay >= ax:
        return (p.x / (STONE_BLOCK_W * 4.0), p.z / (STONE_BLOCK_H * 4.0))
    return (p.y / (STONE_BLOCK_W * 4.0), p.z / (STONE_BLOCK_H * 4.0))


def _plaster_uv(p: Vector, n: Vector) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x / 2.6, p.y / 2.6)
    if ay >= ax:
        return (p.x / 2.6, p.z / 2.6)
    return (p.y / 2.6, p.z / 2.6)


def _timber_uv(p: Vector, n: Vector, grain_axis: str = "z") -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if grain_axis == "z":
        across = p.x if ay >= ax else p.y
        along = p.z
    elif grain_axis == "x":
        across = p.z if ay >= az else p.y
        along = p.x
    else:
        across = p.z if ax >= az else p.x
        along = p.y
    return (across / 0.85, along / 1.50)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    corners,
    expected_normal,
    material: int,
    colors=None,
    grain_axis: str = "z",
    explicit_uvs=None,
) -> None:
    """Create one outward-facing polygon; reverses winding if dot(n, expected) < 0."""
    pts = [Vector(c) for c in corners]
    exp = Vector(expected_normal)
    exp = exp.normalized() if exp.length > 1e-8 else Vector((0.0, 0.0, 1.0))

    cols = list(colors) if colors is not None else [(1.0, 1.0, 1.0, 1.0)] * len(pts)
    uvs = list(explicit_uvs) if explicit_uvs is not None else None

    if _face_normal(pts).dot(exp) < 0.0:
        pts.reverse()
        cols.reverse()
        if uvs is not None:
            uvs.reverse()

    verts = [bm.verts.new(p) for p in pts]
    try:
        face = bm.faces.new(verts)
    except ValueError:
        return
    face.material_index = material
    face.smooth = False
    n = _face_normal(pts)

    for idx, (loop, p) in enumerate(zip(face.loops, pts)):
        if uvs is not None:
            loop[uv_layer].uv = uvs[idx]
        elif material == MAT_STONE:
            loop[uv_layer].uv = _stone_uv(p, n)
        elif material == MAT_TIMBER:
            loop[uv_layer].uv = _timber_uv(p, n, grain_axis)
        else:
            loop[uv_layer].uv = _plaster_uv(p, n)
        loop[col_layer] = cols[idx]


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
    material: int,
    col_bot: tuple[float, float, float, float] = (0.90, 0.90, 0.91, 1.0),
    col_top: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0),
    grain_axis: str = "auto",
    skip_faces: tuple[str, ...] = (),
) -> None:
    """Outward-wound axis-aligned box with optional hidden-face culling.

    `skip_faces` accepts any subset of ("-x", "+x", "-y", "+y", "-z", "+z")
    so wall-mounted trim never wastes triangles on invisible interior faces.
    """
    if x1 - x0 <= 1e-6 or y1 - y0 <= 1e-6 or z1 - z0 <= 1e-6:
        return
    if grain_axis == "auto":
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        if dz >= dx and dz >= dy:
            grain_axis = "z"
        elif dx >= dy:
            grain_axis = "x"
        else:
            grain_axis = "y"

    c000 = Vector((x0, y0, z0))
    c100 = Vector((x1, y0, z0))
    c110 = Vector((x1, y1, z0))
    c010 = Vector((x0, y1, z0))
    c001 = Vector((x0, y0, z1))
    c101 = Vector((x1, y0, z1))
    c111 = Vector((x1, y1, z1))
    c011 = Vector((x0, y1, z1))

    all_faces = (
        ("-y", (c000, c100, c101, c001), Vector((0, -1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+x", (c100, c110, c111, c101), Vector((1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+y", (c110, c010, c011, c111), Vector((0, 1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("-x", (c010, c000, c001, c011), Vector((-1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+z", (c001, c101, c111, c011), Vector((0, 0, 1)), [col_top] * 4),
        ("-z", (c000, c010, c110, c100), Vector((0, 0, -1)), [col_bot] * 4),
    )
    for tag, pts, n, cols in all_faces:
        if tag in skip_faces:
            continue
        add_face(
            bm, uv_layer, col_layer, pts, n, material,
            colors=cols, grain_axis=grain_axis,
        )


def add_frustum(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    hx0: float,
    hy0: float,
    hx1: float,
    hy1: float,
    material: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    cap_bottom: bool = False,
    cap_top: bool = False,
    grain_axis: str = "z",
) -> None:
    """Outward-wound 4-sided tapered frustum for battered stone plinths & caps."""
    b = [
        Vector((cx - hx0, cy - hy0, z0)),
        Vector((cx + hx0, cy - hy0, z0)),
        Vector((cx + hx0, cy + hy0, z0)),
        Vector((cx - hx0, cy + hy0, z0)),
    ]
    t = [
        Vector((cx - hx1, cy - hy1, z1)),
        Vector((cx + hx1, cy - hy1, z1)),
        Vector((cx + hx1, cy + hy1, z1)),
        Vector((cx - hx1, cy + hy1, z1)),
    ]
    centre = Vector((cx, cy, 0.5 * (z0 + z1)))
    for i in range(4):
        j = (i + 1) % 4
        quad = (b[i], b[j], t[j], t[i])
        mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
        out_hint = Vector((mid.x - centre.x, mid.y - centre.y, 0.0))
        n_real = _face_normal(list(quad))
        if n_real.dot(out_hint) < 0.0:
            n_real = -n_real
        add_face(
            bm, uv_layer, col_layer, quad, n_real, material,
            colors=[col_bot, col_bot, col_top, col_top], grain_axis=grain_axis,
        )
    if cap_top:
        add_face(
            bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), Vector((0, 0, 1)),
            material, colors=[col_top] * 4, grain_axis=grain_axis,
        )
    if cap_bottom:
        add_face(
            bm, uv_layer, col_layer, (b[0], b[3], b[2], b[1]), Vector((0, 0, -1)),
            material, colors=[col_bot] * 4, grain_axis=grain_axis,
        )


def add_oriented_beam(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    w_perp: float,
    w_thick: float,
    plane: str,
    material: int,
    col0: tuple[float, float, float, float],
    col1: tuple[float, float, float, float],
    cap_ends: bool = False,
) -> None:
    """Solid diagonal timber brace/strut in either 'xz' or 'yz' plane."""
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    d = axis / length
    if plane == "xz":
        perp = Vector((-d.z, 0.0, d.x)).normalized() * (w_perp * 0.5)
        thick = Vector((0.0, w_thick * 0.5, 0.0))
    else:
        perp = Vector((0.0, -d.z, d.y)).normalized() * (w_perp * 0.5)
        thick = Vector((w_thick * 0.5, 0.0, 0.0))

    b = [p0 - perp - thick, p0 + perp - thick, p0 + perp + thick, p0 - perp + thick]
    t = [p1 - perp - thick, p1 + perp - thick, p1 + perp + thick, p1 - perp + thick]
    centre = (p0 + p1) * 0.5

    def beam_uv(p: Vector) -> tuple[float, float]:
        rel = p - p0
        along = rel.dot(d)
        across = rel.dot(perp.normalized()) + rel.dot(thick.normalized())
        return (across / 0.85, along / 1.50)

    for i in range(4):
        j = (i + 1) % 4
        quad = (b[i], b[j], t[j], t[i])
        mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
        out_hint = mid - centre
        out_hint -= d * out_hint.dot(d)
        uvs = [beam_uv(pt) for pt in quad]
        add_face(
            bm, uv_layer, col_layer, quad, out_hint, material,
            colors=[col0, col0, col1, col1], explicit_uvs=uvs,
        )
    if cap_ends:
        add_face(bm, uv_layer, col_layer, (b[0], b[3], b[2], b[1]), -d, material, [col0] * 4)
        add_face(bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), d, material, [col1] * 4)


# ---------------------------------------------------------------------------
# Reusable Architectural Assemblies (Windows, Doors, Steps, Flower Boxes,
# Chimneys, Gable Roofs)
# ---------------------------------------------------------------------------


def _wall_box(
    bm, uv, col,
    wall_axis: str,
    outer_coord: float,
    sign: float,
    u0: float, u1: float,
    d_in: float, d_out: float,
    z0: float, z1: float,
    material: int,
    col_bot, col_top,
    grain_axis: str = "auto",
    skip_back: bool = True,
    extra_skip: tuple[str, ...] = (),
) -> None:
    """Place a box relative to a wall face (`wall_axis`='y' or 'x', `sign`=+1 or -1).

    `d_in` extends into the wall (positive = embedded into masonry/plaster).
    `d_out` extends outward past `outer_coord` (positive = proud of wall).
    """
    if sign > 0:
        da, db = outer_coord - d_in, outer_coord + d_out
        back_tag = f"-{wall_axis}"
    else:
        da, db = outer_coord - d_out, outer_coord + d_in
        back_tag = f"+{wall_axis}"

    skips = list(extra_skip)
    if skip_back:
        skips.append(back_tag)

    if wall_axis == "y":
        add_box(bm, uv, col, u0, u1, da, db, z0, z1, material, col_bot, col_top, grain_axis, tuple(skips))
    else:
        ga = {"x": "y", "y": "x", "z": "z", "auto": "auto"}[grain_axis]
        add_box(bm, uv, col, da, db, u0, u1, z0, z1, material, col_bot, col_top, ga, tuple(skips))


def add_window(
    bm, uv, col,
    wall_axis: str,
    outer_coord: float,
    sign: float,
    u0: float, u1: float,
    z0: float, z1: float,
    shutter_col: tuple[tuple[float, float, float, float], tuple[float, float, float, float]] | None = None,
    muntin_cols: int = 2,
    muntin_rows: int = 2,
    flower_box: bool = False,
    embed: float = 0.02,
) -> None:
    """Recessed framed alpine window with sunlit glass pane, chunky oak casing,
    projecting sill & header, cross muntins, optional painted wooden shutters,
    and optional timber flower box with alpine geraniums."""
    w = u1 - u0
    h = z1 - z0
    fw = 0.085  # bold frame width readable at 800p

    c_oak_b = ao_col(0.84, 0.05)
    c_oak_t = ao_col(0.98, 0.0)

    # Recessed warm sunlit glass plane (sits 2.5 cm proud of outer_coord so zero z-fighting,
    # deeply shadowed 10.5 cm inside the projecting chunky oak casing!)
    g_out = outer_coord + sign * 0.025
    if wall_axis == "y":
        gpts = [
            Vector((u0 + fw * 0.5, g_out, z0 + fw * 0.5)),
            Vector((u1 - fw * 0.5, g_out, z0 + fw * 0.5)),
            Vector((u1 - fw * 0.5, g_out, z1 - fw * 0.5)),
            Vector((u0 + fw * 0.5, g_out, z1 - fw * 0.5)),
        ]
        gn = (0.0, sign, 0.0)
    else:
        gpts = [
            Vector((g_out, u0 + fw * 0.5, z0 + fw * 0.5)),
            Vector((g_out, u1 - fw * 0.5, z0 + fw * 0.5)),
            Vector((g_out, u1 - fw * 0.5, z1 - fw * 0.5)),
            Vector((g_out, u0 + fw * 0.5, z1 - fw * 0.5)),
        ]
        gn = (sign, 0.0, 0.0)
    add_face(
        bm, uv, col, gpts, gn, MAT_PLASTER,
        colors=[COL_GLASS_B, COL_GLASS_B, COL_GLASS_T, COL_GLASS_T],
    )

    # Chunky outer timber jambs (recess depth = 13 cm; ends tucked into sill & lintel)
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0, u0 + fw, embed, 0.13, z0, z1, MAT_TIMBER, c_oak_b, c_oak_t, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u1 - fw, u1, embed, 0.13, z0, z1, MAT_TIMBER, c_oak_b, c_oak_t, "z", extra_skip=("-z", "+z"))
    # Heavy projecting header lintel & window sill
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 - 0.09, u1 + 0.09, embed, 0.15, z1 - 0.02, z1 + 0.12, MAT_TIMBER, c_oak_b, c_oak_t, "x")
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 - 0.07, u1 + 0.07, embed, 0.17, z0 - 0.09, z0 + 0.03, MAT_TIMBER, c_oak_b, c_oak_t, "x")

    # Crisp cross muntins directly in front of the sunlit glass pane
    mw = 0.044
    u_skips = ("-x", "+x") if wall_axis == "y" else ("-y", "+y")
    for ci in range(1, muntin_cols):
        um = u0 + w * (ci / muntin_cols)
        _wall_box(
            bm, uv, col, wall_axis, outer_coord, sign,
            um - mw * 0.5, um + mw * 0.5, -0.02, 0.068,
            z0 + 0.02, z1 - 0.02,
            MAT_TIMBER, c_oak_b, c_oak_t, "z", extra_skip=("-z", "+z"),
        )
    for ri in range(1, muntin_rows):
        zm = z0 + h * (ri / muntin_rows)
        _wall_box(
            bm, uv, col, wall_axis, outer_coord, sign,
            u0 + fw * 0.8, u1 - fw * 0.8, -0.02, 0.068,
            zm - mw * 0.5, zm + mw * 0.5,
            MAT_TIMBER, c_oak_b, c_oak_t, "x", extra_skip=u_skips,
        )

    # Open painted wooden alpine shutters flanking left & right of casing
    if shutter_col is not None:
        sc_b, sc_t = shutter_col
        sh_w = min(0.46, w * 0.44)
        gap = 0.025
        for su0, su1 in ((u0 - gap - sh_w, u0 - gap), (u1 + gap, u1 + gap + sh_w)):
            _wall_box(
                bm, uv, col, wall_axis, outer_coord, sign,
                su0, su1, embed, 0.065, z0 + 0.02, z1 - 0.02,
                MAT_PLASTER, sc_b, sc_t, "z",
            )

    # Charming timber flower box beneath the sill with stylized greenery & blossoms
    if flower_box:
        add_flower_box(bm, uv, col, wall_axis, outer_coord, sign, u0 - 0.02, u1 + 0.02, z0 - 0.27, z0 - 0.07)


def add_flower_box(
    bm, uv, col,
    wall_axis: str,
    outer_coord: float,
    sign: float,
    u0: float, u1: float,
    z0: float, z1: float,
    d_base: float = 0.0,
) -> None:
    """Chunky alpine timber planter trough with faceted greenery & warm blossoms."""
    c_oak_b = ao_col(0.80, 0.06)
    c_oak_t = ao_col(0.95, 0.0)
    # Tapered wooden trough box (top hidden under greenery)
    _wall_box(
        bm, uv, col, wall_axis, outer_coord, sign,
        u0, u1, -d_base + 0.01, d_base + 0.24, z0, z1,
        MAT_TIMBER, c_oak_b, c_oak_t, "x", extra_skip=("+z",),
    )
    # Chunky green foliage pillow sitting on top of the trough
    _wall_box(
        bm, uv, col, wall_axis, outer_coord, sign,
        u0 + 0.03, u1 - 0.03, -d_base - 0.01, d_base + 0.27, z1 - 0.01, z1 + 0.13,
        MAT_PLASTER, COL_LEAF_B, COL_LEAF_T, "x", extra_skip=("-z",),
    )
    # 3 crisp faceted travel-poster flower pyramid clusters (4 tris each!)
    span = u1 - u0
    for idx, frac in enumerate((0.22, 0.50, 0.78)):
        uc = u0 + span * frac
        fc = COL_FLOWER_A if idx % 2 == 0 else COL_FLOWER_B
        r_u = 0.095
        d_c = outer_coord + sign * (d_base + 0.16)
        r_d = 0.095
        zb = z1 + 0.09
        zt = z1 + 0.24
        if wall_axis == "y":
            base = [
                Vector((uc - r_u, d_c - r_d, zb)),
                Vector((uc + r_u, d_c - r_d, zb)),
                Vector((uc + r_u, d_c + r_d, zb)),
                Vector((uc - r_u, d_c + r_d, zb)),
            ]
            apex = Vector((uc, d_c, zt))
        else:
            base = [
                Vector((d_c - r_d, uc - r_u, zb)),
                Vector((d_c + r_d, uc - r_u, zb)),
                Vector((d_c + r_d, uc + r_u, zb)),
                Vector((d_c - r_d, uc + r_u, zb)),
            ]
            apex = Vector((d_c, uc, zt))
        mid_b = sum(base, Vector((0, 0, 0))) * 0.25
        for i in range(4):
            j = (i + 1) % 4
            tri = (base[i], base[j], apex)
            out_n = ((base[i] + base[j] + apex) / 3.0) - mid_b
            add_face(bm, uv, col, tri, out_n, MAT_PLASTER, [fc, fc, fc])


def add_door_with_steps(
    bm, uv, col,
    outer_y: float,
    sign: float,
    x0: float, x1: float,
    z_step_top: float,
    z_door_top: float,
) -> None:
    """Recessed alpine oak plank door on a ±Y wall with heavy jambs, lintel,
    battens, pull handle, and two-step granite entry stairs buried to FOOT_Z0."""
    fw = 0.11
    c_oak_b = ao_col(0.80, 0.06)
    c_oak_m = ao_col(0.90, 0.03)
    c_oak_t = ao_col(0.98, 0.0)
    c_st_root = ao_col(0.74, 0.12)
    c_st_top = ao_col(0.96, 0.02)

    # Recessed oak plank leaf (single crisp outward quad 2.5 cm proud of wall, 14 cm inside jambs)
    yl = outer_y + sign * 0.025
    add_face(
        bm, uv, col,
        (
            Vector((x0 + fw * 0.7, yl, z_step_top)),
            Vector((x1 - fw * 0.7, yl, z_step_top)),
            Vector((x1 - fw * 0.7, yl, z_door_top - 0.02)),
            Vector((x0 + fw * 0.7, yl, z_door_top - 0.02)),
        ),
        (0.0, sign, 0.0), MAT_TIMBER,
        colors=[ao_col(0.76, 0.05), ao_col(0.76, 0.05), ao_col(0.90, 0.02), ao_col(0.90, 0.02)],
        grain_axis="z",
    )
    # Heavy projecting timber door jambs & lintel anchored 16 cm back into stone/plaster
    _wall_box(bm, uv, col, "y", outer_y, sign, x0, x0 + fw, 0.16, 0.17, z_step_top, z_door_top, MAT_TIMBER, c_oak_b, c_oak_t, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, "y", outer_y, sign, x1 - fw, x1, 0.16, 0.17, z_step_top, z_door_top, MAT_TIMBER, c_oak_b, c_oak_t, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, "y", outer_y, sign, x0 - 0.14, x1 + 0.14, 0.16, 0.20, z_door_top - 0.02, z_door_top + 0.16, MAT_TIMBER, c_oak_b, c_oak_t, "x")

    # Two horizontal plank battens + forged-iron latch handle on door leaf
    for bz in (z_step_top + 0.28, z_door_top - 0.36):
        _wall_box(
            bm, uv, col, "y", outer_y, sign,
            x0 + fw + 0.01, x1 - fw - 0.01, -0.025, 0.075,
            bz, bz + 0.12,
            MAT_TIMBER, c_oak_b, c_oak_m, "x", extra_skip=("-x", "+x"),
        )
    # Forged iron pull handle
    _wall_box(
        bm, uv, col, "y", outer_y, sign,
        x1 - fw - 0.16, x1 - fw - 0.09, -0.025, 0.105,
        z_step_top + 0.86, z_step_top + 1.12,
        MAT_PLASTER, COL_INK_B, COL_INK_T, "z",
    )

    # Grounded two-step granite entry stair (lower tread buried down to FOOT_Z0!)
    # Upper landing step (Z = 0.00..z_step_top)
    _wall_box(
        bm, uv, col, "y", outer_y, sign,
        x0 - 0.20, x1 + 0.20, 0.06, 0.56,
        0.00, z_step_top,
        MAT_STONE, ao_col(0.86, 0.06), c_st_top, "x", extra_skip=("-z",),
    )
    # Lower tread + deep buried stone footing (Z = FOOT_Z0..0.14 m)
    _wall_box(
        bm, uv, col, "y", outer_y, sign,
        x0 - 0.28, x1 + 0.28, 0.06, 0.94,
        FOOT_Z0, z_step_top * 0.50,
        MAT_STONE, c_st_root, ao_col(0.93, 0.04), "x",
    )


def add_gable_roof_y(
    bm, uv, col,
    ex0: float, ex1: float,
    ey0: float, ey1: float,
    ridge_x: float,
    ridge_z_top: float,
    slope: float,
    slab_dz: float,
    purlin_xs: tuple[float, ...],
    tile_scale: float = 2.1,
) -> None:
    """Open overhanging slate gable roof whose ridge runs along Blender Y.

    Includes outer weathered slate slopes, timber underside soffits, eave fascia
    boards, slanted gable bargeboards (closing ONLY the slab thickness so gable
    walls show clearly beneath), peaked timber ridge cap, and protruding oak
    ridge beam & purlins.
    """
    def z_top(x: float) -> float:
        return ridge_z_top - slope * abs(x - ridge_x)

    def z_bot(x: float) -> float:
        return z_top(x) - slab_dz

    slope_cos = 1.0 / math.sqrt(1.0 + slope * slope)

    def roof_uv(p: Vector) -> tuple[float, float]:
        # U runs along ridge (Y); V runs up-slope from eave so slate butts face downslope
        dist_eave = (ex1 - ridge_x) - abs(p.x - ridge_x)
        slope_s = dist_eave / slope_cos
        return (p.y / tile_scale, slope_s / tile_scale)

    zt_r = z_top(ridge_x)
    zb_r = z_bot(ridge_x)
    zt_l = z_top(ex0)
    zb_l = z_bot(ex0)
    zt_rt = z_top(ex1)
    zb_rt = z_bot(ex1)

    c_roof_eave = ao_col(0.92, 0.06)
    c_roof_peak = ao_col(1.00, 0.0)
    c_sof_in = ao_col(0.76, 0.08)
    c_sof_out = ao_col(0.88, 0.04)
    c_oak_b = ao_col(0.84, 0.05)
    c_oak_t = ao_col(0.98, 0.0)

    # Outer weathered slate slopes (-X left slope and +X right slope)
    l_pts = [Vector((ex0, ey0, zt_l)), Vector((ex0, ey1, zt_l)), Vector((ridge_x, ey1, zt_r)), Vector((ridge_x, ey0, zt_r))]
    r_pts = [Vector((ex1, ey1, zt_rt)), Vector((ex1, ey0, zt_rt)), Vector((ridge_x, ey0, zt_r)), Vector((ridge_x, ey1, zt_r))]
    add_face(
        bm, uv, col, l_pts, (-slope, 0.0, 1.0), MAT_ROOF,
        colors=[c_roof_eave, c_roof_eave, c_roof_peak, c_roof_peak],
        explicit_uvs=[roof_uv(p) for p in l_pts],
    )
    add_face(
        bm, uv, col, r_pts, (slope, 0.0, 1.0), MAT_ROOF,
        colors=[c_roof_eave, c_roof_eave, c_roof_peak, c_roof_peak],
        explicit_uvs=[roof_uv(p) for p in r_pts],
    )

    # Timber underside soffits (open beneath overhangs!)
    add_face(
        bm, uv, col,
        (Vector((ridge_x, ey0, zb_r)), Vector((ridge_x, ey1, zb_r)), Vector((ex0, ey1, zb_l)), Vector((ex0, ey0, zb_l))),
        (slope, 0.0, -1.0), MAT_TIMBER,
        colors=[c_sof_in, c_sof_in, c_sof_out, c_sof_out], grain_axis="y",
    )
    add_face(
        bm, uv, col,
        (Vector((ridge_x, ey1, zb_r)), Vector((ridge_x, ey0, zb_r)), Vector((ex1, ey0, zb_rt)), Vector((ex1, ey1, zb_rt))),
        (-slope, 0.0, -1.0), MAT_TIMBER,
        colors=[c_sof_in, c_sof_in, c_sof_out, c_sof_out], grain_axis="y",
    )

    # Left & right eave fascia boards closing slab thickness cleanly along Y
    add_box(bm, uv, col, ex0 - 0.04, ex0 + 0.04, ey0, ey1, zb_l - 0.03, zt_l + 0.01, MAT_TIMBER, c_oak_b, c_oak_t, "y")
    add_box(bm, uv, col, ex1 - 0.04, ex1 + 0.04, ey0, ey1, zb_rt - 0.03, zt_rt + 0.01, MAT_TIMBER, c_oak_b, c_oak_t, "y")

    # Front (-Y) and Back (+Y) gable bargeboards (rake trim closing ONLY slab thickness)
    barge_t = 0.08
    barge_drop = 0.05
    for by0, by1 in ((ey0 - 0.02, ey0 - 0.02 + barge_t), (ey1 + 0.02 - barge_t, ey1 + 0.02)):
        for x_eave, zt_e, zb_e, n_sl in (
            (ex0, zt_l, zb_l - barge_drop, (-slope, 0.0, 1.0)),
            (ex1, zt_rt, zb_rt - barge_drop, (slope, 0.0, 1.0)),
        ):
            zb_rp = zb_r - barge_drop
            # Outer & inner rake faces
            add_face(
                bm, uv, col,
                ((x_eave, by0, zb_e), (x_eave, by0, zt_e), (ridge_x, by0, zt_r), (ridge_x, by0, zb_rp)),
                (0.0, -1.0, 0.0), MAT_TIMBER, [c_oak_b, c_oak_t, c_oak_t, c_oak_b], "x",
            )
            add_face(
                bm, uv, col,
                ((x_eave, by1, zb_e), (x_eave, by1, zt_e), (ridge_x, by1, zt_r), (ridge_x, by1, zb_rp)),
                (0.0, 1.0, 0.0), MAT_TIMBER, [c_oak_b, c_oak_t, c_oak_t, c_oak_b], "x",
            )
            # Top & bottom bargeboard strips
            add_face(
                bm, uv, col,
                ((x_eave, by0, zt_e), (x_eave, by1, zt_e), (ridge_x, by1, zt_r), (ridge_x, by0, zt_r)),
                n_sl, MAT_TIMBER, [c_oak_t] * 4, "x",
            )
            add_face(
                bm, uv, col,
                ((x_eave, by0, zb_e), (x_eave, by1, zb_e), (ridge_x, by1, zb_rp), (ridge_x, by0, zb_rp)),
                (-n_sl[0], -n_sl[1], -n_sl[2]), MAT_TIMBER, [c_oak_b] * 4, "x",
            )
            # Eave end cap
            nx_e = -1.0 if x_eave < ridge_x else 1.0
            add_face(
                bm, uv, col,
                ((x_eave, by0, zb_e), (x_eave, by1, zb_e), (x_eave, by1, zt_e), (x_eave, by0, zt_e)),
                (nx_e, 0.0, 0.0), MAT_TIMBER, [c_oak_b, c_oak_b, c_oak_t, c_oak_t], "y",
            )

    # Peaked timber/slate ridge cap along the apex
    cap_y0, cap_y1 = ey0 - 0.04, ey1 + 0.04
    cap_hw = 0.16
    cap_top = zt_r + 0.10
    cap_side_z = z_top(ridge_x + cap_hw) - 0.01
    add_face(
        bm, uv, col,
        ((ridge_x - cap_hw, cap_y0, cap_side_z), (ridge_x - cap_hw, cap_y1, cap_side_z), (ridge_x, cap_y1, cap_top), (ridge_x, cap_y0, cap_top)),
        (-1.0, 0.0, 1.0), MAT_ROOF, [c_roof_eave, c_roof_eave, c_roof_peak, c_roof_peak],
    )
    add_face(
        bm, uv, col,
        ((ridge_x + cap_hw, cap_y1, cap_side_z), (ridge_x + cap_hw, cap_y0, cap_side_z), (ridge_x, cap_y0, cap_top), (ridge_x, cap_y1, cap_top)),
        (1.0, 0.0, 1.0), MAT_ROOF, [c_roof_eave, c_roof_eave, c_roof_peak, c_roof_peak],
    )
    for cy_e, ny_e in ((cap_y0, -1.0), (cap_y1, 1.0)):
        add_face(
            bm, uv, col,
            ((ridge_x - cap_hw, cy_e, cap_side_z), (ridge_x + cap_hw, cy_e, cap_side_z), (ridge_x, cy_e, cap_top)),
            (0.0, ny_e, 0.0), MAT_ROOF, [c_roof_eave, c_roof_eave, c_roof_peak],
        )

    # Exposed alpine timber ridge beam & purlins protruding past front & back bargeboards
    add_box(
        bm, uv, col,
        ridge_x - 0.11, ridge_x + 0.11, ey0 - 0.14, ey1 + 0.14,
        zb_r - 0.24, zb_r + 0.02,
        MAT_TIMBER, c_oak_b, c_oak_t, "y", skip_faces=("+z",),
    )
    for px in purlin_xs:
        pz = z_bot(px)
        add_box(
            bm, uv, col,
            px - 0.09, px + 0.09, ey0 - 0.11, ey1 + 0.11,
            pz - 0.18, pz + 0.02,
            MAT_TIMBER, c_oak_b, c_oak_t, "y", skip_faces=("+z",),
        )


def add_chimney(
    bm, uv, col,
    cx: float, cy: float,
    z_base: float,
    z_top: float,
    shaft_w: float = 0.78,
) -> None:
    """Stout corbelled granite chimney with recessed dark flue throat."""
    c_st_b = ao_col(0.84, 0.07)
    c_st_m = ao_col(0.94, 0.03)
    c_st_t = ao_col(1.00, 0.0)

    hs = shaft_w * 0.5
    hc = hs + 0.07
    z_cap0 = z_top - 0.28
    z_cap1 = z_top - 0.14

    # Flashing collar where shaft meets roof slope
    add_box(bm, uv, col, cx - hc, cx + hc, cy - hc, cy + hc, z_base, z_base + 0.55, MAT_STONE, c_st_b, c_st_m, skip_faces=("-z",))
    # Main granite chimney shaft
    add_box(bm, uv, col, cx - hs, cx + hs, cy - hs, cy + hs, z_base + 0.45, z_cap0, MAT_STONE, c_st_b, c_st_t, skip_faces=("-z", "+z"))
    # Corbelled stone cap collar
    add_frustum(bm, uv, col, cx, cy, z_cap0, z_cap1, hs, hs, hc, hc, MAT_STONE, c_st_m, c_st_t, cap_bottom=False, cap_top=False)
    add_box(bm, uv, col, cx - hc, cx + hc, cy - hc, cy + hc, z_cap1, z_top, MAT_STONE, c_st_m, c_st_t, skip_faces=("-z",))
    # Dark recessed flue inset slightly proud of top cap (zero coplanar fighting)
    hf = hs * 0.62
    add_box(bm, uv, col, cx - hf, cx + hf, cy - hf, cy + hf, z_top - 0.01, z_top + 0.04, MAT_PLASTER, COL_INK_B, COL_INK_T, skip_faces=("-z",))


def add_plaster_gable_y(
    bm, uv, col,
    x0: float, x1: float,
    y_outer: float,
    sign_y: float,
    z_base: float,
    peak_z: float,
    ridge_x: float,
) -> None:
    """Single crisp plaster gable wall triangle tucked inside the roof slab thickness."""
    c_bot = ao_col(0.94, 0.03)
    c_top = ao_col(0.84, 0.08)  # under-eave AO shadow toward peak
    pts = [Vector((x0, y_outer, z_base)), Vector((x1, y_outer, z_base)), Vector((ridge_x, y_outer, peak_z))]
    add_face(bm, uv, col, pts, (0.0, sign_y, 0.0), MAT_PLASTER, [c_bot, c_bot, c_top])


# ---------------------------------------------------------------------------
# 1) pp_house_1 — Classic Alpine Chalet (~8.0 x 6.8 m, ~7.6 m above ground)
# ---------------------------------------------------------------------------


def build_house_1(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    """Classic Swiss/Tyrolean Alpine Chalet:
    - Footprint: ~8.04 m (X) x ~6.80 m (Y), height ~7.62 m above Z = 0
    - Buried battered granite plinth down to Z = -1.20 m
    - Ground floor granite (0..1.52 m) w/ recessed plank door & stone entry steps
    - Warm cream plaster upper story w/ oak corner posts & horizontal beams
    - Cantilevered front timber balcony w/ carved balusters & flower boxes
    - Recessed shuttered windows (alpine green) & warm sunlit panes
    - Deep overhanging weathered slate gable roof w/ purlins & granite chimney
    """
    mesh = bpy.data.meshes.new("pp_house_1")
    obj = bpy.data.objects.new("pp_house_1", mesh)
    bpy.context.collection.objects.link(obj)
    for m in ("Stone", "Plaster", "Timber", "Roof"):
        obj.data.materials.append(mats[m])

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Core wall dimensions
    hx, hy = 3.12, 2.32  # 6.24 m x 4.64 m core walls
    x0, x1 = -hx, hx
    y0, y1 = -hy, hy

    z_stone_top = 1.54
    z_cap_top = 1.66
    z_eave_wall = 4.35

    # Roof geometry (ridge along Y, broad chalet gable facing front -Y!)
    ridge_x = 0.0
    roof_slope = 0.78
    roof_dz = 0.24
    ex0, ex1 = -4.02, 4.02    # 8.04 m eave-to-eave width
    ey0, ey1 = -3.45, 3.25    # 6.70 m depth (deep 1.13 m front overhang sheltering balcony!)
    ridge_z_top = z_eave_wall + roof_slope * hx + roof_dz + 0.04  # ~7.06 m

    def roof_bot_z(x: float) -> float:
        return (ridge_z_top - roof_slope * abs(x - ridge_x)) - roof_dz

    c_st_root = ao_col(0.72, 0.14)
    c_st_gnd = ao_col(0.88, 0.07)
    c_st_top = ao_col(0.97, 0.02)
    c_pl_b = ao_col(0.92, 0.04)
    c_pl_m = ao_col(0.99, 0.0)
    c_pl_eave = ao_col(0.84, 0.08)
    c_oak_b = ao_col(0.82, 0.06)
    c_oak_m = ao_col(0.92, 0.03)
    c_oak_t = ao_col(0.99, 0.0)

    # 1) Buried battered granite foundation (-1.20..0.00 m) + stone ground floor (0..1.54 m)
    #    + beveled stone water-table cap (1.54..1.66 m)
    add_frustum(bm, uv, col, 0.0, 0.0, FOOT_Z0, 0.00, hx + 0.28, hy + 0.28, hx + 0.11, hy + 0.11, MAT_STONE, c_st_root, c_st_gnd, cap_bottom=True)
    add_frustum(bm, uv, col, 0.0, 0.0, 0.00, z_stone_top, hx + 0.11, hy + 0.11, hx + 0.05, hy + 0.05, MAT_STONE, c_st_gnd, c_st_top)
    add_frustum(bm, uv, col, 0.0, 0.0, z_stone_top, z_stone_top + 0.06, hx + 0.11, hy + 0.11, hx + 0.11, hy + 0.11, MAT_STONE, c_st_gnd, c_st_top)
    add_frustum(bm, uv, col, 0.0, 0.0, z_stone_top + 0.06, z_cap_top, hx + 0.11, hy + 0.11, hx + 0.02, hy + 0.02, MAT_STONE, c_st_top, c_st_top, cap_top=True)

    # 2) Upper warm cream plaster walls (1.66..4.35 m) + front/back gable triangles
    add_box(bm, uv, col, x0, x1, y0, y1, z_cap_top, z_eave_wall, MAT_PLASTER, c_pl_b, c_pl_eave, skip_faces=("-z", "+z"))
    peak_z = roof_bot_z(ridge_x) + 0.05
    add_plaster_gable_y(bm, uv, col, x0, x1, y0, -1.0, z_eave_wall, peak_z, ridge_x)
    add_plaster_gable_y(bm, uv, col, x0, x1, y1, 1.0, z_eave_wall, peak_z, ridge_x)

    # 3) Chunky oak corner posts & exposed horizontal timber beams
    pw = 0.22
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx_p = sx * (hx - 0.05)
            cy_p = sy * (hy - 0.05)
            add_box(
                bm, uv, col,
                cx_p - pw * 0.5, cx_p + pw * 0.5, cy_p - pw * 0.5, cy_p + pw * 0.5,
                z_cap_top - 0.02, z_eave_wall + 0.04,
                MAT_TIMBER, c_oak_b, c_oak_t, "z", skip_faces=("-z", "+z"),
            )
    # Horizontal timber belt beams at balcony level (2.46..2.66 m) & wall-plate (4.16..4.36 m)
    for bz0, bz1 in ((2.46, 2.66), (4.16, 4.36)):
        add_box(bm, uv, col, x0 - 0.08, x1 + 0.08, y0 - 0.08, y1 + 0.08, bz0, bz1, MAT_TIMBER, c_oak_b, c_oak_t, "x")
    # Front & back gable collar beam + vertical king post
    z_col = 5.42
    hx_col = (peak_z - z_col) / roof_slope - 0.08
    for gy, sy in ((y0, -1.0), (y1, 1.0)):
        _wall_box(bm, uv, col, "y", gy, sy, -hx_col, hx_col, 0.02, 0.09, z_col, z_col + 0.16, MAT_TIMBER, c_oak_b, c_oak_t, "x")
        _wall_box(bm, uv, col, "y", gy, sy, -0.09, 0.09, 0.02, 0.09, z_col + 0.14, peak_z - 0.08, MAT_TIMBER, c_oak_b, c_oak_t, "z")

    # 4) Front (-Y) recessed oak plank door + stone steps (proud of battered stone & water-table cap!)
    add_door_with_steps(bm, uv, col, y0 - 0.13, -1.0, -1.95, -0.82, 0.28, 2.26)

    # 5) Cantilevered front timber balcony (Z = 2.48..3.42 m, Y = -3.32..-2.32 m)
    bal_x0, bal_x1 = -3.08, 3.08
    bal_y0 = -3.32
    bal_z_deck0, bal_z_deck1 = 2.48, 2.66
    bal_z_rail = 3.42

    # Solid balcony deck slab
    add_box(bm, uv, col, bal_x0, bal_x1, bal_y0, y0 + 0.04, bal_z_deck0, bal_z_deck1, MAT_TIMBER, c_oak_b, c_oak_m, "x", skip_faces=("+y",))
    # 4 heavy cantilevered floor joists + diagonal knee brackets anchored into ground-floor wall
    for jx in (-2.75, -0.95, 0.95, 2.75):
        add_box(bm, uv, col, jx - 0.09, jx + 0.09, bal_y0 - 0.10, y0 + 0.08, bal_z_deck0 - 0.16, bal_z_deck0 + 0.02, MAT_TIMBER, c_oak_b, c_oak_m, "y", skip_faces=("+y", "+z"))
        add_oriented_beam(
            bm, uv, col,
            Vector((jx, y0 - 0.04, 1.54)), Vector((jx, bal_y0 + 0.14, bal_z_deck0 - 0.06)),
            w_perp=0.14, w_thick=0.14, plane="yz", material=MAT_TIMBER, col0=c_oak_b, col1=c_oak_m,
        )

    # Balcony corner/mid posts (4 posts along front) + top handrail & lower rail
    for rx in (bal_x0 + 0.07, -1.02, 1.02, bal_x1 - 0.07):
        add_box(bm, uv, col, rx - 0.075, rx + 0.075, bal_y0 + 0.02, bal_y0 + 0.17, bal_z_deck1 - 0.02, bal_z_rail + 0.06, MAT_TIMBER, c_oak_b, c_oak_t, "z", skip_faces=("-z",))
    # Front top & bottom rails + left/right side return rails
    add_box(bm, uv, col, bal_x0 - 0.04, bal_x1 + 0.04, bal_y0, bal_y0 + 0.19, bal_z_rail - 0.08, bal_z_rail + 0.02, MAT_TIMBER, c_oak_m, c_oak_t, "x")
    add_box(bm, uv, col, bal_x0 + 0.04, bal_x1 - 0.04, bal_y0 + 0.04, bal_y0 + 0.14, bal_z_deck1 + 0.08, bal_z_deck1 + 0.18, MAT_TIMBER, c_oak_b, c_oak_m, "x")
    for sx_r in (bal_x0, bal_x1 - 0.16):
        add_box(bm, uv, col, sx_r, sx_r + 0.16, bal_y0 + 0.14, y0 + 0.04, bal_z_rail - 0.08, bal_z_rail + 0.02, MAT_TIMBER, c_oak_m, c_oak_t, "y", skip_faces=("+y",))
        add_box(bm, uv, col, sx_r + 0.03, sx_r + 0.13, bal_y0 + 0.14, y0 + 0.04, bal_z_deck1 + 0.08, bal_z_deck1 + 0.18, MAT_TIMBER, c_oak_b, c_oak_m, "y", skip_faces=("+y",))

    # Bold carved-silhouette wide Swiss chalet balusters (7 along front, 1 wide per side return)
    bal_xs = (-2.44, -1.78, -0.52, 0.0, 0.52, 1.78, 2.44)
    for bx in bal_xs:
        add_box(
            bm, uv, col,
            bx - 0.115, bx + 0.115, bal_y0 + 0.055, bal_y0 + 0.125,
            bal_z_deck1 + 0.16, bal_z_rail - 0.07,
            MAT_TIMBER, c_oak_b, c_oak_t, "z", skip_faces=("-z", "+z"),
        )
    for sx_b in (bal_x0 + 0.045, bal_x1 - 0.115):
        add_box(
            bm, uv, col,
            sx_b, sx_b + 0.07, -2.92, -2.56,
            bal_z_deck1 + 0.16, bal_z_rail - 0.07,
            MAT_TIMBER, c_oak_b, c_oak_t, "z", skip_faces=("-z", "+z"),
        )

    # Two cheerful flower boxes mounted on the front balcony railing!
    add_flower_box(bm, uv, col, "y", bal_y0, -1.0, -2.42, -1.28, bal_z_rail - 0.24, bal_z_rail - 0.02)
    add_flower_box(bm, uv, col, "y", bal_y0, -1.0, 1.28, 2.42, bal_z_rail - 0.24, bal_z_rail - 0.02)

    # 6) Recessed framed alpine windows with warm sunlit panes & alpine-green shutters
    sh_green = (COL_GREEN_SHUTTER_B, COL_GREEN_SHUTTER_T)
    sh_ember = (COL_EMBER_B, COL_EMBER_T)
    # Front (-Y) ground-floor right window (sits cleanly inside granite ground story below water-table cap!)
    add_window(bm, uv, col, "y", y0 - 0.11, -1.0, 0.62, 1.82, 0.54, 1.40, shutter_col=sh_green, embed=0.12)
    # Front (-Y) upper balcony windows (left & right, raised slightly so golden glass shines above rail)
    add_window(bm, uv, col, "y", y0, -1.0, -2.02, -0.82, 2.94, 4.02, shutter_col=sh_green)
    add_window(bm, uv, col, "y", y0, -1.0, 0.82, 2.02, 2.94, 4.02, shutter_col=sh_green)
    # Front (-Y) attic gable window
    add_window(bm, uv, col, "y", y0, -1.0, -0.52, 0.52, 4.46, 5.34, shutter_col=sh_green)

    # Left (-X) & Right (+X) side elevations: 1 upper shuttered window with flower box each
    add_window(bm, uv, col, "x", x0, -1.0, -0.62, 0.62, 2.68, 3.82, shutter_col=sh_green, flower_box=True)
    add_window(bm, uv, col, "x", x1, 1.0, -0.62, 0.62, 2.68, 3.82, shutter_col=sh_ember, flower_box=True)

    # Back (+Y) elevation: 1 upper shuttered window + 1 attic gable window
    add_window(bm, uv, col, "y", y1, 1.0, -0.66, 0.66, 2.74, 3.88, shutter_col=sh_green)
    add_window(bm, uv, col, "y", y1, 1.0, -0.46, 0.46, 4.48, 5.32, shutter_col=None)

    # 7) Deep overhanging weathered slate gable roof + exposed purlins
    add_gable_roof_y(
        bm, uv, col,
        ex0=ex0, ex1=ex1, ey0=ey0, ey1=ey1,
        ridge_x=ridge_x, ridge_z_top=ridge_z_top,
        slope=roof_slope, slab_dz=roof_dz,
        purlin_xs=(-2.05, 2.05),
    )

    # 8) Stout corbelled granite chimney rising cleanly to Z = 7.60 m on right slope
    add_chimney(bm, uv, col, cx=1.55, cy=0.75, z_base=5.25, z_top=7.58, shaft_w=0.82)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# 2) pp_house_2 — Tall Narrow Village Townhouse / Bakery (~6.4 x 8.2 m, ~9.2 m)
# ---------------------------------------------------------------------------


def build_house_2(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    """Tall Narrow Alpine Village Townhouse / Bakery:
    - Footprint: ~6.40 m (X) x ~8.20 m (Y), height ~9.20 m above Z = 0
    - Buried battered granite plinth down to Z = -1.20 m
    - Ground floor granite (0..2.52 m) w/ wide timber-framed bakery display
      window, striped ember-and-cream awning canopy, & recessed side entry door
    - Cream plaster & chunky half-timbered 2nd story + steep gable
    - Steep pitched weathered slate roof w/ crisp side roof dormer on +X slope
    - Recessed shuttered windows (ember & alpine green) + tall granite chimney
    """
    mesh = bpy.data.meshes.new("pp_house_2")
    obj = bpy.data.objects.new("pp_house_2", mesh)
    bpy.context.collection.objects.link(obj)
    for m in ("Stone", "Plaster", "Timber", "Roof"):
        obj.data.materials.append(mats[m])

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Core wall dimensions (narrower & deeper for strong skyline rhythm!)
    hx, hy = 2.42, 3.26  # 4.84 m x 6.52 m core walls
    x0, x1 = -hx, hx
    y0, y1 = -hy, hy

    z_stone_top = 2.44
    z_cap_top = 2.58
    z_eave_wall = 5.45

    # Steep pitched alpine townhouse gable roof (ridge along Y)
    ridge_x = 0.0
    roof_slope = 1.24
    roof_dz = 0.24
    ex0, ex1 = -3.20, 3.20    # 6.40 m wide
    ey0, ey1 = -4.08, 4.08    # 8.16 m deep
    ridge_z_top = z_eave_wall + roof_slope * hx + roof_dz + 0.04  # ~8.73 m

    def roof_top_z(x: float) -> float:
        return ridge_z_top - roof_slope * abs(x - ridge_x)

    def roof_bot_z(x: float) -> float:
        return roof_top_z(x) - roof_dz

    c_st_root = ao_col(0.72, 0.14)
    c_st_gnd = ao_col(0.88, 0.07)
    c_st_top = ao_col(0.97, 0.02)
    c_pl_b = ao_col(0.92, 0.04)
    c_pl_eave = ao_col(0.84, 0.08)
    c_oak_b = ao_col(0.82, 0.06)
    c_oak_m = ao_col(0.92, 0.03)
    c_oak_t = ao_col(0.99, 0.0)

    # 1) Buried battered granite foundation (-1.20..0.00 m) + tall stone ground floor (0..2.44 m)
    #    + beveled stone water-table cap (2.44..2.58 m)
    add_frustum(bm, uv, col, 0.0, 0.0, FOOT_Z0, 0.00, hx + 0.28, hy + 0.28, hx + 0.10, hy + 0.10, MAT_STONE, c_st_root, c_st_gnd, cap_bottom=True)
    add_frustum(bm, uv, col, 0.0, 0.0, 0.00, z_stone_top, hx + 0.10, hy + 0.10, hx + 0.04, hy + 0.04, MAT_STONE, c_st_gnd, c_st_top)
    add_frustum(bm, uv, col, 0.0, 0.0, z_stone_top, z_stone_top + 0.07, hx + 0.11, hy + 0.11, hx + 0.11, hy + 0.11, MAT_STONE, c_st_gnd, c_st_top)
    add_frustum(bm, uv, col, 0.0, 0.0, z_stone_top + 0.07, z_cap_top, hx + 0.11, hy + 0.11, hx + 0.02, hy + 0.02, MAT_STONE, c_st_top, c_st_top, cap_top=True)

    # 2) Upper cream plaster walls (2.58..5.45 m) + steep front/back gable triangles
    add_box(bm, uv, col, x0, x1, y0, y1, z_cap_top, z_eave_wall, MAT_PLASTER, c_pl_b, c_pl_eave, skip_faces=("-z", "+z"))
    peak_z = roof_bot_z(ridge_x) + 0.05
    add_plaster_gable_y(bm, uv, col, x0, x1, y0, -1.0, z_eave_wall, peak_z, ridge_x)
    add_plaster_gable_y(bm, uv, col, x0, x1, y1, 1.0, z_eave_wall, peak_z, ridge_x)

    # 3) Half-timbered upper framing: chunky oak corner posts, belt beams, vertical posts & diagonal braces
    pw = 0.22
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx_p = sx * (hx - 0.05)
            cy_p = sy * (hy - 0.05)
            add_box(
                bm, uv, col,
                cx_p - pw * 0.5, cx_p + pw * 0.5, cy_p - pw * 0.5, cy_p + pw * 0.5,
                z_cap_top - 0.02, z_eave_wall + 0.04,
                MAT_TIMBER, c_oak_b, c_oak_t, "z", skip_faces=("-z", "+z"),
            )
    # Horizontal belt beams at 2nd floor base (2.58..2.76 m) & eave line (5.26..5.46 m)
    for bz0, bz1 in ((2.58, 2.76), (5.26, 5.46)):
        add_box(bm, uv, col, x0 - 0.08, x1 + 0.08, y0 - 0.08, y1 + 0.08, bz0, bz1, MAT_TIMBER, c_oak_b, c_oak_t, "x")

    # Centre vertical half-timber posts & crisp diagonal braces on front (-Y) & back (+Y)
    z_col = 7.05
    hx_col = (peak_z - z_col) / roof_slope - 0.06
    for gy, sy in ((y0, -1.0), (y1, 1.0)):
        # Centre vertical stud between twin 2nd-floor windows
        _wall_box(bm, uv, col, "y", gy, sy, -0.09, 0.09, 0.02, 0.085, 2.74, 5.28, MAT_TIMBER, c_oak_b, c_oak_t, "z")
        # Upper gable collar beam & king post
        _wall_box(bm, uv, col, "y", gy, sy, -hx_col, hx_col, 0.02, 0.09, z_col, z_col + 0.16, MAT_TIMBER, c_oak_b, c_oak_t, "x")
        _wall_box(bm, uv, col, "y", gy, sy, -0.09, 0.09, 0.02, 0.09, z_col + 0.14, peak_z - 0.08, MAT_TIMBER, c_oak_b, c_oak_t, "z")
        # Diagonal half-timber corner braces on steep gable shoulders (X = ±hx -> ±hx_col)
        for sx in (-1.0, 1.0):
            add_oriented_beam(
                bm, uv, col,
                Vector((sx * (hx - 0.18), gy + sy * 0.035, 5.44)),
                Vector((sx * (hx_col - 0.04), gy + sy * 0.035, z_col + 0.08)),
                w_perp=0.14, w_thick=0.11, plane="xz", material=MAT_TIMBER, col0=c_oak_b, col1=c_oak_t,
            )

    # Side half-timber vertical stud on +X wall (between twin 2nd-floor windows below dormer)
    _wall_box(bm, uv, col, "x", x1, 1.0, -0.09, 0.09, 0.02, 0.08, 2.74, 5.28, MAT_TIMBER, c_oak_b, c_oak_t, "z")

    # 4) Ground-floor bakery storefront on front (-Y) wall (proud of battered stone so zero clipping!):
    #    Wide timber-framed bakery display window (X = -1.96..+0.36 m) + recessed entry door (X = +0.82..+1.88 m)
    add_window(
        bm, uv, col, "y", y0 - 0.11, -1.0,
        -1.96, 0.36, 0.84, 2.16,
        shutter_col=None, muntin_cols=3, muntin_rows=2, embed=0.12,
    )
    add_door_with_steps(bm, uv, col, y0 - 0.11, -1.0, 0.82, 1.88, 0.28, 2.20)

    # 5) Striped warm ember & cream cantilevered bakery awning canopy over shop window!
    awn_x0, awn_x1 = -2.14, 0.56
    awn_y_wall = y0 - 0.10
    awn_y_front = y0 - 1.22  # projects 1.12 m proud over the bakery display window
    awn_z_back = 2.66
    awn_z_front = 2.14
    awn_thick = 0.08

    # 7 crisp alternating ember (#F08A4B) and cream (#EFE6D4) stripes
    n_stripes = 7
    sw = (awn_x1 - awn_x0) / n_stripes
    for si in range(n_stripes):
        sx0 = awn_x0 + si * sw
        sx1 = sx0 + sw
        is_ember = (si % 2) == 0
        cb = COL_EMBER_B if is_ember else COL_CREAM_STRIPE_B
        ct = COL_EMBER_T if is_ember else COL_CREAM_STRIPE_T
        # Sloped top awning face
        add_face(
            bm, uv, col,
            ((sx0, awn_y_front, awn_z_front), (sx1, awn_y_front, awn_z_front), (sx1, awn_y_wall, awn_z_back), (sx0, awn_y_wall, awn_z_back)),
            (0.0, -0.5, 1.0), MAT_PLASTER, [cb, cb, ct, ct],
        )
        # Front hanging valance flap (0.20 m tall)
        add_face(
            bm, uv, col,
            ((sx0, awn_y_front, awn_z_front - 0.20), (sx1, awn_y_front, awn_z_front - 0.20), (sx1, awn_y_front, awn_z_front), (sx0, awn_y_front, awn_z_front)),
            (0.0, -1.0, 0.0), MAT_PLASTER, [cb, cb, ct, ct],
        )

    # Awning underside soffit & left/right triangular side gussets (solid closed canopy, doubleSided: false!)
    add_face(
        bm, uv, col,
        ((awn_x0, awn_y_wall, awn_z_back - awn_thick), (awn_x1, awn_y_wall, awn_z_back - awn_thick), (awn_x1, awn_y_front, awn_z_front - 0.16), (awn_x0, awn_y_front, awn_z_front - 0.16)),
        (0.0, 0.4, -1.0), MAT_TIMBER, [c_oak_b, c_oak_b, c_oak_m, c_oak_m], "x",
    )
    for ax_e, nx_e in ((awn_x0, -1.0), (awn_x1, 1.0)):
        add_face(
            bm, uv, col,
            ((ax_e, awn_y_front, awn_z_front - 0.20), (ax_e, awn_y_wall, awn_z_back - awn_thick), (ax_e, awn_y_wall, awn_z_back), (ax_e, awn_y_front, awn_z_front)),
            (nx_e, 0.0, 0.0), MAT_TIMBER, [c_oak_b, c_oak_b, c_oak_t, c_oak_t], "y",
        )
    # Chunky timber canopy header rail & 2 diagonal oak brackets supporting the awning
    add_box(bm, uv, col, awn_x0 - 0.04, awn_x1 + 0.04, awn_y_wall - 0.12, awn_y_wall + 0.04, awn_z_back - 0.08, awn_z_back + 0.07, MAT_TIMBER, c_oak_b, c_oak_t, "x", skip_faces=("+y",))
    for bx in (awn_x0 + 0.16, awn_x1 - 0.16):
        add_oriented_beam(
            bm, uv, col,
            Vector((bx, awn_y_wall - 0.02, 1.56)), Vector((bx, awn_y_front + 0.14, awn_z_front - 0.10)),
            w_perp=0.11, w_thick=0.11, plane="yz", material=MAT_TIMBER, col0=c_oak_b, col1=c_oak_m,
        )

    # 6) Upper & side recessed framed windows with ember & alpine-green shutters
    sh_ember = (COL_EMBER_B, COL_EMBER_T)
    sh_green = (COL_GREEN_SHUTTER_B, COL_GREEN_SHUTTER_T)

    # Front (-Y) 2nd-floor twin windows with ember shutters + flower box on left window
    add_window(bm, uv, col, "y", y0, -1.0, -1.78, -0.76, 3.32, 4.58, shutter_col=sh_ember, flower_box=True)
    add_window(bm, uv, col, "y", y0, -1.0, 0.76, 1.78, 3.32, 4.58, shutter_col=sh_ember)
    # Front (-Y) steep gable attic window with alpine-green shutters
    add_window(bm, uv, col, "y", y0, -1.0, -0.50, 0.50, 5.76, 6.76, shutter_col=sh_green)

    # Left (-X) elevation: 1 ground-floor granite window + 1 bold centered 2nd-floor shuttered window
    add_window(bm, uv, col, "x", x0 - 0.11, -1.0, -0.58, 0.58, 1.02, 2.04, shutter_col=None, embed=0.12)
    add_window(bm, uv, col, "x", x0, -1.0, -0.66, 0.66, 3.32, 4.56, shutter_col=sh_green)

    # Right (+X) elevation: 1 ground window + 2 second-floor windows (framing the dormer above!)
    add_window(bm, uv, col, "x", x1 + 0.11, 1.0, -0.58, 0.58, 1.02, 2.04, shutter_col=None, embed=0.12)
    add_window(bm, uv, col, "x", x1, 1.0, -2.06, -1.06, 3.32, 4.54, shutter_col=sh_ember)
    add_window(bm, uv, col, "x", x1, 1.0, 1.06, 2.06, 3.32, 4.54, shutter_col=sh_ember)

    # Back (+Y) elevation: 1 upper shuttered window + 1 steep gable loft window
    add_window(bm, uv, col, "y", y1, 1.0, -0.62, 0.62, 3.34, 4.58, shutter_col=sh_green)
    add_window(bm, uv, col, "y", y1, 1.0, -0.46, 0.46, 5.76, 6.72, shutter_col=None)

    # 7) Steep pitched weathered slate gable roof + exposed purlins
    add_gable_roof_y(
        bm, uv, col,
        ex0=ex0, ex1=ex1, ey0=ey0, ey1=ey1,
        ridge_x=ridge_x, ridge_z_top=ridge_z_top,
        slope=roof_slope, slab_dz=roof_dz,
        purlin_xs=(-1.45, 1.45),
    )

    # 8) Crisp side roof dormer projecting from +X slope (Y = -0.82..+0.82, Z = 5.65..7.55 m)
    d_y0, d_y1 = -0.82, 0.82
    d_x_out = 2.48       # aligns cleanly above the +X wall line!
    d_x_back = 0.60      # tucked well inside main roof slope
    d_z_bot = 5.42
    d_z_eave = 6.84
    d_z_peak = 7.58
    d_ey0, d_ey1 = d_y0 - 0.28, d_y1 + 0.28
    d_ex_out = d_x_out + 0.34
    d_slope = (d_z_peak - d_z_eave) / (d_y1 - 0.0)
    d_dz = 0.16

    # Dormer cream plaster box + gable triangle on +X face
    add_box(bm, uv, col, d_x_back, d_x_out, d_y0, d_y1, d_z_bot, d_z_eave, MAT_PLASTER, c_pl_b, c_pl_eave, skip_faces=("-x", "-z", "+z"))
    add_face(
        bm, uv, col,
        (Vector((d_x_out, d_y0, d_z_eave)), Vector((d_x_out, d_y1, d_z_eave)), Vector((d_x_out, 0.0, d_z_peak - 0.06))),
        (1.0, 0.0, 0.0), MAT_PLASTER, [c_pl_b, c_pl_b, c_pl_eave],
    )
    # Dormer timber corner trims
    for dy_c in (d_y0 + 0.04, d_y1 - 0.04):
        add_box(bm, uv, col, d_x_out - 0.10, d_x_out + 0.04, dy_c - 0.06, dy_c + 0.06, d_z_bot, d_z_eave + 0.02, MAT_TIMBER, c_oak_b, c_oak_t, "z", skip_faces=("-x", "-z", "+z"))

    # Dormer pitched slate roof (ridge along X, dipping along ±Y)
    dzt_e = d_z_peak - d_slope * (d_ey1 - 0.0)
    dzb_e = dzt_e - d_dz
    dzb_p = d_z_peak - d_dz
    d_cos = 1.0 / math.sqrt(1.0 + d_slope * d_slope)

    def d_roof_uv(p: Vector) -> tuple[float, float]:
        s = (d_ey1 - abs(p.y)) / d_cos
        return (p.x / 1.9, s / 1.9)

    c_re = ao_col(0.92, 0.06)
    c_rp = ao_col(1.00, 0.0)
    # Outer dormer roof slopes (-Y and +Y)
    dp_m = [Vector((d_x_back, d_ey0, dzt_e)), Vector((d_ex_out, d_ey0, dzt_e)), Vector((d_ex_out, 0.0, d_z_peak)), Vector((d_x_back, 0.0, d_z_peak))]
    dp_p = [Vector((d_ex_out, d_ey1, dzt_e)), Vector((d_x_back, d_ey1, dzt_e)), Vector((d_x_back, 0.0, d_z_peak)), Vector((d_ex_out, 0.0, d_z_peak))]
    add_face(bm, uv, col, dp_m, (0.0, -d_slope, 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp], explicit_uvs=[d_roof_uv(p) for p in dp_m])
    add_face(bm, uv, col, dp_p, (0.0, d_slope, 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp], explicit_uvs=[d_roof_uv(p) for p in dp_p])
    # Dormer roof underside soffits
    add_face(bm, uv, col, (Vector((d_x_back, 0.0, dzb_p)), Vector((d_ex_out, 0.0, dzb_p)), Vector((d_ex_out, d_ey0, dzb_e)), Vector((d_x_back, d_ey0, dzb_e))), (0.0, d_slope, -1.0), MAT_TIMBER, [c_oak_b] * 4, "x")
    add_face(bm, uv, col, (Vector((d_ex_out, 0.0, dzb_p)), Vector((d_x_back, 0.0, dzb_p)), Vector((d_x_back, d_ey1, dzb_e)), Vector((d_ex_out, d_ey1, dzb_e))), (0.0, -d_slope, -1.0), MAT_TIMBER, [c_oak_b] * 4, "x")
    # Dormer front bargeboards closing roof thickness on +X
    for y_e, n_sl in ((d_ey0, (0.0, -d_slope, 1.0)), (d_ey1, (0.0, d_slope, 1.0))):
        add_face(bm, uv, col, ((d_ex_out, y_e, dzb_e), (d_ex_out, y_e, dzt_e), (d_ex_out, 0.0, d_z_peak), (d_ex_out, 0.0, dzb_p)), (1.0, 0.0, 0.0), MAT_TIMBER, [c_oak_b, c_oak_t, c_oak_t, c_oak_b], "y")
        add_box(bm, uv, col, d_x_back, d_ex_out, y_e - 0.03, y_e + 0.03, dzb_e, dzt_e, MAT_TIMBER, c_oak_b, c_oak_t, "x", skip_faces=("-x",))

    # Recessed dormer window with warm sunlit glass pane
    add_window(bm, uv, col, "x", d_x_out, 1.0, -0.46, 0.46, 5.76, 6.72, shutter_col=None)

    # 9) Tall corbelled granite chimney on -X roof slope reaching Z = 9.22 m
    add_chimney(bm, uv, col, cx=-1.28, cy=1.15, z_base=6.60, z_top=9.20, shaft_w=0.76)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# Materials, glTF export, and strict programmatic verification
# ---------------------------------------------------------------------------


def make_material(name: str, image_path: str) -> bpy.types.Material:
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
        raise RuntimeError(f"export failed for {asset_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Fix image URIs to ../textures/house_*.png and remove any stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "plaster" in raw:
            name = "house_plaster.png"
        elif "timber" in raw:
            name = "house_timber.png"
        elif "roof" in raw:
            name = "house_roof.png"
        else:
            name = "house_stone.png"
        img["uri"] = f"../textures/{name}"
        img["name"] = name
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    # Enforce strict opaque matte PBR contract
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

    # Zero node transforms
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


def verify_gltf(path: str, asset_id: str) -> dict:
    """Programmatic glTF verification: bounds, budget, PBR contract, COLOR_0,
    zero node transforms, and outward normals in glTF Y-up space."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    # Node transform check
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"{asset_id}: unexpected node transform '{k}'"

    # Material checks
    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE", f"{asset_id}: alphaMode != OPAQUE"
        assert mat.get("doubleSided") is False, f"{asset_id}: doubleSided not false"
        assert pbr["metallicFactor"] == 0.0, f"{asset_id}: metallic != 0"
        assert pbr["roughnessFactor"] == 0.96, f"{asset_id}: roughness != 0.96"
        spec = mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor")
        assert spec == 0.0, f"{asset_id}: specularFactor != 0 ({spec})"

    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    max_r = 0.0
    total_tris = 0
    surfaces = []
    c0_min = 1.0
    c0_max = 0.0
    has_c1 = False

    tris_data: list[tuple[str, tuple[float, float, float], Vector]] = []

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        if "COLOR_1" in attrs:
            has_c1 = True
        assert "COLOR_0" in attrs, f"{asset_id}: missing COLOR_0"

        mat_name = doc["materials"][prim["material"]]["name"]
        positions = _read_accessor(doc, blob, attrs["POSITION"])
        indices = _read_accessor(doc, blob, prim["indices"])
        colors = _read_accessor(doc, blob, attrs["COLOR_0"])

        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))

        for c in colors:
            c0_min = min(c0_min, min(c[:3]))
            c0_max = max(c0_max, max(c[:3]))

        tri_count = len(indices) // 3
        total_tris += tri_count
        surfaces.append(
            dict(
                material=mat_name,
                triangles=tri_count,
                transparency="none",
                alpha_scissor_threshold=None,
                cull_disabled=False,
                vertex_color=True,
            )
        )

        for t in range(tri_count):
            i0, i1, i2 = indices[t * 3], indices[t * 3 + 1], indices[t * 3 + 2]
            p0, p1, p2 = Vector(positions[i0]), Vector(positions[i1]), Vector(positions[i2])
            cen = ((p0.x + p1.x + p2.x) / 3.0, (p0.y + p1.y + p2.y) / 3.0, (p0.z + p1.z + p2.z) / 3.0)
            fn = (p1 - p0).cross(p2 - p0)
            if fn.length > 1e-8:
                fn.normalize()
                tris_data.append((mat_name, cen, fn))

    assert not has_c1, f"{asset_id}: unexpected COLOR_1 present"
    assert c0_min < 0.85 and c0_max > 0.70, f"{asset_id}: suspicious COLOR_0 range [{c0_min:.4f}, {c0_max:.4f}]"
    assert abs(mins[1] - FOOT_Z0) < 0.01, f"{asset_id}: buried footing min Y={mins[1]} != {FOOT_Z0}"
    assert 700 <= total_tris <= 1300, f"{asset_id}: tris={total_tris} outside 700..1300"

    def check_dir(label: str, mat_filter: str | None, pred, axis: int, sign: float) -> None:
        hits = 0
        wrong = 0
        for mname, cen, fn in tris_data:
            if mat_filter is not None and mname != mat_filter:
                continue
            if not pred(cen):
                continue
            if abs(fn[axis]) < 0.50:
                continue
            if fn[axis] * sign > 0.50:
                hits += 1
            else:
                wrong += 1
        assert hits > 0 and wrong == 0, f"{asset_id} normal check '{label}' FAILED (hits={hits}, wrong={wrong})"

    # Blender (x, y, z) -> glTF (x, z, -y)
    # Front (-Y Blender) -> +Z glTF; Back (+Y Blender) -> -Z glTF; Up (+Z Blender) -> +Y glTF
    if asset_id == "pp_house_1":
        assert 7.2 <= maxs[1] <= 8.0, f"pp_house_1 above-ground max Y={maxs[1]}"
        check_dir("plinth_bot", "Stone", lambda c: c[1] < -1.19, axis=1, sign=-1.0)
        check_dir("front_plaster", "Plaster", lambda c: 1.7 < c[1] < 4.3 and abs(c[2] - 2.32) < 0.015, axis=2, sign=1.0)
        check_dir("back_plaster", "Plaster", lambda c: 1.7 < c[1] < 4.3 and abs(c[2] + 2.32) < 0.015, axis=2, sign=-1.0)
        check_dir("left_plaster", "Plaster", lambda c: 1.7 < c[1] < 4.3 and abs(c[0] + 3.12) < 0.015, axis=0, sign=-1.0)
        check_dir("right_plaster", "Plaster", lambda c: 1.7 < c[1] < 4.3 and abs(c[0] - 3.12) < 0.015, axis=0, sign=1.0)
        check_dir("roof_slopes_up", "Roof", lambda c: c[1] > 3.8, axis=1, sign=1.0)
        check_dir("balcony_deck_top", "Timber", lambda c: abs(c[1] - 2.66) < 0.01 and c[2] > 2.4, axis=1, sign=1.0)
    else:
        assert 8.8 <= maxs[1] <= 9.6, f"pp_house_2 above-ground max Y={maxs[1]}"
        check_dir("plinth_bot", "Stone", lambda c: c[1] < -1.19, axis=1, sign=-1.0)
        check_dir("front_plaster", "Plaster", lambda c: 2.7 < c[1] < 5.4 and abs(c[2] - 3.26) < 0.015, axis=2, sign=1.0)
        check_dir("back_plaster", "Plaster", lambda c: 2.7 < c[1] < 5.4 and abs(c[2] + 3.26) < 0.015, axis=2, sign=-1.0)
        check_dir("left_plaster", "Plaster", lambda c: 2.7 < c[1] < 5.4 and abs(c[0] + 2.42) < 0.015, axis=0, sign=-1.0)
        check_dir("right_plaster", "Plaster", lambda c: 2.7 < c[1] < 5.4 and abs(c[0] - 2.42) < 0.015, axis=0, sign=1.0)
        check_dir("roof_slopes_up", "Roof", lambda c: c[1] > 4.6, axis=1, sign=1.0)
        check_dir("dormer_front", "Plaster", lambda c: 5.5 < c[1] < 7.5 and abs(c[0] - 2.48) < 0.015, axis=0, sign=1.0)

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    mins_r = [round(v, 3) for v in mins]
    return dict(
        id=asset_id,
        triangles=total_tris,
        height_m=size[1],
        above_ground_m=round(maxs[1], 3),
        footprint_radius_m=round(max_r, 3),
        aabb_min_m=mins_r,
        aabb_size_m=size,
        material_count=len(doc["materials"]),
        surfaces=surfaces,
        c0_min=round(c0_min, 4),
        c0_max=round(c0_max, 4),
    )


# ---------------------------------------------------------------------------
# Cycles studio lineup preview (front 3/4 + back 3/4 with Z = 0 ground plane)
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, rgba_val: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba_val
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


def render_lineup_preview(house_1: bpy.types.Object, house_2: bpy.types.Object) -> None:
    """Clean Cycles studio render showing both houses side-by-side from front 3/4
    (left pair) and back 3/4 (right pair) with a translucent Z = 0 alpine meadow
    ground plane and white datum line showing the -1.20 m buried stone plinths."""
    out_path = os.path.join(PREVIEW_DIR, "pp_houses_lineup.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    # 4-across studio lineup:
    # 1) pp_house_1 Front-Right 3/4 (balcony, door, steps, shutters, chimney)
    # 2) pp_house_2 Front-Right 3/4 (bakery window, striped ember awning, dormer!)
    # 3) pp_house_1 Back-Left 3/4 (back gable, left windows, chimney, roof)
    # 4) pp_house_2 Back-Left 3/4 (back half-timbering, left windows, tall chimney)
    placements = [
        (house_1, -15.6, -34.0, "h1_front34"),
        (house_2, -5.2, -34.0, "h2_front34"),
        (house_1, 5.4, 146.0, "h1_back34"),
        (house_2, 15.6, 146.0, "h2_back34"),
    ]
    created = []
    for src, x_pos, yaw_deg, name in placements:
        dup = src.copy()
        dup.name = name
        dup.location = (x_pos, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    # Translucent alpine meadow ground plane at Z = 0.0 m so buried granite footings
    # down to Z = -1.20 m remain clearly visible for grounding verification!
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (44.0, 14.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("MeadowDatum", (0.28, 0.42, 0.22, 1.0), alpha=0.45))
    created.append(gplane)

    # Crisp thin white Z = 0 datum line along front edge of ground plane
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -6.95, 0.0))
    dline = bpy.context.active_object
    dline.scale = (44.0, 0.06, 0.06)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.94, 0.97, 1.0, 1.0), alpha=0.95))
    created.append(dline)

    bpy.context.view_layer.update()

    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for dup in created[:4]:
        for vert in dup.data.vertices:
            w = dup.matrix_world @ vert.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    centre = (mn + mx) * 0.5
    span = mx - mn

    scene = bpy.context.scene
    scene.render.resolution_x = 2200
    scene.render.resolution_y = 820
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

    # Warm alpine morning key sun from front-left-above
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.7
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(48), 0.0, math.radians(-30))

    # Cool alpine sky fill from front-right so eaves & recesses stay legible
    bpy.ops.object.light_add(type="AREA", location=(12.0, -24.0, 10.0))
    fill = bpy.context.active_object
    fill.data.energy = 900.0
    fill.data.size = 22.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(70), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.07
    height = span.z * 1.30
    visible_h = width * scene.render.resolution_y / scene.render.resolution_x
    if visible_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 160.0
    _aim_camera(cam, centre + Vector((0.0, -(span.y * 0.5 + 36.0), span.z * 0.72)), centre + Vector((0.0, 0.0, 0.2)))
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 40
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_paths = generate_textures()
    mats = {
        "Stone": make_material("Stone", tex_paths["stone"]),
        "Plaster": make_material("Plaster", tex_paths["plaster"]),
        "Timber": make_material("Timber", tex_paths["timber"]),
        "Roof": make_material("Roof", tex_paths["roof"]),
    }

    house_1 = build_house_1(mats)
    house_2 = build_house_2(mats)

    specs = [
        (
            house_1,
            "pp_house_1",
            "building",
            "Classic alpine chalet (~8.0 x 6.8 m, ~7.6 m above ground) with battered granite ground floor buried to glTF Y = -1.20 m, recessed oak plank door & stone entry steps, warm cream plaster upper walls with oak corner posts & beams, cantilevered front timber balcony with balusters and flower boxes, shuttered sunlit windows, deep overhanging slate gable roof with purlins, and granite chimney. Keep lift_m = 0.0.",
        ),
        (
            house_2,
            "pp_house_2",
            "building",
            "Tall narrow alpine village townhouse / bakery (~6.4 x 8.2 m, ~9.2 m above ground) with battered granite ground floor buried to glTF Y = -1.20 m, wide timber-framed bakery display window under a striped ember-and-cream awning canopy, recessed entry door & stone steps, half-timbered cream plaster upper stories & steep gable, steep weathered slate roof with crisp side roof dormer, shuttered windows, and tall granite chimney. Keep lift_m = 0.0.",
        ),
    ]

    manifest_entries = []
    for obj, asset_id, kind, notes in specs:
        gltf_path = export_gltf(obj, asset_id)
        info = verify_gltf(gltf_path, asset_id)
        print(
            f"VERIFIED {asset_id}: tris={info['triangles']} mats={info['material_count']} "
            f"above_ground_m={info['above_ground_m']} aabb_min={info['aabb_min_m']} "
            f"aabb_size={info['aabb_size_m']} footprint_r={info['footprint_radius_m']} "
            f"c0=[{info['c0_min']}, {info['c0_max']}]"
        )
        manifest_entries.append(
            {
                "id": asset_id,
                "pack": "penguin-pass",
                "kind": kind,
                "path": f"res://assets/penguin-pass/models/{asset_id}.gltf",
                "license": "CC0-1.0",
                "triangles": info["triangles"],
                "height_m": info["height_m"],
                "footprint_radius_m": info["footprint_radius_m"],
                "origin_at_base": False,
                "lift_m": 0.0,
                "up_axis": "Y",
                "scale": "1 unit = 1 metre. The glTF node has no translation, rotation, or scale.",
                "material_count": info["material_count"],
                "mesh_count": 1,
                "alpha_cutout": False,
                "vertex_color": True,
                "vertex_color_use_as_albedo": False,
                "aabb_min_m": info["aabb_min_m"],
                "aabb_size_m": info["aabb_size_m"],
                "surfaces": info["surfaces"],
                "notes": notes,
            }
        )

    render_lineup_preview(house_1, house_2)

    print("\n--- MANIFEST ENTRIES ---")
    print(json.dumps(manifest_entries, indent=2))
    print("PP_HOUSES_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
