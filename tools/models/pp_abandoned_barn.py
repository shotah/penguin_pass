# SPDX-License-Identifier: CC0-1.0
"""Run-Down Red Prairie Barn (`pp_abandoned_barn`) — Stage 1 Draft for Penguin Pass.

Authors `pp_abandoned_barn` in Blender 5.3 matching `docs/art-direction.md` and
`docs/blender-assets.md` for the Lonely Road route:

- Classic prairie gambrel barn (~9.6 m wide X = -4.8..+4.8, 7.2 m deep
  Y = -3.6..+3.6, front facing Blender -Y / glTF +Z) plus a side lean-to stall
  on +X (X = +4.8..+6.55).
- Tall heroic gambrel roof rising to Z ~ 8.65 m with a smooth -0.25 m central
  ridge sag and a projecting front hay-fork hood & hoist beam.
- Solid battered fieldstone foundation buried to Blender Z = -1.20 m
  (glTF Y = -1.20 m) so it never floats on slopes.
- Core abandonment features:
  1. Faded weathered barn-red vertical board siding paired with silvered-grey
     weathered wood framing and faded cream trim.
  2. Three unmistakable jagged roof holes (front-right +X gambrel slope,
     back-left -X gambrel slope, and +X side lean-to roof) with exposed
     continuous timber rafters & purlins and a solid enclosed dark shadowed
     interior loft/wall backing (no culled see-through sky voids).
  3. Wide-open front double barn doorway into a recessed shadowed interior bay:
     left barn door hangs crookedly ajar off its upper hinge; right barn door
     lies detached and slightly canted on the ground in front of the doorway
     with a buried skirt down to Z = -0.35 m.
  4. Upper hayloft opening with a crooked open left shutter, missing right
     shutter, and projecting hay-fork hood beam.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_abandoned_barn.py"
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

ASSET_ID = "pp_abandoned_barn"
FOOT_Z0 = -1.20
FALLEN_DOOR_SKIRT_Z0 = -0.60
PROP_SKIRT_Z0 = -0.50
STONE_BLOCK_W = 0.50
STONE_BLOCK_H = 0.28

MAT_STONE = 0
MAT_RED = 1
MAT_WOOD = 2
MAT_ROOF = 3
MAT_TRIM = 4

MAT_ORDER = ("Stone", "RedSiding", "Wood", "Roof", "Trim")


# ---------------------------------------------------------------------------
# Palette & colour helpers (sRGB <-> Linear)
# ---------------------------------------------------------------------------


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (((h >> 16) & 0xFF) / 255.0, ((h >> 8) & 0xFF) / 255.0, (h & 0xFF) / 255.0)


def srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def safe_srgb_col(r: float, g: float, b: float) -> tuple[float, float, float, float]:
    """Clamp sRGB vertex colour strictly to [0.56, 1.0] (linear COLOR_0 >= 0.275)."""
    return (
        max(0.56, clamp01(r)),
        max(0.56, clamp01(g)),
        max(0.56, clamp01(b)),
        1.0,
    )


def ao_col(v: float, cool: float = 0.0) -> tuple[float, float, float, float]:
    return safe_srgb_col(v - cool * 0.04, v - cool * 0.015, v + cool * 0.035)


# Interior cool slate-umber (applied onto weathered MAT_WOOD -> crisp shadowed graphic depth
# without crushing to black, while keeping painted sRGB COLOR_0 >= 0.58 / linear >= 0.296)
COL_INTERIOR_DARK = safe_srgb_col(0.59, 0.58, 0.64)
COL_INTERIOR_MID = safe_srgb_col(0.68, 0.67, 0.72)
COL_INTERIOR_FLOOR = safe_srgb_col(0.65, 0.62, 0.64)
COL_IRON_DARK = safe_srgb_col(0.58, 0.56, 0.57)
COL_IRON_LIGHT = safe_srgb_col(0.68, 0.62, 0.59)
COL_HAY_BOT = safe_srgb_col(0.80, 0.72, 0.58)
COL_HAY_TOP = safe_srgb_col(0.95, 0.85, 0.62)


# ---------------------------------------------------------------------------
# Deterministic periodic noise & 512x512 seamless matte painterly textures
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def _hash2(x: int, y: int, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def _vnoise(u: float, v: float, px: int, py: int, seed: float) -> float:
    x, y = u * px, v * py
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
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
    val, amp, norm = 0.0, 0.5, 0.0
    for o in range(octaves):
        val += amp * _vnoise(u, v, fx, fy, seed + o * 13.7)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def _clamp_luma(r: float, g: float, b: float, lo: float = 0.195, hi: float = 0.865) -> tuple[float, float, float]:
    r, g, b = clamp01(r), clamp01(g), clamp01(b)
    lum = srgb_lum((r, g, b))
    if lum < lo:
        k = lo / max(lum, 1e-4)
        r, g, b = clamp01(r * k), clamp01(g * k), clamp01(b * k)
    elif lum > hi:
        k = hi / max(lum, 1e-4)
        r, g, b = r * k, g * k, b * k
    return (r, g, b)


def _paint_png(filename: str, size: int, pixel_fn) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    img = bpy.data.images.new(filename, size, size, alpha=False)
    buf = [0.0] * (size * size * 4)
    min_lum, max_lum, sum_lum = 1.0, 0.0, 0.0
    for y in range(size):
        v = y / size
        for x in range(size):
            r, g, b = pixel_fn(x / size, v)
            r, g, b = clamp01(r), clamp01(g), clamp01(b)
            lum = srgb_lum((r, g, b))
            min_lum = min(min_lum, lum)
            max_lum = max(max_lum, lum)
            sum_lum += lum
            i = (y * size + x) * 4
            buf[i : i + 4] = (r, g, b, 1.0)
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
    print(f"wrote {path} (luma min={min_lum:.3f} avg={sum_lum / (size * size):.3f} max={max_lum:.3f})")
    return path


def generate_textures() -> dict[str, str]:
    """Generate five 512x512 seamless matte painterly textures (`abandoned_barn_*.png`)."""
    # 1) Weathered prairie fieldstone foundation
    base_stone = hex_srgb(0x88847C)
    row_cuts = (
        (0.00, 0.26, 0.52, 0.77, 1.00),
        (0.00, 0.19, 0.47, 0.72, 1.00),
        (0.00, 0.31, 0.58, 0.84, 1.00),
        (0.00, 0.22, 0.46, 0.75, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        vv = (v + (_fbm(u, v, 4, 4, 2, 3.1) - 0.5) * 0.020) % 1.0
        uu = (u + (_fbm(u, v, 4, 4, 2, 7.9) - 0.5) * 0.016) % 1.0
        row = int(vv * rows) % rows
        v_loc = (vv * rows) % 1.0
        cuts = row_cuts[row]
        col, u0, u1 = 0, 0.0, 1.0
        for ci in range(len(cuts) - 1):
            if cuts[ci] <= uu < cuts[ci + 1]:
                col, u0, u1 = ci, cuts[ci], cuts[ci + 1]
                break
        tone = 0.85 + 0.26 * _hash2(col, row, 2.3)
        warm = (_hash2(col + 17, row + 5, 6.1) - 0.5) * 0.065
        cool = (_hash2(col + 31, row + 13, 9.7) - 0.5) * 0.050
        grain = 0.91 + 0.12 * _fbm(u, v, 5, 5, 3, 5.4) + 0.04 * (_fbm(u, v, 12, 12, 2, 14.3) - 0.5)
        bevel = 1.0 + 0.065 * clamp01((v_loc - 0.80) / 0.14) - 0.065 * clamp01((0.16 - v_loc) / 0.12)
        m_fac = min(
            clamp01(min(v_loc, 1.0 - v_loc) / 0.058),
            clamp01(min(uu - u0, u1 - uu) * rows / 0.058),
        )
        ms = m_fac * m_fac * (3.0 - 2.0 * m_fac)
        sr = (base_stone[0] + warm - cool * 0.35) * tone * grain * bevel
        sg = (base_stone[1] + warm * 0.55) * tone * grain * bevel
        sb = (base_stone[2] + cool - warm * 0.30) * tone * grain * bevel
        r = 0.34 + (sr - 0.34) * ms
        g = 0.35 + (sg - 0.35) * ms
        b = 0.38 + (sb - 0.38) * ms
        return _clamp_luma(r, g, b, 0.21, 0.82)

    # 2) Heavily sun-bleached, chalky, faded old oxide barn-red vertical board siding
    #    Muted dusty terracotta/oxide red mixed with broad peeling patches of silvery-grey raw wood
    red_lo = hex_srgb(0x744B45)
    red_hi = hex_srgb(0x8B6056)
    bare_wood = hex_srgb(0x888177)
    silver_wood = hex_srgb(0x9C968B)

    def red_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 8
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 3, 11.7)
        h2 = _hash2(plank + 19, 7, 23.1)
        h3 = _hash2(plank + 41, 13, 37.9)
        h4 = _hash2(plank + 61, 17, 51.3)

        # Muted chalky dusty oxide-red per plank
        r0 = red_lo[0] + (red_hi[0] - red_lo[0]) * h1
        g0 = red_lo[1] + (red_hi[1] - red_lo[1]) * h1
        b0 = red_lo[2] + (red_hi[2] - red_lo[2]) * h1

        u_warp = (u + (_fbm(u, v, 4, 2, 2, 18.2) - 0.5) * 0.020) % 1.0
        grain = 0.89 + 0.17 * _fbm(u_warp, v, 24, 3, 3, 27.5)

        # Board-driven & vertical-streak peeling revealing sun-bleached silvery-grey raw timber
        # (avoids obvious repeating circular blotches across wide walls!)
        peel_v = _fbm(u_warp, v, 8, 2, 3, 44.1 + h2 * 13.0)
        peel_fine = _fbm(u_warp, v, 20, 4, 2, 62.7)
        edge_wear = clamp01((0.24 - min(u_loc, 1.0 - u_loc)) / 0.24) * 0.34
        # Per-plank wear varies strongly (some boards heavily weathered grey, others dusty chalky red)
        board_base_fade = 0.22 + 0.44 * h3
        streak_peel = clamp01((peel_v + 0.28 * (peel_fine - 0.5) - 0.44) * 2.1)
        peel = clamp01(board_base_fade * 0.65 + streak_peel * 0.42 + edge_wear)

        # Blend bare weathered wood tone (warm driftwood grey to sun-bleached silver)
        bw_r = bare_wood[0] + (silver_wood[0] - bare_wood[0]) * (0.3 + 0.6 * h4)
        bw_g = bare_wood[1] + (silver_wood[1] - bare_wood[1]) * (0.3 + 0.6 * h4)
        bw_b = bare_wood[2] + (silver_wood[2] - bare_wood[2]) * (0.3 + 0.6 * h4)

        r = r0 * (1.0 - peel) + bw_r * peel
        g = g0 * (1.0 - peel) + bw_g * peel
        b = b0 * (1.0 - peel) + bw_b * peel

        # Subtle vertical rain/water streaks & chalky sun-wash along V
        rain_streak = _fbm(u, v, 28, 2, 2, 77.4)
        chalk_wash = 0.94 + 0.10 * _fbm(u, v, 8, 3, 2, 88.9)
        streak_mul = 0.90 + 0.16 * rain_streak

        # Vertical plank edge shadow & subtle board bevel
        bevel = 1.0 + 0.055 * clamp01((u_loc - 0.84) / 0.12) - 0.055 * clamp01((0.16 - u_loc) / 0.12)
        seam = 0.64 + 0.36 * clamp01(min(u_loc, 1.0 - u_loc) / 0.072)
        sc = grain * bevel * seam * streak_mul * chalk_wash
        return _clamp_luma(r * sc, g * sc, b * sc, 0.21, 0.72)

    # 3) Silvered-grey weathered barn timber framing & rafters
    base_wood = hex_srgb(0x948C81)

    def wood_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 4
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 9, 5.3)
        h2 = _hash2(plank + 23, 4, 19.7)
        tone = 0.84 + 0.26 * h1
        warm = (h2 - 0.45) * 0.055
        u_warp = (u + (_fbm(u, v, 4, 2, 2, 31.4) - 0.5) * 0.035) % 1.0
        grain = 0.87 + 0.18 * _fbm(u_warp, v, 14, 2, 3, 42.8) + 0.05 * (_fbm(u_warp, v, 28, 4, 2, 55.2) - 0.5)
        bevel = 1.0 + 0.045 * clamp01((u_loc - 0.82) / 0.13) - 0.045 * clamp01((0.16 - u_loc) / 0.12)
        seam = 0.70 + 0.30 * clamp01(min(u_loc, 1.0 - u_loc) / 0.055)
        sc = tone * grain * bevel * seam
        r = (base_wood[0] + warm) * sc
        g = (base_wood[1] + warm * 0.55) * sc
        b = (base_wood[2] - warm * 0.35) * sc
        return _clamp_luma(r, g, b, 0.21, 0.80)

    # 4) Weathered prairie cedar shake / charcoal-driftwood roof shingles
    base_roof = hex_srgb(0x635E59)

    def roof_px(u: float, v: float) -> tuple[float, float, float]:
        rows, cols = 8, 8
        row = int(v * rows) % rows
        v_loc = (v * rows) % 1.0
        u_shift = (u + (0.45 / cols if row % 2 == 1 else 0.0)) % 1.0
        col = int(u_shift * cols) % cols
        u_loc = (u_shift * cols) % 1.0

        h_tone = _hash2(col, row, 14.1)
        h_tint = _hash2(col + 29, row + 11, 21.7)
        h_moss = _hash2(col + 47, row + 5, 33.3)

        tone = 0.84 + 0.32 * h_tone
        warm = (h_tint - 0.5) * 0.065
        grain = 0.90 + 0.14 * _fbm(u, v, 16, 4, 3, 71.2)

        # Overlap shadow at bottom butt of each shake course (v_loc near 0)
        if v_loc < 0.11:
            v_shade = 0.70 + 0.30 * (v_loc / 0.11)
        elif v_loc < 0.22:
            v_shade = 1.07 - 0.06 * ((v_loc - 0.11) / 0.11)
        else:
            v_shade = 1.01 - 0.09 * ((v_loc - 0.22) / 0.78)

        gap = min(u_loc, 1.0 - u_loc)
        seam = 0.76 + 0.24 * clamp01(gap / 0.065)

        sc = tone * grain * v_shade * seam
        r = (base_roof[0] + warm) * sc
        g = (base_roof[1] + warm * 0.55) * sc
        b = (base_roof[2] - warm * 0.20) * sc

        # Occasional dusty silver-lichen / warm rust-cedar shake variation
        if h_moss > 0.78:
            m = (h_moss - 0.78) * 1.15
            r = r * (1.0 - m) + 0.44 * m
            g = g * (1.0 - m) + 0.46 * m
            b = b * (1.0 - m) + 0.38 * m
        elif h_moss < 0.16:
            m = (0.16 - h_moss) * 1.10
            r = r * (1.0 - m) + 0.54 * m
            g = g * (1.0 - m) + 0.42 * m
            b = b * (1.0 - m) + 0.35 * m

        return _clamp_luma(r, g, b, 0.20, 0.68)

    # 5) Aged, peeling, sun-bleached off-white / weathered grey-tan trim (never fresh white!)
    base_trim = hex_srgb(0xADA69A)
    worn_trim_wood = hex_srgb(0x7B756C)

    def trim_px(u: float, v: float) -> tuple[float, float, float]:
        n1 = _fbm(u, v, 5, 4, 3, 81.1)
        n2 = _fbm(u, v, 16, 3, 3, 93.7)
        n3 = _fbm(u, v, 10, 10, 2, 107.3)
        # Broad peeling whitewash revealing weathered grey-tan raw timber & grain streaks
        wear = clamp01(0.22 + clamp01((n1 + 0.22 * (n3 - 0.5) - 0.44) * 3.0) * 0.65)
        grain = 0.88 + 0.18 * n2
        r = (base_trim[0] * (1.0 - wear) + worn_trim_wood[0] * wear) * grain
        g = (base_trim[1] * (1.0 - wear) + worn_trim_wood[1] * wear) * grain
        b = (base_trim[2] * (1.0 - wear) + worn_trim_wood[2] * wear) * grain
        return _clamp_luma(r, g, b, 0.28, 0.72)

    return {
        "stone": _paint_png("abandoned_barn_stone.png", 512, stone_px),
        "red": _paint_png("abandoned_barn_red.png", 512, red_px),
        "wood": _paint_png("abandoned_barn_wood.png", 512, wood_px),
        "roof": _paint_png("abandoned_barn_roof.png", 512, roof_px),
        "trim": _paint_png("abandoned_barn_trim.png", 512, trim_px),
    }


# ---------------------------------------------------------------------------
# Geometry primitives (strict outward CCW winding, world-aligned UVs, COLOR_0)
# ---------------------------------------------------------------------------


def _face_normal(pts: list[Vector]) -> Vector:
    n = (pts[1] - pts[0]).cross(pts[2] - pts[0])
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _stone_uv(p: Vector, n: Vector) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x / (STONE_BLOCK_W * 4.0), p.y / (STONE_BLOCK_W * 4.0))
    if ay >= ax:
        return (p.x / (STONE_BLOCK_W * 4.0), p.z / (STONE_BLOCK_H * 4.0))
    return (p.y / (STONE_BLOCK_W * 4.0), p.z / (STONE_BLOCK_H * 4.0))


def _board_uv(p: Vector, n: Vector, grain_axis: str = "z", tile_w: float = 1.25, tile_l: float = 2.40) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if grain_axis == "z":
        across, along = (p.x if ay >= ax else p.y), p.z
    elif grain_axis == "x":
        across, along = (p.z if ay >= az else p.y), p.x
    else:
        across, along = (p.z if ax >= az else p.x), p.y
    return (across / tile_w, along / tile_l)


def _auto_uv(p: Vector, n: Vector, material: int, grain_axis: str) -> tuple[float, float]:
    if material == MAT_STONE:
        return _stone_uv(p, n)
    if material == MAT_RED:
        return _board_uv(p, n, grain_axis, tile_w=2.15, tile_l=3.10)
    if material == MAT_WOOD:
        return _board_uv(p, n, grain_axis, tile_w=0.92, tile_l=1.80)
    if material == MAT_TRIM:
        return _board_uv(p, n, grain_axis, tile_w=1.20, tile_l=2.20)
    return _board_uv(p, n, grain_axis, tile_w=2.10, tile_l=2.10)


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
    smooth: bool = True,
) -> bmesh.types.BMFace | None:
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
        return None
    face.material_index = material
    face.smooth = smooth
    n = _face_normal(pts)

    for idx, (loop, p) in enumerate(zip(face.loops, pts)):
        loop[uv_layer].uv = uvs[idx] if uvs is not None else _auto_uv(p, n, material, grain_axis)
        loop[col_layer] = cols[idx]
    return face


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
    col_bot=(0.88, 0.88, 0.90, 1.0),
    col_top=(1.0, 1.0, 1.0, 1.0),
    grain_axis: str = "auto",
    skip_faces: tuple[str, ...] = (),
) -> None:
    if x1 - x0 <= 1e-6 or y1 - y0 <= 1e-6 or z1 - z0 <= 1e-6:
        return
    if grain_axis == "auto":
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        grain_axis = "z" if (dz >= dx and dz >= dy) else ("x" if dx >= dy else "y")

    c000, c100, c110, c010 = Vector((x0, y0, z0)), Vector((x1, y0, z0)), Vector((x1, y1, z0)), Vector((x0, y1, z0))
    c001, c101, c111, c011 = Vector((x0, y0, z1)), Vector((x1, y0, z1)), Vector((x1, y1, z1)), Vector((x0, y1, z1))
    faces = (
        ("-y", (c000, c100, c101, c001), Vector((0, -1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+x", (c100, c110, c111, c101), Vector((1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+y", (c110, c010, c011, c111), Vector((0, 1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("-x", (c010, c000, c001, c011), Vector((-1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+z", (c001, c101, c111, c011), Vector((0, 0, 1)), [col_top] * 4),
        ("-z", (c000, c010, c110, c100), Vector((0, 0, -1)), [col_bot] * 4),
    )
    for tag, pts, n, cols in faces:
        if tag not in skip_faces:
            add_face(bm, uv_layer, col_layer, pts, n, material, cols, grain_axis)


def add_transformed_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    xform: Matrix,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    material: int,
    col_bot,
    col_top,
    grain_axis: str = "z",
    skip_faces: tuple[str, ...] = (),
) -> None:
    """Box built in local space (with local UVs) and transformed cleanly into world space."""
    if x1 - x0 <= 1e-6 or y1 - y0 <= 1e-6 or z1 - z0 <= 1e-6:
        return
    rot = xform.to_3x3()
    c000, c100, c110, c010 = Vector((x0, y0, z0)), Vector((x1, y0, z0)), Vector((x1, y1, z0)), Vector((x0, y1, z0))
    c001, c101, c111, c011 = Vector((x0, y0, z1)), Vector((x1, y0, z1)), Vector((x1, y1, z1)), Vector((x0, y1, z1))
    faces = (
        ("-y", (c000, c100, c101, c001), Vector((0, -1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+x", (c100, c110, c111, c101), Vector((1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+y", (c110, c010, c011, c111), Vector((0, 1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("-x", (c010, c000, c001, c011), Vector((-1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+z", (c001, c101, c111, c011), Vector((0, 0, 1)), [col_top] * 4),
        ("-z", (c000, c010, c110, c100), Vector((0, 0, -1)), [col_bot] * 4),
    )
    for tag, lpts, ln, cols in faces:
        if tag in skip_faces:
            continue
        wpts = [xform @ p for p in lpts]
        wn = (rot @ ln).normalized()
        uvs = [_auto_uv(p, ln, material, grain_axis) for p in lpts]
        add_face(bm, uv_layer, col_layer, wpts, wn, material, cols, grain_axis, explicit_uvs=uvs)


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
    col_bot,
    col_top,
    cap_bottom: bool = False,
    cap_top: bool = False,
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
        add_face(bm, uv_layer, col_layer, quad, n, material, [col_bot, col_bot, col_top, col_top])
    if cap_top:
        add_face(bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), Vector((0, 0, 1)), material, [col_top] * 4)
    if cap_bottom:
        add_face(bm, uv_layer, col_layer, (b[0], b[3], b[2], b[1]), Vector((0, 0, -1)), material, [col_bot] * 4)


def add_beam(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    w_perp: float,
    w_thick: float,
    plane: str,
    material: int,
    col0,
    col1,
    cap_ends: bool = True,
) -> None:
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    d = axis / length
    if plane == "xz":
        perp = Vector((-d.z, 0.0, d.x)).normalized() * (w_perp * 0.5)
        thick = Vector((0.0, w_thick * 0.5, 0.0))
    elif plane == "yz":
        perp = Vector((0.0, -d.z, d.y)).normalized() * (w_perp * 0.5)
        thick = Vector((w_thick * 0.5, 0.0, 0.0))
    else:
        perp = Vector((-d.y, d.x, 0.0)).normalized() * (w_perp * 0.5)
        thick = Vector((0.0, 0.0, w_thick * 0.5))
    b = [p0 - perp - thick, p0 + perp - thick, p0 + perp + thick, p0 - perp + thick]
    t = [p1 - perp - thick, p1 + perp - thick, p1 + perp + thick, p1 - perp + thick]
    centre = (p0 + p1) * 0.5
    pn, tn = perp.normalized(), thick.normalized()

    def uv_fn(p: Vector) -> tuple[float, float]:
        rel = p - p0
        return ((rel.dot(pn) + rel.dot(tn)) / 0.92, rel.dot(d) / 1.80)

    for i in range(4):
        j = (i + 1) % 4
        quad = (b[i], b[j], t[j], t[i])
        mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
        out_hint = mid - centre
        out_hint -= d * out_hint.dot(d)
        add_face(
            bm, uv_layer, col_layer, quad, out_hint, material,
            [col0, col0, col1, col1], explicit_uvs=[uv_fn(q) for q in quad],
        )
    if cap_ends:
        add_face(bm, uv_layer, col_layer, (b[0], b[3], b[2], b[1]), -d, material, [col0] * 4)
        add_face(bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), d, material, [col1] * 4)


def add_cylinder(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    xform: Matrix,
    radius: float,
    z0: float,
    z1: float,
    segs: int,
    material: int,
    col_bot,
    col_top,
    cap_bot: bool = True,
    cap_top: bool = True,
) -> None:
    """Smooth-shaded cylinder in local space (axis along local Z) transformed by xform."""
    rot = xform.to_3x3()
    ring_b = [bm.verts.new(xform @ Vector((radius * math.cos(2.0 * math.pi * i / segs), radius * math.sin(2.0 * math.pi * i / segs), z0))) for i in range(segs)]
    ring_t = [bm.verts.new(xform @ Vector((radius * math.cos(2.0 * math.pi * i / segs), radius * math.sin(2.0 * math.pi * i / segs), z1))) for i in range(segs)]
    for i in range(segs):
        j = (i + 1) % segs
        verts = [ring_b[i], ring_b[j], ring_t[j], ring_t[i]]
        ang = 2.0 * math.pi * (i + 0.5) / segs
        n_exp = (rot @ Vector((math.cos(ang), math.sin(ang), 0.0))).normalized()
        if _face_normal([v.co for v in verts]).dot(n_exp) < 0.0:
            verts.reverse()
        f = bm.faces.new(verts)
        f.material_index = material
        f.smooth = True
        u0, u1 = i / segs, (i + 1) / segs
        uvs = [(u0, 0.0), (u1, 0.0), (u1, 1.0), (u0, 1.0)]
        cols = [col_bot, col_bot, col_top, col_top]
        for lp, uvp, cp in zip(f.loops, uvs, cols):
            lp[uv_layer].uv = uvp
            lp[col_layer] = cp
    if cap_top:
        pts = [xform @ Vector((radius * math.cos(2.0 * math.pi * i / segs), radius * math.sin(2.0 * math.pi * i / segs), z1)) for i in range(segs)]
        add_face(bm, uv_layer, col_layer, pts, (rot @ Vector((0, 0, 1))).normalized(), material, [col_top] * segs)
    if cap_bot:
        pts = [xform @ Vector((radius * math.cos(2.0 * math.pi * i / segs), radius * math.sin(2.0 * math.pi * i / segs), z0)) for i in reversed(range(segs))]
        add_face(bm, uv_layer, col_layer, pts, (rot @ Vector((0, 0, -1))).normalized(), material, [col_bot] * segs)


def add_barn_door_leaf(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    xform: Matrix,
    w: float,
    h: float,
    t: float = 0.09,
    hinge_side: str = "left",
    broken_corner: bool = False,
    torn_lower_hinge: bool = False,
    torn_both_hinges: bool = False,
) -> None:
    """Build a red vertical-plank barn door leaf in local space:
    X in [0..w] (left-hinged) or [-w..0] (right-hinged), Y in [-t..0] (outer face -Y), Z in [0..h].
    Includes bold 3D rusted iron strap hinges, raised bolt heads, and barn-door pull handle.
    """
    x0, x1 = (0.0, w) if hinge_side == "left" else (-w, 0.0)
    c_rb, c_rt = ao_col(0.82, 0.05), ao_col(0.98, 0.01)
    c_tr_b, c_tr_t = ao_col(0.80, 0.05), ao_col(0.95, 0.01)
    c_wb, c_wt = ao_col(0.78, 0.06), ao_col(0.93, 0.02)

    # Main vertical red plank door slab (both outer -Y and inner +Y faces solid!)
    add_transformed_box(bm, uv_layer, col_layer, xform, x0, x1, -t * 0.65, 0.0, 0.0, h, MAT_RED, c_rb, c_rt, "z")

    # Outer aged perimeter stiles & rails + bold classic barn X-brace
    bw = 0.14
    y_trim_out = -t * 1.15
    y_trim_in = -t * 0.55
    add_transformed_box(bm, uv_layer, col_layer, xform, x0, x0 + bw, y_trim_out, y_trim_in, 0.0, h, MAT_TRIM, c_tr_b, c_tr_t, "z", skip_faces=("+y",))
    add_transformed_box(bm, uv_layer, col_layer, xform, x1 - bw, x1, y_trim_out, y_trim_in, 0.0, h, MAT_TRIM, c_tr_b, c_tr_t, "z", skip_faces=("+y",))
    for rz0, rz1 in ((0.0, bw), (h * 0.48, h * 0.48 + bw), (h - bw, h)):
        add_transformed_box(bm, uv_layer, col_layer, xform, x0 + bw * 0.8, x1 - bw * 0.8, y_trim_out, y_trim_in, rz0, rz1, MAT_TRIM, c_tr_b, c_tr_t, "x", skip_faces=("+y",))

    # Bold diagonal X-braces on lower & upper panels (weathered trim)
    y_br = -t * 0.90
    for bz0, bz1 in ((bw, h * 0.48), (h * 0.48 + bw, h - bw)):
        _add_oriented_brace(bm, uv_layer, col_layer, xform, Vector((x0 + bw, y_br, bz0 + 0.04)), Vector((x1 - bw, y_br, bz1 - 0.04)), 0.12, 0.05, MAT_TRIM, c_tr_b, c_tr_t)
        if not (broken_corner and bz0 > h * 0.4):
            _add_oriented_brace(bm, uv_layer, col_layer, xform, Vector((x1 - bw, y_br, bz0 + 0.04)), Vector((x0 + bw, y_br, bz1 - 0.04)), 0.12, 0.05, MAT_TRIM, c_tr_b, c_tr_t)

    # Inner weathered timber back battens so even the back face reads richly if viewed obliquely
    for rz0, rz1 in ((0.18, 0.30), (h * 0.50, h * 0.50 + 0.12), (h - 0.30, h - 0.18)):
        add_transformed_box(bm, uv_layer, col_layer, xform, x0 + 0.06, x1 - 0.06, -0.01, 0.05, rz0, rz1, MAT_WOOD, c_wb, c_wt, "x")

    # Bold 3D rusted iron strap hinges with butt plates, raised bolt heads & bent/ripped hinge storytelling!
    s_sign = 1.0 if hinge_side == "left" else -1.0
    x_edge = x0 if hinge_side == "left" else x1
    for idx_h, hz in enumerate((0.28, h - 0.28)):
        is_bent = torn_both_hinges or (torn_lower_hinge and idx_h == 0)
        if is_bent:
            # Bent/ripped iron strap twisted outward off the stile edge!
            bend_yaw = s_sign * (18.0 if idx_h == 0 else -14.0)
            bend_roll = 11.0 if idx_h == 0 else -9.0
            h_xf = (
                xform
                @ Matrix.Translation(Vector((x_edge + s_sign * 0.18, y_trim_out - 0.01, hz)))
                @ Euler((math.radians(8.0), math.radians(bend_roll), math.radians(bend_yaw)), "XYZ").to_matrix().to_4x4()
            )
            sx0, sx1 = (-0.28, 0.54) if hinge_side == "left" else (-0.54, 0.28)
            add_transformed_box(bm, uv_layer, col_layer, h_xf, sx0, sx1, -0.028, 0.018, -0.052, 0.052, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "x")
            for bx in (sx0 + 0.14, 0.0, sx1 - 0.14):
                add_transformed_box(bm, uv_layer, col_layer, h_xf, bx - 0.025, bx + 0.025, -0.048, -0.022, -0.025, 0.025, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "z")
        else:
            hx0, hx1 = (x0 - 0.05, x0 + 0.74) if hinge_side == "left" else (x1 - 0.74, x1 + 0.05)
            # Flared hinge butt knuckle & main strap
            add_transformed_box(bm, uv_layer, col_layer, xform, x_edge - 0.05, x_edge + 0.05, y_trim_out - 0.04, y_trim_out + 0.02, hz - 0.085, hz + 0.085, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "z")
            add_transformed_box(bm, uv_layer, col_layer, xform, hx0, hx1, y_trim_out - 0.032, y_trim_out + 0.015, hz - 0.052, hz + 0.052, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "x")
            # 3 raised 3D rusted iron bolt heads along the strap
            for frac in (0.24, 0.56, 0.84):
                bx = hx0 + (hx1 - hx0) * frac
                add_transformed_box(bm, uv_layer, col_layer, xform, bx - 0.024, bx + 0.024, y_trim_out - 0.052, y_trim_out - 0.026, hz - 0.024, hz + 0.024, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "z")

    # Rusted iron barn-door pull handle & latch plate on the meeting stile
    x_lat = (x1 - 0.14) if hinge_side == "left" else (x0 + 0.14)
    z_lat = h * 0.48 + 0.07
    add_transformed_box(bm, uv_layer, col_layer, xform, x_lat - 0.04, x_lat + 0.04, y_trim_out - 0.03, y_trim_out + 0.01, z_lat - 0.18, z_lat + 0.18, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "z")
    add_transformed_box(bm, uv_layer, col_layer, xform, x_lat - 0.025, x_lat + 0.025, y_trim_out - 0.10, y_trim_out - 0.025, z_lat - 0.12, z_lat - 0.07, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "y")
    add_transformed_box(bm, uv_layer, col_layer, xform, x_lat - 0.025, x_lat + 0.025, y_trim_out - 0.10, y_trim_out - 0.025, z_lat + 0.07, z_lat + 0.12, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "y")
    add_transformed_box(bm, uv_layer, col_layer, xform, x_lat - 0.025, x_lat + 0.025, y_trim_out - 0.105, y_trim_out - 0.065, z_lat - 0.12, z_lat + 0.12, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "z")


def _add_oriented_brace(
    bm, uv_layer, col_layer, xform: Matrix,
    lp0: Vector, lp1: Vector, width: float, thick: float,
    material: int, col0, col1,
) -> None:
    """Diagonal brace in local X-Z plane transformed by xform."""
    d = lp1 - lp0
    length = d.length
    if length < 1e-5:
        return
    u = d / length
    perp = Vector((-u.z, 0.0, u.x)) * (width * 0.5)
    th = Vector((0.0, thick * 0.5, 0.0))
    lb = [lp0 - perp - th, lp0 + perp - th, lp0 + perp + th, lp0 - perp + th]
    lt = [lp1 - perp - th, lp1 + perp - th, lp1 + perp + th, lp1 - perp + th]
    rot = xform.to_3x3()
    l_centre = (lp0 + lp1) * 0.5
    pn, tn = perp.normalized(), th.normalized()

    def uv_fn(lp: Vector) -> tuple[float, float]:
        rel = lp - lp0
        return ((rel.dot(pn) + rel.dot(tn)) / 1.10, rel.dot(u) / 2.0)

    for i in range(4):
        j = (i + 1) % 4
        lquad = (lb[i], lb[j], lt[j], lt[i])
        lmid = (lb[i] + lb[j] + lt[j] + lt[i]) * 0.25
        lhint = lmid - l_centre
        lhint -= u * lhint.dot(u)
        wquad = [xform @ q for q in lquad]
        whint = (rot @ lhint).normalized()
        add_face(bm, uv_layer, col_layer, wquad, whint, material, [col0, col0, col1, col1], explicit_uvs=[uv_fn(q) for q in lquad])
    add_face(bm, uv_layer, col_layer, [xform @ q for q in (lb[0], lb[3], lb[2], lb[1])], (rot @ (-u)).normalized(), material, [col0] * 4)
    add_face(bm, uv_layer, col_layer, [xform @ q for q in (lt[0], lt[1], lt[2], lt[3])], (rot @ u).normalized(), material, [col1] * 4)


# ---------------------------------------------------------------------------
# Gambrel Roof Surface Model (with central -0.25 m ridge sag + jagged holes)
# ---------------------------------------------------------------------------

BARN_HX = 4.80
BARN_HY = 3.60
ROOF_EY = 4.24         # Gable overhang along Y
Z_WALL_EAVE = 4.10
X_KNUCKLE = 2.85
Z_KNUCKLE_END = 7.35
Z_RIDGE_END = 8.65
RIDGE_SAG = 0.25       # Noticeable -0.25 m central ridge sag
KNUCKLE_SAG = 0.14
EAVE_SAG = 0.04
X_EAVE_OVER = 5.32
Z_EAVE_OVER_END = 3.42
ROOF_THICK = 0.22


def sag_factor(y: float) -> float:
    """Smooth 1.0 at Y=0 dropping smoothly to 0.0 at gable overhangs Y=+-ROOF_EY."""
    t = clamp01(abs(y) / ROOF_EY)
    # Cosine bell: 1 at center, 0 at ends
    c = math.cos(t * math.pi * 0.5)
    return c * c


def gambrel_profile_pt(side: float, s_idx: int, ns_upper: int, ns_lower: int, y: float) -> Vector:
    """Outer roof surface point on `side` (-1 for -X, +1 for +X).
    s_idx runs 0 (ridge) -> ns_upper (knuckle) -> ns_upper + ns_lower (wall eave) -> +1 (eave overhang).
    """
    sf = sag_factor(y)
    zr = Z_RIDGE_END - RIDGE_SAG * sf
    zk = Z_KNUCKLE_END - KNUCKLE_SAG * sf
    zw = Z_WALL_EAVE - EAVE_SAG * sf
    zo = Z_EAVE_OVER_END - EAVE_SAG * sf

    if s_idx <= ns_upper:
        u = s_idx / ns_upper
        x = side * (X_KNUCKLE * u)
        z = zr + (zk - zr) * u
    elif s_idx <= ns_upper + ns_lower:
        u = (s_idx - ns_upper) / ns_lower
        x = side * (X_KNUCKLE + (BARN_HX - X_KNUCKLE) * u)
        z = zk + (zw - zk) * u
    else:
        # Sprocketed overhanging eave
        x = side * X_EAVE_OVER
        z = zo
    return Vector((x, y, z))


def gambrel_slope_normal(side: float, s_idx: int, ns_upper: int, ns_lower: int) -> Vector:
    if s_idx < ns_upper:
        dx, dz = X_KNUCKLE, Z_KNUCKLE_END - Z_RIDGE_END
    elif s_idx < ns_upper + ns_lower:
        dx, dz = BARN_HX - X_KNUCKLE, Z_WALL_EAVE - Z_KNUCKLE_END
    else:
        dx, dz = X_EAVE_OVER - BARN_HX, Z_EAVE_OVER_END - Z_WALL_EAVE
    # Outward normal in X-Z plane
    return Vector((side * (-dz), 0.0, dx)).normalized()


def gambrel_vertex_normal(side: float, s_idx: int, ns_upper: int, ns_lower: int) -> Vector:
    if s_idx == 0:
        return Vector((0.0, 0.0, 1.0))
    if s_idx == ns_upper:
        return (
            gambrel_slope_normal(side, ns_upper - 1, ns_upper, ns_lower)
            + gambrel_slope_normal(side, ns_upper, ns_upper, ns_lower)
        ).normalized()
    if s_idx == ns_upper + ns_lower:
        return (
            gambrel_slope_normal(side, ns_upper + ns_lower - 1, ns_upper, ns_lower)
            + gambrel_slope_normal(side, ns_upper + ns_lower, ns_upper, ns_lower)
        ).normalized()
    return gambrel_slope_normal(side, min(s_idx, ns_upper + ns_lower), ns_upper, ns_lower)


def add_sagged_gambrel_roof_with_holes(
    bm, uv_layer, col_layer,
    holes_right: set[tuple[int, int]],
    holes_left: set[tuple[int, int]],
) -> None:
    """Build the sagged gambrel roof with jagged holes, real slab thickness,
    exposed continuous rafters/purlins, ridge beam, bargeboards, and front hay-fork hood."""
    ny = 12
    ns_upper = 4
    ns_lower = 5
    ns_tot = ns_upper + ns_lower + 1  # +1 for overhanging eave strip
    ys = [-ROOF_EY + (2.0 * ROOF_EY) * (i / ny) for i in range(ny + 1)]

    c_rf_e = ao_col(0.88, 0.06)
    c_rf_p = ao_col(1.00, 0.0)
    c_wd_b = ao_col(0.76, 0.08)
    c_wd_t = ao_col(0.92, 0.03)
    c_edge = ao_col(0.72, 0.07)
    c_tr_b = ao_col(0.84, 0.04)
    c_tr_t = ao_col(0.97, 0.0)

    # Precompute slope distance for clean seamless shingle UVs
    s_dist = [0.0]
    for s in range(ns_tot):
        p0 = gambrel_profile_pt(1.0, s, ns_upper, ns_lower, ROOF_EY)
        p1 = gambrel_profile_pt(1.0, s + 1, ns_upper, ns_lower, ROOF_EY)
        s_dist.append(s_dist[-1] + (p1 - p0).length)
    s_max = s_dist[-1]

    for side, holes in ((1.0, holes_right), (-1.0, holes_left)):
        # Build vertex grids (top & bottom) with deterministic jagged jitter on hole-border vertices
        top_grid: list[list[Vector]] = []
        bot_grid: list[list[Vector]] = []
        for iy in range(ny + 1):
            t_row, b_row = [], []
            for is_ in range(ns_tot + 1):
                pt = gambrel_profile_pt(side, is_, ns_upper, ns_lower, ys[iy])
                vn = gambrel_vertex_normal(side, is_, ns_upper, ns_lower)

                # If this vertex lies strictly on a hole boundary (not outer roof rim or ridge),
                # jitter slightly along Y to create snapped/jagged roof deck edges!
                if 0 < iy < ny and 0 < is_ < ns_tot:
                    adj_cells = (
                        (iy - 1, is_ - 1), (iy - 1, is_),
                        (iy, is_ - 1), (iy, is_),
                    )
                    n_hole = sum(1 for c in adj_cells if c in holes)
                    if 0 < n_hole < 4:
                        jy = (_hash2(iy + (17 if side > 0 else 53), is_ * 7, 12.3) - 0.5) * 0.24
                        pt = gambrel_profile_pt(side, is_, ns_upper, ns_lower, ys[iy] + jy)

                t_row.append(pt)
                b_row.append(pt - vn * ROOF_THICK)
            top_grid.append(t_row)
            bot_grid.append(b_row)

        # Create shared BMesh vertices for smooth sag across outer & inner roof planes
        top_bmv = [[bm.verts.new(top_grid[iy][is_]) for is_ in range(ns_tot + 1)] for iy in range(ny + 1)]
        bot_bmv = [[bm.verts.new(bot_grid[iy][is_]) for is_ in range(ns_tot + 1)] for iy in range(ny + 1)]

        def roof_uv(iy: int, is_: int) -> tuple[float, float]:
            # U runs along Y (ridge direction), V increases up-slope from eave to ridge
            return ((top_grid[iy][is_].y + ROOF_EY) / 2.20, (s_max - s_dist[is_]) / 2.15)

        def cell_color(is_: int):
            f = 1.0 - (is_ / ns_tot)
            return safe_srgb_col(
                c_rf_e[0] + (c_rf_p[0] - c_rf_e[0]) * f,
                c_rf_e[1] + (c_rf_p[1] - c_rf_e[1]) * f,
                c_rf_e[2] + (c_rf_p[2] - c_rf_e[2]) * f,
            )

        for iy in range(ny):
            for is_ in range(ns_tot):
                if (iy, is_) in holes:
                    continue
                n_out = gambrel_slope_normal(side, is_, ns_upper, ns_lower)

                # Outer roof quad (shared vertices -> smooth sag along Y!)
                t_verts = [top_bmv[iy][is_], top_bmv[iy + 1][is_], top_bmv[iy + 1][is_ + 1], top_bmv[iy][is_ + 1]]
                t_pts = [v.co for v in t_verts]
                t_uvs = [roof_uv(iy, is_), roof_uv(iy + 1, is_), roof_uv(iy + 1, is_ + 1), roof_uv(iy, is_ + 1)]
                t_cols = [cell_color(is_), cell_color(is_), cell_color(is_ + 1), cell_color(is_ + 1)]
                if _face_normal(t_pts).dot(n_out) < 0.0:
                    t_verts.reverse()
                    t_uvs.reverse()
                    t_cols.reverse()
                f_top = bm.faces.new(t_verts)
                f_top.material_index = MAT_ROOF
                f_top.smooth = True
                for loop, uvp, cp in zip(f_top.loops, t_uvs, t_cols):
                    loop[uv_layer].uv = uvp
                    loop[col_layer] = cp

                # Inner underside wood sheathing quad
                b_verts = [bot_bmv[iy][is_], bot_bmv[iy][is_ + 1], bot_bmv[iy + 1][is_ + 1], bot_bmv[iy + 1][is_]]
                b_pts = [v.co for v in b_verts]
                b_cols = [c_wd_b] * 4
                if _face_normal(b_pts).dot(-n_out) < 0.0:
                    b_verts.reverse()
                f_bot = bm.faces.new(b_verts)
                f_bot.material_index = MAT_WOOD
                f_bot.smooth = True
                for loop, v in zip(f_bot.loops, b_verts):
                    loop[uv_layer].uv = (v.co.y / 1.4, (s_max - s_dist[is_]) / 1.8)
                    loop[col_layer] = c_wd_b

                # Close slab thickness on every exposed boundary or jagged hole edge!
                # Skip front (-Y) bargeboard on iy==0, is_<2 because the projecting hay-fork hood flows seamlessly out there!
                skip_hood_seam = (iy == 0 and is_ < 2)
                edges_spec = (
                    ((iy == 0 and not skip_hood_seam) or (iy - 1, is_) in holes, (bot_grid[iy][is_], bot_grid[iy][is_ + 1], top_grid[iy][is_ + 1], top_grid[iy][is_]), Vector((0.0, -1.0, 0.0)), iy == 0),
                    (iy == ny - 1 or (iy + 1, is_) in holes, (bot_grid[iy + 1][is_ + 1], bot_grid[iy + 1][is_], top_grid[iy + 1][is_], top_grid[iy + 1][is_ + 1]), Vector((0.0, 1.0, 0.0)), iy == ny - 1),
                    (is_ > 0 and (iy, is_ - 1) in holes, (bot_grid[iy + 1][is_], bot_grid[iy][is_], top_grid[iy][is_], top_grid[iy + 1][is_]), Vector((-side, 0.0, 0.6)), False),
                    (is_ == ns_tot - 1 or (iy, is_ + 1) in holes, (bot_grid[iy][is_ + 1], bot_grid[iy + 1][is_ + 1], top_grid[iy + 1][is_ + 1], top_grid[iy][is_ + 1]), Vector((side, 0.0, -0.6)), is_ == ns_tot - 1),
                )
                for need_wall, quad, exp_n, is_outer_trim in edges_spec:
                    if need_wall:
                        mat_e = MAT_TRIM if is_outer_trim else MAT_WOOD
                        col_e0 = c_tr_b if is_outer_trim else c_edge
                        col_e1 = c_tr_t if is_outer_trim else c_wd_t
                        add_face(bm, uv_layer, col_layer, quad, exp_n, mat_e, [col_e0, col_e0, col_e1, col_e1], "y")

        # Mark hard crease along gambrel knuckle and eave flare so each slope plane reads crisp
        for iy in range(ny):
            for knuckle_s in (ns_upper, ns_upper + ns_lower):
                v0, v1 = top_bmv[iy][knuckle_s], top_bmv[iy + 1][knuckle_s]
                e = bm.edges.get((v0, v1))
                if e is not None:
                    e.smooth = False

    # Sagged weathered ridge cap along Y with 2 broken/missing ridge-cap shingle gaps & lifted canted pieces!
    chw = 0.17
    missing_ridge = {4, 8}
    for iy in range(ny):
        if iy in missing_ridge:
            continue
        y0, y1 = ys[iy], ys[iy + 1]
        zr0 = Z_RIDGE_END - RIDGE_SAG * sag_factor(y0)
        zr1 = Z_RIDGE_END - RIDGE_SAG * sag_factor(y1)
        # Slightly cant/lift the broken ridge pieces bordering the missing gaps!
        lift0 = 0.05 if (iy - 1) in missing_ridge else 0.0
        lift1 = 0.05 if (iy + 1) in missing_ridge else 0.0
        ct0, ct1 = zr0 + 0.10 + lift0, zr1 + 0.10 + lift1
        cs0, cs1 = zr0 - 0.07 + lift0 * 0.6, zr1 - 0.07 + lift1 * 0.6
        add_face(bm, uv_layer, col_layer, ((chw, y0, cs0), (chw, y1, cs1), (0.0, y1, ct1), (0.0, y0, ct0)), (1.0, 0.0, 1.0), MAT_ROOF, [c_rf_e, c_rf_e, c_rf_p, c_rf_p], "y")
        add_face(bm, uv_layer, col_layer, ((-chw, y1, cs1), (-chw, y0, cs0), (0.0, y0, ct0), (0.0, y1, ct1)), (-1.0, 0.0, 1.0), MAT_ROOF, [c_rf_e, c_rf_e, c_rf_p, c_rf_p], "y")
        # Cap exposed broken ends adjacent to missing ridge segments
        if (iy - 1) in missing_ridge:
            add_face(bm, uv_layer, col_layer, ((-chw, y0, cs0), (chw, y0, cs0), (0.0, y0, ct0)), (0.0, -1.0, 0.0), MAT_WOOD, [c_wd_b, c_wd_b, c_wd_t])
        if (iy + 1) in missing_ridge:
            add_face(bm, uv_layer, col_layer, ((chw, y1, cs1), (-chw, y1, cs1), (0.0, y1, ct1)), (0.0, 1.0, 0.0), MAT_WOOD, [c_wd_b, c_wd_b, c_wd_t])
    zr_back = Z_RIDGE_END - RIDGE_SAG * sag_factor(ROOF_EY)
    add_face(bm, uv_layer, col_layer, ((-chw, ROOF_EY, zr_back - 0.07), (chw, ROOF_EY, zr_back - 0.07), (0.0, ROOF_EY, zr_back + 0.10)), (0.0, 1.0, 0.0), MAT_ROOF, [c_rf_e, c_rf_e, c_rf_p])

    # Exposed continuous timber rafters (bent gambrel trusses) & purlins spanning across the roof holes!
    # Includes 2 crooked/snapped rafters right inside the front-right & back-left roof holes for authentic decay!
    c_raf_b, c_raf_t = ao_col(0.76, 0.07), ao_col(0.92, 0.02)
    rafter_ys = [-3.35, -2.42, -1.48, -0.54, 0.40, 1.34, 2.28, 3.22]
    for r_idx, ry in enumerate(rafter_ys):
        sf = sag_factor(ry)
        p_ridge = Vector((0.0, ry, Z_RIDGE_END - RIDGE_SAG * sf - ROOF_THICK - 0.07))
        for side in (-1.0, 1.0):
            p_knuck = Vector((side * (X_KNUCKLE - 0.06), ry, Z_KNUCKLE_END - KNUCKLE_SAG * sf - ROOF_THICK - 0.08))
            p_eave = Vector((side * (BARN_HX - 0.06), ry, Z_WALL_EAVE - EAVE_SAG * sf - ROOF_THICK - 0.06))
            if side > 0 and r_idx == 2:
                # Snapped lower-slope rafter in front-right (+X) hole: upper crooked dangling stub + jagged lower stub
                p_knuck.z -= 0.12
                add_beam(bm, uv_layer, col_layer, p_ridge, p_knuck, 0.15, 0.11, "xz", MAT_WOOD, c_raf_b, c_raf_t)
                p_snap_hi = p_knuck.lerp(p_eave, 0.44) + Vector((-0.18, 0.06, -0.22))
                p_snap_lo = p_knuck.lerp(p_eave, 0.68) + Vector((-0.05, -0.04, -0.06))
                add_beam(bm, uv_layer, col_layer, p_knuck, p_snap_hi, 0.14, 0.11, "xz", MAT_WOOD, c_raf_b, c_raf_t)
                add_beam(bm, uv_layer, col_layer, p_snap_lo, p_eave, 0.14, 0.11, "xz", MAT_WOOD, c_raf_b, c_raf_t)
            elif side < 0 and r_idx == 5:
                # Snapped upper-to-knuckle rafter in back-left (-X) hole: crooked inward break at knuckle!
                p_break = p_ridge.lerp(p_knuck, 0.62) + Vector((0.14, -0.05, -0.24))
                p_k_drop = p_knuck + Vector((0.16, 0.06, -0.18))
                add_beam(bm, uv_layer, col_layer, p_ridge, p_break, 0.14, 0.11, "xz", MAT_WOOD, c_raf_b, c_raf_t)
                add_beam(bm, uv_layer, col_layer, p_k_drop, p_eave, 0.14, 0.11, "xz", MAT_WOOD, c_raf_b, c_raf_t)
            else:
                add_beam(bm, uv_layer, col_layer, p_ridge, p_knuck, 0.15, 0.11, "xz", MAT_WOOD, c_raf_b, c_raf_t)
                add_beam(bm, uv_layer, col_layer, p_knuck, p_eave, 0.15, 0.11, "xz", MAT_WOOD, c_raf_b, c_raf_t)

    # Continuous longitudinal timber ridge beam + purlins spanning cleanly across every roof hole!
    for p_side, p_s in ((0.0, 0), (1.0, 2), (1.0, 4), (1.0, 6), (-1.0, 2), (-1.0, 4), (-1.0, 6)):
        for iy in range(ny):
            y0, y1 = ys[iy], ys[iy + 1]
            if p_side == 0.0:
                q0 = Vector((0.0, y0, Z_RIDGE_END - RIDGE_SAG * sag_factor(y0) - ROOF_THICK - 0.12))
                q1 = Vector((0.0, y1, Z_RIDGE_END - RIDGE_SAG * sag_factor(y1) - ROOF_THICK - 0.12))
                w_p, w_t = 0.18, 0.16
            else:
                vn = gambrel_vertex_normal(p_side, p_s, ns_upper, ns_lower)
                q0 = gambrel_profile_pt(p_side, p_s, ns_upper, ns_lower, y0) - vn * (ROOF_THICK + 0.05)
                q1 = gambrel_profile_pt(p_side, p_s, ns_upper, ns_lower, y1) - vn * (ROOF_THICK + 0.05)
                # Slight sagged dip on one exposed purlin span inside each roof hole
                if p_side > 0 and p_s == 4 and iy == 3:
                    q1 -= vn * 0.10
                elif p_side > 0 and p_s == 4 and iy == 4:
                    q0 -= vn * 0.10
                elif p_side < 0 and p_s == 4 and iy == 7:
                    q1 -= vn * 0.09
                elif p_side < 0 and p_s == 4 and iy == 8:
                    q0 -= vn * 0.09
                w_p, w_t = 0.11, 0.10
            add_beam(bm, uv_layer, col_layer, q0, q1, w_p, w_t, "yz", MAT_WOOD, c_raf_b, c_raf_t, cap_ends=(iy == 0 or iy == ny - 1))

    # Tilted / loose broken shingle-deck slabs & curled shingle tabs clinging to the rims of both gambrel roof holes!
    # Top face uses MAT_ROOF; underside & snapped deck edges use MAT_WOOD (matching the main roof slab).
    loose_shingles = (
        # Front-right (+X) hole rim: broken deck slabs + smaller curled shingle tabs
        (1.0, 2, -2.05, 0.44, 0.56, (14.0, 12.0, -16.0)),
        (1.0, 5, -0.35, 0.48, 0.46, (-11.0, 16.0, 12.0)),
        (1.0, 4, -2.62, 0.42, 0.50, (18.0, 8.0, 9.0)),
        (1.0, 3, -0.82, 0.28, 0.36, (22.0, -14.0, 18.0)),
        (1.0, 6, -1.25, 0.30, 0.34, (-16.0, 19.0, -14.0)),
        (1.0, 2, -1.15, 0.26, 0.32, (16.0, 14.0, -21.0)),
        # Back-left (-X) hole rim: broken deck slabs + smaller curled shingle tabs
        (-1.0, 3, 2.02, 0.46, 0.54, (-15.0, -14.0, 14.0)),
        (-1.0, 5, 0.25, 0.44, 0.48, (12.0, -16.0, -11.0)),
        (-1.0, 2, 1.05, 0.28, 0.36, (-19.0, -12.0, -16.0)),
        (-1.0, 6, 1.52, 0.30, 0.34, (15.0, -20.0, 15.0)),
        (-1.0, 4, 2.58, 0.26, 0.32, (-22.0, -10.0, 12.0)),
    )
    for l_side, l_s, l_y, l_w, l_len, (rx, ry_deg, rz) in loose_shingles:
        p_c = gambrel_profile_pt(l_side, l_s, ns_upper, ns_lower, l_y)
        n_sl = gambrel_slope_normal(l_side, l_s, ns_upper, ns_lower)
        y_ax = Vector((0.0, 1.0, 0.0))
        x_ax = y_ax.cross(n_sl).normalized()
        rot_base = Matrix((x_ax, y_ax, n_sl)).transposed().to_4x4()
        tilt = Euler((math.radians(rx), math.radians(ry_deg), math.radians(rz)), "XYZ").to_matrix().to_4x4()
        xf = Matrix.Translation(p_c - n_sl * 0.05) @ rot_base @ tilt
        add_transformed_box(bm, uv_layer, col_layer, xf, -l_w * 0.5, l_w * 0.5, -l_len * 0.5, l_len * 0.5, -0.05, 0.02, MAT_WOOD, c_wd_b, c_wd_t, "y", skip_faces=("+z",))
        add_transformed_box(bm, uv_layer, col_layer, xf, -l_w * 0.5, l_w * 0.5, -l_len * 0.5, l_len * 0.5, -0.05, 0.02, MAT_ROOF, c_rf_e, c_rf_p, "y", skip_faces=("-x", "+x", "-y", "+y", "-z"))

    # Chamfered exposed timber rafter tails along both main overhanging eaves (-X and +X)!
    for r_y in (-3.35, -2.50, -1.65, -0.80, 0.05, 0.90, 1.75, 2.60, 3.45):
        sf = sag_factor(r_y)
        for side in (-1.0, 1.0):
            p_in = Vector((side * (BARN_HX - 0.04), r_y, Z_WALL_EAVE - EAVE_SAG * sf - ROOF_THICK - 0.04))
            p_out = Vector((side * (X_EAVE_OVER - 0.03), r_y, Z_EAVE_OVER_END - EAVE_SAG * sf - ROOF_THICK - 0.03))
            add_beam(bm, uv_layer, col_layer, p_in, p_out, 0.12, 0.085, "xz", MAT_WOOD, c_raf_b, c_raf_t)
            # Subtle chamfered rafter-tail tip bevel block
            p_tip = p_out + Vector((side * 0.08, 0.0, -0.08))
            add_beam(bm, uv_layer, col_layer, p_out, p_tip, 0.08, 0.075, "xz", MAT_WOOD, c_raf_b, c_raf_t)

    # Front (-Y) projecting hay-fork hood — aligned exactly to grid column is_=2 (x_hw = 1.425 m)
    # and strictly flush with Z_RIDGE_END so zero notch appears on the Rear 3/4 ridge skyline!
    y_h0 = -ROOF_EY
    y_h1 = -5.18
    x_hw = X_KNUCKLE * (2.0 / ns_upper)  # 1.425 m -> exact flush junction with front bargeboard!
    z_hr = Z_RIDGE_END
    z_hs = Z_RIDGE_END - (Z_RIDGE_END - Z_KNUCKLE_END) * (x_hw / X_KNUCKLE)
    hd = ROOF_THICK
    for side in (-1.0, 1.0):
        # Triangular pointed hay-hood roof slope (top + underside + flush front rake bargeboard)
        p_r0 = Vector((0.0, y_h0, z_hr))
        p_r1 = Vector((0.0, y_h1, z_hr))
        p_s0 = Vector((side * x_hw, y_h0, z_hs))
        n_up = gambrel_slope_normal(side, 0, ns_upper, ns_lower)
        add_face(
            bm, uv_layer, col_layer, (p_r0, p_s0, p_r1), n_up, MAT_ROOF,
            [c_rf_p, c_rf_e, c_rf_p],
            explicit_uvs=[((p.y + 5.2) / 2.2, (z_hr - p.z) / 1.8) for p in (p_r0, p_s0, p_r1)],
        )
        p_r0b = p_r0 - Vector((0.0, 0.0, hd))
        p_r1b = p_r1 - Vector((0.0, 0.0, hd))
        p_s0b = p_s0 - gambrel_vertex_normal(side, 2, ns_upper, ns_lower) * hd
        add_face(bm, uv_layer, col_layer, (p_r0b, p_r1b, p_s0b), -n_up, MAT_WOOD, [c_wd_b] * 3, "y")
        # Flush front rake bargeboard edge on hay-hood
        add_face(bm, uv_layer, col_layer, (p_s0b, p_r1b, p_r1, p_s0), Vector((side * 0.45, -1.0, 0.0)), MAT_TRIM, [c_tr_b, c_tr_b, c_tr_t, c_tr_t], "y")
    # Extend peaked ridge cap strictly level and flush onto the hay-fork hood tip!
    add_face(bm, uv_layer, col_layer, ((chw, y_h1, z_hr - 0.07), (chw, y_h0, z_hr - 0.07), (0.0, y_h0, z_hr + 0.10), (0.0, y_h1, z_hr + 0.10)), (1.0, 0.0, 1.0), MAT_ROOF, [c_rf_e, c_rf_e, c_rf_p, c_rf_p], "y")
    add_face(bm, uv_layer, col_layer, ((-chw, y_h0, z_hr - 0.07), (-chw, y_h1, z_hr - 0.07), (0.0, y_h1, z_hr + 0.10), (0.0, y_h0, z_hr + 0.10)), (-1.0, 0.0, 1.0), MAT_ROOF, [c_rf_e, c_rf_e, c_rf_p, c_rf_p], "y")
    add_face(bm, uv_layer, col_layer, ((-chw, y_h1, z_hr - 0.07), (chw, y_h1, z_hr - 0.07), (0.0, y_h1, z_hr + 0.10)), (0.0, -1.0, 0.0), MAT_ROOF, [c_rf_e, c_rf_e, c_rf_p])

    # Projecting weathered hay-fork hoist beam + iron hay-fork track rail + carrier trolley & pulley block!
    z_hb = z_hr - 0.36
    y_beam_tip = -5.58
    add_box(bm, uv_layer, col_layer, -0.11, 0.11, y_beam_tip, -BARN_HY + 0.15, z_hb, z_hb + 0.22, MAT_WOOD, c_raf_b, c_raf_t, "y")
    add_beam(bm, uv_layer, col_layer, Vector((0.0, -BARN_HY - 0.02, z_hb - 0.96)), Vector((0.0, y_beam_tip + 0.58, z_hb + 0.04)), 0.13, 0.13, "yz", MAT_WOOD, c_raf_b, c_raf_t)
    # Rusted iron hay-fork track I-rail mounted along underside of hoist beam
    add_box(bm, uv_layer, col_layer, -0.045, 0.045, y_beam_tip + 0.04, -BARN_HY + 0.10, z_hb - 0.09, z_hb + 0.01, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "y")
    add_box(bm, uv_layer, col_layer, -0.085, 0.085, y_beam_tip + 0.04, -BARN_HY + 0.10, z_hb - 0.12, z_hb - 0.08, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "y")
    # Carrier trolley carriage & double-cheek pulley block with smooth 10-sided iron pulley wheel + hay hook
    yp = y_beam_tip + 0.26
    add_box(bm, uv_layer, col_layer, -0.10, 0.10, yp - 0.20, yp + 0.20, z_hb - 0.22, z_hb - 0.08, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "y")
    for sx in (-0.07, 0.07):
        add_box(bm, uv_layer, col_layer, sx - 0.022, sx + 0.022, yp - 0.11, yp + 0.11, z_hb - 0.62, z_hb - 0.20, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "z")
    # 10-sided iron pulley wheel (axis along X)
    m_pulley = Matrix.Translation(Vector((0.0, yp, z_hb - 0.44))) @ Euler((0.0, math.radians(90.0), 0.0), "XYZ").to_matrix().to_4x4()
    add_cylinder(bm, uv_layer, col_layer, m_pulley, 0.18, -0.045, 0.045, 10, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT)
    # Hanging iron hay-hook below pulley block
    add_box(bm, uv_layer, col_layer, -0.03, 0.03, yp - 0.03, yp + 0.03, z_hb - 0.84, z_hb - 0.60, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "z")
    add_box(bm, uv_layer, col_layer, -0.03, 0.03, yp - 0.13, yp + 0.03, z_hb - 0.89, z_hb - 0.82, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "y")
    add_box(bm, uv_layer, col_layer, -0.03, 0.03, yp - 0.15, yp - 0.09, z_hb - 0.85, z_hb - 0.72, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "z")


def add_cupola(bm, uv_layer, col_layer, cy: float = -2.05) -> None:
    """Crooked weathered prairie wooden barn cupola / louvered ventilator sitting slightly askew
    (~3.8 deg roll) on the unbroken upper ridge, with 1-2 missing/tilted louver slats, flared
    weathered shingle cap roof, and a crooked rusted iron weathervane spire & arrow finial."""
    z_ridge = Z_RIDGE_END - RIDGE_SAG * sag_factor(cy)
    # Slight authentic age-tilt (~3.8 deg roll toward +X, -1.6 deg pitch)
    xf = (
        Matrix.Translation(Vector((0.0, cy, z_ridge - 0.04)))
        @ Euler((math.radians(-1.6), math.radians(3.8), math.radians(1.5)), "XYZ").to_matrix().to_4x4()
    )
    c_rb, c_rt = safe_srgb_col(0.78, 0.79, 0.82), ao_col(0.96, 0.01)
    c_tr_b, c_tr_t = ao_col(0.80, 0.05), ao_col(0.96, 0.01)
    c_wb, c_wt = ao_col(0.76, 0.07), ao_col(0.92, 0.02)
    c_rf_e, c_rf_p = ao_col(0.88, 0.06), ao_col(1.00, 0.0)

    # 1) Base saddle skirt extending cleanly -0.36 m into the upper ridge slopes (zero gap!)
    hb = 0.66
    add_transformed_box(bm, uv_layer, col_layer, xf, -hb, hb, -hb, hb, -0.36, 0.42, MAT_RED, c_rb, c_rt, "z", skip_faces=("-z",))
    # Weathered base molding collar
    add_transformed_box(bm, uv_layer, col_layer, xf, -hb - 0.06, hb + 0.06, -hb - 0.06, hb + 0.06, 0.36, 0.46, MAT_TRIM, c_tr_b, c_tr_t, "x")

    # 2) Louvered ventilator body (z = 0.46 .. 1.32 m)
    hl = 0.58
    z_l0, z_l1 = 0.46, 1.32
    # Shadowed interior louver core
    add_transformed_box(bm, uv_layer, col_layer, xf, -hl + 0.06, hl - 0.06, -hl + 0.06, hl - 0.06, z_l0, z_l1, MAT_WOOD, COL_INTERIOR_DARK, COL_INTERIOR_MID, "z")
    # 4 corner trim posts + top frieze cornice
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            add_transformed_box(bm, uv_layer, col_layer, xf, sx * hl - 0.08, sx * hl + 0.08, sy * hl - 0.08, sy * hl + 0.08, z_l0, z_l1, MAT_TRIM, c_tr_b, c_tr_t, "z")
    add_transformed_box(bm, uv_layer, col_layer, xf, -hl - 0.09, hl + 0.09, -hl - 0.09, hl + 0.09, z_l1 - 0.02, z_l1 + 0.12, MAT_TRIM, c_tr_b, c_tr_t, "x")

    # Horizontal weathered wood louver slats on all 4 faces (with missing/crooked slats on -Y & +X!)
    slat_zs = (0.58, 0.74, 0.90, 1.06, 1.20)
    for face_idx, (yaw_f, missing_i, tilt_i) in enumerate(((0.0, 2, 1), (90.0, 3, 2), (180.0, -1, 3), (270.0, 1, -1))):
        f_xf = xf @ Euler((0.0, 0.0, math.radians(yaw_f)), "XYZ").to_matrix().to_4x4()
        for si, sz in enumerate(slat_zs):
            if si == missing_i:
                continue
            roll_s = 12.0 if si == tilt_i else 0.0
            s_xf = f_xf @ Matrix.Translation(Vector((0.0, -hl - 0.01, sz))) @ Euler((math.radians(-24.0), math.radians(roll_s), 0.0), "XYZ").to_matrix().to_4x4()
            add_transformed_box(bm, uv_layer, col_layer, s_xf, -hl + 0.08, hl - 0.08, -0.05, 0.05, -0.025, 0.025, MAT_WOOD, c_wb, c_wt, "x")

    # 3) Overhanging flared pyramid cap roof (z = 1.40 .. 2.18 m) with wood soffit & fascia
    he = 0.88
    z_e0, z_e1, z_pk = 1.38, 1.48, 2.18
    add_transformed_box(bm, uv_layer, col_layer, xf, -he, he, -he, he, z_e0, z_e1, MAT_WOOD, c_wb, c_wt, "x", skip_faces=("+z",))
    e_pts = [
        xf @ Vector((-he, -he, z_e1)),
        xf @ Vector((he, -he, z_e1)),
        xf @ Vector((he, he, z_e1)),
        xf @ Vector((-he, he, z_e1)),
    ]
    apex = xf @ Vector((0.0, 0.0, z_pk))
    rot = xf.to_3x3()
    for i in range(4):
        j = (i + 1) % 4
        tri = (e_pts[i], e_pts[j], apex)
        ln = Vector((0.0, -1.0, 0.9)) if i == 0 else (Vector((1.0, 0.0, 0.9)) if i == 1 else (Vector((0.0, 1.0, 0.9)) if i == 2 else Vector((-1.0, 0.0, 0.9))))
        add_face(bm, uv_layer, col_layer, tri, (rot @ ln).normalized(), MAT_ROOF, [c_rf_e, c_rf_e, c_rf_p], explicit_uvs=[(0.0, 0.0), (0.8, 0.0), (0.4, 0.65)])

    # 4) Crooked rusted iron weathervane spire, compass arms & graphic arrow finial!
    v_xf = xf @ Matrix.Translation(Vector((0.0, 0.0, z_pk - 0.06))) @ Euler((math.radians(5.0), math.radians(-8.5), math.radians(22.0)), "XYZ").to_matrix().to_4x4()
    add_transformed_box(bm, uv_layer, col_layer, v_xf, -0.075, 0.075, -0.075, 0.075, 0.0, 0.14, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "z")
    add_transformed_box(bm, uv_layer, col_layer, v_xf, -0.026, 0.026, -0.026, 0.026, 0.10, 0.92, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "z")
    # Decorative iron sphere ball + N/S/E/W cross-arms
    add_transformed_box(bm, uv_layer, col_layer, v_xf, -0.065, 0.065, -0.065, 0.065, 0.24, 0.36, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "z")
    add_transformed_box(bm, uv_layer, col_layer, v_xf, -0.28, 0.28, -0.020, 0.020, 0.50, 0.54, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "x")
    add_transformed_box(bm, uv_layer, col_layer, v_xf, -0.020, 0.020, -0.28, 0.28, 0.50, 0.54, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "y")
    # Bold graphic arrow vane & tail fin at top of spire
    add_transformed_box(bm, uv_layer, col_layer, v_xf, -0.42, 0.44, -0.022, 0.022, 0.78, 0.84, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "x")
    # Arrowhead (+X) & notched tail fin (-X)
    add_transformed_box(bm, uv_layer, col_layer, v_xf, 0.32, 0.50, -0.028, 0.028, 0.73, 0.89, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "x")
    add_transformed_box(bm, uv_layer, col_layer, v_xf, -0.48, -0.26, -0.024, 0.024, 0.71, 0.91, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "x")


def add_wagon_wheel(bm, uv_layer, col_layer, loc: Vector, rot_deg: tuple[float, float, float], radius: float = 0.62) -> None:
    """Half-buried spoked wooden prairie wagon wheel leaning against the barn/lean-to foundation,
    with 12-segment wood felloe rim, rusted iron tire band, chunky hub, 7 intact + 1 snapped spoke,
    and a buried earth/stone grounding mound anchored down to PROP_SKIRT_Z0 (-0.50 m)."""
    xf = Matrix.Translation(loc) @ Euler(tuple(math.radians(a) for a in rot_deg), "XYZ").to_matrix().to_4x4()
    c_wb, c_wt = ao_col(0.74, 0.07), ao_col(0.92, 0.02)
    segs = 12
    r_in, r_wood, r_iron = radius - 0.085, radius - 0.022, radius
    ht = 0.042
    rot = xf.to_3x3()

    # 12-segment wooden felloe rim + outer rusted iron tire band (wheel plane = local X-Z, axle = local Y)
    for i in range(segs):
        a0 = 2.0 * math.pi * i / segs
        a1 = 2.0 * math.pi * (i + 1) / segs
        am = 0.5 * (a0 + a1)
        ca0, sa0, ca1, sa1 = math.cos(a0), math.sin(a0), math.cos(a1), math.sin(a1)
        n_rad = (rot @ Vector((math.cos(am), 0.0, math.sin(am)))).normalized()
        n_fy = (rot @ Vector((0.0, -1.0, 0.0))).normalized()
        # Wood rim front/back & inner faces
        for sy, nf in ((-ht, n_fy), (ht, -n_fy)):
            q = [
                xf @ Vector((r_in * ca0, sy, r_in * sa0)),
                xf @ Vector((r_wood * ca0, sy, r_wood * sa0)),
                xf @ Vector((r_wood * ca1, sy, r_wood * sa1)),
                xf @ Vector((r_in * ca1, sy, r_in * sa1)),
            ]
            add_face(bm, uv_layer, col_layer, q, nf, MAT_WOOD, [c_wb, c_wt, c_wt, c_wb], "x")
        q_in = [
            xf @ Vector((r_in * ca0, -ht, r_in * sa0)),
            xf @ Vector((r_in * ca1, -ht, r_in * sa1)),
            xf @ Vector((r_in * ca1, ht, r_in * sa1)),
            xf @ Vector((r_in * ca0, ht, r_in * sa0)),
        ]
        add_face(bm, uv_layer, col_layer, q_in, -n_rad, MAT_WOOD, [c_wb] * 4, "x")
        # Rusted iron tire band wrapping outer perimeter
        q_out = [
            xf @ Vector((r_iron * ca0, -ht - 0.005, r_iron * sa0)),
            xf @ Vector((r_iron * ca0, ht + 0.005, r_iron * sa0)),
            xf @ Vector((r_iron * ca1, ht + 0.005, r_iron * sa1)),
            xf @ Vector((r_iron * ca1, -ht - 0.005, r_iron * sa1)),
        ]
        add_face(bm, uv_layer, col_layer, q_out, n_rad, MAT_ROOF, [COL_IRON_DARK, COL_IRON_DARK, COL_IRON_LIGHT, COL_IRON_LIGHT], "x")
        for sy, nf in ((-ht - 0.005, n_fy), (ht + 0.005, -n_fy)):
            q_ti = [
                xf @ Vector((r_wood * ca0, sy, r_wood * sa0)),
                xf @ Vector((r_iron * ca0, sy, r_iron * sa0)),
                xf @ Vector((r_iron * ca1, sy, r_iron * sa1)),
                xf @ Vector((r_wood * ca1, sy, r_wood * sa1)),
            ]
            add_face(bm, uv_layer, col_layer, q_ti, nf, MAT_ROOF, [COL_IRON_DARK] * 4, "x")

    # Chunky central wooden hub (axis along local Y) + iron hub band
    m_hub = xf @ Euler((math.radians(90.0), 0.0, 0.0), "XYZ").to_matrix().to_4x4()
    add_cylinder(bm, uv_layer, col_layer, m_hub, 0.115, -0.14, 0.14, 10, MAT_WOOD, c_wb, c_wt)
    add_cylinder(bm, uv_layer, col_layer, m_hub, 0.125, -0.06, 0.06, 10, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, cap_bot=False, cap_top=False)

    # 8 wooden spokes (spoke #2 snapped halfway for authentic abandonment!)
    for si in range(8):
        ang = 2.0 * math.pi * si / 8.0
        sp_len = (r_in * 0.52) if si == 2 else (r_in + 0.01)
        p0 = Vector((0.08 * math.cos(ang), 0.0, 0.08 * math.sin(ang)))
        p1 = Vector((sp_len * math.cos(ang), 0.0, sp_len * math.sin(ang)))
        _add_oriented_brace(bm, uv_layer, col_layer, xf, p0, p1, 0.048, 0.044, MAT_WOOD, c_wb, c_wt)

    # Grounded earth/stone mound beneath lower wheel rim anchored down to PROP_SKIRT_Z0 (-0.50 m)
    add_frustum(bm, uv_layer, col_layer, loc.x, loc.y, PROP_SKIRT_Z0, 0.12, 0.42, 0.24, 0.32, 0.16, MAT_STONE, ao_col(0.70, 0.12), ao_col(0.84, 0.05), cap_bottom=True, cap_top=True)


def add_grounded_story_props(bm, uv_layer, col_layer) -> None:
    """Grounded abandonment storytelling around the barn perimeter (all buried to Z = -0.50 m):
    - Half-buried spoked wooden wagon wheel leaning against the front-right foundation/lean-to post.
    - Weathered broken wooden feed trough with faded hay tucked by the open lean-to stall bay.
    - Fallen weathered roof planks & broken shingle debris near the front-right & front-left corners.
    - Crumbled corner fieldstones tumbled beside the front-left & rear-left foundation corners.
    """
    c_wb, c_wt = ao_col(0.74, 0.07), ao_col(0.92, 0.02)
    c_st_b, c_st_t = ao_col(0.70, 0.12), ao_col(0.92, 0.03)
    c_rf_e, c_rf_p = ao_col(0.86, 0.06), ao_col(0.98, 0.0)

    # 1) Half-buried spoked wooden wagon wheel leaning against the front-right stone foundation beside the lean-to!
    add_wagon_wheel(bm, uv_layer, col_layer, Vector((4.25, -3.96, 0.56)), rot_deg=(-14.0, 4.0, -10.0), radius=0.62)

    # 2) Rustic weathered wooden feed trough tucked by the open front stall bay of the +X lean-to (legs buried to -0.50 m!)
    tx0, tx1 = 5.05, 6.22
    ty0, ty1 = -2.28, -1.58
    tz_bot, tz_top = 0.28, 0.72
    # 4 stout corner legs extending continuously down to PROP_SKIRT_Z0 (-0.50 m)
    for lx in (tx0 + 0.08, tx1 - 0.08):
        for ly in (ty0 + 0.08, ty1 - 0.08):
            add_box(bm, uv_layer, col_layer, lx - 0.055, lx + 0.055, ly - 0.055, ly + 0.055, PROP_SKIRT_Z0, tz_top - 0.04, MAT_WOOD, c_wb, c_wt, "z")
    # Trough box planks + slightly canted loose front board + faded hay inside
    add_box(bm, uv_layer, col_layer, tx0, tx1, ty0, ty1, tz_bot, tz_bot + 0.07, MAT_WOOD, c_wb, c_wt, "x")
    add_box(bm, uv_layer, col_layer, tx0, tx1, ty1 - 0.06, ty1, tz_bot, tz_top, MAT_WOOD, c_wb, c_wt, "x")
    add_box(bm, uv_layer, col_layer, tx0, tx0 + 0.06, ty0, ty1, tz_bot, tz_top, MAT_WOOD, c_wb, c_wt, "y")
    add_box(bm, uv_layer, col_layer, tx1 - 0.06, tx1, ty0, ty1, tz_bot, tz_top, MAT_WOOD, c_wb, c_wt, "y")
    # Crooked front plank on trough
    m_tr_f = Matrix.Translation(Vector((0.5 * (tx0 + tx1), ty0 + 0.03, 0.5 * (tz_bot + tz_top)))) @ Euler((math.radians(-6.0), math.radians(5.0), 0.0), "XYZ").to_matrix().to_4x4()
    add_transformed_box(bm, uv_layer, col_layer, m_tr_f, -0.5 * (tx1 - tx0), 0.5 * (tx1 - tx0), -0.03, 0.03, -0.20, 0.20, MAT_WOOD, c_wb, c_wt, "x")
    # Faded golden hay mound inside trough
    add_box(bm, uv_layer, col_layer, tx0 + 0.07, tx1 - 0.07, ty0 + 0.07, ty1 - 0.07, tz_bot + 0.07, tz_top - 0.06, MAT_TRIM, COL_HAY_BOT, COL_HAY_TOP, "x", skip_faces=("-z",))

    # 3) Fallen weathered roof planks & broken shingle debris near front-left and beside fallen door (each grounded to -0.50 m!)
    debris_planks = (
        (Vector((-3.35, -4.38, 0.06)), (2.0, -4.0, 24.0), 1.48, 0.22, 0.055),
        (Vector((-2.95, -4.62, 0.08)), (-3.0, 5.0, -14.0), 1.22, 0.20, 0.050),
        (Vector((3.55, -4.75, 0.06)), (3.0, 2.0, -34.0), 1.38, 0.21, 0.055),
        (Vector((5.45, -3.15, 0.06)), (-2.0, 4.0, 18.0), 1.18, 0.20, 0.050),
    )
    for d_loc, d_rot, d_len, d_w, d_t in debris_planks:
        d_xf = Matrix.Translation(d_loc) @ Euler(tuple(math.radians(a) for a in d_rot), "XYZ").to_matrix().to_4x4()
        add_transformed_box(bm, uv_layer, col_layer, d_xf, -d_len * 0.5, d_len * 0.5, -d_w * 0.5, d_w * 0.5, -d_t * 0.5, d_t * 0.5, MAT_WOOD, c_wb, c_wt, "x")
        # Buried grounding skirt directly beneath plank down to PROP_SKIRT_Z0 (-0.50 m)
        add_transformed_box(bm, uv_layer, col_layer, d_xf, -d_len * 0.44, d_len * 0.44, -d_w * 0.42, d_w * 0.42, PROP_SKIRT_Z0 - d_loc.z, -d_t * 0.4, MAT_WOOD, safe_srgb_col(0.58, 0.58, 0.61), c_wb, "x")
    # One fallen broken shingle-deck chunk beside front-left planks
    sh_xf = Matrix.Translation(Vector((-3.88, -4.18, 0.07))) @ Euler((math.radians(6.0), math.radians(-5.0), math.radians(38.0)), "XYZ").to_matrix().to_4x4()
    add_transformed_box(bm, uv_layer, col_layer, sh_xf, -0.32, 0.32, -0.26, 0.26, -0.05, 0.02, MAT_WOOD, c_wb, c_wt, "x", skip_faces=("+z",))
    add_transformed_box(bm, uv_layer, col_layer, sh_xf, -0.32, 0.32, -0.26, 0.26, -0.05, 0.02, MAT_ROOF, c_rf_e, c_rf_p, "x", skip_faces=("-x", "+x", "-y", "+y", "-z"))
    add_transformed_box(bm, uv_layer, col_layer, sh_xf, -0.26, 0.26, -0.20, 0.20, PROP_SKIRT_Z0 - 0.07, -0.04, MAT_STONE, c_st_b, c_st_t, "x")

    # 4) Crumbled corner fieldstones tumbled beside front-left & rear-left foundation corners (buried to -0.50 m!)
    rubble_stones = (
        (-5.12, -3.96, 0.26, 0.22, 0.26),
        (-4.72, -4.14, 0.22, 0.18, 0.20),
        (-5.26, -3.48, 0.20, 0.19, 0.18),
        (-5.16, 3.84, 0.25, 0.22, 0.24),
        (-4.78, 4.08, 0.21, 0.18, 0.19),
    )
    for rx, ry, hx_s, hy_s, z_top in rubble_stones:
        add_frustum(bm, uv_layer, col_layer, rx, ry, PROP_SKIRT_Z0, z_top, hx_s * 1.15, hy_s * 1.15, hx_s * 0.78, hy_s * 0.78, MAT_STONE, c_st_b, c_st_t, cap_bottom=True, cap_top=True)


def add_wall_with_board_gap(
    bm, uv, col,
    wall_axis: str, coord: float, sign: float,
    u0: float, u1: float, z0: float, z1: float,
    gu0: float, gu1: float, gz0: float, gz1: float,
    c_bot, c_top,
    girt_zs: tuple[float, ...],
    dangling_tilt_deg: float = 11.0,
) -> None:
    """Build a vertical-siding wall panel split cleanly around a recessed missing-board gap,
    exposing weathered horizontal wall girts and a crooked dangling snapped siding board."""
    depth = 0.13
    in_c = coord - sign * depth

    def pt(u: float, z: float, c: float = coord) -> Vector:
        return Vector((u, c, z)) if wall_axis == "y" else Vector((c, u, z))

    n_out = Vector((0.0, sign, 0.0)) if wall_axis == "y" else Vector((sign, 0.0, 0.0))

    def z_col(z: float):
        f = clamp01((z - z0) / max(z1 - z0, 1e-4))
        return safe_srgb_col(
            c_bot[0] + (c_top[0] - c_bot[0]) * f,
            c_bot[1] + (c_top[1] - c_bot[1]) * f,
            c_bot[2] + (c_top[2] - c_bot[2]) * f,
        )

    # 4 non-overlapping outer siding quads around the missing-board cutout (zero Z-fighting!)
    for qa, qb, za, zb in (
        (u0, gu0, z0, z1),
        (gu1, u1, z0, z1),
        (gu0, gu1, z0, gz0),
        (gu0, gu1, gz1, z1),
    ):
        if qb - qa > 1e-4 and zb - za > 1e-4:
            ca, cb = z_col(za), z_col(zb)
            add_face(bm, uv, col, (pt(qa, za), pt(qb, za), pt(qb, zb), pt(qa, zb)), n_out, MAT_RED, [ca, ca, cb, cb], "z")

    # Shadowed interior cavity back face & 4 side reveals (MAT_WOOD cool slate-umber)
    add_face(bm, uv, col, (pt(gu0, gz0, in_c), pt(gu1, gz0, in_c), pt(gu1, gz1, in_c), pt(gu0, gz1, in_c)), n_out, MAT_WOOD, [COL_INTERIOR_DARK] * 4, "z")
    u_dir = Vector((1.0, 0.0, 0.0)) if wall_axis == "y" else Vector((0.0, 1.0, 0.0))
    add_face(bm, uv, col, (pt(gu0, gz0, in_c), pt(gu0, gz0), pt(gu0, gz1), pt(gu0, gz1, in_c)), u_dir, MAT_WOOD, [COL_INTERIOR_DARK] * 4, "z")
    add_face(bm, uv, col, (pt(gu1, gz0), pt(gu1, gz0, in_c), pt(gu1, gz1, in_c), pt(gu1, gz1)), -u_dir, MAT_WOOD, [COL_INTERIOR_DARK] * 4, "z")
    add_face(bm, uv, col, (pt(gu0, gz0, in_c), pt(gu1, gz0, in_c), pt(gu1, gz0), pt(gu0, gz0)), Vector((0.0, 0.0, 1.0)), MAT_WOOD, [COL_INTERIOR_MID] * 4, "x")
    add_face(bm, uv, col, (pt(gu0, gz1), pt(gu1, gz1), pt(gu1, gz1, in_c), pt(gu0, gz1, in_c)), Vector((0.0, 0.0, -1.0)), MAT_WOOD, [COL_INTERIOR_DARK] * 4, "x")

    # Exposed horizontal weathered silver-grey timber wall girts spanning across the gap!
    c_gb, c_gt = ao_col(0.78, 0.06), ao_col(0.92, 0.02)
    g_out = coord - sign * 0.035
    g_in = coord - sign * 0.115
    for gz in girt_zs:
        if wall_axis == "y":
            add_box(bm, uv, col, gu0 - 0.01, gu1 + 0.01, min(g_in, g_out), max(g_in, g_out), gz - 0.055, gz + 0.055, MAT_WOOD, c_gb, c_gt, "x")
        else:
            add_box(bm, uv, col, min(g_in, g_out), max(g_in, g_out), gu0 - 0.01, gu1 + 0.01, gz - 0.055, gz + 0.055, MAT_WOOD, c_gb, c_gt, "y")

    # One crooked snapped vertical siding board dangling partially across the opening!
    bw = min(0.20, (gu1 - gu0) * 0.34)
    bh = (gz1 - gz0) * 0.68
    pivot = pt(gu0 + bw * 0.65, gz1 - 0.04, coord + sign * 0.015)
    if wall_axis == "y":
        rot_e = Euler((math.radians(-sign * 4.5), math.radians(dangling_tilt_deg), 0.0), "XYZ").to_matrix().to_4x4()
        xf = Matrix.Translation(pivot) @ rot_e
        add_transformed_box(bm, uv, col, xf, -bw * 0.5, bw * 0.5, -0.022, 0.022, -bh, 0.04, MAT_RED, c_bot, c_top, "z")
    else:
        rot_e = Euler((math.radians(dangling_tilt_deg), math.radians(sign * 4.5), 0.0), "XYZ").to_matrix().to_4x4()
        xf = Matrix.Translation(pivot) @ rot_e
        add_transformed_box(bm, uv, col, xf, -0.022, 0.022, -bw * 0.5, bw * 0.5, -bh, 0.04, MAT_RED, c_bot, c_top, "z")


# ---------------------------------------------------------------------------
# Main Builder: pp_abandoned_barn
# ---------------------------------------------------------------------------


def build_abandoned_barn(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for m in MAT_ORDER:
        obj.data.materials.append(mats[m])

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    hx, hy = BARN_HX, BARN_HY
    z_st_top = 0.82
    z_cap_top = 0.92
    z_eave = Z_WALL_EAVE

    # Front double doorway bounds
    door_hx = 1.68
    door_z0 = 0.14
    door_z1 = 3.55

    # Front upper hayloft bounds
    loft_hx = 0.92
    loft_z0 = 4.55
    loft_z1 = 6.30

    # Side lean-to stall bounds (+X)
    lt_x0 = hx
    lt_x1 = 6.52
    lt_y0 = -2.45
    lt_y1 = 3.05
    lt_z_in = 3.52
    lt_z_out = 2.48

    c_st_root = ao_col(0.72, 0.12)
    c_st_gnd = ao_col(0.86, 0.05)
    c_st_top = ao_col(0.98, 0.01)

    c_red_b = safe_srgb_col(0.78, 0.79, 0.81)  # Base splashback / weathered raw-wood tint
    c_red_m = ao_col(0.95, 0.02)
    c_red_t = safe_srgb_col(0.77, 0.78, 0.83)  # Eave rain-streak & shadow tint

    c_wd_b = ao_col(0.78, 0.06)
    c_wd_m = ao_col(0.90, 0.02)
    c_wd_t = ao_col(0.97, 0.0)

    c_tr_b = ao_col(0.82, 0.05)
    c_tr_t = ao_col(0.94, 0.01)

    # ------------------------------------------------------------------
    # 1) Battered fieldstone foundation buried down to Z = -1.20 m
    # ------------------------------------------------------------------
    # Solid continuous below-ground stone root under the main barn
    add_frustum(bm, uv, col, 0.0, 0.0, FOOT_Z0, 0.0, hx + 0.24, hy + 0.24, hx + 0.14, hy + 0.14, MAT_STONE, c_st_root, c_st_gnd, cap_bottom=True)

    # Above-ground battered stone walls:
    # Split front (-Y) around the wide ground-level barn doorway so doorway sits cleanly at Z=0.14!
    # Left front stone pier (X = -hx.. -door_hx) & right front stone pier (X = +door_hx..+hx)
    for sx0, sx1 in ((-hx - 0.14, -door_hx), (door_hx, hx + 0.14)):
        add_box(bm, uv, col, sx0, sx1, -hy - 0.14, -hy + 0.30, 0.0, z_st_top, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",))
        add_box(bm, uv, col, sx0 + 0.04, sx1 - 0.02, -hy - 0.09, -hy + 0.30, z_st_top, z_cap_top, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",))
    # Grounded stone threshold apron directly under the open doorway (down to FOOT_Z0)
    add_box(bm, uv, col, -door_hx - 0.16, door_hx + 0.16, -hy - 0.42, -hy + 0.35, FOOT_Z0, door_z0, MAT_STONE, c_st_root, c_st_top, skip_faces=("-z",))

    # Left (-X), Right (+X), and Rear (+Y) battered stone perimeter walls
    add_box(bm, uv, col, -hx - 0.14, -hx + 0.30, -hy + 0.28, hy + 0.14, 0.0, z_st_top, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",))
    add_box(bm, uv, col, -hx - 0.09, -hx + 0.30, -hy + 0.28, hy + 0.09, z_st_top, z_cap_top, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",))
    add_box(bm, uv, col, hx - 0.30, hx + 0.14, -hy + 0.28, hy + 0.14, 0.0, z_st_top, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",))
    add_box(bm, uv, col, hx - 0.30, hx + 0.09, -hy + 0.28, hy + 0.09, z_st_top, z_cap_top, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",))
    add_box(bm, uv, col, -hx + 0.28, hx - 0.28, hy - 0.30, hy + 0.14, 0.0, z_st_top, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",))
    add_box(bm, uv, col, -hx + 0.28, hx - 0.28, hy - 0.30, hy + 0.09, z_st_top, z_cap_top, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",))

    # Lean-to (+X) buried stone foundation plinth down to Z = -1.20 m
    add_frustum(
        bm, uv, col,
        0.5 * (lt_x0 + lt_x1), 0.5 * (lt_y0 + lt_y1),
        FOOT_Z0, 0.0,
        0.5 * (lt_x1 - lt_x0) + 0.14, 0.5 * (lt_y1 - lt_y0) + 0.14,
        0.5 * (lt_x1 - lt_x0) + 0.08, 0.5 * (lt_y1 - lt_y0) + 0.08,
        MAT_STONE, c_st_root, c_st_gnd, cap_bottom=True, cap_top=True,
    )
    # Low stone curb under lean-to outer walls (+X and +Y)
    add_box(bm, uv, col, lt_x1 - 0.24, lt_x1 + 0.08, lt_y0 - 0.06, lt_y1 + 0.08, 0.0, 0.46, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",))
    add_box(bm, uv, col, lt_x0 - 0.04, lt_x1 - 0.22, lt_y1 - 0.24, lt_y1 + 0.08, 0.0, 0.46, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",))

    # ------------------------------------------------------------------
    # 2) Solid enclosed shadowed interior shell (MAT_WOOD + cool slate-umber AO, NO sky voids!)
    # ------------------------------------------------------------------
    # Every face here faces INWARD into the barn cavity so looking through
    # the open front doorway, upper hayloft, OR any roof hole sees legible
    # cool slate-umber shadowed timber walls, floors, joists, and hay!
    ix, iy = hx - 0.24, hy - 0.24
    z_loft_floor = 3.88
    z_in_knuck = Z_KNUCKLE_END - 0.22
    z_in_ridge = Z_RIDGE_END - 0.25

    # Ground floor (facing +Z)
    add_face(bm, uv, col, ((-ix, -iy, door_z0), (ix, -iy, door_z0), (ix, iy, door_z0), (-ix, iy, door_z0)), (0, 0, 1), MAT_WOOD, [COL_INTERIOR_FLOOR] * 4, "y")
    # Hayloft floor deck (facing +Z for roof-hole viewers, and facing -Z for doorway viewers!)
    add_face(bm, uv, col, ((-ix, -iy, z_loft_floor), (ix, -iy, z_loft_floor), (ix, iy, z_loft_floor), (-ix, iy, z_loft_floor)), (0, 0, 1), MAT_WOOD, [COL_INTERIOR_FLOOR] * 4, "y")
    add_face(bm, uv, col, ((-ix, iy, z_loft_floor - 0.14), (ix, iy, z_loft_floor - 0.14), (ix, -iy, z_loft_floor - 0.14), (-ix, -iy, z_loft_floor - 0.14)), (0, 0, -1), MAT_WOOD, [COL_INTERIOR_DARK] * 4, "y")

    # Interior side walls (-X facing +X, +X facing -X) up to eave
    add_face(bm, uv, col, ((-ix, iy, door_z0), (-ix, -iy, door_z0), (-ix, -iy, z_eave), (-ix, iy, z_eave)), (1, 0, 0), MAT_WOOD, [COL_INTERIOR_DARK, COL_INTERIOR_DARK, COL_INTERIOR_MID, COL_INTERIOR_MID], "z")
    add_face(bm, uv, col, ((ix, -iy, door_z0), (ix, iy, door_z0), (ix, iy, z_eave), (ix, -iy, z_eave)), (-1, 0, 0), MAT_WOOD, [COL_INTERIOR_DARK, COL_INTERIOR_DARK, COL_INTERIOR_MID, COL_INTERIOR_MID], "z")

    # Interior rear (+Y) wall facing -Y (lower rectangle + upper gambrel polygon)
    add_face(bm, uv, col, ((ix, iy, door_z0), (-ix, iy, door_z0), (-ix, iy, z_eave), (ix, iy, z_eave)), (0, -1, 0), MAT_WOOD, [COL_INTERIOR_DARK, COL_INTERIOR_DARK, COL_INTERIOR_MID, COL_INTERIOR_MID], "z")
    add_face(
        bm, uv, col,
        ((ix, iy, z_eave), (-ix, iy, z_eave), (-X_KNUCKLE + 0.16, iy, z_in_knuck), (0.0, iy, z_in_ridge), (X_KNUCKLE - 0.16, iy, z_in_knuck)),
        (0, -1, 0), MAT_WOOD, [COL_INTERIOR_MID] * 5, "z",
    )

    # Interior front (-Y) wall backing facing +Y (cut cleanly around doorway & hayloft!)
    add_face(bm, uv, col, ((-ix, -iy, door_z0), (-door_hx, -iy, door_z0), (-door_hx, -iy, z_eave), (-ix, -iy, z_eave)), (0, 1, 0), MAT_WOOD, [COL_INTERIOR_DARK] * 4, "z")
    add_face(bm, uv, col, ((door_hx, -iy, door_z0), (ix, -iy, door_z0), (ix, -iy, z_eave), (door_hx, -iy, z_eave)), (0, 1, 0), MAT_WOOD, [COL_INTERIOR_DARK] * 4, "z")
    add_face(bm, uv, col, ((-door_hx, -iy, door_z1), (door_hx, -iy, door_z1), (door_hx, -iy, loft_z0), (-door_hx, -iy, loft_z0)), (0, 1, 0), MAT_WOOD, [COL_INTERIOR_DARK] * 4, "z")
    add_face(bm, uv, col, ((-ix, -iy, z_eave), (-loft_hx, -iy, z_eave), (-loft_hx, -iy, loft_z1), (-X_KNUCKLE + 0.16, -iy, z_in_knuck)), (0, 1, 0), MAT_WOOD, [COL_INTERIOR_MID] * 4, "z")
    add_face(bm, uv, col, ((loft_hx, -iy, z_eave), (ix, -iy, z_eave), (X_KNUCKLE - 0.16, -iy, z_in_knuck), (loft_hx, -iy, loft_z1)), (0, 1, 0), MAT_WOOD, [COL_INTERIOR_MID] * 4, "z")
    add_face(bm, uv, col, ((-X_KNUCKLE + 0.16, -iy, z_in_knuck), (-loft_hx, -iy, loft_z1), (loft_hx, -iy, loft_z1), (X_KNUCKLE - 0.16, -iy, z_in_knuck), (0.0, -iy, z_in_ridge)), (0, 1, 0), MAT_WOOD, [COL_INTERIOR_MID] * 5, "z")

    # Interior structural timber stall posts, loft support beams & exposed loft tie-joists visible through openings!
    c_in_b, c_in_t = ao_col(0.72, 0.06), ao_col(0.85, 0.03)
    for px in (-door_hx - 0.05, door_hx + 0.05):
        for py in (-1.2, 1.4):
            add_box(bm, uv, col, px - 0.11, px + 0.11, py - 0.11, py + 0.11, door_z0, z_loft_floor - 0.12, MAT_WOOD, c_in_b, c_in_t, "z", skip_faces=("-z", "+z"))
    add_box(bm, uv, col, -ix, ix, -1.32, -1.08, z_loft_floor - 0.34, z_loft_floor - 0.12, MAT_WOOD, c_in_b, c_in_t, "x")
    add_box(bm, uv, col, -ix, ix, 1.28, 1.52, z_loft_floor - 0.34, z_loft_floor - 0.12, MAT_WOOD, c_in_b, c_in_t, "x")
    # Raised timber floor joists & collar beams inside the hayloft visible right through the roof holes!
    for jy in (-2.2, -0.4, 1.4):
        add_box(bm, uv, col, -ix + 0.05, ix - 0.05, jy - 0.07, jy + 0.07, z_loft_floor, z_loft_floor + 0.14, MAT_WOOD, c_in_b, c_in_t, "x")

    # Interior loft timber partitions (transverse wall at Y = -1.35 + rear longitudinal baffle at X = 0):
    # Gives 2.25 m of recessed depth behind the front hayloft while guaranteeing ZERO sightlines can pass
    # through any roof hole out the opposite hole or front hayloft opening into sky!
    add_face(
        bm, uv, col,
        ((-ix, -1.35, z_loft_floor), (ix, -1.35, z_loft_floor), (X_KNUCKLE - 0.16, -1.35, z_in_knuck - 0.14), (0.0, -1.35, z_in_ridge - 0.25), (-X_KNUCKLE + 0.16, -1.35, z_in_knuck - 0.14)),
        (0, -1, 0), MAT_WOOD, [COL_INTERIOR_MID] * 5, "z",
    )
    add_face(
        bm, uv, col,
        ((ix, -1.33, z_loft_floor), (-ix, -1.33, z_loft_floor), (-X_KNUCKLE + 0.16, -1.33, z_in_knuck - 0.14), (0.0, -1.33, z_in_ridge - 0.25), (X_KNUCKLE - 0.16, -1.33, z_in_knuck - 0.14)),
        (0, 1, 0), MAT_WOOD, [COL_INTERIOR_MID] * 5, "z",
    )
    add_box(bm, uv, col, -0.08, 0.08, -1.33, iy - 0.05, z_loft_floor, z_in_ridge - 0.28, MAT_WOOD, COL_INTERIOR_DARK, COL_INTERIOR_MID, "z", skip_faces=("-z",))

    # Weathered golden hay-mound blocks resting in the hayloft (visible from front hayloft & roof holes) & stall corner
    add_box(bm, uv, col, -1.15, 0.95, -2.80, -1.42, z_loft_floor, z_loft_floor + 0.96, MAT_TRIM, COL_HAY_BOT, COL_HAY_TOP, "x", skip_faces=("-z",))
    add_box(bm, uv, col, 1.35, 3.30, -1.15, 0.65, z_loft_floor, z_loft_floor + 0.88, MAT_TRIM, COL_HAY_BOT, COL_HAY_TOP, "x", skip_faces=("-z",))
    add_box(bm, uv, col, -3.60, -1.90, 0.40, 2.70, door_z0, 1.18, MAT_TRIM, COL_HAY_BOT, COL_HAY_TOP, "x", skip_faces=("-z",))

    # ------------------------------------------------------------------
    # 3) Main Barn Outer Walls (heavily weathered barn-red siding + 3 missing-board wear gaps!)
    # ------------------------------------------------------------------
    z_g_knuck = Z_KNUCKLE_END - 0.12
    z_g_ridge = Z_RIDGE_END - 0.14

    # Front (-Y) facade — cleanly cut around the open double doorway, upper hayloft, and 1 missing-board gap on right panel!
    add_face(bm, uv, col, ((-hx, -hy, z_cap_top), (-door_hx, -hy, z_cap_top), (-door_hx, -hy, z_eave), (-hx, -hy, z_eave)), (0, -1, 0), MAT_RED, [c_red_b, c_red_b, c_red_m, c_red_m], "z")
    add_wall_with_board_gap(
        bm, uv, col, "y", -hy, -1.0,
        door_hx, hx, z_cap_top, z_eave,
        2.78, 3.38, 1.18, 2.86,
        c_red_b, c_red_m,
        girt_zs=(1.58, 2.32),
        dangling_tilt_deg=-12.0,
    )
    # Spandrel between doorway top (3.55) and hayloft sill (4.55)
    add_face(bm, uv, col, ((-door_hx, -hy, door_z1), (door_hx, -hy, door_z1), (door_hx, -hy, loft_z0), (-door_hx, -hy, loft_z0)), (0, -1, 0), MAT_RED, [c_red_m, c_red_m, c_red_m, c_red_m], "z")
    # Upper front gambrel gable around hayloft opening (X = -loft_hx..+loft_hx, Z = loft_z0..loft_z1)
    add_face(bm, uv, col, ((-hx, -hy, z_eave), (-door_hx, -hy, z_eave), (-door_hx, -hy, loft_z0), (-loft_hx, -hy, loft_z0), (-loft_hx, -hy, loft_z1), (-X_KNUCKLE, -hy, z_g_knuck)), (0, -1, 0), MAT_RED, [c_red_m] * 6, "z")
    add_face(bm, uv, col, ((door_hx, -hy, z_eave), (hx, -hy, z_eave), (X_KNUCKLE, -hy, z_g_knuck), (loft_hx, -hy, loft_z1), (loft_hx, -hy, loft_z0), (door_hx, -hy, loft_z0)), (0, -1, 0), MAT_RED, [c_red_m] * 6, "z")
    add_face(bm, uv, col, ((-X_KNUCKLE, -hy, z_g_knuck), (-loft_hx, -hy, loft_z1), (loft_hx, -hy, loft_z1), (X_KNUCKLE, -hy, z_g_knuck), (0.0, -hy, z_g_ridge)), (0, -1, 0), MAT_RED, [c_red_m, c_red_m, c_red_m, c_red_m, c_red_t], "z")

    # Rear (+Y) facade — weathered red vertical board wall with a missing-board siding gap right of rear door + gambrel gable
    add_wall_with_board_gap(
        bm, uv, col, "y", hy, 1.0,
        -hx, hx, z_cap_top, z_eave,
        2.32, 2.98, 1.15, 2.98,
        c_red_b, c_red_m,
        girt_zs=(1.55, 2.36),
        dangling_tilt_deg=13.0,
    )
    add_face(
        bm, uv, col,
        ((hx, hy, z_eave), (-hx, hy, z_eave), (-X_KNUCKLE, hy, z_g_knuck), (0.0, hy, z_g_ridge), (X_KNUCKLE, hy, z_g_knuck)),
        (0, 1, 0), MAT_RED, [c_red_m, c_red_m, c_red_m, c_red_t, c_red_m], "z",
    )

    # Left (-X) side wall (with missing-board gap between the two windows!) & Right (+X) side wall
    add_wall_with_board_gap(
        bm, uv, col, "x", -hx, -1.0,
        -hy, hy, z_cap_top, z_eave - 0.12,
        -0.36, 0.28, 1.24, 2.92,
        c_red_b, c_red_t,
        girt_zs=(1.64, 2.40),
        dangling_tilt_deg=11.0,
    )
    add_face(bm, uv, col, ((hx, -hy, z_cap_top), (hx, hy, z_cap_top), (hx, hy, z_eave - 0.12), (hx, -hy, z_eave - 0.12)), (1, 0, 0), MAT_RED, [c_red_b, c_red_b, c_red_t, c_red_t], "z")

    # Corner trim boards & horizontal belt trim (tucked strictly below eave soffit so nothing pokes through roof!)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx, cy = sx * hx, sy * hy
            mat_c = MAT_TRIM if not (sx > 0 and sy < 0) else MAT_WOOD
            cb, ct = (c_tr_b, c_tr_t) if mat_c == MAT_TRIM else (c_wd_b, c_wd_t)
            add_box(bm, uv, col, cx - 0.10, cx + 0.10, cy - 0.10, cy + 0.10, z_cap_top, z_eave - 0.22, mat_c, cb, ct, "z", skip_faces=("-z", "+z"))
    # Gable horizontal belt trim on front & rear (strictly inside +-hx so ends never poke past sloped eave!)
    add_box(bm, uv, col, -hx + 0.04, hx - 0.04, -hy - 0.08, -hy + 0.02, z_eave - 0.24, z_eave - 0.08, MAT_TRIM, c_tr_b, c_tr_t, "x")
    add_box(bm, uv, col, -hx + 0.04, hx - 0.04, hy - 0.02, hy + 0.08, z_eave - 0.24, z_eave - 0.08, MAT_TRIM, c_tr_b, c_tr_t, "x")

    # ------------------------------------------------------------------
    # 4) Front Open Double Barn Doorway + Crooked Left Door + Fallen Right Door
    # ------------------------------------------------------------------
    # Deep doorway reveal jambs & header closing wall thickness (-hy to -iy)
    add_box(bm, uv, col, -door_hx - 0.14, -door_hx + 0.02, -hy - 0.12, -iy + 0.02, door_z0, door_z1 + 0.16, MAT_TRIM, c_tr_b, c_tr_t, "z")
    add_box(bm, uv, col, door_hx - 0.02, door_hx + 0.14, -hy - 0.12, -iy + 0.02, door_z0, door_z1 + 0.16, MAT_TRIM, c_tr_b, c_tr_t, "z")
    add_box(bm, uv, col, -door_hx - 0.24, door_hx + 0.24, -hy - 0.14, -iy + 0.02, door_z1, door_z1 + 0.20, MAT_TRIM, c_tr_b, c_tr_t, "x")
    # Weathered sliding-door overhead track rail stub (classic prairie detail)
    add_box(bm, uv, col, -door_hx - 1.35, door_hx + 0.95, -hy - 0.22, -hy - 0.10, door_z1 + 0.22, door_z1 + 0.34, MAT_WOOD, c_wd_b, c_wd_t, "x")

    leaf_w = 1.64
    leaf_h = 3.36
    # LEFT BARN DOOR: hanging crookedly ajar off its upper hinge (lower iron strap hinge ripped/bent loose!)
    left_pivot = Vector((-door_hx + 0.02, -hy - 0.10, door_z1 - 0.10))
    m_left = (
        Matrix.Translation(left_pivot)
        @ Euler((math.radians(3.0), math.radians(10.0), math.radians(-24.0)), "XYZ").to_matrix().to_4x4()
        @ Matrix.Translation(Vector((0.0, 0.0, -(leaf_h - 0.12))))
    )
    add_barn_door_leaf(bm, uv, col, m_left, leaf_w, leaf_h, t=0.09, hinge_side="left", torn_lower_hinge=True)

    # Torn rusted iron hinge pintles left behind on the empty right doorway jamb where the fallen door hung!
    for pz in (door_z0 + 0.34, door_z1 - 0.34):
        add_box(bm, uv, col, door_hx - 0.04, door_hx + 0.12, -hy - 0.18, -hy - 0.10, pz - 0.055, pz + 0.055, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "x")
        add_box(bm, uv, col, door_hx - 0.06, door_hx - 0.01, -hy - 0.21, -hy - 0.15, pz - 0.03, pz + 0.08, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "z")

    # RIGHT BARN DOOR: completely detached, lying flat & slightly canted on the ground cleanly clear of left door!
    # Both rusted iron strap hinges are bent/ripped off the stile edge.
    fallen_center = Vector((1.66, -5.68, 0.08))
    m_fallen = (
        Matrix.Translation(fallen_center)
        @ Euler((math.radians(-87.8), math.radians(2.0), math.radians(-24.0)), "XYZ").to_matrix().to_4x4()
        @ Matrix.Translation(Vector((0.5 * leaf_w, 0.0, -0.5 * leaf_h)))
    )
    add_barn_door_leaf(bm, uv, col, m_fallen, leaf_w, leaf_h, t=0.09, hinge_side="right", broken_corner=True, torn_both_hinges=True)

    # Dark weathered rotten-timber / compacted-earth grounding apron beneath the fallen door down to Z = -0.60 m!
    # Inset cleanly beneath the door slab so no pale lip protrudes, flaring slightly into the slope.
    fd_local_corners = (
        Vector((-leaf_w + 0.09, 0.0, 0.09)),
        Vector((-0.09, 0.0, 0.09)),
        Vector((-0.09, 0.0, leaf_h - 0.09)),
        Vector((-leaf_w + 0.09, 0.0, leaf_h - 0.09)),
    )
    fd_top_pts = [m_fallen @ p for p in fd_local_corners]
    skirt_top = [Vector((p.x, p.y, max(0.01, p.z + 0.015))) for p in fd_top_pts]
    skirt_mid = Vector((sum(p.x for p in skirt_top) * 0.25, sum(p.y for p in skirt_top) * 0.25, 0.0))
    skirt_bot = [
        Vector((skirt_mid.x + (p.x - skirt_mid.x) * 1.08, skirt_mid.y + (p.y - skirt_mid.y) * 1.08, FALLEN_DOOR_SKIRT_Z0))
        for p in skirt_top
    ]
    c_sk_bot = safe_srgb_col(0.60, 0.59, 0.62)
    c_sk_top = safe_srgb_col(0.70, 0.68, 0.69)
    for i in range(4):
        j = (i + 1) % 4
        quad = (skirt_bot[i], skirt_bot[j], skirt_top[j], skirt_top[i])
        qmid = (skirt_bot[i] + skirt_bot[j] + skirt_top[j] + skirt_top[i]) * 0.25
        add_face(bm, uv, col, quad, Vector((qmid.x - skirt_mid.x, qmid.y - skirt_mid.y, 0.0)), MAT_WOOD, [c_sk_bot, c_sk_bot, c_sk_top, c_sk_top], "x")
    add_face(bm, uv, col, (skirt_bot[0], skirt_bot[3], skirt_bot[2], skirt_bot[1]), (0, 0, -1), MAT_WOOD, [c_sk_bot] * 4)

    # ------------------------------------------------------------------
    # 5) Upper Hayloft Opening + Crooked Left Shutter + Missing Right Shutter
    # ------------------------------------------------------------------
    # Deep loft reveal jambs, header & projecting weathered sill
    add_box(bm, uv, col, -loft_hx - 0.12, -loft_hx + 0.02, -hy - 0.11, -iy + 0.02, loft_z0, loft_z1, MAT_TRIM, c_tr_b, c_tr_t, "z")
    add_box(bm, uv, col, loft_hx - 0.02, loft_hx + 0.12, -hy - 0.11, -iy + 0.02, loft_z0, loft_z1, MAT_TRIM, c_tr_b, c_tr_t, "z")
    add_box(bm, uv, col, -loft_hx - 0.18, loft_hx + 0.18, -hy - 0.13, -iy + 0.02, loft_z1 - 0.02, loft_z1 + 0.14, MAT_TRIM, c_tr_b, c_tr_t, "x")
    add_box(bm, uv, col, -loft_hx - 0.16, loft_hx + 0.16, -hy - 0.22, -iy + 0.02, loft_z0 - 0.12, loft_z0 + 0.03, MAT_WOOD, c_wd_b, c_wd_t, "x")

    # Crooked left hayloft shutter swung open & drooping off its upper hinge (with crisp faded trim frame!)
    sh_w, sh_h = 0.88, loft_z1 - loft_z0 - 0.06
    m_shutter = (
        Matrix.Translation(Vector((-loft_hx - 0.06, -hy - 0.12, loft_z1 - 0.08)))
        @ Euler((math.radians(5.0), math.radians(-13.0), math.radians(-128.0)), "XYZ").to_matrix().to_4x4()
        @ Matrix.Translation(Vector((0.0, 0.0, -(sh_h - 0.08))))
    )
    add_transformed_box(bm, uv, col, m_shutter, 0.0, sh_w, -0.06, 0.0, 0.0, sh_h, MAT_RED, c_red_b, c_red_m, "z")
    # Trim frame on both faces of crooked shutter so it reads clearly whether swung past 90 deg or ajar!
    for y_t0, y_t1 in ((-0.085, -0.05), (-0.01, 0.035)):
        add_transformed_box(bm, uv, col, m_shutter, 0.0, 0.10, y_t0, y_t1, 0.0, sh_h, MAT_TRIM, c_tr_b, c_tr_t, "z")
        add_transformed_box(bm, uv, col, m_shutter, sh_w - 0.10, sh_w, y_t0, y_t1, 0.0, sh_h, MAT_TRIM, c_tr_b, c_tr_t, "z")
        add_transformed_box(bm, uv, col, m_shutter, 0.08, sh_w - 0.08, y_t0, y_t1, 0.0, 0.11, MAT_TRIM, c_tr_b, c_tr_t, "x")
        add_transformed_box(bm, uv, col, m_shutter, 0.08, sh_w - 0.08, y_t0, y_t1, sh_h - 0.11, sh_h, MAT_TRIM, c_tr_b, c_tr_t, "x")
    _add_oriented_brace(bm, uv, col, m_shutter, Vector((0.08, 0.015, 0.11)), Vector((sh_w - 0.08, 0.015, sh_h - 0.11)), 0.10, 0.04, MAT_TRIM, c_tr_b, c_tr_t)
    # Bold 3D rusted iron strap hinges & bolt heads on the crooked hayloft shutter (upper intact, lower ripped/bent!)
    add_transformed_box(bm, uv, col, m_shutter, -0.04, 0.44, 0.028, 0.062, sh_h - 0.24, sh_h - 0.15, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "x")
    for sbx in (0.10, 0.32):
        add_transformed_box(bm, uv, col, m_shutter, sbx - 0.02, sbx + 0.02, 0.058, 0.078, sh_h - 0.215, sh_h - 0.175, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "z")
    m_sh_bent = m_shutter @ Matrix.Translation(Vector((0.14, 0.045, 0.20))) @ Euler((math.radians(8.0), math.radians(14.0), math.radians(-18.0)), "XYZ").to_matrix().to_4x4()
    add_transformed_box(bm, uv, col, m_sh_bent, -0.22, 0.26, -0.02, 0.02, -0.042, 0.042, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "x")
    # Right hayloft shutter is MISSING — leave two lone broken rusted hinge stubs on the right jamb
    add_box(bm, uv, col, loft_hx + 0.02, loft_hx + 0.24, -hy - 0.14, -hy - 0.05, loft_z1 - 0.34, loft_z1 - 0.25, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "x")
    add_box(bm, uv, col, loft_hx + 0.02, loft_hx + 0.18, -hy - 0.14, -hy - 0.05, loft_z0 + 0.22, loft_z0 + 0.31, MAT_ROOF, COL_IRON_DARK, COL_IRON_LIGHT, "x")

    # ------------------------------------------------------------------
    # 6) Sagged Gambrel Roof with 2 Large Jagged Holes + Exposed Rafters/Purlins + Cupola
    # ------------------------------------------------------------------
    # Grid is ny=12 (Y=-4.24..+4.24, step ~0.71m), ns=10 (0..3 upper slope, 4..8 lower slope, 9 eave)
    # Hole 1 (+X Front-Right, clearly visible in Front 3/4): iy=2..6 (Y ~ -2.8..+0.7), is=2..6 (straddling knuckle!)
    holes_right = {
        (2, 3), (2, 4),
        (3, 2), (3, 3), (3, 4), (3, 5),
        (4, 2), (4, 3), (4, 4), (4, 5), (4, 6),
        (5, 3), (5, 4), (5, 5),
        (6, 4),
    }
    # Hole 2 (-X Back-Left, clearly visible in Rear 3/4): iy=5..9 (Y ~ -0.7..+2.8), is=2..6 (straddling knuckle!)
    holes_left = {
        (5, 4),
        (6, 3), (6, 4), (6, 5),
        (7, 2), (7, 3), (7, 4), (7, 5), (7, 6),
        (8, 2), (8, 3), (8, 4), (8, 5),
        (9, 3), (9, 4),
    }
    add_sagged_gambrel_roof_with_holes(bm, uv, col, holes_right, holes_left)
    add_cupola(bm, uv, col, cy=-2.05)

    # ------------------------------------------------------------------
    # 7) Side Lean-To Stall on +X (X = +4.80..+6.52, Y = -2.45..+3.05) with Roof Hole
    # ------------------------------------------------------------------
    # Shadowed enclosed stall interior floor & wall backing (MAT_WOOD cool slate-umber, no sky voids!)
    add_face(bm, uv, col, ((lt_x0 + 0.02, lt_y0 + 0.05, 0.12), (lt_x1 - 0.06, lt_y0 + 0.05, 0.12), (lt_x1 - 0.06, lt_y1 - 0.06, 0.12), (lt_x0 + 0.02, lt_y1 - 0.06, 0.12)), (0, 0, 1), MAT_WOOD, [COL_INTERIOR_FLOOR] * 4, "y")
    add_face(bm, uv, col, ((lt_x1 - 0.09, lt_y0 + 0.08, 0.44), (lt_x1 - 0.09, lt_y1 - 0.08, 0.44), (lt_x1 - 0.09, lt_y1 - 0.08, lt_z_out), (lt_x1 - 0.09, lt_y0 + 0.08, lt_z_out)), (-1, 0, 0), MAT_WOOD, [COL_INTERIOR_DARK] * 4, "z")
    add_face(bm, uv, col, ((lt_x1 - 0.09, lt_y1 - 0.09, 0.44), (lt_x0 + 0.02, lt_y1 - 0.09, 0.44), (lt_x0 + 0.02, lt_y1 - 0.09, lt_z_in), (lt_x1 - 0.09, lt_y1 - 0.09, lt_z_out)), (0, -1, 0), MAT_WOOD, [COL_INTERIOR_DARK] * 4, "z")

    # Outer lean-to walls: weathered red siding on +X (rear 2/3 closed, front bay open stall!) and +Y rear gable
    lt_open_y = lt_y0 + 1.85  # Front stall bay (-2.45..-0.60) open with timber posts!
    add_box(bm, uv, col, lt_x1 - 0.08, lt_x1 + 0.02, lt_open_y, lt_y1, 0.44, lt_z_out, MAT_RED, c_red_b, c_red_m, "z")
    # Rear (+Y) lean-to red plank wall (sloped top following roof!)
    add_face(bm, uv, col, ((lt_x1 + 0.02, lt_y1, 0.44), (lt_x0 - 0.02, lt_y1, 0.44), (lt_x0 - 0.02, lt_y1, lt_z_in - 0.06), (lt_x1 + 0.02, lt_y1, lt_z_out - 0.04)), (0, 1, 0), MAT_RED, [c_red_b, c_red_b, c_red_m, c_red_m], "z")

    # Stout weathered timber stall posts & outer eave header beam
    for py in (lt_y0 + 0.08, lt_open_y, lt_y1 - 0.08):
        add_box(bm, uv, col, lt_x1 - 0.14, lt_x1 + 0.04, py - 0.08, py + 0.08, 0.44, lt_z_out + 0.04, MAT_WOOD, c_wd_b, c_wd_t, "z")
    add_box(bm, uv, col, lt_x1 - 0.16, lt_x1 + 0.06, lt_y0 - 0.08, lt_y1 + 0.08, lt_z_out - 0.08, lt_z_out + 0.08, MAT_WOOD, c_wd_b, c_wd_t, "y")
    # Weathered horizontal stall rail across the open front bay (slightly canted!)
    add_beam(bm, uv, col, Vector((lt_x0 + 0.02, lt_y0 + 0.08, 1.12)), Vector((lt_x1 - 0.06, lt_y0 + 0.08, 0.96)), 0.12, 0.07, "xz", MAT_WOOD, c_wd_b, c_wd_t)

    # Lean-to roof grid with a jagged hole & exposed rafters/purlins!
    lt_ny, lt_nx = 7, 4
    lt_ry0, lt_ry1 = lt_y0 - 0.28, lt_y1 + 0.28
    lt_rx0, lt_rx1 = lt_x0 - 0.04, lt_x1 + 0.34
    lt_dz = 0.15
    lt_holes = {(1, 1), (2, 1), (2, 2), (3, 1), (3, 2), (4, 2)}

    def lt_pt(ix: int, iy: int) -> Vector:
        u = ix / lt_nx
        v = iy / lt_ny
        x = lt_rx0 + (lt_rx1 - lt_rx0) * u
        y = lt_ry0 + (lt_ry1 - lt_ry0) * v
        z = (lt_z_in + 0.08) + ((lt_z_out - 0.12) - (lt_z_in + 0.08)) * u
        # Slight sag in the middle of the lean-to eave
        z -= 0.06 * math.sin(v * math.pi) * u
        return Vector((x, y, z))

    lt_top = [[lt_pt(ix, iy) for ix in range(lt_nx + 1)] for iy in range(lt_ny + 1)]
    lt_n = Vector((lt_z_in - lt_z_out, 0.0, lt_rx1 - lt_rx0)).normalized()
    lt_bot = [[p - lt_n * lt_dz for p in row] for row in lt_top]

    c_rf_e, c_rf_p = ao_col(0.88, 0.06), ao_col(1.00, 0.0)
    for iy in range(lt_ny):
        for ix in range(lt_nx):
            if (iy, ix) in lt_holes:
                continue
            q_top = (lt_top[iy][ix], lt_top[iy + 1][ix], lt_top[iy + 1][ix + 1], lt_top[iy][ix + 1])
            q_bot = (lt_bot[iy][ix], lt_bot[iy][ix + 1], lt_bot[iy + 1][ix + 1], lt_bot[iy + 1][ix])
            add_face(bm, uv, col, q_top, lt_n, MAT_ROOF, [c_rf_p, c_rf_p, c_rf_e, c_rf_e], explicit_uvs=[((p.y + 3.0) / 2.2, (lt_rx1 - p.x) / 1.9) for p in q_top])
            add_face(bm, uv, col, q_bot, -lt_n, MAT_WOOD, [c_wd_b] * 4, "y")
            # Close slab thickness on boundaries & hole edges
            for need, quad, en in (
                (iy == 0 or (iy - 1, ix) in lt_holes, (lt_bot[iy][ix], lt_bot[iy][ix + 1], lt_top[iy][ix + 1], lt_top[iy][ix]), (0, -1, 0)),
                (iy == lt_ny - 1 or (iy + 1, ix) in lt_holes, (lt_bot[iy + 1][ix + 1], lt_bot[iy + 1][ix], lt_top[iy + 1][ix], lt_top[iy + 1][ix + 1]), (0, 1, 0)),
                (ix > 0 and (iy, ix - 1) in lt_holes, (lt_bot[iy + 1][ix], lt_bot[iy][ix], lt_top[iy][ix], lt_top[iy + 1][ix]), (-1, 0, 0.4)),
                (ix == lt_nx - 1 or (iy, ix + 1) in lt_holes, (lt_bot[iy][ix + 1], lt_bot[iy + 1][ix + 1], lt_top[iy + 1][ix + 1], lt_top[iy][ix + 1]), (1, 0, -0.4)),
            ):
                if need:
                    add_face(bm, uv, col, quad, en, MAT_WOOD, [c_wd_b, c_wd_b, c_wd_t, c_wd_t], "y")

    # Exposed lean-to rafters & purlins spanning across the lean-to roof hole (with 1 crooked snapped rafter + loose shingle edge!)
    for r_iy in range(1, lt_ny):
        p0 = lt_bot[r_iy][0] - lt_n * 0.05
        p1 = lt_bot[r_iy][lt_nx] - lt_n * 0.05
        if r_iy == 3:
            p_mid = p0.lerp(p1, 0.56) + Vector((0.0, 0.06, -0.14))
            add_beam(bm, uv, col, p0, p_mid, 0.11, 0.08, "xz", MAT_WOOD, c_wd_b, c_wd_t)
        else:
            add_beam(bm, uv, col, p0, p1, 0.11, 0.08, "xz", MAT_WOOD, c_wd_b, c_wd_t)
    for p_ix in (1, 2):
        add_beam(bm, uv, col, lt_bot[0][p_ix] - lt_n * 0.03, lt_bot[lt_ny][p_ix] - lt_n * 0.03, 0.08, 0.08, "yz", MAT_WOOD, c_wd_b, c_wd_t)
    # 2 loose canted shingle-board chunks clinging to the lean-to roof hole rim
    for lc_pt, (lrx, lry, lrz) in (
        (lt_top[2][1], (10.0, 16.0, -14.0)),
        (lt_top[4][3], (-12.0, 14.0, 11.0)),
    ):
        ly_ax = Vector((0.0, 1.0, 0.0))
        lx_ax = ly_ax.cross(lt_n).normalized()
        lxf = Matrix.Translation(lc_pt - lt_n * 0.04) @ Matrix((lx_ax, ly_ax, lt_n)).transposed().to_4x4() @ Euler((math.radians(lrx), math.radians(lry), math.radians(lrz)), "XYZ").to_matrix().to_4x4()
        add_transformed_box(bm, uv, col, lxf, -0.18, 0.18, -0.22, 0.22, -0.04, 0.02, MAT_WOOD, c_wd_b, c_wd_t, "y", skip_faces=("+z",))
        add_transformed_box(bm, uv, col, lxf, -0.18, 0.18, -0.22, 0.22, -0.04, 0.02, MAT_ROOF, c_rf_e, c_rf_p, "y", skip_faces=("-x", "+x", "-y", "+y", "-z"))

    # ------------------------------------------------------------------
    # 8) Weathered Side (-X) & Rear (+Y) Barn Windows / Boarded Openings
    # ------------------------------------------------------------------
    # Left (-X) wall: two weathered barn windows (one partially boarded with diagonal weathered planks)
    for wy_c, boarded in ((-1.45, True), (1.45, False)):
        wy0, wy1 = wy_c - 0.56, wy_c + 0.56
        wz0, wz1 = 1.78, 2.94
        # Shadowed interior backing plate proud of red siding by 2 cm
        add_face(bm, uv, col, ((-hx - 0.02, wy1, wz0), (-hx - 0.02, wy0, wz0), (-hx - 0.02, wy0, wz1), (-hx - 0.02, wy1, wz1)), (-1, 0, 0), MAT_ROOF, [COL_INTERIOR_DARK] * 4)
        # Faded trim casing
        add_box(bm, uv, col, -hx - 0.11, -hx + 0.02, wy0 - 0.09, wy0 + 0.02, wz0, wz1, MAT_TRIM, c_tr_b, c_tr_t, "z")
        add_box(bm, uv, col, -hx - 0.11, -hx + 0.02, wy1 - 0.02, wy1 + 0.09, wz0, wz1, MAT_TRIM, c_tr_b, c_tr_t, "z")
        add_box(bm, uv, col, -hx - 0.13, -hx + 0.02, wy0 - 0.14, wy1 + 0.14, wz1 - 0.02, wz1 + 0.11, MAT_TRIM, c_tr_b, c_tr_t, "y")
        add_box(bm, uv, col, -hx - 0.15, -hx + 0.02, wy0 - 0.12, wy1 + 0.12, wz0 - 0.10, wz0 + 0.02, MAT_WOOD, c_wd_b, c_wd_t, "y")
        # Broken/remaining cross muntin
        add_box(bm, uv, col, -hx - 0.065, -hx - 0.01, wy_c - 0.03, wy_c + 0.03, wz0 + 0.02, wz1 - 0.02, MAT_TRIM, c_tr_b, c_tr_t, "z")
        add_box(bm, uv, col, -hx - 0.065, -hx - 0.01, wy0 + 0.02, wy1 - 0.02, 0.5 * (wz0 + wz1) - 0.03, 0.5 * (wz0 + wz1) + 0.03, MAT_TRIM, c_tr_b, c_tr_t, "y")
        if boarded:
            add_beam(bm, uv, col, Vector((-hx - 0.11, wy0 - 0.10, wz0 + 0.22)), Vector((-hx - 0.11, wy1 + 0.10, wz1 - 0.34)), 0.16, 0.045, "yz", MAT_WOOD, c_wd_b, c_wd_t)
            add_beam(bm, uv, col, Vector((-hx - 0.11, wy0 - 0.06, wz1 - 0.24)), Vector((-hx - 0.11, wy1 + 0.08, wz0 + 0.42)), 0.15, 0.045, "yz", MAT_WOOD, c_wd_b, c_wd_t)

    # Rear (+Y) gable: upper weathered hay-vent opening + boarded lower rear barn door
    # Upper rear loft vent
    add_face(bm, uv, col, ((0.65, hy + 0.02, 4.95), (-0.65, hy + 0.02, 4.95), (-0.65, hy + 0.02, 6.15), (0.65, hy + 0.02, 6.15)), (0, 1, 0), MAT_ROOF, [COL_INTERIOR_DARK] * 4)
    add_box(bm, uv, col, -0.76, -0.64, hy - 0.02, hy + 0.11, 4.95, 6.15, MAT_TRIM, c_tr_b, c_tr_t, "z")
    add_box(bm, uv, col, 0.64, 0.76, hy - 0.02, hy + 0.11, 4.95, 6.15, MAT_TRIM, c_tr_b, c_tr_t, "z")
    add_box(bm, uv, col, -0.82, 0.82, hy - 0.02, hy + 0.13, 6.13, 6.26, MAT_TRIM, c_tr_b, c_tr_t, "x")
    add_box(bm, uv, col, -0.82, 0.82, hy - 0.02, hy + 0.15, 4.85, 4.97, MAT_WOOD, c_wd_b, c_wd_t, "x")
    for vz in (5.20, 5.48, 5.76):
        add_box(bm, uv, col, -0.64, 0.64, hy + 0.02, hy + 0.09, vz, vz + 0.09, MAT_WOOD, c_wd_b, c_wd_m, "x")

    # Lower rear boarded service door (X = -1.15..+1.15, Z = 0.92..3.15)
    add_face(bm, uv, col, ((1.05, hy + 0.02, z_cap_top), (-1.05, hy + 0.02, z_cap_top), (-1.05, hy + 0.02, 3.12), (1.05, hy + 0.02, 3.12)), (0, 1, 0), MAT_WOOD, [c_wd_b, c_wd_b, c_wd_m, c_wd_m], "z")
    add_box(bm, uv, col, -1.18, -1.04, hy - 0.02, hy + 0.12, z_cap_top, 3.14, MAT_TRIM, c_tr_b, c_tr_t, "z")
    add_box(bm, uv, col, 1.04, 1.18, hy - 0.02, hy + 0.12, z_cap_top, 3.14, MAT_TRIM, c_tr_b, c_tr_t, "z")
    add_box(bm, uv, col, -1.26, 1.26, hy - 0.02, hy + 0.14, 3.12, 3.28, MAT_TRIM, c_tr_b, c_tr_t, "x")
    add_beam(bm, uv, col, Vector((-1.15, hy + 0.11, 1.48)), Vector((1.15, hy + 0.11, 2.38)), 0.17, 0.05, "xz", MAT_WOOD, c_wd_b, c_wd_t)
    add_beam(bm, uv, col, Vector((-1.15, hy + 0.11, 2.55)), Vector((1.15, hy + 0.11, 1.75)), 0.16, 0.05, "xz", MAT_WOOD, c_wd_b, c_wd_t)

    # ------------------------------------------------------------------
    # 9) Grounded Abandonment Storytelling (wagon wheel, feed trough, fallen planks, corner rubble)
    # ------------------------------------------------------------------
    add_grounded_story_props(bm, uv, col)

    # Triangulate & convert BMesh to Blender mesh
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    # Smooth shading by default with selective sharp architectural creases (~45 deg + explicit knuckle creases)
    # Keeps curved wheel hub/rim, iron pulley, and sagged gambrel roof smooth while hard masonry/timber corners stay crisp!
    mod = obj.modifiers.new(name="SelectiveSharp", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(45.0)
    mod.use_edge_sharp = True

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# Materials, glTF export & programmatic contract verification
# ---------------------------------------------------------------------------


def make_material(name: str, image_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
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
        raise RuntimeError(f"export failed: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "red" in raw:
            name = "abandoned_barn_red.png"
        elif "wood" in raw:
            name = "abandoned_barn_wood.png"
        elif "roof" in raw:
            name = "abandoned_barn_roof.png"
        elif "trim" in raw:
            name = "abandoned_barn_trim.png"
        else:
            name = "abandoned_barn_stone.png"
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
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


def _read_accessor(doc: dict, blob: bytes, index: int):
    acc = doc["accessors"][index]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    atype, ctype = acc["type"], acc["componentType"]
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
        return [tuple(v / 65535.0 for v in struct.unpack_from(f"<{comps}H", blob, start + i * stride)) for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5126:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 4)
        return [struct.unpack_from(f"<{comps}f", blob, start + i * stride) for i in range(acc["count"])]
    raise RuntimeError(f"Unsupported accessor type={atype} componentType={ctype}")


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"unexpected node transform '{k}'"

    assert len(doc.get("materials", [])) == 5, f"expected 5 materials, got {len(doc.get('materials', []))}"
    for mat in doc["materials"]:
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor") == 0.0

    mins, maxs = [math.inf] * 3, [-math.inf] * 3
    max_r, total_tris = 0.0, 0
    c0_min, c0_max = 1.0, 0.0
    surfaces = []
    tris_data: list[tuple[str, tuple[float, float, float], Vector]] = []

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "COLOR_0" in attrs and "COLOR_1" not in attrs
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
        surfaces.append(dict(material=mat_name, triangles=tri_count, transparency="none", alpha_scissor_threshold=None, cull_disabled=False, vertex_color=True))
        for t in range(tri_count):
            p0, p1, p2 = Vector(positions[indices[t * 3]]), Vector(positions[indices[t * 3 + 1]]), Vector(positions[indices[t * 3 + 2]])
            cen = ((p0.x + p1.x + p2.x) / 3.0, (p0.y + p1.y + p2.y) / 3.0, (p0.z + p1.z + p2.z) / 3.0)
            fn = (p1 - p0).cross(p2 - p0)
            if fn.length > 1e-8:
                tris_data.append((mat_name, cen, fn.normalized()))

    assert abs(mins[1] - FOOT_Z0) < 0.01, f"buried footing min Y={mins[1]} != {FOOT_Z0}"
    assert 9.8 <= maxs[1] <= 12.2, f"above-ground height max Y={maxs[1]} outside [9.8, 12.2]"
    assert 4800 <= total_tris <= 7600, f"tris={total_tris} outside 4800..7600"
    assert c0_min >= 0.27, f"linear COLOR_0 min={c0_min:.4f} < 0.27 (sRGB 0.55 floor)"
    assert c0_min < 0.85 and c0_max > 0.70, f"suspicious COLOR_0 range [{c0_min:.4f}, {c0_max:.4f}]"

    def check_dir(label: str, mat_filter: str, pred, axis: int, sign: float) -> None:
        hits, wrong = 0, 0
        for mname, cen, fn in tris_data:
            if mname != mat_filter or not pred(cen) or abs(fn[axis]) < 0.50:
                continue
            if fn[axis] * sign > 0.50:
                hits += 1
            else:
                wrong += 1
        assert hits > 0 and wrong == 0, f"normal check '{label}' FAILED (hits={hits}, wrong={wrong})"

    # Blender (x, y, z) -> glTF (x, z, -y)
    check_dir("plinth_bottom", "Stone", lambda c: c[1] < -1.19, axis=1, sign=-1.0)
    check_dir("front_red_wall", "RedSiding", lambda c: 1.1 < c[1] < 4.0 and abs(c[2] - BARN_HY) < 0.02, axis=2, sign=1.0)
    check_dir("rear_red_wall", "RedSiding", lambda c: 1.1 < c[1] < 4.0 and abs(c[2] + BARN_HY) < 0.02, axis=2, sign=-1.0)
    check_dir("left_red_wall", "RedSiding", lambda c: 1.1 < c[1] < 4.0 and abs(c[0] + BARN_HX) < 0.02, axis=0, sign=-1.0)
    check_dir("right_red_wall", "RedSiding", lambda c: 1.1 < c[1] < 4.0 and abs(c[0] - BARN_HX) < 0.02, axis=0, sign=1.0)
    # Main gambrel roof slopes (exclude small iron shutter hinges, iron hoist rail under hood, and cupola weathervane)
    check_dir(
        "roof_up", "Roof",
        lambda c: (
            4.2 < c[1] < 8.78
            and 0.35 < abs(c[0]) < 5.3
            and abs(c[2]) < ROOF_EY + 0.02
            and not (c[2] > BARN_HY - 0.15 and abs(c[0]) < 2.2 and c[1] < 6.6)
        ),
        axis=1, sign=1.0,
    )
    check_dir("interior_floor_up", "Wood", lambda c: abs(c[1] - 0.14) < 0.02 and abs(c[0]) < 4.4 and abs(c[2]) < 3.3, axis=1, sign=1.0)
    # Fallen door X-braced outer face sits proudly facing UP (+Y in glTF) in front of doorway
    fallen_trim_up = sum(1 for m, c, fn in tris_data if m == "Trim" and c[2] > BARN_HY + 0.5 and fn[1] > 0.85)
    fallen_red_up = sum(1 for m, c, fn in tris_data if m == "RedSiding" and c[2] > BARN_HY + 0.5 and fn[1] > 0.85)
    assert fallen_trim_up >= 10 and fallen_red_up >= 2, f"fallen door top faces missing (trim={fallen_trim_up}, red={fallen_red_up})"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    return dict(
        id=ASSET_ID,
        triangles=total_tris,
        height_m=size[1],
        above_ground_m=round(maxs[1], 3),
        footprint_radius_m=round(max_r, 3),
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_size_m=size,
        material_count=len(doc["materials"]),
        surfaces=surfaces,
        c0_min=round(c0_min, 4),
        c0_max=round(c0_max, 4),
    )


# ---------------------------------------------------------------------------
# Cycles studio preview (Front 3/4 + Rear 3/4 side-by-side with Z = 0 datum)
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, rgba, alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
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
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def render_preview(barn: bpy.types.Object) -> None:
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    # Left: Front 3/4 (yaw=-38 deg -> front -Y doorway, crooked & fallen doors, hayloft + hood, +X gambrel roof hole & lean-to hole)
    # Right: Rear 3/4 (yaw=+142 deg -> rear +Y gable, -X wall & boarded windows, -X gambrel roof hole & central ridge sag)
    created = []
    for x_pos, yaw_deg, name in ((-8.6, -38.0, "barn_front34"), (8.6, 142.0, "barn_rear34")):
        dup = barn.copy()
        dup.name = name
        dup.location = (x_pos, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    # Translucent prairie ground plane at Z = 0.0 m + crisp datum line so buried foundation shows clearly
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gp = bpy.context.active_object
    gp.scale = (38.0, 20.0, 1.0)
    gp.data.materials.append(_make_simple_mat("PrairieDatum", (0.48, 0.44, 0.28, 1.0), alpha=0.45))
    created.append(gp)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -9.95, 0.0))
    dl = bpy.context.active_object
    dl.scale = (38.0, 0.06, 0.06)
    dl.data.materials.append(_make_simple_mat("DatumLine", (0.94, 0.97, 1.0, 1.0), alpha=0.95))
    created.append(dl)

    bpy.context.view_layer.update()
    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for dup in created[:2]:
        for vert in dup.data.vertices:
            w = dup.matrix_world @ vert.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    centre, span = (mn + mx) * 0.5, mx - mn

    scene = bpy.context.scene
    scene.render.resolution_x = 1800
    scene.render.resolution_y = 840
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
        bg.inputs[0].default_value = (0.52, 0.64, 0.76, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.95, 0.86)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-28))

    bpy.ops.object.light_add(type="AREA", location=(12.0, -24.0, 11.0))
    fill = bpy.context.active_object
    fill.data.energy = 950.0
    fill.data.size = 24.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.08
    height = span.z * 1.35
    if width * scene.render.resolution_y / scene.render.resolution_x < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 180.0
    _aim_camera(cam, centre + Vector((0.0, -(span.y * 0.5 + 38.0), span.z * 0.86)), centre + Vector((0.0, 0.0, 0.25)))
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


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    tex_paths = generate_textures()
    mats = {
        "Stone": make_material("Stone", tex_paths["stone"]),
        "RedSiding": make_material("RedSiding", tex_paths["red"]),
        "Wood": make_material("Wood", tex_paths["wood"]),
        "Roof": make_material("Roof", tex_paths["roof"]),
        "Trim": make_material("Trim", tex_paths["trim"]),
    }

    barn = build_abandoned_barn(mats)
    gltf_path = export_gltf(barn)
    info = verify_gltf(gltf_path)
    print(
        f"VERIFIED {ASSET_ID}: tris={info['triangles']} mats={info['material_count']} "
        f"above_ground_m={info['above_ground_m']} aabb_min={info['aabb_min_m']} "
        f"aabb_size={info['aabb_size_m']} footprint_r={info['footprint_radius_m']} "
        f"c0=[{info['c0_min']}, {info['c0_max']}]"
    )
    print("SURFACES:", json.dumps(info["surfaces"]))

    render_preview(barn)
    print("PP_ABANDONED_BARN_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
