# SPDX-License-Identifier: CC0-1.0
"""Procedural volcanic crater-rim trail cairn & elevation survey beacon (`pp_rim_cairn`).

Heroic pass & inner-bench volcanic marker for Crater Bore:
- Battered dry-stacked basalt plinth with buried stone footing down to `-1.20 m`.
- Three stepped chamfered volcanic masonry tiers + thick projecting basalt
  capstone slab.
- Forged-iron geological elevation survey mast, riveted collar flange, twin
  directional rim wind-vanes, and warm weathered bronze survey disc / plaque
  catching sunlight against the dark ash crater rim (+3.75 m total above ground).
- Smooth shading by default with selective sharp creases (`EDGE_SPLIT`) on
  chamfered masonry corners and forged-iron edges.
- Reuses shared `../textures/rock_basalt.png`, `../textures/mat_forged_iron.png`,
  and `../textures/mat_desert_wood.png` read-only (zero duplicate PNGs).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_rim_cairn.py"
"""

from __future__ import annotations

import json
import math
import os

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_rim_cairn"
BASALT_TEX = "rock_basalt.png"
IRON_TEX = "mat_forged_iron.png"
WOOD_TEX = "mat_desert_wood.png"
FOOTING_DEPTH_M = 1.20


def clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else (hi if x > hi else x)


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0) if abs(e1 - e0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for mesh in list(bpy.data.meshes):
        bpy.data.meshes.remove(mesh)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)
    for img in list(bpy.data.images):
        bpy.data.images.remove(img)


def make_materials() -> list[bpy.types.Material]:
    paths = [os.path.join(TEX_DIR, BASALT_TEX), os.path.join(TEX_DIR, IRON_TEX), os.path.join(TEX_DIR, WOOD_TEX)]
    for p in paths:
        if not os.path.isfile(p):
            raise RuntimeError(f"Missing shared texture {p}")

    def _mat(name: str, tex_path: str, rough: float, metal: float, factor_rgb: tuple[float, float, float]) -> bpy.types.Material:
        mat = bpy.data.materials.new(name)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal

        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(tex_path, check_existing=True)

        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Col"

        mul_vc = nt.nodes.new("ShaderNodeMix")
        mul_vc.data_type = "RGBA"
        mul_vc.blend_type = "MULTIPLY"
        mul_vc.inputs["Factor"].default_value = 1.0

        mul_tint = nt.nodes.new("ShaderNodeMix")
        mul_tint.data_type = "RGBA"
        mul_tint.blend_type = "MULTIPLY"
        mul_tint.inputs["Factor"].default_value = 1.0
        mul_tint.inputs[7].default_value = (*factor_rgb, 1.0)

        nt.links.new(tex.outputs["Color"], mul_vc.inputs[6])
        nt.links.new(vcol.outputs["Color"], mul_vc.inputs[7])
        nt.links.new(mul_vc.outputs[2], mul_tint.inputs[6])
        nt.links.new(mul_tint.outputs[2], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        return mat

    return [
        _mat("Basalt_Cairn", paths[0], 0.84, 0.0, (1.0, 1.0, 1.0)),
        _mat("Survey_Iron", paths[1], 0.48, 0.78, (0.82, 0.84, 0.88)),
        _mat("Survey_Bronze", paths[1], 0.42, 0.82, (0.94, 0.72, 0.36)),
        _mat("Marker_Timber", paths[2], 0.82, 0.0, (0.92, 0.82, 0.68)),
    ]


def _append_bm(dst: bmesh.types.BMesh, src: bmesh.types.BMesh, mat_idx: int) -> None:
    bmesh.ops.recalc_face_normals(src, faces=src.faces)
    vmap = [dst.verts.new(v.co) for v in src.verts]
    for f in src.faces:
        nf = dst.faces.new([vmap[v.index] for v in f.verts])
        nf.material_index = mat_idx
        nf.smooth = True
    src.free()


def _battered_polygon_tier(
    sides: int,
    r_bot: float,
    r_top: float,
    z0: float,
    z1: float,
    yaw_deg: float = 0.0,
    bevel_w: float = 0.045,
    jitter: float = 0.04,
) -> bmesh.types.BMesh:
    bm = bmesh.new()
    yaw = math.radians(yaw_deg)
    rb, rt = [], []
    for i in range(sides):
        a = yaw + i * (math.tau / sides)
        j = 1.0 + jitter * math.sin(i * 2.7 + z0 * 4.3)
        rb.append(bm.verts.new((math.cos(a) * r_bot * j, math.sin(a) * r_bot * j, z0)))
        rt.append(bm.verts.new((math.cos(a) * r_top * j, math.sin(a) * r_top * j, z1)))
    for i in range(sides):
        ni = (i + 1) % sides
        bm.faces.new((rb[i], rb[ni], rt[ni], rt[i]))
    bm.faces.new(list(reversed(rb)))
    bm.faces.new(rt)
    if bevel_w > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=list(bm.edges),
            offset=bevel_w,
            offset_type="OFFSET",
            segments=1,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
    return bm


def _chamfer_box(
    center: Vector,
    size: Vector,
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bevel_w: float = 0.018,
) -> bmesh.types.BMesh:
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size.x
        v.co.y *= size.y
        v.co.z *= size.z
    if bevel_w > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=list(bm.edges),
            offset=bevel_w,
            offset_type="OFFSET",
            segments=1,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
    rot = Euler([math.radians(a) for a in rot_deg], "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=Matrix.Translation(center) @ rot, verts=bm.verts)
    return bm


def _cylinder(
    center: Vector,
    r0: float,
    r1: float,
    height: float,
    segs: int = 12,
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bmesh.types.BMesh:
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=segs,
        radius1=r0,
        radius2=r1,
        depth=height,
    )
    rot = Euler([math.radians(a) for a in rot_deg], "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=Matrix.Translation(center) @ rot, verts=bm.verts)
    return bm


def build_rim_cairn(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()

    # 1. Buried battered basalt foundation plinth (-1.20 .. +0.34 m)
    _append_bm(bm, _battered_polygon_tier(8, 1.52, 1.24, -FOOTING_DEPTH_M, 0.34, yaw_deg=12.0, bevel_w=0.055), 0)
    # 2. Lower stacked cairn body (+0.30 .. +1.05 m)
    _append_bm(bm, _battered_polygon_tier(7, 1.16, 0.88, 0.30, 1.05, yaw_deg=26.0, bevel_w=0.05), 0)
    # 3. Upper tapered stone pedestal (+1.00 .. +1.64 m)
    _append_bm(bm, _battered_polygon_tier(7, 0.82, 0.62, 1.00, 1.64, yaw_deg=8.0, bevel_w=0.045), 0)
    # 4. Thick projecting basalt capstone slab (+1.60 .. +1.84 m)
    _append_bm(bm, _battered_polygon_tier(8, 0.76, 0.70, 1.60, 1.84, yaw_deg=22.5, bevel_w=0.04, jitter=0.02), 0)

    # 5. Grounding stacked flank cobbles tucked around the cairn foot (buried to -0.60 m)
    for ox, oy, r0, r1, h, yw in [
        (0.95, -0.52, 0.48, 0.32, 0.56, 15.0),
        (-0.88, 0.56, 0.44, 0.30, 0.48, 42.0),
        (-0.76, -0.74, 0.38, 0.25, 0.40, -18.0),
    ]:
        rock = _battered_polygon_tier(6, r0, r1, -0.60, h, yaw_deg=yw, bevel_w=0.035, jitter=0.09)
        bmesh.ops.transform(rock, matrix=Matrix.Translation(Vector((ox, oy, 0.0))), verts=rock.verts)
        _append_bm(bm, rock, 0)

    # 6. Forged-iron bolted survey flange + tapered geological beacon mast (+1.82 .. +3.72 m)
    _append_bm(bm, _cylinder(Vector((0.0, 0.0, 1.90)), 0.26, 0.22, 0.14, segs=10), 1)
    _append_bm(bm, _cylinder(Vector((0.0, 0.0, 2.76)), 0.075, 0.052, 1.88, segs=10), 1)
    # Top iron finial sphere/cap
    _append_bm(bm, _cylinder(Vector((0.0, 0.0, 3.72)), 0.09, 0.03, 0.14, segs=10), 2)

    # 7. Four angled iron gusset braces anchoring mast into capstone
    for k in range(4):
        ang = k * math.pi * 0.5 + math.pi * 0.25
        gx = math.cos(ang) * 0.20
        gy = math.sin(ang) * 0.20
        _append_bm(
            bm,
            _chamfer_box(Vector((gx, gy, 2.06)), Vector((0.30, 0.045, 0.34)), (0.0, 28.0, math.degrees(ang)), 0.008),
            1,
        )

    # 8. Twin timber/bronze trail sign blades on upper mast (+2.95 m & +3.26 m)
    _append_bm(bm, _chamfer_box(Vector((0.42, 0.0, 3.26)), Vector((0.88, 0.055, 0.24)), (0.0, 0.0, 8.0), 0.012), 3)
    _append_bm(bm, _chamfer_box(Vector((-0.36, 0.05, 2.94)), Vector((0.76, 0.055, 0.22)), (0.0, 0.0, -14.0), 0.012), 3)
    # Forged-iron collar bands clamping the sign blades
    _append_bm(bm, _cylinder(Vector((0.0, 0.0, 3.26)), 0.095, 0.095, 0.28, segs=10), 1)
    _append_bm(bm, _cylinder(Vector((0.0, 0.0, 2.94)), 0.098, 0.098, 0.26, segs=10), 1)

    # 9. Warm bronze geological elevation disc mounted on the front face of the stone pedestal (-Y facing road)
    _append_bm(
        bm,
        _cylinder(Vector((0.0, -0.71, 1.32)), 0.24, 0.22, 0.06, segs=14, rot_deg=(90.0, 0.0, 0.0)),
        2,
    )
    # Iron frame ring behind bronze disc
    _append_bm(
        bm,
        _cylinder(Vector((0.0, -0.68, 1.32)), 0.27, 0.27, 0.05, segs=14, rot_deg=(90.0, 0.0, 0.0)),
        1,
    )

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()

    sharp_rad = math.radians(40.0)
    for e in bm.edges:
        if len(e.link_faces) == 2:
            e.smooth = e.calc_face_angle(0.0) < sharp_rad
        else:
            e.smooth = False

    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.new("Col")
    for f in bm.faces:
        mi = f.material_index
        for loop in f.loops:
            p = loop.vert.co
            n = loop.vert.normal
            if abs(n.z) > 0.7:
                u, v = p.x * 0.45 + 0.5, p.y * 0.45 + 0.5
            elif abs(n.x) > abs(n.y):
                u, v = p.y * 0.45 + 0.5, p.z * 0.45 + 0.5
            else:
                u, v = p.x * 0.45 + 0.5, p.z * 0.45 + 0.5
            loop[uv_layer].uv = (u, v)

            h_t = smoothstep(-0.6, 3.6, p.z)
            sun_t = smoothstep(-0.3, 0.85, n.z * 0.7 + n.x * 0.3)
            if mi == 0:
                val = 0.62 + 0.22 * smoothstep(-0.6, 1.85, p.z) + 0.10 * sun_t
                loop[col_layer] = (clamp(val * 1.03, 0.60, 0.94), clamp(val, 0.59, 0.92), clamp(val * 0.98, 0.59, 0.92), 1.0)
            elif mi == 1:
                val = 0.64 + 0.18 * sun_t + 0.08 * h_t
                loop[col_layer] = (clamp(val, 0.62, 0.90), clamp(val, 0.62, 0.90), clamp(val * 1.04, 0.64, 0.94), 1.0)
            elif mi == 2:
                val = 0.78 + 0.18 * sun_t
                loop[col_layer] = (clamp(val, 0.74, 0.98), clamp(val * 0.90, 0.68, 0.92), clamp(val * 0.74, 0.58, 0.80), 1.0)
            else:
                val = 0.72 + 0.18 * sun_t
                loop[col_layer] = (clamp(val * 1.04, 0.68, 0.95), clamp(val * 0.96, 0.64, 0.90), clamp(val * 0.84, 0.58, 0.82), 1.0)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    if len(mesh.color_attributes) > 0:
        mesh.color_attributes.active_color_index = 0
        mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for m in mats:
        obj.data.materials.append(m)

    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    mod = obj.modifiers.new("SharpCreases", "EDGE_SPLIT")
    mod.use_edge_angle = False
    mod.use_edge_sharp = True
    bpy.ops.object.modifier_apply(modifier=mod.name)
    obj.select_set(False)
    return obj


def _read_accessor(doc: dict, blob: bytes, acc_idx: int) -> np.ndarray:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    offset = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    count = acc["count"]
    comp_map = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
    ncomp_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    dtype = comp_map[acc["componentType"]]
    ncomp = ncomp_map[acc["type"]]
    itemsize = np.dtype(dtype).itemsize
    stride = bv.get("byteStride", ncomp * itemsize)
    if stride == ncomp * itemsize:
        arr = np.frombuffer(blob, dtype=dtype, count=count * ncomp, offset=offset).reshape(count, ncomp)
    else:
        arr = np.zeros((count, ncomp), dtype=dtype)
        for i in range(count):
            arr[i] = np.frombuffer(blob, dtype=dtype, count=ncomp, offset=offset + i * stride)
    if acc.get("normalized", False) and np.issubdtype(dtype, np.integer):
        arr = arr.astype(np.float32) / float(np.iinfo(dtype).max)
    return arr if ncomp > 1 else arr[:, 0]


def export_and_verify(obj: bpy.types.Object) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    bpy.ops.export_scene.gltf(
        filepath=path,
        export_format="GLTF_SEPARATE",
        export_texture_dir="../textures",
        export_keep_originals=True,
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
        export_materials="EXPORT",
    )

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        key = old + " " + img.get("name", "")
        if "basalt" in key:
            img["uri"] = f"../textures/{BASALT_TEX}"
            img["name"] = BASALT_TEX
        elif "iron" in key:
            img["uri"] = f"../textures/{IRON_TEX}"
            img["name"] = IRON_TEX
        else:
            img["uri"] = f"../textures/{WOOD_TEX}"
            img["name"] = WOOD_TEX

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        mn = mat.get("name", "")
        if "Bronze" in mn:
            pbr["baseColorFactor"] = [0.94, 0.72, 0.36, 1.0]
            pbr["roughnessFactor"] = 0.42
            pbr["metallicFactor"] = 0.82
        elif "Iron" in mn:
            pbr["baseColorFactor"] = [0.82, 0.84, 0.88, 1.0]
            pbr["roughnessFactor"] = 0.48
            pbr["metallicFactor"] = 0.78
        elif "Timber" in mn:
            pbr["baseColorFactor"] = [0.92, 0.82, 0.68, 1.0]
            pbr["roughnessFactor"] = 0.82
            pbr["metallicFactor"] = 0.0
        else:
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
            pbr["roughnessFactor"] = 0.84
            pbr["metallicFactor"] = 0.0

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    all_pos = []
    total_tris = 0
    c0_min, c0_max = 1.0, 0.0
    surfaces = []
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        if "COLOR_0" not in attrs or "COLOR_1" in attrs:
            raise RuntimeError(f"{ASSET_ID}: bad color attrs {list(attrs.keys())}")
        pos = _read_accessor(doc, blob, attrs["POSITION"])
        col = _read_accessor(doc, blob, attrs["COLOR_0"])[:, :3]
        idx = _read_accessor(doc, blob, prim["indices"]).astype(np.int32).reshape(-1, 3)
        all_pos.append(pos)
        tris = int(idx.shape[0])
        total_tris += tris
        c0_min = min(c0_min, float(col.min()))
        c0_max = max(c0_max, float(col.max()))
        surfaces.append({"material": doc["materials"][prim["material"]]["name"], "triangles": tris})

    pos = np.vstack(all_pos)
    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)
    size = maxs - mins
    max_r = float(np.max(np.hypot(pos[:, 0], pos[:, 2])))

    if c0_min < 0.27:
        raise RuntimeError(f"{ASSET_ID}: linear COLOR_0 min {c0_min:.3f} < 0.27")
    if abs(float(mins[1]) - (-FOOTING_DEPTH_M)) > 0.04:
        raise RuntimeError(f"{ASSET_ID}: min_y={mins[1]:.3f} != -{FOOTING_DEPTH_M:.2f}")

    return {
        "id": ASSET_ID,
        "triangles": total_tris,
        "height_m": round(float(size[1]), 3),
        "above_ground_m": round(float(maxs[1]), 3),
        "buried_depth_m": round(float(-mins[1]), 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(float(v), 3) for v in mins],
        "aabb_size_m": [round(float(v), 3) for v in size],
        "c0_linear": [round(c0_min, 3), round(c0_max, 3)],
        "surfaces": surfaces,
    }


def render_preview(obj: bpy.types.Object, out_path: str) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    bpy.ops.mesh.primitive_plane_add(size=20.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    fmat = bpy.data.materials.new("AshFloor")
    bsdf = fmat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.09, 0.08, 0.085, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.96
    floor.data.materials.append(fmat)

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 840
    scene.render.resolution_y = 680
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.view_settings.view_transform = "Standard"

    world = scene.world or bpy.data.worlds.new("CairnPreview")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.52, 0.58, 0.64, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 3.0
    sun.data.color = (1.0, 0.93, 0.80)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-38))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 5.4
    cam.location = Vector((2.6, -9.5, 3.2))
    centre = Vector((0.0, 0.0, 1.75))
    fwd = (centre - cam.location).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    scene.camera = cam
    bpy.ops.render.render(write_still=True)


def main() -> None:
    clear_scene()
    mats = make_materials()
    obj = build_rim_cairn(mats)
    stats = export_and_verify(obj)

    stats_path = os.path.join(ROOT, "target", "pp_rim_cairn_stats.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")

    render_preview(obj, os.path.join(PREVIEW_DIR, "pp_rim_cairn.png"))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
