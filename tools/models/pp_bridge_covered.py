# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (Details, Seamless Textures & Final Polish) for `pp_bridge_covered`.

Stylized Travel-Poster red-barn-timber covered wooden bridge.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Span along Blender Y (glTF Z): -9.00 m to +9.00 m (18.00 m total deck length).
- Clear roadway width along X: -3.20 m to +3.20 m (6.40 m clear inside curbs/walls;
  ~7.64 m total body width).
- Rideable deck datum: top of plank deck flush at exact Z = 3.00 m (matches future
  `drop_m: 3.0`), backed by a solid sub-deck and longitudinal stringers.
- Buried stone abutments: battered granite piers at both ends (Y = -9.0..-7.2 m and
  +7.2..+9.0 m) extending solidly down to Z = -3.50 m with closed bottom caps.
- Chase-camera interior headroom: clear vertical opening from Z = 3.00 m up to
  Z >= 8.80 m (>= 5.80 m clear height) across the full -3.20..+3.20 m roadway width.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_bridge_covered.py"
"""

from __future__ import annotations

import json
import math
import os
import struct

import bmesh
import bpy
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

# ---------------------------------------------------------------------------
# Structural contract constants (Blender Z-up, metres) — UNCHANGED from Pass 1
# ---------------------------------------------------------------------------

SPAN_HALF = 9.00            # Deck runs Y = -9.00 .. +9.00 (18.00 m total)
ROAD_HALF = 3.20            # Clear roadway X = -3.20 .. +3.20 (6.40 m clear)
DECK_Z = 3.00               # Exact flush top of rideable plank deck
ABUTMENT_BOT_Z = -3.50      # Solid buried granite foundation bottom
ABUTMENT_LEN_Y = 1.80       # Each abutment runs 1.80 m from ends (-9.0..-7.2, +7.2..+9.0)

# Wall & headroom envelope
CURB_W = 0.22               # Inner timber wheel-guard curb width (outside ROAD_HALF)
CURB_H = 0.22
WALL_IN_X = ROAD_HALF + CURB_W       # 3.42 m (inner face of structural posts)
WALL_OUT_X = 3.82                    # 7.64 m total body width
CLEAR_HEADROOM_MIN_Z = 8.86          # >= 8.80 m required (5.86 m clear above 3.00 m deck)
WALL_TOP_Z = 9.04                    # Top of upper wall plate (tucked under roof soffit)

# Side wall vertical zoning (scenic river-view window openings along mid-span)
WAINSCOT_TOP_Z = 4.35
WINDOW_TOP_Z = 6.90
WINDOW_SPAN_HALF = 6.75              # Full-height corner bays at Y = +/-6.75..9.00

# Flared overhanging gable roof
ROOF_RIDGE_Z = 11.45                 # Bold stylized gable peak (~11.4 m)
ROOF_EAVE_X = 4.68                   # Generous 0.86 m side overhang past walls
ROOF_EAVE_Z = 8.82                   # Sloped eave edge outside walls (soffit >= 9.06 m at wall)
ROOF_OVERHANG_Y = 0.55               # Portal shelter overhang along Y (Y = +/-9.55 m)
ROOF_THICK = 0.24                    # Solid roof slab thickness

# Material slot indices
MAT_BARN_RED = 0
MAT_TIMBER = 1
MAT_GRANITE = 2
MAT_SLATE = 3
MAT_PLANK = 4
MAT_LANTERN = 5

TEX_FILES = {
    "BarnRed": "bridge_covered_red.png",
    "TimberOak": "bridge_covered_timber.png",
    "GraniteStone": "bridge_covered_stone.png",
    "SlateRoof": "bridge_covered_roof.png",
    "PlankDeck": "bridge_covered_plank.png",
}

LANTERN_AMBER_HEX = "#E8A84C"


# ---------------------------------------------------------------------------
# Deterministic noise & color helpers
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash2(x: float, y: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def value_noise_2d(x: float, y: float, px: int, py: int, seed: float) -> float:
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0, x1 = ix % px, (ix + 1) % px
    y0, y1 = iy % py, (iy + 1) % py
    a = hash2(x0, y0, seed)
    b = hash2(x1, y0, seed)
    c = hash2(x0, y1, seed)
    d = hash2(x1, y1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def fbm_periodic(u: float, v: float, fx: int, fy: int, octaves: int, seed: float) -> float:
    val = 0.0
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        val += amp * value_noise_2d(u * fx, v * fy, fx, fy, seed + o * 17.3)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def srgb_to_linear_ch(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_linear_rgba(code: str) -> tuple[float, float, float, float]:
    code = code.lstrip("#")
    r = int(code[0:2], 16) / 255.0
    g = int(code[2:4], 16) / 255.0
    b = int(code[4:6], 16) / 255.0
    return (srgb_to_linear_ch(r), srgb_to_linear_ch(g), srgb_to_linear_ch(b), 1.0)


def save_srgb_png(path: str, size: int, srgb_pixels: list[float]) -> str:
    """Save a size x size RGBA sRGB float buffer as an 8-bit PNG via Blender."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = bpy.data.images.new("_tmp_tex", width=size, height=size, alpha=False)
    img.colorspace_settings.name = "sRGB"
    img.pixels[:] = srgb_pixels
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    return path


# ---------------------------------------------------------------------------
# 512x512 Seamless Procedural Travel-Poster Textures
# ---------------------------------------------------------------------------


def paint_barn_red(size: int = 512) -> str:
    """Vertical weathered barn-red board-and-batten siding (#A84336 base)."""
    out = [0.0] * (size * size * 4)
    boards = 8
    base_r, base_g, base_b = 0.659, 0.263, 0.212
    for py in range(size):
        v = py / size
        for px in range(size):
            u = px / size
            bx = u * boards
            b_idx = int(math.floor(bx)) % boards
            bf = bx - math.floor(bx)

            # Per-board warm tonal step
            tone = (hash2(b_idx, 3.0, 11.0) - 0.5) * 0.11
            # Low-frequency vertical wood grain (seamless)
            grain = (fbm_periodic(u, v, 16, 4, 3, 21.0) - 0.5) * 0.08
            # Gentle vertical paint weathering wave
            weather = (fbm_periodic(u, v, 4, 4, 2, 37.0) - 0.5) * 0.05

            # Raised vertical batten strip centered on board seam (bf near 0 or 1)
            dist_seam = min(bf, 1.0 - bf)
            shade = 1.0 + tone + grain + weather
            if dist_seam < 0.055:
                # Batten face slightly lighter/sunlit
                shade *= 1.07
            elif dist_seam < 0.095:
                # Crisp recessed shadow beside batten
                shade *= 0.72
            elif dist_seam < 0.125:
                shade *= 0.92

            r = clamp(base_r * shade, 0.22, 0.86)
            g = clamp(base_g * shade * 0.98, 0.14, 0.78)
            b = clamp(base_b * shade * 0.96, 0.12, 0.74)
            idx = (py * size + px) * 4
            out[idx] = r
            out[idx + 1] = g
            out[idx + 2] = b
            out[idx + 3] = 1.0
    return save_srgb_png(os.path.join(TEX_DIR, TEX_FILES["BarnRed"]), size, out)


def paint_timber(size: int = 512) -> str:
    """Warm alpine oak timber grain (#7C5334 base) with bold graphic fibers."""
    out = [0.0] * (size * size * 4)
    base_r, base_g, base_b = 0.515, 0.345, 0.220
    for py in range(size):
        v = py / size
        for px in range(size):
            u = px / size
            # Stretched wood grain along U
            warp = fbm_periodic(u, v, 4, 8, 2, 5.0) * 0.18
            ring = math.sin((v * 14.0 + warp * 5.0) * math.tau) * 0.5 + 0.5
            grain = fbm_periodic(u, v, 6, 24, 3, 19.0)
            broad = fbm_periodic(u, v, 3, 3, 2, 41.0)

            shade = 0.84 + 0.14 * ring + 0.14 * (grain - 0.5) + 0.10 * (broad - 0.5)
            # Subtle warm chamfer highlight near horizontal plank bands
            band_f = (v * 4.0) % 1.0
            if band_f < 0.04 or band_f > 0.96:
                shade *= 0.84
            elif band_f < 0.09:
                shade *= 1.05

            r = clamp(base_r * shade, 0.20, 0.84)
            g = clamp(base_g * shade * 0.99, 0.16, 0.78)
            b = clamp(base_b * shade * 0.96, 0.14, 0.72)
            idx = (py * size + px) * 4
            out[idx] = r
            out[idx + 1] = g
            out[idx + 2] = b
            out[idx + 3] = 1.0
    return save_srgb_png(os.path.join(TEX_DIR, TEX_FILES["TimberOak"]), size, out)


def paint_stone(size: int = 512) -> str:
    """Dressed granite ashlar masonry (4x4 running bond, #7A838E base) with crisp mortar."""
    out = [0.0] * (size * size * 4)
    courses = 4
    cols = 4
    base_r, base_g, base_b = 0.495, 0.530, 0.570
    mortar_r, mortar_g, mortar_b = 0.300, 0.325, 0.355

    for py in range(size):
        v = py / size
        cy = v * courses
        row = int(math.floor(cy)) % courses
        vf = cy - math.floor(cy)
        u_shift = 0.5 if (row % 2 == 1) else 0.0

        for px in range(size):
            u = px / size
            cx = (u * cols + u_shift) % cols
            col = int(math.floor(cx)) % cols
            uf = cx - math.floor(cx)

            # Per-block cool/warm granite tint & value variation
            b_val = (hash2(col, row, 7.0) - 0.5) * 0.16
            b_warm = (hash2(col, row, 23.0) - 0.5) * 0.04
            speck = (fbm_periodic(u, v, 8, 8, 3, 53.0) - 0.5) * 0.10

            # Crisp recessed mortar joint & dressed stone bevel highlight
            mw_v = 0.060
            mw_u = 0.038
            dv = min(vf, 1.0 - vf)
            du = min(uf, 1.0 - uf)
            in_mortar = dv < mw_v or du < mw_u

            if in_mortar:
                m_var = 0.94 + 0.12 * fbm_periodic(u, v, 12, 12, 2, 71.0)
                r = mortar_r * m_var
                g = mortar_g * m_var
                b = mortar_b * m_var
            else:
                shade = 1.0 + b_val + speck
                # Top-edge sunlit chisel bevel, bottom-edge shadow bevel
                if vf > 1.0 - mw_v - 0.07:
                    shade *= 1.09
                elif vf < mw_v + 0.06:
                    shade *= 0.89
                if uf < mw_u + 0.04:
                    shade *= 1.04
                elif uf > 1.0 - mw_u - 0.04:
                    shade *= 0.93

                r = clamp((base_r + b_warm) * shade, 0.24, 0.84)
                g = clamp(base_g * shade, 0.25, 0.85)
                b = clamp((base_b - b_warm) * shade, 0.27, 0.87)

            idx = (py * size + px) * 4
            out[idx] = r
            out[idx + 1] = g
            out[idx + 2] = b
            out[idx + 3] = 1.0
    return save_srgb_png(os.path.join(TEX_DIR, TEX_FILES["GraniteStone"]), size, out)


def paint_roof(size: int = 512) -> str:
    """Weathered slate roof shingle courses (#3E4C60 base) with crisp course steps."""
    out = [0.0] * (size * size * 4)
    courses = 8
    shingles = 8
    base_r, base_g, base_b = 0.285, 0.345, 0.430

    for py in range(size):
        v = py / size
        cy = v * courses
        row = int(math.floor(cy)) % courses
        vf = cy - math.floor(cy)
        u_shift = 0.5 if (row % 2 == 1) else 0.0

        for px in range(size):
            u = px / size
            cx = (u * shingles + u_shift) % shingles
            col = int(math.floor(cx)) % shingles
            uf = cx - math.floor(cx)

            tile_v = (hash2(col, row, 13.0) - 0.5) * 0.18
            tile_blue = (hash2(col, row, 29.0) - 0.5) * 0.04
            grain = (fbm_periodic(u, v, 10, 10, 2, 61.0) - 0.5) * 0.07

            # Vertical gradient along each shingle + strong bottom shadow lip
            grad = lerp(0.90, 1.08, vf)
            shade = grad + tile_v + grain
            if vf < 0.095:
                shade *= 0.64  # Deep shadow under overlapping shingle butt
            elif vf < 0.145:
                shade *= 1.08  # Crisp sunlit bottom lip
            if min(uf, 1.0 - uf) < 0.032:
                shade *= 0.76  # Vertical shingle gap

            r = clamp((base_r - tile_blue * 0.5) * shade, 0.18, 0.78)
            g = clamp(base_g * shade, 0.20, 0.80)
            b = clamp((base_b + tile_blue) * shade, 0.23, 0.84)

            idx = (py * size + px) * 4
            out[idx] = r
            out[idx + 1] = g
            out[idx + 2] = b
            out[idx + 3] = 1.0
    return save_srgb_png(os.path.join(TEX_DIR, TEX_FILES["SlateRoof"]), size, out)


def paint_plank(size: int = 512) -> str:
    """Worn transverse bridge deck planks (#8D6B4A base) with crisp dark plank seams."""
    out = [0.0] * (size * size * 4)
    planks = 8
    base_r, base_g, base_b = 0.565, 0.432, 0.302

    for py in range(size):
        v = py / size
        pv = v * planks
        p_idx = int(math.floor(pv)) % planks
        pf = pv - math.floor(pv)

        for px in range(size):
            u = px / size
            p_tone = (hash2(p_idx, 9.0, 31.0) - 0.5) * 0.14
            grain = (fbm_periodic(u, v, 4, 24, 3, 83.0) - 0.5) * 0.10
            # Subtle lighter worn wheel-track polish toward mid-plank
            wear = math.sin(u * math.tau) * 0.04

            shade = 1.0 + p_tone + grain + wear
            dist_gap = min(pf, 1.0 - pf)
            if dist_gap < 0.050:
                shade *= 0.55  # Crisp plank seam
            elif dist_gap < 0.095:
                shade *= 1.06  # Chamfered plank shoulder

            r = clamp(base_r * shade, 0.20, 0.85)
            g = clamp(base_g * shade * 0.99, 0.18, 0.80)
            b = clamp(base_b * shade * 0.96, 0.16, 0.74)

            idx = (py * size + px) * 4
            out[idx] = r
            out[idx + 1] = g
            out[idx + 2] = b
            out[idx + 3] = 1.0
    return save_srgb_png(os.path.join(TEX_DIR, TEX_FILES["PlankDeck"]), size, out)


def generate_all_textures() -> dict[str, str]:
    return {
        "BarnRed": paint_barn_red(),
        "TimberOak": paint_timber(),
        "GraniteStone": paint_stone(),
        "SlateRoof": paint_roof(),
        "PlankDeck": paint_plank(),
    }


# ---------------------------------------------------------------------------
# Direct outward-wound geometry builders (with chamfer helpers)
# ---------------------------------------------------------------------------


def add_face(
    bm: bmesh.types.BMesh,
    pts: list[tuple[float, float, float]],
    mat_idx: int,
    expected_normal: Vector,
) -> bmesh.types.BMFace:
    verts = [bm.verts.new(p) for p in pts]
    v0 = Vector(pts[0])
    v1 = Vector(pts[1])
    v2 = Vector(pts[2])
    n = (v1 - v0).cross(v2 - v0)
    if n.dot(expected_normal) < 0.0:
        verts.reverse()
    f = bm.faces.new(verts)
    f.material_index = mat_idx
    f.smooth = True
    return f


def add_box(
    bm: bmesh.types.BMesh,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
) -> None:
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    if z1 < z0:
        z0, z1 = z1, z0

    p000 = (x0, y0, z0)
    p100 = (x1, y0, z0)
    p110 = (x1, y1, z0)
    p010 = (x0, y1, z0)
    p001 = (x0, y0, z1)
    p101 = (x1, y0, z1)
    p111 = (x1, y1, z1)
    p011 = (x0, y1, z1)

    add_face(bm, [p000, p010, p110, p100], mat_idx, Vector((0, 0, -1)))
    add_face(bm, [p001, p101, p111, p011], mat_idx, Vector((0, 0, 1)))
    add_face(bm, [p000, p100, p101, p001], mat_idx, Vector((0, -1, 0)))
    add_face(bm, [p110, p010, p011, p111], mat_idx, Vector((0, 1, 0)))
    add_face(bm, [p010, p000, p001, p011], mat_idx, Vector((-1, 0, 0)))
    add_face(bm, [p100, p110, p111, p101], mat_idx, Vector((1, 0, 0)))


def add_chamfered_cap_box(
    bm: bmesh.types.BMesh,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    chamfer: float,
    mat_idx: int,
) -> None:
    """Box with a crisp 45-deg top chamfer (ideal for stone coping ledges & curbs)."""
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    if z1 < z0:
        z0, z1 = z1, z0
    c = min(chamfer, (x1 - x0) * 0.25, (y1 - y0) * 0.25, (z1 - z0) * 0.45)
    zm = z1 - c

    # Lower vertical section
    add_frustum_z(bm, x0, x1, y0, y1, z0, x0, x1, y0, y1, zm, mat_idx)
    # Upper chamfered cap frustum
    add_frustum_z(bm, x0, x1, y0, y1, zm, x0 + c, x1 - c, y0 + c, y1 - c, z1, mat_idx)


def add_frustum_z(
    bm: bmesh.types.BMesh,
    bx0: float,
    bx1: float,
    by0: float,
    by1: float,
    z0: float,
    tx0: float,
    tx1: float,
    ty0: float,
    ty1: float,
    z1: float,
    mat_idx: int,
) -> None:
    b00 = (bx0, by0, z0)
    b10 = (bx1, by0, z0)
    b11 = (bx1, by1, z0)
    b01 = (bx0, by1, z0)
    t00 = (tx0, ty0, z1)
    t10 = (tx1, ty0, z1)
    t11 = (tx1, ty1, z1)
    t01 = (tx0, ty1, z1)

    add_face(bm, [b00, b01, b11, b10], mat_idx, Vector((0, 0, -1)))
    add_face(bm, [t00, t10, t11, t01], mat_idx, Vector((0, 0, 1)))
    add_face(bm, [b00, b10, t10, t00], mat_idx, Vector((0, -1, 0)))
    add_face(bm, [b11, b01, t01, t11], mat_idx, Vector((0, 1, 0)))
    add_face(bm, [b01, b00, t00, t01], mat_idx, Vector((-1, 0, 0)))
    add_face(bm, [b10, b11, t11, t10], mat_idx, Vector((1, 0, 0)))


def add_beam_between(
    bm: bmesh.types.BMesh,
    a: Vector,
    b: Vector,
    width_u: float,
    width_v: float,
    mat_idx: int,
    up_hint: Vector = Vector((0, 0, 1)),
) -> None:
    axis = b - a
    length = axis.length
    if length < 1e-4:
        return
    t = axis / length
    if abs(t.dot(up_hint)) > 0.96:
        up_hint = Vector((1, 0, 0))
    u = t.cross(up_hint).normalized() * (width_u * 0.5)
    v = u.cross(t).normalized() * (width_v * 0.5)

    a0 = tuple(a - u - v)
    a1 = tuple(a + u - v)
    a2 = tuple(a + u + v)
    a3 = tuple(a - u + v)
    b0 = tuple(b - u - v)
    b1 = tuple(b + u - v)
    b2 = tuple(b + u + v)
    b3 = tuple(b - u + v)

    add_face(bm, [a0, a3, a2, a1], mat_idx, -t)
    add_face(bm, [b0, b1, b2, b3], mat_idx, t)
    add_face(bm, [a0, a1, b1, b0], mat_idx, -v)
    add_face(bm, [a2, a3, b3, b2], mat_idx, v)
    add_face(bm, [a3, a0, b0, b3], mat_idx, -u)
    add_face(bm, [a1, a2, b2, b1], mat_idx, u)


def roof_outer_z(abs_x: float) -> float:
    t = abs_x / ROOF_EAVE_X
    return ROOF_RIDGE_Z + (ROOF_EAVE_Z - ROOF_RIDGE_Z) * t


def roof_soffit_z(abs_x: float) -> float:
    return roof_outer_z(abs_x) - ROOF_THICK


# ---------------------------------------------------------------------------
# Bridge architecture sections (Pass 2 polished)
# ---------------------------------------------------------------------------


def build_abutments(bm: bmesh.types.BMesh) -> None:
    """Battered granite abutments with stepped coping ledges, buried solidly to Z = -3.50 m."""
    seat_z = DECK_Z - 0.56    # 2.44 m
    cap_z = DECK_Z - 0.38     # 2.62 m
    wing_top_z = DECK_Z - 0.02

    for sign in (-1.0, 1.0):
        y_outer = sign * SPAN_HALF
        y_inner = sign * (SPAN_HALF - ABUTMENT_LEN_Y)
        y0_top, y1_top = (y_outer, y_inner) if sign < 0 else (y_inner, y_outer)

        if sign < 0:
            by0, by1 = y_outer - 0.35, y_inner + 0.45
        else:
            by0, by1 = y_inner - 0.45, y_outer + 0.35

        # Main buried battered granite pier (Z = -3.50 .. 2.44 m)
        add_frustum_z(
            bm,
            bx0=-4.65, bx1=4.65, by0=by0, by1=by1, z0=ABUTMENT_BOT_Z,
            tx0=-4.02, tx1=4.02, ty0=y0_top, ty1=y1_top, z1=seat_z,
            mat_idx=MAT_GRANITE,
        )

        # Chamfered overhanging granite bridge-seat coping ledge
        add_chamfered_cap_box(
            bm,
            -4.16, 4.16,
            min(y0_top, y1_top) - 0.06,
            max(y0_top, y1_top) + 0.06,
            seat_z, cap_z,
            chamfer=0.05,
            mat_idx=MAT_GRANITE,
        )

        # Chamfered flanking granite shoulder pedestals under portal posts
        for sx in (-1.0, 1.0):
            px0 = sx * (ROAD_HALF + 0.04)
            px1 = sx * 4.08
            add_chamfered_cap_box(
                bm, px0, px1, y0_top, y1_top, cap_z, wing_top_z,
                chamfer=0.045,
                mat_idx=MAT_GRANITE,
            )


def build_deck(bm: bmesh.types.BMesh) -> None:
    """Solid sub-deck, heavy stringers, flush plank deck at exact Z = 3.00 m, and chamfered curbs."""
    sub_bot_z = DECK_Z - 0.56
    sub_top_z = DECK_Z - 0.12

    for x_pos in (-3.55, -1.85, 0.0, 1.85, 3.55):
        add_box(
            bm,
            x_pos - 0.18, x_pos + 0.18,
            -SPAN_HALF + 0.05, SPAN_HALF - 0.05,
            sub_bot_z, sub_top_z - 0.08,
            MAT_TIMBER,
        )

    for i in range(13):
        y_j = -SPAN_HALF + 0.60 + i * ((2.0 * SPAN_HALF - 1.20) / 12.0)
        add_box(
            bm,
            -WALL_OUT_X + 0.04, WALL_OUT_X - 0.04,
            y_j - 0.10, y_j + 0.10,
            sub_bot_z + 0.04, sub_top_z - 0.04,
            MAT_TIMBER,
        )

    # Continuous solid sub-deck slab (zero daylight leaks)
    add_box(
        bm,
        -WALL_OUT_X + 0.04, WALL_OUT_X - 0.04,
        -SPAN_HALF, SPAN_HALF,
        sub_top_z - 0.08, sub_top_z,
        MAT_TIMBER,
    )

    # Flush transverse timber deck planks with top at EXACT Z = 3.00 m
    plank_count = 36
    plank_step = (2.0 * SPAN_HALF) / plank_count
    plank_gap = 0.012
    for i in range(plank_count):
        y0 = -SPAN_HALF + i * plank_step + (0.0 if i == 0 else plank_gap * 0.5)
        y1 = -SPAN_HALF + (i + 1) * plank_step - (0.0 if i == plank_count - 1 else plank_gap * 0.5)
        add_box(
            bm,
            -WALL_IN_X - 0.06, WALL_IN_X + 0.06,
            y0, y1,
            sub_top_z, DECK_Z,
            MAT_PLANK,
        )

    # Chamfered inner timber wheel-guard curbs strictly outside ROAD_HALF (-3.20..+3.20)
    for sx in (-1.0, 1.0):
        x0 = sx * ROAD_HALF
        x1 = sx * (ROAD_HALF + CURB_W)
        add_chamfered_cap_box(
            bm, x0, x1, -SPAN_HALF, SPAN_HALF, DECK_Z, DECK_Z + CURB_H,
            chamfer=0.045,
            mat_idx=MAT_TIMBER,
        )


def build_walls_and_trusses(bm: bmesh.types.BMesh) -> None:
    """Side timber truss walls, board-and-batten barn-red cladding, scenic windows, and tie beams."""
    post_ys = [-8.75, -6.75, -4.50, -2.25, 0.0, 2.25, 4.50, 6.75, 8.75]

    for sx in (-1.0, 1.0):
        frame_in = sx * WALL_IN_X
        frame_out = sx * (WALL_OUT_X - 0.08)
        clad_in = sx * (WALL_OUT_X - 0.08)
        clad_out = sx * WALL_OUT_X

        # Bottom sill plate & top wall plate (strictly >= CLEAR_HEADROOM_MIN_Z)
        add_box(bm, frame_in, frame_out, -SPAN_HALF, SPAN_HALF, DECK_Z, DECK_Z + 0.24, MAT_TIMBER)
        add_box(bm, frame_in, frame_out, -SPAN_HALF, SPAN_HALF, CLEAR_HEADROOM_MIN_Z, WALL_TOP_Z, MAT_TIMBER)

        # Horizontal window sill & header rails
        add_box(bm, frame_in, frame_out, -SPAN_HALF, SPAN_HALF, WAINSCOT_TOP_Z - 0.16, WAINSCOT_TOP_Z + 0.04, MAT_TIMBER)
        add_box(bm, frame_in, frame_out, -SPAN_HALF, SPAN_HALF, WINDOW_TOP_Z - 0.04, WINDOW_TOP_Z + 0.18, MAT_TIMBER)

        # Vertical structural timber posts
        for py in post_ys:
            half_w = 0.16 if abs(py) > 8.0 else 0.13
            add_box(bm, frame_in, frame_out, py - half_w, py + half_w, DECK_Z + 0.24, CLEAR_HEADROOM_MIN_Z, MAT_TIMBER)

        # Diagonal Burr/Howe-style X-truss braces in the scenic window bays
        mid_bays = [(-6.75, -4.50), (-4.50, -2.25), (-2.25, 0.0), (0.0, 2.25), (2.25, 4.50), (4.50, 6.75)]
        truss_x = sx * (WALL_IN_X + 0.16)
        for ya, yb in mid_bays:
            z_lo = WAINSCOT_TOP_Z + 0.04
            z_hi = WINDOW_TOP_Z - 0.04
            add_beam_between(
                bm,
                Vector((truss_x, ya + 0.12, z_lo)),
                Vector((truss_x, yb - 0.12, z_hi)),
                width_u=0.14, width_v=0.14,
                mat_idx=MAT_TIMBER,
                up_hint=Vector((1, 0, 0)),
            )
            add_beam_between(
                bm,
                Vector((truss_x, ya + 0.12, z_hi)),
                Vector((truss_x, yb - 0.12, z_lo)),
                width_u=0.12, width_v=0.12,
                mat_idx=MAT_TIMBER,
                up_hint=Vector((1, 0, 0)),
            )

        # Barn-red lower wainscot wall & upper frieze wall (strictly below roof soffit)
        add_box(bm, clad_in, clad_out, -SPAN_HALF, SPAN_HALF, DECK_Z - 0.12, WAINSCOT_TOP_Z, MAT_BARN_RED)
        add_box(bm, clad_in, clad_out, -SPAN_HALF, SPAN_HALF, WINDOW_TOP_Z, WALL_TOP_Z - 0.02, MAT_BARN_RED)

        # Barn-red solid corner bays at both portal ends
        add_box(bm, clad_in, clad_out, -SPAN_HALF, -WINDOW_SPAN_HALF, WAINSCOT_TOP_Z, WINDOW_TOP_Z, MAT_BARN_RED)
        add_box(bm, clad_in, clad_out, WINDOW_SPAN_HALF, SPAN_HALF, WAINSCOT_TOP_Z, WINDOW_TOP_Z, MAT_BARN_RED)

        # Chamfered exterior window sill & header drip-cap trim
        add_chamfered_cap_box(
            bm,
            sx * (WALL_OUT_X - 0.02), sx * (WALL_OUT_X + 0.10),
            -WINDOW_SPAN_HALF - 0.14, WINDOW_SPAN_HALF + 0.14,
            WAINSCOT_TOP_Z - 0.08, WAINSCOT_TOP_Z + 0.07,
            chamfer=0.03,
            mat_idx=MAT_TIMBER,
        )
        add_chamfered_cap_box(
            bm,
            sx * (WALL_OUT_X - 0.02), sx * (WALL_OUT_X + 0.10),
            -WINDOW_SPAN_HALF - 0.14, WINDOW_SPAN_HALF + 0.14,
            WINDOW_TOP_Z - 0.04, WINDOW_TOP_Z + 0.11,
            chamfer=0.03,
            mat_idx=MAT_TIMBER,
        )

        # Exterior vertical timber corner trim boards at both ends of the red siding
        for sy in (-1.0, 1.0):
            cy = sy * (SPAN_HALF - 0.08)
            add_box(
                bm,
                sx * (WALL_OUT_X - 0.02), sx * (WALL_OUT_X + 0.06),
                cy - 0.10, cy + 0.10,
                DECK_Z - 0.06, WALL_TOP_Z - 0.02,
                MAT_TIMBER,
            )

    # Interior overhead tie beams + exposed roof rafters & collar ties (strictly >= 8.86 m!)
    for py in post_ys:
        # Horizontal tie beam across tunnel (bottom at Z = 8.86 m)
        add_box(
            bm,
            -WALL_IN_X - 0.10, WALL_IN_X + 0.10,
            py - 0.13, py + 0.13,
            CLEAR_HEADROOM_MIN_Z, CLEAR_HEADROOM_MIN_Z + 0.26,
            MAT_TIMBER,
        )
        # Interior sloped roof rafters beneath the timber soffit
        for sx in (-1.0, 1.0):
            p_wall = Vector((sx * WALL_IN_X, py, roof_soffit_z(WALL_IN_X) - 0.09))
            p_ridge = Vector((0.0, py, roof_soffit_z(0.0) - 0.11))
            add_beam_between(
                bm, p_wall, p_ridge,
                width_u=0.14, width_v=0.16,
                mat_idx=MAT_TIMBER,
                up_hint=Vector((0, 1, 0)),
            )
        # Short upper collar tie near roof peak (Z = 10.22..10.38 m)
        add_box(bm, -1.35, 1.35, py - 0.08, py + 0.08, 10.20, 10.36, MAT_TIMBER)


def build_portals(bm: bmesh.types.BMesh) -> None:
    """Bold chamfered timber portal frames, gable tympanums (zero red ceiling bleed), and gable vents."""
    for sign in (-1.0, 1.0):
        y_face = sign * SPAN_HALF
        y_in = sign * (SPAN_HALF - 0.26)
        y_trim = sign * (SPAN_HALF + 0.12)
        yt0, yt1 = (y_trim, y_in) if sign < 0 else (y_in, y_trim)
        y_ext0, y_ext1 = (y_trim, y_face) if sign < 0 else (y_face, y_trim)

        # Heavy vertical portal jamb posts (strictly outside clear roadway |X| >= 3.20 m)
        for sx in (-1.0, 1.0):
            add_box(bm, sx * ROAD_HALF, sx * (WALL_OUT_X + 0.05), yt0, yt1, DECK_Z, WALL_TOP_Z + 0.04, MAT_TIMBER)

        # Full-depth portal lintel header beam (bottom at Z = 8.86 m >= 8.80 m)
        # Covers the entire y_in..y_trim depth so zero red sliver can ever peek down into the tunnel!
        add_box(
            bm,
            -(WALL_OUT_X + 0.08), WALL_OUT_X + 0.08,
            yt0, yt1,
            CLEAR_HEADROOM_MIN_Z, WALL_TOP_Z + 0.12,
            MAT_TIMBER,
        )

        # Gable tympanum above portal lintel:
        # Exterior face = MAT_BARN_RED, interior tunnel-facing face = MAT_TIMBER (clean warm timber ceiling!)
        gable_base_z = WALL_TOP_Z + 0.08
        gable_peak_z = ROOF_RIDGE_Z - ROOF_THICK - 0.04
        gable_half_x = WALL_OUT_X - 0.06

        bl_in = (-gable_half_x, y_in, gable_base_z)
        br_in = (gable_half_x, y_in, gable_base_z)
        pk_in = (0.0, y_in, gable_peak_z)

        bl_out = (-gable_half_x, y_face, gable_base_z)
        br_out = (gable_half_x, y_face, gable_base_z)
        pk_out = (0.0, y_face, gable_peak_z)

        n_out = Vector((0, sign, 0))
        add_face(bm, [bl_out, br_out, pk_out], MAT_BARN_RED, n_out)
        add_face(bm, [bl_in, pk_in, br_in], MAT_TIMBER, -n_out)
        add_face(bm, [bl_in, br_in, br_out, bl_out], MAT_TIMBER, Vector((0, 0, -1)))
        add_face(bm, [bl_in, bl_out, pk_out, pk_in], MAT_TIMBER, Vector((-1, 0, 1)).normalized())
        add_face(bm, [br_in, pk_in, pk_out, br_out], MAT_TIMBER, Vector((1, 0, 1)).normalized())

        # Decorative exterior timber king-post, collar beam, diagonal gable struts, and louvered vent frame
        add_box(bm, -0.14, 0.14, y_ext0, y_ext1, gable_base_z, gable_peak_z - 0.12, MAT_TIMBER)
        add_box(bm, -1.70, 1.70, y_ext0, y_ext1, gable_base_z + 0.62, gable_base_z + 0.82, MAT_TIMBER)
        for sx in (-1.0, 1.0):
            add_beam_between(
                bm,
                Vector((sx * 0.12, sign * (SPAN_HALF + 0.05), gable_base_z + 0.08)),
                Vector((sx * 1.15, sign * (SPAN_HALF + 0.05), gable_base_z + 0.72)),
                width_u=0.12, width_v=0.12,
                mat_idx=MAT_TIMBER,
                up_hint=Vector((0, 1, 0)),
            )

        # Recessed diamond/rectangular timber gable louver vent box above collar beam
        vent_z0 = gable_base_z + 0.84
        vent_z1 = gable_base_z + 1.46
        add_box(bm, -0.46, 0.46, y_ext0, y_ext1, vent_z0, vent_z0 + 0.10, MAT_TIMBER)
        add_box(bm, -0.46, 0.46, y_ext0, y_ext1, vent_z1 - 0.10, vent_z1, MAT_TIMBER)
        for sx in (-1.0, 1.0):
            add_box(bm, sx * 0.36, sx * 0.46, y_ext0, y_ext1, vent_z0, vent_z1, MAT_TIMBER)
        # 3 angled timber louver slats
        for k in range(3):
            lz = vent_z0 + 0.16 + k * 0.13
            add_box(bm, -0.36, 0.36, y_ext0, y_ext1, lz, lz + 0.06, MAT_TIMBER)


def build_roof(bm: bmesh.types.BMesh) -> None:
    """Flared overhanging slate gable roof with chamfered bargeboards, fascia, and bold ridge cap."""
    y0 = -(SPAN_HALF + ROOF_OVERHANG_Y)
    y1 = +(SPAN_HALF + ROOF_OVERHANG_Y)

    ridge_top = ROOF_RIDGE_Z
    ridge_bot = ROOF_RIDGE_Z - ROOF_THICK
    eave_top = ROOF_EAVE_Z
    eave_bot = ROOF_EAVE_Z - ROOF_THICK

    for sx in (-1.0, 1.0):
        ex = sx * ROOF_EAVE_X
        rt0 = (0.0, y0, ridge_top)
        rt1 = (0.0, y1, ridge_top)
        et0 = (ex, y0, eave_top)
        et1 = (ex, y1, eave_top)

        rb0 = (0.0, y0, ridge_bot)
        rb1 = (0.0, y1, ridge_bot)
        eb0 = (ex, y0, eave_bot)
        eb1 = (ex, y1, eave_bot)

        n_top = Vector((sx * (ridge_top - eave_top), 0.0, ROOF_EAVE_X)).normalized()
        n_bot = -n_top

        add_face(bm, [rt0, rt1, et1, et0], MAT_SLATE, n_top)
        add_face(bm, [rb0, eb0, eb1, rb1], MAT_TIMBER, n_bot)
        add_face(bm, [et0, et1, eb1, eb0], MAT_TIMBER, Vector((sx, 0, 0)))
        add_face(bm, [rt0, et0, eb0, rb0], MAT_TIMBER, Vector((0, -1, 0)))
        add_face(bm, [rt1, rb1, eb1, et1], MAT_TIMBER, Vector((0, 1, 0)))

        # Proud chamfered gable bargeboards framing both roof ends
        for sy in (-1.0, 1.0):
            by = sy * (SPAN_HALF + ROOF_OVERHANG_Y + 0.04)
            add_beam_between(
                bm,
                Vector((0.0, by, ridge_top - 0.10)),
                Vector((ex, by, eave_top - 0.10)),
                width_u=0.10, width_v=0.30,
                mat_idx=MAT_TIMBER,
                up_hint=Vector((0, 1, 0)),
            )

    # Bold chamfered slate ridge cap running the full roof length
    add_chamfered_cap_box(
        bm, -0.25, 0.25, y0 - 0.08, y1 + 0.08, ridge_top - 0.04, ridge_top + 0.18,
        chamfer=0.07,
        mat_idx=MAT_SLATE,
    )

    # Exposed timber ridge beam & purlins extending past bargeboards
    add_box(bm, -0.14, 0.14, y0 - 0.14, y1 + 0.14, ridge_bot - 0.24, ridge_bot + 0.02, MAT_TIMBER)
    for sx in (-1.0, 1.0):
        px = sx * (ROOF_EAVE_X * 0.52)
        pz = roof_soffit_z(abs(px))
        add_box(bm, px - 0.11, px + 0.11, y0 - 0.10, y1 + 0.10, pz - 0.20, pz + 0.02, MAT_TIMBER)


def build_knee_braces_and_lanterns(bm: bmesh.types.BMesh) -> None:
    """Outer eave knee braces, under-deck corbel struts, and high-mounted warm amber wall lanterns."""
    post_ys = [-8.75, -6.75, -4.50, -2.25, 0.0, 2.25, 4.50, 6.75, 8.75]

    # Outer eave knee braces supporting the flared overhanging roof
    for sx in (-1.0, 1.0):
        for py in post_ys:
            p_wall = Vector((sx * (WALL_OUT_X - 0.04), py, 7.62))
            p_eave = Vector((sx * (ROOF_EAVE_X - 0.22), py, ROOF_EAVE_Z - ROOF_THICK + 0.04))
            add_beam_between(
                bm, p_wall, p_eave,
                width_u=0.16, width_v=0.16,
                mat_idx=MAT_TIMBER,
                up_hint=Vector((0, 1, 0)),
            )

    # Under-deck heavy timber corbel struts from stone abutments up to longitudinal stringers
    for sign_y in (-1.0, 1.0):
        y_pier = sign_y * (SPAN_HALF - ABUTMENT_LEN_Y - 0.04)
        y_deck = sign_y * (SPAN_HALF - ABUTMENT_LEN_Y - 2.35)
        for x_pos in (-3.55, -1.85, 0.0, 1.85, 3.55):
            add_beam_between(
                bm,
                Vector((x_pos, y_pier, 0.95)),
                Vector((x_pos, y_deck, DECK_Z - 0.48)),
                width_u=0.22, width_v=0.22,
                mat_idx=MAT_TIMBER,
                up_hint=Vector((1, 0, 0)),
            )

    # Two warm matte amber-glass wall lanterns mounted high on the inner mid-span posts
    # Strictly outside clear roadway (|X| = 3.22 .. 3.44 m > ROAD_HALF = 3.20 m) so
    # the -3.20..+3.20 m chase-camera envelope stays 100% unobstructed!
    for sx in (-1.0, 1.0):
        lx_wall = sx * WALL_IN_X            # 3.42 m (inner face of post)
        lx_center = sx * (ROAD_HALF + 0.13) # 3.33 m (glass spans 3.24..3.42 m, outside 3.20 m!)
        ly = 0.0
        lz_mid = 7.45

        # Timber wall backplate & cantilevered bracket arm
        add_box(bm, lx_wall - sx * 0.04, lx_wall + sx * 0.04, ly - 0.11, ly + 0.11, lz_mid - 0.34, lz_mid + 0.34, MAT_TIMBER)
        add_box(bm, lx_center - sx * 0.04, lx_wall, ly - 0.04, ly + 0.04, lz_mid + 0.22, lz_mid + 0.30, MAT_TIMBER)
        add_beam_between(
            bm,
            Vector((lx_wall, ly, lz_mid - 0.26)),
            Vector((lx_center, ly, lz_mid - 0.18)),
            width_u=0.06, width_v=0.06,
            mat_idx=MAT_TIMBER,
            up_hint=Vector((0, 1, 0)),
        )

        # Lantern amber glass housing (tapered frustum, strictly |X| >= 3.24 m)
        add_frustum_z(
            bm,
            bx0=lx_center - 0.075, bx1=lx_center + 0.075, by0=ly - 0.095, by1=ly + 0.095, z0=lz_mid - 0.18,
            tx0=lx_center - 0.090, tx1=lx_center + 0.090, ty0=ly - 0.120, ty1=ly + 0.120, z1=lz_mid + 0.14,
            mat_idx=MAT_LANTERN,
        )
        # Pyramidal slate lantern roof cap & lower finial base
        add_frustum_z(
            bm,
            bx0=lx_center - 0.105, bx1=lx_center + 0.105, by0=ly - 0.145, by1=ly + 0.145, z0=lz_mid + 0.14,
            tx0=lx_center - 0.025, tx1=lx_center + 0.025, ty0=ly - 0.030, ty1=ly + 0.030, z1=lz_mid + 0.26,
            mat_idx=MAT_SLATE,
        )
        add_frustum_z(
            bm,
            bx0=lx_center - 0.030, bx1=lx_center + 0.030, by0=ly - 0.035, by1=ly + 0.035, z0=lz_mid - 0.26,
            tx0=lx_center - 0.085, tx1=lx_center + 0.085, ty0=ly - 0.105, ty1=ly + 0.105, z1=lz_mid - 0.18,
            mat_idx=MAT_SLATE,
        )


# ---------------------------------------------------------------------------
# World-aligned UVs & smooth continuous linear COLOR_0 >= 0.27 AO
# ---------------------------------------------------------------------------


def assign_uvs_and_vertex_colors(mesh: bpy.types.Mesh) -> None:
    """Assign material-tailored world-aligned UVs and smooth linear COLOR_0 >= 0.27 AO."""
    uv_layer = mesh.uv_layers.new(name="UVMap")
    col_attr = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0

    verts = mesh.vertices
    roof_slope_len = math.hypot(ROOF_EAVE_X, ROOF_RIDGE_Z - ROOF_EAVE_Z)

    for poly in mesh.polygons:
        n = poly.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        mi = poly.material_index

        for li in poly.loop_indices:
            v = verts[mesh.loops[li].vertex_index].co

            # Material-specific world-aligned UVs (no face seams, crisp scale)
            if mi == MAT_BARN_RED:
                # Vertical boards: U along wall length, V along Z
                horiz = v.y if ax >= ay else v.x
                u, w = horiz / 2.2, v.z / 2.2
            elif mi == MAT_GRANITE:
                # Continuous 4x4 ashlar masonry courses around all four abutment faces
                if az >= ax and az >= ay:
                    u, w = v.x / 2.2, v.y / 2.2
                elif ax >= ay:
                    u, w = v.y / 2.2, v.z / 1.35
                else:
                    u, w = v.x / 2.2, v.z / 1.35
            elif mi == MAT_SLATE:
                # Horizontal shingle courses along Y, stepping up true slope distance
                slope_s = (abs(v.x) / ROOF_EAVE_X) * roof_slope_len
                u, w = v.y / 2.4, (roof_slope_len - slope_s) / 2.0
            elif mi == MAT_PLANK:
                # Transverse deck planks across X, seam repeat along Y
                if az >= ax and az >= ay:
                    u, w = v.x / 3.4, v.y / 2.4
                else:
                    u, w = v.x / 2.4, v.z / 1.2
            else:
                # Timber & lantern: align wood grain along longest face axis (vertical on posts, horizontal on beams)
                poly_pts = [verts[mesh.loops[i].vertex_index].co for i in poly.loop_indices]
                dx = max(p.x for p in poly_pts) - min(p.x for p in poly_pts)
                dy = max(p.y for p in poly_pts) - min(p.y for p in poly_pts)
                dz = max(p.z for p in poly_pts) - min(p.z for p in poly_pts)
                if az >= ax and az >= ay:
                    u, w = (v.y / 2.0, v.x / 2.0) if dy > dx else (v.x / 2.0, v.y / 2.0)
                elif dz > max(dx, dy) * 1.15:
                    horiz = v.y if ax >= ay else v.x
                    u, w = v.z / 2.0, horiz / 2.0
                elif ax >= ay:
                    u, w = v.y / 2.0, v.z / 2.0
                else:
                    u, w = v.x / 2.0, v.z / 2.0

            uv_layer.data[li].uv = (u, w)

            # Smooth continuous AO (strictly >= 0.44 linear, well above 0.27 floor)
            if mi == MAT_LANTERN:
                # Warm bright matte lantern glass
                col_attr.data[li].color = (0.98, 0.96, 0.92, 1.0)
                continue

            h_t = clamp((v.z - ABUTMENT_BOT_Z) / (ROOF_RIDGE_Z - ABUTMENT_BOT_Z), 0.0, 1.0)
            up_bias = 0.5 + 0.5 * n.z
            shade = 0.64 + 0.20 * h_t + 0.14 * up_bias

            # Under-eave shade along upper exterior wall right beneath roof overhang
            if abs(v.x) > WALL_IN_X and 8.0 <= v.z <= 9.06:
                eave_t = clamp((v.z - 8.0) / 1.06, 0.0, 1.0)
                shade *= lerp(1.0, 0.84, eave_t)

            # Ground-contact darkening on granite abutments near and below Z = 0.0
            if v.z < 0.60:
                ground_t = clamp((0.60 - v.z) / 4.10, 0.0, 1.0)
                shade *= lerp(1.0, 0.72, ground_t)

            # Sunlit roof/ridge lift
            if mi == MAT_SLATE and n.z > 0.3:
                ridge_t = clamp(1.0 - abs(v.x) / ROOF_EAVE_X, 0.0, 1.0)
                shade = lerp(shade, 1.0, 0.35 + 0.35 * ridge_t)

            shade = clamp(shade, 0.44, 1.0)
            col_attr.data[li].color = (shade, shade, shade, 1.0)


def build(textures: dict[str, str]) -> bpy.types.Object:
    clear_scene()
    bm = bmesh.new()

    build_abutments(bm)
    build_deck(bm)
    build_walls_and_trusses(bm)
    build_portals(bm)
    build_roof(bm)
    build_knee_braces_and_lanterns(bm)

    # Weld coincident corners and mark selective sharp creases (~42 deg).
    # add_face() winds every face strictly outward, so never call recalc_face_normals().
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    for edge in bm.edges:
        if len(edge.link_faces) == 2:
            angle = edge.calc_face_angle(0.0)
            edge.smooth = angle < math.radians(42.0)

    mesh = bpy.data.meshes.new("pp_bridge_covered")
    bm.to_mesh(mesh)
    bm.free()

    assign_uvs_and_vertex_colors(mesh)

    obj = bpy.data.objects.new("pp_bridge_covered", mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    # Apply EDGE_SPLIT on selective sharp creases for crisp architectural shading
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = False
    mod.use_edge_sharp = True
    bpy.ops.object.modifier_apply(modifier=mod.name)

    for mat_name in ("BarnRed", "TimberOak", "GraniteStone", "SlateRoof", "PlankDeck"):
        obj.data.materials.append(make_textured_matte_material(mat_name, textures[mat_name]))
    obj.data.materials.append(make_solid_matte_material("LanternAmber", LANTERN_AMBER_HEX))

    tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    print(f"built pp_bridge_covered (Pass 2 polished): tris={tris} deck_z={DECK_Z:.2f}")
    return obj


# ---------------------------------------------------------------------------
# Matte PBR materials & glTF export
# ---------------------------------------------------------------------------


def make_textured_matte_material(name: str, image_path: str) -> bpy.types.Material:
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


def make_solid_matte_material(name: str, hex_code: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")

    rgb = nodes.new(type="ShaderNodeRGB")
    rgb.outputs[0].default_value = hex_to_linear_rgba(hex_code)

    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Col"

    mix = nodes.new(type="ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0

    links.new(rgb.outputs["Color"], mix.inputs["A"])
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
    path = os.path.join(MODELS_DIR, "pp_bridge_covered.gltf")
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

    # Clean external texture URIs pointing to ../textures/bridge_covered_*.png
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        picked = None
        for fname in TEX_FILES.values():
            stem = fname[:-4].lower()
            if stem in raw:
                picked = fname
                break
        if picked is None:
            raise RuntimeError(f"Unrecognized exported image entry: {img}")
        img["uri"] = f"../textures/{picked}"
        img["name"] = picked
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    exts_used = set(doc.get("extensionsUsed", []))
    exts_used.add("KHR_materials_specular")
    doc["extensionsUsed"] = sorted(exts_used)

    lantern_rgba = [round(v, 5) for v in hex_to_linear_rgba(LANTERN_AMBER_HEX)]
    for mat in doc.get("materials", []):
        mname = mat.get("name", "")
        mat["doubleSided"] = False
        mat["alphaMode"] = "OPAQUE"
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        if mname == "LanternAmber":
            pbr["baseColorFactor"] = lantern_rgba
        else:
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        exts = mat.setdefault("extensions", {})
        exts["KHR_materials_specular"] = {"specularFactor": 0.0}

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


# ---------------------------------------------------------------------------
# Automated glTF contract verification
# ---------------------------------------------------------------------------


def verify_gltf(path: str) -> dict:
    """Verify glTF Y-up AABB, deck Z, buried abutments, interior headroom, textures, and COLOR_0."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    accessors = doc["accessors"]
    views = doc["bufferViews"]
    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    total_tris = 0
    c0_min = 1.0
    has_c1 = False

    deck_top_ys: list[float] = []
    deck_up_normals = 0
    abutment_bot_normals = 0
    min_overhead_y = math.inf
    per_mat_tris: dict[str, int] = {}

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        if "COLOR_1" in attrs:
            has_c1 = True

        pacc = accessors[attrs["POSITION"]]
        pbv = views[pacc["bufferView"]]
        pstart = pbv.get("byteOffset", 0) + pacc.get("byteOffset", 0)
        pstride = pbv.get("byteStride", 12)

        nacc = accessors[attrs["NORMAL"]]
        nbv = views[nacc["bufferView"]]
        nstart = nbv.get("byteOffset", 0) + nacc.get("byteOffset", 0)
        nstride = nbv.get("byteStride", 12)

        positions: list[tuple[float, float, float]] = []
        mat_name = doc["materials"][prim["material"]]["name"]

        for i in range(pacc["count"]):
            x, y, z = struct.unpack_from("<3f", blob, pstart + i * pstride)
            nx, ny, nz = struct.unpack_from("<3f", blob, nstart + i * nstride)
            positions.append((x, y, z))
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)

            if mat_name == "PlankDeck" and abs(x) <= WALL_IN_X + 0.10 and ny > 0.9:
                deck_top_ys.append(y)
                deck_up_normals += 1
            if mat_name == "GraniteStone" and abs(y - ABUTMENT_BOT_Z) < 0.01 and ny < -0.9:
                abutment_bot_normals += 1

        iacc = accessors[prim["indices"]]
        ibv = views[iacc["bufferView"]]
        istart = ibv.get("byteOffset", 0) + iacc.get("byteOffset", 0)
        ictype = iacc["componentType"]
        ifmt = "<H" if ictype == 5123 else ("<I" if ictype == 5125 else "<B")
        isize = struct.calcsize(ifmt)
        tris = iacc["count"] // 3
        total_tris += tris
        per_mat_tris[mat_name] = per_mat_tris.get(mat_name, 0) + tris

        band = ROAD_HALF - 0.01
        for t in range(tris):
            i0 = struct.unpack_from(ifmt, blob, istart + (t * 3 + 0) * isize)[0]
            i1 = struct.unpack_from(ifmt, blob, istart + (t * 3 + 1) * isize)[0]
            i2 = struct.unpack_from(ifmt, blob, istart + (t * 3 + 2) * isize)[0]
            tri_pts = [positions[i0], positions[i1], positions[i2]]
            tx_min = min(p[0] for p in tri_pts)
            tx_max = max(p[0] for p in tri_pts)
            ty_max = max(p[1] for p in tri_pts)
            if tx_max > -band and tx_min < band and ty_max > DECK_Z + 0.05:
                poly = tri_pts
                for clip_x, keep_ge in ((-band, True), (band, False)):
                    nxt: list[tuple[float, float, float]] = []
                    if not poly:
                        break
                    for idx_p in range(len(poly)):
                        a = poly[idx_p]
                        b = poly[(idx_p + 1) % len(poly)]
                        in_a = (a[0] >= clip_x) if keep_ge else (a[0] <= clip_x)
                        in_b = (b[0] >= clip_x) if keep_ge else (b[0] <= clip_x)
                        if in_a:
                            nxt.append(a)
                        if in_a != in_b and abs(b[0] - a[0]) > 1e-8:
                            frac = (clip_x - a[0]) / (b[0] - a[0])
                            nxt.append((
                                clip_x,
                                a[1] + (b[1] - a[1]) * frac,
                                a[2] + (b[2] - a[2]) * frac,
                            ))
                    poly = nxt
                for _, vy, _ in poly:
                    if vy > DECK_Z + 0.05:
                        min_overhead_y = min(min_overhead_y, vy)

        if "COLOR_0" in attrs:
            cacc = accessors[attrs["COLOR_0"]]
            cbv = views[cacc["bufferView"]]
            cstart = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
            ctype = cacc["componentType"]
            comps = 4 if cacc["type"] == "VEC4" else 3
            if ctype == 5123:
                cstride = cbv.get("byteStride", comps * 2)
                for i in range(cacc["count"]):
                    vals = struct.unpack_from(f"<{comps}H", blob, cstart + i * cstride)
                    c0_min = min(c0_min, min(vals[:3]) / 65535.0)
            elif ctype == 5126:
                cstride = cbv.get("byteStride", comps * 4)
                for i in range(cacc["count"]):
                    vals = struct.unpack_from(f"<{comps}f", blob, cstart + i * cstride)
                    c0_min = min(c0_min, min(vals[:3]))

    verified_deck_z = round(max(deck_top_ys), 4) if deck_top_ys else -1.0
    clear_headroom_m = round(min_overhead_y - DECK_Z, 4)

    # Verify external texture URIs and PBR rules
    tex_uris = [img["uri"] for img in doc.get("images", [])]
    assert len(tex_uris) == 5 and all(u.startswith("../textures/bridge_covered_") for u in tex_uris), (
        f"Unexpected texture URIs: {tex_uris}"
    )
    for mat in doc.get("materials", []):
        assert mat.get("alphaMode") == "OPAQUE" and mat.get("doubleSided") is False
        pbr = mat["pbrMetallicRoughness"]
        assert pbr["metallicFactor"] == 0.0 and abs(pbr["roughnessFactor"] - 0.96) < 1e-4
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0

    assert deck_up_normals > 0 and abs(verified_deck_z - DECK_Z) < 0.002, (
        f"Deck top must be flush at {DECK_Z:.3f} m, got {verified_deck_z}"
    )
    assert abutment_bot_normals > 0 and abs(mins[1] - ABUTMENT_BOT_Z) < 0.002, (
        f"Abutments must close cleanly at {ABUTMENT_BOT_Z:.3f} m, got min_y={mins[1]:.3f}"
    )
    assert min_overhead_y >= 8.80, (
        f"Interior portal headroom too low: min overhead Z={min_overhead_y:.3f} m (< 8.80 m)"
    )
    assert not has_c1 and c0_min >= 0.27, (
        f"COLOR_0 check failed: c0_min={c0_min:.3f}, has_c1={has_c1}"
    )

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    stats = dict(
        triangles=total_tris,
        per_material_triangles=per_mat_tris,
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_max_m=[round(v, 3) for v in maxs],
        aabb_size_m=size,
        verified_deck_z_m=verified_deck_z,
        verified_min_overhead_z_m=round(min_overhead_y, 3),
        verified_clear_headroom_m=round(clear_headroom_m, 3),
        c0_min_linear=round(c0_min, 3),
        textures=sorted(tex_uris),
    )
    print(
        f"verified pp_bridge_covered.gltf (Pass 2): tris={total_tris} {per_mat_tris}\n"
        f"  glTF AABB min={stats['aabb_min_m']} max={stats['aabb_max_m']} size={size}\n"
        f"  deck_z={verified_deck_z:.3f} m | min_overhead_z={min_overhead_y:.3f} m "
        f"(clear_headroom={clear_headroom_m:.3f} m >= 5.80 m) | c0_min={c0_min:.3f}\n"
        f"  textures={stats['textures']}"
    )
    return stats


# ---------------------------------------------------------------------------
# 3-panel final preview sheet (3/4 hero + interior portal + 35-deg slope test)
# ---------------------------------------------------------------------------


def stitch_horizontal(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    h = imgs[0].size[1]
    widths = [im.size[0] for im in imgs]
    assert all(im.size[1] == h for im in imgs), "Panel height mismatch"

    total_w = sum(widths)
    out_img = bpy.data.images.new("_final_sheet", width=total_w, height=h, alpha=True)
    px_lists = [list(im.pixels[:]) for im in imgs]
    out_px = [0.0] * (total_w * h * 4)

    for y in range(h):
        x_off = 0
        for im_px, w in zip(px_lists, widths):
            row = w * 4
            src0 = y * row
            dst0 = (y * total_w + x_off) * 4
            out_px[dst0 : dst0 + row] = im_px[src0 : src0 + row]
            x_off += w

    out_img.pixels[:] = out_px
    out_img.filepath_raw = out_path
    out_img.file_format = "PNG"
    out_img.save()

    for im in imgs:
        bpy.data.images.remove(im)
    bpy.data.images.remove(out_img)


def render_final_preview() -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"

    world = scene.world or bpy.data.worlds.new("FinalPreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.56, 0.72, 0.90, 1.0)
        bg.inputs[1].default_value = 0.85

    # River plane at Z = 0.0
    bpy.ops.mesh.primitive_plane_add(size=120.0, location=(0.0, 0.0, 0.0))
    river = bpy.context.active_object
    rmat = bpy.data.materials.new("_prev_river")
    rbsdf = rmat.node_tree.nodes.get("Principled BSDF")
    if rbsdf:
        rbsdf.inputs["Base Color"].default_value = (0.16, 0.36, 0.48, 1.0)
        rbsdf.inputs["Roughness"].default_value = 0.92
    river.data.materials.append(rmat)

    # 35-degree riverbank test slope (hidden for panels 1 & 2, shown in panel 3)
    bpy.ops.mesh.primitive_plane_add(size=42.0, location=(0.0, 0.0, -0.8))
    slope = bpy.context.active_object
    slope.rotation_euler = (0.0, math.radians(35.0), 0.0)
    smat = bpy.data.materials.new("_prev_slope")
    sbsdf = smat.node_tree.nodes.get("Principled BSDF")
    if sbsdf:
        sbsdf.inputs["Base Color"].default_value = (0.30, 0.44, 0.24, 1.0)
        sbsdf.inputs["Roughness"].default_value = 0.96
    slope.data.materials.append(smat)
    slope.hide_render = True

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 3.2
    sun.data.color = (1.0, 0.95, 0.86)
    sun.rotation_euler = (math.radians(48.0), math.radians(12.0), math.radians(-36.0))

    bpy.ops.object.light_add(type="SUN")
    fill = bpy.context.active_object
    fill.data.energy = 1.15
    fill.data.color = (0.78, 0.88, 1.0)
    fill.rotation_euler = (math.radians(65.0), math.radians(-8.0), math.radians(145.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    scene.camera = cam
    cam.data.clip_start = 0.05
    cam.data.clip_end = 250.0

    scene.render.resolution_x = 720
    scene.render.resolution_y = 580

    tmp_hero = os.path.join(PREVIEW_DIR, "_tmp_pp_bc_hero.png")
    tmp_portal = os.path.join(PREVIEW_DIR, "_tmp_pp_bc_portal.png")
    tmp_slope = os.path.join(PREVIEW_DIR, "_tmp_pp_bc_slope.png")
    out_sheet = os.path.join(PREVIEW_DIR, "pp_bridge_covered.png")

    # Panel 1: 3/4 Hero exterior view
    cam.data.lens = 35.0
    cam.location = Vector((16.5, -17.5, 8.2))
    cam.rotation_euler = (Vector((0.0, 0.0, 4.8)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = tmp_hero
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)

    # Panel 2: Rider / chase-camera interior portal view
    cam.data.lens = 28.0
    cam.location = Vector((0.55, -15.8, DECK_Z + 2.35))
    cam.rotation_euler = (Vector((0.0, 2.5, DECK_Z + 3.0)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = tmp_portal
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)

    # Panel 3: 35-degree slope-grounding test (verifies -3.50 m buried stone abutments)
    river.hide_render = True
    slope.hide_render = False
    cam.data.lens = 35.0
    cam.location = Vector((18.0, -14.5, 4.5))
    cam.rotation_euler = (Vector((0.0, 0.0, 2.2)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = tmp_slope
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)

    stitch_horizontal([tmp_hero, tmp_portal, tmp_slope], out_sheet)
    for tmp in (tmp_hero, tmp_portal, tmp_slope):
        if os.path.isfile(tmp):
            os.remove(tmp)

    print(f"wrote {out_sheet}")
    return out_sheet


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    textures = generate_all_textures()
    obj = build(textures)
    gltf_path = export_gltf(obj)
    verify_gltf(gltf_path)
    render_final_preview()
    print("PP_BRIDGE_COVERED_PASS2_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
