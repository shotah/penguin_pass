# SPDX-License-Identifier: CC0-1.0
"""Stylized alpine wooden split-rail / post-and-rail fence kit for Penguin Pass.

Authors two handcrafted alpine timber pasture assets in Blender 5.3 matching
Penguin Pass's Stylized Graphic Travel-Poster aesthetic (docs/art-direction.md,
docs/alpine-village.md, docs/blender-assets.md):

1. `pp_fence.gltf` — Modular 4.00 m alpine post-and-rail timber fence along
   glTF X (-2.00..+2.00 m exact tileable span, ~1.12 m above ground, buried
   post roots to glTF Y = -0.80 m). Features one rugged chamfered joint post
   centred on X = -2.00 m and a matching middle post (X = 0.00 m), so chained
   sections share a single post per joint and posts stand every 2.00 m. The
   X = +2.00 m end has no post: the next section or a `pp_fence_post` closes
   it, so these sections must not be flipped 180 degrees. Also has two
   sturdy hand-hewn 6-sided horizontal rails (Z ~ 0.44 m & 0.90 m) with subtle
   naturalistic bow/taper and seamless end-to-end chaining at X = +-2.00 m, a
   diagonal alpine timber brace, and faceted wooden through-pegs at every
   post-rail joint.
2. `pp_fence_post.gltf` — Standalone chunky chamfered corner/gateway anchor
   post (~0.20 x 0.20 m shaft, overhanging beveled collar & pyramid cap peaking
   at glTF Y = +1.22 m, buried root down to glTF Y = -0.80 m).

Both assets extend below Blender Z = 0 (glTF Y = 0) so posts never float on
sloped alpine hillsides (`origin_at_base: false`, `lift_m: 0.0`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fence.py"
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
STATS_PATH = os.path.join(ROOT, "target", "pp_fence_stats.json")

# ---------------------------------------------------------------------------
# Geometric & material constants (Blender coords: X along fence, Y depth, Z up)
# ---------------------------------------------------------------------------

FENCE_HALF_LEN = 2.00       # Exact 4.000 m modular span along X (-2.00..+2.00)
FENCE_ROOT_Z = -0.80        # Buried post roots down to glTF Y = -0.80 m
FENCE_TOP_Z = 1.12          # Nominal fence post height above ground
RAIL_LOW_Z = 0.44           # Lower horizontal rail centre height
RAIL_HIGH_Z = 0.90          # Upper horizontal rail centre height

POST_ROOT_Z = -0.80         # Buried corner post root down to glTF Y = -0.80 m
POST_TOP_Z = 1.22           # Standalone corner/gateway post pyramid cap peak

ROUGHNESS_MATTE = 0.94      # Strict travel-poster matte wood roughness
TEX_NAME = "fence_timber.png"
TEX_SIZE = 256


# ---------------------------------------------------------------------------
# Palette & colour helpers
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


def lerp_rgba(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    t: float,
) -> tuple[float, float, float, float]:
    t = clamp01(t)
    return (
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
        1.0,
    )


def mul_rgba(
    c: tuple[float, float, float, float],
    tint: tuple[float, float, float],
) -> tuple[float, float, float, float]:
    return (
        clamp01(c[0] * tint[0]),
        clamp01(c[1] * tint[1]),
        clamp01(c[2] * tint[2]),
        1.0,
    )


# ---------------------------------------------------------------------------
# Deterministic periodic noise & 256x256 seamless weathered alpine larch/cedar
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


def generate_texture() -> str:
    """Generate 256x256 seamless matte weathered alpine larch/cedar grain
    texture (`fence_timber.png`), strictly within sRGB luminance [0.18, 0.88].
    Grain bands run lengthwise along V so posts, rails, and braces map cleanly
    with zero photoreal noise."""
    os.makedirs(TEX_DIR, exist_ok=True)
    # Warm sunlit alpine larch/cedar base (#A88159) — slightly lighter than final
    # weathered fence colour so linear COLOR_0 AO & warm/cool tinting land right
    # in Penguin Pass's #7C5A3C..#B28452 timber band.
    base_larch = hex_srgb(0xA88159)
    weathered_silver = hex_srgb(0x9A8E80)

    def timber_px(u: float, v: float) -> tuple[float, float, float]:
        # 4 soft hand-hewn heartwood zones across U with smooth organic blending
        strips = 4
        strip_f = (u * strips) % strips
        s0 = int(strip_f) % strips
        s1 = (s0 + 1) % strips
        frac = strip_f - math.floor(strip_f)
        # Smoothly blend only in the last 14% of each zone so no harsh hard stripe appears
        blend = clamp01((frac - 0.86) / 0.14)
        blend = blend * blend * (3.0 - 2.0 * blend)

        h_tone = _hash2(s0, 3, 5.1) * (1.0 - blend) + _hash2(s1, 3, 5.1) * blend
        h_warm = _hash2(s0 + 11, 7, 9.4) * (1.0 - blend) + _hash2(s1 + 11, 7, 9.4) * blend
        h_weath = _hash2(s0 + 23, 5, 13.8) * (1.0 - blend) + _hash2(s1 + 23, 5, 13.8) * blend

        # Gentle periodic grain-line warp (low frequency, painterly travel-poster bands)
        warp = (_fbm(u, v, 3, 2, 2, 11.3) - 0.5) * 0.065
        u_w = (u + warp) % 1.0

        # Soft lengthwise cedar/larch grain bands along V
        band_broad = _fbm(u_w, v, 8, 2, 3, 19.7)
        band_med = _fbm(u_w, v, 14, 3, 2, 31.1)
        ring_wave = 0.5 + 0.5 * math.sin((u_w * 6.0 + band_broad * 1.45) * 2.0 * math.pi)
        ring_soft = ring_wave * ring_wave * (3.0 - 2.0 * ring_wave)

        # Subtle lengthwise sun-bleach / alpine weathering variation
        weather_v = _fbm(u, v, 2, 4, 2, 47.2)
        weath_mix = clamp01(0.10 + 0.14 * h_weath + 0.10 * (weather_v - 0.5))

        tone = (
            (0.92 + 0.12 * h_tone)
            * (0.87 + 0.17 * band_broad + 0.07 * (band_med - 0.5))
            * (0.93 + 0.11 * ring_soft)
        )
        warm = (h_warm - 0.5) * 0.038

        r = (base_larch[0] + warm) * tone
        g = (base_larch[1] + warm * 0.45) * tone
        b = (base_larch[2] - warm * 0.28) * tone

        # Blend subtle alpine weathered taupe-silver patina
        wr = weathered_silver[0] * (0.92 + 0.14 * band_broad)
        wg = weathered_silver[1] * (0.92 + 0.14 * band_broad)
        wb = weathered_silver[2] * (0.92 + 0.14 * band_broad)
        r = r * (1.0 - weath_mix) + wr * weath_mix
        g = g * (1.0 - weath_mix) + wg * weath_mix
        b = b * (1.0 - weath_mix) + wb * weath_mix

        return (clamp01(r), clamp01(g), clamp01(b))

    img = bpy.data.images.new(TEX_NAME, TEX_SIZE, TEX_SIZE, alpha=False)
    buf = [0.0] * (TEX_SIZE * TEX_SIZE * 4)
    lum_min = 1.0
    lum_max = 0.0
    lum_sum = 0.0
    for y in range(TEX_SIZE):
        v = y / TEX_SIZE
        for x in range(TEX_SIZE):
            u = x / TEX_SIZE
            r, g, b = timber_px(u, v)
            lum = srgb_lum((r, g, b))
            if lum < lum_min:
                lum_min = lum
            if lum > lum_max:
                lum_max = lum
            lum_sum += lum
            i = (y * TEX_SIZE + x) * 4
            buf[i : i + 4] = (r, g, b, 1.0)
    avg = lum_sum / (TEX_SIZE * TEX_SIZE)
    assert 0.18 <= lum_min and lum_max <= 0.88, (
        f"{TEX_NAME}: sRGB luma [{lum_min:.4f}, {lum_max:.4f}] outside [0.18, 0.88]"
    )
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, TEX_NAME)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} ({TEX_SIZE}x{TEX_SIZE}, luma min={lum_min:.3f} avg={avg:.3f} max={lum_max:.3f})")
    return path


# ---------------------------------------------------------------------------
# Manifold closed-shell BMesh builders (strictly outward-wound, linear COLOR_0)
# ---------------------------------------------------------------------------


def _face_normal_verts(verts: list[bmesh.types.BMVert]) -> Vector:
    a = verts[1].co - verts[0].co
    b = verts[2].co - verts[0].co
    n = a.cross(b)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _add_shell_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: list[bmesh.types.BMVert],
    uvs: list[tuple[float, float]],
    cols: list[tuple[float, float, float, float]],
    expected_normal: Vector,
    material: int = 0,
) -> None:
    """Add one manifold face using existing shared BMVerts; flips winding if
    the computed normal disagrees with expected_normal."""
    vs = list(verts)
    us = list(uvs)
    cs = list(cols)
    exp = expected_normal.normalized() if expected_normal.length > 1e-8 else Vector((0, 0, 1))
    if _face_normal_verts(vs).dot(exp) < 0.0:
        vs.reverse()
        us.reverse()
        cs.reverse()
    face = bm.faces.new(vs)
    face.material_index = material
    face.smooth = False
    for loop, uv_val, c_val in zip(face.loops, us, cs):
        loop[uv_layer].uv = uv_val
        loop[col_layer] = c_val


def _chamfer_ring_coords(
    cx: float,
    cy: float,
    hx: float,
    hy: float,
    chamfer: float,
    z: float,
    skew_x: float = 0.0,
    skew_y: float = 0.0,
) -> list[Vector]:
    """8-vertex CCW chamfered timber cross-section ring at height Z."""
    c = min(chamfer, hx * 0.44, hy * 0.44)
    raw = [
        (-hx + c, -hy),
        (hx - c, -hy),
        (hx, -hy + c),
        (hx, hy - c),
        (hx - c, hy),
        (-hx + c, hy),
        (-hx, hy - c),
        (-hx, -hy + c),
    ]
    return [Vector((cx + dx + skew_x, cy + dy + skew_y, z)) for dx, dy in raw]


def _shade_by_normal(
    n: Vector,
    col_top: tuple[float, float, float, float],
    col_side: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """Blend warm sunlit top highlight, mid side timber, and cool shaded underside."""
    if n.z >= 0.0:
        return lerp_rgba(col_side, col_top, n.z ** 0.75)
    return lerp_rgba(col_side, col_bot, (-n.z) ** 0.80)


def add_chamfered_post(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    rings_spec: list[tuple[float, float, float, float, tuple[float, float, float, float], float, float]],
    apex_z: float,
    col_apex: tuple[float, float, float, float],
    u_offset: float = 0.0,
    uv_v_scale: float = 0.72,
    material: int = 0,
) -> None:
    """Build a watertight manifold 8-sided chamfered timber post with a beveled
    pyramidal apex cap.

    rings_spec entries: (z, hx, hy, chamfer, srgb_col, skew_x, skew_y) ordered
    from root bottom upward to the base of the pyramid cap.
    """
    n_sides = 8
    ring_verts: list[list[bmesh.types.BMVert]] = []
    ring_zs: list[float] = []
    ring_cols: list[tuple[float, float, float, float]] = []

    for z, hx, hy, ch, c_ring, sx, sy in rings_spec:
        coords = _chamfer_ring_coords(cx, cy, hx, hy, ch, z, sx, sy)
        ring_verts.append([bm.verts.new(p) for p in coords])
        ring_zs.append(z)
        ring_cols.append(c_ring)

    # Bottom root cap (fan-triangulated with shared ring_verts[0] for 100% manifoldness)
    r0 = ring_verts[0]
    c_root = ring_cols[0]
    for i in range(1, n_sides - 1):
        tri = [r0[0], r0[i + 1], r0[i]]
        uvs = [(u_offset + 0.12 + 0.18 * (v.co.x - cx), 0.12 + 0.18 * (v.co.y - cy)) for v in tri]
        _add_shell_face(
            bm, uv_layer, col_layer, tri, uvs, [c_root] * 3, Vector((0, 0, -1)), material
        )

    # Side wall lofts between consecutive rings
    for k in range(len(ring_verts) - 1):
        ra, rb = ring_verts[k], ring_verts[k + 1]
        za, zb = ring_zs[k], ring_zs[k + 1]
        ca, cb = ring_cols[k], ring_cols[k + 1]
        z_mid = 0.5 * (za + zb)
        va = (za - FENCE_ROOT_Z) * uv_v_scale
        vb = (zb - FENCE_ROOT_Z) * uv_v_scale
        for i in range(n_sides):
            j = (i + 1) % n_sides
            quad = [ra[i], ra[j], rb[j], rb[i]]
            mid = (ra[i].co + ra[j].co + rb[j].co + rb[i].co) * 0.25
            radial = Vector((mid.x - cx, mid.y - cy, 0.0))
            n_cand = _face_normal_verts(quad)
            # Determine true outward normal (handles overhang flare & inward bevels cleanly)
            if abs(zb - za) < 1e-4:
                r_a = math.hypot(ra[i].co.x - cx, ra[i].co.y - cy)
                r_b = math.hypot(rb[i].co.x - cx, rb[i].co.y - cy)
                exp = Vector((0.0, 0.0, -1.0 if r_b > r_a else 1.0))
            else:
                exp = n_cand if n_cand.dot(radial) >= 0.0 else -n_cand

            # Subtle directional timber warmth on sun-facing / bevelled faces
            face_tint = (1.0, 1.0, 1.0)
            if exp.z < -0.35:
                # Underside of cap collar catches cool alpine shadow
                face_tint = (0.76, 0.78, 0.84)
            elif exp.z > 0.35:
                # Upward bevel catches warm alpine sun
                face_tint = (1.06, 1.04, 0.99)
            elif abs(exp.x) > 0.45 and abs(exp.y) > 0.45:
                # 45-degree chamfer facets catch crisp highlight/midtone contrast
                face_tint = (1.03, 1.01, 0.98) if exp.y < 0.0 else (0.95, 0.96, 0.98)

            ca_f = mul_rgba(ca, face_tint)
            cb_f = mul_rgba(cb, face_tint)
            u0 = u_offset + i / n_sides
            u1 = u_offset + (i + 1) / n_sides
            uvs = [(u0, va), (u1, va), (u1, vb), (u0, vb)]
            _add_shell_face(
                bm, uv_layer, col_layer, quad, uvs, [ca_f, ca_f, cb_f, cb_f], exp, material
            )

    # Pyramidal beveled top cap (8 triangles meeting at a single shared apex BMVert)
    r_top = ring_verts[-1]
    z_top = ring_zs[-1]
    c_top_base = lerp_rgba(ring_cols[-1], col_apex, 0.45)
    top_cx = sum(v.co.x for v in r_top) / n_sides
    top_cy = sum(v.co.y for v in r_top) / n_sides
    v_apex = bm.verts.new(Vector((top_cx, top_cy, apex_z)))
    vt_a = (z_top - FENCE_ROOT_Z) * uv_v_scale
    vt_b = (apex_z - FENCE_ROOT_Z) * uv_v_scale

    for i in range(n_sides):
        j = (i + 1) % n_sides
        tri = [r_top[i], r_top[j], v_apex]
        mid = (r_top[i].co + r_top[j].co + v_apex.co) / 3.0
        out_hint = Vector((mid.x - top_cx, mid.y - top_cy, 0.65)).normalized()
        u0 = u_offset + i / n_sides
        u1 = u_offset + (i + 1) / n_sides
        uvs = [(u0, vt_a), (u1, vt_a), (0.5 * (u0 + u1), vt_b)]
        _add_shell_face(
            bm, uv_layer, col_layer, tri, uvs, [c_top_base, c_top_base, col_apex], out_hint, material
        )


def _hex_beam_ring(
    center: Vector,
    right: Vector,
    up: Vector,
    hy: float,
    hz: float,
    bevel_frac: float = 0.26,
) -> list[Vector]:
    """6-sided hand-hewn split-rail cross-section (CCW when looking down -tangent).
    Flat sunlit top, chamfered upper shoulders, sturdy flat sides, flat cool underside."""
    by = hy * (1.0 - bevel_frac)
    bz = hz * (1.0 - bevel_frac * 1.15)
    # Ordered CCW in (right, up) plane
    pts_2d = [
        (-by, -hz),     # 0: bottom-left
        (by, -hz),      # 1: bottom-right
        (hy, -bz * 0.25),  # 2: lower-right shoulder
        (hy, bz),       # 3: upper-right shoulder
        (by, hz),       # 4: top-right bevel
        (-by, hz),      # 5: top-left bevel
    ]
    # Use symmetric 6-sided hand-hewn rail profile (wide flat top & bottom, crisp side ridge):
    # Wait: symmetric 6-gon guarantees symmetric left/right silhouette from both sides of the fence!
    pts_2d = [
        (-by, -hz),     # 0: bottom-left
        (by, -hz),      # 1: bottom-right
        (hy, 0.0),      # 2: right mid-ridge
        (by, hz),       # 3: top-right
        (-by, hz),      # 4: top-left
        (-hy, 0.0),     # 5: left mid-ridge
    ]
    return [center + right * ly + up * lz for ly, lz in pts_2d]


def add_hewn_beam(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    stations: list[tuple[Vector, float, float, float]],
    col_top: tuple[float, float, float, float],
    col_side: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
    u_offset: float = 0.0,
    uv_v_scale: float = 0.42,
    material: int = 0,
    square_ends: bool = False,
) -> None:
    """Build a watertight manifold 6-sided hand-hewn timber beam (rail or brace)
    along a sequence of stations: (center_pos, half_width_y, half_height_z, ao_mult).

    When square_ends=True, start and end rings lie strictly in the YZ plane so
    horizontal rails meet flush at X = +-2.000 m with zero wedge gap.
    Grain runs lengthwise along V. Every face receives crisp travel-poster
    directional shading (warm sunlit top, cedar sides, cool slate-brown underside).
    """
    n_st = len(stations)
    assert n_st >= 2
    n_sides = 6

    # Compute local right/up frames along the beam path (kept aligned with world Y for rails/braces)
    ring_verts: list[list[bmesh.types.BMVert]] = []
    arc_v: list[float] = [0.0]
    for k in range(1, n_st):
        arc_v.append(arc_v[-1] + (stations[k][0] - stations[k - 1][0]).length * uv_v_scale)

    tangents: list[Vector] = []
    for k in range(n_st):
        if square_ends and (k == 0 or k == n_st - 1):
            t = Vector((1.0, 0.0, 0.0))
        elif k == 0:
            t = stations[1][0] - stations[0][0]
        elif k == n_st - 1:
            t = stations[-1][0] - stations[-2][0]
        else:
            t = stations[k + 1][0] - stations[k - 1][0]
        t = t.normalized() if t.length > 1e-8 else Vector((1.0, 0.0, 0.0))
        tangents.append(t)

        right = Vector((0.0, 1.0, 0.0))
        up = t.cross(right)
        if up.length < 1e-6:
            right = Vector((1.0, 0.0, 0.0))
            up = t.cross(right)
        up.normalize()
        # Keep up pointing toward +Z
        if up.z < 0.0:
            up = -up
            right = -right

        pos, hy, hz, _ = stations[k]
        coords = _hex_beam_ring(pos, right, up, hy, hz)
        ring_verts.append([bm.verts.new(p) for p in coords])

    # Side faces between consecutive stations
    for k in range(n_st - 1):
        ra, rb = ring_verts[k], ring_verts[k + 1]
        pa, pb = stations[k][0], stations[k + 1][0]
        ao_a, ao_b = stations[k][3], stations[k + 1][3]
        va, vb = arc_v[k], arc_v[k + 1]
        seg_mid = 0.5 * (pa + pb)
        for i in range(n_sides):
            j = (i + 1) % n_sides
            quad = [ra[i], ra[j], rb[j], rb[i]]
            f_mid = (ra[i].co + ra[j].co + rb[j].co + rb[i].co) * 0.25
            out_n = (f_mid - seg_mid).normalized()
            base_c = _shade_by_normal(out_n, col_top, col_side, col_bot)
            ca = mul_rgba(base_c, (ao_a, ao_a, ao_a))
            cb = mul_rgba(base_c, (ao_b, ao_b, ao_b))
            u0 = u_offset + i / n_sides
            u1 = u_offset + (i + 1) / n_sides
            uvs = [(u0, va), (u1, va), (u1, vb), (u0, vb)]
            _add_shell_face(
                bm, uv_layer, col_layer, quad, uvs, [ca, ca, cb, cb], out_n, material
            )

    # Start end cap (outward normal = -tangents[0])
    r0 = ring_verts[0]
    c_end0 = mul_rgba(col_side, (0.86, 0.85, 0.86))
    for i in range(1, n_sides - 1):
        tri = [r0[0], r0[i + 1], r0[i]]
        uvs = [(u_offset + 0.1 + 0.15 * idx, 0.15) for idx in range(3)]
        _add_shell_face(
            bm, uv_layer, col_layer, tri, uvs, [c_end0] * 3, -tangents[0], material
        )

    # End cap (outward normal = +tangents[-1])
    rn = ring_verts[-1]
    c_end1 = mul_rgba(col_side, (0.86, 0.85, 0.86))
    for i in range(1, n_sides - 1):
        tri = [rn[0], rn[i], rn[i + 1]]
        uvs = [(u_offset + 0.1 + 0.15 * idx, 0.85) for idx in range(3)]
        _add_shell_face(
            bm, uv_layer, col_layer, tri, uvs, [c_end1] * 3, tangents[-1], material
        )


def add_wooden_peg(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cz: float,
    half_len_y: float,
    radius: float,
    col_top: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
    u_offset: float = 0.0,
    material: int = 0,
) -> None:
    """Watertight 4-sided diamond-rotated hand-whittled oak through-peg pinned
    cleanly through a post-rail joint along Y (12 triangles)."""
    # Diamond cross-section in X-Z plane (rotated 45 deg so top bevels catch sun)
    offsets = [
        (0.0, -radius),
        (radius, 0.0),
        (0.0, radius),
        (-radius, 0.0),
    ]
    r_front = [bm.verts.new(Vector((cx + dx, -half_len_y, cz + dz))) for dx, dz in offsets]
    r_back = [bm.verts.new(Vector((cx + dx, half_len_y, cz + dz))) for dx, dz in offsets]

    # 4 side faces along Y
    for i in range(4):
        j = (i + 1) % 4
        quad = [r_front[i], r_front[j], r_back[j], r_back[i]]
        mid = (r_front[i].co + r_front[j].co + r_back[j].co + r_back[i].co) * 0.25
        out_n = Vector((mid.x - cx, 0.0, mid.z - cz)).normalized()
        c_face = col_top if out_n.z > 0.0 else col_bot
        u0 = u_offset + i * 0.25
        u1 = u_offset + (i + 1) * 0.25
        uvs = [(u0, 0.15), (u1, 0.15), (u1, 0.45), (u0, 0.45)]
        _add_shell_face(bm, uv_layer, col_layer, quad, uvs, [c_face] * 4, out_n, material)

    # Front (-Y) and back (+Y) peg end faces
    c_end = lerp_rgba(col_bot, col_top, 0.55)
    _add_shell_face(
        bm, uv_layer, col_layer,
        [r_front[0], r_front[1], r_front[2], r_front[3]],
        [(u_offset + 0.1, 0.1), (u_offset + 0.2, 0.1), (u_offset + 0.2, 0.2), (u_offset + 0.1, 0.2)],
        [c_end] * 4, Vector((0, -1, 0)), material,
    )
    _add_shell_face(
        bm, uv_layer, col_layer,
        [r_back[0], r_back[3], r_back[2], r_back[1]],
        [(u_offset + 0.1, 0.1), (u_offset + 0.2, 0.1), (u_offset + 0.2, 0.2), (u_offset + 0.1, 0.2)],
        [c_end] * 4, Vector((0, 1, 0)), material,
    )


def verify_bmesh_manifold(bm: bmesh.types.BMesh, asset_id: str) -> None:
    """Assert every edge in the BMesh belongs to exactly 2 faces (100% closed
    watertight manifold shells) and total signed volume is strictly positive."""
    bad_edges = [e for e in bm.edges if (not e.is_manifold) or len(e.link_faces) != 2]
    assert not bad_edges, f"{asset_id}: {len(bad_edges)} non-manifold/open edges detected"
    vol = bm.calc_volume(signed=True)
    assert vol > 0.0, f"{asset_id}: non-positive signed volume ({vol:.5f})"


# ---------------------------------------------------------------------------
# 1) pp_fence — Modular 4.00 m Alpine Post-and-Rail Timber Fence
# ---------------------------------------------------------------------------


def build_fence(mat_timber: bpy.types.Material) -> bpy.types.Object:
    """Modular 4.00 m alpine post-and-rail pasture fence along glTF X
    (-2.00..+2.00 m, ~1.12 m above ground, buried post roots to -0.80 m)."""
    mesh = bpy.data.meshes.new("pp_fence")
    obj = bpy.data.objects.new("pp_fence", mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat_timber)

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Tonal separation via linear COLOR_0 (all sRGB values >= 0.55 -> rich matte depth)
    # Posts: slightly deeper weathered umber/taupe with smooth ground-contact AO
    c_post_root = (0.56, 0.55, 0.57, 1.0)     # Buried root at Z = -0.80 (cool earth shadow)
    c_post_gnd = (0.65, 0.62, 0.61, 1.0)      # Ground-contact AO collar at Z = 0.00
    c_post_low = (0.79, 0.75, 0.72, 1.0)      # Weathered lower post shaft at Z = 0.24
    c_post_top = (0.85, 0.81, 0.77, 1.0)      # Upper post shaft under cap at Z = 1.04
    c_post_apex = (0.99, 0.96, 0.90, 1.0)     # Crisp sunlit bevel highlight on post cap

    # Rails: warm honey-sunlit cedar/larch top faces, cool slate-brown shaded undersides
    c_rail_top = (1.00, 0.96, 0.87, 1.0)      # Warm honey sunlit top plane
    c_rail_side = (0.93, 0.87, 0.77, 1.0)     # Warm alpine larch/cedar side faces
    c_rail_bot = (0.63, 0.65, 0.71, 1.0)      # Cool slate-brown shaded underside

    # Diagonal brace: slightly warmer golden-umber accent
    c_brace_top = (0.97, 0.92, 0.82, 1.0)
    c_brace_side = (0.87, 0.81, 0.72, 1.0)
    c_brace_bot = (0.61, 0.63, 0.69, 1.0)

    # Hand-whittled pegs
    c_peg_top = (0.96, 0.91, 0.81, 1.0)
    c_peg_bot = (0.66, 0.65, 0.68, 1.0)

    # 1) Two rugged chamfered timber fence posts (~0.15 m thick):
    #    - Joint post centred on X = -2.00 m, shared with the previous section
    #    - Middle post at X = 0.00 m
    #    All buried solidly to Z = -0.80 m with subtle hand-hewn taper & facet lean.
    post_specs = [
        # (cx, hx_gnd, hy_gnd, hx_top, hy_top, sh_z, apex_z, skew_top_x, skew_top_y, u_off)
        (-FENCE_HALF_LEN, 0.076, 0.076, 0.068, 0.068, 1.045, FENCE_TOP_Z, 0.004, -0.005, 0.00),
        (0.00, 0.076, 0.076, 0.069, 0.068, 1.042, 1.114, -0.003, 0.004, 0.27),
    ]
    for cx, hxg, hyg, hxt, hyt, sh_z, apex_z, skx, sky, u_off in post_specs:
        ch_g = min(hxg, hyg) * 0.25
        ch_t = min(hxt, hyt) * 0.25
        rings = [
            (FENCE_ROOT_Z, hxg * 1.05, hyg * 1.05, ch_g, c_post_root, 0.0, 0.0),
            (0.00, hxg, hyg, ch_g, c_post_gnd, 0.0, 0.0),
            (0.24, hxg * 0.97, hyg * 0.97, ch_g, c_post_low, skx * 0.25, sky * 0.25),
            (sh_z, hxt, hyt, ch_t, c_post_top, skx, sky),
        ]
        add_chamfered_post(
            bm, uv, col, cx, 0.0, rings, apex_z, c_post_apex, u_offset=u_off
        )

    # 2) Two sturdy hand-hewn 6-sided horizontal rails spanning EXACT X = -2.000..+2.000 m
    #    Both ends at X = -2.000 and +2.000 share IDENTICAL cross-section center & size so
    #    adjacent chained sections kiss edge-to-edge seamlessly, while interior stations
    #    introduce subtle hand-split bow & thickness taper.
    #    Subtle contact-AO dip (0.93) right at the post intersections (-2.0/+2.0/0.0).
    rail_low_stations = [
        (Vector((-FENCE_HALF_LEN, 0.000, RAIL_LOW_Z)), 0.044, 0.060, 0.94),
        (Vector((-1.00, 0.006, RAIL_LOW_Z - 0.007)), 0.046, 0.063, 1.00),
        (Vector((0.00, -0.003, RAIL_LOW_Z + 0.004)), 0.043, 0.059, 0.94),
        (Vector((1.00, 0.005, RAIL_LOW_Z - 0.005)), 0.045, 0.062, 1.00),
        (Vector((FENCE_HALF_LEN, 0.000, RAIL_LOW_Z)), 0.044, 0.060, 0.94),
    ]
    add_hewn_beam(
        bm, uv, col, rail_low_stations,
        c_rail_top, c_rail_side, c_rail_bot, u_offset=0.12, square_ends=True,
    )

    rail_high_stations = [
        (Vector((-FENCE_HALF_LEN, 0.000, RAIL_HIGH_Z)), 0.045, 0.062, 0.94),
        (Vector((-1.00, -0.005, RAIL_HIGH_Z + 0.008)), 0.047, 0.064, 1.00),
        (Vector((0.00, 0.004, RAIL_HIGH_Z - 0.003)), 0.044, 0.060, 0.94),
        (Vector((1.00, -0.004, RAIL_HIGH_Z + 0.007)), 0.046, 0.063, 1.00),
        (Vector((FENCE_HALF_LEN, 0.000, RAIL_HIGH_Z)), 0.045, 0.062, 0.94),
    ]
    add_hewn_beam(
        bm, uv, col, rail_high_stations,
        c_rail_top, c_rail_side, c_rail_bot, u_offset=0.62, square_ends=True,
    )

    # 3) Authentic alpine diagonal timber brace triangulating the left bay between
    #    the lower rail at the left post and the upper rail at the middle post.
    #    Thinner in Y (hy = 0.032 < rail 0.044 < post 0.076) so ends seat inside
    #    with zero coplanar z-fighting and stay cleanly above ground on slopes.
    brace_stations = [
        (Vector((-1.96, 0.0, RAIL_LOW_Z + 0.01)), 0.032, 0.044, 0.91),
        (Vector((-0.99, 0.0, 0.5 * (RAIL_LOW_Z + RAIL_HIGH_Z) + 0.006)), 0.033, 0.046, 1.00),
        (Vector((-0.03, 0.0, RAIL_HIGH_Z - 0.01)), 0.032, 0.044, 0.91),
    ]
    add_hewn_beam(
        bm, uv, col, brace_stations,
        c_brace_top, c_brace_side, c_brace_bot, u_offset=0.38,
    )

    # 4) Four chunky hand-whittled oak through-pegs pinned through every post-rail
    #    mortise joint (protruding ~2.4 cm proud on both -Y and +Y faces).
    peg_joints = [
        (-FENCE_HALF_LEN, RAIL_LOW_Z, 0.098, 0.022, 0.05),
        (-FENCE_HALF_LEN, RAIL_HIGH_Z, 0.096, 0.022, 0.25),
        (0.00, RAIL_LOW_Z, 0.098, 0.022, 0.45),
        (0.00, RAIL_HIGH_Z, 0.096, 0.022, 0.65),
    ]
    for px, pz, hly, rad, u_off in peg_joints:
        add_wooden_peg(
            bm, uv, col, px, pz, hly, rad, c_peg_top, c_peg_bot, u_offset=u_off
        )

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    verify_bmesh_manifold(bm, "pp_fence")

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


def _build_unbraced_fence(
    mat_timber: bpy.types.Material,
    asset_id: str,
    rustic: bool,
) -> bpy.types.Object:
    """Drop-in 4.00 m unbraced post-and-rail pasture fence variant along glTF X (-2.00..+2.00 m)."""
    mesh = bpy.data.meshes.new(asset_id)
    obj = bpy.data.objects.new(asset_id, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat_timber)

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    c_post_root = (0.56, 0.55, 0.57, 1.0)
    c_post_gnd = (0.64, 0.66, 0.60, 1.0) if rustic else (0.65, 0.62, 0.61, 1.0)
    c_post_low = (0.76, 0.78, 0.70, 1.0) if rustic else (0.79, 0.75, 0.72, 1.0)
    c_post_top = (0.83, 0.80, 0.75, 1.0) if rustic else (0.85, 0.81, 0.77, 1.0)
    c_post_apex = (0.98, 0.95, 0.89, 1.0)

    c_rail_top = (0.98, 0.95, 0.86, 1.0) if rustic else (1.00, 0.96, 0.87, 1.0)
    c_rail_side = (0.90, 0.85, 0.75, 1.0) if rustic else (0.93, 0.87, 0.77, 1.0)
    c_rail_bot = (0.63, 0.65, 0.71, 1.0)

    c_peg_top = (0.96, 0.91, 0.81, 1.0)
    c_peg_bot = (0.66, 0.65, 0.68, 1.0)

    post_specs = (
        [
            (-FENCE_HALF_LEN, 0.076, 0.076, 0.068, 0.068, 1.046, FENCE_TOP_Z, 0.012, -0.014, 0.08),
            ( 0.00, 0.076, 0.076, 0.068, 0.068, 1.032, FENCE_TOP_Z - 0.014, -0.016,  0.018, 0.36),
        ]
        if rustic
        else [
            (-FENCE_HALF_LEN, 0.076, 0.076, 0.068, 0.068, 1.045, FENCE_TOP_Z, 0.003, -0.004, 0.04),
            ( 0.00, 0.076, 0.076, 0.069, 0.068, 1.040, FENCE_TOP_Z - 0.006,-0.002,  0.003, 0.31),
        ]
    )
    for cx, hxg, hyg, hxt, hyt, sh_z, apex_z, skx, sky, u_off in post_specs:
        ch_g = min(hxg, hyg) * 0.25
        ch_t = min(hxt, hyt) * 0.25
        rings = [
            (FENCE_ROOT_Z, hxg * 1.05, hyg * 1.05, ch_g, c_post_root, 0.0, 0.0),
            (0.00, hxg, hyg, ch_g, c_post_gnd, 0.0, 0.0),
            (0.24, hxg * 0.97, hyg * 0.97, ch_g, c_post_low, skx * 0.25, sky * 0.25),
            (sh_z, hxt, hyt, ch_t, c_post_top, skx, sky),
        ]
        add_chamfered_post(bm, uv, col, cx, 0.0, rings, apex_z, c_post_apex, u_offset=u_off)

    if rustic:
        rail_low_stations = [
            (Vector((-FENCE_HALF_LEN, 0.000, RAIL_LOW_Z)), 0.044, 0.060, 0.94),
            (Vector((-1.00, -0.014, RAIL_LOW_Z - 0.016)), 0.046, 0.063, 1.00),
            (Vector((-0.006, 0.008, RAIL_LOW_Z - 0.006)), 0.043, 0.059, 0.94),
            (Vector((1.00,  0.012, RAIL_LOW_Z - 0.014)), 0.045, 0.062, 1.00),
            (Vector((FENCE_HALF_LEN, 0.000, RAIL_LOW_Z)), 0.044, 0.060, 0.94),
        ]
        rail_high_stations = [
            (Vector((-FENCE_HALF_LEN, 0.000, RAIL_HIGH_Z)), 0.045, 0.062, 0.94),
            (Vector((-1.00,  0.014, RAIL_HIGH_Z - 0.015)), 0.047, 0.064, 1.00),
            (Vector((-0.014, 0.015, RAIL_HIGH_Z - 0.010)), 0.044, 0.060, 0.94),
            (Vector((1.00, -0.012, RAIL_HIGH_Z - 0.018)), 0.046, 0.063, 1.00),
            (Vector((FENCE_HALF_LEN, 0.000, RAIL_HIGH_Z)), 0.045, 0.062, 0.94),
        ]
    else:
        rail_low_stations = [
            (Vector((-FENCE_HALF_LEN, 0.000, RAIL_LOW_Z)), 0.044, 0.060, 0.94),
            (Vector((-1.00, -0.004, RAIL_LOW_Z + 0.005)), 0.046, 0.062, 1.00),
            (Vector((0.00,  0.002, RAIL_LOW_Z - 0.003)), 0.043, 0.059, 0.94),
            (Vector((1.00, -0.004, RAIL_LOW_Z + 0.004)), 0.045, 0.062, 1.00),
            (Vector((FENCE_HALF_LEN, 0.000, RAIL_LOW_Z)), 0.044, 0.060, 0.94),
        ]
        rail_high_stations = [
            (Vector((-FENCE_HALF_LEN, 0.000, RAIL_HIGH_Z)), 0.045, 0.062, 0.94),
            (Vector((-1.00,  0.004, RAIL_HIGH_Z - 0.006)), 0.047, 0.064, 1.00),
            (Vector((0.00, -0.003, RAIL_HIGH_Z + 0.003)), 0.044, 0.060, 0.94),
            (Vector((1.00,  0.004, RAIL_HIGH_Z - 0.005)), 0.046, 0.063, 1.00),
            (Vector((FENCE_HALF_LEN, 0.000, RAIL_HIGH_Z)), 0.045, 0.062, 0.94),
        ]

    add_hewn_beam(bm, uv, col, rail_low_stations, c_rail_top, c_rail_side, c_rail_bot, u_offset=0.18 if rustic else 0.24, square_ends=True)
    add_hewn_beam(bm, uv, col, rail_high_stations, c_rail_top, c_rail_side, c_rail_bot, u_offset=0.68 if rustic else 0.74, square_ends=True)

    peg_joints = [
        (-FENCE_HALF_LEN, RAIL_LOW_Z, 0.098, 0.022, 0.08),
        (-FENCE_HALF_LEN, RAIL_HIGH_Z, 0.096, 0.022, 0.28),
        ( 0.00, RAIL_LOW_Z, 0.098, 0.022, 0.48),
        ( 0.00, RAIL_HIGH_Z, 0.096, 0.022, 0.68),
    ]
    for px, pz, hly, rad, u_off in peg_joints:
        add_wooden_peg(bm, uv, col, px, pz, hly, rad, c_peg_top, c_peg_bot, u_offset=u_off)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    verify_bmesh_manifold(bm, asset_id)

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


def build_fence_plain(mat_timber: bpy.types.Material) -> bpy.types.Object:
    return _build_unbraced_fence(mat_timber, "pp_fence_plain", rustic=False)


def build_fence_rustic(mat_timber: bpy.types.Material) -> bpy.types.Object:
    return _build_unbraced_fence(mat_timber, "pp_fence_rustic", rustic=True)


# ---------------------------------------------------------------------------
# 2) pp_fence_post — Standalone Chunky Corner / Gateway Anchor Post
# ---------------------------------------------------------------------------


def build_fence_post(mat_timber: bpy.types.Material) -> bpy.types.Object:
    """Standalone chunky alpine pasture corner / gateway anchor post:
    ~0.20 x 0.20 m chamfered shaft, slight proud beveled weather collar and
    pyramid cap peaking at Z = +1.22 m, buried root down to Z = -0.80 m."""
    mesh = bpy.data.meshes.new("pp_fence_post")
    obj = bpy.data.objects.new("pp_fence_post", mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat_timber)

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    c_root = (0.55, 0.54, 0.56, 1.0)
    c_gnd = (0.65, 0.62, 0.61, 1.0)
    c_low = (0.81, 0.77, 0.73, 1.0)
    c_neck = (0.85, 0.81, 0.77, 1.0)
    c_collar = (0.93, 0.89, 0.83, 1.0)
    c_apex = (1.00, 0.97, 0.91, 1.0)

    rings = [
        (POST_ROOT_Z, 0.106, 0.106, 0.024, c_root, 0.0, 0.0),
        (0.00, 0.100, 0.100, 0.023, c_gnd, 0.0, 0.0),
        (0.24, 0.098, 0.098, 0.023, c_low, 0.0, 0.0),
        (1.06, 0.092, 0.092, 0.022, c_neck, 0.0, 0.0),
        (1.11, 0.103, 0.103, 0.024, c_collar, 0.0, 0.0),
    ]
    add_chamfered_post(
        bm, uv, col, 0.0, 0.0, rings, POST_TOP_Z, c_apex, u_offset=0.18
    )

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    verify_bmesh_manifold(bm, "pp_fence_post")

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


def make_timber_material(image_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name="Timber")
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
    bsdf.inputs["Roughness"].default_value = ROUGHNESS_MATTE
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

    # Point external texture URI strictly to ../textures/fence_timber.png & prune stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        img["uri"] = f"../textures/{TEX_NAME}"
        img["name"] = TEX_NAME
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
        pbr["roughnessFactor"] = ROUGHNESS_MATTE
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
    """Verify exported glTF Y-up bounds, triangle budgets, outward normals,
    matte PBR contract, zero node transforms, and linear COLOR_0 (no COLOR_1)."""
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
        assert abs(pbr["roughnessFactor"] - ROUGHNESS_MATTE) < 1e-4, (
            f"{asset_id}: roughness {pbr['roughnessFactor']} != {ROUGHNESS_MATTE}"
        )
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
    assert 0.15 < c0_min < 0.70 and c0_max > 0.75, (
        f"{asset_id}: suspicious linear COLOR_0 range [{c0_min:.4f}, {c0_max:.4f}]"
    )

    def check_dir(label: str, pred, axis: int, sign: float, thresh: float = 0.55) -> None:
        hits = 0
        wrong = 0
        for _, cen, fn in tris_data:
            if not pred(cen):
                continue
            if abs(fn[axis]) < thresh:
                continue
            if fn[axis] * sign > thresh:
                hits += 1
            else:
                wrong += 1
        assert hits > 0 and wrong == 0, (
            f"{asset_id} normal check '{label}' FAILED (hits={hits}, wrong={wrong})"
        )

    # Model-specific bounds, budgets & outward-normal checks in glTF Y-up space
    # Blender (x, y, z) -> glTF (x, z, -y)
    if asset_id in ("pp_fence", "pp_fence_plain", "pp_fence_rustic"):
        # The joint post straddles X = -2.00; bare rails stop exactly at X = +2.00.
        assert abs(mins[0] - (-FENCE_HALF_LEN - 0.08)) < 0.005 and abs(maxs[0] - FENCE_HALF_LEN) < 0.003, (
            f"{asset_id} X bounds [{mins[0]:.4f}, {maxs[0]:.4f}] != [-2.08, +2.00]"
        )
        assert abs(mins[1] - FENCE_ROOT_Z) < 0.005, f"{asset_id} root min Y={mins[1]}"
        assert abs(maxs[1] - FENCE_TOP_Z) < 0.015, f"{asset_id} top max Y={maxs[1]}"
        assert 220 <= total_tris <= 420, f"{asset_id} tris={total_tris} outside 220..420"

        check_dir("rail_high_top", lambda c: abs(c[0]) < 1.8 and 0.90 < c[1] < 1.00, axis=1, sign=1.0)
        check_dir("rail_high_bot", lambda c: abs(c[0]) < 1.8 and 0.80 < c[1] < 0.86 and abs(c[2]) < 0.05, axis=1, sign=-1.0)
        check_dir("rail_low_top", lambda c: 0.2 < c[0] < 1.7 and 0.45 < c[1] < 0.53, axis=1, sign=1.0)
        check_dir("rail_left_end", lambda c: abs(c[0] + FENCE_HALF_LEN) < 0.005 and abs(c[2]) < 0.05 and 0.3 < c[1] < 1.0, axis=0, sign=-1.0)
        check_dir("rail_right_end", lambda c: c[0] > 1.99, axis=0, sign=1.0)
        check_dir("post_root_bot", lambda c: c[1] < FENCE_ROOT_Z + 0.01, axis=1, sign=-1.0)
        check_dir("post_caps_up", lambda c: c[1] > 1.04, axis=1, sign=1.0, thresh=0.35)

    elif asset_id == "pp_fence_post":
        assert abs(mins[1] - POST_ROOT_Z) < 0.005, f"pp_fence_post root min Y={mins[1]}"
        assert abs(maxs[1] - POST_TOP_Z) < 0.005, f"pp_fence_post top max Y={maxs[1]}"
        assert 40 <= total_tris <= 90, f"pp_fence_post tris={total_tris} outside 40..90"

        check_dir("post_front", lambda c: 0.1 < c[1] < 1.0 and c[2] > 0.08, axis=2, sign=1.0)
        check_dir("post_back", lambda c: 0.1 < c[1] < 1.0 and c[2] < -0.08, axis=2, sign=-1.0)
        check_dir("post_left", lambda c: 0.1 < c[1] < 1.0 and c[0] < -0.08, axis=0, sign=-1.0)
        check_dir("post_right", lambda c: 0.1 < c[1] < 1.0 and c[0] > 0.08, axis=0, sign=1.0)
        check_dir("post_cap_up", lambda c: c[1] > 1.12, axis=1, sign=1.0, thresh=0.45)
        check_dir("post_root_bot", lambda c: c[1] < POST_ROOT_Z + 0.01, axis=1, sign=-1.0)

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
# Studio preview render (1280x640, matching pp_village_props.png)
# ---------------------------------------------------------------------------


def _make_simple_mat(
    name: str,
    rgba_val: tuple[float, float, float, float],
    alpha: float = 1.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba_val
    bsdf.inputs["Roughness"].default_value = 0.94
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


def _place_copy(
    src: bpy.types.Object,
    name: str,
    loc: tuple[float, float, float],
    rot_euler: tuple[float, float, float],
) -> bpy.types.Object:
    dup = src.copy()
    dup.name = name
    dup.location = loc
    dup.rotation_euler = rot_euler
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)
    return dup


def render_preview(fence: bpy.types.Object, post: bpy.types.Object) -> str:
    """Render 1280x640 studio preview matching pp_village_props.png:
    - Left: 3 chained pp_fence sections (12.0 m seamless run) + pp_fence_post
      corner anchor on a translucent Z = 0 meadow plane with a 1.8 m orange
      scale post, clearly revealing seamless chaining & -0.80 m buried roots.
    - Right: 2 chained pp_fence sections planted on a 22-degree sloped hillside
      meadow proving zero floating post bases."""
    out_path = os.path.join(PREVIEW_DIR, "pp_fence.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    created: list[bpy.types.Object] = []
    mat_ground = _make_simple_mat("GroundDatum", (0.28, 0.44, 0.22, 1.0), alpha=0.40)
    mat_datum = _make_simple_mat("DatumLine", (0.95, 0.97, 1.00, 1.0), alpha=0.95)
    mat_scale = _make_simple_mat("ScalePostOrange", (0.92, 0.36, 0.10, 1.0), alpha=1.0)
    mat_scale_band = _make_simple_mat("ScaleBandWhite", (0.95, 0.96, 0.98, 1.0), alpha=1.0)

    # --- LEFT GROUP: 3 chained pp_fence sections + pp_fence_post corner + 1.8 m orange scale post ---
    left_origin = Vector((-5.50, 0.40, 0.0))
    left_yaw = math.radians(22.0)
    ux_l = Vector((math.cos(left_yaw), math.sin(left_yaw), 0.0))
    uy_l = Vector((-math.sin(left_yaw), math.cos(left_yaw), 0.0))

    for i, offset in enumerate((-4.0, 0.0, 4.0)):
        pos = left_origin + ux_l * offset
        created.append(_place_copy(fence, f"fence_chain_{i}", tuple(pos), (0.0, 0.0, left_yaw)))

    # Corner / gateway anchor post cleanly terminating the right end of the 3-section run
    corner_pos = left_origin + ux_l * 6.0
    created.append(_place_copy(post, "fence_corner_post", tuple(corner_pos), (0.0, 0.0, left_yaw)))

    # 1.80 m orange cyclist-height scale post standing on Z = 0 beside the corner post
    scale_pos = corner_pos + ux_l * 0.72 - uy_l * 0.16
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(scale_pos.x, scale_pos.y, 0.90))
    spost = bpy.context.active_object
    spost.name = "scale_post_1_8m"
    spost.scale = (0.09, 0.09, 1.80)
    spost.rotation_euler = (0.0, 0.0, left_yaw)
    spost.data.materials.append(mat_scale)
    created.append(spost)

    # Crisp 1.00 m white tick band on the 1.8 m scale post for quick visual calibration
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(scale_pos.x, scale_pos.y, 1.00))
    sband = bpy.context.active_object
    sband.name = "scale_band_1m"
    sband.scale = (0.105, 0.105, 0.045)
    sband.rotation_euler = (0.0, 0.0, left_yaw)
    sband.data.materials.append(mat_scale_band)
    created.append(sband)

    # Translucent alpine meadow Z = 0 datum plane under the left run
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(left_origin.x + 0.55, left_origin.y + 0.22, 0.0))
    g_left = bpy.context.active_object
    g_left.scale = (14.4, 3.4, 1.0)
    g_left.rotation_euler = (0.0, 0.0, left_yaw)
    g_left.data.materials.append(mat_ground)
    created.append(g_left)

    # Crisp white Z = 0 front datum line along the left meadow plane
    dl_pos = Vector((left_origin.x + 0.55, left_origin.y + 0.22, 0.0)) - uy_l * 1.70
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=tuple(dl_pos))
    dl = bpy.context.active_object
    dl.scale = (14.4, 0.035, 0.035)
    dl.rotation_euler = (0.0, 0.0, left_yaw)
    dl.data.materials.append(mat_datum)
    created.append(dl)

    # --- RIGHT GROUP: 2-section pp_fence run planted on a 22-degree sloped alpine hillside ---
    # Hillside slopes upward to the right at EXACT 22 degrees. The 2 chained sections are
    # planted along the slope at an 18-degree pitch (4-degree real terrain mismatch across
    # the 8 m run!), visibly demonstrating seamless chaining AND deep buried -0.80 m roots
    # with zero floating post bases at both the downhill and uphill ends.
    slope_deg = 22.0
    slope_rad = math.radians(slope_deg)
    fence_pitch_rad = math.radians(18.0)
    right_origin = Vector((6.20, 0.15, 0.30))
    right_yaw = math.radians(-18.0)

    # Rotation matrices: yaw around Z, then pitch around local Y (-angle tilts +X upward!)
    rot_hill = Matrix.Rotation(right_yaw, 3, "Z") @ Matrix.Rotation(-slope_rad, 3, "Y")
    rot_fence = Matrix.Rotation(right_yaw, 3, "Z") @ Matrix.Rotation(-fence_pitch_rad, 3, "Y")
    fence_euler = rot_fence.to_euler()
    hill_euler = rot_hill.to_euler()

    for i, local_x in enumerate((-2.0, 2.0)):
        pos = right_origin + rot_fence @ Vector((local_x, 0.0, 0.0))
        created.append(_place_copy(fence, f"fence_slope_{i}", tuple(pos), tuple(fence_euler)))
    pos = right_origin + rot_fence @ Vector((4.0, 0.0, 0.0))
    created.append(_place_copy(post, "fence_slope_post", tuple(pos), tuple(fence_euler)))

    # Translucent 22-degree sloped hillside meadow plane
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=tuple(right_origin))
    g_right = bpy.context.active_object
    g_right.scale = (9.4, 3.4, 1.0)
    g_right.rotation_euler = tuple(hill_euler)
    g_right.data.materials.append(mat_ground)
    created.append(g_right)

    # Crisp white 22-degree slope datum line along the front edge of the hillside
    dr_pos = right_origin + rot_hill @ Vector((0.0, -1.70, 0.0))
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=tuple(dr_pos))
    dr = bpy.context.active_object
    dr.scale = (9.4, 0.035, 0.035)
    dr.rotation_euler = tuple(hill_euler)
    dr.data.materials.append(mat_datum)
    created.append(dr)

    # Subtle flat horizontal reference tick beneath the 22-degree hillside so the 22-deg angle reads clearly
    hr_pos = right_origin + rot_hill @ Vector((-4.7, -1.70, 0.0))
    bpy.ops.mesh.primitive_cube_add(
        size=1.0, location=(hr_pos.x + 2.4 * math.cos(right_yaw), hr_pos.y + 2.4 * math.sin(right_yaw), hr_pos.z)
    )
    h_ref = bpy.context.active_object
    h_ref.scale = (4.8, 0.026, 0.026)
    h_ref.rotation_euler = (0.0, 0.0, right_yaw)
    h_ref.data.materials.append(_make_simple_mat("HorizRef", (0.85, 0.90, 0.96, 1.0), alpha=0.65))
    created.append(h_ref)

    bpy.context.view_layer.update()

    scene = bpy.context.scene
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 640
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

    # Morning alpine sun key light from front-left-above (matching pp_village_props.png)
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.85
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(44), 0.0, math.radians(-30))

    # Cool alpine sky fill from front-right
    bpy.ops.object.light_add(type="AREA", location=(10.0, -18.0, 8.0))
    fill = bpy.context.active_object
    fill.data.energy = 520.0
    fill.data.size = 16.0
    fill.data.color = (0.85, 0.92, 1.0)
    fill.rotation_euler = (math.radians(66), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 36.0
    cam.data.clip_start = 0.05
    cam.data.clip_end = 160.0
    _aim_camera(cam, Vector((-0.65, -28.5, 4.95)), Vector((-0.65, 0.25, 0.35)))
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


def render_fence_variants_preview(
    fence_plain: bpy.types.Object,
    fence_braced: bpy.types.Object,
    fence_rustic: bpy.types.Object,
    post: bpy.types.Object,
) -> str:
    """Cycles studio render of all 3 pasture fence variants chained end-to-end (12 m run)."""
    out_path = os.path.join(PREVIEW_DIR, "pp_fence_variants.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT") or o.name.startswith("Preview"):
            bpy.data.objects.remove(o, do_unlink=True)
    for o in list(bpy.data.objects):
        o.hide_render = o not in (fence_plain, fence_braced, fence_rustic, post)

    fence_plain.location = Vector((-4.0, 0.0, 0.0))
    fence_braced.location = Vector((0.0, 0.0, 0.0))
    fence_rustic.location = Vector((4.0, 0.0, 0.0))
    post.location = Vector((6.0, 0.0, 0.0))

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

    world = bpy.data.worlds.new("FenceVariantsWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.64, 0.78, 0.90, 1.0)
        bg.inputs["Strength"].default_value = 0.85

    sun_d = bpy.data.lights.new("SunFV", type="SUN")
    sun_d.energy = 3.0
    sun_d.color = (1.0, 0.96, 0.86)
    sun_o = bpy.data.objects.new("SunFV", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = Vector((-0.52, 0.55, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()

    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "PreviewGroundFV"
    ground.data.materials.append(_make_simple_mat("AlpineMeadowFV", (0.28, 0.44, 0.24, 1.0)))

    cam_d = bpy.data.cameras.new("CamFV")
    cam_d.lens = 38.0
    cam_o = bpy.data.objects.new("CamFV", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    _aim_camera(cam_o, Vector((-5.5, -10.0, 2.4)), Vector((0.0, 0.0, 0.55)))

    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    for f in (fence_plain, fence_braced, fence_rustic, post):
        f.location = Vector((0.0, 0.0, 0.0))
    return out_path


def main() -> int:
    clear_scene()
    existing_tex = os.path.join(TEX_DIR, TEX_NAME)
    tex_path = existing_tex if os.path.isfile(existing_tex) else generate_texture()
    mat_timber = make_timber_material(tex_path)

    fence = build_fence(mat_timber)
    fence_plain = build_fence_plain(mat_timber)
    fence_rustic = build_fence_rustic(mat_timber)
    post = build_fence_post(mat_timber)

    specs = [
        (fence, "pp_fence", "fence", "Modular 4.00 m alpine post-and-rail timber pasture fence (diagonal-braced accent). tools/models/pp_fence.py."),
        (fence_plain, "pp_fence_plain", "fence", "Drop-in 4.00 m unbraced two-rail workhorse variant of pp_fence. tools/models/pp_fence.py."),
        (fence_rustic, "pp_fence_rustic", "fence", "Drop-in 4.00 m weathered bowed-rail variant of pp_fence. tools/models/pp_fence.py."),
        (post, "pp_fence_post", "fence", "Standalone chunky alpine pasture corner / gateway anchor post. tools/models/pp_fence.py."),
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

    print(f"PREVIEW: {render_preview(fence, post)}")
    preview = render_fence_variants_preview(fence_plain, fence, fence_rustic, post)
    print(f"PREVIEW: {preview}")

    os.makedirs(os.path.dirname(STATS_PATH), exist_ok=True)
    with open(STATS_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest_entries, f, indent=2)
        f.write("\n")
    print(f"wrote {STATS_PATH}")
    print("PP_FENCE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
