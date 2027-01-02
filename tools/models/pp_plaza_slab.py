# SPDX-License-Identifier: CC0-1.0
"""Pass 2 Final Polish + glTF Export for `pp_plaza_slab`.

Modular alpine town square & courtyard stone plaza slab placed underneath
civic squares (`pp_town_hall`, `pp_fountain`, `pp_market_stall`), churches
(`pp_church`), and courtyards behind shopfronts, tiling seamlessly with
adjacent `pp_plaza_slab` or `pp_sidewalk_slab` tiles.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Modular tile footprint (curb & paving top): exact 12.000 m x 12.000 m
  (`X = -6.000 .. +6.000 m`, `Y = -6.000 .. +6.000 m`).
- Top paving surface: `Z = +0.140 m` warm sunlit alpine limestone/sandstone
  square flagstone field (`0.750 m x 0.750 m` slabs, 4 exact texture repeats
  per `12.000 m` pitch -> seamless tiling across adjacent plaza tiles).
- Perimeter border curbing: `0.420 m` dressed alpine granite border band
  around all 4 edges (`|X|, |Y| in [5.580, 6.000] m`) with true 45-deg mitered
  corner stones, beveled outer curb arris, and clean V-groove expansion joints.
- Central inlaid accent framing: recessed cool slate-granite perimeter gutter
  (`Z = +0.136 m`), concentric granite square frame + 4 cardinal runner strips
  + 4 corner pale limestone keystones + rotated 45-deg slate-granite diamond
  frame + central compass collar & pale limestone compass keystone raised
  cleanly to `Z = +0.145 m` (low-relief 5 mm bevel so bikes and civic props
  sit completely flat with zero z-fighting).
- Buried foundation skirt: solid outward-battered alpine ashlar granite
  perimeter skirt with beveled water-table ledge extending cleanly down to
  `Z = -1.800 m` (`X, Y = +/-6.140 m` at bottom, closed bottom cap;
  `origin_at_base: false`, `lift_m: 0.0`) so it seats cleanly into any gentle
  town plaza slope with zero hovering corners and zero gaps between tiles.
- Seamless 512x512 procedural textures (`plaza_granite.png`,
  `plaza_flagstone.png`, sRGB luminance `0.18..0.88`) with exact integer-pitch
  1:1 isometric world-aligned UVs (`TEXCOORD_0`, zero stretching).
- 100% solid opaque single-sided geometry, default smooth shading +
  `EDGE_SPLIT` (45 deg), matte travel-poster PBR (`OPAQUE`,
  `doubleSided = false`, `metallicFactor = 0.0`, `roughnessFactor = 0.96`,
  `KHR_materials_specular.specularFactor = 0.0`), linear `COLOR_0 >= 0.27`,
  zero `COLOR_1`, zero node transforms.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_plaza_slab.py"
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

ASSET_ID = "pp_plaza_slab"
TEX_SIZE = 512

TEX_GRANITE = "plaza_granite.png"
TEX_FLAGSTONE = "plaza_flagstone.png"

# Locked Pass 1 dimensional contract (Blender Z-up, metres)
TILE_HALF = 6.000          # Exact 12.000 m x 12.000 m modular tile pitch
TILE_PITCH = TILE_HALF * 2.0
BORDER_W = 0.420           # 0.42 m granite border curbing band
INNER_BORDER = TILE_HALF - BORDER_W  # 5.580 m
GUTTER_INNER = 5.280       # 0.30 m recessed dark-granite framing gutter
FRAME_OUTER = 3.820        # Outer concentric granite square frame
FRAME_INNER = 3.400        # Inner edge of concentric square (0.42 m band)
DIAMOND_OUTER = 3.400      # Rotated 45-deg diamond outer half-diagonal (|x|+|y|)
DIAMOND_INNER = 2.840      # Rotated 45-deg diamond inner half-diagonal (~0.40 m band)
MEDALLION_OUTER = 1.320    # Central slate collar half-diagonal
MEDALLION_INNER = 0.940    # Central pale keystone half-diagonal
RUNNER_HALF_W = 0.190      # 0.38 m wide cardinal stone runner strips

TOP_Z = 0.140              # Main warm alpine flagstone surface
INLAY_Z = 0.145            # Low-relief +5 mm inlaid concentric/diamond accents
GUTTER_Z = 0.136           # Subtle 4 mm recessed drainage gutter band
JOINT_Z = 0.132            # Solid mortar bed beneath curb expansion V-joints
CURB_BEVEL_Z = 0.105       # Outer curb bullnose bevel start height
BURIED_Z0 = -1.800         # Deep buried foundation skirt bottom (closed cap)
SKIRT_BOT_HALF = 6.140     # Outward-battered footing half-width at Z = -1.800 m
SKIRT_NECK_HALF = 5.975    # Subtle 2.5 cm overhang tuck at Z = 0.000 m

# Exact integer-pitch world UV scales (repeats per 12.000 m tile -> seamless!)
#   Granite:   5 repeats / 12.00 m = 2.400 m tile (5x4 ashlar -> 0.600 m x 0.480 m blocks,
#              matching sidewalk_granite.png's 0.594 m x 0.475 m ashlar cadence)
#   Flagstone: 4 repeats / 12.00 m = 3.000 m tile (4x4 square slabs -> 0.750 m x 0.750 m)
UV_GRANITE = 5.0 / TILE_PITCH
UV_FLAGSTONE = 4.0 / TILE_PITCH

SQRT2_INV = 1.0 / math.sqrt(2.0)

# Material slot indices
MAT_FLAGSTONE = 0  # Warm alpine sandstone-limestone square flagstone paving
MAT_GRANITE = 1    # Dressed alpine granite border curbs, concentric frame, runners, skirt
MAT_SLATE = 2      # Deeper cool alpine slate-granite gutter, diamond, collar, mortar bed
MAT_KEYSTONE = 3   # Pale dressed sunlit limestone central keystone & 4 corner accents

# (material_name, tex_key, linear_baseColorFactor)
# Harmonized with sidewalk_granite.png, sidewalk_flagstone.png, and pp_town_hall:
# - PlazaKeystone & PlazaGranite use pure [1, 1, 1, 1] over the base 512x512 textures
# - PlazaFlagstone applies a gentle warm calibration so the paving field sits seamlessly
#   beside sidewalk_flagstone.png while letting the pale limestone keystones pop cleanly
# - PlazaSlate applies a cool alpine slate tint over plaza_granite.png for crisp graphic
#   separation on the recessed gutter, 45-deg diamond frame, and central compass collar
MATERIAL_DEFS: list[tuple[str, str, tuple[float, float, float, float]]] = [
    ("PlazaFlagstone", "flagstone", (0.90, 0.87, 0.82, 1.0)),
    ("PlazaGranite", "granite", (1.0, 1.0, 1.0, 1.0)),
    ("PlazaSlate", "granite", (0.46, 0.52, 0.60, 1.0)),
    ("PlazaKeystone", "flagstone", (1.0, 1.0, 1.0, 1.0)),
]


# ---------------------------------------------------------------------------
# Colour & safe linear-AO helpers
# ---------------------------------------------------------------------------


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def ao_col(
    v: float,
    cool: float = 0.0,
    warm: float = 0.0,
) -> tuple[float, float, float, float]:
    """Safe sRGB vertex AO colour (clamped >= 0.60 sRGB -> linear >= 0.31 >= 0.27)."""
    v = max(0.60, min(1.0, v))
    r = clamp01(v - cool * 0.050 + warm * 0.032)
    g = clamp01(v - cool * 0.015 + warm * 0.014)
    b = clamp01(v + cool * 0.040 - warm * 0.022)
    return (r, g, b, 1.0)


# ---------------------------------------------------------------------------
# Vectorized seamless 512x512 procedural textures (plaza_granite.png, plaza_flagstone.png)
# ---------------------------------------------------------------------------


def _periodic_vnoise_grid(
    u: np.ndarray, v: np.ndarray, px: int, py: int, seed: int
) -> np.ndarray:
    """Fast vectorized seamless periodic 2D value noise on [0, 1)^2."""
    rng = np.random.default_rng(seed)
    grid = rng.random((py, px), dtype=np.float32)

    x = (u * px) % px
    y = (v * py) % py
    x0 = np.floor(x).astype(np.int32) % px
    y0 = np.floor(y).astype(np.int32) % py
    x1 = (x0 + 1) % px
    y1 = (y0 + 1) % py
    fx = x - np.floor(x)
    fy = y - np.floor(y)
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)

    a = grid[y0, x0]
    b = grid[y0, x1]
    c = grid[y1, x0]
    d = grid[y1, x1]
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _periodic_fbm(
    u: np.ndarray, v: np.ndarray, fx: int, fy: int, octaves: int, seed: int
) -> np.ndarray:
    out = np.zeros_like(u, dtype=np.float32)
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        out += amp * _periodic_vnoise_grid(
            u, v, fx * (1 << o), fy * (1 << o), seed + o * 97
        )
        norm += amp
        amp *= 0.5
    return out / norm


def _save_seamless_png(filename: str, rgb: np.ndarray) -> str:
    """Clamp, verify sRGB luminance strictly in [0.18, 0.88] and tileability,
    and write a 512x512 PNG into godot/assets/penguin-pass/textures/."""
    os.makedirs(TEX_DIR, exist_ok=True)
    rgb = np.clip(rgb.astype(np.float32), 0.0, 1.0)
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    l_min = float(lum.min())
    l_max = float(lum.max())
    l_avg = float(lum.mean())
    assert 0.18 <= l_min and l_max <= 0.88, (
        f"{filename}: sRGB luma [{l_min:.4f}, {l_max:.4f}] outside [0.18, 0.88]"
    )

    # Verify seamless periodic edge continuity (left/right & top/bottom)
    seam_x = float(np.mean(np.abs(rgb[:, 0, :] - rgb[:, -1, :])))
    seam_y = float(np.mean(np.abs(rgb[0, :, :] - rgb[-1, :, :])))
    assert seam_x < 0.035 and seam_y < 0.035, (
        f"{filename}: visible tile seam (dx={seam_x:.4f}, dy={seam_y:.4f})"
    )

    h, w, _ = rgb.shape
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = rgb

    img = bpy.data.images.new(filename, width=w, height=h, alpha=False)
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    path = os.path.join(TEX_DIR, filename)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(
        f"wrote {path} (luma min={l_min:.3f} avg={l_avg:.3f} max={l_max:.3f}, "
        f"seam dx={seam_x:.4f} dy={seam_y:.4f})"
    )
    return path


def generate_textures() -> dict[str, str]:
    """Generate 2 seamless 512x512 matte travel-poster procedural textures
    harmonizing with sidewalk_granite.png, sidewalk_flagstone.png, and pp_town_hall."""
    lin = (np.arange(TEX_SIZE, dtype=np.float32) + 0.5) / TEX_SIZE
    u, v = np.meshgrid(lin, lin)  # shape (H, W)

    # ------------------------------------------------------------------
    # 1. plaza_granite.png — Chiselled alpine grey-granite curbstone border,
    #    inlay bands, and battered ashlar foundation skirt with subtle warm
    #    stone grain and restrained mossy lower horizontal joints.
    # ------------------------------------------------------------------
    g_rows, g_cols = 5, 4
    gw_v = (_periodic_fbm(u, v, 4, 4, 2, seed=401) - 0.5) * 0.008
    gw_u = (_periodic_fbm(u, v, 4, 4, 2, seed=409) - 0.5) * 0.007
    vv = (v + gw_v) % 1.0
    uu = (u + gw_u) % 1.0

    row_i = np.floor(vv * g_rows).astype(np.int32) % g_rows
    v_loc = (vv * g_rows) % 1.0
    # Staggered running-bond dressed civic ashlar offsets
    row_stagger = np.array([0.00, 0.50, 0.24, 0.74, 0.36], dtype=np.float32)[row_i]
    u_sh = (uu * g_cols + row_stagger) % g_cols
    col_i = np.floor(u_sh).astype(np.int32) % g_cols
    u_loc = u_sh - np.floor(u_sh)

    rng_g = np.random.default_rng(431)
    blk_val = rng_g.uniform(0.93, 1.065, size=(g_rows, g_cols)).astype(np.float32)[row_i, col_i]
    blk_warm = rng_g.uniform(-0.016, 0.024, size=(g_rows, g_cols)).astype(np.float32)[row_i, col_i]

    # Chiselled alpine granite grain: soft gouache wash + horizontal dressing tooth + subtle warm quartz vein
    g_macro = _periodic_fbm(u, v, 5, 5, 3, seed=449)
    g_chisel = _periodic_fbm(u, v, 4, 16, 2, seed=463)
    g_warm_vein = _periodic_fbm(u, v, 6, 4, 2, seed=479)
    g_grain = 0.935 + 0.095 * g_macro + 0.032 * (g_chisel - 0.5)

    # Crisp dressed ashlar top sunlit bevel & cool lower shadow lip
    bevel_hi = np.clip((v_loc - 0.85) / 0.11, 0.0, 1.0)
    bevel_lo = np.clip((0.14 - v_loc) / 0.11, 0.0, 1.0)
    bevel = 1.0 + 0.050 * bevel_hi - 0.048 * bevel_lo

    edge_v = np.minimum(v_loc, 1.0 - v_loc)
    edge_u = np.minimum(u_loc, 1.0 - u_loc) * (g_rows / g_cols)
    mortar_w = 0.044
    m_fac = np.minimum(np.clip(edge_v / mortar_w, 0.0, 1.0), np.clip(edge_u / mortar_w, 0.0, 1.0))
    m_sm = m_fac * m_fac * (3.0 - 2.0 * m_fac)

    base_granite = np.array(hex_srgb(0x9198A0), dtype=np.float32)
    mortar_col = np.array(hex_srgb(0x5B646F), dtype=np.float32)
    moss_col = np.array(hex_srgb(0x526A48), dtype=np.float32)

    stone_r = (base_granite[0] + blk_warm + 0.018 * (g_warm_vein - 0.45)) * blk_val * g_grain * bevel
    stone_g = (base_granite[1] + blk_warm * 0.48 + 0.009 * (g_warm_vein - 0.45)) * blk_val * g_grain * bevel
    stone_b = (base_granite[2] - blk_warm * 0.52 - 0.012 * (g_warm_vein - 0.45)) * blk_val * g_grain * bevel

    granite_rgb = np.stack([
        mortar_col[0] + (stone_r - mortar_col[0]) * m_sm,
        mortar_col[1] + (stone_g - mortar_col[1]) * m_sm,
        mortar_col[2] + (stone_b - mortar_col[2]) * m_sm,
    ], axis=-1)

    # Restrained organic alpine moss tucked strictly along lower horizontal joints
    moss_noise = _periodic_fbm(u, v, 5, 5, 3, seed=499)
    moss_band = np.clip((0.118 - v_loc) / 0.095, 0.0, 1.0)
    moss_in_joint = (1.0 - m_sm) * 0.80 + m_sm * 0.28
    moss_patch = np.clip((moss_noise - 0.39) / 0.35, 0.0, 1.0)
    moss_mask = np.clip(moss_band * moss_in_joint * moss_patch, 0.0, 0.64)
    granite_rgb = (
        granite_rgb * (1.0 - moss_mask[:, :, None])
        + moss_col[None, None, :] * moss_mask[:, :, None]
    )
    p_granite = _save_seamless_png(TEX_GRANITE, granite_rgb)

    # ------------------------------------------------------------------
    # 2. plaza_flagstone.png — Warm sunlit alpine limestone/sandstone square
    #    paving (4x4 dressed slabs) with calm subtle tonal slab variation,
    #    soft matte gouache wash, and fine mortar joints.
    # ------------------------------------------------------------------
    f_rows, f_cols = 4, 4
    fw_v = (_periodic_fbm(u, v, 4, 4, 2, seed=521) - 0.5) * 0.0038
    fw_u = (_periodic_fbm(u, v, 4, 4, 2, seed=541) - 0.5) * 0.0038
    fvv = (v + fw_v) % 1.0
    fuu = (u + fw_u) % 1.0

    f_ri = np.floor(fvv * f_rows).astype(np.int32) % f_rows
    f_vl = (fvv * f_rows) % 1.0
    f_ci = np.floor(fuu * f_cols).astype(np.int32) % f_cols
    f_ul = (fuu * f_cols) % 1.0

    # Calm subtle per-slab value & limestone/sandstone temperature rhythm (zero checkerboard!)
    slab_val_grid = np.array([
        [0.992, 1.022, 0.978, 1.012],
        [1.016, 0.984, 1.026, 0.990],
        [0.982, 1.014, 0.994, 1.020],
        [1.008, 0.976, 1.018, 0.988],
    ], dtype=np.float32)
    slab_warm_grid = np.array([
        [0.010, -0.008, 0.012, -0.006],
        [-0.007, 0.011, -0.009, 0.008],
        [0.009, -0.006, 0.010, -0.008],
        [-0.008, 0.012, -0.005, 0.009],
    ], dtype=np.float32)
    slab_val = slab_val_grid[f_ri, f_ci]
    slab_warm = slab_warm_grid[f_ri, f_ci]

    # Soft matte gouache wash (broad low-frequency variation, zero harsh speckle)
    f_wash = _periodic_fbm(u, v, 3, 3, 3, seed=563)
    f_gouache = _periodic_fbm(u, v, 7, 7, 2, seed=577)
    f_bed = _periodic_fbm(u, v, 6, 9, 2, seed=593)
    f_grain = (
        0.972
        + 0.048 * (f_wash - 0.5)
        + 0.024 * (f_gouache - 0.5)
        + 0.014 * (f_bed - 0.5)
    )

    # Fine dressed mortar joints + subtle sunlit upper lip / cool lower lip bevel
    f_ev = np.minimum(f_vl, 1.0 - f_vl)
    f_eu = np.minimum(f_ul, 1.0 - f_ul)
    hairline_w = 0.024
    hj = np.minimum(np.clip(f_ev / hairline_w, 0.0, 1.0), np.clip(f_eu / hairline_w, 0.0, 1.0))
    hj_sm = hj * hj * (3.0 - 2.0 * hj)

    f_bev_hi = np.clip((f_vl - 0.90) / 0.075, 0.0, 1.0) * hj_sm
    f_bev_lo = np.clip((0.09 - f_vl) / 0.065, 0.0, 1.0) * hj_sm
    f_bev = 1.0 + 0.020 * f_bev_hi - 0.020 * f_bev_lo

    base_flag = np.array(hex_srgb(0xCEC5B6), dtype=np.float32)
    joint_flag = np.array(hex_srgb(0x9E9587), dtype=np.float32)

    fr = (base_flag[0] + slab_warm + 0.014 * (f_wash - 0.5)) * slab_val * f_grain * f_bev
    fg = (base_flag[1] + slab_warm * 0.45 + 0.008 * (f_wash - 0.5)) * slab_val * f_grain * f_bev
    fb = (base_flag[2] - slab_warm * 0.42 - 0.008 * (f_wash - 0.5)) * slab_val * f_grain * f_bev

    flag_rgb = np.stack([
        joint_flag[0] + (fr - joint_flag[0]) * hj_sm,
        joint_flag[1] + (fg - joint_flag[1]) * hj_sm,
        joint_flag[2] + (fb - joint_flag[2]) * hj_sm,
    ], axis=-1)
    p_flagstone = _save_seamless_png(TEX_FLAGSTONE, flag_rgb)

    return {
        "granite": p_granite,
        "flagstone": p_flagstone,
    }


# ---------------------------------------------------------------------------
# Pass 2 Opaque Matte PBR Materials (all 4 slots backed by 2 external PNGs)
# ---------------------------------------------------------------------------


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    """Create matte travel-poster PBR materials whose Blender preview matches
    glTF/Godot 100%: Base Color = TexImage * baseColorFactor * COLOR_0."""
    mats: list[bpy.types.Material] = []
    for name, tex_key, lin_factor in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=name)
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        nodes.clear()

        out = nodes.new(type="ShaderNodeOutputMaterial")
        bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")

        tex = nodes.new(type="ShaderNodeTexImage")
        img = bpy.data.images.load(tex_paths[tex_key], check_existing=True)
        img.colorspace_settings.name = "sRGB"
        tex.image = img

        vc = nodes.new(type="ShaderNodeVertexColor")
        vc.layer_name = "Col"

        color_src = tex.outputs["Color"]
        if lin_factor != (1.0, 1.0, 1.0, 1.0):
            tint_rgb = nodes.new(type="ShaderNodeRGB")
            tint_rgb.outputs[0].default_value = lin_factor
            mix_tint = nodes.new(type="ShaderNodeMix")
            mix_tint.data_type = "RGBA"
            mix_tint.blend_type = "MULTIPLY"
            mix_tint.inputs["Factor"].default_value = 1.0
            links.new(color_src, mix_tint.inputs["A"])
            links.new(tint_rgb.outputs[0], mix_tint.inputs["B"])
            color_src = mix_tint.outputs["Result"]

        mix_ao = nodes.new(type="ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0
        links.new(color_src, mix_ao.inputs["A"])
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
# BMesh helpers (world-aligned isometric UVs, outward winding, smooth shading)
# ---------------------------------------------------------------------------


def _box_uv(p: Vector, n: Vector, uv_scale: float) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return ((p.x + TILE_HALF) * uv_scale, (p.y + TILE_HALF) * uv_scale)
    if ax >= ay:
        return ((p.y + TILE_HALF) * uv_scale, (p.z - BURIED_Z0) * uv_scale)
    return ((p.x + TILE_HALF) * uv_scale, (p.z - BURIED_Z0) * uv_scale)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: list[Vector],
    mat_idx: int,
    cols: list[tuple[float, float, float, float]] | tuple[float, float, float, float],
    expected_n: Vector | None = None,
    uv_scale: float = UV_GRANITE,
    uvs: list[tuple[float, float]] | None = None,
) -> bmesh.types.BMFace:
    """Create one outward-wound smooth-shaded face with clean isometric UVs."""
    use_pts = list(pts)
    use_cols = list(cols) if isinstance(cols, list) else None
    use_uvs = list(uvs) if uvs is not None else None
    if expected_n is not None and len(use_pts) >= 3:
        e1 = use_pts[1] - use_pts[0]
        e2 = use_pts[2] - use_pts[0]
        if e1.cross(e2).dot(expected_n) < 0.0:
            use_pts.reverse()
            if use_cols is not None:
                use_cols.reverse()
            if use_uvs is not None:
                use_uvs.reverse()
    verts = [bm.verts.new(p) for p in use_pts]
    face = bm.faces.new(verts)
    face.material_index = mat_idx
    face.smooth = True
    face.normal_update()
    n = face.normal.copy()
    for i, loop in enumerate(face.loops):
        if use_uvs is not None:
            loop[uv_layer].uv = use_uvs[i]
        else:
            loop[uv_layer].uv = _box_uv(loop.vert.co, n, uv_scale)
        loop[col_layer] = use_cols[i] if use_cols is not None else cols
    return face


def _rot90(p: tuple[float, float], q: int) -> tuple[float, float]:
    """Rotate 2D point CCW by q * 90 degrees."""
    x, y = p
    for _ in range(q % 4):
        x, y = -y, x
    return (x, y)


def _v3(p2: tuple[float, float], z: float) -> Vector:
    return Vector((p2[0], p2[1], z))


def _paving_ao(x: float, y: float, base: float = 0.96, warm: float = 0.14) -> tuple[float, float, float, float]:
    """Smooth continuous radial & diagonal sun-wash variation across the plaza."""
    r = math.hypot(x, y) / (TILE_HALF * 1.414)
    wave = 0.025 * math.cos(x * 0.55) * math.cos(y * 0.55)
    # Gentle sunlit crown near center, subtle cool grounding near outer curb
    v = base + (1.0 - r) * 0.035 + wave
    return ao_col(v, cool=max(0.0, (r - 0.55) * 0.20), warm=warm)


def add_beveled_cap_quad(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    base_pts: list[tuple[float, float]],
    top_pts: list[tuple[float, float]],
    z_bot: float,
    z_top: float,
    mat_idx: int,
    col_edge: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    uv_scale: float = UV_GRANITE,
    uv_fn=None,
) -> None:
    """Build a crisp 4-sided low-relief beveled stone slab (no bottom face)
    with optional custom 2D isometric UV projection `uv_fn(x, y) -> (u, v)`."""
    b = [_v3(p, z_bot) for p in base_pts]
    t = [_v3(p, z_top) for p in top_pts]
    b_uvs = [uv_fn(p[0], p[1]) for p in base_pts] if uv_fn is not None else None
    t_uvs = [uv_fn(p[0], p[1]) for p in top_pts] if uv_fn is not None else None

    up = Vector((0.0, 0.0, 1.0))
    add_face(
        bm, uv_layer, col_layer, t, mat_idx, col_top,
        expected_n=up, uv_scale=uv_scale, uvs=t_uvs,
    )
    n = len(b)
    cx = sum(p[0] for p in top_pts) / n
    cy = sum(p[1] for p in top_pts) / n
    center = Vector((cx, cy, z_bot))
    for i in range(n):
        j = (i + 1) % n
        mid = (b[i] + b[j]) * 0.5
        out_n = (mid - center)
        out_n.z = 0.35
        side_uvs = (
            [b_uvs[i], b_uvs[j], t_uvs[j], t_uvs[i]]
            if (b_uvs is not None and t_uvs is not None)
            else None
        )
        add_face(
            bm, uv_layer, col_layer,
            [b[i], b[j], t[j], t[i]],
            mat_idx,
            [col_edge, col_edge, col_top, col_top],
            expected_n=out_n,
            uv_scale=uv_scale,
            uvs=side_uvs,
        )


def _inset_quad(
    pts: list[tuple[float, float]],
    inset: float,
) -> list[tuple[float, float]]:
    """Inset a convex CCW 2D polygon uniformly inward by `inset` metres."""
    n = len(pts)
    lines: list[tuple[Vector, Vector]] = []
    for i in range(n):
        p0 = Vector((pts[i][0], pts[i][1]))
        p1 = Vector((pts[(i + 1) % n][0], pts[(i + 1) % n][1]))
        edge = (p1 - p0).normalized()
        inward = Vector((-edge.y, edge.x))
        lines.append((p0 + inward * inset, edge))
    out: list[tuple[float, float]] = []
    for i in range(n):
        p_a, d_a = lines[(i - 1) % n]
        p_b, d_b = lines[i]
        det = d_a.x * d_b.y - d_a.y * d_b.x
        if abs(det) < 1e-6:
            out.append((p_b.x, p_b.y))
        else:
            diff = p_b - p_a
            t = (diff.x * d_b.y - diff.y * d_b.x) / det
            inter = p_a + d_a * t
            out.append((inter.x, inter.y))
    return out


# ---------------------------------------------------------------------------
# Plaza slab geometry builder (exact verified Pass 1 geometry + Pass 2 UVs)
# ---------------------------------------------------------------------------


def build_plaza_slab(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    up = Vector((0.0, 0.0, 1.0))
    down = Vector((0.0, 0.0, -1.0))

    # ==================================================================
    # 1. BURIED BATTERED GRANITE FOUNDATION SKIRT (Z = -1.800 .. 0.000 m)
    #    Closed bottom cap at Z = -1.800 m (X, Y = +/-6.140 m), tapering
    #    upward through a beveled stone water-table ledge into a subtle
    #    overhang tuck (+/-5.975 m) right beneath the outer granite curb.
    # ==================================================================
    # Profile rings from bottom to Z = 0.000 m: (z, half_width, ao_color)
    skirt_rings: list[tuple[float, float, tuple[float, float, float, float]]] = [
        (BURIED_Z0, SKIRT_BOT_HALF, ao_col(0.62, cool=0.72)),   # deep buried footing
        (-0.920, 6.075, ao_col(0.74, cool=0.45)),               # mid batter band
        (-0.240, 6.015, ao_col(0.87, cool=0.16)),               # lower water-table foot
        (-0.185, 6.015, ao_col(0.93, warm=0.06)),               # water-table face top
        (-0.135, SKIRT_NECK_HALF, ao_col(0.96, warm=0.10)),     # water-table top bevel
        (0.000, SKIRT_NECK_HALF, ao_col(0.78, cool=0.26)),      # shadow tuck under curb lip
    ]

    # Cumulative true arc-length V across the battered ashlar skirt (exact 1:1 scale)
    skirt_vs: list[float] = [0.0]
    for r_idx in range(len(skirt_rings) - 1):
        z0, h0, _ = skirt_rings[r_idx]
        z1, h1, _ = skirt_rings[r_idx + 1]
        skirt_vs.append(skirt_vs[-1] + math.hypot(h1 - h0, z1 - z0) * UV_GRANITE)

    # Closed bottom cap at Z = -1.800 m
    z_bot, h_bot, c_bot = skirt_rings[0]
    add_face(
        bm, uv_layer, col_layer,
        [
            Vector((-h_bot, -h_bot, z_bot)),
            Vector((-h_bot, h_bot, z_bot)),
            Vector((h_bot, h_bot, z_bot)),
            Vector((h_bot, -h_bot, z_bot)),
        ],
        MAT_GRANITE,
        c_bot,
        expected_n=down,
        uv_scale=UV_GRANITE,
    )

    # 4 sides x 5 vertical rings (split into 2 bays per side for smooth corner shading)
    for q in range(4):
        out_2d = _rot90((0.0, -1.0), q)
        out_n = Vector((out_2d[0], out_2d[1], 0.05))
        for r_idx in range(len(skirt_rings) - 1):
            z0, h0, c0 = skirt_rings[r_idx]
            z1, h1, c1 = skirt_rings[r_idx + 1]
            v0, v1 = skirt_vs[r_idx], skirt_vs[r_idx + 1]
            # Split each 12 m wall into 2 spans (-h..0 and 0..+h)
            for s0, s1 in ((-1.0, 0.0), (0.0, 1.0)):
                p00 = _v3(_rot90((s0 * h0, -h0), q), z0)
                p10 = _v3(_rot90((s1 * h0, -h0), q), z0)
                p11 = _v3(_rot90((s1 * h1, -h1), q), z1)
                p01 = _v3(_rot90((s0 * h1, -h1), q), z1)
                # World-aligned isometric U along wall (exact 5.0 repeats across 12.000 m)
                uv_quad = [
                    ((s0 * h0 + TILE_HALF) * UV_GRANITE, v0),
                    ((s1 * h0 + TILE_HALF) * UV_GRANITE, v0),
                    ((s1 * h1 + TILE_HALF) * UV_GRANITE, v1),
                    ((s0 * h1 + TILE_HALF) * UV_GRANITE, v1),
                ]
                add_face(
                    bm, uv_layer, col_layer,
                    [p00, p10, p11, p01],
                    MAT_GRANITE,
                    [c0, c0, c1, c1],
                    expected_n=out_n,
                    uv_scale=UV_GRANITE,
                    uvs=uv_quad,
                )

    # Curb underside overhang soffit bridging +/-5.975 m out to +/-6.000 m at Z = 0.000 m
    c_soffit = ao_col(0.74, cool=0.30)
    for q in range(4):
        pts = [
            _v3(_rot90((-TILE_HALF, -TILE_HALF), q), 0.0),
            _v3(_rot90((TILE_HALF, -TILE_HALF), q), 0.0),
            _v3(_rot90((SKIRT_NECK_HALF, -SKIRT_NECK_HALF), q), 0.0),
            _v3(_rot90((-SKIRT_NECK_HALF, -SKIRT_NECK_HALF), q), 0.0),
        ]
        add_face(bm, uv_layer, col_layer, pts, MAT_GRANITE, c_soffit, expected_n=down, uv_scale=UV_GRANITE)

    # ==================================================================
    # 2. SOLID MORTAR BED UNDER OUTER GRANITE CURB JOINTS (Z = +0.132 m)
    #    Guarantees 100% closed watertight V-joints between all 20 curb stones.
    # ==================================================================
    c_mortar = ao_col(0.76, cool=0.28)
    for q in range(4):
        pts = [
            _v3(_rot90((-TILE_HALF + 0.008, -TILE_HALF + 0.008), q), JOINT_Z),
            _v3(_rot90((TILE_HALF - 0.008, -TILE_HALF + 0.008), q), JOINT_Z),
            _v3(_rot90((INNER_BORDER, -INNER_BORDER), q), JOINT_Z),
            _v3(_rot90((-INNER_BORDER, -INNER_BORDER), q), JOINT_Z),
        ]
        add_face(bm, uv_layer, col_layer, pts, MAT_SLATE, c_mortar, expected_n=up, uv_scale=UV_GRANITE)

    # ==================================================================
    # 3. BEVELED GRANITE BORDER CURBING (0.42 m band, true 45-deg miters)
    #    4 sides x 5 dressed granite stones = 20 stones.
    #    Outer edge exact at +/-6.000 m, outer bullnose bevel up to Z = +0.140 m,
    #    clean V-groove joints at every block seam and every 45-deg corner miter.
    # ==================================================================
    # Stone cut stations along the -Y edge (X from -6.000 to +6.000)
    curb_cuts = [-TILE_HALF, -3.600, -1.200, 1.200, 3.600, TILE_HALF]
    joint_half = 0.011      # 2.2 cm total V-joint mouth width (crisp at 800p)
    outer_bev = 0.032       # 3.2 cm outer top bullnose chamfer
    inner_bev = 0.018       # 1.8 cm inner edge chamfer into gutter

    y_out_foot = -TILE_HALF
    y_in_foot = -INNER_BORDER
    y_out_top = -TILE_HALF + outer_bev
    y_in_top = -INNER_BORDER - inner_bev

    # Exact 1:1 isometric cross-curb arc-length V stations anchored so the
    # 0.370 m flat curb top sits cleanly inside ashlar course 0 ([0.033, 0.187])
    # with zero stray lengthwise mortar line, and the mossy lower joint kisses
    # the lower outer curb toe just above Z = 0.000 m:
    v_top_in = 0.187
    v_foot_in = v_top_in + math.hypot(inner_bev, TOP_Z - JOINT_Z) * UV_GRANITE
    v_top_out = v_top_in - (y_in_top - y_out_top) * UV_GRANITE
    v_foot_out = v_top_out - math.hypot(outer_bev, TOP_Z - CURB_BEVEL_Z) * UV_GRANITE
    v_wall_bot = v_foot_out - CURB_BEVEL_Z * UV_GRANITE

    for q in range(4):
        out_2d = _rot90((0.0, -1.0), q)
        out_n = Vector((out_2d[0], out_2d[1], 0.0))
        out_bev_n = Vector((out_2d[0] * 0.7, out_2d[1] * 0.7, 0.7))
        in_n = Vector((-out_2d[0] * 0.7, -out_2d[1] * 0.7, 0.7))

        for i in range(len(curb_cuts) - 1):
            x0_raw = curb_cuts[i]
            x1_raw = curb_cuts[i + 1]
            is_left_corner = (i == 0)
            is_right_corner = (i == len(curb_cuts) - 2)

            # Subtle value rhythm across curb blocks (no random noise)
            stone_hi = 0.99 if (is_left_corner or is_right_corner) else (0.97 if i % 2 == 1 else 0.94)
            mat_curb = MAT_GRANITE
            c_bot_wall = ao_col(0.84, cool=0.18)
            c_mid_wall = ao_col(0.95, warm=0.06)
            c_top_curb = ao_col(stone_hi, warm=0.14)
            c_jnt_curb = ao_col(0.82, cool=0.18)

            # Outer vertical curb face (Z = 0.000 .. CURB_BEVEL_Z, flush at -TILE_HALF)
            # Continuous edge-to-edge on the outer wall so zero open vertical slits!
            ow0 = _v3(_rot90((x0_raw, -TILE_HALF), q), 0.0)
            ow1 = _v3(_rot90((x1_raw, -TILE_HALF), q), 0.0)
            ow2 = _v3(_rot90((x1_raw, -TILE_HALF), q), CURB_BEVEL_Z)
            ow3 = _v3(_rot90((x0_raw, -TILE_HALF), q), CURB_BEVEL_Z)
            u_ow0 = (x0_raw + TILE_HALF) * UV_GRANITE
            u_ow1 = (x1_raw + TILE_HALF) * UV_GRANITE
            add_face(
                bm, uv_layer, col_layer,
                [ow0, ow1, ow2, ow3],
                mat_curb,
                [c_bot_wall, c_bot_wall, c_mid_wall, c_mid_wall],
                expected_n=out_n,
                uv_scale=UV_GRANITE,
                uvs=[
                    (u_ow0, v_wall_bot),
                    (u_ow1, v_wall_bot),
                    (u_ow1, v_foot_out),
                    (u_ow0, v_foot_out),
                ],
            )

            # Compute 4 corners of the stone's foot polygon (Z = JOINT_Z on inner/ends, CURB_BEVEL_Z on outer)
            # and 4 corners of its flat top face (Z = TOP_Z)
            if is_left_corner:
                m_off = joint_half * 1.414
                fx0_out = y_out_foot
                fx0_in = y_in_foot + 0.008
                tx0_out = y_out_top + m_off
                tx0_in = y_in_top + m_off
            else:
                fx0_out = x0_raw
                fx0_in = x0_raw + 0.004
                tx0_out = x0_raw + joint_half
                tx0_in = x0_raw + joint_half

            if is_right_corner:
                m_off = joint_half * 1.414
                fx1_out = -y_out_foot
                fx1_in = -y_in_foot - 0.008
                tx1_out = -y_out_top - m_off
                tx1_in = -y_in_top - m_off
            else:
                fx1_out = x1_raw
                fx1_in = x1_raw - 0.004
                tx1_out = x1_raw - joint_half
                tx1_in = x1_raw - joint_half

            # 4 top corners (CCW in XY: BL, BR, TR, TL) & exact isometric UVs
            t0 = _v3(_rot90((tx0_out, y_out_top), q), TOP_Z)
            t1 = _v3(_rot90((tx1_out, y_out_top), q), TOP_Z)
            t2 = _v3(_rot90((tx1_in, y_in_top), q), TOP_Z)
            t3 = _v3(_rot90((tx0_in, y_in_top), q), TOP_Z)

            uv_t0 = ((tx0_out + TILE_HALF) * UV_GRANITE, v_top_out)
            uv_t1 = ((tx1_out + TILE_HALF) * UV_GRANITE, v_top_out)
            uv_t2 = ((tx1_in + TILE_HALF) * UV_GRANITE, v_top_in)
            uv_t3 = ((tx0_in + TILE_HALF) * UV_GRANITE, v_top_in)

            # 4 foot corners (outer corners at CURB_BEVEL_Z, inner corners at JOINT_Z)
            f0 = _v3(_rot90((fx0_out, y_out_foot), q), CURB_BEVEL_Z)
            f1 = _v3(_rot90((fx1_out, y_out_foot), q), CURB_BEVEL_Z)
            f2 = _v3(_rot90((fx1_in, y_in_foot), q), JOINT_Z)
            f3 = _v3(_rot90((fx0_in, y_in_foot), q), JOINT_Z)

            uv_f0 = ((fx0_out + TILE_HALF) * UV_GRANITE, v_foot_out)
            uv_f1 = ((fx1_out + TILE_HALF) * UV_GRANITE, v_foot_out)
            uv_f2 = ((fx1_in + TILE_HALF) * UV_GRANITE, v_foot_in)
            uv_f3 = ((fx0_in + TILE_HALF) * UV_GRANITE, v_foot_in)

            # Flat dressed top surface (exact Z = +0.140 m)
            add_face(
                bm, uv_layer, col_layer, [t0, t1, t2, t3], mat_curb, c_top_curb,
                expected_n=up, uv_scale=UV_GRANITE, uvs=[uv_t0, uv_t1, uv_t2, uv_t3],
            )
            # Outer bullnose bevel (Z = 0.105 .. 0.140 m)
            add_face(
                bm, uv_layer, col_layer,
                [f0, f1, t1, t0],
                mat_curb,
                [c_mid_wall, c_mid_wall, c_top_curb, c_top_curb],
                expected_n=out_bev_n,
                uv_scale=UV_GRANITE,
                uvs=[uv_f0, uv_f1, uv_t1, uv_t0],
            )
            # Inner edge bevel down to mortar bed (Z = 0.140 .. 0.132 m)
            add_face(
                bm, uv_layer, col_layer,
                [t3, t2, f2, f3],
                mat_curb,
                [c_top_curb, c_top_curb, c_jnt_curb, c_jnt_curb],
                expected_n=in_n,
                uv_scale=UV_GRANITE,
                uvs=[uv_t3, uv_t2, uv_f2, uv_f3],
            )
            # Left joint / miter bevel
            l_dir = _rot90((-1.0, 0.0), q)
            l_n = Vector((l_dir[0] * 0.7, l_dir[1] * 0.7, 0.7))
            add_face(
                bm, uv_layer, col_layer,
                [f3, f0, t0, t3],
                mat_curb,
                [c_jnt_curb, c_mid_wall, c_top_curb, c_top_curb],
                expected_n=l_n,
                uv_scale=UV_GRANITE,
                uvs=[uv_f3, uv_f0, uv_t0, uv_t3],
            )
            # Right joint / miter bevel
            r_dir = _rot90((1.0, 0.0), q)
            r_n = Vector((r_dir[0] * 0.7, r_dir[1] * 0.7, 0.7))
            add_face(
                bm, uv_layer, col_layer,
                [f1, f2, t2, t1],
                mat_curb,
                [c_mid_wall, c_jnt_curb, c_top_curb, c_top_curb],
                expected_n=r_n,
                uv_scale=UV_GRANITE,
                uvs=[uv_f1, uv_f2, uv_t2, uv_t1],
            )

    # ==================================================================
    # 4. RECESSED DARK-GRANITE DRAINAGE GUTTER BAND (|X|,|Y| in [5.28, 5.58])
    #    Crisp dark graphic frame separating outer granite curbs from the
    #    warm alpine flagstone paving field. Zero overlap!
    # ==================================================================
    c_gut_edge = ao_col(0.84, cool=0.20)
    c_gut_mid = ao_col(0.93, cool=0.08)
    gutter_y_mid = -0.5 * (INNER_BORDER + GUTTER_INNER)  # -5.430 m

    def _gutter_uv_local(xl: float, yl: float) -> tuple[float, float]:
        # Centered inside course 1 ([0.20, 0.40]) -> clean dressed slate blocks
        return (
            (xl + TILE_HALF) * UV_GRANITE,
            0.305 + (yl - gutter_y_mid) * UV_GRANITE,
        )

    for q in range(4):
        out_2d = _rot90((0.0, -1.0), q)
        g_o0 = INNER_BORDER
        g_o1 = INNER_BORDER - 0.025
        g_i1 = GUTTER_INNER + 0.025
        g_i0 = GUTTER_INNER

        # Outer lip (connects curb mortar bed Z=0.132 to gutter floor Z=0.136)
        loc_o = [(-g_o0, -g_o0), (g_o0, -g_o0), (g_o1, -g_o1), (-g_o1, -g_o1)]
        add_face(
            bm, uv_layer, col_layer,
            [_v3(_rot90(p, q), JOINT_Z if idx < 2 else GUTTER_Z) for idx, p in enumerate(loc_o)],
            MAT_SLATE,
            [c_gut_edge, c_gut_edge, c_gut_mid, c_gut_mid],
            expected_n=Vector((-out_2d[0] * 0.3, -out_2d[1] * 0.3, 0.95)),
            uv_scale=UV_GRANITE,
            uvs=[_gutter_uv_local(p[0], p[1]) for p in loc_o],
        )
        # Flat gutter channel (Z = 0.136 m)
        loc_m = [(-g_o1, -g_o1), (g_o1, -g_o1), (g_i1, -g_i1), (-g_i1, -g_i1)]
        add_face(
            bm, uv_layer, col_layer,
            [_v3(_rot90(p, q), GUTTER_Z) for p in loc_m],
            MAT_SLATE,
            c_gut_mid,
            expected_n=up,
            uv_scale=UV_GRANITE,
            uvs=[_gutter_uv_local(p[0], p[1]) for p in loc_m],
        )
        # Inner bevel rising cleanly from gutter Z=0.136 up to warm flagstone Z=0.140
        loc_i = [(-g_i1, -g_i1), (g_i1, -g_i1), (g_i0, -g_i0), (-g_i0, -g_i0)]
        add_face(
            bm, uv_layer, col_layer,
            [_v3(_rot90(p, q), GUTTER_Z if idx < 2 else TOP_Z) for idx, p in enumerate(loc_i)],
            MAT_SLATE,
            [c_gut_mid, c_gut_mid, c_gut_edge, c_gut_edge],
            expected_n=Vector((out_2d[0] * 0.3, out_2d[1] * 0.3, 0.95)),
            uv_scale=UV_GRANITE,
            uvs=[_gutter_uv_local(p[0], p[1]) for p in loc_i],
        )

    # ==================================================================
    # 5. OUTER WARM ALPINE FLAGSTONE BAYS (Z = +0.140 m) &
    #    4 CARDINAL GRANITE RUNNER STRIPS (Z = +0.145 m, 5 mm bevel)
    #    Clean non-overlapping rectangular partitioning -> zero z-fighting!
    # ==================================================================
    for q in range(4):
        bay_rects = [
            # Corner square bay: [FRAME_OUTER..GUTTER_INNER] x [FRAME_OUTER..GUTTER_INNER]
            (FRAME_OUTER, GUTTER_INNER, FRAME_OUTER, GUTTER_INNER),
            # +X arm bay: [RUNNER_HALF_W..FRAME_OUTER] x [FRAME_OUTER..GUTTER_INNER]
            (RUNNER_HALF_W, FRAME_OUTER, FRAME_OUTER, GUTTER_INNER),
            # +Y arm bay: [FRAME_OUTER..GUTTER_INNER] x [RUNNER_HALF_W..FRAME_OUTER]
            (FRAME_OUTER, GUTTER_INNER, RUNNER_HALF_W, FRAME_OUTER),
        ]
        for x0, x1, y0, y1 in bay_rects:
            # Subdivide long arm rectangles in two for smooth radial AO gradient
            xs = [x0, 0.5 * (x0 + x1), x1] if (x1 - x0) > 2.2 else [x0, x1]
            ys = [y0, 0.5 * (y0 + y1), y1] if (y1 - y0) > 2.2 else [y0, y1]
            for ix in range(len(xs) - 1):
                for iy in range(len(ys) - 1):
                    corners_2d = [
                        _rot90((xs[ix], ys[iy]), q),
                        _rot90((xs[ix + 1], ys[iy]), q),
                        _rot90((xs[ix + 1], ys[iy + 1]), q),
                        _rot90((xs[ix], ys[iy + 1]), q),
                    ]
                    pts = [_v3(p, TOP_Z) for p in corners_2d]
                    cols = [_paving_ao(p[0], p[1], base=0.96, warm=0.16) for p in corners_2d]
                    uvs = [((p[0] + TILE_HALF) * UV_FLAGSTONE, (p[1] + TILE_HALF) * UV_FLAGSTONE) for p in corners_2d]
                    add_face(
                        bm, uv_layer, col_layer, pts, MAT_FLAGSTONE, cols,
                        expected_n=up, uv_scale=UV_FLAGSTONE, uvs=uvs,
                    )

        # Cardinal granite runner strip along +Y (from y = FRAME_OUTER to GUTTER_INNER)
        base_r = [
            _rot90((-RUNNER_HALF_W, FRAME_OUTER), q),
            _rot90((RUNNER_HALF_W, FRAME_OUTER), q),
            _rot90((RUNNER_HALF_W, GUTTER_INNER), q),
            _rot90((-RUNNER_HALF_W, GUTTER_INNER), q),
        ]
        top_r = _inset_quad(base_r, 0.028)

        def _runner_uv(wx: float, wy: float, qq: int = q) -> tuple[float, float]:
            lx, ly = _rot90((wx, wy), (4 - qq) % 4)
            # u runs lengthwise along runner (+Y), v centered inside course 2 ([0.40, 0.60])
            return ((ly + TILE_HALF) * UV_GRANITE, 0.505 + lx * UV_GRANITE)

        add_beveled_cap_quad(
            bm, uv_layer, col_layer,
            base_r, top_r,
            TOP_Z, INLAY_Z,
            MAT_GRANITE,
            ao_col(0.86, cool=0.14),
            ao_col(0.99, warm=0.12),
            uv_scale=UV_GRANITE,
            uv_fn=_runner_uv,
        )

    # ==================================================================
    # 6. INLAID CONCENTRIC GRANITE SQUARE FRAME (|X|,|Y| in [3.40, 3.82 m])
    #    Low-relief 5 mm bevel (Z = +0.140 -> +0.145 m):
    #    - 4 dressed pale-limestone corner keystones (0.42 m x 0.42 m)
    #    - 4 sides x 2 straight dressed granite frame stones (meeting at X/Y=0
    #      in crisp T-alignment with the 4 cardinal runner strips)
    # ==================================================================
    frame_bev = 0.028
    j_gap = 0.010
    frame_y_mid = -0.5 * (FRAME_OUTER + FRAME_INNER)  # -3.610 m
    ck_center = -0.5 * (FRAME_OUTER + FRAME_INNER + j_gap)  # -3.615 m

    for q in range(4):
        def _frame_uv(wx: float, wy: float, qq: int = q) -> tuple[float, float]:
            lx, ly = _rot90((wx, wy), (4 - qq) % 4)
            # u runs lengthwise along frame side, v centered inside course 3 ([0.60, 0.80])
            return ((lx + TILE_HALF) * UV_GRANITE, 0.705 + (ly - frame_y_mid) * UV_GRANITE)

        # Continuous solid base strip at Z = +0.140 m underneath joint bevels
        bed_pts_2d = [
            _rot90((-FRAME_OUTER, -FRAME_OUTER), q),
            _rot90((FRAME_OUTER, -FRAME_OUTER), q),
            _rot90((FRAME_INNER, -FRAME_INNER), q),
            _rot90((-FRAME_INNER, -FRAME_INNER), q),
        ]
        add_face(
            bm, uv_layer, col_layer,
            [_v3(p, TOP_Z) for p in bed_pts_2d],
            MAT_SLATE,
            ao_col(0.80, cool=0.22),
            expected_n=up,
            uv_scale=UV_GRANITE,
            uvs=[_frame_uv(p[0], p[1]) for p in bed_pts_2d],
        )

        # Corner square keystone block at (-FRAME_OUTER..-FRAME_INNER, -FRAME_OUTER..-FRAME_INNER)
        ck_base = [
            _rot90((-FRAME_OUTER, -FRAME_OUTER), q),
            _rot90((-FRAME_INNER - j_gap, -FRAME_OUTER), q),
            _rot90((-FRAME_INNER - j_gap, -FRAME_INNER - j_gap), q),
            _rot90((-FRAME_OUTER, -FRAME_INNER - j_gap), q),
        ]
        ck_top = _inset_quad(ck_base, frame_bev)

        def _corner_key_uv(wx: float, wy: float, qq: int = q) -> tuple[float, float]:
            lx, ly = _rot90((wx, wy), (4 - qq) % 4)
            # Centered inside single clean slab (0, 0) of plaza_flagstone.png at exact 1:1 scale
            return (
                0.125 + (lx - ck_center) * UV_FLAGSTONE,
                0.125 + (ly - ck_center) * UV_FLAGSTONE,
            )

        add_beveled_cap_quad(
            bm, uv_layer, col_layer,
            ck_base, ck_top,
            TOP_Z, INLAY_Z,
            MAT_KEYSTONE,
            ao_col(0.88, cool=0.10),
            ao_col(1.00, warm=0.15),
            uv_scale=UV_FLAGSTONE,
            uv_fn=_corner_key_uv,
        )

        # 2 dressed granite straight frame stones per side between the corner keystones
        for x0_r, x1_r in ((-FRAME_INNER + j_gap, -j_gap), (j_gap, FRAME_INNER - j_gap)):
            base_q = [
                _rot90((x0_r, -FRAME_OUTER), q),
                _rot90((x1_r, -FRAME_OUTER), q),
                _rot90((x1_r, -FRAME_INNER), q),
                _rot90((x0_r, -FRAME_INNER), q),
            ]
            top_q = _inset_quad(base_q, frame_bev)
            add_beveled_cap_quad(
                bm, uv_layer, col_layer,
                base_q, top_q,
                TOP_Z, INLAY_Z,
                MAT_GRANITE,
                ao_col(0.86, cool=0.14),
                ao_col(0.99, warm=0.12),
                uv_scale=UV_GRANITE,
                uv_fn=_frame_uv,
            )

    # ==================================================================
    # 7. CENTRAL CIVIC COURT (|X|,|Y| <= 3.400 m)
    #    - 4 warm flagstone corner spandrel triangles (Z = +0.140 m)
    #    - 45-deg inlaid slate-granite diamond frame (Z = +0.145 m, 5 mm bevel)
    #    - Inner warm-limestone diamond court (Z = +0.140 m)
    #    - Central slate collar (Z = +0.143 m) + pale compass keystone (Z = +0.145 m)
    # ==================================================================
    diam_mid_across = 0.5 * (DIAMOND_OUTER + DIAMOND_INNER) * SQRT2_INV
    med_mid_across = 0.5 * (MEDALLION_OUTER + MEDALLION_INNER) * SQRT2_INV

    for q in range(4):
        # Corner warm-flagstone spandrel triangle filling between concentric square and diamond
        sp_2d = [
            _rot90((FRAME_INNER, FRAME_INNER), q),
            _rot90((0.0, DIAMOND_OUTER), q),
            _rot90((DIAMOND_OUTER, 0.0), q),
        ]
        sp_pts = [_v3(p, TOP_Z) for p in sp_2d]
        sp_cols = [_paving_ao(p[0], p[1], base=0.95, warm=0.14) for p in sp_2d]
        sp_uvs = [((p[0] + TILE_HALF) * UV_FLAGSTONE, (p[1] + TILE_HALF) * UV_FLAGSTONE) for p in sp_2d]
        add_face(
            bm, uv_layer, col_layer, sp_pts, MAT_FLAGSTONE, sp_cols,
            expected_n=up, uv_scale=UV_FLAGSTONE, uvs=sp_uvs,
        )

        # 45-deg diagonal-aligned isometric UV for the diamond framing band (course 4: [0.80, 1.00])
        def _diamond_uv(wx: float, wy: float, qq: int = q) -> tuple[float, float]:
            lx, ly = _rot90((wx, wy), (4 - qq) % 4)
            d_along = (ly - lx) * SQRT2_INV
            d_across = (lx + ly) * SQRT2_INV
            return (
                (d_along + 3.0) * UV_GRANITE,
                0.910 + (d_across - diam_mid_across) * UV_GRANITE,
            )

        # Clean base bed at Z = +0.140 m under the mitered stone joints
        d_bed = [
            _rot90((DIAMOND_OUTER, 0.0), q),
            _rot90((0.0, DIAMOND_OUTER), q),
            _rot90((0.0, DIAMOND_INNER), q),
            _rot90((DIAMOND_INNER, 0.0), q),
        ]
        add_face(
            bm, uv_layer, col_layer,
            [_v3(p, TOP_Z) for p in d_bed],
            MAT_SLATE,
            ao_col(0.78, cool=0.24),
            expected_n=up,
            uv_scale=UV_GRANITE,
            uvs=[_diamond_uv(p[0], p[1]) for p in d_bed],
        )

        # Split each diamond side into 2 crisp beveled slate-granite framing stones
        for t0, t1 in ((0.012, 0.492), (0.508, 0.988)):
            p0_o = ((1.0 - t0) * DIAMOND_OUTER, t0 * DIAMOND_OUTER)
            p1_o = ((1.0 - t1) * DIAMOND_OUTER, t1 * DIAMOND_OUTER)
            p1_i = ((1.0 - t1) * DIAMOND_INNER, t1 * DIAMOND_INNER)
            p0_i = ((1.0 - t0) * DIAMOND_INNER, t0 * DIAMOND_INNER)
            base_d = [_rot90(p, q) for p in (p0_o, p1_o, p1_i, p0_i)]
            top_d = _inset_quad(base_d, 0.026)
            add_beveled_cap_quad(
                bm, uv_layer, col_layer,
                base_d, top_d,
                TOP_Z, INLAY_Z,
                MAT_SLATE,
                ao_col(0.84, cool=0.18),
                ao_col(0.98, cool=0.04),
                uv_scale=UV_GRANITE,
                uv_fn=_diamond_uv,
            )

        # Inner warm-flagstone diamond court (continuous world-aligned 0.75 m square paving)
        mid_r = 0.5 * (DIAMOND_INNER + MEDALLION_OUTER)
        for r_lo, r_hi in ((MEDALLION_OUTER, mid_r), (mid_r, DIAMOND_INNER)):
            c_2d = [
                _rot90((r_hi, 0.0), q),
                _rot90((0.0, r_hi), q),
                _rot90((0.0, r_lo), q),
                _rot90((r_lo, 0.0), q),
            ]
            c_pts = [_v3(p, TOP_Z) for p in c_2d]
            c_cols = [_paving_ao(p[0], p[1], base=0.98, warm=0.16) for p in c_2d]
            c_uvs = [((p[0] + TILE_HALF) * UV_FLAGSTONE, (p[1] + TILE_HALF) * UV_FLAGSTONE) for p in c_2d]
            add_face(
                bm, uv_layer, col_layer, c_pts, MAT_FLAGSTONE, c_cols,
                expected_n=up, uv_scale=UV_FLAGSTONE, uvs=c_uvs,
            )

        # Central slate compass collar (45-deg aligned inside course 1: [0.20, 0.40])
        def _collar_uv(wx: float, wy: float, qq: int = q) -> tuple[float, float]:
            lx, ly = _rot90((wx, wy), (4 - qq) % 4)
            d_along = (ly - lx) * SQRT2_INV
            d_across = (lx + ly) * SQRT2_INV
            return (
                (d_along + 1.5) * UV_GRANITE,
                0.305 + (d_across - med_mid_across) * UV_GRANITE,
            )

        m_base = [
            _rot90((MEDALLION_OUTER, 0.0), q),
            _rot90((0.0, MEDALLION_OUTER), q),
            _rot90((0.0, MEDALLION_INNER), q),
            _rot90((MEDALLION_INNER, 0.0), q),
        ]
        m_top = _inset_quad(m_base, 0.022)
        add_beveled_cap_quad(
            bm, uv_layer, col_layer,
            m_base, m_top,
            TOP_Z, TOP_Z + 0.003,
            MAT_SLATE,
            ao_col(0.84, cool=0.16),
            ao_col(0.96, cool=0.04),
            uv_scale=UV_GRANITE,
            uv_fn=_collar_uv,
        )

    # Central dressed pale-limestone compass diamond keystone (|x|+|y| <= MEDALLION_INNER)
    # Rotated 45-deg isometric UVs centered at (0.50, 0.50) of plaza_flagstone.png so
    # its 4 inner limestone quadrants form a crisp symmetric civic compass cross!
    key_base = [
        (MEDALLION_INNER, 0.0),
        (0.0, MEDALLION_INNER),
        (-MEDALLION_INNER, 0.0),
        (0.0, -MEDALLION_INNER),
    ]
    key_top = _inset_quad(key_base, 0.032)

    def _center_key_uv(wx: float, wy: float) -> tuple[float, float]:
        dx = (wx + wy) * SQRT2_INV
        dy = (wy - wx) * SQRT2_INV
        return (0.500 + dx * UV_FLAGSTONE, 0.500 + dy * UV_FLAGSTONE)

    add_beveled_cap_quad(
        bm, uv_layer, col_layer,
        key_base, key_top,
        TOP_Z, INLAY_Z,
        MAT_KEYSTONE,
        ao_col(0.88, cool=0.10),
        ao_col(1.00, warm=0.16),
        uv_scale=UV_FLAGSTONE,
        uv_fn=_center_key_uv,
    )

    # Every face above was explicitly wound against `expected_n` via `add_face`;
    # do NOT call `bmesh.ops.recalc_face_normals` on disconnected top quads, or
    # Blender flips ~half of the paving top faces downward (backface-culled in Godot).
    for f in bm.faces:
        f.normal_update()
        f.smooth = True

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
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)

    # Default smooth shading + selective sharp creases at 45 deg via EDGE_SPLIT
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(45.0)
    mod.use_edge_sharp = False
    return obj


# ---------------------------------------------------------------------------
# Pass 2 glTF Export & Contract Verification
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object, out_dir: str, asset_id: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{asset_id}.gltf")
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

    # Normalize external texture URIs strictly to ../textures/plaza_*.png and
    # remove any duplicate PNGs Blender may have written beside the .gltf.
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(out_dir, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        fname = TEX_FLAGSTONE if "flagstone" in raw else TEX_GRANITE
        img["uri"] = f"../textures/{fname}"
        img["name"] = fname
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    # Deduplicate images/textures in case Blender emitted separate image entries
    # for materials sharing the same PNG texture.
    uri_to_new_img: dict[str, int] = {}
    old_img_to_new: dict[int, int] = {}
    new_images: list[dict] = []
    for old_i, img in enumerate(doc.get("images", [])):
        uri = img["uri"]
        if uri not in uri_to_new_img:
            uri_to_new_img[uri] = len(new_images)
            new_images.append(img)
        old_img_to_new[old_i] = uri_to_new_img[uri]
    if new_images:
        doc["images"] = new_images
        for tex in doc.get("textures", []):
            if "source" in tex:
                tex["source"] = old_img_to_new[tex["source"]]

    # Deduplicate texture entries that point to identical (sampler, source)
    tex_key_to_new: dict[tuple, int] = {}
    old_tex_to_new: dict[int, int] = {}
    new_textures: list[dict] = []
    for old_t, tex in enumerate(doc.get("textures", [])):
        key = (tex.get("sampler"), tex.get("source"))
        if key not in tex_key_to_new:
            tex_key_to_new[key] = len(new_textures)
            new_textures.append(tex)
        old_tex_to_new[old_t] = tex_key_to_new[key]
    if new_textures:
        doc["textures"] = new_textures
        for mat in doc.get("materials", []):
            bct = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture")
            if bct is not None and "index" in bct:
                bct["index"] = old_tex_to_new[bct["index"]]

    # Normalize matte travel-poster PBR contract on every material
    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    factor_by_name = {name: list(fac) for (name, _, fac) in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        pbr["baseColorFactor"] = factor_by_name.get(mname, [1.0, 1.0, 1.0, 1.0])
        exts = mat.setdefault("extensions", {})
        exts["KHR_materials_specular"] = {"specularFactor": 0.0}

    for node in doc.get("nodes", []):
        node.pop("translation", None)
        node.pop("rotation", None)
        node.pop("scale", None)
        node.pop("matrix", None)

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
    if atype == "VEC2" and ctype == 5126:
        stride = bv.get("byteStride") or 8
        return [struct.unpack_from("<2f", blob, start + i * stride) for i in range(acc["count"])]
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
    """Verify exact bounds, tri count, external texture URIs, matte PBR contract,
    linear COLOR_0 >= 0.27, zero COLOR_1, and zero node transforms."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"unexpected node transform '{k}'"

    images = doc.get("images", [])
    expected_uris = {
        f"../textures/{TEX_GRANITE}",
        f"../textures/{TEX_FLAGSTONE}",
    }
    found_uris = {img.get("uri", "") for img in images}
    assert found_uris == expected_uris, f"unexpected texture URIs: {found_uris} vs {expected_uris}"
    assert len(images) == 2, f"expected exactly 2 deduplicated images, got {len(images)}"
    for img in images:
        disk = os.path.normpath(os.path.join(os.path.dirname(path), img["uri"]))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0
        assert "baseColorTexture" in pbr, f"{mat.get('name')} missing baseColorTexture"
        for ch in pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0]):
            assert 0.0 <= ch <= 1.0, f"baseColorFactor out of [0, 1]: {ch}"

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    top_mn_x, top_mx_x = math.inf, -math.inf
    top_mn_z, top_mx_z = math.inf, -math.inf
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    surfaces = []

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"
            assert "COLOR_0" in attrs, "missing COLOR_0"
            assert "COLOR_1" not in attrs, "unexpected COLOR_1"
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            uvs = _read_accessor(doc, blob, attrs["TEXCOORD_0"])
            assert len(uvs) == len(pos), "TEXCOORD_0 count mismatch"
            for uv in uvs:
                assert math.isfinite(uv[0]) and math.isfinite(uv[1]), f"non-finite UV: {uv}"
            idx = _read_accessor(doc, blob, prim["indices"])
            tri_count = len(idx) // 3
            total_tris += tri_count
            mat_name = doc["materials"][prim["material"]]["name"]
            surfaces.append((mat_name, tri_count))
            for t in range(0, len(idx), 3):
                p0, p1, p2 = pos[idx[t]], pos[idx[t + 1]], pos[idx[t + 2]]
                if min(p0[1], p1[1], p2[1]) > 0.05:
                    ax, ay, az = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
                    bx, by, bz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
                    nx = ay * bz - az * by
                    ny = az * bx - ax * bz
                    nz = ax * by - ay * bx
                    nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
                    if nlen > 1e-8 and abs(ny) / nlen > 0.5:
                        assert ny > 0.0, (
                            f"{mat_name}: inverted top paving face (ny={ny:.4f}) at {p0}"
                        )
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
                if p[1] >= -1e-4:
                    top_mn_x = min(top_mn_x, p[0])
                    top_mx_x = max(top_mx_x, p[0])
                    top_mn_z = min(top_mn_z, p[2])
                    top_mx_z = max(top_mx_z, p[2])
            cols = _read_accessor(doc, blob, attrs["COLOR_0"])
            for c in cols:
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    assert abs((top_mx_x - top_mn_x) - 12.0) < 1e-3, f"expected 12.000 m top X, got {top_mx_x - top_mn_x:.4f}"
    assert abs((top_mx_z - top_mn_z) - 12.0) < 1e-3, f"expected 12.000 m top Z, got {top_mx_z - top_mn_z:.4f}"
    assert abs(mn[1] - BURIED_Z0) < 1e-3, f"expected buried Y={BURIED_Z0:.3f}, got {mn[1]:.4f}"
    assert abs(mx[1] - INLAY_Z) < 1e-3, f"expected top inlay Y={INLAY_Z:.3f}, got {mx[1]:.4f}"
    assert 500 <= total_tris <= 1400, f"tri count {total_tris} outside target [500, 1400]"

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "top_footprint": [top_mx_x - top_mn_x, top_mx_z - top_mn_z],
        "tris": total_tris,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(doc.get("materials", [])),
        "surfaces": surfaces,
        "images": sorted(found_uris),
    }


# ---------------------------------------------------------------------------
# 3-Panel Final Preview Renderer (`tools/models/previews/pp_plaza_slab.png`):
#   Top-Left  (Panel 1): 3/4 Hero view (mitered border, inlaid flagstone, buried skirt)
#   Top-Right (Panel 3): Gentle 10-deg town square slope test (zero downhill hover!)
#   Bottom    (Panel 2): 2-tile seamless tiling check (24 m x 12 m town square)
# ---------------------------------------------------------------------------


def _make_simple_mat(
    name: str,
    rgba: tuple[float, float, float, float],
    alpha: float = 1.0,
) -> bpy.types.Material:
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


def _setup_lighting_and_world(scene: bpy.types.Scene) -> None:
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
    sun.rotation_euler = (math.radians(44), 0.0, math.radians(-32))

    bpy.ops.object.light_add(type="AREA", location=(12.0, -22.0, 14.0))
    fill = bpy.context.active_object
    fill.data.energy = 800.0
    fill.data.size = 18.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(60), 0.0, math.radians(28))


def _clear_preview_helpers() -> None:
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True


def _render_scene_to(out_path: str, res_x: int, res_y: int) -> None:
    scene = bpy.context.scene
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 32
            bpy.ops.render.render(write_still=True)
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)


def _render_hero_panel(obj: bpy.types.Object, out_path: str, res_x: int, res_y: int) -> None:
    """Panel 1: 3/4 hero view showing mitered border, inlaid flagstone, and buried skirt."""
    _clear_preview_helpers()
    created = []

    dup = obj.copy()
    dup.name = "hero_tile"
    dup.location = (0.0, 0.0, 0.0)
    dup.rotation_euler = (0.0, 0.0, 0.0)
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)
    created.append(dup)

    # Translucent Z = 0.00 m nominal ground datum plane so buried ashlar skirt reads clearly
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (18.5, 18.5, 1.0)
    gplane.data.materials.append(_make_simple_mat("GroundDatum", (0.28, 0.42, 0.22, 1.0), alpha=0.34))
    created.append(gplane)

    # Crisp white Z = 0 datum outline frame on front edges
    for loc, scl in (
        ((0.0, -9.2, 0.0), (18.5, 0.06, 0.06)),
        ((9.2, 0.0, 0.0), (0.06, 18.5, 0.06)),
    ):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
        dline = bpy.context.active_object
        dline.scale = scl
        dline.data.materials.append(_make_simple_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95))
        created.append(dline)

    bpy.context.view_layer.update()
    _setup_lighting_and_world(bpy.context.scene)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.ortho_scale = 18.8
    cam.data.clip_start = 0.1
    cam.data.clip_end = 160.0
    _aim_camera(cam, Vector((17.0, -21.0, 14.5)), Vector((0.0, 0.0, -0.55)))
    bpy.context.scene.camera = cam

    _render_scene_to(out_path, res_x, res_y)
    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)


def _render_slope_panel(obj: bpy.types.Object, out_path: str, res_x: int, res_y: int) -> None:
    """Panel 3: Gentle 10-deg town square slope test proving zero hover on downhill corner."""
    _clear_preview_helpers()
    created = []

    dup = obj.copy()
    dup.name = "slope_tile"
    dup.location = (0.0, 0.0, 0.0)
    dup.rotation_euler = (0.0, 0.0, 0.0)
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)
    created.append(dup)

    slope_rad = math.radians(10.0)
    tan_s = math.tan(slope_rad)
    x_hinge = -3.5
    z_uphill = 0.02

    def z_terr(x: float) -> float:
        if x <= x_hinge:
            return z_uphill
        return z_uphill - (x - x_hinge) * tan_s

    tbm = bmesh.new()
    xs = [-10.0, x_hinge, 6.0, 11.5]
    ys = [-10.5, 10.5]
    z_base = -3.2

    for ix in range(len(xs) - 1):
        x0, x1 = xs[ix], xs[ix + 1]
        v0 = tbm.verts.new((x0, ys[0], z_terr(x0)))
        v1 = tbm.verts.new((x1, ys[0], z_terr(x1)))
        v2 = tbm.verts.new((x1, ys[1], z_terr(x1)))
        v3 = tbm.verts.new((x0, ys[1], z_terr(x0)))
        tbm.faces.new((v0, v1, v2, v3))

    for ix in range(len(xs) - 1):
        x0, x1 = xs[ix], xs[ix + 1]
        tbm.faces.new((
            tbm.verts.new((x0, ys[0], z_base)),
            tbm.verts.new((x1, ys[0], z_base)),
            tbm.verts.new((x1, ys[0], z_terr(x1))),
            tbm.verts.new((x0, ys[0], z_terr(x0))),
        ))
        tbm.faces.new((
            tbm.verts.new((x1, ys[1], z_base)),
            tbm.verts.new((x0, ys[1], z_base)),
            tbm.verts.new((x0, ys[1], z_terr(x0))),
            tbm.verts.new((x1, ys[1], z_terr(x1))),
        ))
    tbm.faces.new((
        tbm.verts.new((xs[0], ys[1], z_base)),
        tbm.verts.new((xs[0], ys[0], z_base)),
        tbm.verts.new((xs[0], ys[0], z_terr(xs[0]))),
        tbm.verts.new((xs[0], ys[1], z_terr(xs[0]))),
    ))
    tbm.faces.new((
        tbm.verts.new((xs[-1], ys[0], z_base)),
        tbm.verts.new((xs[-1], ys[1], z_base)),
        tbm.verts.new((xs[-1], ys[1], z_terr(xs[-1]))),
        tbm.verts.new((xs[-1], ys[0], z_terr(xs[-1]))),
    ))
    bmesh.ops.recalc_face_normals(tbm, faces=tbm.faces)
    tmesh = bpy.data.meshes.new("SlopeTerrain10Deg")
    tbm.to_mesh(tmesh)
    tbm.free()
    tobj = bpy.data.objects.new("SlopeTerrain10Deg", tmesh)
    tobj.data.materials.append(_make_simple_mat("AlpineMeadow", (0.16, 0.28, 0.09, 1.0), alpha=1.0))
    bpy.context.collection.objects.link(tobj)
    created.append(tobj)

    # Subtle white 10-deg reference grade strip hugging the downhill ground seam
    for y_ref in (-6.22,):
        rbm = bmesh.new()
        x0, x1 = x_hinge, 6.6
        w = 0.055
        rbm.faces.new((
            rbm.verts.new((x0, y_ref, z_terr(x0) + 0.015)),
            rbm.verts.new((x1, y_ref, z_terr(x1) + 0.015)),
            rbm.verts.new((x1, y_ref, z_terr(x1) + 0.015 + w)),
            rbm.verts.new((x0, y_ref, z_terr(x0) + 0.015 + w)),
        ))
        rmesh = bpy.data.meshes.new("SlopeLine10Deg")
        rbm.to_mesh(rmesh)
        rbm.free()
        robj = bpy.data.objects.new("SlopeLine10Deg", rmesh)
        robj.data.materials.append(_make_simple_mat("SlopeLineMat", (0.96, 0.98, 1.0, 1.0), alpha=1.0))
        bpy.context.collection.objects.link(robj)
        created.append(robj)

    bpy.context.view_layer.update()
    _setup_lighting_and_world(bpy.context.scene)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.ortho_scale = 20.4
    cam.data.clip_start = 0.1
    cam.data.clip_end = 160.0
    _aim_camera(cam, Vector((14.5, -24.5, 6.2)), Vector((0.8, 0.0, -0.75)))
    bpy.context.scene.camera = cam

    _render_scene_to(out_path, res_x, res_y)
    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)


def _render_tiling_panel(obj: bpy.types.Object, out_path: str, res_x: int, res_y: int) -> None:
    """Panel 2: 2-tile seamless tiling/composition check (24 m x 12 m town square)."""
    _clear_preview_helpers()
    created = []

    for x_pos, name in ((-TILE_HALF, "tile_left"), (TILE_HALF, "tile_right")):
        dup = obj.copy()
        dup.name = name
        dup.location = (x_pos, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, 0.0)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    # Ground meadow collar surrounding the 24 m x 12 m civic square at Z = 0.00 m
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (34.0, 22.0, 1.0)
    gplane.data.materials.append(_make_simple_mat("SquareMeadow", (0.20, 0.34, 0.14, 1.0), alpha=0.45))
    created.append(gplane)

    bpy.context.view_layer.update()
    _setup_lighting_and_world(bpy.context.scene)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.ortho_scale = 34.5
    cam.data.clip_start = 0.1
    cam.data.clip_end = 180.0
    _aim_camera(cam, Vector((6.5, -26.0, 17.5)), Vector((0.0, 0.2, -0.35)))
    bpy.context.scene.camera = cam

    _render_scene_to(out_path, res_x, res_y)
    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)


def render_final_preview(obj: bpy.types.Object) -> str:
    """Composite 3-panel final preview `tools/models/previews/pp_plaza_slab.png`:
      Top-Left:  Panel 1 — Front 3/4 hero view (border, inlay, buried skirt)
      Top-Right: Panel 3 — 10-deg town square slope test (zero downhill hover)
      Bottom:    Panel 2 — 2-tile seamless town-square tiling check
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    p1_path = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p1.png")
    p2_path = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p2.png")
    p3_path = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p3.png")

    bar = 6
    half_w = 897
    w = half_w * 2 + bar  # 1800 px
    h_top = 560
    h_bot = 540

    _render_hero_panel(obj, p1_path, half_w, h_top)
    _render_slope_panel(obj, p3_path, half_w, h_top)
    _render_tiling_panel(obj, p2_path, w, h_bot)

    img1 = bpy.data.images.load(p1_path, check_existing=False)
    img2 = bpy.data.images.load(p2_path, check_existing=False)
    img3 = bpy.data.images.load(p3_path, check_existing=False)

    px1 = list(img1.pixels[:])
    px2 = list(img2.pixels[:])
    px3 = list(img3.pixels[:])

    bar_col = [0.16, 0.22, 0.30, 1.0]
    vbar = bar_col * bar

    top_rows: list[float] = []
    stride_half = half_w * 4
    for row in range(h_top):
        off = row * stride_half
        top_rows.extend(px1[off : off + stride_half])
        top_rows.extend(vbar)
        top_rows.extend(px3[off : off + stride_half])

    hbar = bar_col * (w * bar)
    total_h = h_bot + bar + h_top
    sheet = bpy.data.images.new(f"{ASSET_ID}_final_sheet", w, total_h, alpha=False)
    # Blender image buffer is bottom-to-top: Panel 2 bottom, horizontal divider, Top row
    sheet.pixels.foreach_set(px2 + hbar + top_rows)
    sheet.update()
    sheet.filepath_raw = out_path
    sheet.file_format = "PNG"
    sheet.save()

    for img in (img1, img2, img3, sheet):
        bpy.data.images.remove(img)
    for tmp in (p1_path, p2_path, p3_path):
        if os.path.isfile(tmp):
            os.remove(tmp)

    print(f"rendered 3-panel final preview {out_path} ({w}x{total_h})")
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_paths = generate_textures()
    mats = make_materials(tex_paths)
    obj = build_plaza_slab(mats)
    gltf_path = export_gltf(obj, MODELS_DIR, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    tf = stats["top_footprint"]
    print("=== pp_plaza_slab Pass 2 Final Summary ===")
    print(f"glTF:          {gltf_path}")
    print(f"Textures:      {', '.join(stats['images'])}")
    print(f"Preview:       {preview_path}")
    print(f"Top footprint: {tf[0]:.3f} m x {tf[1]:.3f} m (exact modular tile pitch)")
    print(f"AABB min:      X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m (glTF Y-up)")
    print(f"AABB max:      X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m (glTF Y-up)")
    print(f"Total size:    X={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (top paving={TOP_Z:.3f} m, inlay={mx[1]:.3f} m), Z={sz[2]:.3f} m")
    print(f"Buried skirt:  glTF Y = {mn[1]:.3f} m (target {BURIED_Z0:.3f} m, closed bottom cap)")
    print(f"Triangles:     {stats['tris']} ({', '.join(f'{m}:{t}' for m, t in stats['surfaces'])})")
    print(f"Materials:     {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"COLOR_0 lin:   [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}] (>= 0.27, zero COLOR_1)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
