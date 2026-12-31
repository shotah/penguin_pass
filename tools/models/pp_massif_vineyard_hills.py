# SPDX-License-Identifier: CC0-1.0
"""Rolling Tuscan / Apennine wine-country horizon hills (`pp_massif_vineyard_hills`).

Dedicated snow-free, cliff-free rolling Mediterranean hillside skyline for
`godot/themes/vineyard.json`:
- Smooth, sweeping, layered multi-dome hills (`~138 m` gentle peak above Z = 0,
  `~540 m` plan diameter, buried `-80 m` apron skirt, closed bottom cap).
- Zero alpine snow caps, zero jagged crags, zero stair-step sea cliffs.
- Warm sunlit olive-sage hill crests, sun-baked golden ochre lower flanks, and
  soft warm Mediterranean valley mist (`#DACEB5`) via smooth COLOR_0 over
  shared `plaster_warm_wine.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_massif_vineyard_hills.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pp_mount_penguin import fbm3_np, sstep_np
from pp_massifs import HEX_RINGS, SKIRT_Z, _build_hex_disk_topology, _outer_concave_ground

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
TARGET_DIR = os.path.join(ROOT, "target")

ASSET_ID = "pp_massif_vineyard_hills"
TEX_NAME = "plaster_warm_wine.png"
PEAK_Z_TARGET = 136.0


def build_material(tex_path: str) -> bpy.types.Material:
    if not os.path.isfile(tex_path):
        raise FileNotFoundError(f"missing {tex_path}")
    mat = bpy.data.materials.new(name="Vineyard_Hills_Massif")
    mat.use_backface_culling = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(tex_path, check_existing=True)
    img.colorspace_settings.name = "sRGB"
    tex.image = img
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "COLOR_0"
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    nt.links.new(tex.outputs["Color"], mix.inputs["A"])
    nt.links.new(vc.outputs["Color"], mix.inputs["B"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _hill_height(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Three overlapping smooth Tuscan rolling hill domes with soft saddle passes."""
    # Broad main hill dome
    d1 = ((x - 15.0) / 215.0) ** 2 + ((y - 10.0) / 145.0) ** 2
    h1 = PEAK_Z_TARGET * np.exp(-d1 * 1.15)
    # West rolling shoulder dome
    d2 = ((x + 155.0) / 165.0) ** 2 + ((y + 25.0) / 125.0) ** 2
    h2 = (PEAK_Z_TARGET * 0.78) * np.exp(-d2 * 1.25)
    # East sunlit wine-hill swell
    d3 = ((x - 175.0) / 150.0) ** 2 + ((y - 30.0) / 115.0) ** 2
    h3 = (PEAK_Z_TARGET * 0.68) * np.exp(-d3 * 1.30)

    # Smooth soft-max blend so hills flow organically with zero sharp kinks
    h = np.maximum(np.maximum(h1, h2), h3) + 0.14 * np.minimum(h1, np.maximum(h2, h3))
    # Gentle low-frequency pastoral undulations (never craggy!)
    undul = (fbm3_np(x * 0.0045, y * 0.0045, np.zeros_like(x), 471.0) - 0.5) * 18.0
    rad = np.hypot(x / 275.0, y / 210.0)
    envelope = 1.0 - sstep_np(0.72, 1.04, rad)
    return np.maximum(0.0, (h + undul) * envelope)


def build_massif(mat: bpy.types.Material) -> bpy.types.Object:
    # Build smooth hex-disk topology with buried -80 m flared skirt (exact massif contract)
    ux, uy, ur, disk_faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)
    plan_mod = 1.0 + 0.08 * np.cos(2.0 * ang) + 0.04 * np.sin(3.0 * ang + 0.5)
    xs = ux * 280.0 * plan_mod
    ys = uy * 210.0 * plan_mod

    zs = _hill_height(xs, ys)
    ground_env = _outer_concave_ground(ur, start_u=0.60, power=1.60)
    zs = np.maximum(0.0, zs * ground_env)
    zs[ur >= 0.999] = 0.0
    z_max = float(np.max(zs))
    if z_max > 1.0:
        zs *= PEAK_Z_TARGET / z_max

    bm = bmesh.new()
    bm_verts = [bm.verts.new((float(x), float(y), float(z))) for x, y, z in zip(xs, ys, zs)]
    for i0, i1, i2 in disk_faces:
        f = bm.faces.new((bm_verts[i0], bm_verts[i1], bm_verts[i2]))
        f.smooth = True

    perim = [bm_verts[idx] for idx in outer_ids]
    n_p = len(perim)
    cx = sum(v.co.x for v in perim) / n_p
    cy = sum(v.co.y for v in perim) / n_p
    skirt_rings = [perim]
    for scale_xy, sz in ((1.03, -32.0), (1.06, SKIRT_Z)):
        ring = []
        for pv in perim:
            ring.append(bm.verts.new(Vector((cx + (pv.co.x - cx) * scale_xy, cy + (pv.co.y - cy) * scale_xy, sz))))
        skirt_rings.append(ring)
    for ri in range(len(skirt_rings) - 1):
        r_up, r_dn = skirt_rings[ri], skirt_rings[ri + 1]
        for k in range(n_p):
            kn = (k + 1) % n_p
            bm.faces.new((r_dn[k], r_dn[kn], r_up[kn])).smooth = True
            bm.faces.new((r_dn[k], r_up[kn], r_up[k])).smooth = True
    bot_c = bm.verts.new((cx, cy, SKIRT_Z))
    bot_ring = skirt_rings[-1]
    for k in range(n_p):
        kn = (k + 1) % n_p
        bm.faces.new((bot_ring[kn], bot_ring[k], bot_c)).smooth = False

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.triangulate(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    mesh.materials.append(mat)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)

    # Smooth vertex colours + oblique UVs: warm sunlit Tuscan olive/ochre hills fading into golden mist
    coords = np.array([tuple(v.co) for v in mesh.vertices], dtype=np.float64)
    vnorms = np.array([tuple(v.normal) for v in mesh.vertices], dtype=np.float64)
    vx, vy, vz = coords[:, 0], coords[:, 1], coords[:, 2]
    nx, ny, nz = vnorms[:, 0], vnorms[:, 1], vnorms[:, 2]

    macro = fbm3_np(vx * 0.007, vy * 0.007, vz * 0.010, 477.0)
    alt_t = sstep_np(-15.0, PEAK_Z_TARGET * 0.92, vz)
    lit = sstep_np(-0.35, 0.65, 0.55 * nx + 0.45 * ny + 0.70 * nz)

    # Over warm cream plaster_warm_wine.png (~0.88, 0.81, 0.69), paint sRGB-friendly lush olive & warm ochre hills
    # Remember Blender BYTE_COLOR stores sRGB -> converts to linear on glTF export; keep >= 0.60 sRGB!
    c_olive_shd = np.array([0.60, 0.69, 0.60], dtype=np.float64)   # shaded distant olive-cypress slope
    c_olive_lit = np.array([0.74, 0.84, 0.62], dtype=np.float64)   # sunlit vine-hill crest
    c_ochre_mid = np.array([0.86, 0.80, 0.66], dtype=np.float64)   # warm Tuscan tilled hillside
    c_haze = np.array([0.92, 0.90, 0.84], dtype=np.float64)        # warm Mediterranean horizon veil

    hill = c_olive_shd[None, :] * (1.0 - lit[:, None]) + c_olive_lit[None, :] * lit[:, None]
    patch = sstep_np(0.32, 0.68, macro)[:, None] * 0.45
    hill = hill * (1.0 - patch) + c_ochre_mid[None, :] * patch
    # Soft atmospheric veil rising slightly on upper crests and lower valley skirts
    haze_t = (0.30 + 0.24 * (1.0 - alt_t) + 0.16 * alt_t)[:, None]
    rgb = np.clip(hill * (1.0 - haze_t) + c_haze[None, :] * haze_t, 0.60, 0.98)

    loop_vids = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    uv = np.column_stack(((vx * 0.6 + vy * 0.4) / 140.0, (vz * 0.7 - vx * 0.2) / 120.0))
    uv_layer = mesh.uv_layers.new(name="UVMap")
    uv_layer.data.foreach_set("uv", uv[loop_vids].astype(np.float32).ravel())

    ca = mesh.color_attributes.new(name="COLOR_0", type="BYTE_COLOR", domain="CORNER")
    rgba = np.ones((len(loop_vids), 4), dtype=np.float32)
    rgba[:, :3] = rgb[loop_vids]
    ca.data.foreach_set("color", rgba.ravel())
    mesh.color_attributes.active_color = ca
    mesh.color_attributes.render_color_index = 0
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
    for img in doc.get("images", []):
        img["uri"] = f"../textures/{TEX_NAME}"
    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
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
    mats = [m.get("name", "") for m in doc.get("materials", [])]
    surfaces = []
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


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    mat = build_material(os.path.join(TEX_DIR, TEX_NAME))
    obj = build_massif(mat)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    print("PP_MASSIF_VINEYARD_HILLS_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
