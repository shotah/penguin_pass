# SPDX-License-Identifier: CC0-1.0
"""Modular 6.00 m Crumbling Dry-Stone Prairie Wall (`pp_abandoned_wall`) — Stage 1 Draft.

Authors `pp_abandoned_wall` in Blender 5.3 for Penguin Pass's Lonely Road route
per `docs/art-direction.md` and `docs/blender-assets.md`:

- Exact 6.00 m modular contract (drop-in match for `STONE_WALL_TILE_M = 6.0`):
  Blender X (glTF X) spans exact `-3.000 m .. +3.000 m`.
- Nominal intact shoulder height ~1.12..1.25 m, battered width 0.85 m at Z = 0
  tapering to 0.68 m under coping, buried stone foundation down to Blender
  Z = -1.20 m (glTF Y = -1.20 m) so it never floats on 30° slopes
  (`origin_at_base: false`, `lift_m: 0.0`).
- Weathered warm grey-taupe dry-stacked fieldstone (`abandoned_wall_stone.png`)
  with dark dry-stone gaps and subtle pale sage lichen strokes — distinct from
  the cool blue-grey alpine granite `pp_stone_wall`.
- Dramatic crumbled ~2.0 m central rubble breach (Z ~ 0.42..0.55 m) flanked by
  jagged stepped dry-stone shoulders, an intact battered left end pier (~1.25 m)
  with a slightly chipped & tilted cap, a partially crumbled right end pier
  (~1.05 m) missing its capstone, missing & crookedly slipped coping capstones,
  and spilled angular fieldstone rubble + broken fallen capstones on BOTH sides
  of the breach grounded into buried rubble skirts extending to Z = -1.05 m.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_abandoned_wall.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_abandoned_wall"
TEX_FILENAME = "abandoned_wall_stone.png"

# Dry-stone course scale for world-aligned stone UVs (4x4 courses on 512 px)
STONE_BLOCK_W = 0.44
STONE_BLOCK_H = 0.25

# Exact geometric constants (Blender coords: X along wall, Y depth, Z up)
WALL_HALF_LEN = 3.00      # Exact 6.000 m modular wall along X (-3.00..+3.00)
WALL_ROOT_Z = -1.20       # Buried stone foundation down to glTF Y = -1.20 m
SKIRT_ROOT_Z = -1.20      # Buried faceted rock talus embankment down to -1.20 m
WALL_BODY_TOP_Z = 0.96    # Nominal intact wall body top under coping
WALL_CAP_TOP_Z = 1.14     # Nominal intact wall height with coping capstones
LEFT_PIER_TOP_Z = 1.25    # Intact battered left end pier peak


# ---------------------------------------------------------------------------
# Palette & colour helpers (sRGB luma 0.18..0.88, sRGB COLOR_0 >= 0.56 -> lin >= 0.275)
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


def safe_srgb(r: float, g: float, b: float) -> tuple[float, float, float, float]:
    """Clamp sRGB vertex colour strictly >= 0.58 per channel (linear >= 0.295)."""
    return (
        max(0.58, clamp01(r)),
        max(0.58, clamp01(g)),
        max(0.58, clamp01(b)),
        1.0,
    )


def tint_col(
    base: tuple[float, float, float, float],
    rt: float,
    gt: float,
    bt: float,
) -> tuple[float, float, float, float]:
    return safe_srgb(base[0] * rt, base[1] * gt, base[2] * bt)


# ---------------------------------------------------------------------------
# Deterministic periodic noise & 512x512 seamless matte painterly texture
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
    """Generate 512x512 seamless weathered warm grey-taupe dry-stacked prairie
    fieldstone texture (`abandoned_wall_stone.png`) with deep dry-stone crevices
    and subtle pale sage lichen strokes. Distinct from alpine `pp_stone_wall`."""
    # Warm weathered prairie fieldstone base (#867F74 — matches abandoned_house fieldstone)
    base_stone = hex_srgb(0x867F74)
    # Pale prairie sage lichen accent (#98A38B)
    sage_lichen = hex_srgb(0x98A38B)

    row_cuts = (
        (0.00, 0.36, 0.60, 0.84, 1.00),  # Row 0 col 0 kept clean for carved/rubble blocks
        (0.00, 0.22, 0.50, 0.75, 1.00),
        (0.00, 0.30, 0.56, 0.83, 1.00),
        (0.00, 0.19, 0.46, 0.72, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        # Organic hand-laid dry-stone course undulation (more rugged than dressed ashlar)
        wob_v = (_fbm(u, v, 4, 4, 2, 3.7) - 0.5) * 0.042
        wob_u = (_fbm(u, v, 4, 4, 2, 8.9) - 0.5) * 0.036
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

        h_blk = _hash2(col, row, 4.1)
        h_warm = _hash2(col + 19, row + 7, 7.3)
        h_ochre = _hash2(col + 31, row + 13, 11.9)
        h_lichen = _hash2(col + 43, row + 5, 15.2)

        # Warm grey-taupe / weathered buff fieldstone block-to-block variation
        tone = 0.80 + 0.34 * h_blk
        warm = (h_warm - 0.42) * 0.072
        ochre = (h_ochre - 0.50) * 0.035

        # Keep row 0 col 0 balanced mid-warm for monolithic capstones & rubble stones
        if row == 0 and col == 0:
            tone = 1.00
            warm = 0.015
            ochre = 0.008
            h_lichen = 0.35

        # Broad painterly chisel planes (matte travel-poster finish, zero photo grit)
        n_broad = _fbm(u, v, 5, 5, 3, 12.6)
        n_facet = _fbm(u, v, 9, 9, 2, 21.4)
        grain = 0.89 + 0.16 * n_broad + 0.055 * (n_facet - 0.5)

        # Sunlit top bevel & cool-umber underside per fieldstone block
        bevel = (
            1.0
            + 0.085 * clamp01((v_loc - 0.76) / 0.18)
            - 0.090 * clamp01((0.20 - v_loc) / 0.16)
        )

        # Deep dry-stacked fieldstone gaps (slightly wider & rougher than dressed granite)
        edge_v = min(v_loc, 1.0 - v_loc)
        edge_u = min(uu - u0, u1 - uu) * rows
        joint_w = 0.082
        m_v = clamp01(edge_v / joint_w)
        m_u = clamp01(edge_u / joint_w)
        corner_d = math.hypot(max(0.0, 1.0 - m_v), max(0.0, 1.0 - m_u))
        m_fac = clamp01(1.0 - corner_d)
        m_smooth = m_fac * m_fac * (3.0 - 2.0 * m_fac)

        sr = (base_stone[0] + warm + ochre) * tone * grain * bevel
        sg = (base_stone[1] + warm * 0.62 + ochre * 0.35) * tone * grain * bevel
        sb = (base_stone[2] - warm * 0.38 - ochre * 0.20) * tone * grain * bevel

        # Pale sage lichen strokes along upper stone faces & weathered pockets
        # (crusty dry prairie wall lichen, clearly readable at ride distance)
        n_lich = _fbm(u, v, 5, 4, 2, 53.1)
        lich_band = clamp01((v_loc - 0.35) / 0.50) * 0.78 + 0.22
        lich_raw = (n_lich - 0.50) * 3.8 * lich_band * (0.25 + 0.75 * h_lichen)
        lich_fac = clamp01(lich_raw) * 0.56
        if row == 0 and col == 0:
            lich_fac *= 0.25
        if lich_fac > 0.01:
            sr = sr * (1.0 - lich_fac) + sage_lichen[0] * (0.92 + 0.14 * n_broad) * lich_fac
            sg = sg * (1.0 - lich_fac) + sage_lichen[1] * (0.92 + 0.14 * n_broad) * lich_fac
            sb = sb * (1.0 - lich_fac) + sage_lichen[2] * (0.92 + 0.14 * n_broad) * lich_fac

        # Dark warm-umber dry-stone crevice gap (luma ~0.24 >= 0.18)
        gap_n = _fbm(u, v, 8, 8, 2, 67.3)
        mr = 0.245 + 0.03 * gap_n
        mg = 0.238 + 0.03 * gap_n
        mb = 0.222 + 0.025 * gap_n

        # Slight sage moss dust inside selected dry-stone crevices
        if n_lich > 0.60:
            mp = min(0.32, (n_lich - 0.60) * 1.1)
            mr = mr * (1.0 - mp) + 0.34 * mp
            mg = mg * (1.0 - mp) + 0.39 * mp
            mb = mb * (1.0 - mp) + 0.31 * mp

        r = mr + (sr - mr) * m_smooth
        g = mg + (sg - mg) * m_smooth
        b = mb + (sb - mb) * m_smooth
        return (clamp01(r), clamp01(g), clamp01(b))

    return {"stone": _paint_png(TEX_FILENAME, 512, stone_px)}


# ---------------------------------------------------------------------------
# Geometry helpers (strict outward winding, world-aligned UVs, safe COLOR_0)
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
    """Clean fieldstone cell (row 0, col 0 of abandoned_wall_stone.png:
    u in 0.06..0.29, v in 0.06..0.19) for capstones, fractured blocks, and
    individual spilled rubble stones without mortar seams slicing narrow bevels."""
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        s, t = p.x, p.y
    elif ay >= ax:
        s, t = p.x, p.z
    else:
        s, t = p.y, p.z
    su = abs(((s * 0.45 + 0.5) % 2.0) - 1.0)
    tv = abs(((t * 0.45 + 0.5) % 2.0) - 1.0)
    return (0.06 + su * 0.23, 0.06 + tv * 0.13)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    corners,
    expected_normal,
    material: int = 0,
    colors=None,
    uv_mode: str = "stone",
) -> None:
    """Add one outward-facing polygon; flips winding if dot(n, expected) < 0."""
    pts = [Vector(c) for c in corners]
    exp = Vector(expected_normal)
    exp = exp.normalized() if exp.length > 1e-8 else Vector((0.0, 0.0, 1.0))

    cols = list(colors) if colors is not None else [(1.0, 1.0, 1.0, 1.0)] * len(pts)

    if _face_normal(pts).dot(exp) < 0.0:
        pts.reverse()
        cols.reverse()

    verts = [bm.verts.new(p) for p in pts]
    try:
        face = bm.faces.new(verts)
    except ValueError:
        return
    face.material_index = material
    face.smooth = True
    n = _face_normal(pts)

    for idx, (loop, p) in enumerate(zip(face.loops, pts)):
        if uv_mode == "stone":
            loop[uv_layer].uv = _stone_uv(p, n)
        else:
            loop[uv_layer].uv = _carved_stone_uv(p, n)
        loop[col_layer] = cols[idx]


def add_transformed_frustum(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    hx0: float,
    hy0: float,
    hx1: float,
    hy1: float,
    hz: float,
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    col_bot: tuple[float, float, float, float] = (0.85, 0.84, 0.81, 1.0),
    col_top: tuple[float, float, float, float] = (0.99, 0.98, 0.96, 1.0),
    uv_mode: str = "carved",
    skew_x_end: float = 0.0,
    skew_x_start: float = 0.0,
    col_top_cap: tuple[float, float, float, float] | None = None,
    col_fracture_side: tuple[int, tuple[float, float, float, float]] | None = None,
    cap_bottom: bool = True,
    cap_top: bool = True,
) -> None:
    """Outward-wound tapered/faceted stone slab with optional rotation, broken end skew,
    pale lichen top tint, and exposed fresh-fracture face tint."""
    rot = Euler(
        (math.radians(rot_deg[0]), math.radians(rot_deg[1]), math.radians(rot_deg[2])),
        "XYZ",
    ).to_matrix()

    b_loc = [
        Vector((-hx0 + skew_x_start, -hy0, -hz)),
        Vector((hx0 + skew_x_end, -hy0, -hz)),
        Vector((hx0 - skew_x_end, hy0, -hz)),
        Vector((-hx0 - skew_x_start, hy0, -hz)),
    ]
    t_loc = [
        Vector((-hx1 + skew_x_start * 0.85, -hy1, hz)),
        Vector((hx1 + skew_x_end * 0.85, -hy1, hz)),
        Vector((hx1 - skew_x_end * 0.85, hy1, hz)),
        Vector((-hx1 - skew_x_start * 0.85, hy1, hz)),
    ]
    b = [center + rot @ p for p in b_loc]
    t = [center + rot @ p for p in t_loc]

    for i in range(4):
        j = (i + 1) % 4
        quad = (b[i], b[j], t[j], t[i])
        mid = (b[i] + b[j] + t[j] + t[i]) * 0.25
        out_hint = (mid - center).normalized()
        if col_fracture_side is not None and col_fracture_side[0] == i:
            fc = col_fracture_side[1]
            face_cols = [col_bot, col_bot, fc, fc]
        else:
            face_cols = [col_bot, col_bot, col_top, col_top]
        add_face(
            bm, uv_layer, col_layer, quad, out_hint, 0,
            colors=face_cols, uv_mode=uv_mode,
        )
    if cap_top:
        top_n = (rot @ Vector((0.0, 0.0, 1.0))).normalized()
        tc = col_top_cap if col_top_cap is not None else col_top
        add_face(
            bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), top_n, 0,
            colors=[tc] * 4, uv_mode=uv_mode,
        )
    if cap_bottom:
        bot_n = (rot @ Vector((0.0, 0.0, -1.0))).normalized()
        add_face(
            bm, uv_layer, col_layer, (b[0], b[3], b[2], b[1]), bot_n, 0,
            colors=[col_bot] * 4, uv_mode=uv_mode,
        )


def chamfer_ring_pts(
    cx: float,
    cy: float,
    hx: float,
    hy: float,
    chamfer: float,
    z: float,
    z_slope_x: float = 0.0,
    z_slope_y: float = 0.0,
    chip_inner_front: float = 0.0,
    chip_z_drop: float = 0.0,
) -> list[Vector]:
    """8-vertex CCW chamfered rectangle ring with optional tilt and chipped corner."""
    c = min(chamfer, hx * 0.45, hy * 0.45)
    raw = [
        (cx - hx + c, cy - hy),
        (cx + hx - c - chip_inner_front, cy - hy),
        (cx + hx, cy - hy + c + chip_inner_front),
        (cx + hx, cy + hy - c),
        (cx + hx - c, cy + hy),
        (cx - hx + c, cy + hy),
        (cx - hx, cy + hy - c),
        (cx - hx, cy - hy + c),
    ]
    pts = []
    for idx, (x, y) in enumerate(raw):
        dz = (x - cx) * z_slope_x + (y - cy) * z_slope_y
        if chip_z_drop > 0.0 and idx in (1, 2):
            dz -= chip_z_drop
        pts.append(Vector((x, y, z + dz)))
    return pts


def add_loft_ring(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    ring0: list[Vector],
    ring1: list[Vector],
    cx: float,
    cy: float,
    col0: tuple[float, float, float, float],
    col1: tuple[float, float, float, float],
    uv_mode: str = "stone",
) -> None:
    """Connect two CCW rings of equal vertex count with strictly outward quads."""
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
            bm, uv_layer, col_layer, quad, exp, 0,
            colors=[col0, col0, col1, col1], uv_mode=uv_mode,
        )


def add_ring_cap(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    ring: list[Vector],
    up: bool,
    col: tuple[float, float, float, float],
    uv_mode: str = "stone",
) -> None:
    """Fan-triangulate cap of a convex CCW ring, wound strictly outward."""
    pts = list(ring) if up else list(reversed(ring))
    exp = Vector((0.0, 0.0, 1.0 if up else -1.0))
    for i in range(1, len(pts) - 1):
        add_face(
            bm, uv_layer, col_layer, (pts[0], pts[i], pts[i + 1]), exp, 0,
            colors=[col, col, col], uv_mode=uv_mode,
        )


def add_cleaved_stone(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radii: tuple[float, float, float],
    rot_deg: tuple[float, float, float],
    seed: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    n_cuts: int = 7,
) -> None:
    """Carve a crisp angular faceted fieldstone using deterministic half-space
    cleavage planes (`bmesh.ops.bisect_plane`), transformed into world space
    with strictly outward normals and vertical sunlit/AO vertex colours."""
    sub = bmesh.new()
    bmesh.ops.create_icosphere(sub, subdivisions=1, radius=1.0)

    # Carve deterministic planar rock facets
    for k in range(n_cuts):
        h1 = _hash2(seed, k * 3 + 1, 1.7)
        h2 = _hash2(seed, k * 3 + 2, 5.3)
        h3 = _hash2(seed, k * 3 + 3, 9.1)
        az = h1 * 2.0 * math.pi
        el = (h2 - 0.5) * 1.35
        n_dir = Vector((
            math.cos(az) * math.cos(el),
            math.sin(az) * math.cos(el),
            math.sin(el),
        )).normalized()
        dist = 0.58 + 0.24 * h3
        geom = sub.verts[:] + sub.edges[:] + sub.faces[:]
        ret = bmesh.ops.bisect_plane(
            sub,
            geom=geom,
            plane_co=n_dir * dist,
            plane_no=n_dir,
            clear_outer=True,
            clear_inner=False,
        )
        cut_edges = [e for e in ret["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        if cut_edges:
            try:
                bmesh.ops.contextual_create(sub, geom=cut_edges)
            except Exception:
                pass

    # Collapse tiny bisect sliver vertices so every stone stays crisp & low-bloat
    bmesh.ops.remove_doubles(sub, verts=sub.verts[:], dist=0.22)
    bmesh.ops.triangulate(sub, faces=sub.faces[:])
    sub.verts.ensure_lookup_table()
    if not sub.faces:
        sub.free()
        return

    rot = Euler(
        (math.radians(rot_deg[0]), math.radians(rot_deg[1]), math.radians(rot_deg[2])),
        "XYZ",
    ).to_matrix()
    rx, ry, rz = radii

    # Compute local centroid & z-span for outward orientation and AO gradient
    world_verts = {}
    z_min = math.inf
    z_max = -math.inf
    c_acc = Vector((0.0, 0.0, 0.0))
    for v in sub.verts:
        scaled = Vector((v.co.x * rx, v.co.y * ry, v.co.z * rz))
        wp = center + rot @ scaled
        world_verts[v.index] = wp
        c_acc += wp
        if wp.z < z_min:
            z_min = wp.z
        if wp.z > z_max:
            z_max = wp.z
    stone_cen = c_acc / max(len(sub.verts), 1)
    z_span = max(z_max - z_min, 1e-4)

    for f in sub.faces:
        pts = [world_verts[v.index] for v in f.verts]
        if len(pts) < 3:
            continue
        f_mid = sum(pts, Vector((0.0, 0.0, 0.0))) / len(pts)
        out_hint = f_mid - stone_cen
        if out_hint.length < 1e-6:
            out_hint = Vector((0.0, 0.0, 1.0))
        fn = _face_normal(pts)
        if fn.dot(out_hint) < 0.0:
            fn = -fn
        # Sunlit top vs cool-slate underside contrast so every cleaved facet pops at 800p
        up_fac = clamp01(0.5 + 0.5 * fn.z)
        cols = []
        for p in pts:
            t_h = clamp01((p.z - z_min) / z_span)
            t = clamp01(0.58 * t_h + 0.42 * up_fac)
            # Subtle cool-slate pull on shadowed undersides, warm sunlit lift on upward facets
            cool = (1.0 - up_fac) * 0.055
            warm = up_fac * 0.025
            cols.append(safe_srgb(
                col_bot[0] * (1.0 - t) + col_top[0] * t - cool + warm,
                col_bot[1] * (1.0 - t) + col_top[1] * t - cool * 0.35 + warm * 0.55,
                col_bot[2] * (1.0 - t) + col_top[2] * t + cool * 0.75 - warm * 0.40,
            ))
        add_face(bm, uv_layer, col_layer, pts, out_hint, 0, colors=cols, uv_mode="carved")

    sub.free()


def add_cylinder_segment(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    r0: float,
    r1: float,
    sides: int,
    col0: tuple[float, float, float, float],
    col1: tuple[float, float, float, float],
    cap0: bool = True,
    cap1: bool = True,
) -> None:
    """Outward-wound faceted cylinder/pin segment between p0 and p1."""
    axis = p1 - p0
    if axis.length < 1e-6:
        return
    t = axis.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    u = t.cross(ref).normalized()
    v = t.cross(u).normalized()
    ring0 = []
    ring1 = []
    for i in range(sides):
        ang = 2.0 * math.pi * i / sides
        d = math.cos(ang) * u + math.sin(ang) * v
        ring0.append(p0 + d * r0)
        ring1.append(p1 + d * r1)
    mid_axis = 0.5 * (p0 + p1)
    for i in range(sides):
        j = (i + 1) % sides
        quad = (ring0[i], ring0[j], ring1[j], ring1[i])
        q_mid = (ring0[i] + ring0[j] + ring1[j] + ring1[i]) * 0.25
        out_n = (q_mid - mid_axis).normalized()
        add_face(bm, uv_layer, col_layer, quad, out_n, 0, colors=[col0, col0, col1, col1], uv_mode="carved")
    if cap0:
        for i in range(1, sides - 1):
            add_face(bm, uv_layer, col_layer, (ring0[0], ring0[i + 1], ring0[i]), -t, 0, colors=[col0] * 3, uv_mode="carved")
    if cap1:
        for i in range(1, sides - 1):
            add_face(bm, uv_layer, col_layer, (ring1[0], ring1[i], ring1[i + 1]), t, 0, colors=[col1] * 3, uv_mode="carved")


def add_iron_gate_hinge(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Bold, crooked rusted wrought-iron gate-hinge pintle & snapped hanging strap stub
    mounted into the inner-front cheek of the intact left pier (X ~ -2.40 m), plus a
    bent lower pintle stub — tells the story of a lost prairie pasture gate."""
    # Weathered dark slate-rust vertex tints (all sRGB >= 0.58 -> linear >= 0.295)
    c_iron_dk = safe_srgb(0.60, 0.58, 0.60)
    c_rust_b = safe_srgb(0.74, 0.58, 0.58)
    c_rust_t = safe_srgb(0.88, 0.64, 0.58)

    # 1) Upper forged mounting strap plate wrapping front-inner corner of left pier (Z = 0.73 m)
    # Front plate anchored into pier at Y = -0.45 m
    add_transformed_frustum(
        bm, uv_layer, col_layer, Vector((-2.53, -0.450, 0.730)),
        0.155, 0.024, 0.152, 0.020, 0.042,
        rot_deg=(2.0, -1.5, 0.0),
        col_bot=c_iron_dk, col_top=c_rust_t, uv_mode="carved",
    )
    # Inner-cheek return wrap plate hugging pier +X face (X = -2.385 m)
    add_transformed_frustum(
        bm, uv_layer, col_layer, Vector((-2.382, -0.398, 0.730)),
        0.022, 0.068, 0.019, 0.065, 0.042,
        rot_deg=(0.0, 2.0, 0.0),
        col_bot=c_iron_dk, col_top=c_rust_t, uv_mode="carved",
    )
    # Two chunky forged iron bolt bosses on the front mounting strap
    for bx in (-2.62, -2.46):
        add_cylinder_segment(
            bm, uv_layer, col_layer,
            Vector((bx, -0.455, 0.730)), Vector((bx, -0.488, 0.730)),
            0.021, 0.017, 6, c_iron_dk, c_rust_t,
        )

    # 2) Upper L-shaped forged pintle shank projecting +X/-Y and turning up into hinge pin
    p_shank0 = Vector((-2.395, -0.432, 0.728))
    p_elbow = Vector((-2.285, -0.448, 0.722))
    p_pin_top = Vector((-2.280, -0.452, 0.848))
    add_cylinder_segment(bm, uv_layer, col_layer, p_shank0, p_elbow, 0.024, 0.022, 6, c_iron_dk, c_rust_b)
    add_cylinder_segment(bm, uv_layer, col_layer, p_elbow - Vector((0, 0, 0.018)), p_pin_top, 0.021, 0.018, 6, c_iron_dk, c_rust_t)

    # 3) Crookedly dangling rusted gate-hinge eye & snapped-off iron strap stub
    # Wrapped around the pintle pin and hanging down at ~32 deg as if the wooden gate tore away
    add_cylinder_segment(
        bm, uv_layer, col_layer,
        Vector((-2.284, -0.450, 0.738)), Vector((-2.281, -0.452, 0.808)),
        0.036, 0.035, 8, c_iron_dk, c_rust_t,
    )
    # Main snapped strap bar hanging obliquely across sunlit left-shoulder stone
    add_transformed_frustum(
        bm, uv_layer, col_layer, Vector((-2.155, -0.432, 0.692)),
        0.145, 0.016, 0.140, 0.014, 0.036,
        rot_deg=(-6.0, 32.0, -8.0),
        col_bot=c_iron_dk, col_top=c_rust_t, uv_mode="carved",
        skew_x_end=0.028,
    )
    # Bent rusted rivet stub sticking through the snapped gate strap
    add_cylinder_segment(
        bm, uv_layer, col_layer,
        Vector((-2.135, -0.410, 0.678)), Vector((-2.138, -0.458, 0.674)),
        0.014, 0.012, 6, c_iron_dk, c_rust_t,
    )

    # 4) Lower rusted mounting boss & bent broken pintle stub at Z = 0.29 m
    add_transformed_frustum(
        bm, uv_layer, col_layer, Vector((-2.495, -0.468, 0.290)),
        0.115, 0.022, 0.110, 0.018, 0.036,
        rot_deg=(0.0, 4.0, 0.0),
        col_bot=c_iron_dk, col_top=c_rust_b, uv_mode="carved",
    )
    add_cylinder_segment(
        bm, uv_layer, col_layer,
        Vector((-2.390, -0.462, 0.290)), Vector((-2.295, -0.478, 0.272)),
        0.022, 0.019, 6, c_iron_dk, c_rust_b,
    )
    add_cylinder_segment(
        bm, uv_layer, col_layer,
        Vector((-2.298, -0.476, 0.264)), Vector((-2.280, -0.492, 0.348)),
        0.019, 0.014, 6, c_iron_dk, c_rust_t,
    )


def add_splintered_fence_rail(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Weathered splintered half-buried split-cedar wooden fence rail stub pinned
    under two fallen rubble stones on the BACK (+Y) side of the breach."""
    # Warm sun-bleached weathered prairie cedar vertex tints (all sRGB >= 0.58)
    c_wood_bot = safe_srgb(0.75, 0.64, 0.58)
    c_wood_top = safe_srgb(1.00, 0.87, 0.66)
    c_splint_tip = safe_srgb(1.00, 0.92, 0.74)

    # Rail runs from buried/pinned end inside the back talus (+0.18, +0.44, 0.00)
    # out to jagged splintered broken end (-0.68, +0.84, +0.21)
    p_buried = Vector((0.18, 0.44, 0.00))
    p_mid = Vector((-0.26, 0.65, 0.12))
    p_break = Vector((-0.66, 0.83, 0.21))

    def rail_ring(pt: Vector, w: float, h: float, dir_v: Vector) -> list[Vector]:
        side = Vector((-dir_v.y, dir_v.x, 0.0)).normalized()
        up = dir_v.cross(side).normalized()
        if up.z < 0.0:
            up = -up
        # 6-sided rough split-rail timber cross-section
        profile = [
            (-w, -h * 0.65),
            (-w * 0.55, -h),
            ( w * 0.60, -h * 0.95),
            ( w, -h * 0.35),
            ( w * 0.70, h),
            (-w * 0.75, h * 0.90),
        ]
        return [pt + side * sx + up * sz for sx, sz in profile]

    d_rail = (p_break - p_buried).normalized()
    r0 = rail_ring(p_buried, 0.070, 0.054, d_rail)
    r1 = rail_ring(p_mid, 0.068, 0.052, d_rail)
    r2 = rail_ring(p_break, 0.064, 0.050, d_rail)

    for ra, rb, ca, cb in ((r0, r1, c_wood_bot, c_wood_bot), (r1, r2, c_wood_bot, c_wood_top)):
        mid_a = sum(ra, Vector((0, 0, 0))) / len(ra)
        mid_b = sum(rb, Vector((0, 0, 0))) / len(rb)
        seg_mid = 0.5 * (mid_a + mid_b)
        for i in range(len(ra)):
            j = (i + 1) % len(ra)
            quad = (ra[i], ra[j], rb[j], rb[i])
            q_mid = (ra[i] + ra[j] + rb[j] + rb[i]) * 0.25
            out_n = (q_mid - seg_mid).normalized()
            # Brighter sunlit upper wood faces, shaded lower wood faces
            up_w = clamp01(0.5 + 0.5 * out_n.z)
            c_face = safe_srgb(
                c_wood_bot[0] * (1.0 - up_w) + c_wood_top[0] * up_w,
                c_wood_bot[1] * (1.0 - up_w) + c_wood_top[1] * up_w,
                c_wood_bot[2] * (1.0 - up_w) + c_wood_top[2] * up_w,
            )
            add_face(bm, uv_layer, col_layer, quad, out_n, 0, colors=[c_face] * 4, uv_mode="carved")

    # Cap buried end and jagged break end
    for i in range(1, len(r0) - 1):
        add_face(bm, uv_layer, col_layer, (r0[0], r0[i + 1], r0[i]), -d_rail, 0, colors=[c_wood_bot] * 3, uv_mode="carved")
    for i in range(1, len(r2) - 1):
        add_face(bm, uv_layer, col_layer, (r2[0], r2[i], r2[i + 1]), d_rail, 0, colors=[c_splint_tip] * 3, uv_mode="carved")

    # 3 jagged staggered splintered wood teeth jutting past the broken end
    splinters = [
        # (offset_from_break, hx, hy, hz, rot_deg)
        (Vector((-0.09,  0.045,  0.036)), 0.105, 0.024, 0.017, ( 4.0, 12.0, -24.0)),
        (Vector((-0.06,  0.008, -0.004)), 0.078, 0.026, 0.018, (-5.0, 15.0, -28.0)),
        (Vector((-0.11,  0.062, -0.012)), 0.125, 0.020, 0.015, ( 6.0, 10.0, -21.0)),
    ]
    for off, hx, hy, hz, rot_d in splinters:
        add_transformed_frustum(
            bm, uv_layer, col_layer, p_break + off,
            hx, hy, hx * 0.45, hy * 0.55, hz,
            rot_deg=rot_d,
            col_bot=c_wood_bot, col_top=c_splint_tip, uv_mode="carved",
            skew_x_start=-0.03,
        )


# ---------------------------------------------------------------------------
# Main Builder: pp_abandoned_wall (Modular 6.00 m Crumbling Dry-Stone Wall)
# ---------------------------------------------------------------------------


def _wall_hy(z: float) -> float:
    """Battered wall half-width as a function of Z:
    0.470 m at Z = -1.20 m, 0.425 m at Z = 0.00 m (0.850 m wide),
    0.340 m at Z = 0.96 m (0.680 m wide)."""
    if z <= 0.0:
        t = clamp01((z - WALL_ROOT_Z) / (0.0 - WALL_ROOT_Z))
        return 0.470 + (0.425 - 0.470) * t
    t = clamp01(z / WALL_BODY_TOP_Z)
    return 0.425 + (0.340 - 0.425) * t


def build_abandoned_wall(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mats["Stone"])

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Sunlit-top vs cool-slate crevice AO palette (all sRGB >= 0.60 -> linear >= 0.315)
    c_root = safe_srgb(0.60, 0.62, 0.67)       # Deep cool-slate buried root AO
    c_ground = safe_srgb(0.77, 0.78, 0.80)     # Ground-line cool shadow AO
    c_mid = safe_srgb(0.94, 0.93, 0.90)        # Sunlit warm prairie wall mid-zone
    c_eave = safe_srgb(0.71, 0.73, 0.78)       # Crisp cool-slate shadow crease under capstones
    c_breach_top = safe_srgb(0.91, 0.89, 0.85)
    c_cap_b = safe_srgb(0.84, 0.84, 0.85)
    c_cap_t = safe_srgb(1.00, 0.99, 0.95)      # Warm sunlit coping crest
    c_lichen_top = safe_srgb(0.92, 0.97, 0.88) # Subtle pale sage lichen patina on intact caps
    c_fracture = safe_srgb(0.98, 0.95, 0.89)   # Lighter fresh-broken inner fieldstone face

    # ------------------------------------------------------------------
    # 1) Battered dry-stone wall body with stepped crumbled central breach
    #    and continuous buried foundation down to Z = -1.20 m (X = -2.42..+2.42)
    # ------------------------------------------------------------------
    # Stations: (x, z_top, hy_top_scale, y_jitter_mid, y_jitter_top)
    # - Intact left shoulder (-2.42..-1.48): Z = 0.96 m
    # - Left jagged step-down (-1.44..-0.92): Z = 0.81 -> 0.56 m
    # - Collapsed central breach (-0.92..+0.96, ~1.9 m wide): Z = 0.42..0.54 m
    # - Right jagged step-up (+1.00..+1.66): Z = 0.63 -> 0.82 -> 0.94 m
    # - Right surviving shoulder (+1.66..+2.42): Z = 0.94..0.93 m
    stations = [
        (-2.42, 0.96, 1.00,  0.000,  0.000),
        (-1.90, 0.96, 1.00,  0.015, -0.008),
        (-1.48, 0.95, 1.00, -0.012,  0.010),
        (-1.43, 0.80, 0.98, -0.010,  0.012),
        (-1.18, 0.78, 0.96,  0.016, -0.010),
        (-1.13, 0.57, 0.94,  0.012, -0.008),
        (-0.88, 0.53, 0.90, -0.015,  0.014),
        (-0.56, 0.45, 0.86,  0.018, -0.015),
        (-0.18, 0.42, 0.85, -0.012,  0.016),
        ( 0.22, 0.48, 0.87,  0.014, -0.012),
        ( 0.60, 0.43, 0.86, -0.016,  0.012),
        ( 0.94, 0.52, 0.90,  0.012, -0.010),
        ( 0.99, 0.64, 0.94,  0.010, -0.008),
        ( 1.28, 0.66, 0.95, -0.014,  0.010),
        ( 1.33, 0.82, 0.98, -0.010,  0.008),
        ( 1.66, 0.83, 0.98,  0.014, -0.008),
        ( 1.71, 0.94, 1.00,  0.012, -0.006),
        ( 2.08, 0.94, 1.00, -0.012,  0.008),
        ( 2.42, 0.93, 1.00,  0.000,  0.000),
    ]

    # Precompute 4 vertical rings at each X station: root, ground, mid, top
    # Each entry is (z, y_front, y_back, col)
    cols_rings = []
    for x, zt, top_sc, jm, jt in stations:
        zm = zt * 0.50
        hy_r = _wall_hy(WALL_ROOT_Z)
        hy_g = _wall_hy(0.0)
        hy_m = _wall_hy(zm)
        hy_t = _wall_hy(zt) * top_sc
        c_top = c_eave if zt > 0.88 else c_breach_top
        cols_rings.append([
            (WALL_ROOT_Z, -hy_r, hy_r, c_root),
            (0.00, -hy_g, hy_g, c_ground),
            (zm, -(hy_m - jm), hy_m + jm, c_mid),
            (zt, -(hy_t - jt), hy_t + jt, c_top),
        ])

    n_st = len(stations)
    for ix in range(n_st - 1):
        xa = stations[ix][0]
        xb = stations[ix + 1][0]
        ra = cols_rings[ix]
        rb = cols_rings[ix + 1]

        # Front (-Y) and Back (+Y) battered dry-stone faces
        for iz in range(3):
            za0, yfa0, yba0, ca0 = ra[iz]
            za1, yfa1, yba1, ca1 = ra[iz + 1]
            zb0, yfb0, ybb0, cb0 = rb[iz]
            zb1, yfb1, ybb1, cb1 = rb[iz + 1]

            # Front (-Y)
            add_face(
                bm, uv, col,
                (
                    Vector((xa, yfa0, za0)),
                    Vector((xb, yfb0, zb0)),
                    Vector((xb, yfb1, zb1)),
                    Vector((xa, yfa1, za1)),
                ),
                (0.0, -1.0, 0.0), 0, colors=[ca0, cb0, cb1, ca1], uv_mode="stone",
            )
            # Back (+Y)
            add_face(
                bm, uv, col,
                (
                    Vector((xb, ybb0, zb0)),
                    Vector((xa, yba0, za0)),
                    Vector((xa, yba1, za1)),
                    Vector((xb, ybb1, zb1)),
                ),
                (0.0, 1.0, 0.0), 0, colors=[cb0, ca0, ca1, cb1], uv_mode="stone",
            )

        # Buried bottom face at Z = -1.20 m
        za0, yfa0, yba0, ca0 = ra[0]
        zb0, yfb0, ybb0, cb0 = rb[0]
        add_face(
            bm, uv, col,
            (
                Vector((xa, yfa0, za0)),
                Vector((xa, yba0, za0)),
                Vector((xb, ybb0, zb0)),
                Vector((xb, yfb0, zb0)),
            ),
            (0.0, 0.0, -1.0), 0, colors=[ca0, ca0, cb0, cb0], uv_mode="stone",
        )

        # Top broken crest / seat face (naturally forms vertical riser faces on step-downs)
        zat, yfat, ybat, cat = ra[3]
        zbt, yfbt, ybbt, cbt = rb[3]
        dz = zbt - zat
        dx = xb - xa
        exp_n = Vector((-dz, 0.0, dx)).normalized()
        add_face(
            bm, uv, col,
            (
                Vector((xa, yfat, zat)),
                Vector((xb, yfbt, zbt)),
                Vector((xb, ybbt, zbt)),
                Vector((xa, ybat, zat)),
            ),
            exp_n, 0, colors=[cat, cbt, cbt, cat], uv_mode="stone",
        )

    # Close both X end caps of the main wall body (-2.42 and +2.42) so the wall
    # stays 100% watertight even where the right pier crumbles unevenly!
    for end_idx, x_sign in ((0, -1.0), (n_st - 1, 1.0)):
        xe = stations[end_idx][0]
        re = cols_rings[end_idx]
        for iz in range(3):
            z0, yf0, yb0, c0 = re[iz]
            z1, yf1, yb1, c1 = re[iz + 1]
            add_face(
                bm, uv, col,
                (
                    Vector((xe, yf0, z0)),
                    Vector((xe, yb0, z0)),
                    Vector((xe, yb1, z1)),
                    Vector((xe, yf1, z1)),
                ),
                (x_sign, 0.0, 0.0), 0, colors=[c0, c0, c1, c1], uv_mode="stone",
            )

    # ------------------------------------------------------------------
    # 2) Naturalized course-embedded fieldstone headers + jagged exposed
    #    course blocks jutting out from the broken breach ends & crest
    # ------------------------------------------------------------------
    # 4 organically cleaved fieldstone headers deeply embedded into the battered
    # shoulder courses so only a rough ~4 cm stone face projects naturally (zero flat tiles!)
    embedded_headers = [
        # (cx, side, z_course, (rx, ry, rz), rot_deg, seed, rt, gt, bt)
        (-2.02, -1.0, 0.62, (0.23, 0.14, 0.125), (3, 4, -5), 301, 0.96, 0.94, 0.90),
        (-1.74,  1.0, 0.38, (0.25, 0.14, 0.125), (-4, -3, 6), 302, 0.91, 0.92, 0.89),
        ( 2.02,  1.0, 0.60, (0.23, 0.14, 0.125), (-3, 5, -4), 303, 0.95, 0.93, 0.89),
        ( 1.90, -1.0, 0.37, (0.22, 0.14, 0.120), (4, -4, 5), 304, 0.97, 0.95, 0.91),
    ]
    for cx, side, cz, rads, rot_d, seed, rt, gt, bt in embedded_headers:
        # Sink center ~10 cm behind wall outer plane so only ~3.5-4.5 cm protrudes organically
        wall_hy = _wall_hy(cz)
        cy = side * (wall_hy - rads[1] + 0.042)
        add_cleaved_stone(
            bm, uv, col, Vector((cx, cy, cz)), rads, rot_d, seed,
            col_bot=tint_col(c_ground, rt, gt, bt),
            col_top=tint_col(c_cap_t, rt, gt, bt),
            n_cuts=5,
        )

    # Jagged exposed dry-stone course blocks jutting out from the broken breach shoulders
    # (cx, cy, cz, hx, hy, hz, rot_deg, rt, gt, bt)
    jutting_stones = [
        # Left broken shoulder jagged course blocks jutting toward breach (+X)
        (-1.38, -0.14, 0.82, 0.17, 0.21, 0.10, (4.0, 7.0, -6.0), 0.98, 0.95, 0.90),
        (-1.30,  0.15, 0.68, 0.18, 0.20, 0.11, (-3.0, 5.0, 8.0), 0.90, 0.92, 0.89),
        (-1.08, -0.06, 0.58, 0.19, 0.24, 0.11, (5.0, 10.0, -4.0), 0.95, 0.93, 0.88),
        (-1.00,  0.16, 0.48, 0.16, 0.19, 0.10, (-6.0, 8.0, 10.0), 0.88, 0.90, 0.88),
        # Right broken shoulder jagged course blocks jutting toward breach (-X)
        ( 1.60,  0.13, 0.84, 0.17, 0.21, 0.10, (-4.0, -8.0, 6.0), 0.96, 0.94, 0.90),
        ( 1.46, -0.14, 0.76, 0.18, 0.20, 0.10, (3.0, -6.0, -8.0), 0.90, 0.91, 0.87),
        ( 1.18,  0.08, 0.66, 0.18, 0.23, 0.11, (-5.0, -9.0, 5.0), 0.97, 0.95, 0.91),
        ( 1.04, -0.15, 0.54, 0.16, 0.20, 0.10, (6.0, -11.0, -7.0), 0.89, 0.91, 0.88),
    ]
    for cx, cy, cz, hx, hy, hz, rot_d, rt, gt, bt in jutting_stones:
        add_transformed_frustum(
            bm, uv, col, Vector((cx, cy, cz)),
            hx, hy, hx * 0.84, hy * 0.84, hz,
            rot_deg=rot_d,
            col_bot=tint_col(c_ground, rt, gt, bt),
            col_top=tint_col(c_cap_t, rt, gt, bt),
            uv_mode="carved",
        )

    # Hand-laid sculpted projecting dry-stone breach teeth pulling apart along both
    # ragged V-shaped collapse shoulders (staggered cleaved blocks protruding 10-16 cm)
    breach_teeth = [
        # Left shoulder projecting teeth (+X into breach)
        (-1.35, -0.22, 0.88, (0.16, 0.14, 0.095), ( 5, 11, -12), 401, 0.97, 0.95, 0.90),
        (-1.20,  0.22, 0.74, (0.17, 0.15, 0.095), (-6,  9,  16), 402, 0.90, 0.92, 0.89),
        (-1.05, -0.24, 0.61, (0.18, 0.14, 0.090), ( 8, 15, -18), 403, 0.95, 0.93, 0.88),
        (-0.86,  0.20, 0.49, (0.17, 0.14, 0.090), (-7, 12,  14), 404, 0.89, 0.91, 0.88),
        # Right shoulder projecting teeth (-X into breach)
        ( 1.56,  0.21, 0.89, (0.16, 0.14, 0.095), (-5, -11,  14), 405, 0.96, 0.94, 0.90),
        ( 1.36, -0.22, 0.78, (0.17, 0.15, 0.095), ( 6, -10, -16), 406, 0.91, 0.92, 0.88),
        ( 1.14,  0.22, 0.66, (0.18, 0.14, 0.090), (-8, -14,  18), 407, 0.97, 0.95, 0.91),
        ( 0.94, -0.21, 0.54, (0.17, 0.14, 0.090), ( 7, -13, -15), 408, 0.90, 0.91, 0.88),
    ]
    for cx, cy, cz, rads, rot_d, seed, rt, gt, bt in breach_teeth:
        add_cleaved_stone(
            bm, uv, col, Vector((cx, cy, cz)), rads, rot_d, seed,
            col_bot=tint_col(c_ground, rt, gt, bt),
            col_top=tint_col(c_cap_t, rt, gt, bt),
            n_cuts=4,
        )

    # Thin wedged flat chinking/pinning stones tucked into ragged breach course seams
    # and beneath the slipping crooked capstones (authentic dry-stone masonry detail)
    chinking_stones = [
        # (cx, cy, cz, hx, hy, hz, rot_deg, rt, gt, bt)
        (-1.60, -0.28, 0.935, 0.13, 0.11, 0.032, (-6.0, 10.0,  8.0), 0.92, 0.93, 0.90),
        (-1.32, -0.02, 0.760, 0.15, 0.18, 0.034, ( 3.0,  8.0, -5.0), 0.97, 0.95, 0.91),
        (-1.16,  0.14, 0.625, 0.14, 0.15, 0.030, (-4.0, 12.0, 12.0), 0.88, 0.90, 0.89),
        (-0.96, -0.10, 0.515, 0.15, 0.16, 0.032, ( 6.0,  9.0, -9.0), 0.95, 0.93, 0.88),
        ( 1.82,  0.26, 0.925, 0.14, 0.12, 0.032, ( 7.0, -8.0, -7.0), 0.93, 0.93, 0.90),
        ( 1.50,  0.04, 0.815, 0.15, 0.17, 0.034, (-3.0, -9.0,  6.0), 0.96, 0.94, 0.89),
        ( 1.24, -0.12, 0.705, 0.14, 0.16, 0.030, ( 5.0, -11.0, -10.0), 0.89, 0.91, 0.88),
        ( 1.02,  0.10, 0.585, 0.15, 0.16, 0.032, (-5.0, -10.0,  8.0), 0.94, 0.92, 0.88),
    ]
    for cx, cy, cz, hx, hy, hz, rot_d, rt, gt, bt in chinking_stones:
        add_transformed_frustum(
            bm, uv, col, Vector((cx, cy, cz)),
            hx, hy, hx * 0.86, hy * 0.86, hz,
            rot_deg=rot_d,
            col_bot=tint_col(c_eave, rt, gt, bt),
            col_top=tint_col(c_cap_t, rt, gt, bt),
            uv_mode="carved",
        )

    # Irregular rough crown stones wedged into the top of the collapsed central breach
    # (embedded ~10 cm into the breach core so silhouette is convincingly rocky)
    breach_crest_stones = [
        (-0.74,  0.06, 0.50, (0.20, 0.24, 0.13), (8, 12, -18), 101, 0.95, 0.94, 0.90),
        (-0.44, -0.10, 0.44, (0.19, 0.21, 0.12), (-10, 14, 25), 102, 0.89, 0.91, 0.88),
        (-0.14,  0.08, 0.42, (0.22, 0.22, 0.13), (6, -8, 12), 103, 0.97, 0.94, 0.89),
        ( 0.18, -0.05, 0.48, (0.23, 0.24, 0.14), (-8, -11, -22), 104, 0.92, 0.93, 0.91),
        ( 0.48,  0.10, 0.43, (0.19, 0.20, 0.12), (12, -6, 30), 105, 0.96, 0.93, 0.88),
        ( 0.78, -0.08, 0.50, (0.20, 0.23, 0.13), (-7, -14, -14), 106, 0.90, 0.92, 0.89),
    ]
    for cx, cy, cz, rads, rot_d, seed, rt, gt, bt in breach_crest_stones:
        add_cleaved_stone(
            bm, uv, col, Vector((cx, cy, cz)), rads, rot_d, seed,
            col_bot=tint_col(c_ground, rt, gt, bt),
            col_top=tint_col(c_cap_t, rt, gt, bt),
            n_cuts=4,
        )

    # ------------------------------------------------------------------
    # 3) Missing & crooked coping capstones on intact shoulders
    #    - Left cap 1: intact, gently settled, subtle pale sage lichen top
    #    - Left cap 2: visibly tilted & slipped partway off the breach edge
    #    - Central ~2.5 m: capstones completely missing
    #    - Right cap 1: visibly crooked & slipped toward back (+Y) and breach (-X)
    # ------------------------------------------------------------------
    # Cap L1 (mostly intact on left shoulder, X = -2.35..-1.80, pale sage lichen patina on top)
    add_transformed_frustum(
        bm, uv, col, Vector((-2.07, 0.01, 1.045)),
        0.28, 0.382, 0.25, 0.322, 0.098,
        rot_deg=(2.0, 2.5, -2.0),
        col_bot=tint_col(c_cap_b, 0.96, 0.96, 0.94),
        col_top=tint_col(c_cap_t, 0.99, 0.98, 0.95),
        col_top_cap=c_lichen_top,
        uv_mode="carved",
    )
    # Cap L2 (crooked & slipping off front-right edge into breach, X ~ -1.52)
    add_transformed_frustum(
        bm, uv, col, Vector((-1.52, -0.075, 1.015)),
        0.26, 0.372, 0.23, 0.312, 0.096,
        rot_deg=(-15.0, 14.0, 9.0),
        col_bot=tint_col(c_cap_b, 0.92, 0.93, 0.92),
        col_top=tint_col(c_cap_t, 0.98, 0.97, 0.93),
        col_fracture_side=(1, c_fracture),
        uv_mode="carved",
        skew_x_end=0.04,
    )
    # Cap R1 (crooked & slipped partway off right shoulder toward back +Y & breach -X)
    add_transformed_frustum(
        bm, uv, col, Vector((2.05, 0.065, 1.015)),
        0.29, 0.378, 0.26, 0.318, 0.095,
        rot_deg=(13.5, -10.5, -11.0),
        col_bot=tint_col(c_cap_b, 0.94, 0.94, 0.92),
        col_top=tint_col(c_cap_t, 0.98, 0.97, 0.94),
        col_top_cap=tint_col(c_lichen_top, 1.02, 0.99, 0.98),
        col_fracture_side=(3, c_fracture),
        uv_mode="carved",
        skew_x_end=-0.035,
    )

    # ------------------------------------------------------------------
    # 4) Left End Pier (intact battered pier, Z ~ 1.25 m, bold chipped corner
    #    on inner-front (+X, -Y) cap, outer -X edge hits EXACT X = -3.000 m!)
    # ------------------------------------------------------------------
    px_l = -2.67
    r_l_root = chamfer_ring_pts(px_l, 0.0, 0.320, 0.520, 0.055, WALL_ROOT_Z)
    r_l_gnd = chamfer_ring_pts(px_l, 0.0, 0.300, 0.480, 0.050, 0.00)
    r_l_top = chamfer_ring_pts(px_l, 0.0, 0.275, 0.425, 0.045, 1.06)
    # Overhanging cap: hx = 0.330 -> px_l - 0.330 = -3.000 m EXACT!
    # Bold snapped-off corner fracture on inner-front (+X, -Y) corner + weathered tilt
    r_l_cap0 = chamfer_ring_pts(
        px_l, 0.0, 0.330, 0.470, 0.055, 1.06,
        z_slope_x=-0.045, z_slope_y=0.020, chip_inner_front=0.20, chip_z_drop=0.025,
    )
    r_l_cap1 = chamfer_ring_pts(
        px_l, 0.0, 0.330, 0.470, 0.055, 1.140,
        z_slope_x=-0.045, z_slope_y=0.020, chip_inner_front=0.24, chip_z_drop=0.072,
    )
    r_l_peak = chamfer_ring_pts(
        px_l - 0.020, 0.020, 0.090, 0.140, 0.024, LEFT_PIER_TOP_Z,
        z_slope_x=-0.045, z_slope_y=0.020, chip_inner_front=0.035, chip_z_drop=0.025,
    )

    add_ring_cap(bm, uv, col, r_l_root, False, c_root, uv_mode="stone")
    add_loft_ring(bm, uv, col, r_l_root, r_l_gnd, px_l, 0.0, c_root, c_ground, "stone")
    add_loft_ring(bm, uv, col, r_l_gnd, r_l_top, px_l, 0.0, c_ground, c_eave, "stone")
    add_loft_ring(bm, uv, col, r_l_top, r_l_cap0, px_l, 0.0, c_eave, c_cap_b, "carved")
    add_loft_ring(bm, uv, col, r_l_cap0, r_l_cap1, px_l, 0.0, c_cap_b, c_cap_t, "carved")
    add_loft_ring(bm, uv, col, r_l_cap1, r_l_peak, px_l, 0.0, c_cap_b, c_lichen_top, "carved")
    add_ring_cap(bm, uv, col, r_l_peak, True, c_lichen_top, uv_mode="carved")

    # ------------------------------------------------------------------
    # 5) Right End Pier (crumbling capless pier with jagged stepped masonry
    #    teeth up to ~1.12 m; outer +X edge hits EXACT X = +3.000 m!)
    # ------------------------------------------------------------------
    px_r = 2.68
    # hx = 0.320 at root -> 2.68 + 0.320 = +3.000 m EXACT!
    r_r_root = chamfer_ring_pts(px_r, 0.0, 0.320, 0.520, 0.055, WALL_ROOT_Z)
    r_r_gnd = chamfer_ring_pts(px_r, 0.0, 0.312, 0.480, 0.050, 0.00)
    # Jagged stepped break sloping down toward inner breach (-X) and front (-Y)
    # while meeting the Z = 0.93 right shoulder solidly with zero gap under Cap R1
    r_r_top = chamfer_ring_pts(
        px_r, 0.0, 0.285, 0.430, 0.048, 0.91,
        z_slope_x=0.10, z_slope_y=0.05,
    )
    add_ring_cap(bm, uv, col, r_r_root, False, c_root, uv_mode="stone")
    add_loft_ring(bm, uv, col, r_r_root, r_r_gnd, px_r, 0.0, c_root, c_ground, "stone")
    add_loft_ring(bm, uv, col, r_r_gnd, r_r_top, px_r, 0.0, c_ground, c_mid, "stone")
    add_ring_cap(bm, uv, col, r_r_top, True, c_breach_top, uv_mode="stone")

    # 3 bold asymmetric stepped dry-stone masonry "teeth" atop the capless right pier
    # (kept strictly inside X <= +2.995 m so right pier outer X remains exact +3.000 m)
    right_pier_teeth = [
        # Tall surviving outer-back corner tooth (peaking ~1.13 m)
        (2.81,  0.17, 1.020, 0.155, 0.220, 0.110, (-3.0, -4.0, 3.0), 0.98, 0.96, 0.92),
        # Mid-height outer-front broken tooth (peaking ~1.02 m, slightly canted)
        (2.80, -0.19, 0.945, 0.160, 0.185, 0.075, (6.0, -7.0, -5.0), 0.91, 0.92, 0.89),
        # Lower tilted inner tooth sliding toward the breach (leaving open missing-stone notch at +2.54, -0.20)
        (2.53,  0.10, 0.935, 0.155, 0.205, 0.070, (-5.0, -12.0, 8.0), 0.94, 0.92, 0.88),
    ]
    for cx, cy, cz, hx, hy, hz, rot_d, rt, gt, bt in right_pier_teeth:
        add_transformed_frustum(
            bm, uv, col, Vector((cx, cy, cz)),
            hx, hy, hx * 0.82, hy * 0.82, hz,
            rot_deg=rot_d,
            col_bot=tint_col(c_ground, rt, gt, bt),
            col_top=tint_col(c_cap_t, rt, gt, bt),
            uv_mode="carved",
        )

    # ------------------------------------------------------------------
    # 6) Faceted, Stepped Dry-Stone Buried Talus Embankments (BOTH sides)
    #    Replaces smooth drum with a 3-tier angular rock-ledge embankment
    #    carrying continuous world-aligned stone UVs down to Z = -1.20 m so
    #    even exposed downhill faces on 30 deg slopes read as prairie stone!
    # ------------------------------------------------------------------
    c_talus_mid = safe_srgb(0.75, 0.74, 0.72)
    c_talus_rim = safe_srgb(0.81, 0.80, 0.77)
    c_talus_top = safe_srgb(0.88, 0.86, 0.83)

    def add_rubble_embankment(
        side: float,
        outline_xy: list[tuple[float, float]],
        crest_pts_xyz: list[tuple[float, float, float]],
        seed_offset: int,
    ) -> None:
        """Build a faceted 3-tier stepped angular dry-stone talus embankment
        tapering smoothly to Z = 0.00 m at the meadow rim and stepping outward
        down to SKIRT_ROOT_Z (-1.20 m) with continuous world-aligned stone UVs."""
        area2 = 0.0
        for i in range(len(outline_xy)):
            x0, y0 = outline_xy[i]
            x1, y1 = outline_xy[(i + 1) % len(outline_xy)]
            area2 += x0 * y1 - x1 * y0
        if area2 < 0.0:
            outline_xy = list(reversed(outline_xy))
            crest_pts_xyz = list(reversed(crest_pts_xyz))

        cx = sum(p[0] for p in outline_xy) / len(outline_xy)
        cy = sum(p[1] for p in outline_xy) / len(outline_xy)

        def make_tier(z: float, base_scale: float, jitter_amp: float, tier_seed: int) -> list[Vector]:
            pts = []
            for idx, (x, y) in enumerate(outline_xy):
                # Keep wall-attached inner vertices anchored inside the wall footing
                if abs(y) < 0.36:
                    pts.append(Vector((x, y, z)))
                else:
                    h = (_hash2(idx + seed_offset, tier_seed, 3.3) - 0.5) * 2.0
                    sc = base_scale + h * jitter_amp
                    pts.append(Vector((cx + (x - cx) * sc, cy + (y - cy) * sc, z)))
            return pts

        # 3 battered dry-stone tiers with subtle stepped rock-ledge shelves below Z = 0
        r_bot = make_tier(SKIRT_ROOT_Z, 1.13, 0.035, 1)
        r_t1_b = make_tier(-0.82, 1.10, 0.035, 2)
        r_t1_t = make_tier(-0.76, 1.06, 0.030, 3)   # lower stepped rock shelf
        r_t2_b = make_tier(-0.40, 1.04, 0.030, 4)
        r_t2_t = make_tier(-0.34, 1.00, 0.025, 5)   # upper stepped rock shelf
        r_gnd = [Vector((x, y, 0.00)) for x, y in outline_xy]
        r_top = [Vector((x, y, z)) for x, y, z in crest_pts_xyz]

        add_ring_cap(bm, uv, col, r_bot, False, c_root, uv_mode="stone")
        add_loft_ring(bm, uv, col, r_bot, r_t1_b, cx, cy, c_root, c_talus_mid, "stone")
        add_loft_ring(bm, uv, col, r_t1_b, r_t1_t, cx, cy, c_talus_mid, c_talus_rim, "stone")
        add_loft_ring(bm, uv, col, r_t1_t, r_t2_b, cx, cy, c_talus_mid, c_talus_rim, "stone")
        add_loft_ring(bm, uv, col, r_t2_b, r_t2_t, cx, cy, c_talus_rim, c_ground, "stone")
        add_loft_ring(bm, uv, col, r_t2_t, r_gnd, cx, cy, c_talus_rim, c_ground, "stone")

        # Sloped dry-stone rubble talus rising smoothly from Z = 0.00 to wall base crest
        for i in range(len(r_gnd)):
            j = (i + 1) % len(r_gnd)
            quad = (r_gnd[i], r_gnd[j], r_top[j], r_top[i])
            add_face(
                bm, uv, col, quad, (0.0, side * 0.45, 0.89), 0,
                colors=[c_talus_rim, c_talus_rim, c_talus_top, c_talus_top], uv_mode="stone",
            )
        add_ring_cap(bm, uv, col, r_top, True, c_talus_top, uv_mode="stone")

    # Front (-Y) faceted angular rock talus embankment
    front_outline = [
        (-1.24, -0.34),
        (-1.08, -0.74),
        (-0.62, -1.04),
        (-0.18, -1.10),
        ( 0.24, -1.08),
        ( 0.76, -0.86),
        ( 1.12, -0.54),
        ( 1.16, -0.30),
        (-0.04, -0.26),
    ]
    front_crest = [
        (-0.86, -0.36, 0.20),
        (-0.68, -0.54, 0.19),
        (-0.38, -0.66, 0.21),
        (-0.10, -0.68, 0.22),
        ( 0.18, -0.64, 0.22),
        ( 0.52, -0.54, 0.20),
        ( 0.80, -0.42, 0.18),
        ( 0.80, -0.32, 0.22),
        (-0.04, -0.30, 0.26),
    ]
    add_rubble_embankment(-1.0, front_outline, front_crest, seed_offset=11)

    # Back (+Y) faceted angular rock talus embankment
    back_outline = [
        (-1.10,  0.30),
        (-0.02,  0.26),
        ( 1.20,  0.32),
        ( 1.14,  0.66),
        ( 0.70,  0.96),
        ( 0.24,  0.98),
        (-0.24,  0.96),
        (-0.78,  0.78),
        (-1.08,  0.52),
    ]
    back_crest = [
        (-0.74,  0.34, 0.19),
        (-0.02,  0.30, 0.25),
        ( 0.82,  0.34, 0.21),
        ( 0.78,  0.48, 0.19),
        ( 0.46,  0.62, 0.20),
        ( 0.14,  0.62, 0.21),
        (-0.18,  0.60, 0.21),
        (-0.54,  0.50, 0.18),
        (-0.74,  0.42, 0.18),
    ]
    add_rubble_embankment(1.0, back_outline, back_crest, seed_offset=37)

    # ------------------------------------------------------------------
    # 7) Cracked-in-Two Fallen Capstone, Layered Cleaved Rubble, and
    #    Lived-In Prairie Abandonment Props (Gate Hinge + Splintered Rail)
    #    Every piece sits strictly INSIDE the buried embankment footprints!
    # ------------------------------------------------------------------
    # Dramatically split/cracked-in-two front fallen capstone (matching jagged sheared halves!)
    # Half A (left larger snapped half resting high on front talus)
    add_transformed_frustum(
        bm, uv, col, Vector((-0.34, -0.72, 0.165)),
        0.23, 0.27, 0.20, 0.23, 0.095,
        rot_deg=(16.0, -14.0, 20.0),
        col_bot=tint_col(c_ground, 0.94, 0.93, 0.90),
        col_top=tint_col(c_cap_t, 0.98, 0.97, 0.94),
        col_top_cap=tint_col(c_lichen_top, 1.03, 0.99, 0.99),
        col_fracture_side=(1, c_fracture),
        uv_mode="carved",
        skew_x_end=0.075,
    )
    # Half B (matching sheared mate slipped slightly further downslope with crisp V-crack gap)
    add_transformed_frustum(
        bm, uv, col, Vector((0.12, -0.82, 0.115)),
        0.19, 0.25, 0.16, 0.21, 0.092,
        rot_deg=(21.0, 15.0, -11.0),
        col_bot=tint_col(c_ground, 0.92, 0.92, 0.90),
        col_top=tint_col(c_cap_t, 0.97, 0.96, 0.93),
        col_fracture_side=(3, c_fracture),
        uv_mode="carved",
        skew_x_start=-0.075,
    )
    # Broken fallen capstone #2 (back +Y side, smaller snapped coping piece)
    add_transformed_frustum(
        bm, uv, col, Vector((0.40, 0.68, 0.13)),
        0.25, 0.24, 0.21, 0.20, 0.088,
        rot_deg=(-16.0, 13.0, -28.0),
        col_bot=tint_col(c_ground, 0.91, 0.92, 0.89),
        col_top=tint_col(c_cap_t, 0.96, 0.95, 0.92),
        col_fracture_side=(3, c_fracture),
        uv_mode="carved",
        skew_x_start=-0.055,
    )

    # Cluster of layered faceted angular fallen fieldstones on front (-Y) and back (+Y) aprons
    # (cx, cy, cz, (rx, ry, rz), rot_deg, seed, rt, gt, bt)
    spilled_stones = [
        # Front (-Y) primary & layered medium/small rubble stones spilling downslope
        (-0.92, -0.56, 0.14, (0.21, 0.17, 0.14), (12, 18, 35), 201, 0.96, 0.94, 0.89),
        (-0.68, -0.82, 0.10, (0.22, 0.18, 0.13), (-8, 22, -40), 202, 0.90, 0.91, 0.88),
        (-0.56, -0.48, 0.22, (0.22, 0.20, 0.15), (15, -12, 18), 203, 0.98, 0.95, 0.91),
        (-0.44, -0.94, 0.05, (0.15, 0.13, 0.09), (-14, 8, 65), 204, 0.92, 0.93, 0.90),
        ( 0.26, -0.52, 0.22, (0.24, 0.21, 0.16), (-10, -16, -24), 205, 0.97, 0.96, 0.92),
        ( 0.44, -0.82, 0.09, (0.20, 0.17, 0.12), (18, 10, 48), 206, 0.89, 0.90, 0.87),
        ( 0.68, -0.62, 0.14, (0.21, 0.17, 0.13), (-12, -18, 12), 207, 0.95, 0.93, 0.88),
        ( 0.92, -0.48, 0.11, (0.17, 0.15, 0.11), (9, -15, -52), 208, 0.91, 0.92, 0.90),
        (-0.04, -0.46, 0.26, (0.19, 0.17, 0.14), (20, 6, 30), 209, 0.94, 0.93, 0.89),
        (-0.08, -0.98, 0.04, (0.14, 0.12, 0.08), (-6, 14, -15), 210, 0.96, 0.94, 0.91),
        # Extra front layered rubble & rim cobbles
        (-0.88, -0.74, 0.06, (0.15, 0.13, 0.09), (14, -10, 22), 219, 0.93, 0.92, 0.89),
        ( 0.30, -0.96, 0.04, (0.14, 0.12, 0.08), (-11, 16, -34), 220, 0.90, 0.92, 0.90),
        ( 0.60, -0.78, 0.07, (0.16, 0.13, 0.09), (8, -14, 52), 221, 0.97, 0.94, 0.89),
        (-0.14, -0.58, 0.20, (0.13, 0.12, 0.08), (-15, 9, -20), 222, 0.91, 0.92, 0.88),
        # Back (+Y) cluster — two stones (#213 & #215) sit right atop & pin the wooden fence rail!
        (-0.86,  0.52, 0.13, (0.20, 0.17, 0.13), (-14, 15, -32), 211, 0.95, 0.93, 0.89),
        (-0.56,  0.60, 0.14, (0.18, 0.15, 0.11), (10, -18, 44), 212, 0.89, 0.91, 0.88),
        (-0.24,  0.58, 0.21, (0.23, 0.19, 0.15), (-8, 12, 16), 213, 0.97, 0.95, 0.91),
        (-0.08,  0.84, 0.07, (0.18, 0.15, 0.10), (16, 9, -58), 214, 0.92, 0.93, 0.90),
        ( 0.12,  0.48, 0.23, (0.22, 0.20, 0.15), (-12, -14, 28), 215, 0.96, 0.94, 0.88),
        ( 0.72,  0.70, 0.10, (0.21, 0.17, 0.12), (14, -10, -18), 216, 0.90, 0.91, 0.88),
        ( 0.94,  0.50, 0.13, (0.19, 0.16, 0.13), (-16, -8, 42), 217, 0.95, 0.94, 0.90),
        ( 0.56,  0.44, 0.19, (0.18, 0.16, 0.13), (8, -20, -35), 218, 0.93, 0.92, 0.89),
        # Extra back layered rubble & embankment rim stones
        ( 0.26,  0.86, 0.06, (0.15, 0.13, 0.09), (-10, 14, 38), 223, 0.94, 0.93, 0.89),
        (-0.34,  0.84, 0.06, (0.14, 0.12, 0.08), (12, -16, -24), 224, 0.91, 0.92, 0.90),
    ]
    for cx, cy, cz, rads, rot_d, seed, rt, gt, bt in spilled_stones:
        add_cleaved_stone(
            bm, uv, col, Vector((cx, cy, cz)), rads, rot_d, seed,
            col_bot=tint_col(c_ground, rt, gt, bt),
            col_top=tint_col(c_cap_t, rt, gt, bt),
            n_cuts=4,
        )

    # 8) Lived-in prairie abandonment details:
    #    - Rusted wrought-iron gate-hinge pintle & snapped strap on left pier inner-front cheek
    #    - Splintered half-buried weathered cedar fence rail stub pinned under back rubble stones
    add_iron_gate_hinge(bm, uv, col)
    add_splintered_fence_rail(bm, uv, col)

    # Weld coincident corners, triangulate, and apply smooth shading + selective
    # 45 deg sharp-crease edge splits so coping corners & cleaved rock arêtes read
    # crisply while organic wall bends & talus slopes stay velvety smooth.
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-4)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.normal_update()
    for f in bm.faces:
        f.smooth = True
    sharp_thresh = math.radians(45.0)
    sharp_edges = []
    for e in bm.edges:
        if len(e.link_faces) == 2:
            if e.calc_face_angle(0.0) > sharp_thresh:
                e.smooth = False
                sharp_edges.append(e)
            else:
                e.smooth = True
    if sharp_edges:
        bmesh.ops.split_edges(bm, edges=sharp_edges)

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


def _finalize_wall_obj(
    asset_id: str,
    bm: bmesh.types.BMesh,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(asset_id)
    obj = bpy.data.objects.new(asset_id, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mats["Stone"])

    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-4)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.normal_update()
    for f in bm.faces:
        f.smooth = True
    sharp_thresh = math.radians(45.0)
    sharp_edges = []
    for e in bm.edges:
        if len(e.link_faces) == 2:
            if e.calc_face_angle(0.0) > sharp_thresh:
                e.smooth = False
                sharp_edges.append(e)
            else:
                e.smooth = True
    if sharp_edges:
        bmesh.ops.split_edges(bm, edges=sharp_edges)

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


def _add_wall_body_stations(
    bm: bmesh.types.BMesh,
    uv,
    col,
    stations: list[tuple[float, float, float, float, float]],
    c_root,
    c_ground,
    c_mid,
    c_eave,
    c_breach_top,
) -> None:
    cols_rings = []
    for x, zt, top_sc, jm, jt in stations:
        zm = zt * 0.50
        hy_r = _wall_hy(WALL_ROOT_Z)
        hy_g = _wall_hy(0.0)
        hy_m = _wall_hy(zm)
        hy_t = _wall_hy(zt) * top_sc
        c_top = c_eave if zt > 0.88 else c_breach_top
        cols_rings.append([
            (WALL_ROOT_Z, -hy_r, hy_r, c_root),
            (0.00, -hy_g, hy_g, c_ground),
            (zm, -(hy_m - jm), hy_m + jm, c_mid),
            (zt, -(hy_t - jt), hy_t + jt, c_top),
        ])

    n_st = len(stations)
    for ix in range(n_st - 1):
        xa = stations[ix][0]
        xb = stations[ix + 1][0]
        ra = cols_rings[ix]
        rb = cols_rings[ix + 1]
        for iz in range(3):
            za0, yfa0, yba0, ca0 = ra[iz]
            za1, yfa1, yba1, ca1 = ra[iz + 1]
            zb0, yfb0, ybb0, cb0 = rb[iz]
            zb1, yfb1, ybb1, cb1 = rb[iz + 1]
            add_face(
                bm, uv, col,
                (Vector((xa, yfa0, za0)), Vector((xb, yfb0, zb0)), Vector((xb, yfb1, zb1)), Vector((xa, yfa1, za1))),
                (0.0, -1.0, 0.0), 0, colors=[ca0, cb0, cb1, ca1], uv_mode="stone",
            )
            add_face(
                bm, uv, col,
                (Vector((xb, ybb0, zb0)), Vector((xa, yba0, za0)), Vector((xa, yba1, za1)), Vector((xb, ybb1, zb1))),
                (0.0, 1.0, 0.0), 0, colors=[cb0, ca0, ca1, cb1], uv_mode="stone",
            )
        za0, yfa0, yba0, ca0 = ra[0]
        zb0, yfb0, ybb0, cb0 = rb[0]
        add_face(
            bm, uv, col,
            (Vector((xa, yfa0, za0)), Vector((xa, yba0, za0)), Vector((xb, ybb0, zb0)), Vector((xb, yfb0, zb0))),
            (0.0, 0.0, -1.0), 0, colors=[ca0, ca0, cb0, cb0], uv_mode="stone",
        )
        zat, yfat, ybat, cat = ra[3]
        zbt, yfbt, ybbt, cbt = rb[3]
        dz = zbt - zat
        dx = xb - xa
        exp_n = Vector((-dz, 0.0, dx)).normalized()
        add_face(
            bm, uv, col,
            (Vector((xa, yfat, zat)), Vector((xb, yfbt, zbt)), Vector((xb, ybbt, zbt)), Vector((xa, ybat, zat))),
            (exp_n.x, exp_n.y, exp_n.z), 0, colors=[cat, cbt, cbt, cat], uv_mode="stone",
        )

    for end_idx, x_sign in ((0, -1.0), (n_st - 1, 1.0)):
        xe = stations[end_idx][0]
        re = cols_rings[end_idx]
        for iz in range(3):
            z0, yf0, yb0, c0 = re[iz]
            z1, yf1, yb1, c1 = re[iz + 1]
            pts = (
                (Vector((xe, yb0, z0)), Vector((xe, yf0, z0)), Vector((xe, yf1, z1)), Vector((xe, yb1, z1)))
                if x_sign < 0.0
                else (Vector((xe, yf0, z0)), Vector((xe, yb0, z0)), Vector((xe, yb1, z1)), Vector((xe, yf1, z1)))
            )
            add_face(bm, uv, col, pts, (x_sign, 0.0, 0.0), 0, colors=[c0, c0, c1, c1], uv_mode="stone")


def build_abandoned_wall_intact(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    """Weathered intact 6.00 m dry-stone prairie wall (no piers, no breach, crooked lichen capstones)."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    c_root = safe_srgb(0.60, 0.62, 0.67)
    c_ground = safe_srgb(0.77, 0.78, 0.80)
    c_mid = safe_srgb(0.94, 0.93, 0.90)
    c_eave = safe_srgb(0.71, 0.73, 0.78)
    c_breach_top = safe_srgb(0.91, 0.89, 0.85)
    c_cap_b = safe_srgb(0.84, 0.84, 0.85)
    c_cap_t = safe_srgb(1.00, 0.99, 0.95)
    c_lichen_top = safe_srgb(0.92, 0.97, 0.88)

    # Full -3.00..+3.00 m continuous battered wall body (exact 6.00 m modular contract)
    stations = [
        (-WALL_HALF_LEN, 0.96, 1.00,  0.000,  0.000),
        (-2.25,          0.97, 1.00,  0.014, -0.008),
        (-1.45,          0.94, 1.00, -0.012,  0.010),
        (-0.65,          0.96, 1.00,  0.016, -0.009),
        ( 0.15,          0.93, 1.00, -0.015,  0.011),
        ( 0.95,          0.95, 1.00,  0.012, -0.008),
        ( 1.75,          0.97, 1.00, -0.010,  0.009),
        ( 2.40,          0.95, 1.00,  0.013, -0.007),
        ( WALL_HALF_LEN, 0.96, 1.00,  0.000,  0.000),
    ]
    _add_wall_body_stations(bm, uv, col, stations, c_root, c_ground, c_mid, c_eave, c_breach_top)

    # 8 hand-laid weathered coping capstones spanning [-2.99..+2.99 m] with gentle settlement tilts
    cap_specs = [
        (-2.62,  0.005, 1.048, 0.36, 0.376, 0.096, ( 1.8,  1.2, -1.5), True),
        (-1.86, -0.012, 1.055, 0.37, 0.380, 0.098, (-2.4, -1.6,  2.2), False),
        (-1.08,  0.015, 1.036, 0.38, 0.374, 0.095, ( 3.1,  2.0, -2.5), True),
        (-0.30, -0.008, 1.052, 0.37, 0.382, 0.099, (-1.9, -2.2,  1.4), False),
        ( 0.46,  0.018, 1.032, 0.36, 0.375, 0.094, ( 3.5,  1.5, -3.0), True),
        ( 1.22, -0.014, 1.046, 0.37, 0.378, 0.097, (-2.8,  2.1,  1.8), False),
        ( 1.98,  0.008, 1.056, 0.36, 0.380, 0.098, ( 2.2, -1.8, -1.6), True),
        ( 2.66, -0.004, 1.046, 0.32, 0.376, 0.095, (-1.5,  1.0,  1.2), False),
    ]
    for cx, cy, cz, hx, hy, hz, rot_d, lichen in cap_specs:
        add_transformed_frustum(
            bm, uv, col, Vector((cx, cy, cz)),
            hx, hy, hx * 0.90, hy * 0.85, hz,
            rot_deg=rot_d,
            col_bot=tint_col(c_cap_b, 0.96, 0.96, 0.94),
            col_top=tint_col(c_cap_t, 0.99, 0.98, 0.95),
            col_top_cap=c_lichen_top if lichen else None,
            uv_mode="carved",
        )

    # Embedded fieldstone headers projecting subtly ~4 cm from battered faces
    embedded_headers = [
        (-2.15, -1.0, 0.58, (0.24, 0.14, 0.125), ( 3,  4, -5), 501, 0.96, 0.94, 0.90),
        (-1.10,  1.0, 0.42, (0.25, 0.14, 0.125), (-4, -3,  6), 502, 0.91, 0.92, 0.89),
        (-0.12, -1.0, 0.66, (0.22, 0.14, 0.120), ( 4, -4,  5), 503, 0.97, 0.95, 0.91),
        ( 1.05, -1.0, 0.38, (0.24, 0.14, 0.125), (-3,  5, -4), 504, 0.94, 0.93, 0.89),
        ( 2.08,  1.0, 0.62, (0.23, 0.14, 0.120), ( 3, -3,  4), 505, 0.95, 0.93, 0.90),
    ]
    for cx, side, cz, rads, rot_d, seed, rt, gt, bt in embedded_headers:
        wall_hy = _wall_hy(cz)
        cy = side * (wall_hy - rads[1] + 0.040)
        add_cleaved_stone(
            bm, uv, col, Vector((cx, cy, cz)), rads, rot_d, seed,
            col_bot=tint_col(c_ground, rt, gt, bt),
            col_top=tint_col(c_cap_t, rt, gt, bt),
            n_cuts=5,
        )

    return _finalize_wall_obj("pp_abandoned_wall_intact", bm, mats)


def build_abandoned_wall_weathered(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    """Weathered 6.00 m dry-stone wall with a shallow missing-coping slump (no deep breach, no hinge)."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    c_root = safe_srgb(0.60, 0.62, 0.67)
    c_ground = safe_srgb(0.77, 0.78, 0.80)
    c_mid = safe_srgb(0.94, 0.93, 0.90)
    c_eave = safe_srgb(0.71, 0.73, 0.78)
    c_breach_top = safe_srgb(0.91, 0.89, 0.85)
    c_cap_b = safe_srgb(0.84, 0.84, 0.85)
    c_cap_t = safe_srgb(1.00, 0.99, 0.95)
    c_lichen_top = safe_srgb(0.92, 0.97, 0.88)
    c_fracture = safe_srgb(0.98, 0.95, 0.89)

    # Full -3.00..+3.00 m wall with a calm shallow top-course dip across X = +0.15..+1.55 m
    stations = [
        (-WALL_HALF_LEN, 0.96, 1.00,  0.000,  0.000),
        (-2.10,          0.95, 1.00,  0.015, -0.008),
        (-1.20,          0.96, 1.00, -0.012,  0.010),
        (-0.35,          0.94, 1.00,  0.014, -0.009),
        ( 0.10,          0.93, 0.99, -0.010,  0.008),
        ( 0.18,          0.80, 0.97, -0.010,  0.009),
        ( 0.62,          0.74, 0.94,  0.014, -0.011),
        ( 1.08,          0.72, 0.94, -0.012,  0.010),
        ( 1.48,          0.79, 0.97,  0.011, -0.008),
        ( 1.56,          0.94, 1.00,  0.010, -0.007),
        ( 2.28,          0.96, 1.00, -0.012,  0.008),
        ( WALL_HALF_LEN, 0.96, 1.00,  0.000,  0.000),
    ]
    _add_wall_body_stations(bm, uv, col, stations, c_root, c_ground, c_mid, c_eave, c_breach_top)

    # Coping capstones on the intact shoulders; missing across the shallow dip
    cap_specs = [
        (-2.62,  0.006, 1.048, 0.36, 0.376, 0.096, ( 2.0,  1.4, -1.8), True,  None),
        (-1.86, -0.010, 1.042, 0.37, 0.378, 0.096, (-3.0, -1.8,  2.5), False, None),
        (-1.08,  0.014, 1.050, 0.37, 0.376, 0.098, ( 2.4,  2.2, -2.0), True,  None),
        (-0.32, -0.025, 1.025, 0.35, 0.372, 0.095, (-7.5,  8.5,  4.0), False, (1, c_fracture)),
        ( 1.92,  0.022, 1.030, 0.34, 0.374, 0.095, ( 6.5, -7.0, -5.0), True,  (3, c_fracture)),
        ( 2.64, -0.004, 1.048, 0.34, 0.376, 0.096, (-1.8,  1.2,  1.5), False, None),
    ]
    for cx, cy, cz, hx, hy, hz, rot_d, lichen, frac in cap_specs:
        add_transformed_frustum(
            bm, uv, col, Vector((cx, cy, cz)),
            hx, hy, hx * 0.89, hy * 0.84, hz,
            rot_deg=rot_d,
            col_bot=tint_col(c_cap_b, 0.95, 0.95, 0.93),
            col_top=tint_col(c_cap_t, 0.99, 0.98, 0.94),
            col_top_cap=c_lichen_top if lichen else None,
            col_fracture_side=frac,
            uv_mode="carved",
        )

    # Rough exposed stones sitting in the shallow crest dip
    dip_stones = [
        (0.42, -0.06, 0.77, (0.20, 0.22, 0.12), ( 6,  9, -12), 601, 0.95, 0.94, 0.90),
        (0.84,  0.07, 0.74, (0.22, 0.21, 0.12), (-8,  7,  18), 602, 0.90, 0.92, 0.89),
        (1.24, -0.05, 0.78, (0.19, 0.21, 0.11), ( 5, -9, -16), 603, 0.96, 0.94, 0.89),
    ]
    for cx, cy, cz, rads, rot_d, seed, rt, gt, bt in dip_stones:
        add_cleaved_stone(
            bm, uv, col, Vector((cx, cy, cz)), rads, rot_d, seed,
            col_bot=tint_col(c_ground, rt, gt, bt),
            col_top=tint_col(c_cap_t, rt, gt, bt),
            n_cuts=4,
        )

    # Subtle embedded headers + 3 grounded loose stones tucked tight against the battered base
    embedded_headers = [
        (-1.82, -1.0, 0.56, (0.23, 0.14, 0.125), ( 3,  4, -5), 611, 0.96, 0.94, 0.90),
        (-0.74,  1.0, 0.44, (0.24, 0.14, 0.120), (-4, -3,  6), 612, 0.91, 0.92, 0.89),
        ( 2.24, -1.0, 0.60, (0.23, 0.14, 0.125), ( 4, -4,  5), 613, 0.95, 0.93, 0.90),
    ]
    for cx, side, cz, rads, rot_d, seed, rt, gt, bt in embedded_headers:
        wall_hy = _wall_hy(cz)
        cy = side * (wall_hy - rads[1] + 0.040)
        add_cleaved_stone(
            bm, uv, col, Vector((cx, cy, cz)), rads, rot_d, seed,
            col_bot=tint_col(c_ground, rt, gt, bt),
            col_top=tint_col(c_cap_t, rt, gt, bt),
            n_cuts=5,
        )

    # Grounded fallen stones tucked right against the wall base (embedded into Z < -0.25 m)
    base_stones = [
        (0.58, -0.50, 0.08, (0.24, 0.19, 0.28), ( 8, 12,  22), 621, 0.96, 0.94, 0.90),
        (0.96, -0.46, 0.06, (0.20, 0.17, 0.26), (-6, 10, -28), 622, 0.91, 0.92, 0.89),
        (0.80,  0.48, 0.07, (0.22, 0.18, 0.26), ( 9, -8,  16), 623, 0.94, 0.93, 0.89),
    ]
    for cx, cy, cz, rads, rot_d, seed, rt, gt, bt in base_stones:
        add_cleaved_stone(
            bm, uv, col, Vector((cx, cy, cz)), rads, rot_d, seed,
            col_bot=tint_col(c_root, rt, gt, bt),
            col_top=tint_col(c_cap_t, rt, gt, bt),
            n_cuts=4,
        )

    return _finalize_wall_obj("pp_abandoned_wall_weathered", bm, mats)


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


def export_gltf(obj: bpy.types.Object, asset_id: str = ASSET_ID) -> str:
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
        raise RuntimeError(f"export failed for {ASSET_ID}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Point external URI strictly to ../textures/abandoned_wall_stone.png and clean stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        img["uri"] = f"../textures/{TEX_FILENAME}"
        img["name"] = TEX_FILENAME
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


def verify_gltf(path: str, asset_id: str = ASSET_ID, is_hero: bool = True) -> dict:
    """Verify exported glTF Y-up bounds (exact 6.00 m span, -1.20 m buried root),
    outward normals, matte PBR contract, zero node transforms, and linear COLOR_0 >= 0.27."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"{ASSET_ID}: unexpected node transform '{k}'"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE", f"{ASSET_ID}: alphaMode != OPAQUE"
        assert mat.get("doubleSided") is False, f"{ASSET_ID}: doubleSided not false"
        assert pbr["metallicFactor"] == 0.0, f"{ASSET_ID}: metallic != 0"
        assert pbr["roughnessFactor"] >= 0.96, f"{ASSET_ID}: roughness < 0.96"
        spec = mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor")
        assert spec == 0.0, f"{ASSET_ID}: specularFactor != 0 ({spec})"

    for img in doc.get("images", []):
        assert img.get("uri") == f"../textures/{TEX_FILENAME}", f"{ASSET_ID}: bad image URI {img.get('uri')}"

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
        assert "COLOR_0" in attrs, f"{ASSET_ID}: missing COLOR_0"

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

    assert not has_c1, f"{ASSET_ID}: unexpected COLOR_1 present"
    assert c0_min >= 0.27, f"{ASSET_ID}: COLOR_0 linear min {c0_min:.4f} < 0.27"
    assert c0_min < 0.90 and c0_max > 0.70, (
        f"{ASSET_ID}: suspicious COLOR_0 range [{c0_min:.4f}, {c0_max:.4f}]"
    )

    # Exact 6.00 m modular contract & -1.20 m buried footing in glTF Y-up space
    # Reminder: Blender (x, y, z) -> glTF (x, z, -y)
    assert abs(mins[0] - (-3.00)) < 0.005 and abs(maxs[0] - 3.00) < 0.005, (
        f"{ASSET_ID}: X bounds [{mins[0]:.4f}, {maxs[0]:.4f}] != [-3.00, +3.00]"
    )
    assert abs(mins[1] - WALL_ROOT_Z) < 0.01, f"{asset_id}: min Y={mins[1]:.4f} != {WALL_ROOT_Z}"
    if is_hero:
        assert 1.15 <= maxs[1] <= 1.32, f"{asset_id}: max Y={maxs[1]:.4f} outside [1.15, 1.32]"
        assert 2300 <= total_tris <= 3200, f"{asset_id}: tris={total_tris} outside 2300..3200"
    else:
        assert 1.05 <= maxs[1] <= 1.25, f"{asset_id}: max Y={maxs[1]:.4f} outside [1.05, 1.25]"
        assert 200 <= total_tris <= 2600, f"{asset_id}: tris={total_tris} outside 200..2600"

    def check_dir(label: str, pred, axis: int, sign: float) -> None:
        hits = 0
        wrong = 0
        for _, cen, fn in tris_data:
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

    # Outward-normal checks in glTF Y-up space (Blender -Y -> glTF +Z, Blender +Y -> glTF -Z)
    check_dir("left_shoulder_front", lambda c: -1.95 < c[0] < -1.55 and 0.1 < c[1] < 0.88 and c[2] > 0.30, axis=2, sign=1.0)
    check_dir("left_shoulder_back", lambda c: -2.35 < c[0] < -1.55 and 0.1 < c[1] < 0.90 and c[2] < -0.30, axis=2, sign=-1.0)
    check_dir("right_shoulder_front", lambda c: 1.75 < c[0] < 2.35 and 0.1 < c[1] < 0.88 and c[2] > 0.30, axis=2, sign=1.0)
    check_dir("right_shoulder_back", lambda c: 1.75 < c[0] < 2.35 and 0.1 < c[1] < 0.88 and c[2] < -0.30, axis=2, sign=-1.0)
    check_dir("left_pier_outer", lambda c: c[0] < -2.92 and 0.05 < c[1] < 0.90, axis=0, sign=-1.0)
    check_dir("right_pier_outer", lambda c: c[0] > 2.94 and 0.05 < c[1] < 0.85, axis=0, sign=1.0)
    if is_hero:
        check_dir("left_pier_cap_top", lambda c: c[0] < -2.40 and c[1] > 1.21, axis=1, sign=1.0)
        check_dir("skirt_bottom", lambda c: abs(c[0]) < 1.30 and abs(c[1] - SKIRT_ROOT_Z) < 0.01, axis=1, sign=-1.0)
    check_dir("root_bottom", lambda c: c[1] < WALL_ROOT_Z + 0.01, axis=1, sign=-1.0)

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
# Cycles studio preview render (Front 3/4 + Back 3/4 + translucent Z = 0 datum)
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


def render_preview(wall: bpy.types.Object) -> str:
    """Clean Cycles studio render showing Front 3/4 (left) and Back 3/4 (right)
    resting on a translucent prairie meadow datum plane at Z = 0.0 m with a crisp
    white datum line so both sides of the crumbled breach, spilled rubble, broken
    capstones, and -1.20 m buried foundation are clearly visible."""
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    placements = [
        # (src, x, y, yaw_deg, name)
        (wall, -3.45, 0.0, -26.0, "front34"),
        (wall,  3.45, 0.0, 154.0, "back34"),
    ]
    created = []
    for src, x_pos, y_pos, yaw_deg, name in placements:
        dup = src.copy()
        dup.name = name
        dup.location = (x_pos, y_pos, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    # Translucent dry-prairie ground plane at Z = 0.0 m
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (14.5, 5.2, 1.0)
    gplane.data.materials.append(_make_simple_mat("PrairieDatum", (0.42, 0.44, 0.25, 1.0), alpha=0.42))
    created.append(gplane)

    # Crisp white Z = 0 datum line along the front edge
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -2.58, 0.0))
    dline = bpy.context.active_object
    dline.scale = (14.5, 0.028, 0.028)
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
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 840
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
        bg.inputs[0].default_value = (0.50, 0.62, 0.72, 1.0)
        bg.inputs[1].default_value = 0.85

    # Warm late-afternoon prairie sun from front-left-above
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.95, 0.86)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-32))

    # Cool sky fill from front-right
    bpy.ops.object.light_add(type="AREA", location=(8.0, -14.0, 6.8))
    fill = bpy.context.active_object
    fill.data.energy = 420.0
    fill.data.size = 14.0
    fill.data.color = (0.85, 0.92, 1.0)
    fill.rotation_euler = (math.radians(66), 0.0, math.radians(26))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.08
    height = span.z * 1.65
    visible_h = width * scene.render.resolution_y / scene.render.resolution_x
    if visible_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 120.0
    # Elevated ~22 deg 3/4 view so top capstones, breach rubble, and buried -1.20 m footing all read clearly
    _aim_camera(cam, centre + Vector((0.0, -18.0, 7.2)), centre + Vector((0.0, 0.0, 0.05)))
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


def render_variants_preview(
    wall_intact: bpy.types.Object,
    wall_hero: bpy.types.Object,
    wall_weathered: bpy.types.Object,
) -> str:
    """Cycles studio render of all 3 abandoned wall variants chained end-to-end (18 m run)."""
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_variants.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT") or o.name.startswith("Preview"):
            bpy.data.objects.remove(o, do_unlink=True)

    wall_intact.location = Vector((-6.0, 0.0, 0.0))
    wall_hero.location = Vector((0.0, 0.0, 0.0))
    wall_weathered.location = Vector((6.0, 0.0, 0.0))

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

    world = bpy.data.worlds.new("AbandonedWallVariantsWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.64, 0.78, 0.88, 1.0)
        bg.inputs["Strength"].default_value = 0.85

    sun_d = bpy.data.lights.new("SunV", type="SUN")
    sun_d.energy = 3.0
    sun_d.color = (1.0, 0.95, 0.84)
    sun_o = bpy.data.objects.new("SunV", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = Vector((-0.52, 0.55, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()

    bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "PreviewGround"
    ground.data.materials.append(_make_simple_mat("PrairieGround", (0.34, 0.42, 0.24, 1.0)))

    cam_d = bpy.data.cameras.new("CamV")
    cam_d.lens = 36.0
    cam_o = bpy.data.objects.new("CamV", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    _aim_camera(cam_o, Vector((-7.5, -13.5, 3.6)), Vector((0.0, 0.0, 0.55)))

    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    for w in (wall_intact, wall_hero, wall_weathered):
        w.location = Vector((0.0, 0.0, 0.0))
    return out_path


def main() -> int:
    clear_scene()
    existing_tex = os.path.join(TEX_DIR, TEX_FILENAME)
    tex_path = existing_tex if os.path.isfile(existing_tex) else generate_textures()["stone"]
    mats = {
        "Stone": make_material("Stone", tex_path),
    }

    wall_hero = build_abandoned_wall(mats)
    wall_intact = build_abandoned_wall_intact(mats)
    wall_weathered = build_abandoned_wall_weathered(mats)

    for asset_id, wall, is_hero in (
        (ASSET_ID, wall_hero, True),
        ("pp_abandoned_wall_intact", wall_intact, False),
        ("pp_abandoned_wall_weathered", wall_weathered, False),
    ):
        gltf_path = export_gltf(wall, asset_id)
        info = verify_gltf(gltf_path, asset_id, is_hero=is_hero)
        print(
            f"VERIFIED {asset_id}: tris={info['triangles']} mats={info['material_count']} "
            f"above_ground_m={info['above_ground_m']} aabb_min={info['aabb_min_m']} "
            f"aabb_size={info['aabb_size_m']} footprint_r={info['footprint_radius_m']} "
            f"c0=[{info['c0_min']}, {info['c0_max']}]"
        )
        print("SURFACES:", json.dumps(info["surfaces"]))
    preview_path = render_variants_preview(wall_intact, wall_hero, wall_weathered)
    print(f"PREVIEW: {preview_path}")
    print("PP_ABANDONED_WALL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
