# SPDX-License-Identifier: CC0-1.0
"""Coastal shade / dock broadleaf tree (`pp_coast_shade_1`) + shared `bark_coast_shade.png` & `foliage_coast_shade.png`.

Spec (`docs/courses/coast-kit.md`):
- Target height: 9.6 m above Z = 0; footprint ~8.4 m wide wind-sheared broadleaf crown.
- Buried buttress roots to Z = -2.20 m, closed bottom cap.
- Triangle budget: 2,200-3,800 tris.
- Parts: buried buttress roots; short sturdy trunk; primary limbs; secondary forks;
  sculpted subdivisions=2 opaque leaf cushions; windward shaved crown edge.
- Authors shared 512x512 matte `bark_coast_shade.png` and `foliage_coast_shade.png`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_coast_shade_1.py"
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
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pp_coast_pine_a import _fbm_grid, _write_png_atomic, add_tube, clamp01, lerp, safe_lin_vcol, smoothstep

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_coast_shade_1"
BARK_TEX = "bark_coast_shade.png"
FOLIAGE_TEX = "foliage_coast_shade.png"
TEX_SIZE = 512

HEIGHT_M = 9.60
ROOT_DEPTH_M = 2.20
TRI_MIN = 2200
TRI_MAX = 3800


def ensure_shade_textures(out_dir: str, force: bool = False) -> tuple[str, str]:
    bark_path = os.path.join(out_dir, BARK_TEX)
    fol_path = os.path.join(out_dir, FOLIAGE_TEX)
    n = TEX_SIZE

    if force or not os.path.isfile(bark_path):
        plates = _fbm_grid(n, 7, 4, 3, seed=4501)
        fiss = _fbm_grid(n, 11, 2, 2, seed=4513)
        salt = _fbm_grid(n, 4, 4, 2, seed=4519)
        t = np.clip(0.42 * plates + 0.38 * (1.0 - np.abs(fiss - 0.5) * 2.4) + 0.20 * salt, 0.0, 1.0)
        # Silvered maritime oak / sycamore bark
        dark = np.array([0.28, 0.27, 0.25], dtype=np.float32)
        mid = np.array([0.45, 0.43, 0.39], dtype=np.float32)
        lit = np.array([0.62, 0.60, 0.55], dtype=np.float32)
        bark = np.where(
            t[..., None] < 0.48,
            dark + (mid - dark) * (t[..., None] / 0.48),
            mid + (lit - mid) * ((t[..., None] - 0.48) / 0.52),
        )
        _write_png_atomic(bark_path, bark)

    if force or not os.path.isfile(fol_path):
        macro = _fbm_grid(n, 4, 4, 3, seed=4603)
        leaves = _fbm_grid(n, 12, 12, 3, seed=4621)
        t = np.clip(0.48 * macro + 0.52 * leaves, 0.0, 1.0)
        # Warm sun-dappled coastal holm-oak / harbour shade green
        deep = np.array([0.22, 0.36, 0.22], dtype=np.float32)
        mid = np.array([0.34, 0.50, 0.27], dtype=np.float32)
        sun = np.array([0.52, 0.64, 0.33], dtype=np.float32)
        fol = np.where(
            t[..., None] < 0.5,
            deep + (mid - deep) * (t[..., None] * 2.0),
            mid + (sun - mid) * ((t[..., None] - 0.5) * 2.0),
        )
        _write_png_atomic(fol_path, fol)

    return bark_path, fol_path


def add_leaf_cushion(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radii: tuple[float, float, float],
    seed: float,
    crown_h_norm: float,
) -> None:
    """Sculpted subdivisions=2 opaque foliage cushion with wind-sheared profile."""
    res = bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    verts = res["verts"]
    rx, ry, rz = radii
    for v in verts:
        p = v.co
        # Wind-sheared dome: slightly flatter underside, fuller sunlit top, subtle organic lobes
        lobe = (
            1.0
            + 0.14 * math.sin(p.x * 3.1 + seed) * math.cos(p.y * 2.7 - seed)
            + 0.10 * math.cos(p.z * 3.4 + p.x * 2.1 + seed * 1.3)
        )
        z_scale = rz * (0.76 if p.z < 0.0 else 1.08)
        # Wind shear pushes +X leeward edge slightly out and shaves -X windward face
        wx = p.x * rx * (1.12 if p.x > 0.0 else 0.86)
        v.co = Vector((
            center.x + wx * lobe,
            center.y + p.y * ry * lobe,
            center.z + p.z * z_scale * lobe,
        ))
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
            sun_w = clamp01(0.45 + 0.35 * (d.x / max(rx, 0.2)) + 0.20 * crown_h_norm)
            r = lerp(0.36, 0.94, up_w) * lerp(0.88, 1.06, sun_w)
            g = lerp(0.46, 0.98, up_w) * lerp(0.90, 1.04, sun_w)
            b = lerp(0.42, 0.78, up_w) * lerp(1.04, 0.90, sun_w)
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

    return _opaque("Bark_Coast_Shade", bark_path, 0.86), _opaque("Foliage_Coast_Shade", foliage_path, 0.90)


def build_shade_tree(bark_mat: bpy.types.Material, fol_mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # 1. Short sturdy fluted trunk with buried continuation to -2.20 m
    trunk_pts = [
        Vector((0.0, 0.0, -ROOT_DEPTH_M)),
        Vector((0.0, 0.0, -1.10)),
        Vector((0.0, 0.0, -0.35)),
        Vector((0.0, 0.0, 0.0)),
        Vector((0.08, 0.04, 1.30)),
        Vector((0.26, -0.05, 2.75)),
        Vector((0.45, 0.02, 4.10)),
    ]
    trunk_rads = [0.54, 0.50, 0.45, 0.40, 0.34, 0.30, 0.24]
    add_tube(
        bm, uv_layer, col_layer, trunk_pts, trunk_rads, sides=12,
        mat_idx=0, root_lobes=6, flatten_bottom_z=-ROOT_DEPTH_M, seed=2.4,
    )

    # 2. 6 flared buried buttress roots
    for i in range(6):
        ang = (i / 6.0) * math.tau + 0.35
        dx, dy = math.cos(ang), math.sin(ang)
        pts = [
            Vector((dx * 0.98, dy * 0.98, -ROOT_DEPTH_M)),
            Vector((dx * 0.90, dy * 0.90, -0.60)),
            Vector((dx * 0.74, dy * 0.74, 0.12)),
            Vector((dx * 0.22, dy * 0.22, 0.95)),
        ]
        add_tube(bm, uv_layer, col_layer, pts, [0.16, 0.19, 0.18, 0.11], sides=6, mat_idx=0, flatten_bottom_z=-ROOT_DEPTH_M)

    # 3. 5 spreading primary limbs + paired secondary forks carrying the broad wind-sheared crown
    limbs = [
        (Vector((0.30, -0.02, 3.15)), Vector((-1.45, -1.25, 5.10)), Vector((-2.10, -1.65, 6.20)), 0.17),
        (Vector((0.32, 0.04, 3.35)), Vector((-1.15, 1.55, 5.45)), Vector((-1.75, 2.15, 6.50)), 0.16),
        (Vector((0.40, 0.02, 3.65)), Vector((1.95, -1.35, 5.40)), Vector((3.05, -1.75, 6.55)), 0.18),
        (Vector((0.42, 0.02, 3.80)), Vector((2.15, 1.35, 5.65)), Vector((3.25, 1.75, 6.85)), 0.17),
        (Vector((0.45, 0.02, 4.00)), Vector((0.85, 0.10, 6.10)), Vector((1.45, -0.15, 7.65)), 0.16),
    ]
    for p0, p1, p2, r0 in limbs:
        add_tube(bm, uv_layer, col_layer, [p0, p1, p2], [r0, r0 * 0.66, r0 * 0.34], sides=7, mat_idx=0)
        side = Vector((-(p2.y - p0.y), p2.x - p0.x, 0.0)).normalized()
        for sgn in (-1.0, 1.0):
            f_end = p1 + (p2 - p1) * 0.65 + side * (sgn * 0.92) + Vector((0.32, 0.0, 0.72))
            add_tube(bm, uv_layer, col_layer, [p1, (p1 + f_end) * 0.5, f_end], [r0 * 0.54, r0 * 0.36, r0 * 0.20], sides=6, mat_idx=0)

    # 4. 16 sculpted opaque leaf cushions forming a lush, wide, wind-sheared harbour shade crown
    cushions = [
        # (cx, cy, cz, (rx, ry, rz), seed, h_norm)
        (-1.95, -1.45, 5.85, (1.50, 1.40, 1.08), 1.1, 0.44),
        (-1.60, 1.75, 6.15, (1.48, 1.42, 1.12), 2.3, 0.50),
        (-0.45, -2.25, 6.20, (1.52, 1.38, 1.10), 3.7, 0.53),
        (0.05, 2.35, 6.45, (1.55, 1.42, 1.12), 4.9, 0.58),
        (2.45, -1.65, 6.30, (1.80, 1.50, 1.18), 5.4, 0.56),
        (2.65, 1.55, 6.60, (1.80, 1.50, 1.18), 6.8, 0.62),
        (3.25, -0.05, 6.85, (1.72, 1.60, 1.20), 7.5, 0.67),
        (-2.25, 0.15, 6.35, (1.35, 1.45, 1.05), 8.2, 0.55),
        (-0.85, 0.15, 7.20, (1.62, 1.55, 1.22), 9.1, 0.74),
        (0.95, -1.05, 7.50, (1.80, 1.55, 1.28), 10.4, 0.81),
        (1.15, 1.05, 7.65, (1.80, 1.55, 1.28), 11.7, 0.84),
        (2.45, -0.75, 7.45, (1.60, 1.40, 1.18), 12.9, 0.80),
        (2.55, 0.80, 7.55, (1.58, 1.38, 1.18), 13.6, 0.82),
        (-0.15, -1.15, 7.60, (1.52, 1.40, 1.18), 14.2, 0.83),
        (0.25, -0.10, 8.30, (1.72, 1.62, 1.28), 15.3, 0.96),
        (1.75, 0.05, 8.25, (1.65, 1.48, 1.26), 16.5, 1.00),
    ]
    for cx, cy, cz, rads, sd, hn in cushions:
        add_leaf_cushion(bm, uv_layer, col_layer, Vector((cx, cy, cz)), rads, sd, hn)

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
    }
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    return stats


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bark_path, fol_path = ensure_shade_textures(TEX_DIR, force="--regen-tex" in sys.argv)
    bark_mat, fol_mat = make_materials(bark_path, fol_path)
    obj = build_shade_tree(bark_mat, fol_mat)
    export_and_verify(obj)
    print("PP_COAST_SHADE_1_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
