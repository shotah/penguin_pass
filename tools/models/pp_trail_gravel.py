# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized travel-poster Gravel Trail texture pair (trail_gravel).

Authored specifically for Penguin Pass narrow singletrack gravel trails
(1.65 m rideable tread, tile_m = 2.0 m) so gravel trails carry intimate,
compact woodland/alpine pea-gravel screening rather than reusing or squashing
the 9 m Strade Bianche gravel road texture (`road_gravel`).

Outputs:
- godot/assets/penguin-pass/textures/trail_gravel.png         (1024x1024 sRGB albedo)
- godot/assets/penguin-pass/textures/trail_gravel_normal.png  (1024x1024 linear OpenGL normal)
- tools/models/previews/pp_trail_gravel.png                   (EEVEE 2x2 seam + 1.65 m singletrack preview)

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_trail_gravel.py"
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
TILE_M = 2.0

ALBEDO_PATH = os.path.join(TEX_DIR, "trail_gravel.png")
NORMAL_PATH = os.path.join(TEX_DIR, "trail_gravel_normal.png")
PREVIEW_PATH = os.path.join(PREVIEW_DIR, "pp_trail_gravel.png")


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
    return (
        np.array(
            [int(code[0:2], 16), int(code[2:4], 16), int(code[4:6], 16)],
            dtype=np.float32,
        )
        / 255.0
    )


def srgb_luminance(rgb: np.ndarray) -> np.ndarray:
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def periodic_value_noise(n: int, fx: int, fy: int, seed: int) -> np.ndarray:
    """Strictly periodic quintic value noise on [0, n)^2."""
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
    sx = (tx * tx * tx * (tx * (tx * 6.0 - 15.0) + 10.0))[None, :]
    sy = (ty * ty * ty * (ty * (ty * 6.0 - 15.0) + 10.0))[:, None]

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
        h = (np.roll(out, -1, axis=1) + 2.0 * out + np.roll(out, 1, axis=1)) * 0.25
        out = (np.roll(h, -1, axis=0) + 2.0 * h + np.roll(h, 1, axis=0)) * 0.25
    return out


def periodic_dilate3(arr: np.ndarray, passes: int = 1) -> np.ndarray:
    """Strictly periodic 3x3 max filter for cavity / crevice AO estimation."""
    out = arr
    for _ in range(passes):
        h = np.maximum(np.maximum(np.roll(out, -1, axis=1), out), np.roll(out, 1, axis=1))
        out = np.maximum(np.maximum(np.roll(h, -1, axis=0), h), np.roll(h, 1, axis=0))
    return out


# ---------------------------------------------------------------------------
# Stylized Singletrack Pea-Gravel & Sandy-Silt Trail Palette + Stamper
# ---------------------------------------------------------------------------
# Distinctly warmer, earthier, finer-grained than the pale Strade Bianche
# crushed-limestone road (`road_gravel`), while clearly rocky & gravelly
# compared to the rich forest loam of `trail_dirt`.

PAL_PEBBLE_BUFF = hex_rgb("#C4B193")       # sunlit river-buff quartz/sandstone pebble
PAL_PEBBLE_SANDSTONE = hex_rgb("#B29B7B")  # warm alpine sandstone trail pebble
PAL_PEBBLE_OCHRE = hex_rgb("#A18663")      # tawny ochre-quartzite pebble
PAL_PEBBLE_SHALE_LT = hex_rgb("#8C877E")   # warm grey-taupe shale chip
PAL_PEBBLE_SHALE_DK = hex_rgb("#6E6B66")   # deeper alpine slate chip
PAL_PEBBLE_RUST = hex_rgb("#9B7759")       # subtle ironstone trail accent pebble

PAL_SILT_LIGHT = hex_rgb("#A79274")        # bright compacted sandy trail grit
PAL_SILT_MID = hex_rgb("#8C785D")          # primary warm sandy-earth binder
PAL_SILT_DARK = hex_rgb("#695843")         # shaded compacted silt hollow
PAL_CREVICE_EARTH = hex_rgb("#524434")     # grounded earthy crevice shadow
PAL_CHAFF_LIGHT = hex_rgb("#B0966C")       # tiny dry grass/needle trail fleck
PAL_CHAFF_DARK = hex_rgb("#7A6142")        # weathered organic trail fleck


def _pick_pebble_palette(
    rng: np.random.Generator, tier: str
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (lit_top, mid_top, rounded_flank) for a river/trail pea-gravel stone."""
    roll = rng.random()
    if tier == "hero":
        if roll < 0.24:
            base = PAL_PEBBLE_BUFF * rng.uniform(0.95, 1.04)
        elif roll < 0.54:
            base = PAL_PEBBLE_SANDSTONE * rng.uniform(0.95, 1.04)
        elif roll < 0.74:
            base = PAL_PEBBLE_OCHRE * rng.uniform(0.94, 1.04)
        elif roll < 0.86:
            base = PAL_PEBBLE_SHALE_LT * rng.uniform(0.95, 1.04)
        elif roll < 0.94:
            base = PAL_PEBBLE_RUST * rng.uniform(0.95, 1.03)
        else:
            base = PAL_PEBBLE_SHALE_DK * rng.uniform(0.95, 1.04)
    elif tier == "medium":
        if roll < 0.22:
            base = PAL_PEBBLE_BUFF * rng.uniform(0.94, 1.03)
        elif roll < 0.50:
            base = PAL_PEBBLE_SANDSTONE * rng.uniform(0.94, 1.04)
        elif roll < 0.72:
            base = PAL_PEBBLE_OCHRE * rng.uniform(0.94, 1.04)
        elif roll < 0.88:
            base = PAL_PEBBLE_SHALE_LT * rng.uniform(0.94, 1.04)
        else:
            base = PAL_PEBBLE_SHALE_DK * rng.uniform(0.95, 1.04)
    else:
        if roll < 0.30:
            base = PAL_PEBBLE_SANDSTONE * rng.uniform(0.93, 1.04)
        elif roll < 0.60:
            base = PAL_PEBBLE_OCHRE * rng.uniform(0.93, 1.04)
        elif roll < 0.82:
            base = PAL_PEBBLE_SHALE_LT * rng.uniform(0.94, 1.03)
        else:
            base = PAL_PEBBLE_SHALE_DK * rng.uniform(0.94, 1.04)

    warmth = rng.uniform(-0.018, 0.018)
    tint = np.array([1.0 + warmth, 1.0 + warmth * 0.3, 1.0 - warmth], dtype=np.float32)
    top_col = np.clip(base * tint, 0.0, 1.0)

    # Softer, water-worn / tyre-rolled pebble bevel contrast (rounder than sharp road aggregate)
    lit_col = np.clip(top_col * np.array([1.09, 1.07, 1.03], dtype=np.float32), 0.0, 1.0)
    flank_col = np.clip(top_col * np.array([0.72, 0.70, 0.69], dtype=np.float32), 0.0, 1.0)
    return lit_col, top_col, flank_col


def _stamp_pebble_layer(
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
    cluster_field: np.ndarray | None = None,
) -> tuple[int, int]:
    """Stamp a strictly toroidal layer of rounded-faceted trail pea-gravel pebbles."""
    rng = np.random.default_rng(seed)
    cell_w = n / float(grid_x)
    cell_h = n / float(grid_y)

    cells = [(gx, gy) for gy in range(grid_y) for gx in range(grid_x)]
    rng.shuffle(cells)

    count = 0
    for gx, gy in cells:
        cx = (gx + rng.uniform(0.08, 0.92)) * cell_w
        cy = (gy + rng.uniform(0.08, 0.92)) * cell_h

        local_density = density
        if cluster_field is not None:
            ix_s = int(cx) % n
            iy_s = int(cy) % n
            local_density *= 0.62 + 0.76 * float(cluster_field[iy_s, ix_s])
        if rng.random() > local_density:
            continue

        r_base = rng.uniform(r_min, r_max)
        elong = rng.uniform(elong_min, elong_max)
        angle = rng.uniform(0.0, math.tau)
        ca, sa = math.cos(angle), math.sin(angle)

        # Rounded-faceted river/trail pebbles: 6-to-8-sided with soft-power L-p norm
        n_sides = int(rng.integers(6, 9))
        base_angles = np.linspace(0.0, math.tau, n_sides, endpoint=False, dtype=np.float32)
        jitter = rng.uniform(-0.22, 0.22, size=n_sides).astype(np.float32) * (math.tau / n_sides)
        side_ang = base_angles + jitter
        side_nx = np.cos(side_ang)
        side_ny = np.sin(side_ang)
        side_d = rng.uniform(0.82, 1.04, size=n_sides).astype(np.float32)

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
            lx[..., None] * side_nx[None, None, :] + ly[..., None] * side_ny[None, None, :]
        ) / side_d[None, None, :]
        d_poly = np.max(proj, axis=-1)
        d_ell = np.sqrt(lx * lx + ly * ly + 1e-8)
        # Blend polygon + smooth ellipse for worn trail pea-gravel (less harsh than quarry rock)
        d_shape = 0.58 * d_poly + 0.42 * d_ell

        inside = d_shape < 1.02
        if not np.any(inside):
            continue

        ix = (np.arange(cx_i - half_px, cx_i + half_px + 1) % n).astype(np.int32)
        iy = (np.arange(cy_i - half_px, cy_i + half_px + 1) % n).astype(np.int32)
        patch_y = iy[:, None]
        patch_x = ix[None, :]

        cur_h = height[patch_y, patch_x]
        cur_rgb = albedo[patch_y, patch_x]
        cur_id = stone_id[patch_y, patch_x]

        base_bed = float(np.percentile(cur_h, 28))
        stone_top = base_bed + rng.uniform(h_min, h_max)

        # Smooth domed pillowed-bevel pebble height profile
        bevel_edge = rng.uniform(0.54, 0.72)
        bevel_t = np.clip((1.02 - d_shape) / (1.02 - bevel_edge), 0.0, 1.0)
        bevel_h = np.sqrt(np.clip(bevel_t, 0.0, 1.0)) * 0.45 + (
            bevel_t * bevel_t * (3.0 - 2.0 * bevel_t)
        ) * 0.55

        ridge_ang = rng.uniform(0.0, math.tau)
        rx = lx * math.cos(ridge_ang) + ly * math.sin(ridge_ang)
        ry = -lx * math.sin(ridge_ang) + ly * math.cos(ridge_ang)
        crown_dome = np.clip(1.0 - 0.16 * (rx * rx + ry * ry) - 0.07 * rx, 0.80, 1.04)

        cand_h = base_bed + (stone_top - base_bed) * bevel_h * crown_dome

        edge_alpha = np.clip((1.02 - d_shape) / 0.12, 0.0, 1.0)
        win = (cand_h > cur_h) & (edge_alpha > 0.01)
        if not np.any(win):
            continue

        lit_col, top_col, side_col = _pick_pebble_palette(rng, tier)

        sun_dot = -rx * math.cos(ridge_ang - 0.65) - ry * math.sin(ridge_ang - 0.65)
        facet_t = np.clip(0.5 + sun_dot * 2.1, 0.0, 1.0)
        facet_t = facet_t * facet_t * (3.0 - 2.0 * facet_t)
        crown_col = (
            top_col[None, None, :] * (1.0 - facet_t[..., None])
            + lit_col[None, None, :] * facet_t[..., None]
        )

        flank_mask = np.clip((d_shape - bevel_edge) / (1.02 - bevel_edge), 0.0, 1.0)
        perim_dir = np.clip((-dx * 0.58 - dy * 0.82) / (r_base + 1e-4) * 0.5 + 0.5, 0.0, 1.0)
        flank_col = side_col[None, None, :] * (0.85 + 0.26 * perim_dir[..., None])
        stone_rgb = (
            crown_col * (1.0 - flank_mask[..., None] * 0.80)
            + flank_col * (flank_mask[..., None] * 0.80)
        )

        # Slightly dust lower pebble rim with sandy trail silt so stones sit nested in the bed
        silt_rim = np.clip((d_shape - 0.72) / 0.30, 0.0, 1.0) * 0.24
        stone_rgb = stone_rgb * (1.0 - silt_rim[..., None]) + PAL_SILT_MID[None, None, :] * silt_rim[..., None]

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


def _stamp_trail_chaff(
    n: int,
    albedo: np.ndarray,
    height: np.ndarray,
    stone_mask: np.ndarray,
    seed: int,
) -> None:
    """Stamp very subtle tiny dry grass/pine flecks tucked in sandy pockets between pebbles."""
    rng = np.random.default_rng(seed)
    for _ in range(95):
        cx = rng.uniform(0.0, float(n))
        cy = rng.uniform(0.0, float(n))
        ix0, iy0 = int(cx) % n, int(cy) % n
        # Prefer sandy pockets rather than sitting across bright pebble tops
        if stone_mask[iy0, ix0] > 0.55 and rng.random() < 0.80:
            continue

        ang = rng.uniform(0.0, math.tau)
        half_len = rng.uniform(5.5, 13.0)
        half_w = rng.uniform(1.3, 2.0)
        ca, sa = math.cos(ang), math.sin(ang)

        pad = int(math.ceil(half_len + 3.0))
        cx_i, cy_i = int(round(cx)), int(round(cy))
        xs_rel = np.arange(-pad, pad + 1, dtype=np.float32) + (cx_i - cx)
        ys_rel = np.arange(-pad, pad + 1, dtype=np.float32) + (cy_i - cy)
        dx, dy = np.meshgrid(xs_rel, ys_rel)

        lx = dx * ca + dy * sa
        ly = -dx * sa + dy * ca
        along_t = np.abs(lx) / half_len
        across_t = np.abs(ly) / half_w
        mask = np.clip((1.0 - along_t) / 0.25, 0.0, 1.0) * np.clip(
            (1.0 - across_t) / 0.45, 0.0, 1.0
        )
        if not np.any(mask > 0.02):
            continue

        ix = (np.arange(cx_i - pad, cx_i + pad + 1) % n).astype(np.int32)
        iy = (np.arange(cy_i - pad, cy_i + pad + 1) % n).astype(np.int32)
        py, px = iy[:, None], ix[None, :]

        t_col = float(rng.uniform(0.2, 0.9))
        chaff_rgb = PAL_CHAFF_DARK * (1.0 - t_col) + PAL_CHAFF_LIGHT * t_col
        w = (mask * 0.58 * (1.0 - 0.55 * stone_mask[py, px])).astype(np.float32)
        albedo[py, px] = albedo[py, px] * (1.0 - w[..., None]) + chaff_rgb[None, None, :] * w[..., None]
        height[py, px] = height[py, px] + w * 0.028


def build_trail_gravel_maps() -> tuple[np.ndarray, np.ndarray, dict[str, float]]:
    """Generate seamless 1024x1024 singletrack gravel trail albedo & OpenGL normal."""
    n = TEX_SIZE

    # ------------------------------------------------------------------
    # 1. Warm compacted sandy-silt trail bed with organic rain-wash pockets
    # ------------------------------------------------------------------
    wash_fine = periodic_fbm(n, fx=18, fy=6, octaves=3, seed=211, gain=0.46)
    wash_med = periodic_fbm(n, fx=8, fy=4, octaves=2, seed=257, gain=0.48)
    macro_bed = periodic_fbm(n, fx=5, fy=5, octaves=3, seed=307, gain=0.50)
    pebble_pocket = periodic_fbm(n, fx=6, fy=5, octaves=3, seed=353, gain=0.52)
    grit_grain = periodic_fbm(n, fx=48, fy=48, octaves=2, seed=401, gain=0.44)

    wf_c = wash_fine - float(wash_fine.mean())
    wm_c = wash_med - float(wash_med.mean())
    mb_c = macro_bed - float(macro_bed.mean())
    gg_c = grit_grain - float(grit_grain.mean())

    height = (
        0.26 + 0.036 * wf_c + 0.028 * wm_c + 0.026 * mb_c + 0.034 * gg_c
    ).astype(np.float32)

    t_bed = np.clip(0.54 + 0.42 * mb_c + 0.48 * wf_c + 0.44 * gg_c, 0.0, 1.0)
    albedo = np.where(
        t_bed[..., None] < 0.5,
        PAL_SILT_DARK[None, None, :]
        + (PAL_SILT_MID - PAL_SILT_DARK)[None, None, :] * (t_bed[..., None] * 2.0),
        PAL_SILT_MID[None, None, :]
        + (PAL_SILT_LIGHT - PAL_SILT_MID)[None, None, :] * ((t_bed[..., None] - 0.5) * 2.0),
    ).astype(np.float32)

    albedo = np.clip(albedo + (wf_c * 0.045 + wm_c * 0.025)[..., None], 0.0, 1.0)

    stone_mask = np.zeros((n, n), dtype=np.float32)
    stone_id = np.zeros((n, n), dtype=np.int32)
    next_id = 1

    # ------------------------------------------------------------------
    # 2. Compact singletrack pea-gravel & trail screening (tile_m = 2.0 m)
    # ------------------------------------------------------------------
    # Physical scale: 1024 px = 2.0 m => 1 cm = 5.12 px.
    # More sandy binder breathes between natural clusters than on a graded
    # Strade Bianche road, and stones are intimate trail-scale pea-gravel (0.6-3.0 cm).

    # Tier 1: Fine compacted trail grit / coarse sand chips (0.6 - 1.1 cm -> r 2.6 - 4.3 px)
    c_grit, next_id = _stamp_pebble_layer(
        n, height, albedo, stone_mask, stone_id, next_id,
        grid_x=64, grid_y=64,
        r_min=2.6, r_max=4.3,
        h_min=0.05, h_max=0.11,
        elong_min=1.05, elong_max=1.36,
        tier="small", density=0.80, seed=509,
        cluster_field=pebble_pocket,
    )

    # Tier 2: Pea-gravel screening pebbles (1.0 - 1.7 cm -> r 4.2 - 6.8 px)
    c_pea, next_id = _stamp_pebble_layer(
        n, height, albedo, stone_mask, stone_id, next_id,
        grid_x=44, grid_y=44,
        r_min=4.2, r_max=6.8,
        h_min=0.11, h_max=0.20,
        elong_min=1.06, elong_max=1.38,
        tier="medium", density=0.72, seed=617,
        cluster_field=pebble_pocket,
    )

    # Tier 3: Medium water-worn trail stones (1.7 - 2.6 cm -> r 6.8 - 10.2 px)
    c_med, next_id = _stamp_pebble_layer(
        n, height, albedo, stone_mask, stone_id, next_id,
        grid_x=28, grid_y=28,
        r_min=6.8, r_max=10.2,
        h_min=0.18, h_max=0.29,
        elong_min=1.08, elong_max=1.42,
        tier="medium", density=0.58, seed=733,
        cluster_field=pebble_pocket,
    )

    # Tier 4: Sparse hero trail pebbles (2.5 - 3.6 cm -> r 10.2 - 14.5 px)
    c_hero, next_id = _stamp_pebble_layer(
        n, height, albedo, stone_mask, stone_id, next_id,
        grid_x=17, grid_y=17,
        r_min=10.2, r_max=14.5,
        h_min=0.26, h_max=0.39,
        elong_min=1.08, elong_max=1.42,
        tier="hero", density=0.46, seed=859,
        cluster_field=pebble_pocket,
    )

    print(
        f"stamped trail gravel pebbles: grit={c_grit}, pea={c_pea}, med={c_med}, hero={c_hero} "
        f"(total={c_grit + c_pea + c_med + c_hero}, coverage={stone_mask.mean()*100:.1f}%)"
    )

    # Subtle dry trail chaff tucked into open sandy pockets
    _stamp_trail_chaff(n, albedo, height, stone_mask, seed=941)

    # ------------------------------------------------------------------
    # 3. Grounded cavity / crevice AO (warm earthy pockets, zero dark rings)
    # ------------------------------------------------------------------
    local_peak = periodic_dilate3(height, passes=4)
    local_avg = periodic_blur3(height, passes=6)

    cavity = np.clip((local_peak - height) * 2.0, 0.0, 1.0)
    valley = np.clip((local_avg - height) * 2.8, 0.0, 1.0)
    id_diff = (
        (stone_id != np.roll(stone_id, 1, axis=0))
        | (stone_id != np.roll(stone_id, -1, axis=0))
        | (stone_id != np.roll(stone_id, 1, axis=1))
        | (stone_id != np.roll(stone_id, -1, axis=1))
    ).astype(np.float32)
    lower_edge = np.clip((local_peak - height) * 3.0, 0.0, 1.0) * periodic_blur3(id_diff, passes=1)

    crevice_ao = np.clip(0.56 * cavity + 0.36 * valley + 0.42 * lower_edge, 0.0, 0.86)
    crev_col = np.where(
        crevice_ao[..., None] > 0.38,
        PAL_CREVICE_EARTH[None, None, :],
        PAL_SILT_DARK[None, None, :],
    )
    ao_mix = (crevice_ao * 0.66)[..., None]
    albedo = albedo * (1.0 - ao_mix) + crev_col * ao_mix

    # Sunlit warm silt dust in open compacted sandy pockets
    silt_field = periodic_fbm(n, fx=7, fy=5, octaves=2, seed=997, gain=0.5)
    open_silt = (1.0 - stone_mask) * (0.18 + 0.16 * silt_field)
    albedo = (
        albedo * (1.0 - open_silt[..., None])
        + PAL_SILT_LIGHT[None, None, :] * open_silt[..., None]
    )

    proud = np.clip((height - local_avg) * 3.0, 0.0, 1.0)
    albedo = np.clip(albedo * (1.0 + proud[..., None] * 0.075), 0.0, 1.0)

    # Enforce travel-poster matte sRGB luminance strictly inside [0.22, 0.80]
    luma = srgb_luminance(albedo)
    min_target, max_target = 0.22, 0.80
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
    h_nrm = height - 0.018 * lower_edge
    h_smooth = periodic_blur3(h_nrm, passes=1)
    h_macro = periodic_blur3(h_nrm, passes=5)

    dh_du = (np.roll(h_smooth, -1, axis=1) - np.roll(h_smooth, 1, axis=1)) * 0.5
    dh_dv = (np.roll(h_smooth, 1, axis=0) - np.roll(h_smooth, -1, axis=0)) * 0.5

    dh_du_m = (np.roll(h_macro, -1, axis=1) - np.roll(h_macro, 1, axis=1)) * 0.5
    dh_dv_m = (np.roll(h_macro, 1, axis=0) - np.roll(h_macro, -1, axis=0)) * 0.5

    strength_detail = 4.2
    strength_macro = 2.0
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
# Blender 5.3 EEVEE preview scene (2x2 seam check + 1.65 m singletrack deck)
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


def _make_tile_mat(
    albedo_img: bpy.types.Image, normal_img: bpy.types.Image
) -> bpy.types.Material:
    mat = bpy.data.materials.new("TrailGravel_2x2")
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


def _make_singletrack_mat(
    albedo_img: bpy.types.Image, normal_img: bpy.types.Image
) -> bpy.types.Material:
    """Narrow 1.65 m gravel singletrack winding through alpine meadow with single centre tread."""
    mat = bpy.data.materials.new("TrailGravel_Singletrack")
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    _set_bsdf_matte(bsdf, roughness=0.95)

    uv = nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"

    tex_alb = nodes.new("ShaderNodeTexImage")
    tex_alb.image = albedo_img
    tex_alb.extension = "REPEAT"

    tex_nrm = nodes.new("ShaderNodeTexImage")
    tex_nrm.image = normal_img
    tex_nrm.extension = "REPEAT"

    vcol_tread = nodes.new("ShaderNodeVertexColor")
    vcol_tread.layer_name = "TreadShade"
    vcol_verge = nodes.new("ShaderNodeVertexColor")
    vcol_verge.layer_name = "VergeMask"

    mul_shade = nodes.new("ShaderNodeMix")
    mul_shade.data_type = "RGBA"
    mul_shade.blend_type = "MULTIPLY"
    mul_shade.inputs["Factor"].default_value = 1.0
    links.new(tex_alb.outputs["Color"], mul_shade.inputs["A"])
    links.new(vcol_tread.outputs["Color"], mul_shade.inputs["B"])

    meadow_col = (0.088, 0.175, 0.042, 1.0)
    mix_verge = nodes.new("ShaderNodeMix")
    mix_verge.data_type = "RGBA"
    mix_verge.inputs["B"].default_value = meadow_col
    links.new(vcol_verge.outputs["Color"], mix_verge.inputs["Factor"])
    links.new(mul_shade.outputs["Result"], mix_verge.inputs["A"])

    nrm_strength = nodes.new("ShaderNodeMix")
    nrm_strength.data_type = "FLOAT"
    nrm_strength.inputs["A"].default_value = 0.85
    nrm_strength.inputs["B"].default_value = 0.06
    links.new(vcol_verge.outputs["Color"], nrm_strength.inputs["Factor"])

    nrm_map = nodes.new("ShaderNodeNormalMap")
    nrm_map.space = "TANGENT"
    links.new(nrm_strength.outputs["Result"], nrm_map.inputs["Strength"])
    links.new(tex_nrm.outputs["Color"], nrm_map.inputs["Color"])

    links.new(uv.outputs["UV"], tex_alb.inputs["Vector"])
    links.new(uv.outputs["UV"], tex_nrm.inputs["Vector"])
    links.new(mix_verge.outputs["Result"], bsdf.inputs["Base Color"])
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
        ramp.color_ramp.elements[0].color = (0.34, 0.50, 0.60, 1.0)
        ramp.color_ramp.elements[1].position = 0.42
        ramp.color_ramp.elements[1].color = (0.048, 0.16, 0.27, 1.0)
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


def _build_singletrack_mesh(mat: bpy.types.Material) -> bpy.types.Object:
    """Build a winding 1.65 m gravel singletrack trail embedded in alpine meadow."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    tread_layer = bm.loops.layers.color.new("TreadShade")
    verge_layer = bm.loops.layers.color.new("VergeMask")

    # Cross-section spanning trail (|x| <= 0.82 m) + soft verge + outer meadow
    xs = [
        -12.0, -5.0, -1.60, -1.05, -0.82, -0.58, -0.30, 0.0,
        0.30, 0.58, 0.82, 1.05, 1.60, 5.0, 12.0,
    ]
    ys = np.linspace(-3.0, 52.0, 56)

    rows = []
    for y in ys:
        yf = float(y)
        cx = 1.8 * math.sin(max(0.0, yf - 3.0) * 0.085) + 0.45 * math.cos(yf * 0.16)
        climb = max(0.0, yf - 12.0) * 0.04
        row = []
        for x in xs:
            ax = abs(x)
            # Gentle crowned trail bed tucked into softly rising meadow banks
            if ax <= 0.82:
                z = 0.015 * (1.0 - (ax / 0.82) ** 2)
            elif ax <= 1.60:
                t = (ax - 0.82) / 0.78
                z = -0.01 + 0.06 * t
            else:
                z = 0.05 + 0.06 * (ax - 1.60)
            row.append(bm.verts.new((cx + x, yf, z + climb)))
        rows.append(row)

    def _tread_shade(x: float, y: float) -> tuple[float, float, float, float]:
        # Single subtle centre bike-tyre compaction band (NOT twin car tracks!)
        centre = math.exp(-((x / 0.24) ** 2))
        wave = 0.97 + 0.03 * math.sin(y * 0.35 + x * 0.8)
        v = (0.98 - 0.08 * centre) * wave
        return (v, v * 0.99, v * 0.97, 1.0)

    def _verge_mask(x: float, y: float) -> tuple[float, float, float, float]:
        wob = 0.08 * math.sin(y * 0.75 + (2.1 if x > 0 else 0.0)) + 0.04 * math.cos(y * 1.9)
        t = max(0.0, min(1.0, (abs(x) + wob - 0.68) / 0.40))
        t = t * t * (3.0 - 2.0 * t)
        return (t, t, t, 1.0)

    for j in range(len(ys) - 1):
        y0, y1 = float(ys[j]), float(ys[j + 1])
        for i in range(len(xs) - 1):
            x0, x1 = xs[i], xs[i + 1]
            f = bm.faces.new((rows[j][i], rows[j][i + 1], rows[j + 1][i + 1], rows[j + 1][i]))
            f.smooth = True
            uvs = (
                (x0 / TILE_M, y0 / TILE_M),
                (x1 / TILE_M, y0 / TILE_M),
                (x1 / TILE_M, y1 / TILE_M),
                (x0 / TILE_M, y1 / TILE_M),
            )
            treads = (
                _tread_shade(x0, y0),
                _tread_shade(x1, y0),
                _tread_shade(x1, y1),
                _tread_shade(x0, y1),
            )
            verges = (
                _verge_mask(x0, y0),
                _verge_mask(x1, y0),
                _verge_mask(x1, y1),
                _verge_mask(x0, y1),
            )
            for loop, uv_p, tr, vg in zip(f.loops, uvs, treads, verges):
                loop[uv_layer].uv = uv_p
                loop[tread_layer] = tr
                loop[verge_layer] = vg

    mesh = bpy.data.meshes.new("TrailDeckMesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("TrailDeck", mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    return obj


def _add_trail_markers() -> None:
    """Small alpine trail cairn stones & low wooden trail marker posts for 1.65 m scale."""
    post_mat = _make_simple_matte_mat("TrailPostWood", (0.28, 0.19, 0.11, 1.0))
    blaze_mat = _make_simple_matte_mat("TrailBlaze", (0.88, 0.65, 0.14, 1.0))
    rock_mat = _make_simple_matte_mat("TrailRock", (0.26, 0.28, 0.30, 1.0))

    for y in (6.5, 16.0, 26.0, 38.0):
        cx = 1.8 * math.sin(max(0.0, y - 3.0) * 0.085) + 0.45 * math.cos(y * 0.16)
        climb = max(0.0, y - 12.0) * 0.04
        side = 1.0 if int(y) % 2 == 0 else -1.0
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx + side * 1.45, y, 0.38 + climb))
        p = bpy.context.active_object
        p.scale = (0.09, 0.09, 0.72)
        p.data.materials.append(post_mat)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx + side * 1.45, y, 0.62 + climb))
        b = bpy.context.active_object
        b.scale = (0.098, 0.098, 0.10)
        b.data.materials.append(blaze_mat)

    for rx, ry, s in ((-1.35, 4.5, 0.28), (1.30, 10.5, 0.34), (-1.55, 21.0, 0.42)):
        cx = 1.8 * math.sin(max(0.0, ry - 3.0) * 0.085) + 0.45 * math.cos(ry * 0.16)
        climb = max(0.0, ry - 12.0) * 0.04
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=s, location=(cx + rx, ry, 0.10 + climb))
        r = bpy.context.active_object
        r.scale = (1.2, 0.9, 0.65)
        r.data.materials.append(rock_mat)


def _add_distant_alpine_ridges() -> None:
    layers = [
        (
            "MidRidge",
            (0.11, 0.19, 0.22, 1.0),
            85.0,
            [(-90.0, -2.0), (-52.0, 12.0), (-20.0, 7.0), (18.0, 14.0), (58.0, 9.0), (90.0, -2.0)],
        ),
        (
            "FarPeaks",
            (0.20, 0.30, 0.41, 1.0),
            122.0,
            [(-120.0, -4.0), (-78.0, 26.0), (-38.0, 15.0), (0.0, 35.0), (42.0, 20.0), (80.0, 29.0), (120.0, -4.0)],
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
    """Render 2x2 flat seam check + 1.65 m rider's-eye singletrack gravel trail composite."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    tmp_tile = os.path.join(PREVIEW_DIR, "_tmp_trail_gravel_2x2.png")
    tmp_trail = os.path.join(PREVIEW_DIR, "_tmp_trail_gravel_deck.png")

    albedo_img = bpy.data.images.load(ALBEDO_PATH, check_existing=False)
    albedo_img.colorspace_settings.name = "sRGB"
    normal_img = bpy.data.images.load(NORMAL_PATH, check_existing=False)
    normal_img.colorspace_settings.name = "Non-Color"

    scene = bpy.context.scene

    # Panel 1 (left): Flat 2x2 tile repeat (4 m x 4 m) under oblique alpine daylight
    _clear_scene()
    _setup_alpine_world(scene, flat_view=True)

    bpy.ops.mesh.primitive_plane_add(size=4.0, location=(0.0, 0.0, 0.0))
    plane = bpy.context.active_object
    plane.data.materials.append(_make_tile_mat(albedo_img, normal_img))

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.97, 0.90)
    sun.rotation_euler = (math.radians(46.0), math.radians(12.0), math.radians(-38.0))

    bpy.ops.object.camera_add(location=(0.0, 0.0, 8.0))
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 4.0
    cam.rotation_euler = (0.0, 0.0, 0.0)
    scene.camera = cam

    _configure_render(scene, tmp_tile, 920, 920)
    _render_scene(scene, tmp_tile)

    # Panel 2 (right): Rider's-eye perspective down a narrow 1.65 m gravel singletrack
    _clear_scene()
    _setup_alpine_world(scene, flat_view=False)

    albedo_img = bpy.data.images.load(ALBEDO_PATH, check_existing=False)
    albedo_img.colorspace_settings.name = "sRGB"
    normal_img = bpy.data.images.load(NORMAL_PATH, check_existing=False)
    normal_img.colorspace_settings.name = "Non-Color"

    trail_mat = _make_singletrack_mat(albedo_img, normal_img)
    _build_singletrack_mesh(trail_mat)
    _add_trail_markers()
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
    cam.location = Vector((0.35, -0.5, 1.48))
    target = Vector((0.95, 11.5, 0.25))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam

    _configure_render(scene, tmp_trail, 1180, 920)
    _render_scene(scene, tmp_trail)

    left_rgb = read_blender_image_rgb8(tmp_tile)
    right_rgb = read_blender_image_rgb8(tmp_trail)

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

    for tmp in (tmp_tile, tmp_trail):
        if os.path.exists(tmp):
            os.remove(tmp)


def main() -> None:
    albedo, normal_u8, stats = build_trail_gravel_maps()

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
        f"trail_gravel sRGB luma [{lmin:.4f}..{lmax:.4f}] outside [0.20..0.84]"
    )

    render_preview()


if __name__ == "__main__":
    main()
