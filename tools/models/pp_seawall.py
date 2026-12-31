# SPDX-License-Identifier: CC0-1.0
"""Coastal seawall module (`pp_seawall`) + shared `stone_coast_seawall.png`.

Spec (`docs/courses/coast-kit.md`):
- Short quay / wall module for `harbour_front` (distinct from 8 m `pp_quay_wall`).
- Target height: 1.85 m above Z = 0 (coping included).
- Target footprint: 6.40 m along wall run (X), 1.10 m thickness (Y).
- Buried footing to Z = -1.20 m with wet toe toward sea face (+Y / glTF -Z).
- Triangle budget: 300-1,200 tris.
- Parts: buried footing, battered sea face, vertical land face, dressed coping
  course, end quoins, recessed drainage weep slots, mooring rings, closed bottom.
- Authors shared 512x512 seamless matte `stone_coast_seawall.png`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_seawall.py"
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

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_seawall"
TEX_NAME = "stone_coast_seawall.png"
IRON_TEX = "mat_forged_iron.png"
TEX_SIZE = 512

LEN_X = 6.40
THICK_Y = 1.10
HEIGHT_Z = 1.85
FOOT_Z0 = -1.20
TRI_MIN = 300
TRI_MAX = 1200


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def ao_col(v: float, cool: float = 0.0, warm: float = 0.0) -> tuple[float, float, float, float]:
    # bmesh loop color layer is sRGB; keep every channel >= 0.60 sRGB (linear >= 0.31 > 0.27).
    v = max(0.62, min(1.0, v))
    return (
        max(0.58, clamp01(v - cool * 0.05 + warm * 0.03)),
        max(0.58, clamp01(v - cool * 0.015 + warm * 0.015)),
        max(0.58, clamp01(v + cool * 0.04 - warm * 0.02)),
        1.0,
    )


def _fbm_grid(n: int, fx: int, fy: int, octaves: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)
    acc = np.zeros((n, n), dtype=np.float32)
    amp, norm = 0.5, 0.0
    cx, cy = fx, fy
    for _ in range(octaves):
        grid = rng.random((cy, cx), dtype=np.float32)
        gx, gy = uu * cx, vv * cy
        x0 = np.floor(gx).astype(np.int32) % cx
        y0 = np.floor(gy).astype(np.int32) % cy
        x1, y1 = (x0 + 1) % cx, (y0 + 1) % cy
        tx, ty = gx - np.floor(gx), gy - np.floor(gy)
        sx = tx * tx * (3.0 - 2.0 * tx)
        sy = ty * ty * (3.0 - 2.0 * ty)
        a, b = grid[y0, x0], grid[y0, x1]
        c, d = grid[y1, x0], grid[y1, x1]
        val = (a * (1.0 - sx) + b * sx) * (1.0 - sy) + (c * (1.0 - sx) + d * sx) * sy
        acc += amp * val
        norm += amp
        amp *= 0.5
        cx *= 2
        cy *= 2
    return acc / max(norm, 1e-6)


def ensure_seawall_texture(out_dir: str, force: bool = False) -> str:
    """Author shared seamless 512x512 dressed coastal granite ashlar `stone_coast_seawall.png`."""
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, TEX_NAME)
    if not force and os.path.isfile(path):
        print(f"reusing existing {path}")
        return path

    n = TEX_SIZE
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)

    cols, rows = 4, 5
    row = np.floor(vv * rows).astype(np.int32) % rows
    v_loc = (vv * rows) % 1.0
    u_shift = (uu + np.where(row % 2 == 1, 0.5 / cols, 0.0)) % 1.0
    col = np.floor(u_shift * cols).astype(np.int32) % cols
    u_loc = (u_shift * cols) % 1.0

    rng = np.random.default_rng(7109)
    tone = rng.uniform(-0.075, 0.085, size=(rows, cols)).astype(np.float32)
    warm = rng.uniform(-0.035, 0.040, size=(rows, cols)).astype(np.float32)
    tmap = tone[row, col]
    wmap = warm[row, col]

    ju = np.minimum(u_loc, 1.0 - u_loc)
    jv = np.minimum(v_loc, 1.0 - v_loc)
    joint = np.clip(np.minimum(ju / 0.052, jv / 0.068), 0.0, 1.0)
    joint = joint * joint * (3.0 - 2.0 * joint)

    grain = _fbm_grid(n, 7, 9, 4, 7121)
    salt = _fbm_grid(n, 4, 4, 3, 7127)
    fine = _fbm_grid(n, 16, 16, 2, 7151)

    stone = np.array([0.585, 0.558, 0.515], dtype=np.float32)  # sunlit coastal seawall ashlar
    grout = np.array([0.385, 0.395, 0.392], dtype=np.float32)  # salt-weathered mortar
    shade = 0.80 + 0.24 * grain + 0.10 * (salt - 0.5) + 0.06 * (fine - 0.5) + tmap
    body = stone[None, None, :] * shade[:, :, None]
    body[:, :, 0] += wmap
    body[:, :, 2] -= 0.35 * wmap

    rgb = grout[None, None, :] * (1.0 - joint[:, :, None]) + body * joint[:, :, None]
    # Cool tide dampness near bottom of tile
    damp = np.clip((0.26 - vv) / 0.26, 0.0, 1.0) * 0.16
    rgb[:, :, 0] *= 1.0 - damp * 1.15
    rgb[:, :, 1] *= 1.0 - damp * 0.90
    rgb[:, :, 2] *= 1.0 - damp * 0.65
    rgb = np.clip(rgb, 0.20, 0.86)

    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    lmin, lmax = float(luma.min()), float(luma.max())
    assert 0.18 <= lmin and lmax <= 0.88, f"{TEX_NAME} luma [{lmin:.3f}..{lmax:.3f}]"

    rgba = np.ones((n, n, 4), dtype=np.float32)
    rgba[..., :3] = rgb
    tmp = path + f".{os.getpid()}.tmp.png"
    img = bpy.data.images.new(TEX_NAME, n, n, alpha=False)
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = tmp
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp, path)
    print(f"wrote {path} (sRGB luma [{lmin:.3f}..{lmax:.3f}])")
    return path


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
    scale = 0.44 if mat_idx == 0 else 1.2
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
    c_bot_fn,
    c_top_fn,
    z_split: float = 0.0,
) -> None:
    """Closed 8-vertex hexahedron (0..3 bottom, 4..7 top)."""
    verts = [bm.verts.new(p) for p in co]
    specs = [
        [0, 3, 2, 1],
        [4, 5, 6, 7],
        [0, 1, 5, 4],
        [2, 3, 7, 6],
        [3, 0, 4, 7],
        [1, 2, 6, 5],
    ]
    faces = []
    for idxs in specs:
        f = bm.faces.new([verts[i] for i in idxs])
        f.material_index = mat_idx
        f.smooth = True
        faces.append(f)
    _ensure_outward(faces)
    for f in faces:
        n = f.normal
        for lp in f.loops:
            p = lp.vert.co
            lp[uv_layer].uv = _world_uv(p, n, mat_idx)
            lp[col_layer] = c_top_fn(p, n) if p.z >= z_split else c_bot_fn(p, n)


def add_box(
    bm, uv_layer, col_layer,
    x0: float, x1: float, y0: float, y1: float, z0: float, z1: float,
    mat_idx: int, c_bot_fn, c_top_fn,
) -> None:
    co = [
        Vector((x0, y0, z0)), Vector((x1, y0, z0)), Vector((x1, y1, z0)), Vector((x0, y1, z0)),
        Vector((x0, y0, z1)), Vector((x1, y0, z1)), Vector((x1, y1, z1)), Vector((x0, y1, z1)),
    ]
    add_prism(bm, uv_layer, col_layer, co, mat_idx, c_bot_fn, c_top_fn, z_split=0.5 * (z0 + z1))


def make_materials(stone_path: str, iron_path: str) -> list[bpy.types.Material]:
    mats = []
    for mname, tpath, rough, metal in (
        ("Coast_SeawallStone", stone_path, 0.90, 0.0),
        ("Coast_SeawallIron", iron_path, 0.52, 0.65),
    ):
        mat = bpy.data.materials.new(name=mname)
        mat.use_backface_culling = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(tpath, check_existing=True)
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


def build_seawall(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    hx = LEN_X * 0.5  # 3.20 m
    hy_land = -0.45   # vertical landward face
    hy_sea_top = 0.36
    hy_sea_mid = 0.50
    hy_sea_bot = 0.64 # battered sea face (+Y -> glTF -Z)

    def stone_col(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        if p.z < 0.0:
            d = clamp01(-p.z / abs(FOOT_Z0))
            return ao_col(0.58 - 0.18 * d, cool=0.55)
        t = clamp01(p.z / HEIGHT_Z)
        v = 0.64 + 0.32 * t
        if n.z > 0.5:
            v = min(1.0, v + 0.06)
        elif n.z < -0.5:
            v = max(0.46, v - 0.14)
        cool = 0.35 * (1.0 - t) + (0.18 if p.y > 0.15 else 0.0)
        return ao_col(v, cool=cool, warm=0.15 * t)

    def iron_col(p: Vector, _n: Vector) -> tuple[float, float, float, float]:
        t = clamp01(p.z / HEIGHT_Z)
        return ao_col(0.62 + 0.24 * t, cool=0.25)

    # 1. Buried battered footing from FOOT_Z0 (-1.20 m) to Z = 0.0
    add_prism(
        bm, uv_layer, col_layer,
        [
            Vector((-hx, hy_land - 0.06, FOOT_Z0)),
            Vector((hx, hy_land - 0.06, FOOT_Z0)),
            Vector((hx, hy_sea_bot, FOOT_Z0)),
            Vector((-hx, hy_sea_bot, FOOT_Z0)),
            Vector((-hx, hy_land, 0.0)),
            Vector((hx, hy_land, 0.0)),
            Vector((hx, hy_sea_mid, 0.0)),
            Vector((-hx, hy_sea_mid, 0.0)),
        ],
        0, stone_col, stone_col,
    )

    # 2. Main battered wall body split around 3 drainage weep slots (Z = 0.0..1.60)
    weep_xs = (-1.90, 0.0, 1.90)
    weep_hw = 0.14
    weep_z0, weep_z1 = 0.26, 0.58

    # Lower solid course below weep slots (0.0..0.26)
    def sea_y_at(z: float) -> float:
        return hy_sea_mid + (hy_sea_top - hy_sea_mid) * clamp01(z / 1.60)

    def add_battered_span(xa: float, xb: float, za: float, zb: float) -> None:
        ya_s, yb_s = sea_y_at(za), sea_y_at(zb)
        add_prism(
            bm, uv_layer, col_layer,
            [
                Vector((xa, hy_land, za)), Vector((xb, hy_land, za)),
                Vector((xb, ya_s, za)), Vector((xa, ya_s, za)),
                Vector((xa, hy_land, zb)), Vector((xb, hy_land, zb)),
                Vector((xb, yb_s, zb)), Vector((xa, yb_s, zb)),
            ],
            0, stone_col, stone_col,
        )

    add_battered_span(-hx, hx, 0.0, weep_z0)
    # Middle course with recessed drainage weep slots (0.26..0.58)
    cuts = [-hx]
    for wx in weep_xs:
        cuts.extend([wx - weep_hw, wx + weep_hw])
    cuts.append(hx)
    for idx in range(0, len(cuts) - 1):
        xa, xb = cuts[idx], cuts[idx + 1]
        is_slot = (idx % 2) == 1
        if not is_slot:
            add_battered_span(xa, xb, weep_z0, weep_z1)
        else:
            # Recessed dark stone back inside the weep slot (never a see-through hole!)
            add_box(bm, uv_layer, col_layer, xa, xb, hy_land, 0.14, weep_z0, weep_z1, 0, stone_col, stone_col)
            # Small forged-iron drainage grate bar across the weep opening
            add_box(bm, uv_layer, col_layer, xa + 0.02, xb - 0.02, 0.34, 0.40, weep_z0 + 0.04, weep_z1 - 0.04, 1, iron_col, iron_col)

    # Upper battered course above weep slots (0.58..1.60)
    add_battered_span(-hx, hx, weep_z1, 1.60)

    # 3. Chamfered dressed granite coping stones (4 modular cap stones, Z = 1.60..1.85)
    coping_n = 4
    coping_w = LEN_X / coping_n
    for i in range(coping_n):
        xa = -hx + i * coping_w + 0.015
        xb = -hx + (i + 1) * coping_w - 0.015
        # Lower overhang collar (1.60..1.76)
        add_box(bm, uv_layer, col_layer, xa, xb, hy_land - 0.06, hy_sea_top + 0.08, 1.60, 1.77, 0, stone_col, stone_col)
        # Chamfered weathered crown (1.77..1.85)
        add_prism(
            bm, uv_layer, col_layer,
            [
                Vector((xa, hy_land - 0.06, 1.77)), Vector((xb, hy_land - 0.06, 1.77)),
                Vector((xb, hy_sea_top + 0.08, 1.77)), Vector((xa, hy_sea_top + 0.08, 1.77)),
                Vector((xa + 0.05, hy_land + 0.02, HEIGHT_Z)), Vector((xb - 0.05, hy_land + 0.02, HEIGHT_Z)),
                Vector((xb - 0.05, hy_sea_top, HEIGHT_Z)), Vector((xa + 0.05, hy_sea_top, HEIGHT_Z)),
            ],
            0, stone_col, stone_col,
        )

    # 4. End quoins & sea-face buttress pilasters framing the 6.40 m module
    for sx in (-1.0, 1.0):
        qx0 = -hx if sx < 0 else hx - 0.44
        qx1 = qx0 + 0.44
        for q_idx, (qz0, qz1) in enumerate(((0.06, 0.50), (0.56, 1.02), (1.08, 1.54))):
            proud = 0.06 if q_idx % 2 == 0 else 0.035
            add_box(
                bm, uv_layer, col_layer,
                qx0, qx1,
                hy_land - proud, sea_y_at(qz0) + proud,
                qz0, qz1,
                0, stone_col, stone_col,
            )

    # 5. Twin cast-iron harbour mooring rings + backing plates on sea face (+Y)
    for mx in (-1.10, 1.10):
        add_box(bm, uv_layer, col_layer, mx - 0.14, mx + 0.14, 0.36, 0.45, 1.08, 1.36, 1, iron_col, iron_col)
        # Octagonal hanging iron mooring ring
        r_mid = 0.12
        thick = 0.028
        cy_ring = 0.48
        cz_ring = 1.14
        for k in range(8):
            a0 = k * math.tau / 8
            a1 = (k + 1) * math.tau / 8
            pa = Vector((mx + math.cos(a0) * r_mid, cy_ring, cz_ring + math.sin(a0) * r_mid))
            pb = Vector((mx + math.cos(a1) * r_mid, cy_ring, cz_ring + math.sin(a1) * r_mid))
            x0, x1 = min(pa.x, pb.x) - thick, max(pa.x, pb.x) + thick
            z0, z1 = min(pa.z, pb.z) - thick, max(pa.z, pb.z) + thick
            add_box(bm, uv_layer, col_layer, x0, x1, cy_ring - thick, cy_ring + thick, z0, z1, 1, iron_col, iron_col)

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
        fname = IRON_TEX if "iron" in raw else TEX_NAME
        img["uri"] = f"../textures/{fname}"
        img["name"] = fname
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        if "Iron" in mat.get("name", ""):
            pbr["roughnessFactor"] = 0.52
            pbr["metallicFactor"] = 0.65
        else:
            pbr["roughnessFactor"] = 0.90
            pbr["metallicFactor"] = 0.0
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
    assert abs(mn[1] - FOOT_Z0) <= 0.03, f"{ASSET_ID}: min_y={mn[1]:.3f}"
    assert abs(mx[1] - HEIGHT_Z) <= 0.05, f"{ASSET_ID}: max_y={mx[1]:.3f}"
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
    stone_path = ensure_seawall_texture(TEX_DIR, force="--regen-tex" in sys.argv)
    iron_path = os.path.join(TEX_DIR, IRON_TEX)
    assert os.path.isfile(iron_path), f"missing {iron_path}"
    mats = make_materials(stone_path, iron_path)
    obj = build_seawall(mats)
    export_and_verify(obj)
    print("PP_SEAWALL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
