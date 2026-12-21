# SPDX-License-Identifier: CC0-1.0
"""Procedural Jungle Karst Sugarloaf Massif (`pp_massif_jungle_spire`).

Authors one monumental, smooth-sculpted tropical karst sugarloaf massif glTF for
distant jungle horizon rings (`docs/jungle-kit.md`, `docs/art-direction.md`,
`docs/blender-assets.md`):

- `pp_massif_jungle_spire` (~630 m span, +458 m hero karst sugarloaf monolith,
  -80 m flared buried skirt, 4,836 tris):
  Monumental Stylized Graphic Travel-Poster tower-karst / sugarloaf massif
  inspired by Guilin, Ha Long Bay, Krabi, and Rio monoliths — unmistakably
  distinct from the broad horizontal `pp_massif_jungle_ridge` cordillera.
  Features one soaring cleaved-plane limestone sugarloaf hero monolith (+458 m)
  with a fused west stepped jungle-terrace bastion (+288 m), paired across a
  deep narrow vertical karst chasm with a slender leaning east companion karst
  spire (+348 m), counterweight rear mogotes (+268 m / +238 m), bold radiating
  vertical limestone buttress fins, subtle mossy karst bedding shelves, and a
  broad concave rainforest-draped talus apron grounded by a -80 m flared buried
  bedrock skirt (zero flat pancake brim, zero horizontal UV banding).

Technical contract:
- Smooth shading (`f.smooth = True`) across continuous sculpted sugarloaf crowns
  and flanks + selective sharp creases only along extreme cliff breaks and the
  flat -80 m bottom cap (1 closed manifold shell, 100% outward normals).
- Single opaque, single-sided matte material (`Karst_Spire`, roughness 0.96,
  metallic 0.0, specular 0.0) reusing existing `../textures/stone_karst_mossy.png`
  read-only (never overwrites or duplicates textures).
- Continuous seamless world-aligned UVs (V keyed smoothly to canopy/moss mask so
  exposed cliffs sample the cleanest weathered stone band [0.06..0.34] while
  canopy crowns & mossy ledges sample the lush mossy band [0.72..0.95], yielding
  zero horizontal zebra stripes) + smooth linear `COLOR_0` (>= 0.28 per channel).
- Hero front face points along Blender +Y (glTF -Z), matching `pp_massifs.py`
  and `plan_alpine_massifs` inward-aiming placement.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_massif_jungle_spire.py"
Pass `--draft` to write the single Pass-1 draft preview (`pp_massif_jungle_spire_draft.png`).
Pass `--preview-only` to render previews without exporting glTF.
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
import pp_mount_penguin as alpine
from pp_mount_penguin import clamp, fbm3_np, srgb_to_lin_np, srgb_to_lin_scalar, sstep_np
from pp_massifs import (
    HEX_RINGS,
    SKIRT_Z,
    _build_hex_disk_topology,
    _outer_concave_ground,
    dist_to_segment_2d,
    smax_np,
)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_massif_jungle_spire"
TEX_NAME = "stone_karst_mossy.png"
MAT_NAME = "Karst_Spire"
PEAK_Z_TARGET = 458.0


# ---------------------------------------------------------------------------
# Cleaved Karst Sugarloaf Sculpting Primitives
# ---------------------------------------------------------------------------


def _cleaved_sugarloaf_tower(
    px: np.ndarray,
    py: np.ndarray,
    cx: float,
    cy: float,
    height: float,
    rx: float,
    ry: float,
    angle: float = 0.0,
    wall_pow: float = 1.72,
    dome_round: float = 0.13,
    n_planes: int = 5,
    plane_blend: float = 0.42,
    plane_phase: float = 0.0,
    talus_height: float = 0.42,
    talus_scale: float = 2.05,
) -> np.ndarray:
    """Monumental cleaved-plane tropical karst sugarloaf monolith (Guilin / Rio /
    Krabi tower karst).

    Blends radial sugarloaf curvature with `n_planes` asymmetric vertical
    limestone cleavage half-planes (via C1 smooth-max) so the tower presents
    bold, planar sunlit-vs-shaded cliff facets meeting along sculpted vertical
    karst arêtes instead of smooth sausage cylinders, tapering gracefully into a
    rounded-chiseled sugarloaf dome crown above a broad concave talus apron.
    """
    ca, sa = math.cos(angle), math.sin(angle)
    dx = px - cx
    dy = py - cy
    lx = (dx * ca + dy * sa) / rx
    ly = (-dx * sa + dy * ca) / ry

    r_radial = np.hypot(lx, ly)

    # Asymmetric vertical limestone cleavage planes (polygonal karst cross-section)
    r_poly = np.zeros_like(r_radial)
    for k in range(n_planes):
        # Uneven spacing gives natural geological fracture asymmetry
        ang_k = plane_phase + (2.0 * math.pi * k) / n_planes + 0.16 * math.sin(k * 2.3 + plane_phase)
        weight_k = 0.90 + 0.18 * math.cos(k * 1.9 + plane_phase * 0.7)
        proj = (lx * math.cos(ang_k) + ly * math.sin(ang_k)) * weight_k
        r_poly = smax_np(r_poly, np.maximum(0.0, proj), 0.18)

    r_eff = (1.0 - plane_blend) * r_radial + plane_blend * r_poly

    # Tapered karst sugarloaf profile: steep dramatic limestone flanks curving
    # cleanly into a sculpted asymmetric dome crown (NOT a blunt cylinder!)
    r_domed = np.sqrt(r_eff * r_eff + dome_round * dome_round) - dome_round
    r_domed = np.maximum(0.0, r_domed)
    tower = height * np.exp(-0.96 * (r_domed ** wall_pow))

    # Broad sweeping concave rainforest-clad talus skirt (eliminates flat brim)
    r_talus = r_eff / talus_scale
    talus = (height * talus_height) * np.exp(-1.12 * (r_talus ** 1.18))

    return smax_np(tower, talus, height * 0.095)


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
    crest_soft: float = 6.0,
    power: float = 1.24,
    height_exp: float = 1.22,
) -> np.ndarray:
    """Bold cleaved karst buttress ridge sweeping from tower shoulders all the
    way into the valley apron so the massif grounds organically with zero brim.
    """
    _, t, signed = dist_to_segment_2d(px, py, ax, ay, bx, by)
    bow_shift = curve_bow * np.sin(t * math.pi)
    eff_perp = np.abs(signed - bow_shift)
    vx, vy = bx - ax, by - ay
    seg_len = math.hypot(vx, vy) + 1e-6
    along_raw = ((px - ax) * vx + (py - ay) * vy) / (seg_len * seg_len)
    end_over = np.maximum(0.0, np.maximum(-along_raw, along_raw - 1.0)) * seg_len
    d_eff = np.sqrt(eff_perp * eff_perp + end_over * end_over + crest_soft * crest_soft) - crest_soft
    w = width_a + (width_b - width_a) * (t ** 0.78)
    z_crest = zb + (za - zb) * ((1.0 - t) ** height_exp)
    profile = np.exp(-((np.maximum(0.0, d_eff) / w) ** power))
    return z_crest * profile


def _carve_karst_cleft(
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
    """Deep shadowed karst dissolution chasm / vertical cleft mask [0..1]."""
    _, t, signed = dist_to_segment_2d(px, py, ax, ay, bx, by)
    bow = curve_bow * np.sin(t * math.pi)
    w = width_a + (width_b - width_a) * t
    along_env = np.sin(np.clip(t, 0.0, 1.0) * math.pi) ** 0.65
    return np.exp(-(((signed - bow) / w) ** 2)) * along_env


# ---------------------------------------------------------------------------
# Material (Reuses Existing `stone_karst_mossy.png` Read-Only)
# ---------------------------------------------------------------------------


def build_karst_spire_material(tex_path: str) -> bpy.types.Material:
    if not os.path.isfile(tex_path):
        raise FileNotFoundError(f"Expected existing karst texture at {tex_path}")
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


# ---------------------------------------------------------------------------
# Band-Free Continuous UVs & High-Contrast Travel-Poster `COLOR_0`
# ---------------------------------------------------------------------------


def paint_karst_spire(
    obj: bpy.types.Object,
    curv: np.ndarray,
    cleft: np.ndarray,
    canopy_bias: np.ndarray,
    cliff_bias: np.ndarray,
    peak_z: float,
    seed: float = 883.0,
) -> None:
    """Paint band-free continuous UVs and calibrated linear `COLOR_0`.

    `stone_karst_mossy.png` has its cleanest weathered grey-jade limestone grain
    in V=[0.04..0.36] and its richest forest-moss patches in V=[0.72..0.96].
    By keying V smoothly to `canopy_mask` (+ soft low-frequency organic drift)
    rather than repeating `vz / 135`, horizontal green zebra stripes are 100%
    eliminated while keeping seamless periodic U along the perimeter.

    Linear `COLOR_0` (>= 0.28 per channel) creates crisp Stylized Graphic
    Travel-Poster separation matching `docs/art-direction.md`:
    - Sunlit cleaved limestone cliff planes: cool pale weathered karst stone
    - Shadowed cliff walls & deep chasms: humid blue-jade shadow (`#375B61`)
    - Rounded sugarloaf dome crowns & stepped shelves: sunlit rainforest
      emerald-olive canopy (`#6BA346` / `#3B7A47`)
    - Concave valley talus apron: lush shaded rainforest floor (`#2F5934` / `#24543D`)
    """
    mesh = obj.data
    coords = np.array([tuple(v.co) for v in mesh.vertices], dtype=np.float64)
    vnorms = np.array([tuple(v.normal) for v in mesh.vertices], dtype=np.float64)
    vx, vy, vz = coords[:, 0], coords[:, 1], coords[:, 2]
    nx, ny, nz = vnorms[:, 0], vnorms[:, 1], vnorms[:, 2]

    # Macro botanical & limestone mineral drift (low-frequency, zero noisy jitter)
    macro_drift = fbm3_np(vx * 0.0075, vy * 0.0075, vz * 0.0080, seed + 17.1) - 0.5
    vert_streaks = fbm3_np(vx * 0.018, vy * 0.018, vz * 0.0030, seed + 53.9) - 0.5

    alt_t = sstep_np(0.0, peak_z * 0.94, vz)
    # Flatter caps, ledges, and lower talus aprons carry lush rainforest canopy;
    # steep cleaved walls (nz < 0.48) show bold weathered karst limestone!
    flatness = sstep_np(0.40, 0.78, nz)
    steepness = 1.0 - sstep_np(0.28, 0.58, nz)

    rib_convex = sstep_np(-0.30, -3.2, curv)
    cleft_concave = sstep_np(0.40, 3.6, curv)

    # Lush rainforest canopy draping:
    # 1. Crown canopy caps perched on the sugarloaf domes & cascading softly down
    #    less-steep upper shoulders/crevices (not a tiny pinpoint dot!)
    # 2. Stepped shoulder terrace moss & clinging jungle ledges on mid-height shelves
    # 3. Concave valley rainforest apron sweeping higher up shaded flutes/gullies
    #    and lower on protruding convex limestone buttresses (eliminates any flat
    #    horizontal sawtooth base line!)
    crown_cap = sstep_np(0.26, 0.64, nz) * sstep_np(220.0, 385.0, vz)
    gully_climb = 1.0 - sstep_np(45.0, 185.0, vz - 55.0 * cleft_concave + 48.0 * rib_convex - 45.0 * macro_drift)
    foothill_jungle = sstep_np(0.18, 0.64, nz) * gully_climb
    terrace_moss = sstep_np(0.42, 0.72, nz) * sstep_np(65.0, 310.0, vz)
    cleft_vines = cleft * sstep_np(25.0, 210.0, vz) * (1.0 - sstep_np(260.0, 375.0, vz)) * 0.42
    canopy_raw = (
        0.92 * crown_cap
        + 0.88 * foothill_jungle
        + 0.76 * terrace_moss
        + cleft_vines
        + 0.22 * canopy_bias
        + 0.24 * macro_drift
        - 0.64 * steepness
        - 0.36 * cliff_bias
    )
    # Wide smooth transition prevents jagged triangle-stairstepped colour borders
    canopy_mask = np.clip(sstep_np(0.14, 0.86, canopy_raw), 0.0, 1.0)
    skirt_blend = sstep_np(8.0, -45.0, vz)
    canopy_mask = canopy_mask * (1.0 - 0.35 * skirt_blend)

    # Band-free continuous UVs:
    # - Periodic U wraps smoothly along world coordinates (diagonal shear breaks tiling)
    # - V stays inside clean limestone stone [0.06..0.34] on exposed cliff walls and
    #   glides smoothly into the mossy zone [0.74..0.94] on canopy crowns & foothills!
    u_coord = (vx * 0.74 + vy * 0.67 + vz * 0.14) / 210.0
    v_stone = np.clip(0.18 + 0.12 * vert_streaks + 0.06 * macro_drift, 0.06, 0.34)
    v_moss = np.clip(0.84 + 0.10 * macro_drift + 0.06 * alt_t, 0.74, 0.95)
    v_coord = v_stone * (1.0 - canopy_mask) + v_moss * canopy_mask

    loop_vids = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    uv = np.column_stack((u_coord, v_coord))
    for existing_uv in list(mesh.uv_layers):
        mesh.uv_layers.remove(existing_uv)
    uv_layer = mesh.uv_layers.new(name="UVMap")
    uv_layer.data.foreach_set("uv", uv[loop_vids].astype(np.float32).ravel())

    # Smooth linear COLOR_0 palette calibrated to `stone_karst_mossy.png`
    # (`stone_karst_mossy.png` mean sRGB ~ [0.32, 0.38, 0.33]):
    # - Sun-grazed directional bias for travel-poster facet separation (gentle
    #   enough that 360° views stay well-lit under Godot's dynamic sun!)
    facet_light = sstep_np(-0.35, 0.75, 0.42 * nx + 0.36 * ny + 0.76 * nz)

    # 1. Weathered karst limestone cliffs:
    #    Cool humid teal-slate in shadow clefts -> crisp pale cool limestone on
    #    sunlit cleaved faces & vertical karst arêtes (R & B lifted relative to G
    #    so rock cleanly separates from green canopy!)
    c_karst_shadow = np.array([0.44, 0.56, 0.86], dtype=np.float64)
    c_karst_mid = np.array([0.74, 0.72, 0.84], dtype=np.float64)
    c_karst_lit = np.array([0.98, 0.90, 0.95], dtype=np.float64)
    karst_t = np.clip(
        0.34 + 0.38 * facet_light + 0.24 * alt_t + 0.20 * rib_convex + 0.14 * vert_streaks - 0.34 * cleft,
        0.0,
        1.0,
    )
    kt1 = np.clip(karst_t * 2.0, 0.0, 1.0)[:, None]
    kt2 = np.clip((karst_t - 0.5) * 2.0, 0.0, 1.0)[:, None]
    stone_col = c_karst_shadow * (1.0 - kt1) + c_karst_mid * kt1
    stone_col = stone_col * (1.0 - kt2) + c_karst_lit * kt2

    # 2. Lush tropical rainforest canopy caps, mossy terraces & talus foothills:
    #    Deep cool emerald-teal valley base -> warm sunlit olive-emerald crowns
    c_canopy_base = np.array([0.36, 0.70, 0.56], dtype=np.float64)
    c_canopy_mid = np.array([0.52, 0.86, 0.48], dtype=np.float64)
    c_canopy_sun = np.array([0.82, 0.98, 0.38], dtype=np.float64)
    canopy_t = np.clip(
        0.18 + 0.52 * alt_t + 0.24 * facet_light + 0.18 * flatness + 0.14 * macro_drift - 0.30 * cleft,
        0.0,
        1.0,
    )
    ct1 = np.clip(canopy_t * 2.0, 0.0, 1.0)[:, None]
    ct2 = np.clip((canopy_t - 0.5) * 2.0, 0.0, 1.0)[:, None]
    veg_col = c_canopy_base * (1.0 - ct1) + c_canopy_mid * ct1
    veg_col = veg_col * (1.0 - ct2) + c_canopy_sun * ct2

    col_lin = stone_col * (1.0 - canopy_mask[:, None]) + veg_col * canopy_mask[:, None]

    # Cool humid jade-teal aerial mist deepening inside deep karst clefts & base apron
    mist_t = np.clip(0.58 * cleft + 0.34 * cleft_concave + 0.34 * (1.0 - alt_t), 0.0, 1.0)
    col_lin[:, 0] *= 1.0 - 0.18 * mist_t
    col_lin[:, 1] *= 1.0 - 0.04 * mist_t
    col_lin[:, 2] *= 1.0 + 0.16 * mist_t

    # Calibrated AO floor (keeps every vertex strictly >= 0.30 linear & >= 0.20 sRGB luma)
    ao_mult = 0.90 + 0.12 * nz - 0.12 * cleft - 0.06 * cleft_concave + 0.08 * macro_drift
    ao_mult *= 0.85 + 0.15 * sstep_np(SKIRT_Z, 80.0, vz)
    col_lin = col_lin * np.clip(ao_mult, 0.80, 1.08)[:, None]
    col_lin = np.clip(col_lin, 0.30, 0.98)

    for existing in list(mesh.color_attributes):
        mesh.color_attributes.remove(existing)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0

    rgba = np.ones((len(mesh.loops), 4), dtype=np.float32)
    rgba[:, :3] = col_lin[loop_vids].astype(np.float32)
    layer.data.foreach_set("color", rgba.ravel())


# ---------------------------------------------------------------------------
# Hero Jungle Karst Sugarloaf Massif Builder (`pp_massif_jungle_spire`)
# ---------------------------------------------------------------------------


def build_karst_spire_massif(mat: bpy.types.Material) -> bpy.types.Object:
    """Build `pp_massif_jungle_spire`: monumental asymmetric tropical karst
    sugarloaf monolith cluster (~630 m span x ~545 m deep, +458 m soaring hero
    sugarloaf monolith + west stepped shoulder terrace + slender east companion
    karst spire across a deep chasm, -80 m flared buried skirt, 4,836 tris).
    """
    ux, uy, ur, disk_faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)

    # Smooth radial redistribution: concentrates vertex density on the central
    # karst monoliths & vertical cliffs while outer talus sweeps smoothly to Z=0.
    ur_warp = ur * (0.84 + 0.16 * ur)
    scale_warp = np.where(ur > 1e-6, ur_warp / np.maximum(ur, 1e-6), 1.0)
    wx = ux * scale_warp
    wy = uy * scale_warp

    # Organic asymmetric massif footprint (~620 m wide x ~540 m deep)
    plan_mod = (
        1.0
        + 0.08 * np.cos(3.0 * (ang - 0.28))
        + 0.055 * np.cos(2.0 * (ang + 0.16))
        + 0.03 * np.sin(5.0 * ang - 0.55)
    )
    x = wx * 288.0 * plan_mod
    y = wy * 252.0 * plan_mod

    # 1. Iconic Asymmetric Sugarloaf Massif Composition (ZERO 3-finger symmetry!):
    #    - Hero Karst Sugarloaf Monolith (-44, +14): +458 m — towering, tapered,
    #      cleaved 5-plane limestone monolith crowning in a sculpted jungle dome!
    #    - West Stepped Shoulder Bastion (-148, -14): +288 m — broad terraced
    #      lower sugarloaf shoulder fused onto the hero flank (Morro da Urca read)
    #    - East Slender Companion Karst Spire (+112, +18): +348 m — narrower,
    #      taller-proportioned flanking karst pinnacle across a dramatic cleft!
    #    - Rear-East Counterweight Mogote (+56, -106): +266 m — 360° skyline drama
    #    - Rear-West Foothill Bastion (-116, -98): +224 m
    #    - Fore-West & Fore-East Karst Crag Shoulders: ground the front flanks
    t_hero = _cleaved_sugarloaf_tower(
        x, y, -44.0, 14.0, height=458.0, rx=104.0, ry=94.0,
        angle=-0.24, wall_pow=1.88, dome_round=0.17,
        n_planes=5, plane_blend=0.52, plane_phase=0.42,
        talus_height=0.45, talus_scale=2.08,
    )
    # Sculpted karst shoulder pillar fused onto the hero monolith's front-west flank
    t_hero_pillar = _cleaved_sugarloaf_tower(
        x, y, -92.0, 48.0, height=346.0, rx=62.0, ry=56.0,
        angle=0.18, wall_pow=1.92, dome_round=0.16,
        n_planes=4, plane_blend=0.50, plane_phase=1.12,
        talus_height=0.44, talus_scale=1.95,
    )
    t_west_sh = _cleaved_sugarloaf_tower(
        x, y, -158.0, -18.0, height=292.0, rx=82.0, ry=74.0,
        angle=0.30, wall_pow=1.78, dome_round=0.19,
        n_planes=5, plane_blend=0.46, plane_phase=1.35,
        talus_height=0.48, talus_scale=2.00,
    )
    t_east_spire = _cleaved_sugarloaf_tower(
        x, y, 118.0, 18.0, height=354.0, rx=70.0, ry=64.0,
        angle=-0.38, wall_pow=1.94, dome_round=0.15,
        n_planes=5, plane_blend=0.52, plane_phase=2.45,
        talus_height=0.45, talus_scale=2.02,
    )
    # Subordinate stepped crag fused onto the east spire's outer shoulder
    t_east_crag = _cleaved_sugarloaf_tower(
        x, y, 168.0, -14.0, height=238.0, rx=58.0, ry=52.0,
        angle=0.22, wall_pow=1.82, dome_round=0.17,
        n_planes=4, plane_blend=0.48, plane_phase=0.68,
        talus_height=0.48, talus_scale=1.92,
    )
    t_rear_e = _cleaved_sugarloaf_tower(
        x, y, 56.0, -108.0, height=272.0, rx=74.0, ry=66.0,
        angle=0.20, wall_pow=1.74, dome_round=0.18,
        n_planes=4, plane_blend=0.44, plane_phase=0.85,
        talus_height=0.48, talus_scale=1.95,
    )
    t_rear_w = _cleaved_sugarloaf_tower(
        x, y, -116.0, -100.0, height=228.0, rx=70.0, ry=62.0,
        angle=-0.18, wall_pow=1.68, dome_round=0.19,
        n_planes=4, plane_blend=0.42, plane_phase=1.90,
        talus_height=0.50, talus_scale=1.90,
    )
    t_fore_w = _cleaved_sugarloaf_tower(
        x, y, -118.0, 112.0, height=198.0, rx=64.0, ry=58.0,
        angle=-0.46, wall_pow=1.70, dome_round=0.18,
        n_planes=4, plane_blend=0.44, plane_phase=2.15,
        talus_height=0.50, talus_scale=1.90,
    )
    t_fore_e = _cleaved_sugarloaf_tower(
        x, y, 158.0, 82.0, height=188.0, rx=58.0, ry=54.0,
        angle=0.34, wall_pow=1.72, dome_round=0.17,
        n_planes=4, plane_blend=0.42, plane_phase=0.55,
        talus_height=0.50, talus_scale=1.88,
    )

    # 2. Bold radiating cleaved karst buttress spurs reaching ALL the way out to
    #    the perimeter so flanks sweep into the valley with ZERO flat hat-brim!
    buttresses = [
        _karst_buttress_fin(x, y, -44.0, 14.0, 412.0, -12.0, 238.0, 0.0, 38.0, 96.0, curve_bow=-18.0, crest_soft=5.0, power=1.18, height_exp=1.22),
        _karst_buttress_fin(x, y, -44.0, 14.0, 392.0, -48.0, -236.0, 0.0, 40.0, 98.0, curve_bow=18.0, crest_soft=5.5, power=1.20, height_exp=1.22),
        _karst_buttress_fin(x, y, -158.0, -18.0, 276.0, -280.0, -28.0, 0.0, 42.0, 96.0, curve_bow=14.0, crest_soft=5.8, power=1.20, height_exp=1.16),
        _karst_buttress_fin(x, y, -118.0, 112.0, 190.0, -224.0, 188.0, 0.0, 36.0, 88.0, curve_bow=-12.0, crest_soft=6.0, power=1.22, height_exp=1.14),
        _karst_buttress_fin(x, y, -116.0, -100.0, 216.0, -220.0, -186.0, 0.0, 38.0, 90.0, curve_bow=12.0, crest_soft=6.0, power=1.22, height_exp=1.14),
        _karst_buttress_fin(x, y, 118.0, 18.0, 326.0, 274.0, 38.0, 0.0, 38.0, 92.0, curve_bow=-14.0, crest_soft=5.5, power=1.18, height_exp=1.20),
        _karst_buttress_fin(x, y, 158.0, 82.0, 182.0, 218.0, 186.0, 0.0, 34.0, 86.0, curve_bow=12.0, crest_soft=6.0, power=1.22, height_exp=1.14),
        _karst_buttress_fin(x, y, 56.0, -108.0, 254.0, 176.0, -208.0, 0.0, 40.0, 94.0, curve_bow=-12.0, crest_soft=5.8, power=1.20, height_exp=1.16),
    ]

    # Combine towers and sweeping buttresses with clean C1 transitions
    z = smax_np(t_hero, t_hero_pillar, 20.0)
    z = smax_np(z, t_west_sh, 24.0)
    z = smax_np(z, t_east_spire, 18.0)
    z = smax_np(z, t_east_crag, 20.0)
    z = smax_np(z, t_rear_e, 22.0)
    z = smax_np(z, t_rear_w, 24.0)
    z = smax_np(z, t_fore_w, 22.0)
    z = smax_np(z, t_fore_e, 22.0)
    for rib in buttresses:
        z = smax_np(z, rib, 22.0)

    # 3. Dramatic vertical karst dissolution chasms carving crisp sky-notch
    #    separation between the hero sugarloaf monolith & east companion spire!
    clefts = [
        # Primary deep chasm between Hero (-44, +14) and East Spire (+118, +18)
        _carve_karst_cleft(x, y, 44.0, 18.0, 72.0, 215.0, 22.0, 36.0, curve_bow=-12.0),
        _carve_karst_cleft(x, y, 38.0, 8.0, 118.0, -165.0, 22.0, 38.0, curve_bow=14.0),
        # Secondary cleft separating Hero/Pillar from West Shoulder Bastion
        _carve_karst_cleft(x, y, -118.0, 16.0, -142.0, 198.0, 20.0, 34.0, curve_bow=10.0),
        _carve_karst_cleft(x, y, -104.0, -28.0, -146.0, -206.0, 22.0, 36.0, curve_bow=-12.0),
    ]
    cleft_mask = np.clip(np.maximum.reduce(clefts), 0.0, 1.0)
    z = z - 56.0 * cleft_mask * sstep_np(22.0, 125.0, z) * (1.0 - sstep_np(340.0, 452.0, z))

    # 4. Vertical limestone dissolution flutes + bold cleaved fracture facets
    #    Active all the way up the hero monolith cliffs (not suppressed near ur=0!),
    #    fading gently only at the outer perimeter & top 8% rounded crown dome!
    bearing = np.arctan2(y - 14.0, x + 44.0)
    wall_env = sstep_np(30.0, 110.0, z) * (1.0 - sstep_np(0.84, 1.0, ur))
    wall_env *= (1.0 - 0.65 * cleft_mask) * (1.0 - sstep_np(0.90, 0.995, z / PEAK_Z_TARGET))

    karst_flutes = np.zeros_like(z)
    for angle_f, sweep_f, width_f, h_f in (
        (-2.86, 0.04, 0.21, 26.0), (-2.24, -0.04, 0.23, 32.0),
        (-1.58, 0.04, 0.21, 28.0), (-0.94, -0.05, 0.23, 32.0),
        (-0.28, 0.04, 0.21, 28.0), (0.34, -0.04, 0.23, 34.0),
        (0.96, 0.04, 0.21, 30.0), (1.58, -0.05, 0.23, 36.0),
        (2.20, 0.04, 0.23, 32.0), (2.78, -0.04, 0.21, 26.0),
    ):
        karst_flutes += h_f * alpine._angular_arete_np(bearing, angle_f + sweep_f * ur, width_f, sharpness=0.048)

    # Broad cleaved limestone fracture planes across BOTH main spire and flanks
    karst_planes = alpine._power_voronoi_planes_np(x, y, z, cell_size=74.0, z_stretch=0.34, salt=887.3)
    macro_swell = (fbm3_np(x * 0.0080, y * 0.0080, z * 0.0060, 891.7) - 0.5) * 18.0

    z = z + wall_env * (0.72 * (karst_flutes - 13.0) + 24.0 * karst_planes)
    z = z + macro_swell * sstep_np(16.0, 120.0, z)

    # Subtle stepped limestone bedding terrace shoulders (organic tilted bedding
    # dip ~6 deg so ledges catch emerald moss shelves without wedding-cake rings!)
    dip_z = z + 0.08 * x - 0.06 * y
    shelf_wave = np.sin(dip_z * (2.0 * math.pi / 112.0) + 0.7)
    shelf_mask = sstep_np(60.0, 135.0, z) * (1.0 - sstep_np(345.0, 430.0, z)) * (1.0 - 0.65 * cleft_mask)
    z = z + 8.5 * shelf_wave * shelf_mask

    # Sweeping concave valley grounding starting earlier (start_u=0.38) so
    # foothills descend seamlessly to Z = 0 with ZERO flat hat-brim disc!
    ground_env = _outer_concave_ground(ur, start_u=0.38, power=1.56)
    z = np.maximum(0.0, z * ground_env)
    z[ur >= 0.999] = 0.0

    # Expressive organic karst monolith lean toward the valley (+Y, slight west)
    spire_lean = sstep_np(200.0, 452.0, z)
    x = x - 9.0 * spire_lean
    y = y + 6.0 * spire_lean

    z_max = float(np.max(z))
    if z_max > 1.0:
        z *= PEAK_Z_TARGET / z_max

    # Painting biases: crown jungle caps on high domes & terraces + lush lower
    # valley talus; exposed cleaved limestone on steep vertical walls
    canopy_bias = np.clip(
        0.58 * sstep_np(300.0, 446.0, z)
        + 0.48 * (1.0 - sstep_np(32.0, 152.0, z)) * (1.0 - 0.45 * cleft_mask),
        0.0,
        1.0,
    )
    cliff_bias = np.clip(
        0.72 * sstep_np(70.0, 310.0, z) * (1.0 - sstep_np(385.0, 454.0, z))
        + 0.50 * wall_env * sstep_np(14.0, 30.0, karst_flutes),
        0.0,
        1.0,
    )

    # Assemble 100% closed manifold BMesh with -80 m flared buried bedrock skirt
    bm = bmesh.new()
    v_cleft = bm.verts.layers.float.new("cleft")
    v_cbias = bm.verts.layers.float.new("cbias")
    v_rbias = bm.verts.layers.float.new("rbias")
    v_is_skirt = bm.verts.layers.int.new("is_skirt")

    disk_verts = []
    for i in range(len(x)):
        v = bm.verts.new(Vector((float(x[i]), float(y[i]), float(z[i]))))
        v[v_cleft] = float(cleft_mask[i])
        v[v_cbias] = float(canopy_bias[i])
        v[v_rbias] = float(cliff_bias[i])
        v[v_is_skirt] = 1 if ur[i] >= 0.999 else 0
        disk_verts.append(v)

    for i0, i1, i2 in disk_faces:
        f = bm.faces.new((disk_verts[i0], disk_verts[i1], disk_verts[i2]))
        f.smooth = True

    # Two flared buried bedrock skirt rings descending cleanly from Z = 0 to Z = -80.0 m
    perim = [disk_verts[idx] for idx in outer_ids]
    n_p = len(perim)
    cx = sum(v.co.x for v in perim) / n_p
    cy = sum(v.co.y for v in perim) / n_p

    skirt_spec = [
        (1.032, -32.0),
        (1.068, SKIRT_Z),
    ]
    skirt_rings: list[list[bmesh.types.BMVert]] = [perim]
    for scale_xy, sz in skirt_spec:
        ring = []
        for pv in perim:
            dx = pv.co.x - cx
            dy = pv.co.y - cy
            v = bm.verts.new(Vector((cx + dx * scale_xy, cy + dy * scale_xy, sz)))
            v[v_cleft] = 0.22
            v[v_cbias] = 0.20
            v[v_rbias] = 0.18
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

    # Flat closed bottom cap at Z = -80.0 m (winding downward -Z, flat-shaded)
    bot_ring = skirt_rings[-1]
    v_bot = bm.verts.new(Vector((cx, cy, SKIRT_Z)))
    v_bot[v_cleft] = 0.0
    v_bot[v_cbias] = 0.0
    v_bot[v_rbias] = 0.0
    v_bot[v_is_skirt] = 2
    for k in range(n_p):
        kn = (k + 1) % n_p
        f = bm.faces.new((bot_ring[kn], bot_ring[k], v_bot))
        f.smooth = False

    # Light volume-preserving Taubin polish (velvety graphic planes, crisp vertical flutes)
    bm.verts.ensure_lookup_table()
    verts = list(bm.verts)
    for _ in range(1):
        for lam in (0.24, -0.26):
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
                w = 0.26 - 0.14 * clamp((v.co.z - PEAK_Z_TARGET * 0.55) / (PEAK_Z_TARGET * 0.45 + 1.0), 0.0, 1.0)
                deltas.append((avg - v.co) * (lam * w))
            for v, d in zip(verts, deltas):
                if d is not None:
                    v.co += d
                    if v.co.z < 0.0:
                        v.co.z = 0.0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()

    # Discrete vertex concavity
    bm.verts.ensure_lookup_table()
    curv_vals = np.zeros(len(bm.verts), dtype=np.float64)
    cleft_vals = np.zeros(len(bm.verts), dtype=np.float64)
    cbias_vals = np.zeros(len(bm.verts), dtype=np.float64)
    rbias_vals = np.zeros(len(bm.verts), dtype=np.float64)
    for i, v in enumerate(bm.verts):
        cleft_vals[i] = float(v[v_cleft])
        cbias_vals[i] = float(v[v_cbias])
        rbias_vals[i] = float(v[v_rbias])
        nbrs = [e.other_vert(v).co for e in v.link_edges]
        if nbrs and v[v_is_skirt] == 0:
            avg = sum(nbrs, Vector((0.0, 0.0, 0.0))) / len(nbrs)
            curv_vals[i] = float((avg - v.co).dot(v.normal))

    # Keep continuous mountain & skirt normals smooth; selective sharp crease only on >= 62 deg cliff breaks & flat -80 m bottom cap
    for e in bm.edges:
        e.smooth = all(f.smooth for f in e.link_faces) and e.calc_face_angle(0.0) < math.radians(62.0)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)

    paint_karst_spire(
        obj,
        curv=curv_vals,
        cleft=cleft_vals,
        canopy_bias=cbias_vals,
        cliff_bias=rbias_vals,
        peak_z=PEAK_Z_TARGET,
        seed=883.0,
    )
    obj.data.update()
    return obj


# ---------------------------------------------------------------------------
# glTF Export & Strict Automated Verification
# ---------------------------------------------------------------------------


def export_and_verify(obj: bpy.types.Object) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    out_path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")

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
            stray = os.path.join(MODELS_DIR, old)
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

    dup = os.path.join(MODELS_DIR, TEX_NAME)
    if os.path.isfile(dup):
        os.remove(dup)

    with open(out_path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    accessors, views = doc["accessors"], doc["bufferViews"]
    prim = doc["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]
    has_c0 = "COLOR_0" in attrs
    has_c1 = "COLOR_1" in attrs
    if not has_c0 or has_c1:
        raise RuntimeError(f"{ASSET_ID}: bad vertex color slots has_c0={has_c0} has_c1={has_c1}")

    def read_vec(acc_idx: int, width: int) -> np.ndarray:
        acc = accessors[acc_idx]
        bv = views[acc["bufferView"]]
        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        return np.frombuffer(blob, dtype="<f4", count=acc["count"] * width, offset=start).reshape(-1, width)

    pos = read_vec(attrs["POSITION"], 3)
    nrm = read_vec(attrs["NORMAL"], 3)
    uv = read_vec(attrs["TEXCOORD_0"], 2)
    assert np.all(np.isfinite(pos)) and np.all(np.isfinite(nrm)), f"{ASSET_ID}: non-finite geometry"

    i_acc = accessors[prim["indices"]]
    i_bv = views[i_acc["bufferView"]]
    i_start = i_bv.get("byteOffset", 0) + i_acc.get("byteOffset", 0)
    idtype = {5121: "<u1", 5123: "<u2", 5125: "<u4"}[i_acc["componentType"]]
    indices = np.frombuffer(blob, dtype=idtype, count=i_acc["count"], offset=i_start).reshape(-1, 3)
    tris = int(indices.shape[0])

    v0, v1, v2 = pos[indices[:, 0]], pos[indices[:, 1]], pos[indices[:, 2]]
    face_cross = np.cross(v1 - v0, v2 - v0)
    signed_vol = float(np.sum(np.einsum("ij,ij->i", v0, face_cross)) / 6.0)
    face_len = np.linalg.norm(face_cross, axis=1, keepdims=True)
    valid = face_len[:, 0] > 1e-8
    assert np.all(valid), f"{ASSET_ID}: degenerate triangle"
    shells, inverted, _ = alpine._check_closed_shells(pos, indices)
    assert shells == 1 and not inverted, f"{ASSET_ID}: shells={shells} inverted={inverted}"
    face_n = face_cross[valid] / face_len[valid]

    avg_n = nrm[indices[valid, 0]] + nrm[indices[valid, 1]] + nrm[indices[valid, 2]]
    avg_n /= np.maximum(np.linalg.norm(avg_n, axis=1, keepdims=True), 1e-8)
    dots = np.einsum("ij,ij->i", face_n, avg_n)
    outward_ok = int(np.sum(dots > 0.30))
    outward_total = int(np.sum(valid))
    if outward_ok != outward_total:
        bad = np.where(dots <= 0.30)[0]
        for bi in bad[:5]:
            tri_pts = pos[indices[valid][bi]]
            print(f"  BAD TRI {bi}: dot={dots[bi]:.3f} y={tri_pts[:,1].round(2)} x={tri_pts[:,0].round(2)} z={tri_pts[:,2].round(2)}")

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

    c_min, c_max = float(c_lin.min()), float(c_lin.max())
    if c_min < 0.27 - 1.0 / 65535.0 or c_min >= 0.90:
        raise RuntimeError(f"{ASSET_ID}: COLOR_0 linear range [{c_min:.3f}..{c_max:.3f}] out of bounds")

    # Compute effective sRGB luminance = texture * linear COLOR_0
    image = bpy.data.images.load(os.path.join(TEX_DIR, TEX_NAME), check_existing=True)
    w, h = image.size
    pixels = np.array(image.pixels[:], dtype=np.float64).reshape(h, w, 4)
    tx = (uv[:, 0] * w).astype(int) % w
    ty = ((1.0 - uv[:, 1]) * h).astype(int) % h
    tex_srgb = pixels[ty, tx, :3]
    eff_lin = c_lin * srgb_to_lin_np(tex_srgb)
    eff_srgb = np.where(eff_lin <= 0.0031308, 12.92 * eff_lin, 1.055 * (eff_lin ** (1.0 / 2.4)) - 0.055)
    luma = 0.2126 * eff_srgb[:, 0] + 0.7152 * eff_srgb[:, 1] + 0.0722 * eff_srgb[:, 2]
    luma_min, luma_max = float(luma.min()), float(luma.max())

    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)
    size = [round(float(maxs[i] - mins[i]), 3) for i in range(3)]
    max_r = float(np.max(np.hypot(pos[:, 0], pos[:, 2])))

    if outward_ok != outward_total:
        raise RuntimeError(f"{ASSET_ID}: outward normals mismatch {outward_ok}/{outward_total}")
    if signed_vol <= 0.0:
        raise RuntimeError(f"{ASSET_ID}: negative signed volume {signed_vol:.1f}")
    if abs(float(mins[1]) - SKIRT_Z) > 0.05:
        raise RuntimeError(f"{ASSET_ID}: min_y={mins[1]:.2f} != expected {SKIRT_Z:.2f}")
    if not (3000 <= tris <= 5500):
        raise RuntimeError(f"{ASSET_ID}: tris={tris} outside target [3000..5500]")
    if luma_min < 0.18 or luma_max > 0.88:
        raise RuntimeError(f"{ASSET_ID}: effective sRGB luma [{luma_min:.3f}..{luma_max:.3f}] outside 0.18..0.88")
    if doc["images"][0]["uri"] != uri:
        raise RuntimeError(f"{ASSET_ID}: bad image uri {doc['images'][0]['uri']}")

    stats = {
        "id": ASSET_ID,
        "triangles": tris,
        "vertices": int(pos.shape[0]),
        "height_m": round(float(maxs[1] - mins[1]), 3),
        "above_ground_m": round(float(maxs[1]), 3),
        "buried_depth_m": round(float(mins[1]), 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(float(v), 3) for v in mins],
        "aabb_max_m": [round(float(v), 3) for v in maxs],
        "aabb_size_m": size,
        "color0_linear": [round(c_min, 3), round(c_max, 3)],
        "srgb_luma": [round(luma_min, 3), round(luma_max, 3)],
        "normals_ok": f"{outward_ok}/{outward_total}",
        "signed_vol_m3": round(signed_vol, 1),
        "texture_uri": doc["images"][0]["uri"],
    }
    print(
        f"  {ASSET_ID:24s} tris={tris:4d} verts={int(pos.shape[0]):4d} size={size} "
        f"y=[{float(mins[1]):.1f}..{float(maxs[1]):.1f}] r={max_r:.1f}m "
        f"c0=[{c_min:.3f}..{c_max:.3f}] luma={stats['srgb_luma']} normals={stats['normals_ok']}"
    )
    return stats


# ---------------------------------------------------------------------------
# Preview Rendering (Draft Single View + 6-Panel HD Verification Sheet)
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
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


def _aim_sun(light_obj: bpy.types.Object, from_dir: Vector) -> None:
    ray_dir = (-from_dir).normalized()
    light_obj.rotation_euler = ray_dir.to_track_quat("-Z", "Y").to_euler()


def _render_panel(
    scene: bpy.types.Scene,
    cam_loc: Vector,
    target: Vector,
    lens: float,
    rx: int,
    ry: int,
    out_path: str,
    samples: int = 22,
) -> None:
    bpy.ops.object.camera_add(location=cam_loc)
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = lens
    cam.data.clip_start = 2.0
    cam.data.clip_end = 26000.0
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
    scene.view_settings.exposure = -0.06
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam, do_unlink=True)


def _setup_jungle_lighting(scene: bpy.types.Scene) -> tuple[bpy.types.Object, bpy.types.Object, bpy.types.Object, bpy.types.Material, bpy.types.Material]:
    world = scene.world or bpy.data.worlds.new("JunglePreviewWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")
    # Jungle palette: horizon seafoam (#B4DCCB) -> teal zenith (#2B748C)
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (srgb_to_lin_scalar(0.706), srgb_to_lin_scalar(0.863), srgb_to_lin_scalar(0.796), 1.0)
    ramp.color_ramp.elements[1].position = 0.42
    ramp.color_ramp.elements[1].color = (srgb_to_lin_scalar(0.169), srgb_to_lin_scalar(0.455), srgb_to_lin_scalar(0.549), 1.0)
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.94
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.6
    sun.data.color = (1.0, 0.95, 0.82)
    sun.data.angle = math.radians(1.2)
    _aim_sun(sun, Vector((0.72, 0.42, 0.54)))

    bpy.ops.object.light_add(type="SUN")
    fill = bpy.context.active_object
    fill.name = "_prev_fill"
    fill.data.energy = 0.95
    fill.data.color = (0.50, 0.84, 0.84)
    _aim_sun(fill, Vector((-0.72, -0.35, 0.58)))

    valley_mat = _make_flat_mat(
        "_prev_jungle_valley",
        (srgb_to_lin_scalar(0.184), srgb_to_lin_scalar(0.349), srgb_to_lin_scalar(0.204), 1.0),
        alpha=1.0,
    )
    datum_mat = _make_flat_mat(
        "_prev_datum_glass",
        (srgb_to_lin_scalar(0.38), srgb_to_lin_scalar(0.66), srgb_to_lin_scalar(0.58), 1.0),
        alpha=0.35,
    )

    bpy.ops.mesh.primitive_plane_add(size=20000.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_stage_valley"
    ground.data.materials.append(valley_mat)
    return sun, fill, ground, valley_mat, datum_mat


def render_draft_preview(massif: bpy.types.Object) -> str:
    """Pass-1 quick single hero 3/4 preview (`tools/models/previews/pp_massif_jungle_spire_draft.png`)."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    sun, fill, ground, _, _ = _setup_jungle_lighting(scene)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_draft.png")
    _render_panel(
        scene,
        cam_loc=Vector((220.0, 1180.0, 225.0)),
        target=Vector((-10.0, 0.0, 190.0)),
        lens=36.0,
        rx=960,
        ry=540,
        out_path=out_path,
        samples=18,
    )
    bpy.data.objects.remove(ground, do_unlink=True)
    bpy.data.objects.remove(sun, do_unlink=True)
    bpy.data.objects.remove(fill, do_unlink=True)
    print(f"wrote {out_path}")
    return out_path


def render_preview_sheet(massif: bpy.types.Object) -> str:
    """Render 3x2 HD verification sheet (`tools/models/previews/pp_massif_jungle_spire.png`):
    Row 1: [Hero Front 3/4 (+Y)]           | [Oblique Side 3/4]
    Row 2: [Rear 3/4 (-Y, raking sun)]     | [Buried -80 m Apron Check (translucent Z=0)]
    Row 3: [Distant Karst Horizon Skyline] | [Cleaved Cliff & Canopy Cap Close-up]
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    sun, fill, ground, valley_mat, datum_mat = _setup_jungle_lighting(scene)

    pw, ph = 960, 540
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_ksp_{i}.png") for i in range(6)]

    # Panel 0: Hero Front 3/4 (+Y / glTF -Z)
    _render_panel(
        scene,
        cam_loc=Vector((210.0, 1180.0, 215.0)),
        target=Vector((-10.0, 0.0, 185.0)),
        lens=36.0, rx=pw, ry=ph, out_path=tmp[0], samples=24,
    )

    # Panel 1: Oblique Side 3/4
    _render_panel(
        scene,
        cam_loc=Vector((-880.0, 840.0, 225.0)),
        target=Vector((0.0, 0.0, 180.0)),
        lens=36.0, rx=pw, ry=ph, out_path=tmp[1], samples=24,
    )

    # Panel 2: Rear 3/4 (-Y / glTF +Z) with camera-side raking sun
    _aim_sun(sun, Vector((-0.66, -0.48, 0.54)))
    _render_panel(
        scene,
        cam_loc=Vector((-220.0, -1200.0, 220.0)),
        target=Vector((0.0, 0.0, 180.0)),
        lens=36.0, rx=pw, ry=ph, out_path=tmp[2], samples=24,
    )
    _aim_sun(sun, Vector((0.72, 0.42, 0.54)))

    # Panel 3: Translucent Z=0 datum showing the full -80 m buried flared bedrock apron
    ground.data.materials[0] = datum_mat
    _render_panel(
        scene,
        cam_loc=Vector((280.0, 1280.0, 120.0)),
        target=Vector((-10.0, 0.0, 120.0)),
        lens=34.0, rx=pw, ry=ph, out_path=tmp[3], samples=22,
    )
    ground.data.materials[0] = valley_mat

    # Panel 4: Distant Karst Horizon Ring Skyline (layered misty jade silhouettes)
    clones = []
    ring_specs = [
        (-1360.0, -240.0, -10.0, 18.0, 1.35),
        (-360.0, -60.0, -8.0, -14.0, 1.28),
        (680.0, -180.0, -10.0, 164.0, 1.42),
        (-860.0, -980.0, -18.0, 198.0, 2.05),
        (260.0, -1060.0, -18.0, -20.0, 2.25),
        (1480.0, -880.0, -16.0, 26.0, 1.95),
    ]
    massif.hide_render = True
    for idx, (rx_p, ry_p, rz_p, yaw_d, sc) in enumerate(ring_specs):
        c = massif.copy()
        c.name = f"_skyline_{idx}"
        c.location = (rx_p, ry_p, rz_p)
        c.rotation_euler = (0.0, 0.0, math.radians(yaw_d))
        c.scale = (sc, sc, sc)
        c.hide_render = False
        bpy.context.collection.objects.link(c)
        clones.append(c)

    _render_panel(
        scene,
        cam_loc=Vector((80.0, 3350.0, 240.0)),
        target=Vector((40.0, -320.0, 260.0)),
        lens=35.0, rx=pw, ry=ph, out_path=tmp[4], samples=22,
    )

    for c in clones:
        bpy.data.objects.remove(c, do_unlink=True)
    massif.hide_render = False

    # Panel 5: Close-up of cleaved limestone planes, chasm & full sugarloaf canopy crown
    _render_panel(
        scene,
        cam_loc=Vector((145.0, 840.0, 285.0)),
        target=Vector((10.0, 16.0, 250.0)),
        lens=38.0, rx=pw, ry=ph, out_path=tmp[5], samples=24,
    )

    bpy.data.objects.remove(ground, do_unlink=True)
    bpy.data.objects.remove(sun, do_unlink=True)
    bpy.data.objects.remove(fill, do_unlink=True)

    ow, oh = pw * 2, ph * 3
    out_img = np.zeros((oh, ow, 4), dtype=np.float32)
    offsets = [
        (0, ph * 2), (pw, ph * 2),  # Row 1: Hero front 3/4 | Oblique side 3/4
        (0, ph),     (pw, ph),      # Row 2: Rear 3/4       | Buried -80 m apron check
        (0, 0),      (pw, 0),       # Row 3: Distant skyline | Cleaved cliff close-up
    ]
    for idx, (p_path, (ox, oy)) in enumerate(zip(tmp, offsets)):
        im = bpy.data.images.load(p_path, check_existing=False)
        arr = np.array(im.pixels[:], dtype=np.float32).reshape(ph, pw, 4)
        # Subtle atmospheric tropical jade horizon haze on Panel 4 (#7CB0A2)
        if idx == 4:
            haze_col = np.array([0.486, 0.690, 0.635], dtype=np.float32)
            arr[:, :, :3] = arr[:, :, :3] * 0.72 + haze_col * 0.28
        out_img[oy : oy + ph, ox : ox + pw] = arr
        bpy.data.images.remove(im)
        os.remove(p_path)

    out_img[:, pw - 2 : pw + 2] = (0.07, 0.14, 0.13, 1.0)
    out_img[ph - 2 : ph + 2, :] = (0.07, 0.14, 0.13, 1.0)
    out_img[ph * 2 - 2 : ph * 2 + 2, :] = (0.07, 0.14, 0.13, 1.0)

    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    sheet = bpy.data.images.new(f"{ASSET_ID}_sheet", ow, oh, alpha=False)
    sheet.pixels.foreach_set(out_img.ravel())
    sheet.file_format = "PNG"
    sheet.filepath_raw = out_path
    sheet.save()
    bpy.data.images.remove(sheet)
    print(f"wrote {out_path} ({ow}x{oh})")
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    do_export = "--preview-only" not in sys.argv
    is_draft = "--draft" in sys.argv
    clear_scene()

    tex_path = os.path.join(TEX_DIR, TEX_NAME)
    mat = build_karst_spire_material(tex_path)
    massif = build_karst_spire_massif(mat)

    if do_export:
        print(f"Exporting karst sugarloaf massif ({ASSET_ID})...")
        stats = export_and_verify(massif)
        stray_pngs = [f for f in os.listdir(MODELS_DIR) if f.lower().endswith(".png")]
        if stray_pngs:
            raise RuntimeError(f"Stray PNGs found in {MODELS_DIR}: {stray_pngs}")
        stats_path = os.path.join(ROOT, "target", f"{ASSET_ID}_stats.json")
        os.makedirs(os.path.dirname(stats_path), exist_ok=True)
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump(stats, f, indent=2)
            f.write("\n")
        print(f"wrote {stats_path}")

    if is_draft:
        render_draft_preview(massif)
    else:
        render_preview_sheet(massif)
    print("PP_MASSIF_JUNGLE_SPIRE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
