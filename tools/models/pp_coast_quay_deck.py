# SPDX-License-Identifier: CC0-1.0
"""Coastal timber boardwalk & dressed seawall-granite quay deck (`pp_coast_quay_deck`).

Dedicated Coast Kit paving slab replacing alpine `pp_plaza_slab` / `pp_sidewalk_slab`
in `harbour_front` and `lighthouse` kits:
- Modular 10.0 m x 10.0 m coastal deck (`X, Y in [-5.0, +5.0] m`), top at `Z = +0.14 m`.
- Dressed coastal seawall-granite perimeter kerb (`0.48 m` wide, chamfered coping)
  framing recessed salt-silvered coastal timber boardwalk planks with subtle plank
  relief, recessed timber runner sleepers, and forged-iron corner tie plates.
- Outward-battered coastal granite foundation skirt descending solidly to `Z = -1.60 m`
  with closed bottom cap (`origin_at_base: false`, `lift_m: 0.0`) so edges never float
  on beach dunes or headland slopes.
- Reuses existing coastal textures read-only: `stone_coast_seawall.png`,
  `wood_coast_weathered.png`, and `mat_forged_iron.png`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_coast_quay_deck.py"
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

ASSET_ID = "pp_coast_quay_deck"
STONE_TEX = "stone_coast_seawall.png"
WOOD_TEX = "wood_coast_weathered.png"
IRON_TEX = "mat_forged_iron.png"

HALF_W = 5.00
DECK_Z = 0.14
SKIRT_Z0 = -1.60
KERB_W = 0.48

MAT_STONE = 0
MAT_WOOD = 1
MAT_IRON = 2


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def ao_col(v: float, cool: float = 0.0, warm: float = 0.0) -> tuple[float, float, float, float]:
    # bmesh loop color layer is sRGB; keep every channel >= 0.60 sRGB (linear >= 0.31 > 0.27).
    v = max(0.62, min(1.0, v))
    return (
        max(0.59, clamp01(v - cool * 0.05 + warm * 0.03)),
        max(0.59, clamp01(v - cool * 0.015 + warm * 0.015)),
        max(0.59, clamp01(v + cool * 0.04 - warm * 0.02)),
        1.0,
    )


def _ensure_outward(faces: list[bmesh.types.BMFace]) -> None:
    vol6 = 0.0
    for f in faces:
        vs = f.verts
        p0 = vs[0].co
        for k in range(1, len(vs) - 1):
            vol6 += p0.dot(vs[k].co.cross(vs[k + 1].co))
    if vol6 < 0.0:
        for f in faces:
            f.normal_flip()
    for f in faces:
        f.normal_update()


def _world_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_WOOD:
        if az >= ax and az >= ay:
            return (p.y * 0.46, p.x * 0.34)
        return ((p.x if ay >= ax else p.y) * 0.46, p.z * 0.46)
    scale = 0.42 if mat_idx == MAT_STONE else 1.2
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ax >= ay:
        return (p.y * scale, p.z * scale)
    return (p.x * scale, p.z * scale)


def add_prism(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    co: list[Vector],
    mat_idx: int,
    c_bot,
    c_top,
) -> None:
    verts = [bm.verts.new(p) for p in co]
    specs = [
        [0, 3, 2, 1], [4, 5, 6, 7],
        [0, 1, 5, 4], [2, 3, 7, 6],
        [3, 0, 4, 7], [1, 2, 6, 5],
    ]
    faces = []
    for idxs in specs:
        f = bm.faces.new([verts[i] for i in idxs])
        f.material_index = mat_idx
        f.smooth = True
        faces.append(f)
    _ensure_outward(faces)
    z_mid = 0.5 * (min(p.z for p in co) + max(p.z for p in co))
    for f in faces:
        n = f.normal
        for lp in f.loops:
            lp[uv_layer].uv = _world_uv(lp.vert.co, n, mat_idx)
            lp[col_layer] = c_top if lp.vert.co.z >= z_mid else c_bot


def add_box(
    bm, uv_layer, col_layer,
    x0: float, x1: float, y0: float, y1: float, z0: float, z1: float,
    mat_idx: int, c_bot, c_top,
) -> None:
    co = [
        Vector((x0, y0, z0)), Vector((x1, y0, z0)), Vector((x1, y1, z0)), Vector((x0, y1, z0)),
        Vector((x0, y0, z1)), Vector((x1, y0, z1)), Vector((x1, y1, z1)), Vector((x0, y1, z1)),
    ]
    add_prism(bm, uv_layer, col_layer, co, mat_idx, c_bot, c_top)


def make_materials() -> list[bpy.types.Material]:
    tex_map = [
        ("Coast_QuayDeckStone", os.path.join(TEX_DIR, STONE_TEX), 0.90, 0.0),
        ("Coast_QuayDeckTimber", os.path.join(TEX_DIR, WOOD_TEX), 0.84, 0.0),
        ("Coast_QuayDeckIron", os.path.join(TEX_DIR, IRON_TEX), 0.52, 0.65),
    ]
    mats = []
    for name, path, rough, metal in tex_map:
        assert os.path.isfile(path), f"Missing {path}"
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
        bsdf.inputs["Metallic"].default_value = metal
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


def build_coast_quay_deck(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    c_sk_bot = ao_col(0.62, cool=0.55)
    c_sk_top = ao_col(0.84, cool=0.18, warm=0.06)
    c_kerb_lo = ao_col(0.80, cool=0.10)
    c_kerb_hi = ao_col(0.96, warm=0.08)
    c_wood_lo = ao_col(0.76, cool=0.06)
    c_wood_hi = ao_col(0.95, warm=0.08)
    c_iron_lo = ao_col(0.64, cool=0.18)
    c_iron_hi = ao_col(0.84, cool=0.08)

    # 1. Buried outward-battered coastal granite seawall skirt (-1.60 m to 0.0 m)
    hb_bot = HALF_W + 0.14
    add_prism(
        bm, uv_layer, col_layer,
        [
            Vector((-hb_bot, -hb_bot, SKIRT_Z0)), Vector((hb_bot, -hb_bot, SKIRT_Z0)),
            Vector((hb_bot, hb_bot, SKIRT_Z0)), Vector((-hb_bot, hb_bot, SKIRT_Z0)),
            Vector((-HALF_W, -HALF_W, 0.02)), Vector((HALF_W, -HALF_W, 0.02)),
            Vector((HALF_W, HALF_W, 0.02)), Vector((-HALF_W, HALF_W, 0.02)),
        ],
        MAT_STONE, c_sk_bot, c_sk_top,
    )

    # 2. Dressed coastal granite perimeter kerb coping framing the timber boardwalk (0.0..0.145 m)
    inner = HALF_W - KERB_W
    # Four perimeter stone coping strips (chamfered top)
    kerb_bars = [
        (-HALF_W, HALF_W, -HALF_W, -inner),
        (-HALF_W, HALF_W, inner, HALF_W),
        (-HALF_W, -inner, -inner, inner),
        (inner, HALF_W, -inner, inner),
    ]
    for x0, x1, y0, y1 in kerb_bars:
        add_box(bm, uv_layer, col_layer, x0, x1, y0, y1, 0.0, DECK_Z + 0.005, MAT_STONE, c_kerb_lo, c_kerb_hi)

    # 3. Solid sub-deck base below the boardwalk planks (0.0..0.09 m) so plank gaps show dark depth
    add_box(bm, uv_layer, col_layer, -inner, inner, -inner, inner, 0.0, 0.09, MAT_STONE, c_sk_bot, c_kerb_lo)

    # 4. Weathered coastal timber boardwalk decking planks running along X in 2 bays with center runner
    # Center timber sleeper divider along Y
    add_box(bm, uv_layer, col_layer, -0.14, 0.14, -inner + 0.02, inner - 0.02, 0.085, DECK_Z + 0.002, MAT_WOOD, c_wood_lo, c_wood_hi)
    # 18 wide weathered coastal planks per half-bay (clear readable boardwalk grain at 800p)
    n_planks = 18
    span_y = (inner - 0.04) * 2.0
    step_y = span_y / n_planks
    for i in range(n_planks):
        ya = -(inner - 0.04) + i * step_y + 0.014
        yb = -(inner - 0.04) + (i + 1) * step_y - 0.014
        # Slight organic coastal board tone variation (still calm & matte)
        t_var = ((i * 7) % 5) * 0.022
        c_hi = ao_col(0.90 + t_var, warm=0.06 if i % 2 == 0 else 0.02)
        add_box(bm, uv_layer, col_layer, -inner + 0.02, -0.16, ya, yb, 0.085, DECK_Z, MAT_WOOD, c_wood_lo, c_hi)
        add_box(bm, uv_layer, col_layer, 0.16, inner - 0.02, ya, yb, 0.085, DECK_Z, MAT_WOOD, c_wood_lo, c_hi)

    # 5. Four recessed forged-iron corner anchor plates flush on the granite kerb
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx = sx * (HALF_W - KERB_W * 0.5)
            cy = sy * (HALF_W - KERB_W * 0.5)
            add_box(
                bm, uv_layer, col_layer,
                cx - 0.14, cx + 0.14, cy - 0.14, cy + 0.14,
                DECK_Z, DECK_Z + 0.018,
                MAT_IRON, c_iron_lo, c_iron_hi,
            )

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
        fname = IRON_TEX if "iron" in raw else (WOOD_TEX if "wood" in raw else STONE_TEX)
        img["uri"] = f"../textures/{fname}"
        img["name"] = fname
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mname = mat.get("name", "")
        pbr["roughnessFactor"] = 0.52 if "Iron" in mname else 0.88
        pbr["metallicFactor"] = 0.65 if "Iron" in mname else 0.0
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

    assert min_c0 >= 0.27, f"{ASSET_ID}: COLOR_0 linear min {min_c0:.4f} < 0.27"
    assert abs(mn[1] - SKIRT_Z0) <= 0.04, f"{ASSET_ID}: min_y={mn[1]:.3f}"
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
    obj = build_coast_quay_deck(mats)
    export_and_verify(obj)
    print("PP_COAST_QUAY_DECK_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
