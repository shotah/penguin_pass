# SPDX-License-Identifier: CC0-1.0
"""Tropical Carved-Limestone & Bamboo-Thatch Start/Finish Gateway (`pp_start_arch_jungle`).

Hero start/finish arch for Welcome to the Jungle (`docs/art-direction.md`,
`docs/courses/jungle-kit.md`, `docs/blender-assets.md`).

Reuses existing shared textures strictly READ-ONLY (never overwrites):
- `godot/assets/penguin-pass/textures/stone_ruin_carved.png`
- `godot/assets/penguin-pass/textures/wood_bamboo_timber.png`
- `godot/assets/penguin-pass/textures/plaster_woven_cane.png`
- `godot/assets/penguin-pass/textures/roof_palm_thatch.png`
- `godot/assets/penguin-pass/textures/jungle_foliage.png`
- `godot/assets/penguin-pass/textures/undergrowth_matte.png`

Geometry contract (Blender Z-up -> glTF Y-up via `export_yup=True`):
- Spans road along X; road runs along Blender Y (glTF -Z/+Z). Dual-sided
  architecture so forward and reverse approaches both face a hero facade.
- Twin stepped mossy carved-limestone foundation piers at X = +-4.40 m,
  buried solidly to Z = -2.00 m with closed bottom caps
  (`origin_at_base: false`, `lift_m: 0.0`).
- Clear horizontal opening between inner pier faces >= 7.20 m.
- Clear vertical headroom over road >= 5.80 m; total peak height ~8.8–9.5 m.
- Welded smooth shading + 44 deg EDGE_SPLIT, 3,000–6,500 tris, linear
  COLOR_0 >= 0.27, zero COLOR_1, 0 inverted/open shells, OPAQUE matte PBR.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_start_arch_jungle.py"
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
STATS_PATH = os.path.join(ROOT, "target", "pp_start_arch_jungle_stats.json")

ASSET_ID = "pp_start_arch_jungle"
SHARP_ANGLE_DEG = 44.0

# Shared read-only textures
TEX_STONE = "stone_ruin_carved.png"
TEX_BAMBOO = "wood_bamboo_timber.png"
TEX_CANE = "plaster_woven_cane.png"
TEX_THATCH = "roof_palm_thatch.png"
TEX_MOSS = "jungle_foliage.png"
TEX_BLOOM = "undergrowth_matte.png"

ALLOWED_TEXTURES = (
    TEX_STONE,
    TEX_BAMBOO,
    TEX_CANE,
    TEX_THATCH,
    TEX_MOSS,
    TEX_BLOOM,
)

# Architectural constants (Blender Z-up, 1 unit = 1 m)
PIER_X = 4.40
FOOT_Z0 = -2.00
PIER_CAP_Z = 1.46
PEDESTAL_Z = 1.62
POST_Y = 0.30
LINTEL_Z = 6.16
LINTEL_R = 0.145
UPPER_BEAM_Z = 6.96
TRANSOM_Z0 = 6.26
TRANSOM_Z1 = 6.88
MEDALLION_Z = 7.56
MEDALLION_Y = 1.56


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
    """Safe sRGB vertex colour >= 0.64 -> linear COLOR_0 >= 0.36 (>= 0.27 floor)."""
    v = max(0.64, min(0.99, v))
    return (
        clamp01(v - cool * 0.032 + warm * 0.024),
        clamp01(v - cool * 0.008 + warm * 0.010),
        clamp01(v + cool * 0.026 - warm * 0.022),
        1.0,
    )


# Materials matching pp_jungle_ruin_wall & pp_jungle_palapa palettes
MATERIAL_DEFS: list[tuple[str, str, tuple[float, float, float, float] | None]] = [
    ("RuinStone", TEX_STONE, None),
    ("RuinStoneSun", TEX_STONE, hex_lin_rgba(0xF5EFE0)),
    ("RuinStoneDeep", TEX_STONE, hex_lin_rgba(0xC8C0AA)),
    ("RuinSanctum", TEX_STONE, hex_lin_rgba(0x635E52)),
    ("Jungle_BambooTimber", TEX_BAMBOO, None),
    ("Jungle_TimberDark", TEX_BAMBOO, hex_lin_rgba(0xC0A990)),
    ("Jungle_Lashing", TEX_BAMBOO, hex_lin_rgba(0xB29B80)),
    ("Jungle_WovenCane", TEX_CANE, None),
    ("Jungle_PalmThatch", TEX_THATCH, None),
    ("Jungle_ThatchWarm", TEX_THATCH, hex_lin_rgba(0xF2E5C8)),
    ("RuinMoss", TEX_MOSS, hex_lin_rgba(0xB8CC8A)),
    ("RuinBloomTerracotta", TEX_BLOOM, (0.9350, 0.3810, 0.1070, 1.0)),
]

MAT_STONE = 0
MAT_STONE_SUN = 1
MAT_STONE_DEEP = 2
MAT_SANCTUM = 3
MAT_BAMBOO = 4
MAT_TIMBER_DARK = 5
MAT_LASHING = 6
MAT_CANE = 7
MAT_THATCH = 8
MAT_THATCH_WARM = 9
MAT_MOSS = 10
MAT_BLOOM = 11


def make_materials() -> list[bpy.types.Material]:
    imgs = {}
    for fname in ALLOWED_TEXTURES:
        fpath = os.path.join(TEX_DIR, fname)
        assert os.path.isfile(fpath), f"Missing read-only shared texture: {fpath}"
        im = bpy.data.images.load(fpath, check_existing=True)
        im.name = fname
        im.colorspace_settings.name = "sRGB"
        imgs[fname] = im

    mats: list[bpy.types.Material] = []
    for mname, tname, tint_lin in MATERIAL_DEFS:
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

        if tint_lin is not None:
            mix_t = nt.nodes.new("ShaderNodeMix")
            mix_t.data_type = "RGBA"
            mix_t.blend_type = "MULTIPLY"
            mix_t.inputs["Factor"].default_value = 1.0
            mix_t.inputs["B"].default_value = tint_lin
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
# Watertight outward-wound BMesh primitives
# ---------------------------------------------------------------------------


def _ensure_outward(faces: list[bmesh.types.BMFace]) -> None:
    vol6 = 0.0
    for f in faces:
        vs = f.verts
        if len(vs) < 3:
            continue
        p0 = vs[0].co
        for k in range(1, len(vs) - 1):
            vol6 += p0.dot(vs[k].co.cross(vs[k + 1].co))
    if vol6 < 0.0:
        for f in faces:
            f.normal_flip()
    for f in faces:
        f.normal_update()


def _paint_box_uv(
    faces: list[bmesh.types.BMFace],
    uv_layer,
    col_layer,
    mat_idx: int,
    uv_scale: float = 0.42,
    v_lo: float = 0.76,
    v_hi: float = 0.96,
    z_lo: float = 0.0,
    z_hi: float = 8.8,
    cool: float = 0.0,
    warm: float = 0.0,
) -> None:
    _ensure_outward(faces)
    span = max(0.25, z_hi - z_lo)
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for lp in f.loops:
            p = lp.vert.co
            if az >= ax and az >= ay:
                u, v = p.x * uv_scale, p.y * uv_scale
            elif ax >= ay:
                u, v = p.y * uv_scale, p.z * uv_scale
            else:
                u, v = p.x * uv_scale, p.z * uv_scale
            lp[uv_layer].uv = (u, v)
            t = clamp01((p.z - z_lo) / span)
            val = v_lo + (v_hi - v_lo) * t
            if n.z < -0.35:
                val = max(0.66, val - 0.08)
            elif n.z > 0.45:
                val = min(0.99, val + 0.04)
            lp[col_layer] = ao_col(val, cool=cool, warm=warm)


def _loft_rings(
    bm: bmesh.types.BMesh,
    rings: list[list[Vector]],
    cap_bottom: bool = True,
    cap_top: bool = True,
) -> list[bmesh.types.BMFace]:
    vrings = [[bm.verts.new(p) for p in ring] for ring in rings]
    faces: list[bmesh.types.BMFace] = []
    n = len(vrings[0])
    for ri in range(len(vrings) - 1):
        r0, r1 = vrings[ri], vrings[ri + 1]
        for i in range(n):
            j = (i + 1) % n
            faces.append(bm.faces.new((r0[i], r0[j], r1[j], r1[i])))
    if cap_bottom:
        faces.append(bm.faces.new(list(reversed(vrings[0]))))
    if cap_top:
        faces.append(bm.faces.new(list(vrings[-1])))
    return faces


def _rect_ring(cx: float, cy: float, z: float, hx: float, hy: float, ch: float = 0.0) -> list[Vector]:
    if ch <= 1e-4:
        return [
            Vector((cx - hx, cy - hy, z)),
            Vector((cx + hx, cy - hy, z)),
            Vector((cx + hx, cy + hy, z)),
            Vector((cx - hx, cy + hy, z)),
        ]
    c = min(ch, hx * 0.45, hy * 0.45)
    return [
        Vector((cx - hx + c, cy - hy, z)),
        Vector((cx + hx - c, cy - hy, z)),
        Vector((cx + hx, cy - hy + c, z)),
        Vector((cx + hx, cy + hy - c, z)),
        Vector((cx + hx - c, cy + hy, z)),
        Vector((cx - hx + c, cy + hy, z)),
        Vector((cx - hx, cy + hy - c, z)),
        Vector((cx - hx, cy - hy + c, z)),
    ]


def add_prism(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    cy: float,
    levels: list[tuple[float, float, float]],
    mat_idx: int,
    ch: float = 0.03,
    uv_scale: float = 0.40,
    v_lo: float = 0.74,
    v_hi: float = 0.95,
    warm: float = 0.0,
) -> None:
    rings = [_rect_ring(cx, cy, z, hx, hy, ch) for z, hx, hy in levels]
    faces = _loft_rings(bm, rings, cap_bottom=True, cap_top=True)
    _paint_box_uv(
        faces, uv, col, mat_idx, uv_scale=uv_scale, v_lo=v_lo, v_hi=v_hi,
        z_lo=levels[0][0], z_hi=levels[-1][0], warm=warm,
    )


def add_box(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    cy: float,
    cz: float,
    hx: float,
    hy: float,
    hz: float,
    mat_idx: int,
    ch: float = 0.0,
    uv_scale: float = 0.45,
    v_lo: float = 0.76,
    v_hi: float = 0.95,
    warm: float = 0.0,
) -> None:
    add_prism(
        bm, uv, col, cx, cy,
        [(cz - hz, hx, hy), (cz + hz, hx, hy)],
        mat_idx, ch=ch, uv_scale=uv_scale, v_lo=v_lo, v_hi=v_hi, warm=warm,
    )


def add_tube(
    bm: bmesh.types.BMesh,
    uv,
    col,
    p0: Vector,
    p1: Vector,
    r0: float,
    r1: float,
    segs: int,
    mat_idx: int,
    node_fracs: tuple[float, ...] = (),
    uv_u: float = 1.0,
    uv_v: float = 0.45,
    v_lo: float = 0.74,
    v_hi: float = 0.95,
    warm: float = 0.15,
) -> None:
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    z_dir = axis / length
    ref = Vector((0.0, 0.0, 1.0)) if abs(z_dir.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    x_dir = ref.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()

    stops: list[tuple[float, float]] = [(0.0, r0)]
    for nf in sorted(node_fracs):
        if 0.04 < nf < 0.96:
            rm = r0 + (r1 - r0) * nf
            stops.append((max(0.02, nf - 0.018), rm))
            stops.append((nf, rm * 1.13))
            stops.append((min(0.98, nf + 0.018), rm))
    stops.append((1.0, r1))

    vrings = []
    for frac, rad in stops:
        c = p0 + axis * frac
        ring = []
        for s in range(segs):
            ang = 2.0 * math.pi * s / segs
            pt = c + (x_dir * math.cos(ang) + y_dir * math.sin(ang)) * rad
            ring.append(bm.verts.new(pt))
        vrings.append((frac, ring))

    faces: list[bmesh.types.BMFace] = []
    for ri in range(len(vrings) - 1):
        f0, r_a = vrings[ri]
        f1, r_b = vrings[ri + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            face = bm.faces.new((r_a[s], r_a[sn], r_b[sn], r_b[s]))
            faces.append(face)
    faces.append(bm.faces.new(list(reversed(vrings[0][1]))))
    faces.append(bm.faces.new(list(vrings[-1][1])))

    _ensure_outward(faces)
    side_count = (len(vrings) - 1) * segs
    for fi, f in enumerate(faces):
        f.material_index = mat_idx
        f.smooth = True
        is_cap = fi >= side_count
        if not is_cap:
            ri = fi // segs
            s = fi % segs
            f0 = vrings[ri][0]
            f1 = vrings[ri + 1][0]
            u0 = (s / segs) * uv_u
            u1 = ((s + 1) / segs) * uv_u
            v0 = f0 * length * uv_v
            v1 = f1 * length * uv_v
            uvs = ((u0, v0), (u1, v0), (u1, v1), (u0, v1))
            for lp, uv_val in zip(f.loops, uvs):
                lp[uv].uv = uv_val
                t = clamp01((lp.vert.co.z - 1.2) / 7.8)
                val = v_lo + (v_hi - v_lo) * t
                lp[col] = ao_col(val, warm=warm)
        else:
            for lp in f.loops:
                d = lp.vert.co - (p0 if fi == side_count else p1)
                lp[uv].uv = (d.dot(x_dir) * 1.4, d.dot(y_dir) * 1.4)
                lp[col] = ao_col(0.76, warm=warm)


# ---------------------------------------------------------------------------
# Geometry Builders
# ---------------------------------------------------------------------------


def _roof_swoop(x: float) -> float:
    ax = abs(x)
    if ax <= 2.4:
        return 0.0
    t = (ax - 2.4) / 3.8
    return 0.30 * (t ** 1.85)


def add_slab_grid(
    bm: bmesh.types.BMesh,
    uv,
    col,
    top_grid: list[list[Vector]],
    bot_grid: list[list[Vector]],
    mat_idx: int,
    uv_u_scale: float = 0.38,
    uv_v_scale: float = 0.48,
    v_lo: float = 0.74,
    v_hi: float = 0.96,
    warm: float = 0.12,
) -> None:
    """Watertight closed roof/canopy slab lofted between top_grid[ni][nj] and bot_grid[ni][nj]."""
    ni = len(top_grid)
    nj = len(top_grid[0])
    vt = [[bm.verts.new(p) for p in row] for row in top_grid]
    vb = [[bm.verts.new(p) for p in row] for row in bot_grid]
    faces: list[bmesh.types.BMFace] = []
    # Top & bottom surfaces
    for i in range(ni - 1):
        for j in range(nj - 1):
            faces.append(bm.faces.new((vt[i][j], vt[i + 1][j], vt[i + 1][j + 1], vt[i][j + 1])))
            faces.append(bm.faces.new((vb[i][j], vb[i][j + 1], vb[i + 1][j + 1], vb[i + 1][j])))
    # Perimeter walls (4 edges)
    for i in range(ni - 1):
        faces.append(bm.faces.new((vb[i][0], vb[i + 1][0], vt[i + 1][0], vt[i][0])))
        faces.append(bm.faces.new((vt[i][nj - 1], vt[i + 1][nj - 1], vb[i + 1][nj - 1], vb[i][nj - 1])))
    for j in range(nj - 1):
        faces.append(bm.faces.new((vt[0][j], vt[0][j + 1], vb[0][j + 1], vb[0][j])))
        faces.append(bm.faces.new((vb[ni - 1][j], vb[ni - 1][j + 1], vt[ni - 1][j + 1], vt[ni - 1][j])))

    _ensure_outward(faces)
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        n = f.normal
        for lp in f.loops:
            p = lp.vert.co
            u = p.x * uv_u_scale
            # V runs upslope so roof_palm_thatch.png scalloped courses align horizontally
            v = (p.z * 0.92 + abs(p.y) * 0.35) * uv_v_scale
            lp[uv].uv = (u, v)
            t = clamp01((p.z - 6.2) / 2.9)
            val = v_lo + (v_hi - v_lo) * t
            if n.z < -0.30:
                val = max(0.68, val - 0.10)
            lp[col] = ao_col(val, warm=warm)


def add_polyline_tube(
    bm: bmesh.types.BMesh,
    uv,
    col,
    pts: list[Vector],
    rads: list[float],
    segs: int,
    mat_idx: int,
    v_lo: float = 0.74,
    v_hi: float = 0.95,
    warm: float = 0.15,
) -> None:
    """Single continuous watertight bent bamboo tube along polyline pts."""
    vrings = []
    cum_len = [0.0]
    for i in range(1, len(pts)):
        cum_len.append(cum_len[-1] + (pts[i] - pts[i - 1]).length)
    for i, (pt, rad) in enumerate(zip(pts, rads)):
        if i == 0:
            t_dir = (pts[1] - pts[0]).normalized()
        elif i == len(pts) - 1:
            t_dir = (pts[-1] - pts[-2]).normalized()
        else:
            t_dir = ((pts[i + 1] - pts[i]).normalized() + (pts[i] - pts[i - 1]).normalized()).normalized()
        ref = Vector((0.0, 0.0, 1.0)) if abs(t_dir.z) < 0.92 else Vector((1.0, 0.0, 0.0))
        x_dir = ref.cross(t_dir).normalized()
        y_dir = t_dir.cross(x_dir).normalized()
        ring = [
            bm.verts.new(pt + (x_dir * math.cos(2.0 * math.pi * s / segs) + y_dir * math.sin(2.0 * math.pi * s / segs)) * rad)
            for s in range(segs)
        ]
        vrings.append(ring)

    faces: list[bmesh.types.BMFace] = []
    for ri in range(len(vrings) - 1):
        r_a, r_b = vrings[ri], vrings[ri + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            faces.append(bm.faces.new((r_a[s], r_a[sn], r_b[sn], r_b[s])))
    faces.append(bm.faces.new(list(reversed(vrings[0]))))
    faces.append(bm.faces.new(list(vrings[-1])))

    _ensure_outward(faces)
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        for lp in f.loops:
            p = lp.vert.co
            lp[uv].uv = (p.x * 0.45, (p.y + p.z) * 0.45)
            t = clamp01((p.z - 6.0) / 3.3)
            lp[col] = ao_col(v_lo + (v_hi - v_lo) * t, warm=warm)


def build_stone_piers(bm: bmesh.types.BMesh, uv, col) -> None:
    """Twin stepped mossy carved-limestone piers buried to Z = -2.00 m."""
    for sx in (-1.0, 1.0):
        px = sx * PIER_X
        # 1) Buried battered limestone foundation plinth (Z = -2.00 .. +0.14)
        add_prism(
            bm, uv, col, px, 0.0,
            [(FOOT_Z0, 0.74, 0.94), (0.14, 0.68, 0.85)],
            MAT_STONE_DEEP, ch=0.04, uv_scale=0.38, v_lo=0.72, v_hi=0.88,
        )
        # 2) Lower battered talud course (Z = 0.11 .. 0.63)
        add_prism(
            bm, uv, col, px, 0.0,
            [(0.11, 0.66, 0.82), (0.63, 0.59, 0.74)],
            MAT_STONE, ch=0.035, uv_scale=0.40, v_lo=0.78, v_hi=0.92,
        )
        # 3) Recessed carved glyph frieze core (Z = 0.61 .. 1.10)
        add_prism(
            bm, uv, col, px, 0.0,
            [(0.61, 0.54, 0.68), (1.10, 0.54, 0.68)],
            MAT_SANCTUM, ch=0.0, uv_scale=0.45, v_lo=0.74, v_hi=0.86,
        )
        # Corner carved pilasters framing the recessed frieze
        for dx in (-0.51, 0.51):
            for dy in (-0.65, 0.65):
                add_box(bm, uv, col, px + dx, dy, 0.85, 0.072, 0.072, 0.235, MAT_STONE_SUN, ch=0.0, v_lo=0.84, v_hi=0.96)
        # Raised Mayan/tropical step-fret carved relief bars on front & back faces
        for sy in (-1.0, 1.0):
            add_box(bm, uv, col, px, sy * 0.695, 0.94, 0.36, 0.034, 0.055, MAT_STONE_SUN, ch=0.0, v_lo=0.86, v_hi=0.97)
            add_box(bm, uv, col, px, sy * 0.695, 0.76, 0.24, 0.034, 0.055, MAT_STONE, ch=0.0, v_lo=0.82, v_hi=0.93)
            for bx in (-0.24, 0.24):
                add_box(bm, uv, col, px + bx, sy * 0.70, 0.85, 0.055, 0.036, 0.14, MAT_STONE_SUN, ch=0.0, v_lo=0.84, v_hi=0.96)
        # Inner & outer side carved band reliefs
        for side in (-1.0, 1.0):
            add_box(bm, uv, col, px + side * 0.555, 0.0, 0.85, 0.03, 0.44, 0.085, MAT_STONE_SUN, ch=0.0, v_lo=0.84, v_hi=0.95)
        # 4) Projecting beveled water-table cornice & stepped capstone (Z = 1.07 .. 1.46)
        add_prism(
            bm, uv, col, px, 0.0,
            [(1.07, 0.57, 0.71), (1.20, 0.66, 0.81), (1.36, 0.66, 0.81), (PIER_CAP_Z, 0.58, 0.72)],
            MAT_STONE_SUN, ch=0.035, uv_scale=0.40, v_lo=0.84, v_hi=0.98,
        )
        # 5) Upper carved column pedestal seat (Z = 1.44 .. 1.62)
        add_prism(
            bm, uv, col, px, 0.0,
            [(1.44, 0.49, 0.60), (PEDESTAL_Z, 0.45, 0.56)],
            MAT_STONE, ch=0.025, uv_scale=0.44, v_lo=0.82, v_hi=0.95,
        )


def build_bamboo_structure(bm: bmesh.types.BMesh, uv, col) -> None:
    """Lashed dark-bamboo portal columns, raking buttresses, lintels, knee braces, woven transom."""
    for sx in (-1.0, 1.0):
        px = sx * PIER_X
        for sy in (-1.0, 1.0):
            py = sy * POST_Y
            # Main bamboo column with raised node rings
            add_tube(
                bm, uv, col,
                Vector((px, py, 1.54)), Vector((px, py, 6.96)),
                0.155, 0.145, 8, MAT_TIMBER_DARK,
                node_fracs=(0.35, 0.70),
            )
            # Thick rattan lashing collars at base, brace joint, and main lintel
            for lz in (1.72, 4.94, LINTEL_Z):
                add_tube(
                    bm, uv, col,
                    Vector((px, py, lz - 0.09)), Vector((px, py, lz + 0.09)),
                    0.184, 0.184, 8, MAT_LASHING, v_lo=0.78, v_hi=0.92,
                )
            # Outer raking bamboo buttress strut for flared tropical silhouette
            p_bot = Vector((px + sx * 0.46, py, 1.42))
            p_top = Vector((px + sx * 0.12, py, 6.14))
            add_tube(bm, uv, col, p_bot, p_top, 0.105, 0.095, 6, MAT_BAMBOO)
            # Horizontal bamboo cross-ties between main column and outer strut
            for tz in (2.85, 4.45):
                frac = (tz - 1.42) / (6.14 - 1.42)
                xo = px + sx * (0.46 + (0.12 - 0.46) * frac)
                add_tube(bm, uv, col, Vector((px, py, tz)), Vector((xo + sx * 0.06, py, tz)), 0.065, 0.065, 6, MAT_LASHING)
            # Angled knee brace (keeps |X| <= 3.30 m cleanly >= 6.00 m!)
            b0 = Vector((px - sx * 0.04, py, 4.94))
            b1 = Vector((px - sx * 1.06, py, LINTEL_Z - 0.04))
            add_tube(bm, uv, col, b0, b1, 0.112, 0.105, 6, MAT_BAMBOO)
            add_tube(bm, uv, col, b1 + Vector((sx * 0.08, 0.0, -0.08)), b1 + Vector((-sx * 0.06, 0.0, 0.06)), 0.135, 0.135, 6, MAT_LASHING)

        # Front-to-back tie-bars uniting the twin columns on each pier
        for tz in (3.15, 4.82, 6.16):
            add_tube(bm, uv, col, Vector((px, -0.44, tz)), Vector((px, 0.44, tz)), 0.085, 0.085, 6, MAT_BAMBOO)

    # Main lower & upper spanning twin bamboo lintel beams (protruding past piers!)
    for sy in (-1.0, 1.0):
        py = sy * POST_Y
        add_tube(
            bm, uv, col,
            Vector((-5.36, py, LINTEL_Z)), Vector((5.36, py, LINTEL_Z)),
            LINTEL_R, LINTEL_R, 8, MAT_TIMBER_DARK,
            node_fracs=(0.33, 0.67),
        )
        add_tube(
            bm, uv, col,
            Vector((-5.14, py, UPPER_BEAM_Z)), Vector((5.14, py, UPPER_BEAM_Z)),
            0.125, 0.125, 8, MAT_BAMBOO,
        )

    # Woven-cane tropical transom frieze between lower & upper lintels
    add_box(
        bm, uv, col, 0.0, 0.0, 0.5 * (TRANSOM_Z0 + TRANSOM_Z1),
        4.30, 0.21, 0.5 * (TRANSOM_Z1 - TRANSOM_Z0),
        MAT_CANE, ch=0.0, uv_scale=0.65, v_lo=0.80, v_hi=0.95, warm=0.15,
    )
    for x_pos in (-3.25, -1.65, 1.65, 3.25):
        for sy in (-1.0, 1.0):
            add_tube(
                bm, uv, col,
                Vector((x_pos, sy * 0.24, TRANSOM_Z0 - 0.04)),
                Vector((x_pos, sy * 0.24, TRANSOM_Z1 + 0.04)),
                0.068, 0.068, 6, MAT_TIMBER_DARK,
            )


def build_thatch_canopy(bm: bmesh.types.BMesh, uv, col) -> None:
    """Double-pitched cantilevered palm-thatch roof canopy + central crest hood + bamboo rafters."""
    xs = [-5.88, -4.20, -2.10, 0.0, 2.10, 4.20, 5.88]

    # 1) Lower cantilevered palm-thatch skirt eaves (left & right wings, cleanly open for central portico!)
    for xs_wing in ([-5.88, -4.40, -2.90, -1.45], [1.45, 2.90, 4.40, 5.88]):
        for sy in (-1.0, 1.0):
            top_g, bot_g = [], []
            for x in xs_wing:
                sw = _roof_swoop(x)
                top_g.append([
                    Vector((x, sy * 1.00, 7.22 + sw)),
                    Vector((x * 1.005, sy * 1.44, 6.86 + sw)),
                    Vector((x * 1.01, sy * 1.88, 6.52 + sw)),
                ])
                bot_g.append([
                    Vector((x, sy * 1.00, 6.98 + sw)),
                    Vector((x * 1.005, sy * 1.44, 6.62 + sw)),
                    Vector((x * 1.01, sy * 1.88, 6.32 + sw)),
                ])
            add_slab_grid(bm, uv, col, top_g, bot_g, MAT_THATCH, v_lo=0.74, v_hi=0.94)

    # 2) Upper steeper palm-thatch crown canopy — ONE continuous watertight double-pitched slab!
    top_g, bot_g = [], []
    for x in xs:
        sw = _roof_swoop(x)
        xr, xm, xe = x * 1.06, x * 1.03, x * 1.01
        top_g.append([
            Vector((xe, -1.22, 7.36 + sw)),
            Vector((xm, -0.62, 8.04 + sw)),
            Vector((xr, 0.00, 8.76 + sw)),
            Vector((xm, +0.62, 8.04 + sw)),
            Vector((xe, +1.22, 7.36 + sw)),
        ])
        bot_g.append([
            Vector((xe, -1.22, 7.12 + sw)),
            Vector((xm, -0.62, 7.76 + sw)),
            Vector((xr, 0.00, 8.44 + sw)),
            Vector((xm, +0.62, 7.76 + sw)),
            Vector((xe, +1.22, 7.12 + sw)),
        ])
    add_slab_grid(bm, uv, col, top_g, bot_g, MAT_THATCH_WARM, v_lo=0.78, v_hi=0.98)

    # 3) Central cross-gabled palm-thatch crest brow — ONE continuous watertight slab!
    ys_c = [-1.96, -1.00, 0.0, 1.00, 1.96]
    top_c, bot_c = [], []
    for y in ys_c:
        flare = 0.14 * (abs(y) / 1.96) ** 1.7
        top_c.append([
            Vector((-1.76, y * 0.97, 7.34 + flare * 0.3)),
            Vector((-0.88, y * 0.99, 8.12 + flare * 0.6)),
            Vector((0.00, y, 8.98 + flare)),
            Vector((+0.88, y * 0.99, 8.12 + flare * 0.6)),
            Vector((+1.76, y * 0.97, 7.34 + flare * 0.3)),
        ])
        bot_c.append([
            Vector((-1.76, y * 0.97, 7.12 + flare * 0.3)),
            Vector((-0.88, y * 0.99, 7.86 + flare * 0.6)),
            Vector((0.00, y, 8.68 + flare)),
            Vector((+0.88, y * 0.99, 7.86 + flare * 0.6)),
            Vector((+1.76, y * 0.97, 7.12 + flare * 0.3)),
        ])
    add_slab_grid(bm, uv, col, top_c, bot_c, MAT_THATCH, v_lo=0.76, v_hi=0.97)

    # 4) Continuous lashed bamboo ridge pole with tapered upturned gable finials
    ridge_pts = [Vector((-6.56, 0.0, 9.22))]
    ridge_rads = [0.055]
    for x in xs:
        ridge_pts.append(Vector((x * 1.06, 0.0, 8.78 + _roof_swoop(x))))
        ridge_rads.append(0.13)
    ridge_pts.append(Vector((+6.56, 0.0, 9.22)))
    ridge_rads.append(0.055)
    add_polyline_tube(bm, uv, col, ridge_pts, ridge_rads, 8, MAT_TIMBER_DARK)

    # Cross-gable ridge pole & carved central finial (peak ~9.26 m)
    add_tube(bm, uv, col, Vector((0.0, -2.14, 9.10)), Vector((0.0, 2.14, 9.10)), 0.115, 0.115, 8, MAT_TIMBER_DARK)
    add_tube(bm, uv, col, Vector((0.0, 0.0, 8.95)), Vector((0.0, 0.0, 9.26)), 0.11, 0.04, 6, MAT_STONE_SUN)

    # 5) Exposed underside bamboo rafters & longitudinal purlins
    for rx in (-4.40, -2.20, 0.0, 2.20, 4.40):
        sw = _roof_swoop(rx)
        for sy in (-1.0, 1.0):
            add_tube(
                bm, uv, col,
                Vector((rx, sy * 0.04, 8.38 + sw)),
                Vector((rx, sy * 1.84, 6.36 + sw)),
                0.068, 0.058, 6, MAT_BAMBOO,
            )
    for sy in (-1.0, 1.0):
        for py, pz in ((0.88, 7.36), (1.58, 6.56)):
            add_tube(bm, uv, col, Vector((-5.60, sy * py, pz)), Vector((5.60, sy * py, pz)), 0.072, 0.072, 6, MAT_TIMBER_DARK)


def add_annular_ring_y(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    y0: float,
    y1: float,
    cz: float,
    r_in: float,
    r_out: float,
    segs: int,
    mat_idx: int,
) -> None:
    """Single continuous watertight circular bezel ring facing +/-Y."""
    in0, out0, in1, out1 = [], [], [], []
    for s in range(segs):
        ang = 2.0 * math.pi * s / segs
        ca, sa = math.cos(ang), math.sin(ang)
        in0.append(bm.verts.new(Vector((cx + ca * r_in, y0, cz + sa * r_in))))
        out0.append(bm.verts.new(Vector((cx + ca * r_out, y0, cz + sa * r_out))))
        in1.append(bm.verts.new(Vector((cx + ca * r_in, y1, cz + sa * r_in))))
        out1.append(bm.verts.new(Vector((cx + ca * r_out, y1, cz + sa * r_out))))
    faces: list[bmesh.types.BMFace] = []
    for s in range(segs):
        sn = (s + 1) % segs
        faces.append(bm.faces.new((out0[s], out0[sn], out1[sn], out1[s])))
        faces.append(bm.faces.new((in0[sn], in0[s], in1[s], in1[sn])))
        faces.append(bm.faces.new((out0[sn], out0[s], in0[s], in0[sn])))
        faces.append(bm.faces.new((out1[s], out1[sn], in1[sn], in1[s])))
    _paint_box_uv(faces, uv, col, mat_idx, uv_scale=0.55, v_lo=0.86, v_hi=0.98, z_lo=cz - r_out, z_hi=cz + r_out)


def build_sun_karst_medallions(bm: bmesh.types.BMesh, uv, col) -> None:
    """Dual-sided carved tropical stone/terracotta sun-and-karst crest medallion (zero alpine peaks!)."""
    # Cantilevered bamboo portico tie-beams supporting the front & rear central gable pediments
    for sx in (-1.0, 1.0):
        add_tube(bm, uv, col, Vector((sx * 1.48, -1.66, 6.96)), Vector((sx * 1.48, +1.66, 6.96)), 0.095, 0.095, 6, MAT_TIMBER_DARK)

    for sy in (-1.0, 1.0):
        fy = sy * MEDALLION_Y
        # Gable pediment woven-cane backing wall framed cleanly inside central thatch brow
        add_prism(
            bm, uv, col, 0.0, sy * 1.38,
            [(6.94, 1.52, 0.14), (7.86, 0.88, 0.14), (8.68, 0.14, 0.14)],
            MAT_CANE, ch=0.0, uv_scale=0.60, v_lo=0.78, v_hi=0.92,
        )
        # Horizontal bamboo sill beam along pediment base
        add_tube(bm, uv, col, Vector((-1.62, sy * 1.50, 6.94)), Vector((+1.62, sy * 1.50, 6.94)), 0.088, 0.088, 6, MAT_BAMBOO)
        # 1) Dark recessed limestone circular backing disc
        add_tube(
            bm, uv, col,
            Vector((0.0, fy - sy * 0.08, MEDALLION_Z)),
            Vector((0.0, fy + sy * 0.02, MEDALLION_Z)),
            0.62, 0.62, 12, MAT_SANCTUM, v_lo=0.72, v_hi=0.84, warm=0.0,
        )
        # 2) Single continuous carved sunlit-limestone circular bezel ring
        y_a, y_b = sorted((fy - sy * 0.05, fy + sy * 0.08))
        add_annular_ring_y(bm, uv, col, 0.0, y_a, y_b, MEDALLION_Z, 0.58, 0.74, 12, MAT_STONE_SUN)

        # 3) 12 stepped carved Mayan sun-ray teeth around the outer bezel
        for k in range(12):
            ang = 2.0 * math.pi * k / 12.0
            ca, sa = math.cos(ang), math.sin(ang)
            p0 = Vector((ca * 0.71, fy + sy * 0.02, MEDALLION_Z + sa * 0.71))
            p1 = Vector((ca * 0.86, fy + sy * 0.02, MEDALLION_Z + sa * 0.86))
            add_tube(bm, uv, col, p0, p1, 0.064, 0.034, 4, MAT_STONE_SUN, v_lo=0.86, v_hi=0.98)

        # 4) Raised terracotta tropical sun disc + 5 radiating upper rays
        sun_z = MEDALLION_Z + 0.19
        add_tube(
            bm, uv, col,
            Vector((0.0, fy, sun_z)),
            Vector((0.0, fy + sy * 0.09, sun_z)),
            0.22, 0.20, 10, MAT_BLOOM, v_lo=0.88, v_hi=0.98, warm=0.10,
        )
        for rk in (-2, -1, 0, 1, 2):
            ang = math.pi * 0.5 + rk * 0.44
            p0 = Vector((math.cos(ang) * 0.24, fy + sy * 0.045, sun_z + math.sin(ang) * 0.24))
            p1 = Vector((math.cos(ang) * 0.41, fy + sy * 0.045, sun_z + math.sin(ang) * 0.41))
            add_tube(bm, uv, col, p0, p1, 0.042, 0.020, 4, MAT_BLOOM, v_lo=0.88, v_hi=0.98)

        # 5) Rounded jungle limestone karst dome mounds (smooth rounded domes, ZERO alpine peaks!)
        for kx, kr, kh, km in (
            (-0.25, 0.15, 0.28, MAT_MOSS),
            (0.00, 0.18, 0.35, MAT_STONE_SUN),
            (0.26, 0.14, 0.26, MAT_MOSS),
        ):
            base_z = MEDALLION_Z - 0.32
            add_tube(
                bm, uv, col,
                Vector((kx, fy + sy * 0.05, base_z)),
                Vector((kx, fy + sy * 0.05, base_z + kh)),
                kr, kr * 0.66, 8, km, v_lo=0.82, v_hi=0.96,
            )
        # Carved tropical river wave bar beneath the karst domes
        add_box(bm, uv, col, 0.0, fy + sy * 0.055, MEDALLION_Z - 0.38, 0.44, 0.045, 0.058, MAT_STONE_DEEP, ch=0.0, v_lo=0.82, v_hi=0.94)


def add_moss_pillow(
    bm: bmesh.types.BMesh,
    uv,
    col,
    center: Vector,
    rx: float,
    ry: float,
    rz: float,
    mat_idx: int = MAT_MOSS,
) -> None:
    """Watertight organic sculpted mossy cushion pillow."""
    rings = []
    lat_stops = ((-0.60, 0.68), (0.05, 1.00), (0.82, 0.50))
    segs = 6
    for zf, rf in lat_stops:
        ring = []
        for s in range(segs):
            ang = 2.0 * math.pi * s / segs
            wob = 1.0 + 0.09 * math.sin(ang * 3.0 + center.x * 2.1)
            ring.append(Vector((
                center.x + math.cos(ang) * rx * rf * wob,
                center.y + math.sin(ang) * ry * rf * wob,
                center.z + zf * rz,
            )))
        rings.append(ring)
    faces = _loft_rings(bm, rings, cap_bottom=True, cap_top=True)
    _paint_box_uv(faces, uv, col, mat_idx, uv_scale=0.80, v_lo=0.76, v_hi=0.96, z_lo=center.z - rz, z_hi=center.z + rz)


def add_fern_tuft(
    bm: bmesh.types.BMesh,
    uv,
    col,
    origin: Vector,
    scale: float = 1.0,
    yaw_offset: float = 0.0,
    fronds: int = 3,
) -> None:
    """Solid opaque 3D arched fern frond cluster (zero alpha cards!)."""
    for k in range(fronds):
        yaw = yaw_offset + (2.0 * math.pi * k / fronds) + 0.22 * math.sin(k * 2.3)
        fwd = Vector((math.cos(yaw), math.sin(yaw), 0.0))
        side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
        up = Vector((0.0, 0.0, 1.0))
        profile = (
            (0.04, 0.00, 0.052, 0.025),
            (0.34, 0.26, 0.145, 0.028),
            (0.74, 0.26, 0.095, 0.020),
            (1.06, 0.04, 0.018, 0.009),
        )
        rings = []
        for dist, lift, hw, ht in profile:
            c = origin + fwd * (dist * scale) + up * (lift * scale)
            rings.append([
                c - side * (hw * scale),
                c + up * (ht * scale),
                c + side * (hw * scale),
                c - up * (ht * scale),
            ])
        faces = _loft_rings(bm, rings, cap_bottom=True, cap_top=True)
        _paint_box_uv(faces, uv, col, MAT_MOSS, uv_scale=1.1, v_lo=0.78, v_hi=0.98, z_lo=origin.z, z_hi=origin.z + 0.45 * scale)


def add_bloom_rosette(bm: bmesh.types.BMesh, uv, col, origin: Vector, scale: float = 1.0) -> None:
    """Compact solid terracotta bromeliad rosette."""
    add_moss_pillow(bm, uv, col, origin + Vector((0.0, 0.0, 0.05 * scale)), 0.13 * scale, 0.13 * scale, 0.09 * scale, MAT_BLOOM)
    for k in range(4):
        ang = 2.0 * math.pi * k / 4.0 + 0.35
        rdir = Vector((math.cos(ang), math.sin(ang), 0.0))
        p0 = origin + rdir * (0.03 * scale) + Vector((0.0, 0.0, 0.04 * scale))
        p1 = origin + rdir * (0.21 * scale) + Vector((0.0, 0.0, 0.16 * scale))
        add_tube(bm, uv, col, p0, p1, 0.056 * scale, 0.024 * scale, 4, MAT_BLOOM, v_lo=0.86, v_hi=0.99)


def build_moss_and_foliage(bm: bmesh.types.BMesh, uv, col) -> None:
    """Compact mossy cushions, solid 3D corner fern tufts, and terracotta blooms."""
    for sx in (-1.0, 1.0):
        px = sx * PIER_X
        for sy in (-1.0, 1.0):
            # Mossy cushions hugging pier cap corners (strictly |X| >= 3.85 m!)
            add_moss_pillow(bm, uv, col, Vector((px + sx * 0.40, sy * 0.60, PIER_CAP_Z + 0.04)), 0.34, 0.28, 0.11)
            cap_pt = Vector((px + sx * 0.50, sy * 0.64, PIER_CAP_Z + 0.04))
            add_fern_tuft(bm, uv, col, cap_pt, scale=0.72, yaw_offset=(0.4 if sx > 0 else 2.6) * sy, fronds=3)
            add_bloom_rosette(bm, uv, col, Vector((px + sx * 0.42, sy * 0.56, PIER_CAP_Z + 0.07)), scale=1.02)
            # Pier base shoulder moss & fern tuft on outer corners (clear of road!)
            base_pt = Vector((px + sx * 0.66, sy * 0.78, 0.10))
            add_moss_pillow(bm, uv, col, base_pt, 0.38, 0.32, 0.16)
            add_fern_tuft(bm, uv, col, base_pt + Vector((0.0, 0.0, 0.08)), scale=0.88, yaw_offset=0.8 * sx, fronds=3)

    # Restrained moss cushions perched along thatch roof ridge saddles
    for rx in (-3.2, -1.9, 1.9, 3.2):
        add_moss_pillow(bm, uv, col, Vector((rx, 0.0, 8.76 + _roof_swoop(rx))), 0.38, 0.22, 0.09)


def build_arch_object(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    build_stone_piers(bm, uv, col)
    build_bamboo_structure(bm, uv, col)
    build_thatch_canopy(bm, uv, col)
    build_sun_karst_medallions(bm, uv, col)
    build_moss_and_foliage(bm, uv, col)

    bm.normal_update()

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    for m in mats:
        mesh.materials.append(m)
    if "COLOR_0" in mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes["COLOR_0"]
        mesh.color_attributes.render_color_index = list(mesh.color_attributes).index(
            mesh.color_attributes["COLOR_0"]
        )

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    # Welded smooth shading + 44 deg EDGE_SPLIT
    mod = obj.modifiers.new("EdgeSplit44", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(SHARP_ANGLE_DEG)
    mod.use_edge_sharp = True
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


# ---------------------------------------------------------------------------
# glTF Export & Post-Export Verification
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
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_tangents=False,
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

    dedup_images: list[dict] = []
    uri_to_new: dict[str, int] = {}
    old_to_new: dict[int, int] = {}
    for old_i, img in enumerate(doc.get("images", [])):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old_uri).lower()
        chosen = None
        for fname in ALLOWED_TEXTURES:
            if os.path.splitext(fname)[0].lower() in raw:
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

    def_by_name = {name: tint_lin for name, _, tint_lin in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in def_by_name:
            tlin = def_by_name[mname]
            pbr["baseColorFactor"] = list(tlin) if tlin is not None else [1.0, 1.0, 1.0, 1.0]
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
        st = bv.get("byteStride") or 12
        return [struct.unpack_from("<3f", blob, start + i * st) for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5123:
        st = bv.get("byteStride") or 2
        return [struct.unpack_from("<H", blob, start + i * st)[0] for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5125:
        st = bv.get("byteStride") or 4
        return [struct.unpack_from("<I", blob, start + i * st)[0] for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5123:
        comps = 4 if atype == "VEC4" else 3
        st = bv.get("byteStride") or (comps * 2)
        return [
            tuple(v / 65535.0 for v in struct.unpack_from(f"<{comps}H", blob, start + i * st))
            for i in range(acc["count"])
        ]
    if atype in ("VEC3", "VEC4") and ctype == 5126:
        comps = 4 if atype == "VEC4" else 3
        st = bv.get("byteStride") or (comps * 4)
        return [struct.unpack_from(f"<{comps}f", blob, start + i * st) for i in range(acc["count"])]
    raise RuntimeError(f"Unsupported accessor type={atype} componentType={ctype}")


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    allowed_uris = {f"../textures/{t}" for t in ALLOWED_TEXTURES}
    uris = [img.get("uri", "") for img in doc.get("images", [])]
    assert len(uris) == len(set(uris)), f"duplicate image URIs: {uris}"
    for u in uris:
        assert u in allowed_uris, f"unexpected image URI: {u}"
        assert os.path.isfile(os.path.normpath(os.path.join(MODELS_DIR, u))), f"missing tex: {u}"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE" and mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0 and pbr["roughnessFactor"] == 0.96
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    total_tris = 0
    min_c0, max_c0 = math.inf, -math.inf
    normal_mismatches = 0
    all_tris = []
    all_positions = []

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs and "COLOR_0" in attrs and "COLOR_1" not in attrs
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            nrm = _read_accessor(doc, blob, attrs["NORMAL"])
            idx = _read_accessor(doc, blob, prim["indices"])
            total_tris += len(idx) // 3
            all_positions.extend(pos)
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
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    # Connected-component closed shell & winding check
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
    closed_shells = open_shells = inverted_shells = non_oriented_shells = 0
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

    # Clearances in glTF Y-up space
    left_inner = max(x for x, y, _ in all_positions if 0.0 <= y <= 4.8 and x < 0.0)
    right_inner = min(x for x, y, _ in all_positions if 0.0 <= y <= 4.8 and x > 0.0)
    clear_width_m = right_inner - left_inner
    clear_headroom_road_m = min(y for x, y, _ in all_positions if abs(x) <= 3.00 and y > 1.0)
    clear_headroom_wide_m = min(y for x, y, _ in all_positions if abs(x) <= 3.30 and y > 1.0)

    print(
        f"STATS {ASSET_ID}: tris={total_tris}, clear_w={clear_width_m:.3f} m "
        f"(L={left_inner:.3f}, R={right_inner:.3f}), headroom_road={clear_headroom_road_m:.3f} m, "
        f"headroom_6.6m={clear_headroom_wide_m:.3f} m, peak_h={mx[1]:.3f} m, "
        f"buried_y={mn[1]:.3f} m, min_c0={min_c0:.4f}, "
        f"shells(closed={closed_shells}, open={open_shells}, inv={inverted_shells}, "
        f"non_ori={non_oriented_shells}), nrm_err={normal_mismatches}"
    )

    assert normal_mismatches == 0, f"normal mismatches: {normal_mismatches}"
    assert inverted_shells == 0, f"inverted shells: {inverted_shells}"
    assert non_oriented_shells == 0, f"non-oriented shells: {non_oriented_shells}"
    assert open_shells == 0, f"open shells: {open_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f}"
    assert 3000 <= total_tris <= 6500, f"tris={total_tris} outside 3000..6500"
    assert abs(mn[1] - FOOT_Z0) < 0.01, f"buried Y={mn[1]:.3f} != {FOOT_Z0}"
    assert 8.8 <= mx[1] <= 9.5, f"peak height {mx[1]:.3f} outside 8.8..9.5 m"
    assert clear_width_m >= 7.20, f"clear width {clear_width_m:.3f} < 7.20 m"
    assert clear_headroom_road_m >= 5.80, f"road headroom {clear_headroom_road_m:.3f} < 5.80 m"

    stats = {
        "asset_id": ASSET_ID,
        "aabb_min": [round(v, 4) for v in mn],
        "aabb_max": [round(v, 4) for v in mx],
        "size": [round(mx[i] - mn[i], 4) for i in range(3)],
        "clear_width_m": round(clear_width_m, 4),
        "clear_headroom_road_m": round(clear_headroom_road_m, 4),
        "clear_headroom_6p6m_m": round(clear_headroom_wide_m, 4),
        "peak_height_m": round(mx[1], 4),
        "buried_depth_m": round(mn[1], 4),
        "tris": total_tris,
        "closed_shells": closed_shells,
        "open_shells": open_shells,
        "inverted_shells": inverted_shells,
        "non_oriented_shells": non_oriented_shells,
        "normal_mismatches": normal_mismatches,
        "min_color0_lin": round(min_c0, 4),
        "max_color0_lin": round(max_c0, 4),
        "materials": [m["name"] for m in doc.get("materials", [])],
        "textures": sorted(uris),
    }
    os.makedirs(os.path.dirname(STATS_PATH), exist_ok=True)
    with open(STATS_PATH, "w", encoding="utf-8") as sf:
        json.dump(stats, sf, indent=2)
        sf.write("\n")
    return stats


# ---------------------------------------------------------------------------
# 2x2 Cycles Preview Sheet (1280x800) + Pixel Luma Check
# ---------------------------------------------------------------------------


def _flat_mat(name: str, rgba_lin: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba_lin
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_cam(cam, loc, tgt, lens: float) -> None:
    cam.location = Vector(loc)
    fwd = (Vector(tgt) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.lens = lens


def render_preview(obj: bpy.types.Object) -> tuple[str, list[tuple[float, float, float]]]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 20
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.05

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
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0xB8E0CF)
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x2F7B94)
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.90
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_d = bpy.data.lights.new("Sun", type="SUN")
    sun_d.energy = 3.1
    sun_d.color = (1.0, 0.96, 0.88)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("Sun", sun_d)
    bpy.context.collection.objects.link(sun_o)

    fill_d = bpy.data.lights.new("Fill", type="SUN")
    fill_d.energy = 0.95
    fill_d.color = (0.72, 0.88, 0.86)
    fill_o = bpy.data.objects.new("Fill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = Vector((0.55, 0.50, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()

    # Ground plane + 6.0 m road strip visual reference
    bpy.ops.mesh.primitive_plane_add(size=100.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.data.materials.append(_flat_mat("_JungleLoam", hex_lin_rgba(0x366039)))

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.01))
    road = bpy.context.active_object
    road.scale = (6.0, 48.0, 1.0)
    road.data.materials.append(_flat_mat("_RoadRef", hex_lin_rgba(0x6D665C)))

    cam_d = bpy.data.cameras.new("Cam")
    cam_o = bpy.data.objects.new("Cam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    scene.render.resolution_x = pw
    scene.render.resolution_y = ph

    views = [
        # 0 (Top-Left): Hero Front-Left 3/4 approach
        ((-8.6, +12.4, 4.4), (0.0, 0.0, 4.5), 32.0, False),
        # 1 (Top-Right): Close-up on carved sun-and-karst medallion, transom & thatch overhang
        ((-1.8, +6.4, 7.1), (0.0, +1.56, 7.55), 44.0, False),
        # 2 (Bottom-Left): Straight-on Rider-Eye Elevation (6 m road clearance check)
        ((0.0, +16.2, 3.6), (0.0, 0.0, 4.6), 34.0, False),
        # 3 (Bottom-Right): Rear-Right 3/4 + pier base/foliage check
        ((+9.2, -12.0, 4.2), (0.0, 0.0, 4.2), 32.0, True),
    ]
    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]
    for i, (loc, tgt, lens, flip_sun) in enumerate(views):
        if flip_sun:
            sun_o.rotation_euler = Vector((0.52, 0.62, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()
        else:
            sun_o.rotation_euler = Vector((-0.56, -0.52, -0.64)).normalized().to_track_quat("-Z", "Y").to_euler()
        _aim_cam(cam_o, loc, tgt, lens)
        scene.render.filepath = tmps[i]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)

    imgs = [bpy.data.images.load(p) for p in tmps]
    cw, ch = pw * 2, ph * 2
    canvas = np.zeros((ch, cw, 4), dtype=np.float32)
    placements = [(0, ph), (pw, ph), (0, 0), (pw, 0)]
    panel_luma = []
    for im, (ox, oy) in zip(imgs, placements):
        px = np.array(im.pixels[:], dtype=np.float32).reshape(ph, pw, 4)
        luma = 0.2126 * px[..., 0] + 0.7152 * px[..., 1] + 0.0722 * px[..., 2]
        p5, mean_l, p95 = float(np.percentile(luma, 5)), float(np.mean(luma)), float(np.percentile(luma, 95))
        panel_luma.append((round(p5, 4), round(mean_l, 4), round(p95, 4)))
        assert 0.15 <= mean_l <= 0.85, f"panel mean luma out of range: {mean_l:.4f}"
        canvas[oy : oy + ph, ox : ox + pw, :] = px
        bpy.data.images.remove(im)
    canvas[ph - 2 : ph + 2, :, :3] = 0.08
    canvas[:, pw - 2 : pw + 2, :3] = 0.08

    out_img = bpy.data.images.new(f"_{ASSET_ID}_preview", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for o in (ground, road, cam_o, sun_o, fill_o):
        bpy.data.objects.remove(o, do_unlink=True)
    print(f"PREVIEW {out_path} panel_luma(p5,mean,p95)={panel_luma}")
    return out_path, panel_luma


def main() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = make_materials()
    obj = build_arch_object(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    preview_path, panel_luma = render_preview(obj)
    stats["preview_path"] = preview_path
    stats["preview_panel_luma_p5_mean_p95"] = panel_luma
    with open(STATS_PATH, "w", encoding="utf-8") as sf:
        json.dump(stats, sf, indent=2)
        sf.write("\n")
    print(f"OK {ASSET_ID}: {gltf_path} & {preview_path}")


if __name__ == "__main__":
    main()
