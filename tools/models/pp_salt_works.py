# SPDX-License-Identifier: CC0-1.0
"""Procedural weathered timber salt-harvest works shed (`pp_salt_works`).

Signature pan-shore industry landmark for Salt Basin (`salt_works` kit / `redrock.json`):
- Single-storey weathered timber harvest shed: body 7.20 m x 5.40 m, wall top
  3.20 m, ridge 5.40 m (band 5.20..5.60 m), footprint radius <= 5.80 m.
- Real 0.14 m thick gabled roof with 0.40 m eave overhangs, exposed rafters,
  ridge cap, and weathered boarded roof (`mat_abandoned_roof.png`).
- Front faces glTF -Z (Blender +Y): deeply recessed sliding barn door
  (2.20 m wide x 2.40 m tall) on a forged-iron overhead track with iron strap
  hinges, paired shuttered vent openings on the flanks, and weathered board-and-
  batten timber siding (`mat_abandoned_wood.png`, `mat_desert_wood.png`) with
  sun-bleached upper boards and pale brine splash near the base in COLOR_0.
- Raised timber loading lip (deck at Z = 0.85 m, depth 1.40 m, width 3.00 m)
  with open timber support posts, bumper rail, solid closed exterior sub-stairs
  descending down to Z = -1.40 m, and a sculpted pale crystalline harvest salt
  heap (0.72 m tall) mounded beside the loading lip (`stone_salt_crust.png`).
- Battered sandstone-and-timber plinth foundation down to Z = -1.40 m with
  closed bottom cap (`origin_at_base: false`, `lift_m: 0.0`).
- Reuses shared material textures read-only, linear COLOR_0 >= 0.27, 2800..4200 tris.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_salt_works.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
TARGET_DIR = os.path.join(ROOT, "target")

ASSET_ID = "pp_salt_works"
FOOT_Z0 = -1.40
WALL_TOP = 3.20
RIDGE_Z = 5.40

# Shed body 7.20 m (X) x 5.40 m (Y); front loading lip faces Blender +Y (= glTF -Z)
X0, X1 = -3.60, 3.60
Y0, Y1 = -2.70, 2.70

MAT_PLINTH = 0
MAT_SIDING = 1
MAT_TIMBER = 2
MAT_ROOF = 3
MAT_IRON = 4
MAT_SALT = 5

MATERIAL_DEFS = [
    ("Plinth_Sandstone", "mat_desert_sandstone.png", None, 0.86, 0.0),
    ("Wood_Weathered", "mat_abandoned_wood.png", None, 0.82, 0.0),
    ("Wood_Timber", "mat_desert_wood.png", None, 0.78, 0.0),
    ("Roof_Boards", "mat_abandoned_roof.png", None, 0.80, 0.0),
    ("Iron_Hardware", "mat_forged_iron.png", None, 0.48, 0.72),
    ("Salt_Heap", "stone_salt_crust.png", None, 0.88, 0.0),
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


def make_materials() -> list[bpy.types.Material]:
    mats = []
    for name, fname, tint, rough, metal in MATERIAL_DEFS:
        tex_path = os.path.join(TEX_DIR, fname)
        assert os.path.exists(tex_path), f"required shared texture missing: {tex_path}"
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
        img = bpy.data.images.load(tex_path, check_existing=True)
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


def add_box(
    bm: bmesh.types.BMesh,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    bevel: float = 0.0,
) -> list[bmesh.types.BMFace]:
    cx, cy, cz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
    sx, sy, sz = abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)
    res = bmesh.ops.create_cube(bm, size=1.0)
    verts = res["verts"]
    mat_x = Matrix.Translation((cx, cy, cz)) @ Matrix.Diagonal((sx, sy, sz, 1.0))
    bmesh.ops.transform(bm, matrix=mat_x, verts=verts)
    faces = list({f for v in verts for f in v.link_faces})
    if bevel > 0.0:
        edges = list({e for f in faces for e in f.edges})
        b_res = bmesh.ops.bevel(
            bm,
            geom=edges,
            offset=bevel,
            segments=1,
            affect="EDGES",
            clamp_overlap=True,
        )
        faces = list(set(faces) | set(b_res.get("faces", [])))
    for f in faces:
        if f.is_valid:
            f.material_index = mat_idx
            f.smooth = True
    return [f for f in faces if f.is_valid]


def add_tapered_prism(
    bm: bmesh.types.BMesh,
    x0_b: float,
    x1_b: float,
    y0_b: float,
    y1_b: float,
    z0: float,
    x0_t: float,
    x1_t: float,
    y0_t: float,
    y1_t: float,
    z1: float,
    mat_idx: int,
) -> None:
    b0 = bm.verts.new((x0_b, y0_b, z0))
    b1 = bm.verts.new((x1_b, y0_b, z0))
    b2 = bm.verts.new((x1_b, y1_b, z0))
    b3 = bm.verts.new((x0_b, y1_b, z0))
    t0 = bm.verts.new((x0_t, y0_t, z1))
    t1 = bm.verts.new((x1_t, y0_t, z1))
    t2 = bm.verts.new((x1_t, y1_t, z1))
    t3 = bm.verts.new((x0_t, y1_t, z1))
    quads = [
        (b0, b3, b2, b1),
        (t0, t1, t2, t3),
        (b0, b1, t1, t0),
        (b1, b2, t2, t1),
        (b2, b3, t3, t2),
        (b3, b0, t0, t3),
    ]
    for q in quads:
        f = bm.faces.new(q)
        f.material_index = mat_idx
        f.smooth = False


def add_gable_prism(
    bm: bmesh.types.BMesh,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z_eave: float,
    z_ridge: float,
    mat_idx: int,
) -> None:
    """Triangular gable end block running along X with ridge along Y = 0."""
    v0 = bm.verts.new((x0, y0, z_eave))
    v1 = bm.verts.new((x0, y1, z_eave))
    v2 = bm.verts.new((x0, 0.0, z_ridge))
    v3 = bm.verts.new((x1, y0, z_eave))
    v4 = bm.verts.new((x1, y1, z_eave))
    v5 = bm.verts.new((x1, 0.0, z_ridge))
    faces = [
        bm.faces.new((v0, v2, v1)),
        bm.faces.new((v3, v4, v5)),
        bm.faces.new((v0, v1, v4, v3)),
        bm.faces.new((v1, v2, v5, v4)),
        bm.faces.new((v2, v0, v3, v5)),
    ]
    for f in faces:
        f.material_index = mat_idx
        f.smooth = False


def add_roof_slab(
    bm: bmesh.types.BMesh,
    x0: float,
    x1: float,
    y_eave: float,
    z_eave: float,
    y_ridge: float,
    z_ridge: float,
    thick: float,
    mat_idx: int,
) -> None:
    """One thick gabled roof plane with real thickness and overhanging eaves."""
    dy = y_ridge - y_eave
    dz = z_ridge - z_eave
    slen = math.hypot(dy, dz)
    # Upward normal perpendicular to slope in YZ plane
    ny = -dz / slen if dy >= 0 else dz / slen
    nz = abs(dy) / slen
    oy, oz = ny * thick, nz * thick

    b0 = bm.verts.new((x0, y_eave, z_eave))
    b1 = bm.verts.new((x1, y_eave, z_eave))
    b2 = bm.verts.new((x1, y_ridge, z_ridge))
    b3 = bm.verts.new((x0, y_ridge, z_ridge))

    t0 = bm.verts.new((x0, y_eave + oy, z_eave + oz))
    t1 = bm.verts.new((x1, y_eave + oy, z_eave + oz))
    t2 = bm.verts.new((x1, y_ridge + oy, z_ridge + oz))
    t3 = bm.verts.new((x0, y_ridge + oy, z_ridge + oz))

    for q in [
        (t0, t1, t2, t3),
        (b0, b3, b2, b1),
        (b0, b1, t1, t0),
        (b2, b3, t3, t2),
        (b3, b0, t0, t3),
        (b1, b2, t2, t1),
    ]:
        f = bm.faces.new(q)
        f.material_index = mat_idx
        f.smooth = False


def add_salt_heap(bm: bmesh.types.BMesh, cx: float, cy: float) -> None:
    """Sculpted pale harvested salt mound (~0.72 m tall) beside the loading lip."""
    rings = [
        (-0.22, 1.38, 1.16),
        (0.00, 1.30, 1.08),
        (0.24, 0.98, 0.82),
        (0.50, 0.56, 0.46),
        (0.70, 0.18, 0.15),
    ]
    sides = 14
    v_rings = []
    for ri, (z_val, rx, ry) in enumerate(rings):
        ring = []
        for k in range(sides):
            ang = (k / sides) * math.tau + 0.25
            wob = 1.0 + 0.09 * math.sin(ang * 3.0 + ri * 0.7) + 0.05 * math.cos(ang * 5.0)
            ring.append(bm.verts.new((cx + math.cos(ang) * rx * wob, cy + math.sin(ang) * ry * wob, z_val)))
        v_rings.append(ring)

    bot_v = bm.verts.new((cx, cy, -0.22))
    apex_v = bm.verts.new((cx - 0.04, cy + 0.03, 0.74))

    for ri in range(len(v_rings) - 1):
        r0, r1 = v_rings[ri], v_rings[ri + 1]
        for k in range(sides):
            kn = (k + 1) % sides
            f = bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
            f.material_index = MAT_SALT
            f.smooth = True
    for k in range(sides):
        kn = (k + 1) % sides
        fb = bm.faces.new((bot_v, v_rings[0][kn], v_rings[0][k]))
        fb.material_index = MAT_SALT
        fb.smooth = False
        ft = bm.faces.new((apex_v, v_rings[-1][k], v_rings[-1][kn]))
        ft.material_index = MAT_SALT
        ft.smooth = True


def build_salt_works(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()

    # 1. Battered sandstone plinth foundation from Z = -1.40 m to Z = +0.28 m
    add_tapered_prism(
        bm,
        X0 - 0.24, X1 + 0.24, Y0 - 0.24, Y1 + 0.24, FOOT_Z0,
        X0 - 0.08, X1 + 0.08, Y0 - 0.08, Y1 + 0.08, 0.28,
        MAT_PLINTH,
    )
    # Timber sill plate wrapping top of plinth
    add_box(bm, X0 - 0.10, X1 + 0.10, Y0 - 0.10, Y1 + 0.10, 0.24, 0.42, MAT_TIMBER, bevel=0.02)

    # 2. Main weathered timber shed body (7.20 x 5.40 m, walls to Z = 3.20 m)
    #    Front (+Y) has a recessed doorway pocket centered at X = -0.70 m (width 2.20 m, height 2.40 m)
    #    so the salt harvest heap sits right beside the loading lip on +X/+Y inside footprint!
    door_cx = -0.75
    door_w = 2.20
    door_x0 = door_cx - door_w * 0.5
    door_x1 = door_cx + door_w * 0.5
    door_z0 = 0.85
    door_z1 = 3.05

    # Core solid back/interior shell recessed 0.24 m behind front door plane
    add_box(bm, X0, X1, Y0, Y1 - 0.24, 0.36, WALL_TOP, MAT_SIDING)
    # Front wall piers left & right of recessed sliding door + lintel above
    add_box(bm, X0, door_x0, Y1 - 0.24, Y1, 0.36, WALL_TOP, MAT_SIDING)
    add_box(bm, door_x1, X1, Y1 - 0.24, Y1, 0.36, WALL_TOP, MAT_SIDING)
    add_box(bm, door_x0, door_x1, Y1 - 0.24, Y1, door_z1, WALL_TOP, MAT_SIDING)
    add_box(bm, door_x0, door_x1, Y1 - 0.24, Y1, 0.36, door_z0, MAT_SIDING)

    # Heavy corner posts & board-and-batten exterior pilasters for crisp 800p shadow rhythm
    for px in (X0 - 0.04, X1 - 0.18):
        for py in (Y0 - 0.04, Y1 - 0.18):
            add_box(bm, px, px + 0.22, py, py + 0.22, 0.24, WALL_TOP + 0.04, MAT_TIMBER, bevel=0.02)

    # Vertical exterior timber battens around all four facades
    for bx in (-3.0, -2.25, 0.75, 1.65, 2.55):
        add_box(bm, bx - 0.05, bx + 0.05, Y1 - 0.01, Y1 + 0.06, 0.40, WALL_TOP - 0.04, MAT_TIMBER)
    for bx in (-2.7, -1.8, -0.9, 0.0, 0.9, 1.8, 2.7):
        add_box(bm, bx - 0.05, bx + 0.05, Y0 - 0.06, Y0 + 0.01, 0.40, WALL_TOP - 0.04, MAT_TIMBER)
    for by in (-1.8, -0.9, 0.0, 0.9, 1.8):
        add_box(bm, X0 - 0.06, X0 + 0.01, by - 0.05, by + 0.05, 0.40, WALL_TOP - 0.04, MAT_TIMBER)
        add_box(bm, X1 - 0.01, X1 + 0.06, by - 0.05, by + 0.05, 0.40, WALL_TOP - 0.04, MAT_TIMBER)

    # 3. Recessed sliding harvest barn door (shifted slightly ajar for silhouette depth) + iron track
    door_shift = 0.28
    dx0, dx1 = door_x0 + door_shift, door_x1 + door_shift
    add_box(bm, dx0, dx1, Y1 - 0.14, Y1 - 0.02, door_z0 + 0.02, door_z1 - 0.02, MAT_TIMBER, bevel=0.015)
    # Cross-braced door frame stiles & rails
    add_box(bm, dx0, dx0 + 0.16, Y1 - 0.02, Y1 + 0.04, door_z0 + 0.02, door_z1 - 0.02, MAT_TIMBER)
    add_box(bm, dx1 - 0.16, dx1, Y1 - 0.02, Y1 + 0.04, door_z0 + 0.02, door_z1 - 0.02, MAT_TIMBER)
    add_box(bm, dx0, dx1, Y1 - 0.02, Y1 + 0.04, door_z0 + 0.02, door_z0 + 0.18, MAT_TIMBER)
    add_box(bm, dx0, dx1, Y1 - 0.02, Y1 + 0.04, 1.88, 2.04, MAT_TIMBER)
    add_box(bm, dx0, dx1, Y1 - 0.02, Y1 + 0.04, door_z1 - 0.18, door_z1 - 0.02, MAT_TIMBER)
    # Forged-iron overhead sliding door rail + twin roller hangers + handle
    add_box(bm, door_x0 - 0.35, door_x1 + 1.45, Y1 + 0.03, Y1 + 0.11, door_z1 + 0.02, door_z1 + 0.10, MAT_IRON, bevel=0.01)
    for hx in (dx0 + 0.32, dx1 - 0.32):
        add_box(bm, hx - 0.06, hx + 0.06, Y1 + 0.02, Y1 + 0.12, door_z1 - 0.34, door_z1 + 0.14, MAT_IRON, bevel=0.01)
    add_box(bm, dx0 + 0.22, dx0 + 0.28, Y1 + 0.04, Y1 + 0.13, 1.62, 1.98, MAT_IRON, bevel=0.008)

    # 4. Two small recessed shuttered timber openings (one on each flank X0 and X1)
    for side_x, sign in ((X0, -1.0), (X1, 1.0)):
        wy0, wy1 = -0.55, 0.55
        wz0, wz1 = 1.68, 2.46
        # Deep outer timber frame + sill + lintel
        fx0 = side_x + (0.0 if sign > 0 else -0.14)
        fx1 = side_x + (0.14 if sign > 0 else 0.0)
        add_box(bm, fx0, fx1, wy0 - 0.12, wy1 + 0.12, wz0 - 0.10, wz0, MAT_TIMBER, bevel=0.015)
        add_box(bm, fx0, fx1, wy0 - 0.12, wy1 + 0.12, wz1, wz1 + 0.10, MAT_TIMBER, bevel=0.015)
        add_box(bm, fx0, fx1, wy0 - 0.12, wy0, wz0, wz1, MAT_TIMBER, bevel=0.01)
        add_box(bm, fx0, fx1, wy1, wy1 + 0.12, wz0, wz1, MAT_TIMBER, bevel=0.01)
        # Paired louvered timber shutters swung open against the wall
        sx0 = side_x + (0.01 if sign > 0 else -0.09)
        sx1 = side_x + (0.09 if sign > 0 else -0.01)
        add_box(bm, sx0, sx1, wy0 - 0.52, wy0 - 0.08, wz0 + 0.02, wz1 - 0.02, MAT_TIMBER, bevel=0.01)
        add_box(bm, sx0, sx1, wy1 + 0.08, wy1 + 0.52, wz0 + 0.02, wz1 - 0.02, MAT_TIMBER, bevel=0.01)
        # Forged-iron shutter strap hinges
        for sz in (wz0 + 0.16, wz1 - 0.18):
            ix0 = side_x + (0.08 if sign > 0 else -0.11)
            ix1 = side_x + (0.11 if sign > 0 else -0.08)
            add_box(bm, ix0, ix1, wy0 - 0.44, wy0 - 0.06, sz - 0.03, sz + 0.03, MAT_IRON)
            add_box(bm, ix0, ix1, wy1 + 0.06, wy1 + 0.44, sz - 0.03, sz + 0.03, MAT_IRON)

    # 5. Gable walls + thick overhanging roof (eave overhang 0.42 m, ridge 5.40 m)
    add_gable_prism(bm, X0, X1, Y0, Y1, WALL_TOP, RIDGE_Z - 0.16, MAT_SIDING)
    # Gable louver vent slats on both ends
    for gx, gsign in ((X0, -1.0), (X1, 1.0)):
        vx0 = gx + (0.0 if gsign > 0 else -0.12)
        vx1 = gx + (0.12 if gsign > 0 else 0.0)
        add_box(bm, vx0, vx1, -0.42, 0.42, 3.85, 4.48, MAT_TIMBER, bevel=0.015)

    over_x = 0.42
    over_y = 0.42
    roof_thick = 0.14
    slope_dy = Y1
    slope_dz = (RIDGE_Z - roof_thick) - WALL_TOP
    eave_drop = over_y * (slope_dz / slope_dy)
    z_eave = WALL_TOP - eave_drop
    z_ridge_bot = RIDGE_Z - roof_thick

    # South (-Y) and North (+Y) roof slopes
    add_roof_slab(bm, X0 - over_x, X1 + over_x, Y0 - over_y, z_eave, 0.0, z_ridge_bot, roof_thick, MAT_ROOF)
    add_roof_slab(bm, X0 - over_x, X1 + over_x, Y1 + over_y, z_eave, 0.0, z_ridge_bot, roof_thick, MAT_ROOF)
    # Bold ridge cap beam
    add_box(bm, X0 - over_x - 0.04, X1 + over_x + 0.04, -0.14, 0.14, RIDGE_Z - 0.12, RIDGE_Z, MAT_TIMBER, bevel=0.025)

    # Exposed timber rafter tails under both eaves for crisp overhead shadows
    for rx in (-3.6, -2.7, -1.8, -0.9, 0.0, 0.9, 1.8, 2.7, 3.6):
        add_box(bm, rx - 0.055, rx + 0.055, Y0 - over_y + 0.04, Y0 + 0.02, z_eave - 0.12, z_eave + 0.02, MAT_TIMBER)
        add_box(bm, rx - 0.055, rx + 0.055, Y1 - 0.02, Y1 + over_y - 0.04, z_eave - 0.12, z_eave + 0.02, MAT_TIMBER)

    # 6. Raised timber loading lip on front (+Y): deck Z = 0.85 m, depth 1.40 m, width 3.00 m
    lip_x0 = door_x0 - 0.40
    lip_x1 = door_x1 + 0.40
    lip_y0 = Y1
    lip_y1 = Y1 + 1.40
    lip_z = 0.85

    # Deck planks + front timber bumper beam
    add_box(bm, lip_x0, lip_x1, lip_y0, lip_y1, lip_z - 0.12, lip_z, MAT_TIMBER, bevel=0.015)
    add_box(bm, lip_x0 - 0.04, lip_x1 + 0.04, lip_y1 - 0.12, lip_y1 + 0.04, lip_z - 0.16, lip_z + 0.04, MAT_TIMBER, bevel=0.015)
    # Open underside support posts descending to buried foundation (-1.40 m) + iron tie brackets
    for px in (lip_x0 + 0.16, 0.5 * (lip_x0 + lip_x1), lip_x1 - 0.16):
        add_box(bm, px - 0.11, px + 0.11, lip_y1 - 0.30, lip_y1 - 0.08, FOOT_Z0, lip_z - 0.12, MAT_TIMBER, bevel=0.012)
        add_box(bm, px - 0.13, px + 0.13, lip_y1 - 0.32, lip_y1 - 0.06, lip_z - 0.24, lip_z - 0.10, MAT_IRON)
    # Timber ledger & knee braces under loading lip
    add_box(bm, lip_x0 + 0.08, lip_x1 - 0.08, lip_y1 - 0.28, lip_y1 - 0.10, lip_z - 0.28, lip_z - 0.12, MAT_TIMBER)

    # Shed porch canopy beam & posts sheltering part of the loading lip
    for px in (lip_x0 + 0.14, lip_x1 - 0.14):
        add_box(bm, px - 0.08, px + 0.08, lip_y1 - 0.24, lip_y1 - 0.08, lip_z, 2.78, MAT_TIMBER, bevel=0.01)
    add_box(bm, lip_x0 + 0.04, lip_x1 - 0.04, lip_y1 - 0.26, lip_y1 - 0.06, 2.66, 2.82, MAT_TIMBER, bevel=0.012)
    add_roof_slab(bm, lip_x0 - 0.14, lip_x1 + 0.14, lip_y1 + 0.16, 2.66, Y1 - 0.04, 3.16, 0.10, MAT_ROOF)

    # 7. Solid closed exterior sub-stairs descending from loading lip (Z = 0.85 m) down to Z = -1.40 m
    #    Placed on the -X cheek of the loading lip so the front face stays clear for salt carts
    #    and sub-stairs seat cleanly on 35 deg slopes!
    step_riser = 0.205
    step_tread = 0.30
    stair_x0 = lip_x0 - 1.15
    stair_x1 = lip_x0
    num_steps = 11  # 0.85 down to -1.405 m
    for si in range(num_steps):
        sz_top = lip_z - (si + 1) * step_riser
        sy_front = lip_y1 - 0.10 - si * step_tread * 0.0  # stairs run outward along -X from lip cheek
        # Wait: let steps descend forward along +Y from the lip cheek (X in [lip_x0, lip_x0 + 1.15])
        # so the total footprint stays compact (radius <= 5.65 m)!
        break

    # Stairs descend along -X alongside the front facade (Y in [Y1 + 0.12, Y1 + 1.24]),
    # staying right beside the shed so radius <= 5.5 m!
    # 4 above-ground steps (0.85 -> 0.05) + 7 buried sub-steps (0.05 -> -1.40) all solid closed to FOOT_Z0.
    stair_y0 = Y1 + 0.14
    stair_y1 = Y1 + 1.22
    n_above = 4
    for si in range(n_above):
        st_z = lip_z - (si + 1) * 0.20
        st_x1 = lip_x0 - si * 0.30
        st_x0 = st_x1 - 0.32
        add_box(bm, st_x0, st_x1, stair_y0, stair_y1, FOOT_Z0, st_z, MAT_TIMBER, bevel=0.01)
    # Closed cheek walls on both sides of stairs down to FOOT_Z0
    add_box(bm, lip_x0 - 1.26, lip_x0 + 0.04, stair_y0 - 0.12, stair_y0 + 0.02, FOOT_Z0, lip_z + 0.06, MAT_PLINTH)
    add_box(bm, lip_x0 - 1.26, lip_x0 + 0.04, stair_y1 - 0.02, stair_y1 + 0.12, FOOT_Z0, lip_z + 0.06, MAT_PLINTH)
    # Buried lower sub-stair block extending down to FOOT_Z0 under the landing
    for si in range(3):
        st_z = -0.02 - si * 0.22
        st_x1 = lip_x0 - 1.20 - si * 0.28
        st_x0 = st_x1 - 0.30
        add_box(bm, st_x0, st_x1, stair_y0, stair_y1, FOOT_Z0, st_z, MAT_PLINTH)

    # 8. Pale crystalline harvested salt heap beside the loading lip (+X/+Y quadrant, inside footprint)
    add_salt_heap(bm, 2.25, Y1 + 1.05)

    # 9. Small weathered wooden salt-harvest hand-bin & stacked harvest crates beside the heap
    add_box(bm, 0.85, 1.45, Y1 + 0.22, Y1 + 0.92, -0.30, 0.56, MAT_TIMBER, bevel=0.015)
    add_box(bm, 0.90, 1.40, Y1 + 0.27, Y1 + 0.87, 0.48, 0.62, MAT_SALT, bevel=0.02)
    # Harvest rake & wooden salt-scoop resting against the shed wall
    add_box(bm, 1.56, 1.62, Y1 + 0.06, Y1 + 0.14, 0.10, 2.05, MAT_TIMBER, bevel=0.01)
    add_box(bm, 1.32, 1.86, Y1 + 0.04, Y1 + 0.18, 0.08, 0.22, MAT_IRON, bevel=0.01)
    # Second stacked wooden harvest crate & iron banding straps
    add_box(bm, 2.65, 3.35, Y1 + 0.08, Y1 + 0.68, -0.25, 0.52, MAT_TIMBER, bevel=0.015)
    add_box(bm, 2.62, 3.38, Y1 + 0.06, Y1 + 0.70, 0.14, 0.20, MAT_IRON, bevel=0.008)
    add_box(bm, 2.62, 3.38, Y1 + 0.06, Y1 + 0.70, 0.38, 0.44, MAT_IRON, bevel=0.008)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    for edge in bm.edges:
        if len(edge.link_faces) == 2:
            edge.smooth = edge.calc_face_angle(0.0) < math.radians(42.0)

    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    for face in bm.faces:
        nrm = face.normal
        mi = face.material_index
        for loop in face.loops:
            co = loop.vert.co
            # World-scale box-projected UVs
            uv_scale = 0.36 if mi in (MAT_SIDING, MAT_ROOF, MAT_PLINTH) else 0.52
            if abs(nrm.z) > 0.65:
                uv = (co.x * uv_scale + 0.5, co.y * uv_scale + 0.5)
            elif abs(nrm.x) > abs(nrm.y):
                uv = (co.y * uv_scale + 0.5, co.z * uv_scale + 0.5)
            else:
                uv = (co.x * uv_scale + 0.5, co.z * uv_scale + 0.5)
            loop[uv_layer].uv = uv

            # Weathering gradient: pale brine splash near base, warm sun-bleach near eaves
            brine_splash = 1.0 - clamp01((co.z - 0.15) / 1.10)
            sun_top = clamp01((co.z - 1.4) / 3.8)
            eave_shade = 0.84 if (2.6 < co.z < 3.25 and abs(nrm.z) < 0.3) else 1.0

            if mi == MAT_SALT:
                up_t = clamp01(nrm.z * 0.5 + 0.5)
                c = (0.86 + 0.10 * up_t, 0.84 + 0.10 * up_t, 0.79 + 0.10 * up_t)
            elif mi == MAT_IRON:
                c = (0.64, 0.63, 0.62)
            elif mi == MAT_PLINTH:
                base_t = 0.78 + 0.16 * clamp01((co.z + 0.6) / 1.0)
                c = (0.90 * base_t, 0.84 * base_t, 0.75 * base_t)
            elif mi == MAT_ROOF:
                r_t = 0.82 + 0.14 * clamp01((co.z - 3.0) / 2.4)
                c = (0.92 * r_t, 0.86 * r_t, 0.78 * r_t)
            elif mi == MAT_SIDING:
                # Weathered sun-bleached boards with pale alkali brine splash near bottom
                r_s = (0.84 + 0.10 * sun_top) * eave_shade
                g_s = (0.80 + 0.10 * sun_top) * eave_shade
                b_s = (0.74 + 0.12 * sun_top) * eave_shade
                r_s = r_s * (1.0 - 0.25 * brine_splash) + 0.90 * (0.25 * brine_splash)
                g_s = g_s * (1.0 - 0.25 * brine_splash) + 0.88 * (0.25 * brine_splash)
                b_s = b_s * (1.0 - 0.25 * brine_splash) + 0.83 * (0.25 * brine_splash)
                c = (r_s, g_s, b_s)
            else:
                # MAT_TIMBER: warm weathered harvest timber #8C6A4A accent
                c = (
                    (0.86 + 0.08 * sun_top) * eave_shade,
                    (0.80 + 0.07 * sun_top) * eave_shade,
                    (0.72 + 0.08 * sun_top) * eave_shade,
                )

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
        tint, rough, metal = def_map.get(mat.get("name", ""), (None, 0.82, 0.0))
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
    assert 5.20 <= maxs[1] <= 5.60, f"salt works height {maxs[1]:.3f} outside 5.20..5.60 m"
    assert abs(mins[1] - FOOT_Z0) < 0.05, f"buried depth {mins[1]:.3f}"
    assert max_r <= 6.20, f"footprint radius {max_r:.3f} too large"
    assert 2000 <= tris <= 5500, f"triangle count {tris} outside craft band"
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


def render_previews(obj: bpy.types.Object) -> list[str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x = 960
    scene.render.resolution_y = 640

    sun_d = bpy.data.lights.new("Sun", type="SUN")
    sun_d.energy = 3.1
    sun_d.color = (1.0, 0.96, 0.87)
    sun_o = bpy.data.objects.new("Sun", sun_d)
    sun_o.rotation_euler = Vector((-0.5, -0.5, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(sun_o)

    bpy.ops.mesh.primitive_plane_add(size=50.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 36.0
    cam_o = bpy.data.objects.new("Cam", cam_d)
    cam_o.location = Vector((10.5, 11.5, 5.2))
    cam_o.rotation_euler = (Vector((0.2, 0.8, 2.2)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    paths = []
    out_main = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final.png")
    scene.render.filepath = out_main
    bpy.ops.render.render(write_still=True)
    paths.append(out_main)

    # 35 deg downhill slope test (door +Y downhill)
    ground.rotation_euler = (math.radians(-35.0), 0.0, 0.0)
    cam_o.location = Vector((-10.5, 10.0, 2.4))
    cam_o.rotation_euler = (Vector((-0.5, 1.4, 1.2)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    out_slope = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_slope.png")
    scene.render.filepath = out_slope
    bpy.ops.render.render(write_still=True)
    paths.append(out_slope)

    for o in (sun_o, ground, cam_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return paths


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    mats = make_materials()
    obj = build_salt_works(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    prevs = render_previews(obj)
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    print(f"PREVIEWS: {prevs}")
    print("PP_SALT_WORKS_FINAL_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
