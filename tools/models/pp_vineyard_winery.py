# SPDX-License-Identifier: CC0-1.0
"""Final pass: Hillside Tuscan wine estate & cantina (`pp_vineyard_winery`).

Signature estate landmark for `vineyard_winery` (contour, stair-toe, balcony,
and mill-race pins) and `vineyard_village`:
- Height `8.20 m` to ridge (`~8.90 m` with stone-and-terracotta chimney),
  footprint `~12.00 x 9.20 m` including tasting pergola (radius `<= 7.60 m`),
  buried battered terrace-stone plinth & descending cellar/terrace sub-stairs
  to `Z = -2.60 m` (`origin_at_base: false`, `lift_m: 0.0`).
- Heavy terrace-stone cellar ground storey (`0..3.35 m`) with deeply recessed
  round-arched stone cellar portal, studded oak double doors & iron straps,
  plus a timber rack holding `4` coopered oak wine barrels banded in forged iron.
- Warm plaster upper tasting/estate storey (`3.35..6.10 m`) with stone corner
  quoins, paired painted olive-sage shuttered windows, low-pitched terracotta
  gable roof with thick overhanging eaves, exposed oak rafters & ridge cap.
- Projecting oak-and-stone tasting pergola draped with **solid opaque sculpted
  grapevine leaf cushions** (`foliage_vine_leaf.png`, zero alpha cards) and
  warm grape accents.
- Reuses shared Vineyard architecture + vine foliage maps read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_vineyard_winery.py"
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

ASSET_ID = "pp_vineyard_winery"

FOOT_Z0 = -2.60
CELLAR_TOP = 3.35
WALL_TOP = 6.10
RIDGE_Z = 8.20

# Main cantina block offset slightly -X so the tasting pergola extends along +X/+Y
X0, X1 = -5.40, 2.60
Y0, Y1 = -3.60, 2.40
EX0, EX1 = -5.95, 3.15
EY0, EY1 = -4.15, 2.95

# Pergola deck on +X/+Y front terrace
PX0, PX1 = 2.50, 5.80
PY0, PY1 = -2.60, 4.30

MAT_STONE = 0
MAT_PLASTER = 1
MAT_WOOD = 2
MAT_ROOF = 3
MAT_GLASS = 4
MAT_SHUTTER = 5
MAT_IRON = 6
MAT_FOLIAGE = 7

MATERIAL_DEFS = [
    ("Stone_Terrace", "stone_terrace_ashlar.png", None, 0.80, 0.0),
    ("Plaster_Wine", "plaster_warm_wine.png", None, 0.88, 0.0),
    ("Wood_VineyardOak", "wood_vineyard_oak.png", None, 0.72, 0.0),
    ("Roof_Terracotta", "roof_terracotta_wine.png", None, 0.58, 0.0),
    ("Glass_Wine", "glass_warm_wine.png", None, 0.28, 0.0),
    ("Shutter_Wine", "plaster_warm_wine.png", 0x5E8A56, 0.70, 0.0),
    ("Iron_Forged", "mat_forged_iron.png", None, 0.48, 0.72),
    ("Leaves_Pergola", "foliage_vine_leaf.png", None, 0.86, 0.0),
]


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r = ((h >> 16) & 0xFF) / 255.0
    g = ((h >> 8) & 0xFF) / 255.0
    b = (h & 0xFF) / 255.0
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def col_rgba(srgb: tuple[float, float, float]) -> tuple[float, float, float, float]:
    return (max(0.64, min(1.0, srgb[0])), max(0.64, min(1.0, srgb[1])), max(0.64, min(1.0, srgb[2])), 1.0)


def make_materials() -> list[bpy.types.Material]:
    mats = []
    loaded: dict[str, bpy.types.Image] = {}
    for mname, fname, tint_hex, rough, metal in MATERIAL_DEFS:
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
        if tint_hex is not None:
            mix_t = nt.nodes.new("ShaderNodeMix")
            mix_t.data_type = "RGBA"
            mix_t.blend_type = "MULTIPLY"
            mix_t.inputs["Factor"].default_value = 1.0
            mix_t.inputs["B"].default_value = hex_lin_rgba(tint_hex)
            nt.links.new(tex.outputs["Color"], mix_t.inputs["A"])
            nt.links.new(mix_t.outputs["Result"], mix_ao.inputs["A"])
        else:
            nt.links.new(tex.outputs["Color"], mix_ao.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix_ao.inputs["B"])
        nt.links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


def _uv_for(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    scale = 0.44 if mat_idx == MAT_STONE else (0.36 if mat_idx == MAT_PLASTER else (0.70 if mat_idx == MAT_ROOF else 0.85))
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ay >= ax:
        return (p.x * scale, p.z * scale)
    return (p.y * scale, p.z * scale)


def _shade_col(p: Vector, n: Vector, base_c=(0.94, 0.92, 0.89)) -> tuple[float, float, float, float]:
    h_ao = lerp(0.72, 1.00, clamp01((p.z - FOOT_Z0) / (RIDGE_Z - FOOT_Z0)))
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


def add_barrel(bm, uv, col, center: Vector, length: float = 1.05, r_end: float = 0.30, r_mid: float = 0.36):
    """Coopered oak wine barrel lying horizontally along +Y with 4 forged-iron hoops."""
    sides = 10
    n_seg = 4
    y0 = center.y - length * 0.5
    rings = []
    for si in range(n_seg + 1):
        t = si / n_seg
        py = y0 + t * length
        bulge = math.sin(math.pi * t)
        rad = lerp(r_end, r_mid, bulge)
        rv = []
        for k in range(sides):
            ang = (k / sides) * math.tau
            rv.append(bm.verts.new((center.x + math.cos(ang) * rad, py, center.z + math.sin(ang) * rad)))
        rings.append(rv)

    c0 = bm.verts.new((center.x, y0, center.z))
    c1 = bm.verts.new((center.x, y0 + length, center.z))
    faces = []
    for si in range(n_seg):
        ra, rb = rings[si], rings[si + 1]
        for k in range(sides):
            nk = (k + 1) % sides
            faces.append(bm.faces.new((ra[k], ra[nk], rb[nk], rb[k])))
    for k in range(sides):
        nk = (k + 1) % sides
        faces.append(bm.faces.new((rings[0][nk], rings[0][k], c0)))
        faces.append(bm.faces.new((rings[-1][k], rings[-1][nk], c1)))
    for f in faces:
        f.material_index = MAT_WOOD
        f.smooth = True
        f.normal_update()
        for loop in f.loops:
            p = loop.vert.co
            loop[uv].uv = _uv_for(p, f.normal, MAT_WOOD)
            loop[col] = _shade_col(p, f.normal, (0.88, 0.84, 0.78))

    # 4 forged-iron hoops proud of the oak staves
    for ht in (0.14, 0.34, 0.66, 0.86):
        hy = y0 + ht * length
        rad = lerp(r_end, r_mid, math.sin(math.pi * ht)) + 0.018
        r_a, r_b = [], []
        for k in range(sides):
            ang = (k / sides) * math.tau
            r_a.append(bm.verts.new((center.x + math.cos(ang) * rad, hy - 0.024, center.z + math.sin(ang) * rad)))
            r_b.append(bm.verts.new((center.x + math.cos(ang) * rad, hy + 0.024, center.z + math.sin(ang) * rad)))
        for k in range(sides):
            nk = (k + 1) % sides
            hf = bm.faces.new((r_a[k], r_a[nk], r_b[nk], r_b[k]))
            hf.material_index = MAT_IRON
            hf.smooth = True
            hf.normal_update()
            for loop in hf.loops:
                loop[uv].uv = (0.5, 0.5)
                loop[col] = col_rgba((0.70, 0.72, 0.75))


def add_window(bm, uv, col, axis: str, face_c: float, sgn: float, u0: float, u1: float, z0: float, z1: float, shutters: bool = True):
    w = u1 - u0
    uc = 0.5 * (u0 + u1)
    sh_w = w * 0.45

    def _bl(lu0, lu1, ld0, ld1, lz0, lz1, mi, col_c=(0.94, 0.92, 0.89), uvb=False):
        if axis == "y":
            ya, yb = face_c + sgn * ld0, face_c + sgn * ld1
            add_box(bm, uv, col, lu0, lu1, min(ya, yb), max(ya, yb), lz0, lz1, mi, 0.0, col_c, uvb)
        else:
            xa, xb = face_c + sgn * ld0, face_c + sgn * ld1
            add_box(bm, uv, col, min(xa, xb), max(xa, xb), lu0, lu1, lz0, lz1, mi, 0.0, col_c, uvb)

    _bl(u0 - 0.12, u1 + 0.12, -0.04, 0.15, z0 - 0.12, z0 + 0.02, MAT_STONE)
    _bl(u0 - 0.10, u1 + 0.10, -0.04, 0.12, z1 - 0.02, z1 + 0.14, MAT_STONE)
    _bl(u0 - 0.04, u0 + 0.05, -0.02, 0.12, z0, z1, MAT_WOOD)
    _bl(u1 - 0.05, u1 + 0.04, -0.02, 0.12, z0, z1, MAT_WOOD)
    _bl(u0 + 0.04, u1 - 0.04, 0.01, 0.06, z0 + 0.04, z1 - 0.04, MAT_GLASS, (0.98, 0.96, 0.90), True)
    _bl(uc - 0.028, uc + 0.028, 0.04, 0.09, z0 + 0.04, z1 - 0.04, MAT_WOOD)
    zm = lerp(z0, z1, 0.54)
    _bl(u0 + 0.04, u1 - 0.04, 0.04, 0.09, zm - 0.026, zm + 0.026, MAT_WOOD)
    if shutters:
        for su0, su1 in ((u0 - sh_w - 0.05, u0 - 0.04), (u1 + 0.04, u1 + sh_w + 0.05)):
            _bl(su0, su1, 0.03, 0.09, z0 + 0.02, z1 - 0.02, MAT_SHUTTER, (0.94, 0.92, 0.90))


def add_pergola_vine_cushion(bm, uv, col, center: Vector, rx: float, ry: float, rz: float, phase: float):
    """Solid opaque sculpted grapevine foliage cushion draping the pergola beams."""
    res = bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    verts = res["verts"]
    vset = set(verts)
    for v in verts:
        p = v.co
        lobe = 1.0 + 0.16 * math.sin(p.x * 3.5 + phase) * math.cos(p.y * 3.2 - phase)
        # Slightly flatter top, scalloped draping skirt on underside
        vz = p.z * rz * (0.75 if p.z > 0 else 1.15) * lobe
        v.co = Vector((center.x + p.x * rx * lobe, center.y + p.y * ry * lobe, center.z + vz))
    sun_dir = Vector((0.40, 0.45, 0.80)).normalized()
    for f in bm.faces:
        if all(v in vset for v in f.verts):
            f.material_index = MAT_FOLIAGE
            f.smooth = True
            f.normal_update()
            for loop in f.loops:
                p = loop.vert.co
                loop[uv].uv = (p.x * 0.65, p.y * 0.65)
                nd = clamp01(f.normal.dot(sun_dir) * 0.5 + 0.5)
                hz = clamp01((p.z - (center.z - rz)) / (2.0 * rz))
                t = clamp01(nd * 0.50 + hz * 0.50)
                loop[col] = col_rgba((lerp(0.64, 0.96, t), lerp(0.70, 0.98, t), lerp(0.62, 0.80, t)))


def build_winery(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    # 1) Battered terrace-stone cellar storey & buried foundation (-2.60 m to +3.35 m)
    add_box(bm, uv, col, X0 - 0.18, X1 + 0.18, Y0 - 0.18, Y1 + 0.18, FOOT_Z0, CELLAR_TOP, MAT_STONE, 0.06, (0.88, 0.86, 0.82))
    # Stone cornice / string course at CELLAR_TOP
    add_box(bm, uv, col, X0 - 0.24, X1 + 0.24, Y0 - 0.24, Y1 + 0.24, CELLAR_TOP - 0.14, CELLAR_TOP + 0.08, MAT_STONE, 0.03)

    # 2) Warm plaster upper tasting storey (3.35 m to 6.10 m) + gable triangles along X
    add_box(bm, uv, col, X0, X1, Y0, Y1, CELLAR_TOP, WALL_TOP, MAT_PLASTER, 0.0, (0.96, 0.94, 0.90))
    yc_b = 0.5 * (Y0 + Y1)
    gable_a = [Vector((X0, Y0, WALL_TOP)), Vector((X0, Y1, WALL_TOP)), Vector((X0, yc_b, RIDGE_Z - 0.16))]
    gable_b = [Vector((X1, Y0, WALL_TOP)), Vector((X1, Y1, WALL_TOP)), Vector((X1, yc_b, RIDGE_Z - 0.16))]
    add_prism(bm, uv, col, gable_a, gable_b, MAT_PLASTER, (0.96, 0.94, 0.90))

    # Corner stone quoins on upper plaster storey
    for ci in range(7):
        z0 = CELLAR_TOP + ci * ((WALL_TOP - CELLAR_TOP) / 7.0)
        z1 = z0 + ((WALL_TOP - CELLAR_TOP) / 7.0) - 0.02
        qx = 0.46 if ci % 2 == 0 else 0.26
        qy = 0.26 if ci % 2 == 0 else 0.46
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                cx0 = X0 - 0.05 if sx < 0 else X1 + 0.05 - qx
                cy0 = Y0 - 0.05 if sy < 0 else Y1 + 0.05 - qy
                add_box(bm, uv, col, cx0, cx0 + qx, cy0, cy0 + qy, z0, z1, MAT_STONE, 0.0, (0.90, 0.88, 0.84))

    # 3) Deeply recessed arched stone cellar portal on +Y facade
    cx_p = -2.20
    pw = 2.30
    px0, px1 = cx_p - pw * 0.5, cx_p + pw * 0.5
    spring_z = 1.95
    add_box(bm, uv, col, px0 - 0.36, px0 + 0.04, Y1 - 0.04, Y1 + 0.38, 0.0, spring_z + 0.10, MAT_STONE, 0.03)
    add_box(bm, uv, col, px1 - 0.04, px1 + 0.36, Y1 - 0.04, Y1 + 0.38, 0.0, spring_z + 0.10, MAT_STONE, 0.03)
    for vi in range(9):
        a0 = math.pi * (vi / 9.0)
        a1 = math.pi * ((vi + 1) / 9.0)
        r_in, r_out = pw * 0.5 - 0.02, pw * 0.5 + (0.38 if vi == 4 else 0.30)
        pa = [
            Vector((cx_p + math.cos(a0) * r_in, Y1, spring_z + math.sin(a0) * r_in)),
            Vector((cx_p + math.cos(a1) * r_in, Y1, spring_z + math.sin(a1) * r_in)),
            Vector((cx_p + math.cos(a1) * r_out, Y1, spring_z + math.sin(a1) * r_out)),
            Vector((cx_p + math.cos(a0) * r_out, Y1, spring_z + math.sin(a0) * r_out)),
        ]
        yf = Y1 + (0.42 if vi == 4 else 0.34)
        add_prism(bm, uv, col, pa, [Vector((p.x, yf, p.z)) for p in pa], MAT_STONE, (0.93, 0.90, 0.85))
    # Heavy oak cellar double doors + iron straps & ring pulls
    add_box(bm, uv, col, px0 + 0.04, px1 - 0.04, Y1 + 0.02, Y1 + 0.14, 0.0, spring_z + 0.85, MAT_WOOD, 0.0, (0.84, 0.80, 0.75))
    add_box(bm, uv, col, cx_p - 0.04, cx_p + 0.04, Y1 + 0.12, Y1 + 0.19, 0.0, spring_z + 0.85, MAT_WOOD)
    for hz in (0.75, 1.65):
        add_box(bm, uv, col, px0 + 0.08, px0 + 0.72, Y1 + 0.13, Y1 + 0.18, hz - 0.045, hz + 0.045, MAT_IRON)
        add_box(bm, uv, col, px1 - 0.72, px1 - 0.08, Y1 + 0.13, Y1 + 0.18, hz - 0.045, hz + 0.045, MAT_IRON)

    # Cellar doorway stone apron & descending sub-stairs down to FOOT_Z0 (-2.60 m)
    add_box(bm, uv, col, px0 - 0.55, px1 + 0.55, Y1 + 0.04, Y1 + 1.05, FOOT_Z0, 0.18, MAT_STONE, 0.03, (0.86, 0.84, 0.80))
    for si in range(9):
        sz_top = 0.06 - (si + 1) * 0.28
        sy0 = Y1 + 1.02 + si * 0.06
        add_box(bm, uv, col, px0 - 0.45, px1 + 0.45, sy0, sy0 + 0.26, FOOT_Z0, max(FOOT_Z0 + 0.08, sz_top), MAT_STONE, 0.0, (0.80, 0.78, 0.74))

    # 4) Rack of 4 coopered oak wine barrels with iron hoops beside the cellar arch (+Y terrace)
    # Stone terrace plinth supporting the barrel rack (buried to FOOT_Z0)
    add_box(bm, uv, col, -0.35, 2.55, Y1 + 0.05, Y1 + 1.80, FOOT_Z0, 0.16, MAT_STONE, 0.03)
    # Timber chock rails
    for cy_ch in (Y1 + 0.55, Y1 + 1.25):
        add_box(bm, uv, col, -0.15, 2.35, cy_ch - 0.08, cy_ch + 0.08, 0.14, 0.30, MAT_WOOD)
    # Lower 3 barrels + 1 top barrel stacked pyramid-style
    add_barrel(bm, uv, col, Vector((0.35, Y1 + 0.90, 0.62)))
    add_barrel(bm, uv, col, Vector((1.15, Y1 + 0.90, 0.62)))
    add_barrel(bm, uv, col, Vector((1.95, Y1 + 0.90, 0.62)))
    add_barrel(bm, uv, col, Vector((0.75, Y1 + 0.90, 1.26)))

    # 5) Upper storey shuttered windows on all 4 facades
    for ux in (-4.00, -1.40, 1.20):
        add_window(bm, uv, col, "y", Y1, 1.0, ux - 0.52, ux + 0.52, 4.05, 5.35, shutters=True)
        add_window(bm, uv, col, "y", Y0, -1.0, ux - 0.52, ux + 0.52, 4.05, 5.35, shutters=True)
    add_window(bm, uv, col, "x", X0, -1.0, -1.60, -0.60, 4.05, 5.35, shutters=True)
    add_window(bm, uv, col, "x", X0, -1.0, 0.40, 1.40, 4.05, 5.35, shutters=True)
    add_window(bm, uv, col, "x", X1, 1.0, -1.10, -0.10, 4.05, 5.35, shutters=True)

    # 6) Low-pitched terracotta gable roof along X with thick eaves, exposed rafters & chimney
    eave_z = WALL_TOP - 0.14
    roof_t = 0.24
    # Front (+Y) roof slope
    f_pa = [
        Vector((EX0, yc_b, RIDGE_Z - roof_t)),
        Vector((EX0, EY1, eave_z)),
        Vector((EX0, EY1, eave_z + roof_t)),
        Vector((EX0, yc_b, RIDGE_Z)),
    ]
    add_prism(bm, uv, col, f_pa, [Vector((EX1, p.y, p.z)) for p in f_pa], MAT_ROOF, (0.95, 0.92, 0.88))
    # Back (-Y) roof slope
    b_pa = [
        Vector((EX0, EY0, eave_z)),
        Vector((EX0, yc_b, RIDGE_Z - roof_t)),
        Vector((EX0, yc_b, RIDGE_Z)),
        Vector((EX0, EY0, eave_z + roof_t)),
    ]
    add_prism(bm, uv, col, b_pa, [Vector((EX1, p.y, p.z)) for p in b_pa], MAT_ROOF, (0.95, 0.92, 0.88))
    add_box(bm, uv, col, EX0 - 0.04, EX1 + 0.04, yc_b - 0.20, yc_b + 0.20, RIDGE_Z - 0.04, RIDGE_Z + 0.16, MAT_ROOF, 0.04)
    for ri in range(10):
        rx = lerp(EX0 + 0.45, EX1 - 0.45, ri / 9.0)
        add_box(bm, uv, col, rx - 0.07, rx + 0.07, EY0 + 0.05, Y0 + 0.06, eave_z - 0.15, eave_z + 0.02, MAT_WOOD)
        add_box(bm, uv, col, rx - 0.07, rx + 0.07, Y1 - 0.06, EY1 - 0.05, eave_z - 0.15, eave_z + 0.02, MAT_WOOD)

    # Stone & plaster winery chimney
    add_box(bm, uv, col, -4.40, -3.55, -2.50, -1.65, WALL_TOP - 0.20, RIDGE_Z + 0.55, MAT_PLASTER)
    add_box(bm, uv, col, -4.48, -3.47, -2.58, -1.57, RIDGE_Z + 0.50, RIDGE_Z + 0.66, MAT_STONE, 0.02)
    add_box(bm, uv, col, -4.38, -3.57, -2.48, -1.67, RIDGE_Z + 0.66, RIDGE_Z + 0.84, MAT_ROOF, 0.02)

    # 7) Projecting timber tasting PERGOLA on +X/+Y terrace with solid opaque vine leaf cushions!
    # Buried terrace stone floor deck under the pergola (down to FOOT_Z0 = -2.60 m)
    add_box(bm, uv, col, PX0 - 0.10, PX1 + 0.10, PY0 - 0.10, PY1 + 0.10, FOOT_Z0, 0.20, MAT_STONE, 0.04, (0.88, 0.86, 0.82))
    # Descending pergola terrace steps on +Y
    for si in range(9):
        sz_top = 0.08 - (si + 1) * 0.28
        sy0 = PY1 + 0.04 + si * 0.06
        add_box(bm, uv, col, PX0 + 0.35, PX1 - 0.35, sy0, sy0 + 0.26, FOOT_Z0, max(FOOT_Z0 + 0.08, sz_top), MAT_STONE, 0.0, (0.80, 0.78, 0.74))

    # Stone plinth pedestals + oak pergola columns
    perg_z = 3.25
    col_xs = (PX0 + 0.22, PX1 - 0.22)
    col_ys = (PY0 + 0.22, 0.85, PY1 - 0.22)
    for cx_p2 in col_xs:
        for cy_p2 in col_ys:
            add_box(bm, uv, col, cx_p2 - 0.20, cx_p2 + 0.20, cy_p2 - 0.20, cy_p2 + 0.20, 0.18, 0.72, MAT_STONE, 0.025)
            add_box(bm, uv, col, cx_p2 - 0.11, cx_p2 + 0.11, cy_p2 - 0.11, cy_p2 + 0.11, 0.70, perg_z, MAT_WOOD)
    # Main longitudinal oak beams + cross purlins
    for cx_p2 in col_xs:
        add_box(bm, uv, col, cx_p2 - 0.13, cx_p2 + 0.13, PY0 - 0.18, PY1 + 0.18, perg_z - 0.02, perg_z + 0.22, MAT_WOOD)
    for ri in range(8):
        ry = lerp(PY0 - 0.05, PY1 + 0.05, ri / 7.0)
        add_box(bm, uv, col, PX0 - 0.20, PX1 + 0.22, ry - 0.07, ry + 0.07, perg_z + 0.18, perg_z + 0.34, MAT_WOOD)

    # Lush solid opaque grapevine cushions crowning & draping the pergola (zero alpha cards!)
    cushions = [
        (3.40, -1.60, perg_z + 0.44, 1.35, 1.30, 0.42, 0.4),
        (4.75, -0.80, perg_z + 0.48, 1.25, 1.35, 0.45, 1.6),
        (3.60, 0.65, perg_z + 0.50, 1.40, 1.45, 0.46, 2.8),
        (4.85, 1.55, perg_z + 0.46, 1.30, 1.35, 0.44, 4.1),
        (3.65, 2.85, perg_z + 0.48, 1.35, 1.40, 0.45, 5.2),
        (4.80, 3.45, perg_z + 0.42, 1.20, 1.15, 0.40, 6.4),
    ]
    for cx_c, cy_c, cz_c, rx, ry, rz, ph in cushions:
        add_pergola_vine_cushion(bm, uv, col, Vector((cx_c, cy_c, cz_c)), rx, ry, rz, ph)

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

    bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 35.0
    cam_o = bpy.data.objects.new("Cam", cam_d)
    cam_o.location = Vector((14.5, 16.5, 7.0))
    cam_o.rotation_euler = (Vector((0.2, 0.2, 3.8)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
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
    obj = build_winery(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    prev = render_preview(obj)
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    print(f"PREVIEW: {prev}")
    print("PP_VINEYARD_WINERY_FINAL_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
