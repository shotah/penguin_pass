# SPDX-License-Identifier: CC0-1.0
"""Abandoned leaning prairie tool shed for Penguin Pass (`pp_abandoned_shed`).

Stage 3 High-Detail Craftsmanship — Lonely Road abandoned building:
Compact weathered wooden prairie tool shed (~5.0 m wide x 4.0 m deep core,
single-pitch roof rising from Z ~ 2.4 m at back to Z ~ 3.9 m at front).

Craftsmanship & abandonment features:
1. Solid battered weathered fieldstone foundation and seamless front debris
   apron both extending down to Blender Z = -1.20 m (glTF Y = -1.20 m).
2. Subtle ~4.2-degree structural lean (rack toward +X) across the chamfered
   timber corner posts, studs, girts, and roof framing.
3. Caved-in front-right (+X, -Y) roof corner with raised 3D corrugated tin
   standing-seam ribs, horizontal sheet-lap ridges, curled/bent torn sheet-
   metal rim lips, splintered rafters & purlins, and cleanly seated collapsed
   tin sheets over a solid cool-shaded interior.
4. Wide-open doorless front bay (-Y) with bold 3D rusted iron strap hinges
   (lower hinge bent/dangling where the door tore away) and padlock hasp,
   looking into a framed interior workbench with bench vise, shelves, and a
   weathered prairie shovel leaning inside the doorway jamb.
5. Grounded front debris apron holding the fallen door planks, a slumped stack
   of weathered boards, 2 faceted prairie fieldstones, a corner-braced slatted
   wooden crate, and a 16-stave smooth-shaded rain barrel with recessed chime
   rim and 3D riveted iron hoops.
6. Heavily weathered, chalky peeling dusty barn-red & silver-grey siding with
   organic diagonally-snapped/bowed broken boards, plus a broken side window
   with splintered muntins, nailed rough crossbars, and 3D nail heads.
7. Default smooth shading with selective sharp edge splits (~43 deg) on hard
   timber, stone, and sheet-metal creases.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_abandoned_shed.py"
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

ASSET_ID = "pp_abandoned_shed"

# Material slot indices
MAT_STONE = 0
MAT_WOOD = 1
MAT_RED = 2
MAT_ROOF = 3

# Grounding datums (Blender Z -> glTF Y)
# Both main fieldstone foundation and front debris apron extend smoothly to -1.20 m
FOOT_Z0 = -1.20
APRON_Z0 = -1.20

# Structural lean parameters (upper shell racks ~4.2 deg toward +X above sill)
LEAN_Z0 = 0.20
LEAN_DEG = 4.2
LEAN_TAN = math.tan(math.radians(LEAN_DEG))

# World-aligned stone course scale
STONE_BLOCK_W = 0.44
STONE_BLOCK_H = 0.26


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


# Shadowed interior (cool umber-slate, legible at 1280x800) & iron accent vertex colours
COL_SHADOW_DEEP = ao_col(0.64, cool=0.16)
COL_SHADOW_MID = ao_col(0.74, cool=0.12)
COL_SHADOW_UPPER = ao_col(0.83, cool=0.07)
COL_IRON_B = ao_col(0.60, cool=0.18)
COL_IRON_T = ao_col(0.68, cool=0.12)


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
    """Generate four 512x512 seamless matte painterly textures (`abandoned_shed_*.png`)."""

    # 1) abandoned_shed_stone.png — Weathered prairie fieldstone & dusty earth mortar
    base_stone = hex_srgb(0x8D8679)
    row_cuts = (
        (0.00, 0.24, 0.52, 0.77, 1.00),
        (0.00, 0.19, 0.45, 0.71, 1.00),
        (0.00, 0.29, 0.56, 0.82, 1.00),
        (0.00, 0.16, 0.41, 0.69, 1.00),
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
        h_warm = _hash2(col + 17, row + 5, 5.1)
        h_lichen = _hash2(col + 31, row + 13, 9.4)

        tone = 0.84 + 0.28 * h_blk
        warm = (h_warm - 0.5) * 0.055

        n_broad = _fbm(u, v, 5, 5, 3, 11.2)
        n_facet = _fbm(u, v, 10, 10, 2, 23.4)
        grain = 0.90 + 0.14 * n_broad + 0.04 * (n_facet - 0.5)

        bevel = (
            1.0
            + 0.070 * clamp01((v_loc - 0.79) / 0.15)
            - 0.075 * clamp01((0.17 - v_loc) / 0.12)
        )

        edge_v = min(v_loc, 1.0 - v_loc)
        edge_u = min(uu - u0, u1 - uu) * rows
        mortar_w = 0.068
        m_fac = min(clamp01(edge_v / mortar_w), clamp01(edge_u / mortar_w))
        m_smooth = m_fac * m_fac * (3.0 - 2.0 * m_fac)

        sr = (base_stone[0] + warm) * tone * grain * bevel
        sg = (base_stone[1] + warm * 0.55) * tone * grain * bevel
        sb = (base_stone[2] - warm * 0.35) * tone * grain * bevel

        # Subtle prairie sage-ochre lichen smudge on a few weathered fieldstones
        if h_lichen > 0.72 and n_broad > 0.54:
            lm = clamp01((n_broad - 0.54) * 1.4) * 0.26
            sr = sr * (1.0 - lm) + 0.52 * lm
            sg = sg * (1.0 - lm) + 0.54 * lm
            sb = sb * (1.0 - lm) + 0.42 * lm

        # Warm dusty prairie earth mortar (strictly >= 0.25 luma)
        mr, mg, mb = 0.40, 0.38, 0.34
        r = mr + (sr - mr) * m_smooth
        g = mg + (sg - mg) * m_smooth
        b = mb + (sb - mb) * m_smooth

        lum = srgb_lum((r, g, b))
        if lum < 0.22:
            boost = 0.22 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (r, g, b)

    # 2) abandoned_shed_wood.png — Sun-bleached silver-brown weathered prairie timber
    base_wood = hex_srgb(0x94836E)
    silver_wood = hex_srgb(0x8D8E89)

    def wood_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 4
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 3, 4.7)
        h2 = _hash2(plank + 19, 11, 8.9)

        # Mix warm sun-baked tan and silver-grey driftwood across boards
        silv = 0.15 + 0.45 * h2
        br = base_wood[0] * (1.0 - silv) + silver_wood[0] * silv
        bg = base_wood[1] * (1.0 - silv) + silver_wood[1] * silv
        bb = base_wood[2] * (1.0 - silv) + silver_wood[2] * silv

        tone = 0.86 + 0.22 * h1
        u_warp = (u + (_fbm(u, v, 4, 2, 2, 17.3) - 0.5) * 0.045) % 1.0
        fib_broad = _fbm(u_warp, v, 10, 2, 3, 21.1)
        fib_fine = _fbm(u_warp, v, 24, 4, 2, 33.7)
        grain = 0.87 + 0.18 * fib_broad + 0.06 * (fib_fine - 0.5)

        # Subtle weathered plank seam
        edge = min(u_loc, 1.0 - u_loc)
        seam = 0.74 + 0.26 * clamp01(edge / 0.055)

        weather = 0.94 + 0.06 * math.sin(v * 2.0 * math.pi + h1 * 5.2)
        scale = tone * grain * seam * weather
        r, g, b = br * scale, bg * scale, bb * scale
        lum = srgb_lum((r, g, b))
        if lum < 0.22:
            boost = 0.22 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (r, g, b)

    # 3) abandoned_shed_red.png — Heavily weathered, chalky sun-bleached dusty barn red
    #    with broad peeling silver-grey raw timber patches & water-stained grain
    base_red = hex_srgb(0x885C53)      # muted dusty rose-terracotta barn red (desaturated!)
    chalk_red = hex_srgb(0x9A7B72)     # sun-chalked pale powdery rose-clay paint
    silver_raw = hex_srgb(0x8A8983)    # bare weathered driftwood silver-grey timber
    stain_wood = hex_srgb(0x6E645A)    # water-stained dark taupe-grey raw timber

    def red_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 4
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 7, 13.1)
        h2 = _hash2(plank + 23, 17, 19.3)
        h3 = _hash2(plank + 41, 29, 31.7)

        u_warp = (u + (_fbm(u, v, 4, 2, 2, 41.2) - 0.5) * 0.040) % 1.0
        fib_broad = _fbm(u_warp, v, 10, 2, 3, 47.7)
        fib_fine = _fbm(u_warp, v, 24, 4, 2, 53.3)
        peel_macro = _fbm(u_warp, v, 4, 2, 3, 59.1)
        peel_detail = _fbm(u_warp, v, 10, 5, 2, 67.4)
        chalk_n = _fbm(u, v, 5, 4, 2, 73.9)

        # Sun-bleached powdery chalkiness across surviving red paint
        chalk_m = clamp01((chalk_n - 0.36) * 1.45 + 0.18 * h3)
        pr = base_red[0] * (1.0 - chalk_m) + chalk_red[0] * chalk_m
        pg = base_red[1] * (1.0 - chalk_m) + chalk_red[1] * chalk_m
        pb = base_red[2] * (1.0 - chalk_m) + chalk_red[2] * chalk_m

        # Broad flaked/peeled patches revealing raw silver-grey & water-stained timber!
        edge = min(u_loc, 1.0 - u_loc)
        edge_strip = clamp01((0.19 - edge) / 0.19) * 0.52
        peel_field = peel_macro * 0.72 + peel_detail * 0.28 + edge_strip + (h2 - 0.45) * 0.28
        # Crisp painterly flake transition with subtle chalky paint lip right at threshold
        peel_fac = clamp01((peel_field - 0.48) * 3.6)
        chalk_lip = clamp01(1.0 - abs(peel_field - 0.50) * 14.0) * 0.12

        # Water-stain & rain-streak wicking variation on bare wood (seamless periodic in v)
        stain_n = _fbm(u, v, 5, 3, 2, 81.3)
        water_band = 0.5 + 0.5 * math.sin((v + 0.25 * h1) * 2.0 * math.pi)
        stain_m = clamp01((stain_n - 0.42) * 1.35 + 0.28 * water_band) * 0.58
        wr = silver_raw[0] * (1.0 - stain_m) + stain_wood[0] * stain_m
        wg = silver_raw[1] * (1.0 - stain_m) + stain_wood[1] * stain_m
        wb = silver_raw[2] * (1.0 - stain_m) + stain_wood[2] * stain_m

        br = pr * (1.0 - peel_fac) + wr * peel_fac + chalk_lip
        bg = pg * (1.0 - peel_fac) + wg * peel_fac + chalk_lip * 0.92
        bb = pb * (1.0 - peel_fac) + wb * peel_fac + chalk_lip * 0.88

        tone = 0.88 + 0.20 * h1
        grain = 0.88 + 0.17 * fib_broad + 0.05 * (fib_fine - 0.5)
        seam = 0.72 + 0.28 * clamp01(edge / 0.052)
        # Subtle vertical rain-stain darkening along board faces
        rain_streak = 0.91 + 0.11 * (1.0 - water_band * 0.65)

        scale = tone * grain * seam * rain_streak
        r, g, b = br * scale, bg * scale, bb * scale
        lum = srgb_lum((r, g, b))
        if lum < 0.21:
            boost = 0.21 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (r, g, b)

    # 4) abandoned_shed_roof.png — Weathered corrugated galvanized tin w/ matte rust patches
    base_tin = hex_srgb(0x6D7780)
    rust_ochre = hex_srgb(0x9E5E3E)

    def roof_px(u: float, v: float) -> tuple[float, float, float]:
        # 8 crisp corrugated ribs along U; 2 overlapping sheet courses along V
        ribs = 8
        rib_phase = (u * ribs) % 1.0
        # Soft stylized rib shading (sunlit crest vs shaded trough)
        rib_wave = 0.5 + 0.5 * math.cos(rib_phase * 2.0 * math.pi)
        rib_shade = 0.86 + 0.24 * rib_wave

        sheets_u = 2
        sheets_v = 2
        su = int(u * sheets_u) % sheets_u
        sv = int(v * sheets_v) % sheets_v
        v_loc = (v * sheets_v) % 1.0
        u_loc = (u * sheets_u) % 1.0
        h_sheet = _hash2(su, sv, 71.3)

        # Broad painterly rust patches concentrated near sheet laps & weathered hollows
        n_rust = _fbm(u, v, 5, 5, 3, 83.7)
        n_fine = _fbm(u, v, 12, 8, 2, 97.1)
        lap_wear = clamp01((0.18 - v_loc) / 0.18) * 0.35
        rust_m = clamp01((n_rust - 0.50 + lap_wear + (h_sheet - 0.5) * 0.18) * 2.1)
        rust_m = min(0.78, rust_m)

        br = base_tin[0] * (1.0 - rust_m) + rust_ochre[0] * rust_m
        bg = base_tin[1] * (1.0 - rust_m) + rust_ochre[1] * rust_m
        bb = base_tin[2] * (1.0 - rust_m) + rust_ochre[2] * rust_m

        # Horizontal sheet overlap shadow
        lap_shade = 1.0
        if v_loc < 0.045:
            lap_shade = 0.72 + 0.28 * (v_loc / 0.045)
        elif v_loc < 0.09:
            lap_shade = 1.07 - 0.07 * ((v_loc - 0.045) / 0.045)

        u_seam = min(u_loc, 1.0 - u_loc)
        if u_seam < 0.018:
            lap_shade *= 0.78 + 0.22 * (u_seam / 0.018)

        grain = 0.93 + 0.11 * n_fine
        sheet_tone = 0.92 + 0.14 * h_sheet
        scale = rib_shade * lap_shade * grain * sheet_tone
        r, g, b = br * scale, bg * scale, bb * scale

        lum = srgb_lum((r, g, b))
        if lum < 0.20:
            boost = 0.20 / max(lum, 1e-4)
            r, g, b = r * boost, g * boost, b * boost
        return (r, g, b)

    return {
        "stone": _paint_png("abandoned_shed_stone.png", 512, stone_px),
        "wood": _paint_png("abandoned_shed_wood.png", 512, wood_px),
        "red": _paint_png("abandoned_shed_red.png", 512, red_px),
        "roof": _paint_png("abandoned_shed_roof.png", 512, roof_px),
    }


# ---------------------------------------------------------------------------
# Structural lean transform & outward-wound BMesh geometry helpers
# ---------------------------------------------------------------------------


def lean_pt(p: Vector) -> Vector:
    """Apply subtle ~4.2 deg structural rack toward +X above the stone sill,
    plus a gentle downward roof-line sag toward the failing +X corner."""
    if p.z <= LEAN_Z0:
        return p.copy()
    dz = p.z - LEAN_Z0
    # Slight settling sag on the failing +X side
    x_fac = clamp01((p.x + 1.2) / 3.8)
    sag = -0.055 * x_fac * (dz / 3.6)
    return Vector((p.x + dz * LEAN_TAN, p.y, p.z + sag))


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
    return (across / 1.10, along / 1.80)


def _roof_uv(p: Vector, n: Vector) -> tuple[float, float]:
    # Corrugated ribs run downslope (along Y); sheet courses stack along Y
    return (p.x / 1.85, p.y / 2.20)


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
    smooth: bool = False,
) -> None:
    """Create one outward-facing polygon; reverses winding if dot(n, expected) < 0."""
    raw_pts = [Vector(c) for c in corners]
    pts = [xform(p) for p in raw_pts] if xform is not None else raw_pts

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
    col_bot: tuple[float, float, float, float] = (0.88, 0.88, 0.90, 1.0),
    col_top: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0),
    grain_axis: str = "auto",
    skip_faces: tuple[str, ...] = (),
    xform=None,
) -> None:
    """Outward-wound axis-aligned box with optional transform and hidden-face culling."""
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
        add_face(
            bm, uv_layer, col_layer, pts, n, material,
            colors=cols, grain_axis=grain_axis, xform=xform,
        )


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
    xform=None,
) -> None:
    """Outward-wound 4-sided tapered frustum for battered stone foundation & apron."""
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
            colors=[col_bot, col_bot, col_top, col_top],
            grain_axis=grain_axis, xform=xform,
        )
    if cap_top:
        add_face(
            bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), Vector((0, 0, 1)),
            material, colors=[col_top] * 4, grain_axis=grain_axis, xform=xform,
        )
    if cap_bottom:
        add_face(
            bm, uv_layer, col_layer, (b[0], b[3], b[2], b[1]), Vector((0, 0, -1)),
            material, colors=[col_bot] * 4, grain_axis=grain_axis, xform=xform,
        )


def add_oriented_beam(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    w_perp: float,
    w_thick: float,
    plane: str,
    material: int,
    col0: tuple[float, float, float, float],
    col1: tuple[float, float, float, float],
    cap_ends: bool = True,
    xform=None,
    skip_neg_perp: bool = False,
    splinter_p0: bool = False,
    splinter_p1: bool = False,
) -> None:
    """Solid timber beam/rafter/plank oriented between p0 and p1 in 'xz', 'yz', or 'xy' plane.
    Setting `splinter_p0` or `splinter_p1` tapers and angles that end into a jagged snapped break."""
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
    else:  # "xy"
        perp = Vector((-d.y, d.x, 0.0)).normalized() * (w_perp * 0.5)
        thick = Vector((0.0, 0.0, w_thick * 0.5))

    if splinter_p0:
        sp = min(0.18, length * 0.22)
        b = [
            p0 - perp * 0.45 - thick * 0.65 - d * (sp * 0.45),
            p0 + perp * 0.85 - thick * 0.70 + d * (sp * 0.55),
            p0 + perp * 0.85 + thick * 0.50 + d * (sp * 0.30),
            p0 - perp * 0.45 + thick * 0.55 - d * (sp * 0.65),
        ]
    else:
        b = [p0 - perp - thick, p0 + perp - thick, p0 + perp + thick, p0 - perp + thick]

    if splinter_p1:
        sp = min(0.18, length * 0.22)
        t = [
            p1 - perp * 0.50 - thick * 0.65 + d * (sp * 0.55),
            p1 + perp * 0.82 - thick * 0.65 - d * (sp * 0.45),
            p1 + perp * 0.82 + thick * 0.55 - d * (sp * 0.60),
            p1 - perp * 0.50 + thick * 0.50 + d * (sp * 0.35),
        ]
    else:
        t = [p1 - perp - thick, p1 + perp - thick, p1 + perp + thick, p1 - perp + thick]

    centre = (p0 + p1) * 0.5
    p_dir = perp.normalized()
    t_dir = thick.normalized()

    def beam_uv(p: Vector) -> tuple[float, float]:
        rel = p - p0
        along = rel.dot(d)
        across = rel.dot(p_dir) + rel.dot(t_dir)
        return (across / 0.90, along / 1.60)

    for i in range(4):
        if skip_neg_perp and i == 3:
            continue
        j = (i + 1) % 4
        quad = (b[i], b[j], t[j], t[i])
        mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
        out_hint = mid - centre
        out_hint -= d * out_hint.dot(d)
        uvs = [beam_uv(pt) for pt in quad]
        add_face(
            bm, uv_layer, col_layer, quad, out_hint, material,
            colors=[col0, col0, col1, col1], explicit_uvs=uvs, xform=xform,
        )
    if cap_ends:
        add_face(
            bm, uv_layer, col_layer, (b[0], b[3], b[2], b[1]), -d, material,
            colors=[col0] * 4, xform=xform,
        )
        add_face(
            bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), d, material,
            colors=[col1] * 4, xform=xform,
        )


def add_transformed_box(
    bm, uv, col,
    hx: float, hy: float, hz: float,
    mat4: Matrix,
    material: int,
    col_bot, col_top,
    grain_axis: str = "z",
    skip_faces: tuple[str, ...] = (),
) -> None:
    """Add a locally-centered box placed by an arbitrary rigid 4x4 Matrix."""
    def xf(p: Vector) -> Vector:
        return mat4 @ p

    rot = mat4.to_3x3()
    c000 = Vector((-hx, -hy, -hz))
    c100 = Vector((hx, -hy, -hz))
    c110 = Vector((hx, hy, -hz))
    c010 = Vector((-hx, hy, -hz))
    c001 = Vector((-hx, -hy, hz))
    c101 = Vector((hx, -hy, hz))
    c111 = Vector((hx, hy, hz))
    c011 = Vector((-hx, hy, hz))

    all_faces = (
        ("-y", (c000, c100, c101, c001), rot @ Vector((0, -1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+x", (c100, c110, c111, c101), rot @ Vector((1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+y", (c110, c010, c011, c111), rot @ Vector((0, 1, 0)), [col_bot, col_bot, col_top, col_top]),
        ("-x", (c010, c000, c001, c011), rot @ Vector((-1, 0, 0)), [col_bot, col_bot, col_top, col_top]),
        ("+z", (c001, c101, c111, c011), rot @ Vector((0, 0, 1)), [col_top] * 4),
        ("-z", (c000, c010, c110, c100), rot @ Vector((0, 0, -1)), [col_bot] * 4),
    )
    for tag, pts, n, cols in all_faces:
        if tag in skip_faces:
            continue
        add_face(
            bm, uv, col, pts, n, material,
            colors=cols, grain_axis=grain_axis, xform=xf,
        )


def add_chamfered_box(
    bm, uv, col,
    x0: float, x1: float,
    y0: float, y1: float,
    z0: float, z1: float,
    chamfer: float,
    axis: str,
    material: int,
    col_bot, col_top,
    cap_ends: bool = True,
    xform=None,
) -> None:
    """8-sided chamfered structural timber post or header beam along 'z', 'x', or 'y'."""
    if x1 - x0 <= 1e-5 or y1 - y0 <= 1e-5 or z1 - z0 <= 1e-5:
        return
    if axis == "z":
        c = min(chamfer, (x1 - x0) * 0.28, (y1 - y0) * 0.28)
        ring = [
            (x0 + c, y0), (x1 - c, y0),
            (x1, y0 + c), (x1, y1 - c),
            (x1 - c, y1), (x0 + c, y1),
            (x0, y1 - c), (x0, y0 + c),
        ]
        b = [Vector((px, py, z0)) for px, py in ring]
        t = [Vector((px, py, z1)) for px, py in ring]
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        for i in range(8):
            j = (i + 1) % 8
            mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
            out_n = Vector((mid.x - cx, mid.y - cy, 0.0))
            add_face(bm, uv, col, (b[i], b[j], t[j], t[i]), out_n, material, [col_bot, col_bot, col_top, col_top], "z", xform=xform, smooth=True)
        if cap_ends:
            add_face(bm, uv, col, t, (0, 0, 1), material, [col_top] * 8, "x", xform=xform, smooth=True)
            add_face(bm, uv, col, list(reversed(b)), (0, 0, -1), material, [col_bot] * 8, "x", xform=xform, smooth=True)
    elif axis == "x":
        c = min(chamfer, (y1 - y0) * 0.28, (z1 - z0) * 0.28)
        ring = [
            (y0 + c, z0), (y1 - c, z0),
            (y1, z0 + c), (y1, z1 - c),
            (y1 - c, z1), (y0 + c, z1),
            (y0, z1 - c), (y0, z0 + c),
        ]
        b = [Vector((x0, py, pz)) for py, pz in ring]
        t = [Vector((x1, py, pz)) for py, pz in ring]
        cy, cz = 0.5 * (y0 + y1), 0.5 * (z0 + z1)
        for i in range(8):
            j = (i + 1) % 8
            mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
            out_n = Vector((0.0, mid.y - cy, mid.z - cz))
            ci = col_top if mid.z >= cz else col_bot
            add_face(bm, uv, col, (b[i], b[j], t[j], t[i]), out_n, material, [ci] * 4, "x", xform=xform, smooth=True)
        if cap_ends:
            add_face(bm, uv, col, list(reversed(b)), (-1, 0, 0), material, [col_bot] * 8, "y", xform=xform, smooth=True)
            add_face(bm, uv, col, t, (1, 0, 0), material, [col_top] * 8, "y", xform=xform, smooth=True)
    else:  # "y"
        c = min(chamfer, (x1 - x0) * 0.28, (z1 - z0) * 0.28)
        ring = [
            (x0 + c, z0), (x1 - c, z0),
            (x1, z0 + c), (x1, z1 - c),
            (x1 - c, z1), (x0 + c, z1),
            (x0, z1 - c), (x0, z0 + c),
        ]
        b = [Vector((px, y0, pz)) for px, pz in ring]
        t = [Vector((px, y1, pz)) for px, pz in ring]
        cx, cz = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
        for i in range(8):
            j = (i + 1) % 8
            mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
            out_n = Vector((mid.x - cx, 0.0, mid.z - cz))
            ci = col_top if mid.z >= cz else col_bot
            add_face(bm, uv, col, (b[i], b[j], t[j], t[i]), out_n, material, [ci] * 4, "y", xform=xform, smooth=True)
        if cap_ends:
            add_face(bm, uv, col, list(reversed(b)), (0, -1, 0), material, [col_bot] * 8, "x", xform=xform, smooth=True)
            add_face(bm, uv, col, t, (0, 1, 0), material, [col_top] * 8, "x", xform=xform, smooth=True)


def add_cylinder_between(
    bm, uv, col,
    p0: Vector, p1: Vector,
    r0: float, r1: float,
    segs: int,
    material: int,
    col0, col1,
    cap_ends: bool = True,
    xform=None,
) -> None:
    """Smooth-shaded tapered cylinder (hinge knuckles, shovel handle, bolts)."""
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    d = axis / length
    ref = Vector((1.0, 0.0, 0.0)) if abs(d.x) < 0.85 else Vector((0.0, 1.0, 0.0))
    u_ax = d.cross(ref).normalized()
    v_ax = d.cross(u_ax).normalized()

    ring0 = []
    ring1 = []
    for i in range(segs):
        ang = 2.0 * math.pi * i / segs
        ca, sa = math.cos(ang), math.sin(ang)
        rad_dir = u_ax * ca + v_ax * sa
        ring0.append(p0 + rad_dir * r0)
        ring1.append(p1 + rad_dir * r1)

    for i in range(segs):
        j = (i + 1) % segs
        q = (ring0[i], ring0[j], ring1[j], ring1[i])
        mid = (ring0[i] + ring0[j] + ring1[j] + ring1[i]) * 0.25
        rel = mid - p0
        out_n = rel - d * rel.dot(d)
        add_face(bm, uv, col, q, out_n, material, [col0, col0, col1, col1], "z", xform=xform, smooth=True)

    if cap_ends:
        add_face(bm, uv, col, list(reversed(ring0)), -d, material, [col0] * segs, "x", xform=xform, smooth=True)
        add_face(bm, uv, col, ring1, d, material, [col1] * segs, "x", xform=xform, smooth=True)


def add_fieldstone(
    bm, uv, col,
    cx: float, cy: float, cz: float,
    rx: float, ry: float, rz: float,
    yaw_deg: float,
    seed: float = 1.0,
) -> None:
    """Sculpted faceted prairie fieldstone rock seated into the front apron."""
    rot = Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
    # 2-tier 7-sided asymmetric angular rock (smooth-shaded with sharp cleavage angles)
    n_s = 7
    rings_spec = [
        (-rz * 0.95, 0.78, ao_col(0.72, cool=0.10)),
        (-rz * 0.15, 1.02, ao_col(0.84, cool=0.05)),
        (rz * 0.65, 0.72, ao_col(0.95, warm=0.02)),
    ]
    rings = []
    for r_idx, (zz, rad_s, _) in enumerate(rings_spec):
        pts = []
        for i in range(n_s):
            ang = 2.0 * math.pi * i / n_s + r_idx * 0.22
            jit = 0.84 + 0.30 * _hash2(i + r_idx * 11, int(seed * 10), seed)
            z_jit = (0.14 * (_hash2(i + 5, r_idx + 3, seed + 2.1) - 0.5)) * rz
            p = Vector((math.cos(ang) * rx * rad_s * jit, math.sin(ang) * ry * rad_s * jit, zz + z_jit))
            pts.append(Vector((cx, cy, cz)) + (rot @ p))
        rings.append(pts)

    apex_t = Vector((cx, cy, cz)) + (rot @ Vector((rx * 0.08, -ry * 0.06, rz)))
    apex_b = Vector((cx, cy, cz)) + (rot @ Vector((0.0, 0.0, -rz * 1.05)))
    centre = Vector((cx, cy, cz))

    for ri in range(len(rings) - 1):
        c0, c1 = rings_spec[ri][2], rings_spec[ri + 1][2]
        for i in range(n_s):
            j = (i + 1) % n_s
            q = (rings[ri][i], rings[ri][j], rings[ri + 1][j], rings[ri + 1][i])
            mid = sum(q, Vector((0, 0, 0))) * 0.25
            add_face(bm, uv, col, q, mid - centre, MAT_STONE, [c0, c0, c1, c1], smooth=True)

    c_top = ao_col(0.98, warm=0.02)
    c_mid = rings_spec[-1][2]
    c_bot = rings_spec[0][2]
    for i in range(n_s):
        j = (i + 1) % n_s
        tri_t = (rings[-1][i], rings[-1][j], apex_t)
        add_face(bm, uv, col, tri_t, (rings[-1][i] + rings[-1][j] + apex_t) / 3.0 - centre, MAT_STONE, [c_mid, c_mid, c_top], smooth=True)
        tri_b = (rings[0][j], rings[0][i], apex_b)
        add_face(bm, uv, col, tri_b, (rings[0][i] + rings[0][j] + apex_b) / 3.0 - centre, MAT_STONE, [c_bot, c_bot, c_bot], smooth=True)


def add_strap_hinge(
    bm, uv, col,
    x_jamb: float, y_front: float, z_c: float,
    strap_len: float,
    droop_deg: float,
    swing_out_deg: float,
) -> None:
    """Bold 3D rusted iron strap hinge bolted to the doorway jamb, with knuckle
    barrel, bolt heads, and bent/dangling leaf strap where the door tore away."""
    c_b, c_t = COL_IRON_B, COL_IRON_T
    # Rectangular mounting plate bolted to front face of left jamb
    add_box(bm, uv, col, x_jamb - 0.125, x_jamb + 0.01, y_front - 0.022, y_front + 0.004, z_c - 0.055, z_c + 0.055, MAT_ROOF, c_b, c_t, "z", xform=lean_pt)
    # 2 proud square-head mounting bolts
    for bz in (z_c - 0.032, z_c + 0.032):
        add_box(bm, uv, col, x_jamb - 0.095, x_jamb - 0.062, y_front - 0.038, y_front - 0.018, bz - 0.014, bz + 0.014, MAT_ROOF, c_b, c_t, "x", xform=lean_pt)
    # Smooth 10-sided hinge knuckle barrel
    add_cylinder_between(
        bm, uv, col,
        Vector((x_jamb + 0.008, y_front - 0.018, z_c - 0.058)),
        Vector((x_jamb + 0.008, y_front - 0.018, z_c + 0.058)),
        0.020, 0.020, 10, MAT_ROOF, c_b, c_t, xform=lean_pt,
    )
    # Tapered iron strap leaf hinged from the knuckle (bent/dangling!)
    piv = lean_pt(Vector((x_jamb + 0.012, y_front - 0.020, z_c)))
    m_leaf = (
        Matrix.Translation(piv)
        @ Matrix.Rotation(math.radians(swing_out_deg), 4, "Z")
        @ Matrix.Rotation(math.radians(droop_deg), 4, "Y")
    )
    # Build tapered 3D iron strap (thicker near knuckle, narrowing to rounded/pointed tip)
    m_s1 = m_leaf @ Matrix.Translation((strap_len * 0.32, 0.0, 0.0))
    add_transformed_box(bm, uv, col, strap_len * 0.34, 0.010, 0.036, m_s1, MAT_ROOF, c_b, c_t, "x")
    m_s2 = m_leaf @ Matrix.Translation((strap_len * 0.78, 0.0, 0.0))
    add_transformed_box(bm, uv, col, strap_len * 0.24, 0.009, 0.024, m_s2, MAT_ROOF, c_b, c_t, "x")
    # 2 rusted carriage-bolt rivets still protruding from the torn strap leaf
    for frac in (0.38, 0.76):
        m_r = m_leaf @ Matrix.Translation((strap_len * frac, -0.014, 0.0))
        add_transformed_box(bm, uv, col, 0.013, 0.010, 0.013, m_r, MAT_ROOF, c_b, c_t, "x")


def add_padlock_hasp(
    bm, uv, col,
    x_jamb: float, y_front: float, z_c: float,
) -> None:
    """Rusted iron padlock hasp, staple loop, and mounting plate on right jamb."""
    c_b, c_t = COL_IRON_B, COL_IRON_T
    # Mounting plate + 2 bolts on right doorway jamb
    add_box(bm, uv, col, x_jamb - 0.01, x_jamb + 0.11, y_front - 0.022, y_front + 0.004, z_c - 0.055, z_c + 0.055, MAT_ROOF, c_b, c_t, "z", xform=lean_pt)
    for bz in (z_c - 0.032, z_c + 0.032):
        add_box(bm, uv, col, x_jamb + 0.042, x_jamb + 0.072, y_front - 0.038, y_front - 0.018, bz - 0.013, bz + 0.013, MAT_ROOF, c_b, c_t, "x", xform=lean_pt)
    # Projecting staple loop (top bar, bottom bar, front post)
    add_box(bm, uv, col, x_jamb + 0.012, x_jamb + 0.034, y_front - 0.070, y_front - 0.018, z_c + 0.014, z_c + 0.028, MAT_ROOF, c_b, c_t, "y", xform=lean_pt)
    add_box(bm, uv, col, x_jamb + 0.012, x_jamb + 0.034, y_front - 0.070, y_front - 0.018, z_c - 0.028, z_c - 0.014, MAT_ROOF, c_b, c_t, "y", xform=lean_pt)
    add_box(bm, uv, col, x_jamb + 0.012, x_jamb + 0.034, y_front - 0.074, y_front - 0.056, z_c - 0.028, z_c + 0.028, MAT_ROOF, c_b, c_t, "z", xform=lean_pt)
    # Hinged slotted hasp tongue dangling slightly askew from the jamb
    piv = lean_pt(Vector((x_jamb + 0.085, y_front - 0.024, z_c)))
    m_hasp = (
        Matrix.Translation(piv)
        @ Matrix.Rotation(math.radians(-18.0), 4, "Z")
        @ Matrix.Rotation(math.radians(52.0), 4, "Y")
    )
    add_transformed_box(bm, uv, col, 0.095, 0.009, 0.026, m_hasp @ Matrix.Translation((-0.09, 0.0, 0.0)), MAT_ROOF, c_b, c_t, "x")


def add_leaning_shovel(
    bm, uv, col,
    p_bot: Vector, p_top: Vector,
) -> None:
    """Weathered prairie spade shovel leaning inside the open doorway jamb."""
    axis = (p_top - p_bot).normalized()
    # Smooth 10-sided wooden handle shaft (slightly splintered top!)
    p_blade_end = p_bot + axis * 0.34
    p_socket_end = p_bot + axis * 0.48
    c_handle_b = ao_col(0.76, cool=0.08)
    c_handle_t = ao_col(0.94, warm=0.03)
    add_cylinder_between(bm, uv, col, p_socket_end - axis * 0.04, p_top, 0.023, 0.020, 10, MAT_WOOD, c_handle_b, c_handle_t, xform=lean_pt)
    # Broken D-grip / crossbar stub near top of handle
    p_grip = p_top - axis * 0.04
    add_oriented_beam(
        bm, uv, col,
        p_grip - Vector((0.065, 0.02, 0.01)),
        p_grip + Vector((0.055, -0.02, -0.01)),
        w_perp=0.032, w_thick=0.028, plane="xz",
        material=MAT_WOOD, col0=c_handle_b, col1=c_handle_t, cap_ends=True, xform=lean_pt, splinter_p1=True,
    )
    # Rusted iron hosel/socket collar
    add_cylinder_between(bm, uv, col, p_blade_end, p_socket_end, 0.030, 0.025, 10, MAT_ROOF, COL_IRON_B, COL_IRON_T, xform=lean_pt)
    # Sculpted rusted iron spade blade (wide upper shoulder tapering to pointed shovel tip!)
    side = Vector((-axis.y, axis.x, 0.0)).normalized()
    fwd = axis.cross(side).normalized()
    bt = 0.012
    # 5-point spade profile: left shoulder, right shoulder, mid-right, tip, mid-left
    p_sh = p_blade_end + axis * 0.02
    p_mid = p_bot + axis * 0.14
    p_tip = p_bot
    prof = [
        p_sh - side * 0.125,
        p_sh + side * 0.125,
        p_mid + side * 0.110 - fwd * 0.018,
        p_tip - fwd * 0.026,
        p_mid - side * 0.110 - fwd * 0.018,
    ]
    f_pts = [p + fwd * (bt * 0.5) for p in prof]
    b_pts = [p - fwd * (bt * 0.5) for p in prof]
    add_face(bm, uv, col, f_pts, fwd, MAT_ROOF, [COL_IRON_T] * 5, "z", xform=lean_pt)
    add_face(bm, uv, col, list(reversed(b_pts)), -fwd, MAT_ROOF, [COL_IRON_B] * 5, "z", xform=lean_pt)
    for i in range(5):
        j = (i + 1) % 5
        q = (b_pts[i], b_pts[j], f_pts[j], f_pts[i])
        out_n = (prof[i] + prof[j]) * 0.5 - p_mid
        add_face(bm, uv, col, q, out_n, MAT_ROOF, [COL_IRON_B, COL_IRON_B, COL_IRON_T, COL_IRON_T], "z", xform=lean_pt)


def add_curled_tin_lip(
    bm, uv, col,
    p0: Vector, p1: Vector,
    out_dir: Vector,
    curl_w: float,
    curl_up_z: float,
    c0, c1,
) -> None:
    """2-segment bent/curled sheet-metal rim lip along a torn roof break edge."""
    od = out_dir.normalized()
    # Segment 1 bends gently outward/up; Segment 2 curls more sharply at the torn lip
    mid_off = od * (curl_w * 0.52) + Vector((0.0, 0.0, curl_up_z * 0.35))
    tip_off = od * curl_w + Vector((0.0, 0.0, curl_up_z))
    thick = Vector((0.0, 0.0, -0.022))

    q0, q1 = p0, p1
    m0, m1 = p0 + mid_off, p1 + mid_off
    t0, t1 = p0 + tip_off, p1 + tip_off

    for a0, a1, b1, b0 in ((q0, q1, m1, m0), (m0, m1, t1, t0)):
        # Top tin face & underside face + thin edge cap
        n_top = _face_normal([a0, a1, b1])
        if n_top.z < 0.0:
            n_top = -n_top
        add_face(bm, uv, col, (a0, a1, b1, b0), n_top, MAT_ROOF, [c0, c0, c1, c1], xform=lean_pt, smooth=True)
        add_face(
            bm, uv, col,
            (a0 + thick, b0 + thick, b1 + thick, a1 + thick),
            -n_top, MAT_ROOF, [COL_SHADOW_MID] * 4, xform=lean_pt, smooth=True,
        )
    # Outer curled tip edge closure
    add_face(bm, uv, col, (t0 + thick, t1 + thick, t1, t0), od, MAT_ROOF, [c1] * 4, xform=lean_pt)


# ---------------------------------------------------------------------------
# Shed Roof & Wall Sub-Assemblies
# ---------------------------------------------------------------------------


def add_shed_roof_bay(
    bm, uv, col,
    x0: float, x1: float,
    y0: float, y1: float,
    z_top_fn,
    slab_dz: float,
    c_top_lo, c_top_hi,
    c_under, c_trim_b, c_trim_t,
    add_ribs: bool = True,
    cap_edges: tuple[str, ...] = ("-x", "+x", "-y", "+y"),
) -> None:
    """Build one rectangular section of the single-pitch shed roof (with real
    slab thickness, timber underside decking, optional raised seam ribs, and
    selective edge caps so torn/caved-in edges remain cleanly solid)."""
    zt00 = z_top_fn(y0)
    zt10 = z_top_fn(y0)
    zt11 = z_top_fn(y1)
    zt01 = z_top_fn(y1)

    zb00 = zt00 - slab_dz
    zb10 = zt10 - slab_dz
    zb11 = zt11 - slab_dz
    zb01 = zt01 - slab_dz

    slope_y = (zt00 - zt01) / max(y1 - y0, 1e-4)  # positive because front (-Y) is higher

    t00 = Vector((x0, y0, zt00))
    t10 = Vector((x1, y0, zt10))
    t11 = Vector((x1, y1, zt11))
    t01 = Vector((x0, y1, zt01))

    b00 = Vector((x0, y0, zb00))
    b10 = Vector((x1, y0, zb10))
    b11 = Vector((x1, y1, zb11))
    b01 = Vector((x0, y1, zb01))

    n_up = Vector((0.0, slope_y, 1.0)).normalized()
    n_dn = -n_up

    # Outer weathered tin top face
    add_face(
        bm, uv, col, (t00, t10, t11, t01), n_up, MAT_ROOF,
        colors=[c_top_hi, c_top_hi, c_top_lo, c_top_lo], xform=lean_pt,
    )
    # Timber decking underside soffit (prevents culled sky voids looking up!)
    add_face(
        bm, uv, col, (b00, b01, b11, b10), n_dn, MAT_WOOD,
        colors=[c_under] * 4, grain_axis="x", xform=lean_pt,
    )

    # Edge thickness closure faces
    if "-y" in cap_edges:
        add_face(
            bm, uv, col, (b00, b10, t10, t00), (0.0, -1.0, 0.0), MAT_WOOD,
            colors=[c_trim_b, c_trim_b, c_trim_t, c_trim_t], grain_axis="x", xform=lean_pt,
        )
    if "+y" in cap_edges:
        add_face(
            bm, uv, col, (b11, b01, t01, t11), (0.0, 1.0, 0.0), MAT_WOOD,
            colors=[c_trim_b, c_trim_b, c_trim_t, c_trim_t], grain_axis="x", xform=lean_pt,
        )
    if "-x" in cap_edges:
        add_face(
            bm, uv, col, (b01, b00, t00, t01), (-1.0, 0.0, 0.0), MAT_WOOD,
            colors=[c_trim_b, c_trim_b, c_trim_t, c_trim_t], grain_axis="y", xform=lean_pt,
        )
    if "+x" in cap_edges:
        add_face(
            bm, uv, col, (b10, b11, t11, t10), (1.0, 0.0, 0.0), MAT_WOOD,
            colors=[c_trim_b, c_trim_b, c_trim_t, c_trim_t], grain_axis="y", xform=lean_pt,
        )

    # Crisp raised 3D corrugated/standing-seam roof ridges running downslope (~0.44 m pitch)
    if add_ribs:
        span_x = x1 - x0
        n_ribs = max(2, int(round(span_x / 0.44)))
        for ri in range(1, n_ribs):
            rx = x0 + span_x * (ri / n_ribs)
            add_oriented_beam(
                bm, uv, col,
                Vector((rx, y0 + 0.02, z_top_fn(y0 + 0.02) + 0.020)),
                Vector((rx, y1 - 0.02, z_top_fn(y1 - 0.02) + 0.020)),
                w_perp=0.044, w_thick=0.048, plane="yz",
                material=MAT_ROOF, col0=c_top_hi, col1=c_top_lo,
                cap_ends=True, xform=lean_pt, skip_neg_perp=True,
            )
        # Raised horizontal sheet-metal lap ridge across mid-slope (Y = 0.05)
        y_lap = 0.05
        if y0 + 0.25 < y_lap < y1 - 0.25:
            z_lap = z_top_fn(y_lap) + 0.014
            add_oriented_beam(
                bm, uv, col,
                Vector((x0 + 0.02, y_lap, z_lap)),
                Vector((x1 - 0.02, y_lap, z_lap)),
                w_perp=0.026, w_thick=0.065, plane="xz",
                material=MAT_ROOF, col0=c_top_hi, col1=c_top_lo,
                cap_ends=True, xform=lean_pt, skip_neg_perp=True,
            )


def _eval_z_pair(spec, u0: float, u1: float) -> tuple[float, float]:
    if callable(spec):
        return (float(spec(u0)), float(spec(u1)))
    if isinstance(spec, (tuple, list)):
        return (float(spec[0]), float(spec[1]))
    val = float(spec)
    return (val, val)


def add_plank_run_y(
    bm, uv, col,
    y_outer: float,
    sign_y: float,
    plank_specs: list[tuple],
    thick: float = 0.042,
) -> None:
    """Mount vertical exterior siding planks on a ±Y wall with optional
    diagonal snapped breaks and slight outward bow on broken ends.

    Each tuple: (x0, x1, z0_spec, z1_spec, material, tone_shift[, bow_bot, bow_top]).
    """
    n_out = Vector((0.0, sign_y, 0.0))

    for spec in plank_specs:
        x0, x1, z0_spec, z1_spec, mat, shift = spec[:6]
        bow_b = spec[6] if len(spec) > 6 else 0.0
        bow_t = spec[7] if len(spec) > 7 else 0.0
        if x1 - x0 < 0.02:
            continue
        zb0, zb1 = _eval_z_pair(z0_spec, x0, x1)
        zt0, zt1 = _eval_z_pair(z1_spec, x0, x1)
        if min(zt0 - zb0, zt1 - zb1) < 0.05:
            continue

        # Water-stained darkening along lower sill boards (strictly >= 0.58 sRGB)
        low_stain = -0.07 if min(zb0, zb1) < 0.45 else 0.0
        cb = ao_col(0.84 + shift + low_stain, cool=0.09)
        ct = ao_col(0.96 + shift * 0.55, cool=0.01)

        yo_b = y_outer + sign_y * bow_b
        yi_b = yo_b - sign_y * thick
        yo_t = y_outer + sign_y * bow_t
        yi_t = yo_t - sign_y * thick

        po00, po10 = Vector((x0, yo_b, zb0)), Vector((x1, yo_b, zb1))
        po11, po01 = Vector((x1, yo_t, zt1)), Vector((x0, yo_t, zt0))
        pi00, pi10 = Vector((x0, yi_b, zb0)), Vector((x1, yi_b, zb1))
        pi11, pi01 = Vector((x1, yi_t, zt1)), Vector((x0, yi_t, zt0))

        # Outer face (always outward)
        add_face(bm, uv, col, (po00, po10, po11, po01), n_out, mat, [cb, cb, ct, ct], "z", xform=lean_pt)
        # Bowed planks show their inner back edge if pried away from the wall
        if abs(bow_b) > 0.005 or abs(bow_t) > 0.005:
            add_face(bm, uv, col, (pi10, pi00, pi01, pi11), -n_out, mat, [COL_SHADOW_MID] * 4, "z", xform=lean_pt)
        # Left (-X) & right (+X) plank thickness edges
        add_face(bm, uv, col, (pi00, po00, po01, pi01), (-1.0, 0.0, 0.0), mat, [cb, cb, ct, ct], "z", xform=lean_pt)
        add_face(bm, uv, col, (po10, pi10, pi11, po11), (1.0, 0.0, 0.0), mat, [cb, cb, ct, ct], "z", xform=lean_pt)
        # Top (possibly diagonal splintered) & bottom edges
        add_face(bm, uv, col, (pi01, po01, po11, pi11), (0.0, 0.0, 1.0), mat, [ct] * 4, "x", xform=lean_pt)
        add_face(bm, uv, col, (po00, pi00, pi10, po10), (0.0, 0.0, -1.0), mat, [cb] * 4, "x", xform=lean_pt)


def add_plank_run_x(
    bm, uv, col,
    x_outer: float,
    sign_x: float,
    plank_specs: list[tuple],
    thick: float = 0.042,
) -> None:
    """Mount vertical exterior siding planks on a ±X sloped-top side wall with
    optional diagonal snapped breaks and outward bow.

    Each tuple: (y0, y1, z0_spec, z1_spec, material, tone_shift[, bow_bot, bow_top]).
    """
    n_out = Vector((sign_x, 0.0, 0.0))

    for spec in plank_specs:
        y0, y1, z0_spec, z1_spec, mat, shift = spec[:6]
        bow_b = spec[6] if len(spec) > 6 else 0.0
        bow_t = spec[7] if len(spec) > 7 else 0.0
        if y1 - y0 < 0.02:
            continue
        zb0, zb1 = _eval_z_pair(z0_spec, y0, y1)
        zt0, zt1 = _eval_z_pair(z1_spec, y0, y1)
        if min(zt0 - zb0, zt1 - zb1) < 0.05:
            continue

        low_stain = -0.07 if min(zb0, zb1) < 0.45 else 0.0
        cb = ao_col(0.84 + shift + low_stain, cool=0.09)
        ct = ao_col(0.96 + shift * 0.55, cool=0.01)

        xo_b = x_outer + sign_x * bow_b
        xi_b = xo_b - sign_x * thick
        xo_t = x_outer + sign_x * bow_t
        xi_t = xo_t - sign_x * thick

        po00, po10 = Vector((xo_b, y0, zb0)), Vector((xo_b, y1, zb1))
        po11, po01 = Vector((xo_t, y1, zt1)), Vector((xo_t, y0, zt0))
        pi00, pi10 = Vector((xi_b, y0, zb0)), Vector((xi_b, y1, zb1))
        pi11, pi01 = Vector((xi_t, y1, zt1)), Vector((xi_t, y0, zt0))

        add_face(bm, uv, col, (po00, po10, po11, po01), n_out, mat, [cb, cb, ct, ct], "z", xform=lean_pt)
        if abs(bow_b) > 0.005 or abs(bow_t) > 0.005:
            add_face(bm, uv, col, (pi10, pi00, pi01, pi11), -n_out, mat, [COL_SHADOW_MID] * 4, "z", xform=lean_pt)
        add_face(bm, uv, col, (pi00, po00, po01, pi01), (0.0, -1.0, 0.0), mat, [cb, cb, ct, ct], "z", xform=lean_pt)
        add_face(bm, uv, col, (po10, pi10, pi11, po11), (0.0, 1.0, 0.0), mat, [cb, cb, ct, ct], "z", xform=lean_pt)
        add_face(bm, uv, col, (pi01, po01, po11, pi11), (0.0, 0.25, 1.0), mat, [ct] * 4, "y", xform=lean_pt)
        add_face(bm, uv, col, (po00, pi00, pi10, po10), (0.0, 0.0, -1.0), mat, [cb] * 4, "y", xform=lean_pt)


def add_wooden_crate(
    bm, uv, col,
    cx: float, cy: float, z_base: float,
    w: float, d: float, h: float,
    yaw_deg: float,
    tilt_deg: float = 0.0,
) -> None:
    """Crooked weathered slatted prairie wooden crate resting firmly on the apron."""
    mat_t = (
        Matrix.Translation((cx, cy, z_base + h * 0.5))
        @ Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
        @ Matrix.Rotation(math.radians(tilt_deg), 4, "X")
    )
    c_in_b = ao_col(0.68, cool=0.14)
    c_in_t = ao_col(0.76, cool=0.10)
    c_slat_b = ao_col(0.84, cool=0.05)
    c_slat_t = ao_col(0.96, cool=0.0)

    # Solid inner crate core so gaps between slats show shadowed interior (no sky!)
    # Seated 3 cm into the solid -1.20 m stone apron beneath so it never floats!
    add_transformed_box(bm, uv, col, w * 0.45, d * 0.45, h * 0.46, mat_t, MAT_WOOD, c_in_b, c_in_t, "x")

    # 4 sturdy vertical corner posts + top/bottom corner framing gusset blocks
    pw = 0.050
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            m_post = mat_t @ Matrix.Translation((sx * (w * 0.5 - pw), sy * (d * 0.5 - pw), 0.0))
            add_transformed_box(bm, uv, col, pw, pw, h * 0.5, m_post, MAT_WOOD, c_slat_b, c_slat_t, "z")
            # Corner reinforcement cleat blocks (top & bottom framing)
            for sz_g in (-h * 0.36, h * 0.36):
                m_gus = mat_t @ Matrix.Translation((sx * (w * 0.5 - pw * 1.65), sy * (d * 0.5 - pw * 1.65), sz_g))
                add_transformed_box(bm, uv, col, 0.036, 0.036, 0.045, m_gus, MAT_WOOD, c_in_b, c_slat_b, "z")

    # Horizontal outer slats on ±Y and ±X faces (3 slats per side) + 3D iron corner nail heads
    sh = h * 0.12
    for sz in (-h * 0.34, 0.0, h * 0.34):
        for sy in (-1.0, 1.0):
            m_s = mat_t @ Matrix.Translation((0.0, sy * (d * 0.5 - 0.015), sz))
            add_transformed_box(bm, uv, col, w * 0.5, 0.022, sh, m_s, MAT_WOOD, c_slat_b, c_slat_t, "x")
        for sx in (-1.0, 1.0):
            m_s = mat_t @ Matrix.Translation((sx * (w * 0.5 - 0.015), 0.0, sz))
            add_transformed_box(bm, uv, col, 0.022, d * 0.5, sh, m_s, MAT_WOOD, c_slat_b, c_slat_t, "y")

    # Diagonal stiffening brace slat across front (-Y) and right (+X) crate faces
    m_diag_f = (
        mat_t
        @ Matrix.Translation((0.0, -(d * 0.5 + 0.008), 0.0))
        @ Matrix.Rotation(math.radians(-32.0), 4, "Y")
    )
    add_transformed_box(bm, uv, col, w * 0.44, 0.014, 0.038, m_diag_f, MAT_WOOD, c_slat_b, c_slat_t, "x")
    m_diag_r = (
        mat_t
        @ Matrix.Translation((w * 0.5 + 0.008, 0.0, 0.0))
        @ Matrix.Rotation(math.radians(36.0), 4, "X")
    )
    add_transformed_box(bm, uv, col, 0.014, d * 0.44, 0.038, m_diag_r, MAT_WOOD, c_slat_b, c_slat_t, "y")

    # Top lid planks (one slightly askew!)
    m_lid1 = mat_t @ Matrix.Translation((0.0, -d * 0.22, h * 0.5 + 0.018))
    add_transformed_box(bm, uv, col, w * 0.51, d * 0.21, 0.022, m_lid1, MAT_WOOD, c_slat_b, c_slat_t, "x")
    m_lid2 = (
        mat_t
        @ Matrix.Translation((0.05, d * 0.20, h * 0.5 + 0.022))
        @ Matrix.Rotation(math.radians(9.0), 4, "Z")
    )
    add_transformed_box(bm, uv, col, w * 0.51, d * 0.21, 0.022, m_lid2, MAT_WOOD, c_slat_b, c_slat_t, "x")


def add_wooden_barrel(
    bm, uv, col,
    cx: float, cy: float, z_base: float,
    radius: float = 0.29,
    height: float = 0.84,
    lean_x_deg: float = 6.5,
    lean_y_deg: float = -3.5,
    segs: int = 16,
) -> None:
    """Smooth-shaded 16-stave weathered rain barrel with sculpted stave bevel
    relief, real recessed top chime rim, and 3 thick 3D riveted iron hoops."""
    mat_t = (
        Matrix.Translation((cx, cy, z_base))
        @ Matrix.Rotation(math.radians(lean_x_deg), 4, "Y")
        @ Matrix.Rotation(math.radians(lean_y_deg), 4, "X")
    )
    rot = mat_t.to_3x3()

    def xf(p: Vector) -> Vector:
        return mat_t @ p

    # 5 vertical profile rings for a graceful bulged prairie barrel silhouette
    rings = [
        (-0.03, radius * 0.85, ao_col(0.75, cool=0.10)),
        (height * 0.22, radius * 0.96, ao_col(0.84, cool=0.06)),
        (height * 0.50, radius * 1.01, ao_col(0.91, cool=0.03)),
        (height * 0.78, radius * 0.96, ao_col(0.95, cool=0.01)),
        (height, radius * 0.86, ao_col(0.98, warm=0.02)),
    ]

    # Subtle stave-by-stave radial micro-relief & warmth variation (stays smoothly welded!)
    ring_pts = []
    for rz, rr, _ in rings:
        pts = []
        for i in range(segs):
            ang = 2.0 * math.pi * i / segs
            stave_var = 1.0 + 0.014 * (1.0 if i % 2 == 0 else -1.0)
            pts.append(Vector((rr * stave_var * math.cos(ang), rr * stave_var * math.sin(ang), rz)))
        ring_pts.append(pts)

    # Smooth-shaded barrel stave walls
    for ri in range(len(rings) - 1):
        c0 = rings[ri][2]
        c1 = rings[ri + 1][2]
        z0 = rings[ri][0]
        z1 = rings[ri + 1][0]
        for i in range(segs):
            j = (i + 1) % segs
            p00, p10 = ring_pts[ri][i], ring_pts[ri][j]
            p11, p01 = ring_pts[ri + 1][j], ring_pts[ri + 1][i]
            mid = (p00 + p10 + p11 + p01) * 0.25
            out_n = rot @ Vector((mid.x, mid.y, 0.0)).normalized()
            u0 = i / segs * 2.5
            u1 = (i + 1) / segs * 2.5
            add_face(
                bm, uv, col, (p00, p10, p11, p01), out_n, MAT_WOOD,
                colors=[c0, c0, c1, c1],
                explicit_uvs=[(u0, z0 / 1.1), (u1, z0 / 1.1), (u1, z1 / 1.1), (u0, z1 / 1.1)],
                xform=xf, smooth=True,
            )

    # Sculpted hollow upper chime rim (top stave lip + inner chime wall down to recessed lid!)
    r_outer_top = radius * 0.86
    r_inner_top = radius * 0.77
    lid_z = height - 0.065
    inner_top_pts = []
    inner_lid_pts = []
    for i in range(segs):
        ang = 2.0 * math.pi * i / segs
        ca, sa = math.cos(ang), math.sin(ang)
        inner_top_pts.append(Vector((r_inner_top * ca, r_inner_top * sa, height)))
        inner_lid_pts.append(Vector((r_inner_top * ca, r_inner_top * sa, lid_z)))

    c_rim_t = ao_col(0.98, warm=0.02)
    c_chime = ao_col(0.76, cool=0.08)
    for i in range(segs):
        j = (i + 1) % segs
        # Top stave thickness rim
        add_face(
            bm, uv, col,
            (ring_pts[-1][i], ring_pts[-1][j], inner_top_pts[j], inner_top_pts[i]),
            rot @ Vector((0, 0, 1)), MAT_WOOD, [c_rim_t] * 4, "x", xform=xf, smooth=True,
        )
        # Inner chime wall facing inward toward barrel centre
        mid_in = (inner_top_pts[i] + inner_top_pts[j]) * 0.5
        in_n = rot @ Vector((-mid_in.x, -mid_in.y, 0.0)).normalized()
        add_face(
            bm, uv, col,
            (inner_top_pts[j], inner_top_pts[i], inner_lid_pts[i], inner_lid_pts[j]),
            in_n, MAT_WOOD, [c_rim_t, c_rim_t, c_chime, c_chime], "z", xform=xf, smooth=True,
        )

    # Recessed wooden lid + bottom cap
    add_face(
        bm, uv, col, inner_lid_pts, rot @ Vector((0, 0, 1)), MAT_WOOD,
        colors=[ao_col(0.84, cool=0.06)] * segs, grain_axis="x", xform=xf, smooth=True,
    )
    bot_pts = list(reversed(ring_pts[0]))
    add_face(
        bm, uv, col, bot_pts, rot @ Vector((0, 0, -1)), MAT_WOOD,
        colors=[ao_col(0.72, cool=0.10)] * segs, grain_axis="x", xform=xf, smooth=True,
    )

    # 3 thick 3D raised rusted-iron barrel hoops (outer, top & bottom bevel faces + riveted clasp!)
    for hi, (hz, hr_in) in enumerate((
        (height * 0.14, radius * 0.925),
        (height * 0.50, radius * 1.005),
        (height * 0.86, radius * 0.928),
    )):
        hr_out = hr_in + 0.018
        bh = 0.028
        for i in range(segs):
            j = (i + 1) % segs
            a0 = 2.0 * math.pi * i / segs
            a1 = 2.0 * math.pi * j / segs
            c0a, s0a = math.cos(a0), math.sin(a0)
            c1a, s1a = math.cos(a1), math.sin(a1)
            ob0 = Vector((hr_out * c0a, hr_out * s0a, hz - bh))
            ob1 = Vector((hr_out * c1a, hr_out * s1a, hz - bh))
            ot1 = Vector((hr_out * c1a, hr_out * s1a, hz + bh))
            ot0 = Vector((hr_out * c0a, hr_out * s0a, hz + bh))
            ib0 = Vector((hr_in * c0a, hr_in * s0a, hz - bh))
            ib1 = Vector((hr_in * c1a, hr_in * s1a, hz - bh))
            it1 = Vector((hr_in * c1a, hr_in * s1a, hz + bh))
            it0 = Vector((hr_in * c0a, hr_in * s0a, hz + bh))
            mid = (ob0 + ob1 + ot1 + ot0) * 0.25
            out_n = rot @ Vector((mid.x, mid.y, 0.0)).normalized()
            add_face(bm, uv, col, (ob0, ob1, ot1, ot0), out_n, MAT_ROOF, [COL_IRON_B, COL_IRON_B, COL_IRON_T, COL_IRON_T], xform=xf, smooth=True)
            add_face(bm, uv, col, (ot0, ot1, it1, it0), rot @ Vector((0, 0, 1)), MAT_ROOF, [COL_IRON_T] * 4, xform=xf, smooth=True)
            add_face(bm, uv, col, (ib0, ib1, ob1, ob0), rot @ Vector((0, 0, -1)), MAT_ROOF, [COL_IRON_B] * 4, xform=xf, smooth=True)
        # Riveted iron hoop overlap clasp facing front-left
        ang_c = math.radians(-110.0 + hi * 16.0)
        m_clasp = (
            mat_t
            @ Matrix.Translation(((hr_out + 0.006) * math.cos(ang_c), (hr_out + 0.006) * math.sin(ang_c), hz))
            @ Matrix.Rotation(ang_c, 4, "Z")
        )
        add_transformed_box(bm, uv, col, 0.010, 0.034, bh * 1.08, m_clasp, MAT_ROOF, COL_IRON_B, COL_IRON_T, "z")


# ---------------------------------------------------------------------------
# Main Builder: pp_abandoned_shed
# ---------------------------------------------------------------------------


def build_abandoned_shed(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    """Build Stage 1 Draft of `pp_abandoned_shed` (~5.0 x 4.0 m core, single-pitch
    roof Z ~ 2.4..3.9 m, buried stone footing to Z = -1.20 m)."""
    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for m in ("Stone", "Wood", "Red", "Roof"):
        obj.data.materials.append(mats[m])

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Core shed dimensions (~5.0 m wide x 4.0 m deep)
    hx, hy = 2.48, 1.98
    x0, x1 = -hx, hx
    y0, y1 = -hy, hy

    # Interior wall clearance (real 0.16 m wall cavity for studs & thick jambs)
    wall_t = 0.16
    ix0, ix1 = x0 + wall_t, x1 - wall_t
    iy0, iy1 = y0 + wall_t, y1 - wall_t

    z_plinth_top = 0.22
    z_floor = 0.24

    # Single-pitch shed roof rising from Back (+Y, Z ~ 2.44 m) to Front (-Y, Z ~ 3.88 m)
    ex0, ex1 = -2.90, 2.90
    ey0, ey1 = -2.48, 2.40
    roof_dz = 0.14
    z_roof_front_top = 3.88
    z_roof_back_top = 2.44

    def roof_top_z(y: float) -> float:
        t = (y - ey0) / (ey1 - ey0)
        return z_roof_front_top + t * (z_roof_back_top - z_roof_front_top)

    def roof_bot_z(y: float) -> float:
        return roof_top_z(y) - roof_dz

    # Wall top heights tucked cleanly under the roof decking
    z_wall_front = roof_bot_z(y0) + 0.03  # ~3.62 m
    z_wall_back = roof_bot_z(y1) + 0.03   # ~2.45 m

    def wall_top_z(y: float) -> float:
        return roof_bot_z(y) + 0.03

    # Doorless open front doorway bay (wide open on -Y wall, slightly left of centre)
    door_x0, door_x1 = -1.16, 0.36   # 1.52 m wide clear opening
    door_z1 = 2.30

    # Small broken shutterless window opening on left (-X) wall
    win_y0, win_y1 = -0.58, 0.44
    win_z0, win_z1 = 1.48, 2.28

    # Palette vertex tints (all strictly >= 0.56 sRGB)
    c_st_root = ao_col(0.68, cool=0.14)
    c_st_gnd = ao_col(0.86, cool=0.06)
    c_st_top = ao_col(0.96, cool=0.01)

    c_wd_b = ao_col(0.80, cool=0.08)
    c_wd_m = ao_col(0.90, cool=0.03)
    c_wd_t = ao_col(0.98, cool=0.0)

    c_rf_lo = ao_col(0.86, cool=0.08)
    c_rf_hi = ao_col(0.99, cool=0.0)
    c_rf_under = ao_col(0.68, cool=0.14)

    # =========================================================================
    # 1) BURIED BATTERED FIELDSTONE FOUNDATION (Z = -1.20 .. +0.22 m)
    #    Tight above-ground stem wall closely hugging the shed + clean batter.
    # =========================================================================
    add_frustum(
        bm, uv, col, 0.0, 0.0, FOOT_Z0, 0.00,
        hx + 0.14, hy + 0.14, hx + 0.055, hy + 0.055,
        MAT_STONE, c_st_root, c_st_gnd, cap_bottom=True, cap_top=False,
    )
    add_frustum(
        bm, uv, col, 0.0, 0.0, 0.00, z_plinth_top,
        hx + 0.055, hy + 0.055, hx + 0.025, hy + 0.025,
        MAT_STONE, c_st_gnd, c_st_top, cap_bottom=False, cap_top=True,
    )

    # Heavy weathered timber sill beams resting on top of the stone plinth
    sill_z0, sill_z1 = z_plinth_top - 0.02, z_plinth_top + 0.14
    add_box(bm, uv, col, x0 - 0.03, x1 + 0.03, y1 - 0.16, y1 + 0.03, sill_z0, sill_z1, MAT_WOOD, c_wd_b, c_wd_m, "x", xform=lean_pt)
    add_box(bm, uv, col, x0 - 0.03, x0 + 0.16, y0 - 0.03, y1 + 0.03, sill_z0, sill_z1, MAT_WOOD, c_wd_b, c_wd_m, "y", xform=lean_pt)
    add_box(bm, uv, col, x1 - 0.16, x1 + 0.03, y0 - 0.03, y1 + 0.03, sill_z0, sill_z1, MAT_WOOD, c_wd_b, c_wd_m, "y", xform=lean_pt)
    # Front sill split left & right of open doorway + worn low threshold plank
    add_box(bm, uv, col, x0 - 0.03, door_x0, y0 - 0.03, y0 + 0.16, sill_z0, sill_z1, MAT_WOOD, c_wd_b, c_wd_m, "x", xform=lean_pt)
    add_box(bm, uv, col, door_x1, x1 + 0.03, y0 - 0.03, y0 + 0.16, sill_z0, sill_z1, MAT_WOOD, c_wd_b, c_wd_m, "x", xform=lean_pt)
    add_box(bm, uv, col, door_x0 - 0.02, door_x1 + 0.02, y0 - 0.05, y0 + 0.18, z_plinth_top - 0.01, z_floor + 0.02, MAT_WOOD, c_wd_b, c_wd_m, "x", xform=lean_pt)

    # =========================================================================
    # 2) SOLID SHADOWED INTERIOR ENCLOSURE (ZERO CULLED SKY VOIDS!)
    # =========================================================================
    # Interior plank floor graded brighter near open doorway & caved-in roof bay!
    add_face(
        bm, uv, col,
        (Vector((ix0, iy0, z_floor)), Vector((ix1, iy0, z_floor)), Vector((ix1, iy1, z_floor)), Vector((ix0, iy1, z_floor))),
        (0.0, 0.0, 1.0), MAT_WOOD,
        colors=[ao_col(0.84, warm=0.03), ao_col(0.80, cool=0.04), COL_SHADOW_MID, COL_SHADOW_MID],
        grain_axis="x", xform=lean_pt,
    )

    # Interior back (+Y) wall facing -Y (inward) + darkened outer backing plane behind studs
    # Back inner face (normal -Y)
    add_face(
        bm, uv, col,
        (Vector((ix0, iy1, z_floor)), Vector((ix1, iy1, z_floor)), Vector((ix1, iy1, z_wall_back)), Vector((ix0, iy1, z_wall_back))),
        (0.0, -1.0, 0.0), MAT_WOOD,
        colors=[COL_SHADOW_DEEP, COL_SHADOW_DEEP, COL_SHADOW_MID, COL_SHADOW_MID],
        grain_axis="z", xform=lean_pt,
    )
    # Back shadowed backing facing +Y (visible through missing-board gaps from back!)
    add_face(
        bm, uv, col,
        (Vector((ix1, iy1 + 0.03, z_floor)), Vector((ix0, iy1 + 0.03, z_floor)), Vector((ix0, iy1 + 0.03, z_wall_back)), Vector((ix1, iy1 + 0.03, z_wall_back))),
        (0.0, 1.0, 0.0), MAT_WOOD,
        colors=[COL_SHADOW_DEEP, COL_SHADOW_DEEP, COL_SHADOW_MID, COL_SHADOW_MID],
        grain_axis="z", xform=lean_pt,
    )

    # Interior left (-X) wall facing +X (inward) + shadowed backing facing -X (behind missing planks & broken window!)
    zf_l = wall_top_z(y0)
    zb_l = wall_top_z(y1)
    add_face(
        bm, uv, col,
        (Vector((ix0, iy0, z_floor)), Vector((ix0, iy1, z_floor)), Vector((ix0, iy1, zb_l)), Vector((ix0, iy0, zf_l))),
        (1.0, 0.0, 0.0), MAT_WOOD,
        colors=[COL_SHADOW_MID, COL_SHADOW_DEEP, COL_SHADOW_MID, COL_SHADOW_UPPER],
        grain_axis="z", xform=lean_pt,
    )
    add_face(
        bm, uv, col,
        (Vector((ix0 - 0.03, iy1, z_floor)), Vector((ix0 - 0.03, iy0, z_floor)), Vector((ix0 - 0.03, iy0, zf_l)), Vector((ix0 - 0.03, iy1, zb_l))),
        (-1.0, 0.0, 0.0), MAT_WOOD,
        colors=[COL_SHADOW_DEEP, COL_SHADOW_DEEP, COL_SHADOW_MID, COL_SHADOW_MID],
        grain_axis="z", xform=lean_pt,
    )

    # Interior right (+X) wall facing -X (inward, seen directly through open door & caved-in roof!)
    zf_r = zf_l - 0.84
    add_face(
        bm, uv, col,
        (Vector((ix1, iy1, z_floor)), Vector((ix1, iy0, z_floor)), Vector((ix1, iy0, zf_r)), Vector((ix1, iy1, zb_l))),
        (-1.0, 0.0, 0.0), MAT_WOOD,
        colors=[COL_SHADOW_DEEP, COL_SHADOW_MID, COL_SHADOW_UPPER, COL_SHADOW_MID],
        grain_axis="z", xform=lean_pt,
    )
    add_face(
        bm, uv, col,
        (Vector((ix1 + 0.03, iy0, z_floor)), Vector((ix1 + 0.03, iy1, z_floor)), Vector((ix1 + 0.03, iy1, zb_l)), Vector((ix1 + 0.03, iy0, zf_r))),
        (1.0, 0.0, 0.0), MAT_WOOD,
        colors=[COL_SHADOW_DEEP, COL_SHADOW_DEEP, COL_SHADOW_MID, COL_SHADOW_MID],
        grain_axis="z", xform=lean_pt,
    )

    # Interior front (-Y) wall panels left, right, and above open doorway (facing +Y inward + shadowed -Y backing)
    # Rightmost corner panel steps lower beneath the jagged caved-in roof break!
    front_panels = (
        (ix0, door_x0, z_floor, z_wall_front),
        (door_x1, 1.50, z_floor, z_wall_front),
        (1.50, ix1, z_floor, z_wall_front - 0.90),
        (door_x0, door_x1, door_z1, z_wall_front),
    )
    for fx0, fx1, fz0, fz1 in front_panels:
        add_face(
            bm, uv, col,
            (Vector((fx1, iy0, fz0)), Vector((fx0, iy0, fz0)), Vector((fx0, iy0, fz1)), Vector((fx1, iy0, fz1))),
            (0.0, 1.0, 0.0), MAT_WOOD,
            colors=[COL_SHADOW_MID, COL_SHADOW_MID, COL_SHADOW_UPPER, COL_SHADOW_UPPER],
            grain_axis="z", xform=lean_pt,
        )
        add_face(
            bm, uv, col,
            (Vector((fx0, iy0 - 0.03, fz0)), Vector((fx1, iy0 - 0.03, fz0)), Vector((fx1, iy0 - 0.03, fz1)), Vector((fx0, iy0 - 0.03, fz1))),
            (0.0, -1.0, 0.0), MAT_WOOD,
            colors=[COL_SHADOW_DEEP, COL_SHADOW_DEEP, COL_SHADOW_MID, COL_SHADOW_MID],
            grain_axis="z", xform=lean_pt,
        )

    # =========================================================================
    # 3) STRUCTURAL TIMBER FRAME: CORNER POSTS, STUDS, GIRTS, TOP PLATES
    #    (Visible both inside the open bay AND through missing-board gaps!)
    # =========================================================================
    pw = 0.14
    # 4 chamfered corner posts (front-right +X,-Y corner post snapped shorter under cave-in!)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx_p = sx * (hx - pw * 0.52)
            cy_p = sy * (hy - pw * 0.52)
            zt_p = wall_top_z(cy_p)
            if sx > 0 and sy < 0:
                zt_p -= 0.72
            add_chamfered_box(
                bm, uv, col,
                cx_p - pw * 0.5, cx_p + pw * 0.5, cy_p - pw * 0.5, cy_p + pw * 0.5,
                sill_z0, zt_p + 0.04,
                chamfer=0.024, axis="z",
                material=MAT_WOOD, col_bot=c_wd_b, col_top=c_wd_t, xform=lean_pt,
            )

    # Wall studs along back (+Y) and front (-Y) walls (visible behind broken planks!)
    stud_w = 0.095
    for sx_s in (-1.68, -0.82, 0.04, 0.90, 1.72):
        add_box(
            bm, uv, col,
            sx_s - stud_w * 0.5, sx_s + stud_w * 0.5, iy1 - 0.02, y1 - 0.02,
            z_floor, z_wall_back,
            MAT_WOOD, COL_SHADOW_MID, c_wd_b, "z", skip_faces=("-z", "+z"), xform=lean_pt,
        )
    for sx_s in (-1.82, 1.06, 1.82):
        zt_fs = z_wall_front - (0.94 if sx_s > 1.5 else 0.0)
        add_box(
            bm, uv, col,
            sx_s - stud_w * 0.5, sx_s + stud_w * 0.5, y0 + 0.02, iy0 + 0.02,
            z_floor, zt_fs,
            MAT_WOOD, COL_SHADOW_MID, c_wd_b, "z", skip_faces=("-z", "+z"), xform=lean_pt,
        )
    # Side wall studs on -X and +X walls (sit proudly between inner wall & outer siding!)
    for sy_s in (-1.22, -0.42, 0.42, 1.22):
        zt_s = wall_top_z(sy_s)
        add_box(
            bm, uv, col,
            x0 + 0.02, ix0 + 0.02, sy_s - stud_w * 0.5, sy_s + stud_w * 0.5,
            z_floor, zt_s,
            MAT_WOOD, COL_SHADOW_MID, c_wd_b, "z", skip_faces=("-z", "+z"), xform=lean_pt,
        )
        add_box(
            bm, uv, col,
            ix1 - 0.02, x1 - 0.02, sy_s - stud_w * 0.5, sy_s + stud_w * 0.5,
            z_floor, zt_s - (0.72 if sy_s < -0.5 else 0.0),
            MAT_WOOD, COL_SHADOW_MID, c_wd_b, "z", skip_faces=("-z", "+z"), xform=lean_pt,
        )

    # Horizontal mid-wall girts (clearly readable through missing-board gaps!)
    for gz in (1.18, 2.04):
        # Back (+Y)
        add_box(bm, uv, col, ix0, ix1, iy1 + 0.02, y1 - 0.025, gz, gz + 0.09, MAT_WOOD, COL_SHADOW_MID, c_wd_b, "x", xform=lean_pt)
        # Right (+X)
        add_box(bm, uv, col, ix1 + 0.02, x1 - 0.025, iy0, iy1, gz, gz + 0.09, MAT_WOOD, COL_SHADOW_MID, c_wd_b, "y", xform=lean_pt)
        # Left (-X)
        add_box(bm, uv, col, x0 + 0.025, ix0 - 0.02, iy0, iy1, gz, gz + 0.09, MAT_WOOD, COL_SHADOW_MID, c_wd_b, "y", xform=lean_pt)
        # Front (-Y) flanking doorway
        add_box(bm, uv, col, ix0, door_x0, y0 + 0.025, iy0 - 0.02, gz, gz + 0.09, MAT_WOOD, COL_SHADOW_MID, c_wd_b, "x", xform=lean_pt)
        add_box(bm, uv, col, door_x1, ix1, y0 + 0.025, iy0 - 0.02, gz, gz + 0.09, MAT_WOOD, COL_SHADOW_MID, c_wd_b, "x", xform=lean_pt)

    # Heavy top wall-plates closing wall tops cleanly (front-right snaps off cleanly with splintered stubs!)
    add_oriented_beam(
        bm, uv, col,
        Vector((x0, y0 + 0.08, z_wall_front - 0.05)),
        Vector((1.52, y0 + 0.08, z_wall_front - 0.05)),
        w_perp=0.14, w_thick=0.16, plane="xz",
        material=MAT_WOOD, col0=c_wd_b, col1=c_wd_t, cap_ends=True, xform=lean_pt,
        splinter_p1=True,
    )
    add_box(bm, uv, col, x0, x1, iy1 - 0.02, y1, z_wall_back - 0.13, z_wall_back + 0.02, MAT_WOOD, c_wd_b, c_wd_t, "x", xform=lean_pt)
    # Sloped side top-plates along -X (intact) and +X (snapped splintered stub before caved-in corner!)
    add_oriented_beam(
        bm, uv, col,
        Vector((x0 + 0.08, y0, z_wall_front - 0.05)),
        Vector((x0 + 0.08, y1, z_wall_back - 0.05)),
        w_perp=0.14, w_thick=0.17, plane="yz",
        material=MAT_WOOD, col0=c_wd_t, col1=c_wd_b, cap_ends=True, xform=lean_pt,
    )
    add_oriented_beam(
        bm, uv, col,
        Vector((x1 - 0.08, -0.78, wall_top_z(-0.78) - 0.08)),
        Vector((x1 - 0.08, y1, z_wall_back - 0.05)),
        w_perp=0.14, w_thick=0.17, plane="yz",
        material=MAT_WOOD, col0=c_wd_m, col1=c_wd_b, cap_ends=True, xform=lean_pt,
        splinter_p0=True,
    )

    # =========================================================================
    # 4) DOORLESS OPEN FRONT BAY: CHAMFERED FRAME, RIPPED-OFF IRON HARDWARE,
    #    LEANING SHOVEL & FRAMED INTERIOR WORKBENCH/SHELVES
    # =========================================================================
    # Chamfered doorway jambs & heavy chamfered header lintel (y0 - 0.06 .. iy0 + 0.03)
    jw = 0.125
    add_chamfered_box(bm, uv, col, door_x0 - jw, door_x0, y0 - 0.065, iy0 + 0.03, z_plinth_top, door_z1 + 0.03, 0.022, "z", MAT_WOOD, c_wd_b, c_wd_t, xform=lean_pt)
    add_chamfered_box(bm, uv, col, door_x1, door_x1 + jw, y0 - 0.065, iy0 + 0.03, z_plinth_top, door_z1 + 0.03, 0.022, "z", MAT_WOOD, c_wd_b, c_wd_t, xform=lean_pt)
    add_chamfered_box(bm, uv, col, door_x0 - 0.24, door_x1 + 0.24, y0 - 0.090, iy0 + 0.03, door_z1, door_z1 + 0.19, 0.028, "x", MAT_WOOD, ao_col(0.84, cool=0.06), ao_col(0.99, warm=0.02), xform=lean_pt)

    # Bold 3D rusted iron strap hinges still bolted to the left jamb (door ripped off!)
    # Upper hinge bent forward & drooping slightly; lower hinge dangling steeply downward!
    add_strap_hinge(bm, uv, col, door_x0, y0 - 0.065, 1.88, strap_len=0.36, droop_deg=14.0, swing_out_deg=18.0)
    add_strap_hinge(bm, uv, col, door_x0, y0 - 0.065, 0.68, strap_len=0.38, droop_deg=64.0, swing_out_deg=12.0)
    # Rusted iron padlock hasp & staple loop on right jamb
    add_padlock_hasp(bm, uv, col, door_x1, y0 - 0.065, 1.26)

    # Weathered prairie spade shovel leaning diagonally inside the left doorway jamb
    # (squarely in the front-right 3/4 sightline and catching open-bay daylight!)
    add_leaning_shovel(
        bm, uv, col,
        p_bot=Vector((-0.72, -1.46, z_floor + 0.01)),
        p_top=Vector((-1.06, -1.76, 1.66)),
    )

    # Interior wooden workbench along back-left wall (crisp legible framing + 3D bench vise!)
    wb_x0, wb_x1 = -2.24, 0.28
    wb_y0, wb_y1 = 1.02, iy1 - 0.02
    wb_z_top = 0.96
    c_in_wb_b = ao_col(0.79, cool=0.07)
    c_in_wb_t = ao_col(0.94, cool=0.01, warm=0.04)
    c_in_leg_b = ao_col(0.70, cool=0.11)
    c_in_leg_t = ao_col(0.83, cool=0.05)
    # Thick plank tabletop, front apron rail, cross-stretchers & lower shelf
    add_box(bm, uv, col, wb_x0, wb_x1, wb_y0, wb_y1, wb_z_top - 0.085, wb_z_top, MAT_WOOD, c_in_wb_b, c_in_wb_t, "x", xform=lean_pt)
    add_box(bm, uv, col, wb_x0 + 0.04, wb_x1 - 0.04, wb_y0 + 0.02, wb_y0 + 0.07, wb_z_top - 0.20, wb_z_top - 0.08, MAT_WOOD, c_in_leg_b, c_in_wb_b, "x", xform=lean_pt)
    add_box(bm, uv, col, wb_x0 + 0.06, wb_x1 - 0.06, wb_y0 + 0.04, wb_y1 - 0.02, 0.48, 0.55, MAT_WOOD, c_in_leg_b, c_in_wb_b, "x", xform=lean_pt)
    # 4 stout workbench legs + diagonal knee brace
    for lx in (wb_x0 + 0.08, wb_x1 - 0.16):
        for ly in (wb_y0 + 0.05, wb_y1 - 0.14):
            add_box(
                bm, uv, col, lx, lx + 0.095, ly, ly + 0.095, z_floor, wb_z_top - 0.07,
                MAT_WOOD, c_in_leg_b, c_in_leg_t, "z", skip_faces=("-z", "+z"), xform=lean_pt,
            )
    add_oriented_beam(
        bm, uv, col,
        Vector((wb_x1 - 0.14, wb_y0 + 0.09, 0.54)),
        Vector((wb_x1 - 0.54, wb_y0 + 0.09, wb_z_top - 0.09)),
        w_perp=0.065, w_thick=0.065, plane="xz",
        material=MAT_WOOD, col0=c_in_leg_b, col1=c_in_wb_b, cap_ends=True, xform=lean_pt,
    )
    # 3D rusted-iron bench vise mounted on the front-right workbench corner (in doorway sightline!)
    add_box(bm, uv, col, -0.02, 0.18, wb_y0 - 0.09, wb_y0 + 0.04, wb_z_top - 0.12, wb_z_top + 0.05, MAT_ROOF, COL_IRON_B, COL_IRON_T, "x", xform=lean_pt)
    add_cylinder_between(bm, uv, col, Vector((0.08, wb_y0 - 0.16, wb_z_top - 0.04)), Vector((0.08, wb_y0 - 0.06, wb_z_top - 0.04)), 0.018, 0.018, 8, MAT_ROOF, COL_IRON_B, COL_IRON_T, xform=lean_pt)
    add_cylinder_between(bm, uv, col, Vector((-0.02, wb_y0 - 0.15, wb_z_top - 0.08)), Vector((0.18, wb_y0 - 0.15, wb_z_top + 0.02)), 0.012, 0.012, 8, MAT_WOOD, c_in_wb_b, c_in_wb_t, xform=lean_pt)

    # Tool box & wooden block resting on workbench (positioned squarely in doorway sightline!)
    add_box(bm, uv, col, -1.06, -0.44, 1.18, 1.56, wb_z_top, wb_z_top + 0.28, MAT_RED, ao_col(0.84, cool=0.04), ao_col(0.96, warm=0.03), "x", xform=lean_pt)
    add_box(bm, uv, col, -0.24, 0.14, 1.22, 1.60, wb_z_top, wb_z_top + 0.24, MAT_WOOD, c_in_wb_b, c_in_wb_t, "x", xform=lean_pt)

    # Interior upper wall shelf above workbench (Z = 1.66 m) with front lip, angled brackets & tin cans
    add_box(bm, uv, col, -1.96, 0.18, 1.40, iy1 - 0.01, 1.62, 1.70, MAT_WOOD, c_in_wb_b, c_in_wb_t, "x", xform=lean_pt)
    add_box(bm, uv, col, -1.96, 0.18, 1.38, 1.42, 1.60, 1.72, MAT_WOOD, c_in_leg_t, c_in_wb_t, "x", xform=lean_pt)
    for bx in (-1.52, -0.18):
        add_oriented_beam(
            bm, uv, col,
            Vector((bx + 0.04, 1.44, 1.62)),
            Vector((bx + 0.04, iy1 - 0.02, 1.34)),
            w_perp=0.068, w_thick=0.068, plane="yz",
            material=MAT_WOOD, col0=c_in_wb_b, col1=c_in_leg_b, cap_ends=True, xform=lean_pt,
        )
    add_box(bm, uv, col, -1.16, -0.66, 1.46, 1.76, 1.70, 2.02, MAT_WOOD, c_in_wb_b, c_in_wb_t, "x", xform=lean_pt)
    # 2 weathered tin cans resting on the right end of the upper shelf
    for can_x, can_h in ((-0.44, 0.20), (-0.24, 0.16)):
        add_cylinder_between(
            bm, uv, col,
            Vector((can_x, 1.56, 1.70)), Vector((can_x, 1.56, 1.70 + can_h)),
            0.065, 0.065, 10, MAT_ROOF, ao_col(0.76, cool=0.06), ao_col(0.92, warm=0.02), xform=lean_pt,
        )

    # =========================================================================
    # 5) EXTERIOR SIDING: CHALKY PEELING BARN-RED & WEATHERED WOOD PLANKS
    #    WITH ORGANIC DIAGONALLY-SNAPPED / BOWED MISSING BOARDS (NO ARROW-SLITS!)
    # =========================================================================

    # --- Front (-Y) Wall Planks ---
    front_planks = [
        # Left of doorway (X = -2.48 .. -1.28): organic staggered break & bowed weathered board
        (-2.48, -2.09, sill_z0, z_wall_front, MAT_RED, 0.00),
        # Broken half-height barn-red board snapped diagonally (reveals upper girt & stud!)
        (-2.08, -1.70, sill_z0, (1.58, 1.88), MAT_RED, -0.02, 0.00, 0.032),
        # Patched silver-wood board rotted off diagonally at base & bowed outward slightly
        (-1.69, -1.28, (0.68, 0.96), z_wall_front, MAT_WOOD, 0.02, 0.036, 0.00),
        # Header boards above open doorway (X = -1.28 .. +0.48, Z = door_z1+0.16 .. z_wall_front)
        (-1.26, -0.92, door_z1 + 0.16, z_wall_front, MAT_RED, -0.01),
        (-0.91, -0.56, door_z1 + 0.16, z_wall_front, MAT_RED, 0.02),
        (-0.55, -0.20, door_z1 + 0.16, z_wall_front, MAT_WOOD, 0.01),
        (-0.19, 0.16, door_z1 + 0.16, z_wall_front, MAT_RED, -0.02),
        (0.17, 0.48, door_z1 + 0.16, z_wall_front, MAT_RED, 0.00),
        # Right of doorway (X = +0.48 .. +2.48): staggered multi-board diagonal cave-in breach!
        (0.48, 0.87, sill_z0, z_wall_front, MAT_RED, 0.01),
        (0.88, 1.26, sill_z0, z_wall_front, MAT_WOOD, 0.02),
        # Wide staggered broken pair beneath caved-in roof corner (diagonal splintered tops!)
        (1.27, 1.66, sill_z0, (2.28, 1.92), MAT_RED, -0.02, 0.00, 0.038),
        (1.67, 2.07, sill_z0, (2.78, 2.48), MAT_WOOD, 0.03),
        (2.08, 2.48, sill_z0, (3.12, 2.86), MAT_RED, -0.02),
    ]
    add_plank_run_y(bm, uv, col, y0 - 0.042, -1.0, front_planks)

    # Patched diagonal weathered plank nailed across the front-right siding
    add_oriented_beam(
        bm, uv, col,
        Vector((0.56, y0 - 0.062, 0.82)),
        Vector((2.16, y0 - 0.062, 1.72)),
        w_perp=0.17, w_thick=0.038, plane="xz",
        material=MAT_WOOD, col0=c_wd_m, col1=c_wd_t, cap_ends=True, xform=lean_pt,
    )

    # --- Back (+Y) Wall Planks ---
    back_planks = [
        (-2.48, -2.08, sill_z0, z_wall_back, MAT_RED, 0.00),
        (-2.07, -1.68, sill_z0, z_wall_back, MAT_RED, -0.02),
        (-1.67, -1.28, sill_z0, z_wall_back, MAT_WOOD, 0.02),
        # Organic two-board stepped breach (no narrow arrow-slit!):
        # Board 1 snapped diagonally mid-wall; Board 2 broken from bottom & bowed outward!
        (-1.27, -0.86, sill_z0, (1.28, 0.96), MAT_RED, -0.02, 0.00, 0.030),
        (-0.85, -0.44, (1.02, 1.32), z_wall_back, MAT_RED, 0.01, 0.040, 0.00),
        (-0.43, -0.02, sill_z0, z_wall_back, MAT_WOOD, 0.02),
        (-0.01, 0.40, sill_z0, z_wall_back, MAT_RED, -0.01),
        (0.41, 0.82, sill_z0, z_wall_back, MAT_RED, 0.02),
        # Lower weathered corner rot on a single full-width board
        (0.83, 1.24, (0.84, 0.56), z_wall_back, MAT_RED, -0.02, 0.028, 0.00),
        (1.25, 1.66, sill_z0, z_wall_back, MAT_WOOD, 0.03),
        (1.67, 2.08, sill_z0, z_wall_back, MAT_RED, 0.00),
        (2.09, 2.48, sill_z0, z_wall_back, MAT_RED, -0.01),
    ]
    add_plank_run_y(bm, uv, col, y1 + 0.042, 1.0, back_planks)

    # --- Right (+X) Wall Planks (sloped top + jagged diagonal cave-in & stepped mid-wall break) ---
    def right_wall_top(y: float) -> float:
        drop = 0.52 * clamp01((-0.38 - y) / 1.60)
        return wall_top_z(y) - drop

    right_planks = [
        # Front-right corner under caved-in roof (jagged diagonally snapped board tops!)
        (-1.98, -1.58, sill_z0, (2.82, 3.04), MAT_RED, -0.02),
        (-1.57, -1.16, sill_z0, (2.94, 2.66), MAT_WOOD, 0.02, 0.00, 0.032),
        (-1.15, -0.74, sill_z0, right_wall_top, MAT_RED, 0.01),
        # Organic two-board mid-wall break exposing horizontal girt & stud (patched by cross-board!)
        (-0.73, -0.32, sill_z0, (1.42, 1.12), MAT_RED, -0.02, 0.00, 0.030),
        (-0.31, 0.12, (0.94, 0.66), wall_top_z, MAT_RED, 0.00, 0.034, 0.00),
        (0.13, 0.56, sill_z0, wall_top_z, MAT_WOOD, 0.03),
        (0.57, 1.02, sill_z0, wall_top_z, MAT_RED, 0.01),
        (1.03, 1.50, sill_z0, (1.88, 2.16), MAT_RED, -0.02),
        (1.51, 1.98, sill_z0, wall_top_z, MAT_RED, 0.00),
    ]
    add_plank_run_x(bm, uv, col, x1 + 0.042, 1.0, right_planks)

    # Horizontal weathered patch board nailed across right-wall break
    add_box(
        bm, uv, col, x1 + 0.04, x1 + 0.084, -1.28, -0.05, 1.56, 1.75,
        MAT_WOOD, c_wd_m, c_wd_t, "y", skip_faces=("-x",), xform=lean_pt,
    )

    # --- Left (-X) Wall Planks (boarded-up broken window + natural lower broken board, no arrow-slit!) ---
    left_planks = [
        (-1.98, -1.58, sill_z0, wall_top_z, MAT_RED, 0.00),
        (-1.57, -1.18, sill_z0, wall_top_z, MAT_WOOD, 0.02),
        (-1.17, -0.78, sill_z0, wall_top_z, MAT_RED, -0.01),
        (-0.77, win_y0, sill_z0, wall_top_z, MAT_RED, 0.01),
        # Below and above broken window opening (win_y0 .. win_y1)
        (win_y0, -0.08, sill_z0, win_z0, MAT_RED, -0.02),
        (-0.07, win_y1, sill_z0, win_z0, MAT_WOOD, 0.01),
        (win_y0, -0.08, win_z1, wall_top_z, MAT_RED, 0.00),
        (-0.07, win_y1, win_z1, wall_top_z, MAT_RED, 0.02),
        # Right of window toward back (one weathered board rotted off diagonally at sill!)
        (win_y1, 0.88, sill_z0, wall_top_z, MAT_RED, -0.01),
        (0.89, 1.32, (0.78, 1.08), wall_top_z, MAT_WOOD, 0.02, 0.036, 0.00),
        (1.33, 1.98, sill_z0, wall_top_z, MAT_RED, 0.00),
    ]
    add_plank_run_x(bm, uv, col, x0 - 0.042, -1.0, left_planks)

    # Left (-X) broken shutterless window frame: chamfered sill & header, broken interior
    # wooden muntin stubs, 2 rough nailed crossbar boards, and proud 3D rusted iron nail heads!
    add_box(bm, uv, col, x0 - 0.10, x0 + 0.04, win_y0 - 0.08, win_y0, win_z0, win_z1, MAT_WOOD, c_wd_b, c_wd_t, "z", xform=lean_pt)
    add_box(bm, uv, col, x0 - 0.10, x0 + 0.04, win_y1, win_y1 + 0.08, win_z0, win_z1, MAT_WOOD, c_wd_b, c_wd_t, "z", xform=lean_pt)
    add_chamfered_box(bm, uv, col, x0 - 0.13, x0 + 0.04, win_y0 - 0.13, win_y1 + 0.13, win_z1, win_z1 + 0.11, 0.020, "y", MAT_WOOD, c_wd_b, ao_col(0.99, warm=0.02), xform=lean_pt)
    add_chamfered_box(bm, uv, col, x0 - 0.14, x0 + 0.04, win_y0 - 0.11, win_y1 + 0.11, win_z0 - 0.10, win_z0, 0.020, "y", MAT_WOOD, c_wd_b, c_wd_t, xform=lean_pt)
    # Broken wooden window muntin stubs inside the shadowed recess
    win_yc = 0.5 * (win_y0 + win_y1)
    win_zc = 0.5 * (win_z0 + win_z1)
    add_oriented_beam(
        bm, uv, col,
        Vector((x0 - 0.02, win_yc, win_z1 + 0.01)),
        Vector((x0 - 0.02, win_yc - 0.03, win_zc - 0.08)),  # vertical muntin snapped halfway down!
        w_perp=0.040, w_thick=0.036, plane="yz",
        material=MAT_WOOD, col0=c_wd_m, col1=c_wd_b, cap_ends=True, xform=lean_pt, splinter_p1=True,
    )
    add_oriented_beam(
        bm, uv, col,
        Vector((x0 - 0.02, win_y0 - 0.01, win_zc)),
        Vector((x0 - 0.02, win_yc + 0.14, win_zc + 0.03)),  # horizontal muntin snapped past center!
        w_perp=0.038, w_thick=0.036, plane="yz",
        material=MAT_WOOD, col0=c_wd_m, col1=c_wd_b, cap_ends=True, xform=lean_pt, splinter_p1=True,
    )
    # 2 rough nailed crossbar boards (one lower horizontal, one crooked diagonal) + 3D iron nail heads
    add_oriented_beam(
        bm, uv, col,
        Vector((x0 - 0.078, win_y0 - 0.09, win_z0 + 0.16)),
        Vector((x0 - 0.078, win_y1 + 0.09, win_z1 - 0.16)),
        w_perp=0.145, w_thick=0.036, plane="yz",
        material=MAT_WOOD, col0=c_wd_m, col1=c_wd_t, cap_ends=True, xform=lean_pt,
    )
    add_oriented_beam(
        bm, uv, col,
        Vector((x0 - 0.112, win_y0 - 0.10, win_z0 + 0.24)),
        Vector((x0 - 0.112, win_y1 + 0.08, win_z0 + 0.18)),
        w_perp=0.125, w_thick=0.032, plane="yz",
        material=MAT_WOOD, col0=c_wd_b, col1=c_wd_m, cap_ends=True, xform=lean_pt, splinter_p1=True,
    )
    for nx_h, ny_h, nz_h in (
        (x0 - 0.105, win_y0 - 0.04, win_z0 + 0.19),
        (x0 - 0.105, win_y1 + 0.04, win_z1 - 0.19),
        (x0 - 0.135, win_y0 - 0.04, win_z0 + 0.24),
        (x0 - 0.135, win_y1 + 0.02, win_z0 + 0.19),
    ):
        add_box(bm, uv, col, nx_h - 0.010, nx_h + 0.010, ny_h - 0.014, ny_h + 0.014, nz_h - 0.014, nz_h + 0.014, MAT_ROOF, COL_IRON_B, COL_IRON_T, "x", xform=lean_pt)

    # =========================================================================
    # 6) SINGLE-PITCH ROOF WITH CAVED-IN FRONT-RIGHT (+X, -Y) CORNER!
    #    Intact bays cover left & back; front-right corner is broken open to
    #    reveal jagged rafters, snapped purlins, collapsed roof sheet, and the
    #    solid shadowed interior below.
    # =========================================================================

    # Intact Bay A: Full left-to-mid section (X = ex0 .. +0.35, full depth Y = ey0 .. ey1)
    bay_a_x1 = 0.35
    add_shed_roof_bay(
        bm, uv, col,
        ex0, bay_a_x1, ey0, ey1,
        roof_top_z, roof_dz,
        c_rf_lo, c_rf_hi, c_rf_under, c_wd_b, c_wd_t,
        add_ribs=True, cap_edges=("-x", "+x", "-y", "+y"),
    )

    # Intact Bay B: Stepped mid-right back strip (X = +0.35 .. +1.48, Y = -0.78 .. ey1)
    # (Stepped break line makes the roof cave-in read jagged and organic!)
    bay_b_x1 = 1.48
    bay_b_y0 = -0.78
    add_shed_roof_bay(
        bm, uv, col,
        bay_a_x1, bay_b_x1, bay_b_y0, ey1,
        roof_top_z, roof_dz,
        c_rf_lo, c_rf_hi, c_rf_under, c_wd_b, c_wd_t,
        add_ribs=True, cap_edges=("+x", "-y", "+y"),
    )

    # Intact Bay C: Far-right rear strip (X = +1.48 .. ex1, Y = +0.38 .. ey1)
    bay_c_y0 = 0.38
    add_shed_roof_bay(
        bm, uv, col,
        bay_b_x1, ex1, bay_c_y0, ey1,
        roof_top_z, roof_dz,
        c_rf_lo, c_rf_hi, c_rf_under, c_wd_b, c_wd_t,
        add_ribs=True, cap_edges=("+x", "-y", "+y"),
    )

    # Exposed timber rafters running downslope under the intact & caved-in roof!
    # Left & middle rafters (full span)
    for rx in (-2.42, -1.62, -0.82, -0.02):
        add_oriented_beam(
            bm, uv, col,
            Vector((rx, ey0 + 0.04, roof_bot_z(ey0 + 0.04) - 0.06)),
            Vector((rx, ey1 - 0.04, roof_bot_z(ey1 - 0.04) - 0.06)),
            w_perp=0.14, w_thick=0.095, plane="yz",
            material=MAT_WOOD, col0=c_wd_t, col1=c_wd_b, cap_ends=True, xform=lean_pt,
        )

    # Exposed jagged & splintered rafters across the CAVED-IN FRONT-RIGHT CORNER!
    # Rafter at X = +0.78: splintered stub sticking cleanly past Bay B & front plate!
    add_oriented_beam(
        bm, uv, col,
        Vector((0.78, -2.20, roof_bot_z(-2.20) - 0.05)),
        Vector((0.78, ey1 - 0.04, roof_bot_z(ey1 - 0.04) - 0.06)),
        w_perp=0.14, w_thick=0.095, plane="yz",
        material=MAT_WOOD, col0=c_wd_t, col1=c_wd_b, cap_ends=True, xform=lean_pt,
        splinter_p0=True,
    )
    # Rafter at X = +1.56: intact in back, snapped cleanly inside the bay with splintered tip!
    add_oriented_beam(
        bm, uv, col,
        Vector((1.56, -0.45, roof_bot_z(-0.45) - 0.06)),
        Vector((1.56, ey1 - 0.04, roof_bot_z(ey1 - 0.04) - 0.06)),
        w_perp=0.14, w_thick=0.095, plane="yz",
        material=MAT_WOOD, col0=c_wd_m, col1=c_wd_b, cap_ends=True, xform=lean_pt,
        splinter_p0=True,
    )
    add_oriented_beam(
        bm, uv, col,
        Vector((1.56, -0.48, roof_bot_z(-0.48) - 0.08)),
        Vector((1.56, -1.72, 2.38)),  # cleanly seated inside the broken bay (zero wall clipping!)
        w_perp=0.13, w_thick=0.090, plane="yz",
        material=MAT_WOOD, col0=c_wd_m, col1=c_wd_t, cap_ends=True, xform=lean_pt,
        splinter_p1=True,
    )
    # Rafter at X = +2.22: broken stub sticking forward from Bay C + drooping splintered tip!
    add_oriented_beam(
        bm, uv, col,
        Vector((2.22, 0.16, roof_bot_z(0.16) - 0.06)),
        Vector((2.22, ey1 - 0.04, roof_bot_z(ey1 - 0.04) - 0.06)),
        w_perp=0.14, w_thick=0.095, plane="yz",
        material=MAT_WOOD, col0=c_wd_m, col1=c_wd_b, cap_ends=True, xform=lean_pt,
        splinter_p0=True,
    )
    add_oriented_beam(
        bm, uv, col,
        Vector((2.18, 0.14, roof_bot_z(0.14) - 0.08)),
        Vector((2.10, -1.48, 2.18)),  # cleanly inside ix1 = 2.32 & iy0 = -1.82!
        w_perp=0.13, w_thick=0.090, plane="yz",
        material=MAT_WOOD, col0=c_wd_b, col1=c_wd_m, cap_ends=True, xform=lean_pt,
        splinter_p1=True,
    )

    # Exposed splintered horizontal purlins spanning across the broken roof corner!
    for py, px0, px1, drop1 in (
        (-1.68, 0.28, 1.38, -0.10),   # high front purlin snapped mid-span
        (-0.88, 0.28, 2.16, -0.22),   # mid purlin sagging cleanly into the bay
        (-0.04, 1.40, 2.66, -0.10),   # rear-hole purlin jutting past Bay C
    ):
        pz = roof_bot_z(py) + 0.02
        add_oriented_beam(
            bm, uv, col,
            Vector((px0, py, pz)),
            Vector((px1, py, pz + drop1)),
            w_perp=0.085, w_thick=0.085, plane="xz",
            material=MAT_WOOD, col0=c_wd_t, col1=c_wd_m, cap_ends=True, xform=lean_pt,
            splinter_p1=True,
        )

    # Collapsed rusted-tin roof sheets seated CLEANLY inside the broken front-right rafter bay
    # (Strictly inside X < 2.24, Y > -1.74 so ZERO clipping through the corner wall or top-plate!)
    # 1) Main collapsed sheet hinged down from Bay B onto the sagging interior rafters + raised seams:
    mat_collapse_main = (
        Matrix.Translation(lean_pt(Vector((1.48, -1.06, 2.86))))
        @ Matrix.Rotation(math.radians(-24.0), 4, "Y")
        @ Matrix.Rotation(math.radians(-26.0), 4, "X")
        @ Matrix.Rotation(math.radians(-6.0), 4, "Z")
    )
    add_transformed_box(
        bm, uv, col, 0.54, 0.56, 0.042, mat_collapse_main,
        MAT_ROOF, c_rf_lo, c_rf_hi, grain_axis="y",
    )
    for crx in (-0.28, 0.0, 0.28):
        add_transformed_box(
            bm, uv, col, 0.022, 0.54, 0.022,
            mat_collapse_main @ Matrix.Translation((crx, 0.0, 0.056)),
            MAT_ROOF, c_rf_lo, c_rf_hi, grain_axis="y", skip_faces=("-z",),
        )
    # 2) Torn overhanging tin flap bent downward along the broken Bay A / Bay B ridge edge:
    mat_collapse_flap = (
        Matrix.Translation(lean_pt(Vector((0.80, -1.32, 3.38))))
        @ Matrix.Rotation(math.radians(-16.0), 4, "Y")
        @ Matrix.Rotation(math.radians(-14.0), 4, "X")
        @ Matrix.Rotation(math.radians(4.0), 4, "Z")
    )
    add_transformed_box(
        bm, uv, col, 0.42, 0.48, 0.038, mat_collapse_flap,
        MAT_ROOF, c_rf_lo, c_rf_hi, grain_axis="y",
    )
    for crx in (-0.18, 0.18):
        add_transformed_box(
            bm, uv, col, 0.020, 0.46, 0.020,
            mat_collapse_flap @ Matrix.Translation((crx, 0.0, 0.050)),
            MAT_ROOF, c_rf_lo, c_rf_hi, grain_axis="y", skip_faces=("-z",),
        )

    # Curled/bent sheet-metal rim lips along all 3 torn edges around the caved-in corner!
    add_curled_tin_lip(
        bm, uv, col,
        Vector((bay_a_x1, ey0 + 0.04, roof_top_z(ey0 + 0.04))),
        Vector((bay_a_x1, bay_b_y0, roof_top_z(bay_b_y0))),
        Vector((1.0, 0.0, 0.0)), curl_w=0.14, curl_up_z=0.075, c0=c_rf_hi, c1=ao_col(0.99, warm=0.03),
    )
    add_curled_tin_lip(
        bm, uv, col,
        Vector((bay_a_x1 + 0.04, bay_b_y0, roof_top_z(bay_b_y0))),
        Vector((bay_b_x1, bay_b_y0, roof_top_z(bay_b_y0))),
        Vector((0.0, -1.0, 0.0)), curl_w=0.15, curl_up_z=-0.065, c0=c_rf_hi, c1=c_rf_lo,
    )
    add_curled_tin_lip(
        bm, uv, col,
        Vector((bay_b_x1 + 0.02, bay_c_y0, roof_top_z(bay_c_y0))),
        Vector((ex1 - 0.04, bay_c_y0, roof_top_z(bay_c_y0))),
        Vector((0.0, -1.0, 0.0)), curl_w=0.14, curl_up_z=0.068, c0=c_rf_lo, c1=c_rf_hi,
    )

    # Broken front eave fascia stub along the intact left roof section (splintered right end!)
    add_oriented_beam(
        bm, uv, col,
        Vector((ex0 - 0.04, ey0 - 0.01, roof_bot_z(ey0) + 0.05)),
        Vector((bay_a_x1 + 0.24, ey0 - 0.01, roof_bot_z(ey0) + 0.05)),
        w_perp=0.19, w_thick=0.075, plane="xz",
        material=MAT_WOOD, col0=c_wd_b, col1=c_wd_t, cap_ends=True, xform=lean_pt,
        splinter_p1=True,
    )
    # Intact rear eave fascia board along full back edge
    add_box(
        bm, uv, col,
        ex0 - 0.04, ex1 + 0.04, ey1 - 0.03, ey1 + 0.05,
        roof_bot_z(ey1) - 0.05, roof_top_z(ey1) + 0.02,
        MAT_WOOD, c_wd_b, c_wd_t, "x", xform=lean_pt,
    )

    # =========================================================================
    # 7) GROUNDED FRONT STONE/DIRT APRON (EXTENDED SMOOTHLY TO Z = -1.20 m!)
    #    + FALLEN DOOR PLANKS + CROOKED CRATE + CANTED WOODEN BARREL
    # =========================================================================
    # Seamless fieldstone & packed-earth entry apron buried to FOOT_Z0 = -1.20 m
    # so there is ZERO overhang shelf step on 30-degree prairie slopes!
    add_frustum(
        bm, uv, col,
        cx=-0.06, cy=-2.44,
        z0=APRON_Z0, z1=0.00,
        hx0=2.18, hy0=0.60,
        hx1=2.09, hy1=0.52,
        material=MAT_STONE,
        col_bot=c_st_root,
        col_top=c_st_gnd,
        cap_bottom=True, cap_top=False,
    )
    add_frustum(
        bm, uv, col,
        cx=-0.06, cy=-2.44,
        z0=0.00, z1=0.07,
        hx0=2.09, hy0=0.52,
        hx1=2.05, hy1=0.49,
        material=MAT_STONE,
        col_bot=c_st_gnd,
        col_top=ao_col(0.90, cool=0.02, warm=0.05),
        cap_bottom=False, cap_top=True,
    )
    # Worn stone doorstep slab seated cleanly atop the apron directly outside doorway
    add_frustum(
        bm, uv, col,
        cx=-0.40, cy=-2.22,
        z0=0.04, z1=0.14,
        hx0=0.94, hy0=0.33,
        hx1=0.88, hy1=0.28,
        material=MAT_STONE,
        col_bot=ao_col(0.84, cool=0.05),
        col_top=ao_col(0.96, cool=0.01),
        cap_bottom=False, cap_top=True,
    )

    # Fallen weathered shed door planks lying askew on the left side of the front apron!
    door_fall_m = (
        Matrix.Translation((-1.26, -2.52, 0.095))
        @ Matrix.Rotation(math.radians(21.0), 4, "Z")
        @ Matrix.Rotation(math.radians(2.2), 4, "X")
    )
    for pi, py_off in enumerate((-0.22, -0.01, 0.20)):
        m_p = door_fall_m @ Matrix.Translation((0.0, py_off, 0.0))
        mat_p = MAT_RED if pi != 1 else MAT_WOOD
        add_transformed_box(bm, uv, col, 0.60, 0.100, 0.032, m_p, mat_p, c_wd_b, c_wd_t, "x")
    # Cross-batten still holding the fallen door planks together
    for bx_off in (-0.38, 0.34):
        m_b = door_fall_m @ Matrix.Translation((bx_off, -0.01, 0.048))
        add_transformed_box(bm, uv, col, 0.062, 0.32, 0.024, m_b, MAT_WOOD, c_wd_b, c_wd_m, "y")

    # Slumped stack of 4 loose weathered planks on front-center-left apron beside the fallen door!
    for idx, (px, py, pz, yaw_p, pitch_p, plen, pmat) in enumerate((
        (-0.24, -2.62, 0.088, -15.0, 0.0, 0.54, MAT_WOOD),
        (-0.18, -2.72, 0.132, -6.0, 2.0, 0.48, MAT_RED),
        (-0.34, -2.66, 0.175, -24.0, -3.5, 0.44, MAT_WOOD),
        (-0.08, -2.56, 0.086, 11.0, 0.0, 0.42, MAT_WOOD),
    )):
        m_st = (
            Matrix.Translation((px, py, pz))
            @ Matrix.Rotation(math.radians(yaw_p), 4, "Z")
            @ Matrix.Rotation(math.radians(pitch_p), 4, "Y")
        )
        add_transformed_box(bm, uv, col, plen, 0.082, 0.024, m_st, pmat, c_wd_b, c_wd_t, "x")

    # 2 sculpted faceted prairie fieldstones seated solidly into the front apron corners!
    add_fieldstone(bm, uv, col, cx=-1.88, cy=-2.64, cz=0.14, rx=0.21, ry=0.17, rz=0.13, yaw_deg=26.0, seed=3.7)
    add_fieldstone(bm, uv, col, cx=1.78, cy=-2.62, cz=0.12, rx=0.17, ry=0.15, rz=0.11, yaw_deg=-38.0, seed=8.3)

    # Crooked weathered wooden crate resting solidly on the right side of the -1.20 m apron
    add_wooden_crate(
        bm, uv, col,
        cx=0.82, cy=-2.44, z_base=0.05,
        w=0.70, d=0.56, h=0.54,
        yaw_deg=-19.0, tilt_deg=2.2,
    )

    # Canted 16-stave weathered wooden rain barrel beside the crate (recessed chime + 3D hoops!)
    add_wooden_barrel(
        bm, uv, col,
        cx=1.50, cy=-2.40, z_base=0.05,
        radius=0.28, height=0.86,
        lean_x_deg=6.5, lean_y_deg=-4.0,
        segs=16,
    )

    # =========================================================================
    # 8) SHADING POLISH: SMOOTH BY DEFAULT + SELECTIVE SHARP CREASES (~43 deg)
    # =========================================================================
    # Weld shared corner vertices (preserving per-loop UVs & COLOR_0), mark smooth
    # on every face, then split only intentional sharp edges (>= 43 deg or material seams)
    # so curved staves, hoops, iron knuckles, shovel handle, and rocks shade velvety smooth
    # while timber, masonry, and tin corners stay crisp!
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=5e-4)
    bm.normal_update()
    for f in bm.faces:
        f.smooth = True

    crease_rad = math.radians(43.0)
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

    # Point image URIs cleanly to ../textures/abandoned_shed_*.png
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "wood" in raw:
            name = "abandoned_shed_wood.png"
        elif "red" in raw:
            name = "abandoned_shed_red.png"
        elif "roof" in raw:
            name = "abandoned_shed_roof.png"
        else:
            name = "abandoned_shed_stone.png"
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
    assert c0_min >= 0.265 and c0_max > 0.70, (
        f"{asset_id}: COLOR_0 linear range [{c0_min:.4f}, {c0_max:.4f}] outside safe floor"
    )
    assert abs(mins[1] - FOOT_Z0) < 0.015, f"{asset_id}: buried footing min Y={mins[1]} != {FOOT_Z0}"
    assert 3.6 <= maxs[1] <= 4.3, f"{asset_id}: above-ground max Y={maxs[1]} outside 3.6..4.3"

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
    # Front (-Y Blender) -> +Z glTF; Back (+Y Blender) -> -Z glTF; Up (+Z Blender) -> +Y glTF
    check_dir("plinth_bottom", "Stone", lambda c: c[1] < -1.18, axis=1, sign=-1.0)
    check_dir("apron_bottom", "Stone", lambda c: abs(c[1] - APRON_Z0) < 0.015 and c[2] > 1.8, axis=1, sign=-1.0)
    check_dir("front_red_outer", "Red", lambda c: 0.5 < c[1] < 3.2 and c[2] > 2.01, axis=2, sign=1.0)
    check_dir("back_red_outer", "Red", lambda c: 0.5 < c[1] < 2.2 and c[2] < -2.01, axis=2, sign=-1.0)
    check_dir("intact_roof_up", "Roof", lambda c: c[1] > 2.45 and c[0] < 0.25, axis=1, sign=1.0)
    check_dir("interior_floor_up", "Wood", lambda c: abs(c[1] - 0.24) < 0.02 and abs(c[0]) < 2.0 and abs(c[2]) < 1.7, axis=1, sign=1.0)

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


def render_preview(shed_obj: bpy.types.Object) -> str:
    """Render side-by-side Cycles preview:
    Left: Front-Right 3/4 (open doorless bay, workbench, caved-in roof corner,
          4 deg lean, grounded apron with fallen door planks, crate & barrel).
    Right: Back-Left 3/4 (sloped single-pitch roof, patched red/wood siding,
          missing-board stud gaps, broken side window, buried stone foundation).
    """
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    placements = [
        (shed_obj, -4.5, -34.0, "shed_front34"),
        (shed_obj, 4.5, 146.0, "shed_back34"),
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

    # Translucent prairie stubble ground plane at Z = 0.0 m so buried -1.20 m
    # fieldstone foundation & -0.35 m apron skirt read clearly!
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (20.0, 10.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("PrairieDatum", (0.52, 0.44, 0.24, 1.0), alpha=0.44))
    created.append(gplane)

    # Crisp white Z = 0 datum line along front edge
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -4.95, 0.0))
    dline = bpy.context.active_object
    dline.scale = (20.0, 0.045, 0.045)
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

    # Cool sky fill from front-right so interior workbench & roof rafters stay legible
    bpy.ops.object.light_add(type="AREA", location=(8.0, -16.0, 6.5))
    fill = bpy.context.active_object
    fill.data.energy = 520.0
    fill.data.size = 14.0
    fill.data.color = (0.84, 0.91, 1.0)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.12
    height = span.z * 1.34
    visible_h = width * scene.render.resolution_y / scene.render.resolution_x
    if visible_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 120.0
    _aim_camera(
        cam,
        centre + Vector((0.0, -(span.y * 0.5 + 24.0), span.z * 0.96)),
        centre + Vector((0.0, 0.0, 0.15)),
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
        "Red": make_material("Red", tex_paths["red"]),
        "Roof": make_material("Roof", tex_paths["roof"]),
    }

    shed = build_abandoned_shed(mats)
    gltf_path = export_gltf(shed, ASSET_ID)
    info = verify_gltf(gltf_path, ASSET_ID)

    print(
        f"VERIFIED {ASSET_ID}: tris={info['triangles']} mats={info['material_count']} "
        f"above_ground_m={info['above_ground_m']} aabb_min={info['aabb_min_m']} "
        f"aabb_size={info['aabb_size_m']} footprint_r={info['footprint_radius_m']} "
        f"c0=[{info['c0_min']}, {info['c0_max']}]"
    )
    for s in info["surfaces"]:
        print(f"  surface {s['material']}: {s['triangles']} tris")

    preview_path = render_preview(shed)
    print(f"PREVIEW: {preview_path}")
    print("PP_ABANDONED_SHED_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
