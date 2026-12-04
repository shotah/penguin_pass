# SPDX-License-Identifier: CC0-1.0
"""Mount Penguin — high-res snow-covered alpine granite cliff shaped like a penguin head.

Designed to be embedded directly into a sloped alpine course mountain flank:
- Above datum (Z = 0..+145 m): broad sheer stratified granite cliff walls, bold
  asymmetric flanking crag shoulders, diagonal snow-filled glacial couloirs, and
  a monumental Mount-Rushmore-style carved granite penguin head with wind-carved
  snow cap, overhanging brow ledges, deep recessed cliff-niche eye alcoves, and
  a noble angular granite beak prow facing Blender +Y (glTF -Z).
- Below datum (Z = -45..0 m): solid stratified bedrock skirt (origin_at_base=false).
- Rear (-Y to ~-108 m): broad sweeping rock-and-snow mountain-insertion spine.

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
from mathutils import Euler, Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

MODEL_ID = "pp_mount_penguin"
TEX_NAME = "mount_penguin_rock.png"
TEX_SIZE = 1024
TEX_MEAN_SRGB = 0.940

# Face region tags
REG_CLIFF = 0
REG_HEAD = 1
REG_BROW = 2
REG_EYE = 3
REG_BEAK_TOP = 4
REG_BEAK_SIDE = 5
REG_BEAK_UNDER = 6
REG_BEAK_MOUTH = 7
REG_THROAT = 8
REG_BUTTRESS = 9
REG_CRAG = 10

# Stylized Alpine Travel-Poster palette (sRGB, calibrated for 0.18..0.94 final luma)
COL_SNOW = np.array([0.926, 0.944, 0.962])        # #ECF1F6 crisp lit alpine snow
COL_SNOW_SHADE = np.array([0.760, 0.828, 0.904])  # #C2D3E6 cool glacier snow shadow
COL_GRANITE_LT = np.array([0.580, 0.625, 0.674])  # sunlit alpine granite planes
COL_GRANITE = np.array([0.486, 0.530, 0.580])     # #7D8894 mountain rock
COL_GRANITE_WARM = np.array([0.525, 0.556, 0.594])  # sunlit warm-slate granite stratum
COL_GRANITE_DK = np.array([0.360, 0.410, 0.472])  # cool-slate deep granite bed
COL_BEAK_TOP = np.array([0.600, 0.648, 0.700])    # frosted granite beak crest
COL_BEAK_SIDE = np.array([0.345, 0.394, 0.456])   # chiseled dark granite beak flank
COL_CREVICE = np.array([0.252, 0.302, 0.372])     # deep rock overhang / under-beak shadow
COL_EYE = np.array([0.198, 0.250, 0.326])         # recessed eye alcove slate (luma ~0.24 >= 0.18)


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def sstep_np(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0 + 1e-12), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def srgb_to_lin_np(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb_to_lin_scalar(c: float) -> float:
    c = clamp(c, 0.0, 1.0)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hash1(s: float) -> float:
    v = math.sin(s * 127.1 + 311.7) * 43758.5453123
    return v - math.floor(v)


def _hash3_np(ix: np.ndarray, iy: np.ndarray, iz: np.ndarray, salt: float) -> np.ndarray:
    v = np.sin(ix * 127.1 + iy * 311.7 + iz * 74.7 + salt * 19.19) * 43758.5453123
    return v - np.floor(v)


def fbm3_np(x: np.ndarray, y: np.ndarray, z: np.ndarray, salt: float = 0.0) -> np.ndarray:
    """Fast vectorized 3-octave smooth 3D value noise."""
    def _vnoise(px, py, pz, s):
        ix, iy, iz = np.floor(px), np.floor(py), np.floor(pz)
        tx, ty, tz = px - ix, py - iy, pz - iz
        sx = tx * tx * (3.0 - 2.0 * tx)
        sy = ty * ty * (3.0 - 2.0 * ty)
        sz = tz * tz * (3.0 - 2.0 * tz)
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
        0.58 * _vnoise(x, y, z, salt)
        + 0.28 * _vnoise(x * 2.07 + 3.1, y * 2.07 - 1.7, z * 2.07 + 5.3, salt + 11.7)
        + 0.14 * _vnoise(x * 4.13 - 2.3, y * 4.13 + 4.9, z * 4.13 - 3.1, salt + 29.3)
    )


def worley_slab_np(x: np.ndarray, y: np.ndarray, z: np.ndarray, salt: float = 5.0) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized 3D Voronoi (F1, F2-F1) for broad bold chiseled granite slabs & crisp cracks."""
    ix, iy, iz = np.floor(x), np.floor(y), np.floor(z)
    f1 = np.full_like(x, 1e6, dtype=np.float64)
    f2 = np.full_like(x, 1e6, dtype=np.float64)
    for dx in (-1.0, 0.0, 1.0):
        for dy in (-1.0, 0.0, 1.0):
            for dz in (-1.0, 0.0, 1.0):
                cx, cy, cz = ix + dx, iy + dy, iz + dz
                px = cx + 0.18 + 0.64 * _hash3_np(cx, cy, cz, salt)
                py = cy + 0.18 + 0.64 * _hash3_np(cx, cy, cz, salt + 13.7)
                pz = cz + 0.18 + 0.64 * _hash3_np(cx, cy, cz, salt + 27.3)
                d = np.sqrt((x - px) ** 2 + (y - py) ** 2 + (z - pz) ** 2)
                m1 = d < f1
                f2 = np.where(m1, f1, np.minimum(f2, d))
                f1 = np.where(m1, d, f1)
    return np.clip(f1, 0.0, 1.5), np.clip(f2 - f1, 0.0, 1.0)


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


# ---------------------------------------------------------------------------
# 1024x1024 Seamless Stylized Matte Granite & Snow Grain Texture (NumPy)
# ---------------------------------------------------------------------------


def _periodic_vnoise_2d(u: np.ndarray, v: np.ndarray, period: int, salt: float) -> np.ndarray:
    fx = (u * period) % period
    fy = (v * period) % period
    ix = np.floor(fx).astype(np.int32)
    iy = np.floor(fy).astype(np.int32)
    tx, ty = fx - ix, fy - iy
    sx = tx * tx * (3.0 - 2.0 * tx)
    sy = ty * ty * (3.0 - 2.0 * ty)
    x0, x1 = ix % period, (ix + 1) % period
    y0, y1 = iy % period, (iy + 1) % period

    def h2(a, b):
        val = np.sin(a * 127.1 + b * 311.7 + salt * 74.7) * 43758.5453123
        return val - np.floor(val)

    a = h2(x0, y0) * (1.0 - sx) + h2(x1, y0) * sx
    b = h2(x0, y1) * (1.0 - sx) + h2(x1, y1) * sx
    return a * (1.0 - sy) + b * sy


def paint_rock_texture(out_dir: str) -> str:
    """Generate seamless 1024x1024 matte granite & snow grain PNG via atomic rename."""
    os.makedirs(out_dir, exist_ok=True)
    n = TEX_SIZE
    lin = np.linspace(0.0, 1.0, n, endpoint=False)
    uu, vv = np.meshgrid(lin, lin)

    broad = (
        0.55 * _periodic_vnoise_2d(uu, vv, 4, 3.1)
        + 0.30 * _periodic_vnoise_2d(uu, vv, 8, 9.7)
        + 0.15 * _periodic_vnoise_2d(uu, vv, 16, 17.3)
    )
    med = (
        0.60 * _periodic_vnoise_2d(uu, vv, 16, 23.4)
        + 0.40 * _periodic_vnoise_2d(uu, vv, 32, 41.9)
    )
    warp = _periodic_vnoise_2d(uu, vv, 6, 55.2) * 0.10
    strata = np.sin((vv + warp) * math.tau * 5.0) * 0.5 + 0.5
    fine = _periodic_vnoise_2d(uu, vv, 96, 83.5)

    val = (
        0.906
        + 0.042 * broad
        + 0.022 * med
        + 0.012 * (strata - 0.5)
        + 0.014 * (fine - 0.5)
    )
    val = np.where(fine > 0.92, val + 0.010, val)
    val = np.where(fine < 0.08, val - 0.012, val)

    rgba = np.empty((n, n, 4), dtype=np.float32)
    rgba[..., 0] = np.clip(val * 0.996, 0.876, 0.986)
    rgba[..., 1] = np.clip(val * 1.000, 0.880, 0.989)
    rgba[..., 2] = np.clip(val * 1.005, 0.884, 0.993)
    rgba[..., 3] = 1.0

    final_path = os.path.join(out_dir, TEX_NAME)
    tmp_path = os.path.join(out_dir, f".{TEX_NAME}.tmp.png")
    img = bpy.data.images.new(TEX_NAME + "_gen", n, n, alpha=False)
    img.pixels.foreach_set(rgba.ravel())
    img.file_format = "PNG"
    img.filepath_raw = tmp_path
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp_path, final_path)
    print(f"wrote {final_path} ({n}x{n}, mean={float(val.mean()):.4f})")
    return final_path


# ---------------------------------------------------------------------------
# High-Resolution Sculpted Stratified Granite Cliff + Penguin Head Massif
# ---------------------------------------------------------------------------

N_ANG = 128

# 60 vertical rings from Z = -45.0 m (bedrock skirt) to Z = +145.0 m (summit snow cap)
Z_LEVELS = (
    # Bedrock insertion skirt (-45..0 m): 9 rings
    [-45.0, -38.5, -32.0, -25.5, -19.0, -13.0, -7.5, -3.0, 0.0]
    # Broad sheer stratified granite cliff wall & flanking shoulders (0..82 m): 20 rings
    + [4.0, 8.2, 12.5, 16.8, 21.2, 25.6, 30.0, 34.4, 38.8, 43.2,
       47.6, 52.0, 56.4, 60.8, 65.2, 69.6, 73.8, 77.6, 81.0, 84.2]
    # Throat overhang, faceted cheekbones & beak socket (87..113.5 m): 11 rings
    # BEAK_BOT_RING = 30 (Z=89.6), BEAK_TOP_RING = 39 (Z=112.4) -> 9 vertical spans
    + [87.0, 89.6, 92.2, 94.8, 97.4, 100.0, 102.6, 105.2, 107.8, 110.2, 112.4]
    # Recessed cliff-niche eye alcoves & overhanging granite brow (114..128.5 m): 10 rings
    + [114.2, 115.8, 117.4, 119.0, 120.6, 122.2, 123.8, 125.4, 127.0, 128.6]
    # Smooth wind-carved snow-blanketed crown dome (130.5..144.9 m): 10 rings
    + [130.6, 132.7, 134.8, 136.9, 138.9, 140.7, 142.3, 143.6, 144.4, 144.9]
)
BEAK_BOT_RING = 33   # Z = 97.4 m (clean noble beak height, solid granite chin below!)
BEAK_TOP_RING = 39   # Z = 112.4 m
BEAK_HALF_J = 8      # j in [-8..+8] -> 16 angular spans


def _couloir_mask(x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
    """Two wide sweeping diagonal glacial snow couloirs slicing down the granite flanks."""
    front_side = sstep_np(-26.0, 8.0, y)
    # Left sweeping diagonal couloir from (-22, 92) down-left to (-88, -6)
    d1 = np.abs((x + 22.0) + 0.68 * (92.0 - z))
    m1 = np.exp(-((d1 / 12.5) ** 2)) * sstep_np(-18.0, 8.0, z) * (1.0 - sstep_np(84.0, 100.0, z))
    # Right sweeping diagonal couloir from (+24, 84) down-right to (+90, -10)
    d2 = np.abs((x - 24.0) - 0.70 * (84.0 - z))
    m2 = np.exp(-((d2 / 13.0) ** 2)) * sstep_np(-18.0, 6.0, z) * (1.0 - sstep_np(76.0, 94.0, z))
    # Subtle lower diagonal snow terrace cutting across the lower-left cliff prow
    d3 = np.abs((x + 8.0) + 0.92 * (46.0 - z))
    m3 = np.exp(-((d3 / 9.5) ** 2)) * sstep_np(-20.0, 2.0, z) * (1.0 - sstep_np(40.0, 56.0, z))
    return np.clip(front_side * np.maximum(np.maximum(m1, m2), 0.72 * m3), 0.0, 1.0)


def _evaluate_shell_grid() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized NumPy evaluation of the broad sheer granite cliff + noble penguin head."""
    z_arr = np.array(Z_LEVELS, dtype=np.float64)[:, None]  # (R, 1)
    j_arr = np.arange(N_ANG, dtype=np.float64)[None, :]    # (1, A)
    phi = (math.tau / N_ANG) * j_arr                       # 0 at +Y (penguin front)

    sx = np.sin(phi)
    cy = np.cos(phi)
    ang = np.arctan2(sx, cy)
    abs_ang = np.abs(ang)
    side = np.where(sx >= 0.0, 1.0, -1.0)

    front_w = np.maximum(0.0, cy) ** 1.35
    back_w = np.maximum(0.0, -cy) ** 1.15
    flank_w = np.abs(sx) ** 1.15

    # ------------------------------------------------------------------
    # 1. Broad, Sweeping Asymmetric Alpine Cliff Wall & Rear Insertion Mass
    #    Wide jagged shoulders (-95..+95 m) that merge into a mountain flank
    #    — NOT a narrow vertical barrel and NOT a smooth cone!
    # ------------------------------------------------------------------
    skirt_flare = 1.0 + 0.08 * sstep_np(0.0, -45.0, z_arr)
    left_m = sstep_np(0.15, -0.35, sx)
    right_m = sstep_np(-0.15, 0.35, sx)

    # Broad cliff flanks stay wide and sweep outward into the mountain slope
    t_cliff = sstep_np(-20.0, 108.0, z_arr)
    rx_cliff = (
        94.0 * ((1.0 - 0.58 * t_cliff) ** 0.78)
        + left_m * flank_w * np.exp(-((z_arr - 52.0) / 38.0) ** 2) * 22.0
        + right_m * flank_w * np.exp(-((z_arr - 38.0) / 36.0) ** 2) * 18.0
    ) * skirt_flare
    # Broad cliff shoulders step down dramatically above Z = 76 m to unveil the penguin head
    shoulder_step = 1.0 - 0.66 * sstep_np(64.0, 102.0, z_arr) * flank_w
    rx_cliff = rx_cliff * np.maximum(0.32, shoulder_step)

    # Sheer front granite cliff face (+Y): steep angular rock wall with asymmetric lower prow
    ry_front = (
        48.0 * (1.0 - 0.24 * sstep_np(-25.0, 86.0, z_arr))
        + front_w * np.exp(-((z_arr - 32.0) / 34.0) ** 2) * 11.0
    ) * skirt_flare

    # Deep solid rear mountain-insertion mass (-Y to -108 m) for zero-gap 30-55 deg embedding
    ry_back = (
        106.0 * ((1.0 - 0.66 * sstep_np(-15.0, 128.0, z_arr)) ** 0.65)
        + back_w * np.exp(-((z_arr - 58.0) / 46.0) ** 2) * 18.0
    ) * skirt_flare

    ry_cliff = np.where(cy >= 0.0, ry_front, ry_back)
    r_cliff = 1.0 / np.hypot(sx / np.maximum(rx_cliff, 1.0), cy / np.maximum(ry_cliff, 1.0))

    # ------------------------------------------------------------------
    # 2. Monumental Noble Carved Penguin Head (Z = 80..145 m)
    # ------------------------------------------------------------------
    head_y_off = np.where(
        z_arr < 118.0,
        5.5 + 4.5 * sstep_np(64.0, 118.0, z_arr),
        10.0 - 11.0 * sstep_np(118.0, 145.0, z_arr),
    )

    t_neck = sstep_np(56.0, 88.0, z_arr)
    t_mid = sstep_np(88.0, 118.0, z_arr)
    t_dome = np.clip((z_arr - 122.0) / (145.0 - 122.0), 0.0, 1.0)
    dome = np.sqrt(np.maximum(0.0, 1.0 - (t_dome ** 2.22)))

    bx_lower = (44.0 - 10.5 * t_neck) * (1.0 - 0.09 * t_mid) + 2.4 * np.sin(t_mid * math.pi)
    byf_lower = (39.0 - 6.0 * t_neck) + 2.2 * t_mid
    # Smooth snowy nape ridge sweeping back into the mountain behind the penguin head
    byb_lower = (62.0 - 14.0 * t_neck) - 9.0 * t_mid

    # Match dome base radii smoothly to lower head at z=122 m (C1-continuous temple/nape!)
    bx = np.where(z_arr <= 122.0, bx_lower, 30.485 * dome)
    byf = np.where(z_arr <= 122.0, byf_lower, 35.2 * dome)
    byb = np.where(z_arr <= 122.0, byb_lower, 39.0 * dome)
    by = np.where(cy >= 0.0, byf, byb)

    x_head = sx * bx
    y_head = cy * by + head_y_off * sstep_np(52.0, 96.0, z_arr)

    r_head = np.hypot(x_head, y_head)
    k_blend = 16.0 - 10.0 * sstep_np(58.0, 110.0, z_arr)
    r_max = np.maximum(r_cliff, r_head)
    r_min = np.minimum(r_cliff, r_head)
    r_comb = r_max + k_blend * np.log1p(np.exp((r_min - r_max) / np.maximum(k_blend, 1.0))) * 0.44

    head_lock = sstep_np(84.0, 108.0, z_arr) * (1.0 - 0.45 * back_w * (1.0 - sstep_np(114.0, 134.0, z_arr)))
    x = sx * r_comb * (1.0 - head_lock) + x_head * head_lock
    y = cy * r_comb * (1.0 - head_lock) + y_head * head_lock
    z = np.broadcast_to(z_arr, x.shape).copy()

    # ------------------------------------------------------------------
    # 3. Monumental Mount-Rushmore Sculpted Facial Planes (Regal & Clean!)
    # ------------------------------------------------------------------
    # (a) Subtle sculpted chin/throat tuck (NO giant screaming open-mouth cave!)
    throat_v = np.exp(-((z - 84.5) / 5.5) ** 2)
    throat_h = np.exp(-(np.abs(abs_ang / 0.34) ** 2.2))
    y -= 3.2 * throat_v * throat_h

    # (b) Sweeping steep diagonal granite cliff prow descending smoothly from chest
    prow_v = sstep_np(-30.0, 12.0, z) * (1.0 - sstep_np(52.0, 78.0, z))
    prow_ang = ang + 0.16 * np.sin(z * 0.028) - 0.10
    prow_h = np.exp(-((prow_ang / 0.52) ** 2)) + 0.58 * np.exp(-(((ang + 0.62) / 0.36) ** 2))
    y += 7.5 * prow_v * prow_h

    # (c) Noble faceted granite cheekbones & clean temple planes
    cheek_v = np.exp(-((z - 103.5) / 6.8) ** 2)
    cheek_h = np.exp(-(np.abs((abs_ang - 0.64) / 0.28) ** 2.0))
    x += side * 3.8 * cheek_v * cheek_h
    y += 3.8 * cheek_v * cheek_h

    # (d) Crisp recessed cliff-niche eye alcoves (forward-angled, clean temples behind!)
    eye_v = np.exp(-(np.abs((z - 117.6) / 2.65) ** 2.4))
    eye_h = np.exp(-(np.abs((abs_ang - 0.53) / 0.19) ** 2.6))
    eye_depth = 7.4 * eye_v * eye_h
    x -= side * eye_depth * 0.52
    y -= eye_depth * 0.85
    # Crisp lower orbital granite cheek shelf directly beneath eye niche
    z += 0.9 * np.exp(-((z - 114.0) / 1.5) ** 2) * eye_h

    # (e) Regal sculpted granite brow ridge integrated smoothly into forehead (NO mushroom visor!)
    brow_v = np.exp(-(np.abs((z - 123.6) / 3.2) ** 2.0))
    brow_h = (
        0.65 * np.exp(-((abs_ang / 0.28) ** 2))
        + 0.95 * np.exp(-(np.abs((abs_ang - 0.52) / 0.26) ** 2.0))
    )
    brow_mask = brow_v * brow_h
    x += side * 1.4 * brow_mask * sstep_np(0.10, 0.40, abs_ang)
    y += 4.2 * brow_mask
    z += (0.8 * np.exp(-(((abs_ang - 0.56) / 0.20) ** 2)) - 0.4 * np.exp(-((abs_ang / 0.16) ** 2))) * brow_v

    # (f) Smooth wind-carved snow dome flowing naturally over the forehead & crown
    crown_m = sstep_np(127.0, 138.0, z) * (1.0 - sstep_np(143.5, 145.0, z))
    y += 1.5 * crown_m * np.maximum(0.0, cy)

    # ------------------------------------------------------------------
    # 4. Crisp Alpine Granite Cliff Geology (El Capitan / Matterhorn planes!)
    #    - Gentle tilted geological strata ledges (NO stacked horizontal pillows!)
    #    - Broad bold chiseled Voronoi granite slabs & sharp dihedral fractures
    #    - Wide sweeping diagonal snow-filled glacial couloirs
    #    - Full 360-deg sculpted head protection (ZERO temple sideburn flaps!)
    # ------------------------------------------------------------------
    head_protect = sstep_np(80.0, 96.0, z)
    face_protect = (
        sstep_np(80.0, 94.0, z)
        * (1.0 - sstep_np(127.0, 134.0, z))
        * (1.0 - sstep_np(0.88, 1.42, abs_ang))
    )
    crown_protect = sstep_np(123.0, 133.0, z)
    # Keep the entire penguin head 360 deg cleanly sculpted (gentle 0.14 rock relief on nape/sides)
    cliff_amp = np.clip(1.0 - 0.86 * head_protect - 0.08 * crown_protect, 0.06, 1.0)
    top_fade = 1.0 - sstep_np(142.0, 144.9, z)

    # (i) Subtle tilted diagonal geological strata ledges (period ~34 m, crisp 14 deg tilt)
    strata_warp = (fbm3_np(x * 0.008, y * 0.008, z * 0.008, 7.3) - 0.5) * 0.50
    strata_coord = z / 34.0 + x * 0.0075 + strata_warp
    s_frac = strata_coord - np.floor(strata_coord)
    bench = (sstep_np(0.0, 0.16, s_frac) - 0.85 * sstep_np(0.76, 0.96, s_frac)) - 0.35
    strata_disp = 3.6 * bench * cliff_amp * top_fade

    # (ii) Bold asymmetric vertical/diagonal alpine granite arêtes & dihedral ribs
    arete1 = 1.0 - np.abs(np.sin(phi * 3.0 + 0.45 + z * 0.004))
    arete2 = 1.0 - np.abs(np.sin(phi * 5.0 - 1.10 - z * 0.005))
    arete3 = 1.0 - np.abs(np.sin(phi * 8.0 + 0.80 + z * 0.003))
    arete_disp = ((arete1 * 0.50 + arete2 * 0.32 + arete3 * 0.18) - 0.52) * 16.0 * cliff_amp * top_fade

    # (iii) Broad 3D Voronoi chiseled granite rock planes & crisp fracture cracks
    f1_mac, edge_mac = worley_slab_np(x * 0.018, y * 0.018, z * 0.016, salt=19.4)
    slab_disp = (6.8 * (sstep_np(0.08, 0.55, edge_mac) - 0.5) - 4.2 * (1.0 - sstep_np(0.0, 0.14, edge_mac))) * cliff_amp * top_fade

    _, edge_sec = worley_slab_np(x * 0.036 + 3.1, y * 0.036 - 2.2, z * 0.028, salt=41.8)
    sec_disp = (2.4 * (sstep_np(0.10, 0.50, edge_sec) - 0.5) - 1.6 * (1.0 - sstep_np(0.0, 0.12, edge_sec))) * cliff_amp * top_fade

    # (iv) Wide sweeping diagonal snow-filled glacial couloirs
    coul = _couloir_mask(x, y, z)
    coul_carve = -12.5 * coul * (1.0 - 0.92 * face_protect)

    # (v) Crisp subtle Rushmore stone facets on the face + smooth wind-drift on snow crown
    n_face = (fbm3_np(np.abs(x) * 0.030, y * 0.030, z * 0.030, 31.7) - 0.5) * 1.6 * face_protect
    n_crown = (fbm3_np(x * 0.024, y * 0.024, z * 0.024, 61.3) - 0.5) * 2.0 * crown_protect * top_fade

    rad_disp = strata_disp + arete_disp + slab_disp + sec_disp + coul_carve + n_face + n_crown
    z_disp = (bench * 1.4 + (f1_mac - 0.5) * 2.6) * cliff_amp * top_fade * sstep_np(-43.0, -32.0, z)

    rad = np.hypot(x, y)
    inv_r = 1.0 / np.maximum(rad, 1e-3)
    x = x + (x * inv_r) * rad_disp
    y = y + (y * inv_r) * rad_disp
    z = np.maximum(-45.0, z + z_disp)
    z[0, :] = -45.0

    return x, y, z


# ---------------------------------------------------------------------------
# Mesh Construction Helpers (Outward-Wound Watertight)
# ---------------------------------------------------------------------------


def _add_tri(bm, v0, v1, v2, out_hint: Vector, reg_layer, region: int) -> None:
    if v0 == v1 or v1 == v2 or v2 == v0:
        return
    n = (v1.co - v0.co).cross(v2.co - v0.co)
    if n.length_squared < 1e-8:
        return
    verts = (v0, v1, v2) if n.dot(out_hint) >= 0.0 else (v0, v2, v1)
    try:
        f = bm.faces.new(verts)
        f.smooth = False
        f[reg_layer] = region
    except ValueError:
        pass


def _add_quad(bm, v00, v10, v11, v01, out_hint: Vector, reg_layer, region: int, flip: bool = False) -> None:
    if not flip:
        _add_tri(bm, v00, v10, v11, out_hint, reg_layer, region)
        _add_tri(bm, v00, v11, v01, out_hint, reg_layer, region)
    else:
        _add_tri(bm, v00, v10, v01, out_hint, reg_layer, region)
        _add_tri(bm, v10, v11, v01, out_hint, reg_layer, region)


def _graft_granite_beak(bm, rings, reg_layer) -> None:
    """Graft a noble, stout, chiseled granite Emperor-Penguin beak prow (~640 tris)
    watertight into the front face opening (BEAK_BOT_RING..BEAK_TOP_RING, j in [-8..+8])."""
    r_bot, r_top = BEAK_BOT_RING, BEAK_TOP_RING
    hj = BEAK_HALF_J

    def rv(r: int, js: int):
        return rings[r][js % N_ANG]

    collar = []
    for js in range(0, hj + 1):
        collar.append(rv(r_top, js))
    for r in range(r_top - 1, r_bot - 1, -1):
        collar.append(rv(r, hj))
    for js in range(hj - 1, -hj - 1, -1):
        collar.append(rv(r_bot, js))
    for r in range(r_bot + 1, r_top + 1):
        collar.append(rv(r, -hj))
    for js in range(-hj + 1, 0):
        collar.append(rv(r_top, js))

    n_col = len(collar)
    y_root = max(rv(r_top, 0).co.y, rv(r_bot, 0).co.y)
    z_top = rv(r_top, 0).co.z
    z_bot = rv(r_bot, 0).co.z
    z_mouth = lerp(z_bot, z_top, 0.42)
    w_root = abs(rv((r_top + r_bot) // 2, hj).co.x)
    h_up = z_top - z_mouth
    h_dn = z_mouth - z_bot

    n_sec = 20

    def _beak_station(t: float) -> list[Vector]:
        """Stout, noble Emperor-Penguin granite prow cross-section (less thin hawk needle!)."""
        # Proud forward projection: ~29.5 m with bold sculpted stone volume
        y_base = y_root + 29.5 * (t ** 0.90)
        # Regal gently arched upper culmen curving cleanly down toward the tip
        arch_z = -4.2 * (t ** 1.85) - 1.2 * t
        # Fuller, stouter taper so beak looks like monumental carved granite from every angle
        w = lerp(w_root * 0.98, 2.35, t ** 0.92)
        hu = lerp(h_up * 1.02, 2.15, t ** 0.95)
        hd = lerp(h_dn * 0.96, 1.55, t ** 0.88)

        half = [
            (0.00, +2.4 * (1.0 - 0.45 * t), +1.00 * hu + arch_z),        # 0: broad snow-crested culmen
            (0.28, +1.8 * (1.0 - 0.45 * t), +0.90 * hu + arch_z),        # 1: upper snow bevel
            (0.58, +1.0 * (1.0 - 0.45 * t), +0.68 * hu + arch_z),        # 2: upper granite shoulder
            (0.84, +0.3,                    +0.38 * hu + arch_z),        # 3: upper side facet
            (1.00, -0.2,                    +0.12 * hu + arch_z),        # 4: bold cheek-beak corner
            (0.98, -0.5,                    -0.02 * hd + arch_z),        # 5: upper jaw overhang
            (0.82, -1.2 * (1.0 - 0.25 * t), -0.14 * hd + arch_z * 0.96), # 6: crisp mouth cleft seam
            (0.86, -1.5 * (1.0 - 0.25 * t), -0.30 * hd + arch_z * 0.94), # 7: sturdy lower mandible
            (0.70, -2.1 * (1.0 - 0.25 * t), -0.62 * hd + arch_z * 0.90), # 8: angled under-jaw plane
            (0.38, -2.6 * (1.0 - 0.25 * t), -0.90 * hd + arch_z * 0.88), # 9: under-chin bevel
            (0.00, -2.9 * (1.0 - 0.25 * t), -1.00 * hd + arch_z * 0.86), # 10: sturdy chin keel
        ]
        pts = []
        for idx in range(n_sec):
            if idx <= 10:
                xn, yo, zr = half[idx]
                sx_s = 1.0
            else:
                xn, yo, zr = half[20 - idx]
                sx_s = -1.0
            px = sx_s * xn * w
            py = y_base + yo
            pz = z_mouth + zr
            pts.append(Vector((px, py, pz)))
        return pts

    ts = [0.09, 0.20, 0.32, 0.44, 0.56, 0.68, 0.80, 0.91, 1.00]
    stations = [[bm.verts.new(p) for p in _beak_station(t)] for t in ts]

    def _seg_reg(k: int) -> int:
        sk = k if k < 10 else 19 - k
        if sk in (0, 1):
            return REG_BEAK_TOP
        if sk in (2, 3, 4):
            return REG_BEAK_SIDE
        if sk == 5:
            return REG_BEAK_MOUTH
        return REG_BEAK_UNDER

    def _out_hint(va, vb, vc) -> Vector:
        c = (va.co + vb.co + vc.co) / 3.0
        h = Vector((c.x, 0.32 * max(0.0, c.y - y_root), c.z - z_mouth))
        return h.normalized() if h.length_squared > 1e-4 else Vector((0.0, 1.0, 0.0))

    st0 = stations[0]
    col_map = [int(round(i * n_sec / n_col)) % n_sec for i in range(n_col)]
    for i in range(n_col):
        i_next = (i + 1) % n_col
        c0, c1 = collar[i], collar[i_next]
        s_idx0, s_idx1 = col_map[i], col_map[i_next]
        s0, s1 = st0[s_idx0], st0[s_idx1]
        reg = _seg_reg(s_idx0)
        if s_idx0 == s_idx1:
            _add_tri(bm, c0, c1, s0, _out_hint(c0, c1, s0), reg_layer, reg)
        else:
            _add_tri(bm, c0, c1, s0, _out_hint(c0, c1, s0), reg_layer, reg)
            _add_tri(bm, c1, s1, s0, _out_hint(c1, s1, s0), reg_layer, reg)

    for si in range(len(stations) - 1):
        ra, rb = stations[si], stations[si + 1]
        for k in range(n_sec):
            kn = (k + 1) % n_sec
            reg = _seg_reg(k)
            hint = _out_hint(ra[k], rb[k], rb[kn])
            _add_quad(bm, ra[k], ra[kn], rb[kn], rb[k], hint, reg_layer, reg, flip=(k >= 10))

    # Chiseled monumental stone tip (broad graphic prow, zero needle spike!)
    last = stations[-1]
    tip_c = bm.verts.new(Vector((0.0, y_root + 30.8, z_mouth - 5.4)))
    for k in range(n_sec):
        kn = (k + 1) % n_sec
        _add_tri(bm, last[k], last[kn], tip_c, Vector((0.0, 1.0, -0.15)), reg_layer, _seg_reg(k))


# ---------------------------------------------------------------------------
# Bold Cleaved Flanking Alpine Cliff Bastions & Emergent Crown Crags
# ---------------------------------------------------------------------------


def _bisect_solid(bm: bmesh.types.BMesh, plane_co: Vector, plane_no: Vector) -> None:
    n = plane_no.normalized()
    res = bmesh.ops.bisect_plane(
        bm,
        geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
        dist=1e-3,
        plane_co=plane_co,
        plane_no=n,
        clear_outer=True,
        clear_inner=False,
    )
    cut_edges = [g for g in res["geom_cut"] if isinstance(g, bmesh.types.BMEdge)]
    if len(cut_edges) >= 3:
        try:
            bmesh.ops.contextual_create(bm, geom=cut_edges)
        except Exception:
            pass


def _build_cliff_bastion(
    seed: int,
    radii: tuple[float, float, float],
    offset: tuple[float, float, float],
    rot_deg: tuple[float, float, float],
    side_cuts: int = 12,
    top_cuts: int = 7,
    z_floor: float = -45.0,
) -> bmesh.types.BMesh:
    """Carve a crisp, jagged, multi-faceted granite cliff spur extending cleanly to z_floor."""
    rx, ry, rz = radii
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=max(rx, ry, rz) * 4.4)
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector((0.0, 0.0, rz * 0.40)))
    _bisect_solid(bm, Vector((0.0, 0.0, -70.0)), Vector((0.0, 0.0, -1.0)))

    for i in range(side_cuts):
        ang = (i / side_cuts) * math.tau + (hash1(seed * 17.3 + i * 5.1) - 0.5) * (math.tau / side_cuts) * 0.45
        tilt = lerp(0.10, 0.34, hash1(seed * 23.1 + i * 7.7))
        n = Vector((math.cos(ang) * math.cos(tilt), math.sin(ang) * math.cos(tilt), math.sin(tilt))).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = r_dir * (0.78 + 0.22 * hash1(seed * 31.7 + i * 11.3))
        _bisect_solid(bm, n * d + Vector((0.0, 0.0, rz * 0.14)), n)

    for i in range(top_cuts):
        ang = hash1(seed * 53.9 + i * 13.7) * math.tau
        elev = 0.46 + 0.58 * hash1(seed * 59.1 + i * 17.3)
        n = Vector((math.cos(ang) * math.cos(elev), math.sin(ang) * math.cos(elev), math.sin(elev))).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = (r_dir * math.cos(elev) + rz * math.sin(elev)) * (0.76 + 0.20 * hash1(seed * 67.3 + i * 19.1))
        _bisect_solid(bm, n * d, n)

    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.35)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.triangulate(bm, faces=bm.faces[:])

    rot_m = Euler(tuple(math.radians(a) for a in rot_deg), "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=Matrix.Translation(Vector(offset)) @ rot_m, verts=bm.verts[:])

    _bisect_solid(bm, Vector((0.0, 0.0, z_floor)), Vector((0.0, 0.0, -1.0)))
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm


def _classify_face(z_mid: float, j: int, j_next: int) -> int:
    sj = min(min(j, N_ANG - j), min(j_next, N_ANG - j_next))
    sj_max = max(min(j, N_ANG - j), min(j_next, N_ANG - j_next))
    ang_min = sj * (math.tau / N_ANG)
    ang_max = sj_max * (math.tau / N_ANG)
    if 114.2 <= z_mid <= 121.2 and 0.34 <= ang_min and ang_max <= 0.78:
        return REG_EYE
    if 121.2 < z_mid <= 127.6 and ang_max <= 0.92:
        return REG_BROW
    if 78.0 <= z_mid <= 90.0 and ang_max <= 0.42:
        return REG_THROAT
    if z_mid >= 88.0:
        return REG_HEAD
    return REG_CLIFF


def build_mount_penguin() -> tuple[bpy.types.Object, list[int]]:
    bm = bmesh.new()
    reg_layer = bm.faces.layers.int.new("region")

    gx, gy, gz = _evaluate_shell_grid()
    n_rings = len(Z_LEVELS)

    rings = [
        [bm.verts.new(Vector((float(gx[r, j]), float(gy[r, j]), float(gz[r, j])))) for j in range(N_ANG)]
        for r in range(n_rings)
    ]

    beak_open_js = set(range(0, BEAK_HALF_J)) | set(range(N_ANG - BEAK_HALF_J, N_ANG))

    for r in range(n_rings - 1):
        r0, r1 = rings[r], rings[r + 1]
        z_mid = 0.5 * (Z_LEVELS[r] + Z_LEVELS[r + 1])
        for j in range(N_ANG):
            if BEAK_BOT_RING <= r < BEAK_TOP_RING and j in beak_open_js:
                continue
            jn = (j + 1) % N_ANG
            v00, v10, v01, v11 = r0[j], r0[jn], r1[j], r1[jn]
            mid = (v00.co + v10.co + v11.co + v01.co) * 0.25
            out_hint = Vector((mid.x, mid.y, 0.28 * max(0.0, mid.z - 80.0)))
            if out_hint.length_squared < 1e-4:
                out_hint = Vector((0.0, 1.0, 0.0))
            reg = _classify_face(z_mid, j, jn)
            flip = (j >= N_ANG // 2) if z_mid >= 84.0 else (((r + j) % 2) == 1)
            _add_quad(bm, v00, v10, v11, v01, out_hint, reg_layer, reg, flip=flip)

    crown_apex = bm.verts.new(Vector((0.0, -1.0, 145.0)))
    top_ring = rings[-1]
    for j in range(N_ANG):
        _add_tri(bm, top_ring[j], top_ring[(j + 1) % N_ANG], crown_apex, Vector((0.0, 0.0, 1.0)), reg_layer, REG_HEAD)

    base_center = bm.verts.new(Vector((0.0, -24.0, -45.0)))
    bot_ring = rings[0]
    for j in range(N_ANG):
        _add_tri(bm, bot_ring[(j + 1) % N_ANG], bot_ring[j], base_center, Vector((0.0, 0.0, -1.0)), reg_layer, REG_CLIFF)

    _graft_granite_beak(bm, rings, reg_layer)

    # Bold asymmetric jagged alpine cliff buttresses fanning outward into the mountain flanks
    # (transforms silhouette from vertical barrel into sweeping Dolomites/El-Capitan cliff wall!)
    bastions = [
        # Sweeping Left Alpine Cliff Shoulders & Jagged Crag Spurs (-X to ~-104 m)
        (101, (32.0, 30.0, 134.0), (-64.0, -16.0, -45.0), (4.0, 11.0, -14.0)),
        (109, (28.0, 26.0, 108.0), (-84.0, -28.0, -45.0), (-3.0, 14.0, 20.0)),
        (117, (24.0, 22.0, 96.0),  (-52.0, 16.0,  -45.0), (8.0, 9.0, -26.0)),
        (127, (24.0, 24.0, 76.0),  (-94.0, -10.0, -45.0), (4.0, 16.0, -18.0)),
        # Sweeping Right Alpine Cliff Shoulders & Jagged Crag Spurs (+X to ~+102 m)
        (203, (30.0, 28.0, 122.0), (62.0, -16.0,  -45.0), (-4.0, -10.0, 16.0)),
        (211, (26.0, 24.0, 98.0),  (82.0, -28.0,  -45.0), (3.0, -14.0, -18.0)),
        (223, (22.0, 22.0, 86.0),  (50.0, 16.0,   -45.0), (-7.0, -8.0, 24.0)),
        (233, (23.0, 22.0, 70.0),  (92.0, -12.0,  -45.0), (-3.0, -16.0, 22.0)),
        # Broad Front Lower Granite Cliff Prow Buttresses (+Y)
        (301, (22.0, 22.0, 92.0),  (-26.0, 34.0,  -45.0), (10.0, 6.0, 12.0)),
        (311, (21.0, 20.0, 84.0),  (28.0,  32.0,  -45.0), (9.0, -7.0, -14.0)),
        # Broad Rear Mountain-Insertion Ridge Mass (-Y)
        (401, (36.0, 34.0, 150.0), (-26.0, -68.0, -45.0), (-9.0, 6.0, 12.0)),
        (409, (36.0, 34.0, 144.0), (26.0,  -68.0, -45.0), (-8.0, -6.0, -14.0)),
    ]
    for seed, radii, offset, rot_deg in bastions:
        crag = _build_cliff_bastion(seed, radii, offset, rot_deg, side_cuts=12, top_cuts=7, z_floor=-45.0)
        vmap = {v.index: bm.verts.new(v.co.copy()) for v in crag.verts}
        for f in crag.faces:
            try:
                nf = bm.faces.new([vmap[v.index] for v in f.verts])
                nf.smooth = False
                nf[reg_layer] = REG_BUTTRESS
            except ValueError:
                pass
        crag.free()

    # 2 subtle exposed dark-granite crown crags anchoring the rear summit nape snowpack
    crown_crags = [
        (501, (6.5, 5.5, 9.5), (-11.0, -24.0, 129.0), (-8.0, 12.0, -16.0)),
        (509, (6.0, 5.5, 9.0), (12.0,  -23.0, 128.5), (-7.0, -11.0, 18.0)),
    ]
    for seed, radii, offset, rot_deg in crown_crags:
        crag = _build_cliff_bastion(seed, radii, offset, rot_deg, side_cuts=8, top_cuts=5, z_floor=126.0)
        vmap = {v.index: bm.verts.new(v.co.copy()) for v in crag.verts}
        for f in crag.faces:
            try:
                nf = bm.faces.new([vmap[v.index] for v in f.verts])
                nf.smooth = False
                nf[reg_layer] = REG_CRAG
            except ValueError:
                pass
        crag.free()

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    for f in bm.faces:
        f.smooth = False

    bm.faces.ensure_lookup_table()
    face_regions = [int(f[reg_layer]) for f in bm.faces]

    mesh = bpy.data.meshes.new(MODEL_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    obj = bpy.data.objects.new(MODEL_ID, mesh)
    bpy.context.collection.objects.link(obj)
    return obj, face_regions


# ---------------------------------------------------------------------------
# UVs & Clean Travel-Poster Snowfields + Stratified Granite Vertex Colours
# ---------------------------------------------------------------------------


def assign_uvs(obj: bpy.types.Object) -> None:
    mesh = obj.data
    if not mesh.uv_layers:
        mesh.uv_layers.new(name="UVMap")
    uv_data = mesh.uv_layers.active.data
    scale = 0.014
    for poly in mesh.polygons:
        n = poly.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            if az >= ax and az >= ay:
                uv_data[li].uv = (co.x * scale, co.y * scale)
            elif ay >= ax:
                uv_data[li].uv = (co.x * scale, co.z * scale)
            else:
                uv_data[li].uv = (co.y * scale, co.z * scale)


def paint_vertex_colors(obj: bpy.types.Object, face_regions: list[int]) -> None:
    """Vectorized NumPy lush alpine snowfields + bold stratified granite COLOR_0."""
    mesh = obj.data
    for layer in list(mesh.color_attributes):
        mesh.color_attributes.remove(layer)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0

    n_poly = len(mesh.polygons)
    centers = np.array([tuple(p.center) for p in mesh.polygons], dtype=np.float64)
    normals = np.array([tuple(p.normal) for p in mesh.polygons], dtype=np.float64)
    regs = np.array(face_regions[:n_poly], dtype=np.int32)

    cx, cy, cz = centers[:, 0], centers[:, 1], centers[:, 2]
    nz = normals[:, 2]

    idx = np.arange(n_poly, dtype=np.float64)
    facet_rng = np.sin(np.round(cx * 0.35) * 127.1 + np.round(cy * 0.35) * 311.7 + np.round(cz * 0.35) * 74.7 + (idx % 97) * 0.13) * 43758.5453
    facet_rng = facet_rng - np.floor(facet_rng)
    snow_noise = fbm3_np(cx * 0.018, cy * 0.018, cz * 0.022, 41.7) - 0.5
    couloir = _couloir_mask(cx, cy, cz)

    # Broad monumental geological strata rock banding (clean alpine slate vs sunlit warm granite)
    strata_band = np.sin((cz / 38.0 + cx * 0.0045) * math.tau) * 0.5 + 0.5
    base_rock = (
        COL_GRANITE_DK[None, :] * (1.0 - strata_band[:, None])
        + COL_GRANITE_WARM[None, :] * strata_band[:, None]
    )
    rock_lt = np.clip(0.32 + 0.48 * nz + 0.20 * facet_rng, 0.0, 1.0)[:, None]
    rock = base_rock * (1.0 - rock_lt * 0.48) + COL_GRANITE_LT[None, :] * (rock_lt * 0.48)
    under_m = sstep_np(-0.06, -0.46, nz)[:, None]
    rock = rock * (1.0 - 0.55 * under_m) + COL_CREVICE[None, :] * (0.55 * under_m)

    # Smooth cool darkening on the buried bedrock skirt below Z = 2 m
    skirt_m = sstep_np(4.0, -34.0, cz)[:, None]
    rock = rock * (1.0 - 0.32 * skirt_m) + COL_GRANITE_DK[None, :] * (0.32 * skirt_m)

    # Coherent, lush, graphic alpine snowfields (ZERO checkerboard noise!):
    # 1. Thick wind-carved summit snow cap crowning the penguin head & draping down the back nape
    cap_snow = sstep_np(125.5, 130.5, cz) * sstep_np(0.14 + 0.08 * snow_noise, 0.34 + 0.08 * snow_noise, nz)
    nape_snow = sstep_np(84.0, 114.0, cz) * sstep_np(-2.0, -24.0, cy) * sstep_np(0.18, 0.42, nz)
    # 2. Wide sweeping snow-filled diagonal glacial couloirs
    coul_snow = sstep_np(0.28, 0.60, couloir) * sstep_np(0.14 + 0.08 * snow_noise, 0.38, nz) * sstep_np(-12.0, 8.0, cz)
    # 3. Broad snow-blanketed shoulder benches, cliff terraces, & rear mountain slopes
    shoulder_bias = 0.24 * sstep_np(16.0, -34.0, cy) + 0.18 * sstep_np(38.0, 84.0, np.abs(cx))
    alt_bias = 0.14 * sstep_np(0.0, 92.0, cz)
    thresh = 0.55 - shoulder_bias - alt_bias + 0.09 * snow_noise
    ledge_snow = sstep_np(thresh, thresh + 0.14, nz) * sstep_np(-8.0, 14.0, cz)

    snow_amt = np.maximum.reduce([cap_snow, nape_snow, coul_snow, ledge_snow])
    snow_lit = np.clip(0.38 + 0.62 * np.clip(nz, 0.0, 1.0) + 0.08 * (facet_rng - 0.5), 0.0, 1.0)[:, None]
    snow_col = COL_SNOW_SHADE[None, :] * (1.0 - snow_lit) + COL_SNOW[None, :] * snow_lit

    srgb = rock * (1.0 - snow_amt[:, None]) + snow_col * snow_amt[:, None]

    # Sculptural facial region accents for iconic Rushmore readability!
    m_eye = regs == REG_EYE
    srgb[m_eye] = (
        COL_EYE[None, :] * (1.0 - 0.24 * facet_rng[m_eye, None])
        + COL_CREVICE[None, :] * (0.24 * facet_rng[m_eye, None])
    )

    m_brow = regs == REG_BROW
    brow_sn = sstep_np(0.34 + 0.06 * snow_noise[m_brow], 0.52, nz[m_brow])[:, None]
    brow_rock = (
        COL_GRANITE[None, :] * (1.0 - 0.42 * facet_rng[m_brow, None])
        + COL_GRANITE_LT[None, :] * (0.42 * facet_rng[m_brow, None])
    )
    srgb[m_brow] = brow_rock * (1.0 - brow_sn) + snow_col[m_brow] * brow_sn

    m_throat = regs == REG_THROAT
    srgb[m_throat] = (
        COL_GRANITE_DK[None, :] * (1.0 - 0.38 * facet_rng[m_throat, None])
        + COL_GRANITE[None, :] * (0.38 * facet_rng[m_throat, None])
    )

    m_btop = regs == REG_BEAK_TOP
    frost = sstep_np(0.32, 0.64, nz[m_btop]) * sstep_np(24.0, 52.0, cy[m_btop])
    btop_base = COL_BEAK_SIDE[None, :] * 0.22 + COL_BEAK_TOP[None, :] * 0.78
    srgb[m_btop] = btop_base * (1.0 - 0.82 * frost[:, None]) + COL_SNOW[None, :] * (0.82 * frost[:, None])

    m_bside = regs == REG_BEAK_SIDE
    srgb[m_bside] = (
        COL_BEAK_SIDE[None, :] * (1.0 - 0.32 * facet_rng[m_bside, None])
        + COL_GRANITE[None, :] * (0.32 * facet_rng[m_bside, None])
    )

    m_bmouth = regs == REG_BEAK_MOUTH
    srgb[m_bmouth] = COL_EYE[None, :] * 0.55 + COL_CREVICE[None, :] * 0.45

    m_bunder = regs == REG_BEAK_UNDER
    srgb[m_bunder] = (
        COL_EYE[None, :] * (0.48 - 0.16 * facet_rng[m_bunder, None])
        + COL_CREVICE[None, :] * (0.52 + 0.16 * facet_rng[m_bunder, None])
    )

    m_crag = regs == REG_CRAG
    crag_sn = sstep_np(0.68, 0.85, nz[m_crag])[:, None]
    srgb[m_crag] = COL_GRANITE_DK[None, :] * (1.0 - 0.45 * crag_sn) + COL_SNOW_SHADE[None, :] * (0.45 * crag_sn)

    tex_lin = srgb_to_lin_scalar(TEX_MEAN_SRGB)
    vc_lin = np.clip(srgb_to_lin_np(srgb) / tex_lin, 0.0, 1.0)

    loop_totals = np.array([p.loop_total for p in mesh.polygons], dtype=np.int32)
    loop_rgb = np.repeat(vc_lin, loop_totals, axis=0)
    loop_rgba = np.ones((len(mesh.loops), 4), dtype=np.float32)
    loop_rgba[:, :3] = loop_rgb
    layer.data.foreach_set("color", loop_rgba.ravel())


def make_material(image_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name="Rock")
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    tex = nodes.new("ShaderNodeTexImage")
    mult = nodes.new("ShaderNodeMixRGB")
    vc = nodes.new("ShaderNodeVertexColor")
    tex.image = bpy.data.images.load(image_path, check_existing=True)
    tex.image.reload()
    mult.blend_type = "MULTIPLY"
    mult.inputs["Fac"].default_value = 1.0
    vc.layer_name = "Col"
    links.new(tex.outputs["Color"], mult.inputs["Color1"])
    links.new(vc.outputs["Color"], mult.inputs["Color2"])
    links.new(mult.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# glTF Export & Strict Automated Verification
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{MODEL_ID}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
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
        export_all_vertex_colors=False,
        export_vertex_color="ACTIVE",
    )
    try:
        bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_vertex_color", None)
        bpy.ops.export_scene.gltf(**kw)

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    uri = f"../textures/{TEX_NAME}"
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        img["uri"] = uri
        img["name"] = TEX_NAME
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    for mat in doc.get("materials", []):
        mat["name"] = "Rock"
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    print(f"exported {path}")
    return path


def inspect_gltf(path: str) -> dict:
    """Measure glTF geometry, outward winding, signed volume, material, and sRGB luma range."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    accessors, views = doc["accessors"], doc["bufferViews"]
    prim = doc["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]

    def read_vec3(acc_idx: int) -> np.ndarray:
        acc = accessors[acc_idx]
        bv = views[acc["bufferView"]]
        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        return np.frombuffer(blob, dtype="<f4", count=acc["count"] * 3, offset=start).reshape(-1, 3)

    pos = read_vec3(attrs["POSITION"])
    nrm = read_vec3(attrs["NORMAL"])
    assert np.all(np.isfinite(pos)) and np.all(np.isfinite(nrm)), "Non-finite geometry!"

    i_acc = accessors[prim["indices"]]
    i_bv = views[i_acc["bufferView"]]
    i_start = i_bv.get("byteOffset", 0) + i_acc.get("byteOffset", 0)
    idtype = {5121: "<u1", 5123: "<u2", 5125: "<u4"}[i_acc["componentType"]]
    indices = np.frombuffer(blob, dtype=idtype, count=i_acc["count"], offset=i_start).reshape(-1, 3)

    v0, v1, v2 = pos[indices[:, 0]], pos[indices[:, 1]], pos[indices[:, 2]]
    face_cross = np.cross(v1 - v0, v2 - v0)
    signed_vol = float(np.sum(np.einsum("ij,ij->i", v0, face_cross)) / 6.0)
    face_len = np.linalg.norm(face_cross, axis=1, keepdims=True)
    valid = (face_len[:, 0] > 1e-8)
    face_n = face_cross[valid] / face_len[valid]
    stored_n = nrm[indices[valid, 0]]
    winding_ok = int(np.sum(np.einsum("ij,ij->i", face_n, stored_n) > 0.90))
    winding_total = int(np.sum(valid))

    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)
    crown_m = pos[:, 1] > (maxs[1] - 4.0)
    crown_ok = f"{int(np.sum(nrm[crown_m, 1] > 0.30))}/{int(np.sum(crown_m))}"
    beak_m = (pos[:, 1] > 88.0) & (pos[:, 2] < -48.0)
    beak_ok = f"{int(np.sum(nrm[beak_m, 2] < 0.25))}/{int(np.sum(beak_m))}"
    base_m = pos[:, 1] < (mins[1] + 0.5)
    base_ok = f"{int(np.sum(nrm[base_m, 1] < -0.50))}/{int(np.sum(base_m))}"

    has_c0 = "COLOR_0" in attrs
    has_c1 = "COLOR_1" in attrs
    if not has_c0 or has_c1:
        raise RuntimeError(f"Bad COLOR attrs: has_c0={has_c0}, has_c1={has_c1}")

    c_acc = accessors[attrs["COLOR_0"]]
    c_bv = views[c_acc["bufferView"]]
    c_start = c_bv.get("byteOffset", 0) + c_acc.get("byteOffset", 0)
    ncomp = 4 if c_acc["type"] == "VEC4" else 3
    ctype = c_acc["componentType"]
    if ctype == 5123:
        c_lin = np.frombuffer(blob, dtype="<u2", count=c_acc["count"] * ncomp, offset=c_start).reshape(-1, ncomp)[:, :3] / 65535.0
    elif ctype == 5121:
        c_lin = np.frombuffer(blob, dtype="<u1", count=c_acc["count"] * ncomp, offset=c_start).reshape(-1, ncomp)[:, :3] / 255.0
    else:
        c_lin = np.frombuffer(blob, dtype="<f4", count=c_acc["count"] * ncomp, offset=c_start).reshape(-1, ncomp)[:, :3]

    tex_lin = srgb_to_lin_scalar(TEX_MEAN_SRGB)
    eff_lin = np.clip(c_lin * tex_lin, 0.0, 1.0)
    eff_srgb = np.where(eff_lin <= 0.0031308, 12.92 * eff_lin, 1.055 * (eff_lin ** (1.0 / 2.4)) - 0.055)
    luma = 0.2126 * eff_srgb[:, 0] + 0.7152 * eff_srgb[:, 1] + 0.0722 * eff_srgb[:, 2]

    max_r = float(np.max(np.hypot(pos[:, 0], pos[:, 2])))
    mat = doc["materials"][0]
    pbr = mat["pbrMetallicRoughness"]
    stats = {
        "triangles": int(indices.shape[0]),
        "vertices": int(pos.shape[0]),
        "aabb_min_m": [round(float(v), 3) for v in mins],
        "aabb_size_m": [round(float(maxs[i] - mins[i]), 3) for i in range(3)],
        "height_m": round(float(maxs[1] - mins[1]), 3),
        "footprint_radius_m": round(max_r, 3),
        "srgb_luma_min": round(float(luma.min()), 4),
        "srgb_luma_max": round(float(luma.max()), 4),
        "c0_lin_min": round(float(c_lin.min()), 4),
        "c0_lin_max": round(float(c_lin.max()), 4),
        "has_c0": has_c0,
        "has_c1": has_c1,
        "signed_volume_m3": round(signed_vol, 1),
        "winding_matches_normal": f"{winding_ok}/{winding_total}",
        "crown_normals_ok": crown_ok,
        "beak_tip_normals_ok": beak_ok,
        "base_cap_normals_ok": base_ok,
        "material": {
            "name": mat.get("name"),
            "alphaMode": mat.get("alphaMode"),
            "doubleSided": mat.get("doubleSided"),
            "roughnessFactor": pbr.get("roughnessFactor"),
            "metallicFactor": pbr.get("metallicFactor"),
            "baseColorFactor": pbr.get("baseColorFactor"),
            "texture_uri": doc["images"][0]["uri"],
        },
    }
    print("GLTF_STATS:")
    print(json.dumps(stats, indent=2))
    assert signed_vol > 0.0, f"Mesh inverted! signed_vol={signed_vol}"
    assert winding_ok == winding_total, f"Normal winding mismatch: {winding_ok}/{winding_total}"
    return stats


# ---------------------------------------------------------------------------
# Preview Rendering: Embedded in Realistic Snow-and-Granite Test Mountain
# ---------------------------------------------------------------------------


def _build_test_mountain() -> bpy.types.Object:
    """High-res temporary preview-only alpine mountain slope (38-45 deg flank)
    to verify seamless mountain-insertion blending (never exported to glTF)."""
    nx, ny = 140, 116
    xs = np.linspace(-460.0, 460.0, nx)
    ys = np.linspace(-360.0, 260.0, ny)
    xx, yy = np.meshgrid(xs, ys)

    # Sweeping ~35-42 deg snow-and-granite alpine mountain flank rising behind Mount Penguin
    slope_z = -0.54 * yy + 10.0
    # Sweeping alpine flank ridges embracing the cliff left and right
    wing_l = 64.0 * np.exp(-(((xx + 205.0) / 130.0) ** 2 + ((yy + 95.0) / 155.0) ** 2))
    wing_r = 56.0 * np.exp(-(((xx - 210.0) / 135.0) ** 2 + ((yy + 100.0) / 155.0) ** 2))
    # High alpine twin peaks rising majestically behind Mount Penguin
    peak1 = 148.0 * np.exp(-(((xx + 135.0) / 155.0) ** 2 + ((yy + 235.0) / 135.0) ** 2))
    peak2 = 122.0 * np.exp(-(((xx - 160.0) / 160.0) ** 2 + ((yy + 225.0) / 140.0) ** 2))
    # Valley plunge directly below the cliff face (+Y)
    front_bowl = -38.0 * np.exp(-((xx / 115.0) ** 2 + ((yy - 55.0) / 85.0) ** 2))

    # Crisp alpine ridge relief
    n1 = (fbm3_np(xx * 0.007, yy * 0.007, np.zeros_like(xx), 13.1) - 0.5) * 42.0
    n2 = (1.0 - np.abs(fbm3_np(xx * 0.015, yy * 0.015, np.zeros_like(xx), 29.7) - 0.5) * 2.0) * 14.0
    zz = slope_z + wing_l + wing_r + peak1 + peak2 + front_bowl + n1 + n2 - 28.0
    zz = np.maximum(zz, -135.0)

    bm = bmesh.new()
    verts = [[bm.verts.new(Vector((float(xx[iy, ix]), float(yy[iy, ix]), float(zz[iy, ix])))) for ix in range(nx)] for iy in range(ny)]
    for iy in range(ny - 1):
        for ix in range(nx - 1):
            v00, v10, v11, v01 = verts[iy][ix], verts[iy][ix + 1], verts[iy + 1][ix + 1], verts[iy + 1][ix]
            f1 = bm.faces.new((v00, v10, v11))
            f2 = bm.faces.new((v00, v11, v01))
            f1.smooth = False
            f2.smooth = False

    # Keep CCW +Z outward normals on open terrain sheet (do NOT call recalc_face_normals!)
    bm.normal_update()
    mesh = bpy.data.meshes.new("_preview_test_mountain")
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    centers = np.array([tuple(p.center) for p in mesh.polygons], dtype=np.float64)
    normals = np.array([tuple(p.normal) for p in mesh.polygons], dtype=np.float64)
    cz, nz = centers[:, 2], normals[:, 2]
    # Lush alpine snowfields & exposed granite ridges matching Penguin Pass alpine palette
    sn_n = fbm3_np(centers[:, 0] * 0.012, centers[:, 1] * 0.012, cz * 0.015, 77.3) - 0.5
    sn_th = 0.64 - 0.28 * sstep_np(-30.0, 110.0, cz) + 0.10 * sn_n
    sn = sstep_np(sn_th, sn_th + 0.14, nz)[:, None]
    meadow = sstep_np(-45.0, -105.0, cz)[:, None] * sstep_np(0.68, 0.88, nz)[:, None]
    rock_c = COL_GRANITE[None, :] * (0.76 + 0.24 * np.clip(nz, 0.0, 1.0))[:, None]
    snow_c = COL_SNOW_SHADE[None, :] * (1.0 - np.clip(nz, 0.0, 1.0))[:, None] + COL_SNOW[None, :] * np.clip(nz, 0.0, 1.0)[:, None]
    mead_c = np.array([[0.306, 0.431, 0.212]])
    col = rock_c * (1.0 - sn) + snow_c * sn
    col = col * (1.0 - meadow * 0.75) + mead_c * (meadow * 0.75)
    lin = srgb_to_lin_np(col)
    loop_rgb = np.repeat(lin, [p.loop_total for p in mesh.polygons], axis=0)
    rgba = np.ones((len(mesh.loops), 4), dtype=np.float32)
    rgba[:, :3] = loop_rgb
    layer.data.foreach_set("color", rgba.ravel())

    mat = bpy.data.materials.new("_TestMountainMat")
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    vc = nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    obj = bpy.data.objects.new("_preview_test_mountain", mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    return obj


def _build_datum_plane() -> bpy.types.Object:
    bpy.ops.mesh.primitive_plane_add(size=320.0, location=(0.0, -18.0, 0.0))
    plane = bpy.context.active_object
    plane.name = "_preview_datum_z0"
    mat = bpy.data.materials.new("_DatumMat")
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.14, 0.74, 0.80, 1.0)
    bsdf.inputs["Alpha"].default_value = 0.34
    bsdf.inputs["Roughness"].default_value = 0.9
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    if hasattr(mat, "blend_method"):
        mat.blend_method = "BLEND"
    plane.data.materials.append(mat)
    return plane


def _setup_preview_lighting(scene: bpy.types.Scene) -> list[bpy.types.Object]:
    world = scene.world or bpy.data.worlds.new("AlpinePreview")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")

    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (srgb_to_lin_scalar(0.616), srgb_to_lin_scalar(0.729), srgb_to_lin_scalar(0.784), 1.0)
    ramp.color_ramp.elements[1].position = 0.50
    ramp.color_ramp.elements[1].color = (srgb_to_lin_scalar(0.231), srgb_to_lin_scalar(0.427), srgb_to_lin_scalar(0.549), 1.0)
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.88
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 3.5
    sun.data.color = (1.0, 0.96, 0.89)
    sun.data.angle = math.radians(1.2)
    sun.rotation_euler = (math.radians(44), math.radians(10), math.radians(46))

    bpy.ops.object.light_add(type="SUN")
    fill = bpy.context.active_object
    fill.data.energy = 0.82
    fill.data.color = (0.58, 0.76, 0.98)
    fill.rotation_euler = (math.radians(58), 0.0, math.radians(-128))
    return [sun, fill]


def _render_view(scene, cam_loc: Vector, target: Vector, lens_mm: float, rx: int, ry: int, out_path: str, samples: int = 24) -> None:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    bpy.ops.object.camera_add(location=cam_loc)
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = lens_mm
    cam.data.clip_start = 1.0
    cam.data.clip_end = 6000.0

    fwd = (target - cam_loc).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    scene.camera = cam

    scene.render.resolution_x = rx
    scene.render.resolution_y = ry
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.18

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = False
    bpy.ops.render.render(write_still=True)
    print(f"rendered {out_path}")
    bpy.data.objects.remove(cam, do_unlink=True)


def _stitch_2x2(panels: list[str], out_path: str, pw: int, ph: int) -> None:
    ow, oh = pw * 2, ph * 2
    out = np.zeros((oh, ow, 4), dtype=np.float32)
    offsets = [(0, ph), (pw, ph), (0, 0), (pw, 0)]
    for p_path, (ox, oy) in zip(panels, offsets):
        im = bpy.data.images.load(p_path, check_existing=False)
        arr = np.array(im.pixels[:], dtype=np.float32).reshape(ph, pw, 4)
        out[oy : oy + ph, ox : ox + pw] = arr
        bpy.data.images.remove(im)
    out[:, pw - 2 : pw + 2] = (0.08, 0.11, 0.16, 1.0)
    out[ph - 2 : ph + 2, :] = (0.08, 0.11, 0.16, 1.0)
    sheet = bpy.data.images.new("views_sheet", ow, oh, alpha=False)
    sheet.pixels.foreach_set(out.ravel())
    sheet.file_format = "PNG"
    sheet.filepath_raw = out_path
    sheet.save()
    bpy.data.images.remove(sheet)
    print(f"stitched {out_path} ({ow}x{oh})")


def render_previews() -> None:
    scene = bpy.context.scene
    helpers = _setup_preview_lighting(scene)
    test_mtn = _build_test_mountain()
    datum = _build_datum_plane()

    # 1. Hero 3/4 rider's-eye view EMBEDDED in the sloped snow-and-granite test mountain
    datum.hide_render = True
    test_mtn.hide_render = False
    _render_view(
        scene,
        cam_loc=Vector((270.0, 260.0, 20.0)),
        target=Vector((-8.0, -14.0, 62.0)),
        lens_mm=32.0,
        rx=1600,
        ry=900,
        out_path=os.path.join(PREVIEW_DIR, "pp_mount_penguin_hero.png"),
        samples=32,
    )

    # 2. 4-panel verification sheet:
    #    TL: Front view embedded in mountain slope
    #    TR: 3/4 Right view embedded in mountain slope
    #    BL: 3/4 Left view embedded in mountain slope
    #    BR: Standalone unembedded cliff silhouette with translucent Z=0 datum plane
    pw, ph = 900, 540
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_p{i}.png") for i in range(4)]

    for p_path, loc, tgt, lens in [
        (tmp[0], Vector((0.0, 390.0, 40.0)),    Vector((0.0, -12.0, 64.0)), 34.0),
        (tmp[1], Vector((285.0, 245.0, 44.0)),  Vector((-6.0, -12.0, 62.0)), 32.0),
        (tmp[2], Vector((-285.0, 245.0, 44.0)), Vector((6.0, -12.0, 62.0)),  32.0),
    ]:
        _render_view(scene, loc, tgt, lens, pw, ph, p_path, samples=20)

    test_mtn.hide_render = True
    datum.hide_render = False
    _render_view(
        scene,
        cam_loc=Vector((330.0, 195.0, 30.0)),
        target=Vector((0.0, -18.0, 48.0)),
        lens_mm=30.0,
        rx=pw,
        ry=ph,
        out_path=tmp[3],
        samples=20,
    )

    _stitch_2x2(tmp, os.path.join(PREVIEW_DIR, "pp_mount_penguin_views.png"), pw, ph)
    for p_path in tmp:
        if os.path.isfile(p_path):
            os.remove(p_path)

    for ob in helpers + [test_mtn, datum]:
        bpy.data.objects.remove(ob, do_unlink=True)


def main() -> int:
    clear_scene()
    tex_path = paint_rock_texture(TEX_DIR)
    obj, face_regions = build_mount_penguin()
    assign_uvs(obj)
    paint_vertex_colors(obj, face_regions)
    obj.data.materials.clear()
    obj.data.materials.append(make_material(tex_path))

    gltf_path = export_gltf(obj)
    inspect_gltf(gltf_path)
    render_previews()
    print("PP_MOUNT_PENGUIN_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
