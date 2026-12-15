# SPDX-License-Identifier: CC0-1.0
"""Pass 2 Final Polish for `pp_town_hall` (Town Hall & Clocktower).

Hero civic centerpiece anchoring Millbrook's brick Market Square opposite
`pp_church`, matching the alpine village palette (`docs/alpine-village.md`),
Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`), and
Blender-to-Godot contract (`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Front facade faces Blender `-Y` (glTF `+Z`), matching `pp_house_1` / `pp_house_2`.
- Footprint: ~11.50 m wide (X) x ~9.58 m deep (Y).
- Heights above Z = 0.0 m:
  - Main eaves: ~8.0 m
  - Hipped slate roof ridge: ~11.2 m
  - Square clocktower cupola & steep pyramidal copper spire + brass finial: ~16.5 m
- Buried battered granite plinth: Z = +0.55 m down to Z = -2.20 m (closed bottom
  cap) for clean grounding on sloped town plazas (`origin_at_base: false`, `lift_m: 0.0`).
- Five 512x512 seamless procedural textures (`town_hall_*.png`, sRGB luma 0.18..0.88),
  default smooth shading + 46° EDGE_SPLIT, continuous linear COLOR_0 >= 0.27,
  OPAQUE matte PBR (`roughness = 0.96`, `metallic = 0.0`, `specularFactor = 0.0`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_town_hall.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_town_hall"
FOOT_Z0 = -2.20


# ---------------------------------------------------------------------------
# Colour & procedural noise helpers (sRGB <-> Linear)
# ---------------------------------------------------------------------------


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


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


def ao_col(v: float, cool: float = 0.0) -> tuple[float, float, float, float]:
    """Safe sRGB vertex AO colour (kept >= 0.68 sRGB -> linear >= 0.42 >= 0.27)."""
    v = max(0.68, min(1.0, v))
    return (
        clamp01(v - cool * 0.04),
        clamp01(v - cool * 0.015),
        clamp01(v + cool * 0.03),
        1.0,
    )


PLASTER_AVG_SRGB = hex_srgb(0xE5D2B2)
PLASTER_AVG_LIN = tuple(srgb_to_lin(v) for v in PLASTER_AVG_SRGB)


def plaster_tint(target_hex: int, scale: float = 1.0) -> tuple[float, float, float, float]:
    """Compute sRGB vertex tint on `town_hall_plaster.png` so linear multiply
    reproduces `target_hex` while staying safely above linear 0.27."""
    sr, sg, sb = hex_srgb(target_hex)
    out = []
    for ch, p_lin in zip((sr, sg, sb), PLASTER_AVG_LIN):
        t_lin = srgb_to_lin(clamp01(ch * scale))
        v_lin = max(0.32, clamp01(t_lin / max(p_lin, 1e-4)))
        out.append(lin_to_srgb(v_lin))
    return (out[0], out[1], out[2], 1.0)


def _hash2(ix: int, iy: int, seed: float) -> float:
    n = math.sin(ix * 127.1 + iy * 311.7 + seed * 74.7) * 43758.5453123
    return n - math.floor(n)


def _vnoise(u: float, v: float, px: int, py: int, seed: float) -> float:
    x, y = u * px, v * py
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0, x1 = ix % px, (ix + 1) % px
    y0, y1 = iy % py, (iy + 1) % py
    a = _hash2(x0, y0, seed)
    b = _hash2(x1, y0, seed)
    c = _hash2(x0, y1, seed)
    d = _hash2(x1, y1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _fbm(u: float, v: float, fx: int, fy: int, octaves: int, seed: float) -> float:
    val, amp, norm = 0.0, 0.5, 0.0
    for o in range(octaves):
        val += amp * _vnoise(u, v, fx, fy, seed + o * 13.7)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


# ---------------------------------------------------------------------------
# 512x512 seamless procedural textures (`town_hall_*.png`, luma 0.18..0.88)
# ---------------------------------------------------------------------------


def _paint_png(filename: str, size: int, pixel_fn) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    img = bpy.data.images.new(filename, size, size, alpha=False)
    buf = [0.0] * (size * size * 4)
    min_lum, max_lum, sum_lum = 1.0, 0.0, 0.0
    for y in range(size):
        v = y / size
        for x in range(size):
            r, g, b = pixel_fn(x / size, v)
            r, g, b = clamp01(r), clamp01(g), clamp01(b)
            lum = srgb_lum((r, g, b))
            min_lum, max_lum = min(min_lum, lum), max(max_lum, lum)
            sum_lum += lum
            i = (y * size + x) * 4
            buf[i : i + 4] = (r, g, b, 1.0)
    avg_lum = sum_lum / (size * size)
    assert 0.18 <= min_lum and max_lum <= 0.88, (
        f"{filename} luma [{min_lum:.3f}, {max_lum:.3f}] outside [0.18, 0.88]"
    )
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, filename)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} (luma min={min_lum:.3f} avg={avg_lum:.3f} max={max_lum:.3f})")
    return path


def generate_textures() -> dict[str, str]:
    # 1. Dressed civic granite ashlar masonry
    base_stone = hex_srgb(0x8E98A3)
    row_cuts = (
        (0.00, 0.25, 0.50, 0.75, 1.00),
        (0.00, 0.125, 0.375, 0.625, 0.875, 1.00),
        (0.00, 0.25, 0.50, 0.75, 1.00),
        (0.00, 0.125, 0.375, 0.625, 0.875, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        vv = (v + (_fbm(u, v, 4, 4, 2, 3.1) - 0.5) * 0.008) % 1.0
        uu = (u + (_fbm(u, v, 4, 4, 2, 7.9) - 0.5) * 0.008) % 1.0
        row = int(vv * rows) % rows
        v_loc = (vv * rows) % 1.0
        cuts = row_cuts[row]
        col, u0, u1 = 0, 0.0, 1.0
        for ci in range(len(cuts) - 1):
            if cuts[ci] <= uu < cuts[ci + 1]:
                col, u0, u1 = ci, cuts[ci], cuts[ci + 1]
                break
        # Wrap seam across u=0/1 for staggered half-block
        eff_col = 0 if (row % 2 == 1 and col == len(cuts) - 2) else col
        tone = 0.90 + 0.16 * _hash2(eff_col, row, 2.7)
        cool = (_hash2(eff_col + 13, row + 7, 4.1) - 0.5) * 0.036
        warm = (_hash2(eff_col + 29, row + 11, 6.3) - 0.5) * 0.024
        grain = 0.94 + 0.09 * _fbm(u, v, 6, 6, 3, 5.4) + 0.03 * (_fbm(u, v, 14, 14, 2, 13.1) - 0.5)
        bevel = 1.0 + 0.055 * clamp01((v_loc - 0.84) / 0.11) - 0.055 * clamp01((0.14 - v_loc) / 0.10)
        dist_v = min(v_loc, 1.0 - v_loc)
        dist_u = min(uu - u0, u1 - uu) * rows
        m_fac = min(clamp01(dist_v / 0.042), clamp01(dist_u / 0.042))
        m_s = m_fac * m_fac * (3.0 - 2.0 * m_fac)
        sr = (base_stone[0] + warm - cool * 0.4) * tone * grain * bevel
        sg = (base_stone[1] + warm * 0.35) * tone * grain * bevel
        sb = (base_stone[2] + cool - warm * 0.25) * tone * grain * bevel
        return (0.37 + (sr - 0.37) * m_s, 0.41 + (sg - 0.41) * m_s, 0.46 + (sb - 0.46) * m_s)

    # 2. Warm sunlit cream-ochre trowel plaster
    def plaster_px(u: float, v: float) -> tuple[float, float, float]:
        n1 = _fbm(u, v, 4, 4, 3, 21.3)
        n2 = _fbm(u, v, 10, 6, 3, 39.1)
        n3 = _fbm(u, v, 20, 16, 2, 57.7)
        trowel = math.sin((u * 6.0 + n1 * 1.4) * 2.0 * math.pi) * 0.010
        tone = 0.965 + 0.048 * (n1 - 0.5) + 0.032 * (n2 - 0.5) + 0.014 * (n3 - 0.5) + trowel
        warm = (n1 - 0.5) * 0.018
        r = min(0.89, PLASTER_AVG_SRGB[0] * tone + warm)
        g = min(0.86, PLASTER_AVG_SRGB[1] * tone + warm * 0.45)
        b = min(0.80, PLASTER_AVG_SRGB[2] * tone - warm * 0.40)
        return (r, g, b)

    # 3. Weathered blue-slate shingle courses
    base_slate = hex_srgb(0x45556B)

    def roof_px(u: float, v: float) -> tuple[float, float, float]:
        rows, cols = 8, 8
        row = int(v * rows) % rows
        v_loc = (v * rows) % 1.0
        u_s = (u + (0.5 / cols if row % 2 == 1 else 0.0)) % 1.0
        col = int(u_s * cols) % cols
        u_loc = (u_s * cols) % 1.0
        tone = 0.87 + 0.24 * _hash2(col, row, 9.7)
        cool = (_hash2(col + 23, row + 11, 14.9) - 0.5) * 0.044
        grain = 0.93 + 0.10 * _fbm(u, v, 6, 6, 3, 62.1) + 0.03 * (_fbm(u, v, 16, 8, 2, 74.3) - 0.5)
        if v_loc < 0.085:
            shade = 0.74 + 0.22 * (v_loc / 0.085)
        elif v_loc < 0.165:
            shade = 1.08 - 0.06 * ((v_loc - 0.085) / 0.08)
        else:
            shade = 1.01 - 0.11 * ((v_loc - 0.165) / 0.835)
        gap = min(u_loc, 1.0 - u_loc)
        if gap < 0.040:
            shade *= 0.80 + 0.20 * (gap / 0.040)
        sc = tone * grain * shade
        r = (base_slate[0] - cool * 0.4) * sc
        g = base_slate[1] * sc
        b = (base_slate[2] + cool) * sc
        lum = srgb_lum((r, g, b))
        if lum < 0.195:
            k = 0.195 / max(lum, 1e-4)
            r, g, b = r * k, g * k, b * k
        return (r, g, b)

    # 4. Patinated alpine verdigris-green standing-seam copper panels
    base_copper = hex_srgb(0x457970)

    def copper_px(u: float, v: float) -> tuple[float, float, float]:
        panels = 6
        panel = int(u * panels) % panels
        u_loc = (u * panels) % 1.0
        tone = 0.90 + 0.16 * _hash2(panel, 3, 18.4)
        streak = 0.92 + 0.14 * _fbm(u, v, 8, 3, 3, 41.2) + 0.05 * (_fbm(u, v, 18, 6, 2, 53.6) - 0.5)
        # Raised standing-seam rib along panel edge (left bright highlight, right shadow)
        seam_d = min(u_loc, 1.0 - u_loc)
        rib = 1.0
        if seam_d < 0.065:
            if u_loc < 0.065:
                rib = 1.14 - 0.14 * (u_loc / 0.065)
            else:
                rib = 0.74 + 0.26 * ((1.0 - u_loc) / 0.065)
        # Subtle horizontal lock-seam every 2 courses
        v_loc = (v * 2.0) % 1.0
        h_seam = 0.88 + 0.12 * clamp01(min(v_loc, 1.0 - v_loc) / 0.025)
        # Warm bronze/patina shift
        patina = (_fbm(u, v, 4, 4, 2, 71.9) - 0.5) * 0.05
        sc = tone * streak * rib * h_seam
        r = (base_copper[0] - patina * 0.6) * sc
        g = (base_copper[1] + patina * 0.8) * sc
        b = (base_copper[2] + patina * 0.5) * sc
        lum = srgb_lum((r, g, b))
        if lum < 0.21:
            k = 0.21 / max(lum, 1e-4)
            r, g, b = r * k, g * k, b * k
        return (r, g, b)

    # 5. Warm dark oak timber planks & grain
    base_oak = hex_srgb(0x7E5434)

    def wood_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 4
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 5, 4.7)
        h2 = _hash2(plank + 17, 9, 8.9)
        tone = 0.90 + 0.16 * h1
        warm = (h2 - 0.5) * 0.032
        u_w = (u + (_fbm(u, v, 4, 2, 2, 16.3) - 0.5) * 0.035) % 1.0
        grain = 0.90 + 0.15 * _fbm(u_w, v, 10, 2, 3, 20.5) + 0.04 * (_fbm(u_w, v, 24, 4, 2, 29.1) - 0.5)
        seam = 0.80 + 0.20 * clamp01(min(u_loc, 1.0 - u_loc) / 0.048)
        weather = 0.96 + 0.04 * math.sin(v * 2.0 * math.pi + h1 * 4.5)
        sc = tone * grain * seam * weather
        r = (base_oak[0] + warm) * sc
        g = (base_oak[1] + warm * 0.45) * sc
        b = (base_oak[2] - warm * 0.30) * sc
        lum = srgb_lum((r, g, b))
        if lum < 0.195:
            k = 0.195 / max(lum, 1e-4)
            r, g, b = r * k, g * k, b * k
        return (r, g, b)

    return {
        "stone": _paint_png("town_hall_stone.png", 512, stone_px),
        "plaster": _paint_png("town_hall_plaster.png", 512, plaster_px),
        "roof": _paint_png("town_hall_roof.png", 512, roof_px),
        "copper": _paint_png("town_hall_copper.png", 512, copper_px),
        "wood": _paint_png("town_hall_wood.png", 512, wood_px),
    }


# ---------------------------------------------------------------------------
# Material table (5 textured PBR + 4 solid matte accent PBR)
# ---------------------------------------------------------------------------

MAT_STONE = 0
MAT_PLASTER = 1
MAT_SLATE = 2
MAT_COPPER = 3
MAT_WOOD = 4
MAT_BRASS = 5
MAT_GLASS = 6
MAT_INK = 7
MAT_EMBER = 8

SOLID_ACCENTS: dict[str, int] = {
    "ClockBrass": 0xFFD166,
    "GlassWarm": 0xF4D484,
    "DarkTrim": 0x2B3950,
    "AccentEmber": 0xE57A40,
}

# Warm sunlit ochre tint applied via vertex colour onto Plaster (stays >= 0.32 linear)
COL_OCHRE_B = plaster_tint(0xDFB37A, 0.90)
COL_OCHRE_T = plaster_tint(0xDFB37A, 1.02)
COL_OCHRE_SHADE = plaster_tint(0xDFB37A, 0.84)


def _make_textured_material(name: str, tex_path: str) -> bpy.types.Material:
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


def _make_solid_material(name: str, hex_val: int) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    rgb = nodes.new(type="ShaderNodeRGB")
    rgb.outputs[0].default_value = hex_lin_rgba(hex_val)
    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Col"
    mix = nodes.new(type="ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    links.new(rgb.outputs[0], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    return [
        _make_textured_material("Stone", tex_paths["stone"]),
        _make_textured_material("Plaster", tex_paths["plaster"]),
        _make_textured_material("RoofSlate", tex_paths["roof"]),
        _make_textured_material("SpireCopper", tex_paths["copper"]),
        _make_textured_material("Wood", tex_paths["wood"]),
        _make_solid_material("ClockBrass", SOLID_ACCENTS["ClockBrass"]),
        _make_solid_material("GlassWarm", SOLID_ACCENTS["GlassWarm"]),
        _make_solid_material("DarkTrim", SOLID_ACCENTS["DarkTrim"]),
        _make_solid_material("AccentEmber", SOLID_ACCENTS["AccentEmber"]),
    ]


# ---------------------------------------------------------------------------
# BMesh geometry primitives (default smooth=True, world-aligned UVs, COLOR_0)
# ---------------------------------------------------------------------------


def _face_normal(pts: list[Vector]) -> Vector:
    e1 = pts[1] - pts[0]
    e2 = pts[2] - pts[0]
    n = e1.cross(e2)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _auto_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_STONE:
        # 4 ashlar courses per 1.60 m vertical, 4 blocks per 2.60 m horizontal
        if az >= ax and az >= ay:
            return (p.x / 2.6, p.y / 2.6)
        return ((p.x if ay >= ax else p.y) / 2.6, p.z / 1.6)
    if mat_idx == MAT_SLATE:
        # 8 slate courses per 2.4 m along roof slope
        if az >= ax and az >= ay:
            return (p.x / 2.4, p.y / 2.4)
        return ((p.x if ay >= ax else p.y) / 2.4, p.z / 2.2)
    if mat_idx == MAT_COPPER:
        # Standing seams running vertically up the spire
        return ((p.x if ay >= ax else p.y) / 1.8, p.z / 2.2)
    if mat_idx == MAT_WOOD:
        if az >= ax and az >= ay:
            return (p.x / 1.2, p.y / 1.2)
        return ((p.x if ay >= ax else p.y) / 1.1, p.z / 1.8)
    # Plaster & solid accents
    if az >= ax and az >= ay:
        return (p.x / 2.8, p.y / 2.8)
    return ((p.x if ay >= ax else p.y) / 2.8, p.z / 2.8)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: list[Vector],
    mat_idx: int,
    cols: list[tuple[float, float, float, float]] | tuple[float, float, float, float],
    expected_out: Vector | None = None,
    smooth: bool = True,
) -> bmesh.types.BMFace:
    pts = [Vector(p) for p in pts]
    col_list = [cols] * len(pts) if isinstance(cols, tuple) else list(cols)
    n = _face_normal(pts)
    if expected_out is not None and n.dot(expected_out) < 0.0:
        pts = list(reversed(pts))
        col_list = list(reversed(col_list))
        n = -n
    verts = [bm.verts.new(p) for p in pts]
    face = bm.faces.new(verts)
    face.material_index = mat_idx
    face.smooth = smooth
    for loop, p, c in zip(face.loops, pts, col_list):
        loop[uv_layer].uv = _auto_uv(p, n, mat_idx)
        loop[col_layer] = c
    return face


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
    skip_faces: set[str] | None = None,
) -> None:
    if c_bot is None:
        c_bot = ao_col(0.84, 0.05)
    if c_top is None:
        c_top = ao_col(0.98, 0.0)
    skip = skip_faces or set()
    p000 = Vector((x0, y0, z0))
    p100 = Vector((x1, y0, z0))
    p110 = Vector((x1, y1, z0))
    p010 = Vector((x0, y1, z0))
    p001 = Vector((x0, y0, z1))
    p101 = Vector((x1, y0, z1))
    p111 = Vector((x1, y1, z1))
    p011 = Vector((x0, y1, z1))

    quads = [
        ("front", [p000, p100, p101, p001], [c_bot, c_bot, c_top, c_top], Vector((0, -1, 0))),
        ("back", [p110, p010, p011, p111], [c_bot, c_bot, c_top, c_top], Vector((0, 1, 0))),
        ("left", [p010, p000, p001, p011], [c_bot, c_bot, c_top, c_top], Vector((-1, 0, 0))),
        ("right", [p100, p110, p111, p101], [c_bot, c_bot, c_top, c_top], Vector((1, 0, 0))),
        ("top", [p001, p101, p111, p011], [c_top, c_top, c_top, c_top], Vector((0, 0, 1))),
        ("bottom", [p010, p110, p100, p000], [c_bot, c_bot, c_bot, c_bot], Vector((0, 0, -1))),
    ]
    for tag, pts, cols, exp in quads:
        if tag not in skip:
            add_face(bm, uv_layer, col_layer, pts, mat_idx, cols, exp)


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
    cap_top: bool = True,
    cap_bot: bool = True,
) -> None:
    b00 = Vector((bx0, by0, z0))
    b10 = Vector((bx1, by0, z0))
    b11 = Vector((bx1, by1, z0))
    b01 = Vector((bx0, by1, z0))
    t00 = Vector((tx0, ty0, z1))
    t10 = Vector((tx1, ty0, z1))
    t11 = Vector((tx1, ty1, z1))
    t01 = Vector((tx0, ty1, z1))

    add_face(bm, uv_layer, col_layer, [b00, b10, t10, t00], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((0, -1, 0)))
    add_face(bm, uv_layer, col_layer, [b11, b01, t01, t11], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((0, 1, 0)))
    add_face(bm, uv_layer, col_layer, [b01, b00, t00, t01], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((-1, 0, 0)))
    add_face(bm, uv_layer, col_layer, [b10, b11, t11, t10], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((1, 0, 0)))
    if cap_top:
        add_face(bm, uv_layer, col_layer, [t00, t10, t11, t01], mat_idx, [c_top] * 4, Vector((0, 0, 1)))
    if cap_bot:
        add_face(bm, uv_layer, col_layer, [b01, b11, b10, b00], mat_idx, [c_bot] * 4, Vector((0, 0, -1)))


def add_pyramid(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    bx0: float,
    bx1: float,
    by0: float,
    by1: float,
    z0: float,
    apex: Vector,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
    cap_bot: bool = False,
) -> None:
    b00 = Vector((bx0, by0, z0))
    b10 = Vector((bx1, by0, z0))
    b11 = Vector((bx1, by1, z0))
    b01 = Vector((bx0, by1, z0))
    add_face(bm, uv_layer, col_layer, [b00, b10, apex], mat_idx, [c_bot, c_bot, c_top], Vector((0, -1, 0.3)))
    add_face(bm, uv_layer, col_layer, [b10, b11, apex], mat_idx, [c_bot, c_bot, c_top], Vector((1, 0, 0.3)))
    add_face(bm, uv_layer, col_layer, [b11, b01, apex], mat_idx, [c_bot, c_bot, c_top], Vector((0, 1, 0.3)))
    add_face(bm, uv_layer, col_layer, [b01, b00, apex], mat_idx, [c_bot, c_bot, c_top], Vector((-1, 0, 0.3)))
    if cap_bot:
        add_face(bm, uv_layer, col_layer, [b01, b11, b10, b00], mat_idx, [c_bot] * 4, Vector((0, 0, -1)))


def add_cylinder_axis(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    axis: Vector,
    radius: float,
    length: float,
    segs: int,
    mat_idx: int,
    c_back: tuple[float, float, float, float],
    c_front: tuple[float, float, float, float],
    cap_front: bool = True,
    cap_back: bool = True,
) -> None:
    fwd = axis.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    right = fwd.cross(ref).normalized()
    up = right.cross(fwd).normalized()

    p0 = center - fwd * (length * 0.5)
    p1 = center + fwd * (length * 0.5)
    ring0: list[Vector] = []
    ring1: list[Vector] = []
    for i in range(segs):
        a = (2.0 * math.pi * i) / segs
        off = (right * math.cos(a) + up * math.sin(a)) * radius
        ring0.append(p0 + off)
        ring1.append(p1 + off)

    for i in range(segs):
        j = (i + 1) % segs
        mid = (ring0[i] + ring0[j] + ring1[i] + ring1[j]) * 0.25
        out_dir = mid - center
        out_dir -= fwd * out_dir.dot(fwd)
        add_face(
            bm, uv_layer, col_layer,
            [ring0[i], ring0[j], ring1[j], ring1[i]],
            mat_idx, [c_back, c_back, c_front, c_front],
            expected_out=out_dir,
        )

    if cap_front:
        for i in range(segs):
            j = (i + 1) % segs
            add_face(
                bm, uv_layer, col_layer,
                [p1, ring1[i], ring1[j]],
                mat_idx, [c_front, c_front, c_front],
                expected_out=fwd,
            )
    if cap_back:
        for i in range(segs):
            j = (i + 1) % segs
            add_face(
                bm, uv_layer, col_layer,
                [p0, ring0[j], ring0[i]],
                mat_idx, [c_back, c_back, c_back],
                expected_out=-fwd,
            )


def add_octa_orb(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radius: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
) -> None:
    segs = 8
    r_mid = radius
    r_hi = radius * 0.72
    z_hi = radius * 0.68
    bot = center + Vector((0, 0, -radius))
    top = center + Vector((0, 0, radius))
    ring_lo = [
        center + Vector((r_hi * math.cos(2 * math.pi * i / segs), r_hi * math.sin(2 * math.pi * i / segs), -z_hi))
        for i in range(segs)
    ]
    ring_mid = [
        center + Vector((r_mid * math.cos(2 * math.pi * i / segs), r_mid * math.sin(2 * math.pi * i / segs), 0.0))
        for i in range(segs)
    ]
    ring_hi = [
        center + Vector((r_hi * math.cos(2 * math.pi * i / segs), r_hi * math.sin(2 * math.pi * i / segs), z_hi))
        for i in range(segs)
    ]
    c_mid = ao_col(0.94, 0.01)
    for i in range(segs):
        j = (i + 1) % segs
        out_dir = ((ring_mid[i] + ring_mid[j]) * 0.5 - center).normalized()
        add_face(bm, uv_layer, col_layer, [bot, ring_lo[j], ring_lo[i]], mat_idx, [c_bot, c_bot, c_bot], Vector((out_dir.x, out_dir.y, -0.7)))
        add_face(bm, uv_layer, col_layer, [ring_lo[i], ring_lo[j], ring_mid[j], ring_mid[i]], mat_idx, [c_bot, c_bot, c_mid, c_mid], out_dir)
        add_face(bm, uv_layer, col_layer, [ring_mid[i], ring_mid[j], ring_hi[j], ring_hi[i]], mat_idx, [c_mid, c_mid, c_top, c_top], out_dir)
        add_face(bm, uv_layer, col_layer, [ring_hi[i], ring_hi[j], top], mat_idx, [c_top, c_top, c_top], Vector((out_dir.x, out_dir.y, 0.7)))


# ---------------------------------------------------------------------------
# Architectural component builders (Pass 2 craftsmanship polish)
# ---------------------------------------------------------------------------


def add_arcade_arch_spandrel(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    half_span: float,
    y_front: float,
    y_back: float,
    z_spring: float,
    z_top: float,
    arch_rise: float,
    segs: int = 8,
) -> None:
    """Vaulted civic arch spandrel with stepped dressed granite voussoirs,
    deep vaulted soffit AO, and chamfered projecting keystone."""
    c_wall_bot = ao_col(0.84, 0.05)
    c_wall_top = ao_col(0.95, 0.01)
    c_soffit_f = ao_col(0.76, 0.07)
    c_soffit_b = ao_col(0.68, 0.09)

    pts_f: list[Vector] = []
    pts_b: list[Vector] = []
    for i in range(segs + 1):
        theta = math.pi * i / segs
        x = cx + math.cos(theta) * half_span
        z = z_spring + math.sin(theta) * arch_rise
        pts_f.append(Vector((x, y_front, z)))
        pts_b.append(Vector((x, y_back, z)))

    for i in range(segs):
        p0f, p1f = pts_f[i], pts_f[i + 1]
        p0b, p1b = pts_b[i], pts_b[i + 1]
        t0f = Vector((p0f.x, y_front, z_top))
        t1f = Vector((p1f.x, y_front, z_top))
        t0b = Vector((p0b.x, y_back, z_top))
        t1b = Vector((p1b.x, y_back, z_top))

        add_face(bm, uv_layer, col_layer, [p0f, t0f, t1f, p1f], MAT_STONE, [c_wall_bot, c_wall_top, c_wall_top, c_wall_bot], Vector((0, -1, 0)))
        add_face(bm, uv_layer, col_layer, [p1b, t1b, t0b, p0b], MAT_STONE, [c_soffit_b, c_wall_bot, c_wall_bot, c_soffit_b], Vector((0, 1, 0)))
        add_face(bm, uv_layer, col_layer, [t0f, t0b, t1b, t1f], MAT_STONE, [c_wall_top] * 4, Vector((0, 0, 1)))

        mid = (p0f + p1f) * 0.5
        in_dir = Vector((cx - mid.x, 0.0, z_spring - mid.z))
        if in_dir.length < 1e-5:
            in_dir = Vector((0, 0, -1))
        add_face(
            bm, uv_layer, col_layer,
            [p0f, p1f, p1b, p0b],
            MAT_STONE, [c_soffit_f, c_soffit_f, c_soffit_b, c_soffit_b],
            in_dir,
        )

        # Alternating proud dressed voussoir stone blocks around arch ring
        rim_thick = 0.19 if (i % 2 == 0) else 0.15
        rim_proj = 0.085 if (i % 2 == 0) else 0.06
        c_vous = ao_col(0.99, 0.0) if (i % 2 == 0) else ao_col(0.93, 0.02)
        th0 = math.pi * i / segs
        th1 = math.pi * (i + 1) / segs
        o0 = Vector((cx + math.cos(th0) * (half_span + rim_thick), y_front - rim_proj, z_spring + math.sin(th0) * (arch_rise + rim_thick)))
        o1 = Vector((cx + math.cos(th1) * (half_span + rim_thick), y_front - rim_proj, z_spring + math.sin(th1) * (arch_rise + rim_thick)))
        i0 = Vector((p0f.x, y_front - rim_proj, p0f.z))
        i1 = Vector((p1f.x, y_front - rim_proj, p1f.z))
        add_face(bm, uv_layer, col_layer, [i0, o0, o1, i1], MAT_STONE, [c_vous] * 4, Vector((0, -1, 0)))
        o0b = Vector((o0.x, y_front, o0.z))
        o1b = Vector((o1.x, y_front, o1.z))
        out_rad = Vector((math.cos(0.5 * (th0 + th1)), 0.0, math.sin(0.5 * (th0 + th1))))
        add_face(bm, uv_layer, col_layer, [o0, o0b, o1b, o1], MAT_STONE, [c_vous] * 4, out_rad)
        add_face(bm, uv_layer, col_layer, [i0, i1, p1f, p0f], MAT_STONE, [c_soffit_f] * 4, in_dir)

    # Stepped chamfered keystone at arch crown
    add_frustum(
        bm, uv_layer, col_layer,
        cx - 0.13, cx + 0.13, y_front - 0.15, y_front + 0.02, z_spring + arch_rise - 0.06,
        cx - 0.21, cx + 0.21, y_front - 0.18, y_front + 0.02, z_spring + arch_rise + 0.24,
        MAT_STONE, ao_col(0.90, 0.02), ao_col(1.0, 0.0),
    )
    add_frustum(
        bm, uv_layer, col_layer,
        cx - 0.23, cx + 0.23, y_front - 0.20, y_front + 0.02, z_spring + arch_rise + 0.24,
        cx - 0.19, cx + 0.19, y_front - 0.14, y_front + 0.02, z_spring + arch_rise + 0.32,
        MAT_STONE, ao_col(0.96, 0.01), ao_col(1.0, 0.0),
    )


def add_civic_window(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    normal: Vector,
    width: float,
    height: float,
    with_pediment: bool = True,
    mullions_v: int = 1,
    mullions_h: int = 2,
) -> None:
    """Symmetrical civic mullioned window with dressed granite sill & jambs,
    warm lit glass, dark forged-iron/oak mullions, and projecting stone lintel."""
    n = normal.normalized()
    up = Vector((0.0, 0.0, 1.0))
    right = up.cross(n).normalized()
    hw = width * 0.5
    hh = height * 0.5

    def local_box(u0: float, u1: float, d0: float, d1: float, v0: float, v1: float, mat_idx: int, c_b, c_t) -> None:
        def pt(u: float, d: float, v: float) -> Vector:
            return center + right * u + n * d + up * v

        p000, p100, p110, p010 = pt(u0, d0, v0), pt(u1, d0, v0), pt(u1, d1, v0), pt(u0, d1, v0)
        p001, p101, p111, p011 = pt(u0, d0, v1), pt(u1, d0, v1), pt(u1, d1, v1), pt(u0, d1, v1)
        add_face(bm, uv_layer, col_layer, [p010, p110, p111, p011], mat_idx, [c_b, c_b, c_t, c_t], n)
        add_face(bm, uv_layer, col_layer, [p100, p000, p001, p101], mat_idx, [c_b, c_b, c_t, c_t], -n)
        add_face(bm, uv_layer, col_layer, [p000, p010, p011, p001], mat_idx, [c_b, c_b, c_t, c_t], -right)
        add_face(bm, uv_layer, col_layer, [p110, p100, p101, p111], mat_idx, [c_b, c_b, c_t, c_t], right)
        add_face(bm, uv_layer, col_layer, [p001, p101, p111, p011], mat_idx, [c_t] * 4, up)
        add_face(bm, uv_layer, col_layer, [p010, p110, p100, p000], mat_idx, [c_b] * 4, -up)

    c_trim_b = ao_col(0.90, 0.03)
    c_trim_t = ao_col(1.00, 0.0)
    c_dark = ao_col(0.84, 0.04)

    jamb = 0.13
    local_box(-hw - jamb, -hw, -0.04, 0.09, -hh, hh, MAT_STONE, c_trim_b, c_trim_t)
    local_box(hw, hw + jamb, -0.04, 0.09, -hh, hh, MAT_STONE, c_trim_b, c_trim_t)
    local_box(-hw - jamb - 0.08, hw + jamb + 0.08, -0.04, 0.20, -hh - 0.14, -hh, MAT_STONE, c_trim_b, c_trim_t)
    local_box(-hw - jamb - 0.06, hw + jamb + 0.06, -0.04, 0.13, hh, hh + 0.16, MAT_STONE, c_trim_b, c_trim_t)
    if with_pediment:
        local_box(-hw - jamb - 0.13, hw + jamb + 0.13, -0.04, 0.23, hh + 0.16, hh + 0.28, MAT_STONE, c_trim_b, c_trim_t)

    # Warm-lit glass pane
    local_box(-hw, hw, -0.02, 0.025, -hh, hh, MAT_GLASS, ao_col(0.90, 0.0), ao_col(1.0, 0.0))

    # Dark outer sash & crisp mullions
    bar = 0.034
    local_box(-hw, -hw + bar * 1.4, 0.02, 0.065, -hh, hh, MAT_INK, c_dark, c_dark)
    local_box(hw - bar * 1.4, hw, 0.02, 0.065, -hh, hh, MAT_INK, c_dark, c_dark)
    local_box(-hw, hw, 0.02, 0.065, -hh, -hh + bar * 1.4, MAT_INK, c_dark, c_dark)
    local_box(-hw, hw, 0.02, 0.065, hh - bar * 1.4, hh, MAT_INK, c_dark, c_dark)

    for i in range(1, mullions_v + 1):
        u = -hw + width * (i / (mullions_v + 1))
        local_box(u - bar, u + bar, 0.02, 0.065, -hh, hh, MAT_INK, c_dark, c_dark)
    for j in range(1, mullions_h + 1):
        v = -hh + height * (j / (mullions_h + 1))
        local_box(-hw, hw, 0.02, 0.065, v - bar, v + bar, MAT_INK, c_dark, c_dark)


def add_heraldic_shield(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    normal: Vector,
    half_w: float,
    half_h: float,
    mat_outer: int,
    mat_inner: int,
) -> None:
    """Crisp pentagonal civic heraldic shield crest oriented along `normal`."""
    n = normal.normalized()
    up = Vector((0.0, 0.0, 1.0))
    right = up.cross(n).normalized()

    def build_layer(hw: float, hh: float, d0: float, d1: float, mat_idx: int, col) -> None:
        outline = [
            (-hw, hh),
            (hw, hh),
            (hw * 0.92, -hh * 0.15),
            (0.0, -hh),
            (-hw * 0.92, -hh * 0.15),
        ]
        front = [center + right * u + up * v + n * d1 for u, v in outline]
        back = [center + right * u + up * v + n * d0 for u, v in outline]
        c_f = center + n * d1
        for i in range(len(outline)):
            j = (i + 1) % len(outline)
            add_face(bm, uv_layer, col_layer, [c_f, front[i], front[j]], mat_idx, [col] * 3, n)
            edge_dir = (front[j] - front[i]).cross(n)
            add_face(bm, uv_layer, col_layer, [back[i], back[j], front[j], front[i]], mat_idx, [col] * 4, edge_dir)

    build_layer(half_w, half_h, 0.0, 0.065, mat_outer, ao_col(0.96, 0.0))
    build_layer(half_w * 0.72, half_h * 0.72, 0.06, 0.105, mat_inner, ao_col(1.0, 0.0))


def add_carved_eave_bracket(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y_wall: float,
    y_tip: float,
    z_bot: float,
    z_top: float,
    axis: str,
) -> None:
    """Two-step tapered alpine oak eave corbel bracket."""
    c_b = ao_col(0.75, 0.06)
    c_m = ao_col(0.84, 0.04)
    c_t = ao_col(0.93, 0.02)
    z_mid = z_bot + (z_top - z_bot) * 0.48
    if axis == "y":
        y_mid = y_wall + (y_tip - y_wall) * 0.56
        # Upper full-projection rafter tail
        add_box(bm, uv_layer, col_layer, x0, x1, min(y_wall, y_tip), max(y_wall, y_tip), z_mid, z_top, MAT_WOOD, c_m, c_t)
        # Lower tapered corbel heel
        add_frustum(
            bm, uv_layer, col_layer,
            x0 + 0.015, x1 - 0.015, min(y_wall, y_wall + (y_tip - y_wall) * 0.18), max(y_wall, y_wall + (y_tip - y_wall) * 0.18), z_bot,
            x0, x1, min(y_wall, y_mid), max(y_wall, y_mid), z_mid,
            MAT_WOOD, c_b, c_m, cap_top=False, cap_bot=True,
        )
    else:
        # Side eaves: y_wall/y_tip act as x_wall/x_tip, x0/x1 act as y0/y1
        x_wall, x_tip = y_wall, y_tip
        y0, y1 = x0, x1
        x_mid = x_wall + (x_tip - x_wall) * 0.56
        add_box(bm, uv_layer, col_layer, min(x_wall, x_tip), max(x_wall, x_tip), y0, y1, z_mid, z_top, MAT_WOOD, c_m, c_t)
        add_frustum(
            bm, uv_layer, col_layer,
            min(x_wall, x_wall + (x_tip - x_wall) * 0.18), max(x_wall, x_wall + (x_tip - x_wall) * 0.18), y0 + 0.015, y1 - 0.015, z_bot,
            min(x_wall, x_mid), max(x_wall, x_mid), y0, y1, z_mid,
            MAT_WOOD, c_b, c_m, cap_top=False, cap_bot=True,
        )


def add_clock_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    normal: Vector,
    radius: float,
) -> None:
    """Circular brass/gold clock face with forged-iron bezel, all 12 crisp hour
    tick marks, and bold 10:10 clock hands oriented along `normal`."""
    n = normal.normalized()
    up = Vector((0.0, 0.0, 1.0))
    right = up.cross(n).normalized()

    # Outer forged-iron bezel ring
    add_cylinder_axis(
        bm, uv_layer, col_layer,
        center + n * 0.04, n, radius * 1.12, 0.09, 16,
        MAT_INK, ao_col(0.84, 0.04), ao_col(0.96, 0.0),
    )
    # Warm brass/gold circular dial face
    add_cylinder_axis(
        bm, uv_layer, col_layer,
        center + n * 0.068, n, radius, 0.06, 16,
        MAT_BRASS, ao_col(0.94, 0.0), ao_col(1.0, 0.0),
    )

    # All 12 crisp hour tick marks (bold cardinal ticks at 12, 3, 6, 9; slender intermediate ticks)
    c_tick = ao_col(0.92, 0.02)
    for h_idx in range(12):
        deg = h_idx * 30.0
        rad = math.radians(deg)
        dir_v = up * math.cos(rad) + right * math.sin(rad)
        perp_v = up * (-math.sin(rad)) + right * math.cos(rad)
        is_card = (h_idx % 3 == 0)
        r_in = radius * (0.70 if is_card else 0.77)
        r_out = radius * 0.93
        hw = radius * (0.052 if is_card else 0.028)
        p_in = center + n * 0.102 + dir_v * r_in
        p_out = center + n * 0.102 + dir_v * r_out
        add_face(
            bm, uv_layer, col_layer,
            [p_in - perp_v * hw, p_in + perp_v * hw, p_out + perp_v * hw, p_out - perp_v * hw],
            MAT_INK, [c_tick] * 4, n,
        )

    def hand_bar(angle_deg: float, length: float, width: float, d_off: float) -> None:
        rad = math.radians(angle_deg)
        dir_v = up * math.cos(rad) + right * math.sin(rad)
        perp_v = up * (-math.sin(rad)) + right * math.cos(rad)
        p_base = center + n * d_off - dir_v * (radius * 0.14)
        p_tip = center + n * d_off + dir_v * length
        hw = width * 0.5
        t = 0.028
        b0 = p_base - perp_v * hw
        b1 = p_base + perp_v * hw
        t1 = p_tip + perp_v * (hw * 0.68)
        t0 = p_tip - perp_v * (hw * 0.68)
        f = n * t
        c = ao_col(0.94, 0.01)
        add_face(bm, uv_layer, col_layer, [b0 + f, b1 + f, t1 + f, t0 + f], MAT_INK, [c] * 4, n)
        add_face(bm, uv_layer, col_layer, [b0, b1, b1 + f, b0 + f], MAT_INK, [c] * 4, -dir_v)
        add_face(bm, uv_layer, col_layer, [b1, t1, t1 + f, b1 + f], MAT_INK, [c] * 4, perp_v)
        add_face(bm, uv_layer, col_layer, [t1, t0, t0 + f, t1 + f], MAT_INK, [c] * 4, dir_v)
        add_face(bm, uv_layer, col_layer, [t0, b0, b0 + f, t0 + f], MAT_INK, [c] * 4, -perp_v)

    # Classic 10:10 clock hands
    hand_bar(-55.0, radius * 0.56, radius * 0.13, 0.104)
    hand_bar(58.0, radius * 0.80, radius * 0.095, 0.114)

    # Center hub boss
    add_cylinder_axis(
        bm, uv_layer, col_layer,
        center + n * 0.134, n, radius * 0.11, 0.05, 8,
        MAT_INK, ao_col(0.90, 0.02), ao_col(0.99, 0.0),
    )


# ---------------------------------------------------------------------------
# Main Town Hall & Clocktower builder
# ---------------------------------------------------------------------------


def build_town_hall(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    bx = 5.20
    by = 4.20
    z_plinth_top = 0.55
    z_gf_top = 3.85
    z_belt_top = 4.14
    z_eave = 8.00
    z_ridge = 11.20

    # =========================================================================
    # 1. BURIED BATTERED GRANITE PLINTH (Z = -2.20 m to +0.55 m, closed cap)
    # =========================================================================
    # Lower buried skirt (Z = -2.20 -> 0.00) with ground-contact darkening
    add_frustum(
        bm, uv_layer, col_layer,
        -bx - 0.43, bx + 0.43, -by - 0.43, by + 0.43, FOOT_Z0,
        -bx - 0.21, bx + 0.21, -by - 0.21, by + 0.21, 0.00,
        MAT_STONE, ao_col(0.68, 0.08), ao_col(0.78, 0.06),
        cap_top=False, cap_bot=True,
    )
    # Above-ground battered granite plinth (Z = 0.00 -> 0.55)
    add_frustum(
        bm, uv_layer, col_layer,
        -bx - 0.21, bx + 0.21, -by - 0.21, by + 0.21, 0.00,
        -bx - 0.14, bx + 0.14, -by - 0.14, by + 0.14, z_plinth_top,
        MAT_STONE, ao_col(0.78, 0.06), ao_col(0.92, 0.02),
        cap_top=True, cap_bot=False,
    )
    # Beveled granite water-table ledge
    add_frustum(
        bm, uv_layer, col_layer,
        -bx - 0.19, bx + 0.19, -by - 0.19, by + 0.19, z_plinth_top,
        -bx - 0.05, bx + 0.05, -by - 0.05, by + 0.05, z_plinth_top + 0.18,
        MAT_STONE, ao_col(0.90, 0.02), ao_col(1.0, 0.0),
        cap_top=True, cap_bot=False,
    )

    # Broad civic entry steps in front of the 3-arch arcade (facing -Y)
    # Buried granite entry-step base (Z = -2.20 -> 0.00, closed bottom cap)
    add_box(bm, uv_layer, col_layer, -4.60, 4.60, -by - 0.55, -by - 0.12, FOOT_Z0, 0.00, MAT_STONE, ao_col(0.68, 0.08), ao_col(0.78, 0.06), skip_faces={"top"})
    add_box(bm, uv_layer, col_layer, -4.60, 4.60, -by - 0.55, -by - 0.12, 0.00, 0.18, MAT_STONE, ao_col(0.78, 0.06), ao_col(0.94, 0.01), skip_faces={"bottom"})
    add_box(bm, uv_layer, col_layer, -4.40, 4.40, -by - 0.38, -by - 0.10, 0.18, 0.37, MAT_STONE, ao_col(0.84, 0.04), ao_col(0.98, 0.0))
    add_box(bm, uv_layer, col_layer, -4.25, 4.25, -by - 0.22, -by + 0.05, 0.37, 0.55, MAT_STONE, ao_col(0.88, 0.03), ao_col(1.00, 0.0))
    # Flanking granite step cheek-walls with buried base to Z = -2.20 & chamfered caps
    for sx in (-1.0, 1.0):
        x0, x1 = min(sx * 4.35, sx * 4.78), max(sx * 4.35, sx * 4.78)
        add_box(bm, uv_layer, col_layer, x0, x1, -by - 0.58, -by - 0.05, FOOT_Z0, 0.00, MAT_STONE, ao_col(0.68, 0.08), ao_col(0.78, 0.06), skip_faces={"top"})
        add_box(bm, uv_layer, col_layer, x0, x1, -by - 0.58, -by - 0.05, 0.00, 0.68, MAT_STONE, ao_col(0.78, 0.06), ao_col(0.94, 0.02), skip_faces={"bottom"})
        add_frustum(
            bm, uv_layer, col_layer,
            x0 - 0.03, x1 + 0.03, -by - 0.61, -by - 0.02, 0.68,
            x0 + 0.02, x1 - 0.02, -by - 0.56, -by - 0.06, 0.78,
            MAT_STONE, ao_col(0.92, 0.02), ao_col(1.0, 0.0),
        )

    # =========================================================================
    # 2. GROUND-FLOOR DRESSED GRANITE MASS & 3-ARCH CIVIC ARCADE
    # =========================================================================
    y_arcade_back = -2.90
    y_pier_back = -by + 0.80

    # Solid rear/main ground-floor granite core behind the arcade loggia
    add_box(
        bm, uv_layer, col_layer,
        -bx, bx, y_arcade_back, by, z_plinth_top, z_gf_top,
        MAT_STONE, ao_col(0.78, 0.06), ao_col(0.92, 0.02),
    )

    # Arcade loggia ceiling slab (inset behind exterior facade planes; deep vault AO)
    add_box(
        bm, uv_layer, col_layer,
        -bx + 0.04, bx - 0.04, -by + 0.04, y_arcade_back, z_gf_top - 0.22, z_gf_top - 0.01,
        MAT_STONE, ao_col(0.68, 0.09), ao_col(0.84, 0.04),
    )

    # Side end-walls enclosing the left/right edges of the arcade loggia (strictly behind corner piers)
    for sx in (-1.0, 1.0):
        x_out = sx * bx
        x_in = sx * (bx - 0.90)
        add_box(
            bm, uv_layer, col_layer,
            min(x_out, x_in), max(x_out, x_in), y_pier_back, y_arcade_back, z_plinth_top, z_gf_top,
            MAT_STONE, ao_col(0.78, 0.06), ao_col(0.92, 0.02),
        )

    # Four stout dressed granite arcade piers along front facade
    bay_centers = (-2.90, 0.00, 2.90)
    half_span = 1.04
    pier_xs = [
        (-bx, -2.90 - half_span),
        (-2.90 + half_span, -half_span),
        (half_span, 2.90 - half_span),
        (2.90 + half_span, bx),
    ]
    z_spring = 2.38
    arch_rise = 0.98

    for px0, px1 in pier_xs:
        add_box(
            bm, uv_layer, col_layer,
            px0, px1, -by, y_pier_back, z_plinth_top, z_gf_top,
            MAT_STONE, ao_col(0.80, 0.05), ao_col(0.94, 0.02),
        )
        # Molded pier plinth base
        add_frustum(
            bm, uv_layer, col_layer,
            px0 - 0.08, px1 + 0.08, -by - 0.08, y_pier_back + 0.05, z_plinth_top,
            px0 - 0.04, px1 + 0.04, -by - 0.04, y_pier_back + 0.02, z_plinth_top + 0.34,
            MAT_STONE, ao_col(0.84, 0.04), ao_col(0.98, 0.0),
        )
        # Molded pier impost capital at arch springing
        add_frustum(
            bm, uv_layer, col_layer,
            px0 - 0.04, px1 + 0.04, -by - 0.04, y_pier_back + 0.02, z_spring - 0.18,
            px0 - 0.09, px1 + 0.09, -by - 0.09, y_pier_back + 0.06, z_spring + 0.03,
            MAT_STONE, ao_col(0.88, 0.03), ao_col(1.00, 0.0),
        )

    # Three vaulted stone arches with alternating voussoirs & stepped keystones
    for cx in bay_centers:
        add_arcade_arch_spandrel(
            bm, uv_layer, col_layer,
            cx=cx, half_span=half_span,
            y_front=-by, y_back=y_pier_back,
            z_spring=z_spring, z_top=z_gf_top,
            arch_rise=arch_rise,
            segs=8,
        )

    # Recessed vestibule interior features along y_arcade_back (-2.90):
    # Center bay: Stone surround frame + dark oak double doors + warm-lit fanlight transom
    add_box(bm, uv_layer, col_layer, -0.98, -0.82, y_arcade_back - 0.14, y_arcade_back + 0.02, z_plinth_top, 3.26, MAT_STONE, ao_col(0.82, 0.05), ao_col(0.96, 0.01))
    add_box(bm, uv_layer, col_layer, 0.82, 0.98, y_arcade_back - 0.14, y_arcade_back + 0.02, z_plinth_top, 3.26, MAT_STONE, ao_col(0.82, 0.05), ao_col(0.96, 0.01))
    add_box(bm, uv_layer, col_layer, -1.04, 1.04, y_arcade_back - 0.17, y_arcade_back + 0.02, 3.16, 3.34, MAT_STONE, ao_col(0.86, 0.03), ao_col(0.99, 0.0))

    add_box(bm, uv_layer, col_layer, -0.82, -0.025, y_arcade_back - 0.09, y_arcade_back, z_plinth_top, 2.66, MAT_WOOD, ao_col(0.76, 0.05), ao_col(0.92, 0.02))
    add_box(bm, uv_layer, col_layer, 0.025, 0.82, y_arcade_back - 0.09, y_arcade_back, z_plinth_top, 2.66, MAT_WOOD, ao_col(0.76, 0.05), ao_col(0.92, 0.02))
    add_box(bm, uv_layer, col_layer, -0.82, 0.82, y_arcade_back - 0.11, y_arcade_back, 2.64, 2.74, MAT_WOOD, ao_col(0.80, 0.04), ao_col(0.94, 0.01))
    for sx in (-0.14, 0.14):
        add_box(bm, uv_layer, col_layer, sx - 0.03, sx + 0.03, y_arcade_back - 0.15, y_arcade_back - 0.08, 1.48, 1.74, MAT_BRASS, ao_col(0.90, 0.0), ao_col(1.0, 0.0))
    add_box(bm, uv_layer, col_layer, -0.82, 0.82, y_arcade_back - 0.07, y_arcade_back, 2.74, 3.16, MAT_GLASS, ao_col(0.94, 0.0), ao_col(1.0, 0.0))

    for cx in (-2.90, 2.90):
        add_civic_window(
            bm, uv_layer, col_layer,
            center=Vector((cx, y_arcade_back, 2.05)),
            normal=Vector((0, -1, 0)),
            width=1.35, height=1.85,
            with_pediment=False, mullions_v=1, mullions_h=2,
        )

    # Multi-stepped chamfered stone stringcourse belt between ground and upper floor
    # Lower soffit flare (Z = 3.82 -> 3.94)
    add_frustum(
        bm, uv_layer, col_layer,
        -bx - 0.04, bx + 0.04, -by - 0.04, by + 0.04, z_gf_top - 0.03,
        -bx - 0.18, bx + 0.18, -by - 0.18, by + 0.18, z_gf_top + 0.09,
        MAT_STONE, ao_col(0.76, 0.06), ao_col(0.92, 0.02),
        cap_top=False, cap_bot=True,
    )
    # Proud cornice fascia band (Z = 3.94 -> 4.04)
    add_box(
        bm, uv_layer, col_layer,
        -bx - 0.18, bx + 0.18, -by - 0.18, by + 0.18, z_gf_top + 0.09, z_gf_top + 0.19,
        MAT_STONE, ao_col(0.92, 0.02), ao_col(0.99, 0.0),
        skip_faces={"top", "bottom"},
    )
    # Upper water-shed chamfer (Z = 4.04 -> 4.14)
    add_frustum(
        bm, uv_layer, col_layer,
        -bx - 0.18, bx + 0.18, -by - 0.18, by + 0.18, z_gf_top + 0.19,
        -bx - 0.03, bx + 0.03, -by - 0.03, by + 0.03, z_belt_top,
        MAT_STONE, ao_col(0.95, 0.01), ao_col(1.0, 0.0),
        cap_top=True, cap_bot=False,
    )

    # Ground-floor side & rear windows
    for sx in (-1.0, 1.0):
        for wy in (-1.35, 1.75):
            add_civic_window(
                bm, uv_layer, col_layer,
                center=Vector((sx * bx, wy, 2.25)),
                normal=Vector((sx, 0, 0)),
                width=1.25, height=1.75,
                with_pediment=False, mullions_v=1, mullions_h=2,
            )
    for cx in (-2.90, 2.90):
        add_civic_window(
            bm, uv_layer, col_layer,
            center=Vector((cx, by, 2.25)),
            normal=Vector((0, 1, 0)),
            width=1.25, height=1.75,
            with_pediment=False, mullions_v=1, mullions_h=2,
        )
    add_box(bm, uv_layer, col_layer, -0.72, 0.72, by - 0.04, by + 0.08, z_plinth_top, 2.85, MAT_WOOD, ao_col(0.76, 0.05), ao_col(0.90, 0.02))
    add_box(bm, uv_layer, col_layer, -0.88, 0.88, by - 0.02, by + 0.15, 2.85, 3.04, MAT_STONE, ao_col(0.88, 0.03), ao_col(0.99, 0.0))

    # =========================================================================
    # 3. UPPER CIVIC FLOOR (WARM CREAM-OCHRE STUCCO, QUOINS, BALCONY, CREST)
    # =========================================================================
    # Main upper stucco volume (smooth vertical AO with gentle under-eave darkening at top)
    add_box(
        bm, uv_layer, col_layer,
        -bx + 0.04, bx - 0.04, -by + 0.04, by - 0.04, z_belt_top, z_eave - 0.62,
        MAT_PLASTER, ao_col(0.90, 0.02), ao_col(0.99, 0.0),
        skip_faces={"top"},
    )
    # Sunlit ochre frieze band directly under eaves (with crisp under-eave shade)
    add_box(
        bm, uv_layer, col_layer,
        -bx - 0.01, bx + 0.01, -by - 0.01, by + 0.01, z_eave - 0.62, z_eave - 0.06,
        MAT_PLASTER, COL_OCHRE_T, COL_OCHRE_SHADE,
    )
    # Sunlit ochre central civic bay panel on front facade
    add_box(
        bm, uv_layer, col_layer,
        -1.56, 1.56, -by - 0.02, -by + 0.06, z_belt_top, z_eave - 0.62,
        MAT_PLASTER, COL_OCHRE_B, COL_OCHRE_T,
    )

    # Alternating dressed granite corner quoins on all 4 corners
    quoin_h = 0.415
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            for qi in range(8):
                qz0 = z_belt_top + qi * quoin_h
                qz1 = qz0 + quoin_h - 0.03
                long_x = (qi % 2 == 0)
                lx = 0.62 if long_x else 0.36
                ly = 0.36 if long_x else 0.62
                qx0 = sx * (bx + 0.05) - (lx if sx > 0 else 0.0)
                qx1 = qx0 + lx
                qy0 = sy * (by + 0.05) - (ly if sy > 0 else 0.0)
                qy1 = qy0 + ly
                c_b = ao_col(0.88 if long_x else 0.82, 0.03)
                c_t = ao_col(1.00 if long_x else 0.94, 0.0)
                add_box(bm, uv_layer, col_layer, qx0, qx1, qy0, qy1, qz0, qz1, MAT_STONE, c_b, c_t)

    # Upper-floor tall symmetrical mullioned windows
    for cx in (-2.90, 2.90):
        add_civic_window(
            bm, uv_layer, col_layer,
            center=Vector((cx, -by + 0.04, 5.82)),
            normal=Vector((0, -1, 0)),
            width=1.42, height=2.18,
            with_pediment=True, mullions_v=1, mullions_h=2,
        )
    # Central ceremonial balcony French doorway
    add_civic_window(
        bm, uv_layer, col_layer,
        center=Vector((0.0, -by + 0.02, 5.56)),
        normal=Vector((0, -1, 0)),
        width=1.60, height=2.36,
        with_pediment=True, mullions_v=1, mullions_h=3,
    )
    # Decorative heraldic civic shield crest centered in frieze above balcony doorway
    add_heraldic_shield(
        bm, uv_layer, col_layer,
        center=Vector((0.0, -by - 0.02, 7.56)),
        normal=Vector((0, -1, 0)),
        half_w=0.30, half_h=0.32,
        mat_outer=MAT_BRASS, mat_inner=MAT_EMBER,
    )

    for sx in (-1.0, 1.0):
        for wy in (-1.55, 1.55):
            add_civic_window(
                bm, uv_layer, col_layer,
                center=Vector((sx * (bx - 0.04), wy, 5.82)),
                normal=Vector((sx, 0, 0)),
                width=1.35, height=2.12,
                with_pediment=True, mullions_v=1, mullions_h=2,
            )
    for cx in (-2.90, 0.00, 2.90):
        add_civic_window(
            bm, uv_layer, col_layer,
            center=Vector((cx, by - 0.04, 5.82)),
            normal=Vector((0, 1, 0)),
            width=1.35, height=2.12,
            with_pediment=True, mullions_v=1, mullions_h=2,
        )

    # =========================================================================
    # 4. CENTRAL STONE-BALUSTRADED CEREMONIAL BALCONY
    # =========================================================================
    bal_hw = 1.82
    bal_y0 = -by - 0.54
    bal_y1 = -by + 0.08
    z_bal_bot = 3.88
    z_bal_top = 4.14
    z_rail_top = 5.08

    add_box(bm, uv_layer, col_layer, -bal_hw, bal_hw, bal_y0, bal_y1, z_bal_bot, z_bal_top, MAT_STONE, ao_col(0.86, 0.04), ao_col(1.0, 0.0))
    for bx_c in (-1.45, -0.52, 0.52, 1.45):
        add_frustum(
            bm, uv_layer, col_layer,
            bx_c - 0.11, bx_c + 0.11, -by - 0.16, -by + 0.02, z_bal_bot - 0.44,
            bx_c - 0.13, bx_c + 0.13, bal_y0 + 0.05, -by + 0.02, z_bal_bot,
            MAT_STONE, ao_col(0.76, 0.06), ao_col(0.95, 0.01),
        )
    for px in (-bal_hw + 0.14, 0.0, bal_hw - 0.14):
        add_box(bm, uv_layer, col_layer, px - 0.14, px + 0.14, bal_y0, bal_y0 + 0.28, z_bal_top, z_rail_top + 0.04, MAT_STONE, ao_col(0.88, 0.03), ao_col(1.0, 0.0))
    for run in (-1, 1):
        for k in range(4):
            bx_u = run * (0.36 + k * 0.34)
            add_box(bm, uv_layer, col_layer, bx_u - 0.065, bx_u + 0.065, bal_y0 + 0.06, bal_y0 + 0.20, z_bal_top, z_rail_top - 0.10, MAT_STONE, ao_col(0.86, 0.03), ao_col(0.99, 0.0))
    for sx in (-1.0, 1.0):
        px = sx * (bal_hw - 0.14)
        add_box(bm, uv_layer, col_layer, px - 0.07, px + 0.07, bal_y0 + 0.34, bal_y0 + 0.48, z_bal_top, z_rail_top - 0.10, MAT_STONE, ao_col(0.86, 0.03), ao_col(0.99, 0.0))
    add_box(bm, uv_layer, col_layer, -bal_hw - 0.04, bal_hw + 0.04, bal_y0 - 0.04, bal_y0 + 0.30, z_rail_top - 0.11, z_rail_top, MAT_STONE, ao_col(0.90, 0.02), ao_col(1.0, 0.0))
    for sx in (-1.0, 1.0):
        px = sx * (bal_hw - 0.14)
        add_box(bm, uv_layer, col_layer, px - 0.16, px + 0.16, bal_y0 + 0.26, -by + 0.04, z_rail_top - 0.11, z_rail_top, MAT_STONE, ao_col(0.90, 0.02), ao_col(1.0, 0.0))

    # Civic ember bannerette draped from central balcony pedestal + brass heraldic shield
    add_box(bm, uv_layer, col_layer, -0.36, 0.36, bal_y0 - 0.07, bal_y0 + 0.01, z_bal_bot + 0.02, z_rail_top - 0.12, MAT_EMBER, ao_col(0.88, 0.02), ao_col(1.0, 0.0))
    add_heraldic_shield(
        bm, uv_layer, col_layer,
        center=Vector((0.0, bal_y0 - 0.07, 4.46)),
        normal=Vector((0, -1, 0)),
        half_w=0.22, half_h=0.26,
        mat_outer=MAT_BRASS, mat_inner=MAT_INK,
    )

    # =========================================================================
    # 5. STEEPLY PITCHED HIPPED SLATE ROOF WITH CARVED EAVE BRACKETS
    # =========================================================================
    eave_ov = 0.55
    rx = bx + eave_ov   # 5.75 m -> 11.50 m total width
    ry = by + eave_ov   # 4.75 m -> 9.50 m total depth
    ridge_hx = 2.45
    ridge_hy = 0.12

    # Timber eaves soffit & fascia collar
    add_box(bm, uv_layer, col_layer, -rx, rx, -ry, ry, z_eave - 0.16, z_eave + 0.08, MAT_WOOD, ao_col(0.76, 0.06), ao_col(0.93, 0.02))

    # Carved two-step alpine timber eave corbel brackets around all 4 sides
    for x_b in (-4.6, -3.45, -2.3, -1.15, 0.0, 1.15, 2.3, 3.45, 4.6):
        for sy in (-1.0, 1.0):
            add_carved_eave_bracket(
                bm, uv_layer, col_layer,
                x_b - 0.09, x_b + 0.09, sy * by, sy * (ry - 0.06),
                z_eave - 0.44, z_eave - 0.15, axis="y",
            )
    for y_b in (-3.3, -1.65, 0.0, 1.65, 3.3):
        for sx in (-1.0, 1.0):
            add_carved_eave_bracket(
                bm, uv_layer, col_layer,
                y_b - 0.09, y_b + 0.09, sx * bx, sx * (rx - 0.06),
                z_eave - 0.44, z_eave - 0.15, axis="x",
            )

    # Main hipped slate roof
    add_frustum(
        bm, uv_layer, col_layer,
        -rx, rx, -ry, ry, z_eave + 0.06,
        -ridge_hx, ridge_hx, -ridge_hy, ridge_hy, z_ridge,
        MAT_SLATE, ao_col(0.84, 0.04), ao_col(1.00, 0.0),
        cap_top=True, cap_bot=False,
    )
    # Raised dressed stone ridge cap beam
    add_frustum(
        bm, uv_layer, col_layer,
        -ridge_hx - 0.08, ridge_hx + 0.08, -0.17, 0.17, z_ridge - 0.04,
        -ridge_hx - 0.03, ridge_hx + 0.03, -0.10, 0.10, z_ridge + 0.16,
        MAT_STONE, ao_col(0.90, 0.02), ao_col(1.0, 0.0),
    )

    # Two symmetrical crisp front slate roof dormers
    for dx in (-3.00, 3.00):
        dy_front, dy_back = -3.35, -1.65
        dz0, dz1 = 8.85, 10.05
        add_box(bm, uv_layer, col_layer, dx - 0.62, dx + 0.62, dy_front, dy_back, dz0, dz1, MAT_PLASTER, ao_col(0.88, 0.03), ao_col(0.99, 0.0))
        add_civic_window(
            bm, uv_layer, col_layer,
            center=Vector((dx, dy_front, dz0 + 0.60)),
            normal=Vector((0, -1, 0)),
            width=0.72, height=0.82,
            with_pediment=False, mullions_v=1, mullions_h=1,
        )
        add_frustum(
            bm, uv_layer, col_layer,
            dx - 0.80, dx + 0.80, dy_front - 0.22, dy_back + 0.10, dz1 - 0.02,
            dx - 0.08, dx + 0.08, dy_front + 0.35, dy_back + 0.10, dz1 + 0.58,
            MAT_SLATE, ao_col(0.85, 0.04), ao_col(1.0, 0.0),
        )

    # Stout granite chimney with multi-tier chamfered crown & recessed dark flue
    add_box(bm, uv_layer, col_layer, 2.75, 3.65, 1.45, 2.35, 8.80, 11.35, MAT_STONE, ao_col(0.82, 0.05), ao_col(0.96, 0.01))
    add_frustum(
        bm, uv_layer, col_layer,
        2.72, 3.68, 1.42, 2.38, 11.35,
        2.61, 3.79, 1.31, 2.49, 11.54,
        MAT_STONE, ao_col(0.88, 0.03), ao_col(1.0, 0.0),
        cap_top=False, cap_bot=True,
    )
    add_frustum(
        bm, uv_layer, col_layer,
        2.61, 3.79, 1.31, 2.49, 11.54,
        2.74, 3.66, 1.44, 2.36, 11.72,
        MAT_STONE, ao_col(0.95, 0.01), ao_col(1.0, 0.0),
        cap_top=True, cap_bot=False,
    )
    add_box(bm, uv_layer, col_layer, 2.94, 3.46, 1.64, 2.16, 11.71, 11.76, MAT_INK, ao_col(0.76, 0.04), ao_col(0.84, 0.02))

    # =========================================================================
    # 6. CENTRAL SQUARE CLOCKTOWER CUPOLA & STEEP VERDIGRIS COPPER SPIRE
    # =========================================================================
    # Slate base pedestal embedded cleanly into hipped roof (Z = 10.10 -> 11.45)
    add_frustum(
        bm, uv_layer, col_layer,
        -1.46, 1.46, -1.46, 1.46, 10.10,
        -1.18, 1.18, -1.18, 1.18, 11.45,
        MAT_SLATE, ao_col(0.84, 0.04), ao_col(0.98, 0.01),
        cap_top=True, cap_bot=False,
    )
    # Chamfered oak collar moulding
    add_frustum(
        bm, uv_layer, col_layer,
        -1.32, 1.32, -1.32, 1.32, 11.40,
        -1.24, 1.24, -1.24, 1.24, 11.58,
        MAT_WOOD, ao_col(0.84, 0.04), ao_col(0.97, 0.01),
    )

    # Square timber-and-plaster clock stage (Z = 11.58 -> 13.38)
    cw = 1.06
    z_clk_bot = 11.58
    z_clk_top = 13.38
    add_box(bm, uv_layer, col_layer, -cw, cw, -cw, cw, z_clk_bot, z_clk_top, MAT_PLASTER, COL_OCHRE_B, COL_OCHRE_T)

    # Chunky alpine oak corner posts & transom beams
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            add_box(
                bm, uv_layer, col_layer,
                sx * cw - 0.13, sx * cw + 0.13, sy * cw - 0.13, sy * cw + 0.13,
                z_clk_bot, z_clk_top + 0.30,
                MAT_WOOD, ao_col(0.82, 0.04), ao_col(0.96, 0.01),
            )
    add_box(bm, uv_layer, col_layer, -cw - 0.15, cw + 0.15, -cw - 0.15, cw + 0.15, z_clk_top - 0.08, z_clk_top + 0.06, MAT_WOOD, ao_col(0.84, 0.03), ao_col(0.98, 0.0))

    # Recessed dark-louvered belfry lantern collar
    add_box(bm, uv_layer, col_layer, -cw + 0.10, cw - 0.10, -cw + 0.10, cw - 0.10, z_clk_top + 0.04, 13.68, MAT_INK, ao_col(0.76, 0.05), ao_col(0.90, 0.02))

    # All 4 circular brass clock faces with 12-hour tick marks & bold 10:10 hands
    z_clk_mid = 0.5 * (z_clk_bot + z_clk_top) - 0.02
    clk_radius = 0.65
    for c_pos, c_norm in (
        (Vector((0.0, -cw, z_clk_mid)), Vector((0.0, -1.0, 0.0))),
        (Vector((0.0,  cw, z_clk_mid)), Vector((0.0,  1.0, 0.0))),
        (Vector((-cw, 0.0, z_clk_mid)), Vector((-1.0, 0.0, 0.0))),
        (Vector(( cw, 0.0, z_clk_mid)), Vector(( 1.0, 0.0, 0.0))),
    ):
        add_clock_face(bm, uv_layer, col_layer, c_pos, c_norm, clk_radius)

    # Cupola overhanging eaves collar
    add_frustum(
        bm, uv_layer, col_layer,
        -1.38, 1.38, -1.38, 1.38, 13.64,
        -1.30, 1.30, -1.30, 1.30, 13.80,
        MAT_WOOD, ao_col(0.82, 0.04), ao_col(0.97, 0.01),
    )

    # Steep bell-cast standing-seam verdigris copper pyramidal spire
    add_frustum(
        bm, uv_layer, col_layer,
        -1.34, 1.34, -1.34, 1.34, 13.78,
        -0.84, 0.84, -0.84, 0.84, 14.32,
        MAT_COPPER, ao_col(0.88, 0.03), ao_col(0.97, 0.01),
        cap_top=False, cap_bot=False,
    )
    add_pyramid(
        bm, uv_layer, col_layer,
        -0.84, 0.84, -0.84, 0.84, 14.32,
        Vector((0.0, 0.0, 15.96)),
        MAT_COPPER, ao_col(0.92, 0.02), ao_col(1.0, 0.0),
        cap_bot=False,
    )

    # Turned brass spire finial orb & weathervane pennant reaching Z = 16.50 m
    add_octa_orb(bm, uv_layer, col_layer, Vector((0.0, 0.0, 16.00)), 0.15, MAT_BRASS, ao_col(0.90, 0.01), ao_col(1.0, 0.0))
    add_cylinder_axis(bm, uv_layer, col_layer, Vector((0.0, 0.0, 16.25)), Vector((0, 0, 1)), 0.035, 0.50, 8, MAT_BRASS, ao_col(0.92, 0.0), ao_col(1.0, 0.0))
    add_box(bm, uv_layer, col_layer, -0.02, 0.34, -0.02, 0.02, 16.22, 16.38, MAT_BRASS, ao_col(0.94, 0.0), ao_col(1.0, 0.0))

    # Finalize mesh with default smooth shading + 46° EDGE_SPLIT modifier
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

    # Rewrite image URIs cleanly to ../textures/town_hall_*.png & remove any stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "plaster" in raw:
            tname = "town_hall_plaster.png"
        elif "roof" in raw:
            tname = "town_hall_roof.png"
        elif "copper" in raw:
            tname = "town_hall_copper.png"
        elif "wood" in raw:
            tname = "town_hall_wood.png"
        else:
            tname = "town_hall_stone.png"
        img["uri"] = f"../textures/{tname}"
        img["name"] = tname
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in SOLID_ACCENTS:
            pbr["baseColorFactor"] = list(hex_lin_rgba(SOLID_ACCENTS[mname]))
        else:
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

    for img in doc.get("images", []):
        uri = img.get("uri", "")
        assert uri.startswith("../textures/town_hall_"), f"unexpected image uri '{uri}'"
        tex_file = os.path.normpath(os.path.join(MODELS_DIR, uri))
        assert os.path.isfile(tex_file), f"missing texture file '{tex_file}'"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    total_tris = 0
    min_c0 = math.inf
    max_r = 0.0

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"
            assert "COLOR_0" in attrs, "missing COLOR_0"
            assert "COLOR_1" not in attrs, "unexpected COLOR_1"
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            idx = _read_accessor(doc, blob, prim["indices"])
            total_tris += len(idx) // 3
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
                max_r = max(max_r, math.hypot(p[0], p[2]))
            cols = _read_accessor(doc, blob, attrs["COLOR_0"])
            for c in cols:
                min_c0 = min(min_c0, c[0], c[1], c[2])

    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "footprint_radius": max_r,
        "tris": total_tris,
        "min_color0_lin": min_c0,
        "materials": len(doc.get("materials", [])),
        "images": [img["uri"] for img in doc.get("images", [])],
    }


# ---------------------------------------------------------------------------
# 3-panel final preview sheet (Front 3/4 + Rear/Side 3/4 + 10° plaza slope)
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


def render_final_preview(obj: bpy.types.Object) -> str:
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    # 3-panel side-by-side:
    # Panel 1 (Left):   Front 3/4 hero (arcade, balcony, crest, clocktower & spire)
    # Panel 2 (Middle): Rear/Side 3/4 (side/rear windows, chimney, hipped slate roof)
    # Panel 3 (Right):  10° town plaza slope-grounding test (buried -2.20 m granite plinth)
    placements = [
        (obj, -16.2, -30.0, "front34"),
        (obj,   0.0, 138.0, "rear34"),
        (obj,  16.8, -22.0, "slope10"),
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

    # Translucent Z = 0 datum plane under Panels 1 & 2
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-8.1, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (31.0, 16.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("GroundDatum", (0.28, 0.42, 0.24, 1.0), alpha=0.42))
    created.append(gplane)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-8.1, -7.95, 0.0))
    dline = bpy.context.active_object
    dline.scale = (31.0, 0.08, 0.08)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95))
    created.append(dline)

    # 10-degree town plaza slope grounding slab under Panel 3
    # Top surface crosses Z = -0.50 at center (16.8, 0.0):
    # uphill arches stay clear above ground while downhill -2.20 m plinth stays buried.
    slope_deg = 10.0
    slope_rad = math.radians(slope_deg)
    slab_h = 3.6
    slab_z = -0.50 - (slab_h * 0.5) / math.cos(slope_rad)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(16.8, 0.0, slab_z))
    slope_blk = bpy.context.active_object
    slope_blk.scale = (16.5, 14.5, slab_h)
    slope_blk.rotation_euler = (0.0, slope_rad, 0.0)
    slope_blk.data.materials.append(_make_simple_mat("SlopeTerrain10", (0.30, 0.44, 0.24, 1.0), alpha=1.0))
    created.append(slope_blk)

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
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.48, 0.62, 0.74, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.7
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-28))

    bpy.ops.object.light_add(type="AREA", location=(18.0, -34.0, 16.0))
    fill = bpy.context.active_object
    fill.data.energy = 1400.0
    fill.data.size = 28.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(70), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.08
    height = span.z * 1.24
    vis_h = width * scene.render.resolution_y / scene.render.resolution_x
    if vis_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 220.0
    _aim_camera(cam, centre + Vector((0.0, -(span.y * 0.5 + 58.0), span.z * 0.50)), centre + Vector((0.0, 0.0, 0.25)))
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 36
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
    tex_paths = generate_textures()
    mats = make_materials(tex_paths)
    obj = build_town_hall(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_town_hall Pass 2 Final Summary ===")
    print(f"glTF:       {gltf_path}")
    print(f"Preview:    {preview_path}")
    print(f"Textures:   {', '.join(stats['images'])}")
    print("Facing:     Blender -Y -> glTF +Z (matches pp_house_1 / pp_house_2)")
    print(f"AABB min:   X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m (glTF Y-up)")
    print(f"AABB max:   X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m (glTF Y-up)")
    print(f"Size:       W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"FootprintR: {stats['footprint_radius']:.3f} m")
    print(f"Buried:     glTF Y = {mn[1]:.3f} m (target -2.200 m)")
    print(f"Triangles:  {stats['tris']}")
    print(f"Materials:  {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"Min COLOR_0 linear: {stats['min_color0_lin']:.4f} (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
