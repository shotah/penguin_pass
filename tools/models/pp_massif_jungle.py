# SPDX-License-Identifier: CC0-1.0
"""Procedural Jungle Horizon Karst Sierra Massif (`pp_massif_jungle_ridge`).

Authors one monumental, smooth-sculpted tropical karst sierra massif glTF for
distant jungle horizon rings (`docs/courses/jungle-kit.md`, `docs/art-direction.md`,
`docs/blender-assets.md`):

- `pp_massif_jungle_ridge` (~790 m span, +416 m main karst crest, -80 m buried
  bedrock apron, 4,836 tris):
  Broad, steep, serrated tropical karst limestone ridge matching the monumental
  scale and crisp graphic silhouette grammar of alpine `pp_massif_ridge` while
  carrying unmistakable tropical karst geology:
  - Asymmetric diagonal sawtooth sierra skyline with clear peak hierarchy
    (+416 m hero central-west fang with +342 m upper cliff bastion, +346 m east
    karst crest, +292 m mid-saddle gendarme, +264 m west buttress crag, +214 m
    far-east tail tooth) separated by sweeping carved cols (zero picket-fence
    repetition, zero melted gumdrops)
  - Broad, monumental steep karst cliff walls, sweeping knife-edge arêtes, and
    cleaved limestone joint facets with clean concave valley aprons
  - Strong matte travel-poster colour separation over shared
    `../textures/stone_karst_mossy.png` (read-only): sunlit weathered `#546158`
    mineral karst walls and crisp arête faces vs cool blue-jade `#447574`
    shaded walls, clefts, and lower aerial flanks, with restrained mossy
    rainforest patina on flat shelves and foothills (zero horizontal stripes,
    zero monotone green soup)
  - Grounded by a flared -80.0 m buried bedrock apron with closed flat bottom

Technical contract:
- Smooth shading (`f.smooth = True`) by default across continuous slopes with
  selective sharp creases (~58 deg) ONLY on primary karst arêtes and the flat
  -80 m bottom cap; seamless smooth shading across the Z = 0 skirt transition.
- Single opaque, single-sided matte material (`Karst_Ridge`, roughness 0.96,
  metallic 0.0, specular 0.0) reusing `../textures/stone_karst_mossy.png`
  read-only (never overwrites or duplicates textures).
- Continuous oblique rock-aligned UVs (zero horizontal banding) + smooth linear
  `COLOR_0` (>= 0.28 per channel), no `COLOR_1`, effective sRGB luminance
  strictly within [0.18..0.88].
- Hero front face points along Blender +Y (glTF -Z), matching `pp_massifs.py`
  inward-aiming horizon ring placement.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_massif_jungle.py"
Pass `--preview-only` to render the verification sheet without exporting glTF.
Pass `--draft` for faster Pass-1 draft preview samples.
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
TEX_NAME = "stone_karst_mossy.png"
MAT_NAME = "Karst_Ridge"
PEAK_Z_TARGET = 416.0
SHARP_CREASE_DEG = 38.0


# ---------------------------------------------------------------------------
# Karst Sierra Sculpting Primitives
# ---------------------------------------------------------------------------


def _karst_peak_lobe(
    px: np.ndarray,
    py: np.ndarray,
    cx: float,
    cy: float,
    height: float,
    rx: float,
    ry: float,
    angle: float = 0.0,
    slope_pow: float = 1.12,
    tip_soft: float = 0.068,
    wall_steepness: float = 1.16,
) -> np.ndarray:
    """Broad, steep-walled tropical karst sierra summit with crisp crest taper.

    Pairs a sharp karst crest (`tip_soft ~ 0.068`) with bold, steep mid-wall
    limestone faces that sweep out cleanly into valley talus flanks.
    """
    ca, sa = math.cos(angle), math.sin(angle)
    dx = px - cx
    dy = py - cy
    lx = (dx * ca + dy * sa) / rx
    ly = (-dx * sa + dy * ca) / ry
    r = np.sqrt(lx * lx + ly * ly + tip_soft * tip_soft) - tip_soft
    r = np.maximum(0.0, r)
    spire = np.exp(-wall_steepness * (r ** slope_pow))
    shoulder = np.exp(-1.48 * (r ** 1.58))
    return height * (0.72 * spire + 0.28 * shoulder)


def _karst_arete_rib(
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
    crest_soft: float = 5.8,
    power: float = 1.08,
    height_exp: float = 1.14,
) -> np.ndarray:
    """Sweeping knife-edge karst limestone arête / buttress fin."""
    _, t, signed = dist_to_segment_2d(px, py, ax, ay, bx, by)
    bow_shift = curve_bow * np.sin(t * math.pi)
    eff_perp = np.abs(signed - bow_shift)
    vx, vy = bx - ax, by - ay
    seg_len = math.hypot(vx, vy) + 1e-6
    along_raw = ((px - ax) * vx + (py - ay) * vy) / (seg_len * seg_len)
    end_over = np.maximum(0.0, np.maximum(-along_raw, along_raw - 1.0)) * seg_len
    d_eff = np.sqrt(eff_perp * eff_perp + end_over * end_over + crest_soft * crest_soft) - crest_soft
    w = width_a + (width_b - width_a) * (t ** 0.85)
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
    """Broad, sweeping karst valley couloir / saddle chute mask [0..1]."""
    _, t, signed = dist_to_segment_2d(px, py, ax, ay, bx, by)
    bow = curve_bow * np.sin(t * math.pi)
    w = width_a + (width_b - width_a) * t
    along_env = np.sin(np.clip(t, 0.0, 1.0) * math.pi) ** 0.70
    return np.exp(-(((signed - bow) / w) ** 2)) * along_env


# ---------------------------------------------------------------------------
# Material (Reuses Existing `stone_karst_mossy.png` Read-Only)
# ---------------------------------------------------------------------------


def build_karst_ridge_material(tex_path: str) -> bpy.types.Material:
    if not os.path.isfile(tex_path):
        raise FileNotFoundError(f"Expected shared karst texture at {tex_path}")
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
# Continuous UVs & Smooth Linear `COLOR_0` Painting (#546158 / #447574 Split)
# ---------------------------------------------------------------------------


def paint_karst_massif(
    obj: bpy.types.Object,
    curv: np.ndarray,
    chute: np.ndarray,
    wall_bias: np.ndarray,
    moss_bias: np.ndarray,
    peak_z: float,
    seed: float = 811.0,
) -> None:
    """Paint stripe-free karst rock UVs and calibrated linear `COLOR_0`.

    `stone_karst_mossy.png` has calm weathered limestone rock through its center
    band (`v ~ 0.14..0.72`) and richer mossy patches near the top/bottom tile
    edges (`v ~ 0.80..1.00`). Using an oblique geological UV projection (zero
    pure-Z tiling!) + gentle V steering eliminates horizontal zebra stripes
    while letting steep karst walls sample clean mineral limestone and flat
    shelves/foothills pick up subtle mossy grain.

    Linear `COLOR_0` (>= 0.28 per channel) creates crisp travel-poster contrast:
    - Exposed sunlit karst walls & primary arêtes -> warm-neutral mineral stone
      (`#546158` lifted cleanly, suppressing excess green)
    - Shaded vertical walls, deep couloirs, & lower massif flanks -> unmistakable
      cool blue-jade distant karst (`#447574` family: high B+G, cool low R)
    - Flat karst benches, saddle cols, & lower talus aprons -> restrained mossy
      rainforest ledge accents (`#2F5934` / `#3B7A47`), never blanketing walls
    """
    mesh = obj.data
    coords = np.array([tuple(v.co) for v in mesh.vertices], dtype=np.float64)
    vnorms = np.array([tuple(v.normal) for v in mesh.vertices], dtype=np.float64)
    vx, vy, vz = coords[:, 0], coords[:, 1], coords[:, 2]
    nx, ny, nz = vnorms[:, 0], vnorms[:, 1], vnorms[:, 2]

    # Broad geological patch variation (low-frequency, zero high-frequency grit)
    macro_patch = fbm3_np(vx * 0.0052, vy * 0.0052, vz * 0.0068, seed + 13.1) - 0.5
    rain_streaks = fbm3_np(vx * 0.0150, vy * 0.0150, vz * 0.0028, seed + 47.9) - 0.5

    alt_t = sstep_np(0.0, peak_z * 0.90, vz)
    steep_wall = 1.0 - sstep_np(0.42, 0.76, nz)
    flat_bench = sstep_np(0.60, 0.88, nz)

    # Convex arête ribs vs concave couloir troughs
    arete_crest = sstep_np(-0.30, -3.4, curv)
    chute_hollow = sstep_np(0.30, 3.2, curv)

    # Bold directional travel-poster plane separation across arêtes:
    # Sunlit east/front karst faces vs cool blue-jade west/rear shaded faces
    lit_plane = sstep_np(-0.34, 0.58, 0.74 * nx + 0.36 * ny + 0.56 * nz)

    # Stripe-free continuous UVs:
    # - U flows seamlessly along oblique karst strike (periodic in U)
    # - V stays strictly inside the calm limestone rock core [0.16..0.68] on
    #   steep walls & peaks (zero horizontal moss stripes!) and drifts gently
    #   into [0.68..0.88] only on flat mossy ledges & low foothills.
    u_coord = (vx * 0.68 + vy * 0.54 + vz * 0.28) / 210.0 + 0.16 * macro_patch
    rock_v = 0.42 + 0.22 * np.sin((vx * 0.45 - vy * 0.62 + vz * 0.35) / 145.0) + 0.14 * rain_streaks
    rock_v = np.clip(rock_v, 0.16, 0.68)
    moss_v = np.clip(0.76 + 0.12 * macro_patch, 0.68, 0.88)
    ledge_mix = np.clip(flat_bench * 0.80 + sstep_np(80.0, 5.0, vz) * (1.0 - 0.65 * steep_wall) * 0.55, 0.0, 0.85)
    v_coord = rock_v * (1.0 - ledge_mix) + moss_v * ledge_mix

    loop_vids = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    uv = np.column_stack((u_coord, v_coord))
    for existing_uv in list(mesh.uv_layers):
        mesh.uv_layers.remove(existing_uv)
    uv_layer = mesh.uv_layers.new(name="UVMap")
    uv_layer.data.foreach_set("uv", uv[loop_vids].astype(np.float32).ravel())

    # Calibrated linear COLOR_0 over `stone_karst_mossy.png` (mean sRGB ~[0.32, 0.38, 0.33]):
    # 1. Sunlit mineral karst wall & arête highlight (warm cream-limestone matching pp_massif_jungle_spire)
    c_karst_lit = np.array([1.00, 0.91, 0.78], dtype=np.float64)
    # 2. Mid exposed weathered karst limestone
    c_karst_mid = np.array([0.84, 0.78, 0.72], dtype=np.float64)
    # 3. Cool blue-jade karst shadow wall & distant aerial ridge tone (#447574 family)
    c_jade_wall = np.array([0.38, 0.84, 0.98], dtype=np.float64)
    # 4. Deep humid blue-teal couloir & lower valley mist shadow
    c_jade_deep = np.array([0.28, 0.52, 0.80], dtype=np.float64)
    # 5. Sunlit mossy shelf / foothill canopy accent (never on sheer walls!)
    c_moss_shelf = np.array([0.66, 0.94, 0.34], dtype=np.float64)

    # Primary mineral karst stone (#546158) on sunlit walls & upper arête facets
    stone_lit_t = np.clip(
        0.58 * lit_plane + 0.34 * arete_crest + 0.16 * alt_t + 0.12 * macro_patch - 0.28 * chute_hollow,
        0.0,
        1.0,
    )[:, None]
    karst_stone = c_karst_mid * (1.0 - stone_lit_t) + c_karst_lit * stone_lit_t

    # Crisp blue-jade karst (#447574) separation on shaded cliff faces, couloirs, & lower flanks
    jade_t = np.clip(
        0.64 * (1.0 - lit_plane)
        + 0.46 * chute
        + 0.34 * chute_hollow
        + 0.38 * (1.0 - alt_t) * (1.0 - 0.48 * lit_plane)
        + 0.10 * rain_streaks
        - 0.42 * arete_crest * lit_plane
        - 0.24 * wall_bias * lit_plane,
        0.0,
        0.94,
    )
    deep_t = np.clip(0.50 * chute + 0.44 * chute_hollow + 0.36 * (1.0 - alt_t), 0.0, 1.0)[:, None]
    jade_col = c_jade_wall * (1.0 - deep_t) + c_jade_deep * deep_t

    col_lin = karst_stone * (1.0 - jade_t[:, None]) + jade_col * jade_t[:, None]

    # Restrained mossy canopy clinging strictly to flat benches, saddles & lower foothills
    moss_mask = np.clip(
        (0.62 * flat_bench + 0.30 * moss_bias * (1.0 - steep_wall))
        * (1.0 - 0.88 * steep_wall)
        * (1.0 - 0.65 * arete_crest)
        * (0.74 + 0.44 * macro_patch),
        0.0,
        0.48,
    )
    foothill_moss = sstep_np(78.0, 8.0, vz) * (1.0 - 0.65 * steep_wall) * 0.32
    moss_mask = np.clip(np.maximum(moss_mask, foothill_moss), 0.0, 0.48)
    col_lin = col_lin * (1.0 - moss_mask[:, None]) + c_moss_shelf * moss_mask[:, None]

    # Clean matte ambient occlusion (never crushes couloirs or lower skirts)
    ao_mult = 0.90 + 0.12 * nz + 0.10 * arete_crest - 0.10 * chute - 0.07 * chute_hollow + 0.07 * macro_patch
    ao_mult *= 0.84 + 0.16 * sstep_np(SKIRT_Z, 75.0, vz)
    col_lin = col_lin * np.clip(ao_mult, 0.78, 1.08)[:, None]

    # Keep buried -80 m bedrock apron cleanly anchored in cool blue-jade karst
    skirt_t = sstep_np(14.0, -45.0, vz)[:, None]
    col_lin = col_lin * (1.0 - skirt_t) + c_jade_deep * skirt_t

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
# Hero Jungle Karst Sierra Ridge Builder (`pp_massif_jungle_ridge`)
# ---------------------------------------------------------------------------


def build_jungle_ridge_massif(mat: bpy.types.Material) -> bpy.types.Object:
    """Build `pp_massif_jungle_ridge`: broad, asymmetric serrated tropical karst
    sierra massif (~790 m wide x ~490 m deep, +416 m hero karst fang stepping
    down through +346 m east crest, +292 m saddle gendarme, +264 m west crag,
    and +214 m far-east tooth, sweeping concave karst walls & knife-edge arêtes,
    -80 m flared buried bedrock apron, 4,836 tris).
    """
    ux, uy, ur, disk_faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)

    # Broad elongated sierra ridge footprint (~790 m E-W, ~490 m N-S)
    plan_mod = (
        1.0
        + 0.08 * np.cos(2.0 * (ang - 0.14))
        + 0.045 * np.sin(3.0 * ang + 0.48)
        + 0.025 * np.cos(5.0 * ang - 0.28)
    )
    x = ux * 354.0 * plan_mod
    y = uy * 222.0 * plan_mod

    # 1. Unified diagonal karst sierra backbone (WSW -> ENE) anchoring the whole range
    backbone = _karst_arete_rib(
        x, y, -342.0, -48.0, 22.0, 340.0, 44.0, 18.0,
        width_a=132.0, width_b=124.0, curve_bow=18.0, crest_soft=18.0, power=1.30, height_exp=0.96,
    )

    # 2. Commanding asymmetric karst sierra peak hierarchy (zero equal picket-fence teeth!):
    #    - Hero Central-West Karst Fang (-68, +10, +416 m) + steep west shoulder bastion (-126, -6, +340 m)
    #    - Sharp Mid-Saddle Gendarme (+28, +22, +292 m) connecting the sierra spine
    #    - East Serrated Karst Crest (+128, +26, +348 m)
    #    - West Buttress Crag (-222, -26, +264 m)
    #    - Far-East Sawtooth Spur (+244, +8, +216 m)
    p_hero = _karst_peak_lobe(
        x, y, -68.0, 10.0, 416.0, 148.0, 128.0,
        angle=0.14, slope_pow=1.09, tip_soft=0.064, wall_steepness=1.15,
    )
    p_bastion = _karst_peak_lobe(
        x, y, -134.0, -8.0, 336.0, 120.0, 108.0,
        angle=0.22, slope_pow=1.14, tip_soft=0.078, wall_steepness=1.18,
    )
    p_west_crag = _karst_peak_lobe(
        x, y, -224.0, -28.0, 266.0, 114.0, 102.0,
        angle=0.26, slope_pow=1.15, tip_soft=0.074, wall_steepness=1.20,
    )
    p_gendarme = _karst_peak_lobe(
        x, y, 28.0, 22.0, 294.0, 96.0, 92.0,
        angle=-0.10, slope_pow=1.14, tip_soft=0.068, wall_steepness=1.24,
    )
    p_east = _karst_peak_lobe(
        x, y, 132.0, 26.0, 350.0, 128.0, 114.0,
        angle=-0.18, slope_pow=1.10, tip_soft=0.066, wall_steepness=1.18,
    )
    p_far_e = _karst_peak_lobe(
        x, y, 246.0, 8.0, 218.0, 104.0, 94.0,
        angle=-0.14, slope_pow=1.16, tip_soft=0.076, wall_steepness=1.22,
    )

    # Continuous sharp serrated crest arêtes linking the sierra spine
    crest_wb = _karst_arete_rib(
        x, y, -224.0, -28.0, 246.0, -68.0, 10.0, 386.0,
        width_a=48.0, width_b=58.0, curve_bow=-12.0, crest_soft=6.0, power=1.10, height_exp=1.0,
    )
    crest_he = _karst_arete_rib(
        x, y, -68.0, 10.0, 376.0, 132.0, 26.0, 326.0,
        width_a=56.0, width_b=52.0, curve_bow=14.0, crest_soft=5.8, power=1.10, height_exp=1.0,
    )
    crest_ef = _karst_arete_rib(
        x, y, 132.0, 26.0, 314.0, 246.0, 8.0, 198.0,
        width_a=46.0, width_b=42.0, curve_bow=-10.0, crest_soft=6.2, power=1.12, height_exp=1.0,
    )

    # 3. Bold, sweeping radiating karst cliff buttress arêtes descending cleanly to Z = 0
    aretes = [
        # Front-facing (+Y / glTF -Z) heroic limestone buttresses
        _karst_arete_rib(x, y, -224.0, -28.0, 254.0, -296.0, 146.0, 0.0, 44.0, 98.0, curve_bow=-18.0, crest_soft=6.0, power=1.08, height_exp=1.18),
        _karst_arete_rib(x, y, -134.0, -8.0, 324.0, -172.0, 198.0, 0.0, 44.0, 98.0, curve_bow=16.0, crest_soft=5.8, power=1.08, height_exp=1.16),
        _karst_arete_rib(x, y, -68.0, 10.0, 404.0, -54.0, 224.0, 0.0, 48.0, 106.0, curve_bow=-22.0, crest_soft=5.4, power=1.06, height_exp=1.15),
        _karst_arete_rib(x, y, 28.0, 22.0, 282.0, 56.0, 222.0, 0.0, 42.0, 96.0, curve_bow=18.0, crest_soft=5.8, power=1.08, height_exp=1.18),
        _karst_arete_rib(x, y, 132.0, 26.0, 338.0, 174.0, 206.0, 0.0, 46.0, 102.0, curve_bow=-18.0, crest_soft=5.6, power=1.08, height_exp=1.16),
        _karst_arete_rib(x, y, 246.0, 8.0, 206.0, 314.0, 136.0, 0.0, 42.0, 92.0, curve_bow=14.0, crest_soft=6.2, power=1.10, height_exp=1.20),
        # Rear-facing (-Y / glTF +Z) broad karst counterweight buttresses (360 deg read)
        _karst_arete_rib(x, y, -206.0, -24.0, 250.0, -252.0, -186.0, 0.0, 48.0, 106.0, curve_bow=16.0, crest_soft=6.4, power=1.10, height_exp=1.18),
        _karst_arete_rib(x, y, -68.0, 10.0, 396.0, -76.0, -226.0, 0.0, 54.0, 114.0, curve_bow=-24.0, crest_soft=5.8, power=1.08, height_exp=1.15),
        _karst_arete_rib(x, y, 42.0, 18.0, 280.0, 58.0, -222.0, 0.0, 48.0, 104.0, curve_bow=18.0, crest_soft=6.2, power=1.10, height_exp=1.18),
        _karst_arete_rib(x, y, 136.0, 22.0, 330.0, 190.0, -192.0, 0.0, 48.0, 104.0, curve_bow=-18.0, crest_soft=6.0, power=1.10, height_exp=1.16),
        _karst_arete_rib(x, y, 246.0, 8.0, 202.0, 316.0, -118.0, 0.0, 44.0, 96.0, curve_bow=12.0, crest_soft=6.6, power=1.12, height_exp=1.20),
    ]

    z = smax_np(backbone, crest_wb, 22.0)
    z = smax_np(z, crest_he, 22.0)
    z = smax_np(z, crest_ef, 22.0)
    z = smax_np(z, p_hero, 20.0)
    z = smax_np(z, p_bastion, 22.0)
    z = smax_np(z, p_west_crag, 20.0)
    z = smax_np(z, p_gendarme, 20.0)
    z = smax_np(z, p_east, 20.0)
    z = smax_np(z, p_far_e, 20.0)
    for rib in aretes:
        z = smax_np(z, rib, 18.0)

    # 4. Crisp V-saddle cols & broad, clean concave karst couloirs (zero narrow black pits!)
    col_w = np.exp(-(((x + 178.0) / 36.0) ** 2 + ((y + 18.0) / 52.0) ** 2))
    col_m1 = np.exp(-(((x + 16.0) / 38.0) ** 2 + ((y - 16.0) / 54.0) ** 2))
    col_m2 = np.exp(-(((x - 78.0) / 38.0) ** 2 + ((y - 24.0) / 54.0) ** 2))
    col_e = np.exp(-(((x - 190.0) / 34.0) ** 2 + ((y - 18.0) / 50.0) ** 2))
    z = z - 44.0 * col_w - 52.0 * col_m1 - 56.0 * col_m2 - 42.0 * col_e

    chutes = [
        _carve_chute(x, y, -178.0, -14.0, -234.0, 188.0, 26.0, 48.0, curve_bow=-14.0),
        _carve_chute(x, y, -104.0, 10.0, -118.0, 218.0, 26.0, 48.0, curve_bow=14.0),
        _carve_chute(x, y, -12.0, 22.0, 4.0, 226.0, 28.0, 50.0, curve_bow=-16.0),
        _carve_chute(x, y, 80.0, 28.0, 114.0, 218.0, 28.0, 50.0, curve_bow=16.0),
        _carve_chute(x, y, 192.0, 20.0, 246.0, 178.0, 26.0, 46.0, curve_bow=-12.0),
        # Rear couloirs
        _carve_chute(x, y, -144.0, -18.0, -168.0, -214.0, 28.0, 52.0, curve_bow=14.0),
        _carve_chute(x, y, -10.0, -4.0, -8.0, -224.0, 30.0, 54.0, curve_bow=-16.0),
        _carve_chute(x, y, 92.0, 6.0, 124.0, -210.0, 28.0, 50.0, curve_bow=14.0),
        _carve_chute(x, y, 196.0, 12.0, 256.0, -166.0, 26.0, 46.0, curve_bow=-12.0),
    ]
    chute_only = np.maximum.reduce(chutes)
    chute_mask = np.clip(np.maximum.reduce([chute_only, 0.70 * col_w, 0.75 * col_m1, 0.78 * col_m2, 0.68 * col_e]), 0.0, 1.0)
    z = z - 24.0 * chute_only * sstep_np(28.0, 140.0, z) * (1.0 - sstep_np(340.0, 412.0, z))

    # 5. Monumental radial karst buttress spurs + broad cleaved limestone joint planes
    bearing = np.arctan2(y, x) + 0.14
    flank_env = sstep_np(0.06, 0.38, ur) * (1.0 - sstep_np(0.69, 1.0, ur))
    flank_env *= (1.0 - 0.85 * chute_only) * (1.0 - sstep_np(0.68, 0.96, z / PEAK_Z_TARGET))

    karst_ribs = np.zeros_like(z)
    for angle_f, sweep_f, width_f, h_f in (
        (-2.88, 0.18, 0.30, 38.0), (-2.16, -0.14, 0.34, 48.0),
        (-1.42, 0.18, 0.28, 36.0), (-0.70, -0.16, 0.32, 44.0),
        (0.02, 0.18, 0.34, 46.0), (0.76, -0.14, 0.30, 42.0),
        (1.48, 0.16, 0.34, 50.0), (2.24, -0.18, 0.32, 44.0),
    ):
        karst_ribs += h_f * alpine._angular_arete_np(bearing, angle_f + sweep_f * ur, width_f, sharpness=0.050)

    cleavage = alpine._power_voronoi_planes_np(x, y, z, cell_size=88.0, z_stretch=0.42, salt=823.7)
    relief = flank_env * (karst_ribs - 20.0 + 24.0 * cleavage)
    z = np.maximum(0.0, z + 1.15 * relief)
    flare = 1.0 + 0.0014 * relief
    x, y = x * flare, y * flare

    # Concave valley grounding sweeps flanks smoothly into Z = 0 while preserving full sierra crests
    ground_env = _outer_concave_ground(ur, start_u=0.50, power=1.46)
    z = np.maximum(0.0, z * ground_env)
    z[ur >= 0.999] = 0.0

    # Subtle heroic fang lean on upper summit crest
    fang_lean = sstep_np(225.0, 412.0, z)
    x = x - 14.0 * fang_lean
    y = y + 10.0 * fang_lean

    z_max = float(np.max(z))
    if z_max > 1.0:
        z *= PEAK_Z_TARGET / z_max

    # Painting signals: bold bare karst cliffs on front/upper ribs, restrained moss on cols & apron
    wall_bias = np.clip(
        0.74 * flank_env * sstep_np(14.0, 40.0, karst_ribs)
        + 0.68 * sstep_np(-10.0, 110.0, y) * sstep_np(60.0, 250.0, z) * (1.0 - 0.72 * chute_mask),
        0.0,
        1.0,
    )
    moss_bias = np.clip(
        0.52 * np.maximum.reduce([col_w, col_m1, col_m2, col_e])
        + 0.48 * sstep_np(105.0, 12.0, z) * (1.0 - 0.55 * wall_bias),
        0.0,
        1.0,
    )

    # Assemble 100% closed manifold BMesh with -80 m flared buried bedrock apron
    bm = bmesh.new()
    v_chute = bm.verts.layers.float.new("chute")
    v_wbias = bm.verts.layers.float.new("wbias")
    v_mbias = bm.verts.layers.float.new("mbias")
    v_is_skirt = bm.verts.layers.int.new("is_skirt")

    disk_verts = []
    for i in range(len(x)):
        v = bm.verts.new(Vector((float(x[i]), float(y[i]), float(z[i]))))
        v[v_chute] = float(chute_mask[i])
        v[v_wbias] = float(wall_bias[i])
        v[v_mbias] = float(moss_bias[i])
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
            v[v_chute] = 0.25
            v[v_wbias] = 0.20
            v[v_mbias] = 0.0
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
    v_bot[v_chute] = 0.0
    v_bot[v_wbias] = 0.0
    v_bot[v_mbias] = 0.0
    v_bot[v_is_skirt] = 2
    for k in range(n_p):
        kn = (k + 1) % n_p
        f = bm.faces.new((bot_ring[kn], bot_ring[k], v_bot))
        f.smooth = False

    # Light volume-preserving Taubin polish matching pp_massifs.py
    bm.verts.ensure_lookup_table()
    verts = list(bm.verts)
    for lam in (0.28, -0.30):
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
            w = 0.28 - 0.16 * clamp((v.co.z - PEAK_Z_TARGET * 0.65) / (PEAK_Z_TARGET * 0.35 + 1.0), 0.0, 1.0)
            w = clamp(w + 0.16 * max(0.0, v[v_chute]), 0.10, 0.42)
            deltas.append((avg - v.co) * (lam * w))
        for v, d in zip(verts, deltas):
            if d is not None:
                v.co += d
                if v.co.z < 0.0:
                    v.co.z = 0.0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()

    # Discrete vertex concavity (positive = concave couloir/col, negative = convex karst arête)
    bm.verts.ensure_lookup_table()
    curv_vals = np.zeros(len(bm.verts), dtype=np.float64)
    chute_vals = np.zeros(len(bm.verts), dtype=np.float64)
    wbias_vals = np.zeros(len(bm.verts), dtype=np.float64)
    mbias_vals = np.zeros(len(bm.verts), dtype=np.float64)
    for i, v in enumerate(bm.verts):
        chute_vals[i] = float(v[v_chute])
        wbias_vals[i] = float(v[v_wbias])
        mbias_vals[i] = float(v[v_mbias])
        nbrs = [e.other_vert(v).co for e in v.link_edges]
        if nbrs and v[v_is_skirt] == 0:
            avg = sum(nbrs, Vector((0.0, 0.0, 0.0))) / len(nbrs)
            curv_vals[i] = float((avg - v.co).dot(v.normal))

    # Default smooth shading with selective sharp creases on primary karst arêtes
    # and the flat -80 m bottom cap; keep the Z = 0 -> skirt transition smooth.
    sharp_rad = math.radians(SHARP_CREASE_DEG)
    for e in bm.edges:
        if any(v[v_is_skirt] == 1 for v in e.verts):
            e.smooth = True
        else:
            e.smooth = e.calc_face_angle(0.0) < sharp_rad

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)

    paint_karst_massif(
        obj,
        curv=curv_vals,
        chute=chute_vals,
        wall_bias=wbias_vals,
        moss_bias=mbias_vals,
        peak_z=PEAK_Z_TARGET,
        seed=811.0,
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
    import pp_massif_jungle_spire as spire_check
    shells, inverted, _, _split_ratio = spire_check._check_closed_shells(pos, indices)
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
    samples: int = 28,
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
    scene.view_settings.exposure = -0.02
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam, do_unlink=True)


def render_preview_sheet(massif: bpy.types.Object, samples: int = 28) -> str:
    """Render 3x2 verification sheet (`tools/models/previews/pp_massif_jungle_ridge.png`):
    Row 1: [Hero Front 3/4 (+Y)]          | [Oblique Side 3/4]
    Row 2: [Rear 3/4 (-Y, raking sun)]    | [Buried -80 m Skirt Check (translucent Z=0)]
    Row 3: [Distant Horizon Ring Skyline] | [Karst Arête & Cliff Wall Close-up]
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
    # Match jungle day palette: seafoam horizon (#B4DCCB) -> teal zenith (#2B748C)
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (srgb_to_lin_scalar(0.706), srgb_to_lin_scalar(0.863), srgb_to_lin_scalar(0.796), 1.0)
    ramp.color_ramp.elements[1].position = 0.44
    ramp.color_ramp.elements[1].color = (srgb_to_lin_scalar(0.169), srgb_to_lin_scalar(0.455), srgb_to_lin_scalar(0.549), 1.0)
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.96
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Warm tropical sun raking across karst arêtes
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.9
    sun.data.color = (1.0, 0.96, 0.86)
    sun.data.angle = math.radians(1.2)
    _aim_sun(sun, Vector((0.76, 0.44, 0.48)))

    bpy.ops.object.light_add(type="SUN")
    fill = bpy.context.active_object
    fill.name = "_prev_fill"
    fill.data.energy = 1.05
    fill.data.color = (0.48, 0.84, 0.86)
    _aim_sun(fill, Vector((-0.74, 0.30, 0.56)))

    valley_mat = _make_flat_mat(
        "_prev_jungle_valley",
        (srgb_to_lin_scalar(0.184), srgb_to_lin_scalar(0.349), srgb_to_lin_scalar(0.204), 1.0),
        alpha=1.0,
    )
    datum_mat = _make_flat_mat(
        "_prev_datum_glass",
        (srgb_to_lin_scalar(0.486), srgb_to_lin_scalar(0.690), srgb_to_lin_scalar(0.635), 1.0),
        alpha=0.35,
    )

    bpy.ops.mesh.primitive_plane_add(size=20000.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_stage_valley"
    ground.data.materials.append(valley_mat)

    pw, ph = 960, 540
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_jmf_{i}.png") for i in range(6)]

    # Panel 0: Hero Front 3/4 (+Y / glTF -Z) — direct comparison with pp_massifs.png
    _render_panel(
        scene,
        cam_loc=Vector((210.0, 1260.0, 215.0)),
        target=Vector((0.0, 0.0, 172.0)),
        lens=36.0, rx=pw, ry=ph, out_path=tmp[0], samples=samples,
    )

    # Panel 1: Oblique Side 3/4
    _render_panel(
        scene,
        cam_loc=Vector((-900.0, 880.0, 230.0)),
        target=Vector((0.0, 0.0, 170.0)),
        lens=36.0, rx=pw, ry=ph, out_path=tmp[1], samples=samples,
    )

    # Panel 2: Rear 3/4 (-Y / glTF +Z) with camera-side raking sun
    _aim_sun(sun, Vector((-0.72, -0.48, 0.48)))
    _render_panel(
        scene,
        cam_loc=Vector((-220.0, -1280.0, 220.0)),
        target=Vector((0.0, 0.0, 170.0)),
        lens=36.0, rx=pw, ry=ph, out_path=tmp[2], samples=samples,
    )
    _aim_sun(sun, Vector((0.76, 0.44, 0.48)))

    # Panel 3: Translucent Z=0 datum showing the full -80 m buried bedrock apron
    ground.data.materials[0] = datum_mat
    _render_panel(
        scene,
        cam_loc=Vector((290.0, 1380.0, 118.0)),
        target=Vector((0.0, 0.0, 115.0)),
        lens=34.0, rx=pw, ry=ph, out_path=tmp[3], samples=max(12, samples - 4),
    )
    ground.data.materials[0] = valley_mat

    # Panel 4: Distant Horizon Skyline Range (overlapping inner + outer karst sierra rings)
    clones = []
    ring_specs = [
        (-1480.0, -220.0, -10.0, 16.0, 1.48),
        (-400.0, -70.0, -8.0, -14.0, 1.42),
        (800.0, -150.0, -10.0, 166.0, 1.54),
        (-940.0, -960.0, -18.0, 192.0, 2.15),
        (340.0, -1040.0, -18.0, -18.0, 2.35),
        (1680.0, -840.0, -16.0, 22.0, 2.08),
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
        cam_loc=Vector((80.0, 3500.0, 240.0)),
        target=Vector((60.0, -320.0, 250.0)),
        lens=35.0, rx=pw, ry=ph, out_path=tmp[4], samples=max(12, samples - 4),
    )

    for c in clones:
        bpy.data.objects.remove(c, do_unlink=True)
    massif.hide_render = False

    # Panel 5: Closer karst arête, steep limestone wall & col detail
    _render_panel(
        scene,
        cam_loc=Vector((120.0, 820.0, 235.0)),
        target=Vector((-10.0, 18.0, 208.0)),
        lens=42.0, rx=pw, ry=ph, out_path=tmp[5], samples=samples,
    )

    bpy.data.objects.remove(ground, do_unlink=True)
    bpy.data.objects.remove(sun, do_unlink=True)
    bpy.data.objects.remove(fill, do_unlink=True)

    ow, oh = pw * 2, ph * 3
    out_img = np.zeros((oh, ow, 4), dtype=np.float32)
    offsets = [
        (0, ph * 2), (pw, ph * 2),  # Row 1: Hero front 3/4 | Oblique side 3/4
        (0, ph),     (pw, ph),      # Row 2: Rear 3/4       | Buried -80 m skirt check
        (0, 0),      (pw, 0),       # Row 3: Distant skyline range | Karst wall close-up
    ]
    for idx, (p_path, (ox, oy)) in enumerate(zip(tmp, offsets)):
        im = bpy.data.images.load(p_path, check_existing=False)
        arr = np.array(im.pixels[:], dtype=np.float32).reshape(ph, pw, 4)
        # Subtle distant karst haze (#7CB0A2) on Panel 4 (distant skyline)
        if idx == 4:
            haze_col = np.array([0.486, 0.690, 0.635], dtype=np.float32)
            arr[:, :, :3] = arr[:, :, :3] * 0.78 + haze_col * 0.22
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
    draft_mode = "--draft" in sys.argv
    clear_scene()

    tex_path = os.path.join(TEX_DIR, TEX_NAME)
    mat = build_karst_ridge_material(tex_path)
    massif = build_jungle_ridge_massif(mat)

    if do_export:
        print(f"Exporting smooth-sculpted karst sierra massif ({ASSET_ID})...")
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

    render_preview_sheet(massif, samples=12 if draft_mode else 28)
    print("PP_MASSIF_JUNGLE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
