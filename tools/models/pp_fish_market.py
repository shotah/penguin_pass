# SPDX-License-Identifier: CC0-1.0
"""Final pass for `pp_fish_market` — covered fish hall on the west quay.

Harbour kit (`docs/courses/harbour-kit.md`) owns this mesh. The draft blocked
the silhouette, buried plinth, and open quay-facing bays. This final pass
adds wall openings with lintels, chamfered posts with iron shoes, roof
rafters / ridge / gutter, hanging rails and stall curb, stair cheeks, and a
worn plinth so the mesh reads as a covered fish hall, not a picnic shelter.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Open market bays face Blender `+Y` (glTF `-Z`), toward the quay.
- Brick rear wall with a service door faces Blender `-Y`.
- Plan about 18.0 m along the quay (X) by 12.4 m deep (Y).
- Ridge 9.80 m above Z = 0. Buried plinth and entry sub-stairs close at
  Z = -1.60 m (`origin_at_base: false`, `lift_m: 0.0`).
- Reuses warehouse maps read-only: `stone_harbour_brick.png`,
  `stone_harbour_quay.png`, `wood_harbour_timber.png`,
  `roof_harbour_corrugated.png`, plus `mat_forged_iron.png` and
  `street_lamp_glass.png`. Authors no new textures.
- Smooth shading, COLOR_0 floors, CC0.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fish_market.py"
"""

from __future__ import annotations

from collections import defaultdict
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

ASSET_ID = "pp_fish_market"
FOOT_Z0 = -1.60
HEIGHT_M = 9.80
FOOTPRINT_R = 10.40
FINAL_TRIS = (5200, 6800)

# Plan: 18.0 m along the quay, 12.4 m deep.
X0, X1 = -9.00, 9.00
Y0, Y1 = -6.20, 6.20
WALL = 0.40
XI0, XI1 = X0 + WALL, X1 - WALL
YI0, YI1 = Y0 + WALL, Y1 - WALL

PLINTH_TOP = 0.46
PLINTH_OUT = 0.16
FLOOR_Z = 0.50
FLOOR_THICK = 0.10

RIDGE_Z = 9.76  # corrugation peaks land the silhouette on 9.80
OVERHANG_X = 0.70
OVERHANG_Y_REAR = 0.78
OVERHANG_Y_QUAY = 1.18
ROOF_THICK = 0.18
EAVE_Y_REAR = Y0 - OVERHANG_Y_REAR
EAVE_Y_QUAY = Y1 + OVERHANG_Y_QUAY
EAVE_Z = 5.92
ROOF_X0, ROOF_X1 = X0 - OVERHANG_X, X1 + OVERHANG_X
ROOF_SLOPE_REAR = (RIDGE_Z - EAVE_Z) / abs(EAVE_Y_REAR)
ROOF_SLOPE_QUAY = (RIDGE_Z - EAVE_Z) / abs(EAVE_Y_QUAY)

POST = 0.42
POST_HALF = POST * 0.5
POST_CHAMFER = 0.085
# Five quay-face posts make four clear market bays.
POST_XS = (-8.28, -4.14, 0.00, 4.14, 8.28)
HEADER_Z0 = 5.42
HEADER_Z1 = 5.86

RISER = 0.20
TREAD = 0.30
# Quay stoop stays compact; sub-stairs run parallel to the open bays.
STOOP_X0, STOOP_X1 = -1.55, 1.55
STOOP_Y1 = Y1 + 0.92
STAIR_Y0, STAIR_Y1 = Y1 + 0.10, Y1 + 1.28

# Rear service door and wall openings.
REAR_DOOR = (-0.68, 0.68, PLINTH_TOP, 2.78)
REAR_WIN_L = (-6.35, -4.15, 2.55, 4.15)
REAR_WIN_R = (4.15, 6.35, 2.55, 4.15)
END_WIN = (-1.05, 1.05, 2.42, 4.05)

SHARED_TEXTURES = {
    "brick": "stone_harbour_brick.png",
    "quay": "stone_harbour_quay.png",
    "timber": "wood_harbour_timber.png",
    "roof": "roof_harbour_corrugated.png",
    "iron": "mat_forged_iron.png",
    "glass": "street_lamp_glass.png",
}

MATERIAL_DEFS = [
    ("Harbour_Brick", "brick", 0.84, 0.0),
    ("Harbour_Quay", "quay", 0.80, 0.0),
    ("Harbour_Timber", "timber", 0.78, 0.0),
    ("Harbour_Roof", "roof", 0.52, 0.35),
    ("Harbour_Iron", "iron", 0.48, 0.78),
    ("Harbour_Glass", "glass", 0.28, 0.0),
]

MAT_BRICK = 0
MAT_QUAY = 1
MAT_TIMBER = 2
MAT_ROOF = 3
MAT_IRON = 4
MAT_GLASS = 5


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_to_lin(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(
    v: float, cool: float = 0.0, warm: float = 0.0
) -> tuple[float, float, float, float]:
    """Safe sRGB vertex colour kept >= 0.62 (linear well above 0.27)."""
    v = max(0.62, min(1.0, v))
    return (
        clamp01(v - cool * 0.040 + warm * 0.028),
        clamp01(v - cool * 0.012 + warm * 0.014),
        clamp01(v + cool * 0.034 - warm * 0.022),
        1.0,
    )


def roof_slope(y: float) -> float:
    return ROOF_SLOPE_QUAY if y >= 0.0 else ROOF_SLOPE_REAR


def roof_top_z(y: float) -> float:
    return RIDGE_Z - roof_slope(y) * abs(y)


def roof_bot_z(y: float) -> float:
    return roof_top_z(y) - ROOF_THICK


WALL_TOP = roof_bot_z(Y0) - 0.04


def load_shared_textures() -> None:
    for fname in SHARED_TEXTURES.values():
        path = os.path.join(TEX_DIR, fname)
        if not os.path.isfile(path):
            raise FileNotFoundError(f"missing reused texture {path}")
        print(f"reuse read-only {path}")


def make_materials() -> list[bpy.types.Material]:
    images: dict[str, bpy.types.Image] = {}
    for key, fname in SHARED_TEXTURES.items():
        path = os.path.join(TEX_DIR, fname)
        img = bpy.data.images.load(path, check_existing=True)
        img.name = fname
        images[key] = img

    mats: list[bpy.types.Material] = []
    for mname, tkey, rough, metal in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=mname)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = images[tkey]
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


def _ensure_shell_outward(faces: list[bmesh.types.BMFace]) -> None:
    vol6 = 0.0
    for f in faces:
        verts = f.verts
        if len(verts) < 3:
            continue
        p0 = verts[0].co
        for k in range(1, len(verts) - 1):
            vol6 += p0.dot(verts[k].co.cross(verts[k + 1].co))
    if vol6 < 0.0:
        for f in faces:
            f.normal_flip()
    for f in faces:
        f.normal_update()


def _world_uv(p: Vector, n: Vector, mat_idx: int, wood_grain: str = "z") -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_BRICK:
        if az >= ax and az >= ay:
            return (p.x / 1.80, p.y / 1.20)
        horiz = p.x if ay >= ax else p.y
        return (horiz / 1.80, p.z / 1.35)
    if mat_idx == MAT_QUAY:
        if az >= ax and az >= ay:
            return (p.x / 2.20, p.y / 2.20)
        horiz = p.x if ay >= ax else p.y
        return (horiz / 2.20, p.z / 1.92)
    if mat_idx in (MAT_TIMBER, MAT_IRON):
        scale_u, scale_v = (0.95, 1.55) if mat_idx == MAT_TIMBER else (1.10, 1.10)
        if wood_grain == "x":
            if az >= ay:
                return (p.y / scale_u, p.x / scale_v)
            return (p.z / scale_u, p.x / scale_v)
        if wood_grain == "y":
            if az >= ax:
                return (p.x / scale_u, p.y / scale_v)
            return (p.z / scale_u, p.y / scale_v)
        if az >= ax and az >= ay:
            return (p.x / scale_u, p.y / scale_v)
        horiz = p.x if ay >= ax else p.y
        return (horiz / scale_u, p.z / scale_v)
    if mat_idx == MAT_ROOF:
        slope = roof_slope(p.y)
        slope_s = abs(p.y) / max(0.20, math.cos(math.atan(slope)))
        return (p.x / 2.20, slope_s / 2.20)
    if abs(n.y) >= abs(n.x):
        return (p.x * 0.35 + 0.5, p.z * 0.35)
    return (p.y * 0.35 + 0.5, p.z * 0.35)


def _shade_col(
    p: Vector,
    n: Vector,
    z_lo: float,
    z_hi: float,
    ao_min: float,
    ao_max: float,
    cool: float = 0.0,
    warm: float = 0.0,
) -> tuple[float, float, float, float]:
    span = max(0.05, z_hi - z_lo)
    t = clamp01((p.z - z_lo) / span)
    v = ao_min + (ao_max - ao_min) * (0.30 + 0.70 * t)
    if p.z < 0.15:
        v = max(0.64, v - 0.08)
        cool += 0.28
    if n.z < -0.35:
        v = max(0.66, v - 0.08)
        cool += 0.40
    elif n.z > 0.45:
        v = min(1.0, v + 0.03)
    return ao_col(v, cool=cool, warm=warm)


def _build_closed_shell(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts_co: list[Vector],
    face_specs: list[tuple[list[int], int, list[tuple[float, float]] | None]],
    ao_min: float = 0.76,
    ao_max: float = 0.99,
    z_lo: float = 0.0,
    z_hi: float = 9.8,
    cool: float = 0.0,
    warm: float = 0.0,
    wood_grain: str = "z",
) -> list[bmesh.types.BMFace]:
    bverts = [bm.verts.new(co) for co in verts_co]
    faces: list[bmesh.types.BMFace] = []
    face_meta = []
    for idxs, mat_idx, exp_uvs in face_specs:
        f = bm.faces.new([bverts[i] for i in idxs])
        f.material_index = mat_idx
        f.smooth = True
        faces.append(f)
        face_meta.append((mat_idx, exp_uvs, idxs))
    _ensure_shell_outward(faces)
    for f, (mat_idx, exp_uvs, orig_idxs) in zip(faces, face_meta):
        n = f.normal
        uv_by_v = None
        if exp_uvs is not None:
            uv_by_v = {bverts[vi]: uv_pt for vi, uv_pt in zip(orig_idxs, exp_uvs)}
        for loop in f.loops:
            p = loop.vert.co
            if uv_by_v is not None:
                loop[uv_layer].uv = uv_by_v[loop.vert]
            else:
                loop[uv_layer].uv = _world_uv(p, n, mat_idx, wood_grain=wood_grain)
            loop[col_layer] = _shade_col(
                p, n, z_lo, z_hi, ao_min, ao_max, cool=cool, warm=warm
            )
    return faces


def _guess_grain(dx: float, dy: float, dz: float) -> str:
    if dx >= dy and dx >= dz:
        return "x"
    if dy >= dx and dy >= dz:
        return "y"
    return "z"


def add_box(
    bm,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    ao_min: float = 0.78,
    ao_max: float = 0.99,
    cool: float = 0.0,
    warm: float = 0.0,
    wood_grain: str | None = None,
    div: tuple[int, int, int] = (1, 1, 1),
) -> None:
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    if z1 < z0:
        z0, z1 = z1, z0
    if (x1 - x0) < 1e-4 or (y1 - y0) < 1e-4 or (z1 - z0) < 1e-4:
        return
    nx, ny, nz = (max(1, div[0]), max(1, div[1]), max(1, div[2]))
    grain = wood_grain or _guess_grain(x1 - x0, y1 - y0, z1 - z0)

    def grid(n_u: int, n_v: int, corner) -> tuple[list[Vector], list[list[int]]]:
        pts: list[Vector] = []
        ids: list[list[int]] = []
        for iv in range(n_v + 1):
            row = []
            tv = iv / n_v
            for iu in range(n_u + 1):
                tu = iu / n_u
                row.append(len(pts))
                pts.append(corner(tu, tv))
            ids.append(row)
        return pts, ids

    faces_pts: list[Vector] = []
    specs: list[tuple[list[int], int, None]] = []

    def emit(n_u: int, n_v: int, corner, flip: bool) -> None:
        pts, ids = grid(n_u, n_v, corner)
        base = len(faces_pts)
        faces_pts.extend(pts)
        for iv in range(n_v):
            for iu in range(n_u):
                a = base + ids[iv][iu]
                b = base + ids[iv][iu + 1]
                c = base + ids[iv + 1][iu + 1]
                d = base + ids[iv + 1][iu]
                specs.append(([a, d, c, b] if flip else [a, b, c, d], mat_idx, None))

    emit(nx, ny, lambda u, v: Vector((x0 + (x1 - x0) * u, y0 + (y1 - y0) * v, z0)), True)
    emit(nx, ny, lambda u, v: Vector((x0 + (x1 - x0) * u, y0 + (y1 - y0) * v, z1)), False)
    emit(nx, nz, lambda u, v: Vector((x0 + (x1 - x0) * u, y0, z0 + (z1 - z0) * v)), False)
    emit(nx, nz, lambda u, v: Vector((x0 + (x1 - x0) * u, y1, z0 + (z1 - z0) * v)), True)
    emit(ny, nz, lambda u, v: Vector((x0, y0 + (y1 - y0) * u, z0 + (z1 - z0) * v)), True)
    emit(ny, nz, lambda u, v: Vector((x1, y0 + (y1 - y0) * u, z0 + (z1 - z0) * v)), False)
    _build_closed_shell(
        bm,
        uv_layer,
        col_layer,
        faces_pts,
        specs,
        ao_min=ao_min,
        ao_max=ao_max,
        z_lo=z0,
        z_hi=z1,
        cool=cool,
        warm=warm,
        wood_grain=grain,
    )


def add_frustum_z(
    bm,
    uv_layer,
    col_layer,
    x0_top: float,
    x1_top: float,
    y0_top: float,
    y1_top: float,
    x0_bot: float,
    x1_bot: float,
    y0_bot: float,
    y1_bot: float,
    z_bot: float,
    z_top: float,
    mat_idx: int,
    ao_min: float = 0.70,
    ao_max: float = 0.92,
    cool: float = 0.35,
) -> None:
    co = [
        Vector((x0_bot, y0_bot, z_bot)),
        Vector((x1_bot, y0_bot, z_bot)),
        Vector((x1_bot, y1_bot, z_bot)),
        Vector((x0_bot, y1_bot, z_bot)),
        Vector((x0_top, y0_top, z_top)),
        Vector((x1_top, y0_top, z_top)),
        Vector((x1_top, y1_top, z_top)),
        Vector((x0_top, y1_top, z_top)),
    ]
    specs = [
        ([0, 3, 2, 1], mat_idx, None),
        ([4, 5, 6, 7], mat_idx, None),
        ([0, 1, 5, 4], mat_idx, None),
        ([2, 3, 7, 6], mat_idx, None),
        ([3, 0, 4, 7], mat_idx, None),
        ([1, 2, 6, 5], mat_idx, None),
    ]
    _build_closed_shell(
        bm,
        uv_layer,
        col_layer,
        co,
        specs,
        ao_min=ao_min,
        ao_max=ao_max,
        z_lo=z_bot,
        z_hi=z_top,
        cool=cool,
    )


def add_oct_prism(
    bm,
    uv,
    col,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    half: float,
    chamfer: float,
    mat_idx: int,
    ao_min: float = 0.78,
    ao_max: float = 0.99,
    cool: float = 0.0,
    warm: float = 0.0,
    wood_grain: str = "z",
) -> None:
    c = min(chamfer, half * 0.45)
    h = half
    ring = (
        (cx - h + c, cy - h),
        (cx + h - c, cy - h),
        (cx + h, cy - h + c),
        (cx + h, cy + h - c),
        (cx + h - c, cy + h),
        (cx - h + c, cy + h),
        (cx - h, cy + h - c),
        (cx - h, cy - h + c),
    )
    co = [Vector((x, y, z0)) for x, y in ring] + [Vector((x, y, z1)) for x, y in ring]
    specs = [([7, 6, 5, 4, 3, 2, 1, 0], mat_idx, None), ([8, 9, 10, 11, 12, 13, 14, 15], mat_idx, None)]
    for i in range(8):
        j = (i + 1) % 8
        specs.append(([i, j, 8 + j, 8 + i], mat_idx, None))
    _build_closed_shell(
        bm, uv, col, co, specs,
        ao_min=ao_min, ao_max=ao_max, z_lo=z0, z_hi=z1,
        cool=cool, warm=warm, wood_grain=wood_grain,
    )


def add_sloped_member(
    bm,
    uv,
    col,
    x: float,
    y0: float,
    y1: float,
    half_w: float,
    depth: float,
    mat_idx: int,
    z_top_fn,
    wood_grain: str = "y",
    cool: float = 0.18,
) -> None:
    z0t = z_top_fn(y0)
    z1t = z_top_fn(y1)
    co = [
        Vector((x - half_w, y0, z0t - depth)),
        Vector((x + half_w, y0, z0t - depth)),
        Vector((x + half_w, y1, z1t - depth)),
        Vector((x - half_w, y1, z1t - depth)),
        Vector((x - half_w, y0, z0t)),
        Vector((x + half_w, y0, z0t)),
        Vector((x + half_w, y1, z1t)),
        Vector((x - half_w, y1, z1t)),
    ]
    specs = [
        ([0, 3, 2, 1], mat_idx, None),
        ([4, 5, 6, 7], mat_idx, None),
        ([0, 1, 5, 4], mat_idx, None),
        ([2, 3, 7, 6], mat_idx, None),
        ([3, 0, 4, 7], mat_idx, None),
        ([1, 2, 6, 5], mat_idx, None),
    ]
    _build_closed_shell(
        bm, uv, col, co, specs,
        ao_min=0.70, ao_max=0.90, z_lo=min(z0t, z1t) - depth, z_hi=max(z0t, z1t),
        cool=max(cool, 0.28), warm=0.06, wood_grain=wood_grain,
    )


def _cell_hits_hole(x0, x1, z0, z1, holes) -> bool:
    cx = 0.5 * (x0 + x1)
    cz = 0.5 * (z0 + z1)
    for hx0, hx1, hz0, hz1 in holes:
        if hx0 < cx < hx1 and hz0 < cz < hz1:
            return True
    return False


def add_wall_with_holes(
    bm,
    uv,
    col,
    axis: str,
    outer: float,
    inner: float,
    u0: float,
    u1: float,
    z0: float,
    z1: float,
    holes: list[tuple[float, float, float, float]],
    mat_idx: int,
) -> None:
    us = {u0, u1}
    zs = {z0, z1}
    for hx0, hx1, hz0, hz1 in holes:
        us.add(max(u0, min(u1, hx0)))
        us.add(max(u0, min(u1, hx1)))
        zs.add(max(z0, min(z1, hz0)))
        zs.add(max(z0, min(z1, hz1)))
    u_cuts = sorted(us)
    z_cuts = sorted(zs)
    a, b = (inner, outer) if outer > inner else (outer, inner)
    for i in range(len(u_cuts) - 1):
        for j in range(len(z_cuts) - 1):
            ua, ub = u_cuts[i], u_cuts[i + 1]
            za, zb = z_cuts[j], z_cuts[j + 1]
            if (ub - ua) < 1e-4 or (zb - za) < 1e-4:
                continue
            if _cell_hits_hole(ua, ub, za, zb, holes):
                continue
            if axis == "y":
                add_box(bm, uv, col, ua, ub, a, b, za, zb, mat_idx, warm=0.12)
            else:
                add_box(bm, uv, col, a, b, ua, ub, za, zb, mat_idx, warm=0.10)


def add_window(
    bm,
    uv,
    col,
    axis: str,
    outer: float,
    sign: float,
    u0: float,
    u1: float,
    z0: float,
    z1: float,
) -> None:
    frame = 0.08
    recess = 0.16
    glass_in = 0.10

    def box_wall(ua, ub, d_in, d_out, za, zb, mat, grain):
        if sign > 0:
            da, db = outer - d_in, outer + d_out
        else:
            da, db = outer - d_out, outer + d_in
        if da > db:
            da, db = db, da
        if axis == "y":
            add_box(bm, uv, col, ua, ub, da, db, za, zb, mat, wood_grain=grain)
        else:
            add_box(bm, uv, col, da, db, ua, ub, za, zb, mat, wood_grain=grain)

    box_wall(u0 + frame * 0.4, u1 - frame * 0.4, recess, -glass_in, z0 + frame * 0.4, z1 - frame * 0.4, MAT_GLASS, "z")
    box_wall(u0, u0 + frame, recess + 0.02, 0.02, z0, z1, MAT_TIMBER, "z")
    box_wall(u1 - frame, u1, recess + 0.02, 0.02, z0, z1, MAT_TIMBER, "z")
    box_wall(u0 + frame, u1 - frame, recess + 0.02, 0.02, z1 - frame, z1, MAT_TIMBER, "x" if axis == "y" else "y")
    box_wall(u0 + frame, u1 - frame, recess + 0.02, 0.02, z0, z0 + frame, MAT_TIMBER, "x" if axis == "y" else "y")
    umid = 0.5 * (u0 + u1)
    zmid = 0.5 * (z0 + z1)
    muntin = 0.048
    box_wall(umid - muntin, umid + muntin, recess - 0.01, -0.06, z0 + frame, z1 - frame, MAT_TIMBER, "z")
    box_wall(u0 + frame, u1 - frame, recess - 0.01, -0.06, zmid - muntin, zmid + muntin, MAT_TIMBER, "x" if axis == "y" else "y")
    # Interior frame and muntins. The outer trim sits in the brick reveal, so
    # from the hall the pane otherwise reads as a blank yellow rectangle.
    inner = outer - sign * WALL
    iframe = 0.078
    proud = 0.058
    inset = 0.018

    def box_inner(ua, ub, za, zb, mat, grain):
        if sign > 0:
            da, db = inner - proud, inner + inset
        else:
            da, db = inner - inset, inner + proud
        if da > db:
            da, db = db, da
        if axis == "y":
            add_box(bm, uv, col, ua, ub, da, db, za, zb, mat, wood_grain=grain)
        else:
            add_box(bm, uv, col, da, db, ua, ub, za, zb, mat, wood_grain=grain)

    grain_h = "x" if axis == "y" else "y"
    box_inner(u0 - 0.02, u0 + iframe, z0 - 0.02, z1 + 0.02, MAT_TIMBER, "z")
    box_inner(u1 - iframe, u1 + 0.02, z0 - 0.02, z1 + 0.02, MAT_TIMBER, "z")
    box_inner(u0 + iframe, u1 - iframe, z1 - iframe, z1 + 0.02, MAT_TIMBER, grain_h)
    box_inner(u0 + iframe, u1 - iframe, z0 - 0.02, z0 + iframe, MAT_TIMBER, grain_h)
    box_inner(umid - muntin, umid + muntin, z0 + iframe, z1 - iframe, MAT_TIMBER, "z")
    box_inner(u0 + iframe, u1 - iframe, zmid - muntin, zmid + muntin, MAT_TIMBER, grain_h)
    # Stone lintel and sill, slightly proud of the brick.
    lintel_h = 0.16
    sill_h = 0.10
    proud = 0.05
    if axis == "y":
        y_a = outer - 0.02 if sign > 0 else outer - proud
        y_b = outer + proud if sign > 0 else outer + 0.02
        add_box(bm, uv, col, u0 - 0.10, u1 + 0.10, y_a, y_b, z1, z1 + lintel_h, MAT_QUAY, cool=0.08)
        add_box(bm, uv, col, u0 - 0.08, u1 + 0.08, y_a, y_b, z0 - sill_h, z0, MAT_QUAY, cool=0.12)
    else:
        x_a = outer - 0.02 if sign > 0 else outer - proud
        x_b = outer + proud if sign > 0 else outer + 0.02
        add_box(bm, uv, col, x_a, x_b, u0 - 0.10, u1 + 0.10, z1, z1 + lintel_h, MAT_QUAY, cool=0.08)
        add_box(bm, uv, col, x_a, x_b, u0 - 0.08, u1 + 0.08, z0 - sill_h, z0, MAT_QUAY, cool=0.12)


def add_plank_door(
    bm,
    uv,
    col,
    axis: str,
    outer: float,
    sign: float,
    u0: float,
    u1: float,
    z0: float,
    z1: float,
) -> None:
    recess = 0.14
    thick = 0.055
    gap = 0.018
    span = u1 - u0
    leaf_w = span - gap * 2
    la = u0 + gap
    lb = la + leaf_w
    n_planks = max(3, int(round(leaf_w / 0.26)))
    pw = leaf_w / n_planks
    for pi in range(n_planks):
        pa = la + pi * pw + 0.004
        pb = la + (pi + 1) * pw - 0.004
        if sign > 0:
            d0, d1 = outer - recess - thick, outer - recess
        else:
            d0, d1 = outer + recess, outer + recess + thick
        if axis == "y":
            add_box(bm, uv, col, pa, pb, d0, d1, z0 + 0.02, z1 - 0.02, MAT_TIMBER, warm=0.18, wood_grain="z")
        else:
            add_box(bm, uv, col, d0, d1, pa, pb, z0 + 0.02, z1 - 0.02, MAT_TIMBER, warm=0.18, wood_grain="z")
    # Iron straps and a stone lintel.
    for z_strap in (z0 + 0.38, z1 - 0.42):
        if sign > 0:
            rd0, rd1 = outer - recess - thick - 0.02, outer - recess + 0.01
        else:
            rd0, rd1 = outer + recess - 0.01, outer + recess + thick + 0.02
        if axis == "y":
            add_box(bm, uv, col, la, lb, rd0, rd1, z_strap, z_strap + 0.055, MAT_IRON, wood_grain="x")
        else:
            add_box(bm, uv, col, rd0, rd1, la, lb, z_strap, z_strap + 0.055, MAT_IRON, wood_grain="y")
    if axis == "y":
        y_a = outer - 0.02 if sign > 0 else outer - 0.06
        y_b = outer + 0.06 if sign > 0 else outer + 0.02
        add_box(bm, uv, col, u0 - 0.12, u1 + 0.12, y_a, y_b, z1, z1 + 0.18, MAT_QUAY, cool=0.08)
        add_box(bm, uv, col, u0 - 0.04, u0 + 0.08, y_a, y_b, z0, z1, MAT_TIMBER, wood_grain="z")
        add_box(bm, uv, col, u1 - 0.08, u1 + 0.04, y_a, y_b, z0, z1, MAT_TIMBER, wood_grain="z")
    else:
        x_a = outer - 0.02 if sign > 0 else outer - 0.06
        x_b = outer + 0.06 if sign > 0 else outer + 0.02
        add_box(bm, uv, col, x_a, x_b, u0 - 0.12, u1 + 0.12, z1, z1 + 0.18, MAT_QUAY, cool=0.08)


def add_stair_flight(
    bm,
    uv,
    col,
    a0: float,
    a1: float,
    b_start: float,
    direction: float,
    z_top: float,
    mat_tread: int,
    n_steps: int,
    along: str = "y",
) -> None:
    """Solid stair treads continuing to FOOT_Z0.

    along='y': a is X span, flight runs in Y.
    along='x': a is Y span, flight runs in X.
    direction is +1 or -1 along the run axis.
    """
    for i in range(n_steps):
        zb = z_top - i * RISER
        b0 = b_start + direction * i * TREAD
        b1 = b_start + direction * (i + 1) * TREAD
        lo, hi = (b0, b1) if b0 < b1 else (b1, b0)
        if along == "y":
            x0, x1, y0, y1 = a0, a1, lo, hi
            grain = "x"
        else:
            x0, x1, y0, y1 = lo, hi, a0, a1
            grain = "y"
        add_box(
            bm, uv, col, x0, x1, y0, y1, max(FOOT_Z0, zb - 0.18), zb,
            mat_tread, ao_min=0.72, ao_max=0.96, cool=0.12 if zb < 0.20 else 0.0,
            wood_grain=grain,
        )
        if zb - 0.18 > FOOT_Z0:
            inset = 0.04
            if along == "y":
                add_box(
                    bm, uv, col, x0 + inset, x1 - inset, y0, y1, FOOT_Z0, zb - 0.18,
                    MAT_QUAY, ao_min=0.68, ao_max=0.88, cool=0.28,
                )
            else:
                add_box(
                    bm, uv, col, x0, x1, y0 + inset, y1 - inset, FOOT_Z0, zb - 0.18,
                    MAT_QUAY, ao_min=0.68, ao_max=0.88, cool=0.28,
                )


def add_stair_cheeks(
    bm,
    uv,
    col,
    a0: float,
    a1: float,
    b_start: float,
    direction: float,
    z_top: float,
    n_steps: int,
    along: str = "x",
    cheek: float = 0.16,
) -> None:
    """Sloped quay-stone cheeks flanking a stair flight, down to FOOT_Z0."""
    run = n_steps * TREAD
    b_end = b_start + direction * run
    b_lo, b_hi = (b_start, b_end) if b_start < b_end else (b_end, b_start)
    z_hi = z_top + 0.10
    z_lo = FOOT_Z0 + 0.18

    def cheek_prism(c0: float, c1: float) -> None:
        if along == "x":
            co = [
                Vector((b_lo, c0, FOOT_Z0)),
                Vector((b_hi, c0, FOOT_Z0)),
                Vector((b_hi, c1, FOOT_Z0)),
                Vector((b_lo, c1, FOOT_Z0)),
                Vector((b_start, c0, z_hi)),
                Vector((b_end, c0, z_lo)),
                Vector((b_end, c1, z_lo)),
                Vector((b_start, c1, z_hi)),
            ]
        else:
            co = [
                Vector((c0, b_lo, FOOT_Z0)),
                Vector((c1, b_lo, FOOT_Z0)),
                Vector((c1, b_hi, FOOT_Z0)),
                Vector((c0, b_hi, FOOT_Z0)),
                Vector((c0, b_start, z_hi)),
                Vector((c1, b_start, z_hi)),
                Vector((c1, b_end, z_lo)),
                Vector((c0, b_end, z_lo)),
            ]
        specs = [
            ([0, 3, 2, 1], MAT_QUAY, None),
            ([4, 5, 6, 7], MAT_QUAY, None),
            ([0, 1, 5, 4], MAT_QUAY, None),
            ([2, 3, 7, 6], MAT_QUAY, None),
            ([3, 0, 4, 7], MAT_QUAY, None),
            ([1, 2, 6, 5], MAT_QUAY, None),
        ]
        _build_closed_shell(
            bm, uv, col, co, specs,
            ao_min=0.68, ao_max=0.90, z_lo=FOOT_Z0, z_hi=z_hi, cool=0.24,
        )

    cheek_prism(a0 - cheek, a0)
    cheek_prism(a1, a1 + cheek)


def add_gable(bm, uv, col, x_outer: float, x_inner: float) -> None:
    peak = roof_bot_z(0.0) - 0.03
    xa, xb = (x_outer, x_inner) if x_outer < x_inner else (x_inner, x_outer)
    co = [
        Vector((xa, Y0, WALL_TOP)),
        Vector((xa, Y1, WALL_TOP)),
        Vector((xa, 0.0, peak)),
        Vector((xb, Y0, WALL_TOP)),
        Vector((xb, Y1, WALL_TOP)),
        Vector((xb, 0.0, peak)),
    ]
    specs = [
        ([0, 1, 2], MAT_BRICK, None),
        ([3, 5, 4], MAT_BRICK, None),
        ([0, 3, 4, 1], MAT_BRICK, None),
        ([1, 4, 5, 2], MAT_BRICK, None),
        ([2, 5, 3, 0], MAT_BRICK, None),
    ]
    _build_closed_shell(
        bm, uv, col, co, specs, ao_min=0.80, ao_max=1.0, z_lo=WALL_TOP, z_hi=peak, warm=0.10
    )


def add_roof_slope(bm, uv, col, y_sign: float) -> None:
    y_eave = EAVE_Y_QUAY if y_sign > 0.0 else EAVE_Y_REAR
    z_rt = RIDGE_Z
    z_rb = RIDGE_Z - ROOF_THICK
    z_et = EAVE_Z
    z_eb = EAVE_Z - ROOF_THICK
    co = [
        Vector((ROOF_X0, 0.0, z_rb)),
        Vector((ROOF_X1, 0.0, z_rb)),
        Vector((ROOF_X1, y_eave, z_eb)),
        Vector((ROOF_X0, y_eave, z_eb)),
        Vector((ROOF_X0, 0.0, z_rt)),
        Vector((ROOF_X1, 0.0, z_rt)),
        Vector((ROOF_X1, y_eave, z_et)),
        Vector((ROOF_X0, y_eave, z_et)),
    ]
    specs = [
        ([0, 3, 2, 1], MAT_TIMBER, None),
        ([4, 5, 6, 7], MAT_ROOF, None),
        ([0, 1, 5, 4], MAT_ROOF, None),
        ([2, 3, 7, 6], MAT_ROOF, None),
        ([3, 0, 4, 7], MAT_ROOF, None),
        ([1, 2, 6, 5], MAT_ROOF, None),
    ]
    _build_closed_shell(
        bm, uv, col, co, specs, ao_min=0.82, ao_max=1.0, z_lo=z_eb, z_hi=z_rt, cool=0.22
    )


def add_corrugation(bm, uv, col) -> None:
    pitch = 0.26
    amp = 0.036
    x = ROOF_X0 + 0.04
    segs = 1
    while x + pitch <= ROOF_X1 - 0.02:
        xm = x + 0.5 * pitch
        x1 = x + pitch
        for y_eave in (EAVE_Y_REAR, EAVE_Y_QUAY):
            for s in range(segs):
                t0 = s / segs
                t1 = (s + 1) / segs
                y0 = y_eave * t0
                y1 = y_eave * t1
                z0 = roof_top_z(y0)
                z1 = roof_top_z(y1)
                co = [
                    Vector((x, y0, z0 + 0.004)),
                    Vector((x1, y0, z0 + 0.004)),
                    Vector((x1, y1, z1 + 0.004)),
                    Vector((x, y1, z1 + 0.004)),
                    Vector((xm, y0, z0 + amp)),
                    Vector((xm, y1, z1 + amp)),
                ]
                specs = [
                    ([0, 1, 4], MAT_ROOF, None),
                    ([3, 5, 2], MAT_ROOF, None),
                    ([0, 4, 5, 3], MAT_ROOF, None),
                    ([4, 1, 2, 5], MAT_ROOF, None),
                    ([0, 3, 2, 1], MAT_ROOF, None),
                ]
                _build_closed_shell(
                    bm, uv, col, co, specs,
                    ao_min=0.84, ao_max=1.0, z_lo=min(z0, z1), z_hi=max(z0, z1) + amp,
                    cool=0.18,
                )
        x += pitch


def add_post(bm, uv, col, x: float, y: float) -> None:
    add_oct_prism(
        bm, uv, col, x, y, PLINTH_TOP + 0.12, HEADER_Z0,
        POST_HALF, POST_CHAMFER, MAT_TIMBER, warm=0.16, wood_grain="z",
    )
    # Iron shoe with a proud collar and four bolt heads.
    add_oct_prism(
        bm, uv, col, x, y, PLINTH_TOP, PLINTH_TOP + 0.16,
        POST_HALF + 0.055, POST_CHAMFER + 0.01, MAT_IRON, wood_grain="z",
    )
    add_box(
        bm, uv, col,
        x - POST_HALF - 0.08, x + POST_HALF + 0.08,
        y - POST_HALF - 0.08, y + POST_HALF + 0.08,
        PLINTH_TOP, PLINTH_TOP + 0.05, MAT_IRON, wood_grain="z",
    )
    # Diagonal knee braces from the post into the header, hall and quay sides.
    add_knee_brace(bm, uv, col, x, y - POST_HALF + 0.02, HEADER_Z0 - 0.78, y - POST_HALF - 0.70, HEADER_Z0 - 0.04)
    add_knee_brace(bm, uv, col, x, y + POST_HALF - 0.02, HEADER_Z0 - 0.78, min(Y1 + 0.18, y + POST_HALF + 0.28), HEADER_Z0 - 0.04)


def add_quoins(bm, uv, col) -> None:
    course = 0.72
    z = PLINTH_TOP
    flip = 0
    while z + 0.22 < WALL_TOP and flip < 6:
        long = 0.50 if flip % 2 == 0 else 0.34
        z1 = min(WALL_TOP, z + course - 0.04)
        for x_outer in (X0, X1):
            if x_outer < 0.0:
                xa, xb = x_outer - 0.05, x_outer + long
            else:
                xa, xb = x_outer - long, x_outer + 0.05
            add_box(bm, uv, col, xa, xb, Y0 - 0.04, Y0 + 0.28, z, z1, MAT_QUAY, cool=0.06)
            add_box(bm, uv, col, xa, xb, Y1 - 0.28, Y1 + 0.04, z, z1, MAT_QUAY, cool=0.06)
        z += course
        flip += 1


def add_knee_brace(
    bm, uv, col, x: float, y0: float, z0: float, y1: float, z1: float, half: float = 0.055
) -> None:
    dy = y1 - y0
    dz = z1 - z0
    length = math.hypot(dy, dz)
    if length < 1e-4:
        return
    py, pz = -dz / length * half, dy / length * half
    co = [
        Vector((x - half, y0 + py, z0 + pz)),
        Vector((x + half, y0 + py, z0 + pz)),
        Vector((x + half, y1 + py, z1 + pz)),
        Vector((x - half, y1 + py, z1 + pz)),
        Vector((x - half, y0 - py, z0 - pz)),
        Vector((x + half, y0 - py, z0 - pz)),
        Vector((x + half, y1 - py, z1 - pz)),
        Vector((x - half, y1 - py, z1 - pz)),
    ]
    specs = [
        ([0, 1, 2, 3], MAT_TIMBER, None),
        ([4, 7, 6, 5], MAT_TIMBER, None),
        ([0, 4, 5, 1], MAT_TIMBER, None),
        ([3, 2, 6, 7], MAT_TIMBER, None),
        ([0, 3, 7, 4], MAT_TIMBER, None),
        ([1, 5, 6, 2], MAT_TIMBER, None),
    ]
    _build_closed_shell(
        bm, uv, col, co, specs,
        ao_min=0.76, ao_max=0.96, z_lo=min(z0, z1) - half, z_hi=max(z0, z1) + half,
        warm=0.12, wood_grain="y",
    )


def add_wall_ties(bm, uv, col) -> None:
    for x in (-6.4, -2.1, 2.1, 6.4):
        add_box(bm, uv, col, x - 0.22, x + 0.22, Y0 - 0.035, Y0 + 0.02, 3.58, 3.68, MAT_IRON, wood_grain="x")
        add_box(bm, uv, col, x - 0.07, x + 0.07, Y0 - 0.05, Y0 + 0.01, 3.50, 3.76, MAT_IRON, wood_grain="z")
    for y in (-3.4, 0.0, 3.4):
        add_box(bm, uv, col, X0 - 0.035, X0 + 0.02, y - 0.22, y + 0.22, 3.58, 3.68, MAT_IRON, wood_grain="y")
        add_box(bm, uv, col, X1 - 0.02, X1 + 0.035, y - 0.22, y + 0.22, 3.58, 3.68, MAT_IRON, wood_grain="y")


def add_rafters_and_ridge(bm, uv, col) -> None:
    n_rafters = 9
    xs = [X0 + 0.35 + i * ((X1 - X0 - 0.70) / (n_rafters - 1)) for i in range(n_rafters)]
    for x in xs:
        add_sloped_member(
            bm, uv, col, x, 0.06, EAVE_Y_QUAY - 0.08, 0.07, 0.24, MAT_TIMBER,
            lambda y: roof_bot_z(y) - 0.08, wood_grain="y",
        )
        add_sloped_member(
            bm, uv, col, x, -0.06, EAVE_Y_REAR + 0.08, 0.07, 0.24, MAT_TIMBER,
            lambda y: roof_bot_z(y) - 0.08, wood_grain="y",
        )
    # Ridge beam under the peak, plus a proud ridge cap.
    add_box(
        bm, uv, col, ROOF_X0 + 0.04, ROOF_X1 - 0.04, -0.09, 0.09,
        roof_bot_z(0.0) - 0.18, roof_bot_z(0.0) - 0.01, MAT_TIMBER, wood_grain="x",
    )
    add_box(
        bm, uv, col, ROOF_X0, ROOF_X1, -0.12, 0.12, RIDGE_Z - 0.01, RIDGE_Z + 0.05,
        MAT_ROOF, cool=0.08,
    )
    add_box(
        bm, uv, col, ROOF_X0 + 0.02, ROOF_X1 - 0.02, -0.05, 0.05, RIDGE_Z + 0.04, min(HEIGHT_M, RIDGE_Z + 0.08),
        MAT_IRON, wood_grain="x",
    )


def add_gutter(bm, uv, col, y_eave: float, outward: float) -> None:
    y_in = y_eave - outward * 0.02
    y_out = y_eave + outward * 0.16
    z_top = EAVE_Z - ROOF_THICK - 0.02
    z_bot = z_top - 0.12
    ya, yb = (y_in, y_out) if y_in < y_out else (y_out, y_in)
    add_box(bm, uv, col, ROOF_X0, ROOF_X1, ya, yb, z_bot, z_bot + 0.035, MAT_IRON, wood_grain="x")
    add_box(
        bm, uv, col, ROOF_X0, ROOF_X1,
        y_out - outward * 0.03, y_out, z_bot, z_top, MAT_IRON, wood_grain="x",
    )
    add_box(
        bm, uv, col, ROOF_X0, ROOF_X1,
        y_in, y_in + outward * 0.03, z_bot, z_top - 0.02, MAT_IRON, wood_grain="x",
    )
    # Two downpipes on the quay eave, one pair on the rear.
    for x in (ROOF_X0 + 0.22, ROOF_X1 - 0.22):
        add_box(
            bm, uv, col, x - 0.045, x + 0.045,
            y_out - outward * 0.08, y_out + outward * 0.02,
            0.55, z_bot, MAT_IRON, wood_grain="z",
        )


def add_hanging_rails(bm, uv, col, post_y: float) -> None:
    rail_y = post_y - 0.48
    rail_z = 4.12
    for i in range(len(POST_XS) - 1):
        x0 = POST_XS[i] + POST_HALF + 0.08
        x1 = POST_XS[i + 1] - POST_HALF - 0.08
        add_box(
            bm, uv, col, x0, x1, rail_y - 0.07, rail_y + 0.07, rail_z, rail_z + 0.11,
            MAT_IRON, wood_grain="x",
        )
        for hx in (x0 + 0.38, 0.5 * (x0 + x1), x1 - 0.38):
            add_box(
                bm, uv, col, hx - 0.042, hx + 0.042, rail_y - 0.042, rail_y + 0.042,
                rail_z + 0.10, HEADER_Z0 - 0.02, MAT_IRON, wood_grain="z",
            )
            add_box(
                bm, uv, col, hx - 0.040, hx + 0.040, rail_y - 0.04, rail_y + 0.04,
                rail_z - 0.52, rail_z, MAT_IRON, wood_grain="z",
            )
            add_box(
                bm, uv, col, hx - 0.040, hx + 0.040, rail_y - 0.04, rail_y + 0.28,
                rail_z - 0.62, rail_z - 0.48, MAT_IRON, wood_grain="y",
            )
            add_box(
                bm, uv, col, hx - 0.040, hx + 0.040, rail_y + 0.20, rail_y + 0.32,
                rail_z - 0.62, rail_z - 0.34, MAT_IRON, wood_grain="z",
            )


def add_stall_curb(bm, uv, col) -> None:
    curb_z0 = FLOOR_Z
    curb_z1 = FLOOR_Z + 0.26
    add_box(
        bm, uv, col, XI0 + 0.18, XI1 - 0.18, YI0 + 0.12, YI0 + 0.38,
        curb_z0, curb_z1, MAT_QUAY, cool=0.10, div=(6, 1, 1),
    )
    add_box(
        bm, uv, col, XI0 + 0.18, XI1 - 0.18, YI0 + 0.12, YI0 + 0.38,
        curb_z1, curb_z1 + 0.05, MAT_TIMBER, warm=0.12, wood_grain="x",
    )
    for x in POST_XS[1:-1]:
        add_box(
            bm, uv, col, x - 0.08, x + 0.08, YI0 + 0.38, Y1 - 0.55,
            curb_z0, curb_z0 + 0.18, MAT_QUAY, cool=0.08,
        )
    # Worn quay threshold at the open bays.
    add_box(
        bm, uv, col, XI0 + 0.10, XI1 - 0.10, Y1 - 0.22, Y1 + 0.04,
        FLOOR_Z - 0.02, FLOOR_Z + 0.04, MAT_QUAY, cool=0.16,
    )


def add_worn_plinth_cap(bm, uv, col, px0, px1, py0, py1) -> None:
    cap_z0 = PLINTH_TOP - 0.07
    # Chamfered coping ring. A solid cap would bury the timber hall floor.
    add_frustum_z(
        bm, uv, col,
        px0 + 0.02, px1 - 0.02, py0 + 0.02, YI0 + 0.04,
        px0 - 0.04, px1 + 0.04, py0 - 0.04, YI0 + 0.06,
        cap_z0, PLINTH_TOP + 0.04, MAT_QUAY, ao_min=0.72, ao_max=0.94, cool=0.18,
    )
    add_frustum_z(
        bm, uv, col,
        px0 + 0.02, px1 - 0.02, YI1 - 0.04, py1 - 0.02,
        px0 - 0.04, px1 + 0.04, YI1 - 0.06, py1 + 0.04,
        cap_z0, PLINTH_TOP + 0.04, MAT_QUAY, ao_min=0.72, ao_max=0.94, cool=0.18,
    )
    add_frustum_z(
        bm, uv, col,
        px0 + 0.02, XI0 + 0.04, YI0, YI1,
        px0 - 0.04, XI0 + 0.06, YI0, YI1,
        cap_z0, PLINTH_TOP + 0.04, MAT_QUAY, ao_min=0.72, ao_max=0.94, cool=0.18,
    )
    add_frustum_z(
        bm, uv, col,
        XI1 - 0.04, px1 - 0.02, YI0, YI1,
        XI1 - 0.06, px1 + 0.04, YI0, YI1,
        cap_z0, PLINTH_TOP + 0.04, MAT_QUAY, ao_min=0.72, ao_max=0.94, cool=0.18,
    )
    add_box(
        bm, uv, col, px0 - 0.05, px1 + 0.05, py0 - 0.05, YI0 + 0.02,
        PLINTH_TOP - 0.02, PLINTH_TOP + 0.06, MAT_QUAY, ao_min=0.74, ao_max=0.96, cool=0.10,
    )
    add_box(
        bm, uv, col, px0 - 0.05, px1 + 0.05, YI1 - 0.02, py1 + 0.05,
        PLINTH_TOP - 0.02, PLINTH_TOP + 0.06, MAT_QUAY, ao_min=0.74, ao_max=0.96, cool=0.10,
    )
    add_box(
        bm, uv, col, px0 - 0.05, XI0 + 0.02, YI0, YI1,
        PLINTH_TOP - 0.02, PLINTH_TOP + 0.06, MAT_QUAY, ao_min=0.74, ao_max=0.96, cool=0.10,
    )
    add_box(
        bm, uv, col, XI1 - 0.02, px1 + 0.05, YI0, YI1,
        PLINTH_TOP - 0.02, PLINTH_TOP + 0.06, MAT_QUAY, ao_min=0.74, ao_max=0.96, cool=0.10,
    )
    # Damp water-table band just above grade.
    add_box(
        bm, uv, col, px0 - 0.03, px1 + 0.03, py0 - 0.03, py0 + 0.05,
        0.0, 0.12, MAT_QUAY, ao_min=0.64, ao_max=0.78, cool=0.42,
    )
    add_box(
        bm, uv, col, px0 - 0.03, px1 + 0.03, py1 - 0.05, py1 + 0.03,
        0.0, 0.12, MAT_QUAY, ao_min=0.64, ao_max=0.78, cool=0.42,
    )


def build_fish_market(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    px0, px1 = X0 - PLINTH_OUT, X1 + PLINTH_OUT
    py0, py1 = Y0 - PLINTH_OUT, Y1 + PLINTH_OUT

    # Buried battered quay-stone plinth, closed at FOOT_Z0.
    add_frustum_z(
        bm, uv, col,
        px0, px1, py0, py1,
        px0 - 0.18, px1 + 0.18, py0 - 0.18, py1 + 0.18,
        FOOT_Z0, 0.0, MAT_QUAY,
    )
    # Visible water table. Rear door cuts the -Y plinth; quay face stays open.
    add_box(bm, uv, col, px0, REAR_DOOR[0], py0, YI0, 0.0, PLINTH_TOP, MAT_QUAY, cool=0.20, div=(3, 1, 1))
    add_box(bm, uv, col, REAR_DOOR[1], px1, py0, YI0, 0.0, PLINTH_TOP, MAT_QUAY, cool=0.20, div=(3, 1, 1))
    add_box(bm, uv, col, px0, XI0, YI0, YI1, 0.0, PLINTH_TOP, MAT_QUAY, cool=0.20, div=(1, 4, 1))
    add_box(bm, uv, col, XI1, px1, YI0, YI1, 0.0, PLINTH_TOP, MAT_QUAY, cool=0.20, div=(1, 4, 1))
    add_box(bm, uv, col, px0, px1, YI1, py1, 0.0, PLINTH_TOP, MAT_QUAY, cool=0.20, div=(6, 1, 1))
    add_worn_plinth_cap(bm, uv, col, px0, px1, py0, py1)

    # Brick hall walls with openings, lintels, and iron ties.
    add_wall_with_holes(
        bm, uv, col, "y", Y0, YI0, X0, X1, PLINTH_TOP, WALL_TOP,
        [REAR_DOOR, REAR_WIN_L, REAR_WIN_R], MAT_BRICK,
    )
    add_wall_with_holes(
        bm, uv, col, "x", X0, XI0, YI0, YI1, PLINTH_TOP, WALL_TOP,
        [END_WIN], MAT_BRICK,
    )
    add_wall_with_holes(
        bm, uv, col, "x", X1, XI1, YI0, YI1, PLINTH_TOP, WALL_TOP,
        [END_WIN], MAT_BRICK,
    )
    add_gable(bm, uv, col, X0, XI0)
    add_gable(bm, uv, col, X1, XI1)
    add_quoins(bm, uv, col)
    add_wall_ties(bm, uv, col)

    add_window(bm, uv, col, "y", Y0, -1.0, REAR_WIN_L[0], REAR_WIN_L[1], REAR_WIN_L[2], REAR_WIN_L[3])
    add_window(bm, uv, col, "y", Y0, -1.0, REAR_WIN_R[0], REAR_WIN_R[1], REAR_WIN_R[2], REAR_WIN_R[3])
    add_window(bm, uv, col, "x", X0, -1.0, END_WIN[0], END_WIN[1], END_WIN[2], END_WIN[3])
    add_window(bm, uv, col, "x", X1, 1.0, END_WIN[0], END_WIN[1], END_WIN[2], END_WIN[3])
    add_plank_door(bm, uv, col, "y", Y0, -1.0, REAR_DOOR[0], REAR_DOOR[1], REAR_DOOR[2], REAR_DOOR[3])

    # Hall floor: timber boards on a quay-stone bed.
    add_box(
        bm, uv, col, XI0, XI1, YI0, Y1, FLOOR_Z - FLOOR_THICK - 0.08, FLOOR_Z - FLOOR_THICK,
        MAT_QUAY, cool=0.18, div=(6, 4, 1),
    )
    n_boards = 12
    board_span = Y1 - YI0
    for i in range(n_boards):
        ya = YI0 + 0.02 + i * (board_span - 0.04) / n_boards
        yb = YI0 + 0.02 + (i + 1) * (board_span - 0.04) / n_boards - 0.012
        add_box(
            bm, uv, col, XI0 + 0.04, XI1 - 0.04, ya, yb, FLOOR_Z - FLOOR_THICK, FLOOR_Z,
            MAT_TIMBER, warm=0.16, wood_grain="x",
        )
    add_stall_curb(bm, uv, col)

    # Quay-face chamfered timber posts carrying the roof, plus a header beam.
    post_y = Y1 - POST_HALF - 0.04
    for x in POST_XS:
        add_post(bm, uv, col, x, post_y)
    add_box(
        bm, uv, col, X0 + 0.08, X1 - 0.08, post_y - POST_HALF - 0.06, post_y + POST_HALF + 0.08,
        HEADER_Z0, HEADER_Z1, MAT_TIMBER, warm=0.14, wood_grain="x", div=(6, 1, 1),
    )
    add_box(
        bm, uv, col, X0 + 0.10, X1 - 0.10, post_y - POST_HALF - 0.03, post_y + POST_HALF + 0.05,
        HEADER_Z1, HEADER_Z1 + 0.05, MAT_IRON, wood_grain="x",
    )
    add_hanging_rails(bm, uv, col, post_y)

    # Rear wall plate so the roof sits on timber, not raw brick.
    add_box(
        bm, uv, col, X0 + 0.06, X1 - 0.06, Y0 - 0.04, YI0 + 0.02,
        WALL_TOP - 0.16, WALL_TOP + 0.02, MAT_TIMBER, warm=0.12, wood_grain="x",
    )

    # Quay stoop plus sub-stairs parallel to the open bays, down to FOOT_Z0.
    add_box(
        bm, uv, col, STOOP_X0, STOOP_X1, Y1 - 0.04, STOOP_Y1, FLOOR_Z - 0.16, FLOOR_Z,
        MAT_QUAY, ao_min=0.74, ao_max=0.96, cool=0.10,
    )
    add_box(
        bm, uv, col, STOOP_X0 - 0.16, STOOP_X0, Y1 - 0.02, STOOP_Y1 + 0.04,
        0.0, FLOOR_Z + 0.08, MAT_QUAY, ao_min=0.70, ao_max=0.92, cool=0.18,
    )
    add_box(
        bm, uv, col, STOOP_X1, STOOP_X1 + 0.16, Y1 - 0.02, STOOP_Y1 + 0.04,
        0.0, FLOOR_Z + 0.08, MAT_QUAY, ao_min=0.70, ao_max=0.92, cool=0.18,
    )
    stair_drop = FLOOR_Z - FOOT_Z0
    n_stair = int(math.ceil(stair_drop / RISER - 1e-9))
    add_stair_flight(
        bm, uv, col, STAIR_Y0, STAIR_Y1, STOOP_X1, 1.0, FLOOR_Z, MAT_QUAY, n_stair,
        along="x",
    )
    add_stair_cheeks(
        bm, uv, col, STAIR_Y0, STAIR_Y1, STOOP_X1, 1.0, FLOOR_Z, n_stair, along="x",
    )

    # Rear service-door sub-stairs run parallel to the facade, with cheeks.
    rear_drop = PLINTH_TOP - FOOT_Z0
    n_rear = int(math.ceil(rear_drop / RISER - 1e-9))
    rear_y0, rear_y1 = Y0 - 1.18, Y0 - 0.08
    add_box(
        bm, uv, col, REAR_DOOR[0] - 0.10, REAR_DOOR[1] + 0.10, rear_y1, Y0 + 0.02,
        PLINTH_TOP - 0.12, PLINTH_TOP, MAT_QUAY, cool=0.12,
    )
    add_stair_flight(
        bm, uv, col, rear_y0, rear_y1, REAR_DOOR[1] + 0.10, 1.0, PLINTH_TOP, MAT_QUAY, n_rear,
        along="x",
    )
    add_stair_cheeks(
        bm, uv, col, rear_y0, rear_y1, REAR_DOOR[1] + 0.10, 1.0, PLINTH_TOP, n_rear, along="x",
    )

    add_roof_slope(bm, uv, col, -1.0)
    add_roof_slope(bm, uv, col, 1.0)
    add_corrugation(bm, uv, col)
    add_rafters_and_ridge(bm, uv, col)
    add_box(
        bm, uv, col, ROOF_X0, ROOF_X1, EAVE_Y_QUAY - 0.05, EAVE_Y_QUAY + 0.04,
        EAVE_Z - ROOF_THICK - 0.04, EAVE_Z + 0.02, MAT_TIMBER, wood_grain="x",
    )
    add_box(
        bm, uv, col, ROOF_X0, ROOF_X1, EAVE_Y_REAR - 0.04, EAVE_Y_REAR + 0.05,
        EAVE_Z - ROOF_THICK - 0.04, EAVE_Z + 0.02, MAT_TIMBER, wood_grain="x",
    )
    add_gutter(bm, uv, col, EAVE_Y_QUAY, 1.0)
    add_gutter(bm, uv, col, EAVE_Y_REAR, -1.0)
    # Gable bargeboards.
    for x_b in (ROOF_X0, ROOF_X1):
        add_sloped_member(
            bm, uv, col, x_b, 0.0, EAVE_Y_QUAY, 0.04, 0.16, MAT_TIMBER,
            lambda y: roof_top_z(y) + 0.02, wood_grain="y", cool=0.10,
        )
        add_sloped_member(
            bm, uv, col, x_b, 0.0, EAVE_Y_REAR, 0.04, 0.16, MAT_TIMBER,
            lambda y: roof_top_z(y) + 0.02, wood_grain="y", cool=0.10,
        )

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for mat in mats:
        mesh.materials.append(mat)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for poly in mesh.polygons:
        poly.use_smooth = True
    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(46.0)
    mod.use_edge_sharp = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    print(f"triangles={tris}")
    return obj


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    kw = dict(
        filepath=path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_normals=True,
        export_texcoords=True,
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
        raise RuntimeError(f"glTF export failed: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    allowed = list(SHARED_TEXTURES.values())
    old_images = doc.get("images", [])
    dedup: list[dict] = []
    uri_to_idx: dict[str, int] = {}
    old_to_new: dict[int, int] = {}
    for old_i, img in enumerate(old_images):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old_uri).lower()
        chosen = None
        for fname in allowed:
            if os.path.splitext(fname)[0].lower() in raw:
                chosen = fname
                break
        if chosen is None:
            raise RuntimeError(f"Unexpected exported image: {img}")
        target = f"../textures/{chosen}"
        if target not in uri_to_idx:
            uri_to_idx[target] = len(dedup)
            dedup.append({"name": chosen, "uri": target})
        old_to_new[old_i] = uri_to_idx[target]
    doc["images"] = dedup
    for tex in doc.get("textures", []):
        if "source" in tex:
            tex["source"] = old_to_new[tex["source"]]

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")
    by_name = {name: (rough, metal) for name, _t, rough, metal in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        rough, metal = by_name.get(mat.get("name", ""), (0.84, 0.0))
        pbr["metallicFactor"] = metal
        pbr["roughnessFactor"] = rough
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {
            "specularFactor": 0.0 if metal < 0.1 else 0.45
        }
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
    atype = acc["type"]
    ctype = acc["componentType"]
    if atype == "VEC3" and ctype == 5126:
        stride = bv.get("byteStride") or 12
        return [struct.unpack_from("<3f", blob, start + i * stride) for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5123:
        return [struct.unpack_from("<H", blob, start + i * 2)[0] for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5125:
        return [struct.unpack_from("<I", blob, start + i * 4)[0] for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5123:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 2)
        return [
            tuple(v / 65535.0 for v in struct.unpack_from(f"<{comps}H", blob, start + i * stride))
            for i in range(acc["count"])
        ]
    if atype in ("VEC3", "VEC4") and ctype == 5126:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 4)
        return [
            struct.unpack_from(f"<{comps}f", blob, start + i * stride)
            for i in range(acc["count"])
        ]
    raise RuntimeError(f"Unsupported accessor type={atype} componentType={ctype}")


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"unexpected node transform '{k}'"
    uris = [img.get("uri", "") for img in doc.get("images", [])]
    for u in uris:
        disk = os.path.normpath(os.path.join(MODELS_DIR, u))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"
    names = {os.path.basename(u) for u in uris}
    for required in SHARED_TEXTURES.values():
        assert required in names, f"missing reused texture uri {required}"
    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    all_tris = []
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "TEXCOORD_0" in attrs
        assert "COLOR_0" in attrs
        assert "COLOR_1" not in attrs
        pos = _read_accessor(doc, blob, attrs["POSITION"])
        nrm = _read_accessor(doc, blob, attrs["NORMAL"])
        idx = _read_accessor(doc, blob, prim["indices"])
        tris += len(idx) // 3
        for i in range(0, len(idx), 3):
            p0, p1, p2 = pos[idx[i]], pos[idx[i + 1]], pos[idx[i + 2]]
            n0, n1, n2 = nrm[idx[i]], nrm[idx[i + 1]], nrm[idx[i + 2]]
            e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
            e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
            fn = (
                e1[1] * e2[2] - e1[2] * e2[1],
                e1[2] * e2[0] - e1[0] * e2[2],
                e1[0] * e2[1] - e1[1] * e2[0],
            )
            navg = (n0[0] + n1[0] + n2[0], n0[1] + n1[1] + n2[1], n0[2] + n1[2] + n2[2])
            all_tris.append((p0, p1, p2, fn, navg))
        for p in pos:
            for k in range(3):
                mn[k] = min(mn[k], p[k])
                mx[k] = max(mx[k], p[k])
            max_r = max(max_r, math.hypot(p[0], p[2]))
        for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
            min_c0 = min(min_c0, c[0], c[1], c[2])
            max_c0 = max(max_c0, c[0], c[1], c[2])
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f}"
    assert mn[1] <= -1.59, f"buried depth miss: glTF Y min {mn[1]:.3f}"
    assert 9.70 <= mx[1] <= 9.90, f"ridge height miss: {mx[1]:.3f}"
    lo, hi = FINAL_TRIS
    assert lo <= tris <= hi, f"final tris {tris} outside {lo}-{hi}"

    def _vkey(v):
        return (round(v[0], 4), round(v[1], 4), round(v[2], 4))

    edge_to_tris: dict = defaultdict(list)
    tri_keys = []
    for ti, (p0, p1, p2, _fn, _n) in enumerate(all_tris):
        k0, k1, k2 = _vkey(p0), _vkey(p1), _vkey(p2)
        tri_keys.append((k0, k1, k2))
        for a, b in ((k0, k1), (k1, k2), (k2, k0)):
            edge_to_tris[(a, b) if a < b else (b, a)].append(ti)
    visited = [False] * len(all_tris)
    inverted_shells = 0
    for ti in range(len(all_tris)):
        if visited[ti]:
            continue
        stack = [ti]
        visited[ti] = True
        comp = []
        while stack:
            cur = stack.pop()
            comp.append(cur)
            k0, k1, k2 = tri_keys[cur]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                for nb in edge_to_tris[(a, b) if a < b else (b, a)]:
                    if not visited[nb]:
                        visited[nb] = True
                        stack.append(nb)
        undir: dict = defaultdict(int)
        vol6 = 0.0
        for cti in comp:
            p0, p1, p2, _fn, _n = all_tris[cti]
            k0, k1, k2 = tri_keys[cti]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                undir[(a, b) if a < b else (b, a)] += 1
            cx = p1[1] * p2[2] - p1[2] * p2[1]
            cy = p1[2] * p2[0] - p1[0] * p2[2]
            cz = p1[0] * p2[1] - p1[1] * p2[0]
            vol6 += p0[0] * cx + p0[1] * cy + p0[2] * cz
        if all(c == 2 for c in undir.values()) and vol6 < -1e-9:
            inverted_shells += 1
    assert inverted_shells == 0, f"closed inverted shells: {inverted_shells}"
    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "footprint_radius": max_r,
        "tris": tris,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "textures": sorted(uris),
        "inverted_shells": inverted_shells,
    }


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.92
    bsdf.inputs["Metallic"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam, loc, target, lens) -> None:
    cam.location = Vector(loc)
    fwd = (Vector(target) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.lens = lens
    cam.data.clip_start = 0.1
    cam.data.clip_end = 280.0


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    cw, ch = w * 2, h * 2
    canvas = [0.0] * (cw * ch * 4)
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    for im, (ox, oy) in zip(imgs, placements):
        px = list(im.pixels)
        for row in range(h):
            src = row * w * 4
            dst = ((oy + row) * cw + ox) * 4
            canvas[dst : dst + w * 4] = px[src : src + w * 4]
        bpy.data.images.remove(im)
    for x in range(cw):
        for dy in range(-2, 2):
            i = ((h + dy) * cw + x) * 4
            canvas[i : i + 3] = [0.08, 0.08, 0.08]
    for y in range(ch):
        for dx in range(-2, 2):
            i = (y * cw + (w + dx)) * 4
            canvas[i : i + 3] = [0.08, 0.08, 0.08]
    out_img = bpy.data.images.new("_fish_market_final_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas)
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def _setup_preview_world(scene) -> None:
    world = scene.world or bpy.data.worlds.new("HarbourFinalWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    bg.inputs[0].default_value = (0.55, 0.64, 0.72, 1.0)
    bg.inputs[1].default_value = 0.92
    links.new(bg.outputs["Background"], out.inputs["Surface"])
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"


def render_previews(obj: bpy.types.Object) -> list[str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.resolution_x = 800
    scene.render.resolution_y = 500
    _setup_preview_world(scene)

    engines = ("BLENDER_EEVEE", "CYCLES")
    chosen = None
    for eng in engines:
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 16
            chosen = eng
            break
        except Exception:
            continue
    if chosen is None:
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = 16

    sun_d = bpy.data.lights.new("HarbourSun", type="SUN")
    sun_d.energy = 3.0
    sun_d.color = (1.0, 0.96, 0.88)
    sun_o = bpy.data.objects.new("HarbourSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    fill_d = bpy.data.lights.new("HarbourFill", type="SUN")
    fill_d.energy = 1.15
    fill_d.color = (0.70, 0.80, 0.90)
    fill_o = bpy.data.objects.new("HarbourFill", fill_d)
    bpy.context.collection.objects.link(fill_o)

    ground_mat = _make_flat_mat("_HarbourGround", hex_lin_rgba(0x6A6E62))
    bpy.ops.mesh.primitive_plane_add(size=160.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.data.materials.append(ground_mat)

    bpy.ops.mesh.primitive_plane_add(size=160.0, location=(0.0, 0.0, 0.0))
    slope35 = bpy.context.active_object
    slope35.rotation_euler = (math.radians(-35.0), 0.0, 0.0)
    slope35.data.materials.append(ground_mat)
    slope35.hide_render = True

    cam_d = bpy.data.cameras.new("FinalCam")
    cam_o = bpy.data.objects.new("FinalCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    views = [
        ((+18.6, +22.4, 8.4), (0.0, 1.4, 3.8), 32.0, False),
        ((-18.6, +22.4, 8.4), (0.0, 1.4, 3.8), 32.0, False),
        ((-16.8, -20.4, 7.6), (0.0, -1.2, 3.4), 32.0, False),
        ((-18.4, +20.6, 6.6), (0.6, 3.6, 1.4), 30.0, True),
    ]
    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]
    for idx, (loc, tgt, lens, is_slope) in enumerate(views):
        ground.hide_render = is_slope
        slope35.hide_render = not is_slope
        if idx == 2:
            sun_o.rotation_euler = Vector((+0.48, +0.62, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
            fill_o.rotation_euler = Vector((-0.56, +0.54, -0.62)).normalized().to_track_quat("-Z", "Y").to_euler()
        else:
            sun_o.rotation_euler = Vector((+0.46, -0.60, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()
            fill_o.rotation_euler = Vector((-0.62, -0.46, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
        _aim_camera(cam_o, loc, tgt, lens)
        scene.render.filepath = tmps[idx]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)
        print(f"rendered {tmps[idx]} with {scene.render.engine}")

    sheet = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final.png")
    _stitch_2x2(tmps, sheet)

    # Closer quay-bay view so hanging rails, curb, and post shoes read.
    ground.hide_render = False
    slope35.hide_render = True
    sun_o.rotation_euler = Vector((+0.42, -0.58, -0.70)).normalized().to_track_quat("-Z", "Y").to_euler()
    fill_o.rotation_euler = Vector((-0.55, -0.40, -0.62)).normalized().to_track_quat("-Z", "Y").to_euler()
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 800
    _aim_camera(cam_o, (7.4, 16.8, 3.6), (0.2, 3.4, 2.6), 35.0)
    interior = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_interior.png")
    scene.render.filepath = interior
    bpy.ops.render.render(write_still=True)
    print(f"rendered {interior} with {scene.render.engine}")

    obj.hide_render = True
    copies = []
    pitch = 26.4
    for index, degrees in enumerate((142.0, 222.0, 312.0, 42.0)):
        dup = obj.copy()
        dup.data = obj.data
        dup.name = f"{ASSET_ID}_turn_{index}"
        bpy.context.collection.objects.link(dup)
        dup.location.x = (index - 1.5) * pitch
        dup.rotation_euler.z = math.radians(degrees)
        dup.hide_render = False
        copies.append(dup)
    ground.hide_render = False
    slope35.hide_render = True
    bpy.context.view_layer.update()
    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for dup in copies:
        for vert in dup.data.vertices:
            world = dup.matrix_world @ vert.co
            mn.x, mn.y, mn.z = min(mn.x, world.x), min(mn.y, world.y), min(mn.z, world.z)
            mx.x, mx.y, mx.z = max(mx.x, world.x), max(mx.y, world.y), max(mx.z, world.z)
    centre = (mn + mx) * 0.5
    span = mx - mn
    scene.render.resolution_x = 1800
    scene.render.resolution_y = 640
    cam_o.data.type = "ORTHO"
    cam_o.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.16
    height = span.z * 1.42
    visible_h = width * scene.render.resolution_y / scene.render.resolution_x
    if visible_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam_o.data.ortho_scale = width
    cam_o.location = centre + Vector((0.0, -(span.y * 0.5 + 22.0), span.z * 0.38))
    forward = (centre - cam_o.location).normalized()
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam_o.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()
    turn_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_turntable.png")
    scene.render.filepath = turn_path
    bpy.ops.render.render(write_still=True)
    print(f"rendered {turn_path} with {scene.render.engine}")

    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for dup in copies:
        bpy.data.objects.remove(dup, do_unlink=True)
    obj.hide_render = False
    for o in (ground, slope35, cam_o, sun_o, fill_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return [sheet, turn_path, interior]


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    load_shared_textures()
    mats = make_materials()
    obj = build_fish_market(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    previews = render_previews(obj)
    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} FINAL summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Previews:        {', '.join(previews)}")
    print(f"Textures:        {', '.join(stats['textures'])}")
    print(f"AABB min (glTF): X={mn[0]:.3f} Y={mn[1]:.3f} Z={mn[2]:.3f}")
    print(f"AABB max (glTF): X={mx[0]:.3f} Y={mx[1]:.3f} Z={mx[2]:.3f}")
    print(f"Size:            {sz[0]:.3f} x {sz[1]:.3f} x {sz[2]:.3f}  height_above={mx[1]:.3f}")
    print(f"Buried depth:    {mn[1]:.3f} m")
    print(f"Footprint rad:   {stats['footprint_radius']:.3f} m")
    print(f"Triangles:       {stats['tris']} (final target {FINAL_TRIS[0]}-{FINAL_TRIS[1]})")
    print(f"COLOR_0 lin:     [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}]")
    print("PP_FISH_MARKET_FINAL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
