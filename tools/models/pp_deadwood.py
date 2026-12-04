# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized travel-poster dead trees & dead bushes (pp_dead_*).

Authored for Penguin Pass desert mesas, alpine mountain tops / timberline, and
general course scatter. Outputs 7 opaque, flat-shaded matte glTF meshes (+ .bin)
under godot/assets/penguin-pass/models/, 2 self-contained 512x512 seamless matte
textures under godot/assets/penguin-pass/textures/, measured stats under
target/pp_deadwood_stats.json, and 3 EEVEE preview sheets under
tools/models/previews/:

Dead trees (kind: tree_dead, buried roots -1.80..-2.40 m, 1,400-2,400 tris):
- pp_dead_tree_alpine_1 : Wind-sculpted timberline bristlecone / krummholz snag (~6.9 m, root -2.10 m)
- pp_dead_tree_alpine_2 : Tall lightning-split standing alpine pine snag (~9.7 m, root -2.40 m)
- pp_dead_tree_desert_1 : Sun-bleached gnarled desert juniper / ironwood snag (~5.5 m, root -1.90 m)
- pp_dead_tree_desert_2 : Low leaning canyon snag & fractured companion stump (~4.3 m, root -1.80 m)

Dead bushes (kind: bush, buried rootstock -0.45 m, 1,100-1,700 tris):
- pp_dead_bush_desert_1 : Arid desert tumbleweed / dry bramble tangle (~1.10 m tall, ~1.65 m wide)
- pp_dead_bush_desert_2 : Sprawling sun-bleached creosote / dry sage skeleton (~0.95 m tall, ~1.85 m wide)
- pp_dead_bush_alpine   : Wind-blasted silver-grey mountain-top krummholz dead shrub (~1.00 m tall, ~1.75 m wide)

Textures (512x512 seamless matte procedural PNGs, zero photo scans):
- deadwood_alpine.png   : Weathered silver-grey timberline bark & pale heartwood grain
- deadwood_desert.png   : Sun-bleached bone-ochre / canyon-taupe cracked juniper wood

Run (export glTFs + textures + stats + previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_deadwood.py"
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
SCRATCH_TEX_DIR = os.path.join(PREVIEW_DIR, "_deadwood_tex")

TEX_SIZE = 512
ALPINE_TEX = "deadwood_alpine.png"
DESERT_TEX = "deadwood_desert.png"


# ---------------------------------------------------------------------------
# Deterministic math, noise & sRGB/linear color calibration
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


def linear_to_srgb(c: float) -> float:
    c = clamp01(c)
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * (c ** (1.0 / 2.4)) - 0.055


def safe_vcol(
    r: float, g: float, b: float, min_luma: float = 0.58, max_luma: float = 0.88
) -> tuple[float, float, float, float]:
    """Clamp sRGB vertex color so linear COLOR_0 stays rich with zero black crush."""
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
    """Generate two 512x512 seamless matte stylized longitudinal wood-grain textures."""
    n = TEX_SIZE
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, _vv = np.meshgrid(u, v)

    # 1) deadwood_alpine.png: weathered silver-grey alpine timberline bark & bleached heartwood
    warp_a = (_fbm_grid(n, 4, 2, 2, seed=411) - 0.5) * 0.032
    grain_a = 0.5 + 0.5 * np.sin((uu + warp_a) * math.tau * 9.0)
    fissure_a = _fbm_grid(n, 16, 3, 3, seed=419)
    macro_a = _fbm_grid(n, 4, 3, 2, seed=431)
    checks_a = np.clip((_fbm_grid(n, 20, 4, 2, seed=439) - 0.60) * 3.0, 0.0, 1.0)
    lichen_a = np.clip((_fbm_grid(n, 5, 5, 3, seed=449) - 0.58) * 2.8, 0.0, 1.0)

    t_a = np.clip(
        0.52 * fissure_a + 0.30 * macro_a + 0.18 * grain_a - 0.22 * checks_a,
        0.0,
        1.0,
    )
    alp_dark = np.array([0.34, 0.36, 0.39], dtype=np.float32)
    alp_mid = np.array([0.53, 0.54, 0.54], dtype=np.float32)
    alp_light = np.array([0.74, 0.72, 0.69], dtype=np.float32)
    alp_lichen = np.array([0.56, 0.60, 0.54], dtype=np.float32)
    alpine_rgb = np.where(
        t_a[..., None] < 0.5,
        alp_dark + (alp_mid - alp_dark) * (t_a[..., None] * 2.0),
        alp_mid + (alp_light - alp_mid) * ((t_a[..., None] - 0.5) * 2.0),
    )
    alpine_rgb = alpine_rgb * (1.0 - 0.15 * lichen_a[..., None]) + alp_lichen * (
        0.15 * lichen_a[..., None]
    )
    alpine_path = os.path.join(out_dir, ALPINE_TEX)
    amin, amax = _write_png_atomic(alpine_path, alpine_rgb)
    assert 0.28 <= amin and amax <= 0.78, f"deadwood_alpine luma [{amin:.3f}..{amax:.3f}] out of bounds"

    # 2) deadwood_desert.png: clean longitudinal sun-bleached bone-ochre & warm dusty taupe driftwood
    warp_d = (_fbm_grid(n, 4, 2, 2, seed=521) - 0.5) * 0.028
    grain_d = 0.5 + 0.5 * np.sin((uu + warp_d) * math.tau * 10.0)
    fissure_d = _fbm_grid(n, 18, 3, 3, seed=541)
    macro_d = _fbm_grid(n, 4, 3, 2, seed=547)
    checks_d = np.clip((_fbm_grid(n, 22, 4, 2, seed=557) - 0.60) * 3.0, 0.0, 1.0)
    dust_d = np.clip((_fbm_grid(n, 5, 4, 2, seed=563) - 0.52) * 2.2, 0.0, 1.0)

    t_d = np.clip(
        0.54 * fissure_d + 0.30 * macro_d + 0.16 * grain_d - 0.22 * checks_d,
        0.0,
        1.0,
    )
    des_dark = np.array([0.46, 0.36, 0.27], dtype=np.float32)
    des_mid = np.array([0.66, 0.56, 0.44], dtype=np.float32)
    des_light = np.array([0.82, 0.76, 0.66], dtype=np.float32)
    des_dust = np.array([0.75, 0.65, 0.52], dtype=np.float32)
    desert_rgb = np.where(
        t_d[..., None] < 0.5,
        des_dark + (des_mid - des_dark) * (t_d[..., None] * 2.0),
        des_mid + (des_light - des_mid) * ((t_d[..., None] - 0.5) * 2.0),
    )
    desert_rgb = desert_rgb * (1.0 - 0.16 * dust_d[..., None]) + des_dust * (
        0.16 * dust_d[..., None]
    )
    desert_path = os.path.join(out_dir, DESERT_TEX)
    dmin, dmax = _write_png_atomic(desert_path, desert_rgb)
    assert 0.28 <= dmin and dmax <= 0.82, f"deadwood_desert luma [{dmin:.3f}..{dmax:.3f}] out of bounds"

    return alpine_path, desert_path


# ---------------------------------------------------------------------------
# Sculptural flat-shaded deadwood geometry builders (watertight, outward-wound)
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
    if len(set(vl)) < 3:
        return
    e1, e2 = vl[1].co - vl[0].co, vl[2].co - vl[0].co
    cross = e1.cross(e2)
    if cross.length < 1e-9:
        return
    if cross.dot(expected_out) < 0.0:
        vl.reverse()
        ul.reverse()
        cl.reverse()
    f = bm.faces.new(vl)
    f.material_index = mat_idx
    f.smooth = False
    for loop, uv, col in zip(f.loops, ul, cl):
        loop[uv_layer].uv = uv
        loop[col_layer] = col


def _sample_polyline(
    ctrl: list[tuple[float, float, float, float]], subdivisions: int = 2
) -> tuple[list[Vector], list[float]]:
    """Subdivide (x, y, z, r) control points via Catmull-Rom for organic wood curves."""
    pts = [Vector((p[0], p[1], p[2])) for p in ctrl]
    rads = [p[3] for p in ctrl]
    if subdivisions <= 1 or len(ctrl) < 3:
        return pts, rads

    out_pts: list[Vector] = []
    out_rads: list[float] = []
    n = len(ctrl)
    for i in range(n - 1):
        p0 = pts[max(0, i - 1)]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[min(n - 1, i + 2)]
        r0 = rads[max(0, i - 1)]
        r1 = rads[i]
        r2 = rads[i + 1]
        r3 = rads[min(n - 1, i + 2)]
        for s in range(subdivisions):
            t = s / subdivisions
            t2 = t * t
            t3 = t2 * t
            pos = 0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
            rad = 0.5 * (
                (2.0 * r1)
                + (-r0 + r2) * t
                + (2.0 * r0 - 5.0 * r1 + 4.0 * r2 - r3) * t2
                + (-r0 + 3.0 * r1 - 3.0 * r2 + r3) * t3
            )
            out_pts.append(pos)
            out_rads.append(max(0.015, rad))
    out_pts.append(pts[-1].copy())
    out_rads.append(max(0.015, rads[-1]))
    return out_pts, out_rads


def _wood_vcol(
    z_m: float,
    root_depth: float,
    c_base: tuple[float, float, float],
    c_tip: tuple[float, float, float],
    t: float,
    up_facing: float = 0.0,
) -> tuple[float, float, float, float]:
    """Compute calibrated sRGB vertex color with root-collar AO and bleached upper highlight."""
    r = lerp(c_base[0], c_tip[0], t)
    g = lerp(c_base[1], c_tip[1], t)
    b = lerp(c_base[2], c_tip[2], t)

    sun_boost = lerp(0.91, 1.08, clamp01(0.5 + 0.5 * up_facing))
    r *= sun_boost
    g *= sun_boost
    b *= sun_boost

    if root_depth > 0.0 and z_m < 0.45:
        d = smoothstep(0.45, -root_depth, z_m)
        r = lerp(r, 0.60, d * 0.72)
        g = lerp(g, 0.59, d * 0.72)
        b = lerp(b, 0.58, d * 0.72)

    return safe_vcol(r, g, b, min_luma=0.58, max_luma=0.88)


def _add_twisted_branch(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    points: list[Vector],
    radii: list[float],
    sides: int,
    seed: float = 1.0,
    c_base: tuple[float, float, float] = (0.72, 0.73, 0.75),
    c_tip: tuple[float, float, float] = (0.86, 0.85, 0.83),
    root_depth: float = 0.0,
    root_lobes: int = 0,
    lobe_phase: float = 0.0,
    flute_amp: float = 0.08,
    flute_lobes: int = 3,
    twist_turns: float = 0.25,
    flatten_bottom_z: float | None = None,
    cap_bottom: bool = True,
    cap_top: str = "jagged",  # "jagged", "taper", "flat"
    uv_v_scale: float = 0.55,
    uv_v_offset: float = 0.0,
    squash_uv: tuple[float, float] = (1.0, 1.0),
    ref_hint: Vector | None = None,
) -> None:
    """Closed, watertight, flat-shaded twisted/fluted deadwood trunk or branch."""
    rings: list[list[bmesh.types.BMVert]] = []
    ring_ups: list[list[float]] = []

    t0 = (points[1] - points[0]).normalized()
    u_ax, v_ax = _frame(t0, ref_hint=ref_hint)
    prev_t = t0
    n_pts = len(points)
    n_segs = max(n_pts - 1, 1)

    for idx, (pt, rad) in enumerate(zip(points, radii)):
        t_frac = idx / n_segs
        tang = (
            (points[idx + 1] - pt).normalized()
            if idx < n_pts - 1
            else (pt - points[idx - 1]).normalized()
        )
        if idx > 0:
            rot_q = prev_t.rotation_difference(tang)
            u_ax = (rot_q @ u_ax).normalized()
            v_ax = tang.cross(u_ax).normalized()
            prev_t = tang

        collar_flute = 0.0
        collar_flare = 1.0
        if root_lobes > 0:
            if pt.z >= 0.0:
                collar = 1.0 - smoothstep(0.0, 2.0, pt.z)
                collar_flare = 1.0 + 0.26 * collar
                collar_flute = 0.34 * collar
            else:
                deep = smoothstep(0.0, -max(root_depth, 0.5), pt.z)
                collar_flare = lerp(1.26, 1.18, deep)
                collar_flute = lerp(0.34, 0.22, deep)

        ring: list[bmesh.types.BMVert] = []
        ups: list[float] = []
        twist_ang = t_frac * twist_turns * math.tau
        for si in range(sides):
            ang = (si / sides) * math.tau
            r = rad * collar_flare
            if flute_amp > 1e-4:
                spiral = math.cos(ang * flute_lobes + twist_ang + lobe_phase)
                r *= 1.0 + flute_amp * (
                    0.65 * spiral + 0.35 * math.sin(ang * (flute_lobes + 2) - twist_ang)
                )
            if root_lobes > 0 and collar_flute > 1e-4:
                lobe = 0.5 + 0.5 * math.cos(ang * root_lobes + lobe_phase)
                r *= 1.0 + collar_flute * (lobe * 1.55 - 0.32)
            r *= 0.94 + 0.12 * hash2(idx, si, seed + 13.7)

            dir_out = (
                u_ax * (math.cos(ang) * squash_uv[0])
                + v_ax * (math.sin(ang) * squash_uv[1])
            )
            p = pt + dir_out * r
            if idx == n_pts - 1 and cap_top == "jagged":
                splinter = (hash1(si * 3.1, seed + 47.0) - 0.35) * rad * 1.35
                p = p + tang * splinter
            if flatten_bottom_z is not None and idx == 0:
                p.z = flatten_bottom_z
            ring.append(bm.verts.new(p))
            ups.append(dir_out.normalized().z)
        rings.append(ring)
        ring_ups.append(ups)

    dist = 0.0
    for idx in range(n_segs):
        seg_len = (points[idx + 1] - points[idx]).length
        v0 = uv_v_offset + dist * uv_v_scale
        dist += seg_len
        v1 = uv_v_offset + dist * uv_v_scale
        t0_f = idx / n_segs
        t1_f = (idx + 1) / n_segs
        mid = (points[idx] + points[idx + 1]) * 0.5
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb, vc, vd = (
                rings[idx][si],
                rings[idx][sj],
                rings[idx + 1][sj],
                rings[idx + 1][si],
            )
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            c_a = _wood_vcol(va.co.z, root_depth, c_base, c_tip, t0_f, ring_ups[idx][si])
            c_b = _wood_vcol(vb.co.z, root_depth, c_base, c_tip, t0_f, ring_ups[idx][sj])
            c_c = _wood_vcol(vc.co.z, root_depth, c_base, c_tip, t1_f, ring_ups[idx + 1][sj])
            c_d = _wood_vcol(vd.co.z, root_depth, c_base, c_tip, t1_f, ring_ups[idx + 1][si])
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid,
                0,
                uv_layer,
                col_layer,
                ((si / sides, v0), ((si + 1) / sides, v0), ((si + 1) / sides, v1), (si / sides, v1)),
                (c_a, c_b, c_c, c_d),
            )

    if cap_bottom:
        sdir = (points[1] - points[0]).normalized()
        bout = Vector((0.0, 0.0, -1.0)) if flatten_bottom_z is not None else -sdir
        cz = flatten_bottom_z if flatten_bottom_z is not None else points[0].z
        bctr = Vector((points[0].x, points[0].y, cz))
        if flatten_bottom_z is None:
            bctr -= sdir * (radii[0] * 0.24)
        cb = bm.verts.new(bctr)
        c_b = _wood_vcol(cz, root_depth, c_base, c_tip, 0.0, -1.0)
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm,
                (rings[0][sj], rings[0][si], cb),
                bout,
                0,
                uv_layer,
                col_layer,
                ((si / sides, uv_v_offset), ((si + 1) / sides, uv_v_offset), (0.5, uv_v_offset)),
                (c_b, c_b, c_b),
            )

    if cap_top != "none":
        edir = (points[-1] - points[-2]).normalized()
        if cap_top == "jagged":
            tip_off = edir * (radii[-1] * 1.20) + u_ax * (radii[-1] * 0.22)
        elif cap_top == "taper":
            tip_off = edir * (radii[-1] * 0.85)
        else:
            tip_off = edir * (radii[-1] * 0.12)
        ct = bm.verts.new(points[-1] + tip_off)
        c_t = _wood_vcol(points[-1].z, root_depth, c_base, c_tip, 1.0, 0.85)
        vt = uv_v_offset + dist * uv_v_scale
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm,
                (rings[-1][si], rings[-1][sj], ct),
                edir,
                0,
                uv_layer,
                col_layer,
                ((si / sides, vt), ((si + 1) / sides, vt), (0.5, vt + 0.14)),
                (c_t, c_t, c_t),
            )


def _add_buttress_fin(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    angle_rad: float,
    start_z: float,
    flare_xy: float,
    root_depth: float,
    base_rad: float,
    seed: float,
    c_base: tuple[float, float, float],
    c_tip: tuple[float, float, float],
) -> None:
    """Solid trunk-hugging flared root buttress ridge extending down to -root_depth.

    Stays tightly fused into the trunk core so even on 35-40 deg alpine slopes
    there is zero air gap underneath the downhill buttress.
    """
    dx, dy = math.cos(angle_rad), math.sin(angle_rad)
    ctrl = [
        (dx * flare_xy * 0.88, dy * flare_xy * 0.88, -root_depth, base_rad * 0.95),
        (dx * flare_xy * 0.82, dy * flare_xy * 0.82, -root_depth * 0.45, base_rad * 1.02),
        (dx * flare_xy * 0.72, dy * flare_xy * 0.72, -0.05, base_rad * 1.00),
        (dx * flare_xy * 0.42, dy * flare_xy * 0.42, start_z * 0.42, base_rad * 0.88),
        (dx * 0.10, dy * 0.10, start_z, base_rad * 0.56),
    ]
    pts, rads = _sample_polyline(ctrl, subdivisions=2)
    _add_twisted_branch(
        bm,
        uv_layer,
        col_layer,
        pts,
        rads,
        sides=6,
        seed=seed,
        c_base=c_base,
        c_tip=c_tip,
        root_depth=root_depth,
        flute_amp=0.10,
        flute_lobes=2,
        twist_turns=0.08,
        flatten_bottom_z=-root_depth,
        cap_bottom=True,
        cap_top="flat",
        uv_v_scale=0.55,
    )


def _finalize_object(
    name: str, bm: bmesh.types.BMesh, mat: bpy.types.Material, expected_root_depth: float
) -> bpy.types.Object:
    """Convert BMesh to Blender Object, verify watertightness & root depth."""
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.normal_update()

    boundary = sum(1 for e in bm.edges if e.is_boundary)
    assert boundary == 0, f"{name}: found {boundary} open boundary edges (must be watertight)"
    vol = bm.calc_volume()
    assert vol > 0.0, f"{name}: non-positive signed volume {vol:.4f} (inverted faces)"

    z_min = min(v.co.z for v in bm.verts)
    z_max = max(v.co.z for v in bm.verts)
    assert abs(z_min - (-expected_root_depth)) <= 0.02, (
        f"{name}: z_min={z_min:.3f} != -{expected_root_depth:.3f}"
    )

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    mesh.materials.append(mat)
    if mesh.color_attributes:
        mesh.color_attributes.active_color_index = 0
        if hasattr(mesh.color_attributes, "render_color_index"):
            mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)
    tris = len(mesh.polygons)
    print(f"built {name}: tris={tris} height={z_max:.2f}m z_min={z_min:.2f}m vol={vol:.3f}m3")
    return obj


def _new_bm() -> tuple[bmesh.types.BMesh, object, object]:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")
    return bm, uv_layer, col_layer


# ---------------------------------------------------------------------------
# 1. pp_dead_tree_alpine_1 — Wind-Sculpted Timberline Bristlecone / Krummholz
# ---------------------------------------------------------------------------


def build_dead_tree_alpine_1(mat: bpy.types.Material) -> tuple[bpy.types.Object, float]:
    root_depth = 2.10
    bm, uv, col = _new_bm()
    c_base = (0.68, 0.70, 0.73)
    c_tip = (0.86, 0.85, 0.83)

    trunk_ctrl = [
        (0.00, 0.00, -root_depth, 0.45),
        (0.00, 0.00, -0.70, 0.47),
        (0.04, 0.02, 0.00, 0.44),
        (0.18, 0.06, 1.15, 0.35),
        (0.42, 0.14, 2.45, 0.28),
        (0.76, 0.24, 3.85, 0.22),
        (1.12, 0.30, 5.15, 0.15),
        (1.48, 0.34, 6.25, 0.095),
        (1.74, 0.36, 6.85, 0.055),
    ]
    t_pts, t_rads = _sample_polyline(trunk_ctrl, subdivisions=2)
    _add_twisted_branch(
        bm, uv, col, t_pts, t_rads, sides=10, seed=101.0,
        c_base=c_base, c_tip=c_tip, root_depth=root_depth,
        root_lobes=5, lobe_phase=0.4, flute_amp=0.14, flute_lobes=4,
        twist_turns=0.55, flatten_bottom_z=-root_depth, cap_top="jagged",
    )

    for i, ang_deg in enumerate((25.0, 148.0, 265.0)):
        _add_buttress_fin(
            bm, uv, col, math.radians(ang_deg), start_z=1.05, flare_xy=0.62 + 0.08 * (i % 2),
            root_depth=root_depth, base_rad=0.25, seed=110.0 + i * 7.0,
            c_base=c_base, c_tip=c_tip,
        )

    leader2_ctrl = [
        (0.36, 0.12, 2.20, 0.21),
        (0.08, -0.34, 3.15, 0.165),
        (-0.22, -0.68, 4.25, 0.125),
        (-0.08, -0.78, 5.20, 0.085),
        (0.28, -0.72, 5.88, 0.048),
    ]
    pts, rads = _sample_polyline(leader2_ctrl, subdivisions=2)
    _add_twisted_branch(
        bm, uv, col, pts, rads, sides=7, seed=120.0,
        c_base=c_base, c_tip=c_tip, root_depth=root_depth,
        flute_amp=0.11, flute_lobes=3, twist_turns=0.35, cap_top="jagged",
    )

    boughs = [
        (131.0, 7, [
            (0.24, 0.08, 1.55, 0.16),
            (0.95, -0.45, 1.95, 0.125),
            (1.82, -0.76, 2.38, 0.085),
            (2.45, -0.82, 2.86, 0.048),
        ], "jagged"),
        (132.0, 6, [
            (1.38, -0.62, 2.16, 0.085),
            (1.88, -1.18, 2.52, 0.060),
            (2.22, -1.42, 2.95, 0.040),
        ], "taper"),
        (132.5, 5, [
            (1.96, -0.78, 2.50, 0.062),
            (2.38, -0.38, 2.98, 0.042),
            (2.64, -0.18, 3.36, 0.032),
        ], "jagged"),
        (133.0, 7, [
            (0.55, 0.18, 2.95, 0.155),
            (1.32, 0.85, 3.45, 0.115),
            (2.18, 1.15, 3.85, 0.075),
            (2.76, 1.24, 4.30, 0.045),
        ], "jagged"),
        (134.0, 6, [
            (1.65, 0.98, 3.62, 0.078),
            (2.15, 1.55, 4.10, 0.055),
            (2.58, 1.78, 4.55, 0.038),
        ], "taper"),
        (134.5, 5, [
            (2.25, 1.18, 3.92, 0.058),
            (2.64, 0.78, 4.38, 0.040),
            (2.92, 0.62, 4.74, 0.032),
        ], "jagged"),
        (135.0, 7, [
            (0.74, 0.24, 3.80, 0.135),
            (0.15, 0.92, 4.35, 0.095),
            (-0.42, 1.35, 4.82, 0.062),
            (-0.18, 1.62, 5.26, 0.042),
        ], "jagged"),
        (135.5, 5, [
            (-0.16, 1.16, 4.62, 0.062),
            (-0.68, 0.88, 5.12, 0.042),
            (-0.92, 0.72, 5.48, 0.032),
        ], "taper"),
        (136.0, 6, [
            (1.06, 0.28, 4.85, 0.115),
            (1.85, -0.18, 5.30, 0.080),
            (2.48, -0.32, 5.72, 0.048),
        ], "jagged"),
        (137.0, 6, [
            (1.24, 0.32, 5.45, 0.092),
            (1.78, 0.82, 5.95, 0.062),
            (2.18, 1.05, 6.32, 0.040),
        ], "taper"),
        (138.0, 6, [
            (-0.14, -0.58, 3.82, 0.095),
            (-0.88, -1.02, 4.22, 0.065),
            (-1.35, -1.16, 4.65, 0.042),
        ], "jagged"),
        (139.0, 6, [
            (-0.12, -0.74, 4.80, 0.075),
            (-0.56, -0.35, 5.38, 0.052),
            (-0.32, -0.12, 5.76, 0.038),
        ], "taper"),
        (140.0, 6, [
            (0.14, 0.04, 1.05, 0.125),
            (-0.42, 0.42, 1.24, 0.088),
            (-0.76, 0.58, 1.18, 0.065),
        ], "jagged"),
        (141.0, 6, [
            (0.45, 0.14, 2.55, 0.115),
            (-0.22, 0.16, 2.86, 0.078),
            (-0.62, 0.10, 2.98, 0.058),
        ], "jagged"),
        (142.0, 6, [
            (0.88, 0.26, 4.30, 0.105),
            (1.48, 0.20, 4.46, 0.070),
        ], "jagged"),
    ]
    for b_seed, b_sides, b_ctrl, b_cap in boughs:
        pts, rads = _sample_polyline(b_ctrl, subdivisions=2)
        _add_twisted_branch(
            bm, uv, col, pts, rads, sides=b_sides, seed=b_seed,
            c_base=c_base, c_tip=c_tip, root_depth=root_depth,
            flute_amp=0.08, flute_lobes=3, twist_turns=0.22, cap_top=b_cap,
        )

    return _finalize_object("pp_dead_tree_alpine_1", bm, mat, root_depth), root_depth


# ---------------------------------------------------------------------------
# 2. pp_dead_tree_alpine_2 — Tall Lightning-Split Standing Alpine Pine Snag
# ---------------------------------------------------------------------------


def build_dead_tree_alpine_2(mat: bpy.types.Material) -> tuple[bpy.types.Object, float]:
    root_depth = 2.40
    bm, uv, col = _new_bm()
    c_base = (0.66, 0.68, 0.72)
    c_tip = (0.85, 0.84, 0.82)

    trunk_ctrl = [
        (0.00, 0.00, -root_depth, 0.47),
        (0.00, 0.00, -0.80, 0.49),
        (0.00, 0.00, 0.00, 0.45),
        (0.05, -0.04, 1.80, 0.36),
        (0.14, -0.06, 3.80, 0.29),
        (0.08, 0.04, 5.80, 0.22),
        (-0.04, 0.10, 7.60, 0.15),
        (-0.10, 0.12, 8.95, 0.095),
        (-0.14, 0.14, 9.65, 0.050),
    ]
    t_pts, t_rads = _sample_polyline(trunk_ctrl, subdivisions=2)
    _add_twisted_branch(
        bm, uv, col, t_pts, t_rads, sides=10, seed=201.0,
        c_base=c_base, c_tip=c_tip, root_depth=root_depth,
        root_lobes=6, lobe_phase=0.9, flute_amp=0.11, flute_lobes=5,
        twist_turns=0.28, flatten_bottom_z=-root_depth, cap_top="jagged",
    )

    for i, ang_deg in enumerate((55.0, 175.0, 295.0)):
        _add_buttress_fin(
            bm, uv, col, math.radians(ang_deg), start_z=1.20, flare_xy=0.66 + 0.06 * i,
            root_depth=root_depth, base_rad=0.26, seed=210.0 + i * 9.0,
            c_base=c_base, c_tip=c_tip,
        )

    split_ctrl = [
        (0.02, 0.07, 6.90, 0.135),
        (0.28, -0.18, 7.85, 0.095),
        (0.46, -0.34, 8.65, 0.055),
    ]
    pts, rads = _sample_polyline(split_ctrl, subdivisions=2)
    _add_twisted_branch(
        bm, uv, col, pts, rads, sides=7, seed=219.0,
        c_base=c_base, c_tip=c_tip, root_depth=root_depth,
        flute_amp=0.10, flute_lobes=3, twist_turns=0.20, cap_top="jagged",
    )

    tier_specs = [
        (1.85, 18.0, 1.45, -0.45, -0.15, 0.125, 0.058, False, 221.0),
        (2.35, 142.0, 2.05, -0.35, 0.12, 0.145, 0.050, True, 222.0),
        (2.75, 256.0, 1.75, -0.40, -0.05, 0.135, 0.054, True, 223.0),
        (3.55, 62.0, 2.35, -0.18, 0.34, 0.148, 0.048, True, 224.0),
        (4.05, 198.0, 1.95, -0.25, 0.20, 0.135, 0.048, True, 225.0),
        (4.45, 315.0, 1.55, -0.22, 0.12, 0.120, 0.052, False, 226.0),
        (5.20, 112.0, 2.05, -0.10, 0.44, 0.128, 0.046, True, 227.0),
        (5.65, 240.0, 1.75, -0.05, 0.38, 0.118, 0.045, True, 228.0),
        (6.25, 15.0, 1.55, 0.08, 0.48, 0.108, 0.044, True, 229.0),
        (6.75, 158.0, 1.30, 0.15, 0.45, 0.095, 0.042, False, 230.0),
        (7.45, 285.0, 1.15, 0.25, 0.55, 0.088, 0.040, False, 231.0),
        (8.05, 78.0, 0.90, 0.28, 0.48, 0.074, 0.038, False, 232.0),
    ]
    for z_h, az_deg, b_len, droop, tip_up, r0, r1, add_fork, b_seed in tier_specs:
        tx = lerp(0.05, -0.08, clamp01((z_h - 1.5) / 7.5))
        ty = lerp(-0.04, 0.11, clamp01((z_h - 1.5) / 7.5))
        az = math.radians(az_deg)
        dx, dy = math.cos(az), math.sin(az)
        px, py = -dy, dx
        sway = (hash1(b_seed, 3.3) - 0.5) * 0.35 * b_len

        p0 = (tx, ty, z_h, r0)
        p1 = (
            tx + dx * b_len * 0.48 + px * sway * 0.4,
            ty + dy * b_len * 0.48 + py * sway * 0.4,
            z_h + droop,
            lerp(r0, r1, 0.46),
        )
        p2 = (
            tx + dx * b_len + px * sway,
            ty + dy * b_len + py * sway,
            z_h + droop * 0.55 + tip_up,
            r1,
        )
        pts, rads = _sample_polyline([p0, p1, p2], subdivisions=2)
        _add_twisted_branch(
            bm, uv, col, pts, rads, sides=6, seed=b_seed,
            c_base=c_base, c_tip=c_tip, root_depth=root_depth,
            flute_amp=0.07, flute_lobes=2, twist_turns=0.15,
            cap_top="jagged" if not add_fork else "taper",
        )
        if add_fork:
            f_az = az + (0.68 if hash1(b_seed, 9.1) > 0.5 else -0.68)
            fx, fy = math.cos(f_az), math.sin(f_az)
            f_len = b_len * 0.48
            fp0 = (p1[0], p1[1], p1[2], p1[3] * 0.78)
            fp1 = (
                p1[0] + fx * f_len * 0.55,
                p1[1] + fy * f_len * 0.55,
                p1[2] + 0.16,
                p1[3] * 0.56,
            )
            fp2 = (
                p1[0] + fx * f_len,
                p1[1] + fy * f_len,
                p1[2] + 0.46,
                max(0.036, r1 * 0.82),
            )
            f_pts, f_rads = _sample_polyline([fp0, fp1, fp2], subdivisions=2)
            _add_twisted_branch(
                bm, uv, col, f_pts, f_rads, sides=5, seed=b_seed + 50.0,
                c_base=c_base, c_tip=c_tip, root_depth=root_depth,
                flute_amp=0.06, flute_lobes=2, twist_turns=0.10, cap_top="jagged",
            )

    return _finalize_object("pp_dead_tree_alpine_2", bm, mat, root_depth), root_depth


# ---------------------------------------------------------------------------
# 3. pp_dead_tree_desert_1 — Sun-Bleached Gnarled Desert Juniper / Ironwood
# ---------------------------------------------------------------------------


def build_dead_tree_desert_1(mat: bpy.types.Material) -> tuple[bpy.types.Object, float]:
    root_depth = 1.90
    bm, uv, col = _new_bm()
    c_base = (0.72, 0.68, 0.64)
    c_tip = (0.88, 0.85, 0.80)

    trunk_ctrl = [
        (0.00, 0.00, -root_depth, 0.45),
        (0.00, 0.00, -0.65, 0.47),
        (0.02, -0.02, 0.00, 0.44),
        (0.10, -0.08, 0.85, 0.37),
        (0.16, -0.04, 1.65, 0.32),
        (0.12, 0.04, 2.25, 0.25),
    ]
    t_pts, t_rads = _sample_polyline(trunk_ctrl, subdivisions=2)
    _add_twisted_branch(
        bm, uv, col, t_pts, t_rads, sides=10, seed=301.0,
        c_base=c_base, c_tip=c_tip, root_depth=root_depth,
        root_lobes=5, lobe_phase=1.3, flute_amp=0.16, flute_lobes=4,
        twist_turns=0.45, flatten_bottom_z=-root_depth, cap_top="flat",
    )

    for i, ang_deg in enumerate((12.0, 134.0, 250.0)):
        _add_buttress_fin(
            bm, uv, col, math.radians(ang_deg), start_z=0.90, flare_xy=0.62 + 0.08 * (i % 2),
            root_depth=root_depth, base_rad=0.25, seed=310.0 + i * 11.0,
            c_base=c_base, c_tip=c_tip,
        )

    arms = [
        (321.0, 8, [
            (0.12, 0.04, 1.95, 0.23),
            (0.76, 0.36, 2.75, 0.18),
            (1.58, 0.72, 3.62, 0.13),
            (2.14, 0.96, 4.58, 0.088),
            (2.38, 1.08, 5.42, 0.048),
        ], "jagged"),
        (322.0, 6, [
            (1.20, 0.54, 3.22, 0.115),
            (1.88, 0.08, 3.74, 0.078),
            (2.45, -0.24, 4.35, 0.044),
        ], "jagged"),
        (322.5, 5, [
            (2.04, -0.02, 3.92, 0.060),
            (2.68, 0.24, 4.22, 0.038),
        ], "taper"),
        (323.0, 6, [
            (1.75, 0.80, 3.92, 0.092),
            (1.42, 1.48, 4.55, 0.062),
            (1.18, 1.88, 5.08, 0.040),
        ], "taper"),

        (324.0, 8, [
            (0.08, 0.02, 1.88, 0.22),
            (-0.68, 0.42, 2.52, 0.17),
            (-1.62, 0.84, 3.18, 0.12),
            (-2.34, 1.06, 3.95, 0.080),
            (-2.62, 1.12, 4.72, 0.045),
        ], "jagged"),
        (325.0, 6, [
            (-1.18, 0.64, 2.86, 0.105),
            (-1.45, 1.42, 3.45, 0.072),
            (-1.58, 1.92, 4.12, 0.042),
        ], "taper"),
        (326.0, 6, [
            (-1.92, 0.94, 3.48, 0.085),
            (-2.52, 0.35, 3.92, 0.056),
            (-2.85, -0.05, 4.38, 0.038),
        ], "jagged"),
        (326.5, 5, [
            (-2.18, 1.02, 3.74, 0.062),
            (-2.10, 1.62, 4.28, 0.038),
        ], "jagged"),

        (327.0, 7, [
            (0.14, -0.06, 1.48, 0.195),
            (0.62, -0.82, 2.02, 0.145),
            (1.12, -1.68, 2.64, 0.100),
            (1.38, -2.28, 3.48, 0.064),
            (1.45, -2.52, 4.12, 0.040),
        ], "jagged"),
        (328.0, 6, [
            (0.88, -1.28, 2.34, 0.095),
            (0.32, -1.85, 2.95, 0.064),
            (0.05, -2.25, 3.62, 0.040),
        ], "taper"),
        (328.5, 5, [
            (1.25, -1.96, 3.04, 0.062),
            (1.86, -1.92, 3.55, 0.038),
        ], "jagged"),

        (329.0, 7, [
            (0.06, -0.08, 1.32, 0.175),
            (-0.72, -0.78, 1.85, 0.125),
            (-1.48, -1.35, 2.52, 0.082),
            (-1.72, -1.58, 3.24, 0.048),
        ], "jagged"),
        (330.0, 6, [
            (-1.05, -1.04, 2.15, 0.082),
            (-1.65, -0.76, 2.75, 0.054),
            (-1.95, -0.58, 3.22, 0.038),
        ], "jagged"),

        (331.0, 6, [
            (0.10, 0.02, 2.10, 0.145),
            (0.02, 0.18, 2.95, 0.105),
            (-0.12, 0.28, 3.68, 0.068),
        ], "jagged"),
    ]
    for b_seed, b_sides, b_ctrl, b_cap in arms:
        pts, rads = _sample_polyline(b_ctrl, subdivisions=2)
        _add_twisted_branch(
            bm, uv, col, pts, rads, sides=b_sides, seed=b_seed,
            c_base=c_base, c_tip=c_tip, root_depth=root_depth,
            flute_amp=0.11, flute_lobes=3, twist_turns=0.32, cap_top=b_cap,
        )

    return _finalize_object("pp_dead_tree_desert_1", bm, mat, root_depth), root_depth


# ---------------------------------------------------------------------------
# 4. pp_dead_tree_desert_2 — Leaning Canyon Snag & Fractured Companion Stump
# ---------------------------------------------------------------------------


def build_dead_tree_desert_2(mat: bpy.types.Material) -> tuple[bpy.types.Object, float]:
    root_depth = 1.80
    bm, uv, col = _new_bm()
    c_base = (0.71, 0.67, 0.63)
    c_tip = (0.87, 0.84, 0.79)

    trunk_ctrl = [
        (0.00, 0.00, -root_depth, 0.43),
        (0.00, 0.00, -0.55, 0.44),
        (0.04, 0.00, 0.00, 0.40),
        (0.32, 0.10, 0.92, 0.31),
        (0.76, 0.24, 1.88, 0.24),
        (1.24, 0.36, 2.86, 0.175),
        (1.62, 0.42, 3.68, 0.115),
        (1.86, 0.44, 4.25, 0.058),
    ]
    t_pts, t_rads = _sample_polyline(trunk_ctrl, subdivisions=2)
    _add_twisted_branch(
        bm, uv, col, t_pts, t_rads, sides=9, seed=401.0,
        c_base=c_base, c_tip=c_tip, root_depth=root_depth,
        root_lobes=5, lobe_phase=2.0, flute_amp=0.15, flute_lobes=4,
        twist_turns=0.40, flatten_bottom_z=-root_depth, cap_top="jagged",
    )

    stump_ctrl = [
        (-0.22, -0.14, -root_depth, 0.30),
        (-0.26, -0.16, -0.55, 0.31),
        (-0.34, -0.22, 0.00, 0.28),
        (-0.56, -0.34, 0.68, 0.22),
        (-0.78, -0.44, 1.38, 0.165),
        (-0.88, -0.48, 1.72, 0.120),
    ]
    s_pts, s_rads = _sample_polyline(stump_ctrl, subdivisions=2)
    _add_twisted_branch(
        bm, uv, col, s_pts, s_rads, sides=8, seed=405.0,
        c_base=c_base, c_tip=c_tip, root_depth=root_depth,
        root_lobes=4, lobe_phase=0.6, flute_amp=0.14, flute_lobes=3,
        twist_turns=0.25, flatten_bottom_z=-root_depth, cap_top="jagged",
    )

    for i, ang_deg in enumerate((40.0, 165.0, 285.0)):
        _add_buttress_fin(
            bm, uv, col, math.radians(ang_deg), start_z=0.80, flare_xy=0.58 + 0.06 * i,
            root_depth=root_depth, base_rad=0.24, seed=410.0 + i * 7.0,
            c_base=c_base, c_tip=c_tip,
        )

    limbs = [
        (421.0, 7, [
            (0.68, 0.22, 1.72, 0.175),
            (0.32, 0.96, 2.38, 0.125),
            (-0.18, 1.54, 3.05, 0.082),
            (-0.32, 1.82, 3.68, 0.045),
        ], "jagged"),
        (422.0, 6, [
            (0.08, 1.24, 2.70, 0.080),
            (0.54, 1.72, 3.22, 0.054),
            (0.82, 1.95, 3.62, 0.038),
        ], "taper"),
        (422.5, 5, [
            (-0.10, 1.46, 2.95, 0.062),
            (-0.68, 1.42, 3.38, 0.040),
        ], "jagged"),
        (423.0, 7, [
            (0.95, 0.28, 2.25, 0.155),
            (1.62, -0.36, 2.75, 0.105),
            (2.26, -0.78, 3.24, 0.068),
            (2.58, -0.92, 3.74, 0.042),
        ], "jagged"),
        (424.0, 6, [
            (1.88, -0.54, 2.96, 0.072),
            (2.12, -1.16, 3.38, 0.048),
            (2.22, -1.48, 3.72, 0.036),
        ], "taper"),
        (425.0, 6, [
            (1.38, 0.38, 3.18, 0.105),
            (1.06, -0.25, 3.72, 0.068),
            (0.86, -0.58, 4.10, 0.042),
        ], "jagged"),
        (425.5, 5, [
            (1.56, 0.41, 3.55, 0.074),
            (2.08, 0.86, 3.96, 0.044),
        ], "jagged"),
        (426.0, 6, [
            (-0.62, -0.36, 0.88, 0.115),
            (-1.22, -0.18, 1.28, 0.078),
            (-1.55, 0.04, 1.58, 0.048),
        ], "jagged"),
        (427.0, 6, [
            (0.40, 0.12, 1.15, 0.120),
            (1.02, 0.62, 1.32, 0.078),
        ], "jagged"),
    ]
    for b_seed, b_sides, b_ctrl, b_cap in limbs:
        pts, rads = _sample_polyline(b_ctrl, subdivisions=2)
        _add_twisted_branch(
            bm, uv, col, pts, rads, sides=b_sides, seed=b_seed,
            c_base=c_base, c_tip=c_tip, root_depth=root_depth,
            flute_amp=0.10, flute_lobes=3, twist_turns=0.25, cap_top=b_cap,
        )

    return _finalize_object("pp_dead_tree_desert_2", bm, mat, root_depth), root_depth


# ---------------------------------------------------------------------------
# 5. pp_dead_bush_desert_1 — Arid Desert Tumbleweed / Dry Bramble Tangle
# ---------------------------------------------------------------------------


def build_dead_bush_desert_1(mat: bpy.types.Material) -> tuple[bpy.types.Object, float]:
    """Pure 3-generation interlocking gnarled dry bramble / tumbleweed skeleton (zero blobs)."""
    root_depth = 0.45
    bm, uv, col = _new_bm()
    c_base = (0.66, 0.62, 0.57)
    c_tip = (0.87, 0.83, 0.76)

    # Compact buried woody rootstock (-0.45 m to +0.16 m)
    base_ctrl = [
        (0.0, 0.0, -root_depth, 0.19),
        (0.0, 0.0, -0.18, 0.21),
        (0.0, 0.0, 0.02, 0.19),
        (0.01, -0.01, 0.16, 0.12),
    ]
    pts, rads = _sample_polyline(base_ctrl, subdivisions=2)
    _add_twisted_branch(
        bm, uv, col, pts, rads, sides=7, seed=501.0,
        c_base=c_base, c_tip=c_tip, root_depth=root_depth,
        root_lobes=4, lobe_phase=0.2, flute_amp=0.12, flute_lobes=3,
        twist_turns=0.20, flatten_bottom_z=-root_depth, cap_top="flat",
        uv_v_scale=1.1,
    )

    # Outer dome ring: 10 arching tumbleweed canes curving outward then wrapping back across the dome
    n_outer = 10
    for i in range(n_outer):
        az = (i / n_outer) * math.tau + (hash1(i, 505.0) - 0.5) * 0.24
        dx, dy = math.cos(az), math.sin(az)
        px, py = -dy, dx
        reach = 0.66 + 0.18 * hash1(i, 509.0)
        h_top = 0.80 + 0.28 * hash1(i, 513.0)
        curl = (0.36 if i % 2 == 0 else -0.34) * reach
        r0 = 0.050 + 0.010 * hash1(i, 517.0)

        ctrl = [
            (dx * 0.05, dy * 0.05, 0.06, r0),
            (dx * reach * 0.62 + px * curl * 0.35, dy * reach * 0.62 + py * curl * 0.35, h_top * 0.38, r0 * 0.78),
            (dx * reach + px * curl * 0.90, dy * reach + py * curl * 0.90, h_top * 0.76, r0 * 0.56),
            (dx * reach * 0.62 + px * curl * 1.25, dy * reach * 0.62 + py * curl * 1.25, h_top, max(0.022, r0 * 0.42)),
        ]
        c_pts, c_rads = _sample_polyline(ctrl, subdivisions=2)
        _add_twisted_branch(
            bm, uv, col, c_pts, c_rads, sides=5, seed=520.0 + i * 7.0,
            c_base=c_base, c_tip=c_tip, root_depth=root_depth,
            flute_amp=0.06, flute_lobes=2, twist_turns=0.22, cap_top="jagged",
            uv_v_scale=1.3,
        )

        # Two crisscrossing secondary forks per cane (one outward/up, one weaving inward across the crown)
        for fi, (anchor_idx, f_ang_off, f_len, f_dz) in enumerate((
            (1, 0.78 if i % 2 == 0 else -0.78, 0.42, 0.26),
            (2, -1.15 if i % 2 == 0 else 1.15, 0.38, 0.22),
        )):
            anc = ctrl[anchor_idx]
            f_az = az + f_ang_off
            fx, fy = math.cos(f_az), math.sin(f_az)
            s_ctrl = [
                (anc[0], anc[1], anc[2], anc[3] * 0.82),
                (anc[0] + fx * f_len * 0.55, anc[1] + fy * f_len * 0.55, anc[2] + f_dz * 0.52, anc[3] * 0.62),
                (anc[0] + fx * f_len, anc[1] + fy * f_len, anc[2] + f_dz, 0.019),
            ]
            s_pts, s_rads = _sample_polyline(s_ctrl, subdivisions=1)
            _add_twisted_branch(
                bm, uv, col, s_pts, s_rads, sides=4, seed=550.0 + i * 11.0 + fi * 3.0,
                c_base=c_base, c_tip=c_tip, root_depth=root_depth,
                flute_amp=0.04, flute_lobes=2, twist_turns=0.10, cap_top="taper",
                uv_v_scale=1.4,
            )

    # Inner upright tangled crown stems filling the core organically (no blobs)
    for j in range(5):
        az = (j / 5.0) * math.tau + 0.42
        dx, dy = math.cos(az), math.sin(az)
        px, py = -dy, dx
        h_mid = 0.88 + 0.22 * hash1(j, 581.0)
        ctrl = [
            (dx * 0.04, dy * 0.04, 0.08, 0.046),
            (dx * 0.24 + px * 0.14, dy * 0.24 + py * 0.14, h_mid * 0.48, 0.036),
            (dx * 0.42 - px * 0.10, dy * 0.42 - py * 0.10, h_mid * 0.82, 0.027),
            (dx * 0.26 - px * 0.18, dy * 0.26 - py * 0.18, h_mid, 0.020),
        ]
        c_pts, c_rads = _sample_polyline(ctrl, subdivisions=2)
        _add_twisted_branch(
            bm, uv, col, c_pts, c_rads, sides=5, seed=585.0 + j * 5.0,
            c_base=c_base, c_tip=c_tip, root_depth=root_depth,
            flute_amp=0.05, flute_lobes=2, twist_turns=0.18, cap_top="jagged",
            uv_v_scale=1.3,
        )
        # Short spiky crown fork
        anc = ctrl[1]
        fx, fy = math.cos(az + 1.05), math.sin(az + 1.05)
        t_ctrl = [
            (anc[0], anc[1], anc[2], 0.030),
            (anc[0] + fx * 0.24, anc[1] + fy * 0.24, anc[2] + 0.20, 0.022),
            (anc[0] + fx * 0.40, anc[1] + fy * 0.40, anc[2] + 0.34, 0.018),
        ]
        t_pts, t_rads = _sample_polyline(t_ctrl, subdivisions=1)
        _add_twisted_branch(
            bm, uv, col, t_pts, t_rads, sides=4, seed=595.0 + j * 5.0,
            c_base=c_base, c_tip=c_tip, root_depth=root_depth,
            flute_amp=0.04, flute_lobes=2, twist_turns=0.08, cap_top="taper",
            uv_v_scale=1.4,
        )

    return _finalize_object("pp_dead_bush_desert_1", bm, mat, root_depth), root_depth


# ---------------------------------------------------------------------------
# 6. pp_dead_bush_desert_2 — Sprawling Sun-Bleached Creosote / Dry Sage Skeleton
# ---------------------------------------------------------------------------


def build_dead_bush_desert_2(mat: bpy.types.Material) -> tuple[bpy.types.Object, float]:
    """Open, wide-spreading gnarled desert creosote / dry sage wooden skeleton (zero blobs)."""
    root_depth = 0.45
    bm, uv, col = _new_bm()
    c_base = (0.68, 0.64, 0.59)
    c_tip = (0.88, 0.84, 0.78)

    base_ctrl = [
        (0.0, 0.0, -root_depth, 0.22),
        (0.0, 0.0, -0.16, 0.24),
        (0.0, 0.0, 0.04, 0.21),
        (-0.02, 0.02, 0.18, 0.14),
    ]
    pts, rads = _sample_polyline(base_ctrl, subdivisions=2)
    _add_twisted_branch(
        bm, uv, col, pts, rads, sides=7, seed=601.0,
        c_base=c_base, c_tip=c_tip, root_depth=root_depth,
        root_lobes=5, lobe_phase=0.8, flute_amp=0.14, flute_lobes=3,
        twist_turns=0.25, flatten_bottom_z=-root_depth, cap_top="flat",
        uv_v_scale=1.1,
    )

    stem_specs = [
        (8.0, 0.90, 0.78, 0.058, 611.0),
        (56.0, 0.82, 0.92, 0.055, 612.0),
        (104.0, 0.96, 0.68, 0.060, 613.0),
        (152.0, 0.78, 0.88, 0.054, 614.0),
        (202.0, 0.92, 0.74, 0.058, 615.0),
        (252.0, 0.84, 0.84, 0.055, 616.0),
        (304.0, 0.88, 0.72, 0.056, 617.0),
        (344.0, 0.66, 0.95, 0.052, 618.0),
    ]
    for idx, (az_deg, reach, h_top, r0, s_seed) in enumerate(stem_specs):
        az = math.radians(az_deg)
        dx, dy = math.cos(az), math.sin(az)
        px, py = -dy, dx
        jog = (hash1(s_seed, 2.3) - 0.5) * 0.30

        ctrl = [
            (dx * 0.06, dy * 0.06, 0.06, r0),
            (dx * reach * 0.45 + px * jog * 0.5, dy * reach * 0.45 + py * jog * 0.5, h_top * 0.30, r0 * 0.78),
            (dx * reach * 0.82 + px * jog, dy * reach * 0.82 + py * jog, h_top * 0.68, r0 * 0.56),
            (dx * reach + px * jog * 0.65, dy * reach + py * jog * 0.65, h_top, max(0.022, r0 * 0.40)),
        ]
        c_pts, c_rads = _sample_polyline(ctrl, subdivisions=2)
        _add_twisted_branch(
            bm, uv, col, c_pts, c_rads, sides=5, seed=s_seed,
            c_base=c_base, c_tip=c_tip, root_depth=root_depth,
            flute_amp=0.08, flute_lobes=2, twist_turns=0.22, cap_top="jagged",
            uv_v_scale=1.2,
        )

        # Two irregular woody forks per stem + third high twig fork on alternating stems
        forks = [
            (1, -0.58, 0.36, 0.24),
            (2, 0.54, 0.32, 0.26),
        ]
        if idx % 2 == 0:
            forks.append((1, 0.68, 0.34, 0.30))
        for fi, (anc_i, f_off, f_len, f_dz) in enumerate(forks):
            anc = ctrl[anc_i]
            f_az = az + f_off
            fx, fy = math.cos(f_az), math.sin(f_az)
            f_ctrl = [
                (anc[0], anc[1], anc[2], anc[3] * 0.80),
                (anc[0] + fx * f_len * 0.52, anc[1] + fy * f_len * 0.52, anc[2] + f_dz * 0.48, anc[3] * 0.58),
                (anc[0] + fx * f_len, anc[1] + fy * f_len, anc[2] + f_dz, 0.019),
            ]
            f_pts, f_rads = _sample_polyline(f_ctrl, subdivisions=1)
            _add_twisted_branch(
                bm, uv, col, f_pts, f_rads, sides=4, seed=s_seed + 30.0 + fi * 11.0,
                c_base=c_base, c_tip=c_tip, root_depth=root_depth,
                flute_amp=0.05, flute_lobes=2, twist_turns=0.10, cap_top="jagged",
                uv_v_scale=1.35,
            )

    return _finalize_object("pp_dead_bush_desert_2", bm, mat, root_depth), root_depth


# ---------------------------------------------------------------------------
# 7. pp_dead_bush_alpine — Wind-Blasted Mountain-Top Krummholz Dead Shrub
# ---------------------------------------------------------------------------


def build_dead_bush_alpine(mat: bpy.types.Material) -> tuple[bpy.types.Object, float]:
    """Wind-blasted silver-grey mountain-top krummholz deadwood shrub (zero blobs)."""
    root_depth = 0.45
    bm, uv, col = _new_bm()
    c_base = (0.65, 0.67, 0.71)
    c_tip = (0.87, 0.86, 0.84)

    base_ctrl = [
        (0.0, 0.0, -root_depth, 0.24),
        (0.0, 0.0, -0.18, 0.26),
        (0.02, 0.00, 0.04, 0.23),
        (0.10, 0.02, 0.22, 0.15),
    ]
    pts, rads = _sample_polyline(base_ctrl, subdivisions=2)
    _add_twisted_branch(
        bm, uv, col, pts, rads, sides=7, seed=701.0,
        c_base=c_base, c_tip=c_tip, root_depth=root_depth,
        root_lobes=5, lobe_phase=1.6, flute_amp=0.14, flute_lobes=3,
        twist_turns=0.30, flatten_bottom_z=-root_depth, cap_top="flat",
        uv_v_scale=1.1,
    )

    # 9 wind-swept gnarled krummholz branches hugging the mountain top & sweeping +X
    krumm_specs = [
        (-72.0, 0.62, 0.62, 0.36, 0.064, 711.0),
        (-38.0, 0.76, 0.76, 0.46, 0.068, 712.0),
        (-6.0, 0.84, 0.96, 0.52, 0.072, 713.0),
        (24.0, 0.78, 0.84, 0.46, 0.068, 714.0),
        (58.0, 0.64, 0.68, 0.36, 0.062, 715.0),
        (108.0, 0.56, 0.58, 0.26, 0.058, 716.0),
        (165.0, 0.52, 0.52, 0.20, 0.056, 717.0),
        (222.0, 0.56, 0.56, 0.24, 0.058, 718.0),
        (275.0, 0.60, 0.64, 0.32, 0.060, 719.0),
    ]
    for idx, (az_deg, reach, h_top, wind_x, r0, s_seed) in enumerate(krumm_specs):
        az = math.radians(az_deg)
        dx, dy = math.cos(az), math.sin(az)
        ctrl = [
            (dx * 0.08 + 0.04, dy * 0.08, 0.08, r0),
            (dx * reach * 0.48 + wind_x * 0.34, dy * reach * 0.48, h_top * 0.44, r0 * 0.78),
            (dx * reach * 0.84 + wind_x * 0.76, dy * reach * 0.84, h_top * 0.78, r0 * 0.56),
            (dx * reach + wind_x, dy * reach * 0.92, h_top, max(0.022, r0 * 0.40)),
        ]
        c_pts, c_rads = _sample_polyline(ctrl, subdivisions=2)
        _add_twisted_branch(
            bm, uv, col, c_pts, c_rads, sides=5, seed=s_seed,
            c_base=c_base, c_tip=c_tip, root_depth=root_depth,
            flute_amp=0.09, flute_lobes=2, twist_turns=0.28, cap_top="jagged",
            uv_v_scale=1.2,
        )

        # Two wind-bent secondary deadwood forks per limb
        for fi, (anc_i, f_off, f_len, f_dz) in enumerate((
            (1, 0.52 if idx % 2 == 0 else -0.52, 0.34, 0.24),
            (2, -0.48 if idx % 2 == 0 else 0.48, 0.30, 0.20),
        )):
            anc = ctrl[anc_i]
            f_az = az + f_off
            fx, fy = math.cos(f_az), math.sin(f_az)
            f_ctrl = [
                (anc[0], anc[1], anc[2], anc[3] * 0.82),
                (anc[0] + fx * f_len * 0.52 + 0.10, anc[1] + fy * f_len * 0.52, anc[2] + f_dz * 0.55, anc[3] * 0.58),
                (anc[0] + fx * f_len + 0.22, anc[1] + fy * f_len, anc[2] + f_dz, 0.020),
            ]
            f_pts, f_rads = _sample_polyline(f_ctrl, subdivisions=1)
            _add_twisted_branch(
                bm, uv, col, f_pts, f_rads, sides=4, seed=s_seed + 40.0 + fi * 13.0,
                c_base=c_base, c_tip=c_tip, root_depth=root_depth,
                flute_amp=0.06, flute_lobes=2, twist_turns=0.14, cap_top="jagged",
                uv_v_scale=1.35,
            )

    return _finalize_object("pp_dead_bush_alpine", bm, mat, root_depth), root_depth


# ---------------------------------------------------------------------------
# Materials, glTF export & binary verification
# ---------------------------------------------------------------------------


def _make_opaque_mat(name: str, tex_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0

    tex = nt.nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(tex_path, check_existing=True)
    tex.image = img

    vcol = nt.nodes.new("ShaderNodeVertexColor")
    vcol.layer_name = "Col"

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0

    nt.links.new(tex.outputs["Color"], mix.inputs["A"])
    nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _read_accessor(doc: dict, bin_data: bytes, acc_idx: int) -> list[tuple[float, ...]]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    offset = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 0)
    comp_type = acc["componentType"]
    type_counts = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    n_comp = type_counts[acc["type"]]
    fmt_map = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
    comp_size = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}[comp_type]
    fmt = "<" + fmt_map[comp_type] * n_comp
    step = stride if stride else comp_size * n_comp
    norm = acc.get("normalized", False)
    scale = 1.0 / 255.0 if (norm and comp_type == 5121) else (1.0 / 65535.0 if (norm and comp_type == 5123) else 1.0)
    out = []
    for i in range(acc["count"]):
        vals = struct.unpack_from(fmt, bin_data, offset + i * step)
        if scale != 1.0:
            vals = tuple(v * scale for v in vals)
        out.append(vals)
    return out


def inspect_gltf(path: str, expected_min_y: float) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    bin_path = os.path.join(os.path.dirname(path), doc["buffers"][0]["uri"])
    with open(bin_path, "rb") as f:
        bin_data = f.read()

    mins = [1e9, 1e9, 1e9]
    maxs = [-1e9, -1e9, -1e9]
    max_r = 0.0
    total_tris = 0
    total_verts = 0
    has_c0 = False
    has_c1 = False
    luma_min = 1e9
    luma_max = -1e9
    norm_ok = 0
    norm_tot = 0
    surfaces = []

    for mesh in doc["meshes"]:
        for prim in mesh["primitives"]:
            attrs = prim["attributes"]
            pos = _read_accessor(doc, bin_data, attrs["POSITION"])
            norms = _read_accessor(doc, bin_data, attrs["NORMAL"])
            total_verts += len(pos)
            for p in pos:
                for k in range(3):
                    mins[k] = min(mins[k], p[k])
                    maxs[k] = max(maxs[k], p[k])
                max_r = max(max_r, math.hypot(p[0], p[2]))
            for n in norms:
                nl = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])
                norm_tot += 1
                if 0.98 <= nl <= 1.02:
                    norm_ok += 1

            if "COLOR_0" in attrs:
                has_c0 = True
                cols = _read_accessor(doc, bin_data, attrs["COLOR_0"])
                for c in cols:
                    sr = linear_to_srgb(c[0])
                    sg = linear_to_srgb(c[1])
                    sb = linear_to_srgb(c[2])
                    lum = srgb_luma((sr, sg, sb))
                    luma_min = min(luma_min, lum)
                    luma_max = max(luma_max, lum)
            if "COLOR_1" in attrs:
                has_c1 = True

            if "indices" in prim:
                tris = doc["accessors"][prim["indices"]]["count"] // 3
            else:
                tris = len(pos) // 3
            total_tris += tris
            mat_name = doc["materials"][prim["material"]]["name"]
            surfaces.append({"material": mat_name, "triangles": tris})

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
        normals_ok=f"{norm_ok}/{norm_tot}",
        textures=textures,
    )
    print(
        f"  {stats['id']}: tris={total_tris} above_ground={stats['height_m']}m "
        f"ymin={stats['aabb_min_m'][1]}m r={stats['footprint_radius_m']}m "
        f"srgb_luma={stats['srgb_luma']} normals={stats['normals_ok']} tex={textures}"
    )
    assert has_c0 and not has_c1, f"{path}: COLOR_0={has_c0}, COLOR_1={has_c1}"
    assert 0.50 <= luma_min and luma_max <= 0.90, f"{path}: srgb_luma {stats['srgb_luma']} out of 0.50..0.90"
    assert abs(mins[1] - expected_min_y) <= 0.02, f"{path}: y_min={mins[1]} != {expected_min_y}"
    assert norm_ok == norm_tot, f"{path}: unit normals {norm_ok}/{norm_tot}"
    return stats


def export_asset(obj: bpy.types.Object, asset_id: str, root_depth: float, tex_name: str) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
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
    assert ret == {"FINISHED"}, f"glTF export failed for {asset_id}"

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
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
# EEVEE Previews (lineup, detail, 35-deg slope + translucent Z=0 datum roots)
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
    world = scene.world or bpy.data.worlds.new("DeadwoodPreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.64, 0.78, 0.88, 1.0)
        bg.inputs[1].default_value = 0.84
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
    sun.data.color = (1.0, 0.96, 0.87)
    sun.rotation_euler = tuple(math.radians(a) for a in rot_deg)


def _place_copy(
    src: bpy.types.Object, name: str, loc: tuple[float, float, float], rot_z: float = 0.0
) -> None:
    dup = src.copy()
    dup.data = src.data
    dup.name = name
    dup.location = loc
    dup.rotation_euler = (0.0, 0.0, rot_z)
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)


def render_previews(objs: list[bpy.types.Object]) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for o in objs:
        o.hide_render = True
    g_mat = _flat_mat("_prev_ground_mat", (0.56, 0.49, 0.39, 1.0))
    ref_mat = _flat_mat("_prev_ref_mat", (0.95, 0.34, 0.08, 1.0))

    # 1) pp_deadwood_lineup.png: full orthographic lineup of all 4 trees + 3 bushes + 1.8m post
    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=240.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_prev_ground"
    g.data.materials.append(g_mat)

    xs = (-13.5, -6.8, 0.0, 6.2, 10.4, 13.0, 15.6)
    for i, (o, x) in enumerate(zip(objs, xs)):
        _place_copy(o, f"_prev_line_{i}", (x, 0.0, 0.0), rot_z=0.20 * (i - 2))
    bpy.ops.mesh.primitive_cylinder_add(radius=0.14, depth=1.8, location=(8.5, 0.0, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(ref_mat)
    _add_sun((50.0, 12.0, -32.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 35.0
    cam.data.clip_end = 300.0
    target = Vector((1.2, 0.0, 4.4))
    cam.location = Vector((1.2, -36.0, 7.6))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _render_frame(os.path.join(PREVIEW_DIR, "pp_deadwood_lineup.png"), cam, 1680, 760)

    # 2) pp_deadwood_detail.png: close 3/4 hero shot of alpine & desert trees + foreground dead bushes
    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=180.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_prev_ground"
    g.data.materials.append(g_mat)

    _place_copy(objs[0], "_prev_det_0", (-7.8, 4.6, 0.0), rot_z=0.35)    # alpine bristlecone
    _place_copy(objs[1], "_prev_det_1", (-2.0, 6.8, 0.0), rot_z=-0.25)   # alpine lightning pine
    _place_copy(objs[2], "_prev_det_2", (3.8, 4.4, 0.0), rot_z=0.45)     # desert juniper
    _place_copy(objs[3], "_prev_det_3", (8.8, 2.4, 0.0), rot_z=-0.40)    # desert leaning + stump
    _place_copy(objs[6], "_prev_det_6", (-3.8, -5.0, 0.0), rot_z=0.30)   # alpine krummholz bush
    _place_copy(objs[4], "_prev_det_4", (0.6, -5.4, 0.0), rot_z=0.25)    # desert tumbleweed bush
    _place_copy(objs[5], "_prev_det_5", (5.0, -4.8, 0.0), rot_z=-0.35)   # desert creosote bush
    _add_sun((52.0, 10.0, -30.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 34.0
    cam.data.clip_end = 250.0
    target = Vector((0.6, 0.6, 3.6))
    cam.location = Vector((0.6, -20.5, 4.4))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _render_frame(os.path.join(PREVIEW_DIR, "pp_deadwood_detail.png"), cam, 1520, 860)

    # 3) pp_deadwood_roots.png: 35-deg steep slope test (left) + translucent Z=0 datum plane (right)
    _clear_prev()
    glass_mat = bpy.data.materials.new("_prev_datum_mat")
    gn, gl = glass_mat.node_tree.nodes, glass_mat.node_tree.links
    gn.clear()
    gout = gn.new("ShaderNodeOutputMaterial")
    bsdf = gn.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.35, 0.56, 0.64, 1.0)
    bsdf.inputs["Alpha"].default_value = 0.36
    bsdf.inputs["Roughness"].default_value = 0.96
    gl.new(bsdf.outputs["BSDF"], gout.inputs["Surface"])
    if hasattr(glass_mat, "surface_render_method"):
        glass_mat.surface_render_method = "BLENDED"

    ang35 = math.radians(35.0)
    bpy.ops.mesh.primitive_plane_add(size=28.0, location=(-11.0, 0.0, -0.5))
    slope = bpy.context.active_object
    slope.name = "_prev_slope"
    slope.rotation_euler = (0.0, ang35, 0.0)
    slope.data.materials.append(g_mat)
    slope_xs = (-19.5, -15.5, -11.4, -7.8, -5.0, -3.1, -1.2)
    for i, (o, px) in enumerate(zip(objs, slope_xs)):
        sz = -0.5 - (px - (-11.0)) * math.tan(ang35)
        _place_copy(o, f"_prev_slp_{i}", (px, 0.0, sz), rot_z=0.35 * i)

    bpy.ops.mesh.primitive_plane_add(size=26.0, location=(11.5, 0.0, 0.0))
    datum = bpy.context.active_object
    datum.name = "_prev_datum"
    datum.data.materials.append(glass_mat)
    datum_xs = (2.8, 7.2, 11.4, 15.2, 18.2, 20.4, 22.6)
    for i, (o, px) in enumerate(zip(objs, datum_xs)):
        _place_copy(o, f"_prev_dat_{i}", (px, 0.0, 0.0), rot_z=0.35 * i)

    _add_sun((48.0, 8.0, -26.0))
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 46.0
    cam.data.clip_end = 300.0
    target = Vector((1.5, 0.0, 1.2))
    cam.location = Vector((1.5, -40.0, 4.2))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _render_frame(os.path.join(PREVIEW_DIR, "pp_deadwood_roots.png"), cam, 1680, 760)

    _clear_prev()
    for o in objs:
        o.hide_render = False


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    do_export = "--preview-only" not in argv
    tex_dir = TEX_DIR if do_export else SCRATCH_TEX_DIR

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    alpine_path, desert_path = generate_textures(tex_dir)
    mat_tree_alpine = _make_opaque_mat("Bark_Dead_Alpine", alpine_path)
    mat_tree_desert = _make_opaque_mat("Bark_Dead_Desert", desert_path)
    mat_bush_alpine = _make_opaque_mat("Wood_Dead_Alpine", alpine_path)
    mat_bush_desert = _make_opaque_mat("Wood_Dead_Desert", desert_path)

    specs = [
        ("pp_dead_tree_alpine_1", build_dead_tree_alpine_1, mat_tree_alpine, ALPINE_TEX, "tree_dead"),
        ("pp_dead_tree_alpine_2", build_dead_tree_alpine_2, mat_tree_alpine, ALPINE_TEX, "tree_dead"),
        ("pp_dead_tree_desert_1", build_dead_tree_desert_1, mat_tree_desert, DESERT_TEX, "tree_dead"),
        ("pp_dead_tree_desert_2", build_dead_tree_desert_2, mat_tree_desert, DESERT_TEX, "tree_dead"),
        ("pp_dead_bush_desert_1", build_dead_bush_desert_1, mat_bush_desert, DESERT_TEX, "bush"),
        ("pp_dead_bush_desert_2", build_dead_bush_desert_2, mat_bush_desert, DESERT_TEX, "bush"),
        ("pp_dead_bush_alpine", build_dead_bush_alpine, mat_bush_alpine, ALPINE_TEX, "bush"),
    ]

    objs: list[bpy.types.Object] = []
    depths: list[float] = []
    for aid, fn, mat, _tex, _kind in specs:
        obj, depth = fn(mat)
        objs.append(obj)
        depths.append(depth)

    if do_export:
        print("Exporting glTFs...")
        all_stats = []
        for (aid, _fn, _mat, tex_name, kind), obj, d in zip(specs, objs, depths):
            st = export_asset(obj, aid, d, tex_name)
            st["kind"] = kind
            all_stats.append(st)
        stats_path = os.path.join(ROOT, "target", "pp_deadwood_stats.json")
        os.makedirs(os.path.dirname(stats_path), exist_ok=True)
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump(all_stats, f, indent=2)
            f.write("\n")
        print(f"wrote {stats_path}")

    render_previews(objs)


if __name__ == "__main__":
    main()
