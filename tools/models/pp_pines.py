# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized alpine conifers (5 archetypes: pp_pine_1 .. pp_pine_5).

Builds lush, organic mountain spruce / pine silhouettes with:
- Tapered slightly-curved trunks, 5-lobe root buttresses sitting flush on Z = 0,
  and lightweight forked dead lower branches (opaque single-sided Bark_Pine).
- Shingled, drooping, V-tented curved bough fronds arranged in irregular
  phyllotaxis whorls (alpha-cutout double-sided Leaves_Pine, picked up by
  Godot's LAMBERT_WRAP foliage pass).
- Self-contained 512x512 seamless bark texture (`pine_bark.png`) and lush
  feathered pine-bough spray cutout (`pine_bough.png`) with RGB edge dilation
  so mipmaps never halo black at distance.
- Per-vertex COLOR_0 shading (deep inner-crown AO, bright sunlit outer tips,
  per-bough variation) verified on export.

Run (preview only, writes to tools/models/previews/):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_pines.py"

Run (export all 5 glTFs + textures to godot/assets/penguin-pass/ and render previews):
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
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
SCRATCH_TEX_DIR = os.path.join(PREVIEW_DIR, "_pine_tex")

TEX_SIZE = 512
BARK_TEX_NAME = "pine_bark.png"
BOUGH_TEX_NAME = "pine_bough.png"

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


def lerp3(a: tuple[float, float, float], b: tuple[float, float, float], t: float) -> tuple[float, float, float]:
    return (lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t))


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp01((x - e0) / (e1 - e0)) if abs(e1 - e0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


# ---------------------------------------------------------------------------
# Procedural textures: pine_bark.png & pine_bough.png
# ---------------------------------------------------------------------------


def generate_bark_texture(out_dir: str) -> str:
    """Seamless 512x512 warm reddish-cinnamon furrowed pine bark texture."""
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, BARK_TEX_NAME)
    n = TEX_SIZE

    deep_fissure = (0.19, 0.11, 0.07)
    warm_bark = (0.44, 0.26, 0.16)
    ridge_hi = (0.58, 0.38, 0.25)
    weathered = (0.48, 0.37, 0.28)

    buf = [0.0] * (n * n * 4)
    for py in range(n):
        v = py / n
        row = py * n
        for px in range(n):
            u = px / n
            warp = (fbm_periodic(u, v, 4, 2, 2, 11.0) - 0.5) * 0.07
            uw = (u + warp) % 1.0

            ridge = fbm_periodic(uw, v, 14, 3, 3, 23.0)
            crack_raw = abs(fbm_periodic(uw, v, 18, 4, 2, 41.0) - 0.5) * 2.0
            crack = smoothstep(0.06, 0.34, crack_raw)
            grain = fbm_periodic(u, v, 32, 16, 2, 67.0)
            plate_patch = fbm_periodic(u, v, 6, 4, 2, 83.0)

            h = clamp01(ridge * 0.65 + grain * 0.35) * (0.38 + 0.62 * crack)
            if h < 0.42:
                col = lerp3(deep_fissure, warm_bark, h / 0.42)
            else:
                col = lerp3(warm_bark, ridge_hi, (h - 0.42) / 0.58)

            w_mix = smoothstep(0.58, 0.85, plate_patch) * smoothstep(0.45, 0.80, h) * 0.30
            col = lerp3(col, weathered, w_mix)

            i = (row + px) * 4
            buf[i] = clamp01(col[0])
            buf[i + 1] = clamp01(col[1])
            buf[i + 2] = clamp01(col[2])
            buf[i + 3] = 1.0

    img = bpy.data.images.new(BARK_TEX_NAME, n, n, alpha=False)
    img.pixels.foreach_set(buf)
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = path
    img.save()
    bpy.data.images.remove(img)
    print(f"wrote {path}")
    return path


def _dist_seg(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> tuple[float, float]:
    """Distance from point (px, py) to segment a->b and parameter t in [0, 1]."""
    dx = bx - ax
    dy = by - ay
    denom = dx * dx + dy * dy
    if denom < 1e-10:
        return math.hypot(px - ax, py - ay), 0.0
    t = clamp01(((px - ax) * dx + (py - ay) * dy) / denom)
    cx = ax + dx * t
    cy = ay + dy * t
    return math.hypot(px - cx, py - cy), t


def generate_bough_texture(out_dir: str) -> str:
    """512x512 RGBA lush feathered pine bough spray with serrated tips and RGB bleed.

    UV layout:
      v = 0 is the bough base (tucked into the trunk),
      v = 1 is the feathered outer tip,
      u = 0.5 is the central axis.
    """
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, BOUGH_TEX_NAME)
    n = TEX_SIZE

    # Pointed, deeply feathered triangular pine-bough spray with crisp jagged notches
    # between side shoots so silhouettes and ground shadows read unmistakably as pine!
    shoots: list[tuple[float, float, float, float, float, bool]] = []
    shoots.append((0.50, 0.04, 0.496, 0.50, 0.058, True))
    shoots.append((0.496, 0.50, 0.503, 0.93, 0.046, True))

    pair_specs = [
        # (attach_v, side_sign, len, angle_from_up_deg, reach)
        (0.10, -1, 0.34, 66.0, 0.062),
        (0.13, 1, 0.35, 64.0, 0.062),
        (0.27, -1, 0.41, 57.0, 0.066),
        (0.30, 1, 0.40, 55.0, 0.066),
        (0.45, -1, 0.36, 48.0, 0.062),
        (0.48, 1, 0.35, 47.0, 0.062),
        (0.62, -1, 0.27, 40.0, 0.056),
        (0.65, 1, 0.26, 39.0, 0.056),
        (0.77, -1, 0.17, 32.0, 0.048),
        (0.79, 1, 0.16, 30.0, 0.048),
    ]

    for av, sign, slen, ang_deg, reach in pair_specs:
        ax = lerp(0.50, 0.496, av / 0.50) if av < 0.50 else lerp(0.496, 0.503, (av - 0.50) / 0.43)
        ay = av
        ang = math.radians(ang_deg) * sign
        bx = ax + math.sin(ang) * slen
        by = ay + math.cos(ang) * slen
        shoots.append((ax, ay, bx, by, reach, False))

        # Feathered sub-shoots along longer lower/mid arms with real air gaps between pairs
        if slen >= 0.26:
            for frac, sub_sign, sub_len in ((0.44, sign, slen * 0.42), (0.68, -sign * 0.55, slen * 0.30)):
                fx = lerp(ax, bx, frac)
                fy = lerp(ay, by, frac)
                sub_ang = ang + math.radians(24.0) * (1.0 if sub_sign > 0 else -1.0)
                gx = fx + math.sin(sub_ang) * sub_len
                gy = fy + math.cos(sub_ang) * sub_len
                shoots.append((fx, fy, gx, gy, reach * 0.74, False))

    needles: list[tuple[float, float, float, float, float, float, float]] = []
    for s_idx, (ax, ay, bx, by, reach, is_main) in enumerate(shoots):
        dx = bx - ax
        dy = by - ay
        seg_len = math.hypot(dx, dy)
        if seg_len < 1e-4:
            continue
        ux = dx / seg_len
        uy = dy / seg_len
        px_v = -uy
        py_v = ux
        step_n = max(6, int(seg_len * (76 if is_main else 84)))
        for k in range(step_n + 1):
            t = k / step_n
            taper = 1.0 - 0.54 * (t ** 1.45)
            ox = ax + dx * t
            oy = ay + dy * t
            for side in (-1.0, 1.0):
                h = hash2(s_idx * 31.7 + k, side + 2.0, 7.0)
                h2 = hash2(s_idx * 17.3 + k, side + 5.0, 13.0)
                n_len = reach * taper * (0.78 + 0.56 * h)
                sweep = 0.68 + 0.34 * h2
                nx = ux * sweep + px_v * side * (0.76 + 0.24 * (1.0 - h2))
                ny = uy * sweep + py_v * side * (0.76 + 0.24 * (1.0 - h2))
                nl = math.hypot(nx, ny)
                nx /= nl
                ny /= nl
                ex = ox + nx * n_len
                ey = oy + ny * n_len
                hw = 0.0080 + 0.0046 * taper
                tip_f = clamp01(0.18 + 0.82 * max(ey, abs(ex - 0.5) * 1.45))
                needles.append((ox, oy, ex, ey, hw, tip_f, h))
        # Crisp spiky terminal needles at every shoot tip
        for fan in (-0.36, 0.0, 0.36):
            nx = ux + px_v * fan
            ny = uy + py_v * fan
            nl = math.hypot(nx, ny)
            nx /= nl
            ny /= nl
            n_len = reach * 0.90
            ex = bx + nx * n_len
            ey = by + ny * n_len
            tip_f = clamp01(0.58 + 0.42 * ey)
            needles.append((bx, by, ex, ey, 0.0085, tip_f, 0.92))

    rgb_r = [0.0] * (n * n)
    rgb_g = [0.0] * (n * n)
    rgb_b = [0.0] * (n * n)
    alpha = [0.0] * (n * n)
    zbuf = [-1.0] * (n * n)

    # Rich, vibrant stylized alpine spruce palette matching conifers.png
    dark_green = (0.09, 0.24, 0.05)
    mid_green = (0.19, 0.40, 0.08)
    tip_green = (0.33, 0.55, 0.12)

    for (ax, ay, bx, by, hw, tip_f, seed_v) in needles:
        pad = hw + 2.0 / n
        x0 = max(0, int((min(ax, bx) - pad) * n))
        x1 = min(n - 1, int((max(ax, bx) + pad) * n) + 1)
        y0 = max(0, int((min(ay, by) - pad) * n))
        y1 = min(n - 1, int((max(ay, by) + pad) * n) + 1)
        for py in range(y0, y1 + 1):
            v = (py + 0.5) / n
            row = py * n
            for px in range(x0, x1 + 1):
                u = (px + 0.5) / n
                d, t = _dist_seg(u, v, ax, ay, bx, by)
                w = hw * (1.0 - 0.70 * (t ** 1.35))
                if d <= w:
                    edge = 1.0 - smoothstep(w * 0.55, w, d)
                    if edge <= 0.01:
                        continue
                    shade = clamp01(0.16 + 0.48 * t + 0.36 * tip_f + (seed_v - 0.5) * 0.16)
                    if shade < 0.50:
                        col = lerp3(dark_green, mid_green, shade / 0.50)
                    else:
                        col = lerp3(mid_green, tip_green, (shade - 0.50) / 0.50)
                    center_hi = (1.0 - d / max(w, 1e-5)) * 0.045
                    idx = row + px
                    prio = shade + t * 0.15
                    if edge > alpha[idx] or (alpha[idx] > 0.5 and prio > zbuf[idx]):
                        rgb_r[idx] = clamp01(col[0] + center_hi * 0.6)
                        rgb_g[idx] = clamp01(col[1] + center_hi)
                        rgb_b[idx] = clamp01(col[2] + center_hi * 0.25)
                        alpha[idx] = max(alpha[idx], 1.0 if edge > 0.35 else edge)
                        zbuf[idx] = prio

    # Dilate RGB outward into transparent pixels so mipmaps never bleed black
    filled = [a > 0.45 for a in alpha]
    for i in range(n * n):
        if not filled[i]:
            rgb_r[i], rgb_g[i], rgb_b[i] = mid_green

    for _ in range(12):
        next_filled = filled[:]
        nr, ng, nb = rgb_r[:], rgb_g[:], rgb_b[:]
        for py in range(1, n - 1):
            row = py * n
            for px in range(1, n - 1):
                idx = row + px
                if filled[idx]:
                    continue
                sr = sg = sb = 0.0
                cnt = 0
                for off in (-1, 1, -n, n):
                    ni = idx + off
                    if filled[ni]:
                        sr += rgb_r[ni]
                        sg += rgb_g[ni]
                        sb += rgb_b[ni]
                        cnt += 1
                if cnt > 0:
                    nr[idx] = sr / cnt
                    ng[idx] = sg / cnt
                    nb[idx] = sb / cnt
                    next_filled[idx] = True
        rgb_r, rgb_g, rgb_b, filled = nr, ng, nb, next_filled

    buf = [0.0] * (n * n * 4)
    for i in range(n * n):
        j = i * 4
        buf[j] = rgb_r[i]
        buf[j + 1] = rgb_g[i]
        buf[j + 2] = rgb_b[i]
        buf[j + 3] = 1.0 if alpha[i] > 0.35 else 0.0

    img = bpy.data.images.new(BOUGH_TEX_NAME, n, n, alpha=True)
    img.pixels.foreach_set(buf)
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = path
    img.save()
    bpy.data.images.remove(img)
    print(f"wrote {path}")
    return path


# ---------------------------------------------------------------------------
# Conifer geometry builder
# ---------------------------------------------------------------------------


def _spine_point(t: float, height: float, lean_x: float, lean_y: float, curve_x: float, curve_y: float) -> Vector:
    """Organic slightly curving trunk spine from Z=0 to Z=height."""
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
) -> None:
    """Tapered curved trunk with 5-lobe root buttress sitting flush on Z = 0.

    Stops at `trunk_top_frac * height` so the lush spruce crown envelopes the apex.
    """
    ts_rel = [0.0, 0.04, 0.095, 0.18, 0.30, 0.45, 0.62, 0.78, 0.93, 1.0]
    ts = [r * trunk_top_frac for r in ts_rel]
    sides = 7
    rings: list[list[bmesh.types.BMVert]] = []
    lobe_phase = hash1(seed, 3.1) * math.tau

    for ri, (t, tr) in enumerate(zip(ts, ts_rel)):
        p = _spine_point(t, height, lean[0], lean[1], curve[0], curve[1])
        r_lin = lerp(base_r, top_r, tr ** 0.80)
        flare = max(0.0, 1.0 - t / 0.13) ** 2.1
        ring = []
        for si in range(sides):
            ang = (si / sides) * math.tau
            lobe = 0.5 + 0.5 * math.cos(ang * 5.0 + lobe_phase)
            r = r_lin * (1.0 + flare * (0.30 + 0.62 * lobe))
            r *= 0.94 + 0.12 * hash2(ri, si, seed + 17.0)
            vx = p.x + math.cos(ang) * r
            vy = p.y + math.sin(ang) * r
            vz = 0.0 if ri == 0 else p.z
            ring.append(bm.verts.new(Vector((vx, vy, vz))))
        rings.append(ring)

    tip_p = _spine_point(min(0.96, trunk_top_frac + 0.02), height, lean[0], lean[1], curve[0], curve[1])
    tip_v = bm.verts.new(tip_p)

    circumference = math.tau * base_r
    for ri in range(len(rings) - 1):
        t0 = ts[ri]
        t1 = ts[ri + 1]
        v0 = (t0 * height) / max(circumference * 1.4, 0.6)
        v1 = (t1 * height) / max(circumference * 1.4, 0.6)

        def bark_col(tf: float) -> tuple[float, float, float, float]:
            ground_ao = lerp(0.70, 1.0, smoothstep(0.0, 0.12, tf))
            canopy_ao = lerp(1.0, 0.62, smoothstep(canopy_start_frac - 0.06, canopy_start_frac + 0.12, tf))
            b = ground_ao * canopy_ao
            return (b, b * 0.98, b * 0.96, 1.0)

        c0 = bark_col(t0)
        c1 = bark_col(t1)
        for si in range(sides):
            sj = (si + 1) % sides
            u0 = si / sides
            u1 = (si + 1) / sides
            face = bm.faces.new((rings[ri][si], rings[ri][sj], rings[ri + 1][sj], rings[ri + 1][si]))
            face.material_index = 0
            face.smooth = True
            for loop, uv, col in zip(face.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1)), (c0, c0, c1, c1)):
                loop[uv_layer].uv = uv
                loop[col_layer] = col

    top_ring = rings[-1]
    c_top = (0.62, 0.60, 0.58, 1.0)
    for si in range(sides):
        sj = (si + 1) % sides
        face = bm.faces.new((top_ring[si], top_ring[sj], tip_v))
        face.material_index = 0
        face.smooth = True
        for loop in face.loops:
            loop[uv_layer].uv = (0.5, 0.5)
            loop[col_layer] = c_top


def _add_dead_limb(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    yaw: float,
    length: float,
    r0: float,
    seed: float,
    fork: bool = True,
) -> None:
    """Lightweight 4-sided crooked dead lower branch with optional sub-twig."""
    segs = 3
    sides = 4
    pts = [origin]
    dir_h = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side_h = Vector((-math.sin(yaw), math.cos(yaw), 0.0))

    cur = origin.copy()
    for k in range(1, segs + 1):
        frac = k / segs
        step_len = length / segs
        droop = -0.24 + 0.36 * frac + (hash1(seed + k, 1.7) - 0.5) * 0.24
        wiggle = (hash1(seed + k, 5.3) - 0.5) * 0.30
        step_dir = (dir_h + side_h * wiggle + Vector((0.0, 0.0, droop))).normalized()
        cur = cur + step_dir * step_len
        pts.append(cur)

    def build_tube(chain: list[Vector], rad_start: float) -> None:
        rings = []
        for idx, pt in enumerate(chain):
            f = idx / (len(chain) - 1)
            rad = lerp(rad_start, rad_start * 0.20, f)
            tang = (chain[idx + 1] - pt).normalized() if idx < len(chain) - 1 else (pt - chain[idx - 1]).normalized()
            u_ax, v_ax = _orthonormal_frame(tang)
            ring = []
            for si in range(sides):
                a = (si / sides) * math.tau
                ring.append(bm.verts.new(pt + (u_ax * math.cos(a) + v_ax * math.sin(a)) * rad))
            rings.append(ring)

        for idx in range(len(rings) - 1):
            c0 = (0.76, 0.73, 0.70, 1.0) if idx == 0 else (0.86, 0.83, 0.80, 1.0)
            c1 = (0.90, 0.87, 0.84, 1.0)
            for si in range(sides):
                sj = (si + 1) % sides
                face = bm.faces.new((rings[idx][si], rings[idx][sj], rings[idx + 1][sj], rings[idx + 1][si]))
                face.material_index = 0
                face.smooth = False
                for loop, uv, col in zip(
                    face.loops,
                    ((si / sides, idx * 0.5), ((si + 1) / sides, idx * 0.5), ((si + 1) / sides, (idx + 1) * 0.5), (si / sides, (idx + 1) * 0.5)),
                    (c0, c0, c1, c1),
                ):
                    loop[uv_layer].uv = uv
                    loop[col_layer] = col

    build_tube(pts, r0)

    if fork and length > 0.55:
        fork_origin = pts[1]
        fork_yaw = yaw + (0.64 if hash1(seed, 9.1) > 0.5 else -0.64)
        f_dir = Vector((math.cos(fork_yaw), math.sin(fork_yaw), -0.06 + 0.24 * hash1(seed, 11.3))).normalized()
        mid = fork_origin + f_dir * (length * 0.28)
        end = mid + (f_dir + Vector((0.0, 0.0, 0.16))).normalized() * (length * 0.24)
        build_tube([fork_origin, mid, end], r0 * 0.56)


def _add_bough_frond(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    yaw: float,
    pitch_deg: float,
    roll_deg: float,
    length: float,
    width: float,
    droop_m: float,
    tip_lift_m: float,
    tent_m: float,
    tier_shade: float,
    bough_jitter: float,
) -> None:
    """Curved, strongly V-tented 2x2 quad pine bough frond (8 tris) with rich COLOR_0 AO."""
    # 3 stations along length (v = 0, 0.48, 1.0) x 3 across width (u = 0, 0.5, 1.0) = 8 tris
    # Compact triangle budget allows rich dense shingled whorls at ~1,400-2,000 tris/tree!
    vs = (0.0, 0.48, 1.0)
    us = (0.0, 0.5, 1.0)

    rot = (
        Matrix.Rotation(yaw, 3, "Z")
        @ Matrix.Rotation(math.radians(pitch_deg), 3, "X")
        @ Matrix.Rotation(math.radians(roll_deg), 3, "Y")
    )

    grid: list[list[bmesh.types.BMVert]] = []
    cols_grid: list[list[tuple[float, float, float, float]]] = []
    uvs_grid: list[list[tuple[float, float]]] = []

    for v in vs:
        arch_z = -droop_m * (v ** 1.45) + tip_lift_m * (max(0.0, v - 0.50) / 0.50) ** 1.8
        w_half = width * 0.5
        row_verts = []
        row_cols = []
        row_uvs = []
        for u in us:
            lat = (u - 0.5) * 2.0  # -1, 0, +1
            # Strong V-tent camber gives real 3D fullness from rider's-eye elevation!
            camber_z = -abs(lat) * tent_m * (0.45 + 0.55 * math.sin(v * math.pi))
            local = Vector((lat * w_half, v * length, arch_z + camber_z))
            world_p = origin + (rot @ local)
            # Keep low sweeping boughs just above Z = 0 so the trunk root flare always
            # stays flush on Z = 0 (never lifted off the ground by a dipping bough tip).
            if world_p.z < 0.16:
                world_p.z = 0.16
            row_verts.append(bm.verts.new(world_p))

            # COLOR_0 shading: rich shadowed interior near trunk, bright sunlit tips
            # (glTF stores linear vertex color; keeping sRGB >= 0.64 avoids near-black
            # shadow crush in Godot's matte mobile renderer).
            ao = lerp(0.66, 1.0, smoothstep(0.0, 0.80, v))
            # Top ridge slightly brighter than drooped side edges
            ridge_hi = 1.04 if abs(lat) < 0.1 else 0.94
            val = clamp01(ao * tier_shade * ridge_hi * bough_jitter)
            r_col = clamp01(val * lerp(0.92, 1.04, v))
            g_col = clamp01(val * lerp(0.99, 1.02, v))
            b_col = clamp01(val * lerp(1.04, 0.92, v))
            row_cols.append((r_col, g_col, b_col, 1.0))
            row_uvs.append((u, v))
        grid.append(row_verts)
        cols_grid.append(row_cols)
        uvs_grid.append(row_uvs)

    for j in range(len(vs) - 1):
        for i in range(len(us) - 1):
            v00 = grid[j][i]
            v10 = grid[j][i + 1]
            v11 = grid[j + 1][i + 1]
            v01 = grid[j + 1][i]
            face = bm.faces.new((v00, v10, v11, v01))
            face.material_index = 1
            face.smooth = True
            f_uvs = (uvs_grid[j][i], uvs_grid[j][i + 1], uvs_grid[j + 1][i + 1], uvs_grid[j + 1][i])
            f_cols = (cols_grid[j][i], cols_grid[j][i + 1], cols_grid[j + 1][i + 1], cols_grid[j + 1][i])
            for loop, uv, col in zip(face.loops, f_uvs, f_cols):
                loop[uv_layer].uv = uv
                loop[col_layer] = col


def _add_spire_cap(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    base_pt: Vector,
    tip_height: float,
    width: float,
    seed: int,
) -> None:
    """Crisp closed spruce spire apex (3 crossed vertical-tapered foliage blades)."""
    for k in range(3):
        yaw = (k / 3.0) * math.pi + hash1(k, seed + 307.0) * 0.35
        axis_x = Vector((math.cos(yaw), math.sin(yaw), 0.0))
        axis_y = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
        lean_off = axis_y * (0.04 * (k - 1))
        hw = width * 0.5
        # 2-level vertical card curving gently inward to a crisp point at the tip
        v_bl = bm.verts.new(base_pt - axis_x * hw + lean_off)
        v_br = bm.verts.new(base_pt + axis_x * hw + lean_off)
        v_ml = bm.verts.new(base_pt - axis_x * (hw * 0.72) + Vector((0.0, 0.0, tip_height * 0.52)) + lean_off * 0.5)
        v_mr = bm.verts.new(base_pt + axis_x * (hw * 0.72) + Vector((0.0, 0.0, tip_height * 0.52)) + lean_off * 0.5)
        v_tl = bm.verts.new(base_pt - axis_x * (hw * 0.16) + Vector((0.0, 0.0, tip_height)))
        v_tr = bm.verts.new(base_pt + axis_x * (hw * 0.16) + Vector((0.0, 0.0, tip_height)))

        c_bot = (0.80, 0.84, 0.80, 1.0)
        c_mid = (0.94, 0.96, 0.92, 1.0)
        c_top = (1.0, 1.0, 0.94, 1.0)

        for quad, uvs, cols in (
            ((v_bl, v_br, v_mr, v_ml), ((0.0, 0.05), (1.0, 0.05), (1.0, 0.55), (0.0, 0.55)), (c_bot, c_bot, c_mid, c_mid)),
            ((v_ml, v_mr, v_tr, v_tl), ((0.0, 0.55), (1.0, 0.55), (1.0, 1.0), (0.0, 1.0)), (c_mid, c_mid, c_top, c_top)),
        ):
            face = bm.faces.new(quad)
            face.material_index = 1
            face.smooth = True
            for loop, uv, col in zip(face.loops, uvs, cols):
                loop[uv_layer].uv = uv
                loop[col_layer] = col


# ---------------------------------------------------------------------------
# 5 Conifer Archetypes (matching conifers.png silhouettes & alpine heights)
# ---------------------------------------------------------------------------

PINE_SPECS = [
    # 1. pp_pine_1: Compact ~7.5m alpine spruce with ~1.4m visible trunk & dead twigs
    dict(
        id="pp_pine_1",
        seed=101,
        height=7.55,
        trunk_top_frac=0.88,
        base_r=0.23,
        top_r=0.030,
        lean=(0.18, 0.06),
        curve=(-0.12, 0.08),
        canopy_start=0.39,
        canopy_end=0.92,
        max_bough_len=2.55,
        width_ratio=0.90,
        tiers=11,
        base_boughs=8,
        top_boughs=5,
        dead_limbs=5,
        dead_z_range=(0.14, 0.30),
        droop_factor=0.26,
        skirt_fullness=1.02,
    ),
    # 2. pp_pine_2: Low-skirted ~7.6m broad young spruce with curved base & sweeping boughs
    dict(
        id="pp_pine_2",
        seed=207,
        height=7.65,
        trunk_top_frac=0.88,
        base_r=0.24,
        top_r=0.028,
        lean=(-0.22, 0.08),
        curve=(0.20, -0.06),
        canopy_start=0.29,
        canopy_end=0.92,
        max_bough_len=2.85,
        width_ratio=0.94,
        tiers=13,
        base_boughs=8,
        top_boughs=5,
        dead_limbs=2,
        dead_z_range=(0.11, 0.19),
        droop_factor=0.30,
        skirt_fullness=1.08,
    ),
    # 3. pp_pine_3: High-legged ~7.6m mountain pine (~2.7m bare trunk, dead limbs, compact crown)
    dict(
        id="pp_pine_3",
        seed=313,
        height=7.65,
        trunk_top_frac=0.89,
        base_r=0.21,
        top_r=0.030,
        lean=(0.12, -0.09),
        curve=(-0.08, 0.09),
        canopy_start=0.54,
        canopy_end=0.92,
        max_bough_len=2.25,
        width_ratio=0.94,
        tiers=9,
        base_boughs=7,
        top_boughs=5,
        dead_limbs=7,
        dead_z_range=(0.16, 0.45),
        droop_factor=0.24,
        skirt_fullness=0.98,
    ),
    # 4. pp_pine_4: Tall ~10.4m mature hero spruce (~1.9m visible trunk, gnarly dead limbs, sweeping boughs)
    dict(
        id="pp_pine_4",
        seed=419,
        height=10.40,
        trunk_top_frac=0.90,
        base_r=0.33,
        top_r=0.034,
        lean=(0.14, -0.06),
        curve=(-0.10, 0.07),
        canopy_start=0.35,
        canopy_end=0.93,
        max_bough_len=3.25,
        width_ratio=0.88,
        tiers=15,
        base_boughs=8,
        top_boughs=5,
        dead_limbs=6,
        dead_z_range=(0.13, 0.27),
        droop_factor=0.28,
        skirt_fullness=1.04,
    ),
    # 5. pp_pine_5: Broad ~9.0m lush wind-swept spruce with gently arched upper leader & exposed flare
    dict(
        id="pp_pine_5",
        seed=523,
        height=9.00,
        trunk_top_frac=0.89,
        base_r=0.29,
        top_r=0.030,
        lean=(-0.38, -0.10),
        curve=(0.24, 0.12),
        canopy_start=0.29,
        canopy_end=0.92,
        max_bough_len=3.10,
        width_ratio=0.92,
        tiers=14,
        base_boughs=8,
        top_boughs=5,
        dead_limbs=3,
        dead_z_range=(0.11, 0.21),
        droop_factor=0.30,
        skirt_fullness=1.06,
    ),
]


def build_pine(spec: dict, bark_mat: bpy.types.Material, bough_mat: bpy.types.Material) -> bpy.types.Object:
    """Build one conifer mesh object with origin at ground center (Z = 0)."""
    mesh = bpy.data.meshes.new(spec["id"])
    obj = bpy.data.objects.new(spec["id"], mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(bark_mat)
    obj.data.materials.append(bough_mat)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    seed = spec["seed"]
    height = spec["height"]
    lean = spec["lean"]
    curve = spec["curve"]
    canopy_start = spec["canopy_start"]
    canopy_end = spec["canopy_end"]

    # 1. Trunk + 5-lobe root buttress (stops cleanly inside the upper spire)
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
    )

    # 2. Gnarly dead lower branches
    dead_n = spec["dead_limbs"]
    dz0, dz1 = spec["dead_z_range"]
    for di in range(dead_n):
        f = (di + 0.35 + 0.3 * hash1(di, seed + 51.0)) / max(dead_n, 1)
        t = lerp(dz0, dz1, clamp01(f))
        p = _spine_point(t, height, lean[0], lean[1], curve[0], curve[1])
        yaw = di * GOLDEN_ANGLE + hash1(di, seed + 61.0) * 0.9
        limb_len = lerp(0.65, 1.55, f) * (height / 8.5) * (0.82 + 0.36 * hash1(di, seed + 71.0))
        r0 = lerp(spec["base_r"], spec["top_r"], t) * 0.25
        _add_dead_limb(bm, uv_layer, col_layer, p, yaw, limb_len, r0, seed + di * 13.7, fork=(limb_len > 0.72))

    # 3. Dense shingled drooping bough whorls (downward drape hides trunk & avoids edge-on slits)
    tiers = spec["tiers"]
    base_boughs = spec["base_boughs"]
    top_boughs = spec["top_boughs"]
    max_len = spec["max_bough_len"]
    width_ratio = spec["width_ratio"]
    droop_f = spec["droop_factor"]
    fullness = spec["skirt_fullness"]

    for ti in range(tiers):
        u_tier = ti / max(tiers - 1, 1)
        t_height = lerp(canopy_start, canopy_end, u_tier ** 0.96)

        # Full spruce silhouette envelope: broad lush mid-lower skirt tapering smoothly
        # into a thick pointed spire (never a skinny stick near the top!).
        if u_tier < 0.12:
            env = lerp(0.90, 1.0, u_tier / 0.12)
        else:
            env = lerp(1.0, 0.26, ((u_tier - 0.12) / 0.88) ** 0.88)
        # Subtle organic tier pulsing (irregular bough shelves like real spruce)
        shelf_wave = 1.0 + 0.10 * math.sin(u_tier * math.pi * 5.0 + hash1(seed, 4.1) * 3.0)
        env = max(0.24, env * fullness * shelf_wave)

        n_boughs = max(top_boughs, int(round(lerp(base_boughs, top_boughs, u_tier ** 1.1))))
        tier_yaw_offset = ti * GOLDEN_ANGLE + hash1(ti, seed + 101.0) * 0.65
        tier_shade = lerp(0.86, 1.0, smoothstep(0.0, 0.82, u_tier))

        for bi in range(n_boughs):
            s_key = seed + ti * 37.0 + bi * 11.3
            yaw = tier_yaw_offset + (bi / n_boughs) * math.tau + (hash1(s_key, 1.1) - 0.5) * (math.tau / n_boughs) * 0.38
            t_b = clamp01(t_height + (hash1(s_key, 2.3) - 0.5) * 0.032)
            origin = _spine_point(t_b, height, lean[0], lean[1], curve[0], curve[1])
            trunk_r = lerp(spec["base_r"], spec["top_r"], t_b ** 0.80)
            # Anchor slightly INSIDE the trunk so foliage overlaps around the core
            origin = origin - Vector((math.cos(yaw), math.sin(yaw), 0.0)) * (trunk_r * 0.35)

            len_jit = 0.86 + 0.28 * hash1(s_key, 3.7)
            b_len = max_len * env * len_jit
            b_wid = b_len * width_ratio * (0.92 + 0.22 * hash1(s_key, 4.9))

            # Downward-draping shingled angle all the way up (-30° at skirt -> -16° near top)!
            # This gives massive eye-level fullness and natural spruce roof-shingle layering.
            pitch_deg = lerp(-30.0, -16.0, u_tier ** 1.15) + (hash1(s_key, 5.9) - 0.5) * 11.0
            roll_deg = (hash1(s_key, 6.7) - 0.5) * 24.0
            droop_m = b_len * droop_f * lerp(1.10, 0.65, u_tier)
            tip_lift_m = b_len * lerp(0.14, 0.06, u_tier)
            tent_m = b_wid * lerp(0.26, 0.30, u_tier)
            b_jit = 0.91 + 0.16 * hash1(s_key, 7.9)

            _add_bough_frond(
                bm,
                uv_layer,
                col_layer,
                origin=origin,
                yaw=yaw,
                pitch_deg=pitch_deg,
                roll_deg=roll_deg,
                length=b_len,
                width=b_wid,
                droop_m=droop_m,
                tip_lift_m=tip_lift_m,
                tent_m=tent_m,
                tier_shade=tier_shade,
                bough_jitter=b_jit,
            )

    # 4. Closed overlapping spruce spire tip (no naked pole, no open tulip cup!)
    cap_base = _spine_point(canopy_end - 0.05, height, lean[0], lean[1], curve[0], curve[1])
    tip_h = height * (1.0 - (canopy_end - 0.05))
    cap_w = max_len * 0.44
    _add_spire_cap(bm, uv_layer, col_layer, cap_base, tip_h, cap_w, seed)

    # Triangulate and ensure lowest vertex sits cleanly on Z = 0
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    z_min = min(v.co.z for v in bm.verts)
    if abs(z_min) > 1e-5:
        bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector((0.0, 0.0, -z_min)))

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    return obj


# ---------------------------------------------------------------------------
# Materials (Bark_Pine opaque + Leaves_Pine alpha cutout with COLOR_0 multiply)
# ---------------------------------------------------------------------------


def make_materials(bark_path: str, bough_path: str) -> tuple[bpy.types.Material, bpy.types.Material]:
    bark = bpy.data.materials.new(name="Bark_Pine")
    nodes = bark.node_tree.nodes
    links = bark.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(bark_path, check_existing=True)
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
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    bough = bpy.data.materials.new(name="Leaves_Pine")
    nodes = bough.node_tree.nodes
    links = bough.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(bough_path, check_existing=True)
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
    links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    for attr, value in (("blend_method", "CLIP"), ("alpha_threshold", 0.35), ("surface_render_method", "DITHERED")):
        if hasattr(bough, attr):
            try:
                setattr(bough, attr, value)
            except Exception:
                pass
    return bark, bough


# ---------------------------------------------------------------------------
# Export + glTF verification
# ---------------------------------------------------------------------------


def export_pine(obj: bpy.types.Object, pine_id: str) -> dict:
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
        tex_name = BARK_TEX_NAME if "bark" in name_l else BOUGH_TEX_NAME
        img["uri"] = f"../textures/{tex_name}"
        img["name"] = tex_name
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    for mat in doc.get("materials", []):
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        if mat.get("name") == "Leaves_Pine":
            mat["alphaMode"] = "MASK"
            mat["alphaCutoff"] = 0.35
            mat["doubleSided"] = True
        else:
            mat.pop("alphaMode", None)
            mat.pop("alphaCutoff", None)
            mat["doubleSided"] = False

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    return inspect_gltf(path)


def inspect_gltf(path: str) -> dict:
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
    surfaces = []
    c0_min = 1.0
    has_c1 = False

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        if "COLOR_1" in attrs:
            has_c1 = True
        acc = accessors[attrs["POSITION"]]
        bv = views[acc["bufferView"]]
        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        stride = bv.get("byteStride", 12)
        for i in range(acc["count"]):
            x, y, z = struct.unpack_from("<3f", blob, start + i * stride)
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))

        if "COLOR_0" in attrs:
            cacc = accessors[attrs["COLOR_0"]]
            cbv = views[cacc["bufferView"]]
            cstart = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
            ctype = cacc["componentType"]
            comps = 4 if cacc["type"] == "VEC4" else 3
            if ctype == 5123:  # UNSIGNED_SHORT
                cstride = cbv.get("byteStride", comps * 2)
                for i in range(cacc["count"]):
                    vals = struct.unpack_from(f"<{comps}H", blob, cstart + i * cstride)
                    c0_min = min(c0_min, min(vals[:3]) / 65535.0)
            elif ctype == 5126:  # FLOAT
                cstride = cbv.get("byteStride", comps * 4)
                for i in range(cacc["count"]):
                    vals = struct.unpack_from(f"<{comps}f", blob, cstart + i * cstride)
                    c0_min = min(c0_min, min(vals[:3]))
            elif ctype == 5121:  # UNSIGNED_BYTE
                cstride = cbv.get("byteStride", comps)
                for i in range(cacc["count"]):
                    vals = struct.unpack_from(f"<{comps}B", blob, cstart + i * cstride)
                    c0_min = min(c0_min, min(vals[:3]) / 255.0)

        tris = accessors[prim["indices"]]["count"] // 3
        total_tris += tris
        mat = doc["materials"][prim["material"]]
        surfaces.append(
            dict(
                material=mat["name"],
                triangles=tris,
                transparency="alpha_scissor" if mat.get("alphaMode") == "MASK" else "disabled",
                alpha_scissor_threshold=mat.get("alphaCutoff", 0.0),
                cull_disabled=bool(mat.get("doubleSided", False)),
                vertex_color="COLOR_0" in attrs,
            )
        )

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    stats = dict(
        path=os.path.basename(path),
        triangles=total_tris,
        height_m=round(size[1], 3),
        footprint_radius_m=round(max_r, 3),
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_size_m=size,
        c0_min=round(c0_min, 3),
        has_c1=has_c1,
        surfaces=surfaces,
    )
    print(
        f"  {stats['path']}: tris={total_tris} "
        f"(bark={surfaces[0]['triangles']}, leaves={surfaces[1]['triangles']}) "
        f"h={stats['height_m']}m r={stats['footprint_radius_m']}m "
        f"c0_min={stats['c0_min']} has_c1={has_c1}"
    )
    if has_c1 or c0_min > 0.95:
        raise RuntimeError(f"COLOR_0 verification failed on {path}: c0_min={c0_min}, has_c1={has_c1}")
    return stats


# ---------------------------------------------------------------------------
# Preview rendering (properly framed lineup + rider's-eye detail)
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.95
        bsdf.inputs["Metallic"].default_value = 0.0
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
    scene.cycles.transparent_max_bounces = 16

    world = scene.world or bpy.data.worlds.new("PinePreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.60, 0.72, 0.88, 1.0)
        bg.inputs[1].default_value = 0.78
    return scene


def _clear_preview_extras() -> None:
    for ob in list(bpy.data.objects):
        if ob.name.startswith("_prev_"):
            bpy.data.objects.remove(ob, do_unlink=True)


def render_previews(pines: list[bpy.types.Object]) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for p in pines:
        p.hide_render = True

    ground_mat = _make_flat_mat("_prev_ground_mat", (0.44, 0.47, 0.41, 1.0))
    scale_mat = _make_flat_mat("_prev_scale_mat", (0.95, 0.34, 0.08, 1.0))

    # --- 1) Full lineup sheet (all 5 pines + 1.8m orange scale cylinder + shadows) ---
    _clear_preview_extras()
    bpy.ops.mesh.primitive_plane_add(size=160.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_prev_ground"
    ground.data.materials.append(ground_mat)

    spacing = 6.4
    x0 = -spacing * (len(pines) - 1) * 0.5
    for idx, src in enumerate(pines):
        dup = src.copy()
        dup.data = src.data
        dup.name = f"_prev_lineup_{idx}"
        dup.location = (x0 + idx * spacing, 0.0, 0.0)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)

    # 1.8 m reference cylinder to the left of pp_pine_1 (matches conifers.png!)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.19, depth=1.8, location=(x0 - 2.9, 0.0, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(scale_mat)

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.2
    sun.data.color = (1.0, 0.95, 0.86)
    sun.rotation_euler = (math.radians(52.0), math.radians(12.0), math.radians(-38.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 38.0
    # Pull back generously so all 5 trees, 1.8m scale figure, and shadows fit cleanly
    target = Vector((-0.4, 0.0, 4.3))
    cam.location = Vector((-0.4, -39.5, 11.8))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_end = 350.0

    scene = _setup_preview_scene(os.path.join(PREVIEW_DIR, "pp_pines_lineup.png"), 1440, 760)
    scene.camera = cam
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"wrote {scene.render.filepath}")

    # --- 2) Rider's-eye close-up of pp_pine_4 (hero spruce) & pp_pine_3 (high-legged) ---
    _clear_preview_extras()
    bpy.ops.mesh.primitive_plane_add(size=100.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_prev_ground"
    ground.data.materials.append(ground_mat)

    for pos_x, rot_z, src_idx in ((-3.5, 0.35, 3), (3.6, -0.45, 2)):
        dup = pines[src_idx].copy()
        dup.data = pines[src_idx].data
        dup.name = f"_prev_detail_{src_idx}"
        dup.location = (pos_x, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, rot_z)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)

    bpy.ops.mesh.primitive_cylinder_add(radius=0.19, depth=1.8, location=(-7.0, 0.0, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(scale_mat)

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.2
    sun.data.color = (1.0, 0.95, 0.86)
    sun.rotation_euler = (math.radians(56.0), math.radians(10.0), math.radians(-32.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 40.0
    target = Vector((-0.6, 0.0, 4.9))
    cam.location = Vector((-0.4, -22.5, 4.6))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_end = 250.0

    scene = _setup_preview_scene(os.path.join(PREVIEW_DIR, "pp_pines_detail.png"), 1280, 820)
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
    bough_path = generate_bough_texture(tex_dir)
    bark_mat, bough_mat = make_materials(bark_path, bough_path)

    pines: list[bpy.types.Object] = []
    for spec in PINE_SPECS:
        obj = build_pine(spec, bark_mat, bough_mat)
        pines.append(obj)
        tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
        print(f"built {spec['id']}: tris={tris}")

    if do_export:
        print("Exporting glTFs...")
        all_stats = []
        for spec, obj in zip(PINE_SPECS, pines):
            all_stats.append(export_pine(obj, spec["id"]))
        stats_path = os.path.join(ROOT, "target", "pp_pines_stats.json")
        os.makedirs(os.path.dirname(stats_path), exist_ok=True)
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump(all_stats, f, indent=2)
            f.write("\n")
        print(f"wrote {stats_path}")

    render_previews(pines)


if __name__ == "__main__":
    main()
