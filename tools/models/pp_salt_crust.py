# SPDX-License-Identifier: CC0-1.0
"""Procedural luminous polygonal salt-pan crust tile (`pp_salt_crust`).

Low ground-plate scatter for Salt Basin (`salt.json` / `rocks.json`):
- Authors shared 512x512 seamless matte `../textures/stone_salt_crust.png`
  with broad sunlit ivory plates (#E8E2D4), mineral crack troughs (#C9C2B2),
  and subtle brine-stain edge variation (#B7A48A), albedo luminance 0.18..0.88.
- 13 unequal polygonal salt plates across a ~12.6 m (r ~ 6.3 m) patch,
  above-ground height 0.045..0.078 m (strictly <= 0.08 m, hard cap 0.10 m)
  with 0.014..0.022 m recessed geometric crack seams in salt-shade #C9C2B2
  and tapered outer plate rims that blend cleanly into the playa floor.
- Continuous closed buried skirt down to Z = -0.18 m (`origin_at_base: false`,
  `lift_m: 0.0`) so the patch stays grounded on gentle pan swells.
- Smooth shading on plate tops with selective sharp creases (~45 deg) on plate
  bevel rims, linear COLOR_0 >= 0.27, 480..760 triangles.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_salt_crust.py"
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
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
TARGET_DIR = os.path.join(ROOT, "target")

ASSET_ID = "pp_salt_crust"
CRUST_TEX = "stone_salt_crust.png"
SKIRT_DEPTH_M = -0.18

MATERIAL_DEFS = [
    ("Salt_Crust", CRUST_TEX, None, 0.88, 0.0),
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


def generate_salt_crust_texture(path: str, size: int = 512) -> None:
    """Author seamless 512x512 matte polygonal salt-crust texture (albedo 0.18..0.88)."""
    rng = np.random.default_rng(5301)
    y_grid, x_grid = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)

    # Periodic cellular Voronoi sites on a 5x5 jittered grid for broad graphic plates.
    grid_n = 5
    sites = []
    site_tints = []
    for gy in range(grid_n):
        for gx in range(grid_n):
            sx = (gx + 0.18 + 0.64 * float(rng.random())) / grid_n
            sy = (gy + 0.18 + 0.64 * float(rng.random())) / grid_n
            sites.append((sx, sy))
            site_tints.append(float(rng.uniform(-0.032, 0.028)))

    # Smooth periodic domain warp so polygon walls look naturally evaporitic.
    wx = (
        0.016 * np.sin(2.0 * math.pi * (y_grid * 2.0 + 0.17))
        + 0.009 * np.cos(2.0 * math.pi * (x_grid * 3.0 - y_grid * 2.0 + 0.41))
    )
    wy = (
        0.016 * np.cos(2.0 * math.pi * (x_grid * 2.0 + 0.63))
        + 0.009 * np.sin(2.0 * math.pi * (x_grid * 2.0 + y_grid * 3.0 + 0.29))
    )
    px = (x_grid + wx) % 1.0
    py = (y_grid + wy) % 1.0

    d1 = np.full((size, size), 1e9, dtype=np.float32)
    d2 = np.full((size, size), 1e9, dtype=np.float32)
    cell_tint = np.zeros((size, size), dtype=np.float32)

    for (sx, sy), tint in zip(sites, site_tints):
        dx = np.abs(px - sx)
        dx = np.minimum(dx, 1.0 - dx)
        dy = np.abs(py - sy)
        dy = np.minimum(dy, 1.0 - dy)
        dist = np.sqrt(dx * dx + dy * dy)
        closer = dist < d1
        d2 = np.where(closer, d1, np.minimum(d2, dist))
        cell_tint = np.where(closer, tint, cell_tint)
        d1 = np.where(closer, dist, d1)

    edge_dist = d2 - d1
    # Crisp polygonal crack seam + subtle raised crystalline rim beside each seam.
    seam = np.clip(1.0 - edge_dist / 0.024, 0.0, 1.0)
    seam = seam * seam * (3.0 - 2.0 * seam)
    lip = np.exp(-((edge_dist - 0.026) / 0.016) ** 2)

    # Broad periodic mineral evaporation mottling (low-frequency, calm at 800p).
    mottle = (
        0.50
        + 0.24 * np.sin(2.0 * math.pi * (x_grid * 2.0 + y_grid * 1.0 + 0.13))
        + 0.16 * np.cos(2.0 * math.pi * (x_grid * 3.0 - y_grid * 2.0 + 0.51))
        + 0.10 * np.sin(2.0 * math.pi * (x_grid * 5.0 + y_grid * 4.0 + 0.27))
    )
    mottle = np.clip(mottle, 0.0, 1.0)
    brine = np.clip((mottle - 0.48) * 1.9, 0.0, 1.0)

    # Palette from docs/courses/salt-kit.md:
    # sunlit plate #E6E0D2, salt shade #C9C2B2, brine stain #B7A48A
    plate_col = np.array([0.875, 0.855, 0.805], dtype=np.float32)
    lip_col = np.array([0.905, 0.888, 0.842], dtype=np.float32)
    brine_col = np.array([0.745, 0.678, 0.585], dtype=np.float32)
    seam_col = np.array([0.675, 0.635, 0.568], dtype=np.float32)

    rgb = plate_col[None, None, :] + cell_tint[:, :, None] * np.array([0.9, 0.92, 1.0], dtype=np.float32)
    rgb = rgb * (1.0 - 0.26 * brine[:, :, None]) + brine_col[None, None, :] * (0.26 * brine[:, :, None])
    rgb = rgb * (1.0 - 0.34 * lip[:, :, None]) + lip_col[None, None, :] * (0.34 * lip[:, :, None])
    rgb = rgb * (1.0 - 0.78 * seam[:, :, None]) + seam_col[None, None, :] * (0.78 * seam[:, :, None])

    # Clamp sRGB strictly inside art-direction luminance ceiling (<= 0.88).
    rgb = np.clip(rgb, 0.32, 0.885)
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    assert float(lum.min()) >= 0.18 and float(lum.max()) <= 0.88, f"luminance out of bounds: {lum.min():.3f}..{lum.max():.3f}"

    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = bpy.data.images.new("stone_salt_crust_gen", width=size, height=size, alpha=True)
    rgba = np.ones((size, size, 4), dtype=np.float32)
    rgba[:, :, :3] = rgb
    # Blender image pixels are bottom-to-top.
    img.pixels.foreach_set(rgba[::-1, :, :].ravel())
    tmp = path + ".tmp.png"
    img.filepath_raw = tmp
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp, path)
    print(f"WROTE TEXTURE {path} lum=[{lum.min():.3f}, {lum.max():.3f}]")


def make_materials() -> list[bpy.types.Material]:
    tex_path = os.path.join(TEX_DIR, CRUST_TEX)
    generate_salt_crust_texture(tex_path)
    mats = []
    for name, fname, tint, rough, metal in MATERIAL_DEFS:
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
        img = bpy.data.images.load(os.path.join(TEX_DIR, fname), check_existing=True)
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


def clip_polygon_halfplane(
    poly: list[tuple[float, float]],
    px: float,
    py: float,
    nx: float,
    ny: float,
) -> list[tuple[float, float]]:
    """Clip 2D convex polygon to half-plane (v - p) . n <= 0."""
    if not poly:
        return []
    out: list[tuple[float, float]] = []
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        da = (ax - px) * nx + (ay - py) * ny
        db = (bx - px) * nx + (by - py) * ny
        if da <= 0.0:
            out.append((ax, ay))
        if (da <= 0.0) != (db <= 0.0):
            t = da / (da - db)
            out.append((ax + (bx - ax) * t, ay + (by - ay) * t))
    return out


def inset_polygon(poly: list[tuple[float, float]], inset_m: float) -> list[tuple[float, float]]:
    """Shrink convex CCW polygon inward by inset_m along edge normals."""
    cx = sum(p[0] for p in poly) / len(poly)
    cy = sum(p[1] for p in poly) / len(poly)
    res = list(poly)
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        ex, ey = bx - ax, by - ay
        elen = math.hypot(ex, ey)
        if elen < 1e-5:
            continue
        # Outward normal for CCW polygon is (ey, -ex)/elen; verify against centroid.
        nx, ny = ey / elen, -ex / elen
        if (cx - ax) * nx + (cy - ay) * ny > 0.0:
            nx, ny = -nx, -ny
        res = clip_polygon_halfplane(res, ax - nx * inset_m, ay - ny * inset_m, nx, ny)
    return res


def cleanup_poly(poly: list[tuple[float, float]], min_edge: float = 0.22) -> list[tuple[float, float]]:
    """Remove tiny degenerate edges so every polygonal plate stays clean and crisp."""
    pts = list(poly)
    changed = True
    while changed and len(pts) > 3:
        changed = False
        for i in range(len(pts)):
            ax, ay = pts[i]
            bx, by = pts[(i + 1) % len(pts)]
            if math.hypot(bx - ax, by - ay) < min_edge:
                mx, my = 0.5 * (ax + bx), 0.5 * (ay + by)
                pts[i] = (mx, my)
                pts.pop((i + 1) % len(pts))
                changed = True
                break
    return pts


def build_salt_crust(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()

    # 13 unequal Voronoi sites: 1 central plate, 5 mid-ring plates, 7 outer tapered plates.
    sites: list[tuple[float, float, float, float]] = [
        # (cx, cy, top_z, seam_gap_half)
        (0.18, -0.14, 0.074, 0.032),
        (2.35, 0.42, 0.070, 0.030),
        (0.82, 2.28, 0.068, 0.032),
        (-1.95, 1.55, 0.072, 0.030),
        (-2.15, -1.25, 0.067, 0.030),
        (0.75, -2.35, 0.069, 0.032),
        # Outer tapered ring (meets playa floor smoothly at 0.025..0.048 m)
        (4.55, 1.45, 0.046, 0.035),
        (2.95, 4.15, 0.044, 0.034),
        (-0.85, 4.65, 0.047, 0.034),
        (-4.25, 3.15, 0.045, 0.035),
        (-4.85, -0.45, 0.046, 0.034),
        (-2.95, -4.10, 0.044, 0.035),
        (2.85, -3.95, 0.047, 0.034),
    ]

    # Irregular organic 12-gon outer boundary (radius ~5.6..6.28 m, never a hard disc).
    outer_n = 12
    outer_poly: list[tuple[float, float]] = []
    for k in range(outer_n):
        ang = (k / outer_n) * math.tau + 0.14
        rad = 5.90 + 0.34 * math.sin(ang * 3.0 + 0.6) + 0.18 * math.cos(ang * 5.0 - 0.4)
        outer_poly.append((math.cos(ang) * rad, math.sin(ang) * rad))

    # 1. Continuous closed seam floor & buried skirt (-0.18 m to +0.022 m)
    # Recessed seam bed sits slightly above Z=0.0 inside the central field (0.024 m)
    # and tapers gently to 0.008 m at the outer rim, then plunges vertically to -0.18 m.
    seam_top_verts = []
    skirt_bot_verts = []
    for ox, oy in outer_poly:
        seam_top_verts.append(bm.verts.new((ox * 0.99, oy * 0.99, 0.008)))
        skirt_bot_verts.append(bm.verts.new((ox * 1.015, oy * 1.015, SKIRT_DEPTH_M)))
    center_seam_v = bm.verts.new((0.0, 0.0, 0.026))
    center_bot_v = bm.verts.new((0.0, 0.0, SKIRT_DEPTH_M))

    for k in range(outer_n):
        kn = (k + 1) % outer_n
        # Recessed seam floor fan (salt-shade #C9C2B2 visible between plates!)
        f_top = bm.faces.new((center_seam_v, seam_top_verts[k], seam_top_verts[kn]))
        f_top.smooth = True
        # Outer vertical buried skirt wall (closed perimeter)
        f_wall = bm.faces.new((seam_top_verts[k], skirt_bot_verts[k], skirt_bot_verts[kn], seam_top_verts[kn]))
        f_wall.smooth = False
        # Closed bottom cap at Z = -0.18 m
        f_bot = bm.faces.new((center_bot_v, skirt_bot_verts[kn], skirt_bot_verts[k]))
        f_bot.smooth = False

    # 2. 13 Voronoi polygonal salt plates with geometric bevel rims & recessed seams
    for idx, (sx, sy, base_h, gap_half) in enumerate(sites):
        poly = list(outer_poly)
        for j, (ox, oy, _, _) in enumerate(sites):
            if j == idx:
                continue
            mx, my = 0.5 * (sx + ox), 0.5 * (sy + oy)
            dx, dy = ox - sx, oy - sy
            dlen = math.hypot(dx, dy)
            if dlen < 1e-5:
                continue
            nx, ny = dx / dlen, dy / dlen
            poly = clip_polygon_halfplane(poly, mx, my, nx, ny)
        poly = inset_polygon(poly, gap_half)
        poly = cleanup_poly(poly, min_edge=0.28)
        if len(poly) < 3:
            continue

        # Inner crown polygon for crisp beveled salt-plate shoulder.
        crown = inset_polygon(poly, 0.14)
        use_bevel = len(crown) == len(poly)

        pcx = sum(p[0] for p in poly) / len(poly)
        pcy = sum(p[1] for p in poly) / len(poly)
        dist_center = math.hypot(pcx, pcy)
        outer_t = clamp01((dist_center - 3.0) / 3.0)
        plate_h = base_h * (1.0 - 0.32 * outer_t)
        # Keep every plate top strictly <= 0.078 m above Z = 0.0
        plate_h = min(plate_h, 0.078)
        base_z = 0.012 * (1.0 - 0.45 * outer_t)

        # Inner raised lip ring + flat central salt basin for authentic Bonneville
        # evaporative polygon ridges (~540 tris across 13 plates).
        bot_ring = []
        lip_ring = []
        inner_ring = []
        for vx, vy in poly:
            r_v = math.hypot(vx, vy)
            # Outer perimeter edges taper gently toward 0.014 m so no hard disc edge shows
            edge_t = clamp01((r_v - 4.6) / 1.65)
            z_lip = max(plate_h * (1.0 - 0.62 * edge_t), 0.018)
            z_in = max(z_lip - 0.010 * (1.0 - 0.5 * edge_t), 0.014)
            bot_ring.append(bm.verts.new((vx, vy, base_z)))
            lip_ring.append(bm.verts.new((vx + (pcx - vx) * 0.07, vy + (pcy - vy) * 0.07, z_lip)))
            inner_ring.append(bm.verts.new((vx + (pcx - vx) * 0.24, vy + (pcy - vy) * 0.24, z_in)))

        # Center vertex gently dished below the raised evaporative rim
        c_top = bm.verts.new((pcx, pcy, max(plate_h - 0.012, 0.016)))
        m = len(poly)
        for k in range(m):
            kn = (k + 1) % m
            ft = bm.faces.new((c_top, inner_ring[k], inner_ring[kn]))
            ft.smooth = True
            fr = bm.faces.new((lip_ring[k], lip_ring[kn], inner_ring[kn], inner_ring[k]))
            fr.smooth = True
            fs = bm.faces.new((bot_ring[k], bot_ring[kn], lip_ring[kn], lip_ring[k]))
            fs.smooth = False

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    # Selective sharp creases on plate rims (~40 deg) and buried skirt edges
    for edge in bm.edges:
        if len(edge.link_faces) == 2:
            ang = edge.calc_face_angle(0.0)
            edge.smooth = ang < math.radians(42.0)

    # Assign planar world-scale UVs and smooth vertex colours (COLOR_0 linear >= 0.27)
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    for face in bm.faces:
        face.material_index = 0
        for loop in face.loops:
            co = loop.vert.co
            # Tile texture cleanly across the 12.6 m crust field (~4.2 m repeat)
            loop[uv_layer].uv = (co.x * 0.24 + 0.5, co.y * 0.24 + 0.5)
            r = math.hypot(co.x, co.y)
            edge_fade = clamp01((r - 4.0) / 2.3)
            if co.z <= 0.001:
                # Buried skirt: grounded alkali mineral tone (linear >= 0.34)
                c = (0.58, 0.53, 0.45, 1.0)
            elif co.z <= 0.028 and face.normal.z > 0.7:
                # Recessed crack seam floor: salt-shade #C9C2B2
                c = (0.72, 0.69, 0.62, 1.0)
            elif face.normal.z < 0.72:
                # Beveled plate rim side: soft warm salt-shade bevel
                c = (0.78, 0.75, 0.68, 1.0)
            else:
                # Sunlit plate top (#E8E2D4) tapering gently to warm brine stain at outer rim
                var = 0.025 * math.sin(co.x * 0.9 + co.y * 0.7)
                r_c = clamp01(0.95 + var - 0.08 * edge_fade)
                g_c = clamp01(0.94 + var - 0.11 * edge_fade)
                b_c = clamp01(0.90 + var - 0.16 * edge_fade)
                c = (r_c, g_c, b_c, 1.0)
            loop[col_layer] = (
                max(0.58, clamp01(c[0])),
                max(0.58, clamp01(c[1])),
                max(0.58, clamp01(c[2])),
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

    # Edge split on sharp creases so beveled plate rims read crisp at 800p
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
        tint, rough, metal = def_map.get(mat.get("name", ""), (None, 0.88, 0.0))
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
    assert maxs[1] <= 0.10, f"salt crust too tall: {maxs[1]:.4f} m (cap 0.10 m)"
    assert abs(mins[1] - SKIRT_DEPTH_M) < 0.03, f"buried depth {mins[1]:.3f}"
    assert 350 <= tris <= 800, f"triangle count {tris} outside craft band"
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
    sun_d.color = (1.0, 0.96, 0.88)
    sun_o = bpy.data.objects.new("Sun", sun_d)
    sun_o.rotation_euler = Vector((-0.6, -0.4, -0.5)).normalized().to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(sun_o)

    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0.0, 0.0, -0.002))
    ground = bpy.context.active_object
    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 38.0
    cam_o = bpy.data.objects.new("Cam", cam_d)
    cam_o.location = Vector((11.5, -10.5, 6.2))
    cam_o.rotation_euler = (Vector((0.0, 0.0, 0.05)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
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
    obj = build_salt_crust(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    prev = render_preview(obj)
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    print(f"PREVIEW: {prev}")
    print("PP_SALT_CRUST_FINAL_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
