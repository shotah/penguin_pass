# SPDX-License-Identifier: CC0-1.0
"""Stylized Tyrolean / Alpine arcaded merchant house (`pp_oldtown_arcade`) for Penguin Pass.

Laubenhaus merchant townhouse for Millbrook Crossing Old Town (`docs/courses/millbrook-old-town.md`
section 5), matching the Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/blender-assets.md`):
- Front facade faces Blender `-Y` -> glTF `+Z` (`export_yup=True`), centred on the origin.
- Strict abutting envelope:
  - X in [-4.00, +4.00] (nothing extends past X = ±4.00; closed flush upper party walls).
  - Main wall body spans glTF Z = -4.20..+4.20 (Blender Y = -4.20..+4.20).
  - Projecting timber oriel (Erker) and roof eaves stay strictly within glTF Z = ±4.50.
  - Height above ground: 12.60 m (steep weathered blue-slate roof + dormer + copper finial).
  - Buried ashlar plinth extends solidly down to glTF Y = -1.60 m (`origin_at_base: false`).
  - Loggia floor at glTF Y = +0.03 m so it meets street paving cleanly; loggia ends at X = ±4.00
    remain open so neighbouring arcades connect into a continuous vaulted passage.
- Ground floor: three chamfered stone arches with stepped voussoirs & keystones forming a
  shaded pedestrian loggia with timber coffered soffit, hanging iron lantern, recessed oak
  merchant doorway, and lit paned shopfront windows.
- Upper floors: sage-cream limewash plaster with dressed stone quoins, projecting second-floor
  canted timber oriel (Erker) with carved corbels & verdigris-copper tent hood, third-floor
  mullioned casements, steep blue-slate roof with central gable dormer, copper finial, stone
  rear chimney, and simple rear courtyard windows.
- Reuses existing read-only textures in `godot/assets/penguin-pass/textures/`:
  `mat_alpine_stone.png`, `mat_alpine_plaster.png`, `mat_alpine_wood.png`,
  `mat_abandoned_roof.png`, `glass_warm_wine.png`, `town_hall_copper.png`.
- One mesh, no node transforms, 6 materials, opaque matte PBR, smooth shading + 46 deg
  EDGE_SPLIT, linear COLOR_0 >= 0.27, zero COLOR_1, zero inverted shells.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_oldtown_arcade.py"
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

ASSET_ID = "pp_oldtown_arcade"
FOOT_Z0 = -1.60
FLOOR_Z = 0.03

# Shared read-only textures in godot/assets/penguin-pass/textures/
SHARED_TEXTURES = {
    "stone": "mat_alpine_stone.png",
    "plaster": "mat_alpine_plaster.png",
    "wood": "mat_alpine_wood.png",
    "slate": "mat_abandoned_roof.png",
    "glass": "glass_warm_wine.png",
    "copper": "town_hall_copper.png",
}

MAT_STONE = 0
MAT_PLASTER = 1
MAT_TIMBER = 2
MAT_SLATE = 3
MAT_GLASS = 4
MAT_IRON_COPPER = 5

# (Material name, texture key, linear baseColorFactor RGBA)
MATERIAL_DEFS: list[tuple[str, str, tuple[float, float, float, float]]] = [
    ("AshlarStone", "stone", (1.00, 1.00, 1.00, 1.0)),
    # Warm parchment plaster texture tinted to fresh Tyrolean sage-cream (#C6CEBA)
    ("SageCreamPlaster", "plaster", (0.86, 0.96, 0.85, 1.0)),
    # Warm aged alpine oak (#6F4B2F)
    ("AgedTimber", "wood", (0.90, 0.88, 0.86, 1.0)),
    # Neutral grey staggered slate shingle texture tinted to weathered blue-slate (#425268)
    ("SlateRoof", "slate", (0.38, 0.62, 1.00, 1.0)),
    # Warm sunlit interior glow + soft diagonal sky sheen
    ("WarmGlass", "glass", (1.00, 0.98, 0.92, 1.0)),
    # Verdigris copper (bright COLOR_0) + dark forged iron patina (cool dark COLOR_0 >= 0.27 lin)
    ("IronCopper", "copper", (1.00, 1.00, 1.00, 1.0)),
]


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def ao_col(
    v: float, r_mul: float = 1.0, g_mul: float = 1.0, b_mul: float = 1.0
) -> tuple[float, float, float, float]:
    """Smooth sRGB vertex colour kept >= 0.60 sRGB (linear >= 0.32 >= 0.27)."""
    v = max(0.64, min(1.0, v))
    return (
        max(0.60, clamp01(v * r_mul)),
        max(0.60, clamp01(v * g_mul)),
        max(0.60, clamp01(v * b_mul)),
        1.0,
    )


def iron_col(v: float = 0.64) -> tuple[float, float, float, float]:
    """Cool dark forged-iron patina tint on `IronCopper` (linear >= 0.30 >= 0.27)."""
    return (
        max(0.58, clamp01(v * 0.94)),
        max(0.58, clamp01(v * 0.92)),
        max(0.66, clamp01(v * 1.12)),
        1.0,
    )


def copper_col(v: float = 0.96) -> tuple[float, float, float, float]:
    """Bright alpine verdigris copper vertex tint on `IronCopper`."""
    return (
        max(0.76, clamp01(v * 0.96)),
        max(0.80, clamp01(v * 1.00)),
        max(0.78, clamp01(v * 0.98)),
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
    """Create export-safe Blender materials (TexImage * VertexColor -> BSDF).
    `baseColorFactor` is written cleanly in `sanitize_gltf` and spliced into the
    Blender node tree before rendering the Cycles preview so preview == glTF."""
    mats: list[bpy.types.Material] = []
    img_cache: dict[str, bpy.types.Image] = {}
    for name, tex_key, _factor in MATERIAL_DEFS:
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

        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Col"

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
        mats.append(mat)
    return mats


def apply_preview_base_color_factors(mats: list[bpy.types.Material]) -> None:
    """Splice each material's linear `baseColorFactor` into the Blender shader
    graph AFTER glTF export so the Cycles preview matches Godot's glTF multiply."""
    for mat, (_name, _tex_key, factor) in zip(mats, MATERIAL_DEFS):
        if all(abs(c - 1.0) < 1e-4 for c in factor[:3]):
            continue
        nt = mat.node_tree
        bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        bc_in = bsdf.inputs["Base Color"]
        if not bc_in.links:
            continue
        src_sock = bc_in.links[0].from_socket
        nt.links.remove(bc_in.links[0])

        rgb = nt.nodes.new("ShaderNodeRGB")
        rgb.outputs["Color"].default_value = factor
        mul = nt.nodes.new("ShaderNodeMix")
        mul.data_type = "RGBA"
        mul.blend_type = "MULTIPLY"
        mul.inputs["Factor"].default_value = 1.0
        nt.links.new(src_sock, mul.inputs["A"])
        nt.links.new(rgb.outputs["Color"], mul.inputs["B"])
        nt.links.new(mul.outputs["Result"], bc_in)


# ---------------------------------------------------------------------------
# Strictly outward-wound closed manifold geometry helpers
# ---------------------------------------------------------------------------


def _auto_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_STONE:
        if az >= ax and az >= ay:
            return (p.x / 2.2, p.y / 2.2)
        return ((p.x if ay >= ax else p.y) / 2.4, p.z / 1.8)
    if mat_idx == MAT_SLATE:
        if az >= ax and az >= ay:
            return (p.x / 2.2, p.y / 2.2)
        return ((p.x if ay >= ax else p.y) / 2.2, p.z / 2.0)
    if mat_idx == MAT_IRON_COPPER:
        if az >= ax and az >= ay:
            return (p.x / 1.6, p.y / 1.6)
        return ((p.x if ay >= ax else p.y) / 1.6, p.z / 2.0)
    if mat_idx == MAT_TIMBER:
        if az >= ax and az >= ay:
            return (p.x / 1.4, p.y / 1.4)
        return ((p.x if ay >= ax else p.y) / 1.2, p.z / 1.8)
    # Plaster & glass fallback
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
    grain_axis: str | None = None,
    pane_uv_face: str | None = None,
) -> None:
    """Closed outward-wound box. Optional `grain_axis` ('x','y','z') aligns timber
    UV.v along that axis; `pane_uv_face` ('-y','+y') maps 0.04..0.96 for window glass."""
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
        ("bot", [0, 3, 2, 1], Vector((0, 0, -1))),
        ("top", [4, 5, 6, 7], Vector((0, 0, 1))),
        ("-y", [0, 1, 5, 4], Vector((0, -1, 0))),
        ("+x", [1, 2, 6, 5], Vector((1, 0, 0))),
        ("+y", [2, 3, 7, 6], Vector((0, 1, 0))),
        ("-x", [3, 0, 4, 7], Vector((-1, 0, 0))),
    ]
    for tag, idxs, out_n in faces:
        uvs = None
        if pane_uv_face == tag:
            # Map full 0.04..0.96 pane onto glass_warm_wine.png
            uvs = [(0.04, 0.04), (0.96, 0.04), (0.96, 0.96), (0.04, 0.96)]
        elif grain_axis is not None:
            uvs = []
            for i in idxs:
                p = pts[i]
                if grain_axis == "x":
                    # Grain along X -> V = x, U = y or z
                    u_c = p.z if abs(out_n.y) > 0.5 else p.y
                    uvs.append((u_c / 0.9, p.x / 1.6))
                elif grain_axis == "y":
                    u_c = p.z if abs(out_n.x) > 0.5 else p.x
                    uvs.append((u_c / 0.9, p.y / 1.6))
                else:
                    u_c = p.x if abs(out_n.y) > 0.5 else p.y
                    uvs.append((u_c / 0.9, p.z / 1.6))
        add_face(
            bm, uv, col, [vs[i] for i in idxs], out_n, mat_idx, [cs[i] for i in idxs], uvs
        )


def add_extruded_poly_z(
    bm: bmesh.types.BMesh,
    uv,
    col,
    ring_xy: list[tuple[float, float]],
    z0: float,
    z1: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
) -> None:
    """Closed manifold prism extruded along Z from a convex/star CCW XY polygon."""
    n = len(ring_xy)
    v0 = [bm.verts.new(Vector((x, y, z0))) for x, y in ring_xy]
    v1 = [bm.verts.new(Vector((x, y, z1))) for x, y in ring_xy]
    cx = sum(x for x, _ in ring_xy) / n
    cy = sum(y for _, y in ring_xy) / n

    add_face(bm, uv, col, list(reversed(v0)), Vector((0, 0, -1)), mat_idx, [c_bot] * n)
    add_face(bm, uv, col, v1, Vector((0, 0, 1)), mat_idx, [c_top] * n)
    for i in range(n):
        j = (i + 1) % n
        mx = 0.5 * (ring_xy[i][0] + ring_xy[j][0])
        my = 0.5 * (ring_xy[i][1] + ring_xy[j][1])
        dx = ring_xy[j][0] - ring_xy[i][0]
        dy = ring_xy[j][1] - ring_xy[i][1]
        out_n = Vector((dy, -dx, 0.0))
        if out_n.dot(Vector((mx - cx, my - cy, 0.0))) < 0.0:
            out_n = -out_n
        add_face(bm, uv, col, [v0[i], v0[j], v1[j], v1[i]], out_n, mat_idx, [c_bot, c_bot, c_top, c_top])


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
    slope_uv: bool = False,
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

    add_face(bm, uv, col, list(reversed(v0)), Vector((-1, 0, 0)), mat_idx, list(reversed(c_ring)))
    add_face(bm, uv, col, v1, Vector((1, 0, 0)), mat_idx, c_ring)
    for i in range(n):
        j = (i + 1) % n
        my = 0.5 * (ring_yz[i][0] + ring_yz[j][0])
        mz = 0.5 * (ring_yz[i][1] + ring_yz[j][1])
        dy = ring_yz[j][0] - ring_yz[i][0]
        dz_e = ring_yz[j][1] - ring_yz[i][1]
        out_n = Vector((0.0, dz_e, -dy))
        if out_n.dot(Vector((0.0, my - cy, mz - cz))) < 0.0:
            out_n = -out_n
        uvs = None
        if slope_uv:
            # Map U along X (ridge) and V along true slope distance (increases up toward ridge)
            s_len = math.hypot(dy, dz_e)
            if s_len > 0.5:
                y_i, z_i = ring_yz[i]
                y_j, z_j = ring_yz[j]
                # Measure slope distance from lower eave upward
                s_i = math.hypot(y_i, z_i - zmin) / 2.2
                s_j = math.hypot(y_j, z_j - zmin) / 2.2
                # Use height-based consistent slope coordinate so courses run horizontally
                v_i = (z_i - zmin) / 1.55
                v_j = (z_j - zmin) / 1.55
                uvs = [(x0 / 2.2, v_i), (x0 / 2.2, v_j), (x1 / 2.2, v_j), (x1 / 2.2, v_i)]
                # Match vertex order [v0[i], v0[j], v1[j], v1[i]]
        add_face(
            bm, uv, col,
            [v0[i], v0[j], v1[j], v1[i]],
            out_n, mat_idx,
            [c_ring[i], c_ring[j], c_ring[j], c_ring[i]],
            uvs,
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
    slope_uv: bool = False,
) -> None:
    """Closed manifold prism extruded along Y from an XZ polygon."""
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
        uvs = None
        if slope_uv:
            s_len = math.hypot(dx, dz_e)
            if s_len > 0.35:
                v_i = (ring_xz[i][1] - zmin) / 1.45
                v_j = (ring_xz[j][1] - zmin) / 1.45
                uvs = [(y0 / 2.0, v_i), (y0 / 2.0, v_j), (y1 / 2.0, v_j), (y1 / 2.0, v_i)]
        add_face(
            bm, uv, col,
            [v0[i], v0[j], v1[j], v1[i]],
            out_n, mat_idx,
            [c_ring[i], c_ring[j], c_ring[j], c_ring[i]],
            uvs,
        )


def add_frustum_ring_z(
    bm: bmesh.types.BMesh,
    uv,
    col,
    ring_bot: list[tuple[float, float]],
    z0: float,
    ring_top: list[tuple[float, float]],
    z1: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
) -> None:
    """Closed manifold tapered frustum between two matching-length CCW XY rings."""
    n = len(ring_bot)
    v0 = [bm.verts.new(Vector((x, y, z0))) for x, y in ring_bot]
    v1 = [bm.verts.new(Vector((x, y, z1))) for x, y in ring_top]
    cx = sum(x for x, _ in ring_bot) / n
    cy = sum(y for _, y in ring_bot) / n

    add_face(bm, uv, col, list(reversed(v0)), Vector((0, 0, -1)), mat_idx, [c_bot] * n)
    add_face(bm, uv, col, v1, Vector((0, 0, 1)), mat_idx, [c_top] * n)
    for i in range(n):
        j = (i + 1) % n
        mx = 0.25 * (ring_bot[i][0] + ring_bot[j][0] + ring_top[i][0] + ring_top[j][0])
        my = 0.25 * (ring_bot[i][1] + ring_bot[j][1] + ring_top[i][1] + ring_top[j][1])
        out_n = Vector((mx - cx, my - cy, 0.25))
        add_face(bm, uv, col, [v0[i], v0[j], v1[j], v1[i]], out_n, mat_idx, [c_bot, c_bot, c_top, c_top])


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
    for idxs in ([0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]):
        fc = sum((pts[i] for i in idxs), Vector((0, 0, 0))) / 4.0
        add_face(bm, uv, col, [vs[i] for i in idxs], fc - ctr, mat_idx, [cs[i] for i in idxs])


def add_octa_spire_finial(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    cy: float,
    z0: float,
    z_top: float,
    r_base: float,
    mat_idx: int,
    c_lo: tuple[float, float, float, float],
    c_hi: tuple[float, float, float, float],
) -> None:
    """Compact octagonal verdigris-copper finial (collar + orb + needle cone)."""
    segs = 6
    h = z_top - z0

    def ring(r: float) -> list[tuple[float, float]]:
        return [
            (cx + r * math.cos(2.0 * math.pi * i / segs), cy + r * math.sin(2.0 * math.pi * i / segs))
            for i in range(segs)
        ]

    # Flared base collar
    add_frustum_ring_z(bm, uv, col, ring(r_base * 1.35), z0, ring(r_base * 0.72), z0 + h * 0.24, mat_idx, c_lo, c_hi)
    # Moulded mid orb
    add_frustum_ring_z(bm, uv, col, ring(r_base * 0.65), z0 + h * 0.22, ring(r_base * 1.05), z0 + h * 0.38, mat_idx, c_lo, c_hi)
    add_frustum_ring_z(bm, uv, col, ring(r_base * 1.05), z0 + h * 0.38, ring(r_base * 0.45), z0 + h * 0.54, mat_idx, c_hi, c_hi)
    # Tapered spire needle (closed tiny flat cap so manifold & non-degenerate)
    add_frustum_ring_z(bm, uv, col, ring(r_base * 0.45), z0 + h * 0.54, ring(0.015), z_top, mat_idx, c_lo, c_hi)


# ---------------------------------------------------------------------------
# Architectural component builders
# ---------------------------------------------------------------------------


def add_chamfered_pier(
    bm: bmesh.types.BMesh,
    uv,
    col,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    ch_left: float,
    ch_right: float,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
) -> None:
    """Chamfered stone arcade pier. `ch_left`/`ch_right` can be 0 on flush X = ±4.0 party edge."""
    ring = []
    # Front-left (-Y, -X)
    if ch_left > 1e-4:
        ring.append((x0, y0 + ch_left))
        ring.append((x0 + ch_left, y0))
    else:
        ring.append((x0, y0))
    # Front-right (-Y, +X)
    if ch_right > 1e-4:
        ring.append((x1 - ch_right, y0))
        ring.append((x1, y0 + ch_right))
    else:
        ring.append((x1, y0))
    # Back-right (+Y, +X)
    if ch_right > 1e-4:
        ring.append((x1, y1 - ch_right))
        ring.append((x1 - ch_right, y1))
    else:
        ring.append((x1, y1))
    # Back-left (+Y, -X)
    if ch_left > 1e-4:
        ring.append((x0 + ch_left, y1))
        ring.append((x0, y1 - ch_left))
    else:
        ring.append((x0, y1))
    add_extruded_poly_z(bm, uv, col, ring, z0, z1, MAT_STONE, c_bot, c_top)


def add_chamfered_arch_spandrel(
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
    """Closed-manifold vaulted stone arch spandrel with stepped chamfered archivolt
    voussoirs and projecting central keystone."""
    c_wall_lo = ao_col(0.84, 0.98, 0.99, 1.02)
    c_wall_hi = ao_col(0.96, 1.00, 1.00, 1.00)
    c_sof_f = ao_col(0.76, 0.95, 0.97, 1.03)
    c_sof_b = ao_col(0.68, 0.93, 0.96, 1.04)
    c_vous = ao_col(0.98, 1.00, 1.00, 0.99)

    pts = []
    for i in range(segs + 1):
        theta = math.pi * i / segs
        x = cx + math.cos(theta) * half_span
        z = z_spring + math.sin(theta) * arch_rise
        pts.append((x, z))

    # Build each segment wedge as a closed manifold prism extruded along Y
    for i in range(segs):
        x0, z0 = pts[i]
        x1, z1 = pts[i + 1]
        # pts go from right (+half_span) to left (-half_span) as theta goes 0..pi
        ring = [(x0, z0), (x0, z_top), (x1, z_top), (x1, z1)]
        add_extruded_poly_y(bm, uv, col, ring, y_front, y_back, MAT_STONE, c_sof_f, c_wall_hi)

        # Proud stepped chamfered archivolt / voussoir band on front face (-Y)
        th0 = math.pi * i / segs
        th1 = math.pi * (i + 1) / segs
        th_m = 0.5 * (th0 + th1)
        is_key = (i == segs // 2 - 1) or (i == segs // 2)
        radial_h = 0.24 if is_key else (0.20 if i % 2 == 0 else 0.17)
        protrude = 0.045 if is_key else (0.032 if i % 2 == 0 else 0.022)
        # Inner ring sits slightly recessed from intrados for chamfered edge step
        r_in_x = half_span - 0.01
        r_in_z = arch_rise - 0.01
        r_out_x = half_span + radial_h
        r_out_z = arch_rise + radial_h * 0.95
        v_ring = [
            (cx + math.cos(th0) * r_in_x, z_spring + math.sin(th0) * r_in_z),
            (cx + math.cos(th0) * r_out_x, min(z_top - 0.02, z_spring + math.sin(th0) * r_out_z)),
            (cx + math.cos(th1) * r_out_x, min(z_top - 0.02, z_spring + math.sin(th1) * r_out_z)),
            (cx + math.cos(th1) * r_in_x, z_spring + math.sin(th1) * r_in_z),
        ]
        add_extruded_poly_y(
            bm, uv, col, v_ring, y_front - protrude, y_front + 0.03,
            MAT_STONE, c_wall_lo, c_vous,
        )

    # Central projecting chamfered keystone block at crown
    kw = 0.15
    kz0 = z_spring + arch_rise - 0.03
    kz1 = min(z_top + 0.02, kz0 + 0.34)
    key_ring = [
        (cx - kw * 0.82, kz0),
        (cx + kw * 0.82, kz0),
        (cx + kw * 1.15, kz1),
        (cx - kw * 1.15, kz1),
    ]
    add_extruded_poly_y(
        bm, uv, col, key_ring, y_front - 0.065, y_front + 0.04,
        MAT_STONE, c_wall_lo, c_vous,
    )


def add_window_unit(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    wall_y: float,
    cz: float,
    width: float,
    height: float,
    face_sign: float,  # -1.0 for front (-Y), +1.0 for rear (+Y)
    cols_m: int = 2,
    rows_m: int = 2,
    stone_trim: bool = True,
    iron_guard: bool = False,
) -> None:
    """Mullioned window with WarmGlass pane, chunky timber surround, optional stone
    sill/lintel and forged-iron balconette guard."""
    hw = width * 0.5
    hh = height * 0.5
    c_wd_lo = ao_col(0.80, 0.98, 0.94, 0.88)
    c_wd_hi = ao_col(0.95, 1.00, 0.96, 0.92)
    c_st_lo = ao_col(0.86, 0.98, 0.99, 1.01)
    c_st_hi = ao_col(0.98, 1.00, 1.00, 1.00)
    c_gl_lo = ao_col(0.90, 1.00, 0.98, 0.94)
    c_gl_hi = ao_col(1.00, 1.00, 1.00, 0.98)

    def box_y(u0: float, u1: float, d0: float, d1: float, z0: float, z1: float, mat: int, cb, ct, ga=None, puv=None):
        if face_sign < 0.0:
            y0, y1 = wall_y - d1, wall_y - d0
        else:
            y0, y1 = wall_y + d0, wall_y + d1
        add_box(bm, uv, col, cx + u0, cx + u1, y0, y1, cz + z0, cz + z1, mat, cb, ct, grain_axis=ga, pane_uv_face=puv)

    pane_tag = "-y" if face_sign < 0.0 else "+y"
    # Warm glowing glass pane recessed inside outer casing
    box_y(-hw + 0.02, hw - 0.02, -0.02, 0.035, -hh + 0.02, hh - 0.02, MAT_GLASS, c_gl_lo, c_gl_hi, puv=pane_tag)

    # Outer timber casing
    ft = 0.085
    box_y(-hw - ft, hw + ft, -0.02, 0.095, hh - 0.01, hh + ft, MAT_TIMBER, c_wd_lo, c_wd_hi, ga="x")
    box_y(-hw - ft, hw + ft, -0.02, 0.095, -hh - ft, -hh + 0.01, MAT_TIMBER, c_wd_lo, c_wd_hi, ga="x")
    box_y(-hw - ft, -hw + 0.02, -0.02, 0.09, -hh, hh, MAT_TIMBER, c_wd_lo, c_wd_hi, ga="z")
    box_y(hw - 0.02, hw + ft, -0.02, 0.09, -hh, hh, MAT_TIMBER, c_wd_lo, c_wd_hi, ga="z")

    # Interior cross mullions
    for ci in range(1, cols_m):
        ux = -hw + width * (ci / cols_m)
        box_y(ux - 0.028, ux + 0.028, 0.02, 0.075, -hh + 0.01, hh - 0.01, MAT_TIMBER, c_wd_lo, c_wd_hi, ga="z")
    for ri in range(1, rows_m):
        uz = -hh + height * (ri / rows_m)
        box_y(-hw + 0.01, hw - 0.01, 0.02, 0.075, uz - 0.028, uz + 0.028, MAT_TIMBER, c_wd_lo, c_wd_hi, ga="x")

    # Dressed ashlar sill & moulded header lintel
    if stone_trim:
        box_y(-hw - ft - 0.06, hw + ft + 0.06, -0.02, 0.17, -hh - ft - 0.10, -hh - ft + 0.02, MAT_STONE, c_st_lo, c_st_hi)
        box_y(-hw - ft - 0.05, hw + ft + 0.05, -0.02, 0.14, hh + ft - 0.01, hh + ft + 0.13, MAT_STONE, c_st_lo, c_st_hi)

    # Compact wrought-iron lower window rail / flower-box guard
    if iron_guard:
        c_ir_lo = iron_col(0.62)
        c_ir_hi = iron_col(0.70)
        box_y(-hw - 0.06, hw + 0.06, 0.12, 0.17, -hh + 0.18, -hh + 0.23, MAT_IRON_COPPER, c_ir_lo, c_ir_hi)
        for bx in (-hw - 0.04, 0.0, hw + 0.04):
            box_y(bx - 0.022, bx + 0.022, 0.12, 0.165, -hh - 0.08, -hh + 0.21, MAT_IRON_COPPER, c_ir_lo, c_ir_hi)
        # Side return bars into wall
        for sx in (-hw - 0.04, hw + 0.04):
            box_y(sx - 0.02, sx + 0.02, 0.00, 0.15, -hh + 0.18, -hh + 0.22, MAT_IRON_COPPER, c_ir_lo, c_ir_hi)


def build_oldtown_arcade(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Colour ramps (all >= 0.60 sRGB -> >= 0.32 linear >= 0.27)
    c_st_deep = ao_col(0.72, 0.94, 0.97, 1.04)
    c_st_lo = ao_col(0.84, 0.97, 0.99, 1.02)
    c_st_hi = ao_col(0.98, 1.00, 1.00, 1.00)

    c_pl_lo = ao_col(0.86, 0.99, 1.00, 0.98)
    c_pl_hi = ao_col(0.99, 1.00, 1.00, 1.00)

    c_wd_lo = ao_col(0.78, 0.98, 0.94, 0.88)
    c_wd_hi = ao_col(0.95, 1.00, 0.96, 0.92)

    c_sl_lo = ao_col(0.82, 0.96, 0.98, 1.03)
    c_sl_hi = ao_col(0.98, 0.99, 1.00, 1.02)

    c_gl_lo = ao_col(0.90, 1.00, 0.98, 0.94)
    c_gl_hi = ao_col(1.00, 1.00, 1.00, 0.98)

    c_cu_lo = copper_col(0.84)
    c_cu_hi = copper_col(0.98)
    c_ir_lo = iron_col(0.62)
    c_ir_hi = iron_col(0.70)

    # Coordinate contract (Blender Z-up, front = -Y -> glTF +Z):
    # X in [-4.00, +4.00] STRICTLY
    # Main wall body: Y in [-4.20, +4.20]
    # Oriel & eaves:  Y in [-4.48, +4.48] (strictly within ±4.50)
    # Buried plinth:  Z = -1.60 .. +0.03 (loggia floor = +0.03 m)
    # Total height:   Z = +12.60 m

    # =========================================================================
    # 1. Buried Ashlar Stone Foundation Plinth & Loggia Floor (Z = -1.60..+0.03)
    # =========================================================================
    add_box(bm, uv, col, -4.00, 4.00, -4.20, 4.20, FOOT_Z0, FLOOR_Z, MAT_STONE, c_st_deep, c_st_hi)

    # =========================================================================
    # 2. Ground Floor (Z = 0.03..3.46 m): 3-Arch Stone Arcade (Lauben) & Shopfronts
    # =========================================================================
    z_g1_top = 3.46
    y_front = -4.20
    y_pier_back = -3.64
    y_shop_wall = -2.62
    y_rear = 4.20

    # Solid rear ground-floor stone block behind the shaded pedestrian loggia
    # Closed at X = ±4.00 from Y = -2.62 to +4.20!
    add_box(bm, uv, col, -4.00, 4.00, y_shop_wall, y_rear, FLOOR_Z, z_g1_top, MAT_STONE, c_st_lo, c_st_hi)

    # Three chamfered stone arcade bays along Y = -4.20..-3.64:
    # End half-piers flush at X = ±4.00 so neighbouring arcades join seamlessly
    pier_specs = [
        (-4.00, -3.66, 0.00, 0.06),  # Left half-pier (flush at -4.00)
        (-1.64, -1.06, 0.06, 0.06),  # Center-left full pier
        (1.06, 1.64, 0.06, 0.06),    # Center-right full pier
        (3.66, 4.00, 0.06, 0.00),    # Right half-pier (flush at +4.00)
    ]
    z_spring = 2.24
    for px0, px1, chl, chr_ in pier_specs:
        # Chamfered plinth collar at base (strictly inside X = ±4.00)
        cx0 = max(-4.00, px0 - (0.04 if chl > 0 else 0.0))
        cx1 = min(4.00, px1 + (0.04 if chr_ > 0 else 0.0))
        add_chamfered_pier(
            bm, uv, col, cx0, cx1, y_front - 0.03, y_pier_back + 0.03,
            FLOOR_Z, 0.44, chl, chr_, c_st_lo, c_st_hi,
        )
        # Main chamfered pier shaft
        add_chamfered_pier(
            bm, uv, col, px0, px1, y_front, y_pier_back,
            0.44, z_spring - 0.16, chl, chr_, c_st_lo, c_st_hi,
        )
        # Moulded impost capital
        add_chamfered_pier(
            bm, uv, col, cx0, cx1, y_front - 0.04, y_pier_back + 0.04,
            z_spring - 0.16, z_spring, chl, chr_, c_st_lo, c_st_hi,
        )
        # Solid stone spandrel block above pier capital up to belt course
        add_box(bm, uv, col, px0, px1, y_front, y_pier_back, z_spring, z_g1_top, MAT_STONE, c_st_lo, c_st_hi)

    # Three vaulted chamfered stone arches with stepped voussoirs & keystones
    arch_bays = [
        (-2.65, 1.01, 0.78),  # Left bay (-3.66..-1.64)
        (0.00, 1.06, 0.84),   # Center hero bay (-1.06..+1.06)
        (2.65, 1.01, 0.78),   # Right bay (+1.64..+3.66)
    ]
    for acx, ahw, arise in arch_bays:
        add_chamfered_arch_spandrel(
            bm, uv, col, acx, ahw, y_front, y_pier_back,
            z_spring, z_g1_top, arise, segs=8,
        )

    # Shaded loggia coffered ceiling slab (Z = 3.08..3.46) — leaves X = ±4.00 OPEN below Z = 2.94!
    add_box(bm, uv, col, -4.00, 4.00, y_pier_back, y_shop_wall, 3.08, z_g1_top, MAT_TIMBER, ao_col(0.72), ao_col(0.84), grain_axis="x")
    # Exposed transverse oak ceiling beams inside loggia (end beams flush to X = ±4.00)
    for bx0, bx1 in ((-4.00, -3.82), (-1.46, -1.24), (-0.11, 0.11), (1.24, 1.46), (3.82, 4.00)):
        add_box(bm, uv, col, bx0, bx1, y_pier_back, y_shop_wall, 2.92, 3.10, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="y")

    # Hanging forged-iron lantern in the center loggia bay
    add_box(bm, uv, col, -0.025, 0.025, -3.22, -3.17, 2.66, 2.94, MAT_IRON_COPPER, c_ir_lo, c_ir_hi)
    add_box(bm, uv, col, -0.15, 0.15, -3.34, -3.05, 2.60, 2.68, MAT_IRON_COPPER, c_ir_lo, c_ir_hi)
    add_box(bm, uv, col, -0.11, 0.11, -3.30, -3.09, 2.34, 2.60, MAT_GLASS, c_gl_lo, c_gl_hi, pane_uv_face="-y")
    add_box(bm, uv, col, -0.13, 0.13, -3.32, -3.07, 2.28, 2.35, MAT_IRON_COPPER, c_ir_lo, c_ir_hi)

    # Recessed center merchant oak doorway inside loggia (at Y = -2.62)
    # Stone threshold step + heavy timber frame + recessed oak door + glowing transom lite
    add_box(bm, uv, col, -0.78, 0.78, y_shop_wall - 0.14, y_shop_wall, FLOOR_Z, 0.13, MAT_STONE, c_st_lo, c_st_hi)
    add_box(bm, uv, col, -0.68, 0.68, y_shop_wall - 0.08, y_shop_wall, 0.13, 2.52, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="z")
    # Door frame surround & lintel
    add_box(bm, uv, col, -0.78, -0.64, y_shop_wall - 0.14, y_shop_wall, 0.13, 2.60, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="z")
    add_box(bm, uv, col, 0.64, 0.78, y_shop_wall - 0.14, y_shop_wall, 0.13, 2.60, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="z")
    add_box(bm, uv, col, -0.82, 0.82, y_shop_wall - 0.16, y_shop_wall, 2.52, 2.68, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="x")
    # Glowing upper glass door transom + forged-iron strap bands
    add_box(bm, uv, col, -0.54, 0.54, y_shop_wall - 0.11, y_shop_wall - 0.05, 1.98, 2.42, MAT_GLASS, c_gl_lo, c_gl_hi, pane_uv_face="-y")
    add_box(bm, uv, col, -0.56, 0.56, y_shop_wall - 0.13, y_shop_wall - 0.06, 1.92, 2.00, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="x")
    for hz in (0.68, 1.56):
        add_box(bm, uv, col, -0.62, -0.10, y_shop_wall - 0.11, y_shop_wall - 0.06, hz, hz + 0.06, MAT_IRON_COPPER, c_ir_lo, c_ir_hi)
    # Door handle plate
    add_box(bm, uv, col, 0.42, 0.52, y_shop_wall - 0.13, y_shop_wall - 0.06, 1.02, 1.24, MAT_IRON_COPPER, c_ir_lo, c_ir_hi)

    # Recessed lit merchant shopfront windows in left & right arcade bays (Y = -2.62)
    for sx in (-2.65, 2.65):
        # Projecting stone stallriser / shop display sill
        add_box(bm, uv, col, sx - 0.88, sx + 0.88, y_shop_wall - 0.18, y_shop_wall, FLOOR_Z, 0.78, MAT_STONE, c_st_lo, c_st_hi)
        add_box(bm, uv, col, sx - 0.94, sx + 0.94, y_shop_wall - 0.24, y_shop_wall, 0.74, 0.86, MAT_STONE, c_st_lo, c_st_hi)
        # Wide warm-lit shop display window (3x2 timber muntins)
        add_window_unit(
            bm, uv, col, sx, y_shop_wall, 1.72, 1.62, 1.56,
            face_sign=-1.0, cols_m=3, rows_m=2, stone_trim=False, iron_guard=False,
        )
        # Heavy timber fascia sign board over shop window inside loggia
        add_box(bm, uv, col, sx - 0.92, sx + 0.92, y_shop_wall - 0.14, y_shop_wall, 2.54, 2.82, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="x")

    # Continuous dressed stone belt stringcourse separating ground arcade & upper plaster
    add_box(bm, uv, col, -4.00, 4.00, y_front - 0.07, y_rear + 0.05, z_g1_top - 0.06, z_g1_top + 0.14, MAT_STONE, c_st_lo, c_st_hi)

    # =========================================================================
    # 3. Upper Storeys (Z = 3.60..8.82 m): Sage-Cream Plaster + Stone Quoins
    # =========================================================================
    z_g2_bot = 3.60
    z_g2_top = 6.36
    z_g3_top = 8.82
    y_up_front = -4.12  # Slight architectural setback behind arcade line (-4.20) so oriel pops!

    # Closed upper main volume (flush party walls at X = ±4.00, no side windows!)
    add_box(bm, uv, col, -4.00, 4.00, y_up_front, y_rear, z_g2_bot, z_g3_top, MAT_PLASTER, c_pl_lo, c_pl_hi)

    # Alternating dressed stone corner quoins on front corners (strictly X in [-4.00, +4.00])
    for qi in range(10):
        qz0 = z_g2_bot + 0.06 + qi * 0.50
        qz1 = qz0 + 0.38
        qw = 0.44 if qi % 2 == 0 else 0.30
        # Left front corner quoin (flush at X = -4.00, proud to y_up_front - 0.06)
        add_box(bm, uv, col, -4.00, -4.00 + qw, y_up_front - 0.06, y_up_front + 0.02, qz0, qz1, MAT_STONE, c_st_lo, c_st_hi)
        # Right front corner quoin (flush at X = +4.00, proud to y_up_front - 0.06)
        add_box(bm, uv, col, 4.00 - qw, 4.00, y_up_front - 0.06, y_up_front + 0.02, qz0, qz1, MAT_STONE, c_st_lo, c_st_hi)

    # Subtle horizontal moulded stone stringcourse between 2nd & 3rd floor
    # Projects 3 cm proud of quoins (-0.09 vs -0.06) so zero coplanar z-fighting!
    add_box(bm, uv, col, -4.00, -1.24, y_up_front - 0.09, y_up_front + 0.01, z_g2_top - 0.07, z_g2_top + 0.06, MAT_STONE, c_st_lo, c_st_hi)
    add_box(bm, uv, col, 1.24, 4.00, y_up_front - 0.09, y_up_front + 0.01, z_g2_top - 0.07, z_g2_top + 0.06, MAT_STONE, c_st_lo, c_st_hi)
    # Rear 2nd/3rd belt line
    add_box(bm, uv, col, -4.00, 4.00, y_rear - 0.02, y_rear + 0.06, z_g2_top - 0.07, z_g2_top + 0.06, MAT_STONE, c_st_lo, c_st_hi)

    # =========================================================================
    # 4. Projecting 2nd-Floor Timber Oriel (Erker) Bay (glTF Z <= +4.495 m!)
    # =========================================================================
    # Canted trapezoidal plan: wide against wall (X = ±1.20 at Y = -4.12),
    # angled 45 deg facets out to front face (X = ±0.84 at Y = -4.46 -> 0.34 m projection).
    or_y_wall = y_up_front + 0.02
    or_y_face = -4.44
    or_w_wall = 1.20
    or_w_face = 0.84

    or_ring_body = [
        (-or_w_wall, or_y_wall),
        (-or_w_face, or_y_face),
        (or_w_face, or_y_face),
        (or_w_wall, or_y_wall),
    ]
    or_ring_trim = [
        (-(or_w_wall + 0.06), or_y_wall),
        (-(or_w_face + 0.04), or_y_face - 0.03),
        (or_w_face + 0.04, or_y_face - 0.03),
        (or_w_wall + 0.06, or_y_wall),
    ]
    or_ring_corb_bot = [
        (-0.92, or_y_wall),
        (-0.62, or_y_wall - 0.10),
        (0.62, or_y_wall - 0.10),
        (0.92, or_y_wall),
    ]

    # Stepped flared stone/timber corbel base under oriel (Z = 3.58..4.08)
    add_frustum_ring_z(bm, uv, col, or_ring_corb_bot, 3.58, or_ring_body, 4.02, MAT_STONE, c_st_lo, c_st_hi)
    for cbx in (-0.72, 0.0, 0.72):
        add_oriented_beam(
            bm, uv, col,
            Vector((cbx, or_y_wall - 0.02, 3.60)),
            Vector((cbx, or_y_face + 0.06, 4.04)),
            0.09, 0.09, MAT_TIMBER, c_wd_lo, c_wd_hi,
        )

    # Lower sill collar of oriel
    add_extruded_poly_z(bm, uv, col, or_ring_trim, 4.02, 4.14, MAT_TIMBER, c_wd_lo, c_wd_hi)
    # Oriel plaster apron & upper body (Z = 4.14..5.96)
    add_extruded_poly_z(bm, uv, col, or_ring_body, 4.14, 5.96, MAT_PLASTER, c_pl_lo, c_pl_hi)
    # Mid timber window sill ledge across canted bay
    add_extruded_poly_z(bm, uv, col, or_ring_trim, 4.66, 4.76, MAT_TIMBER, c_wd_lo, c_wd_hi)
    # Upper timber cornice under copper tent roof
    add_extruded_poly_z(bm, uv, col, or_ring_trim, 5.88, 6.00, MAT_TIMBER, c_wd_lo, c_wd_hi)

    # Heavy vertical timber corner posts on the 4 oriel corners
    for ox, oy in ((-or_w_wall + 0.06, or_y_wall - 0.04), (-or_w_face, or_y_face + 0.01),
                   (or_w_face, or_y_face + 0.01), (or_w_wall - 0.06, or_y_wall - 0.04)):
        add_box(bm, uv, col, ox - 0.055, ox + 0.055, oy - 0.03, oy + 0.055, 4.12, 5.92, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="z")

    # Decorative half-timber X-braces on the front apron of the oriel (Z = 4.16..4.66)
    add_oriented_beam(bm, uv, col, Vector((-0.78, or_y_face - 0.005, 4.18)), Vector((0.0, or_y_face - 0.005, 4.64)), 0.025, 0.045, MAT_TIMBER, c_wd_lo, c_wd_hi)
    add_oriented_beam(bm, uv, col, Vector((0.78, or_y_face - 0.005, 4.18)), Vector((0.0, or_y_face - 0.005, 4.64)), 0.025, 0.045, MAT_TIMBER, c_wd_lo, c_wd_hi)

    # Oriel front window (2x2 warm lit panes flush at or_y_face = -4.46, mullions out to -4.495)
    add_box(bm, uv, col, -0.74, 0.74, or_y_face - 0.02, or_y_face + 0.02, 4.78, 5.84, MAT_GLASS, c_gl_lo, c_gl_hi, pane_uv_face="-y")
    # Center vertical & horizontal timber mullions on oriel front
    add_box(bm, uv, col, -0.035, 0.035, or_y_face - 0.035, or_y_face + 0.01, 4.76, 5.88, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="z")
    add_box(bm, uv, col, -0.78, 0.78, or_y_face - 0.035, or_y_face + 0.01, 5.28, 5.35, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="x")

    # Canted side panes on the 45-degree facets of the oriel (explicit 0.04..0.96 WarmGlass UVs!)
    for side in (-1.0, 1.0):
        p_in = Vector((side * (or_w_wall - 0.06), or_y_wall - 0.04, 0.0))
        p_out = Vector((side * (or_w_face + 0.02), or_y_face + 0.02, 0.0))
        tang = (p_out - p_in).normalized()
        out_n = Vector((side * 0.707, -0.707, 0.0)).normalized()
        q0 = p_in + tang * 0.05
        q1 = p_out - tang * 0.05
        z_a, z_b = 4.82, 5.80
        # Build closed 6-face canted pane prism with explicit pane UV on outer glass face
        p_in0 = Vector((q0.x - out_n.x * 0.02, q0.y - out_n.y * 0.02, z_a))
        p_in1 = Vector((q1.x - out_n.x * 0.02, q1.y - out_n.y * 0.02, z_a))
        p_ou0 = Vector((q0.x + out_n.x * 0.02, q0.y + out_n.y * 0.02, z_a))
        p_ou1 = Vector((q1.x + out_n.x * 0.02, q1.y + out_n.y * 0.02, z_a))
        pts_g = [
            p_in0, p_in1, p_ou1, p_ou0,
            p_in0 + Vector((0, 0, z_b - z_a)),
            p_in1 + Vector((0, 0, z_b - z_a)),
            p_ou1 + Vector((0, 0, z_b - z_a)),
            p_ou0 + Vector((0, 0, z_b - z_a)),
        ]
        vs_g = [bm.verts.new(p) for p in pts_g]
        cs_g = [c_gl_lo] * 4 + [c_gl_hi] * 4
        ctr_g = sum(pts_g, Vector((0, 0, 0))) / 8.0
        pane_uvs = [(0.04, 0.04), (0.96, 0.04), (0.96, 0.96), (0.04, 0.96)]
        for f_idx, idxs in enumerate(([0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [2, 3, 7, 6], [1, 2, 6, 5], [3, 0, 4, 7])):
            fc = sum((pts_g[i] for i in idxs), Vector((0, 0, 0))) / 4.0
            add_face(
                bm, uv, col, [vs_g[i] for i in idxs], fc - ctr_g, MAT_GLASS,
                [cs_g[i] for i in idxs],
                explicit_uvs=pane_uvs if f_idx == 3 else None,
            )

    # Steep faceted verdigris-copper tent hood crowning the oriel (eave strictly at Y = -4.495!)
    or_roof_bot = [
        (-(or_w_wall + 0.08), or_y_wall),
        (-(or_w_face + 0.05), -4.495),
        (or_w_face + 0.05, -4.495),
        (or_w_wall + 0.08, or_y_wall),
    ]
    or_roof_top = [
        (-0.22, or_y_wall),
        (-0.14, or_y_wall - 0.09),
        (0.14, or_y_wall - 0.09),
        (0.22, or_y_wall),
    ]
    add_frustum_ring_z(bm, uv, col, or_roof_bot, 5.98, or_roof_top, 6.66, MAT_IRON_COPPER, c_cu_lo, c_cu_hi)

    # =========================================================================
    # 5. Front & Rear Windows (2nd & 3rd Floors + Ground Rear)
    # =========================================================================
    # Front 2nd floor flanking windows (with stone trim + wrought-iron balconette guards)
    for fx in (-2.68, 2.68):
        add_window_unit(
            bm, uv, col, fx, y_up_front, 5.06, 1.16, 1.48,
            face_sign=-1.0, cols_m=2, rows_m=2, stone_trim=True, iron_guard=True,
        )

    # Front 3rd floor three rhythmic casement windows (center sits cleanly above oriel hood!)
    for fx in (-2.68, 0.0, 2.68):
        add_window_unit(
            bm, uv, col, fx, y_up_front, 7.62, 1.06, 1.28,
            face_sign=-1.0, cols_m=2, rows_m=2, stone_trim=True, iron_guard=False,
        )

    # Rear facade (Y = +4.20): simple service door + a few simple courtyard windows
    # Rear ground service door with timber frame jambs & stone lintel/threshold (X = -1.65)
    add_box(bm, uv, col, -2.26, -1.04, y_rear - 0.02, y_rear + 0.16, FLOOR_Z, 0.14, MAT_STONE, c_st_lo, c_st_hi)
    add_box(bm, uv, col, -2.14, -1.16, y_rear - 0.04, y_rear + 0.06, 0.14, 2.26, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="z")
    add_box(bm, uv, col, -2.24, -2.12, y_rear - 0.02, y_rear + 0.11, 0.14, 2.28, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="z")
    add_box(bm, uv, col, -1.18, -1.06, y_rear - 0.02, y_rear + 0.11, 0.14, 2.28, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="z")
    add_box(bm, uv, col, -2.30, -1.00, y_rear - 0.02, y_rear + 0.14, 2.24, 2.42, MAT_STONE, c_st_lo, c_st_hi)
    # Rear ground window (X = +1.75)
    add_window_unit(bm, uv, col, 1.75, y_rear, 1.70, 1.02, 1.12, face_sign=1.0, cols_m=2, rows_m=2, stone_trim=True)
    # Rear 2nd floor simple windows (3)
    for rx in (-2.40, 0.0, 2.40):
        add_window_unit(bm, uv, col, rx, y_rear, 5.06, 1.02, 1.24, face_sign=1.0, cols_m=2, rows_m=2, stone_trim=True)
    # Rear 3rd floor simple windows (2)
    for rx in (-1.85, 1.85):
        add_window_unit(bm, uv, col, rx, y_rear, 7.62, 0.96, 1.16, face_sign=1.0, cols_m=2, rows_m=2, stone_trim=True)

    # =========================================================================
    # 6. Steep Weathered Blue-Slate Roof, Eaves, Dormer, Chimney & Copper Finial
    # =========================================================================
    # Eaves-parallel roof (ridge along X = -4.00..+4.00; zero side overhang past ±4.00!)
    z_eave_bot = 8.62
    z_eave_top = 8.86
    z_ridge_top = 11.98
    z_ridge_bot = 11.72
    y_eave = 4.48  # Strictly <= 4.50 in both -Y and +Y!

    # Closed attic gable walls at X = ±4.00 (tucked cleanly inside roof slab)
    attic_ring_yz = [
        (y_up_front, z_g3_top - 0.06),
        (y_rear, z_g3_top - 0.06),
        (0.0, z_ridge_bot + 0.06),
    ]
    add_extruded_poly_x(bm, uv, col, attic_ring_yz, -4.00, 4.00, MAT_PLASTER, c_pl_lo, c_pl_hi)

    # Timber eaves wall-plate & exposed rafter tails along front & rear eaves
    add_box(bm, uv, col, -4.00, 4.00, y_up_front - 0.14, y_up_front + 0.04, 8.66, 8.84, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="x")
    add_box(bm, uv, col, -4.00, 4.00, y_rear - 0.04, y_rear + 0.14, 8.66, 8.84, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="x")
    for ri in range(9):
        rx = -3.60 + ri * 0.90
        # Front rafter tail
        add_box(bm, uv, col, rx - 0.055, rx + 0.055, -y_eave + 0.06, y_up_front + 0.02, 8.56, 8.74, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="y")
        # Rear rafter tail
        add_box(bm, uv, col, rx - 0.055, rx + 0.055, y_rear - 0.02, y_eave - 0.06, 8.56, 8.74, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="y")

    # Front weathered blue-slate roof slope (-Y)
    ring_rf_front = [
        (-y_eave, z_eave_bot),
        (0.0, z_ridge_bot),
        (0.0, z_ridge_top),
        (-y_eave, z_eave_top),
    ]
    add_extruded_poly_x(bm, uv, col, ring_rf_front, -4.00, 4.00, MAT_SLATE, c_sl_lo, c_sl_hi, slope_uv=True)

    # Rear weathered blue-slate roof slope (+Y)
    ring_rf_rear = [
        (0.0, z_ridge_bot),
        (y_eave, z_eave_bot),
        (y_eave, z_eave_top),
        (0.0, z_ridge_top),
    ]
    add_extruded_poly_x(bm, uv, col, ring_rf_rear, -4.00, 4.00, MAT_SLATE, c_sl_lo, c_sl_hi, slope_uv=True)

    # Moulded roof ridge cap beam (Slate + verdigris copper cresting trim)
    add_box(bm, uv, col, -4.00, 4.00, -0.14, 0.14, z_ridge_top - 0.06, z_ridge_top + 0.10, MAT_SLATE, c_sl_lo, c_sl_hi)
    # Verdigris-copper half-round eave gutters along front & rear (strictly within Y = ±4.50, X = ±4.00)
    add_box(bm, uv, col, -4.00, 4.00, -y_eave - 0.015, -y_eave + 0.06, z_eave_bot - 0.03, z_eave_bot + 0.07, MAT_IRON_COPPER, c_cu_lo, c_cu_hi)
    add_box(bm, uv, col, -4.00, 4.00, y_eave - 0.06, y_eave + 0.015, z_eave_bot - 0.03, z_eave_bot + 0.07, MAT_IRON_COPPER, c_cu_lo, c_cu_hi)

    # Central Attic Gable Dormer on Front Roof Slope (-Y)
    dm_w = 0.96
    dm_y_front = -3.66
    dm_y_back = -0.70
    dm_z_bot = 9.18
    dm_z_eave = 10.56
    dm_z_peak = 11.52

    # Dormer plaster body + gable triangle
    add_box(bm, uv, col, -dm_w, dm_w, dm_y_front, dm_y_back, dm_z_bot, dm_z_eave, MAT_PLASTER, c_pl_lo, c_pl_hi)
    dm_gable_xz = [(-dm_w, dm_z_eave - 0.04), (dm_w, dm_z_eave - 0.04), (0.0, dm_z_peak - 0.10)]
    add_extruded_poly_y(bm, uv, col, dm_gable_xz, dm_y_front, dm_y_back, MAT_PLASTER, c_pl_lo, c_pl_hi)

    # Dormer timber corner posts
    for dx in (-dm_w + 0.04, dm_w - 0.04):
        add_box(bm, uv, col, dx - 0.06, dx + 0.06, dm_y_front - 0.04, dm_y_front + 0.06, dm_z_bot, dm_z_eave + 0.04, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="z")

    # Dormer 2x2 warm mullioned window facing -Y
    add_window_unit(bm, uv, col, 0.0, dm_y_front, 9.94, 0.92, 0.96, face_sign=-1.0, cols_m=2, rows_m=2, stone_trim=False)

    # Dormer pitched slate roof slabs (projecting to Y = -3.96, well inside -4.50)
    dm_rt = 0.16
    dm_ov_x = dm_w + 0.24
    ring_d_l = [
        (-dm_ov_x, dm_z_eave - 0.14),
        (0.0, dm_z_peak - 0.02),
        (0.0, dm_z_peak + dm_rt),
        (-dm_ov_x, dm_z_eave - 0.14 + dm_rt),
    ]
    add_extruded_poly_y(bm, uv, col, ring_d_l, dm_y_front - 0.30, dm_y_back + 0.15, MAT_SLATE, c_sl_lo, c_sl_hi, slope_uv=True)
    ring_d_r = [
        (0.0, dm_z_peak - 0.02),
        (dm_ov_x, dm_z_eave - 0.14),
        (dm_ov_x, dm_z_eave - 0.14 + dm_rt),
        (0.0, dm_z_peak + dm_rt),
    ]
    add_extruded_poly_y(bm, uv, col, ring_d_r, dm_y_front - 0.30, dm_y_back + 0.15, MAT_SLATE, c_sl_lo, c_sl_hi, slope_uv=True)
    # Dormer copper ridge cap & proud gable finial + timber gable collar beam
    add_box(bm, uv, col, -dm_w - 0.02, dm_w + 0.02, dm_y_front - 0.06, dm_y_front + 0.04, dm_z_eave - 0.10, dm_z_eave + 0.02, MAT_TIMBER, c_wd_lo, c_wd_hi, grain_axis="x")
    add_box(bm, uv, col, -0.10, 0.10, dm_y_front - 0.34, dm_y_back + 0.10, dm_z_peak + 0.06, dm_z_peak + 0.22, MAT_IRON_COPPER, c_cu_lo, c_cu_hi)
    add_octa_spire_finial(bm, uv, col, 0.0, dm_y_front - 0.22, dm_z_peak + 0.18, dm_z_peak + 0.60, 0.09, MAT_IRON_COPPER, c_cu_lo, c_cu_hi)

    # Hero verdigris-copper finial crowning main roof ridge -> EXACT Z = 12.60 m!
    add_octa_spire_finial(bm, uv, col, 0.0, 0.0, z_ridge_top + 0.02, 12.60, 0.14, MAT_IRON_COPPER, c_cu_lo, c_cu_hi)

    # Tall Corbelled Ashlar Stone Chimney on Rear Roof Slope (+Y, X = +2.30)
    ch_x, ch_y = 2.30, 1.75
    add_box(bm, uv, col, ch_x - 0.44, ch_x + 0.44, ch_y - 0.44, ch_y + 0.44, 9.90, 12.06, MAT_STONE, c_st_lo, c_st_hi)
    add_box(bm, uv, col, ch_x - 0.54, ch_x + 0.54, ch_y - 0.54, ch_y + 0.54, 11.98, 12.18, MAT_STONE, c_st_lo, c_st_hi)
    add_box(bm, uv, col, ch_x - 0.30, ch_x + 0.30, ch_y - 0.30, ch_y + 0.30, 12.16, 12.30, MAT_IRON_COPPER, c_ir_lo, c_ir_hi)

    # Build Blender mesh & object (single mesh, identity transform)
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


# ---------------------------------------------------------------------------
# glTF Export, Sanitization & Strict Verification
# ---------------------------------------------------------------------------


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
        export_vertex_color="ACTIVE",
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

    # Ensure single node with zero transforms
    for node in data.get("nodes", []):
        node.pop("translation", None)
        node.pop("rotation", None)
        node.pop("scale", None)
        node.pop("matrix", None)

    # Force opaque matte PBR + authored linear baseColorFactor
    factor_by_name = {name: list(factor) for name, _tk, factor in MATERIAL_DEFS}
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
        if m.get("name") in factor_by_name:
            pbr["baseColorFactor"] = factor_by_name[m["name"]]
        ext = m.setdefault("extensions", {})
        ext["KHR_materials_specular"] = {"specularFactor": 0.0}

    # Drop COLOR_1 if emitted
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

    assert len(data.get("meshes", [])) == 1, f"expected 1 mesh, got {len(data.get('meshes', []))}"
    assert len(data.get("nodes", [])) == 1, f"expected 1 node, got {len(data.get('nodes', []))}"
    node = data["nodes"][0]
    for k in ("translation", "rotation", "scale", "matrix"):
        assert k not in node, f"node carries unexpected transform key '{k}'"

    for img in data.get("images", []):
        uri = img.get("uri", "")
        assert uri.startswith("../textures/"), f"unexpected image uri '{uri}'"
        tex_file = os.path.normpath(os.path.join(MODELS_DIR, uri))
        assert os.path.isfile(tex_file), f"missing texture '{tex_file}'"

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

    mat_names = [m["name"] for m in data.get("materials", [])]
    per_mat_tris: dict[str, int] = {mn: 0 for mn in mat_names}
    all_pos = []
    tris = 0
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
            p_tris = len(idx) // 3
            tris += p_tris
            m_name = mat_names[prim["material"]]
            per_mat_tris[m_name] = per_mat_tris.get(m_name, 0) + p_tris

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
    max_r = round(float(np.hypot(cat[:, 0], cat[:, 2]).max()), 4)

    # Hard geometric & material assertions
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    assert inverted == 0, f"found {inverted} inverted closed shells!"
    assert aabb_min[0] >= -4.0005 and aabb_max[0] <= 4.0005, f"X bounds exceeded ±4.0: {aabb_min[0]}..{aabb_max[0]}"
    assert aabb_min[2] >= -4.5005 and aabb_max[2] <= 4.5005, f"glTF Z bounds exceeded ±4.5: {aabb_min[2]}..{aabb_max[2]}"
    assert 12.50 <= aabb_max[1] <= 12.70, f"height above ground {aabb_max[1]} outside 12.6 ± 0.1"
    assert tris <= 5000, f"triangle budget exceeded: {tris} > 5000"
    assert len(mat_names) <= 6, f"material budget exceeded: {len(mat_names)} > 6"

    return {
        "id": ASSET_ID,
        "triangles": tris,
        "aabb_min": aabb_min,
        "aabb_max": aabb_max,
        "aabb_size": aabb_size,
        "height_above_ground_m": aabb_max[1],
        "buried_m": aabb_min[1],
        "footprint_radius_m": max_r,
        "closed_shells": closed,
        "inverted_shells": inverted,
        "min_color0_linear": round(min_c0, 4),
        "max_color0_linear": round(max_c0, 4),
        "material_count": len(mat_names),
        "materials": per_mat_tris,
        "surfaces": [{"material": k, "triangles": v} for k, v in per_mat_tris.items()],
        "textures": [img["uri"] for img in data.get("images", [])],
    }


def write_stats(stats: dict) -> str:
    os.makedirs(TARGET_DIR, exist_ok=True)
    out_path = os.path.join(TARGET_DIR, f"{ASSET_ID}_stats.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
    return out_path


# ---------------------------------------------------------------------------
# 3-panel contact sheet (Front 3/4, Straight Front, Rear 3/4)
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam.location = loc
    forward = (target - loc).normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def render_contact_sheet(obj: bpy.types.Object) -> str:
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    # 3-panel side-by-side contact sheet:
    # Panel 1 (Left):   Front 3/4 (-32 deg yaw -> shows front facade + open left loggia end)
    # Panel 2 (Middle): Straight Front (0 deg yaw -> shows symmetry, 3 arches, oriel, flush X=±4)
    # Panel 3 (Right):  Rear 3/4 (+142 deg yaw -> shows rear windows, back door, closed side wall, chimney)
    placements = [
        (obj, -12.6, -32.0, "front34"),
        (obj,   0.0,   0.0, "front_straight"),
        (obj,  12.6, 142.0, "rear34"),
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

    # Translucent Z = 0 street-paving datum plane + crisp datum line
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (39.0, 14.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("GroundDatum", (0.34, 0.44, 0.30, 1.0), alpha=0.45))
    created.append(gplane)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -6.95, 0.0))
    dline = bpy.context.active_object
    dline.scale = (39.0, 0.07, 0.07)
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
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 780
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

    bpy.ops.object.light_add(type="AREA", location=(16.0, -34.0, 14.0))
    fill = bpy.context.active_object
    fill.data.energy = 1400.0
    fill.data.size = 26.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(72), 0.0, math.radians(20))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.08
    height = span.z * 1.22
    vis_h = width * scene.render.resolution_y / scene.render.resolution_x
    if vis_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 220.0
    _aim_camera(cam, centre + Vector((0.0, -(span.y * 0.5 + 52.0), span.z * 0.44)), centre + Vector((0.0, 0.0, 0.25)))
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 36
                scene.cycles.use_denoising = True
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_paths = load_shared_textures()
    mats = make_materials(tex_paths)
    obj = build_oldtown_arcade(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    stats_path = write_stats(stats)

    # Apply baseColorFactor to Blender shader graph for accurate preview rendering
    apply_preview_base_color_factors(mats)
    preview_path = render_contact_sheet(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["aabb_size"]
    print(f"=== {ASSET_ID} Summary ===")
    print(f"glTF:       {gltf_path}")
    print(f"Stats:      {stats_path}")
    print(f"Preview:    {preview_path}")
    print(f"Textures:   {', '.join(stats['textures'])}")
    print(f"AABB min:   X={mn[0]:.4f}, Y={mn[1]:.4f}, Z={mn[2]:.4f} (glTF Y-up)")
    print(f"AABB max:   X={mx[0]:.4f}, Y={mx[1]:.4f}, Z={mx[2]:.4f} (glTF Y-up)")
    print(f"Size:       W(X)={sz[0]:.4f}, H(Y)={sz[1]:.4f} (above={mx[1]:.4f}), D(Z)={sz[2]:.4f}")
    print(f"Triangles:  {stats['triangles']} | shells={stats['closed_shells']} (inverted={stats['inverted_shells']})")
    print(f"Materials:  {stats['materials']}")
    print(f"COLOR_0:    [{stats['min_color0_linear']:.4f}, {stats['max_color0_linear']:.4f}] (linear >= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
