# SPDX-License-Identifier: CC0-1.0
"""Pass 1 (Draft / Blockout) for `pp_palm_oasis_1` (Sculpted Matte Desert Date Palm).

Authors a Stylized Graphic Travel-Poster desert date palm for the Redrock Caldera
desert course (`docs/art-direction.md`, `docs/blender-assets.md`):
- ZERO alpha-tested frond cards: 16 bold, sculpted closed-solid 3D arched palm
  fronds arranged in 3 tiers (upper upright fountain, mid wide sweeping arc,
  lower gently drooping skirt) with notched/feathered solid silhouettes.
- Gently sweeping S-curved ringed trunk (`r ~= 0.34 m` at Z = 0 tapering to
  `0.21 m` at crown shaft), flared buried root anchor extending cleanly down to
  `Z = -2.00 m` (closed bottom cap) for 35-deg slope grounding.
- 3 hanging warm golden-amber date clusters nestled underneath the crown.
- Three 512x512 seamless matte procedural textures (`palm_oasis_1_*.png`) with
  sRGB luminance strictly in 0.18..0.88, roughness = 0.96, metallic = 0.0,
  specularFactor = 0.0, doubleSided = false.
- Per-shell outward winding enforcement and exported glTF verification
  guaranteeing 0 inverted closed shells and linear COLOR_0 >= 0.27.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_palm_oasis_1.py"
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

ASSET_ID = "pp_palm_oasis_1"
BARK_TEX_NAME = "palm_oasis_1_bark.png"
FROND_TEX_NAME = "palm_oasis_1_frond.png"
DATES_TEX_NAME = "palm_oasis_1_dates.png"
PREVIEW_NAME = "pp_palm_oasis_1_draft.png"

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
            u, v, fx * (1 << oi), fy * (1 << oi), seed + oi * 41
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
    Clean travel-poster horizontal leaf-scar rings with soft diamond boot weave
    and sun-baked canyon ochre/taupe tones (zero harsh photo grit).
    """
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float32)
    u, v = np.meshgrid(lin, lin)

    # Gentle organic wave in horizontal leaf-scar rings (periodic in U and V)
    ring_warp = (_fbm_periodic_2d(u, v, 4, 4, 2, seed=301) - 0.5) * 0.032
    ring_phase = (v * 8.0 + ring_warp) % 1.0

    # Asymmetric stepped leaf-scar profile: warm sunlit upper rim, soft shaded groove below
    ring_crest = np.exp(-((ring_phase - 0.68) ** 2) / 0.038).astype(np.float32)
    ring_groove = np.exp(-((ring_phase - 0.14) ** 2) / 0.024).astype(np.float32)

    # Subtle staggered diamond palm-boot scallops (low-frequency graphic texture)
    diag_a = np.sin(math.tau * (u * 5.0 + v * 8.0))
    diag_b = np.sin(math.tau * (u * 5.0 - v * 8.0))
    diamond = 0.5 + 0.5 * (diag_a * diag_b)

    macro = _fbm_periodic_2d(u, v, 3, 5, 3, seed=317)
    fiber = _fbm_periodic_2d(u, v, 14, 6, 2, seed=331)

    tone = np.clip(
        0.46
        + 0.24 * ring_crest
        - 0.24 * ring_groove
        + (diamond - 0.5) * 0.14
        + (macro - 0.5) * 0.16
        + (fiber - 0.5) * 0.08,
        0.0,
        1.0,
    )

    # Warm desert palm bark palette: canyon-umber shadow -> sun-baked tan -> bleached ochre rim
    c_shadow = np.array([0.39, 0.28, 0.21], dtype=np.float32)
    c_mid = np.array([0.55, 0.42, 0.31], dtype=np.float32)
    c_light = np.array([0.69, 0.56, 0.42], dtype=np.float32)

    t1 = np.clip(tone / 0.50, 0.0, 1.0)[..., None]
    t2 = np.clip((tone - 0.50) / 0.50, 0.0, 1.0)[..., None]
    rgb = np.where(
        tone[..., None] < 0.50,
        c_shadow * (1.0 - t1) + c_mid * t1,
        c_mid * (1.0 - t2) + c_light * t2,
    )
    return _save_srgb_png(rgb, filepath)


def generate_palm_frond_texture(filepath: str) -> dict:
    """512x512 matte sunlit sage-emerald palm frond texture.
    UV convention on fronds:
      U = 0.0 at central rachis ridge -> 1.0 at outer leaflet blade margin
      V = 0.0 at crown petiole base -> 1.0 at arching frond tip
    Provides a warm sunlit olive rachis fading smoothly into rich oasis sage-emerald
    with soft diagonal chevron leaflet ribs (zero thin shimmering lines).
    """
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float32)
    u, v = np.meshgrid(lin, lin)

    macro = _fbm_periodic_2d(u, v, 4, 4, 2, seed=409)
    soft_grain = _fbm_periodic_2d(u, v, 8, 12, 2, seed=421)

    # Warm golden-olive central rachis band near U = 0
    rachis_mask = np.clip(1.0 - (u / 0.24), 0.0, 1.0)
    rachis_mask = rachis_mask * rachis_mask * (3.0 - 2.0 * rachis_mask)

    # Gentle diagonal leaflet-rib tonal waves sweeping outward from rachis
    rib_wave = 0.5 + 0.5 * np.sin(math.tau * (v * 9.0 - u * 2.4))
    rib_env = np.clip((u - 0.10) / 0.25, 0.0, 1.0) * (1.0 - 0.35 * np.clip((u - 0.78) / 0.22, 0.0, 1.0))

    # Sunlit lift toward the arching middle and outer tip of the frond
    tip_lift = np.clip(v * 0.85 + 0.15, 0.0, 1.0)
    tone = np.clip(
        0.34
        + 0.24 * tip_lift
        + (rib_wave - 0.5) * 0.16 * rib_env
        + (macro - 0.5) * 0.18
        + (soft_grain - 0.5) * 0.08,
        0.0,
        1.0,
    )

    # Desert-harmonized oasis palm green: deep cool oasis emerald -> sage-emerald -> sunlit olive-jade
    c_deep = np.array([0.24, 0.42, 0.29], dtype=np.float32)
    c_mid = np.array([0.35, 0.55, 0.35], dtype=np.float32)
    c_sun = np.array([0.49, 0.66, 0.41], dtype=np.float32)
    c_rachis = np.array([0.59, 0.64, 0.37], dtype=np.float32)

    t1 = np.clip(tone / 0.50, 0.0, 1.0)[..., None]
    t2 = np.clip((tone - 0.50) / 0.50, 0.0, 1.0)[..., None]
    rgb = np.where(
        tone[..., None] < 0.50,
        c_deep * (1.0 - t1) + c_mid * t1,
        c_mid * (1.0 - t2) + c_sun * t2,
    )

    rm = (rachis_mask * 0.78)[..., None]
    rgb = rgb * (1.0 - rm) + c_rachis * rm
    return _save_srgb_png(rgb, filepath)


def generate_palm_dates_texture(filepath: str) -> dict:
    """512x512 seamless warm golden-amber date cluster texture.
    Painterly dappled amber/honey date drupes with soft terracotta shadows.
    """
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float32)
    u, v = np.meshgrid(lin, lin)

    # Soft periodic berry/drupe cluster modulation (bold low-frequency graphic dots)
    gx = 10.0
    gy = 12.0
    row_shift = 0.5 * (np.floor(v * gy) % 2.0)
    cu = (u * gx + row_shift) % 1.0 - 0.5
    cv = (v * gy) % 1.0 - 0.5
    dist2 = (cu * 1.15) ** 2 + (cv * 0.95) ** 2
    drupe = np.clip(1.0 - dist2 * 2.8, 0.0, 1.0)
    drupe = drupe * drupe * (3.0 - 2.0 * drupe)

    macro = _fbm_periodic_2d(u, v, 4, 4, 2, seed=503)
    tone = np.clip(0.24 + 0.52 * drupe + (macro - 0.5) * 0.24 + 0.10 * v, 0.0, 1.0)

    c_deep = np.array([0.55, 0.31, 0.15], dtype=np.float32)
    c_amber = np.array([0.78, 0.51, 0.20], dtype=np.float32)
    c_honey = np.array([0.89, 0.68, 0.31], dtype=np.float32)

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


def bark_vertex_color(pos: Vector, normal: Vector) -> tuple[float, float, float, float]:
    sun_dir = Vector((0.46, -0.34, 0.82)).normalized()
    sun_dot = clamp(normal.dot(sun_dir), -1.0, 1.0)
    height_t = smooth_step(-1.8, 8.2, pos.z)
    # Soft warm-shaded root collar, brighter sunlit upper ringed shaft, slight shadow right under crown
    under_crown = smooth_step(7.4, 8.45, pos.z) * 0.07
    v = 0.66 + 0.16 * height_t + 0.13 * (0.5 + 0.5 * sun_dot) - under_crown
    v = clamp(v, 0.60, 0.96)
    return (
        clamp(v * 1.02, 0.60, 0.97),
        clamp(v * 0.99, 0.59, 0.95),
        clamp(v * 0.94, 0.58, 0.92),
        1.0,
    )


def frond_vertex_color(
    pos: Vector,
    normal: Vector,
    tier: str,
    s_along: float,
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

    # Clear sunlit top vs cool desert-shadow underside separation (still >= 0.60 sRGB)
    val = base + 0.10 * (0.5 + 0.5 * sun_dot) + 0.09 * (0.5 + 0.5 * up_dot)
    val = clamp(val, 0.60, 0.99)
    warm = clamp(0.45 * max(0.0, up_dot) + 0.55 * max(0.0, sun_dot), 0.0, 1.0)
    return (
        clamp(val * (0.94 + 0.09 * warm), 0.59, 1.00),
        clamp(val * (1.01 + 0.02 * warm), 0.61, 1.00),
        clamp(val * (0.95 - 0.06 * warm), 0.58, 0.95),
        1.0,
    )


def dates_vertex_color(pos: Vector, normal: Vector) -> tuple[float, float, float, float]:
    sun_dir = Vector((0.46, -0.34, 0.82)).normalized()
    sun_dot = clamp(normal.dot(sun_dir), -1.0, 1.0)
    v = clamp(0.74 + 0.16 * (0.5 + 0.5 * sun_dot) + 0.05 * clamp(normal.z, -1.0, 1.0), 0.64, 0.98)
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

    # Compute local outward vertex normals strictly from this shell's faces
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
    with triangulated start/end caps. Winding is explicitly consistent; caller runs
    `_finalize_closed_shell` to guarantee outward orientation.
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


def trunk_spine_pos(z: float) -> Vector:
    """Gentle sweeping S-curve oasis palm trunk centerline from Z = -2.0 m to Z = 8.65 m."""
    if z <= 0.0:
        # Grounded vertical buried root column below datum
        return Vector((0.0, 0.0, z))
    t = clamp(z / 8.65, 0.0, 1.0)
    # Graceful desert wind-swept S-curve: sweeps gently out toward +X in lower/mid shaft,
    # then curves smoothly back upright into the proud crown heart
    x = 0.56 * math.sin(t * math.pi * 0.96) + 0.22 * (t ** 1.35)
    y = 0.18 * math.sin(t * math.pi * 1.15) - 0.05 * t
    return Vector((x, y, z))


def add_palm_trunk(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
) -> Vector:
    """Build the S-curved ringed date-palm trunk with flared buried root collar
    extending cleanly down to Z = -2.00 m (closed bottom cap) and swollen fibrous
    crown heart around Z = 8.15..8.78 m.
    Returns the crown heart center point.
    """
    n_sides = 12
    # Stations from Z = -2.00 m (buried root bottom) up to Z = 8.70 m (crown heart dome)
    z_samples = [
        -2.00, -1.45, -0.85, -0.35, 0.00,
        0.35, 0.72, 1.10, 1.50, 1.90,
        2.32, 2.74, 3.16, 3.58, 4.00,
        4.42, 4.84, 5.26, 5.68, 6.10,
        6.52, 6.94, 7.36, 7.76, 8.08,
        8.34, 8.54, 8.70,
    ]

    rings: list[list[bmesh.types.BMVert]] = []
    uv_lookup: dict[bmesh.types.BMVert, tuple[float, float]] = {}

    for zi, z in enumerate(z_samples):
        center = trunk_spine_pos(z)
        z_prev = z_samples[max(0, zi - 1)]
        z_next = z_samples[min(len(z_samples) - 1, zi + 1)]
        tang = (trunk_spine_pos(z_next) - trunk_spine_pos(z_prev)).normalized()

        # Blend tangent toward vertical in buried root section so bottom cap sits flat at Z = -2.00
        vert_blend = smooth_step(-0.20, 0.85, z)
        blended_t = (Vector((0.0, 0.0, 1.0)) * (1.0 - vert_blend) + tang * vert_blend).normalized()
        ref = Vector((0.0, 1.0, 0.0))
        u_ax = ref.cross(blended_t).normalized()
        v_ax = blended_t.cross(u_ax).normalized()

        # Radius profile:
        #   Z = -2.00 -> r = 0.52 m (buried slope-grounding root flare)
        #   Z =  0.00 -> r = 0.35 m (grounded root collar swell)
        #   Z =  7.76 -> r = 0.21 m (slender upper shaft)
        #   Z =  8.34 -> r = 0.36 m (chunky fibrous date-palm leaf-boot crown heart)
        #   Z =  8.70 -> r = 0.16 m (closed dome shoulder under upper fronds)
        if z < 0.0:
            depth_t = clamp(-z / (-ROOT_DEPTH_Z), 0.0, 1.0)
            base_r = 0.35 + 0.17 * (depth_t ** 0.82)
            ring_rib = 1.0
        elif z <= 7.82:
            t_shaft = clamp(z / 7.82, 0.0, 1.0)
            # Graceful concave root-collar flare at Z = 0..1.3 m tapering cleanly to 0.21 m
            basal_flare = 0.065 * ((1.0 - smooth_step(0.0, 1.35, z)) ** 1.8)
            base_r = 0.32 * (1.0 - t_shaft) + 0.21 * t_shaft + basal_flare
            # Alternating sculptural leaf-scar ring ribs along trunk
            rib_env = smooth_step(0.25, 0.90, z) * (1.0 - smooth_step(7.30, 7.88, z))
            ring_rib = 1.0 + 0.062 * rib_env * (1.0 if (zi % 2 == 1) else -0.60)
        else:
            # Chunky fibrous date-palm crown heart swelling and dome closure
            t_cr = clamp((z - 7.82) / (8.70 - 7.82), 0.0, 1.0)
            if t_cr < 0.58:
                st = smooth_step(0.0, 0.58, t_cr)
                base_r = 0.21 + 0.15 * st
            else:
                st = smooth_step(0.58, 1.0, t_cr)
                base_r = 0.36 * (1.0 - st) + 0.15 * st
            ring_rib = 1.05 if abs(z - 8.34) < 0.14 else 1.0

        # Subtle root fluting near & below ground
        flute_env = 1.0 - smooth_step(0.15, 1.50, z)
        ring: list[bmesh.types.BMVert] = []
        for si in range(n_sides):
            ang = math.tau * si / n_sides
            flute = 1.0 + 0.09 * flute_env * math.cos(6.0 * ang + 0.3)
            # Subtle diamond crown-boot bumpiness at the crown heart
            boot = 1.0 + (0.05 * math.cos(6.0 * ang + zi * 0.9) if z > 7.82 else 0.0)
            r = base_r * ring_rib * flute * boot
            pt = center + (u_ax * math.cos(ang) + v_ax * math.sin(ang)) * r
            if zi == 0:
                pt.z = ROOT_DEPTH_Z
            v = bm.verts.new(pt)
            ring.append(v)
            uv_lookup[v] = (si / n_sides, (z - ROOT_DEPTH_Z) * 0.28)
        rings.append(ring)

    bot_pt = Vector((0.0, 0.0, ROOT_DEPTH_Z))
    top_center = trunk_spine_pos(8.70) + Vector((0.0, 0.0, 0.12))
    faces = _loft_closed_rings(
        bm,
        rings,
        start_cap_pt=bot_pt,
        end_cap_pt=top_center,
        uv_lookup=uv_lookup,
        start_uv=(0.5, 0.0),
        end_uv=(0.5, 3.0),
    )
    _finalize_closed_shell(bm, faces, mat_idx, uv_layer, col_layer, uv_lookup, bark_vertex_color)
    return trunk_spine_pos(8.46)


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
) -> None:
    """Build ONE bold, sculpted, closed-solid 3D arched palm frond with a
    feathered/notched solid silhouette and a 6-vertex arched V-wing cross-section.
    Zero alpha cards, zero thin sheets, 100% closed outward-wound manifold solid.
    """
    ca, sa = math.cos(azimuth), math.sin(azimuth)
    out_dir = Vector((ca, sa, 0.0))
    side_dir = Vector((-sa, ca, 0.0))
    up_w = Vector((0.0, 0.0, 1.0))

    # Cubic Bezier spine for graceful date-palm fountain arc
    lp = math.radians(launch_pitch_deg)
    # Start slightly embedded inside crown heart so frond attaches cleanly with zero gap
    p0 = origin - out_dir * 0.08
    p1 = origin + out_dir * (reach * 0.28) + up_w * (math.sin(lp) * reach * 0.56 + apex_lift * 0.35)
    p2 = origin + out_dir * (reach * 0.72) + up_w * (apex_lift)
    p3 = origin + out_dir * reach + up_w * (apex_lift - tip_drop)

    # Slight organic sideways wind curve
    bend = (hash1(seed, 1.9) - 0.5) * 0.24 * reach
    p2 = p2 + side_dir * (bend * 0.6)
    p3 = p3 + side_dir * bend

    # 12 stations along spine: petiole + 4 bold sculpted feather lobes separated by 4 crisp notches + spear tip
    # (s, env_width_scale, left_notch_mult, right_notch_mult, v_droop_scale, thick_scale)
    asym = 0.04 if hash1(seed, 4.3) > 0.5 else -0.04
    stations = [
        (0.00, 0.14, 1.00, 1.00, 0.00, 1.00),  # Embedded petiole root
        (0.11, 0.18, 1.00, 1.00, 0.05, 0.90),  # Stout petiole collar
        (0.21, 0.66, 1.00, 0.96, 0.45, 0.84),  # Lobe 1 (basal flare)
        (0.29, 0.78, 0.48, 0.56, 0.55, 0.78),  # Notch 1
        (0.39, 1.00, 1.00, 0.98, 0.85, 0.74),  # Lobe 2 (broad hero wing)
        (0.48, 0.96, 0.50, 0.46, 0.80, 0.68),  # Notch 2
        (0.58, 1.00, 0.96, 1.00, 0.95, 0.62),  # Lobe 3 (mid sweep)
        (0.67, 0.88, 0.46, 0.52, 0.85, 0.56),  # Notch 3
        (0.76, 0.78, 1.00, 0.95, 0.80, 0.50),  # Lobe 4 (outer feather)
        (0.84, 0.58, 0.48, 0.46, 0.65, 0.44),  # Notch 4
        (0.91, 0.48, 1.00, 1.00, 0.52, 0.38),  # Lobe 5 (graceful tip plume)
        (0.97, 0.18, 1.00, 1.00, 0.25, 0.28),  # Spear tip shoulder
    ]

    roll_rad = math.radians(roll_deg)
    rings: list[list[bmesh.types.BMVert]] = []
    uv_lookup: dict[bmesh.types.BMVert, tuple[float, float]] = {}

    for si_idx, (s, w_env, ln_m, rn_m, droop_s, th_s) in enumerate(stations):
        s_clamped = clamp(s + (asym * 0.25 if 2 <= si_idx <= 9 else 0.0), 0.0, 0.985)
        c = eval_cubic(p0, p1, p2, p3, s_clamped)
        tang = eval_cubic_deriv(p0, p1, p2, p3, s_clamped).normalized()

        # Construct stable right-handed local frame (right_ax, up_ax, tang)
        r_ax = tang.cross(up_w)
        if r_ax.length < 1e-4:
            r_ax = -side_dir
        else:
            r_ax.normalize()
        u_ax = r_ax.cross(tang).normalized()

        # Gentle natural roll along frond length
        local_roll = roll_rad * smooth_step(0.10, 0.90, s_clamped)
        cr, sr = math.cos(local_roll), math.sin(local_roll)
        r_rot = r_ax * cr + u_ax * sr
        u_rot = -r_ax * sr + u_ax * cr

        w_l = max_half_w * w_env * ln_m
        w_r = max_half_w * w_env * rn_m

        # Keeled V-wing cross-section (6 vertices):
        #   0: top central rachis ridge
        #   1: left upper arched wing shoulder
        #   2: left outer feathered blade edge (droops gracefully down in V-arch)
        #   3: bottom central rachis keel (real solid 3D thickness!)
        #   4: right outer feathered blade edge
        #   5: right upper arched wing shoulder
        h_top = base_thick * 0.56 * th_s
        h_bot = base_thick * 0.72 * th_s
        w_env_abs = max_half_w * w_env
        droop_l = (0.13 + 0.14 * s_clamped) * (0.65 * w_l + 0.35 * w_env_abs) * droop_s
        droop_r = (0.13 + 0.14 * s_clamped) * (0.65 * w_r + 0.35 * w_env_abs) * droop_s
        mid_lift_l = h_top * 0.65 - droop_l * 0.20
        mid_lift_r = h_top * 0.65 - droop_r * 0.20

        # Keep edge thickness readable (never zero)
        edge_drop_l = -droop_l - 0.015 * th_s
        edge_drop_r = -droop_r - 0.015 * th_s

        pts = [
            c + u_rot * h_top,                                     # 0: top_mid
            c - r_rot * (w_l * 0.52) + u_rot * mid_lift_l,         # 1: left_shoulder
            c - r_rot * w_l + u_rot * edge_drop_l,                 # 2: left_edge
            c - u_rot * h_bot,                                     # 3: bot_mid
            c + r_rot * w_r + u_rot * edge_drop_r,                 # 4: right_edge
            c + r_rot * (w_r * 0.52) + u_rot * mid_lift_r,         # 5: right_shoulder
        ]
        # U maps 0.0 at central rachis -> 1.0 at outer wing edge; V runs 0..1 along frond
        u_coords = [0.02, 0.50, 0.98, 0.06, 0.98, 0.50]

        ring: list[bmesh.types.BMVert] = []
        for k, pt in enumerate(pts):
            v = bm.verts.new(pt)
            ring.append(v)
            uv_lookup[v] = (u_coords[k], clamp(0.04 + 0.92 * s_clamped, 0.02, 0.98))
        rings.append(ring)

    start_cap = p0 - eval_cubic_deriv(p0, p1, p2, p3, 0.0).normalized() * 0.04
    end_cap = p3 + eval_cubic_deriv(p0, p1, p2, p3, 1.0).normalized() * 0.06
    faces = _loft_closed_rings(
        bm,
        rings,
        start_cap_pt=start_cap,
        end_cap_pt=end_cap,
        uv_lookup=uv_lookup,
        start_uv=(0.04, 0.02),
        end_uv=(0.35, 0.98),
    )

    def _col_fn(pos: Vector, n: Vector) -> tuple[float, float, float, float]:
        # Approximate fractional distance along frond for smooth sunlit tip gradient
        dist = (pos - origin).length
        s_est = clamp(dist / max(reach, 0.5), 0.0, 1.0)
        return frond_vertex_color(pos, n, tier=tier, s_along=s_est)

    _finalize_closed_shell(bm, faces, mat_idx, uv_layer, col_layer, uv_lookup, _col_fn)


def add_date_cluster(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    crown_center: Vector,
    azimuth: float,
    seed: float,
) -> None:
    """Build one hanging warm golden-amber date cluster underneath the crown:
    a curved closed fruit stalk + 3 overlapping sculpted teardrop date bunches.
    Every sub-part is an independent closed outward-wound 3D solid.
    """
    ca, sa = math.cos(azimuth), math.sin(azimuth)
    out_dir = Vector((ca, sa, 0.0))
    side_dir = Vector((-sa, ca, 0.0))
    up_w = Vector((0.0, 0.0, 1.0))

    # 1. Curved hanging date stalk (closed 6-sided tube tucked tightly beneath crown heart)
    s0 = crown_center + Vector((0.0, 0.0, -0.18)) + out_dir * 0.10
    s1 = crown_center + Vector((0.0, 0.0, -0.06)) + out_dir * 0.32
    s2 = crown_center + Vector((0.0, 0.0, -0.32)) + out_dir * 0.43
    s3 = crown_center + Vector((0.0, 0.0, -0.72)) + out_dir * 0.43

    n_sides = 6
    n_steps = 5
    rings: list[list[bmesh.types.BMVert]] = []
    uv_lookup: dict[bmesh.types.BMVert, tuple[float, float]] = {}
    for i in range(n_steps + 1):
        t = i / n_steps
        c = eval_cubic(s0, s1, s2, s3, t)
        tang = eval_cubic_deriv(s0, s1, s2, s3, t).normalized()
        # Singularity-free right-handed local frame along the radial stalk plane
        r_ax = -side_dir
        u_ax = r_ax.cross(tang).normalized()
        r = 0.048 * (1.0 - 0.30 * t)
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
        end_cap_pt=s3 + Vector((0.0, 0.0, -0.04)),
        uv_lookup=uv_lookup,
        start_uv=(0.5, 0.0),
        end_uv=(0.5, 1.0),
    )
    _finalize_closed_shell(bm, stalk_faces, mat_idx, uv_layer, col_layer, uv_lookup, dates_vertex_color)

    # 2. Three lush overlapping sculpted teardrop date bunches hanging from the stalk
    bunch_specs = [
        # (offset_out, offset_side, offset_z, radius_xy, height_z, lobe_seed)
        (0.02, 0.00, -0.18, 0.185, 0.46, seed + 1.1),   # Main central hanging date bunch
        (0.08, 0.13, -0.04, 0.145, 0.35, seed + 2.7),   # Outer right cluster lobe
        (0.07, -0.13, -0.08, 0.150, 0.37, seed + 4.3),  # Outer left cluster lobe
    ]

    for d_out, d_side, d_z, rad, h_z, bseed in bunch_specs:
        center = s3 + out_dir * d_out + side_dir * d_side + up_w * d_z
        # Teardrop profile: slender top neck -> plump date belly -> rounded drooping tip
        profile = [
            (0.46, 0.32),
            (0.22, 0.80),
            (-0.04, 1.02),
            (-0.30, 0.86),
            (-0.46, 0.42),
        ]
        b_sides = 8
        b_rings: list[list[bmesh.types.BMVert]] = []
        b_uvs: dict[bmesh.types.BMVert, tuple[float, float]] = {}
        p1 = hash1(bseed, 3.1) * math.tau
        for z_f, r_f in profile:
            ring_b: list[bmesh.types.BMVert] = []
            for si in range(b_sides):
                ang = math.tau * si / b_sides
                bumpy = 1.0 + 0.11 * math.cos(3.0 * ang + p1 + z_f * 2.5)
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
# Assemble pp_palm_oasis_1
# ---------------------------------------------------------------------------


def build_palm_oasis_1(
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

    # 1. Gently sweeping S-curved ringed trunk with flared buried root collar (Z = -2.00 m)
    crown_center = add_palm_trunk(bm, uv_layer, col_layer, MAT_BARK)

    # 2. Crown: 16 bold sculpted closed-solid 3D arched palm fronds in 3 tiers
    # Tier 1: Upper Upright Fountain (5 fronds peaking ~10.48..10.58 m)
    n_upper = 5
    for i in range(n_upper):
        az = math.tau * i / n_upper + 0.28 + (hash1(i, 11.0) - 0.5) * 0.22
        reach = 2.00 + 0.20 * hash1(i, 13.0)
        apex_lift = 2.08 + 0.18 * hash1(i, 17.0)  # Crown ~8.46 + 0.14 -> peak ~10.54 m
        tip_drop = 0.62 + 0.24 * hash1(i, 19.0)
        add_sculpted_palm_frond(
            bm,
            uv_layer,
            col_layer,
            MAT_FROND,
            origin=crown_center + Vector((0.0, 0.0, 0.14)),
            azimuth=az,
            launch_pitch_deg=72.0 + 6.0 * (hash1(i, 23.0) - 0.5),
            reach=reach,
            apex_lift=apex_lift,
            tip_drop=tip_drop,
            max_half_w=0.44 + 0.05 * hash1(i, 29.0),
            base_thick=0.098,
            roll_deg=(hash1(i, 31.0) - 0.5) * 18.0,
            tier="upper",
            seed=100.0 + i * 7.3,
        )

    # Tier 2: Mid Wide Sweeping Arc (6 hero fronds establishing ~5.45 m canopy diameter)
    n_mid = 6
    for i in range(n_mid):
        az = math.tau * i / n_mid + 0.08 + (hash1(i, 41.0) - 0.5) * 0.16
        reach = 2.86 + 0.16 * (hash1(i, 43.0) - 0.5)
        apex_lift = 1.32 + 0.24 * hash1(i, 47.0)
        tip_drop = 1.62 + 0.30 * hash1(i, 53.0)
        add_sculpted_palm_frond(
            bm,
            uv_layer,
            col_layer,
            MAT_FROND,
            origin=crown_center + Vector((0.0, 0.0, 0.02)),
            azimuth=az,
            launch_pitch_deg=44.0 + 7.0 * (hash1(i, 59.0) - 0.5),
            reach=reach,
            apex_lift=apex_lift,
            tip_drop=tip_drop,
            max_half_w=0.50 + 0.05 * hash1(i, 61.0),
            base_thick=0.108,
            roll_deg=(hash1(i, 67.0) - 0.5) * 20.0,
            tier="mid",
            seed=200.0 + i * 9.1,
        )

    # Tier 3: Lower Gently Drooping Skirt (5 fronds framing the date clusters underneath)
    n_lower = 5
    for i in range(n_lower):
        az = math.tau * (i + 0.5) / n_lower + 0.34 + (hash1(i, 71.0) - 0.5) * 0.18
        reach = 2.48 + 0.20 * (hash1(i, 73.0) - 0.5)
        apex_lift = 0.52 + 0.18 * hash1(i, 79.0)
        tip_drop = 1.98 + 0.32 * hash1(i, 83.0)
        add_sculpted_palm_frond(
            bm,
            uv_layer,
            col_layer,
            MAT_FROND,
            origin=crown_center + Vector((0.0, 0.0, -0.10)),
            azimuth=az,
            launch_pitch_deg=18.0 + 7.0 * (hash1(i, 89.0) - 0.5),
            reach=reach,
            apex_lift=apex_lift,
            tip_drop=tip_drop,
            max_half_w=0.46 + 0.04 * hash1(i, 97.0),
            base_thick=0.102,
            roll_deg=(hash1(i, 101.0) - 0.5) * 22.0,
            tier="lower",
            seed=300.0 + i * 11.7,
        )

    # 3. Three hanging warm golden-amber date clusters underneath the crown
    date_azimuths = [math.radians(32.0), math.radians(152.0), math.radians(274.0)]
    for di, daz in enumerate(date_azimuths):
        add_date_cluster(
            bm,
            uv_layer,
            col_layer,
            MAT_DATES,
            crown_center=crown_center,
            azimuth=daz,
            seed=400.0 + di * 13.3,
        )

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    if mesh.uv_layers:
        mesh.uv_layers.active = mesh.uv_layers[0]

    mat_bark = make_textured_matte_material("Palm_Oasis_Bark", bark_tex_path)
    mat_frond = make_textured_matte_material("Palm_Oasis_Frond", frond_tex_path)
    mat_dates = make_textured_matte_material("Palm_Oasis_Dates", dates_tex_path)
    mesh.materials.append(mat_bark)
    mesh.materials.append(mat_frond)
    mesh.materials.append(mat_dates)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)

    # Selective sharp creases only on crisp frond blade edges and flat root bottom cap
    # while keeping trunk rings, frond upper arches, and date clusters smoothly shaded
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

    # Fix image URIs to point cleanly at ../textures/palm_oasis_1_*.png and remove any stray copies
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
    all_tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []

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
    bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0.0, 0.0, 0.0))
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
    cam_data.lens = 42.0
    cam = bpy.data.objects.new("_prev_cam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    bpy.context.view_layer.update()
    # 3-quarter hero view framing entire ~10.5 m palm + ground contact cleanly
    _aim_camera(cam, Vector((10.8, -16.2, 6.4)), Vector((0.35, 0.0, 5.15)))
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

    obj = build_palm_oasis_1(bark_tex_path, frond_tex_path, dates_tex_path)
    gltf_stats = export_and_verify(obj)
    preview_path = render_draft_preview(obj)

    print("=== pp_palm_oasis_1 Pass 1 Draft Stats ===")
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
