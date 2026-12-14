# SPDX-License-Identifier: CC0-1.0
"""Hero-quality distant forest clumps composed directly from Penguin Pass hero trees.

Imports our real exported hero conifer and broadleaf glTFs from
`godot/assets/penguin-pass/models/` and composes 3 dense, organic, hillside-ready
multi-tree groves that match the exact visual quality, materials, textures,
shading, and `COLOR_0` vertex colours of roadside hero trees:

1. `pp_forest_clump_pine_a` (Warm Alpine Conifer Grove, 6 hero pines):
   Composes `pp_pine_1`, `pp_pine_2`, `pp_pine_3`, `pp_pine_4`, `pp_pine_5`,
   and `pp_pine_7` (golden alpine larch accent) into a cohesive ~19-21 m wide
   asymmetric alpine conifer stand (~3,464 tris, 2 deduplicated materials:
   `Bark_Pine`, `Leaves_Pine`).

2. `pp_forest_clump_pine_b` (High-Elevation Twin-Spire Conifer Grove, 6 hero pines):
   Composes `pp_pine_8` (twin-trunk mountain fir), `pp_pine_1`, `pp_pine_6`
   (windswept timberline flag pine), `pp_pine_2`, `pp_pine_3`, and `pp_pine_5`
   into a taller twin-spire ~20-22 m ridge silhouette (~3,912 tris, 2
   deduplicated materials: `Bark_Pine`, `Leaves_Pine`).

3. `pp_forest_clump_broadleaf_a` (Lush Valley Broadleaf Grove, 5-6 hero broadleafs):
   Composes `pp_broadleaf_5` (ancient spreading oak), `pp_broadleaf_4` (autumn
   amber maple), `pp_broadleaf_2`, `pp_broadleaf_3` (silver birch clump), and
   `pp_broadleaf_1` (x2) into a cohesive ~20-21 m valley woodland clump with
   gentle UV/material-delimited welding + decimation preserving hero silhouettes,
   shading, and 4 deduplicated materials (`Bark_Broadleaf`, `Bark_Birch`,
   `Foliage_Broadleaf`, `Foliage_Autumn`).

Slope grounding:
   Outer/lower trees are gently sunk (`z = -1.2..-2.0 m`) on top of each hero
   tree's existing `-1.8..-2.6 m` buried root buttresses, and only the deeply
   buried underground root bottom rings (`local z <= local_min_z + 0.15 m`) are
   extended cleanly downward where needed so outer trunks stay 100% embedded
   even on 33-36 deg alpine hillsides (`max_slope = 0.72`) from every yaw angle,
   with zero change to above-ground hero geometry.

Run (export glTFs to godot/assets/penguin-pass/models/ + render 4-panel preview):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_forest_clumps.py" -- --export

Pass `--preview-only` to render the contact sheet without overwriting glTFs.
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

# Canonical material name -> texture filename in `godot/assets/penguin-pass/textures/`
CANONICAL_MAT_TEXTURES: dict[str, str] = {
    "Bark_Pine": "pine_bark.png",
    "Leaves_Pine": "pine_foliage.png",
    "Bark_Broadleaf": "pine_bark.png",
    "Bark_Birch": "foliage_birch_bark.png",
    "Foliage_Broadleaf": "foliage_broadleaf.png",
    "Foliage_Autumn": "foliage_autumn.png",
}

# Tree placement tuple: (asset_id, x_m, y_m, z_offset_m, yaw_deg, scale)
# Coordinates are in Blender world space (Z-up, 1 unit = 1 m).

PINE_A_SPECS: list[tuple[str, float, float, float, float, float]] = [
    # Warm Alpine Conifer Grove (~18.2 x 16.0 m, tight interlocking alpine stand + golden larch)
    ("pp_pine_4", -0.6,  0.4, -0.45,  18.0, 1.35),  # Central hero grand spruce
    ("pp_pine_7",  5.4, -1.2, -1.35,  76.0, 1.34),  # East golden alpine larch accent (overlaps hero)
    ("pp_pine_2", -5.8, -1.6, -1.45, 148.0, 1.34),  # West broad lush spruce (overlaps hero)
    ("pp_pine_1",  2.4,  4.8, -1.40, 224.0, 1.30),  # North-east spire
    ("pp_pine_3", -4.0,  4.6, -1.55, 305.0, 1.28),  # North-west tall alpine pine
    ("pp_pine_5", -0.4, -4.8, -1.60,  52.0, 1.32),  # South lower apron spruce
]

PINE_B_SPECS: list[tuple[str, float, float, float, float, float]] = [
    # High-Elevation Twin-Spire Conifer Grove (~19.5 x 15.5 m, tight asymmetric twin-spire ridge)
    ("pp_pine_8", -2.8,  0.6, -0.45,  25.0, 1.35),  # West hero twin-trunk mountain fir
    ("pp_pine_1",  3.2, -0.6, -0.70, 112.0, 1.35),  # East tall companion spire
    ("pp_pine_6",  5.6,  1.6, -1.65,  32.0, 1.26),  # Far east windswept flag pine (organic ridge overhang)
    ("pp_pine_2", -6.2, -1.8, -1.60, 196.0, 1.28),  # Far west broad flank spruce
    ("pp_pine_3",  0.6,  4.6, -1.50, 272.0, 1.28),  # North saddle pine
    ("pp_pine_5", -0.6, -4.6, -1.65,  64.0, 1.30),  # South lower apron spruce
]

BROADLEAF_A_SPECS: list[tuple[str, float, float, float, float, float]] = [
    # Lush Valley Broadleaf Grove (~19.2 x 17.5 m, all 5 distinct hero broadleafs interlocked)
    ("pp_broadleaf_5", -0.6,  1.2, -0.55,  22.0, 1.25),  # Central ancient spreading oak
    ("pp_broadleaf_4",  5.8, -0.8, -1.40, 118.0, 1.18),  # East autumn amber maple accent
    ("pp_broadleaf_3", -5.2, -3.2, -1.35, 290.0, 1.16),  # SW silver birch clump (white bark visible!)
    ("pp_broadleaf_2", -5.4,  4.0, -1.50, 210.0, 1.18),  # NW lush valley broadleaf
    ("pp_broadleaf_1",  1.4, -5.0, -1.55,  74.0, 1.14),  # South-SE woodland edge
]


# ---------------------------------------------------------------------------
# Canonical Material Deduplication & Hero glTF Composition
# ---------------------------------------------------------------------------


def _canonical_mat_name(raw_name: str) -> str:
    """Strip Blender `.001` duplicate suffixes to match canonical hero material names."""
    base = raw_name.split(".", 1)[0]
    if base in CANONICAL_MAT_TEXTURES:
        return base
    for key in CANONICAL_MAT_TEXTURES:
        if raw_name.startswith(key):
            return key
    raise RuntimeError(f"Unrecognized hero tree material: {raw_name!r}")


def get_canonical_material(
    cache: dict[str, bpy.types.Material],
    canonical_name: str,
) -> bpy.types.Material:
    """Build or reuse one clean matte travel-poster material referencing TEX_DIR."""
    if canonical_name in cache:
        return cache[canonical_name]

    tex_name = CANONICAL_MAT_TEXTURES[canonical_name]
    tex_path = os.path.join(TEX_DIR, tex_name)
    if not os.path.isfile(tex_path):
        raise RuntimeError(f"Missing hero tree texture: {tex_path}")

    mat = bpy.data.materials.new(name=canonical_name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    img = bpy.data.images.load(tex_path, check_existing=True)
    img.name = tex_name
    tex.image = img

    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Color"

    mix = nodes.new(type="ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0

    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    cache[canonical_name] = mat
    return mat


def _import_hero_mesh(
    asset_id: str,
    mat_cache: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Import one hero glTF mesh, normalize UV/Color slots, and deduplicate materials."""
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    if not os.path.isfile(path):
        raise RuntimeError(f"Missing hero glTF: {path}")

    before = set(bpy.data.objects)
    ret = bpy.ops.import_scene.gltf(filepath=path)
    if ret != {"FINISHED"}:
        raise RuntimeError(f"Failed importing {path}: {ret}")

    added = [ob for ob in bpy.data.objects if ob not in before]
    meshes = [ob for ob in added if ob.type == "MESH"]
    empties = [ob for ob in added if ob.type != "MESH"]
    if len(meshes) != 1:
        raise RuntimeError(f"Expected 1 mesh object from {asset_id}, got {len(meshes)}")

    ob = meshes[0]
    # Detach from any glTF root empty while keeping world transform, then remove empties
    world_xf = ob.matrix_world.copy()
    ob.parent = None
    ob.matrix_world = world_xf
    for em in empties:
        bpy.data.objects.remove(em, do_unlink=True)

    # Bake any importer root transform into mesh data
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    me = ob.data
    # Ensure consistent UV layer name
    if me.uv_layers:
        me.uv_layers[0].name = "UVMap"
    # Ensure consistent active vertex color attribute name (`Color`)
    if not me.color_attributes:
        raise RuntimeError(f"{asset_id} has no vertex color attribute after glTF import")
    me.color_attributes[0].name = "Color"
    me.color_attributes.active_color = me.color_attributes[0]
    me.color_attributes.render_color_index = 0

    # Replace duplicate imported materials with shared canonical materials
    old_mats = list(me.materials)
    for slot_idx, raw_mat in enumerate(old_mats):
        if raw_mat is None:
            continue
        cname = _canonical_mat_name(raw_mat.name)
        canon = get_canonical_material(mat_cache, cname)
        me.materials[slot_idx] = canon
        if raw_mat != canon and raw_mat.users == 0:
            bpy.data.materials.remove(raw_mat)

    return ob


def _extend_buried_root_bottom(
    ob: bpy.types.Object,
    target_min_z: float,
) -> None:
    """Extend ONLY the already-buried bottom root ring downward to `target_min_z`.

    Leaves all above-ground geometry (Z >= -1.0 m) 100% untouched while ensuring
    outer trunks at radius r never hover on 33-36 deg alpine hillsides.
    """
    me = ob.data
    zs = [v.co.z for v in me.vertices]
    cur_min_z = min(zs)
    if cur_min_z <= target_min_z + 1e-4:
        return
    # Safety check: only touch the bottom root cap strictly underground
    if cur_min_z > -1.0:
        return
    dz = target_min_z - cur_min_z
    band = cur_min_z + 0.18
    for v in me.vertices:
        if v.co.z <= band:
            v.co.z += dz
    me.update()


def build_grove(
    name: str,
    specs: list[tuple[str, float, float, float, float, float]],
    mat_cache: dict[str, bpy.types.Material],
    max_slope_tan: float,
    min_root_floor_z: float,
    decimate_ratio: float | None = None,
) -> bpy.types.Object:
    """Compose hero trees into one grounded, deduplicated grove mesh."""
    parts: list[bpy.types.Object] = []

    for idx, (asset_id, x, y, z_off, yaw_deg, scale) in enumerate(specs):
        ob = _import_hero_mesh(asset_id, mat_cache)
        ob.name = f"_part_{name}_{idx}_{asset_id}"

        # Apply scale, yaw around Z, and XYZ placement
        xf = (
            Matrix.Translation((x, y, z_off))
            @ Euler((0.0, 0.0, math.radians(yaw_deg)), "XYZ").to_matrix().to_4x4()
            @ Matrix.Diagonal((scale, scale, scale, 1.0))
        )
        ob.data.transform(xf)
        ob.data.update()

        # Optional gentle per-tree weld + material/UV-delimited decimation BEFORE joining
        # (prevents cross-tree welding artifacts and preserves clean manifold topology)
        if decimate_ratio is not None and 0.0 < decimate_ratio < 1.0:
            bpy.ops.object.select_all(action="DESELECT")
            ob.select_set(True)
            bpy.context.view_layer.objects.active = ob

            weld = ob.modifiers.new("Weld", "WELD")
            weld.merge_threshold = 0.0005
            bpy.ops.object.modifier_apply(modifier="Weld")

            dec = ob.modifiers.new("Decimate", "DECIMATE")
            dec.decimate_type = "COLLAPSE"
            dec.ratio = decimate_ratio
            dec.use_collapse_triangulate = True
            dec.delimit = {"MATERIAL", "UV"}
            bpy.ops.object.modifier_apply(modifier="Decimate")

            ob.data.validate(verbose=False)

        # Guarantee buried root depth handles worst-case hillside slope at this radius
        r_trunk = math.hypot(x, y)
        req_min_z = min(min_root_floor_z, -(r_trunk * max_slope_tan + 0.65))
        _extend_buried_root_bottom(ob, req_min_z)

        parts.append(ob)

    # Join all trees cleanly into one mesh object
    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()

    grove = bpy.context.view_layer.objects.active
    grove.name = name
    grove.data.name = name
    grove.location = (0.0, 0.0, 0.0)
    grove.rotation_euler = (0.0, 0.0, 0.0)
    grove.scale = (1.0, 1.0, 1.0)
    grove.data.validate(verbose=False)

    # Ensure active color attribute is `Color`
    me = grove.data
    if me.color_attributes:
        me.color_attributes.active_color = me.color_attributes[0]
        me.color_attributes.render_color_index = 0

    return grove


# ---------------------------------------------------------------------------
# glTF Export & Verification
# ---------------------------------------------------------------------------


def _read_accessor(doc: dict, blob: bytes, acc_idx: int) -> list:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    ctype = acc["componentType"]
    fmt_map = {
        5120: ("b", 1),
        5121: ("B", 1),
        5122: ("h", 2),
        5123: ("H", 2),
        5125: ("I", 4),
        5126: ("f", 4),
    }
    ncomp_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    fmt_char, comp_bytes = fmt_map[ctype]
    ncomp = ncomp_map[acc["type"]]
    stride = bv.get("byteStride") or (ncomp * comp_bytes)
    normalized = bool(acc.get("normalized", False))
    norm_div = 65535.0 if (normalized and ctype == 5123) else (255.0 if (normalized and ctype == 5121) else 1.0)
    out = []
    pack_fmt = f"<{ncomp}{fmt_char}"
    for i in range(acc["count"]):
        vals = struct.unpack_from(pack_fmt, blob, start + i * stride)
        if norm_div != 1.0:
            vals = tuple(v / norm_div for v in vals)
        out.append(vals[0] if ncomp == 1 else vals)
    return out


def export_and_verify(obj: bpy.types.Object) -> dict:
    asset_id = obj.name
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")

    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)

    bpy.ops.object.select_all(action="DESELECT")
    obj.hide_viewport = False
    obj.hide_render = False
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    kw = dict(
        filepath=path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
    )
    try:
        ret = bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_all_vertex_colors", None)
        ret = bpy.ops.export_scene.gltf(**kw)
    if ret != {"FINISHED"}:
        raise RuntimeError(f"glTF export failed for {asset_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Post-process materials, texture URIs, and delete any stray PNG copies in MODELS_DIR
    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    # Map image indices cleanly to `../textures/<canonical>.png`
    images = doc.get("images", [])
    for img in images:
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)

    # Rebuild deduplicated images + textures from canonical material table
    canonical_images: list[dict] = []
    canonical_textures: list[dict] = []
    tex_name_to_idx: dict[str, int] = {}

    for mat in doc.get("materials", []):
        cname = _canonical_mat_name(mat["name"])
        tex_name = CANONICAL_MAT_TEXTURES[cname]
        if tex_name not in tex_name_to_idx:
            img_idx = len(canonical_images)
            tex_name_to_idx[tex_name] = img_idx
            canonical_images.append({
                "name": tex_name,
                "uri": f"../textures/{tex_name}",
            })
            canonical_textures.append({
                "sampler": 0,
                "source": img_idx,
            })

        mat["name"] = cname
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorTexture"] = {"index": tex_name_to_idx[tex_name]}
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}

    doc["images"] = canonical_images
    doc["textures"] = canonical_textures
    doc["samplers"] = [{"magFilter": 9729, "minFilter": 9987}]

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    # Verify exported binary data across all primitives
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    total_tris = 0
    total_verts = 0
    c0_min = 1.0
    c0_max = 0.0
    c0_sum = 0.0
    c0_cnt = 0

    for pi, prim in enumerate(doc["meshes"][0]["primitives"]):
        attrs = prim["attributes"]
        if "COLOR_0" not in attrs or "COLOR_1" in attrs:
            raise RuntimeError(f"{asset_id} prim {pi}: bad vertex color slots {list(attrs)}")
        positions = _read_accessor(doc, blob, attrs["POSITION"])
        indices = _read_accessor(doc, blob, prim["indices"])
        colors = _read_accessor(doc, blob, attrs["COLOR_0"])
        total_tris += len(indices) // 3
        total_verts += len(positions)
        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))
        for c in colors:
            lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
            c0_min = min(c0_min, lum)
            c0_max = max(c0_max, lum)
            c0_sum += lum
            c0_cnt += 1

    if c0_min > 0.99:
        raise RuntimeError(f"{asset_id}: COLOR_0 appears all-white (min luma={c0_min:.3f})")

    # Verify all referenced texture files exist and ZERO stray PNGs live in MODELS_DIR
    for img in doc["images"]:
        uri = img["uri"]
        if not uri.startswith("../textures/"):
            raise RuntimeError(f"{asset_id}: non-canonical image URI {uri!r}")
        resolved = os.path.normpath(os.path.join(MODELS_DIR, uri))
        if not os.path.isfile(resolved):
            raise RuntimeError(f"{asset_id}: missing target texture {resolved}")

    stray_pngs = [f for f in os.listdir(MODELS_DIR) if f.lower().endswith(".png")]
    if stray_pngs:
        raise RuntimeError(f"Stray PNGs found in {MODELS_DIR}: {stray_pngs}")

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    mat_names = [m["name"] for m in doc["materials"]]
    if len(mat_names) != len(set(mat_names)):
        raise RuntimeError(f"{asset_id}: duplicate materials found: {mat_names}")

    stats = {
        "id": asset_id,
        "triangles": total_tris,
        "vertices": total_verts,
        "material_count": len(mat_names),
        "materials": mat_names,
        "images": [img["uri"] for img in doc["images"]],
        "height_m": round(maxs[1] - mins[1], 3),
        "above_ground_m": round(maxs[1], 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(v, 3) for v in mins],
        "aabb_max_m": [round(v, 3) for v in maxs],
        "aabb_size_m": size,
        "color0_linear_luma": [round(c0_min, 3), round(c0_sum / max(1, c0_cnt), 3), round(c0_max, 3)],
    }
    print(
        f"  {asset_id:28s} tris={total_tris:5d} mats={len(mat_names)} "
        f"size={size} y=[{mins[1]:.2f}..{maxs[1]:.2f}] r={max_r:.2f}m "
        f"c0_lin={stats['color0_linear_luma']}"
    )
    return stats


# ---------------------------------------------------------------------------
# 4-Panel Preview Contact Sheet (tools/models/previews/pp_forest_clumps.png)
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _render_panel(
    scene: bpy.types.Scene,
    cam_loc: Vector,
    target: Vector,
    lens: float,
    rx: int,
    ry: int,
    out_path: str,
    samples: int = 24,
) -> None:
    bpy.ops.object.camera_add(location=cam_loc)
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = lens
    cam.data.clip_start = 0.5
    cam.data.clip_end = 1000.0
    fwd = (target - cam_loc).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    scene.camera = cam

    scene.render.resolution_x = rx
    scene.render.resolution_y = ry
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam, do_unlink=True)


def render_contact_sheet(
    clumps: list[bpy.types.Object],
    mat_cache: dict[str, bpy.types.Material],
) -> None:
    """Render 4-panel verification contact sheet:
    TL: Eye-level hero angle of all 3 groves on flat alpine meadow
    TR: Elevated 3/4 view (rotated 135 deg) verifying canopy cohesion from behind
    BL: 33-deg steep hillside embed test (verifying ZERO floating roots/trunks)
    BR: Side-by-side quality check next to single hero `pp_pine_1` & `pp_broadleaf_1`
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for c in clumps:
        c.hide_render = True

    hero_pine = _import_hero_mesh("pp_pine_1", mat_cache)
    hero_pine.name = "_ref_pp_pine_1"
    hero_pine.hide_render = True
    hero_broad = _import_hero_mesh("pp_broadleaf_1", mat_cache)
    hero_broad.name = "_ref_pp_broadleaf_1"
    hero_broad.hide_render = True

    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("ClumpPreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.58, 0.72, 0.84, 1.0)
        bg.inputs[1].default_value = 0.82

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.2
    sun.data.color = (1.0, 0.95, 0.87)
    sun.rotation_euler = (math.radians(48.0), math.radians(10.0), math.radians(-36.0))

    ground_mat = _make_flat_mat("_prev_meadow", (0.28, 0.41, 0.20, 1.0))

    pw, ph = 960, 540
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_fc_{i}.png") for i in range(4)]

    def clear_stage() -> None:
        for ob in list(bpy.data.objects):
            if ob.name.startswith("_stage_"):
                bpy.data.objects.remove(ob, do_unlink=True)

    def place_copy(src: bpy.types.Object, tag: str, loc: tuple[float, float, float], yaw_deg: float = 0.0) -> None:
        d = src.copy()
        d.data = src.data
        d.name = f"_stage_{tag}_{src.name}"
        d.location = loc
        d.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        d.hide_render = False
        bpy.context.collection.objects.link(d)

    xs = (-27.0, 0.0, 27.0)

    # Panel 0 (TL): Eye-level hero angle of all 3 groves
    clear_stage()
    bpy.ops.mesh.primitive_plane_add(size=280.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_stage_ground"
    g.data.materials.append(ground_mat)
    for x, src in zip(xs, clumps):
        place_copy(src, "tl", (x, 0.0, 0.0), 0.0)
    _render_panel(scene, Vector((0.0, -82.0, 9.5)), Vector((0.0, 0.0, 6.2)), 40.0, pw, ph, tmp[0])

    # Panel 1 (TR): Elevated 3/4 view rotated 135 deg
    clear_stage()
    bpy.ops.mesh.primitive_plane_add(size=280.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_stage_ground"
    g.data.materials.append(ground_mat)
    for x, src in zip(xs, clumps):
        place_copy(src, "tr", (x, 0.0, 0.0), 135.0)
    _render_panel(scene, Vector((14.0, -88.0, 44.0)), Vector((0.0, 0.0, 5.5)), 40.0, pw, ph, tmp[1])

    # Panel 2 (BL): 33-deg steep hillside embed test
    clear_stage()
    slope_ang = math.radians(33.0)
    tan_s = math.tan(slope_ang)
    bpy.ops.mesh.primitive_plane_add(size=220.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_stage_slope"
    g.rotation_euler = (0.0, slope_ang, 0.0)
    g.data.materials.append(ground_mat)
    for x, src in zip((-25.0, 0.0, 25.0), clumps):
        place_copy(src, "bl", (x, 0.0, -x * tan_s), 0.0)
    _render_panel(scene, Vector((8.0, -96.0, 6.0)), Vector((0.0, 0.0, 3.0)), 38.0, pw, ph, tmp[2])

    # Panel 3 (BR): Side-by-side quality check next to single hero pp_pine_1 & pp_broadleaf_1
    clear_stage()
    bpy.ops.mesh.primitive_plane_add(size=260.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_stage_ground"
    g.data.materials.append(ground_mat)
    # Left pair: single hero pp_pine_1 right next to pp_forest_clump_pine_a
    place_copy(hero_pine, "br_hp", (-25.0, -2.5, 0.0), 15.0)
    place_copy(clumps[0], "br_pa", (-11.5, 1.0, 0.0), 0.0)
    # Right pair: pp_forest_clump_broadleaf_a right next to single hero pp_broadleaf_1
    place_copy(clumps[2], "br_ba", (11.5, 1.0, 0.0), 0.0)
    place_copy(hero_broad, "br_hb", (25.5, -2.5, 0.0), -20.0)
    _render_panel(scene, Vector((0.0, -82.0, 9.0)), Vector((0.0, 0.0, 5.8)), 40.0, pw, ph, tmp[3])

    clear_stage()
    bpy.data.objects.remove(hero_pine, do_unlink=True)
    bpy.data.objects.remove(hero_broad, do_unlink=True)
    bpy.data.objects.remove(sun, do_unlink=True)
    for c in clumps:
        c.hide_render = False

    ow, oh = pw * 2, ph * 2
    out = np.zeros((oh, ow, 4), dtype=np.float32)
    offsets = [(0, ph), (pw, ph), (0, 0), (pw, 0)]
    for p_path, (ox, oy) in zip(tmp, offsets):
        im = bpy.data.images.load(p_path, check_existing=False)
        arr = np.array(im.pixels[:], dtype=np.float32).reshape(ph, pw, 4)
        out[oy : oy + ph, ox : ox + pw] = arr
        bpy.data.images.remove(im)
        os.remove(p_path)
    out[:, pw - 2 : pw + 2] = (0.08, 0.11, 0.16, 1.0)
    out[ph - 2 : ph + 2, :] = (0.08, 0.11, 0.16, 1.0)

    out_path = os.path.join(PREVIEW_DIR, "pp_forest_clumps.png")
    sheet = bpy.data.images.new("pp_forest_clumps_sheet", ow, oh, alpha=False)
    sheet.pixels.foreach_set(out.ravel())
    sheet.file_format = "PNG"
    sheet.filepath_raw = out_path
    sheet.save()
    bpy.data.images.remove(sheet)
    print(f"wrote {out_path} ({ow}x{oh})")


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def main() -> int:
    do_export = "--preview-only" not in sys.argv
    clear_scene()

    mat_cache: dict[str, bpy.types.Material] = {}

    pine_a = build_grove(
        "pp_forest_clump_pine_a",
        PINE_A_SPECS,
        mat_cache,
        max_slope_tan=0.72,
        min_root_floor_z=-4.2,
        decimate_ratio=None,
    )
    pine_b = build_grove(
        "pp_forest_clump_pine_b",
        PINE_B_SPECS,
        mat_cache,
        max_slope_tan=0.72,
        min_root_floor_z=-4.2,
        decimate_ratio=None,
    )
    broad_a = build_grove(
        "pp_forest_clump_broadleaf_a",
        BROADLEAF_A_SPECS,
        mat_cache,
        max_slope_tan=0.65,
        min_root_floor_z=-4.2,
        decimate_ratio=0.52,
    )

    clumps = [pine_a, pine_b, broad_a]

    if do_export:
        print("Exporting hero-composed forest clumps...")
        all_stats = [export_and_verify(obj) for obj in clumps]
        stats_path = os.path.join(ROOT, "target", "pp_forest_clumps_stats.json")
        os.makedirs(os.path.dirname(stats_path), exist_ok=True)
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump(all_stats, f, indent=2)
            f.write("\n")
        print(f"wrote {stats_path}")

    render_contact_sheet(clumps, mat_cache)
    print("PP_FOREST_CLUMPS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
