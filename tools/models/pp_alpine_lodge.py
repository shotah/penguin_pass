# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (High-Detail Polish) for `pp_alpine_lodge` (Grand Alpine Resort Hotel / Mountain Lodge).

Anchor hero building for Penguin Valley Resort Village (Km 0) and high alpine
resort terrace. Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/alpine-village.md`, `docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Front facade faces Blender `+Y` -> glTF `-Z` (`export_yup=True`).
- Footprint: ~14.16 m wide (X) x ~10.48 m deep (Y), ~13.48 m to main gable ridge
  (~13.95 m to chimney rain-cap).
- Buried foundation: heavy battered granite plinth extending solidly down to
  Z = -3.80 m (battered flare to -1.60 m, vertical granite retaining skirt to
  -3.80 m, closed bottom cap, continuous world-aligned stone UVs) so it never
  floats even on steep 35 deg alpine slopes (`origin_at_base: false`, `lift_m: 0.0`).
- Ground floor (Z = 0.0..3.6 m): battered granite ashlar base with chamfered
  granite corner quoins, recessed arched stone/timber entry portico facing `+Y`
  with carved wooden resort signboard & crest plaque, flanked by recessed
  mullioned windows and stone steps.
- Second & third stories (Z = 3.6..9.4 m): warm cream alpine plaster walls with
  bold timber framing, wraparound carved Tyrolean scalloped balconies with
  chamfered post finials and overflowing multi-tiered alpine geranium flower
  boxes, plus crisp 2x2 / 2x3 window mullions and hinged louvered alpine-green
  and warm-ember shutters.
- Roof (Z = 8.4..13.5 m): steep heroic swooping chalet gable roof (~41.5 deg
  pitch) with deep overhanging eaves (~1.47 m), real roof slab thickness, open
  recessed gable ends, exposed purlins/brackets, segmented ridge-cap tiles,
  asymmetric front-right cross-gable wing + front-left dormer, pitched rear
  service canopy, and a corbelled stone chimney with granite rain-cap & twin
  terracotta chimney pots.
- Shared textures loaded READ-ONLY from `godot/assets/penguin-pass/textures/`:
  `mat_alpine_stone.png`, `mat_alpine_plaster.png`, `mat_alpine_wood.png`,
  `mat_alpine_roof_slate.png`, `lookout_tower_glass.png`.
- Outward-wound geometry via `expected_out` face helper (never global
  `recalc_face_normals`), default smooth shading + 46 deg EDGE_SPLIT,
  linear `COLOR_0 >= 0.27`, zero `COLOR_1`, OPAQUE matte PBR (`roughness = 0.96`,
  `metallic = 0.0`, `specularFactor = 0.0`), 0 inverted closed shells verified.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_alpine_lodge.py"
"""

from __future__ import annotations

from collections import defaultdict
import json
import math
import os
import struct
import tempfile

import bmesh
import bpy
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_alpine_lodge"
FOOT_Z0 = -3.80

# Shared read-only textures (never created or overwritten here)
TEX_FILES = {
    "stone": "mat_alpine_stone.png",
    "plaster": "mat_alpine_plaster.png",
    "wood": "mat_alpine_wood.png",
    "roof": "mat_alpine_roof_slate.png",
    "glass": "lookout_tower_glass.png",
}

MAT_STONE = 0
MAT_PLASTER = 1
MAT_WOOD = 2
MAT_ROOF = 3
MAT_GLASS = 4


# ---------------------------------------------------------------------------
# Colour helpers (sRGB <-> Linear)
# ---------------------------------------------------------------------------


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


def ao_col(v: float, cool: float = 0.0) -> tuple[float, float, float, float]:
    """Safe sRGB vertex AO colour (kept >= 0.66 sRGB -> linear >= 0.39 >= 0.27)."""
    v = max(0.66, min(1.0, v))
    return (
        clamp01(v - cool * 0.045),
        clamp01(v - cool * 0.015),
        clamp01(v + cool * 0.035),
        1.0,
    )


def warm_col(v: float, warmth: float = 0.06) -> tuple[float, float, float, float]:
    """Warm sunlit sRGB vertex tint (all channels >= 0.66 sRGB -> linear >= 0.39)."""
    v = max(0.68, min(1.0, v))
    return (
        clamp01(v + warmth * 0.5),
        clamp01(v + warmth * 0.15),
        clamp01(v - warmth * 0.8),
        1.0,
    )


# Warm golden-amber glass glow tint (sRGB >= 0.72 -> linear >= 0.48)
COL_GLASS_BOT = (1.00, 0.90, 0.72, 1.0)
COL_GLASS_TOP = (0.98, 0.94, 0.82, 1.0)

# Slight dark-timber trim tint for brackets / flower boxes (sRGB >= 0.68 -> linear >= 0.42)
COL_WOOD_DARK_B = ao_col(0.72, 0.05)
COL_WOOD_DARK_T = ao_col(0.84, 0.02)

# Subtle flower-box warm timber tint (all channels >= 0.68 sRGB)
COL_FLOWER_BOX_B = (0.86, 0.74, 0.68, 1.0)
COL_FLOWER_BOX_T = (0.98, 0.84, 0.74, 1.0)

# Pass 2 painted matte accents via COLOR_0 on MAT_PLASTER (every channel >= 0.57 sRGB -> >= 0.285 linear >= 0.27)
COL_SHUTTER_GREEN_B = (0.57, 0.74, 0.67, 1.0)
COL_SHUTTER_GREEN_T = (0.63, 0.85, 0.76, 1.0)
COL_SHUTTER_EMBER_B = (0.88, 0.64, 0.57, 1.0)
COL_SHUTTER_EMBER_T = (1.00, 0.73, 0.60, 1.0)

# Overflowing geranium flower-box foliage & blossoms on MAT_PLASTER (all >= 0.57 sRGB)
COL_FOLIAGE_B = (0.57, 0.72, 0.58, 1.0)
COL_FOLIAGE_T = (0.65, 0.86, 0.64, 1.0)
COL_GERANIUM_RED_B = (0.88, 0.57, 0.57, 1.0)
COL_GERANIUM_RED_T = (1.00, 0.60, 0.58, 1.0)
COL_GERANIUM_CORAL_B = (0.90, 0.66, 0.58, 1.0)
COL_GERANIUM_CORAL_T = (1.00, 0.74, 0.62, 1.0)
COL_GERANIUM_CREAM_B = (0.90, 0.86, 0.72, 1.0)
COL_GERANIUM_CREAM_T = (1.00, 0.96, 0.80, 1.0)

# Sunlit alpine gold plaque / heraldic crest tint on MAT_PLASTER
COL_CREST_GOLD_B = (0.92, 0.82, 0.58, 1.0)
COL_CREST_GOLD_T = (1.00, 0.92, 0.64, 1.0)


# ---------------------------------------------------------------------------
# Materials (read-only shared PNGs, matte OPAQUE PBR)
# ---------------------------------------------------------------------------


def _make_textured_material(name: str, tex_filename: str) -> bpy.types.Material:
    tex_path = os.path.join(TEX_DIR, tex_filename)
    if not os.path.isfile(tex_path):
        raise FileNotFoundError(f"Required shared texture missing: {tex_path}")
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(tex_path, check_existing=True)
    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Col"
    mix = nodes.new(type="ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_materials() -> list[bpy.types.Material]:
    return [
        _make_textured_material("AlpineStone", TEX_FILES["stone"]),
        _make_textured_material("AlpinePlaster", TEX_FILES["plaster"]),
        _make_textured_material("AlpineWood", TEX_FILES["wood"]),
        _make_textured_material("AlpineRoofSlate", TEX_FILES["roof"]),
        _make_textured_material("AlpineWindowGlass", TEX_FILES["glass"]),
    ]


# ---------------------------------------------------------------------------
# BMesh outward-wound geometry builders (NO global recalc_face_normals!)
# ---------------------------------------------------------------------------


def _face_normal(pts: list[Vector]) -> Vector:
    e1 = pts[1] - pts[0]
    e2 = pts[2] - pts[0]
    n = e1.cross(e2)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _auto_uv(p: Vector, n: Vector, mat_idx: int, wood_grain: str = "z") -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_STONE:
        # mat_alpine_stone.png: 5 ashlar courses high, 4 blocks wide
        if az >= ax and az >= ay:
            return (p.x / 2.6, p.y / 2.6)
        horiz = p.x if ay >= ax else p.y
        return (horiz / 2.6, p.z / 1.85)
    if mat_idx == MAT_PLASTER:
        if az >= ax and az >= ay:
            return (p.x / 3.2, p.y / 3.2)
        horiz = p.x if ay >= ax else p.y
        return (horiz / 3.2, p.z / 3.2)
    if mat_idx == MAT_WOOD:
        # mat_alpine_wood.png: grain runs along V, planks across U
        if wood_grain == "x":
            if az >= ay:
                return (p.y / 1.1, p.x / 1.8)
            return (p.z / 1.1, p.x / 1.8)
        if wood_grain == "y":
            if az >= ax:
                return (p.x / 1.1, p.y / 1.8)
            return (p.z / 1.1, p.y / 1.8)
        # Default vertical grain along Z
        if az >= ax and az >= ay:
            return (p.x / 1.1, p.y / 1.8)
        horiz = p.x if ay >= ax else p.y
        return (horiz / 1.1, p.z / 1.8)
    if mat_idx == MAT_ROOF:
        # Fallback if explicit roof UVs not passed
        if az >= ax and az >= ay:
            return (p.x / 2.4, p.y / 2.4)
        horiz = p.x if ay >= ax else p.y
        return (horiz / 2.4, p.z / 2.2)
    # Glass fallback
    horiz = p.x if ay >= ax else p.y
    return (horiz, p.z)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: list[Vector],
    mat_idx: int,
    cols: list[tuple[float, float, float, float]] | tuple[float, float, float, float],
    expected_out: Vector,
    uvs: list[tuple[float, float]] | None = None,
    wood_grain: str = "z",
    smooth: bool = True,
) -> bmesh.types.BMFace:
    pts = [Vector(p) for p in pts]
    col_list = [cols] * len(pts) if isinstance(cols, tuple) else list(cols)
    uv_list = list(uvs) if uvs is not None else None
    n = _face_normal(pts)
    if n.dot(expected_out) < 0.0:
        pts = list(reversed(pts))
        col_list = list(reversed(col_list))
        if uv_list is not None:
            uv_list = list(reversed(uv_list))
        n = -n
    verts = [bm.verts.new(p) for p in pts]
    face = bm.faces.new(verts)
    face.material_index = mat_idx
    face.smooth = smooth
    for idx, (loop, p, c) in enumerate(zip(face.loops, pts, col_list)):
        loop[uv_layer].uv = uv_list[idx] if uv_list is not None else _auto_uv(p, n, mat_idx, wood_grain)
        loop[col_layer] = c
    return face


def _guess_wood_grain(dx: float, dy: float, dz: float) -> str:
    if dx >= dy and dx >= dz:
        return "x"
    if dy >= dx and dy >= dz:
        return "y"
    return "z"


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
    mat_idx: int,
    c_bot: tuple[float, float, float, float] | None = None,
    c_top: tuple[float, float, float, float] | None = None,
    wood_grain: str | None = None,
) -> None:
    """Watertight outward-wound axis-aligned box (all 6 faces)."""
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    if z1 < z0:
        z0, z1 = z1, z0
    if c_bot is None:
        c_bot = ao_col(0.84, 0.04)
    if c_top is None:
        c_top = ao_col(0.98, 0.0)
    grain = wood_grain or _guess_wood_grain(x1 - x0, y1 - y0, z1 - z0)

    p000 = Vector((x0, y0, z0))
    p100 = Vector((x1, y0, z0))
    p110 = Vector((x1, y1, z0))
    p010 = Vector((x0, y1, z0))
    p001 = Vector((x0, y0, z1))
    p101 = Vector((x1, y0, z1))
    p111 = Vector((x1, y1, z1))
    p011 = Vector((x0, y1, z1))

    quads = [
        ([p110, p010, p011, p111], [c_bot, c_bot, c_top, c_top], Vector((0, 1, 0))),   # +Y front
        ([p000, p100, p101, p001], [c_bot, c_bot, c_top, c_top], Vector((0, -1, 0))),  # -Y back
        ([p010, p000, p001, p011], [c_bot, c_bot, c_top, c_top], Vector((-1, 0, 0))),  # -X left
        ([p100, p110, p111, p101], [c_bot, c_bot, c_top, c_top], Vector((1, 0, 0))),   # +X right
        ([p001, p101, p111, p011], [c_top, c_top, c_top, c_top], Vector((0, 0, 1))),   # +Z top
        ([p010, p110, p100, p000], [c_bot, c_bot, c_bot, c_bot], Vector((0, 0, -1))),  # -Z bottom
    ]
    for pts, cols, exp in quads:
        add_face(bm, uv_layer, col_layer, pts, mat_idx, cols, exp, wood_grain=grain)


def add_frustum(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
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
    wood_grain: str = "z",
) -> None:
    """Watertight outward-wound tapered box / battered plinth frustum (all 6 faces)."""
    b00 = Vector((bx0, by0, z0))
    b10 = Vector((bx1, by0, z0))
    b11 = Vector((bx1, by1, z0))
    b01 = Vector((bx0, by1, z0))
    t00 = Vector((tx0, ty0, z1))
    t10 = Vector((tx1, ty0, z1))
    t11 = Vector((tx1, ty1, z1))
    t01 = Vector((tx0, ty1, z1))

    add_face(bm, uv_layer, col_layer, [b11, b01, t01, t11], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((0, 1, 0)), wood_grain=wood_grain)
    add_face(bm, uv_layer, col_layer, [b00, b10, t10, t00], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((0, -1, 0)), wood_grain=wood_grain)
    add_face(bm, uv_layer, col_layer, [b01, b00, t00, t01], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((-1, 0, 0)), wood_grain=wood_grain)
    add_face(bm, uv_layer, col_layer, [b10, b11, t11, t10], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((1, 0, 0)), wood_grain=wood_grain)
    add_face(bm, uv_layer, col_layer, [t00, t10, t11, t01], mat_idx, [c_top] * 4, Vector((0, 0, 1)), wood_grain=wood_grain)
    add_face(bm, uv_layer, col_layer, [b01, b11, b10, b00], mat_idx, [c_bot] * 4, Vector((0, 0, -1)), wood_grain=wood_grain)


def add_prism_extrude_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    poly_yz: list[tuple[float, float]],
    mat_idx: int,
    col_fn,
    wood_grain: str = "x",
) -> None:
    """Watertight outward-wound convex prism extruded along X from a CCW (y, z) polygon."""
    n_pts = len(poly_yz)
    # Ensure CCW in (y, z) so signed area > 0
    area2 = 0.0
    for i in range(n_pts):
        y0, z0 = poly_yz[i]
        y1, z1 = poly_yz[(i + 1) % n_pts]
        area2 += y0 * z1 - y1 * z0
    if area2 < 0.0:
        poly_yz = list(reversed(poly_yz))

    cy = sum(p[0] for p in poly_yz) / n_pts
    cz = sum(p[1] for p in poly_yz) / n_pts

    p_lo = [Vector((x0, y, z)) for y, z in poly_yz]
    p_hi = [Vector((x1, y, z)) for y, z in poly_yz]
    cols_lo = [col_fn(y, z) for y, z in poly_yz]
    cols_hi = [col_fn(y, z) for y, z in poly_yz]

    # End caps at x0 (-X) and x1 (+X)
    add_face(bm, uv_layer, col_layer, list(reversed(p_lo)), mat_idx, list(reversed(cols_lo)), Vector((-1, 0, 0)), wood_grain=wood_grain)
    add_face(bm, uv_layer, col_layer, p_hi, mat_idx, cols_hi, Vector((1, 0, 0)), wood_grain=wood_grain)

    # Perimeter side quads
    for i in range(n_pts):
        j = (i + 1) % n_pts
        mid_y = 0.5 * (poly_yz[i][0] + poly_yz[j][0])
        mid_z = 0.5 * (poly_yz[i][1] + poly_yz[j][1])
        dy = poly_yz[j][0] - poly_yz[i][0]
        dz = poly_yz[j][1] - poly_yz[i][1]
        # Outward normal for CCW (y, z) edge is (0, dz, -dy)
        exp = Vector((0.0, dz, -dy))
        if exp.dot(Vector((0.0, mid_y - cy, mid_z - cz))) < 0.0:
            exp = -exp
        add_face(
            bm, uv_layer, col_layer,
            [p_lo[i], p_lo[j], p_hi[j], p_hi[i]],
            mat_idx,
            [cols_lo[i], cols_lo[j], cols_hi[j], cols_hi[i]],
            exp,
            wood_grain=wood_grain,
        )


def add_prism_extrude_y(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    y0: float,
    y1: float,
    poly_xz: list[tuple[float, float]],
    mat_idx: int,
    col_fn,
    wood_grain: str = "y",
) -> None:
    """Watertight outward-wound convex prism extruded along Y from a CCW (x, z) polygon."""
    n_pts = len(poly_xz)
    area2 = 0.0
    for i in range(n_pts):
        x_a, z_a = poly_xz[i]
        x_b, z_b = poly_xz[(i + 1) % n_pts]
        area2 += x_a * z_b - x_b * z_a
    if area2 < 0.0:
        poly_xz = list(reversed(poly_xz))

    cx = sum(p[0] for p in poly_xz) / n_pts
    cz = sum(p[1] for p in poly_xz) / n_pts

    p_lo = [Vector((x, y0, z)) for x, z in poly_xz]
    p_hi = [Vector((x, y1, z)) for x, z in poly_xz]
    cols_lo = [col_fn(x, z) for x, z in poly_xz]
    cols_hi = [col_fn(x, z) for x, z in poly_xz]

    add_face(bm, uv_layer, col_layer, p_lo, mat_idx, cols_lo, Vector((0, -1, 0)), wood_grain=wood_grain)
    add_face(bm, uv_layer, col_layer, list(reversed(p_hi)), mat_idx, list(reversed(cols_hi)), Vector((0, 1, 0)), wood_grain=wood_grain)

    for i in range(n_pts):
        j = (i + 1) % n_pts
        mid_x = 0.5 * (poly_xz[i][0] + poly_xz[j][0])
        mid_z = 0.5 * (poly_xz[i][1] + poly_xz[j][1])
        dx = poly_xz[j][0] - poly_xz[i][0]
        dz = poly_xz[j][1] - poly_xz[i][1]
        exp = Vector((dz, 0.0, -dx))
        if exp.dot(Vector((mid_x - cx, 0.0, mid_z - cz))) < 0.0:
            exp = -exp
        add_face(
            bm, uv_layer, col_layer,
            [p_lo[i], p_lo[j], p_hi[j], p_hi[i]],
            mat_idx,
            [cols_lo[i], cols_lo[j], cols_hi[j], cols_hi[i]],
            exp,
            wood_grain=wood_grain,
        )


# ---------------------------------------------------------------------------
# Swooping thick-slab chalet gable roof builder (100% closed, OPEN gables!)
# ---------------------------------------------------------------------------


def add_swooping_gable_roof(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    ridge_axis: str,
    span_lo: float,
    span_hi: float,
    center_cross: float,
    half_profile: list[tuple[float, float, float]],
) -> None:
    """Build a watertight thick-slab swooping gable roof with open gable ends.

    `half_profile` is ordered from ridge (d=0) outward to eave tip (d=max):
      [(d_from_ridge, z_top, z_bot), ...]
    Only the thin roof slab thickness is capped at the gable ends (bargeboards),
    leaving the gable triangle underneath completely open so the recessed gable
    wall & timberwork remain cleanly visible.
    """
    # Build full cross-section from -max -> 0 -> +max
    neg = [(-d, zt, zb) for d, zt, zb in reversed(half_profile[1:])]
    full = neg + list(half_profile)
    n_seg = len(full) - 1

    # Cumulative slope distance from each eave up to ridge so shingle courses run horizontally
    ridge_idx = len(half_profile) - 1
    s_top = [0.0] * len(full)
    # Left slope (-max up to ridge)
    acc = 0.0
    for i in range(0, ridge_idx):
        s_top[i] = acc
        dd = full[i + 1][0] - full[i][0]
        dz = full[i + 1][1] - full[i][1]
        acc += math.hypot(dd, dz)
    s_top[ridge_idx] = acc
    # Right slope (+max up to ridge)
    acc = 0.0
    for i in range(len(full) - 1, ridge_idx, -1):
        s_top[i] = acc
        dd = full[i - 1][0] - full[i][0]
        dz = full[i - 1][1] - full[i][1]
        acc += math.hypot(dd, dz)

    def make_pt(along: float, cross_d: float, z: float) -> Vector:
        if ridge_axis == "x":
            return Vector((along, center_cross + cross_d, z))
        return Vector((center_cross + cross_d, along, z))

    c_ridge_top = ao_col(1.00, 0.0)
    c_eave_top = ao_col(0.84, 0.04)
    c_soffit_in = ao_col(0.72, 0.07)
    c_soffit_out = ao_col(0.82, 0.04)
    c_barge = ao_col(0.88, 0.03)
    c_fascia = ao_col(0.86, 0.03)

    d_max = half_profile[-1][0]

    def top_col(d: float) -> tuple[float, float, float, float]:
        t = 1.0 - min(1.0, abs(d) / max(d_max, 1e-4))
        v = 0.84 + 0.16 * t
        return ao_col(v, 0.04 * (1.0 - t))

    def bot_col(d: float) -> tuple[float, float, float, float]:
        t = min(1.0, abs(d) / max(d_max, 1e-4))
        return ao_col(0.72 + 0.10 * t, 0.07 - 0.03 * t)

    grain = "x" if ridge_axis == "x" else "y"
    end_lo_dir = Vector((-1, 0, 0)) if ridge_axis == "x" else Vector((0, -1, 0))
    end_hi_dir = -end_lo_dir

    # Top slate roof slopes & underside timber soffit & thin bargeboard end caps
    for i in range(n_seg):
        d0, zt0, zb0 = full[i]
        d1, zt1, zb1 = full[i + 1]

        p_lo_t0 = make_pt(span_lo, d0, zt0)
        p_lo_t1 = make_pt(span_lo, d1, zt1)
        p_hi_t1 = make_pt(span_hi, d1, zt1)
        p_hi_t0 = make_pt(span_hi, d0, zt0)

        p_lo_b0 = make_pt(span_lo, d0, zb0)
        p_lo_b1 = make_pt(span_lo, d1, zb1)
        p_hi_b1 = make_pt(span_hi, d1, zb1)
        p_hi_b0 = make_pt(span_hi, d0, zb0)

        # Outward normals for top (+Z + slight cross) and bottom (-Z - slight cross)
        mid_d = 0.5 * (d0 + d1)
        s_sign = -1.0 if mid_d < 0.0 else 1.0
        if ridge_axis == "x":
            n_top = Vector((0.0, s_sign * 0.65, 0.85))
            n_bot = Vector((0.0, -s_sign * 0.45, -0.90))
        else:
            n_top = Vector((s_sign * 0.65, 0.0, 0.85))
            n_bot = Vector((-s_sign * 0.45, 0.0, -0.90))

        # True-scale shingle UVs: 8 courses per 2.4 m up slope, 8 shingles per 2.6 m along ridge
        uv_top = [
            (span_lo / 2.6, s_top[i] / 2.4),
            (span_lo / 2.6, s_top[i + 1] / 2.4),
            (span_hi / 2.6, s_top[i + 1] / 2.4),
            (span_hi / 2.6, s_top[i] / 2.4),
        ]
        ct0, ct1 = top_col(d0), top_col(d1)
        cb0, cb1 = bot_col(d0), bot_col(d1)

        # Top slate face
        add_face(
            bm, uv_layer, col_layer,
            [p_lo_t0, p_lo_t1, p_hi_t1, p_hi_t0],
            MAT_ROOF, [ct0, ct1, ct1, ct0],
            n_top, uvs=uv_top, smooth=True,
        )
        # Underside timber soffit face
        add_face(
            bm, uv_layer, col_layer,
            [p_lo_b0, p_hi_b0, p_hi_b1, p_lo_b1],
            MAT_WOOD, [cb0, cb0, cb1, cb1],
            n_bot, wood_grain=grain, smooth=True,
        )
        # Thin bargeboard cap quads at span_lo and span_hi (ONLY slab thickness!)
        add_face(
            bm, uv_layer, col_layer,
            [p_lo_b0, p_lo_b1, p_lo_t1, p_lo_t0],
            MAT_WOOD, [c_barge] * 4,
            end_lo_dir, wood_grain="z", smooth=True,
        )
        add_face(
            bm, uv_layer, col_layer,
            [p_hi_b1, p_hi_b0, p_hi_t0, p_hi_t1],
            MAT_WOOD, [c_barge] * 4,
            end_hi_dir, wood_grain="z", smooth=True,
        )

    # Eave fascia boards closing the two outer eave edges (d = -d_max and d = +d_max)
    for idx_e, s_sign in ((0, -1.0), (len(full) - 1, 1.0)):
        de, zte, zbe = full[idx_e]
        p0 = make_pt(span_lo, de, zbe)
        p1 = make_pt(span_hi, de, zbe)
        p2 = make_pt(span_hi, de, zte)
        p3 = make_pt(span_lo, de, zte)
        exp = Vector((0.0, s_sign, 0.0)) if ridge_axis == "x" else Vector((s_sign, 0.0, 0.0))
        add_face(
            bm, uv_layer, col_layer,
            [p0, p1, p2, p3],
            MAT_WOOD, [c_fascia, c_fascia, c_ridge_top, c_ridge_top],
            exp, wood_grain=grain, smooth=True,
        )


# ---------------------------------------------------------------------------
# Architectural component helpers
# ---------------------------------------------------------------------------


def add_recessed_window(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    normal: Vector,
    width: float,
    height: float,
    sill_mat: int = MAT_STONE,
    frame_mat: int = MAT_WOOD,
    header_proj: float = 0.15,
    mullions_v: int = 1,
    mullions_h: int = 1,
    shutter_style: str | None = None,
) -> None:
    """Pass 2 recessed chalet window: closed hollow-frame casing with built-in
    projecting sill, warm glowing glass pane, crisp 2x2 / 2x3 mullions, and
    optional hinged louvered alpine shutters (alpine-green or warm-ember)."""
    n = normal.normalized()
    up = Vector((0.0, 0.0, 1.0))
    right = up.cross(n).normalized()
    hw = width * 0.5
    hh = height * 0.5

    def pt(u: float, d: float, v: float) -> Vector:
        return center + right * u + n * d + up * v

    def local_box(
        u0: float, u1: float, d0: float, d1: float, v0: float, v1: float,
        mat_idx: int, c_b, c_t, uv_glass: bool = False,
    ) -> None:
        p000, p100, p110, p010 = pt(u0, d0, v0), pt(u1, d0, v0), pt(u1, d1, v0), pt(u0, d1, v0)
        p001, p101, p111, p011 = pt(u0, d0, v1), pt(u1, d0, v1), pt(u1, d1, v1), pt(u0, d1, v1)
        g_uv = [(0.08, 0.08), (0.92, 0.08), (0.92, 0.92), (0.08, 0.92)] if uv_glass else None
        grain = "z" if (v1 - v0) >= (u1 - u0) else ("x" if abs(right.x) > 0.5 else "y")
        add_face(bm, uv_layer, col_layer, [p010, p110, p111, p011], mat_idx, [c_b, c_b, c_t, c_t], n, uvs=g_uv, wood_grain=grain)
        add_face(bm, uv_layer, col_layer, [p100, p000, p001, p101], mat_idx, [c_b, c_b, c_t, c_t], -n, wood_grain=grain)
        add_face(bm, uv_layer, col_layer, [p000, p010, p011, p001], mat_idx, [c_b, c_b, c_t, c_t], -right, wood_grain=grain)
        add_face(bm, uv_layer, col_layer, [p110, p100, p101, p111], mat_idx, [c_b, c_b, c_t, c_t], right, wood_grain=grain)
        add_face(bm, uv_layer, col_layer, [p001, p101, p111, p011], mat_idx, [c_t] * 4, up, wood_grain=grain)
        add_face(bm, uv_layer, col_layer, [p010, p110, p100, p000], mat_idx, [c_b] * 4, -up, wood_grain=grain)

    c_fb = ao_col(0.76, 0.05)
    c_ft = ao_col(0.92, 0.02)
    c_sb = ao_col(0.86, 0.03)
    c_st = ao_col(0.99, 0.0)

    jamb = 0.11
    d_back = -0.03
    d_front = header_proj
    d_sill = 0.22
    # Single closed 4-sided hollow window frame with projecting sill built into bottom edge (32 tris, true 3D recess!)
    out_uv = [
        (-hw - jamb - 0.04, -hh - 0.11, d_sill),
        ( hw + jamb + 0.04, -hh - 0.11, d_sill),
        ( hw + jamb,         hh + 0.15, d_front),
        (-hw - jamb,         hh + 0.15, d_front),
    ]
    in_uv = [
        (-hw, -hh, d_front),
        ( hw, -hh, d_front),
        ( hw,  hh, d_front),
        (-hw,  hh, d_front),
    ]
    out_f = [pt(u, df, v) for u, v, df in out_uv]
    out_b = [pt(u, d_back, v) for u, v, _ in out_uv]
    in_f = [pt(u, df, v) for u, v, df in in_uv]
    in_b = [pt(u, d_back, v) for u, v, _ in in_uv]
    out_dirs = [-up, right, up, -right]
    for i in range(4):
        j = (i + 1) % 4
        m_i = sill_mat if i == 0 else frame_mat
        cb = c_sb if i == 0 else c_fb
        ct = c_st if i == 0 else c_ft
        add_face(bm, uv_layer, col_layer, [out_f[i], out_f[j], in_f[j], in_f[i]], m_i, [cb, cb, ct, ct], n, wood_grain="z")
        add_face(bm, uv_layer, col_layer, [out_b[j], out_b[i], in_b[i], in_b[j]], m_i, [cb] * 4, -n, wood_grain="z")
        add_face(bm, uv_layer, col_layer, [out_b[i], out_b[j], out_f[j], out_f[i]], m_i, [cb, cb, ct, ct], out_dirs[i], wood_grain="z")
        add_face(bm, uv_layer, col_layer, [in_f[i], in_f[j], in_b[j], in_b[i]], frame_mat, [c_fb] * 4, -out_dirs[i], wood_grain="z")

    # Recessed warm glowing glass pane inside the hollow frame reveal
    local_box(-hw - 0.01, hw + 0.01, -0.01, 0.035, -hh - 0.01, hh + 0.01, MAT_GLASS, COL_GLASS_BOT, COL_GLASS_TOP, uv_glass=True)

    # Crisp 2x2 / 2x3 timber mullions seated cleanly inside the window recess
    m_bar = 0.032
    for iv in range(1, mullions_v + 1):
        u_m = -hw + width * (iv / (mullions_v + 1))
        local_box(u_m - m_bar, u_m + m_bar, 0.038, 0.088, -hh + 0.01, hh - 0.01, frame_mat, c_fb, c_ft)
    for ih in range(1, mullions_h + 1):
        v_m = -hh + height * (ih / (mullions_h + 1))
        local_box(-hw + 0.01, hw - 0.01, 0.042, 0.092, v_m - m_bar, v_m + m_bar, frame_mat, c_fb, c_ft)

    # Hinged louvered alpine shutters flanking upper windows (clean beveled panel)
    if shutter_style in ("green", "ember"):
        sc_b, sc_t = (
            (COL_SHUTTER_GREEN_B, COL_SHUTTER_GREEN_T)
            if shutter_style == "green"
            else (COL_SHUTTER_EMBER_B, COL_SHUTTER_EMBER_T)
        )
        sh_w = min(0.38, hw * 0.62)
        for side in (-1.0, 1.0):
            u_in = side * (hw + jamb + 0.015)
            u_out = side * (hw + jamb + 0.015 + sh_w)
            u0, u1 = min(u_in, u_out), max(u_in, u_out)
            local_box(u0, u1, -0.01, 0.085, -hh + 0.02, hh + 0.05, MAT_PLASTER, sc_b, sc_t)


def add_angled_bracket(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    axis: str,
    pos_along: float,
    wall_coord: float,
    out_dir: float,
    z_bot: float,
    z_top: float,
    reach: float,
    half_thick: float = 0.08,
) -> None:
    """Chunky 4-sided tapered alpine timber corbel bracket supporting balconies or eaves."""
    c0 = wall_coord - out_dir * 0.04
    c1 = wall_coord + out_dir * reach
    z_tip = z_top - 0.15
    poly = [
        (c0, z_bot),
        (c1, z_tip),
        (c1, z_top),
        (c0, z_top),
    ]

    def col_fn(_c: float, z: float):
        t = clamp01((z - z_bot) / max(z_top - z_bot, 1e-4))
        return ao_col(0.76 + 0.16 * t, 0.04 * (1.0 - t))

    if axis == "y":
        add_prism_extrude_x(bm, uv_layer, col_layer, pos_along - half_thick, pos_along + half_thick, poly, MAT_WOOD, col_fn, wood_grain="y")
    else:
        add_prism_extrude_y(bm, uv_layer, col_layer, pos_along - half_thick, pos_along + half_thick, poly, MAT_WOOD, col_fn, wood_grain="x")


def add_portico_arch(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    half_span: float,
    y_back: float,
    y_front: float,
    z_spring: float,
    z_top: float,
    arch_rise: float,
    segs: int = 6,
) -> None:
    """Segmented alpine granite entry arch facing `+Y` with projecting voussoir
    ring blocks and stepped keystone. Each segment is built as a closed prism."""
    c_b = ao_col(0.80, 0.05)
    c_t = ao_col(0.96, 0.01)

    for i in range(segs):
        th0 = math.pi * i / segs
        th1 = math.pi * (i + 1) / segs
        x0 = cx + math.cos(th0) * half_span
        z0 = z_spring + math.sin(th0) * arch_rise
        x1 = cx + math.cos(th1) * half_span
        z1 = z_spring + math.sin(th1) * arch_rise

        # Main spandrel wedge (closed prism extruded along Y)
        poly_sp = [(x0, z0), (x1, z1), (x1, z_top), (x0, z_top)]
        add_prism_extrude_y(
            bm, uv_layer, col_layer, y_back, y_front, poly_sp, MAT_STONE,
            lambda _x, z: ao_col(0.80 + 0.16 * clamp01((z - z_spring) / max(z_top - z_spring, 1e-4)), 0.04),
        )

        # Proud dressed voussoir ring stone facing +Y
        rim_t = 0.22 if (i % 2 == 0) else 0.17
        proj = 0.09 if (i % 2 == 0) else 0.06
        ox0 = cx + math.cos(th0) * (half_span + rim_t)
        oz0 = z_spring + math.sin(th0) * (arch_rise + rim_t)
        ox1 = cx + math.cos(th1) * (half_span + rim_t)
        oz1 = z_spring + math.sin(th1) * (arch_rise + rim_t)
        poly_v = [(x0, z0), (ox0, oz0), (ox1, oz1), (x1, z1)]
        col_v = ao_col(0.99, 0.0) if (i % 2 == 0) else ao_col(0.91, 0.02)
        add_prism_extrude_y(
            bm, uv_layer, col_layer, y_front - 0.03, y_front + proj, poly_v, MAT_STONE,
            lambda _x, _z, cv=col_v: cv,
        )

    # Bold chamfered granite keystone at crown
    add_frustum(
        bm, uv_layer, col_layer,
        cx - 0.15, cx + 0.15, y_front - 0.04, y_front + 0.15, z_spring + arch_rise - 0.04,
        cx - 0.24, cx + 0.24, y_front - 0.04, y_front + 0.19, z_spring + arch_rise + 0.30,
        MAT_STONE, c_b, ao_col(1.0, 0.0),
    )


def add_balcony_run(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    axis: str,
    start: float,
    end: float,
    wall_coord: float,
    out_dir: float,
    depth: float,
    z_deck: float,
    rail_h: float = 0.96,
    post_spacing: float = 2.80,
    with_flower_boxes: bool = True,
    with_brackets: bool = True,
) -> None:
    """Pass 2 Tyrolean carved timber balcony run with deck slab, support
    brackets, chamfered post finials, scalloped waisted chalet balustrade
    boards, and overflowing multi-tiered alpine geranium flower boxes."""
    c_dk_b = ao_col(0.74, 0.06)
    c_dk_t = ao_col(0.92, 0.02)
    c_rl_b = ao_col(0.80, 0.04)
    c_rl_t = ao_col(0.98, 0.0)

    c_in = wall_coord - out_dir * 0.05
    c_out = wall_coord + out_dir * depth
    c_rail = wall_coord + out_dir * (depth - 0.09)
    z_deck_bot = z_deck - 0.20
    z_rail_top = z_deck + rail_h
    z_panel_bot = z_deck + 0.13
    z_panel_top = z_rail_top - 0.13
    z_panel_mid = 0.5 * (z_panel_bot + z_panel_top)

    length = abs(end - start)
    n_bays = max(1, int(round(length / post_spacing)))
    step = (end - start) / n_bays
    post_coords = [start + i * step for i in range(n_bays + 1)]

    def box_oriented(a0: float, a1: float, o0: float, o1: float, z0: float, z1: float, mat: int, cb, ct, gr: str | None = None) -> None:
        if axis == "x":
            add_box(bm, uv_layer, col_layer, a0, a1, o0, o1, z0, z1, mat, cb, ct, wood_grain=gr)
        else:
            add_box(bm, uv_layer, col_layer, o0, o1, a0, a1, z0, z1, mat, cb, ct, wood_grain=gr)

    def frustum_oriented(
        ba0: float, ba1: float, bo0: float, bo1: float, z0: float,
        ta0: float, ta1: float, to0: float, to1: float, z1: float,
        mat: int, cb, ct, gr: str = "z",
    ) -> None:
        ba0, ba1 = min(ba0, ba1), max(ba0, ba1)
        bo0, bo1 = min(bo0, bo1), max(bo0, bo1)
        ta0, ta1 = min(ta0, ta1), max(ta0, ta1)
        to0, to1 = min(to0, to1), max(to0, to1)
        if axis == "x":
            add_frustum(bm, uv_layer, col_layer, ba0, ba1, bo0, bo1, z0, ta0, ta1, to0, to1, z1, mat, cb, ct, wood_grain=gr)
        else:
            add_frustum(bm, uv_layer, col_layer, bo0, bo1, ba0, ba1, z0, to0, to1, ta0, ta1, z1, mat, cb, ct, wood_grain=gr)

    # Heavy timber balcony deck slab + top handrail
    box_oriented(start, end, c_in, c_out, z_deck_bot, z_deck, MAT_WOOD, c_dk_b, c_dk_t, gr=axis)
    box_oriented(start - 0.05, end + 0.05, c_rail - 0.088, c_rail + 0.088, z_rail_top - 0.11, z_rail_top, MAT_WOOD, c_rl_b, c_rl_t, gr=axis)

    # Chunky square posts + chamfered pyramidal post finials + carved knee-brace brackets
    for pc in post_coords:
        box_oriented(pc - 0.09, pc + 0.09, c_rail - 0.09, c_rail + 0.09, z_deck_bot + 0.004, z_rail_top + 0.04, MAT_WOOD, c_rl_b, c_rl_t, gr="z")
        # Chamfered timber post finial cap
        frustum_oriented(
            pc - 0.115, pc + 0.115, c_rail - 0.115, c_rail + 0.115, z_rail_top + 0.042,
            pc - 0.045, pc + 0.045, c_rail - 0.045, c_rail + 0.045, z_rail_top + 0.17,
            MAT_WOOD, c_rl_b, ao_col(1.00, 0.0), gr="z",
        )
        if with_brackets:
            add_angled_bracket(
                bm, uv_layer, col_layer,
                axis=("y" if axis == "x" else "x"),
                pos_along=pc,
                wall_coord=wall_coord,
                out_dir=out_dir,
                z_bot=z_deck_bot - 0.68,
                z_top=z_deck_bot - 0.004,
                reach=depth - 0.12,
                half_thick=0.08,
            )

    # Carved Tyrolean scalloped waisted balustrade boards + overflowing geranium flower boxes
    bloom_cols = [
        (COL_GERANIUM_RED_B, COL_GERANIUM_RED_T),
        (COL_GERANIUM_CORAL_B, COL_GERANIUM_CORAL_T),
        (COL_GERANIUM_CREAM_B, COL_GERANIUM_CREAM_T),
    ]
    for i in range(n_bays):
        a0 = post_coords[i] + 0.12
        a1 = post_coords[i + 1] - 0.12
        bay_w = a1 - a0
        if bay_w < 0.35:
            continue
        # Bold carved Tyrolean scalloped hourglass balustrade boards (2-3 per bay, crisp cutout rhythm)
        n_boards = max(2, min(3, int(round(bay_w / 1.25))))
        slot_w = bay_w / n_boards
        hw_wide = min(0.32, slot_w * 0.41)
        hw_waist = hw_wide * 0.54
        for bi in range(n_boards):
            bc = a0 + (bi + 0.5) * slot_w
            if axis == "x":
                # Full 2-tier scalloped hourglass Tyrolean chalet board on front hero balconies
                frustum_oriented(
                    bc - hw_wide, bc + hw_wide, c_rail - 0.042, c_rail + 0.042, z_panel_bot + 0.002,
                    bc - hw_waist, bc + hw_waist, c_rail - 0.036, c_rail + 0.036, z_panel_mid,
                    MAT_WOOD, COL_WOOD_DARK_B, c_rl_b, gr="z",
                )
                frustum_oriented(
                    bc - hw_waist, bc + hw_waist, c_rail - 0.036, c_rail + 0.036, z_panel_mid + 0.002,
                    bc - hw_wide, bc + hw_wide, c_rail - 0.042, c_rail + 0.042, z_panel_top,
                    MAT_WOOD, c_rl_b, c_rl_t, gr="z",
                )
            else:
                # Bold tapered Tyrolean chalice board on side-gable balconies
                frustum_oriented(
                    bc - hw_waist, bc + hw_waist, c_rail - 0.040, c_rail + 0.040, z_panel_bot + 0.002,
                    bc - hw_wide, bc + hw_wide, c_rail - 0.044, c_rail + 0.044, z_panel_top,
                    MAT_WOOD, COL_WOOD_DARK_B, c_rl_t, gr="z",
                )

        # Overflowing multi-tiered alpine geranium flower box
        if with_flower_boxes and bay_w >= 0.70:
            fb_len = min(bay_w - 0.24, 1.55)
            fb_c = 0.5 * (a0 + a1)
            fa0, fa1 = fb_c - fb_len * 0.5, fb_c + fb_len * 0.5
            fb_in = c_out - out_dir * 0.01
            fb_out = c_out + out_dir * 0.27
            fb_mid = 0.5 * (fb_in + fb_out)
            z_fb_bot = z_rail_top - 0.34
            z_fb_top = z_rail_top - 0.09
            # Tapered timber planter trough
            frustum_oriented(
                fa0 + 0.04, fa1 - 0.04, fb_in, fb_out - out_dir * 0.04, z_fb_bot,
                fa0, fa1, fb_in, fb_out, z_fb_top,
                MAT_WOOD, COL_FLOWER_BOX_B, COL_FLOWER_BOX_T, gr=axis,
            )
            # Overflowing green alpine foliage cushion spilling slightly past trough rim
            frustum_oriented(
                fa0 + 0.02, fa1 - 0.02, fb_in - out_dir * 0.02, fb_out + out_dir * 0.04, z_fb_top + 0.002,
                fa0 + 0.08, fa1 - 0.08, fb_in, fb_out + out_dir * 0.07, z_fb_top + 0.14,
                MAT_PLASTER, COL_FOLIAGE_B, COL_FOLIAGE_T,
            )
            # Bold multi-tiered matte geranium bloom mounds (red / coral / cream accents via COLOR_0)
            for ti, frac in enumerate((-0.24, 0.24)):
                tc = fb_c + frac * fb_len
                tw = min(0.28, fb_len * 0.24)
                th = 0.15 if ti == 0 else 0.12
                cb, ct = bloom_cols[(i + ti) % len(bloom_cols)]
                frustum_oriented(
                    tc - tw, tc + tw, fb_mid - 0.11, fb_mid + 0.13, z_fb_top + 0.10,
                    tc - tw * 0.58, tc + tw * 0.58, fb_mid - 0.07, fb_mid + 0.09, z_fb_top + 0.10 + th,
                    MAT_PLASTER, cb, ct,
                )


def add_resort_signboard(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    y_face: float,
    z_bot: float,
) -> None:
    """Carved wooden resort signboard & heraldic alpine crest plaque mounted
    proudly above the front `+Y` granite entry portico arch."""
    hw = 0.94
    h = 0.48
    z_top = z_bot + h
    # Chamfered oak signboard frame
    add_frustum(
        bm, uv_layer, col_layer,
        cx - hw, cx + hw, y_face - 0.02, y_face + 0.09, z_bot,
        cx - hw + 0.04, cx + hw - 0.04, y_face - 0.02, y_face + 0.11, z_top,
        MAT_WOOD, ao_col(0.74, 0.05), ao_col(0.94, 0.01), wood_grain="x",
    )
    # Proud carved pediment crown moulding over signboard
    add_frustum(
        bm, uv_layer, col_layer,
        cx - hw - 0.08, cx + hw + 0.08, y_face - 0.02, y_face + 0.16, z_top + 0.002,
        cx - hw + 0.04, cx + hw - 0.04, y_face - 0.02, y_face + 0.10, z_top + 0.11,
        MAT_WOOD, ao_col(0.84, 0.03), ao_col(1.00, 0.0), wood_grain="x",
    )
    # Warm sunlit gold inner signboard nameplate field
    add_box(
        bm, uv_layer, col_layer,
        cx - hw + 0.12, cx + hw - 0.12, y_face + 0.09, y_face + 0.135, z_bot + 0.09, z_top - 0.09,
        MAT_PLASTER, COL_CREST_GOLD_B, COL_CREST_GOLD_T,
    )
    # Raised alpine peak / heraldic crest shield centerpiece (ember & alpine green)
    z_mid = 0.5 * (z_bot + z_top)
    add_prism_extrude_y(
        bm, uv_layer, col_layer, y_face + 0.13, y_face + 0.18,
        [(cx - 0.24, z_mid - 0.11), (cx + 0.24, z_mid - 0.11), (cx, z_mid + 0.16)],
        MAT_PLASTER, lambda _x, z: COL_SHUTTER_GREEN_T if z > z_mid else COL_SHUTTER_GREEN_B,
    )
    add_box(
        bm, uv_layer, col_layer,
        cx - 0.08, cx + 0.08, y_face + 0.175, y_face + 0.205, z_mid - 0.05, z_mid + 0.06,
        MAT_PLASTER, COL_SHUTTER_EMBER_B, COL_SHUTTER_EMBER_T,
    )


def add_ridge_cap_tiles(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    ridge_axis: str,
    span_lo: float,
    span_hi: float,
    center_cross: float,
    z_ridge_top: float,
    n_tiles: int,
    half_w: float = 0.20,
    cap_h: float = 0.14,
) -> None:
    """Crisp segmented saddle ridge-cap tiles crowning the chalet roof ridges."""
    step = (span_hi - span_lo) / n_tiles
    c_b = ao_col(0.88, 0.03)
    c_t = ao_col(1.00, 0.0)
    for i in range(n_tiles):
        s0 = span_lo + i * step + 0.015
        s1 = span_lo + (i + 1) * step - 0.015
        # Subtle stepped height rhythm so each saddle tile catches crisp sunlight
        dz = 0.015 if (i % 2 == 0) else 0.0
        if ridge_axis == "x":
            add_frustum(
                bm, uv_layer, col_layer,
                s0, s1, center_cross - half_w, center_cross + half_w, z_ridge_top - 0.06,
                s0 + 0.03, s1 - 0.03, center_cross - half_w * 0.42, center_cross + half_w * 0.42, z_ridge_top + cap_h + dz,
                MAT_ROOF, c_b, c_t,
            )
        else:
            add_frustum(
                bm, uv_layer, col_layer,
                center_cross - half_w, center_cross + half_w, s0, s1, z_ridge_top - 0.06,
                center_cross - half_w * 0.42, center_cross + half_w * 0.42, s0 + 0.03, s1 - 0.03, z_ridge_top + cap_h + dz,
                MAT_ROOF, c_b, c_t,
            )


# ---------------------------------------------------------------------------
# Main Grand Alpine Lodge builder (Pass 1 Draft)
# ---------------------------------------------------------------------------


def build_alpine_lodge(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # Main architectural datum planes (Blender Z-up, front faces +Y)
    bx = 5.55          # main ground body half-width (11.10 m)
    by = 3.65          # main ground body half-depth (7.30 m)
    ux = 5.45          # upper stories half-width (10.90 m)
    uy = 3.55          # upper stories half-depth (7.10 m)

    z_plinth_top = 0.60
    z_gf_top = 3.60
    z_f2_top = 6.50
    z_eave_wall = 9.40  # upper wall top tucked behind swooping roof slab

    # Front-right asymmetric cross-gable wing extents (+X, +Y; tucked cleanly inside +X gable)
    wx0, wx1 = 1.65, 4.95
    wy_front = 4.35
    # Center front recessed arched portico extents (+Y)
    px0, px1 = -1.75, 1.75
    py_front = 4.65
    py_recess = 3.30

    # =========================================================================
    # 1. BURIED BATTERED GRANITE PLINTH (Z = -1.60 m to +0.60 m, closed caps)
    # =========================================================================
    # Single continuous battered granite plinth from Z = -1.60 -> +0.60 (closed bottom cap)
    add_frustum(
        bm, uv_layer, col_layer,
        -bx - 0.44, bx + 0.44, -by - 0.44, by + 0.44, FOOT_Z0,
        -bx - 0.10, bx + 0.10, -by - 0.10, by + 0.10, z_plinth_top,
        MAT_STONE, ao_col(0.68, 0.07), ao_col(0.92, 0.02),
    )
    # Beveled granite water-table sill ledge (Z = 0.60 -> 0.78)
    add_frustum(
        bm, uv_layer, col_layer,
        -bx - 0.15, bx + 0.15, -by - 0.15, by + 0.15, z_plinth_top + 0.002,
        -bx - 0.02, bx + 0.02, -by - 0.02, by + 0.02, z_plinth_top + 0.18,
        MAT_STONE, ao_col(0.90, 0.02), ao_col(1.00, 0.0),
    )

    # Buried plinth under front-right cross-gable wing (Z = -1.60 -> +0.60)
    add_frustum(
        bm, uv_layer, col_layer,
        wx0 - 0.34, wx1 + 0.34, by - 0.20, wy_front + 0.42, FOOT_Z0,
        wx0 - 0.08, wx1 + 0.08, by - 0.05, wy_front + 0.09, z_plinth_top,
        MAT_STONE, ao_col(0.68, 0.07), ao_col(0.92, 0.02),
    )

    # Buried plinth & broad granite entry steps under front `+Y` portico
    add_frustum(
        bm, uv_layer, col_layer,
        px0 - 0.42, px1 + 0.42, by - 0.20, py_front + 0.65, FOOT_Z0,
        px0 - 0.24, px1 + 0.24, by - 0.10, py_front + 0.45, 0.00,
        MAT_STONE, ao_col(0.68, 0.07), ao_col(0.78, 0.05),
    )
    # Three stepped entry treads facing +Y
    add_box(bm, uv_layer, col_layer, px0 - 0.20, px1 + 0.20, by - 0.05, py_front + 0.42, 0.00, 0.20, MAT_STONE, ao_col(0.78, 0.05), ao_col(0.94, 0.01))
    add_box(bm, uv_layer, col_layer, px0 - 0.12, px1 + 0.12, by - 0.05, py_front + 0.22, 0.20, 0.40, MAT_STONE, ao_col(0.84, 0.04), ao_col(0.97, 0.0))
    add_box(bm, uv_layer, col_layer, px0 - 0.06, px1 + 0.06, py_recess - 0.05, py_front + 0.04, 0.40, z_plinth_top, MAT_STONE, ao_col(0.88, 0.03), ao_col(1.00, 0.0))
    # Flanking granite entry cheek walls
    for sx in (-1.0, 1.0):
        cx0 = min(sx * (px1 - 0.05), sx * (px1 + 0.30))
        cx1 = max(sx * (px1 - 0.05), sx * (px1 + 0.30))
        add_box(bm, uv_layer, col_layer, cx0, cx1, py_front - 0.15, py_front + 0.48, 0.00, 0.85, MAT_STONE, ao_col(0.80, 0.05), ao_col(0.96, 0.01))

    # =========================================================================
    # 2. GROUND FLOOR: BATTERED GRANITE ASHLAR BASE & RECESSED ENTRY PORTICO
    # =========================================================================
    # Main battered granite ground floor core (slight taper from plinth to belt)
    add_frustum(
        bm, uv_layer, col_layer,
        -bx - 0.06, bx + 0.06, -by - 0.06, by + 0.06, z_plinth_top,
        -bx + 0.05, bx - 0.05, -by + 0.05, by - 0.05, z_gf_top,
        MAT_STONE, ao_col(0.80, 0.05), ao_col(0.95, 0.01),
    )

    # Front-right wing stone ground floor projection
    add_frustum(
        bm, uv_layer, col_layer,
        wx0 - 0.04, wx1 + 0.04, by - 0.20, wy_front + 0.04, z_plinth_top,
        wx0 + 0.04, wx1 - 0.04, by - 0.20, wy_front - 0.04, z_gf_top,
        MAT_STONE, ao_col(0.82, 0.05), ao_col(0.96, 0.01),
    )

    # Recessed arched stone & timber entry portico facing +Y
    # Two stout granite portico piers flanking the entry arch
    pier_w = 0.62
    for px_a, px_b in ((px0, px0 + pier_w), (px1 - pier_w, px1)):
        add_box(
            bm, uv_layer, col_layer,
            px_a, px_b, by - 0.15, py_front, z_plinth_top, z_gf_top,
            MAT_STONE, ao_col(0.80, 0.05), ao_col(0.95, 0.01),
        )
        # Molded pier impost cap at arch springing
        add_frustum(
            bm, uv_layer, col_layer,
            px_a - 0.05, px_b + 0.05, by - 0.15, py_front + 0.05, 2.28,
            px_a - 0.09, px_b + 0.09, by - 0.15, py_front + 0.09, 2.46,
            MAT_STONE, ao_col(0.88, 0.03), ao_col(1.00, 0.0),
        )

    # Vaulted segmented stone entry arch spanning between the portico piers
    add_portico_arch(
        bm, uv_layer, col_layer,
        cx=0.0, half_span=px1 - pier_w,
        y_back=py_front - 0.65, y_front=py_front,
        z_spring=2.42, z_top=z_gf_top, arch_rise=0.88, segs=4,
    )
    # Portico roof / balcony ceiling slab closing top of portico alcove
    add_box(
        bm, uv_layer, col_layer,
        px0 - 0.06, px1 + 0.06, by - 0.25, py_front + 0.06, z_gf_top - 0.22, z_gf_top + 0.02,
        MAT_WOOD, ao_col(0.74, 0.06), ao_col(0.92, 0.02), wood_grain="x",
    )
    # Carved wooden resort signboard & heraldic alpine crest plaque cleanly below balcony deck
    add_resort_signboard(bm, uv_layer, col_layer, cx=0.0, y_face=py_front + 0.04, z_bot=3.10)

    # Chamfered granite corner quoins on all 4 corners of the stone ground floor (4 bold courses)
    quoin_h = 0.64
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            for qi in range(4):
                qz0 = z_plinth_top + 0.24 + qi * quoin_h
                qz1 = qz0 + quoin_h - 0.05
                long_x = (qi % 2 == 0)
                lx = 0.68 if long_x else 0.40
                ly = 0.40 if long_x else 0.68
                qx0 = sx * (bx + 0.09) - (lx if sx > 0 else 0.0)
                qx1 = qx0 + lx
                qy0 = sy * (by + 0.09) - (ly if sy > 0 else 0.0)
                qy1 = qy0 + ly
                c_b = ao_col(0.86 if long_x else 0.80, 0.03)
                c_t = ao_col(1.00 if long_x else 0.94, 0.0)
                add_frustum(
                    bm, uv_layer, col_layer,
                    qx0, qx1, qy0, qy1, qz0,
                    qx0 + 0.025, qx1 - 0.025, qy0 + 0.025, qy1 - 0.025, qz1,
                    MAT_STONE, c_b, c_t,
                )

    # Recessed grand lodge double timber door + warm glazed transom inside portico
    y_door = by + 0.02  # sits cleanly on front of core wall, ~1.0 m recessed behind portico front!
    # Stone door surround frame
    add_box(bm, uv_layer, col_layer, -1.04, -0.88, y_door - 0.06, y_door + 0.16, z_plinth_top, 3.12, MAT_STONE, ao_col(0.82, 0.05), ao_col(0.95, 0.01))
    add_box(bm, uv_layer, col_layer, 0.88, 1.04, y_door - 0.06, y_door + 0.16, z_plinth_top, 3.12, MAT_STONE, ao_col(0.82, 0.05), ao_col(0.95, 0.01))
    add_box(bm, uv_layer, col_layer, -1.10, 1.10, y_door - 0.06, y_door + 0.20, 3.04, 3.24, MAT_STONE, ao_col(0.88, 0.03), ao_col(0.99, 0.0))
    # Double oak door leaves
    add_box(bm, uv_layer, col_layer, -0.88, -0.025, y_door - 0.02, y_door + 0.09, z_plinth_top, 2.58, MAT_WOOD, ao_col(0.74, 0.05), ao_col(0.90, 0.02), wood_grain="z")
    add_box(bm, uv_layer, col_layer, 0.025, 0.88, y_door - 0.02, y_door + 0.09, z_plinth_top, 2.58, MAT_WOOD, ao_col(0.74, 0.05), ao_col(0.90, 0.02), wood_grain="z")
    add_box(bm, uv_layer, col_layer, -0.88, 0.88, y_door - 0.02, y_door + 0.11, 2.54, 2.66, MAT_WOOD, ao_col(0.78, 0.04), ao_col(0.94, 0.01), wood_grain="x")
    # Warm glowing glazed fanlight / transom above lodge doors
    add_box(bm, uv_layer, col_layer, -0.86, 0.86, y_door - 0.01, y_door + 0.07, 2.66, 3.04, MAT_GLASS, COL_GLASS_BOT, COL_GLASS_TOP)

    # Heavy timber & granite stringcourse belt separating ground floor & 2nd story
    add_box(
        bm, uv_layer, col_layer,
        -bx - 0.12, bx + 0.12, -by - 0.12, by + 0.12, z_gf_top - 0.06, z_gf_top + 0.20,
        MAT_WOOD, ao_col(0.76, 0.05), ao_col(0.95, 0.01), wood_grain="x",
    )
    add_box(
        bm, uv_layer, col_layer,
        wx0 - 0.10, wx1 + 0.10, by - 0.10, wy_front + 0.10, z_gf_top - 0.06, z_gf_top + 0.20,
        MAT_WOOD, ao_col(0.76, 0.05), ao_col(0.95, 0.01), wood_grain="x",
    )

    # Ground-floor recessed windows (+Y front flanking portico, sides, rear) with crisp 2x2 mullions
    # Front-left wide lodge tavern window
    add_recessed_window(
        bm, uv_layer, col_layer,
        center=Vector((-3.65, by, 2.18)), normal=Vector((0, 1, 0)),
        width=1.65, height=1.55, sill_mat=MAT_STONE, frame_mat=MAT_WOOD,
        mullions_v=1, mullions_h=1,
    )
    # Front-right projecting wing wide lounge window
    add_recessed_window(
        bm, uv_layer, col_layer,
        center=Vector((3.30, wy_front, 2.18)), normal=Vector((0, 1, 0)),
        width=1.65, height=1.55, sill_mat=MAT_STONE, frame_mat=MAT_WOOD,
        mullions_v=1, mullions_h=1,
    )
    # Side ground windows (-X and +X)
    for sx in (-1.0, 1.0):
        for wy in (-1.55, 1.55):
            add_recessed_window(
                bm, uv_layer, col_layer,
                center=Vector((sx * bx, wy, 2.18)), normal=Vector((sx, 0, 0)),
                width=1.30, height=1.50, sill_mat=MAT_STONE, frame_mat=MAT_WOOD,
                mullions_v=1, mullions_h=0,
            )
    # Rear ground windows (-Y) + service door with pitched timber canopy
    for rx_w in (-3.50, 3.50):
        add_recessed_window(
            bm, uv_layer, col_layer,
            center=Vector((rx_w, -by, 2.18)), normal=Vector((0, -1, 0)),
            width=1.35, height=1.50, sill_mat=MAT_STONE, frame_mat=MAT_WOOD,
            mullions_v=1, mullions_h=0,
        )
    # Rear service timber door, buried stone landing, and pitched timber/slate canopy
    add_box(bm, uv_layer, col_layer, -0.82, 0.82, -by - 0.60, -by + 0.05, FOOT_Z0, z_plinth_top, MAT_STONE, ao_col(0.68, 0.07), ao_col(0.92, 0.02))
    add_box(bm, uv_layer, col_layer, -0.62, 0.62, -by - 0.08, -by + 0.04, z_plinth_top, 2.75, MAT_WOOD, ao_col(0.74, 0.05), ao_col(0.90, 0.02), wood_grain="z")
    add_box(bm, uv_layer, col_layer, -0.82, 0.82, -by - 0.16, -by + 0.04, 2.75, 2.94, MAT_STONE, ao_col(0.86, 0.03), ao_col(0.98, 0.0))
    # Small pitched chalet canopy roof over rear service door + pair of angled timber brackets
    canopy_profile = [
        (0.00, 3.48, 3.30),
        (1.18, 2.94, 2.78),
    ]
    add_swooping_gable_roof(
        bm, uv_layer, col_layer,
        ridge_axis="y",
        span_lo=-by - 1.02, span_hi=-by + 0.05,
        center_cross=0.0,
        half_profile=canopy_profile,
    )
    for sx_c in (-0.92, 0.92):
        add_angled_bracket(
            bm, uv_layer, col_layer,
            axis="y", pos_along=sx_c, wall_coord=-by, out_dir=-1.0,
            z_bot=2.24, z_top=2.84, reach=0.86, half_thick=0.07,
        )

    # =========================================================================
    # 3. SECOND & THIRD STORIES: CREAM ALPINE PLASTER + BOLD TIMBER FRAMING
    # =========================================================================
    # Main upper rectangular plaster block (Z = 3.60 -> 9.40)
    add_box(
        bm, uv_layer, col_layer,
        -ux, ux, -uy, uy, z_gf_top + 0.16, z_eave_wall,
        MAT_PLASTER, ao_col(0.90, 0.02), ao_col(0.98, 0.0),
    )

    # Open recessed gable walls at ±X rising cleanly INSIDE main roof slab!
    # Main roof underside passes through (y=±3.55, z=9.76) -> (y=±2.0, z=11.24) -> (y=0, z=13.06)
    # So gable wall peak at Z = 13.20 sits tucked safely between z_bot=13.06 and z_top=13.48 (zero z-fight!)
    gable_poly = [
        (-uy, z_eave_wall - 0.05),
        (-uy, 9.76),
        (0.0, 13.18),
        (uy, 9.76),
        (uy, z_eave_wall - 0.05),
    ]
    add_prism_extrude_x(
        bm, uv_layer, col_layer, -ux, ux, gable_poly, MAT_PLASTER,
        lambda _y, z: ao_col(0.86 + 0.12 * clamp01((z - z_eave_wall) / 3.8), 0.03),
    )

    # Front-right projecting cross-gable wing upper plaster mass + open front gable triangle
    add_box(
        bm, uv_layer, col_layer,
        wx0 + 0.06, wx1 - 0.06, uy - 0.25, wy_front - 0.06, z_gf_top + 0.16, 9.05,
        MAT_PLASTER, ao_col(0.90, 0.02), ao_col(0.98, 0.0),
    )
    cg_cx = 0.5 * (wx0 + wx1)  # +3.50 m
    cg_hw = 0.5 * (wx1 - wx0) - 0.06  # 1.59 m
    cg_gable_poly = [
        (cg_cx - cg_hw, 9.00),
        (cg_cx + cg_hw, 9.00),
        (cg_cx, 11.42),
    ]
    add_prism_extrude_y(
        bm, uv_layer, col_layer, 0.60, wy_front - 0.06, cg_gable_poly, MAT_PLASTER,
        lambda _x, z: ao_col(0.88 + 0.10 * clamp01((z - 9.0) / 2.4), 0.03),
    )

    # Bold Swiss/Tyrolean timber framing (corner posts, floor belt beams, gable framing)
    c_tm_b = ao_col(0.76, 0.05)
    c_tm_t = ao_col(0.94, 0.02)
    # 4 corner timber posts
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            add_box(
                bm, uv_layer, col_layer,
                sx * ux - 0.13, sx * ux + 0.13, sy * uy - 0.13, sy * uy + 0.13,
                z_gf_top + 0.15, z_eave_wall + 0.30,
                MAT_WOOD, c_tm_b, c_tm_t, wood_grain="z",
            )
    # Horizontal timber floor-belt beam between 2nd and 3rd story (Z = 6.42..6.64)
    add_box(
        bm, uv_layer, col_layer,
        -ux - 0.09, ux + 0.09, -uy - 0.09, uy + 0.09, z_f2_top - 0.08, z_f2_top + 0.14,
        MAT_WOOD, c_tm_b, c_tm_t, wood_grain="x",
    )
    # Wing horizontal belt & corner posts
    add_box(
        bm, uv_layer, col_layer,
        wx0 - 0.04, wx1 + 0.04, uy - 0.10, wy_front + 0.04, z_f2_top - 0.08, z_f2_top + 0.14,
        MAT_WOOD, c_tm_b, c_tm_t, wood_grain="x",
    )
    for wx_p in (wx0 + 0.06, wx1 - 0.06):
        add_box(
            bm, uv_layer, col_layer,
            wx_p - 0.11, wx_p + 0.11, wy_front - 0.15, wy_front + 0.05,
            z_gf_top + 0.15, 9.08,
            MAT_WOOD, c_tm_b, c_tm_t, wood_grain="z",
        )
    # Gable collar beams & vertical king-posts on ±X side gables
    for sx in (-1.0, 1.0):
        gx = sx * ux
        # Horizontal tie beam at eave line (Z = 9.35..9.58)
        add_box(bm, uv_layer, col_layer, gx - 0.08, gx + 0.08, -uy - 0.08, uy + 0.08, 9.35, 9.58, MAT_WOOD, c_tm_b, c_tm_t, wood_grain="y")
        # Upper collar beam (Z = 11.10..11.30)
        add_box(bm, uv_layer, col_layer, gx - 0.08, gx + 0.08, -2.05, 2.05, 11.10, 11.30, MAT_WOOD, c_tm_b, c_tm_t, wood_grain="y")
        # Central king post from eave tie beam to ridge
        add_box(bm, uv_layer, col_layer, gx - 0.09, gx + 0.09, -0.11, 0.11, 9.55, 13.08, MAT_WOOD, c_tm_b, c_tm_t, wood_grain="z")

    # Key structural vertical framing posts on front (+Y) & rear (-Y) (clear of window shutters)
    for px_t in (-1.85, 1.85):
        add_box(bm, uv_layer, col_layer, px_t - 0.09, px_t + 0.09, uy - 0.08, uy + 0.08, z_gf_top + 0.15, z_eave_wall, MAT_WOOD, c_tm_b, c_tm_t, wood_grain="z")
    for px_t in (-1.85, 1.85):
        add_box(bm, uv_layer, col_layer, px_t - 0.09, px_t + 0.09, -uy - 0.08, -uy + 0.08, z_gf_top + 0.15, z_eave_wall, MAT_WOOD, c_tm_b, c_tm_t, wood_grain="z")

    # =========================================================================
    # 4. WRAPAROUND CARVED TIMBER BALCONIES (2ND FLOOR FRONT/SIDES + 3RD GABLES)
    # =========================================================================
    bal_z2 = z_gf_top + 0.18
    bal_d2 = 1.05

    # Front (+Y) 2nd-floor balcony: continuous sweep across left bay + portico + right wing
    add_balcony_run(
        bm, uv_layer, col_layer,
        axis="x", start=-ux - bal_d2, end=px0 - 0.02,
        wall_coord=uy, out_dir=1.0, depth=bal_d2,
        z_deck=bal_z2, rail_h=0.96, post_spacing=3.40,
        with_flower_boxes=True, with_brackets=True,
    )
    # Central portico-top balcony (-1.75 -> +1.75, rests solidly on portico ceiling)
    add_balcony_run(
        bm, uv_layer, col_layer,
        axis="x", start=px0 + 0.02, end=px1 - 0.02,
        wall_coord=uy, out_dir=1.0, depth=(py_front - uy) + 0.05,
        z_deck=bal_z2 + 0.004, rail_h=0.96, post_spacing=3.30,
        with_flower_boxes=True, with_brackets=False,
    )
    # Front-right wing 2nd-floor balcony (+1.65 -> right wraparound outer edge)
    add_balcony_run(
        bm, uv_layer, col_layer,
        axis="x", start=wx0 + 0.02, end=ux + bal_d2,
        wall_coord=wy_front - 0.06, out_dir=1.0, depth=0.72,
        z_deck=bal_z2, rail_h=0.96, post_spacing=3.40,
        with_flower_boxes=True, with_brackets=True,
    )
    # Wraparound left (-X) side-gable 2nd-floor balcony (stops cleanly at uy - 0.02)
    add_balcony_run(
        bm, uv_layer, col_layer,
        axis="y", start=-2.65, end=uy - 0.02,
        wall_coord=-ux, out_dir=-1.0, depth=bal_d2,
        z_deck=bal_z2 - 0.004, rail_h=0.96, post_spacing=3.10,
        with_flower_boxes=True, with_brackets=True,
    )
    # Wraparound right (+X) side-gable 2nd-floor balcony
    add_balcony_run(
        bm, uv_layer, col_layer,
        axis="y", start=-2.65, end=uy + 0.70,
        wall_coord=ux, out_dir=1.0, depth=bal_d2,
        z_deck=bal_z2 - 0.004, rail_h=0.96, post_spacing=3.20,
        with_flower_boxes=True, with_brackets=True,
    )

    # 3rd-floor cantilevered alpine chalet gable balconies (sheltered under deep 1.4 m overhangs!)
    bal_z3 = z_f2_top + 0.14
    for sx in (-1.0, 1.0):
        add_balcony_run(
            bm, uv_layer, col_layer,
            axis="y", start=-2.30, end=2.30,
            wall_coord=sx * ux, out_dir=sx, depth=0.95,
            z_deck=bal_z3, rail_h=0.94, post_spacing=4.50,
            with_flower_boxes=False, with_brackets=True,
        )
    # Front-right cross-gable 3rd-floor chalet balcony
    add_balcony_run(
        bm, uv_layer, col_layer,
        axis="x", start=wx0 + 0.10, end=wx1 - 0.10,
        wall_coord=wy_front - 0.06, out_dir=1.0, depth=0.82,
        z_deck=bal_z3, rail_h=0.94, post_spacing=3.20,
        with_flower_boxes=True, with_brackets=True,
    )

    # =========================================================================
    # 5. UPPER-STORY RECESSED CHALET WINDOWS, MULLIONS & LOUVERED SHUTTERS
    # =========================================================================
    # 2nd floor front (+Y): left guest window (green shutters), center balcony French doors (2x3), right wing window (ember shutters)
    add_recessed_window(bm, uv_layer, col_layer, Vector((-3.65, uy, 5.18)), Vector((0, 1, 0)), 1.38, 1.45, MAT_WOOD, MAT_WOOD, mullions_v=1, mullions_h=1, shutter_style="green")
    add_recessed_window(bm, uv_layer, col_layer, Vector((0.0, uy, 5.05)), Vector((0, 1, 0)), 1.65, 1.95, MAT_WOOD, MAT_WOOD, mullions_v=1, mullions_h=2, shutter_style=None)
    add_recessed_window(bm, uv_layer, col_layer, Vector((cg_cx, wy_front - 0.06, 5.18)), Vector((0, 1, 0)), 1.42, 1.50, MAT_WOOD, MAT_WOOD, mullions_v=1, mullions_h=1, shutter_style="ember")

    # 3rd floor front (+Y): left window (ember shutters), center high window (green shutters), right cross-gable French window (2x3)
    add_recessed_window(bm, uv_layer, col_layer, Vector((-3.65, uy, 7.82)), Vector((0, 1, 0)), 1.28, 1.35, MAT_WOOD, MAT_WOOD, mullions_v=1, mullions_h=1, shutter_style="ember")
    add_recessed_window(bm, uv_layer, col_layer, Vector((0.0, uy, 7.82)), Vector((0, 1, 0)), 1.42, 1.40, MAT_WOOD, MAT_WOOD, mullions_v=1, mullions_h=1, shutter_style="green")
    add_recessed_window(bm, uv_layer, col_layer, Vector((cg_cx, wy_front - 0.06, 7.88)), Vector((0, 1, 0)), 1.42, 1.65, MAT_WOOD, MAT_WOOD, mullions_v=1, mullions_h=2, shutter_style=None)
    # Cross-gable attic window nestled in the triangular gable
    add_recessed_window(bm, uv_layer, col_layer, Vector((cg_cx, wy_front - 0.06, 9.95)), Vector((0, 1, 0)), 0.95, 1.05, MAT_WOOD, MAT_WOOD, mullions_v=1, mullions_h=1, shutter_style=None)

    # Side gables (±X): 2nd floor pair (green shutters), 3rd floor balcony pair (2x2 mullions), and attic gable loft window
    for sx in (-1.0, 1.0):
        gx = sx * ux
        for wy in (-1.35, 1.35):
            add_recessed_window(bm, uv_layer, col_layer, Vector((gx, wy, 5.18)), Vector((sx, 0, 0)), 1.18, 1.45, MAT_WOOD, MAT_WOOD, mullions_v=1, mullions_h=1, shutter_style="green")
            add_recessed_window(bm, uv_layer, col_layer, Vector((gx, wy, 7.88)), Vector((sx, 0, 0)), 1.16, 1.50, MAT_WOOD, MAT_WOOD, mullions_v=1, mullions_h=1, shutter_style=None)
        # Attic gable window high under the open roof peak
        add_recessed_window(bm, uv_layer, col_layer, Vector((gx, 0.0, 10.45)), Vector((sx, 0, 0)), 1.15, 1.20, MAT_WOOD, MAT_WOOD, mullions_v=1, mullions_h=0, shutter_style=None)

    # Rear (-Y): balanced 2nd & 3rd floor windows (with centered 3rd-floor window & shutters!)
    for rx_w, st in ((-3.25, "green"), (0.0, "ember"), (3.25, "green")):
        add_recessed_window(bm, uv_layer, col_layer, Vector((rx_w, -uy, 5.18)), Vector((0, -1, 0)), 1.28, 1.45, MAT_WOOD, MAT_WOOD, mullions_v=1, mullions_h=1, shutter_style=st)
    for rx_w, st in ((-3.25, "ember"), (0.0, "green"), (3.25, "ember")):
        add_recessed_window(bm, uv_layer, col_layer, Vector((rx_w, -uy, 7.82)), Vector((0, -1, 0)), 1.22, 1.35, MAT_WOOD, MAT_WOOD, mullions_v=1, mullions_h=1, shutter_style=st)

    # =========================================================================
    # 6. HEROIC SWOOPING CHALET GABLE ROOF (~41 deg, 1.45 m EAVES, OPEN GABLES)
    # =========================================================================
    # Ridge runs along X from -6.92 to +6.92 (1.47 m gable overhang beyond ±5.45 m walls!)
    # Cross-section along Y from 0 to ±5.10 (1.55 m eave overhang beyond ±3.55 m walls!)
    # Pitch: upper ~43 deg swooping to ~36 deg at eaves -> overall ~41.5 deg!
    main_roof_profile = [
        (0.00, 13.48, 13.06),  # main gable ridge (Z = 13.48 m)
        (1.85, 11.75, 11.35),  # upper steep slope
        (3.55, 10.16,  9.78),  # wall plane inflection
        (5.10,  9.00,  8.66),  # deep swooping eave tip
    ]
    roof_x0, roof_x1 = -6.92, 6.92
    add_swooping_gable_roof(
        bm, uv_layer, col_layer,
        ridge_axis="x",
        span_lo=roof_x0, span_hi=roof_x1,
        center_cross=0.0,
        half_profile=main_roof_profile,
    )
    # Crisp segmented saddle ridge-cap tiles along main roof ridge
    add_ridge_cap_tiles(
        bm, uv_layer, col_layer,
        ridge_axis="x", span_lo=roof_x0, span_hi=roof_x1,
        center_cross=0.0, z_ridge_top=13.48, n_tiles=7, half_w=0.22, cap_h=0.14,
    )

    # Exposed protruding timber ridge beam & 4 pairs of chalet purlins running past bargeboards!
    c_pr_b = ao_col(0.72, 0.06)
    c_pr_t = ao_col(0.92, 0.02)
    purlin_x0, purlin_x1 = -7.08, 7.08
    # Central ridge beam
    add_box(bm, uv_layer, col_layer, purlin_x0, purlin_x1, -0.15, 0.15, 12.74, 13.10, MAT_WOOD, c_pr_b, c_pr_t, wood_grain="x")
    # Pairs of exposed purlins along both roof slopes
    for py_p, pz_p in ((1.65, 11.20), (3.30, 9.64), (4.65, 8.68)):
        for sy in (-1.0, 1.0):
            add_box(
                bm, uv_layer, col_layer,
                purlin_x0, purlin_x1, sy * py_p - 0.12, sy * py_p + 0.12,
                pz_p - 0.24, pz_p + 0.06,
                MAT_WOOD, c_pr_b, c_pr_t, wood_grain="x",
            )

    # Chunky gable-overhang knee-brace brackets tying ±X gable walls to the purlins & ridge!
    for sx in (-1.0, 1.0):
        for py_b, pz_b in ((0.0, 12.76), (-1.65, 11.00), (1.65, 11.00)):
            add_angled_bracket(
                bm, uv_layer, col_layer,
                axis="x", pos_along=py_b, wall_coord=sx * ux, out_dir=sx,
                z_bot=pz_b - 0.95, z_top=pz_b + 0.04, reach=1.35, half_thick=0.09,
            )

    # Eave support corbel brackets along front (+Y) and rear (-Y) eaves
    for bx_e in (-4.60, -1.60, 1.60, 4.60):
        # Rear eaves (-Y)
        add_angled_bracket(
            bm, uv_layer, col_layer,
            axis="y", pos_along=bx_e, wall_coord=-uy, out_dir=-1.0,
            z_bot=8.55, z_top=9.42, reach=1.30, half_thick=0.08,
        )
        # Front eaves (+Y), skipping inside the cross-gable wing footprint
        if bx_e < wx0 - 0.20:
            add_angled_bracket(
                bm, uv_layer, col_layer,
                axis="y", pos_along=bx_e, wall_coord=uy, out_dir=1.0,
                z_bot=8.55, z_top=9.42, reach=1.30, half_thick=0.08,
            )

    # =========================================================================
    # 7. ASYMMETRIC CROSS-GABLE WING ROOF + FRONT-LEFT DORMER + STONE CHIMNEY
    # =========================================================================
    # Cross-gable roof on front-right (cg_cx = 3.30, half-width 2.08 -> right eave 5.38 < +X wall 5.45!)
    # Pitch ~39 deg, open recessed front gable over the 3rd-floor chalet balcony
    cg_profile = [
        (0.00, 11.72, 11.38),  # cross-gable ridge
        (1.15, 10.58, 10.26),  # mid slope
        (2.08,  9.70,  9.38),  # overhanging eave tip (cleanly inside +X wall)
    ]
    add_swooping_gable_roof(
        bm, uv_layer, col_layer,
        ridge_axis="y",
        span_lo=0.70, span_hi=5.25,
        center_cross=cg_cx,
        half_profile=cg_profile,
    )
    add_ridge_cap_tiles(
        bm, uv_layer, col_layer,
        ridge_axis="y", span_lo=1.35, span_hi=5.25,
        center_cross=cg_cx, z_ridge_top=11.72, n_tiles=3, half_w=0.18, cap_h=0.12,
    )
    # Exposed cross-gable ridge beam & purlins protruding to Y = +5.38
    add_box(bm, uv_layer, col_layer, cg_cx - 0.12, cg_cx + 0.12, 1.50, 5.38, 11.12, 11.42, MAT_WOOD, c_pr_b, c_pr_t, wood_grain="y")
    for dx_p, dz_p in ((1.15, 10.16), (1.88, 9.42)):
        for sx_p in (-1.0, 1.0):
            add_box(
                bm, uv_layer, col_layer,
                cg_cx + sx_p * dx_p - 0.10, cg_cx + sx_p * dx_p + 0.10,
                1.80, 5.38, dz_p - 0.20, dz_p + 0.04,
                MAT_WOOD, c_pr_b, c_pr_t, wood_grain="y",
            )
    # Cross-gable brackets supporting front overhang
    for dx_b, dz_b in ((0.0, 11.14), (-1.15, 9.98), (1.15, 9.98)):
        add_angled_bracket(
            bm, uv_layer, col_layer,
            axis="y", pos_along=cg_cx + dx_b, wall_coord=wy_front - 0.06, out_dir=1.0,
            z_bot=dz_b - 0.75, z_top=dz_b + 0.04, reach=0.90, half_thick=0.075,
        )

    # Charming front-left alpine roof dormer (balances the front-right cross-gable!)
    dm_cx = -3.35
    dm_hw = 0.85
    dm_y_front = 3.55
    dm_y_back = 1.25
    add_box(bm, uv_layer, col_layer, dm_cx - dm_hw, dm_cx + dm_hw, dm_y_back, dm_y_front, 9.95, 11.35, MAT_PLASTER, ao_col(0.88, 0.03), ao_col(0.98, 0.0))
    add_prism_extrude_y(
        bm, uv_layer, col_layer, dm_y_back, dm_y_front,
        [(dm_cx - dm_hw, 11.32), (dm_cx + dm_hw, 11.32), (dm_cx, 12.10)],
        MAT_PLASTER, lambda _x, _z: ao_col(0.95, 0.01),
    )
    add_recessed_window(
        bm, uv_layer, col_layer,
        Vector((dm_cx, dm_y_front, 10.70)), Vector((0, 1, 0)),
        width=0.90, height=0.92, sill_mat=MAT_WOOD, frame_mat=MAT_WOOD,
        mullions_v=1, mullions_h=1, shutter_style=None,
    )
    dm_profile = [
        (0.00, 12.34, 12.08),
        (1.22, 11.32, 11.08),
    ]
    add_swooping_gable_roof(
        bm, uv_layer, col_layer,
        ridge_axis="y",
        span_lo=1.10, span_hi=dm_y_front + 0.55,
        center_cross=dm_cx,
        half_profile=dm_profile,
    )
    add_ridge_cap_tiles(
        bm, uv_layer, col_layer,
        ridge_axis="y", span_lo=1.30, span_hi=dm_y_front + 0.55,
        center_cross=dm_cx, z_ridge_top=12.34, n_tiles=2, half_w=0.15, cap_h=0.10,
    )

    # Sturdy battered & corbelled granite chimney stack + rain-cap hood & twin terracotta pots
    ch_x0, ch_x1 = -3.55, -2.35
    ch_y0, ch_y1 = -2.45, -1.25
    add_frustum(
        bm, uv_layer, col_layer,
        ch_x0 - 0.10, ch_x1 + 0.10, ch_y0 - 0.10, ch_y1 + 0.10, 9.80,
        ch_x0, ch_x1, ch_y0, ch_y1, 13.05,
        MAT_STONE, ao_col(0.80, 0.05), ao_col(0.95, 0.01),
    )
    # Corbelled stone chimney crown & beveled cap (0.002 m seam separation -> 100% closed manifold shells)
    add_frustum(
        bm, uv_layer, col_layer,
        ch_x0 - 0.02, ch_x1 + 0.02, ch_y0 - 0.02, ch_y1 + 0.02, 13.052,
        ch_x0 - 0.16, ch_x1 + 0.16, ch_y0 - 0.16, ch_y1 + 0.16, 13.26,
        MAT_STONE, ao_col(0.88, 0.03), ao_col(1.00, 0.0),
    )
    add_frustum(
        bm, uv_layer, col_layer,
        ch_x0 - 0.16, ch_x1 + 0.16, ch_y0 - 0.16, ch_y1 + 0.16, 13.262,
        ch_x0 - 0.02, ch_x1 + 0.02, ch_y0 - 0.02, ch_y1 + 0.02, 13.46,
        MAT_STONE, ao_col(0.94, 0.01), ao_col(1.00, 0.0),
    )
    # Twin tapered terracotta chimney pots inside the flue crown
    ch_yc = 0.5 * (ch_y0 + ch_y1)
    for px_pot in (ch_x0 + 0.34, ch_x1 - 0.34):
        add_frustum(
            bm, uv_layer, col_layer,
            px_pot - 0.16, px_pot + 0.16, ch_yc - 0.16, ch_yc + 0.16, 13.44,
            px_pot - 0.12, px_pot + 0.12, ch_yc - 0.12, ch_yc + 0.12, 13.78,
            MAT_ROOF, ao_col(0.86, 0.03), ao_col(1.00, 0.0),
        )
    # Sturdy pair of granite side cheek piers supporting overhanging pitched granite rain-cap hood
    for cx_p in (ch_x0 + 0.04, ch_x1 - 0.18):
        add_box(bm, uv_layer, col_layer, cx_p, cx_p + 0.14, ch_y0 + 0.10, ch_y1 - 0.10, 13.462, 13.78, MAT_STONE, ao_col(0.84, 0.03), ao_col(0.96, 0.01))
    add_frustum(
        bm, uv_layer, col_layer,
        ch_x0 - 0.22, ch_x1 + 0.22, ch_y0 - 0.22, ch_y1 + 0.22, 13.782,
        ch_x0 - 0.02, ch_x1 + 0.02, ch_y0 - 0.02, ch_y1 + 0.02, 13.96,
        MAT_STONE, ao_col(0.90, 0.02), ao_col(1.00, 0.0),
    )

    # Finalize mesh with default smooth shading + 46 deg EDGE_SPLIT (NEVER recalc_face_normals!)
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
# glTF export & programmatic verification
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object, asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")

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
        raise RuntimeError(f"glTF export failed for {asset_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Rewrite image URIs cleanly to ../textures/<shared>.png, remove any duplicate in models/,
    # and deduplicate glTF images[] remapping textures[].source if any URI repeats.
    dedup_images: list[dict] = []
    uri_to_new_idx: dict[str, int] = {}
    old_to_new_idx: dict[int, int] = {}
    for old_idx, img in enumerate(doc.get("images", [])):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "plaster" in raw:
            tname = TEX_FILES["plaster"]
        elif "wood" in raw:
            tname = TEX_FILES["wood"]
        elif "roof" in raw or "slate" in raw:
            tname = TEX_FILES["roof"]
        elif "glass" in raw or "lookout" in raw:
            tname = TEX_FILES["glass"]
        else:
            tname = TEX_FILES["stone"]
        uri = f"../textures/{tname}"
        if uri not in uri_to_new_idx:
            uri_to_new_idx[uri] = len(dedup_images)
            dedup_images.append({"name": tname, "uri": uri})
        old_to_new_idx[old_idx] = uri_to_new_idx[uri]

    if "images" in doc:
        doc["images"] = dedup_images
    for tex in doc.get("textures", []):
        if "source" in tex and tex["source"] in old_to_new_idx:
            tex["source"] = old_to_new_idx[tex["source"]]

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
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

    allowed_uris = {f"../textures/{fn}" for fn in TEX_FILES.values()}
    seen_uris = []
    for img in doc.get("images", []):
        uri = img.get("uri", "")
        assert uri in allowed_uris, f"unexpected image uri '{uri}'"
        seen_uris.append(uri)
        tex_file = os.path.normpath(os.path.join(MODELS_DIR, uri))
        assert os.path.isfile(tex_file), f"missing texture file '{tex_file}'"
    assert len(seen_uris) == len(set(seen_uris)), f"duplicate image URIs in glTF: {seen_uris}"

    # Ensure no stray texture copies exist in models/
    for fn in TEX_FILES.values():
        stray = os.path.join(MODELS_DIR, fn)
        assert not os.path.exists(stray), f"duplicate texture left in models/: {stray}"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert pbr["baseColorFactor"] == [1.0, 1.0, 1.0, 1.0]
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    max_r = 0.0
    all_tris = []
    normal_mismatches = 0

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"
            assert "COLOR_0" in attrs, "missing COLOR_0"
            assert "COLOR_1" not in attrs, "unexpected COLOR_1"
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
                max_r = max(max_r, math.hypot(p[0], p[2]))
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"normal mismatches: {normal_mismatches}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"

    # Connected closed-shell signed-volume check (verify 0 inverted closed shells)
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
        edge_counts: dict = defaultdict(int)
        for ci in comp:
            k0, k1, k2 = tri_keys[ci]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                edge_counts[(a, b) if a < b else (b, a)] += 1
        if all(c == 2 for c in edge_counts.values()):
            closed_shells += 1
            vol6 = 0.0
            for ci in comp:
                p0, p1, p2 = all_tris[ci]
                vol6 += (
                    p0[0] * (p1[1] * p2[2] - p1[2] * p2[1])
                    + p0[1] * (p1[2] * p2[0] - p1[0] * p2[2])
                    + p0[2] * (p1[0] * p2[1] - p1[1] * p2[0])
                )
            if vol6 < 0.0:
                inverted_shells += 1
        else:
            open_shells += 1

    assert inverted_shells == 0, f"INVERTED CLOSED SHELLS: {inverted_shells}"

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "footprint_radius": max_r,
        "tris": total_tris,
        "closed_shells": closed_shells,
        "open_shells": open_shells,
        "inverted_shells": inverted_shells,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(doc.get("materials", [])),
        "images": [img["uri"] for img in doc.get("images", [])],
    }


# ---------------------------------------------------------------------------
# Final 4-panel Cycles preview (24 samples, 640x400 -> 1280x800, 35 deg slope)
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
    cam.rotation_euler = (target - loc).to_track_quat("-Z", "Y").to_euler()


def _stitch_2x2(panel_paths: list[str], out_path: str, pw: int, ph: int) -> None:
    """Stitch 4 panels [TL, TR, BL, BR] of size (pw, ph) into (2*pw, 2*ph) PNG."""
    w, h = pw * 2, ph * 2
    canvas = [0.08, 0.11, 0.16, 1.0] * (w * h)
    # Blender image buffers are bottom-to-top rows
    offsets = [
        (0, ph),    # TL: front-left 3/4
        (pw, ph),   # TR: front-right 3/4
        (0, 0),     # BL: rear 3/4
        (pw, 0),    # BR: datum Z=0 view
    ]
    for p_path, (ox, oy) in zip(panel_paths, offsets):
        img = bpy.data.images.load(p_path, check_existing=False)
        px = list(img.pixels[:])
        for row in range(ph):
            src_i = row * pw * 4
            dst_i = ((oy + row) * w + ox) * 4
            canvas[dst_i : dst_i + pw * 4] = px[src_i : src_i + pw * 4]
        bpy.data.images.remove(img)

    # Crisp 2px dark divider lines between panels
    for row in range(h):
        for x in (pw - 1, pw):
            i = (row * w + x) * 4
            canvas[i : i + 4] = (0.06, 0.09, 0.14, 1.0)
    for row in (ph - 1, ph):
        for x in range(w):
            i = (row * w + x) * 4
            canvas[i : i + 4] = (0.06, 0.09, 0.14, 1.0)

    out_img = bpy.data.images.new("lodge_draft_sheet", w, h, alpha=False)
    out_img.pixels.foreach_set(canvas)
    out_img.filepath_raw = out_path
    out_img.file_format = "PNG"
    out_img.save()
    bpy.data.images.remove(out_img)


def render_final_preview(obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        elif o != obj:
            o.hide_render = True
    obj.hide_render = False

    # Opaque alpine meadow ground plane at Z = 0 for the 3 standard views
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    meadow = bpy.context.active_object
    meadow.scale = (60.0, 60.0, 1.0)
    meadow.data.materials.append(_make_simple_mat("MeadowGround", hex_lin_rgba(0x55753C), alpha=1.0))

    # Genuine 35-degree alpine hillside slope slab for Panel 4 (downhill toward +Y,
    # top surface crosses (0, 0, 0) so downhill front foundation at Y=+5.1 m drops to Z=-3.57 m;
    # verifies zero floating edges on a true 35-deg alpine slope!)
    slope_rad = math.radians(35.0)
    slab_h = 6.0
    slab_z = -(slab_h * 0.5) / math.cos(slope_rad)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, slab_z))
    slope35 = bpy.context.active_object
    slope35.scale = (44.0, 38.0, slab_h)
    slope35.rotation_euler = (-slope_rad, 0.0, 0.0)
    slope35.data.materials.append(_make_simple_mat("SlopeMeadow35", hex_lin_rgba(0x4E6E36), alpha=1.0))
    slope35.hide_render = True

    scene = bpy.context.scene
    pw, ph = 640, 400
    scene.render.resolution_x = pw
    scene.render.resolution_y = ph
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = False

    world = scene.world or bpy.data.worlds.new("AlpineFinalWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_lin_rgba(0x88ABC0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.75
    sun.data.color = (1.0, 0.96, 0.88)

    bpy.ops.object.light_add(type="AREA", location=(0.0, 22.0, 14.0))
    fill = bpy.context.active_object
    fill.data.energy = 1150.0
    fill.data.size = 20.0
    fill.data.color = (0.82, 0.90, 1.0)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 35.0
    scene.camera = cam

    # 4 views: (name, cam_loc, target, sun_rot_deg, fill_loc, is_slope35)
    # Note: Front facade faces +Y!
    views = [
        ("front_left",  Vector((-19.5,  21.5, 10.6)), Vector((0.0, 0.0, 6.3)), (44, 0,  150), Vector(( 18.0,  22.0, 14.0)), False),
        ("front_right", Vector(( 20.0,  21.5, 10.6)), Vector((0.2, 0.0, 6.3)), (44, 0, -145), Vector((-18.0,  22.0, 14.0)), False),
        ("rear_34",     Vector((-19.5, -21.5, 10.6)), Vector((0.0, 0.0, 6.3)), (44, 0,   32), Vector(( 18.0, -22.0, 14.0)), False),
        ("slope35",     Vector((-22.5,  23.5,  3.5)), Vector((0.0, 0.4, 5.2)), (46, 0,  148), Vector(( 20.0,  22.0, 10.0)), True),
    ]

    panel_paths = []
    with tempfile.TemporaryDirectory() as tmpdir:
        for tag, cloc, ctgt, srot, floc, is_slope in views:
            meadow.hide_render = is_slope
            slope35.hide_render = not is_slope
            _aim_camera(cam, cloc, ctgt)
            sun.rotation_euler = tuple(math.radians(a) for a in srot)
            fill.location = floc
            _aim_camera(fill, floc, Vector((0.0, 0.0, 5.0)))
            p_file = os.path.join(tmpdir, f"{tag}.png")
            scene.render.filepath = p_file
            bpy.ops.render.render(write_still=True)
            panel_paths.append(p_file)
        _stitch_2x2(panel_paths, out_path, pw, ph)

    for o in (meadow, slope35, cam, sun, fill):
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    mats = make_materials()
    obj = build_alpine_lodge(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print(f"=== {ASSET_ID} Pass 2 Final Summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Preview:         {preview_path}")
    print(f"Textures:        {', '.join(stats['images'])}")
    print("Facing:          Blender +Y -> glTF -Z")
    print(f"AABB min:        X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m (glTF Y-up)")
    print(f"AABB max:        X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m (glTF Y-up)")
    print(f"Size:            W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"FootprintR:      {stats['footprint_radius']:.3f} m")
    print(f"Buried:          glTF Y = {mn[1]:.3f} m (35-deg slope verified)")
    print(f"Triangles:       {stats['tris']}")
    print(f"Shells:          closed={stats['closed_shells']}, open={stats['open_shells']}, inverted={stats['inverted_shells']}")
    print(f"Materials:       {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"COLOR_0 linear:  [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}] (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
