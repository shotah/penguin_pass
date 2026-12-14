# SPDX-License-Identifier: CC0-1.0
"""Stylized travel-poster Brick Road seamless texture pair (road_brick).

Generates a deterministic, strictly periodic 1024x1024 stylized European
herringbone clinker brick road surface (albedo + OpenGL tangent-space normal)
for Penguin Pass village plazas, town avenues, and brick stretches, plus a
Blender 5.3 EEVEE verification sheet.

Outputs:
- godot/assets/penguin-pass/textures/road_brick.png        (1024x1024 sRGB)
- godot/assets/penguin-pass/textures/road_brick_normal.png (1024x1024 linear OpenGL)
- tools/models/previews/pp_road_brick.png                  (2x2 repeat + 9 m road deck)

Recommended world tiling scale: tile_m = 3.0 m (bricks ~26.5 cm x 13.3 cm).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_road_brick.py"
"""

from __future__ import annotations

import math
import os
import struct
import sys
import zlib

import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ALBEDO_PATH = os.path.join(TEX_DIR, "road_brick.png")
NORMAL_PATH = os.path.join(TEX_DIR, "road_brick_normal.png")
PREVIEW_PATH = os.path.join(PREVIEW_DIR, "pp_road_brick.png")

TEX_SIZE = 1024
TILE_M = 3.0
# 45-degree rotated 2:1 herringbone lattice parameter K (must be a multiple of 4).
# With K=16 and TILE_M=3.0 m:
#   brick width  = 3.0 / (sqrt(2) * 16) = 0.1326 m (~13.3 cm)
#   brick length = 2 * width            = 0.2652 m (~26.5 cm)
#   256 distinct bricks per 3 m x 3 m tile, chevrons pointing cleanly along road +V.
HERRINGBONE_K = 16


# ---------------------------------------------------------------------------
# Minimal deterministic PNG writer (8-bit RGB, zero color-management surprises)
# ---------------------------------------------------------------------------


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def write_png_rgb_u8(path: str, rgb_u8: np.ndarray) -> None:
    """Write an (H, W, 3) uint8 array atomically as an 8-bit RGB PNG (row 0 = top)."""
    assert rgb_u8.dtype == np.uint8 and rgb_u8.ndim == 3 and rgb_u8.shape[2] == 3
    h, w, _ = rgb_u8.shape
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # Prepend PNG filter type 0 (None) byte to every scanline.
    raw = np.empty((h, w * 3 + 1), dtype=np.uint8)
    raw[:, 0] = 0
    raw[:, 1:] = rgb_u8.reshape(h, w * 3)
    compressed = zlib.compress(raw.tobytes(), level=6)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )
    tmp = path + ".tmp.png"
    with open(tmp, "wb") as f:
        f.write(png_bytes)
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# Periodic noise, integer hashes, and color utilities
# ---------------------------------------------------------------------------


def hex_rgb(hex_val: int) -> np.ndarray:
    return np.array(
        [
            ((hex_val >> 16) & 0xFF) / 255.0,
            ((hex_val >> 8) & 0xFF) / 255.0,
            (hex_val & 0xFF) / 255.0,
        ],
        dtype=np.float32,
    )


def smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def hash_u32(a: np.ndarray, b: np.ndarray, salt: int) -> np.ndarray:
    """Deterministic avalanche hash returning float32 in [0, 1)."""
    x = (
        a.astype(np.uint32) * np.uint32(0x9E3779B1)
        ^ b.astype(np.uint32) * np.uint32(0x85EBCA77)
        ^ np.uint32(salt * 0x27D4EB2D & 0xFFFFFFFF)
    )
    x ^= x >> np.uint32(15)
    x *= np.uint32(0x2C1B3C6D)
    x ^= x >> np.uint32(12)
    x *= np.uint32(0x297A2D39)
    x ^= x >> np.uint32(15)
    return (x & np.uint32(0x00FFFFFF)).astype(np.float32) / np.float32(0x01000000)


def periodic_fbm(n: int, fx: int, fy: int, octaves: int, seed: int) -> np.ndarray:
    """Strictly periodic 2D value fBm on [0, 1)^2, shape (n, n), row 0 = top (v -> 1)."""
    rng = np.random.default_rng(seed)
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    # Row 0 is top of PNG (v near 1), row n-1 is bottom (v = 0).
    v = np.linspace(1.0 - 1.0 / n, 0.0, n, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)

    acc = np.zeros((n, n), dtype=np.float32)
    amp = 0.5
    norm = 0.0
    cx, cy = fx, fy
    for _ in range(octaves):
        grid = rng.random((cy, cx), dtype=np.float32)
        gx = uu * cx
        gy = vv * cy
        x0 = np.floor(gx).astype(np.int32) % cx
        y0 = np.floor(gy).astype(np.int32) % cy
        x1 = (x0 + 1) % cx
        y1 = (y0 + 1) % cy
        tx = gx - np.floor(gx)
        ty = gy - np.floor(gy)
        sx = tx * tx * (3.0 - 2.0 * tx)
        sy = ty * ty * (3.0 - 2.0 * ty)
        a = grid[y0, x0]
        b = grid[y0, x1]
        c = grid[y1, x0]
        d = grid[y1, x1]
        val = (a * (1.0 - sx) + b * sx) * (1.0 - sy) + (c * (1.0 - sx) + d * sx) * sy
        acc += amp * val
        norm += amp
        amp *= 0.5
        cx *= 2
        cy *= 2
    return acc / norm


# ---------------------------------------------------------------------------
# Herringbone clinker brick heightfield, albedo & OpenGL normal synthesis
# ---------------------------------------------------------------------------


def generate_road_brick_maps() -> tuple[dict[str, float], np.ndarray, np.ndarray]:
    """Generate seamless 1024x1024 albedo (sRGB) and OpenGL tangent-space normal."""
    n = TEX_SIZE
    k = HERRINGBONE_K
    period = 2 * k

    # UV grid: col 0..n-1 -> u in [0, 1); row 0 -> top (v = 1 - 1/n), row n-1 -> bottom (v = 0).
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(1.0 - 1.0 / n, 0.0, n, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)

    # Periodic low/mid-frequency noise fields (all strictly seamless on [0,1)^2).
    edge_warp_p = (periodic_fbm(n, 24, 24, 2, seed=101) - 0.5) * 0.024
    edge_warp_q = (periodic_fbm(n, 24, 24, 2, seed=107) - 0.5) * 0.024
    brick_clay_var = periodic_fbm(n, 16, 16, 3, seed=113)
    mortar_sand = periodic_fbm(n, 32, 32, 3, seed=127)
    macro_weather = periodic_fbm(n, 2, 3, 3, seed=131)
    macro_warmth = periodic_fbm(n, 3, 2, 2, seed=139)
    dust_drift = periodic_fbm(n, 3, 3, 3, seed=149)

    # 45-degree rotated herringbone coordinates.
    # Under u -> u + 1: (p, q) -> (p + K, q + K).
    # Under v -> v + 1: (p, q) -> (p + K, q - K).
    # Since K is a multiple of 4, cell parity (ix + iy) mod 4 and periodic brick keys
    # ((bx + by) mod 2K, (bx - by) mod 2K) are strictly invariant across all tile edges.
    p = (uu + vv) * float(k) + edge_warp_p
    q = (uu - vv) * float(k) + edge_warp_q

    ix = np.floor(p).astype(np.int32)
    iy = np.floor(q).astype(np.int32)
    s = (ix + iy) & 3  # exact mod 4 for signed ints in Python/NumPy

    # Horizontal brick (along +p): s==0 is left half, s==1 is right half.
    # Vertical brick (along +q):   s==2 is lower half, s==3 is upper half.
    is_horiz = s < 2
    bx = np.where(s == 1, ix - 1, ix)
    by = np.where(s == 3, iy - 1, iy)

    # Brick-local coordinates: lx in [0, 2) along brick length, ly in [0, 1) across width.
    dp = p - bx.astype(np.float32)
    dq = q - by.astype(np.float32)
    lx = np.where(is_horiz, dp, dq)
    ly = np.where(is_horiz, dq, dp)

    # Canonical periodic brick IDs on the torus.
    key_u = np.mod(bx + by, period).astype(np.int32)
    key_v = np.mod(bx - by, period).astype(np.int32)

    h_palette = hash_u32(key_u, key_v, 11)
    h_shade = hash_u32(key_u, key_v, 23)
    h_warm = hash_u32(key_u, key_v, 37)
    h_height = hash_u32(key_u, key_v, 47)
    h_tilt_x = hash_u32(key_u, key_v, 59)
    h_tilt_y = hash_u32(key_u, key_v, 71)
    h_chip_sel = hash_u32(key_u, key_v, 83)
    h_chip_pos = hash_u32(key_u, key_v, 97)
    h_chip_side = hash_u32(key_u, key_v, 109)
    h_grad_dir = hash_u32(key_u, key_v, 127)

    # -----------------------------------------------------------------------
    # 1. Brick rounded-rectangle SDF + chamfered profile + occasional chips
    # -----------------------------------------------------------------------
    # Center of brick is (1.0, 0.5). Half-extents leave a bold, readable mortar gap.
    half_gap = 0.064  # ~1.7 cm mortar joint at 13.3 cm brick width (~5.8 px)
    corner_r = 0.118  # chunky tumbled European clinker rounded corners

    qx = np.abs(lx - 1.0) - (1.0 - half_gap - corner_r)
    qy = np.abs(ly - 0.5) - (0.5 - half_gap - corner_r)
    outside = np.hypot(np.maximum(qx, 0.0), np.maximum(qy, 0.0))
    inside = np.minimum(np.maximum(qx, qy), 0.0)
    # Signed distance: negative inside brick, 0 at brick footprint edge, positive in mortar.
    sdf = outside + inside - corner_r

    # Subtle kiln-edge roughness along brick perimeter (strictly contained inside brick).
    sdf_organic = sdf + (brick_clay_var - 0.5) * 0.016

    # Occasional subtle corner/edge chips on ~18% of bricks: recessed physical indentation
    # along the brick shoulder (modulates SDF + height, no sticker dot).
    has_chip = (h_chip_sel < 0.18).astype(np.float32)
    chip_cx = np.where(h_chip_side < 0.5, 0.09 + 0.22 * h_chip_pos, 1.91 - 0.22 * h_chip_pos)
    chip_cy = np.where(h_chip_pos < 0.5, 0.05 + 0.05 * h_chip_side, 0.95 - 0.05 * h_chip_side)
    chip_dist = np.hypot((lx - chip_cx) * 0.95, (ly - chip_cy) * 1.10)
    chip_scoop = has_chip * (1.0 - smoothstep(0.03, 0.135, chip_dist))

    # Push the brick edge slightly inward where chipped so mortar & bevel follow naturally.
    sdf_chipped = sdf_organic + chip_scoop * 0.072

    # Brick mask & crisp chamfer profile:
    # - sdf_chipped >= 0.012: recessed mortar bed
    # - sdf_chipped from +0.012 down to -0.118: crisp chamfered shoulder
    # - sdf_chipped < -0.118: gently crowned flat top face
    chamfer_w = 0.130
    brick_rise = 1.0 - smoothstep(-chamfer_w, 0.012, sdf_chipped)

    # Distinct brick vs mortar mask for crisp color separation.
    brick_mask = 1.0 - smoothstep(-0.018, 0.018, sdf_chipped)

    # Gentle convex pillow crown across brick face + subtle per-brick tilt & height step.
    dx_norm = (lx - 1.0) / 0.93
    dy_norm = (ly - 0.5) / 0.43
    crown = np.clip(1.0 - 0.34 * (dx_norm * dx_norm) - 0.52 * (dy_norm * dy_norm), 0.0, 1.0)
    per_brick_h = (h_height - 0.5) * 0.14
    per_brick_tilt = ((h_tilt_x - 0.5) * dx_norm + (h_tilt_y - 0.5) * dy_norm) * 0.075

    # Broad kiln-clay surface undulation (low-frequency only, zero micro-grit).
    clay_undul = (brick_clay_var - 0.5) * 0.050

    # Mortar bed height: recessed sand bed rising slightly in seam center.
    mortar_h = 0.05 + 0.055 * mortar_sand + 0.025 * smoothstep(0.01, 0.065, np.maximum(sdf_chipped, 0.0))

    # Final continuous seamless heightfield in [0.0, ~1.0].
    brick_top_h = 0.74 + 0.11 * crown + per_brick_h + per_brick_tilt + clay_undul
    height = mortar_h * (1.0 - brick_rise) + brick_top_h * brick_rise
    height = np.clip(height, 0.0, 1.0).astype(np.float32)

    # -----------------------------------------------------------------------
    # 2. Travel-poster matte clinker brick albedo (sRGB, luma strictly 0.18..0.85)
    # -----------------------------------------------------------------------
    c_terracotta = hex_rgb(0x9E5440)  # burnt terracotta (primary)
    c_brick_red = hex_rgb(0x8C493A)   # weathered brick red
    c_ochre_clay = hex_rgb(0xAE6B4B)  # warm ochre-clay
    c_plum_clink = hex_rgb(0x6E4849)  # dusty plum-brown clinker
    c_sandy_terra = hex_rgb(0xB87A59) # sunlit sandy-terracotta accent

    # Weighted palette selection per brick for lively European clinker variety:
    # 28% burnt terracotta, 24% weathered red, 20% ochre-clay,
    # 15% dusty plum-brown clinker, 13% sunlit sandy-terracotta.
    brick_base = np.empty((n, n, 3), dtype=np.float32)
    m0 = h_palette < 0.28
    m1 = (h_palette >= 0.28) & (h_palette < 0.52)
    m2 = (h_palette >= 0.52) & (h_palette < 0.72)
    m3 = (h_palette >= 0.72) & (h_palette < 0.87)
    m4 = h_palette >= 0.87
    brick_base[m0] = c_terracotta
    brick_base[m1] = c_brick_red
    brick_base[m2] = c_ochre_clay
    brick_base[m3] = c_plum_clink
    brick_base[m4] = c_sandy_terra

    # Subtle per-brick firing tone & warmth variation + lengthwise kiln gradient.
    grad_along = np.where(h_grad_dir < 0.5, lx * 0.5, 1.0 - lx * 0.5)
    firing_grad = 1.0 + (grad_along - 0.5) * 0.085
    shade_mult = 0.94 + 0.13 * h_shade
    warm_shift = (h_warm - 0.5)[..., None] * np.array([0.045, 0.020, -0.020], dtype=np.float32)

    brick_col = brick_base * (shade_mult * firing_grad)[..., None] + warm_shift

    # Soft low-frequency clay mottling inside each brick (matte painterly, not noisy).
    brick_col *= (0.945 + 0.11 * brick_clay_var)[..., None]

    # Subtle weathered abrasion right on the recessed lip of chipped edges (blends gently
    # with the brick's own color so it never reads like a pale paint fleck).
    chip_shade = 1.0 - 0.12 * chip_scoop * (1.0 - smoothstep(-0.14, 0.0, sdf_chipped))
    brick_col *= chip_shade[..., None]

    # Crisp baked chamfer bevel highlight along the upper brick shoulder lip
    # so courses read sharply even under diffused alpine light.
    bevel_band = smoothstep(-0.165, -0.075, sdf_chipped) * (1.0 - smoothstep(-0.075, -0.012, sdf_chipped))
    bevel_hl = bevel_band * (0.11 + 0.04 * crown)
    bevel_tint = hex_rgb(0xD2A07E)
    brick_col = brick_col * (1.0 - bevel_hl[..., None]) + bevel_tint * bevel_hl[..., None]

    # Stronger contact AO along the outer drop of the bevel into the mortar joint
    # for bold travel-poster brick-to-grout separation.
    edge_ao = smoothstep(-0.062, 0.012, sdf_chipped) * 0.22
    brick_col *= (1.0 - edge_ao)[..., None]

    # Recessed mortar/sand seams (#433B39 to #574E4A): deep warm-slate sand, zero black crush.
    c_mortar_crevice = hex_rgb(0x3B3432)  # deepest crevice AO (~0.214 sRGB luma, > 0.18)
    c_mortar_dark = hex_rgb(0x433B39)
    c_mortar_light = hex_rgb(0x574E4A)

    # Crevice AO right against brick flanks, slightly lighter sandy ridge in seam center.
    seam_center = smoothstep(0.008, 0.056, sdf_chipped)
    mortar_base = c_mortar_crevice * (1.0 - seam_center[..., None]) + c_mortar_dark * seam_center[..., None]
    mortar_t = np.clip(0.18 + 0.56 * mortar_sand * seam_center, 0.0, 0.85)
    mortar_col = mortar_base * (1.0 - mortar_t[..., None]) + c_mortar_light * mortar_t[..., None]
    # Soft sunlit sand drift patches in wider seam centers.
    dust_patch = np.clip((dust_drift - 0.52) * 1.1, 0.0, 0.30) * seam_center
    mortar_col = mortar_col * (1.0 - dust_patch[..., None]) + hex_rgb(0x635953) * dust_patch[..., None]

    # Composite bricks and recessed mortar.
    albedo = mortar_col * (1.0 - brick_mask[..., None]) + brick_col * brick_mask[..., None]

    # Subtle low-frequency street weathering across the 3 m tile so a 9 m road
    # reads organically without wallpaper repetition.
    weather_val = 0.96 + 0.08 * macro_weather
    weather_warm = (macro_warmth - 0.5)[..., None] * np.array([0.020, 0.010, -0.010], dtype=np.float32)
    albedo = albedo * weather_val[..., None] + weather_warm

    # Gentle sandy dust veil in worn patches (very light, preserves bold brick contrast).
    wear_dust = np.clip((dust_drift - 0.58) * 0.22, 0.0, 0.085) * brick_mask
    albedo = albedo * (1.0 - wear_dust[..., None]) + hex_rgb(0xA98D76) * wear_dust[..., None]

    albedo = np.clip(albedo, 0.0, 1.0)

    # Strictly verify sRGB luminance stays inside [0.18, 0.85].
    luma = 0.2126 * albedo[..., 0] + 0.7152 * albedo[..., 1] + 0.0722 * albedo[..., 2]
    l_min = float(luma.min())
    l_max = float(luma.max())
    l_mean = float(luma.mean())
    if l_min < 0.185:
        scale = np.where(luma < 0.185, 0.185 / np.maximum(luma, 1e-4), 1.0)
        albedo = np.clip(albedo * scale[..., None], 0.0, 1.0)
        luma = 0.2126 * albedo[..., 0] + 0.7152 * albedo[..., 1] + 0.0722 * albedo[..., 2]
        l_min, l_max, l_mean = float(luma.min()), float(luma.max()), float(luma.mean())

    assert 0.18 <= l_min and l_max <= 0.85, (
        f"road_brick albedo sRGB luminance [{l_min:.3f}..{l_max:.3f}] outside [0.18..0.85]"
    )

    albedo_u8 = np.clip(np.rint(albedo * 255.0), 0, 255).astype(np.uint8)

    # -----------------------------------------------------------------------
    # 3. Periodic OpenGL Tangent-Space Normal Map (3x3 Scharr, +X R, +Y G, +Z B)
    # -----------------------------------------------------------------------
    # Gentle 1-pass periodic Gaussian smooth on heightfield so 45-degree bevels
    # have clean, shimmer-free slopes at 800p ride speed.
    h_pad = (
        4.0 * height
        + 2.0 * (
            np.roll(height, 1, axis=0)
            + np.roll(height, -1, axis=0)
            + np.roll(height, 1, axis=1)
            + np.roll(height, -1, axis=1)
        )
        + np.roll(np.roll(height, 1, axis=0), 1, axis=1)
        + np.roll(np.roll(height, 1, axis=0), -1, axis=1)
        + np.roll(np.roll(height, -1, axis=0), 1, axis=1)
        + np.roll(np.roll(height, -1, axis=0), -1, axis=1)
    ) / 16.0

    # Periodic 3x3 Scharr derivatives (rotationally isotropic for 45-deg bricks).
    # +col is right (+U / +X); +row is down (-V / -Y in OpenGL).
    gx = (
        3.0 * np.roll(np.roll(h_pad, 1, axis=0), -1, axis=1)
        + 10.0 * np.roll(h_pad, -1, axis=1)
        + 3.0 * np.roll(np.roll(h_pad, -1, axis=0), -1, axis=1)
        - 3.0 * np.roll(np.roll(h_pad, 1, axis=0), 1, axis=1)
        - 10.0 * np.roll(h_pad, 1, axis=1)
        - 3.0 * np.roll(np.roll(h_pad, -1, axis=0), 1, axis=1)
    ) / 32.0

    gy = (
        3.0 * np.roll(np.roll(h_pad, -1, axis=0), 1, axis=1)
        + 10.0 * np.roll(h_pad, -1, axis=0)
        + 3.0 * np.roll(np.roll(h_pad, -1, axis=0), -1, axis=1)
        - 3.0 * np.roll(np.roll(h_pad, 1, axis=0), 1, axis=1)
        - 10.0 * np.roll(h_pad, 1, axis=0)
        - 3.0 * np.roll(np.roll(h_pad, 1, axis=0), -1, axis=1)
    ) / 32.0

    # OpenGL tangent-space convention:
    #   Left slope of raised brick (dh/dcol > 0) faces -X -> R < 128
    #   Top slope of raised brick  (dh/drow > 0) faces +Y -> G > 128
    #   Flat surface -> (0, 0, 1) -> (128, 128, 255)
    normal_strength = 5.4
    nx = -gx * normal_strength
    ny = gy * normal_strength
    nz = np.ones_like(nx, dtype=np.float32)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len

    normal_rgb = np.stack([nx * 0.5 + 0.5, ny * 0.5 + 0.5, nz * 0.5 + 0.5], axis=-1)
    normal_u8 = np.clip(np.rint(normal_rgb * 255.0), 0, 255).astype(np.uint8)

    # Seam continuity self-check (difference between opposing boundary rows/cols).
    seam_albedo_h = float(np.abs(albedo[0] - albedo[-1]).mean())
    seam_albedo_v = float(np.abs(albedo[:, 0] - albedo[:, -1]).mean())
    seam_norm_h = float(np.abs(normal_rgb[0] - normal_rgb[-1]).mean())
    seam_norm_v = float(np.abs(normal_rgb[:, 0] - normal_rgb[:, -1]).mean())

    stats = {
        "luma_min": l_min,
        "luma_max": l_max,
        "luma_mean": l_mean,
        "seam_albedo_h": seam_albedo_h,
        "seam_albedo_v": seam_albedo_v,
        "seam_norm_h": seam_norm_h,
        "seam_norm_v": seam_norm_v,
    }
    return stats, albedo_u8, normal_u8


# ---------------------------------------------------------------------------
# Blender 5.3 EEVEE matte alpine daylight preview (2x2 repeat + 9 m road deck)
# ---------------------------------------------------------------------------


def _make_matte_color_mat(name: str, rgba: tuple[float, float, float, float], roughness: float = 0.95) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = roughness
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _make_brick_road_mat(albedo_path: str, normal_path: str, uv_scale: tuple[float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(f"Road_Brick_{uv_scale[0]}x{uv_scale[1]}")
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.92
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0

    tex_coord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (uv_scale[0], uv_scale[1], 1.0)
    links.new(tex_coord.outputs["UV"], mapping.inputs["Vector"])

    img_albedo = bpy.data.images.load(albedo_path, check_existing=True)
    img_albedo.colorspace_settings.name = "sRGB"
    tex_albedo = nodes.new("ShaderNodeTexImage")
    tex_albedo.image = img_albedo
    links.new(mapping.outputs["Vector"], tex_albedo.inputs["Vector"])
    links.new(tex_albedo.outputs["Color"], bsdf.inputs["Base Color"])

    img_normal = bpy.data.images.load(normal_path, check_existing=True)
    img_normal.colorspace_settings.name = "Non-Color"
    tex_normal = nodes.new("ShaderNodeTexImage")
    tex_normal.image = img_normal
    links.new(mapping.outputs["Vector"], tex_normal.inputs["Vector"])

    nmap = nodes.new("ShaderNodeNormalMap")
    nmap.space = "TANGENT"
    nmap.inputs["Strength"].default_value = 1.0
    links.new(tex_normal.outputs["Color"], nmap.inputs["Color"])
    links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for mesh in list(bpy.data.meshes):
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)


def _setup_alpine_daylight() -> None:
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0

    world = scene.world or bpy.data.worlds.new("AlpineBrickPreviewWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.58, 0.75, 0.86, 1.0)
    bg.inputs["Strength"].default_value = 0.78
    links.new(bg.outputs["Background"], out.inputs["Surface"])


def _add_sun(rot_deg: tuple[float, float, float], energy: float = 2.6) -> None:
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = energy
    sun.data.color = (1.0, 0.95, 0.86)
    sun.rotation_euler = tuple(math.radians(a) for a in rot_deg)


def _render_to_u8(cam: bpy.types.Object, rx: int, ry: int, tmp_path: str) -> np.ndarray:
    scene = bpy.context.scene
    scene.camera = cam
    scene.render.resolution_x = rx
    scene.render.resolution_y = ry
    scene.render.filepath = tmp_path
    bpy.context.view_layer.update()

    rendered = False
    for eng in ("BLENDER_EEVEE", "CYCLES"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 24
                scene.cycles.use_denoising = True
            bpy.ops.render.render(write_still=True)
            print(f"rendered panel {tmp_path} ({eng}, {rx}x{ry})")
            rendered = True
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    if not rendered:
        raise RuntimeError(f"all render engines failed for {tmp_path}")

    img = bpy.data.images.load(tmp_path)
    w, h = img.size
    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    bpy.data.images.remove(img)
    os.remove(tmp_path)
    # Blender image pixels are bottom-to-top in sRGB (from PNG); flip to top-to-bottom uint8 RGB.
    rgba = buf.reshape(h, w, 4)[::-1, :, :3]
    return np.clip(np.rint(rgba * 255.0), 0, 255).astype(np.uint8)


def render_preview_sheet(albedo_path: str, normal_path: str, out_path: str) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    tmp_left = os.path.join(PREVIEW_DIR, "_tmp_road_brick_2x2.png")
    tmp_right = os.path.join(PREVIEW_DIR, "_tmp_road_brick_deck.png")

    # --- Panel 1: Flat 2x2 tile repeat seam verification (top-down ortho) ---
    _clear_scene()
    _setup_alpine_daylight()
    # Gentle raking sun (~42 deg from upper-right) so brick bevel normals read cleanly.
    _add_sun((48.0, 12.0, -38.0), energy=2.55)

    bpy.ops.mesh.primitive_plane_add(size=6.0, location=(0.0, 0.0, 0.0))
    tile_plane = bpy.context.active_object
    tile_plane.data.materials.append(_make_brick_road_mat(albedo_path, normal_path, (2.0, 2.0)))

    # Subtle dark backing frame around the 6m x 6m 2x2 tile + tiny outer seam tick marks
    # (strictly outside the tile so the tile itself is untouched).
    frame_mat = _make_matte_color_mat("_frame", (0.09, 0.12, 0.16, 1.0), 0.96)
    tick_mat = _make_matte_color_mat("_tick", (0.95, 0.80, 0.36, 1.0), 0.92)
    bpy.ops.mesh.primitive_plane_add(size=8.0, location=(0.0, 0.0, -0.02))
    bg_plane = bpy.context.active_object
    bg_plane.data.materials.append(frame_mat)

    for loc, scale in (
        ((0.0, 3.16, 0.005), (0.06, 0.14, 0.01)),
        ((0.0, -3.16, 0.005), (0.06, 0.14, 0.01)),
        ((3.16, 0.0, 0.005), (0.14, 0.06, 0.01)),
        ((-3.16, 0.0, 0.005), (0.14, 0.06, 0.01)),
    ):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
        tick = bpy.context.active_object
        tick.scale = scale
        tick.data.materials.append(tick_mat)

    bpy.ops.object.camera_add(location=(0.0, 0.0, 12.0))
    cam_ortho = bpy.context.active_object
    cam_ortho.data.type = "ORTHO"
    cam_ortho.data.ortho_scale = 6.55
    cam_ortho.rotation_euler = (0.0, 0.0, 0.0)
    left_rgb = _render_to_u8(cam_ortho, 800, 800, tmp_left)

    # --- Panel 2: Rider's-eye perspective down a 9 m wide town brick road deck ---
    _clear_scene()
    _setup_alpine_daylight()
    # Warm morning alpine sun raking across the 9 m street so brick bevels and kerbs pop.
    _add_sun((54.0, 18.0, -42.0), energy=2.75)

    road_w = 9.0
    road_len = 27.0  # 3 tiles wide x 9 tiles long (tile_m = 3.0 m)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, road_len * 0.5 - 2.0, 0.0))
    deck = bpy.context.active_object
    deck.scale = (road_w, road_len, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    deck.data.materials.append(
        _make_brick_road_mat(albedo_path, normal_path, (road_w / TILE_M, road_len / TILE_M))
    )

    # Contrasting beveled alpine granite stone kerbs & shoulders flanking the 9 m road.
    kerb_mat = _make_matte_color_mat("_kerb_granite", (0.53, 0.55, 0.57, 1.0), 0.94)
    kerb_alt_mat = _make_matte_color_mat("_kerb_granite_alt", (0.47, 0.49, 0.52, 1.0), 0.94)
    gutter_mat = _make_matte_color_mat("_gutter_stone", (0.34, 0.37, 0.41, 1.0), 0.95)
    walk_mat = _make_matte_color_mat("_sidewalk", (0.45, 0.46, 0.48, 1.0), 0.95)
    meadow_mat = _make_matte_color_mat("_meadow", (0.36, 0.48, 0.22, 1.0), 0.96)
    ridge_mat = _make_matte_color_mat("_alpine_ridge", (0.45, 0.58, 0.68, 1.0), 0.98)

    for side in (-1.0, 1.0):
        # Flush dark stone drainage channel strip (0.30 m) separating brick from kerb
        bpy.ops.mesh.primitive_cube_add(
            size=1.0, location=(side * (road_w * 0.5 + 0.15), road_len * 0.5 - 2.0, 0.008)
        )
        g = bpy.context.active_object
        g.scale = (0.30, road_len, 0.016)
        g.data.materials.append(gutter_mat)

        # Individual chamfered granite kerbstone blocks (1.15 m long with crisp joints)
        for bi in range(23):
            by = -1.35 + bi * 1.18
            bpy.ops.mesh.primitive_cube_add(
                size=1.0, location=(side * (road_w * 0.5 + 0.43), by, 0.072)
            )
            kerb = bpy.context.active_object
            kerb.scale = (0.26, 1.14, 0.145)
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
            bev = kerb.modifiers.new("Bevel", "BEVEL")
            bev.width = 0.025
            bev.segments = 1
            kerb.data.materials.append(kerb_mat if (bi % 2 == 0) else kerb_alt_mat)

        # Stone sidewalk shoulder (1.8 m wide)
        bpy.ops.mesh.primitive_cube_add(
            size=1.0, location=(side * (road_w * 0.5 + 1.46), road_len * 0.5 - 2.0, 0.065)
        )
        walk = bpy.context.active_object
        walk.scale = (1.8, road_len, 0.13)
        walk.data.materials.append(walk_mat)

        # Subtle alpine meadow verge outside sidewalk
        bpy.ops.mesh.primitive_plane_add(
            size=1.0, location=(side * (road_w * 0.5 + 14.5), road_len * 0.5 - 2.0, 0.08)
        )
        verge = bpy.context.active_object
        verge.scale = (24.0, road_len + 16.0, 1.0)
        verge.data.materials.append(meadow_mat)

    # Soft distant alpine mountain silhouette band behind the avenue horizon for atmosphere.
    for mx, my, mr, mh in ((-18.0, 48.0, 22.0, 13.0), (14.0, 52.0, 26.0, 15.5), (0.0, 62.0, 32.0, 19.0)):
        bpy.ops.mesh.primitive_cone_add(vertices=5, radius1=mr, radius2=0.0, depth=mh, location=(mx, my, mh * 0.5 - 1.5))
        peak = bpy.context.active_object
        peak.rotation_euler = (0.0, 0.0, math.radians(22.0))
        peak.data.materials.append(ridge_mat)

    # Rider's-eye camera (~1.42 m saddle height, looking down the 9 m brick avenue).
    bpy.ops.object.camera_add(location=(-0.55, -1.25, 1.45))
    cam_persp = bpy.context.active_object
    cam_persp.data.type = "PERSP"
    cam_persp.data.lens = 30.0
    cam_persp.data.clip_end = 250.0
    target = Vector((0.0, 7.2, 0.28))
    cam_persp.rotation_euler = (target - cam_persp.location).to_track_quat("-Z", "Y").to_euler()
    right_rgb = _render_to_u8(cam_persp, 1120, 800, tmp_right)

    # Composite side-by-side preview sheet with crisp 16 px dark-ink border/divider.
    pad = 16
    h_out = 800 + 2 * pad
    w_out = 800 + 1120 + 3 * pad
    canvas = np.full((h_out, w_out, 3), (14, 20, 30), dtype=np.uint8)
    canvas[pad : pad + 800, pad : pad + 800] = left_rgb
    canvas[pad : pad + 800, pad * 2 + 800 : pad * 2 + 800 + 1120] = right_rgb
    write_png_rgb_u8(out_path, canvas)
    print(f"wrote preview sheet {out_path} ({w_out}x{h_out})")


def main() -> None:
    stats, albedo_u8, normal_u8 = generate_road_brick_maps()
    write_png_rgb_u8(ALBEDO_PATH, albedo_u8)
    write_png_rgb_u8(NORMAL_PATH, normal_u8)
    print(
        f"wrote {ALBEDO_PATH} ({TEX_SIZE}x{TEX_SIZE}, tile_m={TILE_M}, "
        f"sRGB luma min={stats['luma_min']:.4f} max={stats['luma_max']:.4f} "
        f"mean={stats['luma_mean']:.4f})"
    )
    print(
        f"wrote {NORMAL_PATH} ({TEX_SIZE}x{TEX_SIZE}, OpenGL tangent-space, "
        f"seam delta albedo=({stats['seam_albedo_h']:.4f},{stats['seam_albedo_v']:.4f}) "
        f"normal=({stats['seam_norm_h']:.4f},{stats['seam_norm_v']:.4f}))"
    )
    render_preview_sheet(ALBEDO_PATH, NORMAL_PATH, PREVIEW_PATH)


if __name__ == "__main__":
    main()
