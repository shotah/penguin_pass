# SPDX-License-Identifier: CC0-1.0
"""Procedural stacked-stone playa survey cairn (`pp_playa_cairn`).

Roadside and pan-shore survey marker for Salt Basin (`salt.json` / `rocks.json`):
- 8 unequal fractured sandstone stones stacked cleanly from a 0.66 m base up to
  a slightly proud flat survey capstone at Z = 1.65 m (band 1.55..1.75 m),
  overlapping 0.05..0.07 m so zero sky gaps appear between stones.
- Continuous closed buried rubble collar and base footing extending down to
  Z = -0.80 m (radius ~0.76 m) so the cairn never floats on pan-rim banks
  (`origin_at_base: false`, `lift_m: 0.0`).
- Reuses shared `../textures/rock_sandstone.png` and `../textures/stone_salt_crust.png`
  read-only, with warm salt dusting on upward faces and rich mesa sandstone on
  shaded sides. Smooth shading with selective cleavage creases (~46 deg),
  linear COLOR_0 >= 0.27, 520..780 triangles.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_playa_cairn.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
TARGET_DIR = os.path.join(ROOT, "target")

ASSET_ID = "pp_playa_cairn"
SANDSTONE_TEX = "rock_sandstone.png"
SALT_TEX = "stone_salt_crust.png"
BURIED_DEPTH_M = -0.80

MAT_SANDSTONE = 0
MAT_SALT_CAP = 1

MATERIAL_DEFS = [
    ("Rock_Sandstone", SANDSTONE_TEX, None, 0.86, 0.0),
    ("Salt_Dusting", SALT_TEX, None, 0.88, 0.0),
]


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r = ((h >> 16) & 0xFF) / 255.0
    g = ((h >> 8) & 0xFF) / 255.0
    b = (h & 0xFF) / 255.0
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def make_materials() -> list[bpy.types.Material]:
    mats = []
    for name, fname, tint, rough, metal in MATERIAL_DEFS:
        tex_path = os.path.join(TEX_DIR, fname)
        assert os.path.exists(tex_path), f"required shared texture missing: {tex_path}"
        mat = bpy.data.materials.new(name=name)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(tex_path, check_existing=True)
        img.colorspace_settings.name = "sRGB"
        tex.image = img
        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Col"
        mult = nt.nodes.new("ShaderNodeMix")
        mult.data_type = "RGBA"
        mult.blend_type = "MULTIPLY"
        mult.inputs["Factor"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mult.inputs[6])
        nt.links.new(vcol.outputs["Color"], mult.inputs[7])
        nt.links.new(mult.outputs[2], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


def add_fractured_stone(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    radii: tuple[float, float, float],
    rot_deg: tuple[float, float, float],
    seed: int,
    mat_idx: int,
    sides: int = 8,
    flat_cap: bool = False,
) -> None:
    """Create a cleaved sandstone block with crisp beveled top/bottom shoulders."""
    cx, cy, cz = center
    rx, ry, rz = radii
    rot = Euler((math.radians(rot_deg[0]), math.radians(rot_deg[1]), math.radians(rot_deg[2])), "XYZ").to_matrix()

    def jitter(ang: float, tier: int) -> float:
        return (
            1.0
            + 0.14 * math.sin(ang * 2.0 + seed * 1.7 + tier * 0.6)
            + 0.09 * math.cos(ang * 3.0 - seed * 2.3 + tier * 1.1)
            + 0.05 * math.sin(ang * 5.0 + seed * 0.9)
        )

    # 3 vertical rings (bottom chamfer, mid girth, top chamfer) + closed top & bottom caps
    tiers = [
        (-rz, 0.72 if not flat_cap else 0.84),
        (-rz * 0.18, 1.00),
        (rz * 0.68, 0.92 if flat_cap else 0.84),
        (rz, 0.76 if flat_cap else 0.56),
    ]
    rings = []
    for t_idx, (lz, scale_r) in enumerate(tiers):
        ring = []
        for k in range(sides):
            ang = (k / sides) * math.tau + seed * 0.43
            j = jitter(ang, t_idx)
            vx = math.cos(ang) * rx * scale_r * j
            vy = math.sin(ang) * ry * scale_r * j
            # Subtle natural cleavage plane skew on mid-ring
            vz = lz + (0.04 * rz * math.sin(ang * 2.0 + seed) if not flat_cap else 0.015 * rz * math.cos(ang + seed))
            w = rot @ Vector((vx, vy, vz)) + Vector((cx, cy, cz))
            ring.append(bm.verts.new(w))
        rings.append(ring)

    bot_c = bm.verts.new(rot @ Vector((0.0, 0.0, -rz * 1.02)) + Vector((cx, cy, cz)))
    top_c = bm.verts.new(rot @ Vector((0.0, 0.0, rz * (1.01 if flat_cap else 1.06))) + Vector((cx, cy, cz)))

    for t_idx in range(len(rings) - 1):
        r0, r1 = rings[t_idx], rings[t_idx + 1]
        for k in range(sides):
            kn = (k + 1) % sides
            f = bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
            f.material_index = mat_idx
            f.smooth = True

    for k in range(sides):
        kn = (k + 1) % sides
        fb = bm.faces.new((bot_c, rings[0][kn], rings[0][k]))
        fb.material_index = mat_idx
        fb.smooth = True
        ft = bm.faces.new((top_c, rings[-1][k], rings[-1][kn]))
        ft.material_index = MAT_SALT_CAP if flat_cap else mat_idx
        ft.smooth = True


def build_playa_cairn(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()

    # 1. Closed buried rubble collar & bedrock footing (-0.80 m to +0.16 m, radius ~0.72 m)
    collar_sides = 10
    collar_tiers = [
        (BURIED_DEPTH_M, 0.72),
        (-0.26, 0.70),
        (0.02, 0.64),
        (0.15, 0.50),
    ]
    c_rings = []
    for ti, (z_val, rad) in enumerate(collar_tiers):
        ring = []
        for k in range(collar_sides):
            ang = (k / collar_sides) * math.tau + 0.19
            wob = 1.0 + 0.08 * math.sin(ang * 3.0 + ti * 0.5) + 0.05 * math.cos(ang * 5.0 - ti)
            ring.append(bm.verts.new((math.cos(ang) * rad * wob, math.sin(ang) * rad * wob, z_val)))
        c_rings.append(ring)

    bot_v = bm.verts.new((0.0, 0.0, BURIED_DEPTH_M))
    top_v = bm.verts.new((0.0, 0.0, 0.16))
    for ti in range(len(c_rings) - 1):
        r0, r1 = c_rings[ti], c_rings[ti + 1]
        for k in range(collar_sides):
            kn = (k + 1) % collar_sides
            f = bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
            f.material_index = MAT_SANDSTONE
            f.smooth = True
    for k in range(collar_sides):
        kn = (k + 1) % collar_sides
        fb = bm.faces.new((bot_v, c_rings[0][kn], c_rings[0][k]))
        fb.material_index = MAT_SANDSTONE
        fb.smooth = False
        ft = bm.faces.new((top_v, c_rings[-1][k], c_rings[-1][kn]))
        ft.material_index = MAT_SANDSTONE
        ft.smooth = True

    # 2. 8 stacked fractured sandstone stones overlapping 0.05..0.07 m, tapering to Z = 1.65 m
    #    Stone 8 is a slightly proud flat survey capstone dusted in pale salt crust.
    stone_specs = [
        # (center, radii, rot_deg, seed, mat_idx, sides, flat_cap)
        ((0.00, 0.00, 0.22), (0.50, 0.44, 0.20), (2.0, -1.5, 12.0), 11, MAT_SANDSTONE, 8, False),
        ((0.02, -0.02, 0.49), (0.43, 0.39, 0.16), (-2.5, 2.0, 48.0), 23, MAT_SANDSTONE, 8, False),
        ((-0.02, 0.02, 0.72), (0.37, 0.34, 0.14), (1.8, 2.2, 86.0), 37, MAT_SANDSTONE, 7, False),
        ((0.01, 0.01, 0.92), (0.33, 0.29, 0.13), (-2.0, -1.8, 134.0), 49, MAT_SANDSTONE, 7, False),
        ((-0.01, -0.02, 1.11), (0.28, 0.25, 0.12), (2.2, -1.2, 178.0), 61, MAT_SANDSTONE, 7, False),
        ((0.02, 0.01, 1.28), (0.24, 0.21, 0.11), (-1.5, 2.5, 224.0), 73, MAT_SANDSTONE, 6, False),
        ((-0.01, 0.01, 1.43), (0.20, 0.18, 0.095), (1.2, -1.6, 275.0), 89, MAT_SANDSTONE, 6, False),
        # Slightly proud flat survey capstone: top reaches Z = 1.65 m
        ((0.00, 0.00, 1.565), (0.25, 0.22, 0.082), (0.8, -0.6, 22.0), 103, MAT_SALT_CAP, 7, True),
    ]
    for center, radii, rot_deg, seed, mat_idx, sides, flat_cap in stone_specs:
        add_fractured_stone(bm, center, radii, rot_deg, seed, mat_idx, sides=sides, flat_cap=flat_cap)

    # 3. Two small flanking talus anchor stones seated into the collar
    add_fractured_stone(bm, (0.46, 0.16, 0.04), (0.22, 0.18, 0.12), (6.0, -4.0, 35.0), 131, MAT_SANDSTONE, sides=6)
    add_fractured_stone(bm, (-0.42, -0.22, 0.02), (0.20, 0.17, 0.11), (-5.0, 7.0, 145.0), 149, MAT_SANDSTONE, sides=6)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    for edge in bm.edges:
        if len(edge.link_faces) == 2:
            edge.smooth = edge.calc_face_angle(0.0) < math.radians(46.0)

    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    for face in bm.faces:
        nrm = face.normal
        for loop in face.loops:
            co = loop.vert.co
            # Box-projected seamless UVs so stones never stretch vertically
            if abs(nrm.z) > 0.65:
                uv = (co.x * 0.72 + 0.5, co.y * 0.72 + 0.5)
            elif abs(nrm.x) > abs(nrm.y):
                uv = (co.y * 0.72 + 0.5, co.z * 0.72 + 0.5)
            else:
                uv = (co.x * 0.72 + 0.5, co.z * 0.72 + 0.5)
            loop[uv_layer].uv = uv

            up_t = clamp01((nrm.z - 0.18) / 0.72)
            height_t = clamp01((co.z + 0.1) / 1.75)
            # Base grounding AO + upward pale salt-crust wash (stronger near capstone)
            base_ao = 0.74 + 0.24 * clamp01((co.z + 0.35) / 0.85)
            if face.material_index == MAT_SALT_CAP:
                # Pale crystalline salt-dusted cap stone
                r_s = clamp01(0.88 + 0.08 * up_t)
                g_s = clamp01(0.86 + 0.08 * up_t)
                b_s = clamp01(0.81 + 0.09 * up_t)
            else:
                # Sandstone body with warm sunlit ochre & pale alkali dusting on upward ledges
                salt_dust = up_t * (0.28 + 0.36 * height_t)
                r_s = clamp01((0.84 * base_ao) * (1.0 - salt_dust) + 0.94 * salt_dust)
                g_s = clamp01((0.77 * base_ao) * (1.0 - salt_dust) + 0.92 * salt_dust)
                b_s = clamp01((0.68 * base_ao) * (1.0 - salt_dust) + 0.87 * salt_dust)
            loop[col_layer] = (
                max(0.58, clamp01(r_s)),
                max(0.58, clamp01(g_s)),
                max(0.58, clamp01(b_s)),
                1.0,
            )

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for m in mats:
        obj.data.materials.append(m)

    mod = obj.modifiers.new("EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = False
    mod.use_edge_sharp = True

    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier="EdgeSplit")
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
        export_all_vertex_colors=False,
        export_materials="EXPORT",
        export_yup=True,
        export_image_format="AUTO",
        export_texture_dir="../textures",
        export_keep_originals=True,
    )
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    known = [fname for _, fname, _, _, _ in MATERIAL_DEFS]
    dedup, uri_to_idx, old_to_new = [], {}, {}
    for oi, img in enumerate(doc.get("images", [])):
        base = os.path.basename(img.get("uri", "") or img.get("name", ""))
        chosen = next((k for k in known if k.split(".")[0] in base), base)
        target = f"../textures/{chosen}"
        if target not in uri_to_idx:
            uri_to_idx[target] = len(dedup)
            dedup.append({"name": chosen, "uri": target})
        old_to_new[oi] = uri_to_idx[target]
    doc["images"] = dedup
    for tex in doc.get("textures", []):
        if "source" in tex:
            tex["source"] = old_to_new[tex["source"]]
    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")
    def_map = {n: (t, r, m) for n, _, t, r, m in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        tint, rough, metal = def_map.get(mat.get("name", ""), (None, 0.86, 0.0))
        pbr["metallicFactor"] = metal
        pbr["roughnessFactor"] = rough
        pbr["baseColorFactor"] = list(hex_lin_rgba(tint)) if tint is not None else [1.0, 1.0, 1.0, 1.0]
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
    mins, maxs = [math.inf] * 3, [-math.inf] * 3
    max_r, tris = 0.0, 0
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
    assert 1.55 <= maxs[1] <= 1.75, f"cairn height {maxs[1]:.3f} outside 1.55..1.75 m"
    assert abs(mins[1] - BURIED_DEPTH_M) < 0.04, f"buried depth {mins[1]:.3f}"
    assert 480 <= tris <= 1150, f"triangle count {tris} unexpected"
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
    sun_d.energy = 3.2
    sun_d.color = (1.0, 0.96, 0.86)
    sun_o = bpy.data.objects.new("Sun", sun_d)
    sun_o.rotation_euler = Vector((-0.55, -0.45, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(sun_o)

    bpy.ops.mesh.primitive_plane_add(size=18.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 45.0
    cam_o = bpy.data.objects.new("Cam", cam_d)
    cam_o.location = Vector((2.6, -2.8, 1.45))
    cam_o.rotation_euler = (Vector((0.0, 0.0, 0.78)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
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
    mats = make_materials()
    obj = build_playa_cairn(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    prev = render_preview(obj)
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    print(f"PREVIEW: {prev}")
    print("PP_PLAYA_CAIRN_FINAL_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
