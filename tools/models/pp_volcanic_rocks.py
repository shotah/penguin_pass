# SPDX-License-Identifier: CC0-1.0
"""Procedural volcanic rock family for volcanic & Crater Bore themes.

Exports five smooth-shaded, selectively creased CC0 volcanic rock glTFs to
`godot/assets/penguin-pass/models/` reusing the shared `../textures/rock_basalt.png`
material texture (zero duplicate per-asset PNGs):

1. `pp_cinder_block_a`: Angular multi-lobe dark volcanic scoria/ash boulder
   (+1.75 m above ground, buried bedrock skirt to -1.60 m).
2. `pp_cinder_block_b`: Layered oxidized-scoria lava-crust boulder with
   overhanging shelf (+1.55 m above ground, buried skirt to -1.60 m).
3. `pp_basalt_column_a`: Heroic 7-prism stepped hexagonal columnar-basalt
   organ-pipe cluster (+4.60 m crown, buried bedrock skirt to -1.80 m).
4. `pp_basalt_column_b`: Sweeping 9-prism fractured hexagonal basalt colonnade
   outcrop (+3.85 m crown, buried bedrock skirt to -1.80 m).
5. `pp_crater_rim_rock`: Monumental cleaved volcanic crater-rim basalt buttress
   (+11.40 m crest, buried bedrock skirt to -5.50 m) for crater walls, cones,
   and volcanic cliff faces.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_volcanic_rocks.py"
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
from mathutils import Euler, Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

TEX_NAME = "rock_basalt.png"
TEX_PATH = os.path.join(TEX_DIR, TEX_NAME)


def clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else (hi if x > hi else x)


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0) if abs(e1 - e0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for mesh in list(bpy.data.meshes):
        bpy.data.meshes.remove(mesh)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)
    for img in list(bpy.data.images):
        bpy.data.images.remove(img)


def make_basalt_material(name: str = "Rock_Volcanic_Basalt") -> bpy.types.Material:
    if not os.path.isfile(TEX_PATH):
        raise RuntimeError(f"Missing shared texture {TEX_PATH}")
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.84
    bsdf.inputs["Metallic"].default_value = 0.0

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(TEX_PATH, check_existing=True)

    vcol = nt.nodes.new("ShaderNodeVertexColor")
    vcol.layer_name = "Col"

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0

    nt.links.new(tex.outputs["Color"], mix.inputs[6])
    nt.links.new(vcol.outputs["Color"], mix.inputs[7])
    nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _carve_lobe(
    center: Vector,
    radii: Vector,
    planes: list[tuple[Vector, float]],
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bevel_w: float = 0.05,
) -> bmesh.types.BMesh:
    """Carve one convex rock lobe via deterministic half-space bisect planes."""
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    for v in bm.verts:
        v.co.x *= radii.x
        v.co.y *= radii.y
        v.co.z *= radii.z

    for n_raw, frac in planes:
        n = n_raw.normalized()
        max_proj = max(v.co.dot(n) for v in bm.verts)
        min_proj = min(v.co.dot(n) for v in bm.verts)
        cut_d = min_proj + (max_proj - min_proj) * frac
        geom = list(bm.verts) + list(bm.edges) + list(bm.faces)
        res = bmesh.ops.bisect_plane(
            bm,
            geom=geom,
            plane_co=n * cut_d,
            plane_no=n,
            clear_outer=True,
            clear_inner=False,
        )
        cut_edges = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        if cut_edges:
            bmesh.ops.contextual_create(bm, geom=cut_edges)

    if bevel_w > 0.0:
        sharp = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > math.radians(34.0)]
        if sharp:
            bmesh.ops.bevel(
                bm,
                geom=sharp,
                offset=bevel_w,
                offset_type="OFFSET",
                segments=1,
                profile=0.5,
                affect="EDGES",
                clamp_overlap=True,
            )

    rot = Euler([math.radians(a) for a in rot_deg], "XYZ").to_matrix().to_4x4()
    xform = Matrix.Translation(center) @ rot
    bmesh.ops.transform(bm, matrix=xform, verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def _append_bm(dst: bmesh.types.BMesh, src: bmesh.types.BMesh) -> None:
    vmap = [dst.verts.new(v.co) for v in src.verts]
    dst.verts.ensure_lookup_table()
    for f in src.faces:
        try:
            dst.faces.new([vmap[v.index] for v in f.verts])
        except ValueError:
            pass
    src.free()


def _slice_bottom_and_skirt(bm: bmesh.types.BMesh, skirt_depth: float, flare: float) -> None:
    """Slice cleanly at Z=0, then extrude a flared buried bedrock skirt down to -skirt_depth."""
    geom = list(bm.verts) + list(bm.edges) + list(bm.faces)
    res = bmesh.ops.bisect_plane(
        bm,
        geom=geom,
        plane_co=Vector((0.0, 0.0, 0.0)),
        plane_no=Vector((0.0, 0.0, -1.0)),
        clear_outer=True,
        clear_inner=False,
    )
    cut_edges = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
    if cut_edges:
        # Extrude each closed boundary loop downward with slight outward flare and cap bottom.
        ret = bmesh.ops.extrude_edge_only(bm, edges=cut_edges)
        new_verts = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMVert)]
        new_edges = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMEdge)]
        for v in new_verts:
            v.co.x *= flare
            v.co.y *= flare
            v.co.z = -skirt_depth
        if new_edges:
            bmesh.ops.contextual_create(bm, geom=new_edges)

    # Also pull any stray vertices below 0 that belonged to fully-submerged lobes cleanly.
    for v in bm.verts:
        if v.co.z < -skirt_depth:
            v.co.z = -skirt_depth
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)


def _create_hex_prism(
    cx: float,
    cy: float,
    radius: float,
    z_bot: float,
    z_top: float,
    tilt_deg: tuple[float, float] = (0.0, 0.0),
    yaw_deg: float = 0.0,
    top_slope: tuple[float, float] = (0.0, 0.0),
    bevel_w: float = 0.055,
) -> bmesh.types.BMesh:
    """Build one jointed, chamfered hexagonal basalt prism with cleaved crown and solid bottom."""
    bm = bmesh.new()
    yaw = math.radians(yaw_deg)
    tx, ty = math.radians(tilt_deg[0]), math.radians(tilt_deg[1])
    h = z_top - z_bot

    # Multi-jointed vertical profile (buried base -> ground flare -> mid cooling joint -> crown bevel)
    z_levels = [z_bot, 0.0, z_top * 0.48, z_top * 0.88, z_top]
    rad_scales = [1.10, 1.02, 0.97, 0.95, 0.89]
    rings: list[list[bmesh.types.BMVert]] = []
    for lvl_i, (zl, rs) in enumerate(zip(z_levels, rad_scales)):
        t_h = clamp((zl - z_bot) / max(h, 1e-4), 0.0, 1.0)
        dx_t = math.sin(tx) * (zl - z_bot)
        dy_t = math.sin(ty) * (zl - z_bot)
        # Subtle horizontal cooling-joint pinch at mid-height
        joint_pinch = 0.955 if lvl_i == 2 else 1.0
        ring = []
        for i in range(6):
            ang = yaw + i * (math.tau / 6.0)
            r_j = radius * rs * joint_pinch * (1.0 + 0.06 * math.sin(i * 2.1 + cx * 3.7 + cy * 2.9 + lvl_i * 0.35))
            lx = math.cos(ang) * r_j
            ly = math.sin(ang) * r_j
            slope_dz = (lx * top_slope[0] + ly * top_slope[1]) * smoothstep(0.55, 1.0, t_h)
            ring.append(bm.verts.new((cx + lx + dx_t, cy + ly + dy_t, zl + slope_dz)))
        rings.append(ring)

    for lvl_i in range(len(rings) - 1):
        r0, r1 = rings[lvl_i], rings[lvl_i + 1]
        for i in range(6):
            j = (i + 1) % 6
            bm.faces.new((r0[i], r0[j], r1[j], r1[i]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])

    if bevel_w > 0.0:
        sharp = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > math.radians(32.0)]
        if sharp:
            bmesh.ops.bevel(
                bm,
                geom=sharp,
                offset=bevel_w,
                offset_type="OFFSET",
                segments=1,
                profile=0.5,
                affect="EDGES",
                clamp_overlap=True,
            )
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def _finalize_rock_mesh(
    name: str,
    bm: bmesh.types.BMesh,
    mat: bpy.types.Material,
    z_top_target: float,
    skirt_depth: float,
    warm_scoria: float = 0.0,
    uv_scale: float = 0.24,
    sharp_deg: float = 40.0,
) -> bpy.types.Object:
    """Scale Z above 0 cleanly, apply smooth shading + selective sharp creases, UVs, and COLOR_0."""
    # Scale above-ground height cleanly without altering buried skirt depth
    max_z = max(v.co.z for v in bm.verts)
    if max_z > 1e-4 and abs(max_z - z_top_target) > 0.02:
        sz = z_top_target / max_z
        for v in bm.verts:
            if v.co.z > 0.0:
                v.co.z *= sz

    # Continuous position-based UVs (zero face-boundary cracks)
    uv_layer = bm.loops.layers.uv.verify()
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_xy = max(max_x - min_x, max_y - min_y, 1.0)
    cx = 0.5 * (min_x + max_x)
    cy = 0.5 * (min_y + max_y)

    for f in bm.faces:
        f.smooth = True
        for loop in f.loops:
            p = loop.vert.co
            u = 0.14 + 0.72 * (((p.x - cx) * 0.72 + (p.y - cy) * 0.69) / span_xy + 0.5)
            u = clamp(u, 0.08, 0.92)
            v = p.z * uv_scale + 0.5
            loop[uv_layer].uv = (u, v)

    # Mark intentional rock arêtes / hexagonal column edges sharp before EDGE_SPLIT
    sharp_rad = math.radians(sharp_deg)
    for e in bm.edges:
        if len(e.link_faces) == 2:
            e.smooth = e.calc_face_angle(0.0) < sharp_rad
        else:
            e.smooth = False

    # Paint smooth continuous vertex COLOR_0 (sRGB >= 0.58 -> linear >= 0.29)
    col_layer = bm.loops.layers.color.new("Col")
    bm.verts.ensure_lookup_table()
    bm.normal_update()
    for f in bm.faces:
        for loop in f.loops:
            v = loop.vert
            p = v.co
            n = v.normal
            h_t = smoothstep(-skirt_depth * 0.55, z_top_target * 0.95, p.z)
            sun_t = smoothstep(-0.35, 0.85, n.z * 0.75 + n.x * 0.35 + n.y * 0.20)
            ridge_t = smoothstep(0.35, 0.90, h_t) * smoothstep(0.25, 0.85, n.z)
            # Dark volcanic charcoal-slate at base -> warm scoria/ash highlights on sunlit crowns
            base_srgb = 0.60 + 0.24 * h_t + 0.10 * sun_t + 0.04 * ridge_t
            r = clamp(base_srgb * (1.0 + 0.10 * warm_scoria), 0.59, 0.94)
            g = clamp(base_srgb * (1.0 - 0.02 * warm_scoria), 0.58, 0.92)
            b = clamp(base_srgb * (1.0 - 0.08 * warm_scoria + 0.03 * (1.0 - h_t)), 0.58, 0.92)
            loop[col_layer] = (r, g, b, 1.0)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    if len(mesh.color_attributes) > 0:
        mesh.color_attributes.active_color_index = 0
        mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)

    # Apply EDGE_SPLIT strictly on marked sharp rock creases
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    mod = obj.modifiers.new("SharpCreases", "EDGE_SPLIT")
    mod.use_edge_angle = False
    mod.use_edge_sharp = True
    bpy.ops.object.modifier_apply(modifier=mod.name)
    obj.select_set(False)
    return obj


def build_cinder_block_a(mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    lobe1 = _carve_lobe(
        Vector((0.0, 0.0, 0.55)),
        Vector((1.45, 1.18, 1.35)),
        [
            (Vector((0.45, 0.20, 0.85)), 0.82),
            (Vector((-0.65, -0.35, 0.65)), 0.84),
            (Vector((0.25, -0.80, 0.52)), 0.85),
            (Vector((-0.30, 0.82, 0.48)), 0.84),
            (Vector((0.85, -0.15, 0.35)), 0.83),
            (Vector((-0.78, 0.35, 0.25)), 0.86),
        ],
        bevel_w=0.04,
    )
    lobe2 = _carve_lobe(
        Vector((0.88, -0.35, 0.22)),
        Vector((0.86, 0.78, 0.92)),
        [
            (Vector((0.35, -0.40, 0.85)), 0.80),
            (Vector((0.85, 0.30, 0.40)), 0.84),
            (Vector((-0.40, -0.75, 0.50)), 0.86),
        ],
        rot_deg=(6.0, -8.0, 24.0),
        bevel_w=0.035,
    )
    _append_bm(bm, lobe1)
    _append_bm(bm, lobe2)
    _slice_bottom_and_skirt(bm, skirt_depth=1.60, flare=1.10)
    return _finalize_rock_mesh(
        "pp_cinder_block_a", bm, mat, z_top_target=1.78, skirt_depth=1.60, warm_scoria=0.35
    )


def build_cinder_block_b(mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    lobe1 = _carve_lobe(
        Vector((-0.18, 0.05, 0.48)),
        Vector((1.72, 1.32, 1.18)),
        [
            (Vector((0.10, -0.25, 0.96)), 0.80),
            (Vector((-0.75, 0.30, 0.58)), 0.84),
            (Vector((0.70, 0.45, 0.55)), 0.82),
            (Vector((0.15, 0.88, 0.44)), 0.85),
            (Vector((-0.35, -0.82, 0.45)), 0.83),
        ],
        bevel_w=0.045,
    )
    lobe2 = _carve_lobe(
        Vector((0.92, 0.42, 0.56)),
        Vector((0.96, 0.82, 0.78)),
        [
            (Vector((0.25, 0.15, 0.95)), 0.78),
            (Vector((0.85, -0.35, 0.38)), 0.84),
            (Vector((-0.30, 0.80, 0.52)), 0.85),
        ],
        rot_deg=(-5.0, 9.0, -18.0),
        bevel_w=0.035,
    )
    lobe3 = _carve_lobe(
        Vector((-1.05, -0.45, 0.18)),
        Vector((0.78, 0.70, 0.65)),
        [
            (Vector((-0.45, -0.30, 0.84)), 0.80),
            (Vector((-0.85, 0.25, 0.45)), 0.85),
        ],
        rot_deg=(4.0, -6.0, 32.0),
        bevel_w=0.03,
    )
    _append_bm(bm, lobe1)
    _append_bm(bm, lobe2)
    _append_bm(bm, lobe3)
    _slice_bottom_and_skirt(bm, skirt_depth=1.60, flare=1.10)
    return _finalize_rock_mesh(
        "pp_cinder_block_b", bm, mat, z_top_target=1.56, skirt_depth=1.60, warm_scoria=0.85
    )


def build_basalt_column_a(mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    # 7 tightly packed heroic stepped hexagonal basalt organ-pipes
    specs = [
        # (cx, cy, r, z_top, tilt_deg, yaw_deg, top_slope)
        (0.00, 0.00, 0.64, 4.60, (2.2, -1.5), 10.0, (0.14, -0.08)),
        (0.95, 0.32, 0.56, 3.72, (4.0, 1.2), 14.0, (0.18, 0.06)),
        (-0.92, 0.38, 0.58, 3.35, (-3.5, 2.0), 8.0, (-0.15, 0.10)),
        (0.52, -0.88, 0.54, 2.80, (2.5, -4.2), 12.0, (0.10, -0.18)),
        (-0.56, -0.86, 0.52, 2.30, (-3.0, -3.5), 16.0, (-0.12, -0.14)),
        (0.06, 0.98, 0.50, 2.55, (0.8, 4.2), 6.0, (0.04, 0.20)),
        (1.42, -0.52, 0.46, 1.65, (5.5, -3.0), 18.0, (0.22, -0.12)),
    ]
    for cx, cy, r, z_top, tilt, yaw, slope in specs:
        prism = _create_hex_prism(cx, cy, r, -1.80, z_top, tilt, yaw, slope, bevel_w=0.042)
        _append_bm(bm, prism)
    return _finalize_rock_mesh(
        "pp_basalt_column_a",
        bm,
        mat,
        z_top_target=4.60,
        skirt_depth=1.80,
        warm_scoria=0.15,
        uv_scale=0.18,
        sharp_deg=36.0,
    )


def build_basalt_column_b(mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    # 9 sweeping stepped hexagonal colonnade prisms in an asymmetric ridge arc
    specs = [
        (-0.20, 0.10, 0.58, 3.85, (-1.8, 1.2), 22.0, (-0.12, 0.08)),
        (0.72, 0.26, 0.54, 3.25, (2.6, 1.8), 26.0, (0.16, 0.08)),
        (-1.08, -0.12, 0.55, 2.95, (-4.2, -1.0), 20.0, (-0.18, -0.05)),
        (1.48, -0.22, 0.50, 2.38, (5.0, -1.5), 28.0, (0.22, -0.08)),
        (-1.76, -0.52, 0.48, 1.85, (-6.2, -2.5), 18.0, (-0.24, -0.10)),
        (0.24, -0.78, 0.52, 2.45, (1.5, -4.5), 24.0, (0.08, -0.20)),
        (-0.66, -0.88, 0.49, 1.95, (-3.0, -4.8), 22.0, (-0.14, -0.20)),
        (0.32, 1.02, 0.48, 2.15, (1.6, 4.8), 25.0, (0.06, 0.20)),
        (1.12, 0.92, 0.44, 1.48, (4.5, 4.2), 30.0, (0.18, 0.18)),
    ]
    for cx, cy, r, z_top, tilt, yaw, slope in specs:
        prism = _create_hex_prism(cx, cy, r, -1.80, z_top, tilt, yaw, slope, bevel_w=0.04)
        _append_bm(bm, prism)
    return _finalize_rock_mesh(
        "pp_basalt_column_b",
        bm,
        mat,
        z_top_target=3.85,
        skirt_depth=1.80,
        warm_scoria=0.45,
        uv_scale=0.18,
        sharp_deg=36.0,
    )


def build_crater_rim_rock(mat: bpy.types.Material) -> bpy.types.Object:
    """Monumental cleaved volcanic crater-rim basalt buttress (+11.4 m crest, -5.5 m skirt)."""
    bm = bmesh.new()
    # Core towering fractured basalt spire
    core = _carve_lobe(
        Vector((0.0, 0.2, 4.6)),
        Vector((3.8, 2.9, 6.8)),
        [
            (Vector((0.25, -0.42, 0.87)), 0.84),
            (Vector((-0.68, -0.35, 0.64)), 0.83),
            (Vector((0.72, 0.25, 0.65)), 0.82),
            (Vector((-0.20, 0.88, 0.43)), 0.85),
            (Vector((0.15, -0.92, 0.36)), 0.82),
            (Vector((0.88, -0.25, 0.40)), 0.84),
            (Vector((-0.85, 0.28, 0.44)), 0.86),
        ],
        bevel_w=0.14,
    )
    # Left cleaved rim shoulder
    shoulder_l = _carve_lobe(
        Vector((-3.4, -0.4, 2.8)),
        Vector((2.7, 2.3, 4.6)),
        [
            (Vector((-0.35, -0.30, 0.88)), 0.82),
            (Vector((-0.82, 0.25, 0.51)), 0.84),
            (Vector((0.30, -0.88, 0.36)), 0.83),
            (Vector((-0.20, 0.85, 0.48)), 0.85),
        ],
        rot_deg=(4.0, -7.0, 12.0),
        bevel_w=0.12,
    )
    # Right stepped scoria rib
    shoulder_r = _carve_lobe(
        Vector((3.2, 0.5, 3.2)),
        Vector((2.6, 2.4, 5.2)),
        [
            (Vector((0.40, -0.22, 0.89)), 0.81),
            (Vector((0.86, 0.28, 0.42)), 0.84),
            (Vector((0.18, -0.90, 0.40)), 0.82),
            (Vector((-0.15, 0.86, 0.48)), 0.85),
        ],
        rot_deg=(-3.0, 8.0, -16.0),
        bevel_w=0.12,
    )
    # Front talus apron buttress
    talus_f = _carve_lobe(
        Vector((0.4, -2.1, 1.1)),
        Vector((3.4, 1.9, 2.6)),
        [
            (Vector((0.08, -0.58, 0.81)), 0.78),
            (Vector((0.78, -0.40, 0.48)), 0.84),
            (Vector((-0.78, -0.35, 0.52)), 0.84),
        ],
        rot_deg=(6.0, 2.0, 4.0),
        bevel_w=0.10,
    )
    for lobe in (core, shoulder_l, shoulder_r, talus_f):
        _append_bm(bm, lobe)
    _slice_bottom_and_skirt(bm, skirt_depth=5.50, flare=1.12)
    return _finalize_rock_mesh(
        "pp_crater_rim_rock",
        bm,
        mat,
        z_top_target=11.40,
        skirt_depth=5.50,
        warm_scoria=0.55,
        uv_scale=0.10,
        sharp_deg=38.0,
    )


def _read_accessor(doc: dict, blob: bytes, acc_idx: int) -> np.ndarray:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    offset = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    count = acc["count"]
    comp_map = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
    ncomp_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    dtype = comp_map[acc["componentType"]]
    ncomp = ncomp_map[acc["type"]]
    itemsize = np.dtype(dtype).itemsize
    stride = bv.get("byteStride", ncomp * itemsize)
    if stride == ncomp * itemsize:
        arr = np.frombuffer(blob, dtype=dtype, count=count * ncomp, offset=offset).reshape(count, ncomp)
    else:
        arr = np.zeros((count, ncomp), dtype=dtype)
        for i in range(count):
            row_off = offset + i * stride
            arr[i] = np.frombuffer(blob, dtype=dtype, count=ncomp, offset=row_off)
    if acc.get("normalized", False) and np.issubdtype(dtype, np.integer):
        arr = arr.astype(np.float32) / float(np.iinfo(dtype).max)
    return arr if ncomp > 1 else arr[:, 0]


def _check_closed_shells(pos: np.ndarray, idx: np.ndarray) -> tuple[int, int]:
    """Return (closed_shell_count, inverted_shell_count) using quantized vertex welding."""
    qpos = np.round(pos * 1000.0).astype(np.int64)
    uniq, inv = np.unique(qpos, axis=0, return_inverse=True)
    w_idx = inv[idx]

    adj: dict[int, list[int]] = {}
    for ti, (a, b, c) in enumerate(w_idx):
        for v in (int(a), int(b), int(c)):
            adj.setdefault(v, []).append(ti)

    visited = np.zeros(len(w_idx), dtype=bool)
    closed = 0
    inverted = 0
    for start in range(len(w_idx)):
        if visited[start]:
            continue
        stack = [start]
        visited[start] = True
        comp = []
        while stack:
            t = stack.pop()
            comp.append(t)
            for v in w_idx[t]:
                for nb in adj[int(v)]:
                    if not visited[nb]:
                        visited[nb] = True
                        stack.append(nb)
        # Check if closed (every undirected edge shared by >= 2 tris)
        edge_counts: dict[tuple[int, int], int] = {}
        for t in comp:
            a, b, c = int(w_idx[t, 0]), int(w_idx[t, 1]), int(w_idx[t, 2])
            for u, v in ((a, b), (b, c), (c, a)):
                key = (u, v) if u < v else (v, u)
                edge_counts[key] = edge_counts.get(key, 0) + 1
        if all(cnt >= 2 for cnt in edge_counts.values()):
            closed += 1
            v0 = pos[idx[comp, 0]]
            v1 = pos[idx[comp, 1]]
            v2 = pos[idx[comp, 2]]
            vol6 = float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))))
            if vol6 < 0.0:
                inverted += 1
    return closed, inverted


def export_and_verify(obj: bpy.types.Object, expected_skirt: float, expected_top: float) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{obj.name}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    bpy.ops.export_scene.gltf(
        filepath=path,
        export_format="GLTF_SEPARATE",
        export_texture_dir="../textures",
        export_keep_originals=True,
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
        export_materials="EXPORT",
    )

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    uri = f"../textures/{TEX_NAME}"
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
    doc["images"] = [{"name": TEX_NAME, "uri": uri}]
    if doc.get("textures"):
        doc["textures"] = [{**doc["textures"][0], "source": 0}]

    for mat in doc.get("materials", []):
        mat["name"] = "Rock_Volcanic_Basalt"
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.84

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    prim = doc["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]
    if "COLOR_0" not in attrs or "COLOR_1" in attrs:
        raise RuntimeError(f"{obj.name}: bad vertex color slots {list(attrs.keys())}")

    pos = _read_accessor(doc, blob, attrs["POSITION"])
    nrm = _read_accessor(doc, blob, attrs["NORMAL"])
    col = _read_accessor(doc, blob, attrs["COLOR_0"])[:, :3]
    idx = _read_accessor(doc, blob, prim["indices"]).astype(np.int32).reshape(-1, 3)

    tris = int(idx.shape[0])
    c0_min, c0_max = float(col.min()), float(col.max())
    shells, inverted = _check_closed_shells(pos, idx)
    if inverted != 0:
        raise RuntimeError(f"{obj.name}: {inverted} inverted closed shells")
    if c0_min < 0.27:
        raise RuntimeError(f"{obj.name}: linear COLOR_0 min {c0_min:.3f} < 0.27")

    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)
    size = maxs - mins
    max_r = float(np.max(np.hypot(pos[:, 0], pos[:, 2])))

    if abs(float(mins[1]) - (-expected_skirt)) > 0.03:
        raise RuntimeError(f"{obj.name}: min_y={mins[1]:.3f} != -{expected_skirt:.2f}")
    if abs(float(maxs[1]) - expected_top) > 0.15:
        raise RuntimeError(f"{obj.name}: max_y={maxs[1]:.3f} != {expected_top:.2f}")

    return {
        "id": obj.name,
        "triangles": tris,
        "height_m": round(float(size[1]), 3),
        "above_ground_m": round(float(maxs[1]), 3),
        "buried_depth_m": round(float(-mins[1]), 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(float(v), 3) for v in mins],
        "aabb_size_m": [round(float(v), 3) for v in size],
        "c0_linear": [round(c0_min, 3), round(c0_max, 3)],
        "shells": shells,
        "inverted_shells": inverted,
        "texture": uri,
    }


def render_preview(objs: list[bpy.types.Object], out_path: str) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    # Place side-by-side on Z=0 studio floor
    x_cursor = 0.0
    placed = []
    for ob in objs:
        ob.hide_render = False
        bpy.context.view_layer.update()
        xs = [v.co.x for v in ob.data.vertices]
        w = max(xs) - min(xs)
        ob.location = (x_cursor + w * 0.5, 0.0, 0.0)
        ob.rotation_euler = (0.0, 0.0, math.radians(-18.0))
        x_cursor += w + 2.2
        placed.append(ob)

    bpy.context.view_layer.update()
    mn = Vector((math.inf, math.inf, 0.0))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for ob in placed:
        for v in ob.data.vertices:
            w = ob.matrix_world @ v.co
            mn.x, mn.y = min(mn.x, w.x), min(mn.y, w.y)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)

    # Studio volcanic ash floor plane at Z=0
    bpy.ops.mesh.primitive_plane_add(size=80.0, location=((mn.x + mx.x) * 0.5, 0.0, 0.0))
    floor = bpy.context.active_object
    fmat = bpy.data.materials.new("AshFloor")
    bsdf = fmat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.09, 0.08, 0.085, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.96
    floor.data.materials.append(fmat)

    centre = (mn + mx) * 0.5
    span = mx - mn

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 1440
    scene.render.resolution_y = 640
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.view_settings.view_transform = "Standard"

    world = scene.world or bpy.data.worlds.new("VolcanicPreview")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.52, 0.58, 0.64, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 3.0
    sun.data.color = (1.0, 0.93, 0.80)
    sun.rotation_euler = (math.radians(48), 0.0, math.radians(-38))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = max(span.x * 1.12, (span.z * 1.35 + span.y * 0.25) * (1440 / 640))
    cam.data.ortho_scale = width
    dist = max(span.x, span.z) * 2.2 + 12.0
    cam.location = centre + Vector((0.0, -dist, dist * 0.26))
    fwd = (centre - cam.location).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.clip_start = 0.1
    cam.data.clip_end = dist * 6.0
    scene.camera = cam

    bpy.ops.render.render(write_still=True)


def main() -> None:
    clear_scene()
    mat = make_basalt_material()
    specs = [
        (build_cinder_block_a(mat), 1.60, 1.78),
        (build_cinder_block_b(mat), 1.60, 1.56),
        (build_basalt_column_a(mat), 1.80, 4.60),
        (build_basalt_column_b(mat), 1.80, 3.85),
        (build_crater_rim_rock(mat), 5.50, 11.40),
    ]
    stats = []
    for obj, skirt, top in specs:
        stats.append(export_and_verify(obj, skirt, top))

    stats_path = os.path.join(ROOT, "target", "pp_volcanic_rocks_stats.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")

    render_preview([s[0] for s in specs], os.path.join(PREVIEW_DIR, "pp_volcanic_rocks.png"))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
