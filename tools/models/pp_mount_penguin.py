# SPDX-License-Identifier: CC0-1.0
"""Procedural Hero Landmark: Mount Penguin (`pp_mount_penguin.gltf`).

Authors a monumental, smooth-shaded natural alpine granite mountain peak whose
summit crag naturally resembles a proud penguin head — Mount Rushmore carved by
glaciers and alpine wind (matching `docs/img/art/concept-high-viaduct-mount-penguin.jpg`,
`docs/art-direction.md`, and `docs/blender-assets.md`):

- **Natural mountain-feature architecture (ZERO literal tuxedo paint, ZERO cartoon
  puffy shoulders):**
  - Left-side (`world +X`, sunlit in-game) grand sweeping snow-blanketed alpine
    mountain ridge rising continuously at ~38-42° into the nape and snow-capped
    crown dome.
  - Right-front (`+48°` 3/4 gaze toward viewer's right, `-X/+Y`) monumental
    carved-granite penguin summit crag (~half the visible peak height!) with a
    bold granite beak overhang breaking the right skyline cleanly against the sky,
    a deep sheer throat undercut, overhanging alpine brow crag, dark recessed
    eye-alcove cliff niche, and a sheer steep granite breast cliff plunging into
    concave alpine talus slopes (`-85 m` buried bedrock skirt, zero overhang!).
- **Smooth shading by default + planar cleaved alpine granite:**
  - `f.smooth = True` across the entire surface + gentle volume-preserving Taubin
    polish on the lower/mid mountain + selective `EdgeSplit` (`split_angle = 42°`)
    and explicit sharp edges ONLY along the beak mouth cleft, upper culmen crest,
    and `-85 m` flat bottom cap.
  - Planar geological cleavage facets, dipping granite strata ledges, and
    concave alpine glacial arêtes/couloirs — ZERO spherical Play-Doh dimples,
    ZERO silk circus-tent smoothness, ZERO raw low-poly triangle confetti!
- **Calibrated for 3.5 km in-game alpine distance fog:**
  - High-contrast natural snowfields (`sRGB ~0.94`) vs cool blue-slate granite
    cliffs (`sRGB ~0.24..0.63`) matched to `pp_massif_*` and `alpine.json`.
- Single opaque, single-sided matte material (`Rock`, roughness 0.96, metallic 0.0,
  specular 0.0) backed by `../textures/mount_penguin_rock.png` (neutral 1024x1024
  matte mineral grain, mean sRGB ~0.940, also shared by `pp_massifs.py`).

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
TEX_NAME = "mount_penguin_rock.png"
TEX_MEAN_SRGB = 0.940

# Head & peak gaze: turned +48° toward viewer's RIGHT (-X, +Y in Blender) so:
# - the stout carved-granite beak prow breaks the RIGHT skyline cleanly (matching
#   `concept-high-viaduct-mount-penguin.jpg`), AND
# - the sweeping snow-blanketed LEFT mountain ridge (+X) catches full morning
#   sunlight in-game (`alpine-ride.png`) while carving dramatic chiaroscuro across
#   the granite cheek, brow crag, eye alcove, and throat overhang!
HEAD_YAW_RAD = math.radians(48.0)

Z_MIN = -85.0
Z_MAX = 152.0

# Vertex region tags
VTAG_BODY = 0
VTAG_BEAK_UPPER = 1
VTAG_BEAK_LOWER = 2
VTAG_BEAK_MOUTH = 3

# High-Contrast Natural Alpine Travel-Poster Palette (sRGB, luma 0.22..0.95)
# Harmonized with `pp_massif_*`, `alpine.json`, and `concept-high-viaduct-mount-penguin.jpg`
COL_SNOW_LIT = np.array([0.944, 0.962, 0.982])     # #F1F5FA blazing sunlit alpine snow
COL_SNOW_MID = np.array([0.842, 0.890, 0.942])     # #D7E3F0 clean glacial snow midtone
COL_SNOW_SHADE = np.array([0.670, 0.758, 0.858])   # #ABC1DB cool alpine snow shadow

COL_GRANITE_HI = np.array([0.558, 0.602, 0.658])   # #8E9AA8 sunlit carved alpine granite
COL_GRANITE_MID = np.array([0.428, 0.476, 0.538])  # #6D7989 alpine granite cliff midtone
COL_GRANITE_DK = np.array([0.288, 0.340, 0.412])   # #495769 steep shaded granite cliff
COL_GRANITE_SHD = np.array([0.222, 0.274, 0.350])  # #394659 deep cliff overhang shadow
COL_EYE_NICHE = np.array([0.184, 0.236, 0.312])    # #2F3C50 dark carved eye-alcove niche (luma ~0.23)
COL_TALUS = np.array([0.268, 0.332, 0.354])        # #44555A lower pine-slate mountain base

COL_BEAK_TOP = np.array([0.885, 0.918, 0.956])     # frosted sunlit snow/granite beak crest
COL_BEAK_SIDE = np.array([0.348, 0.398, 0.468])    # chiseled blue-slate granite beak flank
COL_BEAK_UNDER = np.array([0.204, 0.256, 0.332])   # deep shadow overhang beneath lower beak


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def sstep_np(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0 + 1e-12), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def quintic_step_np(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0 + 1e-12), 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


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
    """Smooth low-frequency 3-octave 3D value noise with quintic C2 interpolation."""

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
        0.66 * _vnoise(x, y, z, salt)
        + 0.25 * _vnoise(x * 2.03 + 3.1, y * 2.03 - 1.7, z * 2.03 + 5.3, salt + 11.7)
        + 0.09 * _vnoise(x * 4.07 - 2.3, y * 4.07 + 4.9, z * 4.07 - 3.1, salt + 29.3)
    )


def _smooth_abs_np(x: np.ndarray, eps: float = 0.04) -> np.ndarray:
    """C-infinity beveled absolute value (sharp rock ridge with smooth rounded crest)."""
    return np.sqrt(x * x + eps * eps) - eps


def _alpine_cliff_cleavage_np(
    x: np.ndarray,
    y: np.ndarray,
    z: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Steep vertical/diagonal alpine granite cliff dihedrals & pillars (ZERO zebra stripes!).

    Uses vertically-stretched multi-scale smooth-beveled ridge noise (`1 - sqrt(n^2 + eps)`)
    so every fracture runs steeply down the cliff walls like real alpine granite
    (Matterhorn / El Capitan / Mount Rushmore), with silky smooth-beveled rock edges
    and ZERO horizontal cake layers or round Play-Doh dimples!

    Returns:
      disp       : sculpted granite cliff dihedral displacement in [-1.0, +1.0]
      ridge_mask : [0, 1] exposure along granite rock ribs (sheds snow!)
    """
    # Gentle diagonal geological tilt (following the sweeping left alpine ridge)
    tx = x + 0.16 * z
    ty = y - 0.10 * z
    tz = z * 0.36  # vertical cliff stretch -> tall monumental granite pillars & dihedrals!

    # Broad ~60 m primary granite cliff dihedral planes
    n1 = fbm3_np(tx * 0.017, ty * 0.017, tz * 0.017, 17.3) * 2.0 - 1.0
    r1 = 1.0 - _smooth_abs_np(n1, eps=0.042)  # [0..1] crisp smooth-beveled granite rib!

    # Secondary ~32 m sculpted rock buttress fluting
    n2 = fbm3_np(tx * 0.031 + 5.7, ty * 0.031 - 3.9, tz * 0.031 + 2.1, 43.9) * 2.0 - 1.0
    r2 = 1.0 - _smooth_abs_np(n2, eps=0.055)

    # Subtle tilted planar rock-wall lean (non-periodic! single gentle macro bevel)
    n3 = fbm3_np(x * 0.011 - 4.1, y * 0.011 + 6.3, z * 0.008, 71.2) - 0.5

    combined = 0.62 * r1 + 0.38 * r2
    disp = (combined - 0.58) * 1.60 + n3 * 0.55
    ridge_mask = np.clip(sstep_np(0.50, 0.86, combined), 0.0, 1.0)
    return disp, ridge_mask


def _concave_arete_np(
    ang: np.ndarray,
    center: np.ndarray | float,
    half_width: float,
    bevel: float = 0.025,
) -> np.ndarray:
    """Concave Matterhorn-style alpine granite buttress ridge (zero puffy convex tubes!)."""
    d = np.arctan2(np.sin(ang - center), np.cos(ang - center))
    u = _smooth_abs_np(d, bevel) / half_width
    # Concave exponential decay: proud crisp arête crest + sweeping concave gullies beside it!
    return np.exp(-1.60 * u) / (1.0 + 0.55 * u * u)


# ---------------------------------------------------------------------------
# Neutral Matte Mineral Texture (`mount_penguin_rock.png`, mean sRGB ~0.940)
# ---------------------------------------------------------------------------


def _periodic_vnoise_2d(uu: np.ndarray, vv: np.ndarray, period: int, salt: float) -> np.ndarray:
    x = uu * period
    y = vv * period
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    tx = x - ix
    ty = y - iy
    sx = tx * tx * (3.0 - 2.0 * tx)
    sy = ty * ty * (3.0 - 2.0 * ty)
    ix0, iy0 = ix % period, iy % period
    ix1, iy1 = (ix0 + 1) % period, (iy0 + 1) % period

    def h2(a, b):
        v = np.sin(a * 127.1 + b * 311.7 + salt * 41.3) * 43758.5453123
        return v - np.floor(v)

    c00, c10 = h2(ix0, iy0), h2(ix1, iy0)
    c01, c11 = h2(ix0, iy1), h2(ix1, iy1)
    return (c00 + (c10 - c00) * sx) * (1.0 - sy) + (c01 + (c11 - c01) * sx) * sy


def generate_rock_texture(out_dir: str) -> str:
    """Write seamless 1024x1024 neutral matte alpine rock grain (mean sRGB ~0.940).

    Shared with `pp_massifs.py` so keep neutral mean sRGB calibrated to 0.940.
    """
    os.makedirs(out_dir, exist_ok=True)
    n = 1024
    g = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(g, g)

    broad = (
        0.54 * _periodic_vnoise_2d(uu, vv, 4, 3.1)
        + 0.32 * _periodic_vnoise_2d(uu, vv, 8, 9.7)
        + 0.14 * _periodic_vnoise_2d(uu, vv, 16, 17.3)
    )
    med = 0.65 * _periodic_vnoise_2d(uu, vv, 16, 23.4) + 0.35 * _periodic_vnoise_2d(uu, vv, 32, 41.9)
    warp = _periodic_vnoise_2d(uu, vv, 6, 55.2) * 0.08
    strata = np.sin((vv + warp) * math.tau * 4.0) * 0.5 + 0.5

    val = 0.908 + 0.044 * broad + 0.018 * med + 0.010 * (strata - 0.5)
    val = val + (TEX_MEAN_SRGB - float(val.mean()))

    rgba = np.empty((n, n, 4), dtype=np.float32)
    rgba[..., 0] = np.clip(val * 0.996, 0.880, 0.988)
    rgba[..., 1] = np.clip(val * 1.000, 0.884, 0.991)
    rgba[..., 2] = np.clip(val * 1.005, 0.888, 0.995)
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
# Monumental Natural Alpine Rushmore Peak + Carved Granite Penguin Summit
# ---------------------------------------------------------------------------

N_ANG = 160

# 84 vertical rings from Z = -85.0 m (deep concave flaring mountain apron)
# to Z = +152.0 m (rounded snow-capped summit crown dome)
Z_LEVELS = (
    # Deep concave mountain-insertion apron (-85..0 m): 12 rings
    [-85.0, -76.0, -67.0, -58.0, -49.0, -40.5, -32.5, -25.0, -18.0, -11.5, -5.5, 0.0]
    # Dramatic asymmetric alpine granite cliff & left snow shoulder ridge (0..64 m): 20 rings
    + [3.2, 6.4, 9.6, 12.8, 16.0, 19.2, 22.4, 25.6, 28.8, 32.0,
       35.2, 38.4, 41.6, 44.8, 48.0, 51.2, 54.4, 57.6, 60.8, 64.0]
    # Throat overhang undercut, sheer breast cliff & chiseled granite cheeks (67..88 m): 8 rings
    + [67.0, 70.0, 73.0, 76.0, 79.0, 82.0, 85.0, 88.0]
    # Monumental stout granite beak socket (90.5..118.0 m): 13 rings
    + [90.5, 93.0, 95.5, 98.0, 100.5, 103.0, 105.5, 108.0, 110.5, 112.8,
       114.8, 116.5, 118.0]
    # Deep carved eye-alcove cliff niche & overhanging granite brow crag (119.5..134.5 m): 12 rings
    + [119.5, 121.0, 122.4, 123.8, 125.2, 126.6, 128.0, 129.4, 130.8, 132.1,
       133.3, 134.5]
    # True spherical-tangent rounded snow crown dome (135.7..151.92 m): 19 rings
    + [135.7, 136.9, 138.1, 139.2, 140.3, 141.3, 142.3, 143.2, 144.1, 144.9,
       145.7, 146.45, 147.15, 147.8, 148.4, 149.0, 149.6, 150.25, 150.9, 151.5,
       151.92]
)

# Stout monumental granite beak socket indices in Z_LEVELS:
# Z_LEVELS[40] = 90.5 m (lower jaw overhang) .. Z_LEVELS[52] = 118.0 m (upper culmen root)
BEAK_BOT_RING = 40   # Z = 90.5 m
BEAK_TOP_RING = 52   # Z = 118.0 m -> bold 27.5 m tall monumental granite beak root!
BEAK_HALF_J = 12     # 24 angular spans around head front (phi_h in [-27..+27 deg])

# Concave alpine granite buttress arêtes in head-local azimuth `ang_h`
# Recall with HEAD_YAW = +48°:
#   ang_h =  0.00 -> front-right beak & sheer breast cliff (-X, +Y)
#   ang_h = +1.05 -> front-left Rushmore cheek cliff facing rider (+X, +Y)
#   ang_h = +2.45 -> GRAND SWEEPING SUNLIT LEFT ALPINE RIDGE (world +X!)
#   ang_h = -2.20 -> steep dark right-rear alpine mountain buttress (-X, -Y)
# (angle_rad, linear_twist, s_curve, half_width, amplitude)
ALPINE_ARETES = [
    (0.00,   0.03, -0.02, 0.22, 14.0),    # bold vertical front cliff prow under beak
    (0.46,   0.08, -0.04, 0.20, 15.0),    # right-cheek vertical granite pillar
    (0.92,   0.10, -0.05, 0.24, 22.0),    # front-left granite cliff rib
    (1.42,   0.12,  0.06, 0.26, 28.0),    # sweeping sunlit left-flank glacier buttress
    (1.94,   0.05, -0.04, 0.28, 30.0),    # upper left snowfield granite sub-ridge
    (2.42,  -0.08,  0.05, 0.44, 48.0),    # GRAND LEFT ALPINE SHOULDER RIDGE (+X, sunlit!)
    (3.04,   0.06, -0.04, 0.34, 26.0),    # rear-left snowfield ridge merging into range
    (-2.32, -0.10,  0.05, 0.32, 24.0),    # right-rear dark alpine massif spur
    (-1.52, -0.06,  0.03, 0.26, 18.0),    # right flank steep granite pillar
    (-0.86, -0.08, -0.04, 0.24, 18.0),    # right-front sheer cliff buttress under beak
]

# Asymmetric rocky alpine shoulder gendarmes (lower/mid flanks only!)
# (ang_h, z_center, z_spread, half_width, amp)
FLANK_GENDARMES = [
    (2.34,  42.0, 38.0, 0.46, 40.0),      # iconic sweeping mid-left alpine snow shoulder!
    (1.62,  18.0, 28.0, 0.30, 22.0),      # left-front stepped granite spur
    (0.94,   2.0, 24.0, 0.26, 16.0),      # front-left lower cliff footing
    (-1.05,  8.0, 24.0, 0.26, 16.0),      # right-side cliff buttress footing
    (-2.30, 20.0, 28.0, 0.34, 22.0),      # rear-right mountain shoulder
]


def _evaluate_shell_grid() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Sculpt ONE continuous, monumental natural alpine granite peak whose summit IS Mount Penguin.

    - True spherical crown dome (`sqrt(1 - u^2)` -> ZERO Hershey-Kiss nipple & ZERO beret crease!).
    - Asymmetric alpine mountain massif: sweeping snow-blanketed LEFT ridge (+X) rising
      grandly into the nape vs sheer steep carved granite breast cliff under the beak!
    - Concave alpine skirt flaring cleanly into `-85 m` so it seats seamlessly into the
      host horizon mountain with ZERO mushroom overhang!
    - Planar cleaved alpine granite rock walls + dipping strata ledges (ZERO Play-Doh dimples!).

    Returns `(x, y, z, rock_ridge_mask, couloir_mask)`.
    """
    z_arr = np.array(Z_LEVELS, dtype=np.float64)[:, None]  # (R, 1)
    j_arr = np.arange(N_ANG, dtype=np.float64)[None, :]    # (1, A)
    phi_h = (math.tau / N_ANG) * j_arr                     # 0 at beak gaze (+hy)

    shx = np.sin(phi_h)
    chy = np.cos(phi_h)
    ang_h = np.arctan2(shx, chy)
    abs_ang_h = np.abs(ang_h)
    side_h = np.where(shx >= 0.0, 1.0, -1.0)

    # ------------------------------------------------------------------
    # 1. Monumental Penguin Summit Crag + Asymmetric Concave Alpine Mountain
    #    ZERO piecewise kink, ZERO Hershey-Kiss apex pinch, ZERO mushroom bell!
    # ------------------------------------------------------------------
    # True spherical arch from z = 98 m to Z_MAX = 152 m overlapped with d_mtn ending at z = 132 m:
    #   dr/dz increases monotonically all the way up the skull -> ZERO headband/inflection ring!
    u_dome = np.clip((z_arr - 98.0) / (Z_MAX - 98.0), 0.0, 1.0)
    crown_env = np.sqrt(np.maximum(0.0, 1.0 - (u_dome ** 2.15)))

    # Concave alpine mountain slope flaring smoothly below z = 132 m down to Z_MIN = -85 m:
    d_mtn = np.clip((132.0 - z_arr) / (132.0 - Z_MIN), 0.0, 1.0)
    flare_side = d_mtn ** 1.78
    flare_front = d_mtn ** 2.30     # sheer dramatic carved granite breast cliff under beak!
    flare_back = d_mtn ** 1.50      # sweeping grand snow-draped back-left alpine mountain ridge!

    # Bold monumental head (~96-108 m wide, ~half the visible peak height!)
    rx_base = 50.0 * crown_env + 96.0 * flare_side
    ryf_base = 53.0 * crown_env + 62.0 * flare_front
    ryb_base = 58.0 * crown_env + 128.0 * flare_back

    # Strong natural alpine asymmetry matching `concept-high-viaduct-mount-penguin.jpg`:
    #   - Left alpine shoulder (`ang_h ~ +2.1..+2.9`, world +X) sweeps grandly outward!
    #   - Right cliff (`ang_h ~ -1.2..0.0`, world -X) stays steeper & sheerer!
    left_ridge_dir = np.exp(-((np.arctan2(np.sin(ang_h - 2.38), np.cos(ang_h - 2.38)) / 0.88) ** 2))
    asym_left = 1.0 + 0.34 * left_ridge_dir * (d_mtn ** 1.15)
    rx = rx_base * asym_left
    ry = np.where(chy >= 0.0, ryf_base, ryb_base * (1.0 + 0.14 * left_ridge_dir * d_mtn))

    # Noble slight forward poise of the granite head crag over the sheer breast cliff
    hy_shift = (
        10.5 * sstep_np(20.0, 108.0, z_arr) * (1.0 - 0.55 * (u_dome ** 1.5))
        - 5.5 * (u_dome ** 1.6)
    )

    hx = shx * rx
    hy = chy * ry + hy_shift * (1.0 - 0.50 * flare_side)

    # ------------------------------------------------------------------
    # 2. Concave Alpine Granite Arêtes, Glacial Couloirs & Shoulder Gendarmes
    #    Scoped cleanly off the carved Rushmore face and smooth snow crown!
    # ------------------------------------------------------------------
    face_protect = (
        sstep_np(72.0, 96.0, z_arr)
        * (1.0 - sstep_np(0.95, 1.55, abs_ang_h))
    )
    crown_protect = sstep_np(122.0, 140.0, z_arr)
    flank_env = (1.0 - 0.94 * face_protect) * (1.0 - crown_protect) * (d_mtn ** 0.85)

    ridge_sum = np.zeros_like(hx)
    for a0, tw1, tw2, hw, amp in ALPINE_ARETES:
        a_cur = a0 + tw1 * d_mtn + tw2 * np.sin(d_mtn * math.pi)
        ridge_sum += amp * _concave_arete_np(ang_h, a_cur, hw, bevel=0.024)

    # Concave glacial couloirs scooped BETWEEN major arêtes (catches bright alpine snow!)
    couloir_raw = np.clip(1.0 - ridge_sum / 24.0, 0.0, 1.0)
    couloir_scoop = -9.5 * (couloir_raw ** 1.6) * flank_env

    gendarme_sum = np.zeros_like(hx)
    for ga, gz, gsp, ghw, gamp in FLANK_GENDARMES:
        z_prof = np.exp(-(((z_arr - gz) / np.where(z_arr > gz, gsp * 0.55, gsp * 1.15)) ** 2))
        gendarme_sum += gamp * _concave_arete_np(ang_h, ga, ghw, bevel=0.028) * z_prof

    r_xy = np.hypot(hx, hy)
    inv_r = 1.0 / np.maximum(r_xy, 1e-3)
    macro_disp = (ridge_sum * flank_env) + couloir_scoop + gendarme_sum * (1.0 - crown_protect)
    hx = hx + (hx * inv_r) * macro_disp
    hy = hy + (hy * inv_r) * macro_disp

    # ------------------------------------------------------------------
    # 3. Monumental Rushmore / Natural Cliff Penguin Facial Architecture
    #    Bold enough to read unmistakably at 3.5 km distance!
    # ------------------------------------------------------------------
    # (a) Clean sheer granite throat undercut directly beneath the beak (noble cliff wall, NOT a hole!)
    throat_v = np.exp(-(((z_arr - 81.5) / 10.5) ** 2))
    throat_h = np.exp(-(np.abs(abs_ang_h / 0.58) ** 1.8))
    hy -= 7.2 * throat_v * throat_h

    # (b) Broad chiseled granite cheek-planes sloping steeply down into front cliff ribs
    cheek_v = np.exp(-(((z_arr - 103.5) / 12.0) ** 2))
    cheek_h = np.exp(-(((abs_ang_h - 0.68) / 0.34) ** 2))
    hx += side_h * 5.6 * cheek_v * cheek_h
    hy += 4.5 * cheek_v * cheek_h

    # (c) Deep, dramatic carved granite eye-alcove cliff niche beneath the brow overhang
    #     Broad & deeply shadowed so it reads like Mount Rushmore even at 3.5 km!
    eye_cz = 123.5 + 1.4 * (abs_ang_h - 0.58)
    eye_v = np.exp(-(((z_arr - eye_cz) / 3.9) ** 2))
    eye_h = np.exp(-(((abs_ang_h - 0.58) / 0.24) ** 2))
    eye_pupil = np.exp(-(((z_arr - (eye_cz - 0.4)) / 1.8) ** 2)) * np.exp(-(((abs_ang_h - 0.58) / 0.11) ** 2))
    eye_depth = 12.0 * eye_v * eye_h - 2.0 * eye_pupil
    hx -= side_h * eye_depth * 0.48
    hy -= eye_depth * 0.88

    # (d) Proud overhanging alpine granite brow crag (front-only, ZERO wraparound beret!)
    brow_cz = 130.0 + 1.4 * np.exp(-(((abs_ang_h - 0.56) / 0.26) ** 2))
    brow_v = np.exp(-(((z_arr - brow_cz) / 3.8) ** 2))
    brow_h = (
        0.58 * np.exp(-((abs_ang_h / 0.30) ** 2))
        + 1.00 * np.exp(-(((abs_ang_h - 0.56) / 0.26) ** 2))
    ) * (1.0 - sstep_np(0.76, 0.98, abs_ang_h))
    brow_m = brow_v * brow_h
    hx += side_h * 2.4 * brow_m * sstep_np(0.12, 0.46, abs_ang_h)
    hy += 7.8 * brow_m

    # (e) Broad stone forehead bridge flowing cleanly into the stout granite beak root
    bridge_v = np.exp(-(((z_arr - 120.5) / 5.4) ** 2))
    bridge_h = np.exp(-((abs_ang_h / 0.30) ** 2))
    hy += 6.0 * bridge_v * bridge_h

    # Rotate cleanly into world space (+48° gaze toward viewer's RIGHT!)
    cy_r = math.cos(HEAD_YAW_RAD)
    sy_r = math.sin(HEAD_YAW_RAD)
    x = hx * cy_r - hy * sy_r
    y = hx * sy_r + hy * cy_r
    z = np.broadcast_to(z_arr, x.shape).copy()

    # ------------------------------------------------------------------
    # 4. Steep Vertical/Diagonal Alpine Granite Cliff Dihedrals & Pillars!
    #    ZERO horizontal zebra stripes, ZERO spherical Play-Doh dimples!
    # ------------------------------------------------------------------
    top_fade = 1.0 - sstep_np(140.0, Z_MAX, z)
    # Full bold granite pillars & fracture ribs on the mountain flanks & lower breast wall;
    # restrained chiseled stone relief (18%) on cheeks/nape; silky wind-swept snow crown!
    slab_env = np.clip((1.0 - 0.80 * face_protect) * (1.0 - 0.92 * crown_protect), 0.10, 1.0) * top_fade

    cleave_disp, rock_ridge_mask = _alpine_cliff_cleavage_np(x, y, z)
    # Broad wind-swept snow undulation on the snow-blanketed crown & upper shoulder
    snow_drift = (fbm3_np(x * 0.013, y * 0.013, z * 0.013, 61.3) - 0.5) * 1.8 * crown_protect * top_fade

    rad_w = np.hypot(x, y)
    inv_rw = 1.0 / np.maximum(rad_w, 1e-3)
    tot_disp = (11.5 * cleave_disp * slab_env) + snow_drift
    x = x + (x * inv_rw) * tot_disp
    y = y + (y * inv_rw) * tot_disp

    # Gentle vertical relief on lower/mid flanks only (strictly monotonic above Z=100 m -> ZERO head crease!)
    z_disp = (
        (2.0 * cleave_disp * slab_env)
        * sstep_np(Z_MIN + 6.0, Z_MIN + 24.0, z)
        * (1.0 - sstep_np(72.0, 100.0, z))
    )
    z = np.maximum(Z_MIN, z + z_disp)
    z[0, :] = Z_MIN

    couloir_mask = np.clip(couloir_raw * (1.0 - rock_ridge_mask * 0.55), 0.0, 1.0)
    return x, y, z, rock_ridge_mask, couloir_mask


# ---------------------------------------------------------------------------
# Smooth Outward-Wound Watertight Mesh + Stout Monumental Granite Beak Prow
# ---------------------------------------------------------------------------


def _add_tri(bm, v0, v1, v2, out_hint: Vector, smooth: bool = True):
    if v0 == v1 or v1 == v2 or v2 == v0:
        return None
    n = (v1.co - v0.co).cross(v2.co - v0.co)
    if n.length_squared < 1e-8:
        return None
    verts = (v0, v1, v2) if n.dot(out_hint) >= 0.0 else (v0, v2, v1)
    try:
        f = bm.faces.new(verts)
        f.smooth = smooth
        return f
    except ValueError:
        return None


def _add_quad(bm, v00, v10, v11, v01, out_hint: Vector, flip: bool = False, smooth: bool = True):
    if not flip:
        _add_tri(bm, v00, v10, v11, out_hint, smooth=smooth)
        _add_tri(bm, v00, v11, v01, out_hint, smooth=smooth)
    else:
        _add_tri(bm, v00, v10, v01, out_hint, smooth=smooth)
        _add_tri(bm, v10, v11, v01, out_hint, smooth=smooth)


def _taubin_polish_body(bm: bmesh.types.BMesh, tag_layer, iterations: int = 1) -> None:
    """Ultra-light volume-preserving Taubin polish preserving crisp granite arêtes."""
    lam, mu = 0.14, -0.15
    # Protect beak, throat, eye niches, brow crag, crown pole, and flat Z_MIN skirt rim!
    movable = [
        v for v in bm.verts
        if v[tag_layer] == VTAG_BODY
        and (Z_MIN + 4.0) < v.co.z < 110.0
    ]
    for _ in range(iterations):
        for factor in (lam, mu):
            offsets = {}
            for v in movable:
                nbs = [e.other_vert(v).co for e in v.link_edges]
                if not nbs:
                    continue
                avg = sum(nbs, Vector((0.0, 0.0, 0.0))) / len(nbs)
                # Keep Z nearly untouched so dipping strata shelves stay crisp!
                d = (avg - v.co) * factor
                offsets[v] = Vector((d.x, d.y, d.z * 0.35))
            for v, d in offsets.items():
                v.co += d


def build_mount_penguin_mesh() -> bpy.types.Mesh:
    """Construct smooth-shaded, watertight Mount Penguin mesh with monumental granite beak."""
    x, y, z, rock_ridge_mask, couloir_mask = _evaluate_shell_grid()
    n_rings, n_ang = x.shape

    bm = bmesh.new()
    tag_layer = bm.verts.layers.int.new("pp_region")
    ridge_layer = bm.verts.layers.float.new("pp_ridge")
    couloir_layer = bm.verts.layers.float.new("pp_couloir")

    ring_verts: list[list[bmesh.types.BMVert]] = []
    for i in range(n_rings):
        row = []
        for j in range(n_ang):
            v = bm.verts.new(Vector((float(x[i, j]), float(y[i, j]), float(z[i, j]))))
            v[tag_layer] = VTAG_BODY
            v[ridge_layer] = float(rock_ridge_mask[i, j])
            v[couloir_layer] = float(couloir_mask[i, j])
            row.append(v)
        ring_verts.append(row)

    # Crown summit apex (rounded snow dome peak) & flat buried bedrock base center
    crown_apex = bm.verts.new(Vector((float(x[-1].mean()), float(y[-1].mean()), Z_MAX)))
    crown_apex[tag_layer] = VTAG_BODY
    crown_apex[ridge_layer] = 0.0
    crown_apex[couloir_layer] = 0.3
    base_center = bm.verts.new(Vector((float(x[0].mean()), float(y[0].mean()), Z_MIN)))
    base_center[tag_layer] = VTAG_BODY
    base_center[ridge_layer] = 0.5
    base_center[couloir_layer] = 0.0

    # Beak socket bounds on the shell grid
    beak_js = {(j % n_ang) for j in range(-BEAK_HALF_J, BEAK_HALF_J)}

    # 1. Shell quads (smooth shaded everywhere, leaving open beak socket)
    for i in range(n_rings - 1):
        for j in range(n_ang):
            jn = (j + 1) % n_ang
            if BEAK_BOT_RING <= i < BEAK_TOP_RING and j in beak_js:
                continue
            v00 = ring_verts[i][j]
            v10 = ring_verts[i][jn]
            v11 = ring_verts[i + 1][jn]
            v01 = ring_verts[i + 1][j]
            mid = (v00.co + v10.co + v11.co + v01.co) * 0.25
            out = Vector((mid.x, mid.y, (mid.z - 50.0) * 0.30))
            _add_quad(bm, v00, v10, v11, v01, out, flip=((i + j) % 2 == 1), smooth=True)

    # 2. Smooth snow-dome crown cap (upward normal +Z)
    top_row = ring_verts[-1]
    for j in range(n_ang):
        jn = (j + 1) % n_ang
        _add_tri(bm, top_row[j], top_row[jn], crown_apex, Vector((0.0, 0.0, 1.0)), smooth=True)

    # 3. Flat buried bedrock cap at Z = Z_MIN (downward normal -Z, crisp base edge)
    bot_row = ring_verts[0]
    for j in range(n_ang):
        jn = (j + 1) % n_ang
        _add_tri(bm, bot_row[jn], bot_row[j], base_center, Vector((0.0, 0.0, -1.0)), smooth=False)

    # ------------------------------------------------------------------
    # 4. Monumental Carved-Granite Beak Prow (Extruded Seamlessly from Socket!)
    #    Thick, proud alpine granite crag beak (~27.5 m tall root, ~45 m projection)
    #    with crisp upper culmen crest, carved central mouth cleft, & deep overhang!
    # ------------------------------------------------------------------
    ring_k = []
    # Top edge of socket: right (-BEAK_HALF_J) -> left (+BEAK_HALF_J)
    for k in range(-BEAK_HALF_J, BEAK_HALF_J + 1):
        ring_k.append((ring_verts[BEAK_TOP_RING][k % n_ang], 1.0, k / BEAK_HALF_J))
    # Left edge descending
    for i in range(BEAK_TOP_RING - 1, BEAK_BOT_RING - 1, -1):
        u_v = (i - BEAK_BOT_RING) / (BEAK_TOP_RING - BEAK_BOT_RING)
        ring_k.append((ring_verts[i][BEAK_HALF_J % n_ang], 2.0 * u_v - 1.0, 1.0))
    # Bottom edge: left -> right
    for k in range(BEAK_HALF_J - 1, -BEAK_HALF_J - 1, -1):
        ring_k.append((ring_verts[BEAK_BOT_RING][k % n_ang], -1.0, k / BEAK_HALF_J))
    # Right edge ascending
    for i in range(BEAK_BOT_RING + 1, BEAK_TOP_RING):
        u_v = (i - BEAK_BOT_RING) / (BEAK_TOP_RING - BEAK_BOT_RING)
        ring_k.append((ring_verts[i][(-BEAK_HALF_J) % n_ang], 2.0 * u_v - 1.0, -1.0))

    n_b = len(ring_k)
    cy_r, sy_r = math.cos(HEAD_YAW_RAD), math.sin(HEAD_YAW_RAD)
    fwd_w = Vector((-sy_r, cy_r, 0.0)).normalized()
    right_w = Vector((cy_r, sy_r, 0.0)).normalized()
    up_w = Vector((0.0, 0.0, 1.0))

    base_center_beak = sum((v.co for v, _, _ in ring_k), Vector((0.0, 0.0, 0.0))) / n_b
    # Monumental carved-granite penguin beak tip (~44 m projection, clean proud penguin wedge!)
    beak_tip_co = base_center_beak + fwd_w * 44.0 + up_w * (-1.4)

    # 9 smooth longitudinal stations with a gentle organic rock-root flare at t=0.045
    t_stations = [0.045, 0.12, 0.24, 0.37, 0.51, 0.65, 0.78, 0.89, 0.965]
    beak_rings: list[list[bmesh.types.BMVert]] = [[v for v, _, _ in ring_k]]
    beak_mouth_indices: list[int] = []
    beak_culmen_indices: list[int] = []

    for idx_k, (_, u_vert, u_lat) in enumerate(ring_k):
        if abs(u_vert - 0.02) < 0.14 and abs(u_lat) > 0.80:
            beak_mouth_indices.append(idx_k)
        if u_vert > 0.95 and abs(u_lat) < 0.12:
            beak_culmen_indices.append(idx_k)

    for t in t_stations:
        # Organic flared granite root easing seamlessly out of cheeks into bold penguin wedge!
        root_blend = t / (t + 0.045)
        s_lat = ((1.0 - t) ** 0.84) * (1.0 + 0.025 * math.exp(-((t / 0.10) ** 2)))
        s_up = (1.0 - t) ** 0.82
        s_dn = (1.0 - t) ** 0.92
        # Clean straight-to-gently-arched penguin culmen (NO eagle/hawk hook!)
        arch_z = 1.15 * math.sin(math.pi * (t ** 0.82)) - 1.2 * (t ** 2.0)
        rock_k = math.sin(t * 7.5) * 0.24 * (1.0 - t)
        row = []
        for idx_k, (v0, u_vert, u_lat) in enumerate(ring_k):
            d0 = v0.co - base_center_beak
            lat0 = d0.dot(right_w)
            up0 = d0.dot(up_w)
            fwd0 = d0.dot(fwd_w)

            # Upper beak overhangs lower jaw subtly like a noble sculpted penguin crag
            jaw_ext = (
                2.6 * max(0.0, u_vert) * math.sin(math.pi * t)
                - 3.4 * max(0.0, -u_vert) * (t ** 0.85)
            )
            # Crisp carved shadow cleft along the beak mouth line (u_vert ~ 0.02)
            mouth_groove = math.exp(-(((u_vert - 0.02) / 0.14) ** 2)) * (0.35 + 0.65 * abs(u_lat))
            cleft_in = -2.2 * mouth_groove * math.sin(math.pi * (t ** 0.85))
            # Sculpted flat-topped upper culmen prow catching bright snow/sunlight
            culmen_ridge = (
                1.8 * math.exp(-((u_lat / 0.38) ** 2)) * max(0.0, u_vert) * (1.0 - 0.55 * t) * root_blend
            )

            s_v = s_up if u_vert >= 0.0 else s_dn
            lat_c = lat0 * s_lat + (cleft_in + rock_k) * (1.0 if lat0 >= 0.0 else -1.0)
            up_c = up0 * s_v + arch_z + culmen_ridge
            fwd_c = fwd0 * (1.0 - t) + 44.0 * (t ** 1.08) + jaw_ext

            co = base_center_beak + right_w * lat_c + up_w * up_c + fwd_w * fwd_c
            v = bm.verts.new(co)
            if mouth_groove > 0.55 and t > 0.10:
                v[tag_layer] = VTAG_BEAK_MOUTH
            elif u_vert >= -0.02:
                v[tag_layer] = VTAG_BEAK_UPPER
            else:
                v[tag_layer] = VTAG_BEAK_LOWER
            v[ridge_layer] = 0.85
            v[couloir_layer] = 0.0
            row.append(v)
        beak_rings.append(row)

    beak_tip = bm.verts.new(beak_tip_co)
    beak_tip[tag_layer] = VTAG_BEAK_UPPER
    beak_tip[ridge_layer] = 0.90
    beak_tip[couloir_layer] = 0.0

    # Stitch beak rings cleanly (smooth shaded!)
    for s in range(len(beak_rings) - 1):
        r0 = beak_rings[s]
        r1 = beak_rings[s + 1]
        c_axis = base_center_beak + fwd_w * (44.0 * (s + 0.5) / len(beak_rings))
        for k in range(n_b):
            kn = (k + 1) % n_b
            mid = (r0[k].co + r0[kn].co + r1[kn].co + r1[k].co) * 0.25
            out = (mid - c_axis) + fwd_w * 4.5
            _add_quad(bm, r0[k], r0[kn], r1[kn], r1[k], out, flip=((s + k) % 2 == 1), smooth=True)

    # Close beak tip cleanly
    last_beak = beak_rings[-1]
    for k in range(n_b):
        kn = (k + 1) % n_b
        mid = (last_beak[k].co + last_beak[kn].co + beak_tip.co) / 3.0
        out = (mid - base_center_beak) + fwd_w * 14.0
        _add_tri(bm, last_beak[k], last_beak[kn], beak_tip, out, smooth=True)

    # 5. Ultra-light volume-preserving Taubin polish on lower/mid mountain body only
    _taubin_polish_body(bm, tag_layer, iterations=1)

    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    bm.normal_update()

    # 6. Mark explicit sharp edges ONLY on the crisp beak mouth cleft, culmen crest,
    #    and flat -85 m bottom cap! Everything else uses smooth shading + selective 42° EdgeSplit.
    beak_mouth_set = set(beak_mouth_indices)
    beak_culmen_set = set(beak_culmen_indices)
    sharp_edge_pairs = set()
    for s in range(len(beak_rings) - 1):
        for idx_k in beak_mouth_set | beak_culmen_set:
            sharp_edge_pairs.add((beak_rings[s][idx_k], beak_rings[s + 1][idx_k]))
    for e in bm.edges:
        v0, v1 = e.verts[0], e.verts[1]
        if (v0, v1) in sharp_edge_pairs or (v1, v0) in sharp_edge_pairs:
            e.smooth = False
        elif abs(v0.co.z - Z_MIN) < 0.05 and abs(v1.co.z - Z_MIN) < 0.05:
            e.smooth = False
        else:
            e.smooth = True

    # Bake vertex metadata before converting to Mesh
    n_verts = len(bm.verts)
    bm.verts.index_update()
    v_tags = np.empty(n_verts, dtype=np.int32)
    v_ridges = np.empty(n_verts, dtype=np.float64)
    v_couloirs = np.empty(n_verts, dtype=np.float64)
    for v in bm.verts:
        v_tags[v.index] = v[tag_layer]
        v_ridges[v.index] = v[ridge_layer]
        v_couloirs[v.index] = v[couloir_layer]

    mesh = bpy.data.meshes.new(ASSET_NAME)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    # Triplanar-style UVs for seamless 1024x1024 mineral grain (zero seam, ~38 m repeat)
    uv_layer = mesh.uv_layers.new(name="UVMap")
    v_co = np.array([tuple(v.co) for v in mesh.vertices], dtype=np.float64)
    v_no = np.array([tuple(v.normal) for v in mesh.vertices], dtype=np.float64)
    l_vid = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    lp_co = v_co[l_vid]
    lp_no = np.abs(v_no[l_vid])
    tile = 38.0
    u_xy = lp_co[:, 0] / tile
    v_xy = lp_co[:, 1] / tile
    u_xz = lp_co[:, 0] / tile
    v_xz = lp_co[:, 2] / tile
    u_yz = lp_co[:, 1] / tile
    v_yz = lp_co[:, 2] / tile
    use_xy = (lp_no[:, 2] >= lp_no[:, 0]) & (lp_no[:, 2] >= lp_no[:, 1])
    use_xz = (~use_xy) & (lp_no[:, 1] >= lp_no[:, 0])
    uvs = np.empty((len(mesh.loops), 2), dtype=np.float32)
    uvs[:, 0] = np.where(use_xy, u_xy, np.where(use_xz, u_xz, u_yz))
    uvs[:, 1] = np.where(use_xy, v_xy, np.where(use_xz, v_xz, v_yz))
    uv_layer.data.foreach_set("uv", uvs.ravel())

    _paint_natural_rushmore_colors(mesh, v_tags, v_ridges, v_couloirs)
    return mesh


# ---------------------------------------------------------------------------
# Natural Alpine Snowfield & Carved Granite Rushmore Coloring (COLOR_0)
# ---------------------------------------------------------------------------


def _paint_natural_rushmore_colors(
    mesh: bpy.types.Mesh,
    v_tags: np.ndarray,
    v_ridges: np.ndarray,
    v_couloirs: np.ndarray,
) -> None:
    """Paint high-contrast natural alpine snow & carved granite stone (ZERO tuxedo paint!).

    Matches `concept-high-viaduct-mount-penguin.jpg` and `pp_massif_*`:
    - Blazing sunlit snow cap across the crown dome (melting organically into the rock
      brow & nape via slope + noise).
    - Grand continuous snowfield blanketing the entire sweeping LEFT alpine mountain
      shoulder (`world +X`, sunlit in-game!), pierced naturally by dark exposed
      vertical granite ribs.
    - Natural glacial snow couloirs nestled in concave gullies on mid/lower flanks.
    - Dramatic carved blue-slate alpine granite across the sheer breast cliff,
      Rushmore cheeks, overhanging brow, dark eye-alcove niche, and throat overhang.
    - Crisp frosted sunlit snow/light-granite crest along the upper beak prow so the
      penguin profile pops razor-sharp against the sky at 3.5 km distance!
    """
    coords = np.array([tuple(v.co) for v in mesh.vertices], dtype=np.float64)
    vnorms = np.array([tuple(v.normal) for v in mesh.vertices], dtype=np.float64)

    wx, wy, wz = coords[:, 0], coords[:, 1], coords[:, 2]
    nx, ny, nz = vnorms[:, 0], vnorms[:, 1], vnorms[:, 2]

    # Head-local coordinates for geometric eye-niche & throat-cave occlusion
    cy_r, sy_r = math.cos(-HEAD_YAW_RAD), math.sin(-HEAD_YAW_RAD)
    hx = wx * cy_r - wy * sy_r
    hy = wx * sy_r + wy * cy_r
    ang_h = np.arctan2(hx, hy)
    abs_ang_h = np.abs(ang_h)

    # Calibrated morning alpine sun from LEFT-FRONT-HIGH (+X, +Y, +Z), matching `alpine-ride.png`!
    sun = np.array([0.62, 0.42, 0.66])
    sun = sun / np.linalg.norm(sun)
    ndotl = np.clip(nx * sun[0] + ny * sun[1] + nz * sun[2], 0.0, 1.0)
    up_fac = np.clip(nz, 0.0, 1.0)

    # Smooth macro mineral & snow-line variation (zero horizontal striping!)
    n_mac = fbm3_np(wx * 0.015, wy * 0.015, wz * 0.015, 31.7)
    n_med = fbm3_np(wx * 0.036, wy * 0.036, wz * 0.036, 73.1)

    # ------------------------------------------------------------------
    # 1. Carved Alpine Granite Cliff Palette (with crisp Rushmore depth)
    # ------------------------------------------------------------------
    rock_sun = np.clip(
        0.54 * ndotl
        + 0.24 * up_fac
        + 0.18 * v_ridges
        + 0.10 * (n_mac - 0.5),
        0.0,
        1.0,
    )
    rock_col = np.where(
        (rock_sun < 0.50)[:, None],
        COL_GRANITE_DK[None, :] * (1.0 - (rock_sun / 0.50)[:, None])
        + COL_GRANITE_MID[None, :] * (rock_sun / 0.50)[:, None],
        COL_GRANITE_MID[None, :] * (1.0 - ((rock_sun - 0.50) / 0.50)[:, None])
        + COL_GRANITE_HI[None, :] * ((rock_sun - 0.50) / 0.50)[:, None],
    )

    # Subtle sunlit granite highlight along the overhanging brow ridge & cheek planes
    brow_hi = (
        np.exp(-(((wz - 130.5) / 3.4) ** 2))
        * np.exp(-(((abs_ang_h - 0.54) / 0.34) ** 2))
        * sstep_np(0.18, 0.72, ndotl)
    )
    rock_col = rock_col * (1.0 - 0.28 * brow_hi[:, None]) + COL_GRANITE_HI[None, :] * (0.28 * brow_hi[:, None])

    # Deep natural cliff-overhang shadow inside the carved eye alcove niche
    eye_cz = 123.5 + 1.4 * (abs_ang_h - 0.58)
    eye_shd = (
        np.exp(-(((wz - eye_cz) / 3.8) ** 2))
        * np.exp(-(((abs_ang_h - 0.58) / 0.23) ** 2))
        * (v_tags == VTAG_BODY)
    )
    rock_col = rock_col * (1.0 - 0.90 * eye_shd[:, None]) + COL_EYE_NICHE[None, :] * (0.90 * eye_shd[:, None])

    # Crisp cliff shadow tucked right under the lower beak overhang (NOT a dark oval mouth hole!)
    throat_shd = (
        np.exp(-(((wz - 85.0) / 7.8) ** 2))
        * np.exp(-((abs_ang_h / 0.44) ** 2))
        * (v_tags == VTAG_BODY)
    )
    rock_col = rock_col * (1.0 - 0.54 * throat_shd[:, None]) + COL_GRANITE_SHD[None, :] * (0.54 * throat_shd[:, None])

    # Deep ambient occlusion in steep concave cliff undercuts (nz < 0)
    overhang_shd = sstep_np(-0.02, -0.38, nz)
    rock_col = rock_col * (1.0 - 0.46 * overhang_shd[:, None]) + COL_GRANITE_SHD[None, :] * (0.46 * overhang_shd[:, None])

    # Subtle pine-slate base blend deep in the buried mountain apron (below Z = -18 m)
    talus_w = sstep_np(-12.0, -76.0, wz) * 0.58
    rock_col = rock_col * (1.0 - talus_w[:, None]) + COL_TALUS[None, :] * talus_w[:, None]

    # ------------------------------------------------------------------
    # 2. Natural Wind-Carved Alpine Snowfields (High-Contrast for 3.5 km!)
    #    ZERO painted cartoon markings — 100% physically motivated snow!
    # ------------------------------------------------------------------
    snow_lit = np.clip(0.68 * ndotl + 0.36 * up_fac + 0.08 * (n_med - 0.5), 0.0, 1.0)
    snow_col = np.where(
        (snow_lit < 0.48)[:, None],
        COL_SNOW_SHADE[None, :] * (1.0 - (snow_lit / 0.48)[:, None])
        + COL_SNOW_MID[None, :] * (snow_lit / 0.48)[:, None],
        COL_SNOW_MID[None, :] * (1.0 - ((snow_lit - 0.48) / 0.52)[:, None])
        + COL_SNOW_LIT[None, :] * ((snow_lit - 0.48) / 0.52)[:, None],
    )

    # (a) Organic alpine snow cap flowing seamlessly from crown dome down the back/nape
    #     and sweeping into the left mountain shoulder (ZERO horizontal skullcap ring!)
    back_sweep = sstep_np(0.80, 2.15, abs_ang_h)
    crown_edge = 136.5 - 32.0 * back_sweep + 10.0 * (n_mac - 0.5)
    snow_crown = (
        sstep_np(crown_edge - 7.5, crown_edge + 9.0, wz)
        * sstep_np(0.14, 0.46, nz)
    )

    # (b) GRAND SWEEPING LEFT ALPINE MOUNTAIN RIDGE SNOW BLANKET (world +X, sunlit!)
    #     Sweeps continuously from crown/nape down the entire left mountain shoulder
    #     (matching `concept-high-viaduct-mount-penguin.jpg` & `pp_massif_horn`!),
    #     pierced naturally by steep dark exposed granite ribs!
    left_shoulder = sstep_np(-10.0, 62.0, wx) * sstep_np(-26.0, 18.0, wz)
    # Keep the hero front Rushmore granite face & sheer right breast cliff pure exposed stone!
    front_face_clear = (
        sstep_np(44.0, 78.0, wz)
        * (1.0 - sstep_np(0.86, 1.44, abs_ang_h))
        * (1.0 - sstep_np(136.0, 143.0, wz))
    )
    rib_break = sstep_np(0.68, 0.92, v_ridges) * (1.0 - sstep_np(0.58, 0.84, nz))
    snow_left_ridge = (
        left_shoulder
        * sstep_np(0.08 + 0.14 * (n_mac - 0.5), 0.34 + 0.14 * (n_mac - 0.5), nz)
        * (1.0 - 0.72 * rib_break)
        * (1.0 - front_face_clear)
    )

    # (c) Natural glacial snow couloirs & alpine rock-shelf snow drifts on mid/upper flanks
    shelf_th = 0.62 - 0.16 * sstep_np(10.0, 118.0, wz) - 0.20 * v_couloirs + 0.16 * (n_mac - 0.5)
    snow_couloirs = (
        sstep_np(shelf_th, shelf_th + 0.20, nz)
        * sstep_np(-10.0, 26.0, wz)
        * (1.0 - front_face_clear)
        * (1.0 - 0.85 * sstep_np(0.60, 0.88, v_ridges))
    )

    snow_mask = np.clip(np.maximum.reduce([snow_crown, snow_left_ridge, snow_couloirs]), 0.0, 1.0)
    # Never snow inside carved eye niche, throat overhang, or buried base
    snow_mask *= (1.0 - eye_shd) * (1.0 - throat_shd) * sstep_np(-30.0, 4.0, wz)

    col = rock_col * (1.0 - snow_mask[:, None]) + snow_col * snow_mask[:, None]

    # ------------------------------------------------------------------
    # 3. Monumental Carved-Granite Beak Prow Coloring
    #    Frosted snow/sunlit granite crest on top + dark slate sides + deep overhang shadow!
    # ------------------------------------------------------------------
    is_up_beak = v_tags == VTAG_BEAK_UPPER
    is_lo_beak = v_tags == VTAG_BEAK_LOWER
    is_mouth = v_tags == VTAG_BEAK_MOUTH

    if np.any(is_up_beak):
        # Bright frosted snow/granite ridge on top of upper beak (`nz > 0.36`) for 3.5 km pop!
        top_frost = sstep_np(0.28, 0.66, nz[is_up_beak])
        side_lit = np.clip(0.50 * ndotl[is_up_beak] + 0.38 * up_fac[is_up_beak], 0.0, 1.0)
        b_side = (
            COL_BEAK_SIDE[None, :] * (1.0 - side_lit[:, None] * 0.55)
            + COL_GRANITE_HI[None, :] * (side_lit[:, None] * 0.55)
        )
        col[is_up_beak] = (
            b_side * (1.0 - top_frost[:, None])
            + COL_BEAK_TOP[None, :] * top_frost[:, None]
        )

    if np.any(is_lo_beak):
        under_w = sstep_np(0.10, -0.35, nz[is_lo_beak])
        b_lo = (
            COL_BEAK_SIDE[None, :] * (1.0 - under_w[:, None])
            + COL_BEAK_UNDER[None, :] * under_w[:, None]
        )
        col[is_lo_beak] = b_lo

    if np.any(is_mouth):
        col[is_mouth] = COL_EYE_NICHE[None, :]

    # Compensate neutral texture brightness (~0.940 sRGB) cleanly so albedo stays in gamut
    col_comp = np.clip(col / TEX_MEAN_SRGB, 0.0, 1.0)
    col_lin = srgb_to_lin_np(col_comp)

    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    loop_vids = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    rgba = np.ones((len(mesh.loops), 4), dtype=np.float32)
    rgba[:, :3] = col_lin[loop_vids]
    layer.data.foreach_set("color", rgba.ravel())


# ---------------------------------------------------------------------------
# Material, Selective Geological Creases & glTF Export + Verification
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

    # Selective EdgeSplit ONLY on crisp beak cleft/culmen, flat base cap, and >34° cliff lips!
    mod = obj.modifiers.new(name="SelectiveCreases", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(34.0)
    mod.use_edge_sharp = True
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


def export_gltf(obj: bpy.types.Object, out_path: str) -> str:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format="GLTF_SEPARATE",
        export_texture_dir="../textures",
        export_keep_originals=True,
        use_selection=True,
        export_apply=True,
        export_normals=True,
        export_texcoords=True,
        export_vertex_color="MATERIAL",
        export_materials="EXPORT",
        export_yup=True,
    )

    with open(out_path, "r", encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        img["uri"] = f"../textures/{TEX_NAME}"
    for m in doc.get("materials", []):
        m["alphaMode"] = "OPAQUE"
        m["doubleSided"] = False
        pbr = m.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["roughnessFactor"] = 0.96
        pbr["metallicFactor"] = 0.0
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)

    dup = os.path.join(os.path.dirname(out_path), TEX_NAME)
    if os.path.exists(dup):
        os.remove(dup)
    print(f"exported {out_path}")
    return out_path


def verify_gltf(gltf_path: str) -> dict:
    with open(gltf_path, "r", encoding="utf-8") as f:
        doc = json.load(f)
    bin_path = os.path.join(os.path.dirname(gltf_path), doc["buffers"][0]["uri"])
    with open(bin_path, "rb") as f:
        blob = f.read()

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
    idx_dt = {5123: "<u2", 5125: "<u4"}[idx_acc["componentType"]]
    indices = np.frombuffer(blob, dtype=idx_dt, count=idx_acc["count"], offset=idx_start).reshape(-1, 3)

    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)

    v0, v1, v2 = pos[indices[:, 0]], pos[indices[:, 1]], pos[indices[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    signed_vol = float(np.sum(np.einsum("ij,ij->i", v0, fn)) / 6.0)

    vn_avg = (nrm[indices[:, 0]] + nrm[indices[:, 1]] + nrm[indices[:, 2]]) / 3.0
    winding_ok = int(np.sum(np.einsum("ij,ij->i", fn, vn_avg) > 0.0))
    winding_total = int(indices.shape[0])

    # glTF Y is up!
    crown_mask = pos[:, 1] > (Z_MAX - 10.0)
    crown_ok = f"{int(np.sum(nrm[crown_mask, 1] > 0.0))}/{int(np.sum(crown_mask))}"
    base_mask = pos[:, 1] < (Z_MIN + 0.5)
    base_ok = f"{int(np.sum(nrm[base_mask, 1] < -0.5))}/{int(np.sum(base_mask))}"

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
# Preview Rendering: Embedded in Alpine Range (Matched to In-Game Lighting!)
# ---------------------------------------------------------------------------


def _build_test_mountain() -> bpy.types.Object:
    """Smooth high-res preview-only alpine range to verify natural mountain integration."""
    nx, ny = 152, 128
    xs = np.linspace(-620.0, 620.0, nx)
    ys = np.linspace(-460.0, 340.0, ny)
    xx, yy = np.meshgrid(xs, ys)

    slope_z = -0.36 * yy - 42.0
    wing_l = 92.0 * np.exp(-(((xx - 310.0) / 165.0) ** 2 + ((yy + 135.0) / 170.0) ** 2))
    wing_r = 74.0 * np.exp(-(((xx + 305.0) / 155.0) ** 2 + ((yy + 165.0) / 160.0) ** 2))
    peak1 = 148.0 * np.exp(-(((xx - 280.0) / 165.0) ** 2 + ((yy + 340.0) / 145.0) ** 2))
    peak2 = 128.0 * np.exp(-(((xx + 275.0) / 165.0) ** 2 + ((yy + 335.0) / 145.0) ** 2))
    front_bowl = -44.0 * np.exp(-((xx / 195.0) ** 2 + ((yy - 115.0) / 115.0) ** 2))

    n1 = (fbm3_np(xx * 0.006, yy * 0.006, np.zeros_like(xx), 13.1) - 0.5) * 32.0
    zz = slope_z + wing_l + wing_r + peak1 + peak2 + front_bowl + n1 - 20.0
    zz = np.maximum(zz, -165.0)

    bm = bmesh.new()
    verts = [[bm.verts.new(Vector((float(xx[iy, ix]), float(yy[iy, ix]), float(zz[iy, ix])))) for ix in range(nx)] for iy in range(ny)]
    for iy in range(ny - 1):
        for ix in range(nx - 1):
            v00, v10, v11, v01 = verts[iy][ix], verts[iy][ix + 1], verts[iy + 1][ix + 1], verts[iy + 1][ix]
            f1 = bm.faces.new((v00, v10, v11))
            f2 = bm.faces.new((v00, v11, v01))
            f1.smooth = True
            f2.smooth = True

    bm.normal_update()
    mesh = bpy.data.meshes.new("_preview_test_mountain")
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    coords = np.array([tuple(v.co) for v in mesh.vertices], dtype=np.float64)
    vnorms = np.array([tuple(v.normal) for v in mesh.vertices], dtype=np.float64)
    cz, nz = coords[:, 2], vnorms[:, 2]
    sn_n = fbm3_np(coords[:, 0] * 0.010, coords[:, 1] * 0.010, cz * 0.012, 77.3) - 0.5
    sn_th = 0.62 - 0.28 * sstep_np(-30.0, 110.0, cz) + 0.09 * sn_n
    sn = sstep_np(sn_th, sn_th + 0.16, nz)[:, None]
    meadow = sstep_np(-65.0, -135.0, cz)[:, None] * sstep_np(0.68, 0.88, nz)[:, None]
    rock_c = COL_GRANITE_MID[None, :] * (0.76 + 0.24 * np.clip(nz, 0.0, 1.0))[:, None]
    snow_c = COL_SNOW_SHADE[None, :] * (1.0 - np.clip(nz, 0.0, 1.0))[:, None] + COL_SNOW_LIT[None, :] * np.clip(nz, 0.0, 1.0)[:, None]
    mead_c = np.array([[0.306, 0.431, 0.212]])
    col = rock_c * (1.0 - sn) + snow_c * sn
    col = col * (1.0 - meadow * 0.75) + mead_c * (meadow * 0.75)
    lin = srgb_to_lin_np(col)
    loop_vids = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    rgba = np.ones((len(mesh.loops), 4), dtype=np.float32)
    rgba[:, :3] = lin[loop_vids]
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
    bpy.ops.mesh.primitive_plane_add(size=480.0, location=(0.0, -18.0, 0.0))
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

    # Warm crisp alpine morning sun from LEFT-FRONT-HIGH (+X, +Y, +Z) matching in-game!
    sun_d = bpy.data.lights.new("AlpineSun", type="SUN")
    sun_d.energy = 3.8
    sun_d.color = (1.0, 0.96, 0.90)
    sun_d.angle = math.radians(1.1)
    sun_o = bpy.data.objects.new("AlpineSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = (Vector((-0.62, -0.42, -0.66)).normalized()).to_track_quat("-Z", "Y").to_euler()

    # Cool alpine sky bounce fill from shaded right side
    fill_d = bpy.data.lights.new("SkyFill", type="SUN")
    fill_d.energy = 0.60
    fill_d.color = (0.64, 0.78, 1.0)
    fill_o = bpy.data.objects.new("SkyFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = (Vector((0.70, -0.35, -0.52)).normalized()).to_track_quat("-Z", "Y").to_euler()
    return [sun_o, fill_o]


def _render_view(scene, cam_obj, loc, target, lens, res_x, res_y, out_path):
    cam_obj.location = Vector(loc)
    cam_obj.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    cam_obj.data.lens = lens
    cam_obj.data.clip_start = 1.0
    cam_obj.data.clip_end = 4000.0
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.filepath = out_path
    bpy.ops.render.render(write_still=True)
    print(f"rendered {out_path}")


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    cw, ch = w * 2, h * 2
    canvas = np.zeros((ch, cw, 4), dtype=np.float32)
    # Panel 0 top-left, 1 top-right, 2 bottom-left, 3 bottom-right (Blender origin bottom-left)
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    for im, (ox, oy) in zip(imgs, placements):
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        canvas[oy:oy + h, ox:ox + w, :] = px
        bpy.data.images.remove(im)
    canvas[h - 2:h + 2, :, :3] = 0.08
    canvas[:, w - 2:w + 2, :3] = 0.08

    out_img = bpy.data.images.new("_contact_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def render_previews(mount_obj: bpy.types.Object) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = False
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.10

    _setup_preview_lighting(scene)
    mtn = _build_test_mountain()
    datum = _build_datum_plane()
    datum.hide_render = True

    cam_d = bpy.data.cameras.new("PreviewCam")
    cam_o = bpy.data.objects.new("PreviewCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    # 1. Hero shot: sweeping alpine approach matching `concept-high-viaduct-mount-penguin.jpg`
    #    & Km 0 valley view (slight low-angle monumental look!)
    hero_path = os.path.join(PREVIEW_DIR, "pp_mount_penguin_hero.png")
    _render_view(scene, cam_o, (25.0, 520.0, 32.0), (0.0, -5.0, 74.0), 42.0, 1024, 576, hero_path)

    # 2. 4-view verification contact sheet
    p0 = os.path.join(PREVIEW_DIR, "_tmp_p0.png")
    p1 = os.path.join(PREVIEW_DIR, "_tmp_p1.png")
    p2 = os.path.join(PREVIEW_DIR, "_tmp_p2.png")
    p3 = os.path.join(PREVIEW_DIR, "_tmp_p3.png")

    # Top-left: straight valley approach (+Y -> -Y, EXACT in-game Km 0 view!)
    _render_view(scene, cam_o, (0.0, 620.0, 46.0), (0.0, -5.0, 62.0), 44.0, 900, 540, p0)
    # Top-right: 3/4 portrait showing full right-facing beak profile & sunlit left snow ridge
    _render_view(scene, cam_o, (235.0, 470.0, 72.0), (0.0, -10.0, 68.0), 42.0, 900, 540, p1)
    # Bottom-left: dramatic Rushmore right-front angle looking straight up under beak overhang
    _render_view(scene, cam_o, (-260.0, 420.0, 52.0), (0.0, -5.0, 82.0), 44.0, 900, 540, p2)

    # Bottom-right: isolated with cyan Z=0 datum plane verifying -85 m concave buried apron
    mtn.hide_render = True
    datum.hide_render = False
    _render_view(scene, cam_o, (320.0, 500.0, 78.0), (0.0, -15.0, 34.0), 38.0, 900, 540, p3)

    _stitch_2x2([p0, p1, p2, p3], os.path.join(PREVIEW_DIR, "pp_mount_penguin_views.png"))
    for p in (p0, p1, p2, p3):
        if os.path.exists(p):
            os.remove(p)


def main() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tex_path = generate_rock_texture(TEX_DIR)
    mount_obj = create_mount_penguin_object(tex_path)
    out_gltf = os.path.join(MODELS_DIR, f"{ASSET_NAME}.gltf")
    export_gltf(mount_obj, out_gltf)
    verify_gltf(out_gltf)
    if "--no-render" not in sys.argv:
        render_previews(mount_obj)
    print("PP_MOUNT_PENGUIN_OK")


if __name__ == "__main__":
    main()
