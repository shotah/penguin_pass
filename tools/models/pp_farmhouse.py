# SPDX-License-Identifier: CC0-1.0
"""Combined Alpine Farmhouse & Hayloft Barn (`pp_farmhouse`) for Penguin Pass.

Authors `pp_farmhouse` in Blender 5.3 matching `docs/alpine-village.md`,
`docs/art-direction.md`, and `docs/blender-assets.md`:

- Classic Tyrolean/Swiss combined house-and-barn massing (~12.5 x 9.5 m
  footprint, ~8.8 m above-ground height, 900-1,600 tris).
- Ground contact at Blender Z = 0.0 m (glTF Y = 0.0 m) with a solid battered
  granite foundation extending down to Z = -1.20 m (glTF Y = -1.20 m).
  Manifest entry uses `origin_at_base: false`, `lift_m: 0.0`.
- Living wing (-X): battered granite base, warm cream plaster upper walls,
  chunky oak framing, recessed sunlit windows with alpine-green (#3E786B)
  shutters & flower boxes, front timber entry porch, and stout granite chimney.
- Joined barn wing (+X): warm oak horizontal plank siding, big double
  cross-braced wooden barn doors with iron strap hinges, upper hayloft
  shuttered door with projecting ridge hoist beam & pulley, and a cozy lean-to
  woodpile shelter along the rear (+Y) eave.
- Broad, deeply overhanging warm terracotta tile pitched roof (#B0573E-#C66C4F)
  with real slab thickness, timber soffits, bargeboards, and projecting purlins.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_farmhouse.py"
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

ASSET_ID = "pp_farmhouse"
FOOT_Z0 = -1.20
STONE_BLOCK_W = 0.48
STONE_BLOCK_H = 0.28

MAT_STONE = 0
MAT_PLASTER = 1
MAT_TIMBER = 2
MAT_ROOF = 3

# ---------------------------------------------------------------------------
# Palette & colour helpers (sRGB <-> Linear, docs/alpine-village.md)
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
    """sRGB vertex colour for MAT_PLASTER so `plaster_tex * COLOR_0` hits `target_hex`."""
    sr, sg, sb = hex_srgb(target_hex)
    out = [
        lin_to_srgb(clamp01(srgb_to_lin(clamp01(ch * scale)) / max(p_lin, 1e-4)))
        for ch, p_lin in zip((sr, sg, sb), PLASTER_AVG_LIN)
    ]
    return (out[0], out[1], out[2], 1.0)


def ao_col(v: float, cool: float = 0.0) -> tuple[float, float, float, float]:
    return (clamp01(v - cool * 0.04), clamp01(v - cool * 0.015), clamp01(v + cool * 0.03), 1.0)


COL_GREEN_B = plaster_tint(0x3E786B, 0.90)
COL_GREEN_T = plaster_tint(0x3E786B, 1.04)
COL_GLASS_B = plaster_tint(0xF4D484, 0.86)
COL_GLASS_T = plaster_tint(0xF4D484, 1.02)
COL_HAY_B = plaster_tint(0xD8A84E, 0.86)
COL_HAY_T = plaster_tint(0xE8BC64, 1.02)
COL_INK_B = plaster_tint(0x28354A, 0.96)
COL_INK_T = plaster_tint(0x2E3E56, 1.04)
COL_LEAF_B = plaster_tint(0x3E786B, 0.86)
COL_LEAF_T = plaster_tint(0x4A7A42, 1.04)
COL_FLOWER_A = plaster_tint(0xF08A4B, 1.02)
COL_FLOWER_B = plaster_tint(0xFFD166, 1.00)
COL_LOG_END = plaster_tint(0xD7B484, 0.96)
COL_LOG_DARK = plaster_tint(0xB88E5E, 0.92)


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
    """Generate four 512x512 seamless matte painterly textures (`farmhouse_*.png`)."""
    base_stone = hex_srgb(0x88919B)
    row_cuts = (
        (0.00, 0.27, 0.53, 0.78, 1.00),
        (0.00, 0.20, 0.48, 0.73, 1.00),
        (0.00, 0.30, 0.57, 0.83, 1.00),
        (0.00, 0.17, 0.43, 0.74, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        vv = (v + (_fbm(u, v, 4, 4, 2, 2.3) - 0.5) * 0.016) % 1.0
        uu = (u + (_fbm(u, v, 4, 4, 2, 6.7) - 0.5) * 0.013) % 1.0
        row = int(vv * rows) % rows
        v_loc = (vv * rows) % 1.0
        cuts = row_cuts[row]
        col, u0, u1 = 0, 0.0, 1.0
        for ci in range(len(cuts) - 1):
            if cuts[ci] <= uu < cuts[ci + 1]:
                col, u0, u1 = ci, cuts[ci], cuts[ci + 1]
                break
        tone = 0.88 + 0.22 * _hash2(col, row, 1.9)
        cool = (_hash2(col + 13, row + 7, 3.3) - 0.5) * 0.042
        warm = (_hash2(col + 29, row + 11, 5.7) - 0.5) * 0.028
        grain = 0.92 + 0.11 * _fbm(u, v, 5, 5, 3, 4.8) + 0.04 * (_fbm(u, v, 10, 10, 2, 12.1) - 0.5)
        bevel = 1.0 + 0.065 * clamp01((v_loc - 0.82) / 0.13) - 0.065 * clamp01((0.15 - v_loc) / 0.11)
        m_fac = min(clamp01(min(v_loc, 1.0 - v_loc) / 0.052), clamp01(min(uu - u0, u1 - uu) * rows / 0.052))
        ms = m_fac * m_fac * (3.0 - 2.0 * m_fac)
        sr = (base_stone[0] + warm - cool * 0.4) * tone * grain * bevel
        sg = (base_stone[1] + warm * 0.35) * tone * grain * bevel
        sb = (base_stone[2] + cool - warm * 0.25) * tone * grain * bevel
        return (0.35 + (sr - 0.35) * ms, 0.39 + (sg - 0.39) * ms, 0.44 + (sb - 0.44) * ms)

    def plaster_px(u: float, v: float) -> tuple[float, float, float]:
        n_m = _fbm(u, v, 4, 4, 3, 21.3)
        n_t = _fbm(u, v, 10, 6, 3, 37.1)
        n_f = _fbm(u, v, 20, 20, 2, 53.9)
        tone = 0.962 + 0.046 * (n_m - 0.5) + 0.032 * (n_t - 0.5) + 0.014 * (n_f - 0.5)
        warm = (n_m - 0.5) * 0.016
        return (
            min(0.895, PLASTER_AVG_SRGB[0] * tone + warm),
            min(0.875, PLASTER_AVG_SRGB[1] * tone + warm * 0.45),
            min(0.835, PLASTER_AVG_SRGB[2] * tone - warm * 0.40),
        )

    base_oak = hex_srgb(0x93623A)

    def timber_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 4
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 5, 4.1)
        h2 = _hash2(plank + 17, 9, 8.3)
        tone = 0.87 + 0.22 * h1
        warm = (h2 - 0.5) * 0.038
        u_warp = (u + (_fbm(u, v, 4, 2, 2, 15.7) - 0.5) * 0.04) % 1.0
        grain = 0.88 + 0.17 * _fbm(u_warp, v, 10, 2, 3, 19.9) + 0.05 * (_fbm(u_warp, v, 24, 4, 2, 28.1) - 0.5)
        # Subtle plank bevel + crisp plank seam so barn horizontal siding reads boldly
        bevel = 1.0 + 0.045 * clamp01((u_loc - 0.80) / 0.14) - 0.045 * clamp01((0.18 - u_loc) / 0.12)
        seam = 0.72 + 0.28 * clamp01(min(u_loc, 1.0 - u_loc) / 0.055)
        weather = 0.95 + 0.05 * math.sin(v * 2.0 * math.pi + h1 * 4.5)
        sc = tone * grain * seam * bevel * weather
        r, g, b = (base_oak[0] + warm) * sc, (base_oak[1] + warm * 0.45) * sc, (base_oak[2] - warm * 0.30) * sc
        lum = srgb_lum((r, g, b))
        if lum < 0.195:
            k = 0.195 / max(lum, 1e-4)
            r, g, b = r * k, g * k, b * k
        return (r, g, b)

    # Warm alpine terracotta clay roof tiles (#B0573E - #C66C4F)
    base_tile = hex_srgb(0xBC6246)

    def roof_px(u: float, v: float) -> tuple[float, float, float]:
        rows, cols = 8, 8
        row = int(v * rows) % rows
        v_loc = (v * rows) % 1.0
        u_shift = (u + (0.5 / cols if row % 2 == 1 else 0.0)) % 1.0
        col = int(u_shift * cols) % cols
        u_loc = (u_shift * cols) % 1.0

        h_tone = _hash2(col, row, 11.3)
        h_warm = _hash2(col + 19, row + 7, 17.9)
        h_ochre = _hash2(col + 37, row + 13, 29.1)

        tone = 0.89 + 0.22 * h_tone
        warm = (h_warm - 0.5) * 0.055
        grain = 0.93 + 0.10 * _fbm(u, v, 6, 6, 3, 63.4) + 0.04 * (_fbm(u, v, 16, 10, 2, 79.1) - 0.5)

        # Curved barrel-tile cylindrical highlight across u_loc + overlap butt shadow at v_loc=0
        arch = 0.89 + 0.17 * math.sin(u_loc * math.pi)
        if v_loc < 0.10:
            v_shade = 0.72 + 0.28 * (v_loc / 0.10)
        elif v_loc < 0.20:
            v_shade = 1.08 - 0.06 * ((v_loc - 0.10) / 0.10)
        else:
            v_shade = 1.02 - 0.10 * ((v_loc - 0.20) / 0.80)

        gap = min(u_loc, 1.0 - u_loc)
        trough = 0.78 + 0.22 * clamp01(gap / 0.06)

        sc = tone * grain * arch * v_shade * trough
        r = (base_tile[0] + warm) * sc
        g = (base_tile[1] + warm * 0.55) * sc
        b = (base_tile[2] + warm * 0.15) * sc

        # Occasional sun-baked ochre terracotta tile variation
        if h_ochre > 0.76:
            m = (h_ochre - 0.76) * 0.95
            r = r * (1.0 - m) + 0.80 * m
            g = g * (1.0 - m) + 0.49 * m
            b = b * (1.0 - m) + 0.34 * m

        lum = srgb_lum((r, g, b))
        if lum < 0.205:
            k = 0.205 / max(lum, 1e-4)
            r, g, b = r * k, g * k, b * k
        return (r, g, b)

    return {
        "stone": _paint_png("farmhouse_stone.png", 512, stone_px),
        "plaster": _paint_png("farmhouse_plaster.png", 512, plaster_px),
        "timber": _paint_png("farmhouse_timber.png", 512, timber_px),
        "roof": _paint_png("farmhouse_roof.png", 512, roof_px),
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
        across, along = (p.x if ay >= ax else p.y), p.z
    elif grain_axis == "x":
        across, along = (p.z if ay >= az else p.y), p.x
    else:
        across, along = (p.z if ax >= az else p.x), p.y
    return (across / 0.88, along / 1.65)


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
    cap_ends: bool = False,
) -> None:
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
    pn, tn = perp.normalized(), thick.normalized()

    def uv_fn(p: Vector) -> tuple[float, float]:
        rel = p - p0
        return ((rel.dot(pn) + rel.dot(tn)) / 0.88, rel.dot(d) / 1.65)

    for i in range(4):
        j = (i + 1) % 4
        quad = (b[i], b[j], t[j], t[i])
        mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
        out_hint = mid - centre
        out_hint -= d * out_hint.dot(d)
        add_face(bm, uv_layer, col_layer, quad, out_hint, material, [col0, col0, col1, col1], explicit_uvs=[uv_fn(q) for q in quad])
    if cap_ends:
        add_face(bm, uv_layer, col_layer, (b[0], b[3], b[2], b[1]), -d, material, [col0] * 4)
        add_face(bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), d, material, [col1] * 4)


def _wall_box(
    bm, uv, col, wall_axis: str, outer_coord: float, sign: float,
    u0: float, u1: float, d_in: float, d_out: float, z0: float, z1: float,
    material: int, col_bot, col_top, grain_axis: str = "auto",
    skip_back: bool = True, extra_skip: tuple[str, ...] = (),
) -> None:
    if sign > 0:
        da, db, back_tag = outer_coord - d_in, outer_coord + d_out, f"-{wall_axis}"
    else:
        da, db, back_tag = outer_coord - d_out, outer_coord + d_in, f"+{wall_axis}"
    skips = tuple(list(extra_skip) + ([back_tag] if skip_back else []))
    if wall_axis == "y":
        add_box(bm, uv, col, u0, u1, da, db, z0, z1, material, col_bot, col_top, grain_axis, skips)
    else:
        ga = {"x": "y", "y": "x", "z": "z", "auto": "auto"}[grain_axis]
        add_box(bm, uv, col, da, db, u0, u1, z0, z1, material, col_bot, col_top, ga, skips)


# ---------------------------------------------------------------------------
# Architectural Assemblies
# ---------------------------------------------------------------------------


def add_window(
    bm, uv, col, wall_axis: str, outer_coord: float, sign: float,
    u0: float, u1: float, z0: float, z1: float,
    shutters: bool = True, flower_box: bool = False,
) -> None:
    """Recessed sunlit window with oak casing, cross muntins, optional alpine-green
    shutters (#3E786B), and optional flower box."""
    w, h, fw = u1 - u0, z1 - z0, 0.085
    c_ob, c_ot = ao_col(0.84, 0.05), ao_col(0.98, 0.0)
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
    add_face(bm, uv, col, gpts, gn, MAT_PLASTER, [COL_GLASS_B, COL_GLASS_B, COL_GLASS_T, COL_GLASS_T])

    # Jambs, lintel, sill (back & hidden ends skipped to stay lean on tris)
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0, u0 + fw, 0.02, 0.13, z0, z1, MAT_TIMBER, c_ob, c_ot, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u1 - fw, u1, 0.02, 0.13, z0, z1, MAT_TIMBER, c_ob, c_ot, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 - 0.09, u1 + 0.09, 0.02, 0.15, z1 - 0.02, z1 + 0.11, MAT_TIMBER, c_ob, c_ot, "x")
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 - 0.07, u1 + 0.07, 0.02, 0.17, z0 - 0.08, z0 + 0.03, MAT_TIMBER, c_ob, c_ot, "x")

    # Single crisp cross muntin
    mw = 0.044
    um, zm = 0.5 * (u0 + u1), 0.5 * (z0 + z1)
    u_skips = ("-x", "+x") if wall_axis == "y" else ("-y", "+y")
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, um - mw * 0.5, um + mw * 0.5, -0.02, 0.068, z0 + 0.02, z1 - 0.02, MAT_TIMBER, c_ob, c_ot, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 + fw * 0.8, u1 - fw * 0.8, -0.02, 0.068, zm - mw * 0.5, zm + mw * 0.5, MAT_TIMBER, c_ob, c_ot, "x", extra_skip=u_skips)

    if shutters:
        sh_w = min(0.46, w * 0.44)
        for su0, su1 in ((u0 - 0.025 - sh_w, u0 - 0.025), (u1 + 0.025, u1 + 0.025 + sh_w)):
            _wall_box(bm, uv, col, wall_axis, outer_coord, sign, su0, su1, 0.02, 0.07, z0 + 0.02, z1 - 0.02, MAT_PLASTER, COL_GREEN_B, COL_GREEN_T, "z")

    if flower_box:
        _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 - 0.02, u1 + 0.02, 0.01, 0.24, z0 - 0.26, z0 - 0.07, MAT_TIMBER, ao_col(0.80, 0.06), ao_col(0.95, 0.0), "x", extra_skip=("+z",))
        _wall_box(bm, uv, col, wall_axis, outer_coord, sign, u0 + 0.03, u1 - 0.03, -0.01, 0.27, z0 - 0.08, z0 + 0.05, MAT_PLASTER, COL_LEAF_B, COL_LEAF_T, "x", extra_skip=("-z",))
        for idx, frac in enumerate((0.24, 0.50, 0.76)):
            uc = u0 + w * frac
            fc = COL_FLOWER_A if idx % 2 == 0 else COL_FLOWER_B
            dc = outer_coord + sign * 0.16
            zb, zt, r = z0 + 0.02, z0 + 0.16, 0.085
            if wall_axis == "y":
                base = [Vector((uc - r, dc - r, zb)), Vector((uc + r, dc - r, zb)), Vector((uc + r, dc + r, zb)), Vector((uc - r, dc + r, zb))]
                apex = Vector((uc, dc, zt))
            else:
                base = [Vector((dc - r, uc - r, zb)), Vector((dc + r, uc - r, zb)), Vector((dc + r, uc + r, zb)), Vector((dc - r, uc + r, zb))]
                apex = Vector((dc, uc, zt))
            mid_b = sum(base, Vector((0, 0, 0))) * 0.25
            for i in range(4):
                tri = (base[i], base[(i + 1) % 4], apex)
                add_face(bm, uv, col, tri, ((tri[0] + tri[1] + tri[2]) / 3.0) - mid_b, MAT_PLASTER, [fc, fc, fc])


def add_chimney(bm, uv, col, cx: float, cy: float, z_base: float, z_top: float, w: float = 0.88) -> None:
    """Stout corbelled granite chimney with recessed dark flue throat."""
    hs, hc = w * 0.5, w * 0.5 + 0.08
    z_c0, z_c1 = z_top - 0.28, z_top - 0.13
    c_b, c_m, c_t = ao_col(0.84, 0.07), ao_col(0.94, 0.03), ao_col(1.00, 0.0)
    add_box(bm, uv, col, cx - hc, cx + hc, cy - hc, cy + hc, z_base, z_base + 0.55, MAT_STONE, c_b, c_m, skip_faces=("-z",))
    add_box(bm, uv, col, cx - hs, cx + hs, cy - hs, cy + hs, z_base + 0.50, z_c0, MAT_STONE, c_b, c_m, skip_faces=("-z", "+z"))
    add_frustum(bm, uv, col, cx, cy, z_c0, z_c1, hs, hs, hc + 0.03, hc + 0.03, MAT_STONE, c_m, c_t)
    add_box(bm, uv, col, cx - hc - 0.03, cx + hc + 0.03, cy - hc - 0.03, cy + hc + 0.03, z_c1, z_top, MAT_STONE, c_m, c_t, skip_faces=("-z",))
    hi = hs * 0.62
    add_face(
        bm, uv, col,
        ((cx - hi, cy - hi, z_top + 0.004), (cx + hi, cy - hi, z_top + 0.004), (cx + hi, cy + hi, z_top + 0.004), (cx - hi, cy + hi, z_top + 0.004)),
        (0.0, 0.0, 1.0), MAT_PLASTER, [COL_INK_B] * 4,
    )


def add_gable_roof_x(
    bm, uv, col,
    ex0: float, ex1: float,
    ey0: float, ey1: float,
    ridge_y: float,
    z_ridge_top: float,
    slope: float,
    slab_dz: float,
    purlin_ys: tuple[float, ...],
) -> None:
    """Broad pitched terracotta tile gable roof with ridge along X, deep eaves,
    timber soffits, fascia boards, gable bargeboards, ridge cap, and purlins."""
    def z_top(y: float) -> float:
        return z_ridge_top - abs(y - ridge_y) * slope

    def z_bot(y: float) -> float:
        return z_top(y) - slab_dz

    slope_scale = math.hypot(1.0, slope)

    def roof_uv(p: Vector, eave_y: float) -> tuple[float, float]:
        # U runs horizontally along ridge (X); V increases up-slope from eave to ridge
        return (p.x / 2.25, abs(p.y - eave_y) * slope_scale / 2.10)

    zt_r, zb_r = z_ridge_top, z_ridge_top - slab_dz
    zt_f, zb_f = z_top(ey0), z_bot(ey0)
    zt_b, zb_b = z_top(ey1), z_bot(ey1)

    c_re, c_rp = ao_col(0.92, 0.05), ao_col(1.00, 0.0)
    c_si, c_so = ao_col(0.76, 0.08), ao_col(0.88, 0.04)
    c_ob, c_ot = ao_col(0.84, 0.05), ao_col(0.98, 0.0)

    # Outer warm terracotta tile slopes (-Y front and +Y back)
    f_pts = [Vector((ex0, ey0, zt_f)), Vector((ex1, ey0, zt_f)), Vector((ex1, ridge_y, zt_r)), Vector((ex0, ridge_y, zt_r))]
    b_pts = [Vector((ex1, ey1, zt_b)), Vector((ex0, ey1, zt_b)), Vector((ex0, ridge_y, zt_r)), Vector((ex1, ridge_y, zt_r))]
    add_face(bm, uv, col, f_pts, (0.0, -slope, 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp], explicit_uvs=[roof_uv(p, ey0) for p in f_pts])
    add_face(bm, uv, col, b_pts, (0.0, slope, 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp], explicit_uvs=[roof_uv(p, ey1) for p in b_pts])

    # Timber underside soffits
    add_face(bm, uv, col, (Vector((ex0, ridge_y, zb_r)), Vector((ex1, ridge_y, zb_r)), Vector((ex1, ey0, zb_f)), Vector((ex0, ey0, zb_f))), (0.0, slope, -1.0), MAT_TIMBER, [c_si, c_si, c_so, c_so], "x")
    add_face(bm, uv, col, (Vector((ex1, ridge_y, zb_r)), Vector((ex0, ridge_y, zb_r)), Vector((ex0, ey1, zb_b)), Vector((ex1, ey1, zb_b))), (0.0, -slope, -1.0), MAT_TIMBER, [c_si, c_si, c_so, c_so], "x")

    # Front & back eave fascia boards along X
    add_box(bm, uv, col, ex0, ex1, ey0 - 0.04, ey0 + 0.04, zb_f - 0.03, zt_f + 0.01, MAT_TIMBER, c_ob, c_ot, "x")
    add_box(bm, uv, col, ex0, ex1, ey1 - 0.04, ey1 + 0.04, zb_b - 0.03, zt_b + 0.01, MAT_TIMBER, c_ob, c_ot, "x")

    # Left (-X) and Right (+X) gable bargeboards closing roof slab thickness
    bt, bdrop = 0.09, 0.06
    for bx0, bx1 in ((ex0 - 0.02, ex0 - 0.02 + bt), (ex1 + 0.02 - bt, ex1 + 0.02)):
        for y_e, zt_e, zb_e, n_sl in (
            (ey0, zt_f, zb_f - bdrop, (0.0, -slope, 1.0)),
            (ey1, zt_b, zb_b - bdrop, (0.0, slope, 1.0)),
        ):
            zb_rp = zb_r - bdrop
            add_face(bm, uv, col, ((bx0, y_e, zb_e), (bx0, y_e, zt_e), (bx0, ridge_y, zt_r), (bx0, ridge_y, zb_rp)), (-1.0, 0.0, 0.0), MAT_TIMBER, [c_ob, c_ot, c_ot, c_ob], "y")
            add_face(bm, uv, col, ((bx1, y_e, zb_e), (bx1, y_e, zt_e), (bx1, ridge_y, zt_r), (bx1, ridge_y, zb_rp)), (1.0, 0.0, 0.0), MAT_TIMBER, [c_ob, c_ot, c_ot, c_ob], "y")
            add_face(bm, uv, col, ((bx0, y_e, zt_e), (bx1, y_e, zt_e), (bx1, ridge_y, zt_r), (bx0, ridge_y, zt_r)), n_sl, MAT_TIMBER, [c_ot] * 4, "y")
            add_face(bm, uv, col, ((bx0, y_e, zb_e), (bx1, y_e, zb_e), (bx1, ridge_y, zb_rp), (bx0, ridge_y, zb_rp)), (-n_sl[0], -n_sl[1], -n_sl[2]), MAT_TIMBER, [c_ob] * 4, "y")
            ny_e = -1.0 if y_e < ridge_y else 1.0
            add_face(bm, uv, col, ((bx0, y_e, zb_e), (bx1, y_e, zb_e), (bx1, y_e, zt_e), (bx0, y_e, zt_e)), (0.0, ny_e, 0.0), MAT_TIMBER, [c_ob, c_ob, c_ot, c_ot], "x")

    # Peaked terracotta ridge cap
    cx0, cx1, chw = ex0 - 0.04, ex1 + 0.04, 0.18
    ctop, cside = zt_r + 0.11, z_top(ridge_y + chw) - 0.01
    add_face(bm, uv, col, ((cx0, ridge_y - chw, cside), (cx1, ridge_y - chw, cside), (cx1, ridge_y, ctop), (cx0, ridge_y, ctop)), (0.0, -1.0, 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp])
    add_face(bm, uv, col, ((cx1, ridge_y + chw, cside), (cx0, ridge_y + chw, cside), (cx0, ridge_y, ctop), (cx1, ridge_y, ctop)), (0.0, 1.0, 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp])
    for x_e, nx_e in ((cx0, -1.0), (cx1, 1.0)):
        add_face(bm, uv, col, ((x_e, ridge_y - chw, cside), (x_e, ridge_y + chw, cside), (x_e, ridge_y, ctop)), (nx_e, 0.0, 0.0), MAT_ROOF, [c_re, c_re, c_rp])

    # Projecting timber purlins along both slopes protruding past both gables
    for py in purlin_ys:
        pz = z_bot(py)
        add_box(bm, uv, col, ex0 - 0.16, ex1 + 0.16, py - 0.10, py + 0.10, pz - 0.20, pz + 0.02, MAT_TIMBER, c_ob, c_ot, "x", skip_faces=("+z",))


# ---------------------------------------------------------------------------
# Main Builder: pp_farmhouse
# ---------------------------------------------------------------------------


def build_farmhouse(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for m in ("Stone", "Plaster", "Timber", "Roof"):
        obj.data.materials.append(mats[m])

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Core footprint & elevations
    x0, x_div, x1 = -5.20, 0.30, 5.20
    y0, y1 = -3.70, 3.70
    z_stone_top = 1.38
    z_cap_top = 1.50
    z_eave_wall = 5.10
    roof_slope = 0.80
    roof_dz = 0.28
    z_ridge_bot = z_eave_wall + y1 * roof_slope       # 8.060 m
    z_ridge_top = z_ridge_bot + roof_dz               # 8.340 m (cap top ~8.45 m)
    ex0, ex1 = -5.92, 5.92
    ey0, ey1 = -4.60, 4.60

    c_st_root = ao_col(0.74, 0.12)
    c_st_gnd = ao_col(0.88, 0.05)
    c_st_top = ao_col(0.98, 0.01)
    c_pl_b = ao_col(0.94, 0.03)
    c_pl_m = ao_col(1.00, 0.0)
    c_pl_eave = ao_col(0.84, 0.08)
    c_ob = ao_col(0.82, 0.06)
    c_om = ao_col(0.92, 0.03)
    c_ot = ao_col(0.98, 0.0)

    # 1) Battered granite foundation plinth buried to Z = -1.20 m
    # Continuous solid granite root beneath both living and barn wings
    add_frustum(bm, uv, col, 0.0, 0.0, FOOT_Z0, 0.0, 5.42, 3.92, 5.34, 3.84, MAT_STONE, c_st_root, c_st_gnd, cap_bottom=True)
    # Above-ground battered granite wall (living wing full height 0..1.38 m; barn wing 0..0.92 m)
    add_frustum(bm, uv, col, 0.5 * (x0 + x_div), 0.0, 0.0, z_stone_top, 0.5 * (x_div - x0) + 0.14, 3.84, 0.5 * (x_div - x0) + 0.04, 3.74, MAT_STONE, c_st_gnd, c_st_top)
    # Beveled granite water-table cap on living wing
    add_frustum(bm, uv, col, 0.5 * (x0 + x_div), 0.0, z_stone_top, z_cap_top, 0.5 * (x_div - x0) + 0.08, 3.78, 0.5 * (x_div - x0) + 0.01, 3.71, MAT_STONE, c_st_gnd, c_st_top, cap_top=True)
    # Barn wing lower granite foundation plinth (0..0.92 m + beveled sill cap to 1.02 m)
    z_barn_st = 0.92
    add_frustum(bm, uv, col, 0.5 * (x_div + x1), 0.0, 0.0, z_barn_st, 0.5 * (x1 - x_div) + 0.14, 3.84, 0.5 * (x1 - x_div) + 0.05, 3.75, MAT_STONE, c_st_gnd, c_st_top)
    add_frustum(bm, uv, col, 0.5 * (x_div + x1), 0.0, z_barn_st, z_barn_st + 0.10, 0.5 * (x1 - x_div) + 0.08, 3.78, 0.5 * (x1 - x_div) + 0.01, 3.71, MAT_STONE, c_st_gnd, c_st_top, cap_top=True)

    # 2) Living wing (-X) warm cream plaster walls + gable triangle
    add_face(bm, uv, col, ((x0, y0, z_cap_top), (x_div, y0, z_cap_top), (x_div, y0, z_eave_wall), (x0, y0, z_eave_wall)), (0, -1, 0), MAT_PLASTER, [c_pl_b, c_pl_b, c_pl_eave, c_pl_eave])
    add_face(bm, uv, col, ((x_div, y1, z_cap_top), (x0, y1, z_cap_top), (x0, y1, z_eave_wall), (x_div, y1, z_eave_wall)), (0, 1, 0), MAT_PLASTER, [c_pl_b, c_pl_b, c_pl_eave, c_pl_eave])
    add_face(bm, uv, col, ((x0, y1, z_cap_top), (x0, y0, z_cap_top), (x0, y0, z_eave_wall), (x0, y1, z_eave_wall)), (-1, 0, 0), MAT_PLASTER, [c_pl_b, c_pl_b, c_pl_m, c_pl_m])
    add_face(bm, uv, col, ((x0, y1, z_eave_wall), (x0, y0, z_eave_wall), (x0, 0.0, z_ridge_bot + 0.04)), (-1, 0, 0), MAT_PLASTER, [c_pl_m, c_pl_m, c_pl_eave])

    # 3) Joined barn wing (+X) warm oak horizontal plank siding + gable triangle
    # Horizontal planks use grain_axis="x" on ±Y walls and grain_axis="y" on +X gable!
    z_barn_w0 = z_barn_st + 0.10
    c_bn_b, c_bn_m, c_bn_t = ao_col(0.86, 0.04), ao_col(0.95, 0.02), ao_col(0.80, 0.07)
    add_face(bm, uv, col, ((x_div, y0, z_barn_w0), (x1, y0, z_barn_w0), (x1, y0, z_eave_wall), (x_div, y0, z_eave_wall)), (0, -1, 0), MAT_TIMBER, [c_bn_b, c_bn_b, c_bn_t, c_bn_t], grain_axis="x")
    add_face(bm, uv, col, ((x1, y1, z_barn_w0), (x_div, y1, z_barn_w0), (x_div, y1, z_eave_wall), (x1, y1, z_eave_wall)), (0, 1, 0), MAT_TIMBER, [c_bn_b, c_bn_b, c_bn_t, c_bn_t], grain_axis="x")
    add_face(bm, uv, col, ((x1, y0, z_barn_w0), (x1, y1, z_barn_w0), (x1, y1, z_eave_wall), (x1, y0, z_eave_wall)), (1, 0, 0), MAT_TIMBER, [c_bn_b, c_bn_b, c_bn_m, c_bn_m], grain_axis="y")
    add_face(bm, uv, col, ((x1, y0, z_eave_wall), (x1, y1, z_eave_wall), (x1, 0.0, z_ridge_bot + 0.04)), (1, 0, 0), MAT_TIMBER, [c_bn_m, c_bn_m, c_bn_t], grain_axis="y")

    # 4) Chunky alpine oak corner posts, wing-divider posts, belt beams & gable framing
    # Corner & wing-dividing vertical timber posts
    for px, zb in ((x0, z_cap_top), (x_div, z_barn_w0), (x1, z_barn_w0)):
        for py in (y0, y1):
            add_box(bm, uv, col, px - 0.12, px + 0.12, py - 0.12, py + 0.12, zb, z_eave_wall + 0.02, MAT_TIMBER, c_ob, c_ot, "z", skip_faces=("-z", "+z"))
    # Horizontal belt beams on living wing (floor line at Z = 3.05 m) & eave wall plates
    for sy in (-1.0, 1.0):
        yc = y0 if sy < 0 else y1
        _wall_box(bm, uv, col, "y", yc, sy, x0 - 0.12, x_div + 0.12, 0.02, 0.12, 2.98, 3.18, MAT_TIMBER, c_ob, c_ot, "x")
        _wall_box(bm, uv, col, "y", yc, sy, x0 - 0.12, x1 + 0.12, 0.02, 0.12, z_eave_wall - 0.18, z_eave_wall + 0.02, MAT_TIMBER, c_ob, c_ot, "x", extra_skip=("+z",))
    # Living gable (-X) horizontal beams, upper tie beam, king post & diagonal struts
    _wall_box(bm, uv, col, "x", x0, -1.0, y0 - 0.12, y1 + 0.12, 0.02, 0.12, 2.98, 3.18, MAT_TIMBER, c_ob, c_ot, "y")
    _wall_box(bm, uv, col, "x", x0, -1.0, y0 - 0.12, y1 + 0.12, 0.02, 0.12, z_eave_wall - 0.18, z_eave_wall + 0.04, MAT_TIMBER, c_ob, c_ot, "y")
    _wall_box(bm, uv, col, "x", x0, -1.0, -1.86, 1.86, 0.02, 0.11, 6.26, 6.44, MAT_TIMBER, c_ob, c_ot, "y")
    _wall_box(bm, uv, col, "x", x0, -1.0, -0.09, 0.09, 0.02, 0.11, 6.44, z_ridge_bot - 0.05, MAT_TIMBER, c_ob, c_ot, "z", extra_skip=("-z", "+z"))
    for sgn in (-1.0, 1.0):
        add_beam(bm, uv, col, Vector((x0 - 0.05, sgn * 1.95, z_eave_wall)), Vector((x0 - 0.05, sgn * 1.05, 6.32)), 0.14, 0.11, "yz", MAT_TIMBER, c_ob, c_ot)
    # Barn gable (+X) structural framing beams around hayloft
    _wall_box(bm, uv, col, "x", x1, 1.0, y0 - 0.12, y1 + 0.12, 0.02, 0.12, z_eave_wall - 0.18, z_eave_wall + 0.04, MAT_TIMBER, c_ob, c_ot, "y")
    _wall_box(bm, uv, col, "x", x1, 1.0, -1.78, 1.78, 0.02, 0.11, 6.32, 6.50, MAT_TIMBER, c_ob, c_ot, "y")

    # 5) Broad overhanging warm terracotta tile pitched roof
    add_gable_roof_x(
        bm, uv, col, ex0, ex1, ey0, ey1,
        ridge_y=0.0, z_ridge_top=z_ridge_top, slope=roof_slope, slab_dz=roof_dz,
        purlin_ys=(-3.55, -1.85, 1.85, 3.55),
    )

    # 6) Front timber entry porch on living wing (-Y, X = -4.25 .. -2.35)
    px0, px1 = -4.25, -2.35
    py_out = -4.66
    z_step = 0.40
    # Grounded granite landing & lower entry step buried down to Z = -1.20 m
    add_box(bm, uv, col, px0 - 0.08, px1 + 0.08, py_out - 0.04, y0 + 0.08, 0.0, z_step, MAT_STONE, c_st_gnd, c_st_top, "x", skip_faces=("+y", "-z"))
    add_box(bm, uv, col, px0 - 0.14, px1 + 0.14, py_out - 0.34, y0 + 0.08, FOOT_Z0, z_step * 0.50, MAT_STONE, c_st_root, c_st_gnd, "x", skip_faces=("+y",))
    # Recessed oak plank front door (centered in porch, X = -3.82 .. -2.78, Z = 0.40 .. 2.38)
    dx0, dx1, z_dtop = -3.82, -2.78, 2.38
    yl = y0 - 0.025
    add_face(bm, uv, col, ((dx0 + 0.08, yl, z_step), (dx1 - 0.08, yl, z_step), (dx1 - 0.08, yl, z_dtop - 0.02), (dx0 + 0.08, yl, z_dtop - 0.02)), (0, -1, 0), MAT_TIMBER, [ao_col(0.76, 0.05), ao_col(0.76, 0.05), ao_col(0.90, 0.02), ao_col(0.90, 0.02)], "z")
    _wall_box(bm, uv, col, "y", y0, -1.0, dx0, dx0 + 0.11, 0.14, 0.15, z_step, z_dtop, MAT_TIMBER, c_ob, c_ot, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, "y", y0, -1.0, dx1 - 0.11, dx1, 0.14, 0.15, z_step, z_dtop, MAT_TIMBER, c_ob, c_ot, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, "y", y0, -1.0, dx0 - 0.12, dx1 + 0.12, 0.14, 0.18, z_dtop - 0.02, z_dtop + 0.14, MAT_TIMBER, c_ob, c_ot, "x")
    for bz in (z_step + 0.26, z_dtop - 0.32):
        _wall_box(bm, uv, col, "y", y0, -1.0, dx0 + 0.12, dx1 - 0.12, -0.025, 0.075, bz, bz + 0.11, MAT_TIMBER, c_ob, c_om, "x", extra_skip=("-x", "+x"))
    _wall_box(bm, uv, col, "y", y0, -1.0, dx1 - 0.26, dx1 - 0.19, -0.025, 0.105, z_step + 0.80, z_step + 1.06, MAT_PLASTER, COL_INK_B, COL_INK_T, "z")
    # Two stout oak porch posts, header beam & knee braces
    z_pbeam = 2.52
    for post_x in (px0 + 0.10, px1 - 0.10):
        add_box(bm, uv, col, post_x - 0.09, post_x + 0.09, py_out, py_out + 0.18, z_step, z_pbeam, MAT_TIMBER, c_ob, c_ot, "z", skip_faces=("-z", "+z"))
        sgn_x = 1.0 if post_x < 0.5 * (px0 + px1) else -1.0
        add_beam(bm, uv, col, Vector((post_x, py_out + 0.09, z_pbeam - 0.48)), Vector((post_x + sgn_x * 0.42, py_out + 0.09, z_pbeam - 0.04)), 0.11, 0.11, "xz", MAT_TIMBER, c_ob, c_ot)
    add_box(bm, uv, col, px0 - 0.08, px1 + 0.08, py_out - 0.02, py_out + 0.20, z_pbeam - 0.02, z_pbeam + 0.15, MAT_TIMBER, c_ob, c_ot, "x")
    # Sloped terracotta porch canopy roof (cleanly below belt beam & upper flower box!)
    pr_x0, pr_x1 = px0 - 0.26, px1 + 0.26
    pr_y0, pr_y1 = py_out - 0.18, y0 + 0.06
    pr_zf, pr_zb, pr_dz = 2.64, 3.10, 0.14
    c_re, c_rp = ao_col(0.92, 0.05), ao_col(1.00, 0.0)
    pr_pts = [Vector((pr_x0, pr_y0, pr_zf)), Vector((pr_x1, pr_y0, pr_zf)), Vector((pr_x1, pr_y1, pr_zb)), Vector((pr_x0, pr_y1, pr_zb))]
    add_face(bm, uv, col, pr_pts, (0.0, -(pr_zb - pr_zf) / (pr_y1 - pr_y0), 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp], explicit_uvs=[(p.x / 2.25, (p.y - pr_y0) / 1.9) for p in pr_pts])
    add_face(bm, uv, col, (Vector((pr_x0, pr_y1, pr_zb - pr_dz)), Vector((pr_x1, pr_y1, pr_zb - pr_dz)), Vector((pr_x1, pr_y0, pr_zf - pr_dz)), Vector((pr_x0, pr_y0, pr_zf - pr_dz))), (0.0, 0.4, -1.0), MAT_TIMBER, [c_ob] * 4, "x")
    add_box(bm, uv, col, pr_x0, pr_x1, pr_y0 - 0.03, pr_y0 + 0.03, pr_zf - pr_dz, pr_zf, MAT_TIMBER, c_ob, c_ot, "x")
    for sx, nx in ((pr_x0, -1.0), (pr_x1, 1.0)):
        add_face(bm, uv, col, ((sx, pr_y0, pr_zf - pr_dz), (sx, pr_y1, pr_zb - pr_dz), (sx, pr_y1, pr_zb), (sx, pr_y0, pr_zf)), (nx, 0.0, 0.0), MAT_TIMBER, [c_ob, c_ob, c_ot, c_ot], "y")

    # 7) Living wing recessed sunlit windows with alpine-green (#3E786B) shutters
    # Front (-Y): 1 ground parlor window + 2 upper story windows with flower boxes (fully clear of eave!)
    add_window(bm, uv, col, "y", y0, -1.0, -1.55, -0.55, 1.66, 2.74, shutters=True, flower_box=False)
    add_window(bm, uv, col, "y", y0, -1.0, -4.15, -3.15, 3.44, 4.38, shutters=True, flower_box=True)
    add_window(bm, uv, col, "y", y0, -1.0, -1.65, -0.65, 3.44, 4.38, shutters=True, flower_box=True)
    # Left living gable (-X): balanced vertical stack (lower wide + upper shuttered + attic)
    add_window(bm, uv, col, "x", x0, -1.0, -0.64, 0.64, 1.66, 2.74, shutters=True, flower_box=False)
    add_window(bm, uv, col, "x", x0, -1.0, -0.58, 0.58, 3.44, 4.42, shutters=True, flower_box=False)
    add_window(bm, uv, col, "x", x0, -1.0, -0.44, 0.44, 5.26, 6.08, shutters=False, flower_box=False)
    # Rear (+Y) living wing: 1 lower + 1 upper shuttered window (fully clear of eave!)
    add_window(bm, uv, col, "y", y1, 1.0, -3.45, -2.45, 1.66, 2.74, shutters=True, flower_box=False)
    add_window(bm, uv, col, "y", y1, 1.0, -3.45, -2.45, 3.44, 4.38, shutters=True, flower_box=False)

    # 8) Joined barn wing: Big double cross-braced wooden barn doors (-Y, X = 1.25 .. 4.15)
    bx0, bx1 = 1.25, 4.15
    bxm = 0.5 * (bx0 + bx1)
    z_b0, z_b1 = 0.14, 3.48
    # Solid grounded granite threshold apron buried to Z = -1.20 m
    add_box(bm, uv, col, bx0 - 0.22, bx1 + 0.22, y0 - 0.54, y0 + 0.10, FOOT_Z0, z_b0, MAT_STONE, c_st_root, c_st_top, "x", skip_faces=("+y",))
    # Heavy outer barn door frame (jambs & deep header lintel)
    _wall_box(bm, uv, col, "y", y0, -1.0, bx0 - 0.14, bx0, 0.14, 0.18, z_b0, z_b1, MAT_TIMBER, c_ob, c_ot, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, "y", y0, -1.0, bx1, bx1 + 0.14, 0.14, 0.18, z_b0, z_b1, MAT_TIMBER, c_ob, c_ot, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, "y", y0, -1.0, bx0 - 0.22, bx1 + 0.22, 0.14, 0.22, z_b1, z_b1 + 0.20, MAT_TIMBER, c_ob, c_ot, "x")
    # Recessed double barn door leaves (vertical oak planks, separated by a crisp dark center seam)
    y_leaf = y0 - 0.03
    for idx, (lx0, lx1) in enumerate(((bx0 + 0.01, bxm - 0.025), (bxm + 0.025, bx1 - 0.01))):
        add_face(
            bm, uv, col,
            ((lx0, y_leaf, z_b0), (lx1, y_leaf, z_b0), (lx1, y_leaf, z_b1), (lx0, y_leaf, z_b1)),
            (0.0, -1.0, 0.0), MAT_TIMBER,
            [ao_col(0.78, 0.06), ao_col(0.78, 0.06), ao_col(0.90, 0.03), ao_col(0.90, 0.03)],
            grain_axis="z",
        )
        # Perimeter rails (bottom, middle, top) + bold symmetrical chevron Z-braces on each door leaf
        for rz0, rz1 in ((z_b0 + 0.04, z_b0 + 0.22), (1.74, 1.90), (z_b1 - 0.22, z_b1 - 0.04)):
            _wall_box(bm, uv, col, "y", y0, -1.0, lx0 + 0.02, lx1 - 0.02, -0.03, 0.09, rz0, rz1, MAT_TIMBER, c_ob, c_om, "x", extra_skip=("-x", "+x"))
        if idx == 0:
            add_beam(bm, uv, col, Vector((lx0 + 0.10, y0 - 0.06, z_b0 + 0.22)), Vector((lx1 - 0.10, y0 - 0.06, 1.74)), 0.15, 0.075, "xz", MAT_TIMBER, c_ob, c_om)
            add_beam(bm, uv, col, Vector((lx0 + 0.10, y0 - 0.06, z_b1 - 0.22)), Vector((lx1 - 0.10, y0 - 0.06, 1.90)), 0.15, 0.075, "xz", MAT_TIMBER, c_ob, c_om)
        else:
            add_beam(bm, uv, col, Vector((lx1 - 0.10, y0 - 0.06, z_b0 + 0.22)), Vector((lx0 + 0.10, y0 - 0.06, 1.74)), 0.15, 0.075, "xz", MAT_TIMBER, c_ob, c_om)
            add_beam(bm, uv, col, Vector((lx1 - 0.10, y0 - 0.06, z_b1 - 0.22)), Vector((lx0 + 0.10, y0 - 0.06, 1.90)), 0.15, 0.075, "xz", MAT_TIMBER, c_ob, c_om)
    # Dark center seam & forged-iron strap hinges aligned cleanly on top/bottom rails + latch bar
    _wall_box(bm, uv, col, "y", y0, -1.0, bxm - 0.025, bxm + 0.025, -0.02, 0.045, z_b0, z_b1, MAT_PLASTER, COL_INK_B, COL_INK_T, "z", extra_skip=("-z", "+z"))
    for hz in (z_b0 + 0.13, z_b1 - 0.13):
        _wall_box(bm, uv, col, "y", y0, -1.0, bx0 - 0.02, bx0 + 0.66, -0.04, 0.115, hz - 0.045, hz + 0.045, MAT_PLASTER, COL_INK_B, COL_INK_T, "x", extra_skip=("-z",))
        _wall_box(bm, uv, col, "y", y0, -1.0, bx1 - 0.66, bx1 + 0.02, -0.04, 0.115, hz - 0.045, hz + 0.045, MAT_PLASTER, COL_INK_B, COL_INK_T, "x", extra_skip=("-z",))
    _wall_box(bm, uv, col, "y", y0, -1.0, bxm - 0.28, bxm + 0.28, -0.04, 0.13, 1.77, 1.87, MAT_PLASTER, COL_INK_B, COL_INK_T, "x", extra_skip=("-z",))

    # 9) Barn gable (+X): Upper hayloft shuttered door + bold projecting ridge hoist beam & pulley
    hy0, hy1 = -0.80, 0.80
    hz0, hz1 = 4.28, 5.90
    # Recessed warm hayloft opening (deep ink interior + stacked golden hay glow at bottom)
    add_face(bm, uv, col, ((x1 + 0.025, hy0 + 0.06, hz0 + 0.50), (x1 + 0.025, hy1 - 0.06, hz0 + 0.50), (x1 + 0.025, hy1 - 0.06, hz1 - 0.04), (x1 + 0.025, hy0 + 0.06, hz1 - 0.04)), (1, 0, 0), MAT_PLASTER, [COL_INK_B, COL_INK_B, COL_INK_T, COL_INK_T])
    add_face(bm, uv, col, ((x1 + 0.032, hy0 + 0.06, hz0 + 0.02), (x1 + 0.032, hy1 - 0.06, hz0 + 0.02), (x1 + 0.032, hy1 - 0.06, hz0 + 0.54), (x1 + 0.032, hy0 + 0.06, hz0 + 0.54)), (1, 0, 0), MAT_PLASTER, [COL_HAY_B, COL_HAY_B, COL_HAY_T, COL_HAY_T])
    # Heavy hayloft door casing & projecting timber loading sill
    _wall_box(bm, uv, col, "x", x1, 1.0, hy0 - 0.11, hy0 + 0.06, 0.02, 0.15, hz0, hz1, MAT_TIMBER, c_ob, c_ot, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, "x", x1, 1.0, hy1 - 0.06, hy1 + 0.11, 0.02, 0.15, hz0, hz1, MAT_TIMBER, c_ob, c_ot, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, "x", x1, 1.0, hy0 - 0.18, hy1 + 0.18, 0.02, 0.17, hz1 - 0.02, hz1 + 0.14, MAT_TIMBER, c_ob, c_ot, "y")
    _wall_box(bm, uv, col, "x", x1, 1.0, hy0 - 0.16, hy1 + 0.16, 0.02, 0.24, hz0 - 0.12, hz0 + 0.04, MAT_TIMBER, c_ob, c_ot, "y")
    # Open flanking alpine-green hayloft shutters with forged-iron strap hinges
    sh_w = 0.68
    for sy0, sy1 in ((hy0 - 0.14 - sh_w, hy0 - 0.14), (hy1 + 0.14, hy1 + 0.14 + sh_w)):
        _wall_box(bm, uv, col, "x", x1, 1.0, sy0, sy1, 0.02, 0.08, hz0 + 0.04, hz1 - 0.04, MAT_PLASTER, COL_GREEN_B, COL_GREEN_T, "z")
        for hz_h in (hz0 + 0.34, hz1 - 0.34):
            _wall_box(bm, uv, col, "x", x1, 1.0, sy0 + 0.05, sy1 - 0.05, -0.02, 0.105, hz_h - 0.04, hz_h + 0.04, MAT_PLASTER, COL_INK_B, COL_INK_T, "y", extra_skip=("-z",))
    # Continuous exposed ridge beam protruding cleanly at -X and extending boldly as hoist beam on +X barn gable
    z_hb = z_ridge_bot - 0.28
    hx_tip = ex1 + 0.72  # +6.64 m (projects 0.72 m proud of bargeboard!)
    add_box(bm, uv, col, ex0 - 0.18, hx_tip, -0.13, 0.13, z_hb, z_hb + 0.26, MAT_TIMBER, c_ob, c_ot, "x", skip_faces=("+z",))
    add_beam(bm, uv, col, Vector((x1 + 0.02, 0.0, z_hb - 0.92)), Vector((hx_tip - 0.56, 0.0, z_hb + 0.04)), 0.14, 0.14, "xz", MAT_TIMBER, c_ob, c_ot)
    # Forged-iron pulley bracket & chunky pulley wheel hanging clearly in silhouette under hoist tip
    px_pul = hx_tip - 0.24
    add_box(bm, uv, col, px_pul - 0.045, px_pul + 0.045, -0.065, 0.065, z_hb - 0.34, z_hb + 0.02, MAT_PLASTER, COL_INK_B, COL_INK_T, "z", skip_faces=("+z",))
    add_box(bm, uv, col, px_pul - 0.18, px_pul + 0.18, -0.055, 0.055, z_hb - 0.62, z_hb - 0.26, MAT_PLASTER, COL_INK_B, COL_INK_T, "x")
    # Recessed alpine barn ventilation louver on lower +X barn gable
    add_face(bm, uv, col, ((x1 + 0.025, -0.42, 2.15), (x1 + 0.025, 0.42, 2.15), (x1 + 0.025, 0.42, 2.95), (x1 + 0.025, -0.42, 2.95)), (1, 0, 0), MAT_PLASTER, [COL_INK_B, COL_INK_B, COL_INK_T, COL_INK_T])
    _wall_box(bm, uv, col, "x", x1, 1.0, -0.50, -0.40, 0.02, 0.13, 2.12, 2.98, MAT_TIMBER, c_ob, c_ot, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, "x", x1, 1.0, 0.40, 0.50, 0.02, 0.13, 2.12, 2.98, MAT_TIMBER, c_ob, c_ot, "z", extra_skip=("-z", "+z"))
    _wall_box(bm, uv, col, "x", x1, 1.0, -0.56, 0.56, 0.02, 0.15, 2.95, 3.07, MAT_TIMBER, c_ob, c_ot, "y")
    _wall_box(bm, uv, col, "x", x1, 1.0, -0.56, 0.56, 0.02, 0.15, 2.03, 2.15, MAT_TIMBER, c_ob, c_ot, "y")

    # 10) Cozy lean-to woodpile shelter along the rear (+Y) barn wing eave (X = 0.55 .. 4.95)
    wx0, wx1 = 0.55, 4.95
    wy_out = 4.78
    z_lt_out = 2.48
    z_lt_in = 3.55
    # Grounded granite hearth pad buried to Z = -1.20 m
    add_box(bm, uv, col, wx0 - 0.08, wx1 + 0.08, y1 - 0.08, wy_out + 0.08, FOOT_Z0, 0.12, MAT_STONE, c_st_root, c_st_top, "x", skip_faces=("-y",))
    # 3 stout oak shelter posts + top header beam + knee braces
    for post_x in (wx0 + 0.12, 0.5 * (wx0 + wx1), wx1 - 0.12):
        add_box(bm, uv, col, post_x - 0.085, post_x + 0.085, wy_out - 0.16, wy_out + 0.01, 0.12, z_lt_out, MAT_TIMBER, c_ob, c_ot, "z", skip_faces=("-z", "+z"))
    add_box(bm, uv, col, wx0 - 0.06, wx1 + 0.06, wy_out - 0.18, wy_out + 0.02, z_lt_out - 0.02, z_lt_out + 0.15, MAT_TIMBER, c_ob, c_ot, "x")
    add_beam(bm, uv, col, Vector((wx0 + 0.12, wy_out - 0.08, z_lt_out - 0.50)), Vector((wx0 + 0.58, wy_out - 0.08, z_lt_out - 0.02)), 0.11, 0.11, "xz", MAT_TIMBER, c_ob, c_ot)
    add_beam(bm, uv, col, Vector((wx1 - 0.12, wy_out - 0.08, z_lt_out - 0.50)), Vector((wx1 - 0.58, wy_out - 0.08, z_lt_out - 0.02)), 0.11, 0.11, "xz", MAT_TIMBER, c_ob, c_ot)
    # Warm terracotta lean-to shed roof tucked beneath the main +Y eave
    lr_x0, lr_x1 = wx0 - 0.22, wx1 + 0.22
    lr_y0, lr_y1 = y1 - 0.04, wy_out + 0.18
    lr_dz = 0.16
    lr_pts = [Vector((lr_x1, lr_y1, z_lt_out + 0.12)), Vector((lr_x0, lr_y1, z_lt_out + 0.12)), Vector((lr_x0, lr_y0, z_lt_in)), Vector((lr_x1, lr_y0, z_lt_in))]
    add_face(bm, uv, col, lr_pts, (0.0, (z_lt_in - z_lt_out) / (lr_y1 - lr_y0), 1.0), MAT_ROOF, [c_re, c_re, c_rp, c_rp], explicit_uvs=[(p.x / 2.25, (lr_y1 - p.y) / 1.9) for p in lr_pts])
    add_face(bm, uv, col, (Vector((lr_x0, lr_y1, z_lt_out + 0.12 - lr_dz)), Vector((lr_x1, lr_y1, z_lt_out + 0.12 - lr_dz)), Vector((lr_x1, lr_y0, z_lt_in - lr_dz)), Vector((lr_x0, lr_y0, z_lt_in - lr_dz))), (0.0, -0.5, -1.0), MAT_TIMBER, [c_ob] * 4, "x")
    add_box(bm, uv, col, lr_x0, lr_x1, lr_y1 - 0.03, lr_y1 + 0.03, z_lt_out + 0.12 - lr_dz, z_lt_out + 0.12, MAT_TIMBER, c_ob, c_ot, "x", skip_faces=("+z",))
    for sx, nx in ((lr_x0, -1.0), (lr_x1, 1.0)):
        add_face(bm, uv, col, ((sx, lr_y0, z_lt_in - lr_dz), (sx, lr_y1, z_lt_out + 0.12 - lr_dz), (sx, lr_y1, z_lt_out + 0.12), (sx, lr_y0, z_lt_in)), (nx, 0.0, 0.0), MAT_TIMBER, [c_ob, c_ob, c_ot, c_ot], "y")
    # Stacked split-firewood woodpile: dark shadow core + staggered individual oak logs with bright cut ends!
    for bay_idx, (bay_x0, bay_x1, rows) in enumerate((
        (wx0 + 0.24, 0.5 * (wx0 + wx1) - 0.12, ((0.12, 0.56, 3), (0.58, 1.02, 3), (1.04, 1.46, 2))),
        (0.5 * (wx0 + wx1) + 0.12, wx1 - 0.24, ((0.12, 0.54, 3), (0.56, 0.98, 2))),
    )):
        top_z = rows[-1][1]
        # Dark recessed interior timber woodpile core
        add_box(bm, uv, col, bay_x0, bay_x1, y1 + 0.04, wy_out - 0.30, 0.12, top_z - 0.04, MAT_TIMBER, ao_col(0.68, 0.08), ao_col(0.84, 0.04), "y", skip_faces=("-y", "-z"))
        # Individual staggered firewood log bundles protruding cleanly with bright cut end-grain faces!
        for r_idx, (rz0, rz1, n_logs) in enumerate(rows):
            inset = 0.03 if n_logs == 3 else 0.18
            span = (bay_x1 - bay_x0) - 2.0 * inset
            step = span / n_logs
            for li in range(n_logs):
                lx0 = bay_x0 + inset + li * step + 0.025
                lx1 = bay_x0 + inset + (li + 1) * step - 0.025
                y_tip = wy_out - 0.20 + 0.06 * ((li + r_idx + bay_idx) % 2)
                # Bark body protruding forward out of the stack
                add_box(bm, uv, col, lx0, lx1, wy_out - 0.32, y_tip, rz0, rz1, MAT_TIMBER, ao_col(0.76, 0.06), ao_col(0.92, 0.02), "y", skip_faces=("-y", "+y", "-z"))
                # Bright split-wood cut end face on +Y
                end_col = COL_LOG_END if (li + r_idx) % 2 == 0 else COL_LOG_DARK
                add_face(
                    bm, uv, col,
                    ((lx1, y_tip, rz0), (lx0, y_tip, rz0), (lx0, y_tip, rz1), (lx1, y_tip, rz1)),
                    (0.0, 1.0, 0.0), MAT_PLASTER, [end_col] * 4,
                )

    # 11) Stout corbelled granite chimney rising proudly near living wing ridge to Z = 8.80 m
    add_chimney(bm, uv, col, cx=-2.45, cy=0.72, z_base=6.45, z_top=8.80, w=0.90)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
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
        if "plaster" in raw:
            name = "farmhouse_plaster.png"
        elif "timber" in raw:
            name = "farmhouse_timber.png"
        elif "roof" in raw:
            name = "farmhouse_roof.png"
        else:
            name = "farmhouse_stone.png"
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

    for mat in doc.get("materials", []):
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
    assert 8.3 <= maxs[1] <= 9.3, f"above-ground height max Y={maxs[1]} outside [8.3, 9.3]"
    assert 900 <= total_tris <= 1600, f"tris={total_tris} outside 900..1600"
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
    check_dir("living_front", "Plaster", lambda c: c[0] < 0.2 and 1.6 < c[1] < 4.7 and abs(c[2] - 3.70) < 0.015, axis=2, sign=1.0)
    check_dir("living_back", "Plaster", lambda c: c[0] < 0.2 and 1.6 < c[1] < 4.7 and abs(c[2] + 3.70) < 0.015, axis=2, sign=-1.0)
    check_dir("living_left", "Plaster", lambda c: 1.6 < c[1] < 4.7 and abs(c[0] + 5.20) < 0.015, axis=0, sign=-1.0)
    check_dir("barn_front", "Timber", lambda c: c[0] > 0.4 and 1.2 < c[1] < 4.7 and abs(c[2] - 3.70) < 0.015, axis=2, sign=1.0)
    check_dir("barn_back", "Timber", lambda c: c[0] > 0.4 and 1.2 < c[1] < 4.7 and abs(c[2] + 3.70) < 0.015, axis=2, sign=-1.0)
    check_dir("barn_right", "Timber", lambda c: 1.2 < c[1] < 4.7 and abs(c[0] - 5.20) < 0.015, axis=0, sign=1.0)
    check_dir("roof_up", "Roof", lambda c: c[1] > 4.2, axis=1, sign=1.0)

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


def render_preview(farmhouse: bpy.types.Object) -> None:
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    # Left: Front 3/4 (yaw=-36 deg -> -Y front facade + +X barn gable w/ hayloft & hoist beam)
    # Right: Rear 3/4 (yaw=+144 deg -> +Y rear facade w/ woodpile lean-to + -X living gable & chimney)
    created = []
    for x_pos, yaw_deg, name in ((-8.2, -36.0, "farm_front34"), (8.2, 144.0, "farm_rear34")):
        dup = farmhouse.copy()
        dup.name = name
        dup.location = (x_pos, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    # Translucent alpine meadow ground plane at Z = 0.0 m + crisp datum line
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gp = bpy.context.active_object
    gp.scale = (36.0, 18.0, 1.0)
    gp.data.materials.append(_make_simple_mat("MeadowDatum", (0.28, 0.42, 0.22, 1.0), alpha=0.45))
    created.append(gp)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -8.95, 0.0))
    dl = bpy.context.active_object
    dl.scale = (36.0, 0.06, 0.06)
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
    width = span.x * 1.08
    height = span.z * 1.32
    if width * scene.render.resolution_y / scene.render.resolution_x < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 180.0
    _aim_camera(cam, centre + Vector((0.0, -(span.y * 0.5 + 38.0), span.z * 0.72)), centre + Vector((0.0, 0.0, 0.2)))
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

    farmhouse = build_farmhouse(mats)
    gltf_path = export_gltf(farmhouse)
    info = verify_gltf(gltf_path)
    print(
        f"VERIFIED {ASSET_ID}: tris={info['triangles']} mats={info['material_count']} "
        f"above_ground_m={info['above_ground_m']} aabb_min={info['aabb_min_m']} "
        f"aabb_size={info['aabb_size_m']} footprint_r={info['footprint_radius_m']} "
        f"c0=[{info['c0_min']}, {info['c0_max']}]"
    )

    render_preview(farmhouse)

    manifest_entry = {
        "id": ASSET_ID,
        "pack": "penguin-pass",
        "kind": "building",
        "path": f"res://assets/penguin-pass/models/{ASSET_ID}.gltf",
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
            "Combined alpine farmhouse & hayloft barn (~12.5 x 9.5 m, ~8.8 m above ground) "
            "with battered granite foundation buried to glTF Y = -1.20 m, cream plaster living "
            "wing with oak framing, alpine-green shuttered windows, flower boxes, timber entry "
            "porch & granite chimney, joined horizontal-plank barn wing with big double "
            "cross-braced barn doors, shuttered upper hayloft & projecting ridge hoist beam, "
            "rear lean-to woodpile shelter, and deeply overhanging warm terracotta tile roof. "
            "Keep lift_m = 0.0."
        ),
    }
    print("\n--- MANIFEST ENTRY ---")
    print(json.dumps(manifest_entry, indent=2))
    print("PP_FARMHOUSE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
