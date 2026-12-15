# SPDX-License-Identifier: CC0-1.0
"""Pass 1 (Draft / Blockout) for `pp_adobe_house_1` (Arroyo Oasis Town Southwestern Adobe Townhouse).

Authors a stylized Southwestern adobe townhouse for the Redrock Caldera desert course
in Blender 5.3 matching the Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`)
and Blender-to-Godot contract (`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Front facade faces Blender `-Y` (glTF `+Z`).
- Footprint: ~7.8 m wide (X) x ~6.8 m deep (Y), ~7.2 m tall above Z = 0.0.
- Stepped warm sand/terracotta Southwestern adobe townhouse with flat recessed roof
  terrace & rounded parapet walls, projecting weathered cedar roof vigas (beams),
  deep recessed arched wooden doorway + lintel, deep-set turquoise-shuttered windows
  with wooden sills, bold terracotta-and-cream striped fabric shade awning over the
  front porch, and terracotta rooftop chimney.
- Buried battered sandstone plinth from Z = +0.55 m down to Z = -1.60 m (closed
  bottom cap) for clean slope grounding (`origin_at_base: false`, `lift_m: 0.0`).
- Clean matte palette textures (`adobe_house_1_*.png`) with sRGB luminance strictly
  in 0.18..0.88, roughness = 0.96, metallic = 0.0, specularFactor = 0.0,
  doubleSided = false, linear COLOR_0 >= 0.27.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_adobe_house_1.py"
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

ASSET_ID = "pp_adobe_house_1"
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
    """Smooth sRGB AO vertex colour kept >= 0.64 sRGB (linear >= 0.36 >= 0.27).

    `cool` adds travel-poster cool desert-indigo shadow tint; `warm` adds sunlit warmth.
    """
    v = max(0.64, min(1.0, v))
    return (
        clamp01(v - cool * 0.055 + warm * 0.025),
        clamp01(v - cool * 0.025 + warm * 0.010),
        clamp01(v + cool * 0.045 - warm * 0.020),
        1.0,
    )


# ---------------------------------------------------------------------------
# Seamless 512x512 matte procedural textures (adobe_house_1_*.png)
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


def _h_blk(c_arr, r_arr, seed: float):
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
    """Generate five clean 512x512 matte desert travel-poster textures."""
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float64)
    u, v = np.meshgrid(lin, lin)

    # 1) adobe_house_1_plaster.png — Warm sunlit desert sand-adobe plaster (#DEB487)
    n_broad = _fbm_grid(u, v, 3, 3, 3, 11.4)
    n_trowel = _fbm_grid(u, v, 7, 5, 2, 27.9)
    tone = 0.96 + 0.06 * (n_broad - 0.5) + 0.03 * (n_trowel - 0.5)
    warm_shift = (n_broad - 0.5) * 0.025
    bp = hex_srgb(0xDEB487)
    plaster_rgb = np.stack([
        np.clip(bp[0] * tone + warm_shift, 0.20, 0.88),
        np.clip(bp[1] * tone + warm_shift * 0.45, 0.20, 0.86),
        np.clip(bp[2] * tone - warm_shift * 0.30, 0.18, 0.82),
    ], axis=-1)
    p_plaster = _save_png("adobe_house_1_plaster.png", plaster_rgb)

    # 2) adobe_house_1_stone.png — Bedded Southwestern desert sandstone plinth (#B67E53)
    rows = 5
    cols = 4
    wob_v = (_fbm_grid(u, v, 4, 4, 2, 4.1) - 0.5) * 0.012
    vv = (v + wob_v) % 1.0
    row = np.floor(vv * rows).astype(np.int32) % rows
    v_loc = (vv * rows) % 1.0
    row_off = ((row % 2) * 0.5 + (row == 3) * 0.22) / cols
    u_shift = (u + row_off) % 1.0
    col = np.floor(u_shift * cols).astype(np.int32) % cols
    u_loc = (u_shift * cols) % 1.0

    b_tone = 0.90 + 0.16 * _h_blk(col, row, 5.2)
    b_warm = (_h_blk(col + 7, row + 13, 8.9) - 0.5) * 0.045
    strata = 0.96 + 0.07 * np.sin((v * 18.0 + _fbm_grid(u, v, 4, 4, 2, 16.3) * 1.6) * math.tau)
    bevel = 1.0 + 0.05 * np.clip((v_loc - 0.82) / 0.14, 0.0, 1.0) - 0.06 * np.clip((0.15 - v_loc) / 0.12, 0.0, 1.0)

    edge_v = np.minimum(v_loc, 1.0 - v_loc)
    edge_u = np.minimum(u_loc, 1.0 - u_loc) * (rows / cols)
    mortar_w = 0.052
    m_fac = np.minimum(np.clip(edge_v / mortar_w, 0.0, 1.0), np.clip(edge_u / mortar_w, 0.0, 1.0))
    m_sm = m_fac * m_fac * (3.0 - 2.0 * m_fac)

    bs = hex_srgb(0xB88054)
    mr = hex_srgb(0x6D544A)  # cool canyon-shadow mortar
    sr = (bs[0] + b_warm) * b_tone * strata * bevel
    sg = (bs[1] + b_warm * 0.45) * b_tone * strata * bevel
    sb = (bs[2] - b_warm * 0.25) * b_tone * strata * bevel
    stone_rgb = np.stack([
        mr[0] + (sr - mr[0]) * m_sm,
        mr[1] + (sg - mr[1]) * m_sm,
        mr[2] + (sb - mr[2]) * m_sm,
    ], axis=-1)
    p_stone = _save_png("adobe_house_1_stone.png", stone_rgb)

    # 3) adobe_house_1_wood.png — Weathered sun-warmed desert cedar timber (#876045)
    planks = 4
    p_idx = np.floor(u * planks).astype(np.int32) % planks
    pu = (u * planks) % 1.0
    p_tone = 0.92 + 0.13 * _h_blk(p_idx, np.zeros_like(p_idx), 14.3)
    warp = (_fbm_grid(u, v, 5, 3, 2, 33.7) - 0.5) * 0.12
    grain = 0.93 + 0.09 * _fbm_grid(u, v, 14, 3, 3, 51.2) + 0.03 * np.sin((u * 22.0 + warp * 10.0) * math.tau)
    seam_d = np.minimum(pu, 1.0 - pu)
    seam = 0.78 + 0.22 * np.clip(seam_d / 0.036, 0.0, 1.0)
    bw = hex_srgb(0x886146)
    wood_rgb = np.stack([
        bw[0] * p_tone * grain * seam,
        bw[1] * p_tone * grain * seam,
        bw[2] * p_tone * grain * seam,
    ], axis=-1)
    p_wood = _save_png("adobe_house_1_wood.png", wood_rgb)

    # 4) adobe_house_1_terracotta.png — Warm baked Southwestern terracotta clay (#BE6342)
    t_broad = _fbm_grid(u, v, 4, 4, 3, 62.5)
    t_band = 0.97 + 0.04 * np.sin(v * 8.0 * math.tau)
    t_tone = (0.94 + 0.10 * t_broad) * t_band
    bt = hex_srgb(0xBF6444)
    tc_rgb = np.stack([
        np.clip(bt[0] * t_tone, 0.20, 0.86),
        np.clip(bt[1] * t_tone, 0.18, 0.80),
        np.clip(bt[2] * t_tone, 0.16, 0.74),
    ], axis=-1)
    p_terracotta = _save_png("adobe_house_1_terracotta.png", tc_rgb)

    # 5) adobe_house_1_awning.png — Bold terracotta (#C4563A) & warm desert cream (#E5D6BE) stripes
    stripes = 8
    su = (u * stripes) % 1.0
    s_idx = np.floor(u * stripes).astype(np.int32) % stripes
    is_tc = (s_idx % 2 == 0).astype(np.float64)

    cloth_n = (_fbm_grid(u, v, 8, 8, 2, 88.1) - 0.5) * 0.028
    stitch_d = np.minimum(su, 1.0 - su)
    stitch = 0.93 + 0.07 * np.clip(stitch_d / 0.035, 0.0, 1.0)

    c_tc = hex_srgb(0xC4563A)
    c_cr = (0.855, 0.812, 0.735)  # warm desert cream safely <= 0.86 luma
    ar = (c_tc[0] * is_tc + c_cr[0] * (1.0 - is_tc)) * stitch + cloth_n
    ag = (c_tc[1] * is_tc + c_cr[1] * (1.0 - is_tc)) * stitch + cloth_n * 0.9
    ab = (c_tc[2] * is_tc + c_cr[2] * (1.0 - is_tc)) * stitch + cloth_n * 0.8
    awning_rgb = np.stack([ar, ag, ab], axis=-1)
    p_awning = _save_png("adobe_house_1_awning.png", awning_rgb)

    return {
        "plaster": p_plaster,
        "stone": p_stone,
        "wood": p_wood,
        "terracotta": p_terracotta,
        "awning": p_awning,
    }


# ---------------------------------------------------------------------------
# Materials (all opaque matte PBR, roughness=0.96, metallic=0.0, spec=0.0)
# ---------------------------------------------------------------------------

MAT_PLASTER = 0       # Warm sunlit desert sand-adobe plaster
MAT_PLASTER_WARM = 1  # Stepped upper-block warm terracotta-blush adobe plaster
MAT_STONE = 2         # Buried battered sandstone plinth
MAT_WOOD = 3          # Weathered cedar vigas, lintels, sills, posts, ladder
MAT_WOOD_DARK = 4     # Recessed planked arched wooden door
MAT_TERRACOTTA = 5    # Rooftop chimney, terrace coping, flue pot
MAT_AWNING = 6        # Terracotta & cream striped shade awning
MAT_TURQUOISE = 7     # Iconic desert turquoise wooden shutters
MAT_GLASS = 8         # Deep-set cool indigo-slate shadowed window glass
MAT_IRON = 9          # Wrought-iron door straps, ring handle, awning tie-rods

MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("AdobePlaster", "plaster", None),
    ("AdobeTerracottaWash", "plaster", 0xF0C2A4),  # warmer terracotta-sand wash for upper stepped block
    ("SandstonePlinth", "stone", None),
    ("CedarWood", "wood", None),
    ("CedarDoorDark", "wood", 0xC4A088),
    ("TerracottaClay", "terracotta", None),
    ("AwningStriped", "awning", None),
    ("ShutterTurquoise", None, 0x3E9A9E),
    ("WindowIndigo", None, 0x4A5E75),
    ("WroughtIron", None, 0x3A4352),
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
# Outward-wound BMesh geometry helpers (strictly closed manifold sub-shells)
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
        su, sv = 1.0 / 2.10, 1.0 / 1.45
    elif mat_idx in (MAT_WOOD, MAT_WOOD_DARK):
        su, sv = 0.62, 0.62
    elif mat_idx == MAT_TERRACOTTA:
        su, sv = 0.48, 0.48
    else:
        su, sv = 0.34, 0.34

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
    bm, uv, col,
    x0: float, x1: float, y0: float, y1: float, z0: float, z1: float,
    mat_idx: int, c_bot=None, c_top=None,
) -> None:
    assert x0 < x1 and y0 < y1 and z0 < z1, f"invalid box: ({x0},{x1}) ({y0},{y1}) ({z0},{z1})"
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
    bm, uv, col,
    bx0: float, bx1: float, by0: float, by1: float, z0: float,
    tx0: float, tx1: float, ty0: float, ty1: float, z1: float,
    mat_idx: int, c_bot, c_top,
) -> None:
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


def add_chamfered_battered_block(
    bm, uv, col,
    bx0: float, bx1: float, by0: float, by1: float, z0: float,
    tx0: float, tx1: float, ty0: float, ty1: float, z1: float,
    chamfer: float, mat_idx: int, c_bot, c_top,
) -> None:
    """Closed softly-chamfered battered adobe mass (8-sided plan) with outward winding."""
    def ring(x0: float, x1: float, y0: float, y1: float, z: float, ch: float) -> list[Vector]:
        return [
            Vector((x0 + ch, y0, z)),
            Vector((x1 - ch, y0, z)),
            Vector((x1, y0 + ch, z)),
            Vector((x1, y1 - ch, z)),
            Vector((x1 - ch, y1, z)),
            Vector((x0 + ch, y1, z)),
            Vector((x0, y1 - ch, z)),
            Vector((x0, y0 + ch, z)),
        ]

    rb = ring(bx0, bx1, by0, by1, z0, chamfer)
    rt = ring(tx0, tx1, ty0, ty1, z1, chamfer)
    cx = 0.25 * (bx0 + bx1 + tx0 + tx1)
    cy = 0.25 * (by0 + by1 + ty0 + ty1)
    n = len(rb)
    for i in range(n):
        j = (i + 1) % n
        mid = (rb[i] + rb[j] + rt[j] + rt[i]) * 0.25
        exp = Vector((mid.x - cx, mid.y - cy, 0.0)).normalized()
        add_face(bm, uv, col, [rb[i], rb[j], rt[j], rt[i]], mat_idx, [c_bot, c_bot, c_top, c_top], exp)
    add_face(bm, uv, col, rt, mat_idx, [c_top] * n, Vector((0, 0, 1)))
    add_face(bm, uv, col, list(reversed(rb)), mat_idx, [c_bot] * n, Vector((0, 0, -1)))


def add_rounded_parapet_ring(
    bm, uv, col,
    x0: float, x1: float, y0: float, y1: float,
    wall_t: float, z0: float, z1: float,
    mat_idx: int, c_bot, c_top,
) -> None:
    """Continuous closed mitered Southwestern adobe parapet ring with gently battered
    sides and softly rounded adobe crest (zero corner notches or seams!)."""
    assert x1 - x0 > 2.2 * wall_t and y1 - y0 > 2.2 * wall_t and z1 > z0
    r_h = min(0.15, (z1 - z0) * 0.30)
    z_sh = z1 - r_h
    t_mid = wall_t * 0.84
    t_top = wall_t * 0.42
    off_in = (wall_t - t_mid) * 0.5
    off_top = (wall_t - t_top) * 0.5

    # Closed loop of 6 offset/z profile rings: (inset_outer, inset_inner_from_outer, z)
    # Parameterised as distance inward from outer wall edge (o_d) and Z:
    # CCW order around the tube cross-section when walking CCW around the building!
    # Profile points (d_from_outer_edge, z):
    prof = [
        (0.0, z0),              # 0: outer bottom
        (0.0 + off_in, z_sh),   # 1: outer shoulder
        (0.0 + off_top, z1),    # 2: outer crest
        (wall_t - off_top, z1), # 3: inner crest
        (wall_t - off_in, z_sh),# 4: inner shoulder
        (wall_t, z0),           # 5: inner bottom
    ]

    def col_for_z(zz: float):
        t = clamp01((zz - z0) / max(1e-5, z1 - z0))
        return tuple(c_bot[k] + (c_top[k] - c_bot[k]) * t for k in range(4))

    p_cols = [col_for_z(zz) for (_, zz) in prof]

    # 4 outer corners in CCW order (looking down from +Z)
    corners = [
        (x0, y0, 1.0, 1.0),   # front-left  -> inward is (+X, +Y)
        (x1, y0, -1.0, 1.0),  # front-right -> inward is (-X, +Y)
        (x1, y1, -1.0, -1.0), # back-right  -> inward is (-X, -Y)
        (x0, y1, 1.0, -1.0),  # back-left   -> inward is (+X, -Y)
    ]

    rings: list[list[Vector]] = []
    for cx, cy, sx, sy in corners:
        rings.append([Vector((cx + sx * d, cy + sy * d, zz)) for (d, zz) in prof])

    n_p = len(prof)
    for ci in range(4):
        cj = (ci + 1) % 4
        # Segment outward horizontal normal (perpendicular to edge ci->cj)
        seg_normals = [
            Vector((0.0, -1.0, 0.0)),  # front (-Y)
            Vector((1.0, 0.0, 0.0)),   # right (+X)
            Vector((0.0, 1.0, 0.0)),   # back  (+Y)
            Vector((-1.0, 0.0, 0.0)),  # left  (-X)
        ]
        n_out = seg_normals[ci]
        r_a = rings[ci]
        r_b = rings[cj]
        for pi in range(n_p):
            pj = (pi + 1) % n_p
            # Tangent in (d, z) plane going pi -> pj
            dd = prof[pj][0] - prof[pi][0]
            dz = prof[pj][1] - prof[pi][1]
            # Outward normal in (d_inward, z): since outer edge is d=0, going up (+dz)
            # faces outward (-d, i.e. +n_out), and going inward (+dd) on top faces +Z!
            exp = n_out * dz + Vector((0.0, 0.0, dd))
            if exp.length < 1e-6:
                exp = n_out
            else:
                exp = exp.normalized()
            add_face(
                bm, uv, col,
                [r_a[pi], r_b[pi], r_b[pj], r_a[pj]],
                mat_idx,
                [p_cols[pi], p_cols[pi], p_cols[pj], p_cols[pj]],
                exp,
            )


def add_corner_buttress(
    bm, uv, col,
    cx: float, cy: float, sx: float, sy: float,
    z0: float, z1: float, mat_idx: int,
) -> None:
    """Smoothly tapered Santa Fe adobe corner buttress whose top blends cleanly into the wall."""
    # Bottom footprint projects outward by (sx*0.24, sy*0.24); top tucks flush inside the corner!
    bx0 = min(cx - sx * 0.22, cx + sx * 0.28)
    bx1 = max(cx - sx * 0.22, cx + sx * 0.28)
    by0 = min(cy - sy * 0.22, cy + sy * 0.28)
    by1 = max(cy - sy * 0.22, cy + sy * 0.28)

    tx0 = min(cx - sx * 0.18, cx + sx * 0.02)
    tx1 = max(cx - sx * 0.18, cx + sx * 0.02)
    ty0 = min(cy - sy * 0.18, cy + sy * 0.02)
    ty1 = max(cy - sy * 0.18, cy + sy * 0.02)

    add_frustum(
        bm, uv, col,
        bx0, bx1, by0, by1, z0,
        tx0, tx1, ty0, ty1, z1,
        mat_idx, ao_col(0.80, 0.09), ao_col(0.96, 0.0, 0.02),
    )


def add_cylinder_between(
    bm, uv, col,
    a: Vector, b: Vector, r0: float, r1: float, segs: int,
    mat_idx: int, c_a, c_b,
) -> None:
    """Closed tapered cylinder (vigas, ladder poles, rungs, chimney flue)."""
    axis = b - a
    if axis.length < 1e-6:
        return
    fwd = axis.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u_vec = fwd.cross(ref).normalized()
    v_vec = fwd.cross(u_vec).normalized()

    ra = [
        a + (u_vec * math.cos(i * math.tau / segs) + v_vec * math.sin(i * math.tau / segs)) * r0
        for i in range(segs)
    ]
    rb = [
        b + (u_vec * math.cos(i * math.tau / segs) + v_vec * math.sin(i * math.tau / segs)) * r1
        for i in range(segs)
    ]
    for i in range(segs):
        j = (i + 1) % segs
        ang = (i + 0.5) * math.tau / segs
        exp = (u_vec * math.cos(ang) + v_vec * math.sin(ang)).normalized()
        add_face(bm, uv, col, [ra[i], ra[j], rb[j], rb[i]], mat_idx, [c_a, c_a, c_b, c_b], exp)
    add_face(bm, uv, col, list(reversed(ra)), mat_idx, [c_a] * segs, -fwd)
    add_face(bm, uv, col, rb, mat_idx, [c_b] * segs, fwd)


def add_oriented_beam(
    bm, uv, col,
    a: Vector, b: Vector, half_w: float, half_h: float,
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
    sides = [
        ([r0[0], r0[1], r1[1], r1[0]], -up, [c_bot] * 4),
        ([r0[1], r0[2], r1[2], r1[1]], right, [c_bot, c_top, c_top, c_bot]),
        ([r0[2], r0[3], r1[3], r1[2]], up, [c_top] * 4),
        ([r0[3], r0[0], r1[0], r1[3]], -right, [c_top, c_bot, c_bot, c_top]),
    ]
    for pts, exp, cols in sides:
        add_face(bm, uv, col, pts, mat_idx, cols, exp)
    add_face(bm, uv, col, [r0[3], r0[2], r0[1], r0[0]], mat_idx, [c_bot] * 4, -fwd)
    add_face(bm, uv, col, [r1[0], r1[1], r1[2], r1[3]], mat_idx, [c_top] * 4, fwd)


# ---------------------------------------------------------------------------
# Architectural sub-assemblies (Southwestern adobe grammar)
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
    plaster_mat: int = MAT_PLASTER,
) -> None:
    """Deep-set Southwestern adobe window with thick recessed surround, heavy cedar
    sill & projecting lintel, cool-indigo glass pane, wooden mullions, and turquoise shutters."""
    hw, hh = w * 0.5, h * 0.5
    u0, u1 = uc - hw, uc + hw
    z0, z1 = zc - hh, zc + hh

    # Deep adobe outer reveal / thick sculpted surround frame (projects +0.20 m from wall)
    rev_w = 0.14
    _wall_box(bm, uv, col, face_side, wall_coord, u0 - rev_w, u0, z0 - 0.04, z1 + 0.04, -0.08, 0.19, plaster_mat, ao_col(0.84, 0.08), ao_col(0.95, 0.02))
    _wall_box(bm, uv, col, face_side, wall_coord, u1, u1 + rev_w, z0 - 0.04, z1 + 0.04, -0.08, 0.19, plaster_mat, ao_col(0.84, 0.08), ao_col(0.95, 0.02))
    _wall_box(bm, uv, col, face_side, wall_coord, u0 - rev_w, u1 + rev_w, z1, z1 + 0.12, -0.08, 0.19, plaster_mat, ao_col(0.80, 0.10), ao_col(0.94, 0.02))

    # Recessed shadowed cool-indigo glass pane set well inside the deep niche
    _wall_box(bm, uv, col, face_side, wall_coord, u0 - 0.01, u1 + 0.01, z0 + 0.02, z1 + 0.01, -0.04, 0.03, MAT_GLASS, ao_col(0.76, 0.12), ao_col(0.94, 0.04))

    # Inner recessed timber sash frame & cross muntins
    ft = 0.065
    _wall_box(bm, uv, col, face_side, wall_coord, u0, u0 + ft, z0 + 0.02, z1, 0.02, 0.09, MAT_WOOD, ao_col(0.80, 0.08), ao_col(0.94))
    _wall_box(bm, uv, col, face_side, wall_coord, u1 - ft, u1, z0 + 0.02, z1, 0.02, 0.09, MAT_WOOD, ao_col(0.80, 0.08), ao_col(0.94))
    _wall_box(bm, uv, col, face_side, wall_coord, uc - 0.026, uc + 0.026, z0 + 0.03, z1 - 0.02, 0.025, 0.08, MAT_WOOD, ao_col(0.82, 0.06), ao_col(0.95))
    _wall_box(bm, uv, col, face_side, wall_coord, u0 + 0.03, u1 - 0.03, zc - 0.026, zc + 0.026, 0.025, 0.08, MAT_WOOD, ao_col(0.82, 0.06), ao_col(0.95))

    # Heavy projecting weathered cedar sill & Pueblo timber lintel beam!
    _wall_box(bm, uv, col, face_side, wall_coord, u0 - 0.20, u1 + 0.20, z0 - 0.10, z0 + 0.03, -0.06, 0.27, MAT_WOOD, ao_col(0.76, 0.09), ao_col(0.97, 0.0, 0.02))
    _wall_box(bm, uv, col, face_side, wall_coord, u0 - 0.28, u1 + 0.28, z1 + 0.08, z1 + 0.25, -0.06, 0.25, MAT_WOOD, ao_col(0.74, 0.10), ao_col(0.96, 0.0, 0.02))

    # Iconic bold turquoise wooden shutters with raised horizontal rail battens
    if shutters:
        sw = min(0.46, w * 0.42)
        gap = 0.05
        for su0, su1 in [(u0 - rev_w - gap - sw, u0 - rev_w - gap), (u1 + rev_w + gap, u1 + rev_w + gap + sw)]:
            _wall_box(bm, uv, col, face_side, wall_coord, su0, su1, z0 + 0.01, z1 + 0.03, -0.04, 0.075, MAT_TURQUOISE, ao_col(0.82, 0.06), ao_col(0.99))
            # Raised horizontal battens & stile trim
            _wall_box(bm, uv, col, face_side, wall_coord, su0 + 0.025, su1 - 0.025, z0 + 0.15, z0 + 0.23, 0.065, 0.105, MAT_TURQUOISE, ao_col(0.86, 0.04), ao_col(1.00))
            _wall_box(bm, uv, col, face_side, wall_coord, su0 + 0.025, su1 - 0.025, z1 - 0.21, z1 - 0.13, 0.065, 0.105, MAT_TURQUOISE, ao_col(0.86, 0.04), ao_col(1.00))


def add_arched_doorway(
    bm, uv, col,
    xc: float, wall_y: float, z_floor: float,
    door_w: float, z_spring: float,
) -> None:
    """Deep recessed Southwestern arched wooden doorway with thick adobe portal piers,
    true curved arch head, heavy cedar lintel beam, iron hardware, and grounded stone stoop."""
    hw = door_w * 0.5
    arch_r = hw
    z_crown = z_spring + arch_r
    recess_d = 0.30  # deep shadow alcove projecting proud of wall
    pier_w = 0.26

    # Left & right thick sculptural adobe portal jamb piers (Z = z_floor .. z_crown + 0.14)
    add_box(bm, uv, col, xc - hw - pier_w, xc - hw, wall_y - recess_d, wall_y + 0.10, z_floor, z_crown + 0.14, MAT_PLASTER, ao_col(0.82, 0.08), ao_col(0.96, 0.02))
    add_box(bm, uv, col, xc + hw, xc + hw + pier_w, wall_y - recess_d, wall_y + 0.10, z_floor, z_crown + 0.14, MAT_PLASTER, ao_col(0.82, 0.08), ao_col(0.96, 0.02))

    # Curved adobe arch spandrel segments (8 closed wedge blocks forming a true semicircular arch!)
    n_arch = 8
    z_top_sp = z_crown + 0.14
    for i in range(n_arch):
        a0 = math.pi * (i / n_arch)
        a1 = math.pi * ((i + 1) / n_arch)
        # Inner arch intrados points (from right a=0 to left a=pi)
        ix0, iz0 = xc + arch_r * math.cos(a0), z_spring + arch_r * math.sin(a0)
        ix1, iz1 = xc + arch_r * math.cos(a1), z_spring + arch_r * math.sin(a1)
        # Outer spandrel top points bounded neatly by x in [xc - hw, xc + hw] and z_top_sp
        ox0, oz0 = ix0, z_top_sp
        ox1, oz1 = ix1, z_top_sp

        # Closed 6-face prism from y_f to y_b
        yf = wall_y - recess_d
        yb = wall_y + 0.10
        p0f = Vector((ix0, yf, iz0))
        p1f = Vector((ix1, yf, iz1))
        p2f = Vector((ox1, yf, oz1))
        p3f = Vector((ox0, yf, oz0))
        p0b = Vector((ix0, yb, iz0))
        p1b = Vector((ix1, yb, iz1))
        p2b = Vector((ox1, yb, oz1))
        p3b = Vector((ox0, yb, oz0))

        c_in = ao_col(0.72, 0.14)
        c_out = ao_col(0.94, 0.02)
        amid = 0.5 * (a0 + a1)
        n_intr = Vector((-math.cos(amid), 0.0, -math.sin(amid))).normalized()

        add_face(bm, uv, col, [p0f, p3f, p2f, p1f], MAT_PLASTER, [c_in, c_out, c_out, c_in], Vector((0, -1, 0)))
        add_face(bm, uv, col, [p1b, p2b, p3b, p0b], MAT_PLASTER, [c_in, c_out, c_out, c_in], Vector((0, 1, 0)))
        add_face(bm, uv, col, [p0f, p1f, p1b, p0b], MAT_PLASTER, [c_in] * 4, n_intr)
        add_face(bm, uv, col, [p3f, p3b, p2b, p2f], MAT_PLASTER, [c_out] * 4, Vector((0, 0, 1)))
        add_face(bm, uv, col, [p0f, p0b, p3b, p3f], MAT_PLASTER, [c_in, c_in, c_out, c_out], Vector((1, 0, 0)))
        add_face(bm, uv, col, [p1f, p2f, p2b, p1b], MAT_PLASTER, [c_in, c_out, c_out, c_in], Vector((-1, 0, 0)))

    # Heavy projecting rough-hewn cedar lintel beam spanning over the arched portal!
    add_box(
        bm, uv, col,
        xc - hw - pier_w - 0.16, xc + hw + pier_w + 0.16,
        wall_y - recess_d - 0.08, wall_y + 0.08,
        z_top_sp - 0.02, z_top_sp + 0.22,
        MAT_WOOD, ao_col(0.74, 0.10), ao_col(0.96, 0.0, 0.02),
    )

    # Recessed arched wooden plank door set back inside the shadowed alcove
    add_box(
        bm, uv, col,
        xc - hw - 0.02, xc + hw + 0.02,
        wall_y - 0.06, wall_y + 0.08,
        z_floor, z_crown + 0.02,
        MAT_WOOD_DARK, ao_col(0.72, 0.10), ao_col(0.90, 0.04),
    )
    # Recessed wooden door stiles & wrought-iron horizontal strap hinges + pull ring
    add_box(bm, uv, col, xc - hw + 0.01, xc - hw + 0.11, wall_y - 0.11, wall_y - 0.04, z_floor, z_spring + 0.05, MAT_WOOD, ao_col(0.74, 0.08), ao_col(0.88))
    add_box(bm, uv, col, xc + hw - 0.11, xc + hw - 0.01, wall_y - 0.11, wall_y - 0.04, z_floor, z_spring + 0.05, MAT_WOOD, ao_col(0.74, 0.08), ao_col(0.88))
    for hz in (z_floor + 0.42, z_spring - 0.28):
        add_box(bm, uv, col, xc - hw + 0.06, xc + hw - 0.06, wall_y - 0.10, wall_y - 0.05, hz - 0.045, hz + 0.045, MAT_IRON, ao_col(0.76, 0.08), ao_col(0.94))
    # Wrought-iron ring handle
    add_box(bm, uv, col, xc - hw + 0.16, xc - hw + 0.26, wall_y - 0.14, wall_y - 0.05, z_floor + 0.96, z_floor + 1.14, MAT_IRON, ao_col(0.80, 0.06), ao_col(0.98))

    # 2-step battered sandstone entry stoop grounded deep down to Z = -1.60 m!
    add_frustum(
        bm, uv, col,
        xc - hw - 0.40, xc + hw + 0.40, wall_y - 0.82, wall_y + 0.12, FOOT_Z0,
        xc - hw - 0.30, xc + hw + 0.30, wall_y - 0.72, wall_y + 0.12, z_floor + 0.01,
        MAT_STONE, ao_col(0.68, 0.10), ao_col(0.95),
    )
    add_frustum(
        bm, uv, col,
        xc - hw - 0.28, xc + hw + 0.28, wall_y - 1.18, wall_y - 0.68, FOOT_Z0,
        xc - hw - 0.20, xc + hw + 0.20, wall_y - 1.08, wall_y - 0.68, z_floor * 0.50,
        MAT_STONE, ao_col(0.66, 0.10), ao_col(0.92),
    )


def add_striped_porch_awning(
    bm, uv, col,
    x0: float, x1: float, y_wall: float, y_front: float,
    z_wall: float, z_front: float,
) -> None:
    """Closed manifold terracotta-and-cream striped fabric shade awning over the front
    porch, supported by weathered cedar porch posts, traditional Southwestern corbels,
    and grounded sandstone post footings."""
    thick = 0.065
    val_h = 0.22

    # 1) Sloped striped canopy as a 100% closed manifold slab (top, bottom, front, back, sides)
    p00t = Vector((x0, y_front, z_front))
    p10t = Vector((x1, y_front, z_front))
    p11t = Vector((x1, y_wall, z_wall))
    p01t = Vector((x0, y_wall, z_wall))
    p00b = Vector((x0, y_front, z_front - thick))
    p10b = Vector((x1, y_front, z_front - thick))
    p11b = Vector((x1, y_wall, z_wall - thick))
    p01b = Vector((x0, y_wall, z_wall - thick))

    dy = y_wall - y_front
    dz = z_wall - z_front
    n_top = Vector((0.0, -dz, dy)).normalized()

    # Top striped canvas (U in [0, 1] -> 8 crisp terracotta & cream stripes!)
    add_face(
        bm, uv, col, [p00t, p10t, p11t, p01t], MAT_AWNING,
        [ao_col(0.92, 0.0, 0.02), ao_col(0.92, 0.0, 0.02), ao_col(1.00, 0.0, 0.02), ao_col(1.00, 0.0, 0.02)],
        n_top, explicit_uvs=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
    )
    # Underside canvas (cool desert shade AO >= 0.70 sRGB)
    add_face(
        bm, uv, col, [p01b, p11b, p10b, p00b], MAT_AWNING,
        [ao_col(0.72, 0.12)] * 4, -n_top,
        explicit_uvs=[(0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)],
    )
    # Front, back, and side thickness edges of canopy slab
    add_face(
        bm, uv, col, [p00b, p10b, p10t, p00t], MAT_AWNING,
        [ao_col(0.84, 0.06), ao_col(0.84, 0.06), ao_col(0.96), ao_col(0.96)],
        Vector((0, -1, 0)), explicit_uvs=[(0.0, 0.0), (1.0, 0.0), (1.0, 0.06), (0.0, 0.06)],
    )
    add_face(
        bm, uv, col, [p11b, p01b, p01t, p11t], MAT_AWNING,
        [ao_col(0.76, 0.08)] * 4, Vector((0, 1, 0)),
        explicit_uvs=[(1.0, 0.0), (0.0, 0.0), (0.0, 0.06), (1.0, 0.06)],
    )
    add_face(
        bm, uv, col, [p01b, p00b, p00t, p01t], MAT_AWNING,
        [ao_col(0.82, 0.06), ao_col(0.82, 0.06), ao_col(0.96), ao_col(0.96)],
        Vector((-1, 0, 0)), explicit_uvs=[(0.02, 0.0), (0.10, 0.0), (0.10, 1.0), (0.02, 1.0)],
    )
    add_face(
        bm, uv, col, [p10b, p11b, p11t, p10t], MAT_AWNING,
        [ao_col(0.82, 0.06), ao_col(0.82, 0.06), ao_col(0.96), ao_col(0.96)],
        Vector((1, 0, 0)), explicit_uvs=[(0.90, 0.0), (0.98, 0.0), (0.98, 1.0), (0.90, 1.0)],
    )

    # 2) Hanging front striped valance flap (closed thin box, stripes aligned U in [0, 1]!)
    vt = 0.045
    v000 = Vector((x0, y_front - 0.01, z_front - val_h))
    v100 = Vector((x1, y_front - 0.01, z_front - val_h))
    v101 = Vector((x1, y_front - 0.01, z_front - 0.01))
    v001 = Vector((x0, y_front - 0.01, z_front - 0.01))
    v010 = Vector((x0, y_front - 0.01 + vt, z_front - val_h))
    v110 = Vector((x1, y_front - 0.01 + vt, z_front - val_h))
    v111 = Vector((x1, y_front - 0.01 + vt, z_front - 0.01))
    v011 = Vector((x0, y_front - 0.01 + vt, z_front - 0.01))
    add_face(bm, uv, col, [v000, v100, v101, v001], MAT_AWNING, [ao_col(0.86, 0.04), ao_col(0.86, 0.04), ao_col(0.98), ao_col(0.98)], Vector((0, -1, 0)), explicit_uvs=[(0.0, 0.0), (1.0, 0.0), (1.0, 0.25), (0.0, 0.25)])
    add_face(bm, uv, col, [v110, v010, v011, v111], MAT_AWNING, [ao_col(0.74, 0.10)] * 4, Vector((0, 1, 0)), explicit_uvs=[(1.0, 0.0), (0.0, 0.0), (0.0, 0.25), (1.0, 0.25)])
    add_face(bm, uv, col, [v010, v000, v001, v011], MAT_AWNING, [ao_col(0.82)] * 4, Vector((-1, 0, 0)), explicit_uvs=[(0.02, 0.0), (0.08, 0.0), (0.08, 0.25), (0.02, 0.25)])
    add_face(bm, uv, col, [v100, v110, v111, v101], MAT_AWNING, [ao_col(0.82)] * 4, Vector((1, 0, 0)), explicit_uvs=[(0.90, 0.0), (0.96, 0.0), (0.96, 0.25), (0.90, 0.25)])
    add_face(bm, uv, col, [v001, v101, v111, v011], MAT_AWNING, [ao_col(0.94)] * 4, Vector((0, 0, 1)), explicit_uvs=[(0.0, 0.0), (1.0, 0.0), (1.0, 0.04), (0.0, 0.04)])
    add_face(bm, uv, col, [v010, v110, v100, v000], MAT_AWNING, [ao_col(0.72, 0.10)] * 4, Vector((0, 0, -1)), explicit_uvs=[(0.0, 0.0), (1.0, 0.0), (1.0, 0.04), (0.0, 0.04)])

    # 3) Weathered cedar awning ledger beam, front eave header beam, posts & zapata corbels
    add_box(bm, uv, col, x0 - 0.06, x1 + 0.06, y_wall - 0.10, y_wall + 0.08, z_wall - 0.12, z_wall + 0.02, MAT_WOOD, ao_col(0.74, 0.08), ao_col(0.92))
    z_beam = z_front - 0.14
    add_box(bm, uv, col, x0 - 0.04, x1 + 0.04, y_front + 0.06, y_front + 0.22, z_beam - 0.09, z_beam + 0.08, MAT_WOOD, ao_col(0.74, 0.08), ao_col(0.92))

    # Porch posts (weathered cedar) + Southwestern double-stepped wooden corbels + grounded stone bases
    py_post = y_front + 0.14
    for px in (x0 + 0.22, x1 - 0.22):
        # Buried sandstone post plinth grounded to Z = -1.60 m!
        add_frustum(
            bm, uv, col,
            px - 0.24, px + 0.24, py_post - 0.24, py_post + 0.24, FOOT_Z0,
            px - 0.17, px + 0.17, py_post - 0.17, py_post + 0.17, 0.34,
            MAT_STONE, ao_col(0.68, 0.10), ao_col(0.94),
        )
        # Octagonal cedar porch post
        add_cylinder_between(
            bm, uv, col,
            Vector((px, py_post, 0.30)), Vector((px, py_post, z_beam - 0.04)),
            0.105, 0.092, 8, MAT_WOOD, ao_col(0.76, 0.08), ao_col(0.92),
        )
        # Iconic Southwestern stepped timber corbel bracket (zapata) crowning each post
        add_box(bm, uv, col, px - 0.36, px + 0.36, py_post - 0.09, py_post + 0.09, z_beam - 0.20, z_beam - 0.06, MAT_WOOD, ao_col(0.74, 0.08), ao_col(0.92))
        add_box(bm, uv, col, px - 0.24, px + 0.24, py_post - 0.08, py_post + 0.08, z_beam - 0.31, z_beam - 0.18, MAT_WOOD, ao_col(0.72, 0.10), ao_col(0.90))
        # Diagonal wrought-iron tie-rod / cedar rafter under canopy
        add_oriented_beam(
            bm, uv, col,
            Vector((px, y_wall + 0.02, z_wall - 0.08)),
            Vector((px, py_post, z_beam + 0.02)),
            0.055, 0.065, MAT_WOOD, ao_col(0.74, 0.08), ao_col(0.90),
        )


def add_pueblo_ladder(bm, uv, col, x_bot: float, x_top: float, yc: float, z0: float, z1: float) -> None:
    """Signature Pueblo peeled-cedar leaning roof ladder from lower terrace up to upper parapet."""
    half_w = 0.26
    for dy in (-half_w, half_w):
        add_cylinder_between(
            bm, uv, col,
            Vector((x_bot, yc + dy, z0)),
            Vector((x_top, yc + dy, z1)),
            0.048, 0.036, 8, MAT_WOOD, ao_col(0.78, 0.06), ao_col(0.98, 0.0, 0.02),
        )
    n_rungs = 7
    for i in range(n_rungs):
        t = 0.10 + 0.74 * (i / (n_rungs - 1))
        rx = x_bot + (x_top - x_bot) * t
        rz = z0 + (z1 - z0) * t
        add_cylinder_between(
            bm, uv, col,
            Vector((rx, yc - half_w - 0.05, rz)),
            Vector((rx, yc + half_w + 0.05, rz)),
            0.030, 0.030, 6, MAT_WOOD, ao_col(0.80, 0.06), ao_col(0.96),
        )


# ---------------------------------------------------------------------------
# Main model builder: pp_adobe_house_1 (Pass 1 Draft / Blockout)
# ---------------------------------------------------------------------------


def build_adobe_house_1(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Footprint dimensions:
    # Lower main adobe block: X in [-3.48, +3.48] (6.96 m), Y in [-2.35, +2.68] (5.03 m)
    # With battered plinth, vigas, porch awning & stoop:
    #   Total W(X) ~ 7.80 m, Total D(Y) ~ 6.80 m, Height above ground ~ 7.22 m
    wx0, wx1 = -3.48, 3.48
    wy0, wy1 = -2.35, 2.68

    z_plinth_top = 0.55
    z_low_deck = 3.52
    z_low_parapet = 4.16

    # Stepped upper story (right-rear massing, creating open front-left roof terrace!)
    ux0, ux1 = -1.25, 3.40
    uy0, uy1 = -1.48, 2.62
    z_hi_deck = 5.88
    z_hi_parapet = 6.46

    # 1) Buried battered sandstone foundation plinth: Z = -1.60 m .. +0.55 m (closed bottom cap!)
    add_frustum(
        bm, uv, col,
        wx0 - 0.26, wx1 + 0.26, wy0 - 0.24, wy1 + 0.24, FOOT_Z0,
        wx0 - 0.08, wx1 + 0.08, wy0 - 0.08, wy1 + 0.08, z_plinth_top - 0.07,
        MAT_STONE, ao_col(0.66, 0.12), ao_col(0.92, 0.03),
    )
    # Chamfered sandstone plinth coping ledge (Z = +0.47 .. +0.55 m)
    add_frustum(
        bm, uv, col,
        wx0 - 0.12, wx1 + 0.12, wy0 - 0.12, wy1 + 0.12, z_plinth_top - 0.08,
        wx0 - 0.03, wx1 + 0.03, wy0 - 0.03, wy1 + 0.03, z_plinth_top,
        MAT_STONE, ao_col(0.84, 0.06), ao_col(0.98, 0.0, 0.02),
    )

    # 2) Lower main adobe story (softly chamfered & gently battered walls!)
    add_chamfered_battered_block(
        bm, uv, col,
        wx0, wx1, wy0, wy1, z_plinth_top - 0.02,
        wx0 + 0.10, wx1 - 0.10, wy0 + 0.10, wy1 - 0.10, z_low_deck,
        chamfer=0.18, mat_idx=MAT_PLASTER,
        c_bot=ao_col(0.84, 0.08), c_top=ao_col(0.98, 0.0, 0.02),
    )
    # Warm terracotta roof terrace deck pavers on lower roof
    add_box(
        bm, uv, col,
        wx0 + 0.26, wx1 - 0.26, wy0 + 0.26, wy1 - 0.26,
        z_low_deck - 0.04, z_low_deck + 0.04,
        MAT_TERRACOTTA, ao_col(0.86, 0.04), ao_col(0.96, 0.0, 0.02),
    )

    # Smoothly tapered Santa Fe adobe corner buttresses at the 4 corners
    for sx, bx in [(-1.0, wx0 + 0.04), (1.0, wx1 - 0.04)]:
        for sy, by in [(-1.0, wy0 + 0.04), (1.0, wy1 - 0.04)]:
            add_corner_buttress(bm, uv, col, bx, by, sx, sy, z_plinth_top - 0.02, 2.88, MAT_PLASTER)

    # 3) Continuous mitered rounded adobe parapet ring around the lower roof terrace!
    lx0, lx1 = wx0 + 0.10, wx1 - 0.10
    ly0, ly1 = wy0 + 0.10, wy1 - 0.10
    add_rounded_parapet_ring(
        bm, uv, col,
        lx0, lx1, ly0, ly1,
        wall_t=0.38, z0=z_low_deck - 0.05, z1=z_low_parapet,
        mat_idx=MAT_PLASTER, c_bot=ao_col(0.88, 0.04), c_top=ao_col(1.00, 0.0, 0.02),
    )

    # 4) Stepped upper adobe story (warmer terracotta-sand wash for bold stepped value contrast!)
    add_chamfered_battered_block(
        bm, uv, col,
        ux0, ux1, uy0, uy1, z_low_deck - 0.06,
        ux0 + 0.09, ux1 - 0.09, uy0 + 0.09, uy1 - 0.09, z_hi_deck,
        chamfer=0.16, mat_idx=MAT_PLASTER_WARM,
        c_bot=ao_col(0.86, 0.06), c_top=ao_col(0.99, 0.0, 0.02),
    )
    # Recessed upper roof deck surface
    add_box(
        bm, uv, col,
        ux0 + 0.26, ux1 - 0.26, uy0 + 0.26, uy1 - 0.26,
        z_hi_deck - 0.04, z_hi_deck + 0.04,
        MAT_TERRACOTTA, ao_col(0.84, 0.05), ao_col(0.94, 0.0, 0.02),
    )

    # Continuous mitered rounded adobe parapet ring around the upper roof terrace!
    hx0, hx1 = ux0 + 0.09, ux1 - 0.09
    hy0, hy1 = uy0 + 0.09, uy1 - 0.09
    add_rounded_parapet_ring(
        bm, uv, col,
        hx0, hx1, hy0, hy1,
        wall_t=0.36, z0=z_hi_deck - 0.05, z1=z_hi_parapet,
        mat_idx=MAT_PLASTER_WARM, c_bot=ao_col(0.89, 0.03), c_top=ao_col(1.00, 0.0, 0.02),
    )

    # 5) Projecting weathered cedar roof vigas (round peeled-cedar beams) on BOTH stories!
    viga_r0 = 0.088
    viga_r1 = 0.076
    # Lower story front (-Y) & rear (+Y) vigas (Z = 3.36 m)
    z_viga_low = 3.36
    for i in range(7):
        vx = -2.85 + i * 0.95
        proj = 0.42 + (0.04 if i % 2 == 0 else -0.02)
        add_cylinder_between(bm, uv, col, Vector((vx, wy0 + 0.30, z_viga_low)), Vector((vx, wy0 - proj, z_viga_low)), viga_r0, viga_r1, 8, MAT_WOOD, ao_col(0.76, 0.08), ao_col(0.95, 0.0, 0.02))
        add_cylinder_between(bm, uv, col, Vector((vx, wy1 - 0.30, z_viga_low)), Vector((vx, wy1 + proj, z_viga_low)), viga_r0, viga_r1, 8, MAT_WOOD, ao_col(0.76, 0.08), ao_col(0.95, 0.0, 0.02))

    # Lower story left (-X) & right (+X) vigas (Z = 3.36 m, reaching X = +-3.90 m -> ~7.80 m total width!)
    for i in range(5):
        vy = -1.60 + i * 0.90
        proj = 0.39 + (0.03 if i % 2 == 1 else 0.0)
        add_cylinder_between(bm, uv, col, Vector((wx0 + 0.30, vy, z_viga_low)), Vector((wx0 - proj, vy, z_viga_low)), viga_r0, viga_r1, 8, MAT_WOOD, ao_col(0.76, 0.08), ao_col(0.95, 0.0, 0.02))
        add_cylinder_between(bm, uv, col, Vector((wx1 - 0.30, vy, z_viga_low)), Vector((wx1 + proj, vy, z_viga_low)), viga_r0, viga_r1, 8, MAT_WOOD, ao_col(0.76, 0.08), ao_col(0.95, 0.0, 0.02))

    # Upper story front (-Y) & rear (+Y) vigas (Z = 5.72 m)
    z_viga_hi = 5.72
    for i in range(5):
        vx = -0.68 + i * 0.88
        proj = 0.44 + (0.03 if i % 2 == 0 else -0.02)
        add_cylinder_between(bm, uv, col, Vector((vx, uy0 + 0.30, z_viga_hi)), Vector((vx, uy0 - proj, z_viga_hi)), viga_r0, viga_r1, 8, MAT_WOOD, ao_col(0.78, 0.06), ao_col(0.97, 0.0, 0.02))
        add_cylinder_between(bm, uv, col, Vector((vx, uy1 - 0.30, z_viga_hi)), Vector((vx, uy1 + proj, z_viga_hi)), viga_r0, viga_r1, 8, MAT_WOOD, ao_col(0.78, 0.06), ao_col(0.97, 0.0, 0.02))

    # Upper story side vigas on -X and +X
    for i in range(4):
        vy = -0.78 + i * 0.90
        proj = 0.40
        add_cylinder_between(bm, uv, col, Vector((ux0 + 0.30, vy, z_viga_hi)), Vector((ux0 - proj, vy, z_viga_hi)), viga_r0, viga_r1, 8, MAT_WOOD, ao_col(0.78, 0.06), ao_col(0.97, 0.0, 0.02))
        add_cylinder_between(bm, uv, col, Vector((ux1 - 0.30, vy, z_viga_hi)), Vector((ux1 + proj, vy, z_viga_hi)), viga_r0, viga_r1, 8, MAT_WOOD, ao_col(0.78, 0.06), ao_col(0.97, 0.0, 0.02))

    # Authentic carved wooden roof drainage spouts (canales) projecting from parapets
    add_box(bm, uv, col, lx0 - 0.46, lx0 + 0.24, -1.20, -1.00, z_low_deck + 0.02, z_low_deck + 0.14, MAT_WOOD, ao_col(0.78, 0.06), ao_col(0.95))
    add_box(bm, uv, col, hx1 - 0.24, hx1 + 0.46, 0.20, 0.40, z_hi_deck + 0.02, z_hi_deck + 0.14, MAT_WOOD, ao_col(0.78, 0.06), ao_col(0.95))

    # 6) Deep recessed arched wooden doorway + lintel + grounded sandstone stoop (front-right)
    add_arched_doorway(
        bm, uv, col,
        xc=1.72, wall_y=wy0 + 0.05, z_floor=z_plinth_top,
        door_w=1.24, z_spring=1.96,
    )

    # 7) Bold terracotta-and-cream striped fabric shade awning over the front-left porch!
    add_striped_porch_awning(
        bm, uv, col,
        x0=-3.42, x1=0.38, y_wall=wy0 + 0.05, y_front=-3.62,
        z_wall=3.14, z_front=2.66,
    )

    # 8) Deep-set turquoise-shuttered windows with wooden sills & lintels on all 4 facades
    # Front ground floor (under shaded porch awning, clear of valance!)
    add_adobe_window(bm, uv, col, "front", wy0 + 0.06, uc=-1.52, zc=1.52, w=1.54, h=1.02, shutters=True, plaster_mat=MAT_PLASTER)
    # Front upper story (well-spaced asymmetric Southwestern windows with turquoise shutters)
    add_adobe_window(bm, uv, col, "front", uy0 + 0.05, uc=1.64, zc=4.74, w=1.14, h=1.10, shutters=True, plaster_mat=MAT_PLASTER_WARM)
    add_adobe_window(bm, uv, col, "front", uy0 + 0.05, uc=-0.46, zc=4.78, w=0.78, h=0.92, shutters=False, plaster_mat=MAT_PLASTER_WARM)
    # Left (-X) ground floor window + upper terrace doorway/window opening onto roof deck
    add_adobe_window(bm, uv, col, "left", wx0 + 0.06, uc=0.20, zc=1.64, w=1.10, h=1.06, shutters=True, plaster_mat=MAT_PLASTER)
    add_adobe_window(bm, uv, col, "left", ux0 + 0.05, uc=1.15, zc=4.68, w=0.94, h=1.14, shutters=True, plaster_mat=MAT_PLASTER_WARM)
    # Right (+X) ground & upper floor windows
    add_adobe_window(bm, uv, col, "right", wx1 - 0.06, uc=0.22, zc=1.64, w=1.12, h=1.08, shutters=True, plaster_mat=MAT_PLASTER)
    add_adobe_window(bm, uv, col, "right", ux1 - 0.05, uc=0.58, zc=4.74, w=1.06, h=1.08, shutters=True, plaster_mat=MAT_PLASTER_WARM)
    # Rear (+Y) ground & upper windows
    add_adobe_window(bm, uv, col, "back", wy1 - 0.06, uc=-1.65, zc=1.68, w=1.08, h=1.02, shutters=True, plaster_mat=MAT_PLASTER)
    add_adobe_window(bm, uv, col, "back", wy1 - 0.06, uc=1.25, zc=1.68, w=1.08, h=1.02, shutters=True, plaster_mat=MAT_PLASTER)
    add_adobe_window(bm, uv, col, "back", uy1 - 0.05, uc=1.10, zc=4.74, w=1.14, h=1.06, shutters=True, plaster_mat=MAT_PLASTER_WARM)

    # 9) Signature Pueblo leaning cedar ladder from lower roof terrace up to upper parapet!
    add_pueblo_ladder(bm, uv, col, x_bot=-2.26, x_top=-1.18, yc=-0.38, z0=z_low_deck + 0.02, z1=z_hi_parapet + 0.34)

    # 10) Prominent terracotta rooftop kiva-style chimney rising cleanly above parapet to Z = +7.22 m!
    ch_x, ch_y = 2.15, 0.85
    ch_z0 = z_hi_deck - 0.04
    ch_z1 = 6.92
    # Gently battered chamfered terracotta chimney stack
    add_chamfered_battered_block(
        bm, uv, col,
        ch_x - 0.48, ch_x + 0.48, ch_y - 0.48, ch_y + 0.48, ch_z0,
        ch_x - 0.36, ch_x + 0.36, ch_y - 0.36, ch_y + 0.36, ch_z1,
        chamfer=0.09, mat_idx=MAT_TERRACOTTA,
        c_bot=ao_col(0.84, 0.06), c_top=ao_col(0.99, 0.0, 0.02),
    )
    # Stepped terracotta chimney crown collar
    add_frustum(
        bm, uv, col,
        ch_x - 0.44, ch_x + 0.44, ch_y - 0.44, ch_y + 0.44, ch_z1 - 0.02,
        ch_x - 0.38, ch_x + 0.38, ch_y - 0.38, ch_y + 0.38, ch_z1 + 0.11,
        MAT_TERRACOTTA, ao_col(0.88, 0.04), ao_col(1.00, 0.0, 0.02),
    )
    # Cylindrical terracotta chimney pot topping out at Z = 7.22 m
    add_cylinder_between(
        bm, uv, col,
        Vector((ch_x, ch_y, ch_z1 + 0.06)),
        Vector((ch_x, ch_y, 7.22)),
        0.21, 0.17, 10, MAT_TERRACOTTA, ao_col(0.88, 0.02), ao_col(1.00, 0.0, 0.02),
    )

    # NEVER call global bmesh.ops.recalc_face_normals(bm, faces=bm.faces)!
    # Every face is already wound strictly outward by add_face.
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

    # Selective sharp creases at 46 deg so rounded parapets, vigas, and chamfers stay smooth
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
        "plaster": "adobe_house_1_plaster.png",
        "stone": "adobe_house_1_stone.png",
        "wood": "adobe_house_1_wood.png",
        "terracotta": "adobe_house_1_terracotta.png",
        "awning": "adobe_house_1_awning.png",
    }
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        chosen = "adobe_house_1_plaster.png"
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
        assert u.startswith("../textures/adobe_house_1_"), f"unexpected image URI: {u}"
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
    }


# ---------------------------------------------------------------------------
# Fast Pass 1 Draft 3-quarter Cycles preview (from -Y looking +Y, 800x600)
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
    """Fast 800x600 Cycles 3-quarter render from -Y looking +Y under desert daylight."""
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_draft.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    dup = obj.copy()
    dup.name = "draft_hero_34"
    dup.location = (0.0, 0.0, 0.0)
    dup.rotation_euler = (0.0, 0.0, math.radians(-28.0))
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)

    # Translucent desert sand datum plane at Z = 0.0 so both flat seating & buried plinth read!
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (18.0, 18.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("DesertDatum", hex_lin_rgba(0xC99B6E), alpha=0.52))

    # Crisp datum marker bar along the front edge at Z = 0.0
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -5.8, 0.0))
    dline = bpy.context.active_object
    dline.scale = (11.5, 0.06, 0.06)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.94, 0.96, 1.0, 1.0), alpha=0.95))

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
        # Pale desert day sky (#8EB0CC linear approx)
        bg.inputs[0].default_value = hex_lin_rgba(0x9BB8CF)
        bg.inputs[1].default_value = 0.85

    # Warm desert key sun from front-right-high, casting cool shadows to the left
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.85
    sun.data.color = (1.0, 0.94, 0.84)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-34))

    # Cool indigo-sky fill light from the camera-left side (travel-poster cool shadow tint!)
    bpy.ops.object.light_add(type="AREA", location=(-10.0, -16.0, 7.5))
    fill = bpy.context.active_object
    fill.data.energy = 680.0
    fill.data.size = 16.0
    fill.data.color = (0.72, 0.82, 1.0)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(-30))

    # Perspective 3-quarter camera on -Y looking +Y at ~18 deg elevation
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 42.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 150.0
    _aim_camera(cam, Vector((-2.4, -15.8, 6.4)), Vector((0.0, 0.0, 2.55)))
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

    for o in (dup, gplane, dline):
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_paths = generate_textures()
    mats = make_materials(tex_paths)
    obj = build_adobe_house_1(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_draft_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_adobe_house_1 Pass 1 Draft Summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Preview:         {preview_path}")
    print(f"Textures:        {', '.join(stats['textures'])}")
    print(f"Facing:          Blender -Y -> glTF +Z")
    print(f"AABB min (glTF): X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m")
    print(f"AABB max (glTF): X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m")
    print(f"Size (glTF):     W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried plinth:   glTF Y = {mn[1]:.3f} m (target -1.600 m)")
    print(f"Triangles:       {stats['tris']}")
    print(f"Closed shells:   {stats['closed_shells']} (inverted={stats['inverted_shells']})")
    print(f"Materials:       {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"Min COLOR_0 lin: {stats['min_color0_lin']:.4f} (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
