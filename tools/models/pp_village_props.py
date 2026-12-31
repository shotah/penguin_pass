# SPDX-License-Identifier: CC0-1.0
"""Alpine village square & roadside props for Penguin Pass (Slice E).

Authors two handcrafted alpine village props in Blender 5.3 per
docs/alpine-village.md, docs/art-direction.md, and docs/blender-assets.md:

1. `pp_stone_wall.gltf` — Modular 6.0 m alpine dry-stone roadside wall
   (glTF X = -3.00..+3.00 m exact tileable module, battered granite body
   0.85 m wide at ground tapering to 0.68 m under coping, 1.15 m wall height
   with chunky faceted capstones, two slightly proud 1.30 m end piers with
   beveled pyramidal caps, buried stone foundation to glTF Y = -1.20 m).
2. `pp_fountain.gltf` — Carved Swiss/Tyrolean village square stone water trough
   and flanking fountain pillar (~2.60 m x 1.50 m trough, 0.85 m rim height,
   recessed glacier-teal stylized matte water basin #5BA4BA, 1.95 m chamfered
   stone pillar with beveled cap, sun-gold finial, forged-iron #28354A curved
   spout & subtle faceted water arc, buried stone footing to glTF Y = -0.80 m).

Both props extend below Blender Z = 0 (glTF Y = 0) so they sit cleanly into
sloped alpine lanes and village plazas without floating (`origin_at_base: false`,
`lift_m: 0.0`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_village_props.py"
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
# Palette (sRGB, aligned with docs/alpine-village.md & docs/art-direction.md)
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


def accent_rgba(
    target_hex: int,
    scale: float = 1.0,
    tex_avg: float = 0.845,
) -> tuple[float, float, float, float]:
    """Compensate vertex colour for the matte ~0.845 sRGB accent texture while
    preserving exact hue ratios (never clipping R independently of G/B, which
    would shift warm sun gold toward lemon yellow)."""
    c = hex_srgb(target_hex)
    peak = max(c[0], c[1], c[2], 1e-6)
    inv = min(scale / tex_avg, 1.0 / peak)
    return (
        clamp01(c[0] * inv),
        clamp01(c[1] * inv),
        clamp01(c[2] * inv),
        1.0,
    )


# Exact target hex colours from prompt & docs/alpine-village.md
HEX_WATER = 0x5BA4BA       # Glacier-teal stylized matte water basin
HEX_WATER_DEEP = 0x478DA4  # Cool edge AO near carved stone walls
HEX_WATER_FOAM = 0x9CD4E2  # Aerated splash / falling water stream highlight
HEX_IRON = 0x28354A        # Forged alpine iron spout & mounting collar (luma 0.204 >= 0.18)
HEX_SUN = 0xFFD166         # Penguin Pass sun gold finial

# Dry-stone course scale for world-aligned stone UVs (4x4 courses on 512 px)
STONE_BLOCK_W = 0.42
STONE_BLOCK_H = 0.24

# Exact geometric constants (Blender coords: X along wall/trough, Y depth, Z up)
WALL_HALF_LEN = 3.00       # Exact 6.000 m modular wall along X (-3.00..+3.00)
WALL_ROOT_Z = -1.20        # Buried stone foundation down to glTF Y = -1.20 m
WALL_BODY_TOP_Z = 0.96     # Top of battered dry-stone wall body under coping
WALL_CAP_TOP_Z = 1.15      # Nominal above-ground wall height with capstones
WALL_PIER_TOP_Z = 1.30     # Beveled pyramidal cap peak on proud end piers

FOUNT_ROOT_Z = -0.80       # Buried stone footing down to glTF Y = -0.80 m
FOUNT_RIM_Z = 0.85         # Carved granite trough rim height
FOUNT_WATER_Z = 0.73       # Recessed glacier-teal water basin surface
FOUNT_PILLAR_TOP_Z = 1.95  # Top of sun-gold finial atop chamfered fountain pillar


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
    lum_min = 1.0
    lum_max = 0.0
    lum_sum = 0.0
    for y in range(size):
        v = y / size
        for x in range(size):
            u = x / size
            r, g, b = pixel_fn(u, v)
            r, g, b = clamp01(r), clamp01(g), clamp01(b)
            lum = srgb_lum((r, g, b))
            if lum < lum_min:
                lum_min = lum
            if lum > lum_max:
                lum_max = lum
            lum_sum += lum
            i = (y * size + x) * 4
            buf[i : i + 4] = (r, g, b, 1.0)
    avg = lum_sum / (size * size)
    assert 0.18 <= lum_min and lum_max <= 0.88, (
        f"{filename}: sRGB luma [{lum_min:.4f}, {lum_max:.4f}] outside [0.18, 0.88]"
    )
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, filename)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} (luma min={lum_min:.3f} avg={avg:.3f} max={lum_max:.3f})")
    return path


def generate_textures() -> dict[str, str]:
    """Generate two 512x512 seamless matte painterly textures strictly within
    sRGB luminance 0.18..0.88."""
    # 1) village_props_stone.png: alpine dry-stone granite courses (#7A838E..#98A2AD)
    # 4 staggered irregular dry-stone courses with organic hand-laid joints,
    # distinct cool/warm alpine granite block tints, painterly chisel facets, and
    # cool slate dry-stone crevices (matching concept-valley-village.jpg).
    base_stone = hex_srgb(0x8A929A)
    row_cuts = (
        (0.00, 0.35, 0.57, 0.83, 1.00),  # Row 0 col 0 is broad clean cell for carved granite
        (0.00, 0.21, 0.51, 0.73, 1.00),
        (0.00, 0.31, 0.55, 0.86, 1.00),
        (0.00, 0.18, 0.45, 0.72, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        wob_v = (_fbm(u, v, 4, 4, 2, 2.3) - 0.5) * 0.026
        wob_u = (_fbm(u, v, 4, 4, 2, 6.7) - 0.5) * 0.022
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

        h_blk = _hash2(col, row, 3.1)
        h_cool = _hash2(col + 13, row + 7, 5.4)
        h_warm = _hash2(col + 29, row + 11, 8.2)

        # Noticeable yet harmonious alpine granite stone-to-stone variation
        tone = 0.82 + 0.32 * h_blk
        # Row 0 col 0 kept mid-bright & smooth for monolithic carved granite UVs
        if row == 0 and col == 0:
            tone = 1.02
            h_cool = 0.50
            h_warm = 0.54

        cool = (h_cool - 0.5) * 0.052
        warm = (h_warm - 0.5) * 0.044

        # Broad painterly chisel planes (subtle warm/cool rock facets, zero photo grit)
        n_broad = _fbm(u, v, 5, 5, 3, 9.1)
        n_facet = _fbm(u, v, 10, 10, 2, 17.3)
        grain = 0.89 + 0.16 * n_broad + 0.06 * (n_facet - 0.5)

        # Sunlit top bevel & cool underside shade per dry-stone block
        bevel = (
            1.0
            + 0.085 * clamp01((v_loc - 0.76) / 0.18)
            - 0.085 * clamp01((0.20 - v_loc) / 0.15)
        )

        # Dry-stone recessed cool-slate crevice joint (rounded organic corners)
        edge_v = min(v_loc, 1.0 - v_loc)
        edge_u = min(uu - u0, u1 - uu) * rows
        joint_w = 0.072
        m_v = clamp01(edge_v / joint_w)
        m_u = clamp01(edge_u / joint_w)
        # Round stone corners slightly for hand-stacked dry-stone feel
        corner_d = math.hypot(max(0.0, 1.0 - m_v), max(0.0, 1.0 - m_u))
        m_fac = clamp01(1.0 - corner_d)
        m_smooth = m_fac * m_fac * (3.0 - 2.0 * m_fac)

        sr = (base_stone[0] + warm - cool * 0.35) * tone * grain * bevel
        sg = (base_stone[1] + warm * 0.45) * tone * grain * bevel
        sb = (base_stone[2] + cool - warm * 0.25) * tone * grain * bevel

        # Cool alpine slate crevice shadow (luma ~0.31)
        mr, mg, mb = 0.28, 0.32, 0.38
        r = mr + (sr - mr) * m_smooth
        g = mg + (sg - mg) * m_smooth
        b = mb + (sb - mb) * m_smooth
        return (clamp01(r), clamp01(g), clamp01(b))

    # 2) village_props_accent.png: neutral matte painterly surface (~0.845 sRGB,
    # strictly in 0.80..0.87 <= 0.88) with soft travel-poster brush grain and
    # gentle horizontal flow banding for stylized water, forged iron & gold finial.
    def accent_px(u: float, v: float) -> tuple[float, float, float]:
        n_broad = _fbm(u, v, 5, 5, 3, 23.7)
        n_band = _fbm(u, v, 3, 12, 2, 41.3)
        brush = 0.815 + 0.036 * n_broad + 0.024 * n_band
        r = brush + 0.004 * (n_broad - 0.5)
        g = brush
        b = brush + 0.006 * (0.5 - n_broad)
        return (r, g, b)

    return {
        "stone": _paint_png("village_props_stone.png", 512, stone_px),
        "accent": _paint_png("village_props_accent.png", 512, accent_px),
    }


# ---------------------------------------------------------------------------
# Geometry helpers (outward-wound directly, world-aligned UVs, linear COLOR_0)
# ---------------------------------------------------------------------------


def _face_normal(pts: list[Vector]) -> Vector:
    a = pts[1] - pts[0]
    b = pts[2] - pts[0]
    n = a.cross(b)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _stone_uv(p: Vector, n: Vector) -> tuple[float, float]:
    """World-aligned dry-stone courses across wall faces."""
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x / (STONE_BLOCK_W * 4.0), p.y / (STONE_BLOCK_W * 4.0))
    if ay >= ax:
        return (p.x / (STONE_BLOCK_W * 4.0), p.z / (STONE_BLOCK_H * 4.0))
    return (p.y / (STONE_BLOCK_W * 4.0), p.z / (STONE_BLOCK_H * 4.0))


def _carved_stone_uv(p: Vector, n: Vector) -> tuple[float, float]:
    """Clean monolithic dressed-granite cell (row 0, col 0 of village_props_stone.png:
    u in 0.06..0.28, v in 0.06..0.19) so carved trough walls, stone capstones,
    and chamfered fountain pillar show rich granite chisel planes without awkward
    mortar seams slicing across narrow bevels."""
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        s, t = p.x, p.y
    elif ay >= ax:
        s, t = p.x, p.z
    else:
        s, t = p.y, p.z
    # Wrap smoothly via triangle wave inside [0.06..0.28] x [0.06..0.19]
    su = abs(((s * 0.42 + 0.5) % 2.0) - 1.0)
    tv = abs(((t * 0.42 + 0.5) % 2.0) - 1.0)
    return (0.06 + su * 0.22, 0.06 + tv * 0.13)


def _accent_uv(p: Vector, n: Vector) -> tuple[float, float]:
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
    uv_mode: str = "stone",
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
        elif uv_mode == "carved":
            loop[uv_layer].uv = _carved_stone_uv(p, n)
        else:
            loop[uv_layer].uv = _accent_uv(p, n)
        loop[col_layer] = cols[idx]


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
    uv_mode: str = "carved",
    cap_bottom: bool = True,
    cap_top: bool = True,
    skip_side: int | None = None,
) -> None:
    """Outward-wound 4-sided tapered frustum / faceted stone block."""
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
        if skip_side == i:
            continue
        j = (i + 1) % 4
        quad = (b[i], b[j], t[j], t[i])
        mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
        out_hint = mid - centre
        out_hint.z = 0.0
        n_real = _face_normal(list(quad))
        if n_real.dot(out_hint) < 0.0:
            n_real = -n_real
        add_face(
            bm, uv_layer, col_layer, quad, n_real, material,
            colors=[col_bot, col_bot, col_top, col_top], uv_mode=uv_mode,
        )
    if cap_top:
        add_face(
            bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), Vector((0, 0, 1)),
            material, colors=[col_top] * 4, uv_mode=uv_mode,
        )
    if cap_bottom:
        add_face(
            bm, uv_layer, col_layer, (b[0], b[3], b[2], b[1]), Vector((0, 0, -1)),
            material, colors=[col_bot] * 4, uv_mode=uv_mode,
        )


def chamfer_ring_pts(
    cx: float,
    cy: float,
    hx: float,
    hy: float,
    chamfer: float,
    z: float,
) -> list[Vector]:
    """8-vertex CCW chamfered rectangle ring at height Z."""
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


def regular_ring_pts(
    cx: float,
    cy: float,
    radius: float,
    sides: int,
    z: float,
    phase: float = 0.0,
) -> list[Vector]:
    """CCW regular polygon ring in XY plane at height Z."""
    return [
        Vector((
            cx + radius * math.cos(phase + 2.0 * math.pi * i / sides),
            cy + radius * math.sin(phase + 2.0 * math.pi * i / sides),
            z,
        ))
        for i in range(sides)
    ]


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
    uv_mode: str = "stone",
    inward: bool = False,
) -> None:
    """Connect two CCW rings of equal vertex count with strictly outward (or
    inward, for hollow basin interiors) quads."""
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
        elif inward:
            exp = cand if cand.dot(radial) <= 0.0 else -cand
        else:
            exp = cand if cand.dot(radial) >= 0.0 else -cand
        add_face(
            bm, uv_layer, col_layer, quad, exp, material,
            colors=[col0, col0, col1, col1], uv_mode=uv_mode,
        )


def add_ring_cap(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    ring: list[Vector],
    up: bool,
    material: int,
    col: tuple[float, float, float, float],
    uv_mode: str = "stone",
) -> None:
    """Fan-triangulate cap of a convex CCW ring, wound strictly outward."""
    pts = list(ring) if up else list(reversed(ring))
    exp = Vector((0.0, 0.0, 1.0 if up else -1.0))
    for i in range(1, len(pts) - 1):
        add_face(
            bm, uv_layer, col_layer, (pts[0], pts[i], pts[i + 1]), exp,
            material, colors=[col, col, col], uv_mode=uv_mode,
        )


def add_curved_tube(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    path_pts: list[Vector],
    radii: list[float],
    sides: int,
    material: int,
    colors: list[tuple[float, float, float, float]],
    uv_mode: str = "accent",
    cap_start: bool = False,
    cap_end: bool = True,
) -> None:
    """Outward-wound faceted tube along a curved path in the X-Z plane."""
    n_st = len(path_pts)
    rings: list[list[Vector]] = []
    tangents: list[Vector] = []
    side_axis = Vector((0.0, 1.0, 0.0))

    for k in range(n_st):
        if k == 0:
            t = path_pts[1] - path_pts[0]
        elif k == n_st - 1:
            t = path_pts[-1] - path_pts[-2]
        else:
            t = path_pts[k + 1] - path_pts[k - 1]
        t = t.normalized() if t.length > 1e-8 else Vector((1.0, 0.0, 0.0))
        tangents.append(t)
        up_axis = side_axis.cross(t).normalized()
        r = radii[k]
        ring = []
        for i in range(sides):
            ang = 2.0 * math.pi * (i + 0.5) / sides
            offset = (math.cos(ang) * up_axis + math.sin(ang) * side_axis) * r
            ring.append(path_pts[k] + offset)
        rings.append(ring)

    for k in range(n_st - 1):
        r0, r1 = rings[k], rings[k + 1]
        c0, c1 = colors[k], colors[k + 1]
        seg_mid = (path_pts[k] + path_pts[k + 1]) * 0.5
        for i in range(sides):
            j = (i + 1) % sides
            quad = (r0[i], r0[j], r1[j], r1[i])
            mid = (r0[i] + r0[j] + r1[j] + r1[i]) * 0.25
            out_n = (mid - seg_mid).normalized()
            add_face(
                bm, uv_layer, col_layer, quad, out_n, material,
                colors=[c0, c0, c1, c1], uv_mode=uv_mode,
            )

    if cap_start:
        r0 = rings[0]
        for i in range(1, sides - 1):
            add_face(
                bm, uv_layer, col_layer, (r0[0], r0[i + 1], r0[i]), -tangents[0],
                material, colors=[colors[0]] * 3, uv_mode=uv_mode,
            )
    if cap_end:
        rn = rings[-1]
        for i in range(1, sides - 1):
            add_face(
                bm, uv_layer, col_layer, (rn[0], rn[i], rn[i + 1]), tangents[-1],
                material, colors=[colors[-1]] * 3, uv_mode=uv_mode,
            )


# ---------------------------------------------------------------------------
# 1) pp_stone_wall — Modular 6.0 m Alpine Dry-Stone Roadside Wall
# ---------------------------------------------------------------------------


def build_stone_wall(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    """Modular 6.0 m alpine dry-stone wall along glTF X (-3.00..+3.00 m):
    - Slightly battered dry-stone granite body (0.85 m wide at Z=0 -> 0.68 m at Z=0.96 m)
    - Subtle organic faceted wall bays + 4 proud projecting dry-stone header blocks
    - 7 chunky hand-laid faceted coping/capstones rising to ~1.15 m
    - Two slightly proud chamfered stone end piers (1.30 m tall) with overhanging
      beveled pyramidal caps kissing exact X = +-3.00 m
    - Solid buried stone foundation extending down to glTF Y = -1.20 m."""
    mesh = bpy.data.meshes.new("pp_stone_wall")
    obj = bpy.data.objects.new("pp_stone_wall", mesh)
    bpy.context.collection.objects.link(obj)
    # Single Stone material -> single draw call when chaining dozens along village lanes
    obj.data.materials.append(mats["Stone"])
    m_stone = 0

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Warm-cool alpine AO tones (strictly >= 0.72 sRGB -> rich depth, zero black crush)
    c_root = (0.72, 0.74, 0.77, 1.0)
    c_ground = (0.83, 0.85, 0.88, 1.0)
    c_mid = (0.93, 0.94, 0.96, 1.0)
    c_eave = (0.80, 0.82, 0.85, 1.0)  # Subtle cool AO crease tucked under overhanging coping
    c_cap_b = (0.92, 0.93, 0.95, 1.0)
    c_cap_t = (1.00, 1.00, 1.00, 1.0)

    # 1) Main battered dry-stone wall body + buried foundation (X = -2.42..+2.42 m)
    # Tucked 4 cm cleanly inside the inner faces of the end piers (no coplanar z-fighting).
    # Divided into 4 organic faceted bays along X so light breaks across dry-stone facets.
    x_stations = (-2.42, -1.22, 0.00, 1.22, 2.42)
    # Deterministic gentle hand-built dry-stone batter modulation on interior bays (in metres)
    y_jitter_mid = (0.000, 0.016, -0.014, 0.014, 0.000)
    y_jitter_top = (0.000, -0.010, 0.012, -0.008, 0.000)

    # Vertical profile stations: (z, half_width_y, col, jitter_vec)
    # At Z = 0.00: 2 * 0.425 = 0.850 m wide EXACT!
    # At Z = 0.96: 2 * 0.340 = 0.680 m wide EXACT!
    z_profile = [
        (WALL_ROOT_Z, 0.470, c_root, (0.0, 0.0, 0.0, 0.0, 0.0)),
        (0.00, 0.425, c_ground, (0.0, 0.0, 0.0, 0.0, 0.0)),
        (0.48, 0.388, c_mid, y_jitter_mid),
        (WALL_BODY_TOP_Z, 0.340, c_eave, y_jitter_top),
    ]

    # Build front (-Y) and back (+Y) battered dry-stone faces
    n_x = len(x_stations)
    n_z = len(z_profile)
    for side in (-1.0, 1.0):
        for iz in range(n_z - 1):
            z0, hy0, c0, j0 = z_profile[iz]
            z1, hy1, c1, j1 = z_profile[iz + 1]
            for ix in range(n_x - 1):
                xa, xb = x_stations[ix], x_stations[ix + 1]
                ya0 = side * (hy0 + j0[ix] * side)
                yb0 = side * (hy0 + j0[ix + 1] * side)
                ya1 = side * (hy1 + j1[ix] * side)
                yb1 = side * (hy1 + j1[ix + 1] * side)
                quad = (
                    Vector((xa, ya0, z0)),
                    Vector((xb, yb0, z0)),
                    Vector((xb, yb1, z1)),
                    Vector((xa, ya1, z1)),
                )
                add_face(
                    bm, uv, col, quad, (0.0, side, 0.0), m_stone,
                    colors=[c0, c0, c1, c1], uv_mode="stone",
                )

    # Bottom buried footing closure & wall body top seat under coping
    for ix in range(n_x - 1):
        xa, xb = x_stations[ix], x_stations[ix + 1]
        # Bottom face at Z = -1.20
        hy_b = z_profile[0][1]
        add_face(
            bm, uv, col,
            (
                Vector((xa, -hy_b, WALL_ROOT_Z)),
                Vector((xa, hy_b, WALL_ROOT_Z)),
                Vector((xb, hy_b, WALL_ROOT_Z)),
                Vector((xb, -hy_b, WALL_ROOT_Z)),
            ),
            (0.0, 0.0, -1.0), m_stone, colors=[c_root] * 4, uv_mode="stone",
        )
        # Top seat at Z = 0.96
        hy_t = z_profile[-1][1]
        ja, jb = y_jitter_top[ix], y_jitter_top[ix + 1]
        add_face(
            bm, uv, col,
            (
                Vector((xa, -(hy_t - ja), WALL_BODY_TOP_Z)),
                Vector((xb, -(hy_t - jb), WALL_BODY_TOP_Z)),
                Vector((xb, hy_t + jb, WALL_BODY_TOP_Z)),
                Vector((xa, hy_t + ja, WALL_BODY_TOP_Z)),
            ),
            (0.0, 0.0, 1.0), m_stone, colors=[c_eave] * 4, uv_mode="stone",
        )

    # 2) 4 course-aligned projecting dry-stone "through-stone" header blocks on alternating faces
    # Aligned with STONE_BLOCK_H = 0.24 m courses so they read as larger hand-picked granite
    # tie-stones built directly into the dry-stone wall rather than stuck-on patches.
    headers = [
        # (cx, side, z0, z1, hx, proud_y, r_tint, g_tint, b_tint)
        (-1.42, -1.0, 0.48, 0.72, 0.24, 0.032, 0.96, 0.95, 0.92),
        (0.62, -1.0, 0.24, 0.48, 0.27, 0.034, 0.89, 0.91, 0.95),
        (-0.56, 1.0, 0.48, 0.72, 0.26, 0.032, 0.94, 0.95, 0.96),
        (1.44, 1.0, 0.24, 0.48, 0.24, 0.032, 0.92, 0.91, 0.89),
    ]
    for cx, side, z0, z1, hx, proud, rt, gt, bt in headers:
        # Interpolate wall half-width at header midpoint so block embeds 6 cm cleanly
        t_z = 0.5 * (z0 + z1) / WALL_BODY_TOP_Z
        wall_hy = 0.425 + (0.340 - 0.425) * t_z
        y_in = side * (wall_hy - 0.06)
        y_out = side * (wall_hy + proud)
        cy = 0.5 * (y_in + y_out)
        hy = abs(y_out - y_in) * 0.5
        cb = (0.82 * rt, 0.84 * gt, 0.87 * bt, 1.0)
        ct = (0.98 * rt, 0.99 * gt, 1.00 * bt, 1.0)
        add_frustum(
            bm, uv, col, cx, cy, z0, z1,
            hx, hy, hx * 0.86, hy * 0.80,
            m_stone, cb, ct, uv_mode="carved",
            skip_side=(2 if side < 0 else 0),
        )

    # 3) 7 chunky hand-laid faceted coping / capstones along the top (Z = 0.94..~1.15 m)
    # Overhang the 0.68 m wall top cleanly to ~0.76 m wide, with small dry-stone
    # joints and subtle varied heights & warm/cool granite tints.
    cap_specs = [
        # (x_start, x_end, top_z, hy_bot, hy_top, r_t, g_t, b_t)
        (-2.34, -1.73, 1.145, 0.382, 0.320, 0.97, 0.96, 0.94),
        (-1.71, -0.99, 1.160, 0.388, 0.330, 1.00, 1.00, 1.00),
        (-0.97, -0.34, 1.135, 0.378, 0.315, 0.91, 0.93, 0.96),
        (-0.32, 0.42, 1.164, 0.390, 0.332, 0.99, 0.98, 0.96),
        (0.44, 1.06, 1.140, 0.380, 0.318, 0.92, 0.94, 0.97),
        (1.08, 1.77, 1.158, 0.386, 0.328, 1.00, 0.99, 0.98),
        (1.79, 2.34, 1.146, 0.382, 0.322, 0.95, 0.96, 0.98),
    ]
    for xa, xb, z_top, hy0, hy1, rt, gt, bt in cap_specs:
        cx = 0.5 * (xa + xb)
        hx0 = 0.5 * (xb - xa)
        hx1 = hx0 - 0.032  # Crisp faceted chamfer bevel along every stone joint
        cb = (c_cap_b[0] * rt, c_cap_b[1] * gt, c_cap_b[2] * bt, 1.0)
        ct = (c_cap_t[0] * rt, c_cap_t[1] * gt, c_cap_t[2] * bt, 1.0)
        add_frustum(
            bm, uv, col, cx, 0.0,
            WALL_BODY_TOP_Z - 0.015, z_top,
            hx0, hy0, hx1, hy1,
            m_stone, cb, ct, uv_mode="carved",
            cap_bottom=True, cap_top=True,
        )

    # 4) Two slightly proud chamfered stone end piers (X outer edge EXACT +-3.000 m,
    # peak height EXACT 1.300 m, buried root down to -1.200 m).
    # Pier centre at +-2.66 m -> cap eave hx = 0.34 m hits EXACT +-3.000 m!
    for side in (-1.0, 1.0):
        px = side * 2.66

        # 8-sided chamfered pier stack
        r_root = chamfer_ring_pts(px, 0.0, 0.32, 0.52, 0.055, WALL_ROOT_Z)
        r_gnd = chamfer_ring_pts(px, 0.0, 0.30, 0.48, 0.050, 0.00)
        r_top = chamfer_ring_pts(px, 0.0, 0.275, 0.425, 0.045, 1.10)
        # Overhanging beveled stone cap slab (outer X = +-2.66 +- 0.34 = +-3.000 m EXACT!)
        r_cap0 = chamfer_ring_pts(px, 0.0, 0.34, 0.475, 0.055, 1.10)
        r_cap1 = chamfer_ring_pts(px, 0.0, 0.34, 0.475, 0.055, 1.175)
        r_peak = chamfer_ring_pts(px, 0.0, 0.085, 0.135, 0.022, WALL_PIER_TOP_Z)

        # Bottom root cap + buried root + above-ground battered dry-stone pier shaft
        add_ring_cap(bm, uv, col, r_root, False, m_stone, c_root, uv_mode="stone")
        add_loft_ring(bm, uv, col, r_root, r_gnd, px, 0.0, m_stone, c_root, c_ground, "stone")
        add_loft_ring(bm, uv, col, r_gnd, r_top, px, 0.0, m_stone, c_ground, c_eave, "stone")

        # Overhanging dressed-granite beveled pyramidal pier cap
        add_loft_ring(bm, uv, col, r_top, r_cap0, px, 0.0, m_stone, c_eave, c_cap_b, "carved")
        add_loft_ring(bm, uv, col, r_cap0, r_cap1, px, 0.0, m_stone, c_cap_b, c_cap_t, "carved")
        add_loft_ring(bm, uv, col, r_cap1, r_peak, px, 0.0, m_stone, c_cap_b, c_cap_t, "carved")
        add_ring_cap(bm, uv, col, r_peak, True, m_stone, c_cap_t, uv_mode="carved")

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


def _build_pierless_stone_wall(
    mats: dict[str, bpy.types.Material],
    asset_id: str,
    mossy: bool,
) -> bpy.types.Object:
    """Drop-in 6.00 m pier-less dry-stone wall variant along glTF X (-3.00..+3.00 m)."""
    mesh = bpy.data.meshes.new(asset_id)
    obj = bpy.data.objects.new(asset_id, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mats["Stone"])
    m_stone = 0

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    c_root = (0.72, 0.74, 0.77, 1.0)
    c_ground = (0.80, 0.86, 0.82, 1.0) if mossy else (0.83, 0.85, 0.88, 1.0)
    c_mid = (0.91, 0.94, 0.92, 1.0) if mossy else (0.93, 0.94, 0.96, 1.0)
    c_eave = (0.79, 0.83, 0.82, 1.0) if mossy else (0.80, 0.82, 0.85, 1.0)
    c_cap_b = (0.90, 0.93, 0.92, 1.0) if mossy else (0.92, 0.93, 0.95, 1.0)
    c_cap_t = (0.96, 0.99, 0.94, 1.0) if mossy else (1.00, 1.00, 1.00, 1.0)

    x_stations = (-WALL_HALF_LEN, -2.00, -1.00, 0.00, 1.00, 2.00, WALL_HALF_LEN)
    if mossy:
        y_jitter_mid = (0.000, -0.018, 0.020, -0.016, 0.018, -0.014, 0.000)
        y_jitter_top = (0.000, 0.012, -0.015, 0.014, -0.012, 0.010, 0.000)
        z_top_offsets = (0.000, -0.008, -0.018, -0.032, -0.014, 0.004, 0.000)
    else:
        y_jitter_mid = (0.000, 0.014, -0.012, 0.015, -0.013, 0.012, 0.000)
        y_jitter_top = (0.000, -0.008, 0.010, -0.009, 0.010, -0.008, 0.000)
        z_top_offsets = (0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000)

    z_profile = [
        (WALL_ROOT_Z, 0.470, c_root, (0.0,) * 7, (0.0,) * 7),
        (0.00, 0.425, c_ground, (0.0,) * 7, (0.0,) * 7),
        (0.48, 0.388, c_mid, y_jitter_mid, (0.0,) * 7),
        (WALL_BODY_TOP_Z, 0.340, c_eave, y_jitter_top, z_top_offsets),
    ]

    n_x = len(x_stations)
    n_z = len(z_profile)
    for side in (-1.0, 1.0):
        for iz in range(n_z - 1):
            z0, hy0, c0, j0, zo0 = z_profile[iz]
            z1, hy1, c1, j1, zo1 = z_profile[iz + 1]
            for ix in range(n_x - 1):
                xa, xb = x_stations[ix], x_stations[ix + 1]
                ya0 = side * (hy0 + j0[ix] * side)
                yb0 = side * (hy0 + j0[ix + 1] * side)
                ya1 = side * (hy1 + j1[ix] * side)
                yb1 = side * (hy1 + j1[ix + 1] * side)
                quad = (
                    Vector((xa, ya0, z0 + zo0[ix])),
                    Vector((xb, yb0, z0 + zo0[ix + 1])),
                    Vector((xb, yb1, z1 + zo1[ix + 1])),
                    Vector((xa, ya1, z1 + zo1[ix])),
                )
                add_face(
                    bm, uv, col, quad, (0.0, side, 0.0), m_stone,
                    colors=[c0, c0, c1, c1], uv_mode="stone",
                )

    for ix in range(n_x - 1):
        xa, xb = x_stations[ix], x_stations[ix + 1]
        hy_b = z_profile[0][1]
        add_face(
            bm, uv, col,
            (
                Vector((xa, -hy_b, WALL_ROOT_Z)),
                Vector((xa, hy_b, WALL_ROOT_Z)),
                Vector((xb, hy_b, WALL_ROOT_Z)),
                Vector((xb, -hy_b, WALL_ROOT_Z)),
            ),
            (0.0, 0.0, -1.0), m_stone, colors=[c_root] * 4, uv_mode="stone",
        )
        hy_t = z_profile[-1][1]
        ja, jb = y_jitter_top[ix], y_jitter_top[ix + 1]
        za = WALL_BODY_TOP_Z + z_top_offsets[ix]
        zb = WALL_BODY_TOP_Z + z_top_offsets[ix + 1]
        add_face(
            bm, uv, col,
            (
                Vector((xa, -(hy_t - ja), za)),
                Vector((xb, -(hy_t - jb), zb)),
                Vector((xb, hy_t + jb, zb)),
                Vector((xa, hy_t + ja, za)),
            ),
            (0.0, 0.0, 1.0), m_stone, colors=[c_eave] * 4, uv_mode="stone",
        )

    for end_idx, x_sign in ((0, -1.0), (n_x - 1, 1.0)):
        xe = x_stations[end_idx]
        for iz in range(n_z - 1):
            z0, hy0, c0, _, _ = z_profile[iz]
            z1, hy1, c1, _, _ = z_profile[iz + 1]
            pts = (
                (Vector((xe, hy0, z0)), Vector((xe, -hy0, z0)), Vector((xe, -hy1, z1)), Vector((xe, hy1, z1)))
                if x_sign < 0.0
                else (Vector((xe, -hy0, z0)), Vector((xe, hy0, z0)), Vector((xe, hy1, z1)), Vector((xe, -hy1, z1)))
            )
            add_face(bm, uv, col, pts, (x_sign, 0.0, 0.0), m_stone, colors=[c0, c0, c1, c1], uv_mode="stone")

    headers = (
        [
            (-2.12, -1.0, 0.48, 0.72, 0.26, 0.036, 0.92, 0.96, 0.90),
            (-0.78,  1.0, 0.24, 0.48, 0.28, 0.036, 0.90, 0.94, 0.93),
            ( 0.14, -1.0, 0.24, 0.48, 0.25, 0.035, 0.95, 0.96, 0.91),
            ( 1.08,  1.0, 0.48, 0.72, 0.27, 0.038, 0.88, 0.93, 0.90),
            ( 2.18, -1.0, 0.48, 0.72, 0.24, 0.034, 0.94, 0.95, 0.92),
        ]
        if mossy
        else [
            (-2.06, -1.0, 0.24, 0.48, 0.25, 0.032, 0.95, 0.95, 0.93),
            (-0.92,  1.0, 0.48, 0.72, 0.27, 0.034, 0.90, 0.92, 0.96),
            ( 0.36, -1.0, 0.48, 0.72, 0.26, 0.032, 0.97, 0.96, 0.93),
            ( 1.84,  1.0, 0.24, 0.48, 0.25, 0.033, 0.92, 0.93, 0.96),
        ]
    )
    for cx, side, z0, z1, hx, proud, rt, gt, bt in headers:
        t_z = 0.5 * (z0 + z1) / WALL_BODY_TOP_Z
        wall_hy = 0.425 + (0.340 - 0.425) * t_z
        y_in = side * (wall_hy - 0.06)
        y_out = side * (wall_hy + proud)
        cy = 0.5 * (y_in + y_out)
        hy = abs(y_out - y_in) * 0.5
        cb = (0.82 * rt, 0.84 * gt, 0.87 * bt, 1.0)
        ct = (0.98 * rt, 0.99 * gt, 1.00 * bt, 1.0)
        add_frustum(
            bm, uv, col, cx, cy, z0, z1,
            hx, hy, hx * 0.86, hy * 0.80,
            m_stone, cb, ct, uv_mode="carved",
            skip_side=(2 if side < 0 else 0),
        )

    cap_specs = (
        [
            (-2.98, -2.32, 1.148, 0.382, 0.320, 0.94, 0.98, 0.92),
            (-2.30, -1.62, 1.132, 0.386, 0.324, 0.98, 0.99, 0.95),
            (-1.60, -0.96, 1.116, 0.378, 0.314, 0.90, 0.95, 0.92),
            (-0.94, -0.26, 1.100, 0.376, 0.312, 0.92, 0.97, 0.90),
            (-0.24,  0.42, 1.096, 0.378, 0.315, 0.96, 0.98, 0.92),
            ( 0.44,  1.12, 1.122, 0.384, 0.322, 0.91, 0.96, 0.94),
            ( 1.14,  1.84, 1.160, 0.388, 0.328, 0.99, 0.99, 0.95),
            ( 1.86,  2.42, 1.142, 0.382, 0.320, 0.93, 0.97, 0.92),
            ( 2.44,  2.98, 1.150, 0.382, 0.322, 0.96, 0.98, 0.94),
        ]
        if mossy
        else [
            (-2.98, -2.34, 1.146, 0.382, 0.320, 0.97, 0.96, 0.94),
            (-2.32, -1.64, 1.160, 0.388, 0.328, 1.00, 1.00, 1.00),
            (-1.62, -0.96, 1.138, 0.378, 0.316, 0.92, 0.94, 0.97),
            (-0.94, -0.26, 1.164, 0.390, 0.332, 0.99, 0.98, 0.96),
            (-0.24,  0.44, 1.142, 0.380, 0.318, 0.93, 0.95, 0.98),
            ( 0.46,  1.14, 1.158, 0.386, 0.328, 1.00, 0.99, 0.98),
            ( 1.16,  1.82, 1.136, 0.378, 0.316, 0.91, 0.93, 0.96),
            ( 1.84,  2.42, 1.156, 0.386, 0.326, 0.98, 0.98, 0.97),
            ( 2.44,  2.98, 1.148, 0.382, 0.322, 0.95, 0.96, 0.98),
        ]
    )
    for xa, xb, z_top, hy0, hy1, rt, gt, bt in cap_specs:
        cx = 0.5 * (xa + xb)
        hx0 = 0.5 * (xb - xa)
        hx1 = hx0 - 0.030
        cb = (c_cap_b[0] * rt, c_cap_b[1] * gt, c_cap_b[2] * bt, 1.0)
        ct = (c_cap_t[0] * rt, c_cap_t[1] * gt, c_cap_t[2] * bt, 1.0)
        add_frustum(
            bm, uv, col, cx, 0.0,
            WALL_BODY_TOP_Z - 0.055 if mossy else WALL_BODY_TOP_Z - 0.015,
            z_top,
            hx0, hy0, hx1, hy1,
            m_stone, cb, ct, uv_mode="carved",
            cap_bottom=True, cap_top=True,
        )

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


def build_stone_wall_continuous(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    return _build_pierless_stone_wall(mats, "pp_stone_wall_continuous", mossy=False)


def build_stone_wall_mossy(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    return _build_pierless_stone_wall(mats, "pp_stone_wall_mossy", mossy=True)


# ---------------------------------------------------------------------------
# 2) pp_fountain — Carved Alpine Village Square Water Trough & Spout
# ---------------------------------------------------------------------------


def build_fountain(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    """Classic Swiss/Tyrolean carved granite village square water trough
    (~2.60 m x 1.50 m, 0.85 m rim height) with recessed glacier-teal stylized
    matte water basin (#5BA4BA), flanked by a 1.95 m chamfered stone fountain
    pillar with beveled cap, sun-gold finial, forged-iron (#28354A) curved
    spout + brace, subtle faceted parabolic water arc, and solid buried stone
    footing down to glTF Y = -0.80 m."""
    mesh = bpy.data.meshes.new("pp_fountain")
    obj = bpy.data.objects.new("pp_fountain", mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mats["Stone"])   # slot 0
    obj.data.materials.append(mats["Accent"])  # slot 1
    m_stone, m_accent = 0, 1

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Granite AO tones (strictly >= 0.72 sRGB)
    c_st_root = (0.72, 0.74, 0.77, 1.0)
    c_st_plinth = (0.84, 0.86, 0.89, 1.0)
    c_st_wall = (0.93, 0.94, 0.96, 1.0)
    c_st_under = (0.81, 0.83, 0.86, 1.0)
    c_st_rim = (1.00, 1.00, 1.00, 1.0)
    c_st_inner = (0.78, 0.83, 0.88, 1.0)  # Cool alpine shade inside carved water basin

    # Accent tones compensated for ~0.845 matte accent texture
    c_water_edge = accent_rgba(HEX_WATER_DEEP, 0.96)
    c_water_mid = accent_rgba(HEX_WATER, 1.00)
    c_water_foam = accent_rgba(HEX_WATER_FOAM, 1.00)
    c_iron_b = accent_rgba(HEX_IRON, 0.95)
    c_iron_t = accent_rgba(HEX_IRON, 1.06)
    c_sun_b = accent_rgba(HEX_SUN, 0.90)
    c_sun_t = accent_rgba(HEX_SUN, 1.02)

    # Trough centred slightly right of origin (X = +0.06 m) so trough + -X flanking
    # pillar sit symmetrically balanced around X = 0.0 m!
    # Trough outer rim: X = -1.24..+1.36 m (2.60 m long), Y = -0.75..+0.75 m (1.50 m wide)
    tx = 0.06
    t_hx_rim = 1.30
    t_hy_rim = 0.75

    # 1) Solid buried stone footing (Z = -0.80..0.00 m) & stepped plaza curb (Z = 0.00..0.14 m)
    # Supports both the carved trough and the flanking stone pillar cleanly.
    r_f0 = chamfer_ring_pts(0.0, 0.0, 1.44, 0.82, 0.14, FOUNT_ROOT_Z)
    r_f1 = chamfer_ring_pts(0.0, 0.0, 1.39, 0.78, 0.13, 0.00)
    r_f2 = chamfer_ring_pts(0.0, 0.0, 1.38, 0.77, 0.13, 0.11)
    r_f3 = chamfer_ring_pts(tx, 0.0, 1.24, 0.69, 0.11, 0.14)

    add_ring_cap(bm, uv, col, r_f0, False, m_stone, c_st_root, uv_mode="stone")
    add_loft_ring(bm, uv, col, r_f0, r_f1, 0.0, 0.0, m_stone, c_st_root, c_st_plinth, "stone")
    add_loft_ring(bm, uv, col, r_f1, r_f2, 0.0, 0.0, m_stone, c_st_plinth, c_st_wall, "carved")
    add_loft_ring(bm, uv, col, r_f2, r_f3, tx, 0.0, m_stone, c_st_wall, c_st_plinth, "carved")

    # 2) Carved chamfered granite trough body (Z = 0.14..0.85 m)
    # Gentle outward-battered stone trough walls + projecting beveled coping rim +
    # deep recessed inner stone walls descending cleanly below water level.
    r_t_bot = r_f3
    r_t_top = chamfer_ring_pts(tx, 0.0, 1.26, 0.71, 0.11, 0.76)
    r_rim_o0 = chamfer_ring_pts(tx, 0.0, t_hx_rim, t_hy_rim, 0.12, 0.76)
    r_rim_o1 = chamfer_ring_pts(tx, 0.0, t_hx_rim, t_hy_rim, 0.12, 0.825)
    r_rim_top = chamfer_ring_pts(tx, 0.0, t_hx_rim - 0.04, t_hy_rim - 0.04, 0.11, FOUNT_RIM_Z)
    r_rim_in = chamfer_ring_pts(tx, 0.0, t_hx_rim - 0.19, t_hy_rim - 0.18, 0.08, FOUNT_RIM_Z - 0.015)
    r_basin_b = chamfer_ring_pts(tx, 0.0, t_hx_rim - 0.21, t_hy_rim - 0.20, 0.075, FOUNT_WATER_Z - 0.08)

    add_loft_ring(bm, uv, col, r_t_bot, r_t_top, tx, 0.0, m_stone, c_st_plinth, c_st_under, "carved")
    add_loft_ring(bm, uv, col, r_t_top, r_rim_o0, tx, 0.0, m_stone, c_st_under, c_st_wall, "carved")
    add_loft_ring(bm, uv, col, r_rim_o0, r_rim_o1, tx, 0.0, m_stone, c_st_wall, c_st_rim, "carved")
    add_loft_ring(bm, uv, col, r_rim_o1, r_rim_top, tx, 0.0, m_stone, c_st_wall, c_st_rim, "carved")
    # Rim top lip sloping gently into carved basin (inward=True -> normal +Z & slightly inward)
    add_loft_ring(bm, uv, col, r_rim_top, r_rim_in, tx, 0.0, m_stone, c_st_rim, c_st_wall, "carved", inward=True)
    # Recessed inner carved stone walls (strictly inward-facing!)
    add_loft_ring(bm, uv, col, r_rim_in, r_basin_b, tx, 0.0, m_stone, c_st_wall, c_st_inner, "carved", inward=True)

    # 2b) Carved granite relief apron panels on front (-Y) and back (+Y) trough walls
    # Adds crisp Swiss/Tyrolean carved-stone detail & shadow relief under matte lighting.
    for side in (-1.0, 1.0):
        y_in = side * 0.67
        y_out = side * 0.728
        cy_p = 0.5 * (y_in + y_out)
        hy_p = abs(y_out - y_in) * 0.5
        add_frustum(
            bm, uv, col, tx + 0.08, cy_p, 0.25, 0.66,
            0.84, hy_p, 0.78, hy_p * 0.72,
            m_stone, c_st_under, c_st_rim, uv_mode="carved",
            skip_side=(2 if side < 0 else 0),
        )

    # 3) Recessed stylized matte glacier-teal water basin (#5BA4BA) at Z = 0.73 m
    # Concentric splash ripple rings centered right where the water arc lands!
    splash_x = -0.22
    splash_y = 0.0
    r_water_out = chamfer_ring_pts(tx, 0.0, t_hx_rim - 0.195, t_hy_rim - 0.185, 0.078, FOUNT_WATER_Z)
    r_rip_out = regular_ring_pts(splash_x, splash_y, 0.24, 8, FOUNT_WATER_Z + 0.008, phase=-0.75 * math.pi)
    r_rip_in = regular_ring_pts(splash_x, splash_y, 0.095, 8, FOUNT_WATER_Z + 0.022, phase=-0.75 * math.pi)

    for i in range(8):
        j = (i + 1) % 8
        add_face(
            bm, uv, col,
            (r_water_out[i], r_water_out[j], r_rip_out[j], r_rip_out[i]),
            (0.0, 0.0, 1.0), m_accent,
            colors=[c_water_edge, c_water_edge, c_water_mid, c_water_mid],
            uv_mode="accent",
        )
        add_face(
            bm, uv, col,
            (r_rip_out[i], r_rip_out[j], r_rip_in[j], r_rip_in[i]),
            (0.0, 0.0, 1.0), m_accent,
            colors=[c_water_mid, c_water_mid, c_water_foam, c_water_foam],
            uv_mode="accent",
        )
    add_ring_cap(bm, uv, col, r_rip_in, True, m_accent, c_water_foam, uv_mode="accent")

    # 4) Tall chamfered stone fountain pillar flanking the -X end (Z = 0.11..1.77 m)
    # Centred at X = -1.12 m, integrated boldly astride the -X trough rim.
    px = -1.12
    r_p_base0 = chamfer_ring_pts(px, 0.0, 0.27, 0.30, 0.060, 0.11)
    r_p_base1 = chamfer_ring_pts(px, 0.0, 0.255, 0.285, 0.056, 0.87)
    r_p_neck0 = chamfer_ring_pts(px, 0.0, 0.215, 0.225, 0.048, 0.93)
    r_p_shaft1 = chamfer_ring_pts(px, 0.0, 0.185, 0.195, 0.042, 1.61)
    # Overhanging beveled stone capital / cap (Z = 1.61..1.77 m)
    r_p_cap0 = chamfer_ring_pts(px, 0.0, 0.265, 0.275, 0.055, 1.62)
    r_p_cap1 = chamfer_ring_pts(px, 0.0, 0.265, 0.275, 0.055, 1.69)
    r_p_cap2 = chamfer_ring_pts(px, 0.0, 0.110, 0.115, 0.025, 1.77)

    add_loft_ring(bm, uv, col, r_p_base0, r_p_base1, px, 0.0, m_stone, c_st_plinth, c_st_wall, "carved")
    add_loft_ring(bm, uv, col, r_p_base1, r_p_neck0, px, 0.0, m_stone, c_st_wall, c_st_rim, "carved")
    add_loft_ring(bm, uv, col, r_p_neck0, r_p_shaft1, px, 0.0, m_stone, c_st_wall, c_st_under, "carved")
    add_loft_ring(bm, uv, col, r_p_shaft1, r_p_cap0, px, 0.0, m_stone, c_st_under, c_st_wall, "carved")
    add_loft_ring(bm, uv, col, r_p_cap0, r_p_cap1, px, 0.0, m_stone, c_st_wall, c_st_rim, "carved")
    add_loft_ring(bm, uv, col, r_p_cap1, r_p_cap2, px, 0.0, m_stone, c_st_wall, c_st_rim, "carved")
    add_ring_cap(bm, uv, col, r_p_cap2, True, m_stone, c_st_rim, uv_mode="carved")

    # 5) Forged-iron mounting collar band wrapping pillar at spout height (Z = 1.25..1.35 m)
    r_ib0 = chamfer_ring_pts(px, 0.0, 0.214, 0.224, 0.048, 1.25)
    r_ib1 = chamfer_ring_pts(px, 0.0, 0.212, 0.222, 0.048, 1.35)
    r_ib_in0 = chamfer_ring_pts(px, 0.0, 0.190, 0.200, 0.043, 1.25)
    r_ib_in1 = chamfer_ring_pts(px, 0.0, 0.188, 0.198, 0.043, 1.35)
    add_loft_ring(bm, uv, col, r_ib_in0, r_ib0, px, 0.0, m_accent, c_iron_b, c_iron_b, "accent")
    add_loft_ring(bm, uv, col, r_ib0, r_ib1, px, 0.0, m_accent, c_iron_b, c_iron_t, "accent")
    add_loft_ring(bm, uv, col, r_ib1, r_ib_in1, px, 0.0, m_accent, c_iron_t, c_iron_t, "accent")

    # 6) Sun-gold (#FFD166) faceted alpine finial atop the beveled stone cap (Z = 1.77..1.95 m)
    r_fn0 = regular_ring_pts(px, 0.0, 0.068, 6, 1.77)
    r_fn1 = regular_ring_pts(px, 0.0, 0.044, 6, 1.805)
    r_fn2 = regular_ring_pts(px, 0.0, 0.084, 6, 1.865)
    r_fn3 = regular_ring_pts(px, 0.0, 0.056, 6, 1.915)
    r_fn4 = regular_ring_pts(px, 0.0, 0.016, 6, FOUNT_PILLAR_TOP_Z)
    add_loft_ring(bm, uv, col, r_fn0, r_fn1, px, 0.0, m_accent, c_sun_b, c_sun_b, "accent")
    add_loft_ring(bm, uv, col, r_fn1, r_fn2, px, 0.0, m_accent, c_sun_b, c_sun_t, "accent")
    add_loft_ring(bm, uv, col, r_fn2, r_fn3, px, 0.0, m_accent, c_sun_t, c_sun_t, "accent")
    add_loft_ring(bm, uv, col, r_fn3, r_fn4, px, 0.0, m_accent, c_sun_t, c_sun_t, "accent")
    add_ring_cap(bm, uv, col, r_fn4, True, m_accent, c_sun_t, uv_mode="accent")

    # 7) Forged-iron (#28354A) curved alpine spout projecting into the trough (+X)
    # Emerges from the iron collar band at X = -0.92 m, Z = 1.30 m and curves gently
    # out and down to a clean nozzle mouth at X = -0.46 m, Z = 1.19 m.
    spout_pts = [
        Vector((-0.94, 0.0, 1.300)),
        Vector((-0.80, 0.0, 1.315)),
        Vector((-0.64, 0.0, 1.285)),
        Vector((-0.51, 0.0, 1.235)),
        Vector((-0.45, 0.0, 1.185)),
    ]
    spout_radii = [0.052, 0.036, 0.032, 0.028, 0.024]
    spout_cols = [c_iron_b, c_iron_t, c_iron_t, c_iron_t, c_iron_b]
    add_curved_tube(
        bm, uv, col, spout_pts, spout_radii, sides=6,
        material=m_accent, colors=spout_cols, uv_mode="accent",
        cap_start=False, cap_end=True,
    )

    # Diagonal forged-iron under-brace supporting the curved spout (classic alpine craft)
    brace_pts = [
        Vector((-0.93, 0.0, 1.11)),
        Vector((-0.66, 0.0, 1.275)),
    ]
    add_curved_tube(
        bm, uv, col, brace_pts, [0.022, 0.018], sides=4,
        material=m_accent, colors=[c_iron_b, c_iron_t], uv_mode="accent",
        cap_start=False, cap_end=True,
    )

    # 8) Subtle faceted parabolic water arc falling from spout mouth into the splash ripple
    # Starts tucked 1 cm inside the spout mouth (-0.455, 0, 1.188) and lands cleanly
    # below the Z = 0.71 water surface at (-0.22, 0, 0.68) so it never floats!
    arc_pts = []
    arc_radii = []
    arc_cols = []
    n_arc = 5
    for k in range(n_arc + 1):
        t = k / n_arc
        ax = -0.455 + (splash_x - (-0.455)) * t
        az = 1.188 - 0.085 * t - 0.423 * (t * t)
        arc_pts.append(Vector((ax, 0.0, az)))
        arc_radii.append(0.019 + 0.011 * t)
        # Blend from glacier teal at spout mouth to bright aerated splash foam at basin
        w_col = (
            c_water_mid[0] * (1.0 - t) + c_water_foam[0] * t,
            c_water_mid[1] * (1.0 - t) + c_water_foam[1] * t,
            c_water_mid[2] * (1.0 - t) + c_water_foam[2] * t,
            1.0,
        )
        arc_cols.append(w_col)
    add_curved_tube(
        bm, uv, col, arc_pts, arc_radii, sides=5,
        material=m_accent, colors=arc_cols, uv_mode="accent",
        cap_start=False, cap_end=False,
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

    # Point external URIs strictly to ../textures/village_props_*.png and remove stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "accent" in raw:
            name = "village_props_accent.png"
        else:
            name = "village_props_stone.png"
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

    # Ensure zero translation / rotation / scale on exported nodes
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
    """Verify exported glTF Y-up bounds, outward normals, matte materials,
    zero node transforms, and linear COLOR_0 (no COLOR_1)."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    # Zero node transform check
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"{asset_id}: unexpected node transform '{k}'"

    # Strict PBR material checks
    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE", f"{asset_id}: alphaMode != OPAQUE"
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
    assert c0_min < 0.90 and c0_max > 0.50, (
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
        assert hits > 0 and wrong == 0, (
            f"{asset_id} normal check '{label}' FAILED (hits={hits}, wrong={wrong})"
        )

    # Model-specific bounds, budgets & outward-normal checks in glTF Y-up space
    # Reminder: Blender (x, y, z) -> glTF (x, z, -y)
    if asset_id == "pp_stone_wall":
        assert abs(mins[0] - (-3.00)) < 0.005 and abs(maxs[0] - 3.00) < 0.005, (
            f"stone_wall X bounds [{mins[0]:.4f}, {maxs[0]:.4f}] != [-3.0, +3.0]"
        )
        assert abs(mins[1] - WALL_ROOT_Z) < 0.01, f"stone_wall root min Y={mins[1]}"
        assert abs(maxs[1] - WALL_PIER_TOP_Z) < 0.01, f"stone_wall pier max Y={maxs[1]}"
        assert 180 <= total_tris <= 450, f"stone_wall tris={total_tris} outside 180..450"

        check_dir("wall_front", "Stone", lambda c: abs(c[0]) < 2.2 and 0.1 < c[1] < 0.9 and c[2] > 0.30, axis=2, sign=1.0)
        check_dir("wall_back", "Stone", lambda c: abs(c[0]) < 2.2 and 0.1 < c[1] < 0.9 and c[2] < -0.30, axis=2, sign=-1.0)
        check_dir("capstone_tops", "Stone", lambda c: abs(c[0]) < 2.3 and c[1] > 1.12, axis=1, sign=1.0)
        check_dir("left_pier_outer", "Stone", lambda c: c[0] < -2.90 and 0.1 < c[1] < 1.05, axis=0, sign=-1.0)
        check_dir("right_pier_outer", "Stone", lambda c: c[0] > 2.90 and 0.1 < c[1] < 1.05, axis=0, sign=1.0)
        check_dir("pier_cap_tops", "Stone", lambda c: abs(c[0]) > 2.4 and c[1] > 1.29, axis=1, sign=1.0)
        check_dir("root_bottom", "Stone", lambda c: c[1] < WALL_ROOT_Z + 0.01, axis=1, sign=-1.0)

    elif asset_id in ("pp_stone_wall_continuous", "pp_stone_wall_mossy"):
        assert abs(mins[0] - (-3.00)) < 0.005 and abs(maxs[0] - 3.00) < 0.005, (
            f"{asset_id} X bounds [{mins[0]:.4f}, {maxs[0]:.4f}] != [-3.0, +3.0]"
        )
        assert abs(mins[1] - WALL_ROOT_Z) < 0.01, f"{asset_id} root min Y={mins[1]}"
        assert 1.12 <= maxs[1] <= 1.22, f"{asset_id} cap max Y={maxs[1]}"
        assert 140 <= total_tris <= 420, f"{asset_id} tris={total_tris} outside 140..420"

        check_dir("wall_front", "Stone", lambda c: abs(c[0]) < 2.8 and 0.1 < c[1] < 0.9 and c[2] > 0.30, axis=2, sign=1.0)
        check_dir("wall_back", "Stone", lambda c: abs(c[0]) < 2.8 and 0.1 < c[1] < 0.9 and c[2] < -0.30, axis=2, sign=-1.0)
        check_dir("capstone_tops", "Stone", lambda c: abs(c[0]) < 2.9 and c[1] > 1.08, axis=1, sign=1.0)
        check_dir("left_end", "Stone", lambda c: c[0] < -2.99 and 0.1 < c[1] < 0.9, axis=0, sign=-1.0)
        check_dir("right_end", "Stone", lambda c: c[0] > 2.99 and 0.1 < c[1] < 0.9, axis=0, sign=1.0)
        check_dir("root_bottom", "Stone", lambda c: c[1] < WALL_ROOT_Z + 0.01, axis=1, sign=-1.0)

    elif asset_id == "pp_fountain":
        assert abs(mins[1] - FOUNT_ROOT_Z) < 0.01, f"fountain footing min Y={mins[1]}"
        assert 1.90 <= maxs[1] <= 2.02, f"fountain top max Y={maxs[1]} outside 1.90..2.02"
        assert 220 <= total_tris <= 550, f"fountain tris={total_tris} outside 220..550"

        check_dir("trough_front", "Stone", lambda c: -0.7 < c[0] < 1.1 and 0.2 < c[1] < 0.72 and c[2] > 0.65, axis=2, sign=1.0)
        check_dir("trough_back", "Stone", lambda c: -0.7 < c[0] < 1.1 and 0.2 < c[1] < 0.72 and c[2] < -0.65, axis=2, sign=-1.0)
        check_dir("trough_right", "Stone", lambda c: c[0] > 1.25 and 0.2 < c[1] < 0.72 and abs(c[2]) < 0.5, axis=0, sign=1.0)
        check_dir("basin_inner_front", "Stone", lambda c: -0.5 < c[0] < 1.0 and 0.64 < c[1] < 0.82 and 0.48 < c[2] < 0.60, axis=2, sign=-1.0)
        check_dir("basin_inner_back", "Stone", lambda c: -0.5 < c[0] < 1.0 and 0.64 < c[1] < 0.82 and -0.60 < c[2] < -0.48, axis=2, sign=1.0)
        check_dir("basin_inner_right", "Stone", lambda c: 1.05 < c[0] < 1.22 and 0.64 < c[1] < 0.82 and abs(c[2]) < 0.45, axis=0, sign=-1.0)
        check_dir("water_surface", "Accent", lambda c: -0.8 < c[0] < 1.15 and 0.72 <= c[1] <= 0.77, axis=1, sign=1.0)
        check_dir("pillar_front", "Stone", lambda c: -1.3 < c[0] < -0.9 and 1.0 < c[1] < 1.55 and c[2] > 0.16, axis=2, sign=1.0)
        check_dir("pillar_back", "Stone", lambda c: -1.3 < c[0] < -0.9 and 1.0 < c[1] < 1.55 and c[2] < -0.16, axis=2, sign=-1.0)
        check_dir("footing_bottom", "Stone", lambda c: c[1] < FOUNT_ROOT_Z + 0.01, axis=1, sign=-1.0)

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
# Cycles studio preview render (3/4 views + translucent Z = 0 datum plane)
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


def render_preview(wall: bpy.types.Object, fountain: bpy.types.Object) -> str:
    """Clean Cycles studio render showing pp_stone_wall (left, angled 3/4) and
    pp_fountain (right, angled 3/4 to reveal the carved basin, glacier-teal
    water, chamfered pillar, forged-iron spout, water arc, and sun-gold finial)
    resting on a translucent alpine meadow plane at Z = 0 showing buried roots."""
    out_path = os.path.join(PREVIEW_DIR, "pp_village_props.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    created = []
    placements = [
        # (src, x, y, yaw_deg, name)
        (wall, -2.15, 0.20, 22.0, "wall_show"),
        (fountain, 2.95, -0.08, -24.0, "fountain_show"),
    ]
    for src, x, y, yaw_deg, name in placements:
        dup = src.copy()
        dup.name = name
        dup.location = (x, y, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    # Translucent alpine meadow ground plane at Z = 0.0 m so buried foundations stay visible
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (11.5, 4.4, 1.0)
    gplane.data.materials.append(_make_simple_mat("GroundDatum", (0.28, 0.42, 0.22, 1.0), alpha=0.40))
    created.append(gplane)

    # Crisp thin white Z = 0 datum line along the front edge of the ground plane
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -2.18, 0.0))
    dline = bpy.context.active_object
    dline.scale = (11.5, 0.022, 0.022)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95))
    created.append(dline)

    bpy.context.view_layer.update()

    scene = bpy.context.scene
    scene.render.resolution_x = 1800
    scene.render.resolution_y = 960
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

    # Key morning sun from front-left-above
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-32))

    # Cool alpine sky fill from front-right
    bpy.ops.object.light_add(type="AREA", location=(8.0, -12.0, 6.5))
    fill = bpy.context.active_object
    fill.data.energy = 360.0
    fill.data.size = 12.0
    fill.data.color = (0.85, 0.92, 1.0)
    fill.rotation_euler = (math.radians(66), 0.0, math.radians(28))

    # Slightly elevated 3/4 camera so both the recessed fountain water basin AND
    # buried foundations down to Z = -1.20 m read clearly in one clean frame.
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 42.0
    cam.data.clip_start = 0.05
    cam.data.clip_end = 120.0
    _aim_camera(cam, Vector((0.35, -14.8, 3.65)), Vector((0.20, 0.0, 0.32)))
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
    return out_path


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def render_stone_wall_variants_preview(
    wall_cont: bpy.types.Object,
    wall_pier: bpy.types.Object,
    wall_mossy: bpy.types.Object,
) -> str:
    """Cycles studio render of all 3 stone wall variants chained end-to-end (18 m run)."""
    out_path = os.path.join(PREVIEW_DIR, "pp_stone_wall_variants.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT") or o.name.startswith("Preview"):
            bpy.data.objects.remove(o, do_unlink=True)
    for o in list(bpy.data.objects):
        o.hide_render = o not in (wall_cont, wall_pier, wall_mossy)

    wall_cont.location = Vector((-6.0, 0.0, 0.0))
    wall_pier.location = Vector((0.0, 0.0, 0.0))
    wall_mossy.location = Vector((6.0, 0.0, 0.0))

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 640
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = bpy.data.worlds.new("StoneWallVariantsWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.64, 0.78, 0.90, 1.0)
        bg.inputs["Strength"].default_value = 0.85

    sun_d = bpy.data.lights.new("SunSW", type="SUN")
    sun_d.energy = 3.0
    sun_d.color = (1.0, 0.96, 0.86)
    sun_o = bpy.data.objects.new("SunSW", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = Vector((-0.52, 0.55, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()

    bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "PreviewGroundSW"
    ground.data.materials.append(_make_simple_mat("AlpineMeadowSW", (0.28, 0.44, 0.24, 1.0)))

    cam_d = bpy.data.cameras.new("CamSW")
    cam_d.lens = 36.0
    cam_o = bpy.data.objects.new("CamSW", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    _aim_camera(cam_o, Vector((-7.5, -13.5, 3.6)), Vector((0.0, 0.0, 0.55)))

    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    for w in (wall_cont, wall_pier, wall_mossy):
        w.location = Vector((0.0, 0.0, 0.0))
    return out_path


def main() -> int:
    clear_scene()
    stone_tex = os.path.join(TEX_DIR, "village_props_stone.png")
    accent_tex = os.path.join(TEX_DIR, "village_props_accent.png")
    if os.path.isfile(stone_tex) and os.path.isfile(accent_tex):
        tex_paths = {"stone": stone_tex, "accent": accent_tex}
    else:
        tex_paths = generate_textures()
    mats = {
        "Stone": make_material("Stone", tex_paths["stone"]),
        "Accent": make_material("Accent", tex_paths["accent"]),
    }

    wall = build_stone_wall(mats)
    wall_cont = build_stone_wall_continuous(mats)
    wall_mossy = build_stone_wall_mossy(mats)
    fountain = build_fountain(mats)

    specs = [
        (wall, "pp_stone_wall", "village_prop", "6 m tileable stone wall module (twin-pier accent). tools/models/pp_village_props.py."),
        (wall_cont, "pp_stone_wall_continuous", "village_prop", "Drop-in 6 m pier-less continuous dry-stone variant of pp_stone_wall. tools/models/pp_village_props.py."),
        (wall_mossy, "pp_stone_wall_mossy", "village_prop", "Drop-in 6 m pier-less weathered mossy variant of pp_stone_wall. tools/models/pp_village_props.py."),
        (fountain, "pp_fountain", "village_prop", "Alpine village square stone water trough and fountain pillar. tools/models/pp_village_props.py."),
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
        manifest_entries.append((asset_id, info))

    preview = render_stone_wall_variants_preview(wall_cont, wall, wall_mossy)
    print(f"PREVIEW: {preview}")
    print("PP_VILLAGE_PROPS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
