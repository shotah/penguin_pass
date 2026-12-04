# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized travel-poster jungle trees (pp_jungle_1..4).

Outputs to godot/assets/penguin-pass/ (models + textures) and renders 3 previews
into tools/models/previews/ (pp_jungle_lineup.png, pp_jungle_detail.png,
pp_jungle_roots.png):
- pp_jungle_1: Towering Buttressed Rainforest Kapok (~13.2 m, root -2.80 m, 3,000-3,700 tris)
- pp_jungle_2: Sweeping Curved Coconut Palm (~10.2 m, root -2.20 m, 2,200-3,000 tris)
- pp_jungle_3: Gnarled Strangler Fig / Banyan (~9.5 m, root -2.50 m, 3,000-3,750 tris)
- pp_jungle_4: Understory Giant Banana-Palmetto Cluster (~5.8 m, root -1.80 m, 2,200-2,900 tris)
- jungle_bark.png, jungle_foliage.png (512x512 matte stylized procedural textures).

Run (export glTFs + textures + previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle.py"
Pass --preview-only to skip writing into godot/assets/penguin-pass/.
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
SCRATCH_TEX_DIR = os.path.join(PREVIEW_DIR, "_jungle_tex")

TEX_SIZE = 512
BARK_TEX = "jungle_bark.png"
FOLIAGE_TEX = "jungle_foliage.png"


# ---------------------------------------------------------------------------
# Math, deterministic noise & color calibration
# ---------------------------------------------------------------------------


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp01((x - e0) / (e1 - e0)) if abs(e1 - e0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


def hash1(x: float, seed: float = 0.0) -> float:
    v = math.sin(x * 127.1 + seed * 311.7) * 43758.5453123
    return v - math.floor(v)


def hash2(x: float, y: float, seed: float = 0.0) -> float:
    v = math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123
    return v - math.floor(v)


def srgb_luma(rgb: tuple[float, float, float]) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def safe_vcol(
    r: float, g: float, b: float, min_luma: float = 0.56, max_luma: float = 0.84
) -> tuple[float, float, float, float]:
    """Clamp sRGB vertex color so glTF linear COLOR_0 stays rich and within 0.15..0.85."""
    r, g, b = clamp01(r), clamp01(g), clamp01(b)
    lum = srgb_luma((r, g, b))
    if lum < min_luma and lum > 1e-5:
        s = min_luma / lum
        r, g, b = clamp01(r * s), clamp01(g * s), clamp01(b * s)
    elif lum > max_luma:
        s = max_luma / lum
        r, g, b = clamp01(r * s), clamp01(g * s), clamp01(b * s)
    return (r, g, b, 1.0)


def _fbm_grid(n: int, fx: int, fy: int, octaves: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)
    acc = np.zeros((n, n), dtype=np.float32)
    amp, norm = 0.5, 0.0
    cx, cy = fx, fy
    for _ in range(octaves):
        grid = rng.random((cy, cx), dtype=np.float32)
        gx, gy = uu * cx, vv * cy
        x0 = np.floor(gx).astype(np.int32) % cx
        y0 = np.floor(gy).astype(np.int32) % cy
        x1, y1 = (x0 + 1) % cx, (y0 + 1) % cy
        tx, ty = gx - np.floor(gx), gy - np.floor(gy)
        sx = tx * tx * (3.0 - 2.0 * tx)
        sy = ty * ty * (3.0 - 2.0 * ty)
        a, b = grid[y0, x0], grid[y0, x1]
        c, d = grid[y1, x0], grid[y1, x1]
        val = (a * (1.0 - sx) + b * sx) * (1.0 - sy) + (c * (1.0 - sx) + d * sx) * sy
        acc += amp * val
        norm += amp
        amp *= 0.5
        cx *= 2
        cy *= 2
    return acc / norm


def _write_png_atomic(path: str, rgb: np.ndarray) -> tuple[float, float]:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w, _ = rgb.shape
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    lmin, lmax = float(luma.min()), float(luma.max())
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[..., :3] = np.clip(rgb, 0.0, 1.0)
    tmp_path = path + ".tmp.png"
    img = bpy.data.images.new(os.path.basename(path), w, h, alpha=False)
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = tmp_path
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp_path, path)
    print(f"wrote {path} ({w}x{h}, sRGB luma [{lmin:.3f}..{lmax:.3f}])")
    return lmin, lmax


def generate_textures(out_dir: str) -> tuple[str, str]:
    n = TEX_SIZE
    # 1) jungle_bark.png: warm mossy grey-brown tropical bark (sRGB luma 0.24..0.52)
    fissure = _fbm_grid(n, 14, 3, 3, seed=101)
    macro = _fbm_grid(n, 4, 4, 2, seed=202)
    moss = np.clip((_fbm_grid(n, 6, 4, 3, seed=303) - 0.50) * 3.0, 0.0, 1.0)
    t = np.clip(0.62 * fissure + 0.38 * macro, 0.0, 1.0)
    dark_b = np.array([0.30, 0.26, 0.21], dtype=np.float32)
    mid_b = np.array([0.42, 0.37, 0.30], dtype=np.float32)
    light_b = np.array([0.52, 0.47, 0.38], dtype=np.float32)
    moss_c = np.array([0.34, 0.44, 0.26], dtype=np.float32)
    bark = np.where(
        t[..., None] < 0.5,
        dark_b + (mid_b - dark_b) * (t[..., None] * 2.0),
        mid_b + (light_b - mid_b) * ((t[..., None] - 0.5) * 2.0),
    )
    bark = bark * (1.0 - 0.38 * moss[..., None]) + moss_c * (0.38 * moss[..., None])
    bark_path = os.path.join(out_dir, BARK_TEX)
    bmin, bmax = _write_png_atomic(bark_path, bark)
    assert 0.24 <= bmin and bmax <= 0.52, f"jungle_bark luma [{bmin:.3f}..{bmax:.3f}] outside 0.24..0.52"

    # 2) jungle_foliage.png: matte painterly tropical emerald/jade leaf clusters
    macro_f = _fbm_grid(n, 4, 4, 2, seed=404)
    dab_f = _fbm_grid(n, 10, 10, 2, seed=505)
    v_grad = np.linspace(0.0, 1.0, n, dtype=np.float32)[:, None]
    tone = np.clip(0.28 + 0.34 * v_grad + (macro_f - 0.5) * 0.32 + (dab_f - 0.5) * 0.18, 0.0, 1.0)
    deep_jade = np.array([0.27, 0.49, 0.32], dtype=np.float32)
    mid_emerald = np.array([0.38, 0.62, 0.34], dtype=np.float32)
    sun_lime = np.array([0.55, 0.74, 0.36], dtype=np.float32)
    foliage = np.where(
        tone[..., None] < 0.5,
        deep_jade + (mid_emerald - deep_jade) * (tone[..., None] * 2.0),
        mid_emerald + (sun_lime - mid_emerald) * ((tone[..., None] - 0.5) * 2.0),
    )
    fol_path = os.path.join(out_dir, FOLIAGE_TEX)
    fmin, fmax = _write_png_atomic(fol_path, foliage)
    assert 0.25 <= fmin and fmax <= 0.76, f"jungle_foliage luma [{fmin:.3f}..{fmax:.3f}] out of range"
    return bark_path, fol_path


# ---------------------------------------------------------------------------
# Shared geometry helpers (100% solid, single-sided, outward-wound, flat)
# ---------------------------------------------------------------------------


def _frame(tangent: Vector, ref_hint: Vector | None = None) -> tuple[Vector, Vector]:
    n = tangent.normalized()
    ref = ref_hint if ref_hint is not None else Vector((0.0, 1.0, 0.0))
    if abs(n.dot(ref)) > 0.92:
        ref = Vector((1.0, 0.0, 0.0)) if abs(n.x) < 0.92 else Vector((0.0, 0.0, 1.0))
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
) -> None:
    vl, ul, cl = list(verts), list(uvs), list(cols)
    e1, e2 = vl[1].co - vl[0].co, vl[2].co - vl[0].co
    if e1.cross(e2).dot(expected_out) < 0.0:
        vl.reverse()
        ul.reverse()
        cl.reverse()
    f = bm.faces.new(vl)
    f.material_index = mat_idx
    f.smooth = False
    for loop, uv, col in zip(f.loops, ul, cl):
        loop[uv_layer].uv = uv
        loop[col_layer] = col


def _bark_vcol(
    z_m: float,
    root_depth: float,
    c_start: tuple[float, float, float],
    c_end: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float, float]:
    r = lerp(c_start[0], c_end[0], t)
    g = lerp(c_start[1], c_end[1], t)
    b = lerp(c_start[2], c_end[2], t)
    if root_depth > 0.0 and z_m < 0.4:
        d = smoothstep(0.4, -root_depth, z_m)
        r = lerp(r, 0.58, d * 0.75)
        g = lerp(g, 0.57, d * 0.75)
        b = lerp(b, 0.54, d * 0.75)
    return safe_vcol(r, g, b, min_luma=0.56, max_luma=0.83)


def _add_tube(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    points: list[Vector],
    radii: list[float],
    sides: int,
    mat_idx: int = 0,
    seed: float = 1.0,
    c_start: tuple[float, float, float] = (0.76, 0.75, 0.70),
    c_end: tuple[float, float, float] = (0.68, 0.70, 0.65),
    root_depth: float = 0.0,
    root_lobes: int = 0,
    lobe_phase: float = 0.0,
    flatten_bottom_z: float | None = None,
    cap_bottom: bool = True,
    cap_top: bool = True,
    uv_v_scale: float = 0.52,
    uv_v_offset: float = 0.0,
    ring_steps: list[float] | None = None,
    squash_uv: tuple[float, float] = (1.0, 1.0),
    ref_hint: Vector | None = None,
) -> None:
    """Closed tapered flat-shaded tube for trunks, branches, vines, prop roots, or stems."""
    rings: list[list[bmesh.types.BMVert]] = []
    # Parallel-transport frame to prevent twisting along curves
    t0 = (points[1] - points[0]).normalized()
    u_ax, v_ax = _frame(t0, ref_hint=ref_hint)
    prev_t = t0

    for idx, (pt, rad) in enumerate(zip(points, radii)):
        tang = (points[idx + 1] - pt).normalized() if idx < len(points) - 1 else (pt - points[idx - 1]).normalized()
        if idx > 0:
            rot_q = prev_t.rotation_difference(tang)
            u_ax = (rot_q @ u_ax).normalized()
            v_ax = tang.cross(u_ax).normalized()
            prev_t = tang
        step_mul = ring_steps[idx] if ring_steps is not None else 1.0
        flute_amp, flare = 0.0, 1.0
        if root_lobes > 0:
            if pt.z >= 0.0:
                collar = 1.0 - smoothstep(0.0, 1.8, pt.z)
                flare, flute_amp = 1.0 + 0.16 * collar, 0.24 * collar
            else:
                deep = smoothstep(0.0, -max(root_depth, 0.5), pt.z)
                flare, flute_amp = lerp(1.16, 1.04, deep), lerp(0.24, 0.14, deep)
        ring = []
        for si in range(sides):
            ang = (si / sides) * math.tau
            r = rad * flare * step_mul
            if root_lobes > 0 and flute_amp > 1e-4:
                lobe = 0.5 + 0.5 * math.cos(ang * root_lobes + lobe_phase)
                r *= 1.0 + flute_amp * (lobe * 1.45 - 0.35)
            r *= 0.96 + 0.08 * hash2(idx, si, seed + 9.0)
            p = pt + u_ax * (math.cos(ang) * r * squash_uv[0]) + v_ax * (math.sin(ang) * r * squash_uv[1])
            if flatten_bottom_z is not None and idx == 0:
                p.z = flatten_bottom_z
            ring.append(bm.verts.new(p))
        rings.append(ring)

    dist = 0.0
    n_segs = max(len(rings) - 1, 1)
    for idx in range(n_segs):
        seg_len = (points[idx + 1] - points[idx]).length
        v0 = uv_v_offset + dist * uv_v_scale
        dist += seg_len
        v1 = uv_v_offset + dist * uv_v_scale
        c0 = _bark_vcol(points[idx].z, root_depth, c_start, c_end, idx / n_segs)
        c1 = _bark_vcol(points[idx + 1].z, root_depth, c_start, c_end, (idx + 1) / n_segs)
        mid = (points[idx] + points[idx + 1]) * 0.5
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb, vc, vd = rings[idx][si], rings[idx][sj], rings[idx + 1][sj], rings[idx + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid,
                mat_idx,
                uv_layer,
                col_layer,
                ((si / sides, v0), ((si + 1) / sides, v0), ((si + 1) / sides, v1), (si / sides, v1)),
                (c0, c0, c1, c1),
            )

    if cap_bottom:
        sdir = (points[1] - points[0]).normalized()
        bout = Vector((0.0, 0.0, -1.0)) if flatten_bottom_z is not None else -sdir
        cz = flatten_bottom_z if flatten_bottom_z is not None else points[0].z
        bctr = Vector((points[0].x, points[0].y, cz))
        if flatten_bottom_z is None:
            bctr -= sdir * (radii[0] * 0.22)
        cb = bm.verts.new(bctr)
        c_b = _bark_vcol(cz, root_depth, c_start, c_end, 0.0)
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm,
                (rings[0][sj], rings[0][si], cb),
                bout,
                mat_idx,
                uv_layer,
                col_layer,
                ((si / sides, uv_v_offset), ((si + 1) / sides, uv_v_offset), (0.5, uv_v_offset)),
                (c_b, c_b, c_b),
            )

    if cap_top:
        edir = (points[-1] - points[-2]).normalized()
        ct = bm.verts.new(points[-1] + edir * (radii[-1] * 0.35))
        c_t = _bark_vcol(points[-1].z, root_depth, c_start, c_end, 1.0)
        vt = uv_v_offset + dist * uv_v_scale
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm,
                (rings[-1][si], rings[-1][sj], ct),
                edir,
                mat_idx,
                uv_layer,
                col_layer,
                ((si / sides, vt), ((si + 1) / sides, vt), (0.5, vt + 0.12)),
                (c_t, c_t, c_t),
            )


def _add_buttress_fin(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    yaw: float,
    root_depth: float,
    top_z: float,
    reach_ground: float,
    reach_bottom: float,
    thickness: float,
    seed: float,
) -> None:
    """Dramatic plank-buttress fin radiating from trunk down through Z=0 to -root_depth."""
    rdir = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    sdir = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
    # 7 vertical stations from buried root bottom to high trunk merge
    zs = [
        -root_depth,
        -root_depth * 0.55,
        -root_depth * 0.18,
        0.02,
        top_z * 0.30,
        top_z * 0.64,
        top_z,
    ]
    # Concave sweeping plank outer edge profile (wide dramatic buttress flare, steady buried anchor)
    outer_rs = [
        reach_bottom,
        lerp(reach_bottom, reach_ground, 0.55),
        reach_ground * 0.96,
        reach_ground,
        reach_ground * 0.56,
        reach_ground * 0.30,
        0.14,
    ]
    # Half-widths (narrow blade-like plank buttress with crisp beveled ridge)
    thks = [
        thickness * 0.85,
        thickness * 0.96,
        thickness * 1.02,
        thickness * 1.00,
        thickness * 0.78,
        thickness * 0.54,
        thickness * 0.30,
    ]
    rings = []
    for idx, (z, ro, hw) in enumerate(zip(zs, outer_rs, thks)):
        j = 1.0 + 0.06 * (hash1(seed + idx * 5.3, 2.1) - 0.5)
        ro *= j
        inner_r = 0.06
        # 5-vertex streamlined plank cross-section (inner sides, outer bevels, crisp ridge) -> lean tri budget!
        pts = [
            rdir * inner_r - sdir * (hw * 0.95),
            rdir * lerp(inner_r, ro, 0.72) - sdir * (hw * 0.78),
            rdir * (ro + hw * 0.32),
            rdir * lerp(inner_r, ro, 0.72) + sdir * (hw * 0.78),
            rdir * inner_r + sdir * (hw * 0.95),
        ]
        rings.append([bm.verts.new(Vector((p.x, p.y, z))) for p in pts])

    sides = len(rings[0])
    c_start, c_end = (0.78, 0.77, 0.71), (0.70, 0.73, 0.65)
    for idx in range(len(rings) - 1):
        z0, z1 = zs[idx], zs[idx + 1]
        v0, v1 = (z0 + root_depth) * 0.45, (z1 + root_depth) * 0.45
        c0 = _bark_vcol(z0, root_depth, c_start, c_end, idx / (len(rings) - 1))
        c1 = _bark_vcol(z1, root_depth, c_start, c_end, (idx + 1) / (len(rings) - 1))
        ctr = rdir * ((outer_rs[idx] + outer_rs[idx + 1]) * 0.25) + Vector((0.0, 0.0, (z0 + z1) * 0.5))
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb, vc, vd = rings[idx][si], rings[idx][sj], rings[idx + 1][sj], rings[idx + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - ctr,
                0,
                uv_layer,
                col_layer,
                ((si / sides, v0), ((si + 1) / sides, v0), ((si + 1) / sides, v1), (si / sides, v1)),
                (c0, c0, c1, c1),
            )

    # Bottom cap at -root_depth & top cap inside trunk
    bctr = bm.verts.new(rdir * (outer_rs[0] * 0.5) + Vector((0.0, 0.0, -root_depth)))
    cb = _bark_vcol(-root_depth, root_depth, c_start, c_end, 0.0)
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm, (rings[0][sj], rings[0][si], bctr), Vector((0.0, 0.0, -1.0)), 0, uv_layer, col_layer,
            ((0.2, 0.0), (0.8, 0.0), (0.5, 0.2)), (cb, cb, cb),
        )
    tctr = bm.verts.new(rdir * (outer_rs[-1] * 0.5) + Vector((0.0, 0.0, top_z + 0.08)))
    ct = _bark_vcol(top_z, root_depth, c_start, c_end, 1.0)
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm, (rings[-1][si], rings[-1][sj], tctr), Vector((0.0, 0.0, 1.0)), 0, uv_layer, col_layer,
            ((0.2, 1.0), (0.8, 1.0), (0.5, 1.0)), (ct, ct, ct),
        )


def _add_leaf_cushion(
    bm_out: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radii: tuple[float, float, float],
    crown_xy: tuple[float, float],
    crown_r: float,
    z_range: tuple[float, float],
    tone: float,
    warm_shift: float,
    seed: float,
    shade_tint: tuple[float, float, float] = (0.76, 0.90, 1.08),
    sun_tint: tuple[float, float, float] = (1.10, 1.08, 0.74),
    flat_umbrella: bool = False,
) -> None:
    """Sculpted subdivisions=2 faceted rainforest leaf cushion (~100-130 tris)."""
    rx, ry, rz = radii
    bm_t = bmesh.new()
    bmesh.ops.create_icosphere(bm_t, subdivisions=2, radius=1.0)

    p1, p2, p3 = hash1(seed, 1.3) * math.tau, hash1(seed, 2.7) * math.tau, hash1(seed, 3.9) * math.tau
    p4, p5 = hash1(seed, 4.5) * math.tau, hash1(seed, 6.1) * math.tau
    for v in bm_t.verts:
        x, y, z = v.co.x, v.co.y, v.co.z
        ang = math.atan2(y, x)
        lobe = 1.0 + 0.11 * math.sin(ang * 2.0 + p1) + 0.08 * math.cos(ang * 3.0 + p2) + 0.04 * math.sin(ang * 4.0 + p3)
        wave = 1.0 + 0.05 * math.sin(x * 2.4 + p4) * math.cos(y * 2.3 + p5)
        shoulder = 1.0 + 0.14 * math.exp(-((z + 0.18) / 0.45) ** 2)
        z_s = z * (0.68 if z < 0.0 else (0.90 if flat_umbrella else 1.02))
        v.co = Vector((x * rx * lobe * shoulder * wave, y * ry * lobe * shoulder * wave, z_s * rz * wave))

    planes = [
        (
            Vector(((hash1(seed, 5.1) - 0.5) * 0.28, (hash1(seed, 5.7) - 0.5) * 0.28, -1.0)).normalized(),
            rz * lerp(0.58, 0.68, hash1(seed, 6.8)),
        ),
        (
            Vector((lerp(0.14, 0.28, hash1(seed, 7.1)), lerp(0.08, 0.20, hash1(seed, 7.4)), 0.95)).normalized(),
            rz * lerp(0.78 if flat_umbrella else 0.85, 0.86 if flat_umbrella else 0.93, hash1(seed, 7.7)),
        ),
    ]
    byaw = hash1(seed, 7.9) * math.tau
    for ci in range(3):
        a = byaw + (ci / 3.0) * math.tau + (hash1(seed + ci * 9.1, 8.3) - 0.5) * 0.4
        elev = lerp(-0.08, 0.36, hash1(seed + ci * 13.7, 9.1))
        nv = Vector((math.cos(a) * math.cos(elev), math.sin(a) * math.cos(elev), math.sin(elev))).normalized()
        er = math.sqrt((nv.x * rx) ** 2 + (nv.y * ry) ** 2 + (nv.z * rz) ** 2)
        planes.append((nv, er * lerp(0.86, 0.94, hash1(seed + ci * 17.3, 10.7))))

    for nv, cd in planes:
        ret = bmesh.ops.bisect_plane(
            bm_t, geom=bm_t.verts[:] + bm_t.edges[:] + bm_t.faces[:],
            plane_co=nv * cd, plane_no=nv, clear_outer=True, clear_inner=False,
        )
        ce = [e for e in ret["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        if ce:
            bmesh.ops.contextual_create(bm_t, geom=ce)

    bmesh.ops.remove_doubles(bm_t, verts=bm_t.verts[:], dist=min(0.06, min(rx, ry, rz) * 0.05))
    bmesh.ops.triangulate(bm_t, faces=bm_t.faces[:], quad_method="BEAUTY", ngon_method="BEAUTY")
    bmesh.ops.recalc_face_normals(bm_t, faces=bm_t.faces[:])

    vmap = {v: bm_out.verts.new(v.co + center) for v in bm_t.verts}
    z0, z1 = z_range
    cx, cy = crown_xy
    sun_dir = Vector((0.42, -0.32, 0.85)).normalized()
    for f in bm_t.faces:
        if len(f.verts) < 3:
            continue
        fn = f.normal.normalized()
        nverts = tuple(vmap[v] for v in f.verts)
        uvs, cols = [], []
        for v in f.verts:
            wp = v.co + center
            uvs.append(((math.atan2(v.co.y, v.co.x) / math.tau + 0.5) * 0.88 + 0.06, clamp01((v.co.z / max(rz, 0.1) + 0.9) / 1.8) * 0.88 + 0.06))
            gh = clamp01((wp.z - z0) / max(z1 - z0, 0.1))
            lh = clamp01((v.co.z / max(rz, 0.1) + 0.72) / 1.56)
            ub = clamp01((fn.z + 0.85) / 1.85)
            ro = clamp01(math.hypot(wp.x - cx, wp.y - cy) / max(crown_r, 0.5))
            sb = clamp01(fn.dot(sun_dir) * 0.5 + 0.5)
            lmix = clamp01(0.28 * gh + 0.28 * lh + 0.24 * ub + 0.10 * ro + 0.10 * sb)
            val = lerp(0.58, 0.84, lmix) * tone
            warm = clamp01(0.48 * ub + 0.30 * gh + 0.22 * lh + warm_shift * 0.36)
            r = val * lerp(shade_tint[0], sun_tint[0], warm)
            g = val * lerp(shade_tint[1], sun_tint[1], warm)
            b = val * lerp(shade_tint[2], sun_tint[2], warm)
            cols.append(safe_vcol(r, g, b, min_luma=0.56, max_luma=0.84))
        _add_face_outward(bm_out, nverts, fn, 1, uv_layer, col_layer, tuple(uvs), tuple(cols))
    bm_t.free()


def _add_palm_frond(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    yaw: float,
    length: float,
    rise: float,
    droop: float,
    max_width: float,
    tone: float,
    seed: float,
) -> None:
    """Solid closed 3D opaque graphic palm frond: thick V-creased midrib + bold scalloped leaflet lobes (~188 tris)."""
    rad = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))

    # Short petiole stem anchoring cleanly into crownshaft
    pet_pts = [
        origin,
        origin + rad * (length * 0.11) + Vector((0.0, 0.0, rise * 0.34)),
    ]
    _add_tube(
        bm, uv_layer, col_layer, pet_pts, [0.068, 0.056], sides=4, mat_idx=1, seed=seed,
        c_start=(0.64, 0.74, 0.54), c_end=(0.72, 0.80, 0.55), cap_bottom=True, cap_top=True,
    )

    # Continuous 15-station solid 3D V-creased blade with bold alternating scalloped leaflet lobes & V-notches!
    # 6-vertex cross section: top spine ridge, L inner crease, L leaflet tip, bottom keel, R leaflet tip, R inner crease
    # 14 segs * 6 quads * 2 tris + 12 cap tris = 180 tris + 16 petiole = ~196 tris per frond!
    n_st = 15
    centers, ts = [], []
    for i in range(n_st):
        t = i / (n_st - 1)
        ts.append(t)
        s = length * lerp(0.09, 1.0, t)
        z = rise * math.sin(lerp(0.09, 1.0, t) * math.pi * 0.68) - droop * (t ** 2.1)
        sway = math.sin(t * math.pi) * (hash1(seed, 1.7) - 0.5) * 0.24
        centers.append(origin + rad * s + side * sway + Vector((0.0, 0.0, z)))

    rings = []
    for i in range(n_st):
        t = ts[i]
        tang = (centers[i + 1] - centers[i]).normalized() if i < n_st - 1 else (centers[i] - centers[i - 1]).normalized()
        s_vec = Vector((0.0, 0.0, 1.0)).cross(tang)
        s_vec = s_vec.normalized() if s_vec.length > 1e-4 else side
        up_vec = tang.cross(s_vec).normalized()

        # Broad palm silhouette envelope widest around t=0.45, tapering gracefully at base & tip
        env = math.sin(clamp01(t * 0.94 + 0.04) * math.pi) ** 0.62
        # Alternating bold leaflet lobe peaks (odd stations) and crisp deep V-notches (even interior stations)
        is_notch = (i % 2 == 0) and (0 < i < n_st - 1)
        scallop_l = 0.42 if is_notch else 1.0
        scallop_r = 0.42 if is_notch else 1.0
        jitter = lerp(0.93, 1.07, hash1(seed + i * 4.3, 2.7))

        hw_l = max(0.09, max_width * env * scallop_l * jitter)
        hw_r = max(0.09, max_width * env * scallop_r * jitter)
        th = lerp(0.082, 0.034, t)
        # Signature coconut-palm V-droop: leaflet wings slope gracefully downward off the central midrib!
        v_droop = lerp(0.10, 0.34, env) * (0.48 if is_notch else 1.0)
        # Sweep lobe tips slightly forward along frond direction for authentic palm feather angle
        fwd = tang * (0.14 * env * (0.0 if is_notch else 1.0))

        c = centers[i]
        pts = [
            c + up_vec * (th * 0.95),                                                      # 0: top midrib ridge
            c + s_vec * (hw_l * 0.46) + up_vec * (th * 0.35 - v_droop * 0.32) + fwd * 0.4, # 1: L upper wing
            c + s_vec * hw_l - up_vec * v_droop + fwd,                                     # 2: L leaflet edge
            c - up_vec * (th * 0.95),                                                      # 3: bottom keel
            c - s_vec * hw_r - up_vec * v_droop + fwd,                                     # 4: R leaflet edge
            c - s_vec * (hw_r * 0.46) + up_vec * (th * 0.35 - v_droop * 0.32) + fwd * 0.4, # 5: R upper wing
        ]
        rings.append([bm.verts.new(p) for p in pts])

    us = (0.50, 0.28, 0.08, 0.50, 0.92, 0.72)
    for i in range(n_st - 1):
        t0, t1 = ts[i], ts[i + 1]
        mid = (centers[i] + centers[i + 1]) * 0.5
        # Sunlit chartreuse-palm top ridge -> rich tropical emerald wings -> cool viridian keel underside
        c_top0 = safe_vcol(lerp(0.76, 0.86, t0) * tone, lerp(0.84, 0.91, t0) * tone, lerp(0.54, 0.50, t0) * tone, 0.58, 0.84)
        c_top1 = safe_vcol(lerp(0.76, 0.86, t1) * tone, lerp(0.84, 0.91, t1) * tone, lerp(0.54, 0.50, t1) * tone, 0.58, 0.84)
        c_edg0 = safe_vcol(lerp(0.68, 0.80, t0) * tone, lerp(0.80, 0.88, t0) * tone, lerp(0.56, 0.52, t0) * tone, 0.57, 0.82)
        c_edg1 = safe_vcol(lerp(0.68, 0.80, t1) * tone, lerp(0.80, 0.88, t1) * tone, lerp(0.56, 0.52, t1) * tone, 0.57, 0.82)
        c_und0 = safe_vcol(0.52 * tone, 0.70 * tone, 0.66 * tone, 0.56, 0.72)
        c_und1 = safe_vcol(0.52 * tone, 0.70 * tone, 0.66 * tone, 0.56, 0.72)
        rc0 = (c_top0, c_top0, c_edg0, c_und0, c_edg0, c_top0)
        rc1 = (c_top1, c_top1, c_edg1, c_und1, c_edg1, c_top1)
        for k in range(6):
            kn = (k + 1) % 6
            va, vb, vc, vd = rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm, (va, vb, vc, vd), fc - mid, 1, uv_layer, col_layer,
                ((us[k], 0.08 + 0.84 * t0), (us[kn], 0.08 + 0.84 * t0), (us[kn], 0.08 + 0.84 * t1), (us[k], 0.08 + 0.84 * t1)),
                (rc0[k], rc0[kn], rc1[kn], rc1[k]),
            )

    bdir = (centers[0] - centers[1]).normalized()
    bctr = bm.verts.new(centers[0] + bdir * 0.05)
    cb = safe_vcol(0.58 * tone, 0.72 * tone, 0.58 * tone, 0.56, 0.74)
    for k in range(6):
        kn = (k + 1) % 6
        _add_face_outward(bm, (rings[0][kn], rings[0][k], bctr), bdir, 1, uv_layer, col_layer, ((0.5, 0.08), (0.3, 0.08), (0.5, 0.05)), (cb, cb, cb))
    tdir = (centers[-1] - centers[-2]).normalized()
    tip = bm.verts.new(centers[-1] + tdir * 0.20 - Vector((0.0, 0.0, 0.08)))
    ct = safe_vcol(0.84 * tone, 0.90 * tone, 0.52 * tone, 0.60, 0.84)
    for k in range(6):
        kn = (k + 1) % 6
        _add_face_outward(bm, (rings[-1][k], rings[-1][kn], tip), tdir, 1, uv_layer, col_layer, ((0.5, 0.92), (0.3, 0.92), (0.5, 0.98)), (ct, ct, ct))


def _add_banana_frond(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    yaw: float,
    length: float,
    rise: float,
    droop: float,
    max_width: float,
    tone: float,
    seed: float,
) -> None:
    """Solid closed 3D broad tropical banana/palmetto paddle frond with central midrib & wind-split notches (~148 tris)."""
    rad = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))

    # Petiole stalk connecting trunk to blade base
    pet_pts = [
        origin,
        origin + rad * (length * 0.14) + Vector((0.0, 0.0, rise * 0.34)),
        origin + rad * (length * 0.26) + Vector((0.0, 0.0, rise * 0.58)),
    ]
    _add_tube(
        bm, uv_layer, col_layer, pet_pts, [0.068, 0.056, 0.048], sides=4, mat_idx=1, seed=seed,
        c_start=(0.64, 0.72, 0.55), c_end=(0.72, 0.80, 0.56), cap_bottom=True, cap_top=True,
    )

    # Broad 3D paddle blade: 10 lengthwise stations, 6-vert cross section (top ridge, L shoulder, L edge, bottom keel, R edge, R shoulder)
    n_st = 10
    notch_l = {3, 7}
    notch_r = {4, 8}
    rings = []
    centers = []
    ts = []
    for i in range(n_st):
        t = i / (n_st - 1)
        ts.append(t)
        s = length * lerp(0.22, 1.0, t)
        z = rise * math.sin(lerp(0.22, 1.0, t) * math.pi * 0.66) - droop * (t ** 2.2)
        sway = math.sin(t * math.pi) * (hash1(seed, 2.3) - 0.5) * 0.16
        c = origin + rad * s + side * sway + Vector((0.0, 0.0, z))
        centers.append(c)

    for i in range(n_st):
        t = ts[i]
        tang = (centers[i + 1] - centers[i]).normalized() if i < n_st - 1 else (centers[i] - centers[i - 1]).normalized()
        s_vec = Vector((0.0, 0.0, 1.0)).cross(tang)
        s_vec = s_vec.normalized() if s_vec.length > 1e-4 else side
        up_vec = tang.cross(s_vec).normalized()

        # Broad tropical paddle silhouette with stylized wind-split notches
        env = math.sin(clamp01(t * 0.94 + 0.04) * math.pi) ** 0.58
        hw_base = max_width * 0.5 * max(0.14, env)
        hw_l = hw_base * (0.46 if i in notch_l else 1.0)
        hw_r = hw_base * (0.46 if i in notch_r else 1.0)
        th = lerp(0.075, 0.036, t)
        curl = lerp(0.04, 0.14, env)

        c = centers[i]
        # 6-vertex closed cross-section with crisp central midrib ridge and underside keel
        pts = [
            c + up_vec * (th * 0.95),                                      # 0: top midrib ridge
            c + s_vec * (hw_l * 0.56) + up_vec * (th * 0.55 - curl * 0.25),# 1: left upper shoulder
            c + s_vec * hw_l - up_vec * (curl * 0.90),                     # 2: left blade edge
            c - up_vec * (th * 0.85),                                      # 3: bottom midrib keel
            c - s_vec * hw_r - up_vec * (curl * 0.90),                     # 4: right blade edge
            c - s_vec * (hw_r * 0.56) + up_vec * (th * 0.55 - curl * 0.25),# 5: right upper shoulder
        ]
        rings.append([bm.verts.new(p) for p in pts])

    # Colors: vivid sunlit banana-lime upper faces -> cool shaded forest-teal undersides
    for i in range(n_st - 1):
        t0, t1 = ts[i], ts[i + 1]
        mid = (centers[i] + centers[i + 1]) * 0.5
        c_top0 = safe_vcol(lerp(0.74, 0.86, t0) * tone, lerp(0.84, 0.92, t0) * tone, lerp(0.56, 0.54, t0) * tone, 0.58, 0.84)
        c_top1 = safe_vcol(lerp(0.74, 0.86, t1) * tone, lerp(0.84, 0.92, t1) * tone, lerp(0.56, 0.54, t1) * tone, 0.58, 0.84)
        c_edg0 = safe_vcol(lerp(0.68, 0.80, t0) * tone, lerp(0.80, 0.88, t0) * tone, lerp(0.58, 0.56, t0) * tone, 0.57, 0.82)
        c_edg1 = safe_vcol(lerp(0.68, 0.80, t1) * tone, lerp(0.80, 0.88, t1) * tone, lerp(0.58, 0.56, t1) * tone, 0.57, 0.82)
        c_und0 = safe_vcol(0.55 * tone, 0.70 * tone, 0.68 * tone, 0.56, 0.72)
        c_und1 = safe_vcol(0.55 * tone, 0.70 * tone, 0.68 * tone, 0.56, 0.72)
        rc0 = (c_top0, c_top0, c_edg0, c_und0, c_edg0, c_top0)
        rc1 = (c_top1, c_top1, c_edg1, c_und1, c_edg1, c_top1)
        us = (0.50, 0.25, 0.08, 0.50, 0.92, 0.75)
        for k in range(6):
            kn = (k + 1) % 6
            va, vb, vc, vd = rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm, (va, vb, vc, vd), fc - mid, 1, uv_layer, col_layer,
                ((us[k], 0.08 + 0.84 * t0), (us[kn], 0.08 + 0.84 * t0), (us[kn], 0.08 + 0.84 * t1), (us[k], 0.08 + 0.84 * t1)),
                (rc0[k], rc0[kn], rc1[kn], rc1[k]),
            )

    # Closed base cap & tapered tip cap
    bdir = (centers[0] - centers[1]).normalized()
    bctr = bm.verts.new(centers[0] + bdir * 0.05)
    cb = safe_vcol(0.60 * tone, 0.72 * tone, 0.60 * tone, 0.56, 0.76)
    for k in range(6):
        kn = (k + 1) % 6
        _add_face_outward(bm, (rings[0][kn], rings[0][k], bctr), bdir, 1, uv_layer, col_layer, ((0.5, 0.08), (0.3, 0.08), (0.5, 0.05)), (cb, cb, cb))
    tdir = (centers[-1] - centers[-2]).normalized()
    tip = bm.verts.new(centers[-1] + tdir * 0.16 - Vector((0.0, 0.0, 0.05)))
    ct = safe_vcol(0.84 * tone, 0.90 * tone, 0.54 * tone, 0.60, 0.84)
    for k in range(6):
        kn = (k + 1) % 6
        _add_face_outward(bm, (rings[-1][k], rings[-1][kn], tip), tdir, 1, uv_layer, col_layer, ((0.5, 0.92), (0.3, 0.92), (0.5, 0.98)), (ct, ct, ct))


# ---------------------------------------------------------------------------
# 4 Iconic Jungle Trees
# ---------------------------------------------------------------------------


def _finalize_obj(name: str, bm: bmesh.types.BMesh, bark_mat, leaf_mat) -> bpy.types.Object:
    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY")
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(bark_mat)
    obj.data.materials.append(leaf_mat)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


def build_jungle_1_kapok(bark_mat, leaf_mat) -> tuple[bpy.types.Object, float]:
    """pp_jungle_1: Towering Buttressed Rainforest Kapok (~13.2 m, buried root -2.80 m)."""
    root_depth = 2.80
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # 1) Tall gently sweeping mossy trunk (12-sided) plunging to Z = -2.80 m
    trunk_pts = [
        Vector((0.00, 0.00, -2.80)), Vector((0.00, 0.00, -1.85)), Vector((0.00, 0.00, -0.85)),
        Vector((0.00, 0.00, 0.00)), Vector((0.04, -0.02, 1.35)), Vector((0.12, -0.04, 2.90)),
        Vector((0.18, 0.02, 4.70)), Vector((0.14, 0.07, 6.60)), Vector((0.05, 0.06, 8.35)),
        Vector((-0.02, 0.04, 9.75)),
    ]
    trunk_r = [0.66, 0.70, 0.74, 0.68, 0.56, 0.47, 0.41, 0.37, 0.33, 0.27]
    _add_tube(
        bm, uv, col, trunk_pts, trunk_r, sides=12, mat_idx=0, seed=101.0,
        c_start=(0.80, 0.79, 0.73), c_end=(0.74, 0.76, 0.69),
        root_depth=root_depth, root_lobes=6, lobe_phase=0.25, flatten_bottom_z=-root_depth,
    )

    # 2) 6 dramatic sweeping plank-buttress fins from Z = 2.60 m down to Z = -2.80 m
    for bi in range(6):
        yaw = (bi / 6.0) * math.tau + 0.22 + (hash1(131.0 + bi * 7.1, 3.3) - 0.5) * 0.16
        _add_buttress_fin(
            bm, uv, col, yaw=yaw, root_depth=root_depth,
            top_z=lerp(2.25, 2.75, hash1(141.0 + bi * 5.7, 2.1)),
            reach_ground=lerp(1.55, 1.95, hash1(151.0 + bi * 8.3, 4.7)),
            reach_bottom=lerp(1.20, 1.48, hash1(161.0 + bi * 6.9, 5.1)),
            thickness=lerp(0.18, 0.24, hash1(171.0 + bi * 4.3, 6.2)),
            seed=180.0 + bi * 19.0,
        )

    # 3) 6 wide cantilevered high canopy limbs + 6 secondary forks
    limb_specs = [
        (0.15, 4.6, 11.0, 0.23), (1.18, 4.3, 11.4, 0.22), (2.25, 4.7, 10.9, 0.23),
        (3.30, 4.4, 11.2, 0.22), (4.35, 4.5, 10.8, 0.22), (5.38, 4.2, 11.3, 0.21),
    ]
    vine_anchors: list[tuple[Vector, Vector]] = []
    for li, (ang, reach, tip_z, r0) in enumerate(limb_specs):
        d = Vector((math.cos(ang), math.sin(ang), 0.0))
        s = Vector((-math.sin(ang), math.cos(ang), 0.0))
        z_start = lerp(7.9, 9.1, (li % 3) / 2.0)
        p0 = Vector((0.04, 0.05, z_start))
        p1 = p0 + d * (reach * 0.36) + s * 0.18 + Vector((0.0, 0.0, (tip_z - z_start) * 0.45))
        p2 = p0 + d * (reach * 0.72) - s * 0.12 + Vector((0.0, 0.0, (tip_z - z_start) * 0.82))
        p3 = p0 + d * reach + Vector((0.0, 0.0, tip_z - z_start))
        _add_tube(bm, uv, col, [p0, p1, p2, p3], [r0, r0 * 0.76, r0 * 0.54, r0 * 0.34], sides=5, seed=210.0 + li * 17.0)
        # Secondary fork off each limb
        f_ang = ang + (0.48 if li % 2 == 0 else -0.48)
        fd = Vector((math.cos(f_ang), math.sin(f_ang), 0.0))
        fp0 = p1.lerp(p2, 0.55)
        fp1 = fp0 + fd * 1.15 + Vector((0.0, 0.0, 0.55))
        fp2 = fp0 + fd * 2.15 + Vector((0.0, 0.0, 0.92))
        _add_tube(bm, uv, col, [fp0, fp1, fp2], [r0 * 0.55, r0 * 0.38, r0 * 0.24], sides=4, seed=310.0 + li * 23.0)
        if li in (0, 2, 3, 5):
            # Vine connects cleanly from limb underside back into upper trunk (zero floating ends!)
            vine_anchors.append((p1.lerp(p2, 0.42), Vector((0.08, 0.03, z_start - lerp(2.2, 3.8, li / 6.0)))))

    # 4) 4 thick sculpted opaque hanging liana vine loops connected at both ends
    for vi, (a_top, a_trunk) in enumerate(vine_anchors):
        v_pts = []
        v_rads = []
        for k in range(7):
            t = k / 6.0
            p = a_top.lerp(a_trunk, t)
            sag = math.sin(t * math.pi) * lerp(1.45, 2.35, hash1(410.0 + vi * 7.3, 1.9))
            sway_dir = (a_top - a_trunk).cross(Vector((0.0, 0.0, 1.0))).normalized()
            p += Vector((0.0, 0.0, -sag)) + sway_dir * (math.sin(t * math.pi) * 0.32 * (1 if vi % 2 == 0 else -1))
            v_pts.append(p)
            v_rads.append(lerp(0.068, 0.056, abs(t - 0.5) * 2.0))
        _add_tube(
            bm, uv, col, v_pts, v_rads, sides=4, mat_idx=0, seed=450.0 + vi * 13.0,
            c_start=(0.66, 0.74, 0.58), c_end=(0.62, 0.70, 0.56), cap_bottom=True, cap_top=True,
        )

    # 5) Broad stately flat-topped rainforest umbrella: 15 overlapping subdivisions=2 leaf cushions
    puffs = [
        # Central emergent crown domes (3)
        (Vector((0.0, 0.0, 12.15)), (2.45, 2.35, 1.15), 1.03, 0.42),
        (Vector((1.65, -0.85, 11.95)), (2.15, 1.95, 1.05), 1.01, 0.34),
        (Vector((-1.75, 0.70, 11.85)), (2.10, 1.95, 1.04), 0.98, 0.14),
        # Outer umbrella ring (6 main cantilevered pads)
        (Vector((4.35, 0.70, 11.20)), (2.05, 1.85, 0.96), 1.00, 0.28),
        (Vector((1.75, 3.85, 11.45)), (2.00, 1.85, 0.95), 0.95, -0.10),
        (Vector((-2.75, 3.45, 11.05)), (2.05, 1.85, 0.96), 0.93, -0.22),
        (Vector((-4.25, -0.65, 11.30)), (2.00, 1.85, 0.95), 0.95, -0.14),
        (Vector((-1.55, -3.95, 10.95)), (1.95, 1.80, 0.92), 0.97, 0.08),
        (Vector((2.65, -3.35, 11.35)), (1.95, 1.80, 0.94), 1.00, 0.24),
        # Secondary interstitial & tiered lower canopy pads (6) -> 15 total
        (Vector((3.20, 2.75, 10.70)), (1.65, 1.55, 0.84), 0.96, 0.06),
        (Vector((-0.60, 4.10, 10.65)), (1.60, 1.50, 0.82), 0.91, -0.26),
        (Vector((-3.85, 1.75, 10.55)), (1.65, 1.50, 0.84), 0.92, -0.20),
        (Vector((-3.10, -2.75, 10.45)), (1.60, 1.48, 0.82), 0.94, -0.06),
        (Vector((0.85, -3.85, 10.60)), (1.62, 1.50, 0.82), 0.97, 0.16),
        (Vector((3.85, -1.65, 10.75)), (1.62, 1.50, 0.84), 0.99, 0.26),
    ]
    z0 = min(c.z - r[2] for c, r, _, _ in puffs)
    z1 = max(c.z + r[2] for c, r, _, _ in puffs)
    cr = max(math.hypot(c.x, c.y) + max(r[0], r[1]) for c, r, _, _ in puffs)
    for pi, (ctr, rads, tone, ws) in enumerate(puffs):
        _add_leaf_cushion(
            bm, uv, col, ctr, rads, (0.0, 0.0), cr, (z0, z1), tone, ws, 501.0 + pi * 37.0,
            shade_tint=(0.74, 0.92, 1.04), sun_tint=(1.08, 1.12, 0.72), flat_umbrella=True,
        )

    return _finalize_obj("pp_jungle_1", bm, bark_mat, leaf_mat), root_depth


def build_jungle_2_palm(bark_mat, leaf_mat) -> tuple[bpy.types.Object, float]:
    """pp_jungle_2: Sweeping Curved Coconut / Rainforest Palm (~10.2 m, buried root -2.20 m)."""
    root_depth = 2.20
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # 1) Graceful S-curved 10-sided ringed trunk + swollen fibrous root bulb to -2.20 m
    n_rings = 22
    t_pts, t_rads, r_steps = [], [], []
    for i in range(n_rings):
        t = i / (n_rings - 1)
        z = lerp(-root_depth, 7.85, t)
        if z <= 0.0:
            # Swollen fibrous root bulb below and at ground collar
            u_g = smoothstep(-root_depth, 0.0, z)
            x, y = 0.0, 0.0
            rad = lerp(0.42, 0.54, math.sin(u_g * math.pi * 0.75))
            step = 1.0
        else:
            h = z / 7.85
            # Iconic sweeping tropical S-curve leaning outward then curving upright
            x = 1.78 * math.sin(h * math.pi * 0.72) + 0.34 * (h ** 2)
            y = 0.34 * math.sin(h * math.pi * 1.15)
            rad = lerp(0.46, 0.21, h ** 0.72)
            # Subtle stepped palm-ring collars along the stem
            step = 1.06 if (i % 2 == 0) else 0.94
        t_pts.append(Vector((x, y, z)))
        t_rads.append(rad)
        r_steps.append(step)

    _add_tube(
        bm, uv, col, t_pts, t_rads, sides=10, mat_idx=0, seed=202.0,
        c_start=(0.76, 0.74, 0.68), c_end=(0.82, 0.80, 0.72),
        root_depth=root_depth, root_lobes=5, lobe_phase=0.4, flatten_bottom_z=-root_depth,
        uv_v_scale=0.65, ring_steps=r_steps,
    )

    # 2) Green-olive sculpted crownshaft
    crown_base = t_pts[-1]
    cs_pts = [
        crown_base - Vector((0.02, 0.0, 0.10)),
        crown_base + Vector((0.06, 0.02, 0.34)),
        crown_base + Vector((0.10, 0.03, 0.72)),
        crown_base + Vector((0.12, 0.04, 0.98)),
    ]
    _add_tube(
        bm, uv, col, cs_pts, [0.22, 0.27, 0.25, 0.16], sides=10, mat_idx=1, seed=222.0,
        c_start=(0.66, 0.76, 0.56), c_end=(0.74, 0.84, 0.56), cap_bottom=True, cap_top=True,
    )

    # 3) Cluster of 6 chunky faceted coconuts tucked snugly beneath the crown
    coco_hub = cs_pts[1] + Vector((0.0, 0.0, -0.04))
    for ci in range(6):
        ang = (ci / 6.0) * math.tau + 0.3
        pos = coco_hub + Vector((math.cos(ang) * 0.29, math.sin(ang) * 0.29, -0.06 + (ci % 2) * 0.08))
        bm_c = bmesh.new()
        bmesh.ops.create_icosphere(bm_c, subdivisions=1, radius=1.0)
        for v in bm_c.verts:
            v.co = Vector((v.co.x * 0.16, v.co.y * 0.16, v.co.z * 0.20))
        bmesh.ops.recalc_face_normals(bm_c, faces=bm_c.faces[:])
        vm = {v: bm.verts.new(v.co + pos) for v in bm_c.verts}
        for f in bm_c.faces:
            fn = f.normal.normalized()
            c_co = safe_vcol(lerp(0.60, 0.78, fn.z * 0.5 + 0.5), lerp(0.56, 0.72, fn.z * 0.5 + 0.5), 0.50, 0.56, 0.78)
            _add_face_outward(
                bm, tuple(vm[v] for v in f.verts), fn, 0, uv, col,
                ((0.3, 0.3), (0.6, 0.3), (0.45, 0.6)), (c_co, c_co, c_co),
            )
        bm_c.free()

    # 4) 11 bold, thick, gracefully arching 3D sculpted palm fronds in two spiral whorls
    crown_top = cs_pts[2] + Vector((0.0, 0.0, 0.12))
    # Upper whorl (5 fronds: higher arch, vibrant sunlit chartreuse-palm crown)
    for fi in range(5):
        yaw = (fi / 5.0) * math.tau + 0.25
        _add_palm_frond(
            bm, uv, col, origin=crown_top + Vector((0.0, 0.0, 0.14)), yaw=yaw,
            length=lerp(3.15, 3.65, hash1(260.0 + fi * 5.3, 1.7)),
            rise=lerp(1.55, 1.90, hash1(270.0 + fi * 7.1, 2.3)),
            droop=lerp(1.55, 1.95, hash1(280.0 + fi * 3.9, 3.1)),
            max_width=lerp(0.95, 1.12, hash1(290.0 + fi * 6.7, 4.1)),
            tone=1.02, seed=300.0 + fi * 19.0,
        )
    # Lower whorl (6 fronds: wider spread, gracefully drooping, rich emerald-viridian)
    for fi in range(6):
        yaw = (fi / 6.0) * math.tau + 0.62
        _add_palm_frond(
            bm, uv, col, origin=crown_top - Vector((0.0, 0.0, 0.08)), yaw=yaw,
            length=lerp(3.55, 4.10, hash1(360.0 + fi * 4.7, 5.1)),
            rise=lerp(0.85, 1.20, hash1(370.0 + fi * 6.3, 6.2)),
            droop=lerp(2.25, 2.75, hash1(380.0 + fi * 8.1, 7.3)),
            max_width=lerp(1.02, 1.22, hash1(390.0 + fi * 5.9, 8.4)),
            tone=0.94, seed=400.0 + fi * 23.0,
        )

    return _finalize_obj("pp_jungle_2", bm, bark_mat, leaf_mat), root_depth


def build_jungle_3_banyan(bark_mat, leaf_mat) -> tuple[bpy.types.Object, float]:
    """pp_jungle_3: Gnarled Strangler Fig / Jungle Banyan (~9.5 m, buried root -2.50 m)."""
    root_depth = 2.50
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # 1) Twisted gnarled central trunk + wide grounded root buttress base to -2.50 m
    t_pts = [
        Vector((0.00, 0.00, -2.50)), Vector((0.00, 0.00, -1.65)), Vector((0.00, 0.00, -0.70)),
        Vector((0.00, 0.00, 0.00)), Vector((0.12, -0.08, 1.10)), Vector((-0.08, 0.10, 2.35)),
        Vector((0.08, 0.04, 3.65)), Vector((-0.04, -0.05, 4.95)),
    ]
    t_rads = [0.78, 0.82, 0.86, 0.78, 0.60, 0.50, 0.44, 0.34]
    _add_tube(
        bm, uv, col, t_pts, t_rads, sides=12, mat_idx=0, seed=303.0,
        c_start=(0.74, 0.74, 0.68), c_end=(0.70, 0.73, 0.65),
        root_depth=root_depth, root_lobes=7, lobe_phase=0.5, flatten_bottom_z=-root_depth,
    )

    # 2) 5 crooked spreading primary limbs + 6 secondary branches
    boughs = [
        (0.20, 3.65, 6.25, 0.25, 3.55),
        (1.45, 3.40, 6.55, 0.24, 3.85),
        (2.65, 3.75, 6.10, 0.25, 3.45),
        (3.95, 3.50, 6.40, 0.24, 3.70),
        (5.15, 3.30, 6.65, 0.23, 3.95),
    ]
    prop_starts: list[tuple[Vector, float]] = []
    for bi, (ang, reach, tip_z, r0, z_st) in enumerate(boughs):
        d = Vector((math.cos(ang), math.sin(ang), 0.0))
        s = Vector((-math.sin(ang), math.cos(ang), 0.0))
        p0 = Vector((0.04, 0.02, z_st))
        p1 = p0 + d * (reach * 0.38) + s * 0.28 + Vector((0.0, 0.0, (tip_z - z_st) * 0.34))
        p2 = p0 + d * (reach * 0.72) - s * 0.22 + Vector((0.0, 0.0, (tip_z - z_st) * 0.76))
        p3 = p0 + d * reach + Vector((0.0, 0.0, tip_z - z_st))
        _add_tube(bm, uv, col, [p0, p1, p2, p3], [r0, r0 * 0.78, r0 * 0.56, r0 * 0.35], sides=6, seed=330.0 + bi * 17.0)
        prop_starts.append((p1, ang))
        if bi in (0, 2):
            prop_starts.append((p1.lerp(p2, 0.55), ang + 0.22))
        # Secondary fork
        fa = ang + (0.55 if bi % 2 == 0 else -0.55)
        fd = Vector((math.cos(fa), math.sin(fa), 0.0))
        sp0 = p1.lerp(p2, 0.50)
        sp1 = sp0 + fd * 1.05 + Vector((0.0, 0.0, 0.75))
        sp2 = sp0 + fd * 1.95 + Vector((0.0, 0.0, 1.25))
        _add_tube(bm, uv, col, [sp0, sp1, sp2], [r0 * 0.56, r0 * 0.40, r0 * 0.25], sides=5, seed=380.0 + bi * 19.0)

    # Central crown leader
    _add_tube(
        bm, uv, col,
        [Vector((-0.02, -0.03, 4.75)), Vector((0.12, 0.08, 5.95)), Vector((-0.08, 0.12, 7.20))],
        [0.24, 0.17, 0.10], sides=5, seed=399.0,
    )

    # 3) 7 thick sculpted descending aerial prop roots fused solidly into the actual boughs -> -2.50 m ground base!
    for pi, (top_pt, ang) in enumerate(prop_starts[:7]):
        d = Vector((math.cos(ang), math.sin(ang), 0.0))
        s = Vector((-math.sin(ang), math.cos(ang), 0.0))
        # Embed top solidly inside the bough core (ZERO floating gap!), sweep gracefully outward/braided down into root collar & -2.50 m
        p_top = top_pt + Vector((0.0, 0.0, 0.04))
        top_r = math.hypot(p_top.x, p_top.y)
        # Mix of inner strangler braids hugging the root buttress & outer wide banyan prop pillars
        is_inner = (pi % 2 == 1)
        g_rad = (top_r * 0.82 if is_inner else top_r * 1.18) + (hash1(410.0 + pi * 5.1, 2.2) - 0.5) * 0.22
        g_rad = max(0.72, g_rad)
        sw = (hash1(420.0 + pi * 7.3, 3.1) - 0.5) * 0.36
        p_ground = d * g_rad + s * sw + Vector((0.0, 0.0, 0.02))
        p_mid_low = d * lerp(g_rad, top_r, 0.28) + s * (sw * 1.15) + Vector((0.0, 0.0, p_top.z * 0.35))
        p_mid_hi = p_mid_low.lerp(p_top, 0.55) + s * (sw * 0.55) + d * 0.10
        pts = [
            d * (g_rad * 0.84) + s * (sw * 0.4) + Vector((0.0, 0.0, -root_depth)),
            d * (g_rad * 0.94) + s * (sw * 0.7) + Vector((0.0, 0.0, -root_depth * 0.45)),
            p_ground,
            p_mid_low,
            p_mid_hi,
            p_top,
        ]
        r_base = lerp(0.18, 0.25, hash1(430.0 + pi * 8.9, 4.3))
        rads = [r_base * 0.90, r_base * 1.06, r_base * 1.18, r_base * 0.86, r_base * 0.74, r_base * 0.78]
        _add_tube(
            bm, uv, col, pts, rads, sides=6, mat_idx=0, seed=440.0 + pi * 21.0,
            c_start=(0.74, 0.73, 0.67), c_end=(0.68, 0.72, 0.64),
            root_depth=root_depth, flatten_bottom_z=-root_depth,
        )

    # 4) 15 lush overlapping subdivisions=2 sculpted faceted banyan canopy cushions
    puffs = [
        # Upper crown domes (4)
        (Vector((0.0, 0.05, 8.20)), (2.05, 1.95, 1.28), 1.03, 0.36),
        (Vector((1.70, 0.60, 7.75)), (1.72, 1.60, 1.08), 1.00, 0.26),
        (Vector((-1.65, 0.85, 7.60)), (1.70, 1.58, 1.06), 0.96, -0.10),
        (Vector((0.15, -1.65, 7.55)), (1.68, 1.56, 1.05), 0.99, 0.20),
        # Broad mid spreading bough masses (6)
        (Vector((3.45, 0.75, 6.45)), (1.75, 1.62, 1.02), 0.98, 0.22),
        (Vector((0.55, 3.35, 6.65)), (1.72, 1.60, 1.00), 0.93, -0.20),
        (Vector((-3.25, 1.65, 6.20)), (1.78, 1.62, 1.02), 0.94, -0.18),
        (Vector((-2.50, -2.55, 6.50)), (1.72, 1.58, 1.00), 0.96, 0.04),
        (Vector((1.55, -3.10, 6.70)), (1.68, 1.56, 0.98), 1.00, 0.24),
        (Vector((-1.55, 3.05, 6.40)), (1.58, 1.48, 0.94), 0.91, -0.28),
        # Outer overhanging lush edge cushions (5) -> 15 total
        (Vector((2.75, 2.50, 5.95)), (1.42, 1.32, 0.86), 0.95, 0.08),
        (Vector((-3.65, -0.65, 5.75)), (1.44, 1.34, 0.86), 0.92, -0.22),
        (Vector((-0.55, -3.55, 5.85)), (1.40, 1.30, 0.84), 0.96, 0.14),
        (Vector((3.20, -1.75, 5.95)), (1.42, 1.32, 0.85), 0.99, 0.26),
        (Vector((0.95, 2.35, 7.65)), (1.36, 1.28, 0.88), 0.97, 0.02),
    ]
    z0 = min(c.z - r[2] for c, r, _, _ in puffs)
    z1 = max(c.z + r[2] for c, r, _, _ in puffs)
    cr = max(math.hypot(c.x, c.y) + max(r[0], r[1]) for c, r, _, _ in puffs)
    for pi, (ctr, rads, tone, ws) in enumerate(puffs):
        _add_leaf_cushion(
            bm, uv, col, ctr, rads, (0.0, 0.0), cr, (z0, z1), tone, ws, 601.0 + pi * 41.0,
            shade_tint=(0.72, 0.90, 1.08), sun_tint=(1.10, 1.08, 0.72), flat_umbrella=False,
        )

    return _finalize_obj("pp_jungle_3", bm, bark_mat, leaf_mat), root_depth


def build_jungle_4_banana(bark_mat, leaf_mat) -> tuple[bpy.types.Object, float]:
    """pp_jungle_4: Understory Giant Tree Fern / Tropical Banana-Palmetto Cluster (~5.8 m, root -1.80 m)."""
    root_depth = 1.80
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # 1) Chunky dark fibrous twin-stem + pup shoot cluster rising from solid buried root crown (-1.80 m)
    stems = [
        # Main tall stem
        (
            [
                Vector((-0.12, -0.04, -1.80)), Vector((-0.12, -0.04, -0.95)), Vector((-0.12, -0.04, 0.00)),
                Vector((-0.20, -0.08, 1.05)), Vector((-0.30, -0.10, 2.15)), Vector((-0.36, -0.08, 3.10)),
                Vector((-0.38, -0.06, 3.88)),
            ],
            [0.42, 0.46, 0.44, 0.34, 0.28, 0.24, 0.20],
            10,
            [1.0, 1.0, 1.04, 0.94, 1.05, 0.94, 1.04],
        ),
        # Twin secondary stem leaning opposite for full lush silhouette
        (
            [
                Vector((0.22, 0.14, -1.80)), Vector((0.22, 0.14, -0.95)), Vector((0.22, 0.14, 0.00)),
                Vector((0.36, 0.22, 0.92)), Vector((0.52, 0.30, 1.82)), Vector((0.64, 0.34, 2.60)),
            ],
            [0.36, 0.40, 0.38, 0.29, 0.24, 0.19],
            8,
            [1.0, 1.0, 1.04, 0.94, 1.05, 0.95],
        ),
        # Shorter lush basal shoot
        (
            [
                Vector((0.06, -0.26, -1.80)), Vector((0.06, -0.26, -0.90)), Vector((0.06, -0.26, 0.00)),
                Vector((0.14, -0.44, 0.78)), Vector((0.22, -0.58, 1.48)),
            ],
            [0.28, 0.32, 0.30, 0.23, 0.18],
            8,
            [1.0, 1.0, 1.03, 0.95, 1.04],
        ),
    ]
    for si, (pts, rads, sides, steps) in enumerate(stems):
        _add_tube(
            bm, uv, col, pts, rads, sides=sides, mat_idx=0, seed=701.0 + si * 29.0,
            c_start=(0.68, 0.68, 0.62), c_end=(0.72, 0.76, 0.60),
            root_depth=root_depth, root_lobes=4 if si == 0 else 0, lobe_phase=0.3 * si,
            flatten_bottom_z=-root_depth, uv_v_scale=0.80, ring_steps=steps,
        )

    # 2) 14 bold, broad, thick arching 3D sculpted tropical paddle/banana/fan fronds
    # Main stem crown: 7 lush radiating fronds (3 upper upright arching + 4 mid spreading)
    top_main = stems[0][0][-1]
    for fi in range(3):
        yaw = (fi / 3.0) * math.tau + 0.35
        _add_banana_frond(
            bm, uv, col, origin=top_main + Vector((0.0, 0.0, -0.05)), yaw=yaw,
            length=lerp(2.55, 2.85, hash1(750.0 + fi * 5.1, 1.3)),
            rise=lerp(2.15, 2.50, hash1(760.0 + fi * 6.7, 2.4)),
            droop=lerp(0.85, 1.15, hash1(770.0 + fi * 4.3, 3.5)),
            max_width=lerp(1.04, 1.20, hash1(780.0 + fi * 7.9, 4.1)),
            tone=1.02, seed=800.0 + fi * 17.0,
        )
    for fi in range(4):
        yaw = (fi / 4.0) * math.tau + 0.85
        _add_banana_frond(
            bm, uv, col, origin=top_main - Vector((0.0, 0.0, 0.25)), yaw=yaw,
            length=lerp(2.75, 3.15, hash1(810.0 + fi * 3.7, 5.2)),
            rise=lerp(1.15, 1.48, hash1(820.0 + fi * 5.9, 6.3)),
            droop=lerp(1.45, 1.85, hash1(830.0 + fi * 7.3, 7.1)),
            max_width=lerp(1.06, 1.24, hash1(840.0 + fi * 6.1, 8.2)),
            tone=0.96, seed=850.0 + fi * 19.0,
        )

    # Twin secondary stem crown: 4 lush fronds
    top_twin = stems[1][0][-1]
    for fi in range(4):
        yaw = (fi / 4.0) * math.tau + 0.20
        _add_banana_frond(
            bm, uv, col, origin=top_twin - Vector((0.0, 0.0, 0.10)), yaw=yaw,
            length=lerp(2.35, 2.75, hash1(860.0 + fi * 4.9, 1.8)),
            rise=lerp(1.20, 1.65, hash1(870.0 + fi * 6.3, 2.7)),
            droop=lerp(1.15, 1.55, hash1(880.0 + fi * 8.1, 3.6)),
            max_width=lerp(0.88, 1.04, hash1(890.0 + fi * 5.3, 4.5)),
            tone=0.98, seed=900.0 + fi * 23.0,
        )

    # Shorter basal shoot: 3 low broad understory fronds (total = 3 + 4 + 4 + 3 = 14 fronds!)
    top_pup = stems[2][0][-1]
    for fi in range(3):
        yaw = -1.7 + fi * 1.15
        _add_banana_frond(
            bm, uv, col, origin=top_pup - Vector((0.0, 0.0, 0.08)), yaw=yaw,
            length=lerp(1.95, 2.25, hash1(910.0 + fi * 3.9, 5.1)),
            rise=lerp(0.95, 1.25, hash1(920.0 + fi * 5.7, 6.2)),
            droop=lerp(0.95, 1.25, hash1(930.0 + fi * 7.1, 7.3)),
            max_width=lerp(0.78, 0.92, hash1(940.0 + fi * 6.5, 8.4)),
            tone=0.92, seed=950.0 + fi * 29.0,
        )

    return _finalize_obj("pp_jungle_4", bm, bark_mat, leaf_mat), root_depth


# ---------------------------------------------------------------------------
# Materials, glTF export & strict verification
# ---------------------------------------------------------------------------


def _make_opaque_mat(name: str, tex_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(tex_path, check_existing=True)
    tex.image.reload()
    vc = nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    mix = nodes.new("ShaderNodeMix")
    mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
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


def _read_vec3(doc: dict, blob: bytes, acc_idx: int) -> list[tuple[float, float, float]]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    st = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 12)
    return [struct.unpack_from("<3f", blob, st + i * stride) for i in range(acc["count"])]


def _read_indices(doc: dict, blob: bytes, acc_idx: int) -> list[int]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    st = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    fmt, step = {5123: ("<H", 2), 5125: ("<I", 4), 5121: ("<B", 1)}[acc["componentType"]]
    stride = bv.get("byteStride", step)
    return [struct.unpack_from(fmt, blob, st + i * stride)[0] for i in range(acc["count"])]


def inspect_gltf(path: str, expected_min_y: float) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    # Verify identity transform on glTF node
    node = doc["nodes"][0]
    for k in ("translation", "rotation", "scale", "matrix"):
        assert k not in node, f"{path}: non-identity node transform key {k}={node[k]}"

    mins, maxs = [math.inf] * 3, [-math.inf] * 3
    max_r, total_tris, total_verts = 0.0, 0, 0
    surfaces, out_ok, out_tot = [], 0, 0
    has_c0, has_c1 = False, False
    luma_min, luma_max = 1.0, 0.0

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        has_c0 = has_c0 or ("COLOR_0" in attrs)
        has_c1 = has_c1 or ("COLOR_1" in attrs)
        pos = _read_vec3(doc, blob, attrs["POSITION"])
        nrm = _read_vec3(doc, blob, attrs["NORMAL"])
        idx = _read_indices(doc, blob, prim["indices"])
        total_verts += len(pos)
        for x, y, z in pos:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))
        for ti in range(0, len(idx), 3):
            pa, pb, pc = Vector(pos[idx[ti]]), Vector(pos[idx[ti + 1]]), Vector(pos[idx[ti + 2]])
            gn = (pb - pa).cross(pc - pa)
            if gn.length < 1e-8:
                continue
            an = Vector(nrm[idx[ti]]) + Vector(nrm[idx[ti + 1]]) + Vector(nrm[idx[ti + 2]])
            out_tot += 1
            if gn.dot(an) > 0.0:
                out_ok += 1
        if "COLOR_0" in attrs:
            cacc = doc["accessors"][attrs["COLOR_0"]]
            cbv = doc["bufferViews"][cacc["bufferView"]]
            cs = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
            comps = 4 if cacc["type"] == "VEC4" else 3
            ctype = cacc["componentType"]
            fmt, div, bsz = {5123: ("H", 65535.0, 2), 5126: ("f", 1.0, 4), 5121: ("B", 255.0, 1)}[ctype]
            stride = cbv.get("byteStride", comps * bsz)
            for i in range(cacc["count"]):
                vals = struct.unpack_from(f"<{comps}{fmt}", blob, cs + i * stride)
                sr = (vals[0] / div) ** (1.0 / 2.2)
                sg = (vals[1] / div) ** (1.0 / 2.2)
                sb = (vals[2] / div) ** (1.0 / 2.2)
                lum = srgb_luma((sr, sg, sb))
                luma_min, luma_max = min(luma_min, lum), max(luma_max, lum)
        tris = len(idx) // 3
        total_tris += tris
        mat = doc["materials"][prim["material"]]
        surfaces.append(dict(material=mat["name"], triangles=tris))

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    textures = [img.get("uri", "") for img in doc.get("images", [])]
    stats = dict(
        id=os.path.basename(path)[:-5],
        triangles=total_tris,
        vertices=total_verts,
        surfaces=surfaces,
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_size_m=size,
        height_m=round(maxs[1], 3),
        total_height_m=size[1],
        footprint_radius_m=round(max_r, 3),
        srgb_luma=[round(luma_min, 3), round(luma_max, 3)],
        has_c0=has_c0,
        has_c1=has_c1,
        normals_ok=f"{out_ok}/{out_tot}",
        textures=textures,
    )
    print(
        f"  {stats['id']}: tris={total_tris} above_ground={stats['height_m']}m "
        f"ymin={stats['aabb_min_m'][1]}m r={stats['footprint_radius_m']}m "
        f"srgb_luma={stats['srgb_luma']} normals={stats['normals_ok']} mats={surfaces}"
    )
    assert has_c0 and not has_c1, f"{path}: COLOR_0={has_c0}, COLOR_1={has_c1}"
    assert 0.15 <= luma_min and luma_max <= 0.85, f"{path}: srgb_luma {stats['srgb_luma']} outside 0.15..0.85"
    assert abs(mins[1] - expected_min_y) <= 0.015, f"{path}: y_min={mins[1]} != {expected_min_y}"
    assert out_ok == out_tot, f"{path}: outward normals {out_ok}/{out_tot}"
    return stats


def export_asset(obj: bpy.types.Object, asset_id: str, root_depth: float) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.hide_viewport = False
    obj.hide_render = False
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    kw = dict(
        filepath=path, export_format="GLTF_SEPARATE", use_selection=True, export_apply=True,
        export_yup=True, export_texcoords=True, export_normals=True, export_materials="EXPORT",
        export_image_format="AUTO", export_vertex_color="ACTIVE", export_all_vertex_colors=False,
    )
    try:
        ret = bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_all_vertex_colors", None)
        ret = bpy.ops.export_scene.gltf(**kw)
    assert ret == {"FINISHED"}, f"glTF export failed for {asset_id}"

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        tex_name = BARK_TEX if "bark" in (img.get("name", "") + old).lower() else FOLIAGE_TEX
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
    return inspect_gltf(path, expected_min_y=-root_depth)


# ---------------------------------------------------------------------------
# EEVEE Previews (lineup, detail, 35-deg slope + translucent Z=0 roots)
# ---------------------------------------------------------------------------


def _flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return mat


def _clear_prev() -> None:
    for ob in list(bpy.data.objects):
        if ob.name.startswith("_prev_"):
            bpy.data.objects.remove(ob, do_unlink=True)


def _render_frame(out_path: str, cam: bpy.types.Object, rx: int, ry: int) -> None:
    scene = bpy.context.scene
    scene.camera = cam
    scene.render.resolution_x = rx
    scene.render.resolution_y = ry
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    world = scene.world or bpy.data.worlds.new("JunglePreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.62, 0.78, 0.86, 1.0)
        bg.inputs[1].default_value = 0.82
    bpy.context.view_layer.update()
    for eng in ("BLENDER_EEVEE", "CYCLES"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 28
                scene.cycles.use_denoising = True
            bpy.ops.render.render(write_still=True)
            print(f"wrote {out_path} ({eng})")
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"all render engines failed for {out_path}")


def _add_sun(rot_deg: tuple[float, float, float]) -> None:
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.2
    sun.data.color = (1.0, 0.96, 0.86)
    sun.rotation_euler = tuple(math.radians(a) for a in rot_deg)


def _place_copy(src: bpy.types.Object, name: str, loc: tuple[float, float, float], rot_z: float = 0.0) -> None:
    dup = src.copy()
    dup.data = src.data
    dup.name = name
    dup.location = loc
    dup.rotation_euler = (0.0, 0.0, rot_z)
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)


def render_previews(trees: list[bpy.types.Object]) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for t in trees:
        t.hide_render = True
    g_mat = _flat_mat("_prev_ground_mat", (0.44, 0.48, 0.34, 1.0))
    ref_mat = _flat_mat("_prev_ref_mat", (0.95, 0.34, 0.08, 1.0))

    # 1) pp_jungle_lineup.png: wide orthographic contact sheet of all 4 jungle trees side-by-side
    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=220.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_prev_ground"
    g.data.materials.append(g_mat)

    xs = (-14.2, -2.8, 6.4, 15.2)
    for i, (t, x) in enumerate(zip(trees, xs)):
        _place_copy(t, f"_prev_line_{i}", (x, 0.0, 0.0), rot_z=0.22 * (i - 1.5))
    bpy.ops.mesh.primitive_cylinder_add(radius=0.20, depth=1.8, location=(-8.2, 0.0, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(ref_mat)
    _add_sun((50.0, 12.0, -34.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 44.0
    cam.data.clip_end = 300.0
    target = Vector((0.2, 0.0, 6.2))
    cam.location = Vector((0.2, -48.0, 11.5))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _render_frame(os.path.join(PREVIEW_DIR, "pp_jungle_lineup.png"), cam, 1600, 820)

    # 2) pp_jungle_detail.png: closer 3/4 hero framing of kapok buttresses/vines, palm fronds, banyan prop roots & banana fronds
    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=180.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_prev_ground"
    g.data.materials.append(g_mat)

    # Clean non-overlapping staggered hero framing showing all 4 signature details big & crisp
    _place_copy(trees[0], "_prev_det_0", (-8.8, 3.8, 0.0), rot_z=0.55)   # Kapok buttresses + hanging vines
    _place_copy(trees[1], "_prev_det_1", (-2.6, 1.5, 0.0), rot_z=-0.55)  # Coconut palm scalloped fronds + coconuts
    _place_copy(trees[2], "_prev_det_2", (4.8, 2.6, 0.0), rot_z=0.35)    # Banyan braided aerial prop roots
    _place_copy(trees[3], "_prev_det_3", (9.2, -2.5, 0.0), rot_z=0.65)   # Foreground banana-palmetto broad fronds
    _add_sun((54.0, 10.0, -28.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 36.0
    cam.data.clip_end = 250.0
    target = Vector((0.4, 0.6, 4.8))
    cam.location = Vector((0.4, -26.0, 4.6))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _render_frame(os.path.join(PREVIEW_DIR, "pp_jungle_detail.png"), cam, 1440, 860)

    # 3) pp_jungle_roots.png: 35-deg steep slope test (left) + translucent Z=0 datum plane (right) for all 4 trees
    _clear_prev()
    glass_mat = bpy.data.materials.new("_prev_datum_mat")
    gn, gl = glass_mat.node_tree.nodes, glass_mat.node_tree.links
    gn.clear()
    gout = gn.new("ShaderNodeOutputMaterial")
    bsdf = gn.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.35, 0.56, 0.34, 1.0)
    bsdf.inputs["Alpha"].default_value = 0.36
    bsdf.inputs["Roughness"].default_value = 0.96
    gl.new(bsdf.outputs["BSDF"], gout.inputs["Surface"])
    if hasattr(glass_mat, "surface_render_method"):
        glass_mat.surface_render_method = "BLENDED"

    # Left: 35-deg steep hillside slope with all 4 trees seated at exact slope Z
    ang35 = math.radians(35.0)
    bpy.ops.mesh.primitive_plane_add(size=24.0, location=(-9.5, 0.0, -0.5))
    slope = bpy.context.active_object
    slope.name = "_prev_slope"
    slope.rotation_euler = (0.0, ang35, 0.0)
    slope.data.materials.append(g_mat)
    for i, (t, px) in enumerate(zip(trees, (-15.5, -11.5, -7.2, -3.5))):
        sz = -0.5 - (px - (-9.5)) * math.tan(ang35)
        _place_copy(t, f"_prev_slp_{i}", (px, 0.0, sz), rot_z=0.3 * i)

    # Right: translucent Z=0 datum sheet showing full buried roots/buttresses/prop-roots of all 4 trees
    bpy.ops.mesh.primitive_plane_add(size=22.0, location=(10.5, 0.0, 0.0))
    datum = bpy.context.active_object
    datum.name = "_prev_datum"
    datum.data.materials.append(glass_mat)
    for i, (t, px) in enumerate(zip(trees, (3.2, 8.2, 13.0, 17.6))):
        _place_copy(t, f"_prev_dat_{i}", (px, 0.0, 0.0), rot_z=0.3 * i)

    _add_sun((48.0, 8.0, -26.0))
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 38.0
    cam.data.clip_end = 300.0
    target = Vector((1.2, 0.0, 0.2))
    cam.location = Vector((1.2, -36.0, 3.2))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _render_frame(os.path.join(PREVIEW_DIR, "pp_jungle_roots.png"), cam, 1600, 760)

    _clear_prev()
    for t in trees:
        t.hide_render = False


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    do_export = "--preview-only" not in argv
    tex_dir = TEX_DIR if do_export else SCRATCH_TEX_DIR

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    bark_path, fol_path = generate_textures(tex_dir)
    bark_mat = _make_opaque_mat("Bark_Jungle", bark_path)
    leaf_mat = _make_opaque_mat("Foliage_Jungle", fol_path)

    builders = [
        ("pp_jungle_1", build_jungle_1_kapok),
        ("pp_jungle_2", build_jungle_2_palm),
        ("pp_jungle_3", build_jungle_3_banyan),
        ("pp_jungle_4", build_jungle_4_banana),
    ]
    trees: list[bpy.types.Object] = []
    depths: list[float] = []
    for aid, fn in builders:
        obj, depth = fn(bark_mat, leaf_mat)
        trees.append(obj)
        depths.append(depth)
        tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
        print(f"built {aid}: tris={tris} root_depth=-{depth:.2f}m")

    if do_export:
        print("Exporting glTFs...")
        all_stats = [export_asset(obj, aid, d) for (aid, _), obj, d in zip(builders, trees, depths)]
        stats_path = os.path.join(ROOT, "target", "pp_jungle_stats.json")
        os.makedirs(os.path.dirname(stats_path), exist_ok=True)
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump(all_stats, f, indent=2)
            f.write("\n")
        print(f"wrote {stats_path}")

    render_previews(trees)


if __name__ == "__main__":
    main()
