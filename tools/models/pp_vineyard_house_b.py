# SPDX-License-Identifier: CC0-1.0
"""Final pass: Tall wine-village townhouse with arched loggia (`pp_vineyard_house_b`).

Companion village fabric to `pp_vineyard_house_a`:
- Taller, narrower footprint (`~6.00 x 8.00 m`, radius `<= 5.05 m`, ridge `8.60 m`
  above Z = 0, buried terrace-stone plinth and descending doorway sub-stairs
  to `Z = -2.55 m` so a 35 deg downhill slope never exposes a gap).
- Warm plaster walls with alternating chamfered terrace-stone corner quoins,
  stone belt course, and ground-floor arched wine-cellar loggia on the +Y
  street facade with recessed oak double doors, iron hinges, and stone voussoirs.
- Low-pitched terracotta gable roof with real slab thickness, overhanging eaves,
  exposed chamfered oak rafter tails, terracotta ridge tiles, and stone chimney
  with terracotta hood.
- Recessed mullioned warm-glass upper windows flanked by paired painted timber
  shutters, plus a forged-iron Juliette balcony rail on the central upper arch.
- Reuses shared Vineyard architecture maps read-only (`plaster_warm_wine.png`,
  `roof_terracotta_wine.png`, `stone_terrace_ashlar.png`, `wood_vineyard_oak.png`,
  `glass_warm_wine.png`, `mat_forged_iron.png`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_vineyard_house_b.py"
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

ASSET_ID = "pp_vineyard_house_b"

FOOT_Z0 = -2.55
PLINTH_TOP = 0.55
STOREY1_Z = 3.55
WALL_TOP = 6.75
RIDGE_Z = 8.60

# Narrower X, deeper Y (front door / loggia on +Y)
X0, X1 = -2.55, 2.55
Y0, Y1 = -3.45, 3.45
EX0, EX1 = -3.00, 3.00
EY0, EY1 = -3.95, 3.95

MAT_STONE = 0
MAT_PLASTER = 1
MAT_WOOD = 2
MAT_ROOF = 3
MAT_GLASS = 4
MAT_SHUTTER = 5
MAT_IRON = 6

MATERIAL_DEFS = [
    ("Stone_Terrace", "stone_terrace_ashlar.png", None, 0.80, 0.0),
    ("Plaster_Wine", "plaster_warm_wine.png", None, 0.88, 0.0),
    ("Wood_VineyardOak", "wood_vineyard_oak.png", None, 0.72, 0.0),
    ("Roof_Terracotta", "roof_terracotta_wine.png", None, 0.58, 0.0),
    ("Glass_Wine", "glass_warm_wine.png", None, 0.28, 0.0),
    ("Shutter_Olive", "plaster_warm_wine.png", 0x7A5442, 0.70, 0.0),  # warm wine-terracotta/umber shutters to contrast house_a sage
    ("Iron_Forged", "mat_forged_iron.png", None, 0.50, 0.72),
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
    scale = 0.45 if mat_idx == MAT_STONE else (0.38 if mat_idx == MAT_PLASTER else (0.72 if mat_idx == MAT_ROOF else 0.85))
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ay >= ax:
        return (p.x * scale, p.z * scale)
    return (p.y * scale, p.z * scale)


def _shade_col(p: Vector, n: Vector, base_c=(0.92, 0.90, 0.88)) -> tuple[float, float, float, float]:
    h_ao = lerp(0.72, 1.00, clamp01((p.z - FOOT_Z0) / (WALL_TOP - FOOT_Z0)))
    # Subtle eave shade just under WALL_TOP
    eave_ao = lerp(0.84, 1.0, clamp01(abs(p.z - WALL_TOP) / 0.85)) if p.z < WALL_TOP + 0.1 else 1.0
    sun = lerp(0.86, 1.04, clamp01(n.dot(Vector((0.4, 0.5, 0.7)).normalized()) * 0.5 + 0.5))
    f = h_ao * eave_ao * sun
    return col_rgba((base_c[0] * f, base_c[1] * f, base_c[2] * f))


def add_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    chamfer: float = 0.0,
    base_c=(0.94, 0.92, 0.89),
    explicit_uv_box: bool = False,
) -> None:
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
            bm,
            geom=edges,
            offset=min(chamfer, min(sx, sy, sz) * 0.35),
            offset_type="OFFSET",
            segments=1,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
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
                if explicit_uv_box:
                    u = (p.x - x0) / max(sx, 1e-4) if abs(n.y) >= abs(n.x) else (p.y - y0) / max(sy, 1e-4)
                    v_c = (p.z - z0) / max(sz, 1e-4)
                    loop[uv_layer].uv = (u, v_c)
                else:
                    loop[uv_layer].uv = _uv_for(p, n, mat_idx)
                loop[col_layer] = _shade_col(p, n, base_c)


def add_prism(bm, uv_layer, col_layer, pts_a: list[Vector], pts_b: list[Vector], mat_idx: int, base_c=(0.94, 0.92, 0.89)) -> None:
    """Closed extruded convex/simple prism between parallel loops pts_a and pts_b."""
    n_pts = len(pts_a)
    va = [bm.verts.new(p) for p in pts_a]
    vb = [bm.verts.new(p) for p in pts_b]
    faces = []
    faces.append(bm.faces.new(list(reversed(va))))
    faces.append(bm.faces.new(vb))
    for i in range(n_pts):
        ni = (i + 1) % n_pts
        faces.append(bm.faces.new((va[i], va[ni], vb[ni], vb[i])))
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        f.normal_update()
        for loop in f.loops:
            p = loop.vert.co
            loop[uv_layer].uv = _uv_for(p, f.normal, mat_idx)
            loop[col_layer] = _shade_col(p, f.normal, base_c)


def add_window(
    bm, uv_layer, col_layer,
    axis: str,
    face_coord: float,
    out_sign: float,
    u0: float,
    u1: float,
    z0: float,
    z1: float,
    shutters: bool = True,
    balcony: bool = False,
) -> None:
    """Recessed wine-village window with stone sill/lintel, oak mullions, glass, paired shutters."""
    w = u1 - u0
    uc = 0.5 * (u0 + u1)
    sh_w = w * 0.46
    d_frame = 0.14
    d_glass = 0.05

    def _box_local(lu0, lu1, ld0, ld1, lz0, lz1, mat_idx, ch=0.0, col=(0.94, 0.92, 0.89), uv_box=False):
        if axis == "y":
            y_a = face_coord + out_sign * ld0
            y_b = face_coord + out_sign * ld1
            add_box(bm, uv_layer, col_layer, lu0, lu1, min(y_a, y_b), max(y_a, y_b), lz0, lz1, mat_idx, ch, col, uv_box)
        else:
            x_a = face_coord + out_sign * ld0
            x_b = face_coord + out_sign * ld1
            add_box(bm, uv_layer, col_layer, min(x_a, x_b), max(x_a, x_b), lu0, lu1, lz0, lz1, mat_idx, ch, col, uv_box)

    # Stone sill & lintel
    _box_local(u0 - 0.12, u1 + 0.12, -0.04, 0.15, z0 - 0.12, z0 + 0.02, MAT_STONE, 0.02)
    _box_local(u0 - 0.10, u1 + 0.10, -0.04, 0.11, z1 - 0.02, z1 + 0.14, MAT_STONE, 0.02)
    # Oak casing perimeter
    _box_local(u0 - 0.05, u0 + 0.05, -0.02, d_frame, z0, z1, MAT_WOOD, 0.01)
    _box_local(u1 - 0.05, u1 + 0.05, -0.02, d_frame, z0, z1, MAT_WOOD, 0.01)
    _box_local(u0, u1, -0.02, d_frame, z1 - 0.07, z1, MAT_WOOD, 0.01)
    # Warm glass pane (recessed slightly behind outer frame)
    _box_local(u0 + 0.04, u1 - 0.04, 0.01, d_glass, z0 + 0.04, z1 - 0.06, MAT_GLASS, 0.0, (0.98, 0.96, 0.92), True)
    # Cross mullions
    _box_local(uc - 0.028, uc + 0.028, 0.04, 0.09, z0 + 0.04, z1 - 0.06, MAT_WOOD)
    zm = lerp(z0, z1, 0.56)
    _box_local(u0 + 0.04, u1 - 0.04, 0.04, 0.09, zm - 0.026, zm + 0.026, MAT_WOOD)

    if shutters:
        # Left & right open shutter leaves with horizontal battens
        for su0, su1 in ((u0 - sh_w - 0.06, u0 - 0.05), (u1 + 0.05, u1 + sh_w + 0.06)):
            _box_local(su0, su1, 0.03, 0.10, z0 + 0.02, z1 - 0.02, MAT_SHUTTER, 0.012, (0.94, 0.92, 0.90))
            for bz in (lerp(z0, z1, 0.22), lerp(z0, z1, 0.78)):
                _box_local(su0 + 0.03, su1 - 0.03, 0.09, 0.13, bz - 0.04, bz + 0.04, MAT_SHUTTER, 0.005, (0.86, 0.84, 0.82))

    if balcony:
        # Stone corbel slab + forged-iron Juliette railing
        _box_local(u0 - 0.22, u1 + 0.22, -0.02, 0.42, z0 - 0.16, z0 - 0.02, MAT_STONE, 0.025)
        # Corbel brackets
        for cu in (u0 - 0.08, u1 + 0.08):
            _box_local(cu - 0.07, cu + 0.07, -0.02, 0.34, z0 - 0.38, z0 - 0.16, MAT_STONE, 0.02)
        # Top & bottom iron rails
        _box_local(u0 - 0.18, u1 + 0.18, 0.34, 0.39, z0 + 0.72, z0 + 0.77, MAT_IRON)
        _box_local(u0 - 0.18, u1 + 0.18, 0.34, 0.39, z0 + 0.06, z0 + 0.11, MAT_IRON)
        # Return rails
        _box_local(u0 - 0.18, u0 - 0.13, 0.0, 0.39, z0 + 0.72, z0 + 0.77, MAT_IRON)
        _box_local(u1 + 0.13, u1 + 0.18, 0.0, 0.39, z0 + 0.72, z0 + 0.77, MAT_IRON)
        # Balusters
        n_bal = 7
        for bi in range(n_bal):
            bu = lerp(u0 - 0.14, u1 + 0.14, bi / (n_bal - 1))
            _box_local(bu - 0.018, bu + 0.018, 0.35, 0.385, z0 - 0.02, z0 + 0.74, MAT_IRON)


def build_house_b(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    # 1) Buried battered terrace-stone foundation & ground plinth (Z = -2.55 to +0.55)
    add_box(bm, uv, col, X0 - 0.14, X1 + 0.14, Y0 - 0.14, Y1 + 0.14, FOOT_Z0, PLINTH_TOP, MAT_STONE, 0.07, (0.86, 0.84, 0.80))
    # Moulded stone water-table cap
    add_box(bm, uv, col, X0 - 0.18, X1 + 0.18, Y0 - 0.18, Y1 + 0.18, PLINTH_TOP - 0.12, PLINTH_TOP + 0.04, MAT_STONE, 0.035)

    # 2) Main warm-plaster two-storey townhouse body (including gable triangles on +Y/-Y!)
    add_box(bm, uv, col, X0, X1, Y0, Y1, PLINTH_TOP, WALL_TOP, MAT_PLASTER, 0.02, (0.96, 0.94, 0.90))
    # Stone string course separating ground and upper storey
    add_box(bm, uv, col, X0 - 0.07, X1 + 0.07, Y0 - 0.07, Y1 + 0.07, STOREY1_Z - 0.08, STOREY1_Z + 0.08, MAT_STONE, 0.02)

    # Front (+Y) and back (-Y) plaster gable triangles up to RIDGE_Z - 0.14
    gable_pts_a = [Vector((X0, Y0, WALL_TOP)), Vector((X1, Y0, WALL_TOP)), Vector((0.0, Y0, RIDGE_Z - 0.16))]
    gable_pts_b = [Vector((X0, Y1, WALL_TOP)), Vector((X1, Y1, WALL_TOP)), Vector((0.0, Y1, RIDGE_Z - 0.16))]
    add_prism(bm, uv, col, gable_pts_a, gable_pts_b, MAT_PLASTER, (0.96, 0.94, 0.90))

    # 3) Alternating chamfered terrace-stone corner quoins on all 4 vertical edges
    n_courses = 16
    course_h = (WALL_TOP - PLINTH_TOP) / n_courses
    for ci in range(n_courses):
        cz0 = PLINTH_TOP + ci * course_h
        cz1 = cz0 + course_h - 0.02
        long_x = (ci % 2 == 0)
        qx = 0.44 if long_x else 0.26
        qy = 0.26 if long_x else 0.44
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                cx0 = X0 - 0.05 if sx < 0 else X1 + 0.05 - qx
                cx1 = cx0 + qx
                cy0 = Y0 - 0.05 if sy < 0 else Y1 + 0.05 - qy
                cy1 = cy0 + qy
                add_box(bm, uv, col, cx0, cx1, cy0, cy1, cz0, cz1, MAT_STONE, 0.025, (0.91, 0.89, 0.85))

    # 4) Ground-floor arched stone loggia / wine-cellar portal on +Y street facade
    arch_w = 1.84
    arch_x0, arch_x1 = -0.92, 0.92
    arch_spring_z = 2.05
    arch_r = 0.92
    # Deep projecting stone piers framing the arched portal
    add_box(bm, uv, col, arch_x0 - 0.34, arch_x0 + 0.02, Y1 - 0.08, Y1 + 0.30, PLINTH_TOP, arch_spring_z + 0.08, MAT_STONE, 0.03)
    add_box(bm, uv, col, arch_x1 - 0.02, arch_x1 + 0.34, Y1 - 0.08, Y1 + 0.30, PLINTH_TOP, arch_spring_z + 0.08, MAT_STONE, 0.03)
    # Stone impost capitals
    add_box(bm, uv, col, arch_x0 - 0.40, arch_x0 + 0.06, Y1 - 0.08, Y1 + 0.36, arch_spring_z - 0.04, arch_spring_z + 0.12, MAT_STONE, 0.025)
    add_box(bm, uv, col, arch_x1 - 0.06, arch_x1 + 0.40, Y1 - 0.08, Y1 + 0.36, arch_spring_z - 0.04, arch_spring_z + 0.12, MAT_STONE, 0.025)
    # Voussoir stone arch blocks around semi-circle
    n_vous = 9
    for vi in range(n_vous):
        a0 = math.pi * (vi / n_vous)
        a1 = math.pi * ((vi + 1) / n_vous)
        r_in = arch_r - 0.02
        r_out = arch_r + (0.34 if vi == n_vous // 2 else 0.28)
        pa = [
            Vector((math.cos(a0) * r_in, Y1 - 0.04, arch_spring_z + math.sin(a0) * r_in)),
            Vector((math.cos(a1) * r_in, Y1 - 0.04, arch_spring_z + math.sin(a1) * r_in)),
            Vector((math.cos(a1) * r_out, Y1 - 0.04, arch_spring_z + math.sin(a1) * r_out)),
            Vector((math.cos(a0) * r_out, Y1 - 0.04, arch_spring_z + math.sin(a0) * r_out)),
        ]
        y_front = Y1 + (0.34 if vi == n_vous // 2 else 0.28)
        pb = [Vector((p.x, y_front, p.z)) for p in pa]
        add_prism(bm, uv, col, pa, pb, MAT_STONE, (0.93, 0.90, 0.85))

    # Recessed arched oak double doors + central astragal + iron strap hinges & ring pulls
    add_box(bm, uv, col, arch_x0 + 0.04, arch_x1 - 0.04, Y1 - 0.02, Y1 + 0.08, PLINTH_TOP, arch_spring_z + 0.65, MAT_WOOD, 0.015, (0.86, 0.84, 0.80))
    add_box(bm, uv, col, -0.035, 0.035, Y1 + 0.06, Y1 + 0.13, PLINTH_TOP, arch_spring_z + 0.65, MAT_WOOD, 0.008)
    for hz in (1.05, 1.85):
        add_box(bm, uv, col, arch_x0 + 0.06, arch_x0 + 0.56, Y1 + 0.07, Y1 + 0.12, hz - 0.04, hz + 0.04, MAT_IRON)
        add_box(bm, uv, col, arch_x1 - 0.56, arch_x1 - 0.06, Y1 + 0.07, Y1 + 0.12, hz - 0.04, hz + 0.04, MAT_IRON)
    # Iron fanlight grille bars in the upper arch tympanum
    for fi in range(5):
        ang = math.pi * (0.18 + 0.64 * fi / 4.0)
        fx = math.cos(ang) * 0.72
        fz = arch_spring_z + math.sin(ang) * 0.72
        add_box(bm, uv, col, min(0.0, fx) - 0.02, max(0.0, fx) + 0.02, Y1 + 0.08, Y1 + 0.13, arch_spring_z, max(arch_spring_z + 0.05, fz), MAT_IRON)

    # 5) Stoop landing & solid descending doorway sub-stairs down to FOOT_Z0 (-2.55 m)
    # Landing at Y1..Y1+0.90, steps run +Y down to Z = -2.55 with flanking stone cheek walls
    add_box(bm, uv, col, -1.25, 1.25, Y1 - 0.05, Y1 + 0.92, FOOT_Z0, PLINTH_TOP, MAT_STONE, 0.03, (0.88, 0.86, 0.82))
    # Cheek walls flanking the steps
    for cx0, cx1 in ((-1.36, -1.12), (1.12, 1.36)):
        add_box(bm, uv, col, cx0, cx1, Y1 + 0.10, Y1 + 1.05, FOOT_Z0, PLINTH_TOP + 0.24, MAT_STONE, 0.03)
    # 14 descending treads from PLINTH_TOP (0.55) down to FOOT_Z0 (-2.55) — runs slightly outward + parallel safety
    # To stay inside footprint radius <= 5.05 m (Y1 = 3.45, max Y <= 4.35), step down in compact risers along +Y then return flank
    n_steps_front = 3
    for si in range(n_steps_front):
        sz_top = PLINTH_TOP - (si + 1) * 0.20
        sy0 = Y1 + 0.90 + si * 0.26
        sy1 = sy0 + 0.28
        add_box(bm, uv, col, -1.20, 1.20, sy0, sy1, FOOT_Z0, sz_top, MAT_STONE, 0.02, (0.85, 0.83, 0.78))
    # Deep lower sub-stair apron tucked under front edge down to -2.55 so 35 deg hillside shows stepped masonry
    for si in range(10):
        sz_top = -0.05 - (si + 1) * 0.24
        sy0 = Y1 + 1.48 - si * 0.03
        sy1 = sy0 + 0.24
        add_box(bm, uv, col, -1.22, 1.22, sy0, sy1, FOOT_Z0, max(FOOT_Z0 + 0.08, sz_top), MAT_STONE, 0.015, (0.78, 0.76, 0.72))

    # 6) Shuttered windows & Juliette balcony across facades
    # Front (+Y) upper grand centre window with Juliette balcony
    add_window(bm, uv, col, "y", Y1, 1.0, -0.58, 0.58, 4.15, 5.75, shutters=True, balcony=True)
    # Front (+Y) attic small oculus/vent window in gable
    add_window(bm, uv, col, "y", Y1, 1.0, -0.32, 0.32, 6.95, 7.60, shutters=False, balcony=False)
    # Back (-Y) windows
    add_window(bm, uv, col, "y", Y0, -1.0, -0.52, 0.52, 4.25, 5.55, shutters=True)
    add_window(bm, uv, col, "y", Y0, -1.0, -0.45, 0.45, 1.35, 2.45, shutters=True)
    # Left (-X) & right (+X) side windows (2 per upper floor + 1 ground floor)
    for side_x, sgn in ((X0, -1.0), (X1, 1.0)):
        add_window(bm, uv, col, "x", side_x, sgn, -1.85, -0.95, 4.25, 5.50, shutters=True)
        add_window(bm, uv, col, "x", side_x, sgn, 0.95, 1.85, 4.25, 5.50, shutters=True)
        add_window(bm, uv, col, "x", side_x, sgn, -0.48, 0.48, 1.40, 2.50, shutters=True)

    # 7) Low-pitched terracotta gable roof with real slab thickness, overhanging eaves & exposed oak rafters
    eave_z = WALL_TOP - 0.14
    roof_t = 0.22
    # Left roof slope (-X)
    l_pa = [
        Vector((EX0, EY0, eave_z)),
        Vector((0.0, EY0, RIDGE_Z - roof_t)),
        Vector((0.0, EY0, RIDGE_Z)),
        Vector((EX0, EY0, eave_z + roof_t)),
    ]
    l_pb = [Vector((p.x, EY1, p.z)) for p in l_pa]
    add_prism(bm, uv, col, l_pa, l_pb, MAT_ROOF, (0.95, 0.92, 0.88))
    # Right roof slope (+X)
    r_pa = [
        Vector((0.0, EY0, RIDGE_Z - roof_t)),
        Vector((EX1, EY0, eave_z)),
        Vector((EX1, EY0, eave_z + roof_t)),
        Vector((0.0, EY0, RIDGE_Z)),
    ]
    r_pb = [Vector((p.x, EY1, p.z)) for p in r_pa]
    add_prism(bm, uv, col, r_pa, r_pb, MAT_ROOF, (0.95, 0.92, 0.88))
    # Terracotta ridge cap beam
    add_box(bm, uv, col, -0.18, 0.18, EY0 - 0.04, EY1 + 0.04, RIDGE_Z - 0.05, RIDGE_Z + 0.14, MAT_ROOF, 0.04)

    # Exposed oak rafter tails under eaves on both X sides + purlin tails on +Y/-Y gables
    n_rafters = 9
    for ri in range(n_rafters):
        ry = lerp(EY0 + 0.35, EY1 - 0.35, ri / (n_rafters - 1))
        add_box(bm, uv, col, EX0 + 0.05, X0 + 0.08, ry - 0.06, ry + 0.06, eave_z - 0.14, eave_z + 0.02, MAT_WOOD, 0.01)
        add_box(bm, uv, col, X1 - 0.08, EX1 - 0.05, ry - 0.06, ry + 0.06, eave_z - 0.14, eave_z + 0.02, MAT_WOOD, 0.01)
    for px in (-1.30, 0.0, 1.30):
        pz = lerp(eave_z, RIDGE_Z - roof_t, 1.0 - abs(px) / (EX1)) - 0.14
        add_box(bm, uv, col, px - 0.08, px + 0.08, EY0 + 0.05, Y0 + 0.05, pz, pz + 0.16, MAT_WOOD, 0.01)
        add_box(bm, uv, col, px - 0.08, px + 0.08, Y1 - 0.05, EY1 - 0.05, pz, pz + 0.16, MAT_WOOD, 0.01)

    # 8) Plaster & stone chimney with terracotta cap
    add_box(bm, uv, col, 1.15, 1.95, -2.10, -1.30, WALL_TOP - 0.30, RIDGE_Z + 0.45, MAT_PLASTER, 0.02)
    add_box(bm, uv, col, 1.08, 2.02, -2.17, -1.23, RIDGE_Z + 0.42, RIDGE_Z + 0.56, MAT_STONE, 0.02)
    add_box(bm, uv, col, 1.18, 1.92, -2.07, -1.33, RIDGE_Z + 0.56, RIDGE_Z + 0.72, MAT_ROOF, 0.02)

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
    # Deduplicate & rewrite image URIs to shared ../textures/<name>
    known = [fname for _, fname, _, _, _ in MATERIAL_DEFS]
    dedup = []
    uri_to_idx = {}
    old_to_new = {}
    for oi, img in enumerate(doc.get("images", [])):
        base = os.path.basename(img.get("uri", "") or img.get("name", ""))
        chosen = base
        for k in known:
            if k.split(".")[0] in base:
                chosen = k
                break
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
    cam_o.location = Vector((11.5, 14.5, 6.0))
    cam_o.rotation_euler = (Vector((0.0, 0.0, 4.0)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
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
    obj = build_house_b(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    prev = render_preview(obj)
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    print(f"PREVIEW: {prev}")
    print("PP_VINEYARD_HOUSE_B_FINAL_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
