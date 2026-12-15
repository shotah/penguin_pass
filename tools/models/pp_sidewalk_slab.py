# SPDX-License-Identifier: CC0-1.0
"""Pass 2 Final Polish + glTF Export for `pp_sidewalk_slab`.

Modular overlapping town sidewalk block placed directly along town streets in
front of and slightly under shopfronts/townhouses (`pp_shop_bakery`,
`pp_shop_bike`, `pp_house_1`, `pp_house_2`) at `9.50 m` center-to-center
spacing so adjacent buildings merge seamlessly into one continuous raised
granite-curb sidewalk with zero gaps and zero grass poking through storefronts.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Width along X: exact 10.000 m (`X = -5.000 .. +5.000 m`).
  - Main full-profile span: `X = -5.000 .. +4.500 m` (exact `9.500 m` tiling pitch).
  - Right overlap tongue:   `X = +4.500 .. +5.000 m` (`0.500 m` overlap wing),
    uniformly inset by `4 mm` on Y/Z outer faces so overlapping at `9.50 m`
    spacing has ZERO coplanar faces and ZERO Z-fighting while sealing slight
    road curves or spacing tolerances.
- Depth along Y (Blender) / Z (glTF): exact 5.600 m (`Y = -2.800 .. +2.800 m`):
  - Drainage gutter apron (road-facing front, Blender `-Y` / glTF `+Z`):
    `Y = -2.800 .. -2.500 m` (`0.30 m` deep, nominal `Z = +0.020 m`).
  - Chamfered granite curbstone blocks:
    `Y = -2.500 .. -2.120 m` (`0.38 m` deep, `Z = +0.160 m` top), 10 blocks
    across the `9.50 m` pitch (`0.95 m` each) + 1 inset overlap block.
  - Pedestrian sidewalk flagstone deck:
    `Y = -2.420 .. +1.200 m` (flat curb header `-2.42..-2.12` + subtly crowned
    flagstone courses `-2.12..+1.20` at nominal `Z = +0.160 m`), plus a
    recessed cast-iron gutter storm-grate and a pair of compact cast-iron
    curb bollards on a `4.75 m` cadence (`9.50 m / 2`).
  - Shopfront transition apron:
    `Y = +1.200 .. +2.800 m` at `Z = +0.140 m`, stepping down `2 cm` cleanly
    to slide under building plinths so grass never peeks through.
- Buried granite foundation skirt:
  Solid vertical perimeter skirt down to `Z = -1.800 m` with a closed bottom
  cap (`origin_at_base: false`, `lift_m: 0.0`) so even a 10 deg town street
  slope (`10.0 * tan(10 deg) = 1.763 m`) stays cleanly grounded with zero hover.
- Seamless 512x512 procedural textures (`sidewalk_granite.png`,
  `sidewalk_flagstone.png`, `sidewalk_cobble.png`, sRGB luma `0.18..0.88`) with
  exact integer-pitch world-aligned UVs (`4`, `5`, `6` repeats per `9.500 m`)
  so adjacent tiles align seamlessly across the `9.50 m` overlap seam, plus
  matte vertex-tinted forged dark charcoal-iron (`SidewalkIron`) for bollards
  and storm-grate.
- Geometry & PBR contract:
  100% solid opaque single-sided 3D geometry, default smooth shading +
  `EDGE_SPLIT` (`45 deg`), target ~800-1,400 tris, matte travel-poster PBR
  (`OPAQUE`, `doubleSided = false`, `metallicFactor = 0.0`,
  `roughnessFactor = 0.96`, `KHR_materials_specular.specularFactor = 0.0`),
  linear `COLOR_0 >= 0.27`, zero `COLOR_1`, zero node transforms.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_sidewalk_slab.py"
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

ASSET_ID = "pp_sidewalk_slab"
TEX_SIZE = 512

TEX_GRANITE = "sidewalk_granite.png"
TEX_FLAGSTONE = "sidewalk_flagstone.png"
TEX_COBBLE = "sidewalk_cobble.png"

# Exact structural dimensions (Blender Z-up, metres)
X_MIN = -5.000
X_PITCH_END = 4.500     # 9.500 m tiling pitch
X_MAX = 5.000           # 10.000 m total width (+0.500 m overlap tongue)
TILE_PITCH_X = X_PITCH_END - X_MIN  # exact 9.500 m
OVERLAP_INSET = 0.004   # 4 mm inset on +X overlap tongue -> zero Z-fighting

Y_GUTTER_FRONT = -2.800
Y_CURB_FACE = -2.500    # 0.300 m gutter apron
Y_CURB_TOP_F = -2.420   # 0.080 m bold chamfer nose
Y_CURB_BACK = -2.120    # 0.380 m total curbstone depth
Y_APRON_START = 1.200   # pedestrian deck Y = -2.420..+1.200 m
Y_BACK = 2.800          # 5.600 m total depth

Z_SKIRT_BOT = -1.800
Z_GUTTER_TOP = 0.020
Z_DECK_TOP = 0.160
Z_APRON_TOP = 0.140

# Exact integer-pitch world UV scales (repeats per 9.500 m pitch -> seamless!)
#   Granite:   4 repeats / 9.50 m = 2.375 m tile (4x5 ashlar -> 0.594 m x 0.475 m blocks)
#   Flagstone: 5 repeats / 9.50 m = 1.900 m tile (matches 1.90 m 3D flagstone bays)
#   Cobble:    6 repeats / 9.50 m = 1.583 m tile (6x8 cobble setts -> ~26.4 x 19.8 cm)
UV_GRANITE = 4.0 / TILE_PITCH_X
UV_FLAGSTONE = 5.0 / TILE_PITCH_X
UV_COBBLE = 6.0 / TILE_PITCH_X
UV_IRON = 1.0

# Material slot indices
MAT_GRANITE = 0
MAT_FLAGSTONE = 1
MAT_COBBLE = 2
MAT_IRON = 3

# (material_name, tex_key_or_None, solid_srgb_hex_or_None)
# Textured slots export with baseColorFactor = [1, 1, 1, 1];
# SidewalkIron uses matte forged dark charcoal-iron matching bench_planter_iron.png
MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("SidewalkGranite", "granite", None),
    ("SidewalkFlagstone", "flagstone", None),
    ("SidewalkCobble", "cobble", None),
    ("SidewalkIron", None, 0x36465C),
]


# ---------------------------------------------------------------------------
# Colour & math helpers
# ---------------------------------------------------------------------------


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def srgb_to_lin(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(
    v: float,
    cool: float = 0.0,
    warm: float = 0.0,
) -> tuple[float, float, float, float]:
    """Safe sRGB vertex colour (clamped >= 0.62 sRGB -> linear >= 0.34 >= 0.27)."""
    v = max(0.62, min(1.0, v))
    r = clamp01(v - cool * 0.045 + warm * 0.028)
    g = clamp01(v - cool * 0.012 + warm * 0.012)
    b = clamp01(v + cool * 0.038 - warm * 0.022)
    return (r, g, b, 1.0)


def lerp_col(
    c0: tuple[float, float, float, float],
    c1: tuple[float, float, float, float],
    t: float,
) -> tuple[float, float, float, float]:
    t = clamp01(t)
    return (
        c0[0] * (1.0 - t) + c1[0] * t,
        c0[1] * (1.0 - t) + c1[1] * t,
        c0[2] * (1.0 - t) + c1[2] * t,
        1.0,
    )


# ---------------------------------------------------------------------------
# Vectorized seamless 512x512 procedural textures (sidewalk_*.png)
# ---------------------------------------------------------------------------


def _periodic_vnoise_grid(
    u: np.ndarray, v: np.ndarray, px: int, py: int, seed: int
) -> np.ndarray:
    """Fast vectorized seamless periodic 2D value noise on [0, 1)^2."""
    rng = np.random.default_rng(seed)
    grid = rng.random((py, px), dtype=np.float32)

    x = (u * px) % px
    y = (v * py) % py
    x0 = np.floor(x).astype(np.int32) % px
    y0 = np.floor(y).astype(np.int32) % py
    x1 = (x0 + 1) % px
    y1 = (y0 + 1) % py
    fx = x - np.floor(x)
    fy = y - np.floor(y)
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)

    a = grid[y0, x0]
    b = grid[y0, x1]
    c = grid[y1, x0]
    d = grid[y1, x1]
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _periodic_fbm(
    u: np.ndarray, v: np.ndarray, fx: int, fy: int, octaves: int, seed: int
) -> np.ndarray:
    out = np.zeros_like(u, dtype=np.float32)
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        out += amp * _periodic_vnoise_grid(
            u, v, fx * (1 << o), fy * (1 << o), seed + o * 97
        )
        norm += amp
        amp *= 0.5
    return out / norm


def _save_seamless_png(filename: str, rgb: np.ndarray) -> str:
    """Clamp, verify sRGB luminance strictly in [0.18, 0.88] and tileability,
    and write a 512x512 PNG into godot/assets/penguin-pass/textures/."""
    os.makedirs(TEX_DIR, exist_ok=True)
    rgb = np.clip(rgb.astype(np.float32), 0.0, 1.0)
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    l_min = float(lum.min())
    l_max = float(lum.max())
    l_avg = float(lum.mean())
    assert 0.18 <= l_min and l_max <= 0.88, (
        f"{filename}: sRGB luma [{l_min:.4f}, {l_max:.4f}] outside [0.18, 0.88]"
    )

    # Sanity-check seamless edge continuity (left/right & top/bottom)
    seam_x = float(np.mean(np.abs(rgb[:, 0, :] - rgb[:, -1, :])))
    seam_y = float(np.mean(np.abs(rgb[0, :, :] - rgb[-1, :, :])))
    assert seam_x < 0.035 and seam_y < 0.035, (
        f"{filename}: visible tile seam (dx={seam_x:.4f}, dy={seam_y:.4f})"
    )

    h, w, _ = rgb.shape
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = rgb

    img = bpy.data.images.new(filename, width=w, height=h, alpha=False)
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    path = os.path.join(TEX_DIR, filename)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(
        f"wrote {path} (luma min={l_min:.3f} avg={l_avg:.3f} max={l_max:.3f}, "
        f"seam dx={seam_x:.4f} dy={seam_y:.4f})"
    )
    return path


def generate_textures() -> dict[str, str]:
    """Generate 3 seamless 512x512 matte travel-poster procedural textures
    matching pp_shop_bakery / pp_shop_bike / pp_town_hall."""
    lin = (np.arange(TEX_SIZE, dtype=np.float32) + 0.5) / TEX_SIZE
    u, v = np.meshgrid(lin, lin)  # shape (H, W)

    # ------------------------------------------------------------------
    # 1. sidewalk_granite.png — Chiselled alpine grey-granite curbstone &
    #    foundation ashlar with subtle warm stone grain and mossy lower joints
    # ------------------------------------------------------------------
    g_rows, g_cols = 5, 4
    gw_v = (_periodic_fbm(u, v, 4, 4, 2, seed=101) - 0.5) * 0.009
    gw_u = (_periodic_fbm(u, v, 4, 4, 2, seed=107) - 0.5) * 0.008
    vv = (v + gw_v) % 1.0
    uu = (u + gw_u) % 1.0

    row_i = np.floor(vv * g_rows).astype(np.int32) % g_rows
    v_loc = (vv * g_rows) % 1.0
    # Staggered running-bond ashlar offsets (same cadence as shop_bakery_stone)
    row_stagger = np.array([0.00, 0.50, 0.22, 0.72, 0.38], dtype=np.float32)[row_i]
    u_sh = (uu * g_cols + row_stagger) % g_cols
    col_i = np.floor(u_sh).astype(np.int32) % g_cols
    u_loc = u_sh - np.floor(u_sh)

    rng_g = np.random.default_rng(131)
    blk_val = rng_g.uniform(0.92, 1.07, size=(g_rows, g_cols)).astype(np.float32)[row_i, col_i]
    blk_warm = rng_g.uniform(-0.018, 0.024, size=(g_rows, g_cols)).astype(np.float32)[row_i, col_i]

    # Subtle chiselled alpine granite grain (low-frequency gouache + fine horizontal tooth)
    g_macro = _periodic_fbm(u, v, 5, 5, 3, seed=149)
    g_chisel = _periodic_fbm(u, v, 4, 16, 2, seed=163)
    g_warm_vein = _periodic_fbm(u, v, 6, 4, 2, seed=179)
    g_grain = 0.93 + 0.10 * g_macro + 0.035 * (g_chisel - 0.5)

    # Crisp dressed ashlar top sunlit bevel & bottom cool bevel
    bevel_hi = np.clip((v_loc - 0.84) / 0.12, 0.0, 1.0)
    bevel_lo = np.clip((0.15 - v_loc) / 0.12, 0.0, 1.0)
    bevel = 1.0 + 0.052 * bevel_hi - 0.050 * bevel_lo

    edge_v = np.minimum(v_loc, 1.0 - v_loc)
    edge_u = np.minimum(u_loc, 1.0 - u_loc) * (g_rows / g_cols)
    mortar_w = 0.046
    m_fac = np.minimum(np.clip(edge_v / mortar_w, 0.0, 1.0), np.clip(edge_u / mortar_w, 0.0, 1.0))
    m_sm = m_fac * m_fac * (3.0 - 2.0 * m_fac)

    base_granite = np.array(hex_srgb(0x90979E), dtype=np.float32)
    mortar_col = np.array(hex_srgb(0x5B646F), dtype=np.float32)
    moss_col = np.array(hex_srgb(0x526A48), dtype=np.float32)

    stone_r = (base_granite[0] + blk_warm + 0.016 * (g_warm_vein - 0.45)) * blk_val * g_grain * bevel
    stone_g = (base_granite[1] + blk_warm * 0.45 + 0.008 * (g_warm_vein - 0.45)) * blk_val * g_grain * bevel
    stone_b = (base_granite[2] - blk_warm * 0.55 - 0.012 * (g_warm_vein - 0.45)) * blk_val * g_grain * bevel

    granite_rgb = np.stack([
        mortar_col[0] + (stone_r - mortar_col[0]) * m_sm,
        mortar_col[1] + (stone_g - mortar_col[1]) * m_sm,
        mortar_col[2] + (stone_b - mortar_col[2]) * m_sm,
    ], axis=-1)

    # Restrained organic alpine moss tucked strictly along lower horizontal joints
    moss_noise = _periodic_fbm(u, v, 5, 5, 3, seed=197)
    moss_band = np.clip((0.130 - v_loc) / 0.105, 0.0, 1.0)
    # Stronger inside the mortar crease, feathering gently onto the lower stone lip
    moss_in_joint = (1.0 - m_sm) * 0.80 + m_sm * 0.30
    moss_patch = np.clip((moss_noise - 0.38) / 0.36, 0.0, 1.0)
    moss_mask = np.clip(moss_band * moss_in_joint * moss_patch, 0.0, 0.66)
    granite_rgb = (
        granite_rgb * (1.0 - moss_mask[:, :, None])
        + moss_col[None, None, :] * moss_mask[:, :, None]
    )
    p_granite = _save_seamless_png(TEX_GRANITE, granite_rgb)

    # ------------------------------------------------------------------
    # 2. sidewalk_flagstone.png — Warm sunlit alpine limestone/sandstone
    #    flagstone surface with subtle tonal slab variation, gentle hairline
    #    stone joints, and soft matte gouache grain (calm, zero harsh noise)
    # ------------------------------------------------------------------
    f_rows, f_cols = 2, 2
    fw_v = (_periodic_fbm(u, v, 3, 3, 2, seed=211) - 0.5) * 0.005
    fw_u = (_periodic_fbm(u, v, 3, 3, 2, seed=223) - 0.5) * 0.005
    fvv = (v + fw_v) % 1.0
    fuu = (u + fw_u) % 1.0

    f_ri = np.floor(fvv * f_rows).astype(np.int32) % f_rows
    f_vl = (fvv * f_rows) % 1.0
    f_ush = (fuu * f_cols + 0.5 * (f_ri % 2)) % f_cols
    f_ci = np.floor(f_ush).astype(np.int32) % f_cols
    f_ul = f_ush - np.floor(f_ush)

    # Calm subtle per-slab sandstone/limestone value & temperature shifts
    slab_val = np.array(
        [[0.985, 1.022], [1.012, 0.976]], dtype=np.float32
    )[f_ri, f_ci]
    slab_warm = np.array(
        [[0.010, -0.008], [-0.006, 0.012]], dtype=np.float32
    )[f_ri, f_ci]

    # Soft matte gouache wash (broad low-frequency variation, zero harsh speckle)
    f_wash = _periodic_fbm(u, v, 3, 3, 3, seed=241)
    f_gouache = _periodic_fbm(u, v, 7, 7, 2, seed=257)
    f_bed = _periodic_fbm(u, v, 5, 10, 2, seed=269)
    f_grain = (
        0.968
        + 0.052 * (f_wash - 0.5)
        + 0.026 * (f_gouache - 0.5)
        + 0.016 * (f_bed - 0.5)
    )

    # Gentle hairline stone joints + very subtle dressed lip highlight
    f_ev = np.minimum(f_vl, 1.0 - f_vl)
    f_eu = np.minimum(f_ul, 1.0 - f_ul)
    hairline_w = 0.016
    hj = np.minimum(np.clip(f_ev / hairline_w, 0.0, 1.0), np.clip(f_eu / hairline_w, 0.0, 1.0))
    hj_sm = hj * hj * (3.0 - 2.0 * hj)

    f_bev_hi = np.clip((f_vl - 0.93) / 0.055, 0.0, 1.0) * hj_sm
    f_bev_lo = np.clip((0.06 - f_vl) / 0.045, 0.0, 1.0) * hj_sm
    f_bev = 1.0 + 0.022 * f_bev_hi - 0.022 * f_bev_lo

    base_flag = np.array(hex_srgb(0xC8BEB0), dtype=np.float32)
    joint_flag = np.array(hex_srgb(0x9C9284), dtype=np.float32)

    fr = (base_flag[0] + slab_warm + 0.014 * (f_wash - 0.5)) * slab_val * f_grain * f_bev
    fg = (base_flag[1] + slab_warm * 0.45 + 0.008 * (f_wash - 0.5)) * slab_val * f_grain * f_bev
    fb = (base_flag[2] - slab_warm * 0.40 - 0.008 * (f_wash - 0.5)) * slab_val * f_grain * f_bev

    flag_rgb = np.stack([
        joint_flag[0] + (fr - joint_flag[0]) * hj_sm,
        joint_flag[1] + (fg - joint_flag[1]) * hj_sm,
        joint_flag[2] + (fb - joint_flag[2]) * hj_sm,
    ], axis=-1)
    p_flagstone = _save_seamless_png(TEX_FLAGSTONE, flag_rgb)

    # ------------------------------------------------------------------
    # 3. sidewalk_cobble.png — Warm hand-laid alpine town cobbles for the
    #    drainage gutter apron and shopfront transition strip
    # ------------------------------------------------------------------
    c_rows, c_cols = 8, 6
    cw_v = (_periodic_fbm(u, v, 4, 4, 2, seed=307) - 0.5) * 0.010
    cw_u = (_periodic_fbm(u, v, 4, 4, 2, seed=313) - 0.5) * 0.010
    cvv = (v + cw_v) % 1.0
    cuu = (u + cw_u) % 1.0

    c_ri = np.floor(cvv * c_rows).astype(np.int32) % c_rows
    c_vl = (cvv * c_rows) % 1.0
    # Running-bond stagger with gentle hand-laid variation per course
    c_stagger = np.array(
        [0.00, 0.50, 0.22, 0.70, 0.38, 0.84, 0.14, 0.62], dtype=np.float32
    )[c_ri]
    c_ush = (cuu * c_cols + c_stagger) % c_cols
    c_ci = np.floor(c_ush).astype(np.int32) % c_cols
    c_ul = c_ush - np.floor(c_ush)

    # Tightly-laid rounded-corner superellipse stone mask inside each cobble cell
    du = np.abs(c_ul - 0.5) * 2.0  # 0 at center -> 1 at cell edge
    dv = np.abs(c_vl - 0.5) * 2.0
    # Superellipse p = 4.2 gives crisp hand-dressed worn cobble setts with tight joints
    r_stone = (du ** 4.2 + dv ** 4.2) ** (1.0 / 4.2)
    c_mask = np.clip((0.96 - r_stone) / 0.10, 0.0, 1.0)
    c_mask = c_mask * c_mask * (3.0 - 2.0 * c_mask)

    # Gentle pillowed dome highlight + subtle sunlit top / cool bottom edge
    dome = np.clip(1.0 - 0.13 * (r_stone ** 2), 0.85, 1.01)
    dir_shade = 1.0 + 0.048 * (c_vl - 0.5) - 0.020 * (c_ul - 0.5)

    # Calm warm hand-laid alpine town cobble palette (sandstone, warm taupe, soft granite)
    cobble_palette = np.array([
        hex_srgb(0xAEA08C),  # warm alpine sandstone
        hex_srgb(0x9E978D),  # weathered limestone-taupe
        hex_srgb(0xA4968B),  # soft warm porphyry-sand
        hex_srgb(0x8F959B),  # cool alpine granite sett
        hex_srgb(0xA89D8D),  # sunlit buff stone
    ], dtype=np.float32)
    rng_c = np.random.default_rng(353)
    pal_idx = rng_c.integers(0, len(cobble_palette), size=(c_rows, c_cols))
    c_val = rng_c.uniform(0.95, 1.05, size=(c_rows, c_cols)).astype(np.float32)[c_ri, c_ci]
    base_c = cobble_palette[pal_idx[c_ri, c_ci]]

    c_gouache = 0.96 + 0.08 * _periodic_fbm(u, v, 5, 5, 3, seed=379)
    c_mortar = np.array(hex_srgb(0x6C7076), dtype=np.float32)

    sett_rgb = base_c * (c_val * c_gouache * dome * dir_shade)[:, :, None]
    cobble_rgb = (
        c_mortar[None, None, :] * (1.0 - c_mask[:, :, None])
        + sett_rgb * c_mask[:, :, None]
    )
    p_cobble = _save_seamless_png(TEX_COBBLE, cobble_rgb)

    return {
        "granite": p_granite,
        "flagstone": p_flagstone,
        "cobble": p_cobble,
    }


# ---------------------------------------------------------------------------
# Pass 2 Opaque Matte PBR Materials (3 textured + 1 matte forged iron)
# ---------------------------------------------------------------------------


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    for name, tex_key, hex_code in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=name)
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        nodes.clear()

        out = nodes.new(type="ShaderNodeOutputMaterial")
        bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")

        vc = nodes.new(type="ShaderNodeVertexColor")
        vc.layer_name = "Col"

        mix = nodes.new(type="ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0

        if tex_key is not None:
            tex = nodes.new(type="ShaderNodeTexImage")
            img = bpy.data.images.load(tex_paths[tex_key], check_existing=True)
            img.colorspace_settings.name = "sRGB"
            tex.image = img
            links.new(tex.outputs["Color"], mix.inputs["A"])
        else:
            assert hex_code is not None
            rgb = nodes.new(type="ShaderNodeRGB")
            rgb.outputs[0].default_value = hex_lin_rgba(hex_code)
            links.new(rgb.outputs[0], mix.inputs["A"])

        links.new(vc.outputs["Color"], mix.inputs["B"])
        links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0

        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# BMesh geometry helpers (outward winding, tile-seamless world UVs, smooth)
# ---------------------------------------------------------------------------


def _world_uv(
    p: Vector,
    n: Vector,
    mat_idx: int,
    uv_scale: float,
    planar_xy: bool = False,
) -> tuple[float, float]:
    """Tile-seamless world-aligned UV projection.

    Because `uv_scale` is an exact integer multiple of `1 / 9.500 m` for all
    three masonry/paving textures (`4`, `5`, `6` repeats per pitch), every
    point at `x + 9.500` lands at `u + integer` -> zero texture seam across
    adjacent overlapping sidewalk slabs!
    """
    x_rel = p.x - X_MIN
    if mat_idx == MAT_FLAGSTONE:
        y_rel = p.y - Y_CURB_BACK
    elif mat_idx == MAT_GRANITE:
        y_rel = p.y - Y_CURB_FACE
    else:
        y_rel = p.y - Y_GUTTER_FRONT
    z_rel = p.z - Z_GUTTER_TOP

    if planar_xy:
        return (x_rel * uv_scale, y_rel * uv_scale)

    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (x_rel * uv_scale, y_rel * uv_scale)
    if ax >= ay:
        return (y_rel * uv_scale, z_rel * uv_scale)
    return (x_rel * uv_scale, z_rel * uv_scale)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: list[Vector],
    mat_idx: int,
    cols: list[tuple[float, float, float, float]] | tuple[float, float, float, float],
    expected_n: Vector | None = None,
    uv_scale: float = UV_GRANITE,
    smooth: bool = True,
    uvs: list[tuple[float, float]] | None = None,
    planar_xy: bool = False,
) -> bmesh.types.BMFace:
    is_list = isinstance(cols, list)
    use_pts = list(pts)
    use_cols = list(cols) if is_list else cols
    use_uvs = list(uvs) if uvs is not None else None

    if expected_n is not None and len(use_pts) >= 3:
        e1 = use_pts[1] - use_pts[0]
        e2 = use_pts[2] - use_pts[0]
        if e1.cross(e2).dot(expected_n) < 0.0:
            use_pts.reverse()
            if is_list:
                use_cols.reverse()
            if use_uvs is not None:
                use_uvs.reverse()

    verts = [bm.verts.new(p) for p in use_pts]
    face = bm.faces.new(verts)
    face.material_index = mat_idx
    face.smooth = smooth
    face.normal_update()
    n = face.normal.copy()
    for i, loop in enumerate(face.loops):
        if use_uvs is not None:
            loop[uv_layer].uv = use_uvs[i]
        else:
            loop[uv_layer].uv = _world_uv(loop.vert.co, n, mat_idx, uv_scale, planar_xy=planar_xy)
        loop[col_layer] = use_cols[i] if is_list else use_cols
    return face


def add_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    cap_bottom: bool = True,
    cap_top: bool = True,
    cap_left: bool = True,
    cap_right: bool = True,
    cap_front: bool = True,
    cap_back: bool = True,
    uv_scale: float = 0.45,
) -> None:
    p000 = Vector((x0, y0, z0))
    p100 = Vector((x1, y0, z0))
    p110 = Vector((x1, y1, z0))
    p010 = Vector((x0, y1, z0))

    p001 = Vector((x0, y0, z1))
    p101 = Vector((x1, y0, z1))
    p111 = Vector((x1, y1, z1))
    p011 = Vector((x0, y1, z1))

    if cap_front:
        add_face(bm, uv_layer, col_layer, [p000, p100, p101, p001], mat_idx, [col_bot, col_bot, col_top, col_top], Vector((0, -1, 0)), uv_scale)
    if cap_back:
        add_face(bm, uv_layer, col_layer, [p110, p010, p011, p111], mat_idx, [col_bot, col_bot, col_top, col_top], Vector((0, 1, 0)), uv_scale)
    if cap_left:
        add_face(bm, uv_layer, col_layer, [p010, p000, p001, p011], mat_idx, [col_bot, col_bot, col_top, col_top], Vector((-1, 0, 0)), uv_scale)
    if cap_right:
        add_face(bm, uv_layer, col_layer, [p100, p110, p111, p101], mat_idx, [col_bot, col_bot, col_top, col_top], Vector((1, 0, 0)), uv_scale)
    if cap_top:
        add_face(bm, uv_layer, col_layer, [p001, p101, p111, p011], mat_idx, col_top, Vector((0, 0, 1)), uv_scale)
    if cap_bottom:
        add_face(bm, uv_layer, col_layer, [p010, p110, p100, p000], mat_idx, col_bot, Vector((0, 0, -1)), uv_scale)


def add_extruded_profile_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    profile_yz: list[tuple[float, float, tuple[float, float, float, float]]],
    mat_idx: int,
    cap_left: bool = True,
    cap_right: bool = True,
    uv_scale: float = 0.45,
) -> None:
    """Extrude a closed CCW (in YZ viewed from +X) polygon along X from x0 to x1."""
    n = len(profile_yz)
    ring0 = [Vector((x0, y, z)) for (y, z, _) in profile_yz]
    ring1 = [Vector((x1, y, z)) for (y, z, _) in profile_yz]
    cols = [c for (_, _, c) in profile_yz]

    # Compute polygon centroid in YZ for outward normal verification
    cy = sum(y for (y, _, _) in profile_yz) / n
    cz = sum(z for (_, z, _) in profile_yz) / n

    for i in range(n):
        j = (i + 1) % n
        my = 0.5 * (profile_yz[i][0] + profile_yz[j][0])
        mz = 0.5 * (profile_yz[i][1] + profile_yz[j][1])
        dy = profile_yz[j][0] - profile_yz[i][0]
        dz = profile_yz[j][1] - profile_yz[i][1]
        # Candidate outward normal in YZ perpendicular to edge
        out_n = Vector((0.0, dz, -dy))
        if out_n.dot(Vector((0.0, my - cy, mz - cz))) < 0.0:
            out_n = -out_n
        add_face(
            bm, uv_layer, col_layer,
            [ring0[i], ring1[i], ring1[j], ring0[j]],
            mat_idx,
            [cols[i], cols[i], cols[j], cols[j]],
            expected_n=out_n,
            uv_scale=uv_scale,
        )

    if cap_left:
        add_face(bm, uv_layer, col_layer, ring0, mat_idx, cols, expected_n=Vector((-1, 0, 0)), uv_scale=uv_scale)
    if cap_right:
        add_face(bm, uv_layer, col_layer, ring1, mat_idx, cols, expected_n=Vector((1, 0, 0)), uv_scale=uv_scale)


def add_chamfered_curb_block(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y_front: float,
    y_top_front: float,
    y_back: float,
    z_bot: float,
    z_chamf_lo: float,
    z_top: float,
    joint_bevel: float,
    mat_idx: int,
    tint_shift: float = 0.0,
) -> None:
    """Single dressed granite curbstone block with bold sunlit front chamfer
    and crisp end-joint bevels so every ~0.95 m block reads clearly at 800p."""
    # Outer vertical footprint at joint faces (inset slightly at very top)
    xb0 = x0 + joint_bevel
    xb1 = x1 - joint_bevel
    z_joint = z_top - joint_bevel * 0.85

    c_toe = ao_col(0.74 + tint_shift, cool=0.22)
    c_mid = ao_col(0.88 + tint_shift, cool=0.06)
    c_ch = ao_col(0.97 + tint_shift, warm=0.14)
    c_top = ao_col(0.98 + tint_shift, warm=0.12)
    c_bk = ao_col(0.91 + tint_shift, warm=0.04)

    # Main block cross-section rings at x0 (recessed joint rim), xb0, xb1, x1
    # Profile order (6 pts): bottom-front -> chamfer-lo -> chamfer-hi(top-f) -> top-back -> back-mid -> bottom-back
    def outer_ring(x: float, z_inset: float = 0.0, y_f_inset: float = 0.0) -> list[Vector]:
        return [
            Vector((x, y_front + y_f_inset, z_bot)),
            Vector((x, y_front + y_f_inset, z_chamf_lo)),
            Vector((x, y_top_front + y_f_inset * 0.5, z_top - z_inset)),
            Vector((x, y_back, z_top - z_inset)),
            Vector((x, y_back, z_bot)),
        ]

    r_l0 = outer_ring(x0, z_inset=joint_bevel * 0.85, y_f_inset=joint_bevel * 0.55)
    r_l1 = outer_ring(xb0, z_inset=0.0, y_f_inset=0.0)
    r_r0 = outer_ring(xb1, z_inset=0.0, y_f_inset=0.0)
    r_r1 = outer_ring(x1, z_inset=joint_bevel * 0.85, y_f_inset=joint_bevel * 0.55)

    ring_cols = [c_toe, c_mid, c_ch, c_top, c_bk]
    joint_cols = [ao_col(0.68, cool=0.28), ao_col(0.76, cool=0.20), ao_col(0.80, cool=0.16), ao_col(0.80, cool=0.16), ao_col(0.74, cool=0.20)]

    # 3 longitudinal bands: left joint bevel, main block body, right joint bevel
    bands = [
        (r_l0, r_l1, joint_cols, ring_cols),
        (r_l1, r_r0, ring_cols, ring_cols),
        (r_r0, r_r1, ring_cols, joint_cols),
    ]
    edge_normals = [
        Vector((0.0, -1.0, 0.0)),        # 0->1 lower front face
        Vector((0.0, -0.75, 0.66)),      # 1->2 bold sunlit front chamfer
        Vector((0.0, 0.0, 1.0)),         # 2->3 flat top header
        Vector((0.0, 1.0, 0.0)),         # 3->4 rear curb joint face
        Vector((0.0, 0.0, -1.0)),        # 4->0 bottom seat (enclosed on foundation)
    ]

    # Continuous isometric arc-length V coordinates across the curb profile
    # starting at gutter toe (v=0.0 -> mossy lower joint) up front face,
    # across sunlit chamfer, and across flat top header to rear joint (v~0.20):
    s0 = z_bot - Z_GUTTER_TOP
    s1 = z_chamf_lo - Z_GUTTER_TOP
    s2 = s1 + math.hypot(y_top_front - y_front, z_top - z_chamf_lo)
    s3 = s2 + (y_back - y_top_front)
    s4 = s3 + (z_top - z_bot)
    ring_vs = [s0 * UV_GRANITE, s1 * UV_GRANITE, s2 * UV_GRANITE, s3 * UV_GRANITE, s4 * UV_GRANITE]

    for ra, rb, ca, cb in bands:
        for ei in range(4):  # skip bottom face 4->0 (embedded in solid slab core)
            ej = ei + 1
            pts_quad = [ra[ei], rb[ei], rb[ej], ra[ej]]
            uvs_quad = [
                ((ra[ei].x - X_MIN) * UV_GRANITE, ring_vs[ei]),
                ((rb[ei].x - X_MIN) * UV_GRANITE, ring_vs[ei]),
                ((rb[ej].x - X_MIN) * UV_GRANITE, ring_vs[ej]),
                ((ra[ej].x - X_MIN) * UV_GRANITE, ring_vs[ej]),
            ]
            add_face(
                bm, uv_layer, col_layer,
                pts_quad,
                mat_idx,
                [ca[ei], cb[ei], cb[ej], ca[ej]],
                expected_n=edge_normals[ei],
                uv_scale=UV_GRANITE,
                uvs=uvs_quad,
            )

    # End caps at x0 and x1
    add_face(bm, uv_layer, col_layer, r_l0, mat_idx, joint_cols, expected_n=Vector((-1, 0, 0)), uv_scale=UV_GRANITE)
    add_face(bm, uv_layer, col_layer, r_r1, mat_idx, joint_cols, expected_n=Vector((1, 0, 0)), uv_scale=UV_GRANITE)


def add_storm_grate(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    y_front: float,
    y_back: float,
    z_base: float,
) -> None:
    """Recessed cast-iron drainage storm-grate nestled in the gutter against
    the curb face, with a chamfered surround frame and 5 thick drainage bars."""
    half_x = 0.34
    frame_w = 0.042
    z_rim = z_base + 0.018
    z_well = z_base - 0.018

    c_frame_lo = ao_col(0.76, cool=0.20)
    c_frame_hi = ao_col(0.95, cool=0.05)
    c_well = ao_col(0.64, cool=0.35)  # shaded interior catch-basin (linear >= 0.36)
    c_bar_lo = ao_col(0.78, cool=0.18)
    c_bar_hi = ao_col(0.98, warm=0.04)

    x0, x1 = cx - half_x, cx + half_x
    ix0, ix1 = x0 + frame_w, x1 - frame_w
    iy0, iy1 = y_front + frame_w * 0.85, y_back - frame_w * 0.85

    # 4 perimeter frame bars forming a crisp recessed catch-basin collar
    add_box(bm, uv_layer, col_layer, x0, x1, y_front, iy0, z_well, z_rim, MAT_IRON, c_frame_lo, c_frame_hi, cap_bottom=False, uv_scale=1.0)
    add_box(bm, uv_layer, col_layer, x0, x1, iy1, y_back, z_well, z_rim, MAT_IRON, c_frame_lo, c_frame_hi, cap_bottom=False, uv_scale=1.0)
    add_box(bm, uv_layer, col_layer, x0, ix0, iy0, iy1, z_well, z_rim, MAT_IRON, c_frame_lo, c_frame_hi, cap_bottom=False, uv_scale=1.0)
    add_box(bm, uv_layer, col_layer, ix1, x1, iy0, iy1, z_well, z_rim, MAT_IRON, c_frame_lo, c_frame_hi, cap_bottom=False, uv_scale=1.0)

    # Shaded dark slate catch-basin floor directly below bars
    add_face(
        bm, uv_layer, col_layer,
        [Vector((ix0, iy0, z_well + 0.008)), Vector((ix1, iy0, z_well + 0.008)),
         Vector((ix1, iy1, z_well + 0.008)), Vector((ix0, iy1, z_well + 0.008))],
        MAT_IRON, c_well, expected_n=Vector((0, 0, 1)), uv_scale=1.0,
    )

    # 5 bold cast-iron drainage bars running front-to-back (thick enough for 800p)
    n_bars = 5
    bar_half_w = 0.018
    for bi in range(n_bars):
        frac = (bi + 1.0) / (n_bars + 1.0)
        bx = ix0 + (ix1 - ix0) * frac
        add_box(
            bm, uv_layer, col_layer,
            bx - bar_half_w, bx + bar_half_w,
            iy0 - 0.004, iy1 + 0.004,
            z_rim - 0.020, z_rim - 0.002,
            MAT_IRON, c_bar_lo, c_bar_hi,
            cap_bottom=False, cap_front=False, cap_back=False,
            uv_scale=1.0,
        )


def add_curb_bollard(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    z_base: float,
) -> None:
    """Compact historic alpine cast-iron curb bollard (8-sided lathe profile,
    0.56 m above curb top -> Z = +0.72 m) seated on a beveled base collar."""
    segs = 8
    # (z_offset, radius, vertex_col)
    profile = [
        (-0.010, 0.095, ao_col(0.72, cool=0.25)),  # embedded plinth skirt
        (0.032, 0.090, ao_col(0.82, cool=0.18)),   # base plinth top
        (0.068, 0.068, ao_col(0.88, cool=0.12)),   # plinth bevel into lower shaft
        (0.260, 0.060, ao_col(0.90, cool=0.08)),   # lower tapered shaft
        (0.285, 0.072, ao_col(0.96, warm=0.04)),   # decorative waist ring lower
        (0.312, 0.072, ao_col(0.98, warm=0.06)),   # decorative waist ring upper
        (0.332, 0.056, ao_col(0.88, cool=0.10)),   # neck recess
        (0.475, 0.052, ao_col(0.94, warm=0.04)),   # upper shaft
        (0.495, 0.065, ao_col(0.99, warm=0.10)),   # top collar bead
        (0.535, 0.046, ao_col(1.00, warm=0.14)),   # domed acorn shoulder
        (0.560, 0.014, ao_col(1.00, warm=0.16)),   # domed acorn crown
    ]

    rings: list[list[Vector]] = []
    cols: list[tuple[float, float, float, float]] = []
    for dz, r, c in profile:
        ring = []
        for s in range(segs):
            a = 2.0 * math.pi * (s + 0.5) / segs
            ring.append(Vector((cx + r * math.cos(a), cy + r * math.sin(a), z_base + dz)))
        rings.append(ring)
        cols.append(c)

    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        c0, c1 = cols[k], cols[k + 1]
        for s in range(segs):
            s2 = (s + 1) % segs
            mid = (r0[s] + r0[s2] + r1[s] + r1[s2]) * 0.25
            out_n = Vector((mid.x - cx, mid.y - cy, 0.15)).normalized()
            add_face(
                bm, uv_layer, col_layer,
                [r0[s], r0[s2], r1[s2], r1[s]],
                MAT_IRON,
                [c0, c0, c1, c1],
                expected_n=out_n,
                uv_scale=1.2,
                smooth=True,
            )

    # Closed acorn cap
    add_face(bm, uv_layer, col_layer, rings[-1], MAT_IRON, cols[-1], expected_n=Vector((0, 0, 1)), uv_scale=1.2, smooth=True)


# ---------------------------------------------------------------------------
# Main modular sidewalk slab builder
# ---------------------------------------------------------------------------


def _build_slab_segment(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    n_curbs: int,
    inset: float,
    cap_left: bool,
    cap_right: bool,
    is_overlap_wing: bool,
) -> None:
    """Build either the main 9.50 m span (`inset = 0.0`) or the 0.50 m +X
    overlap wing (`inset = 0.004 m`) with identical cross-section proportions."""
    yg_f = Y_GUTTER_FRONT + inset
    yc_f = Y_CURB_FACE + inset
    yc_tf = Y_CURB_TOP_F + inset
    yc_b = Y_CURB_BACK
    ya_s = Y_APRON_START
    yb = Y_BACK - inset

    z_bot = Z_SKIRT_BOT + inset
    z_gut = Z_GUTTER_TOP - inset
    z_deck = Z_DECK_TOP - inset
    z_apron = Z_APRON_TOP - inset

    # ------------------------------------------------------------------
    # 1. Buried vertical granite foundation skirt (3 smooth AO bands to -1.80 m)
    #    Runs cleanly around full perimeter under gutter, deck, and apron
    # ------------------------------------------------------------------
    z_tiers = [
        (z_bot, -1.15, ao_col(0.62, cool=0.65), ao_col(0.72, cool=0.45)),
        (-1.15, -0.45, ao_col(0.72, cool=0.45), ao_col(0.84, cool=0.20)),
        (-0.45, -0.015 - inset, ao_col(0.84, cool=0.20), ao_col(0.88, cool=0.12)),
    ]
    for ti, (zt0, zt1, c0, c1) in enumerate(z_tiers):
        add_box(
            bm, uv_layer, col_layer,
            x0, x1,
            yg_f + 0.015, yb,
            zt0, zt1,
            MAT_GRANITE,
            c0, c1,
            cap_bottom=(ti == 0),
            cap_top=False,
            cap_left=cap_left,
            cap_right=cap_right,
            cap_front=True,
            cap_back=True,
            uv_scale=UV_GRANITE,
        )

    # Upper foundation core backing directly under deck & apron (Z = -0.015..z_apron)
    add_box(
        bm, uv_layer, col_layer,
        x0, x1,
        yc_f + 0.01, yb,
        -0.015 - inset, z_apron,
        MAT_GRANITE,
        ao_col(0.86, cool=0.14),
        ao_col(0.90, cool=0.08),
        cap_bottom=False,
        cap_top=False,
        cap_left=cap_left,
        cap_right=cap_right,
        cap_front=False,
        cap_back=True,
        uv_scale=UV_GRANITE,
    )

    # ------------------------------------------------------------------
    # 2. Road-facing stone drainage gutter apron (Y = -2.80..-2.50 m, Z ~ +0.02 m)
    #    Gentle beveled road tuck + subtle drainage trough against the curb toe
    # ------------------------------------------------------------------
    gutter_profile = [
        (yg_f, -0.015 - inset, ao_col(0.76, cool=0.22)),
        (yg_f, z_gut - 0.012, ao_col(0.84, cool=0.12)),
        (yg_f + 0.055, z_gut + 0.002, ao_col(0.94, warm=0.06)),
        (yg_f + 0.210, z_gut - 0.006, ao_col(0.84, cool=0.16)),  # drainage trough AO
        (yc_f + 0.015, z_gut + 0.002, ao_col(0.80, cool=0.20)),
        (yc_f + 0.015, -0.015 - inset, ao_col(0.76, cool=0.22)),
    ]
    add_extruded_profile_x(
        bm, uv_layer, col_layer,
        x0, x1,
        gutter_profile,
        MAT_COBBLE,
        cap_left=cap_left,
        cap_right=cap_right,
        uv_scale=UV_COBBLE,
    )

    # ------------------------------------------------------------------
    # 3. Heavy chamfered granite curbstone blocks (Y = -2.50..-2.12 m, Z = +0.16 m)
    #    10 dressed blocks across 9.50 m (0.95 m each) + 1 inset overlap block
    # ------------------------------------------------------------------
    blk_w = (x1 - x0) / n_curbs
    for bi in range(n_curbs):
        bx0 = x0 + bi * blk_w
        bx1 = x0 + (bi + 1) * blk_w
        # Gentle deterministic tonal cadence across adjacent granite blocks
        tint = ((bi % 3) - 1) * 0.018
        add_chamfered_curb_block(
            bm, uv_layer, col_layer,
            bx0, bx1,
            y_front=yc_f,
            y_top_front=yc_tf,
            y_back=yc_b,
            z_bot=z_gut - 0.005,
            z_chamf_lo=z_gut + 0.082,
            z_top=z_deck,
            joint_bevel=0.014 if not is_overlap_wing else 0.008,
            mat_idx=MAT_GRANITE,
            tint_shift=tint,
        )

    # ------------------------------------------------------------------
    # 4. Pedestrian sidewalk flagstone walkway (Y = -2.12..+1.20 m, nominal Z = +0.16 m)
    #    Subtly crowned (+6 mm mid-deck) with 3 crisp low-relief stone courses
    #    and staggered ashlar flagstone joints
    # ------------------------------------------------------------------
    # Solid continuous sub-bed directly under flagstones so recessed mortar grooves
    # show warm-cool recessed stone rather than empty gaps
    add_box(
        bm, uv_layer, col_layer,
        x0, x1,
        yc_b - 0.01, ya_s + 0.01,
        z_apron - 0.005, z_deck - 0.007,
        MAT_GRANITE,
        ao_col(0.76, cool=0.20),
        ao_col(0.78, cool=0.18),
        cap_bottom=False,
        cap_top=True,
        cap_left=cap_left,
        cap_right=cap_right,
        cap_front=False,
        cap_back=True,
        uv_scale=UV_GRANITE,
    )

    # 3 longitudinal courses spanning Y = -2.12 .. +1.20 m (width 3.32 m)
    course_ys = [
        (yc_b + 0.008, -1.035, 0.001, 0.005),    # curb-side course
        (-1.020, 0.095, 0.005, 0.006),           # center promenade course (subtle crown)
        (0.110, ya_s - 0.018, 0.006, 0.000),     # shop-side course
    ]

    if not is_overlap_wing:
        # Staggered flagstone bays across exact 9.50 m pitch (tile-seamless at ends!)
        # 5 stones per course (1.90 m nominal), middle course shifted by half-stone
        course_splits = [
            [x0 + k * 1.90 for k in range(6)],
            [x0, x0 + 0.95, x0 + 2.85, x0 + 4.75, x0 + 6.65, x0 + 8.55, x1],
            [x0 + k * 1.90 for k in range(6)],
        ]
    else:
        # Single clean inset continuation slab on the 0.50 m overlap wing
        course_splits = [[x0, x1], [x0, x1], [x0, x1]]

    groove_half = 0.008
    for ci, (cy0, cy1, cr0, cr1) in enumerate(course_ys):
        xs = course_splits[ci]
        for si in range(len(xs) - 1):
            # On the middle course of the main 9.50 m span, the first and last
            # half-stones (0.95 m each) meet flush across the 9.50 m tile seam
            # to form one unbroken 1.90 m running-bond flagstone with zero seam!
            seam_left = (not is_overlap_wing) and (ci == 1) and (si == 0)
            seam_right = (not is_overlap_wing) and (ci == 1) and (si == len(xs) - 2)

            fx0 = xs[si] if seam_left else (xs[si] + groove_half)
            fx1 = xs[si + 1] if seam_right else (xs[si + 1] - groove_half)
            if fx1 <= fx0 + 0.02:
                continue
            # Subtle warm/cool per-flagstone variation; match both half-stones at
            # the middle-course tile seam so they fuse into one unified stone
            if seam_left or seam_right:
                h_var = 0.008
            else:
                h_var = (((ci * 5 + si * 3) % 5) - 2) * 0.014
            z_b = z_deck - 0.009
            z_t0 = z_deck + cr0
            z_t1 = z_deck + cr1
            bv = 0.012
            bv_l = 0.0 if seam_left else bv
            bv_r = 0.0 if seam_right else bv

            # Beveled flagstone top plate (8 vertices: base rim + slightly inset top)
            b0 = Vector((fx0, cy0, z_b))
            b1 = Vector((fx1, cy0, z_b))
            b2 = Vector((fx1, cy1, z_b))
            b3 = Vector((fx0, cy1, z_b))

            t0 = Vector((fx0 + bv_l, cy0 + bv, z_t0))
            t1 = Vector((fx1 - bv_r, cy0 + bv, z_t0))
            t2 = Vector((fx1 - bv_r, cy1 - bv, z_t1))
            t3 = Vector((fx0 + bv_l, cy1 - bv, z_t1))

            c_rim = ao_col(0.84 + h_var, cool=0.10)
            c_top = ao_col(0.96 + h_var, warm=0.14)

            add_face(bm, uv_layer, col_layer, [b0, b1, t1, t0], MAT_FLAGSTONE, [c_rim, c_rim, c_top, c_top], Vector((0, -0.7, 0.7)), UV_FLAGSTONE, planar_xy=True)
            add_face(bm, uv_layer, col_layer, [b1, b2, t2, t1], MAT_FLAGSTONE, [c_rim, c_rim, c_top, c_top], Vector((1.0 if seam_right else 0.7, 0, 0.0 if seam_right else 0.7)), UV_FLAGSTONE, planar_xy=True)
            add_face(bm, uv_layer, col_layer, [b2, b3, t3, t2], MAT_FLAGSTONE, [c_rim, c_rim, c_top, c_top], Vector((0, 0.7, 0.7)), UV_FLAGSTONE, planar_xy=True)
            add_face(bm, uv_layer, col_layer, [b3, b0, t0, t3], MAT_FLAGSTONE, [c_rim, c_rim, c_top, c_top], Vector((-1.0 if seam_left else -0.7, 0, 0.0 if seam_left else 0.7)), UV_FLAGSTONE, planar_xy=True)
            add_face(bm, uv_layer, col_layer, [t0, t1, t2, t3], MAT_FLAGSTONE, c_top, Vector((0, 0, 1)), UV_FLAGSTONE, planar_xy=True)

    # Crisp beveled granite transition border strip at back of main deck (Y = +1.18..+1.22 m)
    border_profile = [
        (ya_s - 0.025, z_apron - 0.005, ao_col(0.82, cool=0.14)),
        (ya_s - 0.025, z_deck, ao_col(0.95, warm=0.08)),
        (ya_s + 0.010, z_deck, ao_col(0.96, warm=0.10)),
        (ya_s + 0.040, z_apron, ao_col(0.86, cool=0.10)),
        (ya_s + 0.040, z_apron - 0.005, ao_col(0.82, cool=0.14)),
    ]
    add_extruded_profile_x(
        bm, uv_layer, col_layer,
        x0, x1,
        border_profile,
        MAT_GRANITE,
        cap_left=cap_left,
        cap_right=cap_right,
        uv_scale=UV_GRANITE,
    )

    # ------------------------------------------------------------------
    # 5. Shopfront transition cobble apron (Y = +1.20..+2.80 m, Z = +0.14 m)
    #    Tucks cleanly under building granite plinths so zero grass shows
    # ------------------------------------------------------------------
    # Slight tonal band across the 1.60 m apron (front sunlit -> rear plinth shadow AO)
    apron_strips = [
        (ya_s + 0.035, ya_s + 0.85, ao_col(0.94, warm=0.08), ao_col(0.90, warm=0.04)),
        (ya_s + 0.85, yb, ao_col(0.90, warm=0.04), ao_col(0.82, cool=0.16)),
    ]
    for si, (sy0, sy1, c0, c1) in enumerate(apron_strips):
        p0 = Vector((x0, sy0, z_apron))
        p1 = Vector((x1, sy0, z_apron))
        p2 = Vector((x1, sy1, z_apron))
        p3 = Vector((x0, sy1, z_apron))
        add_face(
            bm, uv_layer, col_layer,
            [p0, p1, p2, p3],
            MAT_COBBLE,
            [c0, c0, c1, c1],
            expected_n=Vector((0, 0, 1)),
            uv_scale=UV_COBBLE,
            planar_xy=True,
        )


def build_sidewalk_slab(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # Main 9.500 m tiling span (X = -5.000 .. +4.500 m)
    _build_slab_segment(
        bm, uv_layer, col_layer,
        x0=X_MIN,
        x1=X_PITCH_END,
        n_curbs=10,
        inset=0.0,
        cap_left=True,
        cap_right=True,
        is_overlap_wing=False,
    )

    # Right 0.500 m overlap tongue (X = +4.500 .. +5.000 m), uniformly inset 4 mm
    # so adjacent tiles placed 9.50 m apart never share coplanar faces
    _build_slab_segment(
        bm, uv_layer, col_layer,
        x0=X_PITCH_END,
        x1=X_MAX,
        n_curbs=1,
        inset=OVERLAP_INSET,
        cap_left=False,
        cap_right=True,
        is_overlap_wing=True,
    )

    # Cast-iron gutter storm-grate centered on main 9.50 m pitch (X = -0.25 m)
    add_storm_grate(
        bm, uv_layer, col_layer,
        cx=-0.25,
        y_front=Y_GUTTER_FRONT + 0.035,
        y_back=Y_CURB_FACE - 0.008,
        z_base=Z_GUTTER_TOP,
    )

    # Pair of compact cast-iron historic town curb bollards on exact 4.75 m cadence
    # (-2.625 m and +2.125 m -> distance across tile seam = 9.50 - 4.75 = 4.75 m!)
    for bx in (-2.625, 2.125):
        add_curb_bollard(
            bm, uv_layer, col_layer,
            cx=bx,
            cy=-2.265,
            z_base=Z_DECK_TOP,
        )

    # Default smooth shading on all faces; EDGE_SPLIT at 45 deg preserves hard corners
    for f in bm.faces:
        f.smooth = True

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    for m in mats:
        mesh.materials.append(m)
    mesh.update()

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)

    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(45.0)
    mod.use_edge_sharp = False
    return obj


# ---------------------------------------------------------------------------
# glTF export & contract verification (Pass 2 final export)
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object, out_dir: str, asset_id: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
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
        raise RuntimeError(f"glTF export failed for {asset_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Point external texture URIs strictly to ../textures/sidewalk_*.png and
    # remove any duplicate copies Blender may have dropped beside the .gltf.
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(out_dir, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "flagstone" in raw:
            fname = TEX_FLAGSTONE
        elif "cobble" in raw:
            fname = TEX_COBBLE
        else:
            fname = TEX_GRANITE
        img["uri"] = f"../textures/{fname}"
        img["name"] = fname
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    solid_hex = {
        name: hx for (name, tkey, hx) in MATERIAL_DEFS if tkey is None and hx is not None
    }

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in solid_hex:
            pbr["baseColorFactor"] = list(hex_lin_rgba(solid_hex[mname]))
        else:
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        exts = mat.setdefault("extensions", {})
        exts["KHR_materials_specular"] = {"specularFactor": 0.0}

    for node in doc.get("nodes", []):
        node.pop("translation", None)
        node.pop("rotation", None)
        node.pop("scale", None)
        node.pop("matrix", None)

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
    if atype == "VEC2" and ctype == 5126:
        stride = bv.get("byteStride") or 8
        return [struct.unpack_from("<2f", blob, start + i * stride) for i in range(acc["count"])]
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

    images = doc.get("images", [])
    expected_uris = {
        f"../textures/{TEX_GRANITE}",
        f"../textures/{TEX_FLAGSTONE}",
        f"../textures/{TEX_COBBLE}",
    }
    found_uris = {img.get("uri", "") for img in images}
    assert found_uris == expected_uris, f"unexpected texture URIs: {found_uris} vs {expected_uris}"
    for img in images:
        disk = os.path.normpath(os.path.join(os.path.dirname(path), img["uri"]))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"

    textured_mats = {name for (name, tkey, _) in MATERIAL_DEFS if tkey is not None}
    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0
        if mat.get("name") in textured_mats:
            assert "baseColorTexture" in pbr, f"{mat['name']} missing baseColorTexture"
            assert pbr.get("baseColorFactor") == [1.0, 1.0, 1.0, 1.0]

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    surfaces = []

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"
            assert "COLOR_0" in attrs, "missing COLOR_0"
            assert "COLOR_1" not in attrs, "unexpected COLOR_1"
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            uvs = _read_accessor(doc, blob, attrs["TEXCOORD_0"])
            idx = _read_accessor(doc, blob, prim["indices"])
            tri_count = len(idx) // 3
            total_tris += tri_count
            mat_name = doc["materials"][prim["material"]]["name"]
            surfaces.append((mat_name, tri_count))
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
            cols = _read_accessor(doc, blob, attrs["COLOR_0"])
            for c in cols:
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])
            # Verify integer U-pitch wrap at X = -5.000 vs X = +4.500 on horizontal/front faces
            if mat_name in textured_mats:
                u_left = [uv[0] for p, uv in zip(pos, uvs) if abs(p[0] - X_MIN) < 1e-4 and abs(uv[0]) < 1e-3]
                u_right = [uv[0] for p, uv in zip(pos, uvs) if abs(p[0] - X_PITCH_END) < 1e-4 and uv[0] > 3.5]
                if u_left and u_right:
                    du = u_right[0] - u_left[0]
                    assert abs(du - round(du)) < 1e-3, (
                        f"{mat_name}: non-integer 9.50 m U-pitch delta {du:.5f}"
                    )

    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    size = [mx[i] - mn[i] for i in range(3)]
    assert abs(size[0] - 10.0) < 1e-3, f"expected 10.000 m width (X), got {size[0]:.4f}"
    assert abs(size[2] - 5.6) < 1e-3, f"expected 5.600 m depth (glTF Z), got {size[2]:.4f}"
    assert abs(mn[1] - Z_SKIRT_BOT) < 1e-3, f"expected buried depth {Z_SKIRT_BOT:.3f} m, got {mn[1]:.4f}"
    assert 800 <= total_tris <= 1400, f"tri count {total_tris} outside target 800..1400"

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": size,
        "tris": total_tris,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(doc.get("materials", [])),
        "surfaces": surfaces,
        "images": sorted(found_uris),
    }


# ---------------------------------------------------------------------------
# 3-panel `_draft.png` preview sheet:
#   Top-left  (Panel 1): Front 3/4 street view (curb, gutter, deck, buried skirt)
#   Top-right (Panel 3): Gentle 10-deg town street slope grounding test
#   Bottom    (Panel 2): 2-tile seamless overlap test (9.50 m X-spacing)
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam.location = loc
    forward = (target - loc).normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def _setup_lighting_and_render(
    out_path: str,
    res_x: int,
    res_y: int,
    cam_loc: Vector,
    cam_target: Vector,
    ortho_scale: float,
) -> None:
    scene = bpy.context.scene
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.48, 0.62, 0.74, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.65
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-30))

    bpy.ops.object.light_add(type="AREA", location=(10.0, -20.0, 9.0))
    fill = bpy.context.active_object
    fill.data.energy = 680.0
    fill.data.size = 18.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(66), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.ortho_scale = ortho_scale
    cam.data.clip_start = 0.1
    cam.data.clip_end = 180.0
    _aim_camera(cam, cam_loc, cam_target)
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 32
            bpy.ops.render.render(write_still=True)
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)


def _reset_preview_objects() -> None:
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True


def _render_panel_1_front34(obj: bpy.types.Object, out_path: str, w: int, h: int) -> None:
    """Panel 1: Front 3/4 street view showing curb, gutter, sidewalk deck,
    bollard/grate accents, and buried granite skirt below translucent Z = 0 datum."""
    _reset_preview_objects()
    created = []

    dup = obj.copy()
    dup.name = "p1_slab"
    dup.location = (0.0, 0.0, 0.0)
    dup.rotation_euler = (0.0, 0.0, math.radians(-24.0))
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)
    created.append(dup)

    # Translucent road & ground datum at Z = 0.0 m (rotated to match slab yaw)
    yaw = math.radians(-24.0)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    road = bpy.context.active_object
    road.scale = (14.5, 3.6, 1.0)
    road.rotation_euler = (0.0, 0.0, yaw)
    offset_road = Matrix.Rotation(yaw, 3, "Z") @ Vector((0.0, -4.60, 0.0))
    road.location = offset_road
    road.data.materials.append(_make_simple_mat("RoadDatum", (0.12, 0.14, 0.17, 1.0), alpha=0.42))
    created.append(road)

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    meadow = bpy.context.active_object
    meadow.scale = (14.5, 3.0, 1.0)
    meadow.rotation_euler = (0.0, 0.0, yaw)
    meadow.location = Matrix.Rotation(yaw, 3, "Z") @ Vector((0.0, 4.30, 0.0))
    meadow.data.materials.append(_make_simple_mat("MeadowDatum", (0.24, 0.38, 0.19, 1.0), alpha=0.38))
    created.append(meadow)

    # Crisp white Z = 0 datum marker bar right along the front gutter toe (Y = -2.86)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    dline = bpy.context.active_object
    dline.scale = (11.2, 0.045, 0.045)
    dline.rotation_euler = (0.0, 0.0, yaw)
    dline.location = Matrix.Rotation(yaw, 3, "Z") @ Vector((0.0, -2.86, 0.0))
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95))
    created.append(dline)

    bpy.context.view_layer.update()
    _setup_lighting_and_render(
        out_path, w, h,
        cam_loc=Vector((0.2, -22.0, 8.6)),
        cam_target=Vector((0.0, -0.2, -0.45)),
        ortho_scale=13.4,
    )
    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)


def _render_panel_2_overlap(obj: bpy.types.Object, out_path: str, w: int, h: int) -> None:
    """Panel 2: 2-tile seamless overlap test (two copies placed 9.50 m apart along X,
    overlap zone X = -0.25..+0.25 m centered in frame)."""
    _reset_preview_objects()
    created = []

    yaw_deg = -16.0
    yaw = math.radians(yaw_deg)
    rot_m = Matrix.Rotation(yaw, 3, "Z")

    for name, lx in (("tile_A", -4.75), ("tile_B", 4.75)):
        dup = obj.copy()
        dup.name = name
        dup.location = rot_m @ Vector((lx, 0.0, 0.0))
        dup.rotation_euler = (0.0, 0.0, yaw)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    # Matte charcoal asphalt road strip flush in front of the continuous 19.50 m curb
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    road = bpy.context.active_object
    road.scale = (23.0, 4.0, 0.14)
    road.rotation_euler = (0.0, 0.0, yaw)
    road.location = rot_m @ Vector((0.0, -4.80, -0.07))
    road.data.materials.append(_make_simple_mat("AsphaltRoad", (0.095, 0.115, 0.140, 1.0), alpha=1.0))
    created.append(road)

    # Subtle translucent building-plinth ghost footprint along the rear apron to
    # show how shopfronts sit cleanly atop the Y = +1.20..+2.80 m cobble apron
    for name, lx in (("shop_ghost_A", -4.75), ("shop_ghost_B", 4.75)):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
        ghost = bpy.context.active_object
        ghost.name = name
        ghost.scale = (8.0, 1.35, 0.60)
        ghost.rotation_euler = (0.0, 0.0, yaw)
        ghost.location = rot_m @ Vector((lx, 2.35, 0.44))
        ghost.data.materials.append(_make_simple_mat(f"{name}_mat", (0.72, 0.68, 0.60, 1.0), alpha=0.35))
        created.append(ghost)

    # Small off-white road centerline dashed markings to anchor street scale
    for dx in (-7.5, -2.5, 2.5, 7.5):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
        dash = bpy.context.active_object
        dash.scale = (2.2, 0.14, 0.012)
        dash.rotation_euler = (0.0, 0.0, yaw)
        dash.location = rot_m @ Vector((dx, -5.60, 0.006))
        dash.data.materials.append(_make_simple_mat("RoadDash", (0.82, 0.84, 0.88, 1.0), alpha=1.0))
        created.append(dash)

    bpy.context.view_layer.update()
    _setup_lighting_and_render(
        out_path, w, h,
        cam_loc=Vector((0.0, -24.0, 10.5)),
        cam_target=Vector((0.0, -0.5, -0.10)),
        ortho_scale=21.2,
    )
    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)


def _render_panel_3_slope10(obj: bpy.types.Object, out_path: str, w: int, h: int) -> None:
    """Panel 3: Gentle 10-degree town street slope test proving clean grounding
    across the full 10.00 m width with zero hover (10.0 * tan(10 deg) = 1.763 m < 1.800 m)."""
    _reset_preview_objects()
    created = []

    yaw = math.radians(-18.0)
    rot_z = Matrix.Rotation(yaw, 3, "Z")

    dup = obj.copy()
    dup.name = "p3_slab_slope"
    dup.location = (0.0, 0.0, 0.0)
    dup.rotation_euler = (0.0, 0.0, yaw)
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)
    created.append(dup)

    # 10-degree town street slope mesh: upper surface sits at Z = +0.01 m at the
    # uphill edge (local X = -5.00 m) and descends to Z = -1.753 m at downhill
    # edge (local X = +5.00 m), keeping the -1.800 m buried skirt solidly seated!
    slope_rad = math.radians(10.0)
    slope_thick = 2.8
    # Upper face center at local X = 0 is Z = +0.01 - 5.0 * tan(10 deg) = -0.8716 m
    z_top_mid = 0.01 - 5.0 * math.tan(slope_rad)
    # Center of tilted box lies offset along local normal (-sin, 0, -cos) * (thick/2)
    #Wait: positive pitch around +Y drops +X downward (z = z0 - x * tan(theta)):
    # rotated local Z axis = (sin(theta), 0, cos(theta)).
    # Box top surface is at center + (thick/2) * (sin(theta), 0, cos(theta))!
    # We want point on top plane at x=0 to have z = z_top_mid:
    # Plane eq: x*sin(theta) + z*cos(theta) = c_x*sin + c_z*cos + thick/2 = z_top_mid * cos(theta)
    # Setting c_x = 0 -> c_z = z_top_mid - (thick/2) / cos(theta).
    cz = z_top_mid - (slope_thick * 0.5) / math.cos(slope_rad)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    slope_road = bpy.context.active_object
    slope_road.scale = (14.5, 5.2, slope_thick)
    slope_road.rotation_euler = (0.0, slope_rad, yaw)
    slope_road.location = rot_z @ Vector((0.0, -3.20, cz))
    slope_road.data.materials.append(_make_simple_mat("SlopeAsphalt10", (0.11, 0.13, 0.16, 1.0), alpha=1.0))
    created.append(slope_road)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    slope_verge = bpy.context.active_object
    slope_verge.scale = (14.5, 5.6, slope_thick)
    slope_verge.rotation_euler = (0.0, slope_rad, yaw)
    slope_verge.location = rot_z @ Vector((0.0, 2.20, cz))
    slope_verge.data.materials.append(_make_simple_mat("SlopeMeadow10", (0.30, 0.43, 0.25, 1.0), alpha=1.0))
    created.append(slope_verge)

    bpy.context.view_layer.update()
    _setup_lighting_and_render(
        out_path, w, h,
        cam_loc=Vector((0.6, -23.0, 7.2)),
        cam_target=Vector((0.0, -0.2, -0.65)),
        ortho_scale=13.8,
    )
    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)


def render_final_preview(obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    p1_path = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p1.png")
    p2_path = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p2.png")
    p3_path = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p3.png")

    bar = 6
    w_half = 897
    w_total = w_half * 2 + bar  # 1800 px
    h_top = 540
    h_bot = 520

    _render_panel_1_front34(obj, p1_path, w_half, h_top)
    _render_panel_3_slope10(obj, p3_path, w_half, h_top)
    _render_panel_2_overlap(obj, p2_path, w_total, h_bot)

    img1 = bpy.data.images.load(p1_path, check_existing=False)
    img3 = bpy.data.images.load(p3_path, check_existing=False)
    img2 = bpy.data.images.load(p2_path, check_existing=False)

    px1 = list(img1.pixels[:])
    px3 = list(img3.pixels[:])
    px2 = list(img2.pixels[:])

    bar_px = [0.16, 0.22, 0.30, 1.0]
    top_rows: list[float] = []
    stride_half = w_half * 4
    vbar = bar_px * bar
    for row in range(h_top):
        s0 = row * stride_half
        s1 = s0 + stride_half
        top_rows.extend(px1[s0:s1])
        top_rows.extend(vbar)
        top_rows.extend(px3[s0:s1])

    hbar = bar_px * (w_total * bar)
    total_h = h_bot + bar + h_top
    sheet = bpy.data.images.new(f"{ASSET_ID}_final_sheet", w_total, total_h, alpha=False)
    # Blender pixel rows run bottom-to-top: Panel 2 (bottom) + bar + Panel 1|3 (top)
    sheet.pixels.foreach_set(px2 + hbar + top_rows)
    sheet.update()
    sheet.filepath_raw = out_path
    sheet.file_format = "PNG"
    sheet.save()

    bpy.data.images.remove(img1)
    bpy.data.images.remove(img2)
    bpy.data.images.remove(img3)
    bpy.data.images.remove(sheet)
    for tmp in (p1_path, p2_path, p3_path):
        if os.path.isfile(tmp):
            os.remove(tmp)

    print(f"rendered 3-panel final preview {out_path} ({w_total}x{total_h})")
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_paths = generate_textures()
    mats = make_materials(tex_paths)
    obj = build_sidewalk_slab(mats)

    gltf_path = export_gltf(obj, MODELS_DIR, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_sidewalk_slab Pass 2 Final Summary ===")
    print(f"glTF:        {gltf_path}")
    print(f"Textures:    {', '.join(stats['images'])}")
    print(f"Preview:     {preview_path}")
    print(f"AABB min:    X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m (glTF Y-up)")
    print(f"AABB max:    X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m (glTF Y-up)")
    print(f"Size:        W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried:      glTF Y = {mn[1]:.3f} m (target -1.800 m)")
    print(f"Triangles:   {stats['tris']} ({', '.join(f'{m}:{t}' for m, t in stats['surfaces'])})")
    print(f"Materials:   {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"COLOR_0 lin: [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}] (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
