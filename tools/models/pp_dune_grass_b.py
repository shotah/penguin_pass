# SPDX-License-Identifier: CC0-1.0
"""Second dune-grass silhouette (`pp_dune_grass_b`) — taller, wind-laid marram fan.

Spec (`docs/courses/coast-kit.md`):
- Target height: 1.10 m above Z = 0; footprint ~1.05 m plan diameter.
- Buried skirt: -0.12 m stem collar, closed bottom.
- Triangle budget: 80-450 tris. Opaque 3D blades, zero alpha cards.
- Reuses `foliage_marram.png` read-only from `pp_dune_grass_a`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_dune_grass_b.py"
"""

from __future__ import annotations

import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_dune_grass_a as grass_a

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_dune_grass_b"
MARRAM_TEX = "foliage_marram.png"
BURIED_Z = -0.12
TARGET_HEIGHT_M = 1.10

# Wind combed toward +X (inland): leeward blades reach farther & droop lower;
# windward blades stay shorter and swept back across the crown.
WIND_PRIMARY = [
    (211.0, -18.0, 0.022, 1.06, 0.52, 0.118, 0.18, 0.42, 0.96),
    (223.0, 14.0, 0.026, 1.10, 0.54, 0.120, -0.16, 0.44, 1.00),
    (227.0, 48.0, 0.030, 0.98, 0.48, 0.112, 0.22, 0.36, 0.88),
    (229.0, -52.0, 0.028, 0.96, 0.46, 0.114, -0.20, 0.38, 0.90),
    (233.0, 96.0, 0.032, 0.84, 0.36, 0.106, 0.26, 0.30, 0.82),
    (239.0, -98.0, 0.034, 0.82, 0.35, 0.104, -0.24, 0.32, 0.80),
    (241.0, 152.0, 0.026, 0.72, 0.24, 0.102, 0.18, 0.22, 0.74),
    (251.0, -158.0, 0.024, 0.74, 0.26, 0.104, -0.16, 0.24, 0.76),
]

UPRIGHT_INNER = [
    (257.0, 6.0, 0.016, 0.88, 0.28, 0.108, 0.10, 0.22, 0.72),
    (263.0, 62.0, 0.018, 0.78, 0.24, 0.104, -0.12, 0.18, 0.66),
    (269.0, -58.0, 0.018, 0.80, 0.25, 0.104, 0.12, 0.20, 0.68),
    (271.0, 180.0, 0.015, 0.66, 0.16, 0.098, -0.10, 0.14, 0.58),
]

SEED_SPIKES = [
    (277.0, 8.0, 0.018, 0.70, 0.12, 0.38, 0.018),
    (281.0, -28.0, 0.016, 0.64, 0.10, 0.36, 0.017),
]


def build_grass_b(mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    grass_a.add_stem_skirt(bm, uv_layer, col_layer)

    for seed, yaw_deg, rad, height, reach, width, twist, droop, dry in WIND_PRIMARY:
        yaw = math.radians(yaw_deg + (grass_a.hash1(seed, 1.7) - 0.5) * 7.0)
        grass_a.add_marram_blade(
            bm, uv_layer, col_layer,
            base_xy=(math.cos(yaw) * rad, math.sin(yaw) * rad),
            azimuth=yaw, height=height, reach=reach, base_width=width,
            twist=twist, droop=droop, segments=3, dry_tip=dry,
            u_offset=grass_a.hash1(seed, 4.1) * 0.2,
        )

    for seed, yaw_deg, rad, height, reach, width, twist, droop, dry in UPRIGHT_INNER:
        yaw = math.radians(yaw_deg + (grass_a.hash1(seed, 2.3) - 0.5) * 9.0)
        grass_a.add_marram_blade(
            bm, uv_layer, col_layer,
            base_xy=(math.cos(yaw) * rad, math.sin(yaw) * rad),
            azimuth=yaw, height=height, reach=reach, base_width=width,
            twist=twist, droop=droop, segments=2, dry_tip=dry,
            u_offset=grass_a.hash1(seed, 5.3) * 0.2,
        )

    grass_a.TARGET_HEIGHT_M = TARGET_HEIGHT_M
    for seed, yaw_deg, rad, stem_h, lean, spike_len, spike_rad in SEED_SPIKES:
        yaw = math.radians(yaw_deg + (grass_a.hash1(seed, 3.1) - 0.5) * 6.0)
        grass_a.add_seed_spike(
            bm, uv_layer, col_layer,
            base_xy=(math.cos(yaw) * rad, math.sin(yaw) * rad),
            azimuth=yaw, stem_h=stem_h, lean=lean,
            spike_len=spike_len, spike_rad=spike_rad,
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

    grass_a.ASSET_ID = ASSET_ID
    # Reuse grass_a's reader with relaxed height/footprint bounds for grass_b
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
    assert 80 <= tris <= 450, f"{ASSET_ID}: tris={tris} outside 80-450"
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
    obj = build_grass_b(mat)
    export_and_verify(obj)
    print("PP_DUNE_GRASS_B_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
