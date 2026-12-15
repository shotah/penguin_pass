# SPDX-License-Identifier: CC0-1.0
"""Pass 2 Final Polish for `pp_street_lamp` (Forged-Iron Town Streetlamp).

Classic European forged-iron streetlamp lining Millbrook Old Town streets,
Market Square, and the Waterfront Promenade.

Structural & visual contract (Blender Z-up, 1 unit = 1 m):
- Footprint: compact stepped octagonal granite curb plinth (~0.55 x 0.55 m)
  so it sits snugly at the street curb.
- Total height: +4.20 m exact above Z = 0.00 m (to pointed brass finial tip).
- Buried footing: solid octagonal stone pedestal footing extending down to
  Z = -0.80 m with a closed bottom cap (origin_at_base = false, lift_m = 0.0).
- Seamless 512x512 matte procedural textures in `godot/assets/penguin-pass/textures/`:
  - `street_lamp_iron.png`  — matte forged dark slate-iron (#263447 family)
  - `street_lamp_stone.png` — dressed curb granite ashlar
  - `street_lamp_glass.png` — warm glowing amber frosted lantern glass (#F7D57E -> #E4B254)
- Default smooth shading (`face.smooth = True`) + 44 deg `EDGE_SPLIT`, sleek
  ~900-1,600 triangle budget, OPAQUE single-sided matte PBR (roughness = 0.96,
  metallic = 0.0, specularFactor = 0.0), continuous linear COLOR_0 >= 0.27,
  zero node transforms.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_street_lamp.py"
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

ASSET_ID = "pp_street_lamp"
BURIED_Z0 = -0.80
TARGET_HEIGHT_Z = 4.20

TEX_IRON = "street_lamp_iron.png"
TEX_STONE = "street_lamp_stone.png"
TEX_GLASS = "street_lamp_glass.png"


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


def ao_col(v: float, warm: float = 0.0) -> tuple[float, float, float, float]:
    """Safe sRGB vertex AO colour (clamped >= 0.64 sRGB -> linear >= 0.36)."""
    v = max(0.64, min(1.0, v))
    return (
        clamp01(v + warm * 0.025),
        clamp01(v + warm * 0.010),
        clamp01(v - warm * 0.020),
        1.0,
    )


# ---------------------------------------------------------------------------
# Seamless 512x512 procedural matte painterly textures (sRGB luma 0.18..0.88)
# ---------------------------------------------------------------------------


def _periodic_value_noise(size: int, freq: int, seed: int) -> np.ndarray:
    """Tileable 2D value noise via bilinear-smoothstep interpolation."""
    rng = np.random.default_rng(seed)
    grid = rng.random((freq, freq), dtype=np.float32)

    coords = np.linspace(0.0, float(freq), size, endpoint=False, dtype=np.float32)
    ix0 = np.floor(coords).astype(np.int32) % freq
    ix1 = (ix0 + 1) % freq
    fx = coords - np.floor(coords)
    sx = fx * fx * (3.0 - 2.0 * fx)

    iy0 = ix0[:, None]
    iy1 = ix1[:, None]
    sy = sx[:, None]

    c00 = grid[iy0, ix0[None, :]]
    c10 = grid[iy0, ix1[None, :]]
    c01 = grid[iy1, ix0[None, :]]
    c11 = grid[iy1, ix1[None, :]]

    top = c00 * (1.0 - sx[None, :]) + c10 * sx[None, :]
    bot = c01 * (1.0 - sx[None, :]) + c11 * sx[None, :]
    return top * (1.0 - sy) + bot * sy


def _fbm_tileable(size: int, freqs: list[int], weights: list[float], seed: int) -> np.ndarray:
    acc = np.zeros((size, size), dtype=np.float32)
    w_sum = 0.0
    for k, (f, w) in enumerate(zip(freqs, weights)):
        acc += _periodic_value_noise(size, f, seed + k * 97) * w
        w_sum += w
    return acc / max(w_sum, 1e-6)


def _clamp_luma_srgb(rgb: np.ndarray, min_luma: float = 0.185, max_luma: float = 0.875) -> np.ndarray:
    rgb = np.clip(rgb, 0.0, 1.0)
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    low_mask = luma < min_luma
    if np.any(low_mask):
        delta = (min_luma - luma[low_mask])[:, None]
        rgb[low_mask] = np.clip(rgb[low_mask] + delta, 0.0, 1.0)
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    high_mask = luma > max_luma
    if np.any(high_mask):
        scale = (max_luma / np.maximum(luma[high_mask], 1e-5))[:, None]
        rgb[high_mask] = np.clip(rgb[high_mask] * scale, 0.0, 1.0)
    return rgb


def _save_srgb_png(rgb: np.ndarray, out_path: str) -> tuple[float, float]:
    """Save (H, W, 3) float32 sRGB array directly to an sRGB PNG via Blender Image API."""
    h, w, _ = rgb.shape
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    min_l, max_l = float(luma.min()), float(luma.max())

    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = np.clip(rgb, 0.0, 1.0)

    img = bpy.data.images.new(os.path.basename(out_path), width=w, height=h, alpha=False)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = out_path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    return min_l, max_l


def generate_textures() -> dict[str, str]:
    os.makedirs(TEX_DIR, exist_ok=True)
    size = 512
    paths: dict[str, str] = {}

    # 1. street_lamp_iron.png — matte forged dark slate-iron (#263447 family)
    # Subtle hammered cast-iron tonal variation + gentle vertical brushed sheen
    n_broad = _fbm_tileable(size, [4, 8, 16], [0.55, 0.30, 0.15], seed=4101)
    n_hammer = _fbm_tileable(size, [16, 32], [0.65, 0.35], seed=4109)
    u = np.linspace(0.0, 2.0 * math.pi, size, endpoint=False, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 2.0 * math.pi, size, endpoint=False, dtype=np.float32)[:, None]
    brush = 0.5 + 0.5 * np.sin(u * 12.0 + n_broad * 2.5)

    dark_iron = np.array(hex_srgb(0x233042), dtype=np.float32)
    mid_iron = np.array(hex_srgb(0x2B3B50), dtype=np.float32)
    edge_iron = np.array(hex_srgb(0x3E526C), dtype=np.float32)

    t_main = np.clip((n_broad - 0.25) / 0.55, 0.0, 1.0)
    iron_rgb = dark_iron * (1.0 - t_main[:, :, None]) + mid_iron * t_main[:, :, None]
    t_ham = np.clip((n_hammer - 0.52) / 0.38, 0.0, 1.0) * 0.42 + brush * 0.08
    iron_rgb = iron_rgb * (1.0 - t_ham[:, :, None]) + edge_iron * t_ham[:, :, None]
    iron_rgb = _clamp_luma_srgb(iron_rgb, min_luma=0.185, max_luma=0.38)
    iron_path = os.path.join(TEX_DIR, TEX_IRON)
    il0, il1 = _save_srgb_png(iron_rgb, iron_path)
    paths["iron"] = iron_path
    print(f"wrote {iron_path} (sRGB luma {il0:.3f}..{il1:.3f})")

    # 2. street_lamp_stone.png — dressed curb granite ashlar (4x4 running bond)
    rows, cols = 4, 4
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
    row_f = yy * rows
    row_i = np.floor(row_f).astype(np.int32)
    row_local = row_f - np.floor(row_f)

    col_f = xx * cols + (row_i % 2) * 0.5
    col_i = np.floor(col_f).astype(np.int32) % cols
    col_local = col_f - np.floor(col_f)

    rng = np.random.default_rng(4207)
    block_tone = rng.uniform(-0.06, 0.06, size=(rows, cols)).astype(np.float32)
    block_warm = rng.uniform(-0.02, 0.02, size=(rows, cols)).astype(np.float32)
    bt = block_tone[row_i % rows, col_i]
    bw = block_warm[row_i % rows, col_i]

    # Soft mortar joint mask & dressed bevel highlight along top of each course
    joint_h = np.minimum(row_local, 1.0 - row_local)
    joint_v = np.minimum(col_local, 1.0 - col_local)
    mortar = np.clip(1.0 - np.minimum(joint_h / 0.055, joint_v / 0.038), 0.0, 1.0)
    bevel_top = np.clip((row_local - 0.86) / 0.10, 0.0, 1.0) * (1.0 - mortar)

    s_noise = _fbm_tileable(size, [8, 16, 32], [0.50, 0.35, 0.15], seed=4219)
    granite_base = np.array(hex_srgb(0x8E98A3), dtype=np.float32)
    granite_hi = np.array(hex_srgb(0xAAB3BD), dtype=np.float32)
    mortar_col = np.array(hex_srgb(0x5E6772), dtype=np.float32)

    stone_rgb = granite_base[None, None, :] + (s_noise - 0.5)[:, :, None] * 0.10
    stone_rgb[:, :, 0] += bt + bw
    stone_rgb[:, :, 1] += bt
    stone_rgb[:, :, 2] += bt - bw * 0.6
    stone_rgb = stone_rgb * (1.0 - bevel_top[:, :, None] * 0.45) + granite_hi * (bevel_top[:, :, None] * 0.45)
    stone_rgb = stone_rgb * (1.0 - mortar[:, :, None] * 0.82) + mortar_col * (mortar[:, :, None] * 0.82)
    stone_rgb = _clamp_luma_srgb(stone_rgb, min_luma=0.26, max_luma=0.78)
    stone_path = os.path.join(TEX_DIR, TEX_STONE)
    sl0, sl1 = _save_srgb_png(stone_rgb, stone_path)
    paths["stone"] = stone_path
    print(f"wrote {stone_path} (sRGB luma {sl0:.3f}..{sl1:.3f})")

    # 3. street_lamp_glass.png — warm glowing amber frosted lantern glass (#F7D57E -> #E4B254)
    # Soft flame-center glow gradient + subtle frosted seeded-glass wave
    gx = (xx - 0.5) * 2.0
    gy = (yy - 0.48) * 2.0
    dist = np.sqrt(gx * gx * 0.85 + gy * gy * 0.95)
    glow = np.clip(1.0 - dist * 0.78, 0.0, 1.0)
    glow = glow * glow * (3.0 - 2.0 * glow)

    g_frost = _fbm_tileable(size, [6, 14, 28], [0.55, 0.30, 0.15], seed=4303)
    ripple = 0.5 + 0.5 * np.sin(v * 6.0 + g_frost * 3.0)

    amber_edge = np.array(hex_srgb(0xE4B254), dtype=np.float32)
    amber_core = np.array(hex_srgb(0xF7D57E), dtype=np.float32)
    amber_hot = np.array(hex_srgb(0xFCE6A2), dtype=np.float32)

    glass_rgb = amber_edge * (1.0 - glow[:, :, None]) + amber_core * glow[:, :, None]
    hot_t = np.clip((glow - 0.55) / 0.45, 0.0, 1.0) * 0.45
    glass_rgb = glass_rgb * (1.0 - hot_t[:, :, None]) + amber_hot * hot_t[:, :, None]
    glass_rgb += ((g_frost - 0.5) * 0.045 + (ripple - 0.5) * 0.020)[:, :, None]
    glass_rgb = _clamp_luma_srgb(glass_rgb, min_luma=0.58, max_luma=0.875)
    glass_path = os.path.join(TEX_DIR, TEX_GLASS)
    gl0, gl1 = _save_srgb_png(glass_rgb, glass_path)
    paths["glass"] = glass_path
    print(f"wrote {glass_path} (sRGB luma {gl0:.3f}..{gl1:.3f})")

    return paths


# ---------------------------------------------------------------------------
# Materials (3 textured matte PBR + 1 solid matte brass finial)
# ---------------------------------------------------------------------------

MAT_STONE = 0
MAT_IRON = 1
MAT_GLASS = 2
MAT_BRASS = 3

BRASS_HEX = 0xFFD166


def make_textured_matte_mat(name: str, image_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(image_path, check_existing=True)
    tex.image.reload()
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


def make_solid_matte_mat(name: str, hex_val: int) -> bpy.types.Material:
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
        make_textured_matte_mat("StreetLampStone", tex_paths["stone"]),
        make_textured_matte_mat("StreetLampIron", tex_paths["iron"]),
        make_textured_matte_mat("StreetLampGlass", tex_paths["glass"]),
        make_solid_matte_mat("StreetLampBrass", BRASS_HEX),
    ]


# ---------------------------------------------------------------------------
# BMesh geometry helpers (smooth-by-default, clean UVs, continuous vertex AO)
# ---------------------------------------------------------------------------


def _box_uv(p: Vector, n: Vector, uv_scale: float = 1.0) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x * uv_scale + 0.5, p.y * uv_scale + 0.5)
    if ax >= ay:
        return (p.y * uv_scale + 0.5, p.z * uv_scale)
    return (p.x * uv_scale + 0.5, p.z * uv_scale)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: list[bmesh.types.BMVert],
    mat_idx: int,
    expected_normal: Vector,
    vert_colors: list[tuple[float, float, float, float]],
    uv_scale: float = 1.0,
    explicit_uvs: list[tuple[float, float]] | None = None,
    smooth: bool = True,
) -> bmesh.types.BMFace | None:
    if len(verts) < 3:
        return None
    try:
        face = bm.faces.new(verts)
    except ValueError:
        return None
    face.normal_update()
    flipped = False
    if expected_normal.length > 1e-6 and face.normal.dot(expected_normal) < 0.0:
        face.normal_flip()
        face.normal_update()
        flipped = True
    face.material_index = mat_idx
    face.smooth = smooth
    n = face.normal.copy()

    # Map each BMVert to its authored color & optional UV so flipping preserves bindings
    col_by_v = {v: c for v, c in zip(verts, vert_colors)}
    uv_by_v = {v: uv for v, uv in zip(verts, explicit_uvs)} if explicit_uvs is not None else None
    _ = flipped
    for loop in face.loops:
        if uv_by_v is not None:
            loop[uv_layer].uv = uv_by_v[loop.vert]
        else:
            loop[uv_layer].uv = _box_uv(loop.vert.co, n, uv_scale)
        loop[col_layer] = col_by_v[loop.vert]
    return face


def add_lathe_profile(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    profile: list[tuple[float, float, int, tuple[float, float, float, float]]],
    sides: int,
    angle_offset: float = 0.0,
    flute_depth: float = 0.0,
    cap_bottom: bool = False,
    cap_top: bool = False,
    smooth: bool = True,
    uv_scale: float = 1.0,
    pane_uv: bool = False,
) -> None:
    """Build a rotational loft from (z, radius, mat_idx, col) rings with smooth per-ring AO.

    If `pane_uv` is True, each side panel maps cleanly to [0.06..0.94] x [0.06..0.94]
    across the full profile height so frosted glass glow centers on every pane.
    """
    rings: list[list[bmesh.types.BMVert]] = []
    for z, r, _mat, _col in profile:
        ring: list[bmesh.types.BMVert] = []
        for i in range(sides):
            ang = angle_offset + (2.0 * math.pi * i) / sides
            rr = r * (1.0 - flute_depth) if (flute_depth > 0.0 and i % 2 == 1) else r
            ring.append(bm.verts.new((rr * math.cos(ang), rr * math.sin(ang), z)))
        rings.append(ring)

    z_min = profile[0][0]
    z_span = max(profile[-1][0] - z_min, 1e-5)

    for r_idx in range(len(rings) - 1):
        r0 = rings[r_idx]
        r1 = rings[r_idx + 1]
        z0, rad0, mat0, col0 = profile[r_idx]
        z1, rad1, _mat1, col1 = profile[r_idx + 1]
        v0_norm = 0.06 + 0.88 * ((z0 - z_min) / z_span)
        v1_norm = 0.06 + 0.88 * ((z1 - z_min) / z_span)
        for i in range(sides):
            j = (i + 1) % sides
            v00, v01 = r0[i], r0[j]
            v11, v10 = r1[j], r1[i]
            mid = (v00.co + v01.co + v11.co + v10.co) * 0.25
            radial = Vector((mid.x, mid.y, 0.0))
            radial = radial.normalized() if radial.length > 1e-6 else Vector((1.0, 0.0, 0.0))
            dz = z1 - z0
            dr = rad1 - rad0
            out_n = Vector((radial.x * dz, radial.y * dz, -dr))
            out_n = out_n.normalized() if out_n.length > 1e-6 else radial

            ex_uv = None
            if pane_uv:
                ex_uv = [(0.06, v0_norm), (0.94, v0_norm), (0.94, v1_norm), (0.06, v1_norm)]

            add_face(
                bm,
                uv_layer,
                col_layer,
                [v00, v01, v11, v10],
                mat0,
                out_n,
                [col0, col0, col1, col1],
                uv_scale=uv_scale,
                explicit_uvs=ex_uv,
                smooth=smooth,
            )

    if cap_bottom and len(rings) > 0:
        z0, _r0, mat0, col0 = profile[0]
        ctr = bm.verts.new((0.0, 0.0, z0))
        r0 = rings[0]
        for i in range(sides):
            j = (i + 1) % sides
            add_face(
                bm,
                uv_layer,
                col_layer,
                [ctr, r0[j], r0[i]],
                mat0,
                Vector((0.0, 0.0, -1.0)),
                [col0, col0, col0],
                uv_scale=uv_scale,
                smooth=smooth,
            )

    if cap_top and len(rings) > 0:
        z1, _r1, mat1, col1 = profile[-1]
        ctr = bm.verts.new((0.0, 0.0, z1))
        r1 = rings[-1]
        for i in range(sides):
            j = (i + 1) % sides
            add_face(
                bm,
                uv_layer,
                col_layer,
                [ctr, r1[i], r1[j]],
                mat1,
                Vector((0.0, 0.0, 1.0)),
                [col1, col1, col1],
                uv_scale=uv_scale,
                smooth=smooth,
            )


def add_prism_between(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    r0: float,
    r1: float,
    sides: int,
    mat_idx: int,
    col0: tuple[float, float, float, float],
    col1: tuple[float, float, float, float] | None = None,
    cap_start: bool = True,
    cap_end: bool = True,
    smooth: bool = True,
) -> None:
    if col1 is None:
        col1 = col0
    axis = p1 - p0
    length = axis.length
    if length < 1e-6:
        return
    z_dir = axis / length
    ref = Vector((0.0, 0.0, 1.0)) if abs(z_dir.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    x_dir = ref.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()

    ring0: list[bmesh.types.BMVert] = []
    ring1: list[bmesh.types.BMVert] = []
    for i in range(sides):
        ang = (2.0 * math.pi * i) / sides + math.pi / sides
        d = x_dir * math.cos(ang) + y_dir * math.sin(ang)
        ring0.append(bm.verts.new(p0 + d * r0))
        ring1.append(bm.verts.new(p1 + d * r1))

    for i in range(sides):
        j = (i + 1) % sides
        mid = (ring0[i].co + ring0[j].co + ring1[j].co + ring1[i].co) * 0.25
        c_line = p0 + z_dir * ((mid - p0).dot(z_dir))
        out_n = (mid - c_line).normalized()
        add_face(
            bm,
            uv_layer,
            col_layer,
            [ring0[i], ring0[j], ring1[j], ring1[i]],
            mat_idx,
            out_n,
            [col0, col0, col1, col1],
            uv_scale=1.5,
            smooth=smooth,
        )

    if cap_start:
        add_face(
            bm,
            uv_layer,
            col_layer,
            list(reversed(ring0)),
            mat_idx,
            -z_dir,
            [col0] * sides,
            uv_scale=1.5,
            smooth=smooth,
        )
    if cap_end:
        add_face(
            bm,
            uv_layer,
            col_layer,
            ring1,
            mat_idx,
            z_dir,
            [col1] * sides,
            uv_scale=1.5,
            smooth=smooth,
        )


def add_curved_tube(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    points: list[Vector],
    radii: list[float],
    sides: int,
    mat_idx: int,
    colors: list[tuple[float, float, float, float]],
    cap_ends: bool = True,
) -> None:
    if len(points) < 2:
        return
    rings: list[list[bmesh.types.BMVert]] = []
    tangents: list[Vector] = []
    for k, pt in enumerate(points):
        if k == 0:
            t = (points[1] - points[0]).normalized()
        elif k == len(points) - 1:
            t = (points[-1] - points[-2]).normalized()
        else:
            t = (points[k + 1] - points[k - 1]).normalized()
        tangents.append(t)
        side_y = Vector((0.0, 1.0, 0.0))
        if abs(t.dot(side_y)) > 0.95:
            side_y = Vector((1.0, 0.0, 0.0))
        n_dir = side_y.cross(t).normalized()
        b_dir = t.cross(n_dir).normalized()
        r = radii[k]
        ring = []
        for i in range(sides):
            ang = (2.0 * math.pi * i) / sides
            ring.append(bm.verts.new(pt + (n_dir * math.cos(ang) + b_dir * math.sin(ang)) * r))
        rings.append(ring)

    for k in range(len(rings) - 1):
        r0 = rings[k]
        r1 = rings[k + 1]
        c0 = colors[k]
        c1 = colors[k + 1]
        c_mid = (points[k] + points[k + 1]) * 0.5
        for i in range(sides):
            j = (i + 1) % sides
            f_mid = (r0[i].co + r0[j].co + r1[j].co + r1[i].co) * 0.25
            out_n = (f_mid - c_mid).normalized()
            add_face(
                bm,
                uv_layer,
                col_layer,
                [r0[i], r0[j], r1[j], r1[i]],
                mat_idx,
                out_n,
                [c0, c0, c1, c1],
                uv_scale=2.0,
                smooth=True,
            )

    if cap_ends:
        add_face(bm, uv_layer, col_layer, list(reversed(rings[0])), mat_idx, -tangents[0], [colors[0]] * sides, smooth=True)
        add_face(bm, uv_layer, col_layer, rings[-1], mat_idx, tangents[-1], [colors[-1]] * sides, smooth=True)


# ---------------------------------------------------------------------------
# Build `pp_street_lamp` Pass 2 Final Mesh (~1,300 tris, smooth-by-default)
# ---------------------------------------------------------------------------


def build_street_lamp(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    oct_rot = math.pi / 8.0   # flat faces on +/-X and +/-Y -> 0.547 x 0.547 m curb footprint
    hex_rot = math.pi / 6.0   # flat lantern panes facing +/-X

    # 1. Buried octagonal granite footing (-0.80 .. 0.00 m) + stepped curb plinth (0.00 .. 0.59 m)
    # Continuous ground-contact AO darkening below Z = 0, brightening to sunlit dressed cap
    plinth_profile = [
        (BURIED_Z0, 0.296, MAT_STONE, ao_col(0.66)),  # buried footing bottom (-0.80 m)
        (-0.06,     0.296, MAT_STONE, ao_col(0.75)),  # sub-grade collar
        (0.00,      0.296, MAT_STONE, ao_col(0.81)),  # Z = 0.00 m curb datum
        (0.24,      0.286, MAT_STONE, ao_col(0.90)),  # lower granite curb block
        (0.30,      0.236, MAT_STONE, ao_col(0.99)),  # sunlit chamfered step bevel
        (0.50,      0.222, MAT_STONE, ao_col(0.91)),  # upper octagonal pedestal riser
        (0.57,      0.176, MAT_STONE, ao_col(1.00)),  # dressed water-table cap
        (0.59,      0.168, MAT_STONE, ao_col(0.88)),  # recessed iron base seat
    ]
    add_lathe_profile(
        bm,
        uv_layer,
        col_layer,
        plinth_profile,
        sides=8,
        angle_offset=oct_rot,
        cap_bottom=True,
        cap_top=True,
        smooth=True,  # 45 deg oct corners split cleanly by 44 deg EDGE_SPLIT
        uv_scale=0.95,
    )

    # 2. Cast-iron molded pedestal base & lower decorative collar ring (0.58 .. 1.13 m)
    base_iron_profile = [
        (0.58, 0.192, MAT_IRON, ao_col(0.76)),  # base contact AO
        (0.64, 0.186, MAT_IRON, ao_col(0.88)),
        (0.69, 0.150, MAT_IRON, ao_col(0.96)),
        (0.74, 0.142, MAT_IRON, ao_col(0.88)),
        (0.98, 0.114, MAT_IRON, ao_col(0.90)),
        # Bold turned lower cast-iron collar ring
        (1.01, 0.148, MAT_IRON, ao_col(0.96)),
        (1.05, 0.154, MAT_IRON, ao_col(1.00)),
        (1.09, 0.142, MAT_IRON, ao_col(0.94)),
        (1.13, 0.098, MAT_IRON, ao_col(0.84)),
    ]
    add_lathe_profile(
        bm,
        uv_layer,
        col_layer,
        base_iron_profile,
        sides=12,
        cap_bottom=True,
        cap_top=True,
        smooth=True,
        uv_scale=1.3,
    )

    # 3. Tapered 16-sided fluted forged-iron shaft (1.12 .. 2.86 m)
    shaft_profile = [
        (1.12, 0.094, MAT_IRON, ao_col(0.86)),
        (2.00, 0.077, MAT_IRON, ao_col(0.93)),
        (2.86, 0.062, MAT_IRON, ao_col(0.96)),
    ]
    add_lathe_profile(
        bm,
        uv_layer,
        col_layer,
        shaft_profile,
        sides=16,
        flute_depth=0.14,
        cap_bottom=False,
        cap_top=False,
        smooth=True,
        uv_scale=1.5,
    )

    # Mid-shaft cast-iron collar ring (1.96 .. 2.10 m)
    mid_collar_profile = [
        (1.96, 0.078, MAT_IRON, ao_col(0.84)),
        (2.00, 0.106, MAT_IRON, ao_col(0.98)),
        (2.04, 0.108, MAT_IRON, ao_col(1.00)),
        (2.08, 0.098, MAT_IRON, ao_col(0.94)),
        (2.10, 0.076, MAT_IRON, ao_col(0.86)),
    ]
    add_lathe_profile(
        bm,
        uv_layer,
        col_layer,
        mid_collar_profile,
        sides=12,
        cap_bottom=False,
        cap_top=False,
        smooth=True,
        uv_scale=1.6,
    )

    # 4. Upper neck collar & lantern cradle seat (2.82 .. 3.16 m)
    upper_collar_profile = [
        (2.82, 0.064, MAT_IRON, ao_col(0.84)),
        (2.86, 0.108, MAT_IRON, ao_col(0.97)),
        (2.91, 0.114, MAT_IRON, ao_col(1.00)),
        (2.96, 0.090, MAT_IRON, ao_col(0.88)),
        (3.03, 0.088, MAT_IRON, ao_col(0.88)),
        (3.08, 0.132, MAT_IRON, ao_col(0.95)),
        (3.13, 0.158, MAT_IRON, ao_col(0.90)),
        (3.16, 0.152, MAT_IRON, ao_col(0.84)),
    ]
    add_lathe_profile(
        bm,
        uv_layer,
        col_layer,
        upper_collar_profile,
        sides=12,
        cap_bottom=False,
        cap_top=True,
        smooth=True,
        uv_scale=1.6,
    )

    # 5. Subtle forged-iron scroll crossbar (ladder rest) at Z = 2.74 m along X
    bar_z = 2.74
    bar_half_x = 0.265
    add_prism_between(
        bm,
        uv_layer,
        col_layer,
        Vector((-bar_half_x, 0.0, bar_z)),
        Vector((bar_half_x, 0.0, bar_z)),
        r0=0.020,
        r1=0.020,
        sides=8,
        mat_idx=MAT_IRON,
        col0=ao_col(0.96),
        col1=ao_col(0.96),
    )
    for sx in (-1.0, 1.0):
        # Turned brass finial knobs on crossbar tips
        add_prism_between(
            bm,
            uv_layer,
            col_layer,
            Vector((sx * (bar_half_x - 0.01), 0.0, bar_z)),
            Vector((sx * (bar_half_x + 0.032), 0.0, bar_z)),
            r0=0.030,
            r1=0.014,
            sides=8,
            mat_idx=MAT_BRASS,
            col0=ao_col(0.94, warm=0.5),
            col1=ao_col(1.00, warm=0.8),
        )
        # Graceful S-scroll bracket curving from shaft up to crossbar underside
        scroll_pts = [
            Vector((sx * 0.056, 0.0, 2.52)),
            Vector((sx * 0.120, 0.0, 2.57)),
            Vector((sx * 0.178, 0.0, 2.65)),
            Vector((sx * 0.220, 0.0, bar_z - 0.008)),
        ]
        scroll_r = [0.016, 0.015, 0.014, 0.015]
        scroll_c = [ao_col(0.86), ao_col(0.93), ao_col(0.97), ao_col(0.95)]
        add_curved_tube(
            bm,
            uv_layer,
            col_layer,
            scroll_pts,
            scroll_r,
            sides=6,
            mat_idx=MAT_IRON,
            colors=scroll_c,
        )

    # 6. Classic hexagonal lantern housing (Z = 3.15 .. 3.78 m)
    lower_bezel_profile = [
        (3.15, 0.145, MAT_IRON, ao_col(0.82)),
        (3.20, 0.198, MAT_IRON, ao_col(0.94)),
        (3.24, 0.204, MAT_IRON, ao_col(0.99)),
        (3.26, 0.190, MAT_BRASS, ao_col(0.98, warm=0.6)),
        (3.28, 0.184, MAT_BRASS, ao_col(0.95, warm=0.5)),
    ]
    add_lathe_profile(
        bm,
        uv_layer,
        col_layer,
        lower_bezel_profile,
        sides=6,
        angle_offset=hex_rot,
        cap_bottom=True,
        cap_top=True,
        smooth=True,
        uv_scale=1.6,
    )

    # Warm glowing matte amber glass panes (tapered hexagonal frustum with per-pane glow UVs)
    glass_z0, glass_r0 = 3.25, 0.172
    glass_z1, glass_r1 = 3.75, 0.246
    glass_profile = [
        (glass_z0, glass_r0, MAT_GLASS, ao_col(0.94, warm=0.5)),
        (0.5 * (glass_z0 + glass_z1), 0.5 * (glass_r0 + glass_r1), MAT_GLASS, ao_col(1.00, warm=0.8)),
        (glass_z1, glass_r1, MAT_GLASS, ao_col(0.93, warm=0.5)),
    ]
    add_lathe_profile(
        bm,
        uv_layer,
        col_layer,
        glass_profile,
        sides=6,
        angle_offset=hex_rot,
        cap_bottom=True,
        cap_top=True,
        smooth=True,
        pane_uv=True,
    )

    # 6 bold forged-iron corner mullions framing the hexagonal glass panes
    for i in range(6):
        ang = hex_rot + (2.0 * math.pi * i) / 6.0
        ca, sa = math.cos(ang), math.sin(ang)
        p_bot = Vector((ca * (glass_r0 + 0.014), sa * (glass_r0 + 0.014), 3.21))
        p_top = Vector((ca * (glass_r1 + 0.016), sa * (glass_r1 + 0.016), 3.78))
        add_prism_between(
            bm,
            uv_layer,
            col_layer,
            p_bot,
            p_top,
            r0=0.022,
            r1=0.024,
            sides=4,
            mat_idx=MAT_IRON,
            col0=ao_col(0.90),
            col1=ao_col(0.96),
            smooth=True,
        )
        # Ornamental corner lug at top of each mullion under the pagoda eave
        p_lug0 = Vector((ca * (glass_r1 + 0.018), sa * (glass_r1 + 0.018), 3.73))
        p_lug1 = Vector((ca * (glass_r1 + 0.044), sa * (glass_r1 + 0.044), 3.78))
        add_prism_between(
            bm,
            uv_layer,
            col_layer,
            p_lug0,
            p_lug1,
            r0=0.017,
            r1=0.011,
            sides=4,
            mat_idx=MAT_IRON,
            col0=ao_col(0.86),
            col1=ao_col(0.98),
            smooth=True,
        )

    # 7. Flared iron pagoda roof cap (Z = 3.73 .. 4.07 m)
    roof_profile = [
        (3.73, 0.256, MAT_IRON, ao_col(0.78)),           # under-eave shadow AO
        (3.76, 0.278, MAT_BRASS, ao_col(0.96, warm=0.6)),  # subtle brass cornice rim
        (3.78, 0.318, MAT_IRON, ao_col(0.96)),           # bold flared pagoda eave bottom
        (3.81, 0.314, MAT_IRON, ao_col(0.99)),           # sunlit fascia lip
        (3.87, 0.222, MAT_IRON, ao_col(0.94)),           # concave pagoda sweep lower
        (3.94, 0.140, MAT_IRON, ao_col(0.97)),           # concave pagoda sweep upper
        (4.00, 0.088, MAT_IRON, ao_col(0.90)),           # roof crown neck
        (4.04, 0.098, MAT_IRON, ao_col(1.00)),           # upper vent cap overhang
        (4.07, 0.056, MAT_IRON, ao_col(0.96)),           # finial seat
    ]
    add_lathe_profile(
        bm,
        uv_layer,
        col_layer,
        roof_profile,
        sides=6,
        angle_offset=hex_rot,
        cap_bottom=True,
        cap_top=True,
        smooth=True,
        uv_scale=1.3,
    )

    # 6 bold pagoda hip ribs riding up the roof corners
    for i in range(6):
        ang = hex_rot + (2.0 * math.pi * i) / 6.0
        ca, sa = math.cos(ang), math.sin(ang)
        rib_pts = [
            Vector((ca * 0.320, sa * 0.320, 3.79)),
            Vector((ca * 0.226, sa * 0.226, 3.87)),
            Vector((ca * 0.144, sa * 0.144, 3.94)),
            Vector((ca * 0.090, sa * 0.090, 4.00)),
        ]
        rib_c = [ao_col(0.98), ao_col(0.96), ao_col(0.98), ao_col(1.00)]
        add_curved_tube(
            bm,
            uv_layer,
            col_layer,
            rib_pts,
            [0.015, 0.013, 0.011, 0.010],
            sides=4,
            mat_idx=MAT_IRON,
            colors=rib_c,
        )

    # 8. Pointed brass finial (Z = 4.06 .. 4.20 m exact)
    finial_profile = [
        (4.06, 0.044, MAT_BRASS, ao_col(0.90, warm=0.5)),
        (4.09, 0.054, MAT_BRASS, ao_col(1.00, warm=0.8)),  # brass orb equator
        (4.12, 0.036, MAT_BRASS, ao_col(0.97, warm=0.7)),
        (4.15, 0.022, MAT_BRASS, ao_col(0.99, warm=0.7)),
        (TARGET_HEIGHT_Z, 0.004, MAT_BRASS, ao_col(1.00, warm=0.8)),  # crisp spire tip at 4.20 m
    ]
    add_lathe_profile(
        bm,
        uv_layer,
        col_layer,
        finial_profile,
        sides=8,
        cap_bottom=True,
        cap_top=True,
        smooth=True,
        uv_scale=2.0,
    )

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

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
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    # Apply default smooth shading + 44 deg EDGE_SPLIT for silky turned iron & crisp facets
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(44.0)
    mod.use_edge_sharp = True
    bpy.ops.object.modifier_apply(modifier=mod.name)

    if obj.data.color_attributes:
        obj.data.color_attributes.active_color = obj.data.color_attributes[0]
        obj.data.color_attributes.render_color_index = 0

    return obj


# ---------------------------------------------------------------------------
# glTF export & verification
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

    # Point external texture URIs strictly to ../textures/street_lamp_*.png and remove stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "stone" in raw:
            name = TEX_STONE
        elif "glass" in raw:
            name = TEX_GLASS
        else:
            name = TEX_IRON
        img["uri"] = f"../textures/{name}"
        img["name"] = name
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
        if "baseColorTexture" in pbr:
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        elif mat.get("name") == "StreetLampBrass":
            pbr["baseColorFactor"] = list(hex_lin_rgba(BRASS_HEX))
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

    uris = []
    for img in doc.get("images", []):
        uri = img.get("uri", "")
        assert uri.startswith("../textures/street_lamp_"), f"bad texture URI: {uri}"
        resolved = os.path.normpath(os.path.join(os.path.dirname(path), uri))
        assert os.path.isfile(resolved), f"missing external texture: {resolved}"
        uris.append(uri)
    assert len(uris) == 3, f"expected 3 external textures, got {uris}"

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

    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    assert abs(mn[1] - BURIED_Z0) < 1e-3, f"expected buried depth {BURIED_Z0:.3f} m, got {mn[1]:.4f}"
    assert abs(mx[1] - TARGET_HEIGHT_Z) < 0.02, f"expected height {TARGET_HEIGHT_Z:.2f} m, got {mx[1]:.4f}"
    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "tris": total_tris,
        "min_color0_lin": min_c0,
        "materials": len(doc.get("materials", [])),
        "textures": uris,
    }


# ---------------------------------------------------------------------------
# Final 3-panel preview sheet (Full silhouette + Lantern close-up + 35 deg slope test)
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


def _render_panel(scene: bpy.types.Scene, path: str) -> None:
    scene.render.filepath = path
    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 32
            bpy.ops.render.render(write_still=True)
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"Failed to render {path}")


def _stitch_panels(panel_paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in panel_paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    gap = 4
    out_w = w * len(imgs) + gap * (len(imgs) - 1)
    canvas = np.ones((h, out_w, 4), dtype=np.float32)
    canvas[:, :, :3] = 0.86

    for idx, img in enumerate(imgs):
        arr = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
        x0 = idx * (w + gap)
        canvas[:, x0 : x0 + w, :] = arr
        bpy.data.images.remove(img)

    out_img = bpy.data.images.new("FinalSheet", width=out_w, height=h, alpha=True)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.filepath_raw = out_path
    out_img.file_format = "PNG"
    out_img.save()
    bpy.data.images.remove(out_img)

    for p in panel_paths:
        if os.path.exists(p):
            os.remove(p)


def render_final_preview(obj: bpy.types.Object) -> str:
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    p1 = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p1.png")
    p2 = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p2.png")
    p3 = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p3.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    dup = obj.copy()
    dup.name = "PreviewLamp"
    dup.location = (0.0, 0.0, 0.0)
    dup.rotation_euler = (0.0, 0.0, math.radians(-24.0))
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)

    # Panel 1 helpers: translucent Z = 0.0 curb datum plane + front white datum rule
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (2.6, 2.6, 1.0)
    gplane.data.materials.append(_make_simple_mat("CurbDatum", (0.36, 0.44, 0.34, 1.0), alpha=0.35))

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -1.28, 0.0))
    dline = bpy.context.active_object
    dline.scale = (2.6, 0.025, 0.025)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95))

    # Panel 3 helper: solid 35-degree pitched alpine turf/curb slope passing through (0, 0, 0)
    slope_thick = 2.6
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    slope = bpy.context.active_object
    slope.scale = (3.8, 2.8, slope_thick)
    # Pivot about top-center (0, 0, 0) at 35 degrees along X so downhill side drops to -Z
    ang35 = math.radians(35.0)
    slope.location = (-0.5 * slope_thick * math.sin(ang35), 0.0, -0.5 * slope_thick * math.cos(ang35))
    slope.rotation_euler = (0.0, ang35, 0.0)
    slope.data.materials.append(_make_simple_mat("SlopeGround", (0.31, 0.45, 0.25, 1.0), alpha=1.0))
    slope.hide_render = True

    bpy.context.view_layer.update()

    scene = bpy.context.scene
    scene.render.resolution_x = 560
    scene.render.resolution_y = 840
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.50, 0.64, 0.76, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.6
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(44), 0.0, math.radians(-30))

    bpy.ops.object.light_add(type="AREA", location=(4.5, -7.0, 4.5))
    fill = bpy.context.active_object
    fill.data.energy = 260.0
    fill.data.size = 6.0
    fill.data.color = (0.86, 0.93, 1.0)
    fill.rotation_euler = (math.radians(65), 0.0, math.radians(32))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "VERTICAL"
    cam.data.clip_start = 0.1
    cam.data.clip_end = 60.0
    scene.camera = cam

    # Panel 1: Full silhouette (-0.80 m footing to +4.20 m finial)
    cam.data.ortho_scale = 5.65
    _aim_camera(cam, Vector((0.0, -9.0, 2.35)), Vector((0.0, 0.0, 1.72)))
    _render_panel(scene, p1)

    # Panel 2: Close-up of hexagonal lantern head, frosted amber glass, pagoda roof & brass finial
    gplane.hide_render = True
    dline.hide_render = True
    cam.data.ortho_scale = 1.90
    _aim_camera(cam, Vector((0.0, -5.5, 3.68)), Vector((0.0, 0.0, 3.44)))
    _render_panel(scene, p2)

    # Panel 3: 35-degree slope-grounding check (downhill side fully anchored, zero gap)
    slope.hide_render = False
    cam.data.ortho_scale = 2.85
    _aim_camera(cam, Vector((0.0, -7.5, 0.85)), Vector((0.0, 0.0, 0.45)))
    _render_panel(scene, p3)

    _stitch_panels([p1, p2, p3], out_path)
    print(f"rendered {out_path}")

    for o in (dup, gplane, dline, slope):
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_paths = generate_textures()
    mats = make_materials(tex_paths)
    obj = build_street_lamp(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_street_lamp Pass 2 Final Summary ===")
    print(f"glTF:        {gltf_path}")
    print(f"Textures:    {', '.join(stats['textures'])}")
    print(f"Preview:     {preview_path}")
    print(f"AABB min:    X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m (glTF Y-up)")
    print(f"AABB max:    X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m (glTF Y-up)")
    print(f"Size:        W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried:      glTF Y = {mn[1]:.3f} m (target {BURIED_Z0:.3f} m)")
    print(f"Triangles:   {stats['tris']}")
    print(f"Materials:   {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"Min COLOR_0 linear: {stats['min_color0_lin']:.4f} (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
