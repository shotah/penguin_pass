# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized travel-poster Gravel Road texture pair (road_gravel).

Authored for Penguin Pass full-width Strade Bianche / alpine crushed-limestone
gravel roads and country gravel lanes (tile_m = 3.5 m).

Outputs:
- godot/assets/penguin-pass/textures/road_gravel.png         (1024x1024 sRGB albedo)
- godot/assets/penguin-pass/textures/road_gravel_normal.png  (1024x1024 linear OpenGL normal)
- tools/models/previews/pp_road_gravel.png                   (EEVEE 2x2 seam + 9m road deck preview)

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_road_gravel.py"
"""

from __future__ import annotations

import math
import os
import struct
import sys
import zlib

import bmesh
import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

TEX_SIZE = 1024
TILE_M = 3.5

ALBEDO_PATH = os.path.join(TEX_DIR, "road_gravel.png")
NORMAL_PATH = os.path.join(TEX_DIR, "road_gravel_normal.png")
PREVIEW_PATH = os.path.join(PREVIEW_DIR, "pp_road_gravel.png")


# ---------------------------------------------------------------------------
# Pure-Python deterministic PNG writer (bit-exact sRGB and linear RGB8)
# ---------------------------------------------------------------------------


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type)
    crc = zlib.crc32(data, crc) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def write_rgb8_png(path: str, rgb_u8: np.ndarray, *, srgb: bool) -> None:
    """Atomically write an HxWx3 uint8 array as an RGB PNG (row 0 = top)."""
    assert rgb_u8.ndim == 3 and rgb_u8.shape[2] == 3 and rgb_u8.dtype == np.uint8
    h, w, _ = rgb_u8.shape
    os.makedirs(os.path.dirname(path), exist_ok=True)

    raw = np.empty((h, w * 3 + 1), dtype=np.uint8)
    raw[:, 0] = 0
    raw[:, 1:] = rgb_u8.reshape(h, w * 3)
    compressed = zlib.compress(raw.tobytes(), level=6)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    parts = [b"\x89PNG\r\n\x1a\n", _png_chunk(b"IHDR", ihdr)]
    if srgb:
        parts.append(_png_chunk(b"sRGB", b"\x00"))
    parts.append(_png_chunk(b"IDAT", compressed))
    parts.append(_png_chunk(b"IEND", b""))

    tmp_path = path + ".tmp.png"
    with open(tmp_path, "wb") as f:
        f.write(b"".join(parts))
    os.replace(tmp_path, path)


def read_blender_image_rgb8(path: str) -> np.ndarray:
    """Read a rendered PNG back as top-down HxWx3 uint8 sRGB via Blender."""
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size[0], img.size[1]
    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    bpy.data.images.remove(img)
    rgba = buf.reshape(h, w, 4)
    rgb = np.clip(rgba[::-1, :, :3], 0.0, 1.0)
    return np.rint(rgb * 255.0).astype(np.uint8)


# ---------------------------------------------------------------------------
# Color helpers & strictly periodic procedural fields
# ---------------------------------------------------------------------------


def hex_rgb(code: str) -> np.ndarray:
    code = code.lstrip("#")
    return np.array(
        [int(code[0:2], 16), int(code[2:4], 16), int(code[4:6], 16)],
        dtype=np.float32,
    ) / 255.0


def srgb_luminance(rgb: np.ndarray) -> np.ndarray:
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def periodic_value_noise(n: int, fx: int, fy: int, seed: int) -> np.ndarray:
    """Strictly periodic smoothstep value noise on [0, n)^2."""
    rng = np.random.default_rng(seed)
    grid = rng.random((fy, fx), dtype=np.float32)

    u = np.linspace(0.0, float(fx), n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, float(fy), n, endpoint=False, dtype=np.float32)

    x0 = np.floor(u).astype(np.int32) % fx
    y0 = np.floor(v).astype(np.int32) % fy
    x1 = (x0 + 1) % fx
    y1 = (y0 + 1) % fy

    tx = u - np.floor(u)
    ty = v - np.floor(v)
    sx = (tx * tx * (3.0 - 2.0 * tx))[None, :]
    sy = (ty * ty * (3.0 - 2.0 * ty))[:, None]

    a = grid[y0[:, None], x0[None, :]]
    b = grid[y0[:, None], x1[None, :]]
    c = grid[y1[:, None], x0[None, :]]
    d = grid[y1[:, None], x1[None, :]]

    top = a * (1.0 - sx) + b * sx
    bot = c * (1.0 - sx) + d * sx
    return (top * (1.0 - sy) + bot * sy).astype(np.float32)


def periodic_fbm(
    n: int,
    fx: int,
    fy: int,
    octaves: int,
    seed: int,
    gain: float = 0.5,
) -> np.ndarray:
    """Multi-octave strictly periodic FBM in [0, 1]."""
    acc = np.zeros((n, n), dtype=np.float32)
    amp = 1.0
    norm = 0.0
    cx, cy = fx, fy
    for k in range(octaves):
        acc += amp * periodic_value_noise(n, cx, cy, seed + k * 97)
        norm += amp
        amp *= gain
        cx *= 2
        cy *= 2
    return acc / norm


def periodic_blur3(arr: np.ndarray, passes: int = 1) -> np.ndarray:
    """Strictly periodic 3x3 binomial smoothing (zero edge seam)."""
    out = arr
    for _ in range(passes):
        h = (
            np.roll(out, -1, axis=1)
            + 2.0 * out
            + np.roll(out, 1, axis=1)
        ) * 0.25
        out = (
            np.roll(h, -1, axis=0)
            + 2.0 * h
            + np.roll(h, 1, axis=0)
        ) * 0.25
    return out


def periodic_dilate3(arr: np.ndarray, passes: int = 1) -> np.ndarray:
    """Strictly periodic 3x3 max filter for cavity / crevice AO estimation."""
    out = arr
    for _ in range(passes):
        h = np.maximum(np.maximum(np.roll(out, -1, axis=1), out), np.roll(out, 1, axis=1))
        out = np.maximum(np.maximum(np.roll(h, -1, axis=0), h), np.roll(h, 1, axis=0))
    return out


# ---------------------------------------------------------------------------
# Stylized faceted crushed-limestone & alpine gravel palette + stamper
# ---------------------------------------------------------------------------

# Strade Bianche & alpine crushed-stone road palette (travel-poster matte)
PAL_LIMESTONE_SUN = hex_rgb("#C9BFAE")     # bright sunlit limestone crown
PAL_LIMESTONE_WARM = hex_rgb("#B8AD9B")    # primary warm limestone cream
PAL_LIMESTONE_MID = hex_rgb("#A89D8B")     # classic dusty limestone
PAL_OCHRE_STONE = hex_rgb("#9B8A72")       # warm gravel ochre
PAL_OCHRE_LIGHT = hex_rgb("#AA9A82")       # pale dusty ochre-limestone
PAL_GRANITE_LIGHT = hex_rgb("#828991")     # cool alpine granite chip
PAL_GRANITE_MID = hex_rgb("#6E757E")       # deeper cool slate chip
PAL_BINDER_LIGHT = hex_rgb("#A29786")      # bright compacted limestone dust
PAL_BINDER_MID = hex_rgb("#8B8071")        # mid crushed-rock binder
PAL_BINDER_DARK = hex_rgb("#645B50")       # grounded binder pocket
PAL_CREVICE_DEEP = hex_rgb("#534B42")      # deep shaded stone-to-stone crevice


def _pick_stone_palette(
    rng: np.random.Generator, tier: str
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (lit_facet_color, mid_top_color, bevel_flank_color) for a faceted stone."""
    roll = rng.random()
    if tier == "large":
        # Bold hero Strade Bianche limestone & alpine river-gravel chunks
        if roll < 0.30:
            base = PAL_LIMESTONE_SUN * rng.uniform(0.96, 1.03)
        elif roll < 0.62:
            base = PAL_LIMESTONE_WARM * rng.uniform(0.95, 1.04)
        elif roll < 0.78:
            base = PAL_OCHRE_LIGHT * rng.uniform(0.95, 1.04)
        elif roll < 0.88:
            base = PAL_OCHRE_STONE * rng.uniform(0.95, 1.04)
        elif roll < 0.95:
            base = PAL_GRANITE_LIGHT * rng.uniform(0.96, 1.03)
        else:
            base = PAL_GRANITE_MID * rng.uniform(0.96, 1.04)
    elif tier == "medium":
        if roll < 0.24:
            base = PAL_LIMESTONE_SUN * rng.uniform(0.96, 1.02)
        elif roll < 0.56:
            base = PAL_LIMESTONE_WARM * rng.uniform(0.95, 1.04)
        elif roll < 0.74:
            base = PAL_LIMESTONE_MID * rng.uniform(0.95, 1.04)
        elif roll < 0.86:
            base = PAL_OCHRE_STONE * rng.uniform(0.95, 1.04)
        elif roll < 0.94:
            base = PAL_GRANITE_LIGHT * rng.uniform(0.96, 1.03)
        else:
            base = PAL_GRANITE_MID * rng.uniform(0.96, 1.04)
    else:
        # Packed sub-gravel & small crushed aggregate chips
        if roll < 0.34:
            base = PAL_LIMESTONE_MID * rng.uniform(0.94, 1.04)
        elif roll < 0.62:
            base = PAL_LIMESTONE_WARM * rng.uniform(0.92, 1.02)
        elif roll < 0.80:
            base = PAL_OCHRE_STONE * rng.uniform(0.94, 1.04)
        elif roll < 0.92:
            base = PAL_GRANITE_LIGHT * rng.uniform(0.94, 1.02)
        else:
            base = PAL_GRANITE_MID * rng.uniform(0.95, 1.03)

    # Restrained neutral-warm/cool jitter (keeps palette cohesive, zero stray neon blues)
    warmth = rng.uniform(-0.015, 0.015)
    tint = np.array([1.0 + warmth, 1.0 + warmth * 0.3, 1.0 - warmth], dtype=np.float32)
    top_col = np.clip(base * tint, 0.0, 1.0)

    # Exaggerated travel-poster cleavage facet contrast:
    # sunlit upper plane catches warm daylight; shaded bevel drops into cool taupe/slate.
    lit_col = np.clip(top_col * np.array([1.08, 1.07, 1.04], dtype=np.float32), 0.0, 1.0)
    flank_col = np.clip(top_col * np.array([0.70, 0.69, 0.71], dtype=np.float32), 0.0, 1.0)
    return lit_col, top_col, flank_col


def _stamp_stone_layer(
    n: int,
    height: np.ndarray,
    albedo: np.ndarray,
    stone_mask: np.ndarray,
    stone_id: np.ndarray,
    next_id: int,
    grid_x: int,
    grid_y: int,
    r_min: float,
    r_max: float,
    h_min: float,
    h_max: float,
    elong_min: float,
    elong_max: float,
    tier: str,
    density: float,
    seed: int,
) -> tuple[int, int]:
    """Stamp a stratified, strictly toroidal layer of faceted angular gravel stones."""
    rng = np.random.default_rng(seed)
    cell_w = n / float(grid_x)
    cell_h = n / float(grid_y)

    cells = [(gx, gy) for gy in range(grid_y) for gx in range(grid_x)]
    rng.shuffle(cells)

    count = 0
    for gx, gy in cells:
        if rng.random() > density:
            continue

        cx = (gx + rng.uniform(0.08, 0.92)) * cell_w
        cy = (gy + rng.uniform(0.08, 0.92)) * cell_h

        r_base = rng.uniform(r_min, r_max)
        elong = rng.uniform(elong_min, elong_max)
        # Subtle longitudinal grading alignment (along V / y) mixed with natural scatter
        if rng.random() < 0.50:
            angle = math.pi * 0.5 + rng.uniform(-0.78, 0.78)
        else:
            angle = rng.uniform(0.0, math.tau)

        ca, sa = math.cos(angle), math.sin(angle)
        n_sides = int(rng.integers(5, 8))  # crisp 5-to-7-sided angular crushed stone

        base_angles = np.linspace(0.0, math.tau, n_sides, endpoint=False, dtype=np.float32)
        jitter = rng.uniform(-0.26, 0.26, size=n_sides).astype(np.float32) * (math.tau / n_sides)
        side_ang = base_angles + jitter
        side_nx = np.cos(side_ang)
        side_ny = np.sin(side_ang)
        side_d = rng.uniform(0.76, 1.06, size=n_sides).astype(np.float32)

        r_outer = r_base * elong * 1.15 + 2.0
        half_px = int(math.ceil(r_outer))

        cx_i = int(round(cx))
        cy_i = int(round(cy))

        xs_rel = np.arange(-half_px, half_px + 1, dtype=np.float32) + (cx_i - cx)
        ys_rel = np.arange(-half_px, half_px + 1, dtype=np.float32) + (cy_i - cy)
        dx, dy = np.meshgrid(xs_rel, ys_rel)

        lx = (dx * ca + dy * sa) / (r_base * elong)
        ly = (-dx * sa + dy * ca) / r_base

        proj = (
            lx[..., None] * side_nx[None, None, :]
            + ly[..., None] * side_ny[None, None, :]
        ) / side_d[None, None, :]
        d_poly = np.max(proj, axis=-1)

        inside = d_poly < 1.02
        if not np.any(inside):
            continue

        ix = (np.arange(cx_i - half_px, cx_i + half_px + 1) % n).astype(np.int32)
        iy = (np.arange(cy_i - half_px, cy_i + half_px + 1) % n).astype(np.int32)
        patch_y = iy[:, None]
        patch_x = ix[None, :]

        cur_h = height[patch_y, patch_x]
        cur_rgb = albedo[patch_y, patch_x]
        cur_id = stone_id[patch_y, patch_x]

        # Seat stone relative to local compacted binder floor (keeps natural overlap)
        base_bed = float(np.percentile(cur_h, 25))
        stone_top = base_bed + rng.uniform(h_min, h_max)

        # Crisp beveled polygon profile: flat-faceted crown + clean chamfered flanks
        bevel_edge = rng.uniform(0.62, 0.78)
        bevel_t = np.clip((1.02 - d_poly) / (1.02 - bevel_edge), 0.0, 1.0)
        bevel_h = np.minimum(1.0, bevel_t * 1.06)
        bevel_h = bevel_h * bevel_h * (3.0 - 2.0 * bevel_h)

        # 2-3 angular cleavage facets across the stone crown
        ridge_ang = rng.uniform(0.0, math.tau)
        rx = lx * math.cos(ridge_ang) + ly * math.sin(ridge_ang)
        ry = -lx * math.sin(ridge_ang) + ly * math.cos(ridge_ang)
        ridge_off = rng.uniform(-0.22, 0.22)
        facet_slope = rng.uniform(0.11, 0.19)

        f1 = 1.0 - facet_slope * np.abs(rx - ridge_off) - 0.05 * ry
        f2 = 1.0 - 0.10 * np.maximum(0.0, -(rx - ridge_off)) - 0.11 * np.abs(ry + 0.14)
        crown_profile = np.clip(np.minimum(f1, f2), 0.78, 1.04)

        cand_h = base_bed + (stone_top - base_bed) * bevel_h * crown_profile

        # Smooth sub-pixel anti-alias edge at polygon border
        edge_alpha = np.clip((1.02 - d_poly) / 0.11, 0.0, 1.0)
        win = (cand_h > cur_h) & (edge_alpha > 0.01)
        if not np.any(win):
            continue

        lit_col, top_col, side_col = _pick_stone_palette(rng, tier)

        # Crisp graphic two-tone cleavage facet across crown
        sun_dot = (
            -(rx - ridge_off) * math.cos(ridge_ang - 0.68)
            - ry * math.sin(ridge_ang - 0.68)
        )
        facet_t = np.clip(0.5 + sun_dot * 2.8, 0.0, 1.0)
        facet_t = facet_t * facet_t * (3.0 - 2.0 * facet_t)
        crown_col = (
            top_col[None, None, :] * (1.0 - facet_t[..., None])
            + lit_col[None, None, :] * facet_t[..., None]
        )

        # Shaded beveled perimeter flanks for crisp travel-poster edge grammar
        flank_mask = np.clip((d_poly - bevel_edge) / (1.02 - bevel_edge), 0.0, 1.0)
        perim_dir = np.clip((-dx * 0.60 - dy * 0.80) / (r_base + 1e-4) * 0.5 + 0.5, 0.0, 1.0)
        flank_col = side_col[None, None, :] * (0.84 + 0.28 * perim_dir[..., None])
        stone_rgb = (
            crown_col * (1.0 - flank_mask[..., None] * 0.88)
            + flank_col * (flank_mask[..., None] * 0.88)
        )

        # Subtle crisp highlight along sunlit bevel shoulder
        crest = np.clip(1.0 - np.abs(d_poly - bevel_edge) / 0.14, 0.0, 1.0) * perim_dir
        stone_rgb = np.clip(stone_rgb + crest[..., None] * 0.048, 0.0, 1.0)

        blend = np.where(win, edge_alpha, 0.0).astype(np.float32)
        cur_rgb = cur_rgb * (1.0 - blend[..., None]) + stone_rgb * blend[..., None]
        cur_h = np.where(win, cur_h * (1.0 - blend) + cand_h * blend, cur_h)
        cur_id = np.where(win & (edge_alpha > 0.5), next_id, cur_id)

        height[patch_y, patch_x] = cur_h
        albedo[patch_y, patch_x] = cur_rgb
        stone_id[patch_y, patch_x] = cur_id
        stone_mask[patch_y, patch_x] = np.maximum(stone_mask[patch_y, patch_x], blend)

        next_id += 1
        count += 1

    return count, next_id


def build_gravel_maps() -> tuple[np.ndarray, np.ndarray, dict[str, float]]:
    """Generate seamless 1024x1024 gravel albedo (sRGB float) and OpenGL normal (uint8)."""
    n = TEX_SIZE

    # ------------------------------------------------------------------
    # 1. Compacted warm-dusty limestone binder bed + soft longitudinal sweep
    # ------------------------------------------------------------------
    # U (axis 1, X) is across the road; V (axis 0, Y) is along the road.
    # Restrained, balanced zero-mean longitudinal grading ripples so the 2x2 repeat
    # has zero repeating vertical blotches while reading as graded country gravel.
    rake_fine = periodic_fbm(n, fx=22, fy=5, octaves=3, seed=103, gain=0.46)
    rake_med = periodic_fbm(n, fx=10, fy=3, octaves=2, seed=149, gain=0.48)
    macro_bed = periodic_fbm(n, fx=6, fy=6, octaves=3, seed=181, gain=0.50)
    ochre_drift = periodic_fbm(n, fx=6, fy=4, octaves=3, seed=223, gain=0.50)
    bed_crumble = periodic_fbm(n, fx=40, fy=40, octaves=2, seed=263, gain=0.45)

    rake_c = rake_fine - float(rake_fine.mean())
    med_c = rake_med - float(rake_med.mean())
    macro_c = macro_bed - float(macro_bed.mean())
    crumble_c = bed_crumble - float(bed_crumble.mean())

    height = (
        0.28
        + 0.042 * rake_c
        + 0.032 * med_c
        + 0.024 * macro_c
        + 0.036 * crumble_c
    ).astype(np.float32)

    # Warm dusty limestone binder base (balanced macro so 2x2 has zero repeating blotches)
    t_bed = np.clip(0.55 + 0.32 * macro_c + 0.55 * rake_c + 0.48 * crumble_c, 0.0, 1.0)
    albedo = np.where(
        t_bed[..., None] < 0.5,
        PAL_BINDER_DARK[None, None, :]
        + (PAL_BINDER_MID - PAL_BINDER_DARK)[None, None, :] * (t_bed[..., None] * 2.0),
        PAL_BINDER_MID[None, None, :]
        + (PAL_BINDER_LIGHT - PAL_BINDER_MID)[None, None, :] * ((t_bed[..., None] - 0.5) * 2.0),
    ).astype(np.float32)

    drift_w = np.clip((ochre_drift - 0.46) * 0.28, 0.0, 0.14).astype(np.float32)
    albedo = albedo * (1.0 - drift_w[..., None]) + PAL_OCHRE_STONE[None, None, :] * drift_w[..., None]
    albedo = np.clip(albedo + (rake_c * 0.055 + med_c * 0.022)[..., None], 0.0, 1.0)

    stone_mask = np.zeros((n, n), dtype=np.float32)
    stone_id = np.zeros((n, n), dtype=np.int32)
    next_id = 1

    # ------------------------------------------------------------------
    # 2. Dense 4-tier faceted crushed-limestone & alpine gravel packing
    # ------------------------------------------------------------------
    # Physical scale: 1024 px = 3.5 m => 1 cm = 2.93 px.
    # Tier 1: Packed sub-gravel / coarse crushed aggregate bed (1.5 - 2.4 cm -> r 3.3 - 5.0 px)
    c_bed, next_id = _stamp_stone_layer(
        n, height, albedo, stone_mask, stone_id, next_id,
        grid_x=58, grid_y=58,
        r_min=3.3, r_max=5.0,
        h_min=0.07, h_max=0.14,
        elong_min=1.06, elong_max=1.38,
        tier="small", density=0.92, seed=311,
    )

    # Tier 2: Dense small crushed gravel stones (2.0 - 3.6 cm -> r 4.4 - 7.0 px)
    c_small, next_id = _stamp_stone_layer(
        n, height, albedo, stone_mask, stone_id, next_id,
        grid_x=42, grid_y=42,
        r_min=4.5, r_max=7.2,
        h_min=0.14, h_max=0.24,
        elong_min=1.08, elong_max=1.42,
        tier="medium", density=0.90, seed=419,
    )

    # Tier 3: Medium crushed limestone & granite stones (3.6 - 6.0 cm -> r 7.0 - 11.2 px)
    c_med, next_id = _stamp_stone_layer(
        n, height, albedo, stone_mask, stone_id, next_id,
        grid_x=27, grid_y=27,
        r_min=7.0, r_max=11.2,
        h_min=0.22, h_max=0.35,
        elong_min=1.10, elong_max=1.46,
        tier="medium", density=0.84, seed=547,
    )

    # Tier 4: Bold chunky hero alpine gravel stones (5.8 - 9.5 cm -> r 10.5 - 16.5 px)
    c_large, next_id = _stamp_stone_layer(
        n, height, albedo, stone_mask, stone_id, next_id,
        grid_x=16, grid_y=16,
        r_min=10.5, r_max=16.5,
        h_min=0.31, h_max=0.47,
        elong_min=1.10, elong_max=1.45,
        tier="large", density=0.78, seed=673,
    )

    print(
        f"stamped gravel stones: bed={c_bed}, small={c_small}, med={c_med}, large={c_large} "
        f"(total={c_bed + c_small + c_med + c_large}, coverage={stone_mask.mean()*100:.1f}%)"
    )

    # ------------------------------------------------------------------
    # 3. Unified heightfield cavity / crevice AO + stone-seam contact shadows
    # ------------------------------------------------------------------
    # Darken pockets & valleys between proud stones toward #534B42 / #645B50
    # WITHOUT ever cutting a ring across the top of a taller stone!
    local_peak = periodic_dilate3(height, passes=4)
    local_avg = periodic_blur3(height, passes=6)

    # Cavity depth: positive in valleys between taller stones, ~0 on proud stone crowns
    cavity = np.clip((local_peak - height) * 2.1, 0.0, 1.0)
    valley = np.clip((local_avg - height) * 3.0, 0.0, 1.0)
    # Stone-to-stone boundary contact crease (1-2 px crisp mortar-like separation)
    id_diff = (
        (stone_id != np.roll(stone_id, 1, axis=0))
        | (stone_id != np.roll(stone_id, -1, axis=0))
        | (stone_id != np.roll(stone_id, 1, axis=1))
        | (stone_id != np.roll(stone_id, -1, axis=1))
    ).astype(np.float32)
    # Only darken the LOWER side of a stone-to-stone boundary (contact occlusion!)
    lower_edge = np.clip((local_peak - height) * 3.4, 0.0, 1.0) * periodic_blur3(id_diff, passes=1)

    crevice_ao = np.clip(0.62 * cavity + 0.38 * valley + 0.48 * lower_edge, 0.0, 0.92)
    # Grounded pockets blend smoothly toward deep warm-taupe/slate #534B42
    crev_col = np.where(
        crevice_ao[..., None] > 0.38,
        PAL_CREVICE_DEEP[None, None, :],
        PAL_BINDER_DARK[None, None, :],
    )
    ao_mix = (crevice_ao * 0.74)[..., None]
    albedo = albedo * (1.0 - ao_mix) + crev_col * ao_mix

    # Subtle dusty limestone warmth in exposed low binder pockets (keeps Strade Bianche feel)
    dust_field = periodic_fbm(n, fx=9, fy=5, octaves=2, seed=769, gain=0.5)
    exposed_binder = (1.0 - stone_mask) * (0.14 + 0.14 * dust_field)
    albedo = (
        albedo * (1.0 - exposed_binder[..., None])
        + PAL_BINDER_LIGHT[None, None, :] * exposed_binder[..., None]
    )

    # Gentle warm lift on the very highest sunlit stone facets (heroic travel-poster contrast)
    proud = np.clip((height - local_avg) * 3.2, 0.0, 1.0)
    albedo = np.clip(albedo * (1.0 + proud[..., None] * 0.085), 0.0, 1.0)

    # Enforce travel-poster matte sRGB luminance strictly inside [0.22, 0.82]
    luma = srgb_luminance(albedo)
    min_target, max_target = 0.22, 0.82
    low_fix = np.where(luma < min_target, min_target / np.maximum(luma, 1e-4), 1.0)
    high_fix = np.where(luma > max_target, max_target / np.maximum(luma, 1e-4), 1.0)
    albedo = np.clip(albedo * (low_fix * high_fix)[..., None], 0.0, 1.0)

    luma_final = srgb_luminance(albedo)
    stats = {
        "luma_min": float(luma_final.min()),
        "luma_max": float(luma_final.max()),
        "luma_mean": float(luma_final.mean()),
        "luma_p05": float(np.percentile(luma_final, 5)),
        "luma_p95": float(np.percentile(luma_final, 95)),
    }

    # ------------------------------------------------------------------
    # 4. Strictly periodic OpenGL tangent-space Normal Map
    # ------------------------------------------------------------------
    # Slightly recess narrow stone-to-stone seams in height before normal derivation
    # so adjacent stones have crisp tactile bevel breaks without 1-px static shimmer.
    h_nrm = height - 0.022 * lower_edge
    h_smooth = periodic_blur3(h_nrm, passes=1)
    h_macro = periodic_blur3(h_nrm, passes=6)

    # OpenGL convention: +X = right (+U), +Y = up (+V, row index -1 in top-down PNG), +Z = out
    dh_du = (np.roll(h_smooth, -1, axis=1) - np.roll(h_smooth, 1, axis=1)) * 0.5
    dh_dv = (np.roll(h_smooth, 1, axis=0) - np.roll(h_smooth, -1, axis=0)) * 0.5

    dh_du_m = (np.roll(h_macro, -1, axis=1) - np.roll(h_macro, 1, axis=1)) * 0.5
    dh_dv_m = (np.roll(h_macro, 1, axis=0) - np.roll(h_macro, -1, axis=0)) * 0.5

    strength_detail = 4.8
    strength_macro = 2.4
    nx = -(dh_du * strength_detail + dh_du_m * strength_macro)
    ny = -(dh_dv * strength_detail + dh_dv_m * strength_macro)
    nz = np.ones_like(nx, dtype=np.float32)

    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len

    normal_u8 = np.empty((n, n, 3), dtype=np.uint8)
    normal_u8[..., 0] = np.clip(np.rint(nx * 127.0 + 128.0), 0, 255).astype(np.uint8)
    normal_u8[..., 1] = np.clip(np.rint(ny * 127.0 + 128.0), 0, 255).astype(np.uint8)
    normal_u8[..., 2] = np.clip(np.rint(nz * 127.5 + 127.5), 128, 255).astype(np.uint8)

    return albedo, normal_u8, stats


# ---------------------------------------------------------------------------
# Blender 5.3 EEVEE preview scene (2x2 seam check + 9 m rider's-eye road deck)
# ---------------------------------------------------------------------------


def _clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for block_list in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras):
        for item in list(block_list):
            if item.users == 0:
                block_list.remove(item)


def _set_bsdf_matte(bsdf: bpy.types.Node, roughness: float = 0.95) -> None:
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    elif "Specular" in bsdf.inputs:
        bsdf.inputs["Specular"].default_value = 0.0


def _make_gravel_tile_mat(
    albedo_img: bpy.types.Image, normal_img: bpy.types.Image
) -> bpy.types.Material:
    """Pure 2x2 gravel material with matte alpine daylight shading (roughness=0.95)."""
    mat = bpy.data.materials.new("Gravel_2x2")
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    _set_bsdf_matte(bsdf, roughness=0.95)

    uv = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (2.0, 2.0, 1.0)

    tex_alb = nodes.new("ShaderNodeTexImage")
    tex_alb.image = albedo_img
    tex_alb.extension = "REPEAT"

    tex_nrm = nodes.new("ShaderNodeTexImage")
    tex_nrm.image = normal_img
    tex_nrm.extension = "REPEAT"

    nrm_map = nodes.new("ShaderNodeNormalMap")
    nrm_map.space = "TANGENT"
    nrm_map.inputs["Strength"].default_value = 0.85

    links.new(uv.outputs["UV"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], tex_alb.inputs["Vector"])
    links.new(mapping.outputs["Vector"], tex_nrm.inputs["Vector"])
    links.new(tex_alb.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(tex_nrm.outputs["Color"], nrm_map.inputs["Color"])
    links.new(nrm_map.outputs["Normal"], bsdf.inputs["Normal"])
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _make_road_deck_mat(
    albedo_img: bpy.types.Image, normal_img: bpy.types.Image
) -> bpy.types.Material:
    """9 m Strade Bianche gravel deck with twin compacted wheel tracks & meadow verge blend."""
    mat = bpy.data.materials.new("Gravel_Road_Deck")
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    _set_bsdf_matte(bsdf, roughness=0.95)

    tex_coord = nodes.new("ShaderNodeTexCoord")

    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.0 / TILE_M, 1.0 / TILE_M, 1.0)

    tex_alb = nodes.new("ShaderNodeTexImage")
    tex_alb.image = albedo_img
    tex_alb.extension = "REPEAT"

    tex_nrm = nodes.new("ShaderNodeTexImage")
    tex_nrm.image = normal_img
    tex_nrm.extension = "REPEAT"

    links.new(tex_coord.outputs["Object"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], tex_alb.inputs["Vector"])
    links.new(mapping.outputs["Vector"], tex_nrm.inputs["Vector"])

    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(tex_coord.outputs["Object"], sep.inputs["Vector"])

    abs_x = nodes.new("ShaderNodeMath")
    abs_x.operation = "ABSOLUTE"
    links.new(sep.outputs["X"], abs_x.inputs[0])

    # Subtle organic verge edge variation along Y
    edge_noise = nodes.new("ShaderNodeTexNoise")
    edge_noise.inputs["Scale"].default_value = 0.22
    edge_noise.inputs["Detail"].default_value = 3.0
    links.new(tex_coord.outputs["Object"], edge_noise.inputs["Vector"])

    noise_shift = nodes.new("ShaderNodeMapRange")
    noise_shift.inputs["From Min"].default_value = 0.0
    noise_shift.inputs["From Max"].default_value = 1.0
    noise_shift.inputs["To Min"].default_value = -0.35
    noise_shift.inputs["To Max"].default_value = 0.35
    links.new(edge_noise.outputs["Fac"], noise_shift.inputs["Value"])

    abs_x_noisy = nodes.new("ShaderNodeMath")
    abs_x_noisy.operation = "ADD"
    links.new(abs_x.outputs["Value"], abs_x_noisy.inputs[0])
    links.new(noise_shift.outputs["Result"], abs_x_noisy.inputs[1])

    # Compacted twin wheel tracks at |X| = 1.60 m
    track_dist = nodes.new("ShaderNodeMath")
    track_dist.operation = "SUBTRACT"
    track_dist.inputs[1].default_value = 1.60
    links.new(abs_x.outputs["Value"], track_dist.inputs[0])

    track_abs = nodes.new("ShaderNodeMath")
    track_abs.operation = "ABSOLUTE"
    links.new(track_dist.outputs["Value"], track_abs.inputs[0])

    track_mask = nodes.new("ShaderNodeMapRange")
    track_mask.clamp = True
    track_mask.interpolation_type = "SMOOTHSTEP"
    track_mask.inputs["From Min"].default_value = 0.92
    track_mask.inputs["From Max"].default_value = 0.16
    track_mask.inputs["To Min"].default_value = 0.0
    track_mask.inputs["To Max"].default_value = 1.0
    links.new(track_abs.outputs["Value"], track_mask.inputs["Value"])

    # Looser outer gravel edges (|X| in 3.2..4.4 m)
    loose_edge = nodes.new("ShaderNodeMapRange")
    loose_edge.clamp = True
    loose_edge.interpolation_type = "SMOOTHSTEP"
    loose_edge.inputs["From Min"].default_value = 3.15
    loose_edge.inputs["From Max"].default_value = 4.35
    loose_edge.inputs["To Min"].default_value = 0.0
    loose_edge.inputs["To Max"].default_value = 1.0
    links.new(abs_x_noisy.outputs["Value"], loose_edge.inputs["Value"])

    # Compacted wheel tracks: slightly brighter dusty limestone + smoother normal
    track_tint = nodes.new("ShaderNodeMix")
    track_tint.data_type = "RGBA"
    track_tint.blend_type = "MIX"
    track_tint.inputs["B"].default_value = (0.56, 0.50, 0.41, 1.0)
    track_fac = nodes.new("ShaderNodeMath")
    track_fac.operation = "MULTIPLY"
    track_fac.inputs[1].default_value = 0.24
    links.new(track_mask.outputs["Result"], track_fac.inputs[0])
    links.new(track_fac.outputs["Value"], track_tint.inputs["Factor"])
    links.new(tex_alb.outputs["Color"], track_tint.inputs["A"])

    # Looser outer shoulder: subtly deeper coarse gravel margin
    edge_tint = nodes.new("ShaderNodeMix")
    edge_tint.data_type = "RGBA"
    edge_tint.blend_type = "MULTIPLY"
    edge_tint.inputs["B"].default_value = (0.76, 0.72, 0.66, 1.0)
    edge_fac = nodes.new("ShaderNodeMath")
    edge_fac.operation = "MULTIPLY"
    edge_fac.inputs[1].default_value = 0.50
    links.new(loose_edge.outputs["Result"], edge_fac.inputs[0])
    links.new(edge_fac.outputs["Value"], edge_tint.inputs["Factor"])
    links.new(track_tint.outputs["Result"], edge_tint.inputs["A"])

    # Soft blend into alpine meadow verge beyond |X| = 4.25..4.95 m
    verge_mask = nodes.new("ShaderNodeMapRange")
    verge_mask.clamp = True
    verge_mask.interpolation_type = "SMOOTHSTEP"
    verge_mask.inputs["From Min"].default_value = 4.25
    verge_mask.inputs["From Max"].default_value = 4.95
    verge_mask.inputs["To Min"].default_value = 0.0
    verge_mask.inputs["To Max"].default_value = 1.0
    links.new(abs_x_noisy.outputs["Value"], verge_mask.inputs["Value"])

    meadow_noise = nodes.new("ShaderNodeTexNoise")
    meadow_noise.inputs["Scale"].default_value = 0.30
    meadow_noise.inputs["Detail"].default_value = 2.0
    links.new(tex_coord.outputs["Object"], meadow_noise.inputs["Vector"])

    meadow_col = nodes.new("ShaderNodeMix")
    meadow_col.data_type = "RGBA"
    meadow_col.inputs["A"].default_value = (0.078, 0.155, 0.038, 1.0)  # #4E6E36 linear
    meadow_col.inputs["B"].default_value = (0.152, 0.262, 0.062, 1.0)  # #6D8C46 linear
    links.new(meadow_noise.outputs["Fac"], meadow_col.inputs["Factor"])

    final_col = nodes.new("ShaderNodeMix")
    final_col.data_type = "RGBA"
    links.new(verge_mask.outputs["Result"], final_col.inputs["Factor"])
    links.new(edge_tint.outputs["Result"], final_col.inputs["A"])
    links.new(meadow_col.outputs["Result"], final_col.inputs["B"])

    # Normal strength: proud chunky relief on crown & shoulders, compacted in wheel tracks
    nrm_track = nodes.new("ShaderNodeMapRange")
    nrm_track.inputs["From Min"].default_value = 0.0
    nrm_track.inputs["From Max"].default_value = 1.0
    nrm_track.inputs["To Min"].default_value = 0.96
    nrm_track.inputs["To Max"].default_value = 0.48
    links.new(track_mask.outputs["Result"], nrm_track.inputs["Value"])

    nrm_verge = nodes.new("ShaderNodeMix")
    nrm_verge.data_type = "FLOAT"
    nrm_verge.inputs["B"].default_value = 0.08
    links.new(verge_mask.outputs["Result"], nrm_verge.inputs["Factor"])
    links.new(nrm_track.outputs["Result"], nrm_verge.inputs["A"])

    nrm_map = nodes.new("ShaderNodeNormalMap")
    nrm_map.space = "TANGENT"
    links.new(nrm_verge.outputs["Result"], nrm_map.inputs["Strength"])
    links.new(tex_nrm.outputs["Color"], nrm_map.inputs["Color"])

    links.new(final_col.outputs["Result"], bsdf.inputs["Base Color"])
    links.new(nrm_map.outputs["Normal"], bsdf.inputs["Normal"])
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _make_simple_matte_mat(
    name: str, rgba_linear: tuple[float, float, float, float]
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba_linear
    _set_bsdf_matte(bsdf, roughness=0.96)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _setup_alpine_world(scene: bpy.types.Scene, *, flat_view: bool) -> None:
    if scene.world is None:
        scene.world = bpy.data.worlds.new("AlpineWorld")
    nt = scene.world.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    if flat_view:
        bg.inputs["Color"].default_value = (0.34, 0.48, 0.62, 1.0)
        bg.inputs["Strength"].default_value = 0.72
    else:
        tex_coord = nodes.new("ShaderNodeTexCoord")
        sep = nodes.new("ShaderNodeSeparateXYZ")
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (0.34, 0.50, 0.60, 1.0)  # horizon #9DBAC8
        ramp.color_ramp.elements[1].position = 0.42
        ramp.color_ramp.elements[1].color = (0.048, 0.16, 0.27, 1.0)  # zenith #3B6D8C
        links.new(tex_coord.outputs["Generated"], sep.inputs["Vector"])
        links.new(sep.outputs["Z"], ramp.inputs["Fac"])
        links.new(ramp.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 0.92
    links.new(bg.outputs["Background"], out.inputs["Surface"])


def _configure_render(scene: bpy.types.Scene, out_path: str, w: int, h: int) -> None:
    scene.render.resolution_x = w
    scene.render.resolution_y = h
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.filepath = out_path
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0


def _render_scene(scene: bpy.types.Scene, out_path: str) -> None:
    bpy.context.view_layer.update()
    for eng in ("BLENDER_EEVEE", "CYCLES"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 24
                scene.cycles.use_denoising = True
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} ({eng})")
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"all render engines failed for {out_path}")


def _build_road_deck_mesh(mat: bpy.types.Material) -> bpy.types.Object:
    """Build a 24 m wide x 78 m long terrain strip with a gently crowned 9 m gravel road."""
    bm = bmesh.new()
    xs = [
        -16.0, -9.5, -5.3, -4.5, -3.5, -2.35, -1.60, -0.80, 0.0,
        0.80, 1.60, 2.35, 3.5, 4.5, 5.3, 9.5, 16.0,
    ]
    zs = [
        0.65, 0.22, -0.04, -0.04, 0.00, 0.025, 0.010, 0.032, 0.044,
        0.032, 0.010, 0.025, 0.00, -0.04, -0.04, 0.26, 0.78,
    ]
    ys = np.linspace(-4.0, 74.0, 40)

    rings = []
    for y in ys:
        row = []
        for x, z in zip(xs, zs):
            climb = max(0.0, (float(y) - 18.0)) * 0.035
            row.append(bm.verts.new((x, float(y), z + climb)))
        rings.append(row)

    for j in range(len(rings) - 1):
        for i in range(len(xs) - 1):
            f = bm.faces.new((rings[j][i], rings[j][i + 1], rings[j + 1][i + 1], rings[j + 1][i]))
            f.smooth = True

    uv_layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        for loop in f.loops:
            co = loop.vert.co
            loop[uv_layer].uv = (co.x / TILE_M, co.y / TILE_M)

    mesh = bpy.data.meshes.new("RoadDeckMesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("RoadDeck", mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    return obj


def _add_roadside_posts() -> None:
    """Add matte alpine roadside wooden delineator posts at +-4.95 m for instant 9 m scale."""
    post_mat = _make_simple_matte_mat("PostWood", (0.28, 0.19, 0.11, 1.0))
    cap_mat = _make_simple_matte_mat("PostReflector", (0.76, 0.77, 0.79, 1.0))
    for y in (8.0, 18.0, 28.0, 40.0, 54.0):
        climb = max(0.0, (y - 18.0)) * 0.035
        for side in (-1.0, 1.0):
            x = side * 4.95
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=(x, y, 0.42 + climb))
            p = bpy.context.active_object
            p.scale = (0.11, 0.11, 0.92)
            p.data.materials.append(post_mat)
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=(x, y, 0.78 + climb))
            c = bpy.context.active_object
            c.scale = (0.118, 0.118, 0.14)
            c.data.materials.append(cap_mat)


def _add_distant_alpine_ridges() -> None:
    """Add two stepped, faceted travel-poster alpine mountain ridges behind the road."""
    # Midground cool ridge & distant atmospheric haze peak band
    layers = [
        (
            "MidRidge",
            (0.11, 0.19, 0.22, 1.0),
            92.0,
            [(-95.0, -2.0), (-58.0, 11.0), (-26.0, 7.0), (14.0, 13.0), (54.0, 9.0), (95.0, -2.0)],
        ),
        (
            "FarPeaks",
            (0.20, 0.30, 0.41, 1.0),
            128.0,
            [(-120.0, -4.0), (-82.0, 24.0), (-45.0, 16.0), (-8.0, 34.0), (34.0, 21.0), (74.0, 29.0), (120.0, -4.0)],
        ),
    ]
    for name, rgba, y_dist, profile in layers:
        mat = _make_simple_matte_mat(name + "_Mat", rgba)
        bm = bmesh.new()
        front_v = [bm.verts.new((x, y_dist - 18.0, -8.0)) for x, _ in profile]
        crest_v = [bm.verts.new((x, y_dist, z)) for x, z in profile]
        for i in range(len(profile) - 1):
            bm.faces.new((front_v[i], front_v[i + 1], crest_v[i + 1], crest_v[i]))
        mesh = bpy.data.meshes.new(name + "_Mesh")
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(name, mesh)
        obj.data.materials.append(mat)
        bpy.context.collection.objects.link(obj)


def render_preview() -> None:
    """Render 2x2 flat seam verification + 9 m rider's-eye gravel road deck composite."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    tmp_tile = os.path.join(PREVIEW_DIR, "_tmp_gravel_2x2.png")
    tmp_road = os.path.join(PREVIEW_DIR, "_tmp_gravel_road.png")

    albedo_img = bpy.data.images.load(ALBEDO_PATH, check_existing=False)
    albedo_img.colorspace_settings.name = "sRGB"
    normal_img = bpy.data.images.load(NORMAL_PATH, check_existing=False)
    normal_img.colorspace_settings.name = "Non-Color"

    scene = bpy.context.scene

    # Panel 1 (left): Flat 2x2 tile repeat under oblique alpine daylight
    _clear_scene()
    _setup_alpine_world(scene, flat_view=True)

    bpy.ops.mesh.primitive_plane_add(size=7.0, location=(0.0, 0.0, 0.0))
    plane = bpy.context.active_object
    plane.data.materials.append(_make_gravel_tile_mat(albedo_img, normal_img))

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.97, 0.90)
    sun.rotation_euler = (math.radians(46.0), math.radians(12.0), math.radians(-38.0))

    bpy.ops.object.camera_add(location=(0.0, 0.0, 10.0))
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 7.0
    cam.rotation_euler = (0.0, 0.0, 0.0)
    scene.camera = cam

    _configure_render(scene, tmp_tile, 920, 920)
    _render_scene(scene, tmp_tile)

    # Panel 2 (right): Rider's-eye perspective down a 9 m gravel road deck
    _clear_scene()
    _setup_alpine_world(scene, flat_view=False)

    albedo_img = bpy.data.images.load(ALBEDO_PATH, check_existing=False)
    albedo_img.colorspace_settings.name = "sRGB"
    normal_img = bpy.data.images.load(NORMAL_PATH, check_existing=False)
    normal_img.colorspace_settings.name = "Non-Color"

    road_mat = _make_road_deck_mat(albedo_img, normal_img)
    _build_road_deck_mesh(road_mat)
    _add_roadside_posts()
    _add_distant_alpine_ridges()

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 3.1
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(52.0), math.radians(10.0), math.radians(-42.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 30.0
    cam.data.clip_end = 260.0
    cam.location = Vector((-0.65, 0.0, 1.52))
    target = Vector((0.0, 14.5, 0.42))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam

    _configure_render(scene, tmp_road, 1180, 920)
    _render_scene(scene, tmp_road)

    # Composite side-by-side with dark matte frame & yellow seam ticks
    left_rgb = read_blender_image_rgb8(tmp_tile)
    right_rgb = read_blender_image_rgb8(tmp_road)

    pad = 24
    gap = 20
    h = 920 + pad * 2
    w = 920 + 1180 + pad * 2 + gap
    canvas = np.full((h, w, 3), np.array([26, 33, 44], dtype=np.uint8), dtype=np.uint8)

    canvas[pad : pad + 920, pad : pad + 920] = left_rgb
    mid_y = pad + 460
    mid_x = pad + 460
    tick = np.array([245, 209, 102], dtype=np.uint8)
    canvas[mid_y - 2 : mid_y + 2, 6 : pad - 3] = tick
    canvas[mid_y - 2 : mid_y + 2, pad + 920 + 3 : pad + 920 + 14] = tick
    canvas[6 : pad - 3, mid_x - 2 : mid_x + 2] = tick
    canvas[pad + 920 + 3 : h - 6, mid_x - 2 : mid_x + 2] = tick

    rx0 = pad + 920 + gap
    canvas[pad : pad + 920, rx0 : rx0 + 1180] = right_rgb

    write_rgb8_png(PREVIEW_PATH, canvas, srgb=True)
    print(f"wrote {PREVIEW_PATH} ({w}x{h})")

    for tmp in (tmp_tile, tmp_road):
        if os.path.exists(tmp):
            os.remove(tmp)


def main() -> None:
    albedo, normal_u8, stats = build_gravel_maps()

    albedo_u8 = np.clip(np.rint(albedo * 255.0), 0, 255).astype(np.uint8)
    write_rgb8_png(ALBEDO_PATH, albedo_u8, srgb=True)
    write_rgb8_png(NORMAL_PATH, normal_u8, srgb=False)

    albedo_f = albedo_u8.astype(np.float32) / 255.0
    luma_u8 = srgb_luminance(albedo_f)
    lmin, lmax, lmean = float(luma_u8.min()), float(luma_u8.max()), float(luma_u8.mean())

    wrap_h = float(np.abs(albedo_f[:, 0] - albedo_f[:, -1]).mean())
    inner_h = float(np.abs(albedo_f[:, 512] - albedo_f[:, 511]).mean())
    wrap_v = float(np.abs(albedo_f[0, :] - albedo_f[-1, :]).mean())
    inner_v = float(np.abs(albedo_f[512, :] - albedo_f[511, :]).mean())

    nrm_f = normal_u8.astype(np.float32)
    print(
        f"wrote {ALBEDO_PATH} ({TEX_SIZE}x{TEX_SIZE}, tile_m={TILE_M}, "
        f"sRGB luma min={lmin:.4f} max={lmax:.4f} mean={lmean:.4f}, "
        f"p05={stats['luma_p05']:.3f} p95={stats['luma_p95']:.3f})"
    )
    print(
        f"seam check (albedo MAD): wrap_H={wrap_h:.4f} vs inner_H={inner_h:.4f}, "
        f"wrap_V={wrap_v:.4f} vs inner_V={inner_v:.4f}"
    )
    print(
        f"wrote {NORMAL_PATH} ({TEX_SIZE}x{TEX_SIZE}, OpenGL tangent-space, "
        f"R=[{normal_u8[...,0].min()}..{normal_u8[...,0].max()}], "
        f"G=[{normal_u8[...,1].min()}..{normal_u8[...,1].max()}], "
        f"B=[{normal_u8[...,2].min()}..{normal_u8[...,2].max()}], "
        f"mean=({nrm_f[...,0].mean():.1f}, {nrm_f[...,1].mean():.1f}, {nrm_f[...,2].mean():.1f}))"
    )

    assert 0.20 <= lmin and lmax <= 0.84, (
        f"road_gravel sRGB luma [{lmin:.4f}..{lmax:.4f}] outside [0.20..0.84]"
    )

    render_preview()


if __name__ == "__main__":
    main()
