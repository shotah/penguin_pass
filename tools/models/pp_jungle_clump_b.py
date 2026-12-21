# SPDX-License-Identifier: CC0-1.0
"""Hero-quality distant jungle canopy clump B (`pp_jungle_clump_b`): Palm, Fig & Palmetto Thicket.

Imports our accepted Wave 1 tropical hero tree glTFs (`pp_jungle_2`, `pp_jungle_3`,
`pp_jungle_4`) from `godot/assets/penguin-pass/models/` — intentionally ZERO kapok
(`pp_jungle_1`) — and composes an asymmetric second rainforest grove for distant
tropical slopes (125–620 m+):

- Asymmetric wedge skyline: a tall sweeping emergent coconut palm (`pp_jungle_2`,
  ~+18.6 m) with visible curved ringed trunk paired with a diverging companion palm
  (~+14.4 m) on the high wing, stepping down across an interlocking strangler-fig
  canopy bank (`pp_jungle_3` x3) to a low laterally sweeping flank palm (~+11.7 m) —
  unmistakably distinct from an emergent kapok dome and free of repeated-cupcake
  stamping across yaw angles.
- 360-deg perimeter ring of 5 broad-frond banana-palmetto clusters (`pp_jungle_4` x5)
  framing every side with crisp, feathery tropical fronds.
- Closed, recessed smooth-shaded tropical understory thicket (`Foliage_Jungle`)
  nested inside the trunk & palmetto ring, eliminating ground bleed at 125 m+
  while stepping down into a dark-shaded buried hillside apron (`Z <= -5.6 m`) so
  35–37 deg jungle slopes never show floating roots or blocky vertical walls.
- Canonical deduplicated matte materials (`Bark_Jungle` -> `jungle_bark.png`,
  `Foliage_Jungle` -> `jungle_foliage.png`) and smooth travel-poster `COLOR_0`.

Run (export glTF to godot/assets/penguin-pass/models/ + render previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_clump_b.py" -- --export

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

ASSET_ID = "pp_jungle_clump_b"

# Canonical material name -> shared material texture in `godot/assets/penguin-pass/textures/`
CANONICAL_MAT_TEXTURES: dict[str, str] = {
    "Bark_Jungle": "jungle_bark.png",
    "Foliage_Jungle": "jungle_foliage.png",
}

# Tree placement spec:
#   (asset_id, x_m, y_m, z_offset_m, yaw_deg, scale, decimate_ratio, foliage_tint, bark_tint)
# Coordinates are in Blender world space (Z-up, 1 unit = 1 m).
# Note: `pp_jungle_2` (coconut palm) sweeps outward toward local +X, so yaw aims the sweep away from grove center.
JUNGLE_B_SPECS: list[
    tuple[
        str,
        float,
        float,
        float,
        float,
        float,
        float,
        tuple[float, float, float],
        tuple[float, float, float],
    ]
] = [
    # --- High Asymmetric Palm Crest (East/NE rising wing -> West stepping down) ---
    # 1. Soaring hero emergent coconut palm (NE wing, cresting ~+18.6 m, sweeps NE with clear curved trunk)
    (
        "pp_jungle_2",
        3.1,
        1.7,
        -0.35,
        38.0,
        1.75,
        0.36,
        (1.12, 1.08, 0.83),  # warm sunlit golden-olive crown (#6BA346 highlight)
        (1.04, 1.00, 0.94),
    ),
    # 2. Companion diverging palm (SE wing, cresting ~+14.3 m, sweeps SSE)
    (
        "pp_jungle_2",
        3.3,
        -2.4,
        -0.80,
        304.0,
        1.40,
        0.34,
        (1.06, 1.05, 0.87),  # bright sunlit tropical emerald-lime fronds
        (1.00, 0.98, 0.94),
    ),
    # 3. Low leaning flank palm (far West/SW shoulder, cresting ~+11.6 m, sweeps WSW)
    (
        "pp_jungle_2",
        -4.5,
        -1.5,
        -1.05,
        204.0,
        1.17,
        0.33,
        (1.01, 1.03, 0.91),  # lively mid-green sweeping flank fronds
        (0.96, 0.95, 0.93),
    ),
    # --- Stepped Strangler-Fig Mid-Canopy Bank (elongated asymmetric wedge, NO cupcake dome) ---
    # 4. Central-East main strangler fig (~+13.1 m peak, anchors the high wing)
    (
        "pp_jungle_3",
        1.2,
        0.5,
        -0.70,
        78.0,
        1.30,
        0.25,
        (0.91, 1.00, 0.93),  # dominant rainforest emerald mass (#3B7A47)
        (0.95, 0.96, 0.93),
    ),
    # 5. West-North stepped strangler fig (~+10.2 m peak, drops roofline smoothly toward West)
    (
        "pp_jungle_3",
        -4.3,
        1.5,
        -1.80,
        214.0,
        1.13,
        0.24,
        (0.83, 0.95, 1.07),  # cooler blue-jade depth layer
        (0.92, 0.94, 0.96),
    ),
    # 6. South-West low sprawling fig (~+8.2 m peak, locks mid-canopy down into understory)
    (
        "pp_jungle_3",
        -1.9,
        -3.3,
        -2.50,
        326.0,
        1.01,
        0.23,
        (0.87, 0.97, 0.98),  # rich mid-jade canopy bolster
        (0.92, 0.95, 0.94),
    ),
    # --- 360-Deg Perimeter Palmetto Ring (5 broad-frond clusters framing every lower quadrant) ---
    # 7. South-Central front palmetto fan (~+6.3 m peak, breaks the front lower edge!)
    (
        "pp_jungle_4",
        0.9,
        -5.0,
        -0.90,
        278.0,
        1.26,
        0.22,
        (1.09, 1.07, 0.85),  # warm sunlit foreground banana-lime
        (0.95, 0.96, 0.92),
    ),
    # 8. East-SE sunlit palmetto fan (~+6.8 m peak)
    (
        "pp_jungle_4",
        5.5,
        -0.8,
        -0.85,
        352.0,
        1.34,
        0.22,
        (1.07, 1.06, 0.87),  # bright sunlit emerald-lime
        (0.95, 0.96, 0.92),
    ),
    # 9. North-NE palmetto fan (~+6.3 m peak)
    (
        "pp_jungle_4",
        2.1,
        4.7,
        -0.90,
        74.0,
        1.25,
        0.21,
        (1.02, 1.04, 0.90),  # fresh warm emerald fronds
        (0.93, 0.95, 0.92),
    ),
    # 10. North-West palmetto fan (~+6.1 m peak)
    (
        "pp_jungle_4",
        -4.9,
        3.4,
        -0.95,
        142.0,
        1.23,
        0.21,
        (0.98, 1.02, 0.93),  # cooler emerald-jade NW rim fronds
        (0.93, 0.95, 0.94),
    ),
    # 11. South-West palmetto fan (~+6.5 m peak)
    (
        "pp_jungle_4",
        -5.2,
        -2.7,
        -0.85,
        222.0,
        1.28,
        0.22,
        (1.05, 1.05, 0.88),  # luminous SW understory frond burst
        (0.94, 0.96, 0.93),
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


def _luma_bt709(r: float, g: float, b: float) -> float:
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _clamp_srgb_luma(
    r: float,
    g: float,
    b: float,
    min_srgb_luma: float = 0.56,
    max_srgb_luma: float = 0.86,
) -> tuple[float, float, float]:
    r, g, b = _clamp01(r), _clamp01(g), _clamp01(b)
    lum = _luma_bt709(r, g, b)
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


# ---------------------------------------------------------------------------
# Hero glTF Import, Grounding & Smooth Shading
# ---------------------------------------------------------------------------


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
    ob.rotation_mode = "XYZ"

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


def _extend_buried_root_bottom(
    ob: bpy.types.Object,
    max_slope_tan: float,
    min_root_floor_z: float,
) -> float:
    """Extend ONLY the already-buried bottom root ring downward to embed on steep hillsides."""
    me = ob.data
    zs = [v.co.z for v in me.vertices]
    cur_min_z = min(zs)
    if cur_min_z > -0.8:
        return cur_min_z

    band = cur_min_z + 0.25
    bottom_vidxs = {v.index for v in me.vertices if v.co.z <= band}
    r_root_max = max(math.hypot(me.vertices[i].co.x, me.vertices[i].co.y) for i in bottom_vidxs)
    target_min_z = max(-6.0, min(min_root_floor_z, -(r_root_max * max_slope_tan + 0.55)))
    if cur_min_z <= target_min_z + 1e-4:
        return cur_min_z

    dz = target_min_z - cur_min_z  # negative
    for i in bottom_vidxs:
        me.vertices[i].co.z += dz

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
    """Apply smooth shading with selective creases and smooth continuous `COLOR_0`."""
    me = ob.data
    for p in me.polygons:
        p.use_smooth = True
    me.update()

    col_attr = me.color_attributes.get("Color") or me.color_attributes[0]
    is_corner = col_attr.domain == "CORNER"

    mat_is_fol: dict[int, bool] = {}
    for mi, m in enumerate(me.materials):
        mat_is_fol[mi] = bool(m is not None and "Foliage" in m.name)

    sun_dir = Vector((0.40, -0.35, 0.85)).normalized()

    if is_corner:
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

                h_t = _clamp01((v.co.z - grove_z_min) / max(grove_z_max - grove_z_min, 1.0))
                n_sun = _clamp01(v.normal.dot(sun_dir) * 0.5 + 0.5)
                if is_fol:
                    lift = _lerp(0.91, 1.09, 0.56 * h_t + 0.44 * n_sun)
                    sr = sr * tint[0] * lift * _lerp(0.95, 1.06, h_t)
                    sg = sg * tint[1] * lift
                    sb = sb * tint[2] * lift * _lerp(1.06, 0.92, h_t)
                    sr, sg, sb = _clamp_srgb_luma(sr, sg, sb, min_srgb_luma=0.56, max_srgb_luma=0.86)
                else:
                    root_ao = _lerp(0.88, 1.02, _clamp01((v.co.z + 2.5) / 6.0))
                    sr = sr * tint[0] * root_ao
                    sg = sg * tint[1] * root_ao
                    sb = sb * tint[2] * root_ao
                    sr, sg, sb = _clamp_srgb_luma(sr, sg, sb, min_srgb_luma=0.56, max_srgb_luma=0.82)

                col_attr.data[li].color = (_srgb_to_lin(sr), _srgb_to_lin(sg), _srgb_to_lin(sb), 1.0)
    else:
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
            lift = _lerp(0.92, 1.07, h_t) if is_fol else _lerp(0.90, 1.02, _clamp01((v.co.z + 2.5) / 6.0))
            sr, sg, sb = _clamp_srgb_luma(
                sr * tint[0] * lift, sg * tint[1] * lift, sb * tint[2] * lift, 0.56, 0.86
            )
            col_attr.data[vi].color = (_srgb_to_lin(sr), _srgb_to_lin(sg), _srgb_to_lin(sb), 1.0)

    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    es = ob.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    es.use_edge_angle = True
    es.split_angle = math.radians(60.0)
    es.use_edge_sharp = False
    bpy.ops.object.modifier_apply(modifier="EdgeSplit")
    ob.data.validate(verbose=False)


# ---------------------------------------------------------------------------
# Closed Recessed Tropical Understory Thicket & Cascading Hillside Skirt
# ---------------------------------------------------------------------------


def _add_cascading_shrub_mound(
    bm: bmesh.types.BMesh,
    vert_tints: dict[int, tuple[float, float, float]],
    cx: float,
    cy: float,
    top_z: float,
    base_z: float,
    rx: float,
    ry: float,
    yaw_deg: float,
    phase: float,
    tint: tuple[float, float, float],
    n_az: int = 10,
    flare_at_base: float = 1.15,
) -> None:
    """Add one ruffled, sloped tropical undergrowth bush bolster with a buried embankment skirt."""
    yaw = math.radians(yaw_deg)
    cyaw, syaw = math.cos(yaw), math.sin(yaw)

    def _lob_scale(ang: float, ph: float) -> float:
        return (
            1.0
            + 0.16 * math.sin(3.0 * ang + ph)
            + 0.09 * math.cos(5.0 * ang - ph * 1.3)
            + 0.05 * math.sin(7.0 * ang + ph * 0.5)
        )

    def _w(lx: float, ly: float, wz: float) -> Vector:
        return Vector((cx + lx * cyaw - ly * syaw, cy + lx * syaw + ly * cyaw, wz))

    v_apex = bm.verts.new(_w(0.08 * rx * math.cos(phase), 0.08 * ry * math.sin(phase), top_z))
    vert_tints[id(v_apex)] = tint

    h_span = top_z - base_z
    # 5 clean profile stations: billowy ruffled canopy top -> natural hillside embankment slope
    stations = [
        (0.09, 0.48, 0.09),
        (0.28, 0.84, 0.15),
        (0.50, 1.00, 0.14),
        (0.76, 1.00 + (flare_at_base - 1.00) * 0.55, 0.06),
        (1.00, flare_at_base, 0.0),
    ]

    rings: list[list[bmesh.types.BMVert]] = []
    for ht, r_fac, w_amp in stations:
        z_nom = top_z - ht * h_span
        ring: list[bmesh.types.BMVert] = []
        for ai in range(n_az):
            ang = (2.0 * math.pi * ai) / n_az
            sc = _lob_scale(ang, phase) * r_fac
            dz = w_amp * h_span * (
                0.55 * math.sin(3.0 * ang + phase * 1.2) + 0.45 * math.cos(5.0 * ang - phase * 0.7)
            )
            wz = max(base_z, z_nom + dz) if ht < 0.99 else base_z
            v = bm.verts.new(_w(math.cos(ang) * rx * sc, math.sin(ang) * ry * sc, wz))
            vert_tints[id(v)] = tint
            ring.append(v)
        rings.append(ring)

    v_bot_c = bm.verts.new(Vector((cx, cy, base_z)))
    vert_tints[id(v_bot_c)] = tint

    r_first = rings[0]
    for ai in range(n_az):
        an = (ai + 1) % n_az
        f = bm.faces.new((v_apex, r_first[ai], r_first[an]))
        f.smooth = True

    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        for ai in range(n_az):
            an = (ai + 1) % n_az
            f = bm.faces.new((r0[ai], r1[ai], r1[an], r0[an]))
            f.smooth = True

    r_last = rings[-1]
    for ai in range(n_az):
        an = (ai + 1) % n_az
        f = bm.faces.new((v_bot_c, r_last[an], r_last[ai]))
        f.smooth = True


def _build_understory_canopy_bank(
    mat_cache: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Build a closed, recessed tropical understory thicket & sloped buried hillside skirt.

    Tucked slightly inside the 5-palmetto perimeter ring so feathery tropical fronds frame
    every side at eye level while the dense, shaded inner shrub bank seals 100% of lower
    trunk gaps against ground bleed at 125 m+ and anchors cleanly on 35–37 deg hillsides.
    """
    bm = bmesh.new()
    vert_tints: dict[int, tuple[float, float, float]] = {}

    # Layer 1: Inner deep-shade core closing the mid-lower trunk zone under the fig crowns
    inner_mounds = [
        (0.3, 0.2, 5.2, -4.0, 4.2, 3.7, 18.0, 0.5, (0.74, 0.89, 0.98), 1.18),
        (2.4, 0.8, 4.6, -4.4, 3.2, 2.9, 74.0, 1.8, (0.79, 0.93, 0.93), 1.16),
        (-3.0, 0.8, 4.3, -4.5, 3.3, 2.9, 152.0, 2.9, (0.73, 0.88, 1.01), 1.16),
        (-1.1, -2.4, 4.2, -4.4, 3.5, 2.9, 224.0, 4.1, (0.77, 0.91, 0.96), 1.16),
    ]
    for cx, cy, tz, bz, rx, ry, yaw, ph, tint, fl in inner_mounds:
        _add_cascading_shrub_mound(bm, vert_tints, cx, cy, tz, bz, rx, ry, yaw, ph, tint, n_az=10, flare_at_base=fl)

    # Layer 2: Recessed stepped outer undergrowth shelves (tucked cleanly behind the 5 palmettos)
    outer_terraces = [
        (4.2, -1.0, 2.5, -5.0, 2.6, 2.2, 28.0, 0.9, (0.84, 0.95, 0.91), 1.14),
        (1.3, -3.7, 2.2, -4.9, 2.6, 2.1, 118.0, 2.1, (0.86, 0.96, 0.90), 1.14),
        (-3.3, -3.1, 2.4, -5.0, 2.7, 2.2, 240.0, 3.4, (0.80, 0.92, 0.97), 1.14),
        (-4.9, -0.2, 2.4, -5.1, 2.5, 2.2, 170.0, 4.6, (0.77, 0.90, 0.99), 1.14),
        (-3.5, 2.9, 2.6, -4.9, 2.7, 2.2, 306.0, 5.4, (0.81, 0.93, 0.95), 1.14),
        (0.0, 3.5, 2.8, -4.8, 2.9, 2.2, 86.0, 1.3, (0.83, 0.95, 0.93), 1.14),
        (3.4, 2.8, 2.6, -5.0, 2.6, 2.2, 44.0, 3.9, (0.86, 0.96, 0.90), 1.14),
    ]
    for cx, cy, tz, bz, rx, ry, yaw, ph, tint, fl in outer_terraces:
        _add_cascading_shrub_mound(bm, vert_tints, cx, cy, tz, bz, rx, ry, yaw, ph, tint, n_az=10, flare_at_base=fl)

    # Layer 3: Deep hillside anchor embankment (buried below Z = +0.7 m down to -5.7 m)
    deep_steps = [
        (2.1, -0.3, 0.8, -5.6, 4.0, 3.4, 15.0, 1.1, (0.73, 0.88, 0.96), 1.12),
        (-2.2, 0.2, 0.7, -5.6, 4.0, 3.4, 195.0, 3.7, (0.72, 0.87, 0.98), 1.12),
    ]
    for cx, cy, tz, bz, rx, ry, yaw, ph, tint, fl in deep_steps:
        _add_cascading_shrub_mound(bm, vert_tints, cx, cy, tz, bz, rx, ry, yaw, ph, tint, n_az=10, flare_at_base=fl)

    bm.normal_update()
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.normal_update()

    uv_layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        for loop in f.loops:
            co = loop.vert.co
            ang = math.atan2(co.y, co.x)
            u = 0.5 + 0.36 * math.sin(ang) + co.x * 0.055
            v = 0.14 + (co.z + 6.0) * 0.065 + co.y * 0.045
            loop[uv_layer].uv = (u, v)

    me = bpy.data.meshes.new("_understory_bank")
    bm.to_mesh(me)

    idx_to_tint: dict[int, tuple[float, float, float]] = {}
    bm.verts.ensure_lookup_table()
    for vi, bv in enumerate(bm.verts):
        idx_to_tint[vi] = vert_tints.get(id(bv), (0.80, 0.92, 0.95))
    bm.free()

    fol_mat = get_canonical_material(mat_cache, "Foliage_Jungle")
    me.materials.append(fol_mat)

    for p in me.polygons:
        p.use_smooth = True
    me.update()

    col_attr = me.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    me.color_attributes.active_color = col_attr
    me.color_attributes.render_color_index = 0

    sun_dir = Vector((0.40, -0.35, 0.85)).normalized()
    for poly in me.polygons:
        for li in poly.loop_indices:
            vi = me.loops[li].vertex_index
            v = me.vertices[vi]
            tint = idx_to_tint[vi]
            h_t = _clamp01((v.co.z + 1.5) / 6.8)
            n_up = _clamp01(v.normal.z * 0.5 + 0.5)
            n_sun = _clamp01(v.normal.dot(sun_dir) * 0.5 + 0.5)

            # Deep humid understory shade (#24543D feel) below -> cool-emerald upper crown shoulder
            # so the bright sunlit palmetto fronds pop crisply in front of the dark shaded bank!
            shade = _lerp(0.56, 0.76, 0.48 * h_t + 0.34 * n_sun + 0.18 * n_up)
            sr = shade * tint[0] * _lerp(0.84, 1.05, 0.55 * h_t + 0.45 * n_sun)
            sg = shade * tint[1] * _lerp(0.96, 1.03, n_sun)
            sb = shade * tint[2] * _lerp(1.14, 0.89, 0.55 * h_t + 0.45 * n_sun)
            sr, sg, sb = _clamp_srgb_luma(sr, sg, sb, min_srgb_luma=0.56, max_srgb_luma=0.76)
            col_attr.data[li].color = (_srgb_to_lin(sr), _srgb_to_lin(sg), _srgb_to_lin(sb), 1.0)

    ob = bpy.data.objects.new("_part_understory_bank", me)
    bpy.context.collection.objects.link(ob)

    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    es = ob.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    es.use_edge_angle = True
    es.split_angle = math.radians(68.0)
    es.use_edge_sharp = False
    bpy.ops.object.modifier_apply(modifier="EdgeSplit")
    ob.data.validate(verbose=False)
    return ob


# ---------------------------------------------------------------------------
# Full Grove Assembly
# ---------------------------------------------------------------------------


def build_jungle_clump_b(
    mat_cache: dict[str, bpy.types.Material],
    max_slope_tan: float = 0.72,
    min_root_floor_z: float = -5.4,
) -> bpy.types.Object:
    """Compose `pp_jungle_clump_b` from palms, strangler figs, palmettos, and closed understory."""
    parts: list[bpy.types.Object] = []
    grove_z_min = 0.0
    grove_z_max = 18.6

    for idx, (asset_id, x, y, z_off, yaw_deg, scale, dec_ratio, fol_tint, bark_tint) in enumerate(
        JUNGLE_B_SPECS
    ):
        ob = _import_hero_mesh(asset_id, mat_cache)
        ob.name = f"_part_{ASSET_ID}_{idx}_{asset_id}"

        xf = (
            Matrix.Translation((x, y, z_off))
            @ Euler((0.0, 0.0, math.radians(yaw_deg)), "XYZ").to_matrix().to_4x4()
            @ Matrix.Diagonal((scale, scale, scale, 1.0))
        )
        ob.data.transform(xf)
        ob.data.update()

        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob

        weld = ob.modifiers.new("Weld", "WELD")
        weld.merge_threshold = 0.0005
        bpy.ops.object.modifier_apply(modifier="Weld")

        if 0.0 < dec_ratio < 1.0:
            dec = ob.modifiers.new("Decimate", "DECIMATE")
            dec.decimate_type = "COLLAPSE"
            dec.ratio = dec_ratio
            dec.use_collapse_triangulate = True
            dec.delimit = {"MATERIAL", "UV"}
            bpy.ops.object.modifier_apply(modifier="Decimate")

        ob.data.validate(verbose=False)

        _extend_buried_root_bottom(ob, max_slope_tan=max_slope_tan, min_root_floor_z=min_root_floor_z)
        _smooth_and_tint_tree(
            ob, fol_tint, bark_tint, grove_z_min=grove_z_min, grove_z_max=grove_z_max
        )
        parts.append(ob)

    understory = _build_understory_canopy_bank(mat_cache)
    parts.append(understory)

    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()

    grove = bpy.context.view_layer.objects.active
    grove.name = ASSET_ID
    grove.data.name = ASSET_ID
    grove.rotation_mode = "XYZ"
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
    norm_div = (
        65535.0
        if (normalized and ctype == 5123)
        else (255.0 if (normalized and ctype == 5121) else 1.0)
    )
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

    obj.rotation_mode = "XYZ"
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
            canonical_images.append(
                {
                    "name": tex_name,
                    "uri": f"../textures/{tex_name}",
                }
            )
            canonical_textures.append(
                {
                    "sampler": 0,
                    "source": img_idx,
                }
            )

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
        surfaces.append(
            {"material": doc["materials"][prim["material"]]["name"], "triangles": tris}
        )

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
            lum_lin = _luma_bt709(c[0], c[1], c[2])
            lum_srgb = _luma_bt709(_lin_to_srgb(c[0]), _lin_to_srgb(c[1]), _lin_to_srgb(c[2]))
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
        "color0_linear_luma": [
            round(c0_lin_min, 3),
            round(c0_lin_sum / max(1, c0_cnt), 3),
            round(c0_lin_max, 3),
        ],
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
# Previews: Contact Sheet, 360 Turntable, and 125–340 m Distant Hillside Check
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
) -> tuple[str, str, str]:
    """Render contact sheet, 4-angle eye-level turntable, and distant hillside read check."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    clump.hide_render = True

    hero_palm = _import_hero_mesh("pp_jungle_2", mat_cache)
    hero_palm.name = "_ref_pp_jungle_2"
    hero_palm.hide_render = True
    hero_fig = _import_hero_mesh("pp_jungle_3", mat_cache)
    hero_fig.name = "_ref_pp_jungle_3"
    hero_fig.hide_render = True
    hero_palmetto = _import_hero_mesh("pp_jungle_4", mat_cache)
    hero_palmetto.name = "_ref_pp_jungle_4"
    hero_palmetto.hide_render = True

    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("JungleClumpBWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.56, 0.78, 0.75, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.2
    sun.data.color = (1.0, 0.95, 0.84)
    sun.rotation_euler = (math.radians(46.0), math.radians(10.0), math.radians(-38.0))

    ground_mat = _make_flat_mat("_prev_jungle_floor", (0.20, 0.34, 0.18, 1.0))
    laterite_mat = _make_flat_mat("_prev_laterite_check", (0.45, 0.30, 0.19, 1.0))

    pw, ph = 960, 540
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_jcb_{i}.png") for i in range(4)]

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
        d.rotation_mode = "XYZ"
        d.location = loc
        d.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        d.scale = (scale, scale, scale)
        d.hide_render = False
        bpy.context.collection.objects.link(d)

    # Panel 0 (TL): Eye-level hero 3/4 view of pp_jungle_clump_b
    clear_stage()
    bpy.ops.mesh.primitive_plane_add(size=320.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_stage_ground"
    g.data.materials.append(ground_mat)
    place_copy(clump, "tl", (0.0, 0.0, 0.0), 0.0)
    _render_panel(scene, Vector((0.0, -50.0, 7.8)), Vector((0.0, 0.0, 7.6)), 42.0, pw, ph, tmp[0])

    # Panel 1 (TR): Elevated 3/4 views at 110 deg & 235 deg (true XYZ yaw!)
    clear_stage()
    bpy.ops.mesh.primitive_plane_add(size=320.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_stage_ground"
    g.data.materials.append(ground_mat)
    place_copy(clump, "tr_a", (-16.0, 0.0, 0.0), 110.0)
    place_copy(clump, "tr_b", (16.0, 0.0, 0.0), 235.0)
    _render_panel(scene, Vector((6.0, -80.0, 38.0)), Vector((0.0, 0.0, 6.8)), 40.0, pw, ph, tmp[1])

    # Panel 2 (BL): 35-deg steep hillside embed test (0 deg & 180 deg) on warm contrasting slope
    clear_stage()
    slope_ang = math.radians(35.0)
    tan_s = math.tan(slope_ang)
    bpy.ops.mesh.primitive_plane_add(size=260.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_stage_slope"
    g.rotation_euler = (0.0, slope_ang, 0.0)
    g.data.materials.append(laterite_mat)
    place_copy(clump, "bl_0", (-15.5, 0.0, 15.5 * tan_s), 0.0)
    place_copy(clump, "bl_180", (15.5, 0.0, -15.5 * tan_s), 180.0)
    _render_panel(scene, Vector((4.0, -100.0, 10.5)), Vector((0.0, 0.0, 7.0)), 38.0, pw, ph, tmp[2])

    # Panel 3 (BR): Side-by-side cohesion check next to single heroes pp_jungle_2, _3, _4
    clear_stage()
    bpy.ops.mesh.primitive_plane_add(size=320.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_stage_ground"
    g.data.materials.append(ground_mat)
    place_copy(hero_fig, "br_fig", (-23.5, -2.0, 0.0), 20.0)
    place_copy(clump, "br_clump", (0.0, 1.5, 0.0), 12.0)
    place_copy(hero_palm, "br_palm", (21.0, -2.0, 0.0), -25.0)
    place_copy(hero_palmetto, "br_palmetto", (27.5, -4.5, 0.0), 10.0)
    _render_panel(scene, Vector((1.5, -82.0, 8.8)), Vector((1.5, 0.0, 7.5)), 40.0, pw, ph, tmp[3])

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

    sheet_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    sheet = bpy.data.images.new(f"{ASSET_ID}_sheet", ow, oh, alpha=False)
    sheet.pixels.foreach_set(out.ravel())
    sheet.file_format = "PNG"
    sheet.filepath_raw = sheet_path
    sheet.save()
    bpy.data.images.remove(sheet)
    print(f"wrote {sheet_path} ({ow}x{oh})")

    # 4-angle eye-level turntable on high-contrast laterite floor (true 0, 90, 180, 270 deg yaw!)
    clear_stage()
    bpy.ops.mesh.primitive_plane_add(size=420.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_stage_ground"
    g.data.materials.append(laterite_mat)
    for idx, yaw in enumerate((0.0, 90.0, 180.0, 270.0)):
        place_copy(clump, f"tt_{idx}", (-43.5 + idx * 29.0, 0.0, 0.0), yaw)
    tt_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_turntable.png")
    _render_panel(
        scene,
        Vector((0.0, -120.0, 7.6)),
        Vector((0.0, 0.0, 7.4)),
        40.0,
        1920,
        540,
        tt_path,
        samples=20,
    )
    print(f"wrote {tt_path} (1920x540)")

    # Distant 180–340 m rainforest slope with true varied yaw/scale (checking organic non-repeating canopy!)
    clear_stage()
    ridge_ang = math.radians(20.0)
    tan_r = math.tan(ridge_ang)
    bpy.ops.mesh.primitive_plane_add(size=640.0, location=(0.0, 40.0, 18.0))
    ridge = bpy.context.active_object
    ridge.name = "_stage_ridge"
    ridge.rotation_euler = (ridge_ang, 0.0, 0.0)
    ridge.data.materials.append(ground_mat)

    placements = [
        # Front slope band (varied yaw & scale)
        (-74.0, -24.0, 14.0, 1.18),
        (-50.0, -28.0, 132.0, 1.08),
        (-25.0, -20.0, 246.0, 1.26),
        (0.0, -26.0, 72.0, 1.15),
        (24.0, -18.0, 198.0, 1.32),
        (49.0, -24.0, 315.0, 1.12),
        (73.0, -18.0, 96.0, 1.24),
        # Mid slope band
        (-66.0, 4.0, 212.0, 1.34),
        (-40.0, 0.0, 332.0, 1.22),
        (-13.0, 6.0, 88.0, 1.38),
        (14.0, 2.0, 174.0, 1.24),
        (40.0, 8.0, 286.0, 1.36),
        (66.0, 4.0, 42.0, 1.20),
        # Upper ridge band
        (-54.0, 34.0, 148.0, 1.38),
        (-26.0, 36.0, 268.0, 1.30),
        (4.0, 38.0, 26.0, 1.44),
        (32.0, 34.0, 122.0, 1.28),
        (60.0, 32.0, 230.0, 1.36),
    ]
    for pi, (px, py, pyaw, pscale) in enumerate(placements):
        pz = 18.0 + (py - 40.0) * tan_r
        place_copy(clump, f"dist_{pi}", (px, py, pz), pyaw, pscale)

    dist_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_distant.png")
    _render_panel(
        scene,
        Vector((0.0, -295.0, 18.0)),
        Vector((0.0, 10.0, 18.0)),
        48.0,
        1280,
        720,
        dist_path,
        samples=24,
    )
    print(f"wrote {dist_path} (1280x720)")

    clear_stage()
    bpy.data.objects.remove(hero_palm, do_unlink=True)
    bpy.data.objects.remove(hero_fig, do_unlink=True)
    bpy.data.objects.remove(hero_palmetto, do_unlink=True)
    bpy.data.objects.remove(sun, do_unlink=True)
    clump.hide_render = False
    return sheet_path, tt_path, dist_path


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def main() -> int:
    do_export = "--preview-only" not in sys.argv
    clear_scene()

    mat_cache: dict[str, bpy.types.Material] = {}
    clump_b = build_jungle_clump_b(mat_cache, max_slope_tan=0.72, min_root_floor_z=-5.4)

    if do_export:
        print(f"Exporting {ASSET_ID}...")
        stats = export_and_verify(clump_b)
        stats_path = os.path.join(ROOT, "target", f"{ASSET_ID}_stats.json")
        os.makedirs(os.path.dirname(stats_path), exist_ok=True)
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump(stats, f, indent=2)
            f.write("\n")
        print(f"wrote {stats_path}")

    render_previews(clump_b, mat_cache)
    print("PP_JUNGLE_CLUMP_B_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
