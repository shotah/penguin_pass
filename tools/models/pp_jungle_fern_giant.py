# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized travel-poster giant rainforest tree fern (pp_jungle_fern_giant).

Outputs:
- godot/assets/penguin-pass/models/pp_jungle_fern_giant.gltf (+ .bin)
- tools/models/previews/pp_jungle_fern_giant_turntable.png
- tools/models/previews/pp_jungle_fern_giant_closeup.png

Design spec (docs/courses/jungle-kit.md, docs/art-direction.md, docs/blender-assets.md):
- Tree-fern understory (Cyathea / Dicksonia silhouette), ~2.3 m above ground,
  buried root base at Z = -0.45 m (origin_at_base: false, lift_m: 0.0).
- Bush-scale craftsmanship (~1,650-1,800 tris), smooth-shaded by default with
  selective sharp creases only on outer frond margins & flat buried cap rim.
- Reuses existing read-only shared textures:
    ../textures/jungle_bark.png
    ../textures/jungle_foliage.png
- Continuous smooth COLOR_0 vertex shading (sRGB luma 0.56..0.92, no COLOR_1),
  100% outward-wound single-sided opaque matte surfaces (roughness 0.96, metallic 0.0).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_fern_giant.py"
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

ASSET_ID = "pp_jungle_fern_giant"
ROOT_DEPTH_M = 0.45
BARK_TEX = "jungle_bark.png"
FOLIAGE_TEX = "jungle_foliage.png"


# ---------------------------------------------------------------------------
# Math & color helpers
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


def srgb_luma(rgb: tuple[float, float, float]) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def safe_vcol(
    r: float, g: float, b: float, min_luma: float = 0.575, max_luma: float = 0.91
) -> tuple[float, float, float, float]:
    """Clamp sRGB vertex color so linear glTF COLOR_0 stays rich without black crush."""
    r, g, b = clamp01(r), clamp01(g), clamp01(b)
    lum = srgb_luma((r, g, b))
    if lum < min_luma and lum > 1e-5:
        s = min_luma / lum
        r, g, b = clamp01(r * s), clamp01(g * s), clamp01(b * s)
    elif lum > max_luma:
        s = max_luma / lum
        r, g, b = clamp01(r * s), clamp01(g * s), clamp01(b * s)
    return (r, g, b, 1.0)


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
    smooth: bool = True,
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


# ---------------------------------------------------------------------------
# Geometry builders (100% solid, single-sided, outward-wound, smooth-shaded)
# ---------------------------------------------------------------------------


def _add_caudex_trunk(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    sharp_edges_out: list[bmesh.types.BMEdge],
) -> tuple[Vector, Vector]:
    """Stout fibrous root-matted tree-fern caudex trunk (-0.45 m to +1.18 m).

    Smooth 12-sided organic taper with:
    - Broad fluted mossy root-mat skirt extending solidly down to Z = -0.45 m
      so 35-deg jungle slopes never expose a gap or hollow underside.
    - Subtle organic curve and mossy fibrous surface modulation (no harsh zigzag rings).
    - Slightly widened shaggy crown nest at Z = 1.05..1.16 m where fronds & fiddleheads emerge.
    Returns (crown_center, crown_tangent).
    """
    # Stations: (pos, radius_m, ring_rgb)
    stations: list[tuple[Vector, float, tuple[float, float, float]]] = [
        (Vector((0.00, 0.00, -0.45)), 0.275, (0.58, 0.59, 0.54)),
        (Vector((0.00, 0.00, -0.22)), 0.285, (0.59, 0.60, 0.55)),
        (Vector((0.00, 0.00, -0.02)), 0.260, (0.62, 0.63, 0.56)),
        (Vector((0.01, -0.01, 0.16)), 0.212, (0.68, 0.70, 0.59)),
        (Vector((0.03, -0.01, 0.36)), 0.175, (0.72, 0.73, 0.61)),
        (Vector((0.05, -0.01, 0.56)), 0.156, (0.68, 0.71, 0.59)),
        (Vector((0.07, 0.00, 0.76)), 0.150, (0.71, 0.72, 0.60)),
        (Vector((0.07, 0.01, 0.94)), 0.162, (0.66, 0.68, 0.57)),
        # Fibrous widened crown nest where petioles & fiddleheads seat
        (Vector((0.06, 0.02, 1.08)), 0.176, (0.61, 0.65, 0.54)),
        (Vector((0.06, 0.02, 1.18)), 0.136, (0.58, 0.64, 0.53)),
    ]

    sides = 12
    n_st = len(stations)
    pts = [s[0] for s in stations]
    t0 = (pts[1] - pts[0]).normalized()
    u_ax, v_ax = _frame(t0, ref_hint=Vector((0.0, 1.0, 0.0)))
    prev_t = t0

    sun_dir = Vector((0.38, -0.34, 0.86)).normalized()
    rings: list[list[bmesh.types.BMVert]] = []
    ring_vcols: list[list[tuple[float, float, float, float]]] = []

    for idx, (pt, rad, base_rgb) in enumerate(stations):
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

        # Smooth 5-lobe fibrous root-mat fluting near & below ground; subtle fibrous ridges above
        flute_amp = 0.0
        if pt.z < 0.42:
            if pt.z >= 0.0:
                flute_amp = 0.13 * (1.0 - smoothstep(0.0, 0.42, pt.z))
            else:
                flute_amp = lerp(0.13, 0.09, smoothstep(0.0, -ROOT_DEPTH_M, pt.z))

        ring: list[bmesh.types.BMVert] = []
        vcols: list[tuple[float, float, float, float]] = []
        for si in range(sides):
            ang = (si / sides) * math.tau
            r = rad
            if flute_amp > 1e-4:
                lobe = 0.5 + 0.5 * math.cos(ang * 5.0 + 0.35)
                r *= 1.0 + flute_amp * (lobe * 1.28 - 0.24)
            else:
                # Subtle organic fibrous caudex lumpiness (feels hand-grown, not machine-turned)
                r *= 1.0 + 0.032 * math.sin(ang * 3.0 + idx * 1.05) + 0.020 * math.cos(ang * 5.0 - idx * 0.7)
            rad_dir = (u_ax * math.cos(ang) + v_ax * math.sin(ang)).normalized()
            p = pt + rad_dir * r
            if idx == 0:
                p.z = -ROOT_DEPTH_M
            ring.append(bm.verts.new(p))

            # Directional mossy warm highlight vs cool shade on caudex bark
            sb = clamp01(rad_dir.dot(sun_dir) * 0.5 + 0.5)
            moss_boost = 0.06 * smoothstep(-0.04, 0.48, pt.z) * (1.0 - smoothstep(0.70, 1.12, pt.z))
            # Cool understory shadow tucked beneath the dense crown collar
            crown_ao = 1.0 - 0.10 * smoothstep(0.78, 1.12, pt.z)
            rr = base_rgb[0] * lerp(0.88, 1.09, sb) * crown_ao
            gg = (base_rgb[1] + moss_boost) * lerp(0.90, 1.09, sb) * crown_ao
            bb = base_rgb[2] * lerp(0.92, 1.04, sb) * crown_ao
            if pt.z < 0.16:
                d = smoothstep(0.16, -ROOT_DEPTH_M, pt.z)
                rr = lerp(rr, 0.58, d * 0.65)
                gg = lerp(gg, 0.60, d * 0.65)
                bb = lerp(bb, 0.55, d * 0.65)
            vcols.append(safe_vcol(rr, gg, bb, min_luma=0.575, max_luma=0.84))

        rings.append(ring)
        ring_vcols.append(vcols)

    dist = 0.0
    for idx in range(n_st - 1):
        seg_len = (pts[idx + 1] - pts[idx]).length
        v0 = dist * 0.90
        dist += seg_len
        v1 = dist * 0.90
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
                (ring_vcols[idx][si], ring_vcols[idx][sj], ring_vcols[idx + 1][sj], ring_vcols[idx + 1][si]),
                smooth=True,
            )

    # Closed flat buried bottom cap at Z = -0.45 m with selective sharp rim crease
    cb = bm.verts.new(Vector((pts[0].x, pts[0].y, -ROOT_DEPTH_M)))
    c_bot = safe_vcol(0.58, 0.59, 0.55, min_luma=0.575, max_luma=0.72)
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm,
            (rings[0][sj], rings[0][si], cb),
            Vector((0.0, 0.0, -1.0)),
            0,
            uv_layer,
            col_layer,
            ((si / sides, 0.0), ((si + 1) / sides, 0.0), (0.5, 0.0)),
            (ring_vcols[0][sj], ring_vcols[0][si], c_bot),
            smooth=False,
        )
        e = bm.edges.get((rings[0][si], rings[0][sj]))
        if e is not None:
            sharp_edges_out.append(e)

    # Closed dome top cap inside crown heart
    top_dir = (pts[-1] - pts[-2]).normalized()
    ct = bm.verts.new(pts[-1] + top_dir * 0.04)
    c_top = safe_vcol(0.59, 0.66, 0.55, min_luma=0.575, max_luma=0.76)
    vt = dist * 0.90
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm,
            (rings[-1][si], rings[-1][sj], ct),
            top_dir,
            0,
            uv_layer,
            col_layer,
            ((si / sides, vt), ((si + 1) / sides, vt), (0.5, vt + 0.08)),
            (ring_vcols[-1][si], ring_vcols[-1][sj], c_top),
            smooth=True,
        )

    return Vector((0.06, 0.02, 1.10)), top_dir


def _add_fiddlehead_crosier(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    yaw: float,
    height_m: float,
    out_lean_m: float,
    coil_radius_m: float,
    base_rad_m: float,
    seed: float,
) -> None:
    """Bold, smooth-shaded unfurling spiral fiddlehead crosier rising proudly from the crown heart.

    Thick enough (diameter ~5.5-7.5 cm) to read unmistakably as a tree fern at 800p,
    rising clearly above the crown center in a sunlit warm olive-emerald scroll.
    """
    rad_v = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side_v = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
    up_v = Vector((0.0, 0.0, 1.0))

    # 9 stations: 0..3 proud curved stem, 4..8 tight spiral crosier scroll
    pts: list[Vector] = [
        origin - up_v * 0.08 + rad_v * 0.02,
        origin + up_v * (height_m * 0.30) + rad_v * (out_lean_m * 0.32),
        origin + up_v * (height_m * 0.64) + rad_v * (out_lean_m * 0.70),
        origin + up_v * (height_m * 0.90) + rad_v * (out_lean_m * 0.96),
    ]
    radii: list[float] = [
        base_rad_m * 1.15,
        base_rad_m * 0.96,
        base_rad_m * 0.86,
        base_rad_m * 0.80,
    ]

    coil_ctr = origin + up_v * (height_m * 0.94) + rad_v * (out_lean_m + coil_radius_m * 0.82)
    spiral_angles = [math.radians(a) for a in (145.0, 75.0, 5.0, -70.0, -150.0)]
    for k, ang in enumerate(spiral_angles):
        frac = k / (len(spiral_angles) - 1)
        cr = coil_radius_m * lerp(1.00, 0.44, frac)
        p = coil_ctr + rad_v * (math.cos(ang) * cr) + up_v * (math.sin(ang) * cr)
        p += side_v * (0.010 * math.sin(frac * math.pi + seed))
        pts.append(p)
        radii.append(base_rad_m * lerp(0.78, 0.98, smoothstep(0.3, 1.0, frac)))

    sides = 5
    n_st = len(pts)
    sun_dir = Vector((0.38, -0.34, 0.86)).normalized()
    rings: list[list[bmesh.types.BMVert]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []

    t0 = (pts[1] - pts[0]).normalized()
    u_ax, v_ax = _frame(t0, ref_hint=side_v)
    prev_t = t0

    for idx in range(n_st):
        pt = pts[idx]
        r = radii[idx]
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

        t_frac = idx / (n_st - 1)
        ring: list[bmesh.types.BMVert] = []
        vcols: list[tuple[float, float, float, float]] = []
        for si in range(sides):
            ang = (si / sides) * math.tau
            ndir = (u_ax * math.cos(ang) + v_ax * math.sin(ang)).normalized()
            ring.append(bm.verts.new(pt + ndir * r))
            sb = clamp01(ndir.dot(sun_dir) * 0.5 + 0.5)
            # Warm sunlit olive-emerald bud contrasting cleanly against deeper crown bowl
            lit = clamp01(0.28 + 0.46 * t_frac + 0.26 * sb)
            cr = lerp(0.62, 0.96, lit)
            cg = lerp(0.72, 0.96, lit)
            cb = lerp(0.56, 0.68, lit)
            vcols.append(safe_vcol(cr, cg, cb, min_luma=0.60, max_luma=0.91))
        rings.append(ring)
        ring_cols.append(vcols)

    for idx in range(n_st - 1):
        v0 = lerp(0.32, 0.90, idx / (n_st - 1))
        v1 = lerp(0.32, 0.90, (idx + 1) / (n_st - 1))
        mid = (pts[idx] + pts[idx + 1]) * 0.5
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb, vc, vd = rings[idx][si], rings[idx][sj], rings[idx + 1][sj], rings[idx + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid,
                1,
                uv_layer,
                col_layer,
                ((si / sides, v0), ((si + 1) / sides, v0), ((si + 1) / sides, v1), (si / sides, v1)),
                (ring_cols[idx][si], ring_cols[idx][sj], ring_cols[idx + 1][sj], ring_cols[idx + 1][si]),
                smooth=True,
            )

    bdir = (pts[0] - pts[1]).normalized()
    vb = bm.verts.new(pts[0] + bdir * 0.02)
    cb = ring_cols[0][0]
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm,
            (rings[0][sj], rings[0][si], vb),
            bdir,
            1,
            uv_layer,
            col_layer,
            ((0.3, 0.30), (0.7, 0.30), (0.5, 0.24)),
            (ring_cols[0][sj], ring_cols[0][si], cb),
            smooth=True,
        )

    tdir = (pts[-1] - pts[-2]).normalized()
    vt = bm.verts.new(pts[-1] + tdir * (radii[-1] * 0.85))
    ct = safe_vcol(0.95, 0.96, 0.68, min_luma=0.76, max_luma=0.91)
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm,
            (rings[-1][si], rings[-1][sj], vt),
            tdir,
            1,
            uv_layer,
            col_layer,
            ((0.3, 0.90), (0.7, 0.90), (0.5, 0.95)),
            (ring_cols[-1][si], ring_cols[-1][sj], ct),
            smooth=True,
        )


def _add_tree_fern_frond(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    yaw: float,
    length_m: float,
    rise_m: float,
    droop_m: float,
    max_half_w_m: float,
    tone: float,
    sun_bias: float,
    seed: float,
    roll_rad: float = 0.0,
    sharp_edges_out: list[bmesh.types.BMEdge] | None = None,
) -> None:
    """Graceful smooth-shaded 3D scalloped pinnate tree-fern frond (96 tris).

    Uses a clean 4-vertex gull-wing/chevron solid cross-section across 12 finely
    spaced lengthwise stations + pointed lance tip:
    - Silky-smooth continuous fountain arch (zero elbow kinks at outer droop!).
    - 5 rhythmic, gracefully feathered forward-swept fern pinna lobe pairs
      separated by refined pinnate notches (unmistakably a giant tropical tree fern
      in silhouette & shadow, never blocky zig-zags or smooth palm blades).
    - Selective sharp creases strictly on left/right outer pinna margins so upper
      and lower frond surfaces stay velvety smooth.
    """
    rad = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))

    # 12 finely spaced lengthwise stations -> 5 graceful rhythmic fern pinna lobes + fine tip taper:
    # (t, env_width_factor, is_lobe_peak, forward_sweep_m)
    stations = [
        (0.00, 0.00, False, 0.000),  # 0: petiole seated inside fibrous crown nest
        (0.11, 0.14, False, 0.000),  # 1: upper stipe emerging cleanly from crown
        (0.21, 0.78, True,  0.055),  # 2: pinna lobe 1 (lower broad plume)
        (0.30, 0.50, False, 0.010),  # 3: notch 1
        (0.40, 1.00, True,  0.072),  # 4: pinna lobe 2 (widest lush mid-blade)
        (0.49, 0.60, False, 0.012),  # 5: notch 2
        (0.58, 0.90, True,  0.065),  # 6: pinna lobe 3 (graceful arching plume)
        (0.66, 0.52, False, 0.010),  # 7: notch 3
        (0.75, 0.70, True,  0.050),  # 8: pinna lobe 4 (tapering outer arch)
        (0.82, 0.40, False, 0.008),  # 9: notch 4
        (0.89, 0.44, True,  0.032),  # 10: pinna lobe 5 (slender outer feather)
        (0.95, 0.20, False, 0.010),  # 11: slender tapered pre-tip
    ]
    n_st = len(stations)
    sway_amp = (hash1(seed, 2.3) - 0.5) * 0.10

    def _center_at(t: float) -> Vector:
        # Smooth continuous fountain curve: proud initial lift, sweeping horizontal arc, gentle graceful nod
        s = length_m * (0.03 + 0.97 * (1.14 * t - 0.14 * t * t))
        z = rise_m * math.sin(t * math.pi * 0.58) - droop_m * (t ** 1.95)
        sway = math.sin(t * math.pi) * sway_amp
        return origin + rad * s + side * sway + Vector((0.0, 0.0, z))

    centers = [_center_at(st[0]) for st in stations]
    tip_pt = _center_at(1.0)

    rings: list[list[bmesh.types.BMVert]] = []
    ring_frames: list[tuple[Vector, Vector, Vector]] = []

    for i, (t, w_fac, is_peak, fwd_m) in enumerate(stations):
        if i == 0:
            tang = (centers[1] - centers[0]).normalized()
        elif i == n_st - 1:
            tang = (tip_pt - centers[i - 1]).normalized()
        else:
            tang = (centers[i + 1] - centers[i - 1]).normalized()

        s_vec = Vector((0.0, 0.0, 1.0)).cross(tang)
        s_vec = s_vec.normalized() if s_vec.length > 1e-4 else side
        up_vec = tang.cross(s_vec).normalized()

        if abs(roll_rad) > 1e-4:
            ang_r = roll_rad * smoothstep(0.10, 0.95, t)
            cr, sr = math.cos(ang_r), math.sin(ang_r)
            s_new = (s_vec * cr + up_vec * sr).normalized()
            up_vec = (up_vec * cr - s_vec * sr).normalized()
            s_vec = s_new
        ring_frames.append((tang, s_vec, up_vec))

        # Subtle organic left/right asymmetry so fronds look naturally wind-grown
        asym_l = 1.0 + 0.045 * (hash1(seed + i * 3.1, 7.1) - 0.5)
        asym_r = 1.0 + 0.045 * (hash1(seed + i * 5.7, 9.3) - 0.5)
        pet_hw = lerp(0.034, 0.012, t)
        hw_l = max(pet_hw, max_half_w_m * w_fac * asym_l)
        hw_r = max(pet_hw, max_half_w_m * w_fac * asym_r)

        # Solid sculptural rachis depth tapering cleanly toward fine tip
        th_top = lerp(0.032, 0.010, t)
        th_bot = lerp(0.036, 0.011, t)

        # Gentle open fern V-cup near mid-blade transitioning to soft relaxed outer wing droop
        cup_lift = lerp(0.024, -0.026, smoothstep(0.30, 0.92, t)) * w_fac
        if is_peak:
            cup_lift -= 0.012 * w_fac
        fwd = tang * fwd_m

        c = centers[i]
        # 4-vertex closed chevron cross-section (CCW in (s_vec, up_vec)):
        # 0: top midrib ridge, 1: L outer pinna margin, 2: bottom rachis keel, 3: R outer pinna margin
        pts = [
            c + up_vec * th_top,
            c + s_vec * hw_l + up_vec * cup_lift + fwd,
            c - up_vec * th_bot,
            c - s_vec * hw_r + up_vec * cup_lift + fwd,
        ]
        rings.append([bm.verts.new(p) for p in pts])

    sun_dir = Vector((0.38, -0.34, 0.86)).normalized()
    us = (0.50, 0.10, 0.50, 0.90)

    def _frond_vcol(t: float, k: int, tang: Vector, s_vec: Vector, up_vec: Vector) -> tuple[float, float, float, float]:
        if k == 0:
            n_est = up_vec
        elif k == 1:
            n_est = (up_vec * 0.72 + s_vec * 0.69).normalized()
        elif k == 2:
            n_est = -up_vec
        else:
            n_est = (up_vec * 0.72 - s_vec * 0.69).normalized()

        sb = clamp01(n_est.dot(sun_dir) * 0.5 + 0.5)
        nz = clamp01(n_est.z * 0.5 + 0.5)
        if k == 2:
            # Cool deep-jade understory underside keel (#24543D feel)
            lit = clamp01(0.06 + 0.16 * t + 0.14 * sb)
        else:
            # Sunlit #6BA346 midrib & crown arch shading cleanly into mid rainforest emerald
            ridge_boost = 0.08 if k == 0 else -0.03
            lit = clamp01(0.18 + 0.36 * t + 0.24 * sb + 0.16 * nz + ridge_boost + sun_bias)
        lit = smoothstep(0.04, 0.96, lit)
        r = lerp(0.50, 0.92, lit) * tone
        g = lerp(0.66, 0.97, lit) * tone
        b = lerp(0.75, 0.81, lit) * tone
        return safe_vcol(r, g, b, min_luma=0.57, max_luma=0.91)

    ring_cols = [
        tuple(_frond_vcol(stations[i][0], k, *ring_frames[i]) for k in range(4))
        for i in range(n_st)
    ]

    for i in range(n_st - 1):
        v0 = lerp(0.16, 0.87, stations[i][0])
        v1 = lerp(0.16, 0.87, stations[i + 1][0])
        tang_mid = (centers[i + 1] - centers[i]).normalized()
        for k in range(4):
            kn = (k + 1) % 4
            va, vb, vc, vd = rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]
            edge_ccw = (vb.co - va.co) + (vc.co - vd.co)
            out_n = tang_mid.cross(edge_ccw)
            if out_n.length_squared < 1e-10:
                out_n = (va.co + vb.co + vc.co + vd.co) * 0.25 - (centers[i] + centers[i + 1]) * 0.5
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                out_n,
                1,
                uv_layer,
                col_layer,
                ((us[k], v0), (us[kn], v0), (us[kn], v1), (us[k], v1)),
                (ring_cols[i][k], ring_cols[i][kn], ring_cols[i + 1][kn], ring_cols[i + 1][k]),
                smooth=True,
            )
        # Selective sharp crease strictly on left/right outer pinna edges (k=1, k=3)
        if sharp_edges_out is not None:
            for mk in (1, 3):
                e = bm.edges.get((rings[i][mk], rings[i + 1][mk]))
                if e is not None:
                    sharp_edges_out.append(e)

    # Closed base cap tucked solidly inside fibrous crown nest
    bdir = (centers[0] - centers[1]).normalized()
    bctr = bm.verts.new(centers[0] + bdir * 0.04)
    cb = safe_vcol(0.54 * tone, 0.68 * tone, 0.70 * tone, 0.57, 0.76)
    for k in range(4):
        kn = (k + 1) % 4
        _add_face_outward(
            bm,
            (rings[0][kn], rings[0][k], bctr),
            bdir,
            1,
            uv_layer,
            col_layer,
            ((us[kn], 0.16), (us[k], 0.16), (0.50, 0.12)),
            (ring_cols[0][kn], ring_cols[0][k], cb),
            smooth=True,
        )

    # Crisp closed lance tip pyramid
    v_tip = bm.verts.new(tip_pt)
    c_tip = safe_vcol(0.86 * tone, 0.94 * tone, 0.78 * tone, 0.64, 0.91)
    tang_end = (tip_pt - centers[-1]).normalized()
    v_last = lerp(0.16, 0.87, stations[-1][0])
    for k in range(4):
        kn = (k + 1) % 4
        va, vb = rings[-1][k], rings[-1][kn]
        out_n = tang_end.cross(vb.co - va.co)
        if out_n.length_squared < 1e-10:
            out_n = (va.co + vb.co + tip_pt) / 3.0 - centers[-1]
        _add_face_outward(
            bm,
            (va, vb, v_tip),
            out_n,
            1,
            uv_layer,
            col_layer,
            ((us[k], v_last), (us[kn], v_last), (0.50, 0.95)),
            (ring_cols[-1][k], ring_cols[-1][kn], c_tip),
            smooth=True,
        )


def build_jungle_fern_giant(bark_mat, leaf_mat) -> bpy.types.Object:
    """Build pp_jungle_fern_giant: ~2.3 m giant rainforest tree fern, buried -0.45 m."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")
    sharp_edges: list[bmesh.types.BMEdge] = []

    # 1) Stout fibrous caudex trunk plunging to exact Z = -0.45 m
    crown_ctr, _crown_dir = _add_caudex_trunk(bm, uv, col, sharp_edges)

    # 2) Three bold unfurling spiral fiddlehead crosiers rising visibly out of the crown bowl
    crosier_specs = [
        # (yaw_deg, height_m, out_lean_m, coil_r_m, base_rad_m, seed)
        (18.0,  0.74, 0.17, 0.094, 0.032, 31.0),
        (142.0, 0.63, 0.15, 0.084, 0.029, 47.0),
        (264.0, 0.54, 0.13, 0.074, 0.027, 63.0),
    ]
    for yaw_deg, h_m, lean_m, coil_r, brad, seed in crosier_specs:
        _add_fiddlehead_crosier(
            bm,
            uv,
            col,
            origin=crown_ctr + Vector((0.0, 0.0, 0.02)),
            yaw=math.radians(yaw_deg),
            height_m=h_m,
            out_lean_m=lean_m,
            coil_radius_m=coil_r,
            base_rad_m=brad,
            seed=seed,
        )

    # 3) Three layered radial tiers of gracefully arched, scalloped pinnate fronds (13 fronds total):
    #    - Lower drooping skirt tier (5 fronds): wide sweeping umbrella overhang framing trunk
    #    - Main hero fountain tier (5 fronds): soaring rainforest canopy arches to ~2.18-2.28 m
    #    - Upper emerging crown tier (3 tall open plumes): reaching ~2.30-2.34 m around fiddleheads
    # Tuple: (yaw_deg, z_off, length_m, rise_m, droop_m, half_w_m, tone, sun_bias, roll_deg, seed)
    lower_tier = [
        (8.0,   -0.06, 1.56, 0.72, 0.80, 0.34, 0.89, -0.07,  7.0, 101.0),
        (80.0,  -0.05, 1.50, 0.68, 0.76, 0.33, 0.87, -0.09, -6.0, 113.0),
        (152.0, -0.06, 1.58, 0.74, 0.82, 0.35, 0.90, -0.06,  8.0, 127.0),
        (224.0, -0.05, 1.52, 0.70, 0.78, 0.33, 0.88, -0.08, -7.0, 139.0),
        (296.0, -0.06, 1.54, 0.71, 0.79, 0.34, 0.89, -0.07,  6.0, 151.0),
    ]
    main_tier = [
        (44.0,  -0.01, 1.62, 1.24, 0.76, 0.36, 1.00,  0.04, -5.0, 211.0),
        (116.0,  0.00, 1.66, 1.30, 0.80, 0.37, 1.02,  0.06,  6.0, 223.0),
        (188.0, -0.01, 1.58, 1.22, 0.74, 0.35, 0.98,  0.03, -6.0, 239.0),
        (260.0,  0.00, 1.64, 1.28, 0.78, 0.36, 1.01,  0.05,  5.0, 251.0),
        (332.0, -0.01, 1.60, 1.25, 0.76, 0.36, 1.00,  0.04, -4.0, 263.0),
    ]
    inner_tier = [
        (76.0,   0.04, 1.18, 1.44, 0.44, 0.28, 1.05,  0.10,  4.0, 311.0),
        (198.0,  0.04, 1.14, 1.40, 0.40, 0.27, 1.04,  0.09, -5.0, 323.0),
        (316.0,  0.04, 1.16, 1.42, 0.42, 0.28, 1.05,  0.10,  5.0, 337.0),
    ]

    for yaw_deg, z_off, length_m, rise_m, droop_m, hw_m, tone, sbias, roll_deg, seed in (
        lower_tier + main_tier + inner_tier
    ):
        yaw = math.radians(yaw_deg)
        rad_dir = Vector((math.cos(yaw), math.sin(yaw), 0.0))
        orig = crown_ctr + rad_dir * 0.03 + Vector((0.0, 0.0, z_off))
        _add_tree_fern_frond(
            bm,
            uv,
            col,
            origin=orig,
            yaw=yaw,
            length_m=length_m,
            rise_m=rise_m,
            droop_m=droop_m,
            max_half_w_m=hw_m,
            tone=tone,
            sun_bias=sbias,
            seed=seed,
            roll_rad=math.radians(roll_deg),
            sharp_edges_out=sharp_edges,
        )

    valid_sharp = list({e for e in sharp_edges if e is not None and e.is_valid})
    if valid_sharp:
        bmesh.ops.split_edges(bm, edges=valid_sharp)

    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY")
    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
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


# ---------------------------------------------------------------------------
# Materials, glTF Export & Self-Check Verification
# ---------------------------------------------------------------------------


def _make_opaque_mat(name: str, tex_path: str) -> bpy.types.Material:
    assert os.path.isfile(tex_path), f"Missing required shared texture: {tex_path}"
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

    node = doc["nodes"][0]
    for k in ("translation", "rotation", "scale", "matrix"):
        assert k not in node, f"{path}: non-identity node transform key {k}={node[k]}"

    mins, maxs = [math.inf] * 3, [-math.inf] * 3
    max_r, total_tris, total_verts = 0.0, 0, 0
    surfaces, out_ok, out_tot = [], 0, 0
    has_c0, has_c1 = False, False
    luma_min, luma_max = 1.0, 0.0
    lin_min, lin_max = 1.0, 0.0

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
                lr, lg, lb = vals[0] / div, vals[1] / div, vals[2] / div
                ll = srgb_luma((lr, lg, lb))
                lin_min, lin_max = min(lin_min, ll), max(lin_max, ll)
                sr, sg, sb = lr ** (1.0 / 2.2), lg ** (1.0 / 2.2), lb ** (1.0 / 2.2)
                lum = srgb_luma((sr, sg, sb))
                luma_min, luma_max = min(luma_min, lum), max(luma_max, lum)
        tris = len(idx) // 3
        total_tris += tris
        mat = doc["materials"][prim["material"]]
        surfaces.append(dict(material=mat["name"], triangles=tris))

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    textures = [img.get("uri", "") for img in doc.get("images", [])]
    stats = dict(
        id=ASSET_ID,
        triangles=total_tris,
        vertices=total_verts,
        surfaces=surfaces,
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_max_m=[round(v, 3) for v in maxs],
        aabb_size_m=size,
        height_m=round(maxs[1], 3),
        total_height_m=size[1],
        footprint_radius_m=round(max_r, 3),
        srgb_luma=[round(luma_min, 3), round(luma_max, 3)],
        linear_luma=[round(lin_min, 3), round(lin_max, 3)],
        has_c0=has_c0,
        has_c1=has_c1,
        normals_ok=f"{out_ok}/{out_tot}",
        textures=textures,
    )
    print(
        f"  {stats['id']}: tris={total_tris} verts={total_verts} "
        f"above_ground={stats['height_m']}m ymin={stats['aabb_min_m'][1]}m "
        f"total_h={stats['total_height_m']}m r={stats['footprint_radius_m']}m "
        f"aabb_min={stats['aabb_min_m']} aabb_size={stats['aabb_size_m']} "
        f"srgb_luma={stats['srgb_luma']} lin_luma={stats['linear_luma']} "
        f"normals={stats['normals_ok']} textures={textures} mats={surfaces}"
    )
    assert has_c0 and not has_c1, f"{path}: COLOR_0={has_c0}, COLOR_1={has_c1}"
    assert 0.55 <= luma_min and luma_max <= 0.96, f"{path}: srgb_luma {stats['srgb_luma']} outside 0.55..0.96"
    assert abs(mins[1] - expected_min_y) <= 0.015, f"{path}: y_min={mins[1]} != {expected_min_y}"
    assert out_ok == out_tot, f"{path}: outward normals {out_ok}/{out_tot}"
    for uri in textures:
        assert uri in (f"../textures/{BARK_TEX}", f"../textures/{FOLIAGE_TEX}"), f"unexpected texture uri: {uri}"
    return stats


def export_asset(obj: bpy.types.Object) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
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
    assert ret == {"FINISHED"}, f"glTF export failed for {ASSET_ID}"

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
    return inspect_gltf(path, expected_min_y=-ROOT_DEPTH_M)


# ---------------------------------------------------------------------------
# EEVEE Previews (turntable + pp_fern scale contrast + 35-deg slope + closeup)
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
    world = scene.world or bpy.data.worlds.new("JungleFernPreviewWorld")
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


def _load_reference_pp_fern() -> bpy.types.Object | None:
    """Import existing pp_fern.gltf read-only for scale contrast in preview renders."""
    fern_path = os.path.join(MODELS_DIR, "pp_fern.gltf")
    if not os.path.isfile(fern_path):
        return None
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=fern_path)
    added = [ob for ob in bpy.data.objects if ob not in before]
    mesh_objs = [ob for ob in added if ob.type == "MESH"]
    for ob in added:
        ob.hide_render = True
    if not mesh_objs:
        return None
    ref_obj = mesh_objs[0]
    ref_obj.name = "_ref_pp_fern"
    for mat in ref_obj.data.materials:
        if mat and mat.node_tree:
            for node in mat.node_tree.nodes:
                if node.type == "BSDF_PRINCIPLED":
                    node.inputs["Roughness"].default_value = 0.96
                    node.inputs["Metallic"].default_value = 0.0
                    if "Specular IOR Level" in node.inputs:
                        node.inputs["Specular IOR Level"].default_value = 0.0
    return ref_obj


def render_previews(fern_obj: bpy.types.Object) -> tuple[str, str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    fern_obj.hide_render = True
    ref_small_fern = _load_reference_pp_fern()

    g_mat = _flat_mat("_prev_ground_mat", (0.44, 0.48, 0.34, 1.0))
    ref_mat = _flat_mat("_prev_ref_mat", (0.95, 0.34, 0.08, 1.0))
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

    ang35 = math.radians(35.0)
    turntable_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_turntable.png")
    closeup_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_closeup.png")

    # 1) Turntable: 3 azimuths on flat ground + 1.8m rider pole + pp_fern scale contrast + 35-deg slope panel
    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-2.4, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_prev_ground"
    g.scale = (14.4, 12.0, 1.0)
    g.data.materials.append(g_mat)

    for idx, (x, rz) in enumerate(((-6.4, 0.25), (-1.4, 2.35), (2.6, 4.45))):
        _place_copy(fern_obj, f"_prev_turn_{idx}", (x, 0.0, 0.0), rot_z=rz)

    bpy.ops.mesh.primitive_cylinder_add(radius=0.07, depth=1.8, location=(-4.35, 0.0, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(ref_mat)
    if ref_small_fern is not None:
        _place_copy(ref_small_fern, "_prev_ref_fern", (-3.60, 0.0, 0.0), rot_z=0.35)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(6.7, 0.0, -0.06))
    slp = bpy.context.active_object
    slp.name = "_prev_slope"
    slp.scale = (3.4, 2.8, 0.12)
    slp.rotation_euler = (0.0, ang35, 0.0)
    slp.data.materials.append(glass_mat)
    _place_copy(fern_obj, "_prev_turn_slope", (6.7, 0.0, 0.0), rot_z=0.60)

    _add_sun((48.0, 14.0, -32.0))
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 18.2
    cam.data.clip_end = 150.0
    target = Vector((0.2, 0.0, 1.05))
    cam.location = Vector((0.2, -20.0, 4.2))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _render_frame(turntable_path, cam, 1800, 820)

    # 2) Hero closeup: slightly elevated 3/4 view showing crown crosiers, scalloped pinnae, caudex & slope check
    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-2.4, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_prev_ground"
    g.scale = (9.2, 12.0, 1.0)
    g.data.materials.append(g_mat)

    _place_copy(fern_obj, "_prev_close_a", (-2.3, 0.0, 0.0), rot_z=0.45)
    if ref_small_fern is not None:
        _place_copy(ref_small_fern, "_prev_close_fern", (-0.55, -0.35, 0.0), rot_z=0.20)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.06, depth=1.8, location=(0.25, 0.10, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(ref_mat)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(2.7, 0.0, -0.06))
    slp = bpy.context.active_object
    slp.name = "_prev_slope"
    slp.scale = (3.4, 2.8, 0.12)
    slp.rotation_euler = (0.0, ang35, 0.0)
    slp.data.materials.append(glass_mat)
    _place_copy(fern_obj, "_prev_close_b", (2.7, 0.0, 0.0), rot_z=2.65)

    _add_sun((50.0, 14.0, -28.0))
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 42.0
    cam.data.clip_end = 150.0
    target = Vector((0.20, 0.0, 1.05))
    cam.location = Vector((0.20, -9.2, 3.65))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _render_frame(closeup_path, cam, 1500, 920)

    return turntable_path, closeup_path


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------


def main() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bark_path = os.path.join(TEX_DIR, BARK_TEX)
    fol_path = os.path.join(TEX_DIR, FOLIAGE_TEX)
    bark_mat = _make_opaque_mat("Bark_Jungle_Fern", bark_path)
    leaf_mat = _make_opaque_mat("Foliage_Jungle_Fern", fol_path)

    fern_obj = build_jungle_fern_giant(bark_mat, leaf_mat)
    stats = export_asset(fern_obj)
    turntable_path, closeup_path = render_previews(fern_obj)
    print(f"DONE {ASSET_ID}: {json.dumps(stats)}")
    print(f"PREVIEWS: {turntable_path}, {closeup_path}")


if __name__ == "__main__":
    main()
