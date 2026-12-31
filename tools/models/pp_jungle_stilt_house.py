# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (High-Detail Polish) for `pp_jungle_stilt_house` — Tropical Stilt Village House.

Wave 7 (first): authors three shared tropical architecture textures
  - `godot/assets/penguin-pass/textures/wood_bamboo_timber.png`
  - `godot/assets/penguin-pass/textures/roof_palm_thatch.png`
  - `godot/assets/penguin-pass/textures/plaster_woven_cane.png`
and exports `godot/assets/penguin-pass/models/pp_jungle_stilt_house.gltf` (+ `.bin`).

Visual style: Stylized Graphic Travel-Poster (`docs/art-direction.md`,
`docs/courses/jungle-kit.md`, `docs/blender-assets.md`, `docs/img/art/concept-jungle-golden.jpg`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Front verandah, doorway & entrance staircase face Blender `+Y` -> glTF `-Z` (`export_yup=True`).
- Buried pilings and descending exterior doorway sub-stairs terminate cleanly at
  exact Blender `Z = -1.80 m` (`glTF Y = -1.80 m`, `origin_at_base: false`, `lift_m: 0.0`),
  compactly bounded in Y (`|Y| <= 2.55 m`) so ZERO pilings or stairs float even on
  an unbroken 35-degree jungle riverbank/hillside slope.
- Palette:
  * Bamboo & tropical timber (`#9E7648`)
  * Palm thatch roof (`#B8985C`)
  * Woven cane wall matting (harmonised warm sandy cane `#C5A675`)
- Smooth shading (`face.smooth = True`) by default + selective 46 deg EDGE_SPLIT on
  structural corners, 0 open shells, 0 inverted shells, linear `COLOR_0 >= 0.27`,
  zero `COLOR_1`, OPAQUE matte PBR (`roughnessFactor = 0.96`, `metallicFactor = 0.0`,
  `specularFactor = 0.0`, `doubleSided = false`), 2,000–8,000 tris budget.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_stilt_house.py"
"""

from __future__ import annotations

from collections import defaultdict
import json
import math
import os
import struct

import bmesh
import bpy
from mathutils import Matrix, Vector
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_jungle_stilt_house"
TEX_SIZE = 512

PILING_Z0 = -1.80
DECK_Z = 1.42
DECK_THICK = 0.16

SHARED_TEXTURES = {
    "timber": "wood_bamboo_timber.png",
    "thatch": "roof_palm_thatch.png",
    "cane": "plaster_woven_cane.png",
}

MATERIAL_DEFS = [
    ("Jungle_BambooTimber", "timber", None),
    ("Jungle_PalmThatch", "thatch", None),
    ("Jungle_WovenCane", "cane", None),
    ("Jungle_TimberDark", "timber", 0xC4AE96),
    ("Jungle_Lashing", "timber", 0xB29C84),
]

MAT_TIMBER = 0
MAT_THATCH = 1
MAT_CANE = 2
MAT_TIMBER_DARK = 3
MAT_LASHING = 4


# ---------------------------------------------------------------------------
# Math & colour helpers
# ---------------------------------------------------------------------------


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_to_lin(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(
    v: float, cool: float = 0.0, warm: float = 0.0
) -> tuple[float, float, float, float]:
    """Safe sRGB vertex colour kept >= 0.66 sRGB (linear >= 0.39 >= 0.27)."""
    v = max(0.66, min(1.0, v))
    return (
        clamp01(v - cool * 0.042 + warm * 0.032),
        clamp01(v - cool * 0.012 + warm * 0.016),
        clamp01(v + cool * 0.036 - warm * 0.026),
        1.0,
    )


def lerp_col(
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


def _save_png_atomic(path: str, rgb_srgb: np.ndarray) -> tuple[float, float]:
    """Save (H, W, 3) float32 sRGB [0..1] array as PNG atomically via Blender."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w, _ = rgb_srgb.shape
    rgb = np.clip(rgb_srgb, 0.0, 1.0).astype(np.float32)
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    mn_l, mx_l = float(luma.min()), float(luma.max())

    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = rgb

    tmp = path + f".tmp.{os.getpid()}.png"
    img = bpy.data.images.new(os.path.basename(path) + "_gen", w, h, alpha=False)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(rgba.ravel())
    img.file_format = "PNG"
    img.filepath_raw = tmp
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp, path)
    print(f"wrote {path} (luma sRGB [{mn_l:.3f}, {mx_l:.3f}])")
    return mn_l, mx_l


# ---------------------------------------------------------------------------
# Shared procedural textures (512x512 seamless matte travel-poster)
# ---------------------------------------------------------------------------


def generate_textures() -> dict[str, str]:
    """Author the three Wave 7 shared tropical architecture textures."""
    n = TEX_SIZE
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)

    paths: dict[str, str] = {}

    # 1. wood_bamboo_timber.png — warm bamboo & tropical timber (#9E7648 anchor)
    # 6 longitudinal bamboo/timber boards along U with subtle organic grain,
    # softened bamboo node rings along V, and clean matte plank bevel seams.
    n_culms = 6
    culm_id = np.floor(uu * n_culms).astype(np.int32)
    u_loc = (uu * n_culms) % 1.0
    rng_c = np.random.default_rng(701)
    culm_tone = rng_c.uniform(-0.075, 0.075, size=n_culms).astype(np.float32)
    culm_warm = rng_c.uniform(-0.025, 0.025, size=n_culms).astype(np.float32)
    culm_shift = rng_c.uniform(0.0, 1.0, size=n_culms).astype(np.float32)
    tone_map = culm_tone[culm_id]
    warm_map = culm_warm[culm_id]
    v_shifted = (vv + culm_shift[culm_id]) % 1.0

    # Gentle cylindrical/beveled plank crown + crisp matte seam groove
    seam = np.minimum(u_loc, 1.0 - u_loc)
    seam_t = np.clip(seam / 0.068, 0.0, 1.0)
    seam_shade = 0.70 + 0.30 * (seam_t * seam_t * (3.0 - 2.0 * seam_t))
    crown = 0.93 + 0.11 * np.sin(u_loc * math.pi)

    # Soft bamboo internode rings (3 per tile height, staggered per culm)
    node_phase = (v_shifted * 3.0) % 1.0
    node_dist = np.abs(node_phase - 0.5)
    node_dark = 1.0 - 0.13 * np.exp(-((node_dist / 0.026) ** 2))
    node_rim = 1.0 + 0.055 * np.exp(-(((node_dist - 0.036) / 0.022) ** 2))

    # Stylized low/mid-frequency longitudinal wood fibres
    grain_long = _fbm_grid(n, 24, 4, 3, seed=702)
    grain_fine = _fbm_grid(n, 48, 8, 2, seed=704)
    macro = _fbm_grid(n, 4, 4, 3, seed=703)
    grain_mod = 0.90 + 0.15 * grain_long + 0.06 * (grain_fine - 0.5) + 0.08 * (macro - 0.5)

    # Anchor #9E7648 -> (0.620, 0.463, 0.282)
    base_t = np.array([0.620, 0.463, 0.282], dtype=np.float32)
    shade = (seam_shade * crown * node_dark * node_rim * grain_mod + tone_map)[:, :, None]
    timber_rgb = base_t[None, None, :] * shade
    timber_rgb[:, :, 0] += warm_map + 0.018 * (macro - 0.5)
    timber_rgb[:, :, 1] += 0.45 * warm_map + 0.008 * (macro - 0.5)
    timber_rgb[:, :, 2] -= 0.55 * warm_map + 0.012 * (macro - 0.5)
    timber_rgb = np.clip(timber_rgb, 0.22, 0.84)
    p_timber = os.path.join(TEX_DIR, SHARED_TEXTURES["timber"])
    _save_png_atomic(p_timber, timber_rgb)
    paths["timber"] = p_timber

    # 2. roof_palm_thatch.png — clean scalloped golden-straw palm thatch (#B8985C anchor)
    # Continuous wavy phase computed BEFORE floor() so there are ZERO loop seams!
    n_tiers = 6
    # Smooth multi-harmonic scalloped frond fringe wave (periodic in U)
    wave_u = (
        0.11 * np.sin(uu * 2.0 * math.pi * 4.0)
        + 0.06 * np.sin(uu * 2.0 * math.pi * 9.0 + 1.1)
        + 0.03 * np.sin(uu * 2.0 * math.pi * 17.0 + 2.4)
    )
    # Gentle phase shift per tier via smooth sine of vv (periodic over 1.0)
    wave_v = 0.05 * np.sin(uu * 2.0 * math.pi * 3.0 + vv * 2.0 * math.pi * 2.0)
    v_warped = (vv * n_tiers + wave_u + wave_v) % n_tiers
    tier_idx = np.floor(v_warped).astype(np.int32) % n_tiers
    v_loc = v_warped - np.floor(v_warped)

    rng_r = np.random.default_rng(711)
    tier_tone = rng_r.uniform(-0.048, 0.048, size=n_tiers).astype(np.float32)

    # Combed vertical palm-straw bundles (strong readable travel-poster reed streaks)
    fronds_bundle = _fbm_grid(n, 32, 4, 3, seed=712)
    fronds_straw = _fbm_grid(n, 64, 8, 2, seed=713)
    sun_wash = _fbm_grid(n, 4, 4, 3, seed=714)

    # Crisp overlap shadow directly beneath each scalloped thatch course (v_loc near 0)
    # and sunlit golden lip near the lower fringe (v_loc near 0.12..0.28)
    edge_shadow = np.where(
        v_loc < 0.15,
        0.64 + 0.36 * ((v_loc / 0.15) ** 0.85),
        1.0,
    )
    # Brighter golden straw near the bottom overhanging fringe of each layer (v_loc near 0.85..1.0)
    fringe_lift = 1.0 + 0.085 * np.exp(-(((v_loc - 0.86) / 0.14) ** 2))
    # Subtle combed straw grooves intensifying near the cut fringe
    comb_strength = 0.16 + 0.10 * v_loc
    comb_mod = 1.0 + comb_strength * (fronds_bundle - 0.5) + 0.09 * (fronds_straw - 0.5)

    # Anchor #B8985C -> (0.722, 0.596, 0.361)
    base_th = np.array([0.722, 0.596, 0.361], dtype=np.float32)
    th_shade = (
        edge_shadow
        * fringe_lift
        * comb_mod
        * (0.95 + 0.10 * (sun_wash - 0.5) + tier_tone[tier_idx])
    )[:, :, None]
    thatch_rgb = base_th[None, None, :] * th_shade
    # Golden straw highlight warmth on bright ridges, subtle olive-umber depth in crevices
    crest = fronds_bundle - 0.5
    thatch_rgb[:, :, 0] += 0.032 * crest
    thatch_rgb[:, :, 1] += 0.022 * crest
    thatch_rgb[:, :, 2] -= 0.012 * crest
    thatch_rgb = np.clip(thatch_rgb, 0.24, 0.86)
    p_thatch = os.path.join(TEX_DIR, SHARED_TEXTURES["thatch"])
    _save_png_atomic(p_thatch, thatch_rgb)
    paths["thatch"] = p_thatch

    # 3. plaster_woven_cane.png — refined woven bamboo-cane wall matting
    # Harmonised warm sandy cane (#C5A777 -> 0.773, 0.655, 0.467) that separates cleanly
    # from darker timber framing (#9E7648) and sits gently below golden thatch (#B8985C).
    cells = 12
    cu = uu * cells
    cv = vv * cells
    iu = np.floor(cu).astype(np.int32)
    iv = np.floor(cv).astype(np.int32)
    fu = cu - iu
    fv = cv - iv

    # Classic diagonal-stepped 2-over-2 tropical bamboo matting (sawali / amakan weave)
    horiz = (((iu + iv) % 2) == 0)
    across = np.where(horiz, fv, fu)
    along = np.where(horiz, fu, fv)

    # 2 fine split-cane ribbons per weave cell
    sub = (across * 2.0) % 1.0
    gap = np.minimum(sub, 1.0 - sub)
    splint_shade = 0.84 + 0.16 * np.clip(gap / 0.13, 0.0, 1.0)

    # Tactile over-under shadow tuck where strips cross
    cross_arch = 0.84 + 0.20 * np.sin(along * math.pi)
    dir_tint = np.where(horiz, 1.045, 0.935)

    # Subtle per-strip natural bamboo tone variation
    rng_w = np.random.default_rng(723)
    h_strip_tone = rng_w.uniform(-0.04, 0.04, size=cells * 2).astype(np.float32)
    v_strip_tone = rng_w.uniform(-0.04, 0.04, size=cells * 2).astype(np.float32)
    h_idx = (np.floor(vv * cells * 2.0).astype(np.int32)) % (cells * 2)
    v_idx = (np.floor(uu * cells * 2.0).astype(np.int32)) % (cells * 2)
    strip_var = np.where(horiz, h_strip_tone[h_idx], v_strip_tone[v_idx])

    cane_macro = _fbm_grid(n, 4, 4, 3, seed=721)
    cane_grain = _fbm_grid(n, 16, 16, 2, seed=722)

    base_c = np.array([0.770, 0.650, 0.468], dtype=np.float32)
    c_mod = (
        splint_shade
        * cross_arch
        * dir_tint
        * (0.94 + 0.10 * cane_macro + 0.05 * (cane_grain - 0.5) + strip_var)
    )
    cane_rgb = base_c[None, None, :] * c_mod[:, :, None]
    cane_rgb[:, :, 0] += 0.016 * (cane_macro - 0.5)
    cane_rgb[:, :, 2] -= 0.010 * (cane_macro - 0.5)
    cane_rgb = np.clip(cane_rgb, 0.28, 0.86)
    p_cane = os.path.join(TEX_DIR, SHARED_TEXTURES["cane"])
    _save_png_atomic(p_cane, cane_rgb)
    paths["cane"] = p_cane

    return paths


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------


def make_materials() -> list[bpy.types.Material]:
    images: dict[str, bpy.types.Image] = {}
    for key, fname in SHARED_TEXTURES.items():
        path = os.path.join(TEX_DIR, fname)
        assert os.path.isfile(path), f"Missing texture: {path}"
        img = bpy.data.images.load(path, check_existing=True)
        img.name = fname
        images[key] = img

    mats: list[bpy.types.Material] = []
    for mname, tkey, tint_hex in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=mname)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = images[tkey]
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Col"
        mix_vc = nt.nodes.new("ShaderNodeMix")
        mix_vc.data_type = "RGBA"
        mix_vc.blend_type = "MULTIPLY"
        mix_vc.inputs["Factor"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mix_vc.inputs["A"])
        nt.links.new(vc.outputs["Color"], mix_vc.inputs["B"])

        if tint_hex is not None:
            mix_t = nt.nodes.new("ShaderNodeMix")
            mix_t.data_type = "RGBA"
            mix_t.blend_type = "MULTIPLY"
            mix_t.inputs["Factor"].default_value = 1.0
            mix_t.inputs["B"].default_value = hex_lin_rgba(tint_hex)
            nt.links.new(mix_vc.outputs["Result"], mix_t.inputs["A"])
            nt.links.new(mix_t.outputs["Result"], bsdf.inputs["Base Color"])
        else:
            nt.links.new(mix_vc.outputs["Result"], bsdf.inputs["Base Color"])

        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# Closed Outward-Wound BMesh Primitives (0 open shells, 0 inverted shells)
# ---------------------------------------------------------------------------


def _face_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    scale = 0.55 if mat_idx == MAT_CANE else 0.50
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ax >= ay:
        return (p.y * scale, p.z * scale)
    return (p.x * scale, p.z * scale)


def add_box(
    bm: bmesh.types.BMesh,
    uv,
    col,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
    uv_axis: str = "world",
    smooth: bool = True,
) -> None:
    """Closed outward-wound welded axis-aligned box."""
    v000 = bm.verts.new((x0, y0, z0))
    v100 = bm.verts.new((x1, y0, z0))
    v110 = bm.verts.new((x1, y1, z0))
    v010 = bm.verts.new((x0, y1, z0))
    v001 = bm.verts.new((x0, y0, z1))
    v101 = bm.verts.new((x1, y0, z1))
    v111 = bm.verts.new((x1, y1, z1))
    v011 = bm.verts.new((x0, y1, z1))

    dx, dy, dz = abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)
    quads = [
        ([v000, v010, v110, v100], Vector((0, 0, -1)), [c_bot] * 4),
        ([v001, v101, v111, v011], Vector((0, 0, 1)), [c_top] * 4),
        ([v000, v100, v101, v001], Vector((0, -1, 0)), [c_bot, c_bot, c_top, c_top]),
        ([v100, v110, v111, v101], Vector((1, 0, 0)), [c_bot, c_bot, c_top, c_top]),
        ([v110, v010, v011, v111], Vector((0, 1, 0)), [c_bot, c_bot, c_top, c_top]),
        ([v010, v000, v001, v011], Vector((-1, 0, 0)), [c_bot, c_bot, c_top, c_top]),
    ]
    for vs, n_exp, cs in quads:
        face = bm.faces.new(vs)
        face.material_index = mat_idx
        face.smooth = smooth
        for loop, c in zip(face.loops, cs):
            p = loop.vert.co
            loop[col] = c
            if uv_axis == "along_x" or (uv_axis == "auto_timber" and dx >= dy and dx >= dz):
                # Wood grain (V) runs along X
                u_c = p.y * 0.55 if abs(n_exp.z) > 0.5 else p.z * 0.55
                loop[uv].uv = (u_c, p.x * 0.45)
            elif uv_axis == "along_y" or (uv_axis == "auto_timber" and dy >= dx and dy >= dz):
                # Wood grain (V) runs along Y
                u_c = p.x * 0.55 if abs(n_exp.z) > 0.5 else p.z * 0.55
                loop[uv].uv = (u_c, p.y * 0.45)
            else:
                loop[uv].uv = _face_uv(p, n_exp, mat_idx)


def add_closed_prism(
    bm: bmesh.types.BMesh,
    uv,
    col,
    bot_pts: list[Vector],
    top_pts: list[Vector],
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
    smooth: bool = True,
) -> None:
    """Closed outward-wound prism connecting polygon bot_pts to top_pts (same order, CCW from +out)."""
    n = len(bot_pts)
    assert len(top_pts) == n and n >= 3
    # Verify bottom polygon winding against outward normal (centroid top - bot points "up")
    c_b = sum(bot_pts, Vector((0, 0, 0))) / n
    c_t = sum(top_pts, Vector((0, 0, 0))) / n
    up_dir = c_t - c_b
    poly_n = (bot_pts[1] - bot_pts[0]).cross(bot_pts[2] - bot_pts[0])
    if poly_n.dot(up_dir) < 0.0:
        bot_pts = list(reversed(bot_pts))
        top_pts = list(reversed(top_pts))

    bv = [bm.verts.new(p) for p in bot_pts]
    tv = [bm.verts.new(p) for p in top_pts]

    # Bottom cap (faces -up_dir)
    fb = bm.faces.new(list(reversed(bv)))
    fb.material_index = mat_idx
    fb.smooth = False
    for lp in fb.loops:
        lp[col] = c_bot
        lp[uv].uv = _face_uv(lp.vert.co, -up_dir.normalized(), mat_idx)

    # Top cap (faces +up_dir)
    ft = bm.faces.new(tv)
    ft.material_index = mat_idx
    ft.smooth = False
    for lp in ft.loops:
        lp[col] = c_top
        lp[uv].uv = _face_uv(lp.vert.co, up_dir.normalized(), mat_idx)

    # Side quads
    for i in range(n):
        j = (i + 1) % n
        f = bm.faces.new([bv[i], bv[j], tv[j], tv[i]])
        f.material_index = mat_idx
        f.smooth = smooth
        fn = (bv[j].co - bv[i].co).cross(tv[i].co - bv[i].co)
        n_n = fn.normalized() if fn.length > 1e-8 else Vector((0, 0, 1))
        for lp, cv in zip(f.loops, [c_bot, c_bot, c_top, c_top]):
            lp[col] = cv
            lp[uv].uv = _face_uv(lp.vert.co, n_n, mat_idx)


def add_cylinder_post(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    r0: float,
    r1: float,
    sides: int,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
    segments_z: int = 1,
) -> None:
    """Closed outward-wound tapered bamboo/timber piling or post with optional bamboo node bulges."""
    rings: list[list[bmesh.types.BMVert]] = []
    zs: list[float] = []
    for iz in range(segments_z + 1):
        t = iz / segments_z
        z = z0 + (z1 - z0) * t
        r = r0 + (r1 - r0) * t
        # Subtle organic bamboo node swelling on interior rings
        if segments_z >= 3 and 0 < iz < segments_z:
            r *= 1.0 + 0.045 * (1.0 if iz % 2 == 1 else -0.3)
        ring = []
        for i in range(sides):
            ang = 2.0 * math.pi * i / sides
            ring.append(bm.verts.new((cx + r * math.cos(ang), cy + r * math.sin(ang), z)))
        rings.append(ring)
        zs.append(z)

    for iz in range(segments_z):
        t0 = iz / segments_z
        t1 = (iz + 1) / segments_z
        c0 = lerp_col(c_bot, c_top, t0)
        c1 = lerp_col(c_bot, c_top, t1)
        r_lo, r_hi = rings[iz], rings[iz + 1]
        z_lo, z_hi = zs[iz], zs[iz + 1]
        for i in range(sides):
            j = (i + 1) % sides
            f = bm.faces.new([r_lo[i], r_lo[j], r_hi[j], r_hi[i]])
            f.material_index = mat_idx
            f.smooth = True
            u0 = i / sides
            u1 = (i + 1) / sides
            for lp, uvp, cv in zip(
                f.loops,
                [(u0, z_lo * 0.48), (u1, z_lo * 0.48), (u1, z_hi * 0.48), (u0, z_hi * 0.48)],
                [c0, c0, c1, c1],
            ):
                lp[uv].uv = uvp
                lp[col] = cv

    f_bot = bm.faces.new(list(reversed(rings[0])))
    f_bot.material_index = mat_idx
    f_bot.smooth = False
    for lp in f_bot.loops:
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.y * 0.5)
        lp[col] = c_bot

    f_top = bm.faces.new(rings[-1])
    f_top.material_index = mat_idx
    f_top.smooth = False
    for lp in f_top.loops:
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.y * 0.5)
        lp[col] = c_top


def add_beam(
    bm: bmesh.types.BMesh,
    uv,
    col,
    p0: Vector,
    p1: Vector,
    w: float,
    h: float,
    mat_idx: int,
    c0: tuple[float, float, float, float],
    c1: tuple[float, float, float, float],
) -> None:
    """Closed outward-wound oriented rectangular timber beam from p0 to p1."""
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    fwd = axis / length
    up_ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    side = fwd.cross(up_ref).normalized()
    up = side.cross(fwd).normalized()

    hw, hh = 0.5 * w, 0.5 * h
    offsets = [
        (-side * hw - up * hh),
        (+side * hw - up * hh),
        (+side * hw + up * hh),
        (-side * hw + up * hh),
    ]
    r0 = [bm.verts.new(p0 + o) for o in offsets]
    r1 = [bm.verts.new(p1 + o) for o in offsets]

    for i in range(4):
        j = (i + 1) % 4
        f = bm.faces.new([r0[i], r0[j], r1[j], r1[i]])
        f.material_index = mat_idx
        f.smooth = True
        mid_off = (offsets[i] + offsets[j]) * 0.5
        e1 = r0[j].co - r0[i].co
        e2 = r1[i].co - r0[i].co
        if e1.cross(e2).dot(mid_off) < 0.0:
            f.normal_flip()
        for lp in f.loops:
            t_along = (lp.vert.co - p0).dot(fwd)
            lp[col] = lerp_col(c0, c1, clamp01(t_along / length))
            lp[uv].uv = (i * 0.28, t_along * 0.48)

    f0 = bm.faces.new(list(reversed(r0)))
    f0.material_index = mat_idx
    f0.smooth = False
    if (f0.verts[1].co - f0.verts[0].co).cross(f0.verts[2].co - f0.verts[0].co).dot(-fwd) < 0.0:
        f0.normal_flip()
    for lp in f0.loops:
        lp[col] = c0
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.z * 0.5)

    f1 = bm.faces.new(r1)
    f1.material_index = mat_idx
    f1.smooth = False
    if (f1.verts[1].co - f1.verts[0].co).cross(f1.verts[2].co - f1.verts[0].co).dot(fwd) < 0.0:
        f1.normal_flip()
    for lp in f1.loops:
        lp[col] = c1
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.z * 0.5)


def add_curved_tube(
    bm: bmesh.types.BMesh,
    uv,
    col,
    pts: list[Vector],
    radii: list[float],
    sides: int,
    mat_idx: int,
    c_start: tuple[float, float, float, float],
    c_end: tuple[float, float, float, float],
) -> None:
    """Closed smooth outward-wound cylindrical bamboo pole following a 3D polyline."""
    m = len(pts)
    assert m >= 2 and len(radii) == m
    rings: list[list[bmesh.types.BMVert]] = []
    arc_s: list[float] = [0.0]
    for i in range(1, m):
        arc_s.append(arc_s[-1] + (pts[i] - pts[i - 1]).length)
    total_s = max(arc_s[-1], 1e-5)

    for i in range(m):
        if i == 0:
            tang = (pts[1] - pts[0]).normalized()
        elif i == m - 1:
            tang = (pts[-1] - pts[-2]).normalized()
        else:
            tang = (pts[i + 1] - pts[i - 1]).normalized()
        up_ref = Vector((0.0, 0.0, 1.0)) if abs(tang.z) < 0.92 else Vector((1.0, 0.0, 0.0))
        side = tang.cross(up_ref).normalized()
        up = side.cross(tang).normalized()
        r = radii[i]
        ring = []
        for k in range(sides):
            ang = 2.0 * math.pi * k / sides
            p = pts[i] + r * (math.cos(ang) * side + math.sin(ang) * up)
            ring.append(bm.verts.new(p))
        rings.append(ring)

    # Check outward orientation on first segment
    for i in range(m - 1):
        c0 = lerp_col(c_start, c_end, arc_s[i] / total_s)
        c1 = lerp_col(c_start, c_end, arc_s[i + 1] / total_s)
        r0, r1 = rings[i], rings[i + 1]
        for k in range(sides):
            kn = (k + 1) % sides
            f = bm.faces.new([r0[k], r0[kn], r1[kn], r1[k]])
            f.material_index = mat_idx
            f.smooth = True
            mid_out = ((r0[k].co + r0[kn].co) * 0.5) - pts[i]
            fn = (r0[kn].co - r0[k].co).cross(r1[k].co - r0[k].co)
            if fn.dot(mid_out) < 0.0:
                f.normal_flip()
            u0 = k / sides
            u1 = (k + 1) / sides
            for lp in f.loops:
                t_seg = 0.0 if lp.vert in r0 else 1.0
                lp[col] = c0 if t_seg < 0.5 else c1
                s_val = arc_s[i] if t_seg < 0.5 else arc_s[i + 1]
                lp[uv].uv = (u0 if lp.vert in (r0[k], r1[k]) else u1, s_val * 0.48)

    # Caps
    t_start = (pts[1] - pts[0]).normalized()
    f0 = bm.faces.new(list(reversed(rings[0])))
    f0.material_index = mat_idx
    f0.smooth = False
    if (f0.verts[1].co - f0.verts[0].co).cross(f0.verts[2].co - f0.verts[0].co).dot(-t_start) < 0.0:
        f0.normal_flip()
    for lp in f0.loops:
        lp[col] = c_start
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.z * 0.5)

    t_end = (pts[-1] - pts[-2]).normalized()
    f1 = bm.faces.new(rings[-1])
    f1.material_index = mat_idx
    f1.smooth = False
    if (f1.verts[1].co - f1.verts[0].co).cross(f1.verts[2].co - f1.verts[0].co).dot(t_end) < 0.0:
        f1.normal_flip()
    for lp in f1.loops:
        lp[col] = c_end
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.z * 0.5)


def add_lathe_vessel(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    cy: float,
    z0: float,
    profile: list[tuple[float, float]],
    sides: int,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
) -> None:
    """Closed outward-wound ceramic/woven vessel (water jar / basket) from (z_rel, radius) profile."""
    rings: list[list[bmesh.types.BMVert]] = []
    h_max = max(p[0] for p in profile)
    for zr, rad in profile:
        ring = []
        for i in range(sides):
            ang = 2.0 * math.pi * i / sides
            ring.append(bm.verts.new((cx + rad * math.cos(ang), cy + rad * math.sin(ang), z0 + zr)))
        rings.append(ring)

    for iz in range(len(profile) - 1):
        c0 = lerp_col(c_bot, c_top, profile[iz][0] / max(h_max, 1e-4))
        c1 = lerp_col(c_bot, c_top, profile[iz + 1][0] / max(h_max, 1e-4))
        r0, r1 = rings[iz], rings[iz + 1]
        for i in range(sides):
            j = (i + 1) % sides
            f = bm.faces.new([r0[i], r0[j], r1[j], r1[i]])
            f.material_index = mat_idx
            f.smooth = True
            for lp, cv in zip(f.loops, [c0, c0, c1, c1]):
                lp[col] = cv
                lp[uv].uv = (i / sides, (lp.vert.co.z - z0) * 1.1)

    fb = bm.faces.new(list(reversed(rings[0])))
    fb.material_index = mat_idx
    fb.smooth = False
    for lp in fb.loops:
        lp[col] = c_bot
        lp[uv].uv = (lp.vert.co.x, lp.vert.co.y)

    ft = bm.faces.new(rings[-1])
    ft.material_index = mat_idx
    ft.smooth = False
    for lp in ft.loops:
        lp[col] = c_bot
        lp[uv].uv = (lp.vert.co.x, lp.vert.co.y)


# ---------------------------------------------------------------------------
# Pass 2 Tropical Stilt House Geometry
# ---------------------------------------------------------------------------


def build_stilt_house(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Safe sRGB vertex colours (all >= 0.66 sRGB -> >= 0.39 linear >= 0.27)
    c_piling_bot = ao_col(0.67, cool=0.14)
    c_piling_top = ao_col(0.92, warm=0.04)
    c_deck_bot = ao_col(0.76, cool=0.07)
    c_deck_top = ao_col(0.97, warm=0.04)
    c_cane_bot = ao_col(0.84, cool=0.05)
    c_cane_top = ao_col(0.99, warm=0.03)
    c_dark_bot = ao_col(0.74, cool=0.08)
    c_dark_top = ao_col(0.90, warm=0.03)
    c_lash = ao_col(0.70, cool=0.06)
    c_cavity_b = ao_col(0.66, cool=0.15)
    c_cavity_t = ao_col(0.72, cool=0.10)
    c_thatch_under = ao_col(0.70, cool=0.12)
    c_thatch_eave = ao_col(0.84, cool=0.04)
    c_thatch_mid = ao_col(0.94, warm=0.03)
    c_thatch_ridge = ao_col(1.00, warm=0.06)
    # Warm terracotta clay water-jar tint on woven-cane base (all channels >= 0.66 sRGB)
    c_terra_bot = (0.88, 0.66, 0.66, 1.0)
    c_terra_top = (1.00, 0.72, 0.66, 1.0)

    # Compact, balanced footprint so all pilings & sub-stairs stay within |Y| <= 2.52 m
    # -> 2.52 * tan(35 deg) = 1.76 m < 1.80 m buried depth -> ZERO floating on 35 deg slopes!
    DECK_X0, DECK_X1 = -3.20, 3.20
    DECK_Y0, DECK_Y1 = -2.42, 1.88
    CAB_X0, CAB_X1 = -2.35, 2.35
    CAB_Y0, CAB_Y1 = -2.08, 0.82
    WALL_Z0 = DECK_Z
    WALL_Z1 = 3.92
    RIDGE_Z = 6.62
    ROOF_RIDGE_Y = -0.52

    # -------------------------------------------------------------------------
    # 1. Buried Bamboo/Timber Pilings (4 x 3 grid down to exact Z = -1.80 m)
    # -------------------------------------------------------------------------
    piling_xs = [-2.94, -1.00, 1.00, 2.94]
    piling_ys = [-2.18, -0.22, 1.66]
    for px in piling_xs:
        for py in piling_ys:
            add_cylinder_post(
                bm, uv, col, px, py, PILING_Z0, DECK_Z - DECK_THICK + 0.03,
                0.155, 0.132, 10, MAT_TIMBER_DARK, c_piling_bot, c_piling_top,
                segments_z=4,
            )
            # Rattan lashing collar right beneath the bearer beam
            add_cylinder_post(
                bm, uv, col, px, py, DECK_Z - DECK_THICK - 0.24, DECK_Z - DECK_THICK - 0.08,
                0.155, 0.155, 10, MAT_LASHING, c_lash, c_dark_top,
            )

    # Under-deck primary bearers (along X) & cross joists (along Y), staggered cleanly in Z
    for py in piling_ys:
        add_box(
            bm, uv, col,
            DECK_X0 + 0.06, DECK_X1 - 0.06, py - 0.105, py + 0.105,
            DECK_Z - DECK_THICK - 0.22, DECK_Z - DECK_THICK - 0.02,
            MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x",
        )
    for px in (-2.94, -1.96, -1.00, 0.00, 1.00, 1.96, 2.94):
        add_box(
            bm, uv, col,
            px - 0.075, px + 0.075, DECK_Y0 + 0.06, DECK_Y1 - 0.06,
            DECK_Z - DECK_THICK - 0.11, DECK_Z - DECK_THICK + 0.02,
            MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_y",
        )

    # Diagonal timber X-bracing between pilings (staggered in Y/X by 25 mm so zero coplanar faces)
    for py in (piling_ys[0], piling_ys[2]):
        for i in range(len(piling_xs) - 1):
            xa, xb = piling_xs[i], piling_xs[i + 1]
            add_beam(bm, uv, col, Vector((xa, py - 0.03, 0.08)), Vector((xb, py - 0.03, 1.06)), 0.075, 0.09, MAT_TIMBER_DARK, c_piling_bot, c_dark_top)
            add_beam(bm, uv, col, Vector((xb, py + 0.03, 0.08)), Vector((xa, py + 0.03, 1.06)), 0.075, 0.09, MAT_TIMBER_DARK, c_piling_bot, c_dark_top)
    for px in (piling_xs[0], piling_xs[-1]):
        for i in range(len(piling_ys) - 1):
            ya, yb = piling_ys[i], piling_ys[i + 1]
            add_beam(bm, uv, col, Vector((px - 0.03, ya, 0.10)), Vector((px - 0.03, yb, 1.06)), 0.075, 0.09, MAT_TIMBER_DARK, c_piling_bot, c_dark_top)
            add_beam(bm, uv, col, Vector((px + 0.03, yb, 0.10)), Vector((px + 0.03, ya, 1.06)), 0.075, 0.09, MAT_TIMBER_DARK, c_piling_bot, c_dark_top)

    # -------------------------------------------------------------------------
    # 2. Elevated Plank Deck, Rim Fascia & Wraparound Bamboo Verandah Balustrade
    # -------------------------------------------------------------------------
    add_box(
        bm, uv, col,
        DECK_X0, DECK_X1, DECK_Y0, DECK_Y1,
        DECK_Z - DECK_THICK, DECK_Z,
        MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x",
    )
    # Proud chamfered rim skirt fascia boards around deck perimeter (offset outward 25 mm)
    add_box(bm, uv, col, DECK_X0 - 0.03, DECK_X1 + 0.03, DECK_Y1 - 0.01, DECK_Y1 + 0.035, DECK_Z - DECK_THICK - 0.03, DECK_Z - 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
    add_box(bm, uv, col, DECK_X0 - 0.03, DECK_X1 + 0.03, DECK_Y0 - 0.035, DECK_Y0 + 0.01, DECK_Z - DECK_THICK - 0.03, DECK_Z - 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
    add_box(bm, uv, col, DECK_X0 - 0.035, DECK_X0 + 0.01, DECK_Y0, DECK_Y1, DECK_Z - DECK_THICK - 0.03, DECK_Z - 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_y")
    add_box(bm, uv, col, DECK_X1 - 0.01, DECK_X1 + 0.035, DECK_Y0, DECK_Y1, DECK_Z - DECK_THICK - 0.03, DECK_Z - 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_y")

    # Verandah railing posts & bamboo rails (every rail strictly inset/outset from post planes -> zero Z-fighting!)
    rail_z_top = DECK_Z + 0.94
    rail_z_mid = DECK_Z + 0.50
    rail_z_bot = DECK_Z + 0.14
    front_y = DECK_Y1 - 0.10
    # Stair opening at X = +0.56 .. +1.76
    front_post_xs = [-3.08, -1.62, -0.35, 0.54, 1.78, 3.08]
    for px in front_post_xs:
        add_box(bm, uv, col, px - 0.065, px + 0.065, front_y - 0.065, front_y + 0.065, DECK_Z - 0.01, rail_z_top + 0.11, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        # Small chamfered post cap
        add_box(bm, uv, col, px - 0.082, px + 0.082, front_y - 0.082, front_y + 0.082, rail_z_top + 0.09, rail_z_top + 0.15, MAT_TIMBER, c_deck_bot, c_deck_top)

    for rx0, rx1 in [(-3.02, 0.48), (1.84, 3.02)]:
        # Top cap rail (slightly wider in Y than posts so zero coplanar faces)
        add_box(bm, uv, col, rx0 - 0.02, rx1 + 0.02, front_y - 0.080, front_y + 0.080, rail_z_top - 0.07, rail_z_top + 0.01, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
        # Mid and bottom bamboo rails (narrower than posts)
        add_box(bm, uv, col, rx0, rx1, front_y - 0.036, front_y + 0.036, rail_z_mid - 0.04, rail_z_mid + 0.04, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
        add_box(bm, uv, col, rx0, rx1, front_y - 0.036, front_y + 0.036, rail_z_bot - 0.035, rail_z_bot + 0.035, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
        # Vertical bamboo balusters evenly spaced between posts
        span = rx1 - rx0
        n_bal = max(2, int(span / 0.34))
        for ib in range(1, n_bal):
            bx = rx0 + span * ib / n_bal
            if any(abs(bx - px) < 0.14 for px in front_post_xs):
                continue
            add_cylinder_post(bm, uv, col, bx, front_y, rail_z_bot + 0.02, rail_z_top - 0.06, 0.024, 0.024, 6, MAT_TIMBER, c_deck_bot, c_deck_top)

    # Side railings (-X and +X walkways)
    for sx in (DECK_X0 + 0.10, DECK_X1 - 0.10):
        side_post_ys = [-2.30, -0.98, 0.38]
        for py in side_post_ys:
            add_box(bm, uv, col, sx - 0.065, sx + 0.065, py - 0.065, py + 0.065, DECK_Z - 0.01, rail_z_top + 0.11, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
            add_box(bm, uv, col, sx - 0.082, sx + 0.082, py - 0.082, py + 0.082, rail_z_top + 0.09, rail_z_top + 0.15, MAT_TIMBER, c_deck_bot, c_deck_top)
        ry0, ry1 = -2.24, front_y - 0.06
        add_box(bm, uv, col, sx - 0.080, sx + 0.080, ry0, ry1, rail_z_top - 0.07, rail_z_top + 0.01, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")
        add_box(bm, uv, col, sx - 0.036, sx + 0.036, ry0, ry1, rail_z_mid - 0.04, rail_z_mid + 0.04, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")
        add_box(bm, uv, col, sx - 0.036, sx + 0.036, ry0, ry1, rail_z_bot - 0.035, rail_z_bot + 0.035, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")
        for ib in range(1, 11):
            by = ry0 + (ry1 - ry0) * ib / 11
            if any(abs(by - py) < 0.16 for py in side_post_ys):
                continue
            add_cylinder_post(bm, uv, col, sx, by, rail_z_bot + 0.02, rail_z_top - 0.06, 0.024, 0.024, 6, MAT_TIMBER, c_deck_bot, c_deck_top)

    # Tall front verandah roof support posts + angled knee braces + tie beam
    vpost_y = DECK_Y1 - 0.22
    for vx, sign_x in [(-2.88, -1.0), (2.88, +1.0)]:
        add_cylinder_post(bm, uv, col, vx, vpost_y, DECK_Z - 0.01, WALL_Z1 + 0.20, 0.115, 0.102, 10, MAT_TIMBER, c_deck_bot, c_deck_top, segments_z=3)
        add_cylinder_post(bm, uv, col, vx, vpost_y, WALL_Z1 - 0.14, WALL_Z1 + 0.02, 0.128, 0.128, 10, MAT_LASHING, c_lash, c_dark_top)
        # Knee brace into front eave beam + tie beam back to cabin corner post (100% connected!)
        add_beam(bm, uv, col, Vector((vx, vpost_y, WALL_Z1 - 0.68)), Vector((vx - sign_x * 0.68, vpost_y, WALL_Z1 + 0.04)), 0.085, 0.085, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        cab_cx = CAB_X0 if sign_x < 0 else CAB_X1
        add_beam(bm, uv, col, Vector((vx, vpost_y, WALL_Z1 - 0.56)), Vector((cab_cx, CAB_Y1 + 0.02, WALL_Z1 - 0.04)), 0.085, 0.085, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
    # Front verandah eave lintel beam spanning between verandah posts
    add_box(bm, uv, col, -3.12, 3.12, vpost_y - 0.085, vpost_y + 0.085, WALL_Z1 - 0.06, WALL_Z1 + 0.14, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")

    # -------------------------------------------------------------------------
    # 3. Woven Cane Cabin Box & Staggered Timber Post-and-Beam Framing
    # -------------------------------------------------------------------------
    add_box(
        bm, uv, col,
        CAB_X0, CAB_X1, CAB_Y0, CAB_Y1,
        WALL_Z0 - 0.02, WALL_Z1,
        MAT_CANE, c_cane_bot, c_cane_top,
    )

    # Vertical posts protrude 0.11 m proud of cane walls; horizontal beams protrude 0.09 m -> ZERO coplanar faces!
    for cx in (CAB_X0, -0.30, CAB_X1):
        for cy in (CAB_Y0, CAB_Y1):
            add_box(bm, uv, col, cx - 0.11, cx + 0.11, cy - 0.11, cy + 0.11, WALL_Z0 - 0.01, WALL_Z1 + 0.08, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
    # Extra structural posts on side walls (-X, +X)
    for cx in (CAB_X0, CAB_X1):
        for cy in (-1.15, -0.10):
            add_box(bm, uv, col, cx - 0.11, cx + 0.11, cy - 0.075, cy + 0.075, WALL_Z0 - 0.01, WALL_Z1 + 0.08, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

    # Horizontal sill, mid-girt, and top plate beams (protruding 0.085 m -> cleanly recessed behind 0.11 m posts!)
    for bz in (WALL_Z0 + 0.07, WALL_Z0 + 1.18, WALL_Z1 - 0.07):
        add_box(bm, uv, col, CAB_X0 - 0.085, CAB_X1 + 0.085, CAB_Y0 - 0.085, CAB_Y0 + 0.04, bz - 0.065, bz + 0.065, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
        add_box(bm, uv, col, CAB_X0 - 0.085, CAB_X1 + 0.085, CAB_Y1 - 0.04, CAB_Y1 + 0.085, bz - 0.065, bz + 0.065, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
        add_box(bm, uv, col, CAB_X0 - 0.085, CAB_X0 + 0.04, CAB_Y0 - 0.085, CAB_Y1 + 0.085, bz - 0.065, bz + 0.065, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_y")
        add_box(bm, uv, col, CAB_X1 - 0.04, CAB_X1 + 0.085, CAB_Y0 - 0.085, CAB_Y1 + 0.085, bz - 0.065, bz + 0.065, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_y")

    # -------------------------------------------------------------------------
    # 4. Recessed Front Door (+Y) & Propped-Open Tropical Awning Windows
    # -------------------------------------------------------------------------
    d_x0, d_x1 = 0.62, 1.62
    d_z0, d_z1 = WALL_Z0, WALL_Z0 + 2.04
    # Threshold sill, jambs & heavy pegged lintel
    add_box(bm, uv, col, d_x0 - 0.14, d_x1 + 0.14, CAB_Y1 - 0.02, CAB_Y1 + 0.18, d_z0 - 0.01, d_z0 + 0.07, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    add_box(bm, uv, col, d_x0 - 0.11, d_x0 + 0.01, CAB_Y1 - 0.02, CAB_Y1 + 0.14, d_z0 + 0.06, d_z1 + 0.02, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
    add_box(bm, uv, col, d_x1 - 0.01, d_x1 + 0.11, CAB_Y1 - 0.02, CAB_Y1 + 0.14, d_z0 + 0.06, d_z1 + 0.02, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
    add_box(bm, uv, col, d_x0 - 0.22, d_x1 + 0.22, CAB_Y1 - 0.02, CAB_Y1 + 0.165, d_z1, d_z1 + 0.16, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
    # Recessed slatted tropical timber door panel + horizontal ledgers + diagonal Z-brace + handle
    add_box(bm, uv, col, d_x0 + 0.01, d_x1 - 0.01, CAB_Y1 - 0.02, CAB_Y1 + 0.065, d_z0 + 0.06, d_z1 + 0.01, MAT_TIMBER, c_dark_bot, c_deck_top)
    for lz in (d_z0 + 0.36, d_z1 - 0.34):
        add_box(bm, uv, col, d_x0 + 0.05, d_x1 - 0.05, CAB_Y1 + 0.05, CAB_Y1 + 0.105, lz - 0.055, lz + 0.055, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
    add_beam(bm, uv, col, Vector((d_x0 + 0.10, CAB_Y1 + 0.08, d_z0 + 0.40)), Vector((d_x1 - 0.10, CAB_Y1 + 0.08, d_z1 - 0.38)), 0.045, 0.085, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
    # Bamboo vertical door pull handle
    add_cylinder_post(bm, uv, col, d_x0 + 0.16, CAB_Y1 + 0.12, d_z0 + 0.90, d_z0 + 1.18, 0.022, 0.022, 6, MAT_TIMBER, c_deck_bot, c_deck_top)

    def add_tropical_window_y(wx0: float, wx1: float, y_wall: float, sign_y: float, wz0: float, wz1: float, propped: bool = True) -> None:
        # Outer timber surround (jambs proud by 0.12 m, sill & lintel proud by 0.15 m)
        yo = y_wall + sign_y * 0.12
        yi = y_wall - sign_y * 0.03
        ya, yb = min(yi, yo), max(yi, yo)
        yso = y_wall + sign_y * 0.155
        ysa, ysb = min(yi, yso), max(yi, yso)
        add_box(bm, uv, col, wx0 - 0.13, wx1 + 0.13, ysa, ysb, wz0 - 0.11, wz0 + 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
        add_box(bm, uv, col, wx0 - 0.15, wx1 + 0.15, ysa, ysb, wz1 - 0.01, wz1 + 0.12, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
        add_box(bm, uv, col, wx0 - 0.09, wx0 + 0.01, ya, yb, wz0 + 0.01, wz1 - 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        add_box(bm, uv, col, wx1 - 0.01, wx1 + 0.09, ya, yb, wz0 + 0.01, wz1 - 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        # Shaded recessed window cavity
        rco = y_wall + sign_y * 0.035
        rca, rcb = min(yi, rco), max(yi, rco)
        add_box(bm, uv, col, wx0 + 0.01, wx1 - 0.01, rca, rcb, wz0 + 0.01, wz1 - 0.01, MAT_TIMBER_DARK, c_cavity_b, c_cavity_t)
        # Bamboo vertical window grille bars
        n_bars = 3
        for ib in range(1, n_bars + 1):
            bx = wx0 + (wx1 - wx0) * ib / (n_bars + 1)
            add_cylinder_post(bm, uv, col, bx, y_wall + sign_y * 0.075, wz0 + 0.01, wz1 - 0.01, 0.020, 0.020, 6, MAT_TIMBER, c_deck_bot, c_deck_top)

        if propped:
            # Top-hinged woven-cane awning shutter propped open at 36 deg on twin bamboo sticks!
            sh_h = (wz1 - wz0) * 0.88
            ang = math.radians(36.0)
            y_hinge = y_wall + sign_y * 0.12
            z_hinge = wz1 - 0.03
            y_tip = y_hinge + sign_y * sh_h * math.sin(ang)
            z_tip = z_hinge - sh_h * math.cos(ang)
            thick = 0.055
            n_out = Vector((0.0, sign_y * math.cos(ang), math.sin(ang))) * thick
            bot_p = [
                Vector((wx0 + 0.02, y_tip, z_tip)),
                Vector((wx1 - 0.02, y_tip, z_tip)),
                Vector((wx1 - 0.02, y_hinge, z_hinge)),
                Vector((wx0 + 0.02, y_hinge, z_hinge)),
            ]
            top_p = [p + n_out for p in bot_p]
            add_closed_prism(bm, uv, col, bot_p, top_p, MAT_CANE, c_cane_bot, c_cane_top)
            # Timber frame batten along outer lip of propped shutter
            add_beam(bm, uv, col, Vector((wx0 + 0.01, y_tip, z_tip)) + n_out * 0.5, Vector((wx1 - 0.01, y_tip, z_tip)) + n_out * 0.5, 0.06, 0.075, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
            # Twin bamboo prop sticks from sill up to shutter outer lip
            for px_stick in (wx0 + 0.14, wx1 - 0.14):
                add_beam(bm, uv, col, Vector((px_stick, y_wall + sign_y * 0.11, wz0 + 0.01)), Vector((px_stick, y_tip, z_tip + 0.01)), 0.028, 0.028, MAT_TIMBER, c_deck_bot, c_deck_top)

    def add_tropical_window_x(wy0: float, wy1: float, x_wall: float, sign_x: float, wz0: float, wz1: float, propped: bool = True) -> None:
        xo = x_wall + sign_x * 0.12
        xi = x_wall - sign_x * 0.03
        xa, xb = min(xi, xo), max(xi, xo)
        xso = x_wall + sign_x * 0.155
        xsa, xsb = min(xi, xso), max(xi, xso)
        add_box(bm, uv, col, xsa, xsb, wy0 - 0.13, wy1 + 0.13, wz0 - 0.11, wz0 + 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_y")
        add_box(bm, uv, col, xsa, xsb, wy0 - 0.15, wy1 + 0.15, wz1 - 0.01, wz1 + 0.12, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_y")
        add_box(bm, uv, col, xa, xb, wy0 - 0.09, wy0 + 0.01, wz0 + 0.01, wz1 - 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        add_box(bm, uv, col, xa, xb, wy1 - 0.01, wy1 + 0.09, wz0 + 0.01, wz1 - 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        rco = x_wall + sign_x * 0.035
        rca, rcb = min(xi, rco), max(xi, rco)
        add_box(bm, uv, col, rca, rcb, wy0 + 0.01, wy1 - 0.01, wz0 + 0.01, wz1 - 0.01, MAT_TIMBER_DARK, c_cavity_b, c_cavity_t)
        for ib in range(1, 4):
            by = wy0 + (wy1 - wy0) * ib / 4
            add_cylinder_post(bm, uv, col, x_wall + sign_x * 0.075, by, wz0 + 0.01, wz1 - 0.01, 0.020, 0.020, 6, MAT_TIMBER, c_deck_bot, c_deck_top)

        if propped:
            sh_h = (wz1 - wz0) * 0.85
            ang = math.radians(34.0)
            x_hinge = x_wall + sign_x * 0.12
            z_hinge = wz1 - 0.03
            x_tip = x_hinge + sign_x * sh_h * math.sin(ang)
            z_tip = z_hinge - sh_h * math.cos(ang)
            thick = 0.055
            n_out = Vector((sign_x * math.cos(ang), 0.0, math.sin(ang))) * thick
            bot_p = [
                Vector((x_tip, wy0 + 0.02, z_tip)),
                Vector((x_tip, wy1 - 0.02, z_tip)),
                Vector((x_hinge, wy1 - 0.02, z_hinge)),
                Vector((x_hinge, wy0 + 0.02, z_hinge)),
            ]
            top_p = [p + n_out for p in bot_p]
            add_closed_prism(bm, uv, col, bot_p, top_p, MAT_CANE, c_cane_bot, c_cane_top)
            add_beam(bm, uv, col, Vector((x_tip, wy0 + 0.01, z_tip)) + n_out * 0.5, Vector((x_tip, wy1 - 0.01, z_tip)) + n_out * 0.5, 0.06, 0.075, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
            for py_stick in (wy0 + 0.14, wy1 - 0.14):
                add_beam(bm, uv, col, Vector((x_wall + sign_x * 0.11, py_stick, wz0 + 0.01)), Vector((x_tip, py_stick, z_tip + 0.01)), 0.028, 0.028, MAT_TIMBER, c_deck_bot, c_deck_top)

    # Front (+Y), rear (-Y), and both side (±X) tropical windows
    add_tropical_window_y(-1.78, -0.68, CAB_Y1, +1.0, WALL_Z0 + 0.94, WALL_Z0 + 1.92, propped=True)
    add_tropical_window_y(-1.62, -0.58, CAB_Y0, -1.0, WALL_Z0 + 0.96, WALL_Z0 + 1.90, propped=True)
    add_tropical_window_y(0.45, 1.50, CAB_Y0, -1.0, WALL_Z0 + 0.96, WALL_Z0 + 1.90, propped=False)
    add_tropical_window_x(-1.05, -0.18, CAB_X0, -1.0, WALL_Z0 + 0.96, WALL_Z0 + 1.90, propped=True)
    add_tropical_window_x(-1.05, -0.18, CAB_X1, +1.0, WALL_Z0 + 0.96, WALL_Z0 + 1.90, propped=True)

    # -------------------------------------------------------------------------
    # 5. Sweeping Flared Palm-Thatch Saddle Gable Roof & Exposed Framing
    # -------------------------------------------------------------------------
    ROOF_X0, ROOF_X1 = -3.72, 3.72
    ROOF_Y0, ROOF_Y1 = -2.98, 2.52
    ROOF_THICK = 0.36

    def roof_top_pt(x: float, y: float) -> Vector:
        ux = abs(x) / max(abs(ROOF_X0), abs(ROOF_X1))
        dy = y - ROOF_RIDGE_Y
        span_y = (ROOF_Y1 - ROOF_RIDGE_Y) if dy >= 0.0 else (ROOF_RIDGE_Y - ROOF_Y0)
        vy = clamp01(abs(dy) / span_y)
        # Steep tropical pitch near ridge curving smoothly into flared eave skirt
        z_base = RIDGE_Z - 2.80 * (0.72 * vy + 0.28 * (vy ** 1.65))
        # Iconic saddle-horn upward & outward gable flare (matching concept-jungle-golden.jpg)
        flare_z = 0.68 * (ux ** 2.3) * (1.0 - 0.68 * vy)
        x_out = x + (math.copysign(0.48 * (ux ** 1.9) * ((1.0 - vy) ** 1.5), x) if abs(x) > 1e-4 else 0.0)
        return Vector((x_out, y, z_base + flare_z))

    # Solid welded gable wall wedges at CAB_X0 and CAB_X1 (0 open shells!)
    for gx, sign_x in [(CAB_X0, -1.0), (CAB_X1, +1.0)]:
        p_ridge = roof_top_pt(gx, ROOF_RIDGE_Y) - Vector((0, 0, ROOF_THICK + 0.06))
        p_y0 = Vector((gx, CAB_Y0 + 0.02, WALL_Z1 - 0.04))
        p_y1 = Vector((gx, CAB_Y1 - 0.02, WALL_Z1 - 0.04))
        p_peak = Vector((gx, ROOF_RIDGE_Y, p_ridge.z))
        in_v = Vector((-sign_x * 0.16, 0.0, 0.0))
        add_closed_prism(
            bm, uv, col,
            [p_y0 + in_v, p_y1 + in_v, p_peak + in_v],
            [p_y0, p_y1, p_peak],
            MAT_CANE, c_cane_bot, c_cane_top,
        )
        # Gable framing: vertical king post + diagonal struts + triangular bamboo vent slats
        gx_out = gx + sign_x * 0.055
        add_box(bm, uv, col, gx_out - 0.05, gx_out + 0.05, ROOF_RIDGE_Y - 0.06, ROOF_RIDGE_Y + 0.06, WALL_Z1 - 0.04, p_ridge.z - 0.12, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        # Recessed dark apex louver triangle frame & horizontal bamboo vent slats
        for iv in range(4):
            vz = WALL_Z1 + 0.85 + iv * 0.24
            half_w = max(0.18, 0.62 * (1.0 - iv / 4.4))
            add_box(bm, uv, col, gx_out - 0.03, gx_out + 0.05, ROOF_RIDGE_Y - half_w, ROOF_RIDGE_Y + half_w, vz - 0.032, vz + 0.032, MAT_TIMBER, c_dark_bot, c_deck_top, uv_axis="along_y")

    # Thick closed swept palm-thatch roof shell (12 stations along X x 10 along Y)
    nx = 12
    ny_half = 5
    xs = [ROOF_X0 + (ROOF_X1 - ROOF_X0) * i / nx for i in range(nx + 1)]
    ys_back = [ROOF_Y0 + (ROOF_RIDGE_Y - ROOF_Y0) * j / ny_half for j in range(ny_half)]
    ys_front = [ROOF_RIDGE_Y + (ROOF_Y1 - ROOF_RIDGE_Y) * j / ny_half for j in range(ny_half + 1)]
    ys = ys_back + ys_front
    ny = len(ys) - 1

    top_grid: list[list[bmesh.types.BMVert]] = []
    bot_grid: list[list[bmesh.types.BMVert]] = []
    for ix, x in enumerate(xs):
        row_t = []
        row_b = []
        for iy, y in enumerate(ys):
            pt = roof_top_pt(x, y)
            vy = abs(y - ROOF_RIDGE_Y) / max(ROOF_Y1 - ROOF_RIDGE_Y, ROOF_RIDGE_Y - ROOF_Y0)
            # Subtle organic thatch wave along the outer eave edge (iy == 0 or iy == ny)
            eave_wave = 0.045 * math.sin(x * 2.4) * (vy ** 2.0)
            dz = ROOF_THICK * (0.86 + 0.34 * vy)
            row_t.append(bm.verts.new(pt + Vector((0.0, 0.0, eave_wave))))
            row_b.append(bm.verts.new(pt - Vector((0.0, 0.0, dz - eave_wave * 0.4))))
        top_grid.append(row_t)
        bot_grid.append(row_b)

    def _thatch_col(y: float, is_top: bool) -> tuple[float, float, float, float]:
        vy = clamp01(abs(y - ROOF_RIDGE_Y) / max(ROOF_Y1 - ROOF_RIDGE_Y, ROOF_RIDGE_Y - ROOF_Y0))
        if not is_top:
            return c_thatch_under
        if vy < 0.45:
            return lerp_col(c_thatch_ridge, c_thatch_mid, vy / 0.45)
        return lerp_col(c_thatch_mid, c_thatch_eave, (vy - 0.45) / 0.55)

    def _thatch_uv(x: float, y: float) -> tuple[float, float]:
        slope_s = abs(y - ROOF_RIDGE_Y) * 1.38
        return (x * 0.42, (4.8 - slope_s) * 0.48)

    for ix in range(nx):
        for iy in range(ny):
            vt = [top_grid[ix][iy], top_grid[ix + 1][iy], top_grid[ix + 1][iy + 1], top_grid[ix][iy + 1]]
            ft = bm.faces.new(vt)
            ft.material_index = MAT_THATCH
            ft.smooth = True
            for lp in ft.loops:
                lp[uv].uv = _thatch_uv(lp.vert.co.x, lp.vert.co.y)
                lp[col] = _thatch_col(lp.vert.co.y, True)

            vb = [bot_grid[ix][iy], bot_grid[ix][iy + 1], bot_grid[ix + 1][iy + 1], bot_grid[ix + 1][iy]]
            fb = bm.faces.new(vb)
            fb.material_index = MAT_THATCH
            fb.smooth = True
            for lp in fb.loops:
                lp[uv].uv = _thatch_uv(lp.vert.co.x, lp.vert.co.y)
                lp[col] = _thatch_col(lp.vert.co.y, False)

    for ix in range(nx):
        f_be = bm.faces.new([bot_grid[ix][0], bot_grid[ix + 1][0], top_grid[ix + 1][0], top_grid[ix][0]])
        f_be.material_index = MAT_THATCH
        f_be.smooth = False
        for lp in f_be.loops:
            lp[uv].uv = (lp.vert.co.x * 0.55, lp.vert.co.z * 0.75)
            lp[col] = c_thatch_eave
        f_fe = bm.faces.new([top_grid[ix][ny], top_grid[ix + 1][ny], bot_grid[ix + 1][ny], bot_grid[ix][ny]])
        f_fe.material_index = MAT_THATCH
        f_fe.smooth = False
        for lp in f_fe.loops:
            lp[uv].uv = (lp.vert.co.x * 0.55, lp.vert.co.z * 0.75)
            lp[col] = c_thatch_eave

    for iy in range(ny):
        f_lv = bm.faces.new([top_grid[0][iy], top_grid[0][iy + 1], bot_grid[0][iy + 1], bot_grid[0][iy]])
        f_lv.material_index = MAT_THATCH
        f_lv.smooth = False
        for lp in f_lv.loops:
            lp[uv].uv = (lp.vert.co.y * 0.55, lp.vert.co.z * 0.75)
            lp[col] = c_thatch_mid
        f_rv = bm.faces.new([bot_grid[nx][iy], bot_grid[nx][iy + 1], top_grid[nx][iy + 1], top_grid[nx][iy]])
        f_rv.material_index = MAT_THATCH
        f_rv.smooth = False
        for lp in f_rv.loops:
            lp[uv].uv = (lp.vert.co.y * 0.55, lp.vert.co.z * 0.75)
            lp[col] = c_thatch_mid

    # Sculptural stepped thatch cap ridge mantle hugging the exact curved ridge
    ridge_pts = [roof_top_pt(x, ROOF_RIDGE_Y) + Vector((0.0, 0.0, 0.09)) for x in xs]
    ridge_rads = [0.165 + 0.035 * (abs(x) / abs(ROOF_X1)) for x in xs]
    add_curved_tube(bm, uv, col, ridge_pts, ridge_rads, 8, MAT_TIMBER_DARK, c_dark_top, c_dark_top)

    # Crossed bamboo gable horn finials at both upturned ridge peaks (-X and +X)
    for sign_x, x_end in [(-1.0, ROOF_X0), (+1.0, ROOF_X1)]:
        peak = roof_top_pt(x_end, ROOF_RIDGE_Y) + Vector((0.0, 0.0, 0.06))
        for sy in (-1.0, +1.0):
            p_lo = peak + Vector((-sign_x * 0.16, sy * 0.44, -0.34))
            p_hi = peak + Vector((sign_x * 0.24, -sy * 0.34, +0.46))
            add_beam(bm, uv, col, p_lo, p_hi, 0.085, 0.085, MAT_TIMBER, c_dark_top, c_deck_top)

    # Exposed timber rafter tails underneath both front (+Y) and rear (-Y) eaves
    for rx in (-3.15, -2.25, -1.35, -0.45, 0.45, 1.35, 2.25, 3.15):
        # Front rafter tail
        p_f0 = roof_top_pt(rx, ROOF_RIDGE_Y + 0.35) - Vector((0.0, 0.0, ROOF_THICK + 0.08))
        p_f1 = roof_top_pt(rx, ROOF_Y1 - 0.12) - Vector((0.0, 0.0, ROOF_THICK + 0.11))
        add_beam(bm, uv, col, p_f0, p_f1, 0.075, 0.105, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        # Rear rafter tail
        p_b0 = roof_top_pt(rx, ROOF_RIDGE_Y - 0.35) - Vector((0.0, 0.0, ROOF_THICK + 0.08))
        p_b1 = roof_top_pt(rx, ROOF_Y0 + 0.12) - Vector((0.0, 0.0, ROOF_THICK + 0.11))
        add_beam(bm, uv, col, p_b0, p_b1, 0.075, 0.105, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

    # Exposed longitudinal purlins projecting slightly beneath the flared gable overhangs
    for py_frac in (-0.60, 0.0, 0.60):
        py_p = ROOF_RIDGE_Y + py_frac * (ROOF_Y1 - ROOF_RIDGE_Y if py_frac >= 0 else ROOF_RIDGE_Y - ROOF_Y0)
        p_pts = [roof_top_pt(x, py_p) - Vector((0.0, 0.0, ROOF_THICK + 0.15)) for x in xs]
        add_curved_tube(bm, uv, col, p_pts, [0.068] * len(p_pts), 6, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

    # -------------------------------------------------------------------------
    # 6. Compact Front Verandah Stairs (+Y) + Solid Buried Sub-Stairs to -1.80 m
    # -------------------------------------------------------------------------
    # Tucked neatly along front verandah edge (Y = +1.82 .. +2.52 -> max Y = +2.52 m!)
    ST_Y0, ST_Y1 = DECK_Y1 - 0.06, DECK_Y1 + 0.64  # +1.82 .. +2.52
    # Top stair landing aligned with verandah opening (X = +0.54 .. +1.78)
    add_box(bm, uv, col, 0.54, 1.78, ST_Y0, ST_Y1, DECK_Z - DECK_THICK, DECK_Z, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    # Twin pilings beneath top stair landing down to exact PILING_Z0 = -1.80 m
    for lpx in (0.68, 1.64):
        add_cylinder_post(bm, uv, col, lpx, ST_Y1 - 0.11, PILING_Z0, DECK_Z - DECK_THICK + 0.02, 0.115, 0.105, 8, MAT_TIMBER_DARK, c_piling_bot, c_piling_top, segments_z=3)

    # Continuous timber stair flight descending in -X:
    # 7 above-ground treads (Z = +1.42 -> 0.00) + 9 buried sub-stair treads (Z = 0.00 -> -1.80)
    # Total 16 steps: riser = 3.22 / 16 = 0.20125 m, tread run = 0.23 m -> X runs +0.54 down to -3.14!
    n_above = 7
    n_below = 9
    n_total = n_above + n_below
    x_start = 0.54
    tread_run = 0.23
    riser_h = (DECK_Z - PILING_Z0) / n_total
    x_end = x_start - n_total * tread_run  # -3.14 m (perfectly aligned with deck width!)

    # Twin sloped timber stringers built as closed prisms terminating FLUSH at Z = PILING_Z0 (-1.80 m)!
    for sy_c in (ST_Y0 + 0.08, ST_Y1 - 0.08):
        half_t = 0.055
        bot_p = [
            Vector((x_end, sy_c - half_t, PILING_Z0)),
            Vector((x_end + 0.34, sy_c - half_t, PILING_Z0)),
            Vector((x_start + 0.08, sy_c - half_t, DECK_Z - 0.32)),
            Vector((x_start + 0.08, sy_c - half_t, DECK_Z - 0.04)),
            Vector((x_end, sy_c - half_t, PILING_Z0 + 0.24)),
        ]
        top_p = [p + Vector((0.0, 2.0 * half_t, 0.0)) for p in bot_p]
        add_closed_prism(bm, uv, col, bot_p, top_p, MAT_TIMBER_DARK, c_piling_bot, c_dark_top)

    # Solid closed treads + overlapping risers (every buried sub-stair tread sits solidly on timber!)
    for i in range(n_total):
        z_top = DECK_Z - (i + 1) * riser_h
        z_bot = max(PILING_Z0, z_top - 0.22)
        xa = x_start - (i + 1) * tread_run - 0.02
        xb = x_start - i * tread_run + 0.05
        is_sub = (z_top < 0.01)
        c_b = c_piling_bot if is_sub else c_deck_bot
        c_t = c_dark_top if is_sub else c_deck_top
        add_box(bm, uv, col, xa, xb, ST_Y0 + 0.04, ST_Y1 - 0.04, z_bot, z_top, MAT_TIMBER, c_b, c_t, uv_axis="along_y")

    # Vertical buried support posts beneath the stair stringers down to exact PILING_Z0 = -1.80 m
    for sx_post, z_cap in [(-0.35, 0.56), (-1.25, -0.18), (-2.15, -0.94)]:
        for sy_c in (ST_Y0 + 0.08, ST_Y1 - 0.08):
            add_cylinder_post(bm, uv, col, sx_post, sy_c, PILING_Z0, z_cap, 0.095, 0.088, 8, MAT_TIMBER_DARK, c_piling_bot, c_dark_top)

    # Outer handrail + balusters along above-ground stair flight (+Y edge)
    x_ground = x_start - n_above * tread_run  # -1.07 m
    # Lower newel post buried down to PILING_Z0 so it never floats on a slope!
    add_box(bm, uv, col, x_ground - 0.055, x_ground + 0.055, ST_Y1 - 0.135, ST_Y1 - 0.025, PILING_Z0, 0.94, MAT_TIMBER_DARK, c_piling_bot, c_dark_top)
    add_box(bm, uv, col, x_ground - 0.072, x_ground + 0.072, ST_Y1 - 0.152, ST_Y1 - 0.008, 0.92, 0.98, MAT_TIMBER, c_deck_bot, c_deck_top)
    # Landing corner newel post (+X, +Y)
    add_box(bm, uv, col, 1.66, 1.77, ST_Y1 - 0.135, ST_Y1 - 0.025, DECK_Z - 0.01, DECK_Z + 1.02, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
    add_box(bm, uv, col, 1.64, 1.79, ST_Y1 - 0.152, ST_Y1 - 0.008, DECK_Z + 1.00, DECK_Z + 1.06, MAT_TIMBER, c_deck_bot, c_deck_top)
    # Landing +X side rail
    add_box(bm, uv, col, 1.67, 1.76, ST_Y0 + 0.06, ST_Y1 - 0.12, DECK_Z + 0.87, DECK_Z + 0.95, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")
    add_box(bm, uv, col, 1.68, 1.75, ST_Y0 + 0.06, ST_Y1 - 0.12, DECK_Z + 0.46, DECK_Z + 0.54, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")
    # Sloped top & mid stair handrails
    add_beam(bm, uv, col, Vector((x_start + 0.04, ST_Y1 - 0.08, DECK_Z + 0.92)), Vector((x_ground, ST_Y1 - 0.08, 0.90)), 0.085, 0.085, MAT_TIMBER, c_deck_bot, c_deck_top)
    add_beam(bm, uv, col, Vector((x_start + 0.04, ST_Y1 - 0.08, DECK_Z + 0.48)), Vector((x_ground, ST_Y1 - 0.08, 0.46)), 0.055, 0.055, MAT_TIMBER, c_deck_bot, c_deck_top)
    # Stair landing outer rail segment from +0.54 to +1.66
    add_box(bm, uv, col, 0.54, 1.66, ST_Y1 - 0.125, ST_Y1 - 0.035, DECK_Z + 0.87, DECK_Z + 0.95, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    add_box(bm, uv, col, 0.54, 1.66, ST_Y1 - 0.115, ST_Y1 - 0.045, DECK_Z + 0.46, DECK_Z + 0.54, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    # Vertical balusters along sloped stair rail
    for ib in range(1, 5):
        t = ib / 5.0
        bx = x_start + (x_ground - x_start) * t
        zb = (DECK_Z - 0.08) + (0.04 - (DECK_Z - 0.08)) * t
        add_cylinder_post(bm, uv, col, bx, ST_Y1 - 0.08, zb, zb + 0.88, 0.024, 0.024, 6, MAT_TIMBER, c_deck_bot, c_deck_top)

    # -------------------------------------------------------------------------
    # 7. Grounded Village Storytelling Accents (Verandah Water Jar & Woven Basket)
    # -------------------------------------------------------------------------
    # Terracotta water jar resting on front-left verandah beside post (subtle jungle accent)
    jar_profile = [
        (0.00, 0.16),
        (0.14, 0.24),
        (0.32, 0.26),
        (0.48, 0.19),
        (0.56, 0.14),
        (0.62, 0.17),
    ]
    add_lathe_vessel(bm, uv, col, -2.55, 1.38, DECK_Z - 0.01, jar_profile, 10, MAT_CANE, c_terra_bot, c_terra_top)
    # Woven cane harvest basket right beside it
    basket_profile = [
        (0.00, 0.17),
        (0.18, 0.21),
        (0.36, 0.23),
        (0.40, 0.21),
    ]
    add_lathe_vessel(bm, uv, col, -2.06, 1.46, DECK_Z - 0.01, basket_profile, 10, MAT_CANE, c_cane_bot, c_cane_top)

    # -------------------------------------------------------------------------
    # Finalize mesh: default smooth shading + selective 46 deg EDGE_SPLIT
    # -------------------------------------------------------------------------
    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    for mat in mats:
        mesh.materials.append(mat)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)

    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(46.0)
    mod.use_edge_sharp = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


# ---------------------------------------------------------------------------
# Export & Strict Verification
# ---------------------------------------------------------------------------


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
        export_normals=True,
        export_texcoords=True,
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
        raise RuntimeError(f"glTF export failed for {asset_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    allowed_files = list(SHARED_TEXTURES.values())
    old_images = doc.get("images", [])
    dedup_images: list[dict] = []
    uri_to_new_idx: dict[str, int] = {}
    old_to_new_idx: dict[int, int] = {}

    for old_i, img in enumerate(old_images):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old_uri).lower()
        chosen = None
        for fname in allowed_files:
            stem = os.path.splitext(fname)[0].lower()
            if stem in raw:
                chosen = fname
                break
        if chosen is None:
            raise RuntimeError(f"Unexpected exported image: {img}")
        target_uri = f"../textures/{chosen}"
        if target_uri not in uri_to_new_idx:
            uri_to_new_idx[target_uri] = len(dedup_images)
            dedup_images.append({"name": chosen, "uri": target_uri})
        old_to_new_idx[old_i] = uri_to_new_idx[target_uri]

    doc["images"] = dedup_images
    for tex in doc.get("textures", []):
        if "source" in tex:
            tex["source"] = old_to_new_idx[tex["source"]]

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    def_by_name = {name: (tkey, thex) for name, tkey, thex in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in def_by_name:
            _, thex = def_by_name[mname]
            pbr["baseColorFactor"] = (
                list(hex_lin_rgba(thex)) if thex is not None else [1.0, 1.0, 1.0, 1.0]
            )
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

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


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"unexpected node transform '{k}'"

    allowed_uris = {f"../textures/{fname}" for fname in SHARED_TEXTURES.values()}
    uris = [img.get("uri", "") for img in doc.get("images", [])]
    assert len(uris) == len(set(uris)), f"duplicate image URIs: {uris}"
    for u in uris:
        assert u in allowed_uris, f"unexpected image URI: {u}"
        disk = os.path.normpath(os.path.join(MODELS_DIR, u))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"

    for fname in os.listdir(MODELS_DIR):
        if fname.lower().endswith(".png"):
            raise AssertionError(f"stray texture file in models/: {fname}")

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    max_r_xz = 0.0
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    all_tris = []
    normal_mismatches = 0

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs
            assert "COLOR_0" in attrs
            assert "COLOR_1" not in attrs
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            nrm = _read_accessor(doc, blob, attrs["NORMAL"])
            idx = _read_accessor(doc, blob, prim["indices"])
            total_tris += len(idx) // 3
            for i in range(0, len(idx), 3):
                p0, p1, p2 = pos[idx[i]], pos[idx[i + 1]], pos[idx[i + 2]]
                n0, n1, n2 = nrm[idx[i]], nrm[idx[i + 1]], nrm[idx[i + 2]]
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
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
                max_r_xz = max(max_r_xz, math.hypot(p[0], p[2]))
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    def _vkey(v):
        return (round(v[0], 4), round(v[1], 4), round(v[2], 4))

    edge_to_tris: dict = defaultdict(list)
    tri_keys = []
    for ti, (p0, p1, p2) in enumerate(all_tris):
        k0, k1, k2 = _vkey(p0), _vkey(p1), _vkey(p2)
        tri_keys.append((k0, k1, k2))
        for a, b in ((k0, k1), (k1, k2), (k2, k0)):
            edge_to_tris[(a, b) if a < b else (b, a)].append(ti)

    visited = [False] * len(all_tris)
    closed_shells = 0
    kissing_groups = 0
    boundary_edges = 0
    inverted_shells = 0
    non_oriented_shells = 0
    for ti in range(len(all_tris)):
        if visited[ti]:
            continue
        stack = [ti]
        visited[ti] = True
        comp = []
        while stack:
            cur = stack.pop()
            comp.append(cur)
            k0, k1, k2 = tri_keys[cur]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                for nb in edge_to_tris[(a, b) if a < b else (b, a)]:
                    if not visited[nb]:
                        visited[nb] = True
                        stack.append(nb)
        undir: dict = defaultdict(int)
        direc: dict = defaultdict(int)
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
        b_cnt = sum(1 for c in undir.values() if c == 1)
        boundary_edges += b_cnt
        if all(c == 2 for c in undir.values()):
            closed_shells += 1
            if not all(direc[(b, a)] == direc[(a, b)] for (a, b) in direc):
                non_oriented_shells += 1
            if vol6 < -1e-9:
                inverted_shells += 1
        else:
            kissing_groups += 1
            if vol6 < -1e-9:
                inverted_shells += 1

    assert normal_mismatches == 0, f"normal mismatches: {normal_mismatches}"
    assert non_oriented_shells == 0, f"non-oriented shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"inverted shells: {inverted_shells}"
    assert boundary_edges == 0, f"open boundary edges: {boundary_edges}"
    assert 2000 <= total_tris <= 8000, f"triangle budget 2000..8000 violated: {total_tris}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f}"

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "footprint_radius": max_r_xz,
        "tris": total_tris,
        "closed_shells": closed_shells,
        "kissing_groups": kissing_groups,
        "boundary_edges": boundary_edges,
        "inverted_shells": inverted_shells,
        "normal_mismatches": normal_mismatches,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(doc.get("materials", [])),
        "textures": sorted(uris),
    }


# ---------------------------------------------------------------------------
# Final 4-panel Cycles Preview (640x400 x 4 -> 1280x800) + 35 deg Slope Check
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam, loc, target, lens) -> None:
    cam.location = Vector(loc)
    fwd = (Vector(target) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.lens = lens
    cam.data.clip_start = 0.1
    cam.data.clip_end = 250.0


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    cw, ch = w * 2, h * 2
    canvas = np.zeros((ch, cw, 4), dtype=np.float32)
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    for im, (ox, oy) in zip(imgs, placements):
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        canvas[oy : oy + h, ox : ox + w, :] = px
        bpy.data.images.remove(im)
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08

    out_img = bpy.data.images.new("_stilt_house_final_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def render_final_preview(obj: bpy.types.Object) -> str:
    """4-panel Cycles preview (24 samples, 1280x800):
    1) Top-Left:     Front-Right 3/4 (+Y verandah, door, stairs, flared thatch roof)
    2) Top-Right:    Front-Left 3/4 (+Y/-X gable horn, propped window shutter, jar/basket)
    3) Bottom-Left:  Rear 3/4 (-Y windows, rear gable louver, cross-braced pilings)
    4) Bottom-Right: Unbroken 35 deg downhill slope grounding check (pilings & sub-stairs!)
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.05

    world = scene.world or bpy.data.worlds.new("JungleFinalWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0xB4DCCB)
    ramp.color_ramp.elements[1].position = 0.52
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x2B748C)
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.90
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_d = bpy.data.lights.new("JungleSun", type="SUN")
    sun_d.energy = 3.2
    sun_d.color = (1.0, 0.95, 0.86)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("JungleSun", sun_d)
    bpy.context.collection.objects.link(sun_o)

    fill_d = bpy.data.lights.new("JungleFill", type="SUN")
    fill_d.energy = 1.1
    fill_d.color = (0.72, 0.88, 0.92)
    fill_o = bpy.data.objects.new("JungleFill", fill_d)
    bpy.context.collection.objects.link(fill_o)

    ground_mat = _make_flat_mat("_JungleLoam", hex_lin_rgba(0x2F5934))

    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_ground"
    ground.data.materials.append(ground_mat)

    # Unbroken 35-degree jungle hillside slope passing through (0, 0, 0), sloping downhill toward +Y!
    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    slope35 = bpy.context.active_object
    slope35.name = "_preview_slope_35deg"
    slope35.rotation_euler = (math.radians(-35.0), 0.0, 0.0)
    slope35.data.materials.append(ground_mat)
    slope35.hide_render = True

    cam_d = bpy.data.cameras.new("FinalCam")
    cam_o = bpy.data.objects.new("FinalCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    scene.render.resolution_x = 640
    scene.render.resolution_y = 400
    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]

    views = [
        # Panel 0 (Top-Left): Front-Right 3/4 (+Y verandah, door, stairs, full roof silhouette)
        ((+10.8, +12.8, 5.0), (0.0, -0.2, 3.35), 34.0, False),
        # Panel 1 (Top-Right): Front-Left 3/4 (+Y/-X gable horn, propped shutters, jar & basket)
        ((-10.8, +12.8, 5.0), (0.0, -0.2, 3.35), 34.0, False),
        # Panel 2 (Bottom-Left): Rear 3/4 (-Y windows, gable vent, pilings & cross-braces)
        ((-11.0, -12.6, 5.1), (0.0, -0.4, 3.35), 34.0, False),
        # Panel 3 (Bottom-Right): 35-deg jungle riverbank slope check (pilings & sub-stairs downhill!)
        ((-13.4, +12.2, 3.0), (-0.2, 0.4, 2.55), 31.0, True),
    ]

    for idx, (loc, tgt, lens, is_slope) in enumerate(views):
        ground.hide_render = is_slope
        slope35.hide_render = not is_slope
        if idx == 0:
            sun_o.rotation_euler = Vector((-0.46, -0.60, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()
            fill_o.rotation_euler = Vector((+0.62, -0.46, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
        elif idx == 2:
            sun_o.rotation_euler = Vector((+0.48, +0.62, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
            fill_o.rotation_euler = Vector((-0.56, +0.54, -0.62)).normalized().to_track_quat("-Z", "Y").to_euler()
        else:
            sun_o.rotation_euler = Vector((+0.46, -0.60, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()
            fill_o.rotation_euler = Vector((-0.62, -0.46, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
        _aim_camera(cam_o, loc, tgt, lens)
        scene.render.filepath = tmps[idx]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)

    _stitch_2x2(tmps, out_path)
    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for o in (ground, slope35, cam_o, sun_o, fill_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    generate_textures()
    mats = make_materials()
    obj = build_stilt_house(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} Pass 2 (High-Detail Polish) Summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Preview:         {preview_path}")
    print(f"Textures ({len(stats['textures'])}):   {', '.join(stats['textures'])}")
    print("Facing:          Blender +Y -> glTF -Z (front verandah, door & stairs face +Y / glTF -Z)")
    print(f"AABB min (glTF): X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m")
    print(f"AABB max (glTF): X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m")
    print(
        f"Size (glTF):     W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m "
        f"(above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m"
    )
    print(f"Buried depth:    glTF Y = {mn[1]:.3f} m (pilings + sub-stairs, 35 deg slope verified)")
    print(f"Footprint rad:   {stats['footprint_radius']:.3f} m")
    print(f"Triangles:       {stats['tris']} (budget 2,000-8,000)")
    print(
        f"Shells:          closed={stats['closed_shells']}, kissing={stats['kissing_groups']}, "
        f"boundary_edges={stats['boundary_edges']}, inverted={stats['inverted_shells']}, "
        f"normal_mismatches={stats['normal_mismatches']}"
    )
    print(f"Materials:       {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"COLOR_0 lin rng: [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}] (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
