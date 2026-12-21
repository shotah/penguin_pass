# SPDX-License-Identifier: CC0-1.0
"""Procedural Jungle Horizon Massif (`pp_massif_jungle_ridge`).

Authors one monumental, smooth-sculpted tropical jungle skyline massif glTF for
distant jungle horizon rings (`docs/jungle-kit.md`, `docs/art-direction.md`,
`docs/blender-assets.md`):

- `pp_massif_jungle_ridge` (~880 m span, +345 m main crest, -80 m buried skirt,
  4,836 tris):
  Broad, sweeping Stylized Graphic Travel-Poster tropical ridge inspired by
  fluted volcanic emerald cordilleras (Kauai Na Pali / Serra do Mar / cloud-
  forest ridges) — a commanding asymmetric west-center canopy-crowned summit
  dome (+345 m) sweeping gracefully across an undulating high emerald spine
  into a lower east crest (~268 m) and cascading rainforest shoulders (~224 m /
  ~176 m) tapering into concave valley tails, bold radiating Na Pali fluted
  buttresses separated by cool-teal rain-erosion ravines, selective blue-slate
  volcanic basalt escarpments peeking through steep upper cliff faces, and
  lush canopy-draped foothills grounded by a -80 m flared buried bedrock skirt.

Technical contract:
- Smooth shading (`f.smooth = True`) across the entire mountain & skirt +
  gentle volume-preserving Taubin polish + selective 55 deg creases ONLY along
  genuine cliff lips and the flat -80 m bottom cap.
- Single opaque, single-sided matte material (`Jungle_Ridge`, roughness 0.96,
  metallic 0.0, specular 0.0) reusing existing `../textures/jungle_foliage.png`
  read-only (never overwrites or duplicates textures).
- Continuous UVs (seamless world-aligned U, canopy tone clamped in V
  [0.04..0.96]) + smooth linear `COLOR_0` (>= 0.28 per channel) separating
  sunlit tropical emerald ridge crests, deep cool blue-teal rainforest ravines,
  and selective cool slate-basalt cliff walls with zero material seams or
  triangle stair-stepping.
- Hero front face points along Blender +Y (glTF -Z), matching `pp_massifs.py`
  and `plan_alpine_massifs` inward-aiming placement.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_massif_jungle.py"
Pass `--preview-only` to render the verification sheet without exporting glTF.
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

ASSET_ID = "pp_massif_jungle_ridge"
TEX_NAME = "jungle_foliage.png"
MAT_NAME = "Jungle_Ridge"
PEAK_Z_TARGET = 345.0


# ---------------------------------------------------------------------------
# Tropical Ridge Sculpting Primitives
# ---------------------------------------------------------------------------


def _jungle_dome_lobe(
    px: np.ndarray,
    py: np.ndarray,
    cx: float,
    cy: float,
    height: float,
    rx: float,
    ry: float,
    angle: float = 0.0,
    slope_pow: float = 1.48,
    crown_round: float = 0.24,
) -> np.ndarray:
    """Broad, lush canopy-crowned tropical ridge dome / stepped tepui shoulder.

    Uses a gentler crown rounding (`crown_round ~ 0.24`) and broader profile so
    crests read as monumental rainforest-clad ridges instead of sharp alpine teeth.
    """
    ca, sa = math.cos(angle), math.sin(angle)
    dx = px - cx
    dy = py - cy
    lx = (dx * ca + dy * sa) / rx
    ly = (-dx * sa + dy * ca) / ry
    r = np.sqrt(lx * lx + ly * ly + crown_round * crown_round) - crown_round
    r = np.maximum(0.0, r)
    return height * np.exp(-1.12 * (r ** slope_pow))


def _jungle_buttress_rib(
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
    crest_soft: float = 8.0,
    power: float = 1.15,
    height_exp: float = 1.08,
) -> np.ndarray:
    """Sweeping Na Pali-style fluted emerald ridge buttress descending cleanly
    from the volcanic spine into lush valley foothills.
    """
    _, t, signed = dist_to_segment_2d(px, py, ax, ay, bx, by)
    bow_shift = curve_bow * np.sin(t * math.pi)
    eff_perp = np.abs(signed - bow_shift)
    vx, vy = bx - ax, by - ay
    seg_len = math.hypot(vx, vy) + 1e-6
    along_raw = ((px - ax) * vx + (py - ay) * vy) / (seg_len * seg_len)
    end_over = np.maximum(0.0, np.maximum(-along_raw, along_raw - 1.0)) * seg_len
    d_eff = np.sqrt(eff_perp * eff_perp + end_over * end_over + crest_soft * crest_soft) - crest_soft
    w = width_a + (width_b - width_a) * (t ** 0.80)
    z_crest = zb + (za - zb) * ((1.0 - t) ** height_exp)
    profile = np.exp(-((np.maximum(0.0, d_eff) / w) ** power))
    return z_crest * profile


def _carve_ravine(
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
    """Smooth tropical rain-erosion ravine / waterfall chute mask [0..1]."""
    _, t, signed = dist_to_segment_2d(px, py, ax, ay, bx, by)
    bow = curve_bow * np.sin(t * math.pi)
    w = width_a + (width_b - width_a) * t
    along_env = np.sin(np.clip(t, 0.0, 1.0) * math.pi) ** 0.72
    return np.exp(-(((signed - bow) / w) ** 2)) * along_env


# ---------------------------------------------------------------------------
# Material (Reuses Existing `jungle_foliage.png` Read-Only)
# ---------------------------------------------------------------------------


def build_jungle_ridge_material(tex_path: str) -> bpy.types.Material:
    if not os.path.isfile(tex_path):
        raise FileNotFoundError(f"Expected existing jungle texture at {tex_path}")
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
# Continuous UVs & Smooth Linear `COLOR_0` Painting (Vegetated Ridge + Basalt)
# ---------------------------------------------------------------------------


def paint_jungle_massif(
    obj: bpy.types.Object,
    curv: np.ndarray,
    ravine: np.ndarray,
    canopy_bias: np.ndarray,
    cliff_bias: np.ndarray,
    peak_z: float,
    seed: float = 709.0,
) -> None:
    """Paint seamless canopy UVs and smooth linear `COLOR_0` vertex colours.

    - U tiles seamlessly along the ridge (`jungle_foliage.png` is periodic in U).
    - V maps lush canopy tone [0.04..0.96] (low V = cool shaded jungle teal /
      basalt cliff base; high V = warm sunlit tropical canopy crowns).
    - Linear `COLOR_0` stays strictly >= 0.28 per channel while carving bold
      travel-poster separation:
      * Lush sunlit emerald-olive ridge crests and fluted spines
      * Deep cool blue-teal rainforest ravines and misty valley aprons
      * Selective cool blue-slate volcanic basalt cliffs on sheer upper scarps
        (no muddy grey-brown!)
    """
    mesh = obj.data
    coords = np.array([tuple(v.co) for v in mesh.vertices], dtype=np.float64)
    vnorms = np.array([tuple(v.normal) for v in mesh.vertices], dtype=np.float64)
    vx, vy, vz = coords[:, 0], coords[:, 1], coords[:, 2]
    nx, ny, nz = vnorms[:, 0], vnorms[:, 1], vnorms[:, 2]

    # Macro botanical patch variation (broad canopy groves & waterfall moss streaks)
    grove = fbm3_np(vx * 0.0080, vy * 0.0080, vz * 0.0055, seed + 11.3) - 0.5
    streaks = fbm3_np(vx * 0.020, vy * 0.020, vz * 0.0040, seed + 43.7) - 0.5

    # Altitude, slope, and concavity signals
    alt_t = sstep_np(0.0, peak_z * 0.92, vz)
    flatness = sstep_np(0.36, 0.84, nz)
    # Selective steep escarpments only (so lush emerald vegetation dominates the ridge!)
    steepness = 1.0 - sstep_np(0.36, 0.62, nz)
    # Positive curv = concave ravine; negative curv = convex fluted ridge spine
    ridge_crest = sstep_np(-0.25, -3.0, curv)
    ravine_hollow = sstep_np(0.35, 3.4, curv)

    # Selective exposed cool blue-slate volcanic cliff scarps on sheer upper/mid walls
    cliff_raw = steepness * sstep_np(58.0, 165.0, vz) * (0.72 + 0.56 * cliff_bias + 0.40 * streaks)
    cliff_raw *= (1.0 - 0.68 * ridge_crest) * (1.0 - 0.35 * canopy_bias)
    cliff_mask = np.clip(sstep_np(0.30, 0.68, cliff_raw), 0.0, 0.90)

    # Sunlit canopy richness (0 = cool shaded teal ravine/apron, 1 = sunlit emerald crest)
    sun_face = sstep_np(-0.30, 0.70, 0.55 * nx + 0.45 * ny + 0.70 * nz)
    canopy_rich = (
        0.34 * alt_t
        + 0.24 * flatness
        + 0.34 * ridge_crest
        + 0.16 * sun_face
        + 0.22 * canopy_bias
        + 0.20 * grove
        - 0.42 * ravine
        - 0.26 * ravine_hollow
    )
    canopy_rich = np.clip(canopy_rich, 0.0, 1.0) * (1.0 - 0.85 * cliff_mask)

    # Continuous UVs: seamless U along ridge & elevation, V clamped [0.04..0.96]
    u_coord = (vx * 0.76 + vy * 0.48 + vz * 0.26) / 155.0
    v_coord = np.clip(0.06 + 0.88 * canopy_rich + 0.10 * streaks, 0.04, 0.96)
    v_coord = v_coord * (1.0 - cliff_mask) + 0.05 * cliff_mask
    skirt_blend = sstep_np(16.0, -45.0, vz)
    v_coord = v_coord * (1.0 - skirt_blend) + 0.05 * skirt_blend

    loop_vids = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    uv = np.column_stack((u_coord, v_coord))
    for existing_uv in list(mesh.uv_layers):
        mesh.uv_layers.remove(existing_uv)
    uv_layer = mesh.uv_layers.new(name="UVMap")
    uv_layer.data.foreach_set("uv", uv[loop_vids].astype(np.float32).ravel())

    # Smooth linear COLOR_0 palette (strictly >= 0.28 per channel):
    # 1. Deep atmospheric cool jungle teal-jade (ravines & lower valley foothills)
    c_shadow = np.array([0.28, 0.42, 0.70], dtype=np.float64)
    # 2. Mid-slope lush velvet emerald rainforest
    c_mid = np.array([0.36, 0.60, 0.58], dtype=np.float64)
    # 3. Sunlit tropical emerald-olive canopy crests & fluted buttress spines
    c_crest = np.array([0.64, 0.84, 0.48], dtype=np.float64)
    # 4. Selective cool blue-slate volcanic basalt cliffs (high B vs R keeps
    #    exposed rock cool blue-slate under warm tropical sun — zero muddy brown!)
    c_basalt_dark = np.array([0.46, 0.28, 0.82], dtype=np.float64)
    c_basalt_lit = np.array([0.62, 0.36, 0.96], dtype=np.float64)

    t1 = np.clip(canopy_rich * 2.0, 0.0, 1.0)[:, None]
    t2 = np.clip((canopy_rich - 0.5) * 2.0, 0.0, 1.0)[:, None]
    veg_col = c_shadow * (1.0 - t1) + c_mid * t1
    veg_col = veg_col * (1.0 - t2) + c_crest * t2

    # Cool blue-jade aerial mist deepening inside ravines and along lower valley base
    mist_t = np.clip(0.55 * ravine + 0.38 * ravine_hollow + 0.42 * (1.0 - alt_t), 0.0, 1.0)
    veg_col[:, 0] *= 1.0 - 0.14 * mist_t
    veg_col[:, 1] *= 1.0 - 0.06 * mist_t
    veg_col[:, 2] *= 1.0 + 0.18 * mist_t

    basalt_t = np.clip(0.32 + 0.48 * sun_face + 0.28 * alt_t + 0.22 * grove, 0.0, 1.0)[:, None]
    rock_col = c_basalt_dark * (1.0 - basalt_t) + c_basalt_lit * basalt_t

    col_lin = veg_col * (1.0 - cliff_mask[:, None]) + rock_col * cliff_mask[:, None]

    # Gentle ambient occlusion deepening in ravines and buried -80 m skirt
    ao_mult = 0.88 + 0.16 * nz - 0.14 * ravine - 0.08 * ravine_hollow + 0.10 * grove
    ao_mult *= 0.80 + 0.20 * sstep_np(SKIRT_Z, 70.0, vz)
    col_lin = col_lin * np.clip(ao_mult, 0.74, 1.08)[:, None]
    col_lin = np.clip(col_lin, 0.28, 0.98)

    for existing in list(mesh.color_attributes):
        mesh.color_attributes.remove(existing)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0

    rgba = np.ones((len(mesh.loops), 4), dtype=np.float32)
    rgba[:, :3] = col_lin[loop_vids].astype(np.float32)
    layer.data.foreach_set("color", rgba.ravel())


# ---------------------------------------------------------------------------
# Hero Jungle Ridge Massif Builder (`pp_massif_jungle_ridge`)
# ---------------------------------------------------------------------------


def build_jungle_ridge_massif(mat: bpy.types.Material) -> bpy.types.Object:
    """Build `pp_massif_jungle_ridge`: sweeping asymmetric tropical cordillera
    ridge (~870 m wide x ~550 m deep, +345 m hero emerald summit sweeping down
    across a cascading fluted ridge spine into concave rainforest foothill
    tails, -80 m buried bedrock skirt, 4,836 tris).
    """
    ux, uy, ur, disk_faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)

    # Wide, sweeping cordillera footprint (~870 m span east-west, ~550 m deep)
    # with organic foothill lobes so neighbouring horizon instances interlock
    # into an unbroken tropical range!
    plan_mod = (
        1.0
        + 0.07 * np.cos(2.0 * (ang - 0.12))
        + 0.045 * np.sin(3.0 * ang + 0.45)
        + 0.025 * np.cos(5.0 * ang - 0.35)
    )
    x = ux * 388.0 * plan_mod
    y = uy * 250.0 * plan_mod

    # 1. Sweeping asymmetric main volcanic ridge spine running WSW -> ENE:
    #    Rises dramatically from a long west foothill tail up to the hero peak
    #    (-84, +14, 345 m), then cascades gracefully across an undulating ridge
    #    into a mid-east crest (+96, +24, 268 m) and long sweeping east tail!
    spine_west = _jungle_buttress_rib(
        x, y, -388.0, -48.0, 12.0, -84.0, 14.0, 336.0,
        width_a=132.0, width_b=138.0, curve_bow=22.0, crest_soft=14.0, power=1.18, height_exp=0.88,
    )
    spine_mid = _jungle_buttress_rib(
        x, y, -84.0, 14.0, 330.0, 108.0, 24.0, 264.0,
        width_a=128.0, width_b=118.0, curve_bow=26.0, crest_soft=12.0, power=1.16, height_exp=1.0,
    )
    spine_east = _jungle_buttress_rib(
        x, y, 108.0, 24.0, 258.0, 388.0, -32.0, 10.0,
        width_a=118.0, width_b=136.0, curve_bow=-20.0, crest_soft=14.0, power=1.18, height_exp=1.15,
    )

    # 2. Asymmetric cascading tropical ridge domes (distinct height staircase:
    #    345 m -> 268 m -> 228 m -> 178 m -> sweeping tails; zero flat loaf!):
    p_hero = _jungle_dome_lobe(x, y, -84.0, 14.0, 348.0, 178.0, 144.0, angle=0.14, slope_pow=1.28, crown_round=0.19)
    p_east = _jungle_dome_lobe(x, y, 108.0, 24.0, 268.0, 154.0, 132.0, angle=-0.16, slope_pow=1.32, crown_round=0.22)
    p_west_sh = _jungle_dome_lobe(x, y, -218.0, -14.0, 224.0, 136.0, 120.0, angle=0.24, slope_pow=1.34, crown_round=0.22)
    p_far_e = _jungle_dome_lobe(x, y, 238.0, 4.0, 176.0, 128.0, 114.0, angle=-0.18, slope_pow=1.32, crown_round=0.24)

    # 3. Signature Na Pali-style radiating emerald buttress fins sweeping from the
    #    high spine all the way down into gentle concave valley aprons!
    flutes = [
        # Front-facing (+Y / glTF -Z) heroic fluted cathedral fins
        _jungle_buttress_rib(x, y, -218.0, -14.0, 218.0, -296.0, 176.0, 0.0, 44.0, 106.0, curve_bow=-18.0, crest_soft=7.5, power=1.12, height_exp=1.25),
        _jungle_buttress_rib(x, y, -144.0, 6.0, 286.0, -182.0, 228.0, 0.0, 42.0, 98.0, curve_bow=18.0, crest_soft=6.8, power=1.08, height_exp=1.22),
        _jungle_buttress_rib(x, y, -78.0, 16.0, 338.0, -56.0, 248.0, 0.0, 48.0, 108.0, curve_bow=-22.0, crest_soft=6.5, power=1.08, height_exp=1.22),
        _jungle_buttress_rib(x, y, 16.0, 28.0, 268.0, 42.0, 244.0, 0.0, 44.0, 100.0, curve_bow=20.0, crest_soft=7.0, power=1.10, height_exp=1.24),
        _jungle_buttress_rib(x, y, 110.0, 24.0, 262.0, 152.0, 228.0, 0.0, 44.0, 100.0, curve_bow=-18.0, crest_soft=7.0, power=1.10, height_exp=1.24),
        _jungle_buttress_rib(x, y, 224.0, 4.0, 174.0, 294.0, 174.0, 0.0, 44.0, 102.0, curve_bow=16.0, crest_soft=8.0, power=1.14, height_exp=1.26),
        # Rear-facing (-Y / glTF +Z) broad vegetated counterweight buttresses (360° skyline)
        _jungle_buttress_rib(x, y, -206.0, -16.0, 214.0, -264.0, -198.0, 0.0, 50.0, 112.0, curve_bow=18.0, crest_soft=8.5, power=1.14, height_exp=1.24),
        _jungle_buttress_rib(x, y, -84.0, 14.0, 326.0, -98.0, -244.0, 0.0, 54.0, 116.0, curve_bow=-22.0, crest_soft=7.5, power=1.12, height_exp=1.22),
        _jungle_buttress_rib(x, y, 36.0, 18.0, 254.0, 52.0, -240.0, 0.0, 50.0, 110.0, curve_bow=18.0, crest_soft=8.0, power=1.14, height_exp=1.24),
        _jungle_buttress_rib(x, y, 134.0, 18.0, 248.0, 198.0, -206.0, 0.0, 48.0, 108.0, curve_bow=-18.0, crest_soft=8.0, power=1.14, height_exp=1.24),
        _jungle_buttress_rib(x, y, 244.0, -2.0, 166.0, 316.0, -158.0, 0.0, 46.0, 102.0, curve_bow=14.0, crest_soft=8.5, power=1.16, height_exp=1.26),
    ]

    z = smax_np(spine_west, spine_mid, 28.0)
    z = smax_np(z, spine_east, 28.0)
    z = smax_np(z, p_hero, 24.0)
    z = smax_np(z, p_east, 26.0)
    z = smax_np(z, p_west_sh, 26.0)
    z = smax_np(z, p_far_e, 26.0)
    for rib in flutes:
        z = smax_np(z, rib, 22.0)

    # 4. Graceful undulating ridge cols + dramatic rain-erosion tropical ravines
    col_wh = np.exp(-(((x + 162.0) / 44.0) ** 2 + ((y + 2.0) / 56.0) ** 2))
    col_he = np.exp(-(((x - 16.0) / 50.0) ** 2 + ((y - 20.0) / 60.0) ** 2))
    col_ef = np.exp(-(((x - 178.0) / 42.0) ** 2 + ((y - 12.0) / 54.0) ** 2))
    z = z - 30.0 * col_wh - 38.0 * col_he - 24.0 * col_ef

    ravines = [
        _carve_ravine(x, y, -184.0, 0.0, -242.0, 214.0, 22.0, 42.0, curve_bow=-16.0),
        _carve_ravine(x, y, -112.0, 18.0, -118.0, 242.0, 20.0, 40.0, curve_bow=18.0),
        _carve_ravine(x, y, -26.0, 26.0, -6.0, 248.0, 24.0, 44.0, curve_bow=-16.0),
        _carve_ravine(x, y, 68.0, 28.0, 96.0, 240.0, 22.0, 42.0, curve_bow=16.0),
        _carve_ravine(x, y, 168.0, 16.0, 218.0, 212.0, 22.0, 40.0, curve_bow=-14.0),
        # Rear ravines
        _carve_ravine(x, y, -152.0, -14.0, -188.0, -224.0, 24.0, 44.0, curve_bow=14.0),
        _carve_ravine(x, y, -20.0, -10.0, -24.0, -244.0, 26.0, 46.0, curve_bow=-16.0),
        _carve_ravine(x, y, 92.0, -8.0, 124.0, -226.0, 24.0, 42.0, curve_bow=14.0),
        _carve_ravine(x, y, 204.0, -12.0, 256.0, -190.0, 22.0, 38.0, curve_bow=-12.0),
    ]
    ravine_mask = np.clip(np.maximum.reduce(ravines), 0.0, 1.0)
    z = z - 32.0 * ravine_mask * sstep_np(22.0, 130.0, z) * (1.0 - sstep_np(275.0, 342.0, z))

    # 5. Secondary fluted ribs + billowing macro-canopy undulations
    bearing = np.arctan2(y, x)
    flank_env = sstep_np(0.08, 0.42, ur) * (1.0 - sstep_np(0.76, 1.0, ur))
    flank_env *= (1.0 - 0.80 * ravine_mask) * (1.0 - sstep_np(0.78, 0.98, z / PEAK_Z_TARGET))
    micro_flutes = np.zeros_like(z)
    for angle_f, sweep_f, width_f, h_f in (
        (-2.82, 0.14, 0.22, 24.0), (-2.12, -0.16, 0.25, 30.0),
        (-1.46, 0.18, 0.22, 26.0), (-0.82, -0.14, 0.24, 28.0),
        (-0.20, 0.16, 0.23, 24.0), (0.34, -0.16, 0.25, 30.0),
        (0.92, 0.14, 0.22, 28.0), (1.52, -0.18, 0.24, 34.0),
        (2.14, 0.16, 0.25, 30.0), (2.76, -0.14, 0.22, 24.0),
    ):
        micro_flutes += h_f * alpine._angular_arete_np(bearing, angle_f + sweep_f * ur, width_f, sharpness=0.065)

    canopy_swells = (fbm3_np(x * 0.0110, y * 0.0110, z * 0.0085, 733.1) - 0.5) * 24.0
    volcanic_steps = alpine._power_voronoi_planes_np(x, y, z, cell_size=92.0, z_stretch=0.50, salt=719.3)

    relief = flank_env * (0.76 * (micro_flutes - 12.0) + 14.0 * volcanic_steps)
    z = z + relief + canopy_swells * sstep_np(20.0, 110.0, z)

    # Graceful sweeping concave foothill grounding (starts earlier at start_u=0.38
    # with concave tail so flanks sweep naturally to Z = 0 — ZERO boxy trapezoid!)
    ground_env = _outer_concave_ground(ur, start_u=0.38, power=1.62)
    z = np.maximum(0.0, z * ground_env)
    z[ur >= 0.999] = 0.0

    # Gentle organic forward crest lean on the hero peak
    peak_lean = sstep_np(185.0, 342.0, z)
    x = x - 12.0 * peak_lean
    y = y + 9.0 * peak_lean

    z_max = float(np.max(z))
    if z_max > 1.0:
        z *= PEAK_Z_TARGET / z_max

    # Painting biases: lush emerald crowns across ridge spines & broad shoulders;
    # selective cool slate-basalt cliff walls on sheer front escarpments
    canopy_bias = np.clip(
        0.54 * sstep_np(18.0, 145.0, z) * (1.0 - 0.62 * ravine_mask)
        + 0.42 * sstep_np(235.0, 338.0, z),
        0.0,
        1.0,
    )
    cliff_bias = np.clip(
        0.64 * flank_env * sstep_np(13.0, 29.0, micro_flutes)
        + 0.60 * sstep_np(16.0, 122.0, y) * sstep_np(88.0, 238.0, z) * (1.0 - 0.80 * ravine_mask),
        0.0,
        1.0,
    )

    # Assemble 100% closed manifold BMesh with -80 m flared buried bedrock skirt
    bm = bmesh.new()
    v_ravine = bm.verts.layers.float.new("ravine")
    v_cbias = bm.verts.layers.float.new("cbias")
    v_rbias = bm.verts.layers.float.new("rbias")
    v_is_skirt = bm.verts.layers.int.new("is_skirt")

    disk_verts = []
    for i in range(len(x)):
        v = bm.verts.new(Vector((float(x[i]), float(y[i]), float(z[i]))))
        v[v_ravine] = float(ravine_mask[i])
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
            v[v_ravine] = 0.25
            v[v_cbias] = 0.0
            v[v_rbias] = 0.10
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
    v_bot[v_ravine] = 0.0
    v_bot[v_cbias] = 0.0
    v_bot[v_rbias] = 0.0
    v_bot[v_is_skirt] = 2
    for k in range(n_p):
        kn = (k + 1) % n_p
        f = bm.faces.new((bot_ring[kn], bot_ring[k], v_bot))
        f.smooth = False

    # Gentle volume-preserving Taubin polish (velvety rainforest slopes while keeping flutes crisp)
    bm.verts.ensure_lookup_table()
    verts = list(bm.verts)
    for _ in range(1):
        for lam in (0.30, -0.32):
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
                w = 0.36 - 0.14 * clamp((v.co.z - PEAK_Z_TARGET * 0.65) / (PEAK_Z_TARGET * 0.35 + 1.0), 0.0, 1.0)
                w = clamp(w + 0.16 * max(0.0, v[v_ravine]), 0.16, 0.48)
                deltas.append((avg - v.co) * (lam * w))
            for v, d in zip(verts, deltas):
                if d is not None:
                    v.co += d
                    if v.co.z < 0.0:
                        v.co.z = 0.0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()

    # Discrete vertex concavity (positive = concave ravine, negative = convex ridge crest)
    bm.verts.ensure_lookup_table()
    curv_vals = np.zeros(len(bm.verts), dtype=np.float64)
    rav_vals = np.zeros(len(bm.verts), dtype=np.float64)
    cbias_vals = np.zeros(len(bm.verts), dtype=np.float64)
    rbias_vals = np.zeros(len(bm.verts), dtype=np.float64)
    for i, v in enumerate(bm.verts):
        rav_vals[i] = float(v[v_ravine])
        cbias_vals[i] = float(v[v_cbias])
        rbias_vals[i] = float(v[v_rbias])
        nbrs = [e.other_vert(v).co for e in v.link_edges]
        if nbrs and v[v_is_skirt] == 0:
            avg = sum(nbrs, Vector((0.0, 0.0, 0.0))) / len(nbrs)
            curv_vals[i] = float((avg - v.co).dot(v.normal))

    # Smooth normals across all continuous slopes; sharp crease only at >= 55 deg (e.g. bottom cap)
    for e in bm.edges:
        e.smooth = e.calc_face_angle(0.0) < math.radians(55.0)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)

    paint_jungle_massif(
        obj,
        curv=curv_vals,
        ravine=rav_vals,
        canopy_bias=cbias_vals,
        cliff_bias=rbias_vals,
        peak_z=PEAK_Z_TARGET,
        seed=709.0,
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
    outward_ok = int(np.sum(np.einsum("ij,ij->i", face_n, avg_n) > 0.30))
    outward_total = int(np.sum(valid))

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
# 6-Panel Tropical Daylight & Distant Horizon Skyline Preview Sheet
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
    samples: int = 24,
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
    scene.view_settings.exposure = -0.10
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam, do_unlink=True)


def render_preview_sheet(massif: bpy.types.Object) -> str:
    """Render 3x2 verification sheet (`tools/models/previews/pp_massif_jungle_ridge.png`):
    Row 1: [Hero Front 3/4 (+Y)]          | [Oblique Side 3/4]
    Row 2: [Rear 3/4 (-Y, raking sun)]    | [Buried -80 m Skirt Check (translucent Z=0)]
    Row 3: [Distant Horizon Ring Skyline] | [Fluted Buttress & Escarpment Close-up]
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("JunglePreviewWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")
    # Match `godot/themes/jungle.json` sky gradient (horizon seafoam -> teal zenith)
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (srgb_to_lin_scalar(0.68), srgb_to_lin_scalar(0.85), srgb_to_lin_scalar(0.78), 1.0)
    ramp.color_ramp.elements[1].position = 0.42
    ramp.color_ramp.elements[1].color = (srgb_to_lin_scalar(0.12), srgb_to_lin_scalar(0.44), srgb_to_lin_scalar(0.56), 1.0)
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.92
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Warm tropical sun matching `jungle.json` (`sun.color = [1.0, 0.95, 0.80]`)
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.5
    sun.data.color = (1.0, 0.95, 0.82)
    sun.data.angle = math.radians(1.4)
    _aim_sun(sun, Vector((0.68, 0.46, 0.56)))

    bpy.ops.object.light_add(type="SUN")
    fill = bpy.context.active_object
    fill.name = "_prev_fill"
    fill.data.energy = 0.95
    fill.data.color = (0.54, 0.84, 0.82)
    _aim_sun(fill, Vector((-0.72, -0.35, 0.58)))

    valley_mat = _make_flat_mat(
        "_prev_jungle_valley",
        (srgb_to_lin_scalar(0.16), srgb_to_lin_scalar(0.35), srgb_to_lin_scalar(0.20), 1.0),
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

    pw, ph = 960, 540
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_jmf_{i}.png") for i in range(6)]

    # Panel 0: Hero Front 3/4 (+Y / glTF -Z)
    _render_panel(
        scene,
        cam_loc=Vector((210.0, 1280.0, 195.0)),
        target=Vector((0.0, 0.0, 138.0)),
        lens=36.0, rx=pw, ry=ph, out_path=tmp[0], samples=24,
    )

    # Panel 1: Oblique Side 3/4
    _render_panel(
        scene,
        cam_loc=Vector((-920.0, 860.0, 215.0)),
        target=Vector((0.0, 0.0, 135.0)),
        lens=36.0, rx=pw, ry=ph, out_path=tmp[1], samples=24,
    )

    # Panel 2: Rear 3/4 (-Y / glTF +Z) with camera-side raking sun to inspect back sculpting
    _aim_sun(sun, Vector((-0.64, -0.52, 0.56)))
    _render_panel(
        scene,
        cam_loc=Vector((-240.0, -1300.0, 210.0)),
        target=Vector((0.0, 0.0, 135.0)),
        lens=36.0, rx=pw, ry=ph, out_path=tmp[2], samples=24,
    )
    _aim_sun(sun, Vector((0.68, 0.46, 0.56)))

    # Panel 3: Translucent Z=0 datum showing the full -80 m buried bedrock apron
    ground.data.materials[0] = datum_mat
    _render_panel(
        scene,
        cam_loc=Vector((300.0, 1380.0, 105.0)),
        target=Vector((0.0, 0.0, 92.0)),
        lens=34.0, rx=pw, ry=ph, out_path=tmp[3], samples=22,
    )
    ground.data.materials[0] = valley_mat

    # Panel 4: Distant Horizon Skyline Range (overlapping inner + outer ring silhouettes)
    clones = []
    ring_specs = [
        # (x, y, z, yaw_deg, scale)
        (-1520.0, -240.0, -10.0, 14.0, 1.50),
        (-420.0, -80.0, -8.0, -12.0, 1.44),
        (820.0, -160.0, -10.0, 168.0, 1.58),
        (-980.0, -960.0, -18.0, 194.0, 2.25),
        (320.0, -1040.0, -18.0, -16.0, 2.45),
        (1720.0, -840.0, -16.0, 20.0, 2.15),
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
        cam_loc=Vector((80.0, 3450.0, 225.0)),
        target=Vector((60.0, -320.0, 225.0)),
        lens=35.0, rx=pw, ry=ph, out_path=tmp[4], samples=22,
    )

    for c in clones:
        bpy.data.objects.remove(c, do_unlink=True)
    massif.hide_render = False

    # Panel 5: Closer fluted ridge & basalt escarpment detail
    _render_panel(
        scene,
        cam_loc=Vector((110.0, 800.0, 215.0)),
        target=Vector((-35.0, 18.0, 178.0)),
        lens=42.0, rx=pw, ry=ph, out_path=tmp[5], samples=24,
    )

    bpy.data.objects.remove(ground, do_unlink=True)
    bpy.data.objects.remove(sun, do_unlink=True)
    bpy.data.objects.remove(fill, do_unlink=True)

    ow, oh = pw * 2, ph * 3
    out_img = np.zeros((oh, ow, 4), dtype=np.float32)
    offsets = [
        (0, ph * 2), (pw, ph * 2),  # Row 1: Hero front 3/4 | Oblique side 3/4
        (0, ph),     (pw, ph),      # Row 2: Rear 3/4       | Buried -80 m skirt check
        (0, 0),      (pw, 0),       # Row 3: Distant skyline range | Fluted detail close-up
    ]
    for idx, (p_path, (ox, oy)) in enumerate(zip(tmp, offsets)):
        im = bpy.data.images.load(p_path, check_existing=False)
        arr = np.array(im.pixels[:], dtype=np.float32).reshape(ph, pw, 4)
        # Subtle atmospheric tropical horizon haze on Panel 4 (distant skyline)
        if idx == 4:
            haze_col = np.array([0.54, 0.74, 0.66], dtype=np.float32)
            arr[:, :, :3] = arr[:, :, :3] * 0.76 + haze_col * 0.24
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
    clear_scene()

    tex_path = os.path.join(TEX_DIR, TEX_NAME)
    mat = build_jungle_ridge_material(tex_path)
    massif = build_jungle_ridge_massif(mat)

    if do_export:
        print(f"Exporting smooth-sculpted jungle horizon massif ({ASSET_ID})...")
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

    render_preview_sheet(massif)
    print("PP_MASSIF_JUNGLE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
