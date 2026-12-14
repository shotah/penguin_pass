# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized Stone Cobble Way road surface texture pair for Penguin Pass.

Generates seamless 1024x1024 albedo (`road_cobble.png`) and OpenGL tangent-space
normal map (`road_cobble_normal.png`) representing `tile_m = 3.0` metres x 3.0
metres of historic alpine European arched-fan cobblestones (*Bogenpflaster*) in
Penguin Pass's Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/blender-assets.md`).

Design highlights:
- 2x4 staggered periodic *Bogenpflaster* fan arches per 3.0 m tile (4 sweeping
  arches across the 6.0 m paved carriageway), with interlocking flank keystones
  (zero vertical zipper lines) and gentle periodic centroid relaxation so every
  cobblestone is a chunky, balanced 15-21 cm sett that reads cleanly at 1280x800
  and 20-75 km/h without micro-noise shimmer.
- Exact periodic torus Voronoi cells with smooth rounded corners, subtle
  hand-dressed granite chisel edge warp, crisp chamfered bevel shoulders, gently
  domed faceted stone plateaus, per-stone height & cleavage-facet variation, and
  recessed cool-charcoal mortar channels.
- Matte travel-poster alpine palette (cool blue-slate granite, warm sunlit alpine
  ochre-grey, dusty porphyry mauve-grey, dark basalt accent setts, charcoal mortar)
  strictly verified inside sRGB luminance `[0.18..0.85]`.
- OpenGL tangent-space normal map (`+X` right R, `+Y` up G, `+Z` out B, flat =
  `128, 128, 255`) derived via periodic 3x3 Sobel gradients from the exact same
  seamless heightfield.
- Renders a split studio contact sheet (`tools/models/previews/pp_road_cobble.png`)
  via Blender 5.3 EEVEE: left = orthographic 2x2 tile-repeat seam verification,
  right = rider's-eye perspective down a 9 m alpine road deck (6 m cobbled
  carriageway framed by chamfered stone kerbs and gravel shoulders).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_road_cobble.py"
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
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ALBEDO_PATH = os.path.join(TEX_DIR, "road_cobble.png")
NORMAL_PATH = os.path.join(TEX_DIR, "road_cobble_normal.png")
PREVIEW_PATH = os.path.join(PREVIEW_DIR, "pp_road_cobble.png")

TEX_SIZE = 1024
TILE_M = 3.0

# Art-direction sRGB luminance guardrails (docs/art-direction.md & task brief).
LUM_MIN_ALLOWED = 0.18
LUM_MAX_ALLOWED = 0.85


# ---------------------------------------------------------------------------
# Deterministic PNG writer (exact 8-bit RGB, zero color-management drift)
# ---------------------------------------------------------------------------


def write_png_rgb(path: str, rgb_u8: np.ndarray) -> None:
    """Write an (H, W, 3) uint8 array (top-to-bottom rows) as an 8-bit RGB PNG."""
    if rgb_u8.ndim != 3 or rgb_u8.shape[2] != 3 or rgb_u8.dtype != np.uint8:
        raise ValueError(f"Expected (H, W, 3) uint8 array, got {rgb_u8.shape} {rgb_u8.dtype}")
    h, w, _ = rgb_u8.shape
    os.makedirs(os.path.dirname(path), exist_ok=True)

    raw = np.empty((h, w * 3 + 1), dtype=np.uint8)
    raw[:, 0] = 0
    raw[:, 1:] = rgb_u8.reshape(h, w * 3)
    compressed = zlib.compress(raw.tobytes(), level=6)

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag)
        crc = zlib.crc32(data, crc) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)


def hex_to_srgb(code: str) -> tuple[float, float, float]:
    h = code.lstrip("#")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def srgb_to_linear(c: tuple[float, float, float]) -> tuple[float, float, float]:
    def ch(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return (ch(c[0]), ch(c[1]), ch(c[2]))


# ---------------------------------------------------------------------------
# Periodic 2D value noise & fBM (vectorized NumPy, 100% seamless on [0, 1)^2)
# ---------------------------------------------------------------------------


def _hash2_grid(ix: np.ndarray, iy: np.ndarray, salt: float) -> np.ndarray:
    v = np.sin(ix.astype(np.float64) * 127.1 + iy.astype(np.float64) * 311.7 + salt * 74.7) * 43758.5453123
    return (v - np.floor(v)).astype(np.float32)


def periodic_value_noise(u: np.ndarray, v: np.ndarray, period: int, salt: float) -> np.ndarray:
    fx = (u * period) % period
    fy = (v * period) % period
    ix = np.floor(fx).astype(np.int32)
    iy = np.floor(fy).astype(np.int32)
    tx = (fx - ix).astype(np.float32)
    ty = (fy - iy).astype(np.float32)
    sx = tx * tx * (3.0 - 2.0 * tx)
    sy = ty * ty * (3.0 - 2.0 * ty)

    x0 = ix % period
    x1 = (ix + 1) % period
    y0 = iy % period
    y1 = (iy + 1) % period

    n00 = _hash2_grid(x0, y0, salt)
    n10 = _hash2_grid(x1, y0, salt)
    n01 = _hash2_grid(x0, y1, salt)
    n11 = _hash2_grid(x1, y1, salt)

    a = n00 * (1.0 - sx) + n10 * sx
    b = n01 * (1.0 - sx) + n11 * sx
    return a * (1.0 - sy) + b * sy


def periodic_fbm(u: np.ndarray, v: np.ndarray, base_period: int, octaves: int, salt: float) -> np.ndarray:
    total = np.zeros_like(u, dtype=np.float32)
    amp = 0.5
    norm = 0.0
    period = base_period
    for i in range(octaves):
        total += amp * periodic_value_noise(u, v, period, salt + i * 19.37)
        norm += amp
        amp *= 0.5
        period *= 2
    return total / norm


# ---------------------------------------------------------------------------
# Periodic European *Bogenpflaster* (arched-fan) cobblestone seed layout
# ---------------------------------------------------------------------------


def _relax_torus_lloyd(su: np.ndarray, sv: np.ndarray, iterations: int = 2, blend: float = 0.38) -> tuple[np.ndarray, np.ndarray]:
    """Gentle periodic Lloyd centroid relaxation on a 192x192 torus grid.

    Smooths out any oversized cusp wedges or narrow pinches while preserving
    the unmistakable sweeping concentric *Bogenpflaster* arch structure.
    """
    n = len(su)
    res = 192
    g = (np.arange(res, dtype=np.float32) + 0.5) / res
    gu, gv = np.meshgrid(g, g)
    uf = gu.ravel()
    vf = gv.ravel()

    su = su.copy()
    sv = sv.copy()
    for _ in range(iterations):
        # Assign each grid sample to its nearest periodic seed (chunked for speed).
        nearest = np.empty(len(uf), dtype=np.int32)
        chunk = 4096
        for i0 in range(0, len(uf), chunk):
            i1 = min(len(uf), i0 + chunk)
            du = uf[i0:i1, None] - su[None, :]
            du -= np.round(du)
            dv = vf[i0:i1, None] - sv[None, :]
            dv -= np.round(dv)
            nearest[i0:i1] = np.argmin(du * du + dv * dv, axis=1)

        # Compute toroidal displacement from each seed to its cell centroid.
        du_n = uf - su[nearest]
        du_n -= np.round(du_n)
        dv_n = vf - sv[nearest]
        dv_n -= np.round(dv_n)

        counts = np.bincount(nearest, minlength=n).astype(np.float32)
        sum_du = np.bincount(nearest, weights=du_n, minlength=n).astype(np.float32)
        sum_dv = np.bincount(nearest, weights=dv_n, minlength=n).astype(np.float32)

        valid = counts > 0
        su[valid] = (su[valid] + blend * (sum_du[valid] / counts[valid])) % 1.0
        sv[valid] = (sv[valid] + blend * (sum_dv[valid] / counts[valid])) % 1.0

    return su, sv


def build_fan_seeds() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Generate deterministic periodic cobblestone centers on [0, 1)^2 (3.0 m tile).

    Arranges 2 x 4 staggered European arched fans (*Bogenpflaster*) across the
    3.0 m tile (4 sweeping arches across a 6.0 m carriageway):
    - Concentric stone arcs sit at ~16.5-18.0 cm radial and arc pitch so every
      stone reads boldly at 1280x800 and 20-75 km/h.
    - Interlocking flank keystones straddle the boundary between side-by-side fans
      on alternating rings so NO vertical zipper seam ever forms between fans.
    - Gentle periodic Lloyd relaxation equalizes cell sizes cleanly (no oversized
      pie-slice wedges at fan saddles).
    """
    rng = np.random.default_rng(20261213)

    nx = 2
    ny = 4
    fan_w = TILE_M / nx  # 1.50 m
    fan_h = TILE_M / ny  # 0.75 m
    r_max = 1.125        # outer fan arch radius (m)

    # Ring radii (m) from each fan hub; tight saddle fill + crisp concentric arcs.
    rings = (
        (0.18, 0.175),  # ring 0: base saddle keystone
        (0.35, 0.175),  # ring 1
        (0.52, 0.176),  # ring 2
        (0.69, 0.176),  # ring 3
        (0.86, 0.178),  # ring 4
        (1.035, 0.180), # ring 5: proud outer arch crown
    )

    def inside_earlier_fan(px: float, py: float, cur_row: int, margin: float) -> bool:
        for pr in (cur_row - 1, cur_row - 2):
            pc_y = pr * fan_h
            for pc_col in range(-1, nx + 2):
                pc_x = (pc_col + 0.5 * (pr % 2)) * fan_w
                if math.hypot(px - pc_x, py - pc_y) < (r_max + margin):
                    return True
        return False

    pts_x: list[float] = []
    pts_y: list[float] = []
    ring_ids: list[int] = []

    for row in range(ny):
        cy = row * fan_h
        for col in range(nx):
            cx = (col + 0.5 * (row % 2)) * fan_w
            fan_phase_shift = float(rng.uniform(-0.32, 0.32))
            for r_idx, (rad, arc_step) in enumerate(rings):
                # Alternating rings either place a shared interlocking flank stone right ON
                # the right flank boundary (cx + fan_w/2) or stop short of it, eliminating
                # vertical zipper lines and mirror symmetry between side-by-side fans.
                straddle_flank = ((r_idx + row + col) % 2 == 0) and (rad > fan_w * 0.5)
                if straddle_flank:
                    max_dx = fan_w * 0.5 - 0.095
                else:
                    max_dx = fan_w * 0.5 - 0.056

                if rad <= max_dx:
                    theta_lim = math.radians(68.0)
                else:
                    theta_lim = math.asin(max(0.0, min(1.0, max_dx / rad)))

                arc_len = 2.0 * theta_lim * rad
                n_stones = max(1, int(round(arc_len / arc_step)))
                # Running-bond + per-fan asymmetric phase shift breaks left-right mirroring.
                ring_bond = (0.38 if (r_idx % 2 == 1) else -0.38) + fan_phase_shift * 0.55
                phase = ring_bond * (arc_step / max(rad, 0.18))

                if n_stones == 1:
                    thetas = [fan_phase_shift * 0.25]
                else:
                    step_t = (2.0 * theta_lim) / n_stones
                    thetas = [-theta_lim + (i + 0.5) * step_t + phase * 0.45 for i in range(n_stones)]

                for th in thetas:
                    if abs(th) > theta_lim + 0.03:
                        continue
                    jr = float(rng.uniform(-0.008, 0.008))
                    jt = float(rng.uniform(-0.010, 0.010)) / max(rad, 0.25)
                    r_j = rad + jr
                    th_j = th + jt
                    px = cx + r_j * math.sin(th_j)
                    py = cy + r_j * math.cos(th_j)

                    if abs(px - cx) > fan_w * 0.5 - 0.045:
                        continue
                    if inside_earlier_fan(px, py, row, margin=0.038):
                        continue

                    pts_x.append(px % TILE_M)
                    pts_y.append(py % TILE_M)
                    ring_ids.append(r_idx)

                # Add one shared interlocking flank keystone directly on the right boundary
                # `x = cx + fan_w/2` (owned once per fan -> covers all vertical seams seamlessly).
                if straddle_flank:
                    dx_flank = fan_w * 0.5
                    dy_flank = math.sqrt(max(0.0, rad * rad - dx_flank * dx_flank))
                    px = cx + dx_flank + float(rng.uniform(-0.012, 0.012))
                    py = cy + dy_flank + float(rng.uniform(-0.010, 0.010))
                    if not inside_earlier_fan(px, py, row, margin=0.030):
                        pts_x.append(px % TILE_M)
                        pts_y.append(py % TILE_M)
                        ring_ids.append(r_idx)

            # Ensure the fan saddle cusp (just above the two rear outer arcs) always has
            # a clean keystone so no giant 5-way Voronoi wedge can ever open up.
            saddle_y = cy + 0.165
            if not inside_earlier_fan(cx, saddle_y, row, margin=0.020):
                pts_x.append((cx + float(rng.uniform(-0.012, 0.012))) % TILE_M)
                pts_y.append(saddle_y % TILE_M)
                ring_ids.append(0)

    su = (np.array(pts_x, dtype=np.float32) / TILE_M) % 1.0
    sv = (np.array(pts_y, dtype=np.float32) / TILE_M) % 1.0
    ring_arr = np.array(ring_ids, dtype=np.int32)

    # Deduplicate any seeds closer than 12.5 cm before relaxation.
    keep = np.ones(len(su), dtype=bool)
    for i in range(len(su)):
        if not keep[i]:
            continue
        du = su[i + 1 :] - su[i]
        du -= np.round(du)
        dv = sv[i + 1 :] - sv[i]
        dv -= np.round(dv)
        d = np.hypot(du, dv)
        dup = np.where(d < (0.125 / TILE_M))[0]
        if len(dup) > 0:
            keep[i + 1 + dup] = False

    su = su[keep]
    sv = sv[keep]
    ring_arr = ring_arr[keep]

    # Gentle 2-pass toroidal Lloyd relaxation equalizes stone area without washing out
    # the sweeping *Bogenpflaster* arch curves.
    su, sv = _relax_torus_lloyd(su, sv, iterations=2, blend=0.34)

    return su, sv, ring_arr


# ---------------------------------------------------------------------------
# Smooth minimum helper for rounded cobblestone corners
# ---------------------------------------------------------------------------


def smin_poly(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    """Cubic polynomial smooth minimum (rounds convex Voronoi polygon corners cleanly)."""
    h = np.maximum(k - np.abs(a - b), 0.0) / k
    return np.minimum(a, b) - h * h * h * k * (1.0 / 6.0)


# ---------------------------------------------------------------------------
# Main texture synthesis: Albedo + Heightfield + OpenGL Tangent-Space Normal
# ---------------------------------------------------------------------------


def generate_cobble_textures() -> dict[str, float]:
    """Synthesize seamless 1024x1024 road_cobble.png and road_cobble_normal.png."""
    su, sv, ring_arr = build_fan_seeds()
    n_stones = len(su)
    print(f"Generated {n_stones} periodic Bogenpflaster cobblestone seeds ({TILE_M:.1f} m x {TILE_M:.1f} m tile)")

    rng = np.random.default_rng(771234)

    # Rich matte travel-poster alpine stone palette (sRGB).
    palette = np.array(
        [
            hex_to_srgb("#6A7582"),  # 0: cool blue-slate granite
            hex_to_srgb("#7C8894"),  # 1: lighter cool alpine granite
            hex_to_srgb("#8C98A4"),  # 2: sunlit pale slate-granite accent
            hex_to_srgb("#948C7E"),  # 3: warm sunlit alpine ochre-grey
            hex_to_srgb("#A69984"),  # 4: warm pale alpine ochre-granite
            hex_to_srgb("#7B7075"),  # 5: dusty porphyry mauve-grey
            hex_to_srgb("#6C6167"),  # 6: deeper porphyry rose-slate
            hex_to_srgb("#4E5662"),  # 7: darker basalt accent sett
        ],
        dtype=np.float32,
    )
    weights = np.array([0.21, 0.16, 0.08, 0.16, 0.11, 0.10, 0.05, 0.13], dtype=np.float64)
    weights /= weights.sum()

    stone_pal_idx = rng.choice(len(palette), size=n_stones, p=weights)
    # Emphasize proud outer arch crowns (ring 5) and saddle keystones (ring 0) slightly so
    # the sweeping *Bogenpflaster* fan geometry reads effortlessly at 20-75 km/h.
    for i in range(n_stones):
        if ring_arr[i] == 5 and rng.random() < 0.42:
            stone_pal_idx[i] = int(rng.choice([1, 2, 4, 7], p=[0.30, 0.28, 0.27, 0.15]))
        elif ring_arr[i] == 0 and rng.random() < 0.48:
            stone_pal_idx[i] = int(rng.choice([3, 4, 7], p=[0.38, 0.37, 0.25]))

    stone_base_col = palette[stone_pal_idx].copy()
    val_jitter = rng.uniform(-0.042, 0.048, size=(n_stones, 1)).astype(np.float32)
    warm_jitter = rng.uniform(-0.018, 0.018, size=(n_stones, 1)).astype(np.float32)
    stone_base_col[:, 0] += val_jitter[:, 0] + warm_jitter[:, 0]
    stone_base_col[:, 1] += val_jitter[:, 0] + warm_jitter[:, 0] * 0.35
    stone_base_col[:, 2] += val_jitter[:, 0] - warm_jitter[:, 0] * 0.85
    stone_base_col = np.clip(stone_base_col, 0.27, 0.78)

    # Per-stone height, sculpted plateau tilt, and cleaved stone-facet orientation.
    stone_height = rng.uniform(0.83, 1.05, size=n_stones).astype(np.float32)
    stone_height += np.where(ring_arr == 5, 0.04, 0.0).astype(np.float32)
    stone_tilt_u = rng.uniform(-0.65, 0.65, size=n_stones).astype(np.float32)
    stone_tilt_v = rng.uniform(-0.65, 0.65, size=n_stones).astype(np.float32)
    stone_crown = rng.uniform(0.08, 0.14, size=n_stones).astype(np.float32)
    # Random per-stone broad cleavage angle (gives hard chiseled granite look, not rubber).
    facet_ang = rng.uniform(0.0, math.tau, size=n_stones).astype(np.float32)
    facet_dir_u = np.cos(facet_ang)
    facet_dir_v = np.sin(facet_ang)
    facet_off = rng.uniform(-0.018, 0.018, size=n_stones).astype(np.float32)
    facet_strength = rng.uniform(0.030, 0.055, size=n_stones).astype(np.float32)

    # Cartesian periodic grid: y = 0 at bottom (v = 0), y = H-1 at top (v -> 1).
    grid_1d = (np.arange(TEX_SIZE, dtype=np.float32) + 0.5) / TEX_SIZE
    uu, vv = np.meshgrid(grid_1d, grid_1d)

    # Subtle hand-dressed granite chisel irregularity along stone edges (100% periodic).
    warp_u = (periodic_fbm(uu, vv, 14, 2, 11.3) - 0.5) * (0.014 / TILE_M)
    warp_v = (periodic_fbm(uu, vv, 14, 2, 29.7) - 0.5) * (0.014 / TILE_M)
    uw = (uu + warp_u) % 1.0
    vw = (vv + warp_v) % 1.0

    # Broad painterly stone texture layers (low-frequency matte travel-poster character).
    broad_grain = periodic_fbm(uu, vv, 10, 2, 43.1)
    med_mineral = periodic_fbm(uu, vv, 22, 2, 71.9)
    mortar_sand = periodic_fbm(uu, vv, 30, 2, 103.5)

    cell_id = np.empty((TEX_SIZE, TEX_SIZE), dtype=np.int32)
    edge_dist_m = np.empty((TEX_SIZE, TEX_SIZE), dtype=np.float32)
    rel_u_m = np.empty((TEX_SIZE, TEX_SIZE), dtype=np.float32)
    rel_v_m = np.empty((TEX_SIZE, TEX_SIZE), dtype=np.float32)
    rad_from_center_m = np.empty((TEX_SIZE, TEX_SIZE), dtype=np.float32)

    k_neighbors = 8
    corner_round_m = 0.022  # crisp worn-granite corner chamfer (2.2 cm, firm stone look)
    strip = 32

    for y0 in range(0, TEX_SIZE, strip):
        y1 = min(TEX_SIZE, y0 + strip)
        u_flat = uw[y0:y1, :].ravel()
        v_flat = vw[y0:y1, :].ravel()

        du = u_flat[:, None] - su[None, :]
        du -= np.round(du)
        dv = v_flat[:, None] - sv[None, :]
        dv -= np.round(dv)
        d2 = du * du + dv * dv

        idx_k = np.argpartition(d2, k_neighbors, axis=1)[:, :k_neighbors]
        d2_k = np.take_along_axis(d2, idx_k, axis=1)
        order = np.argsort(d2_k, axis=1)
        idx_k = np.take_along_axis(idx_k, order, axis=1)
        d2_k = np.take_along_axis(d2_k, order, axis=1)

        c0 = idx_k[:, 0]
        d2_0 = d2_k[:, 0]

        ru0 = np.take_along_axis(du, c0[:, None], axis=1)[:, 0] * TILE_M
        rv0 = np.take_along_axis(dv, c0[:, None], axis=1)[:, 0] * TILE_M

        s0_u = su[c0]
        s0_v = sv[c0]
        sdf = np.full(len(u_flat), 10.0, dtype=np.float32)
        for nb in range(1, k_neighbors):
            cn = idx_k[:, nb]
            sdu = su[cn] - s0_u
            sdu -= np.round(sdu)
            sdv = sv[cn] - s0_v
            sdv -= np.round(sdv)
            sep = np.hypot(sdu, sdv) * TILE_M
            e_m = (d2_k[:, nb] - d2_0) * (TILE_M * TILE_M) / np.maximum(2.0 * sep, 1e-5)
            sdf = smin_poly(sdf, e_m, corner_round_m)

        shape = (y1 - y0, TEX_SIZE)
        cell_id[y0:y1, :] = c0.reshape(shape)
        edge_dist_m[y0:y1, :] = np.maximum(sdf, 0.0).reshape(shape)
        rel_u_m[y0:y1, :] = ru0.reshape(shape)
        rel_v_m[y0:y1, :] = rv0.reshape(shape)
        rad_from_center_m[y0:y1, :] = np.sqrt(np.maximum(d2_0, 0.0)).reshape(shape) * TILE_M

    # -----------------------------------------------------------------------
    # Heightfield construction (crisp chamfered granite shoulders + faceted top)
    # -----------------------------------------------------------------------
    # Bold ~2.0 cm full mortar trench + crisp 2.2 cm chamfered granite bevel shoulder
    # leading onto a firm, gently pillowed & cleaved top plateau.
    mortar_half_m = 0.0102
    bevel_w_m = 0.022

    t_bevel = np.clip((edge_dist_m - mortar_half_m) / bevel_w_m, 0.0, 1.0)
    # Firm stone chamfer: steep crisp rise out of mortar, cleanly cresting onto plateau.
    bevel_profile = t_bevel * t_bevel * (3.0 - 2.0 * t_bevel)
    bevel_profile = 1.0 - np.power(1.0 - bevel_profile, 1.75)

    stone_mask = np.clip((edge_dist_m - mortar_half_m * 0.72) / (mortar_half_m * 0.55), 0.0, 1.0)
    stone_mask = stone_mask * stone_mask * (3.0 - 2.0 * stone_mask)

    per_h = stone_height[cell_id]
    per_crown = stone_crown[cell_id]
    per_tu = stone_tilt_u[cell_id]
    per_tv = stone_tilt_v[cell_id]

    # Subtle granite cleavage plane across each stone top (broad graphic facet break).
    f_proj = rel_u_m * facet_dir_u[cell_id] + rel_v_m * facet_dir_v[cell_id] + facet_off[cell_id]
    # Soft tanh step across the stone's chisel ridge (1 broad facet break per stone, zero grit).
    cleave_step = np.tanh(f_proj * 38.0).astype(np.float32)
    cleave_h = cleave_step * facet_strength[cell_id] * 0.45

    # Gentle pillow dome across stone top.
    dome = np.clip(1.0 - (rad_from_center_m / 0.125) ** 2, 0.0, 1.0)
    dome_h = per_crown * (dome ** 0.75)

    # Slight per-stone face tilt so adjacent cobbles catch alpine sunlight individually.
    tilt_h = (per_tu * rel_u_m + per_tv * rel_v_m) * 0.36
    stone_wave = (broad_grain - 0.5) * 0.045 + (med_mineral - 0.5) * 0.020

    stone_surface_h = np.clip(
        0.12 + bevel_profile * (0.68 * per_h + dome_h + tilt_h + cleave_h + stone_wave),
        0.0,
        1.0,
    )
    mortar_h = 0.03 + (mortar_sand - 0.5) * 0.045
    height = mortar_h * (1.0 - stone_mask) + stone_surface_h * stone_mask
    height = np.clip(height, 0.0, 1.0).astype(np.float32)

    # Single-pass periodic 3x3 Gaussian blur on heightfield only for clean mipmap-safe normals.
    h_smooth = (
        4.0 * height
        + 2.0 * (
            np.roll(height, 1, axis=0)
            + np.roll(height, -1, axis=0)
            + np.roll(height, 1, axis=1)
            + np.roll(height, -1, axis=1)
        )
        + (
            np.roll(np.roll(height, 1, axis=0), 1, axis=1)
            + np.roll(np.roll(height, 1, axis=0), -1, axis=1)
            + np.roll(np.roll(height, -1, axis=0), 1, axis=1)
            + np.roll(np.roll(height, -1, axis=0), -1, axis=1)
        )
    ) / 16.0

    # -----------------------------------------------------------------------
    # OpenGL Tangent-Space Normal Map (+X right R, +Y up G, +Z out B)
    # -----------------------------------------------------------------------
    h_tl = np.roll(np.roll(h_smooth, -1, axis=0), +1, axis=1)
    h_t  = np.roll(h_smooth, -1, axis=0)
    h_tr = np.roll(np.roll(h_smooth, -1, axis=0), -1, axis=1)
    h_l  = np.roll(h_smooth, +1, axis=1)
    h_r  = np.roll(h_smooth, -1, axis=1)
    h_bl = np.roll(np.roll(h_smooth, +1, axis=0), +1, axis=1)
    h_b  = np.roll(h_smooth, +1, axis=0)
    h_br = np.roll(np.roll(h_smooth, +1, axis=0), -1, axis=1)

    gx = ((h_tr + 2.0 * h_r + h_br) - (h_tl + 2.0 * h_l + h_bl)) * 0.125
    gy = ((h_tl + 2.0 * h_t + h_tr) - (h_bl + 2.0 * h_b + h_br)) * 0.125

    normal_strength = 6.8
    nx = -gx * normal_strength
    ny = -gy * normal_strength
    nz = np.ones_like(nx, dtype=np.float32)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len

    n_rgb = np.stack([nx * 0.5 + 0.5, ny * 0.5 + 0.5, nz * 0.5 + 0.5], axis=-1)
    n_u8_cart = np.clip(np.floor(n_rgb * 255.0 + 0.5), 0.0, 255.0).astype(np.uint8)
    normal_u8 = n_u8_cart[::-1, :, :]

    # -----------------------------------------------------------------------
    # Stylized Matte Albedo Construction (strictly in [0.18..0.85] sRGB lum)
    # -----------------------------------------------------------------------
    col = stone_base_col[cell_id].copy()

    # Broad painterly granite plane break + subtle cleaved facet contrast on each cobble top.
    plane_mod = (broad_grain - 0.5) * 0.075 + (med_mineral - 0.5) * 0.032
    facet_shade = cleave_step * facet_strength[cell_id] * 0.65 * t_bevel
    col += (plane_mod + facet_shade)[:, :, None]

    # Crisp sunlit chamfer-rim catchlight along the top/upper-left bevel shoulder & crown
    # so stones read sculpturally even under grazing Burley diffuse shading.
    shoulder_band = np.sin(np.clip(t_bevel, 0.0, 1.0) * math.pi)
    light_dir_cue = np.clip(0.52 + 0.40 * ny - 0.22 * nx, 0.0, 1.0)
    crown_lift = 0.048 * dome + 0.088 * shoulder_band * light_dir_cue
    col[:, :, 0] += crown_lift * 1.08
    col[:, :, 1] += crown_lift * 1.03
    col[:, :, 2] += crown_lift * 0.90

    # Cool alpine shadow lip on lower/opposite bevel edge.
    cool_lip = shoulder_band * np.clip(-0.82 * ny + 0.35 * nx, 0.0, 1.0) * 0.072
    col[:, :, 0] -= cool_lip * 1.08
    col[:, :, 1] -= cool_lip * 0.94
    col[:, :, 2] -= cool_lip * 0.64

    # Soft recessed joint ambient occlusion along the lower stone collar.
    joint_ao = 0.74 + 0.26 * (t_bevel ** 0.55)
    col *= joint_ao[:, :, None]

    # Crisp deep cool-charcoal mortar / sand-packed joints (#2E3540 to #3C4450).
    mortar_dark = np.array(hex_to_srgb("#2D343F"), dtype=np.float32)
    mortar_mid = np.array(hex_to_srgb("#3A424E"), dtype=np.float32)
    mortar_sand_col = np.array(hex_to_srgb("#4A4E55"), dtype=np.float32)
    m_t = np.clip(mortar_sand * 1.15 - 0.08, 0.0, 1.0)[:, :, None]
    mortar_col = mortar_dark * (1.0 - m_t) + mortar_mid * m_t
    sand_pocket = np.clip(1.0 - edge_dist_m / (mortar_half_m * 0.92), 0.0, 1.0)
    sand_mix = (sand_pocket * np.clip((mortar_sand - 0.45) * 1.5, 0.0, 1.0))[:, :, None] * 0.45
    mortar_col = mortar_col * (1.0 - sand_mix) + mortar_sand_col * sand_mix

    albedo = mortar_col * (1.0 - stone_mask[:, :, None]) + col * stone_mask[:, :, None]

    # Enforce strict art-direction sRGB luminance guardrails [0.18..0.85].
    albedo = np.clip(albedo, 0.0, 1.0)
    lum = 0.2126 * albedo[:, :, 0] + 0.7152 * albedo[:, :, 1] + 0.0722 * albedo[:, :, 2]

    safe_floor = 0.192
    safe_ceil = 0.835
    low_mask = lum < safe_floor
    if np.any(low_mask):
        scale = safe_floor / np.maximum(lum[low_mask], 1e-4)
        albedo[low_mask] = np.clip(albedo[low_mask] * scale[:, None], 0.0, 1.0)
    high_mask = lum > safe_ceil
    if np.any(high_mask):
        scale = safe_ceil / lum[high_mask]
        albedo[high_mask] = np.clip(albedo[high_mask] * scale[:, None], 0.0, 1.0)

    albedo_u8_cart = np.clip(np.floor(albedo * 255.0 + 0.5), 0.0, 255.0).astype(np.uint8)
    albedo_u8 = albedo_u8_cart[::-1, :, :]

    albedo_q = albedo_u8.astype(np.float64) / 255.0
    lum_q = 0.2126 * albedo_q[:, :, 0] + 0.7152 * albedo_q[:, :, 1] + 0.0722 * albedo_q[:, :, 2]
    lum_min = float(lum_q.min())
    lum_max = float(lum_q.max())
    lum_mean = float(lum_q.mean())

    if lum_min < LUM_MIN_ALLOWED or lum_max > LUM_MAX_ALLOWED:
        raise RuntimeError(
            f"road_cobble.png sRGB luminance [{lum_min:.4f}..{lum_max:.4f}] outside "
            f"allowed [{LUM_MIN_ALLOWED:.2f}..{LUM_MAX_ALLOWED:.2f}]"
        )

    albedo_f = albedo_u8.astype(np.float32) / 255.0
    h_seam = float(np.mean(np.abs(albedo_f[:, 0, :] - albedo_f[:, -1, :])))
    h_int = float(np.mean(np.abs(albedo_f[:, 512, :] - albedo_f[:, 511, :])))
    v_seam = float(np.mean(np.abs(albedo_f[0, :, :] - albedo_f[-1, :, :])))
    v_int = float(np.mean(np.abs(albedo_f[512, :, :] - albedo_f[511, :, :])))

    write_png_rgb(ALBEDO_PATH, albedo_u8)
    write_png_rgb(NORMAL_PATH, normal_u8)

    n_f = normal_u8.astype(np.float32) / 255.0
    n_mean = (float(n_f[:, :, 0].mean()), float(n_f[:, :, 1].mean()), float(n_f[:, :, 2].mean()))

    print(
        f"wrote {ALBEDO_PATH} ({TEX_SIZE}x{TEX_SIZE}) "
        f"sRGB lum min={lum_min:.4f} mean={lum_mean:.4f} max={lum_max:.4f}"
    )
    print(
        f"  seam check: horiz_edge={h_seam:.4f} (int={h_int:.4f}), "
        f"vert_edge={v_seam:.4f} (int={v_int:.4f})"
    )
    print(
        f"wrote {NORMAL_PATH} ({TEX_SIZE}x{TEX_SIZE}) "
        f"mean RGB=({n_mean[0]*255:.1f}, {n_mean[1]*255:.1f}, {n_mean[2]*255:.1f}) "
        f"min_Z={int(normal_u8[:, :, 2].min())}"
    )

    return {
        "n_stones": float(n_stones),
        "lum_min": lum_min,
        "lum_mean": lum_mean,
        "lum_max": lum_max,
        "h_seam": h_seam,
        "v_seam": v_seam,
    }


# ---------------------------------------------------------------------------
# Blender 5.3 EEVEE Studio Contact-Sheet Renderer
# ---------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for img in list(bpy.data.images):
        bpy.data.images.remove(img)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)
    for mesh in list(bpy.data.meshes):
        bpy.data.meshes.remove(mesh)


def make_cobble_material(albedo_path: str, normal_path: str, normal_strength: float = 1.0) -> bpy.types.Material:
    """Create matte alpine road material (Blender 5.3: do NOT assign Material.use_nodes)."""
    mat = bpy.data.materials.new("RoadCobbleMat")
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.92
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.03

    tex_alb = nt.nodes.new("ShaderNodeTexImage")
    img_alb = bpy.data.images.load(albedo_path, check_existing=True)
    img_alb.colorspace_settings.name = "sRGB"
    tex_alb.image = img_alb
    tex_alb.extension = "REPEAT"

    tex_nrm = nt.nodes.new("ShaderNodeTexImage")
    img_nrm = bpy.data.images.load(normal_path, check_existing=True)
    img_nrm.colorspace_settings.name = "Non-Color"
    tex_nrm.image = img_nrm
    tex_nrm.extension = "REPEAT"

    nrm_node = nt.nodes.new("ShaderNodeNormalMap")
    nrm_node.space = "TANGENT"
    nrm_node.inputs["Strength"].default_value = normal_strength

    nt.links.new(tex_alb.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex_nrm.outputs["Color"], nrm_node.inputs["Color"])
    nt.links.new(nrm_node.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_flat_matte_material(name: str, hex_col: str, roughness: float = 0.95) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    lin = srgb_to_linear(hex_to_srgb(hex_col))
    bsdf.inputs["Base Color"].default_value = (lin[0], lin[1], lin[2], 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.02
    return mat


def make_gravel_material() -> bpy.types.Material:
    """Matte alpine gravel shoulder material matching art-direction road verge."""
    mat = bpy.data.materials.new("GravelShoulder")
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 10.0
    noise.inputs["Detail"].default_value = 2.0
    noise.inputs["Roughness"].default_value = 0.55

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    c0 = srgb_to_linear(hex_to_srgb("#6E6557"))
    c1 = srgb_to_linear(hex_to_srgb("#8C8170"))
    ramp.color_ramp.elements[0].position = 0.30
    ramp.color_ramp.elements[0].color = (c0[0], c0[1], c0[2], 1.0)
    ramp.color_ramp.elements[1].position = 0.75
    ramp.color_ramp.elements[1].color = (c1[0], c1[1], c1[2], 1.0)

    nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def setup_alpine_world(scene: bpy.types.Scene, gradient: bool = False) -> None:
    world = scene.world or bpy.data.worlds.new("AlpineWorld")
    scene.world = world
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")

    if not gradient:
        c = srgb_to_linear(hex_to_srgb("#8CA9BC"))
        bg.inputs["Color"].default_value = (c[0], c[1], c[2], 1.0)
        bg.inputs["Strength"].default_value = 0.72
    else:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        hor = srgb_to_linear(hex_to_srgb("#9DBAC8"))
        zen = srgb_to_linear(hex_to_srgb("#3B6D8C"))
        ramp.color_ramp.elements[0].position = 0.02
        ramp.color_ramp.elements[0].color = (hor[0], hor[1], hor[2], 1.0)
        ramp.color_ramp.elements[1].position = 0.40
        ramp.color_ramp.elements[1].color = (zen[0], zen[1], zen[2], 1.0)

        nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
        nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 0.88

    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def build_uv_quad(
    name: str,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z: float,
    u0: float,
    u1: float,
    v0: float,
    v1: float,
    mat: bpy.types.Material,
    subdiv_x: int = 1,
    crown_m: float = 0.0,
) -> bpy.types.Object:
    """Create a clean flat or gently crowned road quad strip with exact UV mapping."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    nx = max(1, subdiv_x)
    verts_bot = []
    verts_top = []
    for i in range(nx + 1):
        t = i / nx
        x = x0 + (x1 - x0) * t
        c = 1.0 - (2.0 * t - 1.0) ** 2
        zc = z + crown_m * c
        verts_bot.append(bm.verts.new((x, y0, zc)))
        verts_top.append(bm.verts.new((x, y1, zc)))

    for i in range(nx):
        t0 = i / nx
        t1 = (i + 1) / nx
        ua = u0 + (u1 - u0) * t0
        ub = u0 + (u1 - u0) * t1
        f = bm.faces.new((verts_bot[i], verts_bot[i + 1], verts_top[i + 1], verts_top[i]))
        f.smooth = crown_m > 0.0
        uvs = ((ua, v0), (ub, v0), (ub, v1), (ua, v1))
        for loop, uv in zip(f.loops, uvs):
            loop[uv_layer].uv = uv

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return obj


def build_kerb_strip(name: str, x_inner: float, side: float, y0: float, y1: float, mat: bpy.types.Material) -> bpy.types.Object:
    """Build segmented chamfered alpine granite curbstones flanking the 6 m carriageway."""
    bm = bmesh.new()
    block_len = 0.85
    gap = 0.016
    kerb_w = 0.24
    kerb_h = 0.115
    chamfer = 0.032

    y = y0
    while y < y1 - 0.1:
        yb0 = y
        yb1 = min(y1, y + block_len - gap)
        if side < 0:
            prof = [
                (x_inner, -0.04),
                (x_inner - kerb_w, -0.04),
                (x_inner - kerb_w, kerb_h - 0.015),
                (x_inner - chamfer, kerb_h),
                (x_inner, kerb_h - chamfer),
            ]
        else:
            prof = [
                (x_inner, -0.04),
                (x_inner, kerb_h - chamfer),
                (x_inner + chamfer, kerb_h),
                (x_inner + kerb_w, kerb_h - 0.015),
                (x_inner + kerb_w, -0.04),
            ]
        ring0 = [bm.verts.new((px, yb0, pz)) for px, pz in prof]
        ring1 = [bm.verts.new((px, yb1, pz)) for px, pz in prof]
        n = len(prof)
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((ring0[i], ring0[j], ring1[j], ring1[i]))
        bm.faces.new(list(reversed(ring0)))
        bm.faces.new(ring1)
        y += block_len

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return obj


def build_alpine_backdrop(y_far: float) -> None:
    """Clean distant alpine meadow plane + stepped atmospheric mountain ridge layers."""
    meadow_mat = make_flat_matte_material("AlpineMeadow", "#5E7C3E", roughness=0.96)
    ridge_near_mat = make_flat_matte_material("RidgeNear", "#6A879C", roughness=0.96)
    ridge_far_mat = make_flat_matte_material("RidgeFar", "#86A4B8", roughness=0.96)

    # Flanking meadow verges outside the 9 m road deck.
    build_uv_quad("MeadowLeft", -65.0, -4.45, -2.0, y_far + 28.0, -0.03, 0, 1, 0, 1, meadow_mat)
    build_uv_quad("MeadowRight", 4.45, 65.0, -2.0, y_far + 28.0, -0.03, 0, 1, 0, 1, meadow_mat)
    # Distant meadow floor extending cleanly to horizon behind the road strip.
    build_uv_quad("MeadowFar", -65.0, 65.0, y_far - 0.1, y_far + 65.0, -0.05, 0, 1, 0, 1, meadow_mat)

    def add_ridge_band(name: str, pts: list[tuple[float, float, float]], mat: bpy.types.Material) -> None:
        bm = bmesh.new()
        base_v = [bm.verts.new((x, y, -1.5)) for x, y, _ in pts]
        peak_v = [bm.verts.new((x, y, z)) for x, y, z in pts]
        for i in range(len(pts) - 1):
            bm.faces.new((base_v[i], base_v[i + 1], peak_v[i + 1], peak_v[i]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        obj.data.materials.append(mat)

    # Stepped travel-poster ridge silhouettes well behind the road deck.
    add_ridge_band(
        "HorizonRidgeNear",
        [
            (-95.0, y_far + 58.0, 4.0),
            (-62.0, y_far + 56.0, 14.0),
            (-30.0, y_far + 58.0, 9.0),
            (-8.0,  y_far + 60.0, 12.5),
            (18.0,  y_far + 58.0, 7.5),
            (46.0,  y_far + 56.0, 15.5),
            (95.0,  y_far + 58.0, 5.0),
        ],
        ridge_near_mat,
    )
    add_ridge_band(
        "HorizonRidgeFar",
        [
            (-120.0, y_far + 92.0, 10.0),
            (-76.0,  y_far + 90.0, 26.0),
            (-34.0,  y_far + 92.0, 21.0),
            (4.0,    y_far + 94.0, 29.0),
            (42.0,   y_far + 91.0, 22.0),
            (84.0,   y_far + 90.0, 28.0),
            (120.0,  y_far + 92.0, 12.0),
        ],
        ridge_far_mat,
    )


def configure_render(scene: bpy.types.Scene, res_x: int, res_y: int, out_path: str) -> None:
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0


def render_with_eevee(scene: bpy.types.Scene, label: str) -> None:
    for eng in ("BLENDER_EEVEE", "CYCLES"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 32
            bpy.ops.render.render(write_still=True)
            print(f"rendered {label} with {eng}")
            return
        except Exception as exc:
            print(f"render {label} with {eng} failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"All render engines failed for {label}")


def render_panel_tile_2x2(out_path: str, size_px: int = 960) -> None:
    """Left panel: orthographic 2x2 tile-repeat seam check under matte raking daylight."""
    clear_scene()
    scene = bpy.context.scene
    setup_alpine_world(scene, gradient=False)

    cobble_mat = make_cobble_material(ALBEDO_PATH, NORMAL_PATH, normal_strength=1.0)
    build_uv_quad(
        "Tile2x2Plane",
        -3.0,
        3.0,
        -3.0,
        3.0,
        0.0,
        0.0,
        2.0,
        0.0,
        2.0,
        cobble_mat,
    )

    frame_mat = make_flat_matte_material("FrameMat", "#182130", roughness=0.95)
    tick_mat = make_flat_matte_material("TickMat", "#FFD166", roughness=0.95)
    bw = 0.18
    build_uv_quad("FrameL", -3.0 - bw, -3.0, -3.0 - bw, 3.0 + bw, -0.002, 0, 1, 0, 1, frame_mat)
    build_uv_quad("FrameR", 3.0, 3.0 + bw, -3.0 - bw, 3.0 + bw, -0.002, 0, 1, 0, 1, frame_mat)
    build_uv_quad("FrameB", -3.0, 3.0, -3.0 - bw, -3.0, -0.002, 0, 1, 0, 1, frame_mat)
    build_uv_quad("FrameT", -3.0, 3.0, 3.0, 3.0 + bw, -0.002, 0, 1, 0, 1, frame_mat)
    tw, tl = 0.03, 0.13
    build_uv_quad("TickL", -3.0 - tl, -3.02, -tw, tw, 0.001, 0, 1, 0, 1, tick_mat)
    build_uv_quad("TickR", 3.02, 3.0 + tl, -tw, tw, 0.001, 0, 1, 0, 1, tick_mat)
    build_uv_quad("TickB", -tw, tw, -3.0 - tl, -3.02, 0.001, 0, 1, 0, 1, tick_mat)
    build_uv_quad("TickT", -tw, tw, 3.02, 3.0 + tl, 0.001, 0, 1, 0, 1, tick_mat)

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.7
    sun.data.color = (1.0, 0.97, 0.91)
    sun.rotation_euler = (math.radians(40.0), math.radians(-22.0), math.radians(-25.0))

    bpy.ops.object.camera_add(location=(0.0, 0.0, 10.0))
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 6.32
    cam.rotation_euler = (0.0, 0.0, 0.0)
    scene.camera = cam

    configure_render(scene, size_px, size_px, out_path)
    render_with_eevee(scene, "panel_2x2_tile")


def render_panel_rider_deck(out_path: str, res_x: int = 1280, res_y: int = 960) -> None:
    """Right panel: rider's-eye perspective down a 9 m alpine village road deck."""
    clear_scene()
    scene = bpy.context.scene
    setup_alpine_world(scene, gradient=True)

    deck_len = 36.0
    cobble_mat = make_cobble_material(ALBEDO_PATH, NORMAL_PATH, normal_strength=1.10)
    kerb_mat = make_flat_matte_material("GraniteKerb", "#8C939B", roughness=0.94)
    gravel_mat = make_gravel_material()

    # 6.0 m cobbled carriageway (X in [-3.0, +3.0], exact tile_m = 3.0 -> 2 tiles across).
    build_uv_quad(
        "CobbleCarriageway",
        -3.0,
        3.0,
        0.0,
        deck_len,
        0.0,
        -1.0,
        1.0,
        0.0,
        deck_len / TILE_M,
        cobble_mat,
        subdiv_x=8,
        crown_m=0.032,
    )

    build_kerb_strip("KerbLeft", -3.0, -1.0, 0.0, deck_len, kerb_mat)
    build_kerb_strip("KerbRight", 3.0, +1.0, 0.0, deck_len, kerb_mat)

    build_uv_quad("ShoulderLeft", -4.5, -3.0, 0.0, deck_len, -0.012, 0.0, 1.0, 0.0, 12.0, gravel_mat)
    build_uv_quad("ShoulderRight", 3.0, 4.5, 0.0, deck_len, -0.012, 0.0, 1.0, 0.0, 12.0, gravel_mat)

    build_alpine_backdrop(deck_len)

    # Neutral matte alpine morning daylight angled to bring out beveled stone shoulders.
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.9
    sun.data.color = (1.0, 0.96, 0.89)
    sun.rotation_euler = (math.radians(48.0), math.radians(-18.0), math.radians(-42.0))

    bpy.ops.object.camera_add(location=(0.0, 0.65, 1.72))
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 36.0
    cam.data.clip_start = 0.05
    cam.data.clip_end = 300.0
    target = Vector((0.0, 10.8, 0.25))
    forward = (target - cam.location).normalized()
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()
    scene.camera = cam

    configure_render(scene, res_x, res_y, out_path)
    render_with_eevee(scene, "panel_rider_deck")


def load_png_rgb_u8(path: str) -> np.ndarray:
    """Load an RGB/RGBA PNG via Blender into a top-to-bottom (H, W, 3) uint8 numpy array."""
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size[0], img.size[1]
    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    bpy.data.images.remove(img)
    arr = buf.reshape((h, w, 4))[:, :, :3]
    u8 = np.clip(np.floor(arr * 255.0 + 0.5), 0.0, 255.0).astype(np.uint8)
    return u8[::-1, :, :]


def render_contact_sheet() -> None:
    """Render both verification panels and composite side-by-side into PREVIEW_PATH."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pp_road_cobble_") as tmpdir:
        left_path = os.path.join(tmpdir, "left_2x2.png")
        right_path = os.path.join(tmpdir, "right_deck.png")
        render_panel_tile_2x2(left_path, size_px=960)
        render_panel_rider_deck(right_path, res_x=1280, res_y=960)

        left_rgb = load_png_rgb_u8(left_path)
        right_rgb = load_png_rgb_u8(right_path)

    gap = 16
    h = left_rgb.shape[0]
    divider = np.empty((h, gap, 3), dtype=np.uint8)
    divider[:, :, :] = (11, 18, 32)  # UI ink #0B1220

    sheet = np.concatenate([left_rgb, divider, right_rgb], axis=1)
    write_png_rgb(PREVIEW_PATH, sheet)
    print(f"wrote {PREVIEW_PATH} ({sheet.shape[1]}x{sheet.shape[0]})")


def main() -> int:
    stats = generate_cobble_textures()
    render_contact_sheet()
    print(
        f"DONE road_cobble: tile_m={TILE_M:.1f} stones={int(stats['n_stones'])} "
        f"lum=[{stats['lum_min']:.4f}..{stats['lum_max']:.4f}] mean={stats['lum_mean']:.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
