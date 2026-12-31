# SPDX-License-Identifier: CC0-1.0
"""Second distant marram clump (`pp_marram_clump_b`) — wide elongated wind-swept dune drift.

Follows `.cursor/rules/wind-blown-flora.mdc`:
- Prevailing wind from -X toward +X: wider double-mound leeward drift with combed blades.
- Height: 1.35 m above Z = 0; buried mound -0.20 m; 280-450 tris.
- Reuses `foliage_marram.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_marram_clump_b.py"
"""

from __future__ import annotations

import json
import math
import os
import sys

import bmesh
import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_dune_grass_a as grass_a
import pp_marram_clump as clump_a

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_marram_clump_b"
MARRAM_TEX = "foliage_marram.png"
BURIED_Z = -0.20
TARGET_HEIGHT_M = 1.35


def build_marram_clump_b(mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # Elongated double-hummock wind drift aligned along +X (2.9 m wide, lower 1.35 m profile)
    clump_a.add_marram_hummock(bm, uv_layer, col_layer, -0.42, -0.18, 0.92, 0.68, 0.98, sides=9, seed=2.7)
    clump_a.add_marram_hummock(bm, uv_layer, col_layer, 0.48, 0.16, 1.05, 0.72, 1.12, sides=9, seed=4.9)
    clump_a.add_marram_hummock(bm, uv_layer, col_layer, 0.05, -0.44, 0.66, 0.56, 0.84, sides=7, seed=7.1)

    # 10 leeward-combed crowning marram blades streaming +X
    crown_blades = [
        (501.0, 4.0, 0.42, 0.14, 1.34, 0.76, 0.22, 0.14, 0.42, 0.96),
        (503.0, -18.0, 0.35, -0.20, 1.28, 0.72, 0.21, -0.16, 0.40, 0.92),
        (509.0, 26.0, 0.22, 0.30, 1.24, 0.68, 0.20, 0.16, 0.38, 0.90),
        (521.0, -10.0, -0.35, -0.16, 1.22, 0.68, 0.21, -0.14, 0.38, 0.88),
        (523.0, 16.0, -0.42, 0.12, 1.16, 0.64, 0.20, 0.14, 0.36, 0.86),
        (541.0, -34.0, -0.12, -0.38, 1.08, 0.58, 0.19, -0.14, 0.34, 0.82),
        (547.0, 40.0, -0.25, 0.28, 1.06, 0.56, 0.19, 0.16, 0.34, 0.80),
        (557.0, 0.0, 0.04, 0.02, 1.30, 0.66, 0.21, -0.10, 0.36, 0.94),
        (563.0, -24.0, 0.58, -0.05, 1.18, 0.66, 0.20, 0.12, 0.38, 0.92),
        (569.0, 14.0, 0.52, 0.26, 1.20, 0.68, 0.20, -0.12, 0.38, 0.90),
    ]
    for seed, yaw_deg, bx, by, height, reach, width, twist, droop, dry in crown_blades:
        yaw = math.radians(yaw_deg)
        grass_a.add_marram_blade(
            bm, uv_layer, col_layer,
            base_xy=(bx, by), azimuth=yaw, height=height, reach=reach,
            base_width=width, twist=twist, droop=droop, segments=2,
            dry_tip=dry, u_offset=grass_a.hash1(seed, 4.1) * 0.2, base_z=0.08,
        )

    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY")
    z_max = max(v.co.z for v in bm.verts)
    if z_max > 0.1:
        sz = TARGET_HEIGHT_M / z_max
        for v in bm.verts:
            if v.co.z > 0.0:
                v.co.z *= sz

    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


def export_and_verify(obj: bpy.types.Object) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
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
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
    )
    try:
        bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_all_vertex_colors", None)
        bpy.ops.export_scene.gltf(**kw)

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        img["uri"] = f"../textures/{MARRAM_TEX}"
        img["name"] = MARRAM_TEX
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    for mat in doc.get("materials", []):
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.88
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        mat["name"] = "Foliage_Marram"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    prim = doc["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]
    pos = grass_a._read_vec3(doc, blob, attrs["POSITION"])
    idx = grass_a._read_indices(doc, blob, prim["indices"])
    tris = len(idx) // 3
    mn = [min(p[k] for p in pos) for k in range(3)]
    mx = [max(p[k] for p in pos) for k in range(3)]
    max_r = max(math.hypot(p[0], p[2]) for p in pos)
    assert 280 <= tris <= 450, f"{ASSET_ID}: tris={tris} outside 280-450"
    assert abs(mn[1] - BURIED_Z) <= 0.02, f"{ASSET_ID}: y_min={mn[1]}"
    assert abs(mx[1] - TARGET_HEIGHT_M) <= 0.05, f"{ASSET_ID}: height={mx[1]}"
    stats = {
        "id": ASSET_ID,
        "triangles": tris,
        "height_m": round(mx[1] - mn[1], 3),
        "above_ground_m": round(mx[1], 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(v, 3) for v in mn],
        "aabb_size_m": [round(mx[k] - mn[k], 3) for k in range(3)],
    }
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    return stats


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tex_path = os.path.join(TEX_DIR, MARRAM_TEX)
    assert os.path.isfile(tex_path), f"Missing {tex_path}"
    mat = grass_a.make_marram_mat(tex_path)
    obj = build_marram_clump_b(mat)
    export_and_verify(obj)
    print("PP_MARRAM_CLUMP_B_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
