# SPDX-License-Identifier: CC0-1.0
"""Procedural volcanic fumarole vent chimney (`pp_fumarole_vent`).

Sculpted hydrothermal volcanic vent cone for the crater rim and upper ash slopes:
- Multi-tiered fissured scoria/basalt cone with asymmetric volcanic hornito lip,
  recessed vent throat, flanking lava-crust lobes, and warm yellow-ochre sulphur
  mineral incrustations (`#C4B45A`) around the upper rim fissures.
- Smooth shading by default with selective sharp rock arêtes (`EDGE_SPLIT`).
- Buried bedrock skirt down to Blender `Z = -1.40 m` (`glTF Y = -1.40 m`).
- Reuses shared `../textures/rock_basalt.png` read-only (zero duplicate PNGs).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fumarole_vent.py"
"""

from __future__ import annotations

import json
import math
import os

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_fumarole_vent"
TEX_NAME = "rock_basalt.png"
TEX_PATH = os.path.join(TEX_DIR, TEX_NAME)
SKIRT_DEPTH_M = 1.40
TARGET_HEIGHT_M = 2.65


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
    if not os.path.isfile(TEX_PATH):
        raise RuntimeError(f"Missing shared texture {TEX_PATH}")
    img = bpy.data.images.load(TEX_PATH, check_existing=True)

    def _mat(name: str, rough: float, tint: tuple[float, float, float]) -> bpy.types.Material:
        mat = bpy.data.materials.new(name)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = 0.0

        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img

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
        mul_tint.inputs[7].default_value = (*tint, 1.0)

        nt.links.new(tex.outputs["Color"], mul_vc.inputs[6])
        nt.links.new(vcol.outputs["Color"], mul_vc.inputs[7])
        nt.links.new(mul_vc.outputs[2], mul_tint.inputs[6])
        nt.links.new(mul_tint.outputs[2], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        return mat

    return [
        _mat("Volcanic_Basalt_Vent", 0.85, (1.0, 1.0, 1.0)),
        _mat("Sulphur_Mineral_Crust", 0.82, (1.0, 0.92, 0.52)),
    ]


def build_fumarole(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    segs = 18

    # Profile rings from buried skirt bottom -> outer slope -> raised hornito rim -> recessed vent throat
    # Each ring: (z_nom, radius_nom, mat_hint, lean_x, lean_y, crag_amp)
    rings_spec = [
        (-SKIRT_DEPTH_M, 2.28, 0, 0.00, 0.00, 0.14),
        (0.00, 2.02, 0, 0.02, -0.02, 0.18),
        (0.62, 1.62, 0, 0.06, -0.04, 0.22),
        (1.26, 1.24, 0, 0.10, -0.05, 0.20),
        (1.88, 0.94, 0, 0.14, -0.07, 0.16),
        (2.26, 0.80, 1, 0.16, -0.08, 0.14),
        (2.54, 0.72, 1, 0.18, -0.08, 0.12),  # outer vent lip
        (2.44, 0.48, 1, 0.18, -0.08, 0.06),  # inner lip bevel
        (1.28, 0.34, 0, 0.14, -0.06, 0.04),  # deep shadowed vent throat
    ]

    rings: list[list[bmesh.types.BMVert]] = []
    for r_idx, (z_nom, rad, _, lx, ly, amp) in enumerate(rings_spec):
        ring = []
        for s in range(segs):
            ang = s * (math.tau / segs)
            # Asymmetric volcanic flute ribs & notch on the rim
            rib = (
                0.55 * math.sin(ang * 3.0 + 0.4 + r_idx * 0.18)
                + 0.30 * math.cos(ang * 5.0 - 0.9)
                + 0.15 * math.sin(ang * 7.0 + 1.3)
            )
            r = max(0.24, rad + rib * amp)
            z = z_nom
            if r_idx in (5, 6, 7):
                # Cragged asymmetric chimney crest height
                crest_mod = 0.22 * math.sin(ang * 2.0 + 0.5) + 0.14 * math.cos(ang * 3.0 - 0.3)
                z += crest_mod * (1.0 if r_idx != 7 else 0.75)
            elif r_idx in (2, 3, 4):
                z += 0.08 * math.sin(ang * 3.0 + 0.8)
            x = lx + math.cos(ang) * r
            y = ly + math.sin(ang) * r
            ring.append(bm.verts.new((x, y, z)))
        rings.append(ring)

    # Connect rings with outward-wound quads
    for r_idx in range(len(rings) - 1):
        r0 = rings[r_idx]
        r1 = rings[r_idx + 1]
        mat_i = 1 if r_idx in (5, 6) else 0
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.material_index = mat_i
            f.smooth = True

    # Bottom cap (downward) and inner throat floor cap (upward)
    f_bot = bm.faces.new(list(reversed(rings[0])))
    f_bot.material_index = 0
    f_bot.smooth = False

    f_throat = bm.faces.new(rings[-1])
    f_throat.material_index = 0
    f_throat.smooth = False

    # Add three secondary flanking hornito mini-vents / crust lobes anchored into the mound
    for lobe_i, (ox, oy, lr, lh, l_ang) in enumerate([
        (-1.18, -0.58, 0.74, 1.38, 0.4),
        (1.05, 0.72, 0.62, 1.12, 2.2),
        (0.55, -1.24, 0.56, 0.88, 1.1),
    ]):
        l_segs = 10
        l_rings = []
        for lz, lr_mul in [(-SKIRT_DEPTH_M, 1.12), (0.0, 1.0), (lh * 0.65, 0.72), (lh, 0.42), (lh * 0.55, 0.20)]:
            lr_ring = []
            for s in range(l_segs):
                a = s * (math.tau / l_segs) + l_ang
                rj = lr * lr_mul * (1.0 + 0.14 * math.sin(a * 3.0 + lobe_i))
                zz = lz + (0.08 * math.cos(a * 2.0) if lz > 0.5 else 0.0)
                lr_ring.append(bm.verts.new((ox + math.cos(a) * rj, oy + math.sin(a) * rj, zz)))
            l_rings.append(lr_ring)
        for ri in range(len(l_rings) - 1):
            r0, r1 = l_rings[ri], l_rings[ri + 1]
            m_i = 1 if ri == 2 else 0
            for s in range(l_segs):
                sn = (s + 1) % l_segs
                f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
                f.material_index = m_i
                f.smooth = True
        fb = bm.faces.new(list(reversed(l_rings[0])))
        fb.material_index = 0
        ft = bm.faces.new(l_rings[-1])
        ft.material_index = 0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    # Normalize crest height cleanly above Z=0
    max_z = max(v.co.z for v in bm.verts)
    if max_z > 1e-4:
        sz = TARGET_HEIGHT_M / max_z
        for v in bm.verts:
            if v.co.z > 0.0:
                v.co.z *= sz

    # Continuous UVs + selective sharp creases + smooth linear-safe COLOR_0
    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.new("Col")
    bm.normal_update()

    sharp_rad = math.radians(42.0)
    for e in bm.edges:
        if len(e.link_faces) == 2:
            e.smooth = e.calc_face_angle(0.0) < sharp_rad
        else:
            e.smooth = False

    for f in bm.faces:
        is_sulphur = f.material_index == 1
        for loop in f.loops:
            p = loop.vert.co
            n = loop.vert.normal
            u = clamp(0.15 + 0.70 * ((p.x * 0.7 + p.y * 0.7) / 4.4 + 0.5), 0.08, 0.92)
            v = p.z * 0.25 + 0.5
            loop[uv_layer].uv = (u, v)

            h_t = smoothstep(-SKIRT_DEPTH_M * 0.5, TARGET_HEIGHT_M, p.z)
            sun_t = smoothstep(-0.3, 0.85, n.z * 0.7 + n.x * 0.3)
            if is_sulphur:
                # Warm yellow-ochre sulphur crust (#C4B45A) with safe >= 0.62 sRGB floor
                r = clamp(0.84 + 0.14 * sun_t, 0.68, 0.98)
                g = clamp(0.78 + 0.14 * sun_t, 0.64, 0.94)
                b = clamp(0.58 + 0.08 * sun_t, 0.56, 0.72)
            else:
                val = 0.60 + 0.24 * h_t + 0.10 * sun_t
                # Warm scoria staining near the upper throat
                r = clamp(val * (1.0 + 0.08 * h_t), 0.59, 0.94)
                g = clamp(val * (1.0 - 0.01 * h_t), 0.58, 0.91)
                b = clamp(val * (1.0 - 0.06 * h_t), 0.58, 0.89)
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

    uri = f"../textures/{TEX_NAME}"
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
    doc["images"] = [{"name": TEX_NAME, "uri": uri}]
    for t in doc.get("textures", []):
        t["source"] = 0

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        if "Sulphur" in mat.get("name", ""):
            pbr["baseColorFactor"] = [1.0, 0.90, 0.44, 1.0]
            pbr["roughnessFactor"] = 0.82
        else:
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
            pbr["roughnessFactor"] = 0.85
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
        mat_name = doc["materials"][prim["material"]]["name"]
        surfaces.append({"material": mat_name, "triangles": tris})

    pos = np.vstack(all_pos)
    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)
    size = maxs - mins
    max_r = float(np.max(np.hypot(pos[:, 0], pos[:, 2])))

    if c0_min < 0.27:
        raise RuntimeError(f"{ASSET_ID}: linear COLOR_0 min {c0_min:.3f} < 0.27")
    if abs(float(mins[1]) - (-SKIRT_DEPTH_M)) > 0.03:
        raise RuntimeError(f"{ASSET_ID}: min_y={mins[1]:.3f} != -{SKIRT_DEPTH_M:.2f}")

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
    bpy.ops.mesh.primitive_plane_add(size=30.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    fmat = bpy.data.materials.new("AshFloor")
    bsdf = fmat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.09, 0.08, 0.085, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.96
    floor.data.materials.append(fmat)

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 960
    scene.render.resolution_y = 640
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.view_settings.view_transform = "Standard"

    world = scene.world or bpy.data.worlds.new("FumarolePreview")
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
    cam.data.ortho_scale = 7.2
    cam.location = Vector((0.0, -11.0, 4.4))
    centre = Vector((0.0, 0.0, 1.15))
    fwd = (centre - cam.location).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    scene.camera = cam
    bpy.ops.render.render(write_still=True)


def main() -> None:
    clear_scene()
    mats = make_materials()
    obj = build_fumarole(mats)
    stats = export_and_verify(obj)

    stats_path = os.path.join(ROOT, "target", "pp_fumarole_vent_stats.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")

    render_preview(obj, os.path.join(PREVIEW_DIR, "pp_fumarole_vent.png"))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
