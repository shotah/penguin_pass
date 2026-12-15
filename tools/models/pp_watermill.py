# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (Details, Seamless Textures & Final Polish) for `pp_watermill`.

Iconic riverside stone-and-timber watermill for Millbrook Crossing, seated on
the riverbank next to Bridge #1, matching the Alpine Village palette
(`docs/alpine-village.md`) and Blender-to-Godot contract (`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Main road/yard facade faces Blender `-Y` (glTF `+Z`), matching `pp_house_1`/`pp_house_2`.
- Giant 4.40 m diameter oak overshot waterwheel mounted prominently on the right
  side (`+X`) over a recessed stone millrace channel, fed by a raised wooden
  water flume with stylized matte turquoise water pouring onto the upper buckets.
- Footprint: ~10.6 m wide (X, including wheel & millrace) x ~8.6 m deep (Y),
  ~9.3 m tall above Z = 0.0.
- Deep buried riverbank foundation: heavy battered granite river-wall foundation
  extending cleanly down to Z = -2.50 m (closed bottom cap) so it seats solidly
  into a steep 35 deg riverbank (`origin_at_base: false`, `lift_m: 0.0`).
- Four 512x512 seamless matte procedural textures (`watermill_stone.png`,
  `watermill_plaster.png`, `watermill_wood.png`, `watermill_roof.png`), strict
  OPAQUE matte PBR (`roughness = 0.96`, `metallic = 0.0`, `specularFactor = 0.0`,
  `doubleSided = false`), default smooth shading + 46 deg EDGE_SPLIT creases,
  and continuous linear COLOR_0 >= 0.27.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_watermill.py"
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

ASSET_ID = "pp_watermill"
FOOT_Z0 = -2.50
WHEEL_RADIUS = 2.20  # 4.40 m diameter hero waterwheel
WHEEL_CX = 3.00
WHEEL_CY = 0.00
WHEEL_CZ = 2.15


# ---------------------------------------------------------------------------
# Colour & deterministic periodic noise helpers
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


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(v: float, cool: float = 0.0, warm: float = 0.0) -> tuple[float, float, float, float]:
    """Safe sRGB vertex AO colour (kept >= 0.62 sRGB -> linear >= 0.34 > 0.27)."""
    v = max(0.62, min(1.0, v))
    return (
        clamp01(v - cool * 0.04 + warm * 0.03),
        clamp01(v - cool * 0.01 + warm * 0.01),
        clamp01(v + cool * 0.03 - warm * 0.02),
        1.0,
    )


def _fract(x: float) -> float:
    return x - math.floor(x)


def _hash2(x: int, y: int, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def _vnoise(u: float, v: float, px: int, py: int, seed: float) -> float:
    x = u * px
    y = v * py
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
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
    val = 0.0
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        val += amp * _vnoise(u, v, fx, fy, seed + o * 13.7)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


# ---------------------------------------------------------------------------
# 512x512 Seamless Procedural Matte Textures (watermill_*.png)
# ---------------------------------------------------------------------------


def _paint_png(filename: str, size: int, pixel_fn) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    img = bpy.data.images.new(filename, size, size, alpha=False)
    buf = [0.0] * (size * size * 4)
    min_lum = 1.0
    max_lum = 0.0
    sum_lum = 0.0
    for y in range(size):
        v = y / size
        for x in range(size):
            u = x / size
            r, g, b = pixel_fn(u, v)
            r, g, b = clamp01(r), clamp01(g), clamp01(b)
            lum = srgb_lum((r, g, b))
            min_lum = min(min_lum, lum)
            max_lum = max(max_lum, lum)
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
    """Generate four 512x512 seamless matte painterly textures (`watermill_*.png`)."""
    size = 512

    # 1) watermill_stone.png — River-weathered granite ashlar courses (#7A838E - #98A2AD)
    base_stone = hex_srgb(0x86909B)
    row_cuts = (
        (0.00, 0.28, 0.54, 0.79, 1.00),
        (0.00, 0.19, 0.47, 0.72, 1.00),
        (0.00, 0.31, 0.58, 0.84, 1.00),
        (0.00, 0.16, 0.42, 0.73, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        wob_v = (_fbm(u, v, 4, 4, 2, 3.1) - 0.5) * 0.015
        wob_u = (_fbm(u, v, 4, 4, 2, 8.4) - 0.5) * 0.012
        vv = (v + wob_v) % 1.0
        uu = (u + wob_u) % 1.0

        row = int(vv * rows) % rows
        v_loc = (vv * rows) % 1.0
        cuts = row_cuts[row]
        col = 0
        u0, u1 = 0.0, 1.0
        for ci in range(len(cuts) - 1):
            if cuts[ci] <= uu < cuts[ci + 1]:
                col = ci
                u0, u1 = cuts[ci], cuts[ci + 1]
                break

        h_blk = _hash2(col, row, 2.3)
        h_cool = _hash2(col + 17, row + 5, 4.1)
        h_moss = _hash2(col + 31, row + 11, 7.9)

        tone = 0.88 + 0.22 * h_blk
        cool = (h_cool - 0.5) * 0.045
        # Faint alpine river-moss mineral tint on select blocks
        moss = 0.022 if h_moss > 0.74 else 0.0

        n_broad = _fbm(u, v, 5, 5, 3, 5.2)
        n_facet = _fbm(u, v, 10, 10, 2, 13.7)
        grain = 0.92 + 0.11 * n_broad + 0.04 * (n_facet - 0.5)

        bevel = 1.0 + 0.06 * clamp01((v_loc - 0.83) / 0.12) - 0.065 * clamp01((0.14 - v_loc) / 0.11)

        edge_v = min(v_loc, 1.0 - v_loc)
        edge_u = min(uu - u0, u1 - uu) * rows
        mortar_w = 0.052
        m_fac = min(clamp01(edge_v / mortar_w), clamp01(edge_u / mortar_w))
        m_smooth = m_fac * m_fac * (3.0 - 2.0 * m_fac)

        sr = (base_stone[0] - cool * 0.4 - moss * 0.5) * tone * grain * bevel
        sg = (base_stone[1] + moss * 0.65) * tone * grain * bevel
        sb = (base_stone[2] + cool - moss * 0.35) * tone * grain * bevel

        mr, mg, mb = 0.33, 0.38, 0.43
        r = mr + (sr - mr) * m_smooth
        g = mg + (sg - mg) * m_smooth
        b = mb + (sb - mb) * m_smooth
        return (r, g, b)

    # 2) watermill_plaster.png — Warm cream hand-troweled lime plaster (#EFE6D4 - #E5D6BC)
    base_plaster = hex_srgb(0xDFD4BE)

    def plaster_px(u: float, v: float) -> tuple[float, float, float]:
        broad = _fbm(u, v, 4, 4, 3, 19.3) - 0.5
        trowel = _fbm(u, v, 8, 5, 2, 27.1) - 0.5
        fine = _fbm(u, v, 16, 16, 2, 33.7) - 0.5
        delta = broad * 0.065 + trowel * 0.035 + fine * 0.018
        r = base_plaster[0] + delta + broad * 0.012
        g = base_plaster[1] + delta + trowel * 0.004
        b = base_plaster[2] + delta - broad * 0.012
        return (r, g, b)

    # 3) watermill_wood.png — Rich weathered wet-oak timber grain (#7C5334 - #9E6D44)
    base_wood = hex_srgb(0x8B5E3C)

    def wood_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 6
        p_idx = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h_p = _hash2(p_idx, 3, 9.7)
        tone = 0.89 + 0.20 * h_p

        # Stretched longitudinal oak grain along V
        warp = (_fbm(u, v, 4, 2, 2, 41.2) - 0.5) * 0.08
        grain_n = _fbm((u + warp) % 1.0, v, 18, 3, 3, 53.8)
        rings = 0.5 + 0.5 * math.sin((u * planks * 3.2 + grain_n * 2.4) * math.pi * 2.0)
        fiber = 0.90 + 0.14 * grain_n + 0.05 * rings

        # Subtle plank seam bevel
        edge_u = min(u_loc, 1.0 - u_loc)
        seam = clamp01(edge_u / 0.048)
        seam_s = seam * seam * (3.0 - 2.0 * seam)
        seam_mul = 0.68 + 0.32 * seam_s

        r = base_wood[0] * tone * fiber * seam_mul
        g = base_wood[1] * tone * fiber * seam_mul
        b = base_wood[2] * tone * fiber * seam_mul
        return (r, g, b)

    # 4) watermill_roof.png — Warm terracotta clay tile courses (#B0573E - #C66C4F)
    base_roof = hex_srgb(0xB95E44)

    def roof_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 8
        cols = 10
        row = int(v * rows) % rows
        v_loc = (v * rows) % 1.0
        u_shift = (u + (0.5 / cols if row % 2 == 1 else 0.0)) % 1.0
        col = int(u_shift * cols) % cols
        u_loc = (u_shift * cols) % 1.0

        h_tile = _hash2(col, row, 61.5)
        h_warm = _hash2(col + 19, row + 7, 73.1)
        tone = 0.87 + 0.24 * h_tile
        warm_shift = (h_warm - 0.5) * 0.04

        # Curved terracotta barrel-tile shading across u_loc + overlap lip shadow at v_loc = 0
        arch = math.sin(u_loc * math.pi)
        curve_shade = 0.88 + 0.18 * arch
        lip_shadow = 0.72 + 0.28 * clamp01(v_loc / 0.16)
        top_hi = 1.0 + 0.05 * clamp01((v_loc - 0.78) / 0.18)
        n_clay = (_fbm(u, v, 8, 8, 2, 88.4) - 0.5) * 0.055

        mul = tone * curve_shade * lip_shadow * top_hi
        r = base_roof[0] * mul + warm_shift + n_clay
        g = base_roof[1] * mul + warm_shift * 0.45 + n_clay * 0.7
        b = base_roof[2] * mul - warm_shift * 0.25 + n_clay * 0.5
        return (r, g, b)

    return {
        "stone": _paint_png("watermill_stone.png", size, stone_px),
        "plaster": _paint_png("watermill_plaster.png", size, plaster_px),
        "wood": _paint_png("watermill_wood.png", size, wood_px),
        "roof": _paint_png("watermill_roof.png", size, roof_px),
    }


# ---------------------------------------------------------------------------
# Materials (4 seamless textured PBR + crisp solid matte accents)
# ---------------------------------------------------------------------------

MAT_STONE = 0
MAT_PLASTER = 1
MAT_WOOD = 2
MAT_ROOF = 3
MAT_IRON = 4
MAT_GLASS = 5
MAT_GREEN = 6
MAT_WATER = 7
MAT_FOAM = 8
MAT_SACK = 9

SOLID_ACCENTS: list[tuple[str, int]] = [
    ("IronForged", 0x2B3950),    # 4: forged iron hub/axle/straps/hoops (luma >= 0.18)
    ("GlassWarm", 0xF4D484),     # 5: warm sunlit mill window panes
    ("ShutterGreen", 0x3E786B),  # 6: alpine-green loft shutters
    ("RiverWater", 0x4B93A8),    # 7: stylized matte turquoise river water
    ("WaterFoam", 0xC7E4EC),     # 8: stylized matte plunge & millrace foam
    ("FlourSack", 0xDECBA8),     # 9: warm linen flour sacks
]


def _make_textured_mat(name: str, tex_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")

    tex = nodes.new(type="ShaderNodeTexImage")
    img = bpy.data.images.load(tex_path, check_existing=True)
    img.colorspace_settings.name = "sRGB"
    tex.image = img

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


def _make_solid_mat(name: str, hex_val: int) -> bpy.types.Material:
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
    mats = [
        _make_textured_mat("StoneGranite", tex_paths["stone"]),
        _make_textured_mat("PlasterCream", tex_paths["plaster"]),
        _make_textured_mat("TimberOak", tex_paths["wood"]),
        _make_textured_mat("RoofTerracotta", tex_paths["roof"]),
    ]
    for name, hex_val in SOLID_ACCENTS:
        mats.append(_make_solid_mat(name, hex_val))
    return mats


# ---------------------------------------------------------------------------
# BMesh geometry primitives (default smooth shading + clean UVs + vertex AO)
# ---------------------------------------------------------------------------


def _face_normal(pts: list[Vector]) -> Vector:
    e1 = pts[1] - pts[0]
    e2 = pts[2] - pts[0]
    n = e1.cross(e2)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _smart_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_STONE:
        # 4 ashlar courses per 1.25 m height, 1.9 m width
        if az >= ax and az >= ay:
            return (p.x / 1.90, p.y / 1.90)
        if ax >= ay:
            return (p.y / 1.90, p.z / 1.25)
        return (p.x / 1.90, p.z / 1.25)
    if mat_idx == MAT_ROOF:
        # Align tile courses along roof slope
        return (p.y / 2.00, p.z / 1.45)
    if mat_idx == MAT_WOOD:
        if az >= ax and az >= ay:
            return (p.x / 1.10, p.y / 1.60)
        if ax >= ay:
            return (p.y / 1.10, p.z / 1.60)
        return (p.x / 1.10, p.z / 1.60)
    # Plaster & solid accents
    if az >= ax and az >= ay:
        return (p.x * 0.45, p.y * 0.45)
    if ax >= ay:
        return (p.y * 0.45, p.z * 0.45)
    return (p.x * 0.45, p.z * 0.45)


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
        loop[uv_layer].uv = _smart_uv(p, n, mat_idx)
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
        add_face(bm, uv_layer, col_layer, [t00, t10, t11, t01], mat_idx, c_top, Vector((0, 0, 1)))
    if cap_bot:
        add_face(bm, uv_layer, col_layer, [b01, b11, b10, b00], mat_idx, c_bot, Vector((0, 0, -1)))


def add_beam_between(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    w: float,
    h: float,
    mat_idx: int,
    c0: tuple[float, float, float, float],
    c1: tuple[float, float, float, float],
) -> None:
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    fwd = axis / length
    ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u = fwd.cross(ref).normalized()
    v = u.cross(fwd).normalized()
    hw, hh = w * 0.5, h * 0.5

    def ring(p: Vector) -> list[Vector]:
        return [
            p - u * hw - v * hh,
            p + u * hw - v * hh,
            p + u * hw + v * hh,
            p - u * hw + v * hh,
        ]

    r0 = ring(p0)
    r1 = ring(p1)
    norms = [-v, u, v, -u]
    for i in range(4):
        j = (i + 1) % 4
        add_face(bm, uv_layer, col_layer, [r0[i], r0[j], r1[j], r1[i]], mat_idx, [c0, c0, c1, c1], norms[i])
    add_face(bm, uv_layer, col_layer, [r0[3], r0[2], r0[1], r0[0]], mat_idx, c0, -fwd)
    add_face(bm, uv_layer, col_layer, [r1[0], r1[1], r1[2], r1[3]], mat_idx, c1, fwd)


def add_cylinder_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    cy: float,
    cz: float,
    radius: float,
    segs: int,
    mat_idx: int,
    col: tuple[float, float, float, float],
    cap_ends: bool = True,
) -> None:
    r0: list[Vector] = []
    r1: list[Vector] = []
    for i in range(segs):
        ang = 2.0 * math.pi * i / segs
        dy = math.cos(ang) * radius
        dz = math.sin(ang) * radius
        r0.append(Vector((x0, cy + dy, cz + dz)))
        r1.append(Vector((x1, cy + dy, cz + dz)))
    for i in range(segs):
        j = (i + 1) % segs
        ang_mid = 2.0 * math.pi * (i + 0.5) / segs
        out_n = Vector((0.0, math.cos(ang_mid), math.sin(ang_mid)))
        add_face(bm, uv_layer, col_layer, [r0[i], r1[i], r1[j], r0[j]], mat_idx, col, out_n)
    if cap_ends:
        add_face(bm, uv_layer, col_layer, list(reversed(r0)), mat_idx, col, Vector((-1, 0, 0)))
        add_face(bm, uv_layer, col_layer, r1, mat_idx, col, Vector((1, 0, 0)))


def add_lathe_z(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    profile: list[tuple[float, float, tuple[float, float, float, float]]],
    segs: int,
    mat_idx: int,
    cap_bot: bool = True,
    cap_top: bool = True,
) -> None:
    """Revolved surface around Z axis from list of (z, radius, color) rings."""
    rings: list[list[Vector]] = []
    for z, r, _ in profile:
        ring = []
        for i in range(segs):
            ang = 2.0 * math.pi * i / segs
            ring.append(Vector((cx + math.cos(ang) * r, cy + math.sin(ang) * r, z)))
        rings.append(ring)

    for k in range(len(profile) - 1):
        c0 = profile[k][2]
        c1 = profile[k + 1][2]
        r0, r1 = rings[k], rings[k + 1]
        for i in range(segs):
            j = (i + 1) % segs
            ang_mid = 2.0 * math.pi * (i + 0.5) / segs
            out_n = Vector((math.cos(ang_mid), math.sin(ang_mid), 0.0))
            add_face(bm, uv_layer, col_layer, [r0[i], r0[j], r1[j], r1[i]], mat_idx, [c0, c0, c1, c1], out_n)

    if cap_bot and profile[0][1] > 1e-4:
        add_face(bm, uv_layer, col_layer, list(reversed(rings[0])), mat_idx, profile[0][2], Vector((0, 0, -1)))
    if cap_top and profile[-1][1] > 1e-4:
        add_face(bm, uv_layer, col_layer, rings[-1], mat_idx, profile[-1][2], Vector((0, 0, 1)))


def add_ring_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    cy: float,
    cz: float,
    r_in: float,
    r_out: float,
    segs: int,
    mat_idx: int,
    c_in: tuple[float, float, float, float],
    c_out: tuple[float, float, float, float],
) -> None:
    """Annular rim/band aligned in YZ plane, width x0..x1."""
    in0, in1, out0, out1 = [], [], [], []
    for i in range(segs):
        ang = 2.0 * math.pi * i / segs
        ca, sa = math.cos(ang), math.sin(ang)
        in0.append(Vector((x0, cy + ca * r_in, cz + sa * r_in)))
        in1.append(Vector((x1, cy + ca * r_in, cz + sa * r_in)))
        out0.append(Vector((x0, cy + ca * r_out, cz + sa * r_out)))
        out1.append(Vector((x1, cy + ca * r_out, cz + sa * r_out)))

    for i in range(segs):
        j = (i + 1) % segs
        ang_mid = 2.0 * math.pi * (i + 0.5) / segs
        radial = Vector((0.0, math.cos(ang_mid), math.sin(ang_mid)))
        add_face(bm, uv_layer, col_layer, [out0[i], out1[i], out1[j], out0[j]], mat_idx, c_out, radial)
        add_face(bm, uv_layer, col_layer, [in0[j], in1[j], in1[i], in0[i]], mat_idx, c_in, -radial)
        add_face(bm, uv_layer, col_layer, [in0[i], out0[i], out0[j], in0[j]], mat_idx, [c_in, c_out, c_out, c_in], Vector((-1, 0, 0)))
        add_face(bm, uv_layer, col_layer, [in1[j], out1[j], out1[i], in1[i]], mat_idx, [c_in, c_out, c_out, c_in], Vector((1, 0, 0)))


# ---------------------------------------------------------------------------
# Architectural & riverside craftsmanship components
# ---------------------------------------------------------------------------


def add_deep_window(
    bm,
    uv_layer,
    col_layer,
    wall_axis: str,
    wall_coord: float,
    out_sign: float,
    u_center: float,
    z0: float,
    w: float,
    h: float,
    stone_trim: bool = True,
    shutters: bool = False,
) -> None:
    c_frame = ao_col(0.84, 0.05)
    c_glass = ao_col(0.97, 0.0, warm=0.02)
    c_stone_b = ao_col(0.82, 0.06)
    c_stone_t = ao_col(0.96, 0.01)
    c_shut_b = ao_col(0.86, 0.04)
    c_shut_t = ao_col(0.99, 0.0)

    fw = 0.11
    depth = 0.14
    z1 = z0 + h

    def box_oriented(u0, u1, d0, d1, zb, zt, mat, cb, ct):
        a = wall_coord + out_sign * d0
        b = wall_coord + out_sign * d1
        lo, hi = (a, b) if a < b else (b, a)
        if wall_axis == "Y":
            add_box(bm, uv_layer, col_layer, u0, u1, lo, hi, zb, zt, mat, cb, ct)
        else:
            add_box(bm, uv_layer, col_layer, lo, hi, u0, u1, zb, zt, mat, cb, ct)

    u0, u1 = u_center - w * 0.5, u_center + w * 0.5
    box_oriented(u0 + 0.04, u1 - 0.04, -0.02, 0.04, z0 + 0.04, z1 - 0.04, MAT_GLASS, c_glass, c_glass)
    box_oriented(u0, u0 + fw, -0.02, depth, z0, z1, MAT_WOOD, c_frame, c_frame)
    box_oriented(u1 - fw, u1, -0.02, depth, z0, z1, MAT_WOOD, c_frame, c_frame)
    box_oriented(u0, u1, -0.02, depth, z1 - fw, z1, MAT_WOOD, c_frame, c_frame)
    box_oriented(u0, u1, -0.02, depth, z0, z0 + fw, MAT_WOOD, c_frame, c_frame)
    box_oriented(u_center - 0.035, u_center + 0.035, 0.02, 0.09, z0 + fw, z1 - fw, MAT_WOOD, c_frame, c_frame)
    zm = z0 + h * 0.52
    box_oriented(u0 + fw, u1 - fw, 0.02, 0.09, zm - 0.035, zm + 0.035, MAT_WOOD, c_frame, c_frame)

    if stone_trim:
        box_oriented(u0 - 0.12, u1 + 0.12, -0.02, 0.22, z0 - 0.14, z0 + 0.02, MAT_STONE, c_stone_b, c_stone_t)
        box_oriented(u0 - 0.14, u1 + 0.14, -0.02, 0.20, z1 - 0.02, z1 + 0.18, MAT_STONE, c_stone_b, c_stone_t)
    else:
        box_oriented(u0 - 0.08, u1 + 0.08, -0.02, 0.19, z0 - 0.08, z0 + 0.02, MAT_WOOD, c_frame, c_frame)

    if shutters:
        sw = w * 0.46
        box_oriented(u0 - sw - 0.02, u0 - 0.02, 0.04, 0.13, z0 + 0.02, z1 - 0.02, MAT_GREEN, c_shut_b, c_shut_t)
        box_oriented(u1 + 0.02, u1 + sw + 0.02, 0.04, 0.13, z0 + 0.02, z1 - 0.02, MAT_GREEN, c_shut_b, c_shut_t)


def add_arched_loading_door(
    bm,
    uv_layer,
    col_layer,
    cx: float,
    y_wall: float,
    z0: float,
    w: float,
    h_rect: float,
    arch_rise: float,
) -> None:
    c_stone_b = ao_col(0.78, 0.07)
    c_stone_t = ao_col(0.95, 0.01)
    c_door_b = ao_col(0.68, 0.05)
    c_door_t = ao_col(0.82, 0.02)
    c_iron = ao_col(0.88, 0.04)

    hw = w * 0.5
    z_spring = z0 + h_rect
    # Beveled stone loading threshold
    add_frustum(
        bm, uv_layer, col_layer,
        cx - hw - 0.40, cx + hw + 0.40, y_wall - 0.66, y_wall + 0.05, -0.05,
        cx - hw - 0.34, cx + hw + 0.34, y_wall - 0.60, y_wall + 0.05, z0,
        MAT_STONE, c_stone_b, c_stone_t, cap_top=True, cap_bot=False,
    )

    # Recessed wet-oak double plank doors
    add_box(bm, uv_layer, col_layer, cx - hw + 0.02, cx - 0.025, y_wall - 0.04, y_wall + 0.08, z0, z_spring + arch_rise * 0.78, MAT_WOOD, c_door_b, c_door_t)
    add_box(bm, uv_layer, col_layer, cx + 0.025, cx + hw - 0.02, y_wall - 0.04, y_wall + 0.08, z0, z_spring + arch_rise * 0.78, MAT_WOOD, c_door_b, c_door_t)
    add_box(bm, uv_layer, col_layer, cx - 0.04, cx + 0.04, y_wall - 0.07, y_wall + 0.04, z0, z_spring + arch_rise * 0.76, MAT_WOOD, ao_col(0.78, 0.04), ao_col(0.92, 0.0))

    # Oak cross-battens, forged-iron strap hinges & ring pulls
    for zb in (z0 + 0.48, z0 + 1.48):
        add_box(bm, uv_layer, col_layer, cx - hw + 0.06, cx - 0.06, y_wall - 0.08, y_wall - 0.03, zb, zb + 0.14, MAT_WOOD, ao_col(0.76, 0.05), ao_col(0.90, 0.0))
        add_box(bm, uv_layer, col_layer, cx + 0.06, cx + hw - 0.06, y_wall - 0.08, y_wall - 0.03, zb, zb + 0.14, MAT_WOOD, ao_col(0.76, 0.05), ao_col(0.90, 0.0))
        add_box(bm, uv_layer, col_layer, cx - hw + 0.06, cx - hw + 0.72, y_wall - 0.11, y_wall - 0.07, zb + 0.03, zb + 0.11, MAT_IRON, c_iron, c_iron)
        add_box(bm, uv_layer, col_layer, cx + hw - 0.72, cx + hw - 0.06, y_wall - 0.11, y_wall - 0.07, zb + 0.03, zb + 0.11, MAT_IRON, c_iron, c_iron)
    for rx in (cx - 0.18, cx + 0.18):
        add_box(bm, uv_layer, col_layer, rx - 0.05, rx + 0.05, y_wall - 0.13, y_wall - 0.06, z0 + 1.02, z0 + 1.16, MAT_IRON, c_iron, c_iron)

    # Stone jamb pilasters
    jamb_w = 0.28
    add_box(bm, uv_layer, col_layer, cx - hw - jamb_w, cx - hw + 0.04, y_wall - 0.24, y_wall + 0.06, z0, z_spring, MAT_STONE, c_stone_b, c_stone_t)
    add_box(bm, uv_layer, col_layer, cx + hw - 0.04, cx + hw + jamb_w, y_wall - 0.24, y_wall + 0.06, z0, z_spring, MAT_STONE, c_stone_b, c_stone_t)

    # Segmented stone arch voussoirs (7 blocks + raised keystone)
    segs = 7
    r_in_x = hw - 0.02
    r_out_x = hw + jamb_w + 0.04
    r_in_z = arch_rise
    r_out_z = arch_rise + 0.30
    for i in range(segs):
        a0 = math.pi * (1.0 - i / segs)
        a1 = math.pi * (1.0 - (i + 1) / segs)
        is_key = i == segs // 2
        extra = 0.08 if is_key else 0.0
        y_f = y_wall - (0.30 if is_key else 0.24)
        y_b = y_wall + 0.06

        p_in0 = Vector((cx + math.cos(a0) * r_in_x, y_f, z_spring + math.sin(a0) * r_in_z))
        p_in1 = Vector((cx + math.cos(a1) * r_in_x, y_f, z_spring + math.sin(a1) * r_in_z))
        p_out0 = Vector((cx + math.cos(a0) * (r_out_x + extra), y_f, z_spring + math.sin(a0) * (r_out_z + extra)))
        p_out1 = Vector((cx + math.cos(a1) * (r_out_x + extra), y_f, z_spring + math.sin(a1) * (r_out_z + extra)))

        b_in0 = Vector((p_in0.x, y_b, p_in0.z))
        b_in1 = Vector((p_in1.x, y_b, p_in1.z))
        b_out0 = Vector((p_out0.x, y_b, p_out0.z))
        b_out1 = Vector((p_out1.x, y_b, p_out1.z))

        c_v = c_stone_t if is_key else ao_col(0.88, 0.04)
        add_face(bm, uv_layer, col_layer, [p_in0, p_out0, p_out1, p_in1], MAT_STONE, c_v, Vector((0, -1, 0)))
        add_face(bm, uv_layer, col_layer, [b_in1, b_out1, b_out0, b_in0], MAT_STONE, c_v, Vector((0, 1, 0)))
        out_dir = Vector((math.cos((a0 + a1) * 0.5), 0.0, math.sin((a0 + a1) * 0.5)))
        add_face(bm, uv_layer, col_layer, [p_out0, b_out0, b_out1, p_out1], MAT_STONE, c_v, out_dir)
        add_face(bm, uv_layer, col_layer, [p_in1, b_in1, b_in0, p_in0], MAT_STONE, c_stone_b, -out_dir)
        add_face(
            bm, uv_layer, col_layer, [p_in0, p_out0, b_out0, b_in0], MAT_STONE, c_stone_b,
            Vector((-math.sin(a0), 0.0, math.cos(a0))),
        )
        add_face(
            bm, uv_layer, col_layer, [p_out1, p_in1, b_in1, b_out1], MAT_STONE, c_stone_b,
            Vector((math.sin(a1), 0.0, -math.cos(a1))),
        )


def add_oak_barrel(bm, uv_layer, col_layer, cx: float, cy: float, z0: float, r_base: float = 0.28, h: float = 0.82) -> None:
    """Bulged oak flour/grain barrel with twin forged-iron hoops."""
    c_b = ao_col(0.76, 0.05)
    c_m = ao_col(0.92, 0.01)
    c_t = ao_col(0.98, 0.0)
    profile = [
        (z0, r_base, c_b),
        (z0 + h * 0.25, r_base * 1.12, c_m),
        (z0 + h * 0.50, r_base * 1.16, c_m),
        (z0 + h * 0.75, r_base * 1.12, c_m),
        (z0 + h, r_base, c_t),
    ]
    add_lathe_z(bm, uv_layer, col_layer, cx, cy, profile, segs=12, mat_idx=MAT_WOOD, cap_bot=True, cap_top=True)
    # Twin forged-iron hoops
    c_i = ao_col(0.88, 0.04)
    for frac, r_mul in ((0.22, 1.135), (0.78, 1.135)):
        zh = z0 + h * frac
        add_lathe_z(
            bm, uv_layer, col_layer, cx, cy,
            [(zh - 0.03, r_base * r_mul, c_i), (zh + 0.03, r_base * r_mul, c_i)],
            segs=12, mat_idx=MAT_IRON, cap_bot=False, cap_top=False,
        )


def add_flour_sack(bm, uv_layer, col_layer, cx: float, cy: float, z0: float, rx: float = 0.26, ry: float = 0.20, h: float = 0.62) -> None:
    """Plump tied linen flour sack with cinched neck."""
    c_b = ao_col(0.80, 0.04)
    c_m = ao_col(0.96, 0.0, warm=0.02)
    c_t = ao_col(1.00, 0.0, warm=0.02)
    segs = 10
    levels = [
        (z0, 0.85, c_b),
        (z0 + h * 0.30, 1.05, c_m),
        (z0 + h * 0.68, 0.92, c_m),
        (z0 + h * 0.84, 0.42, c_b),  # cinched tie neck
        (z0 + h, 0.56, c_t),         # flared top ruffle
    ]
    rings = []
    for z, sc, _ in levels:
        ring = []
        for i in range(segs):
            ang = 2.0 * math.pi * i / segs
            ring.append(Vector((cx + math.cos(ang) * rx * sc, cy + math.sin(ang) * ry * sc, z)))
        rings.append(ring)
    for k in range(len(levels) - 1):
        c0, c1 = levels[k][2], levels[k + 1][2]
        r0, r1 = rings[k], rings[k + 1]
        for i in range(segs):
            j = (i + 1) % segs
            ang_mid = 2.0 * math.pi * (i + 0.5) / segs
            out_n = Vector((math.cos(ang_mid), math.sin(ang_mid), 0.0))
            add_face(bm, uv_layer, col_layer, [r0[i], r0[j], r1[j], r1[i]], MAT_SACK, [c0, c0, c1, c1], out_n)
    add_face(bm, uv_layer, col_layer, list(reversed(rings[0])), MAT_SACK, c_b, Vector((0, 0, -1)))
    add_face(bm, uv_layer, col_layer, rings[-1], MAT_SACK, c_t, Vector((0, 0, 1)))


def add_water_cascade(
    bm,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y_lip: float,
    z_lip: float,
) -> None:
    """Stylized matte turquoise water arc pouring from the flume lip onto the upper wheel buckets."""
    c_top = ao_col(0.98, 0.0)
    c_bot = ao_col(0.88, 0.03)
    steps = 5
    thick = 0.09
    pts_top = []
    pts_bot = []
    for i in range(steps + 1):
        t = i / steps
        # Parabolic spill forward (-Y) and down (-Z) onto top-front wheel buckets
        y = y_lip - 0.88 * t
        z = z_lip - 0.92 * (t * t)
        pts_top.append((y, z))
        pts_bot.append((y, z - thick))

    for i in range(steps):
        y0, z0 = pts_top[i]
        y1, z1 = pts_top[i + 1]
        yb0, zb0 = pts_bot[i]
        yb1, zb1 = pts_bot[i + 1]
        # Top water surface
        add_face(
            bm, uv_layer, col_layer,
            [Vector((x0, y0, z0)), Vector((x1, y0, z0)), Vector((x1, y1, z1)), Vector((x0, y1, z1))],
            MAT_WATER, [c_top, c_top, c_bot, c_bot], Vector((0, -0.5, 0.85)),
        )
        # Underside
        add_face(
            bm, uv_layer, col_layer,
            [Vector((x0, yb1, zb1)), Vector((x1, yb1, zb1)), Vector((x1, yb0, zb0)), Vector((x0, yb0, zb0))],
            MAT_WATER, c_bot, Vector((0, 0.5, -0.85)),
        )
        # Side cheeks
        add_face(
            bm, uv_layer, col_layer,
            [Vector((x0, y0, z0)), Vector((x0, y1, z1)), Vector((x0, yb1, zb1)), Vector((x0, yb0, zb0))],
            MAT_WATER, c_bot, Vector((-1, 0, 0)),
        )
        add_face(
            bm, uv_layer, col_layer,
            [Vector((x1, y1, z1)), Vector((x1, y0, z0)), Vector((x1, yb0, zb0)), Vector((x1, yb1, zb1))],
            MAT_WATER, c_bot, Vector((1, 0, 0)),
        )
    # Stylized matte plunge foam bar at the discharge lip & bucket impact
    c_f = ao_col(0.98, 0.0)
    add_box(bm, uv_layer, col_layer, x0 + 0.04, x1 - 0.04, y_lip - 0.14, y_lip + 0.04, z_lip - 0.06, z_lip + 0.06, MAT_FOAM, c_f, c_f)
    add_box(bm, uv_layer, col_layer, x0 + 0.05, x1 - 0.05, y_lip - 1.02, y_lip - 0.72, z_lip - 1.02, z_lip - 0.86, MAT_FOAM, c_f, c_f)


# ---------------------------------------------------------------------------
# Main Watermill Assembly
# ---------------------------------------------------------------------------


def build_watermill(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # Core layout dimensions (Blender Z-up, front = -Y, wheel = +X):
    mx0, mx1 = -5.00, 2.00
    my0, my1 = -3.45, 3.45
    z_stone_top = 3.60
    z_loft_top = 6.20
    z_ridge = 8.95

    # Continuous AO palette (strictly >= 0.62 sRGB -> >= 0.34 linear > 0.27)
    c_deep = ao_col(0.65, 0.10)        # deep damp river foundation
    c_damp = ao_col(0.74, 0.08)        # waterline / millrace damp stone
    c_mid_st = ao_col(0.86, 0.04)      # dressed granite lower wall
    c_top_st = ao_col(0.97, 0.01)      # sunlit granite upper edge
    c_pl_b = ao_col(0.86, 0.04)        # under-eave / lower loft plaster
    c_pl_t = ao_col(1.00, 0.0, warm=0.02)
    c_tim_d = ao_col(0.72, 0.06)       # wet oak / shaded soffit & paddles
    c_tim_b = ao_col(0.82, 0.04)       # oak framing lower
    c_tim_t = ao_col(0.98, 0.0, warm=0.02)
    c_roof_e = ao_col(0.84, 0.05)      # terracotta eave shade
    c_roof_r = ao_col(1.00, 0.0, warm=0.03)
    c_iron = ao_col(0.88, 0.04)

    # ------------------------------------------------------------------
    # 1. Deep buried battered granite riverbank foundation (Z = -2.50..0.0)
    # ------------------------------------------------------------------
    add_frustum(
        bm, uv_layer, col_layer,
        mx0 - 0.40, mx1 + 0.20, my0 - 0.38, my1 + 0.38, FOOT_Z0,
        mx0 - 0.14, mx1 + 0.05, my0 - 0.14, my1 + 0.14, 0.00,
        MAT_STONE, c_deep, c_damp, cap_top=True, cap_bot=True,
    )
    add_frustum(
        bm, uv_layer, col_layer,
        mx0 - 0.14, mx1 + 0.05, my0 - 0.14, my1 + 0.14, 0.00,
        mx0, mx1, my0, my1, 0.28,
        MAT_STONE, c_damp, c_top_st, cap_top=True, cap_bot=False,
    )

    # Recessed stone millrace channel & buried river-wall sub-base (Z = -2.50..-0.55)
    race_x0 = mx1
    race_x1 = 3.95
    wall_x1 = 4.70
    race_y0 = my0 - 0.20
    race_y1 = my1 + 0.20

    add_frustum(
        bm, uv_layer, col_layer,
        race_x0 - 0.05, wall_x1 + 0.35, race_y0 - 0.25, race_y1 + 0.25, FOOT_Z0,
        race_x0, wall_x1 + 0.12, race_y0 - 0.08, race_y1 + 0.08, -0.55,
        MAT_STONE, c_deep, c_damp, cap_top=True, cap_bot=True,
    )
    # Stylized matte turquoise water & foaming wake inside the recessed millrace trough
    add_box(
        bm, uv_layer, col_layer,
        race_x0 + 0.02, race_x1 - 0.02, race_y0 + 0.04, race_y1 - 0.04, -0.55, -0.22,
        MAT_WATER, ao_col(0.84, 0.05), ao_col(0.98, 0.0), skip_faces={"bottom"},
    )
    # Foaming splash strips under & downstream (-Y) of the bottom paddles
    c_foam = ao_col(0.98, 0.0)
    add_box(bm, uv_layer, col_layer, WHEEL_CX - 0.58, WHEEL_CX + 0.58, -1.65, 0.85, -0.24, -0.15, MAT_FOAM, c_foam, c_foam, skip_faces={"bottom"})
    add_box(bm, uv_layer, col_layer, WHEEL_CX - 0.34, WHEEL_CX + 0.34, -3.35, -1.65, -0.24, -0.18, MAT_FOAM, c_foam, c_foam, skip_faces={"bottom"})

    # Outer granite millrace retaining wall (Z = -0.55..+0.55) + beveled capstones
    add_frustum(
        bm, uv_layer, col_layer,
        race_x1, wall_x1 + 0.12, race_y0 - 0.08, race_y1 + 0.08, -0.55,
        race_x1, wall_x1, race_y0, race_y1, 0.55,
        MAT_STONE, c_damp, c_top_st, cap_top=True, cap_bot=False,
    )
    add_frustum(
        bm, uv_layer, col_layer,
        race_x1 - 0.06, wall_x1 + 0.06, race_y0 - 0.05, race_y1 + 0.05, 0.55,
        race_x1 - 0.02, wall_x1 + 0.02, race_y0 - 0.02, race_y1 + 0.02, 0.72,
        MAT_STONE, c_mid_st, c_top_st, cap_top=True, cap_bot=True,
    )
    # Outer stone axle-bearing pier rising from the millrace wall
    add_frustum(
        bm, uv_layer, col_layer,
        race_x1 - 0.02, wall_x1 + 0.06, WHEEL_CY - 0.68, WHEEL_CY + 0.68, 0.55,
        race_x1 + 0.04, wall_x1 - 0.02, WHEEL_CY - 0.46, WHEEL_CY + 0.46, WHEEL_CZ - 0.18,
        MAT_STONE, c_mid_st, c_top_st, cap_top=True, cap_bot=False,
    )
    add_box(
        bm, uv_layer, col_layer,
        race_x1 - 0.02, wall_x1 + 0.04, WHEEL_CY - 0.52, WHEEL_CY + 0.52, WHEEL_CZ - 0.18, WHEEL_CZ - 0.04,
        MAT_STONE, c_damp, c_top_st,
    )
    add_box(
        bm, uv_layer, col_layer,
        race_x1 + 0.08, wall_x1 - 0.08, WHEEL_CY - 0.28, WHEEL_CY + 0.28, WHEEL_CZ - 0.04, WHEEL_CZ + 0.26,
        MAT_IRON, c_iron, c_iron,
    )

    # ------------------------------------------------------------------
    # 2. Heavy dressed granite lower mill story (Z = 0.0 .. 3.60 m)
    # ------------------------------------------------------------------
    # Split lower story at Z = 0.85 so damp waterline AO blends smoothly into dry stone
    add_box(
        bm, uv_layer, col_layer,
        mx0, mx1, my0, my1, 0.00, 0.85,
        MAT_STONE, c_damp, c_mid_st, skip_faces={"bottom", "top"},
    )
    add_box(
        bm, uv_layer, col_layer,
        mx0, mx1, my0, my1, 0.85, z_stone_top,
        MAT_STONE, c_mid_st, c_top_st, skip_faces={"bottom"},
    )
    # Alternating corner granite quoins
    for cz0 in (0.35, 1.15, 1.95, 2.75):
        cz1 = cz0 + 0.55
        cb = c_damp if cz0 < 0.8 else c_mid_st
        for qx, sx in ((mx0, -1), (mx1, 1)):
            for qy, sy in ((my0, -1), (my1, 1)):
                dx = 0.36 if int(cz0 * 10) % 2 == 0 else 0.52
                dy = 0.52 if int(cz0 * 10) % 2 == 0 else 0.36
                x_a = qx - 0.06 if sx < 0 else qx - dx
                x_b = qx + dx if sx < 0 else qx + 0.06
                y_a = qy - 0.06 if sy < 0 else qy - dy
                y_b = qy + dy if sy < 0 else qy + 0.06
                add_box(bm, uv_layer, col_layer, x_a, x_b, y_a, y_b, cz0, cz1, MAT_STONE, cb, c_top_st)

    # Front (-Y) arched timber double loading door
    add_arched_loading_door(bm, uv_layer, col_layer, cx=-2.35, y_wall=my0, z0=0.22, w=2.15, h_rect=1.88, arch_rise=0.58)

    # Stacked oak barrel & linen flour sacks beside the loading door (strictly within stone footing)
    add_oak_barrel(bm, uv_layer, col_layer, cx=-4.28, cy=my0 - 0.34, z0=0.00, r_base=0.27, h=0.80)
    add_flour_sack(bm, uv_layer, col_layer, cx=-3.76, cy=my0 - 0.28, z0=0.00, rx=0.24, ry=0.19, h=0.58)
    add_flour_sack(bm, uv_layer, col_layer, cx=-3.94, cy=my0 - 0.56, z0=0.00, rx=0.22, ry=0.18, h=0.50)

    # Lower story deep-set mill windows
    add_deep_window(bm, uv_layer, col_layer, "Y", my0, -1.0, u_center=0.35, z0=1.25, w=1.05, h=1.25, stone_trim=True)
    add_deep_window(bm, uv_layer, col_layer, "X", mx0, -1.0, u_center=-1.55, z0=1.25, w=1.05, h=1.20, stone_trim=True)
    add_deep_window(bm, uv_layer, col_layer, "X", mx0, -1.0, u_center=1.55, z0=1.25, w=1.05, h=1.20, stone_trim=True)
    add_deep_window(bm, uv_layer, col_layer, "Y", my1, 1.0, u_center=-3.10, z0=1.25, w=1.05, h=1.20, stone_trim=True)
    add_deep_window(bm, uv_layer, col_layer, "Y", my1, 1.0, u_center=-0.10, z0=1.25, w=1.05, h=1.20, stone_trim=True)

    # ------------------------------------------------------------------
    # 3. Warm cream-plaster & heavy oak half-timbered upper loft (Z = 3.60..6.20)
    # ------------------------------------------------------------------
    jetty = 0.16
    lx0, lx1 = mx0 - jetty, mx1
    ly0, ly1 = my0 - jetty, my1 + jetty

    # Chunky oak sill beam ring & corbel brackets under jetty
    add_box(bm, uv_layer, col_layer, lx0 - 0.04, lx1 + 0.04, ly0 - 0.04, ly1 + 0.04, z_stone_top - 0.12, z_stone_top + 0.18, MAT_WOOD, c_tim_b, c_tim_t)
    for bx in (-4.4, -2.7, -1.0, 0.7, 1.65):
        for y_side, sgn in ((my0, -1.0), (my1, 1.0)):
            p_wall = Vector((bx, y_side, z_stone_top - 0.42))
            p_tip = Vector((bx, y_side + sgn * (jetty + 0.04), z_stone_top - 0.06))
            add_beam_between(bm, uv_layer, col_layer, p_wall, p_tip, 0.18, 0.20, MAT_WOOD, c_tim_d, c_tim_t)
    for by in (-2.6, -0.85, 0.85, 2.6):
        p_wall = Vector((mx0, by, z_stone_top - 0.42))
        p_tip = Vector((mx0 - jetty - 0.04, by, z_stone_top - 0.06))
        add_beam_between(bm, uv_layer, col_layer, p_wall, p_tip, 0.18, 0.20, MAT_WOOD, c_tim_d, c_tim_t)

    # Cream plaster upper loft box (Z = 3.60..6.20)
    add_box(
        bm, uv_layer, col_layer,
        lx0, lx1, ly0, ly1, z_stone_top, z_loft_top,
        MAT_PLASTER, c_pl_b, c_pl_t, skip_faces={"bottom", "top"},
    )

    # Triangular cream plaster front (-Y) and rear (+Y) gable infill walls
    gx_mid = (lx0 + lx1) * 0.5
    add_face(
        bm, uv_layer, col_layer,
        [Vector((lx0, ly0, z_loft_top)), Vector((lx1, ly0, z_loft_top)), Vector((gx_mid, ly0, z_ridge - 0.12))],
        MAT_PLASTER, [c_pl_t, c_pl_t, c_pl_b], Vector((0, -1, 0)),
    )
    add_face(
        bm, uv_layer, col_layer,
        [Vector((lx1, ly1, z_loft_top)), Vector((lx0, ly1, z_loft_top)), Vector((gx_mid, ly1, z_ridge - 0.12))],
        MAT_PLASTER, [c_pl_t, c_pl_t, c_pl_b], Vector((0, 1, 0)),
    )

    # Heavy oak half-timbering on upper loft
    t_out = 0.07
    add_box(bm, uv_layer, col_layer, lx0 - t_out, lx1 + t_out, ly0 - t_out, ly1 + t_out, z_loft_top - 0.20, z_loft_top + 0.06, MAT_WOOD, c_tim_d, c_tim_t)
    add_box(bm, uv_layer, col_layer, lx0 - t_out, lx0 + 0.06, ly0 - t_out, ly1 + t_out, 4.80, 4.98, MAT_WOOD, c_tim_b, c_tim_t)
    add_box(bm, uv_layer, col_layer, lx1 - 0.06, lx1 + t_out, ly0 - t_out, ly1 + t_out, 4.80, 4.98, MAT_WOOD, c_tim_b, c_tim_t)

    post_w = 0.22
    for px in (lx0, lx0 + 2.38, lx1 - 2.38, lx1):
        for py in (ly0, ly1):
            add_box(bm, uv_layer, col_layer, px - post_w * 0.5, px + post_w * 0.5, py - t_out, py + t_out, z_stone_top, z_loft_top, MAT_WOOD, c_tim_b, c_tim_t)
    for py in (ly0, -1.15, 1.15, ly1):
        for px in (lx0, lx1):
            add_box(bm, uv_layer, col_layer, px - t_out, px + t_out, py - post_w * 0.5, py + post_w * 0.5, z_stone_top, z_loft_top, MAT_WOOD, c_tim_b, c_tim_t)

    for y_face, sgn in ((ly0, -1.0), (ly1, 1.0)):
        yf = y_face + sgn * 0.03
        add_beam_between(bm, uv_layer, col_layer, Vector((lx0 + 0.12, yf, z_stone_top + 0.15)), Vector((lx0 + 1.15, yf, z_loft_top - 0.18)), 0.14, 0.16, MAT_WOOD, c_tim_b, c_tim_t)
        add_beam_between(bm, uv_layer, col_layer, Vector((lx1 - 0.12, yf, z_stone_top + 0.15)), Vector((lx1 - 1.15, yf, z_loft_top - 0.18)), 0.14, 0.16, MAT_WOOD, c_tim_b, c_tim_t)
        add_beam_between(bm, uv_layer, col_layer, Vector((gx_mid, yf, z_loft_top)), Vector((gx_mid, yf, z_ridge - 0.15)), 0.18, 0.18, MAT_WOOD, c_tim_b, c_tim_t)
        add_beam_between(bm, uv_layer, col_layer, Vector((lx0 + 1.45, yf, z_loft_top + 1.25)), Vector((lx1 - 1.45, yf, z_loft_top + 1.25)), 0.16, 0.18, MAT_WOOD, c_tim_b, c_tim_t)
        add_beam_between(bm, uv_layer, col_layer, Vector((gx_mid, yf, z_loft_top + 0.10)), Vector((lx0 + 1.95, yf, z_loft_top + 1.25)), 0.14, 0.16, MAT_WOOD, c_tim_b, c_tim_t)
        add_beam_between(bm, uv_layer, col_layer, Vector((gx_mid, yf, z_loft_top + 0.10)), Vector((lx1 - 1.95, yf, z_loft_top + 1.25)), 0.14, 0.16, MAT_WOOD, c_tim_b, c_tim_t)

    # Upper loft windows & front grain loading double shutters
    add_box(bm, uv_layer, col_layer, gx_mid - 0.78, gx_mid + 0.78, ly0 - 0.12, ly0 + 0.05, 4.15, 5.88, MAT_WOOD, c_tim_b, c_tim_t)
    add_box(bm, uv_layer, col_layer, gx_mid - 0.66, gx_mid - 0.03, ly0 - 0.15, ly0 - 0.04, 4.25, 5.76, MAT_GREEN, ao_col(0.86, 0.04), ao_col(0.99, 0.0))
    add_box(bm, uv_layer, col_layer, gx_mid + 0.03, gx_mid + 0.66, ly0 - 0.15, ly0 - 0.04, 4.25, 5.76, MAT_GREEN, ao_col(0.86, 0.04), ao_col(0.99, 0.0))
    add_deep_window(bm, uv_layer, col_layer, "Y", ly0, -1.0, u_center=lx0 + 1.20, z0=4.35, w=0.95, h=1.15, stone_trim=False, shutters=True)
    add_deep_window(bm, uv_layer, col_layer, "Y", ly0, -1.0, u_center=lx1 - 1.20, z0=4.35, w=0.95, h=1.15, stone_trim=False, shutters=True)
    add_deep_window(bm, uv_layer, col_layer, "X", lx0, -1.0, u_center=-1.70, z0=4.35, w=1.00, h=1.15, stone_trim=False, shutters=True)
    add_deep_window(bm, uv_layer, col_layer, "X", lx0, -1.0, u_center=1.70, z0=4.35, w=1.00, h=1.15, stone_trim=False, shutters=True)
    add_deep_window(bm, uv_layer, col_layer, "Y", ly1, 1.0, u_center=lx0 + 1.50, z0=4.35, w=1.00, h=1.15, stone_trim=False, shutters=True)
    add_deep_window(bm, uv_layer, col_layer, "Y", ly1, 1.0, u_center=lx1 - 1.50, z0=4.35, w=1.00, h=1.15, stone_trim=False, shutters=True)

    # ------------------------------------------------------------------
    # 4. Projecting gable hoist beam & pulley under front (-Y) roof peak
    # ------------------------------------------------------------------
    z_hoist = 7.75
    hoist_tip_y = -4.40
    add_box(bm, uv_layer, col_layer, gx_mid - 0.13, gx_mid + 0.13, hoist_tip_y, ly0 + 0.25, z_hoist, z_hoist + 0.26, MAT_WOOD, c_tim_b, c_tim_t)
    add_beam_between(
        bm, uv_layer, col_layer,
        Vector((gx_mid, ly0, z_hoist - 0.85)),
        Vector((gx_mid, hoist_tip_y + 0.28, z_hoist + 0.04)),
        0.16, 0.18, MAT_WOOD, c_tim_d, c_tim_t,
    )
    py_pulley = hoist_tip_y + 0.18
    add_box(bm, uv_layer, col_layer, gx_mid - 0.16, gx_mid + 0.16, py_pulley - 0.06, py_pulley + 0.06, z_hoist - 0.34, z_hoist + 0.28, MAT_IRON, c_iron, c_iron)
    add_cylinder_x(bm, uv_layer, col_layer, gx_mid - 0.10, gx_mid + 0.10, py_pulley, z_hoist - 0.32, 0.24, 12, MAT_WOOD, c_tim_d)
    add_lathe_z(
        bm, uv_layer, col_layer, gx_mid, py_pulley - 0.12,
        [(z_hoist - 1.55, 0.035, c_tim_b), (z_hoist - 0.32, 0.035, c_tim_t)],
        segs=8, mat_idx=MAT_WOOD,
    )
    add_box(bm, uv_layer, col_layer, gx_mid - 0.08, gx_mid + 0.08, py_pulley - 0.18, py_pulley - 0.06, z_hoist - 1.72, z_hoist - 1.52, MAT_IRON, c_iron, c_iron)

    # ------------------------------------------------------------------
    # 5. Steeply pitched terracotta-tile roof (#B0573E), eave brackets & chimney
    # ------------------------------------------------------------------
    eave_y0 = -4.05
    eave_y1 = 4.05
    eave_x0 = -5.45
    eave_x1 = 2.35
    half_span_l = gx_mid - eave_x0
    half_span_r = eave_x1 - gx_mid
    slope = (z_ridge - z_loft_top) / ((lx1 - lx0) * 0.5)
    z_eave_l = z_ridge - slope * half_span_l
    z_eave_r = z_ridge - slope * half_span_r
    roof_thick = 0.24

    def add_roof_slab(x_eave: float, z_eave: float, side_sign: float) -> None:
        dx = x_eave - gx_mid
        dz = z_eave - z_ridge
        slope_len = math.hypot(dx, dz)
        nx = side_sign * abs(dz) / slope_len
        nz = abs(dx) / slope_len
        n_up = Vector((nx, 0.0, nz))
        off = n_up * roof_thick

        r_f = Vector((gx_mid, eave_y0, z_ridge))
        r_b = Vector((gx_mid, eave_y1, z_ridge))
        e_f = Vector((x_eave, eave_y0, z_eave))
        e_b = Vector((x_eave, eave_y1, z_eave))
        rt_f, rt_b, et_f, et_b = r_f + off, r_b + off, e_f + off, e_b + off

        add_face(bm, uv_layer, col_layer, [rt_f, rt_b, et_b, et_f], MAT_ROOF, [c_roof_r, c_roof_r, c_roof_e, c_roof_e], n_up)
        add_face(bm, uv_layer, col_layer, [r_b, r_f, e_f, e_b], MAT_WOOD, c_tim_d, -n_up)
        add_face(bm, uv_layer, col_layer, [e_f, et_f, et_b, e_b], MAT_WOOD, c_tim_b, Vector((side_sign, 0, 0)))
        add_face(bm, uv_layer, col_layer, [r_f, rt_f, et_f, e_f], MAT_WOOD, c_tim_t, Vector((0, -1, 0)))
        add_face(bm, uv_layer, col_layer, [r_b, e_b, et_b, rt_b], MAT_WOOD, c_tim_t, Vector((0, 1, 0)))

    add_roof_slab(eave_x0, z_eave_l, -1.0)
    add_roof_slab(eave_x1, z_eave_r, 1.0)

    # Terracotta ridge cap beam
    add_box(bm, uv_layer, col_layer, gx_mid - 0.16, gx_mid + 0.16, eave_y0 - 0.04, eave_y1 + 0.04, z_ridge + 0.10, z_ridge + 0.34, MAT_ROOF, c_roof_e, c_roof_r)

    # Exposed oak purlins & carved eave brackets under front/rear gables and side eaves
    for frac in (0.32, 0.68):
        px_l = gx_mid + (eave_x0 - gx_mid) * frac
        pz_l = z_ridge + (z_eave_l - z_ridge) * frac - 0.10
        px_r = gx_mid + (eave_x1 - gx_mid) * frac
        pz_r = z_ridge + (z_eave_r - z_ridge) * frac - 0.10
        add_box(bm, uv_layer, col_layer, px_l - 0.10, px_l + 0.10, eave_y0 - 0.08, eave_y1 + 0.08, pz_l - 0.12, pz_l + 0.10, MAT_WOOD, c_tim_d, c_tim_t)
        add_box(bm, uv_layer, col_layer, px_r - 0.10, px_r + 0.10, eave_y0 - 0.08, eave_y1 + 0.08, pz_r - 0.12, pz_r + 0.10, MAT_WOOD, c_tim_d, c_tim_t)
        # Carved diagonal gable eave brackets supporting the overhanging purlins
        for y_wall, y_tip in ((ly0, eave_y0 + 0.10), (ly1, eave_y1 - 0.10)):
            add_beam_between(bm, uv_layer, col_layer, Vector((px_l, y_wall, pz_l - 0.52)), Vector((px_l, y_tip, pz_l - 0.04)), 0.14, 0.16, MAT_WOOD, c_tim_d, c_tim_b)
            add_beam_between(bm, uv_layer, col_layer, Vector((px_r, y_wall, pz_r - 0.52)), Vector((px_r, y_tip, pz_r - 0.04)), 0.14, 0.16, MAT_WOOD, c_tim_d, c_tim_b)
    # Side eave rafter brackets along -X wall
    for by in (-2.75, -0.92, 0.92, 2.75):
        add_beam_between(bm, uv_layer, col_layer, Vector((lx0, by, z_loft_top - 0.46)), Vector((eave_x0 + 0.10, by, z_eave_l + 0.06)), 0.14, 0.15, MAT_WOOD, c_tim_d, c_tim_b)

    # Sturdy stone chimney on left-rear roof slope + chamfered terracotta chimney pots
    ch_x0, ch_x1 = -3.75, -2.65
    ch_y0, ch_y1 = 1.15, 2.25
    add_box(bm, uv_layer, col_layer, ch_x0, ch_x1, ch_y0, ch_y1, 6.40, 8.85, MAT_STONE, c_mid_st, c_top_st)
    add_frustum(
        bm, uv_layer, col_layer,
        ch_x0, ch_x1, ch_y0, ch_y1, 8.85,
        ch_x0 - 0.12, ch_x1 + 0.12, ch_y0 - 0.12, ch_y1 + 0.12, 9.05,
        MAT_STONE, c_mid_st, c_top_st,
    )
    add_box(bm, uv_layer, col_layer, ch_x0 - 0.12, ch_x1 + 0.12, ch_y0 - 0.12, ch_y1 + 0.12, 9.05, 9.18, MAT_STONE, c_mid_st, c_top_st)
    # Twin chamfered clay chimney pots with collared rims
    for pcx in (-3.42, -2.98):
        pot_prof = [
            (9.15, 0.15, c_roof_e),
            (9.26, 0.135, c_roof_r),
            (9.31, 0.165, c_roof_r),  # collared lip
            (9.37, 0.145, c_roof_r),  # chamfered rim
            (9.38, 0.11, c_roof_e),
        ]
        add_lathe_z(bm, uv_layer, col_layer, pcx, 1.70, pot_prof, segs=10, mat_idx=MAT_ROOF, cap_bot=False, cap_top=True)

    # ------------------------------------------------------------------
    # 6. Hero Waterwheel (+X side, 4.40 m diameter) with iron strapping & buckets
    # ------------------------------------------------------------------
    w_x0 = WHEEL_CX - 0.56  # +2.44
    w_x1 = WHEEL_CX + 0.56  # +3.56
    rim_w = 0.14
    r_out = WHEEL_RADIUS       # 2.20 m -> 4.40 m diameter
    r_in = WHEEL_RADIUS - 0.44 # 1.76 m
    wheel_segs = 16

    # Twin oak shroud rims
    add_ring_x(bm, uv_layer, col_layer, w_x0, w_x0 + rim_w, WHEEL_CY, WHEEL_CZ, r_in, r_out, wheel_segs, MAT_WOOD, c_tim_d, c_tim_t)
    add_ring_x(bm, uv_layer, col_layer, w_x1 - rim_w, w_x1, WHEEL_CY, WHEEL_CZ, r_in, r_out, wheel_segs, MAT_WOOD, c_tim_d, c_tim_t)

    # Forged-iron rim strapping bands wrapping outer & inner cheek edges
    add_ring_x(bm, uv_layer, col_layer, w_x0 - 0.02, w_x0 + 0.03, WHEEL_CY, WHEEL_CZ, r_out - 0.11, r_out + 0.015, wheel_segs, MAT_IRON, c_iron, c_iron)
    add_ring_x(bm, uv_layer, col_layer, w_x1 - 0.03, w_x1 + 0.02, WHEEL_CY, WHEEL_CZ, r_out - 0.11, r_out + 0.015, wheel_segs, MAT_IRON, c_iron, c_iron)

    # Inner drum backing ring between rims
    add_ring_x(bm, uv_layer, col_layer, w_x0 + rim_w, w_x1 - rim_w, WHEEL_CY, WHEEL_CZ, r_in, r_in + 0.08, wheel_segs, MAT_WOOD, c_tim_d, c_tim_b)

    # 16 beveled overshot bucket paddles (2-part angled catch board + riser)
    bucket_w = (w_x1 - w_x0) - rim_w * 1.65
    for i in range(wheel_segs):
        ang = 2.0 * math.pi * i / wheel_segs
        ang_mid = ang + 0.05
        ang_tip = ang + 0.19
        p_in = Vector((WHEEL_CX, WHEEL_CY + math.cos(ang) * (r_in + 0.04), WHEEL_CZ + math.sin(ang) * (r_in + 0.04)))
        p_elbow = Vector((WHEEL_CX, WHEEL_CY + math.cos(ang_mid) * (r_in + 0.23), WHEEL_CZ + math.sin(ang_mid) * (r_in + 0.23)))
        p_out = Vector((WHEEL_CX, WHEEL_CY + math.cos(ang_tip) * (r_out - 0.02), WHEEL_CZ + math.sin(ang_tip) * (r_out - 0.02)))
        add_beam_between(bm, uv_layer, col_layer, p_in, p_elbow, w=bucket_w, h=0.075, mat_idx=MAT_WOOD, c0=c_tim_d, c1=c_tim_b)
        add_beam_between(bm, uv_layer, col_layer, p_elbow, p_out, w=bucket_w, h=0.075, mat_idx=MAT_WOOD, c0=c_tim_b, c1=c_tim_t)

    # 8 heavy radial oak spokes per rim (4 crossing pairs per cheek)
    for sx in (w_x0 + rim_w * 0.5, w_x1 - rim_w * 0.5):
        for k in range(4):
            ang = math.pi * k / 4.0
            dy = math.cos(ang) * (r_in + 0.08)
            dz = math.sin(ang) * (r_in + 0.08)
            p_a = Vector((sx, WHEEL_CY - dy, WHEEL_CZ - dz))
            p_b = Vector((sx, WHEEL_CY + dy, WHEEL_CZ + dz))
            add_beam_between(bm, uv_layer, col_layer, p_a, p_b, 0.14, 0.16, MAT_WOOD, c_tim_d, c_tim_t)

    # Heavy forged-iron hub flanges, iron hub bands, and continuous axle shaft
    add_cylinder_x(bm, uv_layer, col_layer, w_x0 - 0.08, w_x1 + 0.08, WHEEL_CY, WHEEL_CZ, 0.36, 12, MAT_IRON, c_iron)
    add_cylinder_x(bm, uv_layer, col_layer, w_x0 - 0.14, w_x0 - 0.04, WHEEL_CY, WHEEL_CZ, 0.44, 12, MAT_IRON, c_iron)
    add_cylinder_x(bm, uv_layer, col_layer, w_x1 + 0.04, w_x1 + 0.14, WHEEL_CY, WHEEL_CZ, 0.44, 12, MAT_IRON, c_iron)
    add_cylinder_x(bm, uv_layer, col_layer, mx1 - 0.15, race_x1 + 0.45, WHEEL_CY, WHEEL_CZ, 0.16, 10, MAT_IRON, c_iron)
    # Stone axle collar on east mill wall
    add_box(bm, uv_layer, col_layer, mx1 - 0.04, mx1 + 0.18, WHEEL_CY - 0.42, WHEEL_CY + 0.42, WHEEL_CZ - 0.42, WHEEL_CZ + 0.42, MAT_STONE, c_damp, c_top_st)

    # ------------------------------------------------------------------
    # 7. Raised wooden water flume / trough + pouring turquoise water arc
    # ------------------------------------------------------------------
    fl_x0 = mx1 - 0.05  # +1.95
    fl_x1 = WHEEL_CX + 0.42  # +3.42
    fl_y0 = -0.15
    fl_y1 = my1 + 0.25  # +3.70
    fl_z0 = 4.52
    fl_z1 = 4.98
    wall_t = 0.10

    add_box(bm, uv_layer, col_layer, fl_x0, fl_x1, fl_y0, fl_y1, fl_z0, fl_z0 + 0.11, MAT_WOOD, c_tim_d, c_tim_b)
    add_box(bm, uv_layer, col_layer, fl_x0, fl_x0 + wall_t, fl_y0, fl_y1, fl_z0 + 0.11, fl_z1, MAT_WOOD, c_tim_b, c_tim_t)
    add_box(bm, uv_layer, col_layer, fl_x1 - wall_t, fl_x1, fl_y0, fl_y1, fl_z0 + 0.11, fl_z1, MAT_WOOD, c_tim_b, c_tim_t)
    # Turquoise water ribbon flowing inside the flume + pouring onto upper wheel buckets
    add_box(bm, uv_layer, col_layer, fl_x0 + wall_t, fl_x1 - wall_t, fl_y0, fl_y1, fl_z0 + 0.11, fl_z0 + 0.34, MAT_WATER, ao_col(0.88, 0.03), ao_col(0.99, 0.0))
    add_water_cascade(bm, uv_layer, col_layer, x0=fl_x0 + wall_t + 0.18, x1=fl_x1 - wall_t - 0.06, y_lip=fl_y0, z_lip=fl_z0 + 0.32)

    for fy in (0.30, 1.80, 3.25):
        add_box(bm, uv_layer, col_layer, mx1 - 0.04, fl_x1 + 0.12, fy - 0.10, fy + 0.10, fl_z0 - 0.16, fl_z0 + 0.02, MAT_WOOD, c_tim_d, c_tim_t)
        add_box(bm, uv_layer, col_layer, fl_x0 - 0.04, fl_x1 + 0.04, fy - 0.05, fy + 0.05, fl_z1, fl_z1 + 0.08, MAT_IRON, c_iron, c_iron)
        add_beam_between(
            bm, uv_layer, col_layer,
            Vector((mx1, fy, fl_z0 - 1.35)),
            Vector((fl_x1 - 0.10, fy, fl_z0 - 0.08)),
            0.16, 0.18, MAT_WOOD, c_tim_d, c_tim_t,
        )

    # ------------------------------------------------------------------
    # Finalize mesh object + smooth shading with 46 deg EDGE_SPLIT creases
    # ------------------------------------------------------------------
    # Every primitive winds its faces strictly outward via `expected_out`; do not
    # run global `recalc_face_normals`, which flips unshared faces / overlapping boxes.
    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    for mat in mats:
        mesh.materials.append(mat)
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)

    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(46.0)
    mod.use_edge_sharp = True

    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


# ---------------------------------------------------------------------------
# glTF Export & Verification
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

    # Rewrite image URIs to ../textures/watermill_*.png and clean stray copies in models/
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "plaster" in raw:
            name = "watermill_plaster.png"
        elif "wood" in raw:
            name = "watermill_wood.png"
        elif "roof" in raw:
            name = "watermill_roof.png"
        else:
            name = "watermill_stone.png"
        img["uri"] = f"../textures/{name}"
        img["name"] = name
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    solid_by_name = {name: hex_lin_rgba(h) for name, h in SOLID_ACCENTS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in solid_by_name:
            pbr["baseColorFactor"] = list(solid_by_name[mname])
        else:
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        exts = mat.setdefault("extensions", {})
        exts["KHR_materials_specular"] = {"specularFactor": 0.0}

    for node in doc.get("nodes", []):
        node.pop("translation", None)
        node.pop("rotation", None)
        node.pop("scale", None)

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

    tex_uris = []
    for img in doc.get("images", []):
        uri = img.get("uri", "")
        assert uri.startswith("../textures/watermill_"), f"unexpected texture URI: {uri}"
        resolved = os.path.normpath(os.path.join(os.path.dirname(path), uri))
        assert os.path.isfile(resolved), f"missing texture file: {resolved}"
        tex_uris.append(uri)
    assert len(tex_uris) == 4, f"expected 4 textures, found {len(tex_uris)}"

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
    max_c0 = 0.0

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
            cols = _read_accessor(doc, blob, attrs["COLOR_0"])
            for c in cols:
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    assert abs(mn[1] - FOOT_Z0) < 0.01, f"buried foundation Y={mn[1]:.3f} != {FOOT_Z0}"
    assert 3800 <= total_tris <= 5600, f"tris={total_tris} outside Pass 2 target 3800..5600"
    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "tris": total_tris,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(doc.get("materials", [])),
        "textures": sorted(tex_uris),
    }


# ---------------------------------------------------------------------------
# 3-Panel Final Preview Sheet (Wheel Hero + Opposite Rear + 35° Riverbank Slope)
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

    # 3-panel side-by-side contact sheet:
    # Left   (X = -14.0): Wheel-side front 3/4 hero (+X wheel, flume, water cascade, door, barrel/sacks)
    # Center (X =   0.0): Opposite rear 3/4 (-X & +Y facades, chimney, shuttered loft)
    # Right  (X = +14.2): 35-deg riverbank slope-grounding test (mill seated on steep terrain slope)
    placements = [
        (obj, -14.0, -36.0, "wheel_front34"),
        (obj, 0.0, 140.0, "opposite_rear34"),
        (obj, 14.2, -22.0, "slope_grounding35"),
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

    # Translucent Z = 0 datum plane under panels 1 & 2 to show buried -2.50 m foundation
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-7.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (26.0, 13.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("GroundDatum", (0.28, 0.42, 0.24, 1.0), alpha=0.40))
    created.append(gplane)

    # 35-degree riverbank slope terrain mesh under panel 3:
    # Flat yard terrace at Z = 0.0 on the -X road side, plunging at 35 deg on the +X riverbank
    # down to Z = -2.30 m into the river so the -2.50 m buried foundation is tested cleanly.
    slope_bm = bmesh.new()
    sx_c = 14.2
    # Local X profile (world X = sx_c + lx): flat -7.2..+0.8 at Z=0, then 35 deg drop (slope -0.7002)
    # from lx=+0.8 (Z=0.0) to lx=+4.1 (Z=-2.31), then river bed to lx=+7.6 (Z=-2.45)
    prof_pts = [
        (-7.0, 0.0),
        (0.8, 0.0),
        (4.1, -2.31),
        (7.4, -2.45),
    ]
    z_bot = -3.10
    y_half = 5.8
    for i in range(len(prof_pts) - 1):
        x0, z0 = sx_c + prof_pts[i][0], prof_pts[i][1]
        x1, z1 = sx_c + prof_pts[i + 1][0], prof_pts[i + 1][1]
        v_fl = slope_bm.verts.new((x0, -y_half, z0))
        v_fr = slope_bm.verts.new((x1, -y_half, z1))
        v_br = slope_bm.verts.new((x1, y_half, z1))
        v_bl = slope_bm.verts.new((x0, y_half, z0))
        v_flb = slope_bm.verts.new((x0, -y_half, z_bot))
        v_frb = slope_bm.verts.new((x1, -y_half, z_bot))
        v_brb = slope_bm.verts.new((x1, y_half, z_bot))
        v_blb = slope_bm.verts.new((x0, y_half, z_bot))
        slope_bm.faces.new((v_fl, v_fr, v_br, v_bl))
        slope_bm.faces.new((v_flb, v_frb, v_fr, v_fl))
        slope_bm.faces.new((v_brb, v_blb, v_bl, v_br))
    bmesh.ops.recalc_face_normals(slope_bm, faces=slope_bm.faces)
    slope_mesh = bpy.data.meshes.new("RiverbankSlope35")
    slope_bm.to_mesh(slope_mesh)
    slope_bm.free()
    slope_obj = bpy.data.objects.new("RiverbankSlope35", slope_mesh)
    bpy.context.collection.objects.link(slope_obj)
    slope_obj.data.materials.append(_make_simple_mat("RiverbankSlope", (0.30, 0.44, 0.24, 1.0), alpha=1.0))
    created.append(slope_obj)

    # River surface strip at base of the 35-deg riverbank slope (Z = -1.75)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(sx_c + 4.8, 0.0, -1.75))
    river = bpy.context.active_object
    river.scale = (5.4, y_half * 2.0, 1.0)
    river.data.materials.append(_make_simple_mat("PreviewRiver", (0.16, 0.44, 0.56, 1.0), alpha=1.0))
    created.append(river)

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
    scene.render.resolution_y = 680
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
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-26))

    bpy.ops.object.light_add(type="AREA", location=(14.0, -28.0, 11.0))
    fill = bpy.context.active_object
    fill.data.energy = 1100.0
    fill.data.size = 24.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(70), 0.0, math.radians(22))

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
    cam.data.clip_end = 180.0
    _aim_camera(cam, centre + Vector((0.0, -(span.y * 0.5 + 42.0), span.z * 0.54)), centre + Vector((0.0, 0.0, 0.15)))
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 32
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
    obj = build_watermill(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_watermill Pass 2 Final Summary ===")
    print(f"glTF:       {gltf_path}")
    print(f"Preview:    {preview_path}")
    print(f"Textures:   {', '.join(stats['textures'])}")
    print(f"Facing:     Blender -Y -> glTF +Z (matches pp_house_1 / pp_house_2)")
    print(f"Wheel:      diameter={WHEEL_RADIUS * 2.0:.2f} m, side=+X (center X={WHEEL_CX:.2f}, Y={WHEEL_CY:.2f}, Z={WHEEL_CZ:.2f})")
    print(f"AABB min:   X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m (glTF Y-up)")
    print(f"AABB max:   X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m (glTF Y-up)")
    print(f"Size:       W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried:     glTF Y = {mn[1]:.3f} m (target -2.500 m)")
    print(f"Triangles:  {stats['tris']} (target 3800..5600)")
    print(f"Materials:  {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"COLOR_0:    linear [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}] (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
