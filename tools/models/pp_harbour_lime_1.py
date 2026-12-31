# SPDX-License-Identifier: CC0-1.0
"""Harbour street & dock small-leaved lime tree (`pp_harbour_lime_1`) + shared `bark_lime.png` & `foliage_lime.png`.

Harbour kit (`docs/courses/harbour-kit.md`) owns this mesh. Replaces alpine pines
and weeping willows on harbour streets, hillsides, and the Fish Quay dock.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Target height: 12.80 m crown above Z = 0; footprint radius ~5.20 m.
- Buried buttress roots to Z = -2.20 m, closed bottom cap (`origin_at_base: false`, `lift_m: 0.0`).
- Triangle budget: 2,800-3,600 tris, 0 inverted shells, linear COLOR_0 >= 0.27.
- Upright oval/domed crown of sculpted opaque `subdivisions=2` leaf cushions,
  visible fluted trunk, primary and secondary branch forks. Zero alpha cards,
  zero weeping trails, zero conical conifer tiers.
- Authors shared 512x512 matte `bark_lime.png` and `foliage_lime.png` if absent.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_harbour_lime_1.py"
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
from pp_coast_pine_a import _fbm_grid, _write_png_atomic, add_tube, clamp01, lerp, safe_lin_vcol, smoothstep

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_harbour_lime_1"
BARK_TEX = "bark_lime.png"
FOLIAGE_TEX = "foliage_lime.png"
TEX_SIZE = 512

HEIGHT_M = 12.80
ROOT_DEPTH_M = 2.20
TRI_MIN = 2400
TRI_MAX = 3800


def ensure_lime_textures(out_dir: str, force: bool = False) -> tuple[str, str]:
    bark_path = os.path.join(out_dir, BARK_TEX)
    fol_path = os.path.join(out_dir, FOLIAGE_TEX)
    n = TEX_SIZE

    if force or not os.path.isfile(bark_path):
        ridges = _fbm_grid(n, 10, 3, 3, seed=7103)
        plates = _fbm_grid(n, 6, 4, 2, seed=7121)
        grain = _fbm_grid(n, 16, 4, 2, seed=7151)
        t = np.clip(
            0.46 * (1.0 - np.abs(ridges - 0.5) * 2.2) + 0.34 * plates + 0.20 * grain,
            0.0,
            1.0,
        )
        # Warm grey-taupe European lime (Tilia cordata) bark (#8B8174 mid)
        dark = np.array([0.33, 0.30, 0.27], dtype=np.float32)
        mid = np.array([0.545, 0.506, 0.455], dtype=np.float32)
        lit = np.array([0.67, 0.63, 0.57], dtype=np.float32)
        bark = np.where(
            t[..., None] < 0.50,
            dark + (mid - dark) * (t[..., None] / 0.50),
            mid + (lit - mid) * ((t[..., None] - 0.50) / 0.50),
        )
        _write_png_atomic(bark_path, bark)

    if force or not os.path.isfile(fol_path):
        macro = _fbm_grid(n, 4, 4, 3, seed=7207)
        leaves = _fbm_grid(n, 13, 13, 3, seed=7229)
        dapple = _fbm_grid(n, 8, 8, 2, seed=7243)
        t = np.clip(0.42 * macro + 0.40 * leaves + 0.18 * dapple, 0.0, 1.0)
        # Vibrant harbour small-leaved lime green (#5E8A3E mid, warm sunlit tips, cool maritime shade)
        deep = np.array([0.235, 0.385, 0.215], dtype=np.float32)
        mid = np.array([0.369, 0.541, 0.243], dtype=np.float32)
        sun = np.array([0.555, 0.690, 0.325], dtype=np.float32)
        fol = np.where(
            t[..., None] < 0.50,
            deep + (mid - deep) * (t[..., None] * 2.0),
            mid + (sun - mid) * ((t[..., None] - 0.50) * 2.0),
        )
        _write_png_atomic(fol_path, fol)

    return bark_path, fol_path


def add_lime_cushion(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radii: tuple[float, float, float],
    seed: float,
    crown_h_norm: float,
) -> None:
    """Sculpted subdivisions=2 opaque lime foliage cushion with sunlit top and cool maritime shade."""
    res = bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    verts = res["verts"]
    rx, ry, rz = radii
    for v in verts:
        p = v.co
        lobe = (
            1.0
            + 0.13 * math.sin(p.x * 3.2 + seed) * math.cos(p.y * 2.9 - seed * 0.8)
            + 0.09 * math.cos(p.z * 3.1 + p.y * 2.3 + seed * 1.4)
        )
        z_scale = rz * (0.78 if p.z < 0.0 else 1.06)
        v.co = Vector(
            (
                center.x + p.x * rx * lobe,
                center.y + p.y * ry * lobe,
                center.z + p.z * z_scale * lobe,
            )
        )
    vert_set = set(verts)
    faces = {f for v in verts for f in v.link_faces if all(fv in vert_set for fv in f.verts)}
    for f in faces:
        f.material_index = 1
        f.smooth = True
        f.normal_update()
        for lp in f.loops:
            p = lp.vert.co
            d = p - center
            u = 0.5 + math.atan2(d.y, d.x) / math.tau
            vv = clamp01(0.5 + d.z / max(rz * 2.2, 0.2))
            lp[uv_layer].uv = (u * 2.0, vv * 2.0)
            up_w = smoothstep(-0.35, 0.65, lp.vert.normal.z)
            sun_w = clamp01(0.35 + 0.35 * crown_h_norm + 0.30 * up_w)
            r = lerp(0.35, 0.96, up_w) * lerp(0.88, 1.05, sun_w)
            g = lerp(0.46, 0.99, up_w) * lerp(0.90, 1.04, sun_w)
            b = lerp(0.46, 0.78, up_w) * lerp(1.06, 0.90, sun_w)
            lp[col_layer] = safe_lin_vcol(r, g, b)


def make_materials(bark_path: str, foliage_path: str) -> tuple[bpy.types.Material, bpy.types.Material]:
    def _opaque(name: str, path: str, rough: float) -> bpy.types.Material:
        mat = bpy.data.materials.new(name=name)
        mat.use_backface_culling = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(path, check_existing=True)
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
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        return mat

    return _opaque("Bark_Lime", bark_path, 0.86), _opaque("Foliage_Lime", foliage_path, 0.90)


def build_harbour_lime(bark_mat: bpy.types.Material, fol_mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # 1. Straight, stately fluted street-lime trunk with subtle natural character & buried stem (-2.20 m)
    trunk_pts = [
        Vector((0.0, 0.0, -ROOT_DEPTH_M)),
        Vector((0.0, 0.0, -1.10)),
        Vector((0.0, 0.0, -0.35)),
        Vector((0.0, 0.0, 0.0)),
        Vector((0.04, 0.02, 1.80)),
        Vector((0.09, -0.04, 3.60)),
        Vector((0.05, 0.03, 5.45)),
        Vector((0.02, 0.01, 7.10)),
    ]
    trunk_rads = [0.58, 0.52, 0.46, 0.41, 0.35, 0.31, 0.25, 0.17]
    add_tube(
        bm,
        uv_layer,
        col_layer,
        trunk_pts,
        trunk_rads,
        sides=12,
        mat_idx=0,
        root_lobes=6,
        flatten_bottom_z=-ROOT_DEPTH_M,
        seed=5.1,
    )

    # 2. 6 flared buried buttress roots down to -2.20 m
    for i in range(6):
        ang = (i / 6.0) * math.tau + 0.24
        dx, dy = math.cos(ang), math.sin(ang)
        pts = [
            Vector((dx * 1.02, dy * 1.02, -ROOT_DEPTH_M)),
            Vector((dx * 0.92, dy * 0.92, -0.65)),
            Vector((dx * 0.72, dy * 0.72, 0.14)),
            Vector((dx * 0.24, dy * 0.24, 1.15)),
        ]
        add_tube(
            bm,
            uv_layer,
            col_layer,
            pts,
            [0.16, 0.19, 0.17, 0.11],
            sides=7,
            mat_idx=0,
            flatten_bottom_z=-ROOT_DEPTH_M,
        )

    # 3. 6 upright ascending primary limbs + paired secondary forks
    limbs = [
        (Vector((0.07, -0.02, 4.35)), Vector((1.75, 0.95, 6.45)), Vector((2.65, 1.45, 7.85)), 0.16),
        (Vector((0.06, 0.01, 4.55)), Vector((-1.65, 1.20, 6.65)), Vector((-2.50, 1.80, 8.05)), 0.16),
        (Vector((0.05, -0.02, 4.70)), Vector((-1.50, -1.45, 6.80)), Vector((-2.25, -2.15, 8.20)), 0.15),
        (Vector((0.06, -0.03, 4.90)), Vector((1.55, -1.40, 7.00)), Vector((2.35, -2.05, 8.40)), 0.15),
        (Vector((0.03, 0.02, 5.55)), Vector((0.20, 0.85, 8.15)), Vector((0.35, 1.35, 9.85)), 0.14),
        (Vector((0.02, -0.01, 5.85)), Vector((-0.35, -0.75, 8.35)), Vector((-0.55, -1.15, 10.10)), 0.14),
    ]
    for p0, p1, p2, r0 in limbs:
        add_tube(bm, uv_layer, col_layer, [p0, p1, p2], [r0, r0 * 0.64, r0 * 0.34], sides=7, mat_idx=0)
        side = Vector((-(p2.y - p0.y), p2.x - p0.x, 0.0))
        if side.length > 1e-4:
            side.normalize()
        else:
            side = Vector((1.0, 0.0, 0.0))
        for sgn in (-1.0, 1.0):
            f_end = p1 + (p2 - p1) * 0.62 + side * (sgn * 0.90) + Vector((0.0, 0.0, 0.95))
            add_tube(
                bm,
                uv_layer,
                col_layer,
                [p1, (p1 + f_end) * 0.5, f_end],
                [r0 * 0.52, r0 * 0.34, r0 * 0.18],
                sides=6,
                mat_idx=0,
            )

    # 4. 16 upright oval/domed opaque leaf cushions forming a handsome harbour street-lime crown
    cushions = [
        # Lower skirt tier (z ~ 6.7 .. 7.4 m, wide rounded shoulder)
        (2.45, 1.35, 6.85, (1.85, 1.75, 1.40), 1.2, 0.35),
        (-2.35, 1.65, 7.05, (1.85, 1.75, 1.42), 2.5, 0.38),
        (-2.15, -1.95, 7.10, (1.80, 1.78, 1.40), 3.7, 0.40),
        (2.25, -1.85, 7.20, (1.82, 1.75, 1.42), 4.8, 0.42),
        (0.15, 2.75, 7.40, (1.78, 1.68, 1.38), 5.6, 0.46),
        (-0.20, -2.70, 7.35, (1.76, 1.68, 1.38), 6.4, 0.45),
        (2.75, -0.15, 7.30, (1.68, 1.72, 1.36), 6.9, 0.44),
        (-2.70, 0.05, 7.25, (1.68, 1.70, 1.36), 7.1, 0.43),
        # Mid-crown fullness tier (z ~ 8.7 .. 9.6 m)
        (1.95, 0.10, 8.95, (1.92, 1.85, 1.55), 7.3, 0.66),
        (-1.90, 0.20, 9.05, (1.90, 1.82, 1.55), 8.5, 0.68),
        (0.10, 1.85, 9.35, (1.88, 1.82, 1.55), 9.4, 0.72),
        (-0.05, -1.85, 9.25, (1.86, 1.80, 1.52), 10.6, 0.70),
        # Upper oval dome & sunlit peak (z ~ 10.5 .. 11.4 m -> scaled cleanly to 12.80 m)
        (1.15, 0.85, 10.50, (1.72, 1.68, 1.48), 11.8, 0.86),
        (-1.15, -0.85, 10.60, (1.70, 1.68, 1.48), 12.9, 0.88),
        (-0.85, 0.95, 10.75, (1.65, 1.62, 1.45), 13.5, 0.90),
        (0.05, 0.05, 11.40, (1.82, 1.78, 1.56), 14.1, 1.00),
    ]
    for cx, cy, cz, rads, sd, hn in cushions:
        add_lime_cushion(bm, uv_layer, col_layer, Vector((cx, cy, cz)), rads, sd, hn)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])

    z_max = max(v.co.z for v in bm.verts)
    if z_max > 0.1:
        scale_z = HEIGHT_M / z_max
        for v in bm.verts:
            if v.co.z > 0.0:
                v.co.z *= scale_z

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(bark_mat)
    obj.data.materials.append(fol_mat)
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
        fname = BARK_TEX if "bark" in raw else FOLIAGE_TEX
        img["uri"] = f"../textures/{fname}"
        img["name"] = fname
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.86 if "Bark" in mat.get("name", "") else 0.90
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    mn = [math.inf] * 3
    mx = [-math.inf] * 3
    tris = 0
    min_c0 = math.inf
    max_r = 0.0
    surfs = []
    mats = [m["name"] for m in doc.get("materials", [])]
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
        ptris = doc["accessors"][prim["indices"]]["count"] // 3
        tris += ptris
        surfs.append({"material": mats[prim["material"]], "triangles": ptris})

    assert TRI_MIN <= tris <= TRI_MAX, f"{ASSET_ID}: tris={tris} outside [{TRI_MIN}..{TRI_MAX}]"
    assert min_c0 >= 0.27, f"{ASSET_ID}: COLOR_0 linear min {min_c0:.4f} < 0.27"
    assert abs(mn[1] - (-ROOT_DEPTH_M)) <= 0.05, f"{ASSET_ID}: min_y={mn[1]:.3f}"
    assert abs(mx[1] - HEIGHT_M) <= 0.08, f"{ASSET_ID}: max_y={mx[1]:.3f}"
    stats = {
        "id": ASSET_ID,
        "triangles": tris,
        "height_m": round(mx[1] - mn[1], 3),
        "above_ground_m": round(mx[1], 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(v, 3) for v in mn],
        "aabb_size_m": [round(mx[k] - mn[k], 3) for k in range(3)],
        "min_color0_lin": round(min_c0, 3),
        "surfaces": surfs,
    }
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    return stats


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bark_path, fol_path = ensure_lime_textures(TEX_DIR, force="--regen-tex" in sys.argv)
    bark_mat, fol_mat = make_materials(bark_path, fol_path)
    obj = build_harbour_lime(bark_mat, fol_mat)
    export_and_verify(obj)
    print("PP_HARBOUR_LIME_1_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
