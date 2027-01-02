# SPDX-License-Identifier: CC0-1.0
"""Stylized alpine corner chalet / café house (`pp_house_3`) for Penguin Pass.

Authors a distinct third alpine village house in Blender 5.3 matching Penguin Pass's
Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`, `docs/alpine-village.md`,
`docs/blender-assets.md`):
- Asymmetric L-wing Swiss village house (~9.8 m wide X x ~8.4 m deep Y, ~9.2 m ridge Z)
  facing Blender `+Y` -> glTF `-Z` (`export_yup=True`).
- Heavy battered alpine granite ground plinth extending solidly down to Z = -3.40 m
  (closed bottom cap) so it never floats on steep valley slopes (`origin_at_base: false`).
- Recessed twin-arch granite loggia / village café frontage on the left half with warm
  timber shopfront door, buried stone sub-stairs descending cleanly below Z = 0.0 to
  Z = -1.60 m, and a matte terracotta-and-cream striped café awning over a wide paned window.
- Warm ochre-cream upper plaster story with bold dark half-timbering, cantilevered corner
  timber balcony with scalloped balusters and overflowing geranium flower boxes, and
  mullioned windows with alpine-green shutters.
- Asymmetric intersecting cross-gable roof clad in warm alpine terracotta tiles
  (`mat_alpine_roof_tile.png`) with deep overhanging eaves, exposed purlins, and a
  corbelled stone chimney on the right wing.
- Reuses shared read-only textures from `godot/assets/penguin-pass/textures/`:
  `mat_alpine_stone.png`, `mat_alpine_plaster.png`, `mat_alpine_wood.png`,
  `mat_alpine_roof_tile.png`, `lookout_tower_glass.png`.
- Strictly outward-wound closed manifold shells, smooth shading + 46 deg EDGE_SPLIT,
  linear `COLOR_0 >= 0.27`, zero `COLOR_1`, opaque matte PBR (`roughness = 0.96`,
  `metallic = 0.0`, `specularFactor = 0.0`, `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_house_3.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
from collections import defaultdict

import bmesh
import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_house_3"
FOOT_Z0 = -3.40

SHARED_TEXTURES = {
    "stone": "mat_alpine_stone.png",
    "plaster": "mat_alpine_plaster.png",
    "wood": "mat_alpine_wood.png",
    "roof": "mat_alpine_roof_tile.png",
    "glass": "lookout_tower_glass.png",
}

MAT_STONE = 0
MAT_PLASTER = 1
MAT_WOOD = 2
MAT_ROOF = 3
MAT_GLASS = 4
MAT_AWNING_RED = 5
MAT_SHUTTER_GREEN = 6
MAT_FLOWER = 7

MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("AlpineStone", "stone", None),
    ("AlpinePlaster", "plaster", None),
    ("AlpineWood", "wood", None),
    ("AlpineRoofTile", "roof", None),
    ("AlpineGlass", "glass", None),
    ("AwningTerracotta", None, 0xC8583B),
    ("ShutterAlpineGreen", None, 0x3D6D54),
    ("GeraniumBloom", None, 0xD84B4B),
]


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (((h >> 16) & 0xFF) / 255.0, ((h >> 8) & 0xFF) / 255.0, (h & 0xFF) / 255.0)


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(
    v: float, r_mul: float = 1.0, g_mul: float = 1.0, b_mul: float = 1.0
) -> tuple[float, float, float, float]:
    """Smooth sRGB AO vertex colour kept >= 0.66 sRGB (linear >= 0.39 >= 0.27)."""
    v = max(0.66, min(1.0, v))
    return (
        max(0.64, clamp01(v * r_mul)),
        max(0.64, clamp01(v * g_mul)),
        max(0.64, clamp01(v * b_mul)),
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


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    img_cache: dict[str, bpy.types.Image] = {}
    for name, tex_key, flat_hex in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=name)
        mat.use_nodes = True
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

        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Col"

        if tex_key is not None:
            tex_n = nt.nodes.new("ShaderNodeTexImage")
            p = tex_paths[tex_key]
            if p not in img_cache:
                img = bpy.data.images.load(p, check_existing=True)
                img.colorspace_settings.name = "sRGB"
                img_cache[p] = img
            tex_n.image = img_cache[p]
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0
            nt.links.new(tex_n.outputs["Color"], mix.inputs["A"])
            nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
            nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        else:
            rgb = nt.nodes.new("ShaderNodeRGB")
            rgb.outputs["Color"].default_value = hex_lin_rgba(flat_hex or 0xCCCCCC)
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0
            nt.links.new(rgb.outputs["Color"], mix.inputs["A"])
            nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
            nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# Strictly outward-wound closed manifold geometry helpers
# ---------------------------------------------------------------------------


def _box_uv(p: Vector, n: Vector, scale: float = 0.35) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ax >= ay:
        return (p.y * scale, p.z * scale)
    return (p.x * scale, p.z * scale)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: list[bmesh.types.BMVert],
    expected_out: Vector,
    mat_idx: int,
    colors: list[tuple[float, float, float, float]],
    uv_scale: float = 0.35,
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
            explicit_uvs[i] if explicit_uvs is not None else _box_uv(loop.vert.co, n, uv_scale)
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
    uv_scale: float = 0.35,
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
        add_face(
            bm, uv, col, [vs[i] for i in idxs], out_n, mat_idx, [cs[i] for i in idxs], uv_scale
        )


def add_tapered_prism_z(
    bm: bmesh.types.BMesh,
    uv,
    col,
    x0_b: float,
    x1_b: float,
    y0_b: float,
    y1_b: float,
    z0: float,
    x0_t: float,
    x1_t: float,
    y0_t: float,
    y1_t: float,
    z1: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
    uv_scale: float = 0.30,
) -> None:
    pts = [
        Vector((x0_b, y0_b, z0)),
        Vector((x1_b, y0_b, z0)),
        Vector((x1_b, y1_b, z0)),
        Vector((x0_b, y1_b, z0)),
        Vector((x0_t, y0_t, z1)),
        Vector((x1_t, y0_t, z1)),
        Vector((x1_t, y1_t, z1)),
        Vector((x0_t, y1_t, z1)),
    ]
    vs = [bm.verts.new(p) for p in pts]
    cs = [c_bot] * 4 + [c_top] * 4
    ctr = sum(pts, Vector((0, 0, 0))) / 8.0
    faces = [
        [0, 3, 2, 1],
        [4, 5, 6, 7],
        [0, 1, 5, 4],
        [1, 2, 6, 5],
        [2, 3, 7, 6],
        [3, 0, 4, 7],
    ]
    for idxs in faces:
        fc = sum((pts[i] for i in idxs), Vector((0, 0, 0))) / 4.0
        add_face(
            bm, uv, col, [vs[i] for i in idxs], fc - ctr, mat_idx, [cs[i] for i in idxs], uv_scale
        )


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
    uv_scale: float = 0.32,
) -> None:
    """Closed manifold prism extruded along Y from a CCW convex/star XZ polygon."""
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

    # End caps
    add_face(bm, uv, col, list(reversed(v0)), Vector((0, -1, 0)), mat_idx, list(reversed(c_ring)), uv_scale)
    add_face(bm, uv, col, v1, Vector((0, 1, 0)), mat_idx, c_ring, uv_scale)
    # Sides
    for i in range(n):
        j = (i + 1) % n
        mx = 0.5 * (ring_xz[i][0] + ring_xz[j][0])
        mz = 0.5 * (ring_xz[i][1] + ring_xz[j][1])
        dx = ring_xz[j][0] - ring_xz[i][0]
        dz_e = ring_xz[j][1] - ring_xz[i][1]
        # Outward normal perpendicular to edge in XZ plane
        out_n = Vector((dz_e, 0.0, -dx))
        if out_n.dot(Vector((mx - cx, 0.0, mz - cz))) < 0.0:
            out_n = -out_n
        add_face(
            bm, uv, col,
            [v0[i], v0[j], v1[j], v1[i]],
            out_n, mat_idx,
            [c_ring[i], c_ring[j], c_ring[j], c_ring[i]],
            uv_scale,
        )


def add_extruded_poly_x(
    bm: bmesh.types.BMesh,
    uv,
    col,
    ring_yz: list[tuple[float, float]],
    x0: float,
    x1: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
    uv_scale: float = 0.32,
) -> None:
    """Closed manifold prism extruded along X from a YZ polygon."""
    n = len(ring_yz)
    zmin = min(z for _, z in ring_yz)
    zmax = max(z for _, z in ring_yz)
    dz = max(1e-5, zmax - zmin)

    def _col(z: float) -> tuple[float, float, float, float]:
        t = clamp01((z - zmin) / dz)
        return tuple(c_bot[k] + (c_top[k] - c_bot[k]) * t for k in range(4))

    v0 = [bm.verts.new(Vector((x0, y, z))) for y, z in ring_yz]
    v1 = [bm.verts.new(Vector((x1, y, z))) for y, z in ring_yz]
    c_ring = [_col(z) for _, z in ring_yz]
    cy = sum(y for y, _ in ring_yz) / n
    cz = sum(z for _, z in ring_yz) / n

    add_face(bm, uv, col, list(reversed(v0)), Vector((-1, 0, 0)), mat_idx, list(reversed(c_ring)), uv_scale)
    add_face(bm, uv, col, v1, Vector((1, 0, 0)), mat_idx, c_ring, uv_scale)
    for i in range(n):
        j = (i + 1) % n
        my = 0.5 * (ring_yz[i][0] + ring_yz[j][0])
        mz = 0.5 * (ring_yz[i][1] + ring_yz[j][1])
        dy = ring_yz[j][0] - ring_yz[i][0]
        dz_e = ring_yz[j][1] - ring_yz[i][1]
        out_n = Vector((0.0, dz_e, -dy))
        if out_n.dot(Vector((0.0, my - cy, mz - cz))) < 0.0:
            out_n = -out_n
        add_face(
            bm, uv, col,
            [v0[i], v0[j], v1[j], v1[i]],
            out_n, mat_idx,
            [c_ring[i], c_ring[j], c_ring[j], c_ring[i]],
            uv_scale,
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
    uv_scale: float = 0.45,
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
    for idxs in ([0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]):
        fc = sum((pts[i] for i in idxs), Vector((0, 0, 0))) / 4.0
        add_face(bm, uv, col, [vs[i] for i in idxs], fc - ctr, mat_idx, [cs[i] for i in idxs], uv_scale)


def add_window_unit(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    cy: float,
    cz: float,
    width: float,
    height: float,
    face_axis: str,
    face_sign: float,
    with_shutters: bool = True,
    with_flowerbox: bool = False,
) -> None:
    """Recessed alpine mullioned window with timber casing, optional shutters & geranium box."""
    hw = width * 0.5
    hh = height * 0.5
    c_wd_lo = ao_col(0.80, 0.98, 0.92, 0.84)
    c_wd_hi = ao_col(0.95, 1.00, 0.95, 0.88)
    c_gl_lo = ao_col(0.82, 0.94, 0.98, 1.02)
    c_gl_hi = ao_col(0.98, 0.98, 1.00, 1.02)
    c_sh_lo = ao_col(0.80)
    c_sh_hi = ao_col(0.96)
    c_fl_lo = ao_col(0.86)
    c_fl_hi = ao_col(1.00)

    def place_box(u0: float, u1: float, d0: float, d1: float, z0: float, z1: float, mat: int, cb, ct):
        if face_axis == "y":
            y0 = cy + face_sign * d0 if face_sign > 0 else cy + face_sign * d1
            y1 = cy + face_sign * d1 if face_sign > 0 else cy + face_sign * d0
            add_box(bm, uv, col, cx + u0, cx + u1, y0, y1, cz + z0, cz + z1, mat, cb, ct, 0.45)
        else:
            x0 = cx + face_sign * d0 if face_sign > 0 else cx + face_sign * d1
            x1 = cx + face_sign * d1 if face_sign > 0 else cx + face_sign * d0
            add_box(bm, uv, col, x0, x1, cy + u0, cy + u1, cz + z0, cz + z1, mat, cb, ct, 0.45)

    # Glass pane proud of wall backing by 0.04 m
    place_box(-hw, hw, -0.02, 0.05, -hh, hh, MAT_GLASS, c_gl_lo, c_gl_hi)
    # Chunky outer timber surround (top, bottom sill, left, right)
    ft = 0.11
    place_box(-hw - ft, hw + ft, -0.02, 0.13, hh - 0.02, hh + ft, MAT_WOOD, c_wd_lo, c_wd_hi)
    place_box(-hw - ft - 0.04, hw + ft + 0.04, -0.02, 0.18, -hh - ft, -hh + 0.03, MAT_WOOD, c_wd_lo, c_wd_hi)
    place_box(-hw - ft, -hw + 0.02, -0.02, 0.12, -hh, hh, MAT_WOOD, c_wd_lo, c_wd_hi)
    place_box(hw - 0.02, hw + ft, -0.02, 0.12, -hh, hh, MAT_WOOD, c_wd_lo, c_wd_hi)
    # Cross mullions
    place_box(-0.045, 0.045, 0.02, 0.10, -hh, hh, MAT_WOOD, c_wd_lo, c_wd_hi)
    place_box(-hw, hw, 0.02, 0.10, -0.045, 0.045, MAT_WOOD, c_wd_lo, c_wd_hi)

    if with_shutters:
        sw = min(0.46, hw * 0.85)
        for s in (-1.0, 1.0):
            u0 = s * (hw + ft) if s > 0 else -(hw + ft + sw)
            u1 = s * (hw + ft) + sw if s > 0 else -(hw + ft)
            place_box(u0, u1, 0.01, 0.11, -hh - 0.02, hh + 0.02, MAT_SHUTTER_GREEN, c_sh_lo, c_sh_hi)

    if with_flowerbox:
        place_box(-hw - 0.06, hw + 0.06, 0.08, 0.36, -hh - 0.28, -hh - 0.04, MAT_WOOD, c_wd_lo, c_wd_hi)
        # Lush alpine geranium clusters
        n_clumps = max(3, int(round(width / 0.38)))
        for k in range(n_clumps):
            u = -hw + 0.16 + k * ((width - 0.32) / max(1, n_clumps - 1))
            place_box(u - 0.14, u + 0.14, 0.10, 0.42, -hh - 0.08, -hh + 0.12 + 0.04 * (k % 2), MAT_FLOWER, c_fl_lo, c_fl_hi)


def build_house_3(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    c_st_deep = ao_col(0.74, 0.96, 0.98, 1.02)
    c_st_lo = ao_col(0.84, 0.98, 0.99, 1.01)
    c_st_hi = ao_col(0.98, 1.00, 1.00, 1.00)
    # Warm alpine ochre-cream plaster tint (distinct from bright white pp_house_1 / cool cream pp_house_2)
    c_pl_lo = ao_col(0.86, 1.00, 0.94, 0.84)
    c_pl_hi = ao_col(0.99, 1.00, 0.96, 0.88)
    c_wd_lo = ao_col(0.80, 0.98, 0.92, 0.84)
    c_wd_hi = ao_col(0.96, 1.00, 0.95, 0.88)
    c_rf_lo = ao_col(0.84, 1.00, 0.96, 0.92)
    c_rf_hi = ao_col(0.98, 1.00, 0.98, 0.95)

    # Main L-footprint:
    # - Main block: X in [-4.50, +4.50] (9.0 m), Y in [-3.60, +3.10] (6.7 m)
    # - Front-right projecting bay wing: X in [+0.45, +4.60], Y in [+2.70, +4.10]
    # Front facade faces +Y!

    # 1) Battered Granite Plinth & Buried Retaining Skirt (Z = -3.40 .. 0.0)
    add_box(bm, uv, col, -4.85, 4.85, -3.95, 3.45, FOOT_Z0, -1.50, MAT_STONE, c_st_deep, c_st_lo, 0.28)
    add_tapered_prism_z(
        bm, uv, col,
        -4.85, 4.85, -3.95, 3.45, -1.50,
        -4.56, 4.56, -3.66, 3.16, 0.08,
        MAT_STONE, c_st_lo, c_st_hi, 0.28,
    )
    # Front-right wing plinth
    add_box(bm, uv, col, 0.20, 4.90, 2.50, 4.42, FOOT_Z0, -1.50, MAT_STONE, c_st_deep, c_st_lo, 0.28)
    add_tapered_prism_z(
        bm, uv, col,
        0.20, 4.90, 2.50, 4.42, -1.50,
        0.42, 4.64, 2.65, 4.16, 0.08,
        MAT_STONE, c_st_lo, c_st_hi, 0.28,
    )

    # 2) Ground Floor (Z = 0.0..3.05 m): Stone Masonry + Front-Left Recessed Café Loggia
    z_g1 = 3.05
    # Main ground-floor stone volume (set back on front-left for loggia arcade)
    add_box(bm, uv, col, -4.50, 4.50, -3.60, 1.90, 0.0, z_g1, MAT_STONE, c_st_lo, c_st_hi, 0.30)
    # Front-right projecting ground-floor stone wing
    add_box(bm, uv, col, 0.45, 4.60, 1.80, 4.10, 0.0, z_g1, MAT_STONE, c_st_lo, c_st_hi, 0.30)
    # Stone watertable belt ledge between ground & second floor
    add_box(bm, uv, col, -4.64, 4.64, -3.72, 3.24, z_g1 - 0.14, z_g1 + 0.08, MAT_STONE, c_st_lo, c_st_hi, 0.35)
    add_box(bm, uv, col, 0.36, 4.72, 2.60, 4.22, z_g1 - 0.14, z_g1 + 0.08, MAT_STONE, c_st_lo, c_st_hi, 0.35)

    # Twin-arch granite loggia piers on front-left (stop cleanly at lintel soffit to avoid coplanar overlap)
    for px0, px1 in ((-4.54, -3.96), (-2.30, -1.78), (-0.06, 0.50)):
        add_box(bm, uv, col, px0, px1, 2.62, 3.18, 0.0, 2.46, MAT_STONE, c_st_lo, c_st_hi, 0.34)
        # Pier capital & plinth collar
        add_box(bm, uv, col, px0 - 0.05, px1 + 0.05, 2.57, 3.23, 0.0, 0.38, MAT_STONE, c_st_lo, c_st_hi, 0.34)
        add_box(bm, uv, col, px0 - 0.05, px1 + 0.05, 2.57, 3.23, 2.26, 2.46, MAT_STONE, c_st_lo, c_st_hi, 0.34)
    # Loggia lintel / arched spandrel beam spanning cleanly above the two bays (Z = 2.46..2.95)
    add_box(bm, uv, col, -4.54, 0.50, 2.62, 3.18, 2.46, z_g1 - 0.10, MAT_STONE, c_st_lo, c_st_hi, 0.34)
    # Arch chamfer haunches inside each bay
    for bx in (-3.13, -0.92):
        for sx in (-1.0, 1.0):
            add_oriented_beam(
                bm, uv, col,
                Vector((bx + sx * 0.85, 2.90, 2.15)),
                Vector((bx + sx * 0.42, 2.90, 2.52)),
                0.24, 0.16, MAT_STONE, c_st_lo, c_st_hi, 0.34,
            )
    # Loggia floor landing slab & buried exterior stone sub-stairs (Z = +0.22 down to -1.60 m!)
    add_box(bm, uv, col, -4.52, 0.50, 1.85, 3.30, -1.60, 0.24, MAT_STONE, c_st_deep, c_st_hi, 0.30)
    # Stepped granite entrance stairs projecting to Y = +4.25 m, solidly grounded down to Z = -1.60 m
    for si in range(4):
        sy0 = 3.20 + si * 0.32
        sy1 = sy0 + 0.36
        sz1 = 0.24 - si * 0.16
        add_box(bm, uv, col, -4.10, -0.10, sy0, sy1, -1.60, sz1, MAT_STONE, c_st_deep, c_st_hi, 0.34)

    # Heavy plank café entry door inside the left loggia bay (facing +Y at Y = 1.90)
    add_box(bm, uv, col, -3.65, -2.55, 1.86, 2.02, 0.24, 2.38, MAT_WOOD, c_wd_lo, c_wd_hi, 0.45)
    add_box(bm, uv, col, -3.76, -2.44, 1.88, 2.08, 2.32, 2.48, MAT_WOOD, c_wd_lo, c_wd_hi, 0.45)
    add_box(bm, uv, col, -3.76, -3.62, 1.88, 2.08, 0.24, 2.38, MAT_WOOD, c_wd_lo, c_wd_hi, 0.45)
    add_box(bm, uv, col, -2.58, -2.44, 1.88, 2.08, 0.24, 2.38, MAT_WOOD, c_wd_lo, c_wd_hi, 0.45)
    # Upper door glass lite
    add_box(bm, uv, col, -3.45, -2.75, 1.98, 2.06, 1.48, 2.15, MAT_GLASS, ao_col(0.84), ao_col(0.98), 0.5)
    # Café display window in right loggia bay
    add_window_unit(bm, uv, col, -0.92, 1.90, 1.48, 1.32, 1.16, "y", 1.0, with_shutters=False, with_flowerbox=True)

    # Front-right wing wide café window + striped terracotta-and-cream alpine awning!
    add_window_unit(bm, uv, col, 2.52, 4.10, 1.56, 1.90, 1.24, "y", 1.0, with_shutters=False, with_flowerbox=True)
    # Striped café awning (alternating matte terracotta & warm cream sloped panels)
    n_stripes = 7
    aw_x0, aw_x1 = 1.25, 3.80
    sw = (aw_x1 - aw_x0) / n_stripes
    for k in range(n_stripes):
        sx0 = aw_x0 + k * sw
        sx1 = sx0 + sw
        mat_s = MAT_AWNING_RED if k % 2 == 0 else MAT_PLASTER
        cs_lo = ao_col(0.84) if k % 2 == 0 else ao_col(0.92, 1.0, 0.98, 0.93)
        cs_hi = ao_col(0.98) if k % 2 == 0 else ao_col(1.00, 1.0, 0.99, 0.96)
        ring = [(4.08, 2.66), (5.05, 2.14), (5.05, 1.92), (4.92, 1.92), (4.92, 2.06), (4.08, 2.52)]
        add_extruded_poly_x(bm, uv, col, ring, sx0, sx1, mat_s, cs_lo, cs_hi, 0.45)

    # Ground-floor corner granite quoins on main rear corners (front-left is the loggia pier)
    for qx in (-4.52, 4.52):
        qy = -3.62
        for qi in range(5):
            qz0 = 0.16 + qi * 0.56
            qw = 0.46 if qi % 2 == 0 else 0.34
            add_box(
                bm, uv, col,
                qx - (0.06 if qx < 0 else qw), qx + (qw if qx < 0 else 0.06),
                qy - 0.06, qy + qw,
                qz0, qz0 + 0.42, MAT_STONE, c_st_lo, c_st_hi, 0.38,
            )

    # 3) Second Floor (Z = 3.05..6.15 m): Warm Ochre-Cream Plaster + Half-Timber Framing
    z_g2 = 6.15
    add_box(bm, uv, col, -4.46, 4.46, -3.56, 3.08, z_g1, z_g2, MAT_PLASTER, c_pl_lo, c_pl_hi, 0.32)
    add_box(bm, uv, col, 0.50, 4.56, 2.65, 4.06, z_g1, z_g2, MAT_PLASTER, c_pl_lo, c_pl_hi, 0.32)

    # Bold vertical & horizontal half-timber framing posts and plates
    for tx in (-4.50, -2.20, 0.48, 4.50):
        add_box(bm, uv, col, tx - 0.11, tx + 0.11, -3.62, -3.48, z_g1, z_g2, MAT_WOOD, c_wd_lo, c_wd_hi, 0.42)
    for tx in (-4.50, -2.05, 0.48):
        add_box(bm, uv, col, tx - 0.11, tx + 0.11, 3.02, 3.16, z_g1, z_g2, MAT_WOOD, c_wd_lo, c_wd_hi, 0.42)
    for tx in (0.48, 4.58):
        add_box(bm, uv, col, tx - 0.11, tx + 0.11, 3.98, 4.14, z_g1, z_g2, MAT_WOOD, c_wd_lo, c_wd_hi, 0.42)
    # Horizontal timber tie-beams at top of 2nd story
    add_box(bm, uv, col, -4.60, 4.62, -3.64, 3.18, z_g2 - 0.20, z_g2 + 0.04, MAT_WOOD, c_wd_lo, c_wd_hi, 0.40)
    add_box(bm, uv, col, 0.42, 4.68, 2.60, 4.16, z_g2 - 0.20, z_g2 + 0.04, MAT_WOOD, c_wd_lo, c_wd_hi, 0.40)
    # Diagonal decorative timber braces on front-left & front-right wing
    add_oriented_beam(bm, uv, col, Vector((-4.44, 3.10, 3.15)), Vector((-3.55, 3.10, 4.15)), 0.08, 0.08, MAT_WOOD, c_wd_lo, c_wd_hi)
    add_oriented_beam(bm, uv, col, Vector((0.55, 4.08, 3.15)), Vector((1.35, 4.08, 4.10)), 0.08, 0.08, MAT_WOOD, c_wd_lo, c_wd_hi)
    add_oriented_beam(bm, uv, col, Vector((4.50, 4.08, 3.15)), Vector((3.70, 4.08, 4.10)), 0.08, 0.08, MAT_WOOD, c_wd_lo, c_wd_hi)

    # 4) Cantilevered Timber Corner Balcony across Front-Left (X = -4.25..+0.40, Y = 3.08..4.18)
    z_bal = 3.12
    # Heavy carved floor joist brackets
    for bx in (-3.95, -2.60, -1.25, 0.10):
        add_box(bm, uv, col, bx - 0.09, bx + 0.09, 2.95, 4.16, z_bal - 0.18, z_bal + 0.04, MAT_WOOD, c_wd_lo, c_wd_hi, 0.45)
        add_oriented_beam(bm, uv, col, Vector((bx, 3.08, z_bal - 0.72)), Vector((bx, 3.92, z_bal - 0.12)), 0.08, 0.08, MAT_WOOD, c_wd_lo, c_wd_hi)
    # Balcony plank deck
    add_box(bm, uv, col, -4.28, 0.42, 3.08, 4.18, z_bal + 0.02, z_bal + 0.14, MAT_WOOD, c_wd_lo, c_wd_hi, 0.40)
    # Balcony railing posts, handrail & solid alpine-carved baluster slats
    z_br = z_bal + 1.06
    for bx in (-4.20, -2.65, -1.10, 0.34):
        add_box(bm, uv, col, bx - 0.07, bx + 0.07, 4.02, 4.16, z_bal + 0.12, z_br + 0.10, MAT_WOOD, c_wd_lo, c_wd_hi, 0.45)
    add_box(bm, uv, col, -4.28, 0.42, 4.00, 4.18, z_br - 0.08, z_br + 0.04, MAT_WOOD, c_wd_lo, c_wd_hi, 0.45)
    add_box(bm, uv, col, -4.28, 0.42, 4.02, 4.16, z_bal + 0.22, z_bal + 0.32, MAT_WOOD, c_wd_lo, c_wd_hi, 0.45)
    for k in range(13):
        bx = -4.02 + k * 0.35
        add_box(bm, uv, col, bx - 0.05, bx + 0.05, 4.05, 4.13, z_bal + 0.30, z_br - 0.06, MAT_WOOD, c_wd_lo, c_wd_hi, 0.5)
    # Side return railing on -X end of balcony
    add_box(bm, uv, col, -4.28, -4.12, 3.08, 4.16, z_br - 0.08, z_br + 0.04, MAT_WOOD, c_wd_lo, c_wd_hi, 0.45)
    add_box(bm, uv, col, -4.24, -4.16, 3.20, 4.02, z_bal + 0.24, z_br - 0.08, MAT_WOOD, c_wd_lo, c_wd_hi, 0.5)
    # Balcony overflowing geranium flower trough
    add_box(bm, uv, col, -3.55, -0.55, 4.14, 4.44, z_br - 0.28, z_br - 0.02, MAT_WOOD, c_wd_lo, c_wd_hi, 0.45)
    for k in range(7):
        fx = -3.38 + k * 0.44
        add_box(bm, uv, col, fx - 0.16, fx + 0.16, 4.16, 4.48, z_br - 0.06, z_br + 0.16 + 0.04 * (k % 2), MAT_FLOWER, ao_col(0.86), ao_col(1.00), 0.5)

    # 5) Upper & Side Windows (all 4 facades richly detailed!)
    # Front-left balcony doors/windows
    add_window_unit(bm, uv, col, -2.95, 3.08, 4.65, 1.05, 1.38, "y", 1.0, with_shutters=True, with_flowerbox=False)
    add_window_unit(bm, uv, col, -0.85, 3.08, 4.65, 1.05, 1.38, "y", 1.0, with_shutters=True, with_flowerbox=False)
    # Front-right wing upper window
    add_window_unit(bm, uv, col, 2.52, 4.06, 4.68, 1.30, 1.30, "y", 1.0, with_shutters=True, with_flowerbox=True)
    # Left (-X) side windows (ground & upper)
    add_window_unit(bm, uv, col, -4.50, -1.60, 1.56, 1.05, 1.10, "x", -1.0, with_shutters=True, with_flowerbox=False)
    add_window_unit(bm, uv, col, -4.46, -1.60, 4.68, 1.10, 1.24, "x", -1.0, with_shutters=True, with_flowerbox=True)
    add_window_unit(bm, uv, col, -4.46, 1.10, 4.68, 1.10, 1.24, "x", -1.0, with_shutters=True, with_flowerbox=True)
    # Right (+X) side windows
    add_window_unit(bm, uv, col, 4.50, -1.40, 1.56, 1.05, 1.10, "x", 1.0, with_shutters=True, with_flowerbox=False)
    add_window_unit(bm, uv, col, 4.46, -1.40, 4.68, 1.10, 1.24, "x", 1.0, with_shutters=True, with_flowerbox=True)
    add_window_unit(bm, uv, col, 4.56, 2.10, 4.68, 0.96, 1.18, "x", 1.0, with_shutters=True, with_flowerbox=False)
    # Rear (-Y) facade windows
    for rx in (-2.40, 0.0, 2.40):
        add_window_unit(bm, uv, col, rx, -3.56, 4.68, 1.06, 1.22, "y", -1.0, with_shutters=True, with_flowerbox=False)
    add_window_unit(bm, uv, col, -2.20, -3.60, 1.56, 1.06, 1.12, "y", -1.0, with_shutters=True, with_flowerbox=False)
    add_window_unit(bm, uv, col, 2.20, -3.60, 1.56, 1.06, 1.12, "y", -1.0, with_shutters=True, with_flowerbox=False)

    # 6) Intersecting Cross-Gable Roof (Warm Alpine Terracotta Tiles)
    # Main block gable runs along X (ridge along X, eaves along -Y and +Y), Z_eave = 5.95, Z_ridge = 9.15
    z_eave = 5.92
    z_ridge = 9.15
    # Gable plaster/timber triangles on -X and +X ends of main block
    main_gable_yz = [(-3.56, z_g2 - 0.05), (3.08, z_g2 - 0.05), (-0.24, z_ridge - 0.18)]
    add_extruded_poly_x(bm, uv, col, main_gable_yz, -4.46, 4.46, MAT_PLASTER, c_pl_lo, c_pl_hi, 0.32)
    # Timber gable attic windows on -X and +X
    add_window_unit(bm, uv, col, -4.46, -0.24, 7.28, 0.88, 0.92, "x", -1.0, with_shutters=False, with_flowerbox=False)
    add_window_unit(bm, uv, col, 4.46, -0.24, 7.28, 0.88, 0.92, "x", 1.0, with_shutters=False, with_flowerbox=False)

    # Main roof slopes (thick chamfered slabs with generous ~1.10 m alpine eave overhangs!)
    y_mid = -0.24
    y_front_eave = 4.25
    y_back_eave = -4.72
    rt = 0.28
    # Front roof slab (main block)
    ring_rf_f = [
        (y_mid, z_ridge + rt),
        (y_front_eave, z_eave + rt * 0.85),
        (y_front_eave, z_eave - 0.08),
        (y_mid, z_ridge - 0.04),
    ]
    add_extruded_poly_x(bm, uv, col, ring_rf_f, -5.58, 5.58, MAT_ROOF, c_rf_lo, c_rf_hi, 0.34)
    # Rear roof slab (main block)
    ring_rf_b = [
        (y_back_eave, z_eave + rt * 0.85),
        (y_mid, z_ridge + rt),
        (y_mid, z_ridge - 0.04),
        (y_back_eave, z_eave - 0.08),
    ]
    add_extruded_poly_x(bm, uv, col, ring_rf_b, -5.58, 5.58, MAT_ROOF, c_rf_lo, c_rf_hi, 0.34)
    # Main ridge cap beam
    add_box(bm, uv, col, -5.66, 5.66, y_mid - 0.16, y_mid + 0.16, z_ridge + 0.08, z_ridge + 0.42, MAT_ROOF, c_rf_lo, c_rf_hi, 0.4)

    # Exposed alpine timber roof purlins under -X and +X gable eaves
    for py, pz in ((-3.55, 6.62), (-1.90, 7.82), (y_mid, 8.95), (1.42, 7.82), (3.05, 6.62)):
        add_box(bm, uv, col, -5.45, -4.40, py - 0.10, py + 0.10, pz - 0.14, pz + 0.08, MAT_WOOD, c_wd_lo, c_wd_hi, 0.45)
        add_box(bm, uv, col, 4.40, 5.45, py - 0.10, py + 0.10, pz - 0.14, pz + 0.08, MAT_WOOD, c_wd_lo, c_wd_hi, 0.45)

    # Intersecting Front-Right Cross-Gable Wing (ridge along Y at X = 2.52, Z_ridge = 8.48 m)
    xw_mid = 2.52
    zw_ridge = 8.48
    zw_eave = 5.96
    wing_gable_xz = [(0.50, z_g2 - 0.05), (4.56, z_g2 - 0.05), (xw_mid, zw_ridge - 0.16)]
    add_extruded_poly_y(bm, uv, col, wing_gable_xz, 0.0, 4.06, MAT_PLASTER, c_pl_lo, c_pl_hi, 0.32)
    # Attic window in front-right cross-gable facing +Y!
    add_window_unit(bm, uv, col, xw_mid, 4.06, 7.05, 0.84, 0.86, "y", 1.0, with_shutters=False, with_flowerbox=False)

    # Cross-gable roof slopes (projecting to Y = 5.10 m overhang)
    ring_wl = [
        (xw_mid, zw_ridge + rt),
        (-0.18, zw_eave + rt * 0.85),
        (-0.18, zw_eave - 0.06),
        (xw_mid, zw_ridge - 0.04),
    ]
    add_extruded_poly_y(bm, uv, col, ring_wl, -0.40, 5.08, MAT_ROOF, c_rf_lo, c_rf_hi, 0.34)
    ring_wr = [
        (5.26, zw_eave + rt * 0.85),
        (xw_mid, zw_ridge + rt),
        (xw_mid, zw_ridge - 0.04),
        (5.26, zw_eave - 0.06),
    ]
    add_extruded_poly_y(bm, uv, col, ring_wr, -0.40, 5.08, MAT_ROOF, c_rf_lo, c_rf_hi, 0.34)
    # Cross-gable ridge cap & exposed front purlins
    add_box(bm, uv, col, xw_mid - 0.15, xw_mid + 0.15, -0.35, 5.16, zw_ridge + 0.08, zw_ridge + 0.40, MAT_ROOF, c_rf_lo, c_rf_hi, 0.4)
    for px, pz in ((0.65, 6.62), (1.58, 7.45), (xw_mid, 8.28), (3.46, 7.45), (4.40, 6.62)):
        add_box(bm, uv, col, px - 0.09, px + 0.09, 4.00, 4.98, pz - 0.12, pz + 0.08, MAT_WOOD, c_wd_lo, c_wd_hi, 0.45)

    # 7) Corbelled Stone Chimney on Rear-Left Roof Slope
    ch_x, ch_y = -2.65, -1.65
    add_box(bm, uv, col, ch_x - 0.48, ch_x + 0.48, ch_y - 0.48, ch_y + 0.48, 7.20, 9.65, MAT_STONE, c_st_lo, c_st_hi, 0.36)
    add_box(bm, uv, col, ch_x - 0.58, ch_x + 0.58, ch_y - 0.58, ch_y + 0.58, 9.58, 9.78, MAT_STONE, c_st_lo, c_st_hi, 0.36)
    add_box(bm, uv, col, ch_x - 0.32, ch_x + 0.32, ch_y - 0.32, ch_y + 0.32, 9.78, 10.02, MAT_AWNING_RED, ao_col(0.86), ao_col(0.98), 0.5)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for m in mats:
        mesh.materials.append(m)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(46.0)
    mod.use_edge_sharp = True
    return obj


def export_gltf(obj: bpy.types.Object, asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    out_path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    bpy.ops.export_scene.gltf(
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
    )
    sanitize_gltf(out_path)
    return out_path


def sanitize_gltf(gltf_path: str) -> None:
    with open(gltf_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Deduplicate image URIs and force relative ../textures/<name>
    images = data.get("images", [])
    uri_to_idx: dict[str, int] = {}
    remap: dict[int, int] = {}
    new_images = []
    for i, img in enumerate(images):
        base = os.path.basename(img.get("uri", ""))
        rel = f"../textures/{base}"
        if rel not in uri_to_idx:
            uri_to_idx[rel] = len(new_images)
            new_img = dict(img)
            new_img["uri"] = rel
            new_images.append(new_img)
        remap[i] = uri_to_idx[rel]
    if images:
        data["images"] = new_images
        for tex in data.get("textures", []):
            if "source" in tex and tex["source"] in remap:
                tex["source"] = remap[tex["source"]]

    # Force opaque matte PBR + specularFactor = 0.0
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
        ext = m.setdefault("extensions", {})
        ext["KHR_materials_specular"] = {"specularFactor": 0.0}

    # Drop COLOR_1 if Blender emitted any extra color channel
    for mesh in data.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim.get("attributes", {})
            attrs.pop("COLOR_1", None)

    with open(gltf_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def verify_gltf(gltf_path: str) -> dict:
    with open(gltf_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    bin_path = os.path.join(os.path.dirname(gltf_path), data["buffers"][0]["uri"])
    with open(bin_path, "rb") as f:
        buf = f.read()

    def read_acc(idx: int) -> np.ndarray:
        acc = data["accessors"][idx]
        bv = data["bufferViews"][acc["bufferView"]]
        off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        ct_map = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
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
    min_c0, max_c0 = 1.0, 0.0
    inverted = 0
    closed = 0
    for mesh in data["meshes"]:
        for prim in mesh["primitives"]:
            pos = read_acc(prim["attributes"]["POSITION"])
            all_pos.append(pos)
            idx = read_acc(prim["indices"]).ravel()
            tris += len(idx) // 3
            if "COLOR_0" in prim["attributes"]:
                c0 = read_acc(prim["attributes"]["COLOR_0"])[:, :3]
                min_c0 = min(min_c0, float(c0.min()))
                max_c0 = max(max_c0, float(c0.max()))
            # Check shell signed volumes by quantized vertex connectivity
            qpos = [tuple(np.round(p * 10000.0).astype(int)) for p in pos]
            adj: dict[int, list[int]] = defaultdict(list)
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
    return {
        "aabb_min": cat.min(axis=0).tolist(),
        "aabb_max": cat.max(axis=0).tolist(),
        "size": (cat.max(axis=0) - cat.min(axis=0)).tolist(),
        "tris": tris,
        "closed_shells": closed,
        "inverted_shells": inverted,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(data.get("materials", [])),
        "textures": [img["uri"] for img in data.get("images", [])],
    }


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.95
    return m


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector, lens: float = 36.0) -> None:
    cam.location = loc
    cam.data.lens = lens
    cam.rotation_euler = (target - loc).to_track_quat("-Z", "Y").to_euler()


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
    canvas[h:, :w] = imgs[0]
    canvas[h:, w:] = imgs[1]
    canvas[:h, :w] = imgs[2]
    canvas[:h, w:] = imgs[3]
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
    bpy.ops.mesh.primitive_plane_add(size=100.0, location=(0, 0, 0))
    ground = bpy.context.active_object
    ground.data.materials.append(_make_simple_mat("Meadow", hex_lin_rgba(0x7DA368)))
    created.append(ground)

    bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0, 0, 0))
    slope = bpy.context.active_object
    slope.rotation_euler = (math.radians(-22.0), 0.0, 0.0)
    slope.data.materials.append(_make_simple_mat("SlopeMeadow", hex_lin_rgba(0x769B62)))
    slope.hide_render = True
    created.append(slope)

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 640
    scene.render.resolution_y = 400
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_lin_rgba(0x7CA8C8)
        bg.inputs[1].default_value = 0.90

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.96, 0.90)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(145))
    created.append(sun)

    bpy.ops.object.light_add(type="AREA", location=(-15.0, 18.0, 12.0))
    fill = bpy.context.active_object
    fill.data.energy = 1100.0
    fill.data.size = 16.0
    fill.data.color = (0.82, 0.92, 1.0)
    created.append(fill)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    scene.camera = cam
    created.append(cam)

    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]
    shots = [
        (Vector((12.5, 16.5, 7.2)), Vector((0.0, 0.4, 4.1)), 35.0, False),
        (Vector((-13.5, 15.0, 6.8)), Vector((0.0, 0.4, 4.1)), 35.0, False),
        (Vector((-12.5, -14.5, 7.5)), Vector((0.0, -0.2, 4.2)), 35.0, False),
        (Vector((11.5, 14.5, 4.8)), Vector((0.0, 1.2, 2.8)), 34.0, True),
    ]
    for i, (loc, tgt, lens, use_slope) in enumerate(shots):
        ground.hide_render = use_slope
        slope.hide_render = not use_slope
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
    tex_paths = load_shared_textures()
    mats = make_materials(tex_paths)
    obj = build_house_3(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_preview(obj)
    print(f"=== {ASSET_ID} Summary ===")
    print(f"glTF:       {gltf_path}")
    print(f"Preview:    {preview_path}")
    print(f"Textures:   {stats['textures']}")
    print(f"Size (Y-up): {[round(v, 3) for v in stats['size']]} min={[round(v, 3) for v in stats['aabb_min']]} max={[round(v, 3) for v in stats['aabb_max']]}")
    print(f"Tris:       {stats['tris']} | shells={stats['closed_shells']} (inverted={stats['inverted_shells']})")
    print(f"COLOR_0:    [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
