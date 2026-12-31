# SPDX-License-Identifier: CC0-1.0
"""Final pass: Tuscan hillside descent chapel (`pp_vineyard_chapel`).

Act 5 hero landmark on the chapel bend of Vineyard Terraces:
- Height `9.40 m` to the bell-cote cap (`~10.10 m` to wrought-iron cross finial),
  footprint `~8.20 x 6.40 m` (radius `<= 5.40 m`), buried battered terrace-stone
  plinth & descending entrance sub-stairs to `Z = -2.60 m` (`origin_at_base: false`,
  `lift_m: 0.0`).
- Warm plaster nave with recessed semi-circular sanctuary apse on `-Y`, battered
  stone foundation & corner quoins, low-pitched terracotta gable roof with real
  slab thickness, exposed oak rafters, and terracotta ridge cap.
- Iconic squat open arched Tuscan **bell-cote** rising above the front (`+Y`)
  gable with two stone piers, arched bell opening, hanging bronze/iron bell on
  an oak yoke, terracotta coping cap, and wrought-iron cross (`lum >= 0.18`).
- Deeply recessed round-arched stone front portal with oak double doors, iron
  hinge straps, circular rose oculus above, recessed arched nave windows, stone
  entry stoop with cheek walls & descending sub-stairs.
- Reuses shared Vineyard architecture maps read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_vineyard_chapel.py"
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

ASSET_ID = "pp_vineyard_chapel"

FOOT_Z0 = -2.60
PLINTH_TOP = 0.65
WALL_TOP = 4.90
RIDGE_Z = 6.75
COTE_TOP = 9.40

# Nave along Y: front portal on +Y, apse on -Y
X0, X1 = -2.80, 2.80
Y0, Y1 = -3.10, 3.20
EX0, EX1 = -3.28, 3.28
EY0, EY1 = -3.50, 3.62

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
    scale = 0.45 if mat_idx == MAT_STONE else (0.38 if mat_idx == MAT_PLASTER else (0.72 if mat_idx == MAT_ROOF else 0.85))
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ay >= ax:
        return (p.x * scale, p.z * scale)
    return (p.y * scale, p.z * scale)


def _shade_col(p: Vector, n: Vector, base_c=(0.94, 0.92, 0.89)) -> tuple[float, float, float, float]:
    h_ao = lerp(0.72, 1.00, clamp01((p.z - FOOT_Z0) / (COTE_TOP - FOOT_Z0)))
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


def add_apse(bm, uv, col):
    """Semi-circular rear sanctuary apse on -Y with conical terracotta roof."""
    cy = Y0
    rad = 1.65
    segs = 10
    z_top = 4.05
    # Buried stone plinth cylinder + plaster drum
    for z0, z1, r_mod, mat_i in ((FOOT_Z0, PLINTH_TOP, 1.06, MAT_STONE), (PLINTH_TOP, z_top, 1.0, MAT_PLASTER)):
        r = rad * r_mod
        pts_bot = [Vector((math.cos(math.pi + math.pi * i / segs) * r, cy + math.sin(math.pi + math.pi * i / segs) * r, z0)) for i in range(segs + 1)]
        pts_top = [Vector((p.x, p.y, z1)) for p in pts_bot]
        # Close semi-circle along back wall
        add_prism(bm, uv, col, pts_bot, pts_top, mat_i)
    # Conical terracotta half-roof over apse
    r_eave = rad + 0.34
    apex = bm.verts.new((0.0, cy + 0.05, z_top + 1.05))
    center_bot = bm.verts.new((0.0, cy + 0.05, z_top - 0.06))
    ring_top = []
    ring_bot = []
    for i in range(segs + 1):
        ang = math.pi + math.pi * (i / segs)
        px = math.cos(ang) * r_eave
        py = cy + math.sin(ang) * r_eave
        ring_top.append(bm.verts.new((px, py, z_top + 0.14)))
        ring_bot.append(bm.verts.new((px, py, z_top - 0.06)))
    faces = []
    for i in range(segs):
        faces.append(bm.faces.new((ring_top[i], ring_top[i + 1], apex)))
        faces.append(bm.faces.new((ring_bot[i + 1], ring_bot[i], center_bot)))
        faces.append(bm.faces.new((ring_bot[i], ring_bot[i + 1], ring_top[i + 1], ring_top[i])))
    for f in faces:
        f.material_index = MAT_ROOF
        f.smooth = True
        f.normal_update()
        for loop in f.loops:
            p = loop.vert.co
            loop[uv].uv = _uv_for(p, f.normal, MAT_ROOF)
            loop[col] = _shade_col(p, f.normal, (0.95, 0.92, 0.88))


def add_arched_side_window(bm, uv, col, side_x: float, sgn: float, y_c: float, z0: float, z1: float):
    w = 0.72
    u0, u1 = y_c - w * 0.5, y_c + w * 0.5
    # Stone sill & surround
    xa = side_x - sgn * 0.04
    xb = side_x + sgn * 0.16
    add_box(bm, uv, col, min(xa, xb), max(xa, xb), u0 - 0.12, u1 + 0.12, z0 - 0.12, z0 + 0.02, MAT_STONE, 0.02)
    add_box(bm, uv, col, min(xa, xb), max(xa, xb), u0 - 0.08, u0 + 0.04, z0, z1, MAT_STONE, 0.015)
    add_box(bm, uv, col, min(xa, xb), max(xa, xb), u1 - 0.04, u1 + 0.08, z0, z1, MAT_STONE, 0.015)
    add_box(bm, uv, col, min(xa, xb), max(xa, xb), u0 - 0.08, u1 + 0.08, z1 - 0.02, z1 + 0.14, MAT_STONE, 0.02)
    # Recessed warm stained/amber glass + oak mullions
    ga = side_x + sgn * 0.01
    gb = side_x + sgn * 0.07
    add_box(bm, uv, col, min(ga, gb), max(ga, gb), u0 + 0.04, u1 - 0.04, z0 + 0.03, z1 - 0.02, MAT_GLASS, 0.0, (0.98, 0.95, 0.90), True)
    ma = side_x + sgn * 0.05
    mb = side_x + sgn * 0.10
    add_box(bm, uv, col, min(ma, mb), max(ma, mb), y_c - 0.025, y_c + 0.025, z0 + 0.03, z1 - 0.02, MAT_WOOD)
    add_box(bm, uv, col, min(ma, mb), max(ma, mb), u0 + 0.04, u1 - 0.04, lerp(z0, z1, 0.55) - 0.025, lerp(z0, z1, 0.55) + 0.025, MAT_WOOD)


def build_chapel(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    # 1) Battered terrace-stone foundation & plinth down to FOOT_Z0 (-2.60 m)
    add_box(bm, uv, col, X0 - 0.22, X1 + 0.22, Y0 - 0.18, Y1 + 0.18, FOOT_Z0, PLINTH_TOP, MAT_STONE, 0.08, (0.86, 0.84, 0.80))
    add_box(bm, uv, col, X0 - 0.26, X1 + 0.26, Y0 - 0.22, Y1 + 0.22, PLINTH_TOP - 0.14, PLINTH_TOP + 0.04, MAT_STONE, 0.04)

    # 2) Plaster nave + gable prism + rear sanctuary apse
    add_box(bm, uv, col, X0, X1, Y0, Y1, PLINTH_TOP, WALL_TOP, MAT_PLASTER, 0.02, (0.96, 0.94, 0.90))
    gable_a = [Vector((X0, Y0, WALL_TOP)), Vector((X1, Y0, WALL_TOP)), Vector((0.0, Y0, RIDGE_Z - 0.14))]
    gable_b = [Vector((X0, Y1, WALL_TOP)), Vector((X1, Y1, WALL_TOP)), Vector((0.0, Y1, RIDGE_Z - 0.14))]
    add_prism(bm, uv, col, gable_a, gable_b, MAT_PLASTER, (0.96, 0.94, 0.90))
    add_apse(bm, uv, col)

    # Alternating corner stone quoins
    n_q = 12
    qh = (WALL_TOP - PLINTH_TOP) / n_q
    for ci in range(n_q):
        z0 = PLINTH_TOP + ci * qh
        z1 = z0 + qh - 0.02
        qx = 0.46 if ci % 2 == 0 else 0.26
        qy = 0.26 if ci % 2 == 0 else 0.46
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                cx0 = X0 - 0.06 if sx < 0 else X1 + 0.06 - qx
                cy0 = Y0 - 0.06 if sy < 0 else Y1 + 0.06 - qy
                add_box(bm, uv, col, cx0, cx0 + qx, cy0, cy0 + qy, z0, z1, MAT_STONE, 0.025, (0.90, 0.88, 0.84))

    # Side buttresses (2 per flank for strong hillside silhouette)
    for sx in (-1.0, 1.0):
        for by in (-1.20, 1.20):
            bx0 = X0 - 0.48 if sx < 0 else X1 - 0.04
            bx1 = X0 + 0.04 if sx < 0 else X1 + 0.48
            add_box(bm, uv, col, bx0, bx1, by - 0.26, by + 0.26, FOOT_Z0, 3.30, MAT_STONE, 0.04, (0.88, 0.86, 0.82))

    # 3) Deeply recessed round-arched stone front portal (+Y) with oak doors & iron straps
    dw = 1.66
    dx0, dx1 = -dw * 0.5, dw * 0.5
    spring_z = 2.35
    add_box(bm, uv, col, dx0 - 0.34, dx0 + 0.02, Y1 - 0.08, Y1 + 0.34, PLINTH_TOP, spring_z + 0.08, MAT_STONE, 0.03)
    add_box(bm, uv, col, dx1 - 0.02, dx1 + 0.34, Y1 - 0.08, Y1 + 0.34, PLINTH_TOP, spring_z + 0.08, MAT_STONE, 0.03)
    # Portal voussoir arch
    n_v = 9
    for vi in range(n_v):
        a0 = math.pi * (vi / n_v)
        a1 = math.pi * ((vi + 1) / n_v)
        r_in = dw * 0.5 - 0.02
        r_out = dw * 0.5 + (0.34 if vi == 4 else 0.28)
        pa = [
            Vector((math.cos(a0) * r_in, Y1 - 0.04, spring_z + math.sin(a0) * r_in)),
            Vector((math.cos(a1) * r_in, Y1 - 0.04, spring_z + math.sin(a1) * r_in)),
            Vector((math.cos(a1) * r_out, Y1 - 0.04, spring_z + math.sin(a1) * r_out)),
            Vector((math.cos(a0) * r_out, Y1 - 0.04, spring_z + math.sin(a0) * r_out)),
        ]
        yf = Y1 + (0.36 if vi == 4 else 0.30)
        add_prism(bm, uv, col, pa, [Vector((p.x, yf, p.z)) for p in pa], MAT_STONE, (0.93, 0.90, 0.85))

    # Oak double doors + decorative iron hinge straps
    add_box(bm, uv, col, dx0 + 0.04, dx1 - 0.04, Y1 - 0.02, Y1 + 0.09, PLINTH_TOP, spring_z + 0.60, MAT_WOOD, 0.015, (0.85, 0.82, 0.78))
    add_box(bm, uv, col, -0.04, 0.04, Y1 + 0.07, Y1 + 0.14, PLINTH_TOP, spring_z + 0.60, MAT_WOOD, 0.008)
    for hz in (1.15, 1.95):
        add_box(bm, uv, col, dx0 + 0.08, dx0 + 0.58, Y1 + 0.08, Y1 + 0.13, hz - 0.04, hz + 0.04, MAT_IRON)
        add_box(bm, uv, col, dx1 - 0.58, dx1 - 0.08, Y1 + 0.08, Y1 + 0.13, hz - 0.04, hz + 0.04, MAT_IRON)

    # Circular stone rose oculus above portal (+Y)
    oc_z = 4.60
    add_cylinder(bm, uv, col, Vector((0.0, Y1 - 0.02, oc_z)), Vector((0.0, Y1 + 0.22, oc_z)), 0.70, 0.70, 12, MAT_STONE)
    add_cylinder(bm, uv, col, Vector((0.0, Y1 + 0.02, oc_z)), Vector((0.0, Y1 + 0.24, oc_z)), 0.50, 0.50, 12, MAT_GLASS, (0.98, 0.95, 0.88))
    # Cross spoke bars in oculus
    add_box(bm, uv, col, -0.50, 0.50, Y1 + 0.22, Y1 + 0.27, oc_z - 0.03, oc_z + 0.03, MAT_STONE)
    add_box(bm, uv, col, -0.03, 0.03, Y1 + 0.22, Y1 + 0.27, oc_z - 0.50, oc_z + 0.50, MAT_STONE)

    # Recessed side nave windows (2 per side)
    for sx, sgn in ((X0, -1.0), (X1, 1.0)):
        add_arched_side_window(bm, uv, col, sx, sgn, -2.05, 2.00, 3.45)
        add_arched_side_window(bm, uv, col, sx, sgn, 0.00, 2.00, 3.45)
        add_arched_side_window(bm, uv, col, sx, sgn, 2.05, 2.00, 3.45)

    # 4) Entry stoop, flanking stone cheek walls & descending sub-stairs to FOOT_Z0 (-2.60 m)
    add_box(bm, uv, col, -1.35, 1.35, Y1 - 0.04, Y1 + 0.88, FOOT_Z0, PLINTH_TOP, MAT_STONE, 0.03, (0.88, 0.86, 0.82))
    for cx0, cx1 in ((-1.48, -1.22), (1.22, 1.48)):
        add_box(bm, uv, col, cx0, cx1, Y1 + 0.05, Y1 + 1.05, FOOT_Z0, PLINTH_TOP + 0.28, MAT_STONE, 0.03)
    for si in range(3):
        sz_top = PLINTH_TOP - (si + 1) * 0.21
        sy0 = Y1 + 0.86 + si * 0.26
        add_box(bm, uv, col, -1.28, 1.28, sy0, sy0 + 0.28, FOOT_Z0, sz_top, MAT_STONE, 0.02, (0.85, 0.83, 0.78))
    for si in range(10):
        sz_top = 0.02 - (si + 1) * 0.25
        sy0 = Y1 + 1.42 - si * 0.03
        add_box(bm, uv, col, -1.30, 1.30, sy0, sy0 + 0.24, FOOT_Z0, max(FOOT_Z0 + 0.08, sz_top), MAT_STONE, 0.015, (0.78, 0.76, 0.72))

    # 5) Terracotta gable roof with thick overhanging eaves & exposed oak rafters
    eave_z = WALL_TOP - 0.14
    roof_t = 0.22
    l_pa = [
        Vector((EX0, EY0, eave_z)),
        Vector((0.0, EY0, RIDGE_Z - roof_t)),
        Vector((0.0, EY0, RIDGE_Z)),
        Vector((EX0, EY0, eave_z + roof_t)),
    ]
    add_prism(bm, uv, col, l_pa, [Vector((p.x, EY1, p.z)) for p in l_pa], MAT_ROOF, (0.95, 0.92, 0.88))
    r_pa = [
        Vector((0.0, EY0, RIDGE_Z - roof_t)),
        Vector((EX1, EY0, eave_z)),
        Vector((EX1, EY0, eave_z + roof_t)),
        Vector((0.0, EY0, RIDGE_Z)),
    ]
    add_prism(bm, uv, col, r_pa, [Vector((p.x, EY1, p.z)) for p in r_pa], MAT_ROOF, (0.95, 0.92, 0.88))
    add_box(bm, uv, col, -0.18, 0.18, EY0 - 0.04, EY1 + 0.04, RIDGE_Z - 0.04, RIDGE_Z + 0.14, MAT_ROOF, 0.04)
    for ri in range(8):
        ry = lerp(EY0 + 0.35, EY1 - 0.35, ri / 7.0)
        add_box(bm, uv, col, EX0 + 0.04, X0 + 0.06, ry - 0.06, ry + 0.06, eave_z - 0.14, eave_z + 0.02, MAT_WOOD, 0.01)
        add_box(bm, uv, col, X1 - 0.06, EX1 - 0.04, ry - 0.06, ry + 0.06, eave_z - 0.14, eave_z + 0.02, MAT_WOOD, 0.01)

    # 6) Iconic Tuscan squat open bell-cote rising from front gable (+Y) up to COTE_TOP = 9.40 m
    cote_y0, cote_y1 = Y1 - 0.72, Y1 + 0.08
    # Bell-cote plinth collar sitting astride the front gable ridge
    add_box(bm, uv, col, -1.30, 1.30, cote_y0, cote_y1, RIDGE_Z - 0.75, RIDGE_Z + 0.25, MAT_PLASTER, 0.03)
    add_box(bm, uv, col, -1.38, 1.38, cote_y0 - 0.06, cote_y1 + 0.06, RIDGE_Z + 0.22, RIDGE_Z + 0.38, MAT_STONE, 0.03)
    # Left & right open belfry piers
    add_box(bm, uv, col, -1.16, -0.62, cote_y0 + 0.04, cote_y1 - 0.04, RIDGE_Z + 0.36, 8.65, MAT_PLASTER, 0.03)
    add_box(bm, uv, col, 0.62, 1.16, cote_y0 + 0.04, cote_y1 - 0.04, RIDGE_Z + 0.36, 8.65, MAT_PLASTER, 0.03)
    # Stone quoins & cornice cap of bell-cote
    add_box(bm, uv, col, -1.24, -0.58, cote_y0, cote_y1, 8.48, 8.68, MAT_STONE, 0.025)
    add_box(bm, uv, col, 0.58, 1.24, cote_y0, cote_y1, 8.48, 8.68, MAT_STONE, 0.025)
    # Arch lintel & small terracotta gable cap over bell-cote reaching COTE_TOP = 9.40 m
    add_box(bm, uv, col, -1.24, 1.24, cote_y0, cote_y1, 8.66, 8.95, MAT_PLASTER, 0.02)
    cote_cap_a = [
        Vector((-1.42, cote_y0 - 0.14, 8.90)),
        Vector((1.42, cote_y0 - 0.14, 8.90)),
        Vector((0.0, cote_y0 - 0.14, COTE_TOP)),
    ]
    add_prism(bm, uv, col, cote_cap_a, [Vector((p.x, cote_y1 + 0.14, p.z)) for p in cote_cap_a], MAT_ROOF, (0.96, 0.92, 0.88))

    # Oak bell yoke & sculpted bronze/iron chapel bell suspended inside the open arch
    yc = 0.5 * (cote_y0 + cote_y1)
    add_box(bm, uv, col, -0.66, 0.66, yc - 0.09, yc + 0.09, 8.32, 8.48, MAT_WOOD, 0.02)
    # Bell crown, waist, and flared lip
    add_cylinder(bm, uv, col, Vector((0.0, yc, 8.34)), Vector((0.0, yc, 8.05)), 0.18, 0.24, 10, MAT_IRON, (0.82, 0.78, 0.70))
    add_cylinder(bm, uv, col, Vector((0.0, yc, 8.06)), Vector((0.0, yc, 7.62)), 0.24, 0.42, 10, MAT_IRON, (0.86, 0.80, 0.70))
    add_cylinder(bm, uv, col, Vector((0.0, yc, 7.64)), Vector((0.0, yc, 7.48)), 0.07, 0.09, 8, MAT_IRON, (0.76, 0.74, 0.72))

    # Wrought-iron cross finial crowning the bell-cote
    add_box(bm, uv, col, -0.04, 0.04, yc - 0.04, yc + 0.04, COTE_TOP - 0.05, COTE_TOP + 0.78, MAT_IRON, 0.008, (0.76, 0.78, 0.80))
    add_box(bm, uv, col, -0.28, 0.28, yc - 0.035, yc + 0.035, COTE_TOP + 0.46, COTE_TOP + 0.54, MAT_IRON, 0.008, (0.76, 0.78, 0.80))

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

    bpy.ops.mesh.primitive_plane_add(size=50.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 35.0
    cam_o = bpy.data.objects.new("Cam", cam_d)
    cam_o.location = Vector((12.5, 15.0, 6.2))
    cam_o.rotation_euler = (Vector((0.0, 0.0, 4.4)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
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
    obj = build_chapel(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    prev = render_preview(obj)
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    print(f"PREVIEW: {prev}")
    print("PP_VINEYARD_CHAPEL_FINAL_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
