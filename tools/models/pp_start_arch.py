# SPDX-License-Identifier: CC0-1.0
"""Grand Alpine Village Start/Finish Arch (`pp_start_arch`) for Penguin Pass.

Slice A of docs/alpine-village.md: handcrafted alpine timber-and-granite
village gateway spanning a 6.0 m road at km 0.0 (start/finish line).

Geometry contract (Blender Z-up -> glTF Y-up via export_yup=True):
- Road span along X: straddles a 6.0 m road with >= 7.0 m clear width between
  inner stone pier faces (pier centres at X = +-4.18 m, inner edge |X| >= 3.56 m).
- Buried stone footings: ground collar at Blender Z = 0.0 m (glTF Y = 0.0 m),
  solid battered granite foundation extending down to Z = -2.40 m so the arch
  never floats on sloped valley roadsides (manifest: origin_at_base=false, lift_m=0.0).
- Vertical road clearance: >= 4.8 m under main timber tie-beam (Z = 5.12 m) and
  >= 4.7 m under festive 3D triangular bunting pennants (lowest tip Z >= 4.76 m).
- Total height: ~8.56 m above road datum (Z = -2.40 .. +8.56 m).
- Architecture: battered alpine granite piers with beveled water-table caps,
  forged-iron base shoes, heavy chamfered twin oak posts, bold 45-deg knee
  braces, heavy lintel tie-beam, steep pitched cross-gabled weathered slate
  canopy roof with real slab thickness, warm timber soffits, exposed rafter
  tails and purlins, carved gable bargeboards, dual-sided heraldic Penguin Pass
  crest plaques mounted in the front & back gable pediments, and crisp solid 3D
  triangular bunting pennants (sun, ember, snow).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_start_arch.py"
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

ASSET_ID = "pp_start_arch"

# ---------------------------------------------------------------------------
# Palette (sRGB, aligned with docs/alpine-village.md & docs/art-direction.md)
# Note: start_arch_paint.png sits at ~0.855 sRGB (strictly inside 0.18..0.88),
# so dark paint vertex colours are calibrated to keep rendered sRGB >= 0.18.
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


def rgba(c: tuple[float, float, float], scale: float = 1.0) -> tuple[float, float, float, float]:
    return (
        clamp01(c[0] * scale),
        clamp01(c[1] * scale),
        clamp01(c[2] * scale),
        1.0,
    )


# Forged iron & dark ink heraldic shield (multiplied by ~0.855 paint tex -> ~#28354A)
COL_INK = hex_srgb(0x2F3F57)
COL_INK_SHADE = hex_srgb(0x29374D)
COL_IRON = hex_srgb(0x36445A)
COL_IRON_SHADE = hex_srgb(0x2E3B4F)
# Festive travel-poster accents
COL_SUN = hex_srgb(0xFFD166)
COL_EMBER = hex_srgb(0xF08A4B)
COL_SNOW = hex_srgb(0xF4F8FF)

# Material slots
MAT_STONE = 0
MAT_TIMBER = 1
MAT_ROOF = 2
MAT_PAINT = 3

# ---------------------------------------------------------------------------
# Architectural dimensions (Blender Z-up, 1 unit = 1 m)
# ---------------------------------------------------------------------------

PIER_X = 4.18            # Pier centres at X = +-4.18 m
FOOT_Z0 = -2.40          # Buried stone foundation bottom
PIER_SHAFT_Z1 = 1.04     # Top of battered granite shaft
PIER_CAP_Z1 = 1.24       # Top of beveled granite water-table cap

POST_Y = 0.26            # Twin timber post centres at Y = +-0.26 m
POST_HALF = 0.13         # 0.26 m x 0.26 m chamfered oak posts
POST_CHAMF = 0.024
POST_Z1 = 5.56           # Top of oak post seated under roof bolster

BEAM_Z0 = 5.12           # Underside of main timber tie-beam (>= 4.80 m!)
BEAM_Z1 = 5.54           # Top of main timber tie-beam
BEAM_HALF_X = 4.74       # Projecting mortised beam tails past piers
BEAM_HALF_Y = 0.40

# Steep pitched cross-gabled alpine weathered slate canopy roof:
# Both main roof (ridge along X) and central cross-gable (ridge along Y) share
# the exact same eave height and steep alpine pitch -> exact straight valleys!
ROOF_EAVE_Z = 5.62
ROOF_SLOPE = 1.05        # ~46.4 deg steep Swiss/Tyrolean slate pitch
ROOF_DZ = 0.20           # Real vertical roof slab thickness
ROOF_SLOPE_K = math.hypot(1.0, ROOF_SLOPE)

MAIN_HALF_X = 4.96       # Outer left/right gable overhang
MAIN_HALF_Y = 1.38       # Front/back main canopy eave overhang
MAIN_RIDGE_Z = ROOF_EAVE_Z + ROOF_SLOPE * MAIN_HALF_Y  # 7.069 m

CROSS_HALF_X = 2.48      # Central cross-gable eave half-span
CROSS_HALF_Y = 1.56      # Central cross-gable proud front/back projection
CROSS_VALLEY_X0 = CROSS_HALF_X - MAIN_HALF_Y           # 1.10 m (exact valley at y=0)
CROSS_RIDGE_Z = ROOF_EAVE_Z + ROOF_SLOPE * CROSS_HALF_X  # 8.224 m

STONE_BLOCK_W = 0.46
STONE_BLOCK_H = 0.26


def main_roof_z(y: float) -> float:
    return ROOF_EAVE_Z + ROOF_SLOPE * (MAIN_HALF_Y - abs(y))


def cross_roof_z(x: float) -> float:
    return ROOF_EAVE_Z + ROOF_SLOPE * (CROSS_HALF_X - abs(x))


# ---------------------------------------------------------------------------
# Deterministic periodic noise & 512x512 seamless matte painterly textures
# Strict sRGB luminance contract: 0.18..0.88 on every texture.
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
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, filename)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    avg_lum = sum_lum / (size * size)
    print(f"wrote {path} (luma min={min_lum:.3f} avg={avg_lum:.3f} max={max_lum:.3f})")
    assert 0.18 <= min_lum and max_lum <= 0.88, (
        f"{filename} sRGB luma [{min_lum:.3f}, {max_lum:.3f}] outside 0.18..0.88!"
    )
    return path


def generate_textures() -> dict[str, str]:
    """Generate four 512x512 seamless matte painterly textures (start_arch_*)."""
    # 1) start_arch_stone.png — hand-dressed alpine granite ashlar (#7A838E - #98A2AD)
    base_stone = hex_srgb(0x88919B)
    row_cuts = (
        (0.00, 0.27, 0.53, 0.78, 1.00),
        (0.00, 0.20, 0.48, 0.73, 1.00),
        (0.00, 0.30, 0.57, 0.83, 1.00),
        (0.00, 0.18, 0.45, 0.74, 1.00),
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
        h_cool = _hash2(col + 15, row + 7, 3.3)
        h_warm = _hash2(col + 29, row + 11, 5.7)

        tone = 0.86 + 0.24 * h_blk
        cool = (h_cool - 0.5) * 0.042
        warm = (h_warm - 0.5) * 0.028

        n_broad = _fbm(u, v, 5, 5, 3, 4.8)
        n_facet = _fbm(u, v, 10, 10, 2, 10.9)
        grain = 0.92 + 0.12 * n_broad + 0.04 * (n_facet - 0.5)

        bevel = 1.0 + 0.065 * clamp01((v_loc - 0.80) / 0.14) - 0.065 * clamp01((0.16 - v_loc) / 0.12)

        edge_v = min(v_loc, 1.0 - v_loc)
        edge_u = min(uu - u0, u1 - uu) * rows
        mortar_w = 0.052
        m_fac = min(clamp01(edge_v / mortar_w), clamp01(edge_u / mortar_w))
        m_smooth = m_fac * m_fac * (3.0 - 2.0 * m_fac)

        sr = (base_stone[0] + warm - cool * 0.35) * tone * grain * bevel
        sg = (base_stone[1] + warm * 0.35) * tone * grain * bevel
        sb = (base_stone[2] + cool - warm * 0.25) * tone * grain * bevel

        mr, mg, mb = 0.36, 0.40, 0.45
        return (
            mr + (sr - mr) * m_smooth,
            mg + (sg - mg) * m_smooth,
            mb + (sb - mb) * m_smooth,
        )

    # 2) start_arch_timber.png — warm alpine oak / chestnut (#7C5334 - #9E6D44)
    base_oak = hex_srgb(0x9E6B40)

    def timber_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 4
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 5, 4.1)
        h2 = _hash2(plank + 13, 9, 8.3)

        tone = 0.90 + 0.18 * h1
        warm = (h2 - 0.5) * 0.036

        u_warp = (u + (_fbm(u, v, 4, 2, 2, 12.7) - 0.5) * 0.04) % 1.0
        fib_broad = _fbm(u_warp, v, 10, 2, 3, 18.4)
        fib_fine = _fbm(u_warp, v, 24, 4, 2, 26.2)
        grain = 0.89 + 0.16 * fib_broad + 0.05 * (fib_fine - 0.5)

        edge = min(u_loc, 1.0 - u_loc)
        seam = 0.80 + 0.20 * clamp01(edge / 0.05)

        weather = 0.95 + 0.05 * math.sin(v * 2.0 * math.pi + h1 * 4.5)
        scale = tone * grain * seam * weather

        return (
            (base_oak[0] + warm) * scale,
            (base_oak[1] + warm * 0.45) * scale,
            (base_oak[2] - warm * 0.30) * scale,
        )

    # 3) start_arch_roof.png — weathered alpine slate shingles (#3B485B - #4C5C73)
    base_slate = hex_srgb(0x47576E)

    def roof_px(u: float, v: float) -> tuple[float, float, float]:
        courses = 6
        tiles = 5
        wob_v = (_fbm(u, v, 6, 4, 2, 21.3) - 0.5) * 0.010
        vv = (v + wob_v) % 1.0
        course = int(vv * courses) % courses
        v_loc = (vv * courses) % 1.0

        u_shift = (u + (0.5 / tiles if (course % 2) == 1 else 0.0)) % 1.0
        tile = int(u_shift * tiles) % tiles
        u_loc = (u_shift * tiles) % 1.0

        h_val = _hash2(tile, course, 3.7)
        h_blue = _hash2(tile + 19, course + 11, 7.1)
        tone = 0.88 + 0.24 * h_val
        blue_shift = (h_blue - 0.5) * 0.045

        n_slate = _fbm(u, v, 8, 12, 3, 15.6)
        grain = 0.93 + 0.12 * n_slate

        lip_shadow = 0.78 + 0.22 * clamp01((1.0 - v_loc) / 0.14)
        lip_highlight = 1.0 + 0.08 * clamp01((0.14 - v_loc) / 0.12)

        edge_u = min(u_loc, 1.0 - u_loc)
        gap_u = 0.82 + 0.18 * clamp01(edge_u / 0.045)

        fac = tone * grain * lip_shadow * lip_highlight * gap_u
        return (
            (base_slate[0] - blue_shift * 0.30) * fac,
            (base_slate[1] + blue_shift * 0.05) * fac,
            (base_slate[2] + blue_shift * 0.65) * fac,
        )

    # 4) start_arch_paint.png — matte painterly enamel/plaster strictly inside 0.18..0.88
    def paint_px(u: float, v: float) -> tuple[float, float, float]:
        n1 = _fbm(u, v, 6, 6, 3, 33.7)
        n2 = _fbm(u, v, 14, 10, 2, 49.1)
        brush = 0.835 + 0.028 * n1 + 0.014 * n2
        r = brush + 0.003 * (n1 - 0.5)
        g = brush
        b = brush + 0.004 * (0.5 - n1)
        return (r, g, b)

    return {
        "stone": _paint_png("start_arch_stone.png", 512, stone_px),
        "timber": _paint_png("start_arch_timber.png", 512, timber_px),
        "roof": _paint_png("start_arch_roof.png", 512, roof_px),
        "paint": _paint_png("start_arch_paint.png", 512, paint_px),
    }


# ---------------------------------------------------------------------------
# Geometry helpers (outward-wound directly, world-aligned UVs, sRGB vertex Col)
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
    return (across / 0.85, along / 1.45)


def _roof_main_uv(p: Vector) -> tuple[float, float]:
    """Main roof (ridge along X, slopes down +-Y): U along X, V up slope from eave."""
    u = p.x / 1.55
    v = (MAIN_HALF_Y - abs(p.y)) * ROOF_SLOPE_K / 1.65
    return (u, v)


def _roof_cross_uv(p: Vector) -> tuple[float, float]:
    """Cross-gable roof (ridge along Y, slopes down +-X): U along Y, V up slope from eave."""
    u = p.y / 1.55
    v = (CROSS_HALF_X - abs(p.x)) * ROOF_SLOPE_K / 1.65
    return (u, v)


def _paint_uv(p: Vector, n: Vector) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x * 0.70, p.y * 0.70)
    if ay >= ax:
        return (p.x * 0.70, p.z * 0.70)
    return (p.y * 0.70, p.z * 0.70)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    corners,
    expected_normal,
    material: int,
    colors=None,
    uv_mode: str = "auto",
    grain_axis: str = "z",
    explicit_uvs=None,
) -> None:
    """Add one outward-facing polygon; flips winding if dot(n, expected) < 0."""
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
        elif uv_mode == "stone":
            loop[uv_layer].uv = _stone_uv(p, n)
        elif uv_mode == "timber":
            loop[uv_layer].uv = _timber_uv(p, n, grain_axis)
        elif uv_mode == "roof_main":
            loop[uv_layer].uv = _roof_main_uv(p)
        elif uv_mode == "roof_cross":
            loop[uv_layer].uv = _roof_cross_uv(p)
        elif uv_mode == "paint":
            loop[uv_layer].uv = _paint_uv(p, n)
        else:
            if material == MAT_STONE:
                loop[uv_layer].uv = _stone_uv(p, n)
            elif material == MAT_TIMBER:
                loop[uv_layer].uv = _timber_uv(p, n, grain_axis)
            elif material == MAT_ROOF:
                loop[uv_layer].uv = _roof_main_uv(p)
            else:
                loop[uv_layer].uv = _paint_uv(p, n)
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
    col_bot: tuple[float, float, float, float] = (0.90, 0.90, 0.90, 1.0),
    col_top: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0),
    uv_mode: str = "auto",
    grain_axis: str = "auto",
    skip_bottom: bool = False,
    skip_top: bool = False,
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

    faces = [
        ((c000, c100, c101, c001), Vector((0, -1, 0)), [col_bot, col_bot, col_top, col_top]),
        ((c100, c110, c111, c101), Vector((1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ((c110, c010, c011, c111), Vector((0, 1, 0)), [col_bot, col_bot, col_top, col_top]),
        ((c010, c000, c001, c011), Vector((-1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
    ]
    if not skip_top:
        faces.append(((c001, c101, c111, c011), Vector((0, 0, 1)), [col_top] * 4))
    if not skip_bottom:
        faces.append(((c000, c010, c110, c100), Vector((0, 0, -1)), [col_bot] * 4))

    for pts, n, cols in faces:
        add_face(
            bm, uv_layer, col_layer, pts, n, material,
            colors=cols, uv_mode=uv_mode, grain_axis=grain_axis,
        )


def chamfer_ring_pts(
    cx: float,
    cy: float,
    hx: float,
    hy: float,
    chamfer: float,
    z: float,
) -> list[Vector]:
    c = min(chamfer, hx * 0.45, hy * 0.45)
    raw = [
        (cx - hx + c, cy - hy),
        (cx + hx - c, cy - hy),
        (cx + hx, cy - hy + c),
        (cx + hx, cy + hy - c),
        (cx + hx - c, cy + hy),
        (cx - hx + c, cy + hy),
        (cx - hx, cy + hy - c),
        (cx - hx, cy - hy + c),
    ]
    return [Vector((x, y, z)) for x, y in raw]


def add_loft_ring(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    ring0: list[Vector],
    ring1: list[Vector],
    cx: float,
    cy: float,
    material: int,
    col0: tuple[float, float, float, float],
    col1: tuple[float, float, float, float],
    uv_mode: str = "auto",
    grain_axis: str = "z",
) -> None:
    n_pts = len(ring0)
    z_mid = 0.5 * (sum(p.z for p in ring0) + sum(p.z for p in ring1)) / n_pts
    centre = Vector((cx, cy, z_mid))
    for i in range(n_pts):
        j = (i + 1) % n_pts
        quad = (ring0[i], ring0[j], ring1[j], ring1[i])
        mid = (ring0[i] + ring0[j] + ring1[j] + ring1[i]) * 0.25
        radial = Vector((mid.x - centre.x, mid.y - centre.y, 0.0))
        e1 = ring0[j] - ring0[i]
        e2 = ring1[i] - ring0[i]
        cand = e1.cross(e2)
        if cand.length < 1e-8:
            continue
        cand.normalize()
        r0 = math.hypot(ring0[i].x - cx, ring0[i].y - cy)
        r1 = math.hypot(ring1[i].x - cx, ring1[i].y - cy)
        dz = ring1[i].z - ring0[i].z
        if abs(dz) < 1e-4:
            exp = Vector((0.0, 0.0, 1.0 if r1 < r0 else -1.0))
        else:
            exp = cand if cand.dot(radial) >= 0.0 else -cand
        add_face(
            bm, uv_layer, col_layer, quad, exp, material,
            colors=[col0, col0, col1, col1],
            uv_mode=uv_mode, grain_axis=grain_axis,
        )


def add_ring_cap(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    ring: list[Vector],
    up: bool,
    material: int,
    col: tuple[float, float, float, float],
    uv_mode: str = "auto",
    grain_axis: str = "z",
) -> None:
    pts = list(ring) if up else list(reversed(ring))
    exp = Vector((0.0, 0.0, 1.0 if up else -1.0))
    for i in range(1, len(pts) - 1):
        add_face(
            bm, uv_layer, col_layer, (pts[0], pts[i], pts[i + 1]), exp,
            material, colors=[col, col, col], uv_mode=uv_mode, grain_axis=grain_axis,
        )


def add_oriented_beam_xz(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    width_in_plane: float,
    thickness_y: float,
    material: int,
    col0: tuple[float, float, float, float],
    col1: tuple[float, float, float, float],
    uv_mode: str = "timber",
    cap_ends: bool = True,
) -> None:
    """Solid rectangular beam from p0 to p1 in the X-Z plane (centred at p0.y)."""
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    d = axis / length
    perp = Vector((-d.z, 0.0, d.x)).normalized() * (width_in_plane * 0.5)
    hy = Vector((0.0, thickness_y * 0.5, 0.0))

    b = [p0 - perp - hy, p0 + perp - hy, p0 + perp + hy, p0 - perp + hy]
    t = [p1 - perp - hy, p1 + perp - hy, p1 + perp + hy, p1 - perp + hy]
    centre = (p0 + p1) * 0.5

    def beam_uv(p: Vector) -> tuple[float, float]:
        rel = p - p0
        along = rel.dot(d)
        across = rel.dot(perp.normalized()) + (p.y - p0.y)
        return (across / 0.80, along / 1.45)

    for i in range(4):
        j = (i + 1) % 4
        quad = (b[i], b[j], t[j], t[i])
        mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
        out_hint = mid - centre
        out_hint -= d * out_hint.dot(d)
        uvs = [beam_uv(pt) for pt in quad]
        add_face(
            bm, uv_layer, col_layer, quad, out_hint, material,
            colors=[col0, col0, col1, col1],
            uv_mode=uv_mode, explicit_uvs=uvs,
        )
    if cap_ends:
        add_face(bm, uv_layer, col_layer, (b[0], b[3], b[2], b[1]), -d, material, [col0] * 4, uv_mode)
        add_face(bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), d, material, [col1] * 4, uv_mode)


def add_oriented_beam_yz(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    width_in_plane: float,
    thickness_x: float,
    material: int,
    col0: tuple[float, float, float, float],
    col1: tuple[float, float, float, float],
    uv_mode: str = "timber",
    cap_ends: bool = True,
) -> None:
    """Solid rectangular beam from p0 to p1 in the Y-Z plane (centred at p0.x)."""
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    d = axis / length
    perp = Vector((0.0, -d.z, d.y)).normalized() * (width_in_plane * 0.5)
    hx = Vector((thickness_x * 0.5, 0.0, 0.0))

    b = [p0 - perp - hx, p0 + perp - hx, p0 + perp + hx, p0 - perp + hx]
    t = [p1 - perp - hx, p1 + perp - hx, p1 + perp + hx, p1 - perp + hx]
    centre = (p0 + p1) * 0.5

    def beam_uv(p: Vector) -> tuple[float, float]:
        rel = p - p0
        along = rel.dot(d)
        across = rel.dot(perp.normalized()) + (p.x - p0.x)
        return (across / 0.80, along / 1.45)

    for i in range(4):
        j = (i + 1) % 4
        quad = (b[i], b[j], t[j], t[i])
        mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
        out_hint = mid - centre
        out_hint -= d * out_hint.dot(d)
        uvs = [beam_uv(pt) for pt in quad]
        add_face(
            bm, uv_layer, col_layer, quad, out_hint, material,
            colors=[col0, col0, col1, col1],
            uv_mode=uv_mode, explicit_uvs=uvs,
        )
    if cap_ends:
        add_face(bm, uv_layer, col_layer, (b[0], b[3], b[2], b[1]), -d, material, [col0] * 4, uv_mode)
        add_face(bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), d, material, [col1] * 4, uv_mode)


def add_extruded_poly_y(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts_xz: list[tuple[float, float]],
    y_back: float,
    y_front: float,
    material: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    uv_mode: str = "paint",
    grain_axis: str = "z",
    cap_back: bool = True,
) -> None:
    """Extrude a convex CCW polygon in the X-Z plane along Y from y_back to y_front."""
    n = len(pts_xz)
    z_min = min(z for _, z in pts_xz)
    z_max = max(z for _, z in pts_xz)
    z_span = max(1e-4, z_max - z_min)
    cx = sum(x for x, _ in pts_xz) / n
    cz = sum(z for _, z in pts_xz) / n

    def col_at(z: float) -> tuple[float, float, float, float]:
        t = clamp01((z - z_min) / z_span)
        return (
            col_bot[0] + (col_top[0] - col_bot[0]) * t,
            col_bot[1] + (col_top[1] - col_bot[1]) * t,
            col_bot[2] + (col_top[2] - col_bot[2]) * t,
            1.0,
        )

    front_sign = 1.0 if y_front > y_back else -1.0
    front_pts = [Vector((x, y_front, z)) for x, z in pts_xz]
    back_pts = [Vector((x, y_back, z)) for x, z in pts_xz]
    cols = [col_at(z) for _, z in pts_xz]

    for i in range(1, n - 1):
        add_face(
            bm, uv_layer, col_layer,
            (front_pts[0], front_pts[i], front_pts[i + 1]),
            (0.0, front_sign, 0.0), material,
            colors=[cols[0], cols[i], cols[i + 1]],
            uv_mode=uv_mode, grain_axis=grain_axis,
        )
    if cap_back:
        for i in range(1, n - 1):
            add_face(
                bm, uv_layer, col_layer,
                (back_pts[0], back_pts[i + 1], back_pts[i]),
                (0.0, -front_sign, 0.0), material,
                colors=[cols[0], cols[i + 1], cols[i]],
                uv_mode=uv_mode, grain_axis=grain_axis,
            )

    for i in range(n):
        j = (i + 1) % n
        quad = (back_pts[i], back_pts[j], front_pts[j], front_pts[i])
        mid_x = 0.5 * (pts_xz[i][0] + pts_xz[j][0])
        mid_z = 0.5 * (pts_xz[i][1] + pts_xz[j][1])
        out_n = Vector((mid_x - cx, 0.0, mid_z - cz))
        ex = pts_xz[j][0] - pts_xz[i][0]
        ez = pts_xz[j][1] - pts_xz[i][1]
        en = Vector((ez, 0.0, -ex))
        if en.dot(out_n) < 0.0:
            en = -en
        add_face(
            bm, uv_layer, col_layer, quad, en, material,
            colors=[cols[i], cols[j], cols[j], cols[i]],
            uv_mode=uv_mode, grain_axis=grain_axis,
        )


def add_extruded_poly_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts_yz: list[tuple[float, float]],
    x_back: float,
    x_front: float,
    material: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    uv_mode: str = "paint",
    grain_axis: str = "x",
    cap_back: bool = True,
) -> None:
    """Extrude a convex polygon in the Y-Z plane along X from x_back to x_front."""
    n = len(pts_yz)
    z_min = min(z for _, z in pts_yz)
    z_max = max(z for _, z in pts_yz)
    z_span = max(1e-4, z_max - z_min)
    cy = sum(y for y, _ in pts_yz) / n
    cz = sum(z for _, z in pts_yz) / n

    def col_at(z: float) -> tuple[float, float, float, float]:
        t = clamp01((z - z_min) / z_span)
        return (
            col_bot[0] + (col_top[0] - col_bot[0]) * t,
            col_bot[1] + (col_top[1] - col_bot[1]) * t,
            col_bot[2] + (col_top[2] - col_bot[2]) * t,
            1.0,
        )

    front_sign = 1.0 if x_front > x_back else -1.0
    front_pts = [Vector((x_front, y, z)) for y, z in pts_yz]
    back_pts = [Vector((x_back, y, z)) for y, z in pts_yz]
    cols = [col_at(z) for _, z in pts_yz]

    for i in range(1, n - 1):
        add_face(
            bm, uv_layer, col_layer,
            (front_pts[0], front_pts[i], front_pts[i + 1]),
            (front_sign, 0.0, 0.0), material,
            colors=[cols[0], cols[i], cols[i + 1]],
            uv_mode=uv_mode, grain_axis=grain_axis,
        )
    if cap_back:
        for i in range(1, n - 1):
            add_face(
                bm, uv_layer, col_layer,
                (back_pts[0], back_pts[i + 1], back_pts[i]),
                (-front_sign, 0.0, 0.0), material,
                colors=[cols[0], cols[i + 1], cols[i]],
                uv_mode=uv_mode, grain_axis=grain_axis,
            )

    for i in range(n):
        j = (i + 1) % n
        quad = (back_pts[i], back_pts[j], front_pts[j], front_pts[i])
        mid_y = 0.5 * (pts_yz[i][0] + pts_yz[j][0])
        mid_z = 0.5 * (pts_yz[i][1] + pts_yz[j][1])
        out_n = Vector((0.0, mid_y - cy, mid_z - cz))
        ey = pts_yz[j][0] - pts_yz[i][0]
        ez = pts_yz[j][1] - pts_yz[i][1]
        en = Vector((0.0, ez, -ey))
        if en.dot(out_n) < 0.0:
            en = -en
        add_face(
            bm, uv_layer, col_layer, quad, en, material,
            colors=[cols[i], cols[j], cols[j], cols[i]],
            uv_mode=uv_mode, grain_axis=grain_axis,
        )


# ---------------------------------------------------------------------------
# Build pp_start_arch
# ---------------------------------------------------------------------------


def build_start_arch(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mats["Stone"])   # slot 0
    obj.data.materials.append(mats["Timber"])  # slot 1
    obj.data.materials.append(mats["Roof"])    # slot 2
    obj.data.materials.append(mats["Paint"])   # slot 3

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Calibrated AO tints (keep sRGB >= 0.68 so exported linear COLOR_0 never crushes)
    c_st_root = (0.76, 0.77, 0.80, 1.0)
    c_st_base = (0.88, 0.89, 0.91, 1.0)
    c_st_mid = (0.95, 0.95, 0.97, 1.0)
    c_st_top = (1.00, 1.00, 1.00, 1.0)

    c_oak_shade = (0.80, 0.78, 0.76, 1.0)
    c_oak_mid = (0.92, 0.91, 0.89, 1.0)
    c_oak_top = (1.00, 0.99, 0.97, 1.0)

    c_roof_eave = (0.86, 0.88, 0.92, 1.0)
    c_roof_mid = (0.94, 0.95, 0.98, 1.0)
    c_roof_ridge = (1.00, 1.00, 1.00, 1.0)

    c_iron_b = rgba(COL_IRON_SHADE, 1.00)
    c_iron_t = rgba(COL_IRON, 1.04)
    c_ink_b = rgba(COL_INK_SHADE, 1.00)
    c_ink_t = rgba(COL_INK, 1.05)
    c_sun_b = rgba(COL_SUN, 0.95)
    c_sun_t = rgba(COL_SUN, 1.00)
    c_ember_b = rgba(COL_EMBER, 0.95)
    c_ember_t = rgba(COL_EMBER, 1.00)
    c_snow_b = rgba(COL_SNOW, 0.95)
    c_snow_t = rgba(COL_SNOW, 1.00)

    # =========================================================================
    # 1) Massive Battered Alpine Granite Piers + Beveled Water-Table Caps
    #    & Twin Chamfered Oak Timber Posts + 45-deg Knee Braces
    # =========================================================================
    for side in (-1.0, 1.0):
        px = side * PIER_X  # +-4.18 m

        # Buried granite footing (Z = -2.40 .. 0.00 m) & battered shaft (0.00 .. 1.04 m)
        # Inner edge at Z = 0.00 is |X| = 4.18 - 0.62 = 3.56 m -> 7.12 m clear width!
        r_f0 = chamfer_ring_pts(px, 0.0, 0.72, 0.74, 0.090, FOOT_Z0)
        r_f1 = chamfer_ring_pts(px, 0.0, 0.62, 0.64, 0.080, 0.00)
        r_f2 = chamfer_ring_pts(px, 0.0, 0.59, 0.61, 0.075, 0.10)
        r_f3 = chamfer_ring_pts(px, 0.0, 0.50, 0.56, 0.068, PIER_SHAFT_Z1)

        add_ring_cap(bm, uv, col, r_f0, False, MAT_STONE, c_st_root, uv_mode="stone")
        add_loft_ring(bm, uv, col, r_f0, r_f1, px, 0.0, MAT_STONE, c_st_root, c_st_base, "stone")
        add_loft_ring(bm, uv, col, r_f1, r_f2, px, 0.0, MAT_STONE, c_st_base, c_st_mid, "stone")
        add_loft_ring(bm, uv, col, r_f2, r_f3, px, 0.0, MAT_STONE, c_st_base, c_st_mid, "stone")

        # Overhanging beveled stone water-table cap (Z = 1.04 .. 1.24 m)
        # Inner overhang edge |X| = 4.18 - 0.58 = 3.60 m -> 7.20 m clear!
        r_c0 = chamfer_ring_pts(px, 0.0, 0.58, 0.64, 0.078, PIER_SHAFT_Z1)
        r_c1 = chamfer_ring_pts(px, 0.0, 0.58, 0.64, 0.078, PIER_SHAFT_Z1 + 0.085)
        r_c2 = chamfer_ring_pts(px, 0.0, 0.44, 0.52, 0.058, PIER_CAP_Z1)

        add_loft_ring(bm, uv, col, r_f3, r_c0, px, 0.0, MAT_STONE, c_st_root, c_st_base, "stone")
        add_loft_ring(bm, uv, col, r_c0, r_c1, px, 0.0, MAT_STONE, c_st_mid, c_st_top, "stone")
        add_loft_ring(bm, uv, col, r_c1, r_c2, px, 0.0, MAT_STONE, c_st_mid, c_st_top, "stone")
        add_ring_cap(bm, uv, col, r_c2, True, MAT_STONE, c_st_top, uv_mode="stone")

        # Forged dark-iron base anchor plate spanning twin posts on cap (Z = 1.24..1.30 m)
        add_box(
            bm, uv, col,
            px - 0.25, px + 0.25, -0.46, 0.46,
            PIER_CAP_Z1, PIER_CAP_Z1 + 0.06,
            MAT_PAINT, col_bot=c_iron_b, col_top=c_iron_t, uv_mode="paint",
        )

        # Twin chamfered oak posts per pier (front Y = -0.26, back Y = +0.26)
        for py_sign in (-1.0, 1.0):
            py = py_sign * POST_Y

            # Forged-iron flanged base shoe cradling each oak post (Z = 1.30..1.58 m)
            add_box(
                bm, uv, col,
                px - 0.16, px + 0.16, py - 0.16, py + 0.16,
                PIER_CAP_Z1 + 0.06, PIER_CAP_Z1 + 0.34,
                MAT_PAINT, col_bot=c_iron_b, col_top=c_iron_t, uv_mode="paint",
            )

            # Heavy chamfered oak upright shaft (Z = 1.56..5.56 m)
            r_pb = chamfer_ring_pts(px, py, POST_HALF, POST_HALF, POST_CHAMF, PIER_CAP_Z1 + 0.33)
            r_pt = chamfer_ring_pts(px, py, POST_HALF, POST_HALF, POST_CHAMF, POST_Z1)
            add_loft_ring(bm, uv, col, r_pb, r_pt, px, py, MAT_TIMBER, c_oak_shade, c_oak_top, "timber", "z")
            add_ring_cap(bm, uv, col, r_pt, True, MAT_TIMBER, c_oak_top, uv_mode="timber", grain_axis="z")

            # Bold 45-degree diagonal oak knee brace into main tie-beam underside
            p_col = Vector((side * (PIER_X - 0.09), py, 3.89))
            p_beam = Vector((side * (PIER_X - 1.35), py, BEAM_Z0 + 0.03))
            add_oriented_beam_xz(
                bm, uv, col,
                p_col, p_beam,
                width_in_plane=0.22, thickness_y=0.19,
                material=MAT_TIMBER, col0=c_oak_shade, col1=c_oak_top, uv_mode="timber",
            )

        # Horizontal oak spacer cross-ties locking the twin posts into one rigid bent
        for tz0, tz1 in ((2.58, 2.78), (3.86, 4.08)):
            add_box(
                bm, uv, col,
                px - 0.10, px + 0.10, -POST_Y + 0.10, POST_Y - 0.10,
                tz0, tz1,
                MAT_TIMBER, col_bot=c_oak_shade, col_top=c_oak_mid, uv_mode="timber", grain_axis="y",
            )

        # Forged-iron twin-post tie bands at brace socket (Z = 3.84..3.96) and beam seat (Z = 5.02..5.14)
        for cz0, cz1 in ((3.84, 3.96), (5.02, 5.14)):
            add_box(
                bm, uv, col,
                px - 0.16, px + 0.16, -0.42, 0.42,
                cz0, cz1,
                MAT_PAINT, col_bot=c_iron_b, col_top=c_iron_t, uv_mode="paint",
            )

        # Heavy oak bolster corbel beam running along Y atop the twin posts (supports deep eaves!)
        add_box(
            bm, uv, col,
            px - 0.18, px + 0.18, -1.16, 1.16,
            5.34, 5.62,
            MAT_TIMBER, col_bot=c_oak_shade, col_top=c_oak_top, uv_mode="timber", grain_axis="y",
        )

        # Forged-iron gusset bracket where knee braces meet the tie-beam
        gx = side * (PIER_X - 1.32)
        add_box(
            bm, uv, col,
            gx - 0.12, gx + 0.12, -0.43, 0.43,
            BEAM_Z0 - 0.02, BEAM_Z0 + 0.14,
            MAT_PAINT, col_bot=c_iron_b, col_top=c_iron_t, uv_mode="paint",
        )

    # =========================================================================
    # 2) Heavy Main Timber Lintel / Tie-Beam (Z = 5.12 .. 5.54 m, >= 4.8 m clear!)
    # =========================================================================
    add_box(
        bm, uv, col,
        -BEAM_HALF_X, BEAM_HALF_X, -BEAM_HALF_Y, BEAM_HALF_Y,
        BEAM_Z0, BEAM_Z1,
        MAT_TIMBER, col_bot=c_oak_shade, col_top=c_oak_top, uv_mode="timber", grain_axis="x",
    )
    # Stepped chamfered cornice rails + crisp warm `sun` gold alpine accent fillet
    for y_sign in (-1.0, 1.0):
        y_in = y_sign * (BEAM_HALF_Y - 0.01)
        y_out = y_sign * (BEAM_HALF_Y + 0.08)
        ya, yb = (y_in, y_out) if y_sign > 0 else (y_out, y_in)
        add_box(
            bm, uv, col,
            -BEAM_HALF_X + 0.08, BEAM_HALF_X - 0.08, ya, yb,
            BEAM_Z0 + 0.06, BEAM_Z1 - 0.04,
            MAT_TIMBER, col_bot=c_oak_mid, col_top=c_oak_top, uv_mode="timber", grain_axis="x",
        )
        y_ti = y_sign * (BEAM_HALF_Y + 0.075)
        y_to = y_sign * (BEAM_HALF_Y + 0.098)
        ta, tb = (y_ti, y_to) if y_sign > 0 else (y_to, y_ti)
        add_box(
            bm, uv, col,
            -3.75, 3.75, ta, tb,
            BEAM_Z0 + 0.17, BEAM_Z0 + 0.25,
            MAT_PAINT, col_bot=c_sun_b, col_top=c_sun_t, uv_mode="paint",
        )

    # =========================================================================
    # 3) Steep Pitched Cross-Gabled Weathered Slate Canopy Roof
    #    - Main canopy wings: ridge along X, steep slate slopes facing +-Y
    #      so approaching riders see sweeping weathered slate shingles!
    #    - Central alpine gable pediment: ridge along Y, peaking at Z = 8.22 m
    #      (8.56 m with crest finial), exact straight valley intersections!
    #    - Real 0.20 m slab thickness, warm oak soffits, exposed rafter tails,
    #      projecting purlins, and carved gable bargeboards.
    # =========================================================================
    n_main_mag = math.hypot(ROOF_SLOPE, 1.0)
    n_cross_mag = n_main_mag

    # 3a) Main canopy wing slopes (4 exact trapezoids: left/right x front/back)
    for sx in (-1.0, 1.0):
        x_out = sx * MAIN_HALF_X
        x_val_r = sx * CROSS_VALLEY_X0   # Valley start at main ridge (y = 0)
        x_val_e = sx * CROSS_HALF_X      # Valley end at main eave (|y| = MAIN_HALF_Y)

        for sy in (-1.0, 1.0):
            y_eave = sy * MAIN_HALF_Y
            n_top = Vector((0.0, sy * ROOF_SLOPE / n_main_mag, 1.0 / n_main_mag))

            # Top weathered slate trapezoid
            t_pts = (
                Vector((x_out, y_eave, ROOF_EAVE_Z)),
                Vector((x_val_e, y_eave, ROOF_EAVE_Z)),
                Vector((x_val_r, 0.0, MAIN_RIDGE_Z)),
                Vector((x_out, 0.0, MAIN_RIDGE_Z)),
            )
            add_face(
                bm, uv, col, t_pts, n_top, MAT_ROOF,
                colors=[c_roof_eave, c_roof_eave, c_roof_ridge, c_roof_ridge],
                uv_mode="roof_main",
            )

            # Warm timber underside soffit trapezoid
            b_pts = (
                Vector((x_out, 0.0, MAIN_RIDGE_Z - ROOF_DZ)),
                Vector((x_val_r, 0.0, MAIN_RIDGE_Z - ROOF_DZ)),
                Vector((x_val_e, y_eave, ROOF_EAVE_Z - ROOF_DZ)),
                Vector((x_out, y_eave, ROOF_EAVE_Z - ROOF_DZ)),
            )
            add_face(
                bm, uv, col, b_pts, -n_top, MAT_TIMBER,
                colors=[c_oak_shade, c_oak_shade, c_oak_mid, c_oak_mid],
                uv_mode="timber", grain_axis="x",
            )

            # Front/back main eave fascia board closing the roof slab along |Y| = MAIN_HALF_Y
            eave_pts = (
                Vector((x_out, y_eave, ROOF_EAVE_Z - ROOF_DZ)),
                Vector((x_val_e, y_eave, ROOF_EAVE_Z - ROOF_DZ)),
                Vector((x_val_e, y_eave, ROOF_EAVE_Z)),
                Vector((x_out, y_eave, ROOF_EAVE_Z)),
            )
            add_face(
                bm, uv, col, eave_pts, (0.0, sy, 0.0), MAT_TIMBER,
                colors=[c_oak_shade, c_oak_shade, c_oak_top, c_oak_top],
                uv_mode="timber", grain_axis="x",
            )

            # Outer gable-end slab closure along |X| = MAIN_HALF_X
            end_pts = (
                Vector((x_out, y_eave, ROOF_EAVE_Z - ROOF_DZ)),
                Vector((x_out, 0.0, MAIN_RIDGE_Z - ROOF_DZ)),
                Vector((x_out, 0.0, MAIN_RIDGE_Z)),
                Vector((x_out, y_eave, ROOF_EAVE_Z)),
            )
            add_face(
                bm, uv, col, end_pts, (sx, 0.0, 0.0), MAT_TIMBER,
                colors=[c_oak_shade, c_oak_shade, c_oak_top, c_oak_top],
                uv_mode="timber", grain_axis="y",
            )

            # Carved overhanging gable bargeboards on left & right wing gable ends (|X| = MAIN_HALF_X)
            add_oriented_beam_yz(
                bm, uv, col,
                Vector((sx * (MAIN_HALF_X + 0.03), 0.0, MAIN_RIDGE_Z - 0.10)),
                Vector((sx * (MAIN_HALF_X + 0.03), sy * (MAIN_HALF_Y + 0.06), ROOF_EAVE_Z - 0.14)),
                width_in_plane=0.22, thickness_x=0.08,
                material=MAT_TIMBER, col0=c_oak_mid, col1=c_oak_top, uv_mode="timber",
            )

        # Exposed rafter tails running down both front & back slopes under main wing eaves
        for rx_abs in (2.82, 3.44, 4.06, 4.62):
            rx = sx * rx_abs
            for sy in (-1.0, 1.0):
                add_oriented_beam_yz(
                    bm, uv, col,
                    Vector((rx, sy * 0.18, main_roof_z(0.18) - ROOF_DZ - 0.05)),
                    Vector((rx, sy * (MAIN_HALF_Y - 0.04), ROOF_EAVE_Z - ROOF_DZ - 0.05)),
                    width_in_plane=0.13, thickness_x=0.10,
                    material=MAT_TIMBER, col0=c_oak_shade, col1=c_oak_mid, uv_mode="timber",
                )

        # Recessed timber wing gable wall & king-post framing atop the twin piers (at |X| = PIER_X)
        gx_wall = sx * PIER_X
        g_tri_pts = [
            (-1.05, BEAM_Z1),
            (1.05, BEAM_Z1),
            (0.0, MAIN_RIDGE_Z - ROOF_DZ),
        ]
        add_extruded_poly_x(
            bm, uv, col, g_tri_pts,
            gx_wall - 0.09, gx_wall + 0.09,
            MAT_TIMBER, col_bot=c_oak_shade, col_top=c_oak_mid, uv_mode="timber", grain_axis="z",
        )

    # 3b) Central cross-gable roof (ridge along Y = -1.56..+1.56 m, exact valley join!)
    for sx in (-1.0, 1.0):
        x_val_r = sx * CROSS_VALLEY_X0   # 1.10 m
        x_val_e = sx * CROSS_HALF_X      # 2.48 m
        n_top = Vector((sx * ROOF_SLOPE / n_cross_mag, 0.0, 1.0 / n_cross_mag))

        # Upper continuous slate band above main ridge (|x| = 0 .. 1.10, y = -1.56 .. +1.56)
        up_t = (
            Vector((0.0, -CROSS_HALF_Y, CROSS_RIDGE_Z)),
            Vector((x_val_r, -CROSS_HALF_Y, MAIN_RIDGE_Z)),
            Vector((x_val_r, CROSS_HALF_Y, MAIN_RIDGE_Z)),
            Vector((0.0, CROSS_HALF_Y, CROSS_RIDGE_Z)),
        )
        add_face(
            bm, uv, col, up_t, n_top, MAT_ROOF,
            colors=[c_roof_ridge, c_roof_mid, c_roof_mid, c_roof_ridge],
            uv_mode="roof_cross",
        )
        up_b = (
            Vector((0.0, CROSS_HALF_Y, CROSS_RIDGE_Z - ROOF_DZ)),
            Vector((x_val_r, CROSS_HALF_Y, MAIN_RIDGE_Z - ROOF_DZ)),
            Vector((x_val_r, -CROSS_HALF_Y, MAIN_RIDGE_Z - ROOF_DZ)),
            Vector((0.0, -CROSS_HALF_Y, CROSS_RIDGE_Z - ROOF_DZ)),
        )
        add_face(
            bm, uv, col, up_b, -n_top, MAT_TIMBER,
            colors=[c_oak_shade, c_oak_mid, c_oak_mid, c_oak_shade],
            uv_mode="timber", grain_axis="y",
        )

        # Lower front & back cross-gable wings meeting the exact valley line + 18 cm proud gable projection
        for sy in (-1.0, 1.0):
            y_e = sy * MAIN_HALF_Y
            y_p = sy * CROSS_HALF_Y

            # Valley triangle (from main ridge y=0 out to y_e)
            vt_top = (
                Vector((x_val_r, 0.0, MAIN_RIDGE_Z)),
                Vector((x_val_r, y_e, MAIN_RIDGE_Z)),
                Vector((x_val_e, y_e, ROOF_EAVE_Z)),
            )
            add_face(
                bm, uv, col, vt_top, n_top, MAT_ROOF,
                colors=[c_roof_mid, c_roof_mid, c_roof_eave],
                uv_mode="roof_cross",
            )
            vt_bot = (
                Vector((x_val_r, 0.0, MAIN_RIDGE_Z - ROOF_DZ)),
                Vector((x_val_e, y_e, ROOF_EAVE_Z - ROOF_DZ)),
                Vector((x_val_r, y_e, MAIN_RIDGE_Z - ROOF_DZ)),
            )
            add_face(
                bm, uv, col, vt_bot, -n_top, MAT_TIMBER,
                colors=[c_oak_shade, c_oak_mid, c_oak_mid],
                uv_mode="timber", grain_axis="y",
            )

            # Proud gable projection rectangle (|y| = 1.38 .. 1.56, |x| = 1.10 .. 2.48)
            pr_top = (
                Vector((x_val_r, y_e, MAIN_RIDGE_Z)),
                Vector((x_val_r, y_p, MAIN_RIDGE_Z)),
                Vector((x_val_e, y_p, ROOF_EAVE_Z)),
                Vector((x_val_e, y_e, ROOF_EAVE_Z)),
            )
            add_face(
                bm, uv, col, pr_top, n_top, MAT_ROOF,
                colors=[c_roof_mid, c_roof_mid, c_roof_eave, c_roof_eave],
                uv_mode="roof_cross",
            )
            pr_bot = (
                Vector((x_val_r, y_e, MAIN_RIDGE_Z - ROOF_DZ)),
                Vector((x_val_e, y_e, ROOF_EAVE_Z - ROOF_DZ)),
                Vector((x_val_e, y_p, ROOF_EAVE_Z - ROOF_DZ)),
                Vector((x_val_r, y_p, MAIN_RIDGE_Z - ROOF_DZ)),
            )
            add_face(
                bm, uv, col, pr_bot, -n_top, MAT_TIMBER,
                colors=[c_oak_shade, c_oak_mid, c_oak_mid, c_oak_shade],
                uv_mode="timber", grain_axis="y",
            )

            # Outer eave fascia closing the proud cross-gable tip at |X| = CROSS_HALF_X
            ce_pts = (
                Vector((x_val_e, y_e, ROOF_EAVE_Z - ROOF_DZ)),
                Vector((x_val_e, y_p, ROOF_EAVE_Z - ROOF_DZ)),
                Vector((x_val_e, y_p, ROOF_EAVE_Z)),
                Vector((x_val_e, y_e, ROOF_EAVE_Z)),
            )
            add_face(
                bm, uv, col, ce_pts, (sx, 0.0, 0.0), MAT_TIMBER,
                colors=[c_oak_shade, c_oak_shade, c_oak_top, c_oak_top],
                uv_mode="timber", grain_axis="y",
            )

            # Front/back central gable slab closure along |Y| = CROSS_HALF_Y
            cg_pts = (
                Vector((0.0, y_p, CROSS_RIDGE_Z - ROOF_DZ)),
                Vector((x_val_e, y_p, ROOF_EAVE_Z - ROOF_DZ)),
                Vector((x_val_e, y_p, ROOF_EAVE_Z)),
                Vector((0.0, y_p, CROSS_RIDGE_Z)),
            )
            add_face(
                bm, uv, col, cg_pts, (0.0, sy, 0.0), MAT_TIMBER,
                colors=[c_oak_shade, c_oak_shade, c_oak_top, c_oak_top],
                uv_mode="timber", grain_axis="x",
            )

            # Bold carved front & back central gable bargeboards (fascia trim)
            yc_barge = sy * (CROSS_HALF_Y + 0.03)
            add_oriented_beam_xz(
                bm, uv, col,
                Vector((sx * -0.02, yc_barge, CROSS_RIDGE_Z - 0.11)),
                Vector((sx * (CROSS_HALF_X + 0.08), yc_barge, ROOF_EAVE_Z - 0.16)),
                width_in_plane=0.25, thickness_y=0.09,
                material=MAT_TIMBER, col0=c_oak_mid, col1=c_oak_top, uv_mode="timber",
            )

    # 3c) Exposed projecting timber purlins & ridge caps
    # Main horizontal ridge purlin projecting beyond left & right gable bargeboards
    add_box(
        bm, uv, col,
        -(MAIN_HALF_X + 0.22), MAIN_HALF_X + 0.22, -0.10, 0.10,
        MAIN_RIDGE_Z - ROOF_DZ - 0.18, MAIN_RIDGE_Z - ROOF_DZ + 0.02,
        MAT_TIMBER, col_bot=c_oak_shade, col_top=c_oak_top, uv_mode="timber", grain_axis="x",
    )
    # Central cross-gable ridge & mid purlins projecting past front & back bargeboards!
    for px_p, pz_p, hx_p, hz_p in (
        (0.0, CROSS_RIDGE_Z - ROOF_DZ - 0.10, 0.11, 0.11),
        (-1.18, cross_roof_z(1.18) - ROOF_DZ - 0.09, 0.10, 0.10),
        (1.18, cross_roof_z(1.18) - ROOF_DZ - 0.09, 0.10, 0.10),
    ):
        add_box(
            bm, uv, col,
            px_p - hx_p, px_p + hx_p,
            -(CROSS_HALF_Y + 0.24), CROSS_HALF_Y + 0.24,
            pz_p - hz_p, pz_p + hz_p,
            MAT_TIMBER, col_bot=c_oak_shade, col_top=c_oak_top, uv_mode="timber", grain_axis="y",
        )

    # Forged-iron ridge caps along BOTH the main ridge and the central cross-gable ridge
    main_rc_pts = [
        (-0.18, MAIN_RIDGE_Z - 0.12),
        (0.18, MAIN_RIDGE_Z - 0.12),
        (0.11, MAIN_RIDGE_Z + 0.05),
        (0.00, MAIN_RIDGE_Z + 0.10),
        (-0.11, MAIN_RIDGE_Z + 0.05),
    ]
    for sx in (-1.0, 1.0):
        xa, xb = (CROSS_VALLEY_X0 - 0.05, MAIN_HALF_X + 0.08) if sx > 0 else (-(MAIN_HALF_X + 0.08), -(CROSS_VALLEY_X0 - 0.05))
        add_extruded_poly_x(
            bm, uv, col, main_rc_pts, xa, xb,
            MAT_PAINT, col_bot=c_iron_b, col_top=c_iron_t, uv_mode="paint",
        )

    cross_rc_pts = [
        (-0.20, CROSS_RIDGE_Z - 0.14),
        (0.20, CROSS_RIDGE_Z - 0.14),
        (0.12, CROSS_RIDGE_Z + 0.06),
        (0.00, CROSS_RIDGE_Z + 0.12),
        (-0.12, CROSS_RIDGE_Z + 0.06),
    ]
    add_extruded_poly_y(
        bm, uv, col, cross_rc_pts,
        -(CROSS_HALF_Y + 0.10), CROSS_HALF_Y + 0.10,
        MAT_PAINT, col_bot=c_iron_b, col_top=c_iron_t, uv_mode="paint",
    )

    # Twin alpine `sun` gold apex diamond finials at front & back central gable peaks (Z up to 8.54 m!)
    for sy in (-1.0, 1.0):
        yf0 = sy * (CROSS_HALF_Y + 0.02)
        yf1 = sy * (CROSS_HALF_Y + 0.10)
        ya, yb = (yf0, yf1) if sy > 0 else (yf1, yf0)
        finial_pts = [
            (0.0, CROSS_RIDGE_Z - 0.12),
            (0.14, CROSS_RIDGE_Z + 0.08),
            (0.0, CROSS_RIDGE_Z + 0.32),
            (-0.14, CROSS_RIDGE_Z + 0.08),
        ]
        add_extruded_poly_y(
            bm, uv, col, finial_pts, ya, yb,
            MAT_PAINT, col_bot=c_sun_b, col_top=c_sun_t, uv_mode="paint",
        )

    # =========================================================================
    # 4) Front & Back Central Gable Pediment Timber Truss + Heraldic Crest Plaque
    #    Positioned at |Y| = 1.04 m (nicely shadowed under the 1.56 m gable eaves
    #    yet bathed in alpine daylight so the truss & crest read crisply!).
    # =========================================================================
    ped_y = 1.04
    ped_sill_z0 = 5.44
    ped_sill_z1 = 5.66

    # Horizontal corbelled sill beams carrying the front & back pediment trusses from the tie-beam
    for sx in (-1.0, 1.0):
        for bx in (sx * 1.15, sx * 2.15):
            add_box(
                bm, uv, col,
                bx - 0.09, bx + 0.09, -(ped_y + 0.12), ped_y + 0.12,
                5.34, 5.56,
                MAT_TIMBER, col_bot=c_oak_shade, col_top=c_oak_mid, uv_mode="timber", grain_axis="y",
            )

    def shield_outline(sx_s: float, sz_s: float, cz: float) -> list[tuple[float, float]]:
        """6-sided heraldic alpine shield polygon (CCW in X-Z)."""
        return [
            (0.0, cz - 0.80 * sz_s),            # Bottom heraldic point
            (0.56 * sx_s, cz - 0.34 * sz_s),    # Lower right shoulder
            (0.64 * sx_s, cz + 0.54 * sz_s),    # Upper right shoulder
            (0.0, cz + 0.74 * sz_s),            # Top peaked crown
            (-0.64 * sx_s, cz + 0.54 * sz_s),   # Upper left shoulder
            (-0.56 * sx_s, cz - 0.34 * sz_s),   # Lower left shoulder
        ]

    crest_cz = 6.64
    oak_frame_pts = shield_outline(1.04, 1.00, crest_cz)
    ink_shield_pts = shield_outline(0.86, 0.84, crest_cz)

    # Stylized Mount Penguin alpine twin-shoulder mountain emblem (3 crisp convex polygons)
    # 1) Main golden `sun` central peak
    peak_center_pts = [
        (-0.34, crest_cz - 0.24),
        (0.34, crest_cz - 0.24),
        (0.00, crest_cz + 0.42),
    ]
    # 2) Flanking left & right golden alpine shoulder ridges
    peak_left_pts = [
        (-0.46, crest_cz - 0.24),
        (-0.08, crest_cz - 0.24),
        (-0.27, crest_cz + 0.14),
    ]
    peak_right_pts = [
        (0.08, crest_cz - 0.24),
        (0.46, crest_cz - 0.24),
        (0.27, crest_cz + 0.14),
    ]
    # 3) Crisp `snow` alpine summit cap crowning the peak
    snow_cap_pts = [
        (-0.15, crest_cz + 0.14),
        (0.15, crest_cz + 0.14),
        (0.00, crest_cz + 0.43),
    ]
    # 4) Crisp `ember` alpine pass ribbon bar beneath the range
    bar_ember_pts = [
        (-0.36, crest_cz - 0.41),
        (0.36, crest_cz - 0.41),
        (0.41, crest_cz - 0.30),
        (-0.41, crest_cz - 0.30),
    ]

    for sy in (-1.0, 1.0):
        yc = sy * ped_y

        # Pediment bottom tie-rail spanning the central gable width (X = -2.28..+2.28)
        add_box(
            bm, uv, col,
            -2.28, 2.28, yc - 0.10, yc + 0.10,
            ped_sill_z0, ped_sill_z1,
            MAT_TIMBER, col_bot=c_oak_shade, col_top=c_oak_top, uv_mode="timber", grain_axis="x",
        )
        # Central king post rising cleanly from pediment tie-rail to gable ridge purlin
        add_box(
            bm, uv, col,
            -0.15, 0.15, yc - 0.10, yc + 0.10,
            ped_sill_z1 - 0.02, CROSS_RIDGE_Z - ROOF_DZ + 0.02,
            MAT_TIMBER, col_bot=c_oak_shade, col_top=c_oak_top, uv_mode="timber", grain_axis="z",
        )
        # Horizontal collar tie beam midway up gable (framing the crest)
        add_box(
            bm, uv, col,
            -1.26, 1.26, yc - 0.085, yc + 0.085,
            6.56, 6.76,
            MAT_TIMBER, col_bot=c_oak_mid, col_top=c_oak_top, uv_mode="timber", grain_axis="x",
        )
        # Left & right bold diagonal alpine timber truss struts inside the pediment
        for sx in (-1.0, 1.0):
            add_oriented_beam_xz(
                bm, uv, col,
                Vector((sx * 1.48, yc, ped_sill_z1 + 0.02)),
                Vector((sx * 0.10, yc, 7.68)),
                width_in_plane=0.16, thickness_y=0.15,
                material=MAT_TIMBER, col0=c_oak_mid, col1=c_oak_top, uv_mode="timber",
            )

        # Dual-sided Wooden Heraldic Penguin Pass Crest Plaque mounted on pediment truss
        y0 = sy * (ped_y + 0.06)
        add_extruded_poly_y(
            bm, uv, col, oak_frame_pts,
            y0, sy * (ped_y + 0.16),
            MAT_TIMBER, col_bot=c_oak_mid, col_top=c_oak_top, uv_mode="timber",
            cap_back=False,
        )
        add_extruded_poly_y(
            bm, uv, col, ink_shield_pts,
            sy * (ped_y + 0.15), sy * (ped_y + 0.21),
            MAT_PAINT, col_bot=c_ink_b, col_top=c_ink_t, uv_mode="paint",
            cap_back=False,
        )
        for peak_pts in (peak_left_pts, peak_right_pts, peak_center_pts):
            add_extruded_poly_y(
                bm, uv, col, peak_pts,
                sy * (ped_y + 0.205), sy * (ped_y + 0.255),
                MAT_PAINT, col_bot=c_sun_b, col_top=c_sun_t, uv_mode="paint",
                cap_back=False,
            )
        add_extruded_poly_y(
            bm, uv, col, snow_cap_pts,
            sy * (ped_y + 0.25), sy * (ped_y + 0.285),
            MAT_PAINT, col_bot=c_snow_b, col_top=c_snow_t, uv_mode="paint",
            cap_back=False,
        )
        add_extruded_poly_y(
            bm, uv, col, bar_ember_pts,
            sy * (ped_y + 0.205), sy * (ped_y + 0.25),
            MAT_PAINT, col_bot=c_ember_b, col_top=c_ember_t, uv_mode="paint",
            cap_back=False,
        )

    # =========================================================================
    # 5) Festive Solid 3D Triangular Bunting Pennants
    #    Single uncluttered bold row centred cleanly under the main timber
    #    tie-beam (Y = 0.0, Z = 5.10 down to >= 4.76 m -> strictly >= 4.70 m
    #    road clearance, readable from both approach & departure!).
    # =========================================================================
    pen_count = 11
    pen_span = 5.88   # X = -2.94 .. +2.94 m (cleanly over the 6.0 m road!)
    pen_step = pen_span / pen_count
    pen_w = pen_step * 0.86
    pen_h = 0.30      # Chunky 30 cm tall flags, ultra-legible at 800p
    pen_hy_top = 0.036
    pen_hy_tip = 0.015

    # Symmetric travel-poster palette centred on `sun` gold at index 5
    pen_palette = [
        (c_ember_b, c_ember_t),
        (c_snow_b, c_snow_t),
        (c_sun_b, c_sun_t),
        (c_ember_b, c_ember_t),
        (c_snow_b, c_snow_t),
        (c_sun_b, c_sun_t),     # Centre pennant (index 5)
        (c_snow_b, c_snow_t),
        (c_ember_b, c_ember_t),
        (c_sun_b, c_sun_t),
        (c_snow_b, c_snow_t),
        (c_ember_b, c_ember_t),
    ]

    # Forged-iron bunting mounting bar under the tie-beam centreline (Z = 5.08 .. 5.13 m)
    add_box(
        bm, uv, col,
        -3.08, 3.08, -0.032, 0.032,
        BEAM_Z0 - 0.04, BEAM_Z0 + 0.01,
        MAT_PAINT, col_bot=c_iron_b, col_top=c_iron_t, uv_mode="paint",
    )

    for i in range(pen_count):
        cx_p = -0.5 * pen_span + (i + 0.5) * pen_step
        # Subtle festive swag dip (max 4 cm in centre -> top Z = 5.06, tip Z = 4.76 >= 4.70!)
        t_norm = cx_p / (0.5 * pen_span)
        swag = 0.04 * (1.0 - t_norm * t_norm)
        z_top = BEAM_Z0 - 0.02 - swag
        z_tip = z_top - pen_h

        x_l = cx_p - 0.5 * pen_w
        x_r = cx_p + 0.5 * pen_w
        cb, ct = pen_palette[i]

        fl = Vector((x_l, -pen_hy_top, z_top))
        fr = Vector((x_r, -pen_hy_top, z_top))
        fp = Vector((cx_p, -pen_hy_tip, z_tip))
        bl = Vector((x_l, pen_hy_top, z_top))
        br = Vector((x_r, pen_hy_top, z_top))
        bp = Vector((cx_p, pen_hy_tip, z_tip))

        add_face(bm, uv, col, (fl, fp, fr), (0.0, -1.0, 0.0), MAT_PAINT, [ct, cb, ct], "paint")
        add_face(bm, uv, col, (br, bp, bl), (0.0, 1.0, 0.0), MAT_PAINT, [ct, cb, ct], "paint")
        add_face(bm, uv, col, (fl, bl, bp, fp), (-1.0, 0.0, -0.35), MAT_PAINT, [ct, ct, cb, cb], "paint")
        add_face(bm, uv, col, (fr, fp, bp, br), (1.0, 0.0, -0.35), MAT_PAINT, [ct, cb, cb, ct], "paint")
        add_face(bm, uv, col, (fl, fr, br, bl), (0.0, 0.0, 1.0), MAT_PAINT, [ct, ct, ct, ct], "paint")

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

    # Fix image URIs to ../textures/start_arch_*.png and remove any stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "timber" in raw:
            name = "start_arch_timber.png"
        elif "roof" in raw:
            name = "start_arch_roof.png"
        elif "paint" in raw:
            name = "start_arch_paint.png"
        else:
            name = "start_arch_stone.png"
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

    # Ensure zero node transforms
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
    """Verify exported glTF Y-up bounds, road clearances, outward normals, PBR & COLOR_0."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    # Zero node transforms
    for node in doc.get("nodes", []):
        assert "translation" not in node and "rotation" not in node and "scale" not in node, (
            f"{ASSET_ID}: non-zero node transform found: {node}"
        )

    # Material checks
    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE", f"{ASSET_ID}: alphaMode != OPAQUE"
        assert mat.get("doubleSided") is False, f"{ASSET_ID}: doubleSided not false"
        assert pbr["metallicFactor"] == 0.0, f"{ASSET_ID}: metallic != 0"
        assert pbr["roughnessFactor"] >= 0.96, f"{ASSET_ID}: roughness < 0.96"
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

    # Reminder: Blender (x, y, z) -> glTF (x, z, -y)
    tris_data: list[tuple[str, tuple[float, float, float], Vector]] = []
    all_verts_by_mat: dict[str, list[tuple[float, float, float]]] = {}

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        if "COLOR_1" in attrs:
            has_c1 = True
        assert "COLOR_0" in attrs, f"{ASSET_ID}: missing COLOR_0"

        mat_name = doc["materials"][prim["material"]]["name"]
        positions = _read_accessor(doc, blob, attrs["POSITION"])
        indices = _read_accessor(doc, blob, prim["indices"])
        colors = _read_accessor(doc, blob, attrs["COLOR_0"])
        all_verts_by_mat.setdefault(mat_name, []).extend(positions)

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

    assert not has_c1, f"{ASSET_ID}: unexpected COLOR_1 present"
    assert c0_min < 0.90 and c0_max > 0.50, (
        f"{ASSET_ID}: suspicious COLOR_0 range [{c0_min:.4f}, {c0_max:.4f}]"
    )
    assert 900 <= total_tris <= 1600, f"{ASSET_ID}: tris={total_tris} outside 900..1600 budget!"

    # Buried footing depth & total peak height checks
    assert abs(mins[1] - FOOT_Z0) < 0.01, f"{ASSET_ID}: footing min Y={mins[1]} != {FOOT_Z0}"
    assert 8.2 <= maxs[1] <= 9.0, f"{ASSET_ID}: top height Y={maxs[1]} outside ~8.5 m target"

    # Road horizontal clearance check (stone inner faces at Y >= 0)
    stone_left_inner = max(x for x, y, _ in all_verts_by_mat["Stone"] if y >= -0.001 and x < 0.0)
    stone_right_inner = min(x for x, y, _ in all_verts_by_mat["Stone"] if y >= -0.001 and x > 0.0)
    clear_width = stone_right_inner - stone_left_inner
    assert stone_left_inner <= -3.50 and stone_right_inner >= 3.50 and clear_width >= 7.00, (
        f"{ASSET_ID}: stone clear width {clear_width:.3f} m (L={stone_left_inner:.3f}, R={stone_right_inner:.3f})"
    )

    # Vertical road clearance checks over the 6.0 m road (|X| <= 2.95 m)
    timber_road_min_y = min(
        y for x, y, _ in all_verts_by_mat["Timber"] if abs(x) <= 2.95 and y > 1.0
    )
    assert timber_road_min_y >= 4.80, (
        f"{ASSET_ID}: timber clearance over road {timber_road_min_y:.3f} m < 4.80 m"
    )
    paint_road_min_y = min(
        y for x, y, _ in all_verts_by_mat["Paint"] if abs(x) <= 3.05 and y > 1.0
    )
    assert paint_road_min_y >= 4.70, (
        f"{ASSET_ID}: bunting clearance over road {paint_road_min_y:.3f} m < 4.70 m"
    )

    def check_dir(label: str, mat_filter: str | None, pred, axis: int, sign: float) -> None:
        hits = 0
        wrong = 0
        for mname, cen, fn in tris_data:
            if mat_filter is not None and mname != mat_filter:
                continue
            if not pred(cen):
                continue
            if abs(fn[axis]) < 0.45:
                continue
            if fn[axis] * sign > 0.45:
                hits += 1
            else:
                wrong += 1
        assert hits > 0 and wrong == 0, (
            f"{ASSET_ID} normal check '{label}' FAILED (hits={hits}, wrong={wrong})"
        )

    # Programmatic outward normal checks in glTF Y-up space
    check_dir("left_pier_inner", "Stone", lambda c: 0.1 < c[1] < 1.0 and -3.75 < c[0] < -3.50, axis=0, sign=1.0)
    check_dir("right_pier_inner", "Stone", lambda c: 0.1 < c[1] < 1.0 and 3.50 < c[0] < 3.75, axis=0, sign=-1.0)
    check_dir("left_pier_outer", "Stone", lambda c: 0.1 < c[1] < 1.0 and c[0] < -4.60, axis=0, sign=-1.0)
    check_dir("right_pier_outer", "Stone", lambda c: 0.1 < c[1] < 1.0 and c[0] > 4.60, axis=0, sign=1.0)
    check_dir("pier_root_bottom", "Stone", lambda c: c[1] < -2.39, axis=1, sign=-1.0)
    check_dir("tie_beam_underside", "Timber", lambda c: abs(c[0]) < 2.5 and abs(c[1] - BEAM_Z0) < 0.01, axis=1, sign=-1.0)
    check_dir("roof_slate_up", "Roof", lambda c: c[1] > 5.6, axis=1, sign=1.0)
    check_dir("roof_main_front", "Roof", lambda c: abs(c[0]) > 2.6 and c[2] > 0.2, axis=2, sign=1.0)
    check_dir("roof_main_back", "Roof", lambda c: abs(c[0]) > 2.6 and c[2] < -0.2, axis=2, sign=-1.0)
    check_dir("roof_cross_left", "Roof", lambda c: -2.2 < c[0] < -0.2 and c[1] > 6.5, axis=0, sign=-1.0)
    check_dir("roof_cross_right", "Roof", lambda c: 0.2 < c[0] < 2.2 and c[1] > 6.5, axis=0, sign=1.0)
    check_dir("crest_front", "Paint", lambda c: abs(c[0]) < 0.5 and 6.0 < c[1] < 7.2 and c[2] > 1.20, axis=2, sign=1.0)
    check_dir("crest_back", "Paint", lambda c: abs(c[0]) < 0.5 and 6.0 < c[1] < 7.2 and c[2] < -1.20, axis=2, sign=-1.0)
    check_dir("bunting_front", "Paint", lambda c: abs(c[0]) < 2.9 and 4.70 < c[1] < 5.08 and c[2] > 0.01, axis=2, sign=1.0)
    check_dir("bunting_back", "Paint", lambda c: abs(c[0]) < 2.9 and 4.70 < c[1] < 5.08 and c[2] < -0.01, axis=2, sign=-1.0)

    print(
        f"CLEARANCES {ASSET_ID}: stone_clear_w={clear_width:.3f} m "
        f"(inner |X|={min(-stone_left_inner, stone_right_inner):.3f} m), "
        f"timber_clear_h={timber_road_min_y:.3f} m, bunting_clear_h={paint_road_min_y:.3f} m, "
        f"peak_h={maxs[1]:.3f} m"
    )

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    mins_r = [round(v, 3) for v in mins]
    return dict(
        id=ASSET_ID,
        triangles=total_tris,
        height_m=size[1],
        footprint_radius_m=round(max_r, 3),
        aabb_min_m=mins_r,
        aabb_size_m=size,
        material_count=len(doc["materials"]),
        surfaces=surfaces,
        c0_min=round(c0_min, 4),
        c0_max=round(c0_max, 4),
    )


# ---------------------------------------------------------------------------
# Cycles Studio Preview Render (front 3/4 + road clearance + buried stone piers)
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


def render_preview(arch_obj: bpy.types.Object) -> None:
    """Clean Cycles studio render showing front 3/4, 6.0 m road clearance
    reference, and buried stone piers down to Z = -2.40 m."""
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    created = []
    # Hero 3/4 angle showing sweeping slate canopy, central gable crest, twin posts & buried piers
    yaw_deg = 26.0
    ang = math.radians(yaw_deg)

    dup = arch_obj.copy()
    dup.name = "arch_preview"
    dup.location = (0.0, 0.0, 0.0)
    dup.rotation_euler = (0.0, 0.0, ang)
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)
    created.append(dup)

    # 6.0 m wide matte charcoal road strip at Z = 0.0 m
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    road = bpy.context.active_object
    road.scale = (6.0, 12.0, 1.0)
    road.rotation_euler = (0.0, 0.0, ang)
    road.data.materials.append(_make_simple_mat("RoadDemo", (0.14, 0.16, 0.19, 1.0), alpha=1.0))
    created.append(road)

    # Crisp off-white 6.0 m road edge markings & dashed centreline
    mat_mark = _make_simple_mat("RoadMark", (0.86, 0.89, 0.93, 1.0), alpha=1.0)
    for ex in (-2.92, 2.92):
        rx = math.cos(ang) * ex
        ry = math.sin(ang) * ex
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(rx, ry, 0.012))
        edge = bpy.context.active_object
        edge.scale = (0.12, 12.0, 1.0)
        edge.rotation_euler = (0.0, 0.0, ang)
        edge.data.materials.append(mat_mark)
        created.append(edge)

    for dy in (-4.4, -2.2, 0.0, 2.2, 4.4):
        rx = -math.sin(ang) * dy
        ry = math.cos(ang) * dy
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(rx, ry, 0.012))
        dash = bpy.context.active_object
        dash.scale = (0.15, 1.10, 1.0)
        dash.rotation_euler = (0.0, 0.0, ang)
        dash.data.materials.append(mat_mark)
        created.append(dash)

    # Translucent alpine meadow shoulder plane at Z = 0.0 m so buried -2.40 m piers stay visible
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, -0.01))
    verge = bpy.context.active_object
    verge.scale = (12.6, 12.0, 1.0)
    verge.rotation_euler = (0.0, 0.0, ang)
    verge.data.materials.append(_make_simple_mat("VergeDemo", (0.28, 0.43, 0.22, 1.0), alpha=0.40))
    created.append(verge)

    bpy.context.view_layer.update()

    scene = bpy.context.scene
    scene.render.resolution_x = 1600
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
        bg.inputs[0].default_value = (0.46, 0.62, 0.76, 1.0)
        bg.inputs[1].default_value = 0.88

    # Morning alpine key sun from front-left-above
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-28))

    # Cool alpine sky fill from front-right
    bpy.ops.object.light_add(type="AREA", location=(10.0, -16.0, 8.5))
    fill = bpy.context.active_object
    fill.data.energy = 460.0
    fill.data.size = 16.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(66), 0.0, math.radians(28))

    # Gentle lower bounce fill so timber soffits, rafters & bunting pop cleanly
    bpy.ops.object.light_add(type="AREA", location=(-4.0, -10.0, 1.6))
    bounce = bpy.context.active_object
    bounce.data.energy = 140.0
    bounce.data.size = 10.0
    bounce.data.color = (0.94, 0.92, 0.88)
    bounce.rotation_euler = (math.radians(105), 0.0, math.radians(-12))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 36.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 150.0
    # Slightly elevated 3/4 view showing slate roof slopes, crest, road clearance & buried piers
    _aim_camera(cam, Vector((0.30, -20.5, 4.75)), Vector((0.0, 0.0, 3.05)))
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
        "Timber": make_material("Timber", tex_paths["timber"]),
        "Roof": make_material("Roof", tex_paths["roof"]),
        "Paint": make_material("Paint", tex_paths["paint"]),
    }

    arch = build_start_arch(mats)
    gltf_path = export_gltf(arch)
    info = verify_gltf(gltf_path)

    print(
        f"VERIFIED {ASSET_ID}: tris={info['triangles']} mats={info['material_count']} "
        f"aabb_min={info['aabb_min_m']} aabb_size={info['aabb_size_m']} "
        f"footprint_r={info['footprint_radius_m']} c0=[{info['c0_min']}, {info['c0_max']}]"
    )

    manifest_entry = {
        "id": ASSET_ID,
        "pack": "penguin-pass",
        "kind": "arch",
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
            "Handcrafted alpine Grand Village Start/Finish Arch spanning a 6.0 m road "
            "(>= 7.0 m clear width between battered granite piers, >= 5.0 m clearance under "
            "tie-beam, >= 4.7 m under 3D bunting pennants, ~8.5 m peak height). Stone footings "
            "sit on ground collar at glTF Y = 0.0 m and extend down to Y = -2.40 m so the arch "
            "never floats on sloped valley verges. Features beveled stone water-table caps, "
            "forged-iron base shoes, chamfered twin oak posts, 45-deg knee braces, steep "
            "cross-gabled weathered slate canopy roof with exposed rafter tails, projecting "
            "purlins, and carved gable bargeboards, dual-sided heraldic Penguin Pass crest "
            "plaques, and festive 3D sun/ember/snow triangular bunting. Keep lift_m = 0.0."
        ),
    }

    render_preview(arch)

    print("\n--- MANIFEST ENTRY ---")
    print(json.dumps(manifest_entry, indent=2))
    print("PP_START_ARCH_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
