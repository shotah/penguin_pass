# SPDX-License-Identifier: CC0-1.0
"""Hero-quality distant jungle canopy clump (`pp_jungle_clump_a`) composed from Penguin Pass jungle heroes.

Imports our exported tropical hero tree glTFs (`pp_jungle_1`..`pp_jungle_4`) from
`godot/assets/penguin-pass/models/` and composes one dense, smooth-shaded,
heroic, hillside-ready rainforest grove for distant tropical slopes (125–620 m+):

- `pp_jungle_clump_a` (Emergent Rainforest Canopy Grove, 6 hero jungle trees):
  Composes one towering emergent kapok (`pp_jungle_1`), two interlocking
  strangler fig / banyan mid-canopy domes (`pp_jungle_3` x2), two outward-sweeping
  coconut palms (`pp_jungle_2` x2) for unmistakable 360-degree tropical silhouette
  readability at 300 m+, and one lush giant banana-palmetto understory apron
  (`pp_jungle_4`), with welded smooth shading + selective sharp creases, smooth
  grove-wide travel-poster `COLOR_0` shading, and 2 deduplicated canonical
  materials (`Bark_Jungle` -> `jungle_bark.png`, `Foliage_Jungle` ->
  `jungle_foliage.png`).

Slope grounding:
  Outer/flank trees are sunk gently (`z = -0.95..-1.15 m`) on top of each hero's
  buried root system, and every tree's underground root bottom ring is extended
  downward to handle worst-case 35-37 deg jungle hillsides (`max_slope_tan = 0.75`)
  at the true outermost root/buttress/prop-root radius, with proportional bark UV
  continuation and zero change to above-ground silhouettes.

Run (export glTF to godot/assets/penguin-pass/models/ + render previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_clumps.py" -- --export

Pass `--preview-only` to render previews without overwriting glTFs.
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys
from collections import defaultdict

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

# Canonical material name -> shared material texture in `godot/assets/penguin-pass/textures/`
CANONICAL_MAT_TEXTURES: dict[str, str] = {
    "Bark_Jungle": "jungle_bark.png",
    "Foliage_Jungle": "jungle_foliage.png",
}

# Tree placement spec:
#   (asset_id, x_m, y_m, z_offset_m, yaw_deg, scale, decimate_ratio, foliage_tint, bark_tint)
# Coordinates are in Blender world space (Z-up, 1 unit = 1 m).
# Note: `pp_jungle_2` (palm) curves outward toward local +X, so yaw aims the sweep away from grove center.
JUNGLE_A_SPECS: list[
    tuple[str, float, float, float, float, float, float, tuple[float, float, float], tuple[float, float, float]]
] = [
    # 1. Central emergent rainforest kapok (~+18.0 m umbrella crowning the layered canopy)
    (
        "pp_jungle_1",
        -0.5,
        0.5,
        -0.75,
        22.0,
        1.42,
        0.42,
        (1.07, 1.05, 0.89),  # sun-kissed warm emerald-chartreuse emergent umbrella
        (1.00, 1.00, 0.98),
    ),
    # 2. East main strangler fig / banyan (~+12.2 m deep lush emerald mid-canopy anchor)
    (
        "pp_jungle_3",
        4.6,
        -1.0,
        -0.85,
        108.0,
        1.38,
        0.38,
        (0.87, 0.98, 0.98),  # deep tropical emerald-viridian mass
        (0.95, 0.97, 0.94),
    ),
    # 3. North-west strangler fig / banyan (~+11.8 m cooler jade mid-canopy depth layer)
    (
        "pp_jungle_3",
        -4.6,
        2.5,
        -0.95,
        242.0,
        1.34,
        0.36,
        (0.83, 0.95, 1.08),  # cool rainforest blue-jade shadow depth
        (0.92, 0.94, 0.96),
    ),
    # 4. North-east sweeping coconut palm (~+14.1 m bursting above banyan dome toward NE)
    (
        "pp_jungle_2",
        3.0,
        3.4,
        -0.85,
        46.0,
        1.46,
        0.48,
        (1.11, 1.08, 0.85),  # bright sunlit warm palm-lime burst
        (1.04, 1.00, 0.94),
    ),
    # 5. South-west sweeping coconut palm (~+12.3 m curving outward SW for 360-deg silhouette)
    (
        "pp_jungle_2",
        -4.5,
        -2.9,
        -1.00,
        218.0,
        1.30,
        0.46,
        (1.05, 1.06, 0.88),  # vibrant sunlit tropical palm green
        (1.00, 0.98, 0.94),
    ),
    # 6. South-east giant banana-palmetto understory (~+7.6 m lush broad-leaf canopy skirt)
    (
        "pp_jungle_4",
        0.8,
        -4.2,
        -0.90,
        312.0,
        1.44,
        0.44,
        (1.09, 1.08, 0.87),  # fresh luminous understory banana-lime
        (0.94, 0.96, 0.92),
    ),
]


# ---------------------------------------------------------------------------
# Color Math & Canonical Material Deduplication
# ---------------------------------------------------------------------------


def _clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _lin_to_srgb(c: float) -> float:
    c = _clamp01(c)
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def _srgb_to_lin(c: float) -> float:
    c = _clamp01(c)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _luma(r: float, g: float, b: float) -> float:
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _clamp_srgb_luma(
    r: float, g: float, b: float, min_srgb_luma: float = 0.56, max_srgb_luma: float = 0.85
) -> tuple[float, float, float]:
    r, g, b = _clamp01(r), _clamp01(g), _clamp01(b)
    lum = _luma(r, g, b)
    if lum < min_srgb_luma and lum > 1e-5:
        s = min_srgb_luma / lum
        r, g, b = _clamp01(r * s), _clamp01(g * s), _clamp01(b * s)
    elif lum > max_srgb_luma:
        s = max_srgb_luma / lum
        r, g, b = _clamp01(r * s), _clamp01(g * s), _clamp01(b * s)
    return r, g, b


def _canonical_mat_name(raw_name: str) -> str:
    """Strip Blender `.001` duplicate suffixes to match canonical hero material names."""
    base = raw_name.split(".", 1)[0]
    if base in CANONICAL_MAT_TEXTURES:
        return base
    for key in CANONICAL_MAT_TEXTURES:
        if raw_name.startswith(key):
            return key
    raise RuntimeError(f"Unrecognized hero jungle material: {raw_name!r}")


def get_canonical_material(
    cache: dict[str, bpy.types.Material],
    canonical_name: str,
) -> bpy.types.Material:
    """Build or reuse one clean matte travel-poster material referencing TEX_DIR read-only."""
    if canonical_name in cache:
        return cache[canonical_name]

    tex_name = CANONICAL_MAT_TEXTURES[canonical_name]
    tex_path = os.path.join(TEX_DIR, tex_name)
    if not os.path.isfile(tex_path):
        raise RuntimeError(f"Missing hero jungle texture: {tex_path}")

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
    """Import one hero jungle glTF mesh, normalize UV/Color slots, and deduplicate materials."""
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
    world_xf = ob.matrix_world.copy()
    ob.parent = None
    ob.matrix_world = world_xf
    for em in empties:
        bpy.data.objects.remove(em, do_unlink=True)

    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    me = ob.data
    if me.uv_layers:
        me.uv_layers[0].name = "UVMap"
    if not me.color_attributes:
        raise RuntimeError(f"{asset_id} has no vertex color attribute after glTF import")
    me.color_attributes[0].name = "Color"
    me.color_attributes.active_color = me.color_attributes[0]
    me.color_attributes.render_color_index = 0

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


def _strip_thin_distant_wires(ob: bpy.types.Object) -> None:
    """Remove thin disconnected hanging vine tubes (< 0.16 m radius) from distant kapok clumps.

    Thin liana strands read cleanly up close on roadside hero `pp_jungle_1`, but at 300 m+
    under 800p motion thin wire geometry aliases and pinches under decimation.
    """
    me = ob.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    bark_mat_idxs = {
        mi for mi, m in enumerate(me.materials) if m is not None and "Bark" in m.name
    }
    if not bark_mat_idxs:
        bm.free()
        return

    visited: set[int] = set()
    to_delete: list[bmesh.types.BMFace] = []
    for f in bm.faces:
        if f.index in visited or f.material_index not in bark_mat_idxs:
            continue
        # Flood-fill connected component within bark material
        stack = [f]
        comp_faces: list[bmesh.types.BMFace] = []
        comp_verts: set[bmesh.types.BMVert] = set()
        while stack:
            cur = stack.pop()
            if cur.index in visited:
                continue
            visited.add(cur.index)
            comp_faces.append(cur)
            for v in cur.verts:
                comp_verts.add(v)
                for lf in v.link_faces:
                    if lf.index not in visited and lf.material_index in bark_mat_idxs:
                        stack.append(lf)

        xs = [v.co.x for v in comp_verts]
        ys = [v.co.y for v in comp_verts]
        zs = [v.co.z for v in comp_verts]
        z_min, z_max = min(zs), max(zs)
        # Hanging lianas sit high above ground (z_min > 3.0 m) and have tiny face count / surface area
        area = sum(cf.calc_area() for cf in comp_faces)
        span = max(max(xs) - min(xs), max(ys) - min(ys), z_max - z_min)
        if z_min > 2.5 and area < 5.5 and span > 1.8:
            to_delete.extend(comp_faces)

    if to_delete:
        bmesh.ops.delete(bm, geom=to_delete, context="FACES")
        bm.to_mesh(me)
        me.update()
    bm.free()


def _extend_buried_root_bottom(
    ob: bpy.types.Object,
    max_slope_tan: float,
    min_root_floor_z: float,
) -> float:
    """Extend ONLY the already-buried bottom root ring downward to embed on steep hillsides.

    Measures the true outermost horizontal radius across all buried root vertices
    (including kapok plank buttresses and banyan aerial prop roots) so zero outer
    roots hover on 35-37 deg slopes from any yaw angle, and shifts bark UVs
    proportionally so there is no texture stretching.
    """
    me = ob.data
    zs = [v.co.z for v in me.vertices]
    cur_min_z = min(zs)
    if cur_min_z > -1.0:
        return cur_min_z

    band = cur_min_z + 0.20
    bottom_vidxs = {v.index for v in me.vertices if v.co.z <= band}
    r_root_max = max(math.hypot(me.vertices[i].co.x, me.vertices[i].co.y) for i in bottom_vidxs)
    target_min_z = min(min_root_floor_z, -(r_root_max * max_slope_tan + 0.85))
    if cur_min_z <= target_min_z + 1e-4:
        return cur_min_z

    dz = target_min_z - cur_min_z  # negative
    for i in bottom_vidxs:
        me.vertices[i].co.z += dz

    # Keep vertical bark UVs proportional across the extended buried root skirt
    if me.uv_layers:
        uv_data = me.uv_layers[0].data
        for poly in me.polygons:
            for li in poly.loop_indices:
                if me.loops[li].vertex_index in bottom_vidxs:
                    uv_data[li].uv.y += dz * 0.45

    me.update()
    return target_min_z


def _smooth_and_tint_tree(
    ob: bpy.types.Object,
    foliage_tint: tuple[float, float, float],
    bark_tint: tuple[float, float, float],
    grove_z_min: float,
    grove_z_max: float,
) -> None:
    """Apply smooth shading with selective creases and smooth continuous `COLOR_0`.

    1. Smooth-shades all faces so curved trunks and canopy cushions read velvety
       and graphic rather than raw polygon grids.
    2. Averages loop `COLOR_0` per `(vertex, material)` to eliminate flat-shaded
       triangle-boundary color jumps, then applies per-tree tropical palette
       separation and a gentle grove-wide sunlit-crown vs cool-underside gradient.
    3. Splits only sharp intentional structural creases (> 52 deg, e.g., frond
       midribs, buttress ridges, and flat bottom caps) via `EDGE_SPLIT`.
    """
    me = ob.data
    for p in me.polygons:
        p.use_smooth = True
    me.update()

    # Smooth + tint vertex colors cleanly in sRGB luminance bounds
    col_attr = me.color_attributes.get("Color") or me.color_attributes[0]
    is_corner = col_attr.domain == "CORNER"

    # Build map from material index -> is_foliage
    mat_is_fol: dict[int, bool] = {}
    for mi, m in enumerate(me.materials):
        mat_is_fol[mi] = bool(m is not None and "Foliage" in m.name)

    sun_dir = Vector((0.40, -0.35, 0.85)).normalized()

    if is_corner:
        # Accumulate per-(vertex, material) linear colors to remove flat-facet color steps
        acc: dict[tuple[int, int], list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
        for poly in me.polygons:
            mi = poly.material_index
            for li in poly.loop_indices:
                vi = me.loops[li].vertex_index
                c = col_attr.data[li].color
                bucket = acc[(vi, mi)]
                bucket[0] += c[0]
                bucket[1] += c[1]
                bucket[2] += c[2]
                bucket[3] += 1.0

        avg_lin: dict[tuple[int, int], tuple[float, float, float]] = {}
        for key, (sr, sg, sb, cnt) in acc.items():
            inv = 1.0 / max(cnt, 1.0)
            avg_lin[key] = (sr * inv, sg * inv, sb * inv)

        for poly in me.polygons:
            mi = poly.material_index
            is_fol = mat_is_fol.get(mi, False)
            tint = foliage_tint if is_fol else bark_tint
            for li in poly.loop_indices:
                vi = me.loops[li].vertex_index
                v = me.vertices[vi]
                lr, lg, lb = avg_lin[(vi, mi)]
                sr, sg, sb = _lin_to_srgb(lr), _lin_to_srgb(lg), _lin_to_srgb(lb)

                # Apply subtle per-tree hue/value variation + grove-wide vertical/sun shading
                h_t = _clamp01((v.co.z - grove_z_min) / max(grove_z_max - grove_z_min, 1.0))
                n_sun = _clamp01(v.normal.dot(sun_dir) * 0.5 + 0.5)
                if is_fol:
                    # Heroic sunlit upper crown warmth vs cool shaded rainforest under-canopy
                    lift = _lerp(0.92, 1.07, 0.58 * h_t + 0.42 * n_sun)
                    sr = sr * tint[0] * lift * _lerp(0.96, 1.04, h_t)
                    sg = sg * tint[1] * lift
                    sb = sb * tint[2] * lift * _lerp(1.05, 0.94, h_t)
                    sr, sg, sb = _clamp_srgb_luma(sr, sg, sb, min_srgb_luma=0.56, max_srgb_luma=0.85)
                else:
                    # Rich grounded mossy trunks & buried roots without black crush
                    root_ao = _lerp(0.88, 1.02, _clamp01((v.co.z + 2.5) / 6.0))
                    sr = sr * tint[0] * root_ao
                    sg = sg * tint[1] * root_ao
                    sb = sb * tint[2] * root_ao
                    sr, sg, sb = _clamp_srgb_luma(sr, sg, sb, min_srgb_luma=0.56, max_srgb_luma=0.82)

                col_attr.data[li].color = (_srgb_to_lin(sr), _srgb_to_lin(sg), _srgb_to_lin(sb), 1.0)
    else:
        # POINT domain fallback
        v_fol: dict[int, bool] = {}
        for poly in me.polygons:
            is_fol = mat_is_fol.get(poly.material_index, False)
            for li in poly.loop_indices:
                v_fol[me.loops[li].vertex_index] = is_fol
        for vi, v in enumerate(me.vertices):
            is_fol = v_fol.get(vi, False)
            tint = foliage_tint if is_fol else bark_tint
            c = col_attr.data[vi].color
            sr, sg, sb = _lin_to_srgb(c[0]), _lin_to_srgb(c[1]), _lin_to_srgb(c[2])
            h_t = _clamp01((v.co.z - grove_z_min) / max(grove_z_max - grove_z_min, 1.0))
            lift = _lerp(0.93, 1.06, h_t) if is_fol else _lerp(0.90, 1.02, _clamp01((v.co.z + 2.5) / 6.0))
            sr, sg, sb = _clamp_srgb_luma(sr * tint[0] * lift, sg * tint[1] * lift, sb * tint[2] * lift, 0.56, 0.85)
            col_attr.data[vi].color = (_srgb_to_lin(sr), _srgb_to_lin(sg), _srgb_to_lin(sb), 1.0)

    # Selective sharp creases on true structural edges (> 60 deg) while keeping organic cushions velvety smooth
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    es = ob.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    es.use_edge_angle = True
    es.split_angle = math.radians(60.0)
    es.use_edge_sharp = False
    bpy.ops.object.modifier_apply(modifier="EdgeSplit")
    ob.data.validate(verbose=False)


def build_jungle_clump(
    name: str,
    specs: list[
        tuple[str, float, float, float, float, float, float, tuple[float, float, float], tuple[float, float, float]]
    ],
    mat_cache: dict[str, bpy.types.Material],
    max_slope_tan: float = 0.75,
    min_root_floor_z: float = -5.2,
) -> bpy.types.Object:
    """Compose hero jungle trees into one smooth-shaded, grounded, deduplicated grove mesh."""
    parts: list[bpy.types.Object] = []
    grove_z_min = 0.0
    grove_z_max = 18.2

    for idx, (asset_id, x, y, z_off, yaw_deg, scale, dec_ratio, fol_tint, bark_tint) in enumerate(specs):
        ob = _import_hero_mesh(asset_id, mat_cache)
        ob.name = f"_part_{name}_{idx}_{asset_id}"

        xf = (
            Matrix.Translation((x, y, z_off))
            @ Euler((0.0, 0.0, math.radians(yaw_deg)), "XYZ").to_matrix().to_4x4()
            @ Matrix.Diagonal((scale, scale, scale, 1.0))
        )
        ob.data.transform(xf)
        ob.data.update()

        # Weld imported flat-split vertices into clean manifold shells, strip thin
        # distant-shimmering hanging lianas on kapok, then decimate gently per tree.
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob

        weld = ob.modifiers.new("Weld", "WELD")
        weld.merge_threshold = 0.0005
        bpy.ops.object.modifier_apply(modifier="Weld")

        if asset_id == "pp_jungle_1":
            _strip_thin_distant_wires(ob)

        if 0.0 < dec_ratio < 1.0:
            dec = ob.modifiers.new("Decimate", "DECIMATE")
            dec.decimate_type = "COLLAPSE"
            dec.ratio = dec_ratio
            dec.use_collapse_triangulate = True
            dec.delimit = {"MATERIAL", "UV"}
            bpy.ops.object.modifier_apply(modifier="Decimate")

        ob.data.validate(verbose=False)

        # Extend buried root bottoms to embed cleanly on 35-37 deg jungle slopes
        _extend_buried_root_bottom(ob, max_slope_tan=max_slope_tan, min_root_floor_z=min_root_floor_z)

        # Apply smooth shading + selective sharp creases + smooth grove-tinted COLOR_0
        _smooth_and_tint_tree(ob, fol_tint, bark_tint, grove_z_min=grove_z_min, grove_z_max=grove_z_max)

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

    me = grove.data
    if me.color_attributes:
        me.color_attributes.active_color = me.color_attributes[0]
        me.color_attributes.render_color_index = 0

    return grove


# ---------------------------------------------------------------------------
# glTF Export & Strict Verification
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

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    # Remove any stray PNG copies written into MODELS_DIR
    for img in doc.get("images", []):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)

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
    c0_lin_min, c0_lin_max, c0_lin_sum, c0_cnt = 1.0, 0.0, 0.0, 0
    c0_srgb_min, c0_srgb_max = 1.0, 0.0
    out_ok, out_tot = 0, 0
    surfaces = []

    for pi, prim in enumerate(doc["meshes"][0]["primitives"]):
        attrs = prim["attributes"]
        if "COLOR_0" not in attrs or "COLOR_1" in attrs:
            raise RuntimeError(f"{asset_id} prim {pi}: bad vertex color slots {list(attrs)}")
        positions = _read_accessor(doc, blob, attrs["POSITION"])
        normals = _read_accessor(doc, blob, attrs["NORMAL"])
        indices = _read_accessor(doc, blob, prim["indices"])
        colors = _read_accessor(doc, blob, attrs["COLOR_0"])
        tris = len(indices) // 3
        total_tris += tris
        total_verts += len(positions)
        surfaces.append({"material": doc["materials"][prim["material"]]["name"], "triangles": tris})

        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))

        for ti in range(0, len(indices), 3):
            pa = Vector(positions[indices[ti]])
            pb = Vector(positions[indices[ti + 1]])
            pc = Vector(positions[indices[ti + 2]])
            gn = (pb - pa).cross(pc - pa)
            if gn.length < 1e-8:
                continue
            an = (
                Vector(normals[indices[ti]])
                + Vector(normals[indices[ti + 1]])
                + Vector(normals[indices[ti + 2]])
            )
            out_tot += 1
            if gn.dot(an) > 0.0:
                out_ok += 1

        for c in colors:
            lum_lin = _luma(c[0], c[1], c[2])
            lum_srgb = _luma(_lin_to_srgb(c[0]), _lin_to_srgb(c[1]), _lin_to_srgb(c[2]))
            c0_lin_min = min(c0_lin_min, lum_lin)
            c0_lin_max = max(c0_lin_max, lum_lin)
            c0_lin_sum += lum_lin
            c0_srgb_min = min(c0_srgb_min, lum_srgb)
            c0_srgb_max = max(c0_srgb_max, lum_srgb)
            c0_cnt += 1

    if c0_lin_min > 0.99:
        raise RuntimeError(f"{asset_id}: COLOR_0 appears all-white (min luma={c0_lin_min:.3f})")
    if c0_lin_min < 0.25:
        raise RuntimeError(f"{asset_id}: COLOR_0 linear luma too dark ({c0_lin_min:.3f} < 0.25)")
    if out_ok < int(out_tot * 0.995):
        raise RuntimeError(f"{asset_id}: outward normal check failed ({out_ok}/{out_tot})")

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
        "surfaces": surfaces,
        "images": [img["uri"] for img in doc["images"]],
        "height_m": round(maxs[1] - mins[1], 3),
        "above_ground_m": round(maxs[1], 3),
        "buried_depth_m": round(mins[1], 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(v, 3) for v in mins],
        "aabb_max_m": [round(v, 3) for v in maxs],
        "aabb_size_m": size,
        "color0_linear_luma": [round(c0_lin_min, 3), round(c0_lin_sum / max(1, c0_cnt), 3), round(c0_lin_max, 3)],
        "color0_srgb_luma": [round(c0_srgb_min, 3), round(c0_srgb_max, 3)],
        "outward_normals": f"{out_ok}/{out_tot}",
    }
    print(
        f"  {asset_id:24s} tris={total_tris:5d} mats={len(mat_names)} "
        f"size={size} y=[{mins[1]:.2f}..{maxs[1]:.2f}] r={max_r:.2f}m "
        f"c0_lin={stats['color0_linear_luma']} c0_srgb={stats['color0_srgb_luma']} "
        f"normals={stats['outward_normals']}"
    )
    return stats


# ---------------------------------------------------------------------------
# Preview Contact Sheet & 300 m+ Distant Hillside Verification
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
    cam.data.clip_end = 1500.0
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


def render_previews(
    clump: bpy.types.Object,
    mat_cache: dict[str, bpy.types.Material],
) -> tuple[str, str]:
    """Render 4-panel contact sheet + 300 m+ distant jungle hillside read check.

    Contact sheet (`pp_jungle_clumps.png`):
      TL: Eye-level hero 3/4 view of `pp_jungle_clump_a` on jungle floor
      TR: Elevated 3/4 rear/side views (rotated 120 deg & 240 deg) checking 360-deg silhouette
      BL: 35-deg steep jungle hillside embed test (0 deg & 180 deg) proving ZERO floating roots
      BR: Side-by-side scale/quality check next to single hero `pp_jungle_1` (kapok) & `pp_jungle_2` (palm)

    Distant hillside (`pp_jungle_clump_distant.png`):
      Clustered jungle mountainside viewed from ~320 m away checking travel-poster canopy read.
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    clump.hide_render = True

    hero_kapok = _import_hero_mesh("pp_jungle_1", mat_cache)
    hero_kapok.name = "_ref_pp_jungle_1"
    hero_kapok.hide_render = True
    hero_palm = _import_hero_mesh("pp_jungle_2", mat_cache)
    hero_palm.name = "_ref_pp_jungle_2"
    hero_palm.hide_render = True

    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("JungleClumpWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.56, 0.76, 0.74, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.2
    sun.data.color = (1.0, 0.95, 0.84)
    sun.rotation_euler = (math.radians(46.0), math.radians(10.0), math.radians(-38.0))

    ground_mat = _make_flat_mat("_prev_jungle_floor", (0.19, 0.34, 0.17, 1.0))

    pw, ph = 960, 540
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_jc_{i}.png") for i in range(4)]

    def clear_stage() -> None:
        for ob in list(bpy.data.objects):
            if ob.name.startswith("_stage_"):
                bpy.data.objects.remove(ob, do_unlink=True)

    def place_copy(
        src: bpy.types.Object,
        tag: str,
        loc: tuple[float, float, float],
        yaw_deg: float = 0.0,
        scale: float = 1.0,
    ) -> None:
        d = src.copy()
        d.data = src.data
        d.name = f"_stage_{tag}_{src.name}"
        d.location = loc
        d.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        d.scale = (scale, scale, scale)
        d.hide_render = False
        bpy.context.collection.objects.link(d)

    # Panel 0 (TL): Eye-level hero angle of pp_jungle_clump_a
    clear_stage()
    bpy.ops.mesh.primitive_plane_add(size=320.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_stage_ground"
    g.data.materials.append(ground_mat)
    place_copy(clump, "tl", (0.0, 0.0, 0.0), 0.0)
    _render_panel(scene, Vector((0.0, -48.0, 8.5)), Vector((0.0, 0.0, 8.2)), 42.0, pw, ph, tmp[0])

    # Panel 1 (TR): Elevated 3/4 view of two rotated copies (95 deg & 220 deg)
    clear_stage()
    bpy.ops.mesh.primitive_plane_add(size=320.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_stage_ground"
    g.data.materials.append(ground_mat)
    place_copy(clump, "tr_a", (-15.0, 0.0, 0.0), 95.0)
    place_copy(clump, "tr_b", (15.0, 0.0, 0.0), 220.0)
    _render_panel(scene, Vector((6.0, -76.0, 38.0)), Vector((0.0, 0.0, 7.0)), 40.0, pw, ph, tmp[1])

    # Panel 2 (BL): 35-deg steep hillside embed test (0 deg & 180 deg)
    clear_stage()
    slope_ang = math.radians(35.0)
    tan_s = math.tan(slope_ang)
    bpy.ops.mesh.primitive_plane_add(size=260.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_stage_slope"
    g.rotation_euler = (0.0, slope_ang, 0.0)
    g.data.materials.append(ground_mat)
    place_copy(clump, "bl_0", (-15.0, 0.0, 15.0 * tan_s), 0.0)
    place_copy(clump, "bl_180", (15.0, 0.0, -15.0 * tan_s), 180.0)
    _render_panel(scene, Vector((4.0, -98.0, 11.0)), Vector((0.0, 0.0, 8.0)), 38.0, pw, ph, tmp[2])

    # Panel 3 (BR): Side-by-side scale & visual cohesion next to single hero kapok & palm
    clear_stage()
    bpy.ops.mesh.primitive_plane_add(size=300.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_stage_ground"
    g.data.materials.append(ground_mat)
    place_copy(hero_kapok, "br_hk", (-21.0, -2.0, 0.0), 15.0)
    place_copy(clump, "br_clump", (1.5, 1.5, 0.0), 15.0)
    place_copy(hero_palm, "br_hp", (21.5, -2.0, 0.0), -35.0)
    _render_panel(scene, Vector((0.0, -76.0, 9.5)), Vector((0.0, 0.0, 8.0)), 40.0, pw, ph, tmp[3])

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

    sheet_path = os.path.join(PREVIEW_DIR, "pp_jungle_clumps.png")
    sheet = bpy.data.images.new("pp_jungle_clumps_sheet", ow, oh, alpha=False)
    sheet.pixels.foreach_set(out.ravel())
    sheet.file_format = "PNG"
    sheet.filepath_raw = sheet_path
    sheet.save()
    bpy.data.images.remove(sheet)
    print(f"wrote {sheet_path} ({ow}x{oh})")

    # Bonus verification render: 300 m+ tropical mountainside canopy read
    clear_stage()
    # +20 deg rotation around +X tilts +Y upward (away from camera) to form a rising jungle ridge
    ridge_ang = math.radians(20.0)
    tan_r = math.tan(ridge_ang)
    bpy.ops.mesh.primitive_plane_add(size=640.0, location=(0.0, 40.0, 18.0))
    ridge = bpy.context.active_object
    ridge.name = "_stage_ridge"
    ridge.rotation_euler = (ridge_ang, 0.0, 0.0)
    ridge.data.materials.append(ground_mat)

    # Scatter a dense tropical canopy slope at varied yaw/scale ~310..390 m from camera
    placements = [
        (-86.0, -18.0, 12.0, 1.25),
        (-56.0, -24.0, 95.0, 1.15),
        (-26.0, -16.0, 188.0, 1.32),
        (4.0, -22.0, 274.0, 1.20),
        (36.0, -14.0, 48.0, 1.38),
        (68.0, -18.0, 142.0, 1.18),
        (94.0, -10.0, 232.0, 1.28),
        (-74.0, 14.0, 205.0, 1.40),
        (-42.0, 10.0, 310.0, 1.30),
        (-10.0, 16.0, 65.0, 1.45),
        (22.0, 12.0, 160.0, 1.28),
        (54.0, 18.0, 290.0, 1.36),
        (84.0, 14.0, 35.0, 1.22),
        (-58.0, 48.0, 130.0, 1.42),
        (-22.0, 50.0, 245.0, 1.35),
        (14.0, 52.0, 15.0, 1.48),
        (48.0, 48.0, 112.0, 1.32),
        (78.0, 46.0, 200.0, 1.38),
    ]
    for pi, (px, py, pyaw, pscale) in enumerate(placements):
        pz = 18.0 + (py - 40.0) * tan_r
        place_copy(clump, f"dist_{pi}", (px, py, pz), pyaw, pscale)

    dist_path = os.path.join(PREVIEW_DIR, "pp_jungle_clump_distant.png")
    _render_panel(
        scene,
        Vector((0.0, -330.0, 16.0)),
        Vector((0.0, 16.0, 20.0)),
        48.0,
        1280,
        720,
        dist_path,
        samples=24,
    )
    print(f"wrote {dist_path} (1280x720)")

    clear_stage()
    bpy.data.objects.remove(hero_kapok, do_unlink=True)
    bpy.data.objects.remove(hero_palm, do_unlink=True)
    bpy.data.objects.remove(sun, do_unlink=True)
    clump.hide_render = False
    return sheet_path, dist_path


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def main() -> int:
    do_export = "--preview-only" not in sys.argv
    clear_scene()

    mat_cache: dict[str, bpy.types.Material] = {}

    jungle_a = build_jungle_clump(
        "pp_jungle_clump_a",
        JUNGLE_A_SPECS,
        mat_cache,
        max_slope_tan=0.75,
        min_root_floor_z=-5.2,
    )

    if do_export:
        print("Exporting hero-composed jungle canopy clump...")
        stats = export_and_verify(jungle_a)
        stats_path = os.path.join(ROOT, "target", "pp_jungle_clumps_stats.json")
        os.makedirs(os.path.dirname(stats_path), exist_ok=True)
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump([stats], f, indent=2)
            f.write("\n")
        print(f"wrote {stats_path}")

    render_previews(jungle_a, mat_cache)
    print("PP_JUNGLE_CLUMPS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
