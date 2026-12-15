# SPDX-License-Identifier: CC0-1.0
"""Pass 1 (Draft / Blockout) for `pp_adobe_house_2` (Arroyo Oasis Town Stepped Two-Story Pueblo Adobe House).

Authors a handcrafted two-story Southwest Pueblo adobe house in Blender 5.3 for the
Redrock Caldera desert course, following `docs/art-direction.md` (desert travel-poster
aesthetic: warm ochre/adobe stucco, weathered cedar timber, cool slate/indigo shadow
accents, turquoise trim) and `docs/blender-assets.md`.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Front facade faces Blender `-Y` (glTF `+Z`).
- Footprint: ~8.2 m wide (X) x ~7.0 m deep (Y), ~8.6 m tall above Z = 0.0.
- Distinct stepped two-story pueblo silhouette: broad ground floor (~4.4 m tall) +
  offset upper-story volume (~8.6 m tall) with L-shaped upper terrace deck.
- Features: projecting cedar vigas at both roof levels, upper timber balcony
  balustrade, iconic leaning wooden pueblo ladder from ground terrace to upper deck,
  recessed wooden doorway & arched ground window, clay terracotta pots on the terrace ledge.
- Buried battered sandstone plinth from Z = +0.55 m down to Z = -1.60 m (closed bottom cap).
- Four 512x512 seamless matte procedural textures (`adobe_house_2_*.png`) with sRGB
  luminance strictly in 0.18..0.88, roughness = 0.96, metallic = 0.0,
  specularFactor = 0.0, doubleSided = false.
- Outward closed-shell winding verified per connected shell via signed volume (0 inverted).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_adobe_house_2.py"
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

ASSET_ID = "pp_adobe_house_2"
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
        clamp01(v - cool * 0.040 + warm * 0.028),
        clamp01(v - cool * 0.015 + warm * 0.012),
        clamp01(v + cool * 0.045 - warm * 0.022),
        1.0,
    )


# ---------------------------------------------------------------------------
# Vectorized seamless 512x512 procedural textures (adobe_house_2_*.png)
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


def _h_cell(c_arr: np.ndarray, r_arr: np.ndarray, s: float) -> np.ndarray:
    val = np.sin(c_arr * 127.1 + r_arr * 311.7 + s * 74.7) * 43758.5453123
    return val - np.floor(val)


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
    """Generate four 512x512 seamless matte stylized desert textures."""
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float64)
    u, v = np.meshgrid(lin, lin)

    # 1) adobe_house_2_stucco.png — Warm sun-baked ochre/adobe mud plaster (#D8A575)
    n_macro = _fbm_grid(u, v, 3, 3, 3, 11.2)
    n_sweep = _fbm_grid(u, v, 8, 5, 3, 27.9)
    n_mud = _fbm_grid(u, v, 16, 16, 2, 43.1)
    # Subtle horizontal mud-course memory beneath hand-troweled stucco
    course_wave = np.sin((v * 6.0 + (n_macro - 0.5) * 0.45) * math.tau) * 0.018
    st_tone = 0.96 + 0.095 * (n_macro - 0.5) + 0.055 * (n_sweep - 0.5) + 0.022 * (n_mud - 0.5) + course_wave
    st_warm = (n_macro - 0.5) * 0.032
    bs = hex_srgb(0xD8A373)
    stucco_rgb = np.stack([
        np.clip(bs[0] * st_tone + st_warm, 0.22, 0.87),
        np.clip(bs[1] * st_tone + st_warm * 0.35, 0.20, 0.84),
        np.clip(bs[2] * st_tone - st_warm * 0.45, 0.18, 0.78),
    ], axis=-1)
    p_stucco = _save_png("adobe_house_2_stucco.png", stucco_rgb)

    # 2) adobe_house_2_stone.png — Redrock sandstone ashlar blocks with cool slate-taupe mortar
    rows = 5
    cols = 4
    wob_v = (_fbm_grid(u, v, 4, 4, 2, 5.1) - 0.5) * 0.016
    wob_u = (_fbm_grid(u, v, 4, 4, 2, 8.9) - 0.5) * 0.014
    vv = (v + wob_v) % 1.0
    uu = (u + wob_u) % 1.0
    row = np.floor(vv * rows).astype(np.int32) % rows
    v_loc = (vv * rows) % 1.0
    row_off = ((row % 2) * 0.5 + (row == 2) * 0.22 + (row == 4) * 0.34) / cols
    u_shift = (uu + row_off) % 1.0
    col = np.floor(u_shift * cols).astype(np.int32) % cols
    u_loc = (u_shift * cols) % 1.0

    tone = 0.86 + 0.24 * _h_cell(col, row, 3.7)
    strata = np.sin((v * 20.0 + _fbm_grid(u, v, 5, 5, 2, 14.3) * 1.4) * math.tau) * 0.032
    grain = 0.94 + 0.10 * _fbm_grid(u, v, 8, 8, 3, 19.6) + strata
    bevel = 1.0 + 0.06 * np.clip((v_loc - 0.80) / 0.15, 0.0, 1.0) - 0.06 * np.clip((0.18 - v_loc) / 0.14, 0.0, 1.0)

    edge_v = np.minimum(v_loc, 1.0 - v_loc)
    edge_u = np.minimum(u_loc, 1.0 - u_loc) * (rows / cols)
    mortar_w = 0.060
    m_fac = np.minimum(np.clip(edge_v / mortar_w, 0.0, 1.0), np.clip(edge_u / mortar_w, 0.0, 1.0))
    m_sm = m_fac * m_fac * (3.0 - 2.0 * m_fac)

    br = hex_srgb(0xB8704B)
    mortar = hex_srgb(0x5E5358)  # cool slate-taupe shadow mortar
    sr = br[0] * tone * grain * bevel
    sg = br[1] * tone * grain * bevel
    sb = br[2] * tone * grain * bevel
    stone_rgb = np.stack([
        mortar[0] + (sr - mortar[0]) * m_sm,
        mortar[1] + (sg - mortar[1]) * m_sm,
        mortar[2] + (sb - mortar[2]) * m_sm,
    ], axis=-1)
    p_stone = _save_png("adobe_house_2_stone.png", stone_rgb)

    # 3) adobe_house_2_cedar.png — Weathered desert cedar timber (#876044)
    planks = 4
    plank_idx = np.floor(u * planks).astype(np.int32) % planks
    pu = (u * planks) % 1.0
    p_tone = 0.90 + 0.18 * _h_cell(plank_idx, np.zeros_like(plank_idx), 12.4)
    grain_warp = (_fbm_grid(u, v, 6, 3, 2, 31.8) - 0.5) * 0.16
    rings = np.sin((u * 22.0 + grain_warp * 10.0) * math.tau) * 0.5 + 0.5
    streaks = _fbm_grid(u, v, 16, 4, 3, 52.7)
    w_var = (0.88 + 0.14 * streaks + 0.06 * (rings - 0.5)) * p_tone
    seam_d = np.minimum(pu, 1.0 - pu)
    seam = np.clip(seam_d / 0.036, 0.0, 1.0)
    seam_sm = 0.74 + 0.26 * (seam * seam * (3.0 - 2.0 * seam))
    bc = hex_srgb(0x8E674A)
    cedar_rgb = np.stack([
        bc[0] * w_var * seam_sm,
        bc[1] * w_var * seam_sm,
        bc[2] * w_var * seam_sm,
    ], axis=-1)
    p_cedar = _save_png("adobe_house_2_cedar.png", cedar_rgb)

    # 4) adobe_house_2_terracotta.png — Burnished desert terracotta clay (#C36344)
    wheel = np.sin(v * 24.0 * math.tau) * 0.025 + np.sin(v * 7.0 * math.tau) * 0.030
    kiln = (_fbm_grid(u, v, 4, 4, 3, 71.2) - 0.5) * 0.11
    clay = 0.96 + kiln + wheel + (_fbm_grid(u, v, 14, 14, 2, 83.5) - 0.5) * 0.03
    bt = hex_srgb(0xC26243)
    tc_rgb = np.stack([
        np.clip(bt[0] * clay, 0.22, 0.85),
        np.clip(bt[1] * clay, 0.20, 0.80),
        np.clip(bt[2] * clay, 0.18, 0.75),
    ], axis=-1)
    p_terracotta = _save_png("adobe_house_2_terracotta.png", tc_rgb)

    return {
        "stucco": p_stucco,
        "stone": p_stone,
        "cedar": p_cedar,
        "terracotta": p_terracotta,
    }


# ---------------------------------------------------------------------------
# Materials (all OPAQUE matte, roughness=0.96, metallic=0.0, specularFactor=0.0)
# ---------------------------------------------------------------------------

MAT_STUCCO = 0          # adobe_house_2_stucco.png (warm ochre ground adobe)
MAT_STUCCO_SUN = 1      # adobe_house_2_stucco.png tinted lighter warm sand for upper volume & parapet caps
MAT_STONE = 2           # adobe_house_2_stone.png (redrock sandstone plinth)
MAT_CEDAR = 3           # adobe_house_2_cedar.png (weathered cedar vigas, rails, ladder, balustrade)
MAT_CEDAR_DARK = 4      # adobe_house_2_cedar.png tinted deeper cedar (recessed wood door, rungs)
MAT_TERRACOTTA = 5      # adobe_house_2_terracotta.png (terracotta pots & chimney flue)
MAT_TURQUOISE = 6       # signature desert turquoise painted trim (#3C8E8C)
MAT_SHADOW = 7          # cool slate-indigo deep doorway/arch shadow & iron hardware (#3F4862)
MAT_WINDOW = 8          # cool desert sky-slate recessed window glass (#526D88)
MAT_AGAVE = 9           # muted desert oasis agave sage (#7E9674)

MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("AdobeStucco", "stucco", None),
    ("AdobeStuccoSun", "stucco", 0xF5E3CB),
    ("SandstonePlinth", "stone", None),
    ("CedarTimber", "cedar", None),
    ("CedarDark", "cedar", 0xC4A792),
    ("TerracottaClay", "terracotta", None),
    ("TurquoiseTrim", None, 0x3C8E8C),
    ("SlateShadow", None, 0x3F4862),
    ("WindowSlate", None, 0x526D88),
    ("OasisAgave", None, 0x7E9674),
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
# BMesh geometry helpers (strict outward winding per closed shell)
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
        su, sv = 1.0 / 2.00, 1.0 / 1.45
    elif mat_idx in (MAT_CEDAR, MAT_CEDAR_DARK):
        su, sv = 0.62, 0.62
    elif mat_idx == MAT_TERRACOTTA:
        su, sv = 0.85, 0.85
    else:
        su, sv = 0.36, 0.36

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
    """Closed outward-wound axis-aligned box (all 6 faces)."""
    assert x0 < x1 and y0 < y1 and z0 < z1, f"invalid box bounds: ({x0},{x1}) ({y0},{y1}) ({z0},{z1})"
    if c_bot is None:
        c_bot = ao_col(0.84, 0.06)
    if c_top is None:
        c_top = ao_col(0.98, 0.0, 0.02)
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
    """Closed outward-wound battered frustum (always capped top & bottom)."""
    assert bx0 < bx1 and by0 < by1 and tx0 < tx1 and ty0 < ty1 and z0 < z1, (
        f"invalid frustum bounds: bot=({bx0},{bx1},{by0},{by1},{z0}) top=({tx0},{tx1},{ty0},{ty1},{z1})"
    )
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
    c_bot,
    c_top,
) -> None:
    """Closed outward-wound tapered cylinder/log along arbitrary segment a -> b."""
    axis = b - a
    length = axis.length
    assert length > 1e-6 and r0 > 0.0 and r1 > 0.0 and segs >= 3
    fwd = axis / length
    ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u_ax = fwd.cross(ref).normalized()
    v_ax = fwd.cross(u_ax).normalized()

    r_a = [
        a + (u_ax * math.cos(i * math.tau / segs) + v_ax * math.sin(i * math.tau / segs)) * r0
        for i in range(segs)
    ]
    r_b = [
        b + (u_ax * math.cos(i * math.tau / segs) + v_ax * math.sin(i * math.tau / segs)) * r1
        for i in range(segs)
    ]
    for i in range(segs):
        j = (i + 1) % segs
        ang = (i + 0.5) * math.tau / segs
        exp = (u_ax * math.cos(ang) + v_ax * math.sin(ang)).normalized()
        u0 = i / segs
        u1 = (i + 1) / segs
        add_face(
            bm, uv, col,
            [r_a[i], r_a[j], r_b[j], r_b[i]],
            mat_idx,
            [c_bot, c_bot, c_top, c_top],
            exp,
            explicit_uvs=[(u0, 0.0), (u1, 0.0), (u1, length * 0.65), (u0, length * 0.65)],
        )
    add_face(bm, uv, col, list(reversed(r_a)), mat_idx, [c_bot] * segs, -fwd)
    add_face(bm, uv, col, r_b, mat_idx, [c_top] * segs, fwd)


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
    """Closed outward-wound rectangular beam along arbitrary segment a -> b."""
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


def add_lathe_pot(
    bm,
    uv,
    col,
    cx: float,
    cy: float,
    z_base: float,
    scale_r: float,
    scale_h: float,
    segs: int = 10,
    with_agave: bool = False,
) -> None:
    """Sculpted closed-manifold Southwest terracotta olla clay pot with flared rim."""
    # Profile as (radius_factor, height_factor) from bottom to top rim, plus inner rim recess
    profile = [
        (0.56, 0.00),
        (0.84, 0.22),
        (1.00, 0.50),
        (0.88, 0.76),
        (0.72, 0.88),
        (0.84, 0.96),
        (0.80, 1.00),
        (0.64, 0.98),
        (0.56, 0.82),
    ]
    rings: list[list[Vector]] = []
    for rf, hf in profile:
        r = rf * scale_r
        z = z_base + hf * scale_h
        ring = [
            Vector((cx + r * math.cos(i * math.tau / segs), cy + r * math.sin(i * math.tau / segs), z))
            for i in range(segs)
        ]
        rings.append(ring)

    def _pcol(hf: float, inner: bool = False):
        if inner:
            return ao_col(0.68, 0.08)
        return ao_col(0.80 + 0.19 * hf, cool=0.05 * (1.0 - hf), warm=0.03 * hf)

    # Outer & inner lathe strips
    for k in range(len(profile) - 1):
        r0_f, h0_f = profile[k]
        r1_f, h1_f = profile[k + 1]
        is_inner = k >= 6
        c0 = _pcol(h0_f, is_inner)
        c1 = _pcol(h1_f, is_inner)
        for i in range(segs):
            j = (i + 1) % segs
            ang = (i + 0.5) * math.tau / segs
            rad_dir = Vector((math.cos(ang), math.sin(ang), 0.0))
            dr = (r1_f - r0_f) * scale_r
            dh = (h1_f - h0_f) * scale_h
            # Outward normal for ascending profile is (+dh * rad_dir - dr * Z)
            # For descending inner wall (k >= 6), dh < 0 so +dh*rad_dir points inward toward pot center!
            exp = (rad_dir * dh + Vector((0.0, 0.0, -dr))).normalized()
            add_face(
                bm, uv, col,
                [rings[k][i], rings[k][j], rings[k + 1][j], rings[k + 1][i]],
                MAT_TERRACOTTA,
                [c0, c0, c1, c1],
                exp,
                explicit_uvs=[(i / segs, h0_f), ((i + 1) / segs, h0_f), ((i + 1) / segs, h1_f), (i / segs, h1_f)],
            )

    # Closed bottom cap (outward -Z) and closed interior soil cap (outward +Z)
    add_face(bm, uv, col, list(reversed(rings[0])), MAT_TERRACOTTA, [ao_col(0.70, 0.08)] * segs, Vector((0, 0, -1)))
    add_face(bm, uv, col, rings[-1], MAT_SHADOW, [ao_col(0.70, 0.08)] * segs, Vector((0, 0, 1)))

    if with_agave:
        # Chunky stylized matte desert agave rosette (7 bold tapered blades)
        z_soil = z_base + 0.84 * scale_h
        n_blades = 7
        for bi in range(n_blades):
            ang = bi * math.tau / n_blades + 0.25
            tilt = 0.52 if (bi % 2 == 0) else 0.28
            blen = scale_r * (1.35 if bi % 2 == 0 else 1.05)
            p_base = Vector((cx + math.cos(ang) * scale_r * 0.14, cy + math.sin(ang) * scale_r * 0.14, z_soil))
            p_tip = p_base + Vector((
                math.cos(ang) * blen * math.sin(tilt),
                math.sin(ang) * blen * math.sin(tilt),
                blen * math.cos(tilt),
            ))
            add_oriented_beam(
                bm, uv, col, p_base, p_tip,
                scale_r * 0.13, scale_r * 0.055,
                MAT_AGAVE, ao_col(0.78, 0.05), ao_col(0.98, 0.0, 0.02),
            )


# ---------------------------------------------------------------------------
# Pueblo architectural sub-assemblies
# ---------------------------------------------------------------------------


def add_recessed_window(
    bm,
    uv,
    col,
    face_side: str,
    wall_coord: float,
    uc: float,
    zc: float,
    w: float,
    h: float,
    turquoise: bool = True,
) -> None:
    """Pueblo rectangular recessed window with heavy cedar lintel, turquoise casing, and slate glass."""
    hw, hh = w * 0.5, h * 0.5
    u0, u1 = uc - hw, uc + hw
    z0, z1 = zc - hh, zc + hh

    def _wbox(ua, ub, za, zb, d_in, d_out, mat_i, cb, ct):
        if face_side == "front":
            add_box(bm, uv, col, ua, ub, wall_coord - d_out, wall_coord + d_in, za, zb, mat_i, cb, ct)
        elif face_side == "back":
            add_box(bm, uv, col, ua, ub, wall_coord - d_in, wall_coord + d_out, za, zb, mat_i, cb, ct)
        elif face_side == "left":
            add_box(bm, uv, col, wall_coord - d_out, wall_coord + d_in, ua, ub, za, zb, mat_i, cb, ct)
        elif face_side == "right":
            add_box(bm, uv, col, wall_coord - d_in, wall_coord + d_out, ua, ub, za, zb, mat_i, cb, ct)
        else:
            raise ValueError(f"unknown face_side: {face_side}")

    # Deep recessed slate glass & shadow frame
    _wbox(u0 + 0.08, u1 - 0.08, z0 + 0.08, z1 - 0.08, 0.04, 0.03, MAT_WINDOW, ao_col(0.84, 0.06), ao_col(0.98))
    # Adobe projecting surround reveal (zero coplanar corner overlap!)
    reveal_mat = MAT_TURQUOISE if turquoise else MAT_CEDAR
    _wbox(u0 - 0.08, u0 + 0.09, z0 - 0.04, z1 + 0.04, 0.04, 0.14, reveal_mat, ao_col(0.82, 0.04), ao_col(0.96))
    _wbox(u1 - 0.09, u1 + 0.08, z0 - 0.04, z1 + 0.04, 0.04, 0.14, reveal_mat, ao_col(0.82, 0.04), ao_col(0.96))
    _wbox(u0 + 0.09, u1 - 0.09, z0 - 0.04, z0 + 0.09, 0.04, 0.14, reveal_mat, ao_col(0.80, 0.04), ao_col(0.96))
    _wbox(u0 + 0.09, u1 - 0.09, z1 - 0.09, z1 + 0.04, 0.04, 0.14, reveal_mat, ao_col(0.80, 0.04), ao_col(0.96))

    # Heavy protruding weathered cedar lintel & proud sill
    _wbox(u0 - 0.28, u1 + 0.28, z1 + 0.04, z1 + 0.20, 0.04, 0.18, MAT_CEDAR, ao_col(0.78, 0.05), ao_col(0.96))
    _wbox(u0 - 0.14, u1 + 0.14, z0 - 0.14, z0 - 0.04, 0.04, 0.20, MAT_CEDAR, ao_col(0.80, 0.04), ao_col(0.96))

    # Chunky cross muntins (offset depth slightly so crossing never Z-fights)
    _wbox(uc - 0.032, uc + 0.032, z0 + 0.09, z1 - 0.09, 0.02, 0.090, reveal_mat, ao_col(0.84), ao_col(0.98))
    _wbox(u0 + 0.09, u1 - 0.09, zc - 0.032, zc + 0.032, 0.02, 0.082, reveal_mat, ao_col(0.84), ao_col(0.98))


def add_arched_ground_window(
    bm,
    uv,
    col,
    wall_y: float,
    xc: float,
    z_sill: float,
    w: float,
    h_rect: float,
) -> None:
    """Signature Pueblo arched ground-floor window on front (-Y) facade with thick stepped arch surround."""
    hw = w * 0.5
    z_spring = z_sill + h_rect
    n_arc = 10

    # 1) Recessed arched dark slate glass backing (semicircular top + lower rectangle)
    add_box(
        bm, uv, col,
        xc - hw + 0.06, xc + hw - 0.06,
        wall_y - 0.04, wall_y + 0.04,
        z_sill + 0.06, z_spring + 0.02,
        MAT_WINDOW, ao_col(0.82, 0.06), ao_col(0.96),
    )
    # Semicircular glass fan extruded in Y as a closed manifold wedge shell
    r_glass = hw - 0.06
    for i in range(n_arc):
        a0 = math.pi * (i / n_arc)
        a1 = math.pi * ((i + 1) / n_arc)
        p0_f = Vector((xc + r_glass * math.cos(a0), wall_y - 0.04, z_spring + r_glass * math.sin(a0)))
        p1_f = Vector((xc + r_glass * math.cos(a1), wall_y - 0.04, z_spring + r_glass * math.sin(a1)))
        pc_f = Vector((xc, wall_y - 0.04, z_spring))
        p0_b = Vector((p0_f.x, wall_y + 0.04, p0_f.z))
        p1_b = Vector((p1_f.x, wall_y + 0.04, p1_f.z))
        pc_b = Vector((pc_f.x, wall_y + 0.04, pc_f.z))
        # Build closed triangular prism wedge for each arc slice
        add_face(bm, uv, col, [pc_f, p0_f, p1_f], MAT_WINDOW, ao_col(0.88, 0.04), Vector((0, -1, 0)))
        add_face(bm, uv, col, [pc_b, p1_b, p0_b], MAT_WINDOW, ao_col(0.82, 0.06), Vector((0, 1, 0)))
        mid_ang = 0.5 * (a0 + a1)
        out_r = Vector((math.cos(mid_ang), 0.0, math.sin(mid_ang)))
        add_face(bm, uv, col, [p0_f, p0_b, p1_b, p1_f], MAT_WINDOW, ao_col(0.84, 0.05), out_r)
        add_face(bm, uv, col, [pc_f, pc_b, p0_b, p0_f], MAT_WINDOW, ao_col(0.80, 0.06), Vector((math.sin(a0), 0.0, -math.cos(a0))))
        add_face(bm, uv, col, [pc_f, p1_f, p1_b, pc_b], MAT_WINDOW, ao_col(0.80, 0.06), Vector((-math.sin(a1), 0.0, math.cos(a1))))

    # 2) Thick adobe arch jambs & curved arch ring projecting outward (-Y)
    jamb_w = 0.17
    d_proj = 0.22
    add_box(
        bm, uv, col,
        xc - hw - jamb_w, xc - hw + 0.06,
        wall_y - d_proj, wall_y + 0.06,
        z_sill - 0.04, z_spring + 0.02,
        MAT_STUCCO_SUN, ao_col(0.86, 0.04), ao_col(0.98),
    )
    add_box(
        bm, uv, col,
        xc + hw - 0.06, xc + hw + jamb_w,
        wall_y - d_proj, wall_y + 0.06,
        z_sill - 0.04, z_spring + 0.02,
        MAT_STUCCO_SUN, ao_col(0.86, 0.04), ao_col(0.98),
    )
    # Curved adobe arch voussoir ring (closed quad-prism segments)
    r_in = hw - 0.04
    r_out = hw + jamb_w
    for i in range(n_arc):
        a0 = math.pi * (i / n_arc)
        a1 = math.pi * ((i + 1) / n_arc)
        mid_a = 0.5 * (a0 + a1)
        out_rad = Vector((math.cos(mid_a), 0.0, math.sin(mid_a)))
        p_in0_f = Vector((xc + r_in * math.cos(a0), wall_y - d_proj, z_spring + r_in * math.sin(a0)))
        p_in1_f = Vector((xc + r_in * math.cos(a1), wall_y - d_proj, z_spring + r_in * math.sin(a1)))
        p_out0_f = Vector((xc + r_out * math.cos(a0), wall_y - d_proj, z_spring + r_out * math.sin(a0)))
        p_out1_f = Vector((xc + r_out * math.cos(a1), wall_y - d_proj, z_spring + r_out * math.sin(a1)))
        p_in0_b = Vector((p_in0_f.x, wall_y + 0.06, p_in0_f.z))
        p_in1_b = Vector((p_in1_f.x, wall_y + 0.06, p_in1_f.z))
        p_out0_b = Vector((p_out0_f.x, wall_y + 0.06, p_out0_f.z))
        p_out1_b = Vector((p_out1_f.x, wall_y + 0.06, p_out1_f.z))

        c_seg = ao_col(0.88 + 0.10 * math.sin(mid_a), cool=0.04 * (1.0 - math.sin(mid_a)))
        add_face(bm, uv, col, [p_in0_f, p_out0_f, p_out1_f, p_in1_f], MAT_STUCCO_SUN, c_seg, Vector((0, -1, 0)))
        add_face(bm, uv, col, [p_in0_b, p_in1_b, p_out1_b, p_out0_b], MAT_STUCCO_SUN, c_seg, Vector((0, 1, 0)))
        add_face(bm, uv, col, [p_out0_f, p_out0_b, p_out1_b, p_out1_f], MAT_STUCCO_SUN, ao_col(0.96, 0.0, 0.02), out_rad)
        add_face(bm, uv, col, [p_in0_f, p_in1_f, p_in1_b, p_in0_b], MAT_TURQUOISE, ao_col(0.82, 0.04), -out_rad)
        # End caps so every arch segment is a self-contained closed manifold shell
        t0 = Vector((math.sin(a0), 0.0, -math.cos(a0)))
        t1 = Vector((-math.sin(a1), 0.0, math.cos(a1)))
        add_face(bm, uv, col, [p_in0_f, p_in0_b, p_out0_b, p_out0_f], MAT_STUCCO_SUN, c_seg, t0)
        add_face(bm, uv, col, [p_in1_f, p_out1_f, p_out1_b, p_in1_b], MAT_STUCCO_SUN, c_seg, t1)

    # 3) Turquoise inner vertical casings + curved muntin arch + crossbars
    add_box(
        bm, uv, col,
        xc - hw + 0.02, xc - hw + 0.11,
        wall_y - 0.14, wall_y + 0.02,
        z_sill + 0.04, z_spring + 0.02,
        MAT_TURQUOISE, ao_col(0.84), ao_col(0.96),
    )
    add_box(
        bm, uv, col,
        xc + hw - 0.11, xc + hw - 0.02,
        wall_y - 0.14, wall_y + 0.02,
        z_sill + 0.04, z_spring + 0.02,
        MAT_TURQUOISE, ao_col(0.84), ao_col(0.96),
    )
    # Cross mullions inside arched window (slightly staggered Y depth to prevent Z-fighting)
    add_box(
        bm, uv, col,
        xc - 0.036, xc + 0.036,
        wall_y - 0.115, wall_y - 0.01,
        z_sill + 0.06, z_spring + r_glass - 0.02,
        MAT_TURQUOISE, ao_col(0.86), ao_col(0.98),
    )
    add_box(
        bm, uv, col,
        xc - hw + 0.06, xc + hw - 0.06,
        wall_y - 0.105, wall_y - 0.01,
        z_spring - 0.036, z_spring + 0.036,
        MAT_TURQUOISE, ao_col(0.86), ao_col(0.98),
    )
    add_box(
        bm, uv, col,
        xc - hw + 0.06, xc + hw - 0.06,
        wall_y - 0.105, wall_y - 0.01,
        z_sill + h_rect * 0.50 - 0.03, z_sill + h_rect * 0.50 + 0.03,
        MAT_TURQUOISE, ao_col(0.86), ao_col(0.98),
    )

    # 4) Heavy weathered cedar window sill & corbelled clay ledge
    add_frustum(
        bm, uv, col,
        xc - hw - 0.24, xc + hw + 0.24, wall_y - 0.30, wall_y + 0.04, z_sill - 0.12,
        xc - hw - 0.20, xc + hw + 0.20, wall_y - 0.26, wall_y + 0.04, z_sill + 0.06,
        MAT_CEDAR, ao_col(0.76, 0.06), ao_col(0.96),
    )


def add_pueblo_doorway(
    bm,
    uv,
    col,
    wall_y: float,
    xc: float,
    z0: float,
    w: float,
    h: float,
) -> None:
    """Recessed Southwest wooden doorway with thick adobe portal, heavy cedar lintel, and turquoise trim."""
    hw = w * 0.5
    z1 = z0 + h

    # Cool shadow backing behind recessed plank door
    add_box(
        bm, uv, col,
        xc - hw, xc + hw,
        wall_y - 0.03, wall_y + 0.05,
        z0, z1,
        MAT_SHADOW, ao_col(0.76, 0.08), ao_col(0.86, 0.06),
    )
    # Recessed heavy vertical plank cedar door (4 bold planks with subtle grooves)
    n_planks = 4
    pw = (w - 0.18) / n_planks
    for pi in range(n_planks):
        px0 = (xc - hw + 0.09) + pi * pw + 0.008
        px1 = px0 + pw - 0.016
        add_box(
            bm, uv, col,
            px0, px1,
            wall_y - 0.10, wall_y - 0.01,
            z0 + 0.03, z1 - 0.05,
            MAT_CEDAR_DARK, ao_col(0.80, 0.05), ao_col(0.95),
        )
    # Horizontal timber cross-battens + forged-iron ring handle
    for bz in (z0 + 0.42, z1 - 0.52):
        add_box(
            bm, uv, col,
            xc - hw + 0.12, xc + hw - 0.12,
            wall_y - 0.135, wall_y - 0.08,
            bz - 0.07, bz + 0.07,
            MAT_CEDAR, ao_col(0.82), ao_col(0.96),
        )
    # Small turquoise-framed peep shutter panel in upper door
    add_box(
        bm, uv, col,
        xc - 0.18, xc + 0.18,
        wall_y - 0.13, wall_y - 0.08,
        z1 - 0.92, z1 - 0.58,
        MAT_TURQUOISE, ao_col(0.86), ao_col(0.98),
    )
    add_box(
        bm, uv, col,
        xc - 0.12, xc + 0.12,
        wall_y - 0.145, wall_y - 0.11,
        z1 - 0.86, z1 - 0.64,
        MAT_SHADOW, ao_col(0.76, 0.08), ao_col(0.86, 0.06),
    )
    # Iron pull handle on right side
    add_box(
        bm, uv, col,
        xc + hw - 0.28, xc + hw - 0.21,
        wall_y - 0.16, wall_y - 0.09,
        z0 + 0.95, z0 + 1.18,
        MAT_SHADOW, ao_col(0.78, 0.08), ao_col(0.92),
    )

    # Turquoise painted inner door frame jambs + transom lintel (no coplanar corner overlap)
    add_box(bm, uv, col, xc - hw - 0.02, xc - hw + 0.11, wall_y - 0.20, wall_y + 0.04, z0, z1 + 0.04, MAT_TURQUOISE, ao_col(0.82, 0.04), ao_col(0.96))
    add_box(bm, uv, col, xc + hw - 0.11, xc + hw + 0.02, wall_y - 0.20, wall_y + 0.04, z0, z1 + 0.04, MAT_TURQUOISE, ao_col(0.82, 0.04), ao_col(0.96))
    add_box(bm, uv, col, xc - hw + 0.11, xc + hw - 0.11, wall_y - 0.20, wall_y + 0.04, z1 - 0.09, z1 + 0.04, MAT_TURQUOISE, ao_col(0.82, 0.04), ao_col(0.96))

    # Deep stepped adobe doorway surround piers (classic thick mud-brick recess!)
    add_frustum(
        bm, uv, col,
        xc - hw - 0.30, xc - hw - 0.01, wall_y - 0.34, wall_y + 0.05, z0,
        xc - hw - 0.25, xc - hw - 0.01, wall_y - 0.28, wall_y + 0.05, z1 + 0.06,
        MAT_STUCCO_SUN, ao_col(0.84, 0.05), ao_col(0.98),
    )
    add_frustum(
        bm, uv, col,
        xc + hw + 0.01, xc + hw + 0.30, wall_y - 0.34, wall_y + 0.05, z0,
        xc + hw + 0.01, xc + hw + 0.25, wall_y - 0.28, wall_y + 0.05, z1 + 0.06,
        MAT_STUCCO_SUN, ao_col(0.84, 0.05), ao_col(0.98),
    )
    # Chunky overhanging cedar log lintel above doorway + carved corbel blocks
    add_box(
        bm, uv, col,
        xc - hw - 0.42, xc + hw + 0.42,
        wall_y - 0.36, wall_y + 0.05,
        z1 + 0.04, z1 + 0.24,
        MAT_CEDAR, ao_col(0.78, 0.06), ao_col(0.96),
    )
    for cx in (xc - hw - 0.14, xc + hw + 0.14):
        add_box(
            bm, uv, col,
            cx - 0.11, cx + 0.11,
            wall_y - 0.33, wall_y + 0.02,
            z1 - 0.12, z1 + 0.05,
            MAT_CEDAR, ao_col(0.76, 0.06), ao_col(0.92),
        )


def add_pueblo_ladder(
    bm,
    uv,
    col,
    xc: float,
    y_bot: float,
    z_bot: float,
    y_top_deck: float,
    z_top_deck: float,
    pole_extend_z: float = 1.28,
) -> None:
    """Iconic leaning wooden pueblo ladder with tall extending cedar rails & bound rungs."""
    half_w = 0.34
    # Direction vector along the leaning rails
    dy = y_top_deck - y_bot
    dz = z_top_deck - z_bot
    rail_len_deck = math.hypot(dy, dz)
    ext_ratio = pole_extend_z / dz
    y_tip = y_top_deck + dy * ext_ratio
    z_tip = z_top_deck + pole_extend_z

    # Two tapered peeled-cedar side rails (slightly wider at base for heroic Pueblo character)
    for sign_x in (-1.0, 1.0):
        a = Vector((xc + sign_x * (half_w + 0.03), y_bot, z_bot - 0.04))
        b = Vector((xc + sign_x * (half_w - 0.03), y_tip, z_tip))
        add_cylinder_axis(
            bm, uv, col, a, b, 0.064, 0.044, 8,
            MAT_CEDAR, ao_col(0.78, 0.06), ao_col(0.98, 0.0, 0.02),
        )

    # 10 sturdy round cedar rungs lashed across the front of the rails
    n_rungs = 10
    fwd = Vector((0.0, dy, dz)).normalized()
    out_n = Vector((0.0, -fwd.z, fwd.y)).normalized()  # faces slightly forward (-Y) & up
    for i in range(n_rungs):
        t = 0.09 + 0.94 * (i / (n_rungs - 1))  # climbs just past the deck edge
        ry = y_bot + dy * t
        rz = z_bot + dz * t
        cur_hw = (half_w + 0.03) + (-0.06) * (t / (1.0 + ext_ratio))
        p_mid = Vector((xc, ry, rz)) + out_n * 0.045
        p_l = p_mid - Vector((cur_hw + 0.09, 0.0, 0.0))
        p_r = p_mid + Vector((cur_hw + 0.09, 0.0, 0.0))
        add_cylinder_axis(
            bm, uv, col, p_l, p_r, 0.036, 0.036, 6,
            MAT_CEDAR_DARK, ao_col(0.80, 0.05), ao_col(0.96),
        )


def add_balustrade_span(
    bm,
    uv,
    col,
    p0: Vector,
    p1: Vector,
    z_deck: float,
    h: float = 1.06,
    post_spacing: float = 0.34,
) -> None:
    """Chunky weathered cedar upper balcony balustrade along horizontal span p0 -> p1."""
    span_vec = Vector((p1.x - p0.x, p1.y - p0.y, 0.0))
    length = span_vec.length
    if length < 0.20:
        return
    # Top chunky handrail + lower rail
    add_oriented_beam(
        bm, uv, col,
        Vector((p0.x, p0.y, z_deck + h - 0.05)),
        Vector((p1.x, p1.y, z_deck + h - 0.05)),
        0.065, 0.055, MAT_CEDAR, ao_col(0.84, 0.03), ao_col(0.99, 0.0, 0.02),
    )
    add_oriented_beam(
        bm, uv, col,
        Vector((p0.x, p0.y, z_deck + 0.14)),
        Vector((p1.x, p1.y, z_deck + 0.14)),
        0.050, 0.045, MAT_CEDAR, ao_col(0.78, 0.06), ao_col(0.94),
    )
    # Sturdy end newel posts with turquoise accent collar + chamfered cedar cap
    for ep in (p0, p1):
        add_box(
            bm, uv, col,
            ep.x - 0.08, ep.x + 0.08,
            ep.y - 0.08, ep.y + 0.08,
            z_deck - 0.04, z_deck + h + 0.08,
            MAT_CEDAR, ao_col(0.78, 0.06), ao_col(0.98),
        )
        add_box(
            bm, uv, col,
            ep.x - 0.092, ep.x + 0.092,
            ep.y - 0.092, ep.y + 0.092,
            z_deck + h - 0.08, z_deck + h + 0.01,
            MAT_TURQUOISE, ao_col(0.86), ao_col(0.98),
        )
        add_frustum(
            bm, uv, col,
            ep.x - 0.10, ep.x + 0.10, ep.y - 0.10, ep.y + 0.10, z_deck + h + 0.08,
            ep.x - 0.05, ep.x + 0.05, ep.y - 0.05, ep.y + 0.05, z_deck + h + 0.16,
            MAT_CEDAR, ao_col(0.88), ao_col(1.00, 0.0, 0.02),
        )

    # Evenly spaced bold vertical balusters (readable at 800p, zero hair-thin sticks)
    n_bal = max(1, int(round((length - 0.28) / post_spacing)))
    for i in range(1, n_bal + 1):
        t = i / (n_bal + 1)
        bx = p0.x + (p1.x - p0.x) * t
        by = p0.y + (p1.y - p0.y) * t
        add_box(
            bm, uv, col,
            bx - 0.036, bx + 0.036,
            by - 0.036, by + 0.036,
            z_deck + 0.14, z_deck + h - 0.06,
            MAT_CEDAR_DARK, ao_col(0.80, 0.05), ao_col(0.96),
        )


# ---------------------------------------------------------------------------
# Main model builder: pp_adobe_house_2 (Pass 1 Draft / Blockout)
# ---------------------------------------------------------------------------


def build_adobe_house_2(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Coordinate layout (Blender Z-up, front faces -Y):
    # Overall X: [-4.10, +4.10] (~8.20 m)
    # Overall Y: [-3.50, +3.50] (~7.00 m)
    # Overall Z: [-1.60, +8.60] (8.60 m above Z=0.0, buried to -1.60 m)

    z_plinth_top = 0.55
    z_gf_deck = 3.92
    z_gf_parapet = 4.40
    z_uf_roof = 7.66
    z_uf_parapet = 8.16

    # -----------------------------------------------------------------------
    # 1) Buried battered redrock sandstone plinth (Z = -1.60 .. +0.55)
    # -----------------------------------------------------------------------
    add_frustum(
        bm, uv, col,
        -4.10, 4.10, -2.85, 3.50, FOOT_Z0,
        -3.92, 3.92, -2.68, 3.32, z_plinth_top - 0.08,
        MAT_STONE, ao_col(0.68, 0.08), ao_col(0.92, 0.03),
    )
    # Chamfered sandstone water-table cap (Z = +0.47 .. +0.55)
    add_frustum(
        bm, uv, col,
        -3.98, 3.98, -2.74, 3.38, z_plinth_top - 0.08,
        -3.88, 3.88, -2.64, 3.28, z_plinth_top,
        MAT_STONE, ao_col(0.84, 0.04), ao_col(0.98, 0.0, 0.02),
    )
    # Front (-Y) grounded sandstone entry & ladder terrace apron (Z = -1.60 .. +0.38)
    # Ensures ladder feet and ground doorway stoop sit 100% on buried masonry on desert slopes!
    add_frustum(
        bm, uv, col,
        -3.68, 3.68, -3.50, -2.74, FOOT_Z0,
        -3.54, 3.54, -3.38, -2.68, 0.38,
        MAT_STONE, ao_col(0.68, 0.08), ao_col(0.95, 0.01),
    )
    # Wide sandstone doorstep riser at left doorway (X in [-3.05, -1.35])
    add_frustum(
        bm, uv, col,
        -3.05, -1.35, -3.22, -2.64, 0.34,
        -2.98, -1.42, -3.16, -2.64, z_plinth_top,
        MAT_STONE, ao_col(0.84, 0.04), ao_col(0.98),
    )

    # -----------------------------------------------------------------------
    # 2) Broad ground-floor battered adobe body (Z = +0.55 .. +3.92)
    # -----------------------------------------------------------------------
    add_frustum(
        bm, uv, col,
        -3.84, 3.84, -2.62, 3.22, z_plinth_top,
        -3.68, 3.68, -2.46, 3.06, z_gf_deck,
        MAT_STUCCO, ao_col(0.82, 0.06), ao_col(0.98, 0.0, 0.02),
    )

    # Sculpted Pueblo tapered adobe corner buttresses (seated cleanly atop the sandstone plinth)
    for sx in (-1.0, 1.0):
        # Front corner buttress (max |X| = 3.92, flush with plinth water-table)
        bx0 = sx * 3.64 - (0.28 if sx < 0 else 0.0)
        bx1 = sx * 3.64 + (0.0 if sx < 0 else 0.28)
        tx0 = sx * 3.58 - (0.14 if sx < 0 else 0.0)
        tx1 = sx * 3.58 + (0.0 if sx < 0 else 0.14)
        add_frustum(
            bm, uv, col,
            min(bx0, bx1), max(bx0, bx1), -2.66, -1.85, z_plinth_top,
            min(tx0, tx1), max(tx0, tx1), -2.50, -1.92, z_gf_deck - 0.16,
            MAT_STUCCO, ao_col(0.80, 0.06), ao_col(0.97),
        )
        # Rear corner buttress
        add_frustum(
            bm, uv, col,
            min(bx0, bx1), max(bx0, bx1), 2.40, 3.26, z_plinth_top,
            min(tx0, tx1), max(tx0, tx1), 2.45, 3.10, z_gf_deck - 0.22,
            MAT_STUCCO, ao_col(0.78, 0.07), ao_col(0.95),
        )

    # Ground-floor roof terrace deck pad (warm terracotta-tinted adobe floor at Z = 3.92 .. 3.98)
    add_box(
        bm, uv, col,
        -3.62, 3.62, -2.40, 3.00,
        z_gf_deck - 0.02, z_gf_deck + 0.05,
        MAT_STUCCO_SUN, ao_col(0.88), ao_col(0.99, 0.0, 0.02),
    )

    # Stepped ground-floor Pueblo adobe parapet walls (left, rear-right, and front-left stub)
    # Left (-X) parapet curb along terrace
    add_frustum(
        bm, uv, col,
        -3.72, -3.32, -2.50, -1.10, z_gf_deck,
        -3.68, -3.36, -2.46, -1.12, z_gf_parapet,
        MAT_STUCCO_SUN, ao_col(0.86, 0.04), ao_col(1.00, 0.0, 0.02),
    )
    # Rear (+Y) parapet wall behind the right terrace
    add_frustum(
        bm, uv, col,
        0.78, 3.72, 2.70, 3.10, z_gf_deck,
        0.80, 3.68, 2.74, 3.06, z_gf_parapet + 0.08,
        MAT_STUCCO_SUN, ao_col(0.86, 0.04), ao_col(1.00, 0.0, 0.02),
    )
    # Low sculpted adobe curb under the front & right timber balustrade (Z = 3.92 .. 4.18)
    add_frustum(
        bm, uv, col,
        -3.40, 1.72, -2.52, -2.26, z_gf_deck,
        -3.38, 1.70, -2.49, -2.29, z_gf_deck + 0.24,
        MAT_STUCCO_SUN, ao_col(0.86, 0.04), ao_col(0.99, 0.0, 0.02),
    )
    # Front-right corner parapet pier (anchors right side of ladder arrival & balustrade corner)
    add_frustum(
        bm, uv, col,
        2.78, 3.72, -2.52, -2.14, z_gf_deck,
        2.82, 3.68, -2.48, -2.18, z_gf_parapet,
        MAT_STUCCO_SUN, ao_col(0.86, 0.04), ao_col(1.00, 0.0, 0.02),
    )
    # Right (+X) low adobe curb beneath right terrace balustrade
    add_frustum(
        bm, uv, col,
        3.42, 3.72, -2.22, 2.80, z_gf_deck,
        3.45, 3.68, -2.20, 2.78, z_gf_deck + 0.24,
        MAT_STUCCO_SUN, ao_col(0.86, 0.04), ao_col(0.99, 0.0, 0.02),
    )

    # -----------------------------------------------------------------------
    # 3) Ground-floor projecting cedar vigas (Level 1 roof beams)
    # -----------------------------------------------------------------------
    z_viga_1 = 3.68
    # Front (-Y) projecting vigas across ground facade (clean architectural gap for leaning ladder at X=2.26!)
    for vx in (-3.25, -2.35, -1.45, -0.55, 0.35, 1.25, 3.15):
        add_cylinder_axis(
            bm, uv, col,
            Vector((vx, -2.32, z_viga_1)),
            Vector((vx, -3.02, z_viga_1)),
            0.105, 0.095, 8,
            MAT_CEDAR, ao_col(0.76, 0.06), ao_col(0.96),
        )
    # Rear (+Y) projecting vigas
    for vx in (-3.10, -2.05, -1.00, 0.05, 1.10, 2.15, 3.10):
        add_cylinder_axis(
            bm, uv, col,
            Vector((vx, 2.88, z_viga_1)),
            Vector((vx, 3.50, z_viga_1)),
            0.105, 0.095, 8,
            MAT_CEDAR, ao_col(0.76, 0.06), ao_col(0.95),
        )
    # Left (-X) & Right (+X) side projecting vigas (5 logs per side)
    for vy in (-1.85, -0.75, 0.35, 1.45, 2.45):
        add_cylinder_axis(
            bm, uv, col,
            Vector((-3.50, vy, z_viga_1)),
            Vector((-4.10, vy, z_viga_1)),
            0.100, 0.090, 8,
            MAT_CEDAR, ao_col(0.76, 0.06), ao_col(0.95),
        )
        add_cylinder_axis(
            bm, uv, col,
            Vector((3.50, vy, z_viga_1)),
            Vector((4.10, vy, z_viga_1)),
            0.100, 0.090, 8,
            MAT_CEDAR, ao_col(0.76, 0.06), ao_col(0.95),
        )

    # -----------------------------------------------------------------------
    # 4) Ground-floor openings (recessed wooden doorway, arched ground window, side windows)
    # -----------------------------------------------------------------------
    # Note: ground front wall slopes gently from Y=-2.62 at Z=0.55 to Y=-2.46 at Z=3.92
    # At mid-height Z~1.8 m, wall plane is at Y ≈ -2.56
    add_pueblo_doorway(bm, uv, col, wall_y=-2.57, xc=-2.20, z0=z_plinth_top, w=1.28, h=2.24)
    add_arched_ground_window(bm, uv, col, wall_y=-2.55, xc=0.10, z_sill=1.28, w=1.34, h_rect=0.92)

    # Side & rear ground windows
    add_recessed_window(bm, uv, col, "left", -3.77, 0.25, 2.15, 1.04, 1.16, turquoise=True)
    add_recessed_window(bm, uv, col, "right", 3.77, 0.20, 2.15, 1.12, 1.18, turquoise=True)
    add_recessed_window(bm, uv, col, "back", 3.15, -1.65, 2.15, 1.04, 1.14, turquoise=True)
    add_recessed_window(bm, uv, col, "back", 3.15, 1.65, 2.15, 1.04, 1.14, turquoise=True)

    # -----------------------------------------------------------------------
    # 5) Offset Upper-Story Pueblo Volume (Z = +3.92 .. +8.16, chimney to +8.60)
    # -----------------------------------------------------------------------
    # Positioned left-rear: X in [-3.54, +0.96], Y in [-1.22, +2.98]
    # Leaves generous L-shaped terrace on front (-Y) and right (+X)!
    add_frustum(
        bm, uv, col,
        -3.54, 0.96, -1.22, 2.98, z_gf_deck,
        -3.40, 0.84, -1.10, 2.86, z_uf_roof,
        MAT_STUCCO_SUN, ao_col(0.86, 0.04), ao_col(1.00, 0.0, 0.03),
    )

    # Stepped Pueblo upper parapet walls with heroic stepped corner shoulders (Z = 7.66 .. 8.28)
    # Front (-Y) upper parapet
    add_frustum(
        bm, uv, col,
        -3.44, 0.88, -1.14, -0.82, z_uf_roof,
        -3.40, 0.84, -1.10, -0.85, z_uf_parapet,
        MAT_STUCCO_SUN, ao_col(0.88, 0.03), ao_col(1.00, 0.0, 0.03),
    )
    # Back (+Y) upper parapet
    add_frustum(
        bm, uv, col,
        -3.44, 0.88, 2.58, 2.90, z_uf_roof,
        -3.40, 0.84, 2.61, 2.86, z_uf_parapet + 0.08,
        MAT_STUCCO_SUN, ao_col(0.86, 0.04), ao_col(1.00, 0.0, 0.02),
    )
    # Left (-X) upper parapet
    add_frustum(
        bm, uv, col,
        -3.44, -3.12, -0.86, 2.62, z_uf_roof,
        -3.40, -3.15, -0.88, 2.60, z_uf_parapet + 0.04,
        MAT_STUCCO_SUN, ao_col(0.88, 0.03), ao_col(1.00, 0.0, 0.03),
    )
    # Right (+X) upper parapet
    add_frustum(
        bm, uv, col,
        0.56, 0.88, -0.86, 2.62, z_uf_roof,
        0.59, 0.84, -0.88, 2.60, z_uf_parapet,
        MAT_STUCCO_SUN, ao_col(0.88, 0.03), ao_col(1.00, 0.0, 0.03),
    )
    # Iconic stepped Pueblo parapet crown shoulders on the front-left & front-right upper corners
    add_frustum(
        bm, uv, col,
        -3.44, -2.18, -1.14, -0.76, z_uf_parapet - 0.04,
        -3.38, -2.24, -1.08, -0.80, 8.42,
        MAT_STUCCO_SUN, ao_col(0.92, 0.01), ao_col(1.00, 0.0, 0.03),
    )
    add_frustum(
        bm, uv, col,
        -0.18, 0.88, -1.14, -0.76, z_uf_parapet - 0.04,
        -0.14, 0.84, -1.08, -0.80, 8.34,
        MAT_STUCCO_SUN, ao_col(0.92, 0.01), ao_col(1.00, 0.0, 0.03),
    )

    # Sculpted battered adobe kiva chimney with terracotta pot reaching Z = +8.60 m
    ch_x, ch_y = -2.20, 1.55
    add_frustum(
        bm, uv, col,
        ch_x - 0.50, ch_x + 0.50, ch_y - 0.50, ch_y + 0.50, z_uf_roof - 0.05,
        ch_x - 0.38, ch_x + 0.38, ch_y - 0.38, ch_y + 0.38, 8.32,
        MAT_STUCCO_SUN, ao_col(0.86, 0.04), ao_col(1.00, 0.0, 0.03),
    )
    add_cylinder_axis(
        bm, uv, col,
        Vector((ch_x, ch_y, 8.26)),
        Vector((ch_x, ch_y, 8.60)),
        0.21, 0.17, 10,
        MAT_TERRACOTTA, ao_col(0.88), ao_col(1.00, 0.0, 0.02),
    )

    # -----------------------------------------------------------------------
    # 6) Upper-story projecting cedar vigas (Level 2 roof beams)
    # -----------------------------------------------------------------------
    z_viga_2 = 7.42
    # Front (-Y) upper vigas (6 cedar logs projecting over the front balcony)
    for vx in (-3.00, -2.28, -1.56, -0.84, -0.12, 0.56):
        add_cylinder_axis(
            bm, uv, col,
            Vector((vx, -0.96, z_viga_2)),
            Vector((vx, -1.68, z_viga_2)),
            0.098, 0.088, 8,
            MAT_CEDAR, ao_col(0.78, 0.05), ao_col(0.98, 0.0, 0.02),
        )
    # Back (+Y) upper vigas
    for vx in (-2.95, -2.10, -1.25, -0.40, 0.45):
        add_cylinder_axis(
            bm, uv, col,
            Vector((vx, 2.70, z_viga_2)),
            Vector((vx, 3.36, z_viga_2)),
            0.098, 0.088, 8,
            MAT_CEDAR, ao_col(0.78, 0.05), ao_col(0.96),
        )
    # Left (-X) & Right (+X) upper vigas
    for vy in (-0.55, 0.35, 1.25, 2.15):
        add_cylinder_axis(
            bm, uv, col,
            Vector((-3.25, vy, z_viga_2)),
            Vector((-3.96, vy, z_viga_2)),
            0.094, 0.084, 8,
            MAT_CEDAR, ao_col(0.78, 0.05), ao_col(0.96),
        )
        add_cylinder_axis(
            bm, uv, col,
            Vector((0.70, vy, z_viga_2)),
            Vector((1.42, vy, z_viga_2)),
            0.094, 0.084, 8,
            MAT_CEDAR, ao_col(0.78, 0.05), ao_col(0.98),
        )

    # Upper-story openings:
    # Front (-Y) turquoise-trimmed twin-pane window overlooking the front terrace
    add_recessed_window(bm, uv, col, "front", -1.16, -1.28, 5.75, 1.38, 1.26, turquoise=True)
    # Left (-X) upper window
    add_recessed_window(bm, uv, col, "left", -3.47, 0.85, 5.75, 0.96, 1.12, turquoise=True)
    # Back (+Y) upper window
    add_recessed_window(bm, uv, col, "back", 2.92, -1.25, 5.75, 1.05, 1.12, turquoise=True)
    # Right (+X) upper terrace doorway opening directly onto the right terrace deck!
    # Built as a recessed cedar & turquoise terrace door at X = +0.90, Y in [-0.15, +0.95], Z = 3.96..6.06
    td_y0, td_y1 = -0.15, 0.95
    td_z0, td_z1 = z_gf_deck + 0.04, z_gf_deck + 2.14
    add_box(bm, uv, col, 0.84, 0.96, td_y0 + 0.06, td_y1 - 0.06, td_z0, td_z1 - 0.06, MAT_CEDAR_DARK, ao_col(0.80, 0.05), ao_col(0.96))
    add_box(bm, uv, col, 0.92, 1.02, td_y0 - 0.04, td_y0 + 0.09, td_z0, td_z1 + 0.04, MAT_TURQUOISE, ao_col(0.84), ao_col(0.98))
    add_box(bm, uv, col, 0.92, 1.02, td_y1 - 0.09, td_y1 + 0.04, td_z0, td_z1 + 0.04, MAT_TURQUOISE, ao_col(0.84), ao_col(0.98))
    add_box(bm, uv, col, 0.92, 1.02, td_y0 + 0.09, td_y1 - 0.09, td_z1 - 0.08, td_z1 + 0.04, MAT_TURQUOISE, ao_col(0.84), ao_col(0.98))
    add_box(bm, uv, col, 0.84, 1.10, td_y0 - 0.24, td_y1 + 0.24, td_z1 + 0.04, td_z1 + 0.22, MAT_CEDAR, ao_col(0.78, 0.06), ao_col(0.96))
    # Small glazed upper lite in the terrace door
    add_box(bm, uv, col, 0.94, 0.99, td_y0 + 0.22, td_y1 - 0.22, td_z1 - 0.86, td_z1 - 0.24, MAT_WINDOW, ao_col(0.86), ao_col(0.98))

    # -----------------------------------------------------------------------
    # 7) Upper timber balcony balustrade (wraps front & right terrace, gap for ladder!)
    # -----------------------------------------------------------------------
    z_bal_base = z_gf_deck + 0.20
    # Front balcony balustrade from left parapet (-3.32) to ladder arrival opening (+1.68)
    add_balustrade_span(
        bm, uv, col,
        Vector((-3.32, -2.38, 0.0)),
        Vector((1.68, -2.38, 0.0)),
        z_deck=z_bal_base, h=0.96, post_spacing=0.35,
    )
    # Right terrace balustrade from front-right parapet pier (+3.56, -2.14) to rear parapet (+3.56, +2.72)
    add_balustrade_span(
        bm, uv, col,
        Vector((3.56, -2.14, 0.0)),
        Vector((3.56, 2.72, 0.0)),
        z_deck=z_bal_base, h=0.96, post_spacing=0.36,
    )

    # -----------------------------------------------------------------------
    # 8) Iconic leaning wooden pueblo ladder (ground terrace -> upper deck)
    # -----------------------------------------------------------------------
    # Positioned cleanly in the front-right balustrade gap (X = +2.26)
    add_pueblo_ladder(
        bm, uv, col,
        xc=2.26,
        y_bot=-3.30,
        z_bot=0.38,
        y_top_deck=-2.42,
        z_top_deck=z_gf_deck + 0.05,
        pole_extend_z=1.34,
    )

    # -----------------------------------------------------------------------
    # 9) Clay terracotta pots on the terrace ledge & entry stoop
    # -----------------------------------------------------------------------
    # Front-right parapet corner ledge pot (hero silhouette against sky!)
    add_lathe_pot(bm, uv, col, cx=3.24, cy=-2.32, z_base=z_gf_parapet - 0.01, scale_r=0.22, scale_h=0.50, segs=10, with_agave=True)
    # Front-left parapet ledge pot
    add_lathe_pot(bm, uv, col, cx=-3.52, cy=-2.28, z_base=z_gf_parapet - 0.01, scale_r=0.20, scale_h=0.44, segs=10, with_agave=False)
    # Upper terrace deck cluster near right terrace edge & upper doorway
    add_lathe_pot(bm, uv, col, cx=3.02, cy=-1.55, z_base=z_gf_deck + 0.04, scale_r=0.27, scale_h=0.62, segs=10, with_agave=True)
    add_lathe_pot(bm, uv, col, cx=2.55, cy=-1.35, z_base=z_gf_deck + 0.04, scale_r=0.19, scale_h=0.40, segs=10, with_agave=False)
    add_lathe_pot(bm, uv, col, cx=1.34, cy=1.62, z_base=z_gf_deck + 0.04, scale_r=0.24, scale_h=0.54, segs=10, with_agave=False)
    # Ground-level entry terrace pot beside the recessed doorway
    add_lathe_pot(bm, uv, col, cx=-3.32, cy=-3.05, z_base=0.38, scale_r=0.24, scale_h=0.52, segs=10, with_agave=True)

    # NEVER call global bmesh.ops.recalc_face_normals(bm, faces=bm.faces) on multi-shell meshes!
    # Every sub-shell above was constructed closed and strictly outward-wound.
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

    # Smooth shading by default with selective sharp creases at 46 deg
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(46.0)
    mod.use_edge_sharp = True
    return obj


# ---------------------------------------------------------------------------
# glTF export & strict programmatic verification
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
        "stucco": "adobe_house_2_stucco.png",
        "stone": "adobe_house_2_stone.png",
        "cedar": "adobe_house_2_cedar.png",
        "terracotta": "adobe_house_2_terracotta.png",
    }
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        chosen = "adobe_house_2_stucco.png"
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
            tkey, thex = def_by_name[mname]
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
        assert u.startswith("../textures/adobe_house_2_"), f"unexpected image URI: {u}"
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

    # Verify outward winding per connected closed manifold shell via signed volume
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

    assert non_oriented_shells == 0, f"non-oriented closed shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"closed inverted shells: {inverted_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "tris": total_tris,
        "min_color0_lin": min_c0,
        "materials": len(doc.get("materials", [])),
        "textures": sorted(set(uris)),
        "closed_shells": closed_shells,
        "inverted_shells": inverted_shells,
        "non_oriented_shells": non_oriented_shells,
    }


# ---------------------------------------------------------------------------
# Fast Pass 1 Draft 3-quarter Cycles preview (-Y looking +Y, 800x600)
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
    """Fast 800x600 3-quarter Cycles preview from -Y looking +Y under desert daylight."""
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_draft.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
    obj.hide_render = False

    # Desert sand ground plane at Z = 0.0 (translucent enough to confirm buried plinth seating)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (26.0, 26.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("DesertSandDatum", hex_lin_rgba(0xC99B6E), alpha=0.82))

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
        # Pale desert day sky (#8EB0CC -> warm horizon tint)
        bg.inputs[0].default_value = (0.58, 0.70, 0.80, 1.0)
        bg.inputs[1].default_value = 0.90

    # Warm desert key sun from front-left (-Y, -X) casting crisp stepped terrace shadows
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.85
    sun.data.color = (1.0, 0.94, 0.84)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-32))

    # Cool desert sky fill on the camera side so shadows stay slate-indigo, never black
    bpy.ops.object.light_add(type="AREA", location=(11.0, -14.0, 9.0))
    fill = bpy.context.active_object
    fill.data.energy = 650.0
    fill.data.size = 16.0
    fill.data.color = (0.78, 0.88, 1.0)
    fill.rotation_euler = (math.radians(66), 0.0, math.radians(34))

    # 3-quarter camera on -Y looking +Y (slightly +X to showcase front facade + stepped right terrace!)
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 42.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 150.0
    _aim_camera(cam, Vector((9.2, -15.6, 6.4)), Vector((-0.15, 0.0, 3.65)))
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 24
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    bpy.data.objects.remove(gplane, do_unlink=True)
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_paths = generate_textures()
    mats = make_materials(tex_paths)
    obj = build_adobe_house_2(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_draft_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_adobe_house_2 Pass 1 Draft Summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Preview:         {preview_path}")
    print(f"Textures:        {', '.join(stats['textures'])}")
    print(f"Facing:          Blender -Y -> glTF +Z")
    print(f"AABB min (glTF): X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m")
    print(f"AABB max (glTF): X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m")
    print(f"Size (glTF):     W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried plinth:   glTF Y = {mn[1]:.3f} m (target -1.600 m)")
    print(f"Triangles:       {stats['tris']}")
    print(f"Closed shells:   {stats['closed_shells']} (inverted={stats['inverted_shells']}, non_oriented={stats['non_oriented_shells']})")
    print(f"Materials:       {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"Min COLOR_0 lin: {stats['min_color0_lin']:.4f} (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
