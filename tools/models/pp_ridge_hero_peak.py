# SPDX-License-Identifier: CC0-1.0
"""Sculpted Limestone Escarpment Horizon Hero Massif (`pp_ridge_hero_peak`).

Replaces the legacy procedural `HorizonPeak` cone on `"kind": "ridge"` themes
(`vineyard.json` / Vineyard Terraces and `gorge.json` / Double Crossover) with
a handcrafted, smooth-sculpted Mediterranean / temperate limestone mountain
massif matching the exact hero contract of `pp_mount_penguin`,
`pp_jungle_hero_peak`, and `pp_fjord_hero_wall`:

- Single unified, watertight, smooth-sculpted limestone escarpment
  (HEX_RINGS = 44 uniform equilateral hex-disk + 4 flared concave buried apron
  rings down to Blender Z = -100.0 m, ~13,400 tris, 1 closed shell, 0 inverted).
- Asymmetric Sainte-Victoire / Apuan limestone skyline (never a cone):
  proud canted main citadel crown (+278 m), offset west companion crag (+224 m)
  across a graceful wind-carved col saddle, east escarpment bastion (+182 m),
  sweeping limestone buttress ribs, shadowed couloirs, and broken limestone
  bedding ledges with selective sharp creases (`EDGE_SPLIT` at 38 deg).
- Front hero face aims along Blender `+Y` (glTF `-Z`), matching
  `plan_catalog_horizon_hero` inward-aiming placement, with front apron reach
  kept strictly inside `HORIZON_HERO_FRONT_APRON_M` (240.15 m).
- 100% snow-free; reuses `../textures/rock_coast_headland.png` read-only with
  sunlit pale limestone crests, cool slate-blue cliff recesses, warm olive-sage
  foothill benches, and golden Mediterranean piedmont haze on the flared apron.
- Single opaque, single-sided matte material (`Limestone_Hero_Massif`,
  roughness 0.96, metallic 0.0, specular 0.0).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_ridge_hero_peak.py"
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
from mathutils import Vector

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
    sstep_np,
)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
TARGET_DIR = os.path.join(ROOT, "target")

ASSET_ID = "pp_ridge_hero_peak"
TEX_NAME = "rock_coast_headland.png"
MAT_NAME = "Limestone_Hero_Massif"

Z_MIN = -100.0
PRIMARY_PEAK_Z = 292.0
HEX_RINGS = 44
SHARP_ANGLE_DEG = 35.0


# ---------------------------------------------------------------------------
# Sculpting Primitives
# ---------------------------------------------------------------------------


def _escarpment_peak(
    px: np.ndarray,
    py: np.ndarray,
    cx: float,
    cy: float,
    height: float,
    rx: float,
    ry_front: float,
    ry_back: float,
    angle: float = 0.0,
    steepness: float = 1.48,
    crown_flat: float = 0.14,
    tilt: tuple[float, float] = (0.0, 0.0),
) -> np.ndarray:
    """Asymmetric limestone escarpment peak: steeper cliff face toward +Y (front),
    longer sweeping dip-slope toward -Y (back), weathered beveled ridge crown.
    """
    ca, sa = math.cos(angle), math.sin(angle)
    dx = px - cx
    dy = py - cy
    lx = (dx * ca + dy * sa) / rx
    ly_raw = -dx * sa + dy * ca
    ry = np.where(ly_raw >= 0.0, ry_front, ry_back)
    ly = ly_raw / ry

    r2 = lx * lx + ly * ly
    r4 = (lx ** 4) + (ly ** 4)
    r_eff = np.sqrt(0.80 * r2 + 0.20 * np.sqrt(r4 + 1e-8) + crown_flat * crown_flat) - crown_flat
    r_eff = np.maximum(0.0, r_eff)

    body = np.exp(-1.12 * (r_eff ** steepness))
    tx, ty = tilt
    slant = 1.0 + (tx * lx + ty * ly) * np.exp(-1.5 * r2)
    return height * body * np.clip(slant, 0.85, 1.14)


def _ridge_buttress(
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
    crest_sharp: float = 6.0,
    power: float = 1.24,
    height_exp: float = 1.18,
) -> np.ndarray:
    """Sweeping limestone spur rib radiating from a crest down into the foothills."""
    _, t, signed = dist_to_segment_2d(px, py, ax, ay, bx, by)
    bow_shift = curve_bow * np.sin(t * math.pi)
    eff_perp = np.abs(signed - bow_shift)
    vx, vy = bx - ax, by - ay
    seg_len = math.hypot(vx, vy) + 1e-6
    along_raw = ((px - ax) * vx + (py - ay) * vy) / (seg_len * seg_len)
    end_over = np.maximum(0.0, np.maximum(-along_raw, along_raw - 1.0)) * seg_len
    d_eff = np.sqrt(eff_perp * eff_perp + end_over * end_over + crest_sharp * crest_sharp) - crest_sharp
    w = width_a + (width_b - width_a) * (t ** 0.85)
    z_crest = zb + (za - zb) * ((1.0 - t) ** height_exp)
    profile = np.exp(-((np.maximum(0.0, d_eff) / w) ** power))
    return z_crest * profile


def _carve_couloir(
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
    """Curved limestone erosion gully / shadow chute mask [0..1]."""
    _, t, signed = dist_to_segment_2d(px, py, ax, ay, bx, by)
    bow = curve_bow * np.sin(t * math.pi)
    w = width_a + (width_b - width_a) * t
    along_env = np.sin(np.clip(t, 0.0, 1.0) * math.pi) ** 0.65
    return np.exp(-(((signed - bow) / w) ** 2)) * along_env


def _apply_limestone_ledges(
    z: np.ndarray,
    benches: list[tuple[float, float, float]],
    mask: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Carve subtle stepped limestone bedding ledges into the escarpment."""
    z_out = z.copy()
    shelf_mask = np.zeros_like(z)
    for bz, half_band, strength in benches:
        d = (z_out - bz) / half_band
        bell = np.exp(-(d * d))
        z_out = z_out - strength * half_band * np.tanh(d) * bell * mask
        shelf_mask = np.maximum(shelf_mask, bell * mask)
    return z_out, np.clip(shelf_mask, 0.0, 1.0)


# ---------------------------------------------------------------------------
# Unified Monolithic Limestone Escarpment Builder
# ---------------------------------------------------------------------------


def build_ridge_hero_peak_mesh() -> bpy.types.Mesh:
    """Build `pp_ridge_hero_peak` as one watertight, smooth-sculpted massif."""
    ux, uy, ur, disk_faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)

    # Broad elongated Mediterranean mountain massif footprint (~650 m wide x ~320 m deep at Z=0,
    # flaring cleanly to ~860 m x ~450 m at Z=-100 m; front +Y apron stays <= 235 m < 240.15 m).
    plan_mod = (
        1.0
        + 0.07 * np.cos(2.0 * (ang - 0.14))
        + 0.04 * np.sin(3.0 * ang + 0.52)
        + 0.025 * np.cos(5.0 * ang - 0.30)
    )
    x = ux * 324.0 * plan_mod
    y = uy * 158.0 * plan_mod

    # 1. PRIMARY ASYMMETRIC LIMESTONE CITADEL CROWN (Sainte-Victoire / Apuan prow)
    #    Positioned slightly off-center (-X = rider's right) with a crisp steep sunlit
    #    cliff face toward +Y (glTF -Z) and a sweeping dip-slope toward -Y.
    main_crown = _escarpment_peak(
        x, y,
        cx=-52.0, cy=-12.0,
        height=284.0,
        rx=124.0, ry_front=76.0, ry_back=106.0,
        angle=math.radians(8.0),
        steepness=1.52,
        crown_flat=0.14,
        tilt=(-0.14, 0.09),
    )

    # Secondary proud upper limestone cliff bastion just forward-left of the main crown
    main_prow = _escarpment_peak(
        x, y,
        cx=-10.0, cy=14.0,
        height=228.0,
        rx=78.0, ry_front=56.0, ry_back=76.0,
        angle=math.radians(-6.0),
        steepness=1.56,
        crown_flat=0.18,
        tilt=(0.10, 0.08),
    )

    # 2. SECONDARY COMPANION CRAG (rider's left, +X) across a sweeping wind-carved saddle col
    west_crag = _escarpment_peak(
        x, y,
        cx=128.0, cy=-4.0,
        height=226.0,
        rx=104.0, ry_front=68.0, ry_back=94.0,
        angle=math.radians(-11.0),
        steepness=1.48,
        crown_flat=0.16,
        tilt=(0.15, 0.06),
    )

    # 3. STEPPED OUTER ESCARPMENT SHOULDERS (flowing naturally into flanking hills)
    east_bastion = _escarpment_peak(
        x, y,
        cx=-188.0, cy=6.0,
        height=176.0,
        rx=102.0, ry_front=72.0, ry_back=88.0,
        angle=math.radians(14.0),
        steepness=1.42,
        crown_flat=0.22,
        tilt=(-0.12, 0.05),
    )
    west_shoulder = _escarpment_peak(
        x, y,
        cx=238.0, cy=10.0,
        height=138.0,
        rx=98.0, ry_front=76.0, ry_back=88.0,
        angle=math.radians(-15.0),
        steepness=1.34,
        crown_flat=0.24,
        tilt=(0.10, 0.04),
    )

    # 4. REAR BACK-SLOPE MASSES (solid mountain volume from side & aerial views)
    rear_main = _escarpment_peak(
        x, y,
        cx=-36.0, cy=-76.0,
        height=202.0,
        rx=142.0, ry_front=82.0, ry_back=72.0,
        angle=math.radians(5.0),
        steepness=1.36,
        crown_flat=0.20,
        tilt=(-0.06, -0.08),
    )
    rear_west = _escarpment_peak(
        x, y,
        cx=104.0, cy=-68.0,
        height=168.0,
        rx=118.0, ry_front=78.0, ry_back=68.0,
        angle=math.radians(-8.0),
        steepness=1.34,
        crown_flat=0.22,
        tilt=(0.06, -0.08),
    )

    # Connecting serrated high limestone ridge crest between main crown and west crag
    crest_link = _ridge_buttress(
        x, y, -52.0, -12.0, 260.0, 128.0, -4.0, 214.0,
        width_a=48.0, width_b=44.0, curve_bow=-16.0, crest_sharp=5.0, power=1.22, height_exp=1.0,
    )

    # 5. SWEEPING RADIATING LIMESTONE BUTTRESS SPURS (rooting the escarpment into foothills)
    buttresses = [
        # Front (+Y) sunlit limestone spurs
        _ridge_buttress(x, y, -52.0, -10.0, 262.0, -76.0, 138.0, 0.0, 32.0, 74.0, curve_bow=14.0, crest_sharp=4.5, power=1.18, height_exp=1.24),
        _ridge_buttress(x, y, -12.0, 12.0, 224.0, 16.0, 144.0, 0.0, 28.0, 68.0, curve_bow=-10.0, crest_sharp=4.5, power=1.18, height_exp=1.26),
        _ridge_buttress(x, y, 126.0, -4.0, 214.0, 112.0, 138.0, 0.0, 30.0, 72.0, curve_bow=-12.0, crest_sharp=5.0, power=1.18, height_exp=1.22),
        _ridge_buttress(x, y, -184.0, 6.0, 168.0, -298.0, 48.0, 0.0, 36.0, 82.0, curve_bow=14.0, crest_sharp=5.5, power=1.20, height_exp=1.15),
        _ridge_buttress(x, y, 228.0, 10.0, 136.0, 308.0, 40.0, 0.0, 36.0, 80.0, curve_bow=-12.0, crest_sharp=5.5, power=1.20, height_exp=1.15),
        _ridge_buttress(x, y, -148.0, 8.0, 178.0, -210.0, 126.0, 0.0, 30.0, 70.0, curve_bow=10.0, crest_sharp=5.0, power=1.18, height_exp=1.22),
        _ridge_buttress(x, y, 184.0, 6.0, 154.0, 218.0, 122.0, 0.0, 30.0, 70.0, curve_bow=-10.0, crest_sharp=5.0, power=1.18, height_exp=1.22),
        # Rear (-Y) anchoring dip-slope ridges
        _ridge_buttress(x, y, -52.0, -16.0, 240.0, -148.0, -142.0, 0.0, 38.0, 82.0, curve_bow=-14.0, crest_sharp=5.5, power=1.20, height_exp=1.16),
        _ridge_buttress(x, y, 124.0, -8.0, 200.0, 182.0, -138.0, 0.0, 36.0, 78.0, curve_bow=14.0, crest_sharp=5.5, power=1.20, height_exp=1.16),
        _ridge_buttress(x, y, 24.0, -32.0, 188.0, 28.0, -148.0, 0.0, 38.0, 82.0, curve_bow=-8.0, crest_sharp=6.0, power=1.22, height_exp=1.18),
    ]

    # Organic smooth-max fusion so the mountain reads as one monumental geological massif
    z = smax_np(main_crown, west_crag, 22.0)
    z = smax_np(z, main_prow, 18.0)
    z = smax_np(z, crest_link, 16.0)
    for sub in (east_bastion, west_shoulder, rear_main, rear_west):
        z = smax_np(z, sub, 24.0)
    for rib in buttresses:
        z = smax_np(z, rib, 20.0)

    # 6. GRACEFUL COL SADDLE & SHADOW COULOIR GULLIES
    col_notch = np.exp(-(((x - 42.0) / 36.0) ** 2)) * np.exp(-(((y + 4.0) / 115.0) ** 2))
    couloirs = [
        _carve_couloir(x, y, 42.0, -6.0, 56.0, 148.0, 18.0, 38.0, curve_bow=-10.0),
        _carve_couloir(x, y, -124.0, 4.0, -146.0, 144.0, 15.0, 32.0, curve_bow=9.0),
        _carve_couloir(x, y, -32.0, 22.0, -28.0, 146.0, 13.0, 28.0, curve_bow=8.0),
        _carve_couloir(x, y, 174.0, 6.0, 184.0, 138.0, 15.0, 30.0, curve_bow=-8.0),
        _carve_couloir(x, y, 36.0, -14.0, 24.0, -146.0, 18.0, 36.0, curve_bow=10.0),
    ]
    gully_mask = np.clip(np.maximum.reduce(couloirs), 0.0, 1.0)

    # Gently deepen the central col so the two peaks have a crisp silhouette valley
    z = z - 36.0 * col_notch * sstep_np(88.0, 210.0, z)
    z = z - 26.0 * gully_mask * sstep_np(20.0, 120.0, z) * (1.0 - sstep_np(225.0, 276.0, z))

    # 7. CHISELED LIMESTONE ARÊTES & STRATIFIED POWER-VORONOI CLEAVAGE PLANES
    bearing = np.arctan2(y, x)
    flute_env = sstep_np(0.08, 0.34, ur) * (1.0 - sstep_np(0.86, 1.0, ur))
    aretes = np.zeros_like(z)
    for a_f, sw_f, hw_f, amp_f in (
        (-2.72, 0.07, 0.20, 13.0),
        (-2.05, -0.08, 0.22, 15.0),
        (-1.32, 0.06, 0.19, 14.0),
        (-0.62, -0.07, 0.21, 16.0),
        (0.12, 0.07, 0.20, 15.0),
        (0.82, -0.08, 0.21, 16.0),
        (1.52, 0.06, 0.19, 14.0),
        (2.24, -0.07, 0.22, 15.0),
    ):
        aretes += amp_f * _angular_arete_np(bearing, a_f + sw_f * ur, hw_f, sharpness=0.028)

    # Broad horizontal-diagonal limestone cliff slabs (wider & calmer than volcanic or alpine needles)
    v_pri = _power_voronoi_planes_np(
        x, y, z, cell_size=64.0, z_stretch=0.46, shear_x=0.22, shear_y=-0.10, weight_amp=0.16, salt=1423.1
    )
    v_sec = _power_voronoi_planes_np(
        x, y, z, cell_size=34.0, z_stretch=0.52, shear_x=-0.14, shear_y=0.12, weight_amp=0.13, salt=1489.7
    )

    r_xy = np.hypot(x, y)
    inv_r = 1.0 / np.maximum(r_xy, 1e-3)
    cleave_env = sstep_np(24.0, 92.0, z) * (1.0 - sstep_np(0.86, 1.0, ur))
    lat_disp = (11.5 * v_pri + 4.8 * v_sec) * cleave_env
    x = x + (x * inv_r) * lat_disp
    y = y + (y * inv_r) * lat_disp

    z = z + flute_env * 0.62 * (aretes - 6.5) + cleave_env * (13.5 * v_pri + 5.4 * v_sec)

    # 8. BROKEN LIMESTONE STRATA BENCHES (sunlit limestone ledges, zero zebra rings)
    shelf_break = sstep_np(0.30, 0.72, fbm3_np(x * 0.008, y * 0.008, z * 0.008, 1511.3))
    terrace_mask = sstep_np(0.14, 0.84, ur) * (1.0 - 0.65 * col_notch) * shelf_break
    z, shelf_mask = _apply_limestone_ledges(
        z,
        benches=[
            (196.0, 15.0, 0.34),
            (134.0, 16.0, 0.36),
            (74.0, 15.0, 0.32),
        ],
        mask=terrace_mask,
    )

    # Smooth concave piedmont ground envelope to exact Z = 0.0 at perimeter (ur = 1.0)
    ground_env = _outer_concave_ground(ur, start_u=0.54, power=1.45)
    z = np.maximum(0.0, z * ground_env)
    z[ur >= 0.999] = 0.0

    # Gentle sculptural limestone prow lean toward the valley (+Y) on the main crown
    prow_lean = sstep_np(155.0, 272.0, z) * sstep_np(40.0, -110.0, x)
    y = y + 8.5 * prow_lean

    z_max = float(np.max(z))
    if z_max > 1.0:
        z *= PRIMARY_PEAK_Z / z_max

    # ------------------------------------------------------------------
    # Assemble ONE Watertight Closed Manifold BMesh + Concave -100 m Apron
    # ------------------------------------------------------------------
    bm = bmesh.new()
    v_gully = bm.verts.layers.float.new("pp_gully")
    v_shelf = bm.verts.layers.float.new("pp_shelf")
    v_is_skirt = bm.verts.layers.int.new("pp_skirt")

    disk_verts = []
    for i in range(len(x)):
        v = bm.verts.new(Vector((float(x[i]), float(y[i]), float(z[i]))))
        v[v_gully] = float(gully_mask[i])
        v[v_shelf] = float(shelf_mask[i])
        v[v_is_skirt] = 1 if ur[i] >= 0.999 else 0
        disk_verts.append(v)

    for i0, i1, i2 in disk_faces:
        f = bm.faces.new((disk_verts[i0], disk_verts[i1], disk_verts[i2]))
        f.smooth = True

    perim = [disk_verts[idx] for idx in outer_ids]
    n_p = len(perim)
    cx_p = sum(v.co.x for v in perim) / n_p
    cy_p = sum(v.co.y for v in perim) / n_p

    # Generous sweeping concave piedmont skirt down to Z = -100.0 m:
    # `plan_catalog_horizon_hero` seats the -100 m base 40 m below ground, so the
    # upper skirt reads as sweeping foothills. Keep +Y reach strictly < 240.15 m.
    apron_spec = [
        (1.07, 1.06, -18.0),
        (1.16, 1.13, -42.0),
        (1.26, 1.21, -70.0),
        (1.37, 1.30, Z_MIN),
    ]
    skirt_rings: list[list[bmesh.types.BMVert]] = [perim]
    for sx, sy, sz in apron_spec:
        ring = []
        for pv in perim:
            dx = pv.co.x - cx_p
            dy = pv.co.y - cy_p
            v = bm.verts.new(Vector((cx_p + dx * sx, cy_p + dy * sy, sz)))
            v[v_gully] = 0.18
            v[v_shelf] = 0.0
            v[v_is_skirt] = 2
            ring.append(v)
        skirt_rings.append(ring)

    for ri in range(len(skirt_rings) - 1):
        r_up = skirt_rings[ri]
        r_dn = skirt_rings[ri + 1]
        for k in range(n_p):
            kn = (k + 1) % n_p
            v00, v10, v11, v01 = r_dn[k], r_dn[kn], r_up[kn], r_up[k]
            bm.faces.new((v00, v10, v11)).smooth = True
            bm.faces.new((v00, v11, v01)).smooth = True

    # Flat closed bottom cap at Z = -100.0 m (winding downward -Z, flat-shaded)
    bot_ring = skirt_rings[-1]
    v_bot = bm.verts.new(Vector((cx_p, cy_p, Z_MIN)))
    v_bot[v_gully] = 0.0
    v_bot[v_shelf] = 0.0
    v_bot[v_is_skirt] = 2
    for k in range(n_p):
        kn = (k + 1) % n_p
        bm.faces.new((bot_ring[kn], bot_ring[k], v_bot)).smooth = False

    # Gentle gully/foothill Taubin polish — keeps limestone cliff arêtes crisp
    bm.verts.ensure_lookup_table()
    verts = list(bm.verts)
    for lam in (0.20, -0.21):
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
            w = 0.08 + 0.16 * max(0.0, v[v_gully]) + 0.10 * (1.0 - clamp(v.co.z / 150.0, 0.0, 1.0))
            deltas.append((avg - v.co) * (lam * w))
        for v, d in zip(verts, deltas):
            if d is not None:
                v.co += d
                if v.co.z < 0.0:
                    v.co.z = 0.0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()

    v_curv = bm.verts.layers.float.new("pp_curv")
    for v in bm.verts:
        nbrs = [e.other_vert(v).co for e in v.link_edges]
        if nbrs and v[v_is_skirt] == 0:
            avg = sum(nbrs, Vector((0.0, 0.0, 0.0))) / len(nbrs)
            v[v_curv] = float((avg - v.co).dot(v.normal))
        else:
            v[v_curv] = 0.0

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
# Continuous UVs & Snow-Free Sunlit Limestone + Olive Foothill `COLOR_0`
# ---------------------------------------------------------------------------


def paint_ridge_limestone_peak(mesh: bpy.types.Mesh) -> None:
    """Assign seamless mineral-scale UVs and calibrated linear COLOR_0.

    Reuses `rock_coast_headland.png` (~#8A8176 warm weathered limestone) read-only:
    - Sunlit upper limestone escarpment & convex arêtes: luminous warm cream-limestone
      (100% snow-free — reads as Provençal / Apuan pale rock against the warm sky)
    - Shaded faces & couloirs: cool Mediterranean slate-blue shadow fill
    - Lower flanks, gentle benches & piedmont apron: warm olive-cypress & ochre
      blending downward into warm valley haze so the mountain roots smoothly into
      `pp_massif_vineyard_hills` and gorge ridges.
    """
    n_v = len(mesh.vertices)
    coords = np.array([tuple(v.co) for v in mesh.vertices], dtype=np.float64)
    vnorms = np.array([tuple(v.normal) for v in mesh.vertices], dtype=np.float64)
    vx, vy, vz = coords[:, 0], coords[:, 1], coords[:, 2]
    nx, ny, nz = vnorms[:, 0], vnorms[:, 1], vnorms[:, 2]

    gully = np.zeros(n_v, dtype=np.float64)
    shelf = np.zeros(n_v, dtype=np.float64)
    curv = np.zeros(n_v, dtype=np.float64)
    if "pp_gully" in mesh.attributes:
        mesh.attributes["pp_gully"].data.foreach_get("value", gully)
    if "pp_shelf" in mesh.attributes:
        mesh.attributes["pp_shelf"].data.foreach_get("value", shelf)
    if "pp_curv" in mesh.attributes:
        mesh.attributes["pp_curv"].data.foreach_get("value", curv)

    macro = fbm3_np(vx * 0.006, vy * 0.006, vz * 0.009, 1553.0)
    fine = fbm3_np(vx * 0.016, vy * 0.016, vz * 0.020, 1579.0)

    # Seamless oblique geological UVs (zero vertical stretching on cliff faces or apron)
    u_coord = (vx * 0.72 + vy * 0.48 + vz * 0.22) / 86.0 + 0.14 * (macro - 0.5)
    v_coord = (vz * 0.68 - vx * 0.20 + vy * 0.24) / 72.0 + 0.10 * (macro - 0.5)
    loop_vids = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    uv = np.column_stack((u_coord, v_coord))
    for ex in list(mesh.uv_layers):
        mesh.uv_layers.remove(ex)
    uv_layer = mesh.uv_layers.new(name="UVMap")
    uv_layer.data.foreach_set("uv", uv[loop_vids].astype(np.float32).ravel())

    alt_t = sstep_np(0.0, PRIMARY_PEAK_Z * 0.92, vz)
    steep = 1.0 - sstep_np(0.46, 0.84, nz)
    convex = sstep_np(-0.08, 0.55, -curv)
    concave = sstep_np(0.04, 0.55, curv)
    # Directional warm sun from front-right-high (+Y/+X/+Z) matching vineyard & gorge sun
    sun_dot = 0.48 * nx + 0.56 * ny + 0.67 * nz
    lit = sstep_np(-0.34, 0.62, sun_dot)

    # Linear COLOR_0 palette over rock_coast_headland.png (~0.54, 0.51, 0.46 sRGB).
    # Bold graphic separation between sunlit cream-limestone cliffs and cool blue-slate
    # couloirs so the massif reads cleanly at 3 km through aerial haze, while staying
    # strictly >= 0.32 linear (COLOR_0 >= 0.27 & effective sRGB luma >= 0.18).
    c_lime_crest = np.array([1.00, 0.98, 0.92], dtype=np.float64)   # luminous sunlit limestone crown
    c_lime_lit = np.array([0.96, 0.90, 0.80], dtype=np.float64)     # warm sunlit cliff limestone
    c_lime_shd = np.array([0.36, 0.45, 0.58], dtype=np.float64)     # crisp cool Mediterranean shadow face
    c_gully = np.array([0.33, 0.40, 0.52], dtype=np.float64)        # deep couloir shadow recess
    c_olive_lit = np.array([0.64, 0.78, 0.48], dtype=np.float64)    # sunlit olive-cypress bench
    c_olive_shd = np.array([0.36, 0.49, 0.42], dtype=np.float64)    # shaded foothill foliage
    c_ochre_mid = np.array([0.84, 0.76, 0.60], dtype=np.float64)    # warm Tuscan piedmont earth
    c_haze = np.array([0.90, 0.86, 0.76], dtype=np.float64)         # warm horizon veil (#E4D7BE family)

    # 1. Base limestone rock (sunlit cream vs cool blue-slate shadow)
    rock = c_lime_shd[None, :] * (1.0 - lit[:, None]) + c_lime_lit[None, :] * lit[:, None]
    # Brighten sunlit upper cliffs & crisp limestone arêtes
    crest_t = np.clip((0.58 * alt_t + 0.38 * convex + 0.22 * steep) * (0.40 + 0.60 * lit), 0.0, 1.0)[:, None]
    rock = rock * (1.0 - crest_t * 0.65) + c_lime_crest[None, :] * (crest_t * 0.65)

    # Subtle geological stratification variation (broad warm vs cool limestone strata)
    strata_w = sstep_np(0.30, 0.70, 0.65 * macro + 0.35 * fine)[:, None]
    rock = rock * (0.92 + 0.12 * strata_w)

    # Deepen shaded couloirs & concave crevices cleanly
    gully_w = np.clip(0.62 * gully + 0.36 * concave, 0.0, 0.70)[:, None]
    rock = rock * (1.0 - gully_w) + c_gully[None, :] * gully_w

    # 2. Olive-cypress & temperate scrub on gentler lower slopes and limestone ledges
    olive = c_olive_shd[None, :] * (1.0 - lit[:, None]) + c_olive_lit[None, :] * lit[:, None]
    ochre_patch = sstep_np(0.36, 0.72, macro)[:, None] * 0.42
    foothill = olive * (1.0 - ochre_patch) + c_ochre_mid[None, :] * ochre_patch

    veg_alt = 1.0 - sstep_np(82.0, 206.0, vz)
    veg_slope = sstep_np(0.42, 0.80, nz)
    veg_bench = np.clip(shelf * 0.52 * (1.0 - sstep_np(175.0, 240.0, vz)), 0.0, 0.52)
    veg_w = np.clip(veg_alt * (0.35 + 0.65 * veg_slope) + veg_bench, 0.0, 0.85)[:, None]
    col_lin = rock * (1.0 - veg_w) + foothill * veg_w

    # 3. Seamless warm valley piedmont transition on the lower flank & -100 m flared apron
    apron_t = sstep_np(38.0, -34.0, vz)[:, None]
    piedmont = foothill * 0.60 + c_haze[None, :] * 0.40
    col_lin = col_lin * (1.0 - apron_t * 0.80) + piedmont * (apron_t * 0.80)

    # Keep the upper sunlit crest bold & unmuddied; add gentle atmospheric veil only at the base
    haze_t = np.clip(0.02 + 0.20 * (1.0 - alt_t) + 0.04 * (macro - 0.5), 0.0, 0.28)[:, None]
    col_lin = col_lin * (1.0 - haze_t) + c_haze[None, :] * haze_t

    # Clamp strictly above linear 0.32 (ensures COLOR_0 >= 0.27 & effective sRGB luma >= 0.18)
    col_lin = np.clip(col_lin, 0.32, 1.00)

    for ex in list(mesh.color_attributes):
        mesh.color_attributes.remove(ex)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0

    rgba = np.ones((len(mesh.loops), 4), dtype=np.float32)
    rgba[:, :3] = col_lin[loop_vids].astype(np.float32)
    layer.data.foreach_set("color", rgba.ravel())


# ---------------------------------------------------------------------------
# Material (Reuses `rock_coast_headland.png` Read-Only)
# ---------------------------------------------------------------------------


def build_material(tex_path: str) -> bpy.types.Material:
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


def create_hero_object(tex_path: str) -> bpy.types.Object:
    mesh = build_ridge_hero_peak_mesh()
    mat = build_material(tex_path)
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    paint_ridge_limestone_peak(obj.data)
    obj.data.update()

    # Apply selective sharp creases ONLY on marked primary limestone arêtes + flat bottom cap
    es = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    es.use_edge_angle = False
    es.use_edge_sharp = True
    return obj


# ---------------------------------------------------------------------------
# glTF Export & Strict Automated Verification
# ---------------------------------------------------------------------------


def _check_closed_shells(pos: np.ndarray, indices: np.ndarray) -> tuple[int, int, list[float]]:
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


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    out_path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
        export_materials="EXPORT",
        export_yup=True,
        export_image_format="AUTO",
        export_texture_dir="../textures",
        export_keep_originals=True,
    )

    with open(out_path, encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        img["uri"] = f"../textures/{TEX_NAME}"
    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return out_path


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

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
    n_shells, n_inverted, _ = _check_closed_shells(pos, indices)

    vn_avg = (nrm[indices[:, 0]] + nrm[indices[:, 1]] + nrm[indices[:, 2]]) / 3.0
    winding_ok = int(np.sum(np.einsum("ij,ij->i", fn, vn_avg) > 0.0))
    winding_total = int(indices.shape[0])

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
    front_apron_m = round(float(-mins[2]), 3)

    stats = {
        "id": ASSET_ID,
        "triangles": int(indices.shape[0]),
        "vertices": int(pos.shape[0]),
        "above_ground_m": round(float(maxs[1]), 3),
        "buried_depth_m": round(float(mins[1]), 3),
        "height_m": round(float(maxs[1] - mins[1]), 3),
        "front_apron_m": front_apron_m,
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
    os.makedirs(TARGET_DIR, exist_ok=True)
    with open(os.path.join(TARGET_DIR, f"{ASSET_ID}_stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")
    print("GLTF_STATS:")
    print(json.dumps(stats, indent=2))

    assert abs(float(mins[1]) - Z_MIN) < 0.05, f"min_y={mins[1]:.3f} != {Z_MIN}"
    assert front_apron_m <= 240.15, f"front apron {front_apron_m:.2f} m exceeds 240.15 m"
    assert n_shells == 1 and n_inverted == 0, f"shells={n_shells}, inv={n_inverted}"
    assert signed_vol > 0.0, f"Negative signed volume: {signed_vol}"
    assert winding_ok == winding_total, f"Winding mismatch: {winding_ok}/{winding_total}"
    assert float(c_lin.min()) >= 0.27, f"COLOR_0 min below 0.27: {c_lin.min():.4f}"
    assert float(luma.min()) >= 0.18 and float(luma.max()) <= 0.88, (
        f"sRGB luma [{luma.min():.3f}..{luma.max():.3f}] outside [0.18..0.88]"
    )
    stray_pngs = [f for f in os.listdir(MODELS_DIR) if f.lower().endswith(".png")]
    assert not stray_pngs, f"Stray PNGs in {MODELS_DIR}: {stray_pngs}"
    return stats


# ---------------------------------------------------------------------------
# Multi-Angle Preview Renders (Warm Tuscan Daylight Studio)
# ---------------------------------------------------------------------------


def _set_tuscan_sky(scene: bpy.types.Scene) -> None:
    world = scene.world or bpy.data.worlds.new("RidgeHeroPreview")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")

    elts = ramp.color_ramp.elements
    elts[0].position = 0.0
    elts[0].color = (0.718, 0.655, 0.522, 1.0)
    elts[1].position = 0.44
    elts[1].color = (0.894, 0.843, 0.745, 1.0)
    top_e = ramp.color_ramp.elements.new(0.95)
    top_e.color = (0.243, 0.455, 0.659, 1.0)

    bg.inputs["Strength"].default_value = 0.95
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    links.new(bg.outputs["Background"], out.inputs["Surface"])


def _point_at(obj: bpy.types.Object, target: Vector) -> None:
    direction = target - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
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
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def render_previews(obj: bpy.types.Object) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items.keys() else "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    _set_tuscan_sky(scene)

    # Studio valley ground plane at Z = 0.0 m
    bpy.ops.mesh.primitive_plane_add(size=2400.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "PreviewValleyFloor"
    ground.data.materials.append(_make_flat_mat("ValleyFloor", (0.28, 0.34, 0.20, 1.0)))

    # Warm sunlight matching vineyard.json sun pitch/yaw
    sun_data = bpy.data.lights.new(name="SunKey", type="SUN")
    sun_data.energy = 3.2
    sun_data.color = (1.0, 0.95, 0.85)
    sun = bpy.data.objects.new("SunKey", sun_data)
    bpy.context.collection.objects.link(sun)
    sun.location = (600.0, 700.0, 620.0)
    _point_at(sun, Vector((0.0, 0.0, 80.0)))

    cam_data = bpy.data.cameras.new("PreviewCam")
    cam_data.lens = 38.0
    cam_data.clip_start = 2.0
    cam_data.clip_end = 8000.0
    cam = bpy.data.objects.new("PreviewCam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    # 1. Hero portrait (rider sightline from +Y)
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 800
    cam.location = Vector((0.0, 820.0, 145.0))
    _point_at(cam, Vector((0.0, 0.0, 118.0)))
    hero_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_hero.png")
    scene.render.filepath = hero_path
    bpy.ops.render.render(write_still=True)

    # 2. 4-panel turntable contact sheet (front, 3/4 right, side, aerial)
    scene.render.resolution_x = 640
    scene.render.resolution_y = 400
    panels = []
    views = [
        ("front", Vector((0.0, 860.0, 140.0)), Vector((0.0, 0.0, 115.0)), True),
        ("threequarter", Vector((620.0, 620.0, 220.0)), Vector((0.0, 0.0, 105.0)), True),
        ("side", Vector((-820.0, 120.0, 180.0)), Vector((0.0, 0.0, 95.0)), True),
        ("apron_aerial", Vector((-540.0, 620.0, 460.0)), Vector((0.0, 0.0, 40.0)), False),
    ]
    for tag, loc, tgt, show_floor in views:
        ground.hide_render = not show_floor
        cam.location = loc
        _point_at(cam, tgt)
        p = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_{tag}.png")
        scene.render.filepath = p
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(p)
        px = np.array(im.pixels[:], dtype=np.float32).reshape(400, 640, 4)
        panels.append(px)
        bpy.data.images.remove(im)
        os.remove(p)

    sheet = np.zeros((800, 1280, 4), dtype=np.float32)
    # Blender image pixels are bottom-up: top row = y[400:800], bottom row = y[0:400]
    sheet[400:800, 0:640] = panels[0]
    sheet[400:800, 640:1280] = panels[1]
    sheet[0:400, 0:640] = panels[2]
    sheet[0:400, 640:1280] = panels[3]
    out_im = bpy.data.images.new("Sheet", width=1280, height=800, alpha=True)
    out_im.pixels.foreach_set(sheet.ravel())
    sheet_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    out_im.filepath_raw = sheet_path
    out_im.file_format = "PNG"
    out_im.save()
    bpy.data.images.remove(out_im)
    print(f"PREVIEWS_SAVED {hero_path} {sheet_path}")


def main() -> int:
    no_render = "--no-render" in sys.argv
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    tex_path = os.path.join(TEX_DIR, TEX_NAME)
    obj = create_hero_object(tex_path)
    gltf_path = export_gltf(obj)
    verify_gltf(gltf_path)
    if not no_render:
        render_previews(obj)
    print("PP_RIDGE_HERO_PEAK_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
