# SPDX-License-Identifier: CC0-1.0
"""Procedural volcanic ash-field pioneer scrub (`pp_cinder_scrub_a`).

Wind-sculpted hardy volcanic scrub for cinder flats and lava fields:
- Gnarled woody branching rootstock & twisted stems extending down to `-0.45 m`
  below `Z = 0` so shrubs never float on steep crater slopes.
- 14 overlapping multi-scale `subdivisions=2` sculpted opaque olive-ash foliage
  cushions (`#666B54` sunlit crown -> `#4E5644` shaded base), zero alpha cards.
- Smooth shading by default with selective sharp creases only on buried caps.
- Reuses shared `../textures/deadwood_desert.png` and `../textures/undergrowth_matte.png`
  read-only (zero duplicate PNGs).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_cinder_scrub.py"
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

ASSET_ID = "pp_cinder_scrub_a"
WOOD_TEX = "deadwood_desert.png"
FOLIAGE_TEX = "undergrowth_matte.png"
ROOT_DEPTH_M = 0.45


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
    wood_path = os.path.join(TEX_DIR, WOOD_TEX)
    fol_path = os.path.join(TEX_DIR, FOLIAGE_TEX)
    for p in (wood_path, fol_path):
        if not os.path.isfile(p):
            raise RuntimeError(f"Missing shared texture {p}")

    def _mat(name: str, tex_path: str, rough: float, factor_rgb: tuple[float, float, float]) -> bpy.types.Material:
        mat = bpy.data.materials.new(name)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = 0.0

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
        _mat("Wood_Cinder_Scrub", wood_path, 0.86, (0.72, 0.67, 0.62)),
        _mat("Foliage_Cinder_Scrub", fol_path, 0.88, (0.58, 0.62, 0.46)),
    ]


def _add_branch_tube(
    bm: bmesh.types.BMesh,
    pts: list[tuple[Vector, float]],
    mat_idx: int,
    sides: int = 6,
) -> None:
    rings: list[list[bmesh.types.BMVert]] = []
    for i, (p, rad) in enumerate(pts):
        if i == 0:
            tan = (pts[1][0] - p).normalized()
        elif i == len(pts) - 1:
            tan = (p - pts[i - 1][0]).normalized()
        else:
            tan = (pts[i + 1][0] - pts[i - 1][0]).normalized()
        ref = Vector((0.0, 0.0, 1.0)) if abs(tan.z) < 0.9 else Vector((1.0, 0.0, 0.0))
        u = tan.cross(ref).normalized()
        v = tan.cross(u).normalized()
        ring = []
        for s in range(sides):
            ang = s * (math.tau / sides)
            pos = p + (u * math.cos(ang) + v * math.sin(ang)) * rad
            ring.append(bm.verts.new(pos))
        rings.append(ring)

    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(sides):
            sn = (s + 1) % sides
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.material_index = mat_idx
            f.smooth = True
    f0 = bm.faces.new(list(reversed(rings[0])))
    f0.material_index = mat_idx
    f1 = bm.faces.new(rings[-1])
    f1.material_index = mat_idx


def _add_foliage_cushion(
    bm: bmesh.types.BMesh,
    center: Vector,
    radii: Vector,
    rot_deg: tuple[float, float, float],
    seed: float,
    mat_idx: int,
) -> None:
    sub = bmesh.new()
    bmesh.ops.create_icosphere(sub, subdivisions=2, radius=1.0)
    rot = Euler([math.radians(a) for a in rot_deg], "XYZ").to_matrix()
    for v in sub.verts:
        p = v.co
        # Smooth organic cushion lobing (low-frequency only; no noisy disco ball)
        lobe = (
            1.0
            + 0.14 * math.sin(p.x * 2.8 + seed) * math.cos(p.y * 2.6 - seed * 0.7)
            + 0.10 * math.cos(p.z * 3.1 + p.x * 2.1 + seed * 1.3)
        )
        q = Vector((p.x * radii.x * lobe, p.y * radii.y * lobe, p.z * radii.z * lobe))
        # Gently flatten underside for crisp sculpted tuft silhouette
        if q.z < 0.0:
            q.z *= 0.68
        v.co = center + (rot @ q)
    bmesh.ops.recalc_face_normals(sub, faces=sub.faces)

    vmap = [bm.verts.new(v.co) for v in sub.verts]
    for f in sub.faces:
        nf = bm.faces.new([vmap[v.index] for v in f.verts])
        nf.material_index = mat_idx
        nf.smooth = True
    sub.free()


def build_cinder_scrub(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()

    # Buried woody taproot + 5 gnarled splayed volcanic scrub branches
    _add_branch_tube(
        bm,
        [
            (Vector((0.0, 0.0, -ROOT_DEPTH_M)), 0.11),
            (Vector((0.01, -0.01, -0.15)), 0.13),
            (Vector((0.02, 0.0, 0.08)), 0.10),
            (Vector((0.04, 0.02, 0.28)), 0.065),
        ],
        mat_idx=0,
        sides=7,
    )
    branch_specs = [
        [(0.02, 0.00, 0.10, 0.060), (0.24, 0.14, 0.38, 0.042), (0.44, 0.24, 0.64, 0.026)],
        [(0.00, 0.02, 0.12, 0.058), (-0.22, 0.18, 0.42, 0.040), (-0.42, 0.30, 0.68, 0.024)],
        [(0.01, -0.02, 0.09, 0.056), (0.18, -0.26, 0.34, 0.038), (0.36, -0.44, 0.56, 0.024)],
        [(-0.02, -0.01, 0.11, 0.056), (-0.26, -0.20, 0.36, 0.038), (-0.46, -0.32, 0.58, 0.024)],
        [(0.03, 0.01, 0.16, 0.052), (0.08, 0.06, 0.52, 0.036), (0.14, 0.08, 0.80, 0.022)],
    ]
    for b in branch_specs:
        _add_branch_tube(bm, [(Vector((x, y, z)), r) for x, y, z, r in b], mat_idx=0, sides=5)

    # 14 overlapping multi-scale sculpted sage/olive-ash foliage cushions
    cushions = [
        ((0.08, 0.04, 0.86), (0.34, 0.30, 0.26), (5, -8, 12), 1.1),
        ((-0.14, 0.12, 0.78), (0.32, 0.28, 0.24), (-6, 7, 45), 2.3),
        ((0.36, 0.20, 0.66), (0.30, 0.26, 0.22), (8, 10, -25), 3.7),
        ((-0.38, 0.26, 0.68), (0.31, 0.25, 0.22), (-9, -6, 62), 4.9),
        ((0.32, -0.36, 0.56), (0.30, 0.27, 0.21), (11, -9, -40), 5.4),
        ((-0.42, -0.28, 0.58), (0.31, 0.26, 0.21), (-8, 11, 18), 6.8),
        ((0.16, 0.42, 0.54), (0.28, 0.24, 0.20), (6, 8, 84), 7.2),
        ((-0.10, -0.44, 0.48), (0.27, 0.25, 0.19), (-7, -8, -72), 8.5),
        ((0.52, -0.04, 0.44), (0.26, 0.23, 0.18), (12, 4, 30), 9.1),
        ((-0.52, 0.02, 0.46), (0.25, 0.24, 0.18), (-10, -5, -18), 10.4),
        ((0.18, -0.14, 0.70), (0.28, 0.25, 0.22), (4, -6, 52), 11.7),
        ((-0.24, -0.08, 0.64), (0.27, 0.25, 0.21), (-5, 8, -36), 12.9),
        ((0.02, 0.26, 0.44), (0.24, 0.22, 0.18), (7, 5, 110), 13.3),
        ((-0.22, 0.44, 0.42), (0.23, 0.21, 0.17), (-6, -7, -95), 14.6),
    ]
    for c, r, rot, seed in cushions:
        _add_foliage_cushion(bm, Vector(c), Vector(r), rot, seed, mat_idx=1)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()

    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.new("Col")
    max_z = max(v.co.z for v in bm.verts)

    for f in bm.faces:
        is_fol = f.material_index == 1
        for loop in f.loops:
            p = loop.vert.co
            n = loop.vert.normal
            u = clamp(0.14 + 0.72 * ((p.x + p.y) / 2.2 + 0.5), 0.08, 0.92)
            v = clamp(0.12 + 0.76 * ((p.z + ROOT_DEPTH_M) / (max_z + ROOT_DEPTH_M)), 0.08, 0.92)
            loop[uv_layer].uv = (u, v)

            h_t = smoothstep(-0.20, max_z, p.z)
            sun_t = smoothstep(-0.4, 0.85, n.z * 0.75 + n.x * 0.25)
            rad_t = smoothstep(0.10, 0.72, math.hypot(p.x, p.y))
            if is_fol:
                # Dusty olive-ash sunlit tips vs cool shaded inner base (sRGB >= 0.58)
                v_l = 0.60 + 0.22 * h_t + 0.10 * sun_t + 0.05 * rad_t
                r = clamp(v_l * 1.02, 0.59, 0.95)
                g = clamp(v_l * 1.04, 0.60, 0.96)
                b = clamp(v_l * 0.92, 0.56, 0.88)
            else:
                v_w = 0.58 + 0.22 * smoothstep(-ROOT_DEPTH_M, 0.65, p.z)
                r = clamp(v_w * 1.02, 0.58, 0.86)
                g = clamp(v_w * 0.99, 0.58, 0.84)
                b = clamp(v_w * 0.96, 0.58, 0.82)
            loop[col_layer] = (r, g, b, 1.0)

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

    # Fix image URIs to shared ../textures/<material>.png
    tex_names = [WOOD_TEX, FOLIAGE_TEX]
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        if "deadwood" in old or "deadwood" in img.get("name", ""):
            img["uri"] = f"../textures/{WOOD_TEX}"
            img["name"] = WOOD_TEX
        else:
            img["uri"] = f"../textures/{FOLIAGE_TEX}"
            img["name"] = FOLIAGE_TEX

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        if "Wood" in mat.get("name", ""):
            pbr["baseColorFactor"] = [0.72, 0.67, 0.62, 1.0]
            pbr["roughnessFactor"] = 0.86
        else:
            pbr["baseColorFactor"] = [0.58, 0.62, 0.46, 1.0]
            pbr["roughnessFactor"] = 0.88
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
    if abs(float(mins[1]) - (-ROOT_DEPTH_M)) > 0.04:
        raise RuntimeError(f"{ASSET_ID}: min_y={mins[1]:.3f} != -{ROOT_DEPTH_M:.2f}")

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
    bpy.ops.mesh.primitive_plane_add(size=16.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    fmat = bpy.data.materials.new("AshFloor")
    bsdf = fmat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.09, 0.08, 0.085, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.96
    floor.data.materials.append(fmat)

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 800
    scene.render.resolution_y = 600
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.view_settings.view_transform = "Standard"

    world = scene.world or bpy.data.worlds.new("ScrubPreview")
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
    cam.data.ortho_scale = 3.2
    cam.location = Vector((0.0, -6.0, 2.2))
    centre = Vector((0.0, 0.0, 0.52))
    fwd = (centre - cam.location).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    scene.camera = cam
    bpy.ops.render.render(write_still=True)


def main() -> None:
    clear_scene()
    mats = make_materials()
    obj = build_cinder_scrub(mats)
    stats = export_and_verify(obj)

    stats_path = os.path.join(ROOT, "target", "pp_cinder_scrub_a_stats.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")

    render_preview(obj, os.path.join(PREVIEW_DIR, "pp_cinder_scrub_a.png"))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
