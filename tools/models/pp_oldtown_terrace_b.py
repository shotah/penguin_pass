# SPDX-License-Identifier: CC0-1.0
"""Narrow eaves-front dormer townhouse (`pp_oldtown_terrace_b`) for Millbrook Old Town.

Authors an abutting Alpine-Burgundian / Tyrolean burgher townhouse in Blender 5.3
following `docs/courses/millbrook-old-town.md` (sections 1 & 5), `docs/art-direction.md`,
and `docs/blender-assets.md`:
- Front facade faces Blender `-Y` -> glTF `+Z` (`export_yup=True`), centred on origin.
- Strict dimensional contract:
  - Width (X): exactly `6.40 m` (`X = -3.20 .. +3.20`); zero lateral overhang past `±3.20`.
  - Depth (glTF Z / Blender Y): main wall body `±4.00 m` (`8.00 m`); eaves, Juliette
    balcony, flower boxes, and steps strictly within `±4.30 m`.
  - Height (glTF Y / Blender Z): `10.60 m` above ground (`Y = 0.0`), buried stone plinth
    and parallel doorway sub-stairs extending cleanly down to `-1.60 m`.
- Architectural features:
  - Plain, closed, finished party side walls (`X = ±3.20`) so alley-exposed sides read cleanly.
  - Dressed granite ashlar buried plinth, ground-floor corner quoins, and stringcourse belt.
  - Sunlit ochre (`#D9B075`) main limewash stucco with faded rose (`#CFA18E`) accents on the
    central Juliette-balcony bay panel, under-eave frieze, window aprons, and dormer gables.
  - Arched stone fanlight doorway with radial voussoirs, keystone, spoked warm transom,
    panelled oak door, forged-iron wall lantern, and compact steps + parallel buried sub-stairs.
  - Second-floor wrought-iron Juliette balcony over carved stone corbels, slate-blue
    louvered shutters, and overflowing flower boxes.
  - Simple grounded rear elevation with modest mullioned windows and garden door.
  - Steep eaves-parallel aged clay-tile roof with carved oak eave corbels, twin pitched
    dormers, and tall corbelled granite chimney with twin clay pots.
- Reuses 4 shared read-only textures in `godot/assets/penguin-pass/textures/` plus 2 flat
  matte PBR materials (6 materials total):
  `AshlarStone`, `OchreRosePlaster`, `AgedTimber`, `ClayTileRoof`, `WarmGlass`, `IronShutter`.
- One mesh, no node transforms, smooth shading + 46 deg EDGE_SPLIT, outward winding
  (0 inverted shells), linear `COLOR_0 >= 0.27`, zero `COLOR_1`, opaque matte PBR.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_oldtown_terrace_b.py"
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

ASSET_ID = "pp_oldtown_terrace_b"

# Strict spatial envelope (Blender Z-up; front is -Y -> glTF +Z)
HALF_W = 3.20          # X in [-3.20, +3.20] — hard party-wall ceiling
HALF_D = 4.00          # Main wall body Y in [-4.00, +4.00]
MAX_PROJ_D = 4.30      # Max front/rear projection Y in [-4.30, +4.30]
FOOT_Z0 = -1.60        # Buried granite plinth & sub-stairs bottom
TARGET_H = 10.60       # Chimney crown height above Z = 0.0

SHARED_TEXTURES = {
    "stone": "mat_alpine_stone.png",
    "plaster": "mat_alpine_plaster.png",
    "wood": "mat_alpine_wood.png",
    "roof": "mat_alpine_roof_tile.png",
}

MAT_STONE = 0
MAT_PLASTER = 1
MAT_WOOD = 2
MAT_ROOF = 3
MAT_GLASS = 4
MAT_IRON_SHUTTER = 5

# Flat-colour materials (sRGB hex):
# - WarmGlass: warm sunlit golden interior glass matching pp_town_hall / pp_house_1..2
# - IronShutter: slate-blue base (#5E89AA) so high COLOR_0 -> slate-blue shutters (#547FA0)
#   and low COLOR_0 (>= 0.30 linear) -> dark forged blue-iron (#324A61) for Juliette balcony.
SOLID_HEX: dict[str, int] = {
    "WarmGlass": 0xF2D282,
    "IronShutter": 0x5E89AA,
}

MATERIAL_DEFS: list[tuple[str, str | None]] = [
    ("AshlarStone", "stone"),
    ("OchreRosePlaster", "plaster"),
    ("AgedTimber", "wood"),
    ("ClayTileRoof", "roof"),
    ("WarmGlass", None),
    ("IronShutter", None),
]


# ---------------------------------------------------------------------------
# Colour & linear-safe vertex colour helpers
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


def lin_to_srgb(c: float) -> float:
    c = clamp01(c)
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * (c ** (1.0 / 2.4)) - 0.055


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(
    v: float, r_mul: float = 1.0, g_mul: float = 1.0, b_mul: float = 1.0
) -> tuple[float, float, float, float]:
    """Safe sRGB vertex colour kept >= 0.62 sRGB (linear >= 0.34 >= 0.27)."""
    v = max(0.64, min(1.0, v))
    return (
        max(0.62, clamp01(v * r_mul)),
        max(0.62, clamp01(v * g_mul)),
        max(0.62, clamp01(v * b_mul)),
        1.0,
    )


def compute_tex_tint(
    tex_avg_lin: tuple[float, float, float],
    target_hex: int,
    scale: float = 1.0,
    min_lin: float = 0.30,
) -> tuple[float, float, float, float]:
    """Compute sRGB vertex colour so linear (tex_avg * COLOR_0) hits `target_hex`
    while keeping every linear channel strictly >= `min_lin` (>= 0.27)."""
    sr, sg, sb = hex_srgb(target_hex)
    out = []
    for ch, avg_l in zip((sr, sg, sb), tex_avg_lin):
        t_lin = srgb_to_lin(clamp01(ch * scale))
        v_lin = max(min_lin, clamp01(t_lin / max(avg_l, 1e-4)))
        out.append(lin_to_srgb(v_lin))
    return (out[0], out[1], out[2], 1.0)


def measure_image_avg_lin(img: bpy.types.Image) -> tuple[float, float, float]:
    arr = np.array(img.pixels[:], dtype=np.float32).reshape(-1, 4)[:, :3]
    # Blender stores image pixels in sRGB for sRGB images; convert to linear mean
    lin = np.where(arr <= 0.04045, arr / 12.92, np.power((arr + 0.055) / 1.055, 2.4))
    mean = lin.mean(axis=0)
    return (float(mean[0]), float(mean[1]), float(mean[2]))


def load_shared_textures() -> dict[str, str]:
    out: dict[str, str] = {}
    for k, fname in SHARED_TEXTURES.items():
        p = os.path.join(TEX_DIR, fname)
        if not os.path.isfile(p):
            raise FileNotFoundError(f"Missing shared texture: {p}")
        out[k] = p
    return out


def make_materials(
    tex_paths: dict[str, str],
) -> tuple[list[bpy.types.Material], dict[str, tuple[float, float, float]]]:
    mats: list[bpy.types.Material] = []
    avg_lin: dict[str, tuple[float, float, float]] = {}
    img_cache: dict[str, bpy.types.Image] = {}

    for name, tex_key in MATERIAL_DEFS:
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

        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

        if tex_key is not None:
            tex_n = nt.nodes.new("ShaderNodeTexImage")
            p = tex_paths[tex_key]
            if p not in img_cache:
                img = bpy.data.images.load(p, check_existing=True)
                img.colorspace_settings.name = "sRGB"
                img_cache[p] = img
                avg_lin[tex_key] = measure_image_avg_lin(img)
            tex_n.image = img_cache[p]
            nt.links.new(tex_n.outputs["Color"], mix.inputs["A"])
        else:
            rgb = nt.nodes.new("ShaderNodeRGB")
            rgb.outputs["Color"].default_value = hex_lin_rgba(SOLID_HEX[name])
            nt.links.new(rgb.outputs["Color"], mix.inputs["A"])

        mats.append(mat)
    return mats, avg_lin


# ---------------------------------------------------------------------------
# Strictly outward-wound closed manifold BMesh helpers
# ---------------------------------------------------------------------------


def _auto_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_STONE:
        if az >= ax and az >= ay:
            return (p.x / 2.4, p.y / 2.4)
        return ((p.x if ay >= ax else p.y) / 2.4, p.z / 1.8)
    if mat_idx == MAT_WOOD:
        if az >= ax and az >= ay:
            return (p.x / 1.2, p.y / 1.2)
        return ((p.x if ay >= ax else p.y) / 1.2, p.z / 1.8)
    if mat_idx == MAT_ROOF:
        if az >= ax and az >= ay:
            return (p.x / 2.0, p.y / 2.0)
        return ((p.x if ay >= ax else p.y) / 2.0, p.z / 2.0)
    # Plaster & flat materials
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
) -> None:
    """Closed manifold tapered rectangular frustum."""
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
        yi, zi = ring_yz[i]
        yj, zj = ring_yz[j]
        my, mz = 0.5 * (yi + yj), 0.5 * (zi + zj)
        dy, dz_e = yj - yi, zj - zi
        out_n = Vector((0.0, dz_e, -dy))
        if out_n.dot(Vector((0.0, my - cy, mz - cz))) < 0.0:
            out_n = -out_n
        exp_uvs = None
        if slope_uv:
            edge_len = math.hypot(dy, dz_e)
            # Tile courses run horizontally along X (U) and step along true slope distance (V)
            # Orient V so higher Z is higher V
            if zj >= zi:
                v_i, v_j = 0.0, edge_len / 2.2
            else:
                v_i, v_j = edge_len / 2.2, 0.0
            u0, u1 = x0 / 2.2, x1 / 2.2
            exp_uvs = [(u0, v_i), (u0, v_j), (u1, v_j), (u1, v_i)]
        add_face(
            bm,
            uv,
            col,
            [v0[i], v0[j], v1[j], v1[i]],
            out_n,
            mat_idx,
            [c_ring[i], c_ring[j], c_ring[j], c_ring[i]],
            explicit_uvs=exp_uvs,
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
        xi, zi = ring_xz[i]
        xj, zj = ring_xz[j]
        mx, mz = 0.5 * (xi + xj), 0.5 * (zi + zj)
        dx, dz_e = xj - xi, zj - zi
        out_n = Vector((dz_e, 0.0, -dx))
        if out_n.dot(Vector((mx - cx, 0.0, mz - cz))) < 0.0:
            out_n = -out_n
        exp_uvs = None
        if slope_uv:
            edge_len = math.hypot(dx, dz_e)
            if zj >= zi:
                v_i, v_j = 0.0, edge_len / 1.9
            else:
                v_i, v_j = edge_len / 1.9, 0.0
            u0, u1 = y0 / 1.9, y1 / 1.9
            exp_uvs = [(u0, v_i), (u0, v_j), (u1, v_j), (u1, v_i)]
        add_face(
            bm,
            uv,
            col,
            [v0[i], v0[j], v1[j], v1[i]],
            out_n,
            mat_idx,
            [c_ring[i], c_ring[j], c_ring[j], c_ring[i]],
            explicit_uvs=exp_uvs,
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
        p0 - u - v,
        p0 + u - v,
        p0 + u + v,
        p0 - u + v,
        p1 - u - v,
        p1 + u - v,
        p1 + u + v,
        p1 - u + v,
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


def add_prism_cylinder_z(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    r0: float,
    r1: float,
    segs: int,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
) -> None:
    """Closed manifold vertical tapered cylinder (used for clay chimney pots)."""
    v_bot = [
        bm.verts.new(
            Vector((cx + r0 * math.cos(2 * math.pi * i / segs), cy + r0 * math.sin(2 * math.pi * i / segs), z0))
        )
        for i in range(segs)
    ]
    v_top = [
        bm.verts.new(
            Vector((cx + r1 * math.cos(2 * math.pi * i / segs), cy + r1 * math.sin(2 * math.pi * i / segs), z1))
        )
        for i in range(segs)
    ]
    add_face(bm, uv, col, list(reversed(v_bot)), Vector((0, 0, -1)), mat_idx, [c_bot] * segs)
    add_face(bm, uv, col, v_top, Vector((0, 0, 1)), mat_idx, [c_top] * segs)
    for i in range(segs):
        j = (i + 1) % segs
        ang = 2 * math.pi * (i + 0.5) / segs
        out_n = Vector((math.cos(ang), math.sin(ang), 0.0))
        add_face(
            bm,
            uv,
            col,
            [v_bot[i], v_bot[j], v_top[j], v_top[i]],
            out_n,
            mat_idx,
            [c_bot, c_bot, c_top, c_top],
        )


# ---------------------------------------------------------------------------
# Architectural component helpers
# ---------------------------------------------------------------------------


class Palette:
    """Precomputed linear-safe sRGB vertex colours for all 6 materials."""

    def __init__(self, avg_lin: dict[str, tuple[float, float, float]]) -> None:
        pl = avg_lin["plaster"]
        rf = avg_lin["roof"]

        # Main plaster: sunlit ochre (#D9B075)
        self.ochre_lo = compute_tex_tint(pl, 0xD9B075, 0.90)
        self.ochre_hi = compute_tex_tint(pl, 0xD9B075, 1.03)
        self.ochre_shade = compute_tex_tint(pl, 0xD9B075, 0.84)

        # Accent plaster: faded rose clay (#CB9584, harmonious with #CFA18E)
        self.rose_lo = compute_tex_tint(pl, 0xCB9584, 0.90)
        self.rose_hi = compute_tex_tint(pl, 0xCB9584, 1.03)
        self.rose_shade = compute_tex_tint(pl, 0xCB9584, 0.84)

        # Flowerbox foliage & blooms tinted on neutral plaster (stays >= 0.30 linear)
        self.leaf_lo = compute_tex_tint(pl, 0x5C7E4C, 0.92, min_lin=0.30)
        self.leaf_hi = compute_tex_tint(pl, 0x749960, 1.02, min_lin=0.30)
        self.bloom_lo = compute_tex_tint(pl, 0xCE6458, 0.92, min_lin=0.30)
        self.bloom_hi = compute_tex_tint(pl, 0xE27968, 1.04, min_lin=0.30)

        # Ashlar stone
        self.st_deep = ao_col(0.70, 0.95, 0.98, 1.02)
        self.st_lo = ao_col(0.84, 0.98, 0.99, 1.01)
        self.st_hi = ao_col(0.99, 1.00, 1.00, 1.00)

        # Aged oak timber
        self.wd_lo = ao_col(0.78, 0.98, 0.92, 0.84)
        self.wd_hi = ao_col(0.95, 1.00, 0.95, 0.88)

        # Aged clay-tile roof (softly aged towards #A4543C without darkening below floor)
        self.rf_lo = compute_tex_tint(rf, 0x9C4E38, 0.94, min_lin=0.45)
        self.rf_hi = compute_tex_tint(rf, 0xB46046, 1.02, min_lin=0.50)

        # Warm golden window glass
        self.gl_lo = ao_col(0.86, 0.98, 0.96, 0.92)
        self.gl_hi = ao_col(1.00, 1.00, 1.00, 1.00)

        # IronShutter material (#5E89AA base):
        # - High COLOR_0 -> slate-blue shutters (#547FA0)
        # - Low COLOR_0 (linear >= 0.30 -> sRGB >= 0.58) -> dark forged blue-iron (#334B62)
        self.shutter_lo = ao_col(0.84, 0.96, 0.98, 1.00)
        self.shutter_hi = ao_col(0.97, 0.98, 0.99, 1.00)
        self.iron_lo = (0.585, 0.595, 0.615, 1.0)   # linear ~0.30..0.34 >= 0.27
        self.iron_hi = (0.645, 0.655, 0.675, 1.0)   # linear ~0.37..0.41


def add_flowerbox(
    bm: bmesh.types.BMesh,
    uv,
    col,
    pal: Palette,
    cx: float,
    y_wall: float,
    z_top: float,
    width: float,
    depth: float = 0.24,
) -> None:
    """Compact timber flower trough facing -Y with sculpted sage foliage & rose blooms."""
    hw = width * 0.5
    y0 = y_wall - depth
    y1 = y_wall - 0.01
    # Tapered timber planter box
    add_frustum(
        bm, uv, col,
        cx - hw + 0.03, cx + hw - 0.03, y0 + 0.03, y1, z_top - 0.20,
        cx - hw, cx + hw, y0, y1, z_top,
        MAT_WOOD, pal.wd_lo, pal.wd_hi,
    )
    # Continuous sculpted foliage cushion
    add_frustum(
        bm, uv, col,
        cx - hw + 0.03, cx + hw - 0.03, y0 + 0.01, y1 - 0.01, z_top - 0.02,
        cx - hw + 0.06, cx + hw - 0.06, y0 - 0.03, y1 - 0.03, z_top + 0.14,
        MAT_PLASTER, pal.leaf_lo, pal.leaf_hi,
    )
    # Coral-rose blossom tufts
    n_tufts = max(2, min(4, int(round(width / 0.34))))
    for k in range(n_tufts):
        t = 0.5 if n_tufts == 1 else k / (n_tufts - 1)
        bx = cx - (hw - 0.15) + t * (2.0 * (hw - 0.15))
        bh = 0.12 + 0.035 * (k % 2)
        add_frustum(
            bm, uv, col,
            bx - 0.11, bx + 0.11, y0 - 0.01, y0 + 0.16, z_top + 0.07,
            bx - 0.08, bx + 0.08, y0 - 0.03, y0 + 0.14, z_top + 0.10 + bh,
            MAT_PLASTER, pal.bloom_lo, pal.bloom_hi,
        )


def add_window_y(
    bm: bmesh.types.BMesh,
    uv,
    col,
    pal: Palette,
    cx: float,
    y_wall: float,
    cz: float,
    width: float,
    height: float,
    face_sign: float,
    with_shutters: bool = True,
    shutter_w: float = 0.38,
    with_flowerbox: bool = False,
    stone_trim: bool = True,
    pediment: bool = False,
    mullions_h: int = 1,
) -> None:
    """Recessed townhouse casement window on a +-Y wall (front is face_sign = -1.0)."""
    hw = width * 0.5
    hh = height * 0.5

    def pbox(u0: float, u1: float, d0: float, d1: float, v0: float, v1: float, mat: int, cb, ct):
        ya = y_wall + face_sign * d0
        yb = y_wall + face_sign * d1
        add_box(bm, uv, col, cx + u0, cx + u1, min(ya, yb), max(ya, yb), cz + v0, cz + v1, mat, cb, ct)

    # Warm lit glass pane
    pbox(-hw, hw, -0.02, 0.035, -hh, hh, MAT_GLASS, pal.gl_lo, pal.gl_hi)

    # Oak outer sash & mullions
    ft = 0.085
    pbox(-hw - ft, -hw + 0.015, -0.02, 0.085, -hh, hh, MAT_WOOD, pal.wd_lo, pal.wd_hi)
    pbox(hw - 0.015, hw + ft, -0.02, 0.085, -hh, hh, MAT_WOOD, pal.wd_lo, pal.wd_hi)
    pbox(-hw - ft, hw + ft, -0.02, 0.085, hh - 0.015, hh + ft, MAT_WOOD, pal.wd_lo, pal.wd_hi)
    pbox(-hw - ft, hw + ft, -0.02, 0.085, -hh - ft, -hh + 0.015, MAT_WOOD, pal.wd_lo, pal.wd_hi)

    # Vertical centre mullion + horizontal glazing bars
    pbox(-0.034, 0.034, 0.02, 0.072, -hh, hh, MAT_WOOD, pal.wd_lo, pal.wd_hi)
    for j in range(1, mullions_h + 1):
        vz = -hh + height * (j / (mullions_h + 1))
        pbox(-hw, hw, 0.02, 0.072, vz - 0.028, vz + 0.028, MAT_WOOD, pal.wd_lo, pal.wd_hi)

    # Dressed stone sill & lintel
    if stone_trim:
        pbox(-hw - ft - 0.06, hw + ft + 0.06, -0.02, 0.16, -hh - ft - 0.10, -hh - ft + 0.02, MAT_STONE, pal.st_lo, pal.st_hi)
        pbox(-hw - ft - 0.05, hw + ft + 0.05, -0.02, 0.12, hh + ft - 0.01, hh + ft + 0.12, MAT_STONE, pal.st_lo, pal.st_hi)
        if pediment:
            pbox(-hw - ft - 0.11, hw + ft + 0.11, -0.02, 0.19, hh + ft + 0.11, hh + ft + 0.22, MAT_STONE, pal.st_lo, pal.st_hi)

    # Slate-blue shutters with proud louver rail
    if with_shutters:
        for s in (-1.0, 1.0):
            u0 = hw + ft + 0.01 if s > 0 else -(hw + ft + 0.01 + shutter_w)
            u1 = u0 + shutter_w
            pbox(u0, u1, 0.00, 0.085, -hh - ft + 0.02, hh + ft - 0.02, MAT_IRON_SHUTTER, pal.shutter_lo, pal.shutter_hi)
            # Subtle proud mid rail & frame stile relief
            pbox(u0 + 0.04, u1 - 0.04, 0.075, 0.105, -0.04, 0.04, MAT_IRON_SHUTTER, pal.shutter_lo, pal.shutter_hi)

    # Flower box (only on -Y front windows)
    if with_flowerbox and face_sign < 0.0:
        add_flowerbox(bm, uv, col, pal, cx, y_wall - 0.02, cz - hh - ft - 0.06, width + 0.10, depth=0.24)


def add_fanlight_doorway(
    bm: bmesh.types.BMesh,
    uv,
    col,
    pal: Palette,
    cx: float,
    y_wall: float,
    z_floor: float,
) -> None:
    """Arched stone fanlight doorway on front facade (Blender -Y) with radial voussoirs,
    projecting keystone, spoked warm-glass fanlight transom, panelled oak door, and
    compact threshold stoop + parallel buried sub-stairs strictly within Y >= -4.29."""
    half_open = 0.50
    z_spring = z_floor + 1.82   # 2.16 m
    arch_r = half_open          # 0.50 m -> crown at 2.66 m
    jamb_w = 0.16

    # Moulded stone jambs + plinth bases + impost capitals
    for s in (-1.0, 1.0):
        jx0 = cx + s * half_open if s > 0 else cx - half_open - jamb_w
        jx1 = jx0 + jamb_w
        add_box(bm, uv, col, jx0, jx1, y_wall - 0.10, y_wall + 0.02, z_floor, z_spring, MAT_STONE, pal.st_lo, pal.st_hi)
        add_box(bm, uv, col, jx0 - 0.03, jx1 + 0.03, y_wall - 0.13, y_wall + 0.02, z_floor, z_floor + 0.24, MAT_STONE, pal.st_lo, pal.st_hi)
        add_box(bm, uv, col, jx0 - 0.03, jx1 + 0.03, y_wall - 0.13, y_wall + 0.02, z_spring - 0.10, z_spring + 0.03, MAT_STONE, pal.st_lo, pal.st_hi)

    # Semicircular stone arch ring with alternating dressed voussoirs (8 segments)
    segs = 8
    for i in range(segs):
        th0 = math.pi * i / segs
        th1 = math.pi * (i + 1) / segs
        rim = 0.20 if (i % 2 == 0) else 0.16
        proj = 0.12 if (i % 2 == 0) else 0.095
        c_v_lo = pal.st_lo if (i % 2 == 1) else ao_col(0.89, 0.99, 1.00, 1.00)
        c_v_hi = pal.st_hi
        ring_xz = [
            (cx + math.cos(th0) * half_open, z_spring + math.sin(th0) * arch_r),
            (cx + math.cos(th0) * (half_open + rim), z_spring + math.sin(th0) * (arch_r + rim)),
            (cx + math.cos(th1) * (half_open + rim), z_spring + math.sin(th1) * (arch_r + rim)),
            (cx + math.cos(th1) * half_open, z_spring + math.sin(th1) * arch_r),
        ]
        add_extruded_poly_y(bm, uv, col, ring_xz, y_wall - proj, y_wall + 0.02, MAT_STONE, c_v_lo, c_v_hi)

    # Proud chamfered keystone at arch crown
    add_frustum(
        bm, uv, col,
        cx - 0.11, cx + 0.11, y_wall - 0.16, y_wall + 0.02, z_spring + arch_r - 0.04,
        cx - 0.17, cx + 0.17, y_wall - 0.19, y_wall + 0.02, z_spring + arch_r + 0.25,
        MAT_STONE, pal.st_lo, pal.st_hi,
    )

    # Semicircular warm-lit fanlight glass transom
    fan_ring = [(cx + math.cos(math.pi * i / segs) * (half_open + 0.01), z_spring + math.sin(math.pi * i / segs) * (arch_r + 0.01)) for i in range(segs + 1)]
    add_extruded_poly_y(bm, uv, col, fan_ring, y_wall - 0.045, y_wall + 0.01, MAT_GLASS, pal.gl_lo, pal.gl_hi)

    # Fanlight radial oak spokes + half-ring hub + transom bar
    add_box(bm, uv, col, cx - half_open - 0.01, cx + half_open + 0.01, y_wall - 0.09, y_wall + 0.01, z_spring - 0.08, z_spring + 0.02, MAT_WOOD, pal.wd_lo, pal.wd_hi)
    hub_r = 0.14
    hub_ring = [(cx + math.cos(math.pi * i / 6) * hub_r, z_spring + math.sin(math.pi * i / 6) * hub_r) for i in range(7)]
    add_extruded_poly_y(bm, uv, col, hub_ring, y_wall - 0.08, y_wall - 0.02, MAT_WOOD, pal.wd_lo, pal.wd_hi)
    for deg in (30.0, 60.0, 90.0, 120.0, 150.0):
        rad = math.radians(deg)
        p0 = Vector((cx + math.cos(rad) * 0.10, y_wall - 0.06, z_spring + math.sin(rad) * 0.10))
        p1 = Vector((cx + math.cos(rad) * (half_open + 0.01), y_wall - 0.06, z_spring + math.sin(rad) * (arch_r + 0.01)))
        add_oriented_beam(bm, uv, col, p0, p1, 0.022, 0.022, MAT_WOOD, pal.wd_lo, pal.wd_hi)

    # Recessed oak plank door with carved raised panels & forged-iron handle
    add_box(bm, uv, col, cx - half_open, cx + half_open, y_wall - 0.055, y_wall + 0.01, z_floor, z_spring - 0.07, MAT_WOOD, pal.wd_lo, pal.wd_hi)
    # Two raised timber door panels (upper + lower)
    add_box(bm, uv, col, cx - 0.36, cx + 0.36, y_wall - 0.08, y_wall - 0.04, z_floor + 0.18, z_floor + 0.84, MAT_WOOD, ao_col(0.84, 0.98, 0.92, 0.84), pal.wd_hi)
    add_box(bm, uv, col, cx - 0.36, cx + 0.36, y_wall - 0.08, y_wall - 0.04, z_floor + 1.00, z_floor + 1.62, MAT_WOOD, ao_col(0.84, 0.98, 0.92, 0.84), pal.wd_hi)
    # Forged-iron handle plate + pull
    add_box(bm, uv, col, cx + 0.34, cx + 0.43, y_wall - 0.115, y_wall - 0.05, z_floor + 0.86, z_floor + 1.12, MAT_IRON_SHUTTER, pal.iron_lo, pal.iron_hi)

    # Compact two-step granite entrance stoop (strictly Y >= -4.29) + parallel buried sub-stairs
    # down to FOOT_Z0 (-1.60) so downhill slopes expose real descending stone steps!
    add_box(bm, uv, col, cx - 0.72, cx + 0.72, y_wall - 0.18, y_wall + 0.02, 0.17, z_floor, MAT_STONE, pal.st_lo, pal.st_hi)
    add_box(bm, uv, col, cx - 0.78, cx + 0.78, y_wall - 0.29, y_wall + 0.02, 0.00, 0.17, MAT_STONE, pal.st_lo, pal.st_hi)
    # Solid buried stoop foundation + parallel sub-stair run stepping down along +X from Z=0.0 to -1.60
    add_box(bm, uv, col, cx - 0.78, cx + 0.78, y_wall - 0.29, y_wall + 0.02, FOOT_Z0, 0.00, MAT_STONE, pal.st_deep, pal.st_lo)
    n_sub = 7
    for si in range(n_sub):
        sx0 = cx + 0.76 + si * 0.28
        sx1 = sx0 + 0.30
        sz1 = -0.18 - si * 0.20
        if sz1 > FOOT_Z0 + 0.04:
            add_box(bm, uv, col, sx0, sx1, y_wall - 0.29, y_wall + 0.02, FOOT_Z0, sz1, MAT_STONE, pal.st_deep, pal.st_lo)

    # Forged-iron wall lantern beside doorway (X = cx + 0.90)
    lx = cx + 0.90
    add_box(bm, uv, col, lx - 0.05, lx + 0.05, y_wall - 0.04, y_wall + 0.01, 2.08, 2.38, MAT_IRON_SHUTTER, pal.iron_lo, pal.iron_hi)
    add_box(bm, uv, col, lx - 0.03, lx + 0.03, y_wall - 0.26, y_wall - 0.03, 2.30, 2.36, MAT_IRON_SHUTTER, pal.iron_lo, pal.iron_hi)
    add_frustum(
        bm, uv, col,
        lx - 0.08, lx + 0.08, y_wall - 0.27, y_wall - 0.11, 2.00,
        lx - 0.11, lx + 0.11, y_wall - 0.29, y_wall - 0.09, 2.24,
        MAT_GLASS, pal.gl_lo, pal.gl_hi,
    )
    add_frustum(
        bm, uv, col,
        lx - 0.13, lx + 0.13, y_wall - 0.30, y_wall - 0.08, 2.24,
        lx - 0.03, lx + 0.03, y_wall - 0.22, y_wall - 0.16, 2.36,
        MAT_IRON_SHUTTER, pal.iron_lo, pal.iron_hi,
    )


def add_juliette_balcony(
    bm: bmesh.types.BMesh,
    uv,
    col,
    pal: Palette,
    cx: float,
    y_wall: float,
    z_deck: float,
) -> None:
    """Second-floor wrought-iron Juliette balcony over stone corbels, strictly Y >= -4.29."""
    hw = 0.92
    y_front = y_wall - 0.29   # -4.29 (strictly within -4.30!)
    z_rail = z_deck + 0.98

    # Moulded stone deck slab
    add_frustum(
        bm, uv, col,
        cx - hw + 0.03, cx + hw - 0.03, y_front + 0.02, y_wall + 0.02, z_deck - 0.14,
        cx - hw, cx + hw, y_front, y_wall + 0.02, z_deck,
        MAT_STONE, pal.st_lo, pal.st_hi,
    )
    # 3 carved stone corbel brackets under balcony slab
    for bx in (cx - 0.72, cx, cx + 0.72):
        add_frustum(
            bm, uv, col,
            bx - 0.08, bx + 0.08, y_wall - 0.10, y_wall + 0.02, z_deck - 0.44,
            bx - 0.10, bx + 0.10, y_front + 0.03, y_wall + 0.02, z_deck - 0.14,
            MAT_STONE, pal.st_lo, pal.st_hi,
        )

    # Wrought-iron railing (chunky 3.2-4.5 cm bars so zero 800p shimmer!)
    y_bar0 = y_front + 0.02
    y_bar1 = y_front + 0.065
    # Top handrail, decorative upper frieze bar, bottom shoe rail
    add_box(bm, uv, col, cx - hw, cx + hw, y_bar0 - 0.01, y_bar1 + 0.01, z_rail - 0.055, z_rail, MAT_IRON_SHUTTER, pal.iron_lo, pal.iron_hi)
    add_box(bm, uv, col, cx - hw, cx + hw, y_bar0, y_bar1, z_rail - 0.24, z_rail - 0.20, MAT_IRON_SHUTTER, pal.iron_lo, pal.iron_hi)
    add_box(bm, uv, col, cx - hw, cx + hw, y_bar0, y_bar1, z_deck + 0.06, z_deck + 0.10, MAT_IRON_SHUTTER, pal.iron_lo, pal.iron_hi)

    # Side return rails back to facade wall
    for s in (-1.0, 1.0):
        px = cx + s * (hw - 0.03)
        # Corner newel post + finial cap
        add_box(bm, uv, col, px - 0.032, px + 0.032, y_bar0 - 0.01, y_bar1 + 0.01, z_deck, z_rail + 0.07, MAT_IRON_SHUTTER, pal.iron_lo, pal.iron_hi)
        add_box(bm, uv, col, px - 0.024, px + 0.024, y_bar1, y_wall + 0.01, z_rail - 0.055, z_rail, MAT_IRON_SHUTTER, pal.iron_lo, pal.iron_hi)
        add_box(bm, uv, col, px - 0.022, px + 0.022, y_bar1, y_wall + 0.01, z_deck + 0.06, z_deck + 0.10, MAT_IRON_SHUTTER, pal.iron_lo, pal.iron_hi)
        # Side return mid picket
        add_box(bm, uv, col, px - 0.018, px + 0.018, y_wall - 0.17, y_wall - 0.13, z_deck + 0.08, z_rail - 0.04, MAT_IRON_SHUTTER, pal.iron_lo, pal.iron_hi)

    # 9 vertical front forged-iron pickets
    n_pickets = 9
    for k in range(n_pickets):
        px = cx - 0.72 + k * (1.44 / (n_pickets - 1))
        add_box(bm, uv, col, px - 0.017, px + 0.017, y_bar0 + 0.005, y_bar1 - 0.005, z_deck + 0.08, z_rail - 0.04, MAT_IRON_SHUTTER, pal.iron_lo, pal.iron_hi)

    # 3 forged-iron decorative diamond/scroll medallions along upper frieze band
    ym = 0.5 * (y_bar0 + y_bar1)
    zm = z_rail - 0.13
    for mx in (cx - 0.54, cx, cx + 0.54):
        pts = [
            Vector((mx, ym, zm + 0.09)),
            Vector((mx + 0.11, ym, zm)),
            Vector((mx, ym, zm - 0.09)),
            Vector((mx - 0.11, ym, zm)),
        ]
        for i in range(4):
            add_oriented_beam(bm, uv, col, pts[i], pts[(i + 1) % 4], 0.016, 0.016, MAT_IRON_SHUTTER, pal.iron_lo, pal.iron_hi)

    # Centre diamond scroll emblem in lower picket panel
    z_lo_mid = 0.5 * (z_deck + 0.10 + z_rail - 0.24)
    c_pts = [
        Vector((cx, ym, z_lo_mid + 0.22)),
        Vector((cx + 0.22, ym, z_lo_mid)),
        Vector((cx, ym, z_lo_mid - 0.22)),
        Vector((cx - 0.22, ym, z_lo_mid)),
    ]
    for i in range(4):
        add_oriented_beam(bm, uv, col, c_pts[i], c_pts[(i + 1) % 4], 0.018, 0.018, MAT_IRON_SHUTTER, pal.iron_lo, pal.iron_hi)


def add_carved_eave_bracket(
    bm: bmesh.types.BMesh,
    uv,
    col,
    pal: Palette,
    cx: float,
    y_wall: float,
    y_tip: float,
    z_bot: float,
    z_top: float,
) -> None:
    """Two-step carved oak eave corbel bracket along a +-Y wall."""
    z_mid = z_bot + (z_top - z_bot) * 0.48
    y_mid = y_wall + (y_tip - y_wall) * 0.58
    y_heel = y_wall + (y_tip - y_wall) * 0.22
    add_box(bm, uv, col, cx - 0.075, cx + 0.075, min(y_wall, y_tip), max(y_wall, y_tip), z_mid, z_top, MAT_WOOD, pal.wd_lo, pal.wd_hi)
    add_frustum(
        bm, uv, col,
        cx - 0.06, cx + 0.06, min(y_wall, y_heel), max(y_wall, y_heel), z_bot,
        cx - 0.075, cx + 0.075, min(y_wall, y_mid), max(y_wall, y_mid), z_mid,
        MAT_WOOD, pal.wd_lo, pal.wd_hi,
    )


def add_pitched_dormer(
    bm: bmesh.types.BMesh,
    uv,
    col,
    pal: Palette,
    dx: float,
    y_front: float,
    y_back: float,
    z_sill: float,
    z_eave: float,
    z_peak: float,
) -> None:
    """Steeply pitched alpine roof dormer with faded-rose stucco gable, oak framing,
    warm paned casement, compact slate-blue shutters, and aged clay-tile roof hood."""
    hw = 0.62
    # Main dormer cheek & front box (faded rose accent stucco!)
    add_box(bm, uv, col, dx - hw, dx + hw, y_front, y_back, z_sill, z_eave, MAT_PLASTER, pal.rose_lo, pal.rose_hi)
    # Triangular dormer gable peak
    gable_xz = [(dx - hw, z_eave - 0.02), (dx + hw, z_eave - 0.02), (dx, z_peak - 0.08)]
    add_extruded_poly_y(bm, uv, col, gable_xz, y_front, y_back, MAT_PLASTER, pal.rose_hi, pal.rose_shade)

    # Chunky oak corner posts & tie beam on dormer front
    for s in (-1.0, 1.0):
        px = dx + s * hw
        add_box(bm, uv, col, px - 0.06, px + 0.06, y_front - 0.04, y_front + 0.06, z_sill, z_eave + 0.02, MAT_WOOD, pal.wd_lo, pal.wd_hi)
    add_box(bm, uv, col, dx - hw - 0.06, dx + hw + 0.06, y_front - 0.05, y_front + 0.06, z_eave - 0.08, z_eave + 0.03, MAT_WOOD, pal.wd_lo, pal.wd_hi)

    # Dormer window + miniature slate-blue shutters
    add_window_y(
        bm, uv, col, pal,
        cx=dx, y_wall=y_front, cz=0.5 * (z_sill + z_eave) + 0.02,
        width=0.68, height=0.86, face_sign=-1.0,
        with_shutters=True, shutter_w=0.22,
        with_flowerbox=False, stone_trim=False, mullions_h=1,
    )
    # Timber dormer sill ledge
    add_box(bm, uv, col, dx - 0.46, dx + 0.46, y_front - 0.14, y_front + 0.02, z_sill + 0.06, z_sill + 0.16, MAT_WOOD, pal.wd_lo, pal.wd_hi)

    # Steep pitched aged clay-tile dormer roof slopes (left & right)
    ov_x = 0.18
    ov_y = 0.24
    rt = 0.15
    y_r0 = y_front - ov_y
    y_r1 = y_back + 0.10
    ring_l = [
        (dx, z_peak + rt),
        (dx - hw - ov_x, z_eave + rt * 0.65),
        (dx - hw - ov_x, z_eave - 0.06),
        (dx, z_peak - 0.04),
    ]
    ring_r = [
        (dx + hw + ov_x, z_eave + rt * 0.65),
        (dx, z_peak + rt),
        (dx, z_peak - 0.04),
        (dx + hw + ov_x, z_eave - 0.06),
    ]
    add_extruded_poly_y(bm, uv, col, ring_l, y_r0, y_r1, MAT_ROOF, pal.rf_lo, pal.rf_hi, slope_uv=True)
    add_extruded_poly_y(bm, uv, col, ring_r, y_r0, y_r1, MAT_ROOF, pal.rf_lo, pal.rf_hi, slope_uv=True)
    # Dormer ridge cap tile
    add_box(bm, uv, col, dx - 0.09, dx + 0.09, y_r0 - 0.03, y_r1, z_peak + 0.05, z_peak + 0.22, MAT_ROOF, pal.rf_lo, pal.rf_hi)


# ---------------------------------------------------------------------------
# Main townhouse builder (`pp_oldtown_terrace_b`)
# ---------------------------------------------------------------------------


def build_terrace_b(
    mats: list[bpy.types.Material],
    avg_lin: dict[str, tuple[float, float, float]],
) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")
    pal = Palette(avg_lin)

    z_plinth = 0.76
    z_wt = 0.88
    z_gf_top = 3.18
    z_belt_top = 3.36
    z_frieze_bot = 5.66
    z_eave = 6.20
    z_ridge = 10.22

    # =========================================================================
    # 1. BURIED BATTERED GRANITE PLINTH (Z = -1.60 .. +0.88, X strictly +-3.20)
    # =========================================================================
    # Solid buried granite foundation core (Z = -1.60 .. 0.00)
    add_frustum(
        bm, uv, col,
        -HALF_W, HALF_W, -HALF_D - 0.18, HALF_D + 0.18, FOOT_Z0,
        -HALF_W, HALF_W, -HALF_D - 0.09, HALF_D + 0.09, 0.00,
        MAT_STONE, pal.st_deep, pal.st_lo,
    )
    # Main above-ground stone plinth core flush at Y = +-HALF_D (never cuts through doors)
    add_box(bm, uv, col, -HALF_W, HALF_W, -HALF_D, HALF_D, 0.00, z_wt, MAT_STONE, pal.st_lo, pal.st_hi)
    # Front (-Y) proud battered plinth & chamfered water-table, cleanly split around front doorway (-2.04..-0.76)
    for x0, x1 in ((-HALF_W, -2.02), (-0.78, HALF_W)):
        add_frustum(
            bm, uv, col,
            x0, x1, -HALF_D - 0.09, -HALF_D + 0.02, 0.00,
            x0, x1, -HALF_D - 0.04, -HALF_D + 0.02, z_plinth,
            MAT_STONE, pal.st_lo, pal.st_hi,
        )
        add_frustum(
            bm, uv, col,
            x0, x1, -HALF_D - 0.09, -HALF_D + 0.02, z_plinth,
            x0, x1, -HALF_D, -HALF_D + 0.02, z_wt,
            MAT_STONE, pal.st_lo, pal.st_hi,
        )
    # Rear (+Y) proud battered plinth & chamfered water-table, cleanly split around rear garden door (0.94..2.12)
    for x0, x1 in ((-HALF_W, 0.96), (2.10, HALF_W)):
        add_frustum(
            bm, uv, col,
            x0, x1, HALF_D - 0.02, HALF_D + 0.09, 0.00,
            x0, x1, HALF_D - 0.02, HALF_D + 0.04, z_plinth,
            MAT_STONE, pal.st_lo, pal.st_hi,
        )
        add_frustum(
            bm, uv, col,
            x0, x1, HALF_D - 0.02, HALF_D + 0.09, z_plinth,
            x0, x1, HALF_D - 0.02, HALF_D, z_wt,
            MAT_STONE, pal.st_lo, pal.st_hi,
        )

    # =========================================================================
    # 2. GROUND FLOOR (Z = 0.88 .. 3.18, Sunlit Ochre Stucco + Stone Belt)
    # =========================================================================
    add_box(bm, uv, col, -HALF_W, HALF_W, -HALF_D, HALF_D, z_wt, z_gf_top, MAT_PLASTER, pal.ochre_lo, pal.ochre_hi)

    # Ground-floor dressed granite corner quoins on front & rear (strictly flush at X = +-3.20)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            for qi in range(5):
                qz0 = z_wt + 0.04 + qi * 0.44
                qz1 = qz0 + 0.40
                qw = 0.42 if (qi % 2 == 0) else 0.28
                qx0 = sx * HALF_W - (qw if sx > 0 else 0.0)
                qx1 = qx0 + qw
                qy0 = sy * (HALF_D + 0.04) - (0.30 if sy > 0 else 0.0)
                qy1 = qy0 + 0.30
                add_box(bm, uv, col, qx0, qx1, qy0, qy1, qz0, qz1, MAT_STONE, pal.st_lo, pal.st_hi)

    # Stepped chamfered stone stringcourse belt between ground & second floor (X strictly +-3.20)
    add_frustum(
        bm, uv, col,
        -HALF_W, HALF_W, -HALF_D, HALF_D, z_gf_top - 0.02,
        -HALF_W, HALF_W, -HALF_D - 0.10, HALF_D + 0.10, z_gf_top + 0.06,
        MAT_STONE, pal.st_lo, pal.st_hi,
    )
    add_box(
        bm, uv, col,
        -HALF_W, HALF_W, -HALF_D - 0.10, HALF_D + 0.10, z_gf_top + 0.06, z_gf_top + 0.13,
        MAT_STONE, pal.st_lo, pal.st_hi,
    )
    add_frustum(
        bm, uv, col,
        -HALF_W, HALF_W, -HALF_D - 0.10, HALF_D + 0.10, z_gf_top + 0.13,
        -HALF_W, HALF_W, -HALF_D, HALF_D, z_belt_top,
        MAT_STONE, pal.st_lo, pal.st_hi,
    )

    # Front-left arched stone fanlight doorway + steps & buried parallel sub-stairs
    add_fanlight_doorway(bm, uv, col, pal, cx=-1.40, y_wall=-HALF_D, z_floor=0.34)

    # Front-right shuttered parlour window + faded-rose apron panel + flower box
    add_box(bm, uv, col, 0.80, 2.04, -HALF_D - 0.02, -HALF_D + 0.02, 0.96, 1.12, MAT_PLASTER, pal.rose_lo, pal.rose_hi)
    add_window_y(
        bm, uv, col, pal,
        cx=1.42, y_wall=-HALF_D, cz=1.92,
        width=1.18, height=1.38, face_sign=-1.0,
        with_shutters=True, shutter_w=0.40,
        with_flowerbox=True, stone_trim=True, mullions_h=1,
    )

    # =========================================================================
    # 3. SECOND FLOOR (Z = 3.36 .. 6.20, Sunlit Ochre + Faded Rose Accents)
    # =========================================================================
    add_box(bm, uv, col, -HALF_W, HALF_W, -HALF_D, HALF_D, z_belt_top, z_frieze_bot, MAT_PLASTER, pal.ochre_lo, pal.ochre_hi)
    # Faded-rose under-eave frieze band (wraps all 4 walls flush at X = +-3.20!)
    add_box(bm, uv, col, -HALF_W, HALF_W, -HALF_D - 0.015, HALF_D + 0.015, z_frieze_bot, z_eave, MAT_PLASTER, pal.rose_hi, pal.rose_shade)
    # Subtle stone moulding strip separating ochre wall from faded-rose frieze (front & rear)
    add_box(bm, uv, col, -HALF_W, HALF_W, -HALF_D - 0.05, HALF_D + 0.05, z_frieze_bot - 0.05, z_frieze_bot + 0.03, MAT_STONE, pal.st_lo, pal.st_hi)

    # Faded-rose architectural bay panel framing central Juliette balcony on front (-Y)
    add_box(bm, uv, col, -1.04, 1.04, -HALF_D - 0.022, -HALF_D + 0.02, z_belt_top, z_frieze_bot - 0.04, MAT_PLASTER, pal.rose_lo, pal.rose_hi)
    # Subtle faded-rose apron panels under flanking front windows
    for fx in (-2.14, 2.14):
        add_box(bm, uv, col, fx - 0.44, fx + 0.44, -HALF_D - 0.018, -HALF_D + 0.02, 3.52, 3.80, MAT_PLASTER, pal.rose_lo, pal.rose_hi)

    # Central tall French balcony doorway + wrought-iron Juliette balcony
    add_window_y(
        bm, uv, col, pal,
        cx=0.00, y_wall=-HALF_D - 0.02, cz=4.44,
        width=1.14, height=1.96, face_sign=-1.0,
        with_shutters=False,
        with_flowerbox=False, stone_trim=True, pediment=True, mullions_h=2,
    )
    add_juliette_balcony(bm, uv, col, pal, cx=0.00, y_wall=-HALF_D, z_deck=3.46)

    # Flanking second-floor shuttered windows with slate-blue shutters & flower boxes
    for fx in (-2.14, 2.14):
        add_window_y(
            bm, uv, col, pal,
            cx=fx, y_wall=-HALF_D, cz=4.62,
            width=0.84, height=1.38, face_sign=-1.0,
            with_shutters=True, shutter_w=0.36,
            with_flowerbox=True, stone_trim=True, mullions_h=1,
        )

    # =========================================================================
    # 4. REAR ELEVATION (Blender +Y -> glTF -Z): Simple Grounded Windows & Door
    # =========================================================================
    # Modest rear garden door (right) with clean stone surround & threshold step
    add_box(bm, uv, col, 0.94, 1.06, HALF_D - 0.02, HALF_D + 0.10, 0.24, 2.24, MAT_STONE, pal.st_lo, pal.st_hi)
    add_box(bm, uv, col, 2.00, 2.12, HALF_D - 0.02, HALF_D + 0.10, 0.24, 2.24, MAT_STONE, pal.st_lo, pal.st_hi)
    add_box(bm, uv, col, 0.92, 2.14, HALF_D - 0.02, HALF_D + 0.13, 2.22, 2.38, MAT_STONE, pal.st_lo, pal.st_hi)
    add_box(bm, uv, col, 1.05, 2.01, HALF_D - 0.01, HALF_D + 0.06, 0.24, 2.23, MAT_WOOD, pal.wd_lo, pal.wd_hi)
    add_box(bm, uv, col, 1.18, 1.88, HALF_D + 0.04, HALF_D + 0.08, 0.44, 1.98, MAT_WOOD, ao_col(0.84, 0.98, 0.92, 0.84), pal.wd_hi)
    add_box(bm, uv, col, 0.92, 2.14, HALF_D - 0.02, HALF_D + 0.24, FOOT_Z0, 0.24, MAT_STONE, pal.st_deep, pal.st_hi)
    # Ground-floor rear window (left)
    add_window_y(
        bm, uv, col, pal,
        cx=-1.46, y_wall=HALF_D, cz=1.92,
        width=1.02, height=1.24, face_sign=1.0,
        with_shutters=False, with_flowerbox=False, stone_trim=True, mullions_h=1,
    )
    # Second-floor rear simple twin windows
    for rx in (-1.52, 1.52):
        add_window_y(
            bm, uv, col, pal,
            cx=rx, y_wall=HALF_D, cz=4.62,
            width=0.98, height=1.32, face_sign=1.0,
            with_shutters=False, with_flowerbox=False, stone_trim=True, mullions_h=1,
        )

    # =========================================================================
    # 5. STEEP EAVES-PARALLEL AGED CLAY-TILE ROOF, TWIN DORMERS & CHIMNEY
    # =========================================================================
    # Closed sunlit-ochre plaster attic gable walls flush at X = +-3.20
    gable_yz = [(-HALF_D, z_eave - 0.04), (HALF_D, z_eave - 0.04), (0.0, z_ridge - 0.06)]
    add_extruded_poly_x(bm, uv, col, gable_yz, -HALF_W, HALF_W, MAT_PLASTER, pal.ochre_lo, pal.ochre_hi)

    # Timber eave fascia & soffit along front (-Y) and rear (+Y), flush at X = +-3.20
    y_eave_out = MAX_PROJ_D - 0.01  # 4.29 m (strictly <= 4.30!)
    add_box(bm, uv, col, -HALF_W, HALF_W, -y_eave_out, -HALF_D + 0.04, z_eave - 0.14, z_eave + 0.08, MAT_WOOD, pal.wd_lo, pal.wd_hi)
    add_box(bm, uv, col, -HALF_W, HALF_W, HALF_D - 0.04, y_eave_out, z_eave - 0.14, z_eave + 0.08, MAT_WOOD, pal.wd_lo, pal.wd_hi)

    # Carved two-step oak eave corbel brackets (7 front, 5 rear)
    for bx in (-2.76, -1.84, -0.92, 0.00, 0.92, 1.84, 2.76):
        add_carved_eave_bracket(bm, uv, col, pal, bx, -HALF_D, -y_eave_out + 0.04, z_eave - 0.42, z_eave - 0.14)
    for bx in (-2.56, -1.28, 0.00, 1.28, 2.56):
        add_carved_eave_bracket(bm, uv, col, pal, bx, HALF_D, y_eave_out - 0.04, z_eave - 0.42, z_eave - 0.14)

    # Main steep aged clay-tile roof slabs (X strictly -3.20 .. +3.20, Y strictly -4.30 .. +4.30)
    rt = 0.22
    ring_front = [
        (0.0, z_ridge + rt),
        (-MAX_PROJ_D, z_eave + rt * 0.78),
        (-MAX_PROJ_D, z_eave - 0.05),
        (0.0, z_ridge - 0.04),
    ]
    ring_rear = [
        (MAX_PROJ_D, z_eave + rt * 0.78),
        (0.0, z_ridge + rt),
        (0.0, z_ridge - 0.04),
        (MAX_PROJ_D, z_eave - 0.05),
    ]
    add_extruded_poly_x(bm, uv, col, ring_front, -HALF_W, HALF_W, MAT_ROOF, pal.rf_lo, pal.rf_hi, slope_uv=True)
    add_extruded_poly_x(bm, uv, col, ring_rear, -HALF_W, HALF_W, MAT_ROOF, pal.rf_lo, pal.rf_hi, slope_uv=True)

    # Chamfered clay-tile ridge cap (strictly X = +-3.20)
    add_frustum(
        bm, uv, col,
        -HALF_W, HALF_W, -0.17, 0.17, z_ridge + 0.06,
        -HALF_W, HALF_W, -0.09, 0.09, z_ridge + 0.30,
        MAT_ROOF, pal.rf_lo, pal.rf_hi,
    )

    # Twin pitched dormers on the front (-Y) roof slope
    for dx in (-1.52, 1.52):
        add_pitched_dormer(
            bm, uv, col, pal,
            dx=dx, y_front=-3.38, y_back=-1.28,
            z_sill=7.02, z_eave=8.36, z_peak=9.14,
        )

    # Tall corbelled dressed-granite chimney on rear-right slope reaching exact Z = 10.60 m
    ch_x, ch_y = 2.08, 1.52
    add_box(bm, uv, col, ch_x - 0.42, ch_x + 0.42, ch_y - 0.42, ch_y + 0.42, 7.60, 10.22, MAT_STONE, pal.st_lo, pal.st_hi)
    # Corbelled stone crown & chamfered drip cap
    add_frustum(
        bm, uv, col,
        ch_x - 0.43, ch_x + 0.43, ch_y - 0.43, ch_y + 0.43, 10.22,
        ch_x - 0.52, ch_x + 0.52, ch_y - 0.52, ch_y + 0.52, 10.36,
        MAT_STONE, pal.st_lo, pal.st_hi,
    )
    add_frustum(
        bm, uv, col,
        ch_x - 0.52, ch_x + 0.52, ch_y - 0.52, ch_y + 0.52, 10.36,
        ch_x - 0.42, ch_x + 0.42, ch_y - 0.42, ch_y + 0.42, 10.47,
        MAT_STONE, pal.st_lo, pal.st_hi,
    )
    # Twin clay chimney pots topping out at Z = 10.60 m
    for px in (ch_x - 0.17, ch_x + 0.17):
        add_prism_cylinder_z(
            bm, uv, col, px, ch_y, 10.45, TARGET_H, 0.105, 0.088, 8,
            MAT_ROOF, pal.rf_lo, pal.rf_hi,
        )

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
# glTF export, sanitization & programmatic verification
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

    # Deduplicate image URIs and force relative ../textures/<name>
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
            new_img = dict(img)
            new_img["uri"] = rel
            new_img["name"] = base
            new_img.pop("mimeType", None)
            new_img.pop("bufferView", None)
            new_images.append(new_img)
        remap[i] = uri_to_idx[rel]
    if images:
        data["images"] = new_images
        for tex in data.get("textures", []):
            if "source" in tex and tex["source"] in remap:
                tex["source"] = remap[tex["source"]]

    # Force opaque matte PBR + specularFactor = 0.0 + exact flat baseColorFactor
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
        if mname in SOLID_HEX:
            pbr["baseColorFactor"] = list(hex_lin_rgba(SOLID_HEX[mname]))
        else:
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        ext = m.setdefault("extensions", {})
        ext["KHR_materials_specular"] = {"specularFactor": 0.0}

    # Drop any node transforms & COLOR_1
    for node in data.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)
    for mesh in data.get("meshes", []):
        for prim in mesh.get("primitives", []):
            prim.get("attributes", {}).pop("COLOR_1", None)

    with open(gltf_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def verify_gltf(gltf_path: str) -> dict:
    with open(gltf_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    bin_path = os.path.join(os.path.dirname(gltf_path), data["buffers"][0]["uri"])
    with open(bin_path, "rb") as f:
        buf = f.read()

    assert len(data.get("meshes", [])) == 1, f"expected 1 mesh, got {len(data.get('meshes', []))}"
    for node in data.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"unexpected node transform '{k}'"

    for img in data.get("images", []):
        uri = img.get("uri", "")
        assert uri.startswith("../textures/"), f"unexpected image uri '{uri}'"
        tex_file = os.path.normpath(os.path.join(MODELS_DIR, uri))
        assert os.path.isfile(tex_file), f"missing texture file '{tex_file}'"

    mat_names = [m.get("name", f"mat_{i}") for i, m in enumerate(data.get("materials", []))]
    assert len(mat_names) <= 6, f"material budget exceeded: {len(mat_names)} > 6"
    for m in data.get("materials", []):
        assert m.get("alphaMode") == "OPAQUE"
        assert m.get("doubleSided") is False
        pbr = m["pbrMetallicRoughness"]
        assert pbr["roughnessFactor"] == 0.96
        assert pbr["metallicFactor"] == 0.0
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
    per_mat_tris: dict[str, int] = {name: 0 for name in mat_names}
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
            m_idx = prim.get("material", 0)
            m_name = mat_names[m_idx] if 0 <= m_idx < len(mat_names) else f"mat_{m_idx}"
            per_mat_tris[m_name] = per_mat_tris.get(m_name, 0) + p_tris

            c0 = read_acc(attrs["COLOR_0"])[:, :3]
            min_c0 = min(min_c0, float(c0.min()))
            max_c0 = max(max_c0, float(c0.max()))

            # Signed volume check per connected shell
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

    assert inverted == 0, f"found {inverted} inverted closed shells"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    assert aabb_min[0] >= -3.201 and aabb_max[0] <= 3.201, f"X exceeded +-3.20: [{aabb_min[0]}, {aabb_max[0]}]"
    assert aabb_min[2] >= -4.301 and aabb_max[2] <= 4.301, f"glTF Z exceeded +-4.30: [{aabb_min[2]}, {aabb_max[2]}]"
    assert tris <= 5000, f"triangle budget exceeded: {tris} > 5000"

    return {
        "asset_id": ASSET_ID,
        "triangles": tris,
        "aabb_min": aabb_min,
        "aabb_max": aabb_max,
        "aabb_size": aabb_size,
        "materials": mat_names,
        "per_material_triangles": per_mat_tris,
        "closed_shells": closed,
        "inverted_shells": inverted,
        "min_color0_lin": round(min_c0, 4),
        "max_color0_lin": round(max_c0, 4),
        "textures": [img["uri"] for img in data.get("images", [])],
    }


# ---------------------------------------------------------------------------
# 3-panel contact sheet preview: Front 3/4 | Straight Front | Rear 3/4
# ---------------------------------------------------------------------------


def _make_simple_mat(
    name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0
) -> bpy.types.Material:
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


def render_preview(obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    # 3-panel contact sheet:
    # Left:   Front 3/4 (-32 deg yaw)
    # Middle: Straight front (0 deg yaw)
    # Right:  Rear 3/4 (146 deg yaw)
    placements = [
        (obj, -11.2, -32.0, "front34"),
        (obj,   0.0,   0.0, "front_straight"),
        (obj,  11.2, 146.0, "rear34"),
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

    # Translucent Z = 0 datum plane + crisp front datum line so buried plinth & sub-stairs read cleanly
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (36.0, 14.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("GroundDatum", (0.28, 0.42, 0.24, 1.0), alpha=0.45))
    created.append(gplane)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -6.95, 0.0))
    dline = bpy.context.active_object
    dline.scale = (36.0, 0.06, 0.06)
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

    bpy.ops.object.light_add(type="AREA", location=(14.0, -30.0, 14.0))
    fill = bpy.context.active_object
    fill.data.energy = 1200.0
    fill.data.size = 24.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(70), 0.0, math.radians(22))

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
    cam.data.clip_end = 200.0
    _aim_camera(
        cam,
        centre + Vector((0.0, -(span.y * 0.5 + 48.0), span.z * 0.36)),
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
    stats_path = os.path.join(TARGET_DIR, f"{ASSET_ID}_stats.json")
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")
    return stats_path


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    tex_paths = load_shared_textures()
    mats, avg_lin = make_materials(tex_paths)
    obj = build_terrace_b(mats, avg_lin)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    stats_path = write_stats(stats)
    preview_path = render_preview(obj)

    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["aabb_size"]
    print(f"=== {ASSET_ID} Summary ===")
    print(f"glTF:       {gltf_path}")
    print(f"Stats:      {stats_path}")
    print(f"Preview:    {preview_path}")
    print(f"Textures:   {', '.join(stats['textures'])}")
    print(f"AABB min:   X={mn[0]:.4f}, Y={mn[1]:.4f}, Z={mn[2]:.4f} (glTF Y-up)")
    print(f"AABB max:   X={mx[0]:.4f}, Y={mx[1]:.4f}, Z={mx[2]:.4f} (glTF Y-up)")
    print(f"AABB size:  W(X)={sz[0]:.4f}, H(Y)={sz[1]:.4f} (above={mx[1]:.4f}), D(Z)={sz[2]:.4f}")
    print(f"Triangles:  {stats['triangles']} | shells={stats['closed_shells']} (inverted={stats['inverted_shells']})")
    print(f"Materials:  {stats['per_material_triangles']}")
    print(f"COLOR_0:    [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
