# SPDX-License-Identifier: CC0-1.0
"""Final pass: dark coastal spruce roadside hero (`pp_spruce_1`).

Second/final pass from `docs/courses/fjord-kit.md`:
- Dense dark crown mass with overlapping drooping boughs and sprays
- Primary + secondary boughs, solid opaque sprays (zero alpha cards)
- Short broken deadwood limbs
- Bark furrow relief on the fluted bole
- Sunlit crown vs shaded underside COLOR_0
- Buried root buttresses with a closed bottom cap at Z = -2.20 m
- 35 deg slope preview of the buried roots

Authors shared 512x512 maps `bark_spruce_coastal.png` and
`foliage_spruce_coastal.png`. Smooth-shaded opaque geometry.

Run (export glTF + textures + final previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_spruce_1.py"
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

ASSET_ID = "pp_spruce_1"
BARK_TEX = "bark_spruce_coastal.png"
FOLIAGE_TEX = "foliage_spruce_coastal.png"
TEX_SIZE = 512

HEIGHT_M = 12.40
ROOT_DEPTH_M = 2.20
FOOTPRINT_X_M = 5.20
FOOTPRINT_Y_M = 4.80
TRI_MIN = 2300
TRI_MAX = 3200
SEED = 1701
GOLDEN_ANGLE = 2.399963229728653

# Inland is +X. Sea wind comes from -X and flags the crown inland.


# ---------------------------------------------------------------------------
# Math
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


def linear_to_srgb(c: float) -> float:
    c = clamp01(c)
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * (c ** (1.0 / 2.4)) - 0.055


def safe_vcol(
    r: float, g: float, b: float, min_luma: float = 0.56, max_luma: float = 0.86
) -> tuple[float, float, float, float]:
    r, g, b = clamp01(r), clamp01(g), clamp01(b)
    lum = srgb_luma((r, g, b))
    if lum < min_luma and lum > 1e-5:
        s = min_luma / lum
        r, g, b = clamp01(r * s), clamp01(g * s), clamp01(b * s)
    elif lum > max_luma:
        s = max_luma / lum
        r, g, b = clamp01(r * s), clamp01(g * s), clamp01(b * s)
    # Keep every channel at or above the COLOR_0 sRGB floor after luma clamp.
    # Linear COLOR_0 >= 0.27 needs sRGB channels around 0.57, not 0.55.
    r, g, b = max(r, 0.57), max(g, 0.57), max(b, 0.57)
    lum = srgb_luma((r, g, b))
    if lum > max_luma:
        s = max_luma / lum
        r, g, b = clamp01(r * s), clamp01(g * s), clamp01(b * s)
        r, g, b = max(r, 0.57), max(g, 0.57), max(b, 0.57)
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
    return acc / max(norm, 1e-6)


def _write_png_atomic(path: str, rgb: np.ndarray) -> tuple[float, float]:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w, _ = rgb.shape
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    lmin, lmax = float(luma.min()), float(luma.max())
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[..., :3] = np.clip(rgb, 0.0, 1.0)
    tmp_path = path + f".{os.getpid()}.tmp.png"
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
    """Finish the shared coastal spruce bark and foliage maps."""
    bark_path = os.path.join(out_dir, BARK_TEX)
    fol_path = os.path.join(out_dir, FOLIAGE_TEX)
    n = TEX_SIZE

    # Cool salt-weathered coastal spruce bark with readable vertical furrows.
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)
    warp = (_fbm_grid(n, 3, 2, 2, seed=1711) - 0.5) * 0.11
    uw = np.mod(uu + warp, 1.0)
    plates = _fbm_grid(n, 6, 2, 3, seed=1701)
    ridges = _fbm_grid(n, 9, 2, 2, seed=1712)
    furrow = np.clip(1.0 - np.abs(ridges - 0.5) * 2.85, 0.0, 1.0)
    crack = np.abs(_fbm_grid(n, 11, 3, 2, seed=1702) - 0.5) * 2.0
    weather = _fbm_grid(n, 3, 5, 2, seed=1703)
    salt = np.clip((_fbm_grid(n, 5, 4, 2, seed=1704) - 0.55) * 2.6, 0.0, 1.0)
    t = np.clip(
        0.34 * plates + 0.38 * (1.0 - furrow) + 0.16 * (1.0 - crack) + 0.12 * weather,
        0.0,
        1.0,
    )
    groove = np.array([0.21, 0.20, 0.19], dtype=np.float32)  # luma ~0.20, above 0.18
    mid = np.array([0.37, 0.34, 0.31], dtype=np.float32)
    ridge = np.array([0.56, 0.51, 0.44], dtype=np.float32)
    salt_c = np.array([0.50, 0.52, 0.51], dtype=np.float32)
    bark = np.where(
        t[..., None] < 0.42,
        groove + (mid - groove) * (t[..., None] / 0.42),
        mid + (ridge - mid) * ((t[..., None] - 0.42) / 0.58),
    )
    bark = bark * (1.0 - 0.18 * salt[..., None]) + salt_c * (0.18 * salt[..., None])
    bark = np.clip(bark, 0.0, 1.0)
    bmin, bmax = _write_png_atomic(bark_path, bark)
    if not (0.18 <= bmin and bmax <= 0.88):
        raise RuntimeError(f"{BARK_TEX} luma [{bmin:.3f}..{bmax:.3f}] outside 0.18..0.88")

    # Dark coastal spruce foliage around draft hex #1E3D32, lifted so COLOR_0 can shade.
    macro = _fbm_grid(n, 4, 6, 2, seed=1801)
    needle = _fbm_grid(n, 18, 4, 2, seed=1802)
    spray = _fbm_grid(n, 3, 11, 2, seed=1803)
    hang = _fbm_grid(n, 4, 8, 2, seed=1804)
    v_grad = vv
    tone = np.clip(
        0.14
        + 0.30 * v_grad
        + (macro - 0.5) * 0.28
        + (needle - 0.5) * 0.20
        + (spray - 0.5) * 0.16
        + (hang - 0.5) * 0.12,
        0.0,
        1.0,
    )
    deep = np.array([0.14, 0.25, 0.22], dtype=np.float32)  # lifted #1E3D32, luma floor safe
    mid_g = np.array([0.18, 0.32, 0.27], dtype=np.float32)
    sun = np.array([0.27, 0.41, 0.31], dtype=np.float32)
    foliage = np.where(
        tone[..., None] < 0.50,
        deep + (mid_g - deep) * (tone[..., None] * 2.0),
        mid_g + (sun - mid_g) * ((tone[..., None] - 0.50) * 2.0),
    )
    foliage = np.clip(foliage, 0.0, 1.0)
    fmin, fmax = _write_png_atomic(fol_path, foliage)
    if not (0.18 <= fmin and fmax <= 0.88):
        raise RuntimeError(f"{FOLIAGE_TEX} luma [{fmin:.3f}..{fmax:.3f}] outside 0.18..0.88")
    return bark_path, fol_path


# ---------------------------------------------------------------------------
# Geometry helpers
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
    smooth: bool = True,
) -> bmesh.types.BMFace:
    vl, ul, cl = list(verts), list(uvs), list(cols)
    e1, e2 = vl[1].co - vl[0].co, vl[2].co - vl[0].co
    if e1.cross(e2).dot(expected_out) < 0.0:
        vl.reverse()
        ul.reverse()
        cl.reverse()
    face = bm.faces.new(vl)
    face.material_index = mat_idx
    face.smooth = smooth
    for loop, uv, col in zip(face.loops, ul, cl):
        loop[uv_layer].uv = uv
        loop[col_layer] = col
    return face


def trunk_spine(t: float) -> Vector:
    """Wind-braced coastal spruce bole. Sea wind from -X flags the crown inland."""
    t = clamp01(t)
    brace = -0.22 * math.sin(t * math.pi * 0.88)
    flag = 1.72 * (t ** 1.12)
    x = brace + flag + 0.12 * math.sin(t * math.pi * 1.38)
    y = 0.16 * math.sin(t * math.pi * 1.22) - 0.07 * (t ** 1.10)
    return Vector((x, y, HEIGHT_M * t))


CROWN_T0 = 0.17
CROWN_T1 = 0.985


def crown_u(t: float) -> float:
    return clamp01((t - CROWN_T0) / (CROWN_T1 - CROWN_T0))


def crown_center(t: float) -> Vector:
    """Wind-flagged crown axis, matching the closed spruce mass."""
    u = crown_u(t)
    center = trunk_spine(clamp01(t))
    return center + Vector((0.38 * (u ** 1.05), 0.04 * math.sin(u * 5.2), 0.0))


def crown_radius(t: float) -> float:
    """Fuller lower third, then a continuous taper to the tip."""
    u = crown_u(t)
    if u < 0.22:
        radius = lerp(2.00, 2.36, u / 0.22)
    else:
        radius = lerp(2.36, 0.22, ((u - 0.22) / 0.78) ** 0.78)
    return radius


def _bark_vcol(z_m: float, t: float, furrow: float = 0.0) -> tuple[float, float, float, float]:
    """Bark COLOR_0: collar AO, furrow shade, still above the sRGB floor."""
    groove = lerp(1.0, 0.90, clamp01(furrow))
    if z_m < 0.0:
        d = clamp01(-z_m / ROOT_DEPTH_M)
        base = lerp(0.72, 0.60, smoothstep(0.0, 1.0, d)) * groove
        return safe_vcol(base * 0.97, base * 0.99, base * 1.03, min_luma=0.58)
    ground = lerp(0.68, 0.82, smoothstep(0.0, 1.4, z_m))
    canopy = lerp(0.86, 0.74, smoothstep(2.0, 4.6, z_m))
    v = ground * canopy * lerp(1.0, 0.95, t) * groove
    return safe_vcol(v * 0.97, v * 0.99, v * 1.02, min_luma=0.58)


def _foliage_vcol(
    z_m: float,
    radial_u: float,
    underside: bool,
    sun_u: float = 0.5,
) -> tuple[float, float, float, float]:
    """Sunlit crown vs cool shaded underside. COLOR_0 stays >= 0.55 sRGB."""
    height_u = clamp01(z_m / HEIGHT_M)
    sun = clamp01(sun_u)
    if underside:
        v = lerp(0.60, 0.68, height_u) * lerp(0.95, 1.0, radial_u) * lerp(0.97, 1.02, sun)
        return safe_vcol(v * 0.95, v * 1.00, v * 1.05, min_luma=0.58, max_luma=0.74)
    v = lerp(0.74, 0.88, height_u) * lerp(0.92, 1.0, radial_u) * lerp(0.94, 1.08, sun)
    return safe_vcol(v * 0.98, v * 1.02, v * 0.96, min_luma=0.59, max_luma=0.86)


def _sun_u(pos: Vector, center: Vector) -> float:
    """Cheap sun-side weight: +X inland / camera-left fill plus height."""
    dx = pos.x - center.x
    return clamp01(0.50 + 0.38 * dx / 2.4 + 0.12 * clamp01(pos.z / HEIGHT_M))


def _add_tube(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    points: list[Vector],
    radii: list[float],
    sides: int,
    seed: float,
    mat_idx: int = 0,
    root_lobes: int = 0,
    lobe_phase: float = 0.0,
    flatten_bottom_z: float | None = None,
    cap_bottom: bool = True,
    cap_top: bool = True,
    uv_v_scale: float = 0.48,
    color_fn=None,
    furrow_n: int = 0,
    furrow_amp: float = 0.0,
) -> None:
    rings: list[list[bmesh.types.BMVert]] = []
    ring_furrow: list[list[float]] = []
    t0 = (points[1] - points[0]).normalized()
    u_ax, v_ax = _frame(t0)
    prev_t = t0

    for idx, (pt, rad) in enumerate(zip(points, radii)):
        if idx == 0:
            tang = (points[1] - pt).normalized()
        elif idx == len(points) - 1:
            tang = (pt - points[idx - 1]).normalized()
        else:
            tang = (points[idx + 1] - points[idx - 1]).normalized()
        if idx > 0:
            rot_q = prev_t.rotation_difference(tang)
            u_ax = (rot_q @ u_ax).normalized()
            v_ax = tang.cross(u_ax).normalized()
            prev_t = tang

        flare, flute_amp = 1.0, 0.0
        if root_lobes > 0:
            if pt.z >= 0.0:
                collar = 1.0 - smoothstep(0.0, 1.70, pt.z)
                flare, flute_amp = 1.0 + 0.20 * collar, 0.24 * collar
            else:
                deep = smoothstep(0.0, -ROOT_DEPTH_M, pt.z)
                flare, flute_amp = lerp(1.20, 1.08, deep), lerp(0.24, 0.12, deep)

        ring = []
        furrows = []
        for si in range(sides):
            ang = (si / sides) * math.tau
            r = rad * flare
            furrow = 0.0
            if root_lobes > 0 and flute_amp > 1e-4:
                lobe = 0.5 + 0.5 * math.cos(ang * root_lobes + lobe_phase)
                r *= 1.0 + flute_amp * (lobe * 1.40 - 0.32)
            if furrow_n > 0 and furrow_amp > 1e-4 and mat_idx == 0:
                wave = (
                    0.58 * (0.5 + 0.5 * math.cos(ang * furrow_n + lobe_phase * 0.7))
                    + 0.42 * (0.5 + 0.5 * math.cos(ang * (furrow_n + 5) + 1.7 + idx * 0.11))
                )
                furrow = 1.0 - wave
                taper = 1.0 - 0.42 * clamp01(max(pt.z, 0.0) / HEIGHT_M)
                r *= 1.0 + furrow_amp * taper * (wave * 1.22 - 0.48)
            elif mat_idx == 0 and pt.z > 0.2:
                flute = 1.0 + 0.07 * math.cos(ang * 8.0 + lobe_phase) * (
                    1.0 - 0.50 * clamp01(pt.z / HEIGHT_M)
                )
                r *= flute
            r *= 0.982 + 0.034 * math.sin(ang * 2.0 + idx * 0.85 + seed)
            p = pt + u_ax * (math.cos(ang) * r) + v_ax * (math.sin(ang) * r)
            if flatten_bottom_z is not None and idx == 0:
                p.z = flatten_bottom_z
            ring.append(bm.verts.new(p))
            furrows.append(furrow)
        rings.append(ring)
        ring_furrow.append(furrows)

    dist = 0.0
    n_segs = max(len(rings) - 1, 1)
    for idx in range(n_segs):
        v0 = dist * uv_v_scale
        dist += (points[idx + 1] - points[idx]).length
        v1 = dist * uv_v_scale
        mid = (points[idx] + points[idx + 1]) * 0.5
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb, vc, vd = rings[idx][si], rings[idx][sj], rings[idx + 1][sj], rings[idx + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            f0 = 0.5 * (ring_furrow[idx][si] + ring_furrow[idx][sj])
            f1 = 0.5 * (ring_furrow[idx + 1][si] + ring_furrow[idx + 1][sj])
            if color_fn is None:
                c0 = _bark_vcol(points[idx].z, idx / n_segs, f0)
                c1 = _bark_vcol(points[idx + 1].z, (idx + 1) / n_segs, f1)
            else:
                c0 = color_fn(points[idx].z, idx / n_segs)
                c1 = color_fn(points[idx + 1].z, (idx + 1) / n_segs)
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid,
                mat_idx,
                uv_layer,
                col_layer,
                ((si / sides, v0), ((si + 1) / sides, v0), ((si + 1) / sides, v1), (si / sides, v1)),
                (c0, c0, c1, c1),
                smooth=True,
            )

    if cap_bottom:
        sdir = (points[1] - points[0]).normalized()
        bout = Vector((0.0, 0.0, -1.0)) if flatten_bottom_z is not None else -sdir
        cz = flatten_bottom_z if flatten_bottom_z is not None else points[0].z
        bctr = Vector((points[0].x, points[0].y, cz))
        if flatten_bottom_z is None:
            bctr -= sdir * (radii[0] * 0.22)
        cb = bm.verts.new(bctr)
        c_b = _bark_vcol(cz, 0.0) if color_fn is None else color_fn(cz, 0.0)
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm,
                (rings[0][sj], rings[0][si], cb),
                bout,
                mat_idx,
                uv_layer,
                col_layer,
                ((si / sides, 0.0), ((si + 1) / sides, 0.0), (0.5, 0.08)),
                (c_b, c_b, c_b),
                smooth=False,
            )

    if cap_top:
        edir = (points[-1] - points[-2]).normalized()
        ct = bm.verts.new(points[-1] + edir * (radii[-1] * 0.38))
        c_t = _bark_vcol(points[-1].z, 1.0) if color_fn is None else color_fn(points[-1].z, 1.0)
        vt = dist * uv_v_scale
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm,
                (rings[-1][si], rings[-1][sj], ct),
                edir,
                mat_idx,
                uv_layer,
                col_layer,
                ((si / sides, vt), ((si + 1) / sides, vt), (0.5, vt + 0.10)),
                (c_t, c_t, c_t),
                smooth=True,
            )


def _add_root_buttresses(bm, uv_layer, col_layer, base_r: float, lobe_phase: float) -> None:
    n_roots = 6
    for ri in range(n_roots):
        ang = (ri / n_roots) * math.tau + lobe_phase + (hash1(SEED + ri * 7.3, 4.1) - 0.5) * 0.18
        dir_xy = Vector((math.cos(ang), math.sin(ang), 0.0))
        reach = base_r * lerp(1.62, 2.04, hash1(SEED + ri * 11.7, 5.9))
        top_z = lerp(0.78, 1.12, hash1(SEED + ri * 13.1, 6.3))
        bot_reach = reach * lerp(0.80, 0.92, hash1(SEED + ri * 17.9, 7.1))
        pts = [
            dir_xy * bot_reach + Vector((0.0, 0.0, -ROOT_DEPTH_M)),
            dir_xy * (reach * 0.96) + Vector((0.0, 0.0, -ROOT_DEPTH_M * 0.52)),
            dir_xy * reach + Vector((0.0, 0.0, 0.02)),
            dir_xy * (reach * 0.52) + Vector((0.0, 0.0, top_z * 0.52)),
            dir_xy * (base_r * 0.22) + Vector((0.0, 0.0, top_z)),
        ]
        r_collar = base_r * lerp(0.44, 0.54, hash1(SEED + ri * 19.3, 8.7))
        rads = [r_collar * 0.82, r_collar * 0.98, r_collar * 1.04, r_collar * 0.78, r_collar * 0.42]
        _add_tube(
            bm,
            uv_layer,
            col_layer,
            points=pts,
            radii=rads,
            sides=6,
            seed=SEED + 53.0 * (ri + 1),
            flatten_bottom_z=-ROOT_DEPTH_M,
            cap_bottom=True,
            cap_top=True,
            furrow_n=5,
            furrow_amp=0.08,
        )


def _wind_length(yaw: float, base_len: float) -> float:
    proj = math.cos(yaw)  # +X inland / leeward
    if proj >= 0.0:
        return base_len * (1.0 + 0.32 * proj + 0.08 * proj * proj)
    return base_len * max(0.50, 1.0 + 0.46 * proj)


def _bough_points(origin: Vector, yaw: float, length: float, droop: float, seed: float) -> tuple[list[Vector], list[float]]:
    dir_h = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
    sway = (hash1(seed, 2.2) - 0.5) * 0.22
    pts = [
        origin - dir_h * 0.08,
        origin + dir_h * (length * 0.28) + side * (sway * 0.20) + Vector((0.0, 0.0, -droop * 0.16)),
        origin + dir_h * (length * 0.62) + side * sway + Vector((0.0, 0.0, -droop * 0.56)),
        origin + dir_h * length + side * (sway * 0.55) + Vector((0.0, 0.0, -droop)),
    ]
    for p in pts:
        p.z = max(0.55, p.z)
    r0 = 0.058 + 0.038 * (1.0 - origin.z / HEIGHT_M)
    rads = [r0, r0 * 0.78, r0 * 0.56, max(0.028, r0 * 0.38)]
    return pts, rads


def _add_dead_stub(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    yaw: float,
    length: float,
    r0: float,
    seed: float,
) -> None:
    """Short broken dead limb: kinked shaft and a snapped, splintered tip."""
    sides = 5
    dir_h = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    kink = (0.62 + 0.28 * hash1(seed, 1.7)) * (1.0 if hash1(seed, 2.1) > 0.5 else -1.0)
    snap = 0.22 + 0.18 * hash1(seed, 3.4)
    d0 = (dir_h + Vector((0.0, 0.0, -0.18))).normalized()
    yaw1 = yaw + kink
    d1 = (Vector((math.cos(yaw1), math.sin(yaw1), 0.0)) + Vector((0.0, 0.0, -0.08))).normalized()
    yaw2 = yaw1 - kink * 0.85
    d2 = (Vector((math.cos(yaw2), math.sin(yaw2), 0.0)) + Vector((0.0, 0.0, -snap))).normalized()
    p0 = origin - dir_h * (r0 * 0.45)
    p1 = origin + d0 * (length * 0.46)
    p2 = p1 + d1 * (length * 0.32)
    p3 = p2 + d2 * (length * 0.22)
    pts = [p0, p1, p2, p3]
    rads = [r0, r0 * 0.70, max(0.040, r0 * 0.46), max(0.028, r0 * 0.28)]
    for p in pts:
        p.z = max(0.38, p.z)

    def stub_col(z_m: float, t: float) -> tuple[float, float, float, float]:
        v = lerp(0.68, 0.82, t) * lerp(0.96, 1.0, clamp01(z_m / 3.0))
        return safe_vcol(v * 0.99, v * 0.97, v * 0.94, min_luma=0.57)

    _add_tube(
        bm,
        uv_layer,
        col_layer,
        points=pts,
        radii=rads,
        sides=sides,
        seed=seed,
        cap_bottom=True,
        cap_top=True,
        color_fn=stub_col,
        furrow_n=4,
        furrow_amp=0.08,
    )

    # Broken tip: a short offset stub so the limb does not end as a clean dowel.
    tip_yaw = yaw2 + (0.70 if hash1(seed, 4.8) > 0.5 else -0.70)
    tip_dir = Vector((math.cos(tip_yaw), math.sin(tip_yaw), -0.42)).normalized()
    tip_end = p3 + tip_dir * 0.09
    tip_end.z = max(0.36, tip_end.z)
    _add_tube(
        bm,
        uv_layer,
        col_layer,
        points=[p3, tip_end],
        radii=[max(0.024, r0 * 0.26), max(0.016, r0 * 0.14)],
        sides=4,
        seed=seed + 7.0,
        cap_bottom=False,
        cap_top=True,
        color_fn=stub_col,
    )


def _add_spruce_spray(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    yaw: float,
    length: float,
    droop: float,
    half_w: float,
    thick: float,
    seed: float,
) -> None:
    """Closed opaque drooping spruce spray along a bough."""
    fwd = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
    n_pts = 6
    stations = (0.10, 0.52, 1.00)
    rings_top: list[list[bmesh.types.BMVert]] = []
    rings_bot: list[list[bmesh.types.BMVert]] = []
    centers: list[Vector] = []

    for si, s in enumerate(stations):
        width = half_w * lerp(0.58, 1.16, s) * (0.88 + 0.22 * hash1(seed + si, 3.1))
        drop = droop * (s ** 1.18)
        lift = thick * lerp(1.22, 0.58, s)
        center = origin + fwd * (length * s) + Vector((0.0, 0.0, -drop))
        center.z = max(0.58, center.z)
        centers.append(center)
        top_ring = []
        bot_ring = []
        for i in range(n_pts):
            a = (i / n_pts) * math.tau
            lobe = 1.0 + 0.20 * math.cos(a * 3.0 + seed) + 0.08 * math.sin(a * 2.0 + si)
            px = math.cos(a) * width * lobe
            pz_top = math.sin(a) * thick * 0.30 + lift * (0.58 + 0.42 * max(0.0, math.sin(a)))
            pz_bot = -thick * (0.78 + 0.24 * abs(math.cos(a)))
            top_ring.append(bm.verts.new(center + side * px + Vector((0.0, 0.0, pz_top))))
            bot_ring.append(bm.verts.new(center + side * px * 0.90 + Vector((0.0, 0.0, pz_bot))))
        rings_top.append(top_ring)
        rings_bot.append(bot_ring)

    def uv_for(si: int, i: int) -> tuple[float, float]:
        return (i / n_pts, stations[si])

    for si in range(len(stations) - 1):
        for i in range(n_pts):
            j = (i + 1) % n_pts
            va, vb = rings_top[si][i], rings_top[si][j]
            vc, vd = rings_top[si + 1][j], rings_top[si + 1][i]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            mid = (centers[si] + centers[si + 1]) * 0.5
            out = Vector((fc.x - mid.x, fc.y - mid.y, 0.45))
            sun = _sun_u(fc, mid)
            c0 = _foliage_vcol(va.co.z, stations[si], False, sun)
            c1 = _foliage_vcol(vc.co.z, stations[si + 1], False, sun)
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                out,
                1,
                uv_layer,
                col_layer,
                (uv_for(si, i), uv_for(si, j), uv_for(si + 1, j), uv_for(si + 1, i)),
                (c0, c0, c1, c1),
                smooth=True,
            )

    for si in range(len(stations) - 1):
        for i in range(n_pts):
            j = (i + 1) % n_pts
            va, vb = rings_bot[si][j], rings_bot[si][i]
            vc, vd = rings_bot[si + 1][i], rings_bot[si + 1][j]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            mid = (centers[si] + centers[si + 1]) * 0.5
            out = Vector((fc.x - mid.x, fc.y - mid.y, -0.55))
            sun = _sun_u(fc, mid) * 0.45
            c0 = _foliage_vcol(va.co.z, stations[si], True, sun)
            c1 = _foliage_vcol(vc.co.z, stations[si + 1], True, sun)
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                out,
                1,
                uv_layer,
                col_layer,
                (uv_for(si, j), uv_for(si, i), uv_for(si + 1, i), uv_for(si + 1, j)),
                (c0, c0, c1, c1),
                smooth=True,
            )

    last = len(stations) - 1
    for i in range(n_pts):
        j = (i + 1) % n_pts
        va, vb = rings_top[last][i], rings_top[last][j]
        vc, vd = rings_bot[last][j], rings_bot[last][i]
        fc = (va.co + vb.co + vc.co + vd.co) * 0.25
        out = fc - centers[last]
        sun = _sun_u(fc, centers[last])
        c_t = _foliage_vcol(va.co.z, 1.0, False, sun)
        c_b = _foliage_vcol(vd.co.z, 1.0, True, sun * 0.4)
        _add_face_outward(
            bm,
            (va, vb, vc, vd),
            out,
            1,
            uv_layer,
            col_layer,
            (uv_for(last, i), uv_for(last, j), (j / n_pts, 1.0), (i / n_pts, 1.0)),
            (c_t, c_t, c_b, c_b),
            smooth=True,
        )

    inner_c = bm.verts.new(centers[0] - fwd * (length * 0.06))
    sun0 = _sun_u(centers[0], origin)
    c_in = _foliage_vcol(centers[0].z, 0.1, False, sun0)
    for i in range(n_pts):
        j = (i + 1) % n_pts
        _add_face_outward(
            bm,
            (rings_top[0][j], rings_top[0][i], inner_c),
            (centers[0] - origin) + Vector((0.0, 0.0, 0.3)),
            1,
            uv_layer,
            col_layer,
            (uv_for(0, j), uv_for(0, i), (0.5, 0.0)),
            (c_in, c_in, c_in),
            smooth=True,
        )
        c_u = _foliage_vcol(centers[0].z, 0.1, True, sun0 * 0.4)
        _add_face_outward(
            bm,
            (rings_bot[0][i], rings_bot[0][j], inner_c),
            (centers[0] - origin) + Vector((0.0, 0.0, -0.3)),
            1,
            uv_layer,
            col_layer,
            (uv_for(0, i), uv_for(0, j), (0.5, 0.0)),
            (c_u, c_u, c_u),
            smooth=True,
        )


def _add_crown_core(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
) -> None:
    """Closed irregular crown mass so the bole stays hidden and the silhouette reads at distance."""
    n_rings = 16
    sides = 12
    rings: list[list[bmesh.types.BMVert]] = []
    centers: list[Vector] = []
    for ri in range(n_rings):
        u = ri / (n_rings - 1)
        t = lerp(CROWN_T0, CROWN_T1, u ** 0.98)
        center = crown_center(t)
        radius = crown_radius(t) * (0.98 + 0.04 * math.sin(ri * 1.7 + 0.4))
        ring = []
        for si in range(sides):
            a = (si / sides) * math.tau + u * 0.42
            proj = math.cos(a)
            if proj >= 0.0:
                wind_r = radius * (1.0 + 0.32 * proj)
            else:
                wind_r = radius * max(0.70, 1.0 + 0.28 * proj)
            is_lobe = (si % 2) == 0
            lobe = (1.04 if is_lobe else 0.93) + 0.04 * hash1(SEED + ri * 11.0 + si * 3.7, 2.8)
            wind_r *= lobe
            droop = (0.26 if is_lobe else 0.14) * radius * (0.70 + 0.30 * (1.0 - u))
            p = Vector((
                center.x + math.cos(a) * wind_r,
                center.y + math.sin(a) * wind_r * 0.90,
                max(0.78, center.z - droop),
            ))
            ring.append(bm.verts.new(p))
        rings.append(ring)
        centers.append(center)

    for ri in range(n_rings - 1):
        u0 = ri / (n_rings - 1)
        u1 = (ri + 1) / (n_rings - 1)
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb = rings[ri][si], rings[ri][sj]
            vc, vd = rings[ri + 1][sj], rings[ri + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            mid = (centers[ri] + centers[ri + 1]) * 0.5
            out = Vector((fc.x - mid.x, fc.y - mid.y, 0.18))
            sun = _sun_u(fc, mid)
            under = fc.z < mid.z - 0.04
            c0 = _foliage_vcol(va.co.z, 0.45 + 0.4 * u0, under, sun)
            c1 = _foliage_vcol(vd.co.z, 0.45 + 0.4 * u1, under, sun)
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                out,
                1,
                uv_layer,
                col_layer,
                ((si / sides, u0), (sj / sides, u0), (sj / sides, u1), (si / sides, u1)),
                (c0, c0, c1, c1),
                smooth=True,
            )

    bot_c = bm.verts.new(Vector((centers[0].x, centers[0].y, max(0.68, centers[0].z - 0.22))))
    c_bot = _foliage_vcol(bot_c.co.z, 0.2, True, 0.35)
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm,
            (rings[0][sj], rings[0][si], bot_c),
            Vector((0.0, 0.0, -1.0)),
            1,
            uv_layer,
            col_layer,
            ((sj / sides, 0.08), (si / sides, 0.08), (0.5, 0.02)),
            (c_bot, c_bot, c_bot),
            smooth=True,
        )

    tip = crown_center(0.99)
    apex = bm.verts.new(Vector((tip.x + 0.08, tip.y, HEIGHT_M)))
    c_tip = _foliage_vcol(HEIGHT_M, 1.0, False, 0.9)
    for si in range(sides):
        sj = (si + 1) % sides
        fc = (rings[-1][si].co + rings[-1][sj].co + apex.co) / 3.0
        _add_face_outward(
            bm,
            (rings[-1][si], rings[-1][sj], apex),
            Vector((fc.x - tip.x, fc.y - tip.y, 0.45)),
            1,
            uv_layer,
            col_layer,
            ((si / sides, 0.96), (sj / sides, 0.96), (0.5, 1.0)),
            (c_tip, c_tip, c_tip),
            smooth=True,
        )


def _add_bole_clump(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    yaw: float,
    radius: float,
    thick: float,
    seed: float,
) -> None:
    """Closed opaque foliage cushion hugging the bole so the crown stays dense."""
    fwd = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
    up = Vector((0.0, 0.0, 1.0))
    n = 6
    center = origin + fwd * (radius * 0.28)
    ring_top = []
    ring_bot = []
    for i in range(n):
        a = (i / n) * math.tau + seed * 0.15
        wobble = 0.86 + 0.22 * hash1(seed + i * 3.1, 2.4)
        px = math.cos(a) * radius * wobble
        py = math.sin(a) * radius * 0.78 * wobble
        ring_top.append(bm.verts.new(center + side * px + fwd * py + up * (thick * 0.55)))
        ring_bot.append(bm.verts.new(center + side * px * 0.92 + fwd * py * 0.92 - up * (thick * 0.70)))
    top_c = bm.verts.new(center + up * (thick * 0.72))
    bot_c = bm.verts.new(center - up * (thick * 0.82))
    sun = _sun_u(center, origin)
    c_top = _foliage_vcol(center.z + thick * 0.4, 0.55, False, sun)
    c_bot = _foliage_vcol(center.z - thick * 0.4, 0.45, True, sun * 0.4)
    for i in range(n):
        j = (i + 1) % n
        fc = (ring_top[i].co + ring_top[j].co + top_c.co) / 3.0
        _add_face_outward(
            bm, (ring_top[i], ring_top[j], top_c), fc - center + up * 0.2, 1, uv_layer, col_layer,
            ((i / n, 0.55), (j / n, 0.55), (0.5, 0.82)), (c_top, c_top, c_top), True,
        )
        fc2 = (ring_bot[j].co + ring_bot[i].co + bot_c.co) / 3.0
        _add_face_outward(
            bm, (ring_bot[j], ring_bot[i], bot_c), fc2 - center - up * 0.2, 1, uv_layer, col_layer,
            ((j / n, 0.35), (i / n, 0.35), (0.5, 0.12)), (c_bot, c_bot, c_bot), True,
        )
        fc3 = (ring_top[i].co + ring_top[j].co + ring_bot[j].co + ring_bot[i].co) * 0.25
        out = Vector((fc3.x - center.x, fc3.y - center.y, 0.05))
        _add_face_outward(
            bm, (ring_top[i], ring_top[j], ring_bot[j], ring_bot[i]), out, 1, uv_layer, col_layer,
            ((i / n, 0.55), (j / n, 0.55), (j / n, 0.35), (i / n, 0.35)),
            (c_top, c_top, c_bot, c_bot), True,
        )


def _add_secondary_spray(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    yaw: float,
    length: float,
    droop: float,
    half_w: float,
    thick: float,
    seed: float,
) -> None:
    """Compact hanging secondary spruce spray (opaque, ~20 tris after triangulate)."""
    fwd = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
    up = Vector((0.0, 0.0, 1.0))
    profile = (
        (0.00, 0.58),
        (-1.00, 0.02),
        (-0.42, -0.48),
        (0.42, -0.48),
        (1.00, 0.02),
    )
    p_root = origin.copy()
    p_mid = origin + fwd * (length * 0.42) + up * (-droop * 0.28)
    p_tip = origin + fwd * length + up * (-droop)
    p_mid.z = max(0.52, p_mid.z)
    p_tip.z = max(0.48, p_tip.z)
    v_root = bm.verts.new(p_root)
    v_tip = bm.verts.new(p_tip)
    ring = []
    for sx, sz in profile:
        ring.append(bm.verts.new(p_mid + side * (sx * half_w) + up * (sz * thick)))

    n = 5
    sun = _sun_u(p_mid, origin)
    c_root_up = _foliage_vcol(p_root.z, 0.22, False, sun)
    c_root_un = _foliage_vcol(p_root.z, 0.18, True, sun * 0.4)
    c_tip_up = _foliage_vcol(p_tip.z, 0.96, False, min(1.0, sun + 0.12))
    for i in range(n):
        j = (i + 1) % n
        is_un = i in (2, 3) or j in (2, 3)
        c_r = c_root_un if is_un else c_root_up
        c_i = _foliage_vcol(ring[i].co.z, 0.55, i in (2, 3), sun)
        c_j = _foliage_vcol(ring[j].co.z, 0.55, j in (2, 3), sun)
        fc = (v_root.co + ring[i].co + ring[j].co) / 3.0
        _add_face_outward(
            bm,
            (v_root, ring[j], ring[i]),
            fc - p_root,
            1,
            uv_layer,
            col_layer,
            ((0.5, 0.12), ((j) / n, 0.48), (i / n, 0.48)),
            (c_r, c_j, c_i),
            smooth=True,
        )
        fc2 = (ring[i].co + ring[j].co + v_tip.co) / 3.0
        _add_face_outward(
            bm,
            (ring[i], ring[j], v_tip),
            fc2 - p_mid,
            1,
            uv_layer,
            col_layer,
            ((i / n, 0.48), (j / n, 0.48), (0.5, 0.96)),
            (c_i, c_j, c_tip_up),
            smooth=True,
        )


def _add_spruce_bell(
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
    droop_m: float,
    wind: tuple[float, float],
    is_apex: bool,
    seed: float,
) -> None:
    """Closed overlapping spruce bell: dense, drooping, wind-flagged, opaque."""
    n_pts = n_lobes * 2
    wind_len = math.hypot(wind[0], wind[1])
    wx = wind[0] / wind_len if wind_len > 1e-6 else 0.0
    wy = wind[1] / wind_len if wind_len > 1e-6 else 0.0
    angles: list[float] = []
    scales: list[float] = []
    droops: list[float] = []
    for i in range(n_pts):
        is_lobe = (i % 2) == 0
        a = yaw_offset + (i / n_pts) * math.tau
        a += (hash1(seed + i * 5.7, 1.4) - 0.5) * 0.16
        angles.append(a)
        proj = math.cos(a) * wx + math.sin(a) * wy
        if proj >= 0.0:
            wind_mul = 1.0 + wind_len * (0.62 * proj + 0.08 * proj * proj)
        else:
            wind_mul = max(0.50, 1.0 + wind_len * 0.78 * proj)
        if is_lobe:
            scales.append((0.90 + 0.20 * hash1(seed + i * 9.1, 2.2)) * wind_mul)
            droops.append(1.05 + 0.26 * hash1(seed + i * 7.3, 3.1))
        else:
            # Spruce hems droop; lifted notches read as alpine pine zigzags.
            scales.append(0.86 * (0.94 + 0.10 * hash1(seed + i * 9.1, 4.0)) * lerp(1.0, wind_mul, 0.82))
            droops.append(0.62 + 0.16 * hash1(seed + i * 7.3, 4.6))

    lee_mid = Vector((wind[0] * r_mid * 0.30, wind[1] * r_mid * 0.30, 0.0))
    lee_rim = Vector((wind[0] * r_rim * 0.38, wind[1] * r_rim * 0.38, 0.0))
    c_mid = center_mid + lee_mid
    c_rim = center_rim + lee_rim

    ring_top: list[bmesh.types.BMVert] = []
    ring_mid: list[bmesh.types.BMVert] = []
    ring_rim: list[bmesh.types.BMVert] = []
    apex_v = None
    if is_apex:
        apex_v = bm.verts.new(Vector((center_top.x, center_top.y, HEIGHT_M)))
    else:
        for i in range(n_pts):
            a = angles[i]
            rt = r_top * (1.0 if (i % 2) == 0 else 0.92)
            ring_top.append(
                bm.verts.new(Vector((center_top.x + math.cos(a) * rt, center_top.y + math.sin(a) * rt * 0.94, center_top.z)))
            )

    tilt_x = (hash1(seed, 19.7) - 0.5) * 0.10 + wind[0] * 0.12
    tilt_y = (hash1(seed, 23.1) - 0.5) * 0.08 + wind[1] * 0.10

    for i in range(n_pts):
        a = angles[i]
        rm = r_mid * lerp(1.0, scales[i], 0.68)
        dx_m, dy_m = math.cos(a) * rm, math.sin(a) * rm * 0.94
        zm = c_mid.z + dx_m * tilt_x + dy_m * tilt_y - droop_m * 0.32 * max(droops[i], 0.0)
        ring_mid.append(bm.verts.new(Vector((c_mid.x + dx_m, c_mid.y + dy_m, max(0.82, zm)))))
        rr = r_rim * scales[i]
        dx_r, dy_r = math.cos(a) * rr, math.sin(a) * rr * 0.94
        zr = c_rim.z + dx_r * tilt_x + dy_r * tilt_y - droop_m * droops[i]
        ring_rim.append(bm.verts.new(Vector((c_rim.x + dx_r, c_rim.y + dy_r, max(0.72, zr)))))

    under = bm.verts.new(Vector((c_rim.x, c_rim.y, max(0.66, c_rim.z + droop_m * 0.16))))

    for i in range(n_pts):
        j = (i + 1) % n_pts
        u0, u1 = i / n_pts, (i + 1) / n_pts
        if is_apex and apex_v is not None:
            fc = (apex_v.co + ring_mid[i].co + ring_mid[j].co) / 3.0
            out = Vector((fc.x - c_mid.x, fc.y - c_mid.y, 0.45))
            sun = _sun_u(fc, c_mid)
            ct = _foliage_vcol(HEIGHT_M, 1.0, False, min(1.0, sun + 0.18))
            cm_i = _foliage_vcol(ring_mid[i].co.z, 0.55, False, sun)
            cm_j = _foliage_vcol(ring_mid[j].co.z, 0.55, False, sun)
            _add_face_outward(
                bm, (ring_mid[i], ring_mid[j], apex_v), out, 1, uv_layer, col_layer,
                ((u0, 0.55), (u1, 0.55), ((u0 + u1) * 0.5, 0.98)), (cm_i, cm_j, ct), True,
            )
        else:
            va, vb, vc, vd = ring_mid[i], ring_mid[j], ring_top[j], ring_top[i]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            out = Vector((fc.x - c_mid.x, fc.y - c_mid.y, 0.40))
            sun = _sun_u(fc, c_mid)
            cols = (
                _foliage_vcol(va.co.z, 0.55, False, sun),
                _foliage_vcol(vb.co.z, 0.55, False, sun),
                _foliage_vcol(vc.co.z, 0.18, False, sun),
                _foliage_vcol(vd.co.z, 0.18, False, sun),
            )
            _add_face_outward(
                bm, (va, vb, vc, vd), out, 1, uv_layer, col_layer,
                ((u0, 0.52), (u1, 0.52), (u1, 0.18), (u0, 0.18)), cols, True,
            )

        va, vb, vc, vd = ring_rim[i], ring_rim[j], ring_mid[j], ring_mid[i]
        fc = (va.co + vb.co + vc.co + vd.co) * 0.25
        out = Vector((fc.x - c_rim.x, fc.y - c_rim.y, 0.50))
        sun = _sun_u(fc, c_rim)
        cols = (
            _foliage_vcol(va.co.z, 0.96, False, sun),
            _foliage_vcol(vb.co.z, 0.96, False, sun),
            _foliage_vcol(vc.co.z, 0.55, False, sun),
            _foliage_vcol(vd.co.z, 0.55, False, sun),
        )
        _add_face_outward(
            bm, (va, vb, vc, vd), out, 1, uv_layer, col_layer,
            ((u0, 0.96), (u1, 0.96), (u1, 0.52), (u0, 0.52)), cols, True,
        )

        sun_u = _sun_u(ring_rim[i].co, c_rim) * 0.40
        c_u_i = _foliage_vcol(ring_rim[i].co.z, 0.85, True, sun_u)
        c_u_j = _foliage_vcol(ring_rim[j].co.z, 0.85, True, sun_u)
        c_in = _foliage_vcol(under.co.z, 0.12, True, 0.25)
        _add_face_outward(
            bm, (ring_rim[j], ring_rim[i], under), Vector((0.0, 0.0, -1.0)), 1, uv_layer, col_layer,
            ((u1, 0.70), (u0, 0.70), ((u0 + u1) * 0.5, 0.12)), (c_u_j, c_u_i, c_in), True,
        )


def _reverse_inverted_shells(bm: bmesh.types.BMesh) -> None:
    """Flip any closed island whose signed volume is negative."""
    bm.faces.ensure_lookup_table()
    bm.verts.ensure_lookup_table()
    seen: set[int] = set()
    for start in bm.faces:
        if start.index in seen:
            continue
        stack = [start]
        island: list[bmesh.types.BMFace] = []
        seen.add(start.index)
        while stack:
            face = stack.pop()
            island.append(face)
            for edge in face.edges:
                for linked in edge.link_faces:
                    if linked.index not in seen:
                        seen.add(linked.index)
                        stack.append(linked)
        vol = 0.0
        for face in island:
            vs = face.verts
            if len(vs) < 3:
                continue
            a = vs[0].co
            for i in range(1, len(vs) - 1):
                b, c = vs[i].co, vs[i + 1].co
                vol += a.dot(b.cross(c))
        if vol < 0.0:
            bmesh.ops.reverse_faces(bm, faces=island)


def build_spruce(bark_mat: bpy.types.Material, foliage_mat: bpy.types.Material) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(bark_mat)
    obj.data.materials.append(foliage_mat)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")
    lobe_phase = hash1(SEED, 3.1) * math.tau
    base_r = 0.36

    # Buried trunk continuation + furrowed bole with inland lean.
    trunk_ts = [
        -ROOT_DEPTH_M / HEIGHT_M,
        -0.55 / HEIGHT_M,
        0.0,
        0.05,
        0.11,
        0.18,
        0.26,
        0.35,
        0.45,
        0.55,
        0.65,
        0.74,
        0.83,
        0.90,
    ]
    trunk_pts: list[Vector] = []
    trunk_rads: list[float] = []
    for t in trunk_ts:
        if t <= 0.0:
            p = Vector((0.0, 0.0, t * HEIGHT_M))
            rad = lerp(base_r * 1.10, base_r, clamp01((t * HEIGHT_M + ROOT_DEPTH_M) / ROOT_DEPTH_M))
        else:
            p = trunk_spine(t)
            rad = lerp(base_r, 0.052, (t / 0.90) ** 0.84)
        trunk_pts.append(p)
        trunk_rads.append(rad)
    _add_tube(
        bm,
        uv_layer,
        col_layer,
        points=trunk_pts,
        radii=trunk_rads,
        sides=14,
        seed=SEED,
        root_lobes=6,
        lobe_phase=lobe_phase,
        flatten_bottom_z=-ROOT_DEPTH_M,
        cap_bottom=True,
        cap_top=True,
        furrow_n=8,
        furrow_amp=0.075,
    )
    _add_root_buttresses(bm, uv_layer, col_layer, base_r, lobe_phase)

    # Short broken dead limbs, mostly windward, below the live crown.
    stubs = [
        (0.098, math.radians(168.0), 0.56, 0.098),
        (0.124, math.radians(-142.0), 0.50, 0.092),
        (0.150, math.radians(128.0), 0.46, 0.086),
        (0.176, math.radians(-176.0), 0.52, 0.090),
        (0.204, math.radians(38.0), 0.40, 0.078),
    ]
    for si, (st, yaw, length, r0) in enumerate(stubs):
        origin = trunk_spine(st)
        _add_dead_stub(
            bm,
            uv_layer,
            col_layer,
            origin=origin,
            yaw=yaw + (hash1(SEED + si * 5.1, 2.8) - 0.5) * 0.18,
            length=length,
            r0=r0,
            seed=SEED + 90.0 + si * 13.0,
        )

    # Fuller tapered spruce mass, then thick drooping boughs rooted in that mass.
    _add_crown_core(bm, uv_layer, col_layer)

    n_primary = 14
    for bi in range(n_primary):
        u = bi / (n_primary - 1)
        t = lerp(0.20, 0.92, u ** 0.96) + (hash1(SEED + bi * 3.7, 1.1) - 0.5) * 0.014
        t = clamp01(t)
        yaw = bi * GOLDEN_ANGLE + (hash1(SEED + bi * 5.3, 2.2) - 0.5) * 0.26
        radius = crown_radius(t)
        center = crown_center(t)
        origin_r = radius * 0.52
        y_fit = lerp(1.0, 0.90, abs(math.sin(yaw)))
        tip_r = _wind_length(yaw, radius + lerp(0.28, 0.14, u)) * y_fit
        length = max(0.30, tip_r - origin_r)
        droop = lerp(1.22, 0.34, u) * (0.92 + 0.10 * hash1(SEED + bi * 9.4, 4.1))
        half_w = lerp(0.78, 0.32, u)
        thick = lerp(0.44, 0.22, u)
        if bi < 4:
            pts, rads = _bough_points(
                trunk_spine(t), yaw, min(radius * 0.62, tip_r * 0.55), droop * 0.60, SEED + bi * 17.0
            )
            _add_tube(
                bm,
                uv_layer,
                col_layer,
                points=pts,
                radii=rads,
                sides=5,
                seed=SEED + bi * 11.0,
                cap_bottom=True,
                cap_top=True,
            )
        _add_spruce_spray(
            bm,
            uv_layer,
            col_layer,
            origin=center + Vector((math.cos(yaw), math.sin(yaw), -0.06)) * origin_r,
            yaw=yaw,
            length=length,
            droop=droop,
            half_w=half_w,
            thick=thick,
            seed=SEED + bi * 23.0,
        )

    # Extra overlapping boughs, each starting inside the mass.
    for fi in range(6):
        t = lerp(0.24, 0.88, (fi + 0.4) / 6.0)
        yaw = fi * GOLDEN_ANGLE * 1.17 + 0.4
        radius = crown_radius(t)
        center = crown_center(t)
        origin_r = radius * 0.55
        y_fit = lerp(1.0, 0.90, abs(math.sin(yaw)))
        tip_r = _wind_length(yaw, radius + 0.22) * y_fit
        _add_spruce_spray(
            bm,
            uv_layer,
            col_layer,
            origin=center + Vector((math.cos(yaw), math.sin(yaw), -0.04)) * origin_r,
            yaw=yaw,
            length=max(0.26, tip_r - origin_r),
            droop=lerp(0.96, 0.28, fi / 5.0),
            half_w=lerp(0.62, 0.28, fi / 5.0),
            thick=lerp(0.36, 0.18, fi / 5.0),
            seed=SEED + 200.0 + fi * 13.0,
        )

    # Flip any foliage face whose geometric normal points back into the bole.
    bm.faces.ensure_lookup_table()
    bm.normal_update()
    for face in bm.faces:
        if face.material_index != 1:
            continue
        center = face.calc_center_median()
        t = clamp01(max(center.z, 0.0) / HEIGHT_M)
        trunk = trunk_spine(t) if center.z > 0.0 else Vector((0.0, 0.0, center.z))
        outward = center - trunk
        if outward.length < 1e-5:
            outward = Vector((0.0, 0.0, 1.0 if face.normal.z >= 0.0 else -1.0))
        if face.normal.dot(outward) < 0.0:
            face.normal_flip()

    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY")
    _reverse_inverted_shells(bm)
    z_min = min(v.co.z for v in bm.verts)
    z_max = max(v.co.z for v in bm.verts)
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    span_x = max(xs) - min(xs)
    span_y = max(ys) - min(ys)
    print(
        f"built {ASSET_ID}: z=[{z_min:.3f}..{z_max:.3f}] "
        f"span=({span_x:.3f} x {span_y:.3f}) verts={len(bm.verts)} faces={len(bm.faces)}"
    )
    if abs(z_min + ROOT_DEPTH_M) > 0.02:
        raise RuntimeError(f"{ASSET_ID}: expected z_min={-ROOT_DEPTH_M:.2f}, got {z_min:.4f}")
    if abs(z_max - HEIGHT_M) > 0.02:
        raise RuntimeError(f"{ASSET_ID}: expected z_max={HEIGHT_M:.2f}, got {z_max:.4f}")

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.update()
    # Thin spray faces can pick averaged smooth normals that oppose the
    # geometric winding. Flatten those faces so exported normals agree.
    for poly in mesh.polygons:
        avg = Vector((0.0, 0.0, 0.0))
        for vi in poly.vertices:
            avg += mesh.vertices[vi].normal
        if avg.length < 1e-8 or poly.normal.dot(avg.normalized()) < 0.05:
            poly.use_smooth = False
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# Materials, export, inspect
# ---------------------------------------------------------------------------


def make_materials(bark_path: str, foliage_path: str) -> tuple[bpy.types.Material, bpy.types.Material]:
    def _opaque(name: str, tex_path: str, roughness: float) -> bpy.types.Material:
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
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        return mat

    return _opaque("Bark_Spruce", bark_path, 0.82), _opaque("Foliage_Spruce", foliage_path, 0.88)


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


def inspect_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    node = doc["nodes"][0]
    for k in ("translation", "rotation", "scale", "matrix"):
        if k in node:
            raise RuntimeError(f"{path}: non-identity node transform key {k}={node[k]}")

    mins, maxs = [math.inf] * 3, [-math.inf] * 3
    total_tris = 0
    has_c0 = has_c1 = False
    luma_min, luma_max = 1.0, 0.0
    c0_min = 1.0
    out_ok = out_tot = 0
    bottom_cap = 0
    surfaces = []

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        has_c0 = has_c0 or ("COLOR_0" in attrs)
        has_c1 = has_c1 or ("COLOR_1" in attrs)
        pos = _read_vec3(doc, blob, attrs["POSITION"])
        nrm = _read_vec3(doc, blob, attrs["NORMAL"])
        idx = _read_indices(doc, blob, prim["indices"])
        for x, y, z in pos:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
        for ti in range(0, len(idx), 3):
            pa, pb, pc = Vector(pos[idx[ti]]), Vector(pos[idx[ti + 1]]), Vector(pos[idx[ti + 2]])
            gn = (pb - pa).cross(pc - pa)
            if gn.length < 1e-8:
                continue
            an = Vector(nrm[idx[ti]]) + Vector(nrm[idx[ti + 1]]) + Vector(nrm[idx[ti + 2]])
            out_tot += 1
            if gn.dot(an) > 0.0:
                out_ok += 1
            cy = (pa.y + pb.y + pc.y) / 3.0
            if cy <= -ROOT_DEPTH_M + 0.02:
                bottom_cap += 1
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
                rgb = (vals[0] / div, vals[1] / div, vals[2] / div)
                c0_min = min(c0_min, min(rgb[0], rgb[1], rgb[2]))
                lum = srgb_luma(
                    (linear_to_srgb(rgb[0]), linear_to_srgb(rgb[1]), linear_to_srgb(rgb[2]))
                )
                luma_min, luma_max = min(luma_min, lum), max(luma_max, lum)
        tris = len(idx) // 3
        total_tris += tris
        mat = doc["materials"][prim["material"]]
        surfaces.append(dict(material=mat["name"], triangles=tris, alpha=mat.get("alphaMode", "OPAQUE")))

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    stats = dict(
        id=ASSET_ID,
        triangles=total_tris,
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_max_m=[round(v, 3) for v in maxs],
        aabb_size_m=size,
        height_m=round(maxs[1], 3),
        min_y_m=round(mins[1], 3),
        footprint_m=[size[0], size[2]],
        srgb_luma=[round(luma_min, 3), round(luma_max, 3)],
        c0_min=round(c0_min, 3),
        has_c0=has_c0,
        has_c1=has_c1,
        normals_ok=f"{out_ok}/{out_tot}",
        bottom_cap_tris=bottom_cap,
        surfaces=surfaces,
        textures=[img.get("uri", "") for img in doc.get("images", [])],
    )
    print(
        f"  {ASSET_ID}: tris={total_tris} y=[{stats['min_y_m']}..{stats['height_m']}] "
        f"footprint={stats['footprint_m']} c0_min={stats['c0_min']} "
        f"srgb_luma={stats['srgb_luma']} normals={stats['normals_ok']} "
        f"bot_cap={bottom_cap} mats={surfaces}"
    )
    if not has_c0 or has_c1:
        raise RuntimeError(f"{path}: COLOR_0={has_c0} COLOR_1={has_c1}")
    if luma_min < 0.55:
        raise RuntimeError(f"{path}: COLOR_0 srgb luma min {luma_min:.3f} < 0.55")
    if c0_min < 0.27:
        raise RuntimeError(f"{path}: linear COLOR_0 min {c0_min:.3f} < 0.27")
    if abs(mins[1] + ROOT_DEPTH_M) > 0.02:
        raise RuntimeError(f"{path}: y_min={mins[1]} != {-ROOT_DEPTH_M}")
    if abs(maxs[1] - HEIGHT_M) > 0.03:
        raise RuntimeError(f"{path}: y_max={maxs[1]} != {HEIGHT_M}")
    if not (TRI_MIN <= total_tris <= TRI_MAX):
        raise RuntimeError(f"{path}: triangles {total_tris} outside {TRI_MIN}..{TRI_MAX}")
    if out_ok != out_tot:
        raise RuntimeError(f"{path}: winding/normal mismatch {out_ok}/{out_tot}")
    if bottom_cap < 12:
        raise RuntimeError(f"{path}: missing buried bottom cap ({bottom_cap} tris)")
    if abs(size[0] - FOOTPRINT_X_M) > 0.32 or abs(size[2] - FOOTPRINT_Y_M) > 0.32:
        raise RuntimeError(
            f"{path}: footprint {size[0]} x {size[2]} off spec {FOOTPRINT_X_M} x {FOOTPRINT_Y_M}"
        )
    for mat in doc.get("materials", []):
        if mat.get("alphaMode", "OPAQUE") != "OPAQUE":
            raise RuntimeError(f"{path}: material {mat.get('name')} is not OPAQUE")
        if mat.get("doubleSided"):
            raise RuntimeError(f"{path}: material {mat.get('name')} is double-sided")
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
    if ret != {"FINISHED"}:
        raise RuntimeError(f"glTF export failed: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        name_l = (img.get("name", "") + " " + old).lower()
        tex_name = BARK_TEX if "bark" in name_l else FOLIAGE_TEX
        img["uri"] = f"../textures/{tex_name}"
        img["name"] = tex_name
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    for mat in doc.get("materials", []):
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        name = mat.get("name", "")
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.82 if "Bark" in name else 0.88
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return inspect_gltf(path)


# ---------------------------------------------------------------------------
# Final previews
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
    world = scene.world or bpy.data.worlds.new("FjordPreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        # Cold fjord sky from the draft travel-poster palette.
        bg.inputs[0].default_value = (0.42, 0.58, 0.66, 1.0)
        bg.inputs[1].default_value = 0.76
    bpy.context.view_layer.update()
    for eng in ("BLENDER_EEVEE", "CYCLES"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 24
                scene.cycles.use_denoising = True
            bpy.ops.render.render(write_still=True)
            print(f"wrote {out_path} ({eng})")
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"all render engines failed for {out_path}")


def _add_sun() -> None:
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.2
    sun.data.color = (0.95, 0.97, 1.0)
    sun.rotation_euler = (math.radians(50.0), math.radians(12.0), math.radians(-28.0))
    bpy.ops.object.light_add(type="SUN")
    fill = bpy.context.active_object
    fill.name = "_prev_fill"
    fill.data.energy = 0.85
    fill.data.color = (0.62, 0.72, 0.82)
    fill.rotation_euler = (math.radians(62.0), math.radians(-8.0), math.radians(148.0))


def _place_copy(src: bpy.types.Object, name: str, loc: tuple[float, float, float], rot_z: float = 0.0) -> None:
    dup = src.copy()
    dup.data = src.data
    dup.name = name
    dup.location = loc
    dup.rotation_euler = (0.0, 0.0, rot_z)
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)


def render_previews(tree: bpy.types.Object) -> list[str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    tree.hide_render = True
    ground_mat = _flat_mat("_prev_ground_mat", (0.29, 0.38, 0.22, 1.0))  # cold turf
    ref_mat = _flat_mat("_prev_ref_mat", (0.95, 0.34, 0.08, 1.0))
    written: list[str] = []

    # 1) Final hero three-quarter
    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_prev_ground"
    g.data.materials.append(ground_mat)
    _place_copy(tree, "_prev_hero", (0.0, 0.0, 0.0), rot_z=0.42)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.19, depth=1.8, location=(-3.6, 0.0, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(ref_mat)
    _add_sun()
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 40.0
    cam.data.clip_end = 200.0
    target = Vector((0.55, 0.0, 5.8))
    cam.location = Vector((0.55, -24.8, 6.2))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    path = os.path.join(PREVIEW_DIR, "pp_spruce_1_final.png")
    _render_frame(path, cam, 1280, 800)
    written.append(path)

    # 2) Four-view turntable contact
    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=90.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_prev_ground"
    g.data.materials.append(ground_mat)
    for i, yaw in enumerate((0.0, 1.57, 3.14, 4.71)):
        _place_copy(tree, f"_prev_turn_{i}", ((i - 1.5) * 7.6, 0.0, 0.0), rot_z=yaw)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.19, depth=1.8, location=(-12.6, 0.0, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(ref_mat)
    _add_sun()
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 35.0
    cam.data.clip_end = 200.0
    target = Vector((0.0, 0.0, 5.4))
    cam.location = Vector((0.0, -28.0, 8.4))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    path = os.path.join(PREVIEW_DIR, "pp_spruce_1_final_turntable.png")
    _render_frame(path, cam, 1600, 720)
    written.append(path)

    # 3) Buried-root datum
    _clear_prev()
    glass_mat = bpy.data.materials.new("_prev_datum_mat")
    gn, gl = glass_mat.node_tree.nodes, glass_mat.node_tree.links
    gn.clear()
    gout = gn.new("ShaderNodeOutputMaterial")
    bsdf = gn.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.29, 0.38, 0.22, 1.0)
    bsdf.inputs["Alpha"].default_value = 0.28
    bsdf.inputs["Roughness"].default_value = 0.96
    gl.new(bsdf.outputs["BSDF"], gout.inputs["Surface"])
    if hasattr(glass_mat, "surface_render_method"):
        glass_mat.surface_render_method = "BLENDED"
    bpy.ops.mesh.primitive_plane_add(size=18.0, location=(0.0, 0.0, 0.0))
    datum = bpy.context.active_object
    datum.name = "_prev_datum"
    datum.data.materials.append(glass_mat)
    _place_copy(tree, "_prev_roots", (0.0, 0.0, 0.0), rot_z=0.4)
    _add_sun()
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 40.0
    cam.data.clip_end = 80.0
    target = Vector((0.20, 0.0, -0.70))
    cam.location = Vector((4.4, -11.0, 0.55))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    path = os.path.join(PREVIEW_DIR, "pp_spruce_1_final_roots.png")
    _render_frame(path, cam, 1280, 800)
    written.append(path)

    # 4) 35 deg slope preview of buried roots
    _clear_prev()
    slope_ang = math.radians(35.0)
    bpy.ops.mesh.primitive_plane_add(size=22.0, location=(0.0, 0.0, -0.15))
    slope = bpy.context.active_object
    slope.name = "_prev_slope"
    slope.rotation_euler = (0.0, slope_ang, 0.0)
    slope.data.materials.append(ground_mat)
    _place_copy(tree, "_prev_slope_tree", (0.0, 0.0, -0.15), rot_z=0.15)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.19, depth=1.8, location=(-3.8, 1.6, 0.55))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(ref_mat)
    _add_sun()
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 36.0
    cam.data.clip_end = 120.0
    target = Vector((0.20, 0.0, 0.35))
    cam.location = Vector((6.4, -14.8, 1.15))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    path = os.path.join(PREVIEW_DIR, "pp_spruce_1_final_slope.png")
    _render_frame(path, cam, 1280, 800)
    written.append(path)

    # 5) Bole / stub / furrow detail
    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_prev_ground"
    g.data.materials.append(ground_mat)
    _place_copy(tree, "_prev_detail", (0.0, 0.0, 0.0), rot_z=0.55)
    _add_sun()
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 50.0
    cam.data.clip_end = 80.0
    target = Vector((0.15, 0.0, 1.85))
    cam.location = Vector((2.6, -6.4, 1.55))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    path = os.path.join(PREVIEW_DIR, "pp_spruce_1_final_detail.png")
    _render_frame(path, cam, 1280, 800)
    written.append(path)

    _clear_prev()
    tree.hide_render = False
    return written


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> None:
    clear_scene()
    bark_path, fol_path = generate_textures(TEX_DIR)
    bark_mat, fol_mat = make_materials(bark_path, fol_path)
    tree = build_spruce(bark_mat, fol_mat)
    stats = export_asset(tree)
    stats_path = os.path.join(ROOT, "target", "pp_spruce_1_stats.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")
    print(f"wrote {stats_path}")
    paths = render_previews(tree)
    for p in paths:
        print(f"preview {p}")


if __name__ == "__main__":
    main()
