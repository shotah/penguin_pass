# SPDX-License-Identifier: CC0-1.0
"""Pass 1 (Draft / Blockout) for `pp_palm_oasis_2` (Twin-Trunk Leaning Desert Oasis Palm Cluster).

Authors a Stylized Graphic Travel-Poster twin-trunk leaning desert oasis date palm
cluster complementary to `pp_palm_oasis_1` for the Redrock Caldera desert course
(`docs/art-direction.md`, `docs/blender-assets.md`):
- ZERO alpha-tested frond cards: 25 bold, sculpted closed-solid 3D arched palm
  fronds (13 on the primary ~8.6 m crown, 12 on the secondary ~6.2 m crown) in
  3 layered tiers with feathered solid silhouettes and keeled V-wing thickness.
- Twin diverging curved ringed trunks emerging from a shared flared root mound
  extending cleanly down to `Z = -2.00 m` (closed bottom caps) for 35-deg slope
  grounding.
- 4 hanging warm golden-amber date clusters (2 beneath each crown) plus a small
  sculpted 3D basal desert agave rosette anchoring the shared trunk base.
- Three 512x512 seamless matte procedural textures (`palm_oasis_2_*.png`) with
  sRGB luminance strictly in 0.18..0.88, roughness = 0.96, metallic = 0.0,
  specularFactor = 0.0, doubleSided = false.
- Per-shell outward winding enforcement and exported glTF verification
  guaranteeing 0 inverted closed shells and linear COLOR_0 >= 0.27.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_palm_oasis_2.py"
"""

from __future__ import annotations

from collections import defaultdict, deque
import json
import math
import os
import struct

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_palm_oasis_2"
BARK_TEX_NAME = "palm_oasis_2_bark.png"
FROND_TEX_NAME = "palm_oasis_2_frond.png"
DATES_TEX_NAME = "palm_oasis_2_dates.png"
PREVIEW_NAME = "pp_palm_oasis_2_draft.png"

TEX_SIZE = 512
ROOT_DEPTH_Z = -2.00


# ---------------------------------------------------------------------------
# Math & deterministic noise helpers
# ---------------------------------------------------------------------------


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(x: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + seed * 311.7) * 43758.5453123)


def smooth_step(edge0: float, edge1: float, x: float) -> float:
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def srgb_to_lin(c: float) -> float:
    c = clamp(c, 0.0, 1.0)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_linear_rgba(hex_str: str) -> tuple[float, float, float, float]:
    h = hex_str.lstrip("#")
    r = int(h[0:2], 16) / 255.0
    g = int(h[2:4], 16) / 255.0
    b = int(h[4:6], 16) / 255.0
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def eval_cubic(p0: Vector, p1: Vector, p2: Vector, p3: Vector, t: float) -> Vector:
    mt = 1.0 - t
    return (
        p0 * (mt * mt * mt)
        + p1 * (3.0 * mt * mt * t)
        + p2 * (3.0 * mt * t * t)
        + p3 * (t * t * t)
    )


def eval_cubic_deriv(p0: Vector, p1: Vector, p2: Vector, p3: Vector, t: float) -> Vector:
    mt = 1.0 - t
    return (
        (p1 - p0) * (3.0 * mt * mt)
        + (p2 - p1) * (6.0 * mt * t)
        + (p3 - p2) * (3.0 * t * t)
    )


# ---------------------------------------------------------------------------
# Seamless 512x512 matte painterly procedural textures (sRGB luma 0.18..0.88)
# ---------------------------------------------------------------------------


def _periodic_value_noise_2d(
    u: np.ndarray,
    v: np.ndarray,
    px: int,
    py: int,
    seed: int,
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    grid = rng.random((py, px), dtype=np.float32)

    x = (u * px) % px
    y = (v * py) % py
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)

    x0 = ix % px
    x1 = (ix + 1) % px
    y0 = iy % py
    y1 = (iy + 1) % py

    a = grid[y0, x0]
    b = grid[y0, x1]
    c = grid[y1, x0]
    d = grid[y1, x1]
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _fbm_periodic_2d(
    u: np.ndarray,
    v: np.ndarray,
    fx: int,
    fy: int,
    octaves: int,
    seed: int,
) -> np.ndarray:
    val = np.zeros_like(u, dtype=np.float32)
    amp = 0.5
    norm = 0.0
    for oi in range(octaves):
        val += amp * _periodic_value_noise_2d(
            u, v, fx * (1 << oi), fy * (1 << oi), seed + oi * 47
        )
        norm += amp
        amp *= 0.5
    return val / norm


def _save_srgb_png(rgb: np.ndarray, filepath: str) -> dict:
    rgb = np.clip(rgb, 0.0, 1.0).astype(np.float32)
    h, w, _ = rgb.shape
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]

    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = rgb
    img = bpy.data.images.new(os.path.basename(filepath), w, h, alpha=False)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(rgba.ravel())
    img.file_format = "PNG"
    img.filepath_raw = filepath
    img.save()
    bpy.data.images.remove(img)

    lmin = float(luma.min())
    lmax = float(luma.max())
    assert 0.18 <= lmin and lmax <= 0.88, (
        f"Texture {filepath} sRGB luminance out of bounds [0.18, 0.88]: {lmin:.4f}..{lmax:.4f}"
    )
    return {
        "path": filepath,
        "luma_min": round(lmin, 4),
        "luma_max": round(lmax, 4),
        "luma_mean": round(float(luma.mean()), 4),
    }


def generate_palm_bark_texture(filepath: str) -> dict:
    """512x512 seamless warm ringed desert date-palm bark texture.
    Bold travel-poster horizontal leaf-scar rings with soft woven diamond palm-boot
    scallops and sun-warmed sandstone-tan / canyon-umber bands.
    """
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float32)
    u, v = np.meshgrid(lin, lin)

    ring_warp = (_fbm_periodic_2d(u, v, 4, 4, 2, seed=607) - 0.5) * 0.036
    ring_phase = (v * 9.0 + ring_warp) % 1.0

    ring_crest = np.exp(-((ring_phase - 0.70) ** 2) / 0.036).astype(np.float32)
    ring_groove = np.exp(-((ring_phase - 0.15) ** 2) / 0.026).astype(np.float32)

    diag_a = np.sin(math.tau * (u * 6.0 + v * 9.0))
    diag_b = np.sin(math.tau * (u * 6.0 - v * 9.0))
    diamond = 0.5 + 0.5 * (diag_a * diag_b)

    macro = _fbm_periodic_2d(u, v, 3, 5, 3, seed=619)
    fiber = _fbm_periodic_2d(u, v, 12, 6, 2, seed=631)

    tone = np.clip(
        0.47
        + 0.25 * ring_crest
        - 0.24 * ring_groove
        + (diamond - 0.5) * 0.15
        + (macro - 0.5) * 0.16
        + (fiber - 0.5) * 0.07,
        0.0,
        1.0,
    )

    # Warm desert palm bark: canyon-umber groove -> warm driftwood tan -> sunlit ochre-sand ridge
    c_shadow = np.array([0.40, 0.29, 0.22], dtype=np.float32)
    c_mid = np.array([0.57, 0.44, 0.32], dtype=np.float32)
    c_light = np.array([0.72, 0.58, 0.44], dtype=np.float32)

    t1 = np.clip(tone / 0.50, 0.0, 1.0)[..., None]
    t2 = np.clip((tone - 0.50) / 0.50, 0.0, 1.0)[..., None]
    rgb = np.where(
        tone[..., None] < 0.50,
        c_shadow * (1.0 - t1) + c_mid * t1,
        c_mid * (1.0 - t2) + c_light * t2,
    )
    return _save_srgb_png(rgb, filepath)


def generate_palm_frond_texture(filepath: str) -> dict:
    """512x512 matte sunlit sage-olive-emerald palm frond texture.
    UV convention on fronds & basal agave blades:
      U = 0.0 at central rachis ridge -> 1.0 at outer blade margin
      V = 0.0 at base -> 1.0 at sweeping tip
    """
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float32)
    u, v = np.meshgrid(lin, lin)

    macro = _fbm_periodic_2d(u, v, 4, 4, 2, seed=709)
    soft_grain = _fbm_periodic_2d(u, v, 8, 10, 2, seed=727)

    # Warm sunlit olive-straw central rachis spine near U = 0
    rachis_mask = np.clip(1.0 - (u / 0.25), 0.0, 1.0)
    rachis_mask = rachis_mask * rachis_mask * (3.0 - 2.0 * rachis_mask)

    # Broad diagonal chevron leaflet rib tonal bands (zero thin shimmering lines)
    rib_wave = 0.5 + 0.5 * np.sin(math.tau * (v * 8.0 - u * 2.2))
    rib_env = np.clip((u - 0.10) / 0.24, 0.0, 1.0) * (
        1.0 - 0.32 * np.clip((u - 0.78) / 0.22, 0.0, 1.0)
    )

    tip_lift = np.clip(v * 0.85 + 0.15, 0.0, 1.0)
    tone = np.clip(
        0.35
        + 0.24 * tip_lift
        + (rib_wave - 0.5) * 0.16 * rib_env
        + (macro - 0.5) * 0.18
        + (soft_grain - 0.5) * 0.07,
        0.0,
        1.0,
    )

    # Harmonized desert oasis sage-olive-emerald palette
    c_deep = np.array([0.25, 0.43, 0.30], dtype=np.float32)
    c_mid = np.array([0.37, 0.56, 0.35], dtype=np.float32)
    c_sun = np.array([0.53, 0.67, 0.40], dtype=np.float32)
    c_rachis = np.array([0.63, 0.66, 0.38], dtype=np.float32)

    t1 = np.clip(tone / 0.50, 0.0, 1.0)[..., None]
    t2 = np.clip((tone - 0.50) / 0.50, 0.0, 1.0)[..., None]
    rgb = np.where(
        tone[..., None] < 0.50,
        c_deep * (1.0 - t1) + c_mid * t1,
        c_mid * (1.0 - t2) + c_sun * t2,
    )

    rm = (rachis_mask * 0.76)[..., None]
    rgb = rgb * (1.0 - rm) + c_rachis * rm
    return _save_srgb_png(rgb, filepath)


def generate_palm_dates_texture(filepath: str) -> dict:
    """512x512 seamless warm golden-amber date cluster texture."""
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float32)
    u, v = np.meshgrid(lin, lin)

    gx = 10.0
    gy = 12.0
    row_shift = 0.5 * (np.floor(v * gy) % 2.0)
    cu = (u * gx + row_shift) % 1.0 - 0.5
    cv = (v * gy) % 1.0 - 0.5
    dist2 = (cu * 1.12) ** 2 + (cv * 0.96) ** 2
    drupe = np.clip(1.0 - dist2 * 2.75, 0.0, 1.0)
    drupe = drupe * drupe * (3.0 - 2.0 * drupe)

    macro = _fbm_periodic_2d(u, v, 4, 4, 2, seed=811)
    tone = np.clip(0.25 + 0.51 * drupe + (macro - 0.5) * 0.24 + 0.10 * v, 0.0, 1.0)

    c_deep = np.array([0.56, 0.31, 0.15], dtype=np.float32)
    c_amber = np.array([0.80, 0.52, 0.20], dtype=np.float32)
    c_honey = np.array([0.90, 0.70, 0.32], dtype=np.float32)

    t1 = np.clip(tone / 0.50, 0.0, 1.0)[..., None]
    t2 = np.clip((tone - 0.50) / 0.50, 0.0, 1.0)[..., None]
    rgb = np.where(
        tone[..., None] < 0.50,
        c_deep * (1.0 - t1) + c_amber * t1,
        c_amber * (1.0 - t2) + c_honey * t2,
    )
    return _save_srgb_png(rgb, filepath)


# ---------------------------------------------------------------------------
# Smooth vertex colours (sRGB >= 0.58 -> exported linear COLOR_0 >= 0.29 >= 0.27)
# ---------------------------------------------------------------------------


def bark_vertex_color(
    pos: Vector,
    normal: Vector,
    crown_z: float = 7.0,
) -> tuple[float, float, float, float]:
    sun_dir = Vector((0.46, -0.34, 0.82)).normalized()
    sun_dot = clamp(normal.dot(sun_dir), -1.0, 1.0)
    height_t = smooth_step(-1.8, crown_z, pos.z)
    under_crown = smooth_step(crown_z - 1.05, crown_z + 0.10, pos.z) * 0.07
    v = 0.65 + 0.17 * height_t + 0.13 * (0.5 + 0.5 * sun_dot) - under_crown
    v = clamp(v, 0.60, 0.96)
    return (
        clamp(v * 1.02, 0.60, 0.97),
        clamp(v * 0.99, 0.59, 0.95),
        clamp(v * 0.94, 0.58, 0.92),
        1.0,
    )


def root_mound_vertex_color(pos: Vector, normal: Vector) -> tuple[float, float, float, float]:
    sun_dir = Vector((0.46, -0.34, 0.82)).normalized()
    sun_dot = clamp(normal.dot(sun_dir), -1.0, 1.0)
    z_t = smooth_step(-1.8, 0.45, pos.z)
    v = clamp(0.60 + 0.14 * z_t + 0.11 * (0.5 + 0.5 * sun_dot), 0.59, 0.88)
    return (
        clamp(v * 1.03, 0.60, 0.90),
        clamp(v * 0.98, 0.59, 0.87),
        clamp(v * 0.92, 0.58, 0.84),
        1.0,
    )


def frond_vertex_color(
    pos: Vector,
    normal: Vector,
    tier: str,
    s_along: float,
    crown_boost: float = 0.0,
) -> tuple[float, float, float, float]:
    sun_dir = Vector((0.46, -0.34, 0.82)).normalized()
    sun_dot = clamp(normal.dot(sun_dir), -1.0, 1.0)
    up_dot = clamp(normal.z, -1.0, 1.0)

    if tier == "upper":
        base = 0.78 + 0.08 * s_along
    elif tier == "mid":
        base = 0.71 + 0.08 * s_along
    else:  # lower skirt
        base = 0.65 + 0.07 * s_along

    val = base + crown_boost + 0.10 * (0.5 + 0.5 * sun_dot) + 0.09 * (0.5 + 0.5 * up_dot)
    val = clamp(val, 0.60, 0.99)
    warm = clamp(0.45 * max(0.0, up_dot) + 0.55 * max(0.0, sun_dot), 0.0, 1.0)
    return (
        clamp(val * (0.94 + 0.09 * warm), 0.59, 1.00),
        clamp(val * (1.01 + 0.02 * warm), 0.61, 1.00),
        clamp(val * (0.94 - 0.06 * warm), 0.58, 0.95),
        1.0,
    )


def agave_vertex_color(pos: Vector, normal: Vector, s_along: float) -> tuple[float, float, float, float]:
    """Cooler dusty-sage rosette tint for the small basal desert agave blades."""
    sun_dir = Vector((0.46, -0.34, 0.82)).normalized()
    sun_dot = clamp(normal.dot(sun_dir), -1.0, 1.0)
    up_dot = clamp(normal.z, -1.0, 1.0)
    v = clamp(0.65 + 0.13 * s_along + 0.10 * (0.5 + 0.5 * sun_dot) + 0.06 * (0.5 + 0.5 * up_dot), 0.60, 0.95)
    return (
        clamp(v * 0.94, 0.59, 0.94),
        clamp(v * 1.00, 0.61, 0.96),
        clamp(v * 0.98, 0.60, 0.95),
        1.0,
    )


def dates_vertex_color(pos: Vector, normal: Vector) -> tuple[float, float, float, float]:
    sun_dir = Vector((0.46, -0.34, 0.82)).normalized()
    sun_dot = clamp(normal.dot(sun_dir), -1.0, 1.0)
    v = clamp(
        0.74 + 0.16 * (0.5 + 0.5 * sun_dot) + 0.05 * clamp(normal.z, -1.0, 1.0),
        0.64,
        0.98,
    )
    return (
        clamp(v * 1.03, 0.65, 1.00),
        clamp(v * 0.98, 0.62, 0.96),
        clamp(v * 0.90, 0.59, 0.90),
        1.0,
    )


# ---------------------------------------------------------------------------
# Closed-shell outward winding enforcement (NEVER global recalc_face_normals!)
# ---------------------------------------------------------------------------


def _shell_signed_volume(faces: list[bmesh.types.BMFace]) -> float:
    """Compute signed volume of a closed BMesh shell via fan triangulation."""
    vol6 = 0.0
    for f in faces:
        vs = [v.co for v in f.verts]
        if len(vs) < 3:
            continue
        p0 = vs[0]
        for k in range(1, len(vs) - 1):
            p1 = vs[k]
            p2 = vs[k + 1]
            vol6 += p0.dot(p1.cross(p2))
    return vol6 / 6.0


def _finalize_closed_shell(
    bm: bmesh.types.BMesh,
    faces: list[bmesh.types.BMFace],
    mat_idx: int,
    uv_layer,
    col_layer,
    uv_lookup: dict[bmesh.types.BMVert, tuple[float, float]],
    col_fn,
) -> None:
    """Guarantee positive signed volume (outward normals) on a single closed shell,
    then assign smooth shading, material index, UVs, and smooth vertex colours.
    """
    vol = _shell_signed_volume(faces)
    if vol < 0.0:
        bmesh.ops.reverse_faces(bm, faces=faces)
        vol = _shell_signed_volume(faces)
    assert vol > 1e-8, f"Degenerate or inverted closed shell (signed_vol={vol:.8f})"

    v_norm_acc: dict[bmesh.types.BMVert, Vector] = defaultdict(lambda: Vector((0.0, 0.0, 0.0)))
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        f.normal_update()
        fn = f.normal.copy()
        for v in f.verts:
            v_norm_acc[v] += fn

    for f in faces:
        for loop in f.loops:
            v = loop.vert
            loop[uv_layer].uv = uv_lookup.get(v, (0.5, 0.5))
            n = v_norm_acc[v]
            n = n.normalized() if n.length > 1e-6 else f.normal
            loop[col_layer] = col_fn(v.co, n)


def _loft_closed_rings(
    bm: bmesh.types.BMesh,
    rings: list[list[bmesh.types.BMVert]],
    start_cap_pt: Vector,
    end_cap_pt: Vector,
    uv_lookup: dict[bmesh.types.BMVert, tuple[float, float]],
    start_uv: tuple[float, float],
    end_uv: tuple[float, float],
) -> list[bmesh.types.BMFace]:
    """Loft a sequence of equal-length closed rings into a watertight 2-manifold shell
    with triangulated start/end caps. Caller runs `_finalize_closed_shell`.
    """
    n_sides = len(rings[0])
    faces: list[bmesh.types.BMFace] = []
    for ri in range(len(rings) - 1):
        r0 = rings[ri]
        r1 = rings[ri + 1]
        for si in range(n_sides):
            sn = (si + 1) % n_sides
            faces.append(bm.faces.new((r0[si], r0[sn], r1[sn], r1[si])))

    c_start = bm.verts.new(start_cap_pt)
    c_end = bm.verts.new(end_cap_pt)
    uv_lookup[c_start] = start_uv
    uv_lookup[c_end] = end_uv
    for si in range(n_sides):
        sn = (si + 1) % n_sides
        faces.append(bm.faces.new((rings[0][sn], rings[0][si], c_start)))
        faces.append(bm.faces.new((rings[-1][si], rings[-1][sn], c_end)))
    return faces


# ---------------------------------------------------------------------------
# Geometry builders
# ---------------------------------------------------------------------------


def add_shared_root_mound(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
) -> None:
    """Shared flared fibrous root mound anchoring both diverging trunks cleanly
    down to Z = -2.00 m (closed bottom cap) for steep 35-deg desert bank seating.
    """
    n_sides = 10
    # (z, rx, ry)
    stations = [
        (ROOT_DEPTH_Z, 1.12, 0.84),
        (-1.00, 0.98, 0.74),
        (0.00, 0.86, 0.64),
        (0.36, 0.66, 0.48),
        (0.56, 0.38, 0.27),
    ]
    rings: list[list[bmesh.types.BMVert]] = []
    uv_lookup: dict[bmesh.types.BMVert, tuple[float, float]] = {}

    for zi, (z, rx, ry) in enumerate(stations):
        ring: list[bmesh.types.BMVert] = []
        flute_amp = 0.065 if z <= 0.15 else 0.045
        for si in range(n_sides):
            ang = math.tau * si / n_sides
            flute = 1.0 + flute_amp * math.cos(5.0 * ang + 0.45)
            px = math.cos(ang) * rx * flute
            py = math.sin(ang) * ry * flute
            v = bm.verts.new(Vector((px, py, z)))
            ring.append(v)
            uv_lookup[v] = (si / n_sides, (z - ROOT_DEPTH_Z) * 0.30)
        rings.append(ring)

    faces = _loft_closed_rings(
        bm,
        rings,
        start_cap_pt=Vector((0.0, 0.0, ROOT_DEPTH_Z)),
        end_cap_pt=Vector((0.0, 0.0, 0.62)),
        uv_lookup=uv_lookup,
        start_uv=(0.5, 0.0),
        end_uv=(0.5, 0.82),
    )
    _finalize_closed_shell(bm, faces, mat_idx, uv_layer, col_layer, uv_lookup, root_mound_vertex_color)


def primary_trunk_spine(z: float) -> Vector:
    """Graceful sweeping primary oasis palm trunk leaning toward +X / +Y up to Z = 7.28 m."""
    if z <= 0.0:
        return Vector((0.20, 0.05, z))
    t = clamp(z / 7.28, 0.0, 1.0)
    # Confident upright-sweeping S-curve: diverges warmly to +X then lifts proudly at crown
    x = 0.20 + 0.96 * math.sin(t * math.pi * 0.72) + 0.48 * (t ** 1.35)
    y = 0.05 + 0.24 * math.sin(t * math.pi * 0.90) + 0.06 * t
    return Vector((x, y, z))


def secondary_trunk_spine(z: float) -> Vector:
    """Complementary shorter companion trunk leaning boldly opposite toward -X / -Y up to Z = 5.06 m."""
    if z <= 0.0:
        return Vector((-0.24, -0.06, z))
    t = clamp(z / 5.06, 0.0, 1.0)
    # Wider, jauntier companion lean for expressive asymmetric travel-poster V-silhouette
    x = -0.24 - 1.28 * math.sin(t * math.pi * 0.64) - 0.44 * (t ** 1.22)
    y = -0.06 - 0.36 * math.sin(t * math.pi * 0.78) - 0.14 * t
    return Vector((x, y, z))


def add_ringed_palm_trunk(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    spine_fn,
    z_samples: list[float],
    r_buried: float,
    r_ground: float,
    r_top_shaft: float,
    r_crown_swell: float,
    crown_start_z: float,
    crown_peak_z: float,
    crown_heart_z: float,
    n_sides: int = 10,
) -> Vector:
    """Build one curved ringed date-palm trunk extending from Z = -2.00 m up to a
    chunky fibrous leaf-boot crown heart dome. Returns crown heart center point.
    """
    rings: list[list[bmesh.types.BMVert]] = []
    uv_lookup: dict[bmesh.types.BMVert, tuple[float, float]] = {}
    z_top = z_samples[-1]

    for zi, z in enumerate(z_samples):
        center = spine_fn(z)
        z_prev = z_samples[max(0, zi - 1)]
        z_next = z_samples[min(len(z_samples) - 1, zi + 1)]
        tang = (spine_fn(z_next) - spine_fn(z_prev)).normalized()

        vert_blend = smooth_step(-0.20, 0.85, z)
        blended_t = (Vector((0.0, 0.0, 1.0)) * (1.0 - vert_blend) + tang * vert_blend).normalized()
        ref = Vector((0.0, 1.0, 0.0))
        u_ax = ref.cross(blended_t).normalized()
        v_ax = blended_t.cross(u_ax).normalized()

        if z < 0.0:
            depth_t = clamp(-z / (-ROOT_DEPTH_Z), 0.0, 1.0)
            base_r = r_ground + (r_buried - r_ground) * (depth_t ** 0.85)
            ring_rib = 1.0
        elif z <= crown_start_z:
            t_shaft = clamp(z / crown_start_z, 0.0, 1.0)
            basal_flare = 0.055 * ((1.0 - smooth_step(0.0, 1.20, z)) ** 1.7)
            base_r = r_ground * (1.0 - t_shaft) + r_top_shaft * t_shaft + basal_flare
            rib_env = smooth_step(0.25, 0.85, z) * (1.0 - smooth_step(crown_start_z - 0.55, crown_start_z, z))
            ring_rib = 1.0 + 0.068 * rib_env * (1.0 if (zi % 2 == 1) else -0.62)
        else:
            t_cr = clamp((z - crown_start_z) / max(z_top - crown_start_z, 0.1), 0.0, 1.0)
            if t_cr < 0.56:
                st = smooth_step(0.0, 0.56, t_cr)
                base_r = r_top_shaft + (r_crown_swell - r_top_shaft) * st
            else:
                st = smooth_step(0.56, 1.0, t_cr)
                base_r = r_crown_swell * (1.0 - st) + (r_top_shaft * 0.72) * st
            ring_rib = 1.05 if abs(z - crown_peak_z) < 0.18 else 1.0

        flute_env = 1.0 - smooth_step(0.15, 1.35, z)
        ring: list[bmesh.types.BMVert] = []
        for si in range(n_sides):
            ang = math.tau * si / n_sides
            flute = 1.0 + 0.08 * flute_env * math.cos(5.0 * ang + 0.3)
            boot = 1.0 + (0.05 * math.cos(5.0 * ang + zi * 0.8) if z > crown_start_z else 0.0)
            r = base_r * ring_rib * flute * boot
            pt = center + (u_ax * math.cos(ang) + v_ax * math.sin(ang)) * r
            if zi == 0:
                pt.z = ROOT_DEPTH_Z
            v = bm.verts.new(pt)
            ring.append(v)
            uv_lookup[v] = (si / n_sides, (z - ROOT_DEPTH_Z) * 0.30)
        rings.append(ring)

    bot_pt = spine_fn(ROOT_DEPTH_Z)
    bot_pt.z = ROOT_DEPTH_Z
    top_pt = spine_fn(z_top) + Vector((0.0, 0.0, 0.11))
    faces = _loft_closed_rings(
        bm,
        rings,
        start_cap_pt=bot_pt,
        end_cap_pt=top_pt,
        uv_lookup=uv_lookup,
        start_uv=(0.5, 0.0),
        end_uv=(0.5, (z_top - ROOT_DEPTH_Z) * 0.30),
    )

    def _col_fn(pos: Vector, n: Vector) -> tuple[float, float, float, float]:
        return bark_vertex_color(pos, n, crown_z=crown_heart_z)

    _finalize_closed_shell(bm, faces, mat_idx, uv_layer, col_layer, uv_lookup, _col_fn)
    return spine_fn(crown_heart_z)


def add_sculpted_palm_frond(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    origin: Vector,
    azimuth: float,
    launch_pitch_deg: float,
    reach: float,
    apex_lift: float,
    tip_drop: float,
    max_half_w: float,
    base_thick: float,
    roll_deg: float,
    tier: str,
    seed: float,
    crown_boost: float = 0.0,
) -> None:
    """Build ONE bold sculpted closed-solid 3D arched palm frond with 3 broad
    feathered wing lobes, 2 crisp travel-poster notches, spear tip, and a
    6-vertex keeled V-wing cross-section (84 tris/frond, zero alpha cards).
    """
    ca, sa = math.cos(azimuth), math.sin(azimuth)
    out_dir = Vector((ca, sa, 0.0))
    side_dir = Vector((-sa, ca, 0.0))
    up_w = Vector((0.0, 0.0, 1.0))

    lp = math.radians(launch_pitch_deg)
    p0 = origin - out_dir * 0.07
    p1 = origin + out_dir * (reach * 0.28) + up_w * (math.sin(lp) * reach * 0.56 + apex_lift * 0.36)
    p2 = origin + out_dir * (reach * 0.72) + up_w * apex_lift
    p3 = origin + out_dir * reach + up_w * (apex_lift - tip_drop)

    bend = (hash1(seed, 1.9) - 0.5) * 0.22 * reach
    p2 = p2 + side_dir * (bend * 0.55)
    p3 = p3 + side_dir * bend

    # 7 cross-section stations + pointed spear end-cap = 3 full feathered lobes + 2 crisp notches
    # (s, env_width_scale, left_notch_mult, right_notch_mult, v_droop_scale, thick_scale)
    asym = 0.035 if hash1(seed, 4.3) > 0.5 else -0.035
    stations = [
        (0.00, 0.14, 1.00, 1.00, 0.00, 1.00),  # Embedded petiole root
        (0.14, 0.20, 1.00, 1.00, 0.08, 0.90),  # Stout petiole collar
        (0.29, 0.86, 1.00, 0.95, 0.62, 0.80),  # Lobe 1 (broad basal feather wing)
        (0.43, 0.94, 0.48, 0.54, 0.68, 0.72),  # Notch 1 (crisp graphic cut)
        (0.60, 1.00, 0.98, 1.00, 0.95, 0.64),  # Lobe 2 (hero widest mid wing)
        (0.75, 0.80, 0.48, 0.46, 0.76, 0.52),  # Notch 2 (outer feather indent)
        (0.89, 0.56, 1.00, 0.96, 0.55, 0.38),  # Lobe 3 (sweeping plume tapering to spear tip)
    ]

    roll_rad = math.radians(roll_deg)
    rings: list[list[bmesh.types.BMVert]] = []
    uv_lookup: dict[bmesh.types.BMVert, tuple[float, float]] = {}

    for si_idx, (s, w_env, ln_m, rn_m, droop_s, th_s) in enumerate(stations):
        s_clamped = clamp(s + (asym * 0.22 if 2 <= si_idx <= 5 else 0.0), 0.0, 0.96)
        c = eval_cubic(p0, p1, p2, p3, s_clamped)
        tang = eval_cubic_deriv(p0, p1, p2, p3, s_clamped).normalized()

        r_ax = tang.cross(up_w)
        if r_ax.length < 1e-4:
            r_ax = -side_dir
        else:
            r_ax.normalize()
        u_ax = r_ax.cross(tang).normalized()

        local_roll = roll_rad * smooth_step(0.10, 0.90, s_clamped)
        cr, sr = math.cos(local_roll), math.sin(local_roll)
        r_rot = r_ax * cr + u_ax * sr
        u_rot = -r_ax * sr + u_ax * cr

        w_l = max_half_w * w_env * ln_m
        w_r = max_half_w * w_env * rn_m

        h_top = base_thick * 0.56 * th_s
        h_bot = base_thick * 0.74 * th_s
        w_env_abs = max_half_w * w_env
        droop_l = (0.14 + 0.14 * s_clamped) * (0.65 * w_l + 0.35 * w_env_abs) * droop_s
        droop_r = (0.14 + 0.14 * s_clamped) * (0.65 * w_r + 0.35 * w_env_abs) * droop_s
        mid_lift_l = h_top * 0.65 - droop_l * 0.20
        mid_lift_r = h_top * 0.65 - droop_r * 0.20
        edge_drop_l = -droop_l - 0.015 * th_s
        edge_drop_r = -droop_r - 0.015 * th_s

        pts = [
            c + u_rot * h_top,                              # 0: top central rachis ridge
            c - r_rot * (w_l * 0.52) + u_rot * mid_lift_l,  # 1: left upper shoulder
            c - r_rot * w_l + u_rot * edge_drop_l,          # 2: left feathered blade edge
            c - u_rot * h_bot,                              # 3: bottom rachis keel
            c + r_rot * w_r + u_rot * edge_drop_r,          # 4: right feathered blade edge
            c + r_rot * (w_r * 0.52) + u_rot * mid_lift_r,  # 5: right upper shoulder
        ]
        u_coords = [0.02, 0.50, 0.98, 0.06, 0.98, 0.50]

        ring: list[bmesh.types.BMVert] = []
        for k, pt in enumerate(pts):
            v = bm.verts.new(pt)
            ring.append(v)
            uv_lookup[v] = (u_coords[k], clamp(0.04 + 0.90 * s_clamped, 0.02, 0.96))
        rings.append(ring)

    start_cap = p0 - eval_cubic_deriv(p0, p1, p2, p3, 0.0).normalized() * 0.04
    end_cap = p3 + eval_cubic_deriv(p0, p1, p2, p3, 1.0).normalized() * 0.05
    faces = _loft_closed_rings(
        bm,
        rings,
        start_cap_pt=start_cap,
        end_cap_pt=end_cap,
        uv_lookup=uv_lookup,
        start_uv=(0.04, 0.02),
        end_uv=(0.30, 0.98),
    )

    def _col_fn(pos: Vector, n: Vector) -> tuple[float, float, float, float]:
        dist = (pos - origin).length
        s_est = clamp(dist / max(reach, 0.5), 0.0, 1.0)
        return frond_vertex_color(pos, n, tier=tier, s_along=s_est, crown_boost=crown_boost)

    _finalize_closed_shell(bm, faces, mat_idx, uv_layer, col_layer, uv_lookup, _col_fn)


def add_date_cluster(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    crown_center: Vector,
    azimuth: float,
    scale: float,
    seed: float,
) -> None:
    """Build one hanging warm golden-amber date cluster underneath a crown:
    a curved closed 5-sided fruit stalk + 2 plump overlapping 6-sided teardrop
    date bunches (114 tris per cluster, 100% closed outward-wound solids).
    """
    ca, sa = math.cos(azimuth), math.sin(azimuth)
    out_dir = Vector((ca, sa, 0.0))
    side_dir = Vector((-sa, ca, 0.0))
    up_w = Vector((0.0, 0.0, 1.0))

    s0 = crown_center + Vector((0.0, 0.0, -0.15 * scale)) + out_dir * (0.09 * scale)
    s1 = crown_center + Vector((0.0, 0.0, -0.05 * scale)) + out_dir * (0.29 * scale)
    s2 = crown_center + Vector((0.0, 0.0, -0.30 * scale)) + out_dir * (0.40 * scale)
    s3 = crown_center + Vector((0.0, 0.0, -0.66 * scale)) + out_dir * (0.40 * scale)

    n_sides = 5
    n_steps = 2
    rings: list[list[bmesh.types.BMVert]] = []
    uv_lookup: dict[bmesh.types.BMVert, tuple[float, float]] = {}
    for i in range(n_steps + 1):
        t = i / n_steps
        c = eval_cubic(s0, s1, s2, s3, t)
        tang = eval_cubic_deriv(s0, s1, s2, s3, t).normalized()
        r_ax = -side_dir
        u_ax = r_ax.cross(tang).normalized()
        r = 0.044 * scale * (1.0 - 0.28 * t)
        ring: list[bmesh.types.BMVert] = []
        for si in range(n_sides):
            ang = math.tau * si / n_sides
            pt = c + (r_ax * math.cos(ang) + u_ax * math.sin(ang)) * r
            v = bm.verts.new(pt)
            ring.append(v)
            uv_lookup[v] = (si / n_sides, t)
        rings.append(ring)

    stalk_start_t = eval_cubic_deriv(s0, s1, s2, s3, 0.0).normalized()
    stalk_faces = _loft_closed_rings(
        bm,
        rings,
        start_cap_pt=s0 - stalk_start_t * 0.03,
        end_cap_pt=s3 + Vector((0.0, 0.0, -0.04 * scale)),
        uv_lookup=uv_lookup,
        start_uv=(0.5, 0.0),
        end_uv=(0.5, 1.0),
    )
    _finalize_closed_shell(bm, stalk_faces, mat_idx, uv_layer, col_layer, uv_lookup, dates_vertex_color)

    bunch_specs = [
        # (offset_out, offset_side, offset_z, rad, h_z, profile, bseed)
        (
            0.02 * scale,
            -0.03 * scale,
            -0.16 * scale,
            0.185 * scale,
            0.46 * scale,
            [(0.44, 0.36), (0.14, 0.92), (-0.16, 1.02), (-0.42, 0.50)],
            seed + 1.3,
        ),
        (
            0.07 * scale,
            0.12 * scale,
            -0.04 * scale,
            0.145 * scale,
            0.35 * scale,
            [(0.42, 0.42), (0.00, 1.00), (-0.40, 0.52)],
            seed + 3.7,
        ),
    ]

    b_sides = 6
    for d_out, d_side, d_z, rad, h_z, profile, bseed in bunch_specs:
        center = s3 + out_dir * d_out + side_dir * d_side + up_w * d_z
        b_rings: list[list[bmesh.types.BMVert]] = []
        b_uvs: dict[bmesh.types.BMVert, tuple[float, float]] = {}
        p1 = hash1(bseed, 3.1) * math.tau
        for z_f, r_f in profile:
            ring_b: list[bmesh.types.BMVert] = []
            for si in range(b_sides):
                ang = math.tau * si / b_sides
                bumpy = 1.0 + 0.10 * math.cos(3.0 * ang + p1 + z_f * 2.4)
                px = center.x + math.cos(ang) * rad * r_f * bumpy
                py = center.y + math.sin(ang) * rad * r_f * bumpy
                pz = center.z + z_f * h_z
                v = bm.verts.new(Vector((px, py, pz)))
                ring_b.append(v)
                b_uvs[v] = (si / b_sides, clamp(0.5 + z_f, 0.04, 0.96))
            b_rings.append(ring_b)

        b_faces = _loft_closed_rings(
            bm,
            b_rings,
            start_cap_pt=center + Vector((0.0, 0.0, 0.52 * h_z)),
            end_cap_pt=center + Vector((0.0, 0.0, -0.54 * h_z)),
            uv_lookup=b_uvs,
            start_uv=(0.5, 0.96),
            end_uv=(0.5, 0.04),
        )
        _finalize_closed_shell(bm, b_faces, mat_idx, uv_layer, col_layer, b_uvs, dates_vertex_color)


def add_basal_agave_rosette(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
) -> None:
    """Small sculpted 3D basal desert agave / oasis fern rosette (7 closed diamond-section
    curved succulent blades, 24 tris each = 168 tris total) anchoring the shared root mound.
    """
    up_w = Vector((0.0, 0.0, 1.0))
    n_blades = 7
    for i in range(n_blades):
        az = math.tau * i / n_blades + 0.26 + (hash1(i, 511.0) - 0.5) * 0.22
        ca, sa = math.cos(az), math.sin(az)
        out_dir = Vector((ca, sa, 0.0))
        side_dir = Vector((-sa, ca, 0.0))

        # Place rosette bases snugly around the elliptical root mound perimeter
        base = Vector((ca * 0.36, sa * 0.28, 0.04))
        length = 1.05 + 0.28 * hash1(i, 521.0)
        lift = 0.72 + 0.26 * hash1(i, 533.0)
        tip_h = 0.56 + 0.24 * hash1(i, 541.0)

        p0 = base
        p1 = base + out_dir * (length * 0.35) + up_w * (lift * 0.88)
        p2 = base + out_dir * (length * 0.78) + up_w * lift
        p3 = base + out_dir * length + up_w * tip_h

        # 3 rings of 4-vertex solid diamond cross-section + pointed start/end caps (24 tris/blade)
        blade_stations = [
            (0.05, 0.14, 0.058),
            (0.45, 0.175, 0.052),
            (0.82, 0.095, 0.032),
        ]
        rings: list[list[bmesh.types.BMVert]] = []
        uv_lookup: dict[bmesh.types.BMVert, tuple[float, float]] = {}
        for s, half_w, half_t in blade_stations:
            c = eval_cubic(p0, p1, p2, p3, s)
            tang = eval_cubic_deriv(p0, p1, p2, p3, s).normalized()
            r_ax = tang.cross(up_w)
            if r_ax.length < 1e-4:
                r_ax = -side_dir
            else:
                r_ax.normalize()
            u_ax = r_ax.cross(tang).normalized()

            pts = [
                c + u_ax * half_t,        # top ridge
                c - r_ax * half_w,        # left margin
                c - u_ax * (half_t * 1.15),  # bottom keel
                c + r_ax * half_w,        # right margin
            ]
            u_coords = [0.05, 0.92, 0.10, 0.92]
            ring: list[bmesh.types.BMVert] = []
            for k, pt in enumerate(pts):
                v = bm.verts.new(pt)
                ring.append(v)
                uv_lookup[v] = (u_coords[k], clamp(s, 0.04, 0.96))
            rings.append(ring)

        faces = _loft_closed_rings(
            bm,
            rings,
            start_cap_pt=p0 - Vector((0.0, 0.0, 0.08)),
            end_cap_pt=p3 + eval_cubic_deriv(p0, p1, p2, p3, 1.0).normalized() * 0.05,
            uv_lookup=uv_lookup,
            start_uv=(0.10, 0.02),
            end_uv=(0.30, 0.98),
        )

        def _col_fn(pos: Vector, n: Vector, b=base, L=length) -> tuple[float, float, float, float]:
            s_est = clamp((pos - b).length / max(L, 0.4), 0.0, 1.0)
            return agave_vertex_color(pos, n, s_est)

        _finalize_closed_shell(bm, faces, mat_idx, uv_layer, col_layer, uv_lookup, _col_fn)


# ---------------------------------------------------------------------------
# Materials (100% OPAQUE single-sided matte textured PBR, specularFactor = 0.0)
# ---------------------------------------------------------------------------


def make_textured_matte_material(name: str, tex_path: str) -> bpy.types.Material:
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


# ---------------------------------------------------------------------------
# Assemble pp_palm_oasis_2
# ---------------------------------------------------------------------------


def build_palm_oasis_2(
    bark_tex_path: str,
    frond_tex_path: str,
    dates_tex_path: str,
) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    MAT_BARK = 0
    MAT_FROND = 1
    MAT_DATES = 2

    # 1. Shared flared buried root mound (Z = -2.00 m .. +0.56 m)
    add_shared_root_mound(bm, uv_layer, col_layer, MAT_BARK)

    # 2. Primary leaning ringed trunk (crown heart at Z ~ 7.08 m, crown top ~ 8.62 m)
    primary_z = [
        -2.00, -1.00, 0.00,
        0.70, 1.42, 2.14, 2.86, 3.58, 4.30, 5.02, 5.74, 6.42,
        6.92, 7.28,
    ]
    crown_primary = add_ringed_palm_trunk(
        bm,
        uv_layer,
        col_layer,
        MAT_BARK,
        spine_fn=primary_trunk_spine,
        z_samples=primary_z,
        r_buried=0.45,
        r_ground=0.31,
        r_top_shaft=0.19,
        r_crown_swell=0.33,
        crown_start_z=6.42,
        crown_peak_z=6.94,
        crown_heart_z=7.08,
        n_sides=10,
    )

    # 3. Secondary opposite-leaning ringed trunk (crown heart at Z ~ 4.90 m, crown top ~ 6.20 m)
    secondary_z = [
        -2.00, -1.00, 0.00,
        0.66, 1.34, 2.02, 2.70, 3.38, 4.06,
        4.66, 5.06,
    ]
    crown_secondary = add_ringed_palm_trunk(
        bm,
        uv_layer,
        col_layer,
        MAT_BARK,
        spine_fn=secondary_trunk_spine,
        z_samples=secondary_z,
        r_buried=0.38,
        r_ground=0.26,
        r_top_shaft=0.165,
        r_crown_swell=0.28,
        crown_start_z=4.22,
        crown_peak_z=4.74,
        crown_heart_z=4.90,
        n_sides=10,
    )

    # 4. Primary Crown: 13 bold sculpted closed-solid fronds in 3 tiers (peaking ~8.60 m)
    # Tier 1: Upper Upright Fountain (4 fronds)
    for i in range(4):
        az = math.tau * i / 4.0 + 0.35 + (hash1(i, 11.0) - 0.5) * 0.24
        reach = 1.82 + 0.18 * hash1(i, 13.0)
        apex_lift = 1.50 + 0.16 * hash1(i, 17.0)  # 6.98 + 0.12 + ~1.55 -> ~8.62 m
        tip_drop = 0.54 + 0.20 * hash1(i, 19.0)
        add_sculpted_palm_frond(
            bm,
            uv_layer,
            col_layer,
            MAT_FROND,
            origin=crown_primary + Vector((0.0, 0.0, 0.12)),
            azimuth=az,
            launch_pitch_deg=70.0 + 6.0 * (hash1(i, 23.0) - 0.5),
            reach=reach,
            apex_lift=apex_lift,
            tip_drop=tip_drop,
            max_half_w=0.42 + 0.04 * hash1(i, 29.0),
            base_thick=0.095,
            roll_deg=(hash1(i, 31.0) - 0.5) * 18.0,
            tier="upper",
            seed=1100.0 + i * 7.3,
            crown_boost=0.02,
        )

    # Tier 2: Mid Wide Sweeping Arc (5 hero fronds)
    for i in range(5):
        az = math.tau * i / 5.0 + 0.08 + (hash1(i, 41.0) - 0.5) * 0.18
        reach = 2.52 + 0.18 * (hash1(i, 43.0) - 0.5)
        apex_lift = 1.12 + 0.20 * hash1(i, 47.0)
        tip_drop = 1.48 + 0.26 * hash1(i, 53.0)
        add_sculpted_palm_frond(
            bm,
            uv_layer,
            col_layer,
            MAT_FROND,
            origin=crown_primary + Vector((0.0, 0.0, 0.02)),
            azimuth=az,
            launch_pitch_deg=42.0 + 7.0 * (hash1(i, 59.0) - 0.5),
            reach=reach,
            apex_lift=apex_lift,
            tip_drop=tip_drop,
            max_half_w=0.47 + 0.04 * hash1(i, 61.0),
            base_thick=0.104,
            roll_deg=(hash1(i, 67.0) - 0.5) * 20.0,
            tier="mid",
            seed=1200.0 + i * 9.1,
            crown_boost=0.01,
        )

    # Tier 3: Lower Gently Drooping Skirt (4 fronds)
    for i in range(4):
        az = math.tau * (i + 0.5) / 4.0 + 0.22 + (hash1(i, 71.0) - 0.5) * 0.20
        reach = 2.18 + 0.16 * (hash1(i, 73.0) - 0.5)
        apex_lift = 0.44 + 0.16 * hash1(i, 79.0)
        tip_drop = 1.72 + 0.28 * hash1(i, 83.0)
        add_sculpted_palm_frond(
            bm,
            uv_layer,
            col_layer,
            MAT_FROND,
            origin=crown_primary + Vector((0.0, 0.0, -0.10)),
            azimuth=az,
            launch_pitch_deg=18.0 + 7.0 * (hash1(i, 89.0) - 0.5),
            reach=reach,
            apex_lift=apex_lift,
            tip_drop=tip_drop,
            max_half_w=0.43 + 0.04 * hash1(i, 97.0),
            base_thick=0.098,
            roll_deg=(hash1(i, 101.0) - 0.5) * 22.0,
            tier="lower",
            seed=1300.0 + i * 11.7,
        )

    # 5. Secondary Companion Crown: 12 bold sculpted closed-solid fronds in 3 tiers (peaking ~6.22 m)
    # Tier 1: Upper Upright Fountain (4 fronds)
    for i in range(4):
        az = math.tau * i / 4.0 + 0.62 + (hash1(i, 211.0) - 0.5) * 0.24
        reach = 1.50 + 0.16 * hash1(i, 213.0)
        apex_lift = 1.18 + 0.14 * hash1(i, 217.0)  # 4.92 + 0.10 + ~1.22 -> ~6.22 m
        tip_drop = 0.46 + 0.18 * hash1(i, 219.0)
        add_sculpted_palm_frond(
            bm,
            uv_layer,
            col_layer,
            MAT_FROND,
            origin=crown_secondary + Vector((0.0, 0.0, 0.10)),
            azimuth=az,
            launch_pitch_deg=68.0 + 6.0 * (hash1(i, 223.0) - 0.5),
            reach=reach,
            apex_lift=apex_lift,
            tip_drop=tip_drop,
            max_half_w=0.36 + 0.04 * hash1(i, 229.0),
            base_thick=0.085,
            roll_deg=(hash1(i, 231.0) - 0.5) * 18.0,
            tier="upper",
            seed=2100.0 + i * 7.7,
            crown_boost=-0.01,
        )

    # Tier 2: Mid Wide Sweeping Arc (4 fronds)
    for i in range(4):
        az = math.tau * i / 4.0 + 0.24 + (hash1(i, 241.0) - 0.5) * 0.18
        reach = 2.08 + 0.16 * (hash1(i, 243.0) - 0.5)
        apex_lift = 0.90 + 0.18 * hash1(i, 247.0)
        tip_drop = 1.24 + 0.22 * hash1(i, 253.0)
        add_sculpted_palm_frond(
            bm,
            uv_layer,
            col_layer,
            MAT_FROND,
            origin=crown_secondary + Vector((0.0, 0.0, 0.01)),
            azimuth=az,
            launch_pitch_deg=40.0 + 7.0 * (hash1(i, 259.0) - 0.5),
            reach=reach,
            apex_lift=apex_lift,
            tip_drop=tip_drop,
            max_half_w=0.41 + 0.04 * hash1(i, 261.0),
            base_thick=0.092,
            roll_deg=(hash1(i, 267.0) - 0.5) * 20.0,
            tier="mid",
            seed=2200.0 + i * 9.3,
            crown_boost=-0.02,
        )

    # Tier 3: Lower Gently Drooping Skirt (4 fronds)
    for i in range(4):
        az = math.tau * (i + 0.5) / 4.0 + 0.40 + (hash1(i, 271.0) - 0.5) * 0.20
        reach = 1.82 + 0.14 * (hash1(i, 273.0) - 0.5)
        apex_lift = 0.36 + 0.14 * hash1(i, 279.0)
        tip_drop = 1.44 + 0.24 * hash1(i, 283.0)
        add_sculpted_palm_frond(
            bm,
            uv_layer,
            col_layer,
            MAT_FROND,
            origin=crown_secondary + Vector((0.0, 0.0, -0.08)),
            azimuth=az,
            launch_pitch_deg=16.0 + 7.0 * (hash1(i, 289.0) - 0.5),
            reach=reach,
            apex_lift=apex_lift,
            tip_drop=tip_drop,
            max_half_w=0.38 + 0.03 * hash1(i, 297.0),
            base_thick=0.088,
            roll_deg=(hash1(i, 301.0) - 0.5) * 22.0,
            tier="lower",
            seed=2300.0 + i * 11.3,
            crown_boost=-0.02,
        )

    # 6. Hanging golden-amber date clusters (2 under primary crown, 2 under secondary crown)
    for di, daz in enumerate([math.radians(-42.0), math.radians(142.0)]):
        add_date_cluster(
            bm,
            uv_layer,
            col_layer,
            MAT_DATES,
            crown_center=crown_primary,
            azimuth=daz,
            scale=0.96,
            seed=1400.0 + di * 13.3,
        )
    for di, daz in enumerate([math.radians(-128.0), math.radians(58.0)]):
        add_date_cluster(
            bm,
            uv_layer,
            col_layer,
            MAT_DATES,
            crown_center=crown_secondary,
            azimuth=daz,
            scale=0.84,
            seed=2400.0 + di * 15.7,
        )

    # 7. Small sculpted basal desert agave rosette around the shared flared root mound
    add_basal_agave_rosette(bm, uv_layer, col_layer, MAT_FROND)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    if mesh.uv_layers:
        mesh.uv_layers.active = mesh.uv_layers[0]

    mat_bark = make_textured_matte_material("Palm_Oasis_2_Bark", bark_tex_path)
    mat_frond = make_textured_matte_material("Palm_Oasis_2_Frond", frond_tex_path)
    mat_dates = make_textured_matte_material("Palm_Oasis_2_Dates", dates_tex_path)
    mesh.materials.append(mat_bark)
    mesh.materials.append(mat_frond)
    mesh.materials.append(mat_dates)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)

    # Selective sharp creases only on crisp frond blade edges and flat root caps
    mod = obj.modifiers.new("EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(48.0)
    mod.use_edge_sharp = False

    return obj


# ---------------------------------------------------------------------------
# Export & strict glTF closed-shell verification
# ---------------------------------------------------------------------------


def _read_vec3_accessor(doc: dict, blob: bytes, acc_idx: int) -> list[tuple[float, float, float]]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 12)
    return [struct.unpack_from("<3f", blob, start + i * stride) for i in range(acc["count"])]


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


def _read_color0_accessor(doc: dict, blob: bytes, acc_idx: int) -> list[tuple[float, float, float]]:
    cacc = doc["accessors"][acc_idx]
    cbv = doc["bufferViews"][cacc["bufferView"]]
    cstart = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
    ctype = cacc["componentType"]
    comps = 4 if cacc["type"] == "VEC4" else 3
    out: list[tuple[float, float, float]] = []
    if ctype == 5123:
        cstride = cbv.get("byteStride", comps * 2)
        for i in range(cacc["count"]):
            vals = struct.unpack_from(f"<{comps}H", blob, cstart + i * cstride)
            out.append((vals[0] / 65535.0, vals[1] / 65535.0, vals[2] / 65535.0))
    elif ctype == 5126:
        cstride = cbv.get("byteStride", comps * 4)
        for i in range(cacc["count"]):
            vals = struct.unpack_from(f"<{comps}f", blob, cstart + i * cstride)
            out.append((vals[0], vals[1], vals[2]))
    elif ctype == 5121:
        cstride = cbv.get("byteStride", comps)
        for i in range(cacc["count"]):
            vals = struct.unpack_from(f"<{comps}B", blob, cstart + i * cstride)
            out.append((vals[0] / 255.0, vals[1] / 255.0, vals[2] / 255.0))
    return out


def export_and_verify(obj: bpy.types.Object) -> dict:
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

    # Fix image URIs to point cleanly at ../textures/palm_oasis_2_*.png and remove any stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        name_l = (img.get("name", "") + " " + old).lower()
        if "bark" in name_l:
            chosen = BARK_TEX_NAME
        elif "date" in name_l:
            chosen = DATES_TEX_NAME
        else:
            chosen = FROND_TEX_NAME
        img["uri"] = f"../textures/{chosen}"
        img["name"] = chosen
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    exts_used = set(doc.get("extensionsUsed", []))
    exts_used.add("KHR_materials_specular")
    doc["extensionsUsed"] = sorted(exts_used)

    for mat in doc.get("materials", []):
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    total_tris = 0
    total_verts = 0
    c0_min = 1.0
    c0_max = 0.0
    has_uv = True
    has_c0 = True
    has_c1 = False
    normal_mismatches = 0
    all_tris: list[
        tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]
    ] = []

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            pts = _read_vec3_accessor(doc, blob, attrs["POSITION"])
            nrms = _read_vec3_accessor(doc, blob, attrs["NORMAL"])
            total_verts += len(pts)
            for p in pts:
                for k in range(3):
                    mins[k] = min(mins[k], p[k])
                    maxs[k] = max(maxs[k], p[k])
            if "indices" in prim:
                idxs = _read_indices_accessor(doc, blob, prim["indices"])
            else:
                idxs = list(range(len(pts)))
            ntris = len(idxs) // 3
            total_tris += ntris
            for ti in range(ntris):
                i0, i1, i2 = idxs[3 * ti], idxs[3 * ti + 1], idxs[3 * ti + 2]
                p0, p1, p2 = pts[i0], pts[i1], pts[i2]
                n0, n1, n2 = nrms[i0], nrms[i1], nrms[i2]
                e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
                e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
                fn = (
                    e1[1] * e2[2] - e1[2] * e2[1],
                    e1[2] * e2[0] - e1[0] * e2[2],
                    e1[0] * e2[1] - e1[1] * e2[0],
                )
                navg = (n0[0] + n1[0] + n2[0], n0[1] + n1[1] + n2[1], n0[2] + n1[2] + n2[2])
                if fn[0] * navg[0] + fn[1] * navg[1] + fn[2] * navg[2] < 0.0:
                    normal_mismatches += 1
                all_tris.append((p0, p1, p2))

            if "TEXCOORD_0" not in attrs:
                has_uv = False
            if "COLOR_0" in attrs:
                cols = _read_color0_accessor(doc, blob, attrs["COLOR_0"])
                for r, g, b in cols:
                    c0_min = min(c0_min, r, g, b)
                    c0_max = max(c0_max, r, g, b)
            else:
                has_c0 = False
            if "COLOR_1" in attrs:
                has_c1 = True

    # Audit every welded closed manifold sub-shell for consistent outward winding
    def _vkey(v: tuple[float, float, float]) -> tuple[float, float, float]:
        return (round(v[0], 4), round(v[1], 4), round(v[2], 4))

    edge_to_tris: dict[tuple, list[int]] = defaultdict(list)
    tri_keys = []
    for ti, (p0, p1, p2) in enumerate(all_tris):
        k0, k1, k2 = _vkey(p0), _vkey(p1), _vkey(p2)
        tri_keys.append((k0, k1, k2))
        for a, b in ((k0, k1), (k1, k2), (k2, k0)):
            edge_to_tris[(a, b) if a < b else (b, a)].append(ti)

    visited = [False] * len(all_tris)
    closed_shells = 0
    open_shells = 0
    inverted_shells = 0
    non_oriented_shells = 0

    for ti in range(len(all_tris)):
        if visited[ti]:
            continue
        q: deque[int] = deque([ti])
        visited[ti] = True
        comp: list[int] = []
        while q:
            cur = q.popleft()
            comp.append(cur)
            k0, k1, k2 = tri_keys[cur]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                for nb in edge_to_tris[(a, b) if a < b else (b, a)]:
                    if not visited[nb]:
                        visited[nb] = True
                        q.append(nb)

        undir: dict[tuple, int] = defaultdict(int)
        direc: dict[tuple, int] = defaultdict(int)
        vol6 = 0.0
        for cti in comp:
            p0, p1, p2 = all_tris[cti]
            k0, k1, k2 = tri_keys[cti]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                direc[(a, b)] += 1
                undir[(a, b) if a < b else (b, a)] += 1
            cx = p1[1] * p2[2] - p1[2] * p2[1]
            cy = p1[2] * p2[0] - p1[0] * p2[2]
            cz = p1[0] * p2[1] - p1[1] * p2[0]
            vol6 += p0[0] * cx + p0[1] * cy + p0[2] * cz

        if all(cnt == 2 for cnt in undir.values()):
            closed_shells += 1
            if not all(direc[(b, a)] == direc[(a, b)] for (a, b) in direc):
                non_oriented_shells += 1
            if vol6 < -1e-9:
                inverted_shells += 1
        else:
            open_shells += 1

    assert has_uv, "Missing TEXCOORD_0"
    assert has_c0, "Missing COLOR_0"
    assert not has_c1, "Unexpected COLOR_1"
    assert c0_min >= 0.27, f"COLOR_0 linear floor violated: {c0_min:.4f} < 0.27"
    assert normal_mismatches == 0, f"Triangle normal mismatches: {normal_mismatches}"
    assert non_oriented_shells == 0, f"Non-oriented closed shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"Inverted closed shells: {inverted_shells}"
    assert open_shells == 0, f"Unexpected open shells: {open_shells}"

    return {
        "gltf_path": path,
        "textures": [img.get("uri") for img in doc.get("images", [])],
        "triangles": total_tris,
        "vertices": total_verts,
        "aabb_min_gltf_y_up": [round(v, 3) for v in mins],
        "aabb_max_gltf_y_up": [round(v, 3) for v in maxs],
        "width_x_m": round(maxs[0] - mins[0], 3),
        "depth_z_m": round(maxs[2] - mins[2], 3),
        "height_above_ground_m": round(maxs[1], 3),
        "buried_root_depth_m": round(mins[1], 3),
        "total_height_m": round(maxs[1] - mins[1], 3),
        "color0_linear_min": round(c0_min, 4),
        "color0_linear_max": round(c0_max, 4),
        "closed_shells": closed_shells,
        "open_shells": open_shells,
        "inverted_shells": inverted_shells,
        "non_oriented_shells": non_oriented_shells,
        "normal_mismatches": normal_mismatches,
    }


# ---------------------------------------------------------------------------
# Fast 3-quarter Cycles draft preview (800x600)
# ---------------------------------------------------------------------------


def _make_studio_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return mat


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam.location = loc
    forward = (target - loc).normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def render_draft_preview(obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, PREVIEW_NAME)

    scene = bpy.context.scene
    scene.render.resolution_x = 800
    scene.render.resolution_y = 600
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True

    # Desert day palette sky backdrop (#8EB0CC -> warm pale haze)
    world = scene.world or bpy.data.worlds.new("PalmDraftWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_to_linear_rgba("#C8D8E6")
        bg.inputs[1].default_value = 0.85

    # Warm desert valley sand ground plane at Z = 0.0
    bpy.ops.mesh.primitive_plane_add(size=70.0, location=(0.0, 0.0, 0.0))
    gnd = bpy.context.active_object
    gnd.name = "_prev_desert_ground"
    gnd.data.materials.append(_make_studio_mat("_prev_sand", hex_to_linear_rgba("#C99B6E")))

    # Desert sun + cool sky fill
    sun_data = bpy.data.lights.new("_prev_sun", type="SUN")
    sun_data.energy = 3.4
    sun_data.color = (1.0, 0.94, 0.82)
    sun_data.angle = math.radians(2.5)
    sun = bpy.data.objects.new("_prev_sun", sun_data)
    sun.rotation_euler = (math.radians(46), math.radians(14), math.radians(-38))
    bpy.context.collection.objects.link(sun)

    fill_data = bpy.data.lights.new("_prev_fill", type="SUN")
    fill_data.energy = 0.95
    fill_data.color = (0.80, 0.89, 1.0)
    fill = bpy.data.objects.new("_prev_fill", fill_data)
    fill.rotation_euler = (math.radians(60), math.radians(-12), math.radians(135))
    bpy.context.collection.objects.link(fill)

    cam_data = bpy.data.cameras.new("_prev_cam")
    cam_data.lens = 40.0
    cam = bpy.data.objects.new("_prev_cam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    bpy.context.view_layer.update()
    # 3-quarter hero view framing both diverging trunks, full dual crowns, basal agave & ground contact
    _aim_camera(cam, Vector((5.8, -16.2, 5.4)), Vector((0.0, 0.0, 4.35)))
    scene.render.filepath = out_path
    bpy.ops.render.render(write_still=True)
    return out_path


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    os.makedirs(TEX_DIR, exist_ok=True)

    bark_tex_path = os.path.join(TEX_DIR, BARK_TEX_NAME)
    frond_tex_path = os.path.join(TEX_DIR, FROND_TEX_NAME)
    dates_tex_path = os.path.join(TEX_DIR, DATES_TEX_NAME)

    bark_stats = generate_palm_bark_texture(bark_tex_path)
    frond_stats = generate_palm_frond_texture(frond_tex_path)
    dates_stats = generate_palm_dates_texture(dates_tex_path)

    obj = build_palm_oasis_2(bark_tex_path, frond_tex_path, dates_tex_path)
    gltf_stats = export_and_verify(obj)
    preview_path = render_draft_preview(obj)

    print("=== pp_palm_oasis_2 Pass 1 Draft Stats ===")
    print(
        json.dumps(
            {
                "bark_texture": bark_stats,
                "frond_texture": frond_stats,
                "dates_texture": dates_stats,
                "gltf": gltf_stats,
                "preview": preview_path,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
