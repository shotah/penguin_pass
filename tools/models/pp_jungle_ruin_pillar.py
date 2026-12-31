# SPDX-License-Identifier: CC0-1.0
"""Modular Carved Jungle Ruin Pillar (`pp_jungle_ruin_pillar`) — Pass 2 High-Detail Polish.

Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/courses/jungle-kit.md`, `docs/blender-assets.md`).

Reuses read-only (never overwrites):
- `godot/assets/penguin-pass/textures/stone_ruin_carved.png` (weathered carved
  limestone ashlar centered on `#8C856F`, authored by `pp_jungle_ruin_temple`).
- `godot/assets/penguin-pass/textures/jungle_foliage.png` (for restrained matte
  rainforest moss cushions tucked on pedestal and capital ledges).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Primary ceremonial carved stela face (guardian sun-mask & stacked glyph
  cartouches) faces Blender `+Y` (exports to glTF `-Z`). Rear `-Y` and side
  `±X` faces carry distinct recessed Mesoamerican step-fret panels and corner
  quoins for 360-degree modular placement in `jungle_ruin`, `jungle_arch`, and
  `jungle_shrine`.
- Buried battered limestone foundation and 4 corner anchor buttresses extend
  solidly to `Z = -1.60 m` with closed bottom caps (`origin_at_base: false`,
  `lift_m: 0.0`) for zero floating edges on 35-degree slopes.
- Default smooth shading (`face.smooth = True`) with beveled masonry profiles
  and selective masonry creases via `EDGE_SPLIT` (42 deg).
- Verified for 0 inverted closed shells, 0 non-oriented shells, 0 normal
  mismatches, linear `COLOR_0 >= 0.27`, zero `COLOR_1`, OPAQUE matte PBR
  (`roughnessFactor = 0.96`, `metallicFactor = 0.0`, `specularFactor = 0.0`,
  `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_ruin_pillar.py"
"""

from __future__ import annotations

from collections import defaultdict
import json
import math
import os
import struct

import bmesh
import bpy
from mathutils import Matrix, Vector
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_jungle_ruin_pillar"
STONE_TEX_NAME = "stone_ruin_carved.png"
MOSS_TEX_NAME = "jungle_foliage.png"

PLINTH_Z0 = -1.60
SHARP_ANGLE_DEG = 42.0
UV_SCALE = 0.36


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


def ao_col(v: float, cool: float = 0.0, warm: float = 0.0) -> tuple[float, float, float, float]:
    """Safe sRGB vertex colour >= 0.63 so exported linear COLOR_0 stays >= 0.35 (>= 0.27 floor)."""
    v = max(0.63, min(0.99, v))
    return (
        clamp01(v - cool * 0.036 + warm * 0.026),
        clamp01(v - cool * 0.008 + warm * 0.012),
        clamp01(v + cool * 0.028 - warm * 0.024),
        1.0,
    )


# ---------------------------------------------------------------------------
# Materials (OPAQUE matte PBR; matches pp_jungle_ruin_temple palette)
# ---------------------------------------------------------------------------

MATERIAL_DEFS = [
    ("RuinStone", STONE_TEX_NAME, None),             # 0: main weathered limestone ashlar (#8C856F)
    ("RuinStoneSun", STONE_TEX_NAME, 0xF5EFE0),      # 1: sunlit dressed cornices, carved reliefs, caps
    ("RuinStoneDeep", STONE_TEX_NAME, 0xC8C0AA),     # 2: recessed talud-tablero bands & necking
    ("RuinSanctum", STONE_TEX_NAME, 0x5E5B4F),       # 3: deep shadowed carved glyph recesses & niches
    ("RuinMoss", MOSS_TEX_NAME, 0xB8CC8A),           # 4: lush matte rainforest moss cushions
]
MAT_STONE = 0
MAT_SUN = 1
MAT_DEEP = 2
MAT_SANCTUM = 3
MAT_MOSS = 4


def make_materials(stone_path: str, moss_path: str) -> list[bpy.types.Material]:
    assert os.path.isfile(stone_path), f"Missing read-only shared texture: {stone_path}"
    assert os.path.isfile(moss_path), f"Missing read-only shared texture: {moss_path}"

    imgs = {}
    for fname, fpath in ((STONE_TEX_NAME, stone_path), (MOSS_TEX_NAME, moss_path)):
        im = bpy.data.images.load(fpath, check_existing=True)
        im.name = fname
        im.colorspace_settings.name = "sRGB"
        imgs[fname] = im

    mats: list[bpy.types.Material] = []
    for mname, tname, tint_hex in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=mname)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0

        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = imgs[tname]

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


# ---------------------------------------------------------------------------
# Outward-wound closed-shell BMesh builders
# ---------------------------------------------------------------------------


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


def _tag_shell(
    faces: list[bmesh.types.BMFace],
    uv_layer,
    col_layer,
    mat_idx: int,
    z_lo: float = PLINTH_Z0,
    z_hi: float = 5.40,
    ao_lo: float = 0.68,
    ao_hi: float = 0.99,
    uv_scale: float = UV_SCALE,
    cool_bias: float = 0.0,
    warm_bias: float = 0.0,
) -> None:
    _ensure_shell_outward(faces)
    span = max(0.05, z_hi - z_lo)
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            p = loop.vert.co
            if mat_idx == MAT_MOSS:
                u = 0.5 + 0.32 * math.sin(p.x * 1.4 + p.y * 1.0)
                v = 0.5 + 0.32 * math.cos(p.y * 1.2 - p.z * 1.5)
            elif az >= ax and az >= ay:
                u, v = p.x * uv_scale + 0.5, p.y * uv_scale + 0.5
            elif ax >= ay:
                u, v = p.y * uv_scale + 0.5, p.z * uv_scale + 0.5
            else:
                u, v = p.x * uv_scale + 0.5, p.z * uv_scale + 0.5
            loop[uv_layer].uv = (u, v)

            if mat_idx == MAT_MOSS:
                up = clamp01((n.z + 0.35) / 1.35)
                mv = ao_lo + (ao_hi - ao_lo) * (0.35 + 0.65 * up)
                loop[col_layer] = ao_col(mv, cool=0.55 * (1.0 - up), warm=0.65 * up)
            else:
                tz = clamp01((p.z - z_lo) / span)
                base_v = ao_lo + (ao_hi - ao_lo) * (0.28 + 0.72 * tz)
                up_boost = 0.05 * max(0.0, n.z)
                down_drop = 0.08 * max(0.0, -n.z)
                cool = cool_bias + 0.52 * clamp01(1.0 - tz * 1.15) + 0.36 * max(0.0, -n.z)
                warm = warm_bias + 0.52 * max(0.0, n.z) * (0.35 + 0.65 * tz) + 0.18 * max(0.0, n.y)
                loop[col_layer] = ao_col(base_v + up_boost - down_drop, cool=cool, warm=warm)


def _make_oct_ring(
    bm: bmesh.types.BMesh,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z: float,
    ch: float,
) -> list[bmesh.types.BMVert]:
    """8-vertex chamfered rectangle ring (CCW viewed from +Z)."""
    c = min(ch, (x1 - x0) * 0.28, (y1 - y0) * 0.28)
    return [
        bm.verts.new((x0 + c, y0, z)),
        bm.verts.new((x1 - c, y0, z)),
        bm.verts.new((x1, y0 + c, z)),
        bm.verts.new((x1, y1 - c, z)),
        bm.verts.new((x1 - c, y1, z)),
        bm.verts.new((x0 + c, y1, z)),
        bm.verts.new((x0, y1 - c, z)),
        bm.verts.new((x0, y0 + c, z)),
    ]


def add_chamfered_frustum(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    bx0: float,
    bx1: float,
    by0: float,
    by1: float,
    tx0: float,
    tx1: float,
    ty0: float,
    ty1: float,
    z0: float,
    z1: float,
    ch_xy: float = 0.08,
    ch_top: float = 0.035,
    mat_idx: int = MAT_STONE,
    ao_lo: float = 0.68,
    ao_hi: float = 0.98,
    uv_scale: float = UV_SCALE,
) -> list[bmesh.types.BMFace]:
    """Closed outward-wound chamfered stone tier with optional beveled top lip."""
    rings: list[list[bmesh.types.BMVert]] = [_make_oct_ring(bm, bx0, bx1, by0, by1, z0, ch_xy)]
    if ch_top > 1e-4 and (z1 - z0) > ch_top * 2.4:
        t_lip = 1.0 - ch_top / (z1 - z0)
        lx0 = bx0 + (tx0 - bx0) * t_lip
        lx1 = bx1 + (tx1 - bx1) * t_lip
        ly0 = by0 + (ty0 - by0) * t_lip
        ly1 = by1 + (ty1 - by1) * t_lip
        rings.append(_make_oct_ring(bm, lx0, lx1, ly0, ly1, z1 - ch_top, ch_xy))
        rings.append(
            _make_oct_ring(
                bm,
                tx0 + ch_top,
                tx1 - ch_top,
                ty0 + ch_top,
                ty1 - ch_top,
                z1,
                max(0.015, ch_xy - ch_top * 0.4),
            )
        )
    else:
        rings.append(_make_oct_ring(bm, tx0, tx1, ty0, ty1, z1, ch_xy))

    faces: list[bmesh.types.BMFace] = [bm.faces.new(list(reversed(rings[0])))]
    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        k = len(r0)
        for i in range(k):
            j = (i + 1) % k
            faces.append(bm.faces.new([r0[i], r0[j], r1[j], r1[i]]))
    faces.append(bm.faces.new(rings[-1]))

    _tag_shell(faces, uv_layer, col_layer, mat_idx, ao_lo=ao_lo, ao_hi=ao_hi, uv_scale=uv_scale)
    return faces


def add_chamfered_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    ch_xy: float = 0.035,
    ch_top: float = 0.02,
    mat_idx: int = MAT_STONE,
    ao_lo: float = 0.68,
    ao_hi: float = 0.98,
    uv_scale: float = UV_SCALE,
) -> list[bmesh.types.BMFace]:
    return add_chamfered_frustum(
        bm, uv_layer, col_layer,
        x0, x1, y0, y1,
        x0, x1, y0, y1,
        z0, z1,
        ch_xy=ch_xy, ch_top=ch_top,
        mat_idx=mat_idx, ao_lo=ao_lo, ao_hi=ao_hi, uv_scale=uv_scale,
    )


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
    mat_idx: int = MAT_STONE,
    ao_lo: float = 0.68,
    ao_hi: float = 0.98,
    uv_scale: float = UV_SCALE,
) -> list[bmesh.types.BMFace]:
    v = [
        bm.verts.new((x0, y0, z0)),
        bm.verts.new((x1, y0, z0)),
        bm.verts.new((x1, y1, z0)),
        bm.verts.new((x0, y1, z0)),
        bm.verts.new((x0, y0, z1)),
        bm.verts.new((x1, y0, z1)),
        bm.verts.new((x1, y1, z1)),
        bm.verts.new((x0, y1, z1)),
    ]
    fidx = [
        (0, 3, 2, 1),
        (4, 5, 6, 7),
        (0, 1, 5, 4),
        (2, 3, 7, 6),
        (3, 0, 4, 7),
        (1, 2, 6, 5),
    ]
    faces = [bm.faces.new([v[i] for i in fi]) for fi in fidx]
    _tag_shell(faces, uv_layer, col_layer, mat_idx, ao_lo=ao_lo, ao_hi=ao_hi, uv_scale=uv_scale)
    return faces


def add_relief_block_on_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    axis: str,
    sign: float,
    u0: float,
    u1: float,
    z0: float,
    z1: float,
    base_d: float,
    proj: float,
    embed: float = 0.04,
    bevel: float = 0.018,
    mat_idx: int = MAT_SUN,
    ao_lo: float = 0.78,
    ao_hi: float = 0.99,
) -> list[bmesh.types.BMFace]:
    """Add a beveled 3D carved relief block projecting cleanly out from a shaft face.

    `axis` is 'Y' (front/rear faces at y = sign * base_d) or 'X' (side faces at x = sign * base_d).
    Outer face sits at `base_d + proj`, recessed slightly at edges by `bevel` for crisp highlight!
    """
    d_in = sign * (base_d - embed)
    d_mid = sign * (base_d + proj - bevel)
    d_out = sign * (base_d + proj)

    bu = min(bevel, (u1 - u0) * 0.25)
    bz = min(bevel, (z1 - z0) * 0.25)

    def _pt(u: float, z: float, d: float) -> tuple[float, float, float]:
        return (u, d, z) if axis == "Y" else (d, u, z)

    # Three rectangular loops from embedded back -> shoulder -> beveled front cap
    r_in = [
        bm.verts.new(_pt(u0, z0, d_in)),
        bm.verts.new(_pt(u1, z0, d_in)),
        bm.verts.new(_pt(u1, z1, d_in)),
        bm.verts.new(_pt(u0, z1, d_in)),
    ]
    r_mid = [
        bm.verts.new(_pt(u0, z0, d_mid)),
        bm.verts.new(_pt(u1, z0, d_mid)),
        bm.verts.new(_pt(u1, z1, d_mid)),
        bm.verts.new(_pt(u0, z1, d_mid)),
    ]
    r_out = [
        bm.verts.new(_pt(u0 + bu, z0 + bz, d_out)),
        bm.verts.new(_pt(u1 - bu, z0 + bz, d_out)),
        bm.verts.new(_pt(u1 - bu, z1 - bz, d_out)),
        bm.verts.new(_pt(u0 + bu, z1 - bz, d_out)),
    ]

    faces: list[bmesh.types.BMFace] = [
        bm.faces.new(list(reversed(r_in))),
        bm.faces.new(r_out),
    ]
    for r0, r1 in ((r_in, r_mid), (r_mid, r_out)):
        for i in range(4):
            j = (i + 1) % 4
            faces.append(bm.faces.new([r0[i], r0[j], r1[j], r1[i]]))

    _tag_shell(faces, uv_layer, col_layer, mat_idx, ao_lo=ao_lo, ao_hi=ao_hi)
    return faces


def add_moss_cushion(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: tuple[float, float, float],
    radii: tuple[float, float, float],
    seed: int = 1,
    yaw: float = 0.0,
) -> list[bmesh.types.BMFace]:
    """Smooth-shaded organic matte moss pillow draped over a stone ledge."""
    sub = bmesh.new()
    bmesh.ops.create_icosphere(sub, subdivisions=2, radius=1.0)
    cx, cy, cz = center
    rx, ry, rz = radii
    ca, sa = math.cos(yaw), math.sin(yaw)

    for v in sub.verts:
        p = v.co
        ang = math.atan2(p.y, p.x)
        lobe = (
            1.0
            + 0.14 * math.sin(ang * 3.0 + seed * 1.7)
            + 0.09 * math.cos(ang * 5.0 - seed * 2.3)
        )
        lx = p.x * rx * lobe
        ly = p.y * ry * lobe
        if p.z < 0.0:
            lz = p.z * rz * 0.35
        else:
            bump = 1.0 + 0.12 * math.sin(p.x * 3.1 + seed) * math.cos(p.y * 2.9 - seed * 0.7)
            lz = (p.z ** 0.82) * rz * bump
        wx = cx + lx * ca - ly * sa
        wy = cy + lx * sa + ly * ca
        wz = cz + lz
        v.co = Vector((wx, wy, wz))

    vert_map = {v.index: bm.verts.new(v.co) for v in sub.verts}
    faces = [bm.faces.new([vert_map[v.index] for v in f.verts]) for f in sub.faces]
    sub.free()

    _tag_shell(faces, uv_layer, col_layer, MAT_MOSS, ao_lo=0.72, ao_hi=0.98)
    return faces


# ---------------------------------------------------------------------------
# Pass 2 High-Detail Modular Carved Monolith Geometry
# ---------------------------------------------------------------------------


def _shaft_hw_at(z: float) -> float:
    """Linearly tapered half-width of the monolith shaft core (Z = 1.32 .. 3.96 m)."""
    t = clamp01((z - 1.32) / (3.96 - 1.32))
    return 0.54 + (0.46 - 0.54) * t


def build_pillar(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    col = bm.loops.layers.color.new("COLOR_0")

    # =========================================================================
    # 1. BURIED BATTERED FOUNDATION & CORNER BUTTRESSES (Z = -1.60 .. +0.52 m)
    # =========================================================================
    # Heavy bedrock-anchoring battered foundation (closed cap at Z = -1.60 m)
    add_chamfered_frustum(
        bm, uv, col,
        -1.06, +1.06, -1.06, +1.06,
        -0.90, +0.90, -0.90, +0.90,
        PLINTH_Z0, 0.34,
        ch_xy=0.14, ch_top=0.04,
        mat_idx=MAT_STONE, ao_lo=0.64, ao_hi=0.88,
    )
    # Dressed plinth coping slab (Z = 0.34 .. 0.52 m)
    add_chamfered_frustum(
        bm, uv, col,
        -0.96, +0.96, -0.96, +0.96,
        -0.89, +0.89, -0.89, +0.89,
        0.34, 0.52,
        ch_xy=0.12, ch_top=0.04,
        mat_idx=MAT_SUN, ao_lo=0.74, ao_hi=0.96,
    )
    # Four battered corner anchor buttresses extending all the way down to Z = -1.60 m
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx = sx * 0.80
            cy = sy * 0.80
            add_chamfered_frustum(
                bm, uv, col,
                cx - 0.28, cx + 0.28, cy - 0.28, cy + 0.28,
                cx - 0.20, cx + 0.20, cy - 0.20, cy + 0.20,
                PLINTH_Z0, 0.68,
                ch_xy=0.06, ch_top=0.03,
                mat_idx=MAT_STONE, ao_lo=0.65, ao_hi=0.92,
            )

    # =========================================================================
    # 2. STEPPED TALUD-TABLERO PEDESTAL (Z = 0.52 .. 1.34 m)
    # =========================================================================
    # Lower battered talud apron (Z = 0.52 .. 0.90 m)
    add_chamfered_frustum(
        bm, uv, col,
        -0.82, +0.82, -0.82, +0.82,
        -0.73, +0.73, -0.73, +0.73,
        0.52, 0.90,
        ch_xy=0.10, ch_top=0.0,
        mat_idx=MAT_STONE, ao_lo=0.70, ao_hi=0.93,
    )
    # Recessed dark tablero frieze band (Z = 0.88 .. 1.18 m)
    add_chamfered_frustum(
        bm, uv, col,
        -0.66, +0.66, -0.66, +0.66,
        -0.66, +0.66, -0.66, +0.66,
        0.88, 1.18,
        ch_xy=0.08, ch_top=0.0,
        mat_idx=MAT_DEEP, ao_lo=0.68, ao_hi=0.88,
    )
    # 4 corner quoin pilasters framing the pedestal tablero recess
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            qx = sx * 0.63
            qy = sy * 0.63
            add_chamfered_box(
                bm, uv, col,
                qx - 0.12, qx + 0.12,
                qy - 0.12, qy + 0.12,
                0.86, 1.20,
                ch_xy=0.03, ch_top=0.015,
                mat_idx=MAT_STONE, ao_lo=0.74, ao_hi=0.95,
            )
    # Carved stepped frieze medallions centered on all 4 pedestal faces
    for axis, sign in (("Y", 1.0), ("Y", -1.0), ("X", 1.0), ("X", -1.0)):
        add_relief_block_on_face(
            bm, uv, col, axis, sign,
            -0.22, +0.22, 0.94, 1.13,
            base_d=0.66, proj=0.06, bevel=0.018,
            mat_idx=MAT_SUN, ao_lo=0.76, ao_hi=0.97,
        )
        add_relief_block_on_face(
            bm, uv, col, axis, sign,
            -0.10, +0.10, 0.98, 1.09,
            base_d=0.70, proj=0.05, bevel=0.014,
            mat_idx=MAT_STONE, ao_lo=0.80, ao_hi=0.98,
        )

    # Projecting beveled upper pedestal cornice (Z = 1.16 .. 1.34 m)
    add_chamfered_frustum(
        bm, uv, col,
        -0.80, +0.80, -0.80, +0.80,
        -0.73, +0.73, -0.73, +0.73,
        1.16, 1.34,
        ch_xy=0.10, ch_top=0.035,
        mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.98,
    )
    # Moulded base collar seating the shaft onto the pedestal (Z = 1.32 .. 1.46 m)
    add_chamfered_frustum(
        bm, uv, col,
        -0.64, +0.64, -0.64, +0.64,
        -0.59, +0.59, -0.59, +0.59,
        1.32, 1.46,
        ch_xy=0.09, ch_top=0.025,
        mat_idx=MAT_STONE, ao_lo=0.76, ao_hi=0.96,
    )

    # Asymmetric weathered coping stone resting at one corner of the plinth ledge
    add_chamfered_box(
        bm, uv, col,
        -0.96, -0.56, +0.56, +0.94,
        0.49, 0.72,
        ch_xy=0.04, ch_top=0.03,
        mat_idx=MAT_SUN, ao_lo=0.75, ao_hi=0.97,
    )

    # =========================================================================
    # 3. CARVED MONOLITH SHAFT, CORNER QUOINS & 360-DEG STELA RELIEFS (1.34..3.96 m)
    # =========================================================================
    # Core tapered monolith shaft
    add_chamfered_frustum(
        bm, uv, col,
        -0.54, +0.54, -0.54, +0.54,
        -0.46, +0.46, -0.46, +0.46,
        1.34, 3.96,
        ch_xy=0.07, ch_top=0.0,
        mat_idx=MAT_STONE, ao_lo=0.74, ao_hi=0.96,
    )

    # Stepped rusticated corner quoin pilaster bands along all 4 shaft corners
    # 6 alternating stone courses create a crisp, unmistakable carved silhouette!
    quoin_bands = [
        (1.48, 1.84, 0.145, MAT_SUN),
        (1.86, 2.24, 0.125, MAT_STONE),
        (2.26, 2.64, 0.145, MAT_SUN),
        (2.66, 3.04, 0.125, MAT_STONE),
        (3.06, 3.44, 0.145, MAT_SUN),
        (3.46, 3.84, 0.130, MAT_STONE),
    ]
    for z0, z1, qw, qmat in quoin_bands:
        zm = 0.5 * (z0 + z1)
        hw = _shaft_hw_at(zm)
        q_off = hw - qw * 0.36
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                cx = sx * q_off
                cy = sy * q_off
                add_chamfered_box(
                    bm, uv, col,
                    cx - qw * 0.55, cx + qw * 0.55,
                    cy - qw * 0.55, cy + qw * 0.55,
                    z0, z1,
                    ch_xy=0.025, ch_top=0.014,
                    mat_idx=qmat, ao_lo=0.76, ao_hi=0.98,
                )

    # Carved mid-shaft stone belt moulding (ties lower & upper carved registers cleanly)
    add_chamfered_frustum(
        bm, uv, col,
        -0.55, +0.55, -0.55, +0.55,
        -0.54, +0.54, -0.54, +0.54,
        2.56, 2.70,
        ch_xy=0.08, ch_top=0.022,
        mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.98,
    )

    # --- A. PRIMARY FRONT STELA FACE (+Y -> glTF -Z): Guardian Mask + Glyph Cartouches ---
    # Upper register recessed sanctum frame (Z = 2.76 .. 3.82 m)
    hw_up = _shaft_hw_at(3.28)
    add_relief_block_on_face(
        bm, uv, col, "Y", +1.0,
        -0.31, +0.31, 2.76, 3.82,
        base_d=hw_up, proj=0.022, embed=0.05, bevel=0.008,
        mat_idx=MAT_SANCTUM, ao_lo=0.66, ao_hi=0.76,
    )
    # Sculpted Mesoamerican guardian sun-mask / ceremonial face inside upper front panel!
    # 1) Stepped headdress brow & crest plume
    add_relief_block_on_face(
        bm, uv, col, "Y", +1.0,
        -0.27, +0.27, 3.52, 3.68,
        base_d=hw_up, proj=0.085, bevel=0.020,
        mat_idx=MAT_SUN, ao_lo=0.84, ao_hi=0.99,
    )
    add_relief_block_on_face(
        bm, uv, col, "Y", +1.0,
        -0.16, +0.16, 3.66, 3.78,
        base_d=hw_up, proj=0.095, bevel=0.018,
        mat_idx=MAT_SUN, ao_lo=0.86, ao_hi=0.99,
    )
    # 2) Brow ridge & central T-nose / sun-bar
    add_relief_block_on_face(
        bm, uv, col, "Y", +1.0,
        -0.22, +0.22, 3.38, 3.49,
        base_d=hw_up, proj=0.078, bevel=0.016,
        mat_idx=MAT_STONE, ao_lo=0.82, ao_hi=0.98,
    )
    add_relief_block_on_face(
        bm, uv, col, "Y", +1.0,
        -0.065, +0.065, 3.06, 3.42,
        base_d=hw_up, proj=0.092, bevel=0.016,
        mat_idx=MAT_SUN, ao_lo=0.84, ao_hi=0.99,
    )
    # 3) Flared square ear-spool medallions flanking the eyes
    for sx in (-1.0, 1.0):
        ex = sx * 0.235
        add_relief_block_on_face(
            bm, uv, col, "Y", +1.0,
            ex - 0.065, ex + 0.065, 3.10, 3.34,
            base_d=hw_up, proj=0.082, bevel=0.016,
            mat_idx=MAT_SUN, ao_lo=0.82, ao_hi=0.98,
        )
        # Eye rim block
        ix = sx * 0.125
        add_relief_block_on_face(
            bm, uv, col, "Y", +1.0,
            ix - 0.055, ix + 0.055, 3.20, 3.34,
            base_d=hw_up, proj=0.055, bevel=0.012,
            mat_idx=MAT_DEEP, ao_lo=0.72, ao_hi=0.86,
        )
    # 4) Stepped cheek-bar & ceremonial jaw/chin plinth
    add_relief_block_on_face(
        bm, uv, col, "Y", +1.0,
        -0.23, +0.23, 2.94, 3.07,
        base_d=hw_up, proj=0.075, bevel=0.016,
        mat_idx=MAT_STONE, ao_lo=0.80, ao_hi=0.97,
    )
    add_relief_block_on_face(
        bm, uv, col, "Y", +1.0,
        -0.14, +0.14, 2.82, 2.95,
        base_d=hw_up, proj=0.085, bevel=0.016,
        mat_idx=MAT_SUN, ao_lo=0.82, ao_hi=0.98,
    )

    # Lower front register (Z = 1.56 .. 2.48 m): shadowed recess + 2 stacked Mesoamerican glyph blocks
    hw_lo = _shaft_hw_at(2.02)
    add_relief_block_on_face(
        bm, uv, col, "Y", +1.0,
        -0.31, +0.31, 1.56, 2.48,
        base_d=hw_lo, proj=0.022, embed=0.05, bevel=0.008,
        mat_idx=MAT_SANCTUM, ao_lo=0.66, ao_hi=0.76,
    )
    for gz0, gz1 in ((2.06, 2.40), (1.64, 1.98)):
        # Outer stepped glyph cartouche frame
        add_relief_block_on_face(
            bm, uv, col, "Y", +1.0,
            -0.24, +0.24, gz0, gz1,
            base_d=hw_lo, proj=0.068, bevel=0.016,
            mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.96,
        )
        # Inner raised glyph step-bar
        add_relief_block_on_face(
            bm, uv, col, "Y", +1.0,
            -0.13, +0.13, gz0 + 0.08, gz1 - 0.08,
            base_d=hw_lo, proj=0.095, bevel=0.015,
            mat_idx=MAT_SUN, ao_lo=0.82, ao_hi=0.99,
        )

    # --- B. REAR STELA FACE (-Y -> glTF +Z): Carved Stepped Diamond & Serpent-Fret ---
    # Upper rear register (Z = 2.78 .. 3.76 m)
    add_relief_block_on_face(
        bm, uv, col, "Y", -1.0,
        -0.30, +0.30, 2.78, 3.76,
        base_d=hw_up, proj=0.022, embed=0.05, bevel=0.008,
        mat_idx=MAT_SANCTUM, ao_lo=0.66, ao_hi=0.76,
    )
    # 3 nested stepped Mesoamerican sun-diamond slabs (reads super boldly from behind!)
    for dw, dh, dp, dmat in (
        (0.24, 0.38, 0.064, MAT_STONE),
        (0.16, 0.25, 0.084, MAT_SUN),
        (0.08, 0.13, 0.102, MAT_STONE),
    ):
        add_relief_block_on_face(
            bm, uv, col, "Y", -1.0,
            -dw, +dw, 3.27 - dh, 3.27 + dh,
            base_d=hw_up, proj=dp, bevel=0.016,
            mat_idx=dmat, ao_lo=0.80, ao_hi=0.98,
        )
    # Lower rear register (Z = 1.56 .. 2.48 m): shadowed recess + 3 horizontal step-fret bars
    add_relief_block_on_face(
        bm, uv, col, "Y", -1.0,
        -0.30, +0.30, 1.56, 2.48,
        base_d=hw_lo, proj=0.022, embed=0.05, bevel=0.008,
        mat_idx=MAT_SANCTUM, ao_lo=0.66, ao_hi=0.76,
    )
    for bi, (bz0, bz1) in enumerate(((2.22, 2.40), (1.93, 2.11), (1.64, 1.82))):
        bw = 0.24 if bi != 1 else 0.17
        add_relief_block_on_face(
            bm, uv, col, "Y", -1.0,
            -bw, +bw, bz0, bz1,
            base_d=hw_lo, proj=0.078, bevel=0.016,
            mat_idx=MAT_SUN if bi % 2 == 0 else MAT_STONE,
            ao_lo=0.78, ao_hi=0.98,
        )

    # --- C. SIDE FACES (-X, +X): Framed Stela Panels with Stepped Vertical Fretwork ---
    for sx in (-1.0, 1.0):
        # Upper side shadowed recess + stepped vertical rib & brow hood
        add_relief_block_on_face(
            bm, uv, col, "X", sx,
            -0.27, +0.27, 2.78, 3.74,
            base_d=hw_up, proj=0.022, embed=0.05, bevel=0.008,
            mat_idx=MAT_SANCTUM, ao_lo=0.66, ao_hi=0.76,
        )
        # Projecting carved brow lintel at top of side niche
        add_relief_block_on_face(
            bm, uv, col, "X", sx,
            -0.30, +0.30, 3.58, 3.74,
            base_d=hw_up, proj=0.082, bevel=0.018,
            mat_idx=MAT_SUN, ao_lo=0.82, ao_hi=0.99,
        )
        # Twin stepped geometric fret blocks inside upper side panel
        for fz0, fz1, fw in ((3.22, 3.50, 0.18), (2.86, 3.14, 0.21)):
            add_relief_block_on_face(
                bm, uv, col, "X", sx,
                -fw, +fw, fz0, fz1,
                base_d=hw_up, proj=0.068, bevel=0.016,
                mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.97,
            )
            add_relief_block_on_face(
                bm, uv, col, "X", sx,
                -0.08, +0.08, fz0 + 0.06, fz1 - 0.06,
                base_d=hw_up, proj=0.092, bevel=0.014,
                mat_idx=MAT_SUN, ao_lo=0.82, ao_hi=0.99,
            )

        # Lower side recessed panel + central vertical fluted spine
        add_relief_block_on_face(
            bm, uv, col, "X", sx,
            -0.27, +0.27, 1.56, 2.48,
            base_d=hw_lo, proj=0.022, embed=0.05, bevel=0.008,
            mat_idx=MAT_DEEP, ao_lo=0.68, ao_hi=0.86,
        )
        add_relief_block_on_face(
            bm, uv, col, "X", sx,
            -0.11, +0.11, 1.62, 2.42,
            base_d=hw_lo, proj=0.072, bevel=0.018,
            mat_idx=MAT_STONE, ao_lo=0.76, ao_hi=0.96,
        )

    # =========================================================================
    # 4. CORBELLED CAPITAL, DENTIL COURSE & STEPPED ABACUS (Z = 3.92 .. 4.74 m)
    # =========================================================================
    # Recessed necking shadow band (Z = 3.92 .. 4.14 m)
    add_chamfered_frustum(
        bm, uv, col,
        -0.43, +0.43, -0.43, +0.43,
        -0.43, +0.43, -0.43, +0.43,
        3.92, 4.14,
        ch_xy=0.06, ch_top=0.0,
        mat_idx=MAT_DEEP, ao_lo=0.72, ao_hi=0.88,
    )
    # Lower capital collar ring (Z = 4.12 .. 4.26 m)
    add_chamfered_frustum(
        bm, uv, col,
        -0.54, +0.54, -0.54, +0.54,
        -0.60, +0.60, -0.60, +0.60,
        4.12, 4.26,
        ch_xy=0.09, ch_top=0.0,
        mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.97,
    )
    # Flared corbelled echinus bell (Z = 4.26 .. 4.52 m)
    add_chamfered_frustum(
        bm, uv, col,
        -0.58, +0.58, -0.58, +0.58,
        -0.80, +0.80, -0.80, +0.80,
        4.26, 4.52,
        ch_xy=0.11, ch_top=0.0,
        mat_idx=MAT_STONE, ao_lo=0.80, ao_hi=0.97,
    )
    # Corbelled stone dentil blocks ringing all 4 sides under the abacus cornice!
    # Directly echoes pp_jungle_ruin_temple's signature cornice dentils
    dent_z0, dent_z1 = 4.38, 4.54
    for i in range(5):
        pos = -0.46 + i * 0.23
        for sy in (-1.0, 1.0):
            dy = sy * 0.72
            add_box(
                bm, uv, col,
                pos - 0.062, pos + 0.062,
                dy - 0.11, dy + 0.11,
                dent_z0, dent_z1,
                mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.96,
            )
        for sx in (-1.0, 1.0):
            dx = sx * 0.72
            add_box(
                bm, uv, col,
                dx - 0.11, dx + 0.11,
                pos - 0.062, pos + 0.062,
                dent_z0, dent_z1,
                mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.96,
            )

    # Wide projecting beveled abacus cornice slab (Z = 4.52 .. 4.74 m)
    add_chamfered_frustum(
        bm, uv, col,
        -0.86, +0.86, -0.86, +0.86,
        -0.78, +0.78, -0.78, +0.78,
        4.52, 4.74,
        ch_xy=0.12, ch_top=0.045,
        mat_idx=MAT_SUN, ao_lo=0.84, ao_hi=0.99,
    )

    # =========================================================================
    # 5. STEPPED CEREMONIAL ROOFCOMB CROWN & WEATHERED CAPSTONE (4.74 .. 5.38 m)
    # =========================================================================
    # Lower stepped crown tier with narrow recessed dark niches on all 4 faces
    add_chamfered_frustum(
        bm, uv, col,
        -0.56, +0.56, -0.56, +0.56,
        -0.48, +0.48, -0.48, +0.48,
        4.74, 5.06,
        ch_xy=0.08, ch_top=0.03,
        mat_idx=MAT_STONE, ao_lo=0.84, ao_hi=0.98,
    )
    for axis, sign in (("Y", 1.0), ("Y", -1.0), ("X", 1.0), ("X", -1.0)):
        add_relief_block_on_face(
            bm, uv, col, axis, sign,
            -0.14, +0.14, 4.80, 4.98,
            base_d=0.51, proj=0.025, embed=0.05, bevel=0.008,
            mat_idx=MAT_SANCTUM, ao_lo=0.68, ao_hi=0.78,
        )
        add_relief_block_on_face(
            bm, uv, col, axis, sign,
            -0.20, +0.20, 4.97, 5.06,
            base_d=0.50, proj=0.055, bevel=0.014,
            mat_idx=MAT_SUN, ao_lo=0.86, ao_hi=0.99,
        )

    # Upper beveled ceremonial crest capstone (Z = 5.06 .. 5.38 m)
    add_chamfered_frustum(
        bm, uv, col,
        -0.36, +0.36, -0.36, +0.36,
        -0.28, +0.28, -0.28, +0.28,
        5.06, 5.38,
        ch_xy=0.06, ch_top=0.04,
        mat_idx=MAT_SUN, ao_lo=0.88, ao_hi=0.99,
    )
    # Subtle asymmetric weathered shoulder stone on the capital terrace (breaks CAD symmetry!)
    add_chamfered_box(
        bm, uv, col,
        +0.44, +0.72, -0.68, -0.34,
        4.72, 4.92,
        ch_xy=0.04, ch_top=0.025,
        mat_idx=MAT_STONE, ao_lo=0.84, ao_hi=0.98,
    )

    # =========================================================================
    # 6. RESTRAINED MATTE RAINFOREST MOSS CUSHIONS (reuses jungle_foliage.png)
    # =========================================================================
    moss_specs = [
        # Lower plinth coping shelves (seated cleanly on flat coping between corner buttresses)
        ((-0.34, +0.83, 0.53), (0.28, 0.18, 0.11), 11, 0.20),
        ((+0.83, -0.30, 0.53), (0.18, 0.28, 0.11), 19, -0.25),
        # Upper pedestal cornice ledges
        ((+0.60, +0.56, 1.35), (0.26, 0.20, 0.10), 29, 0.25),
        ((-0.60, -0.56, 1.35), (0.27, 0.20, 0.10), 37, -0.30),
        # High capital cornice terrace nestled cleanly against roofcomb base
        ((-0.52, +0.50, 4.75), (0.24, 0.19, 0.10), 47, 0.35),
        ((+0.50, -0.52, 4.75), (0.22, 0.18, 0.09), 59, -0.25),
    ]
    for ctr, rad, seed, yaw in moss_specs:
        add_moss_cushion(bm, uv, col, ctr, rad, seed=seed, yaw=yaw)

    # =========================================================================
    # Finalize mesh: default smooth shading + selective 42 deg EDGE_SPLIT
    # =========================================================================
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

    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(SHARP_ANGLE_DEG)
    mod.use_edge_sharp = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


# ---------------------------------------------------------------------------
# glTF Export & Strict Verification
# ---------------------------------------------------------------------------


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

    allowed_files = [STONE_TEX_NAME, MOSS_TEX_NAME]
    old_images = doc.get("images", [])
    dedup_images: list[dict] = []
    uri_to_new: dict[str, int] = {}
    old_to_new: dict[int, int] = {}

    for old_i, img in enumerate(old_images):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old_uri).lower()
        chosen = None
        for fname in allowed_files:
            stem = os.path.splitext(fname)[0].lower()
            if stem in raw:
                chosen = fname
                break
        if chosen is None:
            raise RuntimeError(f"Unexpected exported image: {img}")
        target_uri = f"../textures/{chosen}"
        if target_uri not in uri_to_new:
            uri_to_new[target_uri] = len(dedup_images)
            dedup_images.append({"name": chosen, "uri": target_uri})
        old_to_new[old_i] = uri_to_new[target_uri]

    doc["images"] = dedup_images
    for tex in doc.get("textures", []):
        if "source" in tex:
            tex["source"] = old_to_new[tex["source"]]

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    def_by_name = {name: thex for name, _, thex in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in def_by_name:
            thex = def_by_name[mname]
            pbr["baseColorFactor"] = (
                list(hex_lin_rgba(thex)) if thex is not None else [1.0, 1.0, 1.0, 1.0]
            )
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

    allowed_uris = {f"../textures/{STONE_TEX_NAME}", f"../textures/{MOSS_TEX_NAME}"}
    uris = [img.get("uri", "") for img in doc.get("images", [])]
    assert len(uris) == len(set(uris)), f"duplicate image URIs: {uris}"
    for u in uris:
        assert u in allowed_uris, f"unexpected image URI: {u}"
        disk = os.path.normpath(os.path.join(MODELS_DIR, u))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"

    for fname in os.listdir(MODELS_DIR):
        if fname.lower().endswith(".png"):
            raise AssertionError(f"stray texture file in models/: {fname}")

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    max_r_xz = 0.0
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    normal_mismatches = 0
    all_tris = []

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs
            assert "COLOR_0" in attrs
            assert "COLOR_1" not in attrs
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            nrm = _read_accessor(doc, blob, attrs["NORMAL"])
            idx = _read_accessor(doc, blob, prim["indices"])
            total_tris += len(idx) // 3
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
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
                max_r_xz = max(max_r_xz, math.hypot(p[0], p[2]))
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"normal mismatches: {normal_mismatches}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f}"
    assert 2000 <= total_tris <= 8000, f"triangle budget violated: {total_tris} not in [2000, 8000]"

    def _vkey(v):
        return (round(v[0], 4), round(v[1], 4), round(v[2], 4))

    edge_to_tris: dict = defaultdict(list)
    tri_keys = []
    for ti, (p0, p1, p2) in enumerate(all_tris):
        k0, k1, k2 = _vkey(p0), _vkey(p1), _vkey(p2)
        tri_keys.append((k0, k1, k2))
        for a, b in ((k0, k1), (k1, k2), (k2, k0)):
            edge_to_tris[(a, b) if a < b else (b, a)].append(ti)

    visited = [False] * len(all_tris)
    closed_shells = 0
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
        for cti in comp:
            p0, p1, p2 = all_tris[cti]
            k0, k1, k2 = tri_keys[cti]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                direc[(a, b)] += 1
                undir[(a, b) if a < b else (b, a)] += 1
            cx = p1[1] * p2[2] - p1[2] * p2[1]
            cy = p1[2] * p2[0] - p1[0] * p2[2]
            cz = p1[0] * p2[1] - p1[1] * p2[0]
            vol6 += p0[0] * cx + p0[1] * cy + p0[2] * cz
        if all(c == 2 for c in undir.values()):
            closed_shells += 1
            if not all(direc[(b, a)] == direc[(a, b)] for (a, b) in direc):
                non_oriented_shells += 1
            if vol6 < -1e-9:
                inverted_shells += 1

    assert non_oriented_shells == 0, f"non-oriented closed shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"inverted shells: {inverted_shells}"

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "footprint_radius": max_r_xz,
        "tris": total_tris,
        "closed_shells": closed_shells,
        "inverted_shells": inverted_shells,
        "normal_mismatches": normal_mismatches,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(doc.get("materials", [])),
        "textures": sorted(uris),
    }


# ---------------------------------------------------------------------------
# Pass 2 4-Panel Verification Preview (1280x800: Front, Detail, Rear, 35 deg Slope)
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(
    cam: bpy.types.Object,
    loc: tuple[float, float, float],
    tgt: tuple[float, float, float],
    lens: float,
) -> None:
    cam.location = Vector(loc)
    fwd = (Vector(tgt) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.lens = lens
    cam.data.clip_start = 0.1
    cam.data.clip_end = 200.0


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

    out_img = bpy.data.images.new("_pillar_final_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def render_final_preview(obj: bpy.types.Object) -> str:
    """4-panel Cycles verification sheet (24 samples, 640x400 x 4 -> 1280x800):
    1) Top-Left:     Front-Left 3/4 (+Y carved guardian sun-mask & glyph cartouches)
    2) Top-Right:    Hero close-up (carved stela mask, corner quoins, dentils, roofcomb & moss)
    3) Bottom-Left:  Rear-Right 3/4 (-Y / +X rear sun-diamond & side fretwork panels)
    4) Bottom-Right: 35-degree hillside slope grounding check (proving buried -1.60 m plinth!)
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.04

    world = scene.world or bpy.data.worlds.new("JunglePillarWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0xB4DCCB)
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x2B748C)
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.90
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_d = bpy.data.lights.new("JungleSun", type="SUN")
    sun_d.energy = 3.2
    sun_d.color = (1.0, 0.96, 0.88)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("JungleSun", sun_d)
    bpy.context.collection.objects.link(sun_o)

    fill_d = bpy.data.lights.new("JungleFill", type="SUN")
    fill_d.energy = 0.95
    fill_d.color = (0.70, 0.88, 0.86)
    fill_o = bpy.data.objects.new("JungleFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = Vector((0.55, 0.50, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()

    # Flat forest floor loam plane at Z = 0.00 m
    bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_ground"
    ground.data.materials.append(_make_flat_mat("_JungleLoam", hex_lin_rgba(0x2F5934)))

    # 35-degree downhill tropical laterite slope passing cleanly through (0, 0, 0)
    # Rotating local +Z by rx = -35 deg around +X gives world normal (0, -sin(rx), cos(rx)),
    # so +Y drops downhill (z = y * tan(-35 deg)). Offset center along -normal by slab_thick/2.
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    slope_slab = bpy.context.active_object
    slope_slab.name = "_preview_35deg_slope"
    ang_s = math.radians(-35.0)
    slab_thick = 10.0
    slope_slab.scale = (36.0, 36.0, slab_thick)
    slope_slab.rotation_euler = (ang_s, 0.0, 0.0)
    ny = -math.sin(ang_s)
    nz = math.cos(ang_s)
    slope_slab.location = (0.0, -ny * slab_thick * 0.5, -nz * slab_thick * 0.5)
    slope_slab.data.materials.append(_make_flat_mat("_JungleLaterite", hex_lin_rgba(0x8A6044)))
    slope_slab.hide_render = True

    cam_d = bpy.data.cameras.new("FinalCam")
    cam_o = bpy.data.objects.new("FinalCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    scene.render.resolution_x = pw
    scene.render.resolution_y = ph
    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_final_{i}.png") for i in range(4)]

    views = [
        # Panel 0 (Top-Left): Front-Left 3/4 (+Y carved mask & glyph shaft)
        ((-5.8, +7.6, 3.3), (0.0, 0.0, 2.55), 34.0, False),
        # Panel 1 (Top-Right): Close-up on carved guardian mask, dentils, full roofcomb & moss
        ((+3.9, +5.2, 4.45), (0.0, 0.0, 3.95), 38.0, False),
        # Panel 2 (Bottom-Left): Rear-Right 3/4 (-Y sun-diamond & +X side fretwork)
        ((+6.0, -7.4, 3.4), (0.0, 0.0, 2.55), 34.0, False),
        # Panel 3 (Bottom-Right): 35-degree hillside slope grounding check (downhill side exposed!)
        ((+7.2, +6.6, 2.4), (0.0, 0.2, 2.15), 31.0, True),
    ]

    for idx, (loc, tgt, lens, is_slope) in enumerate(views):
        ground.hide_render = is_slope
        slope_slab.hide_render = not is_slope
        if idx == 2:
            sun_o.rotation_euler = Vector((0.52, 0.62, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()
        else:
            sun_o.rotation_euler = Vector((-0.56, -0.52, -0.64)).normalized().to_track_quat("-Z", "Y").to_euler()
        _aim_camera(cam_o, loc, tgt, lens)
        scene.render.filepath = tmps[idx]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)

    _stitch_2x2(tmps, out_path)
    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for o in (ground, slope_slab, cam_o, sun_o, fill_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    stone_path = os.path.join(TEX_DIR, STONE_TEX_NAME)
    moss_path = os.path.join(TEX_DIR, MOSS_TEX_NAME)
    mats = make_materials(stone_path, moss_path)
    obj = build_pillar(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print(f"=== {ASSET_ID} Pass 2 High-Detail Summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Preview:         {preview_path}")
    print(f"Textures ({len(stats['textures'])}):    {', '.join(stats['textures'])}")
    print(f"Facing:          Blender +Y -> glTF -Z (primary carved stela face +Y / glTF -Z)")
    print(f"AABB min (glTF): X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m")
    print(f"AABB max (glTF): X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m")
    print(f"Size (glTF):     W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried depth:    glTF Y = {mn[1]:.3f} m (battered plinth + 4 corner buttresses to -1.60 m)")
    print(f"Footprint rad:   {stats['footprint_radius']:.3f} m")
    print(f"Triangles:       {stats['tris']} (target 2,000-8,000)")
    print(f"Closed shells:   {stats['closed_shells']} (inverted={stats['inverted_shells']}, mismatches={stats['normal_mismatches']})")
    print(f"Materials:       {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"COLOR_0 lin:     [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}] (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
