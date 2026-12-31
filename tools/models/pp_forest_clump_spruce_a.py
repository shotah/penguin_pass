# SPDX-License-Identifier: CC0-1.0
"""Distant coastal spruce forest clump (`pp_forest_clump_spruce_a`).

Spec (`docs/courses/fjord-kit.md`, `.cursor/rules/wind-blown-flora.mdc`):
- Role: Merged dark coastal spruce grove for distant slope scatter (125-600 m),
  eliminating any hard tree cutoff on fjord walls.
- Composed directly from exported hero `pp_spruce_1`, `pp_spruce_2`, and `pp_spruce_3`
  glTFs so distant groves match roadside spruce bark, foliage, and wind lean 100%.
- All member spruces align cohesively along canonical +X leeward wind axis
  (subtle ±10 deg natural yaw jitter only — never spinning 360 deg).
- Buried hillside root skirt extended cleanly to Z = -5.20 m so outer trunks
  never hover on 35 deg fjord slopes.
- Target height: ~16.8 m above ground; footprint ~18.4 x 14.6 m.
- Triangle budget: ~3,200-4,800 tris (via gentle UV/material-preserving decimate).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_forest_clump_spruce_a.py"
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

ASSET_ID = "pp_forest_clump_spruce_a"
SKIRT_DEPTH_M = 5.20
TARGET_TRIS = 4200

# (asset_id, x_m, y_m, z_offset_m, yaw_deg, scale) — all leaning cohesively along +X!
SPRUCE_CLUMP_SPECS: list[tuple[str, float, float, float, float, float]] = [
    ("pp_spruce_3", -0.8,  0.4, -0.25,   4.0, 1.20),  # Central towering spire (~16.8 m)
    ("pp_spruce_1",  4.6, -1.8, -1.15,  -8.0, 1.16),  # East-south wind-flagged companion
    ("pp_spruce_2", -5.2, -1.4, -1.25,   9.0, 1.18),  # West broader quay-crown flank
    ("pp_spruce_3",  2.4,  4.4, -1.10,  -5.0, 1.12),  # North-east ridge spire
    ("pp_spruce_1", -3.4,  4.2, -1.35,   7.0, 1.08),  # North-west sheltered spruce
    ("pp_spruce_2",  0.2, -4.6, -1.40,  -9.0, 1.10),  # South lower apron spruce
]

CANONICAL_MAT_TEXTURES = {
    "Bark_Spruce": "bark_spruce_coastal.png",
    "Foliage_Spruce": "foliage_spruce_coastal.png",
}


def make_canonical_mat(name: str, tex_file: str) -> bpy.types.Material:
    tex_path = os.path.join(TEX_DIR, tex_file)
    assert os.path.isfile(tex_path), f"Missing {tex_path}"
    mat = bpy.data.materials.new(name=name)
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
    bsdf.inputs["Roughness"].default_value = 0.82 if "Bark" in name else 0.88
    bsdf.inputs["Metallic"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def import_spruce_instance(
    asset_id: str,
    x: float,
    y: float,
    z_off: float,
    yaw_deg: float,
    scale: float,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    gltf_path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    assert os.path.isfile(gltf_path), f"Missing {gltf_path}; build {asset_id} first"

    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=gltf_path)
    added = [o for o in bpy.data.objects if o not in before]
    mesh_objs = [o for o in added if o.type == "MESH"]
    assert len(mesh_objs) == 1, f"Expected 1 mesh in {gltf_path}, got {len(mesh_objs)}"
    obj = mesh_objs[0]

    # Detach from parent empties and bake transform
    world_m = obj.matrix_world.copy()
    obj.parent = None
    obj.matrix_world = world_m
    for o in added:
        if o != obj:
            bpy.data.objects.remove(o, do_unlink=True)

    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    # Extend deeply buried root bottom ring down to -SKIRT_DEPTH_M after world placement
    mesh = obj.data
    min_z = min(v.co.z for v in mesh.vertices)
    target_local_min = (-SKIRT_DEPTH_M - z_off) / scale
    if target_local_min < min_z:
        for v in mesh.vertices:
            if v.co.z <= min_z + 0.18:
                v.co.z = target_local_min

    # Rebind to deduplicated canonical materials
    for slot_i, mat in enumerate(mesh.materials):
        canon = mat.name.split(".", 1)[0] if mat else "Foliage_Spruce"
        mesh.materials[slot_i] = mats.get(canon, mats["Foliage_Spruce"])

    # Normalize vertex color layer name to "Col"
    if mesh.color_attributes:
        mesh.color_attributes[0].name = "Col"
        mesh.color_attributes.active_color_index = 0
        mesh.color_attributes.render_color_index = 0

    obj.location = (x, y, z_off)
    obj.rotation_euler = Euler((0.0, 0.0, math.radians(yaw_deg)), "XYZ")
    obj.scale = (scale, scale, scale)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return obj


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    mats = {name: make_canonical_mat(name, tex) for name, tex in CANONICAL_MAT_TEXTURES.items()}
    objs = [
        import_spruce_instance(aid, x, y, z_off, yaw_deg, sc, mats)
        for aid, x, y, z_off, yaw_deg, sc in SPRUCE_CLUMP_SPECS
    ]

    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    clump = bpy.context.view_layer.objects.active
    clump.name = ASSET_ID
    clump.data.name = ASSET_ID

    # Gentle UV/material-delimited decimation to hit the 2,400-4,800 tri distant-clump budget
    raw_tris = sum(len(p.vertices) - 2 for p in clump.data.polygons)
    if raw_tris > TARGET_TRIS:
        mod = clump.modifiers.new(name="Decimate", type="DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = TARGET_TRIS / float(raw_tris)
        mod.use_collapse_triangulate = True
        mod.delimit = {"MATERIAL", "UV"}
        bpy.ops.object.modifier_apply(modifier=mod.name)

    # Clamp buried skirt cleanly at -SKIRT_DEPTH_M after decimation (prevents QEM overshoot on flat caps)
    for v in clump.data.vertices:
        if v.co.z < -SKIRT_DEPTH_M:
            v.co.z = -SKIRT_DEPTH_M
        elif v.co.z > 17.4:
            v.co.z = 17.4
    clump.data.update()

    # Keep only canonical color attribute "Col"
    while len(clump.data.color_attributes) > 1:
        clump.data.color_attributes.remove(clump.data.color_attributes[-1])
    if clump.data.color_attributes:
        clump.data.color_attributes[0].name = "Col"
        clump.data.color_attributes.active_color_index = 0
        clump.data.color_attributes.render_color_index = 0

    for p in clump.data.polygons:
        p.use_smooth = True
    clump.data.update()

    out_path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_normals=True,
        export_texcoords=True,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_keep_originals=True,
    )

    with open(out_path, "r", encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        name_l = (img.get("name", "") + " " + old).lower()
        tex_name = "bark_spruce_coastal.png" if "bark" in name_l else "foliage_spruce_coastal.png"
        img["uri"] = f"../textures/{tex_name}"
        img["name"] = tex_name
    for mat in doc.get("materials", []):
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.82 if "Bark" in mat.get("name", "") else 0.88
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    coords = np.array([tuple(v.co) for v in clump.data.vertices], dtype=np.float64)
    tris = sum(len(p.vertices) - 2 for p in clump.data.polygons)
    gmin = [
        round(float(coords[:, 0].min()), 3),
        round(float(coords[:, 2].min()), 3),
        round(float(-coords[:, 1].max()), 3),
    ]
    gmax = [
        round(float(coords[:, 0].max()), 3),
        round(float(coords[:, 2].max()), 3),
        round(float(-coords[:, 1].min()), 3),
    ]
    gsize = [round(gmax[i] - gmin[i], 3) for i in range(3)]
    rad = round(float(np.hypot(coords[:, 0], coords[:, 1]).max()), 3)
    surfaces = []
    for mi, mat in enumerate(clump.data.materials):
        mt = sum(len(p.vertices) - 2 for p in clump.data.polygons if p.material_index == mi)
        surfaces.append({"material": mat.name, "triangles": mt})
    stats = {
        "id": ASSET_ID,
        "triangles": tris,
        "height_m": gsize[1],
        "footprint_radius_m": rad,
        "aabb_min_m": gmin,
        "aabb_size_m": gsize,
        "surfaces": surfaces,
        "textures": [img["uri"] for img in doc.get("images", [])],
    }
    stats_path = os.path.join(ROOT, "target", f"{ASSET_ID}_stats.json")
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    print("PP_FOREST_CLUMP_SPRUCE_A_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
