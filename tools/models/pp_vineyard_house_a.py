# SPDX-License-Identifier: CC0-1.0
"""Final pass: two-storey wine-village house `pp_vineyard_house_a`.

Warm plaster walls, low terracotta hip roof, chamfered terrace-stone plinth
and quoins, paired painted shutters, recessed oak door with iron hardware,
stoop, and doorway sub-stairs. Authors the shared architecture maps named
in docs/courses/vineyard-kit.md.

Blender Z-up, 1 unit = 1 m. Front door faces Blender +Y (glTF -Z).
Ground line Z = 0. Buried plinth and sub-stairs reach Z = -2.55 m so a
35 deg downhill eave stays seated. Spec -1.20 m was too shallow for this
footprint.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_vineyard_house_a.py"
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
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_vineyard_house_a"
# 35 deg downhill eave at Y ~= 3.20 drops 3.20 * tan(35) ~= 2.24 m.
# -1.20 m left the downhill plinth and eave hanging; -2.55 m seats them.
FOOT_Z0 = -2.55
RIDGE_Z = 7.40
WALL = 0.30

# Core plaster walls. Hip eaves and the stoop fill the 7.20 x 6.40 m plan.
X0, X1 = -3.10, 3.10
Y0, Y1 = -2.50, 2.50
XI0, XI1 = X0 + WALL, X1 - WALL
YI0, YI1 = Y0 + WALL, Y1 - WALL

PLINTH_TOP = 0.42
WALL_TOP = 5.82
STOREY_Z = 3.18

# Hip roof eaves sit on the spec footprint.
EX0, EX1 = -3.60, 3.60
EY0, EY1 = -3.20, 3.20
ROOF_DZ = 0.20
# Equal-pitch hips: inset equals half the eave depth.
HIP_INSET = 0.5 * (EY1 - EY0)
RX0, RX1 = EX0 + HIP_INSET, EX1 - HIP_INSET

# Door on +Y, slightly left of centre.
DOOR_W = 1.08
DOOR_X0 = -1.22
DOOR_X1 = DOOR_X0 + DOOR_W
DOOR_TOP = 2.28
DOOR_RECESS = 0.24

# Ground-floor shuttered window, right of the door.
GWIN_X0, GWIN_X1 = 0.42, 1.38
GWIN_Z0, GWIN_Z1 = 1.18, 2.22

# Upper windows sit inboard so both shutter leaves clear the corner quoins.
UWIN_Z0, UWIN_Z1 = 3.62, 4.78
FWIN_A = (-2.02, -1.08)
FWIN_B = (1.04, 1.98)
BWIN_A = (-1.92, -0.96)
BWIN_B = (0.92, 1.88)
SWIN_Y0, SWIN_Y1 = -0.52, 0.52
BWIN_G = (-0.42, 0.42)
BWIN_GZ0, BWIN_GZ1 = 1.22, 2.18

STONE_BLOCK_W = 0.50
STONE_BLOCK_H = 0.28
QUOIN_CH = 0.058
PLINTH_CH = 0.10

MAT_STONE = 0
MAT_PLASTER = 1
MAT_WOOD = 2
MAT_ROOF = 3
MAT_GLASS = 4
MAT_SHUTTER = 5
MAT_IRON = 6

TEX_PLASTER = "plaster_warm_wine.png"
TEX_ROOF = "roof_terracotta_wine.png"
TEX_STONE = "stone_terrace_ashlar.png"
TEX_WOOD = "wood_vineyard_oak.png"
TEX_GLASS = "glass_warm_wine.png"
TEX_IRON = "mat_forged_iron.png"

MATERIAL_DEFS = [
    ("Stone", TEX_STONE, None, 0.80, 0.0),
    ("Plaster", TEX_PLASTER, None, 0.88, 0.0),
    ("Wood", TEX_WOOD, None, 0.72, 0.0),
    ("Roof", TEX_ROOF, None, 0.58, 0.0),
    ("Glass", TEX_GLASS, None, 0.28, 0.0),
    ("Shutter", TEX_PLASTER, 0x5E8A56, 0.70, 0.0),
    ("Iron", TEX_IRON, None, 0.50, 0.72),
]


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (((h >> 16) & 0xFF) / 255.0, ((h >> 8) & 0xFF) / 255.0, (h & 0xFF) / 255.0)


def srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def srgb_to_lin(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(v: float, cool: float = 0.0, warm: float = 0.0) -> tuple[float, float, float, float]:
    """sRGB vertex colour kept >= 0.66 so linear COLOR_0 stays above 0.27."""
    v = max(0.66, min(1.0, v))
    return (
        clamp01(v - cool * 0.038 + warm * 0.025),
        clamp01(v - cool * 0.012 + warm * 0.012),
        clamp01(v + cool * 0.034 - warm * 0.020),
        1.0,
    )


def _fract(x: float) -> float:
    return x - math.floor(x)


def _hash2(x: int, y: int, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def _vnoise(u: float, v: float, px: int, py: int, seed: float) -> float:
    x, y = u * px, v * py
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    ux, uy = fx * fx * (3.0 - 2.0 * fx), fy * fy * (3.0 - 2.0 * fy)
    x0, x1 = ix % px, (ix + 1) % px
    y0, y1 = iy % py, (iy + 1) % py
    a, b = _hash2(x0, y0, seed), _hash2(x1, y0, seed)
    c, d = _hash2(x0, y1, seed), _hash2(x1, y1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _fbm(u: float, v: float, fx: int, fy: int, octaves: int, seed: float) -> float:
    val, amp, norm = 0.0, 0.5, 0.0
    for o in range(octaves):
        val += amp * _vnoise(u, v, fx, fy, seed + o * 13.7)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / max(norm, 1e-6)


def _boost_luma(r: float, g: float, b: float, floor: float = 0.185) -> tuple[float, float, float]:
    lum = srgb_lum((r, g, b))
    if lum < floor:
        s = floor / max(lum, 1e-4)
        r, g, b = r * s, g * s, b * s
    return (clamp01(r), clamp01(g), clamp01(b))


def _paint_png(filename: str, size: int, pixel_fn, rewrite: bool = False) -> str:
    path = os.path.join(TEX_DIR, filename)
    if os.path.isfile(path) and not rewrite:
        print(f"reuse {path}")
        return path
    os.makedirs(TEX_DIR, exist_ok=True)
    img = bpy.data.images.new(filename, size, size, alpha=False)
    buf = [0.0] * (size * size * 4)
    min_lum, max_lum, sum_lum = 1.0, 0.0, 0.0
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
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} (luma min={min_lum:.3f} avg={avg_lum:.3f} max={max_lum:.3f})")
    return path


def generate_textures() -> dict[str, str]:
    """Finish the shared 512x512 wine-village maps this id authors."""

    plaster_base = hex_srgb(0xE2D0B0)

    def plaster_px(u: float, v: float) -> tuple[float, float, float]:
        n_macro = _fbm(u, v, 3, 3, 4, 21.7)
        n_trowel = _fbm(u * 1.4, v * 0.55, 8, 3, 4, 38.1)
        n_wash = _fbm(u, v, 5, 5, 3, 44.8)
        n_fine = _fbm(u, v, 16, 16, 2, 54.3)
        tone = (
            0.900
            + 0.170 * (n_macro - 0.5)
            + 0.130 * (n_trowel - 0.5)
            + 0.070 * (n_wash - 0.5)
            + 0.035 * (n_fine - 0.5)
        )
        warm = (n_macro - 0.5) * 0.055 + (n_wash - 0.5) * 0.030
        r = plaster_base[0] * tone + warm
        g = plaster_base[1] * tone + warm * 0.40
        b = plaster_base[2] * tone - warm * 0.32
        return (min(0.895, r), min(0.858, g), min(0.752, b))

    terra = hex_srgb(0xB0573E)

    def roof_px(u: float, v: float) -> tuple[float, float, float]:
        cols, rows = 9, 8
        row = int(v * rows) % rows
        v_loc = (v * rows) % 1.0
        stagger = 0.50 if row % 2 else 0.0
        uu = (u + stagger / cols) % 1.0
        col = int(uu * cols) % cols
        u_loc = (uu * cols) % 1.0
        h_tone = _hash2(col, row, 11.3)
        h_hue = _hash2(col + 19, row + 13, 17.9)
        tone = 0.82 + 0.30 * h_tone
        warm = (h_hue - 0.5) * 0.070
        arch = math.sin(u_loc * math.pi)
        barrel = 0.70 + 0.40 * (arch ** 0.62)
        valley = 0.62 + 0.38 * clamp01(min(u_loc, 1.0 - u_loc) / 0.10)
        if v_loc < 0.12:
            course = 0.58 + 0.34 * (v_loc / 0.12)
        elif v_loc < 0.22:
            course = 1.14 - 0.10 * ((v_loc - 0.12) / 0.10)
        else:
            course = 1.04 - 0.14 * ((v_loc - 0.22) / 0.78)
        clay = 0.92 + 0.12 * _fbm(u, v, 7, 7, 3, 71.2)
        sc = tone * barrel * valley * course * clay
        r = (terra[0] + warm * 0.70) * sc
        g = (terra[1] + warm * 0.42) * sc
        b = (terra[2] - warm * 0.18) * sc
        return _boost_luma(r, g, b, 0.195)

    stone = hex_srgb(0x8C8474)
    row_cuts = (
        (0.00, 0.26, 0.52, 0.77, 1.00),
        (0.00, 0.21, 0.47, 0.74, 1.00),
        (0.00, 0.29, 0.56, 0.82, 1.00),
        (0.00, 0.18, 0.44, 0.73, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        vv = (v + (_fbm(u, v, 4, 4, 2, 2.9) - 0.5) * 0.010) % 1.0
        uu = (u + (_fbm(u, v, 4, 4, 2, 7.4) - 0.5) * 0.008) % 1.0
        row = int(vv * rows) % rows
        v_loc = (vv * rows) % 1.0
        cuts = row_cuts[row]
        col, u0, u1 = 0, 0.0, 1.0
        for ci in range(len(cuts) - 1):
            if cuts[ci] <= uu < cuts[ci + 1]:
                col, u0, u1 = ci, cuts[ci], cuts[ci + 1]
                break
        tone = 0.86 + 0.24 * _hash2(col, row, 2.4)
        warm = (_hash2(col + 11, row + 5, 4.1) - 0.5) * 0.055
        grain = 0.90 + 0.14 * _fbm(u, v, 6, 6, 3, 5.6)
        bevel = 1.0 + 0.090 * clamp01((v_loc - 0.78) / 0.16) - 0.080 * clamp01((0.18 - v_loc) / 0.14)
        edge_v = min(v_loc, 1.0 - v_loc)
        edge_u = min(uu - u0, u1 - uu) * rows
        m_fac = min(clamp01(edge_v / 0.070), clamp01(edge_u / 0.070))
        m = m_fac * m_fac * (3.0 - 2.0 * m_fac)
        sr = (stone[0] + warm) * tone * grain * bevel
        sg = (stone[1] + warm * 0.55) * tone * grain * bevel
        sb = (stone[2] + warm * 0.20) * tone * grain * bevel
        mortar = hex_srgb(0x5E584E)
        r = mortar[0] + (sr - mortar[0]) * m
        g = mortar[1] + (sg - mortar[1]) * m
        b = mortar[2] + (sb - mortar[2]) * m
        return _boost_luma(r, g, b, 0.20)

    oak = hex_srgb(0x8E623C)

    def wood_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 5
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 5, 4.4)
        h2 = _hash2(plank + 17, 9, 8.6)
        tone = 0.86 + 0.22 * h1
        warm = (h2 - 0.5) * 0.048
        u_warp = (u + (_fbm(u, v, 4, 2, 2, 16.4) - 0.5) * 0.045) % 1.0
        grain = (
            0.84
            + 0.20 * _fbm(u_warp, v, 12, 2, 4, 20.6)
            + 0.07 * (_fbm(u_warp, v, 26, 3, 2, 29.2) - 0.5)
        )
        ring = 0.94 + 0.06 * math.sin((u_warp * 38.0 + _fbm(u, v, 3, 2, 2, 11.0) * 4.0) * math.pi)
        seam = 0.70 + 0.30 * clamp01(min(u_loc, 1.0 - u_loc) / 0.055)
        weather = 0.93 + 0.07 * math.sin(v * 2.0 * math.pi + h1 * 4.5)
        sc = tone * grain * ring * seam * weather
        r = (oak[0] + warm) * sc
        g = (oak[1] + warm * 0.48) * sc
        b = (oak[2] - warm * 0.22) * sc
        return _boost_luma(r, g, b, 0.20)

    def glass_px(u: float, v: float) -> tuple[float, float, float]:
        warm = math.exp(-((u - 0.50) ** 2) / 0.18 - ((v - 0.30) ** 2) / 0.15)
        r = 0.34 + 0.48 * warm + 0.07 * v
        g = 0.30 + 0.36 * warm + 0.09 * v
        b = 0.24 + 0.12 * warm + 0.13 * v
        diag = u * 0.82 + v * 0.62
        streak1 = math.exp(-((diag - 0.88) ** 2) / 0.008)
        streak2 = math.exp(-((diag - 1.16) ** 2) / 0.0032) * 0.70
        sky = clamp01((v - 0.55) / 0.40)
        refl = max(0.0, min(1.0, (streak1 + streak2) * (0.42 + 0.58 * v) + 0.18 * sky))
        r = r * (1.0 - 0.50 * refl) + 0.80 * (0.50 * refl)
        g = g * (1.0 - 0.50 * refl) + 0.76 * (0.50 * refl)
        b = b * (1.0 - 0.50 * refl) + 0.66 * (0.50 * refl)
        edge = min(u, 1.0 - u, v, 1.0 - v)
        ao = 0.70 + 0.30 * min(1.0, edge / 0.11)
        return _boost_luma(r * ao, g * ao, b * ao, 0.20)

    iron_path = os.path.join(TEX_DIR, TEX_IRON)
    if not os.path.isfile(iron_path):
        raise FileNotFoundError(f"missing shared iron map {iron_path}")

    return {
        "plaster": _paint_png(TEX_PLASTER, 512, plaster_px, rewrite=True),
        "roof": _paint_png(TEX_ROOF, 512, roof_px, rewrite=True),
        "stone": _paint_png(TEX_STONE, 512, stone_px, rewrite=True),
        "wood": _paint_png(TEX_WOOD, 512, wood_px, rewrite=True),
        "glass": _paint_png(TEX_GLASS, 512, glass_px, rewrite=True),
        "iron": iron_path,
    }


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


def _plaster_uv(p: Vector, n: Vector) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x / 2.6, p.y / 2.6)
    if ay >= ax:
        return (p.x / 2.6, p.z / 2.6)
    return (p.y / 2.6, p.z / 2.6)


def _wood_uv(p: Vector, n: Vector, grain_axis: str = "z") -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if grain_axis == "z":
        across, along = (p.x if ay >= ax else p.y), p.z
    elif grain_axis == "x":
        across, along = (p.z if ay >= az else p.y), p.x
    else:
        across, along = (p.z if ax >= az else p.x), p.y
    return (across / 0.90, along / 1.45)


def _roof_uv_y(p: Vector) -> tuple[float, float]:
    hy = 0.5 * (EY1 - EY0)
    rcy = 0.5 * (EY0 + EY1)
    slope = (RIDGE_Z - _eave_z()) / hy
    cos_y = 1.0 / math.sqrt(1.0 + slope * slope)
    return (p.x / 1.35, (hy - abs(p.y - rcy)) / (cos_y * 1.35))


def _roof_uv_x(p: Vector) -> tuple[float, float]:
    hx = HIP_INSET
    slope = (RIDGE_Z - _eave_z()) / hx
    cos_x = 1.0 / math.sqrt(1.0 + slope * slope)
    dist = (p.x - EX0) if p.x < RX0 else (EX1 - p.x)
    return (p.y / 1.35, dist / (cos_x * 1.35))


def _eave_z() -> float:
    # Low wine-country pitch: ridge 7.40, eaves ~5.78.
    return 5.78


def add_face(
    bm, uv, col, corners, expected_normal, material: int,
    colors=None, grain_axis: str = "z", explicit_uvs=None,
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
    face.smooth = True
    n = _face_normal(pts)
    for idx, (loop, p) in enumerate(zip(face.loops, pts)):
        if uvs is not None:
            loop[uv].uv = uvs[idx]
        elif material == MAT_STONE:
            loop[uv].uv = _stone_uv(p, n)
        elif material in (MAT_WOOD, MAT_IRON):
            loop[uv].uv = _wood_uv(p, n, grain_axis)
        elif material == MAT_ROOF:
            loop[uv].uv = _roof_uv_y(p) if abs(n.y) >= abs(n.x) else _roof_uv_x(p)
        elif material == MAT_GLASS:
            loop[uv].uv = (0.5, 0.5)
        else:
            loop[uv].uv = _plaster_uv(p, n)
        loop[col] = cols[idx]


def add_box(
    bm, uv, col,
    x0: float, x1: float, y0: float, y1: float, z0: float, z1: float,
    material: int,
    col_bot=None, col_top=None,
    grain_axis: str = "auto",
    skip_faces: tuple[str, ...] = (),
) -> None:
    if x1 - x0 <= 1e-6 or y1 - y0 <= 1e-6 or z1 - z0 <= 1e-6:
        return
    if col_bot is None:
        col_bot = ao_col(0.86, 0.04)
    if col_top is None:
        col_top = ao_col(0.98, 0.0)
    if grain_axis == "auto":
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        grain_axis = "z" if (dz >= dx and dz >= dy) else ("x" if dx >= dy else "y")
    c000, c100 = Vector((x0, y0, z0)), Vector((x1, y0, z0))
    c110, c010 = Vector((x1, y1, z0)), Vector((x0, y1, z0))
    c001, c101 = Vector((x0, y0, z1)), Vector((x1, y0, z1))
    c111, c011 = Vector((x1, y1, z1)), Vector((x0, y1, z1))
    for tag, pts, n, cols in (
        ("-y", (c000, c100, c101, c001), Vector((0, -1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+x", (c100, c110, c111, c101), Vector((1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+y", (c110, c010, c011, c111), Vector((0, 1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("-x", (c010, c000, c001, c011), Vector((-1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+z", (c001, c101, c111, c011), Vector((0, 0, 1)), [col_top] * 4),
        ("-z", (c000, c010, c110, c100), Vector((0, 0, -1)), [col_bot] * 4),
    ):
        if tag not in skip_faces:
            add_face(bm, uv, col, pts, n, material, colors=cols, grain_axis=grain_axis)


def _oct_ring(x0: float, x1: float, y0: float, y1: float, z: float, ch: float) -> list[Vector]:
    c = min(ch, (x1 - x0) * 0.24, (y1 - y0) * 0.24)
    return [
        Vector((x0 + c, y0, z)), Vector((x1 - c, y0, z)),
        Vector((x1, y0 + c, z)), Vector((x1, y1 - c, z)),
        Vector((x1 - c, y1, z)), Vector((x0 + c, y1, z)),
        Vector((x0, y1 - c, z)), Vector((x0, y0 + c, z)),
    ]


def add_chamfered_frustum(
    bm, uv, col,
    bx0: float, bx1: float, by0: float, by1: float,
    tx0: float, tx1: float, ty0: float, ty1: float,
    z0: float, z1: float,
    material: int, col_bot, col_top,
    ch: float = 0.08,
    cap_bottom: bool = True, cap_top: bool = True,
) -> None:
    if z1 - z0 <= 1e-6:
        return
    b = _oct_ring(bx0, bx1, by0, by1, z0, ch)
    t = _oct_ring(tx0, tx1, ty0, ty1, z1, ch)
    centre = Vector((0.5 * (bx0 + bx1), 0.5 * (by0 + by1), 0.5 * (z0 + z1)))
    for i in range(8):
        j = (i + 1) % 8
        quad = (b[i], b[j], t[j], t[i])
        mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
        out_hint = Vector((mid.x - centre.x, mid.y - centre.y, 0.0))
        n_real = _face_normal(list(quad))
        if n_real.dot(out_hint) < 0.0:
            n_real = -n_real
        add_face(bm, uv, col, quad, n_real, material, [col_bot, col_bot, col_top, col_top])
    if cap_top:
        add_face(bm, uv, col, t, Vector((0, 0, 1)), material, [col_top] * 8)
    if cap_bottom:
        add_face(bm, uv, col, list(reversed(b)), Vector((0, 0, -1)), material, [col_bot] * 8)


def add_chamfered_box(
    bm, uv, col,
    x0: float, x1: float, y0: float, y1: float, z0: float, z1: float,
    material: int, col_bot=None, col_top=None, ch: float = 0.04,
) -> None:
    if col_bot is None:
        col_bot = ao_col(0.86, 0.04)
    if col_top is None:
        col_top = ao_col(0.98, 0.0)
    add_chamfered_frustum(
        bm, uv, col, x0, x1, y0, y1, x0, x1, y0, y1, z0, z1,
        material, col_bot, col_top, ch=ch, cap_bottom=True, cap_top=True,
    )


def add_frustum(
    bm, uv, col,
    cx: float, cy: float, z0: float, z1: float,
    hx0: float, hy0: float, hx1: float, hy1: float,
    material: int, col_bot, col_top,
    cap_bottom: bool = False, cap_top: bool = False,
) -> None:
    b = [
        Vector((cx - hx0, cy - hy0, z0)), Vector((cx + hx0, cy - hy0, z0)),
        Vector((cx + hx0, cy + hy0, z0)), Vector((cx - hx0, cy + hy0, z0)),
    ]
    t = [
        Vector((cx - hx1, cy - hy1, z1)), Vector((cx + hx1, cy - hy1, z1)),
        Vector((cx + hx1, cy + hy1, z1)), Vector((cx - hx1, cy + hy1, z1)),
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
        add_face(bm, uv, col, quad, n_real, material, [col_bot, col_bot, col_top, col_top])
    if cap_top:
        add_face(bm, uv, col, (t[0], t[1], t[2], t[3]), Vector((0, 0, 1)), material, [col_top] * 4)
    if cap_bottom:
        add_face(bm, uv, col, (b[0], b[3], b[2], b[1]), Vector((0, 0, -1)), material, [col_bot] * 4)


def _wall_box(
    bm, uv, col, wall_axis: str, outer_coord: float, sign: float,
    u0: float, u1: float, d_in: float, d_out: float, z0: float, z1: float,
    material: int, col_bot, col_top, grain_axis: str = "auto",
    extra_skip: tuple[str, ...] = (),
) -> None:
    if sign > 0:
        da, db, back_tag = outer_coord - d_in, outer_coord + d_out, f"-{wall_axis}"
    else:
        da, db, back_tag = outer_coord - d_out, outer_coord + d_in, f"+{wall_axis}"
    skips = tuple(list(extra_skip) + [back_tag])
    if wall_axis == "y":
        add_box(bm, uv, col, u0, u1, da, db, z0, z1, material, col_bot, col_top, grain_axis, skips)
    else:
        ga = {"x": "y", "y": "x", "z": "z", "auto": "auto"}[grain_axis]
        add_box(bm, uv, col, da, db, u0, u1, z0, z1, material, col_bot, col_top, ga, skips)


def add_wall_with_holes(
    bm, uv, col, axis: str, outer: float, sign: float,
    u0: float, u1: float, z0: float, z1: float,
    holes: list[tuple[float, float, float, float]],
    material: int, col_bot, col_top,
) -> None:
    us = sorted({u0, u1, *[h[0] for h in holes], *[h[1] for h in holes]})
    zs = sorted({z0, z1, *[h[2] for h in holes], *[h[3] for h in holes]})
    for i in range(len(us) - 1):
        for j in range(len(zs) - 1):
            ua, ub = us[i], us[i + 1]
            za, zb = zs[j], zs[j + 1]
            if ub - ua < 1e-4 or zb - za < 1e-4:
                continue
            uc, zc = 0.5 * (ua + ub), 0.5 * (za + zb)
            if any(h[0] - 1e-4 < uc < h[1] + 1e-4 and h[2] - 1e-4 < zc < h[3] + 1e-4 for h in holes):
                continue
            if axis == "y":
                y_a, y_b = (outer - WALL, outer) if sign > 0 else (outer, outer + WALL)
                add_box(bm, uv, col, ua, ub, y_a, y_b, za, zb, material, col_bot, col_top)
            else:
                x_a, x_b = (outer - WALL, outer) if sign > 0 else (outer, outer + WALL)
                add_box(bm, uv, col, x_a, x_b, ua, ub, za, zb, material, col_bot, col_top)


def add_window(
    bm, uv, col, wall_axis: str, outer_coord: float, sign: float,
    u0: float, u1: float, z0: float, z1: float, shutters: bool = True,
) -> None:
    w, fw = u1 - u0, 0.078
    c_oak_b, c_oak_t = ao_col(0.84, 0.04, 0.06), ao_col(0.98, 0.0, 0.02)
    c_sh_b, c_sh_t = ao_col(0.82, 0.02, 0.04), ao_col(0.97, 0.0)
    c_ir_b, c_ir_t = ao_col(0.78), ao_col(0.94)
    g_out = outer_coord - sign * 0.14
    if wall_axis == "y":
        gpts = [
            Vector((u0 + fw * 0.45, g_out, z0 + fw * 0.45)),
            Vector((u1 - fw * 0.45, g_out, z0 + fw * 0.45)),
            Vector((u1 - fw * 0.45, g_out, z1 - fw * 0.45)),
            Vector((u0 + fw * 0.45, g_out, z1 - fw * 0.45)),
        ]
        gn = (0.0, sign, 0.0)
        guvs = [(0.08, 0.08), (0.92, 0.08), (0.92, 0.92), (0.08, 0.92)]
    else:
        gpts = [
            Vector((g_out, u0 + fw * 0.45, z0 + fw * 0.45)),
            Vector((g_out, u1 - fw * 0.45, z0 + fw * 0.45)),
            Vector((g_out, u1 - fw * 0.45, z1 - fw * 0.45)),
            Vector((g_out, u0 + fw * 0.45, z1 - fw * 0.45)),
        ]
        gn = (sign, 0.0, 0.0)
        guvs = [(0.08, 0.08), (0.92, 0.08), (0.92, 0.92), (0.08, 0.92)]
    add_face(
        bm, uv, col, gpts, gn, MAT_GLASS,
        [ao_col(0.90), ao_col(0.90), ao_col(1.0), ao_col(1.0)],
        explicit_uvs=guvs,
    )
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0, u0 + fw, 0.22, 0.05, z0, z1, MAT_WOOD, c_oak_b, c_oak_t, "z", ("-z", "+z"))
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u1 - fw, u1, 0.22, 0.05, z0, z1, MAT_WOOD, c_oak_b, c_oak_t, "z", ("-z", "+z"))
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 - 0.06, u1 + 0.06, 0.20, 0.07, z1 - 0.02, z1 + 0.10, MAT_WOOD, c_oak_b, c_oak_t, "x")
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 - 0.07, u1 + 0.07, 0.18, 0.12, z0 - 0.08, z0 + 0.03, MAT_STONE, ao_col(0.86, 0.04, 0.04), ao_col(0.98), "x")
    um, zm, mw = 0.5 * (u0 + u1), 0.5 * (z0 + z1), 0.040
    u_skips = ("-x", "+x") if wall_axis == "y" else ("-y", "+y")
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, um - mw * 0.5, um + mw * 0.5, 0.12, -0.10, z0 + 0.03, z1 - 0.03, MAT_WOOD, c_oak_b, c_oak_t, "z", ("-z", "+z"))
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 + fw * 0.8, u1 - fw * 0.8, 0.12, -0.10, zm - mw * 0.5, zm + mw * 0.5, MAT_WOOD, c_oak_b, c_oak_t, "x", u_skips)
    if shutters:
        sh_w = min(0.42, max(0.34, w * 0.46))
        gap = 0.038
        leaves = ((u0 - gap - sh_w, u0 - gap, u0 - gap), (u1 + gap, u1 + gap + sh_w, u1 + gap))
        for su0, su1, hinge_u in leaves:
            _wall_box(
                bm, uv, col, wall_axis, outer_coord, sign,
                su0, su1, -0.025, 0.072, z0 + 0.02, z1 - 0.02,
                MAT_SHUTTER, c_sh_b, c_sh_t, "z",
            )
            for bz in (z0 + 0.12, 0.5 * (z0 + z1) - 0.035, z1 - 0.20):
                _wall_box(
                    bm, uv, col, wall_axis, outer_coord, sign,
                    su0 + 0.03, su1 - 0.03, -0.050, 0.092, bz, bz + 0.065,
                    MAT_SHUTTER, c_sh_b, c_sh_t, "x",
                )
            for hz in (z0 + 0.16, z1 - 0.22):
                hu0, hu1 = hinge_u - 0.028, hinge_u + 0.028
                _wall_box(
                    bm, uv, col, wall_axis, outer_coord, sign,
                    hu0, hu1, -0.055, 0.100, hz, hz + 0.055,
                    MAT_IRON, c_ir_b, c_ir_t, "z",
                )


def add_door(bm, uv, col) -> None:
    fw = 0.10
    c_oak_b, c_oak_t = ao_col(0.82, 0.04, 0.06), ao_col(0.98, 0.0, 0.02)
    c_ir_b, c_ir_t = ao_col(0.78), ao_col(0.95)
    y_leaf = Y1 - DOOR_RECESS
    add_face(
        bm, uv, col,
        (
            Vector((DOOR_X0 + fw, y_leaf, PLINTH_TOP)),
            Vector((DOOR_X1 - fw, y_leaf, PLINTH_TOP)),
            Vector((DOOR_X1 - fw, y_leaf, DOOR_TOP - 0.02)),
            Vector((DOOR_X0 + fw, y_leaf, DOOR_TOP - 0.02)),
        ),
        (0.0, 1.0, 0.0), MAT_WOOD,
        colors=[ao_col(0.80, 0.03, 0.05), ao_col(0.80, 0.03, 0.05), ao_col(0.94, 0.0, 0.03), ao_col(0.94, 0.0, 0.03)],
        grain_axis="z",
    )
    # Recessed jambs and a deep oak lintel so the opening reads as a doorway.
    _wall_box(bm, uv, col, "y", Y1, 1.0, DOOR_X0, DOOR_X0 + fw, DOOR_RECESS + 0.02, 0.06, PLINTH_TOP, DOOR_TOP, MAT_WOOD, c_oak_b, c_oak_t, "z", ("-z", "+z"))
    _wall_box(bm, uv, col, "y", Y1, 1.0, DOOR_X1 - fw, DOOR_X1, DOOR_RECESS + 0.02, 0.06, PLINTH_TOP, DOOR_TOP, MAT_WOOD, c_oak_b, c_oak_t, "z", ("-z", "+z"))
    _wall_box(bm, uv, col, "y", Y1, 1.0, DOOR_X0 - 0.12, DOOR_X1 + 0.12, DOOR_RECESS, 0.10, DOOR_TOP - 0.02, DOOR_TOP + 0.16, MAT_WOOD, c_oak_b, c_oak_t, "x")
    add_box(
        bm, uv, col,
        DOOR_X0 - 0.04, DOOR_X1 + 0.04, y_leaf - 0.02, Y1 - 0.02,
        PLINTH_TOP - 0.02, PLINTH_TOP + 0.04,
        MAT_STONE, ao_col(0.84, 0.04, 0.03), ao_col(0.96),
    )
    for bz in (PLINTH_TOP + 0.28, DOOR_TOP - 0.40):
        _wall_box(
            bm, uv, col, "y", Y1, 1.0,
            DOOR_X0 + fw + 0.02, DOOR_X1 - fw - 0.02,
            DOOR_RECESS - 0.03, -DOOR_RECESS + 0.05,
            bz, bz + 0.09, MAT_WOOD, c_oak_b, c_oak_t, "x",
        )
        # Forged strap hinges across the leaf.
        _wall_box(
            bm, uv, col, "y", y_leaf, 1.0,
            DOOR_X0 + fw + 0.01, DOOR_X0 + fw + 0.46,
            0.00, 0.028, bz + 0.01, bz + 0.08,
            MAT_IRON, c_ir_b, c_ir_t, "x",
        )
    # Lever handle and escutcheon, proud of the recessed leaf.
    _wall_box(
        bm, uv, col, "y", y_leaf, 1.0,
        DOOR_X1 - fw - 0.20, DOOR_X1 - fw - 0.08,
        0.00, 0.030, PLINTH_TOP + 0.90, PLINTH_TOP + 1.18,
        MAT_IRON, c_ir_b, c_ir_t, "z",
    )
    _wall_box(
        bm, uv, col, "y", y_leaf, 1.0,
        DOOR_X1 - fw - 0.34, DOOR_X1 - fw - 0.10,
        0.00, 0.055, PLINTH_TOP + 1.00, PLINTH_TOP + 1.08,
        MAT_IRON, c_ir_b, c_ir_t, "x",
    )


def add_stoop_and_substairs(bm, uv, col) -> None:
    """Landing stoop on +Y plus a downhill-facade flight of separate treads.

    Twelve 0.20 m risers and 0.28 m goings drop to -2.40 m; a closed pad
    continues to FOOT_Z0. Treads carry a proud nosing so each step reads.
    """
    c_st_root = ao_col(0.72, 0.06, 0.04)
    c_st_top = ao_col(0.96, 0.02, 0.02)
    c_riser = ao_col(0.80, 0.04, 0.03)
    add_chamfered_box(
        bm, uv, col,
        DOOR_X0 - 0.18, DOOR_X1 + 0.18, Y1, Y1 + 0.34, FOOT_Z0, 0.21,
        MAT_STONE, c_st_root, c_st_top, ch=0.035,
    )
    add_chamfered_box(
        bm, uv, col,
        DOOR_X0 - 0.12, DOOR_X1 + 0.12, Y1, Y1 + 0.18, 0.21, PLINTH_TOP,
        MAT_STONE, ao_col(0.84, 0.04), c_st_top, ch=0.028,
    )

    riser, going = 0.20, 0.28
    n_steps = 12
    x_start = DOOR_X1 + 0.16
    y_in, y_out = Y1 - 0.06, Y1 + 0.62
    overlap = 0.012
    for i in range(n_steps):
        z_top = -i * riser
        xa = x_start + i * going
        xb = xa + going + overlap
        y_cheek = y_out + 0.11
        # One closed block per step, including the cheek width, so no slot opens
        # between the tread and the outer wall.
        add_box(bm, uv, col, xa, xb, y_in, y_cheek, FOOT_Z0, z_top, MAT_STONE, c_st_root, ao_col(0.96, 0.02, 0.02))
        # Raised cheek lip above the tread so the flight still reads as separate steps.
        add_box(
            bm, uv, col,
            xa, xb, y_out - 0.02, y_cheek,
            z_top - 0.01, z_top + 0.08,
            MAT_STONE, c_st_root, c_st_top,
        )
        # Proud nosing on the open tread, sunk into the step.
        add_box(
            bm, uv, col,
            xa + 0.01, xb - 0.01, y_out - 0.05, y_out + 0.02,
            z_top - 0.045, z_top + 0.012,
            MAT_STONE, ao_col(0.86, 0.03, 0.02), c_st_top,
        )
    x_end = x_start + n_steps * going
    add_box(
        bm, uv, col,
        x_end - overlap, min(x_end + 0.18, EX1 - 0.04), y_in, y_out + 0.11, FOOT_Z0, FOOT_Z0 + 0.16,
        MAT_STONE, c_st_root, c_st_top,
    )


def add_hip_roof(bm, uv, col) -> None:
    z_eave = _eave_z()
    rcy = 0.5 * (EY0 + EY1)
    hy = 0.5 * (EY1 - EY0)
    slope_y = (RIDGE_Z - z_eave) / hy
    slope_x = (RIDGE_Z - z_eave) / HIP_INSET
    c_re, c_rp = ao_col(0.90, 0.03, 0.04), ao_col(1.00, 0.0, 0.02)
    c_sof_in, c_sof_out = ao_col(0.74, 0.04, 0.04), ao_col(0.88, 0.02, 0.03)
    c_oak_b, c_oak_t = ao_col(0.84, 0.03, 0.05), ao_col(0.98, 0.0, 0.02)

    t00, t10 = Vector((EX0, EY0, z_eave)), Vector((EX1, EY0, z_eave))
    t11, t01 = Vector((EX1, EY1, z_eave)), Vector((EX0, EY1, z_eave))
    tr0, tr1 = Vector((RX0, rcy, RIDGE_Z)), Vector((RX1, rcy, RIDGE_Z))
    for pts, n, ufn in (
        ([t00, t10, tr1, tr0], (0.0, -slope_y, 1.0), _roof_uv_y),
        ([t11, t01, tr0, tr1], (0.0, slope_y, 1.0), _roof_uv_y),
        ([t01, t00, tr0], (-slope_x, 0.0, 1.0), _roof_uv_x),
        ([t10, t11, tr1], (slope_x, 0.0, 1.0), _roof_uv_x),
    ):
        cols = [c_re if p.z < RIDGE_Z - 0.1 else c_rp for p in pts]
        add_face(bm, uv, col, pts, n, MAT_ROOF, cols, explicit_uvs=[ufn(p) for p in pts])

    zb_e, zb_r = z_eave - ROOF_DZ, RIDGE_Z - ROOF_DZ
    b00, b10 = Vector((EX0, EY0, zb_e)), Vector((EX1, EY0, zb_e))
    b11, b01 = Vector((EX1, EY1, zb_e)), Vector((EX0, EY1, zb_e))
    br0, br1 = Vector((RX0, rcy, zb_r)), Vector((RX1, rcy, zb_r))
    for pts, n, ga in (
        ([br0, br1, b10, b00], (0.0, slope_y, -1.0), "x"),
        ([br1, br0, b01, b11], (0.0, -slope_y, -1.0), "x"),
        ([br0, b00, b01], (slope_x, 0.0, -1.0), "y"),
        ([br1, b11, b10], (-slope_x, 0.0, -1.0), "y"),
    ):
        cols = [c_sof_in if p.z > zb_e + 0.1 else c_sof_out for p in pts]
        add_face(bm, uv, col, pts, n, MAT_WOOD, cols, grain_axis=ga)

    add_box(bm, uv, col, EX0 - 0.03, EX1 + 0.03, EY0 - 0.03, EY0 + 0.05, zb_e - 0.02, z_eave + 0.01, MAT_WOOD, c_oak_b, c_oak_t, "x")
    add_box(bm, uv, col, EX0 - 0.03, EX1 + 0.03, EY1 - 0.05, EY1 + 0.03, zb_e - 0.02, z_eave + 0.01, MAT_WOOD, c_oak_b, c_oak_t, "x")
    add_box(bm, uv, col, EX0 - 0.03, EX0 + 0.05, EY0 + 0.05, EY1 - 0.05, zb_e - 0.02, z_eave + 0.01, MAT_WOOD, c_oak_b, c_oak_t, "y")
    add_box(bm, uv, col, EX1 - 0.05, EX1 + 0.03, EY0 + 0.05, EY1 - 0.05, zb_e - 0.02, z_eave + 0.01, MAT_WOOD, c_oak_b, c_oak_t, "y")

    cap_hw, cap_top = 0.16, RIDGE_Z + 0.09
    cap_sz = RIDGE_Z - slope_y * cap_hw - 0.01
    add_face(bm, uv, col, ((RX0, rcy - cap_hw, cap_sz), (RX1, rcy - cap_hw, cap_sz), (RX1, rcy, cap_top), (RX0, rcy, cap_top)), (0.0, -1.0, 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp])
    add_face(bm, uv, col, ((RX1, rcy + cap_hw, cap_sz), (RX0, rcy + cap_hw, cap_sz), (RX0, rcy, cap_top), (RX1, rcy, cap_top)), (0.0, 1.0, 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp])
    for rx_e, nx_e in ((RX0, -1.0), (RX1, 1.0)):
        add_face(bm, uv, col, ((rx_e, rcy - cap_hw, cap_sz), (rx_e, rcy + cap_hw, cap_sz), (rx_e, rcy, cap_top)), (nx_e, 0.0, 0.0), MAT_ROOF, [c_re, c_re, c_rp])

    for rx_t in (-2.40, -0.80, 0.80, 2.40):
        add_box(bm, uv, col, rx_t - 0.07, rx_t + 0.07, EY0 + 0.10, EY0 + 0.72, zb_e - 0.10, zb_e + 0.05, MAT_WOOD, c_oak_b, c_oak_t, "y")
        add_box(bm, uv, col, rx_t - 0.07, rx_t + 0.07, EY1 - 0.72, EY1 - 0.10, zb_e - 0.10, zb_e + 0.05, MAT_WOOD, c_oak_b, c_oak_t, "y")


def add_chimney(bm, uv, col) -> None:
    cx, cy = -1.55, -1.15
    shaft, collar = 0.58, 0.70
    z_base, z_shaft, z_cap = 5.95, 7.62, 7.78
    c_pl_b, c_pl_t = ao_col(0.88, 0.03, 0.04), ao_col(0.99, 0.0, 0.02)
    add_chamfered_box(bm, uv, col, cx - collar * 0.5, cx + collar * 0.5, cy - collar * 0.5, cy + collar * 0.5, z_base, z_base + 0.55, MAT_PLASTER, c_pl_b, c_pl_t, ch=0.04)
    add_chamfered_box(bm, uv, col, cx - shaft * 0.5, cx + shaft * 0.5, cy - shaft * 0.5, cy + shaft * 0.5, z_base + 0.40, z_shaft, MAT_PLASTER, c_pl_b, c_pl_t, ch=0.035)
    add_chamfered_box(bm, uv, col, cx - 0.36, cx + 0.36, cy - 0.36, cy + 0.36, z_shaft, z_cap, MAT_STONE, ao_col(0.86, 0.04, 0.03), ao_col(0.98), ch=0.03)
    add_box(bm, uv, col, cx - 0.16, cx + 0.16, cy - 0.16, cy + 0.16, z_cap - 0.02, z_cap + 0.03, MAT_ROOF, ao_col(0.84, 0.02, 0.04), ao_col(0.96))


def add_quoins(bm, uv, col) -> None:
    c_b, c_t = ao_col(0.86, 0.04, 0.03), ao_col(0.98, 0.01, 0.02)
    z = PLINTH_TOP + 0.08
    i = 0
    while z + 0.36 < WALL_TOP - 0.10:
        long = 0.48 if i % 2 == 0 else 0.32
        short = 0.32 if i % 2 == 0 else 0.48
        for sx, sy in ((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0)):
            x_a = X0 - 0.06 if sx < 0 else X1 - long
            x_b = X0 + long if sx < 0 else X1 + 0.06
            y_a = Y0 - 0.06 if sy < 0 else Y1 - short
            y_b = Y0 + short if sy < 0 else Y1 + 0.06
            add_chamfered_box(bm, uv, col, x_a, x_b, y_a, y_b, z, z + 0.34, MAT_STONE, c_b, c_t, ch=QUOIN_CH)
        z += 0.40
        i += 1


def build_house(mats: list[bpy.types.Material]) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for mat in mats:
        mesh.materials.append(mat)

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    c_st_root = ao_col(0.72, 0.06, 0.04)
    c_st_gnd = ao_col(0.88, 0.04, 0.03)
    c_st_top = ao_col(0.98, 0.01, 0.02)
    c_pl_b = ao_col(0.92, 0.02, 0.04)
    c_pl_eave = ao_col(0.82, 0.04, 0.03)

    hx_wall, hy_wall = 0.5 * (X1 - X0), 0.5 * (Y1 - Y0)
    # Chamfered battered terrace-stone plinth, closed bottom, dressed water table.
    # Door-side (+Y) batter stays tight so the sub-stair flight sits outside the plinth.
    add_chamfered_frustum(
        bm, uv, col,
        -(hx_wall + 0.30), hx_wall + 0.30, -(hy_wall + 0.30), hy_wall + 0.08,
        -(hx_wall + 0.16), hx_wall + 0.16, -(hy_wall + 0.16), hy_wall + 0.06,
        FOOT_Z0, 0.00, MAT_STONE, c_st_root, c_st_gnd, ch=PLINTH_CH,
        cap_bottom=True, cap_top=False,
    )
    add_chamfered_frustum(
        bm, uv, col,
        -(hx_wall + 0.16), hx_wall + 0.16, -(hy_wall + 0.16), hy_wall + 0.06,
        -(hx_wall + 0.09), hx_wall + 0.09, -(hy_wall + 0.09), hy_wall + 0.04,
        0.00, PLINTH_TOP - 0.08, MAT_STONE, c_st_gnd, c_st_top, ch=0.08,
        cap_bottom=False, cap_top=False,
    )
    add_chamfered_frustum(
        bm, uv, col,
        -(hx_wall + 0.13), hx_wall + 0.13, -(hy_wall + 0.13), hy_wall + 0.08,
        -(hx_wall + 0.05), hx_wall + 0.05, -(hy_wall + 0.05), hy_wall + 0.03,
        PLINTH_TOP - 0.08, PLINTH_TOP, MAT_STONE, c_st_top, c_st_top, ch=0.07,
        cap_bottom=False, cap_top=True,
    )

    add_box(bm, uv, col, XI0, XI1, YI0, YI1, PLINTH_TOP - 0.04, PLINTH_TOP, MAT_STONE, c_st_gnd, c_st_top)

    front_holes = [
        (DOOR_X0, DOOR_X1, PLINTH_TOP, DOOR_TOP),
        (GWIN_X0, GWIN_X1, GWIN_Z0, GWIN_Z1),
        (FWIN_A[0], FWIN_A[1], UWIN_Z0, UWIN_Z1),
        (FWIN_B[0], FWIN_B[1], UWIN_Z0, UWIN_Z1),
    ]
    back_holes = [
        (BWIN_A[0], BWIN_A[1], UWIN_Z0, UWIN_Z1),
        (BWIN_B[0], BWIN_B[1], UWIN_Z0, UWIN_Z1),
        (BWIN_G[0], BWIN_G[1], BWIN_GZ0, BWIN_GZ1),
    ]
    side_holes = [(SWIN_Y0, SWIN_Y1, UWIN_Z0, UWIN_Z1)]

    add_wall_with_holes(bm, uv, col, "y", Y1, 1.0, X0, X1, PLINTH_TOP, WALL_TOP, front_holes, MAT_PLASTER, c_pl_b, c_pl_eave)
    add_wall_with_holes(bm, uv, col, "y", Y0, -1.0, X0, X1, PLINTH_TOP, WALL_TOP, back_holes, MAT_PLASTER, c_pl_b, c_pl_eave)
    add_wall_with_holes(bm, uv, col, "x", X1, 1.0, YI0, YI1, PLINTH_TOP, WALL_TOP, side_holes, MAT_PLASTER, c_pl_b, c_pl_eave)
    add_wall_with_holes(bm, uv, col, "x", X0, -1.0, YI0, YI1, PLINTH_TOP, WALL_TOP, side_holes, MAT_PLASTER, c_pl_b, c_pl_eave)

    add_box(bm, uv, col, X0 - 0.04, X1 + 0.04, Y0 - 0.04, Y1 + 0.04, STOREY_Z, STOREY_Z + 0.08, MAT_STONE, c_st_gnd, c_st_top, skip_faces=())

    add_quoins(bm, uv, col)
    add_door(bm, uv, col)
    add_window(bm, uv, col, "y", Y1, 1.0, GWIN_X0, GWIN_X1, GWIN_Z0, GWIN_Z1, True)
    add_window(bm, uv, col, "y", Y1, 1.0, FWIN_A[0], FWIN_A[1], UWIN_Z0, UWIN_Z1, True)
    add_window(bm, uv, col, "y", Y1, 1.0, FWIN_B[0], FWIN_B[1], UWIN_Z0, UWIN_Z1, True)
    add_window(bm, uv, col, "y", Y0, -1.0, BWIN_A[0], BWIN_A[1], UWIN_Z0, UWIN_Z1, True)
    add_window(bm, uv, col, "y", Y0, -1.0, BWIN_B[0], BWIN_B[1], UWIN_Z0, UWIN_Z1, True)
    add_window(bm, uv, col, "y", Y0, -1.0, BWIN_G[0], BWIN_G[1], BWIN_GZ0, BWIN_GZ1, True)
    add_window(bm, uv, col, "x", X1, 1.0, SWIN_Y0, SWIN_Y1, UWIN_Z0, UWIN_Z1, True)
    add_window(bm, uv, col, "x", X0, -1.0, SWIN_Y0, SWIN_Y1, UWIN_Z0, UWIN_Z1, True)

    add_stoop_and_substairs(bm, uv, col)
    add_hip_roof(bm, uv, col)
    add_chimney(bm, uv, col)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    for poly in mesh.polygons:
        poly.use_smooth = True

    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(46.0)
    mod.use_edge_sharp = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    tris = sum(len(p.vertices) - 2 for p in mesh.polygons)
    print(f"triangles={tris}")
    return obj


def make_materials() -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    loaded: dict[str, bpy.types.Image] = {}
    for mname, fname, tint_hex, rough, metal in MATERIAL_DEFS:
        path = os.path.join(TEX_DIR, fname)
        assert os.path.isfile(path), f"missing texture {path}"
        if fname not in loaded:
            img = bpy.data.images.load(path, check_existing=True)
            img.name = fname
            loaded[fname] = img
        mat = bpy.data.materials.new(name=mname)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = loaded[fname]
        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "COLOR_0"
        mix_ao = nt.nodes.new("ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0
        if tint_hex is not None:
            mix_tint = nt.nodes.new("ShaderNodeMix")
            mix_tint.data_type = "RGBA"
            mix_tint.blend_type = "MULTIPLY"
            mix_tint.inputs["Factor"].default_value = 1.0
            mix_tint.inputs["B"].default_value = hex_lin_rgba(tint_hex)
            nt.links.new(tex.outputs["Color"], mix_tint.inputs["A"])
            nt.links.new(mix_tint.outputs["Result"], mix_ao.inputs["A"])
        else:
            nt.links.new(tex.outputs["Color"], mix_ao.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix_ao.inputs["B"])
        nt.links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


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
        raise RuntimeError(f"glTF export failed: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    allowed = [TEX_STONE, TEX_PLASTER, TEX_WOOD, TEX_ROOF, TEX_GLASS, TEX_IRON]
    old_images = doc.get("images", [])
    dedup: list[dict] = []
    uri_to_idx: dict[str, int] = {}
    old_to_new: dict[int, int] = {}
    for old_i, img in enumerate(old_images):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old_uri).lower()
        chosen = None
        for fname in allowed:
            if os.path.splitext(fname)[0].lower() in raw:
                chosen = fname
                break
        if chosen is None:
            raise RuntimeError(f"unexpected exported image: {img}")
        target = f"../textures/{chosen}"
        if target not in uri_to_idx:
            uri_to_idx[target] = len(dedup)
            dedup.append({"name": chosen, "uri": target})
        old_to_new[old_i] = uri_to_idx[target]
    doc["images"] = dedup
    for tex in doc.get("textures", []):
        if "source" in tex:
            tex["source"] = old_to_new[tex["source"]]

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")
    def_by_name = {name: (tint, rough, metal) for name, _f, tint, rough, metal in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        tint, rough, metal = def_by_name.get(mat.get("name", ""), (None, 0.82, 0.0))
        pbr["metallicFactor"] = metal
        pbr["roughnessFactor"] = rough
        pbr["baseColorFactor"] = list(hex_lin_rgba(tint)) if tint is not None else [1.0, 1.0, 1.0, 1.0]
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
    if atype in ("VEC3", "VEC4") and ctype == 5126:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 4)
        return [struct.unpack_from(f"<{comps}f", blob, start + i * stride) for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5123:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 2)
        return [tuple(v / 65535.0 for v in struct.unpack_from(f"<{comps}H", blob, start + i * stride)) for i in range(acc["count"])]
    raise RuntimeError(f"unsupported accessor {atype} {ctype}")


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"unexpected node transform {k}"
    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    max_r = 0.0
    tris = 0
    c0_min, c0_max = 1.0, 0.0
    uris = []
    for img in doc.get("images", []):
        uris.append(img.get("uri", ""))
        assert img.get("uri", "").startswith("../textures/"), img
    shutter_pts = []
    mats = [m.get("name") for m in doc.get("materials", [])]
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "COLOR_0" in attrs, "missing COLOR_0"
        assert "COLOR_1" not in attrs, "unexpected COLOR_1"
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
        tris += len(indices) // 3
        if mats[prim["material"]] == "Shutter":
            shutter_pts.extend(positions)
    assert c0_min >= 0.27, f"COLOR_0 linear floor {c0_min:.4f}"
    assert abs(mins[1] - FOOT_Z0) < 0.03, f"buried min Y={mins[1]}"
    leaves = _cluster_shutter_leaves(shutter_pts)
    print(f"shutter leaves={len(leaves)}")
    for i, leaf in enumerate(leaves):
        print(
            f"  leaf {i}: c=({leaf[0]:.2f},{leaf[1]:.2f},{leaf[2]:.2f}) "
            f"n={leaf[3]}"
        )
    assert len(leaves) >= 16, f"expected paired shutters on every window, got {len(leaves)} leaves"
    size = [maxs[i] - mins[i] for i in range(3)]
    return {
        "aabb_min": [round(v, 3) for v in mins],
        "aabb_max": [round(v, 3) for v in maxs],
        "size": [round(v, 3) for v in size],
        "height_above_m": round(maxs[1], 3),
        "buried_m": round(mins[1], 3),
        "footprint_radius": round(max_r, 3),
        "tris": tris,
        "min_color0_lin": c0_min,
        "max_color0_lin": c0_max,
        "textures": uris,
        "materials": mats,
        "shutter_leaves": len(leaves),
    }


def _cluster_shutter_leaves(pts: list[tuple[float, float, float]]) -> list[tuple[float, float, float, int]]:
    """Cluster shutter verts in glTF space. Battens sit with their leaf."""
    clusters: list[list] = []
    for x, y, z in pts:
        placed = False
        for cl in clusters:
            if abs(x - cl[0]) < 0.50 and abs(y - cl[1]) < 0.85 and abs(z - cl[2]) < 0.50:
                n = cl[3]
                cl[0] = (cl[0] * n + x) / (n + 1)
                cl[1] = (cl[1] * n + y) / (n + 1)
                cl[2] = (cl[2] * n + z) / (n + 1)
                cl[3] = n + 1
                placed = True
                break
        if not placed:
            clusters.append([x, y, z, 1])
    return [(c[0], c[1], c[2], c[3]) for c in clusters if c[3] >= 8]


def _make_flat_mat(name: str, rgba, alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    if alpha < 0.999:
        mat.blend_method = "BLEND"
    return mat


def _aim_camera(cam, loc, target, lens: float) -> None:
    cam.location = Vector(loc)
    fwd = (Vector(target) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.lens = lens
    cam.data.clip_start = 0.1
    cam.data.clip_end = 250.0


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    canvas = np.zeros((h * 2, w * 2, 4), dtype=np.float32)
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    for im, (ox, oy) in zip(imgs, placements):
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        canvas[oy : oy + h, ox : ox + w, :] = px
        bpy.data.images.remove(im)
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08
    out_img = bpy.data.images.new("_vineyard_house_a_sheet", w * 2, h * 2, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path}")


def _setup_preview_world() -> None:
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.04
    world = scene.world or bpy.data.worlds.new("WinePreviewWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0xE4D7BE)
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x3E74A8)
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.92
    links.new(bg.outputs["Background"], out.inputs["Surface"])


def render_previews(obj: bpy.types.Object) -> dict[str, str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    _setup_preview_world()
    scene = bpy.context.scene

    sun_d = bpy.data.lights.new("WineSun", type="SUN")
    sun_d.energy = 3.0
    sun_d.color = (1.0, 0.95, 0.86)
    sun_o = bpy.data.objects.new("WineSun", sun_d)
    bpy.context.collection.objects.link(sun_o)

    fill_d = bpy.data.lights.new("WineFill", type="SUN")
    fill_d.energy = 0.95
    fill_d.color = (0.78, 0.86, 0.96)
    fill_o = bpy.data.objects.new("WineFill", fill_d)
    bpy.context.collection.objects.link(fill_o)

    ground_mat = _make_flat_mat("_WineEarth", hex_lin_rgba(0x8A6A45))
    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_ground"
    ground.data.materials.append(ground_mat)

    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    datum = bpy.context.active_object
    datum.name = "_preview_datum"
    datum.data.materials.append(_make_flat_mat("_WineDatum", hex_lin_rgba(0xC4B496), alpha=0.38))
    datum.hide_render = True

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    slope = bpy.context.active_object
    slope.name = "_preview_slope_35"
    ang = math.radians(35.0)
    thick = 12.0
    slope.scale = (44.0, 44.0, thick)
    slope.rotation_euler = (-ang, 0.0, 0.0)
    slope.location = (0.0, -math.sin(ang) * thick * 0.5, -math.cos(ang) * thick * 0.5)
    slope.data.materials.append(_make_flat_mat("_WineSlope", hex_lin_rgba(0x8A6A45)))
    slope.hide_render = True

    cam_d = bpy.data.cameras.new("FinalCam")
    cam_o = bpy.data.objects.new("FinalCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    scene.render.resolution_x = pw
    scene.render.resolution_y = ph

    def shoot(path: str, loc, tgt, lens: float, mode: str) -> None:
        ground.hide_render = mode != "flat"
        datum.hide_render = mode != "datum"
        slope.hide_render = mode != "slope"
        if mode == "slope":
            sun_o.rotation_euler = Vector((-0.50, -0.42, -0.70)).normalized().to_track_quat("-Z", "Y").to_euler()
            fill_o.rotation_euler = Vector((0.55, -0.50, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()
        else:
            sun_o.rotation_euler = Vector((-0.52, -0.58, -0.62)).normalized().to_track_quat("-Z", "Y").to_euler()
            fill_o.rotation_euler = Vector((0.58, -0.40, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
        _aim_camera(cam_o, loc, tgt, lens)
        scene.render.filepath = path
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)
        print(f"rendered {path}")

    sheet = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final.png")
    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]
    views = [
        ((+11.4, +13.2, 5.4), (0.0, 0.2, 3.3), 34.0, "flat"),
        ((-11.6, +13.0, 5.4), (0.0, 0.2, 3.3), 34.0, "flat"),
        ((-11.2, -12.8, 5.5), (0.0, -0.2, 3.3), 34.0, "datum"),
        ((+12.4, +8.2, 0.6), (1.8, 2.9, -1.05), 34.0, "slope"),
    ]
    for i, (loc, tgt, lens, mode) in enumerate(views):
        shoot(tmps[i], loc, tgt, lens, mode)
    _stitch_2x2(tmps, sheet)
    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)

    turntable = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_turntable.png")
    ttmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_tt_{i}.png") for i in range(4)]
    tt_views = [
        ((0.0, +16.5, 4.8), (0.0, 0.0, 3.2), 36.0),
        ((+16.5, 0.0, 4.8), (0.0, 0.0, 3.2), 36.0),
        ((0.0, -16.5, 4.8), (0.0, 0.0, 3.2), 36.0),
        ((-16.5, 0.0, 4.8), (0.0, 0.0, 3.2), 36.0),
    ]
    for i, (loc, tgt, lens) in enumerate(tt_views):
        shoot(ttmps[i], loc, tgt, lens, "datum")
    _stitch_2x2(ttmps, turntable)
    for p in ttmps:
        if os.path.isfile(p):
            os.remove(p)

    slope_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_slope.png")
    scene.render.resolution_x = 960
    scene.render.resolution_y = 640
    shoot(slope_path, (+12.6, +8.0, 0.35), (1.9, 2.95, -1.10), 36.0, "slope")

    threeq = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_three_quarter.png")
    shoot(threeq, (+11.8, +13.6, 5.2), (0.0, 0.15, 3.4), 35.0, "flat")

    shutters = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_shutters.png")
    shoot(shutters, (+4.6, +9.8, 3.6), (0.1, 2.4, 3.1), 40.0, "flat")

    stairs = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_stairs.png")
    shoot(stairs, (+6.8, +6.4, -0.35), (1.9, 2.95, -1.15), 42.0, "slope")

    for o in (ground, datum, slope, cam_o, sun_o, fill_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return {
        "sheet": sheet,
        "turntable": turntable,
        "slope": slope_path,
        "three_quarter": threeq,
        "shutters": shutters,
        "stairs": stairs,
    }


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    generate_textures()
    mats = make_materials()
    obj = build_house(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    previews = render_previews(obj)
    print(f"=== {ASSET_ID} Final summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Textures:        {', '.join(stats['textures'])}")
    print(f"AABB min (glTF): {stats['aabb_min']}")
    print(f"AABB max (glTF): {stats['aabb_max']}")
    print(f"Size (glTF):     {stats['size']}")
    print(f"Height above:    {stats['height_above_m']} m (ridge target {RIDGE_Z})")
    print(f"Buried depth:    {stats['buried_m']} m")
    print(f"Footprint rad:   {stats['footprint_radius']} m")
    print(f"Triangles:       {stats['tris']}")
    print(f"Shutter leaves:  {stats['shutter_leaves']}")
    print(f"COLOR_0 lin:     [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}]")
    print(f"Materials:       {stats['materials']}")
    for k, p in previews.items():
        print(f"Preview {k}: {p}")
    print("PP_VINEYARD_HOUSE_A_FINAL_OK")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"PP_VINEYARD_HOUSE_A_FINAL_FAIL: {exc}", file=sys.stderr)
        raise
