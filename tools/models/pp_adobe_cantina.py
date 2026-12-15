# SPDX-License-Identifier: CC0-1.0
"""Pass 1 (Draft / Blockout) for `pp_adobe_cantina` (Arroyo Oasis Town Corner Cantina & Plaza Café).

Authors the Southwestern desert plaza hero cantina in Blender 5.3 matching the
Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`) and
Blender-to-Godot contract (`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Front facade faces Blender `-Y` (glTF `+Z`).
- Footprint: ~9.2 m wide (X) x ~7.4 m deep (Y), ~8.4 m tall above Z = 0.0.
- Buried battered sandstone plinth: Z = +0.55 m down to Z = -1.60 m (closed
  bottom cap) for clean slope grounding (`origin_at_base: false`, `lift_m: 0.0`).
- Five 512x512 seamless matte procedural textures (`adobe_cantina_*.png`) in
  `godot/assets/penguin-pass/textures/` with sRGB luminance strictly in 0.18..0.88.
- Smooth shading (`face.smooth = True`) with selective sharp creases (`EDGE_SPLIT`
  at 46 deg), outward closed-shell winding verified via signed volume (`0`
  inverted closed shells), linear `COLOR_0 >= 0.27`, opaque matte PBR
  (`roughness = 0.96`, `metallic = 0.0`, `specularFactor = 0.0`, `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_adobe_cantina.py"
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

ASSET_ID = "pp_adobe_cantina"
FOOT_Z0 = -1.60
PLINTH_Z1 = 0.55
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
        clamp01(v - cool * 0.032 + warm * 0.028),
        clamp01(v - cool * 0.014 + warm * 0.012),
        clamp01(v + cool * 0.030 - warm * 0.020),
        1.0,
    )


# ---------------------------------------------------------------------------
# Vectorized seamless 512x512 procedural textures (adobe_cantina_*.png)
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
    """Generate five 512x512 seamless matte desert travel-poster textures."""
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float64)
    u, v = np.meshgrid(lin, lin)

    def h_blk(c_arr, r_arr, s):
        val = np.sin(c_arr * 127.1 + r_arr * 311.7 + s * 74.7) * 43758.5453123
        return val - np.floor(val)

    # 1) adobe_cantina_adobe.png — Warm hand-troweled terracotta-adobe plaster (#D99768 - #C97F52)
    n_macro = _fbm_grid(u, v, 4, 4, 3, 11.4)
    n_trowel = _fbm_grid(u, v, 9, 5, 3, 27.8)
    n_fine = _fbm_grid(u, v, 18, 18, 2, 43.2)
    strata = np.sin((v * 6.0 + n_macro * 0.65) * math.tau) * 0.018
    atone = 0.96 + 0.08 * (n_macro - 0.5) + 0.045 * (n_trowel - 0.5) + 0.018 * (n_fine - 0.5) + strata
    warm_s = (n_macro - 0.5) * 0.032
    ba = hex_srgb(0xD69162)
    adobe_rgb = np.stack([
        np.clip(ba[0] * atone + warm_s, 0.20, 0.89),
        np.clip(ba[1] * atone + warm_s * 0.40, 0.18, 0.86),
        np.clip(ba[2] * atone - warm_s * 0.25, 0.16, 0.82),
    ], axis=-1)
    p_adobe = _save_png("adobe_cantina_adobe.png", adobe_rgb)

    # 2) adobe_cantina_sandstone.png — Bedded desert sandstone ashlar courses (#C88B58 - #DFAA76)
    rows = 5
    wob_v = (_fbm_grid(u, v, 4, 4, 2, 3.1) - 0.5) * 0.015
    wob_u = (_fbm_grid(u, v, 4, 4, 2, 7.9) - 0.5) * 0.012
    vv = (v + wob_v) % 1.0
    uu = (u + wob_u) % 1.0
    row = np.floor(vv * rows).astype(np.int32) % rows
    v_loc = (vv * rows) % 1.0

    cols = 4
    row_off = ((row % 2) * 0.5 + (row == 2) * 0.20 + (row == 3) * 0.33) / cols
    u_shift = (uu + row_off) % 1.0
    col = np.floor(u_shift * cols).astype(np.int32) % cols
    u_loc = (u_shift * cols) % 1.0

    tone = 0.89 + 0.20 * h_blk(col, row, 2.3)
    red_shift = (h_blk(col + 7, row + 13, 5.1) - 0.5) * 0.055
    beds = 1.0 + 0.045 * np.sin((v * 18.0 + _fbm_grid(u, v, 5, 5, 2, 15.6) * 1.1) * math.tau)
    grain = 0.94 + 0.09 * _fbm_grid(u, v, 7, 7, 3, 8.8)
    bevel = 1.0 + 0.06 * np.clip((v_loc - 0.82) / 0.13, 0.0, 1.0) - 0.06 * np.clip((0.16 - v_loc) / 0.12, 0.0, 1.0)

    edge_v = np.minimum(v_loc, 1.0 - v_loc)
    edge_u = np.minimum(u_loc, 1.0 - u_loc) * (rows / cols)
    mortar_w = 0.055
    m_fac = np.minimum(np.clip(edge_v / mortar_w, 0.0, 1.0), np.clip(edge_u / mortar_w, 0.0, 1.0))
    m_sm = m_fac * m_fac * (3.0 - 2.0 * m_fac)

    bs = hex_srgb(0xC98D5A)
    sr = (bs[0] + red_shift) * tone * beds * grain * bevel
    sg = (bs[1] + red_shift * 0.35) * tone * beds * grain * bevel
    sb = (bs[2] - red_shift * 0.20) * tone * beds * grain * bevel
    # Warm canyon-ochre mortar well above 0.18 luma
    mr, mg, mb = hex_srgb(0x7E553D)
    sandstone_rgb = np.stack([
        mr + (sr - mr) * m_sm,
        mg + (sg - mg) * m_sm,
        mb + (sb - mb) * m_sm,
    ], axis=-1)
    p_sandstone = _save_png("adobe_cantina_sandstone.png", sandstone_rgb)

    # 3) adobe_cantina_wood.png — Sun-weathered Southwestern cedar timber (#8E5D3B - #AE784E)
    planks = 4
    plank_idx = np.floor(u * planks).astype(np.int32) % planks
    pu = (u * planks) % 1.0
    p_tone = 0.91 + 0.16 * h_blk(plank_idx, np.zeros_like(plank_idx), 12.7)
    grain_warp = (_fbm_grid(u, v, 6, 3, 2, 41.2) - 0.5) * 0.14
    rings = np.sin((u * 24.0 + grain_warp * 10.0) * math.tau) * 0.5 + 0.5
    streaks = _fbm_grid(u, v, 16, 4, 3, 63.4)
    w_var = (0.90 + 0.13 * streaks + 0.05 * (rings - 0.5)) * p_tone
    seam_d = np.minimum(pu, 1.0 - pu)
    seam = np.clip(seam_d / 0.038, 0.0, 1.0)
    seam_sm = 0.74 + 0.26 * (seam * seam * (3.0 - 2.0 * seam))
    bw = hex_srgb(0x9A6642)
    wood_rgb = np.stack([
        bw[0] * w_var * seam_sm,
        bw[1] * w_var * seam_sm,
        bw[2] * w_var * seam_sm,
    ], axis=-1)
    p_wood = _save_png("adobe_cantina_wood.png", wood_rgb)

    # 4) adobe_cantina_awning.png — Vibrant turquoise (#2D9AA4) & warm desert sand (#E5D1B1) stripes
    stripes = 10
    su = (u * stripes) % 1.0
    s_idx = np.floor(u * stripes).astype(np.int32) % stripes
    is_turq = (s_idx % 2 == 0).astype(np.float64)

    weave_u = np.sin(u * 128.0 * math.tau) * 0.012
    weave_v = np.sin(v * 128.0 * math.tau) * 0.012
    cloth_n = (_fbm_grid(u, v, 8, 8, 2, 91.4) - 0.5) * 0.030 + weave_u + weave_v
    stitch_d = np.minimum(su, 1.0 - su)
    stitch = 0.92 + 0.08 * np.clip(stitch_d / 0.04, 0.0, 1.0)

    ct = hex_srgb(0x2D9AA4)  # Desert turquoise (luma ~0.515)
    cs = (0.875, 0.805, 0.688)  # Warm sand (luma ~0.812 <= 0.88)
    ar = (ct[0] * is_turq + cs[0] * (1.0 - is_turq)) * stitch + cloth_n
    ag = (ct[1] * is_turq + cs[1] * (1.0 - is_turq)) * stitch + cloth_n * 0.9
    ab = (ct[2] * is_turq + cs[2] * (1.0 - is_turq)) * stitch + cloth_n * 0.8
    awning_rgb = np.stack([ar, ag, ab], axis=-1)
    p_awning = _save_png("adobe_cantina_awning.png", awning_rgb)

    # 5) adobe_cantina_tile.png — Mission terracotta clay barrel tiles (#B8583B - #CE6F4D)
    t_rows = 6
    t_cols = 8
    rv = (v * t_rows) % 1.0
    r_idx = np.floor(v * t_rows).astype(np.int32) % t_rows
    tu = (u + (r_idx % 2) * (0.5 / t_cols)) % 1.0
    c_idx = np.floor(tu * t_cols).astype(np.int32) % t_cols
    cu = (tu * t_cols) % 1.0

    t_step = 0.91 + 0.18 * h_blk(c_idx, r_idx, 19.3)
    t_warm = (h_blk(c_idx + 5, r_idx + 11, 29.1) - 0.5) * 0.042
    barrel = 0.90 + 0.14 * np.sin(cu * math.pi)
    course_shadow = 0.78 + 0.22 * np.clip(rv / 0.22, 0.0, 1.0)
    lip_hi = 1.0 + 0.05 * np.clip((rv - 0.84) / 0.14, 0.0, 1.0)
    clay_n = 0.96 + 0.08 * _fbm_grid(u, v, 8, 8, 3, 77.3)
    bt = hex_srgb(0xBE5E3E)
    tile_rgb = np.stack([
        (bt[0] + t_warm) * t_step * barrel * course_shadow * lip_hi * clay_n,
        (bt[1] + t_warm * 0.45) * t_step * barrel * course_shadow * lip_hi * clay_n,
        (bt[2] - t_warm * 0.20) * t_step * barrel * course_shadow * lip_hi * clay_n,
    ], axis=-1)
    p_tile = _save_png("adobe_cantina_tile.png", tile_rgb)

    return {
        "adobe": p_adobe,
        "sandstone": p_sandstone,
        "wood": p_wood,
        "awning": p_awning,
        "tile": p_tile,
    }


# ---------------------------------------------------------------------------
# Materials (all opaque matte PBR: rough=0.96, metal=0.0, spec=0.0)
# ---------------------------------------------------------------------------

MAT_ADOBE = 0        # adobe_cantina_adobe.png (warm terracotta-adobe main walls)
MAT_ADOBE_WARM = 1   # adobe_cantina_adobe.png tinted deeper terracotta (#E4B49A)
MAT_ADOBE_SAND = 2   # adobe_cantina_adobe.png lightened? -> solid pale desert stucco (#E6CCA4)
MAT_SANDSTONE = 3    # adobe_cantina_sandstone.png (battered plinth & entry steps)
MAT_WOOD = 4         # adobe_cantina_wood.png (cedar vigas, lintels, café tables)
MAT_WOOD_DARK = 5    # adobe_cantina_wood.png tinted deep cedar (#C4A188) for doors & benches
MAT_AWNING = 6       # adobe_cantina_awning.png (turquoise & sand woven canvas)
MAT_TILE = 7         # adobe_cantina_tile.png (terracotta parapet & coping tiles)
MAT_TURQUOISE = 8    # vibrant matte painted turquoise trim & shutters (#2E9AA6)
MAT_IRON = 9         # forged wrought iron lantern, hinges & brackets (#38404E)
MAT_AMBER = 10       # warm glowing amber lantern glass & sunlit window interior (#F2B84B)
MAT_BRONZE = 11      # aged desert mission bell bronze (#967848)
MAT_SAGE = 12        # matte desert agave / prickly-pear foliage (#749160)

MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("AdobeTerracotta", "adobe", None),
    ("AdobeDeep", "adobe", 0xF3D6C0),
    ("AdobeSand", None, 0xE4C69C),
    ("Sandstone", "sandstone", None),
    ("CedarWood", "wood", None),
    ("CedarDark", "wood", 0xC6A288),
    ("AwningTurquoiseSand", "awning", None),
    ("MissionTile", "tile", None),
    ("TurquoisePaint", None, 0x2E9AA6),
    ("WroughtIron", None, 0x38404E),
    ("AmberLantern", None, 0xF2B84B),
    ("MissionBronze", None, 0x967848),
    ("DesertSage", None, 0x749160),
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
# BMesh closed-shell geometry helpers (strictly outward CCW winding)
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
        su, sv = 1.0 / 2.10, 1.0 / 1.45
    elif mat_idx in (MAT_WOOD, MAT_WOOD_DARK):
        su, sv = 0.62, 0.62
    elif mat_idx == MAT_TILE:
        su, sv = 0.55, 0.55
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


def _weld_shell(bm: bmesh.types.BMesh, faces: list[bmesh.types.BMFace], dist: float = 1e-5) -> None:
    """Weld vertices strictly within a single curved sub-shell so smooth shading flows."""
    verts = list({v for f in faces for v in f.verts})
    bmesh.ops.remove_doubles(bm, verts=verts, dist=dist)


def add_box(
    bm, uv, col,
    x0: float, x1: float, y0: float, y1: float, z0: float, z1: float,
    mat_idx: int, c_bot=None, c_top=None,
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
    bm, uv, col,
    bx0: float, bx1: float, by0: float, by1: float, z0: float,
    tx0: float, tx1: float, ty0: float, ty1: float, z1: float,
    mat_idx: int, c_bot, c_top,
) -> None:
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
    faces = [
        add_face(bm, uv, col, [b00, b10, t10, t00], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((0, -1, 0))),
        add_face(bm, uv, col, [b11, b01, t01, t11], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((0, 1, 0))),
        add_face(bm, uv, col, [b01, b00, t00, t01], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((-1, 0, 0))),
        add_face(bm, uv, col, [b10, b11, t11, t10], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((1, 0, 0))),
        add_face(bm, uv, col, [t00, t10, t11, t01], mat_idx, [c_top] * 4, Vector((0, 0, 1))),
        add_face(bm, uv, col, [b01, b11, b10, b00], mat_idx, [c_bot] * 4, Vector((0, 0, -1))),
    ]
    _weld_shell(bm, faces)


def add_oriented_beam(
    bm, uv, col,
    a: Vector, b: Vector,
    half_w: float, half_h: float,
    mat_idx: int, c_bot, c_top,
) -> None:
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
    bm, uv, col,
    a: Vector, b: Vector,
    r0: float, r1: float, segs: int,
    mat_idx: int, c_bot, c_top,
) -> None:
    """Closed tapered cylinder along arbitrary axis a -> b (used for vigas, lanterns, urns, bell)."""
    axis = b - a
    assert axis.length > 1e-6 and r0 > 0.0 and r1 > 0.0 and segs >= 3
    fwd = axis.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u_ax = fwd.cross(ref).normalized()
    v_ax = fwd.cross(u_ax).normalized()

    ring0 = [a + (u_ax * math.cos(i * math.tau / segs) + v_ax * math.sin(i * math.tau / segs)) * r0 for i in range(segs)]
    ring1 = [b + (u_ax * math.cos(i * math.tau / segs) + v_ax * math.sin(i * math.tau / segs)) * r1 for i in range(segs)]
    faces = []
    for i in range(segs):
        j = (i + 1) % segs
        ang = (i + 0.5) * math.tau / segs
        exp = u_ax * math.cos(ang) + v_ax * math.sin(ang)
        faces.append(add_face(bm, uv, col, [ring0[i], ring0[j], ring1[j], ring1[i]], mat_idx, [c_bot, c_bot, c_top, c_top], exp))
    faces.append(add_face(bm, uv, col, list(reversed(ring0)), mat_idx, [c_bot] * segs, -fwd))
    faces.append(add_face(bm, uv, col, ring1, mat_idx, [c_top] * segs, fwd))
    _weld_shell(bm, faces)


def add_arch_spandrel_x(
    bm, uv, col,
    x0: float, x1: float, y0: float, y1: float,
    z_spring: float, z_top: float, arch_rise: float,
    segs: int, mat_idx: int, c_bot, c_top, c_soffit,
) -> None:
    """Closed watertight rounded-arch spandrel spanning along X (opening faces -Y/+Y)."""
    assert x1 > x0 and y1 > y0 and z_top > z_spring + arch_rise + 0.05
    cx = 0.5 * (x0 + x1)
    rx = 0.5 * (x1 - x0)
    pts_arc = []
    for k in range(segs + 1):
        th = k * math.pi / segs  # 0 (left) -> pi (right)
        xk = cx - rx * math.cos(th)
        zk = z_spring + arch_rise * math.sin(th)
        pts_arc.append((xk, zk))

    faces = []
    for k in range(segs):
        xa, za = pts_arc[k]
        xb, zb = pts_arc[k + 1]
        # Front (-Y) spandrel face
        faces.append(add_face(
            bm, uv, col,
            [Vector((xa, y0, za)), Vector((xb, y0, zb)), Vector((xb, y0, z_top)), Vector((xa, y0, z_top))],
            mat_idx, [c_bot, c_bot, c_top, c_top], Vector((0.0, -1.0, 0.0)),
        ))
        # Back (+Y) spandrel face
        faces.append(add_face(
            bm, uv, col,
            [Vector((xb, y1, zb)), Vector((xa, y1, za)), Vector((xa, y1, z_top)), Vector((xb, y1, z_top))],
            mat_idx, [c_bot, c_bot, c_top, c_top], Vector((0.0, 1.0, 0.0)),
        ))
        # Top (+Z) cap
        faces.append(add_face(
            bm, uv, col,
            [Vector((xa, y0, z_top)), Vector((xb, y0, z_top)), Vector((xb, y1, z_top)), Vector((xa, y1, z_top))],
            mat_idx, [c_top] * 4, Vector((0.0, 0.0, 1.0)),
        ))
        # Curved arch intrados soffit pointing inward toward arch center (outward from solid)
        mid_th = (k + 0.5) * math.pi / segs
        exp_in = Vector((math.cos(mid_th) / rx, 0.0, -math.sin(mid_th) / arch_rise)).normalized()
        faces.append(add_face(
            bm, uv, col,
            [Vector((xa, y1, za)), Vector((xb, y1, zb)), Vector((xb, y0, zb)), Vector((xa, y0, za))],
            mat_idx, [c_soffit] * 4, exp_in,
        ))
    # Left (-X) and Right (+X) end caps
    x_l, z_l = pts_arc[0]
    x_r, z_r = pts_arc[-1]
    faces.append(add_face(
        bm, uv, col,
        [Vector((x_l, y1, z_l)), Vector((x_l, y0, z_l)), Vector((x_l, y0, z_top)), Vector((x_l, y1, z_top))],
        mat_idx, [c_bot, c_bot, c_top, c_top], Vector((-1.0, 0.0, 0.0)),
    ))
    faces.append(add_face(
        bm, uv, col,
        [Vector((x_r, y0, z_r)), Vector((x_r, y1, z_r)), Vector((x_r, y1, z_top)), Vector((x_r, y0, z_top))],
        mat_idx, [c_bot, c_bot, c_top, c_top], Vector((1.0, 0.0, 0.0)),
    ))
    _weld_shell(bm, faces)


def add_arch_spandrel_y(
    bm, uv, col,
    x0: float, x1: float, y0: float, y1: float,
    z_spring: float, z_top: float, arch_rise: float,
    segs: int, mat_idx: int, c_bot, c_top, c_soffit,
) -> None:
    """Closed watertight rounded-arch spandrel spanning along Y (side return arches on -X/+X)."""
    assert x1 > x0 and y1 > y0 and z_top > z_spring + arch_rise + 0.05
    cy = 0.5 * (y0 + y1)
    ry = 0.5 * (y1 - y0)
    pts_arc = []
    for k in range(segs + 1):
        th = k * math.pi / segs  # 0 (front y0) -> pi (back y1)
        yk = cy - ry * math.cos(th)
        zk = z_spring + arch_rise * math.sin(th)
        pts_arc.append((yk, zk))

    faces = []
    for k in range(segs):
        ya, za = pts_arc[k]
        yb, zb = pts_arc[k + 1]
        # Left (-X) face
        faces.append(add_face(
            bm, uv, col,
            [Vector((x0, yb, zb)), Vector((x0, ya, za)), Vector((x0, ya, z_top)), Vector((x0, yb, z_top))],
            mat_idx, [c_bot, c_bot, c_top, c_top], Vector((-1.0, 0.0, 0.0)),
        ))
        # Right (+X) face
        faces.append(add_face(
            bm, uv, col,
            [Vector((x1, ya, za)), Vector((x1, yb, zb)), Vector((x1, yb, z_top)), Vector((x1, ya, z_top))],
            mat_idx, [c_bot, c_bot, c_top, c_top], Vector((1.0, 0.0, 0.0)),
        ))
        # Top (+Z) cap
        faces.append(add_face(
            bm, uv, col,
            [Vector((x0, ya, z_top)), Vector((x1, ya, z_top)), Vector((x1, yb, z_top)), Vector((x0, yb, z_top))],
            mat_idx, [c_top] * 4, Vector((0.0, 0.0, 1.0)),
        ))
        # Intrados soffit
        mid_th = (k + 0.5) * math.pi / segs
        exp_in = Vector((0.0, math.cos(mid_th) / ry, -math.sin(mid_th) / arch_rise)).normalized()
        faces.append(add_face(
            bm, uv, col,
            [Vector((x0, ya, za)), Vector((x0, yb, zb)), Vector((x1, yb, zb)), Vector((x1, ya, za))],
            mat_idx, [c_soffit] * 4, exp_in,
        ))
    # Front (-Y) and Back (+Y) end caps
    y_f, z_f = pts_arc[0]
    y_b, z_b = pts_arc[-1]
    faces.append(add_face(
        bm, uv, col,
        [Vector((x0, y_f, z_f)), Vector((x1, y_f, z_f)), Vector((x1, y_f, z_top)), Vector((x0, y_f, z_top))],
        mat_idx, [c_bot, c_bot, c_top, c_top], Vector((0.0, -1.0, 0.0)),
    ))
    faces.append(add_face(
        bm, uv, col,
        [Vector((x1, y_b, z_b)), Vector((x0, y_b, z_b)), Vector((x0, y_b, z_top)), Vector((x1, y_b, z_top))],
        mat_idx, [c_bot, c_bot, c_top, c_top], Vector((0.0, 1.0, 0.0)),
    ))
    _weld_shell(bm, faces)


def add_ellipsoid(
    bm, uv, col,
    center: Vector, rx: float, ry: float, rz: float,
    u_segs: int, v_segs: int, mat_idx: int, c_bot, c_top,
) -> None:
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

    faces = []
    for iu in range(u_segs):
        j = (iu + 1) % u_segs
        c0 = lerp_col(0.15)
        exp_bot = (p_bot + rings[0][j] + rings[0][iu]) / 3.0 - center
        faces.append(add_face(bm, uv, col, [p_bot, rings[0][j], rings[0][iu]], mat_idx, [c_bot, c0, c0], exp_bot))
        for ir in range(len(rings) - 1):
            ca = lerp_col((ir + 1) / v_segs)
            cb = lerp_col((ir + 2) / v_segs)
            mid = (rings[ir][iu] + rings[ir][j] + rings[ir + 1][j] + rings[ir + 1][iu]) * 0.25
            faces.append(add_face(bm, uv, col, [rings[ir][iu], rings[ir][j], rings[ir + 1][j], rings[ir + 1][iu]], mat_idx, [ca, ca, cb, cb], mid - center))
        ct = lerp_col(0.85)
        exp_top = (rings[-1][iu] + rings[-1][j] + p_top) / 3.0 - center
        faces.append(add_face(bm, uv, col, [rings[-1][iu], rings[-1][j], p_top], mat_idx, [ct, ct, c_top], exp_top))
    _weld_shell(bm, faces)


# ---------------------------------------------------------------------------
# Architectural sub-assemblies
# ---------------------------------------------------------------------------


def _wall_box(
    bm, uv, col,
    face_side: str, wall_coord: float,
    u0: float, u1: float, z0: float, z1: float, d0: float, d1: float,
    mat_idx: int, c_bot, c_top,
) -> None:
    if face_side == "front":
        add_box(bm, uv, col, u0, u1, wall_coord - d1, wall_coord - d0, z0, z1, mat_idx, c_bot, c_top)
    elif face_side == "back":
        add_box(bm, uv, col, u0, u1, wall_coord + d0, wall_coord + d1, z0, z1, mat_idx, c_bot, c_top)
    elif face_side == "left":
        add_box(bm, uv, col, wall_coord - d1, wall_coord - d0, u0, u1, z0, z1, mat_idx, c_bot, c_top)
    elif face_side == "right":
        add_box(bm, uv, col, wall_coord + d0, wall_coord + d1, u0, u1, z0, z1, mat_idx, c_bot, c_top)
    else:
        raise ValueError(f"unknown face_side: {face_side}")


def add_adobe_window(
    bm, uv, col,
    face_side: str, wall_coord: float,
    uc: float, zc: float, w: float, h: float,
    shutters: bool = True,
) -> None:
    """Recessed Southwestern adobe window with heavy cedar lintel, sill, mullions & turquoise shutters."""
    hw, hh = w * 0.5, h * 0.5
    u0, u1 = uc - hw, uc + hw
    z0, z1 = zc - hh, zc + hh
    ft = 0.085

    # Warm amber interior glow pane
    _wall_box(bm, uv, col, face_side, wall_coord, u0 + 0.05, u1 - 0.05, z0 + 0.05, z1 - 0.05, 0.00, 0.04, MAT_AMBER, ao_col(0.86), ao_col(1.00))
    # Cedar jambs
    _wall_box(bm, uv, col, face_side, wall_coord, u0, u0 + ft, z0, z1, 0.00, 0.12, MAT_WOOD, ao_col(0.82), ao_col(0.95))
    _wall_box(bm, uv, col, face_side, wall_coord, u1 - ft, u1, z0, z1, 0.00, 0.12, MAT_WOOD, ao_col(0.82), ao_col(0.95))
    # Heavy projecting Southwestern cedar lintel extending past jambs
    _wall_box(bm, uv, col, face_side, wall_coord, u0 - 0.22, u1 + 0.22, z1 - 0.02, z1 + 0.16, 0.00, 0.18, MAT_WOOD, ao_col(0.78), ao_col(0.96))
    # Projecting cedar sill
    _wall_box(bm, uv, col, face_side, wall_coord, u0 - 0.10, u1 + 0.10, z0 - 0.09, z0 + 0.04, 0.00, 0.18, MAT_WOOD, ao_col(0.80), ao_col(0.96))
    # Cross mullions
    _wall_box(bm, uv, col, face_side, wall_coord, uc - 0.026, uc + 0.026, z0 + 0.04, z1 - 0.04, 0.03, 0.08, MAT_WOOD, ao_col(0.84), ao_col(0.96))
    _wall_box(bm, uv, col, face_side, wall_coord, u0 + 0.04, u1 - 0.04, zc - 0.026, zc + 0.026, 0.03, 0.08, MAT_WOOD, ao_col(0.84), ao_col(0.96))

    if shutters:
        sw = w * 0.42
        gap = 0.03
        for su0, su1 in [(u0 - gap - sw, u0 - gap), (u1 + gap, u1 + gap + sw)]:
            _wall_box(bm, uv, col, face_side, wall_coord, su0, su1, z0 + 0.02, z1 - 0.02, 0.00, 0.065, MAT_TURQUOISE, ao_col(0.82, 0.04), ao_col(0.98))
            _wall_box(bm, uv, col, face_side, wall_coord, su0 + 0.03, su1 - 0.03, z0 + 0.16, z0 + 0.24, 0.055, 0.085, MAT_TURQUOISE, ao_col(0.88), ao_col(1.00))
            _wall_box(bm, uv, col, face_side, wall_coord, su0 + 0.03, su1 - 0.03, z1 - 0.24, z1 - 0.16, 0.055, 0.085, MAT_TURQUOISE, ao_col(0.88), ao_col(1.00))


def add_cafe_table_set(bm, uv, col, cx: float, cy: float, z_floor: float) -> None:
    """Chunky rustic timber plaza café table with two flanking timber benches & ceramic ware."""
    # Tabletop (0.90 m wide X x 0.76 m deep Y, top at z_floor + 0.74)
    tw, td = 0.90, 0.76
    z_top = z_floor + 0.74
    add_box(bm, uv, col, cx - tw * 0.5, cx + tw * 0.5, cy - td * 0.5, cy + td * 0.5, z_top - 0.06, z_top, MAT_WOOD, ao_col(0.82), ao_col(0.98))
    # Table apron & trestle legs
    add_box(bm, uv, col, cx - tw * 0.42, cx + tw * 0.42, cy - td * 0.36, cy + td * 0.36, z_top - 0.13, z_top - 0.06, MAT_WOOD_DARK, ao_col(0.76), ao_col(0.90))
    for lx in (cx - tw * 0.34, cx + tw * 0.34):
        for ly in (cy - td * 0.34, cy + td * 0.34):
            add_box(bm, uv, col, lx - 0.04, lx + 0.04, ly - 0.04, ly + 0.04, z_floor, z_top - 0.06, MAT_WOOD_DARK, ao_col(0.74, 0.05), ao_col(0.90))
        # Foot bar along Y
        add_box(bm, uv, col, lx - 0.045, lx + 0.045, cy - td * 0.40, cy + td * 0.40, z_floor, z_floor + 0.07, MAT_WOOD_DARK, ao_col(0.72, 0.06), ao_col(0.88))
    # Lower stretcher along X
    add_box(bm, uv, col, cx - tw * 0.34, cx + tw * 0.34, cy - 0.035, cy + 0.035, z_floor + 0.18, z_floor + 0.25, MAT_WOOD_DARK, ao_col(0.74), ao_col(0.88))

    # Two flanking timber benches on -X and +X (clearly readable in side profile through the arches!)
    bw, bd = 0.30, 0.72
    z_seat = z_floor + 0.44
    for sx in (-1.0, 1.0):
        bx = cx + sx * 0.64
        add_box(bm, uv, col, bx - bw * 0.5, bx + bw * 0.5, cy - bd * 0.5, cy + bd * 0.5, z_seat - 0.05, z_seat, MAT_WOOD, ao_col(0.82), ao_col(0.96))
        for ly in (cy - bd * 0.36, cy + bd * 0.36):
            add_box(bm, uv, col, bx - bw * 0.40, bx + bw * 0.40, ly - 0.04, ly + 0.04, z_floor, z_seat - 0.05, MAT_WOOD_DARK, ao_col(0.74, 0.05), ao_col(0.88))
        add_box(bm, uv, col, bx - 0.03, bx + 0.03, cy - bd * 0.36, cy + bd * 0.36, z_floor + 0.14, z_floor + 0.20, MAT_WOOD_DARK, ao_col(0.74), ao_col(0.88))

    # Terracotta water pitcher & two turquoise ceramic cups on the tabletop
    add_cylinder_axis(bm, uv, col, Vector((cx - 0.10, cy + 0.04, z_top)), Vector((cx - 0.10, cy + 0.04, z_top + 0.18)), 0.068, 0.048, 8, MAT_TILE, ao_col(0.84), ao_col(1.00))
    add_cylinder_axis(bm, uv, col, Vector((cx - 0.10, cy + 0.04, z_top + 0.18)), Vector((cx - 0.10, cy + 0.04, z_top + 0.23)), 0.048, 0.058, 8, MAT_TILE, ao_col(0.88), ao_col(1.00))
    for dx, dy in [(0.16, -0.10), (0.14, 0.12)]:
        add_cylinder_axis(bm, uv, col, Vector((cx + dx, cy + dy, z_top)), Vector((cx + dx, cy + dy, z_top + 0.085)), 0.036, 0.044, 8, MAT_TURQUOISE, ao_col(0.86), ao_col(1.00))


def add_hanging_lantern(bm, uv, col, cx: float, cy: float, z_ceil: float, scale: float = 1.0) -> None:
    """Hanging wrought-iron & glowing amber glass plaza lantern suspended from arch crown."""
    z_hood_top = z_ceil - 0.42 * scale
    z_hood_bot = z_hood_top - 0.16 * scale
    z_glass_bot = z_hood_bot - 0.38 * scale
    z_finial = z_glass_bot - 0.14 * scale

    # Ceiling rosette & suspension rod
    add_cylinder_axis(bm, uv, col, Vector((cx, cy, z_ceil - 0.04)), Vector((cx, cy, z_ceil + 0.03)), 0.07 * scale, 0.07 * scale, 8, MAT_IRON, ao_col(0.78), ao_col(0.92))
    add_cylinder_axis(bm, uv, col, Vector((cx, cy, z_hood_top)), Vector((cx, cy, z_ceil - 0.03)), 0.018 * scale, 0.018 * scale, 6, MAT_IRON, ao_col(0.80), ao_col(0.94))
    # Flared forged-iron lantern hood
    add_cylinder_axis(bm, uv, col, Vector((cx, cy, z_hood_bot)), Vector((cx, cy, z_hood_top)), 0.25 * scale, 0.08 * scale, 6, MAT_IRON, ao_col(0.78), ao_col(0.96))
    # Glowing amber glass lantern core
    add_cylinder_axis(bm, uv, col, Vector((cx, cy, z_glass_bot)), Vector((cx, cy, z_hood_bot)), 0.12 * scale, 0.175 * scale, 6, MAT_AMBER, ao_col(0.92), ao_col(1.00, 0.0, 0.03))
    # Lower iron collar + tapered finial
    add_cylinder_axis(bm, uv, col, Vector((cx, cy, z_glass_bot - 0.04 * scale)), Vector((cx, cy, z_glass_bot + 0.02 * scale)), 0.15 * scale, 0.15 * scale, 6, MAT_IRON, ao_col(0.78), ao_col(0.94))
    add_cylinder_axis(bm, uv, col, Vector((cx, cy, z_finial)), Vector((cx, cy, z_glass_bot - 0.03 * scale)), 0.022 * scale, 0.095 * scale, 6, MAT_IRON, ao_col(0.78), ao_col(0.92))
    # 6 wrought-iron vertical cage ribs around the amber glass
    for i in range(6):
        ang = i * math.tau / 6.0
        ca, sa = math.cos(ang), math.sin(ang)
        p0 = Vector((cx + ca * 0.145 * scale, cy + sa * 0.145 * scale, z_glass_bot - 0.02 * scale))
        p1 = Vector((cx + ca * 0.205 * scale, cy + sa * 0.205 * scale, z_hood_bot + 0.01 * scale))
        add_oriented_beam(bm, uv, col, p0, p1, 0.014 * scale, 0.014 * scale, MAT_IRON, ao_col(0.80), ao_col(0.95))


def add_striped_awning(
    bm, uv, col,
    x0: float, x1: float, y_wall: float, y_front: float,
    z_back: float, z_front: float, valance_h: float,
    uv_repeats: float = 1.0,
) -> None:
    """Closed thick-slab vibrant turquoise-and-sand striped shade awning with valance & brackets."""
    thick = 0.065
    # Main sloped awning slab (closed 6-face prism so signed volume is strictly positive!)
    p00_t = Vector((x0, y_front, z_front))
    p10_t = Vector((x1, y_front, z_front))
    p11_t = Vector((x1, y_wall, z_back))
    p01_t = Vector((x0, y_wall, z_back))

    p00_b = Vector((x0, y_front, z_front - thick))
    p10_b = Vector((x1, y_front, z_front - thick))
    p11_b = Vector((x1, y_wall, z_back - thick))
    p01_b = Vector((x0, y_wall, z_back - thick))

    slope_n = (p10_t - p00_t).cross(p01_t - p00_t).normalized()
    if slope_n.z < 0.0:
        slope_n = -slope_n

    # Top striped canvas slope
    add_face(
        bm, uv, col, [p00_t, p10_t, p11_t, p01_t], MAT_AWNING,
        [ao_col(0.92), ao_col(0.92), ao_col(1.00), ao_col(1.00)], slope_n,
        explicit_uvs=[(0.0, 0.0), (uv_repeats, 0.0), (uv_repeats, 1.0), (0.0, 1.0)],
    )
    # Underside canvas (shaded cool)
    add_face(
        bm, uv, col, [p01_b, p11_b, p10_b, p00_b], MAT_ADOBE_SAND,
        [ao_col(0.72, 0.08)] * 4, -slope_n,
    )
    # Front, back, left, right edges of canopy slab
    add_face(bm, uv, col, [p00_b, p10_b, p10_t, p00_t], MAT_AWNING, [ao_col(0.86)] * 4, Vector((0, -1, 0)),
             explicit_uvs=[(0.0, 0.0), (uv_repeats, 0.0), (uv_repeats, 0.1), (0.0, 0.1)])
    add_face(bm, uv, col, [p11_b, p01_b, p01_t, p11_t], MAT_WOOD, [ao_col(0.76)] * 4, Vector((0, 1, 0)))
    add_face(bm, uv, col, [p01_b, p00_b, p00_t, p01_t], MAT_AWNING, [ao_col(0.84)] * 4, Vector((-1, 0, 0)),
             explicit_uvs=[(0.02, 0.0), (0.08, 0.0), (0.08, 1.0), (0.02, 1.0)])
    add_face(bm, uv, col, [p10_b, p11_b, p11_t, p10_t], MAT_AWNING, [ao_col(0.84)] * 4, Vector((1, 0, 0)),
             explicit_uvs=[(0.02, 0.0), (0.08, 0.0), (0.08, 1.0), (0.02, 1.0)])

    # Hanging front valance flap (closed thin box with aligned turquoise-and-sand stripes!)
    vt = 0.036
    vz0 = z_front - valance_h
    vz1 = z_front - thick + 0.005
    q000 = Vector((x0, y_front, vz0))
    q100 = Vector((x1, y_front, vz0))
    q110 = Vector((x1, y_front + vt, vz0))
    q010 = Vector((x0, y_front + vt, vz0))
    q001 = Vector((x0, y_front, vz1))
    q101 = Vector((x1, y_front, vz1))
    q111 = Vector((x1, y_front + vt, vz1))
    q011 = Vector((x0, y_front + vt, vz1))
    add_face(bm, uv, col, [q000, q100, q101, q001], MAT_AWNING, [ao_col(0.86), ao_col(0.86), ao_col(0.96), ao_col(0.96)],
             Vector((0, -1, 0)), explicit_uvs=[(0.0, 0.0), (uv_repeats, 0.0), (uv_repeats, 0.25), (0.0, 0.25)])
    add_face(bm, uv, col, [q110, q010, q011, q111], MAT_ADOBE_SAND, [ao_col(0.74, 0.06)] * 4, Vector((0, 1, 0)))
    add_face(bm, uv, col, [q010, q000, q001, q011], MAT_TURQUOISE, [ao_col(0.82)] * 4, Vector((-1, 0, 0)))
    add_face(bm, uv, col, [q100, q110, q111, q101], MAT_TURQUOISE, [ao_col(0.82)] * 4, Vector((1, 0, 0)))
    add_face(bm, uv, col, [q001, q101, q111, q011], MAT_TURQUOISE, [ao_col(0.86)] * 4, Vector((0, 0, 1)))
    add_face(bm, uv, col, [q010, q110, q100, q000], MAT_TURQUOISE, [ao_col(0.76)] * 4, Vector((0, 0, -1)))

    # Cedar awning mounting beam & forged-iron diagonal brackets
    add_box(bm, uv, col, x0 - 0.06, x1 + 0.06, y_wall - 0.06, y_wall + 0.05, z_back - 0.09, z_back + 0.07, MAT_WOOD, ao_col(0.78), ao_col(0.94))
    n_br = 4 if (x1 - x0) > 4.0 else 2
    for i in range(n_br):
        bx = (x0 + 0.24) + (x1 - x0 - 0.48) * (i / max(1, n_br - 1))
        add_oriented_beam(
            bm, uv, col,
            Vector((bx, y_wall - 0.02, z_back - 0.62)),
            Vector((bx, y_front + 0.10, z_front - 0.08)),
            0.026, 0.026, MAT_IRON, ao_col(0.80), ao_col(0.94),
        )


def add_terracotta_urn(bm, uv, col, cx: float, cy: float, z0: float) -> None:
    """Chunky Southwestern terracotta plaza urn with sculpted matte sage agave rosette."""
    add_cylinder_axis(bm, uv, col, Vector((cx, cy, z0)), Vector((cx, cy, z0 + 0.14)), 0.16, 0.24, 8, MAT_TILE, ao_col(0.76, 0.05), ao_col(0.92))
    add_cylinder_axis(bm, uv, col, Vector((cx, cy, z0 + 0.14)), Vector((cx, cy, z0 + 0.44)), 0.24, 0.27, 8, MAT_TILE, ao_col(0.84), ao_col(0.98))
    add_cylinder_axis(bm, uv, col, Vector((cx, cy, z0 + 0.44)), Vector((cx, cy, z0 + 0.54)), 0.23, 0.29, 8, MAT_TILE, ao_col(0.86), ao_col(1.00))
    # Sculpted agave sword leaves (6 angled flared blades)
    for i in range(6):
        ang = i * math.tau / 6.0 + 0.2
        p_base = Vector((cx + math.cos(ang) * 0.05, cy + math.sin(ang) * 0.05, z0 + 0.50))
        p_tip = Vector((cx + math.cos(ang) * 0.30, cy + math.sin(ang) * 0.30, z0 + 0.84 + (i % 2) * 0.08))
        add_cylinder_axis(bm, uv, col, p_base, p_tip, 0.052, 0.014, 5, MAT_SAGE, ao_col(0.80, 0.04), ao_col(1.00))
    # Central agave spike
    add_cylinder_axis(bm, uv, col, Vector((cx, cy, z0 + 0.52)), Vector((cx, cy, z0 + 0.94)), 0.058, 0.016, 5, MAT_SAGE, ao_col(0.84), ao_col(1.00))


# ---------------------------------------------------------------------------
# Main model builder: pp_adobe_cantina (Pass 1 Draft / Blockout)
# ---------------------------------------------------------------------------


def build_adobe_cantina(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Core structural coordinates (Blender Z-up, front facade faces -Y)
    # Footprint target: ~9.2 m wide (X = -4.60 .. +4.60) x ~7.4 m deep (Y = -3.72 .. +3.65)
    # Height target: ~8.4 m above Z = 0.0; buried plinth down to Z = -1.60 m
    hx0, hx1 = -4.28, 4.28     # Main hall width = 8.56 m
    hy0, hy1 = -1.15, 3.30     # Main hall depth = 4.45 m
    py0 = -3.02                # Front colonnade arcade outer face
    py_in = -2.58              # Front colonnade arcade inner face (0.44 m thick adobe piers)

    z_deck = PLINTH_Z1         # +0.55 m porch deck & hall datum
    z_porch_top = 4.55         # Porch parapet top
    z_hall_roof = 5.15         # Main hall flat roof deck
    z_hall_parapet = 5.75      # Main hall side/rear parapet top

    # 1) Buried battered sandstone plinth (Z = -1.60 .. +0.55 m, closed bottom cap)
    add_frustum(
        bm, uv, col,
        -4.60, 4.60, -3.28, 3.60, FOOT_Z0,
        -4.42, 4.42, -3.10, 3.42, z_deck - 0.08,
        MAT_SANDSTONE, ao_col(0.68, 0.08), ao_col(0.92, 0.02),
    )
    # Chamfered sandstone porch deck & coping cap (Z = +0.47 .. +0.55 m)
    add_frustum(
        bm, uv, col,
        -4.46, 4.46, -3.14, 3.46, z_deck - 0.08,
        -4.40, 4.40, -3.08, 3.40, z_deck,
        MAT_SANDSTONE, ao_col(0.84, 0.03), ao_col(0.98),
    )
    # Two wide grounded front plaza entry steps (buried cleanly to Z = -1.60 m!)
    add_frustum(
        bm, uv, col,
        -1.92, 1.92, -3.52, -3.06, FOOT_Z0,
        -1.82, 1.82, -3.44, -3.06, 0.36,
        MAT_SANDSTONE, ao_col(0.68, 0.08), ao_col(0.96),
    )
    add_frustum(
        bm, uv, col,
        -1.44, 1.44, -3.72, -3.40, FOOT_Z0,
        -1.35, 1.35, -3.66, -3.40, 0.18,
        MAT_SANDSTONE, ao_col(0.66, 0.08), ao_col(0.94),
    )

    # 2) Main warm terracotta/adobe hall (Z = +0.55 .. +5.15 m) + perimeter parapet walls
    add_box(
        bm, uv, col,
        hx0, hx1, hy0, hy1,
        z_deck, z_hall_roof,
        MAT_ADOBE, ao_col(0.80, 0.06), ao_col(0.98, 0.0, 0.02),
    )
    # Perimeter parapet walls around flat roof (-X, +X, +Y)
    pt = 0.36
    add_box(bm, uv, col, hx0, hx0 + pt, hy0 + 0.30, hy1, z_hall_roof, z_hall_parapet, MAT_ADOBE, ao_col(0.90), ao_col(1.00, 0.0, 0.02))
    add_box(bm, uv, col, hx1 - pt, hx1, hy0 + 0.30, hy1, z_hall_roof, z_hall_parapet, MAT_ADOBE, ao_col(0.90), ao_col(1.00, 0.0, 0.02))
    add_box(bm, uv, col, hx0 + pt, hx1 - pt, hy1 - pt, hy1, z_hall_roof, z_hall_parapet, MAT_ADOBE, ao_col(0.90), ao_col(1.00, 0.0, 0.02))
    # Rounded terracotta tile parapet coping caps on side & rear walls
    add_frustum(bm, uv, col, hx0 - 0.04, hx0 + pt + 0.04, hy0 + 0.28, hy1 + 0.04, z_hall_parapet,
                hx0 + 0.02, hx0 + pt - 0.02, hy0 + 0.32, hy1 - 0.02, z_hall_parapet + 0.12, MAT_TILE, ao_col(0.88), ao_col(1.00))
    add_frustum(bm, uv, col, hx1 - pt - 0.04, hx1 + 0.04, hy0 + 0.28, hy1 + 0.04, z_hall_parapet,
                hx1 - pt + 0.02, hx1 - 0.02, hy0 + 0.32, hy1 - 0.02, z_hall_parapet + 0.12, MAT_TILE, ao_col(0.88), ao_col(1.00))
    add_frustum(bm, uv, col, hx0 - 0.04, hx1 + 0.04, hy1 - pt - 0.04, hy1 + 0.04, z_hall_parapet,
                hx0 + 0.02, hx1 - 0.02, hy1 - pt + 0.02, hy1 - 0.02, z_hall_parapet + 0.12, MAT_TILE, ao_col(0.88), ao_col(1.00))

    # Four sculpted battered adobe corner buttresses on the main hall
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            bx = hx0 if sx < 0 else hx1
            by = hy0 if sy < 0 else hy1
            if sy < 0:
                add_frustum(
                    bm, uv, col,
                    bx + (sx * 0.16 if sx < 0 else -0.34), bx + (0.34 if sx < 0 else sx * 0.16),
                    by - 0.10, by + 0.38, z_deck,
                    bx + (sx * 0.03 if sx < 0 else -0.30), bx + (0.30 if sx < 0 else sx * 0.03),
                    by - 0.02, by + 0.34, z_hall_parapet,
                    MAT_ADOBE_WARM, ao_col(0.80, 0.05), ao_col(0.98),
                )
            else:
                add_frustum(
                    bm, uv, col,
                    bx + (sx * 0.22 if sx < 0 else -0.36), bx + (0.36 if sx < 0 else sx * 0.22),
                    by - 0.36, by + 0.22, z_deck,
                    bx + (sx * 0.04 if sx < 0 else -0.30), bx + (0.30 if sx < 0 else sx * 0.04),
                    by - 0.30, by + 0.04, z_hall_parapet,
                    MAT_ADOBE_WARM, ao_col(0.80, 0.05), ao_col(0.98),
                )

    # 3) Stepped Mission Parapet Front Gable (Hero silhouette rising cleanly to Z = +8.40 m!)
    gy0, gy1 = hy0 - 0.02, hy0 + 0.44  # 0.46 m thick front parapet wall
    # Tier 1: Full-width upper parapet wall (Z = 5.10 .. 5.88 m)
    add_box(bm, uv, col, hx0, hx1, gy0, gy1, z_hall_roof - 0.05, 5.88, MAT_ADOBE, ao_col(0.88), ao_col(1.00, 0.0, 0.02))
    add_frustum(bm, uv, col, hx0 - 0.06, hx1 + 0.06, gy0 - 0.06, gy1 + 0.06, 5.88,
                hx0 - 0.01, hx1 + 0.01, gy0 - 0.01, gy1 + 0.01, 6.00, MAT_TILE, ao_col(0.88), ao_col(1.00))
    # Decorative sandy adobe frieze + turquoise cantina accent band across the upper front facade
    add_box(bm, uv, col, -3.55, 3.55, gy0 - 0.06, gy0 + 0.02, 4.92, 5.62, MAT_ADOBE_SAND, ao_col(0.88), ao_col(1.00))
    add_box(bm, uv, col, -3.40, 3.40, gy0 - 0.08, gy0 - 0.04, 5.02, 5.14, MAT_TURQUOISE, ao_col(0.86), ao_col(1.00))
    add_box(bm, uv, col, -3.40, 3.40, gy0 - 0.08, gy0 - 0.04, 5.42, 5.52, MAT_TURQUOISE, ao_col(0.86), ao_col(1.00))
    # Stylized geometric tile diamonds along the frieze
    for dx in (-2.50, -1.25, 0.0, 1.25, 2.50):
        add_box(bm, uv, col, dx - 0.14, dx + 0.14, gy0 - 0.09, gy0 - 0.04, 5.20, 5.36, MAT_TILE, ao_col(0.88), ao_col(1.00))

    # Tier 2: First stepped mission shoulder (X = -3.00 .. +3.00, Z = 5.88 .. 6.60 m)
    add_box(bm, uv, col, -3.00, 3.00, gy0, gy1, 5.88, 6.60, MAT_ADOBE, ao_col(0.90), ao_col(1.00, 0.0, 0.02))
    add_frustum(bm, uv, col, -3.08, 3.08, gy0 - 0.06, gy1 + 0.06, 6.60,
                -3.00, 3.00, gy0 - 0.01, gy1 + 0.01, 6.72, MAT_TILE, ao_col(0.88), ao_col(1.00))
    # Chamfered mission step pilasters flanking Tier 2
    for sx in (-1.0, 1.0):
        px0 = sx * 3.00 - (0.36 if sx < 0 else 0.0)
        px1 = sx * 3.00 + (0.0 if sx < 0 else 0.36)
        add_frustum(bm, uv, col, px0, px1, gy0 + 0.02, gy1 - 0.02, 5.88,
                    px0 + (0.14 if sx < 0 else 0.0), px1 - (0.0 if sx < 0 else 0.14), gy0 + 0.04, gy1 - 0.04, 6.38,
                    MAT_ADOBE_WARM, ao_col(0.88), ao_col(0.98))

    # Tier 3: Second mission step (X = -1.90 .. +1.90, Z = 6.60 .. 7.22 m)
    add_box(bm, uv, col, -1.90, 1.90, gy0, gy1, 6.60, 7.22, MAT_ADOBE, ao_col(0.92), ao_col(1.00, 0.0, 0.02))
    add_frustum(bm, uv, col, -1.98, 1.98, gy0 - 0.06, gy1 + 0.06, 7.22,
                -1.90, 1.90, gy0 - 0.01, gy1 + 0.01, 7.34, MAT_TILE, ao_col(0.88), ao_col(1.00))
    # Decorative turquoise-and-sand sun medallion centered on Tier 2/3
    add_cylinder_axis(bm, uv, col, Vector((0.0, gy0 - 0.07, 6.48)), Vector((0.0, gy0 + 0.02, 6.48)), 0.34, 0.34, 12, MAT_ADOBE_SAND, ao_col(0.90), ao_col(1.00))
    add_cylinder_axis(bm, uv, col, Vector((0.0, gy0 - 0.10, 6.48)), Vector((0.0, gy0 - 0.04, 6.48)), 0.22, 0.22, 12, MAT_TURQUOISE, ao_col(0.88), ao_col(1.00))

    # Tier 4: Pierced Mission Bell-Gable Crown (Espadaña, X = -1.08 .. +1.08, Z = 7.22 .. 8.40 m)
    # Left & right bell-niche piers (clear bell opening X = -0.46 .. +0.46)
    add_box(bm, uv, col, -1.08, -0.46, gy0, gy1, 7.22, 7.82, MAT_ADOBE, ao_col(0.92), ao_col(1.00))
    add_box(bm, uv, col, 0.46, 1.08, gy0, gy1, 7.22, 7.82, MAT_ADOBE, ao_col(0.92), ao_col(1.00))
    # Curved arched bell opening spandrel (Z = 7.72 .. 8.26 m)
    add_arch_spandrel_x(
        bm, uv, col,
        -0.46, 0.46, gy0, gy1,
        z_spring=7.72, z_top=8.26, arch_rise=0.34,
        segs=8, mat_idx=MAT_ADOBE,
        c_bot=ao_col(0.92), c_top=ao_col(1.00, 0.0, 0.02), c_soffit=ao_col(0.76, 0.06),
    )
    # Outer shoulders flanking the bell arch up to 8.26 m
    add_frustum(bm, uv, col, -1.08, -0.46, gy0, gy1, 7.82, -0.82, -0.46, gy0, gy1, 8.26, MAT_ADOBE, ao_col(0.94), ao_col(1.00))
    add_frustum(bm, uv, col, 0.46, 1.08, gy0, gy1, 7.82, 0.46, 0.82, gy0, gy1, 8.26, MAT_ADOBE, ao_col(0.94), ao_col(1.00))
    # Terracotta bell-crown coping peaking at Z = +8.40 m!
    add_frustum(bm, uv, col, -0.90, 0.90, gy0 - 0.06, gy1 + 0.06, 8.26,
                -0.64, 0.64, gy0 + 0.02, gy1 - 0.02, 8.40, MAT_TILE, ao_col(0.90), ao_col(1.00, 0.0, 0.02))
    # Cedar bell beam + sculpted matte-bronze mission bell inside the pierced arch
    bell_y = 0.5 * (gy0 + gy1)
    add_cylinder_axis(bm, uv, col, Vector((-0.52, bell_y, 7.80)), Vector((0.52, bell_y, 7.80)), 0.055, 0.055, 8, MAT_WOOD, ao_col(0.84), ao_col(0.96))
    add_cylinder_axis(bm, uv, col, Vector((0.0, bell_y, 7.42)), Vector((0.0, bell_y, 7.66)), 0.22, 0.13, 10, MAT_BRONZE, ao_col(0.84), ao_col(1.00))
    add_cylinder_axis(bm, uv, col, Vector((0.0, bell_y, 7.66)), Vector((0.0, bell_y, 7.77)), 0.13, 0.06, 10, MAT_BRONZE, ao_col(0.88), ao_col(1.00))
    add_ellipsoid(bm, uv, col, Vector((0.0, bell_y, 7.41)), 0.055, 0.055, 0.055, 6, 4, MAT_IRON, ao_col(0.80), ao_col(0.94))

    # 4) Deep Shaded Front Colonnade Porch (3 Rounded Adobe Arches + Side Return Arches)
    # 4 front arcade piers along Y = -3.02 .. -2.58 m
    piers_x = [
        (-4.28, -3.54),  # Outer left
        (-1.66, -1.08),  # Inner left
        (1.08, 1.66),    # Inner right
        (3.54, 4.28),    # Outer right
    ]
    z_spring = 2.46
    for px0, px1 in piers_x:
        # Chamfered sandstone pier plinth base (Z = 0.55 .. 0.86 m)
        add_frustum(bm, uv, col, px0 - 0.05, px1 + 0.05, py0 - 0.05, py_in + 0.05, z_deck,
                    px0 - 0.01, px1 + 0.01, py0 - 0.01, py_in + 0.01, z_deck + 0.31,
                    MAT_SANDSTONE, ao_col(0.82, 0.04), ao_col(0.96))
        # Main adobe arcade pier shaft (Z = 0.86 .. 2.46 m)
        add_box(bm, uv, col, px0, px1, py0, py_in, z_deck + 0.31, z_spring, MAT_ADOBE, ao_col(0.82, 0.05), ao_col(0.96))
        # Projecting sandy-adobe impost capital at arch springing line (Z = 2.38 .. 2.50 m)
        add_frustum(bm, uv, col, px0 - 0.04, px1 + 0.04, py0 - 0.04, py_in + 0.04, z_spring - 0.08,
                    px0 - 0.07, px1 + 0.07, py0 - 0.06, py_in + 0.06, z_spring + 0.04,
                    MAT_ADOBE_SAND, ao_col(0.84), ao_col(0.98))
        # Upper pier extension beside the arch spandrels up to z_porch_top
        add_box(bm, uv, col, px0, px1, py0, py_in, z_spring, z_porch_top, MAT_ADOBE, ao_col(0.86, 0.04), ao_col(0.98))

    # 3 Rounded Adobe Arches (Left, Center, Right)
    # Left bay: X = -3.54 .. -1.66 (span 1.88 m, rise 0.94 m -> crown Z = 3.40 m)
    add_arch_spandrel_x(
        bm, uv, col, -3.54, -1.66, py0, py_in,
        z_spring=z_spring, z_top=z_porch_top, arch_rise=0.94,
        segs=10, mat_idx=MAT_ADOBE,
        c_bot=ao_col(0.86, 0.04), c_top=ao_col(0.98), c_soffit=ao_col(0.70, 0.08),
    )
    # Center bay: X = -1.08 .. +1.08 (span 2.16 m, rise 1.06 m -> crown Z = 3.52 m)
    add_arch_spandrel_x(
        bm, uv, col, -1.08, 1.08, py0, py_in,
        z_spring=z_spring, z_top=z_porch_top, arch_rise=1.06,
        segs=12, mat_idx=MAT_ADOBE,
        c_bot=ao_col(0.86, 0.04), c_top=ao_col(0.98), c_soffit=ao_col(0.70, 0.08),
    )
    # Right bay: X = +1.66 .. +3.54 (span 1.88 m, rise 0.94 m -> crown Z = 3.40 m)
    add_arch_spandrel_x(
        bm, uv, col, 1.66, 3.54, py0, py_in,
        z_spring=z_spring, z_top=z_porch_top, arch_rise=0.94,
        segs=10, mat_idx=MAT_ADOBE,
        c_bot=ao_col(0.86, 0.04), c_top=ao_col(0.98), c_soffit=ao_col(0.70, 0.08),
    )

    # Side Return Arches on -X and +X ends of the colonnade porch (Y = -2.58 .. -1.15 m)
    for sx0, sx1 in [(hx0, hx0 + 0.44), (hx1 - 0.44, hx1)]:
        add_arch_spandrel_y(
            bm, uv, col, sx0, sx1, py_in, hy0,
            z_spring=2.56, z_top=z_porch_top, arch_rise=0.72,
            segs=8, mat_idx=MAT_ADOBE,
            c_bot=ao_col(0.86, 0.04), c_top=ao_col(0.98), c_soffit=ao_col(0.70, 0.08),
        )

    # Porch Roof Slab (Z = 3.92 .. 4.22 m) + exposed timber porch ceiling beams + terracotta parapet coping
    add_box(bm, uv, col, hx0 + 0.42, hx1 - 0.42, py_in - 0.02, hy0 + 0.02, 3.92, 4.22, MAT_ADOBE_SAND, ao_col(0.72, 0.08), ao_col(0.94))
    # Exposed interior porch cedar rafters running front-to-back underneath the porch ceiling
    for rx in (-3.25, -2.60, -1.95, -0.70, 0.0, 0.70, 1.95, 2.60, 3.25):
        add_cylinder_axis(bm, uv, col, Vector((rx, py_in + 0.02, 3.86)), Vector((rx, hy0 + 0.04, 3.86)), 0.075, 0.075, 8, MAT_WOOD, ao_col(0.74, 0.06), ao_col(0.88))
    # Porch parapet terracotta coping cap around front, left, and right
    add_frustum(bm, uv, col, hx0 - 0.05, hx1 + 0.05, py0 - 0.05, py_in + 0.05, z_porch_top,
                hx0 + 0.01, hx1 - 0.01, py0 + 0.01, py_in - 0.01, z_porch_top + 0.12, MAT_TILE, ao_col(0.88), ao_col(1.00))
    add_frustum(bm, uv, col, hx0 - 0.05, hx0 + 0.49, py_in, hy0 + 0.02, z_porch_top,
                hx0 + 0.01, hx0 + 0.43, py_in, hy0 + 0.02, z_porch_top + 0.12, MAT_TILE, ao_col(0.88), ao_col(1.00))
    add_frustum(bm, uv, col, hx1 - 0.49, hx1 + 0.05, py_in, hy0 + 0.02, z_porch_top,
                hx1 - 0.43, hx1 - 0.01, py_in, hy0 + 0.02, z_porch_top + 0.12, MAT_TILE, ao_col(0.88), ao_col(1.00))

    # 5) Vibrant Turquoise-and-Sand Striped Shade Awning across the Front Colonnade
    # Mounted high at Z = 4.46 -> 3.98 m (valance down to 3.80 m) so ALL 3 rounded arches stay 100% clear!
    add_striped_awning(
        bm, uv, col,
        x0=-4.12, x1=4.12,
        y_wall=py0 - 0.02, y_front=-3.74,
        z_back=4.46, z_front=3.98, valance_h=0.18,
        uv_repeats=1.6,
    )

    # 6) Hanging Wrought-Iron Amber Lantern (hero oversized centerpiece + two flanking arch lanterns)
    add_hanging_lantern(bm, uv, col, cx=0.0, cy=0.5 * (py0 + py_in), z_ceil=3.51, scale=1.08)
    add_hanging_lantern(bm, uv, col, cx=-2.60, cy=0.5 * (py0 + py_in), z_ceil=3.39, scale=0.78)
    add_hanging_lantern(bm, uv, col, cx=2.60, cy=0.5 * (py0 + py_in), z_ceil=3.39, scale=0.78)

    # 7) Outdoor Timber Café Tables & Benches under the Left & Right Porch Arches
    add_cafe_table_set(bm, uv, col, cx=-2.60, cy=-1.88, z_floor=z_deck)
    add_cafe_table_set(bm, uv, col, cx=2.60, cy=-1.88, z_floor=z_deck)

    # 8) Recessed Double Timber Doors on the Main Hall Front Wall (Y = -1.15 m)
    dx0, dx1 = -0.92, 0.92
    dz_top = 2.90
    # Deep projecting adobe surround jambs creating real recessed doorway depth
    add_box(bm, uv, col, dx0 - 0.22, dx0, hy0 - 0.18, hy0 + 0.02, z_deck, dz_top + 0.04, MAT_ADOBE_SAND, ao_col(0.78, 0.06), ao_col(0.94))
    add_box(bm, uv, col, dx1, dx1 + 0.22, hy0 - 0.18, hy0 + 0.02, z_deck, dz_top + 0.04, MAT_ADOBE_SAND, ao_col(0.78, 0.06), ao_col(0.94))
    # Heavy projecting Southwestern cedar door lintel
    add_box(bm, uv, col, dx0 - 0.36, dx1 + 0.36, hy0 - 0.24, hy0 + 0.02, dz_top - 0.02, dz_top + 0.22, MAT_WOOD, ao_col(0.76, 0.06), ao_col(0.94))
    # Recessed cedar threshold sill
    add_box(bm, uv, col, dx0 - 0.06, dx1 + 0.06, hy0 - 0.18, hy0 + 0.02, z_deck, z_deck + 0.06, MAT_SANDSTONE, ao_col(0.78), ao_col(0.94))
    # Double timber door leaves (left & right with center astragal gap)
    for lx0, lx1, sx in [(dx0 + 0.02, -0.02, -1.0), (0.02, dx1 - 0.02, 1.0)]:
        # Main dark cedar leaf
        add_box(bm, uv, col, lx0, lx1, hy0 - 0.07, hy0 + 0.02, z_deck + 0.06, dz_top - 0.02, MAT_WOOD_DARK, ao_col(0.76, 0.05), ao_col(0.92))
        # Raised lower recessed-panel framing rails & stiles
        add_box(bm, uv, col, lx0 + 0.10, lx1 - 0.10, hy0 - 0.10, hy0 - 0.05, z_deck + 0.22, 1.62, MAT_WOOD, ao_col(0.80), ao_col(0.94))
        # Upper warm amber-lit cantina door window pane + cross muntins
        add_box(bm, uv, col, lx0 + 0.16, lx1 - 0.16, hy0 - 0.095, hy0 - 0.05, 1.92, 2.64, MAT_AMBER, ao_col(0.88), ao_col(1.00))
        lm = 0.5 * (lx0 + lx1)
        add_box(bm, uv, col, lm - 0.022, lm + 0.022, hy0 - 0.11, hy0 - 0.06, 1.90, 2.66, MAT_WOOD, ao_col(0.82), ao_col(0.95))
        add_box(bm, uv, col, lx0 + 0.14, lx1 - 0.14, hy0 - 0.11, hy0 - 0.06, 2.26, 2.30, MAT_WOOD, ao_col(0.82), ao_col(0.95))
        # Forged wrought-iron strap hinges & ring handle
        hx_hinge = lx0 + 0.02 if sx < 0 else lx1 - 0.34
        for hz in (1.02, 2.48):
            add_box(bm, uv, col, hx_hinge, hx_hinge + 0.32, hy0 - 0.115, hy0 - 0.06, hz - 0.032, hz + 0.032, MAT_IRON, ao_col(0.78), ao_col(0.94))
        # Ring pull near center stile
        rx_pull = -0.14 if sx < 0 else 0.14
        add_box(bm, uv, col, rx_pull - 0.035, rx_pull + 0.035, hy0 - 0.135, hy0 - 0.06, 1.56, 1.72, MAT_IRON, ao_col(0.80), ao_col(0.96))

    # Flanking recessed cantina windows under the porch
    add_adobe_window(bm, uv, col, "front", hy0, -2.60, 2.02, 1.12, 1.16, shutters=True)
    add_adobe_window(bm, uv, col, "front", hy0, 2.60, 2.02, 1.12, 1.16, shutters=True)

    # 9) Projecting Cedar Vigas (signature Southwestern timber roof beams on all elevations!)
    # Main hall side walls (-X and +X, projecting 0.32 m to X = +-4.60 m at Z = 5.02 m)
    for vy in (-0.65, 0.25, 1.15, 2.05, 2.85):
        add_cylinder_axis(bm, uv, col, Vector((hx0 - 0.32, vy, 5.02)), Vector((hx0 + 0.06, vy, 5.02)), 0.085, 0.095, 8, MAT_WOOD, ao_col(0.78, 0.05), ao_col(0.95))
        add_cylinder_axis(bm, uv, col, Vector((hx1 - 0.06, vy, 5.02)), Vector((hx1 + 0.32, vy, 5.02)), 0.095, 0.085, 8, MAT_WOOD, ao_col(0.78, 0.05), ao_col(0.95))
    # Front hall upper wall vigas above porch roof (Z = 4.82 m, projecting forward from hy0)
    for vx in (-3.65, -2.75, -1.85, -0.95, 0.0, 0.95, 1.85, 2.75, 3.65):
        add_cylinder_axis(bm, uv, col, Vector((vx, hy0 - 0.34, 4.78)), Vector((vx, hy0 + 0.06, 4.78)), 0.078, 0.088, 8, MAT_WOOD, ao_col(0.78, 0.05), ao_col(0.95))
    # Rear wall (+Y) vigas (Z = 5.02 m, projecting to Y = +3.64 m)
    for vx in (-3.50, -2.50, -1.50, -0.50, 0.50, 1.50, 2.50, 3.50):
        add_cylinder_axis(bm, uv, col, Vector((vx, hy1 - 0.06, 5.02)), Vector((vx, hy1 + 0.34, 5.02)), 0.092, 0.082, 8, MAT_WOOD, ao_col(0.78, 0.05), ao_col(0.95))
    # Porch side-wall vigas (-X and +X at Z = 4.10 m)
    for vy in (-2.55, -1.88, -1.25):
        add_cylinder_axis(bm, uv, col, Vector((hx0 - 0.30, vy, 4.10)), Vector((hx0 + 0.06, vy, 4.10)), 0.075, 0.085, 8, MAT_WOOD, ao_col(0.78, 0.05), ao_col(0.95))
        add_cylinder_axis(bm, uv, col, Vector((hx1 - 0.06, vy, 4.10)), Vector((hx1 + 0.30, vy, 4.10)), 0.085, 0.075, 8, MAT_WOOD, ao_col(0.78, 0.05), ao_col(0.95))

    # 10) Side & Rear Corner-Cantina Elevations + Adobe Kiva Chimney + Plaza Urns
    # Left (-X) corner street windows
    add_adobe_window(bm, uv, col, "left", hx0, 1.15, 2.02, 1.56, 1.18, shutters=True)
    add_adobe_window(bm, uv, col, "left", hx0, 1.15, 3.92, 1.05, 0.86, shutters=False)
    # Right (+X) side windows
    add_adobe_window(bm, uv, col, "right", hx1, 1.15, 2.02, 1.32, 1.14, shutters=True)
    add_adobe_window(bm, uv, col, "right", hx1, 1.15, 3.92, 1.00, 0.84, shutters=False)
    # Rear (+Y) windows & timber service door
    add_adobe_window(bm, uv, col, "back", hy1, -2.25, 2.05, 1.18, 1.12, shutters=True)
    add_adobe_window(bm, uv, col, "back", hy1, 2.25, 2.05, 1.18, 1.12, shutters=True)
    add_box(bm, uv, col, -0.58, 0.58, hy1 - 0.02, hy1 + 0.08, z_deck, 2.65, MAT_WOOD_DARK, ao_col(0.78), ao_col(0.92))
    add_box(bm, uv, col, -0.78, 0.78, hy1 - 0.02, hy1 + 0.16, 2.62, 2.82, MAT_WOOD, ao_col(0.80), ao_col(0.95))

    # Tapered adobe kiva-style chimney stack on rear-right roof (asymmetric silhouette balance!)
    ch_x, ch_y = 3.05, 2.25
    add_frustum(bm, uv, col, ch_x - 0.54, ch_x + 0.54, ch_y - 0.54, ch_y + 0.54, z_hall_roof - 0.05,
                ch_x - 0.36, ch_x + 0.36, ch_y - 0.36, ch_y + 0.36, 6.72, MAT_ADOBE_WARM, ao_col(0.86), ao_col(0.98))
    add_frustum(bm, uv, col, ch_x - 0.42, ch_x + 0.42, ch_y - 0.42, ch_y + 0.42, 6.72,
                ch_x - 0.34, ch_x + 0.34, ch_y - 0.34, ch_y + 0.34, 6.86, MAT_TILE, ao_col(0.88), ao_col(1.00))
    add_cylinder_axis(bm, uv, col, Vector((ch_x, ch_y, 6.84)), Vector((ch_x, ch_y, 7.12)), 0.16, 0.14, 8, MAT_TILE, ao_col(0.88), ao_col(1.00))

    # Twin terracotta agave urns framing the front entry steps on the step cheeks (keeping side arches open!)
    add_terracotta_urn(bm, uv, col, cx=-1.52, cy=-3.25, z0=0.36)
    add_terracotta_urn(bm, uv, col, cx=1.52, cy=-3.25, z0=0.36)

    # Do NOT call global bmesh.ops.recalc_face_normals(bm, faces=bm.faces)!
    # Every face is already strictly wound outward by add_face and verified on export.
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
        "sandstone": "adobe_cantina_sandstone.png",
        "awning": "adobe_cantina_awning.png",
        "wood": "adobe_cantina_wood.png",
        "tile": "adobe_cantina_tile.png",
        "adobe": "adobe_cantina_adobe.png",
    }
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        chosen = "adobe_cantina_adobe.png"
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
        assert u.startswith("../textures/adobe_cantina_"), f"unexpected image URI: {u}"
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
    }


# ---------------------------------------------------------------------------
# Fast 3-quarter Pass 1 draft Cycles preview (from -Y looking +Y, 800x600)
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
    """Fast 800x600 3-quarter Cycles preview from -Y looking +Y with desert ground datum."""
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_draft.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    dup = obj.copy()
    dup.name = "cantina_draft_hero"
    dup.location = (0.0, 0.0, 0.0)
    dup.rotation_euler = (0.0, 0.0, 0.0)
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)

    # Desert sand Z = 0.0 datum plane (translucent slightly so buried plinth is hinted, or opaque plaza floor)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (34.0, 34.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("DesertPlazaSand", hex_lin_rgba(0xC99B6E), alpha=0.88))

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
        bg.inputs[0].default_value = hex_lin_rgba(0x9BB8CE)  # Pale desert sky
        bg.inputs[1].default_value = 0.90

    # Warm desert daylight sun from front-left-high
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.85
    sun.data.color = (1.0, 0.94, 0.84)
    sun.rotation_euler = (math.radians(44), 0.0, math.radians(-34))

    # Cool desert sky fill on shadow side
    bpy.ops.object.light_add(type="AREA", location=(14.0, -18.0, 9.0))
    fill = bpy.context.active_object
    fill.data.energy = 850.0
    fill.data.size = 18.0
    fill.data.color = (0.82, 0.90, 1.0)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(32))

    # Perspective 3-quarter camera from -Y looking +Y (slight -X offset to showcase corner cantina)
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 38.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 150.0
    _aim_camera(cam, Vector((-10.8, -16.8, 5.4)), Vector((0.0, -0.4, 3.65)))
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

    bpy.data.objects.remove(dup, do_unlink=True)
    bpy.data.objects.remove(gplane, do_unlink=True)
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_paths = generate_textures()
    mats = make_materials(tex_paths)
    obj = build_adobe_cantina(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_draft_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_adobe_cantina Pass 1 Draft Summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Preview:         {preview_path}")
    print(f"Textures:        {', '.join(stats['textures'])}")
    print(f"Facing:          Blender -Y -> glTF +Z")
    print(f"AABB min:        X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m (glTF Y-up)")
    print(f"AABB max:        X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m (glTF Y-up)")
    print(f"Size:            W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried plinth:   glTF Y = {mn[1]:.3f} m (target -1.600 m)")
    print(f"Triangles:       {stats['tris']}")
    print(f"Closed shells:   {stats['closed_shells']} (inverted: {stats['inverted_shells']})")
    print(f"Materials:       {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"Min COLOR_0 lin: {stats['min_color0_lin']:.4f} (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
