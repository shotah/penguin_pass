# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized travel-poster jungle trees (pp_jungle_1..4).

Outputs to godot/assets/penguin-pass/ (models + textures) and renders previews
into tools/models/previews/ (pp_jungle_lineup.png, pp_jungle_detail.png,
pp_jungle_roots.png, pp_jungle_1_turntable.png, pp_jungle_2_turntable.png,
pp_jungle_2_closeup.png, pp_jungle_3_turntable.png, pp_jungle_3_closeup.png,
pp_jungle_4_turntable.png, pp_jungle_4_closeup.png):
- pp_jungle_1: Emergent Buttressed Rainforest Kapok (~21.0 m, root -2.80 m, 2,300-3,600 tris, smooth-shaded)
- pp_jungle_2: Sweeping Curved Coconut Palm (~10.9 m, root -2.20 m, 2,300-3,600 tris, smooth-shaded)
- pp_jungle_3: Gnarled Strangler Fig / Banyan (~10.6 m, root -2.80 m, 2,300-3,600 tris, smooth-shaded)
- pp_jungle_4: Understory Giant Banana-Palmetto Cluster (~6.0 m, root -1.80 m, 2,300-3,600 tris, smooth-shaded)
- jungle_bark.png, jungle_foliage.png (512x512 matte stylized procedural textures).

Run (export glTFs + previews; reuses existing textures unless --regen-textures is passed):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle.py"
Pass --only pp_jungle_1 to export a single asset, or --preview-only to skip writing into godot/assets/penguin-pass/.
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
from mathutils import Matrix, Vector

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


def generate_textures(out_dir: str, overwrite: bool = False) -> tuple[str, str]:
    bark_path = os.path.join(out_dir, BARK_TEX)
    fol_path = os.path.join(out_dir, FOLIAGE_TEX)
    if not overwrite and os.path.isfile(bark_path) and os.path.isfile(fol_path):
        print(f"reusing existing textures in {out_dir}")
        return bark_path, fol_path

    n = TEX_SIZE
    # 1) jungle_bark.png: mossy warm grey-brown tropical bark (512x512 matte, sRGB luma 0.25..0.58)
    fissure = _fbm_grid(n, 12, 3, 3, seed=101)
    macro = _fbm_grid(n, 4, 4, 2, seed=202)
    lenticel = _fbm_grid(n, 2, 10, 2, seed=255)
    moss = np.clip((_fbm_grid(n, 5, 4, 3, seed=303) - 0.50) * 2.6, 0.0, 1.0)
    t = np.clip(0.56 * fissure + 0.34 * macro + 0.10 * lenticel, 0.0, 1.0)
    dark_b = np.array([0.31, 0.29, 0.25], dtype=np.float32)
    mid_b = np.array([0.45, 0.42, 0.37], dtype=np.float32)
    light_b = np.array([0.58, 0.55, 0.48], dtype=np.float32)
    moss_c = np.array([0.30, 0.46, 0.33], dtype=np.float32)
    bark = np.where(
        t[..., None] < 0.5,
        dark_b + (mid_b - dark_b) * (t[..., None] * 2.0),
        mid_b + (light_b - mid_b) * ((t[..., None] - 0.5) * 2.0),
    )
    bark = bark * (1.0 - 0.34 * moss[..., None]) + moss_c * (0.34 * moss[..., None])
    bmin, bmax = _write_png_atomic(bark_path, bark)
    assert 0.18 <= bmin and bmax <= 0.88, f"jungle_bark luma [{bmin:.3f}..{bmax:.3f}] outside 0.18..0.88"

    # 2) jungle_foliage.png: matte painterly tropical emerald/jade leaf clusters
    # Recalibrated toward sunlit tropical emerald #6BA346 (0.420, 0.639, 0.275), less yellow-chartreuse
    macro_f = _fbm_grid(n, 4, 4, 2, seed=404)
    dab_f = _fbm_grid(n, 9, 9, 2, seed=505)
    broad_f = _fbm_grid(n, 3, 5, 2, seed=606)
    v_grad = np.linspace(0.0, 1.0, n, dtype=np.float32)[:, None]
    tone = np.clip(
        0.30 + 0.30 * v_grad + (macro_f - 0.5) * 0.34 + (dab_f - 0.5) * 0.16 + (broad_f - 0.5) * 0.14,
        0.0,
        1.0,
    )
    deep_jade = np.array([0.20, 0.43, 0.30], dtype=np.float32)      # #336E4D cool rainforest jade
    mid_emerald = np.array([0.30, 0.56, 0.32], dtype=np.float32)    # #4D8F52 mid rainforest emerald
    sun_emerald = np.array([0.48, 0.70, 0.29], dtype=np.float32)    # #7AB34A sunlit tropical emerald (~#6BA346 after COLOR_0)
    foliage = np.where(
        tone[..., None] < 0.5,
        deep_jade + (mid_emerald - deep_jade) * (tone[..., None] * 2.0),
        mid_emerald + (sun_emerald - mid_emerald) * ((tone[..., None] - 0.5) * 2.0),
    )
    fmin, fmax = _write_png_atomic(fol_path, foliage)
    assert 0.18 <= fmin and fmax <= 0.88, f"jungle_foliage luma [{fmin:.3f}..{fmax:.3f}] outside 0.18..0.88"
    return bark_path, fol_path


# ---------------------------------------------------------------------------
# Shared geometry helpers (100% solid, single-sided, outward-wound)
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
    smooth: bool = False,
) -> bmesh.types.BMFace:
    vl, ul, cl = list(verts), list(uvs), list(cols)
    e1, e2 = vl[1].co - vl[0].co, vl[2].co - vl[0].co
    if e1.cross(e2).dot(expected_out) < 0.0:
        vl.reverse()
        ul.reverse()
        cl.reverse()
    f = bm.faces.new(vl)
    f.material_index = mat_idx
    f.smooth = smooth
    for loop, uv, col in zip(f.loops, ul, cl):
        loop[uv_layer].uv = uv
        loop[col_layer] = col
    return f


def _bark_vcol(
    z_m: float,
    root_depth: float,
    c_start: tuple[float, float, float],
    c_end: tuple[float, float, float],
    t: float,
    max_luma: float = 0.83,
) -> tuple[float, float, float, float]:
    r = lerp(c_start[0], c_end[0], t)
    g = lerp(c_start[1], c_end[1], t)
    b = lerp(c_start[2], c_end[2], t)
    if root_depth > 0.0 and z_m < 0.4:
        d = smoothstep(0.4, -root_depth, z_m)
        r = lerp(r, 0.59, d * 0.72)
        g = lerp(g, 0.60, d * 0.72)
        b = lerp(b, 0.56, d * 0.72)
    return safe_vcol(r, g, b, min_luma=0.57, max_luma=max_luma)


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
    smooth: bool = False,
    sharp_edges_out: list[bmesh.types.BMEdge] | None = None,
    max_luma: float = 0.83,
) -> None:
    """Closed tapered tube for trunks, branches, vines, prop roots, or stems."""
    rings: list[list[bmesh.types.BMVert]] = []
    # Parallel-transport frame to prevent twisting along curves
    t0 = (points[1] - points[0]).normalized()
    u_ax, v_ax = _frame(t0, ref_hint=ref_hint)
    prev_t = t0

    for idx, (pt, rad) in enumerate(zip(points, radii)):
        if idx == 0:
            tang = (points[1] - pt).normalized()
        elif idx == len(points) - 1:
            tang = (pt - points[idx - 1]).normalized()
        else:
            tang = (points[idx + 1] - points[idx - 1]).normalized() if smooth else (points[idx + 1] - pt).normalized()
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
            if smooth:
                r *= 0.985 + 0.03 * math.sin(ang * 2.0 + idx * 0.9 + seed)
            else:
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
        c0 = _bark_vcol(points[idx].z, root_depth, c_start, c_end, idx / n_segs, max_luma=max_luma)
        c1 = _bark_vcol(points[idx + 1].z, root_depth, c_start, c_end, (idx + 1) / n_segs, max_luma=max_luma)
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
                smooth=smooth,
            )

    if cap_bottom:
        sdir = (points[1] - points[0]).normalized()
        bout = Vector((0.0, 0.0, -1.0)) if flatten_bottom_z is not None else -sdir
        cz = flatten_bottom_z if flatten_bottom_z is not None else points[0].z
        bctr = Vector((points[0].x, points[0].y, cz))
        if flatten_bottom_z is None:
            bctr -= sdir * (radii[0] * 0.22)
        cb = bm.verts.new(bctr)
        c_b = _bark_vcol(cz, root_depth, c_start, c_end, 0.0, max_luma=max_luma)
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
                smooth=False,
            )
            if sharp_edges_out is not None and flatten_bottom_z is not None:
                e = bm.edges.get((rings[0][si], rings[0][sj]))
                if e is not None:
                    sharp_edges_out.append(e)

    if cap_top:
        edir = (points[-1] - points[-2]).normalized()
        ct = bm.verts.new(points[-1] + edir * (radii[-1] * 0.35))
        c_t = _bark_vcol(points[-1].z, root_depth, c_start, c_end, 1.0, max_luma=max_luma)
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
                smooth=smooth,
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
    sway_amp: float = 0.34,
    smooth: bool = True,
    sharp_edges_out: list[bmesh.types.BMEdge] | None = None,
) -> None:
    """Sweeping sinuous plank-buttress fin radiating from trunk down through Z=0 to -root_depth.

    Smooth-shaded across concave flanks with a selective sharp crease along the
    outer dorsal spine ridge and buried bottom cap rim.
    """
    rdir = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    sdir = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
    # 8 vertical stations from buried root bottom (-2.80 m) to high trunk merge (4.6..6.3 m)
    zs = [
        -root_depth,
        -root_depth * 0.56,
        -root_depth * 0.16,
        0.08,
        top_z * 0.22,
        top_z * 0.46,
        top_z * 0.72,
        top_z,
    ]
    # Dramatic concave rainforest Ceiba buttress flare above ground, broad slope-proof anchor below Z=0
    outer_rs = [
        reach_bottom,
        lerp(reach_bottom, reach_ground, 0.68),
        reach_ground * 1.02,
        reach_ground,
        reach_ground * 0.59,
        reach_ground * 0.33,
        reach_ground * 0.19,
        0.26,
    ]
    # Sculptural plank half-widths tapering smoothly upward toward the trunk
    thks = [
        thickness * 0.90,
        thickness * 0.98,
        thickness * 1.04,
        thickness * 1.02,
        thickness * 0.84,
        thickness * 0.64,
        thickness * 0.44,
        thickness * 0.28,
    ]
    # Subtle sinuous lateral curve so buttress roots snake organically across the ground
    sway_w = [0.65, 0.85, 1.00, 1.00, 0.68, 0.34, 0.12, 0.0]

    rings = []
    ring_spine_pts: list[Vector] = []
    for idx, (z, ro, hw, sw) in enumerate(zip(zs, outer_rs, thks, sway_w)):
        j = 1.0 + 0.04 * (hash1(seed + idx * 5.3, 2.1) - 0.5)
        ro *= j
        inner_r = 0.10
        lat = sway_amp * sw
        mid_r = lerp(inner_r, ro, 0.66)
        mid_lat = lat * 0.52
        spine_xy = rdir * (ro + hw * 0.34) + sdir * lat
        ring_spine_pts.append(Vector((spine_xy.x, spine_xy.y, z)))
        pts = [
            rdir * inner_r - sdir * (hw * 0.96),
            rdir * mid_r + sdir * (mid_lat - hw * 0.72),
            spine_xy,
            rdir * mid_r + sdir * (mid_lat + hw * 0.72),
            rdir * inner_r + sdir * (hw * 0.96),
        ]
        rings.append([bm.verts.new(Vector((p.x, p.y, z))) for p in pts])

    sides = len(rings[0])
    # Slightly deeper mossy AO in the inner clefts, warmer sun-catching taupe along the outer dorsal spine
    c_inner_lo, c_inner_hi = (0.72, 0.73, 0.67), (0.76, 0.77, 0.71)
    c_spine_lo, c_spine_hi = (0.84, 0.83, 0.76), (0.88, 0.87, 0.80)
    col_weights = (0.0, 0.55, 1.0, 0.55, 0.0)

    def _vcol(z_val: float, frac: float, si: int) -> tuple[float, float, float, float]:
        w = col_weights[si]
        cs = (lerp(c_inner_lo[0], c_spine_lo[0], w), lerp(c_inner_lo[1], c_spine_lo[1], w), lerp(c_inner_lo[2], c_spine_lo[2], w))
        ce = (lerp(c_inner_hi[0], c_spine_hi[0], w), lerp(c_inner_hi[1], c_spine_hi[1], w), lerp(c_inner_hi[2], c_spine_hi[2], w))
        return _bark_vcol(z_val, root_depth, cs, ce, frac, max_luma=0.90)

    n_segs = len(rings) - 1
    for idx in range(n_segs):
        z0, z1 = zs[idx], zs[idx + 1]
        v0, v1 = (z0 + root_depth) * 0.36, (z1 + root_depth) * 0.36
        f0, f1 = idx / n_segs, (idx + 1) / n_segs
        ctr = (ring_spine_pts[idx] + ring_spine_pts[idx + 1]) * 0.28 + Vector((0.0, 0.0, (z0 + z1) * 0.22))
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
                (_vcol(z0, f0, si), _vcol(z0, f0, sj), _vcol(z1, f1, sj), _vcol(z1, f1, si)),
                smooth=smooth,
            )
        # Selective sharp crease ONLY along the outer dorsal spine crest (vertex index 2)
        if sharp_edges_out is not None:
            e_spine = bm.edges.get((rings[idx][2], rings[idx + 1][2]))
            if e_spine is not None:
                sharp_edges_out.append(e_spine)

    # Bottom cap at -root_depth & top cap embedded cleanly inside trunk
    bctr = bm.verts.new(rdir * (outer_rs[0] * 0.5) + sdir * (sway_amp * 0.35) + Vector((0.0, 0.0, -root_depth)))
    cb = _bark_vcol(-root_depth, root_depth, c_inner_lo, c_inner_hi, 0.0, max_luma=0.90)
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm, (rings[0][sj], rings[0][si], bctr), Vector((0.0, 0.0, -1.0)), 0, uv_layer, col_layer,
            ((0.2, 0.0), (0.8, 0.0), (0.5, 0.2)), (cb, cb, cb), smooth=False,
        )
        if sharp_edges_out is not None:
            e_bot = bm.edges.get((rings[0][si], rings[0][sj]))
            if e_bot is not None:
                sharp_edges_out.append(e_bot)
    tctr = bm.verts.new(rdir * (outer_rs[-1] * 0.5) + Vector((0.0, 0.0, top_z + 0.12)))
    ct = _bark_vcol(top_z, root_depth, c_inner_hi, c_spine_hi, 1.0, max_luma=0.90)
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm, (rings[-1][si], rings[-1][sj], tctr), Vector((0.0, 0.0, 1.0)), 0, uv_layer, col_layer,
            ((0.2, 1.0), (0.8, 1.0), (0.5, 1.0)), (ct, ct, ct), smooth=smooth,
        )


def _eval_catmull_rom(ctrl: list[Vector], n_samples: int) -> list[Vector]:
    """Evaluate a centripetal-like uniform Catmull-Rom spline smoothly through ctrl points."""
    m = len(ctrl)
    if m < 2 or n_samples < 2:
        return list(ctrl)
    ext = [ctrl[0] + (ctrl[0] - ctrl[1])] + list(ctrl) + [ctrl[-1] + (ctrl[-1] - ctrl[-2])]
    n_seg = m - 1
    out: list[Vector] = []
    for i in range(n_samples):
        u = (i / (n_samples - 1)) * n_seg
        seg = min(int(u), n_seg - 1)
        t = u - seg
        p0, p1, p2, p3 = ext[seg], ext[seg + 1], ext[seg + 2], ext[seg + 3]
        t2, t3 = t * t, t * t * t
        pt = 0.5 * (
            (2.0 * p1)
            + (-p0 + p2) * t
            + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
            + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
        )
        out.append(pt)
    return out


def _add_smooth_umbrella_cushion(
    bm_out: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radii: tuple[float, float, float],
    crown_xy: tuple[float, float],
    crown_r: float,
    z_range: tuple[float, float],
    tone_bias: float,
    seed: float,
    tilt_dir: Vector | None = None,
    tilt_rad: float = 0.0,
    umbrella_flat: float = 0.76,
    n_rad: int = 20,
    n_rings: int = 5,
    shoulder_flare: float = 0.08,
    dome_arch: float = 1.0,
    lobe_strength: float = 1.0,
    center_arch: float = 0.0,
    clamp_v: bool = False,
) -> None:
    """Smooth-shaded unified sculpted rainforest umbrella canopy mass (18-28 radial rim segments).

    Uses rich multi-frequency radial + vertical cloud billowing across both upper dome
    and full-bodied underside (never flat-bottomed saucer pillows) with optional central
    underside cathedral arch over the trunk fork and continuous world-coherent COLOR_0.
    """
    rx, ry, rz = radii
    bm_t = bmesh.new()

    p1 = hash1(seed, 1.3) * math.tau
    p2 = hash1(seed, 2.7) * math.tau
    p3 = hash1(seed, 3.9) * math.tau
    p4 = hash1(seed, 5.1) * math.tau
    p5 = hash1(seed, 6.7) * math.tau
    p6 = hash1(seed, 8.3) * math.tau

    rot_mat = Matrix.Identity(3)
    if tilt_dir is not None and abs(tilt_rad) > 1e-4:
        d_xy = Vector((tilt_dir.x, tilt_dir.y, 0.0))
        if d_xy.length_squared > 1e-6:
            d_xy.normalize()
            axis = Vector((-d_xy.y, d_xy.x, 0.0))
            rot_mat = Matrix.Rotation(tilt_rad, 3, axis)

    # Smooth latitude ring distribution from plump undulating underside across soft rim to billowing crown
    if n_rings >= 6:
        phis = (-1.05, -0.52, -0.08, 0.34, 0.76, 1.18)
    elif n_rings == 5:
        phis = (-0.96, -0.36, 0.14, 0.64, 1.12)
    elif n_rings == 4:
        phis = (-0.86, -0.20, 0.36, 0.96)
    else:
        phis = (-0.78, -0.06, 0.76)

    def _sculpt(x: float, y: float, z: float) -> Vector:
        r_xy = math.hypot(x, y)
        ang = math.atan2(y, x)
        lobe_w = smoothstep(0.0, 0.58, r_xy)
        # Irregular multi-lobe rainforest cloud perimeter (bays & billowing promontories)
        lobe = 1.0 + lobe_w * lobe_strength * (
            0.115 * math.sin(ang * 2.0 + p1)
            + 0.095 * math.cos(ang * 3.0 + p2)
            + 0.058 * math.sin(ang * 4.0 + p3)
            + 0.042 * math.cos(ang * 5.0 + p4)
        )
        # Full organic canopy edge volume (soft rounded cloud shoulder, zero knife-edge saucer rim)
        shoulder = 1.0 + shoulder_flare * math.exp(-((z + 0.08) / 0.52) ** 2)
        if z >= 0.0:
            z_base = z * (1.0 + (dome_arch - 1.0) * (1.0 - z * z) * 0.55)
            # Undulating upper canopy cloud mounds so wide masses read as continuous sculpted clusters
            top_billow = 1.0 + lobe_w * lobe_strength * (
                0.13 * math.cos(ang * 2.0 + p4)
                + 0.09 * math.sin(ang * 3.0 + p5)
                + 0.05 * math.cos(ang * 5.0 + p6)
            )
            z_s = z_base * top_billow
        else:
            # Fuller organic drooping underside billows (NOT flat pancake plates)
            und_billow = 1.0 + lobe_w * lobe_strength * (
                0.18 * math.sin(ang * 3.0 + p2)
                + 0.12 * math.cos(ang * 4.0 + p5)
                + 0.07 * math.sin(ang * 2.0 + p6)
            )
            # Optional gentle central arch so the main umbrella curves gracefully over the trunk fork
            arch = 1.0 - center_arch * (1.0 - lobe_w)
            z_s = z * umbrella_flat * und_billow * arch
        ripple = 0.032 * math.sin(x * 2.3 + p4) * math.cos(y * 2.1 + p1)
        local = Vector((x * rx * lobe * shoulder, y * ry * lobe * shoulder, (z_s + ripple) * rz))
        return center + (rot_mat @ local)

    v_bot = bm_t.verts.new(_sculpt(0.0, 0.0, -1.0))
    rings: list[list[bmesh.types.BMVert]] = []
    for ri, phi in enumerate(phis):
        cphi, sphi = math.cos(phi), math.sin(phi)
        ang_off = (0.5 / n_rad) * math.tau if (ri % 2 == 1) else 0.0
        ring = []
        for si in range(n_rad):
            ang = ang_off + (si / n_rad) * math.tau
            ring.append(bm_t.verts.new(_sculpt(math.cos(ang) * cphi, math.sin(ang) * cphi, sphi)))
        rings.append(ring)
    v_top = bm_t.verts.new(_sculpt(0.0, 0.0, 1.0))

    for si in range(n_rad):
        sj = (si + 1) % n_rad
        bm_t.faces.new((v_bot, rings[0][sj], rings[0][si]))
    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        for si in range(n_rad):
            sj = (si + 1) % n_rad
            bm_t.faces.new((r0[si], r0[sj], r1[sj], r1[si]))
    for si in range(n_rad):
        sj = (si + 1) % n_rad
        bm_t.faces.new((rings[-1][si], rings[-1][sj], v_top))

    bmesh.ops.triangulate(bm_t, faces=bm_t.faces[:], quad_method="SHORT_EDGE")
    bmesh.ops.recalc_face_normals(bm_t, faces=bm_t.faces[:])
    bm_t.normal_update()

    vmap = {v: bm_out.verts.new(v.co) for v in bm_t.verts}
    z0, z1 = z_range
    cx, cy = crown_xy
    sun_dir = Vector((0.38, -0.34, 0.86)).normalized()

    # World-coherent continuous smooth vertex colours so overlapping canopy masses merge seamlessly
    vcols: dict[bmesh.types.BMVert, tuple[float, float, float, float]] = {}
    for v in bm_t.verts:
        wp = v.co
        vn = v.normal.normalized()
        gh = clamp01((wp.z - z0) / max(z1 - z0, 0.5))
        nz = clamp01(vn.z * 0.5 + 0.5)
        ro = clamp01(math.hypot(wp.x - cx, wp.y - cy) / max(crown_r, 0.5))
        sb = clamp01(vn.dot(sun_dir) * 0.5 + 0.5)
        # Soft macro canopy mottling in world space so adjacent merged clouds share cohesive colour bands
        macro = 0.04 * math.sin(wp.x * 0.42 + wp.y * 0.31) * math.cos(wp.y * 0.37 - wp.z * 0.25)
        lit = clamp01(0.34 * gh + 0.33 * sb + 0.26 * nz + 0.07 * ro + tone_bias + macro)
        lit = smoothstep(0.05, 0.94, lit)
        r = lerp(0.49, 0.96, lit)
        g = lerp(0.66, 0.99, lit)
        b = lerp(0.75, 0.85, lit)
        vcols[v] = safe_vcol(r, g, b, min_luma=0.57, max_luma=0.93)

    for f in bm_t.faces:
        if len(f.verts) < 3:
            continue
        nverts = tuple(vmap[v] for v in f.verts)
        uvs = []
        cols = []
        for v in f.verts:
            wp = v.co
            u = 0.5 + (wp.x * 0.09 + wp.y * 0.05)
            if clamp_v:
                gh_uv = clamp01((wp.z - z0) / max(z1 - z0, 0.5))
                vv = clamp01(lerp(0.12, 0.94, gh_uv) + 0.04 * math.sin(wp.x * 0.35 + wp.y * 0.30))
            else:
                vv = 0.5 + (wp.y * 0.08 + (wp.z - z0) * 0.12)
            uvs.append((u, vv))
            cols.append(vcols[v])
        _add_face_outward(bm_out, nverts, f.normal, 1, uv_layer, col_layer, tuple(uvs), tuple(cols), smooth=True)
    bm_t.free()


def _add_kapok_umbrella_plate(
    bm_out: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radii_xy: tuple[float, float],
    h_top: float,
    h_bot: float,
    z_range: tuple[float, float],
    tone_bias: float,
    seed: float,
    tilt_dir: Vector | None = None,
    tilt_rad: float = 0.0,
    n_rad: int = 12,
    lobe_strength: float = 1.0,
    sharp_edges_out: list[bmesh.types.BMEdge] | None = None,
) -> None:
    """Sculpted flat-topped polygonal rainforest kapok umbrella plate with crisp rim bevels.

    Builds a closed watertight outward-wound plate with:
    - Broad planar sunlit top deck (#6BA346 olive-lime) with subtle sculptural crown pitch
    - Crisp beveled upper shoulder & proud outer overhang rim fascia
    - Gently vaulted/tucked cool-shaded underside (#234B38 deep rainforest jade)
    - Selective sharp creases along rim/deck bevel rings + bold radial fold breaks (~36 deg)
    """
    rx, ry = radii_xy
    p1 = hash1(seed, 1.3) * math.tau
    p2 = hash1(seed, 2.7) * math.tau
    p3 = hash1(seed, 3.9) * math.tau
    p4 = hash1(seed, 5.1) * math.tau
    p5 = hash1(seed, 6.7) * math.tau
    phase_rot = hash1(seed, 9.1) * (math.tau / max(n_rad, 1))

    rot_mat = Matrix.Identity(3)
    if tilt_dir is not None and abs(tilt_rad) > 1e-4:
        d_xy = Vector((tilt_dir.x, tilt_dir.y, 0.0))
        if d_xy.length_squared > 1e-6:
            d_xy.normalize()
            axis = Vector((-d_xy.y, d_xy.x, 0.0))
            rot_mat = Matrix.Rotation(tilt_rad, 3, axis)

    def _to_world(local: Vector) -> Vector:
        return center + (rot_mat @ local)

    # Precompute angular lobe & crown modulation per radial column (aligned columns -> crisp facet planes)
    angs: list[float] = []
    lobes: list[float] = []
    rim_waves: list[float] = []
    deck_steps: list[float] = []
    for si in range(n_rad):
        ang = phase_rot + (si / n_rad) * math.tau
        lobe = 1.0 + lobe_strength * (
            0.125 * math.sin(ang * 2.0 + p1)
            + 0.110 * math.cos(ang * 3.0 + p2)
            + 0.065 * math.sin(ang * 4.0 + p3)
            + 0.045 * math.cos(ang * 5.0 + p4)
        )
        lobe = max(0.82, min(1.16, lobe))
        rim_w = 0.075 * math.sin(ang * 3.0 + p2) + 0.050 * math.cos(ang * 4.0 + p3)
        deck_s = 0.065 * math.cos(ang * 3.0 + p4) + 0.040 * math.sin(ang * 2.0 + p5)
        angs.append(ang)
        lobes.append(lobe)
        rim_waves.append(rim_w)
        deck_steps.append(deck_s)

    # 5 architectural latitude rings + tucked bottom hub + top hub
    # Ring 0: underside soffit fold | Ring 1: lower rim lip [sharp] | Ring 2: outer shoulder [sharp]
    # Ring 3: tabletop bevel lip [sharp] | Ring 4: inner flat sunlit tabletop shelf
    v_bot = bm_out.verts.new(_to_world(Vector((0.0, 0.0, -h_bot * 0.44))))
    v_top = bm_out.verts.new(_to_world(Vector((0.0, 0.0, h_top * 1.00))))
    rings: list[list[bmesh.types.BMVert]] = [[] for _ in range(5)]
    for si in range(n_rad):
        ca, sa = math.cos(angs[si]), math.sin(angs[si])
        lb = lobes[si]
        rw = rim_waves[si]
        ds = deck_steps[si]
        specs = (
            (0.52 * lb, -h_bot * (0.86 + 0.08 * rw)),   # Ring 0: vaulted underside soffit
            (0.95 * lb, -h_bot * (0.34 - 0.14 * rw)),   # Ring 1: lower overhang rim lip
            (1.00 * lb, h_top * (0.24 + 0.10 * rw)),    # Ring 2: outer overhang upper shoulder
            (0.68 * lb, h_top * (0.86 + 0.07 * ds)),    # Ring 3: tabletop bevel edge (bold 38-45 deg shoulder)
            (0.34 * lb, h_top * (0.96 + 0.04 * ds)),    # Ring 4: inner flat sunlit deck
        )
        for ri, (rf, z_loc) in enumerate(specs):
            rings[ri].append(bm_out.verts.new(_to_world(Vector((ca * rx * rf, sa * ry * rf, z_loc)))))

    z0, z1 = z_range
    sun_dir = Vector((0.40, -0.34, 0.85)).normalized()
    plate_faces: list[bmesh.types.BMFace] = []

    def _zone_uv_col(
        wp: Vector, fn: Vector, zone: int, zone_t: float
    ) -> tuple[tuple[float, float], tuple[float, float, float, float]]:
        gh = clamp01((wp.z - z0) / max(z1 - z0, 0.5))
        sb = clamp01(fn.dot(sun_dir) * 0.5 + 0.5)
        macro = 0.03 * math.sin(wp.x * 0.48 + wp.y * 0.36) * math.cos(wp.y * 0.42 - wp.z * 0.28)
        u = 0.5 + (wp.x * 0.085 + wp.y * 0.055)
        if zone == 0:
            # Vaulted shaded underside -> deep cool rainforest jade (#234B38 target, linear COLOR_0 >= 0.29)
            vv = clamp01(lerp(0.07, 0.23, zone_t) + macro)
            lit = clamp01(0.16 * gh + 0.26 * sb + 0.14 * zone_t + tone_bias * 0.50)
            col = safe_vcol(
                lerp(0.41, 0.54, lit),
                lerp(0.59, 0.72, lit),
                lerp(0.67, 0.76, lit),
                min_luma=0.57,
                max_luma=0.72,
            )
        elif zone == 1:
            # Outer overhang rim fascia -> crisp directional mid-deep emerald band
            vv = clamp01(lerp(0.30, 0.54, 0.35 * zone_t + 0.65 * sb) + macro)
            lit = clamp01(0.22 * gh + 0.56 * sb + 0.10 + tone_bias * 0.65)
            col = safe_vcol(
                lerp(0.52, 0.80, lit),
                lerp(0.69, 0.88, lit),
                lerp(0.70, 0.76, lit),
                min_luma=0.61,
                max_luma=0.84,
            )
        elif zone == 2:
            # Upper bevel shoulder -> crisp sunlit graphic bevel plane
            vv = clamp01(lerp(0.58, 0.82, 0.40 * gh + 0.60 * sb) + macro)
            lit = clamp01(0.28 * gh + 0.56 * sb + 0.14 + tone_bias * 0.85)
            col = safe_vcol(
                lerp(0.68, 0.93, lit),
                lerp(0.80, 0.96, lit),
                lerp(0.76, 0.86, lit),
                min_luma=0.70,
                max_luma=0.91,
            )
        else:
            # Flat sunlit tabletop deck -> warm sunlit olive-lime (#6BA346 target)
            vv = clamp01(lerp(0.78, 0.96, 0.46 * gh + 0.34 * sb + 0.20 * zone_t) + macro)
            lit = clamp01(0.42 * gh + 0.36 * sb + 0.22 + tone_bias)
            col = safe_vcol(
                lerp(0.80, 0.95, lit),
                lerp(0.88, 0.98, lit),
                lerp(0.82, 0.90, lit),
                min_luma=0.80,
                max_luma=0.94,
            )
        return (u, vv), col

    def _emit_plate_face(
        verts: tuple[bmesh.types.BMVert, ...],
        exp_out: Vector,
        zone: int,
        zone_ts: tuple[float, ...],
    ) -> bmesh.types.BMFace:
        # Compute clean geometric normal oriented outward so per-zone lighting breaks crisply at creases
        e1 = verts[1].co - verts[0].co
        e2 = verts[2].co - verts[0].co
        fn = e1.cross(e2)
        if fn.length_squared < 1e-10:
            fn = exp_out.normalized()
        else:
            fn.normalize()
            if fn.dot(exp_out) < 0.0:
                fn = -fn
        uvs, cols = [], []
        for v, zt in zip(verts, zone_ts):
            uv_p, col_p = _zone_uv_col(v.co, fn, zone, zt)
            uvs.append(uv_p)
            cols.append(col_p)
        f = _add_face_outward(bm_out, verts, fn, 1, uv_layer, col_layer, tuple(uvs), tuple(cols), smooth=False)
        f.normal_update()
        plate_faces.append(f)
        return f

    # Bottom vaulted soffit fan (v_bot -> Ring 0): outward points downward
    down_vec = rot_mat @ Vector((0.0, 0.0, -1.0))
    up_vec = rot_mat @ Vector((0.0, 0.0, 1.0))
    for si in range(n_rad):
        sj = (si + 1) % n_rad
        _emit_plate_face((v_bot, rings[0][sj], rings[0][si]), down_vec, zone=0, zone_ts=(0.0, 0.55, 0.55))

    # 4 quad bands around the umbrella profile
    band_cfg = (
        (0, 1, 0, (0.55, 0.55, 1.0, 1.0)),  # Ring 0 -> Ring 1: underside soffit
        (1, 2, 1, (0.0, 0.0, 1.0, 1.0)),    # Ring 1 -> Ring 2: outer rim fascia
        (2, 3, 2, (0.0, 0.0, 1.0, 1.0)),    # Ring 2 -> Ring 3: upper bevel shoulder
        (3, 4, 3, (0.25, 0.25, 0.78, 0.78)),  # Ring 3 -> Ring 4: outer flat sunlit deck
    )
    for r_lo, r_hi, z_id, z_ts in band_cfg:
        ra, rb = rings[r_lo], rings[r_hi]
        for si in range(n_rad):
            sj = (si + 1) % n_rad
            v0, v1, v2, v3 = ra[si], ra[sj], rb[sj], rb[si]
            mid = (v0.co + v1.co + v2.co + v3.co) * 0.25
            rad_out = (mid - center)
            rad_out.z = 0.0
            if z_id == 0:
                exp = down_vec * 0.85 + rad_out.normalized() * 0.15 if rad_out.length_squared > 1e-6 else down_vec
            elif z_id == 1:
                exp = rad_out.normalized() if rad_out.length_squared > 1e-6 else up_vec
            elif z_id == 2:
                exp = (rad_out.normalized() * 0.65 + up_vec * 0.76).normalized() if rad_out.length_squared > 1e-6 else up_vec
            else:
                exp = up_vec
            _emit_plate_face((v0, v1, v2, v3), exp, zone=z_id, zone_ts=z_ts)

    # Top inner flat sunlit tabletop fan (Ring 4 -> v_top)
    for si in range(n_rad):
        sj = (si + 1) % n_rad
        _emit_plate_face((rings[4][si], rings[4][sj], v_top), up_vec, zone=3, zone_ts=(0.78, 0.78, 1.0))

    # Selective sharp creases: horizontal rim & tabletop bevel rings + radial fold breaks >= 36 deg
    if sharp_edges_out is not None:
        # Crisp horizontal architectural crease rings (Ring 1 lower lip, Ring 2 outer shoulder, Ring 3 deck lip)
        for ri in (1, 2, 3):
            ring = rings[ri]
            for si in range(n_rad):
                sj = (si + 1) % n_rad
                e = bm_out.edges.get((ring[si], ring[sj]))
                if e is not None:
                    sharp_edges_out.append(e)
        # Selective radial crease breaks where adjacent faceted lobe planes meet at >= 36 deg
        # (plus bold lobe promontory/bay ridges on the outer fascia & shoulder >= 24 deg)
        crease_rad = math.radians(36.0)
        rim_crease_rad = math.radians(24.0)
        for ri in range(4):
            ra, rb = rings[ri], rings[ri + 1]
            thresh = rim_crease_rad if ri in (1, 2) else crease_rad
            for si in range(n_rad):
                e = bm_out.edges.get((ra[si], rb[si]))
                if e is not None and len(e.link_faces) == 2:
                    f0, f1 = e.link_faces[0], e.link_faces[1]
                    if f0.normal.length_squared > 1e-8 and f1.normal.length_squared > 1e-8:
                        if f0.normal.angle(f1.normal) >= thresh:
                            sharp_edges_out.append(e)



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
    half_width: float,
    tone: float,
    seed: float,
    roll_rad: float = 0.0,
    sharp_edges_out: list[bmesh.types.BMEdge] | None = None,
) -> None:
    """Smooth-shaded solid 3D arching coconut palm frond with subtle V-fold depth (~144 tris).

    Integrates petiole into the arched rachis for a seamless flow, uses a sleek sweeping
    feathered coconut-palm silhouette with only subtle staggered natural wind-splits (no
    jagged sawtooth and no thin needle tip), and applies selective sharp creases strictly
    on outer leaf margins so upper and lower V-fold surfaces stay velvety smooth.
    """
    rad = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))

    n_st = 12
    sway_amp = (hash1(seed, 1.7) - 0.5) * 0.28
    centers: list[Vector] = []
    ts: list[float] = []
    for i in range(n_st):
        t = i / (n_st - 1)
        ts.append(t)
        # Monotonic fluid outward reach slowing gently into a natural drooping tip (never hooks backward)
        s = length * (0.03 + 0.97 * (1.14 * t - 0.14 * t * t))
        # Proud initial fountain rise arcing smoothly over into a graceful coconut-palm droop
        z = rise * math.sin(t * math.pi * 0.60) - droop * (t ** 2.0)
        sway = math.sin(t * math.pi) * sway_amp
        centers.append(origin + rad * s + side * sway + Vector((0.0, 0.0, z)))

    # Subtle, staggered, asymmetric wind-partings along mid-blade (gentle ~0.78 cleft, NEVER sawtooth)
    split_l = {4 + int(hash1(seed, 3.1) * 2.0), 8 + int(hash1(seed, 4.3) * 2.0)}
    split_r = {5 + int(hash1(seed, 5.7) * 2.0), 7 + int(hash1(seed, 6.9) * 2.0)}

    rings: list[list[bmesh.types.BMVert]] = []
    ring_frames: list[tuple[Vector, Vector, Vector]] = []
    for i in range(n_st):
        t = ts[i]
        if i == 0:
            tang = (centers[1] - centers[0]).normalized()
        elif i == n_st - 1:
            tang = (centers[i] - centers[i - 1]).normalized()
        else:
            tang = (centers[i + 1] - centers[i - 1]).normalized()

        s_vec = Vector((0.0, 0.0, 1.0)).cross(tang)
        s_vec = s_vec.normalized() if s_vec.length > 1e-4 else side
        up_vec = tang.cross(s_vec).normalized()

        # Subtle natural frond roll along the arch so neighbouring plumes catch varied light
        if abs(roll_rad) > 1e-4:
            ang_r = roll_rad * smoothstep(0.10, 0.95, t)
            cr, sr = math.cos(ang_r), math.sin(ang_r)
            s_new = (s_vec * cr + up_vec * sr).normalized()
            up_vec = (up_vec * cr - s_vec * sr).normalized()
            s_vec = s_new
        ring_frames.append((tang, s_vec, up_vec))

        # Smooth transition from sturdy petiole stem (t < 0.14) into sleek sweeping feather plume
        blade_w = smoothstep(0.05, 0.24, t)
        # Keep blade_t <= 0.94 at the final ring so the frond tapers smoothly into a crisp point (no hair whisker)
        blade_t = clamp01((t - 0.06) / 0.98)
        env = (math.sin(blade_t * math.pi) ** 0.72) * (1.0 - 0.16 * blade_t) * blade_w
        # Gentle organic margin flow + subtle asymmetric wind-splits
        wave_l = 1.0 + 0.035 * math.sin(t * math.pi * 3.0 + seed * 0.7)
        wave_r = 1.0 + 0.035 * math.cos(t * math.pi * 3.0 + seed * 1.1)
        part_l = 0.78 if i in split_l else 1.0
        part_r = 0.78 if i in split_r else 1.0

        pet_hw = lerp(0.062, 0.036, t)
        hw_l = max(pet_hw, half_width * env * part_l * wave_l)
        hw_r = max(pet_hw, half_width * env * part_r * wave_r)

        # Solid sculptural rachis thickness tapering cleanly toward tip
        th_top = lerp(0.064, 0.022, t)
        th_bot = lerp(0.058, 0.020, t)
        # Crisp subtle coconut-palm V-fold dihedral (~24-28 deg downward slope off central rachis)
        v_droop = lerp(0.0, 0.30, env) * (0.88 if (i in split_l or i in split_r) else 1.0)
        # Gentle forward leaflet sweep along frond direction
        fwd = tang * (0.15 * env)

        c = centers[i]
        # 6-vertex closed chevron cross-section (CCW in (s_vec, up_vec) plane):
        # 0: top midrib ridge, 1: L arched shoulder, 2: L outer leaflet edge,
        # 3: bottom rachis keel, 4: R outer leaflet edge, 5: R arched shoulder
        pts = [
            c + up_vec * th_top,
            c + s_vec * (hw_l * 0.50) + up_vec * (th_top * 0.42 - v_droop * 0.34) + fwd * 0.42,
            c + s_vec * hw_l - up_vec * v_droop + fwd,
            c - up_vec * th_bot,
            c - s_vec * hw_r - up_vec * v_droop + fwd,
            c - s_vec * (hw_r * 0.50) + up_vec * (th_top * 0.42 - v_droop * 0.34) + fwd * 0.42,
        ]
        rings.append([bm.verts.new(p) for p in pts])

    # Continuous world-aware emerald COLOR_0 calibrated to sunlit #6BA346 (less chartreuse!)
    # Texture jungle_foliage.png carries deep_jade -> mid_emerald -> sun_emerald along V:
    # keeping B in 0.75..0.85 avoids acid yellow-chartreuse and matches the kapok palette.
    sun_dir = Vector((0.38, -0.34, 0.86)).normalized()
    us = (0.50, 0.28, 0.08, 0.50, 0.92, 0.72)

    def _frond_vcol(t: float, k: int, tang: Vector, s_vec: Vector, up_vec: Vector) -> tuple[float, float, float, float]:
        if k == 0:
            n_est = up_vec
        elif k == 1:
            n_est = (up_vec * 0.85 + s_vec * 0.52).normalized()
        elif k == 2:
            n_est = (up_vec * 0.60 + s_vec * 0.80).normalized()
        elif k == 3:
            n_est = -up_vec
        elif k == 4:
            n_est = (up_vec * 0.60 - s_vec * 0.80).normalized()
        else:
            n_est = (up_vec * 0.85 - s_vec * 0.52).normalized()

        sb = clamp01(n_est.dot(sun_dir) * 0.5 + 0.5)
        nz = clamp01(n_est.z * 0.5 + 0.5)
        if k == 3:
            # Cool jade-teal V-fold underside keel
            lit = clamp01(0.08 + 0.16 * t + 0.15 * sb)
        else:
            # Subtle sunlit midrib highlight (k==0) + warm #6BA346 crown arch shading down to emerald wings
            ridge_boost = 0.09 if k == 0 else (-0.05 if k in (2, 4) else 0.0)
            lit = clamp01(0.24 + 0.34 * t + 0.26 * sb + 0.16 * nz + ridge_boost)
        lit = smoothstep(0.04, 0.96, lit)
        r = lerp(0.50, 0.92, lit) * tone
        g = lerp(0.67, 0.97, lit) * tone
        b = lerp(0.76, 0.84, lit) * tone
        return safe_vcol(r, g, b, min_luma=0.57, max_luma=0.91)

    ring_cols = [
        tuple(_frond_vcol(ts[i], k, *ring_frames[i]) for k in range(6))
        for i in range(n_st)
    ]

    for i in range(n_st - 1):
        t0, t1 = ts[i], ts[i + 1]
        # Map V smoothly from 0.18 (rich emerald base) -> 0.85 (sunlit #6BA346 crown arch & tip)
        v0 = lerp(0.18, 0.85, t0)
        v1 = lerp(0.18, 0.85, t1)
        tang_mid = (centers[i + 1] - centers[i]).normalized()
        for k in range(6):
            kn = (k + 1) % 6
            va, vb, vc, vd = rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]
            edge_ccw = (vb.co - va.co) + (vc.co - vd.co)
            out_n = tang_mid.cross(edge_ccw)
            if out_n.length_squared < 1e-10:
                out_n = (va.co + vb.co + vc.co + vd.co) * 0.25 - (centers[i] + centers[i + 1]) * 0.5
            _add_face_outward(
                bm, (va, vb, vc, vd), out_n, 1, uv_layer, col_layer,
                ((us[k], v0), (us[kn], v0), (us[kn], v1), (us[k], v1)),
                (ring_cols[i][k], ring_cols[i][kn], ring_cols[i + 1][kn], ring_cols[i + 1][k]),
                smooth=True,
            )
        # Selective sharp crease ONLY along left/right outer leaf margins (k=2, k=4)
        # to prevent opposite-normal dark pinching while keeping upper & lower V-fold surfaces velvety smooth
        if sharp_edges_out is not None:
            for margin_k in (2, 4):
                e = bm.edges.get((rings[i][margin_k], rings[i + 1][margin_k]))
                if e is not None:
                    sharp_edges_out.append(e)

    # Closed base cap tucked solidly inside crownshaft
    bdir = (centers[0] - centers[1]).normalized()
    bctr = bm.verts.new(centers[0] + bdir * 0.06)
    cb = safe_vcol(0.54 * tone, 0.70 * tone, 0.72 * tone, 0.57, 0.76)
    for k in range(6):
        kn = (k + 1) % 6
        _add_face_outward(
            bm, (rings[0][kn], rings[0][k], bctr), bdir, 1, uv_layer, col_layer,
            ((0.5, 0.16), (0.3, 0.16), (0.5, 0.12)), (cb, cb, cb), smooth=True,
        )

    # Clean tapered palm point (proportional to final ring width — zero thin needle whisker)
    tdir = (centers[-1] - centers[-2]).normalized()
    tip = bm.verts.new(centers[-1] + tdir * 0.11)
    ct = ring_cols[-1][0]
    for k in range(6):
        kn = (k + 1) % 6
        _add_face_outward(
            bm, (rings[-1][k], rings[-1][kn], tip), tdir, 1, uv_layer, col_layer,
            ((us[k], 0.85), (us[kn], 0.85), (0.5, 0.90)),
            (ring_cols[-1][k], ring_cols[-1][kn], ct), smooth=True,
        )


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
    roll_rad: float = 0.0,
    sharp_edges_out: list[bmesh.types.BMEdge] | None = None,
) -> None:
    """Smooth-shaded solid 3D broad banana-palmetto paddle blade with creased central midrib (~144 tris).

    Flows seamlessly from a grooved petiole into a broad rounded tropical paddle blade with
    subtle asymmetric wind-partings. Upper and lower curved blade halves stay velvety smooth
    while selective sharp creases define the central midrib channel, underside keel, and outer margins.
    """
    rad = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))

    # Non-uniform station distribution: clean sturdy petiole (0..0.21) + dense silky stations along the arched blade belly
    ts = [0.00, 0.11, 0.21, 0.30, 0.39, 0.48, 0.57, 0.66, 0.75, 0.84, 0.92, 1.00]
    n_st = len(ts)
    sway_amp = (hash1(seed, 2.3) - 0.5) * 0.22
    centers: list[Vector] = []
    for t in ts:
        # Monotonic outward sweep from tucked petiole base to broad arching paddle tip
        s = length * (0.02 + 0.98 * (1.08 * t - 0.08 * t * t))
        # Fluid continuous fountain-like banana arch (zero abrupt snap-bend at apex)
        z = rise * math.sin(t * math.pi * 0.68) - droop * (t ** 1.85)
        sway = math.sin(t * math.pi) * sway_amp
        centers.append(origin + rad * s + side * sway + Vector((0.0, 0.0, z)))

    # Subtle staggered mid-blade wind-partings (gentle 0.82 cleft on broad belly, never pinched near tip)
    split_l = {4 + int(hash1(seed, 3.1) * 2.0)}
    split_r = {6 + int(hash1(seed, 5.7) * 2.0)}

    rings: list[list[bmesh.types.BMVert]] = []
    ring_frames: list[tuple[Vector, Vector, Vector]] = []
    for i in range(n_st):
        t = ts[i]
        if i == 0:
            tang = (centers[1] - centers[0]).normalized()
        elif i == n_st - 1:
            tang = (centers[i] - centers[i - 1]).normalized()
        else:
            tang = (centers[i + 1] - centers[i - 1]).normalized()

        s_vec = Vector((0.0, 0.0, 1.0)).cross(tang)
        s_vec = s_vec.normalized() if s_vec.length > 1e-4 else side
        up_vec = tang.cross(s_vec).normalized()

        # Gentle axial leaf roll so neighbouring paddles catch varied sunlight planes
        if abs(roll_rad) > 1e-4:
            ang_r = roll_rad * smoothstep(0.12, 0.95, t)
            cr, sr = math.cos(ang_r), math.sin(ang_r)
            s_new = (s_vec * cr + up_vec * sr).normalized()
            up_vec = (up_vec * cr - s_vec * sr).normalized()
            s_vec = s_new
        ring_frames.append((tang, s_vec, up_vec))

        # Sturdy clasping petiole (t < 0.21) flaring smoothly into a lush broad banana-palmetto paddle
        blade_w = smoothstep(0.08, 0.28, t)
        blade_t = clamp01((t - 0.10) / 0.94)
        env = (math.sin(blade_t * math.pi) ** 0.44) * (1.0 - 0.08 * blade_t) * blade_w
        wave_l = 1.0 + 0.03 * math.sin(t * math.pi * 2.4 + seed * 0.7)
        wave_r = 1.0 + 0.03 * math.cos(t * math.pi * 2.4 + seed * 1.1)
        part_l = 0.82 if i in split_l else 1.0
        part_r = 0.82 if i in split_r else 1.0

        pet_hw = lerp(0.095, 0.048, t)
        hw_l = max(pet_hw, max_width * 0.5 * env * part_l * wave_l)
        hw_r = max(pet_hw, max_width * 0.5 * env * part_r * wave_r)

        # Solid midrib + open-book gull-wing banana cross-section (~42 deg crisp central midrib crease)
        th_top = lerp(0.068, 0.025, t)
        th_bot = lerp(0.076, 0.026, t)
        dome_h = 0.132 * env * (0.92 if (i in split_l or i in split_r) else 1.0)
        curl = 0.082 * env * (0.90 if (i in split_l or i in split_r) else 1.0)
        fwd = tang * (0.07 * env)

        c = centers[i]
        # 6-vertex closed cross-section (CCW in (s_vec, up_vec) plane):
        # 0: creased top central midrib channel, 1: smooth L lamina dome, 2: L outer margin,
        # 3: creased bottom midrib keel, 4: R outer margin, 5: smooth R lamina dome
        pts = [
            c + up_vec * (th_top * 0.55),
            c + s_vec * (hw_l * 0.50) + up_vec * (th_top * 0.55 + dome_h - curl * 0.10) + fwd * 0.45,
            c + s_vec * hw_l + up_vec * (th_top * 0.12 - curl) + fwd,
            c - up_vec * th_bot,
            c - s_vec * hw_r + up_vec * (th_top * 0.12 - curl) + fwd,
            c - s_vec * (hw_r * 0.50) + up_vec * (th_top * 0.55 + dome_h - curl * 0.10) + fwd * 0.45,
        ]
        rings.append([bm.verts.new(p) for p in pts])

    # Continuous world-coherent rainforest emerald COLOR_0 matching accepted kapok/palm/fig
    # (keeps B rich 0.77..0.86 and caps V at 0.78 to eliminate acid yellow-chartreuse)
    sun_dir = Vector((0.38, -0.34, 0.86)).normalized()
    us = (0.50, 0.27, 0.08, 0.50, 0.92, 0.73)

    def _blade_vcol(t: float, k: int, tang: Vector, s_vec: Vector, up_vec: Vector) -> tuple[float, float, float, float]:
        if k == 0:
            n_est = up_vec
        elif k == 1:
            n_est = (up_vec * 0.88 + s_vec * 0.47).normalized()
        elif k == 2:
            n_est = (up_vec * 0.56 + s_vec * 0.83).normalized()
        elif k == 3:
            n_est = -up_vec
        elif k == 4:
            n_est = (up_vec * 0.56 - s_vec * 0.83).normalized()
        else:
            n_est = (up_vec * 0.88 - s_vec * 0.47).normalized()

        sb = clamp01(n_est.dot(sun_dir) * 0.5 + 0.5)
        nz = clamp01(n_est.z * 0.5 + 0.5)
        if k == 3:
            # Cool deep jade-teal underside keel (#24543D range)
            lit = clamp01(0.06 + 0.14 * t + 0.14 * sb)
        else:
            # Subtle graphic midrib vein accent on k==0, lush curved emerald dome on k==1,5
            rib_delta = 0.07 if k == 0 else (-0.06 if k in (2, 4) else 0.02)
            lit = clamp01(0.20 + 0.30 * t + 0.28 * sb + 0.16 * nz + rib_delta)
        lit = smoothstep(0.04, 0.96, lit)
        r = lerp(0.47, 0.86, lit) * tone
        g = lerp(0.66, 0.95, lit) * tone
        b = lerp(0.77, 0.86, lit) * tone
        return safe_vcol(r, g, b, min_luma=0.57, max_luma=0.89)

    ring_cols = [
        tuple(_blade_vcol(ts[i], k, *ring_frames[i]) for k in range(6))
        for i in range(n_st)
    ]

    for i in range(n_st - 1):
        t0, t1 = ts[i], ts[i + 1]
        # Map V across rich jade -> sunlit emerald (0.15..0.78), staying clear of chartreuse top
        v0 = lerp(0.15, 0.78, t0)
        v1 = lerp(0.15, 0.78, t1)
        tang_mid = (centers[i + 1] - centers[i]).normalized()
        for k in range(6):
            kn = (k + 1) % 6
            va, vb, vc, vd = rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]
            edge_ccw = (vb.co - va.co) + (vc.co - vd.co)
            out_n = tang_mid.cross(edge_ccw)
            if out_n.length_squared < 1e-10:
                out_n = (va.co + vb.co + vc.co + vd.co) * 0.25 - (centers[i] + centers[i + 1]) * 0.5
            _add_face_outward(
                bm, (va, vb, vc, vd), out_n, 1, uv_layer, col_layer,
                ((us[k], v0), (us[kn], v0), (us[kn], v1), (us[k], v1)),
                (ring_cols[i][k], ring_cols[i][kn], ring_cols[i + 1][kn], ring_cols[i + 1][k]),
                smooth=True,
            )
        # Selective sharp creases: central midrib (k=0), underside keel (k=3), and outer leaf margins (k=2, 4)
        # Upper curved lamina domes (k=1, 5) and all lengthwise rings remain velvety smooth
        if sharp_edges_out is not None:
            for crease_k in (0, 2, 3, 4):
                e = bm.edges.get((rings[i][crease_k], rings[i + 1][crease_k]))
                if e is not None:
                    sharp_edges_out.append(e)

    # Closed base cap tucked cleanly inside pseudostem crown
    bdir = (centers[0] - centers[1]).normalized()
    bctr = bm.verts.new(centers[0] + bdir * 0.06)
    cb = safe_vcol(0.52 * tone, 0.69 * tone, 0.74 * tone, 0.57, 0.75)
    for k in range(6):
        kn = (k + 1) % 6
        _add_face_outward(
            bm, (rings[0][kn], rings[0][k], bctr), bdir, 1, uv_layer, col_layer,
            ((0.5, 0.14), (0.3, 0.14), (0.5, 0.10)), (cb, cb, cb), smooth=True,
        )

    # Clean rounded-pointed banana paddle tip (never a thin needle whisker)
    tdir = (centers[-1] - centers[-2]).normalized()
    tip = bm.verts.new(centers[-1] + tdir * 0.14 - Vector((0.0, 0.0, 0.03)))
    ct = ring_cols[-1][0]
    for k in range(6):
        kn = (k + 1) % 6
        _add_face_outward(
            bm, (rings[-1][k], rings[-1][kn], tip), tdir, 1, uv_layer, col_layer,
            ((us[k], 0.78), (us[kn], 0.78), (0.5, 0.82)),
            (ring_cols[-1][k], ring_cols[-1][kn], ct), smooth=True,
        )


# ---------------------------------------------------------------------------
# 4 Iconic Jungle Trees
# ---------------------------------------------------------------------------


def _finalize_obj(
    name: str,
    bm: bmesh.types.BMesh,
    bark_mat,
    leaf_mat,
    sharp_edges: list[bmesh.types.BMEdge] | None = None,
) -> bpy.types.Object:
    if sharp_edges:
        valid = list({e for e in sharp_edges if e is not None and e.is_valid})
        if valid:
            bmesh.ops.split_edges(bm, edges=valid)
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
    """pp_jungle_1: Emergent Buttressed Rainforest Kapok (~20.2 m, buried root -2.80 m, smooth-shaded)."""
    root_depth = 2.80
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")
    sharp_edges: list[bmesh.types.BMEdge] = []

    # 1) Monumental emergent column trunk (10-sided smooth-shaded) plunging solidly to Z = -2.80 m
    trunk_pts = [
        Vector((0.00, 0.00, -2.80)),
        Vector((0.00, 0.00, -1.55)),
        Vector((0.00, 0.00, -0.50)),
        Vector((0.00, 0.00, 0.00)),
        Vector((0.06, -0.03, 2.00)),
        Vector((0.18, -0.06, 4.50)),
        Vector((0.30, 0.02, 7.20)),
        Vector((0.26, 0.12, 10.00)),
        Vector((0.12, 0.10, 12.60)),
        Vector((0.06, 0.08, 16.05)),
    ]
    trunk_r = [0.94, 1.00, 1.04, 0.98, 0.80, 0.68, 0.60, 0.55, 0.50, 0.34]
    _add_tube(
        bm, uv, col, trunk_pts, trunk_r, sides=10, mat_idx=0, seed=101.0,
        c_start=(0.78, 0.78, 0.72), c_end=(0.78, 0.79, 0.72),
        root_depth=root_depth, root_lobes=6, lobe_phase=0.22, flatten_bottom_z=-root_depth,
        uv_v_scale=0.34, smooth=True, sharp_edges_out=sharp_edges, max_luma=0.90,
    )

    # 2) 6 bold sweeping sinuous plank-buttresses climbing 4.9..6.6 m up the bole & plunging to -2.80 m
    #    Smooth-shaded concave flanks with selective sharp creases ONLY on the outer dorsal spines.
    buttress_specs = [
        # (yaw, top_z, reach_ground, thickness, sway_amp)
        (0.14, 6.60, 3.40, 0.32, 0.42),
        (1.18, 5.25, 2.80, 0.27, -0.36),
        (2.24, 6.20, 3.25, 0.30, 0.45),
        (3.26, 4.90, 2.70, 0.26, -0.32),
        (4.32, 6.40, 3.30, 0.31, 0.40),
        (5.28, 5.10, 2.85, 0.27, -0.40),
    ]
    for bi, (yaw, top_z, reach_g, thick, sway) in enumerate(buttress_specs):
        _add_buttress_fin(
            bm, uv, col, yaw=yaw, root_depth=root_depth,
            top_z=top_z,
            reach_ground=reach_g,
            reach_bottom=reach_g * 0.96,  # stays wide below Z=0 for zero-gap 35-deg slope grounding
            thickness=thick,
            seed=180.0 + bi * 19.0,
            sway_amp=sway,
            smooth=True,
            sharp_edges_out=sharp_edges,
        )

    # 3) Cathedral emergent branching: 6 staggered asymmetric primary boughs + 6 steeply tucked secondary forks
    #    Every primary bough, secondary fork, and apex tip penetrates deeply UP into the unified canopy core
    #    so ZERO bare wood ends or stubs ever show in open air beneath the foliage.
    limb_specs = [
        # (ang, reach, tip_z, z_start, r0)
        (0.20, 4.95, 17.65, 12.85, 0.40),  # 0: proud upper-right terrace bough -> deep inside Mass 1 / Billow A
        (1.28, 4.55, 18.10, 13.45, 0.38),  # 1: high emergent back-right crown bough -> deep inside Mass 1 / Billow C
        (2.36, 5.45, 17.25, 12.25, 0.42),  # 2: heroic wide cantilevered left wing bough -> deep inside Mass 1 / Billow D
        (3.40, 4.65, 16.35, 11.65, 0.37),  # 3: stepped lower-left sub-canopy terrace bough -> deep inside Mass 3
        (4.44, 4.85, 16.95, 12.35, 0.39),  # 4: broad sweeping mid-front-left arm -> deep inside Mass 1 / Mass 3
        (5.38, 4.45, 16.55, 11.90, 0.35),  # 5: stepped lower-right sub-canopy arm -> deep inside Billow A
    ]
    limb_ctrl: list[list[Vector]] = []
    branch_tips: list[tuple[str, Vector]] = []
    for li, (ang, reach, tip_z, z_start, r0) in enumerate(limb_specs):
        d = Vector((math.cos(ang), math.sin(ang), 0.0))
        s = Vector((-math.sin(ang), math.cos(ang), 0.0))
        sw_sign = 1.0 if li % 2 == 0 else -1.0
        t_c = Vector((lerp(0.18, 0.02, clamp01((z_start - 11.0) / 3.8)), lerp(0.11, 0.05, clamp01((z_start - 11.0) / 3.8)), z_start))
        p0 = t_c
        p1 = p0 + d * (reach * 0.28) + s * (0.22 * sw_sign) + Vector((0.0, 0.0, (tip_z - z_start) * 0.36))
        p2 = p0 + d * (reach * 0.56) + s * (0.10 * sw_sign) + Vector((0.0, 0.0, (tip_z - z_start) * 0.68))
        p3 = p0 + d * (reach * 0.80) - s * (0.12 * sw_sign) + Vector((0.0, 0.0, (tip_z - z_start) * 0.88))
        p4 = p0 + d * reach + Vector((0.0, 0.0, tip_z - z_start))
        _add_tube(
            bm, uv, col, [p0, p1, p2, p3, p4],
            [r0, r0 * 0.78, r0 * 0.58, r0 * 0.42, r0 * 0.26],
            sides=6, mat_idx=0, seed=210.0 + li * 17.0,
            c_start=(0.80, 0.80, 0.73), c_end=(0.73, 0.75, 0.68),
            uv_v_scale=0.38, smooth=True, max_luma=0.90,
        )
        limb_ctrl.append([p0, p1, p2, p3, p4])
        branch_tips.append((f"limb_{li}", p4))

        # Secondary sturdy upward-rising fork anchored on upper-mid bough, plunging deeply into canopy interior
        f_ang = ang + (0.36 if li % 2 == 0 else -0.36)
        fd = Vector((math.cos(f_ang), math.sin(f_ang), 0.0))
        fp0 = p1.lerp(p2, 0.72)
        fp1 = fp0 + fd * 0.65 + Vector((0.0, 0.0, 1.30))
        fp2 = fp0 + fd * 1.25 + Vector((0.0, 0.0, 2.55))
        _add_tube(
            bm, uv, col, [fp0, fp1, fp2],
            [r0 * 0.50, r0 * 0.34, r0 * 0.20],
            sides=5, mat_idx=0, seed=310.0 + li * 23.0,
            c_start=(0.77, 0.78, 0.71), c_end=(0.71, 0.73, 0.66),
            uv_v_scale=0.42, smooth=True, max_luma=0.90,
        )
        branch_tips.append((f"fork_{li}", fp2))

    # Central emergent crown leader (rising cleanly through M1 into emergent upper umbrella S1) + twin apex forks
    leader_pts = [
        Vector((0.04, 0.06, 14.10)),
        Vector((0.22, 0.20, 16.05)),
        Vector((0.48, 0.36, 18.10)),
        Vector((0.68, 0.52, 20.25)),
    ]
    _add_tube(
        bm, uv, col, leader_pts, [0.38, 0.31, 0.23, 0.15],
        sides=6, mat_idx=0, seed=290.0,
        c_start=(0.84, 0.84, 0.77), c_end=(0.89, 0.89, 0.81),
        uv_v_scale=0.38, smooth=True, max_luma=0.90,
    )
    branch_tips.append(("leader", leader_pts[-1]))
    for fi, (ang, reach, dz) in enumerate(((2.55, 1.85, 2.55), (5.70, 1.75, 2.50))):
        fd = Vector((math.cos(ang), math.sin(ang), 0.0))
        ap0 = leader_pts[1]
        ap1 = ap0 + fd * (reach * 0.52) + Vector((0.0, 0.0, dz * 0.55))
        ap2 = ap0 + fd * reach + Vector((0.0, 0.0, dz))
        _add_tube(
            bm, uv, col, [ap0, ap1, ap2], [0.24, 0.18, 0.12],
            sides=5, mat_idx=0, seed=295.0 + fi * 11.0,
            c_start=(0.85, 0.85, 0.78), c_end=(0.90, 0.90, 0.82),
            uv_v_scale=0.42, smooth=True, max_luma=0.90,
        )
        branch_tips.append((f"apex_{fi}", ap2))

    # Helper to sample approximate trunk center & radius at height z (for smooth tangential trunk-wrapping)
    def _trunk_at(z_val: float) -> tuple[float, float, float]:
        for k in range(len(trunk_pts) - 1):
            z_a, z_b = trunk_pts[k].z, trunk_pts[k + 1].z
            if z_a <= z_val <= z_b:
                u = (z_val - z_a) / max(z_b - z_a, 1e-5)
                tx = lerp(trunk_pts[k].x, trunk_pts[k + 1].x, u)
                ty = lerp(trunk_pts[k].y, trunk_pts[k + 1].y, u)
                tr = lerp(trunk_r[k], trunk_r[k + 1], u)
                return tx, ty, tr
        return trunk_pts[-1].x, trunk_pts[-1].y, trunk_r[-1]

    def _smootherstep(e0: float, e1: float, x: float) -> float:
        t = clamp01((x - e0) / (e1 - e0)) if abs(e1 - e0) > 1e-8 else 0.0
        return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)

    # 4) 3 bold, C-infinity smooth tangential woody lianas (0.16-0.24 m diameter near branches & trunk collars).
    #    Evaluated in smooth cylindrical spiral coordinates with wide continuous radial decay so every wrap
    #    glides tangentially onto the trunk helix with ZERO mid-trunk elbow kink.

    # Liana A: Dominant trunk-wrapping climbing woody liana ascending from buttress cleft into limb 0
    liana_a_ctrl: list[Vector] = []
    for k in range(9):
        u = k / 8.0
        z = lerp(0.85, 12.25, u)
        tx, ty, tr = _trunk_at(z)
        ang = -0.15 + u * math.tau * 0.96
        radial_mul = lerp(0.88, 1.06, _smootherstep(0.0, 0.25, u)) + 0.05 * math.sin(u * math.pi) + 0.06 * _smootherstep(0.76, 1.0, u)
        liana_a_ctrl.append(Vector((tx + math.cos(ang) * tr * radial_mul, ty + math.sin(ang) * tr * radial_mul, z)))
    l0_p1, l0_p2 = limb_ctrl[0][1], limb_ctrl[0][2]
    liana_a_ctrl.append(l0_p1 + Vector((0.0, 0.0, -0.28)))
    liana_a_ctrl.append(l0_p1.lerp(l0_p2, 0.55) + Vector((0.0, 0.0, -0.14)))
    liana_a_ctrl.append(l0_p2 + Vector((0.0, 0.0, 0.02)))
    liana_a_pts = _eval_catmull_rom(liana_a_ctrl, 19)
    liana_a_rads = []
    for k in range(len(liana_a_pts)):
        t = k / (len(liana_a_pts) - 1)
        r = lerp(0.120, 0.088, math.sin(t * math.pi * 0.85)) + 0.018 * smoothstep(0.70, 1.0, t)
        liana_a_rads.append(r)
    _add_tube(
        bm, uv, col, liana_a_pts, liana_a_rads, sides=6, mat_idx=0, seed=451.0,
        c_start=(0.68, 0.75, 0.59), c_end=(0.72, 0.79, 0.62),
        uv_v_scale=0.45, smooth=True, max_luma=0.88,
    )

    # Liana B: Hero asymmetric tangential gravity-draped woody liana off limb 2 spiraling smoothly around trunk
    #          Uniform smooth helical angular sweep + wide quintic radial decay from t=0..0.86 -> ZERO elbow kink!
    l2_anchor = limb_ctrl[2][2].lerp(limb_ctrl[2][3], 0.25)
    tx_b0, ty_b0, _ = _trunk_at(l2_anchor.z)
    r_b0 = math.hypot(l2_anchor.x - tx_b0, l2_anchor.y - ty_b0)
    ang_b0 = math.atan2(l2_anchor.y - ty_b0, l2_anchor.x - tx_b0)
    liana_b_pts: list[Vector] = []
    liana_b_rads: list[float] = []
    n_b = 23
    for k in range(n_b):
        t = k / (n_b - 1)
        # Smooth, relaxed monotonic gravity descent from limb 2 down to lower trunk wrap
        z = lerp(l2_anchor.z, 3.00, t) - 0.65 * math.sin(t * math.pi) * (1.0 - 0.45 * t)
        tx, ty, tr = _trunk_at(z)
        # Gentle uniform-rate helical sweep so projected silhouette never bends sharply at trunk contact
        ang = ang_b0 + 2.55 * (0.48 * t + 0.52 * (t ** 1.18))
        # Wide C2 quintic radial decay across t=0..0.86 so curve kisses the trunk tangentially with dR/dt = 0
        s_rad = _smootherstep(0.0, 0.86, t)
        r_hug = tr + lerp(0.06, -0.10, _smootherstep(0.80, 1.0, t))
        rad = lerp(r_b0, r_hug, s_rad)
        liana_b_pts.append(Vector((tx + math.cos(ang) * rad, ty + math.sin(ang) * rad, z)))
        # 0.24 m dia (r=0.120) at branch anchor -> 0.168 m (r=0.084) mid-drape -> 0.20 m wrapping trunk
        dip = math.sin(clamp01(t * 1.15) * math.pi)
        liana_b_rads.append(max(0.082, lerp(0.120, 0.102, t) - 0.028 * dip))
    _add_tube(
        bm, uv, col, liana_b_pts, liana_b_rads, sides=6, mat_idx=0, seed=468.0,
        c_start=(0.71, 0.78, 0.61), c_end=(0.66, 0.73, 0.58),
        uv_v_scale=0.45, smooth=True, max_luma=0.88,
    )

    # Liana C: Higher, shorter asymmetric tangential woody drape off inner-mid limb 4 spiraling into upper bole
    l4_anchor = limb_ctrl[4][1].lerp(limb_ctrl[4][2], 0.68)
    tx_c0, ty_c0, _ = _trunk_at(l4_anchor.z)
    r_c0 = math.hypot(l4_anchor.x - tx_c0, l4_anchor.y - ty_c0)
    ang_c0 = math.atan2(l4_anchor.y - ty_c0, l4_anchor.x - tx_c0)
    liana_c_pts: list[Vector] = []
    liana_c_rads: list[float] = []
    n_c = 15
    for k in range(n_c):
        t = k / (n_c - 1)
        z = lerp(l4_anchor.z, 8.35, t) - 0.36 * math.sin(t * math.pi) * (1.0 - 0.4 * t)
        tx, ty, tr = _trunk_at(z)
        ang = ang_c0 - 1.95 * (0.45 * t + 0.55 * (t ** 1.18))
        s_rad = _smootherstep(0.0, 0.84, t)
        r_hug = tr + lerp(0.06, -0.09, _smootherstep(0.78, 1.0, t))
        rad = lerp(r_c0, r_hug, s_rad)
        liana_c_pts.append(Vector((tx + math.cos(ang) * rad, ty + math.sin(ang) * rad, z)))
        dip = math.sin(t * math.pi)
        liana_c_rads.append(max(0.080, lerp(0.110, 0.096, t) - 0.022 * dip))
    _add_tube(
        bm, uv, col, liana_c_pts, liana_c_rads, sides=6, mat_idx=0, seed=489.0,
        c_start=(0.70, 0.77, 0.60), c_end=(0.66, 0.74, 0.58),
        uv_v_scale=0.45, smooth=True, max_luma=0.88,
    )

    # 5) Sculpted, multi-tiered, flat-topped tropical umbrella plates (9 architectural plates across 3 height tiers):
    #    Broad flat sunlit decks (#6BA346), crisp beveled overhang rims, vaulted shaded undersides (#234B38),
    #    and staggered heights so dark-bark cathedral boughs & tier steps breathe visibly between plates.
    #    Tuple: (center, (rx, ry), h_top, h_bot, tone_bias, tilt_rad, n_rad, lobe_strength)
    plates = [
        # Tier 1 — Lower cantilevered sub-canopy umbrella plates fanning over limbs 3, 5, 4, 2, 0, 1
        (Vector((-4.40, -1.05, 16.60)), (3.85, 3.25), 1.25, 0.72, -0.06, 0.05, 12, 0.95),  # L3: lowest left wing
        (Vector((2.90, -3.50, 16.85)), (3.75, 3.15), 1.22, 0.72, -0.05, 0.05, 12, 0.95),   # L5: lowest right-front
        (Vector((-1.15, -4.55, 17.25)), (3.85, 3.20), 1.25, 0.72, -0.03, 0.05, 12, 0.95),  # L4: mid-front shelf
        (Vector((-3.85, 3.80, 17.50)), (4.10, 3.45), 1.28, 0.74, -0.02, 0.05, 12, 0.98),   # L2: wide back-left wing
        (Vector((4.95, 1.15, 17.85)), (4.05, 3.40), 1.30, 0.74, 0.00, 0.05, 12, 0.98),     # L0: proud right terrace
        (Vector((1.55, 4.40, 18.25)), (3.85, 3.25), 1.28, 0.74, 0.02, 0.04, 12, 0.95),     # L1: high back-right terrace

        # Tier 2 — Broad central hero flat-topped kapok umbrella deck spanning upper crown forks
        (Vector((-0.15, 0.35, 18.65)), (6.40, 5.65), 1.55, 0.92, 0.04, 0.03, 16, 1.02),    # M1: hero main parasol

        # Tier 3 — Emergent stepped upper summit umbrella + offset sunlit crown crest (~22.4 m peak, seated cleanly)
        (Vector((0.75, 0.75, 20.15)), (4.60, 4.00), 1.38, 0.68, 0.08, 0.03, 14, 0.98),     # S1: emergent 2nd story
        (Vector((-0.55, 1.15, 21.35)), (2.85, 2.45), 1.05, 0.52, 0.12, 0.03, 12, 0.90),    # S2: sunlit summit cap
    ]

    # Verify every primary bough, secondary fork, leader, and apex tip sits strictly inside a plate's solid interior
    for label, pt in branch_tips:
        best_d2 = math.inf
        for ctr, (rx, ry), h_top, h_bot, *_ in plates:
            dx = (pt.x - ctr.x) / (rx * 0.78)
            dy = (pt.y - ctr.y) / (ry * 0.78)
            r2 = dx * dx + dy * dy
            z_span = (h_bot * 0.56) if pt.z < ctr.z else (h_top * 0.78)
            dz = (pt.z - ctr.z) / max(z_span, 0.15)
            best_d2 = min(best_d2, r2 + dz * dz)
        assert best_d2 <= 1.0, f"pp_jungle_1 branch tip {label} at {pt} too close to canopy plate edge (d2={best_d2:.3f})"

    z0 = min(c.z - hb for c, _, _, hb, *_ in plates)
    z1 = max(c.z + ht for c, _, ht, *_ in plates)
    for pi, (ctr, rads_xy, h_top, h_bot, tb, tilt, n_rad, lobe_s) in enumerate(plates):
        tdir = Vector((ctr.x, ctr.y, 0.0))
        _add_kapok_umbrella_plate(
            bm, uv, col, ctr, rads_xy, h_top=h_top, h_bot=h_bot,
            z_range=(z0, z1), tone_bias=tb, seed=501.0 + pi * 37.0,
            tilt_dir=tdir if tdir.length > 0.5 else None,
            tilt_rad=tilt, n_rad=n_rad, lobe_strength=lobe_s,
            sharp_edges_out=sharp_edges,
        )

    return _finalize_obj("pp_jungle_1", bm, bark_mat, leaf_mat, sharp_edges=sharp_edges), root_depth


def _add_ringed_palm_trunk(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    stations: list[tuple[Vector, float, tuple[float, float, float], float]],
    sides: int,
    root_depth: float,
    root_lobes: int = 5,
    lobe_phase: float = 0.4,
    flatten_bottom_z: float = -2.20,
    sharp_edges_out: list[bmesh.types.BMEdge] | None = None,
) -> None:
    """Smooth-shaded curved coconut palm trunk with readable sculpted horizontal leaf-scar rings."""
    n_st = len(stations)
    pts = [s[0] for s in stations]
    t0 = (pts[1] - pts[0]).normalized()
    u_ax, v_ax = _frame(t0, ref_hint=Vector((0.0, 1.0, 0.0)))
    prev_t = t0

    rings: list[list[bmesh.types.BMVert]] = []
    ring_cols: list[tuple[float, float, float, float]] = []
    for idx, (pt, rad, base_rgb, ring_tilt) in enumerate(stations):
        if idx == 0:
            tang = (pts[1] - pt).normalized()
        elif idx == n_st - 1:
            tang = (pt - pts[idx - 1]).normalized()
        else:
            tang = (pts[idx + 1] - pts[idx - 1]).normalized()
        if idx > 0:
            rot_q = prev_t.rotation_difference(tang)
            u_ax = (rot_q @ u_ax).normalized()
            v_ax = tang.cross(u_ax).normalized()
            prev_t = tang

        # Gentle root-collar organic fluting on the buried bulb & ground collar
        flute_amp = 0.0
        if pt.z < 1.1:
            if pt.z >= 0.0:
                collar = 1.0 - smoothstep(0.0, 1.1, pt.z)
                flute_amp = 0.14 * collar
            else:
                deep = smoothstep(0.0, -root_depth, pt.z)
                flute_amp = lerp(0.14, 0.10, deep)

        ring = []
        for si in range(sides):
            ang = (si / sides) * math.tau
            r = rad
            if flute_amp > 1e-4:
                lobe = 0.5 + 0.5 * math.cos(ang * root_lobes + lobe_phase)
                r *= 1.0 + flute_amp * (lobe * 1.35 - 0.30)
            # Subtle organic ring wave so leaf scars feel hand-grown rather than machined washers
            axial_wave = tang * (ring_tilt * math.cos(ang + idx * 0.85))
            p = pt + u_ax * (math.cos(ang) * r) + v_ax * (math.sin(ang) * r) + axial_wave
            if idx == 0:
                p.z = flatten_bottom_z
            ring.append(bm.verts.new(p))
        rings.append(ring)

        # Ground-collar & buried-root AO darkening while preserving scar groove/lip contrast above Z=0
        rr, gg, bb = base_rgb
        if pt.z < 0.35:
            d = smoothstep(0.35, -root_depth, pt.z)
            rr = lerp(rr, 0.59, d * 0.65)
            gg = lerp(gg, 0.60, d * 0.65)
            bb = lerp(bb, 0.56, d * 0.65)
        ring_cols.append(safe_vcol(rr, gg, bb, min_luma=0.57, max_luma=0.88))

    dist = 0.0
    for idx in range(n_st - 1):
        seg_len = (pts[idx + 1] - pts[idx]).length
        v0 = dist * 0.44
        dist += seg_len
        v1 = dist * 0.44
        c0, c1 = ring_cols[idx], ring_cols[idx + 1]
        mid = (pts[idx] + pts[idx + 1]) * 0.5
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb, vc, vd = rings[idx][si], rings[idx][sj], rings[idx + 1][sj], rings[idx + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid,
                0,
                uv_layer,
                col_layer,
                ((si / sides, v0), ((si + 1) / sides, v0), ((si + 1) / sides, v1), (si / sides, v1)),
                (c0, c0, c1, c1),
                smooth=True,
            )

    # Closed flat buried bottom cap at Z = -root_depth with selective sharp rim crease
    cb = bm.verts.new(Vector((pts[0].x, pts[0].y, flatten_bottom_z)))
    c_bot = ring_cols[0]
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm, (rings[0][sj], rings[0][si], cb), Vector((0.0, 0.0, -1.0)), 0, uv_layer, col_layer,
            ((si / sides, 0.0), ((si + 1) / sides, 0.0), (0.5, 0.0)), (c_bot, c_bot, c_bot), smooth=False,
        )
        if sharp_edges_out is not None:
            e = bm.edges.get((rings[0][si], rings[0][sj]))
            if e is not None:
                sharp_edges_out.append(e)

    # Closed top cap tucked cleanly inside crownshaft
    edir = (pts[-1] - pts[-2]).normalized()
    ct = bm.verts.new(pts[-1] + edir * 0.08)
    c_top = ring_cols[-1]
    vt = dist * 0.44
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm, (rings[-1][si], rings[-1][sj], ct), edir, 0, uv_layer, col_layer,
            ((si / sides, vt), ((si + 1) / sides, vt), (0.5, vt + 0.10)), (c_top, c_top, c_top), smooth=True,
        )


def _add_smooth_coconut(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    rx: float,
    rz: float,
    tilt_vec: Vector,
) -> None:
    """Smooth-shaded ovoid coconut (8-sided x 3 interior rings = 48 tris, zero flat-shaded disco ball)."""
    n_rad = 8
    phis = (-0.68, 0.0, 0.68)
    axis_z = tilt_vec.normalized()
    u_ax, v_ax = _frame(axis_z)
    sun_dir = Vector((0.38, -0.34, 0.86)).normalized()

    def _pt(lx: float, ly: float, lz: float) -> Vector:
        # Subtle coconut oval taper (slightly narrower at lower tip)
        taper = 1.0 - 0.10 * max(0.0, -lz)
        return center + u_ax * (lx * rx * taper) + v_ax * (ly * rx * taper) + axis_z * (lz * rz)

    def _col(pos: Vector) -> tuple[float, float, float, float]:
        n = (pos - center).normalized()
        lit = clamp01(0.55 * (n.dot(sun_dir) * 0.5 + 0.5) + 0.45 * (n.z * 0.5 + 0.5))
        return safe_vcol(lerp(0.62, 0.86, lit), lerp(0.57, 0.78, lit), lerp(0.49, 0.58, lit), 0.56, 0.84)

    v_bot = bm.verts.new(_pt(0.0, 0.0, -1.0))
    c_bot = _col(v_bot.co)
    rings = []
    cols = []
    for phi in phis:
        cp, sp = math.cos(phi), math.sin(phi)
        r_v, r_c = [], []
        for si in range(n_rad):
            ang = (si / n_rad) * math.tau
            v = bm.verts.new(_pt(math.cos(ang) * cp, math.sin(ang) * cp, sp))
            r_v.append(v)
            r_c.append(_col(v.co))
        rings.append(r_v)
        cols.append(r_c)
    v_top = bm.verts.new(_pt(0.0, 0.0, 1.0))
    c_top = _col(v_top.co)

    for si in range(n_rad):
        sj = (si + 1) % n_rad
        fc = (v_bot.co + rings[0][sj].co + rings[0][si].co) / 3.0
        _add_face_outward(
            bm, (v_bot, rings[0][sj], rings[0][si]), fc - center, 0, uv_layer, col_layer,
            ((0.5, 0.15), ((sj + 0.5) / n_rad, 0.30), ((si + 0.5) / n_rad, 0.30)),
            (c_bot, cols[0][sj], cols[0][si]), smooth=True,
        )
    for ri in range(len(rings) - 1):
        for si in range(n_rad):
            sj = (si + 1) % n_rad
            va, vb, vc, vd = rings[ri][si], rings[ri][sj], rings[ri + 1][sj], rings[ri + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm, (va, vb, vc, vd), fc - center, 0, uv_layer, col_layer,
                ((si / n_rad, 0.3 + ri * 0.2), (sj / n_rad, 0.3 + ri * 0.2), (sj / n_rad, 0.5 + ri * 0.2), (si / n_rad, 0.5 + ri * 0.2)),
                (cols[ri][si], cols[ri][sj], cols[ri + 1][sj], cols[ri + 1][si]), smooth=True,
            )
    for si in range(n_rad):
        sj = (si + 1) % n_rad
        fc = (rings[-1][si].co + rings[-1][sj].co + v_top.co) / 3.0
        _add_face_outward(
            bm, (rings[-1][si], rings[-1][sj], v_top), fc - center, 0, uv_layer, col_layer,
            ((si / n_rad, 0.70), (sj / n_rad, 0.70), (0.5, 0.88)),
            (cols[-1][si], cols[-1][sj], c_top), smooth=True,
        )


def build_jungle_2_palm(bark_mat, leaf_mat) -> tuple[bpy.types.Object, float]:
    """pp_jungle_2: Sweeping Curved Coconut Palm (~11.0 m, buried root bulb -2.20 m, smooth-shaded)."""
    root_depth = 2.20
    trunk_top_z = 8.45
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")
    sharp_edges: list[bmesh.types.BMEdge] = []

    def _palm_spine(z_val: float) -> tuple[Vector, float]:
        if z_val <= 0.0:
            u_g = smoothstep(-root_depth, 0.0, z_val)
            # Swollen fibrous coconut-palm root bulb staying broad below Z=0 for 35-deg slope grounding
            rad = lerp(0.50, 0.57, math.sin(u_g * math.pi * 0.78))
            return Vector((0.0, 0.0, z_val)), rad
        h = clamp01(z_val / trunk_top_z)
        # Iconic sweeping tropical S-curve leaning gracefully outward then curving proudly upright
        x = 1.90 * math.sin(h * math.pi * 0.68) + 0.18 * (h ** 2)
        y = 0.28 * math.sin(h * math.pi * 1.08)
        # Rapid taper off swollen root bole into slender graceful upper stem
        bole_swell = 0.12 * ((1.0 - smoothstep(0.0, 0.18, h)) ** 1.4)
        rad = lerp(0.41, 0.205, h ** 0.74) + bole_swell
        return Vector((x, y, z_val)), rad

    # 1) Smooth-shaded curved trunk with 13 readable sculptural horizontal leaf-scar rings + buried root bulb (-2.20 m)
    stations: list[tuple[Vector, float, tuple[float, float, float], float]] = []
    for z_b in (-root_depth, -1.48, -0.74, -0.14, 0.26):
        pt, rad = _palm_spine(z_b)
        stations.append((pt, rad, (0.74, 0.73, 0.67), 0.0))

    n_scars = 14
    z_ring_start = 0.50
    dz = (trunk_top_z - z_ring_start) / n_scars
    for k in range(n_scars):
        za = z_ring_start + k * dz
        frac = k / max(n_scars - 1, 1)
        # Subtle warm sunlight climb along upper trunk
        warm = lerp(0.96, 1.06, frac)
        # 3 stations per internode: recessed dark scar groove -> smooth internode -> proud warm scar collar lip
        for rel_z, r_mul, rgb, tilt in (
            (0.05, 0.935, (0.59 * warm, 0.60 * warm, 0.55 * warm), 0.015),
            (0.58, 0.992, (0.76 * warm, 0.75 * warm, 0.69 * warm), 0.010),
            (0.88, 1.075, (0.87 * warm, 0.85 * warm, 0.77 * warm), 0.016),
        ):
            pt, rad = _palm_spine(za + rel_z * dz)
            stations.append((pt, rad * r_mul, rgb, tilt))

    pt_top, rad_top = _palm_spine(trunk_top_z)
    stations.append((pt_top, rad_top * 0.96, (0.74, 0.74, 0.67), 0.0))

    _add_ringed_palm_trunk(
        bm, uv, col, stations, sides=10, root_depth=root_depth,
        root_lobes=5, lobe_phase=0.42, flatten_bottom_z=-root_depth,
        sharp_edges_out=sharp_edges,
    )

    # 2) Smooth sculpted tropical crownshaft / fibrous leaf-base heart
    crown_base = pt_top
    cs_pts = [
        crown_base - Vector((0.02, 0.00, 0.14)),
        crown_base + Vector((0.03, 0.01, 0.24)),
        crown_base + Vector((0.06, 0.02, 0.62)),
        crown_base + Vector((0.08, 0.03, 0.92)),
        crown_base + Vector((0.09, 0.03, 1.14)),
    ]
    _add_tube(
        bm, uv, col, cs_pts, [0.21, 0.27, 0.28, 0.22, 0.14], sides=10, mat_idx=1, seed=222.0,
        c_start=(0.60, 0.73, 0.62), c_end=(0.74, 0.84, 0.72), cap_bottom=True, cap_top=True,
        smooth=True, max_luma=0.88,
    )

    # 3) Cluster of 6 smooth ovoid coconuts tucked warmly beneath the lower frond petioles
    coco_hub = cs_pts[1] + Vector((0.02, 0.0, 0.02))
    for ci in range(6):
        ang = (ci / 6.0) * math.tau + 0.32
        out = Vector((math.cos(ang), math.sin(ang), 0.0))
        pos = coco_hub + out * 0.29 + Vector((0.0, 0.0, -0.05 + (ci % 2) * 0.09))
        tilt = (Vector((0.0, 0.0, 1.0)) - out * 0.28).normalized()
        _add_smooth_coconut(bm, uv, col, pos, rx=0.145, rz=0.185, tilt_vec=tilt)

    # 4) 15 fuller, sleek gracefully arched smooth-shaded V-folded fronds in 3 phyllotactic tiers
    #    Calibrated toward sunlit #6BA346 emerald crowns and cool #24543D jade undersides (zero chartreuse).
    crown_hub = cs_pts[2] + Vector((0.0, 0.0, 0.14))

    # Tier A — Upper sunlit crown fountain (4 proud gracefully sweeping upper fronds)
    for fi in range(4):
        yaw = (fi / 4.0) * math.tau + 0.34 + (hash1(250.0 + fi * 3.7, 1.1) - 0.5) * 0.18
        is_spire = (fi == 1)
        _add_palm_frond(
            bm, uv, col,
            origin=crown_hub + Vector((0.0, 0.0, 0.20 if is_spire else 0.12)),
            yaw=yaw,
            length=3.55 if is_spire else lerp(3.60, 3.95, hash1(260.0 + fi * 5.3, 1.7)),
            rise=2.18 if is_spire else lerp(1.92, 2.20, hash1(270.0 + fi * 7.1, 2.3)),
            droop=1.55 if is_spire else lerp(1.62, 1.92, hash1(280.0 + fi * 3.9, 3.1)),
            half_width=0.56 if is_spire else lerp(0.58, 0.65, hash1(290.0 + fi * 6.7, 4.1)),
            tone=1.02, seed=300.0 + fi * 19.0,
            roll_rad=(hash1(295.0 + fi * 4.1, 2.9) - 0.5) * 0.22,
            sharp_edges_out=sharp_edges,
        )

    # Tier B — Mid hero sweeping tier (6 fuller, gracefully arching signature coconut plumes)
    for fi in range(6):
        yaw = (fi / 6.0) * math.tau + 0.68 + (hash1(340.0 + fi * 5.1, 3.3) - 0.5) * 0.16
        _add_palm_frond(
            bm, uv, col,
            origin=crown_hub + Vector((0.0, 0.0, 0.02)),
            yaw=yaw,
            length=lerp(4.00, 4.48, hash1(360.0 + fi * 4.7, 5.1)),
            rise=lerp(1.42, 1.76, hash1(370.0 + fi * 6.3, 6.2)),
            droop=lerp(2.25, 2.70, hash1(380.0 + fi * 8.1, 7.3)),
            half_width=lerp(0.64, 0.72, hash1(390.0 + fi * 5.9, 8.4)),
            tone=0.98, seed=400.0 + fi * 23.0,
            roll_rad=(hash1(395.0 + fi * 6.1, 4.7) - 0.5) * 0.24,
            sharp_edges_out=sharp_edges,
        )

    # Tier C — Lower drooping outer skirt (5 deeply curved emerald-jade outer plumes)
    for fi in range(5):
        yaw = (fi / 5.0) * math.tau + 0.12 + (hash1(440.0 + fi * 6.7, 7.1) - 0.5) * 0.18
        _add_palm_frond(
            bm, uv, col,
            origin=crown_hub - Vector((0.0, 0.0, 0.12)),
            yaw=yaw,
            length=lerp(3.75, 4.22, hash1(460.0 + fi * 5.3, 8.1)),
            rise=lerp(0.75, 1.05, hash1(470.0 + fi * 7.7, 9.2)),
            droop=lerp(2.75, 3.15, hash1(480.0 + fi * 4.9, 10.3)),
            half_width=lerp(0.60, 0.69, hash1(490.0 + fi * 6.1, 11.4)),
            tone=0.92, seed=500.0 + fi * 29.0,
            roll_rad=(hash1(495.0 + fi * 7.3, 5.9) - 0.5) * 0.22,
            sharp_edges_out=sharp_edges,
        )

    return _finalize_obj("pp_jungle_2", bm, bark_mat, leaf_mat, sharp_edges=sharp_edges), root_depth


def build_jungle_3_banyan(bark_mat, leaf_mat) -> tuple[bpy.types.Object, float]:
    """pp_jungle_3: Gnarled Strangler Fig / Banyan (~10.4 m, buried roots -2.80 m, smooth-shaded)."""
    root_depth = 2.80
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")
    sharp_edges: list[bmesh.types.BMEdge] = []

    # 1) Twisted gnarled central strangler core trunk plunging solidly to Z = -2.80 m
    #    Slight inward taper below Z = 0 for rock-solid 35-deg slope grounding from all azimuths.
    t_pts = [
        Vector((0.00, 0.00, -root_depth)),
        Vector((0.00, 0.00, -1.65)),
        Vector((0.00, 0.00, -0.50)),
        Vector((0.00, 0.00, 0.00)),
        Vector((0.12, -0.08, 1.15)),
        Vector((-0.08, 0.11, 2.35)),
        Vector((0.07, 0.06, 3.65)),
        Vector((0.02, 0.02, 4.95)),
    ]
    t_rads = [0.70, 0.78, 0.84, 0.80, 0.63, 0.54, 0.49, 0.37]
    _add_tube(
        bm, uv, col, t_pts, t_rads, sides=10, mat_idx=0, seed=303.0,
        c_start=(0.76, 0.76, 0.70), c_end=(0.75, 0.77, 0.70),
        root_depth=root_depth, root_lobes=6, lobe_phase=0.45,
        flatten_bottom_z=-root_depth, uv_v_scale=0.38,
        smooth=True, sharp_edges_out=sharp_edges, max_luma=0.90,
    )

    # 2) 3 Fused strangler-fig lattice root-braids twining organically up the bole into primary forks -> -2.80 m
    braid_specs = [
        # (ang_base, ang_twist, r_ground, z_top, r_col)
        (0.45, 0.96, 1.08, 4.10, 0.22),
        (2.55, -0.88, 1.14, 3.90, 0.23),
        (4.58, 0.92, 1.04, 4.25, 0.21),
    ]
    for bri, (a0, twist, rg, z_hi, r_col) in enumerate(braid_specs):
        b_ctrl = []
        z_stations = (-root_depth, -1.35, 0.00, z_hi * 0.34, z_hi * 0.68, z_hi)
        for zv in z_stations:
            if zv <= 0.0:
                d_frac = clamp01(-zv / root_depth)
                rr = rg * lerp(1.00, 0.78, d_frac)
                ang = a0 - 0.08 * d_frac
            else:
                u = clamp01(zv / z_hi)
                rr = lerp(rg, 0.30, smoothstep(0.0, 1.0, u)) + 0.14 * math.sin(u * math.pi)
                ang = a0 + twist * (u ** 0.92)
            b_ctrl.append(Vector((math.cos(ang) * rr, math.sin(ang) * rr, zv)))
        b_pts = _eval_catmull_rom(b_ctrl, 7)
        b_pts[0].z = -root_depth
        b_rads = [
            r_col * lerp(0.86, 1.14, smoothstep(0.0, 0.34, k / 6.0)) * lerp(1.0, 0.68, smoothstep(0.36, 1.0, k / 6.0))
            for k in range(7)
        ]
        _add_tube(
            bm, uv, col, b_pts, b_rads, sides=6, mat_idx=0, seed=315.0 + bri * 13.0,
            c_start=(0.74, 0.75, 0.68), c_end=(0.72, 0.75, 0.67),
            root_depth=root_depth, flatten_bottom_z=-root_depth,
            uv_v_scale=0.42, smooth=True, sharp_edges_out=sharp_edges, max_luma=0.90,
        )

    # 3) 5 Asymmetric gnarled Catmull-Rom primary boughs + 7 visible gnarled secondary limbs
    #    Cathedral underside zone (Z ~ 3.4..6.4 m) stays open so primary & secondary woody
    #    architecture reads boldly beneath the vaulted multi-scale canopy masses.
    boughs = [
        # (ang, reach, tip_z, r0, z_st, sway_sign, elbow_dip)
        (0.22, 4.10, 7.15, 0.30, 3.75, 1.0, -0.22),   # 0: sweeping east-front arm
        (1.42, 3.40, 8.05, 0.28, 4.35, -1.0, 0.08),   # 1: proud ascending back-crown bough
        (2.60, 4.55, 6.60, 0.32, 3.45, 1.0, -0.28),   # 2: heroic widest cantilevered west banyan arm
        (3.84, 3.75, 6.85, 0.28, 3.65, -1.0, -0.18),  # 3: gnarled front-left spreading arm
        (5.16, 3.70, 7.35, 0.28, 4.05, 1.0, -0.14),   # 4: sweeping front-right rising arm
    ]
    bough_pts_list: list[list[Vector]] = []
    branch_tips: list[tuple[str, Vector]] = []
    for bi, (ang, reach, tip_z, r0, z_st, sw_sign, dip) in enumerate(boughs):
        d = Vector((math.cos(ang), math.sin(ang), 0.0))
        s = Vector((-math.sin(ang), math.cos(ang), 0.0))
        p0 = Vector((0.02, 0.01, z_st))
        dz = tip_z - z_st
        p1 = p0 + d * (reach * 0.30) + s * (0.34 * sw_sign) + Vector((0.0, 0.0, dz * 0.25 + dip * 0.5))
        p2 = p0 + d * (reach * 0.58) - s * (0.20 * sw_sign) + Vector((0.0, 0.0, dz * 0.48 + dip))
        p3 = p0 + d * (reach * 0.84) + s * (0.18 * sw_sign) + Vector((0.0, 0.0, dz * 0.78))
        p4 = p0 + d * reach + Vector((0.0, 0.0, dz))
        sm_pts = _eval_catmull_rom([p0, p1, p2, p3, p4], 6)
        sm_rads = [r0 * lerp(1.0, 0.28, (k / 5.0) ** 0.92) for k in range(6)]
        _add_tube(
            bm, uv, col, sm_pts, sm_rads,
            sides=6, mat_idx=0, seed=330.0 + bi * 17.0,
            c_start=(0.79, 0.79, 0.72), c_end=(0.72, 0.75, 0.67),
            uv_v_scale=0.40, smooth=True, max_luma=0.90,
        )
        bough_pts_list.append(sm_pts)
        branch_tips.append((f"bough_{bi}", sm_pts[-1]))

    def _sample_bough(bi: int, u: float) -> Vector:
        pts = bough_pts_list[bi]
        f = clamp01(u) * (len(pts) - 1)
        idx = min(int(f), len(pts) - 2)
        return pts[idx].lerp(pts[idx + 1], f - idx)

    # 7 Visible gnarled secondary limbs forking off primary boughs in open underside cathedral space
    # Tuple: (bough_idx, u_along, yaw_offset, reach, dz, elbow_sway, r_frac)
    sec_specs = [
        (0, 0.44, -0.66, 2.20, 1.90, -0.26, 0.56),  # 0a: sweeping front-east secondary arm -> east-south edge
        (0, 0.62, 0.60, 1.75, 2.05, 0.22, 0.48),    # 0b: rising upper-east fork -> high east-back shoulder
        (1, 0.50, 0.68, 1.95, 1.65, 0.24, 0.54),    # 1a: gnarled back-left secondary fork -> mid-back puff
        (2, 0.40, 0.62, 2.25, 1.75, 0.30, 0.58),    # 2a: broad sweeping west-front secondary limb -> low west cascade
        (2, 0.60, -0.54, 1.95, 1.90, -0.24, 0.50),  # 2b: high west-back fork -> cantilevered west wing
        (3, 0.46, -0.60, 1.95, 1.85, -0.22, 0.54),  # 3a: front-west gnarled fork -> front-left mass
        (4, 0.46, 0.62, 1.95, 1.90, 0.24, 0.54),    # 4a: front-right spreading fork -> front-right mass
    ]
    for si, (bi, u_b, d_yaw, s_reach, s_dz, s_sway, r_frac) in enumerate(sec_specs):
        ang_b = boughs[bi][0]
        r0_b = boughs[bi][3]
        sp0 = _sample_bough(bi, u_b)
        fa = ang_b + d_yaw
        fd = Vector((math.cos(fa), math.sin(fa), 0.0))
        fs = Vector((-math.sin(fa), math.cos(fa), 0.0))
        # Gnarled elbow curving outward & dipping slightly (clearly visible!), then sweeping up into foliage
        sp1 = sp0 + fd * (s_reach * 0.36) + fs * s_sway + Vector((0.0, 0.0, s_dz * 0.18))
        sp2 = sp0 + fd * (s_reach * 0.72) - fs * (s_sway * 0.40) + Vector((0.0, 0.0, s_dz * 0.58))
        sp3 = sp0 + fd * s_reach + Vector((0.0, 0.0, s_dz))
        rs = r0_b * r_frac
        _add_tube(
            bm, uv, col, [sp0, sp1, sp2, sp3],
            [rs, rs * 0.80, rs * 0.56, rs * 0.34],
            sides=5, mat_idx=0, seed=380.0 + si * 19.0,
            c_start=(0.77, 0.78, 0.70), c_end=(0.71, 0.74, 0.66),
            uv_v_scale=0.44, smooth=True, max_luma=0.90,
        )
        branch_tips.append((f"sec_{si}", sp3))

    # Central gnarled crown leader continuing seamlessly out of upper trunk into high asymmetric dome
    leader_pts = [
        Vector((0.02, 0.02, 4.75)),
        Vector((0.20, 0.14, 5.95)),
        Vector((0.44, 0.28, 7.15)),
        Vector((0.64, 0.36, 8.20)),
    ]
    _add_tube(
        bm, uv, col, leader_pts, [0.34, 0.24, 0.17, 0.11],
        sides=5, mat_idx=0, seed=399.0,
        c_start=(0.76, 0.77, 0.70), c_end=(0.72, 0.75, 0.67),
        uv_v_scale=0.42, smooth=True, max_luma=0.90,
    )
    branch_tips.append(("leader", leader_pts[-1]))

    # 4) 8 Sculpted smooth-shaded Catmull-Rom descending aerial prop roots fused solidly into primary boughs
    #    Graceful organic banyan S-curves (never straight vertical stilts) with continuous tangent through Z = 0
    #    (zero knee kink!) extending to Z = -2.80 m with slight inward taper below Z = 0 so outer downhill
    #    prop roots clear a 35-deg slope cleanly from all 360 deg.
    # Tuple: (bough_idx, u_along, g_rad, yaw_drift, sway, r_base, taper_bot, belly_out)
    prop_specs = [
        # 4 Stout outer banyan prop-root pillars supporting the wide spreading boughs
        (0, 0.56, 2.55, 0.07, 0.24, 0.24, 0.78, 0.20),   # East outer pillar
        (2, 0.60, 2.72, -0.06, -0.28, 0.26, 0.77, 0.22), # West-far heroic cantilevered pillar
        (3, 0.52, 2.40, 0.09, 0.22, 0.23, 0.79, 0.18),   # Front-left outer pillar
        (4, 0.52, 2.34, -0.08, -0.20, 0.23, 0.79, 0.18), # Front-right outer pillar
        # 4 Inner/mid braided strangler prop roots arching organically around the central bole
        (0, 0.34, 1.48, -0.18, -0.26, 0.21, 0.83, 0.14), # East-inner gothic arch root
        (1, 0.40, 1.76, 0.16, 0.24, 0.21, 0.81, 0.16),   # Back mid pillar
        (2, 0.36, 1.66, 0.20, 0.28, 0.23, 0.81, 0.16),   # West-inner sturdy prop
        (4, 0.30, 1.36, 0.22, -0.20, 0.20, 0.84, 0.12),  # Front-inner strangler braid
    ]
    for pi, (bi, u_b, g_rad, yaw_drift, sw, r_base, taper_bot, belly_out) in enumerate(prop_specs):
        p_top = _sample_bough(bi, u_b) + Vector((0.0, 0.0, 0.04))
        top_ang = math.atan2(p_top.y, p_top.x)
        g_ang = top_ang + yaw_drift
        d = Vector((math.cos(g_ang), math.sin(g_ang), 0.0))
        s = Vector((-math.sin(g_ang), math.cos(g_ang), 0.0))
        top_r = math.hypot(p_top.x, p_top.y)

        # Smooth inward taper below Z = 0: g_rad at Z=0 -> smooth curve -> r_bot at Z=-2.80m
        r_bot = g_rad * taper_bot
        r_sub = g_rad * lerp(1.0, taper_bot, 0.50)
        # Verify 35-deg downhill worst-case clearance: bottom tip stays >= 0.75 m below slope surface
        slope_z_worst = -r_bot * math.tan(math.radians(35.0))
        assert -root_depth <= slope_z_worst - 0.75, (
            f"pp_jungle_3 prop {pi} r_bot={r_bot:.2f}m leaves insufficient 35-deg clearance "
            f"(tip=-{root_depth:.2f}m vs slope={slope_z_worst:.2f}m)"
        )

        # Smooth continuous organic curve: bows gently outward at mid-height, then glides seamlessly
        # inward through Z = 0 down to -2.80 m so there is ZERO bend elbow at ground level!
        p_bot = d * r_bot + s * (sw * 0.12) + Vector((0.0, 0.0, -root_depth))
        p_sub = d * r_sub + s * (sw * 0.45) + Vector((0.0, 0.0, -root_depth * 0.48))
        p_ground = d * g_rad + s * (sw * 0.85) + Vector((0.0, 0.0, 0.05))
        p_mid_low = d * (lerp(g_rad, top_r, 0.28) + belly_out) + s * (sw * 1.15) + Vector((0.0, 0.0, p_top.z * 0.36))
        p_mid_hi = d * (lerp(g_rad, top_r, 0.68) + belly_out * 0.45) + s * (sw * 0.48) + Vector((0.0, 0.0, p_top.z * 0.72))

        pts = _eval_catmull_rom([p_bot, p_sub, p_ground, p_mid_low, p_mid_hi, p_top], 7)
        pts[0].z = -root_depth
        # Natural ancient banyan pillar profile: flared root collar at Z=0, graceful taper mid-air, flared bough gusset
        rads = [
            r_base * 0.82,
            r_base * 1.02,
            r_base * 1.24,
            r_base * 0.90,
            r_base * 0.76,
            r_base * 0.82,
            r_base * 1.00,
        ]
        _add_tube(
            bm, uv, col, pts, rads, sides=6, mat_idx=0, seed=440.0 + pi * 21.0,
            c_start=(0.76, 0.75, 0.69), c_end=(0.72, 0.75, 0.67),
            root_depth=root_depth, flatten_bottom_z=-root_depth,
            uv_v_scale=0.42, smooth=True, sharp_edges_out=sharp_edges, max_luma=0.90,
        )

    # 5) Sculpted, multi-tiered, flat-topped banyan umbrella plates (10 interlocking architectural plates):
    #    Broader, lower-slung spreading perimeter plates hugging the gnarled aerial-root boughs,
    #    with crisp beveled rim creases (~36-41 deg), flat sunlit olive-lime decks (#6BA346),
    #    deep cool rainforest jade undersides (#234B38), and visible gnarled branch gaps between tiers.
    #    Tuple: (center, (rx, ry), h_top, h_bot, tone_bias, tilt_rad, n_rad, lobe_strength)
    plates = [
        # Tier 1 — Broad, low-sweeping spreading banyan perimeter wings over boughs 0..4 & secondary limbs
        (Vector((-3.60, 0.55, 6.28)), (2.65, 2.20), 1.00, 0.58, -0.07, 0.08, 10, 0.96),   # W1: lowest west-front cascade
        (Vector((-3.30, 2.35, 6.86)), (2.95, 2.50), 1.12, 0.62, -0.04, 0.07, 12, 1.00),   # W2: wide cantilevered west wing
        (Vector((-2.75, -2.05, 6.96)), (2.95, 2.48), 1.12, 0.62, -0.05, 0.07, 12, 0.98),  # SW: front-left spreading arm
        (Vector((3.48, 0.65, 7.12)), (3.00, 2.70), 1.16, 0.66, -0.02, 0.06, 12, 0.98),    # E:  broad east sweeping terrace
        (Vector((2.00, -2.80, 7.42)), (2.90, 2.45), 1.10, 0.62, -0.01, 0.06, 12, 0.96),   # SE: front-right rising terrace
        (Vector((-1.32, 3.02, 7.52)), (2.55, 2.20), 1.00, 0.58, -0.01, 0.06, 10, 0.95),   # NW: mid-back-left interlocking wing
        (Vector((0.78, 3.05, 7.96)), (2.90, 2.48), 1.10, 0.64, 0.02, 0.05, 12, 0.96),     # N:  proud ascending back terrace

        # Tier 2 — Broad spreading central banyan hero parasol arching over the gnarled cathedral forks
        (Vector((-0.60, -0.18, 8.18)), (4.20, 3.68), 1.48, 0.74, 0.03, 0.03, 14, 1.02),   # M1: hero spreading main deck

        # Tier 3 — Stepped asymmetric upper banyan terrace + offset sunlit summit cap (~11.0 m peak)
        (Vector((0.82, 0.52, 9.22)), (3.30, 2.85), 1.24, 0.58, 0.07, 0.03, 12, 0.98),     # S1: emergent upper-east terrace
        (Vector((-0.18, 0.80, 10.16)), (2.05, 1.78), 0.88, 0.44, 0.12, 0.03, 10, 0.92),   # S2: sunlit summit cap
    ]

    # Verify every primary bough tip, secondary limb tip, and leader tip sits strictly inside a plate's interior
    for label, pt in branch_tips:
        best_d2 = math.inf
        for ctr, (rx, ry), h_top, h_bot, *_ in plates:
            dx = (pt.x - ctr.x) / (rx * 0.78)
            dy = (pt.y - ctr.y) / (ry * 0.78)
            r2 = dx * dx + dy * dy
            z_span = (h_bot * 0.56) if pt.z < ctr.z else (h_top * 0.78)
            dz = (pt.z - ctr.z) / max(z_span, 0.15)
            best_d2 = min(best_d2, r2 + dz * dz)
        assert best_d2 <= 1.0, f"pp_jungle_3 branch tip {label} at {pt} too close to canopy plate edge (d2={best_d2:.3f})"

    z0 = min(c.z - hb for c, _, _, hb, *_ in plates)
    z1 = max(c.z + ht for c, _, ht, *_ in plates)
    for pi, (ctr, rads_xy, h_top, h_bot, tb, tilt, n_rad, lobe_s) in enumerate(plates):
        tdir = Vector((ctr.x, ctr.y, 0.0))
        _add_kapok_umbrella_plate(
            bm, uv, col, ctr, rads_xy, h_top=h_top, h_bot=h_bot,
            z_range=(z0, z1), tone_bias=tb, seed=601.0 + pi * 41.0,
            tilt_dir=tdir if tdir.length > 0.5 else None,
            tilt_rad=tilt, n_rad=n_rad, lobe_strength=lobe_s,
            sharp_edges_out=sharp_edges,
        )

    return _finalize_obj("pp_jungle_3", bm, bark_mat, leaf_mat, sharp_edges=sharp_edges), root_depth


def build_jungle_4_banana(bark_mat, leaf_mat) -> tuple[bpy.types.Object, float]:
    """pp_jungle_4: Understory Giant Banana-Palmetto Cluster (~6.0 m, buried root -1.80 m, smooth-shaded)."""
    root_depth = 1.80
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")
    sharp_edges: list[bmesh.types.BMEdge] = []

    # 1) Expressively splayed 4-stem rhizome cluster (tall hero, splayed mid companion,
    #    back-left mid-low stem, and clearly offset low basal sucker stem) buried to -1.80 m.
    #    Smooth herbaceous pseudostem taper (no bowling-pin pinch) with quadrant separation
    #    so the cluster reads lush and full from every yaw.
    stems = [
        # Stem 0: Hero tall pseudostem (leans gently -X/-Y)
        (
            [
                Vector((-0.22, -0.10, -root_depth)),
                Vector((-0.22, -0.10, -0.92)),
                Vector((-0.22, -0.10, 0.00)),
                Vector((-0.32, -0.14, 0.92)),
                Vector((-0.44, -0.19, 1.88)),
                Vector((-0.54, -0.23, 2.82)),
                Vector((-0.60, -0.26, 3.68)),
            ],
            [0.39, 0.42, 0.41, 0.35, 0.30, 0.25, 0.21],
            10,
            [1.0, 1.0, 1.03, 0.97, 1.03, 0.97, 1.03],
        ),
        # Stem 1: Secondary mid stem splayed clearly opposite (+X/+Y)
        (
            [
                Vector((0.38, 0.30, -root_depth)),
                Vector((0.38, 0.30, -0.92)),
                Vector((0.38, 0.30, 0.00)),
                Vector((0.56, 0.44, 0.88)),
                Vector((0.78, 0.60, 1.76)),
                Vector((0.98, 0.74, 2.60)),
            ],
            [0.33, 0.36, 0.35, 0.29, 0.24, 0.19],
            9,
            [1.0, 1.0, 1.03, 0.97, 1.03, 0.98],
        ),
        # Stem 2: Mid-low companion stem filling the back-left (-X/+Y) quadrant
        (
            [
                Vector((-0.38, 0.46, -root_depth)),
                Vector((-0.38, 0.46, -0.92)),
                Vector((-0.38, 0.46, 0.00)),
                Vector((-0.60, 0.70, 0.86)),
                Vector((-0.86, 0.94, 1.70)),
            ],
            [0.28, 0.30, 0.29, 0.24, 0.18],
            8,
            [1.0, 1.0, 1.03, 0.97, 1.03],
        ),
        # Stem 3: Offset low basal sucker stem emerging clearly apart in (+X/-Y)
        # Base sits at r=0.87m (outer edge ~1.14m -> >1.0m buried margin even straight downhill on 35 deg!)
        (
            [
                Vector((0.64, -0.58, -root_depth)),
                Vector((0.64, -0.58, -0.92)),
                Vector((0.64, -0.58, 0.00)),
                Vector((0.88, -0.80, 0.56)),
                Vector((1.12, -1.02, 1.06)),
            ],
            [0.25, 0.27, 0.26, 0.21, 0.17],
            8,
            [1.0, 1.0, 1.03, 0.97, 1.03],
        ),
    ]
    for si, (pts, rads, sides, steps) in enumerate(stems):
        _add_tube(
            bm, uv, col, pts, rads, sides=sides, mat_idx=0, seed=701.0 + si * 29.0,
            c_start=(0.68, 0.68, 0.64), c_end=(0.62, 0.74, 0.66),
            root_depth=root_depth, root_lobes=0,
            lobe_phase=0.45 * si, flatten_bottom_z=-root_depth, uv_v_scale=0.80,
            ring_steps=steps, smooth=True, sharp_edges_out=sharp_edges, max_luma=0.84,
        )

    # 2) Clasping green leaf-sheath crown collars wrapping each stem top so petioles emerge organically
    collar_sides = (8, 8, 6, 6)
    for si, ((pts, rads, _, _), csides) in enumerate(zip(stems, collar_sides)):
        p_top = pts[-1]
        p_dir = (pts[-1] - pts[-2]).normalized()
        r_top = rads[-1]
        c_pts = [
            p_top - p_dir * 0.42,
            p_top - p_dir * 0.08,
            p_top + p_dir * 0.24,
        ]
        _add_tube(
            bm, uv, col, c_pts, [r_top * 1.12, r_top * 1.24, r_top * 0.86], sides=csides,
            mat_idx=1, seed=720.0 + si * 17.0,
            c_start=(0.54, 0.70, 0.72), c_end=(0.64, 0.80, 0.78),
            cap_bottom=True, cap_top=True, uv_v_scale=0.42, uv_v_offset=0.14,
            smooth=True, max_luma=0.84,
        )

    # 3) Emerging furled emerald banana leaf spears ("cigar shoots") at the two tall crown hearts
    for ci, (top_pt, lean, h_sp, r0) in enumerate((
        (stems[0][0][-1], Vector((-0.10, -0.05, 0.0)), 1.28, 0.092),
        (stems[1][0][-1], Vector((0.12, 0.09, 0.0)), 1.00, 0.078),
    )):
        sp_pts = [
            top_pt - Vector((0.0, 0.0, 0.04)),
            top_pt + lean * 0.35 + Vector((0.0, 0.0, h_sp * 0.38)),
            top_pt + lean * 0.75 + Vector((0.0, 0.0, h_sp * 0.74)),
            top_pt + lean + Vector((0.0, 0.0, h_sp)),
        ]
        _add_tube(
            bm, uv, col, sp_pts, [r0, r0 * 0.88, r0 * 0.54, 0.022], sides=6, mat_idx=1,
            seed=740.0 + ci * 13.0, c_start=(0.56, 0.74, 0.76), c_end=(0.74, 0.88, 0.82),
            cap_bottom=True, cap_top=True, uv_v_scale=0.45, uv_v_offset=0.22,
            smooth=True, max_luma=0.86,
        )

    # 4) 20 lush smooth-shaded broad banana-palmetto blades with creased central midribs
    #    Distributed across all 4 offset stems for rich layered understory presence at every yaw.
    # Stem 0 (Hero tall): 3 proud upper arching blades + 4 broad mid-spreading blades
    top_main = stems[0][0][-1] + Vector((0.0, 0.0, 0.10))
    for fi in range(3):
        yaw = (fi / 3.0) * math.tau + 0.42 + (hash1(745.0 + fi * 3.1, 0.9) - 0.5) * 0.16
        _add_banana_frond(
            bm, uv, col, origin=top_main + Vector((0.0, 0.0, 0.04)), yaw=yaw,
            length=lerp(2.70, 3.05, hash1(750.0 + fi * 5.1, 1.3)),
            rise=lerp(2.05, 2.38, hash1(760.0 + fi * 6.7, 2.4)),
            droop=lerp(0.95, 1.24, hash1(770.0 + fi * 4.3, 3.5)),
            max_width=lerp(1.18, 1.36, hash1(780.0 + fi * 7.9, 4.1)),
            tone=1.01, seed=800.0 + fi * 17.0,
            roll_rad=(hash1(790.0 + fi * 4.7, 2.1) - 0.5) * 0.24,
            sharp_edges_out=sharp_edges,
        )
    for fi in range(4):
        yaw = (fi / 4.0) * math.tau + 0.92 + (hash1(805.0 + fi * 4.3, 1.7) - 0.5) * 0.16
        _add_banana_frond(
            bm, uv, col, origin=top_main - Vector((0.0, 0.0, 0.18)), yaw=yaw,
            length=lerp(2.90, 3.30, hash1(810.0 + fi * 3.7, 5.2)),
            rise=lerp(1.18, 1.48, hash1(820.0 + fi * 5.9, 6.3)),
            droop=lerp(1.42, 1.78, hash1(830.0 + fi * 7.3, 7.1)),
            max_width=lerp(1.24, 1.42, hash1(840.0 + fi * 6.1, 8.2)),
            tone=0.96, seed=850.0 + fi * 19.0,
            roll_rad=(hash1(845.0 + fi * 5.3, 3.3) - 0.5) * 0.26,
            sharp_edges_out=sharp_edges,
        )

    # Stem 1 (Secondary splayed +X/+Y): 2 upper-arching + 3 sweeping outer blades
    top_twin = stems[1][0][-1] + Vector((0.0, 0.0, 0.08))
    for fi in range(2):
        yaw = 0.25 + fi * 2.15 + (hash1(855.0 + fi * 3.7, 1.2) - 0.5) * 0.20
        _add_banana_frond(
            bm, uv, col, origin=top_twin + Vector((0.0, 0.0, 0.04)), yaw=yaw,
            length=lerp(2.45, 2.78, hash1(860.0 + fi * 4.9, 1.8)),
            rise=lerp(1.62, 1.92, hash1(870.0 + fi * 6.3, 2.7)),
            droop=lerp(1.00, 1.28, hash1(880.0 + fi * 8.1, 3.6)),
            max_width=lerp(1.08, 1.24, hash1(890.0 + fi * 5.3, 4.5)),
            tone=0.99, seed=900.0 + fi * 23.0,
            roll_rad=(hash1(895.0 + fi * 6.1, 4.1) - 0.5) * 0.22,
            sharp_edges_out=sharp_edges,
        )
    for fi in range(3):
        yaw = -0.35 + fi * 1.45 + (hash1(902.0 + fi * 5.1, 2.9) - 0.5) * 0.18
        _add_banana_frond(
            bm, uv, col, origin=top_twin - Vector((0.0, 0.0, 0.14)), yaw=yaw,
            length=lerp(2.58, 2.92, hash1(906.0 + fi * 4.3, 3.8)),
            rise=lerp(1.02, 1.32, hash1(908.0 + fi * 6.7, 4.9)),
            droop=lerp(1.26, 1.56, hash1(910.0 + fi * 7.5, 5.7)),
            max_width=lerp(1.12, 1.28, hash1(912.0 + fi * 5.9, 6.4)),
            tone=0.94, seed=920.0 + fi * 25.0,
            roll_rad=(hash1(916.0 + fi * 4.9, 5.2) - 0.5) * 0.26,
            sharp_edges_out=sharp_edges,
        )

    # Stem 2 (Mid-low companion -X/+Y): 4 broad lush blades filling the side/back silhouette
    top_mid = stems[2][0][-1] + Vector((0.0, 0.0, 0.06))
    for fi in range(4):
        yaw = 1.05 + fi * 1.18 + (hash1(930.0 + fi * 3.9, 5.1) - 0.5) * 0.16
        _add_banana_frond(
            bm, uv, col, origin=top_mid - Vector((0.0, 0.0, 0.06 + (fi % 2) * 0.08)), yaw=yaw,
            length=lerp(2.30, 2.66, hash1(935.0 + fi * 4.7, 6.1)),
            rise=lerp(1.10, 1.48, hash1(940.0 + fi * 5.7, 6.8)),
            droop=lerp(1.08, 1.38, hash1(945.0 + fi * 7.1, 7.3)),
            max_width=lerp(1.04, 1.20, hash1(950.0 + fi * 6.5, 8.4)),
            tone=0.93, seed=955.0 + fi * 29.0,
            roll_rad=(hash1(958.0 + fi * 5.3, 6.9) - 0.5) * 0.24,
            sharp_edges_out=sharp_edges,
        )

    # Stem 3 (Offset low basal sucker +X/-Y): 4 bold low sweeping understory blades (total = 20 fronds)
    top_sucker = stems[3][0][-1] + Vector((0.0, 0.0, 0.06))
    for fi in range(4):
        yaw = -2.25 + fi * 1.16 + (hash1(962.0 + fi * 4.1, 7.7) - 0.5) * 0.16
        _add_banana_frond(
            bm, uv, col, origin=top_sucker - Vector((0.0, 0.0, 0.04 + (fi % 2) * 0.06)), yaw=yaw,
            length=lerp(2.14, 2.52, hash1(966.0 + fi * 5.3, 8.1)),
            rise=lerp(0.96, 1.32, hash1(970.0 + fi * 6.1, 8.8)),
            droop=lerp(0.84, 1.12, hash1(974.0 + fi * 7.3, 9.2)),
            max_width=lerp(0.98, 1.14, hash1(978.0 + fi * 6.7, 9.7)),
            tone=0.91, seed=985.0 + fi * 31.0,
            roll_rad=(hash1(988.0 + fi * 5.9, 8.5) - 0.5) * 0.24,
            sharp_edges_out=sharp_edges,
        )

    return _finalize_obj("pp_jungle_4", bm, bark_mat, leaf_mat, sharp_edges=sharp_edges), root_depth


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
    assert 0.55 <= luma_min and luma_max <= 0.96, f"{path}: srgb_luma {stats['srgb_luma']} outside 0.55..0.96"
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


def render_previews(trees: list[bpy.types.Object], only_ids: set[str] | None = None) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for t in trees:
        t.hide_render = True
    g_mat = _flat_mat("_prev_ground_mat", (0.44, 0.48, 0.34, 1.0))
    ref_mat = _flat_mat("_prev_ref_mat", (0.95, 0.34, 0.08, 1.0))

    # 1) pp_jungle_lineup.png: wide orthographic contact sheet of all 4 jungle trees side-by-side
    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=240.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_prev_ground"
    g.data.materials.append(g_mat)

    xs = (-17.5, -2.5, 7.2, 16.5)
    for i, (t, x) in enumerate(zip(trees, xs)):
        _place_copy(t, f"_prev_line_{i}", (x, 0.0, 0.0), rot_z=0.22 * (i - 1.5))
    bpy.ops.mesh.primitive_cylinder_add(radius=0.20, depth=1.8, location=(-8.8, 0.0, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(ref_mat)
    _add_sun((50.0, 12.0, -34.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 54.0
    cam.data.clip_end = 300.0
    target = Vector((-1.5, 0.0, 9.6))
    cam.location = Vector((-1.5, -56.0, 15.0))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _render_frame(os.path.join(PREVIEW_DIR, "pp_jungle_lineup.png"), cam, 1600, 900)

    # 2) pp_jungle_detail.png: closer 3/4 hero framing of kapok buttresses/vines, palm fronds, banyan prop roots & banana fronds
    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=200.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_prev_ground"
    g.data.materials.append(g_mat)

    # Clean non-overlapping staggered hero framing showing all 4 signature details big & crisp
    _place_copy(trees[0], "_prev_det_0", (-11.2, 6.5, 0.0), rot_z=0.55)  # Emergent kapok buttresses + draped rope-vines
    _place_copy(trees[1], "_prev_det_1", (-2.0, 1.5, 0.0), rot_z=-0.55)  # Coconut palm scalloped fronds + coconuts
    _place_copy(trees[2], "_prev_det_2", (5.5, 2.8, 0.0), rot_z=0.35)    # Banyan braided aerial prop roots
    _place_copy(trees[3], "_prev_det_3", (10.2, -2.2, 0.0), rot_z=0.65)  # Foreground banana-palmetto broad fronds
    _add_sun((54.0, 10.0, -28.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 34.0
    cam.data.clip_end = 280.0
    target = Vector((-0.6, 1.2, 8.2))
    cam.location = Vector((-0.6, -35.0, 7.6))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _render_frame(os.path.join(PREVIEW_DIR, "pp_jungle_detail.png"), cam, 1500, 920)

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
    bpy.ops.mesh.primitive_plane_add(size=28.0, location=(-11.0, 0.0, -0.5))
    slope = bpy.context.active_object
    slope.name = "_prev_slope"
    slope.rotation_euler = (0.0, ang35, 0.0)
    slope.data.materials.append(g_mat)
    for i, (t, px) in enumerate(zip(trees, (-17.6, -12.4, -7.4, -3.2))):
        sz = -0.5 - (px - (-11.0)) * math.tan(ang35)
        _place_copy(t, f"_prev_slp_{i}", (px, 0.0, sz), rot_z=0.3 * i)

    # Right: translucent Z=0 datum sheet showing full buried roots/buttresses/prop-roots of all 4 trees
    bpy.ops.mesh.primitive_plane_add(size=24.0, location=(11.5, 0.0, 0.0))
    datum = bpy.context.active_object
    datum.name = "_prev_datum"
    datum.data.materials.append(glass_mat)
    for i, (t, px) in enumerate(zip(trees, (3.4, 9.2, 14.0, 18.8))):
        _place_copy(t, f"_prev_dat_{i}", (px, 0.0, 0.0), rot_z=0.3 * i)

    _add_sun((48.0, 8.0, -26.0))
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 44.0
    cam.data.clip_end = 300.0
    target = Vector((0.8, 0.0, 0.4))
    cam.location = Vector((0.8, -42.0, 3.6))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _render_frame(os.path.join(PREVIEW_DIR, "pp_jungle_roots.png"), cam, 1600, 780)

    # 4) pp_jungle_1_turntable.png & pp_jungle_1_closeup.png (kapok dedicated views)
    if only_ids is None or "pp_jungle_1" in only_ids:
        _clear_prev()
        bpy.ops.mesh.primitive_plane_add(size=220.0, location=(-15.0, 0.0, 0.0))
        g = bpy.context.active_object
        g.name = "_prev_ground"
        g.scale = (0.30, 0.60, 1.0)
        g.data.materials.append(g_mat)

        for idx, (x, rz) in enumerate(((-25.0, 0.25), (-8.0, 2.30), (9.0, 4.35))):
            _place_copy(trees[0], f"_prev_kturn_{idx}", (x, 0.0, 0.0), rot_z=rz)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.20, depth=1.8, location=(-17.2, 0.0, 0.9))
        ref = bpy.context.active_object
        ref.name = "_prev_ref"
        ref.data.materials.append(ref_mat)

        # 4th panel on right: dedicated 35-deg slope root-grounding verification for pp_jungle_1
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(26.5, 0.0, -0.35))
        slp = bpy.context.active_object
        slp.name = "_prev_kslope"
        slp.scale = (11.5, 8.0, 0.45)
        slp.rotation_euler = (0.0, ang35, 0.0)
        slp.data.materials.append(glass_mat)
        _place_copy(trees[0], "_prev_kturn_slope", (26.5, 0.0, 0.0), rot_z=0.45)

        _add_sun((48.0, 14.0, -32.0))
        bpy.ops.object.camera_add()
        cam = bpy.context.active_object
        cam.name = "_prev_cam"
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = 72.0
        cam.data.clip_end = 300.0
        target = Vector((0.8, 0.0, 9.2))
        cam.location = Vector((0.8, -68.0, 15.5))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        _render_frame(os.path.join(PREVIEW_DIR, "pp_jungle_1_turntable.png"), cam, 1800, 820)

        # 5) pp_jungle_1_closeup.png: close-up on kapok flared buttresses, dorsal spine creases, rope-vines & boughs
        _clear_prev()
        bpy.ops.mesh.primitive_plane_add(size=160.0, location=(0.0, 0.0, 0.0))
        g = bpy.context.active_object
        g.name = "_prev_ground"
        g.data.materials.append(g_mat)
        _place_copy(trees[0], "_prev_kclose_a", (-5.8, 0.0, 0.0), rot_z=0.40)
        _place_copy(trees[0], "_prev_kclose_b", (5.8, 0.0, 0.0), rot_z=2.85)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.20, depth=1.8, location=(0.0, 0.0, 0.9))
        ref = bpy.context.active_object
        ref.name = "_prev_ref"
        ref.data.materials.append(ref_mat)
        _add_sun((52.0, 14.0, -30.0))
        bpy.ops.object.camera_add()
        cam = bpy.context.active_object
        cam.name = "_prev_cam"
        cam.data.type = "PERSP"
        cam.data.lens = 35.0
        cam.data.clip_end = 250.0
        target = Vector((0.0, 0.0, 7.2))
        cam.location = Vector((0.0, -28.0, 6.2))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        _render_frame(os.path.join(PREVIEW_DIR, "pp_jungle_1_closeup.png"), cam, 1440, 900)

    # 6) pp_jungle_2_turntable.png & pp_jungle_2_closeup.png (coconut palm dedicated views)
    if only_ids is None or "pp_jungle_2" in only_ids:
        _clear_prev()
        bpy.ops.mesh.primitive_plane_add(size=180.0, location=(-14.0, 0.0, 0.0))
        g = bpy.context.active_object
        g.name = "_prev_ground"
        g.scale = (0.24, 0.50, 1.0)
        g.data.materials.append(g_mat)

        # 3 full turntable angles around the coconut palm + 1.8m rider scale bar
        for idx, (x, rz) in enumerate(((-17.5, 0.0), (-5.8, 2.09), (6.0, 4.19))):
            _place_copy(trees[1], f"_prev_pturn_{idx}", (x, 0.0, 0.0), rot_z=rz)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.20, depth=1.8, location=(-11.8, 0.0, 0.9))
        ref = bpy.context.active_object
        ref.name = "_prev_ref"
        ref.data.materials.append(ref_mat)

        # 4th panel on right: dedicated 35-deg steep slope translucent root-bulb grounding check
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(17.8, 0.0, -0.32))
        slp = bpy.context.active_object
        slp.name = "_prev_pslope"
        slp.scale = (8.0, 6.0, 0.36)
        slp.rotation_euler = (0.0, ang35, 0.0)
        slp.data.materials.append(glass_mat)
        _place_copy(trees[1], "_prev_pturn_slope", (17.8, 0.0, 0.0), rot_z=0.35)

        _add_sun((48.0, 14.0, -32.0))
        bpy.ops.object.camera_add()
        cam = bpy.context.active_object
        cam.name = "_prev_cam"
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = 48.0
        cam.data.clip_end = 300.0
        target = Vector((0.6, 0.0, 5.2))
        cam.location = Vector((0.6, -48.0, 9.4))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        _render_frame(os.path.join(PREVIEW_DIR, "pp_jungle_2_turntable.png"), cam, 1800, 820)

        # Close-up on coconut palm ringed curved trunk, coconuts, smooth V-folded fronds, and root bulb
        _clear_prev()
        bpy.ops.mesh.primitive_plane_add(size=120.0, location=(0.0, 0.0, 0.0))
        g = bpy.context.active_object
        g.name = "_prev_ground"
        g.data.materials.append(g_mat)
        _place_copy(trees[1], "_prev_pclose_a", (-4.8, 0.0, 0.0), rot_z=-0.25)
        _place_copy(trees[1], "_prev_pclose_b", (4.5, 0.0, 0.0), rot_z=2.55)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.20, depth=1.8, location=(0.0, 0.0, 0.9))
        ref = bpy.context.active_object
        ref.name = "_prev_ref"
        ref.data.materials.append(ref_mat)
        _add_sun((50.0, 14.0, -28.0))
        bpy.ops.object.camera_add()
        cam = bpy.context.active_object
        cam.name = "_prev_cam"
        cam.data.type = "PERSP"
        cam.data.lens = 40.0
        cam.data.clip_end = 250.0
        target = Vector((0.2, 0.0, 6.2))
        cam.location = Vector((0.2, -22.0, 5.8))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        _render_frame(os.path.join(PREVIEW_DIR, "pp_jungle_2_closeup.png"), cam, 1440, 960)

    # 7) pp_jungle_3_turntable.png & pp_jungle_3_closeup.png (strangler fig / banyan dedicated views)
    if only_ids is None or "pp_jungle_3" in only_ids:
        _clear_prev()
        bpy.ops.mesh.primitive_plane_add(size=200.0, location=(-15.0, 0.0, 0.0))
        g = bpy.context.active_object
        g.name = "_prev_ground"
        g.scale = (0.28, 0.55, 1.0)
        g.data.materials.append(g_mat)

        # 3 full turntable angles around the banyan + 1.8m rider scale bar
        for idx, (x, rz) in enumerate(((-20.5, 0.0), (-6.5, 2.09), (7.5, 4.19))):
            _place_copy(trees[2], f"_prev_bturn_{idx}", (x, 0.0, 0.0), rot_z=rz)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.20, depth=1.8, location=(-13.5, 0.0, 0.9))
        ref = bpy.context.active_object
        ref.name = "_prev_ref"
        ref.data.materials.append(ref_mat)

        # 4th panel on right: dedicated 35-deg steep slope translucent root-clearance check
        # Orient the widest outer cantilevered prop pillar directly downhill (+X) to stress-test!
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(21.5, 0.0, -0.35))
        slp = bpy.context.active_object
        slp.name = "_prev_bslope"
        slp.scale = (10.5, 7.5, 0.36)
        slp.rotation_euler = (0.0, ang35, 0.0)
        slp.data.materials.append(glass_mat)
        _place_copy(trees[2], "_prev_bturn_slope", (21.5, 0.0, 0.0), rot_z=math.pi - 2.62)

        _add_sun((48.0, 14.0, -32.0))
        bpy.ops.object.camera_add()
        cam = bpy.context.active_object
        cam.name = "_prev_cam"
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = 58.0
        cam.data.clip_end = 300.0
        target = Vector((0.8, 0.0, 4.6))
        cam.location = Vector((0.8, -56.0, 9.2))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        _render_frame(os.path.join(PREVIEW_DIR, "pp_jungle_3_turntable.png"), cam, 1800, 820)

        # Close-up on gnarled secondary limbs, cathedral underside, braided strangler trunk & 35-deg slope roots
        _clear_prev()
        bpy.ops.mesh.primitive_plane_add(size=120.0, location=(-12.0, 0.0, 0.0))
        g = bpy.context.active_object
        g.name = "_prev_ground"
        g.scale = (0.24, 0.50, 1.0)
        g.data.materials.append(g_mat)
        _place_copy(trees[2], "_prev_bclose_a", (-6.2, 0.0, 0.0), rot_z=0.35)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.20, depth=1.8, location=(0.4, 0.0, 0.9))
        ref = bpy.context.active_object
        ref.name = "_prev_ref"
        ref.data.materials.append(ref_mat)
        # Right half: close-up opaque 35-deg slope seating with widest outer prop roots downhill
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(7.2, 0.0, -0.35))
        slp2 = bpy.context.active_object
        slp2.name = "_prev_bslope2"
        slp2.scale = (9.5, 7.5, 0.36)
        slp2.rotation_euler = (0.0, ang35, 0.0)
        slp2.data.materials.append(glass_mat)
        _place_copy(trees[2], "_prev_bclose_b", (7.2, 0.0, 0.0), rot_z=math.pi - 2.62)
        _add_sun((50.0, 14.0, -28.0))
        bpy.ops.object.camera_add()
        cam = bpy.context.active_object
        cam.name = "_prev_cam"
        cam.data.type = "PERSP"
        cam.data.lens = 38.0
        cam.data.clip_end = 250.0
        target = Vector((0.6, 0.0, 4.0))
        cam.location = Vector((0.6, -24.5, 3.6))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        _render_frame(os.path.join(PREVIEW_DIR, "pp_jungle_3_closeup.png"), cam, 1440, 900)

    # 8) pp_jungle_4_turntable.png & pp_jungle_4_closeup.png (banana-palmetto dedicated views)
    if only_ids is None or "pp_jungle_4" in only_ids:
        _clear_prev()
        bpy.ops.mesh.primitive_plane_add(size=140.0, location=(-9.2, 0.0, 0.0))
        g = bpy.context.active_object
        g.name = "_prev_ground"
        g.scale = (0.28, 0.45, 1.0)
        g.data.materials.append(g_mat)

        # 3 full turntable angles around the banana-palmetto cluster + 1.8m rider scale bar
        for idx, (x, rz) in enumerate(((-14.6, 0.0), (-4.6, 2.09), (5.2, 4.19))):
            _place_copy(trees[3], f"_prev_nturn_{idx}", (x, 0.0, 0.0), rot_z=rz)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.20, depth=1.8, location=(-9.6, 0.0, 0.9))
        ref = bpy.context.active_object
        ref.name = "_prev_ref"
        ref.data.materials.append(ref_mat)

        # 4th panel on right: dedicated 35-deg steep slope translucent root-grounding verification
        # Orient the furthest offset low sucker stem (+0.64, -0.58) straight downhill (+X) to stress-test!
        sucker_downhill_rz = math.atan2(0.58, 0.64)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(15.4, 0.0, -0.28))
        slp = bpy.context.active_object
        slp.name = "_prev_nslope"
        slp.scale = (7.2, 5.5, 0.30)
        slp.rotation_euler = (0.0, ang35, 0.0)
        slp.data.materials.append(glass_mat)
        _place_copy(trees[3], "_prev_nturn_slope", (15.4, 0.0, 0.0), rot_z=sucker_downhill_rz)

        _add_sun((48.0, 14.0, -32.0))
        bpy.ops.object.camera_add()
        cam = bpy.context.active_object
        cam.name = "_prev_cam"
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = 41.0
        cam.data.clip_end = 300.0
        target = Vector((0.6, 0.0, 2.4))
        cam.location = Vector((0.6, -42.0, 6.4))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        _render_frame(os.path.join(PREVIEW_DIR, "pp_jungle_4_turntable.png"), cam, 1800, 820)

        # Close-up on smooth curved banana blades, creased central midribs, offset low sucker stem & 35-deg slope
        _clear_prev()
        bpy.ops.mesh.primitive_plane_add(size=90.0, location=(-8.5, 0.0, 0.0))
        g = bpy.context.active_object
        g.name = "_prev_ground"
        g.scale = (0.24, 0.50, 1.0)
        g.data.materials.append(g_mat)
        _place_copy(trees[3], "_prev_nclose_a", (-4.2, 0.0, 0.0), rot_z=0.35)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.20, depth=1.8, location=(0.2, 0.0, 0.9))
        ref = bpy.context.active_object
        ref.name = "_prev_ref"
        ref.data.materials.append(ref_mat)
        # Right half: close-up 35-deg slope seating with offset low sucker stem downhill
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(4.8, 0.0, -0.28))
        slp2 = bpy.context.active_object
        slp2.name = "_prev_nslope2"
        slp2.scale = (6.8, 5.5, 0.30)
        slp2.rotation_euler = (0.0, ang35, 0.0)
        slp2.data.materials.append(glass_mat)
        _place_copy(trees[3], "_prev_nclose_b", (4.8, 0.0, 0.0), rot_z=sucker_downhill_rz)
        _add_sun((50.0, 14.0, -28.0))
        bpy.ops.object.camera_add()
        cam = bpy.context.active_object
        cam.name = "_prev_cam"
        cam.data.type = "PERSP"
        cam.data.lens = 40.0
        cam.data.clip_end = 250.0
        target = Vector((0.3, 0.0, 2.3))
        cam.location = Vector((0.3, -15.8, 3.2))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        _render_frame(os.path.join(PREVIEW_DIR, "pp_jungle_4_closeup.png"), cam, 1440, 900)

    _clear_prev()
    for t in trees:
        t.hide_render = False


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    do_export = "--preview-only" not in argv
    regen_tex = "--regen-textures" in argv
    only_ids: set[str] | None = None
    if "--only" in argv:
        idx = argv.index("--only")
        if idx + 1 < len(argv):
            only_ids = {s.strip() for s in argv[idx + 1].split(",") if s.strip()}
    tex_dir = TEX_DIR if do_export else SCRATCH_TEX_DIR

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    bark_path, fol_path = generate_textures(tex_dir, overwrite=regen_tex)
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
        all_stats = []
        for (aid, _), obj, d in zip(builders, trees, depths):
            if only_ids is not None and aid not in only_ids:
                continue
            all_stats.append(export_asset(obj, aid, d))
        stats_path = os.path.join(ROOT, "target", "pp_jungle_stats.json")
        os.makedirs(os.path.dirname(stats_path), exist_ok=True)
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump(all_stats, f, indent=2)
            f.write("\n")
        print(f"wrote {stats_path}")

    render_previews(trees, only_ids=only_ids)


if __name__ == "__main__":
    main()
