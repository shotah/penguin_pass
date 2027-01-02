# SPDX-License-Identifier: CC0-1.0
"""Fortified road-spanning alpine town gatehouse (`pp_oldtown_gate`) for Penguin Pass.

Authors the dual-faced fortified stone & half-timbered gatehouse anchoring the West
and East thresholds of Millbrook Old Town (`docs/courses/millbrook-old-town.md` §5,
`docs/art-direction.md`, `docs/blender-assets.md`):

- Road runs along Blender Y (glTF Z) through the origin; gatehouse spans local X.
- Both faces (±Y in Blender, ±Z in glTF) are symmetrically and equally finished
  for forward and reverse riding.
- Outer extents (glTF Y-up):
  - X: ±7.80 m (15.60 m wide, stub curtain-wall buttresses meeting `pp_stone_wall`)
  - Z: ±3.20 m (6.40 m deep, generous hipped roof eaves overhang)
  - Y: -2.40 m (buried footings below road/paving) to +15.80 m (cupola spire finial)
- Strict roadway clearance envelope (programmatically asserted on exported glTF):
  - Volume |X| < 4.10 m and Y < 5.80 m (glTF) is completely empty.
  - Volume |X| <= 3.00 m and Y < 6.60 m (glTF) is completely empty, including all
    raised portcullis teeth.
- 6 shared-texture opaque matte PBR materials (read-only textures from
  `godot/assets/penguin-pass/textures/`), single mesh, zero node transforms,
  smooth shading + 46 deg EDGE_SPLIT, strictly outward-wound closed manifold shells,
  linear COLOR_0 >= 0.27, zero COLOR_1.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_oldtown_gate.py"
"""

from __future__ import annotations

import json
import math
import os
import sys
from collections import defaultdict

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
TARGET_DIR = os.path.join(ROOT, "target")

ASSET_ID = "pp_oldtown_gate"
FOOT_Z0 = -2.40

# Exact 6 materials (<= 6 cap) reusing existing read-only shared textures
MAT_STONE = 0
MAT_PLASTER = 1
MAT_TIMBER = 2
MAT_SLATE = 3
MAT_IRON = 4
MAT_COPPER = 5

# (Name, texture filename, linear baseColorFactor RGBA)
MATERIAL_SPECS: list[tuple[str, str, tuple[float, float, float, float]]] = [
    ("AshlarStone", "mat_alpine_stone.png", (0.98, 0.99, 1.00, 1.0)),
    ("WarmPlaster", "mat_alpine_plaster.png", (1.00, 0.99, 0.96, 1.0)),
    ("DarkTimber", "mat_alpine_wood.png", (0.78, 0.78, 0.84, 1.0)),
    # Neutral grey shingle texture tinted cool alpine blue-slate (#445568)
    ("SlateRoof", "mat_abandoned_roof.png", (0.38, 0.60, 1.00, 1.0)),
    ("ForgedIron", "mat_forged_iron.png", (0.94, 0.96, 1.00, 1.0)),
    ("CopperBrass", "town_hall_copper.png", (0.96, 1.00, 0.97, 1.0)),
]


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin_to_srgb(c: float) -> float:
    c = clamp01(c)
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(
    v: float,
    r_mul: float = 1.0,
    g_mul: float = 1.0,
    b_mul: float = 1.0,
) -> tuple[float, float, float, float]:
    """Smooth sRGB vertex colour kept >= 0.62 sRGB (linear >= 0.34 >= 0.27)."""
    v = max(0.66, min(1.0, v))
    return (
        max(0.62, clamp01(v * r_mul)),
        max(0.62, clamp01(v * g_mul)),
        max(0.62, clamp01(v * b_mul)),
        1.0,
    )


# Warm golden-amber tint on WarmPlaster for lit casement glass, lantern panes,
# brass shield border & finial orb (linear >= 0.34 >= 0.27).
COL_GOLD_LO = (lin_to_srgb(0.94), lin_to_srgb(0.76), lin_to_srgb(0.34), 1.0)
COL_GOLD_HI = (lin_to_srgb(1.00), lin_to_srgb(0.86), lin_to_srgb(0.40), 1.0)
COL_GLASS_LO = (lin_to_srgb(0.92), lin_to_srgb(0.80), lin_to_srgb(0.38), 1.0)
COL_GLASS_HI = (lin_to_srgb(1.00), lin_to_srgb(0.90), lin_to_srgb(0.46), 1.0)

# Subtle ochre warmth on central watch-gallery civic panel
COL_OCHRE_LO = ao_col(0.88, 1.00, 0.94, 0.80)
COL_OCHRE_HI = ao_col(0.99, 1.00, 0.96, 0.84)

# Standard material AO gradients
C_ST_DEEP = ao_col(0.70, 0.96, 0.98, 1.02)
C_ST_LO = ao_col(0.82, 0.97, 0.99, 1.02)
C_ST_HI = ao_col(0.98, 1.00, 1.00, 1.00)
C_ST_SOF = ao_col(0.74, 0.95, 0.98, 1.04)

C_PL_LO = ao_col(0.88, 1.00, 0.98, 0.94)
C_PL_HI = ao_col(0.99, 1.00, 0.99, 0.96)

C_WD_LO = ao_col(0.78, 0.99, 0.95, 0.90)
C_WD_HI = ao_col(0.96, 1.00, 0.97, 0.93)

C_SL_LO = ao_col(0.82, 0.96, 0.98, 1.02)
C_SL_HI = ao_col(0.99, 0.99, 1.00, 1.00)

C_IR_LO = ao_col(0.78, 0.96, 0.98, 1.02)
C_IR_HI = ao_col(0.96, 0.98, 1.00, 1.00)

C_CU_LO = ao_col(0.82, 0.96, 1.00, 0.98)
C_CU_HI = ao_col(0.99, 0.98, 1.00, 0.99)


def make_materials() -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    img_cache: dict[str, bpy.types.Image] = {}
    for name, tex_fname, factor_lin in MATERIAL_SPECS:
        tex_path = os.path.join(TEX_DIR, tex_fname)
        if not os.path.isfile(tex_path):
            raise FileNotFoundError(f"Missing shared texture: {tex_path}")
        mat = bpy.data.materials.new(name=name)
        mat.use_backface_culling = True
        nt = mat.node_tree
        nt.nodes.clear()

        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

        tex_n = nt.nodes.new("ShaderNodeTexImage")
        if tex_path not in img_cache:
            img = bpy.data.images.load(tex_path, check_existing=True)
            img.colorspace_settings.name = "sRGB"
            img_cache[tex_path] = img
        tex_n.image = img_cache[tex_path]

        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Col"

        # Match glTF: baseColorTexture * baseColorFactor * COLOR_0
        if factor_lin != (1.0, 1.0, 1.0, 1.0):
            fac_rgb = nt.nodes.new("ShaderNodeRGB")
            fac_rgb.outputs["Color"].default_value = factor_lin
            mix_f = nt.nodes.new("ShaderNodeMix")
            mix_f.data_type = "RGBA"
            mix_f.blend_type = "MULTIPLY"
            mix_f.inputs["Factor"].default_value = 1.0
            nt.links.new(tex_n.outputs["Color"], mix_f.inputs["A"])
            nt.links.new(fac_rgb.outputs["Color"], mix_f.inputs["B"])
            tex_out = mix_f.outputs["Result"]
        else:
            tex_out = tex_n.outputs["Color"]

        mix_vc = nt.nodes.new("ShaderNodeMix")
        mix_vc.data_type = "RGBA"
        mix_vc.blend_type = "MULTIPLY"
        mix_vc.inputs["Factor"].default_value = 1.0
        nt.links.new(tex_out, mix_vc.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix_vc.inputs["B"])
        nt.links.new(mix_vc.outputs["Result"], bsdf.inputs["Base Color"])

        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# Strictly outward-wound closed manifold BMesh helpers
# ---------------------------------------------------------------------------


def _auto_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_STONE:
        if az >= ax and az >= ay:
            return (p.x / 2.6, p.y / 2.6)
        return ((p.x if ay >= ax else p.y) / 2.6, p.z / 2.0)
    if mat_idx == MAT_SLATE:
        # World-aligned slate shingle courses: horizontal along roof run, rising along slope
        if az >= ax and az >= ay:
            return (p.x / 2.4, p.y / 2.4)
        horiz = p.x if ay >= ax else p.y
        return (horiz / 2.4, p.z / 1.9)
    if mat_idx == MAT_COPPER:
        if az >= ax and az >= ay:
            return (p.x / 1.6, p.y / 1.6)
        return ((p.x if ay >= ax else p.y) / 1.6, p.z / 2.0)
    if mat_idx == MAT_TIMBER:
        if az >= ax and az >= ay:
            return (p.x / 1.2, p.y / 1.2)
        return ((p.x if ay >= ax else p.y) / 1.1, p.z / 1.6)
    if mat_idx == MAT_IRON:
        if az >= ax and az >= ay:
            return (p.x / 1.4, p.y / 1.4)
        return ((p.x if ay >= ax else p.y) / 1.4, p.z / 1.4)
    # WarmPlaster
    if az >= ax and az >= ay:
        return (p.x / 3.0, p.y / 3.0)
    return ((p.x if ay >= ax else p.y) / 3.0, p.z / 3.0)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: list[bmesh.types.BMVert],
    expected_out: Vector,
    mat_idx: int,
    colors: list[tuple[float, float, float, float]],
    explicit_uvs: list[tuple[float, float]] | None = None,
) -> bmesh.types.BMFace | None:
    if len(verts) < 3:
        return None
    p0, p1, p2 = verts[0].co, verts[1].co, verts[2].co
    n = (p1 - p0).cross(p2 - p0)
    if n.length_squared < 1e-12:
        return None
    if n.dot(expected_out) < 0.0:
        verts = list(reversed(verts))
        colors = list(reversed(colors))
        if explicit_uvs is not None:
            explicit_uvs = list(reversed(explicit_uvs))
        n = -n
    n = n.normalized()
    try:
        f = bm.faces.new(verts)
    except ValueError:
        return None
    f.material_index = mat_idx
    f.smooth = True
    for i, loop in enumerate(f.loops):
        loop[uv_layer].uv = (
            explicit_uvs[i] if explicit_uvs is not None else _auto_uv(loop.vert.co, n, mat_idx)
        )
        loop[col_layer] = colors[i]
    return f


def add_box(
    bm: bmesh.types.BMesh,
    uv,
    col,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
) -> None:
    if x1 <= x0 + 1e-5 or y1 <= y0 + 1e-5 or z1 <= z0 + 1e-5:
        return
    pts = [
        Vector((x0, y0, z0)),
        Vector((x1, y0, z0)),
        Vector((x1, y1, z0)),
        Vector((x0, y1, z0)),
        Vector((x0, y0, z1)),
        Vector((x1, y0, z1)),
        Vector((x1, y1, z1)),
        Vector((x0, y1, z1)),
    ]
    vs = [bm.verts.new(p) for p in pts]
    cs = [c_bot] * 4 + [c_top] * 4
    faces = [
        ([0, 3, 2, 1], Vector((0, 0, -1))),
        ([4, 5, 6, 7], Vector((0, 0, 1))),
        ([0, 1, 5, 4], Vector((0, -1, 0))),
        ([1, 2, 6, 5], Vector((1, 0, 0))),
        ([2, 3, 7, 6], Vector((0, 1, 0))),
        ([3, 0, 4, 7], Vector((-1, 0, 0))),
    ]
    for idxs, out_n in faces:
        add_face(bm, uv, col, [vs[i] for i in idxs], out_n, mat_idx, [cs[i] for i in idxs])


def add_frustum(
    bm: bmesh.types.BMesh,
    uv,
    col,
    bx0: float,
    bx1: float,
    by0: float,
    by1: float,
    z0: float,
    tx0: float,
    tx1: float,
    ty0: float,
    ty1: float,
    z1: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
) -> None:
    """Closed manifold tapered prism from z0 to z1."""
    pts = [
        Vector((bx0, by0, z0)),
        Vector((bx1, by0, z0)),
        Vector((bx1, by1, z0)),
        Vector((bx0, by1, z0)),
        Vector((tx0, ty0, z1)),
        Vector((tx1, ty0, z1)),
        Vector((tx1, ty1, z1)),
        Vector((tx0, ty1, z1)),
    ]
    vs = [bm.verts.new(p) for p in pts]
    cs = [c_bot] * 4 + [c_top] * 4
    ctr = sum(pts, Vector((0, 0, 0))) / 8.0
    for idxs in (
        [0, 3, 2, 1],
        [4, 5, 6, 7],
        [0, 1, 5, 4],
        [1, 2, 6, 5],
        [2, 3, 7, 6],
        [3, 0, 4, 7],
    ):
        fc = sum((pts[i] for i in idxs), Vector((0, 0, 0))) / 4.0
        add_face(bm, uv, col, [vs[i] for i in idxs], fc - ctr, mat_idx, [cs[i] for i in idxs])


def add_oriented_beam(
    bm: bmesh.types.BMesh,
    uv,
    col,
    p0: Vector,
    p1: Vector,
    hw: float,
    hh: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
) -> None:
    d = p1 - p0
    if d.length < 1e-5:
        return
    ax = d.normalized()
    up = Vector((0, 0, 1)) if abs(ax.z) < 0.92 else Vector((1, 0, 0))
    u = ax.cross(up).normalized() * hw
    v = u.cross(ax).normalized() * hh
    pts = [
        p0 - u - v, p0 + u - v, p0 + u + v, p0 - u + v,
        p1 - u - v, p1 + u - v, p1 + u + v, p1 - u + v,
    ]
    vs = [bm.verts.new(p) for p in pts]
    cs = [c_bot] * 4 + [c_top] * 4
    ctr = sum(pts, Vector((0, 0, 0))) / 8.0
    for idxs in (
        [0, 3, 2, 1],
        [4, 5, 6, 7],
        [0, 1, 5, 4],
        [1, 2, 6, 5],
        [2, 3, 7, 6],
        [3, 0, 4, 7],
    ):
        fc = sum((pts[i] for i in idxs), Vector((0, 0, 0))) / 4.0
        add_face(bm, uv, col, [vs[i] for i in idxs], fc - ctr, mat_idx, [cs[i] for i in idxs])


def add_pyramid_spike(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    cy: float,
    z_base: float,
    z_tip: float,
    hx: float,
    hy: float,
    mat_idx: int,
    c_base: tuple[float, float, float, float],
    c_tip: tuple[float, float, float, float],
) -> None:
    """Closed manifold 4-sided pyramid (pointing down if z_tip < z_base, up otherwise)."""
    pts = [
        Vector((cx - hx, cy - hy, z_base)),
        Vector((cx + hx, cy - hy, z_base)),
        Vector((cx + hx, cy + hy, z_base)),
        Vector((cx - hx, cy + hy, z_base)),
        Vector((cx, cy, z_tip)),
    ]
    vs = [bm.verts.new(p) for p in pts]
    cs = [c_base] * 4 + [c_tip]
    ctr = Vector((cx, cy, (3.0 * z_base + z_tip) * 0.25))
    # Base quad
    base_n = Vector((0, 0, 1)) if z_tip < z_base else Vector((0, 0, -1))
    add_face(bm, uv, col, [vs[0], vs[1], vs[2], vs[3]], base_n, mat_idx, [cs[0]] * 4)
    # Four side triangles
    for i in range(4):
        j = (i + 1) % 4
        fc = (pts[i] + pts[j] + pts[4]) / 3.0
        add_face(bm, uv, col, [vs[i], vs[j], vs[4]], fc - ctr, mat_idx, [cs[i], cs[j], cs[4]])


def add_poly_prism_z(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    cy: float,
    z0: float,
    r0: float,
    z1: float,
    r1: float,
    segs: int,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
    angle_offset: float = 0.0,
) -> None:
    """Closed manifold N-sided vertical frustum centered at (cx, cy)."""
    ring0 = []
    ring1 = []
    for i in range(segs):
        a = angle_offset + 2.0 * math.pi * i / segs
        ca, sa = math.cos(a), math.sin(a)
        ring0.append(bm.verts.new(Vector((cx + r0 * ca, cy + r0 * sa, z0))))
        ring1.append(bm.verts.new(Vector((cx + r1 * ca, cy + r1 * sa, z1))))
    # Caps
    add_face(bm, uv, col, list(reversed(ring0)), Vector((0, 0, -1)), mat_idx, [c_bot] * segs)
    add_face(bm, uv, col, ring1, Vector((0, 0, 1)), mat_idx, [c_top] * segs)
    # Side quads
    ctr = Vector((cx, cy, 0.5 * (z0 + z1)))
    for i in range(segs):
        j = (i + 1) % segs
        fc = (ring0[i].co + ring0[j].co + ring1[j].co + ring1[i].co) * 0.25
        add_face(
            bm, uv, col,
            [ring0[i], ring0[j], ring1[j], ring1[i]],
            fc - ctr, mat_idx, [c_bot, c_bot, c_top, c_top],
        )


def add_octa_orb(
    bm: bmesh.types.BMesh,
    uv,
    col,
    center: Vector,
    radius: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
) -> None:
    """Closed manifold 8-sided finial orb."""
    segs = 8
    r_hi = radius * 0.72
    z_hi = radius * 0.68
    bot = bm.verts.new(center + Vector((0, 0, -radius)))
    top = bm.verts.new(center + Vector((0, 0, radius)))
    r_lo = [
        bm.verts.new(center + Vector((r_hi * math.cos(2 * math.pi * i / segs), r_hi * math.sin(2 * math.pi * i / segs), -z_hi)))
        for i in range(segs)
    ]
    r_md = [
        bm.verts.new(center + Vector((radius * math.cos(2 * math.pi * i / segs), radius * math.sin(2 * math.pi * i / segs), 0.0)))
        for i in range(segs)
    ]
    r_up = [
        bm.verts.new(center + Vector((r_hi * math.cos(2 * math.pi * i / segs), r_hi * math.sin(2 * math.pi * i / segs), z_hi)))
        for i in range(segs)
    ]
    c_mid = tuple(0.5 * (c_bot[k] + c_top[k]) for k in range(4))
    for i in range(segs):
        j = (i + 1) % segs
        out_m = ((r_md[i].co + r_md[j].co) * 0.5 - center).normalized()
        add_face(bm, uv, col, [bot, r_lo[j], r_lo[i]], Vector((out_m.x, out_m.y, -0.7)), mat_idx, [c_bot] * 3)
        add_face(bm, uv, col, [r_lo[i], r_lo[j], r_md[j], r_md[i]], out_m, mat_idx, [c_bot, c_bot, c_mid, c_mid])
        add_face(bm, uv, col, [r_md[i], r_md[j], r_up[j], r_up[i]], out_m, mat_idx, [c_mid, c_mid, c_top, c_top])
        add_face(bm, uv, col, [r_up[i], r_up[j], top], Vector((out_m.x, out_m.y, 0.7)), mat_idx, [c_top] * 3)


def add_extruded_poly_y(
    bm: bmesh.types.BMesh,
    uv,
    col,
    ring_xz: list[tuple[float, float]],
    y0: float,
    y1: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
) -> None:
    """Closed manifold prism extruded along Y from an XZ polygon."""
    n = len(ring_xz)
    zmin = min(z for _, z in ring_xz)
    zmax = max(z for _, z in ring_xz)
    dz = max(1e-5, zmax - zmin)

    def _c(z: float) -> tuple[float, float, float, float]:
        t = clamp01((z - zmin) / dz)
        return tuple(c_bot[k] + (c_top[k] - c_bot[k]) * t for k in range(4))

    v0 = [bm.verts.new(Vector((x, y0, z))) for x, z in ring_xz]
    v1 = [bm.verts.new(Vector((x, y1, z))) for x, z in ring_xz]
    cr = [_c(z) for _, z in ring_xz]
    cx = sum(x for x, _ in ring_xz) / n
    cz = sum(z for _, z in ring_xz) / n

    add_face(bm, uv, col, list(reversed(v0)), Vector((0, -1, 0)), mat_idx, list(reversed(cr)))
    add_face(bm, uv, col, v1, Vector((0, 1, 0)), mat_idx, cr)
    for i in range(n):
        j = (i + 1) % n
        mx = 0.5 * (ring_xz[i][0] + ring_xz[j][0])
        mz = 0.5 * (ring_xz[i][1] + ring_xz[j][1])
        dx = ring_xz[j][0] - ring_xz[i][0]
        dze = ring_xz[j][1] - ring_xz[i][1]
        out_n = Vector((dze, 0.0, -dx))
        if out_n.dot(Vector((mx - cx, 0.0, mz - cz))) < 0.0:
            out_n = -out_n
        add_face(bm, uv, col, [v0[i], v0[j], v1[j], v1[i]], out_n, mat_idx, [cr[i], cr[j], cr[j], cr[i]])


# ---------------------------------------------------------------------------
# Architectural component builders
# ---------------------------------------------------------------------------


def add_arch_vault_and_voussoirs(
    bm: bmesh.types.BMesh,
    uv,
    col,
    half_span: float,
    y_half: float,
    z_spring: float,
    arch_rise: float,
    z_top: float,
    segs: int = 16,
) -> None:
    """Closed manifold vaulted arch spandrel spanning -half_span..+half_span,
    with alternating radial dressed granite voussoirs and stepped keystones on BOTH ±Y faces."""
    # Build each arch sector as a closed manifold wedge so every shell has strictly positive volume
    for i in range(segs):
        th0 = math.pi * i / segs
        th1 = math.pi * (i + 1) / segs
        x0 = math.cos(th0) * half_span
        z0 = z_spring + math.sin(th0) * arch_rise
        x1 = math.cos(th1) * half_span
        z1 = z_spring + math.sin(th1) * arch_rise

        # Main stone spandrel wedge (closed manifold prism along Y)
        ring = [(x0, z0), (x1, z1), (x1, z_top), (x0, z_top)]
        add_extruded_poly_y(bm, uv, col, ring, -y_half, y_half, MAT_STONE, C_ST_SOF, C_ST_HI)

        # Radial dressed stone voussoir block on BOTH faces (-Y and +Y)
        th_m = 0.5 * (th0 + th1)
        is_long = (i % 2 == 0)
        v_thick = 0.44 if is_long else 0.34
        v_proj = 0.14 if is_long else 0.095
        c_v_lo = ao_col(0.90, 0.99, 1.00, 1.01) if is_long else ao_col(0.84, 0.98, 0.99, 1.01)
        c_v_hi = ao_col(1.00, 1.00, 1.00, 1.00) if is_long else ao_col(0.94, 0.99, 1.00, 1.00)

        # Outer radial points
        ox0 = math.cos(th0) * (half_span + v_thick)
        oz0 = z_spring + math.sin(th0) * (arch_rise + v_thick)
        ox1 = math.cos(th1) * (half_span + v_thick)
        oz1 = z_spring + math.sin(th1) * (arch_rise + v_thick)
        # Keep voussoir inner edge flush with arch intrados (never dips below!)
        v_ring = [(x0, z0), (x1, z1), (ox1, oz1), (ox0, oz0)]
        for sy in (-1.0, 1.0):
            ya = sy * (y_half - 0.04)
            yb = sy * (y_half + v_proj)
            add_extruded_poly_y(bm, uv, col, v_ring, min(ya, yb), max(ya, yb), MAT_STONE, c_v_lo, c_v_hi)

        # Smoothly tapered transverse stone vault rib at Y = 0 (tapers to 0 at springline
        # so there is no abrupt step and clearance stays >= 6.82 m for |X| <= 3.0 m)
        d0 = 0.09 * math.sin(th0)
        d1 = 0.09 * math.sin(th1)
        if d0 > 0.01 or d1 > 0.01:
            rx0 = math.cos(th0) * (half_span - d0)
            rz0 = z_spring + math.sin(th0) * (arch_rise - d0)
            rx1 = math.cos(th1) * (half_span - d1)
            rz1 = z_spring + math.sin(th1) * (arch_rise - d1)
            rib_ring = [(rx0, rz0), (rx1, rz1), (x1, z1 + 0.05), (x0, z0 + 0.05)]
            add_extruded_poly_y(bm, uv, col, rib_ring, -0.22, 0.22, MAT_STONE, C_ST_SOF, C_ST_LO)

    # Stepped chamfered central keystone + heraldic civic shield on BOTH ±Y faces
    z_crown = z_spring + arch_rise
    for sy in (-1.0, 1.0):
        # Stepped granite keystone
        yb0 = sy * (y_half - 0.04)
        yb1 = sy * (y_half + 0.22)
        yt1 = sy * (y_half + 0.27)
        add_frustum(
            bm, uv, col,
            -0.25, 0.25, min(yb0, yb1), max(yb0, yb1), z_crown - 0.02,
            -0.38, 0.38, min(yb0, yt1), max(yb0, yt1), z_crown + 0.58,
            MAT_STONE, ao_col(0.88), C_ST_HI,
        )
        # Keystone hood cap
        add_box(
            bm, uv, col,
            -0.42, 0.42,
            min(yb0, sy * (y_half + 0.30)), max(yb0, sy * (y_half + 0.30)),
            z_crown + 0.58, z_crown + 0.70,
            MAT_STONE, ao_col(0.92), C_ST_HI,
        )
        # Heraldic civic shield mounted cleanly on the keystone face
        add_heraldic_shield(
            bm, uv, col,
            center=Vector((0.0, sy * (y_half + 0.25), z_crown + 0.28)),
            normal=Vector((0.0, sy, 0.0)),
            half_w=0.28, half_h=0.33,
        )


def add_heraldic_shield(
    bm: bmesh.types.BMesh,
    uv,
    col,
    center: Vector,
    normal: Vector,
    half_w: float,
    half_h: float,
) -> None:
    """Closed manifold pentagonal heraldic crest (gold outer shield + forged-iron inner boss)."""
    n = normal.normalized()
    up = Vector((0.0, 0.0, 1.0))
    right = up.cross(n).normalized()

    def build_layer(hw: float, hh: float, d0: float, d1: float, mat_idx: int, c_lo, c_hi) -> None:
        outline = [
            (-hw, hh),
            (hw, hh),
            (hw * 0.90, -hh * 0.16),
            (0.0, -hh),
            (-hw * 0.90, -hh * 0.16),
        ]
        front = [bm.verts.new(center + right * u + up * v + n * d1) for u, v in outline]
        back = [bm.verts.new(center + right * u + up * v + n * d0) for u, v in outline]
        cf = bm.verts.new(center + n * d1)
        cb = bm.verts.new(center + n * d0)
        for i in range(len(outline)):
            j = (i + 1) % len(outline)
            add_face(bm, uv, col, [cf, front[i], front[j]], n, mat_idx, [c_hi] * 3)
            add_face(bm, uv, col, [cb, back[j], back[i]], -n, mat_idx, [c_lo] * 3)
            edge_out = (front[j].co - front[i].co).cross(n)
            if edge_out.dot((front[i].co + front[j].co) * 0.5 - center) < 0.0:
                edge_out = -edge_out
            add_face(bm, uv, col, [back[i], back[j], front[j], front[i]], edge_out, mat_idx, [c_lo, c_lo, c_hi, c_hi])

    build_layer(half_w, half_h, -0.02, 0.06, MAT_PLASTER, COL_GOLD_LO, COL_GOLD_HI)
    build_layer(half_w * 0.70, half_h * 0.70, 0.05, 0.10, MAT_IRON, C_IR_LO, C_IR_HI)


def add_raised_portcullis(
    bm: bmesh.types.BMesh,
    uv,
    col,
    y_center: float,
    half_span: float,
    z_spring: float,
    arch_rise: float,
) -> None:
    """Raised heavy oak-and-iron portcullis grate tucked beneath the arch crown.
    Guarantees every spike tip sits >= 6.66 m (> 6.60 m clearance floor)."""
    z_rail_bot = 6.96
    z_rail_top = 7.12
    z_rail2_bot = 7.26
    z_rail2_top = 7.38
    hy = 0.065

    # Horizontal oak cross-beams clipped cleanly inside the arch intrados
    def arch_x_at_z(z: float) -> float:
        t = (z - z_spring) / arch_rise
        if t >= 1.0:
            return 0.0
        return half_span * math.sqrt(max(0.0, 1.0 - t * t))

    x_lim1 = arch_x_at_z(z_rail_bot) + 0.08
    add_box(bm, uv, col, -x_lim1, x_lim1, y_center - hy, y_center + hy, z_rail_bot, z_rail_top, MAT_TIMBER, C_WD_LO, C_WD_HI)

    x_lim2 = arch_x_at_z(z_rail2_bot) + 0.08
    if x_lim2 > 0.35:
        add_box(bm, uv, col, -x_lim2, x_lim2, y_center - hy, y_center + hy, z_rail2_bot, z_rail2_top, MAT_TIMBER, C_WD_LO, C_WD_HI)

    # Vertical timber bars with forged-iron strap collars and sharp iron spike teeth
    bar_xs = (-2.25, -1.50, -0.75, 0.0, 0.75, 1.50, 2.25)
    for bx in bar_xs:
        z_arch = z_spring + arch_rise * math.sqrt(max(0.0, 1.0 - (bx / half_span) ** 2))
        z_bar_top = z_arch + 0.14
        # Keep outer bars slightly higher so they tuck smoothly into the curve
        z_bar_bot = 6.92 if abs(bx) <= 1.60 else 6.96
        z_tip = 6.66 if abs(bx) <= 1.60 else 6.72
        # Vertical oak bar
        add_box(bm, uv, col, bx - 0.075, bx + 0.075, y_center - 0.075, y_center + 0.075, z_bar_bot, z_bar_top, MAT_TIMBER, C_WD_LO, C_WD_HI)
        # Forged-iron bolted cross-strap collar at bottom rail
        add_box(bm, uv, col, bx - 0.09, bx + 0.09, y_center - 0.09, y_center + 0.09, z_rail_bot - 0.015, z_rail_top + 0.015, MAT_IRON, C_IR_LO, C_IR_HI)
        # Forged-iron downward portcullis tooth spike (tip >= 6.66 m!)
        add_pyramid_spike(
            bm, uv, col,
            cx=bx, cy=y_center,
            z_base=z_bar_bot + 0.02, z_tip=z_tip,
            hx=0.07, hy=0.07,
            mat_idx=MAT_IRON, c_base=C_IR_HI, c_tip=C_IR_LO,
        )


def add_wall_lantern(
    bm: bmesh.types.BMesh,
    uv,
    col,
    x_pos: float,
    y_wall: float,
    y_sign: float,
    z_pos: float,
) -> None:
    """Wrought-iron bracket lantern with warm glowing glass panes mounted on pier face."""
    # Wall mounting backplate
    y0 = y_wall - 0.03 * y_sign
    y1 = y_wall + 0.04 * y_sign
    add_box(bm, uv, col, x_pos - 0.09, x_pos + 0.09, min(y0, y1), max(y0, y1), z_pos - 0.24, z_pos + 0.24, MAT_IRON, C_IR_LO, C_IR_HI)
    # Horizontal bracket arm + lower diagonal strut
    y_lan = y_wall + 0.40 * y_sign
    add_box(bm, uv, col, x_pos - 0.03, x_pos + 0.03, min(y_wall, y_lan + 0.06 * y_sign), max(y_wall, y_lan + 0.06 * y_sign), z_pos + 0.14, z_pos + 0.20, MAT_IRON, C_IR_LO, C_IR_HI)
    add_oriented_beam(
        bm, uv, col,
        Vector((x_pos, y_wall + 0.02 * y_sign, z_pos - 0.18)),
        Vector((x_pos, y_wall + 0.34 * y_sign, z_pos + 0.16)),
        0.025, 0.025, MAT_IRON, C_IR_LO, C_IR_HI,
    )
    # Lantern tapered warm glowing glass lantern body
    add_frustum(
        bm, uv, col,
        x_pos - 0.11, x_pos + 0.11, y_lan - 0.11, y_lan + 0.11, z_pos - 0.28,
        x_pos - 0.15, x_pos + 0.15, y_lan - 0.15, y_lan + 0.15, z_pos + 0.04,
        MAT_PLASTER, COL_GOLD_LO, COL_GOLD_HI,
    )
    # Forged-iron lantern hood cap & bottom drop finial
    add_pyramid_spike(bm, uv, col, x_pos, y_lan, z_pos + 0.03, z_pos + 0.18, 0.20, 0.20, MAT_IRON, C_IR_LO, C_IR_HI)
    add_pyramid_spike(bm, uv, col, x_pos, y_lan, z_pos - 0.27, z_pos - 0.39, 0.12, 0.12, MAT_IRON, C_IR_HI, C_IR_LO)


def add_shuttered_casement(
    bm: bmesh.types.BMesh,
    uv,
    col,
    center: Vector,
    normal: Vector,
    width: float,
    height: float,
    with_shutters: bool = True,
    mullions_v: int = 1,
    mullions_h: int = 1,
) -> None:
    """Watch-gallery mullioned casement window with oak casing, warm glass,
    forged-iron mullions, and verdigris alpine shutters."""
    n = normal.normalized()
    up = Vector((0.0, 0.0, 1.0))
    right = up.cross(n).normalized()
    hw = width * 0.5
    hh = height * 0.5

    def lbox(u0: float, u1: float, d0: float, d1: float, v0: float, v1: float, mat_idx: int, cb, ct) -> None:
        def pt(u: float, d: float, v: float) -> Vector:
            return center + right * u + n * d + up * v

        p000, p100, p110, p010 = pt(u0, d0, v0), pt(u1, d0, v0), pt(u1, d1, v0), pt(u0, d1, v0)
        p001, p101, p111, p011 = pt(u0, d0, v1), pt(u1, d0, v1), pt(u1, d1, v1), pt(u0, d1, v1)
        vs = [bm.verts.new(p) for p in (p000, p100, p110, p010, p001, p101, p111, p011)]
        cs = [cb] * 4 + [ct] * 4
        faces = [
            ([3, 2, 6, 7], n),
            ([1, 0, 4, 5], -n),
            ([0, 3, 7, 4], -right),
            ([2, 1, 5, 6], right),
            ([4, 5, 6, 7], up),
            ([3, 2, 1, 0], -up),
        ]
        for idxs, out_n in faces:
            add_face(bm, uv, col, [vs[i] for i in idxs], out_n, mat_idx, [cs[i] for i in idxs])

    # Warm sunlit glass pane slightly proud of wall backing
    lbox(-hw, hw, -0.02, 0.035, -hh, hh, MAT_PLASTER, COL_GLASS_LO, COL_GLASS_HI)

    # Chunky oak outer frame (top lintel, projecting sill, jambs)
    ft = 0.095
    lbox(-hw - ft - 0.03, hw + ft + 0.03, -0.02, 0.11, hh - 0.02, hh + ft, MAT_TIMBER, C_WD_LO, C_WD_HI)
    lbox(-hw - ft - 0.05, hw + ft + 0.05, -0.02, 0.15, -hh - ft, -hh + 0.02, MAT_TIMBER, C_WD_LO, C_WD_HI)
    lbox(-hw - ft, -hw + 0.02, -0.02, 0.10, -hh, hh, MAT_TIMBER, C_WD_LO, C_WD_HI)
    lbox(hw - 0.02, hw + ft, -0.02, 0.10, -hh, hh, MAT_TIMBER, C_WD_LO, C_WD_HI)

    # Forged-iron leaded mullions
    bar = 0.028
    for i in range(1, mullions_v + 1):
        u = -hw + width * (i / (mullions_v + 1))
        lbox(u - bar, u + bar, 0.02, 0.068, -hh, hh, MAT_IRON, C_IR_LO, C_IR_HI)
    for j in range(1, mullions_h + 1):
        v = -hh + height * (j / (mullions_h + 1))
        lbox(-hw, hw, 0.02, 0.068, v - bar, v + bar, MAT_IRON, C_IR_LO, C_IR_HI)

    # Open verdigris-green alpine shutters
    if with_shutters:
        sw = min(0.36, hw * 0.72)
        for s in (-1.0, 1.0):
            u0 = (hw + ft) if s > 0 else -(hw + ft + sw)
            u1 = (hw + ft + sw) if s > 0 else -(hw + ft)
            lbox(u0, u1, 0.005, 0.085, -hh - 0.01, hh + 0.01, MAT_COPPER, C_CU_LO, C_CU_HI)


def add_eave_bracket(
    bm: bmesh.types.BMesh,
    uv,
    col,
    u0: float,
    u1: float,
    wall_coord: float,
    tip_coord: float,
    z_bot: float,
    z_top: float,
    axis: str,
) -> None:
    """Tapered dark-oak eave corbel bracket."""
    heel_coord = wall_coord + (tip_coord - wall_coord) * 0.24
    if axis == "y":
        add_frustum(
            bm, uv, col,
            u0 + 0.01, u1 - 0.01, min(wall_coord, heel_coord), max(wall_coord, heel_coord), z_bot,
            u0, u1, min(wall_coord, tip_coord), max(wall_coord, tip_coord), z_top,
            MAT_TIMBER, C_WD_LO, C_WD_HI,
        )
    else:
        add_frustum(
            bm, uv, col,
            min(wall_coord, heel_coord), max(wall_coord, heel_coord), u0 + 0.01, u1 - 0.01, z_bot,
            min(wall_coord, tip_coord), max(wall_coord, tip_coord), u0, u1, z_top,
            MAT_TIMBER, C_WD_LO, C_WD_HI,
        )


def add_roof_dormer(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    y_sign: float,
) -> None:
    """Symmetrical pitched slate roof watch-dormer on ±Y slope."""
    y_face = y_sign * 2.12
    y_back = y_sign * 0.55
    y0, y1 = min(y_face, y_back), max(y_face, y_back)
    z0, z1 = 11.50, 12.40
    z_pk = 12.94
    hw = 0.60

    # Dormer plaster body
    add_box(bm, uv, col, cx - hw, cx + hw, y0, y1, z0, z1, MAT_PLASTER, C_PL_LO, C_PL_HI)
    # Dormer front gable triangle
    add_extruded_poly_y(
        bm, uv, col,
        [(cx - hw, z1 - 0.02), (cx + hw, z1 - 0.02), (cx, z_pk - 0.08)],
        y0, y1, MAT_PLASTER, C_PL_LO, C_PL_HI,
    )
    # Dormer timber corner posts
    for sx in (-1.0, 1.0):
        px = cx + sx * hw
        add_box(bm, uv, col, px - 0.07, px + 0.07, min(y_face, y_face + 0.06 * y_sign), max(y_face, y_face + 0.06 * y_sign), z0, z1, MAT_TIMBER, C_WD_LO, C_WD_HI)
    # Dormer window
    add_shuttered_casement(
        bm, uv, col,
        center=Vector((cx, y_face, z0 + 0.45)),
        normal=Vector((0.0, y_sign, 0.0)),
        width=0.64, height=0.64,
        with_shutters=False, mullions_v=1, mullions_h=1,
    )
    # Pitched slate dormer roof slabs (left & right slopes projecting cleanly past face)
    yr_f = y_face + 0.24 * y_sign
    yr_b = y_back - 0.12 * y_sign
    ry0, ry1 = min(yr_f, yr_b), max(yr_f, yr_b)
    rt = 0.14
    add_extruded_poly_y(
        bm, uv, col,
        [(cx, z_pk + rt), (cx - hw - 0.22, z1 + rt * 0.6), (cx - hw - 0.22, z1 - 0.06), (cx, z_pk - 0.04)],
        ry0, ry1, MAT_SLATE, C_SL_LO, C_SL_HI,
    )
    add_extruded_poly_y(
        bm, uv, col,
        [(cx + hw + 0.22, z1 + rt * 0.6), (cx, z_pk + rt), (cx, z_pk - 0.04), (cx + hw + 0.22, z1 - 0.06)],
        ry0, ry1, MAT_SLATE, C_SL_LO, C_SL_HI,
    )


# ---------------------------------------------------------------------------
# Main Gatehouse Builder (`pp_oldtown_gate`)
# ---------------------------------------------------------------------------


def build_oldtown_gate(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Key architectural dimensions (Blender Z-up)
    x_open = 4.12        # Inner road pier face (|X| < 4.10 m guaranteed empty!)
    x_pier_out = 6.95    # Main stone pier outer wall
    x_buttress = 7.80    # Stub town-wall buttress outer extent (W = 15.60 m)
    y_pier = 2.35        # Stone gatehouse barrel half-depth (4.70 m deep)

    z_spring = 5.84      # Arch springline (> 5.80 m guaranteed empty!)
    arch_rise = 1.58     # Arch crown at 7.42 m (at |X|=3.0 m, intrados = 6.923 m)
    z_stone_top = 7.90   # Top of stone masonry shaft
    z_corbel_top = 8.44  # Top of stepped granite machicolation belt

    x_gal = 7.22         # Jettied half-timbered watch-gallery half-width
    y_gal = 2.72         # Jettied watch-gallery half-depth (0.37 m overhang over stone!)
    z_eave = 10.95       # Main eaves height (gives tall graceful roof & cupola spire!)

    x_roof = 7.72        # Hipped slate roof eave half-width (inside ±7.80 m)
    y_roof = 3.20        # Hipped slate roof eave half-depth (D = 6.40 m exact!)
    z_ridge = 13.15      # Main hipped slate roof ridge

    # =========================================================================
    # 1. BURIED FOOTINGS, BATTERED STONE PIERS & STUB TOWN-WALL BUTTRESSES
    # =========================================================================
    for sx in (-1.0, 1.0):
        def xpair(a: float, b: float) -> tuple[float, float]:
            return (sx * b, sx * a) if sx < 0 else (sx * a, sx * b)

        # Buried deep granite foundation block (Z = -2.40 .. 0.00 m), vertical on inner road face!
        fx0, fx1 = xpair(x_open, x_pier_out + 0.42)
        add_box(bm, uv, col, fx0, fx1, -y_pier - 0.36, y_pier + 0.36, FOOT_Z0, 0.00, MAT_STONE, C_ST_DEEP, C_ST_LO)

        # Above-ground battered granite plinth (Z = 0.00 .. 1.32 m); inner X stays strictly at x_open!
        tx0, tx1 = xpair(x_open, x_pier_out + 0.04)
        add_frustum(
            bm, uv, col,
            fx0, fx1, -y_pier - 0.36, y_pier + 0.36, 0.00,
            tx0, tx1, -y_pier - 0.06, y_pier + 0.06, 1.32,
            MAT_STONE, C_ST_LO, C_ST_HI,
        )

        # Chamfered granite water-table belt moulding (Z = 1.32 .. 1.54 m), keeping X >= x_open!
        wx0, wx1 = xpair(x_open, x_pier_out + 0.14)
        wt0, wt1 = xpair(x_open, x_pier_out + 0.02)
        add_frustum(
            bm, uv, col,
            wx0, wx1, -y_pier - 0.14, y_pier + 0.14, 1.32,
            wt0, wt1, -y_pier - 0.02, y_pier + 0.02, 1.54,
            MAT_STONE, ao_col(0.88), C_ST_HI,
        )

        # Main dressed granite gate pier shaft (Z = 1.54 .. z_stone_top)
        px0, px1 = xpair(x_open, x_pier_out)
        add_box(bm, uv, col, px0, px1, -y_pier, y_pier, 1.54, z_stone_top, MAT_STONE, C_ST_LO, C_ST_HI)

        # Stone arch impost capital collar on inner pier face (strictly at X >= x_open, Z = 5.56..5.84)
        # Projects along ±Y and outer face, flush at x_open so clearance stays 100% intact
        ix0, ix1 = xpair(x_open, x_open + 0.88)
        add_box(bm, uv, col, ix0, ix1, -y_pier - 0.16, y_pier + 0.16, z_spring - 0.24, z_spring, MAT_STONE, ao_col(0.88), C_ST_HI)

        # Portal framing stone pilasters on BOTH ±Y faces (X = 4.18..4.92)
        pl0, pl1 = xpair(x_open + 0.06, x_open + 0.82)
        for sy in (-1.0, 1.0):
            ya, yb = sorted((sy * (y_pier - 0.04), sy * (y_pier + 0.14)))
            add_box(bm, uv, col, pl0, pl1, ya, yb, 1.54, z_spring - 0.24, MAT_STONE, C_ST_LO, C_ST_HI)
            # Molded pilaster base block
            add_box(bm, uv, col, pl0 - 0.04, pl1 + 0.04, ya - 0.02, yb + 0.02, 1.54, 1.98, MAT_STONE, ao_col(0.88), C_ST_HI)

            # Fortified arrow-slit loophole centered on pier face (X = ±5.85 m)
            lx = sx * 5.88
            ly0, ly1 = sorted((sy * (y_pier - 0.02), sy * (y_pier + 0.09)))
            # Stone surround (left, right, lintel, sill)
            add_box(bm, uv, col, lx - 0.34, lx - 0.12, ly0, ly1, 3.15, 5.15, MAT_STONE, ao_col(0.86), C_ST_HI)
            add_box(bm, uv, col, lx + 0.12, lx + 0.34, ly0, ly1, 3.15, 5.15, MAT_STONE, ao_col(0.86), C_ST_HI)
            add_box(bm, uv, col, lx - 0.38, lx + 0.38, ly0, ly1, 5.15, 5.38, MAT_STONE, ao_col(0.90), C_ST_HI)
            add_box(bm, uv, col, lx - 0.38, lx + 0.38, ly0, ly1, 2.94, 3.15, MAT_STONE, ao_col(0.86), C_ST_HI)
            # Recessed dark iron slit
            ls0, ls1 = sorted((sy * (y_pier - 0.01), sy * (y_pier + 0.045)))
            add_box(bm, uv, col, lx - 0.12, lx + 0.12, ls0, ls1, 3.15, 5.15, MAT_IRON, C_IR_LO, C_IR_HI)

            # Wrought-iron gate lantern flanking the portal on BOTH ±Y faces (at X = ±4.55 m)
            add_wall_lantern(bm, uv, col, sx * 4.55, sy * (y_pier + 0.14), sy, 4.35)

        # Alternating dressed granite outer corner quoins on all 4 outer pier corners (Z = 1.65..7.65)
        for sy in (-1.0, 1.0):
            for qi in range(8):
                qz0 = 1.66 + qi * 0.74
                qz1 = qz0 + 0.64
                long_x = (qi % 2 == 0)
                lx = 0.68 if long_x else 0.40
                ly = 0.40 if long_x else 0.68
                qx0, qx1 = xpair(x_pier_out + 0.07 - lx, x_pier_out + 0.07)
                qy0 = sy * (y_pier + 0.07) - (ly if sy > 0 else 0.0)
                qy1 = qy0 + ly
                c_b = ao_col(0.88 if long_x else 0.82)
                c_t = ao_col(1.00 if long_x else 0.94)
                add_box(bm, uv, col, qx0, qx1, qy0, qy1, qz0, qz1, MAT_STONE, c_b, c_t)

        # Stub curtain-wall side buttress wing at X = ±6.95 .. ±7.80 m (meets `pp_stone_wall`)
        bx0, bx1 = xpair(x_pier_out - 0.10, x_buttress)
        # Buried base to FOOT_Z0
        add_box(bm, uv, col, bx0, bx1, -1.60, 1.60, FOOT_Z0, 0.00, MAT_STONE, C_ST_DEEP, C_ST_LO)
        # Tapered lower fortified wall wing (Z = 0.00 .. 4.35 m)
        bt0, bt1 = xpair(x_pier_out - 0.10, x_buttress)
        add_frustum(
            bm, uv, col,
            bx0, bx1, -1.60, 1.60, 0.00,
            bt0, bt1, -1.22, 1.22, 4.35,
            MAT_STONE, C_ST_LO, C_ST_HI,
        )
        # Sloped granite saddle coping cap along stub wall wing (Z = 4.35 .. 4.85 m)
        add_frustum(
            bm, uv, col,
            bt0, bt1, -1.30, 1.30, 4.35,
            bt0, bt1, -0.35, 0.35, 4.85,
            MAT_STONE, ao_col(0.90), C_ST_HI,
        )
        # Outer flank arrow-slit loophole above the stub wall (Z = 5.45..6.85)
        fx_lo, fx_hi = xpair(x_pier_out - 0.02, x_pier_out + 0.09)
        add_box(bm, uv, col, fx_lo, fx_hi, -0.30, -0.10, 5.45, 6.85, MAT_STONE, ao_col(0.86), C_ST_HI)
        add_box(bm, uv, col, fx_lo, fx_hi, 0.10, 0.30, 5.45, 6.85, MAT_STONE, ao_col(0.86), C_ST_HI)
        add_box(bm, uv, col, fx_lo, fx_hi, -0.34, 0.34, 6.85, 7.05, MAT_STONE, ao_col(0.90), C_ST_HI)
        add_box(bm, uv, col, fx_lo, fx_hi, -0.34, 0.34, 5.25, 5.45, MAT_STONE, ao_col(0.86), C_ST_HI)
        fs_lo, fs_hi = xpair(x_pier_out - 0.01, x_pier_out + 0.045)
        add_box(bm, uv, col, fs_lo, fs_hi, -0.10, 0.10, 5.45, 6.85, MAT_IRON, C_IR_LO, C_IR_HI)

    # =========================================================================
    # 2. SPANNING ARCH VAULT, RADIAL VOUSSOIRS & DUAL RAISED PORTCULLISES
    # =========================================================================
    add_arch_vault_and_voussoirs(
        bm, uv, col,
        half_span=x_open,
        y_half=y_pier,
        z_spring=z_spring,
        arch_rise=arch_rise,
        z_top=z_stone_top,
        segs=12,
    )

    # Raised timber-and-iron portcullises recessed cleanly inside BOTH ±Y portals
    for sy in (-1.0, 1.0):
        add_raised_portcullis(
            bm, uv, col,
            y_center=sy * (y_pier - 0.42),
            half_span=x_open,
            z_spring=z_spring,
            arch_rise=arch_rise,
        )

    # =========================================================================
    # 3. STEPPED STONE MACHICOLATION CORBEL BELT (Z = 7.72 .. 8.46 m)
    # =========================================================================
    # Continuous flared stone cornice carrying the jettied watch-gallery
    add_frustum(
        bm, uv, col,
        -x_pier_out - 0.04, x_pier_out + 0.04, -y_pier - 0.04, y_pier + 0.04, z_stone_top - 0.06,
        -x_gal - 0.06, x_gal + 0.06, -y_gal - 0.06, y_gal + 0.06, z_corbel_top - 0.16,
        MAT_STONE, C_ST_SOF, C_ST_HI,
    )
    add_box(
        bm, uv, col,
        -x_gal - 0.08, x_gal + 0.08, -y_gal - 0.08, y_gal + 0.08, z_corbel_top - 0.16, z_corbel_top,
        MAT_STONE, ao_col(0.90), C_ST_HI,
    )
    # Rhythm of bold tapered granite machicolation corbel brackets on BOTH ±Y faces
    corbel_xs = (-6.40, -4.80, -3.20, -1.60, 0.0, 1.60, 3.20, 4.80, 6.40)
    for cx in corbel_xs:
        for sy in (-1.0, 1.0):
            y_lo0, y_lo1 = sorted((sy * (y_pier - 0.02), sy * (y_pier + 0.12)))
            y_hi0, y_hi1 = sorted((sy * (y_pier - 0.02), sy * (y_gal + 0.03)))
            add_frustum(
                bm, uv, col,
                cx - 0.18, cx + 0.18, y_lo0, y_lo1, z_stone_top - 0.50,
                cx - 0.24, cx + 0.24, y_hi0, y_hi1, z_corbel_top - 0.14,
                MAT_STONE, C_ST_SOF, C_ST_HI,
            )
    # Matching granite corbels on ±X flanks
    for cy in (-1.50, 0.0, 1.50):
        for sx in (-1.0, 1.0):
            x_lo0, x_lo1 = sorted((sx * (x_pier_out - 0.02), sx * (x_pier_out + 0.10)))
            x_hi0, x_hi1 = sorted((sx * (x_pier_out - 0.02), sx * (x_gal + 0.03)))
            add_frustum(
                bm, uv, col,
                x_lo0, x_lo1, cy - 0.18, cy + 0.18, z_stone_top - 0.50,
                x_hi0, x_hi1, cy - 0.24, cy + 0.24, z_corbel_top - 0.14,
                MAT_STONE, C_ST_SOF, C_ST_HI,
            )

    # =========================================================================
    # 4. CORBELLED HALF-TIMBERED UPPER WATCH-GALLERY (Z = 8.46 .. 11.30 m)
    # =========================================================================
    # Main parchment plaster volume
    add_box(bm, uv, col, -x_gal, x_gal, -y_gal, y_gal, z_corbel_top, z_eave, MAT_PLASTER, C_PL_LO, C_PL_HI)

    # Warm ochre civic central panel accent on BOTH ±Y faces
    for sy in (-1.0, 1.0):
        ya, yb = sorted((sy * (y_gal - 0.02), sy * (y_gal + 0.025)))
        add_box(bm, uv, col, -2.05, 2.05, ya, yb, z_corbel_top + 0.18, z_eave - 0.18, MAT_PLASTER, COL_OCHRE_LO, COL_OCHRE_HI)

    # Heavy dark-oak horizontal sill beam, middle breastsummer rail, and eaves plate
    add_box(bm, uv, col, -x_gal - 0.08, x_gal + 0.08, -y_gal - 0.08, y_gal + 0.08, z_corbel_top, z_corbel_top + 0.20, MAT_TIMBER, C_WD_LO, C_WD_HI)
    add_box(bm, uv, col, -x_gal - 0.07, x_gal + 0.07, -y_gal - 0.07, y_gal + 0.07, 9.16, 9.32, MAT_TIMBER, C_WD_LO, C_WD_HI)
    add_box(bm, uv, col, -x_gal - 0.08, x_gal + 0.08, -y_gal - 0.08, y_gal + 0.08, z_eave - 0.20, z_eave + 0.04, MAT_TIMBER, C_WD_LO, C_WD_HI)

    # Vertical dark-oak half-timbering posts on BOTH ±Y faces (5 rhythmic bays)
    post_xs = (-x_gal, -4.75, -2.05, 2.05, 4.75, x_gal)
    for px in post_xs:
        for sy in (-1.0, 1.0):
            ya, yb = sorted((sy * (y_gal - 0.06), sy * (y_gal + 0.08)))
            add_box(bm, uv, col, px - 0.11, px + 0.11, ya, yb, z_corbel_top, z_eave, MAT_TIMBER, C_WD_LO, C_WD_HI)

    # Vertical posts on ±X end walls
    for py in (-y_gal, 0.0, y_gal):
        for sx in (-1.0, 1.0):
            xa, xb = sorted((sx * (x_gal - 0.06), sx * (x_gal + 0.08)))
            add_box(bm, uv, col, xa, xb, py - 0.11, py + 0.11, z_corbel_top, z_eave, MAT_TIMBER, C_WD_LO, C_WD_HI)

    # Diagonal oak corner half-timber braces on BOTH ±Y faces & ±X ends
    for sy in (-1.0, 1.0):
        yb = sy * (y_gal + 0.015)
        for sx in (-1.0, 1.0):
            # Lower dado braces in outer and intermediate bays
            add_oriented_beam(bm, uv, col, Vector((sx * 7.12, yb, 8.64)), Vector((sx * 6.00, yb, 9.18)), 0.065, 0.055, MAT_TIMBER, C_WD_LO, C_WD_HI)
            add_oriented_beam(bm, uv, col, Vector((sx * 4.82, yb, 8.64)), Vector((sx * 5.95, yb, 9.18)), 0.065, 0.055, MAT_TIMBER, C_WD_LO, C_WD_HI)
            add_oriented_beam(bm, uv, col, Vector((sx * 2.12, yb, 8.64)), Vector((sx * 3.15, yb, 9.18)), 0.065, 0.055, MAT_TIMBER, C_WD_LO, C_WD_HI)
            # Central bay lower braces
            add_oriented_beam(bm, uv, col, Vector((sx * 1.98, yb, 8.64)), Vector((sx * 1.05, yb, 9.18)), 0.065, 0.055, MAT_TIMBER, C_WD_LO, C_WD_HI)

    for sx in (-1.0, 1.0):
        xb = sx * (x_gal + 0.015)
        for sy in (-1.0, 1.0):
            add_oriented_beam(bm, uv, col, Vector((xb, sy * 2.62, 8.64)), Vector((xb, sy * 1.45, 9.18)), 0.065, 0.055, MAT_TIMBER, C_WD_LO, C_WD_HI)

    # Shuttered watch-gallery casement windows on BOTH ±Y faces (5 windows per face!)
    z_win = 10.00
    for sy in (-1.0, 1.0):
        n_face = Vector((0.0, sy, 0.0))
        # Central broad civic watch casement (3 panes wide)
        add_shuttered_casement(
            bm, uv, col,
            center=Vector((0.0, sy * (y_gal + 0.025), z_win)),
            normal=n_face,
            width=1.66, height=1.10,
            with_shutters=True, mullions_v=2, mullions_h=1,
        )
        # Intermediate paired bay casements
        for wx in (-3.40, 3.40):
            add_shuttered_casement(
                bm, uv, col,
                center=Vector((wx, sy * y_gal, z_win)),
                normal=n_face,
                width=0.98, height=1.06,
                with_shutters=True, mullions_v=1, mullions_h=1,
            )
        # Outer lookout casements
        for wx in (-5.98, 5.98):
            add_shuttered_casement(
                bm, uv, col,
                center=Vector((wx, sy * y_gal, z_win)),
                normal=n_face,
                width=0.78, height=1.00,
                with_shutters=True, mullions_v=1, mullions_h=1,
            )

    # Shuttered casement windows on ±X end faces (2 per side)
    for sx in (-1.0, 1.0):
        for wy in (-1.35, 1.35):
            add_shuttered_casement(
                bm, uv, col,
                center=Vector((sx * x_gal, wy, z_win)),
                normal=Vector((sx, 0.0, 0.0)),
                width=0.90, height=1.02,
                with_shutters=True, mullions_v=1, mullions_h=1,
            )

    # =========================================================================
    # 5. STEEP BELL-CAST HIPPED BLUE-SLATE ROOF, EAVE BRACKETS & DORMERS
    # =========================================================================
    # Dark-oak eaves soffit & fascia collar
    add_box(bm, uv, col, -x_roof, x_roof, -y_roof, y_roof, z_eave - 0.14, z_eave + 0.08, MAT_TIMBER, C_WD_LO, C_WD_HI)

    # Carved dark-oak eave corbel brackets around all 4 sides
    for bx in (-6.4, -4.8, -3.2, -1.6, 0.0, 1.6, 3.2, 4.8, 6.4):
        for sy in (-1.0, 1.0):
            add_eave_bracket(bm, uv, col, bx - 0.09, bx + 0.09, sy * y_gal, sy * (y_roof - 0.06), z_eave - 0.40, z_eave - 0.13, axis="y")
    for by in (-1.6, 0.0, 1.6):
        for sx in (-1.0, 1.0):
            add_eave_bracket(bm, uv, col, by - 0.09, by + 0.09, sx * x_gal, sx * (x_roof - 0.06), z_eave - 0.40, z_eave - 0.13, axis="x")

    # Two-tier bell-cast hipped alpine slate roof (gentle flared lower eave -> steep upper pitch)
    z_knee = 11.48
    add_frustum(
        bm, uv, col,
        -x_roof, x_roof, -y_roof, y_roof, z_eave + 0.06,
        -7.08, 7.08, -2.54, 2.54, z_knee,
        MAT_SLATE, C_SL_LO, ao_col(0.92, 0.98, 0.99, 1.01),
    )
    add_frustum(
        bm, uv, col,
        -7.08, 7.08, -2.54, 2.54, z_knee,
        -4.55, 4.55, -0.14, 0.14, z_ridge,
        MAT_SLATE, ao_col(0.90, 0.98, 0.99, 1.01), C_SL_HI,
    )
    # Raised dressed stone/slate ridge cap beam
    add_frustum(
        bm, uv, col,
        -4.64, 4.64, -0.18, 0.18, z_ridge - 0.04,
        -4.58, 4.58, -0.10, 0.10, z_ridge + 0.16,
        MAT_STONE, ao_col(0.88), C_ST_HI,
    )
    # Twin verdigris-copper & brass ridge end finials at hip peaks (X = ±4.52 m)
    for sx in (-1.0, 1.0):
        fx = sx * 4.52
        add_poly_prism_z(bm, uv, col, fx, 0.0, z_ridge + 0.08, 0.14, z_ridge + 0.24, 0.06, 6, MAT_COPPER, C_CU_LO, C_CU_HI)
        add_octa_orb(bm, uv, col, Vector((fx, 0.0, z_ridge + 0.30)), 0.09, MAT_PLASTER, COL_GOLD_LO, COL_GOLD_HI)
        add_pyramid_spike(bm, uv, col, fx, 0.0, z_ridge + 0.36, z_ridge + 0.68, 0.045, 0.045, MAT_IRON, C_IR_LO, C_IR_HI)

    # Four symmetrical pitched slate watch-dormers (2 on front -Y, 2 on rear +Y)
    for sy in (-1.0, 1.0):
        for dx in (-3.35, 3.35):
            add_roof_dormer(bm, uv, col, dx, sy)

    # =========================================================================
    # 6. CENTRAL OCTAGONAL VERDIGRIS-COPPER TURRET CUPOLA (Z = 12.55 .. 15.80 m)
    # =========================================================================
    # Octagonal slate saddle pedestal rooted inside hipped roof ridge
    add_poly_prism_z(
        bm, uv, col,
        0.0, 0.0,
        12.55, 1.18,
        13.38, 0.90,
        8, MAT_SLATE, C_SL_LO, C_SL_HI,
        angle_offset=math.pi / 8.0,
    )
    # Molded oak turret sill collar
    add_poly_prism_z(
        bm, uv, col,
        0.0, 0.0,
        13.34, 1.00,
        13.48, 0.96,
        8, MAT_TIMBER, C_WD_LO, C_WD_HI,
        angle_offset=math.pi / 8.0,
    )

    # Recessed dark-iron louvered belfry drum + warm-lit golden civic bell core
    add_poly_prism_z(
        bm, uv, col,
        0.0, 0.0,
        13.48, 0.56,
        14.18, 0.56,
        8, MAT_IRON, C_IR_LO, C_IR_HI,
        angle_offset=math.pi / 8.0,
    )
    add_poly_prism_z(
        bm, uv, col,
        0.0, 0.0,
        13.56, 0.36,
        14.02, 0.20,
        8, MAT_PLASTER, COL_GOLD_LO, COL_GOLD_HI,
        angle_offset=math.pi / 8.0,
    )
    # 8 chunky dark-oak corner turret posts framing the octagonal belfry
    for i in range(8):
        a = math.pi / 8.0 + 2.0 * math.pi * i / 8.0
        px = 0.80 * math.cos(a)
        py = 0.80 * math.sin(a)
        add_box(bm, uv, col, px - 0.075, px + 0.075, py - 0.075, py + 0.075, 13.46, 14.20, MAT_TIMBER, C_WD_LO, C_WD_HI)

    # Overhanging octagonal oak eaves collar under cupola roof
    add_poly_prism_z(
        bm, uv, col,
        0.0, 0.0,
        14.16, 1.08,
        14.28, 1.02,
        8, MAT_TIMBER, C_WD_LO, C_WD_HI,
        angle_offset=math.pi / 8.0,
    )

    # Tall graceful bell-cast 3-tier standing-seam verdigris copper octagonal spire
    add_poly_prism_z(
        bm, uv, col,
        0.0, 0.0,
        14.26, 1.04,
        14.62, 0.66,
        8, MAT_COPPER, C_CU_LO, C_CU_HI,
        angle_offset=math.pi / 8.0,
    )
    add_poly_prism_z(
        bm, uv, col,
        0.0, 0.0,
        14.62, 0.66,
        15.02, 0.32,
        8, MAT_COPPER, ao_col(0.88, 0.97, 1.00, 0.98), C_CU_HI,
        angle_offset=math.pi / 8.0,
    )
    add_poly_prism_z(
        bm, uv, col,
        0.0, 0.0,
        15.02, 0.32,
        15.44, 0.05,
        8, MAT_COPPER, ao_col(0.92, 0.98, 1.00, 0.99), C_CU_HI,
        angle_offset=math.pi / 8.0,
    )

    # Golden brass finial orb & forged-iron weathervane reaching exact Z = 15.80 m
    add_octa_orb(bm, uv, col, Vector((0.0, 0.0, 15.48)), 0.12, MAT_PLASTER, COL_GOLD_LO, COL_GOLD_HI)
    add_poly_prism_z(bm, uv, col, 0.0, 0.0, 15.54, 0.025, 15.80, 0.015, 6, MAT_IRON, C_IR_LO, C_IR_HI)
    # Crisp weathervane banner oriented along X (visible from both ±Y road approaches)
    add_box(bm, uv, col, -0.02, 0.42, -0.018, 0.018, 15.63, 15.76, MAT_PLASTER, COL_GOLD_LO, COL_GOLD_HI)

    # Finalize mesh with default smooth shading + 46 deg EDGE_SPLIT
    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for mat in mats:
        mesh.materials.append(mat)
    mesh.update()

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)

    es = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    es.use_edge_angle = True
    es.split_angle = math.radians(46.0)
    es.use_edge_sharp = True
    return obj


# ---------------------------------------------------------------------------
# glTF export, sanitization & strict clearance/manifold verification
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object, asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    out_path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")

    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    kw = dict(
        filepath=out_path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_texture_dir="../textures",
        export_keep_originals=True,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
    )
    try:
        ret = bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_all_vertex_colors", None)
        ret = bpy.ops.export_scene.gltf(**kw)
    if ret != {"FINISHED"}:
        raise RuntimeError(f"glTF export failed for {asset_id}: {ret}")

    sanitize_gltf(out_path)
    return out_path


def sanitize_gltf(gltf_path: str) -> None:
    with open(gltf_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Deduplicate images, remove any accidental texture copies in MODELS_DIR,
    # and force relative ../textures/<name>.png
    images = data.get("images", [])
    uri_to_idx: dict[str, int] = {}
    remap: dict[int, int] = {}
    new_images = []
    for i, img in enumerate(images):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        base = os.path.basename(old_uri)
        rel = f"../textures/{base}"
        if rel not in uri_to_idx:
            uri_to_idx[rel] = len(new_images)
            new_img = {"name": base, "uri": rel}
            new_images.append(new_img)
        remap[i] = uri_to_idx[rel]
    if images:
        data["images"] = new_images
        for tex in data.get("textures", []):
            if "source" in tex and tex["source"] in remap:
                tex["source"] = remap[tex["source"]]

    # Force opaque matte PBR + exact baseColorFactor matching MATERIAL_SPECS
    spec_by_name = {name: factor for name, _, factor in MATERIAL_SPECS}
    used_ext = set(data.get("extensionsUsed", []))
    used_ext.add("KHR_materials_specular")
    data["extensionsUsed"] = sorted(used_ext)
    for m in data.get("materials", []):
        m["doubleSided"] = False
        m["alphaMode"] = "OPAQUE"
        m.pop("alphaCutoff", None)
        pbr = m.setdefault("pbrMetallicRoughness", {})
        pbr["roughnessFactor"] = 0.96
        pbr["metallicFactor"] = 0.0
        mname = m.get("name", "")
        if mname in spec_by_name:
            pbr["baseColorFactor"] = [round(v, 4) for v in spec_by_name[mname]]
        ext = m.setdefault("extensions", {})
        ext["KHR_materials_specular"] = {"specularFactor": 0.0}

    # Drop any node transforms and strip COLOR_1
    for node in data.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)
    for mesh in data.get("meshes", []):
        for prim in mesh.get("primitives", []):
            prim.get("attributes", {}).pop("COLOR_1", None)

    with open(gltf_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def _clip_poly_x(poly: list[tuple[float, float]], x_min: float, x_max: float) -> list[tuple[float, float]]:
    """Clip a 2D (x, y) polygon to the vertical strip x_min <= x <= x_max."""
    def clip_half(pts: list[tuple[float, float]], bound: float, keep_ge: bool) -> list[tuple[float, float]]:
        if not pts:
            return []
        out: list[tuple[float, float]] = []
        n = len(pts)
        for i in range(n):
            a = pts[i]
            b = pts[(i + 1) % n]
            in_a = (a[0] >= bound) if keep_ge else (a[0] <= bound)
            in_b = (b[0] >= bound) if keep_ge else (b[0] <= bound)
            if in_a and in_b:
                out.append(b)
            elif in_a and not in_b:
                t = (bound - a[0]) / (b[0] - a[0])
                out.append((bound, a[1] + t * (b[1] - a[1])))
            elif not in_a and in_b:
                t = (bound - a[0]) / (b[0] - a[0])
                out.append((bound, a[1] + t * (b[1] - a[1])))
                out.append(b)
        return out

    res = clip_half(poly, x_min, keep_ge=True)
    res = clip_half(res, x_max, keep_ge=False)
    return res


def verify_gltf(gltf_path: str) -> dict:
    with open(gltf_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    bin_path = os.path.join(os.path.dirname(gltf_path), data["buffers"][0]["uri"])
    with open(bin_path, "rb") as f:
        buf = f.read()

    # Check single mesh, zero node transforms, textures, materials
    assert len(data.get("meshes", [])) == 1, f"expected 1 mesh, got {len(data.get('meshes', []))}"
    for node in data.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"unexpected node transform '{k}'"
    for img in data.get("images", []):
        uri = img.get("uri", "")
        assert uri.startswith("../textures/"), f"unexpected image uri '{uri}'"
        tex_file = os.path.normpath(os.path.join(MODELS_DIR, uri))
        assert os.path.isfile(tex_file), f"missing texture file '{tex_file}'"
    mat_list = data.get("materials", [])
    assert len(mat_list) <= 6, f"material budget exceeded: {len(mat_list)} > 6"
    for m in mat_list:
        assert m.get("alphaMode") == "OPAQUE"
        assert m.get("doubleSided") is False
        pbr = m["pbrMetallicRoughness"]
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert m["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0

    def read_acc(idx: int) -> np.ndarray:
        acc = data["accessors"][idx]
        bv = data["bufferViews"][acc["bufferView"]]
        off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        ct_map = {
            5120: np.int8,
            5121: np.uint8,
            5122: np.int16,
            5123: np.uint16,
            5125: np.uint32,
            5126: np.float32,
        }
        comp_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
        dt = ct_map[acc["componentType"]]
        nc = comp_map[acc["type"]]
        arr = np.frombuffer(buf, dtype=dt, count=acc["count"] * nc, offset=off).reshape(acc["count"], nc)
        if acc.get("normalized") and dt == np.uint16:
            return arr.astype(np.float32) / 65535.0
        if acc.get("normalized") and dt == np.uint8:
            return arr.astype(np.float32) / 255.0
        return arr

    all_pos = []
    tris = 0
    per_mat_tris: dict[str, int] = {}
    min_c0, max_c0 = 1.0, 0.0
    inverted = 0
    closed = 0

    # Strict clearance tracking in glTF Y-up space (X across road, Y up, Z along road)
    min_y_in_wide_opening = math.inf   # for |X| < 4.10 m (must be >= 5.80 m)
    min_y_in_center_lane = math.inf    # for |X| <= 3.00 m (must be >= 6.60 m)
    wide_violations = 0
    center_violations = 0

    for mesh in data["meshes"]:
        for prim in mesh["primitives"]:
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"
            assert "COLOR_0" in attrs, "missing COLOR_0"
            assert "COLOR_1" not in attrs, "unexpected COLOR_1"

            pos = read_acc(attrs["POSITION"])
            all_pos.append(pos)
            idx = read_acc(prim["indices"]).ravel()
            n_tri = len(idx) // 3
            tris += n_tri

            mat_idx = prim.get("material", 0)
            mname = mat_list[mat_idx]["name"] if mat_idx < len(mat_list) else f"mat_{mat_idx}"
            per_mat_tris[mname] = per_mat_tris.get(mname, 0) + n_tri

            c0 = read_acc(attrs["COLOR_0"])[:, :3]
            min_c0 = min(min_c0, float(c0.min()))
            max_c0 = max(max_c0, float(c0.max()))

            tlist = idx.reshape(-1, 3)

            # Exact triangle-level clearance check against forbidden roadway volumes
            for a, b, c in tlist:
                pa, pb, pc = pos[a], pos[b], pos[c]
                tri_xy = [(float(pa[0]), float(pa[1])), (float(pb[0]), float(pb[1])), (float(pc[0]), float(pc[1]))]
                # 1) Wide opening: |X| < 4.10 m -> Y must be >= 5.80 m
                # Use 4.0999 to exclude faces lying strictly on |X| >= 4.10 outer boundary
                clipped_wide = _clip_poly_x(tri_xy, -4.0999, 4.0999)
                if len(clipped_wide) >= 3:
                    my = min(y for _, y in clipped_wide)
                    min_y_in_wide_opening = min(min_y_in_wide_opening, my)
                    if my < 5.80:
                        wide_violations += 1
                # 2) Center riding lane (including portcullis teeth): |X| <= 3.00 m -> Y must be >= 6.60 m
                clipped_ctr = _clip_poly_x(tri_xy, -3.0001, 3.0001)
                if len(clipped_ctr) >= 3:
                    my = min(y for _, y in clipped_ctr)
                    min_y_in_center_lane = min(min_y_in_center_lane, my)
                    if my < 6.60:
                        center_violations += 1

            # Check shell signed volumes by quantized vertex connectivity
            qpos = [tuple(np.round(p * 10000.0).astype(int)) for p in pos]
            q_to_tris: dict[tuple, list[int]] = defaultdict(list)
            for ti, (a, b, c) in enumerate(tlist):
                for v in (qpos[a], qpos[b], qpos[c]):
                    q_to_tris[v].append(ti)
            seen = [False] * len(tlist)
            for ti in range(len(tlist)):
                if seen[ti]:
                    continue
                stack = [ti]
                seen[ti] = True
                vol6 = 0.0
                while stack:
                    cur = stack.pop()
                    a, b, c = tlist[cur]
                    pa, pb, pc = pos[a], pos[b], pos[c]
                    vol6 += float(np.dot(pa, np.cross(pb, pc)))
                    for v in (qpos[a], qpos[b], qpos[c]):
                        for nb in q_to_tris[v]:
                            if not seen[nb]:
                                seen[nb] = True
                                stack.append(nb)
                closed += 1
                if vol6 < -1e-6:
                    inverted += 1

    assert inverted == 0, f"found {inverted} inverted closed shells"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    assert tris <= 7000, f"triangle budget exceeded: {tris} > 7000"
    assert wide_violations == 0 and min_y_in_wide_opening >= 5.80, (
        f"wide clearance violated (|X|<4.1, Y<5.8): {wide_violations} tris, min_y={min_y_in_wide_opening:.4f}"
    )
    assert center_violations == 0 and min_y_in_center_lane >= 6.60, (
        f"center clearance violated (|X|<=3.0, Y<6.6): {center_violations} tris, min_y={min_y_in_center_lane:.4f}"
    )

    cat = np.vstack(all_pos)
    aabb_min = [round(float(v), 4) for v in cat.min(axis=0)]
    aabb_max = [round(float(v), 4) for v in cat.max(axis=0)]
    aabb_size = [round(aabb_max[i] - aabb_min[i], 4) for i in range(3)]

    return {
        "asset_id": ASSET_ID,
        "triangles": tris,
        "aabb_min": aabb_min,
        "aabb_max": aabb_max,
        "aabb_size": aabb_size,
        "materials": per_mat_tris,
        "material_count": len(mat_list),
        "textures": [img["uri"] for img in data.get("images", [])],
        "closed_shells": closed,
        "inverted_shells": inverted,
        "min_color0_lin": round(min_c0, 4),
        "max_color0_lin": round(max_c0, 4),
        "clearance": {
            "wide_abs_x_lt_4_1_min_y": round(min_y_in_wide_opening, 4),
            "center_abs_x_le_3_0_min_y": round(min_y_in_center_lane, 4),
            "passed": True,
        },
    }


# ---------------------------------------------------------------------------
# 2x2 Contact Sheet Preview:
#   TL: Front 3/4    | TR: Straight Front
#   BL: Rear 3/4     | BR: Rider Eye Height (1.6 m, 25 m away along road)
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.95
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector, lens: float = 35.0) -> None:
    cam.location = loc
    cam.data.lens = lens
    forward = (target - loc).normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = []
    for p in paths:
        im = bpy.data.images.load(p)
        w, h = im.size[0], im.size[1]
        arr = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        imgs.append(arr)
        bpy.data.images.remove(im)
    h, w, _ = imgs[0].shape
    canvas = np.zeros((h * 2, w * 2, 4), dtype=np.float32)
    # Blender image origin is bottom-left:
    canvas[h:, :w] = imgs[0]   # Top-Left: Front 3/4
    canvas[h:, w:] = imgs[1]   # Top-Right: Straight Front
    canvas[:h, :w] = imgs[2]   # Bottom-Left: Rear 3/4
    canvas[:h, w:] = imgs[3]   # Bottom-Right: Rider Eye Height (1.6 m, 25 m away)
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08
    out_img = bpy.data.images.new("_sheet", w * 2, h * 2, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)


def render_preview(obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    created = []

    # Ground meadow at Z = 0.0
    bpy.ops.mesh.primitive_plane_add(size=160.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.data.materials.append(_make_simple_mat("Meadow", hex_lin_rgba(0x74965C)))
    created.append(ground)

    # Preview-only warm brick road deck at Z = +0.08 m (|X| <= 2.4 m) and raised flagstones at Z = +0.20 m
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.04))
    road = bpy.context.active_object
    road.scale = (4.80, 90.0, 0.08)
    road.data.materials.append(_make_simple_mat("PreviewRoad", hex_lin_rgba(0x8C6B5C)))
    created.append(road)

    for sx in (-1.0, 1.0):
        # Flush stone gutter (|X| = 2.4..3.1, Z = 0.08)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(sx * 2.75, 0.0, 0.04))
        gut = bpy.context.active_object
        gut.scale = (0.70, 90.0, 0.08)
        gut.data.materials.append(_make_simple_mat(f"PreviewGutter_{sx}", hex_lin_rgba(0x6D7580)))
        created.append(gut)
        # Raised limestone footway (|X| = 3.1..11.5, Z = 0.20)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(sx * 7.30, 0.0, 0.10))
        walk = bpy.context.active_object
        walk.scale = (8.40, 90.0, 0.20)
        walk.data.materials.append(_make_simple_mat(f"PreviewFlagstone_{sx}", hex_lin_rgba(0xBCB4A6)))
        created.append(walk)

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 28
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 760
    scene.render.resolution_y = 480
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_lin_rgba(0x7DA9CA)
        bg.inputs[1].default_value = 0.90

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.96, 0.90)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-32))
    created.append(sun)

    bpy.ops.object.light_add(type="AREA", location=(18.0, -26.0, 14.0))
    fill_f = bpy.context.active_object
    fill_f.data.energy = 1600.0
    fill_f.data.size = 20.0
    fill_f.data.color = (0.84, 0.93, 1.0)
    created.append(fill_f)

    bpy.ops.object.light_add(type="AREA", location=(-18.0, 26.0, 14.0))
    fill_b = bpy.context.active_object
    fill_b.data.energy = 1400.0
    fill_b.data.size = 20.0
    fill_b.data.color = (0.94, 0.94, 0.90)
    created.append(fill_b)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    scene.camera = cam
    created.append(cam)

    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]
    shots = [
        # 0 (TL): Front 3/4 (-Y front face)
        (Vector((-16.5, -23.0, 11.2)), Vector((0.0, 0.0, 6.8)), 34.0, (46.0, -32.0)),
        # 1 (TR): Straight Front (-Y front face)
        (Vector((0.0, -29.0, 8.2)), Vector((0.0, 0.0, 7.6)), 35.0, (46.0, -26.0)),
        # 2 (BL): Rear 3/4 (+Y rear face, sun swung to illuminate rear cleanly)
        (Vector((16.5, 23.0, 11.2)), Vector((0.0, 0.0, 6.8)), 34.0, (46.0, 148.0)),
        # 3 (BR): Rider eye height (1.6 m) at 25 m away along the road
        (Vector((0.0, -25.0, 1.6)), Vector((0.0, 0.0, 7.0)), 30.0, (46.0, -28.0)),
    ]
    for i, (loc, tgt, lens, (sun_el, sun_az)) in enumerate(shots):
        sun.rotation_euler = (math.radians(sun_el), 0.0, math.radians(sun_az))
        _aim_camera(cam, loc, tgt, lens)
        scene.render.filepath = tmps[i]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)

    _stitch_2x2(tmps, out_path)
    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    mats = make_materials()
    obj = build_oldtown_gate(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)

    os.makedirs(TARGET_DIR, exist_ok=True)
    stats_path = os.path.join(TARGET_DIR, f"{ASSET_ID}_stats.json")
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")

    preview_path = render_preview(obj)

    print(f"=== {ASSET_ID} Summary ===")
    print(f"glTF:       {gltf_path}")
    print(f"Stats:      {stats_path}")
    print(f"Preview:    {preview_path}")
    print(f"Textures:   {stats['textures']}")
    print(f"AABB min:   {stats['aabb_min']} (glTF Y-up)")
    print(f"AABB max:   {stats['aabb_max']} (glTF Y-up)")
    print(f"AABB size:  {stats['aabb_size']} (glTF Y-up)")
    print(f"Triangles:  {stats['triangles']} (per mat: {stats['materials']})")
    print(f"Shells:     {stats['closed_shells']} closed (inverted={stats['inverted_shells']})")
    print(f"COLOR_0:    [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}]")
    print(f"Clearance:  {stats['clearance']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
