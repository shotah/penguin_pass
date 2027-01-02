# SPDX-License-Identifier: CC0-1.0
"""Narrow gable-front half-timbered old-town townhouse (`pp_oldtown_terrace_a`).

Authors a narrow European alpine market-town burgher townhouse in Blender 5.3
for Millbrook Crossing Old Town (`docs/courses/millbrook-old-town.md` §§1 & 5,
`docs/art-direction.md`, `docs/blender-assets.md`):
- Front facade faces Blender `-Y` -> glTF `+Z` (`export_yup=True`).
- Strict party-wall contract for seamless abutting: nothing extends beyond
  `X = ±3.00 m` (zero lateral eaves overhang or side windows). Side walls are
  closed, cleanly finished masonry/plaster/stringcourse for alley exposure.
- Main wall body spans Blender `Y = -4.00..+4.00 m` (glTF `Z = -4.00..+4.00 m`).
  Jetty, eaves, flower boxes, hoist beam, and steps stay strictly within
  `Y = -4.30..+4.30 m` (glTF `Z = -4.30..+4.30 m`).
- Height above ground: `11.80 m` (crowned by a 4-step crow-step gable parapet);
  buried granite footing & doorway sub-stairs descend cleanly to `-1.60 m`.
- Rusticated ashlar ground floor with recessed arched doorway (voussoirs,
  keystone, oak door, warm fanlight, stepped stoop + sub-stairs) and projecting
  3-bay corbelled bay window.
- Jettied parchment-plaster upper storeys with dark-oak half-timbering,
  alpine-green shutters, 2nd-floor timber flower boxes with lush foliage and
  coral-geranium blooms, stepped gable parapet with chamfered granite coping,
  attic loft window, and projecting oak hoist beam + pulley.
- Steep weathered blue-slate roof with rear eave overhang, exposed oak purlins,
  simple rear mullioned windows, and a corbelled stone chimney.
- Strictly 6 opaque matte PBR materials reusing existing shared textures
  read-only (`mat_alpine_stone.png`, `mat_alpine_plaster.png`,
  `mat_alpine_wood.png`, `mat_abandoned_roof.png` tinted cool weathered slate).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_oldtown_terrace_a.py"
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

ASSET_ID = "pp_oldtown_terrace_a"
FOOT_Z0 = -1.60

SHARED_TEXTURES = {
    "stone": "mat_alpine_stone.png",
    "plaster": "mat_alpine_plaster.png",
    "wood": "mat_alpine_wood.png",
    "slate": "mat_abandoned_roof.png",
}

MAT_STONE = 0
MAT_PLASTER = 1
MAT_TIMBER = 2
MAT_SLATE = 3
MAT_GLASS = 4
MAT_SHUTTER = 5


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (((h >> 16) & 0xFF) / 255.0, ((h >> 8) & 0xFF) / 255.0, (h & 0xFF) / 255.0)


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin_to_srgb(c: float) -> float:
    c = clamp01(c)
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


# Exact 6 spec materials: (name, shared_tex_key_or_None, base_color_factor_hex)
# base_color_factor multiplies baseColorTexture (or supplies flat albedo when untextured).
MATERIAL_DEFS: list[tuple[str, str | None, int]] = [
    ("AshlarStone", "stone", 0xFFFFFF),
    ("ParchmentPlaster", "plaster", 0xFFFFFF),
    ("AgedTimber", "wood", 0xE6D8C8),
    ("SlateRoof", "slate", 0xA4CCFF),
    ("WarmGlass", None, 0xF2D282),
    ("ShutterGreen", None, 0x3E786B),
]


def ao_col(
    v: float,
    r_mul: float = 1.0,
    g_mul: float = 1.0,
    b_mul: float = 1.0,
) -> tuple[float, float, float, float]:
    """Smooth sRGB AO vertex colour kept >= 0.62 sRGB (linear >= 0.34 >= 0.27)."""
    v = max(0.64, min(1.0, v))
    return (
        max(0.60, clamp01(v * r_mul)),
        max(0.60, clamp01(v * g_mul)),
        max(0.60, clamp01(v * b_mul)),
        1.0,
    )


def load_shared_textures() -> dict[str, str]:
    out: dict[str, str] = {}
    for k, fname in SHARED_TEXTURES.items():
        p = os.path.join(TEX_DIR, fname)
        if not os.path.isfile(p):
            raise FileNotFoundError(f"Missing shared texture: {p}")
        out[k] = p
    return out


def _build_material_nodes(
    mat: bpy.types.Material,
    tex_path: str | None,
    factor_hex: int,
    apply_tex_factor_in_shader: bool,
    img_cache: dict[str, bpy.types.Image],
) -> None:
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

    vcol = nt.nodes.new("ShaderNodeVertexColor")
    vcol.layer_name = "Col"

    if tex_path is not None:
        tex_n = nt.nodes.new("ShaderNodeTexImage")
        if tex_path not in img_cache:
            img = bpy.data.images.load(tex_path, check_existing=True)
            img.colorspace_settings.name = "sRGB"
            img_cache[tex_path] = img
        tex_n.image = img_cache[tex_path]

        if apply_tex_factor_in_shader and factor_hex != 0xFFFFFF:
            rgb = nt.nodes.new("ShaderNodeRGB")
            rgb.outputs["Color"].default_value = hex_lin_rgba(factor_hex)
            mix1 = nt.nodes.new("ShaderNodeMix")
            mix1.data_type = "RGBA"
            mix1.blend_type = "MULTIPLY"
            mix1.inputs["Factor"].default_value = 1.0
            nt.links.new(tex_n.outputs["Color"], mix1.inputs["A"])
            nt.links.new(rgb.outputs["Color"], mix1.inputs["B"])

            mix2 = nt.nodes.new("ShaderNodeMix")
            mix2.data_type = "RGBA"
            mix2.blend_type = "MULTIPLY"
            mix2.inputs["Factor"].default_value = 1.0
            nt.links.new(mix1.outputs["Result"], mix2.inputs["A"])
            nt.links.new(vcol.outputs["Color"], mix2.inputs["B"])
            nt.links.new(mix2.outputs["Result"], bsdf.inputs["Base Color"])
        else:
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0
            nt.links.new(tex_n.outputs["Color"], mix.inputs["A"])
            nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
            nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    else:
        rgb = nt.nodes.new("ShaderNodeRGB")
        rgb.outputs["Color"].default_value = hex_lin_rgba(factor_hex)
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        nt.links.new(rgb.outputs["Color"], mix.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])


def make_materials(
    tex_paths: dict[str, str],
    apply_tex_factor_in_shader: bool = False,
) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    img_cache: dict[str, bpy.types.Image] = {}
    for name, tex_key, factor_hex in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=name)
        mat.use_backface_culling = True
        tp = tex_paths[tex_key] if tex_key is not None else None
        _build_material_nodes(mat, tp, factor_hex, apply_tex_factor_in_shader, img_cache)
        mats.append(mat)
    return mats


def configure_materials_for_preview(
    mats: list[bpy.types.Material], tex_paths: dict[str, str]
) -> None:
    """Wire baseColorFactor tint into textured Cycles shaders so preview matches Godot."""
    img_cache: dict[str, bpy.types.Image] = {}
    for mat, (_name, tex_key, factor_hex) in zip(mats, MATERIAL_DEFS):
        tp = tex_paths[tex_key] if tex_key is not None else None
        _build_material_nodes(mat, tp, factor_hex, True, img_cache)


# ---------------------------------------------------------------------------
# Strictly outward-wound closed manifold BMesh helpers
# ---------------------------------------------------------------------------


def _auto_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_STONE:
        # World-aligned running ashlar courses (5 courses per ~2.1 m vertical)
        if az >= ax and az >= ay:
            return (p.x / 2.2, p.y / 2.2)
        return ((p.x if ay >= ax else p.y) / 2.2, p.z / 2.0)
    if mat_idx == MAT_SLATE:
        # True-scale horizontal slate shingle courses running up the X-sloped roof
        if az >= 0.35 and ax >= 0.35:
            # Distance up the slope from eave (|x|=3.0, z=8.25) toward ridge (|x|=0.0)
            slope_s = math.hypot(max(0.0, 3.00 - abs(p.x)), max(0.0, p.z - 8.25))
            return (p.y / 2.2, slope_s / 2.2)
        if az >= ax and az >= ay:
            return (p.y / 2.2, p.x / 2.2)
        return ((p.x if ay >= ax else p.y) / 2.2, p.z / 2.2)
    if mat_idx == MAT_TIMBER:
        if az >= ax and az >= ay:
            return (p.x / 1.1, p.y / 1.1)
        return ((p.x if ay >= ax else p.y) / 1.0, p.z / 1.6)
    # Plaster & flat accents
    if az >= ax and az >= ay:
        return (p.x / 2.8, p.y / 2.8)
    return ((p.x if ay >= ax else p.y) / 2.8, p.z / 2.8)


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
    cs = [c_bot, c_bot, c_bot, c_bot, c_top, c_top, c_top, c_top]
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
    """Closed manifold prism extruded along Y from a convex XZ polygon."""
    n = len(ring_xz)
    zmin = min(z for _, z in ring_xz)
    zmax = max(z for _, z in ring_xz)
    dz = max(1e-5, zmax - zmin)

    def _col(z: float) -> tuple[float, float, float, float]:
        t = clamp01((z - zmin) / dz)
        return tuple(c_bot[k] + (c_top[k] - c_bot[k]) * t for k in range(4))

    v0 = [bm.verts.new(Vector((x, y0, z))) for x, z in ring_xz]
    v1 = [bm.verts.new(Vector((x, y1, z))) for x, z in ring_xz]
    c_ring = [_col(z) for _, z in ring_xz]
    cx = sum(x for x, _ in ring_xz) / n
    cz = sum(z for _, z in ring_xz) / n

    add_face(bm, uv, col, list(reversed(v0)), Vector((0, -1, 0)), mat_idx, list(reversed(c_ring)))
    add_face(bm, uv, col, v1, Vector((0, 1, 0)), mat_idx, c_ring)
    for i in range(n):
        j = (i + 1) % n
        mx = 0.5 * (ring_xz[i][0] + ring_xz[j][0])
        mz = 0.5 * (ring_xz[i][1] + ring_xz[j][1])
        dx = ring_xz[j][0] - ring_xz[i][0]
        dz_e = ring_xz[j][1] - ring_xz[i][1]
        out_n = Vector((dz_e, 0.0, -dx))
        if out_n.dot(Vector((mx - cx, 0.0, mz - cz))) < 0.0:
            out_n = -out_n
        add_face(
            bm, uv, col,
            [v0[i], v0[j], v1[j], v1[i]],
            out_n, mat_idx,
            [c_ring[i], c_ring[j], c_ring[j], c_ring[i]],
        )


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


def add_pulley_wheel(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    cy: float,
    cz: float,
    radius: float,
    half_thick: float,
    segs: int,
    mat_idx: int,
    c_lo: tuple[float, float, float, float],
    c_hi: tuple[float, float, float, float],
) -> None:
    """Closed manifold pulley wheel whose axle runs along X (wheel lies in YZ plane)."""
    x0, x1 = cx - half_thick, cx + half_thick
    ring0 = [
        bm.verts.new(Vector((x0, cy + radius * math.cos(2 * math.pi * i / segs), cz + radius * math.sin(2 * math.pi * i / segs))))
        for i in range(segs)
    ]
    ring1 = [
        bm.verts.new(Vector((x1, cy + radius * math.cos(2 * math.pi * i / segs), cz + radius * math.sin(2 * math.pi * i / segs))))
        for i in range(segs)
    ]
    c0 = bm.verts.new(Vector((x0, cy, cz)))
    c1 = bm.verts.new(Vector((x1, cy, cz)))
    for i in range(segs):
        j = (i + 1) % segs
        a = 2 * math.pi * (i + 0.5) / segs
        out_rad = Vector((0.0, math.cos(a), math.sin(a)))
        add_face(bm, uv, col, [ring0[i], ring0[j], ring1[j], ring1[i]], out_rad, mat_idx, [c_lo, c_lo, c_hi, c_hi])
        add_face(bm, uv, col, [c0, ring0[j], ring0[i]], Vector((-1, 0, 0)), mat_idx, [c_lo, c_lo, c_lo])
        add_face(bm, uv, col, [c1, ring1[i], ring1[j]], Vector((1, 0, 0)), mat_idx, [c_hi, c_hi, c_hi])


# ---------------------------------------------------------------------------
# Architectural component builders
# ---------------------------------------------------------------------------


def add_arched_door_spandrel(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    half_span: float,
    y_front: float,
    y_back: float,
    z_spring: float,
    z_top: float,
    arch_rise: float,
    segs: int = 8,
) -> None:
    """Closed manifold arched stone doorway spandrel with alternating proud
    dressed voussoirs and a stepped chamfered keystone (facing -Y)."""
    c_bot = ao_col(0.84, 0.98, 0.99, 1.02)
    c_top = ao_col(0.96, 1.00, 1.00, 1.00)
    c_sof_f = ao_col(0.76, 0.95, 0.97, 1.02)
    c_sof_b = ao_col(0.68, 0.93, 0.96, 1.03)

    pts_f = []
    pts_b = []
    for i in range(segs + 1):
        th = math.pi * i / segs
        x = cx + math.cos(th) * half_span
        z = z_spring + math.sin(th) * arch_rise
        pts_f.append(Vector((x, y_front, z)))
        pts_b.append(Vector((x, y_back, z)))

    # Build each spandrel wedge as its own closed prism to guarantee 0 inverted shells
    for i in range(segs):
        p0f, p1f = pts_f[i], pts_f[i + 1]
        p0b, p1b = pts_b[i], pts_b[i + 1]
        ring = [
            (p0f.x, p0f.z),
            (p0f.x, z_top),
            (p1f.x, z_top),
            (p1f.x, p1f.z),
        ]
        # Ensure non-degenerate
        if abs(p1f.x - p0f.x) > 1e-4:
            add_extruded_poly_y(bm, uv, col, ring, y_front, y_back, MAT_STONE, c_sof_b, c_top)

        # Alternating proud dressed voussoir block around arch ring
        th0 = math.pi * i / segs
        th1 = math.pi * (i + 1) / segs
        rim_t = 0.17 if (i % 2 == 0) else 0.13
        rim_p = 0.065 if (i % 2 == 0) else 0.045
        c_v_lo = ao_col(0.90) if (i % 2 == 0) else ao_col(0.84)
        c_v_hi = ao_col(0.99) if (i % 2 == 0) else ao_col(0.93)
        o0 = (cx + math.cos(th0) * (half_span + rim_t), z_spring + math.sin(th0) * (arch_rise + rim_t))
        o1 = (cx + math.cos(th1) * (half_span + rim_t), z_spring + math.sin(th1) * (arch_rise + rim_t))
        vring = [(p0f.x, p0f.z), o0, o1, (p1f.x, p1f.z)]
        add_extruded_poly_y(bm, uv, col, vring, y_front - rim_p, y_front + 0.02, MAT_STONE, c_v_lo, c_v_hi)

    # Stepped chamfered granite keystone at crown
    add_frustum(
        bm, uv, col,
        cx - 0.10, cx + 0.10, y_front - 0.10, y_front + 0.02, z_spring + arch_rise - 0.04,
        cx - 0.16, cx + 0.16, y_front - 0.12, y_front + 0.02, z_spring + arch_rise + 0.22,
        MAT_STONE, ao_col(0.88), ao_col(1.00),
    )


def add_front_window(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    y_wall: float,
    cz: float,
    width: float,
    height: float,
    mullions_v: int = 1,
    mullions_h: int = 2,
    with_shutters: bool = True,
    with_flowerbox: bool = False,
) -> None:
    """Front-facing (-Y) mullioned alpine townhouse window with oak casing,
    warm candlelit panes, optional alpine-green shutters & geranium flower box.
    All projections stay strictly within Y >= -4.30."""
    hw = width * 0.5
    hh = height * 0.5
    c_wd_lo = ao_col(0.80, 0.99, 0.95, 0.89)
    c_wd_hi = ao_col(0.95, 1.00, 0.97, 0.92)
    c_gl_lo = ao_col(0.88, 0.98, 0.96, 0.92)
    c_gl_hi = ao_col(1.00, 1.00, 0.99, 0.96)
    c_sh_lo = ao_col(0.82, 0.97, 1.00, 0.99)
    c_sh_hi = ao_col(0.98, 0.99, 1.00, 1.00)

    # Warm glass pane slightly proud of plaster (embedded 2 cm into wall)
    add_box(bm, uv, col, cx - hw, cx + hw, y_wall - 0.025, y_wall + 0.02, cz - hh, cz + hh, MAT_GLASS, c_gl_lo, c_gl_hi)

    # Chunky oak surround (lintel header, projecting sill, left/right jambs)
    ft = 0.095
    add_box(bm, uv, col, cx - hw - ft - 0.02, cx + hw + ft + 0.02, y_wall - 0.075, y_wall + 0.02, cz + hh - 0.01, cz + hh + ft, MAT_TIMBER, c_wd_lo, c_wd_hi)
    sill_y0 = max(-4.29, y_wall - 0.11)
    add_box(bm, uv, col, cx - hw - ft - 0.05, cx + hw + ft + 0.05, sill_y0, y_wall + 0.02, cz - hh - ft, cz - hh + 0.02, MAT_TIMBER, c_wd_lo, c_wd_hi)
    add_box(bm, uv, col, cx - hw - ft, cx - hw + 0.01, y_wall - 0.065, y_wall + 0.02, cz - hh, cz + hh, MAT_TIMBER, c_wd_lo, c_wd_hi)
    add_box(bm, uv, col, cx + hw - 0.01, cx + hw + ft, y_wall - 0.065, y_wall + 0.02, cz - hh, cz + hh, MAT_TIMBER, c_wd_lo, c_wd_hi)

    # Crisp mullions
    mb = 0.032
    for i in range(1, mullions_v + 1):
        ux = cx - hw + width * (i / (mullions_v + 1))
        add_box(bm, uv, col, ux - mb, ux + mb, y_wall - 0.05, y_wall - 0.01, cz - hh, cz + hh, MAT_TIMBER, c_wd_lo, c_wd_hi)
    for j in range(1, mullions_h + 1):
        uz = cz - hh + height * (j / (mullions_h + 1))
        add_box(bm, uv, col, cx - hw, cx + hw, y_wall - 0.05, y_wall - 0.01, uz - mb, uz + mb, MAT_TIMBER, c_wd_lo, c_wd_hi)

    if with_shutters:
        sw = min(0.42, hw * 0.80)
        for s in (-1.0, 1.0):
            sx0 = cx + (hw + ft) if s > 0 else cx - (hw + ft + sw)
            sx1 = cx + (hw + ft + sw) if s > 0 else cx - (hw + ft)
            # Shutter board + subtle raised cross-battens for crisp shadow read
            add_box(bm, uv, col, sx0, sx1, y_wall - 0.065, y_wall - 0.005, cz - hh - 0.02, cz + hh + 0.02, MAT_SHUTTER, c_sh_lo, c_sh_hi)
            # Mid horizontal rail accent on shutter
            add_box(bm, uv, col, sx0 + 0.03, sx1 - 0.03, y_wall - 0.08, y_wall - 0.055, cz - 0.045, cz + 0.045, MAT_SHUTTER, ao_col(0.76), ao_col(0.92))

    if with_flowerbox:
        # Timber flower trough tucked cleanly against sill, projecting to Y = -4.30 max
        fb_y0 = max(-4.30, y_wall - 0.14)
        fb_y1 = y_wall + 0.01
        fb_z0 = cz - hh - 0.27
        fb_z1 = cz - hh - 0.05
        add_frustum(
            bm, uv, col,
            cx - hw - 0.02, cx + hw + 0.02, fb_y0 + 0.03, fb_y1, fb_z0,
            cx - hw - 0.06, cx + hw + 0.06, fb_y0, fb_y1, fb_z1,
            MAT_TIMBER, c_wd_lo, c_wd_hi,
        )
        # Lush trailing alpine-green foliage cushions (ShutterGreen with warmer sunny lift)
        c_fol_lo = ao_col(0.78, 0.94, 1.00, 0.84)
        c_fol_hi = ao_col(0.98, 0.98, 1.00, 0.86)
        # Coral-terracotta geranium bloom clusters via WarmGlass + safe linear >= 0.27 tint
        # sRGB (0.94, 0.57, 0.56) -> linear (0.87, 0.285, 0.275) >= 0.27!
        c_fl_lo = (0.86, 0.57, 0.56, 1.0)
        c_fl_hi = (0.98, 0.59, 0.57, 1.0)
        n_clumps = 4
        span = max(0.30, width - 0.22)
        for k in range(n_clumps):
            fx = cx - span * 0.5 + k * (span / (n_clumps - 1))
            fz_top = fb_z1 + 0.15 + 0.04 * (k % 2)
            # Foliage cushion
            add_frustum(
                bm, uv, col,
                fx - 0.16, fx + 0.16, max(-4.30, fb_y0 - 0.005), y_wall - 0.01, fb_z1 - 0.03,
                fx - 0.13, fx + 0.13, max(-4.29, fb_y0 + 0.01), y_wall - 0.02, fz_top,
                MAT_SHUTTER, c_fol_lo, c_fol_hi,
            )
            # Geranium bloom tuft perched atop cushion
            add_frustum(
                bm, uv, col,
                fx - 0.095, fx + 0.095, max(-4.30, fb_y0), y_wall - 0.025, fz_top - 0.03,
                fx - 0.07, fx + 0.07, max(-4.29, fb_y0 + 0.015), y_wall - 0.035, fz_top + 0.095 + 0.025 * ((k + 1) % 2),
                MAT_GLASS, c_fl_lo, c_fl_hi,
            )


def add_rear_window(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    y_wall: float,
    cz: float,
    width: float,
    height: float,
) -> None:
    """Simple, lean rear (+Y) mullioned townhouse window (staying within Y <= +4.12)."""
    hw = width * 0.5
    hh = height * 0.5
    c_wd_lo = ao_col(0.80, 0.98, 0.94, 0.88)
    c_wd_hi = ao_col(0.94, 1.00, 0.96, 0.91)
    c_gl_lo = ao_col(0.84, 0.96, 0.95, 0.92)
    c_gl_hi = ao_col(0.96, 0.99, 0.98, 0.95)

    # Glass pane
    add_box(bm, uv, col, cx - hw, cx + hw, y_wall - 0.02, y_wall + 0.025, cz - hh, cz + hh, MAT_GLASS, c_gl_lo, c_gl_hi)
    # Simple timber casing + sill
    ft = 0.085
    add_box(bm, uv, col, cx - hw - ft, cx + hw + ft, y_wall - 0.02, y_wall + 0.065, cz + hh - 0.01, cz + hh + ft, MAT_TIMBER, c_wd_lo, c_wd_hi)
    add_box(bm, uv, col, cx - hw - ft - 0.04, cx + hw + ft + 0.04, y_wall - 0.02, y_wall + 0.11, cz - hh - ft, cz - hh + 0.015, MAT_TIMBER, c_wd_lo, c_wd_hi)
    add_box(bm, uv, col, cx - hw - ft, cx - hw + 0.01, y_wall - 0.02, y_wall + 0.06, cz - hh, cz + hh, MAT_TIMBER, c_wd_lo, c_wd_hi)
    add_box(bm, uv, col, cx + hw - 0.01, cx + hw + ft, y_wall - 0.02, y_wall + 0.06, cz - hh, cz + hh, MAT_TIMBER, c_wd_lo, c_wd_hi)
    # Simple 2x2 cross mullions
    mb = 0.03
    add_box(bm, uv, col, cx - mb, cx + mb, y_wall + 0.01, y_wall + 0.05, cz - hh, cz + hh, MAT_TIMBER, c_wd_lo, c_wd_hi)
    add_box(bm, uv, col, cx - hw, cx + hw, y_wall + 0.01, y_wall + 0.05, cz - mb, cz + mb, MAT_TIMBER, c_wd_lo, c_wd_hi)


def add_jetty_corbel(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    y_wall: float,
    y_tip: float,
    z_bot: float,
    z_top: float,
) -> None:
    """Two-step carved oak jetty bracket supporting the overhanging upper floor."""
    c_b = ao_col(0.74, 0.96, 0.93, 0.88)
    c_m = ao_col(0.84, 0.98, 0.95, 0.90)
    c_t = ao_col(0.94, 1.00, 0.97, 0.92)
    z_mid = z_bot + (z_top - z_bot) * 0.50
    y_mid = y_wall + (y_tip - y_wall) * 0.55
    # Upper full projection corbel head
    add_box(bm, uv, col, cx - 0.095, cx + 0.095, y_tip, y_wall + 0.04, z_mid, z_top, MAT_TIMBER, c_m, c_t)
    # Lower curved/tapered corbel heel
    add_frustum(
        bm, uv, col,
        cx - 0.075, cx + 0.075, y_wall - 0.06, y_wall + 0.04, z_bot,
        cx - 0.095, cx + 0.095, y_mid, y_wall + 0.04, z_mid,
        MAT_TIMBER, c_b, c_m,
    )


# ---------------------------------------------------------------------------
# Main townhouse builder (`pp_oldtown_terrace_a`)
# ---------------------------------------------------------------------------


def build_oldtown_terrace_a(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Palette AO tones
    c_st_deep = ao_col(0.70, 0.95, 0.98, 1.02)
    c_st_lo = ao_col(0.82, 0.97, 0.99, 1.01)
    c_st_hi = ao_col(0.97, 1.00, 1.00, 1.00)

    c_pl_lo = ao_col(0.88, 1.00, 0.99, 0.95)
    c_pl_hi = ao_col(0.99, 1.00, 1.00, 0.97)
    c_pl_shade = ao_col(0.82, 0.98, 0.98, 0.96)

    c_wd_lo = ao_col(0.78, 0.98, 0.95, 0.89)
    c_wd_hi = ao_col(0.95, 1.00, 0.97, 0.92)

    c_sl_lo = ao_col(0.82, 0.96, 0.98, 1.02)
    c_sl_hi = ao_col(0.99, 0.99, 1.00, 1.01)

    # Strict architectural envelope:
    # X in [-3.00, +3.00] (nothing ever exceeds +-3.00!)
    # Main body Y in [-4.00, +4.00]; projections strictly in [-4.30, +4.30]
    # Height Z in [-1.60, +11.80]
    bx = 3.00
    by = 4.00
    z_plinth = 0.44
    z_gf = 3.20
    z_f2 = 5.95
    z_f3 = 8.35
    z_eave = 8.25
    z_ridge = 11.02

    # =========================================================================
    # 1. BURIED GRANITE FOOTING & RUSTICATED PLINTH (Z = -1.60 .. +0.54 m)
    # =========================================================================
    # Solid buried footing below Z = 0.0 (flush at X = +-3.00, Y = +-4.00)
    add_box(bm, uv, col, -bx, bx, -by, by, FOOT_Z0, 0.00, MAT_STONE, c_st_deep, c_st_lo)
    # Above-ground front & rear rusticated plinth band (flush at X = +-3.00!)
    add_box(bm, uv, col, -bx, bx, -by - 0.06, -by + 0.02, 0.00, z_plinth, MAT_STONE, c_st_lo, c_st_hi)
    add_frustum(
        bm, uv, col,
        -bx, bx, -by - 0.06, -by + 0.02, z_plinth,
        -bx, bx, -by, -by + 0.02, z_plinth + 0.10,
        MAT_STONE, c_st_lo, c_st_hi,
    )
    add_box(bm, uv, col, -bx, bx, by - 0.02, by + 0.05, 0.00, z_plinth, MAT_STONE, c_st_lo, c_st_hi)

    # =========================================================================
    # 2. GROUND FLOOR — RUSTICATED GRANITE, ARCHED DOORWAY & BAY WINDOW
    # =========================================================================
    door_cx = -1.55
    door_hs = 0.72
    door_x0 = door_cx - door_hs  # -2.27
    door_x1 = door_cx + door_hs  # -0.83
    door_y_back = -3.60
    door_z_spring = 1.98
    door_arch_rise = 0.68

    # Main solid ground-floor granite core behind doorway recess (Y = -3.60..+4.00)
    add_box(bm, uv, col, -bx, bx, door_y_back, by, 0.00, z_gf, MAT_STONE, c_st_lo, c_st_hi)
    # Left stone pier flanking doorway (X = -3.00..-2.27, Y = -4.00..-3.60)
    add_box(bm, uv, col, -bx, door_x0, -by, door_y_back, 0.00, z_gf, MAT_STONE, c_st_lo, c_st_hi)
    # Right ground-floor stone wall next to doorway (X = -0.83..+3.00, Y = -4.00..-3.60)
    add_box(bm, uv, col, door_x1, bx, -by, door_y_back, 0.00, z_gf, MAT_STONE, c_st_lo, c_st_hi)

    # Arched doorway spandrel + alternating dressed voussoirs + keystone (Z = 1.98..3.20)
    add_arched_door_spandrel(
        bm, uv, col,
        cx=door_cx, half_span=door_hs,
        y_front=-by, y_back=door_y_back,
        z_spring=door_z_spring, z_top=z_gf,
        arch_rise=door_arch_rise, segs=8,
    )
    # Molded stone impost blocks at arch springing
    for sx_i in (door_x0, door_x1):
        ix0 = sx_i - 0.12 if sx_i < door_cx else sx_i - 0.02
        ix1 = sx_i + 0.02 if sx_i < door_cx else sx_i + 0.12
        add_box(bm, uv, col, ix0, ix1, -by - 0.05, door_y_back + 0.02, door_z_spring - 0.12, door_z_spring + 0.03, MAT_STONE, c_st_lo, c_st_hi)

    # Recessed arched oak doorway & warm fanlight inside vestibule (Y = -3.66..-3.58)
    z_step_top = 0.34
    # Door frame jambs & transom
    add_box(bm, uv, col, door_x0, door_x0 + 0.11, door_y_back - 0.08, door_y_back + 0.02, z_step_top, door_z_spring + 0.06, MAT_TIMBER, c_wd_lo, c_wd_hi)
    add_box(bm, uv, col, door_x1 - 0.11, door_x1, door_y_back - 0.08, door_y_back + 0.02, z_step_top, door_z_spring + 0.06, MAT_TIMBER, c_wd_lo, c_wd_hi)
    add_box(bm, uv, col, door_x0, door_x1, door_y_back - 0.10, door_y_back + 0.02, door_z_spring - 0.02, door_z_spring + 0.09, MAT_TIMBER, c_wd_lo, c_wd_hi)
    # Planked oak door leaf with raised cross-rails
    add_box(bm, uv, col, door_x0 + 0.10, door_x1 - 0.10, door_y_back - 0.05, door_y_back + 0.01, z_step_top, door_z_spring, MAT_TIMBER, c_wd_lo, c_wd_hi)
    for rz in (0.62, 1.24, 1.78):
        add_box(bm, uv, col, door_x0 + 0.14, door_x1 - 0.14, door_y_back - 0.08, door_y_back - 0.04, rz, rz + 0.10, MAT_TIMBER, ao_col(0.74), ao_col(0.88))
    # Warm-lit semi-circular fanlight transom above door (faceted polygon matching arch)
    fan_ring = [(door_x0 + 0.06, door_z_spring + 0.07)]
    for fi in range(7):
        th = math.pi * (1.0 - fi / 6.0)
        fan_ring.append((door_cx + math.cos(th) * (door_hs - 0.06), door_z_spring + 0.04 + math.sin(th) * (door_arch_rise - 0.06)))
    fan_ring.append((door_x1 - 0.06, door_z_spring + 0.07))
    add_extruded_poly_y(bm, uv, col, fan_ring, door_y_back - 0.04, door_y_back + 0.01, MAT_GLASS, ao_col(0.90), ao_col(1.00))
    # Radial fanlight mullion spoke
    add_box(bm, uv, col, door_cx - 0.025, door_cx + 0.025, door_y_back - 0.07, door_y_back - 0.02, door_z_spring + 0.07, door_z_spring + door_arch_rise - 0.03, MAT_TIMBER, c_wd_lo, c_wd_hi)

    # Doorway stone landing & buried exterior sub-stairs (Z = +0.34 down to -1.60, Y <= -4.28)
    add_box(bm, uv, col, door_x0 - 0.02, door_x1 + 0.02, -by - 0.02, door_y_back + 0.02, FOOT_Z0, z_step_top, MAT_STONE, c_st_deep, c_st_hi)
    # Outer visible entry step + stepped buried sub-stair risers down to FOOT_Z0
    add_box(bm, uv, col, door_x0 - 0.08, door_x1 + 0.08, -by - 0.28, -by + 0.02, 0.00, 0.17, MAT_STONE, c_st_lo, c_st_hi)
    # Buried sub-stairs continuing cleanly down below Z = 0.0 for slope grounding
    for si in range(4):
        sz1 = 0.00 - si * 0.22
        sz0 = FOOT_Z0 if si == 3 else sz1 - 0.24
        sy0 = -by - 0.28 + si * 0.03
        add_box(bm, uv, col, door_x0 - 0.08, door_x1 + 0.08, sy0, -by + 0.02, sz0, sz1, MAT_STONE, c_st_deep, c_st_lo)
    # Flanking granite step cheek blocks (staying inside Y >= -4.29)
    for cx0, cx1 in ((door_x0 - 0.20, door_x0 - 0.06), (door_x1 + 0.06, door_x1 + 0.20)):
        add_box(bm, uv, col, cx0, cx1, -by - 0.29, -by + 0.02, FOOT_Z0, 0.42, MAT_STONE, c_st_deep, c_st_hi)

    # Front granite corner quoins (flush at X = +-3.00, proud only on -Y face)
    for qx_side in (-1.0, 1.0):
        for qi in range(5):
            qz0 = 0.56 + qi * 0.50
            qw = 0.46 if qi % 2 == 0 else 0.32
            x0 = -bx if qx_side < 0 else bx - qw
            x1 = -bx + qw if qx_side < 0 else bx
            add_box(bm, uv, col, x0, x1, -by - 0.045, -by + 0.02, qz0, qz0 + 0.38, MAT_STONE, c_st_lo, c_st_hi)

    # Right Ground-Floor Bay Window (X = +0.20..+2.50, projecting to Y = -4.28)
    bay_x0, bay_x1 = 0.22, 2.48
    bay_y0 = -4.28
    # Molded granite corbelled sill apron under bay window (Z = 0.86..1.18)
    add_frustum(
        bm, uv, col,
        bay_x0 + 0.14, bay_x1 - 0.14, -by - 0.04, -by + 0.02, 0.86,
        bay_x0 - 0.06, bay_x1 + 0.06, bay_y0 - 0.01, -by + 0.02, 1.18,
        MAT_STONE, c_st_lo, c_st_hi,
    )
    # Bay window timber box & 3-part warm paned glazing (Z = 1.18..2.62)
    add_box(bm, uv, col, bay_x0 + 0.04, bay_x1 - 0.04, bay_y0 + 0.04, -by + 0.02, 1.18, 2.60, MAT_GLASS, ao_col(0.88), ao_col(1.00))
    # Outer oak corner posts + 2 inner bay mullions + top/bottom oak rails
    for mx in (bay_x0, bay_x0 + 0.72, bay_x1 - 0.72, bay_x1):
        add_box(bm, uv, col, mx - 0.055, mx + 0.055, bay_y0, -by + 0.02, 1.18, 2.62, MAT_TIMBER, c_wd_lo, c_wd_hi)
    # Transom horizontal bar + lower/upper frame bars
    for mz0, mz1 in ((1.16, 1.27), (1.90, 1.98), (2.54, 2.66)):
        add_box(bm, uv, col, bay_x0 - 0.05, bay_x1 + 0.05, bay_y0 - 0.01, -by + 0.02, mz0, mz1, MAT_TIMBER, c_wd_lo, c_wd_hi)
    # Sloped weathered-slate bay hood cap (Z = 2.66..2.90)
    add_frustum(
        bm, uv, col,
        bay_x0 - 0.08, bay_x1 + 0.08, bay_y0 - 0.01, -by + 0.02, 2.66,
        bay_x0 - 0.02, bay_x1 + 0.02, -by - 0.02, -by + 0.02, 2.90,
        MAT_SLATE, c_sl_lo, c_sl_hi,
    )

    # Rear ground-floor simple service door (with jambs & battens) & window (Y = +4.00)
    add_box(bm, uv, col, -1.92, -0.98, by - 0.02, by + 0.055, 0.00, 2.18, MAT_TIMBER, c_wd_lo, c_wd_hi)
    add_box(bm, uv, col, -2.02, -1.90, by - 0.02, by + 0.085, 0.00, 2.22, MAT_TIMBER, c_wd_lo, c_wd_hi)
    add_box(bm, uv, col, -1.00, -0.88, by - 0.02, by + 0.085, 0.00, 2.22, MAT_TIMBER, c_wd_lo, c_wd_hi)
    for rz in (0.58, 1.48):
        add_box(bm, uv, col, -1.88, -1.02, by + 0.045, by + 0.08, rz, rz + 0.09, MAT_TIMBER, ao_col(0.72), ao_col(0.86))
    add_box(bm, uv, col, -2.08, -0.82, by - 0.02, by + 0.11, 2.20, 2.34, MAT_STONE, c_st_lo, c_st_hi)
    add_rear_window(bm, uv, col, 1.30, by, 1.72, 1.04, 1.16)

    # =========================================================================
    # 3. JETTY CORBELS, BRESSUMMER & UPPER HALF-TIMBER STOREYS (Z = 3.20..8.35)
    # =========================================================================
    y_jet = -4.16  # Jettied upper plaster face (+0.16 m plaster, +0.26 m beam/brackets, +0.30 m flowerboxes)

    # 5 carved oak jetty corbel brackets along front (Z = 2.86..3.22, Y = -4.25..-4.00)
    for jx in (-2.72, -1.36, 0.00, 1.36, 2.72):
        add_jetty_corbel(bm, uv, col, jx, -by, -4.25, 2.86, z_gf + 0.02)

    # Heavy oak jetty bressummer & flush side/rear floor-plate band (Z = 3.20..3.42, X = +-3.00)
    add_box(bm, uv, col, -bx, bx, -4.26, by + 0.06, z_gf, z_gf + 0.22, MAT_TIMBER, c_wd_lo, c_wd_hi)

    # Second floor parchment plaster body (Z = 3.42..5.95, jettied to Y = -4.16, flush X = +-3.00)
    add_box(bm, uv, col, -bx, bx, y_jet, by, z_gf + 0.22, z_f2 - 0.02, MAT_PLASTER, c_pl_lo, c_pl_hi)
    # Molded oak 2nd/3rd floor belt beam (Z = 5.93..6.12, flush X = +-3.00, proud to -4.24 front)
    add_box(bm, uv, col, -bx, bx, -4.24, by + 0.05, z_f2 - 0.02, z_f2 + 0.17, MAT_TIMBER, c_wd_lo, c_wd_hi)

    # Third floor parchment plaster body (Z = 6.12..8.20, jettied to Y = -4.16, flush X = +-3.00)
    add_box(bm, uv, col, -bx, bx, y_jet, by, z_f2 + 0.17, z_f3 - 0.15, MAT_PLASTER, c_pl_lo, c_pl_shade)
    # Eave timber tie-beam & flush party-wall gutter fascia (Z = 8.20..8.36)
    add_box(bm, uv, col, -bx, bx, -4.24, by + 0.06, z_f3 - 0.15, z_f3 + 0.01, MAT_TIMBER, c_wd_lo, c_wd_hi)

    # Front Dark-Oak Half-Timber Framing on 2nd & 3rd Floors (proud Y = -4.22..-4.15, zero X clash!)
    y_ht0, y_ht1 = -4.22, y_jet + 0.02
    # Vertical posts (2nd & 3rd floors): outer corners flush to X = +-3.00, center post at X = 0
    for px0, px1 in ((-bx, -2.83), (-0.09, 0.09), (2.83, bx)):
        add_box(bm, uv, col, px0, px1, y_ht0, y_ht1, z_gf + 0.22, z_f2 - 0.02, MAT_TIMBER, c_wd_lo, c_wd_hi)
        add_box(bm, uv, col, px0, px1, y_ht0, y_ht1, z_f2 + 0.17, z_f3 - 0.15, MAT_TIMBER, c_wd_lo, c_wd_hi)
    # Horizontal sill rails & window-head rails on 2nd & 3rd floors
    for rz0, rz1 in ((4.00, 4.13), (5.66, 5.78), (6.54, 6.66), (8.00, 8.12)):
        add_box(bm, uv, col, -2.84, 2.84, y_ht0 + 0.005, y_ht1, rz0, rz1, MAT_TIMBER, c_wd_lo, c_wd_hi)

    # Diagonal oak braces in apron panels below 2nd-floor windows (classic Colmar/Tyrolean X-and-V)
    y_br = -4.185
    for sx in (-1.0, 1.0):
        # 2nd-floor lower apron chevrons (Z = 3.44..4.02)
        add_oriented_beam(bm, uv, col, Vector((sx * 2.82, y_br, 3.45)), Vector((sx * 2.15, y_br, 4.02)), 0.055, 0.032, MAT_TIMBER, c_wd_lo, c_wd_hi)
        add_oriented_beam(bm, uv, col, Vector((sx * 0.10, y_br, 3.45)), Vector((sx * 0.78, y_br, 4.02)), 0.055, 0.032, MAT_TIMBER, c_wd_lo, c_wd_hi)
        # 3rd-floor corner braces (Z = 6.14..6.56)
        add_oriented_beam(bm, uv, col, Vector((sx * 2.82, y_br, 6.14)), Vector((sx * 2.25, y_br, 6.56)), 0.05, 0.032, MAT_TIMBER, c_wd_lo, c_wd_hi)
        add_oriented_beam(bm, uv, col, Vector((sx * 0.10, y_br, 6.14)), Vector((sx * 0.66, y_br, 6.56)), 0.05, 0.032, MAT_TIMBER, c_wd_lo, c_wd_hi)

    # Front 2nd-floor windows (alpine-green shutters + lush geranium flower boxes!)
    for wx in (-1.45, 1.45):
        add_front_window(
            bm, uv, col,
            cx=wx, y_wall=y_jet, cz=4.90,
            width=1.10, height=1.42,
            mullions_v=1, mullions_h=2,
            with_shutters=True, with_flowerbox=True,
        )
    # Front 3rd-floor windows (alpine-green shutters + crisp molded sills)
    for wx in (-1.45, 1.45):
        add_front_window(
            bm, uv, col,
            cx=wx, y_wall=y_jet, cz=7.34,
            width=1.04, height=1.24,
            mullions_v=1, mullions_h=1,
            with_shutters=True, with_flowerbox=False,
        )

    # Rear simple windows on 2nd & 3rd floors (Y = +4.00)
    for wx in (-1.38, 1.38):
        add_rear_window(bm, uv, col, wx, by, 4.88, 1.00, 1.24)
        add_rear_window(bm, uv, col, wx, by, 7.26, 0.96, 1.14)

    # =========================================================================
    # 4. FRONT STEPPED GABLE PARAPET (Z = 8.35..11.80 m) & ATTIC HOIST BEAM
    # =========================================================================
    # Sloped slate-capped drip ledge transitioning 3rd floor (-4.24) -> gable (-3.92)
    y_gb0, y_gb1 = -3.92, -3.56
    add_frustum(
        bm, uv, col,
        -bx, bx, -4.24, y_gb0 + 0.06, z_f3,
        -bx, bx, y_gb0, y_gb0 + 0.06, z_f3 + 0.16,
        MAT_SLATE, c_sl_lo, c_sl_hi,
    )

    # 4-tier Crow-Step Gable Parapet (`Treppengiebel`) crowning at exact Z = 11.80 m
    steps = [
        (3.00, 8.36, 9.10),
        (2.26, 9.10, 9.95),
        (1.52, 9.95, 10.80),
        (0.76, 10.80, 11.68),
    ]
    for idx, (hx, zs0, zs1) in enumerate(steps):
        add_box(bm, uv, col, -hx, hx, y_gb0, y_gb1, zs0, zs1, MAT_PLASTER, c_pl_lo, c_pl_hi)
        # Beveled ashlar granite coping slab on each exposed crow-step shoulder
        if idx < len(steps) - 1:
            next_hx = steps[idx + 1][0]
            for s in (-1.0, 1.0):
                cx0 = s * next_hx - (0.04 if s > 0 else 0.0)
                cx1 = s * hx
                x0, x1 = min(cx0, cx1), max(cx0, cx1)
                x0 = max(-bx, x0)
                x1 = min(bx, x1)
                add_frustum(
                    bm, uv, col,
                    x0, x1, y_gb0 - 0.05, y_gb1 + 0.05, zs1,
                    x0, x1, y_gb0 - 0.01, y_gb1 + 0.01, zs1 + 0.12,
                    MAT_STONE, c_st_lo, c_st_hi,
                )
        else:
            # Top crown coping block reaching exact Z = 11.80 m!
            add_frustum(
                bm, uv, col,
                -hx - 0.05, hx + 0.05, y_gb0 - 0.05, y_gb1 + 0.05, zs1,
                -hx + 0.01, hx - 0.01, y_gb0 - 0.01, y_gb1 + 0.01, 11.80,
                MAT_STONE, c_st_lo, c_st_hi,
            )

    # Half-timber framing across stepped gable face (clean bay around loft shutters!)
    y_gh0, y_gh1 = y_gb0 - 0.05, y_gb0 + 0.02
    # Queen posts flanking the loft window + shutters cleanly at X = +-1.02
    for qx in (-1.02, 1.02):
        add_box(bm, uv, col, qx - 0.07, qx + 0.07, y_gh0, y_gh1, 8.50, 10.78, MAT_TIMBER, c_wd_lo, c_wd_hi)
    # Horizontal collar beams below and above loft window
    add_box(bm, uv, col, -2.24, 2.24, y_gh0, y_gh1, 8.64, 8.76, MAT_TIMBER, c_wd_lo, c_wd_hi)
    add_box(bm, uv, col, -1.50, 1.50, y_gh0, y_gh1, 10.04, 10.17, MAT_TIMBER, c_wd_lo, c_wd_hi)
    # Diagonal gable struts strictly outside the shuttered bay (zero overlap with shutters!)
    for sx in (-1.0, 1.0):
        add_oriented_beam(bm, uv, col, Vector((sx * 2.16, y_gb0 - 0.025, 8.72)), Vector((sx * 1.04, y_gb0 - 0.025, 9.88)), 0.055, 0.032, MAT_TIMBER, c_wd_lo, c_wd_hi)
        add_oriented_beam(bm, uv, col, Vector((sx * 0.72, y_gb0 - 0.025, 10.15)), Vector((sx * 0.12, y_gb0 - 0.025, 11.55)), 0.05, 0.032, MAT_TIMBER, c_wd_lo, c_wd_hi)

    # Central attic loft window / loading hatch with alpine-green shutters
    add_front_window(
        bm, uv, col,
        cx=0.0, y_wall=y_gb0, cz=9.36,
        width=0.84, height=1.10,
        mullions_v=1, mullions_h=1,
        with_shutters=True, with_flowerbox=False,
    )

    # Bold Projecting Oak Attic Hoist Beam & Pulley Wheel (Y = -3.92 -> -4.30, +0.38 m projection!)
    # Clear bright parchment plaster sits directly behind the pulley for crisp 800p readability!
    add_box(bm, uv, col, -0.10, 0.10, -4.30, y_gb0 + 0.08, 10.74, 10.94, MAT_TIMBER, c_wd_lo, c_wd_hi)
    # Small pitched slate protective rain hood over hoist beam
    add_frustum(
        bm, uv, col,
        -0.22, 0.22, -4.30, y_gb0 + 0.04, 10.92,
        -0.06, 0.06, -4.24, y_gb0 + 0.04, 11.08,
        MAT_SLATE, c_sl_lo, c_sl_hi,
    )
    # Angled oak knee brace under hoist beam
    add_oriented_beam(bm, uv, col, Vector((0.0, y_gb0 + 0.02, 10.22)), Vector((0.0, -4.20, 10.76)), 0.055, 0.055, MAT_TIMBER, c_wd_lo, c_wd_hi)
    # Pulley cheek bracket + turned oak pulley wheel hanging cleanly at Y = -4.20
    add_box(bm, uv, col, -0.055, 0.055, -4.25, -4.16, 10.44, 10.75, MAT_TIMBER, ao_col(0.72), ao_col(0.84))
    add_pulley_wheel(bm, uv, col, 0.0, -4.20, 10.48, 0.095, 0.038, 10, MAT_TIMBER, ao_col(0.76), ao_col(0.94))

    # =========================================================================
    # 5. STEEP WEATHERED SLATE ROOF, REAR GABLE, PURLINS & STONE CHIMNEY
    # =========================================================================
    # Solid rear plaster gable triangle tucked inside roof slab (Y = y_gb1..+4.00)
    rear_gable_ring = [(-bx, z_eave), (bx, z_eave), (0.0, z_ridge - 0.12)]
    add_extruded_poly_y(bm, uv, col, rear_gable_ring, y_gb1, by, MAT_PLASTER, c_pl_lo, c_pl_hi)

    # Rear simple attic window + timber collar beam
    add_box(bm, uv, col, -1.95, 1.95, by - 0.02, by + 0.05, 8.85, 8.97, MAT_TIMBER, c_wd_lo, c_wd_hi)
    add_rear_window(bm, uv, col, 0.0, by, 9.42, 0.78, 0.86)

    # Steep weathered blue-slate roof slopes (Y = -3.60..+4.26, X strictly [-3.00, +3.00]!)
    y_rf0 = -3.60
    y_rf1 = 4.26
    rt = 0.24
    # Left slope (-X = -3.00 -> ridge 0.0)
    ring_sl_l = [
        (0.0, z_ridge + rt),
        (-bx, z_eave + rt * 0.90),
        (-bx, z_eave - 0.04),
        (0.0, z_ridge - 0.06),
    ]
    add_extruded_poly_y(bm, uv, col, ring_sl_l, y_rf0, y_rf1, MAT_SLATE, c_sl_lo, c_sl_hi)
    # Right slope (ridge 0.0 -> +X = +3.00)
    ring_sl_r = [
        (bx, z_eave + rt * 0.90),
        (0.0, z_ridge + rt),
        (0.0, z_ridge - 0.06),
        (bx, z_eave - 0.04),
    ]
    add_extruded_poly_y(bm, uv, col, ring_sl_r, y_rf0, y_rf1, MAT_SLATE, c_sl_lo, c_sl_hi)
    # Raised ridge cap beam along top of slate roof (top at 11.30 < 11.80 gable crown!)
    add_frustum(
        bm, uv, col,
        -0.14, 0.14, y_rf0, y_rf1 + 0.02, z_ridge + 0.10,
        -0.08, 0.08, y_rf0, y_rf1 + 0.02, z_ridge + 0.28,
        MAT_SLATE, c_sl_lo, c_sl_hi,
    )
    # Rear exposed oak purlin ends under rear gable overhang (Y = 3.96..4.24)
    for px, pz in ((-2.00, 9.10), (-1.00, 10.02), (0.0, 10.92), (1.00, 10.02), (2.00, 9.10)):
        add_box(bm, uv, col, px - 0.08, px + 0.08, by - 0.04, 4.24, pz - 0.12, pz + 0.06, MAT_TIMBER, c_wd_lo, c_wd_hi)

    # Stout Corbelled Ashlar Chimney on Right-Rear Slope (cleanly below 11.80 gable crown!)
    ch_x0, ch_x1 = 1.66, 2.38
    ch_y0, ch_y1 = 1.45, 2.17
    add_box(bm, uv, col, ch_x0, ch_x1, ch_y0, ch_y1, 8.60, 10.98, MAT_STONE, c_st_lo, c_st_hi)
    add_frustum(
        bm, uv, col,
        ch_x0 - 0.02, ch_x1 + 0.02, ch_y0 - 0.02, ch_y1 + 0.02, 10.98,
        ch_x0 - 0.09, ch_x1 + 0.09, ch_y0 - 0.09, ch_y1 + 0.09, 11.12,
        MAT_STONE, c_st_lo, c_st_hi,
    )
    add_frustum(
        bm, uv, col,
        ch_x0 - 0.09, ch_x1 + 0.09, ch_y0 - 0.09, ch_y1 + 0.09, 11.12,
        ch_x0, ch_x1, ch_y0, ch_y1, 11.24,
        MAT_STONE, ao_col(0.92), ao_col(1.00),
    )

    # Finalize mesh with default smooth shading + 46° EDGE_SPLIT
    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    for m in mats:
        mesh.materials.append(m)
    mesh.update()

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)

    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(46.0)
    mod.use_edge_sharp = True
    return obj


# ---------------------------------------------------------------------------
# glTF export, sanitization & strict verification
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
        export_attributes=True,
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

    # Deduplicate image URIs, force ../textures/<name>.png, clean any stray copies
    images = data.get("images", [])
    uri_to_idx: dict[str, int] = {}
    remap: dict[int, int] = {}
    new_images = []
    for i, img in enumerate(images):
        old_uri = img.get("uri", "")
        base = os.path.basename(old_uri)
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        rel = f"../textures/{base}"
        if rel not in uri_to_idx:
            uri_to_idx[rel] = len(new_images)
            new_img = dict(img)
            new_img["uri"] = rel
            new_img["name"] = base
            new_img.pop("bufferView", None)
            new_img.pop("mimeType", None)
            new_images.append(new_img)
        remap[i] = uri_to_idx[rel]
    if images:
        data["images"] = new_images
        for tex in data.get("textures", []):
            if "source" in tex and tex["source"] in remap:
                tex["source"] = remap[tex["source"]]

    # Force exact opaque matte PBR + explicit baseColorFactor
    mat_factor_map = {name: hex_lin_rgba(fhex) for name, _tk, fhex in MATERIAL_DEFS}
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
        if mname in mat_factor_map:
            pbr["baseColorFactor"] = [round(v, 5) for v in mat_factor_map[mname]]
        ext = m.setdefault("extensions", {})
        ext["KHR_materials_specular"] = {"specularFactor": 0.0}

    # Drop any node transforms and any stray COLOR_1
    for node in data.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

    for mesh in data.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim.get("attributes", {})
            attrs.pop("COLOR_1", None)

    with open(gltf_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def verify_gltf(gltf_path: str) -> dict:
    with open(gltf_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    bin_path = os.path.join(os.path.dirname(gltf_path), data["buffers"][0]["uri"])
    with open(bin_path, "rb") as f:
        buf = f.read()

    for node in data.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"Unexpected node transform '{k}'"

    for img in data.get("images", []):
        uri = img.get("uri", "")
        assert uri.startswith("../textures/"), f"Unexpected image URI '{uri}'"
        tex_file = os.path.normpath(os.path.join(MODELS_DIR, uri))
        assert os.path.isfile(tex_file), f"Missing texture file '{tex_file}'"

    mats_json = data.get("materials", [])
    assert len(mats_json) <= 6, f"Too many materials: {len(mats_json)} > 6"
    for m in mats_json:
        pbr = m["pbrMetallicRoughness"]
        assert m.get("alphaMode") == "OPAQUE"
        assert m.get("doubleSided") is False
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

    for mesh in data["meshes"]:
        for prim in mesh["primitives"]:
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"
            assert "COLOR_0" in attrs, "missing COLOR_0"
            assert "COLOR_1" not in attrs, "unexpected COLOR_1"
            pos = read_acc(attrs["POSITION"])
            all_pos.append(pos)
            idx = read_acc(prim["indices"]).ravel()
            ptris = len(idx) // 3
            tris += ptris
            mname = mats_json[prim["material"]]["name"]
            per_mat_tris[mname] = per_mat_tris.get(mname, 0) + ptris

            c0 = read_acc(attrs["COLOR_0"])[:, :3]
            min_c0 = min(min_c0, float(c0.min()))
            max_c0 = max(max_c0, float(c0.max()))

            # Check shell signed volumes by quantized vertex connectivity
            qpos = [tuple(np.round(p * 10000.0).astype(int)) for p in pos]
            tlist = idx.reshape(-1, 3)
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

    cat = np.vstack(all_pos)
    aabb_min = [round(float(v), 4) for v in cat.min(axis=0)]
    aabb_max = [round(float(v), 4) for v in cat.max(axis=0)]
    aabb_size = [round(aabb_max[i] - aabb_min[i], 4) for i in range(3)]

    assert aabb_min[0] >= -3.001 and aabb_max[0] <= 3.001, f"X bounds exceeded ±3.0: [{aabb_min[0]}, {aabb_max[0]}]"
    assert aabb_min[2] >= -4.301 and aabb_max[2] <= 4.301, f"glTF Z bounds exceeded ±4.3: [{aabb_min[2]}, {aabb_max[2]}]"
    assert abs(aabb_max[1] - 11.80) <= 0.10, f"Height above ground {aabb_max[1]} not within 0.1m of 11.8"
    assert abs(aabb_min[1] - FOOT_Z0) <= 0.10, f"Buried depth {aabb_min[1]} not near {FOOT_Z0}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    assert inverted == 0, f"Found {inverted} inverted closed shells!"
    assert tris <= 5000, f"Triangle budget exceeded: {tris} > 5000"

    return {
        "id": ASSET_ID,
        "triangles": tris,
        "aabb_min": aabb_min,
        "aabb_max": aabb_max,
        "aabb_size": aabb_size,
        "materials": [m["name"] for m in mats_json],
        "per_material_triangles": per_mat_tris,
        "textures": [img["uri"] for img in data.get("images", [])],
        "closed_shells": closed,
        "inverted_shells": inverted,
        "min_color0_lin": round(min_c0, 4),
        "max_color0_lin": round(max_c0, 4),
    }


def log_material_albedos(tex_paths: dict[str, str]) -> None:
    """Print resulting effective sRGB mean colour for each textured material."""
    for name, tex_key, fhex in MATERIAL_DEFS:
        if tex_key is None:
            r, g, b = hex_srgb(fhex)
            print(f"  mat {name:18s} flat   sRGB=#{int(r*255):02X}{int(g*255):02X}{int(b*255):02X}")
            continue
        img = bpy.data.images.load(tex_paths[tex_key], check_existing=True)
        arr = np.array(img.pixels[:], dtype=np.float32).reshape(-1, 4)[:, :3]
        # Blender loads PNGs as sRGB values in pixels[]; convert to linear, multiply by factor, back to sRGB
        lin = np.where(arr <= 0.04045, arr / 12.92, ((arr + 0.055) / 1.055) ** 2.4)
        fl = np.array(hex_lin_rgba(fhex)[:3], dtype=np.float32)
        prod_lin = (lin * fl).mean(axis=0)
        srgb = [lin_to_srgb(float(c)) for c in prod_lin]
        hx = f"#{int(srgb[0]*255):02X}{int(srgb[1]*255):02X}{int(srgb[2]*255):02X}"
        lum = 0.2126 * srgb[0] + 0.7152 * srgb[1] + 0.0722 * srgb[2]
        print(f"  mat {name:18s} tex={SHARED_TEXTURES[tex_key]:24s} eff_mean={hx} (luma={lum:.3f})")


# ---------------------------------------------------------------------------
# 3-panel contact sheet: Front 3/4, Straight Front, Rear 3/4
# ---------------------------------------------------------------------------


def _make_simple_mat(
    name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0
) -> bpy.types.Material:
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
    bsdf.inputs["Alpha"].default_value = alpha
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam.location = loc
    forward = (target - loc).normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def render_preview(obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    # 3-panel contact sheet per brief:
    # Panel 1 (Left):   Front 3/4 (-34 deg)
    # Panel 2 (Center): Straight front (0 deg)
    # Panel 3 (Right):  Rear 3/4 (+144 deg)
    placements = [
        (obj, -11.4, -34.0, "front34"),
        (obj,   0.0,   0.0, "front"),
        (obj,  11.4, 144.0, "rear34"),
    ]
    created = []
    for src, x_pos, yaw_deg, name in placements:
        dup = src.copy()
        dup.name = name
        dup.location = (x_pos, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    # Translucent Z = 0 datum plane + crisp white ground datum line
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (36.0, 14.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("GroundDatum", (0.28, 0.42, 0.24, 1.0), alpha=0.40))
    created.append(gplane)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -6.95, 0.0))
    dline = bpy.context.active_object
    dline.scale = (36.0, 0.07, 0.07)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95))
    created.append(dline)

    bpy.context.view_layer.update()

    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for dup in created[:3]:
        for vert in dup.data.vertices:
            w = dup.matrix_world @ vert.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    centre = (mn + mx) * 0.5
    span = mx - mn

    scene = bpy.context.scene
    scene.render.resolution_x = 1800
    scene.render.resolution_y = 760
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.48, 0.62, 0.74, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.7
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-26))

    bpy.ops.object.light_add(type="AREA", location=(14.0, -32.0, 14.0))
    fill = bpy.context.active_object
    fill.data.energy = 1200.0
    fill.data.size = 24.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(70), 0.0, math.radians(22))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.10
    height = span.z * 1.22
    vis_h = width * scene.render.resolution_y / scene.render.resolution_x
    if vis_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 200.0
    _aim_camera(
        cam,
        centre + Vector((0.0, -(span.y * 0.5 + 50.0), span.z * 0.34)),
        centre + Vector((0.0, 0.0, 0.15)),
    )
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 32
                scene.cycles.use_denoising = True
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def write_stats(stats: dict) -> str:
    os.makedirs(TARGET_DIR, exist_ok=True)
    out_path = os.path.join(TARGET_DIR, f"{ASSET_ID}_stats.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")
    return out_path


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    tex_paths = load_shared_textures()
    log_material_albedos(tex_paths)

    mats = make_materials(tex_paths, apply_tex_factor_in_shader=False)
    obj = build_oldtown_terrace_a(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    stats_path = write_stats(stats)

    # Wire exact glTF baseColorFactor tint into Cycles shader before rendering preview
    configure_materials_for_preview(mats, tex_paths)
    preview_path = render_preview(obj)

    print(f"=== {ASSET_ID} Summary ===")
    print(f"glTF:       {gltf_path}")
    print(f"Stats:      {stats_path}")
    print(f"Preview:    {preview_path}")
    print(f"Textures:   {stats['textures']}")
    print(f"Materials:  {stats['materials']}")
    print(f"AABB min:   {stats['aabb_min']} (glTF Y-up)")
    print(f"AABB max:   {stats['aabb_max']} (glTF Y-up)")
    print(f"AABB size:  {stats['aabb_size']} (glTF Y-up)")
    print(f"Triangles:  {stats['triangles']} | per-mat={stats['per_material_triangles']}")
    print(f"Shells:     {stats['closed_shells']} (inverted={stats['inverted_shells']})")
    print(f"COLOR_0:    [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
