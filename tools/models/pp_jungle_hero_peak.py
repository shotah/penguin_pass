# SPDX-License-Identifier: CC0-1.0
"""Procedural Jungle Hero Landmark Peak (`pp_jungle_hero_peak`).

Twin-fang tropical karst tepui massif for the jungle biome horizon amphitheatre
(`docs/courses/jungle-kit.md`, `docs/art-direction.md`, `docs/blender-assets.md`):

- Single unified, watertight, smooth-sculpted karst limestone monolith
  (HEX_RINGS = 44 uniform equilateral hex-disk + 4 flared concave buried apron
  rings down to Z = -100.0 m, ~13,992 tris, 1 closed shell, 0 inverted shells).
- Iconic asymmetric twin karst tepui fangs (+302 m left-primary fang, +284 m
  right-companion fang) rising out of one monolithic fluted karst pedestal,
  split by a razor-clean, sky-cutting V-cleft saddle (~+152 m) with twin rear
  counterweight buttresses aligned behind the fangs so the cleft stays open sky
  from every valley elevation.
- Broad vertical karst rain-dissolution flutes, crisp diagonal/vertical
  Power-Voronoi limestone cleavage planes, stepped horizontal mossy tepui
  terraces, and selective sharp creases (`EDGE_SPLIT` at 36 deg) on primary
  geological arêtes and the flat -100.0 m buried cap — zero blobby clay look,
  zero triangle confetti.
- Front hero portrait faces local `-Z` in glTF (`+Y` in Blender), matching
  `plan_catalog_horizon_hero` inward-aiming placement (`hero_scale = 3.8`).
- 100% snow-free; reuses `../textures/stone_karst_mossy.png` read-only.
- Single opaque, single-sided matte material (`Karst_Rock`, roughness 0.96,
  metallic 0.0, specular 0.0).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_hero_peak.py"
Pass `--draft` to re-render only the fast Pass 1 draft preview.
Pass `--no-render` to export and verify glTF without rendering previews.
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pp_massifs import (
    _build_hex_disk_topology,
    _outer_concave_ground,
    dist_to_segment_2d,
    smax_np,
)
from pp_mount_penguin import (
    _angular_arete_np,
    _power_voronoi_planes_np,
    clamp,
    fbm3_np,
    srgb_to_lin_np,
    srgb_to_lin_scalar,
    sstep_np,
)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_jungle_hero_peak"
TEX_NAME = "stone_karst_mossy.png"
MAT_NAME = "Karst_Rock"

Z_MIN = -100.0
PRIMARY_PEAK_Z = 298.0
HEX_RINGS = 44
SHARP_ANGLE_DEG = 34.0


# ---------------------------------------------------------------------------
# Karst Tepui Fang & Stepped Limestone Sculpting Primitives
# ---------------------------------------------------------------------------


def _karst_fang_lobe(
    px: np.ndarray,
    py: np.ndarray,
    cx: float,
    cy: float,
    height: float,
    rx: float,
    ry: float,
    angle: float = 0.0,
    steepness: float = 1.65,
    crown_flat: float = 0.16,
    bevel_tilt: tuple[float, float] = (0.0, 0.0),
) -> np.ndarray:
    """Sculpted karst tepui-sugarloaf fang profile.

    Produces a bold, proud, steep-walled karst tower with a weathered beveled
    tepui crown (never a needle cone and never a soft round bowling pin):
    - Broad, steep upper limestone shaft (`steepness ~ 1.6..1.85`)
    - Subtle canted crown plateau/ridge via `crown_flat` + `bevel_tilt`
    - Smooth concave talus flare into the unified massif pedestal below.
    """
    ca, sa = math.cos(angle), math.sin(angle)
    dx = px - cx
    dy = py - cy
    lx = (dx * ca + dy * sa) / rx
    ly = (-dx * sa + dy * ca) / ry

    # Slightly angular diamond-elliptical cross-section so fangs have natural rock faces
    r2 = lx * lx + ly * ly
    r4 = (lx ** 4) + (ly ** 4)
    r_eff = np.sqrt(0.76 * r2 + 0.24 * np.sqrt(r4 + 1e-8) + crown_flat * crown_flat) - crown_flat
    r_eff = np.maximum(0.0, r_eff)

    # Steep upper tepui wall breaking cleanly into concave talus apron
    tower = np.exp(-1.18 * (r_eff ** steepness))
    # Subtle weathered slant across the crown crest so neither fang reads flat or mirrored
    tx, ty = bevel_tilt
    slant = 1.0 + (tx * lx + ty * ly) * np.exp(-1.8 * r2)
    return height * tower * np.clip(slant, 0.84, 1.12)


def _karst_buttress_fin(
    px: np.ndarray,
    py: np.ndarray,
    ax: float,
    ay: float,
    za: float,
    bx: float,
    by: float,
    zb: float,
    width_a: float,
    width_b: float,
    curve_bow: float = 0.0,
    crest_sharp: float = 4.5,
    power: float = 1.18,
    height_exp: float = 1.18,
) -> np.ndarray:
    """Crisp vertical karst limestone buttress rib sweeping from a fang or shoulder
    down into the valley foothills (inspired by concept-jungle-day.jpg flutes).
    """
    _, t, signed = dist_to_segment_2d(px, py, ax, ay, bx, by)
    bow_shift = curve_bow * np.sin(t * math.pi)
    eff_perp = np.abs(signed - bow_shift)
    vx, vy = bx - ax, by - ay
    seg_len = math.hypot(vx, vy) + 1e-6
    along_raw = ((px - ax) * vx + (py - ay) * vy) / (seg_len * seg_len)
    end_over = np.maximum(0.0, np.maximum(-along_raw, along_raw - 1.0)) * seg_len
    d_eff = np.sqrt(eff_perp * eff_perp + end_over * end_over + crest_sharp * crest_sharp) - crest_sharp
    w = width_a + (width_b - width_a) * (t ** 0.82)
    z_crest = zb + (za - zb) * ((1.0 - t) ** height_exp)
    profile = np.exp(-((np.maximum(0.0, d_eff) / w) ** power))
    return z_crest * profile


def _carve_chute(
    px: np.ndarray,
    py: np.ndarray,
    ax: float,
    ay: float,
    bx: float,
    by: float,
    width_a: float,
    width_b: float,
    curve_bow: float = 0.0,
) -> np.ndarray:
    """Deep karst rain-erosion gully / vertical shadow cleft mask [0..1]."""
    _, t, signed = dist_to_segment_2d(px, py, ax, ay, bx, by)
    bow = curve_bow * np.sin(t * math.pi)
    w = width_a + (width_b - width_a) * t
    along_env = np.sin(np.clip(t, 0.0, 1.0) * math.pi) ** 0.60
    return np.exp(-(((signed - bow) / w) ** 2)) * along_env


def _apply_karst_terraces(
    z: np.ndarray,
    benches: list[tuple[float, float, float]],
    mask: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Carve subtle stepped horizontal karst limestone bedding ledges into the
    elevation field and return (new_z, shelf_mask [0..1]).
    """
    z_out = z.copy()
    shelf_mask = np.zeros_like(z)
    for bz, half_band, strength in benches:
        # Smooth staircase inflection: compresses slope around z == bz into a ledge
        d = (z_out - bz) / half_band
        bell = np.exp(-(d * d))
        step_delta = -strength * half_band * np.tanh(d) * bell * mask
        z_out = z_out + step_delta
        shelf_mask = np.maximum(shelf_mask, bell * mask)
    return z_out, np.clip(shelf_mask, 0.0, 1.0)


# ---------------------------------------------------------------------------
# Unified Monolithic Twin-Fang Karst Tepui Builder
# ---------------------------------------------------------------------------


def build_jungle_hero_peak_mesh() -> bpy.types.Mesh:
    """Build `pp_jungle_hero_peak` as ONE unified, watertight sculpted karst massif:
    - Twin soaring karst fangs (+302 m left-primary, +284 m right-companion)
    - Razor-clean sky-splitting V-cleft saddle (~+152 m)
    - Stepped karst flanking towers, sweeping fluted limestone buttresses
    - Concave flared buried apron descending cleanly to Z = -100.0 m
    - Front faces Blender `+Y` (`glTF -Z`)
    """
    ux, uy, ur, disk_faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)

    # Organic asymmetrical massif planform (~650 m wide x ~520 m deep, r ~ 365 m,
    # matching `pp_mount_penguin` footprint envelope cleanly for horizon placement!)
    plan_mod = (
        1.0
        + 0.070 * np.cos(2.0 * (ang - 0.14))
        + 0.050 * np.sin(3.0 * ang + 0.40)
        + 0.028 * np.cos(5.0 * ang - 0.25)
    )
    # Subtle vertex concentration toward the central twin-fang walls (r_warp pulls
    # mid-rings slightly inward for crisper sheer vertical karst cliff resolution!)
    r_warp = ur * (0.85 + 0.15 * (ur ** 1.8))
    scale_r = np.where(ur > 1e-6, r_warp / np.maximum(ur, 1e-6), 0.85)
    x = ux * scale_r * 282.0 * plan_mod
    y = uy * scale_r * 224.0 * plan_mod

    # 1. TWIN SOARING KARST TEPUI FANGS (heroic vertical proportions, chiseled crowns)
    #    Viewed from valley (+Y looking -Y): +X is camera LEFT, -X is camera RIGHT.
    #    Left primary fang (+X) is taller & broader with a subtle outer karst step-shoulder;
    #    Right companion fang (-X) is slightly slenderer & set subtly deeper in Y.
    fang_left = _karst_fang_lobe(
        x,
        y,
        cx=56.0,
        cy=8.0,
        height=308.0,
        rx=68.0,
        ry=60.0,
        angle=math.radians(14.0),
        steepness=1.88,
        crown_flat=0.20,
        bevel_tilt=(-0.22, 0.10),
    )
    # Subtle upper outer-left karst crown bastion (breaks the smooth oval into a real tepui crag!)
    fang_left_step = _karst_fang_lobe(
        x,
        y,
        cx=92.0,
        cy=-2.0,
        height=236.0,
        rx=46.0,
        ry=44.0,
        angle=math.radians(24.0),
        steepness=1.78,
        crown_flat=0.22,
        bevel_tilt=(-0.24, 0.08),
    )
    fang_right = _karst_fang_lobe(
        x,
        y,
        cx=-55.0,
        cy=-10.0,
        height=288.0,
        rx=60.0,
        ry=56.0,
        angle=math.radians(-18.0),
        steepness=1.92,
        crown_flat=0.19,
        bevel_tilt=(0.24, 0.08),
    )
    # Subtle upper outer-right karst crown ledge (asymmetric weathered karst spire profile)
    fang_right_step = _karst_fang_lobe(
        x,
        y,
        cx=-84.0,
        cy=-16.0,
        height=218.0,
        rx=42.0,
        ry=42.0,
        angle=math.radians(-22.0),
        steepness=1.76,
        crown_flat=0.22,
        bevel_tilt=(0.22, 0.06),
    )

    # 2. STEPPED KARST FLANKING BASTIONS & FOREGROUND SUB-TOWERS
    #    Inspired directly by concept-jungle-day.jpg:
    #    - Foreground-right stepped karst shoulder tower (-X, +Y)
    #    - Sweeping outer-left karst tepui bastion (+X)
    #    - Outer-right lower karst spur (-X)
    #    - Twin rear counterweight buttresses placed BEHIND the left & right fangs
    #      (NOT behind X=0!) so the central sky V-cleft stays 100% crisp and open!
    sub_front_right = _karst_fang_lobe(
        x,
        y,
        cx=-98.0,
        cy=60.0,
        height=176.0,
        rx=62.0,
        ry=54.0,
        angle=math.radians(-26.0),
        steepness=1.68,
        crown_flat=0.22,
        bevel_tilt=(0.16, -0.10),
    )
    sub_outer_left = _karst_fang_lobe(
        x,
        y,
        cx=142.0,
        cy=-10.0,
        height=184.0,
        rx=74.0,
        ry=62.0,
        angle=math.radians(22.0),
        steepness=1.58,
        crown_flat=0.22,
        bevel_tilt=(-0.22, 0.08),
    )
    sub_outer_right = _karst_fang_lobe(
        x,
        y,
        cx=-154.0,
        cy=-22.0,
        height=144.0,
        rx=70.0,
        ry=58.0,
        angle=math.radians(-28.0),
        steepness=1.52,
        crown_flat=0.24,
        bevel_tilt=(0.18, 0.04),
    )
    sub_front_left = _karst_fang_lobe(
        x,
        y,
        cx=108.0,
        cy=70.0,
        height=134.0,
        rx=60.0,
        ry=52.0,
        angle=math.radians(30.0),
        steepness=1.56,
        crown_flat=0.24,
        bevel_tilt=(-0.14, -0.08),
    )
    # Twin rear buttresses aligned behind each fang (leaving X=0 cleft corridor clear!)
    sub_rear_left = _karst_fang_lobe(
        x,
        y,
        cx=76.0,
        cy=-88.0,
        height=190.0,
        rx=70.0,
        ry=60.0,
        angle=math.radians(-16.0),
        steepness=1.60,
        crown_flat=0.20,
        bevel_tilt=(-0.12, -0.14),
    )
    sub_rear_right = _karst_fang_lobe(
        x,
        y,
        cx=-74.0,
        cy=-92.0,
        height=176.0,
        rx=66.0,
        ry=58.0,
        angle=math.radians(18.0),
        steepness=1.62,
        crown_flat=0.20,
        bevel_tilt=(0.14, -0.12),
    )

    # 3. SWEEPING VERTICAL KARST LIMESTONE BUTTRESS FINS (radiating down into foothills)
    buttresses = [
        # Front (+Y / glTF -Z) dramatic fluted limestone ribs framing the fangs
        _karst_buttress_fin(x, y, 56.0, 12.0, 290.0, 68.0, 190.0, 0.0, 26.0, 64.0, curve_bow=-12.0, crest_sharp=3.5, power=1.12, height_exp=1.28),
        _karst_buttress_fin(x, y, 56.0, 12.0, 272.0, 226.0, 96.0, 0.0, 30.0, 74.0, curve_bow=16.0, crest_sharp=3.8, power=1.14, height_exp=1.22),
        _karst_buttress_fin(x, y, -55.0, -6.0, 274.0, -44.0, 184.0, 0.0, 24.0, 60.0, curve_bow=11.0, crest_sharp=3.5, power=1.12, height_exp=1.30),
        _karst_buttress_fin(x, y, -98.0, 60.0, 172.0, -158.0, 172.0, 0.0, 24.0, 62.0, curve_bow=-12.0, crest_sharp=4.0, power=1.15, height_exp=1.24),
        _karst_buttress_fin(x, y, 142.0, -10.0, 180.0, 274.0, -22.0, 0.0, 32.0, 76.0, curve_bow=-14.0, crest_sharp=4.4, power=1.16, height_exp=1.16),
        _karst_buttress_fin(x, y, -154.0, -22.0, 142.0, -276.0, -42.0, 0.0, 30.0, 74.0, curve_bow=14.0, crest_sharp=4.4, power=1.16, height_exp=1.16),
        _karst_buttress_fin(x, y, 108.0, 70.0, 130.0, 180.0, 168.0, 0.0, 26.0, 62.0, curve_bow=10.0, crest_sharp=4.4, power=1.16, height_exp=1.22),
        # Rear (-Y / glTF +Z) bold anchoring ribs
        _karst_buttress_fin(x, y, 76.0, -88.0, 186.0, 124.0, -204.0, 0.0, 30.0, 70.0, curve_bow=-14.0, crest_sharp=4.2, power=1.15, height_exp=1.20),
        _karst_buttress_fin(x, y, -74.0, -92.0, 172.0, -128.0, -202.0, 0.0, 28.0, 68.0, curve_bow=14.0, crest_sharp=4.2, power=1.15, height_exp=1.20),
        _karst_buttress_fin(x, y, 56.0, 8.0, 240.0, 222.0, -130.0, 0.0, 28.0, 68.0, curve_bow=12.0, crest_sharp=4.2, power=1.15, height_exp=1.22),
        _karst_buttress_fin(x, y, -55.0, -10.0, 228.0, -220.0, -136.0, 0.0, 28.0, 68.0, curve_bow=-12.0, crest_sharp=4.2, power=1.15, height_exp=1.22),
    ]

    # Fuse twin fangs with a tight smooth-max (`k=14`) so the central saddle stays
    # crisp & dramatic (~154 m), then blend crown steps, flanking karst bastions & ribs
    z = smax_np(fang_left, fang_right, 14.0)
    z = smax_np(z, fang_left_step, 14.0)
    z = smax_np(z, fang_right_step, 14.0)
    for sub in (sub_front_right, sub_outer_left, sub_outer_right, sub_front_left, sub_rear_left, sub_rear_right):
        z = smax_np(z, sub, 18.0)
    for rib in buttresses:
        z = smax_np(z, rib, 16.0)

    # 4. RAZOR-CLEAN CENTRAL V-CLEFT CHASM & VERTICAL RAIN-EROSION CHUTES
    #    Carves a crisp dramatic sky notch right through the X=0 saddle from front to rear!
    cleft_main = np.exp(-(((x - 1.0) / 21.0) ** 2)) * np.exp(-(((y + 2.0) / 135.0) ** 2))
    cleft_front = _carve_chute(x, y, 2.0, 0.0, 6.0, 200.0, 13.0, 30.0, curve_bow=-7.0)
    cleft_rear = _carve_chute(x, y, 0.0, -6.0, -6.0, -202.0, 15.0, 34.0, curve_bow=7.0)

    side_chutes = [
        _carve_chute(x, y, 98.0, 22.0, 136.0, 196.0, 13.0, 28.0, curve_bow=9.0),
        _carve_chute(x, y, -80.0, 14.0, -106.0, 198.0, 13.0, 26.0, curve_bow=-9.0),
        _carve_chute(x, y, 136.0, -24.0, 212.0, 56.0, 14.0, 28.0, curve_bow=-9.0),
        _carve_chute(x, y, -136.0, -16.0, -218.0, 60.0, 14.0, 28.0, curve_bow=9.0),
        _carve_chute(x, y, 86.0, -70.0, 180.0, -158.0, 15.0, 30.0, curve_bow=-10.0),
        _carve_chute(x, y, -84.0, -74.0, -180.0, -160.0, 15.0, 30.0, curve_bow=10.0),
    ]
    gully_mask = np.clip(np.maximum.reduce([cleft_front, cleft_rear] + side_chutes), 0.0, 1.0)

    # Deepen the twin-fang V-cleft cleanly so sky slashes dramatically between the peaks!
    z = z - 46.0 * cleft_main * sstep_np(72.0, 196.0, z)
    z = z - 28.0 * gully_mask * sstep_np(16.0, 112.0, z) * (1.0 - sstep_np(240.0, 296.0, z))

    # 5. CHISELED KARST CLEAVAGE PLANES & VERTICAL RAIN-DISSOLUTION FLUTING
    #    Strong angular karst geology (tall vertical Voronoi slabs + sharp vertical flutes)
    #    that gives crisp Firewatch travel-poster planes instead of soft melted clay!
    bearing = np.arctan2(y, x)
    flute_env = sstep_np(0.06, 0.32, ur) * (1.0 - sstep_np(0.86, 1.0, ur))
    flute_env *= (1.0 - 0.65 * cleft_main)

    karst_flutes = np.zeros_like(z)
    for a_f, sw_f, hw_f, amp_f in (
        (-2.85, 0.08, 0.16, 18.0),
        (-2.22, -0.09, 0.18, 22.0),
        (-1.60, 0.07, 0.15, 16.0),
        (-1.02, -0.08, 0.17, 20.0),
        (-0.42, 0.08, 0.16, 19.0),
        (0.18, -0.08, 0.17, 21.0),
        (0.76, 0.09, 0.16, 22.0),
        (1.32, -0.07, 0.15, 20.0),
        (1.88, 0.08, 0.16, 22.0),
        (2.44, -0.09, 0.17, 20.0),
    ):
        karst_flutes += amp_f * _angular_arete_np(bearing, a_f + sw_f * ur, hw_f, sharpness=0.020)

    # Tall vertical/diagonal Power-Voronoi limestone cliff plates (crisp travel-poster rock facets!)
    v_pri = _power_voronoi_planes_np(
        x, y, z, cell_size=56.0, z_stretch=0.32, shear_x=0.18, shear_y=-0.12, weight_amp=0.19, salt=911.3
    )
    v_sec = _power_voronoi_planes_np(
        x, y, z, cell_size=30.0, z_stretch=0.36, shear_x=-0.12, shear_y=0.14, weight_amp=0.15, salt=953.7
    )

    # Lateral (XY) & vertical (Z) planar rock cleavage — lateral carving gives genuine
    # chiseled vertical karst facets even on 75-85 deg sheer limestone cliffs!
    r_xy = np.hypot(x, y)
    inv_r = 1.0 / np.maximum(r_xy, 1e-3)
    cleave_z_env = sstep_np(14.0, 82.0, z) * (1.0 - sstep_np(0.88, 1.0, ur))
    lat_disp = (12.0 * v_pri + 5.2 * v_sec) * cleave_z_env * (1.0 - 0.72 * cleft_main)
    x = x + (x * inv_r) * lat_disp
    y = y + (y * inv_r) * lat_disp

    z_relief = (
        flute_env * 0.68 * (karst_flutes - 9.0)
        + cleave_z_env * (14.5 * v_pri + 5.8 * v_sec)
    )
    z = z + z_relief

    # 6. ASYMMETRIC BROKEN KARST LIMESTONE TERRACES (organic shelves, ZERO regular zebra rings!)
    shelf_break = sstep_np(0.32, 0.74, fbm3_np(x * 0.009, y * 0.009, z * 0.007, 509.1))
    terrace_mask = sstep_np(0.14, 0.86, ur) * (1.0 - 0.75 * cleft_main) * shelf_break
    z, shelf_mask = _apply_karst_terraces(
        z,
        benches=[
            (176.0, 15.0, 0.36),
            (114.0, 16.0, 0.38),
            (58.0, 14.0, 0.34),
        ],
        mask=terrace_mask,
    )

    # Sweeping concave foothill grounding down to exact Z = 0.0 at perimeter (ur = 1.0)
    # Tighter start_u=0.52 avoids any flat hat-brim lip so slopes sweep cleanly into -100 m apron!
    ground_env = _outer_concave_ground(ur, start_u=0.52, power=1.42)
    z = np.maximum(0.0, z * ground_env)
    z[ur >= 0.999] = 0.0

    # Subtle heroic outward/forward poise on the upper twin fangs (crisp dynamic lean!)
    fang_poise = sstep_np(165.0, 292.0, z)
    x = x + np.sign(x) * 5.5 * fang_poise
    y = y + 7.0 * fang_poise

    z_max = float(np.max(z))
    if z_max > 1.0:
        z *= PRIMARY_PEAK_Z / z_max

    # ------------------------------------------------------------------
    # Assemble ONE Watertight Closed Manifold BMesh + Concave -100 m Apron
    # ------------------------------------------------------------------
    bm = bmesh.new()
    v_gully = bm.verts.layers.float.new("pp_gully")
    v_shelf = bm.verts.layers.float.new("pp_shelf")
    v_cleft = bm.verts.layers.float.new("pp_cleft")
    v_is_skirt = bm.verts.layers.int.new("pp_skirt")

    disk_verts = []
    for i in range(len(x)):
        v = bm.verts.new(Vector((float(x[i]), float(y[i]), float(z[i]))))
        v[v_gully] = float(gully_mask[i])
        v[v_shelf] = float(shelf_mask[i])
        v[v_cleft] = float(cleft_main[i])
        v[v_is_skirt] = 1 if ur[i] >= 0.999 else 0
        disk_verts.append(v)

    for i0, i1, i2 in disk_faces:
        f = bm.faces.new((disk_verts[i0], disk_verts[i1], disk_verts[i2]))
        f.smooth = True

    # 4 smooth concave flared buried bedrock apron rings descending cleanly from
    # Z = 0.0 m down to Z = -100.0 m (seamless concave flare matching Mount Penguin!)
    perim = [disk_verts[idx] for idx in outer_ids]
    n_p = len(perim)
    cx_p = sum(v.co.x for v in perim) / n_p
    cy_p = sum(v.co.y for v in perim) / n_p

    apron_spec = [
        (1.040, -20.0),
        (1.088, -44.0),
        (1.142, -72.0),
        (1.200, Z_MIN),
    ]
    skirt_rings: list[list[bmesh.types.BMVert]] = [perim]
    for scale_xy, sz in apron_spec:
        ring = []
        for pv in perim:
            dx = pv.co.x - cx_p
            dy = pv.co.y - cy_p
            v = bm.verts.new(Vector((cx_p + dx * scale_xy, cy_p + dy * scale_xy, sz)))
            v[v_gully] = 0.25
            v[v_shelf] = 0.0
            v[v_cleft] = 0.0
            v[v_is_skirt] = 2
            ring.append(v)
        skirt_rings.append(ring)

    for ri in range(len(skirt_rings) - 1):
        r_up = skirt_rings[ri]
        r_dn = skirt_rings[ri + 1]
        for k in range(n_p):
            kn = (k + 1) % n_p
            v00, v10, v11, v01 = r_dn[k], r_dn[kn], r_up[kn], r_up[k]
            f1 = bm.faces.new((v00, v10, v11))
            f2 = bm.faces.new((v00, v11, v01))
            f1.smooth = True
            f2.smooth = True

    # Flat closed bottom cap at Z = -100.0 m (winding downward -Z, flat-shaded)
    bot_ring = skirt_rings[-1]
    v_bot = bm.verts.new(Vector((cx_p, cy_p, Z_MIN)))
    v_bot[v_gully] = 0.0
    v_bot[v_shelf] = 0.0
    v_bot[v_cleft] = 0.0
    v_bot[v_is_skirt] = 2
    for k in range(n_p):
        kn = (k + 1) % n_p
        f = bm.faces.new((bot_ring[kn], bot_ring[k], v_bot))
        f.smooth = False

    # Very light, gully-focused Taubin polish ONLY in deep gullies & valley base —
    # leaves our crisp Voronoi rock cleavage planes & karst arêtes razor sharp!
    bm.verts.ensure_lookup_table()
    verts = list(bm.verts)
    for lam in (0.22, -0.23):
        deltas = []
        for v in verts:
            if v[v_is_skirt] > 0 or v.co.z <= 0.5:
                deltas.append(None)
                continue
            nbrs = [e.other_vert(v).co for e in v.link_edges]
            if not nbrs:
                deltas.append(None)
                continue
            avg = sum(nbrs, Vector((0.0, 0.0, 0.0))) / len(nbrs)
            # Keep upper fang walls & arêtes crisp (w ~ 0.08), calm lower gullies (w ~ 0.30)
            w = 0.08 + 0.16 * max(0.0, v[v_gully]) + 0.08 * (1.0 - clamp(v.co.z / 160.0, 0.0, 1.0))
            deltas.append((avg - v.co) * (lam * w))
        for v, d in zip(verts, deltas):
            if d is not None:
                v.co += d
                if v.co.z < 0.0:
                    v.co.z = 0.0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()

    # Discrete vertex curvature for subtle ridge highlight vs ravine shading
    v_curv = bm.verts.layers.float.new("pp_curv")
    for v in bm.verts:
        nbrs = [e.other_vert(v).co for e in v.link_edges]
        if nbrs and v[v_is_skirt] == 0:
            avg = sum(nbrs, Vector((0.0, 0.0, 0.0))) / len(nbrs)
            v[v_curv] = float((avg - v.co).dot(v.normal))
        else:
            v[v_curv] = 0.0

    # Default smooth shading (`face.smooth = True`) paired with selective sharp creases
    # on true geological karst arêtes (>= SHARP_ANGLE_DEG) and the flat -100 m bottom cap.
    sharp_rad = math.radians(SHARP_ANGLE_DEG)
    for edge in bm.edges:
        has_flat = any(not f.smooth for f in edge.link_faces)
        edge.smooth = (not has_flat) and (edge.calc_face_angle(0.0) < sharp_rad)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return mesh


# ---------------------------------------------------------------------------
# Continuous UVs & High-Contrast Snow-Free Mossy Karst `COLOR_0` Painting
# ---------------------------------------------------------------------------


def paint_jungle_karst_peak(mesh: bpy.types.Mesh) -> None:
    """Assign seamless mineral-scale UVs and crisp travel-poster linear COLOR_0.

    - Reuses `stone_karst_mossy.png` read-only (`#546158`, sRGB luma ~0.38).
    - Tiles at crisp geological scale (`u / 68`, `v / 62`) so the limestone grain
      reads cleanly without blurry giant green smudges.
    - Bold, snow-free graphic value separation:
      * Steep upper karst cliff faces & convex arêtes: clean sunlit pale weathered
        karst limestone (`COLOR_0` up to `(1.00, 1.00, 0.96)` linear) so cliffs read
        luminous & sculptural against the teal sky!
      * Deep V-cleft, karst chutes, & lower shaded walls: cool humid blue-teal slate
        (`#254A54` / `#447574` temperature shift) — never dead black!
      * Stepped horizontal tepui ledges, shoulder crowns, & lush foothill skirts:
        rich tropical rainforest moss & emerald canopy (`#2F5934` / `#3B7A47` /
        `#6BA346` sunlit ledge caps) with crisp geometric transitions!
    """
    n_verts = len(mesh.vertices)
    coords = np.empty(n_verts * 3, dtype=np.float64)
    vnorms = np.empty(n_verts * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", coords)
    mesh.vertices.foreach_get("normal", vnorms)
    coords = coords.reshape(-1, 3)
    vnorms = vnorms.reshape(-1, 3)

    v_gully = np.empty(n_verts, dtype=np.float64)
    v_shelf = np.empty(n_verts, dtype=np.float64)
    v_cleft = np.empty(n_verts, dtype=np.float64)
    v_curv = np.empty(n_verts, dtype=np.float64)
    mesh.attributes["pp_gully"].data.foreach_get("value", v_gully)
    mesh.attributes["pp_shelf"].data.foreach_get("value", v_shelf)
    mesh.attributes["pp_cleft"].data.foreach_get("value", v_cleft)
    mesh.attributes["pp_curv"].data.foreach_get("value", v_curv)

    wx, wy, wz = coords[:, 0], coords[:, 1], coords[:, 2]
    nx, ny, nz = vnorms[:, 0], vnorms[:, 1], vnorms[:, 2]

    strata = fbm3_np(wx * 0.012, wy * 0.012, wz * 0.036, 41.3) - 0.5
    rain_streak = fbm3_np(wx * 0.042, wy * 0.042, wz * 0.008, 87.9) - 0.5
    grove = fbm3_np(wx * 0.014, wy * 0.014, wz * 0.011, 143.7) - 0.5

    alt_t = sstep_np(-10.0, PRIMARY_PEAK_Z * 0.94, wz)
    up_slope = sstep_np(0.36, 0.72, nz)
    flat_ledge = sstep_np(0.56, 0.84, nz)
    # Negative curvature = convex limestone arête/rib; positive = concave gully/cleft
    arete_crest = sstep_np(-0.15, -2.4, v_curv)
    hollow_dip = sstep_np(0.25, 2.8, v_curv)

    # Graphic moss & jungle canopy mask (NO horizontal zebra stripes!):
    # - Lush rainforest foothill apron up to ~95 m on gentler slopes
    # - Upward-facing broken tepui ledges & shoulder caps (`nz > 0.54`)
    # - Organic vertical rain-seepage moss curtains tucked into concave karst gullies
    # - Sheer vertical karst limestone walls stay clean, monumental exposed rock!
    foothill_canopy = sstep_np(118.0, 20.0, wz + 32.0 * grove) * sstep_np(0.22, 0.58, nz)
    shelf_moss = np.clip(0.92 * flat_ledge + 0.42 * v_shelf * up_slope, 0.0, 1.0)
    gully_moss = (
        0.58
        * v_gully
        * sstep_np(220.0, 55.0, wz + 28.0 * grove)
        * sstep_np(0.18, 0.52, nz)
    )
    crown_tuft = sstep_np(135.0, 265.0, wz) * sstep_np(0.54, 0.84, nz) * 0.88
    above_ground = sstep_np(-12.0, 12.0, wz)
    moss_mask = np.clip(
        np.maximum.reduce([foothill_canopy * 0.94, shelf_moss * 0.92, gully_moss, crown_tuft]),
        0.0,
        0.95,
    ) * above_ground

    # 1. Weathered karst limestone linear COLOR_0 (snow-free, bold sunlit-vs-shade contrast):
    c_karst_low = np.array([0.56, 0.72, 0.80], dtype=np.float64)    # cool misty blue-jade base
    c_karst_mid = np.array([0.84, 0.90, 0.90], dtype=np.float64)    # crisp weathered karst #546158
    c_karst_top = np.array([1.00, 1.00, 0.96], dtype=np.float64)    # sunlit pale limestone faces

    t_lo = np.clip(alt_t * 1.9, 0.0, 1.0)[:, None]
    t_hi = np.clip((alt_t - 0.42) * 1.80, 0.0, 1.0)[:, None]
    rock_col = c_karst_low * (1.0 - t_lo) + c_karst_mid * t_lo
    rock_col = rock_col * (1.0 - t_hi) + c_karst_top * t_hi

    # Subtle weathered mineral bedding + convex limestone arête highlight
    rock_col *= (1.0 + 0.12 * strata + 0.09 * rain_streak + 0.13 * arete_crest)[:, None]

    # 2. Lush tropical jungle moss & stepped canopy linear COLOR_0 (palette-locked):
    c_moss_deep = np.array([0.36, 0.74, 0.52], dtype=np.float64)    # cool teal-emerald understory
    c_moss_mid = np.array([0.46, 0.90, 0.46], dtype=np.float64)     # rich emerald rainforest
    c_moss_sun = np.array([0.76, 1.00, 0.42], dtype=np.float64)     # sunlit crown moss/canopy #6BA346

    m_t = np.clip(0.22 + 0.50 * alt_t + 0.36 * flat_ledge + 0.18 * arete_crest + 0.22 * grove, 0.0, 1.0)
    mt1 = np.clip(m_t * 2.0, 0.0, 1.0)[:, None]
    mt2 = np.clip((m_t - 0.5) * 2.0, 0.0, 1.0)[:, None]
    moss_col = c_moss_deep * (1.0 - mt1) + c_moss_mid * mt1
    moss_col = moss_col * (1.0 - mt2) + c_moss_sun * mt2

    col_lin = rock_col * (1.0 - moss_mask[:, None]) + moss_col * moss_mask[:, None]

    # 3. Cool blue-teal humid ambient occlusion inside V-cleft, chutes, gullies & -100 m apron
    cleft_ao = v_cleft * sstep_np(255.0, 125.0, wz)
    ao = (
        0.95
        + 0.08 * nz
        - 0.18 * v_gully
        - 0.24 * cleft_ao
        - 0.12 * hollow_dip
        + 0.05 * grove
    )
    cool_t = np.clip(
        0.48 * v_gully + 0.65 * cleft_ao + 0.32 * hollow_dip + sstep_np(6.0, Z_MIN, wz) * 0.70,
        0.0,
        1.0,
    )
    col_lin[:, 0] *= ao * (1.0 - 0.18 * cool_t)
    col_lin[:, 1] *= ao * (1.0 - 0.04 * cool_t)
    col_lin[:, 2] *= ao * (1.0 + 0.14 * cool_t)

    apron_ao = 0.76 + 0.24 * sstep_np(Z_MIN, 18.0, wz)
    col_lin *= apron_ao[:, None]
    col_lin = np.clip(col_lin, 0.36, 1.0)

    # Diagonal, gently noise-warped position UVs so stone_karst_mossy.png reads as calm
    # weathered limestone grain with ZERO periodic horizontal striping across the tall fangs!
    u_coord = (wx * 0.78 + wy * 0.56 + 0.18 * wz) / 118.0 + 0.14 * grove
    v_coord = (wz * 0.62 + 0.42 * wx - 0.28 * wy) / 138.0 + 0.18 * strata
    uv = np.column_stack((u_coord, v_coord))

    loop_vids = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    for existing_uv in list(mesh.uv_layers):
        mesh.uv_layers.remove(existing_uv)
    uv_layer = mesh.uv_layers.new(name="UVMap")
    uv_layer.data.foreach_set("uv", uv[loop_vids].astype(np.float32).ravel())

    for existing_col in list(mesh.color_attributes):
        mesh.color_attributes.remove(existing_col)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0

    rgba = np.ones((len(mesh.loops), 4), dtype=np.float32)
    rgba[:, :3] = col_lin[loop_vids].astype(np.float32)
    layer.data.foreach_set("color", rgba.ravel())


# ---------------------------------------------------------------------------
# Material (Reads `stone_karst_mossy.png` Read-Only)
# ---------------------------------------------------------------------------


def build_karst_material(tex_path: str) -> bpy.types.Material:
    if not os.path.isfile(tex_path):
        raise FileNotFoundError(f"Expected read-only texture at {tex_path}")
    mat = bpy.data.materials.new(name=MAT_NAME)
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
    tex.extension = "REPEAT"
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


def create_hero_peak_object(tex_path: str) -> bpy.types.Object:
    mesh = build_jungle_hero_peak_mesh()
    mat = build_karst_material(tex_path)
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    # Paint continuous UVs & smooth linear COLOR_0 BEFORE selective EdgeSplit
    paint_jungle_karst_peak(obj.data)
    obj.data.update()

    # Apply EDGE_SPLIT strictly on marked sharp geological arêtes (>= 36 deg) + flat bottom cap
    es = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    es.use_edge_angle = False
    es.use_edge_sharp = True
    return obj


# ---------------------------------------------------------------------------
# glTF Export & Strict Automated Verification
# ---------------------------------------------------------------------------


def _check_closed_shells(pos: np.ndarray, indices: np.ndarray) -> tuple[int, int, list[float]]:
    """Weld coincident split-edge vertices and verify every closed shell is watertight & outward."""
    q = np.round(pos * 1000.0).astype(np.int64)
    _, inv = np.unique(q, axis=0, return_inverse=True)
    tri_u = inv[indices]
    n_u = int(inv.max()) + 1
    edges = np.stack((tri_u, np.roll(tri_u, -1, axis=1)), axis=-1).reshape(-1, 2)
    _, counts = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    assert np.all(counts == 2), f"Open or non-manifold surface (edge counts={np.unique(counts)})"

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
        shell_vols.append(round(vol, 1))

    inverted = sum(1 for v in shell_vols if v <= 0.0)
    return len(shell_vols), inverted, shell_vols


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
        m["name"] = MAT_NAME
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


def verify_gltf(gltf_path: str) -> dict:
    with open(gltf_path, "r", encoding="utf-8") as f:
        doc = json.load(f)
    bin_path = os.path.join(os.path.dirname(gltf_path), doc["buffers"][0]["uri"])
    with open(bin_path, "rb") as f:
        blob = f.read()

    assert len(doc.get("images", [])) == 1, f"Expected 1 image, got {len(doc.get('images', []))}"
    assert doc["images"][0]["uri"] == f"../textures/{TEX_NAME}", f"Bad URI: {doc['images'][0]['uri']}"

    prim = doc["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]
    assert "COLOR_0" in attrs and "COLOR_1" not in attrs, f"Bad color slots: {list(attrs.keys())}"

    def _read(acc_idx: int, width: int) -> np.ndarray:
        acc = doc["accessors"][acc_idx]
        bv = doc["bufferViews"][acc["bufferView"]]
        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        return np.frombuffer(blob, dtype="<f4", count=acc["count"] * width, offset=start).reshape(-1, width)

    pos = _read(attrs["POSITION"], 3)
    nrm = _read(attrs["NORMAL"], 3)
    uv = _read(attrs["TEXCOORD_0"], 2)

    idx_acc = doc["accessors"][prim["indices"]]
    idx_bv = doc["bufferViews"][idx_acc["bufferView"]]
    idx_start = idx_bv.get("byteOffset", 0) + idx_acc.get("byteOffset", 0)
    idx_dt = {5121: "<u1", 5123: "<u2", 5125: "<u4"}[idx_acc["componentType"]]
    indices = np.frombuffer(blob, dtype=idx_dt, count=idx_acc["count"], offset=idx_start).reshape(-1, 3)

    v0, v1, v2 = pos[indices[:, 0]], pos[indices[:, 1]], pos[indices[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    signed_vol = float(np.sum(np.einsum("ij,ij->i", v0, fn)) / 6.0)
    n_shells, n_inverted, shell_vols = _check_closed_shells(pos, indices)

    vn_avg = (nrm[indices[:, 0]] + nrm[indices[:, 1]] + nrm[indices[:, 2]]) / 3.0
    winding_ok = int(np.sum(np.einsum("ij,ij->i", fn, vn_avg) > 0.0))
    winding_total = int(indices.shape[0])

    # Verify both twin fangs exist clearly in glTF X (+/-) and Y (up)
    left_peak_y = float(pos[pos[:, 0] > 20.0, 1].max())
    right_peak_y = float(pos[pos[:, 0] < -20.0, 1].max())
    cleft_saddle_y = float(pos[(np.abs(pos[:, 0]) < 12.0) & (np.abs(pos[:, 2]) < 40.0), 1].max())

    c_acc = doc["accessors"][attrs["COLOR_0"]]
    c_bv = doc["bufferViews"][c_acc["bufferView"]]
    c_start = c_bv.get("byteOffset", 0) + c_acc.get("byteOffset", 0)
    ncomp = 4 if c_acc["type"] == "VEC4" else 3
    if c_acc["componentType"] == 5123:
        c_lin = np.frombuffer(blob, dtype="<u2", count=c_acc["count"] * ncomp, offset=c_start).reshape(-1, ncomp)[:, :3] / 65535.0
    elif c_acc["componentType"] == 5121:
        c_lin = np.frombuffer(blob, dtype="<u1", count=c_acc["count"] * ncomp, offset=c_start).reshape(-1, ncomp)[:, :3] / 255.0
    else:
        c_lin = np.frombuffer(blob, dtype="<f4", count=c_acc["count"] * ncomp, offset=c_start).reshape(-1, ncomp)[:, :3]

    # Sample actual stone_karst_mossy.png * linear COLOR_0 for sRGB luminance check
    image = bpy.data.images.load(os.path.join(TEX_DIR, TEX_NAME), check_existing=True)
    w, h = image.size
    pixels = np.array(image.pixels[:], dtype=np.float64).reshape(h, w, 4)
    tx = (uv[:, 0] * w).astype(int) % w
    ty = ((1.0 - uv[:, 1]) * h).astype(int) % h
    tex_srgb = pixels[ty, tx, :3]
    eff_lin = c_lin * srgb_to_lin_np(tex_srgb)
    eff_srgb = np.where(eff_lin <= 0.0031308, 12.92 * eff_lin, 1.055 * (eff_lin ** (1.0 / 2.4)) - 0.055)
    luma = 0.2126 * eff_srgb[:, 0] + 0.7152 * eff_srgb[:, 1] + 0.0722 * eff_srgb[:, 2]

    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)
    max_r = float(np.max(np.hypot(pos[:, 0], pos[:, 2])))

    stats = {
        "id": ASSET_ID,
        "triangles": int(indices.shape[0]),
        "vertices": int(pos.shape[0]),
        "above_ground_m": round(float(maxs[1]), 3),
        "buried_depth_m": round(float(mins[1]), 3),
        "height_m": round(float(maxs[1] - mins[1]), 3),
        "left_fang_m": round(left_peak_y, 2),
        "right_fang_m": round(right_peak_y, 2),
        "cleft_saddle_m": round(cleft_saddle_y, 2),
        "cleft_drop_m": round(min(left_peak_y, right_peak_y) - cleft_saddle_y, 2),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(float(v), 3) for v in mins],
        "aabb_max_m": [round(float(v), 3) for v in maxs],
        "aabb_size_m": [round(float(maxs[i] - mins[i]), 3) for i in range(3)],
        "c0_lin_min": round(float(c_lin.min()), 4),
        "c0_lin_max": round(float(c_lin.max()), 4),
        "srgb_luma_min": round(float(luma.min()), 4),
        "srgb_luma_max": round(float(luma.max()), 4),
        "closed_shells": n_shells,
        "inverted_closed_shells": n_inverted,
        "signed_volume_m3": round(signed_vol, 1),
        "winding_matches_normal": f"{winding_ok}/{winding_total}",
        "texture_uri": doc["images"][0]["uri"],
    }
    print("GLTF_STATS:")
    print(json.dumps(stats, indent=2))

    assert abs(float(mins[1]) - Z_MIN) < 0.05, f"min_y={mins[1]:.3f} != {Z_MIN}"
    assert n_shells == 1 and n_inverted == 0, f"Expected 1 clean closed shell, got shells={n_shells}, inv={n_inverted}"
    assert signed_vol > 0.0, f"Negative signed volume: {signed_vol}"
    assert winding_ok == winding_total, f"Normal winding mismatch: {winding_ok}/{winding_total}"
    assert float(c_lin.min()) >= 0.27, f"COLOR_0 min below 0.27: {c_lin.min():.4f}"
    assert float(luma.min()) >= 0.18 and float(luma.max()) <= 0.88, (
        f"sRGB luma [{luma.min():.3f}..{luma.max():.3f}] outside [0.18..0.88]"
    )
    stray_pngs = [f for f in os.listdir(MODELS_DIR) if f.lower().endswith(".png")]
    assert not stray_pngs, f"Stray PNGs in {MODELS_DIR}: {stray_pngs}"
    return stats


# ---------------------------------------------------------------------------
# Jungle Daylight & Golden-Hour Multi-Panel Previews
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
    return mat


def _set_jungle_sky(scene: bpy.types.Scene, golden: bool = False) -> None:
    world = scene.world or bpy.data.worlds.new("JungleHeroPreview")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")

    if golden:
        # Jungle golden hour: horizon #F0C684 -> zenith #385E7A
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (
            srgb_to_lin_scalar(0.941),
            srgb_to_lin_scalar(0.776),
            srgb_to_lin_scalar(0.518),
            1.0,
        )
        ramp.color_ramp.elements[1].position = 0.44
        ramp.color_ramp.elements[1].color = (
            srgb_to_lin_scalar(0.220),
            srgb_to_lin_scalar(0.369),
            srgb_to_lin_scalar(0.478),
            1.0,
        )
        bg.inputs["Strength"].default_value = 0.95
    else:
        # Jungle day sky: horizon #B4DCCB -> zenith #2B748C
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (
            srgb_to_lin_scalar(0.706),
            srgb_to_lin_scalar(0.863),
            srgb_to_lin_scalar(0.796),
            1.0,
        )
        ramp.color_ramp.elements[1].position = 0.44
        ramp.color_ramp.elements[1].color = (
            srgb_to_lin_scalar(0.169),
            srgb_to_lin_scalar(0.455),
            srgb_to_lin_scalar(0.549),
            1.0,
        )
        bg.inputs["Strength"].default_value = 0.92

    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    links.new(bg.outputs["Background"], out.inputs["Surface"])


def _setup_jungle_lighting(scene: bpy.types.Scene) -> tuple[bpy.types.Object, bpy.types.Object]:
    _set_jungle_sky(scene, golden=False)

    sun_d = bpy.data.lights.new("JungleSun", type="SUN")
    sun_d.energy = 3.6
    sun_d.color = (1.0, 0.95, 0.84)
    sun_d.angle = math.radians(1.2)
    sun_o = bpy.data.objects.new("JungleSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = (Vector((-0.68, -0.42, -0.58)).normalized()).to_track_quat("-Z", "Y").to_euler()

    fill_d = bpy.data.lights.new("HumidFill", type="SUN")
    fill_d.energy = 0.85
    fill_d.color = (0.56, 0.86, 0.84)
    fill_o = bpy.data.objects.new("HumidFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = (Vector((0.72, -0.32, -0.52)).normalized()).to_track_quat("-Z", "Y").to_euler()
    return sun_o, fill_o


def _import_flanking_massif(gltf_name: str, obj_name: str) -> bpy.types.Object | None:
    path = os.path.join(MODELS_DIR, gltf_name)
    if not os.path.isfile(path):
        return None
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    added = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    if not added:
        return None
    obj = added[0]
    obj.name = obj_name
    return obj


def _render_view(scene, cam_obj, loc, target, lens, res_x, res_y, out_path):
    cam_obj.location = Vector(loc)
    fwd = (Vector(target) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam_obj.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam_obj.data.lens = lens
    cam_obj.data.clip_start = 2.0
    cam_obj.data.clip_end = 20000.0
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"rendered {out_path}")


def _apply_jungle_haze(px: np.ndarray, golden: bool = False) -> np.ndarray:
    """Apply subtle simulated distant karst valley haze on horizon portrait panels."""
    h, _, _ = px.shape
    y_norm = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    haze_w = (0.20 * (1.0 - 0.55 * y_norm)).astype(np.float32)
    haze_col = (
        np.array([[[0.72, 0.61, 0.55]]], dtype=np.float32)  # #B89C8C golden mist
        if golden
        else np.array([[[0.49, 0.69, 0.64]]], dtype=np.float32)  # #7CB0A2 jade mist
    )
    out = px.copy()
    out[..., :3] = out[..., :3] * (1.0 - haze_w) + haze_col * haze_w
    return out


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    cw, ch = w * 2, h * 2
    canvas = np.zeros((ch, cw, 4), dtype=np.float32)
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    for idx, (im, (ox, oy)) in enumerate(zip(imgs, placements)):
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        if idx == 0:
            px = _apply_jungle_haze(px, golden=False)
        elif idx == 2:
            px = _apply_jungle_haze(px, golden=True)
        canvas[oy : oy + h, ox : ox + w, :] = px
        bpy.data.images.remove(im)
    canvas[h - 2 : h + 2, :, :3] = (0.06, 0.12, 0.12)
    canvas[:, w - 2 : w + 2, :3] = (0.06, 0.12, 0.12)

    out_img = bpy.data.images.new("_pass2_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def render_draft_preview(peak_obj: bpy.types.Object) -> str:
    """Pass 1 draft preview: quick front valley portrait (+Y -> -Y)."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.05

    _setup_jungle_lighting(scene)
    bpy.ops.mesh.primitive_plane_add(size=12000.0, location=(0.0, 0.0, 0.0))
    valley = bpy.context.active_object
    valley.data.materials.append(
        _make_flat_mat(
            "_ValleyMat",
            (srgb_to_lin_scalar(0.18), srgb_to_lin_scalar(0.35), srgb_to_lin_scalar(0.21), 1.0),
        )
    )

    cam_d = bpy.data.cameras.new("DraftCam")
    cam_o = bpy.data.objects.new("DraftCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_draft.png")
    _render_view(scene, cam_o, (40.0, 1180.0, 58.0), (0.0, 0.0, 145.0), 42.0, 960, 600, out_path)
    return out_path


def render_final_preview(peak_obj: bpy.types.Object) -> str:
    """Render Pass 2 HD 2x2 verification sheet (`tools/models/previews/pp_jungle_hero_peak.png`):
    Top-Left:     Hero Valley Portrait (+Y -> -Y, local -Z front, jungle day haze)
    Top-Right:    Twin-Fang Crown, V-Cleft & Stepped Mossy Karst Ledge Close-Up
    Bottom-Left:  Oblique Side/Rear 3/4 + Flanking `pp_massif_jungle_ridge` Scale Check
    Bottom-Right: Isolated Translucent Z=0 Datum Plane Verifying Flared -100 m Apron
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 28
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.02

    sun_o, _ = _setup_jungle_lighting(scene)

    bpy.ops.mesh.primitive_plane_add(size=18000.0, location=(0.0, 0.0, 0.0))
    valley = bpy.context.active_object
    valley.name = "_preview_valley"
    valley.data.materials.append(
        _make_flat_mat(
            "_ValleyMat",
            (srgb_to_lin_scalar(0.18), srgb_to_lin_scalar(0.35), srgb_to_lin_scalar(0.21), 1.0),
        )
    )

    bpy.ops.mesh.primitive_plane_add(size=1100.0, location=(0.0, 0.0, 0.0))
    datum = bpy.context.active_object
    datum.name = "_preview_datum_z0"
    datum.data.materials.append(_make_flat_mat("_DatumMat", (0.14, 0.74, 0.78, 1.0), alpha=0.35))
    datum.hide_render = True

    ridge_l = _import_flanking_massif("pp_massif_jungle_ridge.gltf", "_flank_ridge_l")
    ridge_r = _import_flanking_massif("pp_massif_jungle_ridge.gltf", "_flank_ridge_r")
    for fl in (ridge_l, ridge_r):
        if fl is not None:
            fl.hide_render = True

    cam_d = bpy.data.cameras.new("Pass2Cam")
    cam_o = bpy.data.objects.new("Pass2Cam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 800, 500
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_jhp_{i}.png") for i in range(4)]

    # Panel 0 (Top-Left): Hero Front Portrait (+Y -> -Y, local -Z facing rider, low valley angle)
    valley.hide_render = False
    datum.hide_render = True
    _render_view(scene, cam_o, (24.0, 1140.0, 46.0), (0.0, 0.0, 148.0), 42.0, pw, ph, tmp[0])

    # Panel 1 (Top-Right): Close-up on twin fangs, sky V-cleft, karst cleavage & mossy shelves
    _render_view(scene, cam_o, (165.0, 580.0, 198.0), (0.0, 0.0, 206.0), 44.0, pw, ph, tmp[1])

    # Panel 2 (Bottom-Left): Golden-hour backlit silhouette + flanking jungle massifs (concept-jungle-golden.jpg check!)
    _set_jungle_sky(scene, golden=True)
    sun_o.data.energy = 3.2
    sun_o.data.color = (1.0, 0.76, 0.44)
    sun_o.rotation_euler = (Vector((-0.36, 0.72, -0.34)).normalized()).to_track_quat("-Z", "Y").to_euler()
    if ridge_l is not None:
        ridge_l.location = (580.0, -140.0, -24.0)
        ridge_l.rotation_euler = (0.0, 0.0, math.radians(-18.0))
        ridge_l.scale = (0.56, 0.56, 0.56)
        ridge_l.hide_render = False
    if ridge_r is not None:
        ridge_r.location = (-580.0, -125.0, -24.0)
        ridge_r.rotation_euler = (0.0, 0.0, math.radians(164.0))
        ridge_r.scale = (0.52, 0.52, 0.52)
        ridge_r.hide_render = False
    _render_view(scene, cam_o, (-260.0, 1480.0, 96.0), (0.0, -20.0, 134.0), 38.0, pw, ph, tmp[2])

    # Panel 3 (Bottom-Right): Isolated 3/4 rear/side view in daylight with translucent Z=0 plane showing -100 m apron
    _set_jungle_sky(scene, golden=False)
    sun_o.data.energy = 3.6
    sun_o.data.color = (1.0, 0.95, 0.84)
    valley.hide_render = True
    for fl in (ridge_l, ridge_r):
        if fl is not None:
            fl.hide_render = True
    datum.hide_render = False
    sun_o.rotation_euler = (Vector((0.64, 0.48, -0.58)).normalized()).to_track_quat("-Z", "Y").to_euler()
    _render_view(scene, cam_o, (460.0, -780.0, 134.0), (0.0, 0.0, 72.0), 38.0, pw, ph, tmp[3])

    out_sheet = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    _stitch_2x2(tmp, out_sheet)
    for p in tmp:
        if os.path.isfile(p):
            os.remove(p)
    return out_sheet


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tex_path = os.path.join(TEX_DIR, TEX_NAME)
    peak_obj = create_hero_peak_object(tex_path)
    out_gltf = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
    export_gltf(peak_obj, out_gltf)
    verify_gltf(out_gltf)
    if "--no-render" not in sys.argv:
        if "--draft" in sys.argv:
            render_draft_preview(peak_obj)
        else:
            render_final_preview(peak_obj)
    print("PP_JUNGLE_HERO_PEAK_PASS2_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
