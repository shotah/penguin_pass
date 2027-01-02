# SPDX-License-Identifier: CC0-1.0
"""Roadside Directional Distance Wayfinder Signpost (`pp_sign_wayfinder`).

Stylized Graphic Travel-Poster aesthetic (`docs/signs.md` Section 4,
`docs/art-direction.md`, `docs/blender-assets.md`), sharing the alpine cairn,
chamfered oak, and wrought-iron grammar of `pp_road_junction_sign.py`.

Structural contract (Blender Z-up -> glTF Y-up: X_g = X_b, Y_g = Z_b, Z_g = -Y_b):
- Front signboard face points along glTF `+Z` (Blender `-Y`) at `glTF Z = +0.105 m`.
- Back signboard face points along glTF `-Z` (Blender `+Y`) at `glTF Z = -0.105 m`.
- Blank flat painted text zone: guaranteed unobstructed `1.65 m` wide x `0.50 m`
  tall centered at glTF `(X = 0.0, Y = 2.150 m)` (full flat panel spans
  `X = -0.865..+0.865 m`, `Y = 1.880..2.420 m`). Zero baked letters, zero relief
  bars, and zero post/collar intrusion on either face.
- Pointed directional arrow blade points along `+X` (tip to `X = +1.185 m`,
  beveled tail to `X = -0.975 m`, footprint radius `<= 1.20 m`).
- Ground contact at glTF `Y = 0.0 m`; battered granite cairn plinth and oak core
  post extend solidly down to glTF `Y = -0.90 m` with closed bottom caps
  (`origin_at_base: false`, `lift_m: 0.0`).
- Reuses shared canonical textures READ-ONLY from
  `godot/assets/penguin-pass/textures/` (never creates or overwrites PNGs):
    - `mat_alpine_stone.png`   (stepped battered granite cairn plinth)
    - `mat_alpine_wood.png`    (chamfered oak post, blade frame, pitched weather cap)
    - `mat_forged_iron.png`    (collars, swept S-scroll brackets, bolt bosses, finial)
    - `road_props_paint.png`   (warm sun-yellow/cream blank face & ember arrow tip)
- Every closed shell is wound outward directly (never calls global
  `bmesh.ops.recalc_face_normals`), verified for 0 inverted closed shells on the
  exported glTF, smooth shading with selective sharp creases (`EDGE_SPLIT`),
  linear `COLOR_0 >= 0.27`, zero `COLOR_1`, `OPAQUE`, `doubleSided: false`,
  matte roughness `0.88..0.94`, `metallicFactor: 0.0`, `specularFactor: 0.0`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_sign_wayfinder.py"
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

ASSET_ID = "pp_sign_wayfinder"
BURIED_Z0 = -0.900
FINIAL_TOP_Z = 3.160

# Shared board-face contract constants (sync with `SignSpec` in `pp-godot`)
BOARD_CENTER_Y_M = 2.150          # glTF Y (= Blender Z)
TEXT_ZONE_WIDTH_M = 1.650         # guaranteed clear width along X: [-0.825, +0.825]
TEXT_ZONE_HEIGHT_M = 0.500        # guaranteed clear height along Y: [1.900, 2.400]
BLANK_PANEL_HALF_W = 0.865        # actual flat painted panel X in [-0.865, +0.865]
BLANK_PANEL_HALF_H = 0.270        # actual flat painted panel Z in [1.880, 2.420]
BOARD_FACE_HALF_THICK_M = 0.105   # glTF front face Z = +0.105 m, back face Z = -0.105 m

# Shared canonical textures (LOAD READ-ONLY — never create or overwrite)
TEX_FILES = {
    "stone": "mat_alpine_stone.png",
    "wood": "mat_alpine_wood.png",
    "iron": "mat_forged_iron.png",
    "paint": "road_props_paint.png",
}

# Material definitions: (name, tex_key, optional sRGB tint hex, matte roughness)
# Tints stay cleanly within 0.18..0.88 sRGB luminance bounds.
MATERIAL_DEFS = [
    ("SignStone", "stone", None, 0.94),
    ("SignWood", "wood", None, 0.90),
    ("SignIron", "iron", None, 0.88),
    ("SignPaintFace", "paint", 0xF7E3A6, 0.92),  # warm travel-poster sun-yellow/cream (~0.79 sRGB lum)
    ("SignPaintTip", "paint", 0xDE7038, 0.92),   # Penguin Pass ember terracotta arrow tip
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
        clamp01(v - cool * 0.036 + warm * 0.022 - moss * 0.028),
        clamp01(v - cool * 0.014 + warm * 0.010 + moss * 0.012),
        clamp01(v + cool * 0.038 - warm * 0.018 - moss * 0.016),
        1.0,
    )


def _wood_u_in_lane(t01: float, lane: int) -> float:
    """Keep wood U cleanly inside one plank lane of mat_alpine_wood.png (4 lanes)."""
    lane = lane % 4
    u0 = lane * 0.25 + 0.032
    u1 = (lane + 1) * 0.25 - 0.032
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
    down_drop = 0.085 * max(0.0, -n.z)
    if symmetric_faces:
        # Keep front (-Y) and back (+Y) blank signboard faces equally bright & clean
        front_lift = 0.022 * abs(n.y)
        rear_cool = 0.35 * max(0.0, -n.z) + 0.25 * (1.0 - t_z)
        sun_warm = 0.45 * max(0.0, n.z) + 0.30 * abs(n.y)
    else:
        front_lift = 0.024 * max(0.0, -n.y)
        rear_cool = 0.46 * max(0.0, n.y) + 0.52 * max(0.0, -n.z) + 0.35 * (1.0 - t_z)
        sun_warm = 0.52 * max(0.0, n.z) + 0.34 * max(0.0, -n.y)
    moss = 0.0
    if weather_base and -0.05 <= p.z <= 0.38:
        moss = 0.48 * (1.0 - clamp01((p.z + 0.05) / 0.43)) * (0.5 + 0.5 * max(0.0, n.y))
    shade = base_ao + up_lift + front_lift - down_drop
    if p.z < 0.0:
        buried_t = clamp01(-p.z / abs(BURIED_Z0))
        shade = max(0.65, shade - 0.07 * buried_t)
        rear_cool += 0.42 * buried_t
    return ao_col(shade, cool=clamp01(rear_cool), warm=clamp01(sun_warm), moss=clamp01(moss))


def _tag_shell(
    faces: list[bmesh.types.BMFace],
    uv_layer,
    col_layer,
    mat_idx: int,
    uv_scale: float = 0.55,
    ao_lo: float = 0.74,
    ao_hi: float = 0.98,
    z_lo: float = BURIED_Z0,
    z_hi: float = FINIAL_TOP_Z,
    uv_mode: str = "world",
    wood_lane: int = 0,
    local_inv: Matrix | None = None,
    weather_base: bool = False,
    symmetric_faces: bool = False,
    flat_faces: bool = False,
) -> None:
    _ensure_shell_outward(faces)
    for f in faces:
        f.material_index = mat_idx
        f.smooth = not flat_faces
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
            elif uv_mode == "wood_y":
                u = _wood_u_in_lane(0.5 + (p.x + p.z) * 2.0, wood_lane)
                v = p.y * uv_scale + 0.35
            elif uv_mode == "wood_x":
                u = _wood_u_in_lane(0.5 + (p.z + p.y) * 2.0, wood_lane)
                v = p.x * uv_scale + 0.35
            elif uv_mode == "wood_local_x" and local_inv is not None:
                pl = local_inv @ p
                u = _wood_u_in_lane(0.5 + (pl.z + pl.y) * 2.2, wood_lane)
                v = pl.x * uv_scale + 0.35
            elif uv_mode == "paint_local" and local_inv is not None:
                pl = local_inv @ p
                u = pl.x * uv_scale + 0.5
                v = pl.z * uv_scale + 0.5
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
    uv_scale: float = 0.68,
    ao_lo: float = 0.68,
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
    ao_lo: float = 0.72,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    wood_lane: int = 0,
    weather_base: bool = False,
) -> None:
    """Tapered closed 8-sided chamfered prism (strictly outward-wound)."""
    add_chamfer_loft(
        bm,
        uv_layer,
        col_layer,
        mat_idx,
        cx,
        cy,
        [(z0, w0, d0, c0), (z1, w1, d1, c1)],
        uv_scale=uv_scale,
        ao_lo=ao_lo,
        ao_hi=ao_hi,
        uv_mode=uv_mode,
        wood_lane=wood_lane,
        weather_base=weather_base,
    )


def add_lathe_z(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    profile_rz: list[tuple[float, float]],
    segs: int = 8,
    uv_scale: float = 1.2,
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


def add_extruded_poly_local(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    pts_xz: list[tuple[float, float]],
    y0: float,
    y1: float,
    xform: Matrix,
    uv_scale: float = 0.60,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    wood_lane: int = 0,
    symmetric_faces: bool = False,
    flat_faces: bool = False,
) -> None:
    """Extrude a convex 2D polygon in local (X, Z) across local Y in [y0, y1]."""
    n = len(pts_xz)
    back = [bm.verts.new(xform @ Vector((x, y0, z))) for x, z in pts_xz]
    front = [bm.verts.new(xform @ Vector((x, y1, z))) for x, z in pts_xz]
    faces = [
        bm.faces.new(tuple(back)),
        bm.faces.new(tuple(reversed(front))),
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((back[i], front[i], front[j], back[j])))
    zs = [v.co.z for v in back + front]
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
        local_inv=xform.inverted(),
        symmetric_faces=symmetric_faces,
        flat_faces=flat_faces,
    )


def add_extruded_yz_along_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    pts_yz: list[tuple[float, float]],
    x0: float,
    x1: float,
    xform: Matrix,
    uv_scale: float = 0.58,
    ao_lo: float = 0.76,
    ao_hi: float = 0.96,
    uv_mode: str = "wood_local_x",
    wood_lane: int = 0,
) -> None:
    """Extrude a convex 2D profile in local (Y, Z) along local X in [x0, x1]."""
    n = len(pts_yz)
    left = [bm.verts.new(xform @ Vector((x0, y, z))) for y, z in pts_yz]
    right = [bm.verts.new(xform @ Vector((x1, y, z))) for y, z in pts_yz]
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
        local_inv=xform.inverted(),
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
    xform: Matrix,
    uv_scale: float = 0.60,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    wood_lane: int = 0,
    symmetric_faces: bool = False,
    flat_faces: bool = False,
) -> None:
    add_extruded_poly_local(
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
        flat_faces=flat_faces,
    )


def add_tapered_box_z(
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
    w1: float,
    d1: float,
    uv_scale: float = 0.60,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    wood_lane: int = 0,
) -> None:
    """Closed tapered 4-sided prism along Z (strictly outward-wound)."""
    hx0, hy0 = w0 * 0.5, d0 * 0.5
    hx1, hy1 = w1 * 0.5, d1 * 0.5
    r0 = [
        bm.verts.new((cx - hx0, cy - hy0, z0)),
        bm.verts.new((cx + hx0, cy - hy0, z0)),
        bm.verts.new((cx + hx0, cy + hy0, z0)),
        bm.verts.new((cx - hx0, cy + hy0, z0)),
    ]
    r1 = [
        bm.verts.new((cx - hx1, cy - hy1, z1)),
        bm.verts.new((cx + hx1, cy - hy1, z1)),
        bm.verts.new((cx + hx1, cy + hy1, z1)),
        bm.verts.new((cx - hx1, cy + hy1, z1)),
    ]
    faces = [
        bm.faces.new(tuple(reversed(r0))),
        bm.faces.new(tuple(r1)),
    ]
    for i in range(4):
        j = (i + 1) % 4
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
    )


def add_swept_scroll_local(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    stations: list[tuple[float, float, float]],
    half_y: float,
    xform: Matrix,
    uv_scale: float = 1.45,
    ao_lo: float = 0.76,
    ao_hi: float = 0.96,
) -> None:
    """Swept rectangular-bar wrought-iron scroll ribbon along (X, Z) stations `(x, z, half_h)`."""
    m = len(stations)
    assert m >= 2
    rings = []
    for i, (px, pz, hh) in enumerate(stations):
        if i == 0:
            dx = stations[1][0] - px
            dz = stations[1][1] - pz
        elif i == m - 1:
            dx = px - stations[m - 2][0]
            dz = pz - stations[m - 2][1]
        else:
            dx = stations[i + 1][0] - stations[i - 1][0]
            dz = stations[i + 1][1] - stations[i - 1][1]
        tlen = max(1e-6, math.hypot(dx, dz))
        nx, nz = -dz / tlen, dx / tlen
        pts = [
            (px - nx * hh, -half_y, pz - nz * hh),
            (px + nx * hh, -half_y, pz + nz * hh),
            (px + nx * hh, +half_y, pz + nz * hh),
            (px - nx * hh, +half_y, pz - nz * hh),
        ]
        rings.append([bm.verts.new(xform @ Vector(p)) for p in pts])

    faces = [
        bm.faces.new(tuple(reversed(rings[0]))),
        bm.faces.new(tuple(rings[-1])),
    ]
    for i in range(m - 1):
        ra, rb = rings[i], rings[i + 1]
        for k in range(4):
            kn = (k + 1) % 4
            faces.append(bm.faces.new((ra[k], ra[kn], rb[kn], rb[k])))
    zs = [v.co.z for r in rings for v in r]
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
        local_inv=xform.inverted(),
    )


# ---------------------------------------------------------------------------
# Hero Geometry Assembly — `pp_sign_wayfinder`
# ---------------------------------------------------------------------------


def build_wayfinder_sign(
    mats: list[bpy.types.Material], m: dict[str, int]
) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("COLOR_0")

    stone = m["SignStone"]
    wood = m["SignWood"]
    iron = m["SignIron"]
    face_mat = m["SignPaintFace"]
    tip_mat = m["SignPaintTip"]

    I = Matrix.Identity(4)

    # -----------------------------------------------------------------------
    # 1. BATTERED GRANITE CAIRN PLINTH (Z = -0.90 .. +0.68 m)
    #    Solidly buried to Z = -0.90 m with closed bottom cap so steep verges
    #    never expose floating gaps.
    # -----------------------------------------------------------------------
    add_chamfer_loft(
        bm,
        uv_layer,
        col_layer,
        stone,
        0.0,
        0.0,
        [
            (BURIED_Z0, 0.96, 0.88, 0.16),
            (0.00, 0.90, 0.82, 0.155),
            (0.22, 0.83, 0.75, 0.145),
            (0.255, 0.78, 0.70, 0.135),
        ],
        uv_scale=0.70,
        ao_lo=0.68,
        ao_hi=0.92,
        weather_base=True,
    )
    # Tapered chamfered granite cairn pedestal (Z = 0.24 .. 0.58 m)
    add_chamfer_prism(
        bm,
        uv_layer,
        col_layer,
        stone,
        0.0,
        0.0,
        0.24,
        0.58,
        w0=0.70,
        d0=0.64,
        c0=0.125,
        w1=0.49,
        d1=0.45,
        c1=0.090,
        uv_scale=0.72,
        ao_lo=0.78,
        ao_hi=0.95,
        weather_base=True,
    )
    # Beveled granite capstone collar (Z = 0.565 .. 0.685 m)
    add_chamfer_prism(
        bm,
        uv_layer,
        col_layer,
        stone,
        0.0,
        0.0,
        0.565,
        0.685,
        w0=0.57,
        d0=0.52,
        c0=0.105,
        w1=0.41,
        d1=0.38,
        c1=0.078,
        uv_scale=0.74,
        ao_lo=0.84,
        ao_hi=0.99,
    )
    # Forged-iron tension band around cairn pedestal waist (Z = 0.365 .. 0.440 m)
    add_chamfer_prism(
        bm,
        uv_layer,
        col_layer,
        iron,
        0.0,
        0.0,
        0.365,
        0.440,
        w0=0.645,
        d0=0.590,
        c0=0.115,
        w1=0.618,
        d1=0.565,
        c1=0.110,
        uv_scale=1.15,
        ao_lo=0.78,
        ao_hi=0.95,
    )
    # Collared bolt bosses protruding on all 4 faces of cairn waist strap
    add_box_local(
        bm,
        uv_layer,
        col_layer,
        iron,
        -0.352,
        0.352,
        -0.024,
        0.024,
        0.380,
        0.425,
        xform=I,
        uv_scale=1.60,
        ao_lo=0.82,
        ao_hi=0.98,
    )
    add_box_local(
        bm,
        uv_layer,
        col_layer,
        iron,
        -0.024,
        0.024,
        -0.324,
        0.324,
        0.380,
        0.425,
        xform=I,
        uv_scale=1.60,
        ao_lo=0.82,
        ao_hi=0.98,
    )

    # Flared forged-iron base socket shoe clamping post onto capstone (Z = 0.675..0.850 m)
    add_chamfer_loft(
        bm,
        uv_layer,
        col_layer,
        iron,
        0.0,
        0.0,
        [
            (0.675, 0.345, 0.295, 0.062),
            (0.715, 0.305, 0.255, 0.056),
            (0.850, 0.285, 0.236, 0.052),
        ],
        uv_scale=1.25,
        ao_lo=0.78,
        ao_hi=0.95,
    )
    add_box_local(
        bm,
        uv_layer,
        col_layer,
        iron,
        -0.172,
        0.172,
        -0.022,
        0.022,
        0.758,
        0.802,
        xform=I,
        uv_scale=1.65,
        ao_lo=0.82,
        ao_hi=0.98,
    )

    # -----------------------------------------------------------------------
    # 2. STOUT CHAMFERED WEATHERED-OAK CENTRAL POST (Z = -0.90 .. 2.79 m)
    #    Centered at X = 0.0, Y = 0.0. Depth in Y tapers 0.184 -> 0.168 m
    #    (half-depth <= 0.088 m at blade height), staying cleanly 1.7 cm INSIDE
    #    the ±0.105 m double-sided blank board faces!
    # -----------------------------------------------------------------------
    add_chamfer_prism(
        bm,
        uv_layer,
        col_layer,
        wood,
        0.0,
        0.0,
        BURIED_Z0,
        2.790,
        w0=0.242,
        d0=0.186,
        c0=0.040,
        w1=0.214,
        d1=0.168,
        c1=0.036,
        uv_scale=0.48,
        ao_lo=0.73,
        ao_hi=0.97,
        uv_mode="wood_z",
        wood_lane=1,
        weather_base=True,
    )

    # -----------------------------------------------------------------------
    # 3. HEROIC DOUBLE-SIDED DIRECTIONAL ARROW BLADE (centered at X=0, Z=2.15 m)
    #    - Flat, clean, blank painted text panel:
    #        X in [-0.865, +0.865], Z in [1.880, 2.420], Y in [-0.105, +0.105]
    #        -> guarantees 1.65 x 0.50 m unobstructed blank text zone on BOTH
    #           front (glTF +Z = Blender -Y) and back (glTF -Z = Blender +Y)!
    #    - Dark weathered-oak chamfered perimeter frame & pitched top drip rail
    #    - Forged-iron seam bands & bolts outside the text zone
    #    - Sculpted pointed ember-terracotta arrowhead extending to X = +1.185 m
    #    - Chamfered timber tail cap extending to X = -0.975 m
    # -----------------------------------------------------------------------
    cz = BOARD_CENTER_Y_M
    hy = BOARD_FACE_HALF_THICK_M  # 0.105 m
    bw = BLANK_PANEL_HALF_W       # 0.865 m
    bh = BLANK_PANEL_HALF_H       # 0.270 m

    # 3a) Blank painted sign board core (flat planar faces at Y = -0.105 and +0.105 m)
    add_box_local(
        bm,
        uv_layer,
        col_layer,
        face_mat,
        -bw,
        +bw,
        -hy,
        +hy,
        cz - bh,
        cz + bh,
        xform=I,
        uv_scale=0.45,
        ao_lo=0.93,
        ao_hi=0.98,
        uv_mode="paint_local",
        symmetric_faces=True,
        flat_faces=True,
    )

    # 3b) Chamfered weathered-oak top pitched weather-drip rail (Z = 2.418 .. 2.492 m)
    #     Cross-section in (Y, Z) extruded along X = -0.955 .. +0.922 m.
    #     Overhangs the blank face by 1.5 cm (Y = ±0.120 m) cleanly OUTSIDE text zone!
    top_rail_profile_yz = [
        (-0.120, cz + bh - 0.002),
        (+0.120, cz + bh - 0.002),
        (+0.120, cz + bh + 0.036),
        (+0.072, cz + bh + 0.072),
        (-0.072, cz + bh + 0.072),
        (-0.120, cz + bh + 0.036),
    ]
    add_extruded_yz_along_x(
        bm,
        uv_layer,
        col_layer,
        wood,
        top_rail_profile_yz,
        x0=-0.955,
        x1=+0.922,
        xform=I,
        uv_scale=0.52,
        ao_lo=0.76,
        ao_hi=0.94,
        uv_mode="wood_local_x",
        wood_lane=0,
    )

    # 3c) Chamfered weathered-oak bottom structural rail (Z = 1.812 .. 1.882 m)
    bot_rail_profile_yz = [
        (-0.088, cz - bh - 0.068),
        (+0.088, cz - bh - 0.068),
        (+0.118, cz - bh - 0.034),
        (+0.118, cz - bh + 0.002),
        (-0.118, cz - bh + 0.002),
        (-0.118, cz - bh - 0.034),
    ]
    add_extruded_yz_along_x(
        bm,
        uv_layer,
        col_layer,
        wood,
        bot_rail_profile_yz,
        x0=-0.950,
        x1=+0.918,
        xform=I,
        uv_scale=0.52,
        ao_lo=0.72,
        ao_hi=0.89,
        uv_mode="wood_local_x",
        wood_lane=2,
    )

    # 3d) Beveled timber tail end-cap on -X (X = -0.975 .. -0.860 m)
    tail_pts_xz = [
        (-0.860, cz - bh - 0.015),
        (-0.935, cz - bh + 0.005),
        (-0.975, cz - bh + 0.115),
        (-0.975, cz + bh - 0.115),
        (-0.935, cz + bh - 0.005),
        (-0.860, cz + bh + 0.015),
    ]
    add_extruded_poly_local(
        bm,
        uv_layer,
        col_layer,
        wood,
        tail_pts_xz,
        y0=-0.114,
        y1=+0.114,
        xform=I,
        uv_scale=0.58,
        ao_lo=0.74,
        ao_hi=0.92,
        uv_mode="wood_z",
        wood_lane=3,
    )

    # 3e) Forged-iron tail clamp band & chevron divider band
    #     Profiled in (Y, Z) to hug the pitched top drip rail and chamfered bottom rail
    #     snugly with zero overhanging square corners, strictly outside X in [-0.825, +0.825]!
    strap_profile_yz = [
        (-0.092, cz - bh - 0.072),
        (+0.092, cz - bh - 0.072),
        (+0.123, cz - bh - 0.034),
        (+0.123, cz + bh + 0.038),
        (+0.076, cz + bh + 0.076),
        (-0.076, cz + bh + 0.076),
        (-0.123, cz + bh + 0.038),
        (-0.123, cz - bh - 0.034),
    ]
    # Tail clamp band (X = -0.896 .. -0.862 m)
    add_extruded_yz_along_x(
        bm,
        uv_layer,
        col_layer,
        iron,
        strap_profile_yz,
        x0=-0.896,
        x1=-0.862,
        xform=I,
        uv_scale=1.35,
        ao_lo=0.76,
        ao_hi=0.94,
        uv_mode="world",
    )
    # Forged-iron rivet bosses on top & bottom rails of tail clamp band
    for rz in (cz - bh - 0.022, cz + bh + 0.020):
        add_box_local(
            bm,
            uv_layer,
            col_layer,
            iron,
            -0.892,
            -0.866,
            -0.135,
            +0.135,
            rz - 0.014,
            rz + 0.014,
            xform=I,
            uv_scale=1.70,
            ao_lo=0.82,
            ao_hi=0.98,
        )

    # 3f) Forged-iron chevron divider band separating blank panel from arrow tip
    #     (X = +0.862 .. +0.896 m, strictly outside X = +0.825 m)
    add_extruded_yz_along_x(
        bm,
        uv_layer,
        col_layer,
        iron,
        strap_profile_yz,
        x0=+0.862,
        x1=+0.896,
        xform=I,
        uv_scale=1.35,
        ao_lo=0.76,
        ao_hi=0.94,
        uv_mode="world",
    )
    for rz in (cz - bh - 0.022, cz + bh + 0.020):
        add_box_local(
            bm,
            uv_layer,
            col_layer,
            iron,
            +0.866,
            +0.892,
            -0.135,
            +0.135,
            rz - 0.014,
            rz + 0.014,
            xform=I,
            uv_scale=1.70,
            ao_lo=0.82,
            ao_hi=0.98,
        )

    # 3g) Heroic pointed ember-terracotta directional arrowhead (+X = +0.888 .. +1.148 m)
    #     Stepped cleanly inside the angled oak frame rails (Y = ±0.098 m).
    arrow_pts_xz = [
        (+0.888, cz - bh),
        (+0.918, cz - bh),
        (+1.148, cz),
        (+0.918, cz + bh),
        (+0.888, cz + bh),
    ]
    add_extruded_poly_local(
        bm,
        uv_layer,
        col_layer,
        tip_mat,
        arrow_pts_xz,
        y0=-0.098,
        y1=+0.098,
        xform=I,
        uv_scale=0.65,
        ao_lo=0.86,
        ao_hi=0.99,
        uv_mode="paint_local",
        symmetric_faces=True,
        flat_faces=True,
    )

    # 3h) True mitered weathered-oak chevron rim rails framing upper & lower arrow shoulders
    #     Each rail is a clean convex 4-gon in XZ whose outer tip terminates cleanly INSIDE
    #     the forged-iron arrow nose ferrule (zero protruding box corners!).
    upper_tip_rail_xz = [
        (+0.894, cz + bh - 0.004),
        (+0.922, cz + bh - 0.004),
        (+1.148, cz + 0.008),
        (+1.120, cz + 0.056),
        (+0.916, cz + bh + 0.054),
        (+0.894, cz + bh + 0.054),
    ]
    lower_tip_rail_xz = [
        (+0.894, cz - bh - 0.054),
        (+0.916, cz - bh - 0.054),
        (+1.120, cz - 0.056),
        (+1.148, cz - 0.008),
        (+0.922, cz - bh + 0.004),
        (+0.894, cz - bh + 0.004),
    ]
    for pts_xz, lane_i, alo, ahi in (
        (upper_tip_rail_xz, 0, 0.76, 0.94),
        (lower_tip_rail_xz, 2, 0.72, 0.89),
    ):
        add_extruded_poly_local(
            bm,
            uv_layer,
            col_layer,
            wood,
            pts_xz,
            y0=-0.114,
            y1=+0.114,
            xform=I,
            uv_scale=0.58,
            ao_lo=alo,
            ao_hi=ahi,
            uv_mode="wood_x",
            wood_lane=lane_i,
        )

    # Forged-iron arrow-point nose ferrule cleanly wrapping the mitered point to X = +1.182 m
    nose_pts_xz = [
        (+1.112, cz - 0.068),
        (+1.182, cz),
        (+1.112, cz + 0.068),
        (+1.088, cz + 0.044),
        (+1.088, cz - 0.044),
    ]
    add_extruded_poly_local(
        bm,
        uv_layer,
        col_layer,
        iron,
        nose_pts_xz,
        y0=-0.120,
        y1=+0.120,
        xform=I,
        uv_scale=1.50,
        ao_lo=0.80,
        ao_hi=0.98,
    )

    # Center forged-iron top & bottom rail saddles clamping the blade to the central post
    # Profiled in (Y, Z) to hug the pitched top and chamfered bottom rails cleanly!
    top_saddle_yz = [
        (-0.124, cz + bh + 0.002),
        (+0.124, cz + bh + 0.002),
        (+0.124, cz + bh + 0.038),
        (+0.076, cz + bh + 0.078),
        (-0.076, cz + bh + 0.078),
        (-0.124, cz + bh + 0.038),
    ]
    bot_saddle_yz = [
        (-0.092, cz - bh - 0.074),
        (+0.092, cz - bh - 0.074),
        (+0.123, cz - bh - 0.034),
        (+0.123, cz - bh - 0.002),
        (-0.123, cz - bh - 0.002),
        (-0.123, cz - bh - 0.034),
    ]
    add_extruded_yz_along_x(
        bm,
        uv_layer,
        col_layer,
        iron,
        top_saddle_yz,
        x0=-0.132,
        x1=+0.132,
        xform=I,
        uv_scale=1.35,
        ao_lo=0.78,
        ao_hi=0.96,
        uv_mode="world",
    )
    add_extruded_yz_along_x(
        bm,
        uv_layer,
        col_layer,
        iron,
        bot_saddle_yz,
        x0=-0.132,
        x1=+0.132,
        xform=I,
        uv_scale=1.35,
        ao_lo=0.76,
        ao_hi=0.94,
        uv_mode="world",
    )

    # -----------------------------------------------------------------------
    # 4. FORGED-IRON MOUNTING COLLARS & SWEPT WROUGHT-IRON S-SCROLL BRACKETS
    #    Brackets anchor to a lower iron collar (Z = 1.24..1.35 m) and sweep
    #    gracefully up to support both halves of the arrow blade bottom rail.
    # -----------------------------------------------------------------------
    # Upper post clamp collar right above blade (Z = 2.488 .. 2.635 m)
    add_chamfer_prism(
        bm,
        uv_layer,
        col_layer,
        iron,
        0.0,
        0.0,
        2.488,
        2.635,
        w0=0.268,
        d0=0.218,
        c0=0.048,
        w1=0.262,
        d1=0.212,
        c1=0.046,
        uv_scale=1.25,
        ao_lo=0.78,
        ao_hi=0.96,
    )
    add_box_local(
        bm,
        uv_layer,
        col_layer,
        iron,
        -0.022,
        +0.022,
        -0.132,
        +0.132,
        2.540,
        2.582,
        xform=I,
        uv_scale=1.70,
        ao_lo=0.84,
        ao_hi=0.99,
    )

    # Lower saddle collar directly below blade (Z = 1.665 .. 1.815 m)
    add_chamfer_prism(
        bm,
        uv_layer,
        col_layer,
        iron,
        0.0,
        0.0,
        1.665,
        1.815,
        w0=0.270,
        d0=0.220,
        c0=0.048,
        w1=0.276,
        d1=0.226,
        c1=0.050,
        uv_scale=1.25,
        ao_lo=0.76,
        ao_hi=0.95,
    )
    add_box_local(
        bm,
        uv_layer,
        col_layer,
        iron,
        -0.022,
        +0.022,
        -0.136,
        +0.136,
        1.718,
        1.762,
        xform=I,
        uv_scale=1.70,
        ao_lo=0.82,
        ao_hi=0.98,
    )

    # Lower scroll-foot anchor collar on post (Z = 1.245 .. 1.365 m)
    add_chamfer_prism(
        bm,
        uv_layer,
        col_layer,
        iron,
        0.0,
        0.0,
        1.245,
        1.365,
        w0=0.274,
        d0=0.222,
        c0=0.048,
        w1=0.270,
        d1=0.218,
        c1=0.048,
        uv_scale=1.25,
        ao_lo=0.76,
        ao_hi=0.95,
    )
    add_box_local(
        bm,
        uv_layer,
        col_layer,
        iron,
        -0.022,
        +0.022,
        -0.134,
        +0.134,
        1.284,
        1.326,
        xform=I,
        uv_scale=1.70,
        ao_lo=0.82,
        ao_hi=0.98,
    )

    # Right (+X, arrow-tip side) & Left (-X, tail side) wrought-iron S-scroll brackets
    # Right bracket reaches slightly farther (+0.76 m vs -0.68 m) to balance the arrow tip!
    scroll_configs = [
        # (sign_x, reach_scale)
        (+1.0, 1.00),
        (-1.0, 0.90),
    ]
    for sx, sc in scroll_configs:
        # Primary swept S-curve iron bar (7 smooth stations)
        main_scroll = [
            (sx * 0.105, 1.295, 0.024),
            (sx * (0.210 * sc), 1.305, 0.022),
            (sx * (0.315 * sc), 1.390, 0.020),
            (sx * (0.415 * sc), 1.545, 0.019),
            (sx * (0.525 * sc), 1.695, 0.020),
            (sx * (0.655 * sc), 1.785, 0.022),
            (sx * (0.765 * sc), 1.812, 0.024),
        ]
        add_swept_scroll_local(
            bm,
            uv_layer,
            col_layer,
            iron,
            main_scroll,
            half_y=0.025,
            xform=I,
            uv_scale=1.45,
            ao_lo=0.76,
            ao_hi=0.96,
        )

        # Secondary blacksmith C-volute scroll welded from the saddle collar into the
        # main S-scroll belly, curving gracefully into an inner forged scroll eye!
        volute_scroll = [
            (sx * 0.115, 1.745, 0.018),
            (sx * (0.265 * sc), 1.750, 0.017),
            (sx * (0.415 * sc), 1.675, 0.016),
            (sx * (0.455 * sc), 1.585, 0.016),  # welds directly onto main S-scroll curve
            (sx * (0.375 * sc), 1.505, 0.015),
            (sx * (0.275 * sc), 1.515, 0.015),
            (sx * (0.235 * sc), 1.575, 0.015),
            (sx * (0.285 * sc), 1.622, 0.016),
        ]
        add_swept_scroll_local(
            bm,
            uv_layer,
            col_layer,
            iron,
            volute_scroll,
            half_y=0.020,
            xform=I,
            uv_scale=1.50,
            ao_lo=0.76,
            ao_hi=0.95,
        )
        # Small forged iron rosette/weld stud at the volute-to-scroll junction
        junc_x = sx * (0.440 * sc)
        add_box_local(
            bm,
            uv_layer,
            col_layer,
            iron,
            junc_x - 0.022,
            junc_x + 0.022,
            -0.034,
            +0.034,
            1.568,
            1.612,
            xform=I,
            uv_scale=1.70,
            ao_lo=0.82,
            ao_hi=0.98,
        )

        # Forged-iron toe shoe bolting the outer end of the S-scroll to the bottom oak rail
        toe_x = sx * (0.735 * sc)
        add_box_local(
            bm,
            uv_layer,
            col_layer,
            iron,
            toe_x - 0.055,
            toe_x + 0.055,
            -0.068,
            +0.068,
            1.792,
            1.826,
            xform=I,
            uv_scale=1.55,
            ao_lo=0.78,
            ao_hi=0.96,
        )

    # -----------------------------------------------------------------------
    # 5. PITCHED ALPINE WEATHER CAP & SCULPTED FORGED-IRON FINIAL (Z = 2.63..3.16 m)
    # -----------------------------------------------------------------------
    # Flared timber corbel collar supporting weather hood (Z = 2.630 .. 2.745 m)
    add_tapered_box_z(
        bm,
        uv_layer,
        col_layer,
        wood,
        0.0,
        0.0,
        2.630,
        2.745,
        w0=0.255,
        d0=0.210,
        w1=0.335,
        d1=0.275,
        uv_scale=0.58,
        ao_lo=0.80,
        ao_hi=0.97,
        uv_mode="wood_z",
        wood_lane=2,
    )
    # Recessed wooden gable core block inside hood (Z = 2.735 .. 2.865 m)
    add_box_local(
        bm,
        uv_layer,
        col_layer,
        wood,
        -0.195,
        +0.195,
        -0.165,
        +0.165,
        2.735,
        2.865,
        xform=I,
        uv_scale=0.58,
        ao_lo=0.78,
        ao_hi=0.95,
        uv_mode="wood_z",
        wood_lane=0,
    )

    # Front (-Y) and rear (+Y) pitched gable bargeboard frames
    barge_pts = [
        (-0.295, 2.740),
        (+0.295, 2.740),
        (+0.295, 2.765),
        (0.000, 2.930),
        (-0.295, 2.765),
    ]
    for y_start, y_end in ((-0.235, -0.190), (+0.190, +0.235)):
        add_extruded_poly_local(
            bm,
            uv_layer,
            col_layer,
            wood,
            barge_pts,
            y0=y_start,
            y1=y_end,
            xform=I,
            uv_scale=0.60,
            ao_lo=0.82,
            ao_hi=0.98,
            uv_mode="wood_z",
            wood_lane=2,
        )

    # Three proud exposed alpine purlin tails protruding front & back (Y = -0.285..+0.285 m)
    for px, pz, pw, ph in (
        (0.00, 2.875, 0.064, 0.056),
        (-0.245, 2.735, 0.056, 0.052),
        (+0.245, 2.735, 0.056, 0.052),
    ):
        add_box_local(
            bm,
            uv_layer,
            col_layer,
            wood,
            px - pw * 0.5,
            px + pw * 0.5,
            -0.285,
            +0.285,
            pz - ph * 0.5,
            pz + ph * 0.5,
            xform=I,
            uv_scale=0.62,
            ao_lo=0.80,
            ao_hi=0.98,
            uv_mode="wood_y",
            wood_lane=1,
        )

    # Left & right 32 deg pitched alpine timber roof hood slabs (real slab thickness)
    roof_pitch = math.radians(32.0)
    for side in (-1.0, 1.0):
        roof_xf = Matrix.Translation((0.0, 0.0, 2.948)) @ Matrix.Rotation(
            side * roof_pitch, 4, "Y"
        )
        if side < 0.0:
            rx0, rx1 = -0.395, 0.022
        else:
            rx0, rx1 = -0.022, 0.395
        add_box_local(
            bm,
            uv_layer,
            col_layer,
            wood,
            rx0,
            rx1,
            -0.255,
            +0.255,
            -0.054,
            0.002,
            xform=roof_xf,
            uv_scale=0.58,
            ao_lo=0.82,
            ao_hi=0.98,
            uv_mode="wood_local_x",
            wood_lane=3,
        )

    # Forged-iron ridge saddle cap running along the weather-cap peak (Z = 2.915..2.972 m)
    add_box_local(
        bm,
        uv_layer,
        col_layer,
        iron,
        -0.072,
        +0.072,
        -0.268,
        +0.268,
        2.915,
        2.972,
        xform=I,
        uv_scale=1.35,
        ao_lo=0.82,
        ao_hi=0.98,
    )

    # Sculpted forged-iron finial base collar + acorn bulb + spire peaking at Z = 3.160 m
    add_lathe_z(
        bm,
        uv_layer,
        col_layer,
        iron,
        0.0,
        0.0,
        [
            (0.068, 2.945),
            (0.044, 2.985),
            (0.074, 3.035),
            (0.060, 3.072),
            (0.026, 3.112),
            (0.012, FINIAL_TOP_Z),
        ],
        segs=8,
        uv_scale=1.55,
        ao_lo=0.84,
        ao_hi=0.99,
    )
    # Forged-iron finial cross-fleur accent bar
    add_box_local(
        bm,
        uv_layer,
        col_layer,
        iron,
        -0.120,
        +0.120,
        -0.022,
        +0.022,
        3.025,
        3.055,
        xform=I,
        uv_scale=1.60,
        ao_lo=0.84,
        ao_hi=0.99,
    )

    # -----------------------------------------------------------------------
    # Finalize mesh: smooth shading by default + selective sharp creases
    # (`EDGE_SPLIT` at 42 deg keeps lathe finial & chamfer transitions crisp)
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
        rf = pbr.get("roughnessFactor", 0.0)
        assert 0.85 <= rf <= 0.98, f"Unexpected matte roughness {rf} on {mat.get('name')}"
        assert abs(pbr.get("metallicFactor", 1.0)) < 1e-4
        assert abs(mat["extensions"]["KHR_materials_specular"]["specularFactor"]) < 1e-4

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    base_r = 0.0
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    all_tris = []
    normal_mismatches = 0
    surfaces = []

    # Track blank face planes and verify zero intrusion into the 1.65 x 0.50 m text zone
    front_face_zs: list[float] = []
    back_face_zs: list[float] = []
    front_face_xs: list[float] = []
    front_face_ys: list[float] = []
    tz_x_half = TEXT_ZONE_WIDTH_M * 0.5
    tz_y_lo = BOARD_CENTER_Y_M - TEXT_ZONE_HEIGHT_M * 0.5
    tz_y_hi = BOARD_CENTER_Y_M + TEXT_ZONE_HEIGHT_M * 0.5
    intrusions = 0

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

                if mat_name == "SignPaintFace":
                    fn_len = math.sqrt(fn[0] ** 2 + fn[1] ** 2 + fn[2] ** 2)
                    if fn_len > 1e-9:
                        nz = fn[2] / fn_len
                        if nz > 0.99:
                            for p in (p0, p1, p2):
                                front_face_zs.append(p[2])
                                front_face_xs.append(p[0])
                                front_face_ys.append(p[1])
                        elif nz < -0.99:
                            for p in (p0, p1, p2):
                                back_face_zs.append(p[2])
                else:
                    # Ensure no non-face geometry (post, collar, frame, bolts) overlaps
                    # the front or back blank text zone box
                    tx0 = min(p0[0], p1[0], p2[0])
                    tx1 = max(p0[0], p1[0], p2[0])
                    ty0 = min(p0[1], p1[1], p2[1])
                    ty1 = max(p0[1], p1[1], p2[1])
                    tz0 = min(p0[2], p1[2], p2[2])
                    tz1 = max(p0[2], p1[2], p2[2])
                    overlaps_xy = (
                        tx1 > -tz_x_half + 1e-4
                        and tx0 < tz_x_half - 1e-4
                        and ty1 > tz_y_lo + 1e-4
                        and ty0 < tz_y_hi - 1e-4
                    )
                    if overlaps_xy and (
                        tz1 > BOARD_FACE_HALF_THICK_M - 0.002
                        or tz0 < -BOARD_FACE_HALF_THICK_M + 0.002
                    ):
                        intrusions += 1

            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
                r_xz = math.hypot(p[0], p[2])
                max_r = max(max_r, r_xz)
                if p[1] <= 0.80:
                    base_r = max(base_r, r_xz)
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"normal mismatches: {normal_mismatches}"
    assert intrusions == 0, f"Non-face geometry intrudes into blank text zone: {intrusions} tris"
    assert front_face_zs and back_face_zs, "Missing planar front or back blank face!"

    front_z = sum(front_face_zs) / len(front_face_zs)
    back_z = sum(back_face_zs) / len(back_face_zs)
    assert max(abs(z - front_z) for z in front_face_zs) < 1e-4, "Front face not flat!"
    assert max(abs(z - back_z) for z in back_face_zs) < 1e-4, "Back face not flat!"
    assert min(front_face_xs) <= -tz_x_half + 1e-4 and max(front_face_xs) >= tz_x_half - 1e-4
    assert min(front_face_ys) <= tz_y_lo + 1e-4 and max(front_face_ys) >= tz_y_hi - 1e-4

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
    assert max_r <= 1.201, f"Footprint radius {max_r:.4f} exceeds 1.20 m clearance limit!"

    return {
        "tris": total_tris,
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "height_above_ground": mx[1],
        "footprint_radius": max_r,
        "base_radius": base_r,
        "center_y_m": (min(front_face_ys) + max(front_face_ys)) * 0.5,
        "front_face_z_m": front_z,
        "back_face_z_m": back_z,
        "panel_width_m": max(front_face_xs) - min(front_face_xs),
        "panel_height_m": max(front_face_ys) - min(front_face_ys),
        "text_zone_width_m": TEXT_ZONE_WIDTH_M,
        "text_zone_height_m": TEXT_ZONE_HEIGHT_M,
        "closed_shells": closed_shells,
        "open_shells": open_shells,
        "inverted_shells": inverted_shells,
        "normal_mismatches": normal_mismatches,
        "text_zone_intrusions": intrusions,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "surfaces": surfaces,
        "textures": sorted(uris),
        "images_count": len(doc.get("images", [])),
        "textures_count": len(doc.get("textures", [])),
    }


# ---------------------------------------------------------------------------
# 4-Panel Cycles Contact Preview (24 samples, 640x400 each -> 1280x800)
#   Top-Left:     Front 3/4 (glTF +Z / Blender -Y) — full signpost on flat verge
#   Top-Right:    Close-up of blank arrow blade, chevron tip, S-scrolls & weather cap
#   Bottom-Left:  Rear 3/4 (glTF -Z / Blender +Y) — verifying clean back blank face
#   Bottom-Right: 35 deg slope grounding check (verifying zero floating edges!)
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
    if alpha < 0.99 and hasattr(mat, "blend_method"):
        mat.blend_method = "BLEND"
    return mat


def _setup_preview_lighting(scene: bpy.types.Scene) -> None:
    world = scene.world or bpy.data.worlds.new("WayfinderPreviewWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")

    # Crisp morning alpine sky gradient matching `docs/art-direction.md`
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0x9DBAC8)
    ramp.color_ramp.elements[1].position = 0.50
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x3B6D8C)

    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.95
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Warm morning alpine sun shining onto front (-Y / glTF +Z) face from front-left
    sun_d = bpy.data.lights.new("AlpineSun", type="SUN")
    sun_d.energy = 3.10
    sun_d.color = (1.0, 0.96, 0.89)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("AlpineSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = (
        Vector((0.46, 0.64, -0.61)).normalized().to_track_quat("-Z", "Y").to_euler()
    )

    # Cool alpine sky bounce fill from rear-right so Panel 3 (back face) reads cleanly
    fill_d = bpy.data.lights.new("AlpineFill", type="SUN")
    fill_d.energy = 1.25
    fill_d.color = (0.76, 0.88, 1.0)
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
    scene.view_settings.exposure = -0.05

    _setup_preview_lighting(scene)

    # Flat matte alpine meadow ground plane at Z = 0.0 for Panels 1-3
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

    # Crisp slate reference strip along the 35 deg slope line
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -0.60, 0.0))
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
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]

    # Panel 1 (Top-Left): Front 3/4 (glTF +Z = Blender -Y), arrow pointing +X (right)
    ground.hide_render = False
    slope35.hide_render = True
    slope_bar.hide_render = True
    _render_panel(scene, cam_o, (-2.25, -4.65, 2.05), (0.08, 0.0, 1.62), 36.0, pw, ph, tmp[0])

    # Panel 2 (Top-Right): Tight front close-up of blank arrow blade, S-scrolls, weather cap & finial
    _render_panel(scene, cam_o, (0.35, -3.55, 2.30), (0.08, 0.0, 2.24), 38.0, pw, ph, tmp[1])

    # Panel 3 (Bottom-Left): Rear 3/4 (glTF -Z = Blender +Y), verifying clean back blank face
    _render_panel(scene, cam_o, (2.35, +4.65, 2.05), (0.08, 0.0, 1.62), 36.0, pw, ph, tmp[2])

    # Panel 4 (Bottom-Right): 35 deg slope grounding check
    ground.hide_render = True
    slope35.hide_render = False
    slope_bar.hide_render = False
    _render_panel(scene, cam_o, (1.95, -5.35, 1.65), (0.05, 0.0, 1.38), 34.0, pw, ph, tmp[3])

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
    obj = build_wayfinder_sign(mats, idx_by_name)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_preview(obj) if "--no-render" not in sys.argv else "(skipped)"

    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} Build Summary ===")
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
    print(
        f"Footprint radius: {stats['footprint_radius']:.4f} m "
        f"(stone base radius: {stats['base_radius']:.4f} m)"
    )
    print(
        f"Blank face glTF:  center_y_m={stats['center_y_m']:.4f}, "
        f"front_face_z_m={stats['front_face_z_m']:+.4f}, "
        f"back_face_z_m={stats['back_face_z_m']:+.4f}, "
        f"panel={stats['panel_width_m']:.3f}x{stats['panel_height_m']:.3f} m "
        f"(text_zone={stats['text_zone_width_m']:.3f}x{stats['text_zone_height_m']:.3f} m, "
        f"intrusions={stats['text_zone_intrusions']})"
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
