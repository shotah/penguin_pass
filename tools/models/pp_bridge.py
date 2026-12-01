# SPDX-License-Identifier: CC0-1.0
"""Ridable alpine stone-arch bridge with a weathered timber deck.

Designed to match the exact crossing contract in `godot/routes/penguin_pass/route.json`:
- Span along Blender Y (glTF Z): -5.8 m to +5.8 m (11.6 m total).
- Clear roadway width along X: -3.2 m to +3.2 m (6.4 m between stone parapets).
- Riding surface (plank top): Z = 2.15 m (matches crossing `drop_m: 2.15`).
- Lowest masonry feet: Z = 0.0 m (`origin_at_base: true`, `lift_m: 0.0`).

Architectural features:
- Curved stone barrel arch with projecting radial voussoir ring + proud keystone.
- Flared abutment base plinths, deck-level horizontal belt course, solid stone
  parapets with overhanging chamfered coping slabs, and four taller corner
  entrance piers with pyramidal stone caps.
- Tightly fitted transverse timber deck planks flush at Z = 2.15 m over a solid
  recessed sub-deck (no daylight gaps), framed by inner timber wheel-guard curbs.
- World-aligned 4x4 running-bond ashlar stone UVs (`bridge_stone.png`, also
  shared by `pp_hut`) and weathered alpine larch planks (`bridge_plank.png`).
- Direct outward CCW winding (no post-hoc reverse_faces) + glTF normal &
  COLOR_0 verification.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_bridge.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

# Ridable bridge contract — keep exact!
DECK_Z = 2.15
SPAN_HALF = 5.80          # 11.6 m span along Blender Y (glTF Z)
ROAD_HALF = 3.20          # 6.4 m clear width between stone parapets
WALL_W = 0.50             # Parapet masonry thickness
WALL_BASE = DECK_Z - 0.14
PARAPET_TOP = DECK_Z + 0.90
COPING_H = 0.13
PIER_HALF_Y = 0.40        # Entrance corner pier half-length along Y
PIER_OVERHANG_X = 0.09    # Pier projects slightly past parapet outer face
PIER_TOP = DECK_Z + 1.16

ARCH_HALF = 4.35
ARCH_RISE = 1.62
ARCH_STEPS = 18

# 4x4 ashlar block size matching `bridge_stone.png` (shared with `pp_hut`).
BLOCK_W = 0.55
BLOCK_H = 0.32

MAT_STONE = 0
MAT_PLANK = 1


# ---------------------------------------------------------------------------
# Deterministic noise helpers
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


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp3(a: tuple[float, float, float], b: tuple[float, float, float], t: float) -> tuple[float, float, float]:
    return (lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t))


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp01((x - e0) / (e1 - e0)) if abs(e1 - e0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


# ---------------------------------------------------------------------------
# Procedural textures: bridge_stone.png (shared with pp_hut) & bridge_plank.png
# ---------------------------------------------------------------------------


def save_image(name: str, width: int, height: int, buf: list[float]) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    path = os.path.join(TEX_DIR, name)
    img = bpy.data.images.new(name, width, height, alpha=False)
    img.pixels.foreach_set(buf)
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    print(f"wrote {path}")
    return path


def paint_stone() -> str:
    """Seamless 512x512 weathered alpine granite ashlar (4x4 running bond).

    Shared with `pp_hut`: preserves exact 4-across x 4-courses layout while
    replacing synthetic dot/cross artifacts with natural chiseled alpine stone.
    """
    n = 512
    buf = [0.0] * (n * n * 4)

    # Distinct per-block stone tints (cool slate-granite + warm weathered limestone mix)
    palette = [
        (0.49, 0.50, 0.51),
        (0.43, 0.44, 0.46),
        (0.54, 0.53, 0.50),
        (0.46, 0.45, 0.43),
        (0.51, 0.52, 0.53),
        (0.41, 0.42, 0.44),
        (0.56, 0.54, 0.50),
        (0.45, 0.46, 0.45),
    ]
    mortar_base = (0.20, 0.21, 0.19)
    moss_tint = (0.24, 0.33, 0.17)

    for py in range(n):
        v = py / n
        row = py * n
        cv = int(v * 4.0) % 4
        vv = (v * 4.0) % 1.0
        for px in range(n):
            u = px / n
            # Running bond: odd courses offset by half a stone
            u_shifted = (u + (0.125 if cv % 2 == 1 else 0.0)) % 1.0
            cu = int(u_shifted * 4.0) % 4
            uu = (u_shifted * 4.0) % 1.0

            # Organic wobble on mortar line so joints feel hand-laid, not CAD grid
            j_wobble = (fbm_periodic(u, v, 16, 16, 2, 13.0) - 0.5) * 0.022
            edge_u = min(uu, 1.0 - uu) + j_wobble
            edge_v = min(vv, 1.0 - vv) + j_wobble
            edge = min(edge_u, edge_v)

            grain_coarse = fbm_periodic(u, v, 8, 8, 3, 29.0)
            grain_fine = fbm_periodic(u, v, 32, 32, 3, 53.0)
            speckle = fbm_periodic(u, v, 64, 64, 2, 79.0)

            if edge < 0.036:
                # Recessed weathered mortar with subtle natural moss in crevices
                m_patch = smoothstep(0.52, 0.82, grain_coarse)
                col = lerp3(mortar_base, moss_tint, m_patch * 0.38)
                col = tuple(clamp01(c * (0.85 + 0.30 * grain_fine)) for c in col)
            else:
                # Pick block base tint deterministically
                b_idx = int(hash2(cu, cv, 7.0) * len(palette)) % len(palette)
                base = palette[b_idx]
                b_var = 0.90 + 0.20 * hash2(cu, cv, 19.0)

                # Soft chiseled edge bevel + subtle top-left directional highlight
                bevel = smoothstep(0.036, 0.115, edge)
                top_hi = (vv - 0.5) * 0.09 + (0.5 - uu) * 0.04
                # Gentle chiseled surface undulation + mineral speckle
                tex_mod = (grain_coarse - 0.5) * 0.14 + (grain_fine - 0.5) * 0.10 + (speckle - 0.5) * 0.06
                shade = b_var * (0.76 + 0.24 * bevel) + top_hi + tex_mod

                col = tuple(clamp01(c * shade) for c in base)

                # Very subtle lichen/moss creeping up ONLY right above the lower mortar seam
                lower_moss = (1.0 - smoothstep(0.03, 0.20, vv)) * smoothstep(0.56, 0.84, grain_coarse)
                if lower_moss > 0.01:
                    col = lerp3(col, moss_tint, lower_moss * 0.35)

            i = (row + px) * 4
            buf[i], buf[i + 1], buf[i + 2], buf[i + 3] = col[0], col[1], col[2], 1.0

    return save_image("bridge_stone.png", n, n, buf)


def paint_plank() -> str:
    """Seamless 512x512 weathered alpine larch/oak timber grain texture.

    U runs lengthwise along a plank; V runs across the grain width.
    Individual plank gaps are modeled in 3D geometry (no painted fake seams
    cutting across physical boards).
    """
    n = 512
    buf = [0.0] * (n * n * 4)

    warm_larch = (0.48, 0.35, 0.22)
    deep_heart = (0.37, 0.26, 0.16)
    weathered_silver = (0.54, 0.47, 0.38)

    for py in range(n):
        v = py / n
        row = py * n
        # Gentle organic tone variation across V (wraps seamlessly at 0/1)
        band = 0.5 + 0.5 * math.sin(v * math.tau * 2.0 + 0.4)
        tone = lerp3(deep_heart, warm_larch, 0.35 + 0.55 * band)

        for px in range(n):
            u = px / n
            # Elongated woodgrain fibers running cleanly along U
            warp = (fbm_periodic(u, v, 4, 8, 2, 11.0) - 0.5) * 0.07
            grain_long = fbm_periodic(u, (v + warp) % 1.0, 4, 36, 3, 27.0)
            grain_fine = fbm_periodic(u, v, 8, 64, 2, 43.0)
            weather = fbm_periodic(u, v, 4, 4, 2, 61.0)

            shade = 0.80 + 0.30 * grain_long + 0.10 * (grain_fine - 0.5)
            col = tuple(clamp01(c * shade) for c in tone)
            # Subtle sun-bleached alpine silvering along weathered fibers
            w_mix = smoothstep(0.48, 0.85, weather) * 0.26
            col = lerp3(col, weathered_silver, w_mix)

            i = (row + px) * 4
            buf[i], buf[i + 1], buf[i + 2], buf[i + 3] = col[0], col[1], col[2], 1.0

    return save_image("bridge_plank.png", n, n, buf)


# ---------------------------------------------------------------------------
# Outward-wound BMesh helpers (no post-hoc reverse_faces!)
# ---------------------------------------------------------------------------


def arch_z(y: float) -> float:
    t = max(-1.0, min(1.0, y / ARCH_HALF))
    return ARCH_RISE * (1.0 - t * t)


def _ao_color(val: float) -> tuple[float, float, float, float]:
    v = clamp01(val)
    return (v, v, v, 1.0)


def _stone_uv(p: Vector, normal: Vector) -> tuple[float, float]:
    """World-aligned 4x4 ashlar UVs matching `pp_hut` (no per-box course resets)."""
    ax, ay, az = abs(normal.x), abs(normal.y), abs(normal.z)
    if az >= ax and az >= ay:
        # Horizontal top/bottom cap: U along bridge Y, V across X
        return (p.y / (BLOCK_W * 4.0), p.x / (BLOCK_W * 4.0))
    if ax >= ay:
        # Outer/inner parapet & spandrel wall (±X): U along bridge Y, V up Z
        return (p.y / (BLOCK_W * 4.0), p.z / (BLOCK_H * 4.0))
    # End faces (±Y): U across bridge X, V up Z
    return (p.x / (BLOCK_W * 4.0), p.z / (BLOCK_H * 4.0))


def _plank_uv(p: Vector, normal: Vector, along_y: bool = False) -> tuple[float, float]:
    """True-scale timber UVs. Deck planks run along X; curbs run along Y."""
    ax, ay, az = abs(normal.x), abs(normal.y), abs(normal.z)
    if along_y:
        if az >= ax and az >= ay:
            return (p.y * 0.32, p.x * 0.90)
        return (p.y * 0.32, p.z * 1.40)
    # Transverse deck planks (grain runs along X)
    if az >= ax and az >= ay:
        return (p.x * 0.28, p.y * 0.90)
    if ay >= ax:
        return (p.x * 0.28, p.z * 1.80)
    return (p.y * 0.90, p.z * 1.80)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    coords: list[Vector] | tuple[Vector, ...],
    expected_normal: Vector,
    material: int,
    uvs: list[tuple[float, float]] | None = None,
    cols: list[tuple[float, float, float, float]] | None = None,
    plank_along_y: bool = False,
) -> None:
    """Create a face guaranteed wound CCW around `expected_normal`."""
    pts = list(coords)
    n_calc = (pts[1] - pts[0]).cross(pts[2] - pts[0])
    if n_calc.length < 1e-8:
        return
    en = expected_normal.normalized()
    if n_calc.dot(en) < 0.0:
        pts.reverse()
        if uvs is not None:
            uvs = list(reversed(uvs))
        if cols is not None:
            cols = list(reversed(cols))

    verts = [bm.verts.new(p) for p in pts]
    try:
        face = bm.faces.new(verts)
    except ValueError:
        return
    face.material_index = material
    face.smooth = False
    for idx, (loop, p) in enumerate(zip(face.loops, pts)):
        if uvs is not None:
            loop[uv_layer].uv = uvs[idx]
        elif material == MAT_STONE:
            loop[uv_layer].uv = _stone_uv(p, en)
        else:
            loop[uv_layer].uv = _plank_uv(p, en, along_y=plank_along_y)
        loop[col_layer] = cols[idx] if cols is not None else _ao_color(1.0)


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
    ao_bot: float = 0.88,
    ao_top: float = 1.0,
    skip_bottom: bool = False,
    plank_along_y: bool = False,
) -> None:
    """Outward-wound axis-aligned box with vertical AO gradient."""
    c000 = Vector((x0, y0, z0))
    c100 = Vector((x1, y0, z0))
    c110 = Vector((x1, y1, z0))
    c010 = Vector((x0, y1, z0))
    c001 = Vector((x0, y0, z1))
    c101 = Vector((x1, y0, z1))
    c111 = Vector((x1, y1, z1))
    c011 = Vector((x0, y1, z1))

    cb = _ao_color(ao_bot)
    ct = _ao_color(ao_top)
    c_under = _ao_color(ao_bot * 0.86)

    faces = [
        ((c001, c101, c111, c011), Vector((0, 0, 1)), [ct, ct, ct, ct]),
        ((c000, c100, c101, c001), Vector((0, -1, 0)), [cb, cb, ct, ct]),
        ((c100, c110, c111, c101), Vector((1, 0, 0)), [cb, cb, ct, ct]),
        ((c110, c010, c011, c111), Vector((0, 1, 0)), [cb, cb, ct, ct]),
        ((c010, c000, c001, c011), Vector((-1, 0, 0)), [cb, cb, ct, ct]),
    ]
    if not skip_bottom:
        faces.append(((c000, c010, c110, c100), Vector((0, 0, -1)), [c_under] * 4))

    for quad, norm, cols in faces:
        add_face(bm, uv_layer, col_layer, quad, norm, material, cols=cols, plank_along_y=plank_along_y)


def add_chamfered_cap(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z_mid: float,
    z_top: float,
    inset: float,
    ao_bot: float = 0.90,
    ao_top: float = 1.0,
) -> None:
    """Stone coping or pier cap with vertical fascia + beveled top slope."""
    # Lower vertical band
    add_box(bm, uv_layer, col_layer, x0, x1, y0, y1, z0, z_mid, MAT_STONE, ao_bot=ao_bot, ao_top=0.96)
    # Upper tapered frustum
    b = [
        Vector((x0, y0, z_mid)),
        Vector((x1, y0, z_mid)),
        Vector((x1, y1, z_mid)),
        Vector((x0, y1, z_mid)),
    ]
    t = [
        Vector((x0 + inset, y0 + inset, z_top)),
        Vector((x1 - inset, y0 + inset, z_top)),
        Vector((x1 - inset, y1 - inset, z_top)),
        Vector((x0 + inset, y1 - inset, z_top)),
    ]
    cb = _ao_color(0.95)
    ct = _ao_color(ao_top)
    # Top flat crown
    add_face(bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), Vector((0, 0, 1)), MAT_STONE, cols=[ct] * 4)
    # Four sloped chamfers
    normals = [Vector((0, -1, 0.8)), Vector((1, 0, 0.8)), Vector((0, 1, 0.8)), Vector((-1, 0, 0.8))]
    for i in range(4):
        j = (i + 1) % 4
        add_face(bm, uv_layer, col_layer, (b[i], b[j], t[j], t[i]), normals[i], MAT_STONE, cols=[cb, cb, ct, ct])


# ---------------------------------------------------------------------------
# Bridge architectural assemblies
# ---------------------------------------------------------------------------


def add_arch_and_spandrels(bm, uv_layer, col_layer) -> None:
    """Curved stone barrel arch, outer spandrel walls, and projecting radial voussoir ring."""
    x_out = ROAD_HALF + WALL_W
    x_in = ROAD_HALF
    ys = [-ARCH_HALF + (2.0 * ARCH_HALF) * i / ARCH_STEPS for i in range(ARCH_STEPS + 1)]
    zs = [arch_z(y) for y in ys]

    # 1) Barrel soffit (underside across the full bridge width, facing downward into stream)
    for i in range(ARCH_STEPS):
        ya, yb = ys[i], ys[i + 1]
        za, zb = zs[i], zs[i + 1]
        # Darker deep inside the arch barrel, slightly brighter near the outer faces
        c_mid = _ao_color(0.68)
        c_edge = _ao_color(0.78)
        # Split into 3 transverse strips so barrel AO shades smoothly across the roadway
        xs = (-x_out, -x_in + 0.6, x_in - 0.6, x_out)
        cs = (c_edge, c_mid, c_mid, c_edge)
        for k in range(3):
            xa, xb = xs[k], xs[k + 1]
            ca, cb = cs[k], cs[k + 1]
            mid_n = Vector((0.0, -(zb - za), -(yb - ya)))
            if mid_n.z > 0:
                mid_n = -mid_n
            # Barrel UV runs cleanly along arch arc and across bridge width
            u0 = i / 4.0
            u1 = (i + 1) / 4.0
            va = xa / (BLOCK_W * 4.0)
            vb = xb / (BLOCK_W * 4.0)
            add_face(
                bm,
                uv_layer,
                col_layer,
                (Vector((xa, yb, zb)), Vector((xb, yb, zb)), Vector((xb, ya, za)), Vector((xa, ya, za))),
                mid_n,
                MAT_STONE,
                uvs=[(u1, va), (u1, vb), (u0, vb), (u0, va)],
                cols=[ca, cb, cb, ca],
            )

    # 2) Outer spandrel walls filling from arch curve up to WALL_BASE on both sides (±X)
    for side in (-1.0, 1.0):
        x_face = side * x_out
        out_n = Vector((side, 0.0, 0.0))
        for i in range(ARCH_STEPS):
            ya, yb = ys[i], ys[i + 1]
            za, zb = zs[i], zs[i + 1]
            ca_lo = _ao_color(lerp(0.76, 0.90, za / WALL_BASE))
            cb_lo = _ao_color(lerp(0.76, 0.90, zb / WALL_BASE))
            c_hi = _ao_color(0.92)
            add_face(
                bm,
                uv_layer,
                col_layer,
                (
                    Vector((x_face, ya, za)),
                    Vector((x_face, yb, zb)),
                    Vector((x_face, yb, WALL_BASE)),
                    Vector((x_face, ya, WALL_BASE)),
                ),
                out_n,
                MAT_STONE,
                cols=[ca_lo, cb_lo, c_hi, c_hi],
            )

    # 3) Projecting radial arch voussoir ring + proud keystone on both outer faces!
    ring_thick = 0.28
    ring_proj = 0.075
    mid_idx = ARCH_STEPS // 2  # keystone sits right at the arch crown!
    for side in (-1.0, 1.0):
        x_base = side * (x_out - 0.015)  # embed 1.5 cm into spandrel (zero gap!)
        out_n = Vector((side, 0.0, 0.0))
        for i in range(ARCH_STEPS):
            is_key = i in (mid_idx - 1, mid_idx)
            ya, yb = ys[i], ys[i + 1]
            za, zb = zs[i], zs[i + 1]
            # Radial outward direction in YZ plane (perpendicular to arch curve, pointing up/out)
            def radial_out(y_val: float) -> Vector:
                slope = -2.0 * ARCH_RISE * y_val / (ARCH_HALF * ARCH_HALF)
                return Vector((0.0, -slope, 1.0)).normalized()

            ra = radial_out(ya)
            rb = radial_out(yb)
            th = ring_thick * (1.28 if is_key else 1.0)
            proj = ring_proj * (1.45 if is_key else 1.0)
            x_front = side * (x_out + proj)

            # Inner curve points & outer ring points (capped below belt course!)
            in_a = Vector((x_front, ya, za))
            in_b = Vector((x_front, yb, zb))
            out_a_z = min(WALL_BASE + 0.02, za + ra.z * th)
            out_b_z = min(WALL_BASE + 0.02, zb + rb.z * th)
            out_a = Vector((x_front, ya + ra.y * th, out_a_z))
            out_b = Vector((x_front, yb + rb.y * th, out_b_z))

            in_a_bk = Vector((x_base, ya, za))
            in_b_bk = Vector((x_base, yb, zb))
            out_a_bk = Vector((x_base, out_a.y, out_a.z))
            out_b_bk = Vector((x_base, out_b.y, out_b.z))

            # Map each voussoir stone cleanly to one ashlar cell so joints follow the arch!
            cell_u = (i % 4) * 0.25
            cell_v = ((i // 4) % 4) * 0.25
            v_uvs = [
                (cell_u + 0.02, cell_v + 0.02),
                (cell_u + 0.23, cell_v + 0.02),
                (cell_u + 0.23, cell_v + 0.23),
                (cell_u + 0.02, cell_v + 0.23),
            ]
            c_v = _ao_color(1.0 if is_key else (0.94 if i % 2 == 0 else 0.99))
            c_sh = _ao_color(0.76)

            # Outer face of voussoir stone
            add_face(bm, uv_layer, col_layer, (in_a, in_b, out_b, out_a), out_n, MAT_STONE, uvs=v_uvs, cols=[c_v] * 4)
            # Outer rim (top edge of arch ring)
            rim_n = (ra + rb).normalized()
            add_face(bm, uv_layer, col_layer, (out_a, out_b, out_b_bk, out_a_bk), rim_n, MAT_STONE, uvs=v_uvs, cols=[c_v, c_v, c_sh, c_sh])
            # Underside lip of voussoir ring
            add_face(bm, uv_layer, col_layer, (in_a_bk, in_b_bk, in_b, in_a), -rim_n, MAT_STONE, uvs=v_uvs, cols=[c_sh] * 4)
            # Keystone stepped side cheeks
            if is_key:
                if i == mid_idx - 1:
                    add_face(bm, uv_layer, col_layer, (in_a_bk, in_a, out_a, out_a_bk), Vector((0, -1, 0)), MAT_STONE, uvs=v_uvs, cols=[c_sh] * 4)
                if i == mid_idx:
                    add_face(bm, uv_layer, col_layer, (in_b, in_b_bk, out_b_bk, out_b), Vector((0, 1, 0)), MAT_STONE, uvs=v_uvs, cols=[c_sh] * 4)


def add_abutments_and_belt(bm, uv_layer, col_layer) -> None:
    """Solid masonry abutments with stepped ground plinths and deck-level belt course."""
    x_out = ROAD_HALF + WALL_W

    # Main abutment blocks at both ends (Y in [-5.8, -4.35] and [+4.35, +5.8])
    for sign in (-1.0, 1.0):
        y0, y1 = (sign * ARCH_HALF, sign * SPAN_HALF)
        if y1 < y0:
            y0, y1 = y1, y0
        add_box(bm, uv_layer, col_layer, -x_out, x_out, y0, y1, 0.0, WALL_BASE, MAT_STONE, ao_bot=0.76, ao_top=0.94, skip_bottom=True)

        # Stepped ground plinth collar projecting outward on outer abutment faces
        plinth_h = 0.42
        plinth_proj = 0.11
        add_chamfered_cap(
            bm,
            uv_layer,
            col_layer,
            -x_out - plinth_proj,
            x_out + plinth_proj,
            y0 - 0.02,
            y1 + 0.02,
            0.0,
            plinth_h - 0.08,
            plinth_h,
            inset=0.08,
            ao_bot=0.74,
            ao_top=0.88,
        )

    # Horizontal belt course / stringcourse running between the entrance piers at deck height
    belt_proj = 0.065
    pier_span = PIER_HALF_Y * 2.0
    for side in (-1.0, 1.0):
        xa = side * (x_out - 0.02)
        xb = side * (x_out + belt_proj)
        if xb < xa:
            xa, xb = xb, xa
        add_box(
            bm,
            uv_layer,
            col_layer,
            xa,
            xb,
            -SPAN_HALF + pier_span - 0.02,
            SPAN_HALF - pier_span + 0.02,
            WALL_BASE - 0.02,
            DECK_Z + 0.02,
            MAT_STONE,
            ao_bot=0.84,
            ao_top=1.0,
        )


def add_parapets_and_piers(bm, uv_layer, col_layer) -> None:
    """Solid alpine stone parapets, chamfered coping slabs, and 4 corner entrance piers."""
    x_out = ROAD_HALF + WALL_W
    x_in = ROAD_HALF
    pier_span = PIER_HALF_Y * 2.0

    for side in (-1.0, 1.0):
        # Parapet stops cleanly at the inner faces of the entrance piers (zero coplanar overlap!)
        xa = side * (x_in + 0.02)
        xb = side * x_out
        if xb < xa:
            xa, xb = xb, xa

        # Main parapet body running strictly between the two entrance piers
        add_box(
            bm,
            uv_layer,
            col_layer,
            xa,
            xb,
            -SPAN_HALF + pier_span - 0.01,
            SPAN_HALF - pier_span + 0.01,
            WALL_BASE,
            PARAPET_TOP,
            MAT_STONE,
            ao_bot=0.86,
            ao_top=0.98,
            skip_bottom=True,
        )

        # Continuous overhanging chamfered stone coping along the parapet top
        add_chamfered_cap(
            bm,
            uv_layer,
            col_layer,
            xa - 0.045,
            xb + 0.045,
            -SPAN_HALF + pier_span - 0.01,
            SPAN_HALF - pier_span + 0.01,
            PARAPET_TOP,
            PARAPET_TOP + COPING_H * 0.62,
            PARAPET_TOP + COPING_H,
            inset=0.055,
            ao_bot=0.90,
            ao_top=1.0,
        )

        # Two proud corner entrance piers at Y = -SPAN_HALF and Y = +SPAN_HALF
        # Piers stand flush at x_in on the roadway side and project proud on the outer side.
        p_in = side * x_in
        p_out = side * (x_out + PIER_OVERHANG_X)
        px0, px1 = (min(p_in, p_out), max(p_in, p_out))
        for end_sign in (-1.0, 1.0):
            py0 = end_sign * SPAN_HALF - (pier_span if end_sign > 0 else 0.0)
            py1 = py0 + pier_span
            add_box(
                bm,
                uv_layer,
                col_layer,
                px0,
                px1,
                py0,
                py1,
                WALL_BASE - 0.02,
                PIER_TOP,
                MAT_STONE,
                ao_bot=0.86,
                ao_top=0.98,
                skip_bottom=True,
            )
            # Pyramidal / chamfered stone capstone topping each entrance pier
            add_chamfered_cap(
                bm,
                uv_layer,
                col_layer,
                px0 - 0.05,
                px1 + 0.05,
                py0 - 0.05,
                py1 + 0.05,
                PIER_TOP,
                PIER_TOP + 0.09,
                PIER_TOP + 0.18,
                inset=0.12,
                ao_bot=0.92,
                ao_top=1.0,
            )


def add_timber_deck(bm, uv_layer, col_layer) -> None:
    """Flush ridable timber plank deck over solid sub-deck + beveled aprons + curbs.

    The road ribbon runs through the crossing at `Z = DECK_Z` (glTF `pos.y + 0.08`).
    Lifting the main timber planks `+0.014 m` above `DECK_Z` prevents asphalt
    Z-fighting, while beveled threshold apron planks at both ends (`Y = ±5.80 m`)
    ramp smoothly down into the asphalt with zero hovering step.
    """
    deck_surface = DECK_Z + 0.014
    apron_len = 0.28

    # 1) Solid dark timber sub-deck backing so zero void/daylight shows between planks
    add_box(
        bm,
        uv_layer,
        col_layer,
        -ROAD_HALF - 0.04,
        ROAD_HALF + 0.04,
        -SPAN_HALF + 0.08,
        SPAN_HALF - 0.08,
        WALL_BASE + 0.005,
        DECK_Z - 0.055,
        MAT_PLANK,
        ao_bot=0.52,
        ao_top=0.56,
    )

    # 2) Beveled threshold apron planks at both bridge ends (smooth transition from asphalt)
    for end_sign in (-1.0, 1.0):
        y_outer = end_sign * SPAN_HALF
        y_inner = end_sign * (SPAN_HALF - apron_len)
        ya, yb = (y_outer, y_inner) if y_outer < y_inner else (y_inner, y_outer)
        za = DECK_Z - 0.012 if y_outer < y_inner else deck_surface
        zb = deck_surface if y_outer < y_inner else DECK_Z - 0.012
        x0, x1 = -ROAD_HALF - 0.03, ROAD_HALF + 0.03
        z_bot = DECK_Z - 0.065
        # Sloped top ramp face (smoothly rises from asphalt up to deck_surface)
        ramp_n = Vector((0.0, -end_sign * (deck_surface - (DECK_Z - 0.012)), apron_len)).normalized()
        c_top = _ao_color(0.94)
        c_edge = _ao_color(0.84)
        add_face(
            bm,
            uv_layer,
            col_layer,
            (Vector((x0, ya, za)), Vector((x1, ya, za)), Vector((x1, yb, zb)), Vector((x0, yb, zb))),
            ramp_n,
            MAT_PLANK,
            cols=[c_edge if y_outer < y_inner else c_top, c_edge if y_outer < y_inner else c_top, c_top if y_outer < y_inner else c_edge, c_top if y_outer < y_inner else c_edge],
        )
        # Inner seam cheek facing the first transverse plank
        add_face(
            bm,
            uv_layer,
            col_layer,
            (Vector((x0, y_inner, z_bot)), Vector((x1, y_inner, z_bot)), Vector((x1, y_inner, deck_surface)), Vector((x0, y_inner, deck_surface))),
            Vector((0.0, -end_sign, 0.0)),
            MAT_PLANK,
            cols=[_ao_color(0.72), _ao_color(0.72), c_top, c_top],
        )

    # 3) Tightly fitted transverse riding planks between the two beveled aprons
    plank_count = 38
    seam = 0.010
    inner_span = (SPAN_HALF - apron_len) * 2.0
    pitch = inner_span / plank_count
    plank_depth = pitch - seam

    for i in range(plank_count):
        y0 = -(SPAN_HALF - apron_len) + i * pitch + seam * 0.5
        y1 = y0 + plank_depth
        # Subtle 0..2 mm positive relief — strictly above DECK_Z so asphalt never pokes through!
        jitter_z = hash2(i, 3.0, 5.0) * 0.0025
        board_shade = 0.90 + 0.10 * hash2(i, 7.0, 11.0)
        add_box(
            bm,
            uv_layer,
            col_layer,
            -ROAD_HALF - 0.03,
            ROAD_HALF + 0.03,
            y0,
            y1,
            DECK_Z - 0.060,
            deck_surface + jitter_z,
            MAT_PLANK,
            ao_bot=board_shade * 0.78,
            ao_top=board_shade,
            skip_bottom=True,
        )

    # 4) Longitudinal wooden wheel-guard curbs hugging the inner parapet bases
    # Sits at X in [3.06, 3.20] and [-3.20, -3.06] — preserves > 6.12 m clear deck!
    curb_w = 0.13
    curb_z0 = deck_surface + 0.030
    curb_z1 = deck_surface + 0.170
    for side in (-1.0, 1.0):
        cx0 = side * ROAD_HALF - (curb_w if side > 0 else 0.0)
        cx1 = cx0 + curb_w
        add_box(
            bm,
            uv_layer,
            col_layer,
            cx0,
            cx1,
            -SPAN_HALF + 0.14,
            SPAN_HALF - 0.14,
            curb_z0,
            curb_z1,
            MAT_PLANK,
            ao_bot=0.80,
            ao_top=0.95,
            plank_along_y=True,
        )
        for bi in range(6):
            by = lerp(-SPAN_HALF + 0.50, SPAN_HALF - 0.50, bi / 5.0)
            add_box(
                bm,
                uv_layer,
                col_layer,
                cx0 + 0.01,
                cx1 - 0.01,
                by - 0.16,
                by + 0.16,
                deck_surface - 0.005,
                curb_z0 + 0.005,
                MAT_PLANK,
                ao_bot=0.70,
                ao_top=0.80,
                skip_bottom=True,
                plank_along_y=True,
            )


def build() -> bpy.types.Object:
    clear_scene()
    mesh = bpy.data.meshes.new("pp_bridge")
    obj = bpy.data.objects.new("pp_bridge", mesh)
    bpy.context.collection.objects.link(obj)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    add_arch_and_spandrels(bm, uv_layer, col_layer)
    add_abutments_and_belt(bm, uv_layer, col_layer)
    add_parapets_and_piers(bm, uv_layer, col_layer)
    add_timber_deck(bm, uv_layer, col_layer)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    tris = sum(len(p.vertices) - 2 for p in mesh.polygons)
    print(f"built pp_bridge: tris={tris} deck_z={DECK_Z}")
    return obj


# ---------------------------------------------------------------------------
# Materials, glTF export, and geometry/normal/COLOR_0 verification
# ---------------------------------------------------------------------------


def make_material(name: str, image_path: str, roughness: float) -> bpy.types.Material:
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
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, "pp_bridge.gltf")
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
        name = "bridge_plank.png" if "plank" in raw else "bridge_stone.png"
        img["uri"] = f"../textures/{name}"
        img["name"] = name
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    for mat in doc.get("materials", []):
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["roughnessFactor"] = 0.96 if mat.get("name") == "Stone" else 0.94

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


def verify_gltf(path: str) -> dict:
    """Verify glTF Y-up bounds, ridable deck height, outward normals, and COLOR_0."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    accessors = doc["accessors"]
    views = doc["bufferViews"]
    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    max_r = 0.0
    total_tris = 0
    surfaces = []
    c0_min = 1.0
    has_c1 = False

    # Normal checks in glTF Y-up coordinates (X=width, Y=height, Z=-Blender_Y)
    deck_up = 0
    inner_left_inward = 0
    inner_right_inward = 0
    outer_left_outward = 0
    outer_right_outward = 0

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

        mat_name = doc["materials"][prim["material"]]["name"]
        for i in range(pacc["count"]):
            x, y, z = struct.unpack_from("<3f", blob, pstart + i * pstride)
            nx, ny, nz = struct.unpack_from("<3f", blob, nstart + i * nstride)
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))

            if mat_name == "Plank" and DECK_Z + 0.010 <= y <= DECK_Z + 0.025 and abs(x) <= ROAD_HALF + 0.1 and ny > 0.9:
                deck_up += 1
            if mat_name == "Stone" and WALL_BASE - 0.02 <= y <= PARAPET_TOP + 0.02:
                if abs(x + ROAD_HALF) < 0.03 and nx > 0.9:
                    inner_left_inward += 1
                if abs(x - ROAD_HALF) < 0.03 and nx < -0.9:
                    inner_right_inward += 1
                if abs(x + ROAD_HALF + WALL_W) < 0.03 and nx < -0.9:
                    outer_left_outward += 1
                if abs(x - ROAD_HALF - WALL_W) < 0.03 and nx > 0.9:
                    outer_right_outward += 1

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

        tris = accessors[prim["indices"]]["count"] // 3
        total_tris += tris
        surfaces.append(
            dict(
                material=mat_name,
                triangles=tris,
                transparency="disabled",
                alpha_scissor_threshold=None,
                cull_disabled=False,
                vertex_color="COLOR_0" in attrs,
            )
        )

    assert deck_up > 0, "Deck plank top normals missing (+Y)!"
    assert inner_left_inward > 0 and inner_right_inward > 0, "Inner parapet normals must face the roadway!"
    assert outer_left_outward > 0 and outer_right_outward > 0, "Outer parapet normals must face outward!"
    assert not has_c1 and c0_min < 0.95, f"COLOR_0 check failed: c0_min={c0_min} has_c1={has_c1}"
    assert abs(mins[1]) < 0.002, f"Bridge feet must sit on glTF Y = 0, got {mins[1]}"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    stats = dict(
        triangles=total_tris,
        height_m=round(size[1], 3),
        footprint_radius_m=round(max_r, 3),
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_size_m=size,
        c0_min=round(c0_min, 3),
        surfaces=surfaces,
    )
    print(
        f"verified pp_bridge.gltf: tris={total_tris} "
        f"(stone={surfaces[0]['triangles']}, plank={surfaces[1]['triangles']}) "
        f"aabb_min={stats['aabb_min_m']} aabb_size={size} c0_min={stats['c0_min']} "
        f"normals_ok=(deck={deck_up}, inL={inner_left_inward}, inR={inner_right_inward})"
    )
    return stats


# ---------------------------------------------------------------------------
# Dual-angle preview sheet (exterior 3/4 arch + rider's-eye deck approach)
# ---------------------------------------------------------------------------


def render_previews(obj: bpy.types.Object) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 32
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"

    world = scene.world or bpy.data.worlds.new("BridgePreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.58, 0.72, 0.90, 1.0)
        bg.inputs[1].default_value = 0.78

    # Soft alpine ground/stream bed plane under the arch
    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    gmat = bpy.data.materials.new("_prev_ground")
    gbsdf = gmat.node_tree.nodes.get("Principled BSDF")
    if gbsdf:
        gbsdf.inputs["Base Color"].default_value = (0.28, 0.36, 0.24, 1.0)
        gbsdf.inputs["Roughness"].default_value = 0.96
    ground.data.materials.append(gmat)

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 3.1
    sun.data.color = (1.0, 0.94, 0.84)
    sun.rotation_euler = (math.radians(52.0), math.radians(10.0), math.radians(-38.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    scene.camera = cam
    cam.data.lens = 36.0
    cam.data.clip_start = 0.05
    cam.data.clip_end = 200.0

    # 1) Exterior 3/4 view (shows arch, radial voussoirs, keystone, piers, deck)
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 760
    target = Vector((0.0, 0.0, 1.85))
    cam.location = Vector((11.5, -10.8, 4.4))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    out_ext = os.path.join(PREVIEW_DIR, "pp_bridge.png")
    scene.render.filepath = out_ext
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"wrote {out_ext}")

    # 2) Rider's-eye deck approach view (verifies inner walls, curbs, flush planks)
    cam.data.lens = 32.0
    target_deck = Vector((0.0, 1.5, DECK_Z + 0.55))
    cam.location = Vector((0.75, -10.2, DECK_Z + 1.55))
    cam.rotation_euler = (target_deck - cam.location).to_track_quat("-Z", "Y").to_euler()
    out_deck = os.path.join(PREVIEW_DIR, "pp_bridge_deck.png")
    scene.render.filepath = out_deck
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"wrote {out_deck}")


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    stone = paint_stone()
    plank = paint_plank()
    obj = build()
    obj.data.materials.append(make_material("Stone", stone, 0.96))
    obj.data.materials.append(make_material("Plank", plank, 0.94))
    path = export_gltf(obj)
    stats = verify_gltf(path)
    stats_path = os.path.join(ROOT, "target", "pp_bridge_stats.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")
    render_previews(obj)
    print("PP_BRIDGE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
