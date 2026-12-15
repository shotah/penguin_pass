# SPDX-License-Identifier: CC0-1.0
"""Pass 2 Final Polish for `pp_bunting_span` (European Classics Street Bunting Span).

Overhead European Classics Street Bunting / Pennant Flag String spanning across
Millbrook Old Town's cobbled street.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Span across the road (Blender X, matching `pp_start_arch`):
  - Two sturdy timber/iron street flagpoles at X = -5.60 m and X = +5.60 m
    (11.20 m center-to-center, total width ~11.92 m, clear curb span ~10.48 m)
    so the poles and curb collars sit cleanly outside the 7.2 m road ribbon.
- Chase-camera clearance (CRITICAL):
  - Two catenary cables strung across between the poles (top finial Z = 8.20 m).
  - Upper rope: Z = 7.78 m at poles -> 7.06 m at center.
  - Lower rope: Z = 7.12 m at poles -> 6.44 m at center.
  - Lowest pennant tip strictly >= Z = 5.80 m across the entire -4.5..+4.5 m
    road corridor (actual ~5.94 m) so riders and the chase camera glide cleanly
    underneath.
- Buried pole footings:
  - Both end poles sit on stepped octagonal granite curb collars extending
    cleanly down to Z = -1.20 m with closed bottom caps (origin_at_base = false,
    lift_m = 0.0).
- Pass 2 Polish:
  - 512x512 seamless procedural textures (`bunting_span_wood.png`,
    `bunting_span_stone.png`, `bunting_span_cloth.png`) with sRGB luminance
    strictly in 0.18..0.88.
  - Subtle 3D wind-flutter curvature on every solid triangular & swallowtail
    pennant (zero doubleSided cards), default smooth shading with 45 deg
    EDGE_SPLIT creases, smooth continuous linear COLOR_0 >= 0.27, optimized
    polycount (~2,100-2,600 tris), opaque matte PBR (roughness = 0.96,
    metallic = 0.0, specularFactor = 0.0), zero node transforms.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_bunting_span.py"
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

ASSET_ID = "pp_bunting_span"
TEX_SIZE = 512

# ---------------------------------------------------------------------------
# Key dimensions (Blender Z-up, 1 unit = 1 m)
# ---------------------------------------------------------------------------

POLE_X = 5.60             # Pole centres at X = +-5.60 m (11.20 m spacing)
BURIED_Z0 = -1.20         # Buried granite curb collar footing depth
POLE_TOP_Z = 8.20         # Top of brass ball finial spire
CLEARANCE_MIN_Z = 5.80    # Required minimum pennant tip Z across -4.5..+4.5 m
CORRIDOR_HALF_X = 4.50    # Road corridor half-width for clearance check

# Catenary rope anchors & mid-span sag
ROPE_ANCHOR_X = 5.44      # Inner rigging eye-ring anchor on each pole
UPPER_ROPE_Z_END = 7.78
UPPER_ROPE_Z_MID = 7.06
UPPER_ROPE_Y = -0.025

LOWER_ROPE_Z_END = 7.12
LOWER_ROPE_Z_MID = 6.44
LOWER_ROPE_Y = 0.025

# Solid 3D fluttering pennant dimensions
PENNANT_WIDTH = 0.42
PENNANT_HEIGHT = 0.52     # Total height including 0.025 m rope overlap
PENNANT_OVERLAP = 0.025   # Top of pennant wraps into the rope
PENNANT_TOP_THICK = 0.036 # Wrapped header thickness along rope
PENNANT_TIP_THICK = 0.024 # Solid fluttering tip thickness (zero doubleSided cards)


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


def ao_col(v: float, warm: float = 0.0, cool: float = 0.0) -> tuple[float, float, float, float]:
    """Safe sRGB vertex AO colour (clamped >= 0.62 sRGB -> linear >= 0.34 >= 0.27)."""
    v = max(0.62, min(1.0, v))
    return (
        clamp01(v + warm * 0.028 - cool * 0.035),
        clamp01(v + warm * 0.012 - cool * 0.010),
        clamp01(v - warm * 0.020 + cool * 0.030),
        1.0,
    )


# ---------------------------------------------------------------------------
# Procedural 512x512 seamless textures (vectorized NumPy, sRGB luma 0.18..0.88)
# ---------------------------------------------------------------------------


def _periodic_vnoise(u: np.ndarray, v: np.ndarray, px: int, py: int, seed: int) -> np.ndarray:
    """Seamless periodic 2D value noise on [0, 1)^2."""
    rng = np.random.default_rng(seed)
    grid = rng.random((py, px), dtype=np.float32)
    x = u * px
    y = v * py
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    fx = (x - ix).astype(np.float32)
    fy = (y - iy).astype(np.float32)
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0 = ix % px
    x1 = (ix + 1) % px
    y0 = iy % py
    y1 = (iy + 1) % py
    a = grid[y0, x0]
    b = grid[y0, x1]
    c = grid[y1, x0]
    d = grid[y1, x1]
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _periodic_fbm(u: np.ndarray, v: np.ndarray, px: int, py: int, octaves: int, seed: int) -> np.ndarray:
    val = np.zeros_like(u, dtype=np.float32)
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        val += amp * _periodic_vnoise(u, v, px * (1 << o), py * (1 << o), seed + o * 101)
        norm += amp
        amp *= 0.5
    return val / norm


def _save_srgb_png(arr_rgb: np.ndarray, path: str) -> tuple[float, float]:
    """Clamp sRGB luminance safely into [0.18, 0.88] and write 512x512 PNG."""
    rgb = np.clip(arr_rgb, 0.0, 1.0).astype(np.float32)
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    # Gentle luminance clamp preserving hue
    lo_mask = lum < 0.19
    if np.any(lo_mask):
        scale = np.where(lum > 1e-4, 0.19 / np.maximum(lum, 1e-4), 1.0)
        rgb[lo_mask] = np.clip(rgb[lo_mask] * scale[lo_mask, None], 0.0, 1.0)
    hi_mask = lum > 0.87
    if np.any(hi_mask):
        scale = 0.87 / np.maximum(lum, 1e-4)
        rgb[hi_mask] = np.clip(rgb[hi_mask] * scale[hi_mask, None], 0.0, 1.0)

    lum_final = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    min_l = float(lum_final.min())
    max_l = float(lum_final.max())
    assert 0.18 <= min_l and max_l <= 0.88, f"{path} luma out of bounds: {min_l:.3f}..{max_l:.3f}"

    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w, _ = rgb.shape
    rgba = np.ones((h, w, 4), dtype=np.float32)
    # Blender Image.pixels expects linear values when colorspace is sRGB, OR we set
    # view_transform Standard and store sRGB via Image.colorspace_settings = 'Non-Color'
    # so pixel bytes are written verbatim as sRGB PNG!
    rgba[:, :, :3] = rgb
    img = bpy.data.images.new(os.path.basename(path), width=w, height=h, alpha=False)
    img.colorspace_settings.name = "Non-Color"
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    return min_l, max_l


def generate_textures() -> dict[str, str]:
    """Generate 3 seamless 512x512 procedural textures with `bunting_span_*` prefix."""
    os.makedirs(TEX_DIR, exist_ok=True)
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float32)
    u, v = np.meshgrid(lin, lin)

    # 1. bunting_span_wood.png — warm alpine oak timber grain (vertical along V)
    warp = _periodic_fbm(u, v, 4, 2, 3, seed=11) * 0.08
    grain_fine = _periodic_fbm((u + warp) % 1.0, v, 24, 4, 3, seed=23)
    rings = 0.5 + 0.5 * np.sin((u * 14.0 + warp * 18.0) * 2.0 * math.pi)
    rings = np.power(rings, 1.6)
    streaks = _periodic_vnoise(u, v, 48, 3, seed=37)
    wood_t = np.clip(0.45 * grain_fine + 0.35 * rings + 0.20 * streaks, 0.0, 1.0)
    c_dark = np.array(hex_srgb(0x6E482C), dtype=np.float32)
    c_mid = np.array(hex_srgb(0x8C5E39), dtype=np.float32)
    c_hi = np.array(hex_srgb(0xA8764B), dtype=np.float32)
    wood_rgb = np.where(
        wood_t[:, :, None] < 0.5,
        c_dark + (c_mid - c_dark) * (wood_t[:, :, None] * 2.0),
        c_mid + (c_hi - c_mid) * ((wood_t[:, :, None] - 0.5) * 2.0),
    )
    wood_path = os.path.join(TEX_DIR, "bunting_span_wood.png")
    wl0, wl1 = _save_srgb_png(wood_rgb, wood_path)

    # 2. bunting_span_stone.png — dressed alpine granite 4x4 running-bond ashlar
    rows, cols = 4, 4
    row_f = v * rows
    row_i = np.floor(row_f).astype(np.int32) % rows
    row_local = row_f - np.floor(row_f)
    u_shift = (u + (row_i % 2) * (0.5 / cols)) % 1.0
    col_f = u_shift * cols
    col_i = np.floor(col_f).astype(np.int32) % cols
    col_local = col_f - np.floor(col_f)

    # Crisp wide mortar joints + soft beveled block edges
    mortar_h = np.minimum(row_local, 1.0 - row_local)
    mortar_v = np.minimum(col_local, 1.0 - col_local)
    mortar_d = np.minimum(mortar_h, mortar_v)
    mortar_mask = np.clip((mortar_d - 0.032) / 0.022, 0.0, 1.0)
    bevel_top = np.clip((1.0 - row_local) / 0.14, 0.0, 1.0)
    bevel_bot = np.clip(row_local / 0.12, 0.0, 1.0)
    block_shade = 0.90 + 0.10 * bevel_bot + 0.06 * (1.0 - bevel_top)

    # Per-block deterministic tonal variation
    rng_blk = np.random.default_rng(77)
    blk_tone = rng_blk.uniform(0.88, 1.10, size=(rows, cols)).astype(np.float32)
    blk_warm = rng_blk.uniform(-0.025, 0.025, size=(rows, cols)).astype(np.float32)
    bt = blk_tone[row_i, col_i]
    bw = blk_warm[row_i, col_i]

    granite_noise = _periodic_fbm(u, v, 10, 10, 4, seed=91)
    speck = _periodic_vnoise(u, v, 32, 32, seed=107)
    base_stone = np.array(hex_srgb(0x8E98A3), dtype=np.float32)
    mortar_col = np.array(hex_srgb(0x555F6B), dtype=np.float32)
    stone_face = base_stone[None, None, :] * (bt * block_shade * (0.88 + 0.22 * granite_noise + 0.06 * speck))[:, :, None]
    stone_face[:, :, 0] += bw
    stone_face[:, :, 2] -= bw * 0.7
    stone_rgb = mortar_col[None, None, :] * (1.0 - mortar_mask[:, :, None]) + stone_face * mortar_mask[:, :, None]
    stone_path = os.path.join(TEX_DIR, "bunting_span_stone.png")
    sl0, sl1 = _save_srgb_png(stone_rgb, stone_path)

    # 3. bunting_span_cloth.png — light matte woven festival bunting canvas (tints cleanly)
    # Subtle warp & weft linen threads + gentle cloth slub variation
    warp_t = 0.5 + 0.5 * np.sin(u * 64.0 * 2.0 * math.pi)
    weft_t = 0.5 + 0.5 * np.sin(v * 64.0 * 2.0 * math.pi)
    weave = 0.5 * (warp_t + weft_t)
    slub_u = _periodic_vnoise(u, v, 32, 6, seed=149)
    slub_v = _periodic_vnoise(u, v, 6, 32, seed=163)
    soft_var = _periodic_fbm(u, v, 6, 6, 3, seed=179)
    cloth_val = 0.79 + 0.045 * weave + 0.025 * (slub_u + slub_v - 1.0) + 0.03 * (soft_var - 0.5)
    cloth_rgb = np.stack(
        [
            cloth_val * 1.010,
            cloth_val * 0.998,
            cloth_val * 0.972,
        ],
        axis=-1,
    )
    cloth_path = os.path.join(TEX_DIR, "bunting_span_cloth.png")
    cl0, cl1 = _save_srgb_png(cloth_rgb, cloth_path)

    print(
        f"textures generated: wood luma=[{wl0:.3f},{wl1:.3f}], "
        f"stone luma=[{sl0:.3f},{sl1:.3f}], cloth luma=[{cl0:.3f},{cl1:.3f}]"
    )
    return {
        "wood": wood_path,
        "stone": stone_path,
        "cloth": cloth_path,
    }


# ---------------------------------------------------------------------------
# Pass 2 textured + solid matte PBR materials
# ---------------------------------------------------------------------------

# (name, tex_key_or_None, tint_hex_or_None)
MAT_DEFS: list[tuple[str, str | None, int | None]] = [
    ("GraniteStone", "stone", None),       # 0: octagonal granite curb plinth & buried footing
    ("OakTimber", "wood", None),           # 1: warm alpine oak flagpole shaft
    ("ForgedIron", None, 0x263447),        # 2: forged-iron shoe, bands, brackets (luma >= 0.18)
    ("BrassFinial", None, 0xFFD166),       # 3: brass ball finials
    ("HempRope", "cloth", 0xC6A97E),       # 4: woven warm hemp catenary cables
    ("PennantEmber", "cloth", 0xF08A4B),   # 5: ember festival pennant
    ("PennantSun", "cloth", 0xFFD166),     # 6: sun festival pennant
    ("PennantAlpine", "cloth", 0x3E786B),  # 7: alpine green festival pennant
    ("PennantSlate", "cloth", 0x4C7A9C),   # 8: slate blue festival pennant
    ("PennantCream", "cloth", 0xEFE6D4),   # 9: warm cream festival pennant
]

MAT_STONE = 0
MAT_OAK = 1
MAT_IRON = 2
MAT_BRASS = 3
MAT_ROPE = 4
PENNANT_MATS = [5, 6, 7, 8, 9]


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    for name, tex_key, tint_hex in MAT_DEFS:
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
                rgb = nodes.new(type="ShaderNodeRGB")
                rgb.outputs[0].default_value = hex_lin_rgba(tint_hex)
                mix_tint = nodes.new(type="ShaderNodeMix")
                mix_tint.data_type = "RGBA"
                mix_tint.blend_type = "MULTIPLY"
                mix_tint.inputs["Factor"].default_value = 1.0
                links.new(src_socket, mix_tint.inputs["A"])
                links.new(rgb.outputs[0], mix_tint.inputs["B"])
                src_socket = mix_tint.outputs["Result"]
        else:
            rgb = nodes.new(type="ShaderNodeRGB")
            rgb.outputs[0].default_value = hex_lin_rgba(tint_hex or 0xFFFFFF)
            src_socket = rgb.outputs[0]

        mix_vc = nodes.new(type="ShaderNodeMix")
        mix_vc.data_type = "RGBA"
        mix_vc.blend_type = "MULTIPLY"
        mix_vc.inputs["Factor"].default_value = 1.0
        links.new(src_socket, mix_vc.inputs["A"])
        links.new(vc.outputs["Color"], mix_vc.inputs["B"])
        links.new(mix_vc.outputs["Result"], bsdf.inputs["Base Color"])

        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# BMesh geometry helpers (default smooth shading, clean UVs, continuous AO)
# ---------------------------------------------------------------------------


def _box_uv(p: Vector, n: Vector, uv_scale: float = 0.8) -> tuple[float, float]:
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
    colors: list[tuple[float, float, float, float]] | tuple[float, float, float, float],
    uv_scale: float = 0.8,
    uvs: list[tuple[float, float]] | None = None,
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

    per_vert_col = isinstance(colors, list)
    # Build lookup by BMVert so flipping never misaligns per-vertex UVs/colours
    v_col_map = {verts[i]: colors[i] for i in range(len(verts))} if per_vert_col else None
    v_uv_map = {verts[i]: uvs[i] for i in range(len(verts))} if uvs is not None else None
    _ = flipped

    for loop in face.loops:
        if v_uv_map is not None:
            loop[uv_layer].uv = v_uv_map[loop.vert]
        else:
            loop[uv_layer].uv = _box_uv(loop.vert.co, n, uv_scale)
        loop[col_layer] = v_col_map[loop.vert] if v_col_map is not None else colors
    return face


def add_lathe_profile(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center_xy: tuple[float, float],
    profile: list[tuple[float, float, int, tuple[float, float, float, float]]],
    sides: int,
    angle_offset: float = 0.0,
    cap_bottom: bool = False,
    cap_top: bool = False,
    smooth: bool = True,
    cyl_uv: bool = False,
    uv_scale: float = 0.8,
) -> None:
    """Build a closed or open rotational loft centered at (cx, cy) with continuous per-ring AO."""
    cx, cy = center_xy
    rings: list[list[bmesh.types.BMVert]] = []
    for z, r, _mat, _col in profile:
        ring: list[bmesh.types.BMVert] = []
        for i in range(sides):
            ang = angle_offset + (2.0 * math.pi * i) / sides
            ring.append(bm.verts.new((cx + r * math.cos(ang), cy + r * math.sin(ang), z)))
        rings.append(ring)

    for r_idx in range(len(rings) - 1):
        r0 = rings[r_idx]
        r1 = rings[r_idx + 1]
        z0, rad0, mat0, col0 = profile[r_idx]
        z1, rad1, _mat1, col1 = profile[r_idx + 1]
        for i in range(sides):
            j = (i + 1) % sides
            v00, v01 = r0[i], r0[j]
            v11, v10 = r1[j], r1[i]
            mid = (v00.co + v01.co + v11.co + v10.co) * 0.25
            radial = Vector((mid.x - cx, mid.y - cy, 0.0))
            if radial.length < 1e-6:
                radial = Vector((1.0, 0.0, 0.0))
            else:
                radial.normalize()
            dz = z1 - z0
            dr = rad1 - rad0
            out_n = Vector((radial.x * dz, radial.y * dz, -dr))
            if out_n.length < 1e-6:
                out_n = radial
            else:
                out_n.normalize()

            uv_list = None
            if cyl_uv:
                u0 = (i / sides) * 1.0
                u1 = ((i + 1) / sides) * 1.0
                uv_list = [
                    (u0, z0 * uv_scale),
                    (u1, z0 * uv_scale),
                    (u1, z1 * uv_scale),
                    (u0, z1 * uv_scale),
                ]
            add_face(
                bm,
                uv_layer,
                col_layer,
                [v00, v01, v11, v10],
                mat0,
                out_n,
                [col0, col0, col1, col1],
                uv_scale=uv_scale,
                uvs=uv_list,
                smooth=smooth,
            )

    if cap_bottom and len(rings) > 0:
        z0, _r0, mat0, col0 = profile[0]
        ctr = bm.verts.new((cx, cy, z0))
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
                col0,
                uv_scale=uv_scale,
                smooth=True,
            )

    if cap_top and len(rings) > 0:
        z1, _r1, mat1, col1 = profile[-1]
        ctr = bm.verts.new((cx, cy, z1))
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
                col1,
                uv_scale=uv_scale,
                smooth=True,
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
    color: tuple[float, float, float, float],
    cap_start: bool = True,
    cap_end: bool = True,
    smooth: bool = True,
) -> None:
    """Add a tapered polygonal strut/bracket from p0 to p1."""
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
            color,
            uv_scale=1.5,
            smooth=smooth,
        )

    if cap_start:
        add_face(bm, uv_layer, col_layer, list(reversed(ring0)), mat_idx, -z_dir, color, uv_scale=1.5, smooth=True)
    if cap_end:
        add_face(bm, uv_layer, col_layer, ring1, mat_idx, z_dir, color, uv_scale=1.5, smooth=True)


def add_curved_tube(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    points: list[Vector],
    radii: list[float],
    sides: int,
    mat_idx: int,
    color: tuple[float, float, float, float],
    cap_ends: bool = True,
) -> None:
    """Sweep a smooth closed tube along a 3D polyline (catenary cables)."""
    if len(points) < 2:
        return
    rings: list[list[bmesh.types.BMVert]] = []
    tangents: list[Vector] = []
    arc_s: list[float] = [0.0]
    for k in range(1, len(points)):
        arc_s.append(arc_s[-1] + (points[k] - points[k - 1]).length)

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
            side_y = Vector((0.0, 0.0, 1.0))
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
        c_mid = (points[k] + points[k + 1]) * 0.5
        s0, s1 = arc_s[k] * 1.6, arc_s[k + 1] * 1.6
        for i in range(sides):
            j = (i + 1) % sides
            f_mid = (r0[i].co + r0[j].co + r1[j].co + r1[i].co) * 0.25
            out_n = (f_mid - c_mid).normalized()
            u0 = i / sides
            u1 = (i + 1) / sides
            add_face(
                bm,
                uv_layer,
                col_layer,
                [r0[i], r0[j], r1[j], r1[i]],
                mat_idx,
                out_n,
                color,
                uvs=[(u0, s0), (u1, s0), (u1, s1), (u0, s1)],
                smooth=True,
            )

    if cap_ends:
        add_face(bm, uv_layer, col_layer, list(reversed(rings[0])), mat_idx, -tangents[0], color, smooth=True)
        add_face(bm, uv_layer, col_layer, rings[-1], mat_idx, tangents[-1], color, smooth=True)


# ---------------------------------------------------------------------------
# Catenary curve & solid 3D wind-fluttering festival pennant builder
# ---------------------------------------------------------------------------


def catenary_z(x: float, x_end: float, z_end: float, z_mid: float) -> float:
    """True catenary sag profile between x = -x_end and x = +x_end."""
    k = 0.85
    u = max(-1.0, min(1.0, x / x_end))
    denom = math.cosh(k) - 1.0
    t = (math.cosh(k * u) - 1.0) / denom
    return z_mid + (z_end - z_mid) * t


def catenary_dz_dx(x: float, x_end: float, z_end: float, z_mid: float) -> float:
    k = 0.85
    u = max(-1.0, min(1.0, x / x_end))
    denom = math.cosh(k) - 1.0
    return (z_end - z_mid) * (k * math.sinh(k * u) / denom) / x_end


def add_fluttering_pennant(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    rope_z: float,
    slope_dz_dx: float,
    width: float,
    height: float,
    swallowtail: bool,
    flutter_amp: float,
    flutter_twist: float,
    mat_idx: int,
) -> float:
    """Build a thick, opaque, closed 3D triangular or swallowtail pennant with subtle wind-flutter curve.

    Uses a 2-tier vertical subdivision (top header -> mid billow -> fluttering bottom tip(s))
    so smooth shading renders a gentle, lively cloth billow while keeping rim edges crisp
    via 45 deg EDGE_SPLIT. Returns the exact lowest Z coordinate for clearance checks.
    """
    tx_len = math.hypot(1.0, slope_dz_dx)
    tx = 1.0 / tx_len
    tz = slope_dz_dx / tx_len

    hw = width * 0.5
    top_z = PENNANT_OVERLAP
    bot_drop = height - PENNANT_OVERLAP
    mid_drop = bot_drop * 0.48

    # Smooth AO gradient from slightly shaded rope-header to bright sunlit fluttering body
    col_top = ao_col(0.86, warm=0.05)
    col_mid = ao_col(0.96, warm=0.12)
    col_bot = ao_col(0.99, warm=0.18)
    col_rim = ao_col(0.84, warm=0.04)

    min_z = math.inf

    def make_pair(lx: float, dz: float, frac_v: float, thick: float) -> tuple[bmesh.types.BMVert, bmesh.types.BMVert, tuple[float, float]]:
        nonlocal min_z
        # Smooth wind-flutter billow in Y + subtle left-right breeze twist
        billow = flutter_amp * math.sin(frac_v * math.pi * 0.88) + flutter_twist * (lx / hw) * (frac_v ** 1.3)
        px = cx + lx * tx
        pz = rope_z + lx * tz + dz
        py = cy + billow
        min_z = min(min_z, pz)
        ht = thick * 0.5
        vf = bm.verts.new((px, py - ht, pz))
        vb = bm.verts.new((px, py + ht, pz))
        uv = ((lx / width) + 0.5, 1.0 - frac_v)
        return vf, vb, uv

    if not swallowtail:
        # Triangular pennant: Top (2) -> Mid (2) -> Tip (2 blunted at 0.014 m)
        t_mid_thick = 0.5 * (PENNANT_TOP_THICK + PENNANT_TIP_THICK)
        tl_f, tl_b, tl_uv = make_pair(-hw, top_z, 0.0, PENNANT_TOP_THICK)
        tr_f, tr_b, tr_uv = make_pair(hw, top_z, 0.0, PENNANT_TOP_THICK)
        ml_f, ml_b, ml_uv = make_pair(-hw * 0.52, -mid_drop, 0.48, t_mid_thick)
        mr_f, mr_b, mr_uv = make_pair(hw * 0.52, -mid_drop, 0.48, t_mid_thick)
        bl_f, bl_b, bl_uv = make_pair(-0.014, -bot_drop, 1.0, PENNANT_TIP_THICK)
        br_f, br_b, br_uv = make_pair(0.014, -bot_drop, 1.0, PENNANT_TIP_THICK)

        # Front (-Y) and Back (+Y) smooth-shaded curved cloth quads
        add_face(bm, uv_layer, col_layer, [tl_f, tr_f, mr_f, ml_f], mat_idx, Vector((0, -1, 0)), [col_top, col_top, col_mid, col_mid], uvs=[tl_uv, tr_uv, mr_uv, ml_uv], smooth=True)
        add_face(bm, uv_layer, col_layer, [ml_f, mr_f, br_f, bl_f], mat_idx, Vector((0, -1, 0)), [col_mid, col_mid, col_bot, col_bot], uvs=[ml_uv, mr_uv, br_uv, bl_uv], smooth=True)

        add_face(bm, uv_layer, col_layer, [tl_b, ml_b, mr_b, tr_b], mat_idx, Vector((0, 1, 0)), [col_top, col_mid, col_mid, col_top], uvs=[tl_uv, ml_uv, mr_uv, tr_uv], smooth=True)
        add_face(bm, uv_layer, col_layer, [ml_b, bl_b, br_b, mr_b], mat_idx, Vector((0, 1, 0)), [col_mid, col_bot, col_bot, col_mid], uvs=[ml_uv, bl_uv, br_uv, mr_uv], smooth=True)

        # Perimeter rim loop (clockwise looking from -Y): TL -> TR -> MR -> BR -> BL -> ML
        perim_f = [tl_f, tr_f, mr_f, br_f, bl_f, ml_f]
        perim_b = [tl_b, tr_b, mr_b, br_b, bl_b, ml_b]
    else:
        # Swallowtail pennant: Top (2) -> Mid (3 with center notch-lead) -> Bottom (2 tails + notch)
        t_mid_thick = 0.5 * (PENNANT_TOP_THICK + PENNANT_TIP_THICK)
        bot_hw = hw * 0.84
        mid_hw = hw * 0.92
        notch_drop = bot_drop * 0.65

        tl_f, tl_b, tl_uv = make_pair(-hw, top_z, 0.0, PENNANT_TOP_THICK)
        tr_f, tr_b, tr_uv = make_pair(hw, top_z, 0.0, PENNANT_TOP_THICK)
        ml_f, ml_b, ml_uv = make_pair(-mid_hw, -mid_drop, 0.48, t_mid_thick)
        mc_f, mc_b, mc_uv = make_pair(0.0, -notch_drop, 0.65, t_mid_thick)
        mr_f, mr_b, mr_uv = make_pair(mid_hw, -mid_drop, 0.48, t_mid_thick)
        bl_f, bl_b, bl_uv = make_pair(-bot_hw, -bot_drop, 1.0, PENNANT_TIP_THICK)
        br_f, br_b, br_uv = make_pair(bot_hw, -bot_drop, 1.0, PENNANT_TIP_THICK)

        # Front (-Y): upper band (2 tris + quad split cleanly at center) + 2 swallowtail wings
        add_face(bm, uv_layer, col_layer, [tl_f, tr_f, mr_f, mc_f], mat_idx, Vector((0, -1, 0)), [col_top, col_top, col_mid, col_mid], uvs=[tl_uv, tr_uv, mr_uv, mc_uv], smooth=True)
        add_face(bm, uv_layer, col_layer, [tl_f, mc_f, ml_f], mat_idx, Vector((0, -1, 0)), [col_top, col_mid, col_mid], uvs=[tl_uv, mc_uv, ml_uv], smooth=True)
        add_face(bm, uv_layer, col_layer, [ml_f, mc_f, bl_f], mat_idx, Vector((0, -1, 0)), [col_mid, col_mid, col_bot], uvs=[ml_uv, mc_uv, bl_uv], smooth=True)
        add_face(bm, uv_layer, col_layer, [mc_f, mr_f, br_f], mat_idx, Vector((0, -1, 0)), [col_mid, col_mid, col_bot], uvs=[mc_uv, mr_uv, br_uv], smooth=True)

        # Back (+Y)
        add_face(bm, uv_layer, col_layer, [tl_b, mc_b, mr_b, tr_b], mat_idx, Vector((0, 1, 0)), [col_top, col_mid, col_mid, col_top], uvs=[tl_uv, mc_uv, mr_uv, tr_uv], smooth=True)
        add_face(bm, uv_layer, col_layer, [tl_b, ml_b, mc_b], mat_idx, Vector((0, 1, 0)), [col_top, col_mid, col_mid], uvs=[tl_uv, ml_uv, mc_uv], smooth=True)
        add_face(bm, uv_layer, col_layer, [ml_b, bl_b, mc_b], mat_idx, Vector((0, 1, 0)), [col_mid, col_bot, col_mid], uvs=[ml_uv, bl_uv, mc_uv], smooth=True)
        add_face(bm, uv_layer, col_layer, [mc_b, br_b, mr_b], mat_idx, Vector((0, 1, 0)), [col_mid, col_bot, col_mid], uvs=[mc_uv, br_uv, mr_uv], smooth=True)

        # Perimeter rim loop (clockwise looking from -Y): TL -> TR -> MR -> BR -> MC -> BL -> ML
        perim_f = [tl_f, tr_f, mr_f, br_f, mc_f, bl_f, ml_f]
        perim_b = [tl_b, tr_b, mr_b, br_b, mc_b, bl_b, ml_b]

    # Close full 3D rim perimeter
    n_p = len(perim_f)
    center_xz = Vector((cx, cy, rope_z - bot_drop * 0.35))
    for i in range(n_p):
        j = (i + 1) % n_p
        p_mid = (perim_f[i].co + perim_f[j].co + perim_b[j].co + perim_b[i].co) * 0.25
        edge_v = perim_f[j].co - perim_f[i].co
        rim_n = Vector((edge_v.z, 0.0, -edge_v.x))
        if rim_n.length < 1e-6:
            rim_n = p_mid - center_xz
        rim_n.normalize()
        if i == 0:
            rim_n = Vector((-tz, 0.0, tx)).normalized()
        elif rim_n.dot(p_mid - center_xz) < 0.0:
            rim_n = -rim_n
        add_face(
            bm,
            uv_layer,
            col_layer,
            [perim_f[i], perim_b[i], perim_b[j], perim_f[j]],
            mat_idx,
            rim_n,
            col_rim,
            uv_scale=2.0,
            smooth=True,
        )

    return min_z


# ---------------------------------------------------------------------------
# Flagpole builder (buried stone curb collar + oak pole + iron bands + brass finial)
# ---------------------------------------------------------------------------


def add_flagpole(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    px: float,
) -> None:
    """Build one festival street flagpole at X = px, Y = 0.0, Z = -1.20 .. +8.20 m."""
    oct_rot = math.pi / 8.0
    inward = -1.0 if px > 0.0 else 1.0

    # 1. Buried octagonal granite curb collar footing (-1.20 .. +0.63 m)
    plinth_profile = [
        (BURIED_Z0, 0.390, MAT_STONE, ao_col(0.68, cool=0.25)),  # buried footing base (-1.20 m)
        (-0.04,     0.390, MAT_STONE, ao_col(0.76, cool=0.15)),  # ground contact collar
        (0.00,      0.390, MAT_STONE, ao_col(0.84)),             # Z = 0.00 m road datum
        (0.26,      0.378, MAT_STONE, ao_col(0.92)),             # lower granite curb block
        (0.32,      0.312, MAT_STONE, ao_col(0.98)),             # chamfered step bevel
        (0.54,      0.296, MAT_STONE, ao_col(0.92)),             # upper octagonal riser
        (0.61,      0.242, MAT_STONE, ao_col(0.99)),             # dressed water-table cap
        (0.63,      0.232, MAT_STONE, ao_col(0.90)),             # iron shoe seat
    ]
    add_lathe_profile(
        bm,
        uv_layer,
        col_layer,
        (px, 0.0),
        plinth_profile,
        sides=8,
        angle_offset=oct_rot,
        cap_bottom=True,
        cap_top=True,
        smooth=True,
        uv_scale=0.62,
    )

    # 2. Forged-iron bolted base shoe collar (0.62 .. 1.24 m)
    shoe_profile = [
        (0.62, 0.252, MAT_IRON, ao_col(0.80)),
        (0.70, 0.242, MAT_IRON, ao_col(0.88)),
        (0.76, 0.192, MAT_IRON, ao_col(0.95)),
        (1.12, 0.156, MAT_IRON, ao_col(0.92)),
        (1.17, 0.174, MAT_IRON, ao_col(0.99)),
        (1.24, 0.140, MAT_IRON, ao_col(0.88)),
    ]
    add_lathe_profile(
        bm,
        uv_layer,
        col_layer,
        (px, 0.0),
        shoe_profile,
        sides=10,
        angle_offset=0.0,
        cap_bottom=True,
        cap_top=True,
        smooth=True,
        uv_scale=1.2,
    )

    # 3. Tapered warm-oak timber shaft (1.20 .. 7.86 m) with seamless cylindrical wood UVs
    oak_profile = [
        (1.20, 0.136, MAT_OAK, ao_col(0.84, warm=0.20)),
        (3.40, 0.118, MAT_OAK, ao_col(0.93, warm=0.20)),
        (5.60, 0.101, MAT_OAK, ao_col(0.97, warm=0.20)),
        (7.86, 0.086, MAT_OAK, ao_col(0.99, warm=0.20)),
    ]
    add_lathe_profile(
        bm,
        uv_layer,
        col_layer,
        (px, 0.0),
        oak_profile,
        sides=10,
        angle_offset=0.0,
        cap_bottom=False,
        cap_top=True,
        smooth=True,
        cyl_uv=True,
        uv_scale=0.42,
    )

    # 4. Forged-iron decorative banding collars along the oak pole (4 crisp collars)
    band_zs = [2.85, 5.10, LOWER_ROPE_Z_END, UPPER_ROPE_Z_END]
    for bz in band_zs:
        t = (bz - 1.20) / (7.86 - 1.20)
        r_shaft = 0.136 + (0.086 - 0.136) * t
        band_h = 0.095 if bz < 6.8 else 0.11
        r_band = r_shaft + 0.026
        band_prof = [
            (bz - band_h,        r_shaft + 0.002, MAT_IRON, ao_col(0.82)),
            (bz - band_h * 0.65, r_band,          MAT_IRON, ao_col(0.96)),
            (bz + band_h * 0.65, r_band,          MAT_IRON, ao_col(0.98)),
            (bz + band_h,        r_shaft + 0.002, MAT_IRON, ao_col(0.84)),
        ]
        add_lathe_profile(
            bm,
            uv_layer,
            col_layer,
            (px, 0.0),
            band_prof,
            sides=10,
            angle_offset=0.0,
            cap_bottom=False,
            cap_top=False,
            smooth=True,
            uv_scale=1.5,
        )

    # 5. Inward forged-iron cable anchor arms & diagonal gussets for upper & lower ropes
    for anchor_z, anchor_y in ((UPPER_ROPE_Z_END, UPPER_ROPE_Y), (LOWER_ROPE_Z_END, LOWER_ROPE_Y)):
        p_root = Vector((px + inward * 0.08, anchor_y, anchor_z))
        p_tip = Vector((px + inward * (POLE_X - ROPE_ANCHOR_X), anchor_y, anchor_z))
        add_prism_between(
            bm,
            uv_layer,
            col_layer,
            p_root,
            p_tip,
            r0=0.032,
            r1=0.025,
            sides=6,
            mat_idx=MAT_IRON,
            color=ao_col(0.94),
            cap_start=False,
            cap_end=True,
            smooth=True,
        )
        p_brace_bot = Vector((px + inward * 0.08, anchor_y, anchor_z - 0.16))
        p_brace_top = Vector((px + inward * (POLE_X - ROPE_ANCHOR_X - 0.02), anchor_y, anchor_z - 0.01))
        add_prism_between(
            bm,
            uv_layer,
            col_layer,
            p_brace_bot,
            p_brace_top,
            r0=0.019,
            r1=0.017,
            sides=5,
            mat_idx=MAT_IRON,
            color=ao_col(0.88),
            cap_start=False,
            cap_end=False,
            smooth=True,
        )

    # 6. Top iron cap collar + bold brass ball finial (7.84 .. 8.20 m)
    finial_profile = [
        (7.84, 0.104, MAT_IRON, ao_col(0.88)),
        (7.90, 0.114, MAT_IRON, ao_col(0.98)),
        (7.95, 0.068, MAT_BRASS, ao_col(0.92, warm=0.3)),
        (7.99, 0.098, MAT_BRASS, ao_col(0.96, warm=0.3)),
        (8.05, 0.114, MAT_BRASS, ao_col(1.00, warm=0.3)),
        (8.11, 0.098, MAT_BRASS, ao_col(1.00, warm=0.3)),
        (8.16, 0.048, MAT_BRASS, ao_col(0.98, warm=0.3)),
        (POLE_TOP_Z, 0.008, MAT_BRASS, ao_col(1.00, warm=0.3)),
    ]
    add_lathe_profile(
        bm,
        uv_layer,
        col_layer,
        (px, 0.0),
        finial_profile,
        sides=10,
        angle_offset=0.0,
        cap_bottom=True,
        cap_top=True,
        smooth=True,
        uv_scale=2.0,
    )


# ---------------------------------------------------------------------------
# Build `pp_bunting_span` Pass 2 Final Mesh
# ---------------------------------------------------------------------------


def build_bunting_span(mats: list[bpy.types.Material]) -> tuple[bpy.types.Object, float]:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # 1. Left and Right Festival Flagpoles at X = +-5.60 m
    add_flagpole(bm, uv_layer, col_layer, -POLE_X)
    add_flagpole(bm, uv_layer, col_layer, +POLE_X)

    # 2. Dual Catenary Ropes + Solid 3D Wind-Fluttering Pennants
    rope_specs = [
        # (z_end, z_mid, y_off, count, color_offset, shape_offset, flutter_phase)
        (UPPER_ROPE_Z_END, UPPER_ROPE_Z_MID, UPPER_ROPE_Y, 18, 0, 0, 0.0),
        (LOWER_ROPE_Z_END, LOWER_ROPE_Z_MID, LOWER_ROPE_Y, 17, 2, 1, 1.4),
    ]

    min_pennant_z_corridor = math.inf

    for z_end, z_mid, y_off, n_flags, col_off, shape_off, flutter_phase in rope_specs:
        n_seg = 20
        pts: list[Vector] = []
        rads: list[float] = []
        for s in range(n_seg + 1):
            u = -1.0 + 2.0 * (s / n_seg)
            x = u * ROPE_ANCHOR_X
            z = catenary_z(x, ROPE_ANCHOR_X, z_end, z_mid)
            pts.append(Vector((x, y_off, z)))
            rads.append(0.019)
        add_curved_tube(
            bm,
            uv_layer,
            col_layer,
            pts,
            rads,
            sides=6,
            mat_idx=MAT_ROPE,
            color=ao_col(0.94, warm=0.18),
            cap_ends=True,
        )

        x_span = 5.00
        for idx in range(n_flags):
            t = (idx + 0.5) / n_flags
            cx = -x_span + 2.0 * x_span * t
            rz = catenary_z(cx, ROPE_ANCHOR_X, z_end, z_mid)
            slope = catenary_dz_dx(cx, ROPE_ANCHOR_X, z_end, z_mid)
            mat_idx = PENNANT_MATS[(idx + col_off) % len(PENNANT_MATS)]
            swallowtail = ((idx + shape_off) % 2 == 1)
            # Gentle coherent breeze flutter (+-4.5 cm billow + +-1.8 cm twist)
            flutter_amp = 0.045 * math.sin(idx * 0.72 + flutter_phase) + 0.015
            flutter_twist = 0.018 * math.cos(idx * 1.15 + flutter_phase)
            flag_min_z = add_fluttering_pennant(
                bm,
                uv_layer,
                col_layer,
                cx=cx,
                cy=y_off,
                rope_z=rz,
                slope_dz_dx=slope,
                width=PENNANT_WIDTH,
                height=PENNANT_HEIGHT,
                swallowtail=swallowtail,
                flutter_amp=flutter_amp,
                flutter_twist=flutter_twist,
                mat_idx=mat_idx,
            )
            if abs(cx) <= CORRIDOR_HALF_X + PENNANT_WIDTH * 0.5:
                min_pennant_z_corridor = min(min_pennant_z_corridor, flag_min_z)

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

    # Default smooth shading with 45 deg EDGE_SPLIT for crisp architectural & pennant rim edges
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(45.0)
    mod.use_edge_sharp = True
    bpy.ops.object.modifier_apply(modifier=mod.name)

    if obj.data.color_attributes:
        obj.data.color_attributes.active_color = obj.data.color_attributes[0]
        obj.data.color_attributes.render_color_index = 0

    return obj, min_pennant_z_corridor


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

    # Point external image URIs strictly to ../textures/bunting_span_*.png and clean stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "wood" in raw:
            tname = "bunting_span_wood.png"
        elif "stone" in raw:
            tname = "bunting_span_stone.png"
        else:
            tname = "bunting_span_cloth.png"
        img["uri"] = f"../textures/{tname}"
        img["name"] = tname
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    def_by_name = {name: (tex_key, tint_hex) for name, tex_key, tint_hex in MAT_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in def_by_name:
            _tk, tint_hex = def_by_name[mname]
            if tint_hex is not None:
                pbr["baseColorFactor"] = list(hex_lin_rgba(tint_hex))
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

    uris = []
    for img in doc.get("images", []):
        uri = img.get("uri", "")
        assert uri.startswith("../textures/bunting_span_"), f"bad external texture URI: {uri}"
        disk_path = os.path.normpath(os.path.join(MODELS_DIR, uri))
        assert os.path.isfile(disk_path), f"missing texture on disk: {disk_path}"
        uris.append(uri)
    assert len(set(uris)) == 3, f"expected 3 external textures, got {uris}"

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
    min_corridor_y = math.inf
    inner_left_x = -math.inf
    inner_right_x = math.inf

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
                if -CORRIDOR_HALF_X <= p[0] <= CORRIDOR_HALF_X:
                    min_corridor_y = min(min_corridor_y, p[1])
                if 0.0 <= p[1] <= 5.0:
                    if p[0] < 0.0:
                        inner_left_x = max(inner_left_x, p[0])
                    else:
                        inner_right_x = min(inner_right_x, p[0])
            cols = _read_accessor(doc, blob, attrs["COLOR_0"])
            for c in cols:
                min_c0 = min(min_c0, c[0], c[1], c[2])

    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    assert abs(mn[1] - BURIED_Z0) < 1e-3, f"expected buried depth {BURIED_Z0:.3f} m, got {mn[1]:.4f}"
    assert abs(mx[1] - POLE_TOP_Z) < 0.05, f"expected height ~{POLE_TOP_Z:.2f} m, got {mx[1]:.4f}"
    assert min_corridor_y >= CLEARANCE_MIN_Z, (
        f"road corridor clearance violated: min Z = {min_corridor_y:.4f} m < {CLEARANCE_MIN_Z:.2f} m"
    )
    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "tris": total_tris,
        "min_color0_lin": min_c0,
        "materials": len(doc.get("materials", [])),
        "textures": sorted(set(uris)),
        "min_corridor_z": min_corridor_y,
        "clear_curb_span": inner_right_x - inner_left_x,
        "pole_center_span": POLE_X * 2.0,
    }


# ---------------------------------------------------------------------------
# 3-panel final preview sheet (front + 3/4 hero + close-up of pennants & finial)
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


def _stitch_panels(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    gap = 4
    out_w = w * len(imgs) + gap * (len(imgs) - 1)
    canvas = np.ones((h, out_w, 4), dtype=np.float32)
    canvas[:, :, :3] = 0.85
    for idx, im in enumerate(imgs):
        arr = np.array(im.pixels[:], dtype=np.float32).reshape((h, w, 4))
        x0 = idx * (w + gap)
        canvas[:, x0 : x0 + w, :] = arr

    out_img = bpy.data.images.new("FinalComposite", width=out_w, height=h, alpha=True)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.filepath_raw = out_path
    out_img.file_format = "PNG"
    out_img.save()

    for im in imgs:
        bpy.data.images.remove(im)
    bpy.data.images.remove(out_img)
    for p in paths:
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
    dup.name = "PreviewBuntingSpan"
    dup.location = (0.0, 0.0, 0.0)
    dup.rotation_euler = (0.0, 0.0, 0.0)
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)

    # 7.2 m cobbled road ribbon reference strip at Z = 0.00 m
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    road = bpy.context.active_object
    road.scale = (7.2, 24.0, 1.0)
    road.data.materials.append(_make_simple_mat("RoadRef", (0.38, 0.40, 0.43, 1.0), alpha=0.88))

    # Translucent outer sidewalk/verge datum at Z = 0.00 m so buried footings (-1.20 m) show
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, -0.005))
    verge = bpy.context.active_object
    verge.scale = (16.5, 24.0, 1.0)
    verge.data.materials.append(_make_simple_mat("VergeDatum", (0.34, 0.44, 0.32, 1.0), alpha=0.35))

    bpy.context.view_layer.update()

    scene = bpy.context.scene
    scene.render.resolution_x = 680
    scene.render.resolution_y = 620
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
        bg.inputs[0].default_value = (0.48, 0.64, 0.78, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.6
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(42), 0.0, math.radians(-28))

    bpy.ops.object.light_add(type="AREA", location=(6.5, -14.0, 7.5))
    fill = bpy.context.active_object
    fill.data.energy = 600.0
    fill.data.size = 10.0
    fill.data.color = (0.86, 0.93, 1.0)
    fill.rotation_euler = (math.radians(65), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.clip_start = 0.1
    cam.data.clip_end = 100.0
    scene.camera = cam

    # Panel 1: Roadway rider's-eye front view
    cam.data.lens = 28.0
    _aim_camera(cam, Vector((0.0, -14.8, 1.75)), Vector((0.0, 0.0, 4.35)))
    _render_panel(scene, p1)

    # Panel 2: 3/4 hero view showing full span, buried granite footings & dual catenaries
    cam.data.lens = 32.0
    _aim_camera(cam, Vector((11.5, -15.2, 5.4)), Vector((0.0, 0.0, 3.65)))
    _render_panel(scene, p2)

    # Panel 3: Close-up of fluttering woven pennants, oak/iron pole bands & brass ball finial
    cam.data.lens = 45.0
    _aim_camera(cam, Vector((2.6, -4.4, 7.25)), Vector((4.15, 0.0, 7.15)))
    _render_panel(scene, p3)

    _stitch_panels([p1, p2, p3], out_path)
    print(f"rendered {out_path}")

    for o in (dup, road, verge):
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_paths = generate_textures()
    mats = make_materials(tex_paths)
    obj, min_pennant_z = build_bunting_span(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_bunting_span Pass 2 Final Summary ===")
    print(f"glTF:             {gltf_path}")
    print(f"Preview:          {preview_path}")
    print(f"Textures:         {', '.join(stats['textures'])}")
    print(f"AABB min:         X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m (glTF Y-up)")
    print(f"AABB max:         X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m (glTF Y-up)")
    print(f"Size:             W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Pole spacing:     {stats['pole_center_span']:.2f} m center-to-center (clear curb span={stats['clear_curb_span']:.2f} m)")
    print(f"Buried footing:   glTF Y = {mn[1]:.3f} m (target {BURIED_Z0:.3f} m)")
    print(f"Min pennant Z:    {stats['min_corridor_z']:.3f} m across X in [-4.50, +4.50] m (builder={min_pennant_z:.3f} m, required >= {CLEARANCE_MIN_Z:.2f} m)")
    print(f"Triangles:        {stats['tris']}")
    print(f"Materials:        {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"Min COLOR_0 lin:  {stats['min_color0_lin']:.4f} (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
