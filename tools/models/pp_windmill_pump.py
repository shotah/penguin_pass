# SPDX-License-Identifier: CC0-1.0
"""Pass 1 (Draft / Blockout) for `pp_windmill_pump` (Desert Ranch Lattice Windpump & Stone Trough).

Authors the Redrock Caldera desert ranch windpump & carved sandstone watering trough
in Blender 5.3 matching the Stylized Graphic Travel-Poster desert aesthetic
(`docs/art-direction.md`) and Blender-to-Godot contract (`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Turbine wheel faces Blender `-Y` (glTF `+Z`); tail rudder vane extends toward `+Y`.
- Footprint: ~3.8 x 3.8 m base (including carved sandstone watering trough beside tower),
  ~11.5 m tall above Z = 0.0.
- Tapered 4-leg sun-bleached cedar lattice tower with horizontal girts, X-braces,
  side service ladder, center vertical steel pump rod, and top service platform.
- Stone tower footings, well pad, and trough plinth buried down to Z = -1.60 m
  with closed bottom caps (`origin_at_base: false`, `lift_m: 0.0`).
- Bold 12-blade solid 3D matte galvanized turbine wheel (~3.0 m diameter, thick solid
  canted blades with red-ochre tip stripe, zero paper-thin sheets) + solid tail rudder
  vane + cast-iron pump spout feeding a carved sandstone watering trough filled with
  matte turquoise water.
- Smooth shading (`face.smooth = True`) with selective sharp creases (`EDGE_SPLIT`
  at 46 deg), linear `COLOR_0 >= 0.27`, opaque matte PBR (`roughness = 0.96`,
  `metallic = 0.0`, `specularFactor = 0.0`, `doubleSided = false`).
- Per-shell outward winding strictly enforced (never calls global recalc_face_normals).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_windmill_pump.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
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

ASSET_ID = "pp_windmill_pump"
FOOT_Z0 = -1.60
TEX_SIZE = 512


# ---------------------------------------------------------------------------
# Colour helpers (sRGB <-> Linear)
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


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(v: float, cool: float = 0.0, warm: float = 0.0) -> tuple[float, float, float, float]:
    """Smooth sRGB AO vertex colour kept >= 0.64 sRGB (linear >= 0.36 >= 0.27)."""
    v = max(0.64, min(1.0, v))
    return (
        clamp01(v - cool * 0.035 + warm * 0.025),
        clamp01(v - cool * 0.012 + warm * 0.010),
        clamp01(v + cool * 0.030 - warm * 0.020),
        1.0,
    )


# ---------------------------------------------------------------------------
# Vectorized seamless 512x512 procedural textures (windmill_pump_*.png)
# ---------------------------------------------------------------------------


def _vnoise_grid(u: np.ndarray, v: np.ndarray, px: int, py: int, seed: float) -> np.ndarray:
    x = u * px
    y = v * py
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0 = ix % px
    x1 = (ix + 1) % px
    y0 = iy % py
    y1 = (iy + 1) % py

    def h2(gx: np.ndarray, gy: np.ndarray) -> np.ndarray:
        val = np.sin(gx * 127.1 + gy * 311.7 + seed * 74.7) * 43758.5453123
        return val - np.floor(val)

    a = h2(x0, y0)
    b = h2(x1, y0)
    c = h2(x0, y1)
    d = h2(x1, y1)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _fbm_grid(u: np.ndarray, v: np.ndarray, fx: int, fy: int, octaves: int, seed: float) -> np.ndarray:
    val = np.zeros_like(u)
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        val += amp * _vnoise_grid(u, v, fx, fy, seed + o * 13.7)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def _save_png(filename: str, rgb: np.ndarray) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    rgb = np.clip(rgb, 0.0, 1.0)
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    min_l = float(lum.min())
    max_l = float(lum.max())
    avg_l = float(lum.mean())
    assert 0.18 <= min_l and max_l <= 0.88, (
        f"{filename} sRGB luma [{min_l:.3f}, {max_l:.3f}] outside [0.18, 0.88]"
    )

    h, w, _ = rgb.shape
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = rgb.astype(np.float32)

    img = bpy.data.images.new(filename, w, h, alpha=False)
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    path = os.path.join(TEX_DIR, filename)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} (luma min={min_l:.3f} avg={avg_l:.3f} max={max_l:.3f})")
    return path


def generate_textures() -> dict[str, str]:
    """Generate four 512x512 stylized matte travel-poster desert textures."""
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float64)
    u, v = np.meshgrid(lin, lin)

    def h_blk(c_arr, r_arr, s):
        val = np.sin(c_arr * 127.1 + r_arr * 311.7 + s * 74.7) * 43758.5453123
        return val - np.floor(val)

    # 1) windmill_pump_wood.png — Sun-bleached ranch cedar (#9B6F49 -> #BA936A)
    planks = 4
    plank_idx = np.floor(u * planks).astype(np.int32) % planks
    pu = (u * planks) % 1.0
    p_tone = 0.90 + 0.16 * h_blk(plank_idx, np.zeros_like(plank_idx), 7.3)
    bleach = _fbm_grid(u, v, 5, 3, 3, 19.4)
    grain_warp = (_fbm_grid(u, v, 6, 3, 2, 31.1) - 0.5) * 0.14
    rings = np.sin((u * 22.0 + grain_warp * 10.0) * math.tau) * 0.5 + 0.5
    streaks = _fbm_grid(u, v, 16, 4, 3, 47.8)
    seam_d = np.minimum(pu, 1.0 - pu)
    seam = np.clip(seam_d / 0.04, 0.0, 1.0)
    seam_sm = 0.74 + 0.26 * (seam * seam * (3.0 - 2.0 * seam))

    c_warm = hex_srgb(0xA4744B)
    c_bleach = hex_srgb(0xC2A382)
    b_mix = np.clip((bleach - 0.35) * 0.85, 0.0, 0.55)
    w_var = (0.90 + 0.12 * streaks + 0.05 * (rings - 0.5)) * p_tone * seam_sm
    wood_rgb = np.stack([
        (c_warm[0] * (1.0 - b_mix) + c_bleach[0] * b_mix) * w_var,
        (c_warm[1] * (1.0 - b_mix) + c_bleach[1] * b_mix) * w_var,
        (c_warm[2] * (1.0 - b_mix) + c_bleach[2] * b_mix) * w_var,
    ], axis=-1)
    p_wood = _save_png("windmill_pump_wood.png", wood_rgb)

    # 2) windmill_pump_metal.png — Matte galvanized slate-silver steel (#95A0AA)
    #    with bold desert red-ochre tip stripe (#C45238) across V in [0.76, 0.93].
    spangle = _fbm_grid(u, v, 8, 8, 3, 61.2)
    brush = _fbm_grid(u, v, 4, 20, 2, 73.5)
    rib_line = 0.96 + 0.04 * np.sin(u * 6.0 * math.tau)
    m_var = (0.92 + 0.11 * spangle + 0.05 * (brush - 0.5)) * rib_line

    c_galv = hex_srgb(0x95A0AA)
    c_ochre = hex_srgb(0xC45238)
    c_seam = hex_srgb(0x5B6673)

    in_stripe = ((v >= 0.76) & (v <= 0.93)).astype(np.float64)
    # Subtle soft border / rivet band at stripe edges
    edge_band = (
        ((v >= 0.745) & (v < 0.76)) | ((v > 0.93) & (v <= 0.945))
    ).astype(np.float64)
    base_fac = 1.0 - in_stripe - edge_band

    mr = (c_galv[0] * base_fac + c_ochre[0] * in_stripe + c_seam[0] * edge_band) * m_var
    mg = (c_galv[1] * base_fac + c_ochre[1] * in_stripe + c_seam[1] * edge_band) * m_var
    mb = (c_galv[2] * base_fac + c_ochre[2] * in_stripe + c_seam[2] * edge_band) * m_var
    metal_rgb = np.stack([mr, mg, mb], axis=-1)
    p_metal = _save_png("windmill_pump_metal.png", metal_rgb)

    # 3) windmill_pump_stone.png — Warm carved Redrock sandstone courses (#D2945B / #B86E43)
    rows = 4
    wob_v = (_fbm_grid(u, v, 4, 4, 2, 11.3) - 0.5) * 0.016
    wob_u = (_fbm_grid(u, v, 4, 4, 2, 15.7) - 0.5) * 0.012
    vv = (v + wob_v) % 1.0
    uu = (u + wob_u) % 1.0
    row = np.floor(vv * rows).astype(np.int32) % rows
    v_loc = (vv * rows) % 1.0

    cols = 3
    row_off = ((row % 2) * 0.5 + (row == 2) * 0.22) / cols
    u_shift = (uu + row_off) % 1.0
    col = np.floor(u_shift * cols).astype(np.int32) % cols
    u_loc = (u_shift * cols) % 1.0

    tone = 0.89 + 0.18 * h_blk(col, row, 23.1)
    strata = np.sin((v * 14.0 + _fbm_grid(u, v, 4, 4, 2, 27.9) * 1.6) * math.tau) * 0.5 + 0.5
    grain = 0.94 + 0.10 * _fbm_grid(u, v, 8, 8, 3, 39.4)
    bevel = (
        1.0
        + 0.05 * np.clip((v_loc - 0.84) / 0.12, 0.0, 1.0)
        - 0.05 * np.clip((0.14 - v_loc) / 0.12, 0.0, 1.0)
    )

    edge_v = np.minimum(v_loc, 1.0 - v_loc)
    edge_u = np.minimum(u_loc, 1.0 - u_loc) * (rows / cols)
    mortar_w = 0.058
    m_fac = np.minimum(np.clip(edge_v / mortar_w, 0.0, 1.0), np.clip(edge_u / mortar_w, 0.0, 1.0))
    m_sm = m_fac * m_fac * (3.0 - 2.0 * m_fac)

    c_sand_hi = hex_srgb(0xD4965C)
    c_sand_lo = hex_srgb(0xB86D42)
    c_mortar = hex_srgb(0x88583D)
    s_mix = 0.30 + 0.45 * strata
    sr = (c_sand_lo[0] * (1.0 - s_mix) + c_sand_hi[0] * s_mix) * tone * grain * bevel
    sg = (c_sand_lo[1] * (1.0 - s_mix) + c_sand_hi[1] * s_mix) * tone * grain * bevel
    sb = (c_sand_lo[2] * (1.0 - s_mix) + c_sand_hi[2] * s_mix) * tone * grain * bevel
    stone_rgb = np.stack([
        c_mortar[0] + (sr - c_mortar[0]) * m_sm,
        c_mortar[1] + (sg - c_mortar[1]) * m_sm,
        c_mortar[2] + (sb - c_mortar[2]) * m_sm,
    ], axis=-1)
    p_stone = _save_png("windmill_pump_stone.png", stone_rgb)

    # 4) windmill_pump_water.png — Matte turquoise oasis trough water (#30A6A4 -> #58C8C0)
    wave_a = _fbm_grid(u, v, 6, 10, 3, 83.1)
    ripples = np.sin((v * 10.0 + wave_a * 2.2) * math.tau) * 0.5 + 0.5
    w_mix = np.clip(0.30 + 0.42 * wave_a + 0.22 * ripples, 0.0, 1.0)
    c_deep = hex_srgb(0x288C92)
    c_lit = hex_srgb(0x57C8C0)
    water_rgb = np.stack([
        c_deep[0] * (1.0 - w_mix) + c_lit[0] * w_mix,
        c_deep[1] * (1.0 - w_mix) + c_lit[1] * w_mix,
        c_deep[2] * (1.0 - w_mix) + c_lit[2] * w_mix,
    ], axis=-1)
    p_water = _save_png("windmill_pump_water.png", water_rgb)

    return {
        "wood": p_wood,
        "metal": p_metal,
        "stone": p_stone,
        "water": p_water,
    }


# ---------------------------------------------------------------------------
# Materials (all OPAQUE matte: roughness=0.96, metallic=0.0, specular=0.0)
# ---------------------------------------------------------------------------

MAT_WOOD = 0        # windmill_pump_wood.png (sun-bleached ranch cedar)
MAT_WOOD_DARK = 1   # windmill_pump_wood.png tinted slightly weathered darker cedar
MAT_METAL = 2       # windmill_pump_metal.png (galvanized slate-silver + red-ochre stripe)
MAT_STONE = 3       # windmill_pump_stone.png (warm carved Redrock sandstone)
MAT_WATER = 4       # windmill_pump_water.png (matte turquoise oasis water)
MAT_IRON = 5        # cast-iron pump cylinder, spout, gearbox, hub & rod (#475262)
MAT_OCHRE = 6       # red-ochre painted ranch accent (#C45238)

MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("RanchCedar", "wood", None),
    ("RanchCedarDark", "wood", 0xD2B8A0),
    ("GalvanizedBlade", "metal", None),
    ("DesertSandstone", "stone", None),
    ("OasisWater", "water", None),
    ("CastIron", None, 0x475262),
    ("RedOchre", None, 0xC45238),
]


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    for name, tex_key, tint_hex in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=name)
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        nodes.clear()
        out = nodes.new(type="ShaderNodeOutputMaterial")
        bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")

        vc = nodes.new(type="ShaderNodeVertexColor")
        vc.layer_name = "Col"

        if tex_key is not None:
            tex = nodes.new(type="ShaderNodeTexImage")
            tex.image = bpy.data.images.load(tex_paths[tex_key], check_existing=True)
            tex.image.reload()
            src_socket = tex.outputs["Color"]
            if tint_hex is not None:
                tint_node = nodes.new(type="ShaderNodeRGB")
                tint_node.outputs[0].default_value = hex_lin_rgba(tint_hex)
                m_tint = nodes.new(type="ShaderNodeMix")
                m_tint.data_type = "RGBA"
                m_tint.blend_type = "MULTIPLY"
                m_tint.inputs["Factor"].default_value = 1.0
                links.new(src_socket, m_tint.inputs["A"])
                links.new(tint_node.outputs[0], m_tint.inputs["B"])
                src_socket = m_tint.outputs["Result"]
        else:
            rgb = nodes.new(type="ShaderNodeRGB")
            rgb.outputs[0].default_value = hex_lin_rgba(tint_hex or 0xCCCCCC)
            src_socket = rgb.outputs[0]

        mix_ao = nodes.new(type="ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0
        links.new(src_socket, mix_ao.inputs["A"])
        links.new(vc.outputs["Color"], mix_ao.inputs["B"])
        links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])

        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# Watertight outward-wound BMesh primitives
# ---------------------------------------------------------------------------


def _face_normal(pts: list[Vector]) -> Vector:
    n = Vector((0.0, 0.0, 0.0))
    count = len(pts)
    for i in range(count):
        a = pts[i]
        b = pts[(i + 1) % count]
        n.x += (a.y - b.y) * (a.z + b.z)
        n.y += (a.z - b.z) * (a.x + b.x)
        n.z += (a.x - b.x) * (a.y + b.y)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _auto_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_STONE:
        su, sv = 1.0 / 1.65, 1.0 / 1.25
    elif mat_idx in (MAT_WOOD, MAT_WOOD_DARK):
        su, sv = 0.65, 0.55
    elif mat_idx == MAT_METAL:
        # Keep auto-mapped galvanized parts cleanly in the steel band V in [0.08, 0.62]
        if az >= ax and az >= ay:
            return ((p.x * 0.45) % 1.0, 0.10 + ((p.y * 0.45) % 0.52))
        if ax >= ay:
            return ((p.y * 0.45) % 1.0, 0.10 + ((p.z * 0.45) % 0.52))
        return ((p.x * 0.45) % 1.0, 0.10 + ((p.z * 0.45) % 0.52))
    elif mat_idx == MAT_WATER:
        su, sv = 0.85, 0.85
    else:
        su, sv = 0.50, 0.50

    if az >= ax and az >= ay:
        return (p.x * su, p.y * sv)
    if ax >= ay:
        return (p.y * su, p.z * sv)
    return (p.x * su, p.z * sv)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: list[Vector],
    mat_idx: int,
    cols: list[tuple[float, float, float, float]] | tuple[float, float, float, float],
    expected_out: Vector | None = None,
    explicit_uvs: list[tuple[float, float]] | None = None,
) -> bmesh.types.BMFace:
    pts = [Vector(p) for p in pts]
    col_list = [cols] * len(pts) if isinstance(cols, tuple) else list(cols)
    uv_list = list(explicit_uvs) if explicit_uvs is not None else None
    n = _face_normal(pts)
    if expected_out is not None and n.dot(expected_out) < 0.0:
        pts = list(reversed(pts))
        col_list = list(reversed(col_list))
        if uv_list is not None:
            uv_list = list(reversed(uv_list))
        n = -n
    verts = [bm.verts.new(p) for p in pts]
    face = bm.faces.new(verts)
    face.normal_update()
    if expected_out is not None and face.normal.dot(expected_out) < 0.0:
        face.normal_flip()
        face.normal_update()
        n = face.normal.copy()
    assert expected_out is None or face.normal.dot(expected_out) > 0.0, (
        f"face normal {face.normal} does not face expected_out {expected_out}"
    )
    face.material_index = mat_idx
    face.smooth = True
    for i, (loop, p, c) in enumerate(zip(face.loops, pts, col_list)):
        loop[uv_layer].uv = uv_list[i] if uv_list is not None else _auto_uv(p, n, mat_idx)
        loop[col_layer] = c
    return face


def add_box(
    bm,
    uv,
    col,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    c_bot=None,
    c_top=None,
) -> None:
    """Watertight 6-face outward-wound axis-aligned box."""
    assert x0 < x1 and y0 < y1 and z0 < z1, f"invalid box: ({x0},{x1}) ({y0},{y1}) ({z0},{z1})"
    if c_bot is None:
        c_bot = ao_col(0.84, 0.05)
    if c_top is None:
        c_top = ao_col(0.98, 0.0)
    p000 = Vector((x0, y0, z0))
    p100 = Vector((x1, y0, z0))
    p110 = Vector((x1, y1, z0))
    p010 = Vector((x0, y1, z0))
    p001 = Vector((x0, y0, z1))
    p101 = Vector((x1, y0, z1))
    p111 = Vector((x1, y1, z1))
    p011 = Vector((x0, y1, z1))
    quads = [
        ([p000, p100, p101, p001], [c_bot, c_bot, c_top, c_top], Vector((0, -1, 0))),
        ([p110, p010, p011, p111], [c_bot, c_bot, c_top, c_top], Vector((0, 1, 0))),
        ([p010, p000, p001, p011], [c_bot, c_bot, c_top, c_top], Vector((-1, 0, 0))),
        ([p100, p110, p111, p101], [c_bot, c_bot, c_top, c_top], Vector((1, 0, 0))),
        ([p001, p101, p111, p011], [c_top] * 4, Vector((0, 0, 1))),
        ([p010, p110, p100, p000], [c_bot] * 4, Vector((0, 0, -1))),
    ]
    for pts, cols, exp in quads:
        add_face(bm, uv, col, pts, mat_idx, cols, exp)


def add_frustum(
    bm,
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
    c_bot,
    c_top,
) -> None:
    """Watertight 6-face outward-wound tapered rectangular frustum."""
    assert bx0 < bx1 and by0 < by1 and tx0 < tx1 and ty0 < ty1 and z0 < z1
    b00 = Vector((bx0, by0, z0))
    b10 = Vector((bx1, by0, z0))
    b11 = Vector((bx1, by1, z0))
    b01 = Vector((bx0, by1, z0))
    t00 = Vector((tx0, ty0, z1))
    t10 = Vector((tx1, ty0, z1))
    t11 = Vector((tx1, ty1, z1))
    t01 = Vector((tx0, ty1, z1))
    add_face(bm, uv, col, [b00, b10, t10, t00], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((0, -1, 0)))
    add_face(bm, uv, col, [b11, b01, t01, t11], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((0, 1, 0)))
    add_face(bm, uv, col, [b01, b00, t00, t01], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((-1, 0, 0)))
    add_face(bm, uv, col, [b10, b11, t11, t10], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((1, 0, 0)))
    add_face(bm, uv, col, [t00, t10, t11, t01], mat_idx, [c_top] * 4, Vector((0, 0, 1)))
    add_face(bm, uv, col, [b01, b11, b10, b00], mat_idx, [c_bot] * 4, Vector((0, 0, -1)))


def add_oriented_beam(
    bm,
    uv,
    col,
    a: Vector,
    b: Vector,
    half_w: float,
    half_h: float,
    mat_idx: int,
    c_bot,
    c_top,
) -> None:
    """Watertight 6-face outward-wound beam from point a to point b."""
    axis = b - a
    if axis.length < 1e-6:
        return
    fwd = axis.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    right = fwd.cross(ref).normalized()
    up = right.cross(fwd).normalized()

    def ring(p: Vector) -> list[Vector]:
        return [
            p - right * half_w - up * half_h,
            p + right * half_w - up * half_h,
            p + right * half_w + up * half_h,
            p - right * half_w + up * half_h,
        ]

    r0 = ring(a)
    r1 = ring(b)
    center = (a + b) * 0.5
    sides = [
        ([r0[0], r0[1], r1[1], r1[0]], -up, [c_bot, c_bot, c_bot, c_bot]),
        ([r0[1], r0[2], r1[2], r1[1]], right, [c_bot, c_top, c_top, c_bot]),
        ([r0[2], r0[3], r1[3], r1[2]], up, [c_top, c_top, c_top, c_top]),
        ([r0[3], r0[0], r1[0], r1[3]], -right, [c_top, c_bot, c_bot, c_top]),
    ]
    for pts, exp, cols in sides:
        add_face(bm, uv, col, pts, mat_idx, cols, exp)
    add_face(bm, uv, col, [r0[3], r0[2], r0[1], r0[0]], mat_idx, [c_bot] * 4, a - center)
    add_face(bm, uv, col, [r1[0], r1[1], r1[2], r1[3]], mat_idx, [c_top] * 4, b - center)


def add_cylinder_axis(
    bm,
    uv,
    col,
    a: Vector,
    b: Vector,
    r0: float,
    r1: float,
    segs: int,
    mat_idx: int,
    c0,
    c1,
) -> None:
    """Watertight tapered cylinder / frustum along arbitrary axis a -> b."""
    axis = b - a
    length = axis.length
    assert length > 1e-6 and r0 > 0.0 and r1 > 0.0 and segs >= 3
    fwd = axis / length
    ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u_ax = fwd.cross(ref).normalized()
    v_ax = fwd.cross(u_ax).normalized()

    ring0 = [
        a + (u_ax * math.cos(i * math.tau / segs) + v_ax * math.sin(i * math.tau / segs)) * r0
        for i in range(segs)
    ]
    ring1 = [
        b + (u_ax * math.cos(i * math.tau / segs) + v_ax * math.sin(i * math.tau / segs)) * r1
        for i in range(segs)
    ]
    for i in range(segs):
        j = (i + 1) % segs
        ang = (i + 0.5) * math.tau / segs
        exp = u_ax * math.cos(ang) + v_ax * math.sin(ang)
        add_face(bm, uv, col, [ring0[i], ring0[j], ring1[j], ring1[i]], mat_idx, [c0, c0, c1, c1], exp)
    add_face(bm, uv, col, list(reversed(ring0)), mat_idx, [c0] * segs, -fwd)
    add_face(bm, uv, col, ring1, mat_idx, [c1] * segs, fwd)


def add_wheel_ring_y(
    bm,
    uv,
    col,
    center: Vector,
    radius: float,
    half_rad: float,
    half_y: float,
    segs: int,
    mat_idx: int,
    c_in,
    c_out,
) -> None:
    """Watertight closed 3D polygonal steel rim ring in the XZ plane (facing -Y)."""
    rings: list[list[Vector]] = []
    for i in range(segs):
        ang = i * math.tau / segs
        ca, sa = math.cos(ang), math.sin(ang)
        rad_dir = Vector((ca, 0.0, sa))
        y_dir = Vector((0.0, 1.0, 0.0))
        p_mid = center + rad_dir * radius
        rings.append([
            p_mid - rad_dir * half_rad - y_dir * half_y,  # 0: inner front
            p_mid + rad_dir * half_rad - y_dir * half_y,  # 1: outer front
            p_mid + rad_dir * half_rad + y_dir * half_y,  # 2: outer back
            p_mid - rad_dir * half_rad + y_dir * half_y,  # 3: inner back
        ])

    for i in range(segs):
        j = (i + 1) % segs
        ang = (i + 0.5) * math.tau / segs
        rad_mid = Vector((math.cos(ang), 0.0, math.sin(ang)))
        ri, rj = rings[i], rings[j]
        # Front (-Y), Outer (+rad), Back (+Y), Inner (-rad)
        add_face(bm, uv, col, [ri[0], ri[1], rj[1], rj[0]], mat_idx, [c_in, c_out, c_out, c_in], Vector((0, -1, 0)))
        add_face(bm, uv, col, [ri[1], ri[2], rj[2], rj[1]], mat_idx, [c_out] * 4, rad_mid)
        add_face(bm, uv, col, [ri[2], ri[3], rj[3], rj[2]], mat_idx, [c_out, c_in, c_in, c_out], Vector((0, 1, 0)))
        add_face(bm, uv, col, [ri[3], ri[0], rj[0], rj[3]], mat_idx, [c_in] * 4, -rad_mid)


def add_turbine_blade(
    bm,
    uv,
    col,
    hub_center: Vector,
    angle_rad: float,
    r_inner: float,
    r_outer: float,
    w_inner: float,
    w_outer: float,
    thick: float,
    pitch_deg: float,
    mat_idx: int,
) -> None:
    """Solid watertight 2-segment cambered 3D pitched turbine blade (zero paper-thin sheets!).

    UVs map V linearly from 0.05 (root) to 0.98 (outer tip) so `windmill_pump_metal.png`
    paints crisp matte galvanized steel with a bold concentric red-ochre tip stripe!
    """
    ca, sa = math.cos(angle_rad), math.sin(angle_rad)
    rad = Vector((ca, 0.0, sa))          # outward radial
    tan = Vector((-sa, 0.0, ca))         # tangential in wheel plane
    fwd = Vector((0.0, -1.0, 0.0))       # front (-Y)

    # Pitch the blade chord around its radial axis so wind catches it cleanly
    pr = math.radians(pitch_deg)
    cp, sp = math.cos(pr), math.sin(pr)
    chord_dir = tan * cp + fwd * sp      # across blade width
    thick_dir = (-tan * sp + fwd * cp).normalized()  # normal to front blade face

    r_mid = r_inner + (r_outer - r_inner) * 0.56
    w_mid = w_inner + (w_outer - w_inner) * 0.58
    ht = thick * 0.5

    # Slight aerodynamic scoop camber in the middle station
    stations = [
        (r_inner, w_inner * 0.5, 0.00, 0.06, ao_col(0.84, 0.04)),
        (r_mid,   w_mid * 0.5,   0.025, 0.58, ao_col(0.94, 0.01)),
        (r_outer, w_outer * 0.5, -0.010, 0.98, ao_col(1.00, 0.0, 0.02)),
    ]

    rings: list[list[Vector]] = []
    ring_uvs: list[float] = []
    ring_cols: list[tuple[float, float, float, float]] = []
    for r_pos, hw, camb, v_uv, vc in stations:
        p = hub_center + rad * r_pos + thick_dir * camb
        # 4 corners: 0=lead-front, 1=trail-front, 2=trail-back, 3=lead-back
        rings.append([
            p - chord_dir * hw + thick_dir * ht,
            p + chord_dir * hw + thick_dir * ht,
            p + chord_dir * hw - thick_dir * ht,
            p - chord_dir * hw - thick_dir * ht,
        ])
        ring_uvs.append(v_uv)
        ring_cols.append(vc)

    for s in range(len(rings) - 1):
        r0, r1 = rings[s], rings[s + 1]
        v0, v1 = ring_uvs[s], ring_uvs[s + 1]
        c0, c1 = ring_cols[s], ring_cols[s + 1]
        c_back0 = ao_col(max(0.76, c0[0] - 0.08), 0.06)
        c_back1 = ao_col(max(0.78, c1[0] - 0.08), 0.06)

        # Front face (+thick_dir)
        add_face(
            bm, uv, col, [r0[0], r0[1], r1[1], r1[0]], mat_idx,
            [c0, c0, c1, c1], thick_dir,
            explicit_uvs=[(0.12, v0), (0.88, v0), (0.88, v1), (0.12, v1)],
        )
        # Trailing edge (+chord_dir)
        add_face(
            bm, uv, col, [r0[1], r0[2], r1[2], r1[1]], mat_idx,
            [c0, c_back0, c_back1, c1], chord_dir,
            explicit_uvs=[(0.88, v0), (0.94, v0), (0.94, v1), (0.88, v1)],
        )
        # Back face (-thick_dir)
        add_face(
            bm, uv, col, [r0[2], r0[3], r1[3], r1[2]], mat_idx,
            [c_back0, c_back0, c_back1, c_back1], -thick_dir,
            explicit_uvs=[(0.88, v0), (0.12, v0), (0.12, v1), (0.88, v1)],
        )
        # Leading edge (-chord_dir)
        add_face(
            bm, uv, col, [r0[3], r0[0], r1[0], r1[3]], mat_idx,
            [c_back0, c0, c1, c_back1], -chord_dir,
            explicit_uvs=[(0.06, v0), (0.12, v0), (0.12, v1), (0.06, v1)],
        )

    # Watertight root & tip end caps
    add_face(
        bm, uv, col, [rings[0][3], rings[0][2], rings[0][1], rings[0][0]], mat_idx,
        [ring_cols[0]] * 4, -rad,
        explicit_uvs=[(0.12, 0.06), (0.88, 0.06), (0.88, 0.10), (0.12, 0.10)],
    )
    add_face(
        bm, uv, col, [rings[-1][0], rings[-1][1], rings[-1][2], rings[-1][3]], mat_idx,
        [ring_cols[-1]] * 4, rad,
        explicit_uvs=[(0.12, 0.96), (0.88, 0.96), (0.88, 0.99), (0.12, 0.99)],
    )


def add_tail_vane(
    bm,
    uv,
    col,
    cx: float,
    y0: float,
    y1: float,
    z_mid: float,
    h0: float,
    h1: float,
    thick: float,
    mat_idx: int,
) -> None:
    """Watertight solid 3D trapezoidal ranch tail rudder vane with red-ochre trailing stripe."""
    ht = thick * 0.5
    p_fl_b = Vector((cx - ht, y0, z_mid - h0 * 0.5))
    p_fl_t = Vector((cx - ht, y0, z_mid + h0 * 0.5))
    p_bl_t = Vector((cx - ht, y1, z_mid + h1 * 0.5))
    p_bl_b = Vector((cx - ht, y1, z_mid - h1 * 0.5))

    p_fr_b = Vector((cx + ht, y0, z_mid - h0 * 0.5))
    p_fr_t = Vector((cx + ht, y0, z_mid + h0 * 0.5))
    p_br_t = Vector((cx + ht, y1, z_mid + h1 * 0.5))
    p_br_b = Vector((cx + ht, y1, z_mid - h1 * 0.5))

    c_bot = ao_col(0.84, 0.04)
    c_top = ao_col(0.99, 0.0, 0.02)

    # Map V along Y (0.06 at front -> 0.96 at trailing edge) so the red-ochre stripe
    # paints a crisp bold vertical band across the rear of the tail rudder!
    add_face(
        bm, uv, col, [p_fl_b, p_bl_b, p_bl_t, p_fl_t], mat_idx,
        [c_bot, c_bot, c_top, c_top], Vector((-1, 0, 0)),
        explicit_uvs=[(0.10, 0.06), (0.10, 0.97), (0.90, 0.97), (0.90, 0.06)],
    )
    add_face(
        bm, uv, col, [p_br_b, p_fr_b, p_fr_t, p_br_t], mat_idx,
        [c_bot, c_bot, c_top, c_top], Vector((1, 0, 0)),
        explicit_uvs=[(0.10, 0.97), (0.10, 0.06), (0.90, 0.06), (0.90, 0.97)],
    )
    # Top, bottom, front, back edge faces
    add_face(
        bm, uv, col, [p_fl_t, p_bl_t, p_br_t, p_fr_t], mat_idx,
        [c_top] * 4, Vector((0, 0, 1)),
        explicit_uvs=[(0.1, 0.06), (0.1, 0.97), (0.2, 0.97), (0.2, 0.06)],
    )
    add_face(
        bm, uv, col, [p_bl_b, p_fl_b, p_fr_b, p_br_b], mat_idx,
        [c_bot] * 4, Vector((0, 0, -1)),
        explicit_uvs=[(0.1, 0.97), (0.1, 0.06), (0.2, 0.06), (0.2, 0.97)],
    )
    add_face(
        bm, uv, col, [p_fr_b, p_fl_b, p_fl_t, p_fr_t], mat_idx,
        [c_bot, c_bot, c_top, c_top], Vector((0, -1, 0)),
        explicit_uvs=[(0.1, 0.06), (0.2, 0.06), (0.2, 0.20), (0.1, 0.20)],
    )
    add_face(
        bm, uv, col, [p_bl_b, p_br_b, p_br_t, p_bl_t], mat_idx,
        [c_bot, c_bot, c_top, c_top], Vector((0, 1, 0)),
        explicit_uvs=[(0.1, 0.94), (0.2, 0.94), (0.2, 0.98), (0.1, 0.98)],
    )


# ---------------------------------------------------------------------------
# Main model builder: pp_windmill_pump (Pass 1 Draft)
# ---------------------------------------------------------------------------


def build_windmill_pump(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Tower center slightly shifted to -X so the tower + beside sandstone watering trough
    # sit balanced around origin inside a crisp ~3.8 x 3.8 m footprint.
    tx, ty = -0.50, -0.15

    # Tapered 4-leg geometry: half-spread at Z=0.0 is 0.94 m (1.88 m base),
    # tapering cleanly to 0.31 m at Z=8.95 m (0.62 m crown).
    z_foot_top = 0.50
    z_plat = 8.92
    half_base = 0.94
    half_top = 0.31

    def leg_xy(z: float, sx: float, sy: float) -> Vector:
        t = z / z_plat
        h = half_base + (half_top - half_base) * t
        return Vector((tx + sx * h, ty + sy * h, z))

    # 1) Four buried battered sandstone footings (Z = -1.60 .. +0.52 m, closed caps)
    #    + cast-iron base anchor collars
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            p_gnd = leg_xy(0.0, sx, sy)
            p_top = leg_xy(z_foot_top, sx, sy)
            # Buried battered sandstone pier
            add_frustum(
                bm, uv, col,
                p_gnd.x - 0.34, p_gnd.x + 0.34, p_gnd.y - 0.34, p_gnd.y + 0.34, FOOT_Z0,
                p_top.x - 0.23, p_top.x + 0.23, p_top.y - 0.23, p_top.y + 0.23, z_foot_top - 0.04,
                MAT_STONE, ao_col(0.66, 0.08), ao_col(0.92, 0.02),
            )
            # Chamfered sandstone plinth cap
            add_frustum(
                bm, uv, col,
                p_top.x - 0.26, p_top.x + 0.26, p_top.y - 0.26, p_top.y + 0.26, z_foot_top - 0.04,
                p_top.x - 0.20, p_top.x + 0.20, p_top.y - 0.20, p_top.y + 0.20, z_foot_top + 0.05,
                MAT_STONE, ao_col(0.84, 0.04), ao_col(0.98),
            )
            # Cast-iron timber boot collar
            p_boot0 = leg_xy(z_foot_top + 0.03, sx, sy)
            p_boot1 = leg_xy(z_foot_top + 0.34, sx, sy)
            add_oriented_beam(
                bm, uv, col, p_boot0, p_boot1, 0.118, 0.118,
                MAT_IRON, ao_col(0.76, 0.06), ao_col(0.92),
            )

    # 2) Four heavy tapered sun-bleached cedar corner posts (Z = +0.44 .. +9.02 m)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            p0 = leg_xy(z_foot_top - 0.06, sx, sy)
            p1 = leg_xy(z_plat + 0.10, sx, sy)
            add_oriented_beam(
                bm, uv, col, p0, p1, 0.095, 0.095,
                MAT_WOOD, ao_col(0.80, 0.05), ao_col(0.98, 0.0, 0.02),
            )

    # 3) Horizontal cedar girts & diagonal X-bracing across 5 bays
    #    Bay Z levels: base=0.58, g1=2.18, g2=3.84, g3=5.52, g4=7.22, top=8.86
    girt_zs = [2.18, 3.84, 5.52, 7.22, 8.86]
    bay_zs = [0.62] + girt_zs

    # Face definitions: (name, (sx0, sy0), (sx1, sy1), outward_normal_2d)
    faces_4 = [
        ("front", (-1.0, -1.0), (1.0, -1.0), Vector((0.0, -1.0, 0.0))),
        ("right", (1.0, -1.0),  (1.0, 1.0),  Vector((1.0, 0.0, 0.0))),
        ("back",  (1.0, 1.0),   (-1.0, 1.0), Vector((0.0, 1.0, 0.0))),
        ("left",  (-1.0, 1.0),  (-1.0, -1.0), Vector((-1.0, 0.0, 0.0))),
    ]

    for zi, gz in enumerate(girt_zs):
        c_g0 = ao_col(0.80 + 0.03 * zi, 0.04)
        c_g1 = ao_col(0.90 + 0.02 * zi, 0.01)
        for _, (sx0, sy0), (sx1, sy1), _ in faces_4:
            pa = leg_xy(gz, sx0, sy0)
            pb = leg_xy(gz, sx1, sy1)
            add_oriented_beam(bm, uv, col, pa, pb, 0.058, 0.068, MAT_WOOD_DARK, c_g0, c_g1)

    for bi in range(len(bay_zs) - 1):
        za, zb = bay_zs[bi], bay_zs[bi + 1]
        c_b0 = ao_col(0.78 + 0.03 * bi, 0.05)
        c_b1 = ao_col(0.90 + 0.02 * bi, 0.01)
        for fname, (sx0, sy0), (sx1, sy1), out_n in faces_4:
            p00 = leg_xy(za + 0.06, sx0, sy0)
            p10 = leg_xy(za + 0.06, sx1, sy1)
            p01 = leg_xy(zb - 0.06, sx0, sy0)
            p11 = leg_xy(zb - 0.06, sx1, sy1)
            if bi == 0 and fname == "right":
                # Keep lower right bay open around Z = 1.15 m for the cast-iron water delivery
                # pipe passing to the sandstone trough; add upper chevron knee-braces instead!
                mid_top = (p01 + p11) * 0.5
                p0_mid = leg_xy(1.38, sx0, sy0)
                p1_mid = leg_xy(1.38, sx1, sy1)
                add_oriented_beam(bm, uv, col, p0_mid, mid_top, 0.044, 0.044, MAT_WOOD, c_b0, c_b1)
                add_oriented_beam(bm, uv, col, p1_mid, mid_top, 0.044, 0.044, MAT_WOOD, c_b0, c_b1)
            else:
                # Slight 2.2 cm normal offset between the two crossing diagonals prevents Z-fighting
                off_a = out_n * 0.022
                off_b = -out_n * 0.022
                add_oriented_beam(bm, uv, col, p00 + off_a, p11 + off_a, 0.042, 0.042, MAT_WOOD, c_b0, c_b1)
                add_oriented_beam(bm, uv, col, p10 + off_b, p01 + off_b, 0.042, 0.042, MAT_WOOD, c_b0, c_b1)

    # 4) Timber maintenance ladder climbing the -X face (heroic ranch detail!)
    lad_y0, lad_y1 = ty - 0.23, ty + 0.23
    for ly in (lad_y0, lad_y1):
        p_bot = Vector((leg_xy(0.28, -1.0, 0.0).x - 0.14, ly, 0.28))
        p_top = Vector((leg_xy(z_plat + 0.08, -1.0, 0.0).x - 0.14, ly, z_plat + 0.08))
        add_oriented_beam(bm, uv, col, p_bot, p_top, 0.036, 0.042, MAT_WOOD_DARK, ao_col(0.78, 0.05), ao_col(0.95))
    n_rungs = 16
    for ri in range(n_rungs):
        rz = 0.62 + ri * ((z_plat - 0.85) / (n_rungs - 1))
        rx = leg_xy(rz, -1.0, 0.0).x - 0.14
        add_oriented_beam(
            bm, uv, col,
            Vector((rx, lad_y0 - 0.02, rz)),
            Vector((rx, lad_y1 + 0.02, rz)),
            0.026, 0.026, MAT_WOOD, ao_col(0.84, 0.04), ao_col(0.96),
        )

    # 5) Top Service Platform, Knee Corbels & Safety Railing (Z = 8.92 .. 9.72 m)
    #    Front edge stops at y = ty - 0.60 so the turbine wheel at y = ty - 0.90 has clean clearance.
    px0, px1 = tx - 0.72, tx + 0.72
    py0, py1 = ty - 0.60, ty + 0.72

    # 4 diagonal timber corbel brackets under platform corners
    for sx, cx_p in [(-1.0, px0 + 0.08), (1.0, px1 - 0.08)]:
        for sy, cy_p in [(-1.0, py0 + 0.08), (1.0, py1 - 0.08)]:
            p_leg = leg_xy(8.18, sx, sy)
            p_cor = Vector((cx_p, cy_p, z_plat - 0.06))
            add_oriented_beam(bm, uv, col, p_leg, p_cor, 0.048, 0.052, MAT_WOOD_DARK, ao_col(0.76, 0.06), ao_col(0.92))

    # 2 heavy platform bearer joists
    for jy in (ty - 0.34, ty + 0.34):
        add_box(bm, uv, col, px0 + 0.02, px1 - 0.02, jy - 0.06, jy + 0.06, z_plat - 0.12, z_plat, MAT_WOOD_DARK, ao_col(0.78, 0.06), ao_col(0.92))

    # 6 spaced solid cedar deck planks
    n_planks = 6
    plank_span = py1 - py0
    gap = 0.025
    pw = (plank_span - gap * (n_planks - 1)) / n_planks
    for pi in range(n_planks):
        y_a = py0 + pi * (pw + gap)
        add_box(
            bm, uv, col,
            px0, px1, y_a, y_a + pw, z_plat, z_plat + 0.065,
            MAT_WOOD, ao_col(0.84, 0.04), ao_col(0.99, 0.0, 0.02),
        )

    # Corner railing posts & safety rails on Left (-X), Back (+Y), Right (+X)
    z_rail_top = z_plat + 0.78
    z_rail_mid = z_plat + 0.42
    rail_posts = [
        (px0 + 0.06, py0 + 0.06),
        (px1 - 0.06, py0 + 0.06),
        (px1 - 0.06, py1 - 0.06),
        (px0 + 0.06, py1 - 0.06),
    ]
    for rpx, rpy in rail_posts:
        add_box(
            bm, uv, col,
            rpx - 0.045, rpx + 0.045, rpy - 0.045, rpy + 0.045,
            z_plat + 0.05, z_rail_top + 0.04,
            MAT_WOOD_DARK, ao_col(0.82, 0.04), ao_col(0.96),
        )
    # Top & mid rails on 3 sides (open on -Y front below wheel)
    for rz in (z_rail_mid, z_rail_top):
        # Back (+Y)
        add_box(bm, uv, col, px0 + 0.02, px1 - 0.02, py1 - 0.10, py1 - 0.02, rz - 0.038, rz + 0.038, MAT_WOOD, ao_col(0.86, 0.03), ao_col(0.98))
        # Left (-X)
        add_box(bm, uv, col, px0 + 0.02, px0 + 0.10, py0 + 0.04, py1 - 0.04, rz - 0.038, rz + 0.038, MAT_WOOD, ao_col(0.86, 0.03), ao_col(0.98))
        # Right (+X)
        add_box(bm, uv, col, px1 - 0.10, px1 - 0.02, py0 + 0.04, py1 - 0.04, rz - 0.038, rz + 0.038, MAT_WOOD, ao_col(0.86, 0.03), ao_col(0.98))

    # 6) Cast-Iron Masthead Collar, Swivel Turntable & Gearbox Housing (Z = 8.95 .. 10.35 m)
    z_hub = 10.00
    add_cylinder_axis(
        bm, uv, col,
        Vector((tx, ty, z_plat + 0.04)), Vector((tx, ty, z_hub - 0.24)),
        0.22, 0.15, 10, MAT_IRON, ao_col(0.78, 0.05), ao_col(0.94),
    )
    # Turntable collar ring
    add_cylinder_axis(
        bm, uv, col,
        Vector((tx, ty, z_hub - 0.34)), Vector((tx, ty, z_hub - 0.18)),
        0.25, 0.25, 10, MAT_METAL, ao_col(0.84, 0.03), ao_col(0.98),
    )
    # Oil-bath gearbox casing
    add_frustum(
        bm, uv, col,
        tx - 0.22, tx + 0.22, ty - 0.42, ty + 0.34, z_hub - 0.22,
        tx - 0.18, tx + 0.18, ty - 0.36, ty + 0.28, z_hub + 0.30,
        MAT_IRON, ao_col(0.78, 0.05), ao_col(0.96),
    )
    # Red-ochre painted gearbox dome cap
    add_frustum(
        bm, uv, col,
        tx - 0.20, tx + 0.20, ty - 0.38, ty + 0.30, z_hub + 0.28,
        tx - 0.13, tx + 0.13, ty - 0.26, ty + 0.20, z_hub + 0.42,
        MAT_OCHRE, ao_col(0.88), ao_col(1.00, 0.0, 0.02),
    )

    # 7) Horizontal Main Shaft, Hub Drum, Nose Spinner, Dual Rims & 12 Solid Blades
    #    Wheel plane centered at y_wheel = ty - 0.90 (facing Blender -Y -> glTF +Z!)
    y_wheel = ty - 0.90
    hub_center = Vector((tx, y_wheel, z_hub))

    # Main horizontal drive shaft from gearbox to hub
    add_cylinder_axis(
        bm, uv, col,
        Vector((tx, ty - 0.34, z_hub)), Vector((tx, y_wheel - 0.12, z_hub)),
        0.095, 0.095, 10, MAT_IRON, ao_col(0.80, 0.04), ao_col(0.96),
    )
    # Central wheel hub drum
    add_cylinder_axis(
        bm, uv, col,
        Vector((tx, y_wheel + 0.12, z_hub)), Vector((tx, y_wheel - 0.14, z_hub)),
        0.25, 0.23, 12, MAT_IRON, ao_col(0.82, 0.04), ao_col(0.96),
    )
    # Bold red-ochre conical nose spinner facing -Y
    add_cylinder_axis(
        bm, uv, col,
        Vector((tx, y_wheel - 0.13, z_hub)), Vector((tx, y_wheel - 0.32, z_hub)),
        0.19, 0.055, 12, MAT_OCHRE, ao_col(0.88), ao_col(1.00, 0.0, 0.02),
    )

    # 6 sturdy radial spoke arms connecting hub to outer rim
    r_inner_rim = 0.62
    r_outer_rim = 1.18
    r_wheel = 1.49  # D = 2.98 m (~3.0 m diameter), top reaches Z = 10.00 + 1.49 = 11.49 m!
    for si in range(6):
        ang = si * math.tau / 6.0 + math.radians(15.0)
        p_a = hub_center + Vector((math.cos(ang) * 0.20, 0.05, math.sin(ang) * 0.20))
        p_b = hub_center + Vector((math.cos(ang) * r_outer_rim, 0.05, math.sin(ang) * r_outer_rim))
        add_oriented_beam(bm, uv, col, p_a, p_b, 0.036, 0.036, MAT_IRON, ao_col(0.80, 0.04), ao_col(0.95))

    # Two watertight concentric structural steel rims (inner + outer)
    add_wheel_ring_y(
        bm, uv, col, hub_center + Vector((0.0, 0.04, 0.0)),
        r_inner_rim, 0.032, 0.036, 12, MAT_METAL, ao_col(0.84, 0.03), ao_col(0.96),
    )
    add_wheel_ring_y(
        bm, uv, col, hub_center + Vector((0.0, 0.04, 0.0)),
        r_outer_rim, 0.036, 0.040, 12, MAT_METAL, ao_col(0.86, 0.03), ao_col(0.98),
    )

    # 12 Bold Solid 3D Matte Galvanized Blades with Red-Ochre Tip Stripe!
    n_blades = 12
    for bi in range(n_blades):
        ang = bi * math.tau / n_blades
        add_turbine_blade(
            bm, uv, col,
            hub_center=hub_center,
            angle_rad=ang,
            r_inner=0.40,
            r_outer=r_wheel,
            w_inner=0.19,
            w_outer=0.58,
            thick=0.048,
            pitch_deg=26.0,
            mat_idx=MAT_METAL,
        )

    # 8) Tail Boom Truss & Solid 3D Ranch Rudder Vane (extending toward +Y)
    y_vane0 = ty + 1.24
    y_vane1 = ty + 2.48  # Y_max = -0.15 + 2.48 = +2.33 m
    # Central main tail boom
    add_oriented_beam(
        bm, uv, col,
        Vector((tx, ty + 0.28, z_hub + 0.02)),
        Vector((tx, y_vane1 - 0.05, z_hub + 0.06)),
        0.052, 0.052, MAT_IRON, ao_col(0.80, 0.04), ao_col(0.95),
    )
    # Upper & lower diagonal boom tie struts
    add_oriented_beam(
        bm, uv, col,
        Vector((tx, ty + 0.24, z_hub + 0.28)),
        Vector((tx, y_vane0 + 0.28, z_hub + 0.44)),
        0.032, 0.032, MAT_IRON, ao_col(0.82, 0.04), ao_col(0.96),
    )
    add_oriented_beam(
        bm, uv, col,
        Vector((tx, ty + 0.24, z_hub - 0.18)),
        Vector((tx, y_vane0 + 0.28, z_hub - 0.38)),
        0.032, 0.032, MAT_IRON, ao_col(0.78, 0.05), ao_col(0.94),
    )
    # Solid watertight trapezoidal rudder vane (thickness 0.062 m!)
    add_tail_vane(
        bm, uv, col,
        cx=tx, y0=y_vane0, y1=y_vane1,
        z_mid=z_hub + 0.06, h0=0.72, h1=1.34, thick=0.062,
        mat_idx=MAT_METAL,
    )
    # Cast-iron stiffener spine straps along top & bottom of tail vane
    add_oriented_beam(
        bm, uv, col,
        Vector((tx, y_vane0 - 0.02, z_hub + 0.06 + 0.36)),
        Vector((tx, y_vane1 + 0.02, z_hub + 0.06 + 0.67)),
        0.044, 0.036, MAT_IRON, ao_col(0.84, 0.04), ao_col(0.98),
    )
    add_oriented_beam(
        bm, uv, col,
        Vector((tx, y_vane0 - 0.02, z_hub + 0.06 - 0.36)),
        Vector((tx, y_vane1 + 0.02, z_hub + 0.06 - 0.67)),
        0.044, 0.036, MAT_IRON, ao_col(0.78, 0.05), ao_col(0.94),
    )

    # 9) Center Vertical Steel Pump Rod, Guide Collars, Cast-Iron Well Pump & Spout
    # Buried sandstone well-head pad under the central pump stand (Z = -1.60 .. +0.26 m)
    add_frustum(
        bm, uv, col,
        tx - 0.48, tx + 0.48, ty - 0.48, ty + 0.48, FOOT_Z0,
        tx - 0.38, tx + 0.38, ty - 0.38, ty + 0.38, 0.26,
        MAT_STONE, ao_col(0.68, 0.08), ao_col(0.94, 0.02),
    )
    # Cast-iron pump cylinder base flange & vertical pump barrel (Z = +0.24 .. +1.52 m)
    add_cylinder_axis(
        bm, uv, col,
        Vector((tx, ty, 0.24)), Vector((tx, ty, 0.46)),
        0.24, 0.17, 10, MAT_IRON, ao_col(0.76, 0.06), ao_col(0.90),
    )
    add_cylinder_axis(
        bm, uv, col,
        Vector((tx, ty, 0.44)), Vector((tx, ty, 1.48)),
        0.15, 0.135, 10, MAT_IRON, ao_col(0.80, 0.05), ao_col(0.95),
    )
    # Top stuffing-box cap + red-ochre pump head collar
    add_cylinder_axis(
        bm, uv, col,
        Vector((tx, ty, 1.46)), Vector((tx, ty, 1.62)),
        0.165, 0.115, 10, MAT_OCHRE, ao_col(0.86), ao_col(1.00),
    )
    # Vertical steel pump rod rising cleanly to the gearbox (Z = +1.58 .. +9.82 m)
    add_cylinder_axis(
        bm, uv, col,
        Vector((tx, ty, 1.58)), Vector((tx, ty, z_hub - 0.18)),
        0.052, 0.052, 8, MAT_IRON, ao_col(0.82, 0.04), ao_col(0.96),
    )
    # Wooden pump-rod guide crossbars & collars at three tower girt heights
    for gz in (2.18, 5.52, 8.86):
        h = half_base + (half_top - half_base) * (gz / z_plat)
        add_box(
            bm, uv, col,
            tx - h + 0.04, tx + h - 0.04, ty - 0.055, ty + 0.055, gz - 0.045, gz + 0.045,
            MAT_WOOD_DARK, ao_col(0.80, 0.05), ao_col(0.92),
        )
        add_box(
            bm, uv, col,
            tx - 0.10, tx + 0.10, ty - 0.10, ty + 0.10, gz - 0.07, gz + 0.07,
            MAT_IRON, ao_col(0.82, 0.04), ao_col(0.95),
        )

    # Horizontal cast-iron delivery pipe from pump barrel to sandstone watering trough (+X)
    z_pipe = 1.08
    x_spout = 1.08
    add_cylinder_axis(
        bm, uv, col,
        Vector((tx + 0.10, ty, z_pipe)), Vector((x_spout - 0.04, ty, z_pipe)),
        0.068, 0.068, 8, MAT_IRON, ao_col(0.80, 0.05), ao_col(0.96),
    )
    # Flanged cast-iron elbow & angled downward spout nozzle overhanging trough
    add_cylinder_axis(
        bm, uv, col,
        Vector((x_spout - 0.08, ty, z_pipe + 0.02)), Vector((x_spout + 0.05, ty, z_pipe - 0.16)),
        0.082, 0.066, 8, MAT_IRON, ao_col(0.80, 0.05), ao_col(0.96),
    )
    # Pipe support timber post grounded below Z = 0 beside trough inner wall
    add_box(
        bm, uv, col,
        0.58, 0.72, ty - 0.07, ty + 0.07, -0.80, z_pipe + 0.04,
        MAT_WOOD_DARK, ao_col(0.74, 0.06), ao_col(0.92),
    )

    # 10) Carved Sandstone Watering Trough Filled with Matte Turquoise Water (+X side)
    #     Outer footprint: X in [+0.82, +1.82], Y in [-1.25, +0.95] (1.00 x 2.20 m)
    tr_x0, tr_x1 = 0.82, 1.82
    tr_y0, tr_y1 = -1.25, 0.95
    wall_t = 0.16
    z_trough_floor = 0.30
    z_trough_rim = 0.74
    z_water = 0.62

    # Buried battered sandstone trough plinth (Z = -1.60 .. +0.28 m, closed bottom cap!)
    add_frustum(
        bm, uv, col,
        tr_x0 - 0.10, tr_x1 + 0.10, tr_y0 - 0.10, tr_y1 + 0.10, FOOT_Z0,
        tr_x0 - 0.02, tr_x1 + 0.02, tr_y0 - 0.02, tr_y1 + 0.02, z_trough_floor,
        MAT_STONE, ao_col(0.66, 0.08), ao_col(0.92, 0.02),
    )
    # Solid trough basin walls (4 separate watertight blocks around the water cavity)
    # Left wall (-X)
    add_box(bm, uv, col, tr_x0, tr_x0 + wall_t, tr_y0, tr_y1, z_trough_floor - 0.02, z_trough_rim, MAT_STONE, ao_col(0.82, 0.04), ao_col(0.98))
    # Right wall (+X)
    add_box(bm, uv, col, tr_x1 - wall_t, tr_x1, tr_y0, tr_y1, z_trough_floor - 0.02, z_trough_rim, MAT_STONE, ao_col(0.82, 0.04), ao_col(0.98))
    # Front wall (-Y, between left & right walls)
    add_box(bm, uv, col, tr_x0 + wall_t - 0.01, tr_x1 - wall_t + 0.01, tr_y0, tr_y0 + wall_t, z_trough_floor - 0.02, z_trough_rim, MAT_STONE, ao_col(0.82, 0.04), ao_col(0.98))
    # Back wall (+Y, between left & right walls)
    add_box(bm, uv, col, tr_x0 + wall_t - 0.01, tr_x1 - wall_t + 0.01, tr_y1 - wall_t, tr_y1, z_trough_floor - 0.02, z_trough_rim, MAT_STONE, ao_col(0.82, 0.04), ao_col(0.98))

    # Chamfered sandstone coping rim strips around all 4 sides (proud +3 cm overhang)
    add_frustum(
        bm, uv, col,
        tr_x0 - 0.04, tr_x0 + wall_t + 0.02, tr_y0 - 0.04, tr_y1 + 0.04, z_trough_rim - 0.02,
        tr_x0 - 0.01, tr_x0 + wall_t + 0.00, tr_y0 - 0.01, tr_y1 + 0.01, z_trough_rim + 0.08,
        MAT_STONE, ao_col(0.88, 0.02), ao_col(1.00, 0.0, 0.02),
    )
    add_frustum(
        bm, uv, col,
        tr_x1 - wall_t - 0.02, tr_x1 + 0.04, tr_y0 - 0.04, tr_y1 + 0.04, z_trough_rim - 0.02,
        tr_x1 - wall_t - 0.00, tr_x1 + 0.01, tr_y0 - 0.01, tr_y1 + 0.01, z_trough_rim + 0.08,
        MAT_STONE, ao_col(0.88, 0.02), ao_col(1.00, 0.0, 0.02),
    )
    add_frustum(
        bm, uv, col,
        tr_x0 + wall_t - 0.02, tr_x1 - wall_t + 0.02, tr_y0 - 0.04, tr_y0 + wall_t + 0.02, z_trough_rim - 0.02,
        tr_x0 + wall_t - 0.01, tr_x1 - wall_t + 0.01, tr_y0 - 0.01, tr_y0 + wall_t + 0.00, z_trough_rim + 0.08,
        MAT_STONE, ao_col(0.88, 0.02), ao_col(1.00, 0.0, 0.02),
    )
    add_frustum(
        bm, uv, col,
        tr_x0 + wall_t - 0.02, tr_x1 - wall_t + 0.02, tr_y1 - wall_t - 0.02, tr_y1 + 0.04, z_trough_rim - 0.02,
        tr_x0 + wall_t - 0.01, tr_x1 - wall_t + 0.01, tr_y1 - wall_t - 0.00, tr_y1 + 0.01, z_trough_rim + 0.08,
        MAT_STONE, ao_col(0.88, 0.02), ao_col(1.00, 0.0, 0.02),
    )

    # Carved sandstone corner buttress quoins on trough
    for qx in (tr_x0 + 0.05, tr_x1 - 0.05):
        for qy in (tr_y0 + 0.05, tr_y1 - 0.05):
            add_box(
                bm, uv, col,
                qx - 0.09, qx + 0.09, qy - 0.09, qy + 0.09, 0.04, z_trough_rim - 0.02,
                MAT_STONE, ao_col(0.80, 0.04), ao_col(0.96),
            )

    # Matte turquoise water volume filling the sandstone trough
    add_box(
        bm, uv, col,
        tr_x0 + wall_t - 0.01, tr_x1 - wall_t + 0.01,
        tr_y0 + wall_t - 0.01, tr_y1 - wall_t + 0.01,
        z_trough_floor, z_water,
        MAT_WATER, ao_col(0.88, 0.02), ao_col(1.00, 0.0, 0.01),
    )
    # Stylized pouring turquoise water jet from cast-iron spout into trough + splash disc
    add_cylinder_axis(
        bm, uv, col,
        Vector((x_spout + 0.04, ty, z_pipe - 0.14)),
        Vector((x_spout + 0.11, ty, z_water - 0.04)),
        0.042, 0.058, 8, MAT_WATER, ao_col(0.94), ao_col(1.00),
    )
    add_cylinder_axis(
        bm, uv, col,
        Vector((x_spout + 0.11, ty, z_water - 0.02)),
        Vector((x_spout + 0.11, ty, z_water + 0.025)),
        0.14, 0.11, 10, MAT_WATER, ao_col(0.95), ao_col(1.00),
    )

    # CRITICAL: Every face is already wound strictly outward per shell by add_face.
    # NEVER call global bmesh.ops.recalc_face_normals(bm, faces=bm.faces)!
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
# glTF export & strict per-shell signed-volume outward winding verification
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
        export_apply=True,
        export_yup=True,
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

    tex_map = {
        "wood": "windmill_pump_wood.png",
        "metal": "windmill_pump_metal.png",
        "stone": "windmill_pump_stone.png",
        "water": "windmill_pump_water.png",
    }
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        chosen = "windmill_pump_wood.png"
        for k, fname in tex_map.items():
            if k in raw:
                chosen = fname
                break
        img["uri"] = f"../textures/{chosen}"
        img["name"] = chosen
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    def_by_name = {name: (tkey, thex) for name, tkey, thex in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in def_by_name:
            _, thex = def_by_name[mname]
            if thex is not None:
                pbr["baseColorFactor"] = list(hex_lin_rgba(thex))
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

    uris = [img.get("uri", "") for img in doc.get("images", [])]
    for u in uris:
        assert u.startswith("../textures/windmill_pump_"), f"unexpected image URI: {u}"
        disk = os.path.normpath(os.path.join(MODELS_DIR, u))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"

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
            cols = _read_accessor(doc, blob, attrs["COLOR_0"])
            for c in cols:
                min_c0 = min(min_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"triangle normal/winding mismatches: {normal_mismatches}"

    # Verify every closed connected shell has consistent half-edge orientation & positive signed volume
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
    open_shells = 0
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
        else:
            open_shells += 1

    assert non_oriented_shells == 0, f"non-oriented closed shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"closed inverted shells: {inverted_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "tris": total_tris,
        "closed_shells": closed_shells,
        "open_shells": open_shells,
        "inverted_shells": inverted_shells,
        "non_oriented_shells": non_oriented_shells,
        "min_color0_lin": min_c0,
        "materials": len(doc.get("materials", [])),
        "textures": sorted(set(uris)),
    }


# ---------------------------------------------------------------------------
# Fast Draft 3-Quarter Cycles Preview (800x600 from -Y looking +Y)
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


def render_draft_preview(obj: bpy.types.Object) -> str:
    """Fast 800x600 3-quarter Cycles render from -Y looking +Y under desert daylight."""
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_draft.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)

    obj.hide_render = False
    created = []

    # Warm desert valley floor sand plane at Z = 0.0 (#C99B6E in linear)
    bpy.ops.mesh.primitive_plane_add(size=120.0, location=(0.0, 12.0, 0.0))
    ground = bpy.context.active_object
    ground.data.materials.append(_make_simple_mat("DesertSand", hex_lin_rgba(0xC99B6E), alpha=1.0))
    created.append(ground)

    bpy.context.view_layer.update()

    scene = bpy.context.scene
    scene.render.resolution_x = 800
    scene.render.resolution_y = 600
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("DesertPreviewWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        # Pale desert day sky (#9BB9CF linear)
        bg.inputs[0].default_value = hex_lin_rgba(0x9BB9CF)
        bg.inputs[1].default_value = 0.85

    # Warm desert sun from front-left-above so wheel faces, lattice & trough read crisply
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.85
    sun.data.color = (1.0, 0.94, 0.84)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-32))

    # Cool desert sky fill light from front-right
    bpy.ops.object.light_add(type="AREA", location=(14.0, -18.0, 9.0))
    fill = bpy.context.active_object
    fill.data.energy = 720.0
    fill.data.size = 16.0
    fill.data.color = (0.82, 0.90, 1.0)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(34))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 50.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 160.0
    # Front-right 3/4 from -Y looking +Y: showcases turbine wheel (-Y), full tail rudder vane (+Y),
    # sandstone watering trough & spout (+X), and full 11.5 m tapered lattice tower!
    _aim_camera(cam, Vector((15.8, -19.6, 6.6)), Vector((0.05, 0.25, 5.55)))
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 28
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
    obj = build_windmill_pump(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_draft_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_windmill_pump Pass 1 (Draft) Summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Preview:         {preview_path}")
    print(f"Textures:        {', '.join(stats['textures'])}")
    print(f"Facing:          Turbine faces Blender -Y -> glTF +Z")
    print(f"AABB min (glTF): X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m")
    print(f"AABB max (glTF): X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m")
    print(f"Size (glTF):     W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried depth:    glTF Y = {mn[1]:.3f} m (target -1.600 m)")
    print(f"Triangles:       {stats['tris']} (target ~1,800-3,400)")
    print(f"Closed shells:   {stats['closed_shells']} (open={stats['open_shells']}, inverted={stats['inverted_shells']}, non_oriented={stats['non_oriented_shells']})")
    print(f"Materials:       {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"Min COLOR_0 lin: {stats['min_color0_lin']:.4f} (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
