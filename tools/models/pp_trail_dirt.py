# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized travel-poster Dirt Trail texture pair (trail_dirt).

Authored specifically for Penguin Pass narrow woodland/mountain singletrack dirt
trails (1.65 m rideable tread, tile_m = 2.2 m) so dirt singletrack trails carry
rich compacted forest hero-dirt, exposed gnarled trail roots, and fallen pine
needles rather than reusing or squashing the 9 m sun-baked farm road texture
(`road_dirt`).

Outputs:
- godot/assets/penguin-pass/textures/trail_dirt.png         (1024x1024 sRGB PNG)
- godot/assets/penguin-pass/textures/trail_dirt_normal.png  (1024x1024 linear OpenGL normal PNG)
- tools/models/previews/pp_trail_dirt.png                   (2x2 seam check + 1.65 m singletrack preview)

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_trail_dirt.py"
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
TILE_M = 2.2

ALBEDO_PATH = os.path.join(TEX_DIR, "trail_dirt.png")
NORMAL_PATH = os.path.join(TEX_DIR, "trail_dirt_normal.png")
PREVIEW_PATH = os.path.join(PREVIEW_DIR, "pp_trail_dirt.png")


# ---------------------------------------------------------------------------
# Exact PNG I/O (zero accidental gamma conversion on sRGB or linear normals)
# ---------------------------------------------------------------------------


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag)
    crc = zlib.crc32(data, crc) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def write_png_rgb_u8(path: str, rgb_u8: np.ndarray, *, srgb: bool = True) -> None:
    """Write an exact 8-bit RGB PNG atomically (row 0 = top of image)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w, c = rgb_u8.shape
    assert c == 3 and rgb_u8.dtype == np.uint8
    raw_rows = np.empty((h, 1 + w * 3), dtype=np.uint8)
    raw_rows[:, 0] = 0
    raw_rows[:, 1:] = rgb_u8.reshape(h, w * 3)
    compressed = zlib.compress(raw_rows.tobytes(), level=6)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    parts = [b"\x89PNG\r\n\x1a\n", _png_chunk(b"IHDR", ihdr)]
    if srgb:
        parts.append(_png_chunk(b"sRGB", b"\x00"))
    parts.append(_png_chunk(b"IDAT", compressed))
    parts.append(_png_chunk(b"IEND", b""))
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(b"".join(parts))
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
# Strictly periodic 2D procedural primitives (u = across trail, v = along trail)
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


def _periodic_ridged_fbm(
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
        n0 = _periodic_value_noise(u, v, cx, cy, seed + oi * 101)
        ridge = 1.0 - np.sqrt((2.0 * n0 - 1.0) ** 2 + 0.022)
        acc += amp * np.clip(ridge, 0.0, 1.0)
        norm += amp
        amp *= gain
        cx *= 2
        cy *= 2
    return acc / norm


def _periodic_torus_delta(a: np.ndarray, b: float) -> np.ndarray:
    return ((a - b + 0.5) % 1.0) - 0.5


# ---------------------------------------------------------------------------
# Stylized Forest Singletrack Dirt Trail Generator (1024x1024, tile_m = 2.2)
# ---------------------------------------------------------------------------


def generate_trail_dirt() -> tuple[np.ndarray, np.ndarray, dict[str, float]]:
    """Build strictly seamless woodland singletrack dirt trail albedo & OpenGL normal.

    Distinct from `road_dirt` (broad sun-baked ochre farm road with vehicle ruts & dry
    mud cracks):
    - Deeper, richer compacted woodland "hero dirt" chestnut-umber loam
    - Supple meandering singletrack soil swells (no wide twin car grooves or clay slabs)
    - Exposed gnarled forest tree roots curving organically across the compacted bed
    - Scattered fallen pine needles, forest duff flecks, soft earth crumbs & rare pebbles
    """
    n = TEX_SIZE
    u1 = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v1 = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u1, v1)

    # 1) Organic domain warp for supple woodland loam flow
    warp_u = (_periodic_fbm(uu, vv, 3, 3, 3, seed=113, gain=0.50) - 0.5) * 0.085
    warp_v = (_periodic_fbm(uu, vv, 3, 3, 3, seed=157, gain=0.50) - 0.5) * 0.075
    uw = (uu + warp_u) % 1.0
    vw = (vv + warp_v) % 1.0

    warp_u2 = (_periodic_fbm(uu, vv, 6, 4, 3, seed=199, gain=0.48) - 0.5) * 0.045
    warp_v2 = (_periodic_fbm(uu, vv, 6, 4, 3, seed=233, gain=0.48) - 0.5) * 0.045
    uwm = (uw + warp_u2) % 1.0
    vwm = (vw + warp_v2) % 1.0

    # 2) Supple forest-floor packed-earth relief (gentle organic hollows & dry humps)
    broad_loam = _periodic_fbm(uw, vw, 4, 4, 3, seed=277, gain=0.52)
    loam_swells = _periodic_fbm(uwm, vwm, 8, 5, 3, seed=317, gain=0.50)
    loam_ripples = _periodic_ridged_fbm(uwm, vwm, 9, 4, 3, seed=367, gain=0.48)
    # Subtle singletrack bicycle-tyre brushed loam striation along V (very gentle, zero stripes)
    brushed = _periodic_fbm(uwm, vwm, 18, 4, 2, seed=409, gain=0.46)
    humus_grain = _periodic_fbm(uu, vv, 28, 24, 2, seed=461, gain=0.45)

    # Organic forest-duff / damp-humus patches
    duff_zone = _smoothstep(0.38, 0.72, _periodic_fbm(uw, vw, 5, 5, 3, seed=503, gain=0.52))

    height_macro = (
        0.38 * broad_loam
        + 0.24 * loam_swells
        + 0.19 * loam_ripples
        + 0.11 * brushed
        + 0.05 * (humus_grain - 0.5)
    ).astype(np.float32)

    # 3) Subtle, mostly-buried woody trail root knuckles (straighter gnarled grain,
    # dusted with dirt so a 2x2 tile repeat never shows obvious "worm" landmarks)
    rng_r = np.random.default_rng(577)
    root_mask = np.zeros((n, n), dtype=np.float32)
    root_height = np.zeros((n, n), dtype=np.float32)
    root_bark = np.zeros((n, n), dtype=np.float32)
    root_collar = np.zeros((n, n), dtype=np.float32)

    # 3 understated, gently arched, dirt-dusted woody root ridges at varied angles
    root_specs = [
        (0.22, 0.28, 0.24, 0.115, 0.0095, 0.006, 0.8),
        (0.74, 0.66, -0.34, 0.125, 0.0100, -0.007, 0.7),
        (0.48, 0.88, 0.14, 0.095, 0.0085, 0.005, 0.9),
    ]
    bark_noise = _periodic_fbm(uu, vv, 36, 36, 2, seed=613, gain=0.45)
    root_dust_field = _periodic_fbm(uu, vv, 14, 14, 2, seed=641, gain=0.50)

    for cu, cv, ang, half_len, half_w, curve_amp, curve_freq in root_specs:
        ca, sa = math.cos(ang), math.sin(ang)
        du = _periodic_torus_delta(uu, cu)
        dv = _periodic_torus_delta(vv, cv)
        lx = du * ca + dv * sa
        ly = -du * sa + dv * ca

        s = lx / max(half_len, 1e-4)
        # Gentle organic woody gnarl (NOT a regular sine worm)
        bend = curve_amp * np.sin(s * math.pi * curve_freq) + 0.004 * (bark_noise - 0.5)
        ly_off = ly - bend

        end_t = np.clip(1.0 - s * s, 0.0, 1.0)
        end_profile = np.power(end_t, 0.85)
        local_w = half_w * (0.40 + 0.60 * end_profile) * (
            0.85 + 0.30 * bark_noise
        )

        r_dist = np.abs(ly_off) / np.maximum(local_w, 1e-4)
        # Partially buried under soil patches so each root emerges naturally
        emerge = _smoothstep(0.24, 0.62, root_dust_field * 0.65 + end_profile * 0.55)
        rm = (1.0 - _smoothstep(0.65, 1.06, r_dist)) * _smoothstep(0.05, 0.30, end_t) * emerge
        cyl = np.sqrt(np.clip(1.0 - np.minimum(r_dist / 1.05, 1.0) ** 2, 0.0, 1.0))
        bark_grooves = 0.5 + 0.5 * np.sin((ly_off / max(half_w, 1e-4)) * 8.0 + bark_noise * 4.5)
        rh = rm * cyl * end_profile * (0.13 + 0.025 * bark_grooves)

        collar = (
            _smoothstep(0.75, 1.08, r_dist)
            * (1.0 - _smoothstep(1.08, 1.65, r_dist))
            * _smoothstep(0.08, 0.32, end_t)
            * emerge
        )

        shade = np.clip(
            0.50 + 0.28 * (-ly_off / np.maximum(local_w, 1e-4)) + 0.20 * (bark_grooves - 0.5),
            0.18,
            0.90,
        )

        take = rm > root_mask
        root_mask = np.maximum(root_mask, rm)
        root_height = np.maximum(root_height, rh)
        root_bark = np.where(take, shade, root_bark)
        root_collar = np.maximum(root_collar, collar)

    # 4) Soft loose humus clods & trail dirt crumbs
    rng_c = np.random.default_rng(683)
    crumb_mask = np.zeros((n, n), dtype=np.float32)
    crumb_height = np.zeros((n, n), dtype=np.float32)
    crumb_shade = np.zeros((n, n), dtype=np.float32)
    crumb_shadow = np.zeros((n, n), dtype=np.float32)

    for _ in range(64):
        cu = float(rng_c.random())
        cv = float(rng_c.random())
        ix_c = int(cu * n) % n
        iy_c = int(cv * n) % n
        if root_mask[iy_c, ix_c] > 0.35:
            continue
        rad = float(rng_c.uniform(0.0045, 0.0110))
        elong = float(rng_c.uniform(1.08, 1.70))
        ang = float(rng_c.uniform(0.0, math.tau))
        ca, sa = math.cos(ang), math.sin(ang)
        du = _periodic_torus_delta(uu, cu)
        dv = _periodic_torus_delta(vv, cv)
        lx = (du * ca + dv * sa) / (rad * elong)
        ly = (-du * sa + dv * ca) / rad
        theta = np.arctan2(ly, lx)
        ph1 = float(rng_c.uniform(0.0, math.tau))
        ph2 = float(rng_c.uniform(0.0, math.tau))
        shape_mod = 1.0 + 0.18 * np.cos(3.0 * theta + ph1) + 0.10 * np.cos(5.0 * theta + ph2)
        dist = np.sqrt(lx * lx + ly * ly + 1e-12) / shape_mod

        cm = 1.0 - _smoothstep(0.66, 1.04, dist)
        cdome = np.clip(1.0 - (dist / 1.04) ** 2.0, 0.0, 1.0)
        cfacet = np.clip(0.55 - 0.30 * lx + 0.24 * ly, 0.16, 0.94)

        du_sh = _periodic_torus_delta(uu, (cu + rad * 0.40) % 1.0)
        dv_sh = _periodic_torus_delta(vv, (cv - rad * 0.35) % 1.0)
        sh_d = np.sqrt((du_sh / (rad * elong * 1.15)) ** 2 + (dv_sh / (rad * 1.15)) ** 2 + 1e-12)
        csh = (1.0 - _smoothstep(0.55, 1.15, sh_d)) * (1.0 - cm)

        take = cm > crumb_mask
        crumb_mask = np.maximum(crumb_mask, cm)
        crumb_height = np.maximum(crumb_height, cdome * cm * (0.09 + 0.06 * (rad / 0.0110)))
        crumb_shade = np.where(take, cfacet, crumb_shade)
        crumb_shadow = np.maximum(crumb_shadow, csh)

    # 5) Fallen woodland pine needles & fine forest-duff twigs (readable thickness, zero shimmer)
    rng_n = np.random.default_rng(769)
    needle_mask = np.zeros((n, n), dtype=np.float32)
    needle_shade = np.zeros((n, n), dtype=np.float32)
    needle_warm = np.zeros((n, n), dtype=np.float32)

    for _ in range(135):
        tu = float(rng_n.random())
        tv = float(rng_n.random())
        ix_t = int(tu * n) % n
        iy_t = int(tv * n) % n
        # Slightly denser in duff pockets & near roots, sparser on bare crests
        if duff_zone[iy_t, ix_t] < 0.35 and rng_n.random() < 0.45:
            continue
        ang = float(rng_n.uniform(0.0, math.tau))
        half_len = float(rng_n.uniform(0.010, 0.025))
        half_w = float(rng_n.uniform(0.0020, 0.0031))
        bend = float(rng_n.uniform(-0.24, 0.24))
        ca, sa = math.cos(ang), math.sin(ang)
        du = _periodic_torus_delta(uu, tu)
        dv = _periodic_torus_delta(vv, tv)
        lx = du * ca + dv * sa
        ly = -du * sa + dv * ca
        ly_bent = ly - bend * (lx * lx) / max(half_len, 1e-4)
        along_t = np.abs(lx) / half_len
        across_t = np.abs(ly_bent) / half_w
        end_taper = np.clip(1.0 - 0.35 * along_t * along_t, 0.42, 1.0)
        tm = (1.0 - _smoothstep(0.74, 1.05, along_t)) * (
            1.0 - _smoothstep(0.52, 1.15, across_t / end_taper)
        )
        t_val = float(rng_n.uniform(0.20, 0.92))
        w_val = float(rng_n.uniform(0.0, 1.0))
        take = tm > needle_mask
        needle_shade = np.where(take, t_val, needle_shade)
        needle_warm = np.where(take, w_val, needle_warm)
        needle_mask = np.maximum(needle_mask, tm)

    # 6) Rare rounded embedded trail pebbles (~0.8% coverage — clearly dirt, NOT gravel!)
    rng_s = np.random.default_rng(853)
    stone_mask = np.zeros((n, n), dtype=np.float32)
    stone_height = np.zeros((n, n), dtype=np.float32)
    stone_pocket = np.zeros((n, n), dtype=np.float32)
    stone_shade = np.zeros((n, n), dtype=np.float32)
    stone_tint = np.zeros((n, n), dtype=np.float32)

    placed: list[tuple[float, float, float]] = []
    for _ in range(18):
        for _attempt in range(30):
            su = float(rng_s.random())
            sv = float(rng_s.random())
            rad = float(rng_s.uniform(0.0065, 0.0140))
            ix_s = int(su * n) % n
            iy_s = int(sv * n) % n
            if root_mask[iy_s, ix_s] > 0.25:
                continue
            ok = True
            for pu, pv, pr in placed:
                du0 = ((su - pu + 0.5) % 1.0) - 0.5
                dv0 = ((sv - pv + 0.5) % 1.0) - 0.5
                if math.hypot(du0, dv0) < (rad + pr) * 2.2 + 0.025:
                    ok = False
                    break
            if ok:
                placed.append((su, sv, rad))
                break

    for su, sv, rad in placed:
        ang = float(rng_s.uniform(0.0, math.tau))
        elong = float(rng_s.uniform(1.12, 1.55))
        ca, sa = math.cos(ang), math.sin(ang)
        du = _periodic_torus_delta(uu, su)
        dv = _periodic_torus_delta(vv, sv)
        lx = (du * ca + dv * sa) / (rad * elong)
        ly = (-du * sa + dv * ca) / rad
        theta = np.arctan2(ly, lx)
        ph1 = float(rng_s.uniform(0.0, math.tau))
        shape_mod = 1.0 + 0.13 * np.cos(3.0 * theta + ph1)
        dist = np.sqrt(lx * lx + ly * ly + 1e-12) / shape_mod

        m = 1.0 - _smoothstep(0.68, 1.04, dist)
        dome = np.clip(1.0 - (dist / 1.04) ** 2.1, 0.0, 1.0)
        pocket = _smoothstep(0.82, 1.08, dist) * (1.0 - _smoothstep(1.08, 1.46, dist))
        facet = np.clip(0.56 - 0.26 * lx + 0.24 * ly, 0.22, 0.94)
        tint = float(rng_s.random())

        take = m > stone_mask
        stone_mask = np.maximum(stone_mask, m)
        stone_height = np.maximum(stone_height, dome * m * (0.14 + 0.07 * (rad / 0.0140)))
        stone_pocket = np.maximum(stone_pocket, pocket)
        stone_shade = np.where(take, facet, stone_shade)
        stone_tint = np.where(take, tint, stone_tint)

    # Crisp localized detail heightfield (roots, crumbs, pebbles, pine needles)
    height_detail = (
        root_height
        - 0.036 * root_collar * (1.0 - root_mask)
        + crumb_height
        - 0.035 * stone_pocket * (1.0 - stone_mask)
        + stone_height
        + 0.038 * needle_mask * (1.0 - 0.5 * root_mask)
    )

    # -----------------------------------------------------------------------
    # Rich Woodland Hero-Dirt Palette (sRGB, strictly within 0.19..0.80)
    # Deeper chocolate-chestnut & russet forest loam (distinct from ochre road_dirt)
    # -----------------------------------------------------------------------
    c_deep_humus = _hex_rgb("#422E21")     # luma 0.196 — shaded root hollows & damp humus
    c_dark_loam = _hex_rgb("#543B29")      # luma 0.251 — rich compacted chocolate-umber earth
    c_chestnut = _hex_rgb("#6B4C34")       # luma 0.326 — classic forest singletrack chestnut
    c_russet_loam = _hex_rgb("#825E3F")    # luma 0.402 — warm sun-dappled sienna-loam
    c_dry_loam = _hex_rgb("#9A7552")       # luma 0.491 — warm dry trail-ridge earth

    c_root_dark = _hex_rgb("#523B29")      # shaded bark side of exposed trail roots
    c_root_mid = _hex_rgb("#6B4E37")       # dirt-dusted weathered timber root bark
    c_root_lit = _hex_rgb("#876749")       # subtly worn cyclist-polished root ridge

    c_needle_russet = _hex_rgb("#8F6A42")  # warm fallen pine needles / forest duff
    c_needle_straw = _hex_rgb("#A98759")   # dry sunlit pine needle highlight
    c_needle_dark = _hex_rgb("#61472E")    # aged dark forest duff

    c_stone_cool = _hex_rgb("#8C857A")
    c_stone_warm = _hex_rgb("#9F9382")
    c_stone_dark = _hex_rgb("#6D665C")

    earth_raw = (
        0.38 * broad_loam
        + 0.25 * loam_swells
        + 0.20 * loam_ripples
        + 0.11 * brushed
        + 0.06 * humus_grain
        - 0.06 * duff_zone
    )
    earth_t = np.clip((earth_raw - 0.18) / 0.66, 0.0, 1.0)

    # Subtle travel-poster painterly band stylization
    poster_steps = 7.0
    q = np.floor(earth_t * poster_steps)
    qf = earth_t * poster_steps - q
    earth_styled = (q + _smoothstep(0.16, 0.84, qf)) / poster_steps
    t = 0.56 * earth_t + 0.44 * earth_styled

    stops = [0.00, 0.25, 0.52, 0.78, 1.00]
    cols = [c_dark_loam, c_chestnut, c_russet_loam, c_dry_loam, c_dry_loam * 1.06]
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

    # Damp organic humus darkening in subtle low duff pockets
    humus_w = np.clip(duff_zone * (1.0 - loam_ripples) * 0.26, 0.0, 0.24)
    rgb = rgb * (1.0 - humus_w[..., None]) + c_deep_humus[None, None, :] * humus_w[..., None]

    # Earth crumbs + directional micro shadows
    sh_w = np.clip(crumb_shadow * 0.30, 0.0, 0.30)
    rgb = rgb * (1.0 - sh_w[..., None]) + c_deep_humus[None, None, :] * sh_w[..., None]

    crumb_col = (
        c_chestnut[None, None, :] * (1.0 - crumb_shade[..., None])
        + c_dry_loam[None, None, :] * crumb_shade[..., None]
    )
    cr_w = np.clip(crumb_mask * 0.76, 0.0, 0.76)
    rgb = rgb * (1.0 - cr_w[..., None]) + crumb_col * cr_w[..., None]

    # Stone collar + embedded trail pebbles
    pocket_w = np.clip(stone_pocket * 0.24 * (1.0 - stone_mask), 0.0, 0.24)
    rgb = rgb * (1.0 - pocket_w[..., None]) + c_deep_humus[None, None, :] * pocket_w[..., None]

    st_base = (
        c_stone_cool[None, None, :] * (1.0 - stone_tint[..., None])
        + c_stone_warm[None, None, :] * stone_tint[..., None]
    )
    st_lit = (
        c_stone_dark[None, None, :] * (1.0 - stone_shade[..., None])
        + st_base * stone_shade[..., None]
    )
    st_w = np.clip(stone_mask * 0.84, 0.0, 0.84)
    rgb = rgb * (1.0 - st_w[..., None]) + st_lit * st_w[..., None]

    # Exposed woodland trail roots + grounded soil collar (subtle dirt-dusted blend)
    rcol_w = np.clip(root_collar * 0.28 * (1.0 - root_mask), 0.0, 0.28)
    rgb = rgb * (1.0 - rcol_w[..., None]) + c_deep_humus[None, None, :] * rcol_w[..., None]

    root_col = np.where(
        root_bark[..., None] < 0.5,
        c_root_dark[None, None, :]
        + (c_root_mid - c_root_dark)[None, None, :] * (root_bark[..., None] * 2.0),
        c_root_mid[None, None, :]
        + (c_root_lit - c_root_mid)[None, None, :] * ((root_bark[..., None] - 0.5) * 2.0),
    )
    rt_w = np.clip(root_mask * 0.68, 0.0, 0.68)
    rgb = rgb * (1.0 - rt_w[..., None]) + root_col * rt_w[..., None]

    # Fallen woodland pine needles & forest duff flecks
    ndl_hi = (
        c_needle_russet[None, None, :] * (1.0 - needle_warm[..., None])
        + c_needle_straw[None, None, :] * needle_warm[..., None]
    )
    ndl_col = (
        c_needle_dark[None, None, :] * (1.0 - needle_shade[..., None])
        + ndl_hi * needle_shade[..., None]
    )
    nd_w = np.clip(needle_mask * 0.82 * (1.0 - 0.55 * root_mask), 0.0, 0.82)
    rgb = rgb * (1.0 - nd_w[..., None]) + ndl_col * nd_w[..., None]

    rgb = np.clip(rgb, 0.0, 1.0)

    # Enforce travel-poster matte sRGB luminance strictly within [0.19, 0.80]
    luma_pre = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    low_fix = np.where(luma_pre < 0.19, 0.19 / np.maximum(luma_pre, 1e-4), 1.0)
    high_fix = np.where(luma_pre > 0.80, 0.80 / np.maximum(luma_pre, 1e-4), 1.0)
    rgb = np.clip(rgb * (low_fix * high_fix)[..., None], 0.0, 1.0)

    # -----------------------------------------------------------------------
    # Strictly Periodic OpenGL Tangent-Space Normal Map (+X R, +Y G, +Z B)
    # -----------------------------------------------------------------------
    def _smooth3x3(arr: np.ndarray) -> np.ndarray:
        return (
            4.0 * arr
            + 2.0
            * (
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

    m_du_4 = (np.roll(hm, -4, axis=1) - np.roll(hm, 4, axis=1)) / 8.0
    m_dv_4 = (np.roll(hm, -4, axis=0) - np.roll(hm, 4, axis=0)) / 8.0
    m_du_12 = (np.roll(hm, -12, axis=1) - np.roll(hm, 12, axis=1)) / 24.0
    m_dv_12 = (np.roll(hm, -12, axis=0) - np.roll(hm, 12, axis=0)) / 24.0

    d_du_1 = (np.roll(hd, -1, axis=1) - np.roll(hd, 1, axis=1)) * 0.5
    d_dv_1 = (np.roll(hd, -1, axis=0) - np.roll(hd, 1, axis=0)) * 0.5
    d_du_2 = (np.roll(hd, -2, axis=1) - np.roll(hd, 2, axis=1)) * 0.25
    d_dv_2 = (np.roll(hd, -2, axis=0) - np.roll(hd, 2, axis=0)) * 0.25

    nx = -(m_du_4 * 20.0 + m_du_12 * 30.0 + d_du_1 * 6.5 + d_du_2 * 5.5)
    ny = -(m_dv_4 * 20.0 + m_dv_12 * 30.0 + d_dv_1 * 6.5 + d_dv_2 * 5.5)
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
        "root_coverage_pct": float((root_mask > 0.35).mean() * 100.0),
        "stone_coverage_pct": float((stone_mask > 0.5).mean() * 100.0),
    }

    assert 0.18 <= stats["luma_min"] and stats["luma_max"] <= 0.82, (
        f"trail_dirt sRGB luma [{stats['luma_min']:.3f}..{stats['luma_max']:.3f}] outside 0.18..0.82"
    )
    return albedo_png, normal_png, stats


# ---------------------------------------------------------------------------
# Blender 5.3 EEVEE Preview Renderer
# Left panel:  Flat 2x2 tile repeat seam check (4.4 m x 4.4 m)
# Right panel: Rider's-eye perspective down a 1.65 m woodland singletrack dirt trail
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


def _setup_world_and_sun(sun_rot_deg: tuple[float, float, float]) -> None:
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
    ramp.color_ramp.elements[0].color = (0.62, 0.73, 0.78, 1.0)
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = (0.23, 0.43, 0.55, 1.0)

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


def _make_dirt_trail_mat(
    name: str,
    albedo_path: str,
    normal_path: str,
    with_trail_shading: bool = False,
) -> bpy.types.Material:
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

    if with_trail_shading:
        vcol_shade = nodes.new("ShaderNodeVertexColor")
        vcol_shade.layer_name = "TreadShade"
        vcol_verge = nodes.new("ShaderNodeVertexColor")
        vcol_verge.layer_name = "VergeMask"

        mul_shade = nodes.new("ShaderNodeMix")
        mul_shade.data_type = "RGBA"
        mul_shade.blend_type = "MULTIPLY"
        mul_shade.inputs["Factor"].default_value = 1.0
        links.new(tex_alb.outputs["Color"], mul_shade.inputs["A"])
        links.new(vcol_shade.outputs["Color"], mul_shade.inputs["B"])

        # Deep forest floor moss-grass verge (#446432)
        mix_verge = nodes.new("ShaderNodeMix")
        mix_verge.data_type = "RGBA"
        mix_verge.blend_type = "MIX"
        mix_verge.inputs["B"].default_value = (0.068, 0.148, 0.036, 1.0)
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
    _clear_scene()
    _setup_world_and_sun(sun_rot_deg=(46.0, 12.0, -34.0))

    mat_dirt = _make_dirt_trail_mat("TrailDirt2x2", ALBEDO_PATH, NORMAL_PATH, with_trail_shading=False)
    mat_bg = _make_matte_color_mat("FrameMat", (0.04, 0.05, 0.07, 1.0))
    mat_tick = _make_matte_color_mat("SeamTickMat", (0.95, 0.72, 0.20, 1.0))

    bpy.ops.mesh.primitive_plane_add(size=8.0, location=(0.0, 0.0, -0.05))
    bg = bpy.context.active_object
    bg.data.materials.append(mat_bg)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    h = TILE_M
    v0 = bm.verts.new((-h, -h, 0.0))
    v1 = bm.verts.new((h, -h, 0.0))
    v2 = bm.verts.new((h, h, 0.0))
    v3 = bm.verts.new((-h, h, 0.0))
    f = bm.faces.new((v0, v1, v2, v3))
    for loop, uv in zip(f.loops, ((0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0))):
        loop[uv_layer].uv = uv
    mesh = bpy.data.meshes.new("TilePlane2x2")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat_dirt)
    plane = bpy.data.objects.new("TilePlane2x2", mesh)
    bpy.context.collection.objects.link(plane)

    for loc, scale in (
        ((0.0, -(h + 0.10), 0.0), (0.04, 0.09, 0.01)),
        ((0.0, (h + 0.10), 0.0), (0.04, 0.09, 0.01)),
        ((-(h + 0.10), 0.0, 0.0), (0.09, 0.04, 0.01)),
        (((h + 0.10), 0.0, 0.0), (0.09, 0.04, 0.01)),
    ):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
        tick = bpy.context.active_object
        tick.scale = scale
        tick.data.materials.append(mat_tick)

    bpy.ops.object.camera_add(location=(0.0, 0.0, 10.0))
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = h * 2.18
    cam.rotation_euler = (0.0, 0.0, 0.0)
    _configure_render(tmp_path, cam, 840, 840)


def _render_singletrack_panel(tmp_path: str) -> None:
    _clear_scene()
    _setup_world_and_sun(sun_rot_deg=(50.0, 8.0, -40.0))

    mat_trail = _make_dirt_trail_mat("TrailDirtSingletrack", ALBEDO_PATH, NORMAL_PATH, with_trail_shading=True)
    mat_forest = _make_matte_color_mat("ForestFloor", (0.068, 0.148, 0.036, 1.0))
    mat_ridge = _make_matte_color_mat("DistantRidge", (0.20, 0.32, 0.42, 1.0))
    mat_trunk = _make_matte_color_mat("PineTrunk", (0.19, 0.11, 0.06, 1.0))
    mat_pine = _make_matte_color_mat("PineNeedle", (0.045, 0.115, 0.055, 1.0))

    bpy.ops.mesh.primitive_plane_add(size=220.0, location=(0.0, 45.0, -0.06))
    ground = bpy.context.active_object
    ground.data.materials.append(mat_forest)

    # Distant alpine peaks
    bm_r = bmesh.new()
    ridge_pts = [
        (-130.0, 130.0, -2.0), (-88.0, 130.0, 24.0), (-45.0, 130.0, 14.0),
        (-6.0, 130.0, 34.0), (36.0, 130.0, 18.0), (80.0, 130.0, 32.0),
        (130.0, 130.0, -2.0),
    ]
    bot_v = [bm_r.verts.new((x, y, -4.0)) for x, y, _ in ridge_pts]
    top_v = [bm_r.verts.new((x, y, z)) for x, y, z in ridge_pts]
    for i in range(len(ridge_pts) - 1):
        bm_r.faces.new((bot_v[i], bot_v[i + 1], top_v[i + 1], top_v[i]))
    rmesh = bpy.data.meshes.new("HorizonRidge")
    bm_r.to_mesh(rmesh)
    bm_r.free()
    rmesh.materials.append(mat_ridge)
    bpy.context.collection.objects.link(bpy.data.objects.new("HorizonRidge", rmesh))

    # Narrow winding 1.65 m woodland singletrack
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    shade_layer = bm.loops.layers.color.new("TreadShade")
    verge_layer = bm.loops.layers.color.new("VergeMask")

    xs = [-1.50, -1.05, -0.82, -0.58, -0.32, 0.0, 0.32, 0.58, 0.82, 1.05, 1.50]
    n_long = 68
    y_start, y_step = -3.0, 0.8

    rows: list[list[bmesh.types.BMVert]] = []
    for j in range(n_long + 1):
        y = y_start + j * y_step
        cx = 1.65 * math.sin(max(0.0, y - 3.0) * 0.09) + 0.38 * math.cos(y * 0.17)
        row = []
        for x in xs:
            ax = abs(x)
            crown = 0.018 * max(0.0, 1.0 - (ax / 0.85) ** 2)
            verge_drop = -0.055 * max(0.0, (ax - 0.72) / 0.78) ** 1.4
            row.append(bm.verts.new((cx + x, y, crown + verge_drop)))
        rows.append(row)

    def _tread_shade(x: float, y: float) -> tuple[float, float, float, float]:
        # Single compacted centre bike tyre line (NOT twin car tracks)
        centre = math.exp(-((x / 0.23) ** 2))
        wave = 0.96 + 0.04 * math.sin(y * 0.31 + x * 0.9)
        r = (0.98 - 0.11 * centre) * wave
        g = (0.96 - 0.12 * centre) * wave
        b = (0.94 - 0.13 * centre) * wave
        return (min(1.0, r), min(1.0, g), min(1.0, b), 1.0)

    def _verge_mask(x: float, y: float) -> tuple[float, float, float, float]:
        wob = 0.08 * math.sin(y * 0.72 + (1.8 if x > 0 else 0.0)) + 0.04 * math.cos(y * 1.8)
        t = max(0.0, min(1.0, (abs(x) + wob - 0.66) / 0.42))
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
            for loop, uv_p, sh, vg in zip(f.loops, uvs, shades, verges):
                loop[uv_layer].uv = uv_p
                loop[shade_layer] = sh
                loop[verge_layer] = vg

    mesh = bpy.data.meshes.new("TrailDirtDeck")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat_trail)
    bpy.context.collection.objects.link(bpy.data.objects.new("TrailDirtDeck", mesh))

    # Flanking stylized woodland pines for immediate singletrack scale context
    for y_t, side, dist_m, sc in (
        (6.0, -1.0, 2.8, 0.9),
        (10.0, 1.0, 2.6, 1.05),
        (16.0, -1.0, 3.1, 1.15),
        (22.0, 1.0, 2.9, 1.0),
        (28.0, -1.0, 2.7, 1.2),
        (35.0, 1.0, 3.2, 1.1),
    ):
        cx = 1.65 * math.sin(max(0.0, y_t - 3.0) * 0.09) + 0.38 * math.cos(y_t * 0.17)
        tx = cx + side * dist_m
        bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.16 * sc, depth=2.6 * sc, location=(tx, y_t, 1.2 * sc))
        tr = bpy.context.active_object
        tr.data.materials.append(mat_trunk)
        for tier, (z_off, rad, h_cone) in enumerate(((2.2, 1.4, 2.4), (3.5, 1.1, 2.2), (4.7, 0.75, 1.9))):
            bpy.ops.mesh.primitive_cone_add(
                vertices=9, radius1=rad * sc, radius2=0.04, depth=h_cone * sc,
                location=(tx, y_t, z_off * sc)
            )
            cn = bpy.context.active_object
            cn.data.materials.append(mat_pine)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 32.0
    cam.data.clip_end = 280.0
    cam.location = Vector((0.30, -0.8, 1.50))
    target = Vector((0.80, 11.0, 0.18))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _configure_render(tmp_path, cam, 1080, 840)


def render_preview_sheet() -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pp_trail_dirt_") as tmpdir:
        left_p = os.path.join(tmpdir, "left_2x2.png")
        right_p = os.path.join(tmpdir, "right_singletrack.png")
        _render_tile_panel(left_p)
        _render_singletrack_panel(right_p)
        left_rgb = read_blender_png_rgb_u8(left_p)
        right_rgb = read_blender_png_rgb_u8(right_p)

    h = left_rgb.shape[0]
    gap = 12
    divider = np.full((h, gap, 3), np.array([11, 18, 32], dtype=np.uint8), dtype=np.uint8)
    sheet = np.concatenate([left_rgb, divider, right_rgb], axis=1)
    write_png_rgb_u8(PREVIEW_PATH, sheet, srgb=True)
    print(f"wrote {PREVIEW_PATH} ({sheet.shape[1]}x{sheet.shape[0]})")


def main() -> None:
    albedo_png, normal_png, stats = generate_trail_dirt()
    write_png_rgb_u8(ALBEDO_PATH, albedo_png, srgb=True)
    write_png_rgb_u8(NORMAL_PATH, normal_png, srgb=False)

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
        f"roots={stats['root_coverage_pct']:.2f}% stones={stats['stone_coverage_pct']:.2f}%"
    )

    render_preview_sheet()


if __name__ == "__main__":
    main()
