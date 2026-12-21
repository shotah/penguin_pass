# SPDX-License-Identifier: CC0-1.0
"""Alpine road props for Penguin Pass: segment arches and roadside markers.

Authors four rigid, handcrafted alpine props in Blender so Rust can load real
glTFs from Catalog instead of primitive box builders:

1. `pp_milestone.gltf` — European alpine kilometre stone milestone bollard
   (Z = -0.55..+1.18 m, ground contact at Z = 0.0 m).
2. `pp_delineator.gltf` — European alpine roadside guide/snow delineator post
   (Z = -0.50..+0.90 m, ground contact at Z = 0.0 m).
3. `pp_segment_arch.gltf` — Alpine climb/sprint start gantry spanning a 6.0 m
   road (clear stone-to-stone width >= 6.9 m, buried stone footings down to
   Z = -2.40 m, dark framed signboard for Label3D at Y_gltf = 4.62 m,
   Z_gltf = +-0.20 m).
4. `pp_finish_arch.gltf` — Matching alpine segment finish gantry with a 12x2
   staggered chequered banner and celebratory triangular race pennants.

All four props intentionally extend below Blender Z = 0 (glTF Y = 0) so they
never float on sloped road shoulders or hillside switchbacks. Rows in
`godot/assets/manifests/road.json` therefore record `origin_at_base: false` and
`lift_m: 0.0`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_road_props.py"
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

# ---------------------------------------------------------------------------
# Palette (sRGB, aligned with docs/art-direction.md and docs/ui.md)
# Darks stay >= 0.18 sRGB luminance so matte lighting never crushes to black.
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


# Rich matte dark slate `ink` (strictly >= 0.18 sRGB luma; reads as deep #1C2536 ink
# under Godot's specular-disabled matte lighting without clipping to void).
COL_INK = hex_srgb(0x28354A)        # 0.204 sRGB luma
COL_INK_SHADE = hex_srgb(0x243044)  # 0.184 sRGB luma (>= 0.18 floor)
COL_IRON = hex_srgb(0x313B4D)       # forged alpine iron hardware
COL_SNOW = hex_srgb(0xF4F8FF)       # crisp snow white (x 0.95 paint tex -> ~0.91)
COL_OFFWHITE = hex_srgb(0xE3E9F0)   # alpine delineator matte off-white
COL_POST_BOOT = hex_srgb(0x384354)  # grounded verge boot on delineator
COL_SUN = hex_srgb(0xFFD166)        # Penguin Pass sun gold
COL_EMBER = hex_srgb(0xF08A4B)      # Penguin Pass ember orange

# Material slot indices (per-object lists only append used materials)
MAT_STONE = 0
MAT_TIMBER = 1
MAT_PAINT = 2

# Ashlar stone block dimensions for world-aligned UVs (4x4 courses on 512px)
STONE_BLOCK_W = 0.44
STONE_BLOCK_H = 0.26

# Shared gantry dimensions (Blender coordinates: X across road, Y depth, Z up)
ARCH_POST_X = 3.90           # Centred at X = +-3.90 m
ARCH_FOOT_Z0 = -2.40         # Buried 2.40 m below road datum
ARCH_FOOT_Z1 = 0.62          # Top of battered stone plinth shaft
ARCH_CAP_Z1 = 0.75           # Top of beveled stone plinth capstone
ARCH_POST_Z1 = 5.10          # Top of main oak upright column
ARCH_SIGN_Z0 = 4.10          # Signboard fascia outer bottom
ARCH_SIGN_Z1 = 5.15          # Signboard fascia outer top
ARCH_SIGN_Y = 0.16           # Signboard front/back face at Y = +-0.16 m
ARCH_SIGN_INNER_Z0 = 4.18    # Clear dark ink panel bottom
ARCH_SIGN_INNER_Z1 = 5.06    # Clear dark ink panel top
ARCH_LABEL_Y_GLTF = 4.62     # Exact vertical centre of dark ink panel
ARCH_LABEL_Z_GLTF = 0.20     # 4 cm proud of Y = +-0.16 m signboard face


# ---------------------------------------------------------------------------
# Deterministic periodic noise & 512x512 painterly matte textures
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
    lums = []
    for y in range(size):
        v = y / size
        for x in range(size):
            u = x / size
            r, g, b = pixel_fn(u, v)
            r, g, b = clamp01(r), clamp01(g), clamp01(b)
            i = (y * size + x) * 4
            buf[i : i + 4] = (r, g, b, 1.0)
            if (x & 7) == 0 and (y & 7) == 0:
                lums.append(srgb_lum((r, g, b)))
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, filename)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(
        f"wrote {path} (luma min={min(lums):.3f} avg={sum(lums)/len(lums):.3f} max={max(lums):.3f})"
    )
    return path


def generate_textures() -> dict[str, str]:
    """Generate three 512x512 seamless matte painterly textures."""
    # 1) road_props_stone.png: hand-dressed cool alpine granite ashlar (#7E868C family)
    # 4 staggered courses with varied block lengths, organic mortar edges, and soft
    # painterly chisel variation (matching concept-valley-village.jpg).
    base_stone = hex_srgb(0x838C93)
    # Irregular hand-dressed block dividers per course (seamless periodic in [0..1])
    row_cuts = (
        (0.00, 0.28, 0.52, 0.79, 1.00),
        (0.00, 0.21, 0.49, 0.72, 1.00),
        (0.00, 0.31, 0.58, 0.84, 1.00),
        (0.00, 0.18, 0.44, 0.75, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        # Subtle organic hand-dressed stone course wobble (periodic)
        wob_v = (_fbm(u, v, 4, 4, 2, 3.1) - 0.5) * 0.018
        wob_u = (_fbm(u, v, 4, 4, 2, 7.9) - 0.5) * 0.014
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
        bw = max(0.05, u1 - u0)
        u_loc = (uu - u0) / bw

        h_blk = _hash2(col, row, 1.7)
        h_tint = _hash2(col + 17, row + 9, 2.9)
        h_warm = _hash2(col + 31, row + 13, 6.1)

        # Distinct per-stone value & subtle warm/cool alpine granite mineral shift
        tone = 0.86 + 0.26 * h_blk
        cool = (h_tint - 0.5) * 0.045
        warm = (h_warm - 0.5) * 0.030

        # Broad painterly chisel plane shading (zero high-frequency photo grit)
        n_broad = _fbm(u, v, 5, 5, 3, 5.2)
        n_facet = _fbm(u, v, 10, 10, 2, 11.4)
        grain = 0.91 + 0.13 * n_broad + 0.05 * (n_facet - 0.5)

        # Soft sunlit top-edge bevel & cool underside within each dressed stone
        bevel = 1.0 + 0.07 * clamp01((v_loc - 0.80) / 0.14) - 0.07 * clamp01((0.16 - v_loc) / 0.12)

        # Recessed cool alpine mortar joint
        edge_v = min(v_loc, 1.0 - v_loc)
        edge_u = min(uu - u0, u1 - uu) * rows  # normalize to course height scale
        mortar_w = 0.055
        m_v = clamp01(edge_v / mortar_w)
        m_u = clamp01(edge_u / mortar_w)
        m_fac = min(m_v, m_u)
        m_smooth = m_fac * m_fac * (3.0 - 2.0 * m_fac)

        sr = (base_stone[0] + warm - cool * 0.4) * tone * grain * bevel
        sg = (base_stone[1] + warm * 0.4) * tone * grain * bevel
        sb = (base_stone[2] + cool - warm * 0.3) * tone * grain * bevel

        mr, mg, mb = 0.34, 0.38, 0.43
        r = mr + (sr - mr) * m_smooth
        g = mg + (sg - mg) * m_smooth
        b = mb + (sb - mb) * m_smooth
        return (r, g, b)

    # 2) road_props_timber.png: smooth painterly alpine oak (#A26A3D base; x AO -> #8A5C38..#A86A3D)
    # Organic stretched lengthwise wood grain along V, 4 heartwood boards across U (zero corduroy stripes).
    base_oak = hex_srgb(0xA46C3E)

    def timber_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 4
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 3, 4.7)
        h2 = _hash2(plank + 11, 7, 8.9)

        tone = 0.91 + 0.17 * h1
        warm = (h2 - 0.5) * 0.035

        # Organic stretched lengthwise wood grain (low-frequency painterly bands, no regular sine stripes)
        u_warp = (u + (_fbm(u, v, 4, 2, 2, 14.3) - 0.5) * 0.04) % 1.0
        fib_broad = _fbm(u_warp, v, 10, 2, 3, 19.1)
        fib_fine = _fbm(u_warp, v, 24, 4, 2, 27.5)
        grain = 0.88 + 0.17 * fib_broad + 0.06 * (fib_fine - 0.5)

        # Gentle chamfered plank joint (never a stark black bar)
        edge = min(u_loc, 1.0 - u_loc)
        seam = 0.78 + 0.22 * clamp01(edge / 0.05)

        # Soft periodic tonal variation along beam length
        weather = 0.95 + 0.05 * math.sin(v * 2.0 * math.pi + h1 * 4.0)

        scale = tone * grain * seam * weather
        r = (base_oak[0] + warm) * scale
        g = (base_oak[1] + warm * 0.45) * scale
        b = (base_oak[2] - warm * 0.30) * scale
        return (r, g, b)

    # 3) road_props_paint.png: neutral matte painterly plaster/enamel (~0.955 sRGB)
    # Preserves exact art-direction.md / ui.md vertex colours with soft matte grain.
    def paint_px(u: float, v: float) -> tuple[float, float, float]:
        n1 = _fbm(u, v, 6, 6, 3, 31.3)
        n2 = _fbm(u, v, 16, 8, 2, 47.9)
        brush = 0.925 + 0.048 * n1 + 0.024 * n2
        # Tiny cool/warm painterly paper tooth
        r = brush + 0.004 * (n1 - 0.5)
        g = brush
        b = brush + 0.006 * (0.5 - n1)
        return (r, g, b)

    return {
        "stone": _paint_png("road_props_stone.png", 512, stone_px),
        "timber": _paint_png("road_props_timber.png", 512, timber_px),
        "paint": _paint_png("road_props_paint.png", 512, paint_px),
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


def _stone_monolith_uv(p: Vector, n: Vector) -> tuple[float, float]:
    """Map carved monolithic granite (pp_milestone) cleanly inside one dressed
    granite stone cell of road_props_stone.png so no mortar brick seams wrap
    across a solid carved kilometre stone."""
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        s, t = p.x, p.y
    elif ay >= ax:
        s, t = p.x, p.z
    else:
        s, t = p.y, p.z
    # Stay strictly inside the clean interior of row 0, col 0 (u in 0.05..0.23, v in 0.05..0.20)
    u = 0.14 + clamp01(0.5 + s * 0.45) * 0.12 - 0.06
    v = 0.06 + clamp01((t + 0.55) / 1.75) * 0.13
    return (u, v)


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


def _paint_uv(p: Vector, n: Vector) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x * 0.75, p.y * 0.75)
    if ay >= ax:
        return (p.x * 0.75, p.z * 0.75)
    return (p.y * 0.75, p.z * 0.75)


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
    if exp.length < 1e-8:
        exp = Vector((0.0, 0.0, 1.0))
    else:
        exp = exp.normalized()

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
        elif uv_mode == "monolith":
            loop[uv_layer].uv = _stone_monolith_uv(p, n)
        elif uv_mode == "timber":
            loop[uv_layer].uv = _timber_uv(p, n, grain_axis)
        elif uv_mode == "paint":
            loop[uv_layer].uv = _paint_uv(p, n)
        else:
            if material == MAT_STONE:
                loop[uv_layer].uv = _stone_uv(p, n)
            elif material == MAT_TIMBER:
                loop[uv_layer].uv = _timber_uv(p, n, grain_axis)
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
    col_side_tint: float = 1.0,
    uv_mode: str = "auto",
    grain_axis: str = "auto",
    skip_bottom: bool = False,
    skip_top: bool = False,
) -> None:
    """Outward-wound axis-aligned box with vertical colour/AO gradient."""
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

    sb = (
        clamp01(col_bot[0] * col_side_tint),
        clamp01(col_bot[1] * col_side_tint),
        clamp01(col_bot[2] * col_side_tint),
        1.0,
    )
    st = (
        clamp01(col_top[0] * col_side_tint),
        clamp01(col_top[1] * col_side_tint),
        clamp01(col_top[2] * col_side_tint),
        1.0,
    )

    faces = [
        ((c000, c100, c101, c001), Vector((0, -1, 0)), [sb, sb, st, st]),
        ((c100, c110, c111, c101), Vector((1, 0, 0)), [sb, sb, st, st]),
        ((c110, c010, c011, c111), Vector((0, 1, 0)), [sb, sb, st, st]),
        ((c010, c000, c001, c011), Vector((-1, 0, 0)), [sb, sb, st, st]),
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
    uv_mode: str = "auto",
    grain_axis: str = "z",
    cap_bottom: bool = True,
    cap_top: bool = True,
) -> None:
    """Outward-wound 4-sided tapered frustum / beveled stone plinth or cap."""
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
        out_hint = (mid - centre)
        out_hint.z = 0.0
        n_real = _face_normal(list(quad))
        if n_real.dot(out_hint) < 0.0:
            n_real = -n_real
        add_face(
            bm, uv_layer, col_layer, quad, n_real, material,
            colors=[col_bot, col_bot, col_top, col_top],
            uv_mode=uv_mode, grain_axis=grain_axis,
        )
    if cap_top:
        add_face(
            bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), Vector((0, 0, 1)),
            material, colors=[col_top] * 4, uv_mode=uv_mode, grain_axis=grain_axis,
        )
    if cap_bottom:
        add_face(
            bm, uv_layer, col_layer, (b[0], b[3], b[2], b[1]), Vector((0, 0, -1)),
            material, colors=[col_bot] * 4, uv_mode=uv_mode, grain_axis=grain_axis,
        )


def chamfer_ring_pts(
    cx: float,
    cy: float,
    hx: float,
    hy: float,
    chamfer: float,
    z_fn,
) -> list[Vector]:
    """8-vertex CCW chamfered rectangle ring with optional per-point Z(x, y)."""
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
    return [Vector((x, y, z_fn(x, y) if callable(z_fn) else z_fn)) for x, y in raw]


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
    """Connect two CCW rings of equal vertex count with outward-facing quads."""
    n_pts = len(ring0)
    z_mid = 0.5 * (sum(p.z for p in ring0) + sum(p.z for p in ring1)) / n_pts
    centre = Vector((cx, cy, z_mid))
    for i in range(n_pts):
        j = (i + 1) % n_pts
        quad = (ring0[i], ring0[j], ring1[j], ring1[i])
        mid = (ring0[i] + ring0[j] + ring1[j] + ring1[i]) * 0.25
        # Determine outward direction (horizontal radial + vertical ledge direction)
        radial = Vector((mid.x - centre.x, mid.y - centre.y, 0.0))
        e1 = ring0[j] - ring0[i]
        e2 = ring1[i] - ring0[i]
        cand = e1.cross(e2)
        if cand.length < 1e-8:
            continue
        cand.normalize()
        # For nearly horizontal step rings, use sign of radius delta (inward step faces +Z)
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
    """Fan-triangulate cap of a convex CCW ring, wound strictly outward."""
    pts = list(ring) if up else list(reversed(ring))
    exp = Vector((0.0, 0.0, 1.0 if up else -1.0))
    for i in range(1, len(pts) - 1):
        add_face(
            bm, uv_layer, col_layer, (pts[0], pts[i], pts[i + 1]), exp,
            material, colors=[col, col, col], uv_mode=uv_mode, grain_axis=grain_axis,
        )


def add_oriented_beam(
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
) -> None:
    """Solid rectangular diagonal timber beam from p0 to p1 in the X-Z plane."""
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    d = axis / length
    # Perpendicular in X-Z plane
    perp = Vector((-d.z, 0.0, d.x)).normalized() * (width_in_plane * 0.5)
    hy = Vector((0.0, thickness_y * 0.5, 0.0))

    b = [
        p0 - perp - hy,
        p0 + perp - hy,
        p0 + perp + hy,
        p0 - perp + hy,
    ]
    t = [
        p1 - perp - hy,
        p1 + perp - hy,
        p1 + perp + hy,
        p1 - perp + hy,
    ]
    centre = (p0 + p1) * 0.5

    def beam_uv(p: Vector, _n: Vector) -> tuple[float, float]:
        rel = p - p0
        along = rel.dot(d)
        across = rel.dot(perp.normalized()) + rel.y
        return (across / 0.80, along / 1.45)

    for i in range(4):
        j = (i + 1) % 4
        quad = (b[i], b[j], t[j], t[i])
        mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
        out_hint = mid - centre
        out_hint -= d * out_hint.dot(d)
        uvs = [beam_uv(pt, out_hint) for pt in quad]
        add_face(
            bm, uv_layer, col_layer, quad, out_hint, material,
            colors=[col0, col0, col1, col1],
            uv_mode=uv_mode, explicit_uvs=uvs,
        )
    # End caps
    add_face(
        bm, uv_layer, col_layer, (b[0], b[3], b[2], b[1]), -d, material,
        colors=[col0] * 4, uv_mode=uv_mode,
    )
    add_face(
        bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), d, material,
        colors=[col1] * 4, uv_mode=uv_mode,
    )


# ---------------------------------------------------------------------------
# 1) pp_milestone — European alpine kilometre stone milestone bollard
# ---------------------------------------------------------------------------


def build_milestone(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    """Chamfered granite milestone bollard with buried root, recessed sun-gold
    collar band, and beveled dark ink capstone (Z = -0.55..+1.18 m)."""
    mesh = bpy.data.meshes.new("pp_milestone")
    obj = bpy.data.objects.new("pp_milestone", mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mats["Stone"])  # slot 0
    obj.data.materials.append(mats["Paint"])  # slot 1

    m_stone = 0
    m_paint = 1

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Stacked 8-sided chamfered rings: (z, hx, hy, chamfer)
    r_root_bot = chamfer_ring_pts(0.0, 0.0, 0.165, 0.135, 0.032, -0.55)
    r_root_top = chamfer_ring_pts(0.0, 0.0, 0.145, 0.115, 0.030, 0.00)
    r_plinth_mid = chamfer_ring_pts(0.0, 0.0, 0.142, 0.112, 0.030, 0.10)
    r_shaft_bot = chamfer_ring_pts(0.0, 0.0, 0.122, 0.094, 0.026, 0.14)
    r_shaft_top = chamfer_ring_pts(0.0, 0.0, 0.102, 0.078, 0.024, 0.85)

    # Recessed sun-gold collar band (Z = 0.86..0.99 m) inset 6 mm cleanly
    r_band_in0 = chamfer_ring_pts(0.0, 0.0, 0.095, 0.071, 0.022, 0.86)
    r_band_in1 = chamfer_ring_pts(0.0, 0.0, 0.094, 0.070, 0.022, 0.99)
    r_neck_bot = chamfer_ring_pts(0.0, 0.0, 0.103, 0.079, 0.024, 1.00)
    r_neck_top = chamfer_ring_pts(0.0, 0.0, 0.101, 0.077, 0.024, 1.05)

    # Beveled dark ink capstone (Z = 1.05..1.18 m)
    r_cap_eave0 = chamfer_ring_pts(0.0, 0.0, 0.114, 0.088, 0.026, 1.05)
    r_cap_eave1 = chamfer_ring_pts(0.0, 0.0, 0.114, 0.088, 0.026, 1.105)
    r_cap_crown = chamfer_ring_pts(0.0, 0.0, 0.068, 0.048, 0.016, 1.18)

    c_root = (0.74, 0.74, 0.76, 1.0)
    c_base = (0.86, 0.87, 0.89, 1.0)
    c_shaft0 = (0.93, 0.94, 0.95, 1.0)
    c_shaft1 = (1.00, 1.00, 1.00, 1.0)
    c_sun_b = rgba(COL_SUN, 0.94)
    c_sun_t = rgba(COL_SUN, 1.00)
    c_ink_b = rgba(COL_INK_SHADE, 1.0)
    c_ink_t = rgba(COL_INK, 1.08)

    # Bottom root cap + buried root shaft (carved monolithic granite UVs)
    add_ring_cap(bm, uv, col, r_root_bot, False, m_stone, c_root, uv_mode="monolith")
    add_loft_ring(bm, uv, col, r_root_bot, r_root_top, 0.0, 0.0, m_stone, c_root, c_base, "monolith")

    # Above-ground stepped plinth & tapered granite shaft
    add_loft_ring(bm, uv, col, r_root_top, r_plinth_mid, 0.0, 0.0, m_stone, c_base, c_shaft0, "monolith")
    add_loft_ring(bm, uv, col, r_plinth_mid, r_shaft_bot, 0.0, 0.0, m_stone, c_shaft0, c_shaft1, "monolith")
    add_loft_ring(bm, uv, col, r_shaft_bot, r_shaft_top, 0.0, 0.0, m_stone, c_shaft0, c_shaft1, "monolith")

    # Crisp recess bevel into sun-gold collar band
    add_loft_ring(bm, uv, col, r_shaft_top, r_band_in0, 0.0, 0.0, m_stone, c_shaft0, c_base, "monolith")
    add_loft_ring(bm, uv, col, r_band_in0, r_band_in1, 0.0, 0.0, m_paint, c_sun_b, c_sun_t, "paint")
    add_loft_ring(bm, uv, col, r_band_in1, r_neck_bot, 0.0, 0.0, m_stone, c_base, c_shaft0, "monolith")
    add_loft_ring(bm, uv, col, r_neck_bot, r_neck_top, 0.0, 0.0, m_stone, c_shaft0, c_shaft1, "monolith")

    # Overhanging beveled dark ink capstone
    add_loft_ring(bm, uv, col, r_neck_top, r_cap_eave0, 0.0, 0.0, m_paint, c_ink_b, c_ink_b, "paint")
    add_loft_ring(bm, uv, col, r_cap_eave0, r_cap_eave1, 0.0, 0.0, m_paint, c_ink_b, c_ink_t, "paint")
    add_loft_ring(bm, uv, col, r_cap_eave1, r_cap_crown, 0.0, 0.0, m_paint, c_ink_t, c_ink_t, "paint")
    add_ring_cap(bm, uv, col, r_cap_crown, True, m_paint, c_ink_t, uv_mode="paint")

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# 2) pp_delineator — Classic European alpine guide / snow delineator post
# ---------------------------------------------------------------------------


def build_delineator(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    """Faceted matte off-white alpine delineator post with buried root footing,
    slanted snow-shedding top bevel, dark ink upper band, and ember reflector
    insets on both front and back faces (Z = -0.50..+0.90 m)."""
    mesh = bpy.data.meshes.new("pp_delineator")
    obj = bpy.data.objects.new("pp_delineator", mesh)
    bpy.context.collection.objects.link(obj)
    # Single Paint material -> single draw call when scattered along the road!
    obj.data.materials.append(mats["Paint"])  # slot 0
    m_paint = 0

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Faceted 6-sided alpine guide-post cross-section (crisp chamfered lozenge)
    def post_ring(hx: float, hy: float, z_fn) -> list[Vector]:
        # Classic 6-sided faceted post: flat front/back faces for crisp reflectors,
        # angled side bevels that catch alpine sunlight cleanly.
        raw = [
            (-hx * 0.72, -hy),
            (hx * 0.72, -hy),
            (hx, 0.0),
            (hx * 0.72, hy),
            (-hx * 0.72, hy),
            (-hx, 0.0),
        ]
        return [Vector((x, y, z_fn(x, y) if callable(z_fn) else z_fn)) for x, y in raw]

    # Gentle alpine slant across X for the upper band and top bevel
    # Peak at X = +0.056 hits exact Z = 0.900 m; lower side at X = -0.056 sits at Z = 0.848 m.
    slant_slope = 0.464  # ~25 deg classic European Leitpfosten roof slant

    def z_slanted(z_centre: float):
        return lambda x, _y: z_centre + slant_slope * x

    hx_post = 0.056  # 0.112 m wide
    hy_post = 0.041  # 0.082 m deep

    r_root_bot = post_ring(0.064, 0.048, -0.50)
    r_ground = post_ring(0.058, 0.043, 0.00)
    r_boot_top = post_ring(hx_post, hy_post, 0.06)
    r_band_bot = post_ring(hx_post, hy_post, z_slanted(0.605))
    r_band_top = post_ring(hx_post, hy_post, z_slanted(0.790))
    r_crown_top = post_ring(hx_post, hy_post, z_slanted(0.874))

    c_root = rgba(COL_POST_BOOT, 0.85)
    c_boot = rgba(COL_POST_BOOT, 1.00)
    c_white_b = rgba(COL_OFFWHITE, 0.93)
    c_white_t = rgba(COL_OFFWHITE, 1.00)
    c_ink_b = rgba(COL_INK_SHADE, 1.00)
    c_ink_t = rgba(COL_INK, 1.06)
    c_ember_b = rgba(COL_EMBER, 0.95)
    c_ember_t = rgba(COL_EMBER, 1.02)

    # Buried root footing (Z = -0.50..0.00 m) + ground-splash boot (0.00..0.06 m)
    add_ring_cap(bm, uv, col, r_root_bot, False, m_paint, c_root, uv_mode="paint")
    add_loft_ring(bm, uv, col, r_root_bot, r_ground, 0.0, 0.0, m_paint, c_root, c_boot, "paint")
    add_loft_ring(bm, uv, col, r_ground, r_boot_top, 0.0, 0.0, m_paint, c_boot, c_boot, "paint")

    # Main matte off-white post body
    add_loft_ring(bm, uv, col, r_boot_top, r_band_bot, 0.0, 0.0, m_paint, c_white_b, c_white_t, "paint")

    # Slanted dark ink upper collar band
    add_loft_ring(bm, uv, col, r_band_bot, r_band_top, 0.0, 0.0, m_paint, c_ink_b, c_ink_t, "paint")

    # Upper matte off-white crown with slanted snow-shedding top bevel
    add_loft_ring(bm, uv, col, r_band_top, r_crown_top, 0.0, 0.0, m_paint, c_white_b, c_white_t, "paint")
    add_ring_cap(bm, uv, col, r_crown_top, True, m_paint, c_white_t, uv_mode="paint")

    # Crisp ember-orange reflector inset blocks on both front (-Y) and back (+Y)
    # Embedded 4 mm into the dark band and proud 7 mm so they catch sunlight cleanly.
    ref_hx = 0.032
    ref_z0 = 0.642
    ref_z1 = 0.752
    for sign in (-1.0, 1.0):
        y_in = sign * (hy_post - 0.004)
        y_out = sign * (hy_post + 0.007)
        ya, yb = (y_in, y_out) if sign > 0 else (y_out, y_in)
        add_box(
            bm, uv, col,
            -ref_hx, ref_hx, ya, yb, ref_z0, ref_z1,
            m_paint, col_bot=c_ember_b, col_top=c_ember_t, uv_mode="paint",
        )

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# Shared alpine gantry substructure (used by pp_segment_arch & pp_finish_arch)
# ---------------------------------------------------------------------------


def _add_gantry_substructure(
    bm: bmesh.types.BMesh,
    uv,
    col,
    m_stone: int,
    m_timber: int,
    m_paint: int,
) -> None:
    """Grounded battered dressed-stone plinths (Z = -2.40..+0.75 m at X = +-3.90 m),
    forged-iron base shoes & collars, heavy chamfered warm-oak uprights to
    Z = 5.10 m with peaked timber finial caps, and 45-degree timber knee braces."""
    c_st_root = (0.76, 0.77, 0.80, 1.0)
    c_st_mid = (0.90, 0.91, 0.93, 1.0)
    c_st_top = (0.98, 0.98, 0.99, 1.0)
    c_st_cap = (1.00, 1.00, 1.00, 1.0)

    c_iron_b = rgba(COL_IRON, 0.92)
    c_iron_t = rgba(COL_IRON, 1.04)

    c_oak_b = (0.86, 0.84, 0.82, 1.0)
    c_oak_m = (0.95, 0.94, 0.92, 1.0)
    c_oak_t = (1.00, 0.99, 0.97, 1.0)

    for side in (-1.0, 1.0):
        px = side * ARCH_POST_X  # +-3.90 m

        # 1) Deep buried chamfered battered stone foundation (Z = -2.40..+0.62 m)
        # Inner edge at Z = 0.00 is |X| = 3.90 - 0.44 = 3.46 m -> 6.92 m clear!
        r_f0 = chamfer_ring_pts(px, 0.0, 0.55, 0.52, 0.075, ARCH_FOOT_Z0)
        r_f1 = chamfer_ring_pts(px, 0.0, 0.44, 0.41, 0.065, 0.00)
        r_f2 = chamfer_ring_pts(px, 0.0, 0.41, 0.38, 0.060, 0.06)
        r_f3 = chamfer_ring_pts(px, 0.0, 0.37, 0.34, 0.055, ARCH_FOOT_Z1)
        add_ring_cap(bm, uv, col, r_f0, False, m_stone, c_st_root, uv_mode="stone")
        add_loft_ring(bm, uv, col, r_f0, r_f1, px, 0.0, m_stone, c_st_root, c_st_mid, "stone")
        add_loft_ring(bm, uv, col, r_f1, r_f2, px, 0.0, m_stone, c_st_mid, c_st_top, "stone")
        add_loft_ring(bm, uv, col, r_f2, r_f3, px, 0.0, m_stone, c_st_mid, c_st_top, "stone")

        # Overhanging chamfered & beveled stone plinth capstone (Z = 0.62..0.75 m)
        # Inner overhang edge at |X| = 3.90 - 0.43 = 3.47 m -> 6.94 m clear (>= 6.7 m!)
        r_c0 = chamfer_ring_pts(px, 0.0, 0.43, 0.40, 0.065, ARCH_FOOT_Z1)
        r_c1 = chamfer_ring_pts(px, 0.0, 0.43, 0.40, 0.065, ARCH_FOOT_Z1 + 0.065)
        r_c2 = chamfer_ring_pts(px, 0.0, 0.31, 0.29, 0.048, ARCH_CAP_Z1)
        add_loft_ring(bm, uv, col, r_f3, r_c0, px, 0.0, m_stone, c_st_root, c_st_mid, "stone")
        add_loft_ring(bm, uv, col, r_c0, r_c1, px, 0.0, m_stone, c_st_mid, c_st_cap, "stone")
        add_loft_ring(bm, uv, col, r_c1, r_c2, px, 0.0, m_stone, c_st_top, c_st_cap, "stone")
        add_ring_cap(bm, uv, col, r_c2, True, m_stone, c_st_cap, uv_mode="stone")

        # 2) Forged dark-iron base plate & flanged shoe collar (Z = 0.75..1.06 m)
        add_box(
            bm, uv, col,
            px - 0.24, px + 0.24, -0.24, 0.24,
            ARCH_CAP_Z1, ARCH_CAP_Z1 + 0.055,
            m_paint, col_bot=c_iron_b, col_top=c_iron_t, uv_mode="paint",
        )
        add_box(
            bm, uv, col,
            px - 0.195, px + 0.195, -0.195, 0.195,
            ARCH_CAP_Z1 + 0.055, ARCH_CAP_Z1 + 0.30,
            m_paint, col_bot=c_iron_b, col_top=c_iron_t, uv_mode="paint",
        )

        # 3) Heavy square chamfered warm-oak upright column (Z = 0.75..5.10 m)
        # 0.34 m x 0.34 m with crisp 2.5 cm chamfered corners for graphic facets
        r_post_b = chamfer_ring_pts(px, 0.0, 0.17, 0.17, 0.025, ARCH_CAP_Z1 + 0.29)
        r_post_t = chamfer_ring_pts(px, 0.0, 0.17, 0.17, 0.025, ARCH_POST_Z1)
        add_loft_ring(bm, uv, col, r_post_b, r_post_t, px, 0.0, m_timber, c_oak_b, c_oak_t, "timber", "z")
        add_ring_cap(bm, uv, col, r_post_t, True, m_timber, c_oak_t, uv_mode="timber", grain_axis="z")

        # Iron tie-collar straps at lower brace socket (Z = 2.86..2.98) and girder seat (Z = 3.86..3.98)
        for cz0, cz1 in ((2.86, 2.98), (3.86, 3.98)):
            add_box(
                bm, uv, col,
                px - 0.192, px + 0.192, -0.192, 0.192,
                cz0, cz1,
                m_paint, col_bot=c_iron_b, col_top=c_iron_t, uv_mode="paint",
            )

        # 4) Stepped timber neck moulding + peaked 4-sided finial cap (Z = 5.10..5.46 m)
        add_box(
            bm, uv, col,
            px - 0.20, px + 0.20, -0.20, 0.20,
            ARCH_POST_Z1, ARCH_POST_Z1 + 0.08,
            m_timber, col_bot=c_oak_b, col_top=c_oak_m, uv_mode="timber", grain_axis="x",
        )
        # Overhanging eave skirt of finial cap
        add_box(
            bm, uv, col,
            px - 0.23, px + 0.23, -0.23, 0.23,
            ARCH_POST_Z1 + 0.08, ARCH_POST_Z1 + 0.15,
            m_timber, col_bot=c_oak_m, col_top=c_oak_t, uv_mode="timber", grain_axis="x",
            skip_top=True,
        )
        # Peaked pyramid cap (clean flat 0.06 m crest)
        add_frustum(
            bm, uv, col, px, 0.0,
            ARCH_POST_Z1 + 0.15, ARCH_POST_Z1 + 0.36,
            0.23, 0.23, 0.035, 0.035,
            m_timber, c_oak_m, c_oak_t, uv_mode="timber", grain_axis="z",
            cap_bottom=False, cap_top=True,
        )

        # 5) 45-degree diagonal timber knee brace into underside of gantry beam
        # Runs from column inner face |X| = 3.74 at Z = 3.04 to beam |X| = 2.74 at Z = 4.04
        # (Exact 45 deg, tucked 3 cm into column & girder so joints are rock-solid!)
        p_col = Vector((side * 3.78, 0.0, 3.00))
        p_beam = Vector((side * 2.72, 0.0, 4.06))
        add_oriented_beam(
            bm, uv, col,
            p_col, p_beam,
            width_in_plane=0.20, thickness_y=0.22,
            material=m_timber, col0=c_oak_b, col1=c_oak_t, uv_mode="timber",
        )
        # Forged-iron gusset collar where the knee brace meets the lower girder beam
        gx = side * 2.74
        add_box(
            bm, uv, col,
            gx - 0.12, gx + 0.12, -0.23, 0.23,
            3.94, 4.16,
            m_paint, col_bot=c_iron_b, col_top=c_iron_t, uv_mode="paint",
        )


# ---------------------------------------------------------------------------
# 3) pp_segment_arch — Alpine Climb / Sprint Start Gantry
# ---------------------------------------------------------------------------


def build_segment_arch(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    """Handcrafted alpine Climb/Sprint Start Gantry with grounded stone plinths,
    warm oak uprights & 45-deg knee braces, framed dark ink signboard fascia
    (X = -3.70..+3.70 m, Z = 4.10..5.15 m, Y = +-0.16 m), upper sun/ember accent
    trim stripe, and subtle alpine gable crest."""
    mesh = bpy.data.meshes.new("pp_segment_arch")
    obj = bpy.data.objects.new("pp_segment_arch", mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mats["Stone"])   # slot 0
    obj.data.materials.append(mats["Timber"])  # slot 1
    obj.data.materials.append(mats["Paint"])   # slot 2

    m_stone, m_timber, m_paint = 0, 1, 2
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    _add_gantry_substructure(bm, uv, col, m_stone, m_timber, m_paint)

    c_oak_b = (0.86, 0.84, 0.82, 1.0)
    c_oak_m = (0.95, 0.94, 0.92, 1.0)
    c_oak_t = (1.00, 0.99, 0.97, 1.0)
    c_ink_b = rgba(COL_INK_SHADE, 1.00)
    c_ink_t = rgba(COL_INK, 1.04)
    c_sun_b = rgba(COL_SUN, 0.95)
    c_sun_t = rgba(COL_SUN, 1.00)
    c_ember_b = rgba(COL_EMBER, 0.95)
    c_ember_t = rgba(COL_EMBER, 1.00)

    # Lower warm-oak girder beam spanning cleanly into the uprights (X = +-3.80 m)
    # Protrudes to Y = +-0.22 m as a substantial architectural sill under the signboard.
    add_box(
        bm, uv, col,
        -3.80, 3.80, -0.22, 0.22,
        3.96, ARCH_SIGN_INNER_Z0,
        m_timber, col_bot=c_oak_b, col_top=c_oak_t, uv_mode="timber", grain_axis="x",
    )
    # Projecting mortised oak beam tails beyond outer post faces (chalet craftsmanship)
    for side in (-1.0, 1.0):
        xa, xb = (4.06, 4.22) if side > 0 else (-4.22, -4.06)
        add_box(
            bm, uv, col,
            xa, xb, -0.14, 0.14,
            3.98, 4.15,
            m_timber, col_bot=c_oak_b, col_top=c_oak_t, uv_mode="timber", grain_axis="x",
        )
        add_box(
            bm, uv, col,
            xa, xb, -0.14, 0.14,
            5.07, 5.23,
            m_timber, col_bot=c_oak_b, col_top=c_oak_t, uv_mode="timber", grain_axis="x",
        )

    # Recessed dark `ink` signboard panel:
    # Clear interior: X = -3.60..+3.60 m, Z = 4.18..5.06 m (height 0.88 m, centre Z = 4.62 m)
    # Front/back faces at EXACT Y = +-0.16 m (glTF Z = +-0.16 m) -> Label3D at Z = +-0.20 m!
    add_box(
        bm, uv, col,
        -3.70, 3.70, -ARCH_SIGN_Y, ARCH_SIGN_Y,
        ARCH_SIGN_INNER_Z0 - 0.01, ARCH_SIGN_INNER_Z1 + 0.01,
        m_paint, col_bot=c_ink_b, col_top=c_ink_t, uv_mode="paint",
    )

    # Vertical warm-oak end-stiles framing left/right ends of the signboard (X = +-3.58..+-3.74 m)
    for side in (-1.0, 1.0):
        xa, xb = (3.58, 3.76) if side > 0 else (-3.76, -3.58)
        add_box(
            bm, uv, col,
            xa, xb, -0.20, 0.20,
            ARCH_SIGN_INNER_Z0, ARCH_SIGN_INNER_Z1,
            m_timber, col_bot=c_oak_b, col_top=c_oak_m, uv_mode="timber", grain_axis="z",
        )

    # Upper warm-oak header beam (Z = 5.06..5.26 m, Y = +-0.23 m)
    add_box(
        bm, uv, col,
        -3.82, 3.82, -0.23, 0.23,
        ARCH_SIGN_INNER_Z1, 5.26,
        m_timber, col_bot=c_oak_b, col_top=c_oak_t, uv_mode="timber", grain_axis="x",
    )

    # Crisp dual-tone `sun` gold + `ember` orange alpine accent trim stripe along upper cornice
    # Embedded 4 mm into the oak header beam, proud 12 mm on both front (-Y) and back (+Y).
    for sign in (-1.0, 1.0):
        y_in = sign * 0.225
        y_out = sign * 0.246
        ya, yb = (y_in, y_out) if sign > 0 else (y_out, y_in)
        # Warm sun gold lower band (Z = 5.08..5.15 m)
        add_box(
            bm, uv, col,
            -3.72, 3.72, ya, yb,
            5.085, 5.155,
            m_paint, col_bot=c_sun_b, col_top=c_sun_t, uv_mode="paint",
        )
        # Ember orange upper fillet (Z = 5.155..5.215 m)
        add_box(
            bm, uv, col,
            -3.72, 3.72, ya, yb,
            5.155, 5.215,
            m_paint, col_bot=c_ember_b, col_top=c_ember_t, uv_mode="paint",
        )

    # Sheltering pitched timber rain-cap hood over the entire signboard (Z = 5.26..5.46 m)
    # Gives authentic Swiss/Austrian alpine chalet gateway silhouette!
    add_frustum(
        bm, uv, col, 0.0, 0.0,
        5.26, 5.44,
        3.86, 0.30, 3.78, 0.08,
        m_timber, c_oak_m, c_oak_t, uv_mode="timber", grain_axis="x",
        cap_bottom=True, cap_top=True,
    )

    # Subtle central alpine gable crest sitting cleanly atop the rain-cap hood
    # (echoing concept-valley-village.jpg peak, keeping the sun/ember trim unobstructed!)
    gx = 1.32
    gy = 0.22
    gz0 = 5.34
    gz_peak = 5.82
    g_pts_f = [Vector((-gx, -gy, gz0)), Vector((gx, -gy, gz0)), Vector((0.0, -gy, gz_peak))]
    g_pts_b = [Vector((gx, gy, gz0)), Vector((-gx, gy, gz0)), Vector((0.0, gy, gz_peak))]
    add_face(bm, uv, col, g_pts_f, (0, -1, 0), m_timber, [c_oak_m, c_oak_m, c_oak_t], "timber", "x")
    add_face(bm, uv, col, g_pts_b, (0, 1, 0), m_timber, [c_oak_m, c_oak_m, c_oak_t], "timber", "x")
    # Sloped pediment rafters (left and right slopes)
    add_face(
        bm, uv, col,
        (Vector((-gx, -gy, gz0)), Vector((0.0, -gy, gz_peak)), Vector((0.0, gy, gz_peak)), Vector((-gx, gy, gz0))),
        (-0.5, 0.0, 1.0), m_timber, [c_oak_m, c_oak_t, c_oak_t, c_oak_m], "timber", "x",
    )
    add_face(
        bm, uv, col,
        (Vector((gx, gy, gz0)), Vector((0.0, gy, gz_peak)), Vector((0.0, -gy, gz_peak)), Vector((gx, -gy, gz0))),
        (0.5, 0.0, 1.0), m_timber, [c_oak_m, c_oak_t, c_oak_t, c_oak_m], "timber", "x",
    )
    # Crisp overhanging gable bargeboard cap strips along left & right crest slopes
    add_oriented_beam(
        bm, uv, col,
        Vector((-gx - 0.08, 0.0, gz0 - 0.02)), Vector((0.03, 0.0, gz_peak + 0.05)),
        width_in_plane=0.10, thickness_y=0.54,
        material=m_timber, col0=c_oak_m, col1=c_oak_t, uv_mode="timber",
    )
    add_oriented_beam(
        bm, uv, col,
        Vector((gx + 0.08, 0.0, gz0 - 0.02)), Vector((-0.03, 0.0, gz_peak + 0.05)),
        width_in_plane=0.10, thickness_y=0.54,
        material=m_timber, col0=c_oak_m, col1=c_oak_t, uv_mode="timber",
    )
    # Small diamond `sun` gold pass-emblem medallion on front & back of the gable crest
    dz = 0.13
    dx = 0.18
    cz = 5.55
    for sign in (-1.0, 1.0):
        yf = sign * (gy + 0.018)
        yb = sign * (gy - 0.005)
        f_ring = [
            Vector((0.0, yf, cz - dz)),
            Vector((dx, yf, cz)),
            Vector((0.0, yf, cz + dz)),
            Vector((-dx, yf, cz)),
        ]
        b_ring = [
            Vector((0.0, yb, cz - dz)),
            Vector((dx, yb, cz)),
            Vector((0.0, yb, cz + dz)),
            Vector((-dx, yb, cz)),
        ]
        add_face(bm, uv, col, f_ring, (0, sign, 0), m_paint, [c_sun_b, c_sun_t, c_sun_t, c_sun_t], "paint")
        for i in range(4):
            j = (i + 1) % 4
            quad = (b_ring[i], b_ring[j], f_ring[j], f_ring[i])
            mid = (f_ring[i] + f_ring[j]) * 0.5
            out_n = Vector((mid.x, 0.0, mid.z - cz)).normalized()
            add_face(bm, uv, col, quad, out_n, m_paint, [c_sun_b] * 4, "paint")

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# 4) pp_finish_arch — Matching Alpine Segment Finish Gantry
# ---------------------------------------------------------------------------


def build_finish_arch(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    """Matching alpine Segment Finish Gantry with identical grounded stone
    plinths, oak uprights & 45-deg knee braces, a crisp 12x2 staggered chequered
    finish banner inside a warm oak frame (Z = 4.15..5.05 m), and celebratory
    triangular alpine race pennants (sun & ember) along the top rail."""
    mesh = bpy.data.meshes.new("pp_finish_arch")
    obj = bpy.data.objects.new("pp_finish_arch", mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mats["Stone"])   # slot 0
    obj.data.materials.append(mats["Timber"])  # slot 1
    obj.data.materials.append(mats["Paint"])   # slot 2

    m_stone, m_timber, m_paint = 0, 1, 2
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    _add_gantry_substructure(bm, uv, col, m_stone, m_timber, m_paint)

    c_oak_b = (0.86, 0.84, 0.82, 1.0)
    c_oak_m = (0.95, 0.94, 0.92, 1.0)
    c_oak_t = (1.00, 0.99, 0.97, 1.0)
    c_iron_b = rgba(COL_IRON, 0.92)
    c_iron_t = rgba(COL_IRON, 1.04)
    c_ink_b = rgba(COL_INK_SHADE, 1.00)
    c_ink_t = rgba(COL_INK, 1.04)
    c_snow_b = rgba(COL_SNOW, 0.95)
    c_snow_t = rgba(COL_SNOW, 1.00)
    c_sun_b = rgba(COL_SUN, 0.94)
    c_sun_t = rgba(COL_SUN, 1.00)
    c_ember_b = rgba(COL_EMBER, 0.94)
    c_ember_t = rgba(COL_EMBER, 1.00)

    # Warm oak timber frame around the chequered banner (Z = 4.15..5.05 m)
    ban_z0 = 4.15
    ban_z1 = 5.05
    ban_x0 = -3.60
    ban_x1 = 3.60

    # Lower oak girder beam (Z = 3.96..4.15 m, Y = +-0.21 m)
    add_box(
        bm, uv, col,
        -3.80, 3.80, -0.21, 0.21,
        3.96, ban_z0,
        m_timber, col_bot=c_oak_b, col_top=c_oak_t, uv_mode="timber", grain_axis="x",
    )
    # Upper oak top rail (Z = 5.05..5.23 m, Y = +-0.21 m)
    add_box(
        bm, uv, col,
        -3.82, 3.82, -0.21, 0.21,
        ban_z1, 5.23,
        m_timber, col_bot=c_oak_b, col_top=c_oak_t, uv_mode="timber", grain_axis="x",
    )
    # Vertical oak end-stiles framing the chequered banner
    for side in (-1.0, 1.0):
        xa, xb = (3.60, 3.76) if side > 0 else (-3.76, -3.60)
        add_box(
            bm, uv, col,
            xa, xb, -0.19, 0.19,
            ban_z0, ban_z1,
            m_timber, col_bot=c_oak_b, col_top=c_oak_m, uv_mode="timber", grain_axis="z",
        )

    # Solid inner banner core (recessed slightly behind the crisp chequer quads so
    # zero background gaps can ever show at any viewing angle)
    add_box(
        bm, uv, col,
        ban_x0, ban_x1, -0.135, 0.135,
        ban_z0, ban_z1,
        m_paint, col_bot=c_ink_b, col_top=c_ink_t, uv_mode="paint",
    )

    # Crisp 12x2 staggered chequered finish banner on BOTH front (-Y) and back (+Y)
    # Each cell is 0.60 m wide x 0.45 m tall, standing 1.5 cm proud of the core (Y = +-0.15 m)
    cols_n = 12
    rows_n = 2
    cell_w = (ban_x1 - ban_x0) / cols_n
    cell_h = (ban_z1 - ban_z0) / rows_n
    y_face = 0.15

    for sign in (-1.0, 1.0):
        yf = sign * y_face
        for r in range(rows_n):
            za = ban_z0 + r * cell_h
            zb = za + cell_h
            for c in range(cols_n):
                xa = ban_x0 + c * cell_w
                xb = xa + cell_w
                is_snow = ((c + r) % 2) == 0
                cb = c_snow_b if is_snow else c_ink_b
                ct = c_snow_t if is_snow else c_ink_t
                pts = (
                    Vector((xa, yf, za)),
                    Vector((xb, yf, za)),
                    Vector((xb, yf, zb)),
                    Vector((xa, yf, zb)),
                )
                add_face(
                    bm, uv, col, pts, (0.0, sign, 0.0),
                    m_paint, colors=[cb, cb, ct, ct], uv_mode="paint",
                )

    # Slender dark-iron pennant mounting bar running along the top rail (Z = 5.23..5.29 m)
    add_box(
        bm, uv, col,
        -3.54, 3.54, -0.055, 0.055,
        5.23, 5.29,
        m_paint, col_bot=c_iron_b, col_top=c_iron_t, uv_mode="paint",
    )

    # Row of 9 playful crisp 3D triangular alpine race pennants flying on short
    # forged-iron masts along the top rail (Tour / alpine pass finish line style!).
    # Alternating `sun` gold (#FFD166) and `ember` orange (#F08A4B), solid 3D wedges
    # (100% doubleSided: false, zero thin-card shimmer at 800p).
    pen_count = 9
    flag_len = 0.48       # Crisp wide pennant length along +X
    pen_span = 5.76       # 8 intervals of 0.72 m
    pen_step = pen_span / (pen_count - 1)
    # Shift masts by -flag_len/2 so the whole fluttering pennant array is centred on X = 0!
    pen_x0 = -0.5 * (pen_span + flag_len)
    mast_z0 = 5.23
    pen_hy_h = 0.026  # Half-thickness at mast hoist
    pen_hy_t = 0.012  # Half-thickness at fluttering tip

    for i in range(pen_count):
        mx = pen_x0 + i * pen_step
        cx_flag = mx + 0.5 * flag_len
        # Gentle festive crown: centre masts rise slightly taller than ends
        t_arch = 1.0 - abs(cx_flag) / (0.5 * (pen_span + flag_len))
        mast_h = 0.56 + 0.16 * (t_arch * t_arch)  # 0.56 m at ends -> 0.72 m at centre
        mz_top = mast_z0 + mast_h

        # Slender forged-iron pennant mast + small base ferrule
        add_box(
            bm, uv, col,
            mx - 0.038, mx + 0.038, -0.042, 0.042,
            mast_z0, mast_z0 + 0.07,
            m_paint, col_bot=c_iron_b, col_top=c_iron_t, uv_mode="paint",
        )
        add_box(
            bm, uv, col,
            mx - 0.022, mx + 0.022, -0.022, 0.022,
            mast_z0 + 0.07, mz_top,
            m_paint, col_bot=c_iron_b, col_top=c_iron_t, uv_mode="paint",
        )

        # Crisp triangular pennant flying cleanly in the alpine breeze (+X direction,
        # slight playful upward flutter tilt at the tip)
        is_sun = (i % 2) == 0
        cb = c_sun_b if is_sun else c_ember_b
        ct = c_sun_t if is_sun else c_ember_t

        hx = mx + 0.020       # Hoist edge attached cleanly to mast
        z_bot = mz_top - 0.34
        z_top = mz_top - 0.02
        z_tip = 0.5 * (z_bot + z_top) + 0.03  # Slight buoyant mountain-breeze lift

        fb = Vector((hx, -pen_hy_h, z_bot))
        ft = Vector((hx, -pen_hy_h, z_top))
        fp = Vector((hx + flag_len, -pen_hy_t, z_tip))
        bb = Vector((hx, pen_hy_h, z_bot))
        bt = Vector((hx, pen_hy_h, z_top))
        bp = Vector((hx + flag_len, pen_hy_t, z_tip))

        # Front (-Y) and Back (+Y) triangular pennant faces
        add_face(bm, uv, col, (fb, fp, ft), (0.0, -1.0, 0.0), m_paint, [cb, ct, ct], "paint")
        add_face(bm, uv, col, (bp, bb, bt), (0.0, 1.0, 0.0), m_paint, [ct, cb, ct], "paint")
        # Upper and lower tapered pennant edges + hoist closure
        add_face(bm, uv, col, (ft, fp, bp, bt), (0.2, 0.0, 1.0), m_paint, [ct, ct, ct, ct], "paint")
        add_face(bm, uv, col, (fb, bb, bp, fp), (0.2, 0.0, -1.0), m_paint, [cb, cb, ct, ct], "paint")
        add_face(bm, uv, col, (fb, ft, bt, bb), (-1.0, 0.0, 0.0), m_paint, [cb, ct, ct, cb], "paint")

    # Projecting oak beam tails slightly beyond outer post faces (mortised chalet joinery)
    for side in (-1.0, 1.0):
        xa, xb = (4.06, 4.22) if side > 0 else (-4.22, -4.06)
        add_box(
            bm, uv, col,
            xa, xb, -0.14, 0.14,
            3.98, 4.14,
            m_timber, col_bot=c_oak_b, col_top=c_oak_t, uv_mode="timber", grain_axis="x",
        )
        add_box(
            bm, uv, col,
            xa, xb, -0.14, 0.14,
            5.06, 5.21,
            m_timber, col_bot=c_oak_b, col_top=c_oak_t, uv_mode="timber", grain_axis="x",
        )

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

    # Fix image URIs to ../textures/road_props_*.png and remove any stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "timber" in raw:
            name = "road_props_timber.png"
        elif "paint" in raw:
            name = "road_props_paint.png"
        else:
            name = "road_props_stone.png"
        img["uri"] = f"../textures/{name}"
        img["name"] = name
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    # Enforce strict opaque matte material contract (metallic=0, roughness=0.96, specular=0)
    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["doubleSided"] = False
        mat.pop("alphaMode", None)
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        exts = mat.setdefault("extensions", {})
        exts["KHR_materials_specular"] = {"specularFactor": 0.0}

    # Ensure zero translation/rotation/scale on node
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
    """Verify exported glTF Y-up bounds, outward normals, matte materials, and COLOR_0."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    # Material checks
    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("doubleSided") is False, f"{asset_id}: doubleSided not false"
        assert pbr["metallicFactor"] == 0.0, f"{asset_id}: metallic != 0"
        assert pbr["roughnessFactor"] >= 0.96, f"{asset_id}: roughness < 0.96"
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

    # Collect triangle centroids & geometric face normals per material in glTF Y-up space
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
            cen = ((p0.x + p1.x + p2.x) / 3.0, (p0.y + p1.y + p2.y) / 3.0, (p0.z + p1.z + p2.z) / 3.0)
            fn = (p1 - p0).cross(p2 - p0)
            if fn.length > 1e-8:
                fn.normalize()
                tris_data.append((mat_name, cen, fn))

    assert not has_c1, f"{asset_id}: unexpected COLOR_1 present"
    assert c0_min < 0.90 and c0_max > 0.45, (
        f"{asset_id}: suspicious COLOR_0 range [{c0_min:.4f}, {c0_max:.4f}]"
    )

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
        assert hits > 0 and wrong == 0, f"{asset_id} normal check '{label}' FAILED (hits={hits}, wrong={wrong})"

    # Model-specific geometric & outward-normal assertions in glTF Y-up space
    # Reminder: Blender (x, y, z) -> glTF (x, z, -y)
    if asset_id == "pp_milestone":
        assert abs(mins[1] - (-0.55)) < 0.01, f"milestone root min Y={mins[1]}"
        assert abs(maxs[1] - 1.18) < 0.01, f"milestone top max Y={maxs[1]}"
        check_dir("shaft_front", "Stone", lambda c: 0.2 < c[1] < 0.8 and c[2] > 0.06, axis=2, sign=1.0)
        check_dir("shaft_back", "Stone", lambda c: 0.2 < c[1] < 0.8 and c[2] < -0.06, axis=2, sign=-1.0)
        check_dir("shaft_right", "Stone", lambda c: 0.2 < c[1] < 0.8 and c[0] > 0.08, axis=0, sign=1.0)
        check_dir("shaft_left", "Stone", lambda c: 0.2 < c[1] < 0.8 and c[0] < -0.08, axis=0, sign=-1.0)
        check_dir("cap_top", "Paint", lambda c: c[1] > 1.175, axis=1, sign=1.0)
        check_dir("root_bot", "Stone", lambda c: c[1] < -0.545, axis=1, sign=-1.0)
        assert 120 <= total_tris <= 240, f"milestone tris={total_tris} outside 120..240"

    elif asset_id == "pp_delineator":
        assert abs(mins[1] - (-0.50)) < 0.01, f"delineator root min Y={mins[1]}"
        assert abs(maxs[1] - 0.90) < 0.01, f"delineator top max Y={maxs[1]}"
        check_dir("post_front", "Paint", lambda c: 0.1 < c[1] < 0.55 and c[2] > 0.03, axis=2, sign=1.0)
        check_dir("post_back", "Paint", lambda c: 0.1 < c[1] < 0.55 and c[2] < -0.03, axis=2, sign=-1.0)
        check_dir("reflector_front", "Paint", lambda c: 0.64 < c[1] < 0.76 and c[2] > 0.044, axis=2, sign=1.0)
        check_dir("reflector_back", "Paint", lambda c: 0.64 < c[1] < 0.76 and c[2] < -0.044, axis=2, sign=-1.0)
        check_dir("crown_top", "Paint", lambda c: c[1] > 0.84, axis=1, sign=1.0)
        check_dir("root_bot", "Paint", lambda c: c[1] < -0.495, axis=1, sign=-1.0)
        assert 80 <= total_tris <= 160, f"delineator tris={total_tris} outside 80..160"

    elif asset_id in ("pp_segment_arch", "pp_finish_arch"):
        assert abs(mins[1] - ARCH_FOOT_Z0) < 0.01, f"{asset_id} footing min Y={mins[1]}"
        # Check road clearance between inner stone faces above ground (Y >= 0.0)
        inner_left_max_x = max(
            cen[0] for m, cen, fn in tris_data
            if m == "Stone" and cen[1] >= 0.0 and cen[0] < 0.0 and fn[0] > 0.5
        )
        inner_right_min_x = min(
            cen[0] for m, cen, fn in tris_data
            if m == "Stone" and cen[1] >= 0.0 and cen[0] > 0.0 and fn[0] < -0.5
        )
        clear_width = inner_right_min_x - inner_left_max_x
        assert clear_width >= 6.70, f"{asset_id} clear width {clear_width:.3f} m < 6.70 m"

        check_dir("left_plinth_inner", "Stone", lambda c: 0.1 < c[1] < 0.6 and -3.6 < c[0] < -3.3, axis=0, sign=1.0)
        check_dir("right_plinth_inner", "Stone", lambda c: 0.1 < c[1] < 0.6 and 3.3 < c[0] < 3.6, axis=0, sign=-1.0)
        check_dir("left_plinth_outer", "Stone", lambda c: 0.1 < c[1] < 0.6 and c[0] < -4.2, axis=0, sign=-1.0)
        check_dir("right_plinth_outer", "Stone", lambda c: 0.1 < c[1] < 0.6 and c[0] > 4.2, axis=0, sign=1.0)
        check_dir("beam_underside", "Timber", lambda c: abs(c[0]) < 2.5 and abs(c[1] - 3.96) < 0.01, axis=1, sign=-1.0)

        if asset_id == "pp_segment_arch":
            check_dir(
                "signboard_front", "Paint",
                lambda c: abs(c[0]) < 3.5 and 4.2 < c[1] < 5.0 and abs(c[2] - ARCH_SIGN_Y) < 0.005,
                axis=2, sign=1.0,
            )
            check_dir(
                "signboard_back", "Paint",
                lambda c: abs(c[0]) < 3.5 and 4.2 < c[1] < 5.0 and abs(c[2] + ARCH_SIGN_Y) < 0.005,
                axis=2, sign=-1.0,
            )
            assert 450 <= total_tris <= 950, f"segment_arch tris={total_tris} outside 450..950"
        else:
            check_dir(
                "chequer_front", "Paint",
                lambda c: abs(c[0]) < 3.55 and 4.16 < c[1] < 5.04 and abs(c[2] - 0.15) < 0.005,
                axis=2, sign=1.0,
            )
            check_dir(
                "chequer_back", "Paint",
                lambda c: abs(c[0]) < 3.55 and 4.16 < c[1] < 5.04 and abs(c[2] + 0.15) < 0.005,
                axis=2, sign=-1.0,
            )
            assert 600 <= total_tris <= 1200, f"finish_arch tris={total_tris} outside 600..1200"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    mins_r = [round(v, 3) for v in mins]
    return dict(
        id=asset_id,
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
# Studio preview renders (EEVEE / Cycles CPU)
# ---------------------------------------------------------------------------


def _setup_preview_scene(res_x: int, res_y: int, out_path: str) -> bpy.types.Scene:
    scene = bpy.context.scene
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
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
        # Cool alpine morning sky backdrop matching docs/art-direction.md
        bg.inputs[0].default_value = (0.48, 0.62, 0.74, 1.0)
        bg.inputs[1].default_value = 0.85

    # Key morning sun from front-left-above
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(48), 0.0, math.radians(-30))

    # Cool alpine sky fill from front-right
    bpy.ops.object.light_add(type="AREA", location=(8.0, -14.0, 7.0))
    fill = bpy.context.active_object
    fill.data.energy = 380.0
    fill.data.size = 14.0
    fill.data.color = (0.85, 0.92, 1.0)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(26))

    return scene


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


def _render_still(scene: bpy.types.Scene, out_path: str) -> None:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 36
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)


def render_markers_preview(milestone: bpy.types.Object, delineator: bpy.types.Object) -> None:
    """Close-up 3/4 view of pp_milestone and pp_delineator (front 3/4 + back 3/4)
    with a faint translucent ground plane at Z = 0 so grounding & buried roots
    are crystal clear."""
    out_path = os.path.join(PREVIEW_DIR, "pp_road_props_markers.png")
    # Hide originals and arrange 4 showcase instances
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    placements = [
        (milestone, -0.95, 28.0, "ms_front"),
        (milestone, -0.25, 148.0, "ms_back"),
        (delineator, 0.45, 26.0, "del_front"),
        (delineator, 1.02, 154.0, "del_back"),
    ]
    created = []
    for src, x, yaw_deg, name in placements:
        dup = src.copy()
        dup.name = name
        dup.location = (x, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    # Translucent alpine meadow ground plane at Z = 0.0 m so buried roots stay visible!
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.05, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (3.4, 1.5, 1.0)
    gplane.data.materials.append(_make_simple_mat("GroundDatum", (0.28, 0.40, 0.22, 1.0), alpha=0.42))
    created.append(gplane)

    # Crisp thin white Z = 0 datum line along the front edge of the ground plane
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.05, -0.74, 0.0))
    dline = bpy.context.active_object
    dline.scale = (3.4, 0.012, 0.012)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95))
    created.append(dline)

    bpy.context.view_layer.update()
    scene = _setup_preview_scene(1600, 900, out_path)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 42.0
    cam.data.clip_start = 0.05
    cam.data.clip_end = 80.0
    # Frame full height from buried root tips (Z = -0.55 m) to milestone capstone (Z = +1.18 m)
    _aim_camera(cam, Vector((0.05, -4.45, 0.62)), Vector((0.05, 0.0, 0.28)))
    scene.camera = cam

    _render_still(scene, out_path)

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)


def render_arches_preview(seg_arch: bpy.types.Object, fin_arch: bpy.types.Object) -> None:
    """Rider's-eye 3/4 approach view of pp_segment_arch (left) and pp_finish_arch (right)
    with matte charcoal 6.0 m road strips at Z = 0 and semi-transparent verge strips
    so clear road width, stone footings down to Z = -2.40 m, knee braces, dark
    signboard framing, chequered finish banner, and pennants are all clearly visible."""
    out_path = os.path.join(PREVIEW_DIR, "pp_road_props_arches.png")
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    created = []
    # Place both arches side-by-side angled gently toward camera for a crisp 3/4 approach view
    for src, x_pos, yaw_deg, name in (
        (seg_arch, -5.6, 16.0, "seg_show"),
        (fin_arch, 5.6, -16.0, "fin_show"),
    ):
        dup = src.copy()
        dup.name = name
        dup.location = (x_pos, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

        # 6.0 m wide matte charcoal road strip centred under each arch at Z = 0.0 m
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(x_pos, 0.0, 0.0))
        road = bpy.context.active_object
        road.scale = (6.0, 9.0, 1.0)
        road.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        road.data.materials.append(_make_simple_mat("RoadDemo", (0.14, 0.16, 0.19, 1.0), alpha=1.0))
        created.append(road)

        # Dashed off-white road centreline
        for dy in (-3.2, -1.6, 0.0, 1.6, 3.2):
            ang = math.radians(yaw_deg)
            rx = x_pos - math.sin(ang) * dy
            ry = math.cos(ang) * dy
            bpy.ops.mesh.primitive_plane_add(size=1.0, location=(rx, ry, 0.01))
            dash = bpy.context.active_object
            dash.scale = (0.16, 0.90, 1.0)
            dash.rotation_euler = (0.0, 0.0, ang)
            dash.data.materials.append(_make_simple_mat("DashDemo", (0.88, 0.90, 0.93, 1.0), alpha=1.0))
            created.append(dash)

        # Translucent alpine shoulder plane around plinths at Z = 0 so the deep
        # -2.40 m buried stone footings remain visible for grounding inspection!
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(x_pos, 0.0, -0.01))
        verge = bpy.context.active_object
        verge.scale = (10.4, 9.0, 1.0)
        verge.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        verge.data.materials.append(_make_simple_mat("VergeDemo", (0.28, 0.42, 0.22, 1.0), alpha=0.40))
        created.append(verge)

    bpy.context.view_layer.update()
    scene = _setup_preview_scene(1920, 960, out_path)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 34.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 150.0
    # Pull back so BOTH full arches (outer stone footings at X = +-10 m, buried to -2.40 m,
    # and crowns up to +5.95 m) fit cleanly in frame with generous margin!
    _aim_camera(cam, Vector((0.0, -27.5, 2.45)), Vector((0.0, 0.0, 1.85)))
    scene.camera = cam

    _render_still(scene, out_path)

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
        "Paint": make_material("Paint", tex_paths["paint"]),
    }

    milestone = build_milestone(mats)
    delineator = build_delineator(mats)
    seg_arch = build_segment_arch(mats)
    fin_arch = build_finish_arch(mats)

    specs = [
        (
            milestone,
            "pp_milestone",
            "road_prop",
            "European alpine kilometre stone milestone bollard. Ground contact collar at glTF Y = 0.0 m with buried granite root footing down to Y = -0.55 m so it never floats on sloped verges. Chamfered granite shaft, recessed sun-gold band, beveled dark ink capstone. Keep lift_m = 0.0.",
        ),
        (
            delineator,
            "pp_delineator",
            "road_prop",
            "European alpine roadside guide/snow delineator post. Ground contact at glTF Y = 0.0 m with buried root anchor down to Y = -0.50 m so it never floats on sloped verges. Faceted matte off-white body, slanted snow-shedding top bevel, dark ink upper band, and dual ember-orange reflector insets. Keep lift_m = 0.0.",
        ),
        (
            seg_arch,
            "pp_segment_arch",
            "arch",
            "Handcrafted alpine climb/sprint start gantry spanning a 6.0 m road (>= 6.9 m clear between inner stone faces). Battered granite footing plinths buried to glTF Y = -2.40 m with beveled stone caps at +0.75 m, iron base collars, warm oak uprights with peaked finials, 45-deg timber knee braces, and a framed dark ink signboard (Y_gltf = 4.18..5.06 m, Z_gltf = +-0.16 m; place Label3D at Y_gltf = 4.62 m, Z_gltf = +-0.20 m) with sun/ember cornice trim. Keep lift_m = 0.0.",
        ),
        (
            fin_arch,
            "pp_finish_arch",
            "arch",
            "Matching handcrafted alpine segment finish gantry with identical grounded stone plinths (buried to glTF Y = -2.40 m), iron collars, oak uprights, and 45-deg knee braces. Framed 12x2 staggered snow/ink chequered finish banner (Y_gltf = 4.15..5.05 m, Z_gltf = +-0.15 m) topped with 9 solid triangular sun/ember alpine race pennants on forged-iron masts. Keep lift_m = 0.0.",
        ),
    ]

    manifest_entries = []
    for obj, asset_id, kind, notes in specs:
        gltf_path = export_gltf(obj, asset_id)
        info = verify_gltf(gltf_path, asset_id)
        print(
            f"VERIFIED {asset_id}: tris={info['triangles']} mats={info['material_count']} "
            f"aabb_min={info['aabb_min_m']} aabb_size={info['aabb_size_m']} "
            f"footprint_r={info['footprint_radius_m']} c0=[{info['c0_min']}, {info['c0_max']}]"
        )
        manifest_entries.append(
            {
                "id": asset_id,
                "pack": "penguin-pass",
                "kind": kind,
                "path": f"res://assets/penguin-pass/models/{asset_id}.gltf",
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
                "notes": notes,
            }
        )

    render_markers_preview(milestone, delineator)
    render_arches_preview(seg_arch, fin_arch)

    print("\n--- LABEL3D PLACEMENT (pp_segment_arch, glTF Y-up space) ---")
    print(f"centre_x = 0.00 m")
    print(f"centre_y = {ARCH_LABEL_Y_GLTF:.2f} m  (clear dark ink panel Y = {ARCH_SIGN_INNER_Z0:.2f}..{ARCH_SIGN_INNER_Z1:.2f} m, height = {ARCH_SIGN_INNER_Z1 - ARCH_SIGN_INNER_Z0:.2f} m)")
    print(f"face_z   = +-{ARCH_SIGN_Y:.2f} m  -> place Label3D at Z = +-{ARCH_LABEL_Z_GLTF:.2f} m (front +0.20, back -0.20)")
    print(f"clear_x  = -3.58..+3.58 m  (clear width = 7.16 m)")

    print("\n--- MANIFEST ENTRIES ---")
    print(json.dumps(manifest_entries, indent=2))
    print("PP_ROAD_PROPS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
