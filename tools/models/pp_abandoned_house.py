# SPDX-License-Identifier: CC0-1.0
"""Run-Down Boarded-Up Farmhouse (`pp_abandoned_house`) for Penguin Pass's Lonely Road.

Stage 1 Draft — Stylized Graphic Travel-Poster architecture (`docs/art-direction.md`,
`docs/blender-assets.md`):
- Two-story rural farmhouse main block (~7.6 m wide X = -3.8..+3.8, ~5.8 m deep
  Y = -2.9..+2.9), side-gable ridge rising to Z ~ 8.15 m with a subtle structural sag.
- Full-width front sagging veranda porch (Y = -4.5..-2.9), front faces Blender -Y
  (glTF +Z), visibly sagging toward the right (+X) where the corner post tilts
  outward, with broken/missing balusters and weathered front steps.
- Solid battered weathered fieldstone foundation extending down to Blender
  Z = -1.20 m (glTF Y = -1.20 m) under the house, porch piers/skirt, front steps,
  and chimney breast.
- Peeling weathered rural plaster, weathered mossy cedar-slate roof with missing
  shingle gaps exposing 3D rafters, weathered grey-brown timber, and a tall stone
  chimney with jaggedly crumbled top courses.
- Boarded-up recessed windows on all four elevations with dark unlit dusty glass
  (#36404D), chunky crookedly nailed criss-crossed pine planks, faded sage shutters
  hanging crookedly off one hinge, and a front door nailed shut with a chunky "X"
  timber brace.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_abandoned_house.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_abandoned_house"

# Material slot indices
MAT_STONE = 0
MAT_PLASTER = 1
MAT_WOOD = 2
MAT_ROOF = 3

# Buried foundation bottom (Blender Z = -1.20 m -> glTF Y = -1.20 m)
FOOT_Z0 = -1.20

# World-aligned stone course scale (4 courses per 512 px tile)
STONE_BLOCK_W = 0.50
STONE_BLOCK_H = 0.28

# ---------------------------------------------------------------------------
# Colour utilities (strict sRGB COLOR_0 >= 0.55 -> linear >= 0.27)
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


def ao_col(v: float, cool: float = 0.0, warm: float = 0.0) -> tuple[float, float, float, float]:
    """Safe sRGB vertex colour strictly >= 0.58 per channel (linear >= 0.295)."""
    r = max(0.58, clamp01(v - cool * 0.04 + warm * 0.04))
    g = max(0.58, clamp01(v - cool * 0.015 + warm * 0.015))
    b = max(0.58, clamp01(v + cool * 0.04 - warm * 0.04))
    return (r, g, b, 1.0)


# Faded sage shutters tinted on MAT_PLASTER (avg ~ #D4C9B4) -> muted weathered sage ~ #788875
COL_SAGE_B = (0.62, 0.74, 0.69, 1.0)
COL_SAGE_T = (0.72, 0.85, 0.79, 1.0)

# Dark unlit dusty window glass (#36404D) tinted on MAT_ROOF smooth patch (avg ~ #505654)
# Keeps every COLOR_0 sRGB channel >= 0.60 (linear >= 0.32)!
COL_DUSTY_GLASS_B = (0.60, 0.68, 0.82, 1.0)
COL_DUSTY_GLASS_T = (0.68, 0.76, 0.90, 1.0)

# Dark attic cavity backing & chimney flue throat (on MAT_ROOF smooth patch, sRGB >= 0.58)
COL_DARK_CAVITY = (0.58, 0.61, 0.68, 1.0)

# Weathered structural timber vs brighter sun-bleached nailed pine boards
COL_WOOD_DARK_B = ao_col(0.72, cool=0.06)
COL_WOOD_DARK_T = ao_col(0.84, cool=0.02)
COL_WOOD_MID_B = ao_col(0.80, cool=0.04)
COL_WOOD_MID_T = ao_col(0.92, warm=0.02)
COL_WOOD_SOFFIT = ao_col(0.84, cool=0.03)
COL_DOOR_LEAF_B = ao_col(0.66, cool=0.08)
COL_DOOR_LEAF_T = ao_col(0.76, cool=0.05)
COL_PINE_BOARD_B = (0.93, 0.89, 0.79, 1.0)
COL_PINE_BOARD_T = (1.00, 0.96, 0.87, 1.0)
COL_RAW_PINE_B = (0.97, 0.92, 0.80, 1.0)
COL_RAW_PINE_T = (1.00, 0.98, 0.89, 1.0)

# Stage 3 craftsmanship accents (all sRGB >= 0.58 -> linear >= 0.295!)
COL_RUST_IRON_B = (0.76, 0.60, 0.58, 1.0)
COL_RUST_IRON_T = (0.92, 0.68, 0.60, 1.0)
COL_TIN_B = (0.64, 0.65, 0.66, 1.0)
COL_TIN_T = (0.82, 0.77, 0.74, 1.0)
COL_LATH_CAV = (0.62, 0.60, 0.59, 1.0)

# Smooth interior UV patch on abandoned_house_roof.png (single clean slate cell, zero joints)
SMOOTH_ROOF_UVS = [(0.19, 0.41), (0.23, 0.41), (0.23, 0.47), (0.19, 0.47)]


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
    """Generate four 512x512 seamless matte painterly textures (`abandoned_house_*.png`)."""

    # 1) abandoned_house_stone.png — Weathered irregular rural fieldstone masonry
    base_stone = hex_srgb(0x7F7D77)
    row_cuts = (
        (0.00, 0.24, 0.51, 0.76, 1.00),
        (0.00, 0.19, 0.44, 0.72, 1.00),
        (0.00, 0.29, 0.58, 0.82, 1.00),
        (0.00, 0.21, 0.47, 0.79, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        wob_v = (_fbm(u, v, 4, 4, 2, 3.1) - 0.5) * 0.024
        wob_u = (_fbm(u, v, 4, 4, 2, 7.9) - 0.5) * 0.020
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

        h_blk = _hash2(col, row, 2.7)
        h_warm = _hash2(col + 17, row + 5, 6.1)
        h_moss = _hash2(col + 31, row + 11, 9.3)

        tone = 0.82 + 0.28 * h_blk
        warm = (h_warm - 0.45) * 0.065

        n_broad = _fbm(u, v, 5, 5, 3, 11.4)
        n_facet = _fbm(u, v, 10, 10, 2, 18.2)
        grain = 0.90 + 0.14 * n_broad + 0.05 * (n_facet - 0.5)

        bevel = 1.0 + 0.07 * clamp01((v_loc - 0.80) / 0.14) - 0.07 * clamp01((0.16 - v_loc) / 0.12)

        edge_v = min(v_loc, 1.0 - v_loc)
        edge_u = min(uu - u0, u1 - uu) * rows
        mortar_w = 0.062
        m_fac = min(clamp01(edge_v / mortar_w), clamp01(edge_u / mortar_w))
        m_smooth = m_fac * m_fac * (3.0 - 2.0 * m_fac)

        sr = (base_stone[0] + warm) * tone * grain * bevel
        sg = (base_stone[1] + warm * 0.55) * tone * grain * bevel
        sb = (base_stone[2] - warm * 0.35) * tone * grain * bevel

        # Subtle sage-lichen patina in weathered mortar pockets
        moss_patch = clamp01((_fbm(u, v, 4, 4, 2, 41.0) - 0.54) * 3.0) * (0.4 + 0.6 * h_moss)
        mr, mg, mb = 0.30, 0.31, 0.30
        if moss_patch > 0.05:
            mp = min(0.35, moss_patch * 0.45)
            mr = mr * (1.0 - mp) + 0.34 * mp
            mg = mg * (1.0 - mp) + 0.40 * mp
            mb = mb * (1.0 - mp) + 0.31 * mp

        r = mr + (sr - mr) * m_smooth
        g = mg + (sg - mg) * m_smooth
        b = mb + (sb - mb) * m_smooth

        lum = srgb_lum((r, g, b))
        if lum < 0.20:
            boost = 0.20 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (r, g, b)

    # 2) abandoned_house_plaster.png — Aged rural parchment plaster (#D4C9B4) with
    #    vertical gravity water-streaks, restrained horizontal cracking / trowel strata,
    #    and soft low-contrast flaking limewash (no round leopard/camo spots!)
    base_plaster = hex_srgb(0xD4C9B4)
    aged_under = hex_srgb(0xB8AA93)

    def plaster_px(u: float, v: float) -> tuple[float, float, float]:
        # Broad calm sun-bleach drift across the wall
        n_macro = _fbm(u, v, 3, 2, 3, 21.3)
        # Vertical gravity water-streaks (high U freq, very low V freq, softly warped)
        u_w = (u + (_fbm(u, v, 4, 2, 2, 13.9) - 0.5) * 0.035) % 1.0
        n_streak_broad = _fbm(u_w, v, 8, 2, 3, 33.7)
        n_streak_fine = _fbm(u_w, v, 18, 2, 2, 41.5)
        # Horizontal trowel & plaster-lath age bands
        n_horiz = _fbm(u, v, 3, 10, 2, 59.1)
        # Restrained hairline horizontal plaster fissures
        v_crk = (v + (_fbm(u, v, 4, 4, 2, 71.2) - 0.5) * 0.04) % 1.0
        crk_wave = abs(_fbm(u, v_crk, 3, 14, 2, 83.4) - 0.5)
        crack = clamp01((0.022 - crk_wave) / 0.022) * clamp01((n_macro - 0.36) * 2.5)

        # Combine vertical water-streaks (stronger cool-taupe wash) with calm plaster tone
        streak_mask = clamp01((n_streak_broad - 0.44) * 1.9) * (0.65 + 0.35 * n_streak_fine)
        tone = (
            0.97
            + 0.06 * (n_macro - 0.5)
            + 0.035 * (n_horiz - 0.5)
            - 0.11 * streak_mask
            - 0.075 * crack
        )
        # Subtle cool-grey shift inside damp vertical streaks
        r = base_plaster[0] * tone - 0.012 * streak_mask
        g = base_plaster[1] * tone - 0.008 * streak_mask
        b = base_plaster[2] * tone + 0.006 * streak_mask

        # Restrained horizontal-elongated flaking limewash patches (low contrast, non-blobby)
        n_flake = _fbm(u, v, 3, 7, 3, 47.2)
        flake_mask = clamp01((n_flake - 0.64) * 4.5)
        flake_s = flake_mask * flake_mask * (3.0 - 2.0 * flake_mask) * 0.65
        if flake_s > 0.01:
            ur = aged_under[0] * (0.96 + 0.06 * n_horiz)
            ug = aged_under[1] * (0.96 + 0.06 * n_horiz)
            ub = aged_under[2] * (0.96 + 0.06 * n_horiz)
            r = r * (1.0 - flake_s) + ur * flake_s
            g = g * (1.0 - flake_s) + ug * flake_s
            b = b * (1.0 - flake_s) + ub * flake_s

        return (min(0.865, r), min(0.845, g), min(0.795, b))

    # 3) abandoned_house_wood.png — Weathered grey-brown rural timber & sun-bleached boards
    base_wood = hex_srgb(0x8D7B68)

    def wood_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 4
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 3, 5.1)
        h2 = _hash2(plank + 19, 7, 11.3)

        # Mix between silvered grey-taupe and warm weathered pine across planks
        tone = 0.86 + 0.24 * h1
        silver = (h2 - 0.5) * 0.07

        u_warp = (u + (_fbm(u, v, 4, 2, 2, 16.3) - 0.5) * 0.045) % 1.0
        fib_broad = _fbm(u_warp, v, 10, 2, 3, 23.7)
        fib_fine = _fbm(u_warp, v, 24, 4, 2, 31.9)
        grain = 0.88 + 0.17 * fib_broad + 0.06 * (fib_fine - 0.5)

        edge = min(u_loc, 1.0 - u_loc)
        seam = 0.76 + 0.24 * clamp01(edge / 0.055)

        weather = 0.94 + 0.06 * math.sin(v * 2.0 * math.pi + h1 * 5.0)
        scale = tone * grain * seam * weather
        r = (base_wood[0] - silver * 0.5) * scale
        g = (base_wood[1] - silver * 0.1) * scale
        b = (base_wood[2] + silver * 0.6) * scale

        lum = srgb_lum((r, g, b))
        if lum < 0.21:
            boost = 0.21 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (min(0.84, r), min(0.80, g), min(0.75, b))

    # 4) abandoned_house_roof.png — Weathered mossy cedar-slate roof shingles
    #    Note: keep a clean smooth interior zone around u=[0.18..0.28], v=[0.35..0.55]
    #    or consistent mid-tone shingle face so recessed dusty glass UVs read clean!
    base_roof = hex_srgb(0x52595D)

    def roof_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 8
        cols = 8
        row = int(v * rows) % rows
        v_loc = (v * rows) % 1.0
        u_shift = (u + (0.5 / cols if row % 2 == 1 else 0.0)) % 1.0
        col = int(u_shift * cols) % cols
        u_loc = (u_shift * cols) % 1.0

        h_tone = _hash2(col, row, 12.1)
        h_moss = _hash2(col + 23, row + 11, 17.3)
        h_cedar = _hash2(col + 37, row + 19, 29.7)

        tone = 0.84 + 0.30 * h_tone
        n_broad = _fbm(u, v, 5, 5, 3, 63.2)
        n_grain = _fbm(u, v, 16, 6, 2, 77.5)
        grain = 0.91 + 0.13 * n_broad + 0.05 * (n_grain - 0.5)

        # Horizontal shingle lap shadow & beveled butt edge
        if v_loc < 0.09:
            shade = 0.68 + 0.27 * (v_loc / 0.09)
        elif v_loc < 0.17:
            shade = 1.08 - 0.06 * ((v_loc - 0.09) / 0.08)
        else:
            shade = 1.02 - 0.13 * ((v_loc - 0.17) / 0.83)

        gap = min(u_loc, 1.0 - u_loc)
        if gap < 0.042:
            shade *= 0.72 + 0.28 * (gap / 0.042)

        # Subtle warm weathered cedar shift on some shingles
        cedar = (h_cedar - 0.5) * 0.05
        r = (base_roof[0] + cedar) * tone * grain * shade
        g = (base_roof[1] + cedar * 0.35) * tone * grain * shade
        b = (base_roof[2] - cedar * 0.45) * tone * grain * shade

        # Broad painterly olive-sage moss streaks along shingle laps
        moss_field = _fbm(u, v, 4, 4, 2, 88.4)
        if (h_moss > 0.55 or moss_field > 0.56) and v_loc < 0.45:
            m = (1.0 - v_loc / 0.45) * clamp01((moss_field - 0.42) * 2.4) * (0.45 + 0.55 * h_moss)
            m = clamp01(min(0.46, m))
            r = r * (1.0 - m) + 0.36 * m
            g = g * (1.0 - m) + 0.43 * m
            b = b * (1.0 - m) + 0.33 * m

        lum = srgb_lum((r, g, b))
        if lum < 0.195:
            boost = 0.195 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (r, g, b)

    return {
        "stone": _paint_png("abandoned_house_stone.png", 512, stone_px),
        "plaster": _paint_png("abandoned_house_plaster.png", 512, plaster_px),
        "wood": _paint_png("abandoned_house_wood.png", 512, wood_px),
        "roof": _paint_png("abandoned_house_roof.png", 512, roof_px),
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
        return (p.x / 2.8, p.y / 2.8)
    if ay >= ax:
        return (p.x / 2.8, p.z / 2.8)
    return (p.y / 2.8, p.z / 2.8)


def _wood_uv(p: Vector, n: Vector, grain_axis: str = "z") -> tuple[float, float]:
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
        elif material == MAT_WOOD:
            loop[uv_layer].uv = _wood_uv(p, n, grain_axis)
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
    col_bot: tuple[float, float, float, float] = (0.88, 0.88, 0.89, 1.0),
    col_top: tuple[float, float, float, float] = (0.98, 0.98, 0.98, 1.0),
    grain_axis: str = "auto",
    skip_faces: tuple[str, ...] = (),
) -> None:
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
        add_face(bm, uv_layer, col_layer, pts, n, material, colors=cols, grain_axis=grain_axis)


def add_transformed_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    hx: float,
    hy: float,
    hz: float,
    mat4: Matrix,
    material: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    grain_axis: str = "x",
    uv_offset: tuple[float, float] = (0.0, 0.0),
    skip_faces: tuple[str, ...] = (),
) -> None:
    """Arbitrarily oriented outward-wound box with local grain-aligned wood UVs."""
    rot = mat4.to_3x3()
    local_corners = {
        "000": Vector((-hx, -hy, -hz)),
        "100": Vector((hx, -hy, -hz)),
        "110": Vector((hx, hy, -hz)),
        "010": Vector((-hx, hy, -hz)),
        "001": Vector((-hx, -hy, hz)),
        "101": Vector((hx, -hy, hz)),
        "111": Vector((hx, hy, hz)),
        "011": Vector((-hx, hy, hz)),
    }
    world_corners = {k: mat4 @ v for k, v in local_corners.items()}

    def local_uv(lp: Vector, ln: Vector) -> tuple[float, float]:
        if material == MAT_WOOD:
            u, v = _wood_uv(lp, ln, grain_axis)
            return (u + uv_offset[0], v + uv_offset[1])
        if material == MAT_STONE:
            wp = mat4 @ lp
            wn = (rot @ ln).normalized()
            return _stone_uv(wp, wn)
        wp = mat4 @ lp
        wn = (rot @ ln).normalized()
        return _plaster_uv(wp, wn)

    faces_spec = (
        ("-y", ("000", "100", "101", "001"), Vector((0, -1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+x", ("100", "110", "111", "101"), Vector((1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+y", ("110", "010", "011", "111"), Vector((0, 1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("-x", ("010", "000", "001", "011"), Vector((-1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+z", ("001", "101", "111", "011"), Vector((0, 0, 1)), [col_top] * 4),
        ("-z", ("000", "010", "110", "100"), Vector((0, 0, -1)), [col_bot] * 4),
    )
    for tag, keys, ln, cols in faces_spec:
        if tag in skip_faces:
            continue
        wpts = [world_corners[k] for k in keys]
        wn = (rot @ ln).normalized()
        uvs = [local_uv(local_corners[k], ln) for k in keys]
        add_face(bm, uv_layer, col_layer, wpts, wn, material, colors=cols, explicit_uvs=uvs)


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


def add_beam_between(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    width: float,
    thickness: float,
    ref_normal: Vector,
    material: int,
    col0: tuple[float, float, float, float],
    col1: tuple[float, float, float, float],
    uv_offset: tuple[float, float] = (0.0, 0.0),
) -> None:
    """Arbitrary 3D timber strut/post/plank spanning from `p0` to `p1`."""
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    dx = axis / length
    ny = ref_normal.normalized()
    if abs(dx.dot(ny)) > 0.96:
        ny = Vector((0.0, 1.0, 0.0)) if abs(dx.y) < 0.8 else Vector((1.0, 0.0, 0.0))
    dz = dx.cross(ny).normalized()
    dy = dz.cross(dx).normalized()
    mid = (p0 + p1) * 0.5
    rot = Matrix((dx, dy, dz)).transposed().to_4x4()
    mat4 = Matrix.Translation(mid) @ rot
    add_transformed_box(
        bm, uv_layer, col_layer,
        hx=length * 0.5, hy=thickness * 0.5, hz=width * 0.5,
        mat4=mat4, material=material, col_bot=col0, col_top=col1,
        grain_axis="x", uv_offset=uv_offset,
    )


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


def _wall_point(wall_axis: str, outer_coord: float, sign: float, u: float, d_out: float, z: float) -> Vector:
    d = outer_coord + sign * d_out
    if wall_axis == "y":
        return Vector((u, d, z))
    return Vector((d, u, z))


def _wall_normal(wall_axis: str, sign: float) -> Vector:
    if wall_axis == "y":
        return Vector((0.0, sign, 0.0))
    return Vector((sign, 0.0, 0.0))


# ---------------------------------------------------------------------------
# Signature Abandonment Assemblies:
# - Boarded-up recessed windows + hanging crooked faded-sage shutters
# - Boarded front door with chunky "X" timber brace
# - Sagging gable roof with missing-shingle gaps exposing 3D rafters
# - Jaggedly crumbled tall fieldstone chimney
# ---------------------------------------------------------------------------


def add_smooth_roof_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    hx: float,
    hy: float,
    hz: float,
    mat4: Matrix,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    skip_faces: tuple[str, ...] = (),
) -> None:
    """Oriented matte metal/iron/tin box mapped cleanly onto the smooth slate UV patch."""
    rot = mat4.to_3x3()
    lc = {
        "000": Vector((-hx, -hy, -hz)),
        "100": Vector((hx, -hy, -hz)),
        "110": Vector((hx, hy, -hz)),
        "010": Vector((-hx, hy, -hz)),
        "001": Vector((-hx, -hy, hz)),
        "101": Vector((hx, -hy, hz)),
        "111": Vector((hx, hy, hz)),
        "011": Vector((-hx, hy, hz)),
    }
    wc = {k: mat4 @ v for k, v in lc.items()}
    faces_spec = (
        ("-y", ("000", "100", "101", "001"), Vector((0, -1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+x", ("100", "110", "111", "101"), Vector((1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+y", ("110", "010", "011", "111"), Vector((0, 1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("-x", ("010", "000", "001", "011"), Vector((-1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+z", ("001", "101", "111", "011"), Vector((0, 0, 1)), [col_top] * 4),
        ("-z", ("000", "010", "110", "100"), Vector((0, 0, -1)), [col_bot] * 4),
    )
    for tag, keys, ln, cols in faces_spec:
        if tag in skip_faces:
            continue
        wpts = [wc[k] for k in keys]
        wn = (rot @ ln).normalized()
        add_face(bm, uv_layer, col_layer, wpts, wn, MAT_ROOF, colors=cols, explicit_uvs=SMOOTH_ROOF_UVS)


def add_nail_plate(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pos: Vector,
    plank_dir: Vector,
    out_normal: Vector,
    size: float = 0.044,
    height: float = 0.022,
) -> None:
    """Chunky 3D forged rusted-iron nail head / bolt plate proud of a boarding plank."""
    dx = plank_dir.normalized()
    ny = out_normal.normalized()
    dz = dx.cross(ny).normalized()
    dx = ny.cross(dz).normalized()
    rot = Matrix((dx, ny, dz)).transposed().to_4x4()
    mat4 = Matrix.Translation(pos + ny * (height * 0.45)) @ rot
    add_smooth_roof_box(
        bm, uv_layer, col_layer,
        hx=size * 0.5, hy=height * 0.5, hz=size * 0.5,
        mat4=mat4, col_bot=COL_RUST_IRON_B, col_top=COL_RUST_IRON_T,
        skip_faces=("-y",),
    )


def add_lath_patch(
    bm, uv, col,
    wall_axis: str,
    outer_coord: float,
    sign: float,
    u0: float, u1: float,
    z0: float, z1: float,
    seed: float = 0.0,
) -> None:
    """Organic recessed patch where peeling plaster exposes horizontal weathered timber lath strips."""
    w = u1 - u0
    h = z1 - z0
    wn = _wall_normal(wall_axis, sign)

    # Dark recessed backing cavity where plaster fell off (stepped irregular silhouette via 2 overlapping panels)
    for pu0, pu1, pz0, pz1 in (
        (u0 + 0.05 * w, u1 - 0.08 * w, z0 + 0.14 * h, z1 - 0.06 * h),
        (u0 + 0.18 * w, u1 - 0.02 * w, z0 + 0.02 * h, z1 - 0.22 * h),
    ):
        pts = [
            _wall_point(wall_axis, outer_coord, sign, pu0, 0.016, pz0),
            _wall_point(wall_axis, outer_coord, sign, pu1, 0.016, pz0),
            _wall_point(wall_axis, outer_coord, sign, pu1, 0.016, pz1),
            _wall_point(wall_axis, outer_coord, sign, pu0, 0.016, pz1),
        ]
        add_face(bm, uv, col, pts, wn, MAT_PLASTER, [COL_LATH_CAV] * 4)

    # 6 uneven staggered horizontal weathered timber lath strips across the exposed patch
    n_laths = 6
    for li in range(n_laths):
        zf = (li + 0.5) / n_laths
        lz = z0 + h * (0.08 + 0.84 * zf)
        # Organic staggered ends so the exposed lath looks torn, not rectangular
        l_in = (0.06 + 0.16 * _hash2(li, 3, seed)) * w
        r_in = (0.06 + 0.18 * _hash2(li, 9, seed)) * w
        lu0 = u0 + l_in
        lu1 = u1 - r_in
        if lu1 - lu0 < 0.24:
            continue
        _wall_box(
            bm, uv, col, wall_axis, outer_coord, sign,
            lu0, lu1, -0.014, 0.036,
            lz - 0.026, lz + 0.026,
            MAT_WOOD, COL_WOOD_DARK_B, COL_PINE_BOARD_B, "x",
        )


def add_boarded_window(
    bm, uv, col,
    wall_axis: str,
    outer_coord: float,
    sign: float,
    u0: float, u1: float,
    z0: float, z1: float,
    boards: list[tuple[float, float, float, float]],
    shutter_left: float | None = None,
    shutter_right: float | None = None,
    seed: float = 0.0,
) -> None:
    """Recessed rural farmhouse window with dark unlit dusty glass (#36404D),
    chamfered projecting sill & header drip-cap, partial muntins, bold chunky
    crookedly nailed pine boards with 3D rusted iron nail heads, and optional
    faded-sage shutters hanging crookedly off one hinge."""
    w = u1 - u0
    h = z1 - z0
    uc = 0.5 * (u0 + u1)
    zc = 0.5 * (z0 + z1)
    fw = 0.095  # chunky rural frame casing

    # 1) Recessed dark unlit dusty glass pane (#36404D via MAT_ROOF smooth UV patch)
    g_pts = [
        _wall_point(wall_axis, outer_coord, sign, u0 + fw * 0.5, 0.025, z0 + fw * 0.5),
        _wall_point(wall_axis, outer_coord, sign, u1 - fw * 0.5, 0.025, z0 + fw * 0.5),
        _wall_point(wall_axis, outer_coord, sign, u1 - fw * 0.5, 0.025, z1 - fw * 0.5),
        _wall_point(wall_axis, outer_coord, sign, u0 + fw * 0.5, 0.025, z1 - fw * 0.5),
    ]
    add_face(
        bm, uv, col, g_pts, _wall_normal(wall_axis, sign), MAT_ROOF,
        colors=[COL_DUSTY_GLASS_B, COL_DUSTY_GLASS_B, COL_DUSTY_GLASS_T, COL_DUSTY_GLASS_T],
        explicit_uvs=SMOOTH_ROOF_UVS,
    )

    # 2) Deep projecting weathered timber casing (jambs, chamfered header drip-cap, chamfered sill + apron!)
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0, u0 + fw, 0.03, 0.135, z0, z1, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_DARK_T, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u1 - fw, u1, 0.03, 0.135, z0, z1, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_DARK_T, "z", extra_skip=("-z", "+z"))
    # Main header lintel + projecting stepped top drip-cap
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 - 0.10, u1 + 0.10, 0.03, 0.16, z1 - 0.01, z1 + 0.11, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_DARK_T, "x")
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 - 0.13, u1 + 0.13, 0.03, 0.19, z1 + 0.10, z1 + 0.155, MAT_WOOD, COL_WOOD_MID_B, COL_WOOD_MID_T, "x")
    # Projecting chamfered sill + under-sill corbel apron strip
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 - 0.09, u1 + 0.09, 0.03, 0.19, z0 - 0.08, z0 + 0.03, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, "x")
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 - 0.04, u1 + 0.04, 0.03, 0.11, z0 - 0.145, z0 - 0.075, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_DARK_T, "x", extra_skip=("+z",))

    # Remaining weathered muntin bar across center of recessed glass
    mw = 0.042
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, uc - mw * 0.5, uc + mw * 0.5, -0.02, 0.065, z0 + 0.02, z1 - 0.02, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 + fw * 0.7, u1 - fw * 0.7, -0.02, 0.065, zc - mw * 0.5, zc + mw * 0.5, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, "x")

    # 3) Optional faded-sage shutters (hanging crookedly off one hinge when angle != 0!)
    sh_w = min(0.46, w * 0.44)
    sh_h = h - 0.04
    sh_t = 0.055
    wn = _wall_normal(wall_axis, sign)

    def _add_shutter(side_dir: float, droop_deg: float) -> None:
        hinge_u = (u0 - 0.03) if side_dir < 0 else (u1 + 0.03)
        hinge_z = z0 + 0.24 if abs(droop_deg) > 8.0 else zc
        local_center_u = side_dir * (sh_w * 0.5)
        local_center_z = zc - hinge_z

        rad = math.radians(-droop_deg * side_dir)
        cu = local_center_u * math.cos(rad) - local_center_z * math.sin(rad)
        cz = local_center_u * math.sin(rad) + local_center_z * math.cos(rad)

        out_push = 0.065 + (0.045 if abs(droop_deg) > 8.0 else 0.0)
        p_center = _wall_point(wall_axis, outer_coord, sign, hinge_u + cu, out_push, hinge_z + cz)

        if wall_axis == "y":
            u_vec = Vector((1.0, 0.0, 0.0))
            n_vec = Vector((0.0, sign, 0.0))
        else:
            u_vec = Vector((0.0, 1.0, 0.0))
            n_vec = Vector((sign, 0.0, 0.0))
        z_vec = Vector((0.0, 0.0, 1.0))

        u_r = u_vec * math.cos(rad) + z_vec * math.sin(rad)
        z_r = -u_vec * math.sin(rad) + z_vec * math.cos(rad)
        n_r = n_vec
        if abs(droop_deg) > 8.0:
            tilt_out = Matrix.Rotation(math.radians(7.0 * side_dir), 3, z_r)
            u_r = tilt_out @ u_r
            n_r = tilt_out @ n_r
        if u_r.cross(n_r).dot(z_r) < 0.0:
            n_r = -n_r
        rot_m = Matrix((u_r.normalized(), n_r.normalized(), z_r.normalized())).transposed().to_4x4()
        mat4 = Matrix.Translation(p_center) @ rot_m
        add_transformed_box(
            bm, uv, col,
            hx=sh_w * 0.5, hy=sh_t * 0.5, hz=sh_h * 0.5,
            mat4=mat4, material=MAT_PLASTER,
            col_bot=COL_SAGE_B, col_top=COL_SAGE_T,
            grain_axis="z",
        )

    if shutter_left is not None:
        _add_shutter(-1.0, shutter_left)
    if shutter_right is not None:
        _add_shutter(1.0, shutter_right)

    # 4) Bold, chunky criss-crossed / stacked weathered pine boards + 3D rusted iron nail heads!
    plank_thick = 0.056
    for bi, (z_frac, ang_deg, bw, layer_idx) in enumerate(boards):
        bz = z0 + h * z_frac
        span_len = w + 0.42 + 0.10 * _hash2(bi, 7, seed)
        # Subtle asymmetric end overhang so boards look hand-salvaged & splintered
        asym = (_hash2(bi, 13, seed) - 0.5) * 0.09
        ang = math.radians(ang_deg)
        du = 0.5 * span_len * math.cos(ang)
        dz = 0.5 * span_len * math.sin(ang)
        d_center = 0.165 + layer_idx * (plank_thick + 0.008)
        p0 = _wall_point(wall_axis, outer_coord, sign, uc - du + asym, d_center, bz - dz)
        p1 = _wall_point(wall_axis, outer_coord, sign, uc + du + asym, d_center, bz + dz)

        tint = 0.94 + 0.06 * ((bi % 2) == 0)
        cb = (max(0.58, COL_PINE_BOARD_B[0] * tint), max(0.58, COL_PINE_BOARD_B[1] * tint), max(0.58, COL_PINE_BOARD_B[2] * tint), 1.0)
        ct = (max(0.58, COL_PINE_BOARD_T[0] * tint), max(0.58, COL_PINE_BOARD_T[1] * tint), max(0.58, COL_PINE_BOARD_T[2] * tint), 1.0)
        add_beam_between(
            bm, uv, col, p0, p1,
            width=bw, thickness=plank_thick, ref_normal=wn,
            material=MAT_WOOD, col0=cb, col1=ct,
            uv_offset=(0.27 * bi + seed * 0.13, 0.19 * bi),
        )
        # Chunky 3D rusted iron nail heads / bolt plates at both nailed plank ends!
        p_dir = (p1 - p0).normalized()
        for frac in (0.11, 0.89):
            np_pos = p0.lerp(p1, frac) + wn * (plank_thick * 0.5)
            add_nail_plate(bm, uv, col, np_pos, p_dir, wn, size=0.046, height=0.022)


def add_boarded_door(
    bm, uv, col,
    outer_y: float,
    sign: float,
    x0: float, x1: float,
    z0: float, z1: float,
    x_brace: bool = True,
) -> None:
    """Recessed weathered farmhouse plank door with rusted strap hinges and chunky 'X' brace + bolt plates."""
    fw = 0.115
    # Dark weathered plank door leaf deeply recessed inside casing (high contrast behind bright raw-pine X-brace)
    yl = outer_y + sign * 0.025
    add_face(
        bm, uv, col,
        (
            Vector((x0 + fw * 0.6, yl, z0)),
            Vector((x1 - fw * 0.6, yl, z0)),
            Vector((x1 - fw * 0.6, yl, z1 - 0.02)),
            Vector((x0 + fw * 0.6, yl, z1 - 0.02)),
        ),
        (0.0, sign, 0.0), MAT_WOOD,
        colors=[COL_DOOR_LEAF_B, COL_DOOR_LEAF_B, COL_DOOR_LEAF_T, COL_DOOR_LEAF_T],
        grain_axis="z",
    )
    # Heavy jambs, lintel & stepped top drip-cap
    _wall_box(bm, uv, col, "y", outer_y, sign, x0, x0 + fw, 0.08, 0.16, z0, z1, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, "y", outer_y, sign, x1 - fw, x1, 0.08, 0.16, z0, z1, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, "y", outer_y, sign, x0 - 0.14, x1 + 0.14, 0.08, 0.19, z1 - 0.02, z1 + 0.14, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, "x")
    _wall_box(bm, uv, col, "y", outer_y, sign, x0 - 0.17, x1 + 0.17, 0.08, 0.22, z1 + 0.13, z1 + 0.185, MAT_WOOD, COL_WOOD_MID_B, COL_WOOD_MID_T, "x")

    wn = Vector((0.0, sign, 0.0))
    # Forged rusted-iron strap hinges on left side of door leaf + latch plate on right
    for hz in (z0 + 0.42, z1 - 0.46):
        h_mat = Matrix.Translation((x0 + fw + 0.16, outer_y + sign * 0.045, hz))
        add_smooth_roof_box(bm, uv, col, 0.18, 0.018, 0.035, h_mat, COL_RUST_IRON_B, COL_RUST_IRON_T)
    latch_mat = Matrix.Translation((x1 - fw - 0.12, outer_y + sign * 0.055, z0 + 1.02))
    add_smooth_roof_box(bm, uv, col, 0.04, 0.025, 0.11, latch_mat, COL_RUST_IRON_B, COL_RUST_IRON_T)

    if x_brace:
        # Bold chunky warm raw-pine "X" timber brace nailed across the door opening
        p_bl = Vector((x0 - 0.20, outer_y + sign * 0.20, z0 + 0.22))
        p_tr = Vector((x1 + 0.22, outer_y + sign * 0.20, z1 - 0.14))
        p_tl = Vector((x0 - 0.22, outer_y + sign * 0.275, z1 - 0.20))
        p_br = Vector((x1 + 0.20, outer_y + sign * 0.275, z0 + 0.26))
        for pa, pb, pw, pt, uvo in (
            (p_bl, p_tr, 0.25, 0.068, (0.15, 0.0)),
            (p_tl, p_br, 0.25, 0.068, (0.55, 0.3)),
        ):
            add_beam_between(bm, uv, col, pa, pb, width=pw, thickness=pt, ref_normal=wn, material=MAT_WOOD, col0=COL_RAW_PINE_B, col1=COL_RAW_PINE_T, uv_offset=uvo)
            d_v = (pb - pa).normalized()
            for frac in (0.09, 0.91):
                add_nail_plate(bm, uv, col, pa.lerp(pb, frac) + wn * (pt * 0.5), d_v, wn, size=0.058, height=0.026)
        # Crooked horizontal cross-bar nailed across the upper middle + heavy bolt plates
        p_hl = Vector((x0 - 0.24, outer_y + sign * 0.345, z0 + (z1 - z0) * 0.56))
        p_hr = Vector((x1 + 0.24, outer_y + sign * 0.345, z0 + (z1 - z0) * 0.50))
        add_beam_between(bm, uv, col, p_hl, p_hr, width=0.21, thickness=0.060, ref_normal=wn, material=MAT_WOOD, col0=COL_RAW_PINE_B, col1=COL_RAW_PINE_T, uv_offset=(0.82, 0.4))
        d_h = (p_hr - p_hl).normalized()
        for frac in (0.10, 0.50, 0.90):
            add_nail_plate(bm, uv, col, p_hl.lerp(p_hr, frac) + wn * 0.030, d_h, wn, size=0.054, height=0.025)
    else:
        # Simpler 2-plank nailed closure for back utility door + nail heads
        for bi, (zf0, zf1, d_off) in enumerate(((0.34, 0.42, 0.185), (0.68, 0.62, 0.245))):
            p0 = Vector((x0 - 0.16, outer_y + sign * d_off, z0 + (z1 - z0) * zf0))
            p1 = Vector((x1 + 0.16, outer_y + sign * d_off, z0 + (z1 - z0) * zf1))
            add_beam_between(bm, uv, col, p0, p1, width=0.20, thickness=0.055, ref_normal=wn, material=MAT_WOOD, col0=COL_PINE_BOARD_B, col1=COL_PINE_BOARD_T, uv_offset=(0.3 * bi, 0.2 * bi))
            d_v = (p1 - p0).normalized()
            for frac in (0.11, 0.89):
                add_nail_plate(bm, uv, col, p0.lerp(p1, frac) + wn * 0.028, d_v, wn, size=0.048, height=0.022)


# ---------------------------------------------------------------------------
# Main Builder: pp_abandoned_house
# ---------------------------------------------------------------------------


def build_abandoned_house(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for m in ("Stone", "Plaster", "Wood", "Roof"):
        obj.data.materials.append(mats[m])

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Core farmhouse block: 7.6 m wide (X = -3.8..+3.8) x 5.8 m deep (Y = -2.9..+2.9)
    hx, hy = 3.80, 2.90
    x0, x1 = -hx, hx
    y0, y1 = -hy, hy

    z_plinth_top = 0.78
    z_cap_top = 0.90
    z_wall_top = 5.48

    # Sagging side-gable roof (ridge runs along X from ex0=-4.36 to ex1=+4.36)
    ex0, ex1 = -4.36, 4.36
    ey0, ey1 = -3.46, 3.46
    roof_slope = 0.85
    roof_dz = 0.24
    ridge_z_base = 8.20  # rises to Z ~ 8.20 m at ends, sagging to ~7.92 m in middle

    def ridge_sag(x: float) -> float:
        t = (x - 0.35) / 4.25
        u = max(0.0, 1.0 - t * t)
        return 0.28 * (u * u)

    def roof_top_z(x: float, y: float) -> float:
        ay = abs(y)
        # Sag strongest at the ridge, softening slightly toward the eaves
        eave_blend = clamp01(ay / abs(ey1))
        sag = ridge_sag(x) * (1.0 - 0.50 * eave_blend)
        return ridge_z_base - roof_slope * ay - sag

    def roof_bot_z(x: float, y: float) -> float:
        return roof_top_z(x, y) - roof_dz

    # Porch sag profile (sags noticeably toward the right +X!)
    def porch_t(x: float) -> float:
        return clamp01((x + 0.80) / 4.60)

    def porch_deck_top_z(x: float) -> float:
        return 0.72 - 0.16 * (porch_t(x) ** 1.6)

    def porch_roof_front_z(x: float) -> float:
        return 2.68 - 0.46 * (porch_t(x) ** 1.45)

    def porch_roof_back_z(x: float) -> float:
        return 3.28 - 0.10 * (porch_t(x) ** 1.45)

    # Palette tones (all sRGB >= 0.58!)
    c_st_root = ao_col(0.66, cool=0.14)
    c_st_gnd = ao_col(0.84, cool=0.06)
    c_st_top = ao_col(0.95, warm=0.02)
    c_pl_b = ao_col(0.86, cool=0.05)
    c_pl_m = ao_col(0.97, warm=0.02)
    c_pl_eave = ao_col(0.78, cool=0.10)

    # =========================================================================
    # 1) Battered weathered fieldstone foundation (Z = -1.20 .. +0.90 m) + Corner Quoins
    # =========================================================================
    add_frustum(bm, uv, col, 0.0, 0.0, FOOT_Z0, 0.00, hx + 0.30, hy + 0.30, hx + 0.12, hy + 0.12, MAT_STONE, c_st_root, c_st_gnd, cap_bottom=True)
    add_frustum(bm, uv, col, 0.0, 0.0, 0.00, z_plinth_top, hx + 0.12, hy + 0.12, hx + 0.06, hy + 0.06, MAT_STONE, c_st_gnd, c_st_top)
    add_frustum(bm, uv, col, 0.0, 0.0, z_plinth_top, z_plinth_top + 0.05, hx + 0.11, hy + 0.11, hx + 0.11, hy + 0.11, MAT_STONE, c_st_gnd, c_st_top)
    add_frustum(bm, uv, col, 0.0, 0.0, z_plinth_top + 0.05, z_cap_top, hx + 0.11, hy + 0.11, hx + 0.01, hy + 0.01, MAT_STONE, c_st_top, c_st_top, cap_top=True)

    # Stepped dressed fieldstone corner quoins alternating long/short on all 4 plinth corners
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            for qi, (qz0, qz1, qlen_x, qlen_y) in enumerate((
                (0.02, 0.27, 0.44, 0.28),
                (0.28, 0.53, 0.28, 0.44),
                (0.54, 0.77, 0.42, 0.28),
            )):
                qx_out = sx * (hx + 0.145)
                qy_out = sy * (hy + 0.145)
                qx0, qx1 = (qx_out, qx_out + qlen_x) if sx < 0 else (qx_out - qlen_x, qx_out)
                qy0, qy1 = (qy_out, qy_out + qlen_y) if sy < 0 else (qy_out - qlen_y, qy_out)
                add_box(bm, uv, col, qx0, qx1, qy0, qy1, qz0, qz1, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",))

    # =========================================================================
    # 2) Two-story peeling weathered plaster main block + side gable triangles
    #    Vertical AO bands: cool damp base -> sunlit mid-wall -> darker under belt & eaves
    # =========================================================================
    c_pl_sun = ao_col(0.99, warm=0.02)
    c_pl_belt = ao_col(0.80, cool=0.09)
    add_box(bm, uv, col, x0, x1, y0, y1, z_cap_top, 2.25, MAT_PLASTER, c_pl_b, c_pl_sun, skip_faces=("-z", "+z"))
    add_box(bm, uv, col, x0, x1, y0, y1, 2.25, 3.30, MAT_PLASTER, c_pl_sun, c_pl_belt, skip_faces=("-z", "+z"))
    add_box(bm, uv, col, x0, x1, y0, y1, 3.30, 4.45, MAT_PLASTER, c_pl_m, c_pl_sun, skip_faces=("-z", "+z"))
    add_box(bm, uv, col, x0, x1, y0, y1, 4.45, z_wall_top, MAT_PLASTER, c_pl_sun, c_pl_eave, skip_faces=("-z", "+z"))

    # Left (-X) and Right (+X) triangular gable walls tucked cleanly inside roof slab
    for gx, sx in ((x0, -1.0), (x1, 1.0)):
        peak_z = roof_bot_z(gx, 0.0) + 0.08
        add_face(
            bm, uv, col,
            (Vector((gx, y0, z_wall_top)), Vector((gx, y1, z_wall_top)), Vector((gx, 0.0, peak_z))),
            (sx, 0.0, 0.0), MAT_PLASTER, [c_pl_m, c_pl_m, c_pl_eave],
        )

    # Weathered timber corner trim boards & subtle mid-story water-table trim
    cw = 0.20
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx_p = sx * (hx - 0.04)
            cy_p = sy * (hy - 0.04)
            add_box(
                bm, uv, col,
                cx_p - cw * 0.5, cx_p + cw * 0.5, cy_p - cw * 0.5, cy_p + cw * 0.5,
                z_cap_top - 0.02, z_wall_top + 0.02,
                MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, "z", skip_faces=("-z", "+z"),
            )
    # Horizontal weathered timber belt board between 1st & 2nd stories
    add_box(bm, uv, col, x0 - 0.06, x1 + 0.06, y0 - 0.06, y1 + 0.06, 3.24, 3.38, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, "x")

    # =========================================================================
    # 3) Full-width Front Sagging Veranda Porch (Y = -4.50 .. -2.90)
    # =========================================================================
    py0 = -4.50
    py_pier = -4.32
    porch_xs = (-3.80, -1.90, 0.00, 1.90, 3.80)
    deck_thick = 0.16

    # Continuous battered fieldstone porch skirt buried down to FOOT_Z0 (-1.20 m)
    # Top follows the sagging deck underside seamlessly so zero shadow gap appears on the left!
    sk_xs = (-3.70, -1.90, 0.00, 1.90, 3.70)
    sk_y_top = -4.24
    sk_y_bot = -4.38
    sk_y_back = -2.86
    for i in range(len(sk_xs) - 1):
        xa, xb = sk_xs[i], sk_xs[i + 1]
        za_t = porch_deck_top_z(xa) - deck_thick + 0.04
        zb_t = porch_deck_top_z(xb) - deck_thick + 0.04
        xa_b = xa - (0.14 if i == 0 else 0.0)
        xb_b = xb + (0.14 if i == len(sk_xs) - 2 else 0.0)
        # Front battered stone face of porch skirt
        add_face(
            bm, uv, col,
            ((xa_b, sk_y_bot, FOOT_Z0), (xb_b, sk_y_bot, FOOT_Z0), (xb, sk_y_top, zb_t), (xa, sk_y_top, za_t)),
            (0.0, -1.0, 0.08), MAT_STONE, [c_st_root, c_st_root, c_st_top, c_st_top],
        )
        # Closed bottom cap at FOOT_Z0 = -1.20 m
        add_face(
            bm, uv, col,
            ((xa_b, sk_y_bot, FOOT_Z0), (xa_b, sk_y_back, FOOT_Z0), (xb_b, sk_y_back, FOOT_Z0), (xb_b, sk_y_bot, FOOT_Z0)),
            (0.0, 0.0, -1.0), MAT_STONE, [c_st_root] * 4,
        )
    # Left & right battered stone end walls of porch skirt
    for ex_s, ex_sb, nx_s in ((sk_xs[0], sk_xs[0] - 0.14, -1.0), (sk_xs[-1], sk_xs[-1] + 0.14, 1.0)):
        zt_s = porch_deck_top_z(ex_s) - deck_thick + 0.04
        add_face(
            bm, uv, col,
            ((ex_sb, sk_y_bot, FOOT_Z0), (ex_sb, sk_y_back, FOOT_Z0), (ex_s, sk_y_back, zt_s), (ex_s, sk_y_top, zt_s)),
            (nx_s, 0.0, 0.08), MAT_STONE, [c_st_root, c_st_root, c_st_top, c_st_top],
        )

    # 4 stout fieldstone porch piers extending cleanly down to FOOT_Z0 = -1.20 m
    # Center piers widened slightly to ±1.18 m to frame the boarded "X" front door clearly!
    pier_xs = (-3.54, -1.18, 1.18, 3.54)
    for px in pier_xs:
        z_ptop = porch_deck_top_z(px) - deck_thick + 0.05
        add_frustum(
            bm, uv, col, px, py_pier, FOOT_Z0, z_ptop,
            0.30, 0.30, 0.23, 0.23,
            MAT_STONE, c_st_root, c_st_top, cap_bottom=True, cap_top=True,
        )

    # Sagging timber porch deck (4 X-segments matching porch_deck_top_z)
    for i in range(len(porch_xs) - 1):
        xa, xb = porch_xs[i], porch_xs[i + 1]
        za_t, zb_t = porch_deck_top_z(xa), porch_deck_top_z(xb)
        za_b, zb_b = za_t - deck_thick, zb_t - deck_thick
        # Top deck surface
        add_face(
            bm, uv, col,
            ((xa, py0, za_t), (xb, py0, zb_t), (xb, y0 + 0.02, zb_t), (xa, y0 + 0.02, za_t)),
            (0.0, 0.0, 1.0), MAT_WOOD, [COL_WOOD_MID_B, COL_WOOD_MID_B, COL_WOOD_MID_T, COL_WOOD_MID_T], "x",
        )
        # Underside soffit
        add_face(
            bm, uv, col,
            ((xa, y0, za_b), (xb, y0, zb_b), (xb, py0, zb_b), (xa, py0, za_b)),
            (0.0, 0.0, -1.0), MAT_WOOD, [COL_WOOD_DARK_B] * 4, "x",
        )
        # Front rim joist fascia
        add_face(
            bm, uv, col,
            ((xa, py0, za_b), (xb, py0, zb_b), (xb, py0, zb_t), (xa, py0, za_t)),
            (0.0, -1.0, 0.0), MAT_WOOD, [COL_WOOD_DARK_B, COL_WOOD_DARK_B, COL_WOOD_MID_T, COL_WOOD_MID_T], "x",
        )
    # Left and right end caps of porch deck
    for ex_d, nx_d in ((porch_xs[0], -1.0), (porch_xs[-1], 1.0)):
        zt = porch_deck_top_z(ex_d)
        zb = zt - deck_thick
        add_face(
            bm, uv, col,
            ((ex_d, py0, zb), (ex_d, y0, zb), (ex_d, y0, zt), (ex_d, py0, zt)),
            (nx_d, 0.0, 0.0), MAT_WOOD, [COL_WOOD_DARK_B, COL_WOOD_DARK_B, COL_WOOD_MID_T, COL_WOOD_MID_T], "y",
        )

    # 4 Porch posts (rightmost corner post tilts noticeably outward under the sagging roof!)
    post_specs = [
        (-3.54, 0.00, 0.00),   # left corner: upright
        (-1.18, -0.02, 0.00),  # left of steps: nearly upright
        (1.18, 0.08, -0.04),   # right of steps: subtle outward lean
        (3.54, 0.42, -0.20),   # right corner: dramatic outward tilt!
    ]
    post_tops: list[Vector] = []
    post_bots: list[Vector] = []
    for px, top_dx, top_dy in post_specs:
        zd = porch_deck_top_z(px)
        # Solid square post shoe/plinth seated cleanly on porch deck right above the stone pier
        add_box(
            bm, uv, col,
            px - 0.13, px + 0.13, py_pier - 0.13, py_pier + 0.13,
            zd - 0.04, zd + 0.09,
            MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, "z", skip_faces=("-z",),
        )
        zb = zd - 0.04
        zt = porch_roof_front_z(px) + 0.02
        p_bot = Vector((px, py_pier, zb))
        p_top = Vector((px + top_dx, py_pier + top_dy, zt))
        post_bots.append(p_bot)
        post_tops.append(p_top)
        add_beam_between(
            bm, uv, col, p_bot, p_top,
            width=0.18, thickness=0.18, ref_normal=Vector((0.0, -1.0, 0.0)),
            material=MAT_WOOD, col0=COL_WOOD_DARK_B, col1=COL_WOOD_MID_T,
        )

    # Porch header beam connecting the tops of the 4 posts (visibly sagging on the right!)
    for i in range(len(post_tops) - 1):
        add_beam_between(
            bm, uv, col,
            post_tops[i] + Vector((0.0, 0.0, -0.08)),
            post_tops[i + 1] + Vector((0.0, 0.0, -0.08)),
            width=0.18, thickness=0.16, ref_normal=Vector((0.0, -1.0, 0.0)),
            material=MAT_WOOD, col0=COL_WOOD_DARK_B, col1=COL_WOOD_MID_T,
        )

    # Porch railings with missing balusters & sagging/broken right rail!
    def _add_baluster(p_bot: Vector, p_top: Vector) -> None:
        add_beam_between(
            bm, uv, col, p_bot, p_top,
            width=0.075, thickness=0.065, ref_normal=Vector((0.0, -1.0, 0.0)),
            material=MAT_WOOD, col0=COL_WOOD_DARK_B, col1=COL_WOOD_MID_T,
        )

    # Left bay railing (X = -3.54 .. -1.18): intact rails, 2 missing baluster gaps + 1 leaning baluster
    l_z0 = porch_deck_top_z(-3.54)
    l_z1 = porch_deck_top_z(-1.18)
    add_beam_between(bm, uv, col, Vector((-3.54, py_pier, l_z0 + 0.88)), Vector((-1.18, py_pier, l_z1 + 0.86)), 0.11, 0.11, Vector((0, -1, 0)), MAT_WOOD, COL_WOOD_MID_B, COL_WOOD_MID_T)
    add_beam_between(bm, uv, col, Vector((-3.54, py_pier, l_z0 + 0.14)), Vector((-1.18, py_pier, l_z1 + 0.14)), 0.08, 0.08, Vector((0, -1, 0)), MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_B)
    for bx, lean in ((-3.18, 0.0), (-2.90, 0.04), (-2.28, -0.09), (-1.52, 0.0)):
        zd = porch_deck_top_z(bx)
        _add_baluster(Vector((bx, py_pier, zd + 0.14)), Vector((bx + lean, py_pier, zd + 0.86)))

    # Right bay railing (X = +1.18 .. +3.54): snapped/sagging top rail + big missing baluster gap!
    r_z0 = porch_deck_top_z(1.18)
    r_z1 = porch_deck_top_z(3.54)
    add_beam_between(bm, uv, col, Vector((1.18, py_pier, r_z0 + 0.14)), Vector((3.54, py_pier, r_z1 + 0.12)), 0.08, 0.08, Vector((0, -1, 0)), MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_B)
    add_beam_between(bm, uv, col, Vector((1.18, py_pier, r_z0 + 0.84)), Vector((2.38, py_pier - 0.04, r_z0 + 0.42)), 0.10, 0.10, Vector((0, -1, 0)), MAT_WOOD, COL_WOOD_MID_B, COL_WOOD_MID_T)
    add_beam_between(bm, uv, col, Vector((3.00, py_pier - 0.06, r_z1 + 0.56)), Vector((3.64, py_pier - 0.08, r_z1 + 0.80)), 0.10, 0.10, Vector((0, -1, 0)), MAT_WOOD, COL_WOOD_MID_B, COL_WOOD_MID_T)
    _add_baluster(Vector((1.54, py_pier, porch_deck_top_z(1.54) + 0.14)), Vector((1.62, py_pier, porch_deck_top_z(1.54) + 0.72)))
    _add_baluster(Vector((3.26, py_pier, porch_deck_top_z(3.26) + 0.12)), Vector((3.42, py_pier - 0.06, porch_deck_top_z(3.26) + 0.68)))

    # Side return railings (-X intact w/ 1 gap, +X sagging w/ missing balusters)
    add_beam_between(bm, uv, col, Vector((-3.54, py_pier, l_z0 + 0.88)), Vector((-3.54, y0, l_z0 + 0.88)), 0.10, 0.10, Vector((-1, 0, 0)), MAT_WOOD, COL_WOOD_MID_B, COL_WOOD_MID_T)
    add_beam_between(bm, uv, col, Vector((-3.54, py_pier, l_z0 + 0.14)), Vector((-3.54, y0, l_z0 + 0.14)), 0.08, 0.08, Vector((-1, 0, 0)), MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_B)
    for by in (-3.96, -3.30):
        _add_baluster(Vector((-3.54, by, l_z0 + 0.14)), Vector((-3.54, by, l_z0 + 0.88)))

    add_beam_between(bm, uv, col, Vector((3.62, py_pier - 0.08, r_z1 + 0.78)), Vector((3.54, y0, r_z1 + 0.88)), 0.10, 0.10, Vector((1, 0, 0)), MAT_WOOD, COL_WOOD_MID_B, COL_WOOD_MID_T)
    add_beam_between(bm, uv, col, Vector((3.54, py_pier, r_z1 + 0.12)), Vector((3.54, y0, r_z1 + 0.14)), 0.08, 0.08, Vector((1, 0, 0)), MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_B)
    _add_baluster(Vector((3.54, -3.32, r_z1 + 0.14)), Vector((3.56, -3.36, r_z1 + 0.84)))

    # Sagging lean-to veranda porch roof (4 X-segments from X=-4.02 to +4.08)
    pr_xs = (-4.02, -1.90, 0.00, 1.95, 4.08)
    pr_y_front = -4.74
    pr_y_back = y0 + 0.04
    pr_dz = 0.16

    def porch_roof_uv(p: Vector) -> tuple[float, float]:
        s = (p.y - pr_y_front) / max(1e-4, pr_y_back - pr_y_front)
        return (p.x / 2.2, s * 1.15)

    c_re = ao_col(0.88, cool=0.06)
    c_rp = ao_col(0.98, warm=0.01)
    for i in range(len(pr_xs) - 1):
        xa, xb = pr_xs[i], pr_xs[i + 1]
        ya_f = pr_y_front - (0.14 if xa > 3.0 else 0.0)
        yb_f = pr_y_front - (0.14 if xb > 3.0 else 0.0)
        zfa, zfb = porch_roof_front_z(xa) + pr_dz, porch_roof_front_z(xb) + pr_dz
        zba, zbb = porch_roof_back_z(xa) + pr_dz, porch_roof_back_z(xb) + pr_dz

        # Top mossy-slate slope
        t_pts = [Vector((xa, ya_f, zfa)), Vector((xb, yb_f, zfb)), Vector((xb, pr_y_back, zbb)), Vector((xa, pr_y_back, zba))]
        add_face(bm, uv, col, t_pts, (0.0, -0.35, 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp], explicit_uvs=[porch_roof_uv(p) for p in t_pts])
        # Brighter timber underside soffit so porch recess never crushes dark
        b_pts = [Vector((xa, pr_y_back, zba - pr_dz)), Vector((xb, pr_y_back, zbb - pr_dz)), Vector((xb, yb_f, zfb - pr_dz)), Vector((xa, ya_f, zfa - pr_dz))]
        add_face(bm, uv, col, b_pts, (0.0, 0.35, -1.0), MAT_WOOD, [COL_WOOD_SOFFIT] * 4, "x")
        # Front eave fascia closing slab thickness
        f_pts = [Vector((xa, ya_f, zfa - pr_dz)), Vector((xb, yb_f, zfb - pr_dz)), Vector((xb, yb_f, zfb)), Vector((xa, ya_f, zfa))]
        add_face(bm, uv, col, f_pts, (0.0, -1.0, 0.0), MAT_WOOD, [COL_WOOD_DARK_B, COL_WOOD_DARK_B, COL_WOOD_MID_T, COL_WOOD_MID_T], "x")

    # Left & right side bargeboard caps of porch roof
    for ex_r, nx_r, yf_r in ((pr_xs[0], -1.0, pr_y_front), (pr_xs[-1], 1.0, pr_y_front - 0.14)):
        zf = porch_roof_front_z(ex_r) + pr_dz
        zb = porch_roof_back_z(ex_r) + pr_dz
        add_face(
            bm, uv, col,
            ((ex_r, yf_r, zf - pr_dz), (ex_r, pr_y_back, zb - pr_dz), (ex_r, pr_y_back, zb), (ex_r, yf_r, zf)),
            (nx_r, 0.0, 0.0), MAT_WOOD, [COL_WOOD_DARK_B, COL_WOOD_DARK_B, COL_WOOD_MID_T, COL_WOOD_MID_T], "y",
        )

    # Exposed weathered porch rafter tails underneath porch roof
    for rx in (-3.65, -2.40, -1.15, 0.10, 1.35, 2.60, 3.72):
        yf = pr_y_front - (0.10 if rx > 3.0 else 0.0)
        p0 = Vector((rx, yf + 0.04, porch_roof_front_z(rx) - 0.06))
        p1 = Vector((rx, y0 + 0.02, porch_roof_back_z(rx) - 0.06))
        add_beam_between(bm, uv, col, p0, p1, width=0.11, thickness=0.09, ref_normal=Vector((1.0, 0.0, 0.0)), material=MAT_WOOD, col0=COL_WOOD_MID_B, col1=COL_WOOD_MID_T)

    # Weathered front steps (X = -1.06 .. +1.06, Y = -5.30 .. -4.44) seated solidly on buried stone foundation!
    st_x0, st_x1 = -1.06, 1.06
    # Deep battered fieldstone foundation under steps extending back into porch skirt & down to FOOT_Z0 = -1.20 m
    add_frustum(bm, uv, col, 0.0, -4.76, FOOT_Z0, 0.20, 1.38, 0.66, 1.28, 0.58, MAT_STONE, c_st_root, c_st_top, cap_bottom=True, cap_top=True)
    # Solid stepped stone riser cores beneath the timber treads (zero daylight gaps between treads!)
    add_box(bm, uv, col, st_x0 + 0.02, st_x1 - 0.02, -5.18, -4.40, 0.18, 0.42, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z", "+y"))
    add_box(bm, uv, col, st_x0 + 0.02, st_x1 - 0.02, -4.90, -4.40, 0.40, 0.62, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z", "+y"))
    # Left & right fieldstone cheek walls seated inside the footing cap (zero coplanar sides)
    for sx_c in (st_x0 - 0.09, st_x1 + 0.09):
        add_box(bm, uv, col, sx_c - 0.09, sx_c + 0.09, -5.26, -4.42, 0.18, 0.56, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",))
    # 3 chunky weathered timber treads (middle tread slightly askew for run-down character!)
    treads = [
        (-5.26, -4.94, 0.25, 0.0),
        (-4.98, -4.66, 0.46, 3.0),
        (-4.70, -4.42, 0.66, -1.4),
    ]
    for ty0, ty1, tz, skew_deg in treads:
        mid = Vector((0.0, 0.5 * (ty0 + ty1), tz - 0.04))
        rot = Euler((0.0, math.radians(skew_deg * 0.35), math.radians(skew_deg)), "XYZ").to_matrix().to_4x4()
        add_transformed_box(
            bm, uv, col,
            hx=(st_x1 - st_x0) * 0.5, hy=(ty1 - ty0) * 0.5, hz=0.045,
            mat4=Matrix.Translation(mid) @ rot,
            material=MAT_WOOD, col_bot=COL_WOOD_DARK_B, col_top=COL_WOOD_MID_T,
            grain_axis="x",
        )

    # =========================================================================
    # 4) Boarded Front Door ("X" brace) + Boarded Back Utility Door
    # =========================================================================
    add_boarded_door(bm, uv, col, y0, -1.0, -0.64, 0.64, 0.72, 2.86, x_brace=True)
    # Back utility door (offset slightly left of center, with 2-step buried stone stoop)
    add_boarded_door(bm, uv, col, y1, 1.0, -0.58, 0.46, 0.88, 2.78, x_brace=False)
    add_frustum(bm, uv, col, -0.06, y1 + 0.46, FOOT_Z0, 0.46, 0.78, 0.52, 0.70, 0.46, MAT_STONE, c_st_root, c_st_top, cap_bottom=True, cap_top=True)
    add_box(bm, uv, col, -0.72, 0.60, y1 - 0.04, y1 + 0.54, 0.44, 0.86, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-y", "-z"))

    # =========================================================================
    # 5) Boarded-Up Windows Everywhere (with dark #36404D glass & crooked shutters)
    # =========================================================================
    # Front (-Y) 1st floor flanking front door (under porch)
    add_boarded_window(
        bm, uv, col, "y", y0, -1.0, -3.02, -1.78, 1.30, 2.62,
        boards=[(0.26, -10.0, 0.21, 0), (0.56, 15.0, 0.20, 1), (0.80, -6.0, 0.19, 0)],
        shutter_left=22.0, shutter_right=None, seed=1.1,
    )
    add_boarded_window(
        bm, uv, col, "y", y0, -1.0, 1.78, 3.02, 1.30, 2.62,
        boards=[(0.30, 19.0, 0.21, 0), (0.52, -21.0, 0.21, 1), (0.78, 7.0, 0.19, 0)],
        shutter_left=None, shutter_right=26.0, seed=2.3,
    )

    # Front (-Y) 2nd floor — 3 tall rural farmhouse windows (signature hero read!)
    add_boarded_window(
        bm, uv, col, "y", y0, -1.0, -3.00, -1.86, 3.70, 4.96,
        boards=[(0.28, 14.0, 0.20, 0), (0.56, -18.0, 0.21, 1), (0.80, 5.0, 0.19, 0)],
        shutter_left=4.0, shutter_right=24.0, seed=3.7,
    )
    add_boarded_window(
        bm, uv, col, "y", y0, -1.0, -0.58, 0.58, 3.70, 4.96,
        boards=[(0.36, -24.0, 0.21, 0), (0.64, 22.0, 0.21, 1)],
        shutter_left=None, shutter_right=None, seed=4.9,
    )
    add_boarded_window(
        bm, uv, col, "y", y0, -1.0, 1.86, 3.00, 3.70, 4.96,
        boards=[(0.24, -8.0, 0.20, 0), (0.54, 16.0, 0.21, 1), (0.76, -12.0, 0.19, 2)],
        shutter_left=20.0, shutter_right=3.0, seed=5.5,
    )

    # Left (-X) gable elevation: 1st floor, 2nd floor, and attic gable window
    add_boarded_window(
        bm, uv, col, "x", x0, -1.0, -0.62, 0.62, 1.32, 2.60,
        boards=[(0.30, 16.0, 0.21, 0), (0.66, -14.0, 0.21, 1)],
        shutter_left=None, shutter_right=21.0, seed=6.2,
    )
    add_boarded_window(
        bm, uv, col, "x", x0, -1.0, -0.60, 0.60, 3.72, 4.96,
        boards=[(0.28, -17.0, 0.20, 0), (0.55, 21.0, 0.21, 1), (0.80, -4.0, 0.19, 0)],
        shutter_left=25.0, shutter_right=2.0, seed=7.4,
    )
    add_boarded_window(
        bm, uv, col, "x", x0, -1.0, -0.46, 0.46, 5.88, 6.90,
        boards=[(0.38, -18.0, 0.19, 0), (0.66, 15.0, 0.19, 1)],
        shutter_left=None, shutter_right=None, seed=8.1,
    )

    # Right (+X) gable elevation (placed on front half clear of the tall stone chimney!)
    add_boarded_window(
        bm, uv, col, "x", x1, 1.0, -2.02, -0.88, 1.32, 2.60,
        boards=[(0.32, -16.0, 0.21, 0), (0.64, 18.0, 0.20, 1)],
        shutter_left=19.0, shutter_right=None, seed=9.3,
    )
    add_boarded_window(
        bm, uv, col, "x", x1, 1.0, -2.02, -0.88, 3.72, 4.96,
        boards=[(0.26, 12.0, 0.20, 0), (0.58, -20.0, 0.21, 1), (0.80, 9.0, 0.19, 0)],
        shutter_left=None, shutter_right=23.0, seed=10.6,
    )
    add_boarded_window(
        bm, uv, col, "x", x1, 1.0, -0.92, -0.06, 5.88, 6.84,
        boards=[(0.35, 19.0, 0.19, 0), (0.65, -16.0, 0.19, 1)],
        shutter_left=None, shutter_right=None, seed=11.2,
    )

    # Back (+Y) elevation: 2 ground windows + 2 upper windows flanking back door
    add_boarded_window(
        bm, uv, col, "y", y1, 1.0, -2.92, -1.78, 1.32, 2.60,
        boards=[(0.30, -14.0, 0.20, 0), (0.62, 17.0, 0.21, 1)],
        shutter_left=None, shutter_right=22.0, seed=12.4,
    )
    add_boarded_window(
        bm, uv, col, "y", y1, 1.0, 1.48, 2.68, 1.32, 2.60,
        boards=[(0.26, 11.0, 0.20, 0), (0.54, -19.0, 0.21, 1), (0.78, 6.0, 0.19, 0)],
        shutter_left=20.0, shutter_right=None, seed=13.7,
    )
    add_boarded_window(
        bm, uv, col, "y", y1, 1.0, -2.92, -1.78, 3.72, 4.96,
        boards=[(0.28, 16.0, 0.20, 0), (0.60, -22.0, 0.21, 1)],
        shutter_left=3.0, shutter_right=26.0, seed=14.8,
    )
    add_boarded_window(
        bm, uv, col, "y", y1, 1.0, 1.48, 2.68, 3.72, 4.96,
        boards=[(0.34, -20.0, 0.21, 0), (0.66, 18.0, 0.21, 1)],
        shutter_left=None, shutter_right=None, seed=15.9,
    )

    # =========================================================================
    # 6) Sagging Mossy Cedar-Slate Gable Roof with Organic Jagged Breaches,
    #    Snapped Rafters, Slipped Shingles & Clean Chimney Eave Notch
    # =========================================================================
    n_rx = 14
    n_rs = 7
    r_xs = [ex0 + (ex1 - ex0) * (i / n_rx) for i in range(n_rx + 1)]
    r_ss = [i / n_rs for i in range(n_rs + 1)]
    slope_cos = 1.0 / math.sqrt(1.0 + roof_slope * roof_slope)

    # Asymmetric stepped multi-cell roof breaches (side_sign, ix, iseg) — zero tidy rectangles!
    breach_front_right = {
        (-1, 8, 3), (-1, 9, 2), (-1, 9, 3), (-1, 10, 2), (-1, 10, 3), (-1, 10, 4), (-1, 11, 3),
    }
    breach_front_left = {
        (-1, 2, 1), (-1, 3, 1), (-1, 3, 2), (-1, 4, 1),
    }
    breach_back_left = {
        (1, 3, 3), (1, 4, 2), (1, 4, 3), (1, 5, 2), (1, 5, 3), (1, 5, 4),
    }
    missing_cells = breach_front_right | breach_front_left | breach_back_left

    # Rightmost back-slope overhang cells notched cleanly around the +X stone chimney shaft
    chimney_notch_cells = {(1, n_rx - 1, 1), (1, n_rx - 1, 2)}

    def main_roof_uv(p: Vector) -> tuple[float, float]:
        dist_eave = abs(ey1) - abs(p.y)
        slope_s = dist_eave / slope_cos
        return (p.x / 2.25, slope_s / 2.25)

    def add_roof_shingle_tab(
        cx: float, cy: float, side_sign: int,
        w_x: float, len_s: float, thick: float,
        z_lift: float, yaw_deg: float, pitch_deg: float = 0.0,
        col_a=None, col_b=None,
    ) -> None:
        """Single crooked/loose mossy-slate shingle slab sitting on the roof slope."""
        n_sl = Vector((0.0, side_sign * roof_slope, 1.0)).normalized()
        t_x = Vector((1.0, 0.0, 0.0))
        t_s = Vector((0.0, float(side_sign), -roof_slope)).normalized()
        # Local basis: X along ridge, Y downslope, Z normal to roof
        rot_base = Matrix((t_x, t_s, n_sl)).transposed()
        rot_var = Euler((math.radians(pitch_deg), 0.0, math.radians(yaw_deg)), "XYZ").to_matrix()
        rot_m = (rot_base @ rot_var).to_4x4()
        p_c = Vector((cx, cy, roof_top_z(cx, cy))) + n_sl * z_lift
        mat4 = Matrix.Translation(p_c) @ rot_m
        ca = col_a if col_a is not None else ao_col(0.84, cool=0.07)
        cb = col_b if col_b is not None else ao_col(0.95, cool=0.02)
        # Use MAT_ROOF with explicit shingle UVs mapped cleanly to a single cell
        rot3 = mat4.to_3x3()
        hx_s, hy_s, hz_s = w_x * 0.5, len_s * 0.5, thick * 0.5
        lc = {
            "000": Vector((-hx_s, -hy_s, -hz_s)),
            "100": Vector((hx_s, -hy_s, -hz_s)),
            "110": Vector((hx_s, hy_s, -hz_s)),
            "010": Vector((-hx_s, hy_s, -hz_s)),
            "001": Vector((-hx_s, -hy_s, hz_s)),
            "101": Vector((hx_s, -hy_s, hz_s)),
            "111": Vector((hx_s, hy_s, hz_s)),
            "011": Vector((-hx_s, hy_s, hz_s)),
        }
        wc = {k: mat4 @ v for k, v in lc.items()}
        faces_s = (
            ("+z", ("001", "101", "111", "011"), Vector((0, 0, 1)), [cb, cb, ca, ca]),
            ("-y", ("000", "100", "101", "001"), Vector((0, -1, 0)), [ca, ca, cb, cb]),
            ("+y", ("110", "010", "011", "111"), Vector((0, 1, 0)), [ca, ca, cb, cb]),
            ("+x", ("100", "110", "111", "101"), Vector((1, 0, 0)), [ca, ca, cb, cb]),
            ("-x", ("010", "000", "001", "011"), Vector((-1, 0, 0)), [ca, ca, cb, cb]),
        )
        for _tag, keys, ln, cols in faces_s:
            wpts = [wc[k] for k in keys]
            wn = (rot3 @ ln).normalized()
            add_face(bm, uv, col, wpts, wn, MAT_ROOF, colors=cols, explicit_uvs=[main_roof_uv(p) for p in wpts])

    c_shingle_edge = ao_col(0.70, cool=0.09)
    cav_uvs = [(0.19, 0.41), (0.23, 0.41), (0.23, 0.47), (0.19, 0.47)]

    for side_sign in (-1, 1):
        y_eave = ey0 if side_sign < 0 else ey1
        n_top = Vector((0.0, side_sign * roof_slope, 1.0)).normalized()
        n_bot = -n_top

        for ix in range(n_rx):
            xa, xb = r_xs[ix], r_xs[ix + 1]
            for iseg in range(n_rs):
                if (side_sign, ix, iseg) in chimney_notch_cells:
                    continue
                sa, sb = r_ss[iseg], r_ss[iseg + 1]
                ya = y_eave * sa
                yb = y_eave * sb

                ca = c_rp if sa < 0.15 else (ao_col(0.94, cool=0.03) if sa < 0.55 else c_re)
                cb = c_re if sb > 0.80 else ao_col(0.92, cool=0.04)

                # Underside timber soffit closes the overhang cleanly
                p_bot = [
                    Vector((xa, ya, roof_bot_z(xa, ya))),
                    Vector((xb, ya, roof_bot_z(xb, ya))),
                    Vector((xb, yb, roof_bot_z(xb, yb))),
                    Vector((xa, yb, roof_bot_z(xa, yb))),
                ]
                add_face(bm, uv, col, p_bot, n_bot, MAT_WOOD, [COL_WOOD_DARK_B] * 4, "x")

                if (side_sign, ix, iseg) in missing_cells:
                    # Solid dark cool-slate shadowed attic sheathing/cavity beneath the breach (zero sky bleed!)
                    cav_drop = roof_dz - 0.04
                    p_cav = [
                        Vector((xa, ya, roof_top_z(xa, ya) - cav_drop)),
                        Vector((xb, ya, roof_top_z(xb, ya) - cav_drop)),
                        Vector((xb, yb, roof_top_z(xb, yb) - cav_drop)),
                        Vector((xa, yb, roof_top_z(xa, yb) - cav_drop)),
                    ]
                    add_face(bm, uv, col, p_cav, n_top, MAT_ROOF, [COL_DARK_CAVITY] * 4, explicit_uvs=cav_uvs)

                    # Close ONLY outer edges that border an intact roof cell (using dark shingle-edge tone,
                    # NOT a bright wooden picture-frame!)
                    p_top_e = [
                        Vector((xa, ya, roof_top_z(xa, ya))),
                        Vector((xb, ya, roof_top_z(xb, ya))),
                        Vector((xb, yb, roof_top_z(xb, yb))),
                        Vector((xa, yb, roof_top_z(xa, yb))),
                    ]
                    neighbors = (
                        (0, 1, (side_sign, ix, iseg - 1)),
                        (1, 2, (side_sign, ix + 1, iseg)),
                        (2, 3, (side_sign, ix, iseg + 1)),
                        (3, 0, (side_sign, ix - 1, iseg)),
                    )
                    cell_mid = sum(p_top_e, Vector((0, 0, 0))) * 0.25
                    for e0, e1, nb in neighbors:
                        if nb in missing_cells:
                            continue
                        e_mid = (p_top_e[e0] + p_top_e[e1]) * 0.5
                        in_n = cell_mid - e_mid
                        in_n -= n_top * in_n.dot(n_top)
                        add_face(
                            bm, uv, col,
                            (p_cav[e0], p_cav[e1], p_top_e[e1], p_top_e[e0]),
                            in_n, MAT_ROOF, [COL_DARK_CAVITY, COL_DARK_CAVITY, c_shingle_edge, c_shingle_edge],
                            explicit_uvs=cav_uvs,
                        )
                else:
                    p_top = [
                        Vector((xa, ya, roof_top_z(xa, ya))),
                        Vector((xb, ya, roof_top_z(xb, ya))),
                        Vector((xb, yb, roof_top_z(xb, yb))),
                        Vector((xa, yb, roof_top_z(xa, yb))),
                    ]
                    add_face(
                        bm, uv, col, p_top, n_top, MAT_ROOF,
                        colors=[ca, ca, cb, cb],
                        explicit_uvs=[main_roof_uv(p) for p in p_top],
                    )

        # Front (-Y) and Back (+Y) eave fascia boards following the subtle sag
        for ix in range(n_rx):
            xa, xb = r_xs[ix], r_xs[ix + 1]
            zta, ztb = roof_top_z(xa, y_eave), roof_top_z(xb, y_eave)
            zba, zbb = zta - roof_dz - 0.03, ztb - roof_dz - 0.03
            add_face(
                bm, uv, col,
                ((xa, y_eave, zba), (xb, y_eave, zbb), (xb, y_eave, ztb), (xa, y_eave, zta)),
                (0.0, float(side_sign), 0.0), MAT_WOOD,
                [COL_WOOD_DARK_B, COL_WOOD_DARK_B, COL_WOOD_MID_T, COL_WOOD_MID_T], "x",
            )

    # --- Exposed broken/snapped rafters, uneven laths, jagged rim shingles & slipped shingles ---
    n_front = Vector((0.0, -roof_slope, 1.0)).normalized()
    n_back = Vector((0.0, roof_slope, 1.0)).normalized()

    # 1) Front-right hero breach (X ~ 0.62..3.11, Y ~ -0.99..-2.47)
    # Surviving slightly weathered rafter + snapped drooping upper/lower rafter stubs + broken laths
    add_beam_between(bm, uv, col, Vector((1.56, -0.96, roof_top_z(1.56, -0.96) - 0.11)), Vector((1.56, -2.02, roof_top_z(1.56, -2.02) - 0.11)), 0.11, 0.09, n_front, MAT_WOOD, COL_WOOD_MID_B, COL_PINE_BOARD_T, (0.1, 0.0))
    # Snapped drooping upper rafter stub jutting downward into dark attic cavity!
    add_beam_between(bm, uv, col, Vector((2.18, -0.95, roof_top_z(2.18, -0.95) - 0.10)), Vector((2.14, -1.68, roof_top_z(2.14, -1.68) - 0.21)), 0.11, 0.09, n_front, MAT_WOOD, COL_WOOD_DARK_B, COL_PINE_BOARD_B, (0.4, 0.2))
    # Broken lower stub poking back up at a slight twist
    add_beam_between(bm, uv, col, Vector((2.24, -2.48, roof_top_z(2.24, -2.48) - 0.11)), Vector((2.28, -1.94, roof_top_z(2.28, -1.94) - 0.15)), 0.105, 0.085, n_front, MAT_WOOD, COL_WOOD_MID_B, COL_PINE_BOARD_T, (0.7, 0.1))
    # Short partial rafter on the left wing of the stepped breach
    add_beam_between(bm, uv, col, Vector((1.02, -1.46, roof_top_z(1.02, -1.46) - 0.11)), Vector((1.00, -1.98, roof_top_z(1.00, -1.98) - 0.13)), 0.10, 0.085, n_front, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, (0.3, 0.4))
    # Two uneven broken horizontal lath strips (stopping abruptly mid-hole, tilted slightly!)
    add_beam_between(bm, uv, col, Vector((1.22, -1.24, roof_top_z(1.22, -1.24) - 0.04)), Vector((2.05, -1.30, roof_top_z(2.05, -1.30) - 0.06)), 0.075, 0.04, n_front, MAT_WOOD, COL_PINE_BOARD_B, COL_PINE_BOARD_T, (0.2, 0.3))
    add_beam_between(bm, uv, col, Vector((1.72, -1.82, roof_top_z(1.72, -1.82) - 0.04)), Vector((2.98, -1.72, roof_top_z(2.98, -1.72) - 0.05)), 0.075, 0.04, n_front, MAT_WOOD, COL_WOOD_MID_B, COL_PINE_BOARD_B, (0.6, 0.1))
    # Jagged overhanging broken shingle tabs along the breach perimeter (breaks up grid edges!)
    add_roof_shingle_tab(1.38, -1.04, -1, 0.44, 0.36, 0.032, 0.018, 11.0, -4.0)
    add_roof_shingle_tab(2.38, -1.06, -1, 0.42, 0.34, 0.030, 0.022, -15.0, 5.0)
    add_roof_shingle_tab(1.08, -1.92, -1, 0.46, 0.32, 0.030, 0.016, -9.0, 3.0)
    add_roof_shingle_tab(2.86, -1.58, -1, 0.40, 0.36, 0.032, 0.020, 18.0, -3.0)
    add_roof_shingle_tab(2.02, -2.42, -1, 0.44, 0.34, 0.030, 0.018, 7.0, 4.0)
    # Loose slipped shingles sitting haphazardly down-slope below front-right breach!
    add_roof_shingle_tab(1.68, -2.74, -1, 0.42, 0.34, 0.032, 0.028, -22.0, 2.0)
    add_roof_shingle_tab(2.44, -2.96, -1, 0.40, 0.32, 0.030, 0.030, 16.0, -2.0)
    add_roof_shingle_tab(2.12, -3.22, -1, 0.44, 0.34, 0.032, 0.026, -11.0, 3.0)

    # 2) Front-left upper L-shaped breach (X ~ -3.11..-1.25, Y ~ -0.49..-1.48)
    add_beam_between(bm, uv, col, Vector((-2.16, -0.48, roof_top_z(-2.16, -0.48) - 0.11)), Vector((-2.16, -1.50, roof_top_z(-2.16, -1.50) - 0.11)), 0.105, 0.09, n_front, MAT_WOOD, COL_WOOD_MID_B, COL_PINE_BOARD_T, (0.2, 0.2))
    add_beam_between(bm, uv, col, Vector((-2.64, -0.48, roof_top_z(-2.64, -0.48) - 0.10)), Vector((-2.58, -0.96, roof_top_z(-2.58, -0.96) - 0.18)), 0.10, 0.085, n_front, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, (0.5, 0.1))
    add_beam_between(bm, uv, col, Vector((-3.06, -0.78, roof_top_z(-3.06, -0.78) - 0.04)), Vector((-1.92, -0.84, roof_top_z(-1.92, -0.84) - 0.05)), 0.075, 0.04, n_front, MAT_WOOD, COL_PINE_BOARD_B, COL_PINE_BOARD_T, (0.8, 0.3))
    add_roof_shingle_tab(-2.82, -0.56, -1, 0.44, 0.32, 0.030, 0.020, -14.0, -3.0)
    add_roof_shingle_tab(-1.54, -0.60, -1, 0.42, 0.34, 0.030, 0.018, 12.0, 4.0)
    add_roof_shingle_tab(-2.34, -1.44, -1, 0.40, 0.32, 0.030, 0.018, 19.0, -2.0)
    # Loose slipped shingles down-slope below front-left breach
    add_roof_shingle_tab(-2.22, -1.94, -1, 0.42, 0.34, 0.032, 0.026, 24.0, 2.0)
    add_roof_shingle_tab(-1.72, -2.52, -1, 0.40, 0.32, 0.030, 0.026, -18.0, -2.0)

    # 3) Back-left breach (X ~ -2.49..-0.62, Y ~ +0.99..+2.47)
    add_beam_between(bm, uv, col, Vector((-1.54, 0.96, roof_top_z(-1.54, 0.96) - 0.11)), Vector((-1.54, 2.00, roof_top_z(-1.54, 2.00) - 0.11)), 0.11, 0.09, n_back, MAT_WOOD, COL_WOOD_MID_B, COL_PINE_BOARD_T, (0.3, 0.1))
    add_beam_between(bm, uv, col, Vector((-0.98, 0.96, roof_top_z(-0.98, 0.96) - 0.10)), Vector((-1.04, 1.66, roof_top_z(-1.04, 1.66) - 0.20)), 0.105, 0.085, n_back, MAT_WOOD, COL_WOOD_DARK_B, COL_PINE_BOARD_B, (0.6, 0.2))
    add_beam_between(bm, uv, col, Vector((-0.94, 2.48, roof_top_z(-0.94, 2.48) - 0.11)), Vector((-0.90, 1.98, roof_top_z(-0.90, 1.98) - 0.15)), 0.10, 0.085, n_back, MAT_WOOD, COL_WOOD_MID_B, COL_PINE_BOARD_T, (0.1, 0.5))
    add_beam_between(bm, uv, col, Vector((-1.92, 1.32, roof_top_z(-1.92, 1.32) - 0.04)), Vector((-0.86, 1.24, roof_top_z(-0.86, 1.24) - 0.05)), 0.075, 0.04, n_back, MAT_WOOD, COL_PINE_BOARD_B, COL_PINE_BOARD_T, (0.4, 0.4))
    add_beam_between(bm, uv, col, Vector((-2.44, 1.82, roof_top_z(-2.44, 1.82) - 0.04)), Vector((-1.32, 1.88, roof_top_z(-1.32, 1.88) - 0.06)), 0.075, 0.04, n_back, MAT_WOOD, COL_WOOD_MID_B, COL_PINE_BOARD_B, (0.7, 0.2))
    add_roof_shingle_tab(-1.80, 1.04, 1, 0.44, 0.34, 0.030, 0.018, -13.0, -3.0)
    add_roof_shingle_tab(-0.78, 1.18, 1, 0.42, 0.34, 0.030, 0.020, 17.0, 4.0)
    add_roof_shingle_tab(-2.32, 1.54, 1, 0.42, 0.32, 0.030, 0.018, 10.0, -3.0)
    add_roof_shingle_tab(-1.02, 2.40, 1, 0.44, 0.34, 0.030, 0.020, -16.0, 3.0)
    # Loose slipped shingles down-slope on back slope
    add_roof_shingle_tab(-1.46, 2.78, 1, 0.42, 0.34, 0.032, 0.028, 21.0, 2.0)
    add_roof_shingle_tab(-0.88, 3.04, 1, 0.40, 0.32, 0.030, 0.026, -15.0, -2.0)

    # Peaked overlapping cedar-slate ridge-cap tiles with 2 missing & 2 dislodged tiles over the sag!
    cap_hw = 0.175
    missing_ridge_tiles = {6, 9}
    tilted_ridge_tiles = {5: 5.5, 7: -7.0, 10: 6.0}
    for ix in range(n_rx):
        xa, xb = r_xs[ix], r_xs[ix + 1]
        za_peak = roof_top_z(xa, 0.0) + 0.095
        zb_peak = roof_top_z(xb, 0.0) + 0.095
        za_side = roof_top_z(xa, cap_hw) - 0.01
        zb_side = roof_top_z(xb, cap_hw) - 0.01
        if ix in missing_ridge_tiles:
            # Expose the weathered wooden ridge pole underneath where ridge tiles fell away!
            add_beam_between(
                bm, uv, col,
                Vector((xa - 0.02, 0.0, roof_top_z(xa, 0.0) + 0.01)),
                Vector((xb + 0.02, 0.0, roof_top_z(xb, 0.0) + 0.01)),
                width=0.14, thickness=0.12, ref_normal=Vector((0.0, 0.0, 1.0)),
                material=MAT_WOOD, col0=COL_WOOD_DARK_B, col1=COL_WOOD_MID_T,
            )
            continue
        # Subtle tile lap step + optional slight crooking on adjacent dislodged tiles
        y_shift = 0.0
        z_lift = 0.012 if (ix % 2 == 1) else 0.0
        if ix in tilted_ridge_tiles:
            y_shift = 0.045 * (1.0 if tilted_ridge_tiles[ix] > 0 else -1.0)
            z_lift += 0.025
        for sy in (-1.0, 1.0):
            pts = [
                Vector((xa, sy * cap_hw + y_shift, za_side + z_lift)),
                Vector((xb, sy * cap_hw + y_shift * 0.6, zb_side + z_lift)),
                Vector((xb, y_shift * 0.6, zb_peak + z_lift)),
                Vector((xa, y_shift, za_peak + z_lift)),
            ]
            add_face(bm, uv, col, pts, (0.0, sy, 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp], explicit_uvs=[main_roof_uv(p) for p in pts])
        # Cap exposed tile ends adjacent to missing tiles or gable ends
        if ix == 0 or (ix - 1) in missing_ridge_tiles:
            add_face(bm, uv, col, ((xa, -cap_hw + y_shift, za_side + z_lift), (xa, cap_hw + y_shift, za_side + z_lift), (xa, y_shift, za_peak + z_lift)), (-1.0, 0.0, 0.0), MAT_ROOF, [c_re, c_re, c_rp])
        if ix == n_rx - 1 or (ix + 1) in missing_ridge_tiles:
            add_face(bm, uv, col, ((xb, -cap_hw + y_shift * 0.6, zb_side + z_lift), (xb, cap_hw + y_shift * 0.6, zb_side + z_lift), (xb, y_shift * 0.6, zb_peak + z_lift)), (1.0, 0.0, 0.0), MAT_ROOF, [c_re, c_re, c_rp])

    # Left (-X) and Right (+X) gable bargeboards (notched cleanly around the +X chimney shaft!)
    barge_t = 0.085
    barge_drop = 0.05

    def _add_barge_segment(bx0: float, bx1: float, ya: float, yb: float, n_sl: tuple[float, float, float]) -> None:
        xm = 0.5 * (bx0 + bx1)
        zta, ztb = roof_top_z(xm, ya), roof_top_z(xm, yb)
        zba, zbb = zta - roof_dz - barge_drop, ztb - roof_dz - barge_drop
        add_face(bm, uv, col, ((bx0, ya, zba), (bx0, ya, zta), (bx0, yb, ztb), (bx0, yb, zbb)), (-1.0, 0.0, 0.0), MAT_WOOD, [COL_WOOD_DARK_B, COL_WOOD_MID_T, COL_WOOD_MID_T, COL_WOOD_DARK_B], "y")
        add_face(bm, uv, col, ((bx1, ya, zba), (bx1, ya, zta), (bx1, yb, ztb), (bx1, yb, zbb)), (1.0, 0.0, 0.0), MAT_WOOD, [COL_WOOD_DARK_B, COL_WOOD_MID_T, COL_WOOD_MID_T, COL_WOOD_DARK_B], "y")
        add_face(bm, uv, col, ((bx0, ya, zta), (bx1, ya, zta), (bx1, yb, ztb), (bx0, yb, ztb)), n_sl, MAT_WOOD, [COL_WOOD_MID_T] * 4, "y")
        add_face(bm, uv, col, ((bx0, ya, zba), (bx1, ya, zba), (bx1, yb, zbb), (bx0, yb, zbb)), (-n_sl[0], -n_sl[1], -n_sl[2]), MAT_WOOD, [COL_WOOD_DARK_B] * 4, "y")
        # Cap both ends cleanly
        ny_a = -1.0 if ya < yb else 1.0
        add_face(bm, uv, col, ((bx0, ya, zba), (bx1, ya, zba), (bx1, ya, zta), (bx0, ya, zta)), (0.0, ny_a, 0.0), MAT_WOOD, [COL_WOOD_DARK_B, COL_WOOD_DARK_B, COL_WOOD_MID_T, COL_WOOD_MID_T], "x")
        add_face(bm, uv, col, ((bx0, yb, zbb), (bx1, yb, zbb), (bx1, yb, ztb), (bx0, yb, ztb)), (0.0, -ny_a, 0.0), MAT_WOOD, [COL_WOOD_DARK_B, COL_WOOD_DARK_B, COL_WOOD_MID_T, COL_WOOD_MID_T], "x")

    # Left (-X) gable: full front & back bargeboards
    lx0, lx1 = ex0 - 0.02, ex0 - 0.02 + barge_t
    _add_barge_segment(lx0, lx1, ey0, 0.0, (0.0, -roof_slope, 1.0))
    _add_barge_segment(lx0, lx1, 0.0, ey1, (0.0, roof_slope, 1.0))

    # Right (+X) gable: full front bargeboard, and back bargeboard notched cleanly around chimney (Y = 0.46..1.38)!
    rx0, rx1 = ex1 + 0.02 - barge_t, ex1 + 0.02
    _add_barge_segment(rx0, rx1, ey0, 0.0, (0.0, -roof_slope, 1.0))
    _add_barge_segment(rx0, rx1, 0.0, 0.46, (0.0, roof_slope, 1.0))
    _add_barge_segment(rx0, rx1, 1.38, ey1, (0.0, roof_slope, 1.0))

    # Exposed ridge beam & purlin stubs protruding past gable bargeboards
    for py_p in (-2.05, 0.0, 2.05):
        for sx_p in (-1.0, 1.0):
            ex_p = ex0 if sx_p < 0 else ex1
            pz = roof_bot_z(ex_p, py_p)
            xa_p = ex_p - 0.14 if sx_p < 0 else ex_p - 0.48
            xb_p = ex_p + 0.48 if sx_p < 0 else ex_p + 0.14
            add_box(bm, uv, col, xa_p, xb_p, py_p - 0.09, py_p + 0.09, pz - 0.20, pz + 0.02, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, "x", skip_faces=("+z",))

    # =========================================================================
    # 7) Tall Stone Chimney with Crumbled Top Courses & Clean Roof Flashing Collar
    # =========================================================================
    ch_cx = 4.10
    ch_cy = 0.92
    # Buried fieldstone chimney footing down to FOOT_Z0 = -1.20 m
    add_frustum(bm, uv, col, ch_cx, ch_cy, FOOT_Z0, 0.00, 0.62, 0.86, 0.52, 0.76, MAT_STONE, c_st_root, c_st_gnd, cap_bottom=True)
    # Wide lower chimney breast (Z = 0.00 .. 2.85 m)
    add_frustum(bm, uv, col, ch_cx, ch_cy, 0.00, 2.85, 0.52, 0.76, 0.48, 0.70, MAT_STONE, c_st_gnd, c_st_top)
    # Stepped tapering shoulders (Z = 2.85 .. 3.55 m)
    add_frustum(bm, uv, col, ch_cx - 0.02, ch_cy, 2.85, 3.55, 0.48, 0.70, 0.40, 0.44, MAT_STONE, c_st_gnd, c_st_top, cap_top=True)
    # Tall slender stone chimney stack rising cleanly through the notched +X eave (Z = 3.52 .. 7.75 m)
    st_cx = ch_cx - 0.02  # X = 3.69 .. 4.47 (protrudes cleanly past gable eave ex1 = 4.36!)
    hs_x, hs_y = 0.39, 0.42
    add_box(bm, uv, col, st_cx - hs_x, st_cx + hs_x, ch_cy - hs_y, ch_cy + hs_y, 3.52, 7.75, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",))

    # Sloped stone-and-dark-slate flashing shoulder collar where the +X roof meets the chimney stack
    fl_x0, fl_x1 = st_cx - hs_x - 0.06, st_cx + hs_x + 0.06
    fl_y0, fl_y1 = ch_cy - hs_y - 0.06, ch_cy + hs_y + 0.06
    fl_z0_t = roof_top_z(3.74, fl_y0) + 0.14
    fl_z1_t = roof_top_z(3.74, fl_y1) + 0.14
    fl_z0_b = fl_z0_t - 0.34
    fl_z1_b = fl_z1_t - 0.34
    # Top sloped slate flashing cap
    add_face(bm, uv, col, ((fl_x0, fl_y0, fl_z0_t), (fl_x1, fl_y0, fl_z0_t), (fl_x1, fl_y1, fl_z1_t), (fl_x0, fl_y1, fl_z1_t)), (0.0, roof_slope, 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp], explicit_uvs=cav_uvs)
    # 4 vertical stone flashing collar faces hugging the chimney stack
    add_face(bm, uv, col, ((fl_x0, fl_y0, fl_z0_b), (fl_x1, fl_y0, fl_z0_b), (fl_x1, fl_y0, fl_z0_t), (fl_x0, fl_y0, fl_z0_t)), (0.0, -1.0, 0.0), MAT_STONE, [c_st_gnd, c_st_gnd, c_st_top, c_st_top])
    add_face(bm, uv, col, ((fl_x1, fl_y1, fl_z1_b), (fl_x0, fl_y1, fl_z1_b), (fl_x0, fl_y1, fl_z1_t), (fl_x1, fl_y1, fl_z1_t)), (0.0, 1.0, 0.0), MAT_STONE, [c_st_gnd, c_st_gnd, c_st_top, c_st_top])
    add_face(bm, uv, col, ((fl_x1, fl_y0, fl_z0_b), (fl_x1, fl_y1, fl_z1_b), (fl_x1, fl_y1, fl_z1_t), (fl_x1, fl_y0, fl_z0_t)), (1.0, 0.0, 0.0), MAT_STONE, [c_st_gnd, c_st_gnd, c_st_top, c_st_top])
    add_face(bm, uv, col, ((fl_x0, fl_y1, fl_z1_b), (fl_x0, fl_y0, fl_z0_b), (fl_x0, fl_y0, fl_z0_t), (fl_x0, fl_y1, fl_z1_t)), (-1.0, 0.0, 0.0), MAT_STONE, [c_st_gnd, c_st_gnd, c_st_top, c_st_top])
    add_face(bm, uv, col, ((fl_x0, fl_y1, fl_z1_b), (fl_x1, fl_y1, fl_z1_b), (fl_x1, fl_y0, fl_z0_b), (fl_x0, fl_y0, fl_z0_b)), (0.0, -roof_slope, -1.0), MAT_STONE, [c_st_root] * 4)

    # Dark recessed flue cavity at Z = 7.76 m
    hf_x, hf_y = 0.20, 0.22
    flue_pts = [
        Vector((st_cx - hf_x, ch_cy - hf_y, 7.76)),
        Vector((st_cx + hf_x, ch_cy - hf_y, 7.76)),
        Vector((st_cx + hf_x, ch_cy + hf_y, 7.76)),
        Vector((st_cx - hf_x, ch_cy + hf_y, 7.76)),
    ]
    add_face(bm, uv, col, flue_pts, (0.0, 0.0, 1.0), MAT_ROOF, [COL_DARK_CAVITY] * 4, explicit_uvs=cav_uvs)

    # Jaggedly crumbled/broken top masonry courses (Z = 7.75 .. 8.72 m)!
    # Built as uneven stepped perimeter stone piers so the broken silhouette reads boldly!
    crumble_blocks = [
        # (dx0, dx1, dy0, dy1, z1) relative to (st_cx, ch_cy)
        (-hs_x, -0.04, -hs_y, 0.10, 8.70),       # Front-left tallest surviving jagged corner!
        (-hs_x, 0.06, 0.06, hs_y, 8.44),         # Back-left stepped course
        (0.02, hs_x, 0.04, hs_y, 8.16),          # Back-right broken lower
        (0.06, hs_x, -hs_y, 0.08, 7.94),         # Front-right deeply crumbled away!
        (-0.08, 0.14, -hs_y, -hs_y + 0.19, 8.24),# Mid-front jagged tooth
    ]
    for dx0, dx1, dy0, dy1, zb_top in crumble_blocks:
        add_box(
            bm, uv, col,
            st_cx + dx0, st_cx + dx1, ch_cy + dy0, ch_cy + dy1,
            7.72, zb_top, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",),
        )

    # 2 slightly dislodged/tilted broken cap stones perched on the crumbled rim
    cap1_mat = Matrix.Translation((st_cx - 0.22, ch_cy - 0.22, 8.75)) @ Euler((math.radians(-6), math.radians(9), math.radians(14)), "XYZ").to_matrix().to_4x4()
    add_transformed_box(bm, uv, col, 0.18, 0.17, 0.075, cap1_mat, MAT_STONE, c_st_gnd, c_st_top)
    cap2_mat = Matrix.Translation((st_cx + 0.20, ch_cy + 0.22, 8.21)) @ Euler((math.radians(8), math.radians(-11), math.radians(-18)), "XYZ").to_matrix().to_4x4()
    add_transformed_box(bm, uv, col, 0.16, 0.16, 0.07, cap2_mat, MAT_STONE, c_st_gnd, c_st_top)

    # =========================================================================
    # 8) Stage 3 High-Detail Craftsmanship & Abandonment Storytelling
    # =========================================================================
    def add_tin_segment(p0: Vector, p1: Vector, w_size: float, h_size: float, ref_n: Vector) -> None:
        axis = p1 - p0
        length = axis.length
        if length < 1e-5:
            return
        dx = axis / length
        ny = ref_n.normalized()
        if abs(dx.dot(ny)) > 0.96:
            ny = Vector((0.0, 1.0, 0.0)) if abs(dx.y) < 0.8 else Vector((1.0, 0.0, 0.0))
        dz = dx.cross(ny).normalized()
        dy = dz.cross(dx).normalized()
        mid = (p0 + p1) * 0.5
        rot = Matrix((dx, dy, dz)).transposed().to_4x4()
        add_smooth_roof_box(
            bm, uv, col,
            hx=length * 0.5, hy=w_size * 0.5, hz=h_size * 0.5,
            mat4=Matrix.Translation(mid) @ rot,
            col_bot=COL_TIN_B, col_top=COL_TIN_T,
        )

    # 8a) Sagging weathered tin rain gutter along Front (-Y) eave (detached & drooping right!)
    g_front_pts = [
        Vector((-4.34, ey0 - 0.08, roof_top_z(-4.34, ey0) - 0.16)),
        Vector((-2.40, ey0 - 0.08, roof_top_z(-2.40, ey0) - 0.16)),
        Vector((-0.40, ey0 - 0.08, roof_top_z(-0.40, ey0) - 0.16)),
        Vector((1.55, ey0 - 0.08, roof_top_z(1.55, ey0) - 0.17)),
        Vector((3.00, ey0 - 0.14, roof_top_z(3.00, ey0) - 0.42)),
        Vector((4.30, ey0 - 0.20, roof_top_z(4.30, ey0) - 0.72)),  # Detached & drooping dramatically!
    ]
    for i in range(len(g_front_pts) - 1):
        add_tin_segment(g_front_pts[i], g_front_pts[i + 1], 0.13, 0.11, Vector((0.0, -1.0, 0.0)))
    # Rusted iron gutter brackets along surviving front eave
    for bx_g in (-4.10, -2.55, -0.95, 0.55, 1.50):
        gz = roof_top_z(bx_g, ey0) - 0.15
        b_mat = Matrix.Translation((bx_g, ey0 - 0.05, gz))
        add_smooth_roof_box(bm, uv, col, 0.025, 0.09, 0.075, b_mat, COL_RUST_IRON_B, COL_RUST_IRON_T)

    # Crooked broken downspout pipe clinging down front-left (-X, -Y) corner!
    ds_p0 = Vector((-4.18, ey0 - 0.08, roof_top_z(-4.18, ey0) - 0.20))
    ds_p1 = Vector((-3.96, y0 - 0.06, 4.66))
    ds_p2 = Vector((-3.96, y0 - 0.06, 3.46))
    ds_p3 = Vector((-4.28, y0 - 0.16, 2.18))  # Broken lower pipe tilting free past left porch eave!
    add_tin_segment(ds_p0, ds_p1, 0.095, 0.095, Vector((-1.0, 0.0, 0.0)))
    add_tin_segment(ds_p1, ds_p2, 0.095, 0.095, Vector((-1.0, 0.0, 0.0)))
    add_tin_segment(ds_p2, ds_p3, 0.095, 0.095, Vector((-1.0, 0.0, 0.0)))
    # 2 rusted iron wall-strap bands clamping upper downspout to front-left corner
    for sz_d in (4.42, 3.68):
        s_mat = Matrix.Translation((-3.92, y0 - 0.06, sz_d))
        add_smooth_roof_box(bm, uv, col, 0.085, 0.065, 0.032, s_mat, COL_RUST_IRON_B, COL_RUST_IRON_T)

    # Weathered tin rain gutter along Back (+Y) eave (drooping slightly on right clear of chimney)
    g_back_pts = [
        Vector((-4.32, ey1 + 0.08, roof_top_z(-4.32, ey1) - 0.16)),
        Vector((-1.60, ey1 + 0.08, roof_top_z(-1.60, ey1) - 0.16)),
        Vector((1.05, ey1 + 0.08, roof_top_z(1.05, ey1) - 0.18)),
        Vector((3.58, ey1 + 0.14, roof_top_z(3.58, ey1) - 0.50)),
    ]
    for i in range(len(g_back_pts) - 1):
        add_tin_segment(g_back_pts[i], g_back_pts[i + 1], 0.13, 0.11, Vector((0.0, 1.0, 0.0)))

    # 8b) 3 Organic recessed patches of exposed horizontal timber lath where plaster peeled off!
    add_lath_patch(bm, uv, col, "y", y0, -1.0, 0.76, 1.66, 3.78, 4.74, seed=21.3)
    add_lath_patch(bm, uv, col, "y", y1, 1.0, -1.06, 0.68, 3.82, 4.86, seed=34.7)
    add_lath_patch(bm, uv, col, "x", x0, -1.0, 0.94, 2.12, 1.44, 2.48, seed=48.1)

    # 8c) Crumbled loose fieldstones resting naturally on roof, porch roof & chimney base!
    def add_fallen_stone(pos: Vector, sx: float, sy: float, sz: float, rot_deg: tuple[float, float, float]) -> None:
        m = Matrix.Translation(pos) @ Euler(tuple(math.radians(a) for a in rot_deg), "XYZ").to_matrix().to_4x4()
        add_transformed_box(bm, uv, col, sx * 0.5, sy * 0.5, sz * 0.5, m, MAT_STONE, c_st_gnd, c_st_top)

    # Stones tumbled onto main roof slopes below the broken chimney crown
    add_fallen_stone(Vector((3.36, -0.74, roof_top_z(3.36, -0.74) + 0.06)), 0.30, 0.24, 0.18, (-36, 8, 22))
    add_fallen_stone(Vector((3.14, -1.68, roof_top_z(3.14, -1.68) + 0.05)), 0.26, 0.20, 0.16, (-40, -12, -18))
    add_fallen_stone(Vector((3.38, 1.78, roof_top_z(3.38, 1.78) + 0.06)), 0.32, 0.24, 0.18, (38, 10, -24))
    add_fallen_stone(Vector((3.50, 2.52, roof_top_z(3.50, 2.52) + 0.05)), 0.24, 0.20, 0.15, (40, -8, 15))
    # Stones resting on the sagging right porch roof
    p_rz1 = porch_roof_front_z(3.05) + 0.42
    p_rz2 = porch_roof_front_z(3.52) + 0.28
    add_fallen_stone(Vector((3.05, -3.72, p_rz1)), 0.28, 0.22, 0.16, (-18, 14, 31))
    add_fallen_stone(Vector((3.52, -4.18, p_rz2)), 0.24, 0.20, 0.14, (-20, -10, -26))
    # Fallen rubble stones grounded at the base of the chimney breast (sunk 4 cm below Z = 0)
    add_fallen_stone(Vector((4.62, 0.12, 0.08)), 0.36, 0.28, 0.24, (6, -8, 28))
    add_fallen_stone(Vector((4.68, 0.96, 0.06)), 0.30, 0.24, 0.20, (-5, 11, -34))

    # 8d) Fallen/detached faded-sage shutter propped crookedly against left front steps/porch plinth!
    sh_mat = (
        Matrix.Translation((-1.86, -4.56, 0.565))
        @ Euler((math.radians(24.0), math.radians(-8.0), math.radians(14.0)), "XYZ").to_matrix().to_4x4()
    )
    add_transformed_box(bm, uv, col, 0.23, 0.030, 0.58, sh_mat, MAT_PLASTER, COL_SAGE_B, COL_SAGE_T, grain_axis="z")
    # Two weathered timber cross-battens on the fallen shutter
    for bz_s in (-0.34, 0.34):
        b_mat = sh_mat @ Matrix.Translation((0.0, -0.028, bz_s))
        add_transformed_box(bm, uv, col, 0.21, 0.018, 0.045, b_mat, MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, grain_axis="x")

    # 8e) Tipped-over slatted wooden farmhouse crate on the left porch deck!
    cr_z = porch_deck_top_z(-2.68)
    cr_mat = (
        Matrix.Translation((-2.68, -3.76, cr_z + 0.22))
        @ Euler((math.radians(12.0), math.radians(-18.0), math.radians(28.0)), "XYZ").to_matrix().to_4x4()
    )
    # 4 corner posts of the crate
    for cx_k in (-0.25, 0.25):
        for cy_k in (-0.18, 0.18):
            add_transformed_box(bm, uv, col, 0.035, 0.035, 0.20, cr_mat @ Matrix.Translation((cx_k, cy_k, 0.0)), MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, grain_axis="z")
    # Horizontal slatted sides (one front slat slightly skewed/loose!)
    for sz_k in (-0.14, 0.0, 0.14):
        skew = math.radians(9.0) if sz_k > 0.1 else 0.0
        for sy_k in (-0.20, 0.20):
            s_m = cr_mat @ Matrix.Translation((0.0, sy_k, sz_k)) @ Euler((0.0, skew, 0.0), "XYZ").to_matrix().to_4x4()
            add_transformed_box(bm, uv, col, 0.28, 0.018, 0.045, s_m, MAT_WOOD, COL_WOOD_MID_B, COL_PINE_BOARD_T, grain_axis="x")
        for sx_k in (-0.27, 0.27):
            s_m = cr_mat @ Matrix.Translation((sx_k, 0.0, sz_k))
            add_transformed_box(bm, uv, col, 0.018, 0.20, 0.045, s_m, MAT_WOOD, COL_WOOD_MID_B, COL_PINE_BOARD_T, grain_axis="y")
    # Bottom crate floor
    add_transformed_box(bm, uv, col, 0.26, 0.19, 0.02, cr_mat @ Matrix.Translation((0.0, 0.0, -0.18)), MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_B, grain_axis="x")

    # 8f) Tipped/leaning rustic wooden porch chair on the sagging right porch deck!
    ch_z = porch_deck_top_z(2.38)
    chair_mat = (
        Matrix.Translation((2.38, -3.66, ch_z + 0.42))
        @ Euler((math.radians(-18.0), math.radians(24.0), math.radians(-26.0)), "XYZ").to_matrix().to_4x4()
    )
    # 4 legs (back legs rise up to form backrest stiles!)
    for lx_c in (-0.20, 0.20):
        add_transformed_box(bm, uv, col, 0.028, 0.028, 0.23, chair_mat @ Matrix.Translation((lx_c, -0.19, -0.21)), MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, grain_axis="z")
        add_transformed_box(bm, uv, col, 0.028, 0.028, 0.48, chair_mat @ Matrix.Translation((lx_c, 0.19, 0.04)), MAT_WOOD, COL_WOOD_DARK_B, COL_WOOD_MID_T, grain_axis="z")
    # Plank seat
    add_transformed_box(bm, uv, col, 0.24, 0.22, 0.028, chair_mat @ Matrix.Translation((0.0, 0.0, 0.01)), MAT_WOOD, COL_WOOD_MID_B, COL_PINE_BOARD_T, grain_axis="x")
    # 2 backrest horizontal slats (upper slat slightly crooked)
    add_transformed_box(bm, uv, col, 0.22, 0.020, 0.055, chair_mat @ Matrix.Translation((0.0, 0.19, 0.26)), MAT_WOOD, COL_WOOD_MID_B, COL_PINE_BOARD_T, grain_axis="x")
    add_transformed_box(bm, uv, col, 0.22, 0.020, 0.055, chair_mat @ Matrix.Translation((0.0, 0.19, 0.44)) @ Euler((0.0, math.radians(-6.0), 0.0), "XYZ").to_matrix().to_4x4(), MAT_WOOD, COL_WOOD_MID_B, COL_PINE_BOARD_T, grain_axis="x")

    # =========================================================================
    # Smooth shading by default + selective 45 deg sharp creases (EDGE_SPLIT)
    # Welds coincident vertices on gentle sags (roof, porch, gutter) for silky
    # smooth shading while keeping every >= 45 deg architectural corner razor-crisp!
    # =========================================================================
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.0005)
    for f in bm.faces:
        f.smooth = True
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(45.0)
    mod.use_edge_sharp = True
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


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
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
        raise RuntimeError(f"export failed for {ASSET_ID}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Fix external image URIs to ../textures/abandoned_house_*.png and remove stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "plaster" in raw:
            name = "abandoned_house_plaster.png"
        elif "wood" in raw:
            name = "abandoned_house_wood.png"
        elif "roof" in raw:
            name = "abandoned_house_roof.png"
        else:
            name = "abandoned_house_stone.png"
        img["uri"] = f"../textures/{name}"
        img["name"] = name
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    # Strict opaque matte PBR contract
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


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"{ASSET_ID}: unexpected node transform '{k}'"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE", f"{ASSET_ID}: alphaMode != OPAQUE"
        assert mat.get("doubleSided") is False, f"{ASSET_ID}: doubleSided not false"
        assert pbr["metallicFactor"] == 0.0, f"{ASSET_ID}: metallic != 0"
        assert pbr["roughnessFactor"] == 0.96, f"{ASSET_ID}: roughness != 0.96"
        spec = mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor")
        assert spec == 0.0, f"{ASSET_ID}: specularFactor != 0 ({spec})"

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
        assert "COLOR_0" in attrs, f"{ASSET_ID}: missing COLOR_0"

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
        surfaces.append(dict(material=mat_name, triangles=tri_count))

        for t in range(tri_count):
            i0, i1, i2 = indices[t * 3], indices[t * 3 + 1], indices[t * 3 + 2]
            p0, p1, p2 = Vector(positions[i0]), Vector(positions[i1]), Vector(positions[i2])
            cen = ((p0.x + p1.x + p2.x) / 3.0, (p0.y + p1.y + p2.y) / 3.0, (p0.z + p1.z + p2.z) / 3.0)
            fn = (p1 - p0).cross(p2 - p0)
            if fn.length > 1e-8:
                fn.normalize()
                tris_data.append((mat_name, cen, fn))

    assert not has_c1, f"{ASSET_ID}: unexpected COLOR_1 present"
    assert c0_min >= 0.27, f"{ASSET_ID}: linear COLOR_0 min {c0_min:.4f} < 0.27 (sRGB < 0.55)"
    assert c0_max <= 1.001, f"{ASSET_ID}: linear COLOR_0 max {c0_max:.4f} > 1.0"
    assert abs(mins[1] - FOOT_Z0) < 0.01, f"{ASSET_ID}: buried footing min Y={mins[1]} != {FOOT_Z0}"
    assert 8.0 <= maxs[1] <= 9.2, f"{ASSET_ID}: above-ground max Y={maxs[1]} outside 8.0..9.2"

    def check_dir(label: str, mat_filter: str | None, pred, axis: int, sign: float, thresh: float = 0.50, max_thresh: float = 1.01) -> None:
        hits = 0
        wrong = 0
        for mname, cen, fn in tris_data:
            if mat_filter is not None and mname != mat_filter:
                continue
            if not pred(cen):
                continue
            if abs(fn[axis]) < thresh or abs(fn[axis]) > max_thresh:
                continue
            if fn[axis] * sign > thresh:
                hits += 1
            else:
                wrong += 1
        assert hits > 0 and wrong == 0, f"{ASSET_ID} normal check '{label}' FAILED (hits={hits}, wrong={wrong})"

    # Blender (x, y, z) -> glTF (x, z, -y)
    # Front (-Y Blender) -> +Z glTF; Back (+Y Blender) -> -Z glTF; Up (+Z Blender) -> +Y glTF
    check_dir("plinth_bot", "Stone", lambda c: c[1] < -1.19, axis=1, sign=-1.0)
    check_dir("front_plaster", "Plaster", lambda c: 1.0 < c[1] < 5.4 and abs(c[2] - 2.90) < 0.015, axis=2, sign=1.0)
    check_dir("back_plaster", "Plaster", lambda c: 1.0 < c[1] < 5.4 and abs(c[2] + 2.90) < 0.015, axis=2, sign=-1.0)
    check_dir("left_plaster", "Plaster", lambda c: 1.0 < c[1] < 5.4 and abs(c[0] + 3.80) < 0.015, axis=0, sign=-1.0)
    check_dir("right_plaster", "Plaster", lambda c: 1.0 < c[1] < 5.4 and abs(c[0] - 3.80) < 0.015, axis=0, sign=1.0)
    check_dir("roof_slopes_up", "Roof", lambda c: c[1] > 5.2 and abs(c[0]) < 4.35, axis=1, sign=1.0, thresh=0.70, max_thresh=0.88)
    check_dir("porch_deck_top", "Wood", lambda c: abs(c[1] - 0.72) < 0.005 and -2.2 < c[0] < -1.1 and 3.1 < c[2] < 4.4, axis=1, sign=1.0)
    check_dir("porch_deck_bot", "Wood", lambda c: abs(c[1] - 0.56) < 0.015 and -3.7 < c[0] < -1.0 and 3.1 < c[2] < 4.4, axis=1, sign=-1.0)

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    mins_r = [round(v, 3) for v in mins]
    return dict(
        id=ASSET_ID,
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
# Cycles studio preview (Front-Right 3/4 + Back-Left 3/4 with Z = 0 datum)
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


def render_preview(house: bpy.types.Object) -> str:
    """Clean Cycles studio render showing Front-Right 3/4 (left) and Back-Left 3/4
    (right) with a translucent Z = 0 ground plane and white datum line so the
    -1.20 m buried stone foundation, porch piers, and step footings stay visible."""
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    placements = [
        (house, -6.8, -32.0, "front34"),
        (house, 6.8, 146.0, "back34"),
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

    # Translucent rural dry-meadow ground plane at Z = 0.0 m
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (30.0, 15.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("MeadowDatum", (0.38, 0.42, 0.24, 1.0), alpha=0.44))
    created.append(gplane)

    # Crisp white Z = 0 datum reference line along front edge
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -7.45, 0.0))
    dline = bpy.context.active_object
    dline.scale = (30.0, 0.06, 0.06)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.94, 0.96, 1.0, 1.0), alpha=0.95))
    created.append(dline)

    bpy.context.view_layer.update()

    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for dup in created[:2]:
        for vert in dup.data.vertices:
            w = dup.matrix_world @ vert.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    centre = (mn + mx) * 0.5
    span = mx - mn

    scene = bpy.context.scene
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 920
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
        bg.inputs[0].default_value = (0.50, 0.62, 0.72, 1.0)
        bg.inputs[1].default_value = 0.85

    # Warm late-afternoon rural sun from front-left-above
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.7
    sun.data.color = (1.0, 0.95, 0.86)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-30))

    # Cool sky fill from front-right so porch shadows & boarded recesses read cleanly
    bpy.ops.object.light_add(type="AREA", location=(10.0, -24.0, 9.5))
    fill = bpy.context.active_object
    fill.data.energy = 850.0
    fill.data.size = 20.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(70), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.08
    height = span.z * 1.24
    visible_h = width * scene.render.resolution_y / scene.render.resolution_x
    if visible_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 160.0
    _aim_camera(cam, centre + Vector((0.0, -(span.y * 0.5 + 34.0), span.z * 0.58)), centre + Vector((0.0, 0.0, 0.25)))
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
    return out_path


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
        "Wood": make_material("Wood", tex_paths["wood"]),
        "Roof": make_material("Roof", tex_paths["roof"]),
    }

    house = build_abandoned_house(mats)
    gltf_path = export_gltf(house)
    info = verify_gltf(gltf_path)
    print(
        f"VERIFIED {ASSET_ID}: tris={info['triangles']} mats={info['material_count']} "
        f"above_ground_m={info['above_ground_m']} aabb_min={info['aabb_min_m']} "
        f"aabb_size={info['aabb_size_m']} footprint_r={info['footprint_radius_m']} "
        f"c0=[{info['c0_min']}, {info['c0_max']}]"
    )
    print("SURFACES:", json.dumps(info["surfaces"]))
    preview_path = render_preview(house)
    print(f"PREVIEW: {preview_path}")
    print("PP_ABANDONED_HOUSE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
