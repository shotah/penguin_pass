# SPDX-License-Identifier: CC0-1.0
"""Pass 1 (Draft / Blockout) for `pp_lookout_tower` (Firewatch-inspired Caldera Summit Lookout Tower).

Authors the iconic desert summit lookout tower for Redrock Caldera in Blender 5.3
matching the Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`) and
Blender-to-Godot contract (`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Entrance stair faces Blender `-Y` (glTF `+Z`).
- Base footprint: ~6.0 x 6.0 m, height ~13.8 m above Z = 0.0.
- Tall tapered 4-leg weathered pine/cedar timber trestle with 3 bays of X-bracing,
  3-flight exterior switchback timber stairs with handrails, cantilevered wraparound
  observation catwalk deck at Z = 9.0 m with safety balustrade, classic 360-degree
  windowed lookout cab (~4.0 x 4.0 m) with propped-open hinged sunshade shutters,
  and wide overhanging pyramidal hipped roof with louvered cupola & lightning rod.
- Buried battered desert sandstone piers (and stair entry plinth) extending cleanly
  down to Z = -2.20 m with closed bottom caps (`origin_at_base: false`, `lift_m: 0.0`).
- Smooth shading (`face.smooth = True`) with selective sharp creases (`EDGE_SPLIT`
  at 46 deg), outward-wound closed manifold shells verified via per-shell signed volume,
  linear `COLOR_0 >= 0.27`, opaque matte PBR (`roughness = 0.96`, `metallic = 0.0`,
  `specularFactor = 0.0`, `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_lookout_tower.py"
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

ASSET_ID = "pp_lookout_tower"
FOOT_Z0 = -2.20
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
# Vectorized seamless 512x512 procedural textures (lookout_tower_*.png)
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


def _h_blk(c_arr: np.ndarray, r_arr: np.ndarray, seed: float) -> np.ndarray:
    val = np.sin(c_arr * 127.1 + r_arr * 311.7 + seed * 74.7) * 43758.5453123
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
    """Generate five 512x512 seamless matte stylized Firewatch-inspired textures."""
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float64)
    u, v = np.meshgrid(lin, lin)

    # 1) lookout_tower_stone.png — Stratified warm desert sandstone blocks (#C48350 - #D89B65)
    rows = 5
    wob_v = (_fbm_grid(u, v, 4, 4, 2, 3.1) - 0.5) * 0.014
    wob_u = (_fbm_grid(u, v, 4, 4, 2, 7.9) - 0.5) * 0.012
    vv = (v + wob_v) % 1.0
    uu = (u + wob_u) % 1.0
    row = np.floor(vv * rows).astype(np.int32) % rows
    v_loc = (vv * rows) % 1.0

    cols = 4
    row_off = ((row % 2) * 0.5 + (row == 2) * 0.21 + (row == 3) * 0.34) / cols
    u_shift = (uu + row_off) % 1.0
    col = np.floor(u_shift * cols).astype(np.int32) % cols
    u_loc = (u_shift * cols) % 1.0

    tone = 0.88 + 0.18 * _h_blk(col, row, 2.7)
    strata = 1.0 + 0.055 * np.sin((v * 14.0 + (_fbm_grid(u, v, 4, 4, 2, 11.3) - 0.5) * 0.35) * math.tau)
    grain = 0.94 + 0.10 * _fbm_grid(u, v, 6, 6, 3, 5.4)
    bevel = (
        1.0
        + 0.06 * np.clip((v_loc - 0.82) / 0.13, 0.0, 1.0)
        - 0.06 * np.clip((0.16 - v_loc) / 0.12, 0.0, 1.0)
    )
    edge_v = np.minimum(v_loc, 1.0 - v_loc)
    edge_u = np.minimum(u_loc, 1.0 - u_loc) * (rows / cols)
    mortar_w = 0.058
    m_fac = np.minimum(np.clip(edge_v / mortar_w, 0.0, 1.0), np.clip(edge_u / mortar_w, 0.0, 1.0))
    m_sm = m_fac * m_fac * (3.0 - 2.0 * m_fac)

    bs = hex_srgb(0xC98B56)
    mt = hex_srgb(0x764D3C)
    sr = bs[0] * tone * strata * grain * bevel
    sg = bs[1] * tone * strata * grain * bevel
    sb = bs[2] * tone * strata * grain * bevel
    stone_rgb = np.stack(
        [
            mt[0] + (sr - mt[0]) * m_sm,
            mt[1] + (sg - mt[1]) * m_sm,
            mt[2] + (sb - mt[2]) * m_sm,
        ],
        axis=-1,
    )
    p_stone = _save_png("lookout_tower_stone.png", stone_rgb)

    # 2) lookout_tower_wood.png — Sun-weathered warm pine/cedar timber (#A27046 - #C28F5E)
    planks = 4
    plank_idx = np.floor(u * planks).astype(np.int32) % planks
    pu = (u * planks) % 1.0
    p_tone = 0.91 + 0.15 * _h_blk(plank_idx, np.zeros_like(plank_idx), 9.3)
    grain_warp = (_fbm_grid(u, v, 6, 3, 2, 42.1) - 0.5) * 0.14
    rings = np.sin((u * 24.0 + grain_warp * 10.0) * math.tau) * 0.5 + 0.5
    streaks = _fbm_grid(u, v, 16, 4, 3, 61.7)
    w_var = (0.90 + 0.12 * streaks + 0.05 * (rings - 0.5)) * p_tone
    seam_d = np.minimum(pu, 1.0 - pu)
    seam = np.clip(seam_d / 0.04, 0.0, 1.0)
    seam_sm = 0.74 + 0.26 * (seam * seam * (3.0 - 2.0 * seam))

    bw = hex_srgb(0xB17E51)
    wood_rgb = np.stack(
        [
            bw[0] * w_var * seam_sm,
            bw[1] * w_var * seam_sm,
            bw[2] * w_var * seam_sm,
        ],
        axis=-1,
    )
    p_wood = _save_png("lookout_tower_wood.png", wood_rgb)

    # 3) lookout_tower_siding.png — Horizontal weathered sage-olive/warm-cedar clapboard (#728268)
    laps = 8
    lv = (v * laps) % 1.0
    l_idx = np.floor(v * laps).astype(np.int32) % laps
    l_tone = 0.93 + 0.12 * _h_blk(np.zeros_like(l_idx), l_idx, 15.1)
    lap_shade = 0.78 + 0.22 * np.clip(lv / 0.18, 0.0, 1.0)
    lap_hi = 1.0 + 0.05 * np.clip((lv - 0.85) / 0.15, 0.0, 1.0)
    s_grain = 0.95 + 0.08 * _fbm_grid(u, v, 4, 14, 3, 33.4)
    bsid = hex_srgb(0x74856A)
    siding_rgb = np.stack(
        [
            bsid[0] * l_tone * lap_shade * lap_hi * s_grain,
            bsid[1] * l_tone * lap_shade * lap_hi * s_grain,
            bsid[2] * l_tone * lap_shade * lap_hi * s_grain,
        ],
        axis=-1,
    )
    p_siding = _save_png("lookout_tower_siding.png", siding_rgb)

    # 4) lookout_tower_roof.png — Warm terracotta-cedar roof shakes (#B65B40 - #CE7453)
    t_rows = 8
    t_cols = 8
    rv = (v * t_rows) % 1.0
    r_idx = np.floor(v * t_rows).astype(np.int32) % t_rows
    tu = (u + (r_idx % 2) * (0.5 / t_cols)) % 1.0
    c_idx = np.floor(tu * t_cols).astype(np.int32) % t_cols
    cu = (tu * t_cols) % 1.0

    t_step = 0.89 + 0.20 * _h_blk(c_idx, r_idx, 18.2)
    t_warm = (_h_blk(c_idx + 5, r_idx + 9, 27.4) - 0.5) * 0.045
    course_shadow = 0.74 + 0.26 * np.clip(rv / 0.20, 0.0, 1.0)
    seam_c = np.minimum(cu, 1.0 - cu)
    c_gap = 0.82 + 0.18 * np.clip(seam_c / 0.06, 0.0, 1.0)
    shake_n = 0.95 + 0.09 * _fbm_grid(u, v, 10, 6, 3, 71.9)
    bt = hex_srgb(0xBE6244)
    roof_rgb = np.stack(
        [
            (bt[0] + t_warm) * t_step * course_shadow * c_gap * shake_n,
            (bt[1] + t_warm * 0.45) * t_step * course_shadow * c_gap * shake_n,
            (bt[2] - t_warm * 0.20) * t_step * course_shadow * c_gap * shake_n,
        ],
        axis=-1,
    )
    p_roof = _save_png("lookout_tower_roof.png", roof_rgb)

    # 5) lookout_tower_glass.png — Deep sky-reflecting matte glass (stylized diagonal bands)
    sky_top = np.array(hex_srgb(0x497394))
    sky_mid = np.array(hex_srgb(0x7FA3BC))
    sky_hor = np.array(hex_srgb(0xC6D2CF))
    warm_in = np.array(hex_srgb(0xBA9364))

    # Vertical sky gradient + stylized graphic diagonal reflection band
    t_v = np.clip(v, 0.0, 1.0)
    base_col = np.where(
        t_v[:, :, None] > 0.45,
        sky_mid * (1.0 - (t_v[:, :, None] - 0.45) / 0.55) + sky_top * ((t_v[:, :, None] - 0.45) / 0.55),
        warm_in * (1.0 - t_v[:, :, None] / 0.45) * 0.45 + sky_mid * (0.55 + 0.45 * t_v[:, :, None] / 0.45),
    )
    diag = (u * 0.72 + v * 0.48) % 1.0
    stripe1 = np.exp(-((diag - 0.32) / 0.065) ** 2) * 0.52
    stripe2 = np.exp(-((diag - 0.46) / 0.032) ** 2) * 0.36
    refl = np.clip(stripe1 + stripe2, 0.0, 0.65)[:, :, None]
    glass_rgb = base_col * (1.0 - refl) + sky_hor * refl
    # Soft matte edge framing vignette (keeps luma safely >= 0.25)
    vign = 0.88 + 0.12 * np.sin(u * math.pi) * np.sin(v * math.pi)
    glass_rgb = glass_rgb * vign[:, :, None]
    p_glass = _save_png("lookout_tower_glass.png", glass_rgb)

    return {
        "stone": p_stone,
        "wood": p_wood,
        "siding": p_siding,
        "roof": p_roof,
        "glass": p_glass,
    }


# ---------------------------------------------------------------------------
# Materials (5 textured PBR + crisp solid matte accents, all opaque matte)
# ---------------------------------------------------------------------------

MAT_STONE = 0        # lookout_tower_stone.png (sandstone piers)
MAT_WOOD = 1         # lookout_tower_wood.png (weathered pine/cedar trestle, stairs, deck)
MAT_WOOD_DARK = 2    # lookout_tower_wood.png tinted warm chestnut (stringers, knee-braces)
MAT_SIDING = 3       # lookout_tower_siding.png (cab lower clapboard siding)
MAT_ROOF = 4         # lookout_tower_roof.png (terracotta-cedar pyramidal roof shakes)
MAT_GLASS = 5        # lookout_tower_glass.png (deep sky-reflecting matte glass)
MAT_TRIM_OLIVE = 6   # matte Firewatch olive trim (#4E6655)
MAT_SHUTTER = 7      # matte burnt terracotta shutters & accents (#BA5B3F)
MAT_IRON = 8         # matte weathered slate-iron gussets & lightning rod (#444E5C)
MAT_BRASS = 9        # matte warm brass finial & door handle (#D6A856)

MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("Sandstone", "stone", None),
    ("TimberCedar", "wood", None),
    ("TimberDark", "wood", 0xC8A58A),
    ("CabSiding", "siding", None),
    ("RoofShakes", "roof", None),
    ("SkyGlass", "glass", None),
    ("TrimOlive", None, 0x4E6655),
    ("ShutterTerra", None, 0xBA5B3F),
    ("WeatheredIron", None, 0x444E5C),
    ("WarmBrass", None, 0xD6A856),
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
# BMesh closed-shell geometry helpers (strictly outward-wound!)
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
        su, sv = 1.0 / 1.80, 1.0 / 1.40
    elif mat_idx in (MAT_WOOD, MAT_WOOD_DARK):
        su, sv = 0.55, 0.55
    elif mat_idx == MAT_SIDING:
        su, sv = 0.50, 0.85
    elif mat_idx == MAT_ROOF:
        su, sv = 0.50, 0.50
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
    glass_uv: bool = False,
) -> None:
    """Closed 6-face axis-aligned box with strictly outward-wound faces."""
    assert x0 < x1 and y0 < y1 and z0 < z1, f"invalid box bounds: ({x0},{x1}) ({y0},{y1}) ({z0},{z1})"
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
    guv = [(0.04, 0.04), (0.96, 0.04), (0.96, 0.96), (0.04, 0.96)] if glass_uv else None
    quads = [
        ([p000, p100, p101, p001], [c_bot, c_bot, c_top, c_top], Vector((0, -1, 0)), guv),
        ([p110, p010, p011, p111], [c_bot, c_bot, c_top, c_top], Vector((0, 1, 0)), guv),
        ([p010, p000, p001, p011], [c_bot, c_bot, c_top, c_top], Vector((-1, 0, 0)), guv),
        ([p100, p110, p111, p101], [c_bot, c_bot, c_top, c_top], Vector((1, 0, 0)), guv),
        ([p001, p101, p111, p011], [c_top] * 4, Vector((0, 0, 1)), None),
        ([p010, p110, p100, p000], [c_bot] * 4, Vector((0, 0, -1)), None),
    ]
    for pts, cols, exp, euv in quads:
        add_face(bm, uv, col, pts, mat_idx, cols, exp, explicit_uvs=euv)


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
    """Closed tapered rectangular frustum with strictly outward-wound faces."""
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
    up_hint: Vector | None = None,
) -> None:
    """Closed rectangular timber/iron beam running from `a` to `b`."""
    axis = b - a
    if axis.length < 1e-6:
        return
    fwd = axis.normalized()
    if up_hint is not None and abs(fwd.dot(up_hint.normalized())) < 0.96:
        ref = up_hint.normalized()
    else:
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
    length = axis.length
    # Grain runs cleanly along the length of each beam
    u_len = length * 0.45
    sides = [
        ([r0[0], r0[1], r1[1], r1[0]], -up, [c_bot, c_bot, c_bot, c_bot]),
        ([r0[1], r0[2], r1[2], r1[1]], right, [c_bot, c_top, c_top, c_bot]),
        ([r0[2], r0[3], r1[3], r1[2]], up, [c_top, c_top, c_top, c_top]),
        ([r0[3], r0[0], r1[0], r1[3]], -right, [c_top, c_bot, c_bot, c_top]),
    ]
    for pts, exp, cols in sides:
        add_face(
            bm, uv, col, pts, mat_idx, cols, exp,
            explicit_uvs=[(0.0, 0.0), (0.30, 0.0), (0.30, u_len), (0.0, u_len)],
        )
    add_face(bm, uv, col, [r0[3], r0[2], r0[1], r0[0]], mat_idx, [c_bot] * 4, a - center)
    add_face(bm, uv, col, [r1[0], r1[1], r1[2], r1[3]], mat_idx, [c_top] * 4, b - center)


def add_cylinder_z(
    bm,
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
    c_bot,
    c_top,
) -> None:
    """Closed tapered vertical cylinder."""
    assert z1 > z0 and r0 > 0.0 and r1 > 0.0 and segs >= 3
    b_ring = [
        Vector((cx + r0 * math.cos(i * math.tau / segs), cy + r0 * math.sin(i * math.tau / segs), z0))
        for i in range(segs)
    ]
    t_ring = [
        Vector((cx + r1 * math.cos(i * math.tau / segs), cy + r1 * math.sin(i * math.tau / segs), z1))
        for i in range(segs)
    ]
    for i in range(segs):
        j = (i + 1) % segs
        ang = (i + 0.5) * math.tau / segs
        exp = Vector((math.cos(ang), math.sin(ang), 0.0))
        add_face(bm, uv, col, [b_ring[i], b_ring[j], t_ring[j], t_ring[i]], mat_idx, [c_bot, c_bot, c_top, c_top], exp)
    add_face(bm, uv, col, t_ring, mat_idx, [c_top] * segs, Vector((0, 0, 1)))
    add_face(bm, uv, col, list(reversed(b_ring)), mat_idx, [c_bot] * segs, Vector((0, 0, -1)))


def add_ellipsoid(
    bm,
    uv,
    col,
    center: Vector,
    rx: float,
    ry: float,
    rz: float,
    u_segs: int,
    v_segs: int,
    mat_idx: int,
    c_bot,
    c_top,
) -> None:
    """Closed smooth ellipsoid (finial sphere, anemometer cups)."""
    rings: list[list[Vector]] = []
    for iv in range(1, v_segs):
        phi = -0.5 * math.pi + math.pi * (iv / v_segs)
        cp = math.cos(phi)
        sp = math.sin(phi)
        ring = []
        for iu in range(u_segs):
            th = iu * math.tau / u_segs
            ring.append(center + Vector((rx * cp * math.cos(th), ry * cp * math.sin(th), rz * sp)))
        rings.append(ring)

    p_bot = Vector((center.x, center.y, center.z - rz))
    p_top = Vector((center.x, center.y, center.z + rz))

    def lerp_col(t: float):
        return tuple(c_bot[k] + (c_top[k] - c_bot[k]) * clamp01(t) for k in range(4))

    for iu in range(u_segs):
        j = (iu + 1) % u_segs
        c0 = lerp_col(0.15)
        exp_bot = (p_bot + rings[0][j] + rings[0][iu]) / 3.0 - center
        add_face(bm, uv, col, [p_bot, rings[0][j], rings[0][iu]], mat_idx, [c_bot, c0, c0], exp_bot)
        for ir in range(len(rings) - 1):
            ca = lerp_col((ir + 1) / v_segs)
            cb = lerp_col((ir + 2) / v_segs)
            mid = (rings[ir][iu] + rings[ir][j] + rings[ir + 1][j] + rings[ir + 1][iu]) * 0.25
            add_face(
                bm, uv, col,
                [rings[ir][iu], rings[ir][j], rings[ir + 1][j], rings[ir + 1][iu]],
                mat_idx, [ca, ca, cb, cb], mid - center,
            )
        ct = lerp_col(0.85)
        exp_top = (rings[-1][iu] + rings[-1][j] + p_top) / 3.0 - center
        add_face(bm, uv, col, [rings[-1][iu], rings[-1][j], p_top], mat_idx, [ct, ct, c_top], exp_top)


def add_pyramidal_roof_shell(
    bm,
    uv,
    col,
    outer_r: float,
    top_r: float,
    z_eave: float,
    z_top: float,
    thick: float,
    roof_mat: int,
    soffit_mat: int,
    fascia_mat: int,
) -> None:
    """Closed pyramidal hipped roof shell with real eave thickness, sloped soffit,
    and clean slope-aligned shingle UVs."""
    rise = z_top - z_eave
    run = outer_r - top_r
    slope_len = math.hypot(run, rise)

    # Outer corners (CCW from above: FL, FR, BR, BL)
    o_eave = [
        Vector((-outer_r, -outer_r, z_eave)),
        Vector((outer_r, -outer_r, z_eave)),
        Vector((outer_r, outer_r, z_eave)),
        Vector((-outer_r, outer_r, z_eave)),
    ]
    o_top = [
        Vector((-top_r, -top_r, z_top)),
        Vector((top_r, -top_r, z_top)),
        Vector((top_r, top_r, z_top)),
        Vector((-top_r, top_r, z_top)),
    ]
    # Vertical fascia bottom & soffit underside (shifted cleanly down by thick)
    dz_top = thick * (slope_len / run)
    i_eave = [Vector((p.x, p.y, z_eave - thick)) for p in o_eave]
    i_top = [Vector((p.x, p.y, z_top - dz_top)) for p in o_top]

    c_low = ao_col(0.84, 0.04)
    c_hi = ao_col(1.00, 0.0, 0.02)
    c_fascia = ao_col(0.88, 0.03)
    c_under = ao_col(0.72, 0.07)

    # Outward normals for each of the 4 sides: Front(-Y), Right(+X), Back(+Y), Left(-X)
    horiz_out = [
        Vector((0.0, -1.0, 0.0)),
        Vector((1.0, 0.0, 0.0)),
        Vector((0.0, 1.0, 0.0)),
        Vector((-1.0, 0.0, 0.0)),
    ]
    v_span = slope_len / 1.95
    u_bot = (2.0 * outer_r) / 2.15
    u_top = (2.0 * top_r) / 2.15
    u_pad = 0.5 * (u_bot - u_top)

    for s in range(4):
        s2 = (s + 1) % 4
        hdir = horiz_out[s]
        n_slope = (hdir * (rise / slope_len) + Vector((0.0, 0.0, run / slope_len))).normalized()
        # Outer roof slope (terracotta-cedar shakes)
        add_face(
            bm, uv, col,
            [o_eave[s], o_eave[s2], o_top[s2], o_top[s]],
            roof_mat,
            [c_low, c_low, c_hi, c_hi],
            n_slope,
            explicit_uvs=[(0.0, 0.0), (u_bot, 0.0), (u_bot - u_pad, v_span), (u_pad, v_span)],
        )
        # Eave fascia band (olive trim)
        add_face(
            bm, uv, col,
            [i_eave[s], i_eave[s2], o_eave[s2], o_eave[s]],
            fascia_mat,
            [c_under, c_under, c_fascia, c_fascia],
            hdir,
        )
        # Underside sloped soffit (warm dark cedar)
        add_face(
            bm, uv, col,
            [i_eave[s2], i_eave[s], i_top[s], i_top[s2]],
            soffit_mat,
            [c_under] * 4,
            -n_slope,
        )

    # Close top flat cap (under cupola) & inner underside cap so shell is 100% closed manifold!
    add_face(bm, uv, col, [o_top[0], o_top[1], o_top[2], o_top[3]], roof_mat, [c_hi] * 4, Vector((0, 0, 1)))
    add_face(bm, uv, col, [i_top[3], i_top[2], i_top[1], i_top[0]], soffit_mat, [c_under] * 4, Vector((0, 0, -1)))

    # 4 crisp hip-ridge cap beams running along the 4 diagonal hips
    for s in range(4):
        a = o_eave[s] + Vector((0.0, 0.0, 0.03))
        b = o_top[s] + Vector((0.0, 0.0, 0.04))
        add_oriented_beam(bm, uv, col, a, b, 0.075, 0.055, roof_mat, ao_col(0.88), ao_col(1.00, 0.0, 0.02))


# ---------------------------------------------------------------------------
# Sub-assemblies: Exterior switchback stairs & hinged cab shutters
# ---------------------------------------------------------------------------


def add_stair_flight_x(
    bm,
    uv,
    col,
    x_start: float,
    x_end: float,
    z_start: float,
    z_end: float,
    y_min: float,
    y_max: float,
    n_treads: int,
    rail_outer: bool = True,
    rail_inner: bool = True,
) -> None:
    """Exterior timber stair flight running along X from (x_start, z_start) to (x_end, z_end)."""
    c_str_b = ao_col(0.76, 0.06)
    c_str_t = ao_col(0.92, 0.02)
    c_trd_b = ao_col(0.84, 0.04)
    c_trd_t = ao_col(0.98, 0.0)
    c_rail_b = ao_col(0.82, 0.04)
    c_rail_t = ao_col(0.98, 0.0)

    # Twin sloped timber stringers
    for sy in (y_min + 0.045, y_max - 0.045):
        add_oriented_beam(
            bm, uv, col,
            Vector((x_start, sy, z_start - 0.08)),
            Vector((x_end, sy, z_end - 0.08)),
            0.042, 0.105, MAT_WOOD_DARK, c_str_b, c_str_t,
        )

    # Stepped horizontal timber treads
    dx = (x_end - x_start) / n_treads
    dz = (z_end - z_start) / n_treads
    tread_w = abs(dx) * 1.12
    for i in range(n_treads):
        tx = x_start + (i + 0.5) * dx
        tz = z_start + (i + 0.65) * dz
        add_box(
            bm, uv, col,
            tx - tread_w * 0.5, tx + tread_w * 0.5,
            y_min + 0.06, y_max - 0.06,
            tz - 0.045, tz + 0.015,
            MAT_WOOD, c_trd_b, c_trd_t,
        )

    # Handrails (top rail + mid safety rail + vertical newel/stanchion posts)
    rail_h = 0.96
    mid_h = 0.52
    rails_y = []
    if rail_outer:
        rails_y.append(y_min + 0.045)
    if rail_inner:
        rails_y.append(y_max - 0.045)
    for ry in rails_y:
        add_oriented_beam(
            bm, uv, col,
            Vector((x_start, ry, z_start + rail_h)),
            Vector((x_end, ry, z_end + rail_h)),
            0.042, 0.036, MAT_WOOD, c_rail_b, c_rail_t,
        )
        add_oriented_beam(
            bm, uv, col,
            Vector((x_start, ry, z_start + mid_h)),
            Vector((x_end, ry, z_end + mid_h)),
            0.030, 0.028, MAT_WOOD_DARK, c_str_b, c_str_t,
        )
        for frac in (0.0, 0.34, 0.67, 1.0):
            px = x_start + (x_end - x_start) * frac
            pz = z_start + (z_end - z_start) * frac
            add_box(
                bm, uv, col,
                px - 0.042, px + 0.042,
                ry - 0.042, ry + 0.042,
                pz - 0.08, pz + rail_h + 0.04,
                MAT_WOOD, c_rail_b, c_rail_t,
            )


def add_cab_window_shutter(
    bm,
    uv,
    col,
    side: str,
    wall_coord: float,
    u0: float,
    u1: float,
    z_hinge: float,
    z_sill: float,
    shutter_len: float = 0.88,
    angle_deg: float = -18.0,
) -> None:
    """Hinged Firewatch terracotta storm shutter propped open as a sunshade awning
    (angled slightly downward below the roof eave soffit) with twin prop struts to sill."""
    rad = math.radians(angle_deg)
    d_out = shutter_len * math.cos(rad)
    dz = shutter_len * math.sin(rad)
    n_sign = -1.0 if side in ("front", "left") else 1.0

    def pt(u: float, dist: float, z: float) -> Vector:
        if side in ("front", "back"):
            return Vector((u, wall_coord + n_sign * dist, z))
        return Vector((wall_coord + n_sign * dist, u, z))

    u_mid = 0.5 * (u0 + u1)
    half_span = 0.5 * (u1 - u0)
    p_hinge = pt(u_mid, 0.05, z_hinge)
    p_tip = pt(u_mid, 0.05 + d_out, z_hinge + dz)
    # Main solid shutter slab angled out cleanly below roof eave
    add_oriented_beam(
        bm, uv, col, p_hinge, p_tip,
        half_span, 0.032, MAT_SHUTTER,
        ao_col(0.76, 0.06), ao_col(0.98, 0.0, 0.02),
        up_hint=Vector((0.0, 0.0, 1.0)),
    )
    # Crisp olive trim frame along outer edge, mid batten, and side stiles
    add_oriented_beam(
        bm, uv, col,
        pt(u0 + 0.02, 0.05 + d_out, z_hinge + dz),
        pt(u1 - 0.02, 0.05 + d_out, z_hinge + dz),
        0.042, 0.040, MAT_TRIM_OLIVE, ao_col(0.82), ao_col(0.98),
    )
    for su in (u0 + 0.045, u1 - 0.045):
        add_oriented_beam(
            bm, uv, col,
            pt(su, 0.05, z_hinge),
            pt(su, 0.05 + d_out, z_hinge + dz),
            0.038, 0.042, MAT_TRIM_OLIVE, ao_col(0.80), ao_col(0.96),
            up_hint=Vector((0.0, 0.0, 1.0)),
        )
        # Twin angled iron prop struts from window sill up to outer shutter rail
        add_oriented_beam(
            bm, uv, col,
            pt(su, 0.10, z_sill + 0.02),
            pt(su, 0.05 + d_out * 0.86, z_hinge + dz * 0.86 - 0.03),
            0.024, 0.024, MAT_IRON, ao_col(0.78), ao_col(0.94),
        )


# ---------------------------------------------------------------------------
# Main model builder: pp_lookout_tower (Pass 1 Draft / Blockout)
# ---------------------------------------------------------------------------


def build_lookout_tower(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Key elevation planes
    z_pier_top = 0.55
    z_bays = [0.55, 3.30, 6.15, 8.85]
    z_deck_top = 9.02
    z_cab_sill = 10.05
    z_cab_top = 11.42
    z_roof_eave = 11.50
    z_roof_top = 12.82
    z_cupola_top = 13.18
    z_cap_top = 13.42
    z_rod_tip = 13.94

    # Tapered 4-leg centerlines: at Z = 0.55 -> +/-2.16 m; at Z = 8.85 -> +/-1.50 m
    leg_r_bot = 2.16
    leg_r_top = 1.50

    def leg_r_at(z: float) -> float:
        t = (z - z_pier_top) / (z_bays[-1] - z_pier_top)
        return leg_r_bot + (leg_r_top - leg_r_bot) * t

    corners = [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)]

    # -----------------------------------------------------------------------
    # 1) Buried battered desert sandstone piers (Z = -2.20 .. +0.55 m)
    # -----------------------------------------------------------------------
    for sx, sy in corners:
        px = sx * (leg_r_bot + 0.03)
        py = sy * (leg_r_bot + 0.03)
        # Main buried battered pier body (Z = -2.20 .. +0.46)
        add_frustum(
            bm, uv, col,
            px - 0.72, px + 0.72, py - 0.72, py + 0.72, FOOT_Z0,
            px - 0.44, px + 0.44, py - 0.44, py + 0.44, z_pier_top - 0.09,
            MAT_STONE, ao_col(0.68, 0.07), ao_col(0.92, 0.02),
        )
        # Chamfered sandstone pier cap (Z = +0.46 .. +0.56)
        add_frustum(
            bm, uv, col,
            px - 0.49, px + 0.49, py - 0.49, py + 0.49, z_pier_top - 0.09,
            px - 0.39, px + 0.39, py - 0.39, py + 0.39, z_pier_top + 0.01,
            MAT_STONE, ao_col(0.86, 0.03), ao_col(0.99, 0.0, 0.02),
        )
        # Forged-iron pier shoe saddle anchoring leg to sandstone pier
        add_box(
            bm, uv, col,
            sx * leg_r_bot - 0.18, sx * leg_r_bot + 0.18,
            sy * leg_r_bot - 0.18, sy * leg_r_bot + 0.18,
            z_pier_top - 0.02, z_pier_top + 0.24,
            MAT_IRON, ao_col(0.76, 0.05), ao_col(0.94),
        )

    # -----------------------------------------------------------------------
    # 2) Tapered 4-leg timber trestle tower + 3 bays of horizontal girts & X-bracing
    # -----------------------------------------------------------------------
    for sx, sy in corners:
        p0 = Vector((sx * leg_r_bot, sy * leg_r_bot, z_pier_top))
        p1 = Vector((sx * leg_r_top, sy * leg_r_top, z_bays[-1]))
        add_oriented_beam(
            bm, uv, col, p0, p1,
            0.135, 0.135, MAT_WOOD,
            ao_col(0.78, 0.06), ao_col(0.97, 0.0, 0.01),
        )

    # Side definitions: pairs of corner indices + outward face normal
    faces_def = [
        (0, 1, Vector((0.0, -1.0, 0.0))),  # Front (-Y)
        (1, 2, Vector((1.0, 0.0, 0.0))),   # Right (+X)
        (2, 3, Vector((0.0, 1.0, 0.0))),   # Back (+Y)
        (3, 0, Vector((-1.0, 0.0, 0.0))),  # Left (-X)
    ]

    # Horizontal perimeter girt beams at each bay level (skip bottom front girt for clean stair approach)
    for bi, zb in enumerate(z_bays):
        rb = leg_r_at(zb)
        girt_z = zb + (0.28 if bi == 0 else 0.0)
        for fi, (c0, c1, _fn) in enumerate(faces_def):
            if bi == 0 and fi == 0:
                continue  # Leave lower front bay open at ground entry
            sx0, sy0 = corners[c0]
            sx1, sy1 = corners[c1]
            a = Vector((sx0 * rb, sy0 * rb, girt_z))
            b = Vector((sx1 * rb, sy1 * rb, girt_z))
            hw = 0.095 if bi < 3 else 0.125
            hh = 0.110 if bi < 3 else 0.145
            add_oriented_beam(
                bm, uv, col, a, b, hw, hh,
                MAT_WOOD if bi < 3 else MAT_WOOD_DARK,
                ao_col(0.76, 0.06), ao_col(0.95),
            )

    # Multi-bay X-bracing on all 4 sides + forged-iron center gusset plates
    for bi in range(3):
        za = z_bays[bi] + (0.28 if bi == 0 else 0.0)
        zb = z_bays[bi + 1]
        ra = leg_r_at(za)
        rb = leg_r_at(zb)
        for c0, c1, fn in faces_def:
            sx0, sy0 = corners[c0]
            sx1, sy1 = corners[c1]
            p_bl = Vector((sx0 * ra, sy0 * ra, za))
            p_br = Vector((sx1 * ra, sy1 * ra, za))
            p_tr = Vector((sx1 * rb, sy1 * rb, zb))
            p_tl = Vector((sx0 * rb, sy0 * rb, zb))
            # Slight +/-0.025 m face-normal offset prevents coplanar Z-fighting where diagonals cross
            add_oriented_beam(
                bm, uv, col, p_bl + fn * 0.025, p_tr + fn * 0.025,
                0.068, 0.068, MAT_WOOD, ao_col(0.78, 0.05), ao_col(0.94),
            )
            add_oriented_beam(
                bm, uv, col, p_br - fn * 0.025, p_tl - fn * 0.025,
                0.068, 0.068, MAT_WOOD, ao_col(0.76, 0.06), ao_col(0.92),
            )
            # Iron center X-brace gusset collar
            mid = (p_bl + p_br + p_tr + p_tl) * 0.25
            add_box(
                bm, uv, col,
                mid.x - 0.14, mid.x + 0.14,
                mid.y - 0.14, mid.y + 0.14,
                mid.z - 0.14, mid.z + 0.14,
                MAT_IRON, ao_col(0.78, 0.04), ao_col(0.94),
            )

    # Interior cross-beams at Bay 1 and Bay 2 for structural rigidity
    for zb in (z_bays[1], z_bays[2]):
        rb = leg_r_at(zb)
        add_oriented_beam(
            bm, uv, col,
            Vector((-rb, 0.0, zb)), Vector((rb, 0.0, zb)),
            0.08, 0.095, MAT_WOOD_DARK, ao_col(0.74, 0.06), ao_col(0.90),
        )
        add_oriented_beam(
            bm, uv, col,
            Vector((0.0, -rb, zb)), Vector((0.0, rb, zb)),
            0.08, 0.095, MAT_WOOD_DARK, ao_col(0.74, 0.06), ao_col(0.90),
        )

    # -----------------------------------------------------------------------
    # 3) Exterior 3-Flight Switchback Timber Stairs with Handrails (faces -Y!)
    # -----------------------------------------------------------------------
    # Grounded sandstone entry plinth & steps cleanly separated between the two front piers!
    add_frustum(
        bm, uv, col,
        -1.66, -0.96, -2.96, -2.14, FOOT_Z0,
        -1.58, -1.04, -2.86, -2.18, 0.36,
        MAT_STONE, ao_col(0.68, 0.07), ao_col(0.95),
    )
    # Front -Y welcoming sandstone entry step leading onto the entry platform
    add_frustum(
        bm, uv, col,
        -1.64, -0.98, -3.14, -2.82, FOOT_Z0,
        -1.56, -1.06, -3.06, -2.84, 0.19,
        MAT_STONE, ao_col(0.68, 0.07), ao_col(0.95),
    )
    # Timber entry landing deck at Z = 0.36..0.44
    add_box(bm, uv, col, -1.58, -1.04, -2.86, -2.18, 0.36, 0.44, MAT_WOOD, ao_col(0.84), ao_col(0.98))
    # Short entry railing on the -X edge of entry platform
    add_box(bm, uv, col, -1.56, -1.48, -2.84, -2.76, 0.40, 1.38, MAT_WOOD, ao_col(0.82), ao_col(0.96))
    add_box(bm, uv, col, -1.56, -1.48, -2.26, -2.18, 0.40, 1.38, MAT_WOOD, ao_col(0.82), ao_col(0.96))
    add_box(bm, uv, col, -1.56, -1.48, -2.84, -2.18, 1.32, 1.39, MAT_WOOD, ao_col(0.86), ao_col(0.98))

    # Flight 1: Left-to-Right along front -Y face (Z = 0.42 -> 3.30 m)
    add_stair_flight_x(
        bm, uv, col,
        x_start=-1.08, x_end=1.50,
        z_start=0.42, z_end=3.30,
        y_min=-2.86, y_max=-2.18,
        n_treads=9, rail_outer=True, rail_inner=True,
    )

    # Landing 1 (Right-Front cantilevered platform at Z = 3.30 m)
    l1_x0, l1_x1 = 1.46, 2.34
    l1_y0, l1_y1 = -2.88, -1.96
    add_box(bm, uv, col, l1_x0, l1_x1, l1_y0, l1_y1, 3.16, 3.32, MAT_WOOD, ao_col(0.80, 0.05), ao_col(0.98))
    # Diagonal knee-braces supporting Landing 1 back to Front-Right leg
    r_l1 = leg_r_at(2.30)
    add_oriented_beam(
        bm, uv, col,
        Vector((r_l1, -r_l1, 2.25)), Vector((l1_x1 - 0.12, l1_y0 + 0.12, 3.18)),
        0.065, 0.075, MAT_WOOD_DARK, ao_col(0.74, 0.06), ao_col(0.90),
    )
    add_oriented_beam(
        bm, uv, col,
        Vector((r_l1 - 0.35, -r_l1, 2.35)), Vector((l1_x0 + 0.15, l1_y0 + 0.12, 3.18)),
        0.065, 0.075, MAT_WOOD_DARK, ao_col(0.74, 0.06), ao_col(0.90),
    )
    # Landing 1 outer railings (front -Y and right +X edges)
    for px, py in [(l1_x0 + 0.05, l1_y0 + 0.05), (l1_x1 - 0.05, l1_y0 + 0.05), (l1_x1 - 0.05, l1_y1 - 0.05)]:
        add_box(bm, uv, col, px - 0.045, px + 0.045, py - 0.045, py + 0.045, 3.24, 4.30, MAT_WOOD, ao_col(0.82), ao_col(0.96))
    for rz in (3.82, 4.26):
        add_box(bm, uv, col, l1_x0 + 0.02, l1_x1 - 0.02, l1_y0 + 0.02, l1_y0 + 0.09, rz - 0.032, rz + 0.032, MAT_WOOD, ao_col(0.84), ao_col(0.98))
        add_box(bm, uv, col, l1_x1 - 0.09, l1_x1 - 0.02, l1_y0 + 0.02, l1_y1 - 0.02, rz - 0.032, rz + 0.032, MAT_WOOD, ao_col(0.84), ao_col(0.98))

    # Flight 2: Right-to-Left switchback along front -Y face (Z = 3.30 -> 6.15 m)
    add_stair_flight_x(
        bm, uv, col,
        x_start=1.48, x_end=-1.48,
        z_start=3.30, z_end=6.15,
        y_min=-2.78, y_max=-2.08,
        n_treads=9, rail_outer=True, rail_inner=True,
    )

    # Landing 2 (Left-Front cantilevered platform at Z = 6.15 m)
    l2_x0, l2_x1 = -2.34, -1.46
    l2_y0, l2_y1 = -2.82, -1.80
    add_box(bm, uv, col, l2_x0, l2_x1, l2_y0, l2_y1, 6.00, 6.16, MAT_WOOD, ao_col(0.80, 0.05), ao_col(0.98))
    r_l2 = leg_r_at(5.15)
    add_oriented_beam(
        bm, uv, col,
        Vector((-r_l2, -r_l2, 5.10)), Vector((l2_x0 + 0.12, l2_y0 + 0.12, 6.02)),
        0.065, 0.075, MAT_WOOD_DARK, ao_col(0.74, 0.06), ao_col(0.90),
    )
    add_oriented_beam(
        bm, uv, col,
        Vector((-r_l2 + 0.35, -r_l2, 5.20)), Vector((l2_x1 - 0.15, l2_y0 + 0.12, 6.02)),
        0.065, 0.075, MAT_WOOD_DARK, ao_col(0.74, 0.06), ao_col(0.90),
    )
    # Landing 2 outer railings (front -Y and left -X edges)
    for px, py in [(l2_x0 + 0.05, l2_y1 - 0.05), (l2_x0 + 0.05, l2_y0 + 0.05), (l2_x1 - 0.05, l2_y0 + 0.05)]:
        add_box(bm, uv, col, px - 0.045, px + 0.045, py - 0.045, py + 0.045, 6.08, 7.14, MAT_WOOD, ao_col(0.82), ao_col(0.96))
    for rz in (6.66, 7.10):
        add_box(bm, uv, col, l2_x0 + 0.02, l2_x1 - 0.02, l2_y0 + 0.02, l2_y0 + 0.09, rz - 0.032, rz + 0.032, MAT_WOOD, ao_col(0.84), ao_col(0.98))
        add_box(bm, uv, col, l2_x0 + 0.02, l2_x0 + 0.09, l2_y0 + 0.02, l2_y1 - 0.02, rz - 0.032, rz + 0.032, MAT_WOOD, ao_col(0.84), ao_col(0.98))

    # Flight 3: Left-to-Right switchback up onto Front Catwalk Deck (Z = 6.15 -> 9.00 m)
    add_stair_flight_x(
        bm, uv, col,
        x_start=-1.48, x_end=1.35,
        z_start=6.15, z_end=9.00,
        y_min=-2.82, y_max=-2.10,
        n_treads=9, rail_outer=True, rail_inner=True,
    )

    # -----------------------------------------------------------------------
    # 4) Cantilevered Wraparound Observation Catwalk Deck (Z = 9.00 m) & Balustrade
    # -----------------------------------------------------------------------
    deck_r = 2.96
    cab_r = 2.00

    # Iconic flared diagonal knee-braces under all 4 corners of the cantilevered deck (8 braces)
    z_brace_bot = 7.30
    r_brace = leg_r_at(z_brace_bot)
    for sx, sy in corners:
        leg_p = Vector((sx * r_brace, sy * r_brace, z_brace_bot))
        # Brace out along X and along Y to deck rim joists
        add_oriented_beam(
            bm, uv, col, leg_p, Vector((sx * (deck_r - 0.16), sy * leg_r_top, 8.76)),
            0.082, 0.092, MAT_WOOD_DARK, ao_col(0.72, 0.07), ao_col(0.90),
        )
        add_oriented_beam(
            bm, uv, col, leg_p, Vector((sx * leg_r_top, sy * (deck_r - 0.16), 8.76)),
            0.082, 0.092, MAT_WOOD_DARK, ao_col(0.72, 0.07), ao_col(0.90),
        )

    # Heavy cantilevered deck support joists under the wraparound platform (Z = 8.66 .. 8.88)
    for jy in (-2.78, -1.52, 0.0, 1.52, 2.78):
        if abs(jy + 2.78) < 0.05:
            # Break outer front rim joist neatly around Flight 3 stair arrival? Keep rim joist at -2.90!
            add_box(bm, uv, col, -deck_r, deck_r, -deck_r, -deck_r + 0.14, 8.66, 8.88, MAT_WOOD_DARK, ao_col(0.74, 0.06), ao_col(0.92))
        else:
            add_box(bm, uv, col, -deck_r, deck_r, jy - 0.08, jy + 0.08, 8.66, 8.88, MAT_WOOD_DARK, ao_col(0.74, 0.06), ao_col(0.92))
    for jx in (-2.88, -1.52, 1.52, 2.88):
        add_box(bm, uv, col, jx - 0.08, jx + 0.08, -deck_r + 0.12, deck_r, 8.66, 8.88, MAT_WOOD_DARK, ao_col(0.74, 0.06), ao_col(0.92))

    # Wraparound timber plank deck (Z = 8.88 .. 9.02 m) with clean stair-head opening on front -Y!
    # Core floor under cab
    add_box(bm, uv, col, -cab_r, cab_r, -cab_r, cab_r, 8.88, z_deck_top, MAT_WOOD, ao_col(0.84), ao_col(0.96))
    # Back (+Y), Left (-X), Right (+X) catwalk strips
    add_box(bm, uv, col, -deck_r, deck_r, cab_r, deck_r, 8.88, z_deck_top, MAT_WOOD, ao_col(0.84, 0.04), ao_col(0.98))
    add_box(bm, uv, col, -deck_r, -cab_r, -deck_r, cab_r, 8.88, z_deck_top, MAT_WOOD, ao_col(0.84, 0.04), ao_col(0.98))
    add_box(bm, uv, col, cab_r, deck_r, -deck_r, cab_r, 8.88, z_deck_top, MAT_WOOD, ao_col(0.84, 0.04), ao_col(0.98))
    # Front (-Y) catwalk: left piece (-2.00 .. -0.35) + right landing piece (+1.35 .. +2.00),
    # leaving a clean open stairwell between X = -0.35 and X = +1.35 for Flight 3!
    add_box(bm, uv, col, -cab_r, -0.35, -deck_r, -cab_r, 8.88, z_deck_top, MAT_WOOD, ao_col(0.84, 0.04), ao_col(0.98))
    add_box(bm, uv, col, 1.35, cab_r, -deck_r, -cab_r, 8.88, z_deck_top, MAT_WOOD, ao_col(0.84, 0.04), ao_col(0.98))

    # Perimeter Safety Balustrade around the entire catwalk (Z = 9.02 .. 10.12 m)
    bal_r = deck_r - 0.08
    z_rail_top = 10.10
    z_rail_mid = 9.56
    z_toe = 9.14

    # Corner & intermediate balustrade posts (5 per side = 16 unique perimeter posts)
    post_coords: list[tuple[float, float]] = []
    for i in range(5):
        t = -bal_r + (2.0 * bal_r) * (i / 4.0)
        post_coords.append((t, -bal_r))
        post_coords.append((t, bal_r))
    for i in range(1, 4):
        t = -bal_r + (2.0 * bal_r) * (i / 4.0)
        post_coords.append((-bal_r, t))
        post_coords.append((bal_r, t))

    for px, py in post_coords:
        add_box(
            bm, uv, col,
            px - 0.055, px + 0.055, py - 0.055, py + 0.055,
            8.84, z_rail_top + 0.04,
            MAT_WOOD, ao_col(0.82, 0.04), ao_col(0.98),
        )

    # Top cap rail, mid rail, and lower safety toe-rail around all 4 sides
    for ry in (-bal_r, bal_r):
        add_box(bm, uv, col, -bal_r - 0.07, bal_r + 0.07, ry - 0.065, ry + 0.065, z_rail_top - 0.04, z_rail_top + 0.04, MAT_WOOD, ao_col(0.86), ao_col(1.00))
        add_box(bm, uv, col, -bal_r, bal_r, ry - 0.036, ry + 0.036, z_rail_mid - 0.036, z_rail_mid + 0.036, MAT_WOOD_DARK, ao_col(0.80), ao_col(0.94))
        add_box(bm, uv, col, -bal_r, bal_r, ry - 0.032, ry + 0.032, z_toe - 0.032, z_toe + 0.032, MAT_WOOD_DARK, ao_col(0.78), ao_col(0.92))
    for rx in (-bal_r, bal_r):
        add_box(bm, uv, col, rx - 0.065, rx + 0.065, -bal_r - 0.07, bal_r + 0.07, z_rail_top - 0.04, z_rail_top + 0.04, MAT_WOOD, ao_col(0.86), ao_col(1.00))
        add_box(bm, uv, col, rx - 0.036, rx + 0.036, -bal_r, bal_r, z_rail_mid - 0.036, z_rail_mid + 0.036, MAT_WOOD_DARK, ao_col(0.80), ao_col(0.94))
        add_box(bm, uv, col, rx - 0.032, rx + 0.032, -bal_r, bal_r, z_toe - 0.032, z_toe + 0.032, MAT_WOOD_DARK, ao_col(0.78), ao_col(0.92))

    # Diagonal X-picket accents in each balustrade bay (4 bays x 4 sides = crisp Firewatch catwalk lattice!)
    bay_edges = [-bal_r + (2.0 * bal_r) * (i / 4.0) for i in range(5)]
    for i in range(4):
        u0, u1 = bay_edges[i] + 0.06, bay_edges[i + 1] - 0.06
        for ry in (-bal_r, bal_r):
            add_oriented_beam(bm, uv, col, Vector((u0, ry, z_toe)), Vector((u1, ry, z_rail_top - 0.04)), 0.024, 0.024, MAT_WOOD, ao_col(0.80), ao_col(0.95))
            add_oriented_beam(bm, uv, col, Vector((u1, ry, z_toe)), Vector((u0, ry, z_rail_top - 0.04)), 0.024, 0.024, MAT_WOOD, ao_col(0.80), ao_col(0.95))
        for rx in (-bal_r, bal_r):
            add_oriented_beam(bm, uv, col, Vector((rx, u0, z_toe)), Vector((rx, u1, z_rail_top - 0.04)), 0.024, 0.024, MAT_WOOD, ao_col(0.80), ao_col(0.95))
            add_oriented_beam(bm, uv, col, Vector((rx, u1, z_toe)), Vector((rx, u0, z_rail_top - 0.04)), 0.024, 0.024, MAT_WOOD, ao_col(0.80), ao_col(0.95))

    # Short safety guardrail at the -X edge of the stairwell opening (X = -0.38)
    add_box(bm, uv, col, -0.43, -0.34, -bal_r, -cab_r + 0.02, z_rail_top - 0.04, z_rail_top + 0.04, MAT_WOOD, ao_col(0.86), ao_col(0.98))
    add_box(bm, uv, col, -0.42, -0.35, -bal_r, -cab_r + 0.02, z_rail_mid - 0.03, z_rail_mid + 0.03, MAT_WOOD_DARK, ao_col(0.80), ao_col(0.94))
    add_box(bm, uv, col, -0.43, -0.34, -cab_r - 0.06, -cab_r + 0.02, 8.96, z_rail_top + 0.04, MAT_WOOD, ao_col(0.82), ao_col(0.96))

    # -----------------------------------------------------------------------
    # 5) Classic 360-Degree Windowed Square Fire-Lookout Cab (4.0 x 4.0 m)
    # -----------------------------------------------------------------------
    # Lower clapboard wood siding body (Z = 9.02 .. 10.05 m)
    add_box(
        bm, uv, col,
        -cab_r, cab_r, -cab_r, cab_r,
        z_deck_top, z_cab_sill,
        MAT_SIDING, ao_col(0.82, 0.05), ao_col(0.96),
    )
    # Inner dark shaded cab core behind recessed 360-degree glass (Z = 10.05 .. 11.46 m)
    add_box(
        bm, uv, col,
        -cab_r + 0.14, cab_r - 0.14, -cab_r + 0.14, cab_r - 0.14,
        z_cab_sill, z_cab_top,
        MAT_WOOD_DARK, ao_col(0.76, 0.06), ao_col(0.88),
    )
    # Continuous proud matte olive window sill ledge & upper header frieze around all 4 sides
    add_box(
        bm, uv, col,
        -cab_r - 0.09, cab_r + 0.09, -cab_r - 0.09, cab_r + 0.09,
        z_cab_sill - 0.07, z_cab_sill + 0.05,
        MAT_TRIM_OLIVE, ao_col(0.80, 0.04), ao_col(0.98),
    )
    add_box(
        bm, uv, col,
        -cab_r - 0.07, cab_r + 0.07, -cab_r - 0.07, cab_r + 0.07,
        z_cab_top - 0.12, z_cab_top + 0.08,
        MAT_TRIM_OLIVE, ao_col(0.78, 0.06), ao_col(0.94),
    )

    # 4 chunky matte olive corner structural posts (Z = 9.00 .. 11.54 m)
    for sx, sy in corners:
        cx = sx * (cab_r - 0.03)
        cy = sy * (cab_r - 0.03)
        add_box(
            bm, uv, col,
            cx - 0.14, cx + 0.14, cy - 0.14, cy + 0.14,
            z_deck_top, z_cab_top + 0.08,
            MAT_TRIM_OLIVE, ao_col(0.80, 0.05), ao_col(0.96),
        )

    # 360-degree deep-mullioned sky-reflecting windows on all 4 sides
    # Front (-Y) has 2 wide window bays on left/center + recessed glazed entry door on right (X = +0.72..+1.72)!
    # Back (+Y), Left (-X), Right (+X) each have 3 panoramic mullioned window bays!
    w_z0 = z_cab_sill + 0.05
    w_z1 = z_cab_top - 0.12
    w_zm = w_z0 + (w_z1 - w_z0) * 0.68  # upper transom rail height

    # Helper for one window pane + frame + horizontal transom + center muntin
    def add_window_bay(side: str, u0: float, u1: float) -> None:
        um = 0.5 * (u0 + u1)
        if side == "front":
            y_g0, y_g1 = -cab_r + 0.04, -cab_r + 0.12
            y_m0, y_m1 = -cab_r - 0.02, -cab_r + 0.08
            add_box(bm, uv, col, u0 + 0.04, u1 - 0.04, y_g0, y_g1, w_z0, w_z1, MAT_GLASS, ao_col(0.90), ao_col(1.00), glass_uv=True)
            add_box(bm, uv, col, u0 - 0.04, u0 + 0.05, y_m0, y_m1, w_z0, w_z1, MAT_TRIM_OLIVE, ao_col(0.82), ao_col(0.96))
            add_box(bm, uv, col, u1 - 0.05, u1 + 0.04, y_m0, y_m1, w_z0, w_z1, MAT_TRIM_OLIVE, ao_col(0.82), ao_col(0.96))
            add_box(bm, uv, col, um - 0.024, um + 0.024, y_m0 + 0.02, y_m1, w_z0, w_z1, MAT_TRIM_OLIVE, ao_col(0.84), ao_col(0.96))
            add_box(bm, uv, col, u0 + 0.03, u1 - 0.03, y_m0 + 0.02, y_m1, w_zm - 0.028, w_zm + 0.028, MAT_TRIM_OLIVE, ao_col(0.84), ao_col(0.96))
        elif side == "back":
            y_g0, y_g1 = cab_r - 0.12, cab_r - 0.04
            y_m0, y_m1 = cab_r - 0.08, cab_r + 0.02
            add_box(bm, uv, col, u0 + 0.04, u1 - 0.04, y_g0, y_g1, w_z0, w_z1, MAT_GLASS, ao_col(0.90), ao_col(1.00), glass_uv=True)
            add_box(bm, uv, col, u0 - 0.04, u0 + 0.05, y_m0, y_m1, w_z0, w_z1, MAT_TRIM_OLIVE, ao_col(0.82), ao_col(0.96))
            add_box(bm, uv, col, u1 - 0.05, u1 + 0.04, y_m0, y_m1, w_z0, w_z1, MAT_TRIM_OLIVE, ao_col(0.82), ao_col(0.96))
            add_box(bm, uv, col, um - 0.024, um + 0.024, y_m0, y_m1 - 0.02, w_z0, w_z1, MAT_TRIM_OLIVE, ao_col(0.84), ao_col(0.96))
            add_box(bm, uv, col, u0 + 0.03, u1 - 0.03, y_m0, y_m1 - 0.02, w_zm - 0.028, w_zm + 0.028, MAT_TRIM_OLIVE, ao_col(0.84), ao_col(0.96))
        elif side == "left":
            x_g0, x_g1 = -cab_r + 0.04, -cab_r + 0.12
            x_m0, x_m1 = -cab_r - 0.02, -cab_r + 0.08
            add_box(bm, uv, col, x_g0, x_g1, u0 + 0.04, u1 - 0.04, w_z0, w_z1, MAT_GLASS, ao_col(0.90), ao_col(1.00), glass_uv=True)
            add_box(bm, uv, col, x_m0, x_m1, u0 - 0.04, u0 + 0.05, w_z0, w_z1, MAT_TRIM_OLIVE, ao_col(0.82), ao_col(0.96))
            add_box(bm, uv, col, x_m0, x_m1, u1 - 0.05, u1 + 0.04, w_z0, w_z1, MAT_TRIM_OLIVE, ao_col(0.82), ao_col(0.96))
            add_box(bm, uv, col, x_m0 + 0.02, x_m1, um - 0.024, um + 0.024, w_z0, w_z1, MAT_TRIM_OLIVE, ao_col(0.84), ao_col(0.96))
            add_box(bm, uv, col, x_m0 + 0.02, x_m1, u0 + 0.03, u1 - 0.03, w_zm - 0.028, w_zm + 0.028, MAT_TRIM_OLIVE, ao_col(0.84), ao_col(0.96))
        elif side == "right":
            x_g0, x_g1 = cab_r - 0.12, cab_r - 0.04
            x_m0, x_m1 = cab_r - 0.08, cab_r + 0.02
            add_box(bm, uv, col, x_g0, x_g1, u0 + 0.04, u1 - 0.04, w_z0, w_z1, MAT_GLASS, ao_col(0.90), ao_col(1.00), glass_uv=True)
            add_box(bm, uv, col, x_m0, x_m1, u0 - 0.04, u0 + 0.05, w_z0, w_z1, MAT_TRIM_OLIVE, ao_col(0.82), ao_col(0.96))
            add_box(bm, uv, col, x_m0, x_m1, u1 - 0.05, u1 + 0.04, w_z0, w_z1, MAT_TRIM_OLIVE, ao_col(0.82), ao_col(0.96))
            add_box(bm, uv, col, x_m0, x_m1 - 0.02, um - 0.024, um + 0.024, w_z0, w_z1, MAT_TRIM_OLIVE, ao_col(0.84), ao_col(0.96))
            add_box(bm, uv, col, x_m0, x_m1 - 0.02, u0 + 0.03, u1 - 0.03, w_zm - 0.028, w_zm + 0.028, MAT_TRIM_OLIVE, ao_col(0.84), ao_col(0.96))

    # Front (-Y): 2 window bays (-1.82..-0.62, -0.62..+0.58) + glazed entry door (+0.68..+1.72)
    add_window_bay("front", -1.82, -0.62)
    add_window_bay("front", -0.62, 0.58)

    # Recessed Lookout Cab Entry Door on Front (-Y), right side beside the stair landing!
    dr_x0, dr_x1 = 0.68, 1.72
    add_box(bm, uv, col, dr_x0, dr_x1, -cab_r - 0.04, -cab_r + 0.06, z_deck_top + 0.02, w_z1, MAT_SHUTTER, ao_col(0.80, 0.04), ao_col(0.96))
    # Upper glazed window in the door
    add_box(bm, uv, col, dr_x0 + 0.16, dr_x1 - 0.16, -cab_r - 0.055, -cab_r - 0.01, z_cab_sill + 0.08, w_z1 - 0.16, MAT_GLASS, ao_col(0.90), ao_col(1.00), glass_uv=True)
    # Olive door casing & threshold
    add_box(bm, uv, col, dr_x0 - 0.07, dr_x0 + 0.06, -cab_r - 0.09, -cab_r + 0.06, z_deck_top, w_z1 + 0.04, MAT_TRIM_OLIVE, ao_col(0.80), ao_col(0.96))
    add_box(bm, uv, col, dr_x1 - 0.06, dr_x1 + 0.07, -cab_r - 0.09, -cab_r + 0.06, z_deck_top, w_z1 + 0.04, MAT_TRIM_OLIVE, ao_col(0.80), ao_col(0.96))
    add_box(bm, uv, col, dr_x0 - 0.08, dr_x1 + 0.08, -cab_r - 0.12, -cab_r + 0.02, z_deck_top, z_deck_top + 0.07, MAT_WOOD_DARK, ao_col(0.78), ao_col(0.92))
    # Warm brass door handle
    add_box(bm, uv, col, dr_x0 + 0.10, dr_x0 + 0.17, -cab_r - 0.11, -cab_r - 0.03, 9.88, 10.08, MAT_BRASS, ao_col(0.90), ao_col(1.00))

    # Back (+Y), Left (-X), Right (+X): 3 full panoramic window bays per side
    bays_3 = [(-1.82, -0.60), (-0.60, 0.60), (0.60, 1.82)]
    for side in ("back", "left", "right"):
        for u0, u1 in bays_3:
            add_window_bay(side, u0, u1)

    # Hinged terracotta sunshade shutters propped open cleanly BELOW the roof eave soffit!
    # Front: 1 wide propped-open sunshade shutter over the 2 window bays (leaving door clear)
    add_cab_window_shutter(bm, uv, col, "front", -cab_r, -1.78, 0.54, z_cab_top - 0.14, z_cab_sill, shutter_len=0.88, angle_deg=-18.0)
    # Back, Left, Right: twin wide propped-open sunshade shutters on each side!
    for side, wcoord in [("back", cab_r), ("left", -cab_r), ("right", cab_r)]:
        add_cab_window_shutter(bm, uv, col, side, wcoord, -1.78, -0.08, z_cab_top - 0.14, z_cab_sill, shutter_len=0.88, angle_deg=-18.0)
        add_cab_window_shutter(bm, uv, col, side, wcoord, 0.08, 1.78, z_cab_top - 0.14, z_cab_sill, shutter_len=0.88, angle_deg=-18.0)

    # -----------------------------------------------------------------------
    # 6) Wide Overhanging Pyramidal Hipped Roof + Louvered Cupola & Lightning Rod
    # -----------------------------------------------------------------------
    roof_outer_r = 3.06  # wide +1.06 m overhanging desert sunshade eaves!
    roof_top_r = 0.52
    add_pyramidal_roof_shell(
        bm, uv, col,
        outer_r=roof_outer_r, top_r=roof_top_r,
        z_eave=z_roof_eave, z_top=z_roof_top,
        thick=0.18,
        roof_mat=MAT_ROOF, soffit_mat=MAT_WOOD_DARK, fascia_mat=MAT_TRIM_OLIVE,
    )

    # Exposed eave rafter tails under all 4 overhanging eaves (5 per side = 20 rafters)
    rafter_coords = [-2.20, -1.10, 0.0, 1.10, 2.20]
    for rc in rafter_coords:
        # Front (-Y) & Back (+Y)
        add_oriented_beam(
            bm, uv, col,
            Vector((rc, -cab_r + 0.05, z_roof_eave + 0.36)),
            Vector((rc, -roof_outer_r + 0.06, z_roof_eave - 0.20)),
            0.048, 0.068, MAT_WOOD_DARK, ao_col(0.74, 0.06), ao_col(0.90),
        )
        add_oriented_beam(
            bm, uv, col,
            Vector((rc, cab_r - 0.05, z_roof_eave + 0.36)),
            Vector((rc, roof_outer_r - 0.06, z_roof_eave - 0.20)),
            0.048, 0.068, MAT_WOOD_DARK, ao_col(0.74, 0.06), ao_col(0.90),
        )
        # Left (-X) & Right (+X)
        add_oriented_beam(
            bm, uv, col,
            Vector((-cab_r + 0.05, rc, z_roof_eave + 0.36)),
            Vector((-roof_outer_r + 0.06, rc, z_roof_eave - 0.20)),
            0.048, 0.068, MAT_WOOD_DARK, ao_col(0.74, 0.06), ao_col(0.90),
        )
        add_oriented_beam(
            bm, uv, col,
            Vector((cab_r - 0.05, rc, z_roof_eave + 0.36)),
            Vector((roof_outer_r - 0.06, rc, z_roof_eave - 0.20)),
            0.048, 0.068, MAT_WOOD_DARK, ao_col(0.74, 0.06), ao_col(0.90),
        )

    # Square Louvered Ventilation Cupola at roof apex (Z = 12.92 .. 13.42 m)
    cup_r = 0.46
    add_box(bm, uv, col, -cup_r - 0.06, cup_r + 0.06, -cup_r - 0.06, cup_r + 0.06, z_roof_top - 0.12, z_roof_top + 0.06, MAT_TRIM_OLIVE, ao_col(0.82), ao_col(0.96))
    # Dark recessed louver core
    add_box(bm, uv, col, -cup_r + 0.04, cup_r - 0.04, -cup_r + 0.04, cup_r - 0.04, z_roof_top + 0.04, z_cupola_top, MAT_IRON, ao_col(0.76, 0.05), ao_col(0.90))
    # 4 olive cupola corner posts + horizontal louver slats
    for sx, sy in corners:
        add_box(
            bm, uv, col,
            sx * (cup_r - 0.04) - 0.055, sx * (cup_r - 0.04) + 0.055,
            sy * (cup_r - 0.04) - 0.055, sy * (cup_r - 0.04) + 0.055,
            z_roof_top + 0.04, z_cupola_top + 0.02,
            MAT_TRIM_OLIVE, ao_col(0.82), ao_col(0.98),
        )
    for lz in (z_roof_top + 0.16, z_roof_top + 0.28):
        add_box(bm, uv, col, -cup_r - 0.01, cup_r + 0.01, -cup_r - 0.01, cup_r + 0.01, lz - 0.022, lz + 0.022, MAT_WOOD, ao_col(0.84), ao_col(0.98))

    # Mini pyramidal cupola roof cap (Z = 13.40 .. 13.70 m)
    add_pyramidal_roof_shell(
        bm, uv, col,
        outer_r=0.72, top_r=0.10,
        z_eave=z_cupola_top, z_top=z_cap_top,
        thick=0.07,
        roof_mat=MAT_ROOF, soffit_mat=MAT_WOOD_DARK, fascia_mat=MAT_TRIM_OLIVE,
    )

    # Tapered forged-iron lightning rod + warm brass sphere finial + wind vane cross-arm (top Z = 13.94 m)
    add_cylinder_z(
        bm, uv, col, 0.0, 0.0,
        z_cap_top - 0.02, z_rod_tip, 0.048, 0.018, 6,
        MAT_IRON, ao_col(0.80), ao_col(0.96),
    )
    add_ellipsoid(
        bm, uv, col, Vector((0.0, 0.0, z_cap_top + 0.14)),
        0.090, 0.090, 0.090, 6, 3, MAT_BRASS, ao_col(0.88), ao_col(1.00),
    )
    # Cross-arm anemometer / wind-vane bar reading cleanly against the desert sky
    add_oriented_beam(
        bm, uv, col,
        Vector((-0.42, 0.0, z_cap_top + 0.30)),
        Vector((0.42, 0.0, z_cap_top + 0.30)),
        0.018, 0.018, MAT_IRON, ao_col(0.80), ao_col(0.95),
    )
    for ax in (-0.42, 0.42):
        add_ellipsoid(
            bm, uv, col, Vector((ax, 0.0, z_cap_top + 0.30)),
            0.052, 0.052, 0.052, 6, 3, MAT_BRASS, ao_col(0.88), ao_col(1.00),
        )

    # NEVER call global bmesh.ops.recalc_face_normals(bm, faces=bm.faces)!
    # Every shell is closed manifold and wound strictly outward by add_face.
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
        "stone": "lookout_tower_stone.png",
        "wood": "lookout_tower_wood.png",
        "siding": "lookout_tower_siding.png",
        "roof": "lookout_tower_roof.png",
        "glass": "lookout_tower_glass.png",
    }
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        chosen = "lookout_tower_stone.png"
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
            _tkey, thex = def_by_name[mname]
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
        assert u.startswith("../textures/lookout_tower_"), f"unexpected image URI: {u}"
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

    # Verify every connected closed shell via signed volume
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
        "closed_shells": closed_shells,
        "inverted_shells": inverted_shells,
        "min_color0_lin": min_c0,
        "materials": len(doc.get("materials", [])),
        "textures": sorted(set(uris)),
    }


# ---------------------------------------------------------------------------
# Fast 3-quarter Cycles draft preview (800x600, from -Y looking +Y)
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
    """Fast 800x600 3-quarter Cycles draft render from -Y looking +Y."""
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_draft.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)

    obj.hide_render = False
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)

    created = []
    # Translucent desert sand datum plane at Z = 0.0 so buried -2.20 m piers are visible!
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (16.0, 16.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("DesertDatum", hex_lin_rgba(0xC99B6E), alpha=0.50))
    created.append(gplane)

    # Crisp Z = 0 datum line on front edge
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -5.0, 0.0))
    dline = bpy.context.active_object
    dline.scale = (9.0, 0.06, 0.06)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.95, 0.96, 0.98, 1.0), alpha=0.95))
    created.append(dline)

    bpy.context.view_layer.update()

    scene = bpy.context.scene
    scene.render.resolution_x = 800
    scene.render.resolution_y = 600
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
        bg.inputs[0].default_value = hex_lin_rgba(0x8EB0CC)
        bg.inputs[1].default_value = 0.85

    # Warm desert afternoon sun on camera side
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.95, 0.86)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-30))

    # Cool sky fill light from opposite camera side
    bpy.ops.object.light_add(type="AREA", location=(12.0, -16.0, 11.0))
    fill = bpy.context.active_object
    fill.data.energy = 900.0
    fill.data.size = 16.0
    fill.data.color = (0.82, 0.90, 1.0)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(32))

    # 3-quarter camera from -Y looking +Y framing buried piers (-2.2 m) through lightning rod (+13.94 m)
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 35.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 150.0
    _aim_camera(cam, Vector((-15.5, -24.5, 9.5)), Vector((0.0, 0.0, 5.7)))
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 24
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
    tex_paths = generate_textures()
    mats = make_materials(tex_paths)
    obj = build_lookout_tower(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_draft_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_lookout_tower Pass 1 (Draft / Blockout) Summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Preview:         {preview_path}")
    print(f"Textures:        {', '.join(stats['textures'])}")
    print(f"Facing:          Blender -Y -> glTF +Z (entrance stair faces -Y / glTF +Z)")
    print(f"AABB min:        X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m (glTF Y-up)")
    print(f"AABB max:        X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m (glTF Y-up)")
    print(f"Size:            W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried depth:    glTF Y = {mn[1]:.3f} m (target -2.200 m)")
    print(f"Triangles:       {stats['tris']} (target 2,800-5,200)")
    print(f"Closed shells:   {stats['closed_shells']} (inverted={stats['inverted_shells']})")
    print(f"Materials:       {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"Min COLOR_0 lin: {stats['min_color0_lin']:.4f} (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
