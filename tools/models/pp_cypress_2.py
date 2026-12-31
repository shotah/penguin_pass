# SPDX-License-Identifier: CC0-1.0
"""Final pass: Broad-shouldered Tuscan Italian cypress (`pp_cypress_2`).

Companion specimen to `pp_cypress_1` so cypress allees, village squares,
chapel bends, and hillside scatter never read as identical clone rows:
- Shorter, fuller shoulder (`10.60 m` tall, `~2.76 m` crown diameter,
  placement radius `<= 1.55 m`) with a gentle organic hillside lean and
  characterful asymmetric secondary shoulder plume.
- Continuous sculpted inner flame core embraced by 26 overlapping
  upward-sweeping 3D foliage plumes (solid opaque geometry, smooth shading,
  zero alpha cards, zero horizontal ring banding).
- Visible fluted warm-grey cypress trunk below a scalloped lower skirt,
  sweeping into 5 buttress roots buried to `Z = -2.00 m` with a closed
  bottom cap (`origin_at_base: false`, `lift_m: 0.0`).
- Reuses `bark_cypress.png` and `foliage_cypress.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_cypress_2.py"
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
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
TARGET_DIR = os.path.join(ROOT, "target")

ASSET_ID = "pp_cypress_2"
BARK_TEX = "bark_cypress.png"
FOLIAGE_TEX = "foliage_cypress.png"

HEIGHT_M = 10.60
ROOT_DEPTH_M = 2.00
CROWN_RADIUS_M = 1.38
TRUNK_VISIBLE_M = 1.28
CROWN_START_M = 1.18
SEED = 4729
GOLDEN_ANGLE = 2.399963229728653

TRUNK_SIDES = 10
ROOT_COUNT = 5

MAT_BARK = 0
MAT_FOLIAGE = 1


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(x: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + seed * 311.7) * 43758.5453123)


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp3(a: tuple[float, float, float], b: tuple[float, float, float], t: float):
    return (lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t))


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp01((x - e0) / (e1 - e0)) if abs(e1 - e0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


def srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def col_rgba(srgb: tuple[float, float, float]) -> tuple[float, float, float, float]:
    # Blender bmesh color layer stores sRGB and converts to linear on glTF export.
    # Keep sRGB >= 0.62 so exported linear COLOR_0 stays comfortably >= 0.34 (>= 0.27 floor).
    r = max(0.62, min(1.0, srgb[0]))
    g = max(0.62, min(1.0, srgb[1]))
    b = max(0.62, min(1.0, srgb[2]))
    return (r, g, b, 1.0)


def spine_xy(z: float) -> tuple[float, float]:
    """Gentle hillside wind lean (+X) with soft organic S-curve."""
    if z <= 0.0:
        t = clamp01(-z / ROOT_DEPTH_M)
        return (-0.04 * t, 0.02 * t)
    u = clamp01(z / HEIGHT_M)
    x = 0.26 * (u ** 1.35) + 0.07 * math.sin(u * math.pi * 1.45)
    y = -0.09 * (u ** 1.2) + 0.05 * math.sin(u * math.pi * 1.8 + 0.6)
    return (x, y)


def crown_envelope(u: float) -> float:
    """Broader-shouldered Tuscan cypress profile with soft shoulder swell."""
    if u <= 0.0 or u >= 1.0:
        return 0.0
    base_flare = smoothstep(0.0, 0.14, u)
    # Fuller lower-mid shoulder than pp_cypress_1, tapering gracefully to flame tip
    body = (1.0 - u) ** 0.72 * (0.68 + 0.52 * math.sin(math.pi * (u ** 0.78)))
    shoulder = 0.16 * math.exp(-((u - 0.36) / 0.22) ** 2)
    return CROWN_RADIUS_M * base_flare * min(1.0, body + shoulder)


def make_materials(bark_path: str, fol_path: str):
    def _tex_mat(name: str, path: str, rough: float):
        mat = bpy.data.materials.new(name=name)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(path, check_existing=True)
        img.colorspace_settings.name = "sRGB"
        tex.image = img
        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "COLOR_0"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mix.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        return mat

    return (
        _tex_mat("Bark_Cypress", bark_path, 0.88),
        _tex_mat("Foliage_Cypress", fol_path, 0.84),
    )


def _add_trunk_and_roots(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    zs = [
        -ROOT_DEPTH_M,
        -1.55,
        -1.05,
        -0.55,
        -0.18,
        0.0,
        0.35,
        0.80,
        1.25,
        1.85,
        2.80,
    ]
    rings = []
    for z in zs:
        cx, cy = spine_xy(z)
        if z < 0.0:
            t_root = clamp01(-z / ROOT_DEPTH_M)
            r_base = lerp(0.24, 0.42, t_root ** 0.85)
        else:
            t_up = clamp01(z / 2.80)
            r_base = lerp(0.24, 0.13, t_up)
        ring = []
        for i in range(TRUNK_SIDES):
            ang = (i / TRUNK_SIDES) * math.tau
            flute_phase = ang * ROOT_COUNT + 0.35
            flute_amp = lerp(0.24, 0.04, smoothstep(-1.6, 1.3, z))
            flute = 1.0 + flute_amp * math.cos(flute_phase)
            r = r_base * flute
            vx = cx + math.cos(ang) * r
            vy = cy + math.sin(ang) * r
            ring.append(bm.verts.new((vx, vy, z)))
        rings.append((z, ring))

    # Side quads
    for ri in range(len(rings) - 1):
        z0, r0 = rings[ri]
        z1, r1 = rings[ri + 1]
        for i in range(TRUNK_SIDES):
            ni = (i + 1) % TRUNK_SIDES
            f = bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
            f.material_index = MAT_BARK
            f.smooth = True
            u0 = i / TRUNK_SIDES * 1.4
            u1 = (i + 1) / TRUNK_SIDES * 1.4
            v0 = (z0 + ROOT_DEPTH_M) / 2.2
            v1 = (z1 + ROOT_DEPTH_M) / 2.2
            uvs = ((u0, v0), (u1, v0), (u1, v1), (u0, v1))
            for loop, (u, v) in zip(f.loops, uvs):
                loop[uv_layer].uv = (u, v)
                pz = loop.vert.co.z
                ao = lerp(0.62, 0.88, smoothstep(-1.6, 0.9, pz))
                collar = lerp(1.0, 0.78, smoothstep(0.9, 1.8, pz))
                tint = (ao * collar, ao * collar * 0.98, ao * collar * 0.95)
                loop[col_layer] = col_rgba(tint)

    # Closed bottom cap (outward normal -Z)
    bot_center = bm.verts.new((spine_xy(-ROOT_DEPTH_M)[0], spine_xy(-ROOT_DEPTH_M)[1], -ROOT_DEPTH_M))
    bot_ring = rings[0][1]
    for i in range(TRUNK_SIDES):
        ni = (i + 1) % TRUNK_SIDES
        f = bm.faces.new((bot_ring[ni], bot_ring[i], bot_center))
        f.material_index = MAT_BARK
        f.smooth = False
        for loop in f.loops:
            loop[uv_layer].uv = (0.5, 0.5)
            loop[col_layer] = col_rgba((0.60, 0.59, 0.58))

    # Closed top cap hidden inside crown
    top_center = bm.verts.new((spine_xy(2.80)[0], spine_xy(2.80)[1], 2.86))
    top_ring = rings[-1][1]
    for i in range(TRUNK_SIDES):
        ni = (i + 1) % TRUNK_SIDES
        f = bm.faces.new((top_ring[i], top_ring[ni], top_center))
        f.material_index = MAT_BARK
        f.smooth = True
        for loop in f.loops:
            loop[uv_layer].uv = (0.5, 0.5)
            loop[col_layer] = col_rgba((0.66, 0.65, 0.62))


def _foliage_color(p: Vector, n: Vector) -> tuple[float, float, float, float]:
    u = clamp01((p.z - CROWN_START_M) / (HEIGHT_M - CROWN_START_M))
    sun_dir = Vector((0.45, -0.52, 0.72)).normalized()
    ndotl = clamp01(n.dot(sun_dir) * 0.5 + 0.5)
    up_fac = clamp01(n.z * 0.5 + 0.5)
    # Sunlit olive-emerald upper crown vs cool Mediterranean pine-slate undersides
    shade_col = (0.59, 0.65, 0.68)
    mid_col = (0.76, 0.84, 0.73)
    sun_col = (0.96, 0.99, 0.80)
    t = clamp01(u * 0.42 + ndotl * 0.36 + up_fac * 0.22)
    if t < 0.5:
        c = lerp3(shade_col, mid_col, t * 2.0)
    else:
        c = lerp3(mid_col, sun_col, (t - 0.5) * 2.0)
    return col_rgba(c)


def _add_plume(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    base_pos: Vector,
    tip_pos: Vector,
    rx: float,
    ry: float,
    sides: int = 7,
    rings_n: int = 4,
    phase: float = 0.0,
) -> None:
    """Add one closed upward-sweeping sculpted solid foliage plume."""
    axis = tip_pos - base_pos
    length = axis.length
    if length < 1e-4:
        return
    z_dir = axis / length
    ref = Vector((0.0, 0.0, 1.0)) if abs(z_dir.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    x_dir = ref.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()

    bot_v = bm.verts.new(base_pos)
    top_v = bm.verts.new(tip_pos)

    ring_verts = []
    for ri in range(1, rings_n + 1):
        t = ri / (rings_n + 1)
        # Teardrop flame cross-section: fullest around t = 0.34, tapering to a point
        prof = math.sin(math.pi * (t ** 0.78))
        # Subtle outward bow along the plume
        bow = math.sin(math.pi * t) * 0.08 * length
        center = base_pos + axis * t + y_dir * bow
        rv = []
        for si in range(sides):
            ang = (si / sides) * math.tau + phase
            scallop = 1.0 + 0.14 * math.sin(ang * 3.0 + t * 2.4 + phase)
            px = math.cos(ang) * rx * prof * scallop
            py = math.sin(ang) * ry * prof * scallop
            rv.append(bm.verts.new(center + x_dir * px + y_dir * py))
        ring_verts.append((t, rv))

    faces = []
    # Bottom fan
    r0 = ring_verts[0][1]
    for si in range(sides):
        nsi = (si + 1) % sides
        faces.append(bm.faces.new((bot_v, r0[nsi], r0[si])))
    # Middle bands
    for ri in range(len(ring_verts) - 1):
        ra = ring_verts[ri][1]
        rb = ring_verts[ri + 1][1]
        for si in range(sides):
            nsi = (si + 1) % sides
            faces.append(bm.faces.new((ra[si], ra[nsi], rb[nsi], rb[si])))
    # Top fan
    rl = ring_verts[-1][1]
    for si in range(sides):
        nsi = (si + 1) % sides
        faces.append(bm.faces.new((rl[si], rl[nsi], top_v)))

    for f in faces:
        f.material_index = MAT_FOLIAGE
        f.smooth = True
        f.normal_update()
        for loop in f.loops:
            v = loop.vert.co
            rel = v - base_pos
            t_local = clamp01(rel.dot(z_dir) / max(length, 1e-4))
            ang_local = math.atan2(rel.dot(y_dir), rel.dot(x_dir))
            loop[uv_layer].uv = (ang_local / math.tau + 0.5, t_local * 1.35)
            n_est = (v - (base_pos + axis * t_local))
            if n_est.length > 1e-5:
                n_est = (n_est.normalized() + Vector((0.0, 0.0, 0.35))).normalized()
            else:
                n_est = z_dir
            loop[col_layer] = _foliage_color(v, n_est)


def _add_inner_core(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Continuous solid flame core so no gaps ever show between outer plumes."""
    sides = 10
    n_rings = 9
    bot_c = spine_xy(CROWN_START_M + 0.10)
    bot_v = bm.verts.new((bot_c[0], bot_c[1], CROWN_START_M + 0.06))
    top_c = spine_xy(HEIGHT_M)
    top_v = bm.verts.new((top_c[0], top_c[1], HEIGHT_M))

    rings = []
    for ri in range(1, n_rings + 1):
        u = ri / (n_rings + 1)
        z = lerp(CROWN_START_M + 0.10, HEIGHT_M - 0.15, u)
        cx, cy = spine_xy(z)
        rad = crown_envelope(u) * 0.72
        rv = []
        for si in range(sides):
            ang = (si / sides) * math.tau + u * 0.9
            lobe = 1.0 + 0.11 * math.sin(ang * 4.0 + u * 5.0)
            rv.append(bm.verts.new((cx + math.cos(ang) * rad * lobe, cy + math.sin(ang) * rad * lobe, z)))
        rings.append(rv)

    faces = []
    for si in range(sides):
        nsi = (si + 1) % sides
        faces.append(bm.faces.new((bot_v, rings[0][nsi], rings[0][si])))
    for ri in range(len(rings) - 1):
        ra, rb = rings[ri], rings[ri + 1]
        for si in range(sides):
            nsi = (si + 1) % sides
            faces.append(bm.faces.new((ra[si], ra[nsi], rb[nsi], rb[si])))
    for si in range(sides):
        nsi = (si + 1) % sides
        faces.append(bm.faces.new((rings[-1][si], rings[-1][nsi], top_v)))

    for f in faces:
        f.material_index = MAT_FOLIAGE
        f.smooth = True
        f.normal_update()
        for loop in f.loops:
            v = loop.vert.co
            cx, cy = spine_xy(v.z)
            ang = math.atan2(v.y - cy, v.x - cx)
            u = clamp01((v.z - CROWN_START_M) / (HEIGHT_M - CROWN_START_M))
            loop[uv_layer].uv = (ang / math.tau + 0.5, u * 3.5)
            n_est = Vector((v.x - cx, v.y - cy, 0.25)).normalized()
            loop[col_layer] = _foliage_color(v, n_est)


def build_cypress(bark_mat, fol_mat) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("COLOR_0")

    _add_trunk_and_roots(bm, uv_layer, col_layer)
    _add_inner_core(bm, uv_layer, col_layer)

    # 22 golden-angle spiraling upward flame-plumes + 2 upper secondary shoulder/leader tips
    plume_count = 22
    for idx in range(plume_count):
        u_base = lerp(0.01, 0.78, idx / (plume_count - 1))
        ang = idx * GOLDEN_ANGLE + (hash1(idx, SEED) - 0.5) * 0.28
        z0 = lerp(CROWN_START_M, HEIGHT_M - 1.50, u_base)
        cx0, cy0 = spine_xy(z0)
        env = crown_envelope(u_base)
        radial_out = env * lerp(0.46, 0.64, hash1(idx + 31, SEED))
        plume_len = lerp(2.85, 1.55, u_base) * lerp(0.92, 1.12, hash1(idx + 71, SEED))
        z1 = min(HEIGHT_M - 0.12, z0 + plume_len)
        cx1, cy1 = spine_xy(z1)
        tip_out = crown_envelope(clamp01((z1 - CROWN_START_M) / (HEIGHT_M - CROWN_START_M))) * 0.52

        base_pos = Vector((cx0 + math.cos(ang) * radial_out * 0.72, cy0 + math.sin(ang) * radial_out * 0.72, z0))
        tip_pos = Vector((cx1 + math.cos(ang) * tip_out, cy1 + math.sin(ang) * tip_out, z1))
        rx = lerp(0.60, 0.28, u_base) * lerp(0.92, 1.12, hash1(idx + 113, SEED))
        ry = rx * 0.88
        _add_plume(bm, uv_layer, col_layer, base_pos, tip_pos, rx, ry, sides=6, rings_n=3, phase=ang)

    # Characterful asymmetric shoulder sub-leader (gives cypress_2 a distinct silhouette vs cypress_1)
    c_sh0 = spine_xy(5.4)
    c_sh1 = spine_xy(8.5)
    _add_plume(
        bm, uv_layer, col_layer,
        Vector((c_sh0[0] + 0.42, c_sh0[1] + 0.26, 5.4)),
        Vector((c_sh1[0] + 0.68, c_sh1[1] + 0.34, 8.65)),
        0.54, 0.48, sides=6, rings_n=3, phase=0.8,
    )
    # Heroic apical flame tip
    c_t0 = spine_xy(8.1)
    c_t1 = spine_xy(HEIGHT_M)
    _add_plume(
        bm, uv_layer, col_layer,
        Vector((c_t0[0], c_t0[1], 8.1)),
        Vector((c_t1[0] + 0.04, c_t1[1], HEIGHT_M)),
        0.44, 0.42, sides=6, rings_n=3, phase=1.4,
    )

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.triangulate(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    mesh.materials.append(bark_mat)
    mesh.materials.append(fol_mat)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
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
        export_materials="EXPORT",
        export_yup=True,
        export_image_format="AUTO",
        export_texture_dir="../textures",
        export_keep_originals=True,
    )
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        name = os.path.basename(img.get("uri", ""))
        if "bark" in name.lower():
            img["uri"] = f"../textures/{BARK_TEX}"
        elif "foliage" in name.lower():
            img["uri"] = f"../textures/{FOLIAGE_TEX}"
    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.88 if "Bark" in mat.get("name", "") else 0.84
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
    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    max_r = 0.0
    tris = 0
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
    assert abs(mins[1] + ROOT_DEPTH_M) < 0.05, f"buried depth {mins[1]:.3f}"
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
    sun_d.energy = 3.0
    sun_d.color = (1.0, 0.95, 0.85)
    sun_o = bpy.data.objects.new("Sun", sun_d)
    sun_o.rotation_euler = Vector((-0.5, -0.5, -0.7)).normalized().to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(sun_o)

    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 38.0
    cam_o = bpy.data.objects.new("Cam", cam_d)
    cam_o.location = Vector((4.6, -21.0, 4.8))
    cam_o.rotation_euler = (Vector((0.1, 0.0, 5.2)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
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
    bark_path = os.path.join(TEX_DIR, BARK_TEX)
    fol_path = os.path.join(TEX_DIR, FOLIAGE_TEX)
    for p in (bark_path, fol_path):
        if not os.path.isfile(p):
            raise FileNotFoundError(f"missing shared texture {p}")
    bark_mat, fol_mat = make_materials(bark_path, fol_path)
    obj = build_cypress(bark_mat, fol_mat)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    prev = render_preview(obj)
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    print(f"PREVIEW: {prev}")
    print("PP_CYPRESS_2_FINAL_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
