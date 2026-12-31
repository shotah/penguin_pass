# SPDX-License-Identifier: CC0-1.0
"""Generate 4 seamless stylized 1024x1024 triplanar cliff albedo + normal map pairs.

Produces material-named cliff textures in `godot/assets/penguin-pass/textures/`
for game-wide triplanar cliff shading in `godot/shaders/terrain.gdshader`:

1. `cliff_granite.png` + `cliff_granite_normal.png`:
   Cleaved angular alpine granite blocks, diagonal fracture joints, subtle lichen seams.
2. `cliff_sandstone.png` + `cliff_sandstone_normal.png`:
   Stratified desert mesa sandstone beds, eroded horizontal ledges, vertical canyon joints.
3. `cliff_karst.png` + `cliff_karst_normal.png`:
   Vertically fluted tropical karst limestone ribs, dissolution pockets, mossy horizontal seams.
4. `cliff_basalt.png` + `cliff_basalt_normal.png`:
   Columnar volcanic basalt prism joints, cross-fracture ledges, dark vesicular scoria grain.

Also renders a 2x4 verification contact sheet at `tools/models/previews/pp_cliff_textures.png`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_cliff_textures.py"
"""

from __future__ import annotations

import math
import os

import bpy
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
SIZE = 1024


def _periodic_noise(n: int, fx: int, fy: int, seed: int) -> np.ndarray:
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
    sx = tx * tx * (3.0 - 2.0 * tx)
    sy = ty * ty * (3.0 - 2.0 * ty)

    g00 = grid[np.ix_(y0, x0)]
    g10 = grid[np.ix_(y0, x1)]
    g01 = grid[np.ix_(y1, x0)]
    g11 = grid[np.ix_(y1, x1)]
    top = g00 * (1.0 - sx[None, :]) + g10 * sx[None, :]
    bot = g01 * (1.0 - sx[None, :]) + g11 * sx[None, :]
    return top * (1.0 - sy[:, None]) + bot * sy[:, None]


def _fbm(n: int, fx: int, fy: int, octaves: int, seed: int, persistence: float = 0.5) -> np.ndarray:
    acc = np.zeros((n, n), dtype=np.float32)
    amp = 1.0
    norm = 0.0
    cx, cy = fx, fy
    for i in range(octaves):
        acc += amp * _periodic_noise(n, cx, cy, seed + i * 37)
        norm += amp
        amp *= persistence
        cx *= 2
        cy *= 2
    return acc / norm


def _voronoi_cracks(
    n: int,
    cells_x: int,
    cells_y: int,
    seed: int,
    jitter: float = 0.78,
    warp_x: np.ndarray | None = None,
    warp_y: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Periodic 2D Voronoi returning (f2_minus_f1_edge_dist, cell_id_value, f1_dist)."""
    rng = np.random.default_rng(seed)
    pts_x = (np.arange(cells_x)[None, :] + 0.5 + (rng.random((cells_y, cells_x)) - 0.5) * jitter).astype(np.float32)
    pts_y = (np.arange(cells_y)[:, None] + 0.5 + (rng.random((cells_y, cells_x)) - 0.5) * jitter).astype(np.float32)
    cell_val = rng.random((cells_y, cells_x), dtype=np.float32)

    u = np.linspace(0.0, float(cells_x), n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, float(cells_y), n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)
    if warp_x is not None:
        uu = (uu + warp_x) % cells_x
    if warp_y is not None:
        vv = (vv + warp_y) % cells_y

    ix = np.floor(uu).astype(np.int32)
    iy = np.floor(vv).astype(np.int32)

    d1 = np.full((n, n), 1e9, dtype=np.float32)
    d2 = np.full((n, n), 1e9, dtype=np.float32)
    best_val = np.zeros((n, n), dtype=np.float32)

    for dy in (-1, 0, 1):
        ny = (iy + dy) % cells_y
        off_y = np.floor((iy + dy) / cells_y).astype(np.float32) * cells_y
        for dx in (-1, 0, 1):
            nx = (ix + dx) % cells_x
            off_x = np.floor((ix + dx) / cells_x).astype(np.float32) * cells_x
            px = pts_x[ny, nx] + off_x
            py = pts_y[ny, nx] + off_y
            dist = np.hypot(uu - px, vv - py)
            lt1 = dist < d1
            lt2 = (~lt1) & (dist < d2)
            d2 = np.where(lt1, d1, np.where(lt2, dist, d2))
            d1 = np.where(lt1, dist, d1)
            best_val = np.where(lt1, cell_val[ny, nx], best_val)

    edge = np.clip(d2 - d1, 0.0, 1.0)
    return edge, best_val, d1


def _smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _height_to_normal(height: np.ndarray, strength: float = 3.2) -> np.ndarray:
    """Convert periodic scalar height [0..1] to OpenGL tangent-space RGB normal map [0..1]."""
    # Sobel-like periodic gradient for smooth, shimmer-free stylized bevels
    h_xm = np.roll(height, 1, axis=1)
    h_xp = np.roll(height, -1, axis=1)
    h_ym = np.roll(height, 1, axis=0)
    h_yp = np.roll(height, -1, axis=0)

    # Box-filter slightly (1-2-1) perpendicular to derivative to avoid 800p pixel-level buzz
    dx = ((np.roll(h_xp, 1, axis=0) + 2.0 * h_xp + np.roll(h_xp, -1, axis=0))
          - (np.roll(h_xm, 1, axis=0) + 2.0 * h_xm + np.roll(h_xm, -1, axis=0))) * 0.125
    dy = ((np.roll(h_yp, 1, axis=1) + 2.0 * h_yp + np.roll(h_yp, -1, axis=1))
          - (np.roll(h_ym, 1, axis=1) + 2.0 * h_ym + np.roll(h_ym, -1, axis=1))) * 0.125

    # OpenGL normal space: +X right, +Y up (array row 0 is bottom in Blender image buffer)
    nx = -dx * strength
    ny = -dy * strength
    nz = np.ones_like(height)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgb = np.stack([nx * inv_len * 0.5 + 0.5, ny * inv_len * 0.5 + 0.5, nz * inv_len * 0.5 + 0.5], axis=-1)
    return np.clip(rgb, 0.0, 1.0)


def _save_png(rgb: np.ndarray, path: str, non_color: bool = False) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w, _ = rgb.shape
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = np.clip(rgb, 0.0, 1.0)
    img = bpy.data.images.new(os.path.basename(path), width=w, height=h, alpha=False)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    else:
        img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def make_granite() -> tuple[np.ndarray, np.ndarray]:
    """Cleaved angular alpine granite blocks & fracture planes."""
    wx = (_fbm(SIZE, 4, 4, 3, 101) - 0.5) * 1.15
    wy = (_fbm(SIZE, 4, 4, 3, 107) - 0.5) * 1.15
    edge_big, cell_big, _ = _voronoi_cracks(SIZE, 5, 5, 11, jitter=0.82, warp_x=wx, warp_y=wy)
    edge_med, cell_med, _ = _voronoi_cracks(SIZE, 11, 11, 23, jitter=0.80, warp_x=wx * 1.5, warp_y=wy * 1.5)

    broad = _fbm(SIZE, 6, 6, 4, 31, 0.52)
    grain = _fbm(SIZE, 20, 20, 3, 47, 0.48)

    crack_big = _smoothstep(0.015, 0.11, edge_big)
    crack_med = _smoothstep(0.012, 0.085, edge_med)
    # Stepped cleaved facet plateaus with crisp beveled edges
    facet_h = (0.35 + 0.45 * cell_big + 0.20 * cell_med) * (0.28 + 0.72 * crack_big) * (0.62 + 0.38 * crack_med)
    height = np.clip(facet_h * 0.76 + broad * 0.18 + grain * 0.06, 0.0, 1.0)

    # Neutral cool-slate granite albedo (mid-tone ~0.48..0.82 sRGB, cracks >= 0.24)
    val = 0.26 + 0.54 * height + 0.06 * (cell_big - 0.5)
    r = np.clip(val * 0.96, 0.22, 0.86)
    g = np.clip(val * 0.99, 0.23, 0.87)
    b = np.clip(val * 1.05, 0.25, 0.90)
    # Subtle warm mineral/lichen highlight on upper block shoulders
    ridge = _smoothstep(0.65, 0.92, height) * (1.0 - crack_med * 0.3)
    r = np.clip(r + ridge * 0.04, 0.22, 0.88)
    g = np.clip(g + ridge * 0.03, 0.23, 0.88)
    albedo = np.stack([r, g, b], axis=-1)
    normal = _height_to_normal(height, strength=7.5)
    return albedo, normal


def make_sandstone() -> tuple[np.ndarray, np.ndarray]:
    """Stratified desert sandstone beds with eroded horizontal ledges and vertical joints."""
    v = np.linspace(0.0, 1.0, SIZE, endpoint=False, dtype=np.float32)[:, None]
    u = np.linspace(0.0, 1.0, SIZE, endpoint=False, dtype=np.float32)[None, :]
    warp_v = (_fbm(SIZE, 4, 4, 3, 211) - 0.5) * 0.085
    vw = (v + warp_v) % 1.0

    # Non-uniform geological strata shelves (varied bed thicknesses, never periodic zebra stripes)
    bed_noise = _periodic_noise(SIZE, 1, 14, 223)
    bed_fine = _periodic_noise(SIZE, 2, 28, 229)
    # Horizontal overhang crevices where softer shale beds erode under harder sandstone caps
    strata_edge = np.abs(np.roll(bed_noise, -3, axis=0) - bed_noise)
    ledge_cut = 1.0 - _smoothstep(0.08, 0.32, strata_edge)

    # Subtle broad vertical canyon fracture joints (calm, not busy spiderweb)
    wx = (_fbm(SIZE, 3, 3, 2, 233) - 0.5) * 0.75
    wy = (_fbm(SIZE, 3, 3, 2, 239) - 0.5) * 0.45
    joint_edge, cell_v, _ = _voronoi_cracks(SIZE, 4, 6, 241, jitter=0.72, warp_x=wx, warp_y=wy)
    joint_mask = _smoothstep(0.012, 0.085, joint_edge)

    grain = _fbm(SIZE, 12, 20, 3, 251, 0.46)
    height = np.clip((0.36 + 0.44 * bed_noise + 0.14 * bed_fine + 0.06 * cell_v) * (0.44 + 0.56 * ledge_cut) * (0.76 + 0.24 * joint_mask) * 0.88 + grain * 0.12, 0.0, 1.0)

    # Warm neutral sandstone modulation (rich cream-ochre beds vs deeper terracotta crevices)
    warm = 0.28 + 0.54 * height
    strata_hue = _smoothstep(0.25, 0.78, bed_noise)
    r = np.clip(warm * (1.06 + 0.08 * strata_hue), 0.26, 0.88)
    g = np.clip(warm * (0.94 + 0.04 * strata_hue), 0.22, 0.84)
    b = np.clip(warm * (0.82 - 0.04 * strata_hue), 0.19, 0.76)
    albedo = np.stack([r, g, b], axis=-1)
    normal = _height_to_normal(height, strength=7.2)
    return albedo, normal


def make_karst() -> tuple[np.ndarray, np.ndarray]:
    """Vertically fluted tropical karst limestone ribs with mossy dissolution pockets."""
    wx = (_fbm(SIZE, 6, 4, 3, 307) - 0.5) * 0.95
    wy = (_fbm(SIZE, 4, 6, 3, 311) - 0.5) * 1.10
    # Tall vertical karst ribs (more horizontal cells than vertical)
    rib_edge, rib_cell, _ = _voronoi_cracks(SIZE, 9, 4, 313, jitter=0.72, warp_x=wx, warp_y=wy)
    pocket_edge, _, _ = _voronoi_cracks(SIZE, 14, 10, 317, jitter=0.82, warp_x=wx * 1.2, warp_y=wy * 1.2)

    flute = _fbm(SIZE, 12, 4, 4, 331, 0.52)
    grain = _fbm(SIZE, 20, 18, 3, 337, 0.48)
    rib_cut = _smoothstep(0.015, 0.11, rib_edge)
    pocket_cut = _smoothstep(0.015, 0.095, pocket_edge)

    height = np.clip((0.32 + 0.44 * rib_cell + 0.24 * flute) * (0.36 + 0.64 * rib_cut) * (0.68 + 0.32 * pocket_cut) * 0.86 + grain * 0.14, 0.0, 1.0)

    # Weathered cool grey-green karst limestone with moss nestled in sheltered seams
    val = 0.27 + 0.52 * height
    moss_seams = (1.0 - rib_cut) * _smoothstep(0.35, 0.72, flute) * 0.55
    r = np.clip(val * 0.94 - moss_seams * 0.08, 0.20, 0.85)
    g = np.clip(val * 1.02 + moss_seams * 0.05, 0.23, 0.87)
    b = np.clip(val * 0.95 - moss_seams * 0.06, 0.21, 0.84)
    albedo = np.stack([r, g, b], axis=-1)
    normal = _height_to_normal(height, strength=7.5)
    return albedo, normal


def make_basalt() -> tuple[np.ndarray, np.ndarray]:
    """Tall cleaved columnar volcanic basalt ribs, fractured joints, and scoria grain."""
    wx = (_fbm(SIZE, 4, 3, 2, 401) - 0.5) * 0.65
    wy = (_fbm(SIZE, 3, 5, 2, 409) - 0.5) * 0.85
    # Tall dramatic vertical volcanic basalt columns (2.5x taller than wide so they read as columns, never bricks!)
    col_edge, col_cell, _ = _voronoi_cracks(SIZE, 10, 3, 419, jitter=0.68, warp_x=wx, warp_y=wy)
    cross_edge, cross_cell, _ = _voronoi_cracks(SIZE, 5, 6, 421, jitter=0.82, warp_x=wx * 1.1, warp_y=wy * 1.1)

    scoria = _fbm(SIZE, 12, 12, 4, 431, 0.50)
    vesicles = _smoothstep(0.66, 0.88, _fbm(SIZE, 28, 28, 2, 433, 0.50))

    col_cut = _smoothstep(0.015, 0.105, col_edge)
    cross_cut = _smoothstep(0.015, 0.095, cross_edge)
    height = np.clip(
        (0.36 + 0.44 * col_cell + 0.20 * cross_cell) * (0.32 + 0.68 * col_cut) * (0.68 + 0.32 * cross_cut) * 0.86
        + scoria * 0.14
        - vesicles * 0.06,
        0.0,
        1.0,
    )

    # Rich dark-to-mid charcoal-slate basalt modulation (keeps >= 0.24 sRGB so shadows never crush)
    val = 0.25 + 0.53 * height
    oxidized = _smoothstep(0.55, 0.85, scoria) * 0.14
    r = np.clip(val * (0.96 + oxidized * 1.15), 0.21, 0.85)
    g = np.clip(val * (0.97 + oxidized * 0.25), 0.21, 0.84)
    b = np.clip(val * (1.03 - oxidized * 0.35), 0.22, 0.86)
    albedo = np.stack([r, g, b], axis=-1)
    normal = _height_to_normal(height, strength=8.0)
    return albedo, normal


def main() -> None:
    sets = [
        ("cliff_granite", make_granite()),
        ("cliff_sandstone", make_sandstone()),
        ("cliff_karst", make_karst()),
        ("cliff_basalt", make_basalt()),
    ]
    panels_top = []
    panels_bot = []
    thumb = 384
    step = SIZE // thumb
    for name, (albedo, normal) in sets:
        a_path = os.path.join(TEX_DIR, f"{name}.png")
        n_path = os.path.join(TEX_DIR, f"{name}_normal.png")
        _save_png(albedo, a_path, non_color=False)
        _save_png(normal, n_path, non_color=True)
        print(f"wrote {name}.png (lum {albedo.mean():.3f}, range {albedo.min():.3f}..{albedo.max():.3f}) + {name}_normal.png")
        # Downsample cleanly for 2x4 preview sheet (top row albedo, bottom row normal)
        panels_top.append(albedo[::step, ::step][:thumb, :thumb])
        panels_bot.append(normal[::step, ::step][:thumb, :thumb])

    sheet = np.vstack([np.hstack(panels_bot), np.hstack(panels_top)])
    _save_png(sheet, os.path.join(PREVIEW_DIR, "pp_cliff_textures.png"), non_color=False)
    print(f"wrote preview {os.path.join(PREVIEW_DIR, 'pp_cliff_textures.png')}")


if __name__ == "__main__":
    main()
