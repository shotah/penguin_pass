# SPDX-License-Identifier: CC0-1.0
"""Ancient Weathered Mossy Mayan Carved Limestone Courtyard Plaza (`pp_jungle_ruin_plaza`).

Pass 1 compact draft (~9.6 m X x ~6.8 m Y, top deck Z = +0.16 m, buried skirt Z = -1.20 m).
Reuses read-only textures: `stone_ruin_carved.png`, `jungle_foliage.png`.
Run: flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_ruin_plaza.py"
"""
from __future__ import annotations

from collections import defaultdict
import json
import math
import os
import struct

import bmesh
import bpy
from mathutils import Euler, Vector
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
STATS_PATH = os.path.join(ROOT, "target", "pp_jungle_ruin_plaza_stats.json")
ASSET_ID, STONE_TEX, MOSS_TEX = "pp_jungle_ruin_plaza", "stone_ruin_carved.png", "jungle_foliage.png"
PLINTH_Z0, SHARP_DEG, UV_SCALE = -1.20, 44.0, 0.34
srgb_to_lin = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
hex_lin = lambda h: tuple(srgb_to_lin(((h >> s) & 0xFF) / 255.0) for s in (16, 8, 0)) + (1.0,)
hhash = lambda i, j=0: (math.sin(i * 127.1 + j * 311.7) * 43758.5453) % 1.0
MAT_DEFS = [
    ("RuinStone", STONE_TEX, None),
    ("RuinStoneSun", STONE_TEX, hex_lin(0xF5EFE0)),
    ("RuinStoneDeep", STONE_TEX, hex_lin(0xC8C0AA)),
    ("RuinMoss", MOSS_TEX, hex_lin(0xB8CC8A)),
]
MAT_STONE, MAT_SUN, MAT_DEEP, MAT_MOSS = 0, 1, 2, 3
bm_ref: list[bmesh.types.BMesh | None] = [None]


def ao_col(v: float, cool: float = 0.0, warm: float = 0.0) -> tuple[float, float, float, float]:
    v = max(0.64, min(0.99, v))
    c = lambda x: max(0.60, min(1.0, x))
    return (c(v - cool * 0.036 + warm * 0.026), c(v - cool * 0.008 + warm * 0.012), c(v + cool * 0.028 - warm * 0.024), 1.0)


def make_materials() -> list[bpy.types.Material]:
    imgs = {}
    for fname in (STONE_TEX, MOSS_TEX):
        fp = os.path.join(TEX_DIR, fname)
        assert os.path.isfile(fp), f"Missing read-only texture: {fp}"
        im = bpy.data.images.load(fp, check_existing=True)
        im.name, im.colorspace_settings.name = fname, "sRGB"
        imgs[fname] = im
    mats = []
    for name, tname, tint in MAT_DEFS:
        mat = bpy.data.materials.new(name=name)
        nt = mat.node_tree
        nt.nodes.clear()
        out, bsdf = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value, bsdf.inputs["Metallic"].default_value = 0.96, 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        tex, vcol = nt.nodes.new("ShaderNodeTexImage"), nt.nodes.new("ShaderNodeVertexColor")
        tex.image, vcol.layer_name = imgs[tname], "COLOR_0"
        mix_ao = nt.nodes.new("ShaderNodeMix")
        mix_ao.data_type, mix_ao.blend_type, mix_ao.inputs["Factor"].default_value = "RGBA", "MULTIPLY", 1.0
        if tint is not None:
            mt = nt.nodes.new("ShaderNodeMix")
            mt.data_type, mt.blend_type, mt.inputs["Factor"].default_value, mt.inputs["B"].default_value = "RGBA", "MULTIPLY", 1.0, tint
            nt.links.new(tex.outputs["Color"], mt.inputs["A"])
            nt.links.new(mt.outputs["Result"], mix_ao.inputs["A"])
        else:
            nt.links.new(tex.outputs["Color"], mix_ao.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix_ao.inputs["B"])
        nt.links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


def tag_shell(faces, mat_idx, uv_lay, col_lay, col_fn, uv_scale=UV_SCALE):
    vol = sum(vs[0].dot(vs[k].cross(vs[k + 1])) for f in faces for vs in ([v.co for v in f.verts],) for k in range(1, len(vs) - 1))
    if vol < 0.0:
        bmesh.ops.reverse_faces(bm_ref[0], faces=faces)
    for f in faces:
        f.material_index, f.smooth = mat_idx, True
        f.normal_update()
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for lp in f.loops:
            co = lp.vert.co
            u, v = (co.x, co.y) if az >= ax and az >= ay else ((co.y, co.z) if ax >= ay else (co.x, co.z))
            lp[uv_lay].uv, lp[col_lay] = (u * uv_scale, v * uv_scale), col_fn(co, n)


def add_slab(bm, cx, cy, rings, mat_idx, uv_lay, col_lay, col_fn, rot=(0.0, 0.0, 0.0), chip=None):
    """Closed beveled slab: bevel > 0 builds 8-gon chamfered corners; bevel == 0 builds lean 4-gon beveled prism."""
    rot_m, ctr = Euler(rot, "XYZ").to_matrix().to_4x4(), Vector((cx, cy, 0.0))
    ring_vs = []
    for z, rx, ry, bev in rings:
        if bev > 0.0:
            b = min(bev, rx * 0.42, ry * 0.42)
            pts = [(-rx + b, -ry), (rx - b, -ry), (rx, -ry + b), (rx, ry - b), (rx - b, ry), (-rx + b, ry), (-rx, ry - b), (-rx, -ry + b)]
        else:
            pts = [(-rx, -ry), (rx, -ry), (rx, ry), (-rx, ry)]
        if chip is not None:
            pts = [chip(px, py, z) for px, py in pts]
        ring_vs.append([bm.verts.new(ctr + (rot_m @ Vector((px, py, z)))) for px, py in pts])
    faces = [bm.faces.new(list(reversed(ring_vs[0]))), bm.faces.new(ring_vs[-1])]
    n = len(ring_vs[0])
    for r0, r1 in zip(ring_vs[:-1], ring_vs[1:]):
        for i in range(n):
            j = (i + 1) % n
            faces.append(bm.faces.new((r0[i], r0[j], r1[j], r1[i])))
    tag_shell(faces, mat_idx, uv_lay, col_lay, col_fn)


def add_moss(bm, cx, cy, z0, rx, ry, h, yaw, sd, uv_lay, col_lay):
    n, cyaw, syaw = 8, math.cos(yaw), math.sin(yaw)
    rad = [1.0 + 0.14 * math.sin(3 * a + sd) + 0.08 * math.cos(2 * a - sd * 1.7) for a in (2 * math.pi * i / n for i in range(n))]
    rings = []
    for zl, sc in ((z0 - 0.035, 0.88), (z0 + 0.008, 1.00), (z0 + h * 0.68, 0.72)):
        vs = []
        for i in range(n):
            a = 2.0 * math.pi * i / n
            lx, ly = math.cos(a) * rx * rad[i] * sc, math.sin(a) * ry * rad[i] * sc
            wz = zl + (0.012 * math.sin(2 * a + sd) if zl > z0 else 0.0)
            vs.append(bm.verts.new((cx + lx * cyaw - ly * syaw, cy + lx * syaw + ly * cyaw, wz)))
        rings.append(vs)
    top_v = bm.verts.new((cx, cy, z0 + h))
    faces = [bm.faces.new(list(reversed(rings[0])))]
    for r0, r1 in zip(rings[:-1], rings[1:]):
        for i in range(n):
            faces.append(bm.faces.new((r0[i], r0[(i + 1) % n], r1[(i + 1) % n], r1[i])))
    faces.extend(bm.faces.new((rings[-1][i], rings[-1][(i + 1) % n], top_v)) for i in range(n))
    tag_shell(faces, MAT_MOSS, uv_lay, col_lay, lambda co, nm: ao_col(0.70 + 0.20 * max(0.0, (co.z - z0) / max(h, 0.04)) + 0.05 * max(0.0, nm.z), cool=0.15 * max(0.0, -nm.z), warm=0.35 * max(0.0, nm.z)), uv_scale=0.55)


def build_plaza(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    bm_ref[0] = bm
    uv_lay, col_lay = bm.loops.layers.uv.new("UVMap"), bm.loops.layers.color.new("COLOR_0")

    def scol(bv: float, warm: float = 0.0, cool: float = 0.0):
        def _fn(co: Vector, nm: Vector):
            r = min(1.0, math.hypot(co.x / 4.8, co.y / 3.4))
            zl = 0.07 * max(0.0, min(1.0, (co.z + 0.35) / 0.55))
            return ao_col(bv + zl + 0.05 * max(0.0, nm.z) - 0.06 * r, cool=cool + 0.40 * r + 0.25 * max(0.0, -nm.z), warm=warm + 0.45 * (1.0 - r))
        return _fn

    # 1. Buried battered megalithic skirt (Z = -1.20 -> +0.02 m, closed bottom)
    add_slab(bm, 0.0, 0.0, [(PLINTH_Z0, 4.80, 3.40, 0.24), (-0.55, 4.74, 3.34, 0.22), (0.02, 4.64, 3.24, 0.20)], MAT_DEEP, uv_lay, col_lay, scol(0.70, cool=0.45))
    # 2. Step 1 outer weathered apron (Z = -0.02 -> +0.085 m) with chipped NE/SW corners
    chip1 = lambda px, py, z: (px - 0.14, py - 0.12) if (px > 4.2 and py > 2.7 and z > 0.04) else ((px + 0.12, py + 0.10) if (px < -4.2 and py < -2.7 and z > 0.04) else (px, py))
    add_slab(bm, 0.0, 0.0, [(-0.02, 4.58, 3.18, 0.18), (0.065, 4.54, 3.14, 0.16), (0.085, 4.46, 3.06, 0.15)], MAT_STONE, uv_lay, col_lay, scol(0.79, warm=0.10, cool=0.25), chip=chip1)
    # 3. Step 2 inner apron / recessed mortar bed (Z = +0.055 -> +0.138 m)
    add_slab(bm, 0.0, 0.0, [(0.055, 4.22, 2.82, 0.14), (0.122, 4.18, 2.78, 0.13), (0.138, 4.10, 2.70, 0.12)], MAT_DEEP, uv_lay, col_lay, scol(0.73, cool=0.35))

    # 4. Weathered hand-fitted perimeter coping stones along Step 1 & Step 2 edges (chipped corners)
    coping = [
        (-3.20, -2.92, 0.84, 0.24, 0.04, 0.102, 0.015, 0.008, MAT_STONE), (-1.25, -2.94, 0.92, 0.23, 0.04, 0.098, -0.010, -0.006, MAT_STONE),
        (0.85, -2.93, 0.96, 0.24, 0.04, 0.104, 0.008, 0.005, MAT_SUN), (2.95, -2.91, 0.88, 0.24, 0.04, 0.096, -0.022, 0.012, MAT_DEEP),
        (-3.05, 2.93, 0.90, 0.24, 0.04, 0.101, -0.014, -0.007, MAT_STONE), (-0.95, 2.94, 0.98, 0.23, 0.04, 0.105, 0.010, 0.005, MAT_SUN),
        (1.15, 2.92, 0.94, 0.24, 0.04, 0.099, -0.012, 0.008, MAT_STONE), (3.15, 2.90, 0.72, 0.22, 0.03, 0.092, 0.035, -0.018, MAT_DEEP),
        (-4.34, -1.55, 0.23, 0.76, 0.04, 0.100, 0.018, 0.008, MAT_DEEP), (-4.35, 0.15, 0.24, 0.82, 0.04, 0.104, -0.010, -0.005, MAT_STONE),
        (-4.33, 1.75, 0.23, 0.72, 0.04, 0.096, 0.024, 0.012, MAT_STONE), (4.34, -1.65, 0.24, 0.74, 0.04, 0.098, -0.020, -0.010, MAT_STONE),
        (4.35, 0.05, 0.23, 0.80, 0.04, 0.103, 0.012, 0.006, MAT_SUN), (4.32, 1.60, 0.22, 0.64, 0.03, 0.094, -0.028, 0.015, MAT_DEEP),
    ]
    for cx, cy, rx, ry, z0, z1, yaw, pit, mi in coping:
        add_slab(bm, cx, cy, [(z0, rx, ry, 0.0), (z1 - 0.018, rx * 0.97, ry * 0.96, 0.0), (z1, rx * 0.91, ry * 0.88, 0.0)], mi, uv_lay, col_lay, scol(0.82 if mi == MAT_SUN else 0.77, warm=0.20 if mi == MAT_SUN else 0.0, cool=0.20 if mi == MAT_DEEP else 0.0), rot=(pit, pit * 0.5, yaw))

    # 5. Irregular hand-fitted flagstone grid relief on top deck (6 x 4 = 24 stones, +/-1.5 cm height)
    xs, ys = [-3.98, -2.72, -1.36, 0.04, 1.40, 2.74, 3.98], [-2.58, -1.28, 0.02, 1.32, 2.58]
    for row in range(len(ys) - 1):
        sh = 0.14 if row % 2 == 1 else -0.10
        for col in range(len(xs) - 1):
            x0, x1 = xs[col] + (sh if col > 0 else 0.0), xs[col + 1] + (sh if col < len(xs) - 2 else 0.0)
            y0, y1 = ys[row], ys[row + 1]
            cx, cy, gap = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.042 + 0.018 * hhash(col, row)
            rx, ry = max(0.35, 0.5 * (x1 - x0) - gap), max(0.35, 0.5 * (y1 - y0) - gap)
            cd = math.hypot(cx / 3.9, cy / 2.5)
            z_top = 0.164 + (hhash(col + 11, row + 7) - 0.5) * 0.028 + (0.012 if cd < 0.45 else -0.004)
            chipped = row in (0, 3) and col in (0, 5)
            if chipped:
                rx, ry = rx * 0.90, ry * 0.88
            mi = MAT_SUN if cd < 0.52 else (MAT_DEEP if chipped else MAT_STONE)
            rot = ((hhash(col + 3, row + 19) - 0.5) * 0.022, (hhash(col + 23, row + 5) - 0.5) * 0.018, (hhash(col + 31, row + 13) - 0.5) * 0.024)
            add_slab(bm, cx, cy, [(0.115, rx, ry, 0.0), (z_top - 0.016, rx * 0.97, ry * 0.97, 0.0), (z_top, rx * 0.91, ry * 0.90, 0.0)], mi, uv_lay, col_lay, scol(0.86 if mi == MAT_SUN else (0.74 if mi == MAT_DEEP else 0.80), warm=0.35 if mi == MAT_SUN else 0.05, cool=0.25 if mi == MAT_DEEP else 0.05), rot=rot)

    # 6. Central sunlit Mayan stepped medallion slab (Z = +0.186 m) + 8 sculpted moss cushions (Z_max ~ +0.25 m)
    add_slab(bm, 0.02, 0.02, [(0.135, 1.38, 0.96, 0.16), (0.172, 1.34, 0.92, 0.16), (0.186, 1.24, 0.82, 0.18)], MAT_SUN, uv_lay, col_lay, scol(0.89, warm=0.45))
    for cx, cy, z0, rx, ry, h, yaw, sd in (
        (3.85, 2.52, 0.13, 0.52, 0.36, 0.115, 0.45, 1.1), (-3.88, -2.50, 0.13, 0.48, 0.34, 0.110, -0.55, 2.3),
        (-4.16, 1.98, 0.09, 0.38, 0.46, 0.120, 0.25, 3.7), (4.12, -2.05, 0.09, 0.42, 0.36, 0.105, -0.35, 4.9),
        (-1.42, 2.66, 0.12, 0.54, 0.26, 0.100, 0.12, 6.2), (1.62, -2.68, 0.12, 0.56, 0.28, 0.108, -0.18, 7.4),
        (-2.58, 0.06, 0.15, 0.34, 0.24, 0.088, 0.60, 8.8), (2.68, -0.02, 0.15, 0.32, 0.22, 0.082, -0.40, 9.5),
    ):
        add_moss(bm, cx, cy, z0, rx, ry, h, yaw, sd, uv_lay, col_lay)

    me = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    obj = bpy.data.objects.new(ASSET_ID, me)
    bpy.context.collection.objects.link(obj)
    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.use_edge_angle, mod.split_angle, mod.use_edge_sharp = True, math.radians(SHARP_DEG), True
    return obj


def export_and_verify(obj: bpy.types.Object) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(STATS_PATH), exist_ok=True)
    out_path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.export_scene.gltf(filepath=out_path, export_format="GLTF_SEPARATE", use_selection=True, export_apply=True, export_normals=True, export_texcoords=True, export_vertex_color="MATERIAL", export_keep_originals=True)
    for stray in (STONE_TEX, MOSS_TEX):
        if os.path.isfile(os.path.join(MODELS_DIR, stray)):
            os.remove(os.path.join(MODELS_DIR, stray))
    doc = json.load(open(out_path, "r", encoding="utf-8"))
    for im in doc.get("images", []):
        im["uri"] = f"../textures/{os.path.basename(im.get('uri', STONE_TEX))}"
    tints = {n: list(t) if t else [1.0, 1.0, 1.0, 1.0] for n, _, t in MAT_DEFS}
    for m in doc.get("materials", []):
        pbr = m.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"], pbr["roughnessFactor"], pbr["metallicFactor"] = tints.get(m.get("name", ""), [1.0, 1.0, 1.0, 1.0]), 0.96, 0.0
        m["alphaMode"], m["doubleSided"] = "OPAQUE", False
        m.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}
    doc["extensionsUsed"] = sorted(set(doc.get("extensionsUsed", [])) | {"KHR_materials_specular"})
    json.dump(doc, open(out_path, "w", encoding="utf-8"), indent=2)

    blob = open(os.path.join(MODELS_DIR, doc["buffers"][0]["uri"]), "rb").read()
    fmts, ncomp = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}, {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    def racc(i):
        a, bv = doc["accessors"][i], doc["bufferViews"][doc["accessors"][i]["bufferView"]]
        fc, sz, k = *fmts[a["componentType"]], ncomp[a["type"]]
        st, bs = bv.get("byteStride", sz * k), bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        div = 65535.0 if (a.get("normalized") and a["componentType"] == 5123) else (255.0 if (a.get("normalized") and a["componentType"] == 5121) else 1.0)
        arr = np.asarray([struct.unpack_from(f"<{k}{fc}", blob, bs + j * st) for j in range(a["count"])], dtype=np.float64) / div
        return arr[:, 0] if k == 1 else arr

    tris, min_col, nflip, has_c1, pos_all, wmap, wpts, tidx = 0, 1.0, 0, False, [], {}, [], []
    for prim in doc["meshes"][0]["primitives"]:
        at = prim["attributes"]
        has_c1 |= "COLOR_1" in at
        P, N, ix, C = racc(at["POSITION"]), racc(at["NORMAL"]), racc(prim["indices"]).astype(int), racc(at["COLOR_0"])
        min_col = min(min_col, float(C[:, :3].min()))
        pos_all.append(P)
        wids = [wmap.setdefault((round(float(p[0]), 4), round(float(p[1]), 4), round(float(p[2]), 4)), len(wpts)) if (round(float(p[0]), 4), round(float(p[1]), 4), round(float(p[2]), 4)) in wmap else (wpts.append(p) or wmap.setdefault((round(float(p[0]), 4), round(float(p[1]), 4), round(float(p[2]), 4)), len(wpts) - 1)) for p in P]
        for t in range(0, len(ix), 3):
            a, b, c = int(ix[t]), int(ix[t + 1]), int(ix[t + 2])
            fn = np.cross(P[b] - P[a], P[c] - P[a])
            nflip += int(np.linalg.norm(fn) > 1e-10 and (np.dot(N[a], fn) + np.dot(N[b], fn) + np.dot(N[c], fn)) < 0.0)
            tidx.append((wids[a], wids[b], wids[c]))
            tris += 1
    adj, edir = defaultdict(list), defaultdict(list)
    for ti, (a, b, c) in enumerate(tidx):
        for u, v in ((a, b), (b, c), (c, a)):
            ek = (u, v) if u < v else (v, u)
            adj[ek].append(ti); edir[ek].append(1 if u < v else -1)
    seen, closed, inv, nor = set(), 0, 0, 0
    for ti in range(len(tidx)):
        if ti in seen: continue
        comp, stk = [], [ti]; seen.add(ti)
        while stk:
            cur = stk.pop(); comp.append(cur)
            for u, v in ((tidx[cur][0], tidx[cur][1]), (tidx[cur][1], tidx[cur][2]), (tidx[cur][2], tidx[cur][0])):
                for nb in adj[(u, v) if u < v else (v, u)]:
                    if nb not in seen: seen.add(nb); stk.append(nb)
        es = {(min(u, v), max(u, v)) for ci in comp for u, v in ((tidx[ci][0], tidx[ci][1]), (tidx[ci][1], tidx[ci][2]), (tidx[ci][2], tidx[ci][0]))}
        if all(len(adj[e]) == 2 for e in es):
            closed += 1
            nor += int(not all(sum(edir[e]) == 0 for e in es))
            inv += int(sum(np.dot(wpts[tidx[ci][0]], np.cross(wpts[tidx[ci][1]], wpts[tidx[ci][2]])) for ci in comp) / 6.0 <= 0.0)
    P_all = np.vstack(pos_all)
    pmin, pmax = P_all.min(axis=0), P_all.max(axis=0)
    stats = {
        "asset_id": ASSET_ID, "triangles": tris,
        "gltf_aabb_min": [round(float(x), 4) for x in pmin], "gltf_aabb_max": [round(float(x), 4) for x in pmax],
        "blender_size_xyz_m": [round(float(pmax[0] - pmin[0]), 3), round(float(pmax[2] - pmin[2]), 3), round(float(pmax[1] - pmin[1]), 3)],
        "buried_depth_m": round(float(pmin[1]), 4), "top_z_m": round(float(pmax[1]), 4),
        "min_linear_color0": round(min_col, 4), "has_color1": has_c1,
        "closed_shells": closed, "inverted_closed_shells": inv, "non_oriented_shells": nor, "normal_mismatches": nflip,
        "materials": [m["name"] for m in doc.get("materials", [])],
    }
    json.dump(stats, open(STATS_PATH, "w", encoding="utf-8"), indent=2)
    return stats


def render_preview() -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    sc = bpy.context.scene
    sc.render.engine, sc.cycles.device, sc.cycles.samples, sc.cycles.use_denoising = "CYCLES", "CPU", 16, False
    sc.render.resolution_x, sc.render.resolution_y, sc.render.image_settings.file_format = 640, 480, "PNG"
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("PrevWorld")
    sc.world = w
    if not w.node_tree:
        w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.48, 0.62, 0.72, 1.0)
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
    sun.data.energy, sun.data.color, sun.rotation_euler = 3.2, (1.0, 0.94, 0.84), Euler((math.radians(48), math.radians(16), math.radians(-38)), "XYZ")
    bpy.context.collection.objects.link(sun)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    cam.data.lens = 42.0
    bpy.context.collection.objects.link(cam)
    sc.camera = cam
    tiles = []
    for i, (loc, tgt) in enumerate((((7.8, -6.6, 5.2), (0, 0, -0.10)), ((-7.6, 6.4, 4.8), (0, 0, -0.10)), ((0, -0.01, 12.2), (0, 0, 0.15)), ((8.6, -4.6, 0.95), (0, 0, -0.45)))):
        cam.location = Vector(loc)
        cam.rotation_euler = (Vector(tgt) - cam.location).to_track_quat("-Z", "Y").to_euler()
        tp = os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png")
        sc.render.filepath = tp
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(tp)
        tiles.append(np.array(im.pixels[:], dtype=np.float32).reshape(480, 640, 4))
        bpy.data.images.remove(im)
        os.remove(tp)
    grid = np.vstack([np.hstack([tiles[2], tiles[3]]), np.hstack([tiles[0], tiles[1]])])
    out_png = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    out_im = bpy.data.images.new("Grid", width=1280, height=960, alpha=True)
    out_im.pixels.foreach_set(grid.ravel())
    out_im.filepath_raw, out_im.file_format = out_png, "PNG"
    out_im.save()
    return out_png


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj = build_plaza(make_materials())
    stats = export_and_verify(obj)
    png = render_preview()
    print("STATS:", json.dumps(stats))
    print("PREVIEW:", png)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
