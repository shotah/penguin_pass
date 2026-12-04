# SPDX-License-Identifier: CC0-1.0
"""Sunlit Alpine Hillside Winery / Cantina for Penguin Pass (`pp_winery`).

Authors `pp_winery.gltf` + `.bin` and four 512x512 seamless matte painterly
textures (`winery_*.png`) in Blender 5.3 matching `docs/alpine-village.md`,
`docs/art-direction.md`, and `docs/blender-assets.md`:

- Footprint: ~11.0 x 8.5 m, height ~7.8 m above ground (900-1,600 tris).
- Ground contact at Blender Z = 0.0 m (glTF Y = 0.0 m) with solid battered
  granite cellar foundations extending down to Z = -1.20 m (glTF Y = -1.20 m).
  Manifest entry therefore uses `origin_at_base: false`, `lift_m: 0.0`.
- Dressed alpine granite cellar story with recessed semicircular stone voussoir
  cellar portal and heavy forged-iron-banded oak double doors.
- Warm sunlit ochre stucco upper facade (#DFB37A-#D49E62) with granite corner
  quoins, recessed sunlit windows, slate-blue (#547FA0) shutters, warm
  terracotta hipped roof with deep eaves & rafter tails, and stone chimney.
- Attached oak timber tasting pergola on a grounded stone terrace plinth with
  overhead trellis beams and chunky faceted alpine vine foliage (#3E786B-#5A8F63).
- Neat timber rack of 4 chunky faceted oak wine barrels with iron hoops
  (#28354A) resting beside the arched cellar portal.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_winery.py"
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

FOOT_Z0 = -1.20
STONE_BLOCK_W = 0.48
STONE_BLOCK_H = 0.28

# Material slot indices
MAT_STONE = 0
MAT_PLASTER = 1
MAT_TIMBER = 2
MAT_ROOF = 3
MAT_ACCENT = 4
MAT_FOLIAGE = 5


# ---------------------------------------------------------------------------
# Palette & colour helpers (sRGB; Blender BYTE_COLOR -> linear glTF COLOR_0)
# ---------------------------------------------------------------------------


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (((h >> 16) & 0xFF) / 255.0, ((h >> 8) & 0xFF) / 255.0, (h & 0xFF) / 255.0)


def srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def ao_col(v: float, cool: float = 0.0) -> tuple[float, float, float, float]:
    return (clamp01(v - cool * 0.04), clamp01(v - cool * 0.015), clamp01(v + cool * 0.03), 1.0)


def srgb_tint(h: int, scale: float = 1.0) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (clamp01(r * scale), clamp01(g * scale), clamp01(b * scale), 1.0)


# Matte accent & foliage vertex colours (strictly >= 0.18 sRGB luminance)
COL_SHUTTER_B = srgb_tint(0x547FA0, 0.88)
COL_SHUTTER_T = srgb_tint(0x547FA0, 1.05)
COL_GLASS_B = srgb_tint(0xF4D484, 0.86)
COL_GLASS_T = srgb_tint(0xF4D484, 1.02)
COL_IRON_B = srgb_tint(0x28354A, 0.96)
COL_IRON_T = srgb_tint(0x32425C, 1.04)
COL_VINE_DARK = srgb_tint(0x3E786B, 0.88)
COL_VINE_MID = srgb_tint(0x498467, 0.98)
COL_VINE_SUN = srgb_tint(0x5A8F63, 1.06)


# ---------------------------------------------------------------------------
# Periodic noise & 512x512 seamless matte painterly textures (`winery_*.png`)
# ---------------------------------------------------------------------------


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
    return val / norm


def _paint_png(filename: str, size: int, pixel_fn) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    img = bpy.data.images.new(filename, size, size, alpha=False)
    buf = [0.0] * (size * size * 4)
    min_lum, max_lum, sum_lum = 1.0, 0.0, 0.0
    for y in range(size):
        v = y / size
        for x in range(size):
            u = x / size
            r, g, b = (clamp01(c) for c in pixel_fn(u, v))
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
    """Generate four 512x512 seamless matte painterly textures (`winery_*.png`)."""

    # 1) winery_stone.png — Dressed alpine granite ashlar (#7A838E - #98A2AD)
    base_stone = hex_srgb(0x88919B)
    row_cuts = (
        (0.00, 0.26, 0.53, 0.78, 1.00),
        (0.00, 0.19, 0.47, 0.72, 1.00),
        (0.00, 0.30, 0.58, 0.84, 1.00),
        (0.00, 0.16, 0.44, 0.75, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        vv = (v + (_fbm(u, v, 4, 4, 2, 2.7) - 0.5) * 0.015) % 1.0
        uu = (u + (_fbm(u, v, 4, 4, 2, 7.1) - 0.5) * 0.012) % 1.0
        row = int(vv * rows) % rows
        v_loc = (vv * rows) % 1.0
        cuts = row_cuts[row]
        col, u0, u1 = 0, 0.0, 1.0
        for ci in range(len(cuts) - 1):
            if cuts[ci] <= uu < cuts[ci + 1]:
                col, u0, u1 = ci, cuts[ci], cuts[ci + 1]
                break
        tone = 0.88 + 0.22 * _hash2(col, row, 2.1)
        cool = (_hash2(col + 13, row + 7, 3.7) - 0.5) * 0.04
        warm = (_hash2(col + 29, row + 11, 5.9) - 0.5) * 0.03
        grain = 0.92 + 0.11 * _fbm(u, v, 5, 5, 3, 5.2) + 0.04 * (_fbm(u, v, 10, 10, 2, 12.7) - 0.5)
        bevel = 1.0 + 0.065 * clamp01((v_loc - 0.82) / 0.13) - 0.065 * clamp01((0.15 - v_loc) / 0.11)
        edge_v = min(v_loc, 1.0 - v_loc)
        edge_u = min(uu - u0, u1 - uu) * rows
        m_fac = min(clamp01(edge_v / 0.052), clamp01(edge_u / 0.052))
        m = m_fac * m_fac * (3.0 - 2.0 * m_fac)
        sr = (base_stone[0] + warm - cool * 0.4) * tone * grain * bevel
        sg = (base_stone[1] + warm * 0.35) * tone * grain * bevel
        sb = (base_stone[2] + cool - warm * 0.25) * tone * grain * bevel
        return (0.36 + (sr - 0.36) * m, 0.39 + (sg - 0.39) * m, 0.44 + (sb - 0.44) * m)

    # 2) winery_plaster.png — Warm sunlit ochre stucco (#DFB37A - #D49E62)
    base_ochre = hex_srgb(0xDBAA6F)

    def plaster_px(u: float, v: float) -> tuple[float, float, float]:
        n_macro = _fbm(u, v, 4, 4, 3, 31.3)
        n_trowel = _fbm(u, v, 9, 5, 3, 47.1)
        n_fine = _fbm(u, v, 18, 18, 2, 63.9)
        tone = 0.945 + 0.085 * (n_macro - 0.5) + 0.055 * (n_trowel - 0.5) + 0.024 * (n_fine - 0.5)
        warm = (n_macro - 0.5) * 0.042
        r = base_ochre[0] * tone + warm
        g = base_ochre[1] * tone + warm * 0.42
        b = base_ochre[2] * tone - warm * 0.32
        return (min(0.89, r), min(0.76, g), min(0.56, b))

    # 3) winery_timber.png — Warm alpine oak / chestnut timber (#7C5334 - #9E6D44)
    base_oak = hex_srgb(0x94633B)

    def timber_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 4
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 5, 4.3)
        h2 = _hash2(plank + 17, 9, 8.7)
        tone = 0.89 + 0.19 * h1
        warm = (h2 - 0.5) * 0.036
        u_warp = (u + (_fbm(u, v, 4, 2, 2, 16.1) - 0.5) * 0.04) % 1.0
        grain = 0.89 + 0.16 * _fbm(u_warp, v, 10, 2, 3, 20.3) + 0.05 * (_fbm(u_warp, v, 24, 4, 2, 28.9) - 0.5)
        seam = 0.78 + 0.22 * clamp01(min(u_loc, 1.0 - u_loc) / 0.05)
        weather = 0.95 + 0.05 * math.sin(v * 2.0 * math.pi + h1 * 4.5)
        sc = tone * grain * seam * weather
        return ((base_oak[0] + warm) * sc, (base_oak[1] + warm * 0.45) * sc, (base_oak[2] - warm * 0.30) * sc)

    # 4) winery_roof.png — Warm terracotta clay barrel roof tiles (#B0573E - #C66C4F)
    base_terra = hex_srgb(0xBC6348)

    def roof_px(u: float, v: float) -> tuple[float, float, float]:
        cols, rows = 8, 6
        row = int(v * rows) % rows
        v_loc = (v * rows) % 1.0
        col = int(u * cols) % cols
        u_loc = (u * cols) % 1.0

        h_tone = _hash2(col, row, 11.3)
        h_hue = _hash2(col + 19, row + 13, 17.9)
        tone = 0.87 + 0.25 * h_tone
        warm = (h_hue - 0.5) * 0.065

        # Curved Mediterranean terracotta barrel tile shading across U
        arch = math.sin(u_loc * math.pi)
        barrel_shade = 0.78 + 0.28 * (arch ** 0.75)

        # Horizontal course overlap shadow at tile butt (v_loc near 0) & sunlit lip
        if v_loc < 0.10:
            course = 0.66 + 0.28 * (v_loc / 0.10)
        elif v_loc < 0.20:
            course = 1.09 - 0.07 * ((v_loc - 0.10) / 0.10)
        else:
            course = 1.02 - 0.10 * ((v_loc - 0.20) / 0.80)

        clay = 0.93 + 0.10 * _fbm(u, v, 6, 6, 3, 71.2) + 0.04 * (_fbm(u, v, 16, 12, 2, 83.4) - 0.5)
        sc = tone * barrel_shade * course * clay
        r = (base_terra[0] + warm * 0.75) * sc
        g = (base_terra[1] + warm * 0.50) * sc
        b = (base_terra[2] - warm * 0.25) * sc

        lum = srgb_lum((r, g, b))
        if lum < 0.20:
            boost = 0.20 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (r, g, b)

    return {
        "stone": _paint_png("winery_stone.png", 512, stone_px),
        "plaster": _paint_png("winery_plaster.png", 512, plaster_px),
        "timber": _paint_png("winery_timber.png", 512, timber_px),
        "roof": _paint_png("winery_roof.png", 512, roof_px),
    }


# ---------------------------------------------------------------------------
# Geometry helpers (outward CCW directly, world-aligned UVs, linear COLOR_0)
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


def _plaster_uv(p: Vector, n: Vector) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x / 2.8, p.y / 2.8)
    if ay >= ax:
        return (p.x / 2.8, p.z / 2.8)
    return (p.y / 2.8, p.z / 2.8)


def _timber_uv(p: Vector, n: Vector, grain_axis: str = "z") -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if grain_axis == "z":
        across, along = (p.x if ay >= ax else p.y), p.z
    elif grain_axis == "x":
        across, along = (p.z if ay >= az else p.y), p.x
    else:
        across, along = (p.z if ax >= az else p.x), p.y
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
    bm, uv, col,
    x0: float, x1: float, y0: float, y1: float, z0: float, z1: float,
    material: int,
    col_bot=(0.90, 0.90, 0.91, 1.0),
    col_top=(1.0, 1.0, 1.0, 1.0),
    grain_axis: str = "auto",
    skip_faces: tuple[str, ...] = (),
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


def add_frustum(
    bm, uv, col,
    cx: float, cy: float, z0: float, z1: float,
    hx0: float, hy0: float, hx1: float, hy1: float,
    material: int, col_bot, col_top,
    cap_bottom: bool = False, cap_top: bool = False, grain_axis: str = "z",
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
        add_face(bm, uv, col, quad, n_real, material, [col_bot, col_bot, col_top, col_top], grain_axis)
    if cap_top:
        add_face(bm, uv, col, (t[0], t[1], t[2], t[3]), Vector((0, 0, 1)), material, [col_top] * 4, grain_axis)
    if cap_bottom:
        add_face(bm, uv, col, (b[0], b[3], b[2], b[1]), Vector((0, 0, -1)), material, [col_bot] * 4, grain_axis)


def add_oriented_beam(
    bm, uv, col, p0: Vector, p1: Vector,
    w_perp: float, w_thick: float, plane: str,
    material: int, col0, col1,
) -> None:
    axis = p1 - p0
    if axis.length < 1e-5:
        return
    d = axis.normalized()
    if plane == "xz":
        perp = Vector((-d.z, 0.0, d.x)).normalized() * (w_perp * 0.5)
        thick = Vector((0.0, w_thick * 0.5, 0.0))
    else:
        perp = Vector((0.0, -d.z, d.y)).normalized() * (w_perp * 0.5)
        thick = Vector((w_thick * 0.5, 0.0, 0.0))
    b = [p0 - perp - thick, p0 + perp - thick, p0 + perp + thick, p0 - perp + thick]
    t = [p1 - perp - thick, p1 + perp - thick, p1 + perp + thick, p1 - perp + thick]
    centre = (p0 + p1) * 0.5
    for i in range(4):
        j = (i + 1) % 4
        quad = (b[i], b[j], t[j], t[i])
        out = ((b[i] + b[j] + t[j] + t[i]) * 0.25) - centre
        out -= d * out.dot(d)
        uvs = [((pt - p0).dot(perp.normalized()) / 0.85, (pt - p0).dot(d) / 1.50) for pt in quad]
        add_face(bm, uv, col, quad, out, material, [col0, col0, col1, col1], explicit_uvs=uvs)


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


# ---------------------------------------------------------------------------
# Architectural Assemblies (Windows, Arched Cellar Portal, Barrels, Vines,
# Hipped Terracotta Roof, Chimney)
# ---------------------------------------------------------------------------


def add_window(
    bm, uv, col, wall_axis: str, outer_coord: float, sign: float,
    u0: float, u1: float, z0: float, z1: float,
    shutters: bool = True, embed: float = 0.02,
) -> None:
    """Recessed framed winery window with sunlit glass, oak casing, 2x2 muntins,
    and optional slate-blue (#547FA0) wooden shutters."""
    w, h, fw = u1 - u0, z1 - z0, 0.085
    c_oak_b, c_oak_t = ao_col(0.84, 0.05), ao_col(0.98, 0.0)

    g_out = outer_coord + sign * 0.025
    if wall_axis == "y":
        gpts = [
            Vector((u0 + fw * 0.5, g_out, z0 + fw * 0.5)), Vector((u1 - fw * 0.5, g_out, z0 + fw * 0.5)),
            Vector((u1 - fw * 0.5, g_out, z1 - fw * 0.5)), Vector((u0 + fw * 0.5, g_out, z1 - fw * 0.5)),
        ]
        gn = (0.0, sign, 0.0)
    else:
        gpts = [
            Vector((g_out, u0 + fw * 0.5, z0 + fw * 0.5)), Vector((g_out, u1 - fw * 0.5, z0 + fw * 0.5)),
            Vector((g_out, u1 - fw * 0.5, z1 - fw * 0.5)), Vector((g_out, u0 + fw * 0.5, z1 - fw * 0.5)),
        ]
        gn = (sign, 0.0, 0.0)
    add_face(bm, uv, col, gpts, gn, MAT_ACCENT, [COL_GLASS_B, COL_GLASS_B, COL_GLASS_T, COL_GLASS_T])

    # Outer oak casing (jambs, projecting lintel, projecting sill)
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0, u0 + fw, embed, 0.13, z0, z1, MAT_TIMBER, c_oak_b, c_oak_t, "z", ("-z", "+z"))
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u1 - fw, u1, embed, 0.13, z0, z1, MAT_TIMBER, c_oak_b, c_oak_t, "z", ("-z", "+z"))
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 - 0.08, u1 + 0.08, embed, 0.15, z1 - 0.02, z1 + 0.12, MAT_TIMBER, c_oak_b, c_oak_t, "x")
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 - 0.07, u1 + 0.07, embed, 0.17, z0 - 0.09, z0 + 0.03, MAT_TIMBER, c_oak_b, c_oak_t, "x")

    # 2x2 cross muntins
    um, zm, mw = 0.5 * (u0 + u1), 0.5 * (z0 + z1), 0.044
    u_skips = ("-x", "+x") if wall_axis == "y" else ("-y", "+y")
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, um - mw * 0.5, um + mw * 0.5, -0.02, 0.068, z0 + 0.02, z1 - 0.02, MAT_TIMBER, c_oak_b, c_oak_t, "z", ("-z", "+z"))
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 + fw * 0.8, u1 - fw * 0.8, -0.02, 0.068, zm - mw * 0.5, zm + mw * 0.5, MAT_TIMBER, c_oak_b, c_oak_t, "x", u_skips)

    if shutters:
        sh_w = min(0.46, w * 0.44)
        for su0, su1 in ((u0 - 0.025 - sh_w, u0 - 0.025), (u1 + 0.025, u1 + 0.025 + sh_w)):
            _wall_box(bm, uv, col, wall_axis, outer_coord, sign, su0, su1, embed, 0.065, z0 + 0.02, z1 - 0.02, MAT_ACCENT, COL_SHUTTER_B, COL_SHUTTER_T, "z")


def add_cellar_arch_portal(
    bm, uv, col, cx: float, y_wall: float,
    z_floor: float = 0.16, z_spring: float = 1.62,
    r_in: float = 0.88, r_out: float = 1.22,
) -> None:
    """Recessed semicircular granite voussoir cellar arch on the front (-Y)
    granite wall with heavy forged-iron-banded oak double doors and buried
    stone threshold slab."""
    c_st_root = ao_col(0.74, 0.12)
    c_st_b = ao_col(0.86, 0.07)
    c_st_t = ao_col(0.98, 0.01)
    c_oak_b = ao_col(0.76, 0.06)
    c_oak_t = ao_col(0.92, 0.02)

    y_door = y_wall - 0.04       # recessed 26 cm behind stone arch face!
    y_arch = y_wall - 0.30       # bold projecting stone surround face
    y_embed = y_wall + 0.14      # embedded deeply into battered cellar masonry

    # Grounded stone entry threshold slab (buried down to FOOT_Z0 = -1.20 m)
    add_box(bm, uv, col, cx - r_out - 0.24, cx + r_out + 0.24, y_arch - 0.56, y_embed, FOOT_Z0, z_floor, MAT_STONE, c_st_root, c_st_t, skip_faces=("+y",))

    # Left & right dressed stone jamb pilasters + beveled impost blocks
    for sx in (-1.0, 1.0):
        jx0 = cx + sx * r_in if sx > 0 else cx - r_out
        jx1 = cx + sx * r_out if sx > 0 else cx - r_in
        add_box(bm, uv, col, jx0, jx1, y_arch, y_embed, z_floor, z_spring - 0.10, MAT_STONE, c_st_b, c_st_t, skip_faces=("+y", "-z"))
        add_box(bm, uv, col, jx0 - 0.04, jx1 + 0.04, y_arch - 0.04, y_embed, z_spring - 0.10, z_spring + 0.02, MAT_STONE, c_st_b, c_st_t, skip_faces=("+y",))

    # 7-voussoir semicircular granite arch with proud central keystone
    n_seg = 7
    for i in range(n_seg):
        a0 = math.pi * (i / n_seg)
        a1 = math.pi * ((i + 1) / n_seg)
        is_key = (i == n_seg // 2)
        ro = r_out + (0.09 if is_key else 0.0)
        yf = y_arch - (0.05 if is_key else 0.0)
        c_v = ao_col(1.00, 0.0) if is_key else (ao_col(0.95, 0.02) if i % 2 == 0 else ao_col(0.89, 0.05))

        p_in0 = Vector((cx - r_in * math.cos(a0), yf, z_spring + r_in * math.sin(a0)))
        p_in1 = Vector((cx - r_in * math.cos(a1), yf, z_spring + r_in * math.sin(a1)))
        p_out0 = Vector((cx - ro * math.cos(a0), yf, z_spring + ro * math.sin(a0)))
        p_out1 = Vector((cx - ro * math.cos(a1), yf, z_spring + ro * math.sin(a1)))
        b_in0 = Vector((p_in0.x, y_embed, p_in0.z))
        b_in1 = Vector((p_in1.x, y_embed, p_in1.z))
        b_out0 = Vector((p_out0.x, y_embed, p_out0.z))
        b_out1 = Vector((p_out1.x, y_embed, p_out1.z))

        mid_a = 0.5 * (a0 + a1)
        out_rad = Vector((-math.cos(mid_a), 0.0, math.sin(mid_a)))
        # Front face, intrados barrel soffit (facing center), extrados outer rim
        add_face(bm, uv, col, (p_in0, p_out0, p_out1, p_in1), (0.0, -1.0, 0.0), MAT_STONE, [c_v] * 4)
        add_face(bm, uv, col, (p_in0, p_in1, b_in1, b_in0), -out_rad, MAT_STONE, [ao_col(0.76, 0.08)] * 4)
        add_face(bm, uv, col, (p_out0, b_out0, b_out1, p_out1), out_rad, MAT_STONE, [c_v] * 4)
        if is_key:
            # Crisp raised keystone side cheeks
            t0 = Vector((math.sin(a0), 0.0, math.cos(a0)))
            t1 = Vector((-math.sin(a1), 0.0, -math.cos(a1)))
            add_face(bm, uv, col, (p_in0, b_in0, b_out0, p_out0), -t0, MAT_STONE, [c_st_b, c_st_b, c_v, c_v])
            add_face(bm, uv, col, (p_in1, p_out1, b_out1, b_in1), t1, MAT_STONE, [c_st_b, c_v, c_v, c_st_b])

    # Recessed arched oak double doors (rectangular lower + arched fan upper)
    add_face(
        bm, uv, col,
        (
            Vector((cx - r_in - 0.02, y_door, z_floor)), Vector((cx + r_in + 0.02, y_door, z_floor)),
            Vector((cx + r_in + 0.02, y_door, z_spring + 0.02)), Vector((cx - r_in - 0.02, y_door, z_spring + 0.02)),
        ),
        (0.0, -1.0, 0.0), MAT_TIMBER, [c_oak_b, c_oak_b, c_oak_t, c_oak_t], "z",
    )
    arc_top = [
        Vector((cx - (r_in + 0.02) * math.cos(math.pi * i / n_seg), y_door, z_spring + (r_in + 0.02) * math.sin(math.pi * i / n_seg)))
        for i in range(n_seg + 1)
    ]
    hub = Vector((cx, y_door, z_spring))
    for i in range(n_seg):
        add_face(bm, uv, col, (hub, arc_top[i], arc_top[i + 1]), (0.0, -1.0, 0.0), MAT_TIMBER, [c_oak_t, c_oak_b, c_oak_b], "z")

    # Heavy center oak meeting stile between double doors
    add_box(bm, uv, col, cx - 0.045, cx + 0.045, y_door - 0.055, y_door + 0.01, z_floor, z_spring + r_in - 0.02, MAT_TIMBER, c_oak_b, c_oak_t, "z", ("+y", "-z", "+z"))

    # 4 heavy horizontal forged-iron door strap hinges + twin iron ring pulls (#28354A)
    for bz in (z_floor + 0.34, z_spring - 0.24):
        for sx0, sx1 in ((cx - r_in + 0.02, cx - 0.10), (cx + 0.10, cx + r_in - 0.02)):
            add_box(bm, uv, col, sx0, sx1, y_door - 0.045, y_door + 0.01, bz, bz + 0.095, MAT_ACCENT, COL_IRON_B, COL_IRON_T, "x", ("+y",))
    for hx in (cx - 0.16, cx + 0.16):
        add_box(bm, uv, col, hx - 0.045, hx + 0.045, y_door - 0.08, y_door + 0.01, z_floor + 0.86, z_floor + 1.06, MAT_ACCENT, COL_IRON_B, COL_IRON_T, "z", ("+y",))


def add_wine_barrel(
    bm, uv, col, cx: float, cy: float, cz: float,
    length: float = 1.04, r_end: float = 0.34, r_mid: float = 0.42, n_sides: int = 8,
) -> None:
    """Chunky 8-sided bilged horizontal oak wine barrel (axis along Y, heads
    facing front -Y and rear +Y) with two raised forged-iron hoops (#28354A)."""
    c_oak_b = ao_col(0.78, 0.06)
    c_oak_t = ao_col(0.98, 0.0)
    hl = length * 0.5
    # 5 clean longitudinal bands: wood | iron hoop 1 | bilged wood belly | iron hoop 2 | wood
    profile = [
        (-hl, r_end),
        (-hl * 0.72, r_end + (r_mid - r_end) * 0.56),
        (-hl * 0.44, r_end + (r_mid - r_end) * 0.94),
        (hl * 0.44, r_end + (r_mid - r_end) * 0.94),
        (hl * 0.72, r_end + (r_mid - r_end) * 0.56),
        (hl, r_end),
    ]
    band_mats = (MAT_TIMBER, MAT_ACCENT, MAT_TIMBER, MAT_ACCENT, MAT_TIMBER)

    def ring_pts(y_off: float, rad: float) -> list[Vector]:
        return [
            Vector((cx + rad * math.cos(2.0 * math.pi * (i + 0.5) / n_sides), cy + y_off, cz + rad * math.sin(2.0 * math.pi * (i + 0.5) / n_sides)))
            for i in range(n_sides)
        ]

    pts_list = [ring_pts(yo, rad) for yo, rad in profile]

    for bi, mat in enumerate(band_mats):
        if mat == MAT_ACCENT:
            r0_pts = ring_pts(profile[bi][0], profile[bi][1] + 0.020)
            r1_pts = ring_pts(profile[bi + 1][0], profile[bi + 1][1] + 0.020)
        else:
            r0_pts, r1_pts = pts_list[bi], pts_list[bi + 1]
        for i in range(n_sides):
            j = (i + 1) % n_sides
            quad = (r0_pts[i], r0_pts[j], r1_pts[j], r1_pts[i])
            mid = (r0_pts[i] + r0_pts[j] + r1_pts[j] + r1_pts[i]) * 0.25
            out_n = Vector((mid.x - cx, 0.0, mid.z - cz))
            cols = [(COL_IRON_T if p.z >= cz else COL_IRON_B) if mat == MAT_ACCENT else (c_oak_t if p.z >= cz else c_oak_b) for p in quad]
            add_face(bm, uv, col, quad, out_n, mat, cols, grain_axis="y")

    # Recessed front (-Y) and rear (+Y) octagonal barrel heads
    f_pts = ring_pts(-hl, r_end)
    b_pts = ring_pts(hl, r_end)
    add_face(bm, uv, col, f_pts, (0.0, -1.0, 0.0), MAT_TIMBER, [ao_col(0.84, 0.05) if p.z < cz else ao_col(0.96, 0.01) for p in f_pts], grain_axis="z")
    add_face(bm, uv, col, list(reversed(b_pts)), (0.0, 1.0, 0.0), MAT_TIMBER, [ao_col(0.84, 0.05) if p.z < cz else ao_col(0.96, 0.01) for p in reversed(b_pts)], grain_axis="z")


def add_vine_cluster(
    bm, uv, col, cx: float, cy: float, cz: float,
    rx: float, ry: float, rz: float, yaw_deg: float = 0.0, seed: float = 1.0,
) -> None:
    """Organic flat-crowned faceted alpine vine foliage cushion (14 tris, closed
    irregular 5-sided beveled dome) shaded from #3E786B underside to #5A8F63 crown."""
    yaw = math.radians(yaw_deg)
    ca, sa = math.cos(yaw), math.sin(yaw)

    def xform(x: float, y: float, z: float) -> Vector:
        return Vector((cx + x * ca - y * sa, cy + x * sa + y * ca, cz + z))

    n = 4
    eq, crown = [], []
    for i in range(n):
        a = 2.0 * math.pi * i / n + (_hash2(i, 3, seed) - 0.5) * 0.34
        rr = 0.86 + 0.26 * _hash2(i, 7, seed)
        dz_e = (_hash2(i, 11, seed) - 0.5) * 0.26 * rz
        eq.append(xform(rx * rr * math.cos(a), ry * rr * math.sin(a), dz_e))
        cr = 0.44 + 0.16 * _hash2(i, 19, seed)
        dz_c = rz * (0.76 + 0.24 * _hash2(i, 23, seed))
        crown.append(xform(rx * cr * math.cos(a + 0.20), ry * cr * math.sin(a + 0.20), dz_c))
    bot = xform(0.0, 0.0, -rz * 0.64)
    centre = Vector((cx, cy, cz))

    # Flat organic top crown polygon (2 tris) + 4 sloped shoulder quads + 4 underside tris = 14 tris
    c_top = COL_VINE_SUN if _hash2(1, 2, seed) > 0.45 else COL_VINE_MID
    add_face(bm, uv, col, crown, (0.0, 0.0, 1.0), MAT_FOLIAGE, [c_top] * n)
    for i in range(n):
        j = (i + 1) % n
        quad = (eq[i], eq[j], crown[j], crown[i])
        nu = ((eq[i] + eq[j] + crown[j] + crown[i]) * 0.25) - centre
        add_face(bm, uv, col, quad, nu, MAT_FOLIAGE, [COL_VINE_MID, COL_VINE_MID, c_top, c_top])
        tri_d = (eq[j], eq[i], bot)
        nd = ((eq[i] + eq[j] + bot) / 3.0) - centre
        add_face(bm, uv, col, tri_d, nd, MAT_FOLIAGE, [COL_VINE_DARK, COL_VINE_DARK, COL_VINE_DARK])


def add_hipped_terracotta_roof(
    bm, uv, col,
    ex0: float, ex1: float, ey0: float, ey1: float,
    rx0: float, rx1: float,
    z_eave_top: float, z_ridge_top: float, slab_dz: float = 0.24,
) -> None:
    """Warm terracotta hipped roof with deep overhanging eaves, timber underside
    soffits, eave fascia boards, terracotta ridge cap, and exposed oak rafter tails."""
    rcy = 0.5 * (ey0 + ey1)
    hy = 0.5 * (ey1 - ey0)
    hx_hip = ex1 - rx1
    dz_rise = z_ridge_top - z_eave_top
    slope_y = dz_rise / hy
    slope_x = dz_rise / max(hx_hip, 1e-4)
    cos_y = 1.0 / math.sqrt(1.0 + slope_y * slope_y)
    cos_x = 1.0 / math.sqrt(1.0 + slope_x * slope_x)
    tile_s = 1.75

    def uv_y_slope(p: Vector) -> tuple[float, float]:
        return (p.x / tile_s, (hy - abs(p.y - rcy)) / (cos_y * tile_s))

    def uv_x_slope(p: Vector) -> tuple[float, float]:
        dist = (p.x - ex0) if p.x < rx0 else (ex1 - p.x)
        return (p.y / tile_s, dist / (cos_x * tile_s))

    c_re, c_rp = ao_col(0.92, 0.05), ao_col(1.00, 0.0)
    c_sof_in, c_sof_out = ao_col(0.76, 0.08), ao_col(0.88, 0.04)
    c_oak_b, c_oak_t = ao_col(0.84, 0.05), ao_col(0.98, 0.0)

    # Outer terracotta eave & ridge corners
    t00, t10 = Vector((ex0, ey0, z_eave_top)), Vector((ex1, ey0, z_eave_top))
    t11, t01 = Vector((ex1, ey1, z_eave_top)), Vector((ex0, ey1, z_eave_top))
    tr0, tr1 = Vector((rx0, rcy, z_ridge_top)), Vector((rx1, rcy, z_ridge_top))

    # 4 outer terracotta slopes (front -Y, back +Y, left -X, right +X)
    for pts, n, ufn in (
        ([t00, t10, tr1, tr0], (0.0, -slope_y, 1.0), uv_y_slope),
        ([t11, t01, tr0, tr1], (0.0, slope_y, 1.0), uv_y_slope),
        ([t01, t00, tr0], (-slope_x, 0.0, 1.0), uv_x_slope),
        ([t10, t11, tr1], (slope_x, 0.0, 1.0), uv_x_slope),
    ):
        cols = [c_re if p.z < z_ridge_top - 0.1 else c_rp for p in pts]
        add_face(bm, uv, col, pts, n, MAT_ROOF, cols, explicit_uvs=[ufn(p) for p in pts])

    # Underside timber soffits (parallel offset down by slab_dz)
    zb_e, zb_r = z_eave_top - slab_dz, z_ridge_top - slab_dz
    b00, b10 = Vector((ex0, ey0, zb_e)), Vector((ex1, ey0, zb_e))
    b11, b01 = Vector((ex1, ey1, zb_e)), Vector((ex0, ey1, zb_e))
    br0, br1 = Vector((rx0, rcy, zb_r)), Vector((rx1, rcy, zb_r))
    for pts, n, ga in (
        ([br0, br1, b10, b00], (0.0, slope_y, -1.0), "x"),
        ([br1, br0, b01, b11], (0.0, -slope_y, -1.0), "x"),
        ([br0, b00, b01], (slope_x, 0.0, -1.0), "y"),
        ([br1, b11, b10], (-slope_x, 0.0, -1.0), "y"),
    ):
        cols = [c_sof_in if p.z > zb_e + 0.1 else c_sof_out for p in pts]
        add_face(bm, uv, col, pts, n, MAT_TIMBER, cols, grain_axis=ga)

    # 4 eave fascia boards closing roof slab thickness cleanly
    add_box(bm, uv, col, ex0 - 0.04, ex1 + 0.04, ey0 - 0.04, ey0 + 0.04, zb_e - 0.03, z_eave_top + 0.01, MAT_TIMBER, c_oak_b, c_oak_t, "x")
    add_box(bm, uv, col, ex0 - 0.04, ex1 + 0.04, ey1 - 0.04, ey1 + 0.04, zb_e - 0.03, z_eave_top + 0.01, MAT_TIMBER, c_oak_b, c_oak_t, "x")
    add_box(bm, uv, col, ex0 - 0.04, ex0 + 0.04, ey0 + 0.04, ey1 - 0.04, zb_e - 0.03, z_eave_top + 0.01, MAT_TIMBER, c_oak_b, c_oak_t, "y", ("-y", "+y"))
    add_box(bm, uv, col, ex1 - 0.04, ex1 + 0.04, ey0 + 0.04, ey1 - 0.04, zb_e - 0.03, z_eave_top + 0.01, MAT_TIMBER, c_oak_b, c_oak_t, "y", ("-y", "+y"))

    # Peaked terracotta ridge cap along central ridge
    cap_hw, cap_top = 0.17, z_ridge_top + 0.11
    cap_sz = z_ridge_top - slope_y * cap_hw - 0.01
    add_face(bm, uv, col, ((rx0, rcy - cap_hw, cap_sz), (rx1, rcy - cap_hw, cap_sz), (rx1, rcy, cap_top), (rx0, rcy, cap_top)), (0.0, -1.0, 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp])
    add_face(bm, uv, col, ((rx1, rcy + cap_hw, cap_sz), (rx0, rcy + cap_hw, cap_sz), (rx0, rcy, cap_top), (rx1, rcy, cap_top)), (0.0, 1.0, 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp])
    for rx_e, nx_e in ((rx0, -1.0), (rx1, 1.0)):
        add_face(bm, uv, col, ((rx_e, rcy - cap_hw, cap_sz), (rx_e, rcy + cap_hw, cap_sz), (rx_e, rcy, cap_top)), (nx_e, 0.0, 0.0), MAT_ROOF, [c_re, c_re, c_rp])

    # Chunky exposed oak eave rafter tails along front (-Y) and back (+Y) eaves
    for rx_t in (-4.20, -2.15, -0.05, 2.00):
        add_box(bm, uv, col, rx_t - 0.075, rx_t + 0.075, ey0 + 0.08, ey0 + 0.88, zb_e - 0.11, zb_e + 0.06, MAT_TIMBER, c_oak_b, c_oak_t, "y", ("+y", "+z"))
        add_box(bm, uv, col, rx_t - 0.075, rx_t + 0.075, ey1 - 0.88, ey1 - 0.08, zb_e - 0.11, zb_e + 0.06, MAT_TIMBER, c_oak_b, c_oak_t, "y", ("-y", "+z"))


def add_chimney(bm, uv, col, cx: float, cy: float, z_base: float, z_top: float, shaft_w: float = 0.82) -> None:
    c_st_b, c_st_m, c_st_t = ao_col(0.84, 0.07), ao_col(0.94, 0.03), ao_col(1.00, 0.0)
    hs, hc = shaft_w * 0.5, shaft_w * 0.5 + 0.08
    z_cap = z_top - 0.20
    add_box(bm, uv, col, cx - hs, cx + hs, cy - hs, cy + hs, z_base, z_cap, MAT_STONE, c_st_b, c_st_t, skip_faces=("-z", "+z"))
    add_box(bm, uv, col, cx - hc, cx + hc, cy - hc, cy + hc, z_cap, z_top, MAT_STONE, c_st_m, c_st_t)
    hf = hs * 0.62
    add_box(bm, uv, col, cx - hf, cx + hf, cy - hf, cy + hf, z_top - 0.01, z_top + 0.04, MAT_ACCENT, COL_IRON_B, COL_IRON_T, skip_faces=("-z",))


# ---------------------------------------------------------------------------
# Main Winery Assembly (`pp_winery`)
# ---------------------------------------------------------------------------


def build_winery(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    mesh = bpy.data.meshes.new("pp_winery")
    obj = bpy.data.objects.new("pp_winery", mesh)
    bpy.context.collection.objects.link(obj)
    for m in ("Stone", "Plaster", "Timber", "Roof", "Accent", "VineFoliage"):
        obj.data.materials.append(mats[m])

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Core cantina wall extents (7.00 m wide x 5.40 m deep, offset -X so total
    # footprint with attached +X oak tasting pergola centers neatly on (0, 0)!)
    x0, x1 = -4.60, 2.40
    y0, y1 = -2.00, 3.40
    cx_m, cy_m = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    hx, hy = 0.5 * (x1 - x0), 0.5 * (y1 - y0)

    z_stone_top = 2.75
    z_cap_top = 2.90
    z_eave_wall = 5.42

    c_st_root = ao_col(0.72, 0.14)
    c_st_gnd = ao_col(0.88, 0.07)
    c_st_top = ao_col(0.98, 0.02)
    c_pl_b = ao_col(0.94, 0.03)
    c_pl_eave = ao_col(0.82, 0.08)
    c_oak_b = ao_col(0.82, 0.06)
    c_oak_m = ao_col(0.92, 0.03)
    c_oak_t = ao_col(0.99, 0.0)

    # 1) Buried battered granite cellar foundation (-1.20..0.00 m) + dressed
    #    granite cellar story (0..2.75 m) + beveled stone water-table cap
    add_frustum(bm, uv, col, cx_m, cy_m, FOOT_Z0, 0.00, hx + 0.28, hy + 0.28, hx + 0.11, hy + 0.11, MAT_STONE, c_st_root, c_st_gnd, cap_bottom=True)
    add_frustum(bm, uv, col, cx_m, cy_m, 0.00, z_stone_top, hx + 0.11, hy + 0.11, hx + 0.05, hy + 0.05, MAT_STONE, c_st_gnd, c_st_top)
    add_frustum(bm, uv, col, cx_m, cy_m, z_stone_top, z_stone_top + 0.06, hx + 0.12, hy + 0.12, hx + 0.12, hy + 0.12, MAT_STONE, c_st_gnd, c_st_top)
    add_frustum(bm, uv, col, cx_m, cy_m, z_stone_top + 0.06, z_cap_top, hx + 0.12, hy + 0.12, hx + 0.02, hy + 0.02, MAT_STONE, c_st_top, c_st_top, cap_top=True)

    # 2) Warm sunlit ochre stucco upper floor (2.90..5.42 m) + granite corner quoins
    add_box(bm, uv, col, x0, x1, y0, y1, z_cap_top, z_eave_wall, MAT_PLASTER, c_pl_b, c_pl_eave, skip_faces=("-z", "+z"))
    for qi, qz0 in enumerate((3.04, 3.84, 4.64)):
        qz1 = qz0 + 0.52
        qx_len = 0.58 if qi % 2 == 0 else 0.36
        qy_len = 0.36 if qi % 2 == 0 else 0.58
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                bx0 = (x0 - 0.06) if sx < 0 else (x1 - qx_len)
                bx1 = (x0 + qx_len) if sx < 0 else (x1 + 0.06)
                by0 = (y0 - 0.06) if sy < 0 else (y1 - qy_len)
                by1 = (y0 + qy_len) if sy < 0 else (y1 + 0.06)
                skips = ("+x" if sx < 0 else "-x", "+y" if sy < 0 else "-y")
                add_box(bm, uv, col, bx0, bx1, by0, by1, qz0, qz1, MAT_STONE, ao_col(0.88, 0.05), c_st_top, skip_faces=skips)

    # 3) Recessed semicircular arched stone cellar portal + iron-banded oak double doors
    add_cellar_arch_portal(bm, uv, col, cx=-2.30, y_wall=y0 - 0.10, z_floor=0.16, z_spring=1.60, r_in=0.86, r_out=1.20)

    # 4) Grounded granite tasting terrace & barrel-rack plinth (buried to FOOT_Z0 = -1.20 m!)
    #    Right pergola terrace (X = +2.38..+5.30, Y = -3.70..+2.50) + front barrel apron
    add_frustum(bm, uv, col, 3.84, -0.60, FOOT_Z0, 0.16, 1.56, 3.22, 1.46, 3.10, MAT_STONE, c_st_root, c_st_top, cap_bottom=True, cap_top=True)
    add_frustum(bm, uv, col, 0.72, -2.75, FOOT_Z0, 0.16, 1.52, 0.92, 1.44, 0.84, MAT_STONE, c_st_root, c_st_top, cap_bottom=True, cap_top=True)

    # 5) Neat timber rack + 3 chunky faceted oak wine barrels beside the cellar arch
    #    (2 large horizontal barrels on lower cradle + 1 stacked neatly on top!)
    rack_x0, rack_x1 = -0.32, 1.76
    for ry in (-3.04, -2.44):
        add_box(bm, uv, col, rack_x0, rack_x1, ry - 0.075, ry + 0.075, 0.16, 0.34, MAT_TIMBER, c_oak_b, c_oak_m, "x", ("-z",))
    for rcx in (-0.12, 1.56):
        add_box(bm, uv, col, rcx - 0.07, rcx + 0.07, -3.16, -2.32, 0.16, 0.28, MAT_TIMBER, c_oak_b, c_oak_m, "y", ("-z",))
    for bx in (0.24, 1.20):
        add_wine_barrel(bm, uv, col, cx=bx, cy=-2.74, cz=0.73, length=1.06, r_end=0.35, r_mid=0.43)
    add_wine_barrel(bm, uv, col, cx=0.72, cy=-2.74, cz=1.415, length=1.02, r_end=0.33, r_mid=0.41)

    # 6) Attached oak timber tasting pergola (+X side & front-right terrace)
    #    3 outer posts (X = +5.02) + 1 front-inner post (X = +2.54) on stone pier bases
    p_z_pier = 0.64
    p_z_top = 3.12
    post_coords = ((5.02, -3.40), (5.02, -0.60), (5.02, 2.20), (2.54, -3.40))
    for px, py in post_coords:
        add_box(bm, uv, col, px - 0.21, px + 0.21, py - 0.21, py + 0.21, 0.16, p_z_pier, MAT_STONE, c_st_gnd, c_st_top, skip_faces=("-z",))
        add_box(bm, uv, col, px - 0.115, px + 0.115, py - 0.115, py + 0.115, p_z_pier, p_z_top, MAT_TIMBER, c_oak_b, c_oak_t, "z", ("-z", "+z"))

    # Outer main carry beam & inner wall-ledger beam
    add_box(bm, uv, col, 4.90, 5.14, -3.80, 2.60, p_z_top - 0.02, p_z_top + 0.22, MAT_TIMBER, c_oak_b, c_oak_t, "y")
    add_box(bm, uv, col, x1 - 0.02, x1 + 0.24, -3.72, 2.55, p_z_top - 0.02, p_z_top + 0.22, MAT_TIMBER, c_oak_b, c_oak_t, "y", ("-x",))
    # Chunky diagonal oak knee braces at front-outer & rear-outer pergola posts
    for py, sdir in ((-3.40, 1.0), (2.20, -1.0)):
        add_oriented_beam(bm, uv, col, Vector((5.02, py, p_z_top - 0.64)), Vector((5.02, py + sdir * 0.64, p_z_top)), 0.13, 0.13, "yz", MAT_TIMBER, c_oak_b, c_oak_m)
    add_oriented_beam(bm, uv, col, Vector((5.02, -3.40, p_z_top - 0.64)), Vector((4.38, -3.40, p_z_top)), 0.13, 0.13, "xz", MAT_TIMBER, c_oak_b, c_oak_m)

    # 5 overhead cross trellis rafters (overhanging out to X = +5.56 m!) + 2 longitudinal vine rails
    for ry in (-3.45, -2.02, -0.60, 0.82, 2.25):
        add_box(bm, uv, col, x1 - 0.04, 5.56, ry - 0.075, ry + 0.075, p_z_top + 0.20, p_z_top + 0.36, MAT_TIMBER, c_oak_b, c_oak_t, "x", ("-x",))
    for rx in (3.45, 4.95):
        add_box(bm, uv, col, rx - 0.055, rx + 0.055, -3.86, 2.66, p_z_top + 0.35, p_z_top + 0.44, MAT_TIMBER, c_oak_m, c_oak_t, "y", ("-z",))

    # Chunky organic faceted alpine vine foliage canopy draping over the pergola trellis!
    vine_specs = (
        (4.65, -3.12, 3.60, 1.18, 1.02, 0.34, 16.0, 1.3),
        (3.26, -2.96, 3.52, 1.05, 0.92, 0.28, -22.0, 2.7),
        (4.85, -1.25, 3.66, 1.12, 1.38, 0.38, 28.0, 4.1),
        (3.55, -0.55, 3.56, 1.22, 1.28, 0.32, -14.0, 5.9),
        (4.78, 0.85, 3.62, 1.10, 1.25, 0.36, 34.0, 7.3),
        (3.48, 1.75, 3.52, 1.08, 1.06, 0.30, -18.0, 9.1),
        # Connected cascading vine drapes hugging the front-right pergola beam & post
        (5.16, -3.40, 3.24, 0.48, 0.56, 0.36, 14.0, 11.4),
        (5.12, -3.42, 2.76, 0.36, 0.42, 0.40, -19.0, 13.7),
    )
    for vx, vy, vz, vrx, vry, vrz, vyaw, vseed in vine_specs:
        add_vine_cluster(bm, uv, col, vx, vy, vz, vrx, vry, vrz, vyaw, vseed)

    # 7) Recessed sunlit windows with slate-blue (#547FA0) shutters on all elevations
    #    Front (-Y) upper ochre facade: 3 rhythmic cantina windows (clear of corner quoins!)
    add_window(bm, uv, col, "y", y0, -1.0, -3.74, -2.78, 3.44, 4.62, shutters=True)
    add_window(bm, uv, col, "y", y0, -1.0, -1.58, -0.62, 3.44, 4.62, shutters=True)
    add_window(bm, uv, col, "y", y0, -1.0, 0.58, 1.54, 3.44, 4.62, shutters=True)
    #    Left (-X) elevation: 1 bold upper shuttered window
    add_window(bm, uv, col, "x", x0, -1.0, 0.06, 1.26, 3.44, 4.62, shutters=True)
    #    Right (+X) elevation (above & beneath the tasting pergola!)
    add_window(bm, uv, col, "x", x1, 1.0, 0.06, 1.26, 3.68, 4.74, shutters=True)
    add_window(bm, uv, col, "x", x1 + 0.08, 1.0, -0.95, 0.35, 1.02, 2.26, shutters=False, embed=0.12)
    #    Back (+Y) elevation: 1 broad upper shuttered window + 1 granite cellar window
    add_window(bm, uv, col, "y", y1, 1.0, -1.78, -0.42, 3.44, 4.64, shutters=True)
    add_window(bm, uv, col, "y", y1 + 0.08, 1.0, -1.62, -0.58, 1.38, 2.18, shutters=False, embed=0.12)

    # 8) Warm terracotta hipped roof with deep eaves + exposed oak rafter tails
    add_hipped_terracotta_roof(
        bm, uv, col,
        ex0=-5.40, ex1=3.20, ey0=-2.85, ey1=4.25,
        rx0=-3.10, rx1=0.90,
        z_eave_top=5.18, z_ridge_top=7.38, slab_dz=0.24,
    )

    # 9) Stout corbelled granite chimney rising cleanly to Z = 7.82 m
    add_chimney(bm, uv, col, cx=-3.05, cy=1.75, z_base=5.80, z_top=7.82, shaft_w=0.82)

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


def make_textured_material(name: str, image_path: str) -> bpy.types.Material:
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


def make_vcol_material(name: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Col"
    links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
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

    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "plaster" in raw:
            name = "winery_plaster.png"
        elif "timber" in raw:
            name = "winery_timber.png"
        elif "roof" in raw:
            name = "winery_roof.png"
        else:
            name = "winery_stone.png"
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

    mins, maxs = [math.inf] * 3, [-math.inf] * 3
    max_r, total_tris = 0.0, 0
    surfaces = []
    c0_min, c0_max, has_c1 = 1.0, 0.0, False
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
        surfaces.append(dict(
            material=mat_name, triangles=tri_count, transparency="none",
            alpha_scissor_threshold=None, cull_disabled=False, vertex_color=True,
        ))
        for t in range(tri_count):
            i0, i1, i2 = indices[t * 3], indices[t * 3 + 1], indices[t * 3 + 2]
            p0, p1, p2 = Vector(positions[i0]), Vector(positions[i1]), Vector(positions[i2])
            cen = ((p0.x + p1.x + p2.x) / 3.0, (p0.y + p1.y + p2.y) / 3.0, (p0.z + p1.z + p2.z) / 3.0)
            fn = (p1 - p0).cross(p2 - p0)
            if fn.length > 1e-8:
                tris_data.append((mat_name, cen, fn.normalized()))

    assert not has_c1, f"{asset_id}: unexpected COLOR_1"
    assert c0_min < 0.85 and c0_max > 0.70, f"{asset_id}: suspicious COLOR_0 [{c0_min:.4f}, {c0_max:.4f}]"
    assert abs(mins[1] - FOOT_Z0) < 0.01, f"{asset_id}: min Y={mins[1]} != {FOOT_Z0}"
    assert 7.4 <= maxs[1] <= 8.2, f"{asset_id}: above-ground max Y={maxs[1]} outside 7.4..8.2"
    assert 900 <= total_tris <= 1600, f"{asset_id}: tris={total_tris} outside 900..1600"

    def check_dir(label: str, mat_filter: str | None, pred, axis: int, sign: float) -> None:
        hits = wrong = 0
        for mname, cen, fn in tris_data:
            if (mat_filter is not None and mname != mat_filter) or not pred(cen) or abs(fn[axis]) < 0.50:
                continue
            if fn[axis] * sign > 0.50:
                hits += 1
            else:
                wrong += 1
        assert hits > 0 and wrong == 0, f"{asset_id} normal check '{label}' FAILED (hits={hits}, wrong={wrong})"

    # Blender (x, y, z) -> glTF (x, z, -y): front (-Y) -> +Z, back (+Y) -> -Z, up (+Z) -> +Y
    check_dir("plinth_bot", "Stone", lambda c: c[1] < -1.19, axis=1, sign=-1.0)
    check_dir("front_ochre", "Plaster", lambda c: 3.0 < c[1] < 5.3 and abs(c[2] - 2.00) < 0.015, axis=2, sign=1.0)
    check_dir("back_ochre", "Plaster", lambda c: 3.0 < c[1] < 5.3 and abs(c[2] + 3.40) < 0.015, axis=2, sign=-1.0)
    check_dir("left_ochre", "Plaster", lambda c: 3.0 < c[1] < 5.3 and abs(c[0] + 4.60) < 0.015, axis=0, sign=-1.0)
    check_dir("right_ochre", "Plaster", lambda c: 3.0 < c[1] < 5.3 and abs(c[0] - 2.40) < 0.015, axis=0, sign=1.0)
    check_dir("roof_slopes_up", "Roof", lambda c: c[1] > 5.0, axis=1, sign=1.0)
    check_dir("cellar_door_front", "Timber", lambda c: 0.2 < c[1] < 2.5 and abs(c[2] - 2.14) < 0.015, axis=2, sign=1.0)

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    return dict(
        id=asset_id, triangles=total_tris, height_m=size[1], above_ground_m=round(maxs[1], 3),
        footprint_radius_m=round(max_r, 3), aabb_min_m=[round(v, 3) for v in mins], aabb_size_m=size,
        material_count=len(doc["materials"]), surfaces=surfaces,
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
    forward = (target - loc).normalized()
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def render_preview(winery: bpy.types.Object) -> None:
    out_path = os.path.join(PREVIEW_DIR, "pp_winery.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    created = []
    for x_pos, yaw_deg, name in ((-7.4, -30.0, "winery_front34"), (7.4, 148.0, "winery_rear34")):
        dup = winery.copy()
        dup.name = name
        dup.location = (x_pos, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    # Translucent alpine meadow ground plane at Z = 0.0 m + crisp white Z = 0 datum bar
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (32.0, 16.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("MeadowDatum", (0.28, 0.42, 0.22, 1.0), alpha=0.45))
    created.append(gplane)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -7.95, 0.0))
    dline = bpy.context.active_object
    dline.scale = (32.0, 0.07, 0.07)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.94, 0.97, 1.0, 1.0), alpha=0.95))
    created.append(dline)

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

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.7
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(48), 0.0, math.radians(-30))

    bpy.ops.object.light_add(type="AREA", location=(10.0, -24.0, 10.0))
    fill = bpy.context.active_object
    fill.data.energy = 900.0
    fill.data.size = 22.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(70), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.09
    height = span.z * 1.32
    if width * scene.render.resolution_y / scene.render.resolution_x < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 160.0
    _aim_camera(cam, centre + Vector((0.0, -(span.y * 0.5 + 34.0), span.z * 0.74)), centre + Vector((0.0, 0.0, 0.1)))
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
        "Stone": make_textured_material("Stone", tex_paths["stone"]),
        "Plaster": make_textured_material("Plaster", tex_paths["plaster"]),
        "Timber": make_textured_material("Timber", tex_paths["timber"]),
        "Roof": make_textured_material("Roof", tex_paths["roof"]),
        "Accent": make_vcol_material("Accent"),
        "VineFoliage": make_vcol_material("VineFoliage"),
    }

    winery = build_winery(mats)
    gltf_path = export_gltf(winery, "pp_winery")
    info = verify_gltf(gltf_path, "pp_winery")
    print(
        f"VERIFIED pp_winery: tris={info['triangles']} mats={info['material_count']} "
        f"above_ground_m={info['above_ground_m']} aabb_min={info['aabb_min_m']} "
        f"aabb_size={info['aabb_size_m']} footprint_r={info['footprint_radius_m']} "
        f"c0=[{info['c0_min']}, {info['c0_max']}]"
    )

    manifest_entry = {
        "id": "pp_winery",
        "pack": "penguin-pass",
        "kind": "building",
        "path": "res://assets/penguin-pass/models/pp_winery.gltf",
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
            "Sunlit alpine hillside winery / cantina (~11.0 x 8.5 m, ~7.8 m above ground) "
            "with battered granite cellar story buried to glTF Y = -1.20 m, recessed arched "
            "stone voussoir cellar portal and iron-banded oak double doors, warm ochre stucco "
            "upper facade with granite quoins and slate-blue shuttered sunlit windows, warm "
            "terracotta hipped roof with exposed oak rafter tails and granite chimney, attached "
            "oak tasting pergola draped in chunky faceted alpine vine foliage, and a timber rack "
            "of 3 faceted oak wine barrels with iron hoops beside the arch. Keep lift_m = 0.0."
        ),
    }

    render_preview(winery)
    print("\n--- MANIFEST ENTRY ---")
    print(json.dumps(manifest_entry, indent=2))
    print("PP_WINERY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
