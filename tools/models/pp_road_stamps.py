# SPDX-License-Identifier: CC0-1.0
"""Procedural 2x2 Road Wear Stamp Atlas for Penguin Pass (`road_asphalt_stamps`).

Generates a 1024x1024 RGBA stamp atlas (`road_asphalt_stamps.png`) and matching
1024x1024 OpenGL tangent-space normal map (`road_asphalt_stamps_normal.png`)
designed for rare, isolated ~10-14 m road-surface events placed once every
500 m to 1.5 km along asphalt roads (`godot/shaders/road_asphalt.gdshader`).

Quadrants (each 512x512 with generous transparent margin for clean mipmaps):
- (0, 0) Top-left:     Twin curved rubber car skid / braking tracks
- (1, 0) Top-right:    Localized alligator / spiderweb cracked asphalt patch
- (0, 1) Bottom-left:  Hand-laid asphalt repair patch with bitumen edge seal
- (1, 1) Bottom-right: Meandering branching tar-sealed cracks ("tar snakes")

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_road_stamps.py"
"""

from __future__ import annotations

import math
import os
import struct
import zlib

import numpy as np

ATLAS_PX = 1024
TILE_PX = 512
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT_DIR = os.path.join(REPO_ROOT, "godot", "assets", "penguin-pass", "textures")
ALBEDO_PATH = os.path.join(OUT_DIR, "road_asphalt_stamps.png")
NORMAL_PATH = os.path.join(OUT_DIR, "road_asphalt_stamps_normal.png")


def write_png(path: str, arr: np.ndarray) -> None:
    """Write an (H, W, C) uint8 array (C=3 RGB or C=4 RGBA) as a PNG."""
    h, w, c = arr.shape
    assert c in (3, 4)
    color_type = 2 if c == 3 else 6
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw.extend(arr[y].tobytes())
    compressed = zlib.compress(bytes(raw), level=6)

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, color_type, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", compressed)
        + chunk(b"IEND", b"")
    )
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)


def smoothstep(e0: float | np.ndarray, e1: float | np.ndarray, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / np.maximum(e1 - e0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def value_noise(x: np.ndarray, y: np.ndarray, seed: int) -> np.ndarray:
    ix = np.floor(x).astype(np.int64)
    iy = np.floor(y).astype(np.int64)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)

    def h2(gx: np.ndarray, gy: np.ndarray) -> np.ndarray:
        n = (gx * 374761393 + gy * 668265263 + seed * 1442695041) & 0xFFFFFFFF
        n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
        return ((n ^ (n >> 16)) & 0xFFFF).astype(np.float32) / 65535.0

    a = h2(ix, iy)
    b = h2(ix + 1, iy)
    c = h2(ix, iy + 1)
    d = h2(ix + 1, iy + 1)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def fbm(x: np.ndarray, y: np.ndarray, seed: int, octaves: int = 4) -> np.ndarray:
    val = np.zeros_like(x, dtype=np.float32)
    amp = 0.55
    freq = 1.0
    norm = 0.0
    for i in range(octaves):
        val += value_noise(x * freq, y * freq, seed + i * 31) * amp
        norm += amp
        freq *= 2.03
        amp *= 0.5
    return val / norm


def tile_grid() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Normalized [0, 1] x, y coordinates and a clean border fade mask."""
    lin = (np.arange(TILE_PX, dtype=np.float32) + 0.5) / TILE_PX
    xx, yy = np.meshgrid(lin, lin)
    margin = (
        smoothstep(0.03, 0.11, xx)
        * (1.0 - smoothstep(0.89, 0.97, xx))
        * smoothstep(0.03, 0.11, yy)
        * (1.0 - smoothstep(0.89, 0.97, yy))
    )
    return xx, yy, margin


def build_skid_tracks() -> tuple[np.ndarray, np.ndarray]:
    """Quadrant (0, 0): twin gently curved rubber braking skid marks sized for one 2.35 m lane."""
    xx, yy, margin = tile_grid()
    # Gentle braking drift confined cleanly inside a single lane
    curve = 0.50 + 0.065 * np.sin((yy - 0.12) * math.pi * 1.15) - 0.025 * (yy - 0.5)
    # Realistic car track spacing (~1.38 m out of 2.35 m lane stamp width -> half_track ~0.294)
    half_track = 0.294
    d_left = np.abs(xx - (curve - half_track))
    d_right = np.abs(xx - (curve + half_track))

    # Each tire ~0.23 m wide (half-width ~0.049 in 2.35 m lane tile)
    tire_hw = 0.049
    w_left = 1.0 - smoothstep(tire_hw * 0.58, tire_hw * 1.12, d_left)
    w_right = 1.0 - smoothstep(tire_hw * 0.58, tire_hw * 1.12, d_right)

    # Subtle longitudinal tire-rib striations + rubber chatter
    rib_l = 0.78 + 0.22 * np.cos((xx - (curve - half_track)) / tire_hw * math.pi * 5.0)
    rib_r = 0.78 + 0.22 * np.cos((xx - (curve + half_track)) / tire_hw * math.pi * 5.0)
    chatter = 0.80 + 0.20 * fbm(xx * 18.0, yy * 34.0, seed=101, octaves=3)
    grit = 0.84 + 0.16 * value_noise(xx * 55.0, yy * 95.0, seed=109)

    # Realistic braking envelope: sharp lockup near bottom-mid, long feathered fade out
    env_l = smoothstep(0.06, 0.22, yy) * (1.0 - smoothstep(0.72, 0.94, yy))
    env_r = smoothstep(0.09, 0.25, yy) * (1.0 - smoothstep(0.69, 0.92, yy))
    # Slight pressure surge near lockup peak
    peak = 0.78 + 0.22 * np.exp(-((yy - 0.38) / 0.20) ** 2)

    alpha = np.clip(
        np.maximum(w_left * rib_l * env_l, w_right * rib_r * env_r)
        * chatter
        * grit
        * peak
        * 0.94
        * margin,
        0.0,
        0.92,
    )

    # Deep burnt rubber (sRGB ~0.075..0.11 so skid marks contrast crisply on charcoal asphalt)
    tone = 0.078 + 0.028 * chatter
    rgba = np.zeros((TILE_PX, TILE_PX, 4), dtype=np.float32)
    rgba[:, :, 0] = tone * 0.98
    rgba[:, :, 1] = tone * 0.99
    rgba[:, :, 2] = tone * 1.04
    rgba[:, :, 3] = alpha
    # Very faint negative height (polished tire scrub)
    height = -alpha * 0.08
    return rgba, height


def build_crack_web() -> tuple[np.ndarray, np.ndarray]:
    """Quadrant (1, 0): localized alligator / spiderweb cracking patch."""
    xx, yy, margin = tile_grid()
    # Irregular localized patch in the middle of the tile
    wx = (fbm(xx * 4.5, yy * 4.5, seed=201, octaves=3) - 0.5) * 0.14
    wy = (fbm(xx * 4.5, yy * 4.5, seed=213, octaves=3) - 0.5) * 0.14
    rad = np.sqrt(((xx - 0.50 + wx) / 0.30) ** 2 + ((yy - 0.50 + wy) / 0.34) ** 2)
    patch_env = (1.0 - smoothstep(0.55, 1.0, rad)) * margin

    # Multi-scale domain-warped Voronoi edge distance for authentic alligator cracking
    rng = np.random.default_rng(2026)
    pts_x = rng.uniform(0.12, 0.88, size=34).astype(np.float32)
    pts_y = rng.uniform(0.10, 0.90, size=34).astype(np.float32)

    px = xx + (fbm(xx * 9.0, yy * 9.0, seed=229, octaves=3) - 0.5) * 0.045
    py = yy + (fbm(xx * 9.0, yy * 9.0, seed=241, octaves=3) - 0.5) * 0.045

    d1 = np.full_like(xx, 10.0)
    d2 = np.full_like(xx, 10.0)
    for cx, cy in zip(pts_x, pts_y):
        dist = np.sqrt((px - cx) ** 2 + ((py - cy) * 1.35) ** 2)
        closer = dist < d1
        d2 = np.where(closer, d1, np.minimum(d2, dist))
        d1 = np.where(closer, dist, d1)

    edge_dist = d2 - d1
    w_var = 0.0072 + 0.0055 * fbm(xx * 14.0, yy * 14.0, seed=251, octaves=2)
    crack_core = (1.0 - smoothstep(w_var * 0.45, w_var * 1.35, edge_dist)) * patch_env
    crack_lip = (
        (1.0 - smoothstep(w_var * 1.1, w_var * 3.2, edge_dist))
        * (1.0 - crack_core)
        * patch_env
    )

    # Slight dusty weathering inside the cracked zone
    dust = (
        smoothstep(0.35, 0.85, fbm(xx * 16.0, yy * 16.0, seed=263, octaves=3))
        * patch_env
        * 0.26
    )

    # Combine dark fissure + pale weathered aggregate lip
    alpha = np.clip(np.maximum(crack_core * 0.95, np.maximum(crack_lip * 0.56, dust)), 0.0, 0.95)
    col_core = np.array([0.085, 0.090, 0.105], dtype=np.float32)
    col_lip = np.array([0.58, 0.57, 0.54], dtype=np.float32)

    w_core = crack_core / np.maximum(crack_core + crack_lip * 0.6 + dust * 0.5, 1e-5)
    rgba = np.zeros((TILE_PX, TILE_PX, 4), dtype=np.float32)
    for ch in range(3):
        rgba[:, :, ch] = col_lip[ch] * (1.0 - w_core) + col_core[ch] * w_core
    rgba[:, :, 3] = alpha

    height = -crack_core * 0.85 + crack_lip * 0.16
    return rgba, height


def build_repair_patch() -> tuple[np.ndarray, np.ndarray]:
    """Quadrant (0, 1): one clean hand-laid tarmac repair slab with bitumen seal."""
    xx, yy, margin = tile_grid()
    # Irregular hand-cut rectangle tucked cleanly inside tile
    wobble = (fbm(xx * 8.0, yy * 8.0, seed=307, octaves=3) - 0.5) * 0.024
    # Rounded box SDF centered at (0.50, 0.50), half-extents (0.27, 0.32)
    qx = np.abs(xx - 0.50) - 0.25 + wobble
    qy = np.abs(yy - 0.50) - 0.30 + wobble
    sdf = (
        np.sqrt(np.maximum(qx, 0.0) ** 2 + np.maximum(qy, 0.0) ** 2)
        + np.minimum(np.maximum(qx, qy), 0.0)
        - 0.025
    )

    interior = (1.0 - smoothstep(-0.008, 0.012, sdf)) * margin
    # Glossy dark bitumen sealer ribbon around cut perimeter (~4-6 cm wide)
    seam_w = 0.013 + 0.005 * fbm(xx * 18.0, yy * 18.0, seed=313, octaves=2)
    seam = np.exp(-((sdf) / seam_w) ** 2) * margin

    grain = fbm(xx * 38.0, yy * 64.0, seed=331, octaves=3)
    roller = 0.96 + 0.04 * np.sin(xx * math.pi * 14.0 + grain * 1.4)

    # Fresh darker patch tarmac inside, darker glossy bitumen on seam
    patch_col = np.stack(
        [
            (0.135 + 0.032 * grain) * roller,
            (0.142 + 0.032 * grain) * roller,
            (0.158 + 0.032 * grain) * roller,
        ],
        axis=-1,
    )
    seam_col = np.array([0.070, 0.075, 0.088], dtype=np.float32)

    seam_mix = np.clip(seam * 1.15, 0.0, 1.0)
    rgba = np.zeros((TILE_PX, TILE_PX, 4), dtype=np.float32)
    for ch in range(3):
        rgba[:, :, ch] = patch_col[:, :, ch] * (1.0 - seam_mix) + seam_col[ch] * seam_mix
    rgba[:, :, 3] = np.clip(np.maximum(interior * 0.84, seam * 0.95), 0.0, 0.95)

    # Subtle raised slab + bitumen bead at edge
    height = interior * (0.14 + 0.06 * grain) + seam * 0.34
    return rgba, height


def build_tar_snakes() -> tuple[np.ndarray, np.ndarray]:
    """Quadrant (1, 1): organic meandering branching tar-sealed thermal cracks."""
    xx, yy, margin = tile_grid()
    # Two primary meandering cracks + two short diagonal forks, feathered cleanly at ends
    w1 = (fbm(xx * 4.2, yy * 4.2, seed=401, octaves=3) - 0.5) * 0.16
    w2 = (fbm(xx * 5.0, yy * 5.0, seed=419, octaves=3) - 0.5) * 0.14

    # Crack 1: meandering lengthwise-diagonal crack across middle
    c1_x = 0.44 + 0.14 * np.sin((yy - 0.1) * math.pi * 1.6) + w1
    d1 = np.abs(xx - c1_x)
    e1 = smoothstep(0.08, 0.22, yy) * (1.0 - smoothstep(0.76, 0.92, yy))

    # Crack 2: fork branching off crack 1 toward right
    c2_x = c1_x + np.maximum(yy - 0.34, 0.0) * 0.58 + w2 * 0.6
    d2 = np.abs(xx - c2_x)
    e2 = smoothstep(0.32, 0.42, yy) * (1.0 - smoothstep(0.70, 0.84, yy))

    # Crack 3: transverse/diagonal crack crossing left-to-right near upper-mid
    c3_y = 0.52 - (xx - 0.5) * 0.48 + w2 * 0.8
    d3 = np.abs(yy - c3_y) * 1.4
    e3 = smoothstep(0.14, 0.28, xx) * (1.0 - smoothstep(0.72, 0.88, xx))

    bw = 0.0115 + 0.0050 * fbm(xx * 16.0, yy * 24.0, seed=433, octaves=2)
    t1 = (1.0 - smoothstep(bw * 0.55, bw * 1.45, d1)) * e1
    t2 = (1.0 - smoothstep(bw * 0.45, bw * 1.30, d2)) * e2 * 0.88
    t3 = (1.0 - smoothstep(bw * 0.50, bw * 1.35, d3)) * e3 * 0.92

    tar = np.clip(np.maximum(t1, np.maximum(t2, t3)), 0.0, 1.0) * margin

    # Subtle pale dusty halo right beside the tar bead so it stays legible in shade
    h1 = (1.0 - smoothstep(bw * 1.2, bw * 3.2, d1)) * e1
    h2 = (1.0 - smoothstep(bw * 1.1, bw * 3.0, d2)) * e2
    h3 = (1.0 - smoothstep(bw * 1.1, bw * 3.0, d3)) * e3
    halo = np.clip(np.maximum(h1, np.maximum(h2, h3)), 0.0, 1.0) * (1.0 - tar) * margin

    alpha = np.clip(np.maximum(tar * 0.94, halo * 0.44), 0.0, 0.95)
    col_tar = np.array([0.075, 0.080, 0.095], dtype=np.float32)
    col_halo = np.array([0.55, 0.54, 0.51], dtype=np.float32)
    w_tar = tar / np.maximum(tar + halo * 0.5, 1e-5)

    rgba = np.zeros((TILE_PX, TILE_PX, 4), dtype=np.float32)
    for ch in range(3):
        rgba[:, :, ch] = col_halo[ch] * (1.0 - w_tar) + col_tar[ch] * w_tar
    rgba[:, :, 3] = alpha

    # Slightly raised glossy tar bead with recessed micro-groove down the centre
    height = tar * 0.42 - np.clip(tar - 0.72, 0.0, 1.0) * 0.55
    return rgba, height


def height_to_normal(height: np.ndarray, strength: float = 4.2) -> np.ndarray:
    """Convert scalar heightfield to OpenGL tangent-space RGB normal map."""
    padded = np.pad(height, 1, mode="edge")
    # 3x3 Sobel gradients
    gx = (
        (padded[:-2, 2:] + 2.0 * padded[1:-1, 2:] + padded[2:, 2:])
        - (padded[:-2, :-2] + 2.0 * padded[1:-1, :-2] + padded[2:, :-2])
    ) * 0.125
    gy = (
        (padded[2:, :-2] + 2.0 * padded[2:, 1:-1] + padded[2:, 2:])
        - (padded[:-2, :-2] + 2.0 * padded[:-2, 1:-1] + padded[:-2, 2:])
    ) * 0.125
    # OpenGL normal convention: +X right, +Y up (invert image-Y), +Z out
    nx = -gx * strength
    ny = gy * strength
    nz = np.ones_like(height, dtype=np.float32)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    rgb = np.stack(
        [
            (nx * inv_len) * 0.5 + 0.5,
            (ny * inv_len) * 0.5 + 0.5,
            (nz * inv_len) * 0.5 + 0.5,
        ],
        axis=-1,
    )
    return np.clip(np.round(rgb * 255.0), 0, 255).astype(np.uint8)


def main() -> None:
    atlas = np.zeros((ATLAS_PX, ATLAS_PX, 4), dtype=np.float32)
    normals = np.full((ATLAS_PX, ATLAS_PX, 3), 128, dtype=np.uint8)
    normals[:, :, 2] = 255

    quadrants = [
        (0, 0, build_skid_tracks()),
        (0, 1, build_crack_web()),
        (1, 0, build_repair_patch()),
        (1, 1, build_tar_snakes()),
    ]
    for row, col, (rgba, height) in quadrants:
        y0, y1 = row * TILE_PX, (row + 1) * TILE_PX
        x0, x1 = col * TILE_PX, (col + 1) * TILE_PX
        atlas[y0:y1, x0:x1] = rgba
        normals[y0:y1, x0:x1] = height_to_normal(height, strength=4.2)

    atlas_u8 = np.clip(np.round(atlas * 255.0), 0, 255).astype(np.uint8)
    write_png(ALBEDO_PATH, atlas_u8)
    write_png(NORMAL_PATH, normals)
    print(f"Wrote {ALBEDO_PATH} ({ATLAS_PX}x{ATLAS_PX} RGBA) and {NORMAL_PATH} ({ATLAS_PX}x{ATLAS_PX} RGB)")


if __name__ == "__main__":
    main()
