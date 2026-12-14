# SPDX-License-Identifier: CC0-1.0
"""Run-down dry stone farmstead well with crooked timber roof (`pp_abandoned_well`).

Stage 3 High-Detail Craftsmanship — Lonely Road abandoned farmstead centerpiece:
Standalone weathered dry-stone well (~2.4 x 2.4 m stepped stone apron footprint,
~3.57 m above-ground height to sagging roof ridge, front facing Blender -Y / glTF +Z).

Craftsmanship & abandonment features:
1. Buried battered octagonal stone apron with continuous perimeter arc-length UVs
   extending down to Blender Z = -1.20 m (glTF Y = -1.20 m) so it never floats on
   slopes (`origin_at_base: false`, `lift_m: 0.0`).
2. Crumbling circular battered fieldstone wellhead (~1.55 m outer diameter,
   ~0.94 m tall) in weathered warm grey-taupe dry-stacked stone
   (`abandoned_well_stone.png`), with 3 missing/broken rim capstones, tilted
   neighbouring coping stones, fallen rim stones, and a broken plank shard on the apron.
3. Deep dry shadowed well shaft (solid enclosed dark interior stone shaft walls
   and dry rubble bottom recessed ~0.76 m inside, cool dark slate AO >= 0.58
   sRGB / >= 0.29 linear, zero water, zero back-face sky voids) with 2 rough
   weathered planks fastened crookedly across intact rim capstones by proud 3D
   rusted iron spikes.
4. Crooked leaning timber canopy roof: two sun-bleached weathered timber posts
   (`abandoned_well_wood.png`, right post tilting ~5.5 deg outward), projecting
   wooden through-pegs at knee-brace & tie-beam joinery, chamfered exposed rafter
   tails, sagging gable cedar-shake roof (`abandoned_well_roof.png`) with broken
   front-right shingles exposing bare rafters/laths, flush loose shakes, and
   dislodged/missing ridge-cap shingles along the sagging ridge pole.
5. Hero rusted-iron crank windlass assembly: forged iron U-strap bearing brackets
   with square bolt heads, 10-tooth rusted-iron ratchet gear & drop pawl, smooth
   baluster-turned wooden crank grip, sculpted spiral coiled hemp rope with a
   dangling frayed tail & rusted-iron S-hook hanging into the dry well mouth, plus
   a tipped coopered wooden bucket with beveled staves, cracked rim notch, riveted
   3D iron hoops, bent bail ears, and flopped iron handle on the front-left apron.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_abandoned_well.py"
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

ASSET_ID = "pp_abandoned_well"

# Material slot indices
MAT_STONE = 0
MAT_WOOD = 1
MAT_ROOF = 2

# Grounding datum (Blender Z -> glTF Y)
FOOT_Z0 = -1.20
APRON_TOP_Z = 0.14

# Wellhead geometry constants
WELL_OUT_BOT_R = 0.79
WELL_OUT_TOP_R = 0.73
WELL_IN_R = 0.52
WELL_RIM_Z = 0.84
WELL_CAP_TOP_Z = 0.94
WELL_FLOOR_Z = 0.08

# World-aligned stone course scale
STONE_BLOCK_W = 0.40
STONE_BLOCK_H = 0.24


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
    r = clamp01(v - cool * 0.045 + warm * 0.040)
    g = clamp01(v - cool * 0.015 + warm * 0.014)
    b = clamp01(v + cool * 0.045 - warm * 0.035)
    return (max(0.58, r), max(0.58, g), max(0.58, b), 1.0)


# Shared travel-poster AO & accent tints (all channels >= 0.58 sRGB -> >= 0.29 linear)
COL_SHAFT_BOT = ao_col(0.59, cool=0.22)
COL_SHAFT_MID = ao_col(0.68, cool=0.16)
COL_SHAFT_TOP = ao_col(0.80, cool=0.09)
COL_IRON_DARK = (0.64, 0.58, 0.58, 1.0)
COL_IRON_RUST = (0.76, 0.62, 0.58, 1.0)
COL_ROPE_B = ao_col(0.88, warm=0.18)
COL_ROPE_T = ao_col(0.98, warm=0.14)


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
    """Generate three 512x512 seamless matte painterly textures (`abandoned_well_*.png`)."""

    # 1) abandoned_well_stone.png — Weathered warm grey-taupe dry-stacked fieldstone
    base_stone = hex_srgb(0x8E877A)
    row_cuts = (
        (0.00, 0.23, 0.51, 0.78, 1.00),
        (0.00, 0.18, 0.44, 0.70, 1.00),
        (0.00, 0.28, 0.57, 0.83, 1.00),
        (0.00, 0.15, 0.40, 0.68, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        wob_v = (_fbm(u, v, 4, 4, 2, 4.3) - 0.5) * 0.026
        wob_u = (_fbm(u, v, 4, 4, 2, 9.1) - 0.5) * 0.022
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

        h_blk = _hash2(col, row, 3.7)
        h_warm = _hash2(col + 19, row + 7, 6.2)
        h_lichen = _hash2(col + 31, row + 11, 11.4)

        tone = 0.82 + 0.30 * h_blk
        warm = (h_warm - 0.5) * 0.060

        n_broad = _fbm(u, v, 5, 5, 3, 14.2)
        n_facet = _fbm(u, v, 10, 10, 2, 27.6)
        grain = 0.90 + 0.15 * n_broad + 0.04 * (n_facet - 0.5)

        bevel = (
            1.0
            + 0.080 * clamp01((v_loc - 0.78) / 0.16)
            - 0.085 * clamp01((0.18 - v_loc) / 0.13)
        )

        edge_v = min(v_loc, 1.0 - v_loc)
        edge_u = min(uu - u0, u1 - uu) * rows
        mortar_w = 0.074
        m_fac = min(clamp01(edge_v / mortar_w), clamp01(edge_u / mortar_w))
        m_smooth = m_fac * m_fac * (3.0 - 2.0 * m_fac)

        sr = (base_stone[0] + warm) * tone * grain * bevel
        sg = (base_stone[1] + warm * 0.55) * tone * grain * bevel
        sb = (base_stone[2] - warm * 0.38) * tone * grain * bevel

        # Subtle sage-ochre prairie lichen patina on weathered stones
        if h_lichen > 0.68 and n_broad > 0.52:
            lm = clamp01((n_broad - 0.52) * 1.45) * 0.25
            sr = sr * (1.0 - lm) + 0.50 * lm
            sg = sg * (1.0 - lm) + 0.53 * lm
            sb = sb * (1.0 - lm) + 0.40 * lm

        # Deep dry-stacked shadow joint / dusty prairie earth mortar
        mr, mg, mb = 0.35, 0.33, 0.30
        r = mr + (sr - mr) * m_smooth
        g = mg + (sg - mg) * m_smooth
        b = mb + (sb - mb) * m_smooth

        lum = srgb_lum((r, g, b))
        if lum < 0.21:
            boost = 0.21 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (min(0.84, r), min(0.82, g), min(0.79, b))

    # 2) abandoned_well_wood.png — Sun-bleached weathered silver-tan prairie timber
    base_wood = hex_srgb(0x98856C)
    silver_wood = hex_srgb(0x8E8E87)

    def wood_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 4
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 5, 6.3)
        h2 = _hash2(plank + 17, 13, 9.7)

        silv = 0.18 + 0.46 * h2
        br = base_wood[0] * (1.0 - silv) + silver_wood[0] * silv
        bg = base_wood[1] * (1.0 - silv) + silver_wood[1] * silv
        bb = base_wood[2] * (1.0 - silv) + silver_wood[2] * silv

        tone = 0.85 + 0.24 * h1
        u_warp = (u + (_fbm(u, v, 4, 2, 2, 19.3) - 0.5) * 0.045) % 1.0
        fib_broad = _fbm(u_warp, v, 10, 2, 3, 25.1)
        fib_fine = _fbm(u_warp, v, 24, 4, 2, 37.9)
        grain = 0.86 + 0.19 * fib_broad + 0.06 * (fib_fine - 0.5)

        edge = min(u_loc, 1.0 - u_loc)
        seam = 0.72 + 0.28 * clamp01(edge / 0.056)

        weather = 0.93 + 0.07 * math.sin(v * 2.0 * math.pi + h1 * 5.0)
        scale = tone * grain * seam * weather
        r, g, b = br * scale, bg * scale, bb * scale

        lum = srgb_lum((r, g, b))
        if lum < 0.21:
            boost = 0.21 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (min(0.84, r), min(0.82, g), min(0.78, b))

    # 3) abandoned_well_roof.png — Weathered split cedar-shake roof shingles
    #    Deep warm weathered cedar-umber bleaching to silvered-taupe cedar,
    #    contrasting cleanly against paler stone & sun-bleached posts.
    cedar_warm = hex_srgb(0x6D5240)
    cedar_aged = hex_srgb(0x6B6860)
    cedar_moss = hex_srgb(0x555E4B)

    def roof_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 6
        cols = 7
        row = int(v * rows) % rows
        v_loc = (v * rows) % 1.0
        u_shift = (u + (0.47 / cols if row % 2 == 1 else 0.0)) % 1.0
        col = int(u_shift * cols) % cols
        u_loc = (u_shift * cols) % 1.0

        h_tone = _hash2(col, row, 15.1)
        h_age = _hash2(col + 23, row + 9, 29.3)
        h_moss = _hash2(col + 41, row + 17, 43.7)

        # Mix warm weathered cedar and silver-taupe sun-bleached shakes
        age_m = 0.15 + 0.55 * h_age
        br = cedar_warm[0] * (1.0 - age_m) + cedar_aged[0] * age_m
        bg = cedar_warm[1] * (1.0 - age_m) + cedar_aged[1] * age_m
        bb = cedar_warm[2] * (1.0 - age_m) + cedar_aged[2] * age_m

        # Vertical split-shake grain
        u_w = (u + (_fbm(u, v, 4, 2, 2, 51.2) - 0.5) * 0.028) % 1.0
        fib = _fbm(u_w, v, 18, 3, 2, 63.4)
        n_moss = _fbm(u, v, 5, 5, 2, 77.1)

        # Subtle olive-moss weathering near bottom lap of older shakes
        if h_moss > 0.58 and n_moss > 0.48:
            mm = clamp01((n_moss - 0.48) * 1.6) * clamp01((0.55 - v_loc) / 0.45) * 0.38
            br = br * (1.0 - mm) + cedar_moss[0] * mm
            bg = bg * (1.0 - mm) + cedar_moss[1] * mm
            bb = bb * (1.0 - mm) + cedar_moss[2] * mm

        tone = 0.84 + 0.28 * h_tone
        grain = 0.89 + 0.18 * fib

        # Crisp shingle course butt-edge shadow (at v_loc near 0) and sunlit lip
        if v_loc < 0.09:
            lap_shade = 0.66 + 0.34 * (v_loc / 0.09)
        elif v_loc < 0.18:
            lap_shade = 1.08 - 0.08 * ((v_loc - 0.09) / 0.09)
        else:
            lap_shade = 1.0 - 0.08 * ((v_loc - 0.18) / 0.82)

        # Vertical split-shake gap between neighbouring shingles
        edge_u = min(u_loc, 1.0 - u_loc)
        gap_shade = 0.68 + 0.32 * clamp01(edge_u / 0.065)

        scale = tone * grain * lap_shade * gap_shade
        r, g, b = br * scale, bg * scale, bb * scale

        lum = srgb_lum((r, g, b))
        if lum < 0.20:
            boost = 0.20 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (min(0.80, r), min(0.76, g), min(0.72, b))

    return {
        "stone": _paint_png("abandoned_well_stone.png", 512, stone_px),
        "wood": _paint_png("abandoned_well_wood.png", 512, wood_px),
        "roof": _paint_png("abandoned_well_roof.png", 512, roof_px),
    }


# ---------------------------------------------------------------------------
# Outward-wound BMesh geometry helpers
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
    return (across / 0.95, along / 1.65)


def _roof_uv(p: Vector, n: Vector) -> tuple[float, float]:
    # Shingle courses step along slope (Y/Z) and tile cleanly along X
    return (p.x / 1.50, (abs(p.y) + p.z) / 1.45)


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
    xform=None,
    smooth: bool = True,
) -> None:
    """Create one outward-facing polygon; reverses winding if dot(n, expected) < 0."""
    raw_pts = [Vector(c) for c in corners]
    pts = [xform(p) for p in raw_pts] if xform is not None else list(raw_pts)

    exp = Vector(expected_normal)
    exp = exp.normalized() if exp.length > 1e-8 else Vector((0.0, 0.0, 1.0))

    cols = list(colors) if colors is not None else [(1.0, 1.0, 1.0, 1.0)] * len(pts)
    uvs = list(explicit_uvs) if explicit_uvs is not None else None

    if _face_normal(pts).dot(exp) < 0.0:
        pts.reverse()
        raw_pts.reverse()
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

    for idx, (loop, rp) in enumerate(zip(face.loops, raw_pts)):
        if uvs is not None:
            loop[uv_layer].uv = uvs[idx]
        elif material == MAT_STONE:
            loop[uv_layer].uv = _stone_uv(rp, n)
        elif material == MAT_ROOF:
            loop[uv_layer].uv = _roof_uv(rp, n)
        else:
            loop[uv_layer].uv = _wood_uv(rp, n, grain_axis)
        loop[col_layer] = cols[idx]


def add_transformed_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    sx: float,
    sy: float,
    sz: float,
    mat4: Matrix,
    material: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    grain_axis: str = "z",
    explicit_uv_box: tuple[float, float, float, float] | None = None,
) -> None:
    """Outward-wound box centered at origin with dimensions (sx, sy, sz), transformed by mat4."""
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    c000 = Vector((-hx, -hy, -hz))
    c100 = Vector((hx, -hy, -hz))
    c110 = Vector((hx, hy, -hz))
    c010 = Vector((-hx, hy, -hz))
    c001 = Vector((-hx, -hy, hz))
    c101 = Vector((hx, -hy, hz))
    c111 = Vector((hx, hy, hz))
    c011 = Vector((-hx, hy, hz))

    rot = mat4.to_3x3()
    euv = None
    if explicit_uv_box is not None:
        u0, v0, u1, v1 = explicit_uv_box
        euv = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]

    faces = (
        ((c000, c100, c101, c001), Vector((0, -1, 0)), [col_bot, col_bot, col_top, col_top]),
        ((c100, c110, c111, c101), Vector((1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ((c110, c010, c011, c111), Vector((0, 1, 0)), [col_bot, col_bot, col_top, col_top]),
        ((c010, c000, c001, c011), Vector((-1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ((c001, c101, c111, c011), Vector((0, 0, 1)), [col_top] * 4),
        ((c000, c010, c110, c100), Vector((0, 0, -1)), [col_bot] * 4),
    )
    for pts_local, n_local, cols in faces:
        pts_w = [mat4 @ p for p in pts_local]
        n_w = (rot @ n_local).normalized()
        add_face(
            bm,
            uv_layer,
            col_layer,
            pts_w,
            n_w,
            material,
            colors=cols,
            grain_axis=grain_axis,
            explicit_uvs=euv,
        )


def add_beam_between(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    width: float,
    depth: float,
    material: int,
    col_0: tuple[float, float, float, float],
    col_1: tuple[float, float, float, float],
    up_hint: Vector = Vector((0.0, 0.0, 1.0)),
    explicit_uv_box: tuple[float, float, float, float] | None = None,
) -> None:
    """Outward-wound rectangular timber beam / iron bar spanning cleanly from p0 to p1."""
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    z_dir = axis / length
    ref = up_hint if abs(z_dir.dot(up_hint.normalized())) < 0.94 else Vector((0.0, 1.0, 0.0))
    x_dir = ref.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()

    mid = (p0 + p1) * 0.5
    rot = Matrix((x_dir, y_dir, z_dir)).transposed().to_4x4()
    mat4 = Matrix.Translation(mid) @ rot

    # Choose world grain axis closest to beam direction
    ax, ay, az = abs(z_dir.x), abs(z_dir.y), abs(z_dir.z)
    grain = "z" if (az >= ax and az >= ay) else ("x" if ax >= ay else "y")
    add_transformed_box(
        bm,
        uv_layer,
        col_layer,
        width,
        depth,
        length,
        mat4,
        material,
        col_0,
        col_1,
        grain_axis=grain,
        explicit_uv_box=explicit_uv_box,
    )


def add_cylinder_between(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    r0: float,
    r1: float,
    segs: int,
    material: int,
    col_0: tuple[float, float, float, float],
    col_1: tuple[float, float, float, float],
    cap_0: bool = True,
    cap_1: bool = True,
    explicit_uv_box: tuple[float, float, float, float] | None = None,
) -> None:
    """Smooth-shaded tapered cylinder spanning cleanly from p0 to p1."""
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    z_dir = axis / length
    ref = Vector((0.0, 0.0, 1.0)) if abs(z_dir.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    x_dir = ref.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()

    ring0 = []
    ring1 = []
    for i in range(segs):
        ang = i * 2.0 * math.pi / segs
        ca, sa = math.cos(ang), math.sin(ang)
        radial = x_dir * ca + y_dir * sa
        ring0.append(p0 + radial * r0)
        ring1.append(p1 + radial * r1)

    for i in range(segs):
        j = (i + 1) % segs
        ang_mid = (i + 0.5) * 2.0 * math.pi / segs
        out_n = (x_dir * math.cos(ang_mid) + y_dir * math.sin(ang_mid)).normalized()
        if explicit_uv_box is not None:
            u0, v0, u1, v1 = explicit_uv_box
            euv = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
        else:
            u_a = (i / segs) * 2.0
            u_b = ((i + 1) / segs) * 2.0
            v_len = length / 1.20
            euv = [(u_a, 0.0), (u_b, 0.0), (u_b, v_len), (u_a, v_len)]
        add_face(
            bm,
            uv_layer,
            col_layer,
            (ring0[i], ring0[j], ring1[j], ring1[i]),
            out_n,
            material,
            colors=[col_0, col_0, col_1, col_1],
            explicit_uvs=euv,
            smooth=True,
        )

    if cap_0:
        if explicit_uv_box is not None:
            u0, v0, u1, v1 = explicit_uv_box
            euv0 = [
                (0.5 * (u0 + u1) + 0.4 * (u1 - u0) * math.cos(i * 2.0 * math.pi / segs),
                 0.5 * (v0 + v1) + 0.4 * (v1 - v0) * math.sin(i * 2.0 * math.pi / segs))
                for i in range(segs)
            ]
        else:
            euv0 = None
        add_face(
            bm,
            uv_layer,
            col_layer,
            list(reversed(ring0)),
            -z_dir,
            material,
            colors=[col_0] * segs,
            explicit_uvs=euv0,
            smooth=False,
        )
    if cap_1:
        if explicit_uv_box is not None:
            u0, v0, u1, v1 = explicit_uv_box
            euv1 = [
                (0.5 * (u0 + u1) + 0.4 * (u1 - u0) * math.cos(i * 2.0 * math.pi / segs),
                 0.5 * (v0 + v1) + 0.4 * (v1 - v0) * math.sin(i * 2.0 * math.pi / segs))
                for i in range(segs)
            ]
        else:
            euv1 = None
        add_face(
            bm,
            uv_layer,
            col_layer,
            ring1,
            z_dir,
            material,
            colors=[col_1] * segs,
            explicit_uvs=euv1,
            smooth=False,
        )


def add_faceted_stone(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    rx: float,
    ry: float,
    rz: float,
    yaw_deg: float,
    pitch_deg: float,
    seed: float,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
) -> None:
    """Chunky faceted prairie fieldstone block / broken capstone wedge."""
    segs = 7
    rot = Matrix.Rotation(math.radians(yaw_deg), 4, "Z") @ Matrix.Rotation(
        math.radians(pitch_deg), 4, "X"
    )
    xform = Matrix.Translation(center) @ rot

    bot_ring = []
    mid_ring = []
    top_ring = []
    for i in range(segs):
        ang = i * 2.0 * math.pi / segs
        jitter = 0.84 + 0.28 * _hash2(i, int(seed * 10), seed)
        ca, sa = math.cos(ang), math.sin(ang)
        bot_ring.append(xform @ Vector((ca * rx * 0.92 * jitter, sa * ry * 0.92 * jitter, -rz * 0.50)))
        mid_ring.append(xform @ Vector((ca * rx * 1.05 * jitter, sa * ry * 1.05 * jitter, rz * 0.08)))
        top_ring.append(xform @ Vector((ca * rx * 0.72 * jitter, sa * ry * 0.72 * jitter, rz * 0.52)))

    col_mid = (
        0.5 * (col_bot[0] + col_top[0]),
        0.5 * (col_bot[1] + col_top[1]),
        0.5 * (col_bot[2] + col_top[2]),
        1.0,
    )
    for i in range(segs):
        j = (i + 1) % segs
        n_lo = ((mid_ring[i] + mid_ring[j]) * 0.5 - center).normalized()
        add_face(
            bm, uv_layer, col_layer,
            (bot_ring[i], bot_ring[j], mid_ring[j], mid_ring[i]),
            n_lo, MAT_STONE, colors=[col_bot, col_bot, col_mid, col_mid],
        )
        n_hi = ((top_ring[i] + top_ring[j] + mid_ring[i] + mid_ring[j]) * 0.25 - center).normalized()
        add_face(
            bm, uv_layer, col_layer,
            (mid_ring[i], mid_ring[j], top_ring[j], top_ring[i]),
            n_hi, MAT_STONE, colors=[col_mid, col_mid, col_top, col_top],
        )

    up_n = (rot.to_3x3() @ Vector((0, 0, 1))).normalized()
    add_face(bm, uv_layer, col_layer, top_ring, up_n, MAT_STONE, colors=[col_top] * segs)
    add_face(bm, uv_layer, col_layer, list(reversed(bot_ring)), -up_n, MAT_STONE, colors=[col_bot] * segs)


def add_tube_path(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: list[Vector],
    radii: float | list[float],
    segs: int,
    material: int,
    col_start: tuple[float, float, float, float],
    col_end: tuple[float, float, float, float],
    cap_start: bool = True,
    cap_end: bool = True,
    explicit_uv_box: tuple[float, float, float, float] | None = None,
) -> None:
    """Smooth-shaded swept tube along a 3D polyline using parallel-transport framing."""
    n_pts = len(pts)
    if n_pts < 2:
        return
    r_list = [radii] * n_pts if isinstance(radii, (int, float)) else list(radii)

    tangents = []
    for i in range(n_pts):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n_pts - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        tangents.append(t.normalized() if t.length > 1e-6 else Vector((0.0, 0.0, 1.0)))

    # Initial orthonormal frame perpendicular to tangents[0]
    t0 = tangents[0]
    ref = Vector((0.0, 0.0, 1.0)) if abs(t0.z) < 0.90 else Vector((1.0, 0.0, 0.0))
    u_vec = ref.cross(t0).normalized()
    v_vec = t0.cross(u_vec).normalized()

    rings: list[list[Vector]] = []
    frames: list[tuple[Vector, Vector]] = []
    s_acc = [0.0]

    for i in range(n_pts):
        if i > 0:
            s_acc.append(s_acc[-1] + (pts[i] - pts[i - 1]).length)
            ti = tangents[i]
            # Parallel-transport u_vec onto plane perpendicular to ti
            u_proj = u_vec - ti * u_vec.dot(ti)
            if u_proj.length > 1e-6:
                u_vec = u_proj.normalized()
            else:
                ref_i = Vector((0.0, 0.0, 1.0)) if abs(ti.z) < 0.90 else Vector((1.0, 0.0, 0.0))
                u_vec = ref_i.cross(ti).normalized()
            v_vec = ti.cross(u_vec).normalized()
        frames.append((u_vec.copy(), v_vec.copy()))
        r_i = r_list[i]
        ring = []
        for k in range(segs):
            ang = k * 2.0 * math.pi / segs
            radial = u_vec * math.cos(ang) + v_vec * math.sin(ang)
            ring.append(pts[i] + radial * r_i)
        rings.append(ring)

    def _lerp_c(t: float) -> tuple[float, float, float, float]:
        return (
            col_start[0] * (1.0 - t) + col_end[0] * t,
            col_start[1] * (1.0 - t) + col_end[1] * t,
            col_start[2] * (1.0 - t) + col_end[2] * t,
            1.0,
        )

    for i in range(n_pts - 1):
        c0 = _lerp_c(i / (n_pts - 1))
        c1 = _lerp_c((i + 1) / (n_pts - 1))
        u_a, v_a = frames[i]
        u_b, v_b = frames[i + 1]
        for k in range(segs):
            kn = (k + 1) % segs
            ang_m = (k + 0.5) * 2.0 * math.pi / segs
            n_m = (
                (u_a + u_b) * math.cos(ang_m) + (v_a + v_b) * math.sin(ang_m)
            ).normalized()
            if explicit_uv_box is not None:
                eu0, ev0, eu1, ev1 = explicit_uv_box
                euv = [(eu0, ev0), (eu1, ev0), (eu1, ev1), (eu0, ev1)]
            else:
                ua = (k / segs) * 1.5
                ub = ((k + 1) / segs) * 1.5
                va = s_acc[i] / 0.45
                vb = s_acc[i + 1] / 0.45
                euv = [(ua, va), (ub, va), (ub, vb), (ua, vb)]
            add_face(
                bm, uv_layer, col_layer,
                (rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]),
                n_m, material,
                colors=[c0, c0, c1, c1],
                explicit_uvs=euv,
                smooth=True,
            )

    if cap_start:
        euv0 = None
        if explicit_uv_box is not None:
            eu0, ev0, eu1, ev1 = explicit_uv_box
            euv0 = [(0.5 * (eu0 + eu1), 0.5 * (ev0 + ev1))] * segs
        add_face(
            bm, uv_layer, col_layer,
            list(reversed(rings[0])), -tangents[0], material,
            colors=[col_start] * segs, explicit_uvs=euv0, smooth=False,
        )
    if cap_end:
        euv1 = None
        if explicit_uv_box is not None:
            eu0, ev0, eu1, ev1 = explicit_uv_box
            euv1 = [(0.5 * (eu0 + eu1), 0.5 * (ev0 + ev1))] * segs
        add_face(
            bm, uv_layer, col_layer,
            rings[-1], tangents[-1], material,
            colors=[col_end] * segs, explicit_uvs=euv1, smooth=False,
        )


# ---------------------------------------------------------------------------
# Well architecture builders
# ---------------------------------------------------------------------------


def _apron_perimeter_point(theta: float, half_extent: float, chamfer: float) -> tuple[float, float]:
    """Point on a chamfered square (octagonal prairie stone apron) at angle theta."""
    ca, sa = math.cos(theta), math.sin(theta)
    ax, ay = abs(ca), abs(sa)
    # Intersect ray (ca, sa) with |x| <= H, |y| <= H, |x| + |y| <= 2H - chamfer
    t_box = half_extent / max(ax, ay, 1e-6)
    t_diag = (2.0 * half_extent - chamfer) / max(ax + ay, 1e-6)
    t = min(t_box, t_diag)
    return (ca * t, sa * t)


def build_apron_and_wellhead(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Build:
    - Buried battered chamfered-square stone apron down to Z = -1.20 m (~2.4 x 2.4 m footprint)
    - Crumbling circular battered fieldstone wellhead (~1.55 m outer dia, ~0.94 m tall)
    - Deep enclosed dry shadowed stone shaft recessed ~0.76 m with dry rubble floor
    - Rim capstones with 3 missing/broken gaps + fallen stones resting on the apron
    """
    n_seg = 16
    thetas = [i * 2.0 * math.pi / n_seg for i in range(n_seg)]

    # --- 1) Buried battered stone apron (Z = -1.20 m .. +0.14 m) ---
    # 3 vertical rings: buried footing (-1.20), ground collar (0.00), stepped apron curb (+0.14)
    apron_levels = [
        (FOOT_Z0, 1.28, 0.34, ao_col(0.64, cool=0.12)),
        (0.00, 1.22, 0.32, ao_col(0.80, cool=0.05)),
        (APRON_TOP_Z - 0.03, 1.20, 0.32, ao_col(0.90, warm=0.04)),
        (APRON_TOP_Z, 1.16, 0.31, ao_col(0.96, warm=0.06)),
    ]
    rings = []
    for z_lvl, half_e, cham, _col in apron_levels:
        ring = []
        for i, th in enumerate(thetas):
            px, py = _apron_perimeter_point(th, half_e, cham)
            # Gentle hand-laid stone irregularity
            j = 1.0 + 0.015 * (_hash2(i, int((z_lvl + 2.0) * 10), 1.3) - 0.5)
            ring.append(Vector((px * j, py * j, z_lvl)))
        rings.append(ring)

    # Compute continuous perimeter arc-length around the ground-level octagonal apron ring
    # so cardinal and 45-deg chamfer faces share identical stone block width with zero seams!
    arc_s = [0.0]
    for i in range(n_seg):
        p_a = rings[1][i]
        p_b = rings[1][(i + 1) % n_seg]
        arc_s.append(arc_s[-1] + math.hypot(p_b.x - p_a.x, p_b.y - p_a.y))
    perim_len = arc_s[-1]
    u_tiles = max(1, round(perim_len / (STONE_BLOCK_W * 4.0)))

    for li in range(len(rings) - 1):
        c_lo = apron_levels[li][3]
        c_hi = apron_levels[li + 1][3]
        for i in range(n_seg):
            j = (i + 1) % n_seg
            p00, p10 = rings[li][i], rings[li][j]
            p11, p01 = rings[li + 1][j], rings[li + 1][i]
            mid = (p00 + p10 + p11 + p01) * 0.25
            out_n = Vector((mid.x, mid.y, 0.15 if li == 2 else 0.0)).normalized()
            u0 = (arc_s[i] / perim_len) * u_tiles
            u1 = (arc_s[i + 1] / perim_len) * u_tiles
            euv = [
                (u0, p00.z / (STONE_BLOCK_H * 4.0)),
                (u1, p10.z / (STONE_BLOCK_H * 4.0)),
                (u1, p11.z / (STONE_BLOCK_H * 4.0)),
                (u0, p01.z / (STONE_BLOCK_H * 4.0)),
            ]
            add_face(
                bm, uv_layer, col_layer,
                (p00, p10, p11, p01),
                out_n, MAT_STONE,
                colors=[c_lo, c_lo, c_hi, c_hi],
                explicit_uvs=euv,
            )

    # Closed downward bottom cap at Z = -1.20 m
    add_face(
        bm, uv_layer, col_layer,
        list(reversed(rings[0])),
        Vector((0.0, 0.0, -1.0)),
        MAT_STONE,
        colors=[apron_levels[0][3]] * n_seg,
        smooth=False,
    )

    # Annular apron top deck at Z = +0.14 m (from outer curb inward to wellhead base r = 0.74 m,
    # leaving the interior well shaft completely unobstructed!)
    inner_apron_ring = [
        Vector((math.cos(th) * 0.74, math.sin(th) * 0.74, APRON_TOP_Z)) for th in thetas
    ]
    c_apron_out = ao_col(0.95, warm=0.06)
    c_apron_in = ao_col(0.84, cool=0.04)
    for i in range(n_seg):
        j = (i + 1) % n_seg
        add_face(
            bm, uv_layer, col_layer,
            (rings[-1][i], rings[-1][j], inner_apron_ring[j], inner_apron_ring[i]),
            Vector((0.0, 0.0, 1.0)),
            MAT_STONE,
            colors=[c_apron_out, c_apron_out, c_apron_in, c_apron_in],
            smooth=False,
        )

    # --- 2) Crumbling circular battered fieldstone wellhead & deep dry shaft ---
    # Missing capstone segments: Front-Right (i=13, 14) and Back-Left (i=5)
    missing_caps = {13, 14, 5}
    # Per-vertex rim height dips cleanly under the missing capstones
    rim_z = []
    for i in range(n_seg):
        prev_seg = (i - 1) % n_seg
        if i in missing_caps and prev_seg in missing_caps:
            dz = -0.095
        elif i in missing_caps or prev_seg in missing_caps:
            dz = -0.048
        else:
            dz = 0.012 * (_hash2(i, 9, 4.1) - 0.5)
        rim_z.append(WELL_RIM_Z + dz)

    # Outer battered cylindrical dry-stone wall (4 vertical rings for organic hand-laid taper)
    out_rings = []
    out_cols = [
        ao_col(0.79, cool=0.05),
        ao_col(0.88, warm=0.02),
        ao_col(0.94, warm=0.05),
        ao_col(0.98, warm=0.06),
    ]
    for ri, frac in enumerate((0.0, 0.36, 0.70, 1.0)):
        ring = []
        for i, th in enumerate(thetas):
            z_v = (APRON_TOP_Z - 0.02) * (1.0 - frac) + rim_z[i] * frac
            r_base = WELL_OUT_BOT_R * (1.0 - frac) + WELL_OUT_TOP_R * frac
            # Subtle hand-stacked fieldstone bulge
            wob = 0.018 * (_hash2(i, ri, 7.2) - 0.5)
            r_v = r_base + wob
            ring.append(Vector((math.cos(th) * r_v, math.sin(th) * r_v, z_v)))
        out_rings.append(ring)

    circ_out = 2.0 * math.pi * WELL_OUT_BOT_R
    for ri in range(len(out_rings) - 1):
        for i in range(n_seg):
            j = (i + 1) % n_seg
            p00, p10 = out_rings[ri][i], out_rings[ri][j]
            p11, p01 = out_rings[ri + 1][j], out_rings[ri + 1][i]
            ang_m = (i + 0.5) * 2.0 * math.pi / n_seg
            out_n = Vector((math.cos(ang_m), math.sin(ang_m), 0.08)).normalized()
            # Continuous cylindrical world-scale stone UVs (no face-normal seam jumps!)
            u0 = (i / n_seg) * circ_out / (STONE_BLOCK_W * 4.0)
            u1 = ((i + 1) / n_seg) * circ_out / (STONE_BLOCK_W * 4.0)
            euv = [
                (u0, p00.z / (STONE_BLOCK_H * 4.0)),
                (u1, p10.z / (STONE_BLOCK_H * 4.0)),
                (u1, p11.z / (STONE_BLOCK_H * 4.0)),
                (u0, p01.z / (STONE_BLOCK_H * 4.0)),
            ]
            add_face(
                bm, uv_layer, col_layer,
                (p00, p10, p11, p01),
                out_n, MAT_STONE,
                colors=[out_cols[ri], out_cols[ri], out_cols[ri + 1], out_cols[ri + 1]],
                explicit_uvs=euv,
                smooth=True,
            )

    # Inner dark shadowed stone shaft wall (normals point INWARD toward (0,0), zero voids!)
    in_rings = []
    in_cols = [COL_SHAFT_BOT, COL_SHAFT_MID, COL_SHAFT_TOP]
    for ri, frac in enumerate((0.0, 0.52, 1.0)):
        ring = []
        for i, th in enumerate(thetas):
            z_v = WELL_FLOOR_Z * (1.0 - frac) + rim_z[i] * frac
            wob = 0.012 * (_hash2(i + 30, ri, 9.5) - 0.5)
            r_v = WELL_IN_R + wob
            ring.append(Vector((math.cos(th) * r_v, math.sin(th) * r_v, z_v)))
        in_rings.append(ring)

    circ_in = 2.0 * math.pi * WELL_IN_R
    for ri in range(len(in_rings) - 1):
        for i in range(n_seg):
            j = (i + 1) % n_seg
            p00, p10 = in_rings[ri][i], in_rings[ri][j]
            p11, p01 = in_rings[ri + 1][j], in_rings[ri + 1][i]
            ang_m = (i + 0.5) * 2.0 * math.pi / n_seg
            in_n = Vector((-math.cos(ang_m), -math.sin(ang_m), 0.0)).normalized()
            u0 = (i / n_seg) * circ_in / (STONE_BLOCK_W * 4.0)
            u1 = ((i + 1) / n_seg) * circ_in / (STONE_BLOCK_W * 4.0)
            euv = [
                (u0, p00.z / (STONE_BLOCK_H * 4.0)),
                (u1, p10.z / (STONE_BLOCK_H * 4.0)),
                (u1, p11.z / (STONE_BLOCK_H * 4.0)),
                (u0, p01.z / (STONE_BLOCK_H * 4.0)),
            ]
            add_face(
                bm, uv_layer, col_layer,
                (p00, p01, p11, p10),
                in_n, MAT_STONE,
                colors=[in_cols[ri], in_cols[ri + 1], in_cols[ri + 1], in_cols[ri]],
                explicit_uvs=euv,
                smooth=True,
            )

    # Top masonry wall rim surface (connecting outer ring to inner shaft ring)
    for i in range(n_seg):
        j = (i + 1) % n_seg
        add_face(
            bm, uv_layer, col_layer,
            (out_rings[-1][i], out_rings[-1][j], in_rings[-1][j], in_rings[-1][i]),
            Vector((0.0, 0.0, 1.0)),
            MAT_STONE,
            colors=[out_cols[-1], out_cols[-1], COL_SHAFT_TOP, COL_SHAFT_TOP],
            smooth=False,
        )

    # Dry recessed rubble floor at Z = 0.08 m (cool dark slate AO, NO water!)
    add_face(
        bm, uv_layer, col_layer,
        in_rings[0],
        Vector((0.0, 0.0, 1.0)),
        MAT_STONE,
        colors=[COL_SHAFT_BOT] * n_seg,
        smooth=False,
    )
    # 5 dry rubble stones scattered across the shadowed well shaft bottom
    rubble_specs = (
        (-0.18, -0.14, 0.14, 0.11, 0.08, 22.0, 12.0, 1.1),
        (0.16, -0.08, 0.13, 0.10, 0.07, -38.0, -9.0, 2.3),
        (0.02, 0.19, 0.15, 0.11, 0.09, 64.0, 15.0, 3.7),
        (-0.22, 0.14, 0.10, 0.09, 0.07, 110.0, -14.0, 4.9),
        (0.20, 0.18, 0.11, 0.08, 0.06, -15.0, 8.0, 5.5),
    )
    for rx_p, ry_p, sx, sy, sz, yaw, pitch, sd in rubble_specs:
        add_faceted_stone(
            bm, uv_layer, col_layer,
            Vector((rx_p, ry_p, WELL_FLOOR_Z + sz * 0.35)),
            sx, sy, sz, yaw, pitch, sd,
            COL_SHAFT_BOT, COL_SHAFT_MID,
        )

    # --- 3) Chunky wedge-shaped rim capstones (omitting the 3 missing/broken gaps!) ---
    for i in range(n_seg):
        if i in missing_caps:
            continue
        th0 = thetas[i] + 0.028
        th1 = thetas[i] + (2.0 * math.pi / n_seg) - 0.028
        th_m = 0.5 * (th0 + th1)

        # Neighbours adjacent to a missing capstone tilt noticeably for crumbling look
        next_miss = ((i + 1) % n_seg) in missing_caps
        prev_miss = ((i - 1) % n_seg) in missing_caps
        tilt_rad = 0.0
        drop_z = 0.0
        if next_miss:
            tilt_rad = math.radians(6.5)
            drop_z = -0.018
        elif prev_miss:
            tilt_rad = math.radians(-5.5)
            drop_z = -0.015
        else:
            tilt_rad = math.radians((_hash2(i, 41, 2.2) - 0.5) * 3.2)

        r_in = WELL_IN_R - 0.025
        r_out = WELL_OUT_TOP_R + 0.048
        z_b = WELL_RIM_Z - 0.015 + drop_z
        z_t = WELL_CAP_TOP_Z + drop_z + (_hash2(i, 17, 6.6) - 0.5) * 0.022

        pivot = Vector((math.cos(th_m) * 0.63, math.sin(th_m) * 0.63, z_b))
        tan_axis = Vector((-math.sin(th_m), math.cos(th_m), 0.0))
        rot_tilt = Matrix.Rotation(tilt_rad, 4, tan_axis)

        def _cap_pt(r: float, th: float, z: float) -> Vector:
            p = Vector((math.cos(th) * r, math.sin(th) * r, z))
            return pivot + (rot_tilt @ (p - pivot))

        # Slight top bevel chamfer on capstones so sunlight catches every coping stone
        b_i0 = _cap_pt(r_in, th0, z_b)
        b_i1 = _cap_pt(r_in, th1, z_b)
        b_o1 = _cap_pt(r_out, th1, z_b)
        b_o0 = _cap_pt(r_out, th0, z_b)

        t_i0 = _cap_pt(r_in + 0.016, th0 + 0.012, z_t)
        t_i1 = _cap_pt(r_in + 0.016, th1 - 0.012, z_t)
        t_o1 = _cap_pt(r_out - 0.016, th1 - 0.012, z_t)
        t_o0 = _cap_pt(r_out - 0.016, th0 + 0.012, z_t)

        tone_j = 0.94 + 0.06 * _hash2(i, 53, 8.8)
        c_bot = ao_col(0.84 * tone_j, cool=0.04)
        c_top = ao_col(min(1.0, 1.00 * tone_j), warm=0.08)

        out_dir = Vector((math.cos(th_m), math.sin(th_m), 0.0))
        add_face(bm, uv_layer, col_layer, (b_o0, b_o1, t_o1, t_o0), out_dir, MAT_STONE, [c_bot, c_bot, c_top, c_top])
        add_face(bm, uv_layer, col_layer, (b_i1, b_i0, t_i0, t_i1), -out_dir, MAT_STONE, [c_bot, c_bot, c_top, c_top])
        add_face(bm, uv_layer, col_layer, (b_i0, b_o0, t_o0, t_i0), -tan_axis, MAT_STONE, [c_bot, c_bot, c_top, c_top])
        add_face(bm, uv_layer, col_layer, (b_o1, b_i1, t_i1, t_o1), tan_axis, MAT_STONE, [c_bot, c_bot, c_top, c_top])
        add_face(bm, uv_layer, col_layer, (t_o0, t_o1, t_i1, t_i0), Vector((0, 0, 1)), MAT_STONE, [c_top] * 4)
        add_face(bm, uv_layer, col_layer, (b_i0, b_i1, b_o1, b_o0), Vector((0, 0, -1)), MAT_STONE, [c_bot] * 4)

    # --- 4) Fallen broken stones & weathered plank shard resting solidly on the stone apron ---
    fallen_stones = (
        # Clustered below the Front-Right crumbling rim gap
        (0.62, -0.84, 0.16, 0.12, 0.10, 32.0, 14.0, 10.1),
        (0.90, -0.60, 0.18, 0.13, 0.11, -24.0, -10.0, 11.4),
        (0.38, -0.96, 0.12, 0.09, 0.08, 72.0, 18.0, 12.7),
        # Clustered below the Back-Left crumbling rim gap
        (-0.74, 0.76, 0.17, 0.13, 0.10, -48.0, 12.0, 13.9),
        (-0.44, 0.94, 0.13, 0.10, 0.08, 18.0, -14.0, 15.2),
        # Stage 3 extra faceted rim rubble around apron edges
        (0.96, -0.32, 0.11, 0.09, 0.07, 44.0, -12.0, 16.8),
        (0.76, 0.74, 0.14, 0.11, 0.09, -62.0, 10.0, 18.3),
        (-0.88, -0.34, 0.11, 0.08, 0.07, 25.0, 16.0, 19.7),
    )
    for fx, fy, rx, ry, rz, yaw, pitch, sd in fallen_stones:
        add_faceted_stone(
            bm, uv_layer, col_layer,
            Vector((fx, fy, APRON_TOP_Z + rz * 0.26)),
            rx, ry, rz, yaw, pitch, sd,
            ao_col(0.80, cool=0.05),
            ao_col(0.97, warm=0.07),
        )

    # Small weathered broken wooden plank shard resting flat on the front-right stone apron
    m_shard = (
        Matrix.Translation(Vector((0.22, -0.94, APRON_TOP_Z + 0.017)))
        @ Matrix.Rotation(math.radians(-26.0), 4, "Z")
        @ Matrix.Rotation(math.radians(1.5), 4, "X")
    )
    # Tapered splintered plank shard polygon (5-vertex jagged snapped tip on +X end)
    sh_h = 0.018
    sh_pts_2d = (
        (-0.24, -0.065),
        (0.18, -0.058),
        (0.27, -0.012),
        (0.14, 0.062),
        (-0.24, 0.064),
    )
    sh_bot = [m_shard @ Vector((x, y, -sh_h)) for x, y in sh_pts_2d]
    sh_top = [m_shard @ Vector((x, y, sh_h)) for x, y in sh_pts_2d]
    c_sh_b = ao_col(0.76, cool=0.07)
    c_sh_t = ao_col(0.94, warm=0.07)
    add_face(bm, uv_layer, col_layer, sh_top, Vector((0, 0, 1)), MAT_WOOD, colors=[c_sh_t] * 5, grain_axis="x", smooth=False)
    add_face(bm, uv_layer, col_layer, list(reversed(sh_bot)), Vector((0, 0, -1)), MAT_WOOD, colors=[c_sh_b] * 5, grain_axis="x", smooth=False)
    for si in range(5):
        sj = (si + 1) % 5
        edge_v = sh_top[sj] - sh_top[si]
        out_n = edge_v.cross(Vector((0, 0, 1))).normalized()
        add_face(
            bm, uv_layer, col_layer,
            (sh_bot[si], sh_bot[sj], sh_top[sj], sh_top[si]),
            out_n, MAT_WOOD,
            colors=[c_sh_b, c_sh_b, c_sh_t, c_sh_t],
            grain_axis="x",
            smooth=False,
        )
    # Bent rusted iron nail sticking slightly out of the weathered plank shard
    add_transformed_box(
        bm, uv_layer, col_layer,
        0.022, 0.022, 0.032,
        m_shard @ Matrix.Translation(Vector((-0.14, 0.01, sh_h + 0.012))) @ Matrix.Rotation(math.radians(16.0), 4, "Y"),
        MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
        explicit_uv_box=(0.35, 0.35, 0.45, 0.45),
    )


def build_mouth_planks(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Two rough weathered planks nailed crookedly partway across the open well mouth,
    each bearing solidly on intact rim capstones with clean clearance from both posts."""
    # Plank A: front crooked weathered board spanning intact capstones i=9 (-X,-Y) to i=0 (+X),
    # cleanly clearing the +X timber post and leaving the dark front-right shaft opening legible!
    m_a = (
        Matrix.Translation(Vector((-0.04, -0.18, WELL_CAP_TOP_Z + 0.022)))
        @ Matrix.Rotation(math.radians(20.0), 4, "Z")
        @ Matrix.Rotation(math.radians(-1.0), 4, "Y")
        @ Matrix.Rotation(math.radians(0.8), 4, "X")
    )
    add_transformed_box(
        bm, uv_layer, col_layer,
        1.38, 0.20, 0.046,
        m_a, MAT_WOOD,
        ao_col(0.80, cool=0.06),
        ao_col(0.96, warm=0.08),
        grain_axis="x",
    )

    # Plank B: back weathered board angled across intact capstones i=6 (-X,+Y) to i=0 (+X,+Y),
    # leaving a dramatic open dark gap down into the dry rubble well shaft between the planks!
    m_b = (
        Matrix.Translation(Vector((0.06, 0.34, WELL_CAP_TOP_Z + 0.056)))
        @ Matrix.Rotation(math.radians(-14.0), 4, "Z")
        @ Matrix.Rotation(math.radians(1.6), 4, "Y")
        @ Matrix.Rotation(math.radians(-1.0), 4, "X")
    )
    add_transformed_box(
        bm, uv_layer, col_layer,
        1.28, 0.19, 0.044,
        m_b, MAT_WOOD,
        ao_col(0.78, cool=0.07),
        ao_col(0.94, warm=0.06),
        grain_axis="x",
    )

    # Proud 3D rusted iron spike heads & washer collars fastening both planks across the rim
    # (a couple slightly backed-out / angled for authentic weathered prairie joinery!)
    iron_uv = (0.35, 0.35, 0.45, 0.45)
    nail_specs = [
        (m_a, Vector((-0.58, -0.045, 0.024)), 0.022, 0.0),
        (m_a, Vector((-0.55, 0.048, 0.024)), 0.032, 8.0),
        (m_a, Vector((0.52, -0.038, 0.024)), 0.024, -4.0),
        (m_a, Vector((0.56, 0.042, 0.024)), 0.036, 12.0),
        (m_b, Vector((-0.52, -0.042, 0.023)), 0.024, 5.0),
        (m_b, Vector((-0.49, 0.044, 0.023)), 0.022, 0.0),
        (m_b, Vector((0.48, -0.036, 0.023)), 0.034, -9.0),
        (m_b, Vector((0.51, 0.038, 0.023)), 0.024, 3.0),
    ]
    for mat_p, loc, stem_h, tilt_d in nail_specs:
        m_n = mat_p @ Matrix.Translation(loc) @ Matrix.Rotation(math.radians(tilt_d), 4, "Y")
        # Shank / slightly backed-out square spike body
        add_transformed_box(
            bm, uv_layer, col_layer,
            0.015, 0.015, stem_h,
            m_n @ Matrix.Translation(Vector((0.0, 0.0, stem_h * 0.5))),
            MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
            explicit_uv_box=iron_uv,
        )
        # Proud forged square spike head cap
        add_transformed_box(
            bm, uv_layer, col_layer,
            0.032, 0.032, 0.014,
            m_n @ Matrix.Translation(Vector((0.0, 0.0, stem_h + 0.004))),
            MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
            explicit_uv_box=iron_uv,
        )


def _roof_surface_pt(x: float, side_y: float, s: float, z_off: float = 0.0) -> Vector:
    """Parametric sagging gable roof surface.

    x: -1.30 (left gable) .. +1.34 (right gable)
    side_y: -1.0 (Front -Y slope) or +1.0 (Back +Y slope)
    s: 0.0 (ridge) .. 1.14 (eave)
    z_off: perpendicular thickness offset (+ outward above roof plane)
    """
    t = clamp01((x + 1.30) / 2.64)
    # Ridge sags clearly toward the outward-leaning +X post, with a subtle mid-right dip
    sag_z = -0.22 * (t ** 1.35) - 0.045 * math.sin(t * math.pi)
    # Slight horizontal drift matching the +X post lean
    drift_x = 0.14 * (t ** 1.2)
    drift_y = -0.04 * (t ** 1.2)

    ridge_z = 3.46 + sag_z
    slope_drop = 0.96  # ~40 deg steep travel-poster gable pitch
    z_base = ridge_z - slope_drop * s
    y_base = drift_y + side_y * s

    # Outward surface normal of slope
    n_slope = Vector((0.0, side_y * slope_drop, 1.0)).normalized()
    return Vector((x + drift_x, y_base, z_base)) + n_slope * z_off


def build_posts_and_roof(bm: bmesh.types.BMesh, uv_layer, col_layer) -> tuple[Vector, Vector, Vector, Vector]:
    """Build two weathered timber posts (right post tilting ~5.5 deg outward),
    knee braces, sagging gable roof framing (ridge pole, rafters, purlins),
    and broken/missing cedar-shake roof slopes exposing bare rafters & ridge pole.

    Returns (left_post_base, left_post_top, right_post_base, right_post_top)
    so the windlass attaches directly to the real post centers!
    """
    # --- 1) Timber posts anchored solidly into apron/wellhead flanks ---
    p_l_bot = Vector((-0.85, 0.0, APRON_TOP_Z - 0.06))
    p_l_top = Vector((-0.89, 0.01, 2.40))  # subtle ~1.0 deg natural settle

    # Right post tilts ~5.5 deg outward (+X) and ~1.2 deg forward (-Y), sagging lower!
    p_r_bot = Vector((0.85, 0.0, APRON_TOP_Z - 0.06))
    p_r_top = Vector((1.07, -0.05, 2.24))

    c_wood_lo = ao_col(0.76, cool=0.06)
    c_wood_hi = ao_col(0.95, warm=0.06)
    c_wood_dim = ao_col(0.72, cool=0.10)

    # Timber posts (0.16 x 0.16 m chunky weathered timbers)
    add_beam_between(bm, uv_layer, col_layer, p_l_bot, p_l_top, 0.16, 0.16, MAT_WOOD, c_wood_lo, c_wood_hi)
    add_beam_between(bm, uv_layer, col_layer, p_r_bot, p_r_top, 0.16, 0.16, MAT_WOOD, c_wood_lo, c_wood_hi)

    # Stone plinth collars anchoring both post bases cleanly into the stone apron
    for px in (-0.85, 0.85):
        add_transformed_box(
            bm, uv_layer, col_layer,
            0.28, 0.28, 0.16,
            Matrix.Translation(Vector((px, 0.0, APRON_TOP_Z + 0.04))),
            MAT_STONE, ao_col(0.80, cool=0.05), ao_col(0.94, warm=0.05),
        )

    # Tie beam / cross collar beam spanning between post tops (follows the sag!)
    tie_dir = (p_r_top - p_l_top).normalized()
    tie_l = p_l_top - tie_dir * 0.34 + Vector((0, 0, -0.06))
    tie_r = p_r_top + tie_dir * 0.28 + Vector((0, 0, -0.06))
    add_beam_between(bm, uv_layer, col_layer, tie_l, tie_r, 0.13, 0.14, MAT_WOOD, c_wood_dim, c_wood_hi)

    # Gable cross-header beams at left (-X) and right (+X) posts supporting eaves,
    # with projecting octagonal/square wooden through-pegs at all knee-brace & mortise joints!
    c_peg_lo = ao_col(0.74, warm=0.06)
    c_peg_hi = ao_col(0.92, warm=0.10)

    def _add_peg(center: Vector, axis_vec: Vector, half_len: float, radius: float = 0.017) -> None:
        a = axis_vec.normalized()
        add_cylinder_between(
            bm, uv_layer, col_layer,
            center - a * half_len,
            center + a * half_len,
            radius, radius, 6,
            MAT_WOOD, c_peg_lo, c_peg_hi,
        )

    for post_top, post_bot, is_right in ((p_l_top, p_l_bot, False), (p_r_top, p_r_bot, True)):
        x_p = post_top.x
        y_p = post_top.y
        z_p = post_top.z - 0.04
        # Cross eaves tie beam running front-to-back across each post top
        add_beam_between(
            bm, uv_layer, col_layer,
            Vector((x_p, y_p - 0.96, z_p)),
            Vector((x_p, y_p + 0.96, z_p)),
            0.12, 0.13, MAT_WOOD, c_wood_dim, c_wood_hi,
        )
        # Projecting through-peg pinning post top + cross header + tie beam
        _add_peg(Vector((x_p, y_p, z_p - 0.02)), Vector((0.0, 1.0, 0.0)), 0.115, 0.019)
        _add_peg(Vector((x_p, y_p, z_p - 0.02)), Vector((1.0, 0.0, 0.0)), 0.115, 0.019)

        # Angled knee braces supporting front and back eaves (omit front-right brace for broken sag!)
        post_dir = (post_top - post_bot).normalized()
        brace_base = post_top - post_dir * 0.56
        if not is_right:
            b_end_f = Vector((x_p, y_p - 0.64, z_p - 0.02))
            add_beam_between(
                bm, uv_layer, col_layer,
                brace_base, b_end_f,
                0.09, 0.09, MAT_WOOD, c_wood_dim, c_wood_hi,
            )
            # Through-pegs pinning both ends of the front-left knee brace (sticking out +/-X)
            _add_peg(brace_base.lerp(b_end_f, 0.14), Vector((1.0, 0.0, 0.0)), 0.105, 0.017)
            _add_peg(brace_base.lerp(b_end_f, 0.88), Vector((1.0, 0.0, 0.0)), 0.088, 0.016)
        b_end_b = Vector((x_p, y_p + 0.64, z_p - 0.02))
        add_beam_between(
            bm, uv_layer, col_layer,
            brace_base, b_end_b,
            0.09, 0.09, MAT_WOOD, c_wood_dim, c_wood_hi,
        )
        # Through-pegs pinning both ends of the back knee braces (sticking out +/-X)
        _add_peg(brace_base.lerp(b_end_b, 0.14), Vector((1.0, 0.0, 0.0)), 0.105, 0.017)
        _add_peg(brace_base.lerp(b_end_b, 0.88), Vector((1.0, 0.0, 0.0)), 0.088, 0.016)

    # King posts rising from each post top up to the sagging ridge pole (with base through-pegs)
    for x_kp, post_top in ((-0.89, p_l_top), (1.03, p_r_top)):
        ridge_p = _roof_surface_pt(x_kp - 0.06, -1.0, 0.0, -0.08)
        kp_base = post_top + Vector((0, 0, -0.04))
        add_beam_between(
            bm, uv_layer, col_layer,
            kp_base, ridge_p,
            0.12, 0.12, MAT_WOOD, c_wood_dim, c_wood_hi,
        )
        _add_peg(kp_base.lerp(ridge_p, 0.16), Vector((0.0, 1.0, 0.0)), 0.092, 0.016)
        _add_peg(kp_base.lerp(ridge_p, 0.88), Vector((0.0, 1.0, 0.0)), 0.092, 0.016)

    # Eave beams running lengthwise along front (-Y) and back (+Y)
    for side in (-1.0, 1.0):
        e0 = _roof_surface_pt(-1.26, side, 0.96, -0.09)
        e1 = _roof_surface_pt(1.30, side, 0.96, -0.09)
        add_beam_between(bm, uv_layer, col_layer, e0, e1, 0.10, 0.11, MAT_WOOD, c_wood_dim, c_wood_hi)

    # --- 2) Bare exposed roof skeleton (ridge pole, 5 rafter pairs w/ chamfered tails, laths) ---
    # Ridge pole extending cleanly past both gables (sticks out dramatically at broken +X end!)
    r_p0 = _roof_surface_pt(-1.36, -1.0, 0.0, -0.06)
    r_p1 = _roof_surface_pt(1.40, -1.0, 0.0, -0.06)
    add_beam_between(bm, uv_layer, col_layer, r_p0, r_p1, 0.11, 0.13, MAT_WOOD, c_wood_lo, c_wood_hi)

    # 5 pairs of sloped rafters with sculpted chamfered eave rafter tails (35-deg underside bevel cut!)
    rafter_xs = (-1.20, -0.60, 0.00, 0.60, 1.20)
    raf_hw = 0.038
    raf_h = 0.096
    for rx in rafter_xs:
        for side in (-1.0, 1.0):
            s_end = 0.96 if (rx > 1.0 and side < 0.0) else 1.18
            s_cham = s_end - 0.18
            # Main rafter shaft from ridge (s=0) to eave tail chamfer start (s=s_cham)
            p_top_l = _roof_surface_pt(rx - raf_hw, side, 0.0, -0.004)
            p_top_r = _roof_surface_pt(rx + raf_hw, side, 0.0, -0.004)
            p_bot_l = _roof_surface_pt(rx - raf_hw, side, 0.0, -0.004 - raf_h)
            p_bot_r = _roof_surface_pt(rx + raf_hw, side, 0.0, -0.004 - raf_h)

            c_top_l = _roof_surface_pt(rx - raf_hw, side, s_cham, -0.004)
            c_top_r = _roof_surface_pt(rx + raf_hw, side, s_cham, -0.004)
            c_bot_l = _roof_surface_pt(rx - raf_hw, side, s_cham, -0.004 - raf_h)
            c_bot_r = _roof_surface_pt(rx + raf_hw, side, s_cham, -0.004 - raf_h)

            # Chamfered rafter nose (underside tapers cleanly upward to 42% depth at eave tip!)
            tip_h = raf_h * (0.34 if (rx > 1.0 and side < 0.0) else 0.44)
            e_top_l = _roof_surface_pt(rx - raf_hw, side, s_end, -0.004)
            e_top_r = _roof_surface_pt(rx + raf_hw, side, s_end, -0.004)
            e_bot_l = _roof_surface_pt(rx - raf_hw, side, s_end, -0.004 - tip_h)
            e_bot_r = _roof_surface_pt(rx + raf_hw, side, s_end, -0.004 - tip_h)

            n_up = Vector((0.0, side * 0.96, 1.0)).normalized()
            n_tip = Vector((0.0, side, -0.96)).normalized()
            # Shaft + tail side faces (-X and +X)
            for q_pts, n_s in (
                ((p_bot_l, c_bot_l, c_top_l, p_top_l), Vector((-1, 0, 0))),
                ((c_bot_l, e_bot_l, e_top_l, c_top_l), Vector((-1, 0, 0))),
                ((p_bot_r, p_top_r, c_top_r, c_bot_r), Vector((1, 0, 0))),
                ((c_bot_r, c_top_r, e_top_r, e_bot_r), Vector((1, 0, 0))),
            ):
                add_face(bm, uv_layer, col_layer, q_pts, n_s, MAT_WOOD, colors=[c_wood_dim, c_wood_dim, c_wood_hi, c_wood_hi], grain_axis="y", smooth=False)
            # Top, underside shaft, underside chamfer bevel, and eave nose cap
            add_face(bm, uv_layer, col_layer, (p_top_l, p_top_r, c_top_r, c_top_l), n_up, MAT_WOOD, colors=[c_wood_hi] * 4, grain_axis="y", smooth=False)
            add_face(bm, uv_layer, col_layer, (c_top_l, c_top_r, e_top_r, e_top_l), n_up, MAT_WOOD, colors=[c_wood_hi] * 4, grain_axis="y", smooth=False)
            add_face(bm, uv_layer, col_layer, (p_bot_l, c_bot_l, c_bot_r, p_bot_r), -n_up, MAT_WOOD, colors=[c_wood_dim] * 4, grain_axis="y", smooth=False)
            add_face(bm, uv_layer, col_layer, (c_bot_l, e_bot_l, e_bot_r, c_bot_r), (-n_up + n_tip * 0.4).normalized(), MAT_WOOD, colors=[c_wood_dim] * 4, grain_axis="y", smooth=False)
            add_face(bm, uv_layer, col_layer, (e_bot_l, e_bot_r, e_top_r, e_top_l), n_tip, MAT_WOOD, colors=[c_wood_dim, c_wood_dim, c_wood_hi, c_wood_hi], grain_axis="y", smooth=False)

    # Horizontal shingle lath battens (exposed cleanly inside the missing roof corner!)
    lath_s_positions = (0.22, 0.50, 0.78, 1.04)
    for side in (-1.0, 1.0):
        for li, s_pos in enumerate(lath_s_positions):
            x_end = 1.32
            if side < 0.0 and li >= 2:
                # Lower front-right battens snapped jaggedly partway across the hole
                x_end = 0.88 if li == 2 else 0.54
            p0 = _roof_surface_pt(-1.26, side, s_pos, -0.005)
            p1 = _roof_surface_pt(x_end, side, s_pos, -0.005)
            add_beam_between(bm, uv_layer, col_layer, p0, p1, 0.036, 0.048, MAT_WOOD, c_wood_dim, c_wood_hi)

    # --- 3) Stepped cedar-shake roof slopes with bold broken/missing +X corner ---
    nx = 10
    ns = 5
    x_min, x_max = -1.30, 1.34
    s_max = 1.14

    def _cell_present(side: float, ix: int, is_row: int) -> bool:
        """True if shingle cell exists; False carves out broken/missing corner exposing rafters!"""
        if side < 0.0:
            # Front (-Y) slope: bold jagged missing Front-Right (+X) corner
            # Row 0 = ridge, Row 4 = eave; ix 0 = -X, ix 9 = +X
            cut_col = (8, 7, 6, 5, 5)[is_row]
            return ix < cut_col
        else:
            # Back (+Y) slope: smaller jagged missing upper-right corner near ridge
            cut_col = (8, 8, 9, 10, 10)[is_row]
            return ix < cut_col

    roof_thick = 0.052
    c_roof_eave = ao_col(0.84, cool=0.05)
    c_roof_ridge = ao_col(1.00, warm=0.07)
    c_soffit = ao_col(0.70, cool=0.11)

    for side in (-1.0, 1.0):
        for is_row in range(ns):
            s0 = (is_row / ns) * s_max
            s1 = ((is_row + 1) / ns) * s_max
            # Each lower course steps outward slightly for stylized shingle overlap depth
            step_lift0 = 0.014
            step_lift1 = 0.032

            t_row0 = 1.0 - (is_row / ns)
            t_row1 = 1.0 - ((is_row + 1) / ns)
            c0 = (
                c_roof_eave[0] * (1.0 - t_row0) + c_roof_ridge[0] * t_row0,
                c_roof_eave[1] * (1.0 - t_row0) + c_roof_ridge[1] * t_row0,
                c_roof_eave[2] * (1.0 - t_row0) + c_roof_ridge[2] * t_row0,
                1.0,
            )
            c1 = (
                c_roof_eave[0] * (1.0 - t_row1) + c_roof_ridge[0] * t_row1,
                c_roof_eave[1] * (1.0 - t_row1) + c_roof_ridge[1] * t_row1,
                c_roof_eave[2] * (1.0 - t_row1) + c_roof_ridge[2] * t_row1,
                1.0,
            )

            for ix in range(nx):
                if not _cell_present(side, ix, is_row):
                    continue
                xa = x_min + (ix / nx) * (x_max - x_min)
                xb = x_min + ((ix + 1) / nx) * (x_max - x_min)

                # Top shingle surface vertices
                t00 = _roof_surface_pt(xa, side, s0, step_lift0 + roof_thick)
                t10 = _roof_surface_pt(xb, side, s0, step_lift0 + roof_thick)
                t11 = _roof_surface_pt(xb, side, s1, step_lift1 + roof_thick)
                t01 = _roof_surface_pt(xa, side, s1, step_lift1 + roof_thick)

                # Bottom soffit surface vertices
                b00 = _roof_surface_pt(xa, side, s0, step_lift0)
                b10 = _roof_surface_pt(xb, side, s0, step_lift0)
                b11 = _roof_surface_pt(xb, side, s1, step_lift1)
                b01 = _roof_surface_pt(xa, side, s1, step_lift1)

                n_out = Vector((0.0, side * 0.96, 1.0)).normalized()
                # Outer cedar-shake slope face
                u_a = (xa - x_min) / 1.45
                u_b = (xb - x_min) / 1.45
                v_a = (s_max - s0) / 1.25
                v_b = (s_max - s1) / 1.25
                add_face(
                    bm, uv_layer, col_layer,
                    (t00, t10, t11, t01),
                    n_out, MAT_ROOF,
                    colors=[c0, c0, c1, c1],
                    explicit_uvs=[(u_a, v_a), (u_b, v_a), (u_b, v_b), (u_a, v_b)],
                    smooth=False,
                )
                # Underside wooden roof decking soffit
                add_face(
                    bm, uv_layer, col_layer,
                    (b00, b01, b11, b10),
                    -n_out, MAT_WOOD,
                    colors=[c_soffit] * 4,
                    grain_axis="x",
                    smooth=False,
                )
                # Lower shingle butt-edge step lip (always visible between courses and at eaves!)
                n_eave = Vector((0.0, side, -0.35)).normalized()
                add_face(
                    bm, uv_layer, col_layer,
                    (b01, b11, t11, t01),
                    n_eave, MAT_ROOF,
                    colors=[c_soffit, c_soffit, c1, c1],
                    smooth=False,
                )
                # Close exposed left/right/ridge edge faces whenever neighbour cell is absent
                if ix == 0 or not _cell_present(side, ix - 1, is_row):
                    add_face(
                        bm, uv_layer, col_layer,
                        (b00, b01, t01, t00),
                        Vector((-1.0, 0.0, 0.0)),
                        MAT_ROOF,
                        colors=[c_soffit, c_soffit, c1, c0],
                        smooth=False,
                    )
                if ix == nx - 1 or not _cell_present(side, ix + 1, is_row):
                    add_face(
                        bm, uv_layer, col_layer,
                        (b10, t10, t11, b11),
                        Vector((1.0, 0.0, 0.0)),
                        MAT_ROOF,
                        colors=[c_soffit, c0, c1, c_soffit],
                        smooth=False,
                    )
                if is_row == 0 or not _cell_present(side, ix, is_row - 1):
                    add_face(
                        bm, uv_layer, col_layer,
                        (b00, t00, t10, b10),
                        Vector((0.0, -side, 0.35)).normalized(),
                        MAT_ROOF,
                        colors=[c_soffit, c0, c0, c_soffit],
                        smooth=False,
                    )

    # Individual overlapping wooden ridge-cap shingles along the sagging ridge beam,
    # with 2 missing gaps and 2 dislodged/tilted shingles breaking the upper silhouette!
    # Each cap shingle straddles the ridge as an inverted-V saddle pair of cedar shakes.
    ridge_slots = (
        # (x_start, x_end, yaw_deg, roll_deg, dz_lift) — omit gap between 0.08..0.38 and > 0.78!
        (-1.31, -0.94, 0.0, 0.0, 0.0),
        (-0.98, -0.61, 1.5, -1.0, 0.008),
        (-0.65, -0.28, -2.0, 1.5, 0.016),
        (-0.32, 0.06, 9.5, -7.0, 0.022),   # dislodged & askew mid-ridge shingle
        (0.36, 0.72, -13.0, 11.0, 0.014),  # crooked surviving shingle beside broken roof corner
    )
    for rx0, rx1, r_yaw, r_roll, dz_l in ridge_slots:
        rxm = 0.5 * (rx0 + rx1)
        r_len = rx1 - rx0
        p_mid = _roof_surface_pt(rxm, -1.0, 0.0, 0.076 + dz_l)
        p_a = _roof_surface_pt(rx0, -1.0, 0.0, 0.076 + dz_l)
        p_b = _roof_surface_pt(rx1, -1.0, 0.0, 0.076 + dz_l)
        sag_pitch = -math.atan2(p_b.z - p_a.z, p_b.x - p_a.x)
        m_cap = (
            Matrix.Translation(p_mid)
            @ Matrix.Rotation(sag_pitch, 4, "Y")
            @ Matrix.Rotation(math.radians(r_yaw), 4, "Z")
            @ Matrix.Rotation(math.radians(r_roll), 4, "X")
        )
        # Front (-Y) and Back (+Y) angled saddle boards meeting cleanly at the ridge apex
        for s_cap in (-1.0, 1.0):
            m_leaf = (
                m_cap
                @ Matrix.Rotation(math.radians(-s_cap * 42.0), 4, "X")
                @ Matrix.Translation(Vector((0.0, s_cap * 0.085, -0.004)))
            )
            add_transformed_box(
                bm, uv_layer, col_layer,
                r_len, 0.175, 0.032,
                m_leaf, MAT_ROOF,
                ao_col(0.84, cool=0.04),
                ao_col(0.99, warm=0.08),
            )

    # 3 crooked loose cedar shakes seated snugly onto exposed rafters & horizontal laths
    # along the jagged front-right break line (pulled cleanly inside the eave line!)
    slope_pitch_deg = math.degrees(math.atan2(0.96, 1.0))
    loose_shakes = (
        (0.56, 0.42, -12.0, 3.0),
        (0.30, 0.74, 14.0, -3.0),
        (0.06, 0.90, -11.0, 2.5),
    )
    for lx, ls, yaw_d, roll_d in loose_shakes:
        pos = _roof_surface_pt(lx, -1.0, ls, 0.036)
        m_sh = (
            Matrix.Translation(pos)
            @ Matrix.Rotation(math.radians(slope_pitch_deg), 4, "X")
            @ Matrix.Rotation(math.radians(yaw_d), 4, "Z")
            @ Matrix.Rotation(math.radians(roll_d), 4, "Y")
        )
        add_transformed_box(
            bm, uv_layer, col_layer,
            0.22, 0.28, 0.030,
            m_sh, MAT_ROOF,
            ao_col(0.82, cool=0.04),
            ao_col(0.96, warm=0.07),
        )

    return p_l_bot, p_l_top, p_r_bot, p_r_top


def build_windlass_and_bucket(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p_l_bot: Vector,
    p_l_top: Vector,
    p_r_bot: Vector,
    p_r_top: Vector,
) -> None:
    """Build Stage 3 hero windlass & bucket craftsmanship:
    - Forged rusted-iron U-strap bearing brackets with square bolt heads on both posts
    - 10-tooth rusted-iron ratchet gear & pivoted drop pawl mounted beside the crank
    - Smooth baluster-turned wooden crank grip handle sleeve on the forged iron crank arm
    - Sculpted spiral coiled hemp rope wrapped around the windlass drum with a dangling
      frayed rope tail & bold 3D rusted-iron S-hook hanging into the dry well mouth
    - Upgraded tipped coopered wooden bucket on the Front-Left apron with beveled staves,
      cracked rim notch, solid 3D riveted iron hoops, bent bail ears & flopped iron handle
    """
    iron_uv = (0.34, 0.34, 0.46, 0.46)

    # Interpolate windlass height (~68% up each post -> Z ~ 1.65 m on left, ~1.55 m on right)
    w_left_post = p_l_bot.lerp(p_l_top, 0.68)
    w_right_post = p_r_bot.lerp(p_r_top, 0.68)
    w_axis = (w_right_post - w_left_post).normalized()
    w_up_ref = Vector((0.0, 0.0, 1.0))
    w_fwd = w_axis.cross(w_up_ref).normalized()  # roughly -Y (front)
    w_up = w_fwd.cross(w_axis).normalized()      # roughly +Z (up)

    # Rusted iron axle rod passing completely through both posts and projecting out +X
    axle_l = w_left_post - w_axis * 0.15
    axle_r = w_right_post + w_axis * 0.25
    add_cylinder_between(
        bm, uv_layer, col_layer,
        axle_l, axle_r, 0.025, 0.025, 10,
        MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
        explicit_uv_box=iron_uv,
    )

    # --- 1) Bold 3D rusted-iron U-strap bearing brackets & square bolt heads on both posts ---
    for post_pt, post_bot, post_top in (
        (w_left_post, p_l_bot, p_l_top),
        (w_right_post, p_r_bot, p_r_top),
    ):
        p_dir = (post_top - post_bot).normalized()
        p_x = Vector((0.0, 1.0, 0.0)).cross(p_dir).normalized()
        p_y = p_dir.cross(p_x).normalized()
        m_post = Matrix.Translation(post_pt) @ Matrix((p_x, p_y, p_dir)).transposed().to_4x4()

        # Heavy forged iron U-strap collar wrapping around post (front/back + side cheeks)
        add_transformed_box(
            bm, uv_layer, col_layer,
            0.195, 0.190, 0.068,
            m_post @ Matrix.Translation(Vector((0.0, 0.0, -0.055))),
            MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
            explicit_uv_box=iron_uv,
        )
        # Vertical forged bearing side-straps extending along +/-X faces of the post
        for sx in (-0.092, 0.092):
            add_transformed_box(
                bm, uv_layer, col_layer,
                0.022, 0.115, 0.24,
                m_post @ Matrix.Translation(Vector((sx, 0.0, -0.03))),
                MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
                explicit_uv_box=iron_uv,
            )
            # 2 proud 3D square forged bolt heads per bearing side-strap (front & back)
            for by in (-0.036, 0.036):
                for bz in (-0.11, 0.055):
                    add_transformed_box(
                        bm, uv_layer, col_layer,
                        0.020, 0.024, 0.024,
                        m_post @ Matrix.Translation(Vector((sx + (0.014 if sx > 0 else -0.014), by, bz))),
                        MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
                        explicit_uv_box=iron_uv,
                    )
        # Proud cylindrical iron journal bearing bushings around the axle on both post sides
        add_cylinder_between(
            bm, uv_layer, col_layer,
            post_pt - w_axis * 0.118,
            post_pt + w_axis * 0.118,
            0.044, 0.044, 10,
            MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
            explicit_uv_box=iron_uv,
        )

    # --- 2) Toothed rusted-iron ratchet gear & drop pawl beside the crank (+X post) ---
    ratchet_c = w_right_post + w_axis * 0.155
    r_gear_hub = 0.105
    r_gear_tip = 0.145
    n_teeth = 10
    # Solid smooth-shaded ratchet gear wheel hub disc
    add_cylinder_between(
        bm, uv_layer, col_layer,
        ratchet_c - w_axis * 0.016,
        ratchet_c + w_axis * 0.016,
        r_gear_hub, r_gear_hub, 12,
        MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
        explicit_uv_box=iron_uv,
    )
    # 10 bold directional forged iron ratchet teeth around the perimeter
    for ti in range(n_teeth):
        ang = ti * 2.0 * math.pi / n_teeth
        rad_dir = w_fwd * math.cos(ang) + w_up * math.sin(ang)
        tan_dir = -w_fwd * math.sin(ang) + w_up * math.cos(ang)
        t_base = ratchet_c + rad_dir * (r_gear_hub - 0.010)
        t_tip = ratchet_c + rad_dir * r_gear_tip + tan_dir * 0.024
        add_beam_between(
            bm, uv_layer, col_layer,
            t_base, t_tip,
            0.026, 0.030,
            MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
            up_hint=w_axis,
            explicit_uv_box=iron_uv,
        )
    # Pivoted forged iron drop pawl bolted to upper-front of +X post, engaging upper ratchet tooth!
    pawl_pivot = w_right_post + w_axis * 0.145 + w_fwd * 0.075 + w_up * 0.165
    pawl_tip = ratchet_c + w_fwd * 0.038 + w_up * 0.118
    # Pivot boss bolted to post side
    add_cylinder_between(
        bm, uv_layer, col_layer,
        pawl_pivot - w_axis * 0.068,
        pawl_pivot + w_axis * 0.026,
        0.022, 0.022, 8,
        MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
        explicit_uv_box=iron_uv,
    )
    # Pawl dog arm dropping cleanly onto the ratchet wheel
    add_beam_between(
        bm, uv_layer, col_layer,
        pawl_pivot + w_fwd * 0.04 + w_up * 0.01,
        pawl_tip,
        0.028, 0.032,
        MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
        up_hint=w_axis,
        explicit_uv_box=iron_uv,
    )

    # Smooth-shaded weathered wooden windlass roller drum between the posts
    drum_l = w_left_post + w_axis * 0.14
    drum_r = w_right_post - w_axis * 0.14
    add_cylinder_between(
        bm, uv_layer, col_layer,
        drum_l, drum_r, 0.105, 0.105, 14,
        MAT_WOOD, ao_col(0.80, cool=0.06), ao_col(0.95, warm=0.07),
    )

    # Rusted iron end-cap bands with forged rivets around the windlass drum ends
    for band_t in (0.04, 0.96):
        bp0 = drum_l.lerp(drum_r, band_t - 0.032)
        bp1 = drum_l.lerp(drum_r, band_t + 0.032)
        add_cylinder_between(
            bm, uv_layer, col_layer,
            bp0, bp1, 0.114, 0.114, 14,
            MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
            explicit_uv_box=iron_uv,
        )

    # --- 3) Sculpted spiral coiled hemp rope + dangling frayed rope tail & rusted-iron S-hook ---
    # 6.0 continuous helical wraps ending cleanly on the front side of the windlass drum
    spiral_pts: list[Vector] = []
    n_turns = 6.0
    steps_per_turn = 8
    total_steps = int(n_turns * steps_per_turn)
    r_rope = 0.0185
    for si in range(total_steps + 1):
        frac = si / total_steps
        t_drum = 0.22 + frac * 0.48
        ang = frac * n_turns * 2.0 * math.pi
        # Slight organic overlap bulge near the center of the coil
        r_wrap = 0.121 + 0.010 * math.sin(frac * math.pi) + 0.004 * math.sin(ang * 2.0)
        base_c = drum_l.lerp(drum_r, t_drum)
        radial = w_fwd * math.cos(ang) + w_up * math.sin(ang)
        spiral_pts.append(base_c + radial * r_wrap)

    add_tube_path(
        bm, uv_layer, col_layer,
        spiral_pts, r_rope, 6,
        MAT_WOOD, COL_ROPE_B, COL_ROPE_T,
        cap_start=True, cap_end=False,
    )

    # Dangling broken/frayed hemp rope tail rolling off the front of the drum and hanging
    # cleanly down toward the open dark well mouth with the iron S-hook clearly visible!
    tail_start = spiral_pts[-1]
    tail_pts = [
        tail_start,
        tail_start + Vector((0.01, -0.02, -0.10)),
        tail_start + Vector((0.02, -0.03, -0.22)),
        tail_start + Vector((0.01, -0.02, -0.34)),
        tail_start + Vector((0.00, -0.01, -0.43)),
    ]
    tail_radii = [0.0185, 0.018, 0.0175, 0.017, 0.020]
    add_tube_path(
        bm, uv_layer, col_layer,
        tail_pts, tail_radii, 6,
        MAT_WOOD, COL_ROPE_T, COL_ROPE_B,
        cap_start=False, cap_end=True,
    )
    # Thick whipped rope knot / loop collar at the bottom of the dangling rope tail
    knot_c = tail_pts[-1]
    add_cylinder_between(
        bm, uv_layer, col_layer,
        knot_c + Vector((0, 0, 0.025)),
        knot_c + Vector((0, 0, -0.030)),
        0.027, 0.025, 8,
        MAT_WOOD, COL_ROPE_B, COL_ROPE_T,
    )

    # Bold 3D rusted-iron S-hook hanging cleanly from the rope knot right over the open well mouth!
    hook_top = knot_c + Vector((0.0, 0.0, -0.022))
    s_hook_pts = [
        hook_top + Vector((0.030, 0.0, -0.030)),
        hook_top + Vector((0.028, 0.0, 0.008)),
        hook_top + Vector((0.000, 0.0, 0.020)),
        hook_top + Vector((-0.028, 0.0, -0.004)),
        hook_top + Vector((-0.020, 0.0, -0.048)),
        hook_top + Vector((0.020, 0.0, -0.095)),
        hook_top + Vector((0.042, 0.0, -0.142)),
        hook_top + Vector((0.016, 0.0, -0.180)),
        hook_top + Vector((-0.030, 0.0, -0.175)),
        hook_top + Vector((-0.046, 0.0, -0.136)),
    ]
    add_tube_path(
        bm, uv_layer, col_layer,
        s_hook_pts, 0.0125, 6,
        MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
        cap_start=True, cap_end=True,
        explicit_uv_box=iron_uv,
    )

    # --- 4) Bold forged rusted-iron crank arm + smooth baluster-turned wooden grip sleeve ---
    crank_hub = axle_r - w_axis * 0.028
    # Forged iron square-collar hub boss mounted onto axle end
    add_cylinder_between(
        bm, uv_layer, col_layer,
        crank_hub - w_axis * 0.024,
        crank_hub + w_axis * 0.024,
        0.042, 0.038, 10,
        MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
        explicit_uv_box=iron_uv,
    )
    crank_arm_dir = Vector((0.0, -0.52, -0.85)).normalized()
    crank_elbow = crank_hub + crank_arm_dir * 0.36
    add_beam_between(
        bm, uv_layer, col_layer,
        crank_hub, crank_elbow,
        0.042, 0.026,
        MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
        up_hint=w_axis,
        explicit_uv_box=iron_uv,
    )
    # Iron crank pin + smooth baluster-turned wooden grip handle sleeve pointing +X
    pin_start = crank_elbow - w_axis * 0.015
    pin_end = crank_elbow + w_axis * 0.245
    add_cylinder_between(
        bm, uv_layer, col_layer,
        pin_start, pin_end,
        0.015, 0.015, 8,
        MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
        explicit_uv_box=iron_uv,
    )
    # Turned wooden grip profile (5 rings: collar -> neck -> plump grip belly -> neck -> end collar)
    grip_profile = (
        (0.022, 0.025, ao_col(0.80, cool=0.05)),
        (0.055, 0.021, ao_col(0.86, warm=0.04)),
        (0.125, 0.031, ao_col(0.98, warm=0.10)),
        (0.195, 0.023, ao_col(0.88, warm=0.06)),
        (0.222, 0.027, ao_col(0.82, cool=0.04)),
    )
    for gi in range(len(grip_profile) - 1):
        d0, r0, c0 = grip_profile[gi]
        d1, r1, c1 = grip_profile[gi + 1]
        add_cylinder_between(
            bm, uv_layer, col_layer,
            crank_elbow + w_axis * d0,
            crank_elbow + w_axis * d1,
            r0, r1, 10,
            MAT_WOOD, c0, c1,
            cap_0=(gi == 0),
            cap_1=(gi == len(grip_profile) - 2),
        )
    # Rusted iron end washer/nut cap at tip of crank grip
    add_cylinder_between(
        bm, uv_layer, col_layer,
        crank_elbow + w_axis * 0.224,
        crank_elbow + w_axis * 0.246,
        0.023, 0.019, 8,
        MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
        explicit_uv_box=iron_uv,
    )

    # --- 5) Upgraded tipped coopered wooden bucket on Front-Left stone apron ---
    # Beveled coopered staves, cracked/chipped V-notch rim stave, solid 3D riveted iron hoops,
    # bent forged iron bail ears, and untwisted flopped bail handle well inside the apron!
    b_r_bot = 0.145
    b_r_top = 0.195
    b_h = 0.35
    b_thick = 0.022
    b_segs = 12

    tilt_up = math.asin((b_r_top - b_r_bot) / b_h)
    yaw_bucket = math.radians(-162.0)

    b_base_center = Vector((-0.49, -0.81, APRON_TOP_Z - 0.006 + b_r_bot))
    m_bucket = (
        Matrix.Translation(b_base_center)
        @ Matrix.Rotation(yaw_bucket, 4, "Z")
        @ Matrix.Rotation(math.pi * 0.5 - tilt_up, 4, "Y")
    )
    rot_b = m_bucket.to_3x3()

    # Build 12 beveled coopered wooden staves; break staves 0, 1, 11 shorter with a
    # cracked/chipped diagonal rim notch on stave 1 for crisp close-up character!
    broken_staves = {0: 0.56, 1: 0.72, 11: 0.84}
    stave_chamfer = 0.0055
    for si in range(b_segs):
        a0 = si * 2.0 * math.pi / b_segs
        a1 = (si + 1) * 2.0 * math.pi / b_segs
        am = 0.5 * (a0 + a1)
        a_in0 = a0 + 0.036
        a_in1 = a1 - 0.036

        h_frac = broken_staves.get(si, 1.0)
        h_frac_a = h_frac - (0.14 if si == 1 else 0.0)  # cracked V-notch corner on stave 1!
        h_frac_b = h_frac
        z_hi_a = b_h * h_frac_a
        z_hi_b = b_h * h_frac_b
        r_hi_out_a = b_r_bot + (b_r_top - b_r_bot) * h_frac_a
        r_hi_out_b = b_r_bot + (b_r_top - b_r_bot) * h_frac_b
        r_hi_in_a = r_hi_out_a - b_thick
        r_hi_in_b = r_hi_out_b - b_thick
        r_lo_in = b_r_bot - b_thick

        # Main proud outer stave face (inset slightly at edges for crisp vertical bevel groove)
        ob0 = m_bucket @ Vector((math.cos(a_in0) * b_r_bot, math.sin(a_in0) * b_r_bot, 0.0))
        ob1 = m_bucket @ Vector((math.cos(a_in1) * b_r_bot, math.sin(a_in1) * b_r_bot, 0.0))
        ot1 = m_bucket @ Vector((math.cos(a_in1) * r_hi_out_b, math.sin(a_in1) * r_hi_out_b, z_hi_b))
        ot0 = m_bucket @ Vector((math.cos(a_in0) * r_hi_out_a, math.sin(a_in0) * r_hi_out_a, z_hi_a))

        # Recessed stave-seam chamfer edges at a0 and a1
        sb0 = m_bucket @ Vector((math.cos(a0) * (b_r_bot - stave_chamfer), math.sin(a0) * (b_r_bot - stave_chamfer), 0.0))
        sb1 = m_bucket @ Vector((math.cos(a1) * (b_r_bot - stave_chamfer), math.sin(a1) * (b_r_bot - stave_chamfer), 0.0))
        st1 = m_bucket @ Vector((math.cos(a1) * (r_hi_out_b - stave_chamfer), math.sin(a1) * (r_hi_out_b - stave_chamfer), z_hi_b))
        st0 = m_bucket @ Vector((math.cos(a0) * (r_hi_out_a - stave_chamfer), math.sin(a0) * (r_hi_out_a - stave_chamfer), z_hi_a))

        # Inner stave vertices
        ib0 = m_bucket @ Vector((math.cos(a0) * r_lo_in, math.sin(a0) * r_lo_in, 0.0))
        ib1 = m_bucket @ Vector((math.cos(a1) * r_lo_in, math.sin(a1) * r_lo_in, 0.0))
        it1 = m_bucket @ Vector((math.cos(a1) * r_hi_in_b, math.sin(a1) * r_hi_in_b, z_hi_b))
        it0 = m_bucket @ Vector((math.cos(a0) * r_hi_in_a, math.sin(a0) * r_hi_in_a, z_hi_a))

        out_n = (rot_b @ Vector((math.cos(am), math.sin(am), 0.0))).normalized()
        top_n = (rot_b @ Vector((0.0, 0.0, 1.0))).normalized()
        n_ch0 = (rot_b @ Vector((math.cos(a0) * 0.7 - math.sin(a0) * 0.7, math.sin(a0) * 0.7 + math.cos(a0) * 0.7, 0.0))).normalized()
        n_ch1 = (rot_b @ Vector((math.cos(a1) * 0.7 + math.sin(a1) * 0.7, math.sin(a1) * 0.7 - math.cos(a1) * 0.7, 0.0))).normalized()

        st_tone = 0.89 + 0.11 * _hash2(si, 88, 3.3)
        c_st_b = ao_col(0.80 * st_tone, cool=0.05)
        c_st_t = ao_col(min(1.0, 0.97 * st_tone), warm=0.08)
        c_seam = ao_col(0.70 * st_tone, cool=0.10)
        c_in_b = ao_col(0.61, cool=0.17)
        c_in_t = ao_col(0.75, cool=0.10)

        u0, u1 = (si / b_segs) * 2.0, ((si + 1) / b_segs) * 2.0
        # Main outer stave face + twin vertical chamfer bevels along stave seams
        add_face(
            bm, uv_layer, col_layer,
            (ob0, ob1, ot1, ot0), out_n, MAT_WOOD,
            colors=[c_st_b, c_st_b, c_st_t, c_st_t],
            explicit_uvs=[(u0, 0.0), (u1, 0.0), (u1, h_frac_b * 0.5), (u0, h_frac_a * 0.5)],
            smooth=True,
        )
        add_face(bm, uv_layer, col_layer, (sb0, ob0, ot0, st0), n_ch0, MAT_WOOD, colors=[c_seam, c_st_b, c_st_t, c_seam], smooth=True)
        add_face(bm, uv_layer, col_layer, (ob1, sb1, st1, ot1), n_ch1, MAT_WOOD, colors=[c_st_b, c_seam, c_seam, c_st_t], smooth=True)
        # Inner stave face (cool dark interior AO)
        add_face(
            bm, uv_layer, col_layer,
            (ib1, ib0, it0, it1), -out_n, MAT_WOOD,
            colors=[c_in_b, c_in_b, c_in_t, c_in_t],
            explicit_uvs=[(u1, 0.0), (u0, 0.0), (u0, h_frac_a * 0.5), (u1, h_frac_b * 0.5)],
            smooth=True,
        )
        # Top rim thickness cap & bottom chime cap
        add_face(bm, uv_layer, col_layer, (st0, st1, it1, it0), top_n, MAT_WOOD, colors=[c_st_t, c_st_t, c_in_t, c_in_t], smooth=False)
        add_face(bm, uv_layer, col_layer, (ib0, ib1, sb1, sb0), -top_n, MAT_WOOD, colors=[c_st_b] * 4, smooth=False)

    # Solid recessed wooden bucket bottom disc (inner & outer faces)
    z_bot_in = 0.045
    z_bot_out = 0.020
    bot_in_ring = [
        m_bucket @ Vector((math.cos(i * 2.0 * math.pi / b_segs) * (b_r_bot - b_thick + 0.004),
                           math.sin(i * 2.0 * math.pi / b_segs) * (b_r_bot - b_thick + 0.004),
                           z_bot_in))
        for i in range(b_segs)
    ]
    bot_out_ring = [
        m_bucket @ Vector((math.cos(i * 2.0 * math.pi / b_segs) * (b_r_bot - b_thick + 0.004),
                           math.sin(i * 2.0 * math.pi / b_segs) * (b_r_bot - b_thick + 0.004),
                           z_bot_out))
        for i in range(b_segs)
    ]
    top_n_b = (rot_b @ Vector((0.0, 0.0, 1.0))).normalized()
    add_face(bm, uv_layer, col_layer, bot_in_ring, top_n_b, MAT_WOOD, colors=[ao_col(0.60, cool=0.18)] * b_segs, smooth=False)
    add_face(bm, uv_layer, col_layer, list(reversed(bot_out_ring)), -top_n_b, MAT_WOOD, colors=[ao_col(0.76, cool=0.06)] * b_segs, smooth=False)

    # 2 raised 3D riveted rusted-iron hoops encircling the bucket exterior (real radial thickness!)
    for hi, h_pos in enumerate((0.22, 0.72)):
        z0_h = b_h * h_pos - 0.017
        z1_h = b_h * h_pos + 0.017
        r0_in = b_r_bot + (b_r_top - b_r_bot) * (z0_h / b_h) - 0.002
        r1_in = b_r_bot + (b_r_top - b_r_bot) * (z1_h / b_h) - 0.002
        r0_out = r0_in + 0.013
        r1_out = r1_in + 0.013
        for si in range(b_segs):
            a0 = si * 2.0 * math.pi / b_segs
            a1 = (si + 1) * 2.0 * math.pi / b_segs
            am = 0.5 * (a0 + a1)
            ob0 = m_bucket @ Vector((math.cos(a0) * r0_out, math.sin(a0) * r0_out, z0_h))
            ob1 = m_bucket @ Vector((math.cos(a1) * r0_out, math.sin(a1) * r0_out, z0_h))
            ot1 = m_bucket @ Vector((math.cos(a1) * r1_out, math.sin(a1) * r1_out, z1_h))
            ot0 = m_bucket @ Vector((math.cos(a0) * r1_out, math.sin(a0) * r1_out, z1_h))
            ib0 = m_bucket @ Vector((math.cos(a0) * r0_in, math.sin(a0) * r0_in, z0_h))
            ib1 = m_bucket @ Vector((math.cos(a1) * r0_in, math.sin(a1) * r0_in, z0_h))
            it1 = m_bucket @ Vector((math.cos(a1) * r1_in, math.sin(a1) * r1_in, z1_h))
            it0 = m_bucket @ Vector((math.cos(a0) * r1_in, math.sin(a0) * r1_in, z1_h))
            out_n = (rot_b @ Vector((math.cos(am), math.sin(am), 0.0))).normalized()
            eu0, ev0, eu1, ev1 = iron_uv
            euv = [(eu0, ev0), (eu1, ev0), (eu1, ev1), (eu0, ev1)]
            add_face(bm, uv_layer, col_layer, (ob0, ob1, ot1, ot0), out_n, MAT_ROOF, [COL_IRON_DARK, COL_IRON_DARK, COL_IRON_RUST, COL_IRON_RUST], explicit_uvs=euv, smooth=True)
            add_face(bm, uv_layer, col_layer, (ot0, ot1, it1, it0), top_n_b, MAT_ROOF, [COL_IRON_RUST] * 4, explicit_uvs=euv, smooth=False)
            add_face(bm, uv_layer, col_layer, (ib0, ib1, ob1, ob0), -top_n_b, MAT_ROOF, [COL_IRON_DARK] * 4, explicit_uvs=euv, smooth=False)

        # 6 proud forged iron rivets around each hoop + riveted overlap clasp
        z_hm = 0.5 * (z0_h + z1_h)
        r_hm = 0.5 * (r0_out + r1_out)
        for ri in range(6):
            ra = ri * (2.0 * math.pi / 6.0) + hi * 0.4
            m_riv = (
                m_bucket
                @ Matrix.Translation(Vector((math.cos(ra) * (r_hm + 0.004), math.sin(ra) * (r_hm + 0.004), z_hm)))
                @ Matrix.Rotation(ra, 4, "Z")
            )
            add_transformed_box(
                bm, uv_layer, col_layer,
                0.011, 0.015, 0.015,
                m_riv, MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
                explicit_uv_box=iron_uv,
            )

    # 2 forged rusted-iron bail ears riveted to outer bucket rim (front +Y ear slightly bent outward!)
    for ear_sign, bend_deg in ((1.0, 18.0), (-1.0, -4.0)):
        m_ear = (
            m_bucket
            @ Matrix.Translation(Vector((0.0, ear_sign * (b_r_top + 0.006), b_h * 0.86)))
            @ Matrix.Rotation(math.radians(bend_deg), 4, "X")
        )
        add_transformed_box(
            bm, uv_layer, col_layer,
            0.036, 0.014, 0.072,
            m_ear, MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
            explicit_uv_box=iron_uv,
        )
        # Eye loop tab projecting past bucket rim to grip the bail wire
        add_transformed_box(
            bm, uv_layer, col_layer,
            0.028, 0.024, 0.028,
            m_ear @ Matrix.Translation(Vector((0.0, ear_sign * 0.012, 0.038))),
            MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
            explicit_uv_box=iron_uv,
        )

    # Curved rusted iron bail handle flopped loosely onto the stone apron well inside the rim
    bail_pts = [
        m_bucket @ Vector((0.0, b_r_top + 0.014, b_h * 0.90)),
        Vector((-0.86, -1.05, APRON_TOP_Z + 0.042)),
        Vector((-0.97, -0.96, APRON_TOP_Z + 0.018)),
        Vector((-0.98, -0.83, APRON_TOP_Z + 0.018)),
        Vector((-0.92, -0.74, APRON_TOP_Z + 0.040)),
        m_bucket @ Vector((0.0, -(b_r_top + 0.014), b_h * 0.90)),
    ]
    add_tube_path(
        bm, uv_layer, col_layer,
        bail_pts, 0.010, 6,
        MAT_ROOF, COL_IRON_DARK, COL_IRON_RUST,
        cap_start=True, cap_end=True,
        explicit_uv_box=iron_uv,
    )


def build_abandoned_well(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mats["Stone"])
    obj.data.materials.append(mats["Wood"])
    obj.data.materials.append(mats["Roof"])

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    build_apron_and_wellhead(bm, uv_layer, col_layer)
    build_mouth_planks(bm, uv_layer, col_layer)
    p_l_bot, p_l_top, p_r_bot, p_r_top = build_posts_and_roof(bm, uv_layer, col_layer)
    build_windlass_and_bucket(bm, uv_layer, col_layer, p_l_bot, p_l_top, p_r_bot, p_r_top)

    # Default smooth shading with selective ~43 deg edge splits + material seams so round
    # wellhead, windlass, rope, and bucket staves shade velvety smooth while masonry,
    # timbers, and shingle edges remain crisp!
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

    # Point image URIs cleanly to ../textures/abandoned_well_*.png
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "wood" in raw:
            name = "abandoned_well_wood.png"
        elif "roof" in raw:
            name = "abandoned_well_roof.png"
        else:
            name = "abandoned_well_stone.png"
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
    """Verify glTF bounds, PBR contract, COLOR_0 >= 0.27 linear (sRGB >= 0.55),
    no COLOR_1, zero node transforms, and outward normals in glTF Y-up space."""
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
    assert 3.3 <= maxs[1] <= 3.65, f"{asset_id}: above-ground max Y={maxs[1]} outside 3.3..3.65"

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
    check_dir("apron_bottom_down", "Stone", lambda c: c[1] < -1.18, axis=1, sign=-1.0)
    check_dir("apron_top_up", "Stone", lambda c: abs(c[1] - APRON_TOP_Z) < 1e-4 and math.hypot(c[0], c[2]) > 0.85, axis=1, sign=1.0)
    check_dir("shaft_floor_up", "Stone", lambda c: abs(c[1] - WELL_FLOOR_Z) < 1e-4 and math.hypot(c[0], c[2]) < 0.45, axis=1, sign=1.0)
    check_dir("roof_front_out", "Roof", lambda c: c[1] > 2.45 and c[2] > 0.25 and c[0] < 0.0, axis=2, sign=1.0)
    check_dir("roof_back_out", "Roof", lambda c: c[1] > 2.45 and c[2] < -0.25 and c[0] < 0.0, axis=2, sign=-1.0)

    # Verify shaft inner wall normals point INWARD toward well center (x=0, z=0)
    in_hits = 0
    in_wrong = 0
    for mname, cen, fn in tris_data:
        r_xz = math.hypot(cen[0], cen[2])
        if mname == "Stone" and 0.25 < cen[1] < 0.72 and 0.44 < r_xz < 0.58:
            radial = Vector((cen[0], 0.0, cen[2])).normalized()
            dot_r = fn.x * radial.x + fn.z * radial.z
            if dot_r < -0.55:
                in_hits += 1
            elif dot_r > 0.55:
                in_wrong += 1
    assert in_hits > 0 and in_wrong == 0, (
        f"{asset_id} shaft inner wall normal check FAILED (hits={in_hits}, wrong={in_wrong})"
    )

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
# Cycles studio preview (Front 3/4 + Back 3/4 with translucent Z = 0 datum)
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


def render_preview(well_obj: bpy.types.Object) -> str:
    """Render side-by-side Cycles preview:
    Left: Front-Right 3/4 (crumbling front-right curb, dry shaft & crooked planks,
          broken front-right cedar-shake roof exposing bare rafters & ridge pole,
          leaning +X post & rusted crank handle, tipped bucket on apron, -1.20 m footing).
    Right: Back-Left 3/4 (back-left crumbling capstone gap, sagging cedar-shake roof
          with upper-right notch, windlass & rope, buried -1.20 m stone apron).
    """
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    placements = [
        (well_obj, -2.35, -34.0, "well_front34"),
        (well_obj, 2.35, 146.0, "well_back34"),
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

    # Translucent prairie ground plane at Z = 0.0 m so buried -1.20 m stone apron reads clearly
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (11.0, 6.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("PrairieDatum", (0.52, 0.44, 0.24, 1.0), alpha=0.44))
    created.append(gplane)

    # Crisp white Z = 0 datum line along front edge
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -2.95, 0.0))
    dline = bpy.context.active_object
    dline.scale = (11.0, 0.032, 0.032)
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
    scene.render.resolution_y = 860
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
        bg.inputs[1].default_value = 0.88

    # Warm prairie afternoon key sun from front-left-above
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.95, 0.85)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-28))

    # Cool sky fill from front-right so dark shaft & exposed rafters stay readable
    bpy.ops.object.light_add(type="AREA", location=(6.0, -12.0, 5.5))
    fill = bpy.context.active_object
    fill.data.energy = 380.0
    fill.data.size = 10.0
    fill.data.color = (0.84, 0.91, 1.0)
    fill.rotation_euler = (math.radians(66), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.15
    height = span.z * 1.32
    visible_h = width * scene.render.resolution_y / scene.render.resolution_x
    if visible_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 100.0
    _aim_camera(
        cam,
        centre + Vector((0.0, -(span.y * 0.5 + 18.0), span.z * 1.08)),
        centre + Vector((0.0, 0.0, 0.10)),
    )
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 44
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
        "Wood": make_material("Wood", tex_paths["wood"]),
        "Roof": make_material("Roof", tex_paths["roof"]),
    }

    well = build_abandoned_well(mats)
    gltf_path = export_gltf(well, ASSET_ID)
    info = verify_gltf(gltf_path, ASSET_ID)

    print(
        f"VERIFIED {ASSET_ID}: tris={info['triangles']} mats={info['material_count']} "
        f"above_ground_m={info['above_ground_m']} aabb_min={info['aabb_min_m']} "
        f"aabb_size={info['aabb_size_m']} footprint_r={info['footprint_radius_m']} "
        f"c0=[{info['c0_min']}, {info['c0_max']}]"
    )
    for s in info["surfaces"]:
        print(f"  surface {s['material']}: {s['triangles']} tris")

    preview_path = render_preview(well)
    print(f"PREVIEW: {preview_path}")
    print("PP_ABANDONED_WELL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
