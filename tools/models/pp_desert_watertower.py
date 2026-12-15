# SPDX-License-Identifier: CC0-1.0
"""Pass 1 (Draft / Blockout) for `pp_desert_watertower` (Western Timber Railway / Mining Water Tower).

Authors the Redrock Caldera Western Timber Water Tower in Blender 5.3 matching the
Stylized Graphic Travel-Poster desert aesthetic (`docs/art-direction.md`) and
Blender-to-Godot contract (`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Front water spout + counterweight assembly faces Blender `-Y` (glTF `+Z`).
- Base footprint: ~5.6 x 5.6 m across battered sandstone foundation piers.
- Overall height: ~12.5 m above Z = 0.0 (finial tip at Z = 12.50 m).
- Buried sandstone foundation piers + central frost-box extend to Z = -1.80 m
  with closed bottom caps (`origin_at_base: false`, `lift_m: 0.0`).
- Five 512x512 seamless procedural textures (`desert_watertower_*.png`) in
  `godot/assets/penguin-pass/textures/` with sRGB luminance strictly in 0.18..0.88.
- Smooth shading (`face.smooth = True`) with selective sharp creases (`EDGE_SPLIT`
  at 46 deg), linear `COLOR_0 >= 0.27`, opaque matte PBR (`roughness = 0.96`,
  `metallic = 0.0`, `specularFactor = 0.0`, `doubleSided = false`).
- Per-shell outward winding verified via signed volume (`0` inverted closed shells);
  never calls global `bmesh.ops.recalc_face_normals`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_desert_watertower.py"
"""

from __future__ import annotations

from collections import defaultdict
import json
import math
import os
import struct
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_desert_watertower"
FOOT_Z0 = -1.80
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
        clamp01(v - cool * 0.015 + warm * 0.010),
        clamp01(v + cool * 0.032 - warm * 0.020),
        1.0,
    )


# ---------------------------------------------------------------------------
# Vectorized seamless 512x512 procedural textures (desert_watertower_*.png)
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


def _h_blk(c_arr: np.ndarray, r_arr: np.ndarray, s: float) -> np.ndarray:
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
    """Generate five 512x512 seamless matte desert travel-poster textures."""
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float64)
    u, v = np.meshgrid(lin, lin)

    # 1) desert_watertower_sandstone.png — Stratified warm red-ochre sandstone footing blocks
    rows = 5
    cols = 4
    wob_v = (_fbm_grid(u, v, 4, 4, 2, 3.1) - 0.5) * 0.015
    wob_u = (_fbm_grid(u, v, 4, 4, 2, 8.7) - 0.5) * 0.012
    vv = (v + wob_v) % 1.0
    uu = (u + wob_u) % 1.0
    row = np.floor(vv * rows).astype(np.int32) % rows
    v_loc = (vv * rows) % 1.0
    row_off = ((row % 2) * 0.5 + (row == 2) * 0.21 + (row == 4) * 0.14) / cols
    u_shift = (uu + row_off) % 1.0
    col = np.floor(u_shift * cols).astype(np.int32) % cols
    u_loc = (u_shift * cols) % 1.0

    tone = 0.88 + 0.20 * _h_blk(col, row, 4.2)
    strata = 0.94 + 0.09 * np.sin((vv * 16.0 + _fbm_grid(u, v, 6, 4, 2, 11.4) * 0.9) * math.tau)
    clay_shift = (_h_blk(col + 7, row + 13, 9.8) - 0.5) * 0.06
    bevel = 1.0 + 0.06 * np.clip((v_loc - 0.80) / 0.15, 0.0, 1.0) - 0.06 * np.clip((0.18 - v_loc) / 0.14, 0.0, 1.0)
    grain = 0.95 + 0.08 * _fbm_grid(u, v, 8, 8, 3, 15.6)

    edge_v = np.minimum(v_loc, 1.0 - v_loc)
    edge_u = np.minimum(u_loc, 1.0 - u_loc) * (rows / cols)
    mortar_w = 0.062
    m_fac = np.minimum(np.clip(edge_v / mortar_w, 0.0, 1.0), np.clip(edge_u / mortar_w, 0.0, 1.0))
    m_sm = m_fac * m_fac * (3.0 - 2.0 * m_fac)

    bs = hex_srgb(0xC88350)  # Desert sunlit sandstone / clay
    mt = hex_srgb(0x764B3A)  # Deep canyon mortar (luma ~0.33)
    sr = (bs[0] + clay_shift) * tone * strata * grain * bevel
    sg = (bs[1] + clay_shift * 0.45) * tone * strata * grain * bevel
    sb = (bs[2] - clay_shift * 0.30) * tone * strata * grain * bevel
    sandstone_rgb = np.stack([
        mt[0] + (sr - mt[0]) * m_sm,
        mt[1] + (sg - mt[1]) * m_sm,
        mt[2] + (sb - mt[2]) * m_sm,
    ], axis=-1)
    p_sandstone = _save_png("desert_watertower_sandstone.png", sandstone_rgb)

    # 2) desert_watertower_redwood.png — Vertical-stave weathered redwood water tank planks
    staves = 8
    stave_idx = np.floor(u * staves).astype(np.int32) % staves
    su = (u * staves) % 1.0
    stave_tone = 0.90 + 0.18 * _h_blk(stave_idx, np.zeros_like(stave_idx), 19.3)
    stave_warm = (_h_blk(stave_idx + 11, np.zeros_like(stave_idx), 27.1) - 0.5) * 0.045
    warp = (_fbm_grid(u, v, 8, 3, 2, 31.4) - 0.5) * 0.16
    rings = np.sin((u * 36.0 + warp * 10.0) * math.tau) * 0.5 + 0.5
    streaks = _fbm_grid(u, v, 20, 4, 3, 45.2)
    # Subtle horizontal moisture / sun-bleach bands across the tank staves
    water_band = 0.95 + 0.08 * _fbm_grid(u, v, 4, 6, 2, 51.8)
    seam_d = np.minimum(su, 1.0 - su)
    seam = np.clip(seam_d / 0.055, 0.0, 1.0)
    seam_sm = 0.68 + 0.32 * (seam * seam * (3.0 - 2.0 * seam))

    br = hex_srgb(0xAE5D3D)  # Rich weathered desert redwood
    w_var = (0.91 + 0.11 * streaks + 0.045 * (rings - 0.5)) * stave_tone * water_band
    redwood_rgb = np.stack([
        (br[0] + stave_warm) * w_var * seam_sm,
        (br[1] + stave_warm * 0.45) * w_var * seam_sm,
        (br[2] - stave_warm * 0.25) * w_var * seam_sm,
    ], axis=-1)
    p_redwood = _save_png("desert_watertower_redwood.png", redwood_rgb)

    # 3) desert_watertower_timber.png — Sun-bleached weathered desert cedar trestle & deck beams
    planks = 4
    p_idx = np.floor(u * planks).astype(np.int32) % planks
    pu = (u * planks) % 1.0
    p_tone = 0.91 + 0.16 * _h_blk(p_idx, np.zeros_like(p_idx), 62.5)
    t_warp = (_fbm_grid(u, v, 6, 3, 2, 71.2) - 0.5) * 0.14
    t_rings = np.sin((u * 24.0 + t_warp * 11.0) * math.tau) * 0.5 + 0.5
    t_streaks = _fbm_grid(u, v, 16, 4, 3, 83.9)
    t_var = (0.91 + 0.12 * t_streaks + 0.045 * (t_rings - 0.5)) * p_tone
    t_seam_d = np.minimum(pu, 1.0 - pu)
    t_seam = np.clip(t_seam_d / 0.042, 0.0, 1.0)
    t_seam_sm = 0.72 + 0.28 * (t_seam * t_seam * (3.0 - 2.0 * t_seam))

    bt = hex_srgb(0xBE8B5E)  # Sun-baked warm cedar-tan trestle timber
    timber_rgb = np.stack([
        bt[0] * t_var * t_seam_sm,
        bt[1] * t_var * t_seam_sm,
        bt[2] * t_var * t_seam_sm,
    ], axis=-1)
    p_timber = _save_png("desert_watertower_timber.png", timber_rgb)

    # 4) desert_watertower_shingle.png — Layered conical cedar-shingle roof courses
    s_rows = 8
    s_cols = 8
    rv = (v * s_rows) % 1.0
    r_idx = np.floor(v * s_rows).astype(np.int32) % s_rows
    tu = (u + (r_idx % 2) * (0.5 / s_cols)) % 1.0
    c_idx = np.floor(tu * s_cols).astype(np.int32) % s_cols
    cu = (tu * s_cols) % 1.0

    sh_step = 0.88 + 0.22 * _h_blk(c_idx, r_idx, 94.1)
    sh_warm = (_h_blk(c_idx + 3, r_idx + 17, 102.7) - 0.5) * 0.045
    sh_grain = 0.94 + 0.10 * _fbm_grid(u, v, 22, 6, 2, 113.2)
    tab_d = np.minimum(cu, 1.0 - cu)
    tab_seam = 0.74 + 0.26 * np.clip(tab_d / 0.06, 0.0, 1.0)
    course_shadow = 0.74 + 0.26 * np.clip(rv / 0.24, 0.0, 1.0)
    lip_hi = 1.0 + 0.06 * np.clip((rv - 0.82) / 0.15, 0.0, 1.0)

    bsh = hex_srgb(0x9C6848)  # Sun-baked weathered cedar shingles
    shingle_rgb = np.stack([
        (bsh[0] + sh_warm) * sh_step * sh_grain * tab_seam * course_shadow * lip_hi,
        (bsh[1] + sh_warm * 0.45) * sh_step * sh_grain * tab_seam * course_shadow * lip_hi,
        (bsh[2] - sh_warm * 0.20) * sh_step * sh_grain * tab_seam * course_shadow * lip_hi,
    ], axis=-1)
    p_shingle = _save_png("desert_watertower_shingle.png", shingle_rgb)

    # 5) desert_watertower_metal.png — Rusted galvanized steel spout with riveted seams
    rust_field = _fbm_grid(u, v, 6, 6, 3, 127.4)
    rust_mask = np.clip((rust_field - 0.46) / 0.24, 0.0, 1.0)
    rust_sm = rust_mask * rust_mask * (3.0 - 2.0 * rust_mask)
    galv_var = 0.93 + 0.12 * _fbm_grid(u, v, 10, 10, 2, 139.8)
    # Subtle horizontal riveted seam lines every 1/4 V
    sv = (v * 4.0) % 1.0
    seam_v = np.minimum(sv, 1.0 - sv)
    seam_band = 0.82 + 0.18 * np.clip(seam_v / 0.04, 0.0, 1.0)

    c_galv = hex_srgb(0x949DA4)  # Faded matte galvanized zinc-steel
    c_rust = hex_srgb(0xAE6440)  # Warm desert iron-oxide rust
    mr = (c_galv[0] * (1.0 - rust_sm) + c_rust[0] * rust_sm) * galv_var * seam_band
    mg = (c_galv[1] * (1.0 - rust_sm) + c_rust[1] * rust_sm) * galv_var * seam_band
    mb = (c_galv[2] * (1.0 - rust_sm) + c_rust[2] * rust_sm) * galv_var * seam_band
    metal_rgb = np.stack([mr, mg, mb], axis=-1)
    p_metal = _save_png("desert_watertower_metal.png", metal_rgb)

    return {
        "sandstone": p_sandstone,
        "redwood": p_redwood,
        "timber": p_timber,
        "shingle": p_shingle,
        "metal": p_metal,
    }


# ---------------------------------------------------------------------------
# Materials (5 textured PBR + crisp solid matte accents, all opaque matte)
# ---------------------------------------------------------------------------

MAT_SANDSTONE = 0   # desert_watertower_sandstone.png
MAT_REDWOOD = 1     # desert_watertower_redwood.png (tank staves)
MAT_TIMBER = 2      # desert_watertower_timber.png (trestle, deck, ladder)
MAT_TIMBER_DARK = 3 # desert_watertower_timber.png tinted darker cedar (frost-box & soffit)
MAT_SHINGLE = 4     # desert_watertower_shingle.png (conical roof)
MAT_METAL = 5       # desert_watertower_metal.png (rusted galvanized steel spout)
MAT_IRON = 6        # warm dark forged iron hoops, lugs, pulleys, weights, chains (#3E3E44)
MAT_GAUGE_BG = 7    # painted warm desert cream water-gauge board (#E5D7BC)
MAT_GAUGE_RED = 8   # terracotta-ember sliding water-level indicator (#D95C3A)

MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("Sandstone", "sandstone", None),
    ("RedwoodTank", "redwood", None),
    ("TrestleTimber", "timber", None),
    ("TimberDark", "timber", 0xBA9678),
    ("CedarShingle", "shingle", None),
    ("GalvanizedSpout", "metal", None),
    ("ForgedIron", None, 0x3E3F46),
    ("GaugeCream", None, 0xE5D7BC),
    ("GaugeEmber", None, 0xD95C3A),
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
# BMesh geometry helpers (strict outward winding, smooth shading, clean UVs)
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
    if mat_idx == MAT_SANDSTONE:
        su, sv = 1.0 / 1.45, 1.0 / 1.15
    elif mat_idx in (MAT_TIMBER, MAT_TIMBER_DARK):
        su, sv = 0.55, 0.55
    elif mat_idx == MAT_REDWOOD:
        su, sv = 0.50, 0.45
    elif mat_idx == MAT_SHINGLE:
        su, sv = 0.52, 0.52
    elif mat_idx == MAT_METAL:
        su, sv = 0.70, 0.70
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
    """Closed manifold rectangular frustum (always caps top and bottom)."""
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
    """Closed rectangular timber/iron beam with grain UVs aligned along its length."""
    axis = b - a
    length = axis.length
    if length < 1e-6:
        return
    fwd = axis / length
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
    v_len = length * 0.55
    u_w = half_w * 1.1
    u_h = half_h * 1.1

    sides = [
        ([r0[0], r0[1], r1[1], r1[0]], -up, [c_bot, c_bot, c_bot, c_bot], [(0.0, 0.0), (u_w, 0.0), (u_w, v_len), (0.0, v_len)]),
        ([r0[1], r0[2], r1[2], r1[1]], right, [c_bot, c_top, c_top, c_bot], [(0.0, 0.0), (u_h, 0.0), (u_h, v_len), (0.0, v_len)]),
        ([r0[2], r0[3], r1[3], r1[2]], up, [c_top, c_top, c_top, c_top], [(0.0, 0.0), (u_w, 0.0), (u_w, v_len), (0.0, v_len)]),
        ([r0[3], r0[0], r1[0], r1[3]], -right, [c_top, c_bot, c_bot, c_top], [(0.0, 0.0), (u_h, 0.0), (u_h, v_len), (0.0, v_len)]),
    ]
    for pts, exp, cols, uvs in sides:
        add_face(bm, uv, col, pts, mat_idx, cols, exp, explicit_uvs=uvs)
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
    u_repeats: float = 1.0,
    v_scale: float = 0.45,
) -> None:
    """Closed Z-axis cylinder/frustum with clean cylindrical UVs."""
    assert z1 > z0 and r0 > 0.0 and r1 > 0.0 and segs >= 3
    b_ring = [
        Vector((cx + r0 * math.cos(i * math.tau / segs), cy + r0 * math.sin(i * math.tau / segs), z0))
        for i in range(segs)
    ]
    t_ring = [
        Vector((cx + r1 * math.cos(i * math.tau / segs), cy + r1 * math.sin(i * math.tau / segs), z1))
        for i in range(segs)
    ]
    v0 = 0.0
    v1 = (z1 - z0) * v_scale
    for i in range(segs):
        j = (i + 1) % segs
        ang = (i + 0.5) * math.tau / segs
        exp = Vector((math.cos(ang), math.sin(ang), 0.0))
        u0 = (i / segs) * u_repeats
        u1 = ((i + 1) / segs) * u_repeats
        add_face(
            bm, uv, col,
            [b_ring[i], b_ring[j], t_ring[j], t_ring[i]],
            mat_idx,
            [c_bot, c_bot, c_top, c_top],
            exp,
            explicit_uvs=[(u0, v0), (u1, v0), (u1, v1), (u0, v1)],
        )
    add_face(bm, uv, col, t_ring, mat_idx, [c_top] * segs, Vector((0, 0, 1)))
    add_face(bm, uv, col, list(reversed(b_ring)), mat_idx, [c_bot] * segs, Vector((0, 0, -1)))


def add_oriented_cylinder(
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
    u_repeats: float = 1.0,
    v_scale: float = 0.70,
) -> None:
    """Closed oriented tapered cylinder along segment a -> b with axial UVs."""
    axis = b - a
    length = axis.length
    if length < 1e-6:
        return
    fwd = axis / length
    ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    right = fwd.cross(ref).normalized()
    up = right.cross(fwd).normalized()

    ring_a = [
        a + (right * math.cos(i * math.tau / segs) + up * math.sin(i * math.tau / segs)) * r0
        for i in range(segs)
    ]
    ring_b = [
        b + (right * math.cos(i * math.tau / segs) + up * math.sin(i * math.tau / segs)) * r1
        for i in range(segs)
    ]
    v1 = length * v_scale
    for i in range(segs):
        j = (i + 1) % segs
        ang = (i + 0.5) * math.tau / segs
        exp = right * math.cos(ang) + up * math.sin(ang)
        u0 = (i / segs) * u_repeats
        u1 = ((i + 1) / segs) * u_repeats
        add_face(
            bm, uv, col,
            [ring_a[i], ring_a[j], ring_b[j], ring_b[i]],
            mat_idx,
            [c_bot, c_bot, c_top, c_top],
            exp,
            explicit_uvs=[(u0, 0.0), (u1, 0.0), (u1, v1), (u0, v1)],
        )
    add_face(bm, uv, col, ring_b, mat_idx, [c_top] * segs, fwd)
    add_face(bm, uv, col, list(reversed(ring_a)), mat_idx, [c_bot] * segs, -fwd)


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
    """Closed smooth ellipsoid (finial ball, pulley hubs, etc.)."""
    rings: list[list[Vector]] = []
    for iv in range(1, v_segs):
        phi = -0.5 * math.pi + math.pi * (iv / v_segs)
        cp = math.cos(phi)
        sp = math.sin(phi)
        ring = [
            center + Vector((rx * cp * math.cos(iu * math.tau / u_segs), ry * cp * math.sin(iu * math.tau / u_segs), rz * sp))
            for iu in range(u_segs)
        ]
        rings.append(ring)

    p_bot = Vector((center.x, center.y, center.z - rz))
    p_top = Vector((center.x, center.y, center.z + rz))

    def lerp_col(t: float):
        return tuple(c_bot[k] + (c_top[k] - c_bot[k]) * clamp01(t) for k in range(4))

    for iu in range(u_segs):
        j = (iu + 1) % u_segs
        c0 = lerp_col(0.18)
        exp_bot = (p_bot + rings[0][j] + rings[0][iu]) / 3.0 - center
        add_face(bm, uv, col, [p_bot, rings[0][j], rings[0][iu]], mat_idx, [c_bot, c0, c0], exp_bot)
        for ir in range(len(rings) - 1):
            ca = lerp_col((ir + 1) / v_segs)
            cb = lerp_col((ir + 2) / v_segs)
            mid = (rings[ir][iu] + rings[ir][j] + rings[ir + 1][j] + rings[ir + 1][iu]) * 0.25
            add_face(bm, uv, col, [rings[ir][iu], rings[ir][j], rings[ir + 1][j], rings[ir + 1][iu]], mat_idx, [ca, ca, cb, cb], mid - center)
        ct = lerp_col(0.84)
        exp_top = (rings[-1][iu] + rings[-1][j] + p_top) / 3.0 - center
        add_face(bm, uv, col, [rings[-1][iu], rings[-1][j], p_top], mat_idx, [ct, ct, c_top], exp_top)


def add_conical_roof(
    bm,
    uv,
    col,
    z_eave: float,
    r_eave: float,
    z_mid: float,
    r_mid: float,
    z_top: float,
    r_top: float,
    fascia_h: float,
    r_inner: float,
    segs: int,
) -> None:
    """Closed manifold flared conical cedar-shingle roof shell with fascia & timber soffit.

    Built as one clean watertight closed shell (outer flared cone + vertical eave fascia
    + inner horizontal soffit + flat ceiling plug over the tank) so signed volume is
    strictly positive and zero edges are left open.
    """
    c_eave = ao_col(0.84, 0.04)
    c_mid = ao_col(0.94, 0.01)
    c_apex = ao_col(1.00, 0.0, 0.02)
    c_soffit = ao_col(0.70, 0.08)

    def ring_pts(r: float, z: float) -> list[Vector]:
        return [
            Vector((r * math.cos(i * math.tau / segs), r * math.sin(i * math.tau / segs), z))
            for i in range(segs)
        ]

    r_et = ring_pts(r_eave, z_eave)
    r_eb = ring_pts(r_eave, z_eave - fascia_h)
    r_mt = ring_pts(r_mid, z_mid)
    r_tt = ring_pts(r_top, z_top)
    r_in = ring_pts(r_inner, z_eave - fascia_h + 0.04)

    u_rep = 6.0
    slope1 = math.hypot(r_eave - r_mid, z_mid - z_eave)
    slope2 = math.hypot(r_mid - r_top, z_top - z_mid)
    v_mid = slope1 / 1.45
    v_top = (slope1 + slope2) / 1.45

    for i in range(segs):
        j = (i + 1) % segs
        ang = (i + 0.5) * math.tau / segs
        rad = Vector((math.cos(ang), math.sin(ang), 0.0))
        u0 = (i / segs) * u_rep
        u1 = ((i + 1) / segs) * u_rep

        # Lower flared shingle slope
        exp1 = (rad * (z_mid - z_eave) + Vector((0.0, 0.0, r_eave - r_mid))).normalized()
        add_face(
            bm, uv, col,
            [r_et[i], r_et[j], r_mt[j], r_mt[i]],
            MAT_SHINGLE,
            [c_eave, c_eave, c_mid, c_mid],
            exp1,
            explicit_uvs=[(u0, 0.0), (u1, 0.0), (u1, v_mid), (u0, v_mid)],
        )
        # Upper steeper shingle slope
        exp2 = (rad * (z_top - z_mid) + Vector((0.0, 0.0, r_mid - r_top))).normalized()
        add_face(
            bm, uv, col,
            [r_mt[i], r_mt[j], r_tt[j], r_tt[i]],
            MAT_SHINGLE,
            [c_mid, c_mid, c_apex, c_apex],
            exp2,
            explicit_uvs=[(u0, v_mid), (u1, v_mid), (u1, v_top), (u0, v_top)],
        )
        # Eave fascia band (weathered timber)
        add_face(
            bm, uv, col,
            [r_eb[i], r_eb[j], r_et[j], r_et[i]],
            MAT_TIMBER,
            [c_soffit, c_soffit, c_mid, c_mid],
            rad,
        )
        # Underside eave soffit (shaded timber)
        add_face(
            bm, uv, col,
            [r_in[i], r_in[j], r_eb[j], r_eb[i]],
            MAT_TIMBER_DARK,
            [c_soffit] * 4,
            Vector((0.0, 0.0, -1.0)),
        )

    # Top cap under finial collar & bottom inner plug inside tank top
    add_face(bm, uv, col, r_tt, MAT_SHINGLE, [c_apex] * segs, Vector((0.0, 0.0, 1.0)))
    add_face(bm, uv, col, list(reversed(r_in)), MAT_TIMBER_DARK, [c_soffit] * segs, Vector((0.0, 0.0, -1.0)))


# ---------------------------------------------------------------------------
# Main model builder: pp_desert_watertower (Pass 1 Draft / Blockout)
# ---------------------------------------------------------------------------


def build_desert_watertower(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Key elevation milestones (Blender Z-up, 1 unit = 1 m)
    z_pier_top = 0.56
    z_cap_top = 0.68
    z_mid_girt = 2.94
    z_cap_beam_bot = 5.14
    z_cap_beam_top = 5.44
    z_joist_top = 5.64
    z_deck_top = 5.76
    z_tank_bot = 5.76
    z_tank_top = 9.82
    z_eave = 9.86
    z_roof_mid = 11.02
    z_roof_top = 11.96
    z_finial_top = 12.50

    # 3x3 trestle plan: 8 outer battered timber posts + central insulated frost-box
    # Outer pier bases reach +/-2.80 m -> exact 5.60 x 5.60 m grounded footprint!
    p_bot = 2.34  # outer post centre at pier top (Z = 0.68)
    p_top = 2.04  # outer post centre at deck cap beams (Z = 5.18)

    def post_xy(ix: int, iy: int, z: float) -> tuple[float, float]:
        t = clamp01((z - z_cap_top) / (z_cap_beam_bot - z_cap_top))
        s = p_bot + (p_top - p_bot) * t
        return (ix * s, iy * s)

    # -----------------------------------------------------------------------
    # 1) Battered stratified sandstone foundation piers (buried to Z = -1.80 m)
    # -----------------------------------------------------------------------
    outer_grid = [
        (-1, -1), (0, -1), (1, -1),
        (-1,  0),          (1,  0),
        (-1,  1), (0,  1), (1,  1),
    ]
    for ix, iy in outer_grid:
        cx = ix * p_bot
        cy = iy * p_bot
        # Main battered sandstone pier down to Z = -1.80 m (outer edge hits +/-2.80 m!)
        hw_b = 0.46
        hw_t = 0.30
        add_frustum(
            bm, uv, col,
            cx - hw_b, cx + hw_b, cy - hw_b, cy + hw_b, FOOT_Z0,
            cx - hw_t, cx + hw_t, cy - hw_t, cy + hw_t, z_pier_top,
            MAT_SANDSTONE, ao_col(0.68, 0.08), ao_col(0.92, 0.02),
        )
        # Beveled sandstone plinth capstone (Z = 0.54 .. 0.68)
        add_frustum(
            bm, uv, col,
            cx - 0.34, cx + 0.34, cy - 0.34, cy + 0.34, z_pier_top - 0.02,
            cx - 0.25, cx + 0.25, cy - 0.25, cy + 0.25, z_cap_top,
            MAT_SANDSTONE, ao_col(0.84, 0.04), ao_col(0.98, 0.0, 0.02),
        )
        # Dark iron post base shoe collar
        add_box(
            bm, uv, col,
            cx - 0.175, cx + 0.175, cy - 0.175, cy + 0.175,
            z_cap_top - 0.02, z_cap_top + 0.16,
            MAT_IRON, ao_col(0.76, 0.06), ao_col(0.92),
        )

    # Central sandstone footing pier + insulated timber frost-box riser shaft
    add_frustum(
        bm, uv, col,
        -0.68, 0.68, -0.68, 0.68, FOOT_Z0,
        -0.52, 0.52, -0.52, 0.52, z_cap_top,
        MAT_SANDSTONE, ao_col(0.68, 0.08), ao_col(0.94, 0.02),
    )
    add_box(
        bm, uv, col,
        -0.38, 0.38, -0.38, 0.38,
        z_cap_top - 0.04, z_tank_bot + 0.06,
        MAT_TIMBER_DARK, ao_col(0.74, 0.06), ao_col(0.90, 0.02),
    )
    for bz in (1.45, 2.94, 4.30):
        add_box(
            bm, uv, col,
            -0.41, 0.41, -0.41, 0.41,
            bz - 0.045, bz + 0.045,
            MAT_IRON, ao_col(0.78, 0.06), ao_col(0.94),
        )

    # -----------------------------------------------------------------------
    # 2) Heavy cross-braced 4-bay timber trestle legs (2 tiers x 2x2 bays)
    # -----------------------------------------------------------------------
    for ix, iy in outer_grid:
        x0, y0 = post_xy(ix, iy, z_cap_top)
        x1, y1 = post_xy(ix, iy, z_cap_beam_bot + 0.06)
        hw = 0.135 if (ix != 0 and iy != 0) else 0.125
        add_oriented_beam(
            bm, uv, col,
            Vector((x0, y0, z_cap_top - 0.02)),
            Vector((x1, y1, z_cap_beam_bot + 0.06)),
            hw, hw, MAT_TIMBER, ao_col(0.78, 0.05), ao_col(0.96, 0.0, 0.02),
        )

    # Mid-tier horizontal perimeter girts + interior cross-ties (Z = z_mid_girt)
    xm, ym = post_xy(1, 1, z_mid_girt)
    for sign in (-1.0, 1.0):
        # X-running outer girts on front (-Y) and back (+Y)
        add_box(
            bm, uv, col,
            -xm - 0.15, xm + 0.15,
            sign * ym - 0.105, sign * ym + 0.105,
            z_mid_girt - 0.11, z_mid_girt + 0.11,
            MAT_TIMBER, ao_col(0.78, 0.05), ao_col(0.95),
        )
        # Y-running outer girts on left (-X) and right (+X)
        add_box(
            bm, uv, col,
            sign * xm - 0.105, sign * xm + 0.105,
            -ym - 0.15, ym + 0.15,
            z_mid_girt - 0.11, z_mid_girt + 0.11,
            MAT_TIMBER, ao_col(0.78, 0.05), ao_col(0.95),
        )
    # Interior cross-ties through central frost-box
    add_box(bm, uv, col, -xm, xm, -0.095, 0.095, z_mid_girt - 0.095, z_mid_girt + 0.095, MAT_TIMBER, ao_col(0.74, 0.06), ao_col(0.90))
    add_box(bm, uv, col, -0.095, 0.095, -ym, ym, z_mid_girt - 0.095, z_mid_girt + 0.095, MAT_TIMBER, ao_col(0.74, 0.06), ao_col(0.90))

    # Diagonal X-bracing across all 4 perimeter faces (2 bays wide x 2 tiers high = 16 X-bays)
    tiers = [
        (z_cap_top + 0.18, z_mid_girt - 0.08),
        (z_mid_girt + 0.08, z_cap_beam_bot - 0.04),
    ]
    for z_lo, z_hi in tiers:
        # Front (-Y) and Back (+Y) faces: 2 bays along X: (-1 -> 0) and (0 -> 1)
        for iy in (-1, 1):
            for bx0, bx1 in [(-1, 0), (0, 1)]:
                a0 = Vector((*post_xy(bx0, iy, z_lo), z_lo))
                b1 = Vector((*post_xy(bx1, iy, z_hi), z_hi))
                a1 = Vector((*post_xy(bx1, iy, z_lo), z_lo))
                b0 = Vector((*post_xy(bx0, iy, z_hi), z_hi))
                # Slight Y offset (+/-0.032 m) so crossed diagonals never Z-fight
                off = Vector((0.0, iy * 0.032, 0.0))
                add_oriented_beam(bm, uv, col, a0 + off, b1 + off, 0.065, 0.065, MAT_TIMBER, ao_col(0.78, 0.05), ao_col(0.95))
                add_oriented_beam(bm, uv, col, a1 - off, b0 - off, 0.065, 0.065, MAT_TIMBER, ao_col(0.76, 0.06), ao_col(0.93))
        # Left (-X) and Right (+X) faces: 2 bays along Y: (-1 -> 0) and (0 -> 1)
        for ix in (-1, 1):
            for by0, by1 in [(-1, 0), (0, 1)]:
                a0 = Vector((*post_xy(ix, by0, z_lo), z_lo))
                b1 = Vector((*post_xy(ix, by1, z_hi), z_hi))
                a1 = Vector((*post_xy(ix, by1, z_lo), z_lo))
                b0 = Vector((*post_xy(ix, by0, z_hi), z_hi))
                off = Vector((ix * 0.032, 0.0, 0.0))
                add_oriented_beam(bm, uv, col, a0 + off, b1 + off, 0.065, 0.065, MAT_TIMBER, ao_col(0.78, 0.05), ao_col(0.95))
                add_oriented_beam(bm, uv, col, a1 - off, b0 - off, 0.065, 0.065, MAT_TIMBER, ao_col(0.76, 0.06), ao_col(0.93))

    # Upper corner cantilever knee braces supporting the overhanging deck beams
    for ix in (-1, 1):
        for iy in (-1, 1):
            px_lo, py_lo = post_xy(ix, iy, z_cap_beam_bot - 0.72)
            add_oriented_beam(
                bm, uv, col,
                Vector((px_lo, py_lo, z_cap_beam_bot - 0.72)),
                Vector((ix * 2.52, py_lo, z_cap_beam_bot + 0.04)),
                0.068, 0.075, MAT_TIMBER, ao_col(0.74, 0.06), ao_col(0.92),
            )
            add_oriented_beam(
                bm, uv, col,
                Vector((px_lo, py_lo, z_cap_beam_bot - 0.72)),
                Vector((px_lo, iy * 2.52, z_cap_beam_bot + 0.04)),
                0.068, 0.075, MAT_TIMBER, ao_col(0.74, 0.06), ao_col(0.92),
            )

    # -----------------------------------------------------------------------
    # 3) Elevated timber deck platform + front service walk-deck & railing
    # -----------------------------------------------------------------------
    # 3 heavy primary cap beams running along X
    for iy in (-1, 0, 1):
        cy = iy * p_top
        add_box(
            bm, uv, col,
            -2.66, 2.66, cy - 0.145, cy + 0.145,
            z_cap_beam_bot, z_cap_beam_top,
            MAT_TIMBER, ao_col(0.76, 0.06), ao_col(0.94),
        )
    # 7 secondary floor joists running along Y
    for jx in (-2.24, -1.50, -0.75, 0.0, 0.75, 1.50, 2.24):
        add_box(
            bm, uv, col,
            jx - 0.085, jx + 0.085, -2.72, 2.66,
            z_cap_beam_top - 0.01, z_joist_top,
            MAT_TIMBER, ao_col(0.78, 0.05), ao_col(0.95),
        )
    # Octagonal timber deck platform (radius 2.86 m, generous walk rim around tank)
    add_cylinder_z(
        bm, uv, col,
        0.0, 0.0, z_joist_top - 0.01, z_deck_top,
        2.86, 2.86, 8,
        MAT_TIMBER, ao_col(0.80, 0.05), ao_col(0.98, 0.0, 0.02),
        u_repeats=4.0, v_scale=0.60,
    )
    # Front (-Y) cantilevered service balcony landing for spout valve & ladder access
    add_box(
        bm, uv, col,
        -1.55, 1.55, -2.96, -2.25,
        z_joist_top - 0.02, z_deck_top + 0.01,
        MAT_TIMBER, ao_col(0.82, 0.04), ao_col(0.98),
    )

    # Perimeter timber safety guardrail around the elevated walk-deck
    # Leave clean openings at -X (k == 3, ladder access) and -Y (k == 5, spout exit)
    rail_r = 2.62
    rail_z_top = z_deck_top + 0.96
    rail_z_mid = z_deck_top + 0.50
    rail_pts: list[Vector] = []
    for k in range(8):
        ang = (k + 0.5) * math.tau / 8.0
        rail_pts.append(Vector((rail_r * math.cos(ang), rail_r * math.sin(ang), z_deck_top)))
    for k, rp in enumerate(rail_pts):
        add_box(
            bm, uv, col,
            rp.x - 0.055, rp.x + 0.055, rp.y - 0.055, rp.y + 0.055,
            z_deck_top - 0.02, rail_z_top + 0.04,
            MAT_TIMBER, ao_col(0.82, 0.04), ao_col(0.98),
        )
        # Skip the (-X) ladder landing bay (k == 3) and (-Y) spout hinge bay (k == 5)
        if k in (3, 5):
            continue
        np_pt = rail_pts[(k + 1) % 8]
        add_oriented_beam(
            bm, uv, col,
            Vector((rp.x, rp.y, rail_z_top)), Vector((np_pt.x, np_pt.y, rail_z_top)),
            0.045, 0.045, MAT_TIMBER, ao_col(0.86), ao_col(0.99),
        )
        add_oriented_beam(
            bm, uv, col,
            Vector((rp.x, rp.y, rail_z_mid)), Vector((np_pt.x, np_pt.y, rail_z_mid)),
            0.038, 0.038, MAT_TIMBER, ao_col(0.82, 0.04), ao_col(0.95),
        )
    # Flanking short front balcony posts & stub rails framing the -Y spout exit cleanly
    p_fl = rail_pts[5]
    p_fr = rail_pts[6]
    for side, corner in [(-1.0, p_fl), (1.0, p_fr)]:
        flank = Vector((side * 0.56, corner.y, z_deck_top))
        add_box(
            bm, uv, col,
            flank.x - 0.05, flank.x + 0.05, flank.y - 0.05, flank.y + 0.05,
            z_deck_top - 0.02, rail_z_top + 0.04,
            MAT_TIMBER, ao_col(0.82, 0.04), ao_col(0.98),
        )
        add_oriented_beam(
            bm, uv, col,
            Vector((corner.x, corner.y, rail_z_top)), Vector((flank.x, flank.y, rail_z_top)),
            0.045, 0.045, MAT_TIMBER, ao_col(0.86), ao_col(0.99),
        )
        add_oriented_beam(
            bm, uv, col,
            Vector((corner.x, corner.y, rail_z_mid)), Vector((flank.x, flank.y, rail_z_mid)),
            0.038, 0.038, MAT_TIMBER, ao_col(0.82, 0.04), ao_col(0.95),
        )

    # -----------------------------------------------------------------------
    # 4) Cylindrical vertical-stave redwood water tank + dark iron tension hoops
    # -----------------------------------------------------------------------
    tank_segs = 20
    r_tank_bot = 2.28
    r_tank_top = 2.20

    def tank_r_at(z: float) -> float:
        t = clamp01((z - z_tank_bot) / (z_tank_top - z_tank_bot))
        return r_tank_bot + (r_tank_top - r_tank_bot) * t

    # Bottom chime timber collar
    add_cylinder_z(
        bm, uv, col,
        0.0, 0.0, z_tank_bot - 0.02, z_tank_bot + 0.14,
        r_tank_bot + 0.055, r_tank_bot + 0.045, tank_segs,
        MAT_TIMBER_DARK, ao_col(0.76, 0.06), ao_col(0.92),
        u_repeats=6.0, v_scale=0.60,
    )
    # Main vertical-stave redwood water tank drum
    add_cylinder_z(
        bm, uv, col,
        0.0, 0.0, z_tank_bot, z_tank_top,
        r_tank_bot, r_tank_top, tank_segs,
        MAT_REDWOOD, ao_col(0.82, 0.04), ao_col(0.98, 0.0, 0.02),
        u_repeats=6.0, v_scale=0.42,
    )
    # Top cornice ring under eave overhang
    add_cylinder_z(
        bm, uv, col,
        0.0, 0.0, z_tank_top - 0.12, z_tank_top + 0.06,
        r_tank_top + 0.055, r_tank_top + 0.075, tank_segs,
        MAT_TIMBER, ao_col(0.78, 0.06), ao_col(0.92),
        u_repeats=6.0, v_scale=0.60,
    )

    # 7 Dark iron tension hoops — spaced tighter near bottom for authentic hydrostatic rhythm
    hoop_zs = [5.98, 6.32, 6.72, 7.20, 7.78, 8.48, 9.30]
    for idx, hz in enumerate(hoop_zs):
        hr = tank_r_at(hz) + 0.048
        add_cylinder_z(
            bm, uv, col,
            0.0, 0.0, hz - 0.036, hz + 0.036,
            hr, hr, tank_segs,
            MAT_IRON, ao_col(0.78, 0.06), ao_col(0.96),
            u_repeats=4.0, v_scale=1.0,
        )
        # Staggered cast-iron turnbuckle tension lugs on the front-facing quadrants
        lug_ang = math.radians(-128.0 + (idx % 3) * 14.0) if (idx % 2 == 0) else math.radians(-52.0 - (idx % 3) * 12.0)
        lx = (hr + 0.045) * math.cos(lug_ang)
        ly = (hr + 0.045) * math.sin(lug_ang)
        add_box(
            bm, uv, col,
            lx - 0.075, lx + 0.075, ly - 0.075, ly + 0.075,
            hz - 0.065, hz + 0.065,
            MAT_IRON, ao_col(0.80, 0.05), ao_col(0.98),
        )

    # Painted water-level gauge board on front-left (-X, -Y) tank face
    g_ang = math.radians(-122.0)
    g_r = r_tank_bot + 0.07
    gx = g_r * math.cos(g_ang)
    gy = g_r * math.sin(g_ang)
    add_oriented_beam(
        bm, uv, col,
        Vector((gx, gy, z_tank_bot + 0.35)),
        Vector((gx * 0.97, gy * 0.97, z_tank_top - 0.25)),
        0.13, 0.028, MAT_GAUGE_BG, ao_col(0.88), ao_col(1.00),
    )
    # Sliding terracotta-ember water-level indicator target (around 70% full!)
    ind_z = 8.40
    ind_r = tank_r_at(ind_z) + 0.12
    ix_g, iy_g = ind_r * math.cos(g_ang), ind_r * math.sin(g_ang)
    add_box(
        bm, uv, col,
        ix_g - 0.12, ix_g + 0.12, iy_g - 0.12, iy_g + 0.12,
        ind_z - 0.10, ind_z + 0.10,
        MAT_GAUGE_RED, ao_col(0.88), ao_col(1.00),
    )

    # -----------------------------------------------------------------------
    # 5) Wide overhanging flared conical cedar-shingle roof + radial rafters + finial
    # -----------------------------------------------------------------------
    add_conical_roof(
        bm, uv, col,
        z_eave=z_eave, r_eave=2.92,
        z_mid=z_roof_mid, r_mid=1.54,
        z_top=z_roof_top, r_top=0.22,
        fascia_h=0.17,
        r_inner=1.98,
        segs=tank_segs,
    )
    # 10 Radial exposed rafter tails visible beneath the deep eave overhang
    n_rafters = 10
    for i in range(n_rafters):
        ang = i * math.tau / n_rafters
        dx, dy = math.cos(ang), math.sin(ang)
        add_oriented_beam(
            bm, uv, col,
            Vector((dx * 2.12, dy * 2.12, z_eave - 0.16)),
            Vector((dx * 2.84, dy * 2.84, z_eave - 0.24)),
            0.055, 0.068, MAT_TIMBER, ao_col(0.74, 0.06), ao_col(0.90),
        )

    # Crowning finial assembly (Z = 11.92 .. 12.50 m)
    add_cylinder_z(
        bm, uv, col,
        0.0, 0.0, z_roof_top - 0.05, z_roof_top + 0.14,
        0.28, 0.16, 12,
        MAT_METAL, ao_col(0.82, 0.04), ao_col(0.98),
        u_repeats=2.0, v_scale=1.0,
    )
    add_cylinder_z(
        bm, uv, col,
        0.0, 0.0, z_roof_top + 0.12, z_finial_top - 0.16,
        0.065, 0.038, 10,
        MAT_IRON, ao_col(0.82), ao_col(0.98),
    )
    add_ellipsoid(
        bm, uv, col,
        Vector((0.0, 0.0, z_finial_top - 0.13)),
        0.13, 0.13, 0.13, 10, 6,
        MAT_IRON, ao_col(0.84), ao_col(1.00),
    )

    # -----------------------------------------------------------------------
    # 6) Side wooden maintenance ladder on -X face (buried base -> deck -> roof eave)
    # -----------------------------------------------------------------------
    lad_y0, lad_y1 = -0.26, 0.26
    # Lower flight (follows trestle batter from Z = -0.30 up to deck Z = 5.76)
    x_lad_bot = -2.62
    x_lad_mid = -2.38
    for ly in (lad_y0, lad_y1):
        add_oriented_beam(
            bm, uv, col,
            Vector((x_lad_bot, ly, -0.35)),
            Vector((x_lad_mid, ly, z_deck_top + 0.04)),
            0.036, 0.052, MAT_TIMBER, ao_col(0.78, 0.05), ao_col(0.96),
        )
    n_lo_rungs = 14
    for i in range(n_lo_rungs):
        t = (i + 0.6) / n_lo_rungs
        rz = 0.25 + (z_deck_top - 0.35) * t
        rx = x_lad_bot + (x_lad_mid - x_lad_bot) * clamp01((rz + 0.35) / (z_deck_top + 0.39))
        add_box(
            bm, uv, col,
            rx - 0.025, rx + 0.025, lad_y0 + 0.02, lad_y1 - 0.02,
            rz - 0.024, rz + 0.024,
            MAT_TIMBER, ao_col(0.82), ao_col(0.96),
        )

    # Upper vertical flight along -X tank side (Z = 5.76 .. 9.90)
    x_lad_up = -2.44
    for ly in (lad_y0, lad_y1):
        add_box(
            bm, uv, col,
            x_lad_up - 0.045, x_lad_up + 0.045, ly - 0.034, ly + 0.034,
            z_deck_top - 0.02, z_eave + 0.16,
            MAT_TIMBER, ao_col(0.82, 0.04), ao_col(0.98),
        )
        # Iron standoff brackets anchoring ladder rails to tank
        for sz in (6.80, 8.60):
            add_box(
                bm, uv, col,
                x_lad_up + 0.02, -tank_r_at(sz) + 0.04, ly - 0.028, ly + 0.028,
                sz - 0.03, sz + 0.03,
                MAT_IRON, ao_col(0.78, 0.06), ao_col(0.94),
            )
    n_up_rungs = 10
    for i in range(n_up_rungs):
        rz = z_deck_top + 0.36 + i * 0.38
        add_box(
            bm, uv, col,
            x_lad_up - 0.024, x_lad_up + 0.024, lad_y0 + 0.02, lad_y1 - 0.02,
            rz - 0.024, rz + 0.024,
            MAT_TIMBER, ao_col(0.84), ao_col(0.98),
        )

    # -----------------------------------------------------------------------
    # 7) Hinged diagonal galvanized water spout + counterweight pulleys & chains (-Y)
    # -----------------------------------------------------------------------
    z_elbow = 6.26
    y_elbow = -2.32
    # Heavy bolted outlet flange & collar on tank front (-Y)
    add_oriented_cylinder(
        bm, uv, col,
        Vector((0.0, -2.02, z_elbow)),
        Vector((0.0, y_elbow - 0.16, z_elbow)),
        0.28, 0.24, 12,
        MAT_IRON, ao_col(0.78, 0.06), ao_col(0.95),
    )
    # Swivel hinge housing block + side pivot trunnions
    add_box(
        bm, uv, col,
        -0.30, 0.30, y_elbow - 0.30, y_elbow - 0.04,
        z_elbow - 0.24, z_elbow + 0.24,
        MAT_IRON, ao_col(0.78, 0.05), ao_col(0.95),
    )

    # Hinged diagonal galvanized steel water spout angled boldly outward & upward toward -Y
    spout_a = Vector((0.0, y_elbow - 0.18, z_elbow))
    spout_b = Vector((0.0, y_elbow - 1.76, z_elbow + 1.54))  # ~41 deg upward, tip at Y = -4.08, Z = 7.80
    add_oriented_cylinder(
        bm, uv, col,
        spout_a, spout_b,
        0.22, 0.155, 12,
        MAT_METAL, ao_col(0.84, 0.03), ao_col(1.00, 0.0, 0.02),
        u_repeats=2.0, v_scale=0.65,
    )
    # Flared nozzle collar + dark iron inner throat plug so nozzle reads hollow in matte light
    spout_dir = (spout_b - spout_a).normalized()
    nozzle_tip = spout_b + spout_dir * 0.22 + Vector((0.0, -0.06, -0.10))
    add_oriented_cylinder(
        bm, uv, col,
        spout_b - spout_dir * 0.04, nozzle_tip,
        0.175, 0.205, 12,
        MAT_METAL, ao_col(0.86, 0.02), ao_col(1.00),
        u_repeats=2.0, v_scale=0.80,
    )
    nozzle_dir = (nozzle_tip - spout_b).normalized()
    add_oriented_cylinder(
        bm, uv, col,
        nozzle_tip - nozzle_dir * 0.04, nozzle_tip + nozzle_dir * 0.015,
        0.155, 0.155, 12,
        MAT_IRON, ao_col(0.68, 0.08), ao_col(0.76, 0.06),
    )
    # Iron lifting band collar around spout for counterweight chains
    collar_p = spout_a.lerp(spout_b, 0.62)
    add_oriented_cylinder(
        bm, uv, col,
        collar_p - spout_dir * 0.07, collar_p + spout_dir * 0.07,
        0.205, 0.205, 12,
        MAT_IRON, ao_col(0.78, 0.05), ao_col(0.96),
    )

    # Twin overhead pulley brackets, sheave wheels, taut counterweight chains & cast-iron weights
    z_pulley = 9.38
    y_pulley = -2.62
    for side in (-1.0, 1.0):
        px = side * 0.56
        # Projecting timber outrigger bracket from upper tank cornice
        add_box(
            bm, uv, col,
            px - 0.065, px + 0.065, y_pulley - 0.12, -1.96,
            z_pulley + 0.06, z_pulley + 0.20,
            MAT_TIMBER, ao_col(0.80, 0.05), ao_col(0.96),
        )
        # Iron pulley clevis hanger
        add_box(
            bm, uv, col,
            px - 0.05, px + 0.05, y_pulley - 0.06, y_pulley + 0.06,
            z_pulley - 0.14, z_pulley + 0.10,
            MAT_IRON, ao_col(0.78, 0.06), ao_col(0.94),
        )
        # Sheave pulley wheel (axis along X)
        add_oriented_cylinder(
            bm, uv, col,
            Vector((px - 0.045, y_pulley, z_pulley - 0.06)),
            Vector((px + 0.045, y_pulley, z_pulley - 0.06)),
            0.15, 0.15, 10,
            MAT_IRON, ao_col(0.80, 0.05), ao_col(0.98),
        )

        # Taut diagonal lifting chain from spout collar up to front of pulley wheel
        chain_bot = collar_p + Vector((side * 0.19, 0.0, 0.08))
        chain_top = Vector((px, y_pulley - 0.10, z_pulley - 0.04))
        add_oriented_cylinder(
            bm, uv, col,
            chain_bot, chain_top,
            0.026, 0.026, 6,
            MAT_IRON, ao_col(0.78, 0.05), ao_col(0.95),
        )
        # Vertical counterweight chain down back of pulley to hanging cast-iron weight stack
        w_x = side * 0.68
        w_y = -2.42
        w_z_top = 7.45
        w_z_bot = 6.55
        add_oriented_cylinder(
            bm, uv, col,
            Vector((px, y_pulley + 0.10, z_pulley - 0.04)),
            Vector((w_x, w_y, w_z_top)),
            0.026, 0.026, 6,
            MAT_IRON, ao_col(0.78, 0.05), ao_col(0.95),
        )
        # Heavy cylindrical cast-iron counterweight stack (3 stacked weight discs)
        add_cylinder_z(
            bm, uv, col,
            w_x, w_y, w_z_bot, w_z_top,
            0.145, 0.145, 10,
            MAT_IRON, ao_col(0.76, 0.06), ao_col(0.96),
        )
        # Subtle weight disc collar rings for silhouette texture
        for wz in (w_z_bot + 0.28, w_z_bot + 0.60):
            add_cylinder_z(
                bm, uv, col,
                w_x, w_y, wz - 0.03, wz + 0.03,
                0.165, 0.165, 10,
                MAT_IRON, ao_col(0.80, 0.05), ao_col(0.98),
            )

    # Pull-down valve chain hanging from spout collar down to service balcony
    add_oriented_cylinder(
        bm, uv, col,
        collar_p + Vector((0.0, -0.05, -0.14)),
        Vector((0.0, -2.84, z_deck_top + 0.85)),
        0.022, 0.022, 6,
        MAT_IRON, ao_col(0.78, 0.05), ao_col(0.94),
    )

    # Every face is already wound strictly outward by add_face; NEVER call global
    # bmesh.ops.recalc_face_normals(bm, faces=bm.faces) on multi-shell meshes!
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
# glTF export & strict per-shell outward-winding verification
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
        "sandstone": "desert_watertower_sandstone.png",
        "redwood": "desert_watertower_redwood.png",
        "timber": "desert_watertower_timber.png",
        "shingle": "desert_watertower_shingle.png",
        "metal": "desert_watertower_metal.png",
    }
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        chosen = "desert_watertower_sandstone.png"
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
        assert u.startswith("../textures/desert_watertower_"), f"unexpected image URI: {u}"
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
    total_shells = 0
    inverted_shells = 0
    non_oriented_shells = 0
    for ti in range(len(all_tris)):
        if visited[ti]:
            continue
        total_shells += 1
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
        "total_shells": total_shells,
        "closed_shells": closed_shells,
        "inverted_shells": inverted_shells,
    }


# ---------------------------------------------------------------------------
# Fast Pass 1 3-quarter Cycles preview (800x600, camera from -Y looking +Y)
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
    """Fast 800x600 3-quarter Cycles render from -Y looking +Y showing full tower & buried piers."""
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_draft.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)

    obj.hide_render = False
    created = []

    # Translucent desert sand Z = 0.0 datum plane so buried -1.80 m sandstone piers remain visible
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (16.0, 16.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("DesertDatum", hex_lin_rgba(0xC99B6E), alpha=0.45))
    created.append(gplane)

    # Crisp datum reference bar on -Y front edge
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -4.6, 0.0))
    dline = bpy.context.active_object
    dline.scale = (9.2, 0.05, 0.05)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.94, 0.94, 0.96, 1.0), alpha=0.95))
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
        bg.inputs[0].default_value = hex_lin_rgba(0xA4BDD0)
        bg.inputs[1].default_value = 0.90

    # Warm desert daylight sun from front-right (-Y, +X) + cool desert sky fill from front-left
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.95, 0.85)
    sun.rotation_euler = (math.radians(50), 0.0, math.radians(-34))

    bpy.ops.object.light_add(type="AREA", location=(-14.0, -18.0, 10.0))
    fill = bpy.context.active_object
    fill.data.energy = 850.0
    fill.data.size = 18.0
    fill.data.color = (0.85, 0.92, 1.0)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(-32))

    # 3-quarter perspective camera from -Y (angled ~37 deg toward -X) looking +Y so
    # spout (-Y), ladder (-X), finial (+12.5 m), and full buried piers (-1.8 m) all frame cleanly
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 38.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 150.0
    _aim_camera(cam, Vector((-15.4, -20.6, 8.8)), Vector((-0.20, -0.45, 5.15)))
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
    obj = build_desert_watertower(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_draft_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_desert_watertower Pass 1 Draft Summary ===")
    print(f"glTF:       {gltf_path}")
    print(f"Preview:    {preview_path}")
    print(f"Textures:   {', '.join(stats['textures'])}")
    print("Facing:     Blender -Y (spout) -> glTF +Z")
    print(f"AABB min:   X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m (glTF Y-up)")
    print(f"AABB max:   X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m (glTF Y-up)")
    print(f"Size:       W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried:     glTF Y = {mn[1]:.3f} m (target -1.800 m)")
    print(f"Triangles:  {stats['tris']} (target 2,200-4,200)")
    print(f"Shells:     {stats['closed_shells']}/{stats['total_shells']} closed manifold, inverted={stats['inverted_shells']}")
    print(f"Materials:  {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"Min COLOR_0 linear: {stats['min_color0_lin']:.4f} (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
