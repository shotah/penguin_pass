# SPDX-License-Identifier: CC0-1.0
"""Procedural Jungle Karst Sugarloaf Spire Massif (`pp_massif_jungle_spire`).

Authors one monumental, cleaved-plane tropical karst spire massif glTF for
distant jungle horizon rings (`docs/courses/jungle-kit.md`, `docs/art-direction.md`,
`docs/blender-assets.md`):

- `pp_massif_jungle_spire` (~630 m span, +458 m chiseled twin-crested hero karst
  monolith, -80 m flared buried skirt, 10,260 tris):
  Monumental Stylized Graphic Travel-Poster tower-karst massif inspired by
  Guilin, Krabi, and `docs/img/art/concept-jungle-day.jpg` — unmistakably
  distinct from the broad horizontal `pp_massif_jungle_ridge` cordillera.
  Features:
  * Asymmetric twin-crested cleaved limestone hero spire (+458 m main fang with
    fused +374 m upper west shoulder crag) separated across a deep shadowed
    vertical karst chasm from a slender leaning east companion spire (+368 m)
  * Stepped mossy jungle-terrace bastions (west +284 m, east +242 m, rear
    counterweight spires +298 m / +248 m, and fore mossy crag shoulders) so
    every 360° horizon rotation reads as a dramatic asymmetric karst skyline
  * Bold vertical karst rain-dissolution flutes around BOTH primary spires plus
    dual-scale lateral & vertical Power-Voronoi limestone cleavage planes
  * Broken stepped horizontal mossy jungle shelves with crisp overhang shadow
    lips underneath (zero wedding-cake rings, zero horizontal UV zebra stripes)
  * Broad concave rainforest-draped talus apron grounded by a 3-ring -80 m
    flared buried bedrock skirt (zero flat pancake brim)

Technical contract:
- Smooth shading (`f.smooth = True`) by default across continuous talus slopes
  and broad planes + selective sharp creases (`EDGE_SPLIT` at ~37° on upper
  cliff arêtes and stepped ledge lips, ~50° on lower talus, plus flat -80 m cap;
  1 closed watertight welded manifold shell, 100% outward normals).
- Single opaque, single-sided matte material (`Karst_Spire`, roughness 0.96,
  metallic 0.0, specular 0.0) reusing existing `../textures/stone_karst_mossy.png`
  read-only (never overwrites or duplicates textures).
- Continuous seamless world-aligned UVs (zero horizontal zebra banding) + high-
  contrast travel-poster linear `COLOR_0` (>= 0.28 per channel, effective sRGB
  luminance strictly within [0.18..0.88]) separating warm sunlit cream-limestone
  facets, lush sunlit emerald-olive mossy ledges/crowns, and deep cool blue-jade
  shadowed clefts so facets survive aerial fog at 2.15–3.15× horizon scale.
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

# Uniform hexagonal-lattice circular disk:
# R = 38 -> 6*38^2 = 8,664 near-equilateral visible surface tris (~7.2 m spacing on cliffs!)
# + 3 flared bedrock skirt rings (3 * 228 * 2 = 1,368 tris) + flat bottom cap (228 tris)
# = 10,260 triangles (comfortably inside the 7,500–12,000 horizon massif budget).
SPIRE_HEX_RINGS = 38
SHARP_CLIFF_DEG = 37.0
SHARP_TALUS_DEG = 50.0


# ---------------------------------------------------------------------------
# Cleaved Karst Spire, Terrace & Chasm Sculpting Primitives
# ---------------------------------------------------------------------------


def _cleaved_karst_spire(
    px: np.ndarray,
    py: np.ndarray,
    cx: float,
    cy: float,
    height: float,
    rx: float,
    ry: float,
    angle: float = 0.0,
    wall_pow: float = 1.78,
    dome_round: float = 0.075,
    n_planes: int = 5,
    plane_blend: float = 0.66,
    plane_phase: float = 0.0,
    plane_k: float = 0.095,
    bevel_tilt: tuple[float, float] = (0.0, 0.0),
    talus_height: float = 0.44,
    talus_scale: float = 2.02,
) -> np.ndarray:
    """Monumental cleaved-plane tropical karst monolith (Guilin / Krabi tower karst).

    Blends an asymmetric polygonal karst cross-section (`n_planes` limestone
    fracture planes fused with crisp smooth-max `plane_k`) with a steep, slightly
    bevel-tilted chiseled crest and a broad sweeping concave rainforest talus
    apron — eliminating soft bowling-pin or symmetrical shark-fin cones.
    """
    ca, sa = math.cos(angle), math.sin(angle)
    dx = px - cx
    dy = py - cy
    lx = (dx * ca + dy * sa) / rx
    ly = (-dx * sa + dy * ca) / ry

    r_radial = np.hypot(lx, ly)

    # Asymmetric vertical limestone cleavage planes (bold polygonal karst cross-section)
    r_poly = np.zeros_like(r_radial)
    for k in range(n_planes):
        ang_k = plane_phase + (2.0 * math.pi * k) / n_planes + 0.19 * math.sin(k * 2.3 + plane_phase)
        weight_k = 0.88 + 0.22 * math.cos(k * 1.9 + plane_phase * 0.7)
        proj = (lx * math.cos(ang_k) + ly * math.sin(ang_k)) * weight_k
        r_poly = smax_np(r_poly, np.maximum(0.0, proj), plane_k)

    r_eff = (1.0 - plane_blend) * r_radial + plane_blend * r_poly

    # Crisp chiseled karst spire taper (tight dome_round prevents rubbery eggs)
    r_domed = np.sqrt(r_eff * r_eff + dome_round * dome_round) - dome_round
    r_domed = np.maximum(0.0, r_domed)
    tower = height * np.exp(-0.98 * (r_domed ** wall_pow))

    # Asymmetric weathered chisel slant across the upper crown crest
    tx, ty = bevel_tilt
    if tx != 0.0 or ty != 0.0:
        slant = 1.0 + (tx * lx + ty * ly) * np.exp(-1.65 * (lx * lx + ly * ly))
        tower = tower * np.clip(slant, 0.82, 1.14)

    # Broad sweeping concave rainforest-clad talus skirt (eliminates flat brim)
    r_talus = r_eff / talus_scale
    talus = (height * talus_height) * np.exp(-1.14 * (r_talus ** 1.16))

    return smax_np(tower, talus, height * 0.082)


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
    crest_soft: float = 3.6,
    power: float = 1.14,
    height_exp: float = 1.24,
) -> np.ndarray:
    """Crisp cleaved karst buttress ridge sweeping from tower shoulders all the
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
    w = width_a + (width_b - width_a) * (t ** 0.80)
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
    along_env = np.sin(np.clip(t, 0.0, 1.0) * math.pi) ** 0.58
    return np.exp(-(((signed - bow) / w) ** 2)) * along_env


def _apply_stepped_karst_shelves(
    z: np.ndarray,
    x: np.ndarray,
    y: np.ndarray,
    benches: list[tuple[float, float, float]],
    mask: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Carve broken stepped horizontal mossy karst bedding shelves into the
    cliff field and return `(new_z, shelf_top_mask [0..1], under_shelf_mask [0..1])`.

    Tilts bedding slightly (`+0.055*x - 0.040*y`) and relies on an organic
    low-frequency `mask` so shelves wrap asymmetrically around individual spires
    and terminate cleanly against vertical arêtes & chasms — never wedding-cake rings.
    """
    z_out = z.copy()
    shelf_top = np.zeros_like(z)
    under_shelf = np.zeros_like(z)
    bed_tilt = 0.055 * x - 0.040 * y
    for bz, half_band, strength in benches:
        d = ((z_out + bed_tilt) - bz) / half_band
        bell = np.exp(-(d * d))
        # Staircase inflection: flattens the ledge top and steepens the cliff riser below
        step_delta = -strength * half_band * np.tanh(d * 1.28) * bell * mask
        z_out = z_out + step_delta
        # Top of the mossy terrace sits around d in [-0.30 .. +0.72]
        top_bell = np.exp(-(((d - 0.16) / 0.66) ** 2))
        shelf_top = np.maximum(shelf_top, top_bell * mask)
        # Shadowed overhang/riser lip immediately beneath the mossy shelf
        lip_bell = np.exp(-(((d + 0.88) / 0.54) ** 2))
        under_shelf = np.maximum(under_shelf, lip_bell * mask)
    return z_out, np.clip(shelf_top, 0.0, 1.0), np.clip(under_shelf, 0.0, 1.0)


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


# ---------------------------------------------------------------------------
# Band-Free Continuous UVs & High-Contrast Travel-Poster `COLOR_0`
# ---------------------------------------------------------------------------


def paint_karst_spire(
    obj: bpy.types.Object,
    curv: np.ndarray,
    cleft: np.ndarray,
    shelf_top: np.ndarray,
    under_shelf: np.ndarray,
    facet_plate: np.ndarray,
    canopy_bias: np.ndarray,
    cliff_bias: np.ndarray,
    peak_z: float,
    seed: float = 883.0,
) -> None:
    """Paint band-free continuous UVs and bold travel-poster linear `COLOR_0`.

    `stone_karst_mossy.png` holds its brightest weathered stone grain in
    V=[0.04..0.34] and its lushest green moss grain in V=[0.74..0.96]. Keying V
    smoothly to `canopy_mask` plus oblique mineral drift yields zero horizontal
    zebra stripes while maximizing chromatic separation between sunlit warm
    cream-limestone walls, emerald-olive mossy shelves, and deep blue-jade clefts.

    Linear `COLOR_0` (>= 0.28 per channel) creates strong, 360° yaw-invariant
    travel-poster value & temperature contrast that survives Godot aerial fog
    at 2.15–3.15× horizon scale regardless of instance rotation:
    - Exposed cleaved limestone plates & convex vertical arêtes: warm cream-
      limestone (`[1.00, 0.90, 0.74]` linear)
    - Deep chasms, concave dissolution flutes, recessed plates & shelf undersides:
      cool humid blue-jade shadow (`#254A54` / `#447574`)
    - Stepped horizontal jungle ledges, shoulder caps & crowns: sunlit emerald-
      olive tropical canopy (`#6BA346` / `#3B7A47`)
    - Concave valley talus apron: deep rainforest floor (`#2F5934` / `#24543D`)
    """
    mesh = obj.data
    coords = np.array([tuple(v.co) for v in mesh.vertices], dtype=np.float64)
    vnorms = np.array([tuple(v.normal) for v in mesh.vertices], dtype=np.float64)
    vx, vy, vz = coords[:, 0], coords[:, 1], coords[:, 2]
    nx, ny, nz = vnorms[:, 0], vnorms[:, 1], vnorms[:, 2]

    # Low-frequency macro drift & vertical rain-dissolution mineral streaks
    macro_drift = fbm3_np(vx * 0.0085, vy * 0.0085, vz * 0.0080, seed + 17.1) - 0.5
    vert_streaks = fbm3_np(vx * 0.026, vy * 0.026, vz * 0.0038, seed + 53.9) - 0.5

    alt_t = sstep_np(0.0, peak_z * 0.94, vz)
    # Upward-facing horizontal shelves & crowns vs sheer cleaved limestone walls
    flat_shelf = sstep_np(0.42, 0.74, nz)
    gentle_slope = sstep_np(0.28, 0.62, nz)
    steep_wall = 1.0 - sstep_np(0.24, 0.50, nz)

    # Negative curvature = convex vertical limestone arête/rib; positive = concave flute/chasm
    arete_crest = sstep_np(-0.14, -2.0, curv)
    flute_concave = sstep_np(0.20, 2.4, curv)

    # Bold, unmistakable tropical moss & canopy draping:
    # 1. Lush crown canopy caps perched across every spire & bastion summit
    # 2. Stepped mid-wall horizontal mossy jungle shelves (`shelf_top` + `flat_shelf`)
    # 3. Concave valley rainforest apron climbing organically up shaded gullies
    #    and pulling back on protruding convex limestone buttresses
    crown_cap = sstep_np(0.28, 0.62, nz) * sstep_np(195.0, 355.0, vz)
    terrace_moss = np.clip(0.96 * flat_shelf * sstep_np(52.0, 115.0, vz) + 0.88 * shelf_top * gentle_slope, 0.0, 1.0)
    gully_climb = 1.0 - sstep_np(50.0, 190.0, vz - 62.0 * flute_concave + 54.0 * arete_crest - 42.0 * macro_drift)
    foothill_jungle = sstep_np(0.18, 0.58, nz) * gully_climb
    cleft_vines = cleft * sstep_np(28.0, 185.0, vz) * (1.0 - sstep_np(235.0, 350.0, vz)) * 0.34

    canopy_raw = (
        0.96 * crown_cap
        + 0.98 * terrace_moss
        + 0.88 * foothill_jungle
        + cleft_vines
        + 0.24 * canopy_bias
        + 0.18 * macro_drift
        - 0.78 * steep_wall
        - 0.36 * cliff_bias
        - 0.48 * under_shelf * steep_wall
    )
    canopy_mask = np.clip(sstep_np(0.18, 0.78, canopy_raw), 0.0, 1.0)
    skirt_blend = sstep_np(8.0, -45.0, vz)
    canopy_mask = canopy_mask * (1.0 - 0.38 * skirt_blend)

    # Continuous band-free UVs:
    # Oblique U/V eliminates vertical or horizontal tiling bands; V steers cleanly
    # between weathered stone [0.06..0.32] and lush mossy grain [0.74..0.95].
    u_coord = (vx * 0.76 + vy * 0.65 + vz * 0.16) / 148.0 + 0.12 * macro_drift
    v_stone = np.clip(0.17 + 0.11 * vert_streaks + 0.06 * macro_drift, 0.06, 0.32)
    v_moss = np.clip(0.84 + 0.09 * macro_drift + 0.05 * alt_t, 0.74, 0.95)
    v_coord = v_stone * (1.0 - canopy_mask) + v_moss * canopy_mask

    loop_vids = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    uv = np.column_stack((u_coord, v_coord))
    for existing_uv in list(mesh.uv_layers):
        mesh.uv_layers.remove(existing_uv)
    uv_layer = mesh.uv_layers.new(name="UVMap")
    uv_layer.data.foreach_set("uv", uv[loop_vids].astype(np.float32).ravel())

    # 360° yaw-invariant travel-poster linear COLOR_0 calibrated to `stone_karst_mossy.png`:
    # Geometry + 37° EdgeSplit carry real-time directional sun-vs-shadow from any
    # horizon rotation; COLOR_0 amplifies cleaved rock plates, protruding arêtes,
    # deep blue-jade chasms/flutes, and bright mossy shelves so contrast holds
    # boldly at 0°, 90°, 180°, and 270° under aerial fog!
    up_catch = sstep_np(0.02, 0.68, nz)
    subtle_rake = sstep_np(-0.65, 0.85, 0.32 * nx + 0.24 * ny + 0.65 * nz)
    plate_pop = sstep_np(-0.35, 0.45, facet_plate)

    # 1. Weathered karst limestone cliffs:
    #    Deep cool blue-jade in clefts/flutes/undersides -> weathered karst stone ->
    #    luminous warm sunlit cream-limestone on protruding cleaved plates & arêtes!
    c_karst_shadow = np.array([0.28, 0.47, 0.80], dtype=np.float64)
    c_karst_mid = np.array([0.74, 0.76, 0.78], dtype=np.float64)
    c_karst_lit = np.array([1.00, 0.90, 0.74], dtype=np.float64)

    karst_t = np.clip(
        0.34
        + 0.34 * arete_crest
        + 0.30 * plate_pop
        + 0.22 * alt_t
        + 0.14 * subtle_rake
        + 0.14 * vert_streaks
        - 0.54 * cleft
        - 0.36 * flute_concave
        - 0.32 * under_shelf * steep_wall,
        0.0,
        1.0,
    )
    kt1 = np.clip(karst_t * 2.0, 0.0, 1.0)[:, None]
    kt2 = np.clip((karst_t - 0.5) * 2.0, 0.0, 1.0)[:, None]
    stone_col = c_karst_shadow * (1.0 - kt1) + c_karst_mid * kt1
    stone_col = stone_col * (1.0 - kt2) + c_karst_lit * kt2

    # 2. Lush tropical rainforest canopy caps, stepped mossy shelves & talus apron:
    #    Deep cool jade-emerald valley base -> vivid emerald ledges -> warm sunlit
    #    olive-emerald crowns & terrace tops (#6BA346 under daylight)!
    c_canopy_base = np.array([0.28, 0.58, 0.46], dtype=np.float64)
    c_canopy_mid = np.array([0.38, 0.86, 0.38], dtype=np.float64)
    c_canopy_sun = np.array([0.74, 1.00, 0.29], dtype=np.float64)

    canopy_t = np.clip(
        0.20
        + 0.42 * alt_t
        + 0.24 * up_catch
        + 0.26 * flat_shelf
        + 0.18 * shelf_top
        + 0.10 * macro_drift
        - 0.34 * cleft
        - 0.18 * flute_concave,
        0.0,
        1.0,
    )
    ct1 = np.clip(canopy_t * 2.0, 0.0, 1.0)[:, None]
    ct2 = np.clip((canopy_t - 0.5) * 2.0, 0.0, 1.0)[:, None]
    veg_col = c_canopy_base * (1.0 - ct1) + c_canopy_mid * ct1
    veg_col = veg_col * (1.0 - ct2) + c_canopy_sun * ct2

    col_lin = stone_col * (1.0 - canopy_mask[:, None]) + veg_col * canopy_mask[:, None]

    # Cool blue-jade humid shadow tint inside deep chasms, concave flutes & shelf undersides
    shadow_t = np.clip(
        0.68 * cleft
        + 0.46 * flute_concave
        + 0.42 * under_shelf * steep_wall
        + 0.18 * (1.0 - alt_t),
        0.0,
        1.0,
    )
    col_lin[:, 0] *= 1.0 - 0.24 * shadow_t
    col_lin[:, 1] *= 1.0 - 0.05 * shadow_t
    col_lin[:, 2] *= 1.0 + 0.18 * shadow_t

    # Calibrated AO floor (keeps every vertex strictly >= 0.28 linear & >= 0.18 sRGB luma)
    ao_mult = (
        0.94
        + 0.10 * nz
        + 0.09 * arete_crest
        - 0.18 * cleft
        - 0.12 * flute_concave
        - 0.12 * under_shelf * steep_wall
        + 0.05 * macro_drift
    )
    ao_mult *= 0.84 + 0.16 * sstep_np(SKIRT_Z, 75.0, vz)
    col_lin = col_lin * np.clip(ao_mult, 0.72, 1.14)[:, None]
    col_lin = np.clip(col_lin, 0.28, 1.00)

    for existing in list(mesh.color_attributes):
        mesh.color_attributes.remove(existing)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0

    rgba = np.ones((len(mesh.loops), 4), dtype=np.float32)
    rgba[:, :3] = col_lin[loop_vids].astype(np.float32)
    layer.data.foreach_set("color", rgba.ravel())


# ---------------------------------------------------------------------------
# Hero Jungle Karst Spire Massif Builder (`pp_massif_jungle_spire`)
# ---------------------------------------------------------------------------


def build_karst_spire_massif(mat: bpy.types.Material) -> bpy.types.Object:
    """Build `pp_massif_jungle_spire`: monumental asymmetric cleaved-plane
    tropical karst spire massif (~630 m span x ~530 m deep, +458 m chiseled
    twin-crested hero karst spire + stepped mossy jungle-terrace bastions +
    slender leaning east companion spire across a deep shadowed chasm, -80 m
    flared buried skirt, 10,260 tris, selective 37° `EDGE_SPLIT` cliff arêtes).
    """
    ux, uy, ur, disk_faces, outer_ids = _build_hex_disk_topology(SPIRE_HEX_RINGS)
    ang = np.arctan2(uy, ux)

    # Concentrate vertex density across the central karst monoliths, vertical
    # cliff flutes, and stepped mossy ledges while outer talus sweeps to Z=0.
    ur_warp = ur * (0.82 + 0.18 * (ur ** 1.65))
    scale_warp = np.where(ur > 1e-6, ur_warp / np.maximum(ur, 1e-6), 0.82)
    wx = ux * scale_warp
    wy = uy * scale_warp

    # Organic asymmetric massif footprint (~635 m wide x ~525 m deep)
    plan_mod = (
        1.0
        + 0.080 * np.cos(3.0 * (ang - 0.28))
        + 0.055 * np.cos(2.0 * (ang + 0.16))
        + 0.032 * np.sin(5.0 * ang - 0.55)
    )
    x = wx * 282.0 * plan_mod
    y = wy * 244.0 * plan_mod

    # 1. Iconic Asymmetric Guilin / Krabi Triple-Spire Karst Ensemble (ZERO smooth cones!)
    #    - Hero Karst Monolith (-52, +14): +458 m — soaring, cleaved 5-plane
    #      chiseled limestone tower with crisp canted crest (NOT a smooth thumb!)
    #    - Hero West Twin Crag (-126, +26): +354 m — bold secondary jagged spire
    #      separated by a crisp upper karst notch so the hero reads as an iconic
    #      stepped twin-crest Guilin monolith!
    #    - West Stepped Mossy Bastion (-184, -18): +258 m — broad terraced karst
    #      shoulder catching lush emerald jungle shelves
    #    - East Slender Leaning Companion Spire (+126, +20): +384 m — steeper,
    #      narrower cleaved karst pinnacle across a razor-clean ~165 m deep chasm!
    #    - East Outer Stepped Crag (+180, -14): +246 m
    #    - Rear Counterweight Spires (+76, -110) & (-126, -102): aligned behind
    #      the main towers so the central X=+42 chasm stays open sky from 360°!
    t_hero = _cleaved_karst_spire(
        x, y, -52.0, 14.0, height=458.0, rx=84.0, ry=76.0,
        angle=-0.22, wall_pow=1.84, dome_round=0.062,
        n_planes=5, plane_blend=0.72, plane_phase=0.46, plane_k=0.085,
        bevel_tilt=(0.20, 0.08), talus_height=0.38, talus_scale=1.74,
    )
    t_hero_crag = _cleaved_karst_spire(
        x, y, -126.0, 26.0, height=354.0, rx=52.0, ry=48.0,
        angle=0.22, wall_pow=1.88, dome_round=0.065,
        n_planes=5, plane_blend=0.70, plane_phase=1.24, plane_k=0.090,
        bevel_tilt=(-0.20, 0.06), talus_height=0.40, talus_scale=1.68,
    )
    t_west_sh = _cleaved_karst_spire(
        x, y, -184.0, -18.0, height=258.0, rx=72.0, ry=64.0,
        angle=0.32, wall_pow=1.74, dome_round=0.175,
        n_planes=5, plane_blend=0.62, plane_phase=1.48, plane_k=0.095,
        bevel_tilt=(-0.12, 0.04), talus_height=0.46, talus_scale=1.88,
    )
    t_east_spire = _cleaved_karst_spire(
        x, y, 126.0, 20.0, height=384.0, rx=60.0, ry=54.0,
        angle=-0.36, wall_pow=1.92, dome_round=0.060,
        n_planes=5, plane_blend=0.72, plane_phase=2.52, plane_k=0.084,
        bevel_tilt=(0.22, -0.06), talus_height=0.38, talus_scale=1.72,
    )
    t_east_crag = _cleaved_karst_spire(
        x, y, 180.0, -14.0, height=246.0, rx=56.0, ry=50.0,
        angle=0.24, wall_pow=1.78, dome_round=0.155,
        n_planes=4, plane_blend=0.64, plane_phase=0.72, plane_k=0.095,
        bevel_tilt=(0.14, 0.04), talus_height=0.46, talus_scale=1.84,
    )
    t_rear_e = _cleaved_karst_spire(
        x, y, 76.0, -110.0, height=296.0, rx=64.0, ry=58.0,
        angle=0.22, wall_pow=1.80, dome_round=0.082,
        n_planes=5, plane_blend=0.66, plane_phase=0.92, plane_k=0.092,
        bevel_tilt=(0.16, -0.12), talus_height=0.44, talus_scale=1.82,
    )
    t_rear_w = _cleaved_karst_spire(
        x, y, -126.0, -102.0, height=254.0, rx=64.0, ry=56.0,
        angle=-0.20, wall_pow=1.74, dome_round=0.125,
        n_planes=4, plane_blend=0.62, plane_phase=1.96, plane_k=0.098,
        bevel_tilt=(-0.14, -0.10), talus_height=0.46, talus_scale=1.84,
    )
    t_fore_w = _cleaved_karst_spire(
        x, y, -124.0, 108.0, height=204.0, rx=60.0, ry=54.0,
        angle=-0.44, wall_pow=1.72, dome_round=0.150,
        n_planes=4, plane_blend=0.60, plane_phase=2.18, plane_k=0.098,
        bevel_tilt=(-0.12, 0.10), talus_height=0.48, talus_scale=1.84,
    )
    t_fore_e = _cleaved_karst_spire(
        x, y, 152.0, 86.0, height=192.0, rx=56.0, ry=50.0,
        angle=0.34, wall_pow=1.74, dome_round=0.145,
        n_planes=4, plane_blend=0.58, plane_phase=0.58, plane_k=0.098,
        bevel_tilt=(0.12, 0.08), talus_height=0.48, talus_scale=1.82,
    )

    # 2. Bold radiating cleaved karst buttress spurs anchoring all 360° flanks
    #    (kept clear of the central X=+42 chasm so the sky notch cuts deeply!)
    buttresses = [
        _karst_buttress_fin(x, y, -52.0, 14.0, 396.0, -34.0, 232.0, 0.0, 28.0, 84.0, curve_bow=-14.0, crest_soft=3.2, power=1.12, height_exp=1.26),
        _karst_buttress_fin(x, y, -52.0, 14.0, 376.0, -64.0, -230.0, 0.0, 30.0, 86.0, curve_bow=14.0, crest_soft=3.6, power=1.14, height_exp=1.26),
        _karst_buttress_fin(x, y, -184.0, -18.0, 248.0, -278.0, -26.0, 0.0, 34.0, 86.0, curve_bow=14.0, crest_soft=3.8, power=1.14, height_exp=1.18),
        _karst_buttress_fin(x, y, -124.0, 108.0, 196.0, -220.0, 184.0, 0.0, 30.0, 82.0, curve_bow=-12.0, crest_soft=4.0, power=1.16, height_exp=1.16),
        _karst_buttress_fin(x, y, -126.0, -102.0, 240.0, -216.0, -182.0, 0.0, 32.0, 84.0, curve_bow=12.0, crest_soft=4.0, power=1.16, height_exp=1.16),
        _karst_buttress_fin(x, y, 126.0, 20.0, 348.0, 272.0, 36.0, 0.0, 28.0, 82.0, curve_bow=-14.0, crest_soft=3.4, power=1.12, height_exp=1.24),
        _karst_buttress_fin(x, y, 152.0, 86.0, 184.0, 214.0, 180.0, 0.0, 28.0, 80.0, curve_bow=12.0, crest_soft=4.0, power=1.16, height_exp=1.16),
        _karst_buttress_fin(x, y, 76.0, -110.0, 274.0, 174.0, -204.0, 0.0, 30.0, 84.0, curve_bow=-12.0, crest_soft=3.8, power=1.14, height_exp=1.18),
        _karst_buttress_fin(x, y, -126.0, 26.0, 324.0, -238.0, 96.0, 0.0, 26.0, 74.0, curve_bow=-10.0, crest_soft=3.5, power=1.14, height_exp=1.26),
    ]

    # Tight C1 smooth-max between spires preserves deep karst notches & saddles!
    z = smax_np(t_hero, t_hero_crag, 12.0)
    z = smax_np(z, t_east_spire, 12.0)
    z = smax_np(z, t_west_sh, 16.0)
    z = smax_np(z, t_east_crag, 15.0)
    z = smax_np(z, t_rear_e, 16.0)
    z = smax_np(z, t_rear_w, 16.0)
    z = smax_np(z, t_fore_w, 16.0)
    z = smax_np(z, t_fore_e, 16.0)
    for rib in buttresses:
        z = smax_np(z, rib, 15.0)

    # 3. Dramatic vertical karst dissolution chasms carving razor-clean sky notches
    #    between the hero spire, hero west twin crag & east companion spire!
    cleft_main_saddle = np.exp(-(((x - 42.0) / 30.0) ** 2)) * np.exp(-(((y - 8.0) / 170.0) ** 2))
    cleft_west_notch = np.exp(-(((x + 92.0) / 19.0) ** 2)) * np.exp(-(((y - 20.0) / 110.0) ** 2))
    clefts = [
        # Primary deep chasm between Hero (-52, +14) and East Spire (+126, +20)
        _carve_karst_cleft(x, y, 42.0, 14.0, 68.0, 218.0, 22.0, 36.0, curve_bow=-10.0),
        _carve_karst_cleft(x, y, 40.0, 4.0, 108.0, -182.0, 22.0, 38.0, curve_bow=12.0),
        # Upper notch separating Hero (-52, +14) and Hero West Crag (-126, +26)
        _carve_karst_cleft(x, y, -92.0, 22.0, -110.0, 192.0, 15.0, 28.0, curve_bow=8.0),
        # Secondary cleft separating Hero/Crag from West Stepped Bastion
        _carve_karst_cleft(x, y, -154.0, 8.0, -176.0, 194.0, 18.0, 32.0, curve_bow=10.0),
        _carve_karst_cleft(x, y, -114.0, -34.0, -154.0, -204.0, 18.0, 34.0, curve_bow=-12.0),
        # East rear chute
        _carve_karst_cleft(x, y, 128.0, -36.0, 214.0, -138.0, 16.0, 30.0, curve_bow=-10.0),
    ]
    cleft_mask = np.clip(np.maximum.reduce([cleft_main_saddle, cleft_west_notch * 0.88] + clefts), 0.0, 1.0)
    z = z - 115.0 * cleft_main_saddle * sstep_np(42.0, 150.0, z)
    z = z - 66.0 * cleft_west_notch * sstep_np(60.0, 180.0, z)
    z = z - 48.0 * np.maximum.reduce(clefts) * sstep_np(22.0, 115.0, z) * (1.0 - sstep_np(360.0, 452.0, z))

    # 4. Dual-Center Vertical Limestone Dissolution Flutes + Lateral & Vertical
    #    Power-Voronoi Cleavage Planes (gives genuine chiseled vertical walls!)
    bearing_h = np.arctan2(y - 14.0, x + 52.0)
    bearing_e = np.arctan2(y - 20.0, x - 126.0)
    d_hero = np.hypot(x + 52.0, y - 14.0)
    d_east = np.hypot(x - 126.0, y - 20.0)
    w_hero = np.exp(-((d_hero / 170.0) ** 2))
    w_east = np.exp(-((d_east / 135.0) ** 2))
    w_sum = np.maximum(w_hero + w_east, 1e-4)
    w_h_norm = w_hero / w_sum
    w_e_norm = w_east / w_sum

    wall_env = sstep_np(24.0, 96.0, z) * (1.0 - sstep_np(0.86, 1.0, ur))
    wall_env *= (1.0 - 0.65 * cleft_mask)

    flutes_h = np.zeros_like(z)
    for angle_f, sweep_f, width_f, h_f in (
        (-2.88, 0.05, 0.17, 28.0), (-2.26, -0.05, 0.18, 34.0),
        (-1.60, 0.04, 0.17, 30.0), (-0.96, -0.05, 0.18, 34.0),
        (-0.30, 0.05, 0.17, 30.0), (0.34, -0.05, 0.18, 36.0),
        (0.96, 0.04, 0.17, 32.0), (1.58, -0.05, 0.18, 38.0),
        (2.22, 0.05, 0.18, 34.0), (2.80, -0.04, 0.17, 28.0),
    ):
        flutes_h += h_f * alpine._angular_arete_np(bearing_h, angle_f + sweep_f * ur, width_f, sharpness=0.017)

    flutes_e = np.zeros_like(z)
    for angle_f, sweep_f, width_f, h_f in (
        (-2.65, 0.05, 0.21, 24.0), (-1.85, -0.05, 0.22, 28.0),
        (-1.05, 0.05, 0.20, 26.0), (-0.20, -0.05, 0.22, 30.0),
        (0.62, 0.05, 0.21, 28.0), (1.45, -0.05, 0.22, 32.0),
        (2.28, 0.05, 0.21, 26.0),
    ):
        flutes_e += h_f * alpine._angular_arete_np(bearing_e, angle_f + sweep_f * ur, width_f, sharpness=0.018)

    karst_flutes = w_h_norm * flutes_h + w_e_norm * flutes_e

    # Dual-scale tall vertical/diagonal Power-Voronoi limestone cliff plates
    v_pri = alpine._power_voronoi_planes_np(
        x, y, z, cell_size=62.0, z_stretch=0.26, shear_x=0.14, shear_y=-0.10, weight_amp=0.21, salt=887.3
    )
    v_sec = alpine._power_voronoi_planes_np(
        x, y, z, cell_size=34.0, z_stretch=0.30, shear_x=-0.10, shear_y=0.12, weight_amp=0.16, salt=941.9
    )
    macro_swell = (fbm3_np(x * 0.0082, y * 0.0082, z * 0.0062, 891.7) - 0.5) * 16.0

    # Lateral (XY) planar rock cleavage pushes sheer 75-85° cliff walls into
    # crisp chiseled vertical limestone facets & bold travel-poster arêtes!
    r_xy = np.hypot(x, y)
    inv_r = 1.0 / np.maximum(r_xy, 1e-3)
    cleave_env = sstep_np(16.0, 88.0, z) * (1.0 - sstep_np(0.86, 1.0, ur)) * (1.0 - 0.68 * cleft_main_saddle)
    lat_disp = (14.5 * v_pri + 5.8 * v_sec + 0.22 * (karst_flutes - 13.0)) * cleave_env
    x = x + (x * inv_r) * lat_disp
    y = y + (y * inv_r) * lat_disp

    z = z + wall_env * (0.76 * (karst_flutes - 13.0) + 20.0 * v_pri + 7.2 * v_sec)
    z = z + macro_swell * sstep_np(16.0, 115.0, z)

    # 5. Bold Broken Stepped Horizontal Mossy Jungle Ledges / Karst Bedding Shelves
    #    Modulated by organic fBM (`shelf_break`) so ledges wrap 40-70% of tower
    #    flanks and end sharply at vertical cliff arêtes (ZERO zebra rings!).
    shelf_break = sstep_np(0.20, 0.64, fbm3_np(x * 0.0085, y * 0.0085, z * 0.0065, 613.7))
    terrace_mask = sstep_np(0.08, 0.84, ur) * (1.0 - 0.75 * cleft_mask) * shelf_break
    z, shelf_top_mask, under_shelf_mask = _apply_stepped_karst_shelves(
        z,
        x,
        y,
        benches=[
            (102.0, 19.0, 0.56),
            (188.0, 22.0, 0.62),
            (274.0, 21.0, 0.60),
            (356.0, 18.0, 0.52),
        ],
        mask=terrace_mask,
    )

    # Sweeping concave valley grounding down to exact Z = 0.0 at perimeter (ur = 1.0)
    ground_env = _outer_concave_ground(ur, start_u=0.44, power=1.50)
    z = np.maximum(0.0, z * ground_env)
    z[ur >= 0.999] = 0.0

    # Expressive organic karst monolith lean: Hero leans slightly west/valley (+Y),
    # East Companion Spire leans slightly outward east (+X) for iconic asymmetry!
    spire_lean = sstep_np(195.0, 452.0, z)
    east_mask = sstep_np(20.0, 95.0, x)
    x = x - 10.5 * spire_lean * (1.0 - east_mask) + 9.5 * spire_lean * east_mask
    y = y + 7.5 * spire_lean

    z_max = float(np.max(z))
    if z_max > 1.0:
        z *= PEAK_Z_TARGET / z_max

    # Painting biases: crown jungle caps on high crests & stepped terraces + lush
    # lower valley talus; exposed cleaved limestone on steep fluted walls
    canopy_bias = np.clip(
        0.62 * sstep_np(295.0, 444.0, z)
        + 0.46 * shelf_top_mask
        + 0.48 * (1.0 - sstep_np(32.0, 150.0, z)) * (1.0 - 0.45 * cleft_mask),
        0.0,
        1.0,
    )
    cliff_bias = np.clip(
        0.74 * sstep_np(64.0, 320.0, z) * (1.0 - sstep_np(395.0, 456.0, z))
        + 0.52 * wall_env * sstep_np(13.0, 28.0, karst_flutes),
        0.0,
        1.0,
    )

    # Assemble 100% closed watertight manifold BMesh with 3-ring -80 m buried skirt
    bm = bmesh.new()
    v_cleft = bm.verts.layers.float.new("cleft")
    v_shelf = bm.verts.layers.float.new("shelf")
    v_under = bm.verts.layers.float.new("under_shelf")
    v_plate = bm.verts.layers.float.new("facet_plate")
    v_cbias = bm.verts.layers.float.new("cbias")
    v_rbias = bm.verts.layers.float.new("rbias")
    v_is_skirt = bm.verts.layers.int.new("is_skirt")

    disk_verts = []
    for i in range(len(x)):
        v = bm.verts.new(Vector((float(x[i]), float(y[i]), float(z[i]))))
        v[v_cleft] = float(cleft_mask[i])
        v[v_shelf] = float(shelf_top_mask[i])
        v[v_under] = float(under_shelf_mask[i])
        v[v_plate] = float(v_pri[i])
        v[v_cbias] = float(canopy_bias[i])
        v[v_rbias] = float(cliff_bias[i])
        v[v_is_skirt] = 1 if ur[i] >= 0.999 else 0
        disk_verts.append(v)

    for i0, i1, i2 in disk_faces:
        f = bm.faces.new((disk_verts[i0], disk_verts[i1], disk_verts[i2]))
        f.smooth = True

    # Three flared buried bedrock skirt rings descending smoothly from Z = 0 to Z = -80.0 m
    perim = [disk_verts[idx] for idx in outer_ids]
    n_p = len(perim)
    cx = sum(v.co.x for v in perim) / n_p
    cy = sum(v.co.y for v in perim) / n_p

    skirt_spec = [
        (1.030, -22.0),
        (1.064, -50.0),
        (1.102, SKIRT_Z),
    ]
    skirt_rings: list[list[bmesh.types.BMVert]] = [perim]
    for scale_xy, sz in skirt_spec:
        ring = []
        for pv in perim:
            dx = pv.co.x - cx
            dy = pv.co.y - cy
            v = bm.verts.new(Vector((cx + dx * scale_xy, cy + dy * scale_xy, sz)))
            v[v_cleft] = 0.22
            v[v_shelf] = 0.0
            v[v_under] = 0.0
            v[v_plate] = 0.0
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
    v_bot[v_shelf] = 0.0
    v_bot[v_under] = 0.0
    v_bot[v_plate] = 0.0
    v_bot[v_cbias] = 0.0
    v_bot[v_rbias] = 0.0
    v_bot[v_is_skirt] = 2
    for k in range(n_p):
        kn = (k + 1) % n_p
        f = bm.faces.new((bot_ring[kn], bot_ring[k], v_bot))
        f.smooth = False

    # Very light gully & lower-talus Taubin polish — keeps upper cleaved cliff
    # planes, vertical flutes, and stepped ledge lips razor sharp!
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
            # Crisp upper cliffs & shelves (w ~ 0.06), smooth lower talus & deep gullies (w ~ 0.28)
            w = 0.06 + 0.14 * max(0.0, v[v_cleft]) + 0.10 * (1.0 - clamp(v.co.z / 135.0, 0.0, 1.0))
            deltas.append((avg - v.co) * (lam * w))
        for v, d in zip(verts, deltas):
            if d is not None:
                v.co += d
                if v.co.z < 0.0:
                    v.co.z = 0.0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()

    # Discrete vertex curvature for sunlit arête highlights vs concave flute shadow
    bm.verts.ensure_lookup_table()
    curv_vals = np.zeros(len(bm.verts), dtype=np.float64)
    cleft_vals = np.zeros(len(bm.verts), dtype=np.float64)
    shelf_vals = np.zeros(len(bm.verts), dtype=np.float64)
    under_vals = np.zeros(len(bm.verts), dtype=np.float64)
    plate_vals = np.zeros(len(bm.verts), dtype=np.float64)
    cbias_vals = np.zeros(len(bm.verts), dtype=np.float64)
    rbias_vals = np.zeros(len(bm.verts), dtype=np.float64)
    for i, v in enumerate(bm.verts):
        cleft_vals[i] = float(v[v_cleft])
        shelf_vals[i] = float(v[v_shelf])
        under_vals[i] = float(v[v_under])
        plate_vals[i] = float(v[v_plate])
        cbias_vals[i] = float(v[v_cbias])
        rbias_vals[i] = float(v[v_rbias])
        nbrs = [e.other_vert(v).co for e in v.link_edges]
        if nbrs and v[v_is_skirt] == 0:
            avg = sum(nbrs, Vector((0.0, 0.0, 0.0))) / len(nbrs)
            curv_vals[i] = float((avg - v.co).dot(v.normal))

    # Selective sharp creases:
    # - Cliff arêtes & stepped ledge lips above Z = 32 m crease cleanly at SHARP_CLIFF_DEG (37°)
    # - Broad concave rainforest talus apron below Z = 32 m stays velvety smooth (50° threshold)
    # - Flat -80 m bottom cap perimeter stays sharp
    sharp_cliff_rad = math.radians(SHARP_CLIFF_DEG)
    sharp_talus_rad = math.radians(SHARP_TALUS_DEG)
    sharp_edge_count = 0
    for e in bm.edges:
        has_flat = any(not f.smooth for f in e.link_faces)
        if has_flat:
            e.smooth = False
            sharp_edge_count += 1
            continue
        mid_z = 0.5 * (e.verts[0].co.z + e.verts[1].co.z)
        if mid_z <= 0.5:
            # Keep the Z=0 buried skirt transition completely smooth
            e.smooth = True
            continue
        t_talus = clamp((mid_z - 8.0) / 36.0, 0.0, 1.0)
        thresh = sharp_talus_rad * (1.0 - t_talus) + sharp_cliff_rad * t_talus
        is_sharp = e.calc_face_angle(0.0) >= thresh
        e.smooth = not is_sharp
        if is_sharp:
            sharp_edge_count += 1

    print(f"  {ASSET_ID}: marked {sharp_edge_count} selective sharp crease edges (cliff={SHARP_CLIFF_DEG:.0f} deg, talus={SHARP_TALUS_DEG:.0f} deg)")

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)

    # Paint continuous UVs & smooth linear COLOR_0 BEFORE selective EdgeSplit
    # so split cliff arêtes never exhibit per-triangle colour jitter!
    paint_karst_spire(
        obj,
        curv=curv_vals,
        cleft=cleft_vals,
        shelf_top=shelf_vals,
        under_shelf=under_vals,
        facet_plate=plate_vals,
        canopy_bias=cbias_vals,
        cliff_bias=rbias_vals,
        peak_z=PEAK_Z_TARGET,
        seed=883.0,
    )
    obj.data.update()

    # Apply EDGE_SPLIT strictly on our selective sharp geological arêtes & ledge lips
    es = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    es.use_edge_angle = False
    es.use_edge_sharp = True
    return obj


# ---------------------------------------------------------------------------
# glTF Export & Strict Automated Verification
# ---------------------------------------------------------------------------


def _check_closed_shells(pos: np.ndarray, indices: np.ndarray) -> tuple[int, int, list[float], float]:
    """Weld coincident split-edge vertices and verify watertight outward closed shell."""
    q = np.round(pos * 1000.0).astype(np.int64)
    _, inv = np.unique(q, axis=0, return_inverse=True)
    tri_u = inv[indices]
    n_u = int(inv.max()) + 1
    split_ratio = float(len(pos)) / float(max(n_u, 1))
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
    return len(shell_vols), inverted, shell_vols, split_ratio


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
    shells, inverted, _, split_ratio = _check_closed_shells(pos, indices)
    assert shells == 1 and inverted == 0, f"{ASSET_ID}: shells={shells} inverted={inverted}"
    assert split_ratio < 2.1, f"{ASSET_ID}: excessive vertex split ratio {split_ratio:.2f} (looks flat-shaded)"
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

    # Verify twin-spire silhouette separation in glTF space (+Y up, +X = Blender +X)
    hero_peak_y = float(pos[pos[:, 0] < -10.0, 1].max())
    east_peak_y = float(pos[pos[:, 0] > 70.0, 1].max())
    col_slices = [
        float(pos[(pos[:, 0] >= x0) & (pos[:, 0] < x0 + 12.0), 1].max())
        for x0 in range(12, 72, 6)
        if np.any((pos[:, 0] >= x0) & (pos[:, 0] < x0 + 12.0))
    ]
    chasm_col_y = min(col_slices) if col_slices else 0.0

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
    if not (7500 <= tris <= 12000):
        raise RuntimeError(f"{ASSET_ID}: tris={tris} outside target [7500..12000]")
    if luma_min < 0.18 or luma_max > 0.88:
        raise RuntimeError(f"{ASSET_ID}: effective sRGB luma [{luma_min:.3f}..{luma_max:.3f}] outside 0.18..0.88")
    if doc["images"][0]["uri"] != uri:
        raise RuntimeError(f"{ASSET_ID}: bad image uri {doc['images'][0]['uri']}")

    stats = {
        "id": ASSET_ID,
        "triangles": tris,
        "vertices": int(pos.shape[0]),
        "split_vertex_ratio": round(split_ratio, 3),
        "height_m": round(float(maxs[1] - mins[1]), 3),
        "above_ground_m": round(float(maxs[1]), 3),
        "buried_depth_m": round(float(mins[1]), 3),
        "hero_spire_m": round(hero_peak_y, 2),
        "east_spire_m": round(east_peak_y, 2),
        "chasm_col_m": round(chasm_col_y, 2),
        "chasm_drop_m": round(min(hero_peak_y, east_peak_y) - chasm_col_y, 2),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(float(v), 3) for v in mins],
        "aabb_max_m": [round(float(v), 3) for v in maxs],
        "aabb_size_m": size,
        "color0_linear": [round(c_min, 3), round(c_max, 3)],
        "srgb_luma": [round(luma_min, 3), round(luma_max, 3)],
        "closed_shells": shells,
        "inverted_closed_shells": inverted,
        "normals_ok": f"{outward_ok}/{outward_total}",
        "signed_vol_m3": round(signed_vol, 1),
        "texture_uri": doc["images"][0]["uri"],
    }
    print(
        f"  {ASSET_ID:24s} tris={tris:5d} verts={int(pos.shape[0]):5d} split={split_ratio:.2f}x "
        f"size={size} y=[{float(mins[1]):.1f}..{float(maxs[1]):.1f}] r={max_r:.1f}m "
        f"spires=({hero_peak_y:.1f}m / {east_peak_y:.1f}m, col={chasm_col_y:.1f}m) "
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
    scene.view_settings.exposure = -0.04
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
    bg.inputs["Strength"].default_value = 0.92
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.8
    sun.data.color = (1.0, 0.95, 0.82)
    sun.data.angle = math.radians(1.1)
    _aim_sun(sun, Vector((0.76, 0.38, 0.52)))

    bpy.ops.object.light_add(type="SUN")
    fill = bpy.context.active_object
    fill.name = "_prev_fill"
    fill.data.energy = 0.88
    fill.data.color = (0.48, 0.84, 0.84)
    _aim_sun(fill, Vector((-0.72, -0.35, 0.56)))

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
    Row 3: [Distant Karst Horizon Skyline] | [Cleaved Cliff & Mossy Shelf Close-up]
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
    _aim_sun(sun, Vector((-0.68, -0.46, 0.52)))
    _render_panel(
        scene,
        cam_loc=Vector((-220.0, -1200.0, 220.0)),
        target=Vector((0.0, 0.0, 180.0)),
        lens=36.0, rx=pw, ry=ph, out_path=tmp[2], samples=24,
    )
    _aim_sun(sun, Vector((0.76, 0.38, 0.52)))

    # Panel 3: Translucent Z=0 datum showing the full -80 m buried flared bedrock apron
    ground.data.materials[0] = datum_mat
    _render_panel(
        scene,
        cam_loc=Vector((280.0, 1280.0, 120.0)),
        target=Vector((-10.0, 0.0, 120.0)),
        lens=34.0, rx=pw, ry=ph, out_path=tmp[3], samples=22,
    )
    ground.data.materials[0] = valley_mat

    # Panel 4: Distant Karst Horizon Ring Skyline (layered 2.15–2.85× horizon scale under jade mist)
    clones = []
    ring_specs = [
        (-1360.0, -240.0, -10.0, 18.0, 1.35),
        (-360.0, -60.0, -8.0, -14.0, 1.28),
        (680.0, -180.0, -10.0, 164.0, 1.42),
        (-860.0, -980.0, -18.0, 198.0, 2.25),
        (260.0, -1060.0, -18.0, -20.0, 2.55),
        (1480.0, -880.0, -16.0, 26.0, 2.15),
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
        cam_loc=Vector((80.0, 3550.0, 240.0)),
        target=Vector((40.0, -320.0, 285.0)),
        lens=35.0, rx=pw, ry=ph, out_path=tmp[4], samples=22,
    )

    for c in clones:
        bpy.data.objects.remove(c, do_unlink=True)
    massif.hide_render = False

    # Panel 5: Close-up of cleaved limestone planes, vertical flutes, chasm & mossy shelves
    _render_panel(
        scene,
        cam_loc=Vector((145.0, 820.0, 275.0)),
        target=Vector((5.0, 16.0, 245.0)),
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
        # Simulated atmospheric tropical jade horizon haze on Panel 4 (#7CB0A2)
        if idx == 4:
            haze_col = np.array([0.486, 0.690, 0.635], dtype=np.float32)
            arr[:, :, :3] = arr[:, :, :3] * 0.68 + haze_col * 0.32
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
        print(f"Exporting karst spire massif ({ASSET_ID})...")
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
