# SPDX-License-Identifier: CC0-1.0
"""Abandoned weathered wooden homestead cabin for Penguin Pass (`pp_abandoned_wooden_house`).

Stage 1 Draft — Lonely Road abandoned building:
Lower, wider 1.5-story all-wood rural homestead cabin (~7.8 m wide x 5.4 m deep
core, gable ridge rising to Z ~ 6.1 m), with a half-collapsed side woodshed
lean-to on -X (X = -5.5..-3.9) and a crooked timber front stoop (Y = -3.9..-2.7).

Core abandonment features:
1. Solid weathered dry-stacked fieldstone foundation extending down to
   Blender Z = -1.20 m (glTF Y = -1.20 m) beneath the cabin, stoop, and woodshed.
2. Sun-bleached silvered-cedar & weathered raw-umber horizontal clapboard wood
   walls (`abandoned_wooden_wood.png`), clearly reading as old weathered timber.
3. Noticeably sagging gable roofline (-0.25 m center dip) with an organic jagged
   broken roof hole on the front-right slope and a second smaller breach on the
   back slope, exposing dark rafters, purlins, and a solid shadowed interior loft
   backing (zero culled sky voids).
4. Crooked rusted stovepipe chimney tilting ~9 deg out of the roof slope with a
   crooked conical rain cap.
5. Half-open wooden front door (~40 deg ajar) into a dark shadowed interior hall,
   crooked broken shutters on dark dusty unlit windows (#36404D) with one shutter
   detached and leaning against the front stone plinth, broken porch stoop step,
   and a half-collapsed side woodshed with drooping rafters and stacked firewood.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_abandoned_wooden_house.py"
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

ASSET_ID = "pp_abandoned_wooden_house"

# Material slot indices
MAT_STONE = 0
MAT_WOOD = 1
MAT_ROOF = 2
MAT_TRIM = 3

# Grounding datum (Blender Z -> glTF Y)
FOOT_Z0 = -1.20

# Core cabin dimensions (front faces Blender -Y -> glTF +Z)
CABIN_HX = 3.90
CABIN_HY = 2.70
Z_SILL = 0.55
Z_EAVE = 3.55
Z_RIDGE_END = 6.10
RIDGE_SAG = 0.25
EAVE_SAG = 0.08

ROOF_OVERHANG_X = 0.36
ROOF_OVERHANG_Y = 0.42

STONE_BLOCK_W = 0.46
STONE_BLOCK_H = 0.27


# ---------------------------------------------------------------------------
# Colour & math utilities (sRGB <-> Linear, matte contract >= 0.55 sRGB AO)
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
    """Painted sRGB vertex colour strictly >= 0.58 so linear COLOR_0 >= 0.29."""
    r = clamp01(v - cool * 0.045 + warm * 0.035)
    g = clamp01(v - cool * 0.015 + warm * 0.012)
    b = clamp01(v + cool * 0.040 - warm * 0.030)
    return (max(0.58, r), max(0.58, g), max(0.58, b), 1.0)


COL_SHADOW_DEEP = ao_col(0.60, cool=0.18)
COL_SHADOW_MID = ao_col(0.70, cool=0.13)
COL_SHADOW_UPPER = ao_col(0.80, cool=0.08)
COL_WALL_BOT = ao_col(0.78, cool=0.10)
COL_WALL_TOP = ao_col(0.99, warm=0.04)
COL_TRIM_BOT = ao_col(0.73, cool=0.10)
COL_TRIM_TOP = ao_col(0.95, warm=0.03)
COL_ROOF_LO = ao_col(0.77, cool=0.10)
COL_ROOF_HI = ao_col(0.99, warm=0.04)
COL_STONE_BOT = ao_col(0.70, cool=0.12)
COL_STONE_TOP = ao_col(0.96, warm=0.03)
COL_GLASS = ao_col(0.96, cool=0.04)
COL_IRON_B = ao_col(0.78, cool=0.08)
COL_IRON_T = ao_col(0.98, warm=0.03)


# ---------------------------------------------------------------------------
# Roof sag geometry helper (continuous across walls, rafters, purlins, roof)
# ---------------------------------------------------------------------------


def roof_sag_factor(x: float) -> float:
    """0 at gable ends (|x| >= CABIN_HX + ROOF_OVERHANG_X), 1 at center x = 0."""
    span = CABIN_HX + ROOF_OVERHANG_X
    t = clamp01(abs(x) / span)
    c = math.cos(t * math.pi * 0.5)
    return c * c


def roof_z(x: float, y: float) -> float:
    """Top outer surface Z of the sagging gable roof at (x, y)."""
    sf = roof_sag_factor(x)
    z_ridge = Z_RIDGE_END - RIDGE_SAG * sf
    z_eave = Z_EAVE - EAVE_SAG * sf
    # Eave datum is at |y| = CABIN_HY; slope continues cleanly across overhang
    slope = (z_ridge - z_eave) / CABIN_HY
    return z_ridge - slope * abs(y)


def woodshed_roof_z(x: float, y: float) -> float:
    """Drooping lean-to roof Z for the half-collapsed -X woodshed (X in -5.65..-3.85)."""
    # Attached along cabin -X wall at X = -3.90 (Z ~ 2.72), sloping out to X = -5.55
    t_out = clamp01((-3.90 - x) / 1.65)
    # Back-outer corner (+Y, -X) has partially collapsed/drooped by ~0.58 m
    t_back = clamp01((y + 2.15) / 4.50)
    droop = (0.58 * (t_back ** 1.75) + 0.14 * math.sin(t_back * math.pi)) * (t_out ** 1.2)
    z_wall = 2.72 - 0.10 * (t_back ** 1.5)
    return z_wall - 0.72 * t_out - droop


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
    """Generate four 512x512 matte painterly textures (`abandoned_wooden_*.png`)."""

    # 1) abandoned_wooden_stone.png — Dry-stacked weathered rural fieldstone
    base_stone = hex_srgb(0x8A8378)
    row_cuts = (
        (0.00, 0.22, 0.49, 0.76, 1.00),
        (0.00, 0.17, 0.44, 0.69, 1.00),
        (0.00, 0.27, 0.55, 0.81, 1.00),
        (0.00, 0.15, 0.40, 0.67, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        wob_v = (_fbm(u, v, 4, 4, 2, 2.3) - 0.5) * 0.026
        wob_u = (_fbm(u, v, 4, 4, 2, 6.7) - 0.5) * 0.022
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

        h_blk = _hash2(col, row, 3.1)
        h_warm = _hash2(col + 13, row + 7, 5.7)
        h_moss = _hash2(col + 29, row + 11, 8.9)

        tone = 0.82 + 0.30 * h_blk
        warm = (h_warm - 0.5) * 0.065
        n_broad = _fbm(u, v, 5, 5, 3, 12.4)
        n_fine = _fbm(u, v, 11, 11, 2, 24.8)
        grain = 0.89 + 0.15 * n_broad + 0.04 * (n_fine - 0.5)

        bevel = (
            1.0
            + 0.075 * clamp01((v_loc - 0.78) / 0.15)
            - 0.080 * clamp01((0.18 - v_loc) / 0.13)
        )

        edge_v = min(v_loc, 1.0 - v_loc)
        edge_u = min(uu - u0, u1 - uu) * rows
        mortar_w = 0.065
        m_fac = min(clamp01(edge_v / mortar_w), clamp01(edge_u / mortar_w))
        m_smooth = m_fac * m_fac * (3.0 - 2.0 * m_fac)

        sr = (base_stone[0] + warm) * tone * grain * bevel
        sg = (base_stone[1] + warm * 0.55) * tone * grain * bevel
        sb = (base_stone[2] - warm * 0.35) * tone * grain * bevel

        # Subtle muted olive-ochre moss/lichen on weathered fieldstones
        if h_moss > 0.68 and n_broad > 0.52:
            lm = clamp01((n_broad - 0.52) * 1.4) * 0.28
            sr = sr * (1.0 - lm) + 0.45 * lm
            sg = sg * (1.0 - lm) + 0.49 * lm
            sb = sb * (1.0 - lm) + 0.36 * lm

        # Deep dry-stack shadow crevice (strictly >= 0.22 luma)
        mr, mg, mb = 0.34, 0.32, 0.29
        r = mr + (sr - mr) * m_smooth
        g = mg + (sg - mg) * m_smooth
        b = mb + (sb - mb) * m_smooth

        lum = srgb_lum((r, g, b))
        if lum < 0.21:
            boost = 0.21 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (r, g, b)

    # 2) abandoned_wooden_wood.png — Sun-bleached silvered-cedar & weathered raw-umber
    #    horizontal clapboard siding (bands along V, grain along U)
    col_silver = hex_srgb(0x9A958B)   # sun-bleached silvered driftwood
    col_umber = hex_srgb(0x7B6855)    # weathered raw-umber cedar
    col_taupe = hex_srgb(0x8C8274)    # dry grey-taupe board

    def wood_px(u: float, v: float) -> tuple[float, float, float]:
        boards = 6
        # Slight organic hand-sawn horizontal warp
        v_warp = (v + (_fbm(u, v, 3, 6, 2, 5.2) - 0.5) * 0.009) % 1.0
        b_idx = int(v_warp * boards) % boards
        v_loc = (v_warp * boards) % 1.0

        # Butt-joint stagger along U so long walls read like real clapboard planks
        butt_u = (0.19 + 0.37 * b_idx) % 1.0
        du_butt = abs(((u - butt_u + 0.5) % 1.0) - 0.5)
        seg = 0 if u < butt_u else 1

        h1 = _hash2(b_idx, seg + 3, 4.3)
        h2 = _hash2(b_idx + 17, seg + 9, 9.1)

        # Blend silvered-cedar, grey-taupe, and raw-umber across individual boards
        if h2 < 0.40:
            t = h2 / 0.40
            br = col_umber[0] * (1.0 - t) + col_taupe[0] * t
            bg = col_umber[1] * (1.0 - t) + col_taupe[1] * t
            bb = col_umber[2] * (1.0 - t) + col_taupe[2] * t
        else:
            t = (h2 - 0.40) / 0.60
            br = col_taupe[0] * (1.0 - t) + col_silver[0] * t
            bg = col_taupe[1] * (1.0 - t) + col_silver[1] * t
            bb = col_taupe[2] * (1.0 - t) + col_silver[2] * t

        # Horizontal wood grain streaks (fibres along U)
        u_shift = (u + h1 * 0.63) % 1.0
        fib_broad = _fbm(u_shift, v, 3, 18, 3, 14.7 + b_idx * 1.9)
        fib_fine = _fbm(u_shift, v, 6, 36, 2, 27.3)
        grain = 0.86 + 0.20 * fib_broad + 0.06 * (fib_fine - 0.5)

        # Clapboard overlap bevel: darker shadow tucked right under bottom lip of upper board,
        # sun-bleached slightly brighter highlight on the lower exposed face of each board
        lip_shadow = 0.64 + 0.36 * clamp01(v_loc / 0.14)
        top_shade = 1.0 - 0.11 * clamp01((v_loc - 0.84) / 0.16)
        butt_seam = 0.78 + 0.22 * clamp01(du_butt / 0.012)

        # Subtle weather-stain blotches (rain streaks / raw umber age patches)
        blotch = _fbm(u, v, 4, 4, 3, 41.2)
        age = 0.90 + 0.18 * blotch

        tone = (0.88 + 0.18 * h1) * grain * lip_shadow * top_shade * butt_seam * age
        r, g, b = br * tone, bg * tone, bb * tone

        lum = srgb_lum((r, g, b))
        if lum < 0.21:
            boost = 0.21 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        elif lum > 0.80:
            shrink = 0.80 / lum
            r, g, b = r * shrink, g * shrink, b * shrink
        return (r, g, b)

    # 3) abandoned_wooden_roof.png — Weathered mossy split cedar wood shakes
    shake_dark = hex_srgb(0x5C5349)
    shake_mid = hex_srgb(0x74695C)
    shake_silv = hex_srgb(0x888176)

    def roof_px(u: float, v: float) -> tuple[float, float, float]:
        courses = 6
        v_w = (v + (_fbm(u, v, 4, 6, 2, 8.3) - 0.5) * 0.014) % 1.0
        row = int(v_w * courses) % courses
        v_loc = (v_w * courses) % 1.0

        cols = 7
        u_off = (u + (row % 2) * 0.5 / cols + _hash2(row, 2, 1.7) * 0.12) % 1.0
        col = int(u_off * cols) % cols
        u_loc = (u_off * cols) % 1.0

        h1 = _hash2(col, row, 6.1)
        h2 = _hash2(col + 19, row + 5, 11.3)
        h_moss = _hash2(col + 31, row + 17, 15.9)

        if h2 < 0.45:
            t = h2 / 0.45
            br = shake_dark[0] * (1.0 - t) + shake_mid[0] * t
            bg = shake_dark[1] * (1.0 - t) + shake_mid[1] * t
            bb = shake_dark[2] * (1.0 - t) + shake_mid[2] * t
        else:
            t = (h2 - 0.45) / 0.55
            br = shake_mid[0] * (1.0 - t) + shake_silv[0] * t
            bg = shake_mid[1] * (1.0 - t) + shake_silv[1] * t
            bb = shake_mid[2] * (1.0 - t) + shake_silv[2] * t

        # Vertical split-cedar shake grain (along V, downslope)
        grain = 0.85 + 0.24 * _fbm(u, v, 24, 4, 3, 19.4)
        edge_u = min(u_loc, 1.0 - u_loc)
        seam_u = 0.68 + 0.32 * clamp01(edge_u / 0.08)
        # Course shadow right under overlap edge
        seam_v = 0.62 + 0.38 * clamp01(v_loc / 0.16)

        scale = (0.86 + 0.24 * h1) * grain * seam_u * seam_v
        r, g, b = br * scale, bg * scale, bb * scale

        # Muted olive-sage moss streaks along weathered cedar shakes
        moss_n = _fbm(u, v, 5, 5, 3, 33.1)
        if h_moss > 0.56 and moss_n > 0.49:
            mf = clamp01((moss_n - 0.49) * 1.65) * 0.36
            r = r * (1.0 - mf) + 0.36 * mf
            g = g * (1.0 - mf) + 0.43 * mf
            b = b * (1.0 - mf) + 0.30 * mf

        lum = srgb_lum((r, g, b))
        if lum < 0.20:
            boost = 0.20 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (r, g, b)

    # 4) abandoned_wooden_trim.png — 3-band horizontal atlas (seamless in U):
    #    v in [0.00, 0.52]: Weathered dark raw-umber timber (trim, shutters, door, rafters)
    #    v in [0.52, 0.76]: Dusty unlit slate window glass (#36404D)
    #    v in [0.76, 1.00]: Rusted weathered stovepipe iron & soot
    trim_umber = hex_srgb(0x695543)
    trim_grey = hex_srgb(0x786B5D)
    glass_base = hex_srgb(0x36404D)
    iron_base = hex_srgb(0x5B4A41)
    rust_col = hex_srgb(0x885237)

    def trim_px(u: float, v: float) -> tuple[float, float, float]:
        if v < 0.52:
            # Dark raw-umber weathered timber planks
            vn = v / 0.52
            planks = 4
            p_idx = int(u * planks) % planks
            u_loc = (u * planks) % 1.0
            h1 = _hash2(p_idx, 5, 7.2)
            t = 0.25 + 0.50 * _hash2(p_idx + 11, 2, 3.8)
            br = trim_umber[0] * (1.0 - t) + trim_grey[0] * t
            bg = trim_umber[1] * (1.0 - t) + trim_grey[1] * t
            bb = trim_umber[2] * (1.0 - t) + trim_grey[2] * t
            fib = 0.86 + 0.22 * _fbm(u, vn, 16, 3, 3, 21.5)
            seam = 0.76 + 0.24 * clamp01(min(u_loc, 1.0 - u_loc) / 0.06)
            sc = (0.86 + 0.22 * h1) * fib * seam
            r, g, b = br * sc, bg * sc, bb * sc
        elif v < 0.76:
            # Dark dusty unlit window glass (#36404D) with subtle diagonal grime & dust
            vn = (v - 0.52) / 0.24
            dust = _fbm(u, vn, 4, 4, 3, 52.3)
            streak = 0.5 + 0.5 * math.sin((u * 2.0 + vn * 1.4) * 2.0 * math.pi)
            d_fac = 0.08 * dust + 0.04 * streak
            r = glass_base[0] * (0.94 + 0.16 * dust) + d_fac * 0.48
            g = glass_base[1] * (0.94 + 0.16 * dust) + d_fac * 0.48
            b = glass_base[2] * (0.94 + 0.16 * dust) + d_fac * 0.45
        else:
            # Rusted weathered stovepipe iron
            vn = (v - 0.76) / 0.24
            n1 = _fbm(u, vn, 6, 4, 3, 67.1)
            n2 = _fbm(u, vn, 12, 8, 2, 79.4)
            rust = clamp01((n1 - 0.36) * 1.75)
            r = iron_base[0] * (1.0 - rust) + rust_col[0] * rust
            g = iron_base[1] * (1.0 - rust) + rust_col[1] * rust
            b = iron_base[2] * (1.0 - rust) + rust_col[2] * rust
            sc = 0.86 + 0.22 * n2
            r, g, b = r * sc, g * sc, b * sc

        lum = srgb_lum((r, g, b))
        if lum < 0.20:
            boost = 0.20 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (r, g, b)

    return {
        "stone": _paint_png("abandoned_wooden_stone.png", 512, stone_px),
        "wood": _paint_png("abandoned_wooden_wood.png", 512, wood_px),
        "roof": _paint_png("abandoned_wooden_roof.png", 512, roof_px),
        "trim": _paint_png("abandoned_wooden_trim.png", 512, trim_px),
    }


# ---------------------------------------------------------------------------
# BMesh primitive helpers (outward normals, clean UVs, vertex AO)
# ---------------------------------------------------------------------------


def _face_normal(pts: list[Vector]) -> Vector:
    if len(pts) < 3:
        return Vector((0.0, 0.0, 1.0))
    n = Vector((0.0, 0.0, 0.0))
    for i in range(len(pts)):
        p0 = pts[i]
        p1 = pts[(i + 1) % len(pts)]
        n.x += (p0.y - p1.y) * (p0.z + p1.z)
        n.y += (p0.z - p1.z) * (p0.x + p1.x)
        n.z += (p0.x - p1.x) * (p0.y + p1.y)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _stone_uv(p: Vector, n: Vector) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x / (STONE_BLOCK_W * 4.0), p.y / (STONE_BLOCK_W * 4.0))
    if ay >= ax:
        return (p.x / (STONE_BLOCK_W * 4.0), p.z / (STONE_BLOCK_H * 4.0))
    return (p.y / (STONE_BLOCK_W * 4.0), p.z / (STONE_BLOCK_H * 4.0))


def _clapboard_uv(p: Vector, n: Vector, mode: str = "horiz") -> tuple[float, float]:
    """Horizontal clapboard siding: U runs horizontally along wall, V runs vertically."""
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mode == "horiz":
        if az >= ax and az >= ay:
            return (p.x / 2.20, p.y / 1.25)
        horiz = p.x if ay >= ax else p.y
        return (horiz / 2.20, p.z / 1.25)
    # Decking / planks along X or Y
    if mode == "deck_x":
        return (p.x / 2.0, p.y / 1.15)
    return (p.y / 2.0, p.x / 1.15)


def _roof_uv(p: Vector, n: Vector) -> tuple[float, float]:
    # Cedar shakes: courses stack along Y (downslope), shake widths along X
    return (p.x / 2.10, p.y / 1.85)


def _trim_uv(p: Vector, n: Vector, band: str = "wood") -> tuple[float, float]:
    """Map into one of the three horizontal bands of `abandoned_wooden_trim.png`."""
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if band == "glass":
        horiz = p.x if ay >= ax else p.y
        u = horiz * 0.65
        v = 0.56 + 0.16 * _fract(p.z * 0.45)
        return (u, v)
    if band == "iron":
        u = (p.x + p.y) * 0.95
        v = 0.80 + 0.16 * _fract(p.z * 0.55)
        return (u, v)
    # Default weathered dark timber band: v in [0.04, 0.48]
    if az >= ax and az >= ay:
        u = p.x / 1.25
        v = 0.04 + 0.44 * _fract(p.y / 1.60)
    elif ay >= ax:
        u = p.x / 1.15
        v = 0.04 + 0.44 * _fract(p.z / 1.80)
    else:
        u = p.y / 1.15
        v = 0.04 + 0.44 * _fract(p.z / 1.80)
    return (u, v)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    corners,
    expected_normal,
    material: int,
    colors=None,
    uv_mode: str = "horiz",
    explicit_uvs=None,
    smooth: bool = False,
) -> None:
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
    face.smooth = smooth
    n = _face_normal(pts)

    for idx, (loop, p) in enumerate(zip(face.loops, pts)):
        if uvs is not None:
            loop[uv_layer].uv = uvs[idx]
        elif material == MAT_STONE:
            loop[uv_layer].uv = _stone_uv(p, n)
        elif material == MAT_ROOF:
            loop[uv_layer].uv = _roof_uv(p, n)
        elif material == MAT_TRIM:
            loop[uv_layer].uv = _trim_uv(p, n, uv_mode)
        else:
            loop[uv_layer].uv = _clapboard_uv(p, n, uv_mode)
        loop[col_layer] = cols[idx]


def add_box(
    bm, uv, col,
    x0: float, x1: float,
    y0: float, y1: float,
    z0: float, z1: float,
    material: int,
    col_bot=COL_TRIM_BOT,
    col_top=COL_TRIM_TOP,
    uv_mode: str = "wood",
    skip_faces: tuple[str, ...] = (),
) -> None:
    if x1 - x0 <= 1e-5 or y1 - y0 <= 1e-5 or z1 - z0 <= 1e-5:
        return
    c000 = Vector((x0, y0, z0))
    c100 = Vector((x1, y0, z0))
    c110 = Vector((x1, y1, z0))
    c010 = Vector((x0, y1, z0))
    c001 = Vector((x0, y0, z1))
    c101 = Vector((x1, y0, z1))
    c111 = Vector((x1, y1, z1))
    c011 = Vector((x0, y1, z1))

    faces = (
        ("-y", (c000, c100, c101, c001), Vector((0, -1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+x", (c100, c110, c111, c101), Vector((1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+y", (c110, c010, c011, c111), Vector((0, 1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("-x", (c010, c000, c001, c011), Vector((-1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+z", (c001, c101, c111, c011), Vector((0, 0, 1)), [col_top] * 4),
        ("-z", (c000, c010, c110, c100), Vector((0, 0, -1)), [col_bot] * 4),
    )
    for tag, pts, n, cols in faces:
        if tag in skip_faces:
            continue
        add_face(bm, uv, col, pts, n, material, cols, uv_mode=uv_mode)


def add_transformed_box(
    bm, uv, col,
    hx: float, hy: float, hz: float,
    xform: Matrix,
    material: int,
    col_bot=COL_TRIM_BOT,
    col_top=COL_TRIM_TOP,
    uv_mode: str = "wood",
) -> None:
    local = [
        Vector((-hx, -hy, -hz)),
        Vector((+hx, -hy, -hz)),
        Vector((+hx, +hy, -hz)),
        Vector((-hx, +hy, -hz)),
        Vector((-hx, -hy, +hz)),
        Vector((+hx, -hy, +hz)),
        Vector((+hx, +hy, +hz)),
        Vector((-hx, +hy, +hz)),
    ]
    pts = [xform @ p for p in local]
    rot = xform.to_3x3()
    quads = (
        ((0, 1, 5, 4), rot @ Vector((0, -1, 0)), [col_bot, col_bot, col_top, col_top]),
        ((1, 2, 6, 5), rot @ Vector((1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ((2, 3, 7, 6), rot @ Vector((0, 1, 0)), [col_bot, col_bot, col_top, col_top]),
        ((3, 0, 4, 7), rot @ Vector((-1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ((4, 5, 6, 7), rot @ Vector((0, 0, 1)), [col_top] * 4),
        ((0, 3, 2, 1), rot @ Vector((0, 0, -1)), [col_bot] * 4),
    )
    for idxs, n, cols in quads:
        add_face(bm, uv, col, [pts[i] for i in idxs], n, material, cols, uv_mode=uv_mode)


def add_frustum(
    bm, uv, col,
    cx: float, cy: float,
    z0: float, z1: float,
    hx0: float, hy0: float,
    hx1: float, hy1: float,
    material: int,
    col_bot=COL_STONE_BOT,
    col_top=COL_STONE_TOP,
    cap_bottom: bool = True,
    cap_top: bool = True,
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
        n = _face_normal(list(quad))
        if n.dot(out_hint) < 0.0:
            n = -n
        add_face(bm, uv, col, quad, n, material, [col_bot, col_bot, col_top, col_top])
    if cap_top:
        add_face(bm, uv, col, (t[0], t[1], t[2], t[3]), Vector((0, 0, 1)), material, [col_top] * 4)
    if cap_bottom:
        add_face(bm, uv, col, (b[0], b[3], b[2], b[1]), Vector((0, 0, -1)), material, [col_bot] * 4)


def add_beam(
    bm, uv, col,
    p0: Vector, p1: Vector,
    width: float, depth: float,
    material: int = MAT_TRIM,
    col0=COL_TRIM_BOT, col1=COL_TRIM_TOP,
    uv_mode: str = "wood",
    cap_ends: bool = True,
) -> None:
    """Arbitrary 3D timber beam between p0 and p1."""
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    d = axis / length
    ref = Vector((0.0, 0.0, 1.0)) if abs(d.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u_vec = d.cross(ref).normalized() * (width * 0.5)
    v_vec = d.cross(u_vec).normalized() * (depth * 0.5)

    b = [p0 - u_vec - v_vec, p0 + u_vec - v_vec, p0 + u_vec + v_vec, p0 - u_vec + v_vec]
    t = [p1 - u_vec - v_vec, p1 + u_vec - v_vec, p1 + u_vec + v_vec, p1 - u_vec + v_vec]
    centre = (p0 + p1) * 0.5

    for i in range(4):
        j = (i + 1) % 4
        q = (b[i], b[j], t[j], t[i])
        mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
        add_face(bm, uv, col, q, mid - centre, material, [col0, col0, col1, col1], uv_mode=uv_mode)
    if cap_ends:
        add_face(bm, uv, col, (b[0], b[3], b[2], b[1]), -d, material, [col0] * 4, uv_mode=uv_mode)
        add_face(bm, uv, col, (t[0], t[1], t[2], t[3]), d, material, [col1] * 4, uv_mode=uv_mode)


def add_cylinder(
    bm, uv, col,
    p0: Vector, p1: Vector,
    r0: float, r1: float,
    segs: int,
    material: int,
    col0, col1,
    uv_mode: str = "iron",
    cap_bottom: bool = True,
    cap_top: bool = True,
) -> None:
    """Smooth-shaded tapered cylinder/cone between p0 and p1."""
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    d = axis / length
    ref = Vector((0.0, 0.0, 1.0)) if abs(d.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u_vec = d.cross(ref).normalized()
    v_vec = d.cross(u_vec).normalized()

    ring0 = []
    ring1 = []
    for i in range(segs):
        ang = 2.0 * math.pi * i / segs
        dir_r = u_vec * math.cos(ang) + v_vec * math.sin(ang)
        ring0.append(p0 + dir_r * r0)
        ring1.append(p1 + dir_r * r1)

    for i in range(segs):
        j = (i + 1) % segs
        ang_mid = 2.0 * math.pi * (i + 0.5) / segs
        n_out = u_vec * math.cos(ang_mid) + v_vec * math.sin(ang_mid)
        if r1 > 1e-5:
            add_face(
                bm, uv, col,
                (ring0[i], ring0[j], ring1[j], ring1[i]),
                n_out, material, [col0, col0, col1, col1],
                uv_mode=uv_mode, smooth=True,
            )
        else:
            add_face(
                bm, uv, col,
                (ring0[i], ring0[j], p1),
                n_out + d * 0.4, material, [col0, col0, col1],
                uv_mode=uv_mode, smooth=True,
            )
    if cap_bottom and r0 > 1e-5:
        add_face(bm, uv, col, list(reversed(ring0)), -d, material, [col0] * segs, uv_mode=uv_mode)
    if cap_top and r1 > 1e-5:
        add_face(bm, uv, col, ring1, d, material, [col1] * segs, uv_mode=uv_mode)


# ---------------------------------------------------------------------------
# Architectural Sub-Assemblies
# ---------------------------------------------------------------------------


def add_window_assembly(
    bm, uv, col,
    wall: str,        # "-y", "+y", "-x", "+x"
    u_center: float,  # X on ±Y walls, Y on ±X walls
    z0: float, z1: float,
    width: float,
    left_shutter: tuple[str, float] = ("intact", 0.0),   # ("intact"|"crooked"|"missing", tilt_deg)
    right_shutter: tuple[str, float] = ("intact", 0.0),
    boarded: bool = False,
) -> None:
    """Recessed dark dusty unlit window (#36404D) with timber frame, muntins, and shutters."""
    hw = width * 0.5
    h = z1 - z0
    recess = 0.14
    frame_t = 0.075

    def to_world(u: float, depth_in: float, z: float) -> Vector:
        # depth_in > 0 moves inward into the cabin; depth_in < 0 projects outward
        if wall == "-y":
            return Vector((u, -CABIN_HY + depth_in, z))
        if wall == "+y":
            return Vector((u, +CABIN_HY - depth_in, z))
        if wall == "-x":
            return Vector((-CABIN_HX + depth_in, u, z))
        return Vector((+CABIN_HX - depth_in, u, z))

    out_n = {
        "-y": Vector((0, -1, 0)),
        "+y": Vector((0, 1, 0)),
        "-x": Vector((-1, 0, 0)),
        "+x": Vector((1, 0, 0)),
    }[wall]

    # 1) Recessed dark dusty unlit glass plane (#36404D via trim atlas glass band)
    g00 = to_world(u_center - hw + 0.04, recess, z0 + 0.04)
    g10 = to_world(u_center + hw - 0.04, recess, z0 + 0.04)
    g11 = to_world(u_center + hw - 0.04, recess, z1 - 0.04)
    g01 = to_world(u_center - hw + 0.04, recess, z1 - 0.04)
    add_face(
        bm, uv, col, (g00, g10, g11, g01), out_n, MAT_TRIM,
        colors=[COL_GLASS] * 4,
        explicit_uvs=[(0.05, 0.56), (0.95, 0.56), (0.95, 0.72), (0.05, 0.72)],
    )

    # 2) Outer timber frame (sill, header, left & right jambs) + cross muntins
    def frame_bar(u0, u1, d0, d1, zb, zt):
        pts = [
            to_world(u0, d0, zb), to_world(u1, d0, zb),
            to_world(u1, d1, zb), to_world(u0, d1, zb),
            to_world(u0, d0, zt), to_world(u1, d0, zt),
            to_world(u1, d1, zt), to_world(u0, d1, zt),
        ]
        # Build 6 faces cleanly from world corners
        cen = sum(pts, Vector((0, 0, 0))) / 8.0
        quads = (
            (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6),
            (3, 0, 4, 7), (4, 5, 6, 7), (0, 3, 2, 1),
        )
        for q in quads:
            qp = [pts[i] for i in q]
            mid = sum(qp, Vector((0, 0, 0))) * 0.25
            add_face(bm, uv, col, qp, mid - cen, MAT_TRIM, [COL_TRIM_BOT, COL_TRIM_BOT, COL_TRIM_TOP, COL_TRIM_TOP], uv_mode="wood")

    # Stepped projecting weathered window sill (chamfered lower apron) & 2-tier drip-cap crown
    frame_bar(u_center - hw - 0.12, u_center + hw + 0.12, -0.10, recess + 0.02, z0 - 0.045, z0 + 0.05)
    frame_bar(u_center - hw - 0.09, u_center + hw + 0.09, -0.065, recess + 0.02, z0 - 0.095, z0 - 0.04)
    frame_bar(u_center - hw - 0.10, u_center + hw + 0.10, -0.075, recess + 0.02, z1 - 0.04, z1 + 0.06)
    frame_bar(u_center - hw - 0.14, u_center + hw + 0.14, -0.125, -0.01, z1 + 0.055, z1 + 0.11)
    # Left & right vertical jamb casings
    frame_bar(u_center - hw - 0.07, u_center - hw + 0.05, -0.05, recess + 0.02, z0 + 0.04, z1 - 0.03)
    frame_bar(u_center + hw - 0.05, u_center + hw + 0.07, -0.05, recess + 0.02, z0 + 0.04, z1 - 0.03)
    # Cross muntin bars in front of dusty glass
    frame_bar(u_center - 0.024, u_center + 0.024, recess - 0.045, recess + 0.01, z0 + 0.05, z1 - 0.04)
    frame_bar(u_center - hw + 0.05, u_center + hw - 0.05, recess - 0.045, recess + 0.01, z0 + h * 0.50 - 0.024, z0 + h * 0.50 + 0.024)

    # 3) Optional rough nailed board across window + 3D rusted iron nail heads
    if boarded:
        p0 = to_world(u_center - hw - 0.14, -0.08, z0 + h * 0.24)
        p1 = to_world(u_center + hw + 0.14, -0.08, z0 + h * 0.72)
        add_beam(bm, uv, col, p0, p1, width=0.038, depth=0.14, material=MAT_WOOD, col0=COL_WALL_BOT, col1=COL_WALL_TOP)
        for frac in (0.10, 0.90):
            for n_dz in (-0.032, +0.032):
                pn = p0.lerp(p1, frac) + out_n * 0.022 + Vector((0.0, 0.0, n_dz))
                add_box(bm, uv, col, pn.x - 0.014, pn.x + 0.014, pn.y - 0.014, pn.y + 0.014, pn.z - 0.014, pn.z + 0.014, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron")

    # 4) Broken/crooked wooden shutters beside the window + 3D rusted iron hinge straps
    sh_w = width * 0.44
    sh_h = h - 0.04
    for side, spec in ((-1.0, left_shutter), (+1.0, right_shutter)):
        mode, tilt_deg = spec
        if mode == "missing":
            continue
        u_hinge = u_center + side * (hw + 0.07)
        piv = to_world(u_hinge, -0.075, z1 - 0.12)

        if wall in ("-y", "+y"):
            sign_w = 1.0 if wall == "-y" else -1.0
            rot_plane = Matrix.Rotation(math.radians(tilt_deg * sign_w), 4, "Y")
            swing_deg = (12.0 if mode == "crooked" else 3.5) * side * sign_w
            rot_swing = Matrix.Rotation(math.radians(swing_deg), 4, "Z")
            m_sh = (
                Matrix.Translation(piv)
                @ rot_swing
                @ rot_plane
                @ Matrix.Translation((side * sh_w * 0.52, 0.0, -(sh_h * 0.5 - 0.10)))
            )
            add_transformed_box(bm, uv, col, sh_w * 0.5, 0.022, sh_h * 0.5, m_sh, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP, "wood")
            for rz in (-sh_h * 0.30, sh_h * 0.30):
                m_r = m_sh @ Matrix.Translation((0.0, -0.020 * sign_w, rz))
                add_transformed_box(bm, uv, col, sh_w * 0.46, 0.014, 0.045, m_r, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP, "wood")
                # Rusted iron shutter hinge strap (top always attached; bottom bent if crooked)
                if rz > 0 or mode != "crooked":
                    m_h = m_sh @ Matrix.Translation((-side * sh_w * 0.32, -0.036 * sign_w, rz))
                    add_transformed_box(bm, uv, col, 0.085, 0.008, 0.020, m_h, MAT_TRIM, COL_IRON_B, COL_IRON_T, "iron")
                else:
                    m_h = m_sh @ Matrix.Translation((-side * sh_w * 0.36, -0.038 * sign_w, rz - 0.02)) @ Matrix.Rotation(math.radians(-26.0 * side), 4, "Y")
                    add_transformed_box(bm, uv, col, 0.080, 0.008, 0.018, m_h, MAT_TRIM, COL_IRON_B, COL_IRON_T, "iron")
        else:
            sign_w = 1.0 if wall == "+x" else -1.0
            rot_plane = Matrix.Rotation(math.radians(tilt_deg * sign_w), 4, "X")
            swing_deg = (10.0 if mode == "crooked" else 3.0) * side * sign_w
            rot_swing = Matrix.Rotation(math.radians(swing_deg), 4, "Z")
            m_sh = (
                Matrix.Translation(piv)
                @ rot_swing
                @ rot_plane
                @ Matrix.Translation((0.0, side * sh_w * 0.52, -(sh_h * 0.5 - 0.10)))
            )
            add_transformed_box(bm, uv, col, 0.022, sh_w * 0.5, sh_h * 0.5, m_sh, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP, "wood")
            for rz in (-sh_h * 0.30, sh_h * 0.30):
                m_r = m_sh @ Matrix.Translation((0.020 * sign_w, 0.0, rz))
                add_transformed_box(bm, uv, col, 0.014, sh_w * 0.46, 0.045, m_r, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP, "wood")
                m_h = m_sh @ Matrix.Translation((0.036 * sign_w, -side * sh_w * 0.32, rz))
                add_transformed_box(bm, uv, col, 0.008, 0.085, 0.020, m_h, MAT_TRIM, COL_IRON_B, COL_IRON_T, "iron")


def add_wall_strip_y(
    bm, uv, col,
    y_out: float, sign_y: float,
    x0: float, x1: float,
    z0: float, z1_fn,
    thick: float = 0.16,
    segs: int = 4,
) -> None:
    """Clapboard wall segment along X on ±Y wall with top following z1_fn(x) (sagging eave)."""
    y_in = y_out - sign_y * thick
    n_out = Vector((0.0, sign_y, 0.0))
    xs = [x0 + (x1 - x0) * i / segs for i in range(segs + 1)]
    for i in range(segs):
        xa, xb = xs[i], xs[i + 1]
        za = z1_fn(xa) if callable(z1_fn) else float(z1_fn)
        zb = z1_fn(xb) if callable(z1_fn) else float(z1_fn)
        p00 = Vector((xa, y_out, z0))
        p10 = Vector((xb, y_out, z0))
        p11 = Vector((xb, y_out, zb))
        p01 = Vector((xa, y_out, za))
        add_face(bm, uv, col, (p00, p10, p11, p01), n_out, MAT_WOOD, [COL_WALL_BOT, COL_WALL_BOT, COL_WALL_TOP, COL_WALL_TOP], uv_mode="horiz")
        # Inner dark face (solid interior backing)
        q00 = Vector((xa, y_in, z0))
        q10 = Vector((xb, y_in, z0))
        q11 = Vector((xb, y_in, zb))
        q01 = Vector((xa, y_in, za))
        add_face(bm, uv, col, (q10, q00, q01, q11), -n_out, MAT_TRIM, [COL_SHADOW_DEEP, COL_SHADOW_DEEP, COL_SHADOW_MID, COL_SHADOW_MID], uv_mode="wood")
    # Cap left & right ends
    za0 = z1_fn(x0) if callable(z1_fn) else float(z1_fn)
    zb1 = z1_fn(x1) if callable(z1_fn) else float(z1_fn)
    add_face(bm, uv, col, (Vector((x0, y_in, z0)), Vector((x0, y_out, z0)), Vector((x0, y_out, za0)), Vector((x0, y_in, za0))), Vector((-1, 0, 0)), MAT_WOOD, [COL_WALL_BOT, COL_WALL_BOT, COL_WALL_TOP, COL_WALL_TOP], uv_mode="horiz")
    add_face(bm, uv, col, (Vector((x1, y_out, z0)), Vector((x1, y_in, z0)), Vector((x1, y_in, zb1)), Vector((x1, y_out, zb1))), Vector((1, 0, 0)), MAT_WOOD, [COL_WALL_BOT, COL_WALL_BOT, COL_WALL_TOP, COL_WALL_TOP], uv_mode="horiz")


def add_gable_wall_x(
    bm, uv, col,
    x_out: float, sign_x: float,
    openings: list[tuple[float, float, float, float]],  # (y0, y1, z0, z1)
    thick: float = 0.16,
) -> None:
    """Full ±X end wall from Z_SILL up to gable peak (following roof_z(x_out, y)) with window cutouts."""
    x_in = x_out - sign_x * thick
    n_out = Vector((sign_x, 0.0, 0.0))

    # Build lower rectangular wall (Z_SILL..Z_EAVE) with cutouts via vertical strips
    y_cuts = sorted({-CABIN_HY, CABIN_HY} | {y for op in openings for y in (op[0], op[1])})
    for yi in range(len(y_cuts) - 1):
        ya, yb = y_cuts[yi], y_cuts[yi + 1]
        if yb - ya < 0.01:
            continue
        ym = 0.5 * (ya + yb)
        z_blocks = [(Z_SILL, Z_EAVE)]
        for oy0, oy1, oz0, oz1 in openings:
            if oy0 < ym < oy1 and oz0 < Z_EAVE:
                next_blocks = []
                for za, zb in z_blocks:
                    if oz0 > za:
                        next_blocks.append((za, min(zb, oz0)))
                    if oz1 < zb:
                        next_blocks.append((max(za, oz1), zb))
                z_blocks = next_blocks
        for za, zb in z_blocks:
            if zb - za < 0.01:
                continue
            p00, p10 = Vector((x_out, ya, za)), Vector((x_out, yb, za))
            p11, p01 = Vector((x_out, yb, zb)), Vector((x_out, ya, zb))
            add_face(bm, uv, col, (p00, p10, p11, p01), n_out, MAT_WOOD, [COL_WALL_BOT, COL_WALL_BOT, COL_WALL_TOP, COL_WALL_TOP], uv_mode="horiz")
            q00, q10 = Vector((x_in, ya, za)), Vector((x_in, yb, za))
            q11, q01 = Vector((x_in, yb, zb)), Vector((x_in, ya, zb))
            add_face(bm, uv, col, (q10, q00, q01, q11), -n_out, MAT_TRIM, [COL_SHADOW_DEEP, COL_SHADOW_DEEP, COL_SHADOW_MID, COL_SHADOW_MID], uv_mode="wood")

    # Gable triangle (Z_EAVE..roof_z(x_out, y)) in 6 Y-strips so attic window fits cleanly
    z_peak = roof_z(x_out, 0.0)
    z_ev = roof_z(x_out, CABIN_HY)
    attic_ops = [op for op in openings if op[3] > Z_EAVE]
    gy_cuts = sorted({-CABIN_HY, 0.0, CABIN_HY} | {y for op in attic_ops for y in (op[0], op[1])})
    for yi in range(len(gy_cuts) - 1):
        ya, yb = gy_cuts[yi], gy_cuts[yi + 1]
        if yb - ya < 0.01:
            continue
        ym = 0.5 * (ya + yb)
        z_top_a = roof_z(x_out, ya)
        z_top_b = roof_z(x_out, yb)
        # Check if an attic window punches through this Y strip
        hit = None
        for op in attic_ops:
            if op[0] < ym < op[1]:
                hit = op
                break
        if hit is None:
            p00, p10 = Vector((x_out, ya, z_ev)), Vector((x_out, yb, z_ev))
            p11, p01 = Vector((x_out, yb, z_top_b)), Vector((x_out, ya, z_top_a))
            add_face(bm, uv, col, (p00, p10, p11, p01), n_out, MAT_WOOD, [COL_WALL_TOP] * 4, uv_mode="horiz")
            q00, q10 = Vector((x_in, ya, z_ev)), Vector((x_in, yb, z_ev))
            q11, q01 = Vector((x_in, yb, z_top_b)), Vector((x_in, ya, z_top_a))
            add_face(bm, uv, col, (q10, q00, q01, q11), -n_out, MAT_TRIM, [COL_SHADOW_MID] * 4, uv_mode="wood")
        else:
            _, _, oz0, oz1 = hit
            # Below attic window
            if oz0 > z_ev:
                add_face(bm, uv, col, (Vector((x_out, ya, z_ev)), Vector((x_out, yb, z_ev)), Vector((x_out, yb, oz0)), Vector((x_out, ya, oz0))), n_out, MAT_WOOD, [COL_WALL_TOP] * 4, uv_mode="horiz")
                add_face(bm, uv, col, (Vector((x_in, yb, z_ev)), Vector((x_in, ya, z_ev)), Vector((x_in, ya, oz0)), Vector((x_in, yb, oz0))), -n_out, MAT_TRIM, [COL_SHADOW_MID] * 4, uv_mode="wood")
            # Above attic window up to gable slope
            if min(z_top_a, z_top_b) > oz1:
                add_face(bm, uv, col, (Vector((x_out, ya, oz1)), Vector((x_out, yb, oz1)), Vector((x_out, yb, z_top_b)), Vector((x_out, ya, z_top_a))), n_out, MAT_WOOD, [COL_WALL_TOP] * 4, uv_mode="horiz")
                add_face(bm, uv, col, (Vector((x_in, yb, oz1)), Vector((x_in, ya, oz1)), Vector((x_in, ya, z_top_a)), Vector((x_in, yb, z_top_b))), -n_out, MAT_TRIM, [COL_SHADOW_MID] * 4, uv_mode="wood")
    _ = z_peak


def add_broken_siding_patch(
    bm, uv, col,
    wall: str,       # "-y", "+y", "+x"
    u0: float, u1: float,
    z0: float, z1: float,
) -> None:
    """Small jagged missing-clapboard wall scar exposing dark interior cavity,
    vertical wall studs, and snapped horizontal plank ends."""
    def to_w(u: float, d_out: float, z: float) -> Vector:
        # d_out > 0 moves slightly proud of wall exterior; d_out < 0 recesses into wall
        if wall == "-y":
            return Vector((u, -CABIN_HY - d_out, z))
        if wall == "+y":
            return Vector((u, +CABIN_HY + d_out, z))
        return Vector((+CABIN_HX + d_out, u, z))

    out_n = {"-y": Vector((0, -1, 0)), "+y": Vector((0, 1, 0)), "+x": Vector((1, 0, 0))}[wall]
    # Dark shadowed recess backing plate mounted just proud of wall face (with raised jagged rim planks around it)
    p00 = to_w(u0, 0.012, z0)
    p10 = to_w(u1, 0.012, z0)
    p11 = to_w(u1, 0.012, z1)
    p01 = to_w(u0, 0.012, z1)
    add_face(bm, uv, col, (p00, p10, p11, p01), out_n, MAT_TRIM, [COL_SHADOW_DEEP] * 4, uv_mode="wood")

    # 2–3 exposed vertical timber wall studs inside the missing siding gap
    span = u1 - u0
    n_studs = 2 if span < 0.72 else 3
    for si in range(n_studs):
        su = u0 + span * ((si + 0.5) / n_studs)
        add_beam(
            bm, uv, col,
            to_w(su, 0.028, z0 + 0.01),
            to_w(su, 0.028, z1 - 0.01),
            width=0.055, depth=0.042,
            material=MAT_TRIM, col0=COL_SHADOW_MID, col1=COL_TRIM_BOT,
        )

    # Irregular snapped horizontal clapboard plank ends jutting in from left & right rims
    n_boards = max(3, int(round((z1 - z0) / 0.16)))
    dz = (z1 - z0) / n_boards
    for bi in range(n_boards):
        zb = z0 + (bi + 0.5) * dz
        h1 = _hash2(bi + 3, int(abs(u0) * 10), 2.9)
        h2 = _hash2(bi + 11, int(abs(u1) * 10), 6.3)
        stub_l = 0.08 + 0.16 * h1
        stub_r = 0.08 + 0.16 * h2
        # Left jagged plank stub
        add_beam(
            bm, uv, col,
            to_w(u0 - 0.08, 0.036, zb),
            to_w(u0 + stub_l, 0.044 + 0.012 * h1, zb + (h1 - 0.5) * 0.025),
            width=0.034, depth=dz * 0.78,
            material=MAT_WOOD, col0=COL_WALL_BOT, col1=COL_WALL_TOP,
        )
        # Right jagged plank stub
        add_beam(
            bm, uv, col,
            to_w(u1 + 0.08, 0.036, zb),
            to_w(u1 - stub_r, 0.044 + 0.012 * h2, zb + (h2 - 0.5) * 0.025),
            width=0.034, depth=dz * 0.78,
            material=MAT_WOOD, col0=COL_WALL_BOT, col1=COL_WALL_TOP,
        )


def add_slipped_shake(
    bm, uv, col,
    x: float, y: float,
    w_x: float, len_y: float,
    yaw_deg: float = 0.0,
    dip_deg: float = 0.0,
    z_off: float = 0.024,
) -> None:
    """Single loose/slipped or overhanging broken cedar roof shake aligned to the sagging roof slope."""
    sign_y = -1.0 if y < 0.0 else 1.0
    zc = roof_z(x, y) + z_off
    z_n = roof_z(x, y + sign_y * 0.20)
    slope_ang = math.atan2(zc - z_off - z_n, 0.20)  # positive downward slope angle
    pitch_x = (-slope_ang if sign_y < 0.0 else slope_ang) + math.radians(dip_deg * sign_y)
    m = (
        Matrix.Translation((x, y, zc))
        @ Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
        @ Matrix.Rotation(pitch_x, 4, "X")
    )
    add_transformed_box(bm, uv, col, w_x * 0.5, len_y * 0.5, 0.018, m, MAT_ROOF, COL_ROOF_LO, COL_ROOF_HI)


def add_wooden_bucket(
    bm, uv, col,
    cx: float, cy: float, z_base: float,
    r_bot: float = 0.16, r_top: float = 0.21, height: float = 0.36,
    tilt_x_deg: float = 0.0, tilt_y_deg: float = 0.0,
    segs: int = 12,
) -> None:
    """Smooth-shaded weathered wooden porch bucket with 2 rusted iron hoops and recessed top."""
    rot = Matrix.Rotation(math.radians(tilt_x_deg), 4, "X") @ Matrix.Rotation(math.radians(tilt_y_deg), 4, "Y")
    base = Vector((cx, cy, z_base))
    top_c = base + (rot @ Vector((0.0, 0.0, height)))
    add_cylinder(bm, uv, col, base, top_c, r_bot, r_top, segs, MAT_WOOD, COL_WALL_BOT, COL_WALL_TOP, uv_mode="horiz", cap_bottom=True, cap_top=False)
    # Recessed dark interior cavity top disc so bucket reads hollow
    inner_c = base + (rot @ Vector((0.0, 0.0, height - 0.06)))
    add_cylinder(bm, uv, col, inner_c - (rot @ Vector((0.0, 0.0, 0.02))), inner_c, r_top * 0.86, r_top * 0.86, segs, MAT_TRIM, COL_SHADOW_DEEP, COL_SHADOW_MID, uv_mode="wood", cap_bottom=False, cap_top=True)
    # 2 rusted iron hoops around the tapered wooden staves
    for frac in (0.24, 0.78):
        r_h = r_bot + (r_top - r_bot) * frac + 0.010
        p0 = base + (rot @ Vector((0.0, 0.0, height * frac - 0.018)))
        p1 = base + (rot @ Vector((0.0, 0.0, height * frac + 0.018)))
        add_cylinder(bm, uv, col, p0, p1, r_h, r_h + 0.002, segs, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron", cap_bottom=False, cap_top=False)


# ---------------------------------------------------------------------------
# Main Homestead Builder
# ---------------------------------------------------------------------------


def build_house(tex_paths: dict[str, str]) -> bpy.types.Object:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)

    mats = [
        make_material("Stone", tex_paths["stone"]),
        make_material("Wood", tex_paths["wood"]),
        make_material("Roof", tex_paths["roof"]),
        make_material("Trim", tex_paths["trim"]),
    ]
    for m in mats:
        obj.data.materials.append(m)

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # =========================================================================
    # 1) BURIED WEATHERED FIELDSTONE FOUNDATION (all sections down to Z = -1.20 m)
    # =========================================================================
    # Main cabin stone plinth (Z = -1.20..0.55)
    add_frustum(
        bm, uv, col,
        cx=0.0, cy=0.0, z0=FOOT_Z0, z1=Z_SILL,
        hx0=CABIN_HX + 0.24, hy0=CABIN_HY + 0.24,
        hx1=CABIN_HX + 0.10, hy1=CABIN_HY + 0.10,
        material=MAT_STONE, col_bot=COL_STONE_BOT, col_top=COL_STONE_TOP,
        cap_bottom=True, cap_top=True,
    )
    # Front stoop stone foundation base (X = -1.75..+1.75, Y = -3.90..-2.70, Z = -1.20..0.44)
    add_frustum(
        bm, uv, col,
        cx=0.0, cy=-3.30, z0=FOOT_Z0, z1=0.44,
        hx0=1.82, hy0=0.68,
        hx1=1.70, hy1=0.58,
        material=MAT_STONE, col_bot=COL_STONE_BOT, col_top=COL_STONE_TOP,
        cap_bottom=True, cap_top=True,
    )
    # Stepped fieldstone stoop step base (X = -1.25..+1.25, Y = -4.26..-3.82, Z = -1.20..0.14)
    # Grounds the broken front porch steps solidly with zero hovering gaps on steep slopes
    add_frustum(
        bm, uv, col,
        cx=0.0, cy=-4.04, z0=FOOT_Z0, z1=0.14,
        hx0=1.34, hy0=0.30,
        hx1=1.24, hy1=0.22,
        material=MAT_STONE, col_bot=COL_STONE_BOT, col_top=COL_STONE_TOP,
        cap_bottom=True, cap_top=True,
    )
    # Grounded fieldstone curb pad beneath the detached leaning front shutter (Z = -1.20..0.14)
    add_frustum(
        bm, uv, col,
        cx=2.08, cy=-3.05, z0=FOOT_Z0, z1=0.14,
        hx0=0.62, hy0=0.34,
        hx1=0.54, hy1=0.28,
        material=MAT_STONE, col_bot=COL_STONE_BOT, col_top=COL_STONE_TOP,
        cap_bottom=True, cap_top=True,
    )
    # Side woodshed stone foundation apron (X = -5.50..-3.90, Y = -2.05..+2.25, Z = -1.20..0.28)
    add_frustum(
        bm, uv, col,
        cx=-4.70, cy=0.10, z0=FOOT_Z0, z1=0.28,
        hx0=0.92, hy0=2.24,
        hx1=0.80, hy1=2.14,
        material=MAT_STONE, col_bot=COL_STONE_BOT, col_top=COL_STONE_TOP,
        cap_bottom=True, cap_top=True,
    )
    # Stepped fieldstone corner quoins on all 4 corners of the main cabin plinth
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            for qi, (qz0, qz1, lx, ly) in enumerate((
                (-0.10, 0.14, 0.44, 0.28),
                (0.14, 0.36, 0.28, 0.44),
                (0.36, 0.56, 0.42, 0.26),
            )):
                qx_out = sx * (CABIN_HX + 0.155)
                qy_out = sy * (CABIN_HY + 0.155)
                x0, x1 = (qx_out - lx, qx_out) if sx > 0 else (qx_out, qx_out + lx)
                y0, y1 = (qy_out - ly, qy_out) if sy > 0 else (qy_out, qy_out + ly)
                add_box(bm, uv, col, x0, x1, y0, y1, qz0, qz1, MAT_STONE, COL_STONE_BOT, COL_STONE_TOP)

    # =========================================================================
    # 2) SOLID SHADOWED INTERIOR HALL, ATTIC BAFFLE & LOFT BACKING (ZERO SKY BLEED!)
    # =========================================================================
    # Dark interior floor at Z = 0.56 m
    add_box(
        bm, uv, col,
        -CABIN_HX + 0.16, CABIN_HX - 0.16,
        -CABIN_HY + 0.16, CABIN_HY - 0.16,
        0.52, 0.58,
        MAT_TRIM, COL_SHADOW_DEEP, COL_SHADOW_MID, uv_mode="wood",
    )
    # Dark shadowed attic loft floor at Z = 3.45 m (visible through jagged roof holes!)
    add_box(
        bm, uv, col,
        -CABIN_HX + 0.18, CABIN_HX - 0.18,
        -CABIN_HY + 0.18, CABIN_HY - 0.18,
        3.38, 3.48,
        MAT_TRIM, COL_SHADOW_DEEP, COL_SHADOW_MID, uv_mode="wood",
    )
    # Solid longitudinal dark-shadowed interior attic baffle/ridge partition along Y = 0
    # Blocks any possible sky bleed between front and back roof breaches from every angle!
    baffle_nx = 8
    for bi in range(baffle_nx):
        xa = (-CABIN_HX + 0.18) + (2.0 * (CABIN_HX - 0.18)) * (bi / baffle_nx)
        xb = (-CABIN_HX + 0.18) + (2.0 * (CABIN_HX - 0.18)) * ((bi + 1) / baffle_nx)
        za = roof_z(xa, 0.0) - 0.12
        zb = roof_z(xb, 0.0) - 0.12
        for sy in (-0.07, +0.07):
            n_dir = Vector((0.0, -1.0 if sy < 0 else 1.0, 0.0))
            pts = (
                Vector((xa, sy, 3.45)), Vector((xb, sy, 3.45)),
                Vector((xb, sy, zb)), Vector((xa, sy, za)),
            )
            add_face(bm, uv, col, pts, n_dir, MAT_TRIM, [COL_SHADOW_DEEP, COL_SHADOW_DEEP, COL_SHADOW_MID, COL_SHADOW_MID], uv_mode="wood")
    # Interior roof collar-tie truss beams & central attic flue stack (visible inside holes)
    for tx in (-2.4, -1.0, 0.6, 1.9, 2.9):
        tz = 4.45 - 0.16 * roof_sag_factor(tx)
        add_beam(bm, uv, col, Vector((tx, -1.55, tz)), Vector((tx, +1.55, tz)), 0.11, 0.13, MAT_TRIM, COL_SHADOW_MID, COL_SHADOW_UPPER)
    # Interior dark rusted chimney flue rising from attic floor into stovepipe penetration
    add_cylinder(
        bm, uv, col,
        Vector((-1.60, -0.65, 3.45)),
        Vector((-1.60, -0.65, roof_z(-1.60, -0.65) - 0.10)),
        0.14, 0.14, 10, MAT_TRIM, COL_SHADOW_DEEP, COL_SHADOW_MID, uv_mode="iron",
    )

    # Recessed dark interior entry vestibule behind the outward-swung front door
    # Door opening: X = -0.56..+0.56, Z = 0.56..2.66
    add_box(bm, uv, col, -0.74, -0.56, -CABIN_HY + 0.14, -0.85, 0.56, 2.78, MAT_TRIM, COL_SHADOW_DEEP, COL_SHADOW_MID)
    add_box(bm, uv, col, +0.56, +0.74, -CABIN_HY + 0.14, -0.85, 0.56, 2.78, MAT_TRIM, COL_SHADOW_DEEP, COL_SHADOW_MID)
    add_box(bm, uv, col, -0.74, +0.74, -0.95, -0.80, 0.56, 2.78, MAT_TRIM, COL_SHADOW_DEEP, COL_SHADOW_DEEP)
    add_box(bm, uv, col, -0.74, +0.74, -CABIN_HY + 0.14, -0.80, 2.66, 2.80, MAT_TRIM, COL_SHADOW_DEEP, COL_SHADOW_MID)

    # =========================================================================
    # 3) WEATHERED CLAPBOARD WALLS & GABLES (with real door/window cutouts)
    # =========================================================================
    eave_fn = lambda x: roof_z(x, CABIN_HY)

    # --- Front wall (Y = -2.70) ---
    # Cutouts: Left window (-2.90..-1.85, 1.48..2.62), Door (-0.56..+0.56, 0.55..2.66),
    #          Right window (+1.85..+2.90, 1.48..2.62)
    add_wall_strip_y(bm, uv, col, -CABIN_HY, -1.0, -CABIN_HX, -2.90, Z_SILL, eave_fn, segs=2)
    add_wall_strip_y(bm, uv, col, -CABIN_HY, -1.0, -2.90, -1.85, Z_SILL, 1.48, segs=1)
    add_wall_strip_y(bm, uv, col, -CABIN_HY, -1.0, -2.90, -1.85, 2.62, eave_fn, segs=1)
    add_wall_strip_y(bm, uv, col, -CABIN_HY, -1.0, -1.85, -0.56, Z_SILL, eave_fn, segs=2)
    add_wall_strip_y(bm, uv, col, -CABIN_HY, -1.0, -0.56, +0.56, 2.66, eave_fn, segs=2)
    add_wall_strip_y(bm, uv, col, -CABIN_HY, -1.0, +0.56, +1.85, Z_SILL, eave_fn, segs=2)
    add_wall_strip_y(bm, uv, col, -CABIN_HY, -1.0, +1.85, +2.90, Z_SILL, 1.48, segs=1)
    add_wall_strip_y(bm, uv, col, -CABIN_HY, -1.0, +1.85, +2.90, 2.62, eave_fn, segs=1)
    add_wall_strip_y(bm, uv, col, -CABIN_HY, -1.0, +2.90, +CABIN_HX, Z_SILL, eave_fn, segs=2)

    # --- Back wall (Y = +2.70) ---
    # Cutouts: Back-left window (-2.65..-1.60, 1.48..2.60), Back-right window (+1.25..+2.30, 1.48..2.60)
    add_wall_strip_y(bm, uv, col, +CABIN_HY, +1.0, -CABIN_HX, -2.65, Z_SILL, eave_fn, segs=2)
    add_wall_strip_y(bm, uv, col, +CABIN_HY, +1.0, -2.65, -1.60, Z_SILL, 1.48, segs=1)
    add_wall_strip_y(bm, uv, col, +CABIN_HY, +1.0, -2.65, -1.60, 2.60, eave_fn, segs=1)
    add_wall_strip_y(bm, uv, col, +CABIN_HY, +1.0, -1.60, +1.25, Z_SILL, eave_fn, segs=3)
    add_wall_strip_y(bm, uv, col, +CABIN_HY, +1.0, +1.25, +2.30, Z_SILL, 1.48, segs=1)
    add_wall_strip_y(bm, uv, col, +CABIN_HY, +1.0, +1.25, +2.30, 2.60, eave_fn, segs=1)
    add_wall_strip_y(bm, uv, col, +CABIN_HY, +1.0, +2.30, +CABIN_HX, Z_SILL, eave_fn, segs=2)

    # --- Side gable walls (±X) ---
    add_gable_wall_x(
        bm, uv, col, +CABIN_HX, +1.0,
        openings=[(-0.55, +0.55, 1.48, 2.60), (-0.42, +0.42, 3.92, 4.84)],
    )
    add_gable_wall_x(
        bm, uv, col, -CABIN_HX, -1.0,
        openings=[(-0.42, +0.42, 3.92, 4.84)],
    )

    # Weathered vertical timber corner trim boards & horizontal timber sill plate
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx = sx * (CABIN_HX + 0.02)
            cy = sy * (CABIN_HY + 0.02)
            add_box(bm, uv, col, cx - 0.08, cx + 0.08, cy - 0.08, cy + 0.08, Z_SILL, eave_fn(sx * CABIN_HX) + 0.02, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)

    # 3 small jagged missing-clapboard patches exposing vertical interior wall studs
    add_broken_siding_patch(bm, uv, col, "-y", u0=-3.62, u1=-3.06, z0=0.82, z1=1.44)
    add_broken_siding_patch(bm, uv, col, "+y", u0=+2.58, u1=+3.32, z0=1.08, z1=1.74)
    add_broken_siding_patch(bm, uv, col, "+x", u0=+1.05, u1=+1.78, z0=0.92, z1=1.56)

    # =========================================================================
    # 4) HALF-OPEN FRONT DOOR (~54 deg OUTWARD ajar) & BROKEN SHUTTERS + WINDOWS
    # =========================================================================
    # Door frame casing (left jamb, right jamb, heavy header lintel, weathered threshold)
    add_box(bm, uv, col, -0.66, -0.55, -CABIN_HY - 0.06, -CABIN_HY + 0.16, Z_SILL, 2.74, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)
    add_box(bm, uv, col, +0.55, +0.66, -CABIN_HY - 0.06, -CABIN_HY + 0.16, Z_SILL, 2.74, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)
    add_box(bm, uv, col, -0.72, +0.72, -CABIN_HY - 0.08, -CABIN_HY + 0.16, 2.65, 2.80, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)
    add_box(bm, uv, col, -0.64, +0.64, -CABIN_HY - 0.10, -CABIN_HY + 0.22, Z_SILL - 0.02, Z_SILL + 0.06, MAT_WOOD, COL_WALL_BOT, COL_WALL_TOP, uv_mode="deck_x")

    # Wooden front door hinged at left jamb (X = -0.54, Y = -2.75), swung BOLDLY OUTWARD
    # ~115 deg onto the stoop with a ~4.2 deg hinge sag, showing both the broad Z-braced
    # weathered door face and the wide-open dark shadowed entry vestibule!
    door_w = 1.04
    door_h = 2.02
    hinge_pos = Vector((-0.54, -CABIN_HY - 0.05, Z_SILL + 0.07))
    m_door = (
        Matrix.Translation(hinge_pos)
        @ Matrix.Rotation(math.radians(-115.0), 4, "Z")
        @ Matrix.Rotation(math.radians(4.2), 4, "Y")
        @ Matrix.Translation((door_w * 0.5, 0.0, door_h * 0.5))
    )
    add_transformed_box(bm, uv, col, door_w * 0.5, 0.032, door_h * 0.5, m_door, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP, "wood")
    # Horizontal Z-brace battens on both faces of the outward-swung door so it reads from any angle
    for bz in (-0.68, 0.0, 0.68):
        add_transformed_box(bm, uv, col, door_w * 0.46, 0.018, 0.065, m_door @ Matrix.Translation((0.0, -0.036, bz)), MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP, "wood")
        add_transformed_box(bm, uv, col, door_w * 0.46, 0.016, 0.060, m_door @ Matrix.Translation((0.0, +0.036, bz)), MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP, "wood")
    # Diagonal brace across lower half of door
    add_transformed_box(
        bm, uv, col, door_w * 0.48, 0.016, 0.055,
        m_door @ Matrix.Translation((0.0, +0.036, -0.34)) @ Matrix.Rotation(math.radians(-32.0), 4, "Y"),
        MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP, "wood",
    )
    # Bold 3D rusted iron strap hinges (knuckle barrels, tapered straps, proud square bolt heads)
    # mounted on both visible faces of the outward-swung sagging door, plus forged door handle!
    for hz in (-0.68, 0.68):
        for face_y in (-0.054, +0.054):
            add_transformed_box(bm, uv, col, 0.22, 0.012, 0.036, m_door @ Matrix.Translation((-door_w * 0.28, face_y, hz)), MAT_TRIM, COL_IRON_B, COL_IRON_T, "iron")
            for bx in (-door_w * 0.42, -door_w * 0.26, -door_w * 0.12):
                add_transformed_box(bm, uv, col, 0.015, 0.012, 0.015, m_door @ Matrix.Translation((bx, face_y + (0.012 if face_y > 0 else -0.012), hz)), MAT_TRIM, COL_IRON_B, COL_IRON_T, "iron")
        # Smooth 8-sided hinge knuckle barrel at the hinge edge
        p_k0 = m_door @ Vector((-door_w * 0.49, 0.0, hz - 0.055))
        p_k1 = m_door @ Vector((-door_w * 0.49, 0.0, hz + 0.055))
        add_cylinder(bm, uv, col, p_k0, p_k1, 0.022, 0.022, 8, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron")
    # Forged rusted iron escutcheon plate & projecting D-handle on both faces
    for face_y in (-0.052, +0.052):
        s_y = 1.0 if face_y > 0 else -1.0
        add_transformed_box(bm, uv, col, 0.042, 0.012, 0.11, m_door @ Matrix.Translation((+door_w * 0.40, face_y, -0.06)), MAT_TRIM, COL_IRON_B, COL_IRON_T, "iron")
        add_transformed_box(bm, uv, col, 0.016, 0.034, 0.016, m_door @ Matrix.Translation((+door_w * 0.40, face_y + s_y * 0.032, -0.01)), MAT_TRIM, COL_IRON_B, COL_IRON_T, "iron")
        add_transformed_box(bm, uv, col, 0.016, 0.034, 0.016, m_door @ Matrix.Translation((+door_w * 0.40, face_y + s_y * 0.032, -0.11)), MAT_TRIM, COL_IRON_B, COL_IRON_T, "iron")
        add_transformed_box(bm, uv, col, 0.016, 0.014, 0.062, m_door @ Matrix.Translation((+door_w * 0.40, face_y + s_y * 0.056, -0.06)), MAT_TRIM, COL_IRON_B, COL_IRON_T, "iron")

    # Rusted iron porch lantern hook bracket mounted on the right doorway jamb
    add_box(bm, uv, col, +0.62, +0.71, -CABIN_HY - 0.08, -CABIN_HY - 0.05, 2.28, 2.48, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron")
    add_beam(bm, uv, col, Vector((+0.665, -CABIN_HY - 0.07, 2.43)), Vector((+0.665, -CABIN_HY - 0.36, 2.45)), 0.022, 0.022, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron")
    add_beam(bm, uv, col, Vector((+0.665, -CABIN_HY - 0.07, 2.30)), Vector((+0.665, -CABIN_HY - 0.25, 2.44)), 0.018, 0.018, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron")
    add_beam(bm, uv, col, Vector((+0.665, -CABIN_HY - 0.35, 2.44)), Vector((+0.665, -CABIN_HY - 0.35, 2.36)), 0.018, 0.018, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron")

    # Front windows with crooked broken shutters (one shutter detached & leaning on stone plinth!)
    add_window_assembly(
        bm, uv, col, "-y", u_center=-2.375, z0=1.48, z1=2.62, width=1.05,
        left_shutter=("intact", -5.0),
        right_shutter=("crooked", 19.0),
    )
    add_window_assembly(
        bm, uv, col, "-y", u_center=+2.375, z0=1.48, z1=2.62, width=1.05,
        left_shutter=("missing", 0.0),   # Detached — seated on grounded stone curb below!
        right_shutter=("crooked", -14.0),
    )

    # Detached wooden shutter seated solidly on the grounded stone curb pad (Z = 0.14 m)
    # leaning back cleanly against the front stone plinth and wall below the right window
    m_fallen_sh = (
        Matrix.Translation((2.08, -CABIN_HY - 0.34, 0.62))
        @ Matrix.Rotation(math.radians(-14.0), 4, "Z")
        @ Matrix.Rotation(math.radians(-21.0), 4, "X")
        @ Matrix.Rotation(math.radians(6.0), 4, "Y")
    )
    add_transformed_box(bm, uv, col, 0.23, 0.024, 0.54, m_fallen_sh, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP, "wood")
    for bz in (-0.32, 0.32):
        add_transformed_box(bm, uv, col, 0.21, 0.015, 0.045, m_fallen_sh @ Matrix.Translation((0.0, -0.024, bz)), MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP, "wood")

    # Back windows (one with crooked shutter, one with a rough diagonal board nailed across)
    add_window_assembly(
        bm, uv, col, "+y", u_center=-2.125, z0=1.48, z1=2.60, width=1.05,
        left_shutter=("crooked", 16.0),
        right_shutter=("intact", -4.0),
    )
    add_window_assembly(
        bm, uv, col, "+y", u_center=+1.775, z0=1.48, z1=2.60, width=1.05,
        left_shutter=("missing", 0.0),
        right_shutter=("crooked", -11.0),
        boarded=True,
    )

    # Side wall (+X) main window & both gable attic windows
    add_window_assembly(
        bm, uv, col, "+x", u_center=0.0, z0=1.48, z1=2.60, width=1.10,
        left_shutter=("intact", -6.0),
        right_shutter=("crooked", 21.0),
    )
    add_window_assembly(
        bm, uv, col, "+x", u_center=0.0, z0=3.92, z1=4.84, width=0.84,
        left_shutter=("crooked", 12.0),
        right_shutter=("missing", 0.0),
    )
    add_window_assembly(
        bm, uv, col, "-x", u_center=0.0, z0=3.92, z1=4.84, width=0.84,
        left_shutter=("missing", 0.0),
        right_shutter=("crooked", -15.0),
        boarded=True,
    )

    # =========================================================================
    # 5) SAGGING GABLE ROOF WITH JAGGED BROKEN HOLES & EXPOSED RAFTERS/PURLINS
    # =========================================================================
    x_min_r = -(CABIN_HX + ROOF_OVERHANG_X)
    x_max_r = +(CABIN_HX + ROOF_OVERHANG_X)
    y_eave_r = CABIN_HY + ROOF_OVERHANG_Y
    nx = 12
    ny = 5  # per slope (0 = ridge, 4 = eave)
    slab_t = 0.14

    # Continuous irregular roof breach masks (ZERO isolated single-cell square holes!):
    # Front-right major breach (slope = -1)
    front_hole = {
        (7, 1), (8, 1), (9, 1),
        (7, 2), (8, 2), (9, 2),
        (7, 3), (8, 3),
        (8, 4),
    }
    # Back-left secondary breach (slope = +1)
    back_hole = {
        (3, 1), (4, 1),
        (3, 2), (4, 2),
        (3, 3),
    }

    # Ridge beam running the full sagging ridge length
    for ix in range(nx):
        xa = x_min_r + (x_max_r - x_min_r) * (ix / nx)
        xb = x_min_r + (x_max_r - x_min_r) * ((ix + 1) / nx)
        p0 = Vector((xa, 0.0, roof_z(xa, 0.0) - 0.18))
        p1 = Vector((xb, 0.0, roof_z(xb, 0.0) - 0.18))
        add_beam(bm, uv, col, p0, p1, width=0.14, depth=0.22, material=MAT_TRIM, col0=COL_SHADOW_MID, col1=COL_SHADOW_UPPER)

    # Exposed dark rafters (running down both slopes) & purlins (running along X)
    # Two rafters inside the main front breach are cracked/splintered and drooping!
    for ix in range(nx + 1):
        xr = x_min_r + (x_max_r - x_min_r) * (ix / nx)
        for sign_y in (-1.0, +1.0):
            if sign_y < 0.0 and ix == 8:
                # Snapped rafter drooping deeply into the attic cavity
                p_top = Vector((xr, 0.0, roof_z(xr, 0.0) - 0.18))
                p_brk = Vector((xr + 0.09, -1.32, roof_z(xr, -1.32) - 0.44))
                add_beam(bm, uv, col, p_top, p_brk, width=0.09, depth=0.15, material=MAT_TRIM, col0=COL_SHADOW_MID, col1=COL_TRIM_BOT)
                p_bot = Vector((xr - 0.04, -y_eave_r + 0.08, roof_z(xr, -y_eave_r + 0.08) - 0.18))
                p_brk2 = Vector((xr - 0.05, -2.02, roof_z(xr, -2.02) - 0.36))
                add_beam(bm, uv, col, p_brk2, p_bot, width=0.09, depth=0.15, material=MAT_TRIM, col0=COL_SHADOW_MID, col1=COL_TRIM_BOT)
            elif sign_y < 0.0 and ix == 9:
                # Cracked/sagging adjacent rafter
                p_top = Vector((xr, 0.0, roof_z(xr, 0.0) - 0.17))
                p_mid = Vector((xr - 0.04, -1.45, roof_z(xr, -1.45) - 0.29))
                p_bot = Vector((xr, -y_eave_r + 0.05, roof_z(xr, -y_eave_r + 0.05) - 0.17))
                add_beam(bm, uv, col, p_top, p_mid, width=0.09, depth=0.15, material=MAT_TRIM, col0=COL_SHADOW_MID, col1=COL_TRIM_BOT)
                add_beam(bm, uv, col, p_mid, p_bot, width=0.09, depth=0.15, material=MAT_TRIM, col0=COL_SHADOW_MID, col1=COL_TRIM_BOT)
            else:
                p0 = Vector((xr, 0.0, roof_z(xr, 0.0) - 0.17))
                p1 = Vector((xr, sign_y * (y_eave_r - 0.05), roof_z(xr, sign_y * (y_eave_r - 0.05)) - 0.17))
                add_beam(bm, uv, col, p0, p1, width=0.09, depth=0.15, material=MAT_TRIM, col0=COL_SHADOW_MID, col1=COL_TRIM_BOT)

    # Horizontal purlins exposed across both roof breaches
    for sign_y, hole_set in ((-1.0, front_hole), (+1.0, back_hole)):
        for py_frac in (0.28, 0.52, 0.76):
            yp = sign_y * y_eave_r * py_frac
            for ix in range(nx):
                # Place purlins continuously in and adjacent to holes
                xa = x_min_r + (x_max_r - x_min_r) * (ix / nx)
                xb = x_min_r + (x_max_r - x_min_r) * ((ix + 1) / nx)
                if any((ix, iy) in hole_set or (ix - 1, iy) in hole_set or (ix + 1, iy) in hole_set for iy in range(ny)):
                    # Slight sag on broken purlin inside front hole
                    dip_a = -0.06 if (sign_y < 0 and ix == 8 and py_frac > 0.4) else 0.0
                    dip_b = -0.06 if (sign_y < 0 and ix == 7 and py_frac > 0.4) else 0.0
                    add_beam(
                        bm, uv, col,
                        Vector((xa, yp, roof_z(xa, yp) - 0.12 + dip_a)),
                        Vector((xb, yp, roof_z(xb, yp) - 0.12 + dip_b)),
                        width=0.07, depth=0.07, material=MAT_TRIM, col0=COL_SHADOW_MID, col1=COL_TRIM_BOT,
                    )

    # Roof sheathing panels (cedar shakes top, dark timber underside, solid hole rim caps)
    for sign_y, hole_set in ((-1.0, front_hole), (+1.0, back_hole)):
        for ix in range(nx):
            xa = x_min_r + (x_max_r - x_min_r) * (ix / nx)
            xb = x_min_r + (x_max_r - x_min_r) * ((ix + 1) / nx)
            for iy in range(ny):
                if (ix, iy) in hole_set:
                    continue
                ya = sign_y * y_eave_r * (iy / ny)
                yb = sign_y * y_eave_r * ((iy + 1) / ny)

                t00 = Vector((xa, ya, roof_z(xa, ya)))
                t10 = Vector((xb, ya, roof_z(xb, ya)))
                t11 = Vector((xb, yb, roof_z(xb, yb)))
                t01 = Vector((xa, yb, roof_z(xa, yb)))

                b00 = t00 - Vector((0, 0, slab_t))
                b10 = t10 - Vector((0, 0, slab_t))
                b11 = t11 - Vector((0, 0, slab_t))
                b01 = t01 - Vector((0, 0, slab_t))

                # AO slightly brighter toward ridge, cooler toward eave
                c_a = COL_ROOF_HI if iy <= 1 else COL_ROOF_LO
                c_b = COL_ROOF_HI if iy == 0 else COL_ROOF_LO
                n_up = Vector((0.0, sign_y * 0.65, 1.0)).normalized()

                add_face(bm, uv, col, (t00, t10, t11, t01), n_up, MAT_ROOF, [c_a, c_a, c_b, c_b])
                add_face(bm, uv, col, (b00, b01, b11, b10), -n_up, MAT_TRIM, [COL_SHADOW_MID] * 4, uv_mode="wood")

                # Edge closure caps wherever a neighbor cell is missing or at roof perimeter
                if ix == 0 or (ix - 1, iy) in hole_set:
                    add_face(bm, uv, col, (b01, b00, t00, t01), Vector((-1, 0, 0)), MAT_TRIM, [COL_TRIM_BOT, COL_TRIM_BOT, COL_TRIM_TOP, COL_TRIM_TOP], uv_mode="wood")
                if ix == nx - 1 or (ix + 1, iy) in hole_set:
                    add_face(bm, uv, col, (b10, b11, t11, t10), Vector((1, 0, 0)), MAT_TRIM, [COL_TRIM_BOT, COL_TRIM_BOT, COL_TRIM_TOP, COL_TRIM_TOP], uv_mode="wood")
                if iy == ny - 1 or (ix, iy + 1) in hole_set:
                    add_face(bm, uv, col, (b11, b01, t01, t11), Vector((0, sign_y, 0)), MAT_TRIM, [COL_TRIM_BOT, COL_TRIM_BOT, COL_TRIM_TOP, COL_TRIM_TOP], uv_mode="wood")
                if iy > 0 and (ix, iy - 1) in hole_set:
                    add_face(bm, uv, col, (b00, b10, t10, t00), Vector((0, -sign_y, 0)), MAT_TRIM, [COL_TRIM_BOT, COL_TRIM_BOT, COL_TRIM_TOP, COL_TRIM_TOP], uv_mode="wood")

    # Ridge cap boards along the sagging crest (with dislodged/lifted shingles flanking the breach gap)
    for ix in range(nx):
        xa = x_min_r + (x_max_r - x_min_r) * (ix / nx)
        xb = x_min_r + (x_max_r - x_min_r) * ((ix + 1) / nx)
        if ix == 8:
            continue
        if ix in (7, 9):
            # Tilted/dislodged ridge-cap shingle flanking the missing crest gap
            tilt_z = 0.08 if ix == 7 else -0.04
            add_beam(
                bm, uv, col,
                Vector((xa, 0.02 if ix == 7 else -0.03, roof_z(xa, 0.0) + 0.05)),
                Vector((xb, -0.04 if ix == 7 else 0.04, roof_z(xb, 0.0) + 0.05 + tilt_z)),
                width=0.24, depth=0.09, material=MAT_ROOF, col0=COL_ROOF_LO, col1=COL_ROOF_HI,
            )
        else:
            add_beam(
                bm, uv, col,
                Vector((xa, 0.0, roof_z(xa, 0.0) + 0.04)),
                Vector((xb, 0.0, roof_z(xb, 0.0) + 0.04)),
                width=0.22, depth=0.09, material=MAT_ROOF, col0=COL_ROOF_HI, col1=COL_ROOF_HI,
            )

    # Chamfered exposed timber rafter tails projecting cleanly along front (-Y) and back (+Y) eaves
    for ix in range(nx + 1):
        xr = x_min_r + (x_max_r - x_min_r) * (ix / nx)
        for sign_y in (-1.0, +1.0):
            # Tapered protruding rafter tail tip right beneath the overhanging cedar eaves
            y_in = sign_y * (y_eave_r - 0.30)
            y_tip = sign_y * (y_eave_r + 0.12)
            add_beam(
                bm, uv, col,
                Vector((xr, y_in, roof_z(xr, y_in) - 0.16)),
                Vector((xr, y_tip, roof_z(xr, y_tip) - 0.14)),
                width=0.075, depth=0.11, material=MAT_TRIM, col0=COL_TRIM_BOT, col1=COL_TRIM_TOP,
            )

    # Organic jagged snapped roof-sheathing boards framing both roof breaches
    # (breaks up rectangular grid lines into an irregular storm-torn silhouette)
    jagged_stubs = [
        # Front-right breach perimeter — varied lengths & downward sags
        (Vector((0.62, -0.92, roof_z(0.62, -0.92) - 0.04)), Vector((1.24, -0.98, roof_z(1.24, -0.98) - 0.10))),
        (Vector((0.65, -1.42, roof_z(0.65, -1.42) - 0.04)), Vector((1.38, -1.52, roof_z(1.38, -1.52) - 0.12))),
        (Vector((0.64, -1.96, roof_z(0.64, -1.96) - 0.04)), Vector((1.16, -2.02, roof_z(1.16, -2.02) - 0.10))),
        (Vector((2.92, -0.98, roof_z(2.92, -0.98) - 0.04)), Vector((2.40, -1.06, roof_z(2.40, -1.06) - 0.11))),
        (Vector((2.92, -1.58, roof_z(2.92, -1.58) - 0.04)), Vector((2.34, -1.72, roof_z(2.34, -1.72) - 0.13))),
        (Vector((2.22, -2.28, roof_z(2.22, -2.28) - 0.04)), Vector((1.88, -2.10, roof_z(1.88, -2.10) - 0.11))),
        (Vector((1.38, -0.58, roof_z(1.38, -0.58) - 0.03)), Vector((1.56, -1.12, roof_z(1.56, -1.12) - 0.11))),
        (Vector((2.18, -0.58, roof_z(2.18, -0.58) - 0.03)), Vector((2.06, -1.02, roof_z(2.06, -1.02) - 0.10))),
        (Vector((1.32, -2.62, roof_z(1.32, -2.62) - 0.04)), Vector((1.54, -2.28, roof_z(1.54, -2.28) - 0.09))),
        # Back-left breach perimeter
        (Vector((-2.25, +0.96, roof_z(-2.25, +0.96) - 0.04)), Vector((-1.72, +1.05, roof_z(-1.72, +1.05) - 0.10))),
        (Vector((-2.25, +1.55, roof_z(-2.25, +1.55) - 0.04)), Vector((-1.82, +1.64, roof_z(-1.82, +1.64) - 0.11))),
        (Vector((-0.68, +1.04, roof_z(-0.68, +1.04) - 0.04)), Vector((-1.18, +1.14, roof_z(-1.18, +1.14) - 0.10))),
        (Vector((-1.32, +1.96, roof_z(-1.32, +1.96) - 0.04)), Vector((-1.58, +1.64, roof_z(-1.58, +1.64) - 0.10))),
        (Vector((-1.72, +0.58, roof_z(-1.72, +0.58) - 0.03)), Vector((-1.58, +1.02, roof_z(-1.58, +1.02) - 0.09))),
    ]
    for p0, p1 in jagged_stubs:
        add_beam(bm, uv, col, p0, p1, width=0.16, depth=0.042, material=MAT_ROOF, col0=COL_ROOF_LO, col1=COL_ROOF_HI)

    # Broken/slipped cedar shakes overhanging both breach rims + 4 loose fallen shingles down-slope
    rim_shakes = [
        # Front-right breach jagged overhanging shakes
        (0.84, -0.78, 0.34, 0.44, 14.0, 9.0, 0.015),
        (1.62, -0.74, 0.38, 0.42, -9.0, 12.0, 0.015),
        (2.68, -0.86, 0.32, 0.46, -18.0, 10.0, 0.015),
        (0.76, -1.78, 0.36, 0.42, 11.0, 8.0, 0.015),
        (2.74, -1.86, 0.34, 0.44, -15.0, 11.0, 0.015),
        (1.12, -2.42, 0.34, 0.40, 19.0, 6.0, 0.015),
        (2.14, -2.56, 0.36, 0.42, -12.0, 7.0, 0.015),
        # Loose slipped & curled cedar shingles resting further down-slope on intact front roof
        (0.45, -2.72, 0.30, 0.42, 24.0, 4.0, 0.026),
        (2.58, -2.68, 0.32, 0.40, -29.0, 5.0, 0.026),
        (1.15, -2.86, 0.28, 0.38, 17.0, 7.0, 0.026),
        (-0.35, -2.45, 0.30, 0.40, -19.0, 6.0, 0.026),
        (3.15, -2.35, 0.28, 0.42, 28.0, 8.0, 0.026),
        # Back-left breach jagged overhanging shakes + loose curled shingles down-slope
        (-1.98, +0.76, 0.34, 0.42, -14.0, 10.0, 0.015),
        (-1.02, +0.84, 0.32, 0.44, 16.0, 9.0, 0.015),
        (-1.96, +2.06, 0.34, 0.40, 12.0, 8.0, 0.015),
        (-1.25, +2.68, 0.30, 0.40, -22.0, 5.0, 0.026),
        (-2.45, +2.52, 0.28, 0.38, 26.0, 7.0, 0.026),
    ]
    for sx, sy, sw, sl, syaw, sdip, szoff in rim_shakes:
        add_slipped_shake(bm, uv, col, sx, sy, sw, sl, syaw, sdip, szoff)

    # =========================================================================
    # 6) CROOKED RUSTED STOVEPIPE CHIMNEY (~9 deg tilt + riveted collars + guy struts)
    # =========================================================================
    ch_x, ch_y = -1.60, -0.65
    ch_z0 = roof_z(ch_x, ch_y) - 0.28
    # Sloped square rusted-iron roof flashing pan + tapered conical boot collar where stovepipe exits shingles
    z_fl = roof_z(ch_x, ch_y) + 0.022
    slope_fl = math.atan2(roof_z(ch_x, ch_y) - roof_z(ch_x, ch_y - 0.20), 0.20)
    m_fl = Matrix.Translation((ch_x, ch_y, z_fl)) @ Matrix.Rotation(-slope_fl, 4, "X")
    add_transformed_box(bm, uv, col, 0.32, 0.34, 0.022, m_fl, MAT_TRIM, COL_IRON_B, COL_IRON_T, "iron")
    add_cylinder(
        bm, uv, col,
        Vector((ch_x, ch_y, ch_z0 + 0.08)),
        Vector((ch_x, ch_y, ch_z0 + 0.46)),
        0.27, 0.185, 14, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron",
    )
    # Tilted stovepipe shaft (~9.0 deg tilt: -7.5 deg toward -X, -5.0 deg toward -Y)
    tilt_dir = Vector((-math.sin(math.radians(7.5)), -math.sin(math.radians(5.0)), 1.0)).normalized()
    p_ch_bot = Vector((ch_x, ch_y, ch_z0 + 0.25))
    p_ch_top = p_ch_bot + tilt_dir * 1.68
    add_cylinder(bm, uv, col, p_ch_bot, p_ch_top, 0.145, 0.140, 14, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron")
    # Two raised riveted stovepipe collar bands (with 4 proud rivet bosses per band)
    for frac in (0.36, 0.72):
        p_mid = p_ch_bot + tilt_dir * (1.68 * frac)
        add_cylinder(bm, uv, col, p_mid - tilt_dir * 0.036, p_mid + tilt_dir * 0.036, 0.165, 0.165, 14, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron")
        for r_idx in range(4):
            ang = 2.0 * math.pi * r_idx / 4.0 + 0.4
            rv = p_mid + Vector((math.cos(ang) * 0.168, math.sin(ang) * 0.168, 0.0))
            add_box(bm, uv, col, rv.x - 0.014, rv.x + 0.014, rv.y - 0.014, rv.y + 0.014, rv.z - 0.014, rv.z + 0.014, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron")
    # Two crooked rusted iron guy-wire / brace support struts anchored down onto the roof slope
    p_collar_hi = p_ch_bot + tilt_dir * (1.68 * 0.72)
    p_anch_l = Vector((ch_x - 0.92, ch_y - 0.62, roof_z(ch_x - 0.92, ch_y - 0.62) + 0.02))
    p_anch_r = Vector((ch_x + 0.78, ch_y - 0.78, roof_z(ch_x + 0.78, ch_y - 0.78) + 0.02))
    add_beam(bm, uv, col, p_collar_hi + Vector((-0.14, 0.0, 0.0)), p_anch_l, 0.024, 0.024, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron")
    add_beam(bm, uv, col, p_collar_hi + Vector((+0.14, 0.0, 0.0)), p_anch_r, 0.024, 0.024, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron")
    for pa in (p_anch_l, p_anch_r):
        add_box(bm, uv, col, pa.x - 0.045, pa.x + 0.045, pa.y - 0.045, pa.y + 0.045, pa.z - 0.02, pa.z + 0.03, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron")
    # Crooked conical rain cap supported on 3 thin struts (tilted extra ~11 deg!)
    cap_dir = (tilt_dir + Vector((0.18, -0.09, 0.0))).normalized()
    p_cap_base = p_ch_top + tilt_dir * 0.16
    p_cap_tip = p_cap_base + cap_dir * 0.22
    add_cylinder(bm, uv, col, p_cap_base, p_cap_tip, 0.28, 0.015, 14, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron", cap_bottom=True, cap_top=False)
    for k in range(3):
        ang = 2.0 * math.pi * k / 3.0
        off = Vector((math.cos(ang) * 0.12, math.sin(ang) * 0.12, 0.0))
        add_beam(bm, uv, col, p_ch_top + off - tilt_dir * 0.04, p_cap_base + off * 1.1, 0.022, 0.022, MAT_TRIM, COL_IRON_B, COL_IRON_T, uv_mode="iron")

    # =========================================================================
    # 7) CROOKED TIMBER FRONT STOOP (Y = -3.90..-2.70) & BROKEN PORCH STEP
    # =========================================================================
    # Weathered stoop deck planks resting over the stone foundation (Z = 0.44..0.54)
    n_deck = 10
    for di in range(n_deck):
        px = -1.62 + (3.24 * (di + 0.5) / n_deck)
        # Slight uneven weathered tilt on individual porch boards
        tilt_x = math.radians(2.8 if di in (2, 7) else (-1.6 if di == 5 else 0.0))
        dz = -0.025 if di == 7 else 0.0
        m_plk = (
            Matrix.Translation((px, -3.30, 0.49 + dz))
            @ Matrix.Rotation(tilt_x, 4, "X")
        )
        add_transformed_box(bm, uv, col, 0.148, 0.61, 0.042, m_plk, MAT_WOOD, COL_WALL_BOT, COL_WALL_TOP, "deck_x")

    # Front rim joist under stoop
    add_box(bm, uv, col, -1.68, +1.68, -3.90, -3.76, 0.36, 0.46, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)

    # Broken/tilted bottom porch steps seated SOLIDLY onto the -1.20 m stepped stone base (top Z = 0.14 m)
    # Left half: intact timber tread resting on two stone/wood sleeper blocks on the stone step base
    add_box(bm, uv, col, -1.14, -0.02, -4.20, -3.86, 0.20, 0.28, MAT_WOOD, COL_WALL_BOT, COL_WALL_TOP, uv_mode="deck_x")
    add_box(bm, uv, col, -1.06, -0.84, -4.16, -3.86, 0.12, 0.21, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)
    add_box(bm, uv, col, -0.26, -0.06, -4.16, -3.86, 0.12, 0.21, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)
    # Right half: snapped/canted timber tread resting firmly on the stone step base (Z = 0.14 m, zero hover!)
    m_brk_step = (
        Matrix.Translation((+0.54, -4.04, 0.185))
        @ Matrix.Rotation(math.radians(-6.5), 4, "Y")
        @ Matrix.Rotation(math.radians(3.5), 4, "X")
        @ Matrix.Rotation(math.radians(-7.5), 4, "Z")
    )
    add_transformed_box(bm, uv, col, 0.56, 0.17, 0.042, m_brk_step, MAT_WOOD, COL_WALL_BOT, COL_WALL_TOP, "deck_x")

    # Crooked rustic timber stoop railing on left side (-X = -1.58) & leaning stub post on right
    p_lpost_b = Vector((-1.58, -3.80, 0.44))
    p_lpost_t = Vector((-1.68, -3.86, 1.54))  # Leaning outward ~6 deg
    add_beam(bm, uv, col, p_lpost_b, p_lpost_t, 0.12, 0.12, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)
    # Top rail & broken mid rail back to cabin wall
    add_beam(bm, uv, col, Vector((-1.58, -2.72, 1.48)), p_lpost_t - Vector((0.0, 0.0, 0.06)), 0.08, 0.09, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)
    add_beam(bm, uv, col, Vector((-1.58, -2.72, 1.04)), Vector((-1.62, -3.38, 0.92)), 0.07, 0.07, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)
    # Right-side broken stub post seated cleanly into stoop deck
    add_beam(bm, uv, col, Vector((+1.58, -3.80, 0.44)), Vector((+1.65, -3.84, 1.18)), 0.12, 0.12, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)
    # Weathered 12-stave wooden porch bucket with rusted iron hoops sitting on right stoop deck
    add_wooden_bucket(bm, uv, col, cx=+1.16, cy=-3.26, z_base=0.52, r_bot=0.15, r_top=0.195, height=0.35, tilt_x_deg=3.5, tilt_y_deg=-4.5, segs=12)

    # =========================================================================
    # 8) HALF-COLLAPSED SIDE WOODSHED LEAN-TO ON -X (X = -5.50..-3.90)
    # =========================================================================
    ws_x_out = -5.38
    ws_y0, ws_y1 = -1.96, +2.16

    # Three outer timber posts embedded solidly into the -1.20 m stone apron (top Z = 0.28 m)
    ws_posts = [
        (Vector((ws_x_out, ws_y0 + 0.08, 0.22)), Vector((ws_x_out - 0.10, ws_y0 + 0.02, woodshed_roof_z(ws_x_out, ws_y0 + 0.08) - 0.08))),
        (Vector((ws_x_out, 0.10, 0.22)), Vector((ws_x_out - 0.16, 0.18, woodshed_roof_z(ws_x_out, 0.10) - 0.08))),
        (Vector((ws_x_out, ws_y1 - 0.10, 0.22)), Vector((ws_x_out - 0.34, ws_y1 + 0.12, woodshed_roof_z(ws_x_out, ws_y1 - 0.10) - 0.08))),
    ]
    for p0, p1 in ws_posts:
        add_beam(bm, uv, col, p0, p1, 0.13, 0.13, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)

    # Outer header beam sagging along the tops of the 3 posts
    add_beam(bm, uv, col, ws_posts[0][1], ws_posts[1][1], 0.11, 0.13, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)
    add_beam(bm, uv, col, ws_posts[1][1], ws_posts[2][1], 0.11, 0.13, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)

    # Drooping lean-to rafters (6 rafters spanning from cabin -X wall out past the posts)
    n_ws_raf = 6
    for ri in range(n_ws_raf):
        yr = ws_y0 + (ws_y1 - ws_y0) * (ri / (n_ws_raf - 1))
        p_in = Vector((-CABIN_HX + 0.04, yr, woodshed_roof_z(-CABIN_HX, yr) - 0.08))
        p_out = Vector((-5.62, yr, woodshed_roof_z(-5.62, yr) - 0.08))
        add_beam(bm, uv, col, p_in, p_out, 0.08, 0.12, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP)

    # Half-collapsed cedar shake lean-to roof panels (with a missing broken bay near back!)
    ws_nx, ws_ny = 3, 5
    ws_hole = {(0, 3), (1, 3), (0, 4)}
    ws_slab = 0.09
    for ix in range(ws_nx):
        xa = -5.62 + (1.76 * ix / ws_nx)
        xb = -5.62 + (1.76 * (ix + 1) / ws_nx)
        for iy in range(ws_ny):
            if (ix, iy) in ws_hole:
                continue
            ya = ws_y0 - 0.12 + ((ws_y1 - ws_y0 + 0.24) * iy / ws_ny)
            yb = ws_y0 - 0.12 + ((ws_y1 - ws_y0 + 0.24) * (iy + 1) / ws_ny)
            t00 = Vector((xa, ya, woodshed_roof_z(xa, ya)))
            t10 = Vector((xb, ya, woodshed_roof_z(xb, ya)))
            t11 = Vector((xb, yb, woodshed_roof_z(xb, yb)))
            t01 = Vector((xa, yb, woodshed_roof_z(xa, yb)))
            b00 = t00 - Vector((0, 0, ws_slab))
            b10 = t10 - Vector((0, 0, ws_slab))
            b11 = t11 - Vector((0, 0, ws_slab))
            b01 = t01 - Vector((0, 0, ws_slab))
            n_up = Vector((-0.45, 0.0, 1.0)).normalized()
            add_face(bm, uv, col, (t00, t10, t11, t01), n_up, MAT_ROOF, [COL_ROOF_LO, COL_ROOF_HI, COL_ROOF_HI, COL_ROOF_LO])
            add_face(bm, uv, col, (b00, b01, b11, b10), -n_up, MAT_TRIM, [COL_SHADOW_MID] * 4, uv_mode="wood")
            if ix == 0 or (ix - 1, iy) in ws_hole:
                add_face(bm, uv, col, (b01, b00, t00, t01), Vector((-1, 0, 0)), MAT_TRIM, [COL_TRIM_BOT] * 4, uv_mode="wood")
            if iy == 0 or (ix, iy - 1) in ws_hole:
                add_face(bm, uv, col, (b00, b10, t10, t00), Vector((0, -1, 0)), MAT_TRIM, [COL_TRIM_BOT] * 4, uv_mode="wood")
            if iy == ws_ny - 1 or (ix, iy + 1) in ws_hole:
                add_face(bm, uv, col, (b11, b01, t01, t11), Vector((0, 1, 0)), MAT_TRIM, [COL_TRIM_BOT] * 4, uv_mode="wood")

    # Partial weathered horizontal slatted back wall on the woodshed
    for bi in range(4):
        bz = 0.42 + bi * 0.28
        add_box(bm, uv, col, -5.36, -3.92, ws_y1 - 0.14, ws_y1 - 0.08, bz, bz + 0.19, MAT_WOOD, COL_WALL_BOT, COL_WALL_TOP, uv_mode="horiz")

    # Stacked weathered firewood logs sheltered inside the woodshed (along cabin -X wall)
    log_rows = [
        # (y_start, count, z_row, radius)
        (-1.45, 7, 0.38, 0.095),
        (-1.35, 6, 0.54, 0.090),
        (-1.22, 5, 0.69, 0.086),
        (-1.05, 3, 0.83, 0.082),
    ]
    for ri, (ys, cnt, zr, rad) in enumerate(log_rows):
        for li in range(cnt):
            ly = ys + li * (rad * 2.15)
            jitter = (_hash2(li, ri, 4.4) - 0.5) * 0.06
            add_cylinder(
                bm, uv, col,
                Vector((-4.95 + jitter, ly, zr)),
                Vector((-4.04 + jitter * 0.5, ly + jitter * 0.4, zr)),
                rad, rad * 0.94, 8, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP, uv_mode="wood",
            )
    # 2 spilled/tumbled firewood logs at the front of the woodshed apron
    add_cylinder(bm, uv, col, Vector((-5.15, -1.78, 0.36)), Vector((-4.35, -1.52, 0.36)), 0.085, 0.082, 8, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP, uv_mode="wood")
    add_cylinder(bm, uv, col, Vector((-5.08, -1.92, 0.35)), Vector((-4.42, -1.85, 0.35)), 0.078, 0.075, 8, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP, uv_mode="wood")

    # Weathered round timber chopping block + embedded rusted iron splitting hatchet on woodshed plinth
    add_cylinder(bm, uv, col, Vector((-5.02, -0.82, 0.26)), Vector((-5.00, -0.80, 0.80)), 0.23, 0.21, 12, MAT_TRIM, COL_TRIM_BOT, COL_TRIM_TOP, uv_mode="wood")
    # Embedded rusted iron axe head & angled wooden handle stuck in top of chopping block
    m_axe = Matrix.Translation((-4.98, -0.78, 0.85)) @ Matrix.Rotation(math.radians(24.0), 4, "Z") @ Matrix.Rotation(math.radians(-18.0), 4, "Y")
    add_transformed_box(bm, uv, col, 0.095, 0.022, 0.055, m_axe, MAT_TRIM, COL_IRON_B, COL_IRON_T, "iron")
    add_beam(bm, uv, col, m_axe @ Vector((-0.02, 0.0, 0.01)), m_axe @ Vector((-0.34, 0.02, 0.38)), 0.036, 0.024, MAT_WOOD, COL_WALL_BOT, COL_WALL_TOP)

    # Fallen loose cedar shakes & snapped roof board resting solidly on the -1.20 m woodshed plinth
    m_ws_deb1 = Matrix.Translation((-4.98, +1.28, 0.31)) @ Matrix.Rotation(math.radians(28.0), 4, "Z") @ Matrix.Rotation(math.radians(4.0), 4, "Y")
    add_transformed_box(bm, uv, col, 0.44, 0.11, 0.022, m_ws_deb1, MAT_WOOD, COL_WALL_BOT, COL_WALL_TOP, "deck_x")
    m_ws_deb2 = Matrix.Translation((-4.62, +1.54, 0.30)) @ Matrix.Rotation(math.radians(-19.0), 4, "Z")
    add_transformed_box(bm, uv, col, 0.18, 0.24, 0.016, m_ws_deb2, MAT_ROOF, COL_ROOF_LO, COL_ROOF_HI)
    m_ws_deb3 = Matrix.Translation((-5.16, +1.68, 0.30)) @ Matrix.Rotation(math.radians(42.0), 4, "Z")
    add_transformed_box(bm, uv, col, 0.16, 0.22, 0.016, m_ws_deb3, MAT_ROOF, COL_ROOF_LO, COL_ROOF_HI)

    # =========================================================================
    # 9) SHADING: SMOOTH BY DEFAULT + SELECTIVE SHARP CREASES (~44 deg)
    # =========================================================================
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=5e-4)
    bm.normal_update()
    for f in bm.faces:
        f.smooth = True

    crease_rad = math.radians(44.0)
    sharp_edges = []
    for e in bm.edges:
        if len(e.link_faces) == 2:
            f0, f1 = e.link_faces[0], e.link_faces[1]
            if f0.material_index != f1.material_index or e.calc_face_angle(0.0) >= crease_rad:
                e.smooth = False
                sharp_edges.append(e)
            else:
                e.smooth = True
    if sharp_edges:
        bmesh.ops.split_edges(bm, edges=sharp_edges)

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

    # Point image URIs cleanly to ../textures/abandoned_wooden_*.png
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "wood" in raw:
            name = "abandoned_wooden_wood.png"
        elif "roof" in raw:
            name = "abandoned_wooden_roof.png"
        elif "trim" in raw:
            name = "abandoned_wooden_trim.png"
        else:
            name = "abandoned_wooden_stone.png"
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
    """Verify glTF bounds, buried -1.20 m min Y, COLOR_0, no COLOR_1,
    zero node transforms, outward normals, and matte PBR contract."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"{asset_id}: unexpected node transform '{k}'"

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
        surfaces.append(dict(material=mat_name, triangles=tri_count))

        for t in range(tri_count):
            i0, i1, i2 = indices[t * 3], indices[t * 3 + 1], indices[t * 3 + 2]
            p0, p1, p2 = Vector(positions[i0]), Vector(positions[i1]), Vector(positions[i2])
            cen = (
                (p0.x + p1.x + p2.x) / 3.0,
                (p0.y + p1.y + p2.y) / 3.0,
                (p0.z + p1.z + p2.z) / 3.0,
            )
            fn = (p1 - p0).cross(p2 - p0)
            if fn.length > 1e-8:
                fn.normalize()
                tris_data.append((mat_name, cen, fn))

    assert not has_c1, f"{asset_id}: unexpected COLOR_1 present"
    assert c0_min >= 0.27 and c0_max > 0.70, (
        f"{asset_id}: COLOR_0 linear range [{c0_min:.4f}, {c0_max:.4f}] outside safe floor"
    )
    assert abs(mins[1] - FOOT_Z0) < 0.015, f"{asset_id}: buried footing min Y={mins[1]} != {FOOT_Z0}"
    assert 6.0 <= maxs[1] <= 7.8, f"{asset_id}: above-ground max Y={maxs[1]} outside 6.0..7.8"

    def check_dir(label: str, mat_filter: str | None, pred, axis: int, sign: float) -> None:
        hits = 0
        wrong = 0
        for mname, cen, fn in tris_data:
            if mat_filter is not None and mname != mat_filter:
                continue
            if not pred(cen):
                continue
            if abs(fn[axis]) < 0.55:
                continue
            if fn[axis] * sign > 0.55:
                hits += 1
            else:
                wrong += 1
        assert hits > 0 and wrong == 0, (
            f"{asset_id} normal check '{label}' FAILED (hits={hits}, wrong={wrong})"
        )

    # Blender (x, y, z) -> glTF (x, z, -y)
    check_dir("plinth_bottom", "Stone", lambda c: c[1] < -1.18, axis=1, sign=-1.0)
    check_dir("front_wood_outer", "Wood", lambda c: 0.8 < c[1] < 3.2 and abs(c[2] - CABIN_HY) < 0.01, axis=2, sign=1.0)
    check_dir("back_wood_outer", "Wood", lambda c: 0.8 < c[1] < 3.2 and abs(c[2] + CABIN_HY) < 0.01, axis=2, sign=-1.0)
    check_dir("roof_top_up", "Roof", lambda c: c[1] > 3.6 and -3.8 < c[0] < -2.2 and c[2] > 0.35, axis=1, sign=1.0)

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


def render_preview(house_obj: bpy.types.Object) -> str:
    """Render side-by-side Cycles preview:
    Left: Front-Right 3/4 (sagging roof, jagged front-right roof hole, crooked
          stovepipe, half-open door, broken shutters, leaning shutter on plinth,
          crooked front stoop & broken step, woodshed lean-to).
    Right: Back-Left 3/4 (half-collapsed woodshed & firewood, secondary back roof
          breach, boarded/shuttered back windows, buried -1.20 m stone foundation).
    """
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    placements = [
        (house_obj, -6.4, -34.0, "house_front34"),
        (house_obj, +6.4, 146.0, "house_back34"),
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

    # Translucent prairie ground plane at Z = 0.0 m so buried -1.20 m stone foundation reads clearly
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (28.0, 14.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("PrairieDatum", (0.52, 0.44, 0.24, 1.0), alpha=0.44))
    created.append(gplane)

    # Crisp white Z = 0 datum line along front edge
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -6.95, 0.0))
    dline = bpy.context.active_object
    dline.scale = (28.0, 0.055, 0.055)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95))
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
    scene.render.resolution_x = 1600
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
        bg.inputs[0].default_value = (0.55, 0.67, 0.78, 1.0)
        bg.inputs[1].default_value = 0.86

    # Warm prairie afternoon key sun from front-left-above
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.95, 0.85)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-28))

    # Cool sky fill from front-right so interior hall, roof rafters & woodshed stay legible
    bpy.ops.object.light_add(type="AREA", location=(10.0, -20.0, 8.0))
    fill = bpy.context.active_object
    fill.data.energy = 680.0
    fill.data.size = 18.0
    fill.data.color = (0.84, 0.91, 1.0)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.12
    height = span.z * 1.32
    visible_h = width * scene.render.resolution_y / scene.render.resolution_x
    if visible_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 160.0
    _aim_camera(
        cam,
        centre + Vector((0.0, -(span.y * 0.5 + 32.0), span.z * 0.94)),
        centre + Vector((0.0, 0.0, 0.15)),
    )
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 40
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            return out_path
        except Exception as exc:
            print(f"preview engine {eng} failed: {exc}", file=sys.stderr)
    raise RuntimeError("No preview render engine succeeded")


def main() -> None:
    tex_paths = generate_textures()
    obj = build_house(tex_paths)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path, ASSET_ID)
    print("VERIFIED:", json.dumps(stats, indent=2))
    render_preview(obj)


if __name__ == "__main__":
    main()
