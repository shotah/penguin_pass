# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized solid-mesh tiered alpine conifers (pp_pine_1 .. pp_pine_8).

Matches the Stylized Graphic Travel-Poster aesthetic in docs/art-direction.md:
- Solid, opaque, flat-shaded stacked tiered conifer skirts with scalloped
  bough lobes, concave downward-draping bell flare (or upswept larch tips),
  sculpted secondary bough sub-lobes on pp_pine_6..8, closed undersides, and
  crisp closed spire tips (zero alpha-cutout cards, zero 800p shimmer).
- Sturdy tapered matte trunks with organic lean/curve (including S-curved
  wind-sculpted timberline trunk on pp_pine_6 and bifurcated twin-trunk on
  pp_pine_8), 5-lobe root flares emerging cleanly at Blender Z = 0.0, and
  deep solid buried root buttresses below ground (-1.80 m to -2.60 m) so
  trees never hover on steep alpine slopes (origin_at_base: false, lift_m: 0.0).
- Self-contained 512x512 stylized matte textures (`pine_bark.png` and
  `pine_foliage.png`, no photo scans) paired with restrained per-vertex
  COLOR_0 vertical gradients and inner-tier AO calibrated for linear glTF.
- Single-sided OPAQUE materials (`Bark_Pine` + `Leaves_Pine`).

Run (preview only, writes to tools/models/previews/):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_pines.py"

Run (export all 8 glTFs + textures to godot/assets/penguin-pass/ and render previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_pines.py" -- --export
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
SCRATCH_TEX_DIR = os.path.join(PREVIEW_DIR, "_pine_tex")

TEX_SIZE = 512
BARK_TEX_NAME = "pine_bark.png"
FOLIAGE_TEX_NAME = "pine_foliage.png"

GOLDEN_ANGLE = 2.399963229728653  # ~137.508 deg


# ---------------------------------------------------------------------------
# Deterministic noise & math helpers
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(x: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + seed * 311.7) * 43758.5453123)


def hash2(x: float, y: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def value_noise_2d(x: float, y: float, period_x: int, period_y: int, seed: float) -> float:
    """Periodic 2D value noise for seamless textures."""
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)

    x0 = ix % period_x
    x1 = (ix + 1) % period_x
    y0 = iy % period_y
    y1 = (iy + 1) % period_y

    a = hash2(x0, y0, seed)
    b = hash2(x1, y0, seed)
    c = hash2(x0, y1, seed)
    d = hash2(x1, y1, seed)

    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def fbm_periodic(u: float, v: float, freq_x: int, freq_y: int, octaves: int, seed: float) -> float:
    val = 0.0
    amp = 0.5
    norm = 0.0
    fx = freq_x
    fy = freq_y
    for o in range(octaves):
        val += amp * value_noise_2d(u * fx, v * fy, fx, fy, seed + o * 19.3)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    return (lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t))


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp01((x - e0) / (e1 - e0)) if abs(e1 - e0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


def linear_to_srgb(c: float) -> float:
    c = clamp01(c)
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * (c ** (1.0 / 2.4)) - 0.055


def srgb_luma(r: float, g: float, b: float) -> float:
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


# ---------------------------------------------------------------------------
# Procedural matte stylized textures: pine_bark.png & pine_foliage.png
# ---------------------------------------------------------------------------


def generate_bark_texture(out_dir: str) -> str:
    """Seamless 512x512 warm stylized matte pine bark (~#5B4333, sRGB lum >= 0.22)."""
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, BARK_TEX_NAME)
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        print(f"reusing {path}")
        return path
    n = TEX_SIZE

    # Warm matte travel-poster bark palette (sRGB luminance kept safely >= 0.21
    # so tune_prop_materials matte shading never crushes trunks to black).
    groove_col = (0.29, 0.21, 0.16)  # ~#4A3629 (lum 0.223)
    mid_bark = (0.37, 0.27, 0.20)  # ~#5E4533 (lum 0.286)
    warm_ridge = (0.47, 0.35, 0.26)  # ~#785942 (lum 0.369)
    soft_lichen = (0.43, 0.37, 0.30)  # subtle weathered ochre-grey highlight

    buf = [0.0] * (n * n * 4)
    for py in range(n):
        v = py / n
        row = py * n
        for px in range(n):
            u = px / n
            # Broad, low-frequency stylized vertical bark strips (no noisy grit)
            warp = (fbm_periodic(u, v, 3, 2, 2, 13.0) - 0.5) * 0.05
            uw = (u + warp) % 1.0

            strip = fbm_periodic(uw, v, 8, 2, 2, 29.0)
            groove_raw = abs(fbm_periodic(uw, v, 10, 2, 2, 47.0) - 0.5) * 2.0
            groove = smoothstep(0.08, 0.42, groove_raw)
            macro = fbm_periodic(u, v, 4, 3, 2, 71.0)

            h = clamp01(strip * 0.68 + macro * 0.32) * (0.55 + 0.45 * groove)
            if h < 0.46:
                col = lerp3(groove_col, mid_bark, h / 0.46)
            else:
                col = lerp3(mid_bark, warm_ridge, (h - 0.46) / 0.54)

            w_mix = smoothstep(0.62, 0.88, macro) * 0.22
            col = lerp3(col, soft_lichen, w_mix)

            i = (row + px) * 4
            buf[i] = clamp01(col[0])
            buf[i + 1] = clamp01(col[1])
            buf[i + 2] = clamp01(col[2])
            buf[i + 3] = 1.0

    tmp_path = os.path.join(out_dir, f".{BARK_TEX_NAME}.{os.getpid()}.tmp.png")
    img = bpy.data.images.new(BARK_TEX_NAME, n, n, alpha=False)
    img.pixels.foreach_set(buf)
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = tmp_path
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp_path, path)
    print(f"wrote {path}")
    return path


def generate_foliage_texture(out_dir: str) -> str:
    """Seamless 512x512 opaque stylized matte alpine pine foliage texture.

    Subtle painterly low-frequency colour variation anchored on art-direction.md
    alpine pine hexes (#2E5739 deep pine to #4A7A42 warm sunlit pine), slightly
    lifted so multiplying by COLOR_0 (0.68..1.00 sRGB) lands cleanly on target.
    UV convention: u wraps around tier circumference, v runs 0 (inner collar)
    to 1 (outer bough tips).
    """
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, FOLIAGE_TEX_NAME)
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        print(f"reusing {path}")
        return path
    n = TEX_SIZE

    deep_pine = (0.19, 0.37, 0.25)  # cool alpine spruce shadow (#2E5739 lifted for COLOR_0)
    mid_pine = (0.26, 0.45, 0.27)  # rich alpine spruce midtone
    sunlit_pine = (0.35, 0.54, 0.29)  # warm sunlit alpine pine (#4A7A42 lifted for COLOR_0)

    buf = [0.0] * (n * n * 4)
    for py in range(n):
        v = py / n
        row = py * n
        for px in range(n):
            u = px / n
            # Broad painterly bough-stroke bands radiating along v (collar -> tip)
            warp_u = (fbm_periodic(u, v, 4, 3, 2, 101.0) - 0.5) * 0.04
            uw = (u + warp_u) % 1.0

            macro = fbm_periodic(uw, v, 5, 4, 2, 131.0)
            stroke = fbm_periodic(uw, v, 14, 3, 2, 167.0)
            # Soft radial brightening toward outer bough tips (v -> 1)
            tip_grad = smoothstep(0.10, 0.92, v)

            tone = clamp01(0.28 + 0.42 * tip_grad + (macro - 0.5) * 0.30 + (stroke - 0.5) * 0.16)
            if tone < 0.48:
                col = lerp3(deep_pine, mid_pine, tone / 0.48)
            else:
                col = lerp3(mid_pine, sunlit_pine, (tone - 0.48) / 0.52)

            i = (row + px) * 4
            buf[i] = clamp01(col[0])
            buf[i + 1] = clamp01(col[1])
            buf[i + 2] = clamp01(col[2])
            buf[i + 3] = 1.0

    tmp_path = os.path.join(out_dir, f".{FOLIAGE_TEX_NAME}.{os.getpid()}.tmp.png")
    img = bpy.data.images.new(FOLIAGE_TEX_NAME, n, n, alpha=False)
    img.pixels.foreach_set(buf)
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = tmp_path
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp_path, path)
    print(f"wrote {path}")
    return path


# ---------------------------------------------------------------------------
# Conifer solid-mesh geometry helpers
# ---------------------------------------------------------------------------


def _spine_point(
    t: float,
    height: float,
    lean_x: float,
    lean_y: float,
    curve_x: float,
    curve_y: float,
) -> Vector:
    """Organic gently curving trunk spine from Z=0 to Z=height."""
    s = math.sin(t * math.pi)
    x = lean_x * (t ** 1.35) + curve_x * s
    y = lean_y * (t ** 1.35) + curve_y * s
    z = height * t
    return Vector((x, y, z))


def _orthonormal_frame(tangent: Vector) -> tuple[Vector, Vector]:
    n = tangent.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(n.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u = n.cross(ref).normalized()
    v = n.cross(u).normalized()
    return u, v


def _add_face_outward(
    bm: bmesh.types.BMesh,
    verts: tuple[bmesh.types.BMVert, ...],
    expected_out: Vector,
    mat_idx: int,
    uv_layer,
    col_layer,
    uvs: tuple[tuple[float, float], ...],
    cols: tuple[tuple[float, float, float, float], ...],
) -> bmesh.types.BMFace:
    """Create a flat-shaded face oriented to agree with expected_out."""
    v_list = list(verts)
    u_list = list(uvs)
    c_list = list(cols)
    e1 = v_list[1].co - v_list[0].co
    e2 = v_list[2].co - v_list[0].co
    if e1.cross(e2).dot(expected_out) < 0.0:
        v_list.reverse()
        u_list.reverse()
        c_list.reverse()
    face = bm.faces.new(v_list)
    face.material_index = mat_idx
    face.smooth = False
    for loop, uv, col in zip(face.loops, u_list, c_list):
        loop[uv_layer].uv = uv
        loop[col_layer] = col
    return face


def _add_trunk(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    height: float,
    trunk_top_frac: float,
    base_r: float,
    top_r: float,
    lean: tuple[float, float],
    curve: tuple[float, float],
    canopy_start_frac: float,
    seed: int,
    root_depth: float,
) -> None:
    """Flat-shaded tapered curved trunk with 5-lobe root flare at Z = 0 and deep buried roots."""
    ts_rel = [0.0, 0.06, 0.16, 0.34, 0.56, 0.78, 1.0]
    ts = [r * trunk_top_frac for r in ts_rel]
    sides = 7
    rings: list[list[bmesh.types.BMVert]] = []
    ring_zs: list[float] = []
    ring_centers: list[Vector] = []
    lobe_phase = hash1(seed, 3.1) * math.tau

    # Buried root rings below Z = 0: continue the 5-lobe root buttresses slightly wider
    # down into the earth so steep alpine slopes never expose a hovering flat base.
    buried_stations = (
        (-root_depth, 1.38),
        (-root_depth * 0.32, 1.24),
    )
    for bz, b_flare in buried_stations:
        ring = []
        for si in range(sides):
            ang = (si / sides) * math.tau
            lobe = 0.5 + 0.5 * math.cos(ang * 5.0 + lobe_phase)
            r = base_r * (1.0 + b_flare * (0.28 + 0.52 * lobe))
            # Match collar jitter at ri=0 so the 5 root ridges run straight down cleanly
            r *= 0.95 + 0.10 * hash2(0, si, seed + 17.0)
            vx = math.cos(ang) * r
            vy = math.sin(ang) * r
            ring.append(bm.verts.new(Vector((vx, vy, bz))))
        rings.append(ring)
        ring_zs.append(bz)
        ring_centers.append(Vector((0.0, 0.0, bz)))

    # Above-ground trunk rings (Z = 0.0 upward; geometry identical to original silhouette)
    for ri, (t, tr) in enumerate(zip(ts, ts_rel)):
        p = _spine_point(t, height, lean[0], lean[1], curve[0], curve[1])
        r_lin = lerp(base_r, top_r, tr ** 0.85)
        flare = max(0.0, 1.0 - t / 0.14) ** 2.0
        ring = []
        for si in range(sides):
            ang = (si / sides) * math.tau
            lobe = 0.5 + 0.5 * math.cos(ang * 5.0 + lobe_phase)
            r = r_lin * (1.0 + flare * (0.28 + 0.52 * lobe))
            r *= 0.95 + 0.10 * hash2(ri, si, seed + 17.0)
            vx = p.x + math.cos(ang) * r
            vy = p.y + math.sin(ang) * r
            vz = 0.0 if ri == 0 else p.z
            ring.append(bm.verts.new(Vector((vx, vy, vz))))
        rings.append(ring)
        ring_zs.append(0.0 if ri == 0 else p.z)
        ring_centers.append(Vector((p.x, p.y, 0.0 if ri == 0 else p.z)))

    circumference = math.tau * base_r
    v_scale = max(circumference * 1.35, 0.65)

    def bark_col(z: float) -> tuple[float, float, float, float]:
        # Keep painted sRGB >= 0.58 everywhere (even deep buried root AO) so exposed
        # downhill root collars on 35-deg slopes stay rich matte bark, never black.
        if z < 0.0:
            d = clamp01(-z / max(root_depth, 1e-6))
            b = lerp(0.78, 0.62, smoothstep(0.0, 1.0, d))
            return (b, b * 0.98, b * 0.95, 1.0)
        tf = z / height
        ground_ao = lerp(0.78, 1.0, smoothstep(0.0, 0.10, tf))
        canopy_ao = lerp(
            1.0,
            0.72,
            smoothstep(canopy_start_frac - 0.06, canopy_start_frac + 0.08, tf),
        )
        b = max(0.68, ground_ao * canopy_ao)
        return (b, b * 0.98, b * 0.95, 1.0)

    for ri in range(len(rings) - 1):
        z0 = ring_zs[ri]
        z1 = ring_zs[ri + 1]
        p_mid = (ring_centers[ri] + ring_centers[ri + 1]) * 0.5
        v0 = z0 / v_scale
        v1 = z1 / v_scale

        c0 = bark_col(z0)
        c1 = bark_col(z1)
        for si in range(sides):
            sj = (si + 1) % sides
            u0 = si / sides
            u1 = (si + 1) / sides
            v_a, v_b, v_c, v_d = rings[ri][si], rings[ri][sj], rings[ri + 1][sj], rings[ri + 1][si]
            fc = (v_a.co + v_b.co + v_c.co + v_d.co) * 0.25
            out_dir = Vector((fc.x - p_mid.x, fc.y - p_mid.y, 0.0))
            _add_face_outward(
                bm,
                (v_a, v_b, v_c, v_d),
                out_dir,
                0,
                uv_layer,
                col_layer,
                ((u0, v0), (u1, v0), (u1, v1), (u0, v1)),
                (c0, c0, c1, c1),
            )

    # Cap bottom of buried root solidly at Z = -root_depth
    bot_v = bm.verts.new(Vector((0.0, 0.0, -root_depth)))
    c_bot = bark_col(-root_depth)
    bot_ring = rings[0]
    for si in range(sides):
        sj = (si + 1) % sides
        a0 = (si / sides) * math.tau
        a1 = (sj / sides) * math.tau
        _add_face_outward(
            bm,
            (bot_ring[sj], bot_ring[si], bot_v),
            Vector((0.0, 0.0, -1.0)),
            0,
            uv_layer,
            col_layer,
            (
                (0.5 + 0.4 * math.cos(a1), 0.5 + 0.4 * math.sin(a1)),
                (0.5 + 0.4 * math.cos(a0), 0.5 + 0.4 * math.sin(a0)),
                (0.5, 0.5),
            ),
            (c_bot, c_bot, c_bot),
        )

    # Cap top of trunk cleanly inside the upper canopy
    top_center = _spine_point(trunk_top_frac + 0.015, height, lean[0], lean[1], curve[0], curve[1])
    tip_v = bm.verts.new(top_center)
    c_top = (0.72, 0.70, 0.68, 1.0)
    top_ring = rings[-1]
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm,
            (top_ring[si], top_ring[sj], tip_v),
            Vector((0.0, 0.0, 1.0)),
            0,
            uv_layer,
            col_layer,
            ((0.0, 0.0), (0.5, 0.0), (0.25, 0.5)),
            (c_top, c_top, c_top),
        )


def _add_branch_stub(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    yaw: float,
    length: float,
    r0: float,
    seed: float,
) -> None:
    """Bold, chunky 5-sided faceted dead branch stub (thick enough for 800p)."""
    sides = 5
    dir_h = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    tilt_z = 0.14 + 0.18 * hash1(seed, 3.7)
    d1 = (dir_h + Vector((0.0, 0.0, -0.08))).normalized()
    d2 = (dir_h + Vector((0.0, 0.0, tilt_z))).normalized()

    p0 = origin - dir_h * (r0 * 0.5)
    p1 = origin + d1 * (length * 0.52)
    p2 = p1 + d2 * (length * 0.48)
    pts = [p0, p1, p2]
    rads = [r0, r0 * 0.74, max(0.048, r0 * 0.48)]

    rings = []
    for idx, (pt, rad) in enumerate(zip(pts, rads)):
        tang = (pts[idx + 1] - pt).normalized() if idx < len(pts) - 1 else (pt - pts[idx - 1]).normalized()
        u_ax, v_ax = _orthonormal_frame(tang)
        ring = []
        for si in range(sides):
            a = (si / sides) * math.tau
            ring.append(bm.verts.new(pt + (u_ax * math.cos(a) + v_ax * math.sin(a)) * rad))
        rings.append(ring)

    c0 = (0.78, 0.75, 0.72, 1.0)
    c1 = (0.90, 0.88, 0.85, 1.0)
    for idx in range(len(rings) - 1):
        mid_pt = (pts[idx] + pts[idx + 1]) * 0.5
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb, vc, vd = rings[idx][si], rings[idx][sj], rings[idx + 1][sj], rings[idx + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid_pt,
                0,
                uv_layer,
                col_layer,
                (
                    (si / sides, idx * 0.4),
                    ((si + 1) / sides, idx * 0.4),
                    ((si + 1) / sides, (idx + 1) * 0.4),
                    (si / sides, (idx + 1) * 0.4),
                ),
                (c0, c0, c1, c1),
            )

    # Cap stub tip cleanly
    tip_c = bm.verts.new(p2 + d2 * (rads[-1] * 0.4))
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm,
            (rings[-1][si], rings[-1][sj], tip_c),
            d2,
            0,
            uv_layer,
            col_layer,
            ((0.0, 0.0), (0.5, 0.0), (0.25, 0.5)),
            (c1, c1, c1),
        )


def _foliage_vcol(
    tier_u: float,
    radial_u: float,
    is_lobe: bool,
    is_underside: bool,
    jitter: float,
    palette: str = "standard",
) -> tuple[float, float, float, float]:
    """Calibrated sRGB vertex colour for solid matte pine foliage.

    Keeps painted sRGB luminance safely inside [0.54..0.84] on pp_pine_6..8
    (and >= 0.64 on pp_pine_1..5) so glTF linear COLOR_0 gives rich depth
    without black crush or blown-out highlights.
    """
    if palette == "blue_spruce":
        # Weathered cool alpine blue-spruce / slate-pine (pp_pine_6)
        if is_underside:
            base = lerp(0.60, 0.69, tier_u) * lerp(0.93, 1.0, radial_u)
            return (
                clamp01(max(0.54, base * 0.88)),
                clamp01(max(0.64, base * 1.01)),
                clamp01(min(0.92, max(0.76, base * 1.18))),
                1.0,
            )
        tier_grad = lerp(0.74, 0.84, smoothstep(0.0, 0.88, tier_u))
        rad_grad = lerp(0.84, 1.0, smoothstep(0.0, 0.88, radial_u))
        lobe_boost = 1.03 if is_lobe else 0.94
        v = tier_grad * rad_grad * lobe_boost * jitter
        r = clamp01(min(0.74, max(0.56, v * 0.84)))
        g = clamp01(min(0.85, max(0.66, v * 1.00)))
        b = clamp01(min(0.96, max(0.78, v * 1.15)))
        return (r, g, b, 1.0)

    if palette == "golden_larch":
        # Warm Dolomites/Swiss travel-poster golden-ochre / sunlit-amber-olive (pp_pine_7)
        # Calibrated so COLOR_0 srgb_luma stays strictly in [0.54..0.77] (inside 0.20..0.78)
        if is_underside:
            base = lerp(0.80, 0.88, tier_u) * lerp(0.95, 1.0, radial_u)
            return (
                clamp01(min(0.92, max(0.76, base * 1.00))),
                clamp01(min(0.66, max(0.52, base * 0.71))),
                clamp01(min(0.24, max(0.18, base * 0.25))),
                1.0,
            )
        tier_grad = lerp(0.90, 1.0, smoothstep(0.0, 0.88, tier_u))
        rad_grad = lerp(0.86, 1.0, smoothstep(0.0, 0.88, radial_u))
        lobe_boost = 1.03 if is_lobe else 0.94
        v = tier_grad * rad_grad * lobe_boost * jitter
        r = clamp01(min(1.00, max(0.84, v * 1.04)))
        g = clamp01(min(0.75, max(0.56, v * 0.72)))
        b = clamp01(min(0.24, max(0.16, v * 0.20)))
        return (r, g, b, 1.0)

    if palette == "emerald_fir":
        # Deep cool old-growth emerald-pine / blue-fir (pp_pine_8)
        if is_underside:
            base = lerp(0.59, 0.68, tier_u) * lerp(0.93, 1.0, radial_u)
            return (
                clamp01(max(0.48, base * 0.82)),
                clamp01(max(0.66, base * 1.05)),
                clamp01(min(0.86, max(0.68, base * 1.12))),
                1.0,
            )
        tier_grad = lerp(0.73, 0.84, smoothstep(0.0, 0.88, tier_u))
        rad_grad = lerp(0.84, 1.0, smoothstep(0.0, 0.88, radial_u))
        lobe_boost = 1.03 if is_lobe else 0.94
        v = tier_grad * rad_grad * lobe_boost * jitter
        r = clamp01(min(0.68, max(0.50, v * 0.78)))
        g = clamp01(min(0.87, max(0.68, v * 1.04)))
        b = clamp01(min(0.90, max(0.70, v * 1.08)))
        return (r, g, b, 1.0)

    if is_underside:
        # Cool-tinted deep pine underside AO
        base = lerp(0.66, 0.76, tier_u) * lerp(0.92, 1.0, radial_u)
        return (
            clamp01(max(0.64, base * 0.94)),
            clamp01(max(0.68, base * 1.01)),
            clamp01(max(0.68, base * 1.05)),
            1.0,
        )

    # Upper crown slopes: vertical gradient (deeper lower tiers -> sunlit apex)
    # + inner-collar AO -> brighter outer tips + subtle ridge/valley contrast
    tier_grad = lerp(0.84, 1.0, smoothstep(0.0, 0.85, tier_u))
    rad_grad = lerp(0.76, 1.0, smoothstep(0.0, 0.88, radial_u))
    lobe_boost = 1.03 if is_lobe else 0.93
    v = tier_grad * rad_grad * lobe_boost * jitter
    r = clamp01(max(0.65, v * lerp(0.92, 1.03, radial_u * 0.6 + tier_u * 0.4)))
    g = clamp01(max(0.69, v * lerp(0.99, 1.02, radial_u)))
    b = clamp01(max(0.66, v * lerp(1.04, 0.91, radial_u * 0.7 + tier_u * 0.3)))
    return (r, g, b, 1.0)


def _add_solid_tier(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center_top: Vector,
    center_mid: Vector,
    center_rim: Vector,
    r_top: float,
    r_mid: float,
    r_rim: float,
    n_lobes: int,
    yaw_offset: float,
    notch_ratio: float,
    droop_m: float,
    notch_lift_m: float,
    tier_u: float,
    is_apex: bool,
    seed: float,
    palette: str = "standard",
    wind_vec: tuple[float, float] = (0.0, 0.0),
    upsweep_m: float = 0.0,
    uv_v_range: tuple[float, float] = (0.10, 0.96),
) -> None:
    """Build one closed, sculpted, scalloped solid conifer tier.

    Uses 2*n_lobes perimeter stations (alternating protruding bough lobes and
    tucked notched valleys) with a 2-segment concave bell drape from top collar
    -> mid shoulder -> flared drooping (or gently upswept) rim, plus a closed
    shadowed underside returning cleanly to the trunk axis.
    """
    n_pts = n_lobes * 2
    angles: list[float] = []
    lobe_scales: list[float] = []
    lobe_droops: list[float] = []
    wind_len = math.hypot(wind_vec[0], wind_vec[1])
    wx_n = wind_vec[0] / wind_len if wind_len > 1e-6 else 0.0
    wy_n = wind_vec[1] / wind_len if wind_len > 1e-6 else 0.0

    for i in range(n_pts):
        is_lobe = (i % 2) == 0
        base_a = yaw_offset + (i / n_pts) * math.tau
        ang_jit = (hash1(seed + i * 7.3, 1.1) - 0.5) * (math.tau / n_pts) * (0.28 if is_lobe else 0.18)
        a = base_a + ang_jit
        angles.append(a)

        # Directional wind flagging: shear windward side, elongate leeward boughs
        wind_mult = 1.0
        if wind_len > 1e-6:
            proj = math.cos(a) * wx_n + math.sin(a) * wy_n
            if proj >= 0.0:
                wind_mult = 1.0 + wind_len * (0.85 * proj + 0.15 * proj * proj)
            else:
                wind_mult = max(0.36, 1.0 + wind_len * 0.92 * proj)

        if is_lobe:
            r_scale = (0.90 + 0.22 * hash1(seed + i * 11.7, 2.3)) * wind_mult
            d_scale = 0.85 + 0.32 * hash1(seed + i * 13.1, 3.7)
        else:
            r_scale = notch_ratio * (0.93 + 0.14 * hash1(seed + i * 11.7, 4.1)) * lerp(1.0, wind_mult, 0.82)
            d_scale = -notch_lift_m / max(droop_m, 0.05)
        lobe_scales.append(r_scale)
        lobe_droops.append(d_scale)

    ring_mid: list[bmesh.types.BMVert] = []
    ring_rim: list[bmesh.types.BMVert] = []
    ring_top: list[bmesh.types.BMVert] = []

    # Shift rim and mid centers slightly leeward for dramatic wind-flagged trees
    lee_shift_mid = Vector((wind_vec[0] * r_mid * 0.28, wind_vec[1] * r_mid * 0.28, 0.0))
    lee_shift_rim = Vector((wind_vec[0] * r_rim * 0.36, wind_vec[1] * r_rim * 0.36, 0.0))
    c_mid_eff = center_mid + lee_shift_mid
    c_rim_eff = center_rim + lee_shift_rim

    apex_v: bmesh.types.BMVert | None = None
    if is_apex:
        apex_v = bm.verts.new(center_top)
    else:
        for i in range(n_pts):
            is_lobe = (i % 2) == 0
            a = angles[i]
            # Subtle scalloping starts softly at upper collar so facets flow smoothly
            rt = r_top * (1.0 if is_lobe else lerp(1.0, notch_ratio, 0.28))
            p = Vector((center_top.x + math.cos(a) * rt, center_top.y + math.sin(a) * rt, center_top.z))
            ring_top.append(bm.verts.new(p))

    # Subtle deterministic organic tier tilt (2-4 deg) breaks ruler-flat ring regularity
    tilt_x = (hash1(seed, 19.7) - 0.5) * 0.08 + wind_vec[0] * 0.10
    tilt_y = (hash1(seed, 23.1) - 0.5) * 0.08 + wind_vec[1] * 0.10

    for i in range(n_pts):
        is_lobe = (i % 2) == 0
        a = angles[i]
        # Mid-ring carries partial scallop + gentle downward curve for concave bell flare
        mid_scale = lerp(1.0, lobe_scales[i], 0.58)
        rm = r_mid * mid_scale
        dx_m, dy_m = math.cos(a) * rm, math.sin(a) * rm
        if upsweep_m > 1e-4:
            # Graceful alpine larch scoop: dip softly at mid-bough, then sweep tips upward
            mid_drop = droop_m * 0.52 * (lobe_droops[i] if is_lobe else 0.30)
            zm = c_mid_eff.z + dx_m * tilt_x + dy_m * tilt_y - mid_drop
        else:
            zm = (
                c_mid_eff.z
                + dx_m * tilt_x
                + dy_m * tilt_y
                - (droop_m * 0.22 * lobe_droops[i] if is_lobe else -notch_lift_m * 0.25)
            )
        pm = Vector((c_mid_eff.x + dx_m, c_mid_eff.y + dy_m, max(0.44, zm)))
        ring_mid.append(bm.verts.new(pm))

        # Rim carries full scalloped bough reach and crisp downward droop (or upswept tip curl)
        rr = r_rim * lobe_scales[i]
        dx_r, dy_r = math.cos(a) * rr, math.sin(a) * rr
        if upsweep_m > 1e-4:
            if is_lobe:
                zr = c_rim_eff.z + dx_r * tilt_x + dy_r * tilt_y + upsweep_m * (0.75 + 0.45 * hash1(seed + i * 5.7, 8.3))
            else:
                zr = c_rim_eff.z + dx_r * tilt_x + dy_r * tilt_y - droop_m * 0.28 + notch_lift_m * 0.5
        else:
            if is_lobe:
                zr = c_rim_eff.z + dx_r * tilt_x + dy_r * tilt_y - droop_m * lobe_droops[i]
            else:
                zr = c_rim_eff.z + dx_r * tilt_x + dy_r * tilt_y + notch_lift_m
        # Keep lowest drooping tips cleanly above the exposed root flare
        zr = max(0.42, zr)
        pr = Vector((c_rim_eff.x + dx_r, c_rim_eff.y + dy_r, zr))
        ring_rim.append(bm.verts.new(pr))

    # Closed underside apex tucked inside the tier core (higher than outer tips for crisp skirt shadow)
    under_z = max(0.28, c_rim_eff.z + (droop_m * 0.22 if upsweep_m <= 1e-4 else -droop_m * 0.35))
    under_v = bm.verts.new(Vector((center_rim.x, center_rim.y, under_z)))

    tier_jit = 0.94 + 0.10 * hash1(seed, 9.3)
    v_lo, v_hi = uv_v_range
    v_mid = lerp(v_lo, v_hi, 0.49)
    v_under_rim = lerp(v_lo, v_hi, 0.40)
    v_under_in = lerp(v_lo, v_hi, 0.05)

    # 1) Upper slope: top collar (or apex) -> mid shoulder
    for i in range(n_pts):
        j = (i + 1) % n_pts
        is_lobe_i = (i % 2) == 0
        is_lobe_j = (j % 2) == 0
        u0 = i / n_pts
        u1 = (i + 1) / n_pts
        jit_i = tier_jit * (0.96 + 0.08 * hash1(seed + i, 5.1))
        jit_j = tier_jit * (0.96 + 0.08 * hash1(seed + j, 5.1))

        cm_i = _foliage_vcol(tier_u, 0.52, is_lobe_i, False, jit_i, palette=palette)
        cm_j = _foliage_vcol(tier_u, 0.52, is_lobe_j, False, jit_j, palette=palette)

        if is_apex and apex_v is not None:
            ct = _foliage_vcol(1.0, 0.95, True, False, 1.0, palette=palette)
            fc = (apex_v.co + ring_mid[i].co + ring_mid[j].co) / 3.0
            out = Vector((fc.x - c_mid_eff.x, fc.y - c_mid_eff.y, 0.35 * r_mid))
            _add_face_outward(
                bm,
                (ring_mid[i], ring_mid[j], apex_v),
                out,
                1,
                uv_layer,
                col_layer,
                ((u0, v_mid), (u1, v_mid), ((u0 + u1) * 0.5, min(0.99, v_hi + 0.02))),
                (cm_i, cm_j, ct),
            )
        else:
            ct_i = _foliage_vcol(tier_u, 0.14, is_lobe_i, False, jit_i, palette=palette)
            ct_j = _foliage_vcol(tier_u, 0.14, is_lobe_j, False, jit_j, palette=palette)
            va, vb, vc, vd = ring_mid[i], ring_mid[j], ring_top[j], ring_top[i]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            out = Vector((fc.x - c_mid_eff.x, fc.y - c_mid_eff.y, 0.45 * (r_mid - r_top)))
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                out,
                1,
                uv_layer,
                col_layer,
                ((u0, v_mid), (u1, v_mid), (u1, v_lo), (u0, v_lo)),
                (cm_i, cm_j, ct_j, ct_i),
            )

    # 2) Lower bell flare: mid shoulder -> scalloped drooping (or upswept) rim
    for i in range(n_pts):
        j = (i + 1) % n_pts
        is_lobe_i = (i % 2) == 0
        is_lobe_j = (j % 2) == 0
        u0 = i / n_pts
        u1 = (i + 1) / n_pts
        jit_i = tier_jit * (0.96 + 0.08 * hash1(seed + i, 5.1))
        jit_j = tier_jit * (0.96 + 0.08 * hash1(seed + j, 5.1))

        cm_i = _foliage_vcol(tier_u, 0.52, is_lobe_i, False, jit_i, palette=palette)
        cm_j = _foliage_vcol(tier_u, 0.52, is_lobe_j, False, jit_j, palette=palette)
        cr_i = _foliage_vcol(tier_u, 0.96, is_lobe_i, False, jit_i, palette=palette)
        cr_j = _foliage_vcol(tier_u, 0.96, is_lobe_j, False, jit_j, palette=palette)

        va, vb, vc, vd = ring_rim[i], ring_rim[j], ring_mid[j], ring_mid[i]
        fc = (va.co + vb.co + vc.co + vd.co) * 0.25
        out = Vector((fc.x - c_rim_eff.x, fc.y - c_rim_eff.y, 0.55 * (r_rim - r_mid)))
        _add_face_outward(
            bm,
            (va, vb, vc, vd),
            out,
            1,
            uv_layer,
            col_layer,
            ((u0, v_hi), (u1, v_hi), (u1, v_mid), (u0, v_mid)),
            (cr_i, cr_j, cm_j, cm_i),
        )

    # 3) Closed shadowed underside: rim -> inner under_v (normal pointing downward)
    c_u_in = _foliage_vcol(tier_u, 0.10, False, True, 1.0, palette=palette)
    for i in range(n_pts):
        j = (i + 1) % n_pts
        is_lobe_i = (i % 2) == 0
        is_lobe_j = (j % 2) == 0
        u0 = i / n_pts
        u1 = (i + 1) / n_pts
        c_u_i = _foliage_vcol(tier_u, 0.85, is_lobe_i, True, 1.0, palette=palette)
        c_u_j = _foliage_vcol(tier_u, 0.85, is_lobe_j, True, 1.0, palette=palette)
        _add_face_outward(
            bm,
            (ring_rim[j], ring_rim[i], under_v),
            Vector((0.0, 0.0, -1.0)),
            1,
            uv_layer,
            col_layer,
            ((u1, v_under_rim), (u0, v_under_rim), ((u0 + u1) * 0.5, v_under_in)),
            (c_u_j, c_u_i, c_u_in),
        )


def _add_fluted_trunk_spine(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    stations: list[tuple[Vector, float]],
    sides: int,
    seed: int,
    canopy_start_z: float,
    root_depth: float,
    base_r_for_uv: float,
    add_buried_roots: bool = True,
    add_top_cap: bool = True,
    lobe_strength: float = 1.0,
    base_oval_x: float = 1.0,
    bark_tint: tuple[float, float, float] = (1.0, 0.98, 0.95),
) -> None:
    """Build a sculpted fluted trunk (or leader branch) along arbitrary 3D spine stations.

    When add_buried_roots is True, extends solid 5-lobe bark-textured buttresses
    down to Z = -root_depth with a closed downward bottom cap and continuous UVs.
    """
    rings: list[list[bmesh.types.BMVert]] = []
    ring_zs: list[float] = []
    ring_centers: list[Vector] = []
    lobe_phase = hash1(seed, 3.1) * math.tau
    base_r = stations[0][1]

    if add_buried_roots:
        buried_stations = (
            (-root_depth, 1.40),
            (-root_depth * 0.34, 1.24),
        )
        for bz, b_flare in buried_stations:
            ring = []
            for si in range(sides):
                ang = (si / sides) * math.tau
                lobe = 0.5 + 0.5 * math.cos(ang * 5.0 + lobe_phase)
                r = base_r * (1.0 + b_flare * lobe_strength * (0.28 + 0.54 * lobe))
                r *= 0.95 + 0.10 * hash2(0, si, seed + 17.0)
                vx = math.cos(ang) * r * base_oval_x
                vy = math.sin(ang) * r
                ring.append(bm.verts.new(Vector((vx, vy, bz))))
            rings.append(ring)
            ring_zs.append(bz)
            ring_centers.append(Vector((0.0, 0.0, bz)))

    for ri, (pt, rad) in enumerate(stations):
        if ri < len(stations) - 1:
            tang = (stations[ri + 1][0] - pt).normalized()
        else:
            tang = (pt - stations[ri - 1][0]).normalized()
        # Keep ring horizontal near Z=0 for crisp ground collar; orient along lean higher up
        if add_buried_roots and pt.z <= 0.05:
            u_ax = Vector((1.0, 0.0, 0.0))
            v_ax = Vector((0.0, 1.0, 0.0))
        else:
            # Stable right-handed frame around tangent keeping azimuth consistent
            u_ax = Vector((1.0, 0.0, 0.0))
            u_ax = (u_ax - tang * u_ax.dot(tang))
            if u_ax.length < 1e-4:
                u_ax = Vector((0.0, 1.0, 0.0))
            u_ax.normalize()
            v_ax = tang.cross(u_ax).normalized()

        flare = (max(0.0, 1.0 - pt.z / 1.45) ** 2.0) if add_buried_roots else 0.0
        oval = lerp(base_oval_x, 1.0, smoothstep(0.0, 1.6, pt.z)) if add_buried_roots else 1.0
        ring = []
        for si in range(sides):
            ang = (si / sides) * math.tau
            lobe = 0.5 + 0.5 * math.cos(ang * 5.0 + lobe_phase)
            flute = 1.0 + (0.045 * math.cos(ang * 5.0 + lobe_phase))
            r = rad * flute * (1.0 + flare * lobe_strength * (0.28 + 0.54 * lobe))
            r *= 0.95 + 0.10 * hash2(ri, si, seed + 17.0)
            local = u_ax * (math.cos(ang) * r * oval) + v_ax * (math.sin(ang) * r)
            pos = pt + local
            if add_buried_roots and ri == 0:
                pos.z = 0.0
            ring.append(bm.verts.new(pos))
        rings.append(ring)
        ring_zs.append(0.0 if (add_buried_roots and ri == 0) else pt.z)
        ring_centers.append(Vector((pt.x, pt.y, 0.0 if (add_buried_roots and ri == 0) else pt.z)))

    circumference = math.tau * base_r_for_uv
    v_scale = max(circumference * 1.35, 0.65)

    def bark_col(z: float) -> tuple[float, float, float, float]:
        if z < 0.0:
            d = clamp01(-z / max(root_depth, 1e-6))
            b = lerp(0.76, 0.62, smoothstep(0.0, 1.0, d))
        else:
            ground_ao = lerp(0.76, 0.84, smoothstep(0.0, 1.1, z))
            canopy_ao = lerp(
                1.0,
                0.78,
                smoothstep(canopy_start_z - 0.5, canopy_start_z + 0.8, z),
            )
            b = max(0.64, min(0.84, ground_ao * canopy_ao))
        return (
            clamp01(b * bark_tint[0]),
            clamp01(b * bark_tint[1]),
            clamp01(b * bark_tint[2]),
            1.0,
        )

    for ri in range(len(rings) - 1):
        z0 = ring_zs[ri]
        z1 = ring_zs[ri + 1]
        p_mid = (ring_centers[ri] + ring_centers[ri + 1]) * 0.5
        v0 = z0 / v_scale
        v1 = z1 / v_scale
        c0 = bark_col(z0)
        c1 = bark_col(z1)
        for si in range(sides):
            sj = (si + 1) % sides
            u0 = si / sides
            u1 = (si + 1) / sides
            va, vb, vc, vd = rings[ri][si], rings[ri][sj], rings[ri + 1][sj], rings[ri + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            out_dir = fc - p_mid
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                out_dir,
                0,
                uv_layer,
                col_layer,
                ((u0, v0), (u1, v0), (u1, v1), (u0, v1)),
                (c0, c0, c1, c1),
            )

    if add_buried_roots:
        bot_v = bm.verts.new(Vector((0.0, 0.0, -root_depth)))
        c_bot = bark_col(-root_depth)
        bot_ring = rings[0]
        for si in range(sides):
            sj = (si + 1) % sides
            a0 = (si / sides) * math.tau
            a1 = (sj / sides) * math.tau
            _add_face_outward(
                bm,
                (bot_ring[sj], bot_ring[si], bot_v),
                Vector((0.0, 0.0, -1.0)),
                0,
                uv_layer,
                col_layer,
                (
                    (0.5 + 0.4 * math.cos(a1), 0.5 + 0.4 * math.sin(a1)),
                    (0.5 + 0.4 * math.cos(a0), 0.5 + 0.4 * math.sin(a0)),
                    (0.5, 0.5),
                ),
                (c_bot, c_bot, c_bot),
            )
    else:
        # Close lower base of forked secondary leader cleanly inside the crotch
        bot_center = stations[0][0] - Vector((0.0, 0.0, 0.08))
        bot_v = bm.verts.new(bot_center)
        c_bot = bark_col(stations[0][0].z)
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm,
                (rings[0][sj], rings[0][si], bot_v),
                Vector((0.0, 0.0, -1.0)),
                0,
                uv_layer,
                col_layer,
                ((0.0, 0.0), (0.5, 0.0), (0.25, 0.5)),
                (c_bot, c_bot, c_bot),
            )

    if add_top_cap:
        top_pt, top_rad = stations[-1]
        prev_pt = stations[-2][0]
        top_dir = (top_pt - prev_pt).normalized()
        tip_v = bm.verts.new(top_pt + top_dir * max(0.08, top_rad * 0.6))
        c_top = bark_col(top_pt.z)
        top_ring = rings[-1]
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm,
                (top_ring[si], top_ring[sj], tip_v),
                top_dir,
                0,
                uv_layer,
                col_layer,
                ((0.0, 0.0), (0.5, 0.0), (0.25, 0.5)),
                (c_top, c_top, c_top),
            )


def _add_gnarled_stub(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    yaw: float,
    length: float,
    r0: float,
    seed: float,
    pitch_z: float = 0.08,
    kink_yaw: float = 0.32,
    bark_tint: tuple[float, float, float] = (1.0, 0.98, 0.95),
) -> None:
    """Crooked 3-segment 5-sided gnarled deadwood stub (bold enough for 800p, 35 tris)."""
    sides = 5
    dir0 = Vector((math.cos(yaw), math.sin(yaw), pitch_z - 0.12)).normalized()
    yaw1 = yaw + kink_yaw * (1.0 if hash1(seed, 1.3) > 0.5 else -1.0)
    dir1 = Vector((math.cos(yaw1), math.sin(yaw1), pitch_z + 0.16)).normalized()
    yaw2 = yaw1 - kink_yaw * 0.65 * (1.0 if hash1(seed, 2.7) > 0.5 else -1.0)
    dir2 = Vector((math.cos(yaw2), math.sin(yaw2), pitch_z + 0.34)).normalized()

    p0 = origin - Vector((math.cos(yaw), math.sin(yaw), 0.0)) * (r0 * 0.65)
    p1 = origin + dir0 * (length * 0.38)
    p2 = p1 + dir1 * (length * 0.34)
    p3 = p2 + dir2 * (length * 0.28)
    pts = [p0, p1, p2, p3]
    rads = [r0, r0 * 0.78, max(0.052, r0 * 0.58), max(0.044, r0 * 0.42)]

    rings = []
    for idx, (pt, rad) in enumerate(zip(pts, rads)):
        tang = (pts[idx + 1] - pt).normalized() if idx < len(pts) - 1 else (pt - pts[idx - 1]).normalized()
        u_ax, v_ax = _orthonormal_frame(tang)
        ring = []
        for si in range(sides):
            a = (si / sides) * math.tau
            ring.append(bm.verts.new(pt + (u_ax * math.cos(a) + v_ax * math.sin(a)) * rad))
        rings.append(ring)

    cols = [
        (clamp01(0.72 * bark_tint[0]), clamp01(0.72 * bark_tint[1]), clamp01(0.72 * bark_tint[2]), 1.0),
        (clamp01(0.77 * bark_tint[0]), clamp01(0.77 * bark_tint[1]), clamp01(0.77 * bark_tint[2]), 1.0),
        (clamp01(0.81 * bark_tint[0]), clamp01(0.81 * bark_tint[1]), clamp01(0.81 * bark_tint[2]), 1.0),
        (clamp01(0.84 * bark_tint[0]), clamp01(0.84 * bark_tint[1]), clamp01(0.84 * bark_tint[2]), 1.0),
    ]
    for idx in range(len(rings) - 1):
        mid_pt = (pts[idx] + pts[idx + 1]) * 0.5
        c0, c1 = cols[idx], cols[idx + 1]
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb, vc, vd = rings[idx][si], rings[idx][sj], rings[idx + 1][sj], rings[idx + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid_pt,
                0,
                uv_layer,
                col_layer,
                (
                    (si / sides, idx * 0.35),
                    ((si + 1) / sides, idx * 0.35),
                    ((si + 1) / sides, (idx + 1) * 0.35),
                    (si / sides, (idx + 1) * 0.35),
                ),
                (c0, c0, c1, c1),
            )

    tip_c = bm.verts.new(p3 + dir2 * (rads[-1] * 0.45))
    c_tip = cols[-1]
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm,
            (rings[-1][si], rings[-1][sj], tip_c),
            dir2,
            0,
            uv_layer,
            col_layer,
            ((0.0, 0.0), (0.5, 0.0), (0.25, 0.5)),
            (c_tip, c_tip, c_tip),
        )


def _add_sub_bough(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    root_pos: Vector,
    yaw: float,
    length: float,
    half_w: float,
    thick: float,
    mid_dz: float,
    tip_dz: float,
    tier_u: float,
    seed: float,
    palette: str,
    uv_v_range: tuple[float, float] = (0.15, 0.96),
) -> None:
    """Build a solid opaque flat-shaded secondary bough sub-lobe (20 tris, 100% outward-wound).

    Anchored inside the parent tier/trunk at root_pos and sweeping outward into
    a hooded 5-sided faceted conifer spray with a crisp tip and shaded underside.
    """
    fwd = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
    up = Vector((0.0, 0.0, 1.0))

    # Hooded 5-point profile: top ridge (0), left wing (1), left-under (2), right-under (3), right wing (4)
    profile = (
        (0.00, 0.62),
        (-1.00, 0.04),
        (-0.46, -0.44),
        (0.46, -0.44),
        (1.00, 0.04),
    )

    p_root = root_pos.copy()
    p_mid = root_pos + fwd * (length * 0.38) + up * mid_dz
    p_out = root_pos + fwd * (length * 0.76) + up * lerp(mid_dz, tip_dz, 0.55)
    p_tip = root_pos + fwd * length + up * tip_dz
    # Keep bough cleanly above ground collar
    p_mid.z = max(0.55, p_mid.z)
    p_out.z = max(0.52, p_out.z)
    p_tip.z = max(0.50, p_tip.z)

    v_root = bm.verts.new(p_root)
    v_tip = bm.verts.new(p_tip)

    ring_mid = []
    ring_out = []
    for sx, sz in profile:
        ring_mid.append(bm.verts.new(p_mid + side * (sx * half_w * 0.88) + up * (sz * thick * 1.05)))
        ring_out.append(bm.verts.new(p_out + side * (sx * half_w * 1.00) + up * (sz * thick * 0.72)))

    jit = 0.96 + 0.08 * hash1(seed, 5.3)
    v_lo, v_hi = uv_v_range
    v_m = lerp(v_lo, v_hi, 0.45)
    v_o = lerp(v_lo, v_hi, 0.78)

    def vcol(pt_idx: int, rad_u: float) -> tuple[float, float, float, float]:
        is_under = pt_idx in (2, 3)
        is_ridge = pt_idx == 0
        return _foliage_vcol(tier_u, rad_u, is_ridge, is_under, jit, palette=palette)

    c_root_up = _foliage_vcol(tier_u, 0.18, False, False, jit, palette=palette)
    c_root_un = _foliage_vcol(tier_u, 0.16, False, True, jit, palette=palette)
    c_tip_up = _foliage_vcol(tier_u, 0.96, True, False, jit, palette=palette)

    n = 5
    # 1) Root cap cone -> ring_mid (5 tris)
    for i in range(n):
        j = (i + 1) % n
        u0, u1 = i / n, (i + 1) / n
        va, vb, vc = v_root, ring_mid[j], ring_mid[i]
        fc = (va.co + vb.co + vc.co) / 3.0
        out = fc - lerp(0.0, 1.0, 0.5) * (p_mid - p_root) - p_root
        is_un = (i == 2)
        c_r = c_root_un if is_un else c_root_up
        _add_face_outward(
            bm,
            (va, vb, vc),
            out,
            1,
            uv_layer,
            col_layer,
            (((u0 + u1) * 0.5, v_lo), (u1, v_m), (u0, v_m)),
            (c_r, vcol(j, 0.48), vcol(i, 0.48)),
        )

    # 2) Mid -> outer shoulder (5 quads = 10 tris)
    p_seg_mid = (p_mid + p_out) * 0.5
    for i in range(n):
        j = (i + 1) % n
        u0, u1 = i / n, (i + 1) / n
        va, vb, vc, vd = ring_mid[i], ring_mid[j], ring_out[j], ring_out[i]
        fc = (va.co + vb.co + vc.co + vd.co) * 0.25
        _add_face_outward(
            bm,
            (va, vb, vc, vd),
            fc - p_seg_mid,
            1,
            uv_layer,
            col_layer,
            ((u0, v_m), (u1, v_m), (u1, v_o), (u0, v_o)),
            (vcol(i, 0.48), vcol(j, 0.48), vcol(j, 0.80), vcol(i, 0.80)),
        )

    # 3) Outer shoulder -> tip (5 tris)
    p_tip_ref = (p_out + p_tip) * 0.5
    for i in range(n):
        j = (i + 1) % n
        u0, u1 = i / n, (i + 1) / n
        va, vb, vc = ring_out[i], ring_out[j], v_tip
        fc = (va.co + vb.co + vc.co) / 3.0
        _add_face_outward(
            bm,
            (va, vb, vc),
            fc - p_tip_ref,
            1,
            uv_layer,
            col_layer,
            ((u0, v_o), (u1, v_o), ((u0 + u1) * 0.5, v_hi)),
            (vcol(i, 0.80), vcol(j, 0.80), c_tip_up),
        )


# ---------------------------------------------------------------------------
# 5 Distinct Conifer Archetypes (~7.0 - 11.0 m, ~380 - 680 tris each)
# ---------------------------------------------------------------------------

PINE_SPECS = [
    # 1. pp_pine_1: Tall narrow alpine spruce (~9.1 m above ground, -2.20 m buried root)
    dict(
        id="pp_pine_1",
        seed=101,
        height=9.10,
        root_depth=2.20,
        trunk_top_frac=0.80,
        base_r=0.23,
        top_r=0.05,
        lean=(0.14, 0.05),
        curve=(-0.09, 0.06),
        canopy_start=0.17,
        max_radius=1.82,
        n_tiers=7,
        base_lobes=6,
        top_lobes=5,
        notch_ratio=0.70,
        droop_ratio=0.22,
        stub_count=0,
        stub_z_range=(0.10, 0.16),
    ),
    # 2. pp_pine_2: Broad full valley pine (~8.2 m above ground, -2.20 m buried root)
    dict(
        id="pp_pine_2",
        seed=207,
        height=8.20,
        root_depth=2.20,
        trunk_top_frac=0.80,
        base_r=0.26,
        top_r=0.05,
        lean=(-0.16, 0.07),
        curve=(0.12, -0.05),
        canopy_start=0.18,
        max_radius=2.50,
        n_tiers=6,
        base_lobes=7,
        top_lobes=6,
        notch_ratio=0.69,
        droop_ratio=0.22,
        stub_count=0,
        stub_z_range=(0.09, 0.14),
    ),
    # 3. pp_pine_3: Slim high-trunk mountain pine (~8.8 m above ground, -2.20 m buried root + 2 stubs)
    dict(
        id="pp_pine_3",
        seed=313,
        height=8.80,
        root_depth=2.20,
        trunk_top_frac=0.82,
        base_r=0.22,
        top_r=0.05,
        lean=(0.24, -0.10),
        curve=(-0.16, 0.11),
        canopy_start=0.38,
        max_radius=1.95,
        n_tiers=5,
        base_lobes=6,
        top_lobes=5,
        notch_ratio=0.68,
        droop_ratio=0.20,
        stub_count=2,
        stub_z_range=(0.18, 0.31),
    ),
    # 4. pp_pine_4: Towering hero alpine pine (~10.9 m above ground, -2.60 m buried root)
    dict(
        id="pp_pine_4",
        seed=419,
        height=10.90,
        root_depth=2.60,
        trunk_top_frac=0.84,
        base_r=0.32,
        top_r=0.06,
        lean=(0.12, -0.06),
        curve=(-0.09, 0.07),
        canopy_start=0.18,
        max_radius=2.66,
        n_tiers=9,
        base_lobes=7,
        top_lobes=5,
        notch_ratio=0.70,
        droop_ratio=0.22,
        stub_count=0,
        stub_z_range=(0.10, 0.15),
    ),
    # 5. pp_pine_5: Compact young pine (~7.1 m above ground, -1.80 m buried root)
    dict(
        id="pp_pine_5",
        seed=523,
        height=7.10,
        root_depth=1.80,
        trunk_top_frac=0.78,
        base_r=0.22,
        top_r=0.045,
        lean=(-0.22, -0.08),
        curve=(0.15, 0.08),
        canopy_start=0.18,
        max_radius=2.02,
        n_tiers=5,
        base_lobes=6,
        top_lobes=5,
        notch_ratio=0.70,
        droop_ratio=0.21,
        stub_count=0,
        stub_z_range=(0.09, 0.14),
    ),
    # 6. pp_pine_6: Wind-Sculpted Timberline Flag Pine (~8.6 m above ground, -2.30 m buried root)
    dict(
        id="pp_pine_6",
        archetype="flag_pine",
        seed=631,
        height=8.60,
        root_depth=2.30,
        base_r=0.26,
        top_r=0.055,
        palette="blue_spruce",
    ),
    # 7. pp_pine_7: Golden Alpine Larch (~9.4 m above ground, -2.30 m buried root)
    dict(
        id="pp_pine_7",
        archetype="alpine_larch",
        seed=739,
        height=9.40,
        root_depth=2.30,
        base_r=0.23,
        top_r=0.045,
        palette="golden_larch",
    ),
    # 8. pp_pine_8: Twin-Trunk Old-Growth Mountain Fir (~11.8 m above ground, -2.60 m buried root)
    dict(
        id="pp_pine_8",
        archetype="twin_fir",
        seed=853,
        height=11.80,
        root_depth=2.60,
        base_r=0.42,
        top_r=0.055,
        palette="emerald_fir",
    ),
]


def _build_flag_pine(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    spec: dict,
) -> None:
    """Build pp_pine_6: gnarled S-curved wind-sculpted timberline flag pine."""
    seed = spec["seed"]
    height = spec["height"]
    root_depth = spec["root_depth"]
    base_r = spec["base_r"]
    top_r = spec["top_r"]
    palette = spec["palette"]
    uv_v = (0.06, 0.78)
    bark_tint = (0.95, 0.94, 0.97)  # slightly wind-bleached cool alpine timberline bark

    def flag_spine(t: float) -> Vector:
        # Sweeping S-curved wind-sculpted trunk bracing against -X wind, flagging toward +X
        x = 1.12 * (t ** 1.28) - 0.36 * math.sin(t * math.pi * 1.65)
        y = 0.22 * math.sin(t * math.pi * 1.35) - 0.10 * (t ** 1.45)
        return Vector((x, y, height * t))

    ts = [0.0, 0.07, 0.16, 0.27, 0.39, 0.52, 0.65, 0.76, 0.86]
    stations = [
        (flag_spine(t), lerp(base_r, top_r, (t / 0.86) ** 0.88))
        for t in ts
    ]
    _add_fluted_trunk_spine(
        bm,
        uv_layer,
        col_layer,
        stations=stations,
        sides=8,
        seed=seed,
        canopy_start_z=height * 0.35,
        root_depth=root_depth,
        base_r_for_uv=base_r,
        add_buried_roots=True,
        add_top_cap=True,
        lobe_strength=1.08,
        bark_tint=bark_tint,
    )

    # 4 crooked exposed lower deadwood stubs (mostly windward -X and flanks, all clearly visible)
    stub_defs = [
        (0.12, math.radians(164.0), 1.04, 0.18, 0.38),
        (0.19, math.radians(-136.0), 0.90, 0.12, 0.34),
        (0.26, math.radians(130.0), 0.88, 0.20, 0.36),
        (0.32, math.radians(-174.0), 0.92, 0.16, 0.40),
    ]
    for si, (st, yaw, length, pitch, kink) in enumerate(stub_defs):
        p = flag_spine(st)
        r0 = lerp(base_r, top_r, st) * 0.54
        _add_gnarled_stub(
            bm,
            uv_layer,
            col_layer,
            origin=p,
            yaw=yaw,
            length=length,
            r0=r0,
            seed=seed + si * 23.7,
            pitch_z=pitch,
            kink_yaw=kink,
            bark_tint=bark_tint,
        )

    # 5 dramatic asymmetric wind-flagged scalloped conifer bough tiers
    n_tiers = 5
    canopy_start = 0.35
    top_rim_frac = 0.84
    tier_dt = (top_rim_frac - canopy_start) / (n_tiers - 1)
    max_r = 2.18
    tier_lobes = [8, 8, 7, 7, 6]
    # Organic stepped windward/leeward profile so the windward silhouette breaks into gnarled steps
    tier_env_scale = [1.06, 0.90, 0.84, 0.56, 0.31]
    tier_wind_mags = [0.54, 0.42, 0.50, 0.38, 0.24]

    for ti in range(n_tiers):
        u_tier = ti / (n_tiers - 1)
        is_apex = ti == (n_tiers - 1)
        t_rim = lerp(canopy_start, top_rim_frac, u_tier ** 0.94)
        # Slightly airier vertical gap between tiers so stepped wind-flag shelves read clearly
        t_top = 1.0 if is_apex else min(top_rim_frac + 0.04, t_rim + tier_dt * 1.12)
        t_mid = lerp(t_rim, t_top, 0.46)

        r_rim = max_r * tier_env_scale[ti]
        r_top = 0.0 if is_apex else r_rim * 0.24
        r_mid = lerp(r_rim, r_top, 0.52)

        c_top = flag_spine(t_top)
        c_mid = flag_spine(t_mid)
        c_rim = flag_spine(t_rim)
        droop_m = r_rim * 0.25 * lerp(1.10, 0.72, u_tier)
        notch_lift_m = droop_m * 0.48
        wind_vec = (tier_wind_mags[ti], 0.08 * math.sin(ti * 1.9 + 0.4))

        _add_solid_tier(
            bm,
            uv_layer,
            col_layer,
            center_top=c_top,
            center_mid=c_mid,
            center_rim=c_rim,
            r_top=r_top,
            r_mid=r_mid,
            r_rim=r_rim,
            n_lobes=tier_lobes[ti],
            yaw_offset=ti * GOLDEN_ANGLE + 0.25,
            notch_ratio=0.64,
            droop_m=droop_m,
            notch_lift_m=notch_lift_m,
            tier_u=u_tier,
            is_apex=is_apex,
            seed=seed + ti * 41.3,
            palette=palette,
            wind_vec=wind_vec,
            uv_v_range=uv_v,
        )

        # Broad sculpted leeward cantilevered bough shelves on tiers 0..3 (12 total; clean apex)
        if not is_apex:
            sub_yaws = [-0.62, -0.08, 0.48]
            for bi, rel_yaw in enumerate(sub_yaws):
                yaw = rel_yaw + (hash1(seed + ti * 19.0 + bi * 7.1, 3.3) - 0.5) * 0.22
                anchor = c_mid + Vector((
                    wind_vec[0] * r_mid * 0.30 + math.cos(yaw) * r_rim * 0.28,
                    wind_vec[1] * r_mid * 0.30 + math.sin(yaw) * r_rim * 0.28,
                    -droop_m * 0.14,
                ))
                b_len = r_rim * lerp(1.06, 0.90, u_tier) * (0.92 + 0.18 * hash1(seed + ti * 11 + bi, 5.7))
                half_w = max(0.32, r_rim * 0.36)
                thick = max(0.22, r_rim * 0.22)
                mid_dz = -droop_m * 0.24
                tip_dz = -droop_m * 0.80
                _add_sub_bough(
                    bm,
                    uv_layer,
                    col_layer,
                    root_pos=anchor,
                    yaw=yaw,
                    length=b_len,
                    half_w=half_w,
                    thick=thick,
                    mid_dz=mid_dz,
                    tip_dz=tip_dz,
                    tier_u=u_tier,
                    seed=seed + ti * 31.1 + bi * 13.7,
                    palette=palette,
                    uv_v_range=uv_v,
                )


def _build_alpine_larch(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    spec: dict,
) -> None:
    """Build pp_pine_7: tall graceful golden alpine larch with upswept airy boughs."""
    seed = spec["seed"]
    height = spec["height"]
    root_depth = spec["root_depth"]
    base_r = spec["base_r"]
    top_r = spec["top_r"]
    palette = spec["palette"]
    # Sample warmer sunlit half of pine_foliage.png so golden-ochre COLOR_0 pops cleanly
    uv_v = (0.60, 0.99)
    # Keep bark slightly muted so overall glTF srgb_luma stays strictly in [0.20..0.78]
    bark_tint = (0.91, 0.86, 0.80)

    def larch_spine(t: float) -> Vector:
        x = 0.16 * (t ** 1.35) + 0.11 * math.sin(t * math.pi)
        y = -0.09 * (t ** 1.30) + 0.08 * math.sin(t * math.pi * 1.3)
        return Vector((x, y, height * t))

    ts = [0.0, 0.07, 0.16, 0.28, 0.42, 0.56, 0.70, 0.80, 0.87]
    stations = [
        (larch_spine(t), lerp(base_r, top_r, (t / 0.87) ** 0.86))
        for t in ts
    ]
    _add_fluted_trunk_spine(
        bm,
        uv_layer,
        col_layer,
        stations=stations,
        sides=8,
        seed=seed,
        canopy_start_z=height * 0.22,
        root_depth=root_depth,
        base_r_for_uv=base_r,
        add_buried_roots=True,
        add_top_cap=True,
        lobe_strength=0.96,
        bark_tint=bark_tint,
    )

    # 2 fine lower dry larch stubs below the airy golden crown
    for si, (st, yaw, length) in enumerate([(0.13, 0.65, 0.68), (0.19, -2.15, 0.60)]):
        p = larch_spine(st)
        r0 = lerp(base_r, top_r, st) * 0.46
        _add_gnarled_stub(
            bm,
            uv_layer,
            col_layer,
            origin=p,
            yaw=yaw,
            length=length,
            r0=r0,
            seed=seed + si * 29.1,
            pitch_z=0.14,
            kink_yaw=0.22,
            bark_tint=bark_tint,
        )

    # 7 airy, slightly upswept-at-the-tips scalloped tiered boughs
    n_tiers = 7
    canopy_start = 0.22
    top_rim_frac = 0.86
    tier_dt = (top_rim_frac - canopy_start) / (n_tiers - 1)
    max_r = 2.34
    tier_lobes = [8, 8, 7, 7, 7, 6, 5]

    for ti in range(n_tiers):
        u_tier = ti / (n_tiers - 1)
        is_apex = ti == (n_tiers - 1)
        t_rim = lerp(canopy_start, top_rim_frac, u_tier ** 0.96)
        # Airier tier spacing (less heavy skirt overlap) for authentic graceful alpine larch look
        t_top = 1.0 if is_apex else min(top_rim_frac + 0.04, t_rim + tier_dt * 1.05)
        t_mid = lerp(t_rim, t_top, 0.46)

        # Slender graceful larch taper: slightly fuller lower-mid belly, delicate spire
        env = (1.0 - 0.75 * (u_tier ** 0.90)) * (1.0 + 0.08 * math.sin(u_tier * math.pi))
        if is_apex:
            env = 0.25
        step_wave = 1.0 + 0.05 * math.sin(ti * 2.1 + 1.4)
        r_rim = max_r * env * step_wave
        r_top = 0.0 if is_apex else r_rim * 0.22
        r_mid = lerp(r_rim, r_top, 0.56)

        c_top = larch_spine(t_top)
        c_mid = larch_spine(t_mid)
        c_rim = larch_spine(t_rim)
        droop_m = r_rim * 0.18 * lerp(1.05, 0.70, u_tier)
        upsweep_m = r_rim * 0.14 * lerp(1.0, 0.55, u_tier)
        notch_lift_m = droop_m * 0.40

        _add_solid_tier(
            bm,
            uv_layer,
            col_layer,
            center_top=c_top,
            center_mid=c_mid,
            center_rim=c_rim,
            r_top=r_top,
            r_mid=r_mid,
            r_rim=r_rim,
            n_lobes=tier_lobes[ti],
            yaw_offset=ti * GOLDEN_ANGLE + 0.55,
            notch_ratio=0.66,
            droop_m=droop_m,
            notch_lift_m=notch_lift_m,
            tier_u=u_tier,
            is_apex=is_apex,
            seed=seed + ti * 37.9,
            palette=palette,
            upsweep_m=upsweep_m,
            uv_v_range=uv_v,
        )

        # Broad graceful upswept secondary larch bough fans on lower & mid tiers (12 total; crisp clean spire)
        if ti <= 4:
            n_sub = 3 if ti <= 1 else 2
            for bi in range(n_sub):
                yaw = ti * GOLDEN_ANGLE + (bi / n_sub) * math.tau + 0.35 + (hash1(seed + ti * 13 + bi, 2.7) - 0.5) * 0.38
                anchor = c_mid + Vector((
                    math.cos(yaw) * r_rim * 0.28,
                    math.sin(yaw) * r_rim * 0.28,
                    -droop_m * 0.32,
                ))
                b_len = r_rim * lerp(0.84, 0.72, u_tier) * (0.92 + 0.16 * hash1(seed + ti * 17 + bi, 6.1))
                half_w = max(0.28, r_rim * 0.34)
                thick = max(0.16, r_rim * 0.18)
                # Graceful concave larch scoop: dip mid-bough softly, sweep outer tip gently up
                mid_dz = -droop_m * 0.42
                tip_dz = upsweep_m * 0.52 - droop_m * 0.18
                _add_sub_bough(
                    bm,
                    uv_layer,
                    col_layer,
                    root_pos=anchor,
                    yaw=yaw,
                    length=b_len,
                    half_w=half_w,
                    thick=thick,
                    mid_dz=mid_dz,
                    tip_dz=tip_dz,
                    tier_u=u_tier,
                    seed=seed + ti * 43.3 + bi * 17.9,
                    palette=palette,
                    uv_v_range=uv_v,
                )


def _build_twin_fir(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    spec: dict,
) -> None:
    """Build pp_pine_8: monumental twin-trunk old-growth mountain fir (11.8 m & 8.2 m)."""
    seed = spec["seed"]
    height = spec["height"]
    root_depth = spec["root_depth"]
    base_r = spec["base_r"]
    palette = spec["palette"]
    uv_v = (0.04, 0.72)
    bark_tint = (0.94, 0.92, 0.90)

    # 1. Massive buttressed shared lower trunk (Z = -2.60 .. +1.68 m) tapering cleanly into the twin crotch
    base_stations = [
        (Vector((0.0, 0.0, 0.0)), base_r),
        (Vector((0.0, 0.0, 0.55)), base_r * 0.88),
        (Vector((0.01, -0.01, 1.15)), base_r * 0.76),
        (Vector((0.01, -0.01, 1.66)), base_r * 0.60),
    ]
    _add_fluted_trunk_spine(
        bm,
        uv_layer,
        col_layer,
        stations=base_stations,
        sides=8,
        seed=seed,
        canopy_start_z=2.55,
        root_depth=root_depth,
        base_r_for_uv=base_r,
        add_buried_roots=True,
        add_top_cap=True,
        lobe_strength=1.16,
        base_oval_x=1.22,
        bark_tint=bark_tint,
    )

    # 2. Primary towering leader (Z = 1.28 .. 11.80 m, trunk to 10.45 m)
    def primary_spine(t: float) -> Vector:
        # t in [0, 1] maps Z from 1.28 m to 11.80 m
        z = lerp(1.28, height, t)
        x = -0.14 - 0.44 * math.sin(t * math.pi * 0.90) - 0.24 * (t ** 1.2)
        y = 0.04 + 0.14 * math.sin(t * math.pi * 1.1)
        return Vector((x, y, z))

    p_ts = [0.0, 0.14, 0.30, 0.48, 0.66, 0.80, 0.88]
    p_stations = [
        (primary_spine(t), lerp(0.28, 0.055, (t / 0.88) ** 0.86))
        for t in p_ts
    ]
    _add_fluted_trunk_spine(
        bm,
        uv_layer,
        col_layer,
        stations=p_stations,
        sides=7,
        seed=seed + 11,
        canopy_start_z=2.65,
        root_depth=root_depth,
        base_r_for_uv=base_r,
        add_buried_roots=False,
        add_top_cap=True,
        lobe_strength=0.40,
        bark_tint=bark_tint,
    )

    # 3. Sweeping co-dominant secondary trunk (Z = 1.28 .. 8.20 m, trunk to 7.15 m)
    sec_height = 8.20

    def secondary_spine(t: float) -> Vector:
        # Sweeps gracefully outward toward +X/-Y then curves upright into a lush second spire
        z = lerp(1.28, sec_height, t)
        sweep = math.sin(min(1.0, t * 1.25) * (math.pi * 0.5))
        x = 0.16 + 1.32 * (sweep ** 1.05) + 0.18 * (t ** 1.5)
        y = -0.04 - 0.28 * sweep + 0.06 * math.sin(t * math.pi)
        return Vector((x, y, z))

    s_ts = [0.0, 0.18, 0.38, 0.58, 0.76, 0.86]
    s_stations = [
        (secondary_spine(t), lerp(0.23, 0.048, (t / 0.86) ** 0.85))
        for t in s_ts
    ]
    _add_fluted_trunk_spine(
        bm,
        uv_layer,
        col_layer,
        stations=s_stations,
        sides=6,
        seed=seed + 23,
        canopy_start_z=2.45,
        root_depth=root_depth,
        base_r_for_uv=base_r,
        add_buried_roots=False,
        add_top_cap=True,
        lobe_strength=0.30,
        bark_tint=bark_tint,
    )

    # 4. 2 gnarled lower old-growth deadwood stubs on the heavy lower trunk/fork
    _add_gnarled_stub(
        bm,
        uv_layer,
        col_layer,
        origin=Vector((-0.24, 0.14, 1.52)),
        yaw=math.radians(150.0),
        length=0.84,
        r0=0.11,
        seed=seed + 41.0,
        pitch_z=0.06,
        kink_yaw=0.28,
        bark_tint=bark_tint,
    )
    _add_gnarled_stub(
        bm,
        uv_layer,
        col_layer,
        origin=secondary_spine(0.16),
        yaw=math.radians(-42.0),
        length=0.72,
        r0=0.095,
        seed=seed + 53.0,
        pitch_z=0.10,
        kink_yaw=0.26,
        bark_tint=bark_tint,
    )

    # 5. Primary leader lush scalloped bough tiers (7 tiers, Z = 2.65 .. 11.80 m)
    p_tiers = 7
    p_start = 0.13
    p_top_rim = 0.86
    p_dt = (p_top_rim - p_start) / (p_tiers - 1)
    p_max_r = 2.58
    p_lobes = [7, 7, 7, 6, 6, 6, 5]

    for ti in range(p_tiers):
        u_tier = ti / (p_tiers - 1)
        is_apex = ti == (p_tiers - 1)
        t_rim = lerp(p_start, p_top_rim, u_tier ** 0.96)
        t_top = 1.0 if is_apex else min(p_top_rim + 0.04, t_rim + p_dt * 1.24)
        t_mid = lerp(t_rim, t_top, 0.48)

        env = 1.0 - 0.74 * (u_tier ** 0.90)
        if is_apex:
            env = 0.25
        r_rim = p_max_r * env * (1.0 + 0.045 * math.sin(ti * 2.2 + 0.9))
        r_top = 0.0 if is_apex else r_rim * 0.26
        r_mid = lerp(r_rim, r_top, 0.54)

        c_top = primary_spine(t_top)
        c_mid = primary_spine(t_mid)
        c_rim = primary_spine(t_rim)
        droop_m = r_rim * 0.23 * lerp(1.10, 0.72, u_tier)
        notch_lift_m = droop_m * 0.46

        _add_solid_tier(
            bm,
            uv_layer,
            col_layer,
            center_top=c_top,
            center_mid=c_mid,
            center_rim=c_rim,
            r_top=r_top,
            r_mid=r_mid,
            r_rim=r_rim,
            n_lobes=p_lobes[ti],
            yaw_offset=ti * GOLDEN_ANGLE + 0.20,
            notch_ratio=0.69,
            droop_m=droop_m,
            notch_lift_m=notch_lift_m,
            tier_u=u_tier,
            is_apex=is_apex,
            seed=seed + ti * 39.7,
            palette=palette,
            uv_v_range=uv_v,
        )

        # 4 broad cascading lower-skirt sub-boughs on the monumental primary base tiers (0..1)
        if ti < 2:
            sub_yaws = [math.radians(155.0 + ti * 46.0), math.radians(-128.0 + ti * 44.0)]
            for bi, yaw in enumerate(sub_yaws):
                anchor = c_mid + Vector((math.cos(yaw) * r_rim * 0.30, math.sin(yaw) * r_rim * 0.30, -droop_m * 0.14))
                _add_sub_bough(
                    bm,
                    uv_layer,
                    col_layer,
                    root_pos=anchor,
                    yaw=yaw,
                    length=r_rim * 0.86,
                    half_w=max(0.36, r_rim * 0.34),
                    thick=max(0.24, r_rim * 0.22),
                    mid_dz=-droop_m * 0.26,
                    tip_dz=-droop_m * 0.88,
                    tier_u=u_tier,
                    seed=seed + ti * 51.3 + bi * 19.1,
                    palette=palette,
                    uv_v_range=uv_v,
                )

    # 6. Co-dominant secondary leader lush scalloped bough tiers (5 tiers, Z = 2.45 .. 8.20 m)
    s_tiers = 5
    s_start = 0.16
    s_top_rim = 0.84
    s_dt = (s_top_rim - s_start) / (s_tiers - 1)
    s_max_r = 1.88
    s_lobes = [6, 6, 6, 5, 5]

    for ti in range(s_tiers):
        u_tier = ti / (s_tiers - 1)
        is_apex = ti == (s_tiers - 1)
        t_rim = lerp(s_start, s_top_rim, u_tier ** 0.95)
        t_top = 1.0 if is_apex else min(s_top_rim + 0.05, t_rim + s_dt * 1.24)
        t_mid = lerp(t_rim, t_top, 0.48)

        env = 1.0 - 0.70 * (u_tier ** 0.90)
        if is_apex:
            env = 0.28
        r_rim = s_max_r * env * (1.0 + 0.05 * math.sin(ti * 2.5 + 1.1))
        r_top = 0.0 if is_apex else r_rim * 0.26
        r_mid = lerp(r_rim, r_top, 0.54)

        c_top = secondary_spine(t_top)
        c_mid = secondary_spine(t_mid)
        c_rim = secondary_spine(t_rim)
        droop_m = r_rim * 0.23 * lerp(1.06, 0.74, u_tier)
        notch_lift_m = droop_m * 0.46

        _add_solid_tier(
            bm,
            uv_layer,
            col_layer,
            center_top=c_top,
            center_mid=c_mid,
            center_rim=c_rim,
            r_top=r_top,
            r_mid=r_mid,
            r_rim=r_rim,
            n_lobes=s_lobes[ti],
            yaw_offset=ti * GOLDEN_ANGLE + 1.15,
            notch_ratio=0.69,
            droop_m=droop_m,
            notch_lift_m=notch_lift_m,
            tier_u=u_tier * 0.86,
            is_apex=is_apex,
            seed=seed + 200 + ti * 41.3,
            palette=palette,
            # Gentle outward reach away from the primary leader so both crowns read distinctly
            wind_vec=(0.16, -0.05),
            uv_v_range=uv_v,
        )

        # 2 broad cascading lower sub-boughs sweeping off the outer flank of the co-dominant crown
        if ti == 0:
            for bi, yaw in enumerate([math.radians(-38.0), math.radians(28.0)]):
                anchor = c_mid + Vector((math.cos(yaw) * r_rim * 0.30, math.sin(yaw) * r_rim * 0.30, -droop_m * 0.14))
                _add_sub_bough(
                    bm,
                    uv_layer,
                    col_layer,
                    root_pos=anchor,
                    yaw=yaw,
                    length=r_rim * 0.84,
                    half_w=max(0.32, r_rim * 0.34),
                    thick=max(0.22, r_rim * 0.22),
                    mid_dz=-droop_m * 0.24,
                    tip_dz=-droop_m * 0.82,
                    tier_u=u_tier * 0.86,
                    seed=seed + 260 + ti * 37.1 + bi * 13.7,
                    palette=palette,
                    uv_v_range=uv_v,
                )


def build_pine(
    spec: dict,
    bark_mat: bpy.types.Material,
    foliage_mat: bpy.types.Material,
) -> bpy.types.Object:
    """Build one opaque solid-mesh tiered conifer with ground collar at Z = 0 and buried roots."""
    mesh = bpy.data.meshes.new(spec["id"])
    obj = bpy.data.objects.new(spec["id"], mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(bark_mat)
    obj.data.materials.append(foliage_mat)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    archetype = spec.get("archetype", "standard")
    height = spec["height"]
    root_depth = spec["root_depth"]

    if archetype == "flag_pine":
        _build_flag_pine(bm, uv_layer, col_layer, spec)
    elif archetype == "alpine_larch":
        _build_alpine_larch(bm, uv_layer, col_layer, spec)
    elif archetype == "twin_fir":
        _build_twin_fir(bm, uv_layer, col_layer, spec)
    else:
        seed = spec["seed"]
        lean = spec["lean"]
        curve = spec["curve"]
        canopy_start = spec["canopy_start"]

        # 1. Sturdy flat-shaded tapered trunk with 5-lobe root flare at Z = 0 and buried roots
        _add_trunk(
            bm,
            uv_layer,
            col_layer,
            height=height,
            trunk_top_frac=spec["trunk_top_frac"],
            base_r=spec["base_r"],
            top_r=spec["top_r"],
            lean=lean,
            curve=curve,
            canopy_start_frac=canopy_start,
            seed=seed,
            root_depth=root_depth,
        )

        # 2. Optional bold faceted branch stubs (for high-trunk mountain pine silhouette)
        stub_n = spec["stub_count"]
        sz0, sz1 = spec["stub_z_range"]
        for si in range(stub_n):
            f = (si + 0.45) / max(stub_n, 1)
            t = lerp(sz0, sz1, f)
            p = _spine_point(t, height, lean[0], lean[1], curve[0], curve[1])
            yaw = si * GOLDEN_ANGLE + hash1(si, seed + 61.0) * 1.4
            stub_len = lerp(0.55, 0.80, f) * (0.90 + 0.20 * hash1(si, seed + 71.0))
            r0 = lerp(spec["base_r"], spec["top_r"], t) * 0.50
            _add_branch_stub(bm, uv_layer, col_layer, p, yaw, stub_len, r0, seed + si * 19.3)

        # 3. Stacked solid-mesh scalloped conifer tiers overlapping up to a closed apex spire
        n_tiers = spec["n_tiers"]
        max_r = spec["max_radius"]
        droop_ratio = spec["droop_ratio"]
        notch_ratio = spec["notch_ratio"]
        # Keep top apex spire compact (~14-16% of tree height) so the silhouette tapers evenly
        top_rim_frac = lerp(0.83, 0.86, smoothstep(5.0, 9.0, float(n_tiers)))

        tier_dt = (top_rim_frac - canopy_start) / max(n_tiers - 1, 1)

        for ti in range(n_tiers):
            u_tier = ti / max(n_tiers - 1, 1)
            is_apex = ti == (n_tiers - 1)

            t_rim = lerp(canopy_start, top_rim_frac, u_tier ** 0.96)
            if is_apex:
                t_top = 1.0
            else:
                # Tuck upper collar cleanly inside the wide lower belly of the tier above
                # so the penultimate collar never pokes through the narrow apex spire.
                t_top = min(top_rim_frac + (1.0 - top_rim_frac) * 0.28, t_rim + tier_dt * 1.22)
            t_mid = lerp(t_rim, t_top, 0.48)

            # Taper envelope: full broad lower skirt, slight organic step variation, crisp apex spire
            env = 1.0 - 0.74 * (u_tier ** 0.92)
            if ti == 0:
                env *= 1.02
            elif is_apex:
                env = 0.27
            step_wave = 1.0 + 0.045 * math.sin(ti * 2.1 + hash1(seed, 4.7) * 4.0)
            r_rim = max_r * env * step_wave
            # Concave bell profile: mid-shoulder sits slightly inside linear cone so the skirt flares gracefully
            r_top = 0.0 if is_apex else r_rim * 0.26
            r_mid = lerp(r_rim, r_top, 0.54)

            n_lobes = int(round(lerp(spec["base_lobes"], spec["top_lobes"], u_tier)))
            yaw_offset = ti * GOLDEN_ANGLE + hash1(seed, ti * 13.7 + 1.9) * 0.45

            c_top = _spine_point(t_top, height, lean[0], lean[1], curve[0], curve[1])
            c_mid = _spine_point(t_mid, height, lean[0], lean[1], curve[0], curve[1])
            c_rim = _spine_point(t_rim, height, lean[0], lean[1], curve[0], curve[1])

            droop_m = r_rim * droop_ratio * lerp(1.08, 0.72, u_tier)
            notch_lift_m = droop_m * 0.48

            _add_solid_tier(
                bm,
                uv_layer,
                col_layer,
                center_top=c_top,
                center_mid=c_mid,
                center_rim=c_rim,
                r_top=r_top,
                r_mid=r_mid,
                r_rim=r_rim,
                n_lobes=n_lobes,
                yaw_offset=yaw_offset,
                notch_ratio=notch_ratio,
                droop_m=droop_m,
                notch_lift_m=notch_lift_m,
                tier_u=u_tier,
                is_apex=is_apex,
                seed=seed + ti * 43.1,
            )

    # Triangulate cleanly; keep Z = 0 at the ground collar with buried root at -root_depth
    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY")
    z_min = min(v.co.z for v in bm.verts)
    z_max = max(v.co.z for v in bm.verts)
    if abs(z_min + root_depth) > 1e-4:
        raise RuntimeError(f"{spec['id']}: expected z_min={-root_depth:.3f}, got {z_min:.4f}")
    if abs(z_max - height) > 1e-4:
        raise RuntimeError(f"{spec['id']}: expected z_max={height:.3f}, got {z_max:.4f}")

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    return obj


# ---------------------------------------------------------------------------
# Materials (100% OPAQUE single-sided matte: Bark_Pine + Leaves_Pine)
# ---------------------------------------------------------------------------


def make_materials(
    bark_path: str,
    foliage_path: str,
) -> tuple[bpy.types.Material, bpy.types.Material]:
    def _build_opaque_mat(name: str, tex_path: str) -> bpy.types.Material:
        mat = bpy.data.materials.new(name=name)
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        nodes.clear()
        out = nodes.new(type="ShaderNodeOutputMaterial")
        bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
        tex = nodes.new(type="ShaderNodeTexImage")
        tex.image = bpy.data.images.load(tex_path, check_existing=True)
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

    # Leaves_Pine name triggers Godot's LAMBERT_WRAP foliage pass while staying OPAQUE!
    return _build_opaque_mat("Bark_Pine", bark_path), _build_opaque_mat("Leaves_Pine", foliage_path)


# ---------------------------------------------------------------------------
# Export + glTF verification (bounds, COLOR_0, absence of COLOR_1, outward normals)
# ---------------------------------------------------------------------------


def export_pine(obj: bpy.types.Object, spec: dict) -> dict:
    pine_id = spec["id"]
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{pine_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.hide_viewport = False
    obj.hide_render = False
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
        raise RuntimeError(f"glTF export failed for {pine_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        name_l = (img.get("name", "") + " " + old).lower()
        tex_name = BARK_TEX_NAME if "bark" in name_l else FOLIAGE_TEX_NAME
        img["uri"] = f"../textures/{tex_name}"
        img["name"] = tex_name
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    for mat in doc.get("materials", []):
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    return inspect_gltf(
        path,
        expected_min_y=-spec["root_depth"],
        expected_max_y=spec["height"],
        archetype=spec.get("archetype", "standard"),
    )


def _read_vec3_accessor(doc: dict, blob: bytes, acc_idx: int) -> list[tuple[float, float, float]]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 12)
    out = []
    for i in range(acc["count"]):
        out.append(struct.unpack_from("<3f", blob, start + i * stride))
    return out


def _read_indices_accessor(doc: dict, blob: bytes, acc_idx: int) -> list[int]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    ctype = acc["componentType"]
    if ctype == 5123:
        fmt, step = "<H", 2
    elif ctype == 5125:
        fmt, step = "<I", 4
    elif ctype == 5121:
        fmt, step = "<B", 1
    else:
        raise RuntimeError(f"Unsupported index componentType {ctype}")
    stride = bv.get("byteStride", step)
    return [struct.unpack_from(fmt, blob, start + i * stride)[0] for i in range(acc["count"])]


def inspect_gltf(
    path: str,
    expected_min_y: float,
    expected_max_y: float,
    archetype: str = "standard",
) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    accessors = doc["accessors"]
    views = doc["bufferViews"]
    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    total_tris = 0
    total_verts = 0
    surfaces = []
    c0_min = 1.0
    c0_max = 0.0
    luma_min = 1.0
    luma_max = 0.0
    has_c0 = False
    has_c1 = False
    outward_ok = 0
    outward_total = 0
    bottom_cap_tris = 0

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        if "COLOR_1" in attrs:
            has_c1 = True
        positions = _read_vec3_accessor(doc, blob, attrs["POSITION"])
        normals = _read_vec3_accessor(doc, blob, attrs["NORMAL"])
        indices = _read_indices_accessor(doc, blob, prim["indices"])
        total_verts += len(positions)

        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))

        # Verify exported winding agrees with stored outward normals & bottom cap faces downward
        for t_i in range(0, len(indices), 3):
            ia, ib, ic = indices[t_i], indices[t_i + 1], indices[t_i + 2]
            pa, pb, pc = Vector(positions[ia]), Vector(positions[ib]), Vector(positions[ic])
            geo_n = (pb - pa).cross(pc - pa)
            if geo_n.length < 1e-8:
                continue
            avg_n = (Vector(normals[ia]) + Vector(normals[ib]) + Vector(normals[ic]))
            outward_total += 1
            if geo_n.dot(avg_n) > 0.0:
                outward_ok += 1
            cy = (pa.y + pb.y + pc.y) / 3.0
            if cy <= expected_min_y + 0.01:
                bottom_cap_tris += 1
                if avg_n.normalized().y > -0.95:
                    raise RuntimeError(f"Bottom cap normal not downward on {path}: {avg_n}")

        if "COLOR_0" in attrs:
            has_c0 = True
            cacc = accessors[attrs["COLOR_0"]]
            cbv = views[cacc["bufferView"]]
            cstart = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
            ctype = cacc["componentType"]
            comps = 4 if cacc["type"] == "VEC4" else 3
            if ctype == 5123:  # UNSIGNED_SHORT
                cstride = cbv.get("byteStride", comps * 2)
                for i in range(cacc["count"]):
                    vals = struct.unpack_from(f"<{comps}H", blob, cstart + i * cstride)
                    rgb = (vals[0] / 65535.0, vals[1] / 65535.0, vals[2] / 65535.0)
                    c0_min = min(c0_min, min(rgb))
                    c0_max = max(c0_max, max(rgb))
                    lum = srgb_luma(linear_to_srgb(rgb[0]), linear_to_srgb(rgb[1]), linear_to_srgb(rgb[2]))
                    luma_min = min(luma_min, lum)
                    luma_max = max(luma_max, lum)
            elif ctype == 5126:  # FLOAT
                cstride = cbv.get("byteStride", comps * 4)
                for i in range(cacc["count"]):
                    vals = struct.unpack_from(f"<{comps}f", blob, cstart + i * cstride)
                    rgb = (vals[0], vals[1], vals[2])
                    c0_min = min(c0_min, min(rgb))
                    c0_max = max(c0_max, max(rgb))
                    lum = srgb_luma(linear_to_srgb(rgb[0]), linear_to_srgb(rgb[1]), linear_to_srgb(rgb[2]))
                    luma_min = min(luma_min, lum)
                    luma_max = max(luma_max, lum)
            elif ctype == 5121:  # UNSIGNED_BYTE
                cstride = cbv.get("byteStride", comps)
                for i in range(cacc["count"]):
                    vals = struct.unpack_from(f"<{comps}B", blob, cstart + i * cstride)
                    rgb = (vals[0] / 255.0, vals[1] / 255.0, vals[2] / 255.0)
                    c0_min = min(c0_min, min(rgb))
                    c0_max = max(c0_max, max(rgb))
                    lum = srgb_luma(linear_to_srgb(rgb[0]), linear_to_srgb(rgb[1]), linear_to_srgb(rgb[2]))
                    luma_min = min(luma_min, lum)
                    luma_max = max(luma_max, lum)

        tris = len(indices) // 3
        total_tris += tris
        mat = doc["materials"][prim["material"]]
        surfaces.append(
            dict(
                material=mat["name"],
                triangles=tris,
                transparency="disabled",
                alpha_scissor_threshold=0.0,
                cull_disabled=bool(mat.get("doubleSided", False)),
                vertex_color="COLOR_0" in attrs,
            )
        )

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    materials = [m["name"] for m in doc.get("materials", [])]
    textures = [img["uri"] for img in doc.get("images", [])]
    stats = dict(
        path=os.path.basename(path),
        triangles=total_tris,
        vertices=total_verts,
        height_m=round(size[1], 3),
        footprint_radius_m=round(max_r, 3),
        min_y_m=round(mins[1], 3),
        max_y_m=round(maxs[1], 3),
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_max_m=[round(v, 3) for v in maxs],
        aabb_size_m=size,
        materials=materials,
        textures=textures,
        origin_at_base=False,
        lift_m=0.0,
        c0_min=round(c0_min, 3),
        c0_max=round(c0_max, 3),
        srgb_luma=[round(luma_min, 3), round(luma_max, 3)],
        has_c0=has_c0,
        has_c1=has_c1,
        normals_ok=f"{outward_ok}/{outward_total}",
        bottom_cap_tris=bottom_cap_tris,
        surfaces=surfaces,
    )
    print(
        f"  {stats['path']}: tris={total_tris} verts={total_verts} "
        f"(bark={surfaces[0]['triangles']}, leaves={surfaces[1]['triangles']}) "
        f"size={size} y=[{stats['min_y_m']}..{stats['max_y_m']}] r={stats['footprint_radius_m']}m "
        f"c0=[{stats['c0_min']}..{stats['c0_max']}] srgb_luma={stats['srgb_luma']} "
        f"has_c0={has_c0} has_c1={has_c1} "
        f"normals={stats['normals_ok']} bot_cap={bottom_cap_tris} "
        f"origin_at_base=False lift_m=0.0"
    )
    if not has_c0 or has_c1 or c0_min > 0.95:
        raise RuntimeError(
            f"COLOR_0 verification failed on {path}: c0_min={c0_min}, c0_max={c0_max}, has_c0={has_c0}, has_c1={has_c1}"
        )
    if archetype == "standard":
        if c0_min < 0.18:
            raise RuntimeError(f"COLOR_0 c0_min too dark on {path}: {c0_min}")
    else:
        if luma_min < 0.15 or luma_max > 0.855:
            raise RuntimeError(
                f"COLOR_0 srgb_luma out of [0.15..0.85] on {path}: [{luma_min:.3f}..{luma_max:.3f}]"
            )
    if abs(mins[1] - expected_min_y) > 0.005:
        raise RuntimeError(
            f"Buried root depth failed on {path}: y_min={mins[1]} != {expected_min_y}"
        )
    if abs(maxs[1] - expected_max_y) > 0.005:
        raise RuntimeError(
            f"Above-ground height failed on {path}: y_max={maxs[1]} != {expected_max_y}"
        )
    if bottom_cap_tris < 7:
        raise RuntimeError(f"Missing bottom root cap on {path}: {bottom_cap_tris} tris")
    if outward_ok != outward_total:
        raise RuntimeError(f"Winding/normal mismatch on {path}: {outward_ok}/{outward_total}")
    return stats


# ---------------------------------------------------------------------------
# Preview rendering (lineup + rider's-eye detail in neutral matte alpine daylight)
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return mat


def _setup_preview_scene(out_path: str, res_x: int, res_y: int) -> bpy.types.Scene:
    scene = bpy.context.scene
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 32
    scene.cycles.use_denoising = True

    world = scene.world or bpy.data.worlds.new("PinePreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        # Cool alpine morning sky ambient tint (matches art-direction.md)
        bg.inputs[0].default_value = (0.56, 0.71, 0.84, 1.0)
        bg.inputs[1].default_value = 0.72
    return scene


def _clear_preview_extras() -> None:
    for ob in list(bpy.data.objects):
        if ob.name.startswith("_prev_"):
            bpy.data.objects.remove(ob, do_unlink=True)


def render_previews(pines: list[bpy.types.Object]) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for p in pines:
        p.hide_render = True

    # Alpine meadow matte ground (#5D7A42-ish neutral) + orange 1.8 m reference cylinder
    ground_mat = _make_flat_mat("_prev_ground_mat", (0.36, 0.48, 0.25, 1.0))
    scale_mat = _make_flat_mat("_prev_scale_mat", (0.95, 0.34, 0.08, 1.0))

    # --- 1) Full lineup sheet (all 8 pines + 1.8m orange scale cylinder + shadows) ---
    _clear_preview_extras()
    bpy.ops.mesh.primitive_plane_add(size=240.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_prev_ground"
    ground.data.materials.append(ground_mat)

    spacing = 6.3
    x0 = -spacing * (len(pines) - 1) * 0.5
    for idx, src in enumerate(pines):
        dup = src.copy()
        dup.data = src.data
        dup.name = f"_prev_lineup_{idx}"
        dup.location = (x0 + idx * spacing, 0.0, 0.0)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)

    bpy.ops.mesh.primitive_cylinder_add(radius=0.19, depth=1.8, location=(x0 - 3.0, 0.0, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(scale_mat)

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.0
    sun.data.color = (1.0, 0.95, 0.87)
    sun.rotation_euler = (math.radians(52.0), math.radians(12.0), math.radians(-38.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 36.0
    target = Vector((0.2, 0.0, 5.2))
    cam.location = Vector((0.2, -57.5, 13.5))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_end = 400.0

    scene = _setup_preview_scene(os.path.join(PREVIEW_DIR, "pp_pines_lineup.png"), 1600, 760)
    scene.camera = cam
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"wrote {scene.render.filepath}")

    # --- 2) Hero close-up of the 3 new pines (pp_pine_6, pp_pine_7, pp_pine_8) ---
    _clear_preview_extras()
    bpy.ops.mesh.primitive_plane_add(size=140.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_prev_ground"
    ground.data.materials.append(ground_mat)

    for pos_x, rot_z, src_idx in ((-7.2, 0.12, 5), (0.0, 0.25, 6), (7.2, -0.18, 7)):
        dup = pines[src_idx].copy()
        dup.data = pines[src_idx].data
        dup.name = f"_prev_new_{src_idx}"
        dup.location = (pos_x, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, rot_z)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)

    bpy.ops.mesh.primitive_cylinder_add(radius=0.19, depth=1.8, location=(-10.6, 0.0, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(scale_mat)

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.0
    sun.data.color = (1.0, 0.95, 0.87)
    sun.rotation_euler = (math.radians(54.0), math.radians(10.0), math.radians(-30.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 40.0
    target = Vector((0.2, 0.0, 5.5))
    cam.location = Vector((0.2, -31.5, 6.4))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_end = 250.0

    scene = _setup_preview_scene(os.path.join(PREVIEW_DIR, "pp_pines_new.png"), 1440, 860)
    scene.camera = cam
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"wrote {scene.render.filepath}")

    # --- 3) Buried root & 35-deg alpine slope diagnostic for pp_pine_6..8 (pp_pines_roots.png) ---
    _clear_preview_extras()
    # Translucent Z = 0.0 datum sheet on the right + opaque 35-deg hillside slope on the left
    glass_mat = bpy.data.materials.new(name="_prev_datum_mat")
    gnodes = glass_mat.node_tree.nodes
    glinks = glass_mat.node_tree.links
    gnodes.clear()
    gout = gnodes.new(type="ShaderNodeOutputMaterial")
    gmix = gnodes.new(type="ShaderNodeMixShader")
    gmix.inputs["Fac"].default_value = 0.42
    gtrans = gnodes.new(type="ShaderNodeBsdfTransparent")
    gdiff = gnodes.new(type="ShaderNodeBsdfDiffuse")
    gdiff.inputs["Color"].default_value = (0.36, 0.48, 0.25, 1.0)
    glinks.new(gtrans.outputs["BSDF"], gmix.inputs[1])
    glinks.new(gdiff.outputs["BSDF"], gmix.inputs[2])
    glinks.new(gmix.outputs["Shader"], gout.inputs["Surface"])

    # Left: steep 35-deg alpine hillside slope with pp_pine_6, pp_pine_7, pp_pine_8
    slope_ang = math.radians(35.0)
    slope_cx, slope_cz = -7.6, -1.55
    bpy.ops.mesh.primitive_plane_add(size=20.0, location=(slope_cx, 0.0, slope_cz))
    slope = bpy.context.active_object
    slope.name = "_prev_slope"
    slope.rotation_euler = (0.0, slope_ang, 0.0)
    slope.data.materials.append(ground_mat)

    for pos_x, src_idx in ((-11.6, 7), (-7.0, 6), (-2.8, 5)):
        slope_z = slope_cz - (pos_x - slope_cx) * math.tan(slope_ang)
        dup = pines[src_idx].copy()
        dup.data = pines[src_idx].data
        dup.name = f"_prev_slope_tree_{src_idx}"
        dup.location = (pos_x, 0.0, slope_z)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)

    # Right: translucent Z = 0.0 datum plane showing full buried root collars for pp_pine_6, 7, 8
    bpy.ops.mesh.primitive_plane_add(size=18.0, location=(9.0, 0.0, 0.0))
    datum = bpy.context.active_object
    datum.name = "_prev_datum"
    datum.data.materials.append(glass_mat)

    for pos_x, src_idx in ((3.0, 5), (9.0, 6), (14.4, 7)):
        dup = pines[src_idx].copy()
        dup.data = pines[src_idx].data
        dup.name = f"_prev_xray_tree_{src_idx}"
        dup.location = (pos_x, 0.0, 0.0)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.0
    sun.data.color = (1.0, 0.95, 0.87)
    sun.rotation_euler = (math.radians(52.0), math.radians(8.0), math.radians(-28.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 36.0
    target = Vector((1.2, 0.0, 1.2))
    cam.location = Vector((1.2, -36.5, 3.8))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_end = 250.0

    scene = _setup_preview_scene(os.path.join(PREVIEW_DIR, "pp_pines_roots.png"), 1440, 760)
    scene.camera = cam
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"wrote {scene.render.filepath}")

    _clear_preview_extras()
    for p in pines:
        p.hide_render = False


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    do_export = "--export" in argv
    tex_dir = TEX_DIR if do_export else SCRATCH_TEX_DIR

    clear_scene()
    bark_path = generate_bark_texture(tex_dir)
    foliage_path = generate_foliage_texture(tex_dir)
    bark_mat, foliage_mat = make_materials(bark_path, foliage_path)

    pines: list[bpy.types.Object] = []
    for spec in PINE_SPECS:
        obj = build_pine(spec, bark_mat, foliage_mat)
        pines.append(obj)
        tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
        print(f"built {spec['id']}: tris={tris} root_depth=-{spec['root_depth']:.2f}m")

    if do_export:
        print("Exporting glTFs...")
        all_stats = []
        for spec, obj in zip(PINE_SPECS, pines):
            all_stats.append(export_pine(obj, spec))
        stats_path = os.path.join(ROOT, "target", "pp_pines_stats.json")
        os.makedirs(os.path.dirname(stats_path), exist_ok=True)
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump(all_stats, f, indent=2)
            f.write("\n")
        print(f"wrote {stats_path}")

    render_previews(pines)


if __name__ == "__main__":
    main()
