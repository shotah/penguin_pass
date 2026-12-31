# SPDX-License-Identifier: CC0-1.0
"""Road-Spanning Jungle Ruin Gateway (`pp_jungle_ruin_arch`) — Pass 2 High-Detail Polish.

Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/courses/jungle-kit.md`, `docs/blender-assets.md`).
Designed as the direct architectural companion to `pp_jungle_ruin_temple`.

Reuses read-only (never overwrites):
- `godot/assets/penguin-pass/textures/stone_ruin_carved.png` (weathered limestone
  ashlar centered on `#8C856F`, authored by `pp_jungle_ruin_temple.py`).
- `godot/assets/penguin-pass/textures/jungle_foliage.png` (sculpted matte
  rainforest moss cushions draped on cornice ledges and terrace shelves).

Structural & clearance contract (Blender Z-up, 1 unit = 1 m):
- Road passes along Blender Y (exports to glTF Z), centered at X = 0.
- Front ceremonial approach faces Blender +Y (exports to glTF -Z).
- Two monumental talud-tablero pier towers stand at left (-X) and right (+X),
  leaving a strictly unobstructed clear road opening >= 7.10 m (>= 6.40 m spec)
  from Z = 0.00 m up to Z = 5.90 m.
- Classic 4-course stepped Maya corbelled arch vault springs at Z = 5.90 m
  (strictly >= 5.60 m headroom across the full clear opening) and rises to
  Z = 7.34 m at the coffered central capstone vault.
- Buried battered limestone plinths, corner anchor buttresses, and continuous
  front pier ceremonial staircases with sloped alfarda cheek walls extend
  solidly to Z = -2.00 m (`origin_at_base: false`, `lift_m: 0.0`).
- Default smooth shading (`face.smooth = True`) with beveled masonry profiles
  and selective masonry creases via `EDGE_SPLIT` (42 deg).
- Verified for 0 inverted closed shells, 0 normal mismatches, linear
  `COLOR_0 >= 0.27`, zero `COLOR_1`, OPAQUE matte PBR (`roughnessFactor = 0.96`,
  `metallicFactor = 0.0`, `specularFactor = 0.0`, `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_ruin_arch.py"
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

ASSET_ID = "pp_jungle_ruin_arch"
STONE_TEX_NAME = "stone_ruin_carved.png"
MOSS_TEX_NAME = "jungle_foliage.png"

PLINTH_Z0 = -2.00
SHARP_ANGLE_DEG = 42.0

# Hard clearance specs
REQ_CLEAR_WIDTH_M = 6.40
REQ_HEADROOM_M = 5.60

# Gateway geometry envelope (generous clearance margins)
PIER_INNER_PLINTH_X = 3.55   # -> >= 7.10 m clear width even at widest base plinth
PIER_INNER_SHAFT_X = 3.74    # -> >= 7.48 m clear width between pier shafts
PIER_OUTER_SHAFT_X = 6.10
PIER_CENTER_X = 0.5 * (PIER_INNER_SHAFT_X + PIER_OUTER_SHAFT_X)  # 4.92 m
SOFFIT_MIN_Z = 5.90          # >= 5.60 m across full clear width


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
# Materials — exact visual match with `pp_jungle_ruin_temple` (read-only textures)
# ---------------------------------------------------------------------------

MATERIAL_DEFS = [
    ("RuinStone", STONE_TEX_NAME, None),          # 0: main weathered limestone ashlar (#8C856F)
    ("RuinStoneSun", STONE_TEX_NAME, 0xF5EFE0),   # 1: sunlit dressed cornices, lintels, steps, caps
    ("RuinStoneDeep", STONE_TEX_NAME, 0xC8C0AA),  # 2: recessed talud-tablero panels & friezes
    ("RuinSanctum", STONE_TEX_NAME, 0x5E5B4F),    # 3: deep shadowed shrine portals & roofcomb niches
    ("RuinMoss", MOSS_TEX_NAME, 0xB8CC8A),        # 4: sculpted matte rainforest moss cushions
]
MAT_STONE = 0
MAT_SUN = 1
MAT_DEEP = 2
MAT_SANCTUM = 3
MAT_MOSS = 4


def make_materials(stone_path: str, moss_path: str) -> list[bpy.types.Material]:
    assert os.path.isfile(stone_path), f"Missing read-only stone texture: {stone_path}"
    assert os.path.isfile(moss_path), f"Missing read-only moss texture: {moss_path}"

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
    z_hi: float = 12.6,
    ao_lo: float = 0.68,
    ao_hi: float = 0.99,
    uv_scale: float = 0.34,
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
                u = 0.5 + 0.32 * math.sin(p.x * 1.3 + p.y * 0.9)
                v = 0.5 + 0.32 * math.cos(p.y * 1.1 - p.z * 1.4)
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
                # Cool humid shadow under the vault & near ground; warm sun-kissed tops & front
                cool = cool_bias + 0.52 * clamp01(1.0 - tz * 1.15) + 0.42 * max(0.0, -n.z)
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
    c = min(ch, (x1 - x0) * 0.25, (y1 - y0) * 0.25)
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
    ch_xy: float = 0.10,
    ch_top: float = 0.04,
    mat_idx: int = MAT_STONE,
    ao_lo: float = 0.68,
    ao_hi: float = 0.98,
    uv_scale: float = 0.34,
) -> list[bmesh.types.BMFace]:
    rings: list[list[bmesh.types.BMVert]] = []
    rings.append(_make_oct_ring(bm, bx0, bx1, by0, by1, z0, ch_xy))
    if ch_top > 1e-4 and (z1 - z0) > ch_top * 2.5:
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
                max(0.02, ch_xy - ch_top * 0.4),
            )
        )
    else:
        rings.append(_make_oct_ring(bm, tx0, tx1, ty0, ty1, z1, ch_xy))

    faces: list[bmesh.types.BMFace] = []
    faces.append(bm.faces.new(list(reversed(rings[0]))))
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
    ch_xy: float = 0.05,
    ch_top: float = 0.03,
    mat_idx: int = MAT_STONE,
    ao_lo: float = 0.68,
    ao_hi: float = 0.98,
    uv_scale: float = 0.34,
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
    uv_scale: float = 0.34,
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


def add_sloped_alfarda(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y_back: float,
    y_front: float,
    z_bot: float,
    z_top_back: float,
    z_top_front: float,
    bevel: float = 0.04,
    mat_idx: int = MAT_SUN,
    ao_lo: float = 0.66,
    ao_hi: float = 0.97,
) -> list[bmesh.types.BMFace]:
    """Solid closed beveled balustrade / alfarda cheek wall extending down to z_bot."""
    bv = min(bevel, (x1 - x0) * 0.25)

    def _sec(y: float, zt: float) -> list[bmesh.types.BMVert]:
        return [
            bm.verts.new((x0, y, z_bot)),
            bm.verts.new((x1, y, z_bot)),
            bm.verts.new((x1, y, zt - bv)),
            bm.verts.new((x1 - bv, y, zt)),
            bm.verts.new((x0 + bv, y, zt)),
            bm.verts.new((x0, y, zt - bv)),
        ]

    rb = _sec(y_back, z_top_back)
    rf = _sec(y_front, z_top_front)
    faces: list[bmesh.types.BMFace] = []
    faces.append(bm.faces.new(rb))
    faces.append(bm.faces.new(list(reversed(rf))))
    k = len(rb)
    for i in range(k):
        j = (i + 1) % k
        faces.append(bm.faces.new([rb[j], rb[i], rf[i], rf[j]]))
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
    """Smooth-shaded organic matte rainforest moss pillow draped over a stone ledge."""
    cx, cy, cz = center
    rx, ry, rz = radii
    ca, sa = math.cos(yaw), math.sin(yaw)

    segs = 12
    # 3 elevation rings (tucked base, shoulder, upper crown) + apex -> 70 tris, closed & smooth
    ring_specs = [
        (1.00, -0.18),
        (0.92, 0.36),
        (0.56, 0.82),
    ]
    rings: list[list[bmesh.types.BMVert]] = []

    def _to_world(lx: float, ly: float, lz: float) -> Vector:
        return Vector((cx + lx * ca - ly * sa, cy + lx * sa + ly * ca, cz + lz))

    for r_frac, z_frac in ring_specs:
        ring: list[bmesh.types.BMVert] = []
        for si in range(segs):
            ang = (si / segs) * math.tau
            lobe = (
                1.0
                + 0.14 * math.sin(ang * 3.0 + seed * 1.7)
                + 0.09 * math.cos(ang * 5.0 - seed * 2.3)
            )
            lx = math.cos(ang) * rx * r_frac * lobe
            ly = math.sin(ang) * ry * r_frac * lobe
            if z_frac < 0.0:
                lz = z_frac * rz
            else:
                bump = 1.0 + 0.11 * math.sin(ang * 2.0 + seed) * math.cos(ang * 3.0 - seed * 0.7)
                lz = z_frac * rz * bump
            ring.append(bm.verts.new(_to_world(lx, ly, lz)))
        rings.append(ring)

    apex_v = bm.verts.new(_to_world(0.0, 0.0, rz * (1.02 + 0.06 * math.sin(seed * 1.3))))
    faces: list[bmesh.types.BMFace] = []
    # Closed flat bottom cap (normal -Z)
    faces.append(bm.faces.new(list(reversed(rings[0]))))
    # Smooth side & shoulder bands
    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        for i in range(segs):
            j = (i + 1) % segs
            faces.append(bm.faces.new([r0[i], r0[j], r1[j], r1[i]]))
    # Smooth crown fan
    top_r = rings[-1]
    for i in range(segs):
        j = (i + 1) % segs
        faces.append(bm.faces.new([top_r[i], top_r[j], apex_v]))

    _tag_shell(faces, uv_layer, col_layer, MAT_MOSS, ao_lo=0.72, ao_hi=0.98)
    return faces


def _sym_x(sx: float, a: float, b: float) -> tuple[float, float]:
    """Map positive-side [a, b] onto +X (sx > 0) or mirrored [-b, -a] onto -X (sx < 0)."""
    return (a, b) if sx > 0 else (-b, -a)


# ---------------------------------------------------------------------------
# Pass 2 High-Detail Jungle Ruin Arch Geometry
# ---------------------------------------------------------------------------


def build_arch(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    col = bm.loops.layers.color.new("COLOR_0")

    # =========================================================================
    # 1. TWO MONUMENTAL FLANKING TALUD-TABLERO PIERS (X = +-4.92 m)
    #    Strictly clear of |X| < 3.55 m (clear road width >= 7.10 m!)
    # =========================================================================
    for sx in (-1.0, 1.0):
        pc_x = sx * PIER_CENTER_X

        # --- 1A. Buried Battered Limestone Plinth (Z = -2.00 .. +0.62 m) ---
        pl_bx0, pl_bx1 = _sym_x(sx, PIER_INNER_PLINTH_X, 6.56)
        pl_tx0, pl_tx1 = _sym_x(sx, PIER_INNER_PLINTH_X + 0.08, 6.26)
        add_chamfered_frustum(
            bm, uv, col,
            pl_bx0, pl_bx1, -2.36, +2.36,
            pl_tx0, pl_tx1, -2.08, +2.08,
            PLINTH_Z0, 0.42,
            ch_xy=0.20, ch_top=0.04,
            mat_idx=MAT_STONE, ao_lo=0.64, ao_hi=0.89,
        )
        # Dressed beveled plinth coping slab at ground datum (Z = 0.42 .. 0.62 m)
        cp_bx0, cp_bx1 = _sym_x(sx, PIER_INNER_PLINTH_X + 0.04, 6.34)
        cp_tx0, cp_tx1 = _sym_x(sx, PIER_INNER_PLINTH_X + 0.09, 6.24)
        add_chamfered_frustum(
            bm, uv, col,
            cp_bx0, cp_bx1, -2.14, +2.14,
            cp_tx0, cp_tx1, -2.06, +2.06,
            0.42, 0.62,
            ch_xy=0.18, ch_top=0.045,
            mat_idx=MAT_SUN, ao_lo=0.74, ao_hi=0.97,
        )

        # Two battered outer corner anchor buttresses per pier down to Z = -2.00 m
        for sy in (-1.0, 1.0):
            bx0, bx1 = _sym_x(sx, 5.72, 6.84)
            tx0, tx1 = _sym_x(sx, 5.78, 6.52)
            cy = sy * 1.98
            add_chamfered_frustum(
                bm, uv, col,
                bx0, bx1, cy - 0.62, cy + 0.62,
                tx0, tx1, cy - 0.48, cy + 0.48,
                PLINTH_Z0, 0.86,
                ch_xy=0.12, ch_top=0.045,
                mat_idx=MAT_STONE, ao_lo=0.65, ao_hi=0.93,
            )

        # --- 1B. Lower Pier Tier (Z = 0.62 .. 3.24 m) with Deep Front Guardian Shrine Portal ---
        # Rear/central solid pier core behind the recessed +Y guardian shrine doorway
        recess_y = 1.24
        door_hw = 0.56
        door_z1 = 2.54
        cr_bx0, cr_bx1 = _sym_x(sx, PIER_INNER_SHAFT_X, PIER_OUTER_SHAFT_X)
        cr_tx0, cr_tx1 = _sym_x(sx, PIER_INNER_SHAFT_X, 5.88)
        add_chamfered_frustum(
            bm, uv, col,
            cr_bx0, cr_bx1, -1.90, recess_y,
            cr_tx0, cr_tx1, -1.78, recess_y,
            0.60, 3.24,
            ch_xy=0.12, ch_top=0.0,
            mat_idx=MAT_STONE, ao_lo=0.70, ao_hi=0.95,
        )

        # Left & right front jamb piers framing the genuinely recessed guardian doorway (+Y)
        # Inner (road-side) front jamb pier
        ij_bx0, ij_bx1 = _sym_x(sx, PIER_INNER_SHAFT_X, PIER_CENTER_X - door_hw)
        add_chamfered_frustum(
            bm, uv, col,
            ij_bx0, ij_bx1, recess_y - 0.06, 1.90,
            ij_bx0, ij_bx1, recess_y - 0.06, 1.80,
            0.60, door_z1 + 0.04,
            ch_xy=0.08, ch_top=0.0,
            mat_idx=MAT_STONE, ao_lo=0.72, ao_hi=0.95,
        )
        # Outer front jamb pier (with proud outer batter)
        oj_bx0, oj_bx1 = _sym_x(sx, PIER_CENTER_X + door_hw, PIER_OUTER_SHAFT_X)
        oj_tx0, oj_tx1 = _sym_x(sx, PIER_CENTER_X + door_hw, 5.92)
        add_chamfered_frustum(
            bm, uv, col,
            oj_bx0, oj_bx1, recess_y - 0.06, 1.90,
            oj_tx0, oj_tx1, recess_y - 0.06, 1.80,
            0.60, door_z1 + 0.04,
            ch_xy=0.08, ch_top=0.0,
            mat_idx=MAT_STONE, ao_lo=0.72, ao_hi=0.95,
        )

        # Deep shadowed guardian shrine chamber back wall (recessed inside +Y portal)
        add_box(
            bm, uv, col,
            pc_x - (door_hw + 0.06), pc_x + (door_hw + 0.06),
            recess_y - 0.08, recess_y + 0.08,
            0.60, door_z1 + 0.08,
            mat_idx=MAT_SANCTUM, ao_lo=0.66, ao_hi=0.76,
        )

        # Projecting dressed stone jamb pilasters flanking the guardian portal
        for dsx in (-1.0, 1.0):
            jx = pc_x + dsx * (door_hw + 0.13)
            add_chamfered_box(
                bm, uv, col,
                jx - 0.14, jx + 0.14,
                1.74, 1.98,
                0.60, door_z1 + 0.04,
                ch_xy=0.035, ch_top=0.0,
                mat_idx=MAT_SUN, ao_lo=0.76, ao_hi=0.98,
            )

        # Carved monolithic stone lintel spanning over the guardian portal (Z = 2.54 .. 2.86 m)
        ln_x0, ln_x1 = _sym_x(sx, PIER_INNER_SHAFT_X + 0.14, 5.88)
        add_chamfered_box(
            bm, uv, col,
            ln_x0, ln_x1,
            recess_y - 0.06, 2.02,
            door_z1, door_z1 + 0.30,
            ch_xy=0.045, ch_top=0.025,
            mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.98,
        )
        # Upper front pier lintel wall closing above doorway to mid-cornice (Z = 2.82 .. 3.24 m)
        up_bx0, up_bx1 = _sym_x(sx, PIER_INNER_SHAFT_X, 5.90)
        up_tx0, up_tx1 = _sym_x(sx, PIER_INNER_SHAFT_X, 5.86)
        add_chamfered_frustum(
            bm, uv, col,
            up_bx0, up_bx1, recess_y - 0.08, 1.82,
            up_tx0, up_tx1, recess_y - 0.08, 1.78,
            door_z1 + 0.28, 3.24,
            ch_xy=0.08, ch_top=0.0,
            mat_idx=MAT_DEEP, ao_lo=0.74, ao_hi=0.93,
        )
        # 3 small sculpted step-fret relief medallions over each guardian doorway
        for mi in (-1, 0, 1):
            mx = pc_x + mi * 0.44
            add_box(
                bm, uv, col,
                mx - 0.12, mx + 0.12,
                1.76, 1.96,
                2.88, 3.12,
                mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.98,
            )

        # --- 1C. Continuous Pier Ceremonial Staircase & Buried Sub-Stairs (Z = 0.62 -> -2.00 m) ---
        # Constant Mesoamerican pitch (riser 0.22 m, tread 0.27 m, ~39.2 deg) matching temple!
        # Strictly centered at pc_x = +-4.92 m, half-width 0.62 m + alfarda 0.28 m -> |X| >= 4.02 m
        # (leaving a full 0.47 m buffer outside the 7.10 m clear road corridor!).
        riser = 0.22
        tread = 0.27
        stair_hw = 0.62
        bal_w = 0.28
        y_top_edge = 2.02

        # Top landing threshold slab tying portal smoothly into stairs (+0.02 m above plinth top -> no z-fight)
        add_chamfered_box(
            bm, uv, col,
            pc_x - (stair_hw + bal_w), pc_x + (stair_hw + bal_w),
            1.40, y_top_edge + 0.02,
            PLINTH_Z0, 0.64,
            ch_xy=0.035, ch_top=0.015,
            mat_idx=MAT_SUN, ao_lo=0.68, ao_hi=0.97,
        )

        n_steps = int(round((0.62 - PLINTH_Z0) / riser))  # 12 steps (3 above ground, 9 buried sub-stairs)
        y_cur = y_top_edge
        z_cur = 0.62
        for i in range(n_steps):
            z_step_top = z_cur - riser
            if i == n_steps - 1:
                z_step_top = max(PLINTH_Z0 + 0.14, z_step_top)
            y_next = y_cur + tread
            # Solid step riser block anchored to Z = -2.00 m
            add_box(
                bm, uv, col,
                pc_x - stair_hw, pc_x + stair_hw,
                y_cur - 0.04, y_next,
                PLINTH_Z0, z_step_top - 0.05,
                mat_idx=MAT_STONE, ao_lo=0.65, ao_hi=0.93,
            )
            # Projecting step tread nosing slab
            add_box(
                bm, uv, col,
                pc_x - (stair_hw + 0.01), pc_x + (stair_hw + 0.01),
                y_cur - 0.04, y_next + 0.025,
                z_step_top - 0.055, z_step_top,
                mat_idx=MAT_SUN if (i % 2 == 0) else MAT_STONE,
                ao_lo=0.72, ao_hi=0.98,
            )
            y_cur = y_next
            z_cur = z_step_top

        y_stair_end = y_cur

        # Flanking sloped Mesoamerican alfarda cheek walls running down to Z = -2.00 m
        for dsx in (-1.0, 1.0):
            ax0 = pc_x + stair_hw if dsx > 0 else pc_x - (stair_hw + bal_w)
            ax1 = pc_x + (stair_hw + bal_w) if dsx > 0 else pc_x - stair_hw
            add_sloped_alfarda(
                bm, uv, col,
                ax0, ax1,
                y_top_edge - 0.12, y_stair_end + 0.14,
                PLINTH_Z0,
                0.88,              # crisp balustrade height beside top threshold
                PLINTH_Z0 + 0.28,  # buried toe
                bevel=0.04,
                mat_idx=MAT_SUN, ao_lo=0.66, ao_hi=0.97,
            )
            # Top alfarda dice block beside portal threshold
            add_chamfered_box(
                bm, uv, col,
                ax0 - 0.03, ax1 + 0.03,
                y_top_edge - 0.24, y_top_edge + 0.14,
                0.60, 1.06,
                ch_xy=0.04, ch_top=0.0,
                mat_idx=MAT_SUN, ao_lo=0.76, ao_hi=0.98,
            )
            # Ground-datum flank pier block (at Z = 0.00 m, grounded down to Z = -2.00 m)
            y_gnd = y_top_edge + 2.8 * tread
            add_chamfered_box(
                bm, uv, col,
                ax0 - 0.04, ax1 + 0.04,
                y_gnd - 0.24, y_gnd + 0.24,
                PLINTH_Z0, 0.56,
                ch_xy=0.045, ch_top=0.0,
                mat_idx=MAT_SUN, ao_lo=0.68, ao_hi=0.97,
            )

        # --- 1D. Rear (-Y) & Outer (+-X) Recessed Blind Niches + Inner Roadway Panel ---
        # Rear (-Y) blind shrine niche + sill + lintel hood (360-deg craft!)
        add_box(
            bm, uv, col,
            pc_x - 0.48, pc_x + 0.48,
            -1.92, -1.74,
            1.02, 2.48,
            mat_idx=MAT_SANCTUM, ao_lo=0.68, ao_hi=0.78,
        )
        add_chamfered_box(
            bm, uv, col,
            pc_x - 0.64, pc_x + 0.64,
            -2.00, -1.74,
            0.84, 1.04,
            ch_xy=0.03, ch_top=0.0,
            mat_idx=MAT_SUN, ao_lo=0.76, ao_hi=0.97,
        )
        add_chamfered_box(
            bm, uv, col,
            pc_x - 0.70, pc_x + 0.70,
            -2.02, -1.74,
            2.46, 2.72,
            ch_xy=0.035, ch_top=0.0,
            mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.98,
        )

        # Outer flank (+-X) tall recessed talud-tablero niche panel with sill & lintel
        ox_w = sx * 5.96
        ox0, ox1 = (ox_w - 0.10, ox_w + 0.10)
        add_box(
            bm, uv, col,
            ox0, ox1,
            -0.66, +0.66,
            1.06, 2.48,
            mat_idx=MAT_SANCTUM, ao_lo=0.68, ao_hi=0.78,
        )
        add_chamfered_box(
            bm, uv, col,
            ox_w - 0.16, ox_w + 0.16,
            -0.82, +0.82,
            0.88, 1.08,
            ch_xy=0.03, ch_top=0.0,
            mat_idx=MAT_SUN, ao_lo=0.76, ao_hi=0.96,
        )
        add_chamfered_box(
            bm, uv, col,
            ox_w - 0.18, ox_w + 0.18,
            -0.88, +0.88,
            2.46, 2.72,
            ch_xy=0.035, ch_top=0.0,
            mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.98,
        )

        # Inner road-facing decorative carved stone pilasters (strictly >= 3.66 m -> 7.32 m clear!)
        for sy in (-1.0, 1.0):
            pil_x0, pil_x1 = _sym_x(sx, 3.66, 3.84)
            py = sy * 1.24
            add_chamfered_box(
                bm, uv, col,
                pil_x0, pil_x1,
                py - 0.28, py + 0.28,
                0.60, 3.24,
                ch_xy=0.04, ch_top=0.0,
                mat_idx=MAT_SUN, ao_lo=0.74, ao_hi=0.96,
            )

        # --- 1E. Mid-Pier Tablero Frieze & Projecting Cornice Belt (Z = 3.24 .. 3.82 m) ---
        # Recessed frieze band (Z = 3.24 .. 3.56 m)
        fr_x0, fr_x1 = _sym_x(sx, PIER_INNER_SHAFT_X + 0.04, 5.80)
        add_chamfered_frustum(
            bm, uv, col,
            fr_x0, fr_x1, -1.72, +1.72,
            fr_x0, fr_x1, -1.72, +1.72,
            3.22, 3.58,
            ch_xy=0.10, ch_top=0.0,
            mat_idx=MAT_DEEP, ao_lo=0.72, ao_hi=0.90,
        )
        # Proud corner quoin pilasters framing mid-pier frieze
        for qx_local in (PIER_INNER_SHAFT_X + 0.16, 5.72):
            for sy in (-1.0, 1.0):
                qx0, qx1 = _sym_x(sx, qx_local - 0.18, qx_local + 0.18)
                qy = sy * 1.62
                add_box(
                    bm, uv, col,
                    qx0, qx1, qy - 0.20, qy + 0.20,
                    3.22, 3.58,
                    mat_idx=MAT_STONE, ao_lo=0.76, ao_hi=0.95,
                )
        # Projecting beveled mid-pier cornice slab (Z = 3.56 .. 3.84 m; inner edge >= 3.60 m!)
        mc_bx0, mc_bx1 = _sym_x(sx, 3.60, 6.08)
        mc_tx0, mc_tx1 = _sym_x(sx, 3.66, 5.98)
        add_chamfered_frustum(
            bm, uv, col,
            mc_bx0, mc_bx1, -1.96, +1.96,
            mc_tx0, mc_tx1, -1.86, +1.86,
            3.56, 3.84,
            ch_xy=0.14, ch_top=0.045,
            mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.99,
        )

        # --- 1F. Upper Pier Shaft (Z = 3.84 .. 5.90 m) ---
        up2_bx0, up2_bx1 = _sym_x(sx, PIER_INNER_SHAFT_X, 5.84)
        up2_tx0, up2_tx1 = _sym_x(sx, PIER_INNER_SHAFT_X, 5.66)
        add_chamfered_frustum(
            bm, uv, col,
            up2_bx0, up2_bx1, -1.76, +1.76,
            up2_tx0, up2_tx1, -1.66, +1.66,
            3.82, SOFFIT_MIN_Z,
            ch_xy=0.12, ch_top=0.0,
            mat_idx=MAT_STONE, ao_lo=0.76, ao_hi=0.97,
        )
        # Recessed upper pier blind niches on front (+Y), rear (-Y), and outer flank (+-X)
        for sy in (-1.0, 1.0):
            ny = sy * 1.70
            add_box(
                bm, uv, col,
                pc_x - 0.44, pc_x + 0.44,
                ny - 0.08, ny + 0.08,
                4.24, 5.38,
                mat_idx=MAT_SANCTUM, ao_lo=0.68, ao_hi=0.78,
            )
            add_box(
                bm, uv, col,
                pc_x - 0.56, pc_x + 0.56,
                ny - 0.13, ny + 0.13,
                4.08, 4.26,
                mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.97,
            )
            add_box(
                bm, uv, col,
                pc_x - 0.58, pc_x + 0.58,
                ny - 0.14, ny + 0.14,
                5.36, 5.56,
                mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.98,
            )
        # Outer upper blind niche
        uox = sx * 5.74
        add_box(
            bm, uv, col,
            uox - 0.08, uox + 0.08,
            -0.52, +0.52,
            4.28, 5.36,
            mat_idx=MAT_SANCTUM, ao_lo=0.68, ao_hi=0.78,
        )
        add_box(
            bm, uv, col,
            uox - 0.14, uox + 0.14,
            -0.64, +0.64,
            4.12, 4.30,
            mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.97,
        )
        add_box(
            bm, uv, col,
            uox - 0.15, uox + 0.15,
            -0.68, +0.68,
            5.34, 5.56,
            mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.98,
        )
        # Sculpted springing impost / capital band at top of pier (Z = 5.66 .. 5.90 m)
        # Inner edge strictly at |X| = 3.58 m (>= 7.16 m clear width!)
        imp_x0, imp_x1 = _sym_x(sx, 3.58, 5.84)
        add_chamfered_box(
            bm, uv, col,
            imp_x0, imp_x1, -1.80, +1.80,
            5.66, SOFFIT_MIN_Z,
            ch_xy=0.10, ch_top=0.025,
            mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.98,
        )

    # =========================================================================
    # 2. STEPPED MAYA CORBELLED ARCH VAULT (Z = 5.90 .. 7.36 m)
    #    Minimum soffit height strictly >= 5.90 m (>= 5.60 m requirement!)
    #    Vault apex rises to Z = 7.36 m over the road centerline!
    # =========================================================================
    # 4 crisp inward-stepping Maya corbel tiers: each has a dressed beveled soffit
    # nosing slab (MAT_SUN) + weathered ashlar backing block (MAT_STONE)
    corbel_tiers = [
        # (z0, z1, inner_x, outer_x, half_y)
        (5.90, 6.26, 3.22, 5.76, 1.66),
        (6.26, 6.62, 2.58, 5.72, 1.64),
        (6.62, 6.98, 1.90, 5.68, 1.62),
        (6.98, 7.36, 1.18, 5.64, 1.60),
    ]
    for ci, (z0, z1, ix, ox, hy) in enumerate(corbel_tiers):
        for sx in (-1.0, 1.0):
            # Lower beveled soffit moulding slab (catches crisp light edge along the arch curve!)
            nx0, nx1 = _sym_x(sx, ix, ox + 0.06)
            add_chamfered_box(
                bm, uv, col,
                nx0, nx1, -(hy + 0.05), +(hy + 0.05),
                z0, z0 + 0.11,
                ch_xy=0.05, ch_top=0.02,
                mat_idx=MAT_SUN, ao_lo=0.76 + ci * 0.02, ao_hi=0.97,
            )
            # Upper ashlar corbel course body
            bx0, bx1 = _sym_x(sx, ix + 0.03, ox)
            add_chamfered_box(
                bm, uv, col,
                bx0, bx1, -hy, +hy,
                z0 + 0.10, z1,
                ch_xy=0.07, ch_top=0.0,
                mat_idx=MAT_STONE, ao_lo=0.76 + ci * 0.02, ao_hi=0.96,
            )

    # Carved arch spandrel relief accents on front (+Y) and rear (-Y) flanks over piers
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            sp_x0, sp_x1 = _sym_x(sx, 3.85, 5.35)
            spy = sy * 1.64
            add_box(
                bm, uv, col,
                sp_x0, sp_x1, spy - 0.08, spy + 0.08,
                6.14, 7.16,
                mat_idx=MAT_DEEP, ao_lo=0.74, ao_hi=0.90,
            )
            # Carved diamond/step-fret boss centered in each spandrel panel
            bcx = sx * 4.60
            add_chamfered_box(
                bm, uv, col,
                bcx - 0.34, bcx + 0.34, spy - 0.14, spy + 0.14,
                6.44, 6.88,
                ch_xy=0.04, ch_top=0.0,
                mat_idx=MAT_SUN, ao_lo=0.82, ao_hi=0.98,
            )

    # Central vault soffit recessed coffer frame (visible looking up as cyclist rides underneath!)
    add_box(
        bm, uv, col,
        -1.22, +1.22, -1.24, +1.24,
        7.34, 7.46,
        mat_idx=MAT_DEEP, ao_lo=0.70, ao_hi=0.82,
    )

    # =========================================================================
    # 3. MONUMENTAL TRIPLE-TIERED ENTABLATURE & CARVED FRIEZE (Z = 7.36 .. 8.88 m)
    # =========================================================================
    # 3A. Lower projecting architrave belt spanning full gateway (Z = 7.36 .. 7.74 m)
    add_chamfered_frustum(
        bm, uv, col,
        -5.88, +5.88, -1.74, +1.74,
        -5.98, +5.98, -1.82, +1.82,
        7.36, 7.74,
        ch_xy=0.14, ch_top=0.035,
        mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.98,
    )

    # 3B. Deeply recessed Mesoamerican tablero frieze (Z = 7.72 .. 8.46 m)
    add_chamfered_frustum(
        bm, uv, col,
        -5.76, +5.76, -1.56, +1.56,
        -5.76, +5.76, -1.56, +1.56,
        7.72, 8.46,
        ch_xy=0.12, ch_top=0.0,
        mat_idx=MAT_DEEP, ao_lo=0.75, ao_hi=0.93,
    )

    # Corner quoin piers framing the entablature frieze on all 4 corners
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            qx = sx * 5.54
            qy = sy * 1.48
            add_box(
                bm, uv, col,
                qx - 0.30, qx + 0.30, qy - 0.24, qy + 0.24,
                7.72, 8.46,
                mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.96,
            )

    # 9 sculpted Mesoamerican step-fret relief medallions across front (+Y) & rear (-Y) friezes
    for sy in (-1.0, 1.0):
        fy = sy * 1.60
        for mi in range(-4, 5):
            mx = mi * 1.14
            is_center = (mi == 0)
            mw = 0.72 if is_center else 0.50
            mh = 0.42 if is_center else 0.34
            mz0 = 8.02 - mh * 0.5
            add_chamfered_box(
                bm, uv, col,
                mx - mw * 0.5, mx + mw * 0.5,
                fy - 0.14, fy + 0.14,
                mz0, mz0 + mh,
                ch_xy=0.035, ch_top=0.0,
                mat_idx=MAT_SUN, ao_lo=0.82, ao_hi=0.99,
            )
            # Inner stepped glyph core on the central & alternating medallions
            if is_center or (abs(mi) == 2):
                add_box(
                    bm, uv, col,
                    mx - mw * 0.26, mx + mw * 0.26,
                    fy - 0.20, fy + 0.20,
                    mz0 + 0.08, mz0 + mh - 0.08,
                    mat_idx=MAT_STONE, ao_lo=0.80, ao_hi=0.98,
                )

    # Side (+-X) frieze carved relief blocks
    for sx in (-1.0, 1.0):
        fx = sx * 5.80
        for my in (-0.66, 0.0, 0.66):
            add_box(
                bm, uv, col,
                fx - 0.14, fx + 0.14,
                my - 0.20, my + 0.20,
                7.85, 8.21,
                mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.98,
            )

    # Corbelled stone dentil blocks ringing underside of upper cornice (matching temple!)
    dentil_z0, dentil_z1 = 8.36, 8.51
    for i in range(15):
        dx = -5.04 + i * 0.72
        for sy in (-1.0, 1.0):
            dy = sy * 1.72
            add_box(
                bm, uv, col,
                dx - 0.13, dx + 0.13,
                dy - 0.16, dy + 0.16,
                dentil_z0, dentil_z1,
                mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.96,
            )
    for i in range(5):
        dy = -1.28 + i * 0.64
        for sx in (-1.0, 1.0):
            dx = sx * 5.88
            add_box(
                bm, uv, col,
                dx - 0.16, dx + 0.16,
                dy - 0.13, dy + 0.13,
                dentil_z0, dentil_z1,
                mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.96,
            )

    # 3C. Deep multi-stepped projecting upper entablature cornice (Z = 8.46 .. 8.92 m)
    add_chamfered_frustum(
        bm, uv, col,
        -6.00, +6.00, -1.80, +1.80,
        -6.28, +6.28, -2.04, +2.04,
        8.46, 8.68,
        ch_xy=0.16, ch_top=0.0,
        mat_idx=MAT_STONE, ao_lo=0.80, ao_hi=0.97,
    )
    add_chamfered_frustum(
        bm, uv, col,
        -6.32, +6.32, -2.08, +2.08,
        -6.16, +6.16, -1.92, +1.92,
        8.68, 8.92,
        ch_xy=0.16, ch_top=0.055,
        mat_idx=MAT_SUN, ao_lo=0.85, ao_hi=0.99,
    )

    # =========================================================================
    # 4. HEROIC 3-PART STEPPED CORBELLED ROOFCOMB / CROWN (Z = 8.92 .. 12.64 m)
    # =========================================================================
    # 4A. Central soaring 4-tier perforated Maya roofcomb tower
    crown_tiers = [
        # (z0, z1, x_hw, y_hd, niche_xs, niche_hw, niche_h)
        (8.92, 9.88, 3.24, 1.06, (-1.68, 0.0, +1.68), 0.34, 0.46),
        (9.88, 10.78, 2.38, 0.88, (-0.86, +0.86), 0.30, 0.42),
        (10.78, 11.62, 1.58, 0.72, (0.0,), 0.28, 0.38),
        (11.62, 12.34, 0.94, 0.56, (), 0.0, 0.0),
    ]
    for ci, (z0, z1, hw, hd, nxs, nhw, nh) in enumerate(crown_tiers):
        # Battered stone tier body
        add_chamfered_frustum(
            bm, uv, col,
            -hw, +hw, -hd, +hd,
            -hw * 0.90, +hw * 0.90, -hd * 0.90, +hd * 0.90,
            z0, z1 - 0.14,
            ch_xy=0.10, ch_top=0.0,
            mat_idx=MAT_STONE, ao_lo=0.82 + ci * 0.02, ao_hi=0.98,
        )
        # Projecting beveled capstone moulding on each roofcomb tier
        add_chamfered_frustum(
            bm, uv, col,
            -(hw * 0.92 + 0.08), +(hw * 0.92 + 0.08),
            -(hd * 0.92 + 0.07), +(hd * 0.92 + 0.07),
            -(hw * 0.88), +(hw * 0.88),
            -(hd * 0.88), +(hd * 0.88),
            z1 - 0.14, z1,
            ch_xy=0.09, ch_top=0.035,
            mat_idx=MAT_SUN, ao_lo=0.86, ao_hi=0.99,
        )
        # Recessed vertical shadow niches on BOTH front (+Y) and rear (-Y) faces
        if nxs:
            nz0 = z0 + 0.14
            nz1 = min(z1 - 0.20, nz0 + nh)
            for nx in nxs:
                for sy in (-1.0, 1.0):
                    ny = sy * (hd * 0.93)
                    add_box(
                        bm, uv, col,
                        nx - nhw, nx + nhw,
                        ny - 0.09, ny + 0.09,
                        nz0, nz1,
                        mat_idx=MAT_SANCTUM, ao_lo=0.68, ao_hi=0.78,
                    )
                    # Projecting stone lintel brow over each roofcomb niche
                    add_box(
                        bm, uv, col,
                        nx - (nhw + 0.14), nx + (nhw + 0.14),
                        ny - 0.12, ny + 0.12,
                        nz1 - 0.02, nz1 + 0.10,
                        mat_idx=MAT_SUN, ao_lo=0.85, ao_hi=0.99,
                    )

    # Weathered stepped apex capstone block crowning the central roofcomb (Z = 12.34 .. 12.64 m)
    add_chamfered_box(
        bm, uv, col,
        -0.62, +0.62, -0.40, +0.40,
        12.30, 12.64,
        ch_xy=0.06, ch_top=0.04,
        mat_idx=MAT_SUN, ao_lo=0.88, ao_hi=0.99,
    )

    # 4B. Flanking 2-tier corner pier crown turrets over left & right piers (Z = 8.92 .. 10.42 m)
    for sx in (-1.0, 1.0):
        tx = sx * 4.92
        turret_tiers = [
            (8.92, 9.72, 0.96, 1.02, True),
            (9.72, 10.36, 0.68, 0.72, False),
        ]
        for ti, (z0, z1, thw, thd, has_niche) in enumerate(turret_tiers):
            add_chamfered_frustum(
                bm, uv, col,
                tx - thw, tx + thw, -thd, +thd,
                tx - thw * 0.88, tx + thw * 0.88, -thd * 0.88, +thd * 0.88,
                z0, z1 - 0.12,
                ch_xy=0.09, ch_top=0.0,
                mat_idx=MAT_STONE, ao_lo=0.82 + ti * 0.03, ao_hi=0.98,
            )
            add_chamfered_frustum(
                bm, uv, col,
                tx - (thw * 0.92 + 0.06), tx + (thw * 0.92 + 0.06),
                -(thd * 0.92 + 0.06), +(thd * 0.92 + 0.06),
                tx - thw * 0.86, tx + thw * 0.86,
                -thd * 0.86, +thd * 0.86,
                z1 - 0.12, z1,
                ch_xy=0.08, ch_top=0.03,
                mat_idx=MAT_SUN, ao_lo=0.86, ao_hi=0.99,
            )
            if has_niche:
                for sy in (-1.0, 1.0):
                    ny = sy * (thd * 0.92)
                    add_box(
                        bm, uv, col,
                        tx - 0.24, tx + 0.24,
                        ny - 0.08, ny + 0.08,
                        z0 + 0.14, z1 - 0.22,
                        mat_idx=MAT_SANCTUM, ao_lo=0.68, ao_hi=0.78,
                    )

    # Subtle asymmetric weathered masonry blocks resting on upper ledges (organic ruin character!)
    weathered_blocks = [
        (-3.68, +0.92, 8.92, 0.56, 0.42, 0.24),
        (+3.58, -0.88, 8.92, 0.52, 0.38, 0.22),
        (-2.64, +0.52, 9.88, 0.46, 0.34, 0.22),
        (+1.86, -0.44, 10.78, 0.42, 0.32, 0.20),
        (-6.02, +1.25, 0.62, 0.64, 0.44, 0.26),
        (+6.06, -1.30, 0.62, 0.60, 0.42, 0.24),
    ]
    for wx, wy, wz, bw, bd, bh in weathered_blocks:
        add_chamfered_box(
            bm, uv, col,
            wx - bw * 0.5, wx + bw * 0.5,
            wy - bd * 0.5, wy + bd * 0.5,
            wz - 0.03, wz + bh,
            ch_xy=0.05, ch_top=0.035,
            mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.98,
        )

    # =========================================================================
    # 5. SCULPTED MATTE RAINFOREST MOSS CUSHIONS ON LEDGES & CORNICES
    # =========================================================================
    moss_specs = [
        # Pier ground-plinth outer ledges (strictly clear of roadway |X| >= 3.9 m!)
        ((-6.15, +1.40, 0.64), (0.68, 0.50, 0.23), 11, 0.30),
        ((-6.18, -1.42, 0.64), (0.66, 0.48, 0.22), 17, -0.35),
        ((+6.16, +1.36, 0.64), (0.64, 0.46, 0.21), 23, -0.25),
        ((+6.12, -1.48, 0.64), (0.72, 0.52, 0.24), 29, 0.45),
        # Mid-pier cornice shelves (Z = 3.84 m)
        ((-5.60, +1.52, 3.86), (0.58, 0.40, 0.18), 31, 0.20),
        ((+5.62, +1.48, 3.86), (0.54, 0.38, 0.17), 41, -0.15),
        ((+5.58, -1.50, 3.86), (0.58, 0.40, 0.18), 43, 0.35),
        # Main entablature top terrace shelves (Z = 8.92 m)
        ((-3.92, +1.42, 8.94), (0.66, 0.44, 0.20), 47, 0.25),
        ((+3.84, +1.38, 8.94), (0.62, 0.42, 0.19), 53, -0.30),
        ((-3.78, -1.40, 8.94), (0.66, 0.44, 0.20), 59, -0.20),
        ((+5.78, -1.24, 8.94), (0.54, 0.38, 0.17), 71, -0.35),
        # Upper roofcomb & wing turret terrace corners (tucked into ledges, never on apex caps)
        ((-2.72, +0.86, 9.90), (0.48, 0.32, 0.15), 73, 0.20),
        ((+2.64, -0.82, 9.90), (0.48, 0.32, 0.15), 79, -0.25),
        ((+4.44, +0.76, 9.74), (0.42, 0.30, 0.14), 89, -0.20),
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
# glTF Export & Strict Verification (including exact clearance envelope check)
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


def _tri_min_abs_x_in_y_band(p0, p1, p2, y_lo: float, y_hi: float) -> float:
    """Conservative minimum |X| of a triangle intersecting height band [y_lo, y_hi]."""
    ys = (p0[1], p1[1], p2[1])
    if max(ys) < y_lo or min(ys) > y_hi:
        return math.inf
    xs = (p0[0], p1[0], p2[0])
    if min(xs) <= 0.0 <= max(xs):
        return 0.0
    return min(abs(x) for x in xs)


def _tri_min_y_in_x_band(p0, p1, p2, half_x: float) -> float:
    """Conservative minimum Y (above 0.5 m) of any triangle intersecting |X| <= half_x."""
    ys = (p0[1], p1[1], p2[1])
    if max(ys) <= 0.5:
        return math.inf
    xs = (p0[0], p1[0], p2[0])
    if max(xs) < -half_x or min(xs) > half_x:
        return math.inf
    return min(y for y in ys if y > 0.5)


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

    min_abs_x_road = math.inf
    min_abs_x_shaft = math.inf
    min_headroom_req_span = math.inf
    min_headroom_full_span = math.inf
    center_vault_y = math.inf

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

                # Triangle-accurate clearance checks (glTF Y = height, X = across road)
                min_abs_x_road = min(min_abs_x_road, _tri_min_abs_x_in_y_band(p0, p1, p2, 0.0, 5.85))
                min_abs_x_shaft = min(min_abs_x_shaft, _tri_min_abs_x_in_y_band(p0, p1, p2, 0.65, 5.60))
                min_headroom_req_span = min(
                    min_headroom_req_span, _tri_min_y_in_x_band(p0, p1, p2, REQ_CLEAR_WIDTH_M * 0.5)
                )
                min_headroom_full_span = min(
                    min_headroom_full_span, _tri_min_y_in_x_band(p0, p1, p2, PIER_INNER_PLINTH_X - 0.01)
                )
                center_vault_y = min(center_vault_y, _tri_min_y_in_x_band(p0, p1, p2, 1.10))

            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
                max_r_xz = max(max_r_xz, math.hypot(p[0], p[2]))
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    clear_width_m = 2.0 * min_abs_x_road
    shaft_clear_width_m = 2.0 * min_abs_x_shaft

    assert normal_mismatches == 0, f"normal mismatches: {normal_mismatches}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f}"
    assert 2000 <= total_tris <= 8000, f"triangle budget violated: {total_tris} not in [2000, 8000]"
    assert clear_width_m >= REQ_CLEAR_WIDTH_M, f"clear width {clear_width_m:.3f} m < {REQ_CLEAR_WIDTH_M} m"
    assert min_headroom_req_span >= REQ_HEADROOM_M, (
        f"headroom across 6.4 m span {min_headroom_req_span:.3f} m < {REQ_HEADROOM_M} m"
    )
    assert min_headroom_full_span >= REQ_HEADROOM_M, (
        f"headroom across full span {min_headroom_full_span:.3f} m < {REQ_HEADROOM_M} m"
    )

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
        "clear_width_m": clear_width_m,
        "shaft_clear_width_m": shaft_clear_width_m,
        "min_headroom_req_span_m": min_headroom_req_span,
        "min_headroom_full_span_m": min_headroom_full_span,
        "center_vault_m": center_vault_y,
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
# Pass 2 4-Panel Verification Preview (1280x800: Front, Vault Detail, Rear, Slope)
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
    cam.data.clip_end = 250.0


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

    out_img = bpy.data.images.new("_arch_final_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def render_final_preview(obj: bpy.types.Object) -> str:
    """4-panel Cycles verification sheet (24 samples, 640x400 x 4 -> 1280x800):
    1) Top-Left:     Front-Left 3/4 (+Y ceremonial approach with 6.4 m charcoal road ribbon)
    2) Top-Right:    Rider's-eye / Hero detail (corbelled Maya vault, step-fret frieze, dentils, roofcomb)
    3) Bottom-Left:  Rear-Right 3/4 (-Y rear elevation, blind niches, full 360-deg craft)
    4) Bottom-Right: Downhill slope grounding check (laterite slope plunging along +Y showing
                     buried -2.0 m pier plinths, corner buttresses & continuous sub-stairs!)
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

    world = scene.world or bpy.data.worlds.new("JungleArchWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0xB4DCCB)  # Jungle sky horizon
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x2B748C)  # Jungle sky zenith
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
    fill_d.color = (0.70, 0.88, 0.86)  # Cool humid teal shadow fill (#254A54 family)
    fill_o = bpy.data.objects.new("JungleFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = Vector((0.55, 0.50, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()

    # Flat forest floor loam plane at Z = 0.00 m
    bpy.ops.mesh.primitive_plane_add(size=100.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_ground"
    ground.data.materials.append(_make_flat_mat("_JungleLoam", hex_lin_rgba(0x2F5934)))

    # 6.40 m wide matte charcoal reference road ribbon along Blender Y
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.015))
    road = bpy.context.active_object
    road.name = "_preview_road"
    road.scale = (6.40, 80.0, 1.0)
    road.data.materials.append(_make_flat_mat("_CharcoalRoad", hex_lin_rgba(0x3A414A)))

    # Downhill tropical laterite slope pitched downhill along +Y (pier sub-stairs plunging downhill!)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    slope_slab = bpy.context.active_object
    slope_slab.name = "_preview_downhill_slope"
    ang_s = math.radians(-22.0)
    slab_thick = 12.0
    slope_slab.scale = (56.0, 56.0, slab_thick)
    slope_slab.rotation_euler = (ang_s, 0.0, 0.0)
    ny = math.sin(ang_s)
    nz = math.cos(ang_s)
    slope_slab.location = (
        0.0,
        1.2 - ny * slab_thick * 0.5,
        -0.62 - nz * slab_thick * 0.5,
    )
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
        # Panel 0 (Top-Left): Front-Left 3/4 (+Y ceremonial approach with 6.4 m road)
        ((-12.5, +22.5, 6.0), (0.0, 0.0, 5.6), 31.0, False),
        # Panel 1 (Top-Right): Rider's-eye / Hero Close-up on corbelled vault, frieze, dentils, roofcomb
        ((+5.2, +13.5, 5.4), (0.0, 0.0, 8.2), 34.0, False),
        # Panel 2 (Bottom-Left): Rear-Right 3/4 (-Y rear elevation)
        ((+13.0, -22.0, 6.4), (0.0, 0.0, 5.6), 31.0, False),
        # Panel 3 (Bottom-Right): Downhill slope grounding check (+Y pier sub-stairs & buried plinths!)
        ((+14.8, +21.0, 3.6), (0.0, 1.2, 4.2), 30.0, True),
    ]

    for idx, (loc, tgt, lens, is_slope) in enumerate(views):
        ground.hide_render = is_slope
        road.hide_render = is_slope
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
    for o in (ground, road, slope_slab, cam_o, sun_o, fill_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    stone_path = os.path.join(TEX_DIR, STONE_TEX_NAME)
    moss_path = os.path.join(TEX_DIR, MOSS_TEX_NAME)
    mats = make_materials(stone_path, moss_path)
    obj = build_arch(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print(f"=== {ASSET_ID} Pass 2 High-Detail Summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Preview:         {preview_path}")
    print(f"Textures ({len(stats['textures'])}):    {', '.join(stats['textures'])} (read-only)")
    print(f"Orientation:     Road runs along Blender Y / glTF Z; piers at +-X; front stairs face +Y / glTF -Z")
    print(f"AABB min (glTF): X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m")
    print(f"AABB max (glTF): X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m")
    print(f"Size (glTF):     W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried depth:    glTF Y = {mn[1]:.3f} m (plinths + corner buttresses + pier sub-stairs to -2.00 m)")
    print(f"Footprint rad:   {stats['footprint_radius']:.3f} m")
    print(f"Clear width:     {stats['clear_width_m']:.3f} m at plinth/road (shafts: {stats['shaft_clear_width_m']:.3f} m; spec >= {REQ_CLEAR_WIDTH_M} m)")
    print(f"Headroom:        {stats['min_headroom_req_span_m']:.3f} m across 6.4 m span; {stats['min_headroom_full_span_m']:.3f} m across full opening; {stats['center_vault_m']:.3f} m vault apex (spec >= {REQ_HEADROOM_M} m)")
    print(f"Triangles:       {stats['tris']} (target 2,000-8,000)")
    print(f"Closed shells:   {stats['closed_shells']} (inverted={stats['inverted_shells']}, mismatches={stats['normal_mismatches']})")
    print(f"Materials:       {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"COLOR_0 lin:     [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}] (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
