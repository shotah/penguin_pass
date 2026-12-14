# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized solid-mesh giant redwoods (pp_redwood_1 .. pp_redwood_4).

Stage 3 final detail polish & preview gate verification matching
docs/art-direction.md & docs/blender-assets.md:
- Four towering coastal redwood silhouettes (30 m .. 43 m above Z = 0):
    1. pp_redwood_1 — Cathedral Spire Giant (37 m, seamlessly tapered lush spire crown)
    2. pp_redwood_2 — Heroic Monarch Giant (43 m, widest ancient sweeping canopy)
    3. pp_redwood_3 — Lightning-Crowned Ancient (33 m, craggy splintered snag spire)
    4. pp_redwood_4 — Twin-Trunk Cathedral Giant (30 m, continuous fused twin boles)
- Wide sweeping concave fluted cathedral buttresses (6-8 flutes) anchored solidly
  down to root_depth (-3.4 m .. -4.0 m) with closed downward bottom caps and
  strictly continuous outward flare across Z = 0 (35-deg slope verified).
- Bare monumental lower trunks (35-42% of height) with subtle living S-curve,
  rising into chunky cascading multi-lobe redwood bough plumes (2.0-3.8 m thick)
  with crisp sunlit warm-jade vs cool blue-emerald underside contrast (zero alpha cards).
- Two seamless 512x512 matte CC0 textures (`redwood_bark.png`,
  `redwood_foliage.png`) generated via numpy.
- Single-sided OPAQUE materials (`Bark_Redwood`, `Leaves_Redwood`), linear
  COLOR_0 calibrated (sRGB >= 0.56), no COLOR_1, zero node transforms.

Run (export glTFs + textures + lineup/detail/roots previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_redwoods.py" -- --export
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
SCRATCH_TEX_DIR = os.path.join(PREVIEW_DIR, "_redwood_tex")

TEX_SIZE = 512
BARK_TEX_NAME = "redwood_bark.png"
DEAD_BARK_TEX_NAME = "redwood_dead_bark.png"
FOLIAGE_TEX_NAME = "redwood_foliage.png"
GOLDEN_ANGLE = 2.399963229728653  # ~137.508 deg


# ---------------------------------------------------------------------------
# Top-level variant configuration (edit here in Stage 2 to tune scale/proportions)
# ---------------------------------------------------------------------------

VARIANTS: list[dict] = [
    {
        "id": "pp_redwood_1",
        "name": "Cathedral Spire Giant",
        "archetype": "cathedral_spire",
        "height": 37.0,
        "root_depth": -3.6,
        "shaft_radius": 1.38,
        "flare_extra": 0.88,
        "flare_height": 4.2,
        "buttress_count": 7,
        "buttress_flare": 0.44,
        "canopy_start": 13.8,
        "canopy_radius": 6.1,
        "trunk_taper_top": 0.22,
        "shelf_tiers": 8,
        "deadwood_stubs": 4,
        "lean": (0.95, -0.35),
        "curve": (-0.68, 0.35),
        "seed": 101.0,
    },
    {
        "id": "pp_redwood_2",
        "name": "Heroic Monarch Giant",
        "archetype": "heroic_monarch",
        "height": 43.0,
        "root_depth": -4.0,
        "shaft_radius": 1.66,
        "flare_extra": 1.06,
        "flare_height": 4.8,
        "buttress_count": 8,
        "buttress_flare": 0.48,
        "canopy_start": 15.8,
        "canopy_radius": 7.5,
        "trunk_taper_top": 0.30,
        "shelf_tiers": 8,
        "deadwood_stubs": 5,
        "lean": (-0.85, 0.40),
        "curve": (0.65, -0.32),
        "seed": 207.0,
    },
    {
        "id": "pp_redwood_3",
        "name": "Lightning-Crowned Ancient",
        "archetype": "lightning_crowned",
        "height": 33.0,
        "root_depth": -3.6,
        "shaft_radius": 1.52,
        "flare_extra": 0.96,
        "flare_height": 4.4,
        "buttress_count": 8,
        "buttress_flare": 0.46,
        "canopy_start": 12.2,
        "canopy_radius": 6.5,
        "trunk_taper_top": 0.14,
        "shelf_tiers": 6,
        "deadwood_stubs": 5,
        "lean": (1.30, 0.35),
        "curve": (-0.88, -0.26),
        "seed": 313.0,
    },
    {
        "id": "pp_redwood_4",
        "name": "Twin-Trunk Cathedral Giant",
        "archetype": "twin_trunk",
        "height": 30.0,
        "root_depth": -3.4,
        "shaft_radius": 1.04,
        "flare_extra": 0.64,
        "flare_height": 4.2,
        "buttress_count": 6,
        "buttress_flare": 0.44,
        "canopy_start": 11.2,
        "canopy_radius": 5.5,
        "trunk_taper_top": 0.20,
        "shelf_tiers": 6,
        "deadwood_stubs": 4,
        "lean": (0.40, -0.18),
        "curve": (-0.42, 0.24),
        "seed": 419.0,
        # Continuous fused twin-bole parameters (no pedestal shelf)
        "secondary_height": 26.2,
        "base_offset_primary": (0.36, 0.08),
        "base_offset_secondary": (-0.36, -0.08),
        "spread_primary": (1.90, 0.48),
        "spread_secondary": (-2.05, -0.54),
    },
    {
        "id": "pp_redwood_5",
        "name": "Coastal Windswept Banner Giant",
        "archetype": "windswept_banner",
        "height": 34.0,
        "root_depth": -3.6,
        "shaft_radius": 1.32,
        "flare_extra": 0.86,
        "flare_height": 4.2,
        "buttress_count": 7,
        "buttress_flare": 0.44,
        "canopy_start": 12.6,
        "canopy_radius": 6.4,
        "trunk_taper_top": 0.22,
        "shelf_tiers": 7,
        "deadwood_stubs": 4,
        "lean": (2.90, -0.35),
        "curve": (-0.80, 0.30),
        "seed": 523.0,
    },
    {
        "id": "pp_redwood_6",
        "name": "Old-Growth Burl & Broad-Crown Titan",
        "archetype": "burl_broad_crown",
        "height": 39.0,
        "root_depth": -4.0,
        "shaft_radius": 1.60,
        "flare_extra": 1.04,
        "flare_height": 5.0,
        "buttress_count": 8,
        "buttress_flare": 0.46,
        "canopy_start": 13.5,
        "canopy_radius": 7.3,
        "trunk_taper_top": 0.36,
        "shelf_tiers": 7,
        "deadwood_stubs": 4,
        "lean": (-0.65, 0.30),
        "curve": (0.55, -0.25),
        "seed": 631.0,
    },
    {
        "id": "pp_redwood_7",
        "name": "Candelabra Forked Giant",
        "archetype": "candelabra_forked",
        "height": 35.0,
        "root_depth": -3.8,
        "shaft_radius": 1.46,
        "flare_extra": 0.94,
        "flare_height": 4.6,
        "buttress_count": 8,
        "buttress_flare": 0.46,
        "canopy_start": 15.0,
        "canopy_radius": 5.2,
        "trunk_taper_top": 0.20,
        "shelf_tiers": 4,
        "deadwood_stubs": 3,
        "lean": (0.35, -0.18),
        "curve": (-0.36, 0.20),
        "seed": 739.0,
    },
    {
        "id": "pp_redwood_8",
        "name": "Standing Dead Ancient Redwood Snag",
        "archetype": "dead_snag",
        "height": 29.0,
        "root_depth": -3.6,
        "shaft_radius": 1.42,
        "flare_extra": 0.92,
        "flare_height": 4.6,
        "buttress_count": 8,
        "buttress_flare": 0.46,
        "canopy_start": 10.0,
        "canopy_radius": 5.4,
        "trunk_taper_top": 0.48,
        "shelf_tiers": 0,
        "deadwood_stubs": 0,
        "lean": (-1.10, 0.32),
        "curve": (0.75, -0.28),
        "seed": 853.0,
    },
]


# ---------------------------------------------------------------------------
# Deterministic scalar helpers & colour conversion
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(x: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + seed * 311.7) * 43758.5453123)


def clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else (hi if x > hi else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    return (lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t))


def linear_to_srgb(c: float) -> float:
    c = clamp(c, 0.0, 1.0)
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * (c ** (1.0 / 2.4)) - 0.055


def srgb_luma(r: float, g: float, b: float) -> float:
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def safe_vcol(r: float, g: float, b: float) -> tuple[float, float, float, float]:
    """Clamp sRGB vertex color channels >= 0.56 so linear COLOR_0 stays >= 0.275."""
    return (clamp(r, 0.56, 0.99), clamp(g, 0.56, 0.99), clamp(b, 0.56, 0.99), 1.0)


# ---------------------------------------------------------------------------
# Numpy seamless 512x512 procedural matte textures
# ---------------------------------------------------------------------------


def _np_value_noise_periodic(
    u: np.ndarray,
    v: np.ndarray,
    px: int,
    py: int,
    seed: int,
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    grid = rng.random((py, px), dtype=np.float32)

    x = u * px
    y = v * py
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    fx = (x - ix).astype(np.float32)
    fy = (y - iy).astype(np.float32)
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


def _np_fbm_periodic(
    u: np.ndarray,
    v: np.ndarray,
    freq_x: int,
    freq_y: int,
    octaves: int,
    seed: int,
) -> np.ndarray:
    acc = np.zeros_like(u, dtype=np.float32)
    amp = 0.5
    norm = 0.0
    fx, fy = freq_x, freq_y
    for o in range(octaves):
        acc += amp * _np_value_noise_periodic(u, v, fx, fy, seed + o * 97)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return acc / norm


def _save_rgb_png(rgb: np.ndarray, path: str, img_name: str) -> str:
    """Save (H, W, 3) float32 sRGB [0..1] array to an opaque PNG via Blender."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w, _ = rgb.shape
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = np.clip(rgb, 0.0, 1.0)
    flat = rgba.reshape(-1)

    if img_name in bpy.data.images:
        bpy.data.images.remove(bpy.data.images[img_name])
    img = bpy.data.images.new(img_name, width=w, height=h, alpha=False, float_buffer=False)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(flat)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()

    luma = 0.2126 * rgba[:, :, 0] + 0.7152 * rgba[:, :, 1] + 0.0722 * rgba[:, :, 2]
    print(
        f"wrote {os.path.basename(path)} ({w}x{h}) "
        f"sRGB luma=[{float(luma.min()):.3f}..{float(luma.max()):.3f}]"
    )
    return path


def generate_bark_texture(tex_dir: str) -> str:
    """Seamless 512x512 deeply furrowed cinnamon-red / mahogany / warm-sienna redwood bark."""
    n = TEX_SIZE
    lin = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    u, v = np.meshgrid(lin, lin)

    # Gentle horizontal domain warp so vertical bark ridges weave organically
    warp = (_np_fbm_periodic(u, v, 4, 3, 3, seed=11) - 0.5) * 0.045
    uw = (u + warp) % 1.0

    # Bold vertical fibrous ridges & deep dark furrows (classic redwood bark plates)
    macro_ridge = np.sin(uw * 2.0 * math.pi * 12.0 + _np_fbm_periodic(u, v, 6, 4, 3, 23) * 3.2)
    macro_ridge = 0.5 + 0.5 * macro_ridge
    # Sharpen furrows so deep fissures read crisply at 1280x800
    ridge_shape = np.power(np.clip(macro_ridge, 0.0, 1.0), 0.72)

    # Secondary fibrous vertical strips
    fibers = _np_fbm_periodic(uw, v, 28, 5, 4, seed=41)
    fine_grain = _np_fbm_periodic(uw, v, 48, 12, 3, seed=73)
    plate_breaks = _np_fbm_periodic(u, v, 8, 14, 2, seed=91)

    height_map = np.clip(
        0.58 * ridge_shape + 0.26 * fibers + 0.10 * fine_grain + 0.06 * plate_breaks,
        0.0,
        1.0,
    )

    # Palette (sRGB): dark cool-umber furrows -> rich redwood-mahogany -> bold cinnamon-red -> warm sunlit sienna
    c_furrow = np.array([0.22, 0.16, 0.15], dtype=np.float32)    # luma ~0.18
    c_mahogany = np.array([0.46, 0.22, 0.16], dtype=np.float32)  # luma ~0.27
    c_cinnamon = np.array([0.68, 0.34, 0.21], dtype=np.float32)  # luma ~0.40
    c_sienna = np.array([0.84, 0.50, 0.30], dtype=np.float32)    # luma ~0.56

    rgb = np.zeros((n, n, 3), dtype=np.float32)
    t1 = np.clip(height_map / 0.38, 0.0, 1.0)[..., None]
    t2 = np.clip((height_map - 0.34) / 0.36, 0.0, 1.0)[..., None]
    t3 = np.clip((height_map - 0.68) / 0.32, 0.0, 1.0)[..., None]

    rgb = c_furrow * (1.0 - t1) + c_mahogany * t1
    rgb = rgb * (1.0 - t2) + c_cinnamon * t2
    rgb = rgb * (1.0 - t3) + c_sienna * t3

    # Subtle cool-grey weathered vertical streak highlights on the highest fibrous ridges
    weathered = np.clip((fibers - 0.65) * 2.2, 0.0, 1.0) * np.clip((ridge_shape - 0.6) * 2.0, 0.0, 1.0)
    rgb = rgb * (1.0 - 0.22 * weathered[..., None]) + np.array([0.82, 0.66, 0.54], dtype=np.float32) * (
        0.22 * weathered[..., None]
    )

    # Clamp sRGB luminance strictly inside [0.19, 0.80]
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    scale_lo = np.where(luma < 0.19, 0.19 / np.maximum(luma, 1e-4), 1.0)
    scale_hi = np.where(luma > 0.80, 0.80 / np.maximum(luma, 1e-4), 1.0)
    rgb = np.clip(rgb * (scale_lo * scale_hi)[..., None], 0.0, 1.0)

    return _save_rgb_png(rgb, os.path.join(tex_dir, BARK_TEX_NAME), "RedwoodBarkTex")


def generate_dead_bark_texture(tex_dir: str) -> str:
    """Seamless 512x512 sun-bleached silver-grey/driftwood heartwood with cinnamon-umber furrows."""
    n = TEX_SIZE
    lin = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    u, v = np.meshgrid(lin, lin)

    # Organic vertical grain weave + deep weathered desiccation checks
    warp = (_np_fbm_periodic(u, v, 4, 3, 3, seed=511) - 0.5) * 0.048
    uw = (u + warp) % 1.0

    macro_ridge = np.sin(uw * 2.0 * math.pi * 13.0 + _np_fbm_periodic(u, v, 6, 4, 3, 523) * 3.4)
    macro_ridge = 0.5 + 0.5 * macro_ridge
    ridge_shape = np.power(np.clip(macro_ridge, 0.0, 1.0), 0.68)

    fibers = _np_fbm_periodic(uw, v, 30, 5, 4, seed=541)
    fine_grain = _np_fbm_periodic(uw, v, 52, 12, 3, seed=573)
    # Clinging weathered cinnamon bark remnant patches along lower ridges & fissure edges
    remnant_mask = _np_fbm_periodic(u, v, 6, 9, 3, seed=591)
    # Sharp vertical sun-cracked splits
    checks = np.clip((0.28 - ridge_shape) / 0.28, 0.0, 1.0)

    height_map = np.clip(
        0.58 * ridge_shape + 0.26 * fibers + 0.16 * fine_grain,
        0.0,
        1.0,
    )

    # Palette (sRGB): deep cool-slate umber furrows -> warm weathered cinnamon remnants
    # -> pale driftwood-taupe -> sun-bleached silver-grey heartwood ridges
    c_slate_umber = np.array([0.22, 0.21, 0.24], dtype=np.float32)    # luma ~0.215
    c_cinnamon_rem = np.array([0.49, 0.30, 0.22], dtype=np.float32)   # luma ~0.335
    c_driftwood = np.array([0.66, 0.61, 0.55], dtype=np.float32)      # luma ~0.616
    c_silver_grey = np.array([0.81, 0.81, 0.80], dtype=np.float32)    # luma ~0.809

    t1 = np.clip(height_map / 0.36, 0.0, 1.0)[..., None]
    t2 = np.clip((height_map - 0.32) / 0.36, 0.0, 1.0)[..., None]
    t3 = np.clip((height_map - 0.66) / 0.34, 0.0, 1.0)[..., None]

    # Blend furrow umber -> driftwood taupe -> sun-bleached silver-grey
    rgb = c_slate_umber * (1.0 - t1) + c_driftwood * t1
    rgb = rgb * (1.0 - t2) + c_driftwood * t2
    rgb = rgb * (1.0 - t3) + c_silver_grey * t3

    # Bold warm weathered-cinnamon bark remnants clinging in mid-furrows & peeling strips
    cinn_w = (
        np.clip((remnant_mask - 0.42) * 2.4, 0.0, 1.0)
        * np.clip(1.0 - np.abs(height_map - 0.42) * 2.8, 0.0, 1.0)
    )[..., None]
    rgb = rgb * (1.0 - 0.72 * cinn_w) + c_cinnamon_rem * (0.72 * cinn_w)

    # Darken deep desiccation checks into cool-slate umber for crisp graphic contrast
    rgb = rgb * (1.0 - 0.55 * checks[..., None]) + c_slate_umber * (0.55 * checks[..., None])

    # Clamp sRGB luminance strictly inside [0.205, 0.815] (within 0.20..0.82)
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    scale_lo = np.where(luma < 0.205, 0.205 / np.maximum(luma, 1e-4), 1.0)
    scale_hi = np.where(luma > 0.815, 0.815 / np.maximum(luma, 1e-4), 1.0)
    rgb = np.clip(rgb * (scale_lo * scale_hi)[..., None], 0.0, 1.0)

    return _save_rgb_png(rgb, os.path.join(tex_dir, DEAD_BARK_TEX_NAME), "RedwoodDeadBarkTex")


def generate_foliage_texture(tex_dir: str) -> str:
    """Seamless 512x512 opaque stylized coastal emerald / warm-jade / cool blue-pine foliage."""
    n = TEX_SIZE
    lin = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    u, v = np.meshgrid(lin, lin)

    # Layered feathery redwood spray tufts (broad graphic strokes, matte travel-poster feel)
    macro = _np_fbm_periodic(u, v, 5, 5, 3, seed=131)
    sprays_a = _np_fbm_periodic((u + 0.15 * v) % 1.0, v, 18, 9, 3, seed=157)
    sprays_b = _np_fbm_periodic((u - 0.18 * v) % 1.0, (v + 0.33) % 1.0, 14, 22, 3, seed=193)
    tufts = np.maximum(sprays_a, sprays_b * 0.96)
    fine = _np_fbm_periodic(u, v, 36, 36, 2, seed=227)

    # Stylized frond fan ripples
    fan = 0.5 + 0.5 * np.sin((u * 14.0 + v * 6.0 + macro * 2.5) * 2.0 * math.pi)
    density = np.clip(0.42 * macro + 0.38 * tufts + 0.12 * fan + 0.08 * fine, 0.0, 1.0)

    # Palette (sRGB): deep cool blue-emerald -> rich coastal emerald -> sunlit warm-jade
    c_deep_pine = np.array([0.11, 0.26, 0.28], dtype=np.float32)   # luma ~0.23
    c_emerald = np.array([0.19, 0.44, 0.30], dtype=np.float32)     # luma ~0.38
    c_warm_jade = np.array([0.40, 0.64, 0.33], dtype=np.float32)   # luma ~0.57
    c_sun_tip = np.array([0.59, 0.78, 0.39], dtype=np.float32)     # luma ~0.71

    t1 = np.clip(density / 0.40, 0.0, 1.0)[..., None]
    t2 = np.clip((density - 0.36) / 0.36, 0.0, 1.0)[..., None]
    t3 = np.clip((density - 0.70) / 0.30, 0.0, 1.0)[..., None]

    rgb = c_deep_pine * (1.0 - t1) + c_emerald * t1
    rgb = rgb * (1.0 - t2) + c_warm_jade * t2
    rgb = rgb * (1.0 - t3) + c_sun_tip * t3

    # Subtle cool blue-emerald shadow accent in deepest pockets
    pocket = np.clip((0.36 - density) * 2.5, 0.0, 1.0)[..., None]
    rgb = rgb * (1.0 - 0.22 * pocket) + np.array([0.10, 0.23, 0.29], dtype=np.float32) * (0.22 * pocket)

    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    scale_lo = np.where(luma < 0.19, 0.19 / np.maximum(luma, 1e-4), 1.0)
    scale_hi = np.where(luma > 0.80, 0.80 / np.maximum(luma, 1e-4), 1.0)
    rgb = np.clip(rgb * (scale_lo * scale_hi)[..., None], 0.0, 1.0)

    return _save_rgb_png(rgb, os.path.join(tex_dir, FOLIAGE_TEX_NAME), "RedwoodFoliageTex")


# ---------------------------------------------------------------------------
# BMesh geometry helpers (flat-shaded, outward winding, UV + COLOR_0)
# ---------------------------------------------------------------------------


def _add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: list[bmesh.types.BMVert],
    uvs: list[tuple[float, float]],
    cols: list[tuple[float, float, float, float]],
    mat_idx: int,
) -> bmesh.types.BMFace | None:
    try:
        face = bm.faces.new(verts)
    except ValueError:
        return None
    face.material_index = mat_idx
    face.smooth = False
    for loop, uv, col in zip(face.loops, uvs, cols):
        loop[uv_layer].uv = uv
        loop[col_layer] = col
    return face


def _trunk_center(
    z: float,
    height: float,
    lean: tuple[float, float],
    curve: tuple[float, float],
    lightning_kink: bool = False,
) -> Vector:
    """Organic living S-curve trunk centerline; stays strictly anchored at Z <= 0."""
    if z <= 0.0:
        return Vector((0.0, 0.0, z))
    t = clamp(z / max(height, 1.0), 0.0, 1.0)
    s1 = math.sin(t * math.pi)
    s2 = math.sin(t * 2.0 * math.pi) * 0.34
    x = lean[0] * (t ** 1.32) + curve[0] * (s1 + s2)
    y = lean[1] * (t ** 1.32) + curve[1] * (s1 + s2)
    if lightning_kink and t > 0.80:
        kt = clamp((t - 0.80) / 0.20, 0.0, 1.0)
        # Sculptural jagged dogleg in the dead lightning-shattered upper snag
        x += 0.36 * math.sin(kt * math.pi) - 0.16 * (kt ** 1.6)
        y += -0.22 * math.sin(kt * math.pi * 1.2)
    return Vector((x, y, z))


def _continuous_trunk_radius(
    z: float,
    height: float,
    root_depth: float,
    shaft_radius: float,
    flare_extra: float,
    flare_height: float,
    top_radius: float,
    lightning_snag: bool = False,
) -> float:
    """C1-continuous monumental redwood profile with sweeping concave cathedral root flare."""
    r0 = shaft_radius + flare_extra
    if z <= 0.0:
        u_root = clamp(-z / max(-root_depth, 0.5), 0.0, 1.0)
        # Smooth outward continuation below Z = 0 for rock-solid 35-deg slope grounding
        return r0 * (1.0 + 0.16 * (u_root ** 0.85))
    u = clamp(z / max(height, 1.0), 0.0, 1.0)
    shaft_r = lerp(shaft_radius, top_radius, u ** 0.86)
    flare = flare_extra * math.exp(-z / max(flare_height, 0.5))
    r = shaft_r + flare
    if lightning_snag and u > 0.80:
        # Taper dramatically into a splintered weathered lightning spearhead
        st = clamp((u - 0.80) / 0.20, 0.0, 1.0)
        r = lerp(r, top_radius, st ** 1.35)
    return max(r, 0.06)


def _add_fluted_trunk(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    z_samples: list[float],
    centers: list[Vector],
    radii: list[float],
    buttress_count: int,
    buttress_flare: float,
    seed: float,
    root_depth: float,
    close_bottom: bool = True,
    close_top: bool = True,
    weathered_tip: bool = False,
) -> None:
    """Build a deeply fluted buttressed redwood trunk with continuous bark UVs & COLOR_0."""
    n_sides = buttress_count * 2
    angles = []
    for i in range(n_sides):
        base_ang = (2.0 * math.pi * i) / n_sides
        jitter = (hash1(i * 3.7, seed) - 0.5) * (0.24 * math.pi / n_sides)
        angles.append(base_ang + jitter)

    rings: list[list[bmesh.types.BMVert]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []
    ring_v: list[float] = []

    z_top = z_samples[-1]
    z_span = max(z_top - root_depth, 1.0)

    for ri, (z, center, base_r) in enumerate(zip(z_samples, centers, radii)):
        u_h = clamp((z - root_depth) / z_span, 0.0, 1.0)
        # Buttress flutes flare strongest near & below Z = 0, melting smoothly up the shaft
        if z <= 0.0:
            flare_w = 1.0 + 0.16 * clamp(-z / max(-root_depth, 0.5), 0.0, 1.0)
        else:
            flare_w = math.exp(-z / 5.8)

        twist = 0.018 * max(z, 0.0)
        ring_verts = []
        rcols = []
        for si in range(n_sides):
            is_ridge = (si % 2 == 0)
            ang = angles[si] + twist
            per_lobe_var = 0.86 + 0.28 * hash1(si * 11.3 + ri * 0.17, seed + 5.0)
            if is_ridge:
                r_mult = 1.0 + buttress_flare * flare_w * per_lobe_var + 0.08 * (1.0 - flare_w)
            else:
                r_mult = 1.0 - 0.26 * buttress_flare * flare_w - 0.06 * (1.0 - flare_w)
            r = max(base_r * r_mult, 0.035)

            vx = center.x + math.cos(ang) * r
            vy = center.y + math.sin(ang) * r
            vz = z
            if weathered_tip and ri == len(z_samples) - 1:
                # Diagonal lightning-shattered splinter rim rising to exact peak on si == 0
                ang_dist = abs(math.sin((ang - angles[0]) * 0.5))
                drop = (0.35 + 1.15 * ang_dist) * (0.65 + 0.55 * hash1(si * 7.1, seed + 88.0))
                vz = z - drop
                if si == 0:
                    vz = z
            ring_verts.append(bm.verts.new((vx, vy, vz)))

            # Vertex color: rich root-collar AO at base, warmer sunlit cinnamon higher up, darker in furrows
            base_ao = lerp(0.59, 0.93, clamp((z - root_depth) / (8.5 - root_depth), 0.0, 1.0))
            furrow_k = 1.0 if is_ridge else 0.85
            sun_bias = 0.95 + 0.07 * math.cos(ang + 0.7)
            cr = base_ao * furrow_k * sun_bias * 1.02
            cg = base_ao * furrow_k * sun_bias * 0.95
            cb = base_ao * furrow_k * sun_bias * 0.92
            if weathered_tip and u_h > 0.81:
                wt = clamp((u_h - 0.81) / 0.17, 0.0, 1.0)
                cr, cg, cb = lerp3((cr, cg, cb), (0.95, 0.91, 0.87), wt)
            rcols.append(safe_vcol(cr, cg, cb))

        rings.append(ring_verts)
        ring_cols.append(rcols)
        ring_v.append((z - root_depth) / 4.2)

    # Connect side quads (CCW outward winding)
    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        c0, c1 = ring_cols[ri], ring_cols[ri + 1]
        v0, v1 = ring_v[ri], ring_v[ri + 1]
        for si in range(n_sides):
            sn = (si + 1) % n_sides
            u0 = (si / n_sides) * 2.0
            u1 = ((si + 1) / n_sides) * 2.0
            _add_face(
                bm,
                uv_layer,
                col_layer,
                [r0[si], r0[sn], r1[sn], r1[si]],
                [(u0, v0), (u1, v0), (u1, v1), (u0, v1)],
                [c0[si], c0[sn], c1[sn], c1[si]],
                mat_idx=0,
            )

    # Closed downward-facing bottom cap at Z = root_depth
    if close_bottom:
        c_bot = centers[0]
        bot_center = bm.verts.new((c_bot.x, c_bot.y, root_depth))
        bot_col = safe_vcol(0.58, 0.56, 0.56)
        r0 = rings[0]
        c0 = ring_cols[0]
        for si in range(n_sides):
            sn = (si + 1) % n_sides
            _add_face(
                bm,
                uv_layer,
                col_layer,
                [bot_center, r0[sn], r0[si]],
                [
                    (0.5, 0.5),
                    (0.5 + 0.4 * math.cos(angles[sn]), 0.5 + 0.4 * math.sin(angles[sn])),
                    (0.5 + 0.4 * math.cos(angles[si]), 0.5 + 0.4 * math.sin(angles[si])),
                ],
                [bot_col, c0[sn], c0[si]],
                mat_idx=0,
            )

    # Closed top cap (splintered spear peak when weathered_tip=True)
    if close_top:
        c_top = centers[-1]
        top_z = z_top if weathered_tip else z_samples[-1]
        top_center = bm.verts.new((c_top.x, c_top.y, top_z))
        top_col = safe_vcol(0.96, 0.92, 0.88) if weathered_tip else safe_vcol(0.86, 0.82, 0.78)
        rt = rings[-1]
        ct = ring_cols[-1]
        for si in range(n_sides):
            sn = (si + 1) % n_sides
            _add_face(
                bm,
                uv_layer,
                col_layer,
                [top_center, rt[si], rt[sn]],
                [(0.5, 0.5), (0.7, 0.5), (0.5, 0.7)],
                [top_col, ct[si], ct[sn]],
                mat_idx=0,
            )


def _add_branch_arm(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p_start: Vector,
    p_mid: Vector,
    p_end: Vector,
    r_start: float,
    r_mid: float,
    r_end: float,
    n_sides: int = 4,
    weathered: bool = False,
) -> None:
    """Add a 2-segment tapered woody bough arm or deadwood snag with closed tip."""
    pts = [p_start, p_mid, p_end]
    rads = [r_start, r_mid, r_end]
    rings = []

    for idx, (pt, rad) in enumerate(zip(pts, rads)):
        if idx == 0:
            tangent = (pts[1] - pts[0]).normalized()
        elif idx == len(pts) - 1:
            tangent = (pts[-1] - pts[-2]).normalized()
        else:
            tangent = (pts[idx + 1] - pts[idx - 1]).normalized()
        up = Vector((0.0, 0.0, 1.0))
        if abs(tangent.dot(up)) > 0.95:
            up = Vector((1.0, 0.0, 0.0))
        side_x = tangent.cross(up).normalized()
        side_y = side_x.cross(tangent).normalized()

        ring = []
        for si in range(n_sides):
            ang = (2.0 * math.pi * si) / n_sides
            pos = pt + (side_x * math.cos(ang) + side_y * math.sin(ang)) * rad
            ring.append(bm.verts.new(pos))
        rings.append(ring)

    col_base = safe_vcol(0.76, 0.73, 0.70) if weathered else safe_vcol(0.66, 0.62, 0.60)
    col_tip = safe_vcol(0.94, 0.90, 0.86) if weathered else safe_vcol(0.78, 0.73, 0.68)

    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        c0 = col_base if ri == 0 else lerp3(col_base[:3], col_tip[:3], 0.5) + (1.0,)
        c1 = col_tip if ri == len(rings) - 2 else lerp3(col_base[:3], col_tip[:3], 0.5) + (1.0,)
        v0, v1 = ri * 0.7, (ri + 1) * 0.7
        for si in range(n_sides):
            sn = (si + 1) % n_sides
            u0, u1 = si / n_sides, (si + 1) / n_sides
            _add_face(
                bm,
                uv_layer,
                col_layer,
                [r0[si], r0[sn], r1[sn], r1[si]],
                [(u0, v0), (u1, v0), (u1, v1), (u0, v1)],
                [c0, c0, c1, c1],
                mat_idx=0,
            )

    tip_dir = (p_end - p_mid).normalized()
    tip_v = bm.verts.new(p_end + tip_dir * (r_end * 0.85))
    rt = rings[-1]
    for si in range(n_sides):
        sn = (si + 1) % n_sides
        _add_face(
            bm,
            uv_layer,
            col_layer,
            [tip_v, rt[si], rt[sn]],
            [(0.5, 0.5), (0.7, 0.5), (0.5, 0.7)],
            [col_tip, col_tip, col_tip],
            mat_idx=0,
        )


def _add_bough_plume(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    rx: float,
    ry: float,
    thickness: float,
    yaw: float,
    pitch: float,
    arch_droop: float,
    n_lobes: int,
    tier_u: float,
    seed: float,
    shoulder_shift: float = -0.12,
) -> None:
    """Build a chunky, sweeping, cascading multi-lobe redwood foliage plume (solid opaque)."""
    n_sides = n_lobes * 2
    cos_y, sin_y = math.cos(yaw), math.sin(yaw)
    cos_p, sin_p = math.cos(pitch), math.sin(pitch)

    def _to_world(lx: float, ly: float, lz: float) -> Vector:
        # Orientation-preserving pitch + graceful parabolic outer frond cascade
        u_x = clamp((lx / max(rx, 0.35) + 1.0) * 0.5, 0.0, 1.0)
        px = lx * cos_p - lz * sin_p
        pz = lx * sin_p + lz * cos_p
        pz -= arch_droop * (u_x ** 1.65)
        wx = center.x + px * cos_y - ly * sin_y
        wy = center.y + px * sin_y + ly * cos_y
        wz = center.z + pz
        return Vector((wx, wy, wz))

    bot_verts = []
    rim_verts = []
    top_verts = []
    bot_cols = []
    rim_cols = []
    top_cols = []

    tier_bright = lerp(0.83, 1.00, tier_u)
    x_shift = shoulder_shift * rx

    for si in range(n_sides):
        ang = (2.0 * math.pi * si) / n_sides
        is_lobe = (si % 2 == 0)
        lobe_var = 0.84 + 0.32 * hash1(si * 5.3, seed)
        scallop = (1.14 * lobe_var) if is_lobe else (0.76 * lobe_var)
        ca, sa = math.cos(ang), math.sin(ang)

        # Tucked shaded underside ring
        bx = ca * rx * 0.55 * scallop
        by = sa * ry * 0.55 * scallop
        bz = -thickness * (0.35 + 0.05 * hash1(si * 3.1, seed + 4.0))
        bot_verts.append(bm.verts.new(_to_world(bx, by, bz)))

        # Bold overhanging scalloped outer drape skirt (lobes hang lower like cascading conifer sprays)
        rx_p = ca * rx * scallop
        ry_p = sa * ry * scallop
        lobe_hang = -0.22 if is_lobe else 0.04
        # Outer (+X) lobes droop slightly deeper than inner trunk-hugging side
        outer_k = 0.5 + 0.5 * ca
        rz_p = thickness * (lobe_hang - 0.08 * outer_k + 0.07 * (hash1(si * 8.7, seed + 9.0) - 0.5))
        rim_verts.append(bm.verts.new(_to_world(rx_p, ry_p, rz_p)))

        # Chunky sunlit upper shoulder (shifted slightly toward trunk so plumes cascade outward)
        top_sc = 1.06 if is_lobe else 0.86
        tx = x_shift + ca * rx * 0.56 * top_sc
        ty = sa * ry * 0.56 * top_sc
        tz = thickness * (0.38 + 0.11 * hash1(si * 9.1, seed + 17.0))
        top_verts.append(bm.verts.new(_to_world(tx, ty, tz)))

        # Crisp sunlit warm-jade top vs deep cool blue-emerald underside contrast (strictly >= 0.56 sRGB)
        sun_k = 0.92 + 0.11 * math.cos(ang + yaw + 0.65)
        bot_cols.append(safe_vcol(0.56 * tier_bright, 0.62 * tier_bright, 0.72 * tier_bright))
        rim_cols.append(safe_vcol(0.76 * tier_bright * sun_k, 0.85 * tier_bright * sun_k, 0.76 * tier_bright))
        top_cols.append(safe_vcol(0.95 * tier_bright * sun_k, 0.99 * tier_bright * sun_k, 0.80 * tier_bright))

    bot_apex = bm.verts.new(_to_world(0.0, 0.0, -thickness * 0.48))
    top_apex = bm.verts.new(_to_world(x_shift * 1.15, 0.0, thickness * 0.62))
    c_bot_apex = safe_vcol(0.56 * tier_bright, 0.60 * tier_bright, 0.70 * tier_bright)
    c_top_apex = safe_vcol(0.98 * tier_bright, 0.99 * tier_bright, 0.82 * tier_bright)

    for si in range(n_sides):
        sn = (si + 1) % n_sides
        u0, u1 = si / n_sides, (si + 1) / n_sides
        _add_face(
            bm,
            uv_layer,
            col_layer,
            [bot_apex, bot_verts[sn], bot_verts[si]],
            [
                (0.5, 0.5),
                (0.5 + 0.35 * math.cos(u1 * 6.28), 0.5 + 0.35 * math.sin(u1 * 6.28)),
                (0.5 + 0.35 * math.cos(u0 * 6.28), 0.5 + 0.35 * math.sin(u0 * 6.28)),
            ],
            [c_bot_apex, bot_cols[sn], bot_cols[si]],
            mat_idx=1,
        )

    for si in range(n_sides):
        sn = (si + 1) % n_sides
        u0, u1 = (si / n_sides) * 1.5, ((si + 1) / n_sides) * 1.5
        _add_face(
            bm,
            uv_layer,
            col_layer,
            [bot_verts[si], bot_verts[sn], rim_verts[sn], rim_verts[si]],
            [(u0, 0.14), (u1, 0.14), (u1, 0.50), (u0, 0.50)],
            [bot_cols[si], bot_cols[sn], rim_cols[sn], rim_cols[si]],
            mat_idx=1,
        )

    for si in range(n_sides):
        sn = (si + 1) % n_sides
        u0, u1 = (si / n_sides) * 1.5, ((si + 1) / n_sides) * 1.5
        _add_face(
            bm,
            uv_layer,
            col_layer,
            [rim_verts[si], rim_verts[sn], top_verts[sn], top_verts[si]],
            [(u0, 0.50), (u1, 0.50), (u1, 0.86), (u0, 0.86)],
            [rim_cols[si], rim_cols[sn], top_cols[sn], top_cols[si]],
            mat_idx=1,
        )

    for si in range(n_sides):
        sn = (si + 1) % n_sides
        u0, u1 = si / n_sides, (si + 1) / n_sides
        _add_face(
            bm,
            uv_layer,
            col_layer,
            [top_apex, top_verts[si], top_verts[sn]],
            [
                (0.5, 0.5),
                (0.5 + 0.32 * math.cos(u0 * 6.28), 0.5 + 0.32 * math.sin(u0 * 6.28)),
                (0.5 + 0.32 * math.cos(u1 * 6.28), 0.5 + 0.32 * math.sin(u1 * 6.28)),
            ],
            [c_top_apex, top_cols[si], top_cols[sn]],
            mat_idx=1,
        )


# ---------------------------------------------------------------------------
# Canopy & trunk builders per archetype
# ---------------------------------------------------------------------------


def _add_deadwood_stubs(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center_fn,
    radius_fn,
    canopy_start: float,
    count: int,
    seed: float,
) -> None:
    """Add stubby weathered low deadwood branch stubs on the bare cathedral lower trunk."""
    for i in range(count):
        t = (i + 0.5) / max(count, 1)
        z = lerp(canopy_start * 0.42, canopy_start * 0.92, t) + (hash1(i * 4.1, seed) - 0.5) * 1.1
        ang = i * GOLDEN_ANGLE + seed * 0.37
        c = center_fn(z)
        tr = radius_fn(z)
        dir_xy = Vector((math.cos(ang), math.sin(ang), 0.0))
        length = lerp(1.1, 2.3, hash1(i * 9.7, seed + 12.0))
        droop = lerp(-0.55, 0.20, hash1(i * 13.1, seed + 24.0))
        p0 = c + dir_xy * (tr * 0.72)
        p1 = c + dir_xy * (tr + length * 0.55) + Vector((0.0, 0.0, droop * 0.4))
        p2 = c + dir_xy * (tr + length) + Vector((0.0, 0.0, droop))
        _add_branch_arm(
            bm,
            uv_layer,
            col_layer,
            p0,
            p1,
            p2,
            r_start=clamp(tr * 0.22, 0.12, 0.28),
            r_mid=clamp(tr * 0.14, 0.08, 0.18),
            r_end=0.045,
            n_sides=5,
            weathered=True,
        )


def _add_lightning_snags(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center_fn,
    radius_fn,
    z_base: float,
    z_top: float,
    seed: float,
) -> None:
    """Add craggy broken bleached deadwood snags jutting boldly off the lightning-struck spire."""
    specs = [
        (0.14, 0.25, 2.55, 1.15),   # stout snapped fork angled boldly right-upward
        (0.42, 2.85, 2.05, 0.65),   # jagged opposite broken deadwood arm
        (0.68, -0.45, 1.45, 1.10),  # high skyward lightning splinter near peak
    ]
    for idx, (u, ang, length, rise) in enumerate(specs):
        z = lerp(z_base, z_top - 0.7, u)
        c = center_fn(z)
        tr = radius_fn(z)
        dir_xy = Vector((math.cos(ang), math.sin(ang), 0.0))
        kink_xy = Vector((-math.sin(ang), math.cos(ang), 0.0)) * (0.30 if idx % 2 == 0 else -0.26)
        p0 = c + dir_xy * (tr * 0.50)
        p1 = c + dir_xy * (tr + length * 0.52) + kink_xy + Vector((0.0, 0.0, rise * 0.45))
        p2 = c + dir_xy * (tr + length) + Vector((0.0, 0.0, rise))
        _add_branch_arm(
            bm,
            uv_layer,
            col_layer,
            p0,
            p1,
            p2,
            r_start=clamp(tr * 0.56, 0.13, 0.28),
            r_mid=clamp(tr * 0.36, 0.08, 0.18),
            r_end=0.04,
            n_sides=5,
            weathered=True,
        )


def _add_crown_spire(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center_fn,
    radius_fn,
    z_base: float,
    apex_z: float,
    base_radius: float,
    crown_shape: str,
    seed: float,
) -> None:
    """Build a seamless, tightly layered, upturned tapering redwood spire crown (no lollipop)."""
    span = max(apex_z - z_base, 3.0)
    is_monarch = (crown_shape == "monarch")
    is_twin = (crown_shape == "twin")
    base_ang = seed * 0.43

    # Intermediate embracing spire-neck tuft on cathedral spire & twin trunks so
    # there is zero bare vertical neck just underneath the upper crown spire
    if not is_monarch:
        neck_z = z_base - (0.35 if is_twin else 0.75)
        c_neck = center_fn(neck_z)
        tr_neck = radius_fn(neck_z)
        neck_ang = base_ang + math.pi * 0.48
        ndir = Vector((math.cos(neck_ang), math.sin(neck_ang), 0.0))
        neck_rx = base_radius * (0.84 if is_twin else 0.92)
        neck_th = clamp(neck_rx * 1.18, 2.05, 2.75)
        _add_bough_plume(
            bm,
            uv_layer,
            col_layer,
            center=c_neck + ndir * (tr_neck * 0.14 + neck_rx * 0.18),
            rx=neck_rx,
            ry=neck_rx * 0.94,
            thickness=neck_th,
            yaw=neck_ang,
            pitch=0.12,
            arch_droop=0.24,
            n_lobes=3,
            tier_u=0.84,
            seed=seed + 250.0,
            shoulder_shift=-0.06,
        )

    # Ring 1: lower spire embracing collar (2 overlapping upturned shoulder clusters)
    r1_z = z_base + span * (0.16 if is_monarch else 0.22)
    c1 = center_fn(r1_z)
    tr1 = radius_fn(r1_z)
    for i in range(2):
        ang = base_ang + i * math.pi + (hash1(i * 7.3, seed + 201.0) - 0.5) * 0.45
        dir_xy = Vector((math.cos(ang), math.sin(ang), 0.0))
        rx = base_radius * (1.02 if is_monarch else 0.86) * lerp(0.92, 1.12, hash1(i * 5.1, seed))
        th = clamp(rx * 1.08, 1.95, 2.85)
        pos = c1 + dir_xy * (tr1 * 0.30 + rx * 0.38) + Vector((0.0, 0.0, i * 0.38))
        _add_bough_plume(
            bm,
            uv_layer,
            col_layer,
            center=pos,
            rx=rx,
            ry=rx * 0.86,
            thickness=th,
            yaw=ang,
            pitch=0.18,
            arch_droop=0.24,
            n_lobes=3,
            tier_u=0.89,
            seed=seed + 300.0 + i * 19.0,
            shoulder_shift=-0.10,
        )

    # Ring 2: tight upper-spire upturned plumes (2 clusters, rotated ~90 deg)
    r2_z = z_base + span * (0.48 if is_monarch else 0.52)
    c2 = center_fn(r2_z)
    tr2 = radius_fn(r2_z)
    for i in range(2):
        ang = base_ang + math.pi * 0.52 + i * math.pi + (hash1(i * 9.1, seed + 211.0) - 0.5) * 0.45
        dir_xy = Vector((math.cos(ang), math.sin(ang), 0.0))
        rx = base_radius * (0.76 if is_monarch else 0.65) * lerp(0.92, 1.12, hash1(i * 6.7, seed + 9.0))
        th = clamp(rx * 1.16, 1.85, 2.65)
        pos = c2 + dir_xy * (tr2 * 0.26 + rx * 0.32) + Vector((0.0, 0.0, i * 0.34))
        _add_bough_plume(
            bm,
            uv_layer,
            col_layer,
            center=pos,
            rx=rx,
            ry=rx * 0.88,
            thickness=th,
            yaw=ang,
            pitch=0.26,
            arch_droop=0.16,
            n_lobes=3,
            tier_u=0.95,
            seed=seed + 400.0 + i * 23.0,
            shoulder_shift=-0.08,
        )

    # Monarch reiterative secondary shoulder peak for ancient cathedral grandeur
    if is_monarch:
        m_ang = base_ang + 0.95
        mdir = Vector((math.cos(m_ang), math.sin(m_ang), 0.0))
        mz = apex_z - 2.35
        cm = center_fn(mz)
        _add_bough_plume(
            bm,
            uv_layer,
            col_layer,
            center=cm + mdir * 1.35,
            rx=1.70,
            ry=1.48,
            thickness=2.45,
            yaw=m_ang,
            pitch=0.15,
            arch_droop=0.12,
            n_lobes=4,
            tier_u=0.98,
            seed=seed + 515.0,
            shoulder_shift=-0.06,
        )

    # Proud sculpted asymmetric redwood spire crest (reaches exact apex_z)
    apex_rx = 1.60 if is_monarch else (1.22 if is_twin else 1.35)
    apex_ry = apex_rx * 0.88
    apex_th = 2.95 if is_monarch else (2.40 if is_twin else 2.75)
    # top_apex of _add_bough_plume with pitch=0, arch_droop=0 sits at center.z + apex_th * 0.62
    pad_z = apex_z - apex_th * 0.62
    c_top = center_fn(pad_z)
    _add_bough_plume(
        bm,
        uv_layer,
        col_layer,
        center=Vector((c_top.x, c_top.y, pad_z)),
        rx=apex_rx,
        ry=apex_ry,
        thickness=apex_th,
        yaw=seed * 0.7,
        pitch=0.0,
        arch_droop=0.0,
        n_lobes=4,
        tier_u=1.0,
        seed=seed + 999.0,
        shoulder_shift=-0.06,
    )


def _add_redwood_canopy(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center_fn,
    radius_fn,
    z_start: float,
    z_end: float,
    max_radius: float,
    n_tiers: int,
    seed: float,
    crown_shape: str = "spire",
    add_spire_crown: bool = True,
    apex_z: float | None = None,
    outward_bias_xy: tuple[float, float] | None = None,
) -> None:
    """Build lush, chunky, sweeping, cascading redwood bough plumes embracing the trunk."""
    bias_vec = None
    if outward_bias_xy is not None:
        v = Vector((outward_bias_xy[0], outward_bias_xy[1], 0.0))
        if v.length > 1e-4:
            bias_vec = v.normalized()

    for ti in range(n_tiers):
        u = ti / max(n_tiers - 1, 1)
        # Organic uneven tier rhythm in lower/mid canopy; gently tamed near the spire top
        # so the upper silhouette tapers seamlessly without an accidental bare vertical neck
        jitter_scale = lerp(1.0, 0.40, u ** 1.6)
        rhythm = 0.45 * math.sin(ti * 2.1 + seed * 0.3)
        z_jitter = ((hash1(ti * 17.3, seed) - 0.5) * 0.85 + rhythm) * jitter_scale
        z_tier = clamp(lerp(z_start, z_end, u) + z_jitter, z_start - 0.5, z_end + 0.3)
        c = center_fn(z_tier)
        tr = radius_fn(z_tier)

        # Heroic silhouette envelope per archetype
        if crown_shape == "monarch":
            # Broadest monumental boughs in lower-mid third, stately taper to cathedral crown
            env = 0.92 + 0.16 * math.sin(clamp(u * 1.15, 0.0, 1.0) * math.pi)
            env *= lerp(1.0, 0.44, u ** 1.35)
        elif crown_shape == "lightning":
            # Rugged broad ancient boughs tapering gently right up to the snapped snag base
            env = lerp(1.04, 0.54, u ** 1.08)
        elif crown_shape == "twin":
            env = lerp(1.00, 0.36, u ** 1.05)
        else:  # cathedral_spire
            env = lerp(1.02, 0.34, u ** 1.10)

        tier_r = max_radius * env

        # 3 primary sweeping boughs per tier (2 on very upper narrow twin tiers)
        if crown_shape == "twin" and u > 0.72:
            n_boughs = 2
        else:
            n_boughs = 3

        base_yaw = ti * GOLDEN_ANGLE * 1.42 + seed * 0.23
        longest_bough: tuple[float, float, float] | None = None  # (b_len, yaw, z_b)

        for bi in range(n_boughs):
            yaw = (
                base_yaw
                + (2.0 * math.pi * bi) / n_boughs
                + (hash1(ti * 10 + bi, seed + 3.0) - 0.5) * 0.58
            )
            dir_xy = Vector((math.cos(yaw), math.sin(yaw), 0.0))

            # Phototropism on twin trunks: outer boughs sweep wider, inner boughs interlock lightly
            photo_scale = 1.0
            if bias_vec is not None:
                photo_scale = lerp(0.74, 1.18, 0.5 + 0.5 * dir_xy.dot(bias_vec))

            b_len = tier_r * photo_scale * lerp(0.76, 1.16, hash1(ti * 13 + bi * 5, seed + 7.0))
            b_dz = (hash1(ti * 19 + bi * 7, seed + 13.0) - 0.5) * 1.35
            z_b = z_tier + b_dz
            cb = center_fn(z_b)
            trb = radius_fn(z_b)

            # Lower boughs droop heavily with age; upper boughs sweep outward and slightly skyward
            b_droop = lerp(1.05, -0.35, u) * lerp(0.75, 1.25, hash1(ti * 7 + bi, seed + 19.0))
            b_pitch = lerp(-0.18, 0.22, u) + (hash1(ti * 11 + bi, seed + 29.0) - 0.5) * 0.12

            # Visible angled woody bough arm emerging from the fluted trunk
            p0 = cb + dir_xy * (trb * 0.62)
            p1 = cb + dir_xy * (trb + b_len * 0.44) + Vector((0.0, 0.0, -b_droop * 0.35))
            p2 = cb + dir_xy * (trb + b_len * 0.80) + Vector((0.0, 0.0, -b_droop * 0.72))
            _add_branch_arm(
                bm,
                uv_layer,
                col_layer,
                p0,
                p1,
                p2,
                r_start=clamp(trb * 0.25, 0.11, 0.34),
                r_mid=clamp(trb * 0.15, 0.07, 0.21),
                r_end=0.055,
                n_sides=4,
                weathered=False,
            )

            # Primary sweeping cascading plume (broad sweeping redwood boughs, 2.0 .. 3.25 m thick!)
            plume_rx = clamp(b_len * 0.68, 1.55, 3.95)
            plume_ry = plume_rx * lerp(0.76, 0.94, hash1(ti * 19 + bi, seed + 31.0))
            plume_th = clamp(
                plume_rx * lerp(0.84, 1.02, u) * lerp(0.88, 1.12, hash1(ti * 23 + bi, seed + 41.0)),
                1.90,
                3.25,
            )
            plume_offset = trb * 0.36 + b_len * 0.48
            plume_center = (
                cb
                + dir_xy * plume_offset
                + Vector((0.0, 0.0, -b_droop * 0.30 + plume_th * 0.14))
            )
            n_lobes = 3 if (crown_shape == "twin" and photo_scale < 0.92) else 4
            _add_bough_plume(
                bm,
                uv_layer,
                col_layer,
                center=plume_center,
                rx=plume_rx,
                ry=plume_ry,
                thickness=plume_th,
                yaw=yaw,
                pitch=b_pitch * 0.80,
                arch_droop=lerp(0.82, 0.20, u),
                n_lobes=n_lobes,
                tier_u=u,
                seed=seed + ti * 31.0 + bi * 11.0,
            )

            if longest_bough is None or b_len > longest_bough[0]:
                longest_bough = (b_len, yaw, z_b)

        # Embracing inner trunk-collar / shoulder plumes (1-2 per tier, staggered vertically)
        # Skip one front-ish collar on alternating mid tiers so glowing cinnamon bark peeks through!
        n_collars = 2 if (crown_shape == "monarch" and u < 0.78) or (ti % 2 == 0 and crown_shape != "twin") else 1
        for ci in range(n_collars):
            c_ang = base_yaw + 1.05 + ci * 2.85 + (hash1(ti * 29 + ci, seed + 61.0) - 0.5) * 0.65
            cdir = Vector((math.cos(c_ang), math.sin(c_ang), 0.0))
            cz = z_tier + lerp(0.55, 1.35, hash1(ti * 37 + ci, seed + 73.0))
            cc = center_fn(cz)
            ctr = radius_fn(cz)
            col_rx = clamp(tier_r * lerp(0.42, 0.56, hash1(ti * 41 + ci, seed + 79.0)), 1.35, 2.95)
            col_th = clamp(col_rx * lerp(1.08, 1.28, u), 2.00, 3.40)
            col_pos = cc + cdir * (ctr * 0.42 + tier_r * 0.22) + Vector((0.0, 0.0, 0.15))
            _add_bough_plume(
                bm,
                uv_layer,
                col_layer,
                center=col_pos,
                rx=col_rx,
                ry=col_rx * 0.88,
                thickness=col_th,
                yaw=c_ang,
                pitch=lerp(0.06, 0.26, u),
                arch_droop=lerp(0.50, 0.16, u),
                n_lobes=3,
                tier_u=clamp(u + 0.06, 0.0, 1.0),
                seed=seed + ti * 67.0 + ci * 19.0,
            )

        # Cascading outer under-spray / secondary shoulder lobe on wider lower/mid tiers
        if longest_bough is not None and longest_bough[0] > 3.6 and u < 0.72 and crown_shape != "twin":
            lb_len, lb_yaw, lb_z = longest_bough
            side_sign = 1.0 if (ti % 2 == 0) else -1.0
            s_ang = lb_yaw + side_sign * 0.36
            sdir = Vector((math.cos(s_ang), math.sin(s_ang), 0.0))
            cs = center_fn(lb_z)
            trs = radius_fn(lb_z)
            sub_rx = clamp(lb_len * 0.44, 1.45, 2.65)
            sub_th = clamp(sub_rx * 0.96, 1.85, 2.75)
            sub_pos = (
                cs
                + sdir * (trs * 0.48 + lb_len * 0.68)
                + Vector((0.0, 0.0, -lerp(0.75, 0.30, u)))
            )
            _add_bough_plume(
                bm,
                uv_layer,
                col_layer,
                center=sub_pos,
                rx=sub_rx,
                ry=sub_rx * 0.82,
                thickness=sub_th,
                yaw=s_ang,
                pitch=-0.14,
                arch_droop=lerp(0.85, 0.35, u),
                n_lobes=3,
                tier_u=clamp(u - 0.04, 0.0, 1.0),
                seed=seed + ti * 83.0 + 13.0,
            )

    # Asymmetric high hero shoulder bough on lightning-crowned tree to frame the tall dead snag
    if crown_shape == "lightning":
        hz = z_end + 0.75
        ch = center_fn(hz)
        trh = radius_fn(hz)
        h_ang = -2.65  # bold left-sweeping live bough balancing the right-leaning dead snag
        hdir = Vector((math.cos(h_ang), math.sin(h_ang), 0.0))
        h_len = max_radius * 0.56
        _add_branch_arm(
            bm,
            uv_layer,
            col_layer,
            ch + hdir * (trh * 0.55),
            ch + hdir * (trh + h_len * 0.48) + Vector((0.0, 0.0, 0.25)),
            ch + hdir * (trh + h_len * 0.85) + Vector((0.0, 0.0, 0.30)),
            r_start=clamp(trh * 0.30, 0.12, 0.24),
            r_mid=0.11,
            r_end=0.05,
            n_sides=4,
            weathered=False,
        )
        _add_bough_plume(
            bm,
            uv_layer,
            col_layer,
            center=ch + hdir * (trh * 0.40 + h_len * 0.50) + Vector((0.0, 0.0, 0.35)),
            rx=h_len * 0.64,
            ry=h_len * 0.52,
            thickness=2.20,
            yaw=h_ang,
            pitch=0.14,
            arch_droop=0.35,
            n_lobes=4,
            tier_u=0.96,
            seed=seed + 777.0,
        )

    # Seamless layered tapering spire crown (overlapped ~1.0 m deeper on spire/twin to close any neck gap)
    if add_spire_crown and apex_z is not None:
        spire_overlap = 0.80 if crown_shape == "monarch" else 1.55
        _add_crown_spire(
            bm,
            uv_layer,
            col_layer,
            center_fn=center_fn,
            radius_fn=radius_fn,
            z_base=z_end - spire_overlap,
            apex_z=apex_z,
            base_radius=max_radius * (0.42 if crown_shape == "monarch" else 0.40),
            crown_shape=crown_shape,
            seed=seed + 850.0,
        )


def _add_multi_segment_limb(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    points: list[Vector],
    radii: list[float],
    n_sides: int = 6,
    col_base: tuple[float, float, float, float] | None = None,
    col_tip: tuple[float, float, float, float] | None = None,
    gnarl: float = 0.0,
    seed: float = 0.0,
    close_tip: bool = True,
    tip_sharpness: float = 0.85,
) -> None:
    """Build a closed, strictly outward-wound multi-segment woody limb (right-handed frame)."""
    if len(points) < 2:
        return
    if col_base is None:
        col_base = safe_vcol(0.74, 0.70, 0.67)
    if col_tip is None:
        col_tip = safe_vcol(0.92, 0.89, 0.86)

    rings: list[list[bmesh.types.BMVert]] = []
    ring_cols: list[tuple[float, float, float, float]] = []
    ring_v: list[float] = []

    # Parallel-transport right-handed frame (side_x, side_y, tangent) so rings never twist-pinch
    t0 = (points[1] - points[0]).normalized()
    ref_up = Vector((0.0, 0.0, 1.0))
    if abs(t0.dot(ref_up)) > 0.92:
        ref_up = Vector((1.0, 0.0, 0.0))
    side_x = t0.cross(ref_up).normalized()
    side_y = t0.cross(side_x).normalized()
    prev_t = t0

    dist_acc = 0.0
    n_pts = len(points)
    for idx, (pt, rad) in enumerate(zip(points, radii)):
        if idx > 0:
            dist_acc += (pt - points[idx - 1]).length
        if idx == 0:
            tangent = t0
        elif idx == n_pts - 1:
            tangent = (points[-1] - points[-2]).normalized()
        else:
            tangent = (points[idx + 1] - points[idx - 1]).normalized()

        # Parallel transport side_x onto plane perpendicular to tangent
        side_x = side_x - tangent * side_x.dot(tangent)
        if side_x.length < 1e-5:
            alt = Vector((0.0, 0.0, 1.0)) if abs(tangent.z) < 0.9 else Vector((1.0, 0.0, 0.0))
            side_x = tangent.cross(alt).normalized()
        else:
            side_x.normalize()
        side_y = tangent.cross(side_x).normalized()
        prev_t = tangent

        u_seg = idx / max(n_pts - 1, 1)
        rc = lerp3(col_base[:3], col_tip[:3], u_seg)
        ring_cols.append(safe_vcol(rc[0], rc[1], rc[2]))
        ring_v.append(dist_acc / 2.6)

        ring = []
        for si in range(n_sides):
            ang = (2.0 * math.pi * si) / n_sides
            r_mod = 1.0
            if gnarl > 0.0:
                is_ridge = (si % 2 == 0)
                r_mod = (1.0 + gnarl * (0.65 + 0.5 * hash1(idx * 7.1 + si * 3.3, seed))) if is_ridge else (1.0 - gnarl * 0.45)
            pos = pt + (side_x * math.cos(ang) + side_y * math.sin(ang)) * max(rad * r_mod, 0.025)
            ring.append(bm.verts.new(pos))
        rings.append(ring)

    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        c0, c1 = ring_cols[ri], ring_cols[ri + 1]
        v0, v1 = ring_v[ri], ring_v[ri + 1]
        for si in range(n_sides):
            sn = (si + 1) % n_sides
            u0, u1 = si / n_sides, (si + 1) / n_sides
            _add_face(
                bm,
                uv_layer,
                col_layer,
                [r0[si], r0[sn], r1[sn], r1[si]],
                [(u0, v0), (u1, v0), (u1, v1), (u0, v1)],
                [c0, c0, c1, c1],
                mat_idx=0,
            )

    if close_tip:
        tip_v = bm.verts.new(points[-1] + prev_t * (radii[-1] * tip_sharpness))
        rt = rings[-1]
        ct = ring_cols[-1]
        for si in range(n_sides):
            sn = (si + 1) % n_sides
            _add_face(
                bm,
                uv_layer,
                col_layer,
                [tip_v, rt[si], rt[sn]],
                [(0.5, 0.5), (0.7, 0.5), (0.5, 0.7)],
                [ct, ct, ct],
                mat_idx=0,
            )


def _add_trunk_burl(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    out_dir_xy: Vector,
    rx: float,
    ry: float,
    rz: float,
    seed: float,
) -> None:
    """Add a sculptural faceted old-growth redwood trunk burl embedded solidly on the lower bole."""
    n_sides = 8
    # Build local orthonormal frame with +X pointing outward from trunk
    ex = Vector((out_dir_xy.x, out_dir_xy.y, 0.0))
    if ex.length < 1e-4:
        ex = Vector((1.0, 0.0, 0.0))
    ex.normalize()
    ey = Vector((-ex.y, ex.x, 0.0))
    ez = Vector((0.0, 0.0, 1.0))

    lat_levels = [(-0.88, 0.52), (-0.30, 0.96), (0.34, 0.92), (0.85, 0.48)]
    rings: list[list[bmesh.types.BMVert]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []

    for li, (lz_f, rad_f) in enumerate(lat_levels):
        ring = []
        rcols = []
        for si in range(n_sides):
            ang = (2.0 * math.pi * si) / n_sides
            lump = 0.80 + 0.40 * hash1(li * 13.7 + si * 5.9, seed)
            # Bulge boldly on the outward-facing side (+ex) while staying anchored deep inside the bole
            ca, sa = math.cos(ang), math.sin(ang)
            out_bulge = 1.28 if ca > 0.0 else 0.72
            lx = ca * rx * rad_f * lump * out_bulge
            ly = sa * ry * rad_f * lump
            lz = lz_f * rz * (0.88 + 0.20 * hash1(si * 7.3 + li * 3.1, seed + 11.0))
            pos = center + ex * lx + ey * ly + ez * lz
            ring.append(bm.verts.new(pos))

            # Sunlit warm cinnamon top ridges vs deeper AO underside
            shade = lerp(0.62, 0.97, (lz_f + 1.0) * 0.5) * (0.88 + 0.14 * max(ca, 0.0))
            rcols.append(safe_vcol(shade * 1.04, shade * 0.92, shade * 0.85))
        rings.append(ring)
        ring_cols.append(rcols)

    for li in range(len(rings) - 1):
        r0, r1 = rings[li], rings[li + 1]
        c0, c1 = ring_cols[li], ring_cols[li + 1]
        v0, v1 = li * 0.35, (li + 1) * 0.35
        for si in range(n_sides):
            sn = (si + 1) % n_sides
            u0, u1 = si / n_sides, (si + 1) / n_sides
            _add_face(
                bm,
                uv_layer,
                col_layer,
                [r0[si], r0[sn], r1[sn], r1[si]],
                [(u0, v0), (u1, v0), (u1, v1), (u0, v1)],
                [c0[si], c0[sn], c1[sn], c1[si]],
                mat_idx=0,
            )

    bot_v = bm.verts.new(center - ez * (rz * 1.02))
    top_v = bm.verts.new(center + ez * (rz * 1.00))
    c_bot = safe_vcol(0.60, 0.57, 0.56)
    c_top = safe_vcol(0.96, 0.88, 0.80)
    for si in range(n_sides):
        sn = (si + 1) % n_sides
        _add_face(
            bm, uv_layer, col_layer,
            [bot_v, rings[0][sn], rings[0][si]],
            [(0.5, 0.5), (0.7, 0.5), (0.5, 0.7)],
            [c_bot, ring_cols[0][sn], ring_cols[0][si]],
            mat_idx=0,
        )
        _add_face(
            bm, uv_layer, col_layer,
            [top_v, rings[-1][si], rings[-1][sn]],
            [(0.5, 0.5), (0.7, 0.5), (0.5, 0.7)],
            [c_top, ring_cols[-1][si], ring_cols[-1][sn]],
            mat_idx=0,
        )


def _add_windswept_canopy(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center_fn,
    radius_fn,
    z_start: float,
    z_end: float,
    apex_z: float,
    max_radius: float,
    n_tiers: int,
    seed: float,
) -> None:
    """Dramatic coastal flag-swept asymmetric plumes streaming leeward (+X) with varied gale rhythm."""
    # Sculpted irregular gale rhythm: sweeping lower-mid hero banners, wind-cut notches,
    # and tighter stepped upper wind-flag tiers (avoids uniform "comb" repetition)
    tier_u_table = [0.00, 0.15, 0.34, 0.49, 0.67, 0.83, 0.97]
    tier_reach_mult = [0.94, 1.38, 0.74, 1.24, 0.84, 0.58, 0.42]
    tier_th_mult = [0.96, 1.06, 0.82, 1.04, 0.90, 0.86, 0.82]

    for ti in range(n_tiers):
        u = tier_u_table[ti] if ti < len(tier_u_table) else (ti / max(n_tiers - 1, 1))
        r_mult = tier_reach_mult[ti] if ti < len(tier_reach_mult) else lerp(1.0, 0.42, u)
        th_mult = tier_th_mult[ti] if ti < len(tier_th_mult) else 0.92
        z_tier = lerp(z_start, z_end, u) + (hash1(ti * 13.1, seed) - 0.5) * 0.55
        tier_r = max_radius * r_mult

        # 2 leeward (+X) banner boughs per tier (1 tight streaming flag on very top notch/upper tiers)
        if ti in (2, 6):
            lee_yaws = [
                (0.24 if ti == 2 else -0.14) + (hash1(ti * 7.3, seed + 1.0) - 0.5) * 0.20,
            ]
        else:
            lee_yaws = [
                -0.44 + (hash1(ti * 7.3, seed + 1.0) - 0.5) * 0.30,
                0.48 + (hash1(ti * 11.9, seed + 5.0) - 0.5) * 0.30,
            ]

        longest_streamer: tuple[float, float, float] | None = None
        for bi, yaw in enumerate(lee_yaws):
            dir_xy = Vector((math.cos(yaw), math.sin(yaw), 0.0))
            b_var = lerp(0.84, 1.20, hash1(ti * 9 + bi * 5, seed + 11.0))
            b_len = tier_r * b_var
            z_b = z_tier + (bi - 0.5 * (len(lee_yaws) - 1)) * 1.15
            cb = center_fn(z_b)
            trb = radius_fn(z_b)
            b_droop = lerp(1.05, -0.48, u)

            p0 = cb + dir_xy * (trb * 0.58)
            p1 = cb + dir_xy * (trb + b_len * 0.46) + Vector((0.0, 0.0, -b_droop * 0.25))
            p2 = cb + dir_xy * (trb + b_len * 0.88) + Vector((0.0, 0.0, -b_droop * 0.56))
            _add_multi_segment_limb(
                bm, uv_layer, col_layer,
                [p0, p1, p2],
                [clamp(trb * 0.26, 0.12, 0.32), clamp(trb * 0.15, 0.07, 0.19), 0.055],
                n_sides=5,
                col_base=safe_vcol(0.68, 0.63, 0.60),
                col_tip=safe_vcol(0.80, 0.74, 0.69),
            )

            # Elongated banner-like streaming plume swept strongly +X
            plume_rx = clamp(b_len * 0.70, 1.55, 4.65)
            plume_ry = plume_rx * lerp(0.54, 0.72, hash1(ti * 17 + bi, seed + 23.0))
            plume_th = clamp(plume_rx * lerp(0.68, 0.90, u) * th_mult, 1.75, 3.05)
            plume_center = (
                cb
                + dir_xy * (trb * 0.32 + b_len * 0.58)
                + Vector((0.0, 0.0, -b_droop * 0.24 + plume_th * 0.10))
            )
            _add_bough_plume(
                bm, uv_layer, col_layer,
                center=plume_center,
                rx=plume_rx,
                ry=plume_ry,
                thickness=plume_th,
                yaw=yaw * 0.58,  # align outer fronds even closer to +X wind stream
                pitch=lerp(-0.14, 0.24, u),
                arch_droop=lerp(0.88, 0.18, u),
                n_lobes=4,
                tier_u=u,
                seed=seed + ti * 37.0 + bi * 13.0,
                shoulder_shift=-0.24,
            )
            if longest_streamer is None or b_len > longest_streamer[0]:
                longest_streamer = (b_len, yaw, z_b)

        # Extra trailing downwind pennant plume on the two monumental hero banner tiers (ti=1, 3)
        if ti in (1, 3) and longest_streamer is not None:
            lb_len, lb_yaw, lb_z = longest_streamer
            st_yaw = lb_yaw * 0.45
            st_dir = Vector((math.cos(st_yaw), math.sin(st_yaw), 0.0))
            cs = center_fn(lb_z)
            trs = radius_fn(lb_z)
            st_rx = clamp(lb_len * 0.42, 1.70, 3.05)
            _add_bough_plume(
                bm, uv_layer, col_layer,
                center=cs + st_dir * (trs * 0.45 + lb_len * 0.88) + Vector((0.0, 0.0, -0.55 if ti == 1 else -0.15)),
                rx=st_rx,
                ry=st_rx * 0.60,
                thickness=clamp(st_rx * 0.78, 1.65, 2.35),
                yaw=st_yaw * 0.5,
                pitch=-0.10 if ti == 1 else 0.06,
                arch_droop=0.68 if ti == 1 else 0.42,
                n_lobes=3,
                tier_u=clamp(u + 0.02, 0.0, 1.0),
                seed=seed + ti * 89.0 + 17.0,
                shoulder_shift=-0.28,
            )

        # Open wind-scoured gaps: add a side-leeward flank tuft on selected tiers
        if ti in (0, 3, 5):
            side_yaw = (1.16 if (ti != 3) else -1.16) + (hash1(ti * 19.3, seed) - 0.5) * 0.25
            sdir = Vector((math.cos(side_yaw), math.sin(side_yaw), 0.0))
            cs = center_fn(z_tier + 0.65)
            trs = radius_fn(z_tier + 0.65)
            s_rx = clamp(tier_r * 0.42, 1.35, 2.45)
            _add_bough_plume(
                bm, uv_layer, col_layer,
                center=cs + sdir * (trs * 0.45 + s_rx * 0.52),
                rx=s_rx,
                ry=s_rx * 0.78,
                thickness=clamp(s_rx * 0.96, 1.80, 2.55),
                yaw=side_yaw * 0.52,
                pitch=0.08,
                arch_droop=0.38,
                n_lobes=3,
                tier_u=u,
                seed=seed + ti * 53.0 + 7.0,
                shoulder_shift=-0.18,
            )

        # Windward (-X) flank: gnarled wind-scoured deadwood stubs + 2 short battered windward tufts
        w_yaw = math.pi + (hash1(ti * 23.7, seed + 31.0) - 0.5) * 0.65
        wdir = Vector((math.cos(w_yaw), math.sin(w_yaw), 0.0))
        cw = center_fn(z_tier - 0.35)
        trw = radius_fn(z_tier - 0.35)
        stub_len = lerp(1.7, 2.5, hash1(ti * 29.1, seed + 41.0)) * lerp(1.0, 0.55, u)
        _add_multi_segment_limb(
            bm, uv_layer, col_layer,
            [
                cw + wdir * (trw * 0.62),
                cw + wdir * (trw + stub_len * 0.55) + Vector((0.0, 0.0, 0.18)),
                cw + wdir * (trw + stub_len) + Vector((0.22, 0.0, 0.44)),  # wind-bent back +X
            ],
            [clamp(trw * 0.26, 0.11, 0.26), clamp(trw * 0.15, 0.07, 0.16), 0.045],
            n_sides=5,
            col_base=safe_vcol(0.76, 0.72, 0.69),
            col_tip=safe_vcol(0.93, 0.89, 0.85),
            gnarl=0.14,
            seed=seed + ti * 19.0,
        )
        if ti in (1, 4):
            # Short battered windward tuft anchored snugly onto the -X flank, sheared back toward +X
            wt_rx = 1.72 if ti == 1 else 1.48
            wt_y = -0.28 if ti == 1 else 0.30
            _add_bough_plume(
                bm, uv_layer, col_layer,
                center=cw + Vector((-(trw * 0.42 + wt_rx * 0.28), wt_y, 0.72)),
                rx=wt_rx,
                ry=wt_rx * 0.80,
                thickness=2.05 if ti == 1 else 1.85,
                yaw=0.14 if ti == 1 else -0.18,
                pitch=0.18,
                arch_droop=0.28,
                n_lobes=3,
                tier_u=clamp(u + 0.04, 0.0, 1.0),
                seed=seed + ti * 71.0 + 3.0,
                shoulder_shift=-0.16,
            )

    # Tight stepped upper wind-flag crown reaching exact apex_z
    for idx, (dz, ox, oy, rx, th, yaw) in enumerate([
        (-2.85, 1.55, 0.42, 2.30, 2.35, 0.16),
        (-1.55, 1.95, -0.32, 1.85, 2.15, -0.14),
    ]):
        cz = apex_z + dz
        cc = center_fn(cz)
        _add_bough_plume(
            bm, uv_layer, col_layer,
            center=Vector((cc.x + ox, cc.y + oy, cz)),
            rx=rx,
            ry=rx * 0.68,
            thickness=th,
            yaw=yaw,
            pitch=0.22,
            arch_droop=0.20,
            n_lobes=3,
            tier_u=0.94 + idx * 0.03,
            seed=seed + 900.0 + idx * 29.0,
            shoulder_shift=-0.24,
        )

    apex_th = 2.55
    pad_z = apex_z - apex_th * 0.62
    c_top = center_fn(pad_z)
    _add_bough_plume(
        bm, uv_layer, col_layer,
        center=Vector((c_top.x + 1.05, c_top.y, pad_z)),
        rx=1.90,
        ry=1.28,
        thickness=apex_th,
        yaw=0.04,
        pitch=0.0,
        arch_droop=0.0,
        n_lobes=4,
        tier_u=1.0,
        seed=seed + 999.0,
        shoulder_shift=-0.26,
    )


def _add_broad_plateau_crown(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center_fn,
    radius_fn,
    z_base: float,
    apex_z: float,
    crown_radius: float,
    seed: float,
) -> None:
    """Wide ancient flat-topped multi-tufted old-growth reiterative crown with embracing shoulder collar."""
    c_base = center_fn(z_base)
    tr_base = radius_fn(z_base)

    # Embracing upper-shoulder collar bridging the mid canopy smoothly up into the flat plateau crown
    collar_specs = [
        (-0.35, -1.15, 2.55, 2.50, 0.20),
        ( 1.75, -0.70, 2.45, 2.45, 0.22),
        (-2.55, -0.35, 2.60, 2.55, 0.22),
        ( 0.65,  0.35, 2.35, 2.40, 0.24),
    ]
    for ci, (c_ang, dz, c_rx, c_th, c_pitch) in enumerate(collar_specs):
        cz = z_base + dz
        cc = center_fn(cz)
        ctr = radius_fn(cz)
        cdir = Vector((math.cos(c_ang), math.sin(c_ang), 0.0))
        _add_bough_plume(
            bm, uv_layer, col_layer,
            center=cc + cdir * (ctr * 0.38 + c_rx * 0.44),
            rx=c_rx,
            ry=c_rx * 0.88,
            thickness=c_th,
            yaw=c_ang,
            pitch=c_pitch,
            arch_droop=0.22,
            n_lobes=3,
            tier_u=0.88 + 0.02 * ci,
            seed=seed + 420.0 + ci * 23.0,
            shoulder_shift=-0.08,
        )

    # 4 heavy reiterative upward-elbowed crown leaders spreading out to form a broad ancient plateau
    tuft_specs = [
        (-2.65, 0.35, 3.35, 2.85, 2.65, apex_z - 0.50),
        (0.25, 0.55, 3.55, 2.95, 2.75, apex_z - 0.25),
        (2.40, -0.45, 3.15, 2.70, 2.55, apex_z - 0.80),
        (-1.15, -0.60, 2.85, 2.55, 2.50, apex_z - 1.05),
    ]
    for idx, (ang, y_jit, dist_f, rx, th, top_z) in enumerate(tuft_specs):
        dir_xy = Vector((math.cos(ang), math.sin(ang), 0.0))
        reach = crown_radius * (0.48 + 0.06 * (idx % 2))
        p0 = c_base + dir_xy * (tr_base * 0.45)
        p1 = c_base + dir_xy * (reach * 0.72) + Vector((0.0, y_jit * 0.3, 1.35))
        p2 = c_base + dir_xy * reach + Vector((0.0, y_jit * 0.4, top_z - z_base - th * 0.55))
        _add_multi_segment_limb(
            bm, uv_layer, col_layer,
            [p0, p1, p2],
            [clamp(tr_base * 0.52, 0.18, 0.38), clamp(tr_base * 0.36, 0.12, 0.25), 0.08],
            n_sides=5,
            col_base=safe_vcol(0.68, 0.63, 0.60),
            col_tip=safe_vcol(0.82, 0.76, 0.71),
        )
        pad_z = top_z - th * 0.62
        _add_bough_plume(
            bm, uv_layer, col_layer,
            center=Vector((p2.x, p2.y, pad_z)),
            rx=rx,
            ry=rx * 0.84,
            thickness=th,
            yaw=ang,
            pitch=0.0,
            arch_droop=0.14,
            n_lobes=4,
            tier_u=0.95 + 0.01 * idx,
            seed=seed + 600.0 + idx * 31.0,
            shoulder_shift=-0.06,
        )

    # Broad central ancient plateau cap reaching exact apex_z
    cap_th = 2.65
    cap_z = apex_z - cap_th * 0.62
    c_top = center_fn(cap_z)
    _add_bough_plume(
        bm, uv_layer, col_layer,
        center=Vector((c_top.x, c_top.y, cap_z)),
        rx=3.30,
        ry=2.85,
        thickness=cap_th,
        yaw=seed * 0.4,
        pitch=0.0,
        arch_droop=0.0,
        n_lobes=4,
        tier_u=1.0,
        seed=seed + 777.0,
        shoulder_shift=-0.02,
    )


def _add_candelabra_spire_canopy(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center_fn,
    radius_fn,
    z_start: float,
    z_end: float,
    apex_z: float,
    max_radius: float,
    n_tiers: int,
    seed: float,
    outward_bias_xy: tuple[float, float] | None = None,
) -> None:
    """Lush cascading redwood canopy + full overlapping spire crown (zero bare vertical stick)."""
    bias_vec = None
    if outward_bias_xy is not None:
        v = Vector((outward_bias_xy[0], outward_bias_xy[1], 0.0))
        if v.length > 1e-4:
            bias_vec = v.normalized()

    for ti in range(n_tiers):
        u = ti / max(n_tiers - 1, 1)
        z_tier = lerp(z_start, z_end, u) + (hash1(ti * 15.7, seed) - 0.5) * 0.40
        tier_r = max_radius * lerp(1.06, 0.50, u ** 0.96)
        base_yaw = ti * GOLDEN_ANGLE * 1.45 + seed * 0.31

        # 3 sweeping boughs on lowest central tier, 2 on upper/sub-spire tiers for lush 3-spire budget
        n_boughs = 3 if (ti == 0 and outward_bias_xy is None) else 2
        for bi in range(n_boughs):
            yaw = base_yaw + (2.0 * math.pi * bi) / n_boughs + (hash1(ti * 7 + bi, seed + 5.0) - 0.5) * 0.40
            dir_xy = Vector((math.cos(yaw), math.sin(yaw), 0.0))
            photo = 1.0
            if bias_vec is not None:
                photo = lerp(0.80, 1.20, 0.5 + 0.5 * dir_xy.dot(bias_vec))
            b_len = tier_r * photo * lerp(0.86, 1.14, hash1(ti * 11 + bi * 3, seed + 9.0))
            z_b = z_tier + (bi - 0.5 * (n_boughs - 1)) * 0.55
            cb = center_fn(z_b)
            trb = radius_fn(z_b)
            b_droop = lerp(0.75, -0.25, u)

            _add_multi_segment_limb(
                bm, uv_layer, col_layer,
                [
                    cb + dir_xy * (trb * 0.55),
                    cb + dir_xy * (trb + b_len * 0.46) + Vector((0.0, 0.0, -b_droop * 0.3)),
                    cb + dir_xy * (trb + b_len * 0.78) + Vector((0.0, 0.0, -b_droop * 0.62)),
                ],
                [clamp(trb * 0.28, 0.09, 0.24), clamp(trb * 0.16, 0.06, 0.14), 0.045],
                n_sides=4,
                col_base=safe_vcol(0.68, 0.63, 0.60),
                col_tip=safe_vcol(0.80, 0.74, 0.69),
            )

            plume_rx = clamp(b_len * 0.76, 1.55, 3.25)
            plume_th = clamp(plume_rx * lerp(0.92, 1.12, u), 1.95, 2.85)
            _add_bough_plume(
                bm, uv_layer, col_layer,
                center=cb + dir_xy * (trb * 0.30 + b_len * 0.45) + Vector((0.0, 0.0, -b_droop * 0.22 + plume_th * 0.12)),
                rx=plume_rx,
                ry=plume_rx * 0.88,
                thickness=plume_th,
                yaw=yaw,
                pitch=lerp(-0.12, 0.22, u),
                arch_droop=lerp(0.64, 0.18, u),
                n_lobes=3,
                tier_u=u,
                seed=seed + ti * 31.0 + bi * 13.0,
            )

        # Embracing shoulder collar wrapping the vertical leader seamlessly between bough tiers
        c_ang = base_yaw + 1.57
        cdir = Vector((math.cos(c_ang), math.sin(c_ang), 0.0))
        cz = z_tier + 0.85
        cc = center_fn(cz)
        ctr = radius_fn(cz)
        col_rx = clamp(tier_r * 0.56, 1.45, 2.40)
        _add_bough_plume(
            bm, uv_layer, col_layer,
            center=cc + cdir * (ctr * 0.28 + tier_r * 0.16),
            rx=col_rx,
            ry=col_rx * 0.90,
            thickness=clamp(col_rx * 1.18, 2.00, 2.70),
            yaw=c_ang,
            pitch=0.16,
            arch_droop=0.24,
            n_lobes=3,
            tier_u=clamp(u + 0.06, 0.0, 1.0),
            seed=seed + ti * 59.0 + 7.0,
            shoulder_shift=-0.08,
        )

    # Rich overlapping 3-plume spiraling upper spire wrap closing any neck gap right to apex_z
    for idx, (dz, ang_off, r_frac, th) in enumerate([
        (-2.95, 0.00, 0.56, 2.50),
        (-2.05, 2.15, 0.48, 2.40),
        (-1.30, 4.25, 0.40, 2.30),
    ]):
        cz = apex_z + dz
        cc = center_fn(cz)
        ang = seed * 0.5 + ang_off
        dir_xy = Vector((math.cos(ang), math.sin(ang), 0.0))
        rx = clamp(max_radius * r_frac, 1.50, 2.45)
        _add_bough_plume(
            bm, uv_layer, col_layer,
            center=cc + dir_xy * (rx * 0.18),
            rx=rx,
            ry=rx * 0.92,
            thickness=th,
            yaw=ang,
            pitch=0.20,
            arch_droop=0.18,
            n_lobes=3,
            tier_u=0.90 + idx * 0.035,
            seed=seed + 700.0 + idx * 23.0,
            shoulder_shift=-0.05,
        )

    apex_th = 2.65
    pad_z = apex_z - apex_th * 0.62
    c_top = center_fn(pad_z)
    _add_bough_plume(
        bm, uv_layer, col_layer,
        center=Vector((c_top.x, c_top.y, pad_z)),
        rx=1.48,
        ry=1.32,
        thickness=apex_th,
        yaw=seed * 0.7,
        pitch=0.0,
        arch_droop=0.0,
        n_lobes=3,
        tier_u=1.0,
        seed=seed + 888.0,
        shoulder_shift=-0.05,
    )


def _build_dead_snag(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    spec: dict,
) -> None:
    """Build pp_redwood_8: monumental sun-bleached standing dead ancient redwood snag (zero foliage)."""
    height = float(spec["height"])
    root_depth = float(spec["root_depth"])
    shaft_r = float(spec["shaft_radius"])
    flare_extra = float(spec["flare_extra"])
    flare_h = float(spec["flare_height"])
    b_count = int(spec["buttress_count"])
    b_flare = float(spec["buttress_flare"])
    top_r = float(spec["trunk_taper_top"])
    lean = tuple(spec["lean"])
    curve = tuple(spec["curve"])
    seed = float(spec["seed"])

    def _c_fn(z: float) -> Vector:
        return _trunk_center(z, height, lean, curve, lightning_kink=True)

    def _r_fn(z: float) -> float:
        return _continuous_trunk_radius(
            z=z,
            height=height,
            root_depth=root_depth,
            shaft_radius=shaft_r,
            flare_extra=flare_extra,
            flare_height=flare_h,
            top_radius=top_r,
            lightning_snag=False,
        )

    # Main fluted cathedral trunk ending in a shattered lightning-split rim around Z = height - 2.6 m
    shatter_z = height - 2.6
    z_samples = [
        root_depth,
        root_depth * 0.52,
        0.0,
        1.0,
        2.5,
        4.6,
        7.5,
    ]
    n_upper = 9
    for k in range(1, n_upper + 1):
        z_samples.append(lerp(7.5, shatter_z, k / n_upper))

    centers = [_c_fn(z) for z in z_samples]
    radii = [_r_fn(z) for z in z_samples]

    # Build fluted trunk open at the top so we can sculpt a jagged lightning-split hollow crown rim
    _add_fluted_trunk(
        bm,
        uv_layer,
        col_layer,
        z_samples,
        centers,
        radii,
        buttress_count=b_count,
        buttress_flare=b_flare,
        seed=seed,
        root_depth=root_depth,
        close_bottom=True,
        close_top=False,
        weathered_tip=True,
    )

    # Recessed jagged hollow interior bowl closing the shattered top rim cleanly (outward normals)
    c_rim = centers[-1]
    r_rim = radii[-1]
    n_sides = b_count * 2
    bm.verts.ensure_lookup_table()
    rim_ring = bm.verts[-n_sides:]  # last ring added by _add_fluted_trunk
    hollow_center = bm.verts.new(Vector((c_rim.x, c_rim.y, shatter_z - 1.35)))
    col_hollow = safe_vcol(0.58, 0.56, 0.57)
    col_rim = safe_vcol(0.94, 0.92, 0.89)
    for si in range(n_sides):
        sn = (si + 1) % n_sides
        _add_face(
            bm, uv_layer, col_layer,
            [hollow_center, rim_ring[si], rim_ring[sn]],
            [(0.5, 0.5), (0.7, 0.5), (0.5, 0.7)],
            [col_hollow, col_rim, col_rim],
            mat_idx=0,
        )

    # 4 jagged vertical lightning-split crown shards rising off the shattered top rim to exact height
    shard_specs = [
        (0.15, 2.60, 0.31, 0.075, (0.28, 0.08)),   # tallest splinter reaching exact height (29.0 m)
        (1.95, 1.95, 0.28, 0.070, (-0.24, 0.24)),
        (3.65, 2.25, 0.30, 0.068, (-0.34, -0.18)),
        (5.10, 1.60, 0.26, 0.065, (0.22, -0.25)),
    ]
    for s_idx, (ang, s_h, r0, r1, lean_xy) in enumerate(shard_specs):
        dir_xy = Vector((math.cos(ang), math.sin(ang), 0.0))
        base_pt = Vector((c_rim.x, c_rim.y, shatter_z - 1.25)) + dir_xy * (r_rim * 0.62)
        mid_pt = Vector((c_rim.x + lean_xy[0] * 0.45, c_rim.y + lean_xy[1] * 0.45, shatter_z + s_h * 0.48)) + dir_xy * (r_rim * 0.64)
        top_z = (height - r1 * 0.85) if s_idx == 0 else (shatter_z + s_h)
        top_pt = Vector((c_rim.x + lean_xy[0], c_rim.y + lean_xy[1], top_z)) + dir_xy * (r_rim * 0.56)
        _add_multi_segment_limb(
            bm, uv_layer, col_layer,
            [base_pt, mid_pt, top_pt],
            [r0, r0 * 0.65, r1],
            n_sides=5,
            col_base=safe_vcol(0.84, 0.81, 0.78),
            col_tip=safe_vcol(0.97, 0.96, 0.94),
            gnarl=0.18,
            seed=seed + 120.0 + s_idx * 17.0,
            tip_sharpness=0.85,
        )

    # Sculptural multi-generation gnarled deadwood boughs — chunky flared trunk collars,
    # bold tapered elbows, crisp angular secondary forks & snapped timber stubs that read at 300 m
    primary_specs = [
        # (z, yaw, reach, end_dz, r_scale, bend_z)
        (9.6,   0.14, 5.1, -0.45, 0.52, -0.65),
        (11.4,  3.04, 5.4,  0.65, 0.54, -0.75),
        (13.6, -0.58, 5.7,  1.15, 0.53, -0.55),
        (15.5,  2.40, 5.2,  1.35, 0.52, -0.45),
        (17.7,  0.48, 5.1,  1.75, 0.52, -0.30),
        (19.6, -2.58, 4.7,  1.55, 0.51, -0.30),
        (21.6, -0.24, 4.3,  2.05, 0.50,  0.10),
        (23.4,  2.78, 3.8,  2.10, 0.50,  0.22),
        (25.0,  1.08, 3.2,  2.25, 0.48,  0.35),
    ]

    for pi, (z, yaw, reach, end_dz, r_sc, bend_z) in enumerate(primary_specs):
        c = _c_fn(z)
        tr = _r_fn(z)
        dir_xy = Vector((math.cos(yaw), math.sin(yaw), 0.0))
        side_xy = Vector((-dir_xy.y, dir_xy.x, 0.0))
        sway = (1.0 if pi % 2 == 0 else -1.0) * 0.65

        # Embedded flared trunk collar -> chunky gnarled elbow -> kinked mid-bough -> snapped tip
        p_root = c + dir_xy * (tr * 0.40) + Vector((0.0, 0.0, -0.10))
        p0 = c + dir_xy * (tr * 0.96) + Vector((0.0, 0.0, -0.14))
        p1 = c + dir_xy * (tr + reach * 0.36) + side_xy * (sway * 0.52) + Vector((0.0, 0.0, bend_z))
        p2 = c + dir_xy * (tr + reach * 0.72) + side_xy * (-sway * 0.42) + Vector((0.0, 0.0, end_dz * 0.55 + bend_z * 0.30))
        p3 = c + dir_xy * (tr + reach) + side_xy * (sway * 0.28) + Vector((0.0, 0.0, end_dz))

        r_root = clamp(tr * r_sc * 1.18, 0.42, 0.74)
        r0 = clamp(tr * r_sc, 0.36, 0.64)
        r1 = r0 * 0.72
        r2 = r0 * 0.50
        r3 = clamp(r0 * 0.28, 0.12, 0.22)

        _add_multi_segment_limb(
            bm, uv_layer, col_layer,
            [p_root, p0, p1, p2, p3],
            [r_root, r0, r1, r2, r3],
            n_sides=7,
            col_base=safe_vcol(0.72, 0.70, 0.68),
            col_tip=safe_vcol(0.95, 0.94, 0.92),
            gnarl=0.16,
            seed=seed + pi * 37.0,
            tip_sharpness=0.72,
        )

        # 2 bold angular secondary deadwood forks jutting heroically off each primary limb
        for fi, (anchor, f_yaw_off, f_len, f_dz, f_rad) in enumerate([
            (p1,  0.76 if pi % 2 == 0 else -0.76, reach * 0.50, 1.50 + 0.38 * (pi % 3), r1 * 0.78),
            (p2, -0.72 if pi % 2 == 0 else  0.72, reach * 0.40, 1.10 - 0.60 * (pi % 2), r2 * 0.80),
        ]):
            fyaw = yaw + f_yaw_off
            fdir = Vector((math.cos(fyaw), math.sin(fyaw), 0.0))
            f1 = anchor + fdir * (f_len * 0.50) + Vector((0.0, 0.0, f_dz * 0.36))
            f2 = anchor + fdir * f_len + Vector((0.0, 0.0, f_dz))
            fr0 = clamp(f_rad, 0.18, 0.36)
            _add_multi_segment_limb(
                bm, uv_layer, col_layer,
                [anchor, f1, f2],
                [fr0, clamp(fr0 * 0.66, 0.12, 0.24), clamp(fr0 * 0.34, 0.075, 0.12)],
                n_sides=6,
                col_base=safe_vcol(0.79, 0.77, 0.75),
                col_tip=safe_vcol(0.96, 0.95, 0.93),
                gnarl=0.14,
                seed=seed + pi * 71.0 + fi * 19.0,
                tip_sharpness=0.75,
            )

            # Chunky snapped tertiary deadwood stub jutting sharply off each secondary fork
            tyaw = fyaw + ((-0.88 if pi % 2 == 0 else 0.88) if fi == 0 else (0.78 if pi % 2 == 0 else -0.78))
            tdir = Vector((math.cos(tyaw), math.sin(tyaw), 0.0))
            t_len = (1.05 if fi == 0 else 0.82) + 0.45 * hash1(pi * 13.3 + fi * 7.1, seed + 5.0)
            t1 = f1 + tdir * (t_len * 0.52) + Vector((0.0, 0.0, 0.50))
            t2 = f1 + tdir * t_len + Vector((0.0, 0.0, 1.00 if fi == 0 else 0.62))
            tr0 = clamp(fr0 * 0.62, 0.12, 0.22)
            _add_multi_segment_limb(
                bm, uv_layer, col_layer,
                [f1, t1, t2],
                [tr0, clamp(tr0 * 0.66, 0.08, 0.15), clamp(tr0 * 0.38, 0.055, 0.09)],
                n_sides=5,
                col_base=safe_vcol(0.84, 0.82, 0.80),
                col_tip=safe_vcol(0.96, 0.95, 0.94),
                gnarl=0.12,
                seed=seed + pi * 97.0 + fi * 23.0,
                tip_sharpness=0.72,
            )

    # 6 chunky lower-bole snapped deadwood stubs for monumental ancient silhouette
    for si in range(6):
        z = lerp(4.6, 9.0, si / 5.0)
        c = _c_fn(z)
        tr = _r_fn(z)
        ang = si * GOLDEN_ANGLE + seed * 0.41
        dir_xy = Vector((math.cos(ang), math.sin(ang), 0.0))
        slen = lerp(1.5, 2.5, hash1(si * 17.1, seed + 77.0))
        dz = lerp(-0.55, 0.45, hash1(si * 23.7, seed + 89.0))
        sr0 = clamp(tr * 0.34, 0.24, 0.44)
        _add_multi_segment_limb(
            bm, uv_layer, col_layer,
            [
                c + dir_xy * (tr * 0.58),
                c + dir_xy * (tr + slen * 0.55) + Vector((0.0, 0.0, dz * 0.4)),
                c + dir_xy * (tr + slen) + Vector((0.0, 0.0, dz)),
            ],
            [sr0, sr0 * 0.64, clamp(sr0 * 0.32, 0.09, 0.15)],
            n_sides=5,
            col_base=safe_vcol(0.70, 0.68, 0.66),
            col_tip=safe_vcol(0.93, 0.91, 0.89),
            gnarl=0.16,
            seed=seed + 300.0 + si * 11.0,
            tip_sharpness=0.72,
        )


def build_redwood(
    spec: dict,
    bark_mat: bpy.types.Material,
    foliage_mat: bpy.types.Material,
    dead_bark_mat: bpy.types.Material | None = None,
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(spec["id"])
    obj = bpy.data.objects.new(spec["id"], mesh)
    bpy.context.collection.objects.link(obj)
    archetype = spec["archetype"]
    if archetype == "dead_snag":
        obj.data.materials.append(dead_bark_mat if dead_bark_mat is not None else bark_mat)
    else:
        obj.data.materials.append(bark_mat)
        obj.data.materials.append(foliage_mat)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    height = float(spec["height"])
    root_depth = float(spec["root_depth"])
    shaft_r = float(spec["shaft_radius"])
    flare_extra = float(spec["flare_extra"])
    flare_h = float(spec["flare_height"])
    b_count = int(spec["buttress_count"])
    b_flare = float(spec["buttress_flare"])
    canopy_start = float(spec["canopy_start"])
    canopy_r = float(spec["canopy_radius"])
    lean = tuple(spec["lean"])
    curve = tuple(spec["curve"])
    seed = float(spec["seed"])

    if archetype == "dead_snag":
        _build_dead_snag(bm, uv_layer, col_layer, spec)
    elif archetype == "windswept_banner":
        trunk_top_z = height - 2.0

        def _c_fn(z: float) -> Vector:
            return _trunk_center(z, height, lean, curve, lightning_kink=False)

        def _r_fn(z: float) -> float:
            return _continuous_trunk_radius(
                z=z,
                height=height,
                root_depth=root_depth,
                shaft_radius=shaft_r,
                flare_extra=flare_extra,
                flare_height=flare_h,
                top_radius=float(spec["trunk_taper_top"]),
            )

        z_samples = [root_depth, root_depth * 0.52, 0.0, 1.0, 2.4, 4.5, 7.2]
        for k in range(1, 10):
            z_samples.append(lerp(7.2, trunk_top_z, k / 9))

        _add_fluted_trunk(
            bm, uv_layer, col_layer,
            z_samples,
            [_c_fn(z) for z in z_samples],
            [_r_fn(z) for z in z_samples],
            buttress_count=b_count,
            buttress_flare=b_flare,
            seed=seed,
            root_depth=root_depth,
            close_bottom=True,
            close_top=True,
        )
        _add_deadwood_stubs(
            bm, uv_layer, col_layer,
            _c_fn, _r_fn,
            canopy_start=canopy_start,
            count=int(spec["deadwood_stubs"]),
            seed=seed + 33.0,
        )
        _add_windswept_canopy(
            bm, uv_layer, col_layer,
            _c_fn, _r_fn,
            z_start=canopy_start,
            z_end=height - 4.0,
            apex_z=height,
            max_radius=canopy_r,
            n_tiers=int(spec["shelf_tiers"]),
            seed=seed + 71.0,
        )
    elif archetype == "burl_broad_crown":
        trunk_top_z = height - 3.0

        def _c_fn(z: float) -> Vector:
            return _trunk_center(z, height, lean, curve, lightning_kink=False)

        def _r_fn(z: float) -> float:
            return _continuous_trunk_radius(
                z=z,
                height=height,
                root_depth=root_depth,
                shaft_radius=shaft_r,
                flare_extra=flare_extra,
                flare_height=flare_h,
                top_radius=float(spec["trunk_taper_top"]),
            )

        z_samples = [root_depth, root_depth * 0.52, 0.0, 1.0, 2.4, 4.5, 7.2]
        for k in range(1, 10):
            z_samples.append(lerp(7.2, trunk_top_z, k / 9))

        _add_fluted_trunk(
            bm, uv_layer, col_layer,
            z_samples,
            [_c_fn(z) for z in z_samples],
            [_r_fn(z) for z in z_samples],
            buttress_count=b_count,
            buttress_flare=b_flare,
            seed=seed,
            root_depth=root_depth,
            close_bottom=True,
            close_top=True,
        )

        # 3 chunky faceted old-growth lower trunk burls breaking the fluted bole silhouette boldly
        burl_specs = [
            # (z, angle, offset_mult, rx, ry, rz)
            (3.6, -0.18, 1.04, 1.48, 1.24, 1.85),   # massive lower-right basal burl
            (7.4,  2.92, 0.98, 1.40, 1.18, 1.65),   # bold mid-left silhouette burl
            (10.8, -0.78, 0.94, 1.18, 1.05, 1.38),  # sunlit front-right upper bole burl
        ]
        for bi, (bz, bang, off_m, brx, bry, brz) in enumerate(burl_specs):
            bc = _c_fn(bz)
            btr = _r_fn(bz)
            bdir = Vector((math.cos(bang), math.sin(bang), 0.0))
            _add_trunk_burl(
                bm, uv_layer, col_layer,
                center=bc + bdir * (btr * off_m),
                out_dir_xy=bdir,
                rx=brx,
                ry=bry,
                rz=brz,
                seed=seed + 400.0 + bi * 29.0,
            )

        _add_deadwood_stubs(
            bm, uv_layer, col_layer,
            _c_fn, _r_fn,
            canopy_start=canopy_start,
            count=int(spec["deadwood_stubs"]),
            seed=seed + 33.0,
        )
        _add_redwood_canopy(
            bm, uv_layer, col_layer,
            _c_fn, _r_fn,
            z_start=canopy_start,
            z_end=height - 3.6,
            max_radius=canopy_r,
            n_tiers=6,
            seed=seed + 71.0,
            crown_shape="monarch",
            add_spire_crown=False,
            apex_z=None,
        )
        _add_broad_plateau_crown(
            bm, uv_layer, col_layer,
            _c_fn, _r_fn,
            z_base=height - 4.4,
            apex_z=height,
            crown_radius=canopy_r,
            seed=seed + 515.0,
        )
    elif archetype == "candelabra_forked":
        trunk_top_z = height - 2.0

        def _c_fn(z: float) -> Vector:
            return _trunk_center(z, height, lean, curve, lightning_kink=False)

        def _r_fn(z: float) -> float:
            return _continuous_trunk_radius(
                z=z,
                height=height,
                root_depth=root_depth,
                shaft_radius=shaft_r,
                flare_extra=flare_extra,
                flare_height=flare_h,
                top_radius=float(spec["trunk_taper_top"]),
            )

        z_samples = [root_depth, root_depth * 0.52, 0.0, 1.0, 2.4, 4.5, 7.2]
        for k in range(1, 9):
            z_samples.append(lerp(7.2, trunk_top_z, k / 8))

        _add_fluted_trunk(
            bm, uv_layer, col_layer,
            z_samples,
            [_c_fn(z) for z in z_samples],
            [_r_fn(z) for z in z_samples],
            buttress_count=b_count,
            buttress_flare=b_flare,
            seed=seed,
            root_depth=root_depth,
            close_bottom=True,
            close_top=True,
        )
        _add_deadwood_stubs(
            bm, uv_layer, col_layer,
            _c_fn, _r_fn,
            canopy_start=canopy_start,
            count=int(spec["deadwood_stubs"]),
            seed=seed + 33.0,
        )

        # Central vertical spire canopy — starts cleanly above BOTH candelabra elbows
        _add_candelabra_spire_canopy(
            bm, uv_layer, col_layer,
            _c_fn, _r_fn,
            z_start=18.6,
            z_end=height - 2.6,
            apex_z=height,
            max_radius=canopy_r * 0.90,
            n_tiers=5,
            seed=seed + 71.0,
            outward_bias_xy=None,
        )

        # 2 equally bold horizontal-then-vertical lateral candelabra elbows rising into lush vertical sub-spires
        arm_specs = [
            # (z_attach, dir_xy, reach, elbow_h, sub_apex_z, base_r, canopy_r_scale, seed_off)
            (13.4, (-0.98, -0.20), 4.65, 3.8, 32.0, 0.68, 0.78, 210.0),
            (14.6, ( 0.98, -0.18), 4.55, 3.7, 30.2, 0.65, 0.74, 340.0),
        ]
        for z_att, dxy, reach, elbow_h, sub_apex, arm_r0, cr_sc, s_off in arm_specs:
            dvec = Vector((dxy[0], dxy[1], 0.0)).normalized()
            c_att = _c_fn(z_att)
            tr_att = _r_fn(z_att)
            sub_top_z = sub_apex - 1.8
            z_vert_start = z_att + elbow_h

            # Smooth horizontal-to-vertical cathedral elbow points + chunky radii
            limb_pts = [
                c_att + dvec * (tr_att * 0.32),
                c_att + dvec * (tr_att * 0.85 + reach * 0.34) + Vector((0.0, 0.0, -0.28)),
                c_att + dvec * (tr_att * 0.85 + reach * 0.74) + Vector((0.0, 0.0,  0.18)),
                c_att + dvec * (tr_att * 0.85 + reach * 0.96) + Vector((0.0, 0.0,  1.50)),
                c_att + dvec * (tr_att * 0.85 + reach * 1.00) + Vector((0.0, 0.0,  elbow_h)),
            ]
            elbow_xy = Vector((limb_pts[-1].x, limb_pts[-1].y, 0.0))
            for k in range(1, 6):
                tk = k / 5.0
                zk = lerp(z_vert_start, sub_top_z, tk)
                sway = math.sin(tk * math.pi) * 0.32
                limb_pts.append(Vector((elbow_xy.x + dvec.x * sway, elbow_xy.y + dvec.y * sway, zk)))

            limb_rads = [
                arm_r0,
                arm_r0 * 0.90,
                arm_r0 * 0.80,
                arm_r0 * 0.72,
                arm_r0 * 0.66,
            ]
            for k in range(1, 6):
                limb_rads.append(lerp(arm_r0 * 0.64, 0.16, k / 5.0))

            _add_multi_segment_limb(
                bm, uv_layer, col_layer,
                limb_pts,
                limb_rads,
                n_sides=7,
                col_base=safe_vcol(0.72, 0.66, 0.62),
                col_tip=safe_vcol(0.86, 0.80, 0.75),
                gnarl=0.08,
                seed=seed + s_off,
            )

            def _sub_center(
                z: float,
                exy=elbow_xy,
                dv=dvec,
                zs=z_vert_start,
                zt=sub_top_z,
            ) -> Vector:
                tk = clamp((z - zs) / max(zt - zs, 1.0), 0.0, 1.0)
                sway = math.sin(tk * math.pi) * 0.32
                return Vector((exy.x + dv.x * sway, exy.y + dv.y * sway, z))

            def _sub_radius(
                z: float,
                r_hi=arm_r0 * 0.64,
                zs=z_vert_start,
                zt=sub_top_z,
            ) -> float:
                tk = clamp((z - zs) / max(zt - zs, 1.0), 0.0, 1.0)
                return lerp(r_hi, 0.16, tk)

            _add_candelabra_spire_canopy(
                bm, uv_layer, col_layer,
                _sub_center,
                _sub_radius,
                z_start=z_vert_start + 1.2,
                z_end=sub_apex - 2.6,
                apex_z=sub_apex,
                max_radius=canopy_r * cr_sc,
                n_tiers=4,
                seed=seed + s_off + 50.0,
                outward_bias_xy=dxy,
            )
    elif archetype == "twin_trunk":
        # Two continuous full-height fluted trunks fused organically from root_depth through
        # Z ~ 5 m with zero pedestal step, then diverging smoothly into graceful twin spires!
        sec_h = float(spec["secondary_height"])
        twin_specs = [
            (
                height,
                tuple(spec["base_offset_primary"]),
                tuple(spec["spread_primary"]),
                1.00,
                10.0,
                int(spec["shelf_tiers"]),
                canopy_start,
                canopy_r * 0.90,
            ),
            (
                sec_h,
                tuple(spec["base_offset_secondary"]),
                tuple(spec["spread_secondary"]),
                0.86,
                55.0,
                max(int(spec["shelf_tiers"]) - 1, 4),
                canopy_start - 0.7,
                canopy_r * 0.78,
            ),
        ]

        for ti_idx, (th, b_off, spread, r_scale, s_off, tiers_n, c_start, c_rad) in enumerate(
            twin_specs
        ):
            sign = 1.0 if ti_idx == 0 else -1.0

            def _twin_center(
                z: float,
                th=th,
                b_off=b_off,
                spread=spread,
                sign=sign,
            ) -> Vector:
                if z <= 0.0:
                    return Vector((b_off[0], b_off[1], z))
                # Smooth organic Y-fork opening over Z = 0.5 .. 15.0 m, then soaring skyward
                d = clamp((z - 0.5) / 14.5, 0.0, 1.0)
                fe = d * d * (3.0 - 2.0 * d)
                u = clamp(z / max(th, 1.0), 0.0, 1.0)
                s = math.sin(u * math.pi)
                x = b_off[0] + spread[0] * fe + (curve[0] * sign * 0.55) * s + lean[0] * (u ** 1.4)
                y = b_off[1] + spread[1] * fe + (curve[1] * sign * 0.55) * s + lean[1] * (u ** 1.4)
                return Vector((x, y, z))

            def _twin_radius(z: float, th=th, r_scale=r_scale) -> float:
                return _continuous_trunk_radius(
                    z=z,
                    height=th,
                    root_depth=root_depth,
                    shaft_radius=shaft_r * r_scale,
                    flare_extra=flare_extra * r_scale,
                    flare_height=flare_h,
                    top_radius=spec["trunk_taper_top"] * r_scale,
                )

            trunk_top_z = th - 1.85
            z_samples = [
                root_depth,
                root_depth * 0.52,
                0.0,
                1.0,
                2.5,
                4.5,
                7.0,
            ]
            n_upper = 8
            for k in range(1, n_upper + 1):
                z_samples.append(lerp(7.0, trunk_top_z, k / n_upper))

            centers = [_twin_center(z) for z in z_samples]
            radii = [_twin_radius(z) for z in z_samples]
            _add_fluted_trunk(
                bm,
                uv_layer,
                col_layer,
                z_samples,
                centers,
                radii,
                buttress_count=b_count,
                buttress_flare=b_flare,
                seed=seed + s_off,
                root_depth=root_depth,
                close_bottom=True,
                close_top=True,
            )

            _add_deadwood_stubs(
                bm,
                uv_layer,
                col_layer,
                _twin_center,
                _twin_radius,
                canopy_start=c_start,
                count=2,
                seed=seed + s_off + 20.0,
            )

            _add_redwood_canopy(
                bm,
                uv_layer,
                col_layer,
                _twin_center,
                _twin_radius,
                z_start=c_start,
                z_end=th - 3.6,
                max_radius=c_rad,
                n_tiers=tiers_n,
                seed=seed + s_off + 40.0,
                crown_shape="twin",
                add_spire_crown=True,
                apex_z=th,
                outward_bias_xy=spread,
            )
    else:
        is_lightning = (archetype == "lightning_crowned")
        trunk_top_z = height if is_lightning else (height - 2.0)

        def _c_fn(z: float) -> Vector:
            return _trunk_center(z, height, lean, curve, lightning_kink=is_lightning)

        def _r_fn(z: float) -> float:
            return _continuous_trunk_radius(
                z=z,
                height=height,
                root_depth=root_depth,
                shaft_radius=shaft_r,
                flare_extra=flare_extra,
                flare_height=flare_h,
                top_radius=float(spec["trunk_taper_top"]),
                lightning_snag=is_lightning,
            )

        # Sample rings densely through the concave root flare & cleanly up the cathedral shaft
        z_samples = [
            root_depth,
            root_depth * 0.52,
            0.0,
            1.0,
            2.4,
            4.5,
            7.2,
        ]
        n_upper = 10 if is_lightning else 9
        for k in range(1, n_upper + 1):
            z_samples.append(lerp(7.2, trunk_top_z, k / n_upper))

        centers = [_c_fn(z) for z in z_samples]
        radii = [_r_fn(z) for z in z_samples]

        _add_fluted_trunk(
            bm,
            uv_layer,
            col_layer,
            z_samples,
            centers,
            radii,
            buttress_count=b_count,
            buttress_flare=b_flare,
            seed=seed,
            root_depth=root_depth,
            close_bottom=True,
            close_top=True,
            weathered_tip=is_lightning,
        )

        _add_deadwood_stubs(
            bm,
            uv_layer,
            col_layer,
            _c_fn,
            _r_fn,
            canopy_start=canopy_start,
            count=int(spec["deadwood_stubs"]),
            seed=seed + 33.0,
        )

        if is_lightning:
            _add_lightning_snags(
                bm,
                uv_layer,
                col_layer,
                _c_fn,
                _r_fn,
                z_base=height - 6.0,
                z_top=height,
                seed=seed + 55.0,
            )

        crown_shape = (
            "monarch"
            if archetype == "heroic_monarch"
            else ("lightning" if is_lightning else "spire")
        )
        z_canopy_end = (height - 6.8) if is_lightning else (height - 4.6)
        _add_redwood_canopy(
            bm,
            uv_layer,
            col_layer,
            _c_fn,
            _r_fn,
            z_start=canopy_start,
            z_end=z_canopy_end,
            max_radius=canopy_r,
            n_tiers=int(spec["shelf_tiers"]),
            seed=seed + 71.0,
            crown_shape=crown_shape,
            add_spire_crown=not is_lightning,
            apex_z=height if not is_lightning else None,
        )

    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY")
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    return obj


# ---------------------------------------------------------------------------
# Materials (single-sided OPAQUE matte: Bark_Redwood + Leaves_Redwood)
# ---------------------------------------------------------------------------


def make_materials(
    bark_path: str,
    foliage_path: str,
    dead_bark_path: str,
) -> tuple[bpy.types.Material, bpy.types.Material, bpy.types.Material]:
    def _build_opaque_mat(name: str, tex_path: str) -> bpy.types.Material:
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

    return (
        _build_opaque_mat("Bark_Redwood", bark_path),
        _build_opaque_mat("Leaves_Redwood", foliage_path),
        _build_opaque_mat("Bark_Redwood_Dead", dead_bark_path),
    )


# ---------------------------------------------------------------------------
# glTF export & verification (reusing Blender 5.3 pattern from pp_pines.py)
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


def inspect_gltf(path: str, spec: dict) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    accessors = doc["accessors"]
    views = doc["bufferViews"]
    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    collar_r = 0.0
    all_positions: list[tuple[float, float, float]] = []
    total_tris = 0
    total_verts = 0
    c0_min = 1.0
    c0_max = 0.0
    srgb_min = 1.0
    srgb_max = 0.0
    has_c0 = False
    has_c1 = False
    outward_ok = 0
    outward_total = 0
    bark_tris = 0
    leaf_tris = 0

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        if "COLOR_1" in attrs:
            has_c1 = True
        positions = _read_vec3_accessor(doc, blob, attrs["POSITION"])
        normals = _read_vec3_accessor(doc, blob, attrs["NORMAL"])
        indices = _read_indices_accessor(doc, blob, prim["indices"])
        total_verts += len(positions)

        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            r_xz = math.hypot(x, z)
            max_r = max(max_r, r_xz)
            if abs(y) <= 0.05:
                collar_r = max(collar_r, r_xz)
            all_positions.append((x, y, z))

        for t_i in range(0, len(indices), 3):
            ia, ib, ic = indices[t_i], indices[t_i + 1], indices[t_i + 2]
            pa, pb, pc = Vector(positions[ia]), Vector(positions[ib]), Vector(positions[ic])
            geo_n = (pb - pa).cross(pc - pa)
            if geo_n.length < 1e-8:
                continue
            avg_n = Vector(normals[ia]) + Vector(normals[ib]) + Vector(normals[ic])
            outward_total += 1
            if geo_n.dot(avg_n) > 0.0:
                outward_ok += 1

        if "COLOR_0" in attrs:
            has_c0 = True
            cacc = accessors[attrs["COLOR_0"]]
            cbv = views[cacc["bufferView"]]
            cstart = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
            ctype = cacc["componentType"]
            comps = 4 if cacc["type"] == "VEC4" else 3
            if ctype == 5123:
                fmt, scale, default_stride = f"<{comps}H", 65535.0, comps * 2
            elif ctype == 5126:
                fmt, scale, default_stride = f"<{comps}f", 1.0, comps * 4
            else:
                fmt, scale, default_stride = f"<{comps}B", 255.0, comps
            cstride = cbv.get("byteStride", default_stride)
            for i in range(cacc["count"]):
                vals = struct.unpack_from(fmt, blob, cstart + i * cstride)
                rgb = (vals[0] / scale, vals[1] / scale, vals[2] / scale)
                c0_min = min(c0_min, min(rgb))
                c0_max = max(c0_max, max(rgb))
                sr = linear_to_srgb(rgb[0])
                sg = linear_to_srgb(rgb[1])
                sb = linear_to_srgb(rgb[2])
                srgb_min = min(srgb_min, sr, sg, sb)
                srgb_max = max(srgb_max, sr, sg, sb)

        tris = len(indices) // 3
        total_tris += tris
        mat_name = doc["materials"][prim["material"]]["name"]
        if "Bark" in mat_name:
            bark_tris += tris
        else:
            leaf_tris += tris

    # Check 35-deg downhill slope burial margin across the buried bottom ring
    tan35 = math.tan(math.radians(35.0))
    bot_r = max((math.hypot(x, z) for x, y, z in all_positions if abs(y - mins[1]) <= 0.05), default=0.0)
    slope_35_margin = (-bot_r * tan35) - mins[1]

    # Verify zero node transforms on every exported glTF node
    zero_node_transforms = all(
        not any(k in node for k in ("translation", "rotation", "scale", "matrix"))
        for node in doc.get("nodes", [])
    )

    stats = dict(
        id=spec["id"],
        name=spec["name"],
        triangles=total_tris,
        bark_tris=bark_tris,
        leaf_tris=leaf_tris,
        vertices=total_verts,
        min_y=round(mins[1], 3),
        max_y=round(maxs[1], 3),
        height_above_ground_m=round(maxs[1], 3),
        total_height_m=round(maxs[1] - mins[1], 3),
        aabb_min=[round(v, 3) for v in mins],
        aabb_max=[round(v, 3) for v in maxs],
        trunk_collar_radius_m=round(collar_r, 3),
        canopy_radius_m=round(max_r, 3),
        slope_35_margin_m=round(slope_35_margin, 3),
        c0_lin=[round(c0_min, 3), round(c0_max, 3)],
        c0_srgb=[round(srgb_min, 3), round(srgb_max, 3)],
        has_c0=has_c0,
        has_c1=has_c1,
        c0_non_white=(c0_min < 0.95),
        zero_node_transforms=zero_node_transforms,
        normals_ok=f"{outward_ok}/{outward_total}",
        textures=[img["uri"] for img in doc.get("images", [])],
    )
    if not (1800 <= total_tris <= 3600):
        raise RuntimeError(f"Triangle budget failed on {path}: {total_tris} not in [1800..3600]")
    if not has_c0 or has_c1 or c0_min >= 0.95:
        raise RuntimeError(
            f"COLOR_0 check failed on {path}: has_c0={has_c0}, has_c1={has_c1}, c0_min={c0_min:.3f}"
        )
    if srgb_min < 0.555:
        raise RuntimeError(f"COLOR_0 sRGB too dark on {path}: srgb_min={srgb_min:.3f}")
    if not zero_node_transforms:
        raise RuntimeError(f"Unexpected node transform on {path}: {doc.get('nodes')}")
    if outward_ok != outward_total:
        raise RuntimeError(f"Normal winding mismatch on {path}: {outward_ok}/{outward_total}")
    if slope_35_margin <= 0.0:
        raise RuntimeError(f"35-deg slope burial failed on {path}: margin={slope_35_margin:.3f}m")
    return stats


def export_redwood(obj: bpy.types.Object, spec: dict) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{spec['id']}.gltf")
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
        raise RuntimeError(f"glTF export failed for {spec['id']}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        name_l = (img.get("name", "") + " " + old).lower()
        if "dead" in name_l:
            tex_name = DEAD_BARK_TEX_NAME
        elif "bark" in name_l:
            tex_name = BARK_TEX_NAME
        else:
            tex_name = FOLIAGE_TEX_NAME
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

    return inspect_gltf(path, spec)


# ---------------------------------------------------------------------------
# Preview Gate Renders (lineup + hero detail + 35-deg slope & Z=0 roots check)
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return mat


def _clear_preview_extras() -> None:
    for ob in list(bpy.data.objects):
        if ob.name.startswith("_prev_"):
            bpy.data.objects.remove(ob, do_unlink=True)


def _setup_preview_scene(
    out_path: str,
    res_x: int,
    res_y: int,
    force_cycles: bool = False,
) -> bpy.types.Scene:
    scene = bpy.context.scene
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"

    engines = ("CYCLES",) if force_cycles else ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "CYCLES")
    for eng in engines:
        try:
            scene.render.engine = eng
            break
        except TypeError:
            continue
    if scene.render.engine == "CYCLES":
        scene.cycles.device = "CPU"
        scene.cycles.samples = 28
        scene.cycles.use_denoising = True

    world = scene.world or bpy.data.worlds.new("RedwoodPreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.56, 0.72, 0.86, 1.0)
        bg.inputs[1].default_value = 0.75
    return scene


def render_previews(trees: list[bpy.types.Object]) -> list[str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for t in trees:
        t.hide_render = True

    ground_mat = _make_flat_mat("_prev_ground_mat", (0.34, 0.45, 0.24, 1.0))
    cyclist_mat = _make_flat_mat("_prev_cyclist_mat", (0.98, 0.36, 0.05, 1.0))  # bright orange 1.8m
    pine_ref_mat = _make_flat_mat("_prev_pine_ref_mat", (0.86, 0.88, 0.82, 1.0))  # pale 10m post
    written: list[str] = []

    def _render_lineup(
        subset: list[bpy.types.Object],
        out_name: str,
        spacing: float = 19.0,
        res_x: int = 1600,
        res_y: int = 920,
        cam_dist: float = 116.0,
        cam_lens: float = 35.0,
    ) -> str:
        _clear_preview_extras()
        bpy.ops.mesh.primitive_plane_add(size=600.0, location=(0.0, 0.0, 0.0))
        ground = bpy.context.active_object
        ground.name = "_prev_ground"
        ground.data.materials.append(ground_mat)

        x0 = -spacing * (len(subset) - 1) * 0.5 + 3.0
        for idx, src in enumerate(subset):
            dup = src.copy()
            dup.data = src.data
            dup.name = f"_prev_redwood_{idx}"
            dup.location = (x0 + idx * spacing, 0.0, 0.0)
            dup.hide_render = False
            bpy.context.collection.objects.link(dup)

        ref_x_base = x0 - 10.5
        bpy.ops.mesh.primitive_cylinder_add(radius=0.35, depth=1.8, location=(ref_x_base, -2.0, 0.9))
        cyc = bpy.context.active_object
        cyc.name = "_prev_cyclist_1p8m"
        cyc.data.materials.append(cyclist_mat)

        bpy.ops.mesh.primitive_cylinder_add(radius=0.32, depth=10.0, location=(ref_x_base - 3.2, -1.0, 5.0))
        post = bpy.context.active_object
        post.name = "_prev_pine_10m"
        post.data.materials.append(pine_ref_mat)

        bpy.ops.object.light_add(type="SUN")
        sun = bpy.context.active_object
        sun.name = "_prev_sun"
        sun.data.energy = 3.2
        sun.data.color = (1.0, 0.95, 0.86)
        sun.rotation_euler = (math.radians(52.0), math.radians(12.0), math.radians(-35.0))

        bpy.ops.object.camera_add()
        cam = bpy.context.active_object
        cam.name = "_prev_cam"
        cam.data.type = "PERSP"
        cam.data.lens = cam_lens
        cam.data.clip_end = 800.0
        target = Vector((-1.5, 0.0, 19.5))
        cam.location = Vector((-1.5, -cam_dist, 22.0))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()

        out_path = os.path.join(PREVIEW_DIR, out_name)
        scene = _setup_preview_scene(out_path, res_x, res_y)
        scene.camera = cam
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)
        print(f"wrote {out_path} (engine={scene.render.engine})")
        return out_path

    def _render_detail(
        pair_specs: tuple[tuple[float, float, float, int], tuple[float, float, float, int]],
        out_name: str,
        target_z: float = 21.0,
        cam_loc: tuple[float, float, float] = (-14.5, -76.5, 11.5),
    ) -> str:
        _clear_preview_extras()
        bpy.ops.mesh.primitive_plane_add(size=320.0, location=(0.0, 0.0, 0.0))
        ground = bpy.context.active_object
        ground.name = "_prev_ground"
        ground.data.materials.append(ground_mat)

        for pos_x, pos_y, rot_z, src_idx in pair_specs:
            dup = trees[src_idx].copy()
            dup.data = trees[src_idx].data
            dup.name = f"_prev_detail_{src_idx}"
            dup.location = (pos_x, pos_y, 0.0)
            dup.rotation_euler = (0.0, 0.0, rot_z)
            dup.hide_render = False
            bpy.context.collection.objects.link(dup)

        # 1.8 m cyclist marker right between the two cathedral root collars for heroic scale
        bpy.ops.mesh.primitive_cylinder_add(radius=0.30, depth=1.8, location=(0.2, -3.5, 0.9))
        cyc = bpy.context.active_object
        cyc.name = "_prev_cyclist_detail"
        cyc.data.materials.append(cyclist_mat)

        bpy.ops.object.light_add(type="SUN")
        sun = bpy.context.active_object
        sun.name = "_prev_sun"
        sun.data.energy = 3.3
        sun.data.color = (1.0, 0.94, 0.85)
        sun.rotation_euler = (math.radians(48.0), math.radians(10.0), math.radians(-46.0))

        bpy.ops.object.camera_add()
        cam = bpy.context.active_object
        cam.name = "_prev_cam"
        cam.data.type = "PERSP"
        cam.data.lens = 42.0
        cam.data.clip_end = 500.0
        target = Vector((-0.2, 0.0, target_z))
        cam.location = Vector(cam_loc)
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()

        detail_path = os.path.join(PREVIEW_DIR, out_name)
        scene = _setup_preview_scene(detail_path, 1440, 1080)
        scene.camera = cam
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)
        print(f"wrote {detail_path} (engine={scene.render.engine})")
        return detail_path

    def _render_roots(subset: list[bpy.types.Object], out_name: str) -> str:
        _clear_preview_extras()
        glass_mat = bpy.data.materials.new(name="_prev_datum_mat")
        gnodes = glass_mat.node_tree.nodes
        glinks = glass_mat.node_tree.links
        gnodes.clear()
        gout = gnodes.new(type="ShaderNodeOutputMaterial")
        gmix = gnodes.new(type="ShaderNodeMixShader")
        gmix.inputs["Fac"].default_value = 0.42
        gtrans = gnodes.new(type="ShaderNodeBsdfTransparent")
        gdiff = gnodes.new(type="ShaderNodeBsdfDiffuse")
        gdiff.inputs["Color"].default_value = (0.34, 0.45, 0.24, 1.0)
        glinks.new(gtrans.outputs["BSDF"], gmix.inputs[1])
        glinks.new(gdiff.outputs["BSDF"], gmix.inputs[2])
        glinks.new(gmix.outputs["Shader"], gout.inputs["Surface"])
        if hasattr(glass_mat, "surface_render_method"):
            glass_mat.surface_render_method = "BLENDED"

        # Left half: steep 35-deg alpine hillside slope with all 4 redwoods in subset
        slope_ang = math.radians(35.0)
        slope_cx, slope_cz = -25.0, -1.5
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(slope_cx, 0.0, slope_cz))
        slope = bpy.context.active_object
        slope.name = "_prev_slope_35deg"
        slope.scale = (70.0, 24.0, 1.0)
        slope.rotation_euler = (0.0, slope_ang, 0.0)
        slope.data.materials.append(ground_mat)

        for pos_x, local_idx in ((-43.0, 3), (-31.0, 2), (-19.0, 1), (-7.0, 0)):
            slope_z = slope_cz - (pos_x - slope_cx) * math.tan(slope_ang)
            dup = subset[local_idx].copy()
            dup.data = subset[local_idx].data
            dup.name = f"_prev_slope_rw_{local_idx}"
            dup.location = (pos_x, 0.0, slope_z)
            dup.hide_render = False
            bpy.context.collection.objects.link(dup)

        # Right half: translucent Z = 0 datum sheet showing all 4 buried fluted buttress collars
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(28.5, 0.0, 0.0))
        datum = bpy.context.active_object
        datum.name = "_prev_datum_z0"
        datum.scale = (52.0, 24.0, 1.0)
        datum.data.materials.append(glass_mat)

        for pos_x, local_idx in ((10.5, 0), (22.5, 1), (34.5, 2), (46.5, 3)):
            dup = subset[local_idx].copy()
            dup.data = subset[local_idx].data
            dup.name = f"_prev_xray_rw_{local_idx}"
            dup.location = (pos_x, 0.0, 0.0)
            dup.hide_render = False
            bpy.context.collection.objects.link(dup)

        bpy.ops.object.light_add(type="SUN")
        sun = bpy.context.active_object
        sun.name = "_prev_sun"
        sun.data.energy = 3.2
        sun.data.color = (1.0, 0.95, 0.86)
        sun.rotation_euler = (math.radians(52.0), math.radians(10.0), math.radians(-28.0))

        bpy.ops.object.camera_add()
        cam = bpy.context.active_object
        cam.name = "_prev_cam"
        cam.data.type = "PERSP"
        cam.data.lens = 38.0
        cam.data.clip_end = 600.0
        target = Vector((1.5, 0.0, 2.5))
        cam.location = Vector((1.5, -114.0, 10.5))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()

        roots_path = os.path.join(PREVIEW_DIR, out_name)
        scene = _setup_preview_scene(roots_path, 1800, 900, force_cycles=True)
        scene.camera = cam
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)
        print(f"wrote {roots_path} (engine={scene.render.engine})")
        return roots_path

    # -----------------------------------------------------------------------
    # 1) Lineup sheets: full 8-tree panorama + focused 5..8 new variants on Z = 0
    # -----------------------------------------------------------------------
    if len(trees) >= 8:
        written.append(
            _render_lineup(
                trees[:8],
                "pp_redwoods_lineup.png",
                spacing=18.5,
                res_x=2400,
                res_y=920,
                cam_dist=152.0,
                cam_lens=32.0,
            )
        )
        written.append(
            _render_lineup(
                trees[4:8],
                "pp_redwoods_new_lineup.png",
                spacing=20.0,
                res_x=1600,
                res_y=920,
                cam_dist=116.0,
                cam_lens=35.0,
            )
        )
    else:
        written.append(_render_lineup(trees[:4], "pp_redwoods_lineup.png", spacing=19.0))

    # -----------------------------------------------------------------------
    # 2) Hero three-quarter detail renders (2 & 3 original + 7 & 8 new)
    # -----------------------------------------------------------------------
    written.append(
        _render_detail(
            ((-8.6, 0.5, 0.34, 1), (8.6, -0.8, -0.22, 2)),
            "pp_redwoods_detail.png",
            target_z=21.0,
            cam_loc=(-14.5, -76.5, 11.5),
        )
    )
    if len(trees) >= 8:
        written.append(
            _render_detail(
                ((-8.8, 0.6, 0.24, 6), (8.4, -0.6, -0.26, 7)),
                "pp_redwoods_new_detail.png",
                target_z=17.5,
                cam_loc=(-12.0, -68.0, 10.5),
            )
        )

    # -----------------------------------------------------------------------
    # 3) 35-deg steep test slope + translucent Z = 0 datum buried-roots checks
    # -----------------------------------------------------------------------
    written.append(_render_roots(trees[:4], "pp_redwoods_roots.png"))
    if len(trees) >= 8:
        written.append(_render_roots(trees[4:8], "pp_redwoods_new_roots.png"))

    _clear_preview_extras()
    for t in trees:
        t.hide_render = False
    return written


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    do_export = "--export" in argv
    tex_dir = TEX_DIR if do_export else SCRATCH_TEX_DIR

    clear_scene()
    bark_path = generate_bark_texture(tex_dir)
    foliage_path = generate_foliage_texture(tex_dir)
    dead_bark_path = generate_dead_bark_texture(tex_dir)
    bark_mat, foliage_mat, dead_bark_mat = make_materials(bark_path, foliage_path, dead_bark_path)

    trees: list[bpy.types.Object] = []
    for spec in VARIANTS:
        obj = build_redwood(spec, bark_mat, foliage_mat, dead_bark_mat)
        trees.append(obj)

    if do_export:
        print("\n=== Exported Redwood glTF Manifest Stats ===")
        header = (
            f"{'ID':<14} {'Tris':>5} {'Bark':>5} {'Leaf':>5} "
            f"{'min_y':>7} {'max_y':>7} {'tot_h':>7} "
            f"{'col_r':>6} {'can_r':>6} {'35deg':>6} {'COLOR_0_sRGB':>14} {'Normals':>10}"
        )
        print(header)
        print("-" * len(header))
        for spec, obj in zip(VARIANTS, trees):
            st = export_redwood(obj, spec)
            print(
                f"{st['id']:<14} {st['triangles']:>5} {st['bark_tris']:>5} {st['leaf_tris']:>5} "
                f"{st['min_y']:>7.3f} {st['max_y']:>7.3f} {st['total_height_m']:>7.3f} "
                f"{st['trunk_collar_radius_m']:>6.3f} {st['canopy_radius_m']:>6.3f} "
                f"{st['slope_35_margin_m']:>+6.3f} {str(st['c0_srgb']):>14} {st['normals_ok']:>10}"
            )
            print(
                f"  aabb_min={st['aabb_min']} aabb_max={st['aabb_max']} "
                f"c0_lin={st['c0_lin']} non_white={st['c0_non_white']} "
                f"has_c0={st['has_c0']} has_c1={st['has_c1']} "
                f"zero_xform={st['zero_node_transforms']} textures={st['textures']}"
            )

    render_previews(trees)


if __name__ == "__main__":
    main()
