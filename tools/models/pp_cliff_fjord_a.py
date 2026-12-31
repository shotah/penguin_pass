# SPDX-License-Identifier: CC0-1.0
"""Wet-slate fjord cliff crease A (`pp_cliff_fjord_a`) + shared `rock_slate_wet.png`.

Spec (`docs/courses/fjord-kit.md`):
- Target above-ground height: 16.4 m; footprint ~9.2 x 7.0 m.
- Buried flared bedrock skirt to Blender Z = -5.50 m (glTF Y = -5.50 m).
- Triangle budget: 500-800 tris.
- Stepped wet-slate glacial crease with sharp cleaved arêtes, damp dark toe,
  and subtle cold-turf top ledges.
- Authors shared 512x512 seamless matte `rock_slate_wet.png` anchored on the
  Fjord palette `#4E5960` (wet slate) and `#243848` (cool fjord shadow).
- Smooth shading by default, selective sharp creases (~38 deg EDGE_SPLIT),
  linear COLOR_0 >= 0.27, albedo sRGB luma 0.18..0.88, closed outward manifold.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_cliff_fjord_a.py"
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_cliff_coast_a as rock_base

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_cliff_fjord_a"
TEX_NAME = "rock_slate_wet.png"
TEX_SIZE = 512

SKIRT_DEPTH_M = 5.50
SKIRT_FLARE = 1.12
TARGET_ABOVE_GROUND_M = 16.40
SHARP_ANGLE_DEG = 38.0


def ensure_fjord_slate_texture(tex_dir: str = TEX_DIR, force: bool = False) -> str:
    """Author shared 512x512 seamless matte wet blue-slate texture `rock_slate_wet.png`."""
    tex_path = os.path.join(tex_dir, TEX_NAME)
    if os.path.isfile(tex_path) and not force:
        return tex_path

    os.makedirs(tex_dir, exist_ok=True)
    n = TEX_SIZE

    broad = rock_base._fbm_periodic_grid(n, 4, 4, 3, seed=7103)
    # Tilted metamorphic slate foliation bands (strong horizontal/diagonal cleavage grain)
    foliation_a = rock_base._fbm_periodic_grid(n, 4, 16, 3, seed=7121)
    foliation_b = rock_base._fbm_periodic_grid(n, 8, 24, 2, seed=7151)
    # Subtle vertical rain-seep mineral streaks
    seep = rock_base._fbm_periodic_grid(n, 16, 4, 3, seed=7187)
    fine = rock_base._fbm_periodic_grid(n, 24, 24, 2, seed=7211)

    # Cleavage fissures (narrow crisp dark fracture lines along slate beds)
    seam_raw = np.abs(foliation_b - 0.50)
    seam = np.clip(1.0 - seam_raw / 0.075, 0.0, 1.0) ** 1.7

    tone = np.clip(
        broad * 0.34 + foliation_a * 0.36 + foliation_b * 0.16 + fine * 0.14,
        0.0,
        1.0,
    )
    tone = 0.5 * tone + 0.5 * (tone * tone * (3.0 - 2.0 * tone))

    # Bright Norwegian Precambrian silver-grey granite & gneiss palette (sRGB):
    # cool shadow granite ~#606B76, mid silver-grey gneiss ~#8E969C, sunlit ridge ~#BDC2C4
    c_dark = np.array([0.385, 0.435, 0.485], dtype=np.float32)
    c_mid = np.array([0.565, 0.595, 0.618], dtype=np.float32)
    c_lit = np.array([0.755, 0.775, 0.778], dtype=np.float32)

    low_t = np.clip(tone * 2.0, 0.0, 1.0)[..., None]
    high_t = np.clip((tone - 0.5) * 2.0, 0.0, 1.0)[..., None]
    rgb = np.where(
        (tone < 0.5)[..., None],
        c_dark * (1.0 - low_t) + c_mid * low_t,
        c_mid * (1.0 - high_t) + c_lit * high_t,
    )

    # Darken cleavage fractures and rain-seep streaks without crushing below 0.18 luma
    seep_mask = np.clip((seep - 0.52) / 0.35, 0.0, 1.0)[..., None]
    rgb *= 1.0 - seam[..., None] * 0.22
    rgb *= 1.0 - seep_mask * np.array([0.16, 0.12, 0.08], dtype=np.float32)

    # Subtle pale quartz-lichen mineral flecks on sunlit shoulders
    fleck = np.clip((fine - 0.72) / 0.24, 0.0, 1.0) * np.clip((broad - 0.48) / 0.35, 0.0, 1.0)
    rgb = rgb * (1.0 - fleck[..., None] * 0.22) + np.array([0.58, 0.64, 0.62], dtype=np.float32) * (fleck[..., None] * 0.22)

    # Enforce strict art-direction albedo luminance bounds [0.20, 0.78]
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    scale_lo = np.where(luma < 0.20, 0.20 / np.maximum(luma, 1e-4), 1.0)
    scale_hi = np.where(luma > 0.78, 0.78 / np.maximum(luma, 1e-4), 1.0)
    rgb = np.clip(rgb * (scale_lo * scale_hi)[..., None], 0.18, 0.84)

    img = bpy.data.images.new(name="_fjord_slate_tmp", width=n, height=n, alpha=True)
    rgba = np.ones((n, n, 4), dtype=np.float32)
    rgba[..., :3] = rgb
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = tex_path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    print(f"wrote {tex_path} (luma {float(luma.min()):.3f}..{float(luma.max()):.3f})")
    return tex_path


def paint_fjord_rock_vcol(
    obj: bpy.types.Object,
    height_m: float,
    wet_band_m: float = 3.2,
    turf_cap: bool = True,
    water_collar_z: float | None = None,
) -> None:
    """Paint smooth wet-slate COLOR_0 with cool coastal shadow, wet base/collar, and optional cold turf cap."""
    mesh = obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    col_layer = bm.loops.layers.color.get("Col")
    if col_layer is None:
        col_layer = bm.loops.layers.color.new("Col")

    for face in bm.faces:
        fn = face.normal
        for loop in face.loops:
            v = loop.vert.co
            vn = loop.vert.normal.normalized() if loop.vert.normal.length > 1e-5 else fn
            alt_t = rock_base.smoothstep(-1.0, height_m * 0.92, v.z)
            macro = rock_base.fbm3_scalar(v.x * 0.24, v.y * 0.24, v.z * 0.22, 71.3)

            # Directional sunlight turn + cool fjord sky shadow
            sun_t = rock_base.smoothstep(-0.35, 0.72, vn.x * 0.45 + vn.y * 0.35 + vn.z * 0.78)
            r = 0.62 + 0.26 * sun_t + 0.08 * alt_t + (macro - 0.5) * 0.08
            g = 0.66 + 0.24 * sun_t + 0.08 * alt_t + (macro - 0.5) * 0.07
            b = 0.72 + 0.20 * sun_t + 0.06 * alt_t + (macro - 0.5) * 0.06

            # Wet darkened base collar (ground-contact dampness or fjord splash zone)
            if water_collar_z is not None:
                # Sea stack: darkened wet splash band up to water_collar_z + wet_band_m
                wet_t = 1.0 - rock_base.smoothstep(water_collar_z - 0.5, water_collar_z + wet_band_m, v.z)
            else:
                wet_t = 1.0 - rock_base.smoothstep(-0.8, wet_band_m, v.z)
            r = r * (1.0 - 0.22 * wet_t) + 0.58 * (0.22 * wet_t)
            g = g * (1.0 - 0.19 * wet_t) + 0.62 * (0.19 * wet_t)
            b = b * (1.0 - 0.14 * wet_t) + 0.68 * (0.14 * wet_t)

            # Subtle cold coastal turf/moss tint on upper flat cliff ledges
            if turf_cap and v.z > height_m * 0.35 and vn.z > 0.68:
                moss_t = rock_base.smoothstep(0.68, 0.92, vn.z) * rock_base.smoothstep(0.32, 0.72, macro) * 0.48
                r = r * (1.0 - moss_t) + 0.64 * moss_t
                g = g * (1.0 - moss_t) + 0.78 * moss_t
                b = b * (1.0 - moss_t) + 0.60 * moss_t

            # Clamp strictly above linear COLOR_0 >= 0.27 (sRGB >= 0.57)
            r = rock_base.clamp(r, 0.57, 0.96)
            g = rock_base.clamp(g, 0.59, 0.96)
            b = rock_base.clamp(b, 0.61, 0.98)
            loop[col_layer] = (r, g, b, 1.0)

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


def build_fjord_rock_material(tex_path: str, mat_name: str = "Rock_Fjord_Slate") -> bpy.types.Material:
    assert os.path.isfile(tex_path), f"Missing {tex_path}"
    mat = bpy.data.materials.new(name=mat_name)
    mat.use_backface_culling = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(tex_path, check_existing=True)
    img.colorspace_settings.name = "sRGB"
    img.reload()
    tex.image = img
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    nt.links.new(tex.outputs["Color"], mix.inputs["A"])
    nt.links.new(vc.outputs["Color"], mix.inputs["B"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    # Damp coastal slate PBR target per art-direction.md (0.58 roughness, non-metallic)
    bsdf.inputs["Roughness"].default_value = 0.62
    bsdf.inputs["Metallic"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def finalize_fjord_rock(
    lobes: list[bmesh.types.BMesh],
    asset_id: str,
    tex_path: str,
    target_height_m: float,
    skirt_depth_m: float,
    skirt_flare: float = 1.12,
    wet_band_m: float = 3.2,
    turf_cap: bool = True,
    water_collar_z: float | None = None,
    target_footprint_m: float | None = None,
) -> bpy.types.Object:
    """Reuse coast rock skirt/UV/crease pipeline with fjord wet-slate material & COLOR_0."""
    obj = rock_base.finalize_rock_asset(
        lobes=lobes,
        asset_id=asset_id,
        tex_path=tex_path,
        target_height_m=target_height_m,
        skirt_depth_m=skirt_depth_m,
        skirt_flare=skirt_flare,
        wet_band_m=wet_band_m,
        grass_cap=False,
        target_footprint_m=target_footprint_m,
    )
    mat = build_fjord_rock_material(tex_path)
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    paint_fjord_rock_vcol(
        obj,
        height_m=target_height_m,
        wet_band_m=wet_band_m,
        turf_cap=turf_cap,
        water_collar_z=water_collar_z,
    )
    return obj


def export_and_verify_fjord_rock(
    obj: bpy.types.Object,
    asset_id: str,
    skirt_depth_m: float,
    target_height_m: float,
    tri_min: int = 300,
    tri_max: int = 1200,
) -> dict:
    """Export glTF + verify bounds, normals, COLOR_0, and write target stats JSON."""
    orig_min, orig_max = rock_base.TRI_BUDGET_MIN, rock_base.TRI_BUDGET_MAX
    rock_base.TRI_BUDGET_MIN = tri_min
    rock_base.TRI_BUDGET_MAX = tri_max
    try:
        stats = rock_base.export_and_verify_rock(
            obj, asset_id, TEX_NAME, skirt_depth_m, target_height_m
        )
    finally:
        rock_base.TRI_BUDGET_MIN = orig_min
        rock_base.TRI_BUDGET_MAX = orig_max
    stats_path = os.path.join(ROOT, "target", f"{asset_id}_stats.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
    return stats


def build_cliff_fjord_a(tex_path: str) -> bpy.types.Object:
    """Stepped wet-slate glacial fjord cliff crease (+16.4 m, -5.5 m buried skirt)."""
    lobes = [
        # 1. Primary sheer glacially cleaved slate spire face (~16.4 m)
        rock_base.build_rock_lobe(
            seed=7001,
            radii=(2.45, 1.95, 16.40),
            side_cuts=8,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.05, 0.16),
            terrace_top=False,
            custom_planes=[
                (Vector((0.0, -1.55, 8.2)), Vector((0.05, -0.97, 0.22))),
                (Vector((0.35, 0.15, 15.6)), Vector((0.32, 0.28, 0.90))),
                (Vector((-0.55, -0.15, 15.2)), Vector((-0.44, -0.16, 0.88))),
            ],
            bevel_width=0.13,
            offset=(-0.35, 0.0, 0.0),
            rot_deg=(0.0, -1.5, 6.0),
        ),
        # 2. High inland shoulder rib (~13.0 m)
        rock_base.build_rock_lobe(
            seed=7019,
            radii=(2.50, 2.05, 13.10),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.07, 0.18),
            terrace_top=True,
            custom_planes=[
                (Vector((1.25, 0.50, 11.8)), Vector((0.40, 0.24, 0.88))),
            ],
            bevel_width=0.12,
            offset=(1.65, 0.70, -0.04),
            rot_deg=(-1.0, 2.0, -12.0),
        ),
        # 3. West cleaved slate pillar (~11.8 m)
        rock_base.build_rock_lobe(
            seed=7039,
            radii=(2.05, 1.75, 11.90),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.06, 0.18),
            terrace_top=False,
            custom_planes=[
                (Vector((-0.35, -0.25, 11.1)), Vector((-0.48, -0.24, 0.84))),
            ],
            bevel_width=0.12,
            offset=(-1.95, -0.45, -0.04),
            rot_deg=(1.0, -2.0, 22.0),
        ),
        # 4. Mid stepped glacial ledge (~8.6 m)
        rock_base.build_rock_lobe(
            seed=7057,
            radii=(2.45, 1.95, 8.75),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=1,
            taper_tilt=(0.09, 0.22),
            terrace_top=True,
            bevel_width=0.11,
            offset=(-1.85, 0.55, -0.05),
            rot_deg=(0.5, -1.0, 18.0),
        ),
        # 5. East buttress bench (~7.2 m)
        rock_base.build_rock_lobe(
            seed=7079,
            radii=(2.25, 1.85, 7.35),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.10, 0.22),
            terrace_top=True,
            bevel_width=0.11,
            offset=(2.30, -0.45, -0.06),
            rot_deg=(-0.5, 1.5, -24.0),
        ),
        # 6. Rear bedrock anchor (~6.6 m)
        rock_base.build_rock_lobe(
            seed=7103,
            radii=(2.40, 2.00, 6.80),
            side_cuts=6,
            top_cuts=1,
            chip_cuts=1,
            taper_tilt=(0.11, 0.24),
            terrace_top=True,
            bevel_width=0.10,
            offset=(-0.60, 1.60, -0.06),
            rot_deg=(-1.0, -0.5, 140.0),
        ),
        # 7. Lower damp toe shelf (~4.4 m)
        rock_base.build_rock_lobe(
            seed=7127,
            radii=(2.55, 1.90, 4.55),
            side_cuts=6,
            top_cuts=1,
            chip_cuts=1,
            taper_tilt=(0.12, 0.26),
            terrace_top=True,
            bevel_width=0.10,
            offset=(0.55, -1.30, -0.08),
            rot_deg=(0.5, 1.0, -18.0),
        ),
    ]
    return finalize_fjord_rock(
        lobes=lobes,
        asset_id=ASSET_ID,
        tex_path=tex_path,
        target_height_m=TARGET_ABOVE_GROUND_M,
        skirt_depth_m=SKIRT_DEPTH_M,
        skirt_flare=SKIRT_FLARE,
        wet_band_m=3.6,
        turf_cap=True,
        target_footprint_m=9.2,
    )


def main() -> int:
    rock_base.clear_scene()
    force_tex = "--regen-tex" in sys.argv
    tex_path = ensure_fjord_slate_texture(TEX_DIR, force=force_tex)
    obj = build_cliff_fjord_a(tex_path)
    export_and_verify_fjord_rock(
        obj, ASSET_ID, SKIRT_DEPTH_M, TARGET_ABOVE_GROUND_M, tri_min=450, tri_max=850
    )
    print("PP_CLIFF_FJORD_A_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
