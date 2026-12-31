# SPDX-License-Identifier: CC0-1.0
"""Small open tide skiff (`pp_boat_skiff`) — lapstrake coastal skiff.

Spec (`docs/courses/coast-kit.md`):
- Target height: 1.35 m above Z = 0 waterline datum (including bow post / stowed oar).
- Target footprint: 4.40 m length (Y), 1.55 m beam (X).
- Buried keel to Z = -0.45 m below waterline datum (`origin_at_base: false`).
- Triangle budget: 800-2,000 tris.
- Parts: buried keel, lapstrake hull, gunwale rub-rail, two thwarts, bow seat,
  floorboards, ribs, bow stem post, stern transom, oarlocks & resting wooden oars.
- Reuses `wood_coast_hull.png`, `wood_coast_weathered.png`, `mat_forged_iron.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_boat_skiff.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_boat_fishing as fish

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_boat_skiff"
LENGTH_M = 4.40
BEAM_M = 1.55
HEIGHT_M = 1.35
KEEL_Z0 = -0.45
TRI_MIN = 800
TRI_MAX = 2000

MAT_HULL = 0
MAT_WOOD = 1
MAT_IRON = 2


def _skiff_half_beam(s: float) -> float:
    s = max(0.0, min(1.0, s))
    if s < 0.14:
        return fish.lerp(0.46, 0.72, s / 0.14)
    if s < 0.58:
        t = (s - 0.14) / 0.44
        return 0.72 + 0.055 * math.sin(t * math.pi)
    t = max(0.0, min(1.0, (s - 0.58) / 0.42))
    return max(0.035, 0.72 * (max(0.0, 1.0 - t) ** 1.28))


def _skiff_sheer_z(s: float) -> float:
    return 0.52 + 0.14 * ((1.0 - s) ** 2.0) + 0.28 * (s ** 2.1)


def make_materials() -> list[bpy.types.Material]:
    tex_map = {
        "hull": os.path.join(TEX_DIR, fish.HULL_TEX),
        "wood": os.path.join(TEX_DIR, fish.WOOD_TEX),
        "iron": os.path.join(TEX_DIR, fish.IRON_TEX),
    }
    for k, p in tex_map.items():
        assert os.path.isfile(p), f"missing {k}: {p}"
    defs = [
        ("Coast_SkiffHull", "hull", 0.78, 0.0),
        ("Coast_SkiffWood", "wood", 0.82, 0.0),
        ("Coast_SkiffIron", "iron", 0.50, 0.68),
    ]
    mats = []
    for name, key, rough, metal in defs:
        mat = bpy.data.materials.new(name=name)
        mat.use_backface_culling = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(tex_map[key], check_existing=True)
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
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


def build_skiff(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    n_len = 16
    half_l = LENGTH_M * 0.5  # 2.20 m
    wall_t = 0.065
    rings: list[list[bmesh.types.BMVert]] = []
    ys: list[float] = []

    for i in range(n_len + 1):
        s = i / n_len
        y = -half_l + s * LENGTH_M
        ys.append(y)
        hb = _skiff_half_beam(s)
        sz = _skiff_sheer_z(s)
        chine_x = hb * 0.80
        chine_z = fish.lerp(-0.10, 0.04, s ** 1.8)
        bilge_x = hb * 0.42
        bilge_z = fish.lerp(-0.34, -0.18, s ** 2.0)
        keel_z = fish.lerp(KEEL_Z0, -0.26, s ** 2.5)
        keel_x = max(0.025, hb * 0.06)
        floor_z = -0.14 + 0.16 * (s ** 2.2)
        in_hb = max(0.015, hb - wall_t)

        pts = [
            Vector((-hb, y, sz)),
            Vector((-chine_x, y, chine_z)),
            Vector((-bilge_x, y, bilge_z)),
            Vector((-keel_x, y, keel_z)),
            Vector((keel_x, y, keel_z)),
            Vector((bilge_x, y, bilge_z)),
            Vector((chine_x, y, chine_z)),
            Vector((hb, y, sz)),
            Vector((in_hb, y, sz)),
            Vector((in_hb * 0.82, y, floor_z)),
            Vector((-in_hb * 0.82, y, floor_z)),
            Vector((-in_hb, y, sz)),
        ]
        rings.append([bm.verts.new(p) for p in pts])

    n_ring = len(rings[0])
    faces: list[bmesh.types.BMFace] = []
    for i in range(n_len):
        r0, r1 = rings[i], rings[i + 1]
        for k in range(n_ring):
            kn = (k + 1) % n_ring
            f = bm.faces.new([r0[k], r0[kn], r1[kn], r1[k]])
            f.material_index = MAT_HULL if k <= 6 else MAT_WOOD
            f.smooth = True
            faces.append(f)
    f_stern = bm.faces.new(list(reversed(rings[0])))
    f_stern.material_index = MAT_HULL
    f_stern.smooth = False
    faces.append(f_stern)
    f_bow = bm.faces.new(rings[-1])
    f_bow.material_index = MAT_HULL
    f_bow.smooth = False
    faces.append(f_bow)
    fish._ensure_outward(faces)

    for f in faces:
        n = f.normal
        m = f.material_index
        for lp in f.loops:
            p = lp.vert.co
            lp[uv_layer].uv = fish._world_uv(p, n, m)
            if m == MAT_HULL:
                # Warm seafoam-teal upper hull & terracotta-cream belly (all sRGB >= 0.60)
                if p.z < 0.02:
                    lp[col_layer] = (0.86, 0.72, 0.62, 1.0)
                else:
                    lp[col_layer] = (0.64, 0.84, 0.82, 1.0)
            else:
                lp[col_layer] = fish.ao_lin(0.86, warm=0.08)

    c_wood_lo = fish.ao_lin(0.74, warm=0.06)
    c_wood_hi = fish.ao_lin(0.94, warm=0.08)
    c_iron_lo = fish.ao_lin(0.62, cool=0.14)
    c_iron_hi = fish.ao_lin(0.84, cool=0.08)

    # Buried keel skeg (reaches exact KEEL_Z0 = -0.45 m)
    fish.add_solid_box(bm, uv_layer, col_layer, -0.045, 0.045, -2.10, 1.75, KEEL_Z0, -0.22, MAT_WOOD, c_wood_lo, c_wood_hi)

    # Gunwale rub-rails
    for i in range(n_len):
        s0, s1 = i / n_len, (i + 1) / n_len
        for side in (-1.0, 1.0):
            p0 = Vector((side * (_skiff_half_beam(s0) + 0.015), ys[i], _skiff_sheer_z(s0) - 0.02))
            p1 = Vector((side * (_skiff_half_beam(s1) + 0.015), ys[i + 1], _skiff_sheer_z(s1) - 0.02))
            fish.add_cylinder(bm, uv_layer, col_layer, p0, p1, 0.032, 0.032, 6, MAT_WOOD, c_wood_lo, c_wood_hi)

    # Two rowing thwarts + stern bench + bow triangular deck + slatted floorboards
    for ty, hw in ((-0.75, 0.64), (0.35, 0.66)):
        fish.add_solid_box(bm, uv_layer, col_layer, -hw, hw, ty - 0.14, ty + 0.14, 0.24, 0.29, MAT_WOOD, c_wood_lo, c_wood_hi)
    fish.add_solid_box(bm, uv_layer, col_layer, -0.46, 0.46, -2.06, -1.62, 0.28, 0.34, MAT_WOOD, c_wood_lo, c_wood_hi)
    fish.add_solid_box(bm, uv_layer, col_layer, -0.34, 0.34, 1.28, 1.78, 0.38, 0.44, MAT_WOOD, c_wood_lo, c_wood_hi)
    for fx in (-0.28, -0.10, 0.10, 0.28):
        fish.add_solid_box(bm, uv_layer, col_layer, fx - 0.06, fx + 0.06, -1.55, 1.05, -0.12, -0.07, MAT_WOOD, c_wood_lo, c_wood_hi)

    # Interior ribs
    for ry in (-1.30, -0.50, 0.10, 0.70, 1.25):
        s_r = (ry + half_l) / LENGTH_M
        hb = _skiff_half_beam(s_r) - 0.08
        sz = _skiff_sheer_z(s_r) - 0.03
        for side in (-1.0, 1.0):
            fish.add_solid_box(bm, uv_layer, col_layer, side * hb - 0.02, side * hb + 0.02, ry - 0.02, ry + 0.02, -0.10, sz, MAT_WOOD, c_wood_lo, c_wood_hi)

    # Bow mooring stem post & iron ring + oarlocks + pair of resting wooden oars (reaching HEIGHT_M = 1.35 m)
    fish.add_cylinder(bm, uv_layer, col_layer, Vector((0.0, 2.02, 0.55)), Vector((0.0, 2.08, 1.12)), 0.055, 0.042, 8, MAT_WOOD, c_wood_lo, c_wood_hi)
    fish.add_cylinder(bm, uv_layer, col_layer, Vector((0.0, 2.06, 1.08)), Vector((0.0, 2.08, 1.18)), 0.045, 0.045, 6, MAT_IRON, c_iron_lo, c_iron_hi)
    # Oarlocks
    for side in (-1.0, 1.0):
        fish.add_cylinder(bm, uv_layer, col_layer, Vector((side * 0.74, -0.05, 0.50)), Vector((side * 0.74, -0.05, 0.66)), 0.024, 0.024, 6, MAT_IRON, c_iron_lo, c_iron_hi)
    # Resting oar angled across thwarts + upright boat hook / mast stub hitting exact 1.35 m silhouette
    fish.add_cylinder(bm, uv_layer, col_layer, Vector((-0.36, -1.65, 0.34)), Vector((0.18, 1.55, 0.54)), 0.026, 0.024, 6, MAT_WOOD, c_wood_lo, c_wood_hi)
    fish.add_solid_box(bm, uv_layer, col_layer, -0.44, -0.28, -1.96, -1.45, 0.30, 0.36, MAT_WOOD, c_wood_lo, c_wood_hi)
    fish.add_cylinder(bm, uv_layer, col_layer, Vector((0.28, -1.55, 0.34)), Vector((-0.14, 1.62, 0.56)), 0.026, 0.024, 6, MAT_WOOD, c_wood_lo, c_wood_hi)
    # Short stepped gaff/lantern post at bow seat reaching exact 1.35 m
    fish.add_cylinder(bm, uv_layer, col_layer, Vector((0.0, 1.52, 0.40)), Vector((0.0, 1.52, HEIGHT_M)), 0.038, 0.026, 8, MAT_WOOD, c_wood_lo, c_wood_hi)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for mat in mats:
        mesh.materials.append(mat)
    for poly in mesh.polygons:
        poly.use_smooth = True

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(44.0)
    mod.use_edge_sharp = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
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
        export_texture_dir="../textures",
        export_keep_originals=True,
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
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
        raw = ((img.get("name") or "") + " " + old).lower()
        fname = fish.IRON_TEX if "iron" in raw else (fish.WOOD_TEX if "weathered" in raw else fish.HULL_TEX)
        img["uri"] = f"../textures/{fname}"
        img["name"] = fname
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["roughnessFactor"] = 0.50 if "Iron" in mat.get("name", "") else 0.80
        pbr["metallicFactor"] = 0.68 if "Iron" in mat.get("name", "") else 0.0
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    mn, mx = [math.inf] * 3, [-math.inf] * 3
    tris, min_c0, max_r = 0, math.inf, 0.0
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "COLOR_0" in attrs and "COLOR_1" not in attrs
        p_acc = doc["accessors"][attrs["POSITION"]]
        p_bv = doc["bufferViews"][p_acc["bufferView"]]
        st = p_bv.get("byteOffset", 0) + p_acc.get("byteOffset", 0)
        stride = p_bv.get("byteStride") or 12
        for i in range(p_acc["count"]):
            x, y, z = struct.unpack_from("<3f", blob, st + i * stride)
            mn = [min(mn[k], v) for k, v in enumerate((x, y, z))]
            mx = [max(mx[k], v) for k, v in enumerate((x, y, z))]
            max_r = max(max_r, math.hypot(x, z))
        c_acc = doc["accessors"][attrs["COLOR_0"]]
        c_bv = doc["bufferViews"][c_acc["bufferView"]]
        cs = c_bv.get("byteOffset", 0) + c_acc.get("byteOffset", 0)
        comps = 4 if c_acc["type"] == "VEC4" else 3
        ctype = c_acc["componentType"]
        fmt, div, bsz = {5123: ("H", 65535.0, 2), 5126: ("f", 1.0, 4), 5121: ("B", 255.0, 1)}[ctype]
        cstride = c_bv.get("byteStride") or (comps * bsz)
        for i in range(c_acc["count"]):
            vals = struct.unpack_from(f"<{comps}{fmt}", blob, cs + i * cstride)
            min_c0 = min(min_c0, vals[0] / div, vals[1] / div, vals[2] / div)
        tris += doc["accessors"][prim["indices"]]["count"] // 3

    assert TRI_MIN <= tris <= TRI_MAX, f"{ASSET_ID}: tris={tris} outside [{TRI_MIN}..{TRI_MAX}]"
    assert min_c0 >= 0.27, f"{ASSET_ID}: COLOR_0 linear min {min_c0:.4f} < 0.27"
    assert abs(mn[1] - KEEL_Z0) <= 0.04, f"{ASSET_ID}: min_y={mn[1]:.3f}"
    assert abs(mx[1] - HEIGHT_M) <= 0.05, f"{ASSET_ID}: max_y={mx[1]:.3f}"
    stats = {
        "id": ASSET_ID,
        "triangles": tris,
        "height_m": round(mx[1] - mn[1], 3),
        "above_ground_m": round(mx[1], 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(v, 3) for v in mn],
        "aabb_size_m": [round(mx[k] - mn[k], 3) for k in range(3)],
        "min_color0_lin": round(min_c0, 3),
    }
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    return stats


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = make_materials()
    obj = build_skiff(mats)
    export_and_verify(obj)
    print("PP_BOAT_SKIFF_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
