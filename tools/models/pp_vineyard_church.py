# SPDX-License-Identifier: CC0-1.0
"""Final pass: Wine-village parish church & Tuscan campanile (`pp_vineyard_church`).

Act 1 hero vista beacon & Terrace Stair overlook landmark (`vineyard_church` kit):
- Heroic square Tuscan **campanile** reaching `19.50 m` at the pyramidal terracotta
  cap (`~20.80 m` to wrought-iron cross finial) so it anchors the village launch
  and reads across the valley from the Terrace Stair balconies.
- Warm plaster basilica nave (`~8.60 x 13.40 m` plan, radius `<= 8.40 m`), battered
  terrace-stone plinth & descending porch sub-stairs buried to `Z = -2.80 m`
  (`origin_at_base: false`, `lift_m: 0.0`), alternating stone corner quoins,
  side buttresses, semi-circular rear sanctuary apse (`-Y`), low-pitched
  terracotta nave roof with thick eaves, exposed oak rafters & ridge cap.
- Grand west (`+Y`) arched stone portal with gabled stone porch canopy, recessed
  oak double doors & iron hinge straps, sculpted circular rose window, tall
  recessed arched nave windows, and open four-sided double-arched belfry holding
  two hanging bronze/iron bells on oak yokes.
- Reuses shared Vineyard architecture maps read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_vineyard_church.py"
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

ASSET_ID = "pp_vineyard_church"

FOOT_Z0 = -2.80
PLINTH_TOP = 0.80
NAVE_WALL_TOP = 7.40
NAVE_RIDGE_Z = 10.10
CAMPANILE_CORNICE_Z = 17.55
CAMPANILE_CAP_Z = 19.50

# Nave along Y: grand west facade on +Y, apse on -Y
NX0, NX1 = -4.10, 4.10
NY0, NY1 = -5.40, 5.80
EX0, EX1 = -4.65, 4.65
EY0, EY1 = -5.85, 6.25

# Square Tuscan campanile tucked at (-X, -Y) shoulder of nave
TX0, TX1 = -5.15, -1.75
TY0, TY1 = -4.90, -1.50

MAT_STONE = 0
MAT_PLASTER = 1
MAT_WOOD = 2
MAT_ROOF = 3
MAT_GLASS = 4
MAT_IRON = 5

MATERIAL_DEFS = [
    ("Stone_Terrace", "stone_terrace_ashlar.png", None, 0.80, 0.0),
    ("Plaster_Wine", "plaster_warm_wine.png", None, 0.88, 0.0),
    ("Wood_VineyardOak", "wood_vineyard_oak.png", None, 0.72, 0.0),
    ("Roof_Terracotta", "roof_terracotta_wine.png", None, 0.58, 0.0),
    ("Glass_Wine", "glass_warm_wine.png", None, 0.28, 0.0),
    ("Iron_Forged", "mat_forged_iron.png", None, 0.48, 0.72),
]


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def col_rgba(srgb: tuple[float, float, float]) -> tuple[float, float, float, float]:
    return (max(0.64, min(1.0, srgb[0])), max(0.64, min(1.0, srgb[1])), max(0.64, min(1.0, srgb[2])), 1.0)


def make_materials() -> list[bpy.types.Material]:
    mats = []
    loaded: dict[str, bpy.types.Image] = {}
    for mname, fname, _, rough, metal in MATERIAL_DEFS:
        path = os.path.join(TEX_DIR, fname)
        if not os.path.isfile(path):
            raise FileNotFoundError(f"missing shared texture {path}")
        if fname not in loaded:
            img = bpy.data.images.load(path, check_existing=True)
            img.name = fname
            loaded[fname] = img
        mat = bpy.data.materials.new(name=mname)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = loaded[fname]
        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "COLOR_0"
        mix_ao = nt.nodes.new("ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mix_ao.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix_ao.inputs["B"])
        nt.links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


def _uv_for(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    scale = 0.42 if mat_idx == MAT_STONE else (0.34 if mat_idx == MAT_PLASTER else (0.68 if mat_idx == MAT_ROOF else 0.85))
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ay >= ax:
        return (p.x * scale, p.z * scale)
    return (p.y * scale, p.z * scale)


def _shade_col(p: Vector, n: Vector, base_c=(0.94, 0.92, 0.89)) -> tuple[float, float, float, float]:
    h_ao = lerp(0.72, 1.00, clamp01((p.z - FOOT_Z0) / (CAMPANILE_CAP_Z - FOOT_Z0)))
    sun = lerp(0.86, 1.04, clamp01(n.dot(Vector((0.4, 0.5, 0.7)).normalized()) * 0.5 + 0.5))
    f = h_ao * sun
    return col_rgba((base_c[0] * f, base_c[1] * f, base_c[2] * f))


def add_box(bm, uv, col, x0, x1, y0, y1, z0, z1, mat_idx, chamfer=0.0, base_c=(0.94, 0.92, 0.89), uv_box=False):
    res = bmesh.ops.create_cube(bm, size=1.0)
    verts = res["verts"]
    cx, cy, cz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
    sx, sy, sz = (x1 - x0), (y1 - y0), (z1 - z0)
    for v in verts:
        v.co.x = cx + v.co.x * sx
        v.co.y = cy + v.co.y * sy
        v.co.z = cz + v.co.z * sz
    vset = set(verts)
    if chamfer > 0.002:
        edges = list({e for v in verts for e in v.link_edges})
        ret = bmesh.ops.bevel(
            bm, geom=edges, offset=min(chamfer, min(sx, sy, sz) * 0.35),
            offset_type="OFFSET", segments=1, profile=0.5, affect="EDGES", clamp_overlap=True,
        )
        vset.update(ret.get("verts", []))
    for f in bm.faces:
        if all(v in vset for v in f.verts):
            f.material_index = mat_idx
            f.smooth = True
            f.normal_update()
            n = f.normal
            for loop in f.loops:
                p = loop.vert.co
                if uv_box:
                    u = (p.x - x0) / max(sx, 1e-4) if abs(n.y) >= abs(n.x) else (p.y - y0) / max(sy, 1e-4)
                    v_c = (p.z - z0) / max(sz, 1e-4)
                    loop[uv].uv = (u, v_c)
                else:
                    loop[uv].uv = _uv_for(p, n, mat_idx)
                loop[col] = _shade_col(p, n, base_c)


def add_prism(bm, uv, col, pts_a: list[Vector], pts_b: list[Vector], mat_idx: int, base_c=(0.94, 0.92, 0.89)):
    n_pts = len(pts_a)
    va = [bm.verts.new(p) for p in pts_a]
    vb = [bm.verts.new(p) for p in pts_b]
    faces = [bm.faces.new(list(reversed(va))), bm.faces.new(vb)]
    for i in range(n_pts):
        ni = (i + 1) % n_pts
        faces.append(bm.faces.new((va[i], va[ni], vb[ni], vb[i])))
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        f.normal_update()
        for loop in f.loops:
            p = loop.vert.co
            loop[uv].uv = _uv_for(p, f.normal, mat_idx)
            loop[col] = _shade_col(p, f.normal, base_c)


def add_cylinder(bm, uv, col, p0: Vector, p1: Vector, r0: float, r1: float, sides: int, mat_idx: int, base_c=(0.90, 0.88, 0.84)):
    axis = p1 - p0
    length = axis.length
    z_dir = axis / length
    ref = Vector((0.0, 0.0, 1.0)) if abs(z_dir.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    x_dir = ref.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()
    ring0, ring1 = [], []
    for i in range(sides):
        ang = (i / sides) * math.tau
        ca, sa = math.cos(ang), math.sin(ang)
        ring0.append(bm.verts.new(p0 + x_dir * (ca * r0) + y_dir * (sa * r0)))
        ring1.append(bm.verts.new(p1 + x_dir * (ca * r1) + y_dir * (sa * r1)))
    c0, c1 = bm.verts.new(p0), bm.verts.new(p1)
    faces = []
    for i in range(sides):
        ni = (i + 1) % sides
        faces.append(bm.faces.new((ring0[i], ring0[ni], ring1[ni], ring1[i])))
        faces.append(bm.faces.new((ring0[ni], ring0[i], c0)))
        faces.append(bm.faces.new((ring1[i], ring1[ni], c1)))
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        f.normal_update()
        for loop in f.loops:
            p = loop.vert.co
            loop[uv].uv = _uv_for(p, f.normal, mat_idx)
            loop[col] = _shade_col(p, f.normal, base_c)


def add_pyramid(bm, uv, col, x0, x1, y0, y1, z0, z1, apex_z, mat_idx, base_c=(0.95, 0.92, 0.88)):
    """Pyramidal roof cap with vertical fascia thickness from z0 to z1."""
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    b0 = bm.verts.new((x0, y0, z0))
    b1 = bm.verts.new((x1, y0, z0))
    b2 = bm.verts.new((x1, y1, z0))
    b3 = bm.verts.new((x0, y1, z0))
    t0 = bm.verts.new((x0, y0, z1))
    t1 = bm.verts.new((x1, y0, z1))
    t2 = bm.verts.new((x1, y1, z1))
    t3 = bm.verts.new((x0, y1, z1))
    ap = bm.verts.new((cx, cy, apex_z))
    faces = [
        bm.faces.new((b3, b2, b1, b0)),
        bm.faces.new((b0, b1, t1, t0)),
        bm.faces.new((b1, b2, t2, t1)),
        bm.faces.new((b2, b3, t3, t2)),
        bm.faces.new((b3, b0, t0, t3)),
        bm.faces.new((t0, t1, ap)),
        bm.faces.new((t1, t2, ap)),
        bm.faces.new((t2, t3, ap)),
        bm.faces.new((t3, t0, ap)),
    ]
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        f.normal_update()
        for loop in f.loops:
            p = loop.vert.co
            loop[uv].uv = _uv_for(p, f.normal, mat_idx)
            loop[col] = _shade_col(p, f.normal, base_c)


def add_nave_window(bm, uv, col, side_x: float, sgn: float, y_c: float, z0: float, z1: float):
    w = 0.92
    u0, u1 = y_c - w * 0.5, y_c + w * 0.5
    xa = side_x - sgn * 0.04
    xb = side_x + sgn * 0.20
    add_box(bm, uv, col, min(xa, xb), max(xa, xb), u0 - 0.14, u1 + 0.14, z0 - 0.14, z0 + 0.02, MAT_STONE)
    add_box(bm, uv, col, min(xa, xb), max(xa, xb), u0 - 0.10, u0 + 0.04, z0, z1, MAT_STONE)
    add_box(bm, uv, col, min(xa, xb), max(xa, xb), u1 - 0.04, u1 + 0.10, z0, z1, MAT_STONE)
    add_box(bm, uv, col, min(xa, xb), max(xa, xb), u0 - 0.10, u1 + 0.10, z1 - 0.02, z1 + 0.16, MAT_STONE)
    ga = side_x + sgn * 0.01
    gb = side_x + sgn * 0.08
    add_box(bm, uv, col, min(ga, gb), max(ga, gb), u0 + 0.04, u1 - 0.04, z0 + 0.03, z1 - 0.02, MAT_GLASS, 0.0, (0.98, 0.95, 0.88), True)
    ma = side_x + sgn * 0.06
    mb = side_x + sgn * 0.12
    add_box(bm, uv, col, min(ma, mb), max(ma, mb), y_c - 0.03, y_c + 0.03, z0 + 0.03, z1 - 0.02, MAT_WOOD)
    add_box(bm, uv, col, min(ma, mb), max(ma, mb), u0 + 0.04, u1 - 0.04, lerp(z0, z1, 0.52) - 0.03, lerp(z0, z1, 0.52) + 0.03, MAT_WOOD)


def build_church(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    # 1) Buried terrace-stone basilica foundation & stepped water table (Z = -2.80 to +0.80)
    add_box(bm, uv, col, NX0 - 0.24, NX1 + 0.24, NY0 - 0.24, NY1 + 0.24, FOOT_Z0, PLINTH_TOP, MAT_STONE, 0.08, (0.86, 0.84, 0.80))
    add_box(bm, uv, col, NX0 - 0.28, NX1 + 0.28, NY0 - 0.28, NY1 + 0.28, PLINTH_TOP - 0.16, PLINTH_TOP + 0.05, MAT_STONE, 0.04)

    # 2) Warm-plaster basilica nave + front/back gables
    add_box(bm, uv, col, NX0, NX1, NY0, NY1, PLINTH_TOP, NAVE_WALL_TOP, MAT_PLASTER, 0.0, (0.96, 0.94, 0.90))
    gable_a = [Vector((NX0, NY0, NAVE_WALL_TOP)), Vector((NX1, NY0, NAVE_WALL_TOP)), Vector((0.0, NY0, NAVE_RIDGE_Z - 0.16))]
    gable_b = [Vector((NX0, NY1, NAVE_WALL_TOP)), Vector((NX1, NY1, NAVE_WALL_TOP)), Vector((0.0, NY1, NAVE_RIDGE_Z - 0.16))]
    add_prism(bm, uv, col, gable_a, gable_b, MAT_PLASTER, (0.96, 0.94, 0.90))

    # Rear semi-circular sanctuary apse (-Y) with conical terracotta cap
    apse_r = 2.45
    apse_segs = 10
    apse_top = 5.65
    for z0, z1, r_m, mi in ((FOOT_Z0, PLINTH_TOP, 1.06, MAT_STONE), (PLINTH_TOP, apse_top, 1.0, MAT_PLASTER)):
        r = apse_r * r_m
        pa = [Vector((math.cos(math.pi + math.pi * i / apse_segs) * r, NY0 + math.sin(math.pi + math.pi * i / apse_segs) * r, z0)) for i in range(apse_segs + 1)]
        add_prism(bm, uv, col, pa, [Vector((p.x, p.y, z1)) for p in pa], mi)
    r_ae = apse_r + 0.40
    ap_top = bm.verts.new((0.0, NY0 + 0.05, apse_top + 1.45))
    ap_bot = bm.verts.new((0.0, NY0 + 0.05, apse_top - 0.08))
    rt, rb = [], []
    for i in range(apse_segs + 1):
        ang = math.pi + math.pi * (i / apse_segs)
        px, py = math.cos(ang) * r_ae, NY0 + math.sin(ang) * r_ae
        rt.append(bm.verts.new((px, py, apse_top + 0.16)))
        rb.append(bm.verts.new((px, py, apse_top - 0.08)))
    af = []
    for i in range(apse_segs):
        af.append(bm.faces.new((rt[i], rt[i + 1], ap_top)))
        af.append(bm.faces.new((rb[i + 1], rb[i], ap_bot)))
        af.append(bm.faces.new((rb[i], rb[i + 1], rt[i + 1], rt[i])))
    for f in af:
        f.material_index = MAT_ROOF
        f.smooth = True
        f.normal_update()
        for loop in f.loops:
            loop[uv].uv = _uv_for(loop.vert.co, f.normal, MAT_ROOF)
            loop[col] = _shade_col(loop.vert.co, f.normal, (0.95, 0.92, 0.88))

    # Alternating corner quoins + side buttresses
    for ci in range(12):
        z0 = PLINTH_TOP + ci * ((NAVE_WALL_TOP - PLINTH_TOP) / 12.0)
        z1 = z0 + ((NAVE_WALL_TOP - PLINTH_TOP) / 12.0) - 0.03
        qx = 0.56 if ci % 2 == 0 else 0.30
        qy = 0.30 if ci % 2 == 0 else 0.56
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                cx0 = NX0 - 0.06 if sx < 0 else NX1 + 0.06 - qx
                cy0 = NY0 - 0.06 if sy < 0 else NY1 + 0.06 - qy
                add_box(bm, uv, col, cx0, cx0 + qx, cy0, cy0 + qy, z0, z1, MAT_STONE, 0.0, (0.90, 0.88, 0.84))

    for sx in (-1.0, 1.0):
        for by in (-3.20, 0.0, 3.20):
            if sx < 0 and by < -1.0:
                continue  # campanile sits here
            bx0 = NX0 - 0.55 if sx < 0 else NX1 - 0.05
            bx1 = NX0 + 0.05 if sx < 0 else NX1 + 0.55
            add_box(bm, uv, col, bx0, bx1, by - 0.32, by + 0.32, FOOT_Z0, 5.20, MAT_STONE, 0.04, (0.88, 0.86, 0.82))

    # Side nave arched windows
    for by in (-1.60, 1.60, 4.40):
        add_nave_window(bm, uv, col, NX1, 1.0, by, 3.20, 5.45)
        if by > -1.0:
            add_nave_window(bm, uv, col, NX0, -1.0, by, 3.20, 5.45)

    # 3) Grand west (+Y) arched stone portal, gabled porch canopy & rose window
    pw = 2.40
    px0, px1 = -pw * 0.5, pw * 0.5
    spring_z = 3.15
    # Projecting stone porch columns & gabled terracotta hood
    add_box(bm, uv, col, px0 - 0.45, px0 + 0.04, NY1 - 0.08, NY1 + 0.95, PLINTH_TOP, spring_z + 0.90, MAT_STONE, 0.04)
    add_box(bm, uv, col, px1 - 0.04, px1 + 0.45, NY1 - 0.08, NY1 + 0.95, PLINTH_TOP, spring_z + 0.90, MAT_STONE, 0.04)
    # Stone voussoir arch
    for vi in range(9):
        a0 = math.pi * (vi / 9.0)
        a1 = math.pi * ((vi + 1) / 9.0)
        r_in, r_out = pw * 0.5 - 0.02, pw * 0.5 + (0.42 if vi == 4 else 0.34)
        pa = [
            Vector((math.cos(a0) * r_in, NY1 - 0.04, spring_z + math.sin(a0) * r_in)),
            Vector((math.cos(a1) * r_in, NY1 - 0.04, spring_z + math.sin(a1) * r_in)),
            Vector((math.cos(a1) * r_out, NY1 - 0.04, spring_z + math.sin(a1) * r_out)),
            Vector((math.cos(a0) * r_out, NY1 - 0.04, spring_z + math.sin(a0) * r_out)),
        ]
        yf = NY1 + (0.44 if vi == 4 else 0.36)
        add_prism(bm, uv, col, pa, [Vector((p.x, yf, p.z)) for p in pa], MAT_STONE, (0.93, 0.90, 0.85))
    # Gabled terracotta canopy over the west porch
    hood_a = [
        Vector((px0 - 0.65, NY1 - 0.05, 4.15)),
        Vector((px1 + 0.65, NY1 - 0.05, 4.15)),
        Vector((0.0, NY1 - 0.05, 5.20)),
    ]
    add_prism(bm, uv, col, hood_a, [Vector((p.x, NY1 + 1.18, p.z)) for p in hood_a], MAT_ROOF, (0.95, 0.92, 0.88))

    # Recessed oak double doors & iron hinge straps
    add_box(bm, uv, col, px0 + 0.04, px1 - 0.04, NY1 - 0.02, NY1 + 0.12, PLINTH_TOP, spring_z + 0.95, MAT_WOOD, 0.0, (0.85, 0.82, 0.78))
    add_box(bm, uv, col, -0.05, 0.05, NY1 + 0.10, NY1 + 0.18, PLINTH_TOP, spring_z + 0.95, MAT_WOOD)
    for hz in (1.45, 2.55):
        add_box(bm, uv, col, px0 + 0.08, px0 + 0.78, NY1 + 0.11, NY1 + 0.16, hz - 0.05, hz + 0.05, MAT_IRON)
        add_box(bm, uv, col, px1 - 0.78, px1 - 0.08, NY1 + 0.11, NY1 + 0.16, hz - 0.05, hz + 0.05, MAT_IRON)

    # Grand circular stone rose window above west porch
    rz = 6.95
    add_cylinder(bm, uv, col, Vector((0.0, NY1 - 0.02, rz)), Vector((0.0, NY1 + 0.28, rz)), 1.24, 1.24, 14, MAT_STONE)
    add_cylinder(bm, uv, col, Vector((0.0, NY1 + 0.02, rz)), Vector((0.0, NY1 + 0.30, rz)), 0.92, 0.92, 14, MAT_GLASS, (0.98, 0.95, 0.88))
    for ai in range(4):
        ang = ai * math.pi / 4.0
        ca, sa = math.cos(ang), math.sin(ang)
        p0 = Vector((-ca * 0.92, NY1 + 0.30, rz - sa * 0.92))
        p1 = Vector((ca * 0.92, NY1 + 0.30, rz + sa * 0.92))
        add_cylinder(bm, uv, col, p0, p1, 0.04, 0.04, 6, MAT_STONE)

    # Grand west entry stoop, cheek walls & descending sub-stairs down to FOOT_Z0 (-2.80 m)
    add_box(bm, uv, col, -2.05, 2.05, NY1 - 0.05, NY1 + 1.20, FOOT_Z0, PLINTH_TOP, MAT_STONE, 0.04, (0.88, 0.86, 0.82))
    for cx0, cx1 in ((-2.22, -1.88), (1.88, 2.22)):
        add_box(bm, uv, col, cx0, cx1, NY1 + 0.10, NY1 + 1.55, FOOT_Z0, PLINTH_TOP + 0.35, MAT_STONE, 0.03)
    for si in range(4):
        sz_top = PLINTH_TOP - (si + 1) * 0.22
        sy0 = NY1 + 1.18 + si * 0.26
        add_box(bm, uv, col, -1.96, 1.96, sy0, sy0 + 0.28, FOOT_Z0, sz_top, MAT_STONE, 0.02, (0.85, 0.83, 0.78))
    for si in range(10):
        sz_top = -0.08 - (si + 1) * 0.27
        sy0 = NY1 + 1.96 - si * 0.03
        add_box(bm, uv, col, -1.98, 1.98, sy0, sy0 + 0.26, FOOT_Z0, max(FOOT_Z0 + 0.08, sz_top), MAT_STONE, 0.0, (0.78, 0.76, 0.72))

    # 4) Terracotta basilica nave roof with thick overhanging eaves & exposed oak rafters
    eave_z = NAVE_WALL_TOP - 0.16
    roof_t = 0.26
    l_pa = [
        Vector((EX0, EY0, eave_z)),
        Vector((0.0, EY0, NAVE_RIDGE_Z - roof_t)),
        Vector((0.0, EY0, NAVE_RIDGE_Z)),
        Vector((EX0, EY0, eave_z + roof_t)),
    ]
    add_prism(bm, uv, col, l_pa, [Vector((p.x, EY1, p.z)) for p in l_pa], MAT_ROOF, (0.95, 0.92, 0.88))
    r_pa = [
        Vector((0.0, EY0, NAVE_RIDGE_Z - roof_t)),
        Vector((EX1, EY0, eave_z)),
        Vector((EX1, EY0, eave_z + roof_t)),
        Vector((0.0, EY0, NAVE_RIDGE_Z)),
    ]
    add_prism(bm, uv, col, r_pa, [Vector((p.x, EY1, p.z)) for p in r_pa], MAT_ROOF, (0.95, 0.92, 0.88))
    add_box(bm, uv, col, -0.22, 0.22, EY0 - 0.04, EY1 + 0.04, NAVE_RIDGE_Z - 0.04, NAVE_RIDGE_Z + 0.16, MAT_ROOF, 0.04)
    for ri in range(11):
        ry = lerp(EY0 + 0.45, EY1 - 0.45, ri / 10.0)
        add_box(bm, uv, col, EX0 + 0.05, NX0 + 0.06, ry - 0.07, ry + 0.07, eave_z - 0.16, eave_z + 0.02, MAT_WOOD)
        add_box(bm, uv, col, NX1 - 0.06, EX1 - 0.05, ry - 0.07, ry + 0.07, eave_z - 0.16, eave_z + 0.02, MAT_WOOD)

    # 5) Monumental square Tuscan CAMPANILE rising to 19.50 m (+ 1.30 m iron cross!)
    tcx, tcy = 0.5 * (TX0 + TX1), 0.5 * (TY0 + TY1)
    # Buried stone base & lower masonry tower shaft
    add_box(bm, uv, col, TX0 - 0.22, TX1 + 0.22, TY0 - 0.22, TY1 + 0.22, FOOT_Z0, 3.60, MAT_STONE, 0.06, (0.86, 0.84, 0.80))
    # Main warm plaster campanile shaft up to belfry sill (14.10 m)
    add_box(bm, uv, col, TX0, TX1, TY0, TY1, 3.55, 14.10, MAT_PLASTER, 0.0, (0.96, 0.94, 0.90))
    # Stone string courses dividing the campanile into classical Tuscan tiers
    for sz in (3.60, 7.60, 11.20, 14.05):
        add_box(bm, uv, col, TX0 - 0.16, TX1 + 0.16, TY0 - 0.16, TY1 + 0.16, sz - 0.12, sz + 0.12, MAT_STONE, 0.03)
    # Corner stone pilasters on the campanile shaft
    for sx in (TX0 - 0.04, TX1 - 0.34):
        for sy in (TY0 - 0.04, TY1 - 0.34):
            add_box(bm, uv, col, sx, sx + 0.38, sy, sy + 0.38, 3.60, 14.05, MAT_STONE, 0.0, (0.90, 0.88, 0.84))
    # Narrow slit stair lights on tower shaft
    for lz in (9.20, 12.50):
        add_box(bm, uv, col, tcx - 0.16, tcx + 0.16, TY1 - 0.02, TY1 + 0.08, lz - 0.45, lz + 0.45, MAT_GLASS, 0.0, (0.95, 0.92, 0.86), True)
        add_box(bm, uv, col, TX0 - 0.08, TX0 + 0.02, tcy - 0.16, tcy + 0.16, lz - 0.45, lz + 0.45, MAT_GLASS, 0.0, (0.95, 0.92, 0.86), True)

    # Open 4-sided double-arched belfry chamber (14.10 m to 17.55 m):
    # Four corner stone/plaster piers + central stone mullion columns on all 4 faces!
    pw_t = 0.62
    for px0_t, px1_t in ((TX0, TX0 + pw_t), (TX1 - pw_t, TX1)):
        for py0_t, py1_t in ((TY0, TY0 + pw_t), (TY1 - pw_t, TY1)):
            add_box(bm, uv, col, px0_t, px1_t, py0_t, py1_t, 14.05, 17.25, MAT_STONE, 0.03, (0.92, 0.90, 0.86))
    # Central mullion colonnettes on all 4 belfry faces
    for mx, my in ((tcx, TY1 - 0.16), (tcx, TY0 + 0.16), (TX0 + 0.16, tcy), (TX1 - 0.16, tcy)):
        add_cylinder(bm, uv, col, Vector((mx, my, 14.15)), Vector((mx, my, 16.95)), 0.11, 0.10, 8, MAT_STONE)
    # Belfry attic frieze & deep overhanging stone cornice at 17.55 m
    add_box(bm, uv, col, TX0 - 0.04, TX1 + 0.04, TY0 - 0.04, TY1 + 0.04, 16.95, 17.40, MAT_PLASTER)
    add_box(bm, uv, col, TX0 - 0.28, TX1 + 0.28, TY0 - 0.28, TY1 + 0.28, 17.36, CAMPANILE_CORNICE_Z, MAT_STONE, 0.04)

    # Two sculpted bronze/iron bells hanging inside the open belfry on an oak cross-beam
    add_box(bm, uv, col, TX0 + 0.40, TX1 - 0.40, tcy - 0.12, tcy + 0.12, 16.55, 16.75, MAT_WOOD)
    for bx in (tcx - 0.56, tcx + 0.56):
        add_cylinder(bm, uv, col, Vector((bx, tcy, 16.58)), Vector((bx, tcy, 16.20)), 0.20, 0.28, 10, MAT_IRON, (0.84, 0.78, 0.68))
        add_cylinder(bm, uv, col, Vector((bx, tcy, 16.22)), Vector((bx, tcy, 15.65)), 0.28, 0.52, 10, MAT_IRON, (0.88, 0.80, 0.68))

    # Low pyramidal terracotta campanile cap reaching CAMPANILE_CAP_Z = 19.50 m
    add_pyramid(
        bm, uv, col,
        TX0 - 0.42, TX1 + 0.42, TY0 - 0.42, TY1 + 0.42,
        CAMPANILE_CORNICE_Z - 0.06, CAMPANILE_CORNICE_Z + 0.16,
        CAMPANILE_CAP_Z, MAT_ROOF, (0.96, 0.92, 0.88),
    )
    # Stone finial orb + wrought-iron cross crowning the campanile (~20.80 m)
    add_cylinder(bm, uv, col, Vector((tcx, tcy, CAMPANILE_CAP_Z - 0.12)), Vector((tcx, tcy, CAMPANILE_CAP_Z + 0.18)), 0.18, 0.16, 8, MAT_STONE)
    add_box(bm, uv, col, tcx - 0.05, tcx + 0.05, tcy - 0.05, tcy + 0.05, CAMPANILE_CAP_Z + 0.14, CAMPANILE_CAP_Z + 1.32, MAT_IRON)
    add_box(bm, uv, col, tcx - 0.42, tcx + 0.42, tcy - 0.045, tcy + 0.045, CAMPANILE_CAP_Z + 0.82, CAMPANILE_CAP_Z + 0.92, MAT_IRON)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.triangulate(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for m in mats:
        mesh.materials.append(m)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.split_angle = math.radians(46.0)
    mod.use_edge_angle = True
    bpy.ops.object.modifier_apply(modifier=mod.name)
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
    def_map = {n: (r, m) for n, _, _, r, m in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        rough, metal = def_map.get(mat.get("name", ""), (0.82, 0.0))
        pbr["metallicFactor"] = metal
        pbr["roughnessFactor"] = rough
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
    assert abs(mins[1] - FOOT_Z0) < 0.05, f"buried depth {mins[1]:.3f}"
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

    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 34.0
    cam_o = bpy.data.objects.new("Cam", cam_d)
    cam_o.location = Vector((-18.0, 24.0, 10.5))
    cam_o.rotation_euler = (Vector((-0.8, 0.0, 8.8)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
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
    obj = build_church(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    prev = render_preview(obj)
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    print(f"PREVIEW: {prev}")
    print("PP_VINEYARD_CHURCH_FINAL_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
