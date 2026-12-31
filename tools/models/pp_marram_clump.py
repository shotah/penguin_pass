# SPDX-License-Identifier: CC0-1.0
"""Distant dune marram clump (`pp_marram_clump`) — low wind-shaved dune hummock.

Spec (`docs/courses/coast-kit.md`):
- Target height: 1.65 m above Z = 0; footprint ~2.40 m plan diameter.
- Buried skirt: -0.20 m merged mound, closed bottom.
- Triangle budget: 280-450 tris (top of grass band; opaque solid geometry).
- Parts: sand-mound skirt, three overlapping marram masses, windward shaved face,
  leeward taller arching blades, closed buried mound.
- Reuses `foliage_marram.png` read-only from `pp_dune_grass_a`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_marram_clump.py"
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

ASSET_ID = "pp_marram_clump"
MARRAM_TEX = "foliage_marram.png"
BURIED_Z = -0.20
TARGET_HEIGHT_M = 1.65


def add_marram_hummock(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    height: float,
    sides: int = 8,
    seed: float = 1.0,
) -> None:
    """Closed opaque wind-combed marram foliage hummock mound extending to BURIED_Z."""
    ring_bot: list[bmesh.types.BMVert] = []
    ring_mid: list[bmesh.types.BMVert] = []
    ring_top: list[bmesh.types.BMVert] = []

    for i in range(sides):
        a = (i / sides) * math.tau + seed * 0.4
        ca, sa = math.cos(a), math.sin(a)
        lobe = 1.0 + 0.16 * math.sin(a * 3.0 + seed) + 0.08 * math.cos(a * 2.0 - seed)
        # Windward (-X) shaved tight; leeward (+X) fuller & taller
        wind_x = (1.16 if ca > 0 else 0.78)
        r_b_x, r_b_y = rx * 0.96 * lobe * wind_x, ry * 0.96 * lobe
        r_m_x, r_m_y = rx * 1.06 * lobe * wind_x, ry * 1.02 * lobe
        r_t_x, r_t_y = rx * 0.56 * lobe * wind_x, ry * 0.54 * lobe

        z_mid = height * (0.42 + 0.14 * max(0.0, ca))
        z_top = height * (0.80 + 0.12 * max(0.0, ca))
        ring_bot.append(bm.verts.new(Vector((cx + ca * r_b_x, cy + sa * r_b_y, BURIED_Z))))
        ring_mid.append(bm.verts.new(Vector((cx + ca * r_m_x + 0.08, cy + sa * r_m_y, z_mid))))
        ring_top.append(bm.verts.new(Vector((cx + ca * r_t_x + 0.18, cy + sa * r_t_y, z_top))))

    v_peak = bm.verts.new(Vector((cx + 0.22, cy, height)))
    v_bot = bm.verts.new(Vector((cx, cy, BURIED_Z)))

    c_bot = grass_a.safe_vcol(grass_a.SKIRT, ao=0.86)
    c_mid = grass_a.safe_vcol(grass_a.MARRAM, ao=0.92)
    c_top = grass_a.safe_vcol(grass_a.MARRAM_LIT, ao=0.98)
    c_tip = grass_a.safe_vcol(grass_a.DRY_TIP, ao=1.02)

    faces: list[bmesh.types.BMFace] = []
    ctr = Vector((cx, cy, height * 0.35))
    for i in range(sides):
        j = (i + 1) % sides
        u0, u1 = i / sides, (i + 1) / sides
        # Lower skirt band
        q1 = (ring_bot[i], ring_bot[j], ring_mid[j], ring_mid[i])
        fc1 = (q1[0].co + q1[1].co + q1[2].co + q1[3].co) * 0.25
        faces.append(grass_a._add_face_outward(
            bm, q1, fc1 - ctr, uv_layer, col_layer,
            ((u0, 0.04), (u1, 0.04), (u1, 0.45), (u0, 0.45)),
            (c_bot, c_bot, c_mid, c_mid), smooth=True,
        ))
        # Upper mound band
        q2 = (ring_mid[i], ring_mid[j], ring_top[j], ring_top[i])
        fc2 = (q2[0].co + q2[1].co + q2[2].co + q2[3].co) * 0.25
        faces.append(grass_a._add_face_outward(
            bm, q2, fc2 - ctr + Vector((0, 0, 0.3)), uv_layer, col_layer,
            ((u0, 0.45), (u1, 0.45), (u1, 0.82), (u0, 0.82)),
            (c_mid, c_mid, c_top, c_top), smooth=True,
        ))
        # Sunlit dry crown cap
        t1 = (ring_top[i], ring_top[j], v_peak)
        faces.append(grass_a._add_face_outward(
            bm, t1, Vector((0, 0, 1)), uv_layer, col_layer,
            ((u0, 0.82), (u1, 0.82), (0.5, 0.99)),
            (c_top, c_top, c_tip), smooth=True,
        ))
        # Closed buried bottom cap
        t2 = (v_bot, ring_bot[j], ring_bot[i])
        faces.append(grass_a._add_face_outward(
            bm, t2, Vector((0, 0, -1)), uv_layer, col_layer,
            ((0.5, 0.02), (u1, 0.02), (u0, 0.02)),
            (c_bot, c_bot, c_bot), smooth=False,
        ))
    grass_a._ensure_outward(faces)


def build_marram_clump(mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # Three overlapping wind-combed marram masses forming a 2.40 m dune hummock
    add_marram_hummock(bm, uv_layer, col_layer, 0.12, 0.04, 0.90, 0.84, 1.26, sides=10, seed=1.4)
    add_marram_hummock(bm, uv_layer, col_layer, -0.46, 0.38, 0.70, 0.65, 0.98, sides=8, seed=3.1)
    add_marram_hummock(bm, uv_layer, col_layer, 0.38, -0.42, 0.72, 0.66, 1.08, sides=8, seed=5.7)

    # 10 heroic leeward arching marram blades crowning the clump to TARGET_HEIGHT_M (1.65 m)
    crown_blades = [
        (301.0, 8.0, 0.18, 0.02, 1.64, 0.72, 0.22, 0.18, 0.42, 0.96),
        (307.0, -24.0, 0.24, -0.26, 1.56, 0.68, 0.21, -0.18, 0.40, 0.92),
        (311.0, 38.0, 0.08, 0.24, 1.52, 0.64, 0.20, 0.20, 0.38, 0.90),
        (313.0, -58.0, 0.16, -0.34, 1.38, 0.58, 0.19, -0.16, 0.36, 0.84),
        (317.0, 74.0, -0.22, 0.32, 1.34, 0.52, 0.19, 0.18, 0.34, 0.82),
        (331.0, 140.0, -0.38, 0.18, 1.18, 0.42, 0.18, -0.14, 0.28, 0.78),
        (337.0, -135.0, -0.28, -0.24, 1.22, 0.44, 0.18, 0.14, 0.30, 0.80),
        (347.0, -4.0, -0.05, 0.08, 1.58, 0.56, 0.20, -0.12, 0.32, 0.94),
        (353.0, 22.0, -0.12, -0.14, 1.48, 0.58, 0.20, 0.15, 0.34, 0.88),
        (359.0, -40.0, 0.32, 0.12, 1.44, 0.54, 0.19, -0.15, 0.34, 0.86),
    ]
    for seed, yaw_deg, bx, by, height, reach, width, twist, droop, dry in crown_blades:
        yaw = math.radians(yaw_deg)
        grass_a.add_marram_blade(
            bm, uv_layer, col_layer,
            base_xy=(bx, by), azimuth=yaw, height=height, reach=reach,
            base_width=width, twist=twist, droop=droop, segments=2,
            dry_tip=dry, u_offset=grass_a.hash1(seed, 4.1) * 0.2, base_z=0.10,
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
    obj = build_marram_clump(mat)
    export_and_verify(obj)
    print("PP_MARRAM_CLUMP_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
