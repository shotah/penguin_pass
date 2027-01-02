# SPDX-License-Identifier: CC0-1.0
"""Alpine Roadside Wooden Signboard (`pp_sign_wood`).

Stylized Graphic Travel-Poster alpine timber roadside welcome/village signboard
(`docs/signs.md` Section 4, `docs/art-direction.md`, `docs/blender-assets.md`).

Structural & text-slot contract (Blender Z-up -> glTF Y-up, 1 unit = 1 m):
- Blender `+Y` maps to glTF `-Z`; Blender `-Y` maps to glTF `+Z`.
- Double-sided BLANK flat horizontal plank board faces:
    - Front face: Blender `Y = -0.040 m` -> glTF `Z = +0.040 m` (normal +Z)
    - Back face:  Blender `Y = +0.040 m` -> glTF `Z = -0.040 m` (normal -Z)
- Exact unobstructed text zone:
    - Width  = 1.90 m (glTF X in [-0.950, +0.950])
    - Height = 0.85 m (glTF Y in [1.425, 2.275], centered at Y = 1.850 m)
    - Inner frame clear opening is 1.94 m x 0.89 m so Godot `Label3D` mounted
      0.015 m proud of front/back faces sits cleanly centered with zero overlap.
- Grounding: ground contact at `glTF Y = 0.0 m`; solid closed buried granite
  footing collars + larch post cores extend down to `glTF Y = -0.900 m`
  (`origin_at_base: false`, `lift_m: 0.0`).
- Footprint radius: strictly <= 1.20 m (width ~2.35 m, depth ~0.57 m).
- Shared canonical textures loaded READ-ONLY from
  `godot/assets/penguin-pass/textures/` (never created or overwritten):
    - `mat_alpine_stone.png`      (low stepped granite footing collars)
    - `mat_alpine_wood.png`       (weathered larch posts, frame, knee braces, soffit, rafters)
    - `mat_alpine_roof_slate.png` (pitched split-shingle alpine weather hood)
    - `mat_forged_iron.png`       (post boots, hanger straps, corner brackets, ridge finials)
    - `road_props_paint.png`      (warm honey/cream larch blank planks & snow ridge trim)
- Outward-wound closed shells (0 inverted shells verified on exported glTF),
  smooth shading with selective sharp creases (`EDGE_SPLIT` 42 deg), linear
  `COLOR_0 >= 0.27`, zero `COLOR_1`, `OPAQUE`, `doubleSided: false`, matte
  roughness 0.88..0.94.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_sign_wood.py"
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
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_sign_wood"

# Shared contract constants (synced with docs/signs.md SignSpec)
BURIED_Z0 = -0.900
BOARD_CENTER_Z = 1.850
TEXT_ZONE_W = 1.900
TEXT_ZONE_H = 0.850
CLEAR_OPENING_W = 1.940   # 0.02 m clean margin around text zone on all 4 sides
CLEAR_OPENING_H = 0.890
BOARD_HALF_D = 0.040      # Front glTF Z = +0.040 m, Back glTF Z = -0.040 m
POST_X = 1.055            # Twin chamfered larch post centerlines
PEAK_TOP_Z = 2.975

# Shared canonical textures (LOAD READ-ONLY — never create or overwrite)
TEX_FILES = {
    "stone": "mat_alpine_stone.png",
    "wood": "mat_alpine_wood.png",
    "roof": "mat_alpine_roof_slate.png",
    "iron": "mat_forged_iron.png",
    "paint": "road_props_paint.png",
}

# Material definitions: (name, tex_key, optional sRGB tint hex or None, roughness)
MATERIAL_DEFS: list[tuple[str, str, int | None, float]] = [
    ("SignStone", "stone", None, 0.90),
    ("SignLarchDark", "wood", 0xD8C4B2, 0.90),      # darker weathered larch posts & frame (~#734B2E)
    ("SignLarchWarm", "wood", None, 0.90),          # warm weathered larch trim, rafters & eaves (~#8B5C39)
    ("SignBoardHoney", "paint", 0xEAD6B0, 0.90),    # warm honey/cream larch blank planks (~0.72-0.75 sRGB lum)
    ("SignShingleRoof", "roof", 0xD4C5B8, 0.92),    # weathered alpine split-shingle weather hood
    ("SignIron", "iron", None, 0.88),               # forged alpine iron boots, straps & finials
    ("SignSnow", "paint", 0xE8F0F8, 0.94),          # subtle matte alpine snow ridge accent
]


# ---------------------------------------------------------------------------
# Colour helpers (sRGB <-> Linear)
# ---------------------------------------------------------------------------


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def srgb_to_lin(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(
    v: float,
    cool: float = 0.0,
    warm: float = 0.0,
    moss: float = 0.0,
) -> tuple[float, float, float, float]:
    """Smooth sRGB vertex colour kept >= 0.63 so exported linear COLOR_0 stays >= 0.35."""
    v = max(0.63, min(0.99, v))
    return (
        clamp01(v - cool * 0.034 + warm * 0.022 - moss * 0.028),
        clamp01(v - cool * 0.012 + warm * 0.010 + moss * 0.014),
        clamp01(v + cool * 0.036 - warm * 0.018 - moss * 0.016),
        1.0,
    )


def _wood_u_in_lane(t01: float, lane: int) -> float:
    """Keep wood U cleanly inside one plank lane of mat_alpine_wood.png (4 lanes)."""
    lane = lane % 4
    u0 = lane * 0.25 + 0.034
    u1 = (lane + 1) * 0.25 - 0.034
    return u0 + clamp01(t01) * (u1 - u0)


# ---------------------------------------------------------------------------
# Read-only shared matte materials
# ---------------------------------------------------------------------------


def make_materials() -> tuple[list[bpy.types.Material], dict[str, int]]:
    mats: list[bpy.types.Material] = []
    idx_by_name: dict[str, int] = {}
    images: dict[str, bpy.types.Image] = {}

    for key, fname in TEX_FILES.items():
        path = os.path.join(TEX_DIR, fname)
        assert os.path.isfile(path), f"Required shared texture missing: {path}"
        img = bpy.data.images.load(path, check_existing=True)
        img.name = fname
        images[key] = img

    for i, (mname, tkey, tint_hex, rough) in enumerate(MATERIAL_DEFS):
        mat = bpy.data.materials.new(mname)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0

        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = images[tkey]

        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "COLOR_0"

        mix_ao = nt.nodes.new("ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0

        if tint_hex is not None:
            mix_tint = nt.nodes.new("ShaderNodeMix")
            mix_tint.data_type = "RGBA"
            mix_tint.blend_type = "MULTIPLY"
            mix_tint.inputs["Factor"].default_value = 1.0
            mix_tint.inputs["B"].default_value = hex_lin_rgba(tint_hex)
            nt.links.new(tex.outputs["Color"], mix_tint.inputs["A"])
            nt.links.new(mix_tint.outputs["Result"], mix_ao.inputs["A"])
        else:
            nt.links.new(tex.outputs["Color"], mix_ao.inputs["A"])

        nt.links.new(vcol.outputs["Color"], mix_ao.inputs["B"])
        nt.links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        mats.append(mat)
        idx_by_name[mname] = i

    return mats, idx_by_name


# ---------------------------------------------------------------------------
# Outward-wound per-shell BMesh builders (NEVER global recalc_face_normals!)
# ---------------------------------------------------------------------------


def _shell_signed_vol6(faces: list[bmesh.types.BMFace]) -> float:
    vol6 = 0.0
    for f in faces:
        verts = f.verts
        if len(verts) < 3:
            continue
        p0 = verts[0].co
        for k in range(1, len(verts) - 1):
            vol6 += p0.dot(verts[k].co.cross(verts[k + 1].co))
    return vol6


def _ensure_shell_outward(faces: list[bmesh.types.BMFace]) -> None:
    if _shell_signed_vol6(faces) < 0.0:
        for f in faces:
            f.normal_flip()
    assert _shell_signed_vol6(faces) > 0.0, "Degenerate or inverted closed shell"


def _shade_vert(
    p: Vector,
    n: Vector,
    ao_lo: float,
    ao_hi: float,
    z_lo: float,
    z_hi: float,
    weather_base: bool = False,
    symmetric_faces: bool = False,
) -> tuple[float, float, float, float]:
    span = max(0.05, z_hi - z_lo)
    t_z = clamp01((p.z - z_lo) / span)
    base_ao = ao_lo + (ao_hi - ao_lo) * (0.28 + 0.72 * t_z)
    up_lift = 0.040 * max(0.0, n.z)
    down_drop = 0.082 * max(0.0, -n.z)
    if symmetric_faces:
        # Both front (-Y) and back (+Y) blank faces receive balanced warm illumination
        face_lift = 0.022 * abs(n.y)
        cool_side = 0.35 * max(0.0, -n.z) + 0.25 * (1.0 - t_z)
        sun_warm = 0.48 * max(0.0, n.z) + 0.32 * abs(n.y)
    else:
        # Front face (-Y in Blender = +Z in glTF) gets subtle warm lift
        face_lift = 0.022 * max(0.0, -n.y)
        cool_side = 0.45 * max(0.0, n.y) + 0.52 * max(0.0, -n.z) + 0.36 * (1.0 - t_z)
        sun_warm = 0.52 * max(0.0, n.z) + 0.34 * max(0.0, -n.y)
    moss = 0.0
    if weather_base and -0.05 <= p.z <= 0.36:
        moss = 0.50 * (1.0 - clamp01((p.z + 0.05) / 0.41))
    shade = base_ao + up_lift + face_lift - down_drop
    if p.z < 0.0:
        buried_t = clamp01(-p.z / abs(BURIED_Z0))
        shade = max(0.65, shade - 0.07 * buried_t)
        cool_side += 0.42 * buried_t
    return ao_col(shade, cool=clamp01(cool_side), warm=clamp01(sun_warm), moss=clamp01(moss))


def _tag_shell(
    faces: list[bmesh.types.BMFace],
    uv_layer,
    col_layer,
    mat_idx: int,
    uv_scale: float = 0.55,
    ao_lo: float = 0.75,
    ao_hi: float = 0.98,
    z_lo: float = BURIED_Z0,
    z_hi: float = PEAK_TOP_Z,
    uv_mode: str = "world",
    wood_lane: int = 0,
    local_inv: Matrix | None = None,
    weather_base: bool = False,
    symmetric_faces: bool = False,
    flat_shading: bool = False,
) -> None:
    _ensure_shell_outward(faces)
    for f in faces:
        f.material_index = mat_idx
        f.smooth = not flat_shading
        f.normal_update()
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            p = loop.vert.co
            if uv_mode == "wood_z":
                if az >= ax and az >= ay:
                    u = _wood_u_in_lane(0.5 + p.x * 1.4, wood_lane)
                    v = p.y * uv_scale + 0.5
                elif ax >= ay:
                    u = _wood_u_in_lane(0.5 + p.y * 1.6, wood_lane)
                    v = p.z * uv_scale + 0.25
                else:
                    u = _wood_u_in_lane(0.5 + p.x * 1.6, wood_lane)
                    v = p.z * uv_scale + 0.25
            elif uv_mode == "wood_x":
                # Horizontal rails, tie beam, purlins running along X
                u = _wood_u_in_lane(0.5 + (p.y + p.z) * 2.0, wood_lane)
                v = p.x * uv_scale + 0.40
            elif uv_mode == "wood_y":
                # Transverse rafters & corbel arms running along Y
                u = _wood_u_in_lane(0.5 + (p.x + p.z) * 2.0, wood_lane)
                v = p.y * uv_scale + 0.40
            elif uv_mode == "wood_local_x" and local_inv is not None:
                pl = local_inv @ p
                u = _wood_u_in_lane(0.5 + (pl.z + pl.y) * 2.2, wood_lane)
                v = pl.x * uv_scale + 0.35
            elif uv_mode == "wood_local_y" and local_inv is not None:
                pl = local_inv @ p
                u = _wood_u_in_lane(0.5 + (pl.x + pl.z) * 2.2, wood_lane)
                v = pl.y * uv_scale + 0.35
            elif uv_mode == "roof_shingle" and local_inv is not None:
                # Shingle courses run horizontally along X (U), stepping down slope along Y (V)
                pl = local_inv @ p
                u = pl.x * uv_scale + 0.5
                v = pl.y * (uv_scale * 1.35) + 0.5
            elif uv_mode == "plank_h":
                # Clean horizontal board face UVs (stretch gently along X for calm matte texture)
                u = p.x * (uv_scale * 0.45) + 0.5
                v = p.z * (uv_scale * 1.15) + 0.5
            else:
                if az >= ax and az >= ay:
                    u, v = p.x * uv_scale + 0.5, p.y * uv_scale + 0.5
                elif ax >= ay:
                    u, v = p.y * uv_scale + 0.5, p.z * uv_scale + 0.5
                else:
                    u, v = p.x * uv_scale + 0.5, p.z * uv_scale + 0.5
            loop[uv_layer].uv = (u, v)
            loop[col_layer] = _shade_vert(
                p,
                n,
                ao_lo,
                ao_hi,
                z_lo,
                z_hi,
                weather_base=weather_base,
                symmetric_faces=symmetric_faces,
            )


def _chamfer_oct_ring(
    cx: float, cy: float, w: float, d: float, c: float
) -> list[tuple[float, float]]:
    """CCW 8-vertex chamfered rectangle/octagon in XY centered at (cx, cy)."""
    hx, hy = w * 0.5, d * 0.5
    c = min(c, hx * 0.85, hy * 0.85)
    return [
        (cx - hx + c, cy - hy),
        (cx + hx - c, cy - hy),
        (cx + hx, cy - hy + c),
        (cx + hx, cy + hy - c),
        (cx + hx - c, cy + hy),
        (cx - hx + c, cy + hy),
        (cx - hx, cy + hy - c),
        (cx - hx, cy - hy + c),
    ]


def add_chamfer_loft(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    rings_spec: list[tuple[float, float, float, float]],
    uv_scale: float = 0.72,
    ao_lo: float = 0.70,
    ao_hi: float = 0.94,
    uv_mode: str = "world",
    wood_lane: int = 0,
    weather_base: bool = False,
) -> None:
    """Multi-ring closed 8-sided chamfered loft `(z, w, d, c)` (strictly outward-wound)."""
    rings = [
        [bm.verts.new((x, y, z)) for x, y in _chamfer_oct_ring(cx, cy, w, d, c)]
        for z, w, d, c in rings_spec
    ]
    n = len(rings[0])
    faces = [
        bm.faces.new(tuple(reversed(rings[0]))),
        bm.faces.new(tuple(rings[-1])),
    ]
    for ri in range(len(rings) - 1):
        ra, rb = rings[ri], rings[ri + 1]
        for i in range(n):
            j = (i + 1) % n
            faces.append(bm.faces.new((ra[i], ra[j], rb[j], rb[i])))
    zs = [z for z, _, _, _ in rings_spec]
    _tag_shell(
        faces,
        uv_layer,
        col_layer,
        mat_idx,
        uv_scale=uv_scale,
        ao_lo=ao_lo,
        ao_hi=ao_hi,
        z_lo=min(zs),
        z_hi=max(zs),
        uv_mode=uv_mode,
        wood_lane=wood_lane,
        weather_base=weather_base,
    )


def add_chamfer_prism(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    w0: float,
    d0: float,
    c0: float,
    w1: float,
    d1: float,
    c1: float,
    uv_scale: float = 0.65,
    ao_lo: float = 0.74,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    wood_lane: int = 0,
    weather_base: bool = False,
) -> None:
    """Tapered closed 8-sided chamfered prism along Z (strictly outward-wound)."""
    pts0 = _chamfer_oct_ring(cx, cy, w0, d0, c0)
    pts1 = _chamfer_oct_ring(cx, cy, w1, d1, c1)
    r0 = [bm.verts.new((x, y, z0)) for x, y in pts0]
    r1 = [bm.verts.new((x, y, z1)) for x, y in pts1]
    n = len(r0)
    faces = [
        bm.faces.new(tuple(reversed(r0))),
        bm.faces.new(tuple(r1)),
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((r0[i], r0[j], r1[j], r1[i])))
    _tag_shell(
        faces,
        uv_layer,
        col_layer,
        mat_idx,
        uv_scale=uv_scale,
        ao_lo=ao_lo,
        ao_hi=ao_hi,
        z_lo=z0,
        z_hi=z1,
        uv_mode=uv_mode,
        wood_lane=wood_lane,
        weather_base=weather_base,
    )


def add_extruded_poly_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    pts_yz: list[tuple[float, float]],
    x0: float,
    x1: float,
    xform: Matrix | None = None,
    uv_scale: float = 0.60,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    wood_lane: int = 0,
    symmetric_faces: bool = False,
    flat_shading: bool = False,
) -> None:
    """Extrude a convex 2D polygon in local (Y, Z) along local X in [x0, x1]."""
    xf = xform if xform is not None else Matrix.Identity(4)
    n = len(pts_yz)
    left = [bm.verts.new(xf @ Vector((x0, y, z))) for y, z in pts_yz]
    right = [bm.verts.new(xf @ Vector((x1, y, z))) for y, z in pts_yz]
    faces = [
        bm.faces.new(tuple(reversed(left))),
        bm.faces.new(tuple(right)),
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((left[i], left[j], right[j], right[i])))
    zs = [v.co.z for v in left + right]
    _tag_shell(
        faces,
        uv_layer,
        col_layer,
        mat_idx,
        uv_scale=uv_scale,
        ao_lo=ao_lo,
        ao_hi=ao_hi,
        z_lo=min(zs),
        z_hi=max(zs),
        uv_mode=uv_mode,
        wood_lane=wood_lane,
        local_inv=xf.inverted(),
        symmetric_faces=symmetric_faces,
        flat_shading=flat_shading,
    )


def add_extruded_poly_y(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    pts_xz: list[tuple[float, float]],
    y0: float,
    y1: float,
    xform: Matrix | None = None,
    uv_scale: float = 0.60,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    wood_lane: int = 0,
    symmetric_faces: bool = False,
) -> None:
    """Extrude a convex 2D polygon in local (X, Z) along local Y in [y0, y1]."""
    xf = xform if xform is not None else Matrix.Identity(4)
    n = len(pts_xz)
    front = [bm.verts.new(xf @ Vector((x, y0, z))) for x, z in pts_xz]
    back = [bm.verts.new(xf @ Vector((x, y1, z))) for x, z in pts_xz]
    faces = [
        bm.faces.new(tuple(front)),
        bm.faces.new(tuple(reversed(back))),
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((front[i], back[i], back[j], front[j])))
    zs = [v.co.z for v in front + back]
    _tag_shell(
        faces,
        uv_layer,
        col_layer,
        mat_idx,
        uv_scale=uv_scale,
        ao_lo=ao_lo,
        ao_hi=ao_hi,
        z_lo=min(zs),
        z_hi=max(zs),
        uv_mode=uv_mode,
        wood_lane=wood_lane,
        local_inv=xf.inverted(),
        symmetric_faces=symmetric_faces,
    )


def add_box_local(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    xform: Matrix | None = None,
    uv_scale: float = 0.60,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    wood_lane: int = 0,
    symmetric_faces: bool = False,
) -> None:
    add_extruded_poly_y(
        bm,
        uv_layer,
        col_layer,
        mat_idx,
        [(x0, z0), (x1, z0), (x1, z1), (x0, z1)],
        y0=y0,
        y1=y1,
        xform=xform,
        uv_scale=uv_scale,
        ao_lo=ao_lo,
        ao_hi=ao_hi,
        uv_mode=uv_mode,
        wood_lane=wood_lane,
        symmetric_faces=symmetric_faces,
    )


def add_chamfer_beam_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    x0: float,
    x1: float,
    cy: float,
    cz: float,
    d_y: float,
    h_z: float,
    chamfer: float,
    xform: Matrix | None = None,
    uv_scale: float = 0.55,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
    uv_mode: str = "wood_x",
    wood_lane: int = 0,
    symmetric_faces: bool = False,
    flat_shading: bool = False,
) -> None:
    """Horizontal chamfered 8-sided beam running along X in [x0, x1]."""
    hy, hz = d_y * 0.5, h_z * 0.5
    c = min(chamfer, hy * 0.85, hz * 0.85)
    pts_yz = [
        (cy - hy + c, cz - hz),
        (cy + hy - c, cz - hz),
        (cy + hy, cz - hz + c),
        (cy + hy, cz + hz - c),
        (cy + hy - c, cz + hz),
        (cy - hy + c, cz + hz),
        (cy - hy, cz + hz - c),
        (cy - hy, cz - hz + c),
    ]
    add_extruded_poly_x(
        bm,
        uv_layer,
        col_layer,
        mat_idx,
        pts_yz,
        x0=x0,
        x1=x1,
        xform=xform,
        uv_scale=uv_scale,
        ao_lo=ao_lo,
        ao_hi=ao_hi,
        uv_mode=uv_mode,
        wood_lane=wood_lane,
        symmetric_faces=symmetric_faces,
        flat_shading=flat_shading,
    )


def add_lathe_z(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    profile_rz: list[tuple[float, float]],
    segs: int = 6,
    uv_scale: float = 1.4,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
) -> None:
    """Closed multi-ring vertical lathe shell along Z (strictly outward-wound)."""
    rings = []
    for r, z in profile_rz:
        ring = []
        for k in range(segs):
            a = 2.0 * math.pi * k / segs
            ring.append(bm.verts.new((cx + r * math.cos(a), cy + r * math.sin(a), z)))
        rings.append(ring)
    faces = [
        bm.faces.new(tuple(reversed(rings[0]))),
        bm.faces.new(tuple(rings[-1])),
    ]
    for ri in range(len(rings) - 1):
        ra, rb = rings[ri], rings[ri + 1]
        for k in range(segs):
            kn = (k + 1) % segs
            faces.append(bm.faces.new((ra[k], ra[kn], rb[kn], rb[k])))
    zs = [z for _, z in profile_rz]
    _tag_shell(
        faces,
        uv_layer,
        col_layer,
        mat_idx,
        uv_scale=uv_scale,
        ao_lo=ao_lo,
        ao_hi=ao_hi,
        z_lo=min(zs),
        z_hi=max(zs),
    )


# ---------------------------------------------------------------------------
# Hero Geometry Assembly — `pp_sign_wood`
# ---------------------------------------------------------------------------


def build_sign_wood(
    mats: list[bpy.types.Material], m: dict[str, int]
) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("COLOR_0")

    stone = m["SignStone"]
    wood_dark = m["SignLarchDark"]
    wood_warm = m["SignLarchWarm"]
    board_honey = m["SignBoardHoney"]
    roof_shingle = m["SignShingleRoof"]
    iron = m["SignIron"]
    snow = m["SignSnow"]

    # Board vertical & horizontal bounds
    clear_hx = CLEAR_OPENING_W * 0.5   # 0.970 m (text zone is 0.950 m)
    clear_hz = CLEAR_OPENING_H * 0.5   # 0.445 m (text zone is 0.425 m)
    board_z0 = BOARD_CENTER_Z - clear_hz  # 1.405 m
    board_z1 = BOARD_CENTER_Z + clear_hz  # 2.295 m

    # -----------------------------------------------------------------------
    # 1. TWIN LOW STEPPED GRANITE FOOTING COLLARS & CHAMFERED WEATH-LARCH POSTS
    #    Both stone footings and timber post cores extend solidly down to
    #    Z = -0.900 m (closed caps) so the sign seats cleanly on 35 deg verges.
    #    Footprint stays strictly <= 1.19 m radius (< 1.20 m clearance budget).
    # -----------------------------------------------------------------------
    for side_idx, sign_x in enumerate((-1.0, 1.0)):
        px = sign_x * POST_X
        # Shift lowest granite plinth 2.5 cm inward so outer chamfer stays <= 1.185 m
        sx = sign_x * (POST_X - 0.025)

        # 1a) Seamless buried granite footing -> stepped ground curb (Z = -0.90..+0.20 m)
        add_chamfer_loft(
            bm,
            uv_layer,
            col_layer,
            stone,
            sx,
            0.0,
            [
                (BURIED_Z0, 0.295, 0.340, 0.068),
                (0.00, 0.290, 0.335, 0.065),
                (0.20, 0.270, 0.315, 0.060),
            ],
            uv_scale=0.82,
            ao_lo=0.70,
            ao_hi=0.92,
            weather_base=True,
        )

        # 1b) Tapered chamfered granite mid-collar (Z = 0.19 .. 0.43 m)
        add_chamfer_prism(
            bm,
            uv_layer,
            col_layer,
            stone,
            sign_x * (POST_X - 0.010),
            0.0,
            0.19,
            0.43,
            w0=0.250,
            d0=0.285,
            c0=0.052,
            w1=0.215,
            d1=0.235,
            c1=0.044,
            uv_scale=0.84,
            ao_lo=0.78,
            ao_hi=0.95,
            weather_base=True,
        )

        # 1c) Beveled granite cap collar (Z = 0.42 .. 0.51 m)
        add_chamfer_prism(
            bm,
            uv_layer,
            col_layer,
            stone,
            px,
            0.0,
            0.42,
            0.51,
            w0=0.228,
            d0=0.248,
            c0=0.046,
            w1=0.180,
            d1=0.190,
            c1=0.036,
            uv_scale=0.86,
            ao_lo=0.84,
            ao_hi=0.98,
        )

        # 1d) Forged-iron post-boot collar & bolt bosses clamping larch post to stone cap
        add_chamfer_prism(
            bm,
            uv_layer,
            col_layer,
            iron,
            px,
            0.0,
            0.50,
            0.61,
            w0=0.172,
            d0=0.172,
            c0=0.032,
            w1=0.165,
            d1=0.165,
            c1=0.030,
            uv_scale=1.35,
            ao_lo=0.78,
            ao_hi=0.95,
        )
        # Front/back bolt boss on iron post boot
        add_box_local(
            bm,
            uv_layer,
            col_layer,
            iron,
            px - 0.018,
            px + 0.018,
            -0.098,
            0.098,
            0.538,
            0.574,
            uv_scale=1.70,
            ao_lo=0.82,
            ao_hi=0.98,
        )

        # 1e) Sturdy chamfered weathered-larch vertical post (Z = -0.90 .. 2.63 m)
        add_chamfer_prism(
            bm,
            uv_layer,
            col_layer,
            wood_dark,
            px,
            0.0,
            BURIED_Z0,
            2.635,
            w0=0.146,
            d0=0.146,
            c0=0.025,
            w1=0.136,
            d1=0.136,
            c1=0.023,
            uv_scale=0.52,
            ao_lo=0.76,
            ao_hi=0.98,
            uv_mode="wood_z",
            wood_lane=(side_idx * 2 + 1) % 4,
            weather_base=True,
        )

        # 1f) Flared wooden capital corbel block right under the tie-beam (Z = 2.42..2.52 m)
        add_chamfer_prism(
            bm,
            uv_layer,
            col_layer,
            wood_warm,
            px,
            0.0,
            2.42,
            2.51,
            w0=0.155,
            d0=0.155,
            c0=0.026,
            w1=0.188,
            d1=0.195,
            c1=0.030,
            uv_scale=0.60,
            ao_lo=0.80,
            ao_hi=0.96,
            uv_mode="wood_z",
            wood_lane=2,
        )

    # -----------------------------------------------------------------------
    # 2. CLEAN, FLAT, BLANK HORIZONTAL HONEY-LARCH PLANK SIGNBOARD PANEL
    #    - 4 stacked horizontal tongue-and-groove planks with subtle 2.5 mm
    #      recessed V-chamfer seams and gentle board-to-board tone variation.
    #    - Front face strictly planar at Blender Y = -0.040 m (glTF Z = +0.040 m).
    #    - Back face strictly planar at Blender Y = +0.040 m (glTF Z = -0.040 m).
    #    - ZERO text, ZERO stripes, ZERO hardware anywhere inside 1.94 x 0.89 m.
    # -----------------------------------------------------------------------
    n_planks = 4
    plank_z0_all = board_z0 - 0.012   # tucked 1.2 cm inside bottom frame rabbet
    plank_z1_all = board_z1 + 0.012   # tucked 1.2 cm inside top frame rabbet
    plank_h = (plank_z1_all - plank_z0_all) / n_planks
    plank_x_half = clear_hx + 0.016   # tucked 1.6 cm inside left/right stiles

    # Subtle natural honey-larch plank tone steps (all within 0.70..0.75 sRGB lum)
    plank_tones = [
        (0.915, 0.945),
        (0.938, 0.968),
        (0.922, 0.952),
        (0.942, 0.972),
    ]
    for pi in range(n_planks):
        pz0 = plank_z0_all + pi * plank_h
        pz1 = pz0 + plank_h
        pcz = 0.5 * (pz0 + pz1)
        ao_lo_p, ao_hi_p = plank_tones[pi]
        # Crisp 2.5 mm horizontal V-chamfer on top & bottom edges -> planar front/back faces
        add_chamfer_beam_x(
            bm,
            uv_layer,
            col_layer,
            board_honey,
            -plank_x_half,
            plank_x_half,
            0.0,
            pcz,
            d_y=BOARD_HALF_D * 2.0,
            h_z=plank_h - 0.0005,
            chamfer=0.0022,
            uv_scale=0.55,
            ao_lo=ao_lo_p,
            ao_hi=ao_hi_p,
            uv_mode="plank_h",
            symmetric_faces=True,
            flat_shading=True,
        )

    # -----------------------------------------------------------------------
    # 3. CHUNKY CHAMFERED WEATH-LARCH OUTER SIGNBOARD FRAME & SILL
    #    Surrounds the 1.94 x 0.89 m clear blank opening cleanly without
    #    encroaching on the 1.90 x 0.85 m text zone.
    #    Frame outer faces sit at Blender Y = +/-0.062 m (only 2.2 cm proud
    #    of the blank board face) with generous chamfers for shadow-box warmth.
    # -----------------------------------------------------------------------
    frame_d = 0.124
    # 3a) Bottom frame rail (Z = 1.295 .. 1.405 m)
    add_chamfer_beam_x(
        bm,
        uv_layer,
        col_layer,
        wood_dark,
        -(POST_X - 0.025),
        +(POST_X - 0.025),
        0.0,
        1.350,
        d_y=frame_d,
        h_z=0.110,
        chamfer=0.018,
        uv_scale=0.52,
        ao_lo=0.76,
        ao_hi=0.96,
        uv_mode="wood_x",
        wood_lane=0,
        symmetric_faces=True,
    )
    # 3b) Warm-larch chamfered bottom drip-sill moulding beneath bottom rail (Z = 1.258..1.304)
    add_chamfer_beam_x(
        bm,
        uv_layer,
        col_layer,
        wood_warm,
        -(POST_X - 0.055),
        +(POST_X - 0.055),
        0.0,
        1.281,
        d_y=0.148,
        h_z=0.046,
        chamfer=0.014,
        uv_scale=0.55,
        ao_lo=0.78,
        ao_hi=0.97,
        uv_mode="wood_x",
        wood_lane=2,
        symmetric_faces=True,
    )

    # 3c) Top frame rail (Z = 2.295 .. 2.408 m)
    add_chamfer_beam_x(
        bm,
        uv_layer,
        col_layer,
        wood_dark,
        -(POST_X - 0.025),
        +(POST_X - 0.025),
        0.0,
        2.3515,
        d_y=frame_d,
        h_z=0.113,
        chamfer=0.018,
        uv_scale=0.52,
        ao_lo=0.78,
        ao_hi=0.97,
        uv_mode="wood_x",
        wood_lane=3,
        symmetric_faces=True,
    )

    # 3d) Left & right vertical inner frame stiles (strictly outside |X| >= 0.970 m!)
    for side_idx, sign_x in enumerate((-1.0, 1.0)):
        stile_cx = sign_x * (clear_hx + 0.030)  # spans |X| in [0.970, 1.030]
        add_chamfer_prism(
            bm,
            uv_layer,
            col_layer,
            wood_dark,
            stile_cx,
            0.0,
            board_z0 - 0.025,
            board_z1 + 0.025,
            w0=0.060,
            d0=frame_d,
            c0=0.014,
            w1=0.060,
            d1=frame_d,
            c1=0.014,
            uv_scale=0.55,
            ao_lo=0.77,
            ao_hi=0.96,
            uv_mode="wood_z",
            wood_lane=(side_idx + 1) % 4,
        )

    # 3e) Forged-iron suspension straps & corner rail clamps (strictly outside text zone!)
    for sign_x in (-1.0, 1.0):
        # Upper vertical suspension strap linking top rail (Z=2.34) to roof tie-beam (Z=2.55)
        sx = sign_x * 0.78
        add_box_local(
            bm,
            uv_layer,
            col_layer,
            iron,
            sx - 0.028,
            sx + 0.028,
            -0.072,
            0.072,
            2.332,
            2.548,
            uv_scale=1.50,
            ao_lo=0.78,
            ao_hi=0.96,
            symmetric_faces=True,
        )
        # Bolt bosses on upper suspension strap (on top rail & tie beam, well above Z = 2.295)
        for bz in (2.365, 2.525):
            add_box_local(
                bm,
                uv_layer,
                col_layer,
                iron,
                sx - 0.015,
                sx + 0.015,
                -0.084,
                0.084,
                bz - 0.015,
                bz + 0.015,
                uv_scale=1.80,
                ao_lo=0.83,
                ao_hi=0.99,
                symmetric_faces=True,
            )

        # Forged-iron post-to-frame cheek straps at top and bottom rail joints
        px = sign_x * POST_X
        for rz in (1.350, 2.352):
            add_box_local(
                bm,
                uv_layer,
                col_layer,
                iron,
                px - 0.080,
                px + 0.080,
                -0.080,
                0.080,
                rz - 0.026,
                rz + 0.026,
                uv_scale=1.45,
                ao_lo=0.78,
                ao_hi=0.96,
                symmetric_faces=True,
            )
            add_box_local(
                bm,
                uv_layer,
                col_layer,
                iron,
                px - 0.016,
                px + 0.016,
                -0.092,
                0.092,
                rz - 0.016,
                rz + 0.016,
                uv_scale=1.80,
                ao_lo=0.83,
                ao_hi=0.99,
                symmetric_faces=True,
            )

    # -----------------------------------------------------------------------
    # 4. DIAGONAL KNEE BRACES (Lower structural braces + upper eave corbels)
    # -----------------------------------------------------------------------
    for side_idx, sign_x in enumerate((-1.0, 1.0)):
        # 4a) Lower diagonal weathered-larch knee brace from post up to bottom sill
        p_a = Vector((sign_x * (POST_X - 0.040), 0.0, 0.905))
        p_b = Vector((sign_x * 0.610, 0.0, 1.315))
        mid = 0.5 * (p_a + p_b)
        vec = p_b - p_a
        blen = vec.length
        ang_y = math.atan2(-vec.z, vec.x)
        brace_xf = Matrix.Translation(mid) @ Matrix.Rotation(ang_y, 4, "Y")
        add_chamfer_beam_x(
            bm,
            uv_layer,
            col_layer,
            wood_warm,
            -blen * 0.5,
            +blen * 0.5,
            0.0,
            0.0,
            d_y=0.090,
            h_z=0.088,
            chamfer=0.016,
            xform=brace_xf,
            uv_scale=0.60,
            ao_lo=0.77,
            ao_hi=0.96,
            uv_mode="wood_local_x",
            wood_lane=(side_idx + 2) % 4,
            symmetric_faces=True,
        )
        # Forged-iron wooden-peg / bolt pin heads anchoring knee brace ends
        for pin_p in (
            Vector((sign_x * (POST_X - 0.070), 0.0, 0.940)),
            Vector((sign_x * 0.660, 0.0, 1.280)),
        ):
            add_box_local(
                bm,
                uv_layer,
                col_layer,
                iron,
                pin_p.x - 0.015,
                pin_p.x + 0.015,
                -0.056,
                0.056,
                pin_p.z - 0.015,
                pin_p.z + 0.015,
                uv_scale=1.80,
                ao_lo=0.82,
                ao_hi=0.98,
                symmetric_faces=True,
            )

        # 4b) Front & back carved diagonal eave-support corbel brackets under roof rafters
        px = sign_x * POST_X
        for sign_y in (-1.0, 1.0):
            corbel_pts = [
                (sign_y * 0.055, 2.435),
                (sign_y * 0.220, 2.660),
                (sign_y * 0.220, 2.710),
                (sign_y * 0.055, 2.680),
            ]
            if sign_y < 0.0:
                corbel_pts = list(reversed(corbel_pts))
            add_extruded_poly_x(
                bm,
                uv_layer,
                col_layer,
                wood_warm,
                corbel_pts,
                x0=px - 0.036,
                x1=px + 0.036,
                uv_scale=0.65,
                ao_lo=0.78,
                ao_hi=0.96,
                uv_mode="wood_y",
                wood_lane=1,
                symmetric_faces=True,
            )

    # -----------------------------------------------------------------------
    # 5. PITCHED SPLIT-SHINGLE ALPINE WEATHER HOOD, EXPOSED RAFTERS, PURLINS,
    #    BARGEBOARDS, RIDGE CAP & SUBTLE SNOW TRIM (Z = 2.49 .. 2.975 m)
    # -----------------------------------------------------------------------
    # 5a) Heavy horizontal chamfered header tie-beam spanning past both posts
    add_chamfer_beam_x(
        bm,
        uv_layer,
        col_layer,
        wood_dark,
        -1.155,
        +1.155,
        0.0,
        2.555,
        d_y=0.142,
        h_z=0.094,
        chamfer=0.017,
        uv_scale=0.50,
        ao_lo=0.80,
        ao_hi=0.98,
        uv_mode="wood_x",
        wood_lane=0,
        symmetric_faces=True,
    )

    # 5b) Gable attic core block tucked cleanly high inside the pitched roof slopes
    roof_pitch = math.radians(33.0)
    ridge_z = 2.865
    eave_y = 0.282   # half-depth = 0.282 m -> total hood depth = 0.564 m
    gable_pts = [
        (-0.185, 2.635),
        (+0.185, 2.635),
        (+0.185, 2.695),
        (0.000, ridge_z - 0.030),
        (-0.185, 2.695),
    ]
    add_extruded_poly_x(
        bm,
        uv_layer,
        col_layer,
        wood_warm,
        gable_pts,
        x0=-1.045,
        x1=+1.045,
        uv_scale=0.58,
        ao_lo=0.79,
        ao_hi=0.95,
        uv_mode="wood_x",
        wood_lane=1,
        symmetric_faces=True,
    )

    # 5c) Exposed alpine bargeboards at both gable ends (X = +/-1.125 m)
    barge_pts = [
        (-0.278, 2.625),
        (+0.278, 2.625),
        (+0.278, 2.662),
        (0.000, ridge_z - 0.004),
        (-0.278, 2.662),
    ]
    for x0_b, x1_b in ((-1.148, -1.106), (+1.106, +1.148)):
        add_extruded_poly_x(
            bm,
            uv_layer,
            col_layer,
            wood_warm,
            barge_pts,
            x0=x0_b,
            x1=x1_b,
            uv_scale=0.60,
            ao_lo=0.82,
            ao_hi=0.98,
            uv_mode="wood_y",
            wood_lane=2,
            symmetric_faces=True,
        )

    # 5d) Exposed underside rafters at 4 stations along X (visible from rider eye level!)
    for rx in (-0.98, -0.34, +0.34, +0.98):
        for side_y in (-1.0, 1.0):
            r_xf = (
                Matrix.Translation((rx, 0.0, ridge_z - 0.032))
                @ Matrix.Rotation(-side_y * roof_pitch, 4, "X")
            )
            ry0, ry1 = (-0.315, 0.015) if side_y < 0.0 else (-0.015, 0.315)
            add_box_local(
                bm,
                uv_layer,
                col_layer,
                wood_warm,
                -0.025,
                +0.025,
                ry0,
                ry1,
                -0.044,
                0.000,
                xform=r_xf,
                uv_scale=0.62,
                ao_lo=0.82,
                ao_hi=0.97,
                uv_mode="wood_local_y",
                wood_lane=3,
                symmetric_faces=True,
            )

    # 5e) Exposed alpine purlin tails protruding cleanly past the bargeboards (X = +/-1.172 m)
    for py, pz, pw, ph in (
        (0.000, ridge_z - 0.055, 0.062, 0.056),
        (-0.228, 2.650, 0.050, 0.048),
        (+0.228, 2.650, 0.050, 0.048),
    ):
        add_chamfer_beam_x(
            bm,
            uv_layer,
            col_layer,
            wood_warm,
            -1.172,
            +1.172,
            py,
            pz,
            d_y=pw,
            h_z=ph,
            chamfer=0.009,
            uv_scale=0.58,
            ao_lo=0.82,
            ao_hi=0.98,
            uv_mode="wood_x",
            wood_lane=1,
            symmetric_faces=True,
        )

    # 5f) Front (-Y) and Back (+Y) pitched wooden roof soffit + split-shingle slabs
    roof_hx = 1.152
    slope_len = eave_y / math.cos(roof_pitch)  # ~0.336 m
    for side_y in (-1.0, 1.0):
        roof_xf = (
            Matrix.Translation((0.0, 0.0, ridge_z))
            @ Matrix.Rotation(-side_y * roof_pitch, 4, "X")
        )
        if side_y < 0.0:
            sy0, sy1 = -(slope_len + 0.005), 0.015
        else:
            sy0, sy1 = -0.015, +(slope_len + 0.005)

        # Lower timber soffit / fascia plank layer
        add_box_local(
            bm,
            uv_layer,
            col_layer,
            wood_warm,
            -roof_hx + 0.006,
            +roof_hx - 0.006,
            sy0 * 0.98,
            sy1 * 0.98,
            -0.036,
            -0.008,
            xform=roof_xf,
            uv_scale=0.55,
            ao_lo=0.81,
            ao_hi=0.96,
            uv_mode="wood_local_x",
            wood_lane=2,
            symmetric_faces=True,
        )
        # Upper weathered alpine split-shingle cladding layer (real overhang lip!)
        add_box_local(
            bm,
            uv_layer,
            col_layer,
            roof_shingle,
            -roof_hx,
            +roof_hx,
            sy0,
            sy1,
            -0.010,
            +0.024,
            xform=roof_xf,
            uv_scale=1.18,
            ao_lo=0.84,
            ao_hi=0.99,
            uv_mode="roof_shingle",
            symmetric_faces=True,
        )

    # 5g) Chamfered weathered-larch / forged-iron V-ridge cap running along roof crest
    ridge_pts = [
        (-0.068, ridge_z + 0.002),
        (+0.068, ridge_z + 0.002),
        (+0.068, ridge_z + 0.028),
        (0.000, ridge_z + 0.062),
        (-0.068, ridge_z + 0.028),
    ]
    add_extruded_poly_x(
        bm,
        uv_layer,
        col_layer,
        wood_dark,
        ridge_pts,
        x0=-roof_hx - 0.008,
        x1=+roof_hx + 0.008,
        uv_scale=0.58,
        ao_lo=0.82,
        ao_hi=0.98,
        uv_mode="wood_x",
        wood_lane=0,
        symmetric_faces=True,
    )
    # Forged-iron ridge saddle band at center + twin sculpted finial pegs near gable peaks
    add_extruded_poly_x(
        bm,
        uv_layer,
        col_layer,
        iron,
        [
            (-0.074, ridge_z + 0.000),
            (+0.074, ridge_z + 0.000),
            (+0.074, ridge_z + 0.032),
            (0.000, ridge_z + 0.068),
            (-0.074, ridge_z + 0.032),
        ],
        x0=-0.055,
        x1=+0.055,
        uv_scale=1.50,
        ao_lo=0.82,
        ao_hi=0.98,
        symmetric_faces=True,
    )
    for fx in (-1.055, +1.055):
        add_lathe_z(
            bm,
            uv_layer,
            col_layer,
            iron,
            fx,
            0.0,
            [
                (0.030, ridge_z + 0.044),
                (0.038, ridge_z + 0.072),
                (0.010, PEAK_TOP_Z),
            ],
            segs=6,
            uv_scale=1.60,
            ao_lo=0.83,
            ao_hi=0.99,
        )

    # 5h) Subtle, restrained alpine snow-lip trim hugging the upper ridge shoulders
    #     Leaves >75% of the weathered split-shingle roof clearly visible!
    snow_front_xf = (
        Matrix.Translation((0.0, 0.0, ridge_z + 0.022))
        @ Matrix.Rotation(+roof_pitch, 4, "X")
    )
    add_extruded_poly_x(
        bm,
        uv_layer,
        col_layer,
        snow,
        [(-0.165, -0.002), (-0.052, 0.000), (-0.075, 0.028), (-0.140, 0.018)],
        x0=-1.040,
        x1=-0.260,
        xform=snow_front_xf,
        uv_scale=0.80,
        ao_lo=0.91,
        ao_hi=0.99,
        symmetric_faces=True,
    )
    add_extruded_poly_x(
        bm,
        uv_layer,
        col_layer,
        snow,
        [(-0.135, -0.002), (-0.052, 0.000), (-0.072, 0.024), (-0.112, 0.015)],
        x0=+0.480,
        x1=+1.010,
        xform=snow_front_xf,
        uv_scale=0.80,
        ao_lo=0.91,
        ao_hi=0.99,
        symmetric_faces=True,
    )
    snow_back_xf = (
        Matrix.Translation((0.0, 0.0, ridge_z + 0.022))
        @ Matrix.Rotation(-roof_pitch, 4, "X")
    )
    add_extruded_poly_x(
        bm,
        uv_layer,
        col_layer,
        snow,
        [(0.052, 0.000), (0.165, -0.002), (0.140, 0.018), (0.075, 0.028)],
        x0=-0.880,
        x1=+0.180,
        xform=snow_back_xf,
        uv_scale=0.80,
        ao_lo=0.91,
        ao_hi=0.99,
        symmetric_faces=True,
    )

    # -----------------------------------------------------------------------
    # Finalize mesh: smooth shading by default + selective sharp creases
    # (`EDGE_SPLIT` at 42 deg creases 45 deg chamfers & 90 deg architectural
    # corners while keeping lathe finials and curved transitions smooth!)
    # -----------------------------------------------------------------------
    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if len(mesh.color_attributes) > 0:
        mesh.color_attributes.active_color_index = 0
        mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for mat in mats:
        obj.data.materials.append(mat)

    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.split_angle = math.radians(42.0)
    mod.use_edge_angle = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)

    if len(obj.data.color_attributes) > 0:
        obj.data.color_attributes.active_color_index = 0
        obj.data.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# glTF Export & Strict Contract Verification (with URI & texture deduplication)
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object, asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)

    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    kw = dict(
        filepath=path,
        export_format="GLTF_SEPARATE",
        export_texture_dir="../textures",
        export_keep_originals=True,
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_normals=True,
        export_texcoords=True,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
        export_materials="EXPORT",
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

    # Normalize & deduplicate `images[]` URIs and `textures[]` entries strictly
    raw_images = doc.get("images", [])
    dedup_images: list[dict] = []
    uri_to_img_idx: dict[str, int] = {}
    old_to_new_img: dict[int, int] = {}

    for old_idx, img in enumerate(raw_images):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old_uri).lower()
        chosen = None
        for fname in TEX_FILES.values():
            stem = os.path.splitext(fname)[0].lower()
            if stem in raw:
                chosen = fname
                break
        assert chosen is not None, f"Could not resolve shared texture for image: {img}"
        uri = f"../textures/{chosen}"
        if uri not in uri_to_img_idx:
            uri_to_img_idx[uri] = len(dedup_images)
            dedup_images.append({"name": chosen, "uri": uri})
        old_to_new_img[old_idx] = uri_to_img_idx[uri]

    doc["images"] = dedup_images

    # Remap & deduplicate `textures[]` by (sampler, deduped_source)
    raw_textures = doc.get("textures", [])
    dedup_textures: list[dict] = []
    tex_key_to_idx: dict[tuple[int | None, int], int] = {}
    old_to_new_tex: dict[int, int] = {}

    for old_tidx, tex in enumerate(raw_textures):
        new_src = old_to_new_img[tex["source"]]
        sampler = tex.get("sampler")
        key = (sampler, new_src)
        if key not in tex_key_to_idx:
            tex_key_to_idx[key] = len(dedup_textures)
            entry = {"source": new_src}
            if sampler is not None:
                entry["sampler"] = sampler
            dedup_textures.append(entry)
        old_to_new_tex[old_tidx] = tex_key_to_idx[key]

    doc["textures"] = dedup_textures

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    def_by_name = {name: (tkey, thex, rough) for name, tkey, thex, rough in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        if "baseColorTexture" in pbr:
            old_tidx = pbr["baseColorTexture"]["index"]
            pbr["baseColorTexture"]["index"] = old_to_new_tex[old_tidx]
        pbr["metallicFactor"] = 0.0
        mname = mat.get("name", "")
        if mname in def_by_name:
            _, thex, rough = def_by_name[mname]
            pbr["roughnessFactor"] = rough
            pbr["baseColorFactor"] = (
                list(hex_lin_rgba(thex)) if thex is not None else [1.0, 1.0, 1.0, 1.0]
            )
        else:
            pbr["roughnessFactor"] = 0.92
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    for fname in TEX_FILES.values():
        dup = os.path.join(MODELS_DIR, fname)
        if os.path.isfile(dup):
            os.remove(dup)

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
        stride = bv.get("byteStride") or 2
        return [struct.unpack_from("<H", blob, start + i * stride)[0] for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5125:
        stride = bv.get("byteStride") or 4
        return [struct.unpack_from("<I", blob, start + i * stride)[0] for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5123:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 2)
        return [
            tuple(v / 65535.0 for v in struct.unpack_from(f"<{comps}H", blob, start + i * stride))
            for i in range(acc["count"])
        ]
    if atype in ("VEC3", "VEC4") and ctype == 5121:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or comps
        return [
            tuple(v / 255.0 for v in struct.unpack_from(f"<{comps}B", blob, start + i * stride))
            for i in range(acc["count"])
        ]
    if atype in ("VEC3", "VEC4") and ctype == 5126:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 4)
        return [
            struct.unpack_from(f"<{comps}f", blob, start + i * stride)
            for i in range(acc["count"])
        ]
    raise RuntimeError(f"Unsupported accessor {atype}/{ctype}")


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    bin_path = os.path.join(os.path.dirname(path), doc["buffers"][0]["uri"])
    with open(bin_path, "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"Unexpected node transform '{k}'"

    allowed_uris = {f"../textures/{fname}" for fname in TEX_FILES.values()}
    uris = []
    for img in doc.get("images", []):
        uri = img.get("uri", "")
        assert uri in allowed_uris, f"Unexpected image URI: {uri}"
        disk = os.path.normpath(os.path.join(os.path.dirname(path), uri))
        assert os.path.isfile(disk), f"Missing shared texture on disk: {disk}"
        uris.append(uri)
    assert len(uris) == len(set(uris)), f"Duplicate image URIs in glTF: {uris}"
    for fname in TEX_FILES.values():
        assert not os.path.exists(os.path.join(MODELS_DIR, fname)), (
            f"Duplicate texture found in models/: {fname}"
        )

    for mat in doc.get("materials", []):
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        pbr = mat.get("pbrMetallicRoughness", {})
        assert 0.87 <= pbr.get("roughnessFactor", 0.0) <= 0.97
        assert abs(pbr.get("metallicFactor", 1.0)) < 1e-4
        assert abs(mat["extensions"]["KHR_materials_specular"]["specularFactor"]) < 1e-4

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    all_tris = []
    normal_mismatches = 0
    surfaces = []

    front_face_zs: list[float] = []
    back_face_zs: list[float] = []
    obstructions = 0

    tz_hx = TEXT_ZONE_W * 0.5
    tz_y0 = BOARD_CENTER_Z - TEXT_ZONE_H * 0.5
    tz_y1 = BOARD_CENTER_Z + TEXT_ZONE_H * 0.5

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs and "COLOR_0" in attrs, f"Missing attrs: {list(attrs)}"
            assert "COLOR_1" not in attrs, "COLOR_1 must not be exported!"
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            nrm = _read_accessor(doc, blob, attrs["NORMAL"])
            idx = _read_accessor(doc, blob, prim["indices"])
            tri_count = len(idx) // 3
            total_tris += tri_count
            mat_name = doc["materials"][prim["material"]]["name"]
            surfaces.append((mat_name, tri_count))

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
                if fn[0] * navg[0] + fn[1] * navg[1] + fn[2] * navg[2] < 0.0:
                    normal_mismatches += 1
                all_tris.append((p0, p1, p2))

                # Measure exact blank front (+Z) and back (-Z) faces on SignBoardHoney
                if mat_name == "SignBoardHoney":
                    fn_len = max(1e-9, math.sqrt(fn[0] ** 2 + fn[1] ** 2 + fn[2] ** 2))
                    nz = fn[2] / fn_len
                    if nz > 0.99:
                        front_face_zs.extend((p0[2], p1[2], p2[2]))
                    elif nz < -0.99:
                        back_face_zs.extend((p0[2], p1[2], p2[2]))
                else:
                    # Verify NO other material protrudes in front of or overlaps the text zone
                    cx = (p0[0] + p1[0] + p2[0]) / 3.0
                    cy = (p0[1] + p1[1] + p2[1]) / 3.0
                    if abs(cx) < tz_hx and tz_y0 < cy < tz_y1:
                        obstructions += 1

            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
                r_xz = math.hypot(p[0], p[2])
                max_r = max(max_r, r_xz)
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"normal mismatches: {normal_mismatches}"
    assert obstructions == 0, f"Text zone has {obstructions} obstructing triangles!"
    assert front_face_zs and back_face_zs, "Missing blank board front or back faces!"
    front_z_min, front_z_max = min(front_face_zs), max(front_face_zs)
    back_z_min, back_z_max = min(back_face_zs), max(back_face_zs)
    assert abs(front_z_max - front_z_min) < 1e-4, f"Front face not planar: {front_z_min}..{front_z_max}"
    assert abs(back_z_max - back_z_min) < 1e-4, f"Back face not planar: {back_z_min}..{back_z_max}"
    assert abs(front_z_max - BOARD_HALF_D) < 1e-4, f"Front face Z mismatch: {front_z_max}"
    assert abs(back_z_min + BOARD_HALF_D) < 1e-4, f"Back face Z mismatch: {back_z_min}"

    # Verify 0 inverted closed shells on exported glTF
    def _vk(v):
        return (round(v[0], 4), round(v[1], 4), round(v[2], 4))

    edge_to_tris: dict = defaultdict(list)
    tri_keys = []
    for ti, (p0, p1, p2) in enumerate(all_tris):
        k0, k1, k2 = _vk(p0), _vk(p1), _vk(p2)
        tri_keys.append((k0, k1, k2))
        for a, b in ((k0, k1), (k1, k2), (k2, k0)):
            edge_to_tris[(a, b) if a < b else (b, a)].append(ti)

    visited = [False] * len(all_tris)
    closed_shells = 0
    open_shells = 0
    inverted_shells = 0
    non_oriented_shells = 0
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
        direc: dict = defaultdict(int)
        vol6 = 0.0
        for ci in comp:
            p0, p1, p2 = all_tris[ci]
            k0, k1, k2 = tri_keys[ci]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                direc[(a, b)] += 1
                undir[(a, b) if a < b else (b, a)] += 1
            vol6 += (
                p0[0] * (p1[1] * p2[2] - p1[2] * p2[1])
                + p0[1] * (p1[2] * p2[0] - p1[0] * p2[2])
                + p0[2] * (p1[0] * p2[1] - p1[1] * p2[0])
            )
        if all(c == 2 for c in undir.values()):
            closed_shells += 1
            if not all(direc[(b, a)] == direc[(a, b)] for (a, b) in direc):
                non_oriented_shells += 1
            if vol6 < -1e-9:
                inverted_shells += 1
        else:
            open_shells += 1

    assert non_oriented_shells == 0, f"non-oriented closed shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"INVERTED CLOSED SHELLS: {inverted_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 below linear floor: {min_c0:.4f}"
    assert min_c0 < 0.90, f"COLOR_0 looks fake-white: min={min_c0:.4f}"
    assert abs(mn[1] - BURIED_Z0) < 1e-3, f"Expected buried depth {BURIED_Z0}, got {mn[1]:.4f}"
    assert max_r <= 1.200, f"Footprint radius exceeds 1.20 m: {max_r:.4f} m"

    return {
        "tris": total_tris,
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "height_above_ground": mx[1],
        "footprint_radius": max_r,
        "front_face_z": front_z_max,
        "back_face_z": back_z_min,
        "closed_shells": closed_shells,
        "open_shells": open_shells,
        "inverted_shells": inverted_shells,
        "normal_mismatches": normal_mismatches,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "surfaces": surfaces,
        "textures": sorted(uris),
        "images_count": len(doc.get("images", [])),
        "textures_count": len(doc.get("textures", [])),
    }


# ---------------------------------------------------------------------------
# 4-Panel Cycles Preview (24 samples, 640x400 each -> 1280x800)
#   Top-Left:     Hero Front-Left 3/4 (camera on -Y = glTF +Z front face)
#   Top-Right:    Rider-approach straight front view (blank face readability check)
#   Bottom-Left:  Rear-Right 3/4 (camera on +Y = glTF -Z back face)
#   Bottom-Right: 35 deg alpine slope grounding check (zero floating!)
# ---------------------------------------------------------------------------


def _make_flat_mat(
    name: str, rgba_lin: tuple[float, float, float, float], alpha: float = 1.0
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = rgba_lin
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    return mat


def _setup_preview_lighting(scene: bpy.types.Scene) -> None:
    world = scene.world or bpy.data.worlds.new("SignWoodPreviewWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")

    # Crisp morning alpine sky gradient matching docs/art-direction.md
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0x9DBAC8)
    ramp.color_ramp.elements[1].position = 0.50
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x3B6D8C)

    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.95
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Warm alpine morning sun shining onto front face (from -Y, -X, +Z toward +Y, +X, -Z)
    sun_d = bpy.data.lights.new("AlpineSun", type="SUN")
    sun_d.energy = 3.10
    sun_d.color = (1.0, 0.96, 0.89)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("AlpineSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = (
        Vector((0.48, 0.62, -0.62)).normalized().to_track_quat("-Z", "Y").to_euler()
    )

    # Cool alpine sky fill from rear (+Y, +X, +Z) so rear 3/4 panel reads crisply
    fill_d = bpy.data.lights.new("AlpineFill", type="SUN")
    fill_d.energy = 1.15
    fill_d.color = (0.76, 0.87, 1.0)
    fill_o = bpy.data.objects.new("AlpineFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = (
        Vector((-0.55, -0.58, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
    )


def _render_panel(scene, cam_o, loc, target, lens, res_x, res_y, out_path):
    cam_o.location = Vector(loc)
    fwd = (Vector(target) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam_o.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam_o.data.lens = lens
    cam_o.data.clip_start = 0.05
    cam_o.data.clip_end = 200.0
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    cw, ch = w * 2, h * 2
    canvas = np.zeros((ch, cw, 4), dtype=np.float32)
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    for im, (ox, oy) in zip(imgs, placements):
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        canvas[oy : oy + h, ox : ox + w, :] = px
        bpy.data.images.remove(im)
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08

    out_img = bpy.data.images.new(f"_{ASSET_ID}_preview_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)


def render_preview(obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.04

    _setup_preview_lighting(scene)

    # Flat matte alpine meadow ground plane at Z = 0.0
    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_verge_ground"
    ground.data.materials.append(
        _make_flat_mat("_AlpineVergeMat", hex_lin_rgba(0x5A7443), alpha=1.0)
    )

    # 35 deg alpine hillside slope plane passing through (0, 0, 0) for Panel 4
    bpy.ops.mesh.primitive_plane_add(size=36.0, location=(0.0, 0.0, 0.0))
    slope35 = bpy.context.active_object
    slope35.name = "_preview_slope_35deg"
    slope35.rotation_euler = (0.0, math.radians(35.0), 0.0)
    slope35.data.materials.append(
        _make_flat_mat("_AlpineSlopeMat", hex_lin_rgba(0x637E49), alpha=1.0)
    )
    slope35.hide_render = True

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -0.55, 0.0))
    slope_bar = bpy.context.active_object
    slope_bar.name = "_preview_slope_marker"
    slope_bar.scale = (4.5, 0.05, 0.03)
    slope_bar.rotation_euler = (0.0, math.radians(35.0), 0.0)
    slope_bar.data.materials.append(
        _make_flat_mat("_SlopeMarkerMat", hex_lin_rgba(0x9BA8B4), alpha=1.0)
    )
    slope_bar.hide_render = True

    cam_d = bpy.data.cameras.new("PreviewCam")
    cam_o = bpy.data.objects.new("PreviewCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_p_{i}.png") for i in range(4)]

    # Panel 1 (Top-Left): Front-Left 3/4 (camera on -Y = glTF +Z front face)
    ground.hide_render = False
    slope35.hide_render = True
    slope_bar.hide_render = True
    _render_panel(scene, cam_o, (-2.85, -4.45, 2.15), (0.0, 0.0, 1.52), 36.0, pw, ph, tmp[0])

    # Panel 2 (Top-Right): Rider-approach front view of blank face & full roof hood
    _render_panel(scene, cam_o, (0.35, -4.65, 1.92), (0.0, 0.0, 1.68), 35.0, pw, ph, tmp[1])

    # Panel 3 (Bottom-Left): Rear-Right 3/4 (camera on +Y = glTF -Z back face)
    _render_panel(scene, cam_o, (2.95, +4.45, 2.15), (0.0, 0.0, 1.52), 36.0, pw, ph, tmp[2])

    # Panel 4 (Bottom-Right): 35 deg slope grounding check (verifying buried footings!)
    ground.hide_render = True
    slope35.hide_render = False
    slope_bar.hide_render = False
    _render_panel(scene, cam_o, (1.85, -5.65, 1.75), (0.0, 0.0, 1.28), 32.0, pw, ph, tmp[3])

    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    _stitch_2x2(tmp, out_path)
    for p in tmp:
        if os.path.isfile(p):
            os.remove(p)

    for helper in (ground, slope35, slope_bar, cam_o):
        bpy.data.objects.remove(helper, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats, idx_by_name = make_materials()
    obj = build_sign_wood(mats, idx_by_name)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_preview(obj) if "--no-render" not in sys.argv else "(skipped)"

    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} Summary ===")
    print(f"glTF:             {gltf_path}")
    print(f"Preview:          {preview_path}")
    print(
        f"Textures:         {', '.join(stats['textures'])} "
        f"(images={stats['images_count']}, textures={stats['textures_count']})"
    )
    print(
        f"Triangles:        {stats['tris']} "
        f"({', '.join(f'{m}:{t}' for m, t in stats['surfaces'])})"
    )
    print(f"AABB min (glTF):  X={mn[0]:.4f} Y={mn[1]:.4f} Z={mn[2]:.4f}")
    print(f"AABB max (glTF):  X={mx[0]:.4f} Y={mx[1]:.4f} Z={mx[2]:.4f}")
    print(
        f"Size (W x H x D): {sz[0]:.4f} x {sz[1]:.4f} x {sz[2]:.4f} m "
        f"(above Y=0: {stats['height_above_ground']:.4f} m, buried: {mn[1]:.4f} m)"
    )
    print(f"Half-extents XZ:  half_X={max(abs(mn[0]), abs(mx[0])):.4f} m, half_Z={max(abs(mn[2]), abs(mx[2])):.4f} m")
    print(f"Footprint radius: {stats['footprint_radius']:.4f} m")
    print(
        f"Blank face glTF:  center_y={BOARD_CENTER_Z:.3f} m, "
        f"front_face_z={stats['front_face_z']:+.4f} m, "
        f"back_face_z={stats['back_face_z']:+.4f} m, "
        f"text_zone={TEXT_ZONE_W:.2f} x {TEXT_ZONE_H:.2f} m"
    )
    print(
        f"Closed shells:    {stats['closed_shells']} "
        f"(open={stats['open_shells']}, inverted={stats['inverted_shells']}, "
        f"normal_mismatches={stats['normal_mismatches']})"
    )
    print(
        f"COLOR_0 linear:   min={stats['min_color0_lin']:.4f} max={stats['max_color0_lin']:.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
