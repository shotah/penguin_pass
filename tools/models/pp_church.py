# SPDX-License-Identifier: CC0-1.0
"""Alpine Village Chapel / Church for Penguin Pass (Slice C of docs/alpine-village.md).

Authors `pp_church.gltf` in Blender 5.3 matching the Stylized Graphic Travel-Poster
art direction (`docs/art-direction.md`) and Blender-to-Godot contract
(`docs/blender-assets.md`):

- Valley beacon (~21.6 m above ground) visible from the upper switchbacks.
- Warm cream plaster nave (~8.7 x 14.2 m footprint including porch & apse, walls
  ~5.85 m tall) over a solid battered granite plinth extending to glTF Y = -1.20 m,
  with stepped stone buttresses, steep weathered slate roof, polygonal eastern
  apse, and recessed tall arched windows with warm sunlit glass (`#F4D484`).
- Gabled oak-and-stone front entry porch with heavy arched timber double doors,
  forged-iron strap hinges, stone steps, and a circular rose window above.
- Tall square plastered-and-stone bell tower (3.8 x 3.8 m shaft to ~13.6 m) with
  stone quoins, belt courses, circular `sun`-gold & `ink` clock dials and recessed
  arched `ink` belfry louvres on all 4 sides, a dramatic broached 8-sided weathered
  slate alpine spire, and a chunky sculpted `sun`-gold finial.

Ground collar sits at Blender Z = 0.0 m (glTF Y = 0.0 m) with buried granite
foundations down to Z = -1.20 m (glTF Y = -1.20 m). Manifest entry uses
`origin_at_base: false`, `lift_m: 0.0`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_church.py"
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

MAT_STONE = 0
MAT_PLASTER = 1
MAT_TIMBER = 2
MAT_ROOF = 3

FOOT_Z0 = -1.20
STONE_BLOCK_W = 0.48
STONE_BLOCK_H = 0.28


# ---------------------------------------------------------------------------
# Colour utilities (sRGB <-> Linear, docs/alpine-village.md)
# ---------------------------------------------------------------------------


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (((h >> 16) & 0xFF) / 255.0, ((h >> 8) & 0xFF) / 255.0, (h & 0xFF) / 255.0)


def srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin_to_srgb(c: float) -> float:
    c = clamp01(c)
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


PLASTER_AVG_SRGB = (0.878, 0.844, 0.782)
PLASTER_AVG_LIN = tuple(srgb_to_lin(v) for v in PLASTER_AVG_SRGB)


def plaster_tint(target_hex: int, scale: float = 1.0) -> tuple[float, float, float, float]:
    """Compute sRGB vertex colour for Plaster so `church_plaster.png * COLOR_0`
    reproduces `target_hex` in linear space."""
    sr, sg, sb = hex_srgb(target_hex)
    out = [
        lin_to_srgb(clamp01(srgb_to_lin(clamp01(ch * scale)) / max(p_lin, 1e-4)))
        for ch, p_lin in zip((sr, sg, sb), PLASTER_AVG_LIN)
    ]
    return (out[0], out[1], out[2], 1.0)


def ao_col(v: float, cool: float = 0.0) -> tuple[float, float, float, float]:
    return (clamp01(v - cool * 0.04), clamp01(v - cool * 0.015), clamp01(v + cool * 0.03), 1.0)


COL_GLASS_B = plaster_tint(0xF4D484, 0.88)
COL_GLASS_T = plaster_tint(0xF4D484, 1.04)
COL_SUN_B = plaster_tint(0xFFD166, 0.88)
COL_SUN_T = plaster_tint(0xFFD166, 1.04)
COL_INK_B = plaster_tint(0x28354A, 0.96)
COL_INK_T = plaster_tint(0x31415A, 1.04)


# ---------------------------------------------------------------------------
# Seamless 512x512 matte painterly textures (`church_*.png`)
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
            min_lum, max_lum = min(min_lum, lum), max(max_lum, lum)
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
    base_stone = hex_srgb(0x89929C)
    row_cuts = (
        (0.00, 0.26, 0.52, 0.79, 1.00),
        (0.00, 0.19, 0.47, 0.72, 1.00),
        (0.00, 0.31, 0.58, 0.84, 1.00),
        (0.00, 0.16, 0.44, 0.75, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        vv = (v + (_fbm(u, v, 4, 4, 2, 3.1) - 0.5) * 0.015) % 1.0
        uu = (u + (_fbm(u, v, 4, 4, 2, 7.9) - 0.5) * 0.012) % 1.0
        row = int(vv * rows) % rows
        v_loc = (vv * rows) % 1.0
        cuts = row_cuts[row]
        col, u0, u1 = 0, 0.0, 1.0
        for ci in range(len(cuts) - 1):
            if cuts[ci] <= uu < cuts[ci + 1]:
                col, u0, u1 = ci, cuts[ci], cuts[ci + 1]
                break
        tone = 0.89 + 0.20 * _hash2(col, row, 2.7)
        cool = (_hash2(col + 13, row + 7, 4.1) - 0.5) * 0.040
        warm = (_hash2(col + 29, row + 11, 6.3) - 0.5) * 0.026
        grain = 0.92 + 0.11 * _fbm(u, v, 5, 5, 3, 5.4) + 0.04 * (_fbm(u, v, 10, 10, 2, 13.1) - 0.5)
        bevel = 1.0 + 0.065 * clamp01((v_loc - 0.82) / 0.13) - 0.065 * clamp01((0.15 - v_loc) / 0.11)
        m_fac = min(clamp01(min(v_loc, 1.0 - v_loc) / 0.050), clamp01(min(uu - u0, u1 - uu) * rows / 0.050))
        m_s = m_fac * m_fac * (3.0 - 2.0 * m_fac)
        sr = (base_stone[0] + warm - cool * 0.4) * tone * grain * bevel
        sg = (base_stone[1] + warm * 0.35) * tone * grain * bevel
        sb = (base_stone[2] + cool - warm * 0.25) * tone * grain * bevel
        return (0.36 + (sr - 0.36) * m_s, 0.40 + (sg - 0.40) * m_s, 0.45 + (sb - 0.45) * m_s)

    def plaster_px(u: float, v: float) -> tuple[float, float, float]:
        n1 = _fbm(u, v, 4, 4, 3, 22.1)
        n2 = _fbm(u, v, 10, 6, 3, 38.7)
        n3 = _fbm(u, v, 20, 20, 2, 54.3)
        tone = 0.962 + 0.045 * (n1 - 0.5) + 0.030 * (n2 - 0.5) + 0.014 * (n3 - 0.5)
        warm = (n1 - 0.5) * 0.016
        return (
            min(0.895, PLASTER_AVG_SRGB[0] * tone + warm),
            min(0.875, PLASTER_AVG_SRGB[1] * tone + warm * 0.45),
            min(0.835, PLASTER_AVG_SRGB[2] * tone - warm * 0.40),
        )

    base_oak = hex_srgb(0x906039)

    def timber_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 4
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 5, 4.7)
        h2 = _hash2(plank + 17, 9, 8.9)
        tone = 0.89 + 0.18 * h1
        warm = (h2 - 0.5) * 0.036
        u_w = (u + (_fbm(u, v, 4, 2, 2, 16.3) - 0.5) * 0.04) % 1.0
        grain = 0.89 + 0.16 * _fbm(u_w, v, 10, 2, 3, 20.5) + 0.05 * (_fbm(u_w, v, 24, 4, 2, 29.1) - 0.5)
        seam = 0.78 + 0.22 * clamp01(min(u_loc, 1.0 - u_loc) / 0.05)
        weather = 0.95 + 0.05 * math.sin(v * 2.0 * math.pi + h1 * 4.5)
        sc = tone * grain * seam * weather
        return ((base_oak[0] + warm) * sc, (base_oak[1] + warm * 0.45) * sc, (base_oak[2] - warm * 0.30) * sc)

    base_slate = hex_srgb(0x47576D)

    def roof_px(u: float, v: float) -> tuple[float, float, float]:
        rows, cols = 8, 8
        row = int(v * rows) % rows
        v_loc = (v * rows) % 1.0
        u_s = (u + (0.5 / cols if row % 2 == 1 else 0.0)) % 1.0
        col = int(u_s * cols) % cols
        u_loc = (u_s * cols) % 1.0
        tone = 0.86 + 0.27 * _hash2(col, row, 9.7)
        cool = (_hash2(col + 23, row + 11, 14.9) - 0.5) * 0.046
        h_weath = _hash2(col + 41, row + 19, 28.3)
        grain = 0.92 + 0.11 * _fbm(u, v, 6, 6, 3, 62.1) + 0.04 * (_fbm(u, v, 16, 8, 2, 74.3) - 0.5)
        if v_loc < 0.085:
            shade = 0.72 + 0.24 * (v_loc / 0.085)
        elif v_loc < 0.165:
            shade = 1.09 - 0.07 * ((v_loc - 0.085) / 0.08)
        else:
            shade = 1.02 - 0.12 * ((v_loc - 0.165) / 0.835)
        gap = min(u_loc, 1.0 - u_loc)
        if gap < 0.038:
            shade *= 0.74 + 0.26 * (gap / 0.038)
        r = (base_slate[0] - cool * 0.35) * tone * grain * shade
        g = (base_slate[1] + cool * 0.10) * tone * grain * shade
        b = (base_slate[2] + cool * 0.55) * tone * grain * shade
        if h_weath > 0.78 and v_loc < 0.34:
            m = clamp01(min(0.26, (1.0 - v_loc / 0.34) * (h_weath - 0.78) * 1.15))
            r, g, b = r * (1.0 - m) + 0.38 * m, g * (1.0 - m) + 0.44 * m, b * (1.0 - m) + 0.40 * m
        lum = srgb_lum((r, g, b))
        if lum < 0.195:
            k = 0.195 / max(lum, 1e-4)
            r, g, b = r * k, g * k, b * k
        return (r, g, b)

    return {
        "stone": _paint_png("church_stone.png", 512, stone_px),
        "plaster": _paint_png("church_plaster.png", 512, plaster_px),
        "timber": _paint_png("church_timber.png", 512, timber_px),
        "roof": _paint_png("church_roof.png", 512, roof_px),
    }


# ---------------------------------------------------------------------------
# Geometry primitives (strict outward winding, world-aligned UVs, COLOR_0)
# ---------------------------------------------------------------------------


def _face_normal(pts: list[Vector]) -> Vector:
    n = (pts[1] - pts[0]).cross(pts[2] - pts[0])
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _auto_uv(p: Vector, n: Vector, material: int, grain_axis: str = "z") -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if material == MAT_STONE:
        if az >= ax and az >= ay:
            return (p.x / (STONE_BLOCK_W * 4.0), p.y / (STONE_BLOCK_W * 4.0))
        return ((p.x if ay >= ax else p.y) / (STONE_BLOCK_W * 4.0), p.z / (STONE_BLOCK_H * 4.0))
    if material == MAT_TIMBER:
        if grain_axis == "z":
            return ((p.x if ay >= ax else p.y) / 0.85, p.z / 1.50)
        if grain_axis == "x":
            return ((p.z if ay >= az else p.y) / 0.85, p.x / 1.50)
        return ((p.z if ax >= az else p.x) / 0.85, p.y / 1.50)
    if az >= ax and az >= ay:
        return (p.x / 2.6, p.y / 2.6)
    return ((p.x if ay >= ax else p.y) / 2.6, p.z / 2.6)


def add_face(
    bm, uv_layer, col_layer, corners, expected_normal, material: int,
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
    face.smooth = False
    n = _face_normal(pts)
    for idx, (loop, p) in enumerate(zip(face.loops, pts)):
        loop[uv_layer].uv = uvs[idx] if uvs is not None else _auto_uv(p, n, material, grain_axis)
        loop[col_layer] = cols[idx]


def add_box(
    bm, uv, col, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float,
    material: int, col_bot=ao_col(0.90, 0.04), col_top=ao_col(1.0, 0.0),
    grain_axis: str = "auto", skip_faces: tuple[str, ...] = (),
) -> None:
    if x1 - x0 <= 1e-6 or y1 - y0 <= 1e-6 or z1 - z0 <= 1e-6:
        return
    if grain_axis == "auto":
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        grain_axis = "z" if (dz >= dx and dz >= dy) else ("x" if dx >= dy else "y")
    c000, c100 = Vector((x0, y0, z0)), Vector((x1, y0, z0))
    c110, c010 = Vector((x1, y1, z0)), Vector((x0, y1, z0))
    c001, c101 = Vector((x0, y0, z1)), Vector((x1, y0, z1))
    c111, c011 = Vector((x1, y1, z1)), Vector((x0, y1, z1))
    faces = (
        ("-y", (c000, c100, c101, c001), (0, -1, 0), [col_bot, col_bot, col_top, col_top]),
        ("+x", (c100, c110, c111, c101), (1, 0, 0), [col_bot, col_bot, col_top, col_top]),
        ("+y", (c110, c010, c011, c111), (0, 1, 0), [col_bot, col_bot, col_top, col_top]),
        ("-x", (c010, c000, c001, c011), (-1, 0, 0), [col_bot, col_bot, col_top, col_top]),
        ("+z", (c001, c101, c111, c011), (0, 0, 1), [col_top] * 4),
        ("-z", (c000, c010, c110, c100), (0, 0, -1), [col_bot] * 4),
    )
    for tag, pts, n, cs in faces:
        if tag not in skip_faces:
            add_face(bm, uv, col, pts, n, material, cs, grain_axis)


def add_frustum(
    bm, uv, col, cx: float, cy: float, z0: float, z1: float,
    hx0: float, hy0: float, hx1: float, hy1: float,
    material: int, col_bot, col_top, cap_bottom: bool = False, cap_top: bool = False,
) -> None:
    b = [Vector((cx - hx0, cy - hy0, z0)), Vector((cx + hx0, cy - hy0, z0)),
         Vector((cx + hx0, cy + hy0, z0)), Vector((cx - hx0, cy + hy0, z0))]
    t = [Vector((cx - hx1, cy - hy1, z1)), Vector((cx + hx1, cy - hy1, z1)),
         Vector((cx + hx1, cy + hy1, z1)), Vector((cx - hx1, cy + hy1, z1))]
    cen = Vector((cx, cy, 0.5 * (z0 + z1)))
    for i in range(4):
        j = (i + 1) % 4
        quad = (b[i], b[j], t[j], t[i])
        mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
        out = Vector((mid.x - cen.x, mid.y - cen.y, 0.0))
        n = _face_normal(list(quad))
        if n.dot(out) < 0.0:
            n = -n
        add_face(bm, uv, col, quad, n, material, [col_bot, col_bot, col_top, col_top])
    if cap_top:
        add_face(bm, uv, col, (t[0], t[1], t[2], t[3]), (0, 0, 1), material, [col_top] * 4)
    if cap_bottom:
        add_face(bm, uv, col, (b[0], b[3], b[2], b[1]), (0, 0, -1), material, [col_bot] * 4)


def add_local_box(
    bm, uv, col, origin: Vector, u_dir: Vector, n_dir: Vector,
    u0: float, u1: float, d0: float, d1: float, z0: float, z1: float,
    material: int, col_bot, col_top, grain_axis: str = "z", skip_back: bool = True,
    skip_tb: tuple[str, ...] = (), skip_ends: bool = False,
) -> None:
    """Outward-wound box oriented along arbitrary horizontal wall basis (u_dir, n_dir, +Z)."""
    def pt(u: float, d: float, z: float) -> Vector:
        return origin + u_dir * u + n_dir * d + Vector((0.0, 0.0, z))

    p000, p100 = pt(u0, d0, z0), pt(u1, d0, z0)
    p110, p010 = pt(u1, d1, z0), pt(u0, d1, z0)
    p001, p101 = pt(u0, d0, z1), pt(u1, d0, z1)
    p111, p011 = pt(u1, d1, z1), pt(u0, d1, z1)

    add_face(bm, uv, col, (p010, p110, p111, p011), n_dir, material, [col_bot, col_bot, col_top, col_top], grain_axis)
    if not skip_back:
        add_face(bm, uv, col, (p100, p000, p001, p101), -n_dir, material, [col_bot, col_bot, col_top, col_top], grain_axis)
    if not skip_ends:
        add_face(bm, uv, col, (p000, p010, p011, p001), -u_dir, material, [col_bot, col_bot, col_top, col_top], grain_axis)
        add_face(bm, uv, col, (p110, p100, p101, p111), u_dir, material, [col_bot, col_bot, col_top, col_top], grain_axis)
    if "+z" not in skip_tb:
        add_face(bm, uv, col, (p001, p101, p111, p011), (0, 0, 1), material, [col_top] * 4, grain_axis)
    if "-z" not in skip_tb:
        add_face(bm, uv, col, (p000, p010, p110, p100), (0, 0, -1), material, [col_bot] * 4, grain_axis)


def add_buttress(
    bm, uv, col, origin: Vector, u_dir: Vector, n_dir: Vector,
    half_w: float, depth_bot: float, depth_top: float, z_top: float,
) -> None:
    """Grounded stepped granite buttress buried to FOOT_Z0 with sloped weather cap."""
    c_root = ao_col(0.72, 0.12)
    c_mid = ao_col(0.88, 0.05)
    c_top = ao_col(0.98, 0.01)
    z_step = 1.14
    z_slope = z_top - 0.34
    # Lower battered base (FOOT_Z0..z_step)
    add_local_box(bm, uv, col, origin, u_dir, n_dir, -half_w - 0.05, half_w + 0.05, -0.14, depth_bot, FOOT_Z0, z_step, MAT_STONE, c_root, c_mid, skip_back=True)
    # Upper shaft (z_step..z_slope)
    add_local_box(bm, uv, col, origin, u_dir, n_dir, -half_w, half_w, -0.14, depth_top, z_step, z_slope, MAT_STONE, c_mid, c_top, skip_back=True, skip_tb=("-z", "+z"))
    # Sloped stone weather cap (z_slope..z_top)
    def pt(u: float, d: float, z: float) -> Vector:
        return origin + u_dir * u + n_dir * d + Vector((0.0, 0.0, z))
    bl, br = pt(-half_w, depth_top, z_slope), pt(half_w, depth_top, z_slope)
    tl, tr = pt(-half_w, -0.02, z_top), pt(half_w, -0.02, z_top)
    il, ir = pt(-half_w, -0.02, z_slope), pt(half_w, -0.02, z_slope)
    add_face(bm, uv, col, (bl, br, tr, tl), n_dir + Vector((0, 0, 1.2)), MAT_STONE, [c_mid, c_mid, c_top, c_top])
    add_face(bm, uv, col, (il, bl, tl), -u_dir, MAT_STONE, [c_mid, c_mid, c_top])
    add_face(bm, uv, col, (br, ir, tr), u_dir, MAT_STONE, [c_mid, c_mid, c_top])


def add_arched_window(
    bm, uv, col, origin: Vector, u_dir: Vector, n_dir: Vector,
    width: float, z0: float, z1: float,
    back_mat: int, back_col_b, back_col_t,
    frame_mat: int = MAT_STONE,
    louvres: int = 0,
    muntin: bool = True,
) -> None:
    """Recessed tall arched opening (sunlit chapel window OR `ink` belfry louvre)
    on any oriented wall face. Uses 4-segment arch for crisp gothic-alpine profile."""
    hw = width * 0.5
    arch_r = hw
    z_spring = z1 - arch_r
    c_fr_b = ao_col(0.84, 0.06)
    c_fr_t = ao_col(0.98, 0.01)
    c_oak_b = ao_col(0.80, 0.06)
    c_oak_t = ao_col(0.94, 0.02)

    def pt(u: float, d: float, z: float) -> Vector:
        return origin + u_dir * u + n_dir * d + Vector((0.0, 0.0, z))

    # 4-segment pointed/round arch profile (5 points from +hw to -hw)
    angles = (0.0, math.pi * 0.27, math.pi * 0.50, math.pi * 0.73, math.pi)
    inner_r = hw - 0.06
    arch_in = [(inner_r * math.cos(a), z_spring + inner_r * math.sin(a) * (1.06 if i == 2 else 1.0)) for i, a in enumerate(angles)]

    # Recessed backing polygon (sits 2.5 cm proud of wall face, deeply recessed inside 15 cm casing)
    d_back = 0.025
    poly = [pt(-inner_r, d_back, z0 + 0.04), pt(inner_r, d_back, z0 + 0.04)]
    cols = [back_col_b, back_col_b]
    for au, az in arch_in:
        poly.append(pt(au, d_back, az))
        frac = clamp01((az - z0) / max(z1 - z0, 0.1))
        cols.append(tuple(back_col_b[k] + (back_col_t[k] - back_col_b[k]) * frac for k in range(4)))
    add_face(bm, uv, col, poly, n_dir, back_mat, cols)

    # Projecting beveled stone sill
    add_local_box(bm, uv, col, origin, u_dir, n_dir, -hw - 0.14, hw + 0.14, -0.05, 0.22, z0 - 0.12, z0 + 0.04, MAT_STONE, c_fr_b, c_fr_t, skip_back=True)
    # Chunky outer jambs
    fw = 0.11
    add_local_box(bm, uv, col, origin, u_dir, n_dir, -hw - fw, -hw + 0.04, -0.05, 0.16, z0 + 0.04, z_spring + 0.02, frame_mat, c_fr_b, c_fr_t, skip_back=True, skip_tb=("-z", "+z"))
    add_local_box(bm, uv, col, origin, u_dir, n_dir, hw - 0.04, hw + fw, -0.05, 0.16, z0 + 0.04, z_spring + 0.02, frame_mat, c_fr_b, c_fr_t, skip_back=True, skip_tb=("-z", "+z"))

    # 4-segment projecting arch hood surround (front face + outer rim)
    outer_r = hw + fw
    arch_out = [(outer_r * math.cos(a), z_spring + outer_r * math.sin(a) * (1.08 if i == 2 else 1.0)) for i, a in enumerate(angles)]
    d_hood = 0.17
    for i in range(4):
        iu0, iz0 = arch_in[i]
        iu1, iz1 = arch_in[i + 1]
        ou0, oz0 = arch_out[i]
        ou1, oz1 = arch_out[i + 1]
        # Front face of voussoir
        add_face(bm, uv, col, (pt(iu0, d_hood, iz0), pt(ou0, d_hood, oz0), pt(ou1, d_hood, oz1), pt(iu1, d_hood, iz1)), n_dir, frame_mat, [c_fr_b, c_fr_t, c_fr_t, c_fr_b])
        # Outer rim back into wall
        rim_n = u_dir * (ou0 + ou1) + Vector((0, 0, (oz0 + oz1) - 2.0 * z_spring))
        add_face(bm, uv, col, (pt(ou0, -0.04, oz0), pt(ou0, d_hood, oz0), pt(ou1, d_hood, oz1), pt(ou1, -0.04, oz1)), rim_n, frame_mat, [c_fr_b, c_fr_t, c_fr_t, c_fr_b])
        # Inner intrados reveal back to recessed pane
        add_face(bm, uv, col, (pt(iu0, d_hood, iz0), pt(iu0, d_back, iz0), pt(iu1, d_back, iz1), pt(iu1, d_hood, iz1)), -rim_n, frame_mat, [c_fr_b] * 4)

    if louvres > 0:
        # Angled chunky timber belfry louvre slats spanning the dark opening
        span_z = (z_spring - 0.04) - (z0 + 0.16)
        for li in range(louvres):
            zl = z0 + 0.22 + span_z * (li / max(louvres - 1, 1))
            add_local_box(
                bm, uv, col, origin, u_dir, n_dir,
                -inner_r + 0.01, inner_r - 0.01, d_back, 0.145, zl, zl + 0.085,
                MAT_TIMBER, c_oak_b, c_oak_t, "x", skip_back=True, skip_ends=True,
            )
    elif muntin:
        # Crisp oak central mullion + upper transom bar
        add_local_box(bm, uv, col, origin, u_dir, n_dir, -0.028, 0.028, d_back, 0.075, z0 + 0.04, z1 - 0.06, MAT_TIMBER, c_oak_b, c_oak_t, "z", skip_back=True, skip_tb=("-z", "+z"))
        add_local_box(bm, uv, col, origin, u_dir, n_dir, -inner_r + 0.01, inner_r - 0.01, d_back, 0.075, z_spring - 0.03, z_spring + 0.03, MAT_TIMBER, c_oak_b, c_oak_t, "x", skip_back=True, skip_ends=True)


def add_clock_dial(bm, uv, col, origin: Vector, u_dir: Vector, n_dir: Vector, z_center: float, radius: float = 0.62) -> None:
    """Circular (8-sided) `sun`-gold & `ink` tower clock dial with bold gold hands & cardinal ticks."""
    segs = 8
    d_ring = 0.095
    d_face = 0.065
    d_hand = 0.110
    r_in = radius * 0.80

    def pt(u: float, d: float, z: float) -> Vector:
        return origin + u_dir * u + n_dir * d + Vector((0.0, 0.0, z))

    ring_out = [(radius * math.cos(2 * math.pi * i / segs), z_center + radius * math.sin(2 * math.pi * i / segs)) for i in range(segs)]
    ring_in = [(r_in * math.cos(2 * math.pi * i / segs), z_center + r_in * math.sin(2 * math.pi * i / segs)) for i in range(segs)]

    # Deep `ink` dial face polygon
    add_face(bm, uv, col, [pt(u, d_face, z) for u, z in ring_in], n_dir, MAT_PLASTER, [COL_INK_B] * segs)

    # Chunky `sun`-gold bezel ring (front + outer rim)
    for i in range(segs):
        j = (i + 1) % segs
        ou0, oz0 = ring_out[i]
        ou1, oz1 = ring_out[j]
        iu0, iz0 = ring_in[i]
        iu1, iz1 = ring_in[j]
        add_face(bm, uv, col, (pt(iu0, d_ring, iz0), pt(ou0, d_ring, oz0), pt(ou1, d_ring, oz1), pt(iu1, d_ring, iz1)), n_dir, MAT_PLASTER, [COL_SUN_B, COL_SUN_T, COL_SUN_T, COL_SUN_B])
        rim_n = u_dir * (ou0 + ou1) + Vector((0, 0, (oz0 + oz1) - 2.0 * z_center))
        add_face(bm, uv, col, (pt(ou0, -0.02, oz0), pt(ou0, d_ring, oz0), pt(ou1, d_ring, oz1), pt(ou1, -0.02, oz1)), rim_n, MAT_PLASTER, [COL_SUN_B, COL_SUN_T, COL_SUN_T, COL_SUN_B])

    # Bold `sun`-gold clock hands (10:10) as proud quads
    def hand_quad(angle_rad: float, length: float, hw: float) -> None:
        du, dz = math.cos(angle_rad), math.sin(angle_rad)
        pu, pz = -dz * hw, du * hw
        pts = (
            pt(-du * 0.06 - pu, d_hand, z_center - dz * 0.06 - pz),
            pt(-du * 0.06 + pu, d_hand, z_center - dz * 0.06 + pz),
            pt(du * length + pu * 0.65, d_hand, z_center + dz * length + pz * 0.65),
            pt(du * length - pu * 0.65, d_hand, z_center + dz * length - pz * 0.65),
        )
        add_face(bm, uv, col, pts, n_dir, MAT_PLASTER, [COL_SUN_T] * 4)

    hand_quad(math.radians(145.0), r_in * 0.64, 0.045)  # hour hand
    hand_quad(math.radians(32.0), r_in * 0.86, 0.036)   # minute hand

    # 4 cardinal `sun`-gold hour ticks (12, 3, 6, 9)
    for ang in (0.0, math.pi * 0.5, math.pi, math.pi * 1.5):
        du, dz = math.cos(ang), math.sin(ang)
        pu, pz = -dz * 0.036, du * 0.036
        r0, r1 = r_in * 0.72, r_in * 0.96
        pts = (
            pt(du * r0 - pu, d_face + 0.02, z_center + dz * r0 - pz),
            pt(du * r0 + pu, d_face + 0.02, z_center + dz * r0 + pz),
            pt(du * r1 + pu, d_face + 0.02, z_center + dz * r1 + pz),
            pt(du * r1 - pu, d_face + 0.02, z_center + dz * r1 - pz),
        )
        add_face(bm, uv, col, pts, n_dir, MAT_PLASTER, [COL_SUN_T] * 4)


def add_rose_window(bm, uv, col, y_wall: float, z_center: float, radius: float = 0.86) -> None:
    """Circular rose window centered on the front (-Y) nave gable with chunky stone
    ring, warm sunlit glass (`#F4D484`), and oak wheel tracery."""
    origin = Vector((0.0, y_wall, 0.0))
    u_dir = Vector((1.0, 0.0, 0.0))
    n_dir = Vector((0.0, -1.0, 0.0))
    segs = 8
    r_in = radius * 0.78
    d_glass = 0.025
    d_ring = 0.16
    c_st_b = ao_col(0.84, 0.06)
    c_st_t = ao_col(0.98, 0.01)
    c_oak = ao_col(0.84, 0.05)

    def pt(u: float, d: float, z: float) -> Vector:
        return origin + u_dir * u + n_dir * d + Vector((0.0, 0.0, z))

    ring_out = [(radius * math.cos(2 * math.pi * i / segs), z_center + radius * math.sin(2 * math.pi * i / segs)) for i in range(segs)]
    ring_in = [(r_in * math.cos(2 * math.pi * i / segs), z_center + r_in * math.sin(2 * math.pi * i / segs)) for i in range(segs)]

    # Recessed warm sunlit glass
    add_face(bm, uv, col, [pt(u, d_glass, z) for u, z in ring_in], n_dir, MAT_PLASTER, [COL_GLASS_T] * segs)

    # Chunky stone circular frame
    for i in range(segs):
        j = (i + 1) % segs
        ou0, oz0 = ring_out[i]
        ou1, oz1 = ring_out[j]
        iu0, iz0 = ring_in[i]
        iu1, iz1 = ring_in[j]
        add_face(bm, uv, col, (pt(iu0, d_ring, iz0), pt(ou0, d_ring, oz0), pt(ou1, d_ring, oz1), pt(iu1, d_ring, iz1)), n_dir, MAT_STONE, [c_st_b, c_st_t, c_st_t, c_st_b])
        rim_n = u_dir * (ou0 + ou1) + Vector((0, 0, (oz0 + oz1) - 2.0 * z_center))
        add_face(bm, uv, col, (pt(ou0, -0.04, oz0), pt(ou0, d_ring, oz0), pt(ou1, d_ring, oz1), pt(ou1, -0.04, oz1)), rim_n, MAT_STONE, [c_st_b, c_st_t, c_st_t, c_st_b])

    # Oak wheel cross tracery (vertical, horizontal, and 2 diagonals)
    for ang in (0.0, math.pi * 0.25, math.pi * 0.50, math.pi * 0.75):
        du, dz = math.cos(ang), math.sin(ang)
        pu, pz = -dz * 0.036, du * 0.036
        add_face(
            bm, uv, col,
            (pt(-du * r_in - pu, 0.075, z_center - dz * r_in - pz),
             pt(-du * r_in + pu, 0.075, z_center - dz * r_in + pz),
             pt(du * r_in + pu, 0.075, z_center + dz * r_in + pz),
             pt(du * r_in - pu, 0.075, z_center + dz * r_in - pz)),
            n_dir, MAT_TIMBER, [c_oak] * 4,
        )


def add_gable_roof_y(
    bm, uv, col, ex0: float, ex1: float, ey0: float, ey1: float,
    ridge_z_top: float, slope: float, slab_dz: float,
    purlin_xs: tuple[float, ...] = (), tile_scale: float = 2.2,
    skip_back_barge: bool = False,
) -> None:
    """Overhanging weathered slate gable roof (ridge along Y at X = 0)."""
    def zt(x: float) -> float:
        return ridge_z_top - slope * abs(x)

    def zb(x: float) -> float:
        return zt(x) - slab_dz

    scos = 1.0 / math.sqrt(1.0 + slope * slope)

    def ruv(p: Vector) -> tuple[float, float]:
        return (p.y / tile_scale, (ex1 - abs(p.x)) / (scos * tile_scale))

    c_re, c_rp = ao_col(0.91, 0.06), ao_col(1.00, 0.0)
    c_si, c_so = ao_col(0.76, 0.08), ao_col(0.88, 0.04)
    c_ob, c_ot = ao_col(0.84, 0.05), ao_col(0.98, 0.0)

    # Outer slate slopes
    lp = [Vector((ex0, ey0, zt(ex0))), Vector((ex0, ey1, zt(ex0))), Vector((0.0, ey1, ridge_z_top)), Vector((0.0, ey0, ridge_z_top))]
    rp = [Vector((ex1, ey1, zt(ex1))), Vector((ex1, ey0, zt(ex1))), Vector((0.0, ey0, ridge_z_top)), Vector((0.0, ey1, ridge_z_top))]
    add_face(bm, uv, col, lp, (-slope, 0, 1), MAT_ROOF, [c_re, c_re, c_rp, c_rp], explicit_uvs=[ruv(p) for p in lp])
    add_face(bm, uv, col, rp, (slope, 0, 1), MAT_ROOF, [c_re, c_re, c_rp, c_rp], explicit_uvs=[ruv(p) for p in rp])

    # Timber underside soffits
    add_face(bm, uv, col, (Vector((0, ey0, zb(0))), Vector((0, ey1, zb(0))), Vector((ex0, ey1, zb(ex0))), Vector((ex0, ey0, zb(ex0)))), (slope, 0, -1), MAT_TIMBER, [c_si, c_si, c_so, c_so], "y")
    add_face(bm, uv, col, (Vector((0, ey1, zb(0))), Vector((0, ey0, zb(0))), Vector((ex1, ey0, zb(ex1))), Vector((ex1, ey1, zb(ex1)))), (-slope, 0, -1), MAT_TIMBER, [c_si, c_si, c_so, c_so], "y")

    # Eave fascia boards
    add_box(bm, uv, col, ex0 - 0.04, ex0 + 0.04, ey0, ey1, zb(ex0) - 0.03, zt(ex0) + 0.01, MAT_TIMBER, c_ob, c_ot, "y")
    add_box(bm, uv, col, ex1 - 0.04, ex1 + 0.04, ey0, ey1, zb(ex1) - 0.03, zt(ex1) + 0.01, MAT_TIMBER, c_ob, c_ot, "y")

    # Gable bargeboards closing only roof slab thickness
    ends = ((ey0 - 0.02, ey0 + 0.06),) if skip_back_barge else ((ey0 - 0.02, ey0 + 0.06), (ey1 - 0.06, ey1 + 0.02))
    for by0, by1 in ends:
        for xe in (ex0, ex1):
            zbe, zte = zb(xe) - 0.05, zt(xe)
            zbr = zb(0) - 0.05
            add_face(bm, uv, col, ((xe, by0, zbe), (xe, by0, zte), (0, by0, ridge_z_top), (0, by0, zbr)), (0, -1, 0), MAT_TIMBER, [c_ob, c_ot, c_ot, c_ob], "x")
            add_face(bm, uv, col, ((xe, by1, zte), (xe, by1, zbe), (0, by1, zbr), (0, by1, ridge_z_top)), (0, 1, 0), MAT_TIMBER, [c_ot, c_ob, c_ob, c_ot], "x")
            ns = (-slope, 0, 1) if xe < 0 else (slope, 0, 1)
            add_face(bm, uv, col, ((xe, by0, zte), (xe, by1, zte), (0, by1, ridge_z_top), (0, by0, ridge_z_top)), ns, MAT_TIMBER, [c_ot] * 4, "x")
            add_face(bm, uv, col, ((xe, by1, zbe), (xe, by0, zbe), (0, by0, zbr), (0, by1, zbr)), (-ns[0], 0, -1), MAT_TIMBER, [c_ob] * 4, "x")

    # Peaked ridge cap + protruding ridge beam & purlins
    rw = 0.13
    add_face(bm, uv, col, ((-rw, ey0 - 0.04, zt(rw) + 0.03), (-rw, ey1 + 0.04, zt(rw) + 0.03), (0, ey1 + 0.04, ridge_z_top + 0.08), (0, ey0 - 0.04, ridge_z_top + 0.08)), (-1, 0, 1.3), MAT_TIMBER, [c_ob, c_ob, c_ot, c_ot], "y")
    add_face(bm, uv, col, ((rw, ey1 + 0.04, zt(rw) + 0.03), (rw, ey0 - 0.04, zt(rw) + 0.03), (0, ey0 - 0.04, ridge_z_top + 0.08), (0, ey1 + 0.04, ridge_z_top + 0.08)), (1, 0, 1.3), MAT_TIMBER, [c_ob, c_ob, c_ot, c_ot], "y")
    add_box(bm, uv, col, -0.10, 0.10, ey0 - 0.14, ey1 + 0.14, zb(0) - 0.24, zb(0) + 0.02, MAT_TIMBER, c_ob, c_ot, "y", skip_faces=("+z",))
    for px in purlin_xs:
        pz = zb(px)
        add_box(bm, uv, col, px - 0.09, px + 0.09, ey0 - 0.10, ey1 + 0.10, pz - 0.19, pz + 0.02, MAT_TIMBER, c_ob, c_ot, "y", skip_faces=("+z",))


# ---------------------------------------------------------------------------
# Main church builder (`pp_church`)
# ---------------------------------------------------------------------------


def build_church(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    mesh = bpy.data.meshes.new("pp_church")
    obj = bpy.data.objects.new("pp_church", mesh)
    bpy.context.collection.objects.link(obj)
    for m in ("Stone", "Plaster", "Timber", "Roof"):
        obj.data.materials.append(mats[m])

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    c_st_root = ao_col(0.72, 0.12)
    c_st_mid = ao_col(0.89, 0.05)
    c_st_top = ao_col(0.98, 0.01)
    c_pl_bot = ao_col(0.86, 0.06)
    c_pl_mid = ao_col(0.98, 0.01)
    c_pl_eave = ao_col(0.83, 0.08)
    c_oak_b = ao_col(0.80, 0.06)
    c_oak_t = ao_col(0.96, 0.01)

    # ------------------------------------------------------------------
    # 1) NAVE: battered granite plinth, cream plaster walls, steep slate roof
    # ------------------------------------------------------------------
    nx = 3.80       # nave half-width -> 7.60 m core walls (8.8 m eaves)
    ny0, ny1 = -5.40, 4.40  # 9.80 m nave length (+ porch & apse = ~14.3 m)
    ncy = 0.5 * (ny0 + ny1)
    nhy = 0.5 * (ny1 - ny0)
    z_plinth = 1.02
    z_cap = 1.14
    z_eave = 5.85

    # Solid battered granite plinth buried to FOOT_Z0 = -1.20 m + beveled cap
    add_frustum(bm, uv, col, 0.0, ncy, FOOT_Z0, z_plinth, nx + 0.24, nhy + 0.24, nx + 0.12, nhy + 0.12, MAT_STONE, c_st_root, c_st_mid, cap_bottom=True)
    add_frustum(bm, uv, col, 0.0, ncy, z_plinth, z_cap, nx + 0.14, nhy + 0.14, nx + 0.02, nhy + 0.02, MAT_STONE, c_st_mid, c_st_top, cap_top=True)

    # Warm cream plaster nave walls (z_cap..z_eave)
    add_box(bm, uv, col, -nx, nx, ny0, ny1, z_cap - 0.02, z_eave, MAT_PLASTER, c_pl_bot, c_pl_eave, skip_faces=("-z", "+z"))

    # Steep weathered slate nave roof (ridge along Y at X = 0)
    roof_slope = 1.12
    roof_dz = 0.24
    ex0, ex1 = -4.42, 4.42
    ey0, ey1 = ny0 - 0.58, ny1 + 0.48
    ridge_z_top = z_eave + roof_slope * nx + roof_dz + 0.04  # ~10.39 m
    gable_peak = ridge_z_top - roof_dz + 0.08

    # Front (-Y) and rear (+Y) plaster gable triangles
    add_face(bm, uv, col, (Vector((-nx, ny0, z_eave)), Vector((nx, ny0, z_eave)), Vector((0.0, ny0, gable_peak))), (0, -1, 0), MAT_PLASTER, [c_pl_mid, c_pl_mid, c_pl_eave])
    add_face(bm, uv, col, (Vector((nx, ny1, z_eave)), Vector((-nx, ny1, z_eave)), Vector((0.0, ny1, gable_peak))), (0, 1, 0), MAT_PLASTER, [c_pl_mid, c_pl_mid, c_pl_eave])

    add_gable_roof_y(bm, uv, col, ex0, ex1, ey0, ey1, ridge_z_top, roof_slope, roof_dz, purlin_xs=(-2.15, 2.15), tile_scale=2.2)

    # Stepped granite corner & side buttresses (buried to FOOT_Z0!)
    # Front corners (-Y) and back-left corner; back-right is anchored by the bell tower!
    for sx in (-1.0, 1.0):
        add_buttress(bm, uv, col, Vector((sx * (nx - 0.28), ny0, 0.0)), Vector((1.0, 0.0, 0.0)), Vector((0.0, -1.0, 0.0)), 0.30, 0.42, 0.30, 4.95)
        add_buttress(bm, uv, col, Vector((sx * nx, ny0 + 0.34, 0.0)), Vector((0.0, 1.0, 0.0)), Vector((sx, 0.0, 0.0)), 0.30, 0.42, 0.30, 4.95)
    # Left flank (-X) intermediate & rear buttresses
    for by in (-1.95, 0.90, ny1 - 0.34):
        add_buttress(bm, uv, col, Vector((-nx, by, 0.0)), Vector((0.0, 1.0, 0.0)), Vector((-1.0, 0.0, 0.0)), 0.28, 0.42, 0.30, 4.95)
    # Right flank (+X) intermediate buttress between the 2 front-right windows
    add_buttress(bm, uv, col, Vector((nx, -2.35, 0.0)), Vector((0.0, 1.0, 0.0)), Vector((1.0, 0.0, 0.0)), 0.28, 0.42, 0.30, 4.95)

    # Recessed tall arched nave windows with warm sunlit glass (`#F4D484`)
    # 3 along left flank (-X)
    for wy in (-3.40, -0.52, 2.38):
        add_arched_window(bm, uv, col, Vector((-nx, wy, 0.0)), Vector((0.0, -1.0, 0.0)), Vector((-1.0, 0.0, 0.0)), 0.96, 2.05, 4.65, MAT_PLASTER, COL_GLASS_B, COL_GLASS_T)
    # 2 along right flank (+X) ahead of the engaged bell tower
    for wy in (-3.65, -1.05):
        add_arched_window(bm, uv, col, Vector((nx, wy, 0.0)), Vector((0.0, 1.0, 0.0)), Vector((1.0, 0.0, 0.0)), 0.96, 2.05, 4.65, MAT_PLASTER, COL_GLASS_B, COL_GLASS_T)

    # ------------------------------------------------------------------
    # 2) POLYGONAL EASTERN APSE (Back, +Y side: 3 outer facets + side cheeks)
    # ------------------------------------------------------------------
    apse_cy = ny1 - 0.02
    apse_r = 2.68
    z_apse_eave = 5.20
    z_apse_peak = 8.35
    # 6 vertices around the +Y semicircle: angles 0°, 36°, 72°, 108°, 144°, 180°
    ap_angs = [math.radians(a) for a in (0.0, 36.0, 72.0, 108.0, 144.0, 180.0)]

    def ap_ring(r_scale: float, z: float) -> list[Vector]:
        r = apse_r * r_scale
        return [Vector((r * math.cos(a), apse_cy + r * math.sin(a), z)) for a in ap_angs]

    # Buried battered granite apse plinth (FOOT_Z0..z_plinth) + beveled stone cap
    r_pb = ap_ring(1.09, FOOT_Z0)
    r_pt = ap_ring(1.045, z_plinth)
    r_ct = ap_ring(1.005, z_cap)
    r_w0 = ap_ring(1.00, z_cap - 0.02)
    r_w1 = ap_ring(1.00, z_apse_eave)

    for i in range(5):
        out_a = 0.5 * (ap_angs[i] + ap_angs[i + 1])
        out_n = Vector((math.cos(out_a), math.sin(out_a), 0.0))
        add_face(bm, uv, col, (r_pb[i], r_pb[i + 1], r_pt[i + 1], r_pt[i]), out_n, MAT_STONE, [c_st_root, c_st_root, c_st_mid, c_st_mid])
        add_face(bm, uv, col, (r_pt[i], r_pt[i + 1], r_ct[i + 1], r_ct[i]), out_n + Vector((0, 0, 1.5)), MAT_STONE, [c_st_mid, c_st_mid, c_st_top, c_st_top])
        add_face(bm, uv, col, (r_w0[i], r_w0[i + 1], r_w1[i + 1], r_w1[i]), out_n, MAT_PLASTER, [c_pl_bot, c_pl_bot, c_pl_eave, c_pl_eave])

    # Bottom cap for buried apse plinth
    ap_bot_poly = [Vector((apse_r * 1.09, apse_cy, FOOT_Z0))] + r_pb[1:]
    add_face(bm, uv, col, ap_bot_poly, (0, 0, -1), MAT_STONE, [c_st_root] * len(ap_bot_poly))

    # Faceted weathered slate hipped apse roof + timber soffit & fascia
    r_reave = ap_ring(1.19, z_apse_eave - 0.24)
    r_rsof = ap_ring(1.19, z_apse_eave - 0.38)
    r_wsof = ap_ring(0.98, z_apse_eave - 0.16)
    ap_apex = Vector((0.0, apse_cy - 0.12, z_apse_peak))
    c_re, c_rp = ao_col(0.91, 0.06), ao_col(1.00, 0.0)
    for i in range(5):
        out_a = 0.5 * (ap_angs[i] + ap_angs[i + 1])
        out_n = Vector((math.cos(out_a), math.sin(out_a), 0.72))
        p0, p1 = r_reave[i], r_reave[i + 1]
        add_face(bm, uv, col, (p0, p1, ap_apex), out_n, MAT_ROOF, [c_re, c_re, c_rp], explicit_uvs=[(0.0, 0.0), (1.0, 0.0), (0.5, 1.7)])
        # Eave fascia rim & soffit
        add_face(bm, uv, col, (r_rsof[i], r_rsof[i + 1], p1, p0), Vector((math.cos(out_a), math.sin(out_a), 0.0)), MAT_TIMBER, [c_oak_b, c_oak_b, c_oak_t, c_oak_t])
        add_face(bm, uv, col, (r_rsof[i + 1], r_rsof[i], r_wsof[i], r_wsof[i + 1]), (0, 0, -1), MAT_TIMBER, [c_oak_b] * 4)

    # 3 recessed tall arched windows on the 3 central apse facets (i = 1, 2, 3)
    for i in (1, 2, 3):
        p0, p1 = r_w0[i], r_w0[i + 1]
        mid = Vector((0.5 * (p0.x + p1.x), 0.5 * (p0.y + p1.y), 0.0))
        u_vec = (p1 - p0)
        u_vec.z = 0.0
        u_vec.normalize()
        n_vec = Vector((u_vec.y, -u_vec.x, 0.0)).normalized()
        if n_vec.dot(Vector((mid.x, mid.y - apse_cy, 0.0))) < 0.0:
            n_vec = -n_vec
            u_vec = -u_vec
        add_arched_window(bm, uv, col, mid, u_vec, n_vec, 0.76, 2.05, 4.35, MAT_PLASTER, COL_GLASS_B, COL_GLASS_T, muntin=True)

    # ------------------------------------------------------------------
    # 3) GABLED OAK-AND-STONE FRONT ENTRY PORCH (-Y) + ARCHED DOORS + ROSE WINDOW
    # ------------------------------------------------------------------
    px = 1.92
    py_out = ny0 - 1.85  # -7.25 m
    z_step_top = 0.30
    z_porch_eave = 3.42
    porch_slope = 0.86
    porch_dz = 0.18
    porch_ridge = z_porch_eave + porch_slope * (px + 0.30) + porch_dz  # ~5.51 m

    # Broad grounded granite entry porch platform & front stair buried to FOOT_Z0
    add_box(bm, uv, col, -px - 0.18, px + 0.18, py_out - 0.16, ny0 + 0.08, FOOT_Z0, z_step_top, MAT_STONE, c_st_root, c_st_top)
    add_box(bm, uv, col, -1.55, 1.55, py_out - 0.62, py_out - 0.12, FOOT_Z0, z_step_top * 0.52, MAT_STONE, c_st_root, c_st_mid)

    # Low battered granite porch dwarf walls on left & right sides (z_step_top..1.25 m)
    for sx in (-1.0, 1.0):
        x_a = sx * (px - 0.36) if sx > 0 else -px
        x_b = sx * px if sx > 0 else -(px - 0.36)
        add_box(bm, uv, col, x_a, x_b, py_out + 0.04, ny0 + 0.04, z_step_top - 0.02, 1.24, MAT_STONE, c_st_mid, c_st_top, skip_faces=("-z",))
        # Stout oak corner posts rising from dwarf walls to porch eave plate
        px_c = sx * (px - 0.18)
        add_box(bm, uv, col, px_c - 0.14, px_c + 0.14, py_out + 0.06, py_out + 0.34, 1.22, z_porch_eave, MAT_TIMBER, c_oak_b, c_oak_t, "z", skip_faces=("-z", "+z"))
        # Side top eave beam back into nave wall
        add_box(bm, uv, col, px_c - 0.13, px_c + 0.13, py_out + 0.02, ny0 + 0.06, z_porch_eave - 0.24, z_porch_eave + 0.04, MAT_TIMBER, c_oak_b, c_oak_t, "y")

    # Front porch tie-beam, king post & plaster-filled gable pediment
    add_box(bm, uv, col, -px - 0.04, px + 0.04, py_out + 0.02, py_out + 0.32, z_porch_eave - 0.26, z_porch_eave + 0.04, MAT_TIMBER, c_oak_b, c_oak_t, "x")
    p_peak_in = porch_ridge - porch_dz + 0.04
    add_face(bm, uv, col, (Vector((-px + 0.06, py_out + 0.14, z_porch_eave)), Vector((px - 0.06, py_out + 0.14, z_porch_eave)), Vector((0.0, py_out + 0.14, p_peak_in))), (0, -1, 0), MAT_PLASTER, [c_pl_mid, c_pl_mid, c_pl_eave])
    add_face(bm, uv, col, (Vector((px - 0.06, py_out + 0.26, z_porch_eave)), Vector((-px + 0.06, py_out + 0.26, z_porch_eave)), Vector((0.0, py_out + 0.26, p_peak_in))), (0, 1, 0), MAT_PLASTER, [c_pl_bot, c_pl_bot, c_pl_eave])
    # King post & knee braces on front porch gable
    add_box(bm, uv, col, -0.09, 0.09, py_out + 0.05, py_out + 0.22, z_porch_eave, p_peak_in - 0.10, MAT_TIMBER, c_oak_b, c_oak_t, "z", skip_faces=("-z", "+z"))
    add_box(bm, uv, col, -1.05, 1.05, py_out + 0.06, py_out + 0.20, z_porch_eave + 0.72, z_porch_eave + 0.88, MAT_TIMBER, c_oak_b, c_oak_t, "x")

    # Steep gabled slate porch roof
    add_gable_roof_y(bm, uv, col, -px - 0.36, px + 0.36, py_out - 0.34, ny0 + 0.22, porch_ridge, porch_slope, porch_dz, tile_scale=1.9, skip_back_barge=True)

    # Heavy arched oak double doors recessed in the nave front wall (`y = ny0`)
    add_arched_window(
        bm, uv, col, Vector((0.0, ny0, 0.0)), Vector((1.0, 0.0, 0.0)), Vector((0.0, -1.0, 0.0)),
        width=1.82, z0=z_step_top, z1=2.98,
        back_mat=MAT_TIMBER, back_col_b=ao_col(0.84, 0.04), back_col_t=ao_col(0.98, 0.01),
        frame_mat=MAT_STONE, muntin=False,
    )
    # Central oak door astragal seam + 4 forged-iron (`ink`) strap hinges + 2 pulls
    add_box(bm, uv, col, -0.035, 0.035, ny0 - 0.075, ny0 - 0.01, z_step_top + 0.04, 2.92, MAT_TIMBER, c_oak_b, c_oak_t, "z", skip_faces=("+y", "-z", "+z"))
    for hz in (0.88, 1.96):
        for xh0, xh1 in ((-0.80, -0.14), (0.14, 0.80)):
            add_box(bm, uv, col, xh0, xh1, ny0 - 0.068, ny0 - 0.015, hz, hz + 0.085, MAT_PLASTER, COL_INK_B, COL_INK_T, "x", skip_faces=("+y",))
    for hx_p in (-0.16, 0.16):
        add_box(bm, uv, col, hx_p - 0.035, hx_p + 0.035, ny0 - 0.095, ny0 - 0.015, 1.28, 1.52, MAT_PLASTER, COL_INK_B, COL_INK_T, "z", skip_faces=("+y",))

    # Circular rose window centered on upper front nave gable above porch roof
    add_rose_window(bm, uv, col, y_wall=ny0, z_center=7.02, radius=0.88)

    # ------------------------------------------------------------------
    # 4) BELL TOWER (3.8 x 3.8 m shaft to ~14.0 m) + CLOCKS + BELFRY + ALPINE SPIRE (~21.75 m)
    # ------------------------------------------------------------------
    tcx, tcy = 3.35, 2.35  # engaged into right-rear shoulder of nave (X: 1.45..5.25, Y: 0.45..4.25)
    th = 1.90              # 3.80 x 3.80 m square shaft
    z_belt1 = 5.85         # aligns with nave eave line
    z_belt2 = 10.48        # clears nave roof ridge (10.39 m) before clock & belfry stage
    z_tower_top = 14.02    # base of spire eaves

    # Buried battered granite plinth & cap for bell tower (FOOT_Z0..z_cap)
    add_frustum(bm, uv, col, tcx, tcy, FOOT_Z0, z_plinth, th + 0.24, th + 0.24, th + 0.12, th + 0.12, MAT_STONE, c_st_root, c_st_mid, cap_bottom=True)
    add_frustum(bm, uv, col, tcx, tcy, z_plinth, z_cap, th + 0.14, th + 0.14, th + 0.02, th + 0.02, MAT_STONE, c_st_mid, c_st_top, cap_top=True)

    # Main cream plaster bell tower shaft (z_cap..z_tower_top)
    add_box(bm, uv, col, tcx - th, tcx + th, tcy - th, tcy + th, z_cap - 0.02, z_tower_top, MAT_PLASTER, c_pl_bot, c_pl_mid, skip_faces=("-z", "+z"))

    # Chunky granite corner pilasters/quoins wrapping all 4 tower corners
    q = 0.24
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            qx = tcx + sx * (th - q * 0.5 + 0.05)
            qy = tcy + sy * (th - q * 0.5 + 0.05)
            add_box(bm, uv, col, qx - q * 0.65, qx + q * 0.65, qy - q * 0.65, qy + q * 0.65, z_cap, z_tower_top - 0.10, MAT_STONE, c_st_mid, c_st_top, skip_faces=("-z", "+z"))

    # Projecting granite stringcourses & top belfry cornice
    for zb0, zb1, pad in ((z_belt1 - 0.14, z_belt1 + 0.12, 0.13), (z_belt2 - 0.14, z_belt2 + 0.10, 0.15), (z_tower_top - 0.22, z_tower_top + 0.04, 0.22)):
        add_box(bm, uv, col, tcx - th - pad, tcx + th + pad, tcy - th - pad, tcy + th + pad, zb0, zb1, MAT_STONE, c_st_mid, c_st_top, skip_faces=("+z",) if pad > 0.2 else ())

    # Two stacked arched lancet windows on outer +X tower shaft (ground & mid-stage)
    for lz0, lz1 in ((2.55, 4.15), (7.10, 8.70)):
        add_arched_window(bm, uv, col, Vector((tcx + th, tcy, 0.0)), Vector((0.0, 1.0, 0.0)), Vector((1.0, 0.0, 0.0)), 0.54, lz0, lz1, MAT_PLASTER, COL_GLASS_B, COL_GLASS_T, muntin=False)

    # All 4 tower sides: circular `sun`-gold & `ink` clock dials + recessed arched `ink` belfry louvres
    tower_faces = (
        (Vector((tcx, tcy - th, 0.0)), Vector((1.0, 0.0, 0.0)), Vector((0.0, -1.0, 0.0))),   # -Y front
        (Vector((tcx + th, tcy, 0.0)), Vector((0.0, 1.0, 0.0)), Vector((1.0, 0.0, 0.0))),   # +X right
        (Vector((tcx, tcy + th, 0.0)), Vector((-1.0, 0.0, 0.0)), Vector((0.0, 1.0, 0.0))),  # +Y back
        (Vector((tcx - th, tcy, 0.0)), Vector((0.0, -1.0, 0.0)), Vector((-1.0, 0.0, 0.0))), # -X left
    )
    for f_orig, f_u, f_n in tower_faces:
        add_clock_dial(bm, uv, col, f_orig, f_u, f_n, z_center=11.24, radius=0.62)
        add_arched_window(
            bm, uv, col, f_orig, f_u, f_n,
            width=1.22, z0=12.16, z1=13.70,
            back_mat=MAT_PLASTER, back_col_b=COL_INK_B, back_col_t=COL_INK_T,
            frame_mat=MAT_STONE, louvres=3, muntin=False,
        )

    # Dramatic broached 8-sided weathered slate alpine spire (z = 13.95 .. 20.62 m)
    z_sp_eave = 13.95
    z_sp_broach = 15.05
    z_sp_tip = 20.62
    sp_eave = th + 0.44   # 2.34 m half-width overhanging cornice
    sp_oct_r = 1.66       # octagonal spire base radius at broach top
    sp_tip_r = 0.09

    # Square eave ring (4 corners) & overhanging timber soffit
    sq_e = [
        Vector((tcx - sp_eave, tcy - sp_eave, z_sp_eave)),
        Vector((tcx + sp_eave, tcy - sp_eave, z_sp_eave)),
        Vector((tcx + sp_eave, tcy + sp_eave, z_sp_eave)),
        Vector((tcx - sp_eave, tcy + sp_eave, z_sp_eave)),
    ]
    sq_sof = [Vector((p.x, p.y, z_sp_eave - 0.14)) for p in sq_e]
    sq_in = [
        Vector((tcx - th, tcy - th, z_sp_eave - 0.02)),
        Vector((tcx + th, tcy - th, z_sp_eave - 0.02)),
        Vector((tcx + th, tcy + th, z_sp_eave - 0.02)),
        Vector((tcx - th, tcy + th, z_sp_eave - 0.02)),
    ]
    for i in range(4):
        j = (i + 1) % 4
        mid = (sq_e[i] + sq_e[j]) * 0.5
        out_n = Vector((mid.x - tcx, mid.y - tcy, 0.0)).normalized()
        add_face(bm, uv, col, (sq_sof[i], sq_sof[j], sq_e[j], sq_e[i]), out_n, MAT_TIMBER, [c_oak_b, c_oak_b, c_oak_t, c_oak_t])
        add_face(bm, uv, col, (sq_sof[j], sq_sof[i], sq_in[i], sq_in[j]), (0, 0, -1), MAT_TIMBER, [c_oak_b] * 4)

    # Regular 8-sided octagon vertices aligned with cardinal edges (angles -112.5°, -67.5°, ...)
    oct_angs = [math.radians(-112.5 + 45.0 * k) for k in range(8)]
    oct_b = [Vector((tcx + sp_oct_r * math.cos(a), tcy + sp_oct_r * math.sin(a), z_sp_broach)) for a in oct_angs]
    oct_t = [Vector((tcx + sp_tip_r * math.cos(a), tcy + sp_tip_r * math.sin(a), z_sp_tip)) for a in oct_angs]

    c_sp_b = ao_col(0.89, 0.07)
    c_sp_m = ao_col(0.95, 0.03)
    c_sp_t = ao_col(1.00, 0.0)

    # Lower broached transition (4 cardinal trapezoids + 4 corner broach triangles)
    for k in range(4):
        c0, c1 = sq_e[k], sq_e[(k + 1) % 4]
        o0, o1 = oct_b[2 * k], oct_b[(2 * k + 1) % 8]
        o_prev = oct_b[(2 * k - 1) % 8]
        # Cardinal sloped skirt trapezoid
        mid_c = (c0 + c1 + o0 + o1) * 0.25
        add_face(bm, uv, col, (c0, c1, o1, o0), Vector((mid_c.x - tcx, mid_c.y - tcy, 0.65)), MAT_ROOF, [c_sp_b, c_sp_b, c_sp_m, c_sp_m], explicit_uvs=[(0.0, 0.0), (1.8, 0.0), (1.4, 0.8), (0.4, 0.8)])
        # Corner broach triangle closing diagonal bevel cleanly
        mid_b = (c0 + o0 + o_prev) / 3.0
        add_face(bm, uv, col, (c0, o0, o_prev), Vector((mid_b.x - tcx, mid_b.y - tcy, 0.55)), MAT_ROOF, [c_sp_b, c_sp_m, c_sp_m], explicit_uvs=[(0.5, 0.0), (1.0, 0.8), (0.0, 0.8)])

    # Tall 8-sided faceted weathered slate needle spire (z_sp_broach..z_sp_tip)
    for k in range(8):
        kn = (k + 1) % 8
        p0, p1, q1, q0 = oct_b[k], oct_b[kn], oct_t[kn], oct_t[k]
        mid = (p0 + p1 + q1 + q0) * 0.25
        add_face(bm, uv, col, (p0, p1, q1, q0), Vector((mid.x - tcx, mid.y - tcy, 0.35)), MAT_ROOF, [c_sp_m, c_sp_m, c_sp_t, c_sp_t], explicit_uvs=[(0.0, 0.0), (0.85, 0.0), (0.48, 3.0), (0.37, 3.0)])

    # Chunky sculpted `sun`-gold finial (faceted orb + collar + bold cross reaching ~21.68 m)
    z_orb_c = z_sp_tip + 0.16
    orb_r = 0.23
    orb_ring = [Vector((tcx + orb_r * math.cos(a), tcy + orb_r * math.sin(a), z_orb_c)) for a in oct_angs]
    orb_bot = Vector((tcx, tcy, z_sp_tip - 0.04))
    orb_top = Vector((tcx, tcy, z_orb_c + 0.22))
    for k in range(8):
        kn = (k + 1) % 8
        m_dn = (orb_ring[k] + orb_ring[kn] + orb_bot) / 3.0
        m_up = (orb_ring[k] + orb_ring[kn] + orb_top) / 3.0
        add_face(bm, uv, col, (orb_ring[kn], orb_ring[k], orb_bot), m_dn - Vector((tcx, tcy, z_orb_c)), MAT_PLASTER, [COL_SUN_B] * 3)
        add_face(bm, uv, col, (orb_ring[k], orb_ring[kn], orb_top), m_up - Vector((tcx, tcy, z_orb_c)), MAT_PLASTER, [COL_SUN_B, COL_SUN_B, COL_SUN_T])

    # Bold golden alpine cross atop the orb (vertical shaft + crossbar, chunky 12 cm thickness)
    add_box(bm, uv, col, tcx - 0.06, tcx + 0.06, tcy - 0.06, tcy + 0.06, z_orb_c + 0.16, 21.75, MAT_PLASTER, COL_SUN_B, COL_SUN_T, skip_faces=("-z",))
    add_box(bm, uv, col, tcx - 0.32, tcx + 0.32, tcy - 0.055, tcy + 0.055, 21.31, 21.44, MAT_PLASTER, COL_SUN_B, COL_SUN_T)

    # Finalize triangulated mesh with single active linear COLOR_0 attribute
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


def export_gltf(obj: bpy.types.Object, asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    kw = dict(
        filepath=path, export_format="GLTF_SEPARATE", use_selection=True,
        export_apply=True, export_yup=True, export_texcoords=True,
        export_normals=True, export_materials="EXPORT", export_image_format="AUTO",
        export_vertex_color="ACTIVE", export_all_vertex_colors=False,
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

    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        name = (
            "church_plaster.png" if "plaster" in raw
            else "church_timber.png" if "timber" in raw
            else "church_roof.png" if "roof" in raw
            else "church_stone.png"
        )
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
        st = bv.get("byteStride") or 12
        return [struct.unpack_from("<3f", blob, start + i * st) for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5123:
        st = bv.get("byteStride") or 2
        return [struct.unpack_from("<H", blob, start + i * st)[0] for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5125:
        st = bv.get("byteStride") or 4
        return [struct.unpack_from("<I", blob, start + i * st)[0] for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5123:
        k = 4 if atype == "VEC4" else 3
        st = bv.get("byteStride") or (k * 2)
        return [tuple(v / 65535.0 for v in struct.unpack_from(f"<{k}H", blob, start + i * st)) for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5126:
        k = 4 if atype == "VEC4" else 3
        st = bv.get("byteStride") or (k * 4)
        return [struct.unpack_from(f"<{k}f", blob, start + i * st) for i in range(acc["count"])]
    raise RuntimeError(f"Unsupported accessor {atype}/{ctype}")


def verify_gltf(path: str, asset_id: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"{asset_id}: unexpected node transform '{k}'"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor") == 0.0

    mins, maxs, max_r = [math.inf] * 3, [-math.inf] * 3, 0.0
    total_tris, surfaces = 0, []
    c0_min, c0_max, has_c1 = 1.0, 0.0, False
    tris_data: list[tuple[str, tuple[float, float, float], Vector]] = []

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        has_c1 = has_c1 or ("COLOR_1" in attrs)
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
            c0_min, c0_max = min(c0_min, min(c[:3])), max(c0_max, max(c[:3]))
        tri_count = len(indices) // 3
        total_tris += tri_count
        surfaces.append(dict(
            material=mat_name, triangles=tri_count, transparency="none",
            alpha_scissor_threshold=None, cull_disabled=False, vertex_color=True,
        ))
        for t in range(tri_count):
            p0, p1, p2 = (Vector(positions[indices[t * 3 + k]]) for k in range(3))
            cen = ((p0.x + p1.x + p2.x) / 3.0, (p0.y + p1.y + p2.y) / 3.0, (p0.z + p1.z + p2.z) / 3.0)
            fn = (p1 - p0).cross(p2 - p0)
            if fn.length > 1e-8:
                fn.normalize()
                tris_data.append((mat_name, cen, fn))

    assert not has_c1, f"{asset_id}: unexpected COLOR_1"
    assert abs(mins[1] - FOOT_Z0) < 0.01, f"{asset_id}: min Y={mins[1]} != {FOOT_Z0}"
    assert 20.5 <= maxs[1] <= 23.0, f"{asset_id}: max Y={maxs[1]} outside 20.5..23.0 m"
    assert 1200 <= total_tris <= 2000, f"{asset_id}: tris={total_tris} outside 1200..2000"

    def check_dir(label: str, mat_filter: str | None, pred, axis: int, sign: float) -> None:
        hits = wrong = 0
        for mname, cen, fn in tris_data:
            if mat_filter is not None and mname != mat_filter:
                continue
            if not pred(cen) or abs(fn[axis]) < 0.45:
                continue
            if fn[axis] * sign > 0.45:
                hits += 1
            else:
                wrong += 1
        assert hits > 0 and wrong == 0, f"{asset_id} normal '{label}' FAILED (hits={hits}, wrong={wrong})"

    # Blender (x, y, z) -> glTF (x, z, -y)
    check_dir("plinth_bot", "Stone", lambda c: c[1] < -1.19, axis=1, sign=-1.0)
    check_dir("front_gable", "Plaster", lambda c: 6.0 < c[1] < 9.5 and abs(c[2] - 5.40) < 0.02, axis=2, sign=1.0)
    check_dir("left_nave_wall", "Plaster", lambda c: 1.5 < c[1] < 5.5 and abs(c[0] + 3.80) < 0.02, axis=0, sign=-1.0)
    check_dir("right_nave_wall", "Plaster", lambda c: 1.5 < c[1] < 5.5 and abs(c[0] - 3.80) < 0.02 and c[2] > 0.0, axis=0, sign=1.0)
    check_dir("roof_slopes_up", "Roof", lambda c: 5.5 < c[1] < 10.5, axis=1, sign=1.0)
    check_dir("tower_east_wall", "Plaster", lambda c: 6.0 < c[1] < 13.0 and abs(c[0] - 5.25) < 0.02, axis=0, sign=1.0)
    check_dir("tower_north_wall", "Plaster", lambda c: 6.0 < c[1] < 13.0 and abs(c[2] + 4.25) < 0.02, axis=2, sign=-1.0)

    # Radial outward check for steep 8-sided spire (glTF center: x=3.35, z=-2.35)
    spire_hits = spire_wrong = 0
    for mname, cen, fn in tris_data:
        if mname == "Roof" and cen[1] > 15.0:
            rad = Vector((cen[0] - 3.35, 0.0, cen[2] + 2.35)).normalized()
            if fn.dot(rad) > 0.50 and fn[1] > 0.05:
                spire_hits += 1
            else:
                spire_wrong += 1
    assert spire_hits >= 16 and spire_wrong == 0, f"{asset_id} spire radial check FAILED ({spire_hits}/{spire_wrong})"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    return dict(
        id=asset_id, triangles=total_tris, height_m=size[1], above_ground_m=round(maxs[1], 3),
        footprint_radius_m=round(max_r, 3), aabb_min_m=[round(v, 3) for v in mins],
        aabb_size_m=size, material_count=len(doc["materials"]), surfaces=surfaces,
        c0_min=round(c0_min, 4), c0_max=round(c0_max, 4),
    )


# ---------------------------------------------------------------------------
# Cycles studio preview (front 3/4 + rear 3/4 side-by-side with Z = 0 datum)
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, rgba_val, alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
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
    fwd = (target - loc).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()


def render_preview(church: bpy.types.Object) -> None:
    out_path = os.path.join(PREVIEW_DIR, "pp_church.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    created = []
    # Left: Front-Right 3/4 (-36°); Right: Rear-Left 3/4 (+144°)
    for x_pos, yaw_deg, name in ((-8.6, -36.0, "church_front34"), (8.6, 144.0, "church_rear34")):
        dup = church.copy()
        dup.name = name
        dup.location = (x_pos, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    # Translucent Z = 0 alpine meadow ground plane + crisp white Z = 0 datum edge
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gp = bpy.context.active_object
    gp.scale = (36.0, 20.0, 1.0)
    gp.data.materials.append(_make_simple_mat("MeadowDatum", (0.28, 0.42, 0.22, 1.0), alpha=0.45))
    created.append(gp)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -9.95, 0.0))
    dl = bpy.context.active_object
    dl.scale = (36.0, 0.08, 0.08)
    dl.data.materials.append(_make_simple_mat("DatumLine", (0.94, 0.97, 1.0, 1.0), alpha=0.95))
    created.append(dl)

    bpy.context.view_layer.update()
    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for dup in created[:2]:
        for v in dup.data.vertices:
            w = dup.matrix_world @ v.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    cen, span = (mn + mx) * 0.5, mx - mn

    scene = bpy.context.scene
    scene.render.resolution_x = 1800
    scene.render.resolution_y = 1100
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
        bg.inputs[0].default_value = (0.48, 0.62, 0.76, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.7
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-30))

    bpy.ops.object.light_add(type="AREA", location=(14.0, -30.0, 14.0))
    fill = bpy.context.active_object
    fill.data.energy = 1200.0
    fill.data.size = 26.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(70), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.10
    height = span.z * 1.18
    if width * scene.render.resolution_y / scene.render.resolution_x < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 200.0
    _aim_camera(cam, cen + Vector((0.0, -(span.y * 0.5 + 48.0), span.z * 0.42)), cen + Vector((0.0, 0.0, 0.4)))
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
        "Plaster": make_material("Plaster", tex_paths["plaster"]),
        "Timber": make_material("Timber", tex_paths["timber"]),
        "Roof": make_material("Roof", tex_paths["roof"]),
    }

    church = build_church(mats)
    gltf_path = export_gltf(church, "pp_church")
    info = verify_gltf(gltf_path, "pp_church")
    print(
        f"VERIFIED pp_church: tris={info['triangles']} mats={info['material_count']} "
        f"above_ground_m={info['above_ground_m']} aabb_min={info['aabb_min_m']} "
        f"aabb_size={info['aabb_size_m']} footprint_r={info['footprint_radius_m']} "
        f"c0=[{info['c0_min']}, {info['c0_max']}]"
    )

    manifest_entry = {
        "id": "pp_church",
        "pack": "penguin-pass",
        "kind": "building",
        "path": "res://assets/penguin-pass/models/pp_church.gltf",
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
        "notes": (
            "Alpine village church / chapel valley beacon (~21.7 m above ground) with "
            "battered granite plinth buried to glTF Y = -1.20 m, warm cream plaster nave "
            "with stepped stone buttresses, steep weathered slate roof, polygonal eastern "
            "apse, recessed tall arched sunlit windows, gabled oak-and-stone front entry "
            "porch with heavy arched timber double doors and circular rose window, and "
            "tall square stone-and-plaster bell tower with 4 circular sun-gold & ink clock "
            "dials, recessed arched ink belfry louvres, broached octagonal slate alpine "
            "spire, and sculpted sun-gold finial. Keep lift_m = 0.0."
        ),
    }

    render_preview(church)

    print("\n--- MANIFEST ENTRY ---")
    print(json.dumps(manifest_entry, indent=2))
    print("PP_CHURCH_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
