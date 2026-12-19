# SPDX-License-Identifier: CC0-1.0
"""Mount Penguin: a snow cornice and a weathered overhang on an alpine massif.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_mount_penguin.py"
"""

from __future__ import annotations

import json
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_NAME = "pp_mount_penguin"
TEX_NAME = "rock_snowline.png"

# The rock ledge breaks the right skyline when viewed from the valley (+Y).
HEAD_YAW_RAD = math.radians(45.0)

Z_MIN = -100.0
Z_MAX = 226.0

EYE_ANG_C = math.radians(38.5)
EYE_CZ = 185.0

VTAG_BODY = 0
VTAG_SHOULDER = 1
VTAG_PROW = 2


# ---------------------------------------------------------------------------
# Deterministic Math, Noise & Diagonal/Vertical Power-Voronoi Granite Cleavage
# ---------------------------------------------------------------------------


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def sstep_np(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0 + 1e-12), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def srgb_to_lin_np(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb_to_lin_scalar(c: float) -> float:
    c = clamp(c, 0.0, 1.0)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _hash3_np(ix: np.ndarray, iy: np.ndarray, iz: np.ndarray, salt: float) -> np.ndarray:
    v = np.sin(ix * 127.1 + iy * 311.7 + iz * 74.7 + salt * 19.19) * 43758.5453123
    return v - np.floor(v)


def fbm3_np(x: np.ndarray, y: np.ndarray, z: np.ndarray, salt: float = 0.0) -> np.ndarray:
    """Smooth 3-octave 3D value noise with quintic C2 interpolation."""

    def _vnoise(px, py, pz, s):
        ix, iy, iz = np.floor(px), np.floor(py), np.floor(pz)
        tx, ty, tz = px - ix, py - iy, pz - iz
        sx = tx * tx * tx * (tx * (tx * 6.0 - 15.0) + 10.0)
        sy = ty * ty * ty * (ty * (ty * 6.0 - 15.0) + 10.0)
        sz = tz * tz * tz * (tz * (tz * 6.0 - 15.0) + 10.0)
        c000 = _hash3_np(ix, iy, iz, s)
        c100 = _hash3_np(ix + 1, iy, iz, s)
        c010 = _hash3_np(ix, iy + 1, iz, s)
        c110 = _hash3_np(ix + 1, iy + 1, iz, s)
        c001 = _hash3_np(ix, iy, iz + 1, s)
        c101 = _hash3_np(ix + 1, iy, iz + 1, s)
        c011 = _hash3_np(ix, iy + 1, iz + 1, s)
        c111 = _hash3_np(ix + 1, iy + 1, iz + 1, s)
        x00 = c000 + (c100 - c000) * sx
        x10 = c010 + (c110 - c010) * sx
        x01 = c001 + (c101 - c001) * sx
        x11 = c011 + (c111 - c011) * sx
        return (x00 + (x10 - x00) * sy) * (1.0 - sz) + (x01 + (x11 - x01) * sy) * sz

    return (
        0.64 * _vnoise(x, y, z, salt)
        + 0.26 * _vnoise(x * 2.03 + 3.1, y * 2.03 - 1.7, z * 2.03 + 5.3, salt + 11.7)
        + 0.10 * _vnoise(x * 4.07 - 2.3, y * 4.07 + 4.9, z * 4.07 - 3.1, salt + 29.3)
    )


def _angular_arete_np(
    ang: np.ndarray,
    center: np.ndarray | float,
    half_width: float,
    sharpness: float = 0.010,
) -> np.ndarray:
    """Razor-crisp Matterhorn-style concave-flanked triangular alpine arête."""
    d = np.arctan2(np.sin(ang - center), np.cos(ang - center))
    u = (np.sqrt(d * d + sharpness * sharpness) - sharpness) / half_width
    return np.exp(-1.72 * u) / (1.0 + 0.28 * u * u)


def _power_voronoi_planes_np(
    x: np.ndarray,
    y: np.ndarray,
    z: np.ndarray,
    cell_size: float,
    z_stretch: float = 0.44,
    shear_x: float = 0.30,
    shear_y: float = -0.18,
    weight_amp: float = 0.16,
    salt: float = 17.3,
) -> np.ndarray:
    """Shear the rock strata diagonally along the cliff faces."""
    px = (x + shear_x * z) / cell_size
    py = (y + shear_y * z) / cell_size
    pz = (z * z_stretch) / cell_size

    ix0 = np.floor(px)
    iy0 = np.floor(py)
    iz0 = np.floor(pz)

    f1 = np.full_like(px, 1e9)
    f2 = np.full_like(px, 1e9)
    best_id = np.zeros_like(px)
    best_dx = np.zeros_like(px)
    best_dy = np.zeros_like(px)
    best_dz = np.zeros_like(px)

    for ox in (-1, 0, 1):
        for oy in (-1, 0, 1):
            for oz in (-1, 0, 1):
                cx = ix0 + ox
                cy = iy0 + oy
                cz = iz0 + oz
                jx = cx + 0.14 + 0.72 * _hash3_np(cx, cy, cz, salt + 1.1)
                jy = cy + 0.14 + 0.72 * _hash3_np(cx, cy, cz, salt + 7.3)
                jz = cz + 0.14 + 0.72 * _hash3_np(cx, cy, cz, salt + 19.7)
                w_k = weight_amp * (_hash3_np(cx, cy, cz, salt + 31.9) - 0.5)

                dx = px - jx
                dy = py - jy
                dz = pz - jz
                pot = 0.5 * (dx * dx + dy * dy + dz * dz) + w_k

                closer = pot < f1
                second = (~closer) & (pot < f2)
                f2 = np.where(closer, f1, np.where(second, pot, f2))
                f1 = np.where(closer, pot, f1)

                h_val = _hash3_np(cx, cy, cz, salt + 47.3)
                best_id = np.where(closer, h_val, best_id)
                best_dx = np.where(closer, dx, best_dx)
                best_dy = np.where(closer, dy, best_dy)
                best_dz = np.where(closer, dz, best_dz)

    edge_gap = np.clip(f2 - f1, 0.0, 1.0)

    # Strictly C0-continuous planar facet tilt damped cleanly to 0 at every Voronoi ridge
    tilt_lin = (
        best_dx * np.cos(best_id * math.tau)
        + best_dy * np.sin(best_id * math.tau)
        + best_dz * (0.28 * np.cos(best_id * 13.7))
    )
    plane_disp = (f1 - 0.18) * 1.95 + 0.34 * tilt_lin * sstep_np(0.0, 0.15, edge_gap)
    return np.clip(plane_disp, -1.0, 1.45)


def _weather_rings(*fields: np.ndarray) -> None:
    """Round single-sample spikes across the seam, keeping base and summit fixed."""
    for field in fields:
        around = (np.roll(field, 1, axis=1) + 2 * field + np.roll(field, -1, axis=1)) / 4
        filtered = (around[:-2] + 2 * around[1:-1] + around[2:]) / 4
        field[1:-1] += 0.78 * (filtered - field[1:-1])


def ensure_rock_texture(out_dir: str) -> str:
    """A snow-depth ramp across U, with the existing granite grain along V.

    Sampling the transition per pixel keeps the snow edge narrower than a
    triangle without splitting normals or painting individual faces.
    """
    final_path = os.path.join(out_dir, TEX_NAME)
    if os.path.isfile(final_path):
        return final_path

    grain = bpy.data.images.load(os.path.join(out_dir, "mount_penguin_rock.png"))
    size = 512
    pixels = np.array(grain.pixels[:]).reshape(grain.size[1], grain.size[0], 4)
    relief = pixels[::2, ::2, :3].mean(axis=2) - 0.94
    u = np.linspace(0, 1, size)[None, :] + relief
    stone = np.array([0.35, 0.41, 0.49]) + 0.24 * u[..., None]
    snow = np.array([0.845, 0.881, 0.912]) + 0.06 * (u[..., None] - 0.7)
    blend = sstep_np(0.46, 0.545, u)
    rgba = np.ones((size, size, 4), dtype=np.float32)
    rgba[:, :, :3] = stone + (snow - stone) * blend[..., None]
    image = bpy.data.images.new("Snowline", size, size, alpha=False)
    image.pixels.foreach_set(rgba.ravel())
    image.file_format = "PNG"
    image.filepath_raw = final_path
    image.save()
    bpy.data.images.remove(image)
    return final_path


N_ANG = 112

# 60 vertical rings from Z = -100.0 m (deep concave buried apron) to Z = +226.0 m (snow crown)
Z_LEVELS = (
    # Deep wide concave buried bedrock apron (-100..0 m): 8 rings
    [-100.0, -86.0, -72.0, -58.0, -44.0, -30.0, -15.0, 0.0]
    # Sweeping cleaved-granite pyramidal alpine massif (0..131 m): 19 rings
    + [
        7.5, 15.0, 22.5, 30.0, 37.5, 45.0, 52.5, 60.0, 67.5,
        75.0, 82.5, 90.0, 97.5, 104.5, 111.0, 116.5, 121.5, 126.5, 131.0,
    ]
    # Smooth, continuous breast-to-chin granite sweep (131..149 m): 5 rings
    + [135.0, 139.0, 142.5, 146.0, 149.0]
    # Sculpted granite rock-prow penguin bill socket (149..179 m, 30 m tall root!): 10 rings
    + [152.0, 155.0, 158.0, 161.0, 164.0, 167.0, 170.0, 173.0, 176.0, 179.0]
    # Chiseled granite cheek, orbital seating & noble brow dome (179..207 m): 11 rings
    + [181.8, 184.6, 187.4, 190.2, 193.0, 195.8, 198.6, 201.4, 204.2, 207.0]
    # Faceted snow-capped penguin crown dome (207..225 m + apex at 226 m): 7 rings
    + [210.0, 213.0, 215.8, 218.4, 220.8, 223.0, 224.8]
)

# Beak socket bounds in Z_LEVELS:
# Z_LEVELS[31] = 149.0 m .. Z_LEVELS[41] = 179.0 m -> bold 30.0 m tall faceted rock prow!
BEAK_BOT_RING = 31   # Z = 149.0 m
BEAK_TOP_RING = 41   # Z = 179.0 m
BEAK_HALF_J = 9      # 18 angular spans (~29.0 deg each side of beak centerline)

# 8 bold sweeping Matterhorn diagonal granite arêtes flowing organically from the penguin's
# shoulders & nape right into the broad mountain massif (ZERO chest bump, ZERO horizontal bands!)
# (angle_rad, diagonal_sweep, half_width, amplitude)
MASSIF_ARETES = [
    (2.16,  -0.28, 0.30, 80.0),   # GRAND SWEEPING SUNLIT LEFT ALPINE ARÊTE (+X)
    (1.30,   0.22, 0.22, 60.0),   # sharp front-left granite shoulder rib framing snowy chest!
    (-0.76, -0.22, 0.22, 50.0),   # sharp front-right cliff rib framing snowy chest!
    (-1.44, -0.26, 0.28, 68.0),   # bold right-flank dark-slate cliff arête (-X)
    (-2.26,  0.18, 0.30, 62.0),   # rear-right anchor ridge
    (2.86,   0.14, 0.30, 56.0),   # rear-left alpine buttress ridge
    (1.74,  -0.14, 0.20, 38.0),   # secondary mid-left diagonal granite rib
    (-1.08, -0.14, 0.18, 30.0),   # secondary front-right vertical granite rib
]


def _evaluate_shell_grid() -> dict[str, np.ndarray]:
    z_arr = np.array(Z_LEVELS, dtype=np.float64)[:, None]  # (R, 1)
    j_arr = np.arange(N_ANG, dtype=np.float64)[None, :]    # (1, A)
    phi_h = (math.tau / N_ANG) * j_arr                     # 0 along beak gaze (+hy)

    shx = np.sin(phi_h)
    chy = np.cos(phi_h)
    ang_h = np.arctan2(shx, chy)
    abs_ang_h = np.abs(ang_h)
    side_h = np.where(shx >= 0.0, 1.0, -1.0)

    # ------------------------------------------------------------------
    # 1. Noble Penguin Crown Dome + Seamless Concave-Pyramidal Massif Sweep
    #    ZERO neck pinch! ZERO lower-front chest bump!
    # ------------------------------------------------------------------
    u_dome = np.clip((z_arr - 155.0) / (Z_MAX - 155.0), 0.0, 1.0)
    crown_env = np.sqrt(np.maximum(0.0, 1.0 - (u_dome ** 2.10)))

    # Smooth monotonic concave flare from upper shoulders (190 m) down to -100 m bedrock apron
    d_mtn = np.clip((190.0 - z_arr) / (190.0 - Z_MIN), 0.0, 1.0)
    flare_side = d_mtn ** 1.50
    flare_front = d_mtn ** 1.72    # proud, clean concave snowy breast cliff sweeping down!
    flare_back = d_mtn ** 1.38     # grand sweeping alpine snow-slope behind & left (+X)

    rx_base = 57.0 * crown_env + 162.0 * flare_side
    ryf_base = 58.0 * crown_env + 124.0 * flare_front
    ryb_base = 65.0 * crown_env + 168.0 * flare_back

    # Sweeping sunlit left alpine slope (+X, ang_h ~ +2.16 rad) descending cleanly into the range
    left_ridge_dir = np.exp(-((np.arctan2(np.sin(ang_h - 2.16), np.cos(ang_h - 2.16)) / 0.76) ** 2))
    # Steep open-sky trim directly beneath & in front of the beak so the carved rock prow breaks blue sky
    right_under_beak = np.exp(-((np.arctan2(np.sin(ang_h + 0.46), np.cos(ang_h + 0.46)) / 0.56) ** 2))
    right_steep_trim = (
        1.0
        - 0.24 * right_under_beak * sstep_np(56.0, 134.0, z_arr) * (1.0 - sstep_np(172.0, 200.0, z_arr))
    )

    rx = rx_base * (1.0 + 0.18 * left_ridge_dir * (d_mtn ** 1.06)) * right_steep_trim
    ry = np.where(
        chy >= 0.0,
        ryf_base * right_steep_trim,
        ryb_base * (1.0 + 0.14 * left_ridge_dir * (d_mtn ** 1.06)),
    )

    # Gentle monotonic forward poise (ZERO abrupt shelf at chest/throat!)
    hy_shift = (
        7.5 * sstep_np(0.0, 175.0, z_arr) * (1.0 - 0.50 * (u_dome ** 1.5))
        - 4.0 * (u_dome ** 1.9)
    )

    hx = shx * rx
    hy = chy * ry + hy_shift * (1.0 - 0.65 * flare_side)

    # ------------------------------------------------------------------
    # 2. Sweeping Matterhorn Diagonal Arêtes & Deep Glacial Snow Couloirs
    #    Flowing seamlessly right out of the penguin's broad granite shoulders & nape!
    # ------------------------------------------------------------------
    face_protect = sstep_np(124.0, 166.0, z_arr) * (1.0 - 0.68 * sstep_np(1.12, 1.98, abs_ang_h))
    crown_protect = sstep_np(188.0, 210.0, z_arr)
    flank_env = (1.0 - 0.96 * face_protect) * (1.0 - crown_protect) * (d_mtn ** 0.98)

    arete_sum = np.zeros_like(hx)
    for a0, sweep, hw, amp in MASSIF_ARETES:
        a_cur = a0 + sweep * (d_mtn ** 1.15)
        r_val = _angular_arete_np(ang_h, a_cur, hw, sharpness=0.010)
        arete_sum += amp * r_val

    # Crisp concave glacial snow couloirs scooped BETWEEN the sharp diagonal granite arêtes
    couloir_raw = np.clip(1.0 - arete_sum / 44.0, 0.0, 1.0)
    couloir_scoop = -17.5 * (couloir_raw ** 1.35) * flank_env

    r_xy = np.hypot(hx, hy)
    inv_r = 1.0 / np.maximum(r_xy, 1e-3)
    # Continue narrow ribs up the back of the summit instead of ending all
    # the relief at the same height. The ridges fan out below the snowline.
    back = sstep_np(0.96, 1.5, abs_ang_h)
    spurs = back * sstep_np(-52.0, 75.0, z_arr) * (1.0 - sstep_np(175.0, 223.0, z_arr))
    macro_disp = arete_sum * (flank_env + 0.31 * spurs) + couloir_scoop
    hx = hx + (hx * inv_r) * macro_disp
    hy = hy + (hy * inv_r) * macro_disp

    # ------------------------------------------------------------------
    # (a) Very gentle chin tuck directly under the lower beak root (NO horizontal throat cut!)
    chin_v = np.exp(-(((z_arr - 143.0) / 9.0) ** 2))
    chin_h = np.exp(-(np.abs(abs_ang_h / 0.38) ** 2.0))
    hy -= 3.6 * chin_v * chin_h

    # (b) Broad noble cheek plane flowing seamlessly down into the snowy chest
    cheek_v = np.exp(-(((z_arr - 168.0) / 18.0) ** 2))
    cheek_h = np.exp(-(((abs_ang_h - 0.86) / 0.42) ** 2))
    hx += side_h * 4.5 * cheek_v * cheek_h
    hy += 2.0 * cheek_v * cheek_h

    # A sheltered notch below an oblique rock lip casts the eye-shaped shadow.
    # Keep this in the summit surface so its depth responds to the actual sun.
    along = (abs_ang_h - EYE_ANG_C) * 55.0
    above = z_arr - EYE_CZ + 0.08 * along
    recess = np.exp(-((along / 8.2) ** 2 + (above / 6.0) ** 2))
    ledge = np.exp(-(((along - 3.0) / 15.0) ** 2 + ((above - 8.0) / 5.5) ** 2))
    relief = 2.6 * ledge - 6.5 * recess
    hx += shx * relief
    hy += chy * relief

    # Carry the summit slope out over the root of the rock prow.
    bridge_v = np.exp(-(((z_arr - 183.0) / 8.0) ** 2))
    bridge_h = np.exp(-((abs_ang_h / 0.28) ** 2))
    hy += 5.0 * bridge_v * bridge_h

    # Rotate cleanly into world space (+45 deg gaze toward viewer's RIGHT!)
    cy_r = math.cos(HEAD_YAW_RAD)
    sy_r = math.sin(HEAD_YAW_RAD)
    x = hx * cy_r - hy * sy_r
    y = hx * sy_r + hy * cy_r
    z = np.broadcast_to(z_arr, x.shape).copy()

    # ------------------------------------------------------------------
    beak_seam_guard = (
        sstep_np(142.0, 150.0, z)
        * (1.0 - sstep_np(178.0, 186.0, z))
        * (1.0 - sstep_np(0.40, 0.68, abs_ang_h))
    )
    # Wide, super-smooth vertical transition (Z = 88..178 m) so ZERO horizontal seam ever forms!
    head_zone = sstep_np(88.0, 178.0, z)
    body_zone = 1.0 - head_zone

    # Macro & secondary tall diagonal alpine granite cliff plates (z_stretch = 0.42 -> tall steep slabs!)
    m_pri = _power_voronoi_planes_np(
        x, y, z, cell_size=46.0, z_stretch=0.42, shear_x=0.34, shear_y=-0.20, weight_amp=0.18, salt=17.3
    )
    m_sec = _power_voronoi_planes_np(
        x, y, z, cell_size=26.0, z_stretch=0.44, shear_x=-0.22, shear_y=0.24, weight_amp=0.14, salt=53.9
    )

    h_pri = _power_voronoi_planes_np(
        x, y, z, cell_size=23.0, z_stretch=0.64, shear_x=0.20, shear_y=-0.14, weight_amp=0.13, salt=89.1
    )
    h_sec = _power_voronoi_planes_np(
        x, y, z, cell_size=14.0, z_stretch=0.68, shear_x=-0.14, shear_y=0.16, weight_amp=0.09, salt=131.7
    )

    nape_boost = 1.0 + 0.44 * sstep_np(1.05, 2.15, abs_ang_h)
    crown_taper = 1.0 - 0.24 * sstep_np(208.0, 224.0, z)

    body_disp = (20.5 * m_pri + 7.2 * m_sec) * body_zone
    head_disp = (6.6 * h_pri + 2.0 * h_sec) * head_zone * nape_boost * crown_taper

    tot_disp = (body_disp + head_disp) * (1.0 - 0.85 * beak_seam_guard)

    rad_w = np.hypot(x, y)
    inv_rw = 1.0 / np.maximum(rad_w, 1e-3)
    # A wind-blown crest keeps the summit asymmetric in silhouette.
    x = x + (x * inv_rw) * tot_disp + 11.0 * sstep_np(190.0, 226.0, z)
    y = y + (y * inv_rw) * tot_disp

    # Crisp angular Z relief matching the flat granite slabs (NO horizontal ring breaks!)
    z_disp = (
        (3.4 * m_pri * body_zone + 1.5 * h_pri * head_zone * crown_taper)
        * (1.0 - 0.85 * beak_seam_guard)
        * sstep_np(Z_MIN + 10.0, Z_MIN + 36.0, z)
        * (1.0 - sstep_np(215.0, 225.0, z))
    )
    z = np.maximum(Z_MIN, z + z_disp)
    z[0, :] = Z_MIN
    _weather_rings(x, y, z, couloir_raw)

    return {
        "x": x,
        "y": y,
        "z": z,
        "couloir": couloir_raw,
    }


# ---------------------------------------------------------------------------
# Summit, overhang and flanking ridges
# ---------------------------------------------------------------------------


def _add_tri_ordered(bm, v0, v1, v2, smooth: bool = True):
    """Add triangle with exact topological outward winding (ZERO per-face normal flips!)."""
    if v0 == v1 or v1 == v2 or v2 == v0:
        return None
    try:
        f = bm.faces.new((v0, v1, v2))
        f.smooth = smooth
        return f
    except ValueError:
        return None


def _add_quad_ordered(bm, v00, v10, v11, v01, flip: bool = False, smooth: bool = True):
    """Outward-wound quad on shell where v00=(i,j), v10=(i,j+1), v11=(i+1,j+1), v01=(i+1,j)."""
    if not flip:
        _add_tri_ordered(bm, v00, v01, v11, smooth=smooth)
        _add_tri_ordered(bm, v00, v11, v10, smooth=smooth)
    else:
        _add_tri_ordered(bm, v00, v01, v10, smooth=smooth)
        _add_tri_ordered(bm, v10, v01, v11, smooth=smooth)


def _append_closed_loft(
    bm: bmesh.types.BMesh,
    rings: list[list[bmesh.types.BMVert]],
    cap_back: bmesh.types.BMVert,
    cap_front: bmesh.types.BMVert,
    smooth_sides: bool = True,
) -> list[bmesh.types.BMFace]:
    """Stitch closed manifold loft of equal-length rings with guaranteed outward winding."""
    n = len(rings[0])
    all_pts = [v.co for r in rings for v in r] + [cap_back.co, cap_front.co]
    centroid = sum(all_pts, Vector((0.0, 0.0, 0.0))) / len(all_pts)

    v_a, v_b = rings[-1][0], rings[-1][1]
    tri_n = (v_b.co - v_a.co).cross(cap_front.co - v_a.co)
    out_dir = ((v_a.co + v_b.co + cap_front.co) / 3.0) - centroid
    flip_all = tri_n.dot(out_dir) < 0.0

    faces: list[bmesh.types.BMFace] = []

    def _add(va, vb, vc, sm: bool):
        f = _add_tri_ordered(bm, va, vc, vb, smooth=sm) if flip_all else _add_tri_ordered(bm, va, vb, vc, smooth=sm)
        if f is not None:
            faces.append(f)

    r_first = rings[0]
    for k in range(n):
        kn = (k + 1) % n
        _add(r_first[kn], r_first[k], cap_back, False)

    for s in range(len(rings) - 1):
        r0 = rings[s]
        r1 = rings[s + 1]
        for k in range(n):
            kn = (k + 1) % n
            _add(r0[k], r0[kn], r1[kn], smooth_sides)
            _add(r0[k], r1[kn], r1[k], smooth_sides)

    r_last = rings[-1]
    for k in range(n):
        kn = (k + 1) % n
        _add(r_last[k], r_last[kn], cap_front, smooth_sides)

    return faces


def _add_flanking_alpine_shoulder(
    bm: bmesh.types.BMesh,
    layers: dict,
    cx: float,
    cy: float,
    peak_z: float,
    base_rx: float,
    base_ry: float,
    yaw_rad: float,
    arete_angles: list[tuple[float, float, float]],
    lean_x: float,
    lean_y: float,
    salt: float,
    n_ang: int = 38,
    n_rings: int = 18,
    cell_size: float = 40.0,
) -> None:
    """Build a broad, watertight, cleaved-granite Matterhorn flanking alpine shoulder ridge
    deeply rooted down to Z = -100.0 m with tall diagonal Voronoi granite planes & crisp arêtes.
    """
    z_fracs = np.linspace(0.0, 0.992, n_rings)
    z_vals = Z_MIN + (peak_z - Z_MIN) * z_fracs

    ca, sa = math.cos(yaw_rad), math.sin(yaw_rad)
    z_grid = z_vals[:, None]
    j_arr = np.arange(n_ang, dtype=np.float64)[None, :]
    ang = (math.tau / n_ang) * j_arr

    u_down = np.clip((peak_z - z_grid) / (peak_z - Z_MIN), 0.0, 1.0)
    # Broad, grounded alpine pyramid shoulder (NOT a skinny needle!)
    r_env = 0.025 + 0.975 * (u_down ** 1.15)

    ridge_boost = np.zeros((n_rings, n_ang), dtype=np.float64)
    for a0, hw, amp in arete_angles:
        a_cur = a0 + 0.16 * (u_down ** 1.15)
        rv = _angular_arete_np(ang, a_cur, hw, sharpness=0.010)
        ridge_boost += amp * rv

    couloir = np.clip(1.0 - ridge_boost / 0.36, 0.0, 1.0)
    rad_mul = 1.0 + ridge_boost * (0.35 + 0.65 * u_down) - 0.14 * (couloir ** 1.35) * u_down

    lx = np.cos(ang) * base_rx * r_env * rad_mul
    ly = np.sin(ang) * base_ry * r_env * rad_mul
    sh_t = (1.0 - u_down) ** 1.35
    wx = cx + (lx * ca - ly * sa) + lean_x * sh_t
    wy = cy + (lx * sa + ly * ca) + lean_y * sh_t
    wz = np.broadcast_to(z_grid, wx.shape).copy()

    # Tall diagonal/vertical Power-Voronoi granite cleavage matching the main massif!
    p_disp = _power_voronoi_planes_np(
        wx, wy, wz, cell_size=cell_size, z_stretch=0.42, shear_x=0.30, shear_y=-0.18, weight_amp=0.16, salt=salt
    )
    dx_c = wx - (cx + lean_x * sh_t)
    dy_c = wy - (cy + lean_y * sh_t)
    rad_l = np.hypot(dx_c, dy_c)
    inv_rl = 1.0 / np.maximum(rad_l, 1e-3)
    cleave_amp = 15.0 * sstep_np(0.05, 0.25, u_down) * (1.0 - 0.20 * sstep_np(0.85, 1.0, u_down))
    wx = wx + (dx_c * inv_rl) * (p_disp * cleave_amp)
    wy = wy + (dy_c * inv_rl) * (p_disp * cleave_amp)
    wz = np.maximum(
        Z_MIN,
        wz + 2.4 * p_disp * sstep_np(Z_MIN + 10.0, Z_MIN + 35.0, wz) * (1.0 - sstep_np(peak_z - 16.0, peak_z, wz)),
    )
    wz[0, :] = Z_MIN
    _weather_rings(wx, wy, wz, couloir)

    rings: list[list[bmesh.types.BMVert]] = []
    for r_i in range(n_rings):
        row = []
        for j in range(n_ang):
            v = bm.verts.new(Vector((float(wx[r_i, j]), float(wy[r_i, j]), float(wz[r_i, j]))))
            v[layers["tag"]] = VTAG_SHOULDER
            v[layers["couloir"]] = float(couloir[r_i, j])
            row.append(v)
        rings.append(row)

    base_cap = bm.verts.new(Vector((cx, cy, Z_MIN)))
    base_cap[layers["tag"]] = VTAG_SHOULDER
    base_cap[layers["couloir"]] = 0.0

    tip_cap = bm.verts.new(Vector((cx + lean_x, cy + lean_y, peak_z)))
    tip_cap[layers["tag"]] = VTAG_SHOULDER
    tip_cap[layers["couloir"]] = 0.0

    _append_closed_loft(bm, rings, base_cap, tip_cap, smooth_sides=True)


def build_mount_penguin_mesh() -> bpy.types.Mesh:
    grid = _evaluate_shell_grid()
    x, y, z = grid["x"], grid["y"], grid["z"]
    n_rings, n_ang = x.shape

    bm = bmesh.new()
    layers = {
        "tag": bm.verts.layers.int.new("pp_region"),
        "couloir": bm.verts.layers.float.new("pp_couloir"),
    }

    ring_verts: list[list[bmesh.types.BMVert]] = []
    for i in range(n_rings):
        row = []
        for j in range(n_ang):
            v = bm.verts.new(Vector((float(x[i, j]), float(y[i, j]), float(z[i, j]))))
            v[layers["tag"]] = VTAG_BODY
            v[layers["couloir"]] = float(grid["couloir"][i, j])
            row.append(v)
        ring_verts.append(row)

    crown_apex = bm.verts.new(Vector((float(x[-1].mean()), float(y[-1].mean()), Z_MAX)))
    crown_apex[layers["tag"]] = VTAG_BODY
    crown_apex[layers["couloir"]] = 0.5

    base_center = bm.verts.new(Vector((float(x[0].mean()), float(y[0].mean()), Z_MIN)))
    base_center[layers["tag"]] = VTAG_BODY
    base_center[layers["couloir"]] = 0.0

    beak_js = {(j % n_ang) for j in range(-BEAK_HALF_J, BEAK_HALF_J)}

    # 1. Shell quads (tall diagonal Voronoi granite planes across body + head!)
    for i in range(n_rings - 1):
        for j in range(n_ang):
            jn = (j + 1) % n_ang
            if BEAK_BOT_RING <= i < BEAK_TOP_RING and j in beak_js:
                continue
            v00 = ring_verts[i][j]
            v10 = ring_verts[i][jn]
            v11 = ring_verts[i + 1][jn]
            v01 = ring_verts[i + 1][j]
            _add_quad_ordered(bm, v00, v10, v11, v01, flip=((i + j) % 2 == 1), smooth=True)

    # 2. Crown cap & flat buried bottom cap
    top_row = ring_verts[-1]
    for j in range(n_ang):
        jn = (j + 1) % n_ang
        _add_tri_ordered(bm, top_row[jn], top_row[j], crown_apex, smooth=True)

    bot_row = ring_verts[0]
    for j in range(n_ang):
        jn = (j + 1) % n_ang
        _add_tri_ordered(bm, bot_row[j], bot_row[jn], base_center, smooth=False)

    ring_k = []
    for k in range(-BEAK_HALF_J, BEAK_HALF_J + 1):
        ring_k.append((ring_verts[BEAK_TOP_RING][k % n_ang], 1.0, k / BEAK_HALF_J))
    for i in range(BEAK_TOP_RING - 1, BEAK_BOT_RING - 1, -1):
        u_v = (i - BEAK_BOT_RING) / (BEAK_TOP_RING - BEAK_BOT_RING)
        ring_k.append((ring_verts[i][BEAK_HALF_J % n_ang], 2.0 * u_v - 1.0, 1.0))
    for k in range(BEAK_HALF_J - 1, -BEAK_HALF_J - 1, -1):
        ring_k.append((ring_verts[BEAK_BOT_RING][k % n_ang], -1.0, k / BEAK_HALF_J))
    for i in range(BEAK_BOT_RING + 1, BEAK_TOP_RING):
        u_v = (i - BEAK_BOT_RING) / (BEAK_TOP_RING - BEAK_BOT_RING)
        ring_k.append((ring_verts[i][(-BEAK_HALF_J) % n_ang], 2.0 * u_v - 1.0, -1.0))

    n_b = len(ring_k)
    cy_r, sy_r = math.cos(HEAD_YAW_RAD), math.sin(HEAD_YAW_RAD)
    fwd_w = Vector((-sy_r, cy_r, 0.0)).normalized()
    right_w = Vector((cy_r, sy_r, 0.0)).normalized()
    up_w = Vector((0.0, 0.0, 1.0))

    base_center_beak = sum((v.co for v, _, _ in ring_k), Vector((0.0, 0.0, 0.0))) / n_b
    # Taper the existing opening into a single wind-scoured shelf. A sloping
    # top, offset ridge and broken underside replace the two jaws and seam.
    beak_len = 44.0
    beak_rings = [[v for v, _, _ in ring_k]]
    for t in (0.08, 0.20, 0.35, 0.51, 0.64, 0.76, 0.88, 0.96):
        row = []
        width = (1.0 - t) ** 0.72
        depth = (1.0 - t) ** 0.74
        bulge = math.sin(math.pi * t)
        for root, vertical, lateral in ring_k:
            d = root.co - base_center_beak
            side = d.dot(right_w) * width + bulge * (
                1.8 + 2.4 * vertical + 1.5 * math.sin(8.0 * t + 2.4 * vertical)
            )
            rise = d.z * depth - 7.0 * t + bulge * (
                2.5 - 5.2 * abs(lateral + 0.2) * max(vertical, 0.0)
                + 1.4 * math.sin(6.0 * t + lateral) * vertical
            )
            forward = d.dot(fwd_w) * (1.0 - t) + beak_len * t + 3.0 * bulge * vertical
            v = bm.verts.new(base_center_beak + right_w * side + up_w * rise + fwd_w * forward)
            v[layers["tag"]] = VTAG_PROW
            row.append(v)
        beak_rings.append(row)

    beak_tip = bm.verts.new(base_center_beak + fwd_w * beak_len - up_w * 7.0)
    beak_tip[layers["tag"]] = VTAG_PROW
    for s in range(len(beak_rings) - 1):
        r0 = beak_rings[s]
        r1 = beak_rings[s + 1]
        for k in range(n_b):
            kn = (k + 1) % n_b
            if (s + k) % 2 == 0:
                _add_tri_ordered(bm, r0[k], r0[kn], r1[kn], smooth=True)
                _add_tri_ordered(bm, r0[k], r1[kn], r1[k], smooth=True)
            else:
                _add_tri_ordered(bm, r0[k], r0[kn], r1[k], smooth=True)
                _add_tri_ordered(bm, r0[kn], r1[kn], r1[k], smooth=True)

    last_beak = beak_rings[-1]
    for k in range(n_b):
        kn = (k + 1) % n_b
        _add_tri_ordered(bm, last_beak[k], last_beak[kn], beak_tip)

    # (a) Grand Sunlit Left Snow-Draped Alpine Shoulder Ridge (+X, sweeping organically off nape!)
    _add_flanking_alpine_shoulder(
        bm,
        layers,
        cx=108.0,
        cy=-18.0,
        peak_z=158.0,
        base_rx=200.0,
        base_ry=162.0,
        yaw_rad=math.radians(16.0),
        arete_angles=[
            (0.12, 0.44, 0.32),   # soaring outer-left alpine ridge (+X)
            (1.52, 0.38, 0.26),   # crisp front-left glacier rib (+Y)
            (-1.90, 0.42, 0.26),  # rear anchor ridge (-Y)
        ],
        lean_x=-38.0,
        lean_y=12.0,
        salt=11.3,
        n_ang=40,
        n_rings=18,
        cell_size=42.0,
    )

    # (b) Outer-Left Broad Alpine Shoulder Spur (+X outer flank, tucked solidly into main ridge!)
    _add_flanking_alpine_shoulder(
        bm,
        layers,
        cx=178.0,
        cy=-30.0,
        peak_z=122.0,
        base_rx=172.0,
        base_ry=146.0,
        yaw_rad=math.radians(22.0),
        arete_angles=[
            (0.10, 0.46, 0.30),   # bold outer-left ridge spine
            (1.38, 0.40, 0.24),   # sunlit front-left cliff buttress
            (-1.72, 0.44, 0.26),  # rear talus arête
        ],
        lean_x=-34.0,
        lean_y=12.0,
        salt=43.1,
        n_ang=36,
        n_rings=16,
        cell_size=36.0,
    )

    # (c) Right Rugged Dark-Slate Alpine Bastion (-X, tucked cleanly behind/below beak!)
    _add_flanking_alpine_shoulder(
        bm,
        layers,
        cx=-108.0,
        cy=-38.0,
        peak_z=130.0,
        base_rx=176.0,
        base_ry=146.0,
        yaw_rad=math.radians(-20.0),
        arete_angles=[
            (math.pi - 0.14, 0.44, 0.32),  # bold outer-right cliff arête (-X)
            (1.22, 0.38, 0.24),            # front-right granite spur (+Y)
            (-1.42, 0.42, 0.26),           # rear-right anchor ridge (-Y)
        ],
        lean_x=30.0,
        lean_y=-4.0,
        salt=29.7,
        n_ang=38,
        n_rings=17,
        cell_size=40.0,
    )

    # (d) Outer-Right Lower Granite Cliff Buttress (-X outer flank, balancing the pyramidal silhouette!)
    _add_flanking_alpine_shoulder(
        bm,
        layers,
        cx=-166.0,
        cy=-24.0,
        peak_z=92.0,
        base_rx=150.0,
        base_ry=130.0,
        yaw_rad=math.radians(-28.0),
        arete_angles=[
            (math.pi - 0.08, 0.44, 0.30),  # outer-right dark granite ridge
            (1.10, 0.40, 0.24),            # front-right cliff rib
            (-1.55, 0.44, 0.26),           # rear-right anchor
        ],
        lean_x=26.0,
        lean_y=-6.0,
        salt=83.5,
        n_ang=32,
        n_rings=14,
        cell_size=34.0,
    )

    # (e) Rear-Center Alpine Spine Buttress (solid monumental silhouette from all 3/4 angles!)
    _add_flanking_alpine_shoulder(
        bm,
        layers,
        cx=-10.0,
        cy=-126.0,
        peak_z=150.0,
        base_rx=176.0,
        base_ry=148.0,
        yaw_rad=math.radians(8.0),
        arete_angles=[
            (-math.pi * 0.5, 0.42, 0.30),  # soaring rear alpine spine (-Y)
            (0.45, 0.40, 0.24),            # left-rear linking arête
            (math.pi - 0.45, 0.40, 0.24),  # right-rear linking arête
        ],
        lean_x=8.0,
        lean_y=32.0,
        salt=67.9,
        n_ang=36,
        n_rings=16,
        cell_size=42.0,
    )

    bm.normal_update()
    for edge in bm.edges:
        # Keep the normal field continuous across the triangulation. Only the
        # cut below the overhang and the buried caps need a hard edge.
        edge.smooth = edge.calc_face_angle(0.0) < math.radians(55.0)

    mesh = bpy.data.meshes.new(ASSET_NAME)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return mesh


def _paint_alpine_colors(mesh: bpy.types.Mesh) -> None:
    """Snow follows drift lines and slope on the unsplit summit and shoulders."""
    n_verts = len(mesh.vertices)
    coords = np.empty(n_verts * 3, dtype=np.float64)
    vnorms = np.empty(n_verts * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", coords)
    mesh.vertices.foreach_get("normal", vnorms)
    coords = coords.reshape(-1, 3)
    vnorms = vnorms.reshape(-1, 3)

    v_tags = np.empty(n_verts, dtype=np.int32)
    v_couloir = np.empty(n_verts, dtype=np.float64)
    mesh.attributes["pp_region"].data.foreach_get("value", v_tags)
    mesh.attributes["pp_couloir"].data.foreach_get("value", v_couloir)

    wx, wy, wz = coords[:, 0], coords[:, 1], coords[:, 2]
    nz = vnorms[:, 2]

    cy_r, sy_r = math.cos(-HEAD_YAW_RAD), math.sin(-HEAD_YAW_RAD)
    hx = wx * cy_r - wy * sy_r
    hy = wx * sy_r + wy * cy_r
    abs_ang_h = np.abs(np.arctan2(hx, hy))

    # The same cool granite runs through the whole mountain. Let real lighting
    # describe the planes instead of baking the preview sun into the albedo.
    bed = fbm3_np(wx * 0.018, wy * 0.018, wz * 0.009, 31.7) - 0.5
    drift = fbm3_np(wx * 0.038, wy * 0.038, wz * 0.021, 73.1) - 0.5
    # Long, branching runnels widen towards the foot of the mountain.
    runnel = fbm3_np((wx + 0.28 * wz) * 0.064, wy * 0.047, wz * 0.012, 12.4) - 0.5

    # Wind strips the protruding ribs. Snow collects in long gullies and on
    # the gentler western shoulder, then trails off towards the valley.
    altitude = wz + 30.0 * bed + 20.0 * drift + 23.0 * runnel
    shelf = sstep_np(0.25, 0.81, nz + 0.3 * drift)
    gully = sstep_np(0.15, 0.84, v_couloir + 0.27 * bed)
    cover = sstep_np(-39.0, 111.0, altitude) * (0.23 * shelf + 0.65 * gully)
    shoulder = sstep_np(27.0, 121.0, altitude + 0.19 * wx) * (0.15 + 0.61 * shelf)
    cover = np.maximum(cover, shoulder) + 0.36 * runnel
    # Follow the fall line between buttresses. A few sheltered ribbons run
    # far below the broad snowfields; the adjoining ribs are wind-scoured.
    channel = abs_ang_h + 0.0014 * (wz - 100.0) + 0.095 * drift
    ribbons = np.maximum.reduce([
        np.exp(-((channel - center) / width) ** 2) * sstep_np(foot - 37, foot + 56, altitude)
        for center, width, foot in (
            (0.56, 0.088, 16), (0.97, 0.09, 47), (1.58, 0.085, 5),
            (1.88, 0.12, 26), (2.45, 0.17, 14), (2.92, 0.12, 58),
        )
    ])
    cover = np.maximum(cover, ribbons + 0.16 * drift)

    # An uneven snowline curls over the summit, leaving exposed rock below
    # the cornice. The snow chute on the lee face suggests a pale cheek.
    summit = v_tags == VTAG_BODY
    cover *= 1.0 - summit * sstep_np(126.0, 175.0, wz)
    cap_height = 211.0 - 84.0 * sstep_np(1.15, 2.55, abs_ang_h)
    cap_height -= 43.0 * gully * sstep_np(1.17, 1.9, abs_ang_h)
    cap = sstep_np(cap_height - 19.0, cap_height + 19.0, altitude)
    chute_width = 0.44 + 0.65 * sstep_np(108.0, 176.0, wz) + 0.42 * drift
    chute = 1.0 - sstep_np(chute_width - 0.21, chute_width + 0.14, abs_ang_h)
    chute *= sstep_np(42.0, 148.0, altitude) * (1.0 - sstep_np(187.0, 205.0, wz + 9 * drift))
    chute *= sstep_np(-0.67, 0.03, nz + 0.22 * drift)
    # Exposed stone runs down from the lip into the adjoining cliff.
    root = np.exp(-(((abs_ang_h - 0.43 + (wz - 164.0) * 0.009) / 0.17) ** 2))
    chute *= 1.0 - root * sstep_np(122.0, 161.0, wz) * (1 - sstep_np(163.0, 180.0, wz))
    cover = np.where(summit, np.maximum.reduce([cover, cap, chute]), cover)
    cover = np.where(v_tags == VTAG_PROW, shelf + 0.45 * drift + 0.24 * runnel, cover)

    # Keep the lee hollow bare. Its lower rim catches snow like the rock
    # shelves farther down the face, without a separate eye or catchlight.
    offset = (abs_ang_h - EYE_ANG_C) * 55.0
    hollow = np.exp(-((offset / 8.8) ** 2 + ((wz - EYE_CZ + 0.14 * offset + 4 * drift) / 5.6) ** 2))
    hollow *= summit
    depth = 0.13 + 0.74 * cover + 0.14 * bed - 0.84 * hollow
    ao = 0.9 + 0.19 * nz + 0.25 * bed - 0.62 * hollow
    apply_snowline(mesh, depth, ao)


def apply_snowline(mesh: bpy.types.Mesh, depth: np.ndarray, ao: np.ndarray) -> None:
    """Map snow depth and occlusion continuously across shared mountain vertices."""
    coords = np.empty(len(mesh.vertices) * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", coords)
    wx, wy, wz = coords.reshape(-1, 3).T
    uv = np.column_stack((np.clip(depth, 0.02, 0.98), (wz + 0.24 * wx + 0.1 * wy + 200.0) / 550.0))
    loop_vids = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    uv_layer = mesh.uv_layers.new(name="UVMap")
    uv_layer.data.foreach_set("uv", uv[loop_vids].astype(np.float32).ravel())

    for existing in list(mesh.color_attributes):
        mesh.color_attributes.remove(existing)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0

    rgba = np.ones((len(mesh.loops), 4), dtype=np.float32)
    rgba[:, :3] = np.clip(ao[loop_vids, None], 0.27, 1.0)
    layer.data.foreach_set("color", rgba.ravel())


# ---------------------------------------------------------------------------
# Material, glTF export and verification
# ---------------------------------------------------------------------------


def build_rock_material(tex_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name="Rock")
    mat.use_backface_culling = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    tex = nodes.new("ShaderNodeTexImage")
    vc = nodes.new("ShaderNodeVertexColor")
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0

    img = bpy.data.images.load(tex_path, check_existing=True)
    img.colorspace_settings.name = "sRGB"
    tex.image = img
    vc.layer_name = "Col"

    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0

    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def create_mount_penguin_object(tex_path: str) -> bpy.types.Object:
    mesh = build_mount_penguin_mesh()
    mat = build_rock_material(tex_path)
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(ASSET_NAME, mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    _paint_alpine_colors(obj.data)
    obj.data.update()
    return obj


def export_gltf(obj: bpy.types.Object, out_path: str) -> str:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)

    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    kw = dict(
        filepath=out_path,
        export_format="GLTF_SEPARATE",
        export_texture_dir="../textures",
        export_keep_originals=True,
        use_selection=True,
        export_apply=True,
        export_normals=True,
        export_texcoords=True,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
        export_materials="EXPORT",
        export_yup=True,
    )
    try:
        bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_all_vertex_colors", None)
        bpy.ops.export_scene.gltf(**kw)

    with open(out_path, "r", encoding="utf-8") as f:
        doc = json.load(f)

    # Deduplicate images[] and textures[] and clean stray PNG copies in models/
    uri = f"../textures/{TEX_NAME}"
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(os.path.dirname(out_path), old)
            if os.path.isfile(stray):
                os.remove(stray)

    doc["images"] = [{"name": TEX_NAME, "uri": uri}]
    if "textures" in doc and doc["textures"]:
        t0 = dict(doc["textures"][0])
        t0["source"] = 0
        doc["textures"] = [t0]

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for m in doc.get("materials", []):
        m["name"] = "Rock"
        m["alphaMode"] = "OPAQUE"
        m.pop("alphaCutoff", None)
        m["doubleSided"] = False
        pbr = m.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["roughnessFactor"] = 0.96
        pbr["metallicFactor"] = 0.0
        if "baseColorTexture" in pbr:
            pbr["baseColorTexture"]["index"] = 0
        m.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    dup = os.path.join(os.path.dirname(out_path), TEX_NAME)
    if os.path.isfile(dup):
        os.remove(dup)
    print(f"exported {out_path}")
    return out_path


def _check_closed_shells(pos: np.ndarray, indices: np.ndarray) -> tuple[int, int, list[float]]:
    """Weld coincident split-edge vertices and check signed volume of EVERY closed shell."""
    q = np.round(pos * 2000.0).astype(np.int64)
    _, inv = np.unique(q, axis=0, return_inverse=True)
    tri_u = inv[indices]
    n_u = int(inv.max()) + 1
    # Excess duplicate positions signal a return to per-triangle shading.
    assert len(pos) < 1.1 * n_u, "Unexpected normal or UV splits across the slopes"
    edges = np.stack((tri_u, np.roll(tri_u, -1, axis=1)), axis=-1).reshape(-1, 2)
    _, counts = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    assert np.all(counts == 2), "Open or non-manifold mountain surface"

    adj: list[list[int]] = [[] for _ in range(n_u)]
    for t_idx in range(tri_u.shape[0]):
        a, b, c = int(tri_u[t_idx, 0]), int(tri_u[t_idx, 1]), int(tri_u[t_idx, 2])
        adj[a].append(t_idx)
        adj[b].append(t_idx)
        adj[c].append(t_idx)

    seen_t = np.zeros(tri_u.shape[0], dtype=bool)
    shell_vols: list[float] = []

    for start_t in range(tri_u.shape[0]):
        if seen_t[start_t]:
            continue
        stack = [start_t]
        seen_t[start_t] = True
        comp_tris = []
        while stack:
            t = stack.pop()
            comp_tris.append(t)
            for u in tri_u[t]:
                for nb in adj[int(u)]:
                    if not seen_t[nb]:
                        seen_t[nb] = True
                        stack.append(nb)
        c_idx = indices[comp_tris]
        v0, v1, v2 = pos[c_idx[:, 0]], pos[c_idx[:, 1]], pos[c_idx[:, 2]]
        c0 = v0.mean(axis=0)
        p0, p1, p2 = v0 - c0, v1 - c0, v2 - c0
        vol = float(np.sum(np.einsum("ij,ij->i", p0, np.cross(p1 - p0, p2 - p0))) / 6.0)
        shell_vols.append(round(vol, 2))

    inverted = sum(1 for v in shell_vols if v <= 0.0)
    return len(shell_vols), inverted, shell_vols


def snowline_luma(doc: dict, blob: bytes, c_lin: np.ndarray) -> np.ndarray:
    """Sample the exported snowline UVs rather than assuming uniform stone."""
    attrs = doc["meshes"][0]["primitives"][0]["attributes"]
    uv_acc = doc["accessors"][attrs["TEXCOORD_0"]]
    uv_view = doc["bufferViews"][uv_acc["bufferView"]]
    start = uv_view.get("byteOffset", 0) + uv_acc.get("byteOffset", 0)
    uv = np.frombuffer(blob, dtype="<f4", count=uv_acc["count"] * 2, offset=start).reshape(-1, 2)
    image = bpy.data.images.load(os.path.join(TEX_DIR, TEX_NAME), check_existing=True)
    w, h = image.size
    pixels = np.array(image.pixels[:]).reshape(h, w, 4)
    tex = pixels[((1 - uv[:, 1]) * h).astype(int) % h, (uv[:, 0] * w).astype(int) % w, :3]
    eff_lin = c_lin * srgb_to_lin_np(tex)
    assert np.all(eff_lin[:, 0] <= eff_lin[:, 2]), "Warm tint outside the granite and snow palette"
    eff_srgb = np.where(eff_lin <= 0.0031308, 12.92 * eff_lin, 1.055 * (eff_lin ** (1.0 / 2.4)) - 0.055)
    return 0.2126 * eff_srgb[:, 0] + 0.7152 * eff_srgb[:, 1] + 0.0722 * eff_srgb[:, 2]


def verify_gltf(gltf_path: str) -> dict:
    with open(gltf_path, "r", encoding="utf-8") as f:
        doc = json.load(f)
    bin_path = os.path.join(os.path.dirname(gltf_path), doc["buffers"][0]["uri"])
    with open(bin_path, "rb") as f:
        blob = f.read()

    assert len(doc.get("images", [])) == 1, f"Expected 1 deduplicated image, got {len(doc.get('images', []))}"
    assert len(doc.get("textures", [])) == 1, f"Expected 1 deduplicated texture, got {len(doc.get('textures', []))}"

    prim = doc["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]
    has_c0 = "COLOR_0" in attrs
    has_c1 = "COLOR_1" in attrs
    assert has_c0 and not has_c1, f"Expected COLOR_0 only, got COLOR_0={has_c0}, COLOR_1={has_c1}"

    def _read_vec3(acc_idx):
        acc = doc["accessors"][acc_idx]
        bv = doc["bufferViews"][acc["bufferView"]]
        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        return np.frombuffer(blob, dtype="<f4", count=acc["count"] * 3, offset=start).reshape(-1, 3)

    pos = _read_vec3(attrs["POSITION"])
    nrm = _read_vec3(attrs["NORMAL"])

    idx_acc = doc["accessors"][prim["indices"]]
    idx_bv = doc["bufferViews"][idx_acc["bufferView"]]
    idx_start = idx_bv.get("byteOffset", 0) + idx_acc.get("byteOffset", 0)
    idx_dt = {5121: "<u1", 5123: "<u2", 5125: "<u4"}[idx_acc["componentType"]]
    indices = np.frombuffer(blob, dtype=idx_dt, count=idx_acc["count"], offset=idx_start).reshape(-1, 3)

    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)

    v0, v1, v2 = pos[indices[:, 0]], pos[indices[:, 1]], pos[indices[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    signed_vol = float(np.sum(np.einsum("ij,ij->i", v0, fn)) / 6.0)

    n_shells, n_inverted, shell_vols = _check_closed_shells(pos, indices)

    vn_avg = (nrm[indices[:, 0]] + nrm[indices[:, 1]] + nrm[indices[:, 2]]) / 3.0
    winding_ok = int(np.sum(np.einsum("ij,ij->i", fn, vn_avg) > 0.0))
    winding_total = int(indices.shape[0])

    # glTF Y is up!
    crown_mask = pos[:, 1] > (Z_MAX - 10.0)
    crown_ok = f"{int(np.sum(nrm[crown_mask, 1] > 0.0))}/{int(np.sum(crown_mask))}"
    tri_cy = (v0[:, 1] + v1[:, 1] + v2[:, 1]) / 3.0
    base_tri_mask = tri_cy < (Z_MIN + 0.1)
    base_ok = f"{int(np.sum(fn[base_tri_mask, 1] < 0.0))}/{int(np.sum(base_tri_mask))}"

    c_acc = doc["accessors"][attrs["COLOR_0"]]
    c_bv = doc["bufferViews"][c_acc["bufferView"]]
    c_start = c_bv.get("byteOffset", 0) + c_acc.get("byteOffset", 0)
    ncomp = 4 if c_acc["type"] == "VEC4" else 3
    if c_acc["componentType"] == 5123:
        c_raw = np.frombuffer(blob, dtype="<u2", count=c_acc["count"] * ncomp, offset=c_start).reshape(-1, ncomp)
        c_lin = c_raw[:, :3].astype(np.float64) / 65535.0
    elif c_acc["componentType"] == 5121:
        c_raw = np.frombuffer(blob, dtype="<u1", count=c_acc["count"] * ncomp, offset=c_start).reshape(-1, ncomp)
        c_lin = c_raw[:, :3].astype(np.float64) / 255.0
    else:
        c_lin = np.frombuffer(blob, dtype="<f4", count=c_acc["count"] * ncomp, offset=c_start).reshape(-1, ncomp)[:, :3]

    assert 0.27 - 1 / 65535 <= c_lin.min() < 0.50, f"Bad COLOR_0 range: min={c_lin.min()}"

    luma = snowline_luma(doc, blob, c_lin)

    max_r = float(np.max(np.hypot(pos[:, 0], pos[:, 2])))
    mat = doc["materials"][0]
    pbr = mat["pbrMetallicRoughness"]
    stats = {
        "triangles": int(indices.shape[0]),
        "vertices": int(pos.shape[0]),
        "aabb_min_m": [round(float(v), 3) for v in mins],
        "aabb_max_m": [round(float(v), 3) for v in maxs],
        "aabb_size_m": [round(float(maxs[i] - mins[i]), 3) for i in range(3)],
        "height_m": round(float(maxs[1] - mins[1]), 3),
        "footprint_radius_m": round(max_r, 3),
        "srgb_luma_min": round(float(luma.min()), 4),
        "srgb_luma_max": round(float(luma.max()), 4),
        "c0_lin_min": round(float(c_lin.min()), 4),
        "c0_lin_max": round(float(c_lin.max()), 4),
        "has_c0": has_c0,
        "has_c1": has_c1,
        "images_count": len(doc.get("images", [])),
        "textures_count": len(doc.get("textures", [])),
        "closed_shells": n_shells,
        "inverted_closed_shells": n_inverted,
        "shell_signed_volumes_m3": shell_vols,
        "signed_volume_m3": round(signed_vol, 1),
        "winding_matches_normal": f"{winding_ok}/{winding_total}",
        "crown_normals_ok": crown_ok,
        "base_cap_normals_ok": base_ok,
        "material": {
            "name": mat.get("name"),
            "alphaMode": mat.get("alphaMode"),
            "doubleSided": mat.get("doubleSided"),
            "roughnessFactor": pbr.get("roughnessFactor"),
            "metallicFactor": pbr.get("metallicFactor"),
            "baseColorFactor": pbr.get("baseColorFactor"),
            "specularFactor": mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor"),
            "texture_uri": doc["images"][0]["uri"],
        },
    }
    print("GLTF_STATS:")
    print(json.dumps(stats, indent=2))
    assert n_inverted == 0, f"Found {n_inverted} inverted closed shells: {shell_vols}"
    assert signed_vol > 0.0, f"Mesh inverted! signed_vol={signed_vol}"
    assert winding_ok == winding_total, f"Normal winding mismatch: {winding_ok}/{winding_total}"
    assert float(luma.min()) >= 0.18, f"sRGB luma below 0.18 floor: {luma.min()}"
    stray_pngs = [f for f in os.listdir(MODELS_DIR) if f.lower().endswith(".png")]
    assert not stray_pngs, f"Stray PNGs found in {MODELS_DIR}: {stray_pngs}"
    return stats


# ---------------------------------------------------------------------------
# Final 4-Panel Pass 2 Preview (`tools/models/previews/pp_mount_penguin.png`, 24 spp, 1280x800)
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    if alpha < 0.99 and hasattr(mat, "blend_method"):
        mat.blend_method = "BLEND"
    return mat


def _build_datum_plane() -> bpy.types.Object:
    bpy.ops.mesh.primitive_plane_add(size=1020.0, location=(0.0, 0.0, 0.0))
    plane = bpy.context.active_object
    plane.name = "_preview_datum_z0"
    plane.data.materials.append(_make_flat_mat("_DatumMat", (0.14, 0.74, 0.82, 1.0), alpha=0.35))
    return plane


def _build_valley_floor() -> bpy.types.Object:
    bpy.ops.mesh.primitive_plane_add(size=9000.0, location=(0.0, 0.0, -35.0))
    plane = bpy.context.active_object
    plane.name = "_preview_valley"
    plane.data.materials.append(_make_flat_mat("_ValleyMat", (0.28, 0.40, 0.25, 1.0), alpha=1.0))
    return plane


def _import_flanking_massif(gltf_name: str, obj_name: str) -> bpy.types.Object | None:
    path = os.path.join(MODELS_DIR, gltf_name)
    if not os.path.isfile(path):
        print(f"WARNING: flanking massif {path} not found")
        return None
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    added = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    if not added:
        return None
    obj = added[0]
    obj.name = obj_name
    return obj


def _setup_preview_lighting(scene: bpy.types.Scene) -> None:
    world = scene.world or bpy.data.worlds.new("AlpinePass2Preview")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")

    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (
        srgb_to_lin_scalar(0.616),
        srgb_to_lin_scalar(0.729),
        srgb_to_lin_scalar(0.784),
        1.0,
    )
    ramp.color_ramp.elements[1].position = 0.48
    ramp.color_ramp.elements[1].color = (
        srgb_to_lin_scalar(0.231),
        srgb_to_lin_scalar(0.427),
        srgb_to_lin_scalar(0.549),
        1.0,
    )
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.88
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_d = bpy.data.lights.new("AlpineSun", type="SUN")
    sun_d.energy = 3.6
    sun_d.color = (1.0, 0.96, 0.90)
    sun_d.angle = math.radians(1.0)
    sun_o = bpy.data.objects.new("AlpineSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = (Vector((-0.64, -0.42, -0.64)).normalized()).to_track_quat("-Z", "Y").to_euler()

    fill_d = bpy.data.lights.new("SkyFill", type="SUN")
    fill_d.energy = 0.72
    fill_d.color = (0.60, 0.78, 1.0)
    fill_o = bpy.data.objects.new("SkyFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = (Vector((0.70, -0.35, -0.52)).normalized()).to_track_quat("-Z", "Y").to_euler()


def _render_view(scene, cam_obj, loc, target, lens, res_x, res_y, out_path):
    cam_obj.location = Vector(loc)
    fwd = (Vector(target) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam_obj.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam_obj.data.lens = lens
    cam_obj.data.clip_start = 1.0
    cam_obj.data.clip_end = 12000.0
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"rendered {out_path}")


def _apply_alpine_horizon_haze(px: np.ndarray) -> np.ndarray:
    """Apply subtle simulated 3.5 km alpine aerial haze wash on Panel 1 to test valley readability."""
    h, w, _ = px.shape
    y_norm = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    haze_w = (0.24 * (1.0 - 0.55 * y_norm)).astype(np.float32)
    haze_col = np.array([[[0.58, 0.70, 0.79]]], dtype=np.float32)
    out = px.copy()
    out[..., :3] = out[..., :3] * (1.0 - haze_w) + haze_col * haze_w
    return out


def _stitch_2x2(paths: list[str], out_path: str, haze_panel0: bool = True) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    cw, ch = w * 2, h * 2
    canvas = np.zeros((ch, cw, 4), dtype=np.float32)
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    for idx, (im, (ox, oy)) in enumerate(zip(imgs, placements)):
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        if idx == 0 and haze_panel0:
            px = _apply_alpine_horizon_haze(px)
        canvas[oy : oy + h, ox : ox + w, :] = px
        bpy.data.images.remove(im)
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08

    out_img = bpy.data.images.new("_pass2_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def render_final_preview(mount_obj: bpy.types.Object) -> None:
    """Render final 4-panel Pass 2 Cycles preview sheet (1280x800, 24 Cycles samples)."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.10

    _setup_preview_lighting(scene)
    valley = _build_valley_floor()
    datum = _build_datum_plane()
    datum.hide_render = True

    horn = _import_flanking_massif("pp_massif_horn.gltf", "_flank_horn")
    ridge = _import_flanking_massif("pp_massif_ridge.gltf", "_flank_ridge")
    for fl in (horn, ridge):
        if fl is not None:
            fl.hide_render = True

    cam_d = bpy.data.cameras.new("Pass2Cam")
    cam_o = bpy.data.objects.new("Pass2Cam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    p0 = os.path.join(PREVIEW_DIR, "_tmp_p2_0.png")
    p1 = os.path.join(PREVIEW_DIR, "_tmp_p2_1.png")
    p2 = os.path.join(PREVIEW_DIR, "_tmp_p2_2.png")
    p3 = os.path.join(PREVIEW_DIR, "_tmp_p2_3.png")

    # Panel 1 (Top-Left): Km 0 low-angle valley view (+Y -> -Y, subtle 3.5 km distance haze)
    valley.hide_render = False
    datum.hide_render = True
    _render_view(scene, cam_o, (0.0, 1020.0, -32.0), (14.0, 0.0, 112.0), 42.0, pw, ph, p0)

    # Panel 2 (Top-Right): Summit notch and rock overhang in profile.
    _render_view(scene, cam_o, (158.0, 324.0, 164.0), (-16.0, 16.0, 176.0), 46.0, pw, ph, p1)

    # Panel 3 (Bottom-Left): Flanked by pp_massif_horn.gltf & pp_massif_ridge.gltf (family cohesion & height!)
    if horn is not None:
        horn.location = (540.0, -115.0, -52.0)
        horn.rotation_euler = (0.0, 0.0, math.radians(-18.0))
        horn.scale = (0.48, 0.48, 0.48)
        horn.hide_render = False
    if ridge is not None:
        ridge.location = (-530.0, -100.0, -52.0)
        ridge.rotation_euler = (0.0, 0.0, math.radians(16.0))
        ridge.scale = (0.48, 0.48, 0.48)
        ridge.hide_render = False
    _render_view(scene, cam_o, (0.0, 1560.0, 108.0), (0.0, -30.0, 96.0), 38.0, pw, ph, p2)

    # Panel 4 (Bottom-Right): Isolated with translucent cyan Z = 0.0 datum plane verifying -100 m apron
    valley.hide_render = True
    for fl in (horn, ridge):
        if fl is not None:
            fl.hide_render = True
    datum.hide_render = False
    _render_view(scene, cam_o, (450.0, 780.0, 124.0), (14.0, 0.0, 50.0), 38.0, pw, ph, p3)

    out_sheet = os.path.join(PREVIEW_DIR, "pp_mount_penguin.png")
    _stitch_2x2([p0, p1, p2, p3], out_sheet, haze_panel0=True)
    for p in (p0, p1, p2, p3):
        if os.path.isfile(p):
            os.remove(p)


def main() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tex_path = ensure_rock_texture(TEX_DIR)
    mount_obj = create_mount_penguin_object(tex_path)
    out_gltf = os.path.join(MODELS_DIR, f"{ASSET_NAME}.gltf")
    export_gltf(mount_obj, out_gltf)
    verify_gltf(out_gltf)
    if "--no-render" not in sys.argv:
        render_final_preview(mount_obj)
    print("PP_MOUNT_PENGUIN_PASS2_OK")


if __name__ == "__main__":
    main()
