# SPDX-License-Identifier: CC0-1.0
"""Pass 2 Final Polish for `pp_shop_bakery` (Millbrook Old Town Corner Café / Bakery).

Authors the handcrafted alpine village Corner Café / Bakery in Blender 5.3 matching
the Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/alpine-village.md`) and Blender-to-Godot contract (`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Front facade faces Blender `-Y` (glTF `+Z`), matching `pp_house_1` / `pp_house_2`.
- Footprint: ~7.6 m wide (X) x ~6.8 m deep (Y), ~8.4 m tall above Z = 0.0.
- Buried battered granite plinth: Z = +0.68 m down to Z = -2.00 m (closed bottom
  cap) for clean grounding on sloped streets (`origin_at_base: false`, `lift_m: 0.0`).
- Five 512x512 seamless procedural textures (`shop_bakery_*.png`) in
  `godot/assets/penguin-pass/textures/` with sRGB luminance strictly in 0.18..0.88.
- Smooth shading (`face.smooth = True`) with selective sharp creases (`EDGE_SPLIT`
  at 46 deg), clean UVs, linear `COLOR_0 >= 0.27`, opaque matte PBR
  (`roughness = 0.96`, `metallic = 0.0`, `specularFactor = 0.0`, `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_shop_bakery.py"
"""

from __future__ import annotations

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

ASSET_ID = "pp_shop_bakery"
FOOT_Z0 = -2.00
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


def lin_to_srgb(c: float) -> float:
    c = clamp01(c)
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * (c ** (1.0 / 2.4)) - 0.055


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
# Vectorized seamless 512x512 procedural textures (shop_bakery_*.png)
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
    """Generate five 512x512 seamless matte stylized travel-poster textures."""
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float64)
    u, v = np.meshgrid(lin, lin)  # shape (H, W)

    # 1) shop_bakery_stone.png — Dressed granite ashlar courses (#7A838E - #98A2AD)
    rows = 5
    wob_v = (_fbm_grid(u, v, 4, 4, 2, 2.3) - 0.5) * 0.014
    wob_u = (_fbm_grid(u, v, 4, 4, 2, 6.7) - 0.5) * 0.012
    vv = (v + wob_v) % 1.0
    uu = (u + wob_u) % 1.0
    row = np.floor(vv * rows).astype(np.int32) % rows
    v_loc = (vv * rows) % 1.0

    # Staggered ashlar blocks (4 blocks per course with row-dependent offset)
    cols = 4
    row_off = ((row % 2) * 0.5 + (row == 2) * 0.18 + (row == 3) * 0.31) / cols
    u_shift = (uu + row_off) % 1.0
    col = np.floor(u_shift * cols).astype(np.int32) % cols
    u_loc = (u_shift * cols) % 1.0

    def h_blk(c_arr, r_arr, s):
        val = np.sin(c_arr * 127.1 + r_arr * 311.7 + s * 74.7) * 43758.5453123
        return val - np.floor(val)

    tone = 0.89 + 0.18 * h_blk(col, row, 1.9)
    cool = (h_blk(col + 13, row + 7, 3.3) - 0.5) * 0.040
    warm = (h_blk(col + 29, row + 11, 5.7) - 0.5) * 0.025
    grain = 0.93 + 0.10 * _fbm_grid(u, v, 6, 6, 3, 4.8) + 0.03 * (_fbm_grid(u, v, 14, 14, 2, 12.1) - 0.5)
    bevel = 1.0 + 0.06 * np.clip((v_loc - 0.82) / 0.13, 0.0, 1.0) - 0.06 * np.clip((0.16 - v_loc) / 0.12, 0.0, 1.0)

    edge_v = np.minimum(v_loc, 1.0 - v_loc)
    edge_u = np.minimum(u_loc, 1.0 - u_loc) * (rows / cols)
    mortar_w = 0.055
    m_fac = np.minimum(np.clip(edge_v / mortar_w, 0.0, 1.0), np.clip(edge_u / mortar_w, 0.0, 1.0))
    m_sm = m_fac * m_fac * (3.0 - 2.0 * m_fac)

    bs = hex_srgb(0x88919B)
    sr = (bs[0] + warm - cool * 0.4) * tone * grain * bevel
    sg = (bs[1] + warm * 0.35) * tone * grain * bevel
    sb = (bs[2] + cool - warm * 0.25) * tone * grain * bevel
    stone_rgb = np.stack([
        0.36 + (sr - 0.36) * m_sm,
        0.40 + (sg - 0.40) * m_sm,
        0.45 + (sb - 0.45) * m_sm,
    ], axis=-1)
    p_stone = _save_png("shop_bakery_stone.png", stone_rgb)

    # 2) shop_bakery_plaster.png — Warm subtly troweled cream stucco (#EFE6D4 - #E5D6BC)
    n_macro = _fbm_grid(u, v, 4, 4, 3, 21.3)
    n_trowel = _fbm_grid(u, v, 10, 6, 3, 37.1)
    n_fine = _fbm_grid(u, v, 20, 20, 2, 53.9)
    ptone = 0.965 + 0.044 * (n_macro - 0.5) + 0.030 * (n_trowel - 0.5) + 0.012 * (n_fine - 0.5)
    pwarm = (n_macro - 0.5) * 0.018
    bp = (0.875, 0.840, 0.778)
    plaster_rgb = np.stack([
        np.minimum(0.892, bp[0] * ptone + pwarm),
        np.minimum(0.870, bp[1] * ptone + pwarm * 0.45),
        np.minimum(0.825, bp[2] * ptone - pwarm * 0.35),
    ], axis=-1)
    p_plaster = _save_png("shop_bakery_plaster.png", plaster_rgb)

    # 3) shop_bakery_wood.png — Warm alpine oak timber grain (#7C5334 - #9E6D44)
    planks = 4
    plank_idx = np.floor(u * planks).astype(np.int32) % planks
    pu = (u * planks) % 1.0
    p_tone = 0.92 + 0.14 * h_blk(plank_idx, np.zeros_like(plank_idx), 9.1)
    grain_warp = (_fbm_grid(u, v, 6, 3, 2, 41.2) - 0.5) * 0.14
    rings = np.sin((u * 26.0 + grain_warp * 12.0) * math.tau) * 0.5 + 0.5
    streaks = _fbm_grid(u, v, 18, 4, 3, 63.4)
    w_var = (0.90 + 0.12 * streaks + 0.05 * (rings - 0.5)) * p_tone
    seam_d = np.minimum(pu, 1.0 - pu)
    seam = np.clip(seam_d / 0.038, 0.0, 1.0)
    seam_sm = 0.72 + 0.28 * (seam * seam * (3.0 - 2.0 * seam))
    bo = hex_srgb(0x91603B)
    wood_rgb = np.stack([
        bo[0] * w_var * seam_sm,
        bo[1] * w_var * seam_sm,
        bo[2] * w_var * seam_sm,
    ], axis=-1)
    p_wood = _save_png("shop_bakery_wood.png", wood_rgb)

    # 4) shop_bakery_roof.png — Warm terracotta clay tile courses (#A64F38 - #C86D4E)
    t_rows = 8
    t_cols = 8
    rv = (v * t_rows) % 1.0
    r_idx = np.floor(v * t_rows).astype(np.int32) % t_rows
    tu = (u + (r_idx % 2) * (0.5 / t_cols)) % 1.0
    c_idx = np.floor(tu * t_cols).astype(np.int32) % t_cols
    cu = (tu * t_cols) % 1.0

    # Tile-to-tile tonal steps + gentle barrel arch shading across each clay tile
    t_step = 0.90 + 0.20 * h_blk(c_idx, r_idx, 17.5)
    t_warm = (h_blk(c_idx + 5, r_idx + 11, 29.1) - 0.5) * 0.045
    barrel = 0.92 + 0.12 * np.sin(cu * math.pi)
    course_shadow = 0.76 + 0.24 * np.clip(rv / 0.22, 0.0, 1.0)
    lip_hi = 1.0 + 0.05 * np.clip((rv - 0.84) / 0.14, 0.0, 1.0)
    clay_n = 0.96 + 0.08 * _fbm_grid(u, v, 8, 8, 3, 77.3)
    bt = hex_srgb(0xB85D43)
    roof_rgb = np.stack([
        (bt[0] + t_warm) * t_step * barrel * course_shadow * lip_hi * clay_n,
        (bt[1] + t_warm * 0.45) * t_step * barrel * course_shadow * lip_hi * clay_n,
        (bt[2] - t_warm * 0.20) * t_step * barrel * course_shadow * lip_hi * clay_n,
    ], axis=-1)
    p_roof = _save_png("shop_bakery_roof.png", roof_rgb)

    # 5) shop_bakery_awning.png — Crisp ember-orange (#E67B42) & warm-cream (#EFE6D4) woven canvas
    # 8 alternating stripes across U in [0, 1] with subtle woven canvas texture & stitch seams
    stripes = 8
    su = (u * stripes) % 1.0
    s_idx = np.floor(u * stripes).astype(np.int32) % stripes
    is_ember = (s_idx % 2 == 0).astype(np.float64)

    weave_u = np.sin(u * 128.0 * math.tau) * 0.015
    weave_v = np.sin(v * 128.0 * math.tau) * 0.015
    cloth_n = (_fbm_grid(u, v, 8, 8, 2, 91.4) - 0.5) * 0.035 + weave_u + weave_v
    stitch_d = np.minimum(su, 1.0 - su)
    stitch = 0.92 + 0.08 * np.clip(stitch_d / 0.04, 0.0, 1.0)

    ce = hex_srgb(0xE67B42)
    cc = (0.855, 0.822, 0.758)  # warm cream capped safely <= 0.87 luma
    ar = (ce[0] * is_ember + cc[0] * (1.0 - is_ember)) * stitch + cloth_n
    ag = (ce[1] * is_ember + cc[1] * (1.0 - is_ember)) * stitch + cloth_n * 0.9
    ab = (ce[2] * is_ember + cc[2] * (1.0 - is_ember)) * stitch + cloth_n * 0.8
    awning_rgb = np.stack([ar, ag, ab], axis=-1)
    p_awning = _save_png("shop_bakery_awning.png", awning_rgb)

    return {
        "stone": p_stone,
        "plaster": p_plaster,
        "wood": p_wood,
        "roof": p_roof,
        "awning": p_awning,
    }


# ---------------------------------------------------------------------------
# Materials (5 textured PBR + crisp solid matte accents, all opaque matte)
# ---------------------------------------------------------------------------

MAT_STONE = 0       # shop_bakery_stone.png
MAT_PLASTER = 1     # shop_bakery_plaster.png (cream upper stucco)
MAT_OCHRE = 2       # shop_bakery_plaster.png tinted warm ochre (#DFB37A)
MAT_WOOD = 3        # shop_bakery_wood.png (warm alpine oak)
MAT_WOOD_DARK = 4   # shop_bakery_wood.png tinted deep chestnut (#6E472D)
MAT_ROOF = 5        # shop_bakery_roof.png (terracotta tiles)
MAT_AWNING = 6      # shop_bakery_awning.png (ember & cream woven stripes)
MAT_GLASS = 7       # warm-lit bakery window backdrop (#F4D484)
MAT_GREEN = 8       # alpine-green shutters & flower foliage (#3E786B)
MAT_EMBER = 9       # ember flower petals & sign accent (#E67B42)
MAT_SUN = 10        # sun flower petals & warm brass (#FFD166)
MAT_PASTRY = 11     # golden baked bread & pretzel (#D89242)
MAT_INK = 12        # forged iron sign bracket & hardware (#2B3950)

# Material definitions: (name, texture_key_or_None, baseColorFactor_hex_or_None)
MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("Stone", "stone", None),
    ("PlasterCream", "plaster", None),
    ("PlasterOchre", "plaster", 0xF0C792),  # multiplies cream plaster -> warm ochre #DFB37A
    ("Wood", "wood", None),
    ("WoodDark", "wood", 0xB8947A),         # multiplies oak -> rich dark oak door/wainscot
    ("RoofTile", "roof", None),
    ("AwningCanvas", "awning", None),
    ("GlassWarm", None, 0xF4D484),
    ("ShutterGreen", None, 0x3E786B),
    ("FlowerEmber", None, 0xE67B42),
    ("FlowerSun", None, 0xFFD166),
    ("PastryGold", None, 0xD89242),
    ("ForgedIron", None, 0x2B3950),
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
# BMesh geometry helpers (smooth shading by default, world-scaled UVs, AO)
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
        # 5 ashlar courses per 1.40 m height -> 0.28 m course height
        su, sv = 1.0 / 1.92, 1.0 / 1.40
    elif mat_idx in (MAT_WOOD, MAT_WOOD_DARK):
        su, sv = 0.65, 0.65
    elif mat_idx == MAT_ROOF:
        su, sv = 1.0 / 2.20, 1.0 / 2.20
    else:
        su, sv = 0.42, 0.42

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
    face.smooth = True  # Default smooth shading; EDGE_SPLIT keeps hard corners crisp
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
    skip_faces: set[str] | None = None,
) -> None:
    assert x0 < x1 and y0 < y1 and z0 < z1, f"invalid box bounds: ({x0},{x1}) ({y0},{y1}) ({z0},{z1})"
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
        ("top", [p001, p101, p111, p011], [c_top] * 4, Vector((0, 0, 1))),
        ("bottom", [p010, p110, p100, p000], [c_bot] * 4, Vector((0, 0, -1))),
    ]
    for tag, pts, cols, exp in quads:
        if tag not in skip:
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
    cap_top: bool = True,
    cap_bot: bool = True,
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
    add_face(bm, uv, col, [b00, b10, t10, t00], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((0, -1, 0)))
    add_face(bm, uv, col, [b11, b01, t01, t11], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((0, 1, 0)))
    add_face(bm, uv, col, [b01, b00, t00, t01], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((-1, 0, 0)))
    add_face(bm, uv, col, [b10, b11, t11, t10], mat_idx, [c_bot, c_bot, c_top, c_top], Vector((1, 0, 0)))
    if cap_top:
        add_face(bm, uv, col, [t00, t10, t11, t01], mat_idx, [c_top] * 4, Vector((0, 0, 1)))
    if cap_bot:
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
    cap_top: bool = True,
    cap_bot: bool = True,
) -> None:
    assert z1 > z0 and r0 > 0.0 and r1 > 0.0 and segs >= 3, (
        f"invalid cylinder: z=({z0},{z1}) r=({r0},{r1}) segs={segs}"
    )
    b_ring = [Vector((cx + r0 * math.cos(i * math.tau / segs), cy + r0 * math.sin(i * math.tau / segs), z0)) for i in range(segs)]
    t_ring = [Vector((cx + r1 * math.cos(i * math.tau / segs), cy + r1 * math.sin(i * math.tau / segs), z1)) for i in range(segs)]
    for i in range(segs):
        j = (i + 1) % segs
        ang = (i + 0.5) * math.tau / segs
        exp = Vector((math.cos(ang), math.sin(ang), 0.0))
        add_face(bm, uv, col, [b_ring[i], b_ring[j], t_ring[j], t_ring[i]], mat_idx, [c_bot, c_bot, c_top, c_top], exp)
    if cap_top:
        add_face(bm, uv, col, t_ring, mat_idx, [c_top] * segs, Vector((0, 0, 1)))
    if cap_bot:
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
    flatten_bottom: bool = False,
) -> None:
    """Smooth low-poly ellipsoid for bread boules, loaves, foliage & flower buds."""
    rings: list[list[Vector]] = []
    for iv in range(1, v_segs):
        phi = -0.5 * math.pi + math.pi * (iv / v_segs)
        cp = math.cos(phi)
        sp = math.sin(phi)
        if flatten_bottom and sp < -0.15:
            sp = -0.15
        ring = []
        for iu in range(u_segs):
            th = iu * math.tau / u_segs
            ring.append(center + Vector((rx * cp * math.cos(th), ry * cp * math.sin(th), rz * sp)))
        rings.append(ring)

    z_min = center.z - (rz * 0.15 if flatten_bottom else rz)
    p_bot = Vector((center.x, center.y, z_min))
    p_top = Vector((center.x, center.y, center.z + rz))

    def lerp_col(t: float):
        return tuple(c_bot[k] + (c_top[k] - c_bot[k]) * clamp01(t) for k in range(4))

    for iu in range(u_segs):
        j = (iu + 1) % u_segs
        # Bottom fan
        c0 = lerp_col(0.15)
        if flatten_bottom and abs(rings[0][0].z - p_bot.z) < 1e-6:
            exp_bot = Vector((0.0, 0.0, -1.0))
        else:
            exp_bot = (p_bot + rings[0][j] + rings[0][iu]) / 3.0 - center
        add_face(bm, uv, col, [p_bot, rings[0][j], rings[0][iu]], mat_idx, [c_bot, c0, c0], exp_bot)
        # Middle quads
        for ir in range(len(rings) - 1):
            ca = lerp_col((ir + 1) / v_segs)
            cb = lerp_col((ir + 2) / v_segs)
            mid = (rings[ir][iu] + rings[ir][j] + rings[ir + 1][j] + rings[ir + 1][iu]) * 0.25
            add_face(bm, uv, col, [rings[ir][iu], rings[ir][j], rings[ir + 1][j], rings[ir + 1][iu]], mat_idx, [ca, ca, cb, cb], mid - center)
        # Top fan
        ct = lerp_col(0.85)
        exp_top = (rings[-1][iu] + rings[-1][j] + p_top) / 3.0 - center
        add_face(bm, uv, col, [rings[-1][iu], rings[-1][j], p_top], mat_idx, [ct, ct, c_top], exp_top)


def add_sculpted_flower(
    bm,
    uv,
    col,
    center: Vector,
    radius: float,
    petal_mat: int,
    center_mat: int,
) -> None:
    """Cheerful 5-petal stylized travel-poster flower bloom (clean low-poly star cup)."""
    n_petals = 5
    for i in range(n_petals):
        ang = i * math.tau / n_petals
        off = Vector((math.cos(ang) * radius * 0.78, math.sin(ang) * radius * 0.60, radius * 0.16))
        add_ellipsoid(
            bm, uv, col, center + off,
            radius * 0.56, radius * 0.44, radius * 0.28,
            4, 2, petal_mat, ao_col(0.88), ao_col(1.00),
        )
    add_ellipsoid(
        bm, uv, col, center + Vector((0.0, 0.0, radius * 0.30)),
        radius * 0.36, radius * 0.36, radius * 0.24,
        4, 2, center_mat, ao_col(0.92), ao_col(1.00),
    )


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


def _wall_point(face_side: str, wall_coord: float, u: float, z: float, d: float) -> Vector:
    if face_side == "front":
        return Vector((u, wall_coord - d, z))
    if face_side == "back":
        return Vector((u, wall_coord + d, z))
    if face_side == "left":
        return Vector((wall_coord - d, u, z))
    if face_side == "right":
        return Vector((wall_coord + d, u, z))
    raise ValueError(f"unknown face_side: {face_side}")


def add_shuttered_window(
    bm, uv, col,
    face_side: str, wall_coord: float,
    uc: float, zc: float, w: float, h: float,
    shutters: bool = True,
    flower_box: bool = False,
) -> None:
    hw, hh = w * 0.5, h * 0.5
    u0, u1 = uc - hw, uc + hw
    z0, z1 = zc - hh, zc + hh
    frame_t = 0.085

    # Warm sunlit glass pane
    _wall_box(bm, uv, col, face_side, wall_coord, u0 + 0.05, u1 - 0.05, z0 + 0.05, z1 - 0.05, 0.00, 0.035, MAT_GLASS, ao_col(0.88), ao_col(1.00))
    # Timber casing + proud chamfered sill & header
    _wall_box(bm, uv, col, face_side, wall_coord, u0, u0 + frame_t, z0, z1, 0.0, 0.11, MAT_WOOD, ao_col(0.84), ao_col(0.95))
    _wall_box(bm, uv, col, face_side, wall_coord, u1 - frame_t, u1, z0, z1, 0.0, 0.11, MAT_WOOD, ao_col(0.84), ao_col(0.95))
    _wall_box(bm, uv, col, face_side, wall_coord, u0 - 0.06, u1 + 0.06, z1 - frame_t, z1 + 0.04, 0.0, 0.14, MAT_WOOD, ao_col(0.82), ao_col(0.96))
    _wall_box(bm, uv, col, face_side, wall_coord, u0 - 0.09, u1 + 0.09, z0 - 0.06, z0 + 0.05, 0.0, 0.17, MAT_WOOD, ao_col(0.80), ao_col(0.96))
    # Cross muntins
    _wall_box(bm, uv, col, face_side, wall_coord, uc - 0.024, uc + 0.024, z0 + 0.05, z1 - 0.05, 0.03, 0.075, MAT_WOOD, ao_col(0.86), ao_col(0.96))
    _wall_box(bm, uv, col, face_side, wall_coord, u0 + 0.05, u1 - 0.05, zc - 0.024, zc + 0.024, 0.03, 0.075, MAT_WOOD, ao_col(0.86), ao_col(0.96))

    if shutters:
        sw = w * 0.44
        gap = 0.03
        for su0, su1 in [(u0 - gap - sw, u0 - gap), (u1 + gap, u1 + gap + sw)]:
            _wall_box(bm, uv, col, face_side, wall_coord, su0, su1, z0 + 0.02, z1 - 0.02, 0.0, 0.065, MAT_GREEN, ao_col(0.82, 0.04), ao_col(0.98))
            # Subtle shutter rail bands
            _wall_box(bm, uv, col, face_side, wall_coord, su0 + 0.03, su1 - 0.03, z0 + 0.16, z0 + 0.24, 0.055, 0.082, MAT_GREEN, ao_col(0.88), ao_col(1.00))
            _wall_box(bm, uv, col, face_side, wall_coord, su0 + 0.03, su1 - 0.03, z1 - 0.24, z1 - 0.16, 0.055, 0.082, MAT_GREEN, ao_col(0.88), ao_col(1.00))

    if flower_box:
        # Tapered timber planter box + two wooden support corbels
        _wall_box(bm, uv, col, face_side, wall_coord, u0 - 0.06, u1 + 0.06, z0 - 0.29, z0 - 0.05, 0.02, 0.28, MAT_WOOD_DARK, ao_col(0.80), ao_col(0.94))
        _wall_box(bm, uv, col, face_side, wall_coord, u0 - 0.09, u1 + 0.09, z0 - 0.08, z0 - 0.02, 0.01, 0.31, MAT_WOOD, ao_col(0.84), ao_col(0.96))
        for bu in (u0 + 0.10, u1 - 0.10):
            _wall_box(bm, uv, col, face_side, wall_coord, bu - 0.04, bu + 0.04, z0 - 0.42, z0 - 0.28, 0.0, 0.20, MAT_WOOD, ao_col(0.76, 0.06), ao_col(0.90))
        # Rounded foliage cushions
        n_mounds = 4
        span = (u1 - u0) - 0.12
        for i in range(n_mounds):
            mu = (u0 + 0.06) + span * (i / max(1, n_mounds - 1))
            m_pos = _wall_point(face_side, wall_coord, mu, z0 + 0.01, 0.18)
            add_ellipsoid(bm, uv, col, m_pos, 0.18, 0.14, 0.12, 5, 3, MAT_GREEN, ao_col(0.78, 0.04), ao_col(0.98))
        # Sculpted multi-petal flower blooms alternating ember & sun
        n_fl = 3
        f_span = (u1 - u0) - 0.24
        for i in range(n_fl):
            fu = (u0 + 0.12) + f_span * (i / max(1, n_fl - 1))
            f_pos = _wall_point(face_side, wall_coord, fu, z0 + 0.12, 0.22)
            p_mat = MAT_EMBER if (i % 2 == 0) else MAT_SUN
            c_mat = MAT_SUN if (i % 2 == 0) else MAT_EMBER
            add_sculpted_flower(bm, uv, col, f_pos, 0.095, p_mat, c_mat)


def add_bakery_sign(bm, uv, col, sx: float, wall_y: float, z_arm: float) -> None:
    """Chunky hanging forged-iron & timber bakery sign with sculpted golden pretzel."""
    # Wall mounting plate
    add_box(bm, uv, col, sx - 0.06, sx + 0.06, wall_y - 0.05, wall_y + 0.02, z_arm - 0.40, z_arm + 0.14, MAT_INK, ao_col(0.80), ao_col(0.95))
    # Horizontal projecting iron arm
    y_tip = wall_y - 0.92
    add_box(bm, uv, col, sx - 0.032, sx + 0.032, y_tip - 0.04, wall_y, z_arm - 0.032, z_arm + 0.032, MAT_INK, ao_col(0.80), ao_col(0.96))
    # Forged-iron diagonal brace + finial tip
    add_oriented_beam(bm, uv, col, Vector((sx, wall_y - 0.02, z_arm - 0.34)), Vector((sx, wall_y - 0.44, z_arm - 0.01)), 0.022, 0.022, MAT_INK, ao_col(0.80), ao_col(0.94))
    add_ellipsoid(bm, uv, col, Vector((sx, y_tip - 0.04, z_arm)), 0.055, 0.055, 0.055, 6, 4, MAT_SUN, ao_col(0.90), ao_col(1.00))

    # Hanging iron links
    y_c = wall_y - 0.50
    for ly in (y_c - 0.22, y_c + 0.22):
        add_box(bm, uv, col, sx - 0.018, sx + 0.018, ly - 0.018, ly + 0.018, z_arm - 0.16, z_arm - 0.02, MAT_INK, ao_col(0.82), ao_col(0.95))

    # Timber signboard panel (faces -X and +X so approaching riders see it clearly down the lane!)
    z_top = z_arm - 0.14
    z_bot = z_top - 0.52
    add_box(bm, uv, col, sx - 0.04, sx + 0.04, y_c - 0.34, y_c + 0.34, z_bot, z_top, MAT_WOOD_DARK, ao_col(0.82), ao_col(0.96))
    # Moulded timber sign border
    add_box(bm, uv, col, sx - 0.055, sx + 0.055, y_c - 0.37, y_c + 0.37, z_top - 0.05, z_top + 0.02, MAT_WOOD, ao_col(0.86), ao_col(0.98))
    add_box(bm, uv, col, sx - 0.055, sx + 0.055, y_c - 0.37, y_c + 0.37, z_bot - 0.02, z_bot + 0.05, MAT_WOOD, ao_col(0.84), ao_col(0.96))

    # Sculpted golden pretzel relief on BOTH faces (-X and +X) of the signboard
    z_mid = 0.5 * (z_bot + z_top)
    for sign_x in (-1.0, 1.0):
        px = sx + sign_x * 0.058
        # Pretzel heart-loop (8 segments around a stylized pretzel oval)
        loop_pts = []
        n_seg = 10
        for i in range(n_seg):
            t = i * math.tau / n_seg
            ly = y_c + 0.20 * math.sin(t)
            lz = z_mid + 0.15 * math.cos(t) + 0.03 * math.cos(2.0 * t)
            loop_pts.append(Vector((px, ly, lz)))
        for i in range(n_seg):
            add_oriented_beam(bm, uv, col, loop_pts[i], loop_pts[(i + 1) % n_seg], 0.024, 0.024, MAT_PASTRY, ao_col(0.90), ao_col(1.00))
        # Crossed pretzel twist arms
        add_oriented_beam(bm, uv, col, Vector((px, y_c - 0.16, z_mid + 0.09)), Vector((px, y_c + 0.16, z_mid - 0.07)), 0.022, 0.022, MAT_PASTRY, ao_col(0.90), ao_col(1.00))
        add_oriented_beam(bm, uv, col, Vector((px, y_c + 0.16, z_mid + 0.09)), Vector((px, y_c - 0.16, z_mid - 0.07)), 0.022, 0.022, MAT_PASTRY, ao_col(0.90), ao_col(1.00))


def add_gable_roof_x(
    bm, uv, col,
    ex0: float, ex1: float, ey0: float, ey1: float,
    z_eave: float, z_ridge: float,
    wx0: float, wx1: float, wy0: float, wy1: float,
    thick: float = 0.24,
) -> None:
    """Steep gabled terracotta-tile roof with ridge along X, exposed rafter tails,
    protruding purlins, ridge cap, and wooden eave corbel brackets."""
    ym = 0.5 * (ey0 + ey1)
    half_span = 0.5 * (ey1 - ey0)
    rise = z_ridge - z_eave
    slope_len = math.hypot(half_span, rise)
    n_front = Vector((0.0, -rise / slope_len, half_span / slope_len))
    n_back = Vector((0.0, rise / slope_len, half_span / slope_len))
    dz_ridge = thick * (slope_len / half_span)

    c_low = ao_col(0.84, 0.04)
    c_mid = ao_col(0.94, 0.01)
    c_hi = ao_col(1.00, 0.0, 0.02)
    c_under = ao_col(0.72, 0.08)

    f0_t = Vector((ex0, ey0, z_eave))
    f1_t = Vector((ex1, ey0, z_eave))
    r0_t = Vector((ex0, ym, z_ridge))
    r1_t = Vector((ex1, ym, z_ridge))
    b0_t = Vector((ex0, ey1, z_eave))
    b1_t = Vector((ex1, ey1, z_eave))

    f0_b = f0_t - n_front * thick
    f1_b = f1_t - n_front * thick
    r0_b = Vector((ex0, ym, z_ridge - dz_ridge))
    r1_b = Vector((ex1, ym, z_ridge - dz_ridge))
    b0_b = b0_t - n_back * thick
    b1_b = b1_t - n_back * thick

    # Explicit slope-aligned UVs so clay tile courses run horizontally down the pitch!
    u_span = (ex1 - ex0) / 2.25
    v_span = slope_len / 2.05
    add_face(
        bm, uv, col, [f0_t, f1_t, r1_t, r0_t], MAT_ROOF,
        [c_low, c_low, c_hi, c_hi], n_front,
        explicit_uvs=[(0.0, 0.0), (u_span, 0.0), (u_span, v_span), (0.0, v_span)],
    )
    add_face(
        bm, uv, col, [r0_t, r1_t, b1_t, b0_t], MAT_ROOF,
        [c_hi, c_hi, c_low, c_low], n_back,
        explicit_uvs=[(0.0, v_span), (u_span, v_span), (u_span, 0.0), (0.0, 0.0)],
    )

    # Timber underside soffits
    add_face(bm, uv, col, [f1_b, f0_b, r0_b, r1_b], MAT_WOOD, [c_under] * 4, -n_front)
    add_face(bm, uv, col, [b0_b, b1_b, r1_b, r0_b], MAT_WOOD, [c_under] * 4, -n_back)

    # Front & back eave fascia
    add_face(bm, uv, col, [f0_b, f1_b, f1_t, f0_t], MAT_WOOD, [c_under, c_under, c_mid, c_mid], Vector((0, -1, 0)))
    add_face(bm, uv, col, [b1_b, b0_b, b0_t, b1_t], MAT_WOOD, [c_under, c_under, c_mid, c_mid], Vector((0, 1, 0)))

    # Left (-X) & Right (+X) gable bargeboards
    add_face(bm, uv, col, [f0_b, f0_t, r0_t, r0_b], MAT_WOOD, [c_under, c_mid, c_hi, c_under], Vector((-1, 0, 0)))
    add_face(bm, uv, col, [r0_b, r0_t, b0_t, b0_b], MAT_WOOD, [c_under, c_hi, c_mid, c_under], Vector((-1, 0, 0)))
    add_face(bm, uv, col, [f1_t, f1_b, r1_b, r1_t], MAT_WOOD, [c_mid, c_under, c_under, c_hi], Vector((1, 0, 0)))
    add_face(bm, uv, col, [r1_t, r1_b, b1_b, b1_t], MAT_WOOD, [c_hi, c_under, c_under, c_mid], Vector((1, 0, 0)))

    # Beveled terracotta ridge cap
    add_frustum(
        bm, uv, col,
        ex0 - 0.04, ex1 + 0.04, ym - 0.14, ym + 0.14, z_ridge - 0.03,
        ex0 - 0.02, ex1 + 0.02, ym - 0.07, ym + 0.07, z_ridge + 0.15,
        MAT_ROOF, ao_col(0.88), ao_col(1.00, 0.0, 0.02),
    )

    # Protruding alpine purlins (ridge + mid-slope)
    for py, pz in [
        (ym, z_ridge - dz_ridge - 0.10),
        (ym - half_span * 0.50, z_eave + rise * 0.50 - 0.24),
        (ym + half_span * 0.50, z_eave + rise * 0.50 - 0.24),
    ]:
        add_box(bm, uv, col, ex0 - 0.14, ex1 + 0.14, py - 0.08, py + 0.08, pz - 0.09, pz + 0.09, MAT_WOOD, ao_col(0.76, 0.06), ao_col(0.92))

    # Exposed rafter tails along front & back eaves
    n_rafters = 9
    for i in range(n_rafters):
        rx = (ex0 + 0.24) + (ex1 - ex0 - 0.48) * (i / (n_rafters - 1))
        a_f = Vector((rx, ey0 + 0.62, z_eave + rise * (0.62 / half_span) - 0.24))
        b_f = Vector((rx, ey0 - 0.04, z_eave - 0.24))
        add_oriented_beam(bm, uv, col, a_f, b_f, 0.055, 0.075, MAT_WOOD, ao_col(0.76, 0.06), ao_col(0.92))
        a_b = Vector((rx, ey1 - 0.62, z_eave + rise * (0.62 / half_span) - 0.24))
        b_b = Vector((rx, ey1 + 0.04, z_eave - 0.24))
        add_oriented_beam(bm, uv, col, a_b, b_b, 0.055, 0.075, MAT_WOOD, ao_col(0.76, 0.06), ao_col(0.92))

    # Wooden eave corbel brackets under front/back wall plates & gable overhangs!
    for cx in (wx0 + 0.18, -0.05, wx1 - 0.18):
        # Front (-Y) corbel strut
        add_oriented_beam(
            bm, uv, col,
            Vector((cx, wy0 - 0.08, z_eave - 0.58)),
            Vector((cx, ey0 + 0.14, z_eave - 0.16)),
            0.058, 0.068, MAT_WOOD, ao_col(0.74, 0.06), ao_col(0.90),
        )
        # Back (+Y) corbel strut
        add_oriented_beam(
            bm, uv, col,
            Vector((cx, wy1 + 0.08, z_eave - 0.58)),
            Vector((cx, ey1 - 0.14, z_eave - 0.16)),
            0.058, 0.068, MAT_WOOD, ao_col(0.74, 0.06), ao_col(0.90),
        )
    # Gable purlin corbel struts on -X and +X
    for px, sign_x in [(wx0 - 0.08, -1.0), (wx1 + 0.08, 1.0)]:
        for py, pz in [(ym, z_ridge - dz_ridge - 0.10), (ym - half_span * 0.50, z_eave + rise * 0.50 - 0.24), (ym + half_span * 0.50, z_eave + rise * 0.50 - 0.24)]:
            add_oriented_beam(
                bm, uv, col,
                Vector((px, py, pz - 0.42)),
                Vector((px + sign_x * 0.42, py, pz - 0.04)),
                0.052, 0.062, MAT_WOOD, ao_col(0.76, 0.06), ao_col(0.92),
            )


# ---------------------------------------------------------------------------
# Main model builder: pp_shop_bakery (Pass 2 Final)
# ---------------------------------------------------------------------------


def build_shop_bakery(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    wx0, wx1 = -3.25, 3.25
    wy0, wy1 = -2.60, 2.60

    z_plinth_top = 0.64
    z_gf_top = 3.10
    z_uf_top = 5.35
    z_eave = 5.20
    z_ridge = 8.10

    # 1) Buried battered granite foundation plinth (Z = -2.00 .. +0.59) + beveled water-table cap to +0.68 m
    add_frustum(
        bm, uv, col,
        wx0 - 0.20, wx1 + 0.20, wy0 - 0.20, wy1 + 0.20, FOOT_Z0,
        wx0 - 0.05, wx1 + 0.05, wy0 - 0.05, wy1 + 0.05, z_plinth_top - 0.05,
        MAT_STONE, ao_col(0.68, 0.08), ao_col(0.90, 0.03),
        cap_top=False, cap_bot=True,
    )
    # Chamfered stone water-table cap (Z = +0.59 .. +0.68)
    add_frustum(
        bm, uv, col,
        wx0 - 0.10, wx1 + 0.10, wy0 - 0.10, wy1 + 0.10, z_plinth_top - 0.05,
        wx0 - 0.03, wx1 + 0.03, wy0 - 0.03, wy1 + 0.03, z_plinth_top + 0.04,
        MAT_STONE, ao_col(0.84, 0.04), ao_col(0.98),
        cap_top=True, cap_bot=True,
    )

    # 2) Ground-floor warm ochre stucco body (Z = 0.55 .. 3.10) with awning & ground AO
    add_box(
        bm, uv, col,
        wx0, wx1, wy0, wy1,
        z_plinth_top, z_gf_top,
        MAT_OCHRE, ao_col(0.82, 0.05), ao_col(0.95),
        skip_faces={"bottom"},
    )

    # Ground-floor corner timber posts & bressummer band
    post_w = 0.11
    for px in (wx0, wx1):
        for py in (wy0, wy1):
            add_box(bm, uv, col, px - post_w, px + post_w, py - post_w, py + post_w, z_plinth_top, z_gf_top + 0.06, MAT_WOOD, ao_col(0.78, 0.06), ao_col(0.94))
    # Beveled timber bressummer fascia separating ground & jettied upper floor
    add_frustum(
        bm, uv, col,
        wx0 - 0.11, wx1 + 0.11, wy0 - 0.11, wy1 + 0.11, z_gf_top - 0.14,
        wx0 - 0.15, wx1 + 0.15, wy0 - 0.15, wy1 + 0.15, z_gf_top + 0.12,
        MAT_WOOD, ao_col(0.74, 0.06), ao_col(0.96),
    )

    # 3) Front (-Y) Bakery Storefront:
    # 3a) Wide recessed warm-lit bakery display window with bread & pastry shelf!
    dw_x0, dw_x1 = -2.85, 0.85
    dw_z0, dw_z1 = 0.98, 2.50
    # Paneled dark oak wainscot apron below display window
    add_box(bm, uv, col, dw_x0 - 0.10, dw_x1 + 0.10, wy0 - 0.10, wy0 + 0.02, z_plinth_top + 0.04, dw_z0, MAT_WOOD_DARK, ao_col(0.78, 0.05), ao_col(0.92))
    # Inset wainscot panels for craft detail
    for px0, px1 in [(-2.68, -1.78), (-1.46, -0.54), (-0.22, 0.68)]:
        add_box(bm, uv, col, px0, px1, wy0 - 0.12, wy0 - 0.08, z_plinth_top + 0.10, dw_z0 - 0.08, MAT_WOOD, ao_col(0.84), ao_col(0.95))

    # Warm-lit bakery interior glow backing
    add_box(bm, uv, col, dw_x0 + 0.06, dw_x1 - 0.06, wy0 - 0.02, wy0 + 0.02, dw_z0 + 0.04, dw_z1 - 0.04, MAT_GLASS, ao_col(0.90), ao_col(1.00, 0.0, 0.03))

    # Wooden bakery display counter & sculpted artisan bread/pastry silhouettes in window!
    add_box(bm, uv, col, dw_x0 + 0.06, dw_x1 - 0.06, wy0 - 0.14, wy0 - 0.01, dw_z0 + 0.04, dw_z0 + 0.14, MAT_WOOD, ao_col(0.84), ao_col(0.96))
    # Upper display shelf
    add_box(bm, uv, col, dw_x0 + 0.10, dw_x1 - 0.10, wy0 - 0.11, wy0 - 0.01, dw_z0 + 0.56, dw_z0 + 0.62, MAT_WOOD, ao_col(0.84), ao_col(0.96))
    # Sculpted golden sourdough boules (left & centre panes)
    for bx in (-2.42, -1.96, -1.16, -0.74):
        add_ellipsoid(bm, uv, col, Vector((bx, wy0 - 0.075, dw_z0 + 0.20)), 0.14, 0.065, 0.10, 6, 3, MAT_PASTRY, ao_col(0.84), ao_col(1.00), flatten_bottom=True)
    # Sculpted baguettes / long loaves (right pane & upper shelf)
    for bx, bz in [(0.16, dw_z0 + 0.19), (-2.18, dw_z0 + 0.67), (-0.98, dw_z0 + 0.67), (0.22, dw_z0 + 0.67)]:
        add_ellipsoid(bm, uv, col, Vector((bx, wy0 - 0.065, bz)), 0.24, 0.055, 0.075, 6, 3, MAT_PASTRY, ao_col(0.86), ao_col(1.00), flatten_bottom=True)

    # Thick timber surround frame, proud chamfered sill & mullions
    add_box(bm, uv, col, dw_x0 - 0.12, dw_x0 + 0.06, wy0 - 0.16, wy0 + 0.02, dw_z0, dw_z1 + 0.12, MAT_WOOD, ao_col(0.80), ao_col(0.96))
    add_box(bm, uv, col, dw_x1 - 0.06, dw_x1 + 0.12, wy0 - 0.16, wy0 + 0.02, dw_z0, dw_z1 + 0.12, MAT_WOOD, ao_col(0.80), ao_col(0.96))
    add_box(bm, uv, col, dw_x0 - 0.15, dw_x1 + 0.15, wy0 - 0.18, wy0 + 0.02, dw_z1 - 0.04, dw_z1 + 0.14, MAT_WOOD, ao_col(0.78), ao_col(0.96))
    add_frustum(
        bm, uv, col,
        dw_x0 - 0.17, dw_x1 + 0.17, wy0 - 0.24, wy0 + 0.02, dw_z0 - 0.07,
        dw_x0 - 0.14, dw_x1 + 0.14, wy0 - 0.20, wy0 + 0.02, dw_z0 + 0.06,
        MAT_WOOD, ao_col(0.78), ao_col(0.96),
    )
    for mx in (-1.62, -0.38):
        add_box(bm, uv, col, mx - 0.045, mx + 0.045, wy0 - 0.15, wy0 - 0.01, dw_z0 + 0.04, dw_z1 - 0.04, MAT_WOOD, ao_col(0.82), ao_col(0.96))
    add_box(bm, uv, col, dw_x0 + 0.04, dw_x1 - 0.04, wy0 - 0.14, wy0 - 0.01, dw_z1 - 0.42, dw_z1 - 0.34, MAT_WOOD, ao_col(0.82), ao_col(0.96))

    # 3b) Bold striped woven-canvas cantilevered awning (uses shop_bakery_awning.png!)
    awn_x0, awn_x1 = -3.02, 1.02
    awn_y_wall = wy0 - 0.08
    awn_y_front = wy0 - 1.05  # Y = -3.65 m
    awn_z_back = 2.94
    awn_z_front = 2.26
    awn_thick = 0.07

    # Top sloped canopy (single clean UV-mapped quad across U in [0, 1] -> 8 crisp woven stripes!)
    add_face(
        bm, uv, col,
        [
            Vector((awn_x0, awn_y_front, awn_z_front)),
            Vector((awn_x1, awn_y_front, awn_z_front)),
            Vector((awn_x1, awn_y_wall, awn_z_back)),
            Vector((awn_x0, awn_y_wall, awn_z_back)),
        ],
        MAT_AWNING,
        [ao_col(0.90), ao_col(0.90), ao_col(1.00), ao_col(1.00)],
        Vector((0.0, -0.68, 0.73)),
        explicit_uvs=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
    )
    # Hanging valance flap with aligned stripes (U in [0, 1])
    add_face(
        bm, uv, col,
        [
            Vector((awn_x0, awn_y_front, awn_z_front - 0.21)),
            Vector((awn_x1, awn_y_front, awn_z_front - 0.21)),
            Vector((awn_x1, awn_y_front, awn_z_front)),
            Vector((awn_x0, awn_y_front, awn_z_front)),
        ],
        MAT_AWNING,
        [ao_col(0.84), ao_col(0.84), ao_col(0.96), ao_col(0.96)],
        Vector((0.0, -1.0, 0.0)),
        explicit_uvs=[(0.0, 0.0), (1.0, 0.0), (1.0, 0.22), (0.0, 0.22)],
    )
    # Awning underside (deep shade AO >= 0.68 sRGB)
    add_face(
        bm, uv, col,
        [
            Vector((awn_x0, awn_y_wall, awn_z_back - awn_thick)),
            Vector((awn_x1, awn_y_wall, awn_z_back - awn_thick)),
            Vector((awn_x1, awn_y_front, awn_z_front - 0.18)),
            Vector((awn_x0, awn_y_front, awn_z_front - 0.18)),
        ],
        MAT_PLASTER,
        [ao_col(0.70, 0.08)] * 4,
        Vector((0.0, 0.4, -0.9)),
    )
    # Side canvas gussets (ember end-stripe UV sample u in [0.02, 0.10])
    for ax_e, exp_x in [(awn_x0, Vector((-1, 0, 0))), (awn_x1, Vector((1, 0, 0)))]:
        add_face(
            bm, uv, col,
            [
                Vector((ax_e, awn_y_front, awn_z_front - 0.21)),
                Vector((ax_e, awn_y_wall, awn_z_back - awn_thick)),
                Vector((ax_e, awn_y_wall, awn_z_back)),
                Vector((ax_e, awn_y_front, awn_z_front)),
            ],
            MAT_AWNING,
            [ao_col(0.82), ao_col(0.78), ao_col(0.96), ao_col(0.92)],
            exp_x,
            explicit_uvs=[(0.02, 0.0), (0.10, 0.0), (0.10, 0.8), (0.02, 0.8)],
        )
    # Timber awning roller housing against wall + forged-iron support brackets
    add_box(bm, uv, col, awn_x0 - 0.04, awn_x1 + 0.04, awn_y_wall - 0.08, wy0 + 0.02, awn_z_back - 0.08, awn_z_back + 0.06, MAT_WOOD, ao_col(0.78), ao_col(0.94))
    for bx in (awn_x0 + 0.18, awn_x1 - 0.18):
        add_oriented_beam(
            bm, uv, col,
            Vector((bx, awn_y_wall - 0.02, 1.72)),
            Vector((bx, awn_y_front + 0.14, awn_z_front - 0.12)),
            0.032, 0.032, MAT_INK, ao_col(0.80), ao_col(0.94),
        )

    # 3c) Hanging forged-iron & timber bakery pretzel sign between awning & door!
    add_bakery_sign(bm, uv, col, sx=1.18, wall_y=wy0, z_arm=2.92)

    # 3d) Recessed oak entry door with glazed transom + chamfered granite entry stoop
    dr_x0, dr_x1 = 1.40, 2.58
    dr_z0 = z_plinth_top + 0.02
    dr_z_door = 2.42
    dr_z_top = 2.86
    add_box(bm, uv, col, dr_x0 + 0.08, dr_x1 - 0.08, wy0 - 0.05, wy0 + 0.02, dr_z0, dr_z_door, MAT_WOOD_DARK, ao_col(0.80), ao_col(0.94))
    add_box(bm, uv, col, dr_x0 + 0.24, dr_x1 - 0.24, wy0 - 0.068, wy0 - 0.03, 1.56, 2.26, MAT_GLASS, ao_col(0.90), ao_col(1.00))
    # Brass door handle
    add_box(bm, uv, col, dr_x0 + 0.18, dr_x0 + 0.24, wy0 - 0.11, wy0 - 0.04, 1.32, 1.50, MAT_SUN, ao_col(0.90), ao_col(1.00))
    # Glazed transom with vertical mullion
    add_box(bm, uv, col, dr_x0 + 0.08, dr_x1 - 0.08, wy0 - 0.048, wy0 + 0.02, dr_z_door + 0.08, dr_z_top - 0.06, MAT_GLASS, ao_col(0.90), ao_col(1.00))
    add_box(bm, uv, col, 0.5 * (dr_x0 + dr_x1) - 0.025, 0.5 * (dr_x0 + dr_x1) + 0.025, wy0 - 0.09, wy0 - 0.02, dr_z_door + 0.07, dr_z_top - 0.05, MAT_WOOD, ao_col(0.84), ao_col(0.96))
    # Door casing
    add_box(bm, uv, col, dr_x0 - 0.08, dr_x0 + 0.09, wy0 - 0.16, wy0 + 0.02, dr_z0, dr_z_top + 0.06, MAT_WOOD, ao_col(0.80), ao_col(0.95))
    add_box(bm, uv, col, dr_x1 - 0.09, dr_x1 + 0.08, wy0 - 0.16, wy0 + 0.02, dr_z0, dr_z_top + 0.06, MAT_WOOD, ao_col(0.80), ao_col(0.95))
    add_box(bm, uv, col, dr_x0 - 0.12, dr_x1 + 0.12, wy0 - 0.18, wy0 + 0.02, dr_z_door - 0.02, dr_z_door + 0.09, MAT_WOOD, ao_col(0.82), ao_col(0.95))
    add_box(bm, uv, col, dr_x0 - 0.14, dr_x1 + 0.14, wy0 - 0.22, wy0 + 0.02, dr_z_top - 0.06, dr_z_top + 0.10, MAT_WOOD, ao_col(0.82), ao_col(0.96))

    # Chamfered 2-step granite entry stoop grounded deep to Z = -2.00 so it never floats on sloped streets!
    add_frustum(
        bm, uv, col,
        dr_x0 - 0.27, dr_x1 + 0.27, wy0 - 0.65, wy0 + 0.02, FOOT_Z0,
        dr_x0 - 0.21, dr_x1 + 0.21, wy0 - 0.57, wy0 + 0.02, z_plinth_top + 0.04,
        MAT_STONE, ao_col(0.68, 0.08), ao_col(0.96),
        cap_top=True, cap_bot=True,
    )
    add_frustum(
        bm, uv, col,
        dr_x0 - 0.20, dr_x1 + 0.20, wy0 - 0.99, wy0 - 0.56, FOOT_Z0,
        dr_x0 - 0.14, dr_x1 + 0.14, wy0 - 0.92, wy0 - 0.56, (z_plinth_top + 0.04) * 0.50,
        MAT_STONE, ao_col(0.66, 0.08), ao_col(0.94),
        cap_top=True, cap_bot=True,
    )

    # Corner café side window on -X ground floor
    add_shuttered_window(bm, uv, col, "left", wx0, -0.55, 1.72, 1.50, 1.25, shutters=False, flower_box=True)

    # 4) Upper floor in warm cream stucco (Z = 3.10 .. 5.35, jettied +0.08 m, under-eave AO)
    ux0, ux1 = wx0 - 0.08, wx1 + 0.08
    uy0, uy1 = wy0 - 0.08, wy1 + 0.08
    add_box(
        bm, uv, col,
        ux0, ux1, uy0, uy1,
        z_gf_top, z_uf_top,
        MAT_PLASTER, ao_col(0.90, 0.02), ao_col(0.82, 0.06),  # subtle under-eave shade at top!
        skip_faces={"bottom"},
    )

    # Gable end triangles on -X and +X (warm sunlit ochre stucco)
    ym = 0.5 * (uy0 + uy1)
    add_face(
        bm, uv, col,
        [Vector((ux0, uy1, z_uf_top - 0.12)), Vector((ux0, uy0, z_uf_top - 0.12)), Vector((ux0, ym, z_ridge - 0.05))],
        MAT_OCHRE, [ao_col(0.86, 0.04), ao_col(0.86, 0.04), ao_col(1.00, 0.0, 0.02)], Vector((-1, 0, 0)),
    )
    add_face(
        bm, uv, col,
        [Vector((ux1, uy0, z_uf_top - 0.12)), Vector((ux1, uy1, z_uf_top - 0.12)), Vector((ux1, ym, z_ridge - 0.05))],
        MAT_OCHRE, [ao_col(0.86, 0.04), ao_col(0.86, 0.04), ao_col(1.00, 0.0, 0.02)], Vector((1, 0, 0)),
    )

    # Exposed alpine half-timbering on upper floor & gables
    t_beam = 0.075
    for py, sign_y in [(uy0, -1.0), (uy1, 1.0)]:
        for px in (ux0, -0.05, ux1):
            add_box(bm, uv, col, px - t_beam, px + t_beam, py + sign_y * 0.06 - 0.06, py + sign_y * 0.06 + 0.06, z_gf_top, z_uf_top, MAT_WOOD, ao_col(0.84), ao_col(0.82, 0.05))
        for bz in (z_gf_top + 0.55, z_uf_top - 0.12):
            add_box(bm, uv, col, ux0 - 0.06, ux1 + 0.06, py + sign_y * 0.05 - 0.05, py + sign_y * 0.05 + 0.05, bz - 0.065, bz + 0.065, MAT_WOOD, ao_col(0.82), ao_col(0.94))
        add_oriented_beam(bm, uv, col, Vector((ux0 + 0.08, py + sign_y * 0.04, z_gf_top + 0.58)), Vector((ux0 + 0.72, py + sign_y * 0.04, z_uf_top - 0.14)), 0.055, 0.045, MAT_WOOD, ao_col(0.82), ao_col(0.92))
        add_oriented_beam(bm, uv, col, Vector((ux1 - 0.08, py + sign_y * 0.04, z_gf_top + 0.58)), Vector((ux1 - 0.72, py + sign_y * 0.04, z_uf_top - 0.14)), 0.055, 0.045, MAT_WOOD, ao_col(0.82), ao_col(0.92))

    for px, sign_x in [(ux0, -1.0), (ux1, 1.0)]:
        add_box(bm, uv, col, px + sign_x * 0.05 - 0.05, px + sign_x * 0.05 + 0.05, uy0 - 0.06, uy1 + 0.06, z_uf_top - 0.18, z_uf_top - 0.02, MAT_WOOD, ao_col(0.82), ao_col(0.95))
        z_col = z_uf_top + 1.20
        half_col = (uy1 - ym) * (1.0 - (z_col - z_uf_top) / (z_ridge - z_uf_top))
        add_box(bm, uv, col, px + sign_x * 0.04 - 0.04, px + sign_x * 0.04 + 0.04, ym - half_col, ym + half_col, z_col - 0.06, z_col + 0.06, MAT_WOOD, ao_col(0.86), ao_col(0.96))
        add_box(bm, uv, col, px + sign_x * 0.04 - 0.04, px + sign_x * 0.04 + 0.04, ym - 0.07, ym + 0.07, z_uf_top - 0.10, z_ridge - 0.18, MAT_WOOD, ao_col(0.86), ao_col(0.98))

    # 5) Upper & side/rear windows
    add_shuttered_window(bm, uv, col, "front", uy0, -1.65, 4.30, 1.02, 1.18, shutters=True, flower_box=True)
    add_shuttered_window(bm, uv, col, "front", uy0, 1.65, 4.30, 1.02, 1.18, shutters=True, flower_box=True)
    add_shuttered_window(bm, uv, col, "left", ux0, 0.0, 4.30, 0.96, 1.12, shutters=True, flower_box=False)
    add_shuttered_window(bm, uv, col, "left", ux0, 0.0, 6.20, 0.72, 0.84, shutters=False, flower_box=False)
    add_shuttered_window(bm, uv, col, "right", ux1, 0.0, 4.30, 0.92, 1.08, shutters=True, flower_box=False)
    add_shuttered_window(bm, uv, col, "back", wy1, -1.40, 1.85, 0.95, 1.05, shutters=True, flower_box=False)
    add_shuttered_window(bm, uv, col, "back", uy1, -1.45, 4.30, 0.96, 1.12, shutters=True, flower_box=False)
    add_shuttered_window(bm, uv, col, "back", uy1, 1.45, 4.30, 0.96, 1.12, shutters=True, flower_box=False)

    # 6) Steep gabled terracotta-tile roof with +0.55 m overhanging eaves, rafters & corbels
    ex0, ex1 = wx0 - 0.55, wx1 + 0.55
    ey0, ey1 = wy0 - 0.55, wy1 + 0.55
    add_gable_roof_x(bm, uv, col, ex0, ex1, ey0, ey1, z_eave, z_ridge, wx0, wx1, wy0, wy1, thick=0.24)

    # 7) Chunky chamfered stone chimney with terracotta pots reaching Z = +8.40 m
    ch_x, ch_y = 1.65, 1.05
    ch_z_base = 6.05
    ch_z_neck = 8.00
    add_box(bm, uv, col, ch_x - 0.40, ch_x + 0.40, ch_y - 0.40, ch_y + 0.40, ch_z_base, ch_z_neck, MAT_STONE, ao_col(0.80, 0.05), ao_col(0.95))
    # Lower chamfered corbel flare
    add_frustum(
        bm, uv, col,
        ch_x - 0.40, ch_x + 0.40, ch_y - 0.40, ch_y + 0.40, ch_z_neck,
        ch_x - 0.50, ch_x + 0.50, ch_y - 0.50, ch_y + 0.50, ch_z_neck + 0.12,
        MAT_STONE, ao_col(0.82, 0.04), ao_col(0.98),
        cap_top=False, cap_bot=False,
    )
    # Upper chamfered cap bevel
    add_frustum(
        bm, uv, col,
        ch_x - 0.50, ch_x + 0.50, ch_y - 0.50, ch_y + 0.50, ch_z_neck + 0.12,
        ch_x - 0.44, ch_x + 0.44, ch_y - 0.44, ch_y + 0.44, ch_z_neck + 0.22,
        MAT_STONE, ao_col(0.88), ao_col(1.00, 0.0, 0.02),
    )
    # Twin terracotta chimney pots topping out at Z = 8.40 m
    for pot_dx in (-0.17, 0.17):
        add_cylinder_z(
            bm, uv, col, ch_x + pot_dx, ch_y,
            ch_z_neck + 0.20, 8.40, 0.11, 0.095, 8,
            MAT_ROOF, ao_col(0.88), ao_col(1.00),
        )

    # Every face is already wound strictly outward by add_face; do NOT call
    # bmesh.ops.recalc_face_normals on disconnected/overlapping box faces.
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

    # Selective sharp creases at 46 deg so beveled/sculpted parts stay smooth & corners crisp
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

    # Rewrite image URIs to ../textures/shop_bakery_*.png & clean stray copies
    tex_map = {
        "stone": "shop_bakery_stone.png",
        "plaster": "shop_bakery_plaster.png",
        "wood": "shop_bakery_wood.png",
        "roof": "shop_bakery_roof.png",
        "awning": "shop_bakery_awning.png",
    }
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        chosen = "shop_bakery_stone.png"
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
        assert u.startswith("../textures/shop_bakery_"), f"unexpected image URI: {u}"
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

    # Verify every closed manifold sub-shell is consistently oriented with positive signed volume
    from collections import defaultdict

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
    }


# ---------------------------------------------------------------------------
# 3-panel final preview sheet (Front 3/4 + Rear/Side 3/4 + 12 deg town slope)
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
    """3-panel Cycles preview:
    1) Left:   Front-Left 3/4 Hero (storefront, striped awning, bread window, pretzel sign)
    2) Centre: Rear-Right 3/4 (corner window, chimney w/ pots, half-timbering, rafters)
    3) Right:  12-degree Town Street Slope Test (proving uphill storefront stays clear and
               downhill -2.00 m granite plinth stays 100% buried with zero hovering gap)
    """
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    placements = [
        (obj, -11.4, -32.0, "hero_front34"),
        (obj, 0.0, 142.0, "rear_side34"),
        (obj, 11.6, -24.0, "slope_grounding"),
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

    # Translucent Z = 0 datum plane under panels 1 & 2
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-5.7, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (23.0, 13.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("MeadowDatum", (0.28, 0.42, 0.24, 1.0), alpha=0.45))
    created.append(gplane)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-5.7, -6.45, 0.0))
    dline = bpy.context.active_object
    dline.scale = (23.0, 0.06, 0.06)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95))
    created.append(dline)

    # 12-degree town street slope mesh under panel 3 (upper face sits at Z = -0.22 m
    # at building center X = 11.6, so uphill side stays below the +0.68 m granite
    # water-table cap and downhill -2.00 m plinth stays deeply buried with zero gap)
    slope_deg = 12.0
    slope_rad = math.radians(slope_deg)
    slope_thick = 3.6
    slope_z_at_center = -0.22
    slope_cz = slope_z_at_center - (slope_thick * 0.5) / math.cos(slope_rad)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(11.6, 0.0, slope_cz))
    slope = bpy.context.active_object
    slope.scale = (11.4, 10.6, slope_thick)
    slope.location = (11.6, 0.0, slope_cz)
    slope.rotation_euler = (0.0, -slope_rad, 0.0)
    slope.data.materials.append(_make_simple_mat("SlopeTest12", (0.34, 0.45, 0.28, 1.0), alpha=1.0))
    created.append(slope)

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
    scene.render.resolution_x = 2160
    scene.render.resolution_y = 820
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
    sun.data.energy = 2.65
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(48), 0.0, math.radians(-28))

    bpy.ops.object.light_add(type="AREA", location=(12.0, -24.0, 10.0))
    fill = bpy.context.active_object
    fill.data.energy = 900.0
    fill.data.size = 22.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(70), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.12
    height = span.z * 1.32
    vis_h = width * scene.render.resolution_y / scene.render.resolution_x
    if vis_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 160.0
    _aim_camera(cam, centre + Vector((0.0, -(span.y * 0.5 + 38.0), span.z * 0.65)), centre + Vector((0.0, 0.0, 0.15)))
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
    obj = build_shop_bakery(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_shop_bakery Pass 2 Final Summary ===")
    print(f"glTF:       {gltf_path}")
    print(f"Preview:    {preview_path}")
    print(f"Textures:   {', '.join(stats['textures'])}")
    print(f"Facing:     Blender -Y -> glTF +Z (matches pp_house_1 / pp_house_2)")
    print(f"AABB min:   X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m (glTF Y-up)")
    print(f"AABB max:   X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m (glTF Y-up)")
    print(f"Size:       W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried:     glTF Y = {mn[1]:.3f} m (target -2.000 m)")
    print(f"Triangles:  {stats['tris']} (target ~2,600-4,200)")
    print(f"Materials:  {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"Min COLOR_0 linear: {stats['min_color0_lin']:.4f} (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
