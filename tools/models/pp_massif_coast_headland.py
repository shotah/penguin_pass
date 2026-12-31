# SPDX-License-Identifier: CC0-1.0
"""Distant coastal headland horizon massif (`pp_massif_coast_headland`).

Spec (`docs/courses/coast-kit.md`):
- Target height: +108 m above Z = 0; footprint ~520 m plan diameter.
- Buried flared apron to Z = -80.0 m (alpine massif contract), closed flat bottom.
- Triangle budget: alpine massif craft (~4,836 tris).
- Silhouette: low coastal headland on the sea skyline with a bold sea-cliff lip
  toward the water (+Y -> glTF -Z), gentler inland dune/grass back-slope, and
  one secondary cape head. Quieter than an alpine mountain peak.
- Reuses `rock_coast_headland.png` read-only with distance haze COLOR_0 toward `#8FB4C4`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_massif_coast_headland.py"
"""

from __future__ import annotations

import json
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_mount_penguin as alpine
from pp_mount_penguin import clamp, fbm3_np, srgb_to_lin_np, sstep_np
from pp_massifs import HEX_RINGS, SKIRT_Z, _build_hex_disk_topology, _outer_concave_ground, smax_np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_massif_coast_headland"
TEX_NAME = "rock_coast_headland.png"
MAT_NAME = "Coast_Headland_Massif"
PEAK_Z_TARGET = 108.0


def build_coast_massif_material(tex_path: str, mat_name: str = MAT_NAME) -> bpy.types.Material:
    assert os.path.isfile(tex_path), f"Missing {tex_path}"
    mat = bpy.data.materials.new(name=mat_name)
    mat.use_backface_culling = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(tex_path, check_existing=True)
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
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def paint_coast_massif(obj: bpy.types.Object, peak_z: float, haze_strength: float = 0.34, seed: float = 611.0) -> None:
    """Paint sea-cliff rock, muted coastal grass crown, and distant sea-haze `#8FB4C4` COLOR_0."""
    mesh = obj.data
    coords = np.array([tuple(v.co) for v in mesh.vertices], dtype=np.float64)
    vnorms = np.array([tuple(v.normal) for v in mesh.vertices], dtype=np.float64)
    vx, vy, vz = coords[:, 0], coords[:, 1], coords[:, 2]
    nx, ny, nz = vnorms[:, 0], vnorms[:, 1], vnorms[:, 2]

    macro = fbm3_np(vx * 0.008, vy * 0.008, vz * 0.014, seed + 13.7) - 0.5
    alt_t = sstep_np(0.0, peak_z * 0.92, vz)
    steep = 1.0 - sstep_np(0.55, 0.88, nz)
    flat_cap = sstep_np(0.70, 0.94, nz) * sstep_np(peak_z * 0.30, peak_z * 0.72, vz)
    lit = sstep_np(-0.30, 0.62, 0.62 * nx + 0.45 * ny + 0.64 * nz)

    # Seamless oblique UVs
    u_coord = (vx * 0.72 + vy * 0.48 + vz * 0.25) / 110.0 + 0.14 * macro
    v_coord = (vz * 0.65 - vx * 0.20 + vy * 0.22) / 90.0 + 0.10 * macro
    loop_vids = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    uv = np.column_stack((u_coord, v_coord))
    for ex in list(mesh.uv_layers):
        mesh.uv_layers.remove(ex)
    uv_layer = mesh.uv_layers.new(name="UVMap")
    uv_layer.data.foreach_set("uv", uv[loop_vids].astype(np.float32).ravel())

    # Linear COLOR_0 palette over rock_coast_headland.png (~#8A8176)
    c_cliff_lit = np.array([0.96, 0.92, 0.86], dtype=np.float64)
    c_cliff_shd = np.array([0.52, 0.68, 0.80], dtype=np.float64)  # cool coastal sea-shadow
    c_crown_turf = np.array([0.66, 0.82, 0.54], dtype=np.float64) # muted coastal headland grass
    c_sea_haze = np.array([0.74, 0.88, 0.98], dtype=np.float64)   # distant `#8FB4C4` sea veil

    rock = c_cliff_shd * (1.0 - lit[:, None]) + c_cliff_lit * lit[:, None]
    col_lin = rock * (1.0 - flat_cap[:, None] * 0.62) + c_crown_turf * (flat_cap[:, None] * 0.62)

    # Distance aerial sea-haze veil across flanks and lower waterline
    haze_t = np.clip(haze_strength + 0.16 * (1.0 - alt_t) + 0.08 * macro, 0.12, 0.68)[:, None]
    col_lin = col_lin * (1.0 - haze_t) + c_sea_haze * haze_t

    # Buried -80 m sea apron grounded in cool sea-slate
    skirt_t = sstep_np(6.0, -40.0, vz)[:, None]
    c_skirt = np.array([0.42, 0.56, 0.68], dtype=np.float64)
    col_lin = col_lin * (1.0 - skirt_t) + c_skirt * skirt_t

    col_lin = np.clip(col_lin, 0.30, 1.00)
    for ex in list(mesh.color_attributes):
        mesh.color_attributes.remove(ex)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0
    rgba = np.ones((len(mesh.loops), 4), dtype=np.float32)
    rgba[:, :3] = col_lin[loop_vids].astype(np.float32)
    layer.data.foreach_set("color", rgba.ravel())


def build_headland_massif(mat: bpy.types.Material) -> bpy.types.Object:
    ux, uy, ur, disk_faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)
    plan_mod = 1.0 + 0.10 * np.cos(2.0 * (ang - 0.18)) + 0.05 * np.sin(3.0 * ang + 0.4)
    # ~520 m wide E-W coastal promontory by ~360 m deep
    x = ux * 242.0 * plan_mod
    y = uy * 168.0 * plan_mod

    # Broad stepped sea-headland promontory: steep sea-cliff lip on +Y (front),
    # gentler terraced backslope toward -Y, plus a secondary west cape head.
    # Primary cape plateau centered near (38, 12)
    dx1 = (x - 38.0) / 145.0
    dy1 = (y - 12.0) / 96.0
    # Asymmetric steepness on +Y sea face
    dy1_asym = np.where(y > 12.0, dy1 * 1.48, dy1 * 0.86)
    r1 = np.sqrt(dx1 * dx1 + dy1_asym * dy1_asym + 0.08)
    head1 = 108.0 * np.exp(-1.15 * (r1 ** 2.15))

    # Secondary west cape promontory (-118, -14, ~74 m)
    dx2 = (x + 118.0) / 108.0
    dy2 = (y + 14.0) / 84.0
    dy2_asym = np.where(y > -14.0, dy2 * 1.38, dy2 * 0.88)
    r2 = np.sqrt(dx2 * dx2 + dy2_asym * dy2_asym + 0.08)
    head2 = 76.0 * np.exp(-1.22 * (r2 ** 2.05))

    # Connecting neck saddle between the two cape heads
    dx3 = (x + 42.0) / 120.0
    dy3 = (y + 2.0) / 68.0
    r3 = np.sqrt(dx3 * dx3 + dy3 * dy3 + 0.08)
    neck = 64.0 * np.exp(-1.30 * (r3 ** 2.10))

    z = smax_np(head1, head2, 12.0)
    z = smax_np(z, neck, 14.0)

    # Subtle coastal geological cleavage & sea-cliff terraces
    relief = (fbm3_np(x * 0.012, y * 0.012, z * 0.025, 409.1) - 0.5) * 14.0
    z = np.maximum(0.0, z + relief * sstep_np(0.08, 0.40, ur) * (1.0 - sstep_np(0.75, 1.0, ur)))

    ground_env = _outer_concave_ground(ur, start_u=0.58, power=1.55)
    z = np.maximum(0.0, z * ground_env)
    z[ur >= 0.999] = 0.0
    z_max = float(np.max(z))
    if z_max > 1.0:
        z *= PEAK_Z_TARGET / z_max

    bm = bmesh.new()
    v_is_skirt = bm.verts.layers.int.new("is_skirt")
    disk_verts = []
    for i in range(len(x)):
        v = bm.verts.new(Vector((float(x[i]), float(y[i]), float(z[i]))))
        v[v_is_skirt] = 1 if ur[i] >= 0.999 else 0
        disk_verts.append(v)
    for i0, i1, i2 in disk_faces:
        f = bm.faces.new((disk_verts[i0], disk_verts[i1], disk_verts[i2]))
        f.smooth = True

    perim = [disk_verts[idx] for idx in outer_ids]
    n_p = len(perim)
    cx = sum(v.co.x for v in perim) / n_p
    cy = sum(v.co.y for v in perim) / n_p
    skirt_rings = [perim]
    for scale_xy, sz in ((1.03, -32.0), (1.06, SKIRT_Z)):
        ring = []
        for pv in perim:
            v = bm.verts.new(Vector((cx + (pv.co.x - cx) * scale_xy, cy + (pv.co.y - cy) * scale_xy, sz)))
            v[v_is_skirt] = 2
            ring.append(v)
        skirt_rings.append(ring)
    for ri in range(len(skirt_rings) - 1):
        r_up, r_dn = skirt_rings[ri], skirt_rings[ri + 1]
        for k in range(n_p):
            kn = (k + 1) % n_p
            f1 = bm.faces.new((r_dn[k], r_dn[kn], r_up[kn]))
            f2 = bm.faces.new((r_dn[k], r_up[kn], r_up[k]))
            f1.smooth = True
            f2.smooth = True

    bot_ring = skirt_rings[-1]
    v_bot = bm.verts.new(Vector((cx, cy, SKIRT_Z)))
    v_bot[v_is_skirt] = 2
    for k in range(n_p):
        kn = (k + 1) % n_p
        f = bm.faces.new((bot_ring[kn], bot_ring[k], v_bot))
        f.smooth = False

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()
    sharp_rad = math.radians(58.0)
    for e in bm.edges:
        e.smooth = True if any(v[v_is_skirt] == 1 for v in e.verts) else (e.calc_face_angle(0.0) < sharp_rad)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    paint_coast_massif(obj, PEAK_Z_TARGET, haze_strength=0.32, seed=611.0)
    obj.data.update()
    return obj


def export_and_verify_massif(obj: bpy.types.Object, asset_id: str, mat_name: str, peak_target: float) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    out_path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    kw = dict(
        filepath=out_path,
        export_format="GLTF_SEPARATE",
        export_texture_dir="../textures",
        export_keep_originals=True,
        use_selection=True,
        export_apply=True,
        export_normals=True,
        export_texcoords=True,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
        export_materials="EXPORT",
        export_yup=True,
    )
    try:
        bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_all_vertex_colors", None)
        bpy.ops.export_scene.gltf(**kw)

    with open(out_path, encoding="utf-8") as f:
        doc = json.load(f)
    uri = f"../textures/{TEX_NAME}"
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
    doc["images"] = [{"name": TEX_NAME, "uri": uri}]
    if "textures" in doc and doc["textures"]:
        doc["textures"][0]["source"] = 0
        doc["textures"] = [doc["textures"][0]]
    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")
    for m in doc.get("materials", []):
        m["name"] = mat_name
        m["alphaMode"] = "OPAQUE"
        m.pop("alphaCutoff", None)
        m["doubleSided"] = False
        pbr = m.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["roughnessFactor"] = 0.96
        pbr["metallicFactor"] = 0.0
        if "baseColorTexture" in pbr:
            pbr["baseColorTexture"]["index"] = 0
        m.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    with open(out_path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    accessors, views = doc["accessors"], doc["bufferViews"]
    prim = doc["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]
    assert "COLOR_0" in attrs and "COLOR_1" not in attrs

    def read_vec(acc_idx: int, width: int) -> np.ndarray:
        acc = accessors[acc_idx]
        bv = views[acc["bufferView"]]
        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        return np.frombuffer(blob, dtype="<f4", count=acc["count"] * width, offset=start).reshape(-1, width)

    pos = read_vec(attrs["POSITION"], 3)
    i_acc = accessors[prim["indices"]]
    i_bv = views[i_acc["bufferView"]]
    idtype = {5121: "<u1", 5123: "<u2", 5125: "<u4"}[i_acc["componentType"]]
    indices = np.frombuffer(blob, dtype=idtype, count=i_acc["count"], offset=i_bv.get("byteOffset", 0) + i_acc.get("byteOffset", 0)).reshape(-1, 3)
    tris = int(indices.shape[0])
    shells, inverted, _ = alpine._check_closed_shells(pos, indices)
    assert shells == 1 and not inverted, f"{asset_id}: shells={shells} inverted={inverted}"

    c_acc = accessors[attrs["COLOR_0"]]
    c_bv = views[c_acc["bufferView"]]
    cs = c_bv.get("byteOffset", 0) + c_acc.get("byteOffset", 0)
    ncomp = 4 if c_acc["type"] == "VEC4" else 3
    ctype = c_acc["componentType"]
    if ctype == 5123:
        c_lin = np.frombuffer(blob, dtype="<u2", count=c_acc["count"] * ncomp, offset=cs).reshape(-1, ncomp)[:, :3] / 65535.0
    else:
        c_lin = np.frombuffer(blob, dtype="<f4", count=c_acc["count"] * ncomp, offset=cs).reshape(-1, ncomp)[:, :3]
    c_min = float(c_lin.min())
    assert c_min >= 0.27, f"{asset_id}: COLOR_0 linear min {c_min:.4f} < 0.27"

    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)
    assert abs(float(mins[1]) - SKIRT_Z) <= 0.05, f"{asset_id}: min_y={mins[1]}"
    assert abs(float(maxs[1]) - peak_target) <= 0.5, f"{asset_id}: max_y={maxs[1]}"
    stats = {
        "id": asset_id,
        "triangles": tris,
        "height_m": round(float(maxs[1] - mins[1]), 3),
        "above_ground_m": round(float(maxs[1]), 3),
        "footprint_radius_m": round(float(np.max(np.hypot(pos[:, 0], pos[:, 2]))), 3),
        "aabb_min_m": [round(float(v), 3) for v in mins],
        "aabb_size_m": [round(float(maxs[k] - mins[k]), 3) for k in range(3)],
        "min_color0_lin": round(c_min, 3),
    }
    print(f"VERIFIED {asset_id}: {json.dumps(stats)}")
    return stats


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tex_path = os.path.join(TEX_DIR, TEX_NAME)
    mat = build_coast_massif_material(tex_path, MAT_NAME)
    obj = build_headland_massif(mat)
    export_and_verify_massif(obj, ASSET_ID, MAT_NAME, PEAK_Z_TARGET)
    print("PP_MASSIF_COAST_HEADLAND_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
