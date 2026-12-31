# SPDX-License-Identifier: CC0-1.0
"""Final pass: Warm terrace-stone wine-village fountain (`pp_vineyard_fountain`).

Mediterranean piazza trough & arched water pillar for `vineyard_village` and
`vineyard_church`:
- Height `1.85 m` above Z = 0, footprint `2.40 x 1.70 m` (radius `<= 1.50 m`).
- Stepped chamfered terrace-stone plinth buried to `Z = -1.00 m` for hillside
  squares (`origin_at_base: false`, `lift_m: 0.0`).
- Carved stone trough walls with overhanging moulded coping lip, corner
  chamfers, recessed cool turquoise-slate water surface, forged-iron bucket
  rest bars, arched stone back-stele with cornice cap & carved stone finial
  sphere, and forged-iron spout pipe & scroll collar.
- Reuses `stone_terrace_ashlar.png` and `mat_forged_iron.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_vineyard_fountain.py"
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

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
TARGET_DIR = os.path.join(ROOT, "target")

ASSET_ID = "pp_vineyard_fountain"
STONE_TEX = "stone_terrace_ashlar.png"
IRON_TEX = "mat_forged_iron.png"

FOOT_Z0 = -1.00
HEIGHT_TOP = 1.85

MAT_STONE = 0
MAT_IRON = 1
MAT_WATER = 2


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def col_rgba(srgb: tuple[float, float, float]) -> tuple[float, float, float, float]:
    # Blender bmesh color layer stores sRGB and converts to linear on glTF export.
    r = max(0.62, min(1.0, srgb[0]))
    g = max(0.62, min(1.0, srgb[1]))
    b = max(0.62, min(1.0, srgb[2]))
    return (r, g, b, 1.0)


def make_materials(stone_path: str, iron_path: str):
    def _tex_mat(name: str, path: str, rough: float, metal: float = 0.0):
        mat = bpy.data.materials.new(name=name)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(path, check_existing=True)
        img.colorspace_settings.name = "sRGB"
        tex.image = img
        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "COLOR_0"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mix.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        return mat

    water = bpy.data.materials.new(name="Water_Basin")
    water.use_nodes = True
    nt = water.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    vcol = nt.nodes.new("ShaderNodeVertexColor")
    vcol.layer_name = "COLOR_0"
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    mix.inputs["A"].default_value = (srgb_to_lin(0.26), srgb_to_lin(0.56), srgb_to_lin(0.60), 1.0)
    nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.18
    bsdf.inputs["Metallic"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    return (
        _tex_mat("Stone_Terrace", stone_path, 0.80, 0.0),
        _tex_mat("Iron_Fountain", iron_path, 0.48, 0.72),
        water,
    )


def _add_chamfered_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    chamfer: float = 0.04,
    c_bot=(0.76, 0.74, 0.70),
    c_top=(0.95, 0.93, 0.88),
    uv_scale: float = 0.6,
) -> None:
    res = bmesh.ops.create_cube(bm, size=1.0)
    verts = res["verts"]
    cx, cy, cz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
    sx, sy, sz = (x1 - x0), (y1 - y0), (z1 - z0)
    for v in verts:
        v.co.x = cx + v.co.x * sx
        v.co.y = cy + v.co.y * sy
        v.co.z = cz + v.co.z * sz
    edges = list({e for v in verts for e in v.link_edges})
    if chamfer > 0.002:
        bmesh.ops.bevel(
            bm,
            geom=edges,
            offset=min(chamfer, min(sx, sy, sz) * 0.35),
            offset_type="OFFSET",
            segments=1,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
    # Paint newly created faces around bounding box
    eps = 0.015
    for f in bm.faces:
        c = f.calc_center_median()
        if (x0 - eps <= c.x <= x1 + eps) and (y0 - eps <= c.y <= y1 + eps) and (z0 - eps <= c.z <= z1 + eps):
            if f.material_index == 0 and mat_idx != 0:
                f.material_index = mat_idx
            elif mat_idx == 0 and len(f.loops) > 0:
                pass
            f.material_index = mat_idx
            f.smooth = True
            f.normal_update()
            n = f.normal
            for loop in f.loops:
                p = loop.vert.co
                if abs(n.z) > 0.7:
                    loop[uv_layer].uv = (p.x * uv_scale, p.y * uv_scale)
                elif abs(n.y) > 0.7:
                    loop[uv_layer].uv = (p.x * uv_scale, p.z * uv_scale)
                else:
                    loop[uv_layer].uv = (p.y * uv_scale, p.z * uv_scale)
                t = clamp01((p.z - FOOT_Z0) / (HEIGHT_TOP - FOOT_Z0))
                col = (lerp(c_bot[0], c_top[0], t), lerp(c_bot[1], c_top[1], t), lerp(c_bot[2], c_top[2], t))
                loop[col_layer] = col_rgba(col)


def _add_cylinder(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    r0: float,
    r1: float,
    sides: int,
    mat_idx: int,
    color=(0.82, 0.80, 0.78),
) -> None:
    axis = p1 - p0
    length = axis.length
    z_dir = axis / length
    ref = Vector((0.0, 0.0, 1.0)) if abs(z_dir.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    x_dir = ref.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()

    ring0 = []
    ring1 = []
    for i in range(sides):
        ang = (i / sides) * math.tau
        ca, sa = math.cos(ang), math.sin(ang)
        ring0.append(bm.verts.new(p0 + x_dir * (ca * r0) + y_dir * (sa * r0)))
        ring1.append(bm.verts.new(p1 + x_dir * (ca * r1) + y_dir * (sa * r1)))

    c0 = bm.verts.new(p0)
    c1 = bm.verts.new(p1)
    faces = []
    for i in range(sides):
        ni = (i + 1) % sides
        faces.append(bm.faces.new((ring0[i], ring0[ni], ring1[ni], ring1[i])))
        faces.append(bm.faces.new((ring0[ni], ring0[i], c0)))
        faces.append(bm.faces.new((ring1[i], ring1[ni], c1)))

    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        for loop in f.loops:
            p = loop.vert.co
            loop[uv_layer].uv = (p.x * 1.2, p.z * 1.2)
            loop[col_layer] = col_rgba(color)


def _add_finial_sphere(bm: bmesh.types.BMesh, uv_layer, col_layer, center: Vector, radius: float) -> None:
    res = bmesh.ops.create_icosphere(bm, subdivisions=2, radius=radius)
    for v in res["verts"]:
        v.co += center
    vset = set(res["verts"])
    for f in bm.faces:
        if all(v in vset for v in f.verts):
            f.material_index = MAT_STONE
            f.smooth = True
            for loop in f.loops:
                p = loop.vert.co
                loop[uv_layer].uv = (p.x * 0.8, p.z * 0.8)
                t = clamp01((p.z - (center.z - radius)) / (2.0 * radius))
                loop[col_layer] = col_rgba((lerp(0.80, 0.98, t), lerp(0.78, 0.96, t), lerp(0.72, 0.90, t)))


def build_fountain(stone_mat, iron_mat, water_mat) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("COLOR_0")

    # 1) Buried footing & stepped stone base plinth (footprint 2.40 x 1.70 m)
    _add_chamfered_box(bm, uv_layer, col_layer, -1.18, 1.18, -0.82, 0.82, FOOT_Z0, 0.14, MAT_STONE, 0.04, (0.64, 0.62, 0.58), (0.86, 0.83, 0.78))
    _add_chamfered_box(bm, uv_layer, col_layer, -1.06, 1.06, -0.72, 0.72, 0.12, 0.30, MAT_STONE, 0.035, (0.74, 0.72, 0.68), (0.90, 0.88, 0.82))

    # 2) Trough walls forming recessed rectangular basin (front at +Y, back stele at -Y)
    wall_t = 0.18
    # Front wall (+Y)
    _add_chamfered_box(bm, uv_layer, col_layer, -1.00, 1.00, 0.44, 0.66, 0.28, 0.84, MAT_STONE, 0.03)
    # Back wall (-Y)
    _add_chamfered_box(bm, uv_layer, col_layer, -1.00, 1.00, -0.66, -0.44, 0.28, 0.84, MAT_STONE, 0.03)
    # Left & right side walls
    _add_chamfered_box(bm, uv_layer, col_layer, -1.00, -0.78, -0.46, 0.46, 0.28, 0.84, MAT_STONE, 0.03)
    _add_chamfered_box(bm, uv_layer, col_layer, 0.78, 1.00, -0.46, 0.46, 0.28, 0.84, MAT_STONE, 0.03)

    # Moulded overhanging coping rim around trough top
    _add_chamfered_box(bm, uv_layer, col_layer, -1.08, 1.08, 0.40, 0.72, 0.82, 0.94, MAT_STONE, 0.03)
    _add_chamfered_box(bm, uv_layer, col_layer, -1.08, 1.08, -0.72, -0.40, 0.82, 0.94, MAT_STONE, 0.03)
    _add_chamfered_box(bm, uv_layer, col_layer, -1.08, -0.74, -0.42, 0.42, 0.82, 0.94, MAT_STONE, 0.03)
    _add_chamfered_box(bm, uv_layer, col_layer, 0.74, 1.08, -0.42, 0.42, 0.82, 0.94, MAT_STONE, 0.03)

    # 3) Basin water surface (opaque cool turquoise-slate)
    _add_chamfered_box(bm, uv_layer, col_layer, -0.80, 0.80, -0.46, 0.46, 0.68, 0.76, MAT_WATER, 0.0, (0.78, 0.88, 0.92), (0.94, 0.98, 1.00))

    # 4) Sculpted back water pillar / stele rising on -Y center
    _add_chamfered_box(bm, uv_layer, col_layer, -0.34, 0.34, -0.74, -0.34, 0.26, 1.48, MAT_STONE, 0.04)
    # Cornice cap & stepped pediment
    _add_chamfered_box(bm, uv_layer, col_layer, -0.44, 0.44, -0.80, -0.28, 1.46, 1.60, MAT_STONE, 0.035)
    _add_chamfered_box(bm, uv_layer, col_layer, -0.24, 0.24, -0.68, -0.40, 1.58, 1.66, MAT_STONE, 0.02)
    # Carved stone finial sphere reaching HEIGHT_TOP = 1.85 m
    _add_finial_sphere(bm, uv_layer, col_layer, Vector((0.0, -0.54, 1.74)), 0.11)

    # 5) Forged-iron spout, medallion collar, and bucket-rest grate bars
    _add_cylinder(bm, uv_layer, col_layer, Vector((0.0, -0.36, 1.24)), Vector((0.0, -0.30, 1.24)), 0.09, 0.08, 8, MAT_IRON, (0.68, 0.70, 0.74))
    _add_cylinder(bm, uv_layer, col_layer, Vector((0.0, -0.32, 1.24)), Vector((0.0, -0.02, 1.21)), 0.038, 0.032, 8, MAT_IRON, (0.72, 0.74, 0.78))
    _add_cylinder(bm, uv_layer, col_layer, Vector((0.0, -0.04, 1.22)), Vector((0.0, 0.02, 1.12)), 0.032, 0.026, 8, MAT_IRON, (0.70, 0.72, 0.76))
    # Two forged-iron bucket-rest bars spanning the basin under the spout
    for bx in (-0.18, 0.18):
        _add_cylinder(bm, uv_layer, col_layer, Vector((bx, -0.46, 0.85)), Vector((bx, 0.46, 0.85)), 0.020, 0.020, 6, MAT_IRON, (0.68, 0.70, 0.74))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.triangulate(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    mesh.materials.append(stone_mat)
    mesh.materials.append(iron_mat)
    mesh.materials.append(water_mat)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    # Selective sharp creases on hard architectural edges
    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.split_angle = math.radians(44.0)
    mod.use_edge_angle = True
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.export_scene.gltf(
        filepath=path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_vertex_color="ACTIVE",
        export_materials="EXPORT",
        export_yup=True,
        export_image_format="AUTO",
        export_texture_dir="../textures",
        export_keep_originals=True,
    )
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        name = os.path.basename(img.get("uri", "")).lower()
        if "stone" in name:
            img["uri"] = f"../textures/{STONE_TEX}"
        elif "iron" in name:
            img["uri"] = f"../textures/{IRON_TEX}"
    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        mname = mat.get("name", "")
        if "Iron" in mname:
            pbr["metallicFactor"] = 0.72
            pbr["roughnessFactor"] = 0.48
        elif "Water" in mname:
            pbr["metallicFactor"] = 0.0
            pbr["roughnessFactor"] = 0.18
        else:
            pbr["metallicFactor"] = 0.0
            pbr["roughnessFactor"] = 0.80
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


def _read_accessor(doc: dict, blob: bytes, index: int):
    acc = doc["accessors"][index]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    atype, ctype = acc["type"], acc["componentType"]
    if atype == "VEC3" and ctype == 5126:
        stride = bv.get("byteStride") or 12
        return [struct.unpack_from("<3f", blob, start + i * stride) for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5123:
        stride = bv.get("byteStride") or 2
        return [struct.unpack_from("<H", blob, start + i * stride)[0] for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5125:
        stride = bv.get("byteStride") or 4
        return [struct.unpack_from("<I", blob, start + i * stride)[0] for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5126:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 4)
        return [struct.unpack_from(f"<{comps}f", blob, start + i * stride) for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5123:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 2)
        return [tuple(v / 65535.0 for v in struct.unpack_from(f"<{comps}H", blob, start + i * stride)) for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5121:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or comps
        return [tuple(v / 255.0 for v in struct.unpack_from(f"<{comps}B", blob, start + i * stride)) for i in range(acc["count"])]
    raise RuntimeError(f"unsupported accessor {atype} {ctype}")


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    max_r = 0.0
    tris = 0
    c0_min, c0_max = 1.0, 0.0
    surfaces = []
    mats = [m.get("name", "") for m in doc.get("materials", [])]
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "COLOR_0" in attrs
        positions = _read_accessor(doc, blob, attrs["POSITION"])
        indices = _read_accessor(doc, blob, prim["indices"])
        colors = _read_accessor(doc, blob, attrs["COLOR_0"])
        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))
        for c in colors:
            c0_min = min(c0_min, min(c[:3]))
            c0_max = max(c0_max, max(c[:3]))
        ptris = len(indices) // 3
        tris += ptris
        surfaces.append({"material": mats[prim["material"]], "triangles": ptris})
    assert c0_min >= 0.27, f"COLOR_0 floor {c0_min:.4f}"
    assert abs(mins[1] - FOOT_Z0) < 0.05, f"buried depth {mins[1]:.3f}"
    stats = {
        "id": ASSET_ID,
        "triangles": tris,
        "aabb_min_m": [round(v, 3) for v in mins],
        "aabb_max_m": [round(v, 3) for v in maxs],
        "aabb_size_m": [round(maxs[i] - mins[i], 3) for i in range(3)],
        "height_m": round(maxs[1] - mins[1], 3),
        "height_above_m": round(maxs[1], 3),
        "buried_m": round(mins[1], 3),
        "footprint_radius_m": round(max_r, 3),
        "c0_linear_min": round(c0_min, 4),
        "c0_linear_max": round(c0_max, 4),
        "surfaces": surfaces,
        "textures": [i.get("uri", "") for i in doc.get("images", [])],
    }
    os.makedirs(TARGET_DIR, exist_ok=True)
    with open(os.path.join(TARGET_DIR, f"{ASSET_ID}_stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")
    return stats


def render_preview(obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x = 960
    scene.render.resolution_y = 640

    sun_d = bpy.data.lights.new("Sun", type="SUN")
    sun_d.energy = 3.0
    sun_d.color = (1.0, 0.95, 0.85)
    sun_o = bpy.data.objects.new("Sun", sun_d)
    sun_o.rotation_euler = Vector((-0.5, -0.5, -0.7)).normalized().to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(sun_o)

    bpy.ops.mesh.primitive_plane_add(size=20.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 40.0
    cam_o = bpy.data.objects.new("Cam", cam_d)
    cam_o.location = Vector((3.2, 4.0, 2.2))
    cam_o.rotation_euler = (Vector((0.0, -0.1, 0.85)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final.png")
    scene.render.filepath = out_path
    bpy.ops.render.render(write_still=True)
    for o in (sun_o, ground, cam_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    stone_path = os.path.join(TEX_DIR, STONE_TEX)
    iron_path = os.path.join(TEX_DIR, IRON_TEX)
    for p in (stone_path, iron_path):
        if not os.path.isfile(p):
            raise FileNotFoundError(f"missing shared texture {p}")
    stone_mat, iron_mat, water_mat = make_materials(stone_path, iron_path)
    obj = build_fountain(stone_mat, iron_mat, water_mat)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    prev = render_preview(obj)
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    print(f"PREVIEW: {prev}")
    print("PP_VINEYARD_FOUNTAIN_FINAL_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
