# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized travel-poster Dirt Road texture pair (road_dirt).

Authored for Penguin Pass forest/valley dirt roads, farm lanes, and rugged
backroads. Generates deterministic, strictly seamless 1024x1024 albedo and
OpenGL tangent-space normal maps representing tile_m = 4.0 m x 4.0 m, plus a
side-by-side matte alpine daylight EEVEE preview sheet:

Outputs:
- godot/assets/penguin-pass/textures/road_dirt.png         (1024x1024 sRGB PNG)
- godot/assets/penguin-pass/textures/road_dirt_normal.png  (1024x1024 linear OpenGL normal PNG)
- tools/models/previews/pp_road_dirt.png                   (2x2 seam check + 9 m rider's-eye deck)

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_road_dirt.py"
"""

from __future__ import annotations

import math
import os
import struct
import sys
import tempfile
import zlib

import bmesh
import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

TEX_SIZE = 1024
TILE_M = 4.0

ALBEDO_PATH = os.path.join(TEX_DIR, "road_dirt.png")
NORMAL_PATH = os.path.join(TEX_DIR, "road_dirt_normal.png")
PREVIEW_PATH = os.path.join(PREVIEW_DIR, "pp_road_dirt.png")


# ---------------------------------------------------------------------------
# Exact PNG I/O (zero accidental gamma conversion on sRGB or linear normals)
# ---------------------------------------------------------------------------


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag)
    crc = zlib.crc32(data, crc) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def write_png_rgb_u8(path: str, rgb_u8: np.ndarray) -> None:
    """Write an exact 8-bit RGB PNG atomically (row 0 = top of image)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w, c = rgb_u8.shape
    assert c == 3 and rgb_u8.dtype == np.uint8
    raw_rows = np.empty((h, 1 + w * 3), dtype=np.uint8)
    raw_rows[:, 0] = 0  # PNG filter type 0 (None)
    raw_rows[:, 1:] = rgb_u8.reshape(h, w * 3)
    compressed = zlib.compress(raw_rows.tobytes(), level=6)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(png_bytes)
    os.replace(tmp, path)


def read_blender_png_rgb_u8(path: str) -> np.ndarray:
    """Read a Blender-rendered PNG via bpy.data.images into top-down RGB uint8."""
    img = bpy.data.images.load(path, check_existing=False)
    try:
        w, h = img.size[0], img.size[1]
        buf = np.empty(w * h * 4, dtype=np.float32)
        img.pixels.foreach_get(buf)
        rgba = buf.reshape((h, w, 4))
        rgb = np.clip(rgba[::-1, :, :3] * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8)
        return rgb
    finally:
        bpy.data.images.remove(img)


# ---------------------------------------------------------------------------
# Strictly periodic 2D procedural primitives (u = across road, v = along road)
# Axis 0 is v in [0, 1) (bottom to top), axis 1 is u in [0, 1) (left to right).
# ---------------------------------------------------------------------------


def _hex_rgb(h: str) -> np.ndarray:
    h = h.lstrip("#")
    return np.array(
        [int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0],
        dtype=np.float32,
    )


def _smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _periodic_value_noise(
    u: np.ndarray, v: np.ndarray, fx: int, fy: int, seed: int
) -> np.ndarray:
    """C2 quintic-interpolated strictly periodic value noise on [0,1)^2."""
    rng = np.random.default_rng(seed)
    grid = rng.random((fy, fx), dtype=np.float32)
    gx = (u % 1.0) * fx
    gy = (v % 1.0) * fy
    x0 = np.floor(gx).astype(np.int32) % fx
    y0 = np.floor(gy).astype(np.int32) % fy
    x1 = (x0 + 1) % fx
    y1 = (y0 + 1) % fy
    tx = gx - np.floor(gx)
    ty = gy - np.floor(gy)
    sx = tx * tx * tx * (tx * (tx * 6.0 - 15.0) + 10.0)
    sy = ty * ty * ty * (ty * (ty * 6.0 - 15.0) + 10.0)
    a = grid[y0, x0]
    b = grid[y0, x1]
    c = grid[y1, x0]
    d = grid[y1, x1]
    return (a * (1.0 - sx) + b * sx) * (1.0 - sy) + (c * (1.0 - sx) + d * sx) * sy


def _periodic_fbm(
    u: np.ndarray,
    v: np.ndarray,
    fx: int,
    fy: int,
    octaves: int,
    seed: int,
    gain: float = 0.5,
) -> np.ndarray:
    acc = np.zeros_like(u, dtype=np.float32)
    amp = 1.0
    norm = 0.0
    cx, cy = fx, fy
    for oi in range(octaves):
        acc += amp * _periodic_value_noise(u, v, cx, cy, seed + oi * 97)
        norm += amp
        amp *= gain
        cx *= 2
        cy *= 2
    return acc / norm


def _periodic_voronoi(
    u: np.ndarray, v: np.ndarray, nx: int, ny: int, seed: int, jitter: float = 0.78
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Periodic 2D Voronoi returning (f1, f2, cell_id, dx_to_center, dy_to_center).

    Distances are in cell-space units; cell_id is uniform in [0, 1).
    """
    rng = np.random.default_rng(seed)
    px = (0.5 - 0.5 * jitter) + jitter * rng.random((ny, nx), dtype=np.float32)
    py = (0.5 - 0.5 * jitter) + jitter * rng.random((ny, nx), dtype=np.float32)
    cid = rng.random((ny, nx), dtype=np.float32)

    gx = (u % 1.0) * nx
    gy = (v % 1.0) * ny
    ix = np.floor(gx).astype(np.int32)
    iy = np.floor(gy).astype(np.int32)
    fx = gx - ix
    fy = gy - iy

    f1 = np.full_like(u, 1e6, dtype=np.float32)
    f2 = np.full_like(u, 1e6, dtype=np.float32)
    best_id = np.zeros_like(u, dtype=np.float32)
    best_dx = np.zeros_like(u, dtype=np.float32)
    best_dy = np.zeros_like(u, dtype=np.float32)

    for oy in (-1, 0, 1):
        cy = (iy + oy) % ny
        for ox in (-1, 0, 1):
            cx = (ix + ox) % nx
            dx = (ox + px[cy, cx]) - fx
            dy = (oy + py[cy, cx]) - fy
            d = np.sqrt(dx * dx + dy * dy + 1e-12)

            closer1 = d < f1
            closer2 = (~closer1) & (d < f2)

            f2 = np.where(closer1, f1, np.where(closer2, d, f2))
            f1 = np.where(closer1, d, f1)
            best_id = np.where(closer1, cid[cy, cx], best_id)
            best_dx = np.where(closer1, -dx, best_dx)
            best_dy = np.where(closer1, -dy, best_dy)

    return f1, f2, best_id, best_dx, best_dy


def _periodic_torus_delta(a: np.ndarray, b: float) -> np.ndarray:
    """Signed shortest distance on [0, 1) circle: a - b wrapped to [-0.5, 0.5)."""
    return ((a - b + 0.5) % 1.0) - 0.5


# ---------------------------------------------------------------------------
# Stylized Packed-Earth Dirt Road Generator (1024x1024, tile_m = 4.0)
# ---------------------------------------------------------------------------


def _periodic_ridged_fbm(
    u: np.ndarray,
    v: np.ndarray,
    fx: int,
    fy: int,
    octaves: int,
    seed: int,
    gain: float = 0.5,
) -> np.ndarray:
    """Strictly periodic smooth-ridged fBm for painterly terraced loam & sculpted earth ridges."""
    acc = np.zeros_like(u, dtype=np.float32)
    amp = 1.0
    norm = 0.0
    cx, cy = fx, fy
    for oi in range(octaves):
        n0 = _periodic_value_noise(u, v, cx, cy, seed + oi * 101)
        # Smooth rounded ridge (avoids razor-sharp aliasing while keeping graphic creases)
        ridge = 1.0 - np.sqrt((2.0 * n0 - 1.0) ** 2 + 0.018)
        ridge = np.clip(ridge, 0.0, 1.0)
        acc += amp * ridge
        norm += amp
        amp *= gain
        cx *= 2
        cy *= 2
    return acc / norm


def generate_dirt_road() -> tuple[np.ndarray, np.ndarray, dict[str, float]]:
    """Build strictly seamless stylized dirt road albedo (sRGB) & OpenGL normal.

    Travel-poster matte packed-earth backroad (tile_m = 4.0 m x 4.0 m):
    - Continuous longitudinal packed-earth ridges & sculpted wheel-rut contours (along V)
    - Painterly anisotropic loam strokes & terraced clay shelves (zero polka-dot blobs)
    - Crisp, selective dry-earth fracture cracks in sun-baked loam pockets
    - Sparse angular earth crumbs, nestled pale-tan field stones, and dried twig flecks
    """
    n = TEX_SIZE
    u1 = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v1 = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    # uu varies left->right (across road), vv varies bottom->top (along road)
    uu, vv = np.meshgrid(u1, v1)

    # 1) Periodic domain warps: smooth macro weave along the road + organic soil swirl
    warp_u_macro = (_periodic_fbm(uu, vv, 2, 2, 3, seed=101, gain=0.50) - 0.5) * 0.072
    warp_v_macro = (_periodic_fbm(uu, vv, 2, 2, 3, seed=137, gain=0.50) - 0.5) * 0.058
    uw = (uu + warp_u_macro) % 1.0
    vw = (vv + warp_v_macro) % 1.0

    warp_u_med = (_periodic_fbm(uu, vv, 5, 3, 3, seed=151, gain=0.50) - 0.5) * 0.042
    warp_v_med = (_periodic_fbm(uu, vv, 5, 3, 3, seed=167, gain=0.50) - 0.5) * 0.038
    uwm = (uw + warp_u_med) % 1.0
    vwm = (vw + warp_v_med) % 1.0

    # 2) Continuous longitudinal packed-earth ridges & subtle wheel-rut flow (along V)
    # Balanced across U and continuous along V so a 2x2 repeat shows zero obvious stripe
    # tell while tiling down a 9 m road deck produces rich flowing packed-earth contours.
    rut_wave = (
        0.48 * np.cos(math.tau * 2.0 * uw + 0.45)
        + 0.34 * np.cos(math.tau * 3.0 * uw - 1.15)
        + 0.18 * np.cos(math.tau * 4.0 * uw + 2.10)
    )
    v_mod = 0.78 + 0.22 * _periodic_fbm(uu, vv, 3, 2, 2, seed=193, gain=0.50)
    broad_undulation = _periodic_fbm(uw, vw, 4, 3, 3, seed=211, gain=0.52)
    earth_flow = np.clip(
        0.50 + 0.15 * rut_wave * v_mod + 0.46 * (broad_undulation - 0.5),
        0.0,
        1.0,
    )
    rut_mask = _smoothstep(0.54, 0.20, earth_flow)
    crest_mask = _smoothstep(0.46, 0.82, earth_flow)

    # 3) Painterly sculpted loam strata & wheel-scraped earth ribbons (Firewatch / Art of Rally!)
    # Anisotropic smooth-ridged fBm stretched ~3:1 along V gives bold, hand-painted
    # packed-earth terraces, compacted clay ribs, and sunlit dry-earth crests.
    loam_broad = _periodic_fbm(uwm, vwm, 9, 3, 3, seed=269, gain=0.50)
    loam_terraces = _periodic_ridged_fbm(uwm, vwm, 7, 3, 3, seed=283, gain=0.48)
    loam_ribs = _periodic_ridged_fbm(uwm, vwm, 14, 4, 2, seed=311, gain=0.46)

    # Sculpted longitudinal wheel-track scrapes (continuous brushed grooves inside tracks)
    scrape_phase = 11.0 * uwm + 0.42 * (_periodic_fbm(uu, vv, 5, 2, 2, seed=331) - 0.5)
    scrape_grooves = np.sin(math.tau * scrape_phase)
    scrape_gate = _smoothstep(0.22, 0.78, _periodic_fbm(uw, vw, 6, 3, 2, seed=347))
    tyre_scrapes = scrape_grooves * scrape_gate * (0.35 + 0.65 * rut_mask)

    # 4) Broad subtle packed-clay slabs (very soft tonal planes, NO polygonal grid!)
    wu_p = (uu + (_periodic_fbm(uu, vv, 5, 4, 3, seed=359, gain=0.54) - 0.5) * 0.095) % 1.0
    wv_p = (vv + (_periodic_fbm(uu, vv, 5, 4, 3, seed=373, gain=0.54) - 0.5) * 0.095) % 1.0
    p_f1, p_f2, p_id, p_dx, p_dy = _periodic_voronoi(wu_p, wv_p, 6, 5, seed=401, jitter=0.84)
    p_edge = p_f2 - p_f1
    p_ang = p_id * math.tau
    p_tilt = np.clip(0.5 + 0.30 * (p_dx * np.cos(p_ang) + p_dy * np.sin(p_ang)), 0.0, 1.0)
    # Soft bevel heals borders everywhere except where dry cracks explicitly open
    plate_relief = _smoothstep(0.0, 0.42, p_edge) * (0.72 + 0.28 * p_tilt)

    # 5) Crisp, organic dry-earth shrinkage cracks in sun-baked pockets (~25% of tile)
    wu_k = (uu + (_periodic_fbm(uu, vv, 8, 7, 3, seed=509, gain=0.55) - 0.5) * 0.072) % 1.0
    wv_k = (vv + (_periodic_fbm(uu, vv, 8, 7, 3, seed=523, gain=0.55) - 0.5) * 0.072) % 1.0
    k_f1, k_f2, _, _, _ = _periodic_voronoi(wu_k, wv_k, 8, 7, seed=541, jitter=0.86)
    k_edge = k_f2 - k_f1

    dry_zone_noise = _periodic_fbm(uu, vv, 4, 4, 3, seed=557, gain=0.52)
    crack_zone = _smoothstep(0.44, 0.70, dry_zone_noise * 0.70 + crest_mask * 0.42)
    crack_break = _smoothstep(0.30, 0.62, _periodic_fbm(uu, vv, 9, 8, 2, seed=571))
    # Crisp hairline dry-clay fissures with slightly curled sunlit dry lips beside them
    crack_depth = np.clip(
        (1.0 - _smoothstep(0.008, 0.036, k_edge)) * crack_zone * crack_break,
        0.0,
        1.0,
    )
    crack_lip = (
        _smoothstep(0.018, 0.050, k_edge)
        * (1.0 - _smoothstep(0.050, 0.118, k_edge))
        * crack_zone
        * crack_break
    )

    # 6) Subtle low-frequency soil grain (calm at 800p, zero sand/static noise)
    soft_loam = _periodic_fbm(uu, vv, 22, 16, 2, seed=607, gain=0.45)

    # Split macro sculpted earth vs crisp local detail heights so broad multi-pixel
    # normal gradients never create echo halos around small stones, crumbs, or cracks.
    height_macro = (
        0.44 * earth_flow
        + 0.20 * loam_broad
        + 0.18 * loam_terraces
        + 0.11 * loam_ribs
        + 0.065 * tyre_scrapes
        + 0.10 * (plate_relief - 0.5)
        + 0.030 * (soft_loam - 0.5)
    )

    # 7) Small angular earth clods / loose dry-soil crumbs (earth-colored, NOT grey gravel!)
    # Gives tactile country dirt-road character along drier crests & wheel-track edges.
    rng_c = np.random.default_rng(661)
    crumb_mask = np.zeros((n, n), dtype=np.float32)
    crumb_height = np.zeros((n, n), dtype=np.float32)
    crumb_shade = np.zeros((n, n), dtype=np.float32)
    crumb_shadow = np.zeros((n, n), dtype=np.float32)

    for _ in range(52):
        cu = float(rng_c.random())
        cv = float(rng_c.random())
        ix_c = int(cu * n) % n
        iy_c = int(cv * n) % n
        # Prefer looser earth crests & shoulder ridges over deepest compacted grooves
        if rut_mask[iy_c, ix_c] > 0.58 and rng_c.random() < 0.80:
            continue
        rad = float(rng_c.uniform(0.0045, 0.0115))
        elong = float(rng_c.uniform(1.1, 1.85))
        ang = float(rng_c.uniform(0.0, math.tau))
        ca, sa = math.cos(ang), math.sin(ang)
        du = _periodic_torus_delta(uu, cu)
        dv = _periodic_torus_delta(vv, cv)
        lx = (du * ca + dv * sa) / (rad * elong)
        ly = (-du * sa + dv * ca) / rad
        theta = np.arctan2(ly, lx)
        ph1 = float(rng_c.uniform(0.0, math.tau))
        ph2 = float(rng_c.uniform(0.0, math.tau))
        shape_mod = 1.0 + 0.19 * np.cos(3.0 * theta + ph1) + 0.11 * np.cos(5.0 * theta + ph2)
        dist = np.sqrt(lx * lx + ly * ly + 1e-12) / shape_mod

        cm = 1.0 - _smoothstep(0.68, 1.04, dist)
        cdome = np.clip(1.0 - (dist / 1.04) ** 2.0, 0.0, 1.0)
        cfacet = np.clip(0.55 - 0.30 * lx + 0.24 * ly, 0.15, 0.95)
        # Subtle directional cast shadow on the lower-right side of each earth clod
        du_sh = _periodic_torus_delta(uu, (cu + rad * 0.42) % 1.0)
        dv_sh = _periodic_torus_delta(vv, (cv - rad * 0.36) % 1.0)
        sh_d = np.sqrt((du_sh / (rad * elong * 1.15)) ** 2 + (dv_sh / (rad * 1.15)) ** 2 + 1e-12)
        csh = (1.0 - _smoothstep(0.55, 1.15, sh_d)) * (1.0 - cm)

        take = cm > crumb_mask
        crumb_mask = np.maximum(crumb_mask, cm)
        crumb_height = np.maximum(crumb_height, cdome * cm * (0.10 + 0.07 * (rad / 0.0115)))
        crumb_shade = np.where(take, cfacet, crumb_shade)
        crumb_shadow = np.maximum(crumb_shadow, csh)

    # 8) Sparse, naturally seated embedded field stones (15 stones, ~0.8% coverage — NOT gravel!)
    rng_s = np.random.default_rng(743)
    stone_mask = np.zeros((n, n), dtype=np.float32)
    stone_height = np.zeros((n, n), dtype=np.float32)
    stone_pocket = np.zeros((n, n), dtype=np.float32)
    stone_shade = np.zeros((n, n), dtype=np.float32)
    stone_tint = np.zeros((n, n), dtype=np.float32)
    stone_dust = np.zeros((n, n), dtype=np.float32)

    cluster_centers = [(0.19, 0.26), (0.58, 0.67), (0.85, 0.39)]
    placed: list[tuple[float, float, float]] = []
    specs = (
        [(0.010, 0.016, True)] * 5
        + [(0.0055, 0.0095, True)] * 6
        + [(0.0075, 0.013, False)] * 4
    )
    for r_min, r_max, clustered in specs:
        for _attempt in range(40):
            if clustered:
                cu, cv = cluster_centers[int(rng_s.integers(0, len(cluster_centers)))]
                su = (cu + float(rng_s.normal(0.0, 0.10))) % 1.0
                sv = (cv + float(rng_s.normal(0.0, 0.11))) % 1.0
            else:
                su = float(rng_s.random())
                sv = float(rng_s.random())
            rad = float(rng_s.uniform(r_min, r_max))
            ix_s = int(su * n) % n
            iy_s = int(sv * n) % n
            if rut_mask[iy_s, ix_s] > 0.60 and rng_s.random() < 0.78:
                continue
            ok = True
            for pu, pv, pr in placed:
                du0 = ((su - pu + 0.5) % 1.0) - 0.5
                dv0 = ((sv - pv + 0.5) % 1.0) - 0.5
                if math.hypot(du0, dv0) < (rad + pr) * 2.2 + 0.018:
                    ok = False
                    break
            if ok:
                placed.append((su, sv, rad))
                break

    for su, sv, rad in placed:
        ang = float(rng_s.uniform(0.0, math.tau))
        elong = float(rng_s.uniform(1.18, 1.68))
        ca, sa = math.cos(ang), math.sin(ang)
        du = _periodic_torus_delta(uu, su)
        dv = _periodic_torus_delta(vv, sv)
        lx = (du * ca + dv * sa) / (rad * elong)
        ly = (-du * sa + dv * ca) / rad
        theta = np.arctan2(ly, lx)
        ph1 = float(rng_s.uniform(0.0, math.tau))
        ph2 = float(rng_s.uniform(0.0, math.tau))
        shape_mod = 1.0 + 0.15 * np.cos(3.0 * theta + ph1) + 0.08 * np.cos(5.0 * theta + ph2)
        dist = np.sqrt(lx * lx + ly * ly + 1e-12) / shape_mod

        m = 1.0 - _smoothstep(0.70, 1.04, dist)
        dome = np.clip(1.0 - (dist / 1.04) ** 2.2, 0.0, 1.0)
        dome = np.minimum(dome * 1.25, 0.90) + 0.10 * dome
        pocket = _smoothstep(0.82, 1.08, dist) * (1.0 - _smoothstep(1.08, 1.46, dist))
        facet = np.clip(0.56 - 0.28 * lx + 0.24 * ly, 0.22, 0.96)
        dust_rim = _smoothstep(0.45, 0.96, dist)
        tint = float(rng_s.random())

        take = m > stone_mask
        stone_mask = np.maximum(stone_mask, m)
        stone_height = np.maximum(stone_height, dome * m * (0.16 + 0.08 * (rad / 0.016)))
        stone_pocket = np.maximum(stone_pocket, pocket)
        stone_shade = np.where(take, facet, stone_shade)
        stone_tint = np.where(take, tint, stone_tint)
        stone_dust = np.where(take, dust_rim, stone_dust)

    # 9) Sparse dried twig / straw flecks nestled along drier ridges
    rng_t = np.random.default_rng(887)
    twig_mask = np.zeros((n, n), dtype=np.float32)
    twig_shade = np.zeros((n, n), dtype=np.float32)
    for _ in range(22):
        tu = float(rng_t.random())
        tv = float(rng_t.random())
        ix_t = int(tu * n) % n
        iy_t = int(tv * n) % n
        if rut_mask[iy_t, ix_t] > 0.65 and rng_t.random() < 0.78:
            continue
        ang = float(rng_t.uniform(0.0, math.tau))
        half_len = float(rng_t.uniform(0.009, 0.020))
        half_w = float(rng_t.uniform(0.0019, 0.0029))
        bend = float(rng_t.uniform(-0.22, 0.22))
        ca, sa = math.cos(ang), math.sin(ang)
        du = _periodic_torus_delta(uu, tu)
        dv = _periodic_torus_delta(vv, tv)
        lx = du * ca + dv * sa
        ly = -du * sa + dv * ca
        ly_bent = ly - bend * (lx * lx) / max(half_len, 1e-4)
        along_t = np.abs(lx) / half_len
        across_t = np.abs(ly_bent) / half_w
        end_taper = np.clip(1.0 - 0.35 * along_t * along_t, 0.45, 1.0)
        tm = (1.0 - _smoothstep(0.75, 1.05, along_t)) * (
            1.0 - _smoothstep(0.55, 1.15, across_t / end_taper)
        )
        t_val = float(rng_t.uniform(0.22, 0.90))
        twig_shade = np.where(tm > twig_mask, t_val, twig_shade)
        twig_mask = np.maximum(twig_mask, tm)

    # Crisp local detail heightfield (cracks, crumbs, embedded stones, dried twigs)
    height_detail = (
        0.055 * crack_lip
        - 0.24 * crack_depth
        + crumb_height
        - 0.040 * stone_pocket * (1.0 - stone_mask)
        + stone_height
        + 0.045 * twig_mask
    )

    # -----------------------------------------------------------------------
    # Painterly Travel-Poster Albedo Palette (sRGB, strictly within 0.18..0.82)
    # Rich sunlit ochre-loam crests vs warm chestnut mid-earth vs cool-umber ruts
    # -----------------------------------------------------------------------
    c_deep_umber = _hex_rgb("#483324")     # luma 0.214 — shaded crevices, cracks, rut shadow
    c_rut_umber = _hex_rgb("#58402C")      # luma 0.266 — cool-umber compacted wheel groove
    c_mid_chestnut = _hex_rgb("#715237")   # luma 0.340 — rich mid-chestnut packed earth
    c_warm_earth = _hex_rgb("#886544")     # luma 0.417 — warm chestnut-loam earth
    c_ochre_loam = _hex_rgb("#A58057")     # luma 0.521 — warm sunlit ochre-loam ridge
    c_sun_crest = _hex_rgb("#B9956B")      # luma 0.602 — sunlit dry-earth crest highlight
    c_dry_lip = _hex_rgb("#C7A67E")        # luma 0.668 — crisp sun-baked dry-clay highlight

    c_stone_cool = _hex_rgb("#968E81")     # luma 0.560
    c_stone_warm = _hex_rgb("#ABA090")     # luma 0.631
    c_stone_dark = _hex_rgb("#7A7165")     # luma 0.449

    c_twig_dark = _hex_rgb("#634B35")      # luma 0.306
    c_twig_light = _hex_rgb("#9D825D")     # luma 0.521

    # Broad painterly tonal driver with crisp sunlit-ridge vs shaded-groove separation
    earth_raw = (
        0.40 * earth_flow
        + 0.20 * loam_broad
        + 0.21 * loam_terraces
        + 0.12 * loam_ribs
        + 0.055 * tyre_scrapes
        + 0.09 * (plate_relief - 0.5)
        + 0.03 * (soft_loam - 0.5)
        + 0.09 * crest_mask
        - 0.10 * rut_mask
    )
    # Stretch cleanly across [0..1] for bold travel-poster value separation
    earth_t = np.clip((earth_raw - 0.16) / 0.70, 0.0, 1.0)

    # Subtle travel-poster colour-band stylization (keeps painterly stepped facets
    # while staying completely smooth across seams and gradients)
    poster_steps = 7.0
    q = np.floor(earth_t * poster_steps)
    qf = earth_t * poster_steps - q
    earth_styled = (q + _smoothstep(0.15, 0.85, qf)) / poster_steps
    t = 0.55 * earth_t + 0.45 * earth_styled

    # 5-stop earth ramp
    stops = [0.00, 0.24, 0.49, 0.75, 1.00]
    cols = [c_rut_umber, c_mid_chestnut, c_warm_earth, c_ochre_loam, c_sun_crest]
    rgb = np.zeros((n, n, 3), dtype=np.float32)
    for i in range(len(stops) - 1):
        s0, s1 = stops[i], stops[i + 1]
        w_seg = np.clip((t - s0) / (s1 - s0), 0.0, 1.0)
        in_seg = (t >= s0) & (t < s1 if i < len(stops) - 2 else t <= s1)
        seg_col = (
            cols[i][None, None, :] * (1.0 - w_seg[..., None])
            + cols[i + 1][None, None, :] * w_seg[..., None]
        )
        rgb = np.where(in_seg[..., None], seg_col, rgb)

    # Restrained cool-umber shadow depth inside compacted wheel grooves (zero stripe tell)
    track_shadow = np.clip(rut_mask * (0.20 + 0.16 * (1.0 - loam_terraces)), 0.0, 0.30)
    rgb = rgb * (1.0 - track_shadow[..., None]) + c_deep_umber[None, None, :] * track_shadow[..., None]

    # Crisp dry-earth fracture cracks + sunlit dry-clay lip highlights
    lip_w = np.clip(crack_lip * 0.58, 0.0, 0.58)
    rgb = rgb * (1.0 - lip_w[..., None]) + c_dry_lip[None, None, :] * lip_w[..., None]

    crack_w = np.clip(crack_depth * 0.90, 0.0, 0.90)
    rgb = rgb * (1.0 - crack_w[..., None]) + c_deep_umber[None, None, :] * crack_w[..., None]

    # Small angular earth crumbs & their tiny directional cast shadows
    sh_w = np.clip(crumb_shadow * 0.32, 0.0, 0.32)
    rgb = rgb * (1.0 - sh_w[..., None]) + c_deep_umber[None, None, :] * sh_w[..., None]

    crumb_col = (
        c_mid_chestnut[None, None, :] * (1.0 - crumb_shade[..., None])
        + c_dry_lip[None, None, :] * crumb_shade[..., None]
    )
    cr_w = np.clip(crumb_mask * 0.80, 0.0, 0.80)
    rgb = rgb * (1.0 - cr_w[..., None]) + crumb_col * cr_w[..., None]

    # Soft darkened soil collar around embedded stones (no heavy cartoon outline)
    pocket_w = np.clip(stone_pocket * 0.26 * (1.0 - stone_mask), 0.0, 0.26)
    rgb = rgb * (1.0 - pocket_w[..., None]) + c_deep_umber[None, None, :] * pocket_w[..., None]

    # Sparse dried twigs
    twig_col = (
        c_twig_dark[None, None, :] * (1.0 - twig_shade[..., None])
        + c_twig_light[None, None, :] * twig_shade[..., None]
    )
    tw_w = np.clip(twig_mask * 0.84, 0.0, 0.84)
    rgb = rgb * (1.0 - tw_w[..., None]) + twig_col * tw_w[..., None]

    # Sparse embedded pale-tan / warm-grey field stones with dusty soil edges
    st_base = (
        c_stone_cool[None, None, :] * (1.0 - stone_tint[..., None])
        + c_stone_warm[None, None, :] * stone_tint[..., None]
    )
    st_lit = (
        c_stone_dark[None, None, :] * (1.0 - stone_shade[..., None])
        + st_base * stone_shade[..., None]
    )
    st_embedded = st_lit * (1.0 - 0.38 * stone_dust[..., None]) + c_warm_earth[None, None, :] * (
        0.38 * stone_dust[..., None]
    )
    st_w = np.clip(stone_mask * 0.88, 0.0, 0.88)
    rgb = rgb * (1.0 - st_w[..., None]) + st_embedded * st_w[..., None]

    rgb = np.clip(rgb, 0.0, 1.0)

    # -----------------------------------------------------------------------
    # Strictly Periodic OpenGL Tangent-Space Normal Map (+X R, +Y G, +Z B)
    # Axis 1 = +U (right), Axis 0 = +V (up in UV space / toward top of PNG).
    # Macro gradients come purely from height_macro (zero echo halos around stones/crumbs!);
    # fine gradients come purely from 1-px & 2-px derivatives of height_detail.
    # -----------------------------------------------------------------------
    def _smooth3x3(arr: np.ndarray) -> np.ndarray:
        return (
            4.0 * arr
            + 2.0 * (
                np.roll(arr, -1, axis=0)
                + np.roll(arr, 1, axis=0)
                + np.roll(arr, -1, axis=1)
                + np.roll(arr, 1, axis=1)
            )
            + np.roll(np.roll(arr, -1, axis=0), -1, axis=1)
            + np.roll(np.roll(arr, -1, axis=0), 1, axis=1)
            + np.roll(np.roll(arr, 1, axis=0), -1, axis=1)
            + np.roll(np.roll(arr, 1, axis=0), 1, axis=1)
        ) / 16.0

    hm = _smooth3x3(height_macro)
    hd = _smooth3x3(height_detail)

    # Broad rolling earth ridge & track contour slopes (strictly periodic)
    m_du_4 = (np.roll(hm, -4, axis=1) - np.roll(hm, 4, axis=1)) / 8.0
    m_dv_4 = (np.roll(hm, -4, axis=0) - np.roll(hm, 4, axis=0)) / 8.0
    m_du_12 = (np.roll(hm, -12, axis=1) - np.roll(hm, 12, axis=1)) / 24.0
    m_dv_12 = (np.roll(hm, -12, axis=0) - np.roll(hm, 12, axis=0)) / 24.0

    # Crisp localized crack, crumb, stone, and twig slopes (1-px + 2-px, zero halos)
    d_du_1 = (np.roll(hd, -1, axis=1) - np.roll(hd, 1, axis=1)) * 0.5
    d_dv_1 = (np.roll(hd, -1, axis=0) - np.roll(hd, 1, axis=0)) * 0.5
    d_du_2 = (np.roll(hd, -2, axis=1) - np.roll(hd, 2, axis=1)) * 0.25
    d_dv_2 = (np.roll(hd, -2, axis=0) - np.roll(hd, 2, axis=0)) * 0.25

    nx = -(m_du_4 * 24.0 + m_du_12 * 38.0 + d_du_1 * 6.5 + d_du_2 * 5.0)
    ny = -(m_dv_4 * 24.0 + m_dv_12 * 38.0 + d_dv_1 * 6.5 + d_dv_2 * 5.0)
    nz = np.ones_like(nx, dtype=np.float32)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len

    norm_r = np.clip(np.round(nx * 127.0 + 128.0), 0.0, 255.0).astype(np.uint8)
    norm_g = np.clip(np.round(ny * 127.0 + 128.0), 0.0, 255.0).astype(np.uint8)
    norm_b = np.clip(np.round(nz * 127.0 + 128.0), 0.0, 255.0).astype(np.uint8)
    normal_u8 = np.stack([norm_r, norm_g, norm_b], axis=-1)

    albedo_u8 = np.clip(np.round(rgb * 255.0), 0.0, 255.0).astype(np.uint8)

    # Flip axis 0 so v=1 sits at PNG row 0 (top) and v=0 sits at PNG row H-1 (bottom)
    albedo_png = albedo_u8[::-1, :, :]
    normal_png = normal_u8[::-1, :, :]

    # Verify strict periodicity across opposite tile boundaries & sRGB luminance bounds
    a_f = albedo_png.astype(np.float32) / 255.0
    luma = 0.2126 * a_f[..., 0] + 0.7152 * a_f[..., 1] + 0.0722 * a_f[..., 2]
    seam_lr = float(np.max(np.abs(a_f[:, 0, :] - a_f[:, -1, :])))
    seam_tb = float(np.max(np.abs(a_f[0, :, :] - a_f[-1, :, :])))
    n_f = normal_png.astype(np.float32) / 255.0
    nseam_lr = float(np.max(np.abs(n_f[:, 0, :] - n_f[:, -1, :])))
    nseam_tb = float(np.max(np.abs(n_f[0, :, :] - n_f[-1, :, :])))

    stats = {
        "luma_min": float(luma.min()),
        "luma_max": float(luma.max()),
        "luma_mean": float(luma.mean()),
        "luma_p05": float(np.percentile(luma, 5)),
        "luma_p95": float(np.percentile(luma, 95)),
        "seam_lr_max": seam_lr,
        "seam_tb_max": seam_tb,
        "normal_seam_lr_max": nseam_lr,
        "normal_seam_tb_max": nseam_tb,
        "normal_mean_r": float(normal_png[..., 0].mean()),
        "normal_mean_g": float(normal_png[..., 1].mean()),
        "normal_mean_b": float(normal_png[..., 2].mean()),
        "stone_coverage_pct": float((stone_mask > 0.5).mean() * 100.0),
    }

    assert 0.18 <= stats["luma_min"] and stats["luma_max"] <= 0.82, (
        f"road_dirt sRGB luma [{stats['luma_min']:.3f}..{stats['luma_max']:.3f}] outside 0.18..0.82"
    )
    return albedo_png, normal_png, stats


# ---------------------------------------------------------------------------
# Blender 5.3 EEVEE Preview Renderer
# Left panel:  Flat 2x2 tile repeat seam verification under matte alpine light
# Right panel: Rider's-eye perspective down a 9 m dirt road deck with verge fade
# ---------------------------------------------------------------------------


def _clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for m in list(bpy.data.meshes):
        bpy.data.meshes.remove(m, do_unlink=True)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat, do_unlink=True)
    for img in list(bpy.data.images):
        bpy.data.images.remove(img, do_unlink=True)


def _setup_world_and_sun(sun_rot_deg: tuple[float, float, float], sky_horizon=(0.62, 0.73, 0.78, 1.0)) -> None:
    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("AlpinePreviewWorld")
    scene.world = world
    nodes = world.node_tree.nodes
    links = world.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    grad = nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "LINEAR"
    tex_coord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Rotation"].default_value = (0.0, math.radians(-90.0), 0.0)
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = sky_horizon
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = (0.23, 0.43, 0.55, 1.0)  # alpine zenith #3B6D8C

    bg.inputs["Strength"].default_value = 0.85
    links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], grad.inputs["Vector"])
    links.new(grad.outputs["Fac"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.1
    sun.data.color = (1.0, 0.96, 0.88)
    sun.data.angle = math.radians(2.5)
    sun.rotation_euler = tuple(math.radians(a) for a in sun_rot_deg)


def _configure_render(out_path: str, cam: bpy.types.Object, rx: int, ry: int) -> None:
    scene = bpy.context.scene
    scene.camera = cam
    scene.render.resolution_x = rx
    scene.render.resolution_y = ry
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    bpy.context.view_layer.update()

    for eng in ("BLENDER_EEVEE", "CYCLES"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 24
                scene.cycles.use_denoising = True
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} ({eng} {rx}x{ry})")
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"all render engines failed for {out_path}")


def _make_dirt_material(
    name: str,
    albedo_path: str,
    normal_path: str,
    with_road_deck_shading: bool = False,
) -> bpy.types.Material:
    """Matte travel-poster dirt material (roughness=0.96, specular=0.0).

    When with_road_deck_shading is True, modulates vertex colors (sculpted tyre-track
    shading + soft grassy/earthy verge blend along the 9 m deck edges).
    """
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0

    uv = nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"

    img_alb = bpy.data.images.load(albedo_path, check_existing=True)
    img_alb.colorspace_settings.name = "sRGB"
    tex_alb = nodes.new("ShaderNodeTexImage")
    tex_alb.image = img_alb
    tex_alb.extension = "REPEAT"

    img_nrm = bpy.data.images.load(normal_path, check_existing=True)
    img_nrm.colorspace_settings.name = "Non-Color"
    tex_nrm = nodes.new("ShaderNodeTexImage")
    tex_nrm.image = img_nrm
    tex_nrm.extension = "REPEAT"

    nrm_node = nodes.new("ShaderNodeNormalMap")
    nrm_node.space = "TANGENT"
    nrm_node.inputs["Strength"].default_value = 1.0

    links.new(uv.outputs["UV"], tex_alb.inputs["Vector"])
    links.new(uv.outputs["UV"], tex_nrm.inputs["Vector"])
    links.new(tex_nrm.outputs["Color"], nrm_node.inputs["Color"])
    links.new(nrm_node.outputs["Normal"], bsdf.inputs["Normal"])

    if with_road_deck_shading:
        # Vertex color attribute "DeckShade" stores RGB tyre-track darkening / sunlit crown
        # tint, and "VergeMask" stores R=grassy verge factor along the outer road edges.
        vcol_shade = nodes.new("ShaderNodeVertexColor")
        vcol_shade.layer_name = "DeckShade"
        vcol_verge = nodes.new("ShaderNodeVertexColor")
        vcol_verge.layer_name = "VergeMask"

        mul_shade = nodes.new("ShaderNodeMix")
        mul_shade.data_type = "RGBA"
        mul_shade.blend_type = "MULTIPLY"
        mul_shade.inputs["Factor"].default_value = 1.0
        links.new(tex_alb.outputs["Color"], mul_shade.inputs["A"])
        links.new(vcol_shade.outputs["Color"], mul_shade.inputs["B"])

        # Soft alpine verge grass-earth tint (#59763B) blended cleanly on the shoulders
        mix_verge = nodes.new("ShaderNodeMix")
        mix_verge.data_type = "RGBA"
        mix_verge.blend_type = "MIX"
        mix_verge.inputs["B"].default_value = (0.115, 0.215, 0.055, 1.0)  # linear ~#5E7C41
        links.new(vcol_verge.outputs["Color"], mix_verge.inputs["Factor"])
        links.new(mul_shade.outputs["Result"], mix_verge.inputs["A"])
        links.new(mix_verge.outputs["Result"], bsdf.inputs["Base Color"])
    else:
        links.new(tex_alb.outputs["Color"], bsdf.inputs["Base Color"])

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _make_matte_color_mat(name: str, rgba_linear: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba_linear
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return mat


def _render_tile_panel(tmp_path: str) -> None:
    """Render flat orthographic 2x2 tile repeat (8 m x 8 m) for seam inspection."""
    _clear_scene()
    # Low-ish raking alpine sun so both albedo and normal-map continuity are clearly visible
    _setup_world_and_sun(sun_rot_deg=(46.0, 12.0, -34.0))

    mat_dirt = _make_dirt_material("DirtTile2x2", ALBEDO_PATH, NORMAL_PATH, with_road_deck_shading=False)
    mat_bg = _make_matte_color_mat("FrameMat", (0.04, 0.05, 0.07, 1.0))
    mat_tick = _make_matte_color_mat("SeamTickMat", (0.95, 0.72, 0.20, 1.0))

    # Dark backdrop slightly below the 8m x 8m tile plane
    bpy.ops.mesh.primitive_plane_add(size=12.0, location=(0.0, 0.0, -0.05))
    bg = bpy.context.active_object
    bg.data.materials.append(mat_bg)

    # 8.0 m x 8.0 m plane mapped with UV [0..2] x [0..2] (exact 2x2 repeat of 4 m tile)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    v0 = bm.verts.new((-4.0, -4.0, 0.0))
    v1 = bm.verts.new((4.0, -4.0, 0.0))
    v2 = bm.verts.new((4.0, 4.0, 0.0))
    v3 = bm.verts.new((-4.0, 4.0, 0.0))
    f = bm.faces.new((v0, v1, v2, v3))
    for loop, uv in zip(f.loops, ((0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0))):
        loop[uv_layer].uv = uv
    mesh = bpy.data.meshes.new("TilePlane2x2")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat_dirt)
    plane = bpy.data.objects.new("TilePlane2x2", mesh)
    bpy.context.collection.objects.link(plane)

    # Tiny golden reference ticks OUTSIDE the border at x=0 and y=0 marking the 1x1 seam axes
    for loc, scale in (
        ((0.0, -4.16, 0.0), (0.06, 0.14, 0.01)),
        ((0.0, 4.16, 0.0), (0.06, 0.14, 0.01)),
        ((-4.16, 0.0, 0.0), (0.14, 0.06, 0.01)),
        ((4.16, 0.0, 0.0), (0.14, 0.06, 0.01)),
    ):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
        tick = bpy.context.active_object
        tick.scale = scale
        tick.data.materials.append(mat_tick)

    bpy.ops.object.camera_add(location=(0.0, 0.0, 12.0))
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 8.75
    cam.rotation_euler = (0.0, 0.0, 0.0)
    _configure_render(tmp_path, cam, 840, 840)


def _render_deck_panel(tmp_path: str) -> None:
    """Render rider's-eye perspective down a 9 m sculpted dirt road deck."""
    _clear_scene()
    # Warm morning alpine sun raking across the road from front-left (~38 deg elev)
    _setup_world_and_sun(sun_rot_deg=(52.0, 8.0, -42.0))

    mat_road = _make_dirt_material("DirtDeck9m", ALBEDO_PATH, NORMAL_PATH, with_road_deck_shading=True)
    mat_meadow = _make_matte_color_mat("AlpineMeadow", (0.125, 0.235, 0.058, 1.0))   # ~#628243
    mat_ridge = _make_matte_color_mat("DistantRidge", (0.20, 0.32, 0.42, 1.0))      # ~#7B99B0 haze
    mat_post = _make_matte_color_mat("RoadsidePost", (0.38, 0.23, 0.12, 1.0))       # weathered timber

    # Broad alpine meadow ground plane beneath the road
    bpy.ops.mesh.primitive_plane_add(size=240.0, location=(0.0, 50.0, -0.06))
    meadow = bpy.context.active_object
    meadow.data.materials.append(mat_meadow)

    # Distant stepped travel-poster alpine silhouette ridge across the horizon
    bm_r = bmesh.new()
    ridge_pts = [
        (-130.0, 135.0, -2.0), (-95.0, 135.0, 22.0), (-58.0, 135.0, 14.0),
        (-22.0, 135.0, 31.0), (14.0, 135.0, 19.0), (54.0, 135.0, 36.0),
        (98.0, 135.0, 16.0), (130.0, 135.0, -2.0),
    ]
    bot_v = [bm_r.verts.new((x, y, -4.0)) for x, y, _ in ridge_pts]
    top_v = [bm_r.verts.new((x, y, z)) for x, y, z in ridge_pts]
    for i in range(len(ridge_pts) - 1):
        bm_r.faces.new((bot_v[i], bot_v[i + 1], top_v[i + 1], top_v[i]))
    rmesh = bpy.data.meshes.new("HorizonRidge")
    bm_r.to_mesh(rmesh)
    bm_r.free()
    rmesh.materials.append(mat_ridge)
    robj = bpy.data.objects.new("HorizonRidge", rmesh)
    bpy.context.collection.objects.link(robj)

    # Sculpted 9.0 m wide x 76 m long dirt road ribbon with gentle S-curve,
    # subtle crown + tyre-track micro-troughs, and soft verge taper down into meadow.
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    shade_layer = bm.loops.layers.color.new("DeckShade")
    verge_layer = bm.loops.layers.color.new("VergeMask")

    # Cross-section across 9.0 m (-4.5 .. +4.5 m)
    xs = [
        -4.50, -4.15, -3.65, -3.05, -2.35, -1.65, -1.20, -0.75,
        0.00,
        0.75, 1.20, 1.65, 2.35, 3.05, 3.65, 4.15, 4.50,
    ]
    n_long = 76
    y_start, y_step = -4.0, 1.0

    rows: list[list[bmesh.types.BMVert]] = []
    for j in range(n_long + 1):
        y = y_start + j * y_step
        # Gentle sweeping backroad curve in the distance
        cx = 2.6 * math.sin(max(0.0, y - 6.0) * 0.042)
        row = []
        for x in xs:
            ax = abs(x)
            # Gentle crown + shallow twin tyre ruts around x = +-1.25 m + soft shoulder drop
            rut_dip = -0.028 * math.exp(-((ax - 1.25) / 0.48) ** 2)
            crown = 0.032 * max(0.0, 1.0 - (ax / 3.2) ** 2)
            verge_drop = -0.075 * max(0.0, (ax - 3.35) / 1.15) ** 1.6
            z = crown + rut_dip + verge_drop
            row.append(bm.verts.new((cx + x, y, z)))
        rows.append(row)

    def _deck_shade(x: float, y: float) -> tuple[float, float, float, float]:
        ax = abs(x)
        # Compacted twin wheel-track darkening around +-1.25 m + slightly warmer dry center crown
        track = math.exp(-((ax - 1.25) / 0.55) ** 2)
        crown_hi = math.exp(-(ax / 0.72) ** 2)
        wave = 0.96 + 0.04 * math.sin(y * 0.27 + x * 0.6)
        r = (0.98 - 0.14 * track + 0.06 * crown_hi) * wave
        g = (0.96 - 0.16 * track + 0.04 * crown_hi) * wave
        b = (0.93 - 0.17 * track + 0.02 * crown_hi) * wave
        return (min(1.0, r), min(1.0, g), min(1.0, b), 1.0)

    def _verge_mask(x: float, y: float) -> tuple[float, float, float, float]:
        ax = abs(x)
        # Organic edge wobble along the grassy verge fade
        wob = 0.18 * math.sin(y * 0.45 + (1.7 if x > 0 else 0.0)) + 0.09 * math.cos(y * 1.13)
        t = max(0.0, min(1.0, (ax + wob - 3.20) / 1.25))
        t = t * t * (3.0 - 2.0 * t)
        return (t, t, t, 1.0)

    for j in range(n_long):
        y0 = y_start + j * y_step
        y1 = y0 + y_step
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
            shades = (
                _deck_shade(x0, y0),
                _deck_shade(x1, y0),
                _deck_shade(x1, y1),
                _deck_shade(x0, y1),
            )
            verges = (
                _verge_mask(x0, y0),
                _verge_mask(x1, y0),
                _verge_mask(x1, y1),
                _verge_mask(x0, y1),
            )
            for loop, uv_p, sh, vg in zip(f.loops, uvs, shades, verges):
                loop[uv_layer].uv = uv_p
                loop[shade_layer] = sh
                loop[verge_layer] = vg

    mesh = bpy.data.meshes.new("DirtRoadDeck9m")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat_road)
    road_obj = bpy.data.objects.new("DirtRoadDeck9m", mesh)
    bpy.context.collection.objects.link(road_obj)

    # Simple timber fence posts along the outer meadow verge (scale reference for 9 m width)
    for y_p in (6.0, 14.0, 22.0, 30.0, 38.0):
        cx = 2.6 * math.sin(max(0.0, y_p - 6.0) * 0.042)
        for side in (-1.0, 1.0):
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx + side * 4.85, y_p, 0.42))
            p = bpy.context.active_object
            p.scale = (0.14, 0.14, 0.96)
            p.data.materials.append(mat_post)

    # Rider's-eye camera: seated cyclist viewpoint ~1.65 m above road looking down the deck
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 32.0
    cam.data.clip_end = 300.0
    cam.location = Vector((-0.15, -1.2, 1.65))
    target = Vector((0.35, 16.5, 0.15))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _configure_render(tmp_path, cam, 1080, 840)


def render_preview_sheet() -> None:
    """Render both preview panels via Blender EEVEE and composite into pp_road_dirt.png."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pp_road_dirt_") as tmpdir:
        left_p = os.path.join(tmpdir, "left_2x2.png")
        right_p = os.path.join(tmpdir, "right_deck.png")
        _render_tile_panel(left_p)
        _render_deck_panel(right_p)
        left_rgb = read_blender_png_rgb_u8(left_p)
        right_rgb = read_blender_png_rgb_u8(right_p)

    h = left_rgb.shape[0]
    gap = 12
    divider = np.full((h, gap, 3), np.array([11, 18, 32], dtype=np.uint8), dtype=np.uint8)
    sheet = np.concatenate([left_rgb, divider, right_rgb], axis=1)
    write_png_rgb_u8(PREVIEW_PATH, sheet)
    print(f"wrote {PREVIEW_PATH} ({sheet.shape[1]}x{sheet.shape[0]})")


def main() -> None:
    albedo_png, normal_png, stats = generate_dirt_road()
    write_png_rgb_u8(ALBEDO_PATH, albedo_png)
    write_png_rgb_u8(NORMAL_PATH, normal_png)

    print(
        f"wrote {ALBEDO_PATH} ({TEX_SIZE}x{TEX_SIZE}, tile_m={TILE_M:.1f}m) | "
        f"sRGB luma min={stats['luma_min']:.4f} mean={stats['luma_mean']:.4f} "
        f"max={stats['luma_max']:.4f} (p05={stats['luma_p05']:.4f}, p95={stats['luma_p95']:.4f})"
    )
    print(
        f"wrote {NORMAL_PATH} ({TEX_SIZE}x{TEX_SIZE}, OpenGL +X/+Y/+Z) | "
        f"mean RGB=({stats['normal_mean_r']:.1f}, {stats['normal_mean_g']:.1f}, {stats['normal_mean_b']:.1f})"
    )
    print(
        f"seam check: albedo LR={stats['seam_lr_max']:.4f} TB={stats['seam_tb_max']:.4f} | "
        f"normal LR={stats['normal_seam_lr_max']:.4f} TB={stats['normal_seam_tb_max']:.4f} | "
        f"stones={stats['stone_coverage_pct']:.2f}%"
    )

    render_preview_sheet()


if __name__ == "__main__":
    main()
