# SPDX-License-Identifier: CC0-1.0
"""Targeted visual rework for `pp_willow_2` —
Multi-Stem Twin-Trunk Riverbank Weeping Willow (broad spreading double-dome
umbrella silhouette matching our clean matte travel-poster broadleaf standard).

Outputs:
- godot/assets/penguin-pass/models/pp_willow_2.gltf (+ pp_willow_2.bin)
- godot/assets/penguin-pass/textures/willow_2_bark.png (512x512 seamless)
- godot/assets/penguin-pass/textures/willow_2_foliage.png (512x512 seamless)
- tools/models/previews/pp_willow_2.png (3-panel preview: front 3/4,
  side 3/4, and 28-degree riverbank slope-grounding test)

Coordinate contract (Blender Z-up, 1 unit = 1 m):
- Above-ground height: ~8.5-9.2 m above Z = 0.0 (target ~8.9 m)
- Spreading double-dome cascading crown: ~8.0-9.0 m across
- Buried root buttresses: compact muscular twin-stemmed root crown with
  flared riverbank buttress roots extending cleanly down to Z = -2.20 m
  (closed bottom cap)
- 100% solid opaque matte 3D geometry (ZERO alpha-cutout cards, ~2,600-3,800 tris):
  - Soft, overlapping sculpted cascading willow leaf cushions & gently rounded
    scalloped drooping bough veils (NO sharp needle-point icicles, NO boxy blocks)
  - Calm matte painterly willow-leaf texture & subtle vertical weathered willow
    bark grain (ZERO zebra/fingerprint stripes, ZERO diamond/plaid bark)
  - External 512x512 seamless textures (../textures/willow_2_*.png), OPAQUE,
    doubleSided = false, metallicFactor = 0.0, roughnessFactor = 0.96,
    specularFactor = 0.0, safe linear COLOR_0 >= 0.27, no COLOR_1.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_willow_2.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys
import zlib

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_willow_2"
BARK_TEX_NAME = "willow_2_bark.png"
FOLIAGE_TEX_NAME = "willow_2_foliage.png"
TEX_SIZE = 512

# ---------------------------------------------------------------------------
# Key structural constants (Blender Z-up, metres)
# ---------------------------------------------------------------------------
ROOT_Z = -2.20          # Deep buried riverbank root buttress bottom cap
FORK_Z = 0.72           # Twin-trunk crotch above muscular root crown

# ---------------------------------------------------------------------------
# Deterministic noise & colour helpers
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(x: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + seed * 311.7) * 43758.5453123)


def hash2(x: float, y: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    return (lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t))


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def safe_srgb_col(r: float, g: float, b: float) -> tuple[float, float, float, float]:
    """Clamp sRGB vertex colour >= 0.58 so exported linear COLOR_0 stays >= 0.29."""
    return (
        clamp(r, 0.58, 1.0),
        clamp(g, 0.58, 1.0),
        clamp(b, 0.58, 1.0),
        1.0,
    )


def _make_grid(px: int, py: int, seed: float) -> list[list[float]]:
    return [[hash2(x, y, seed) for x in range(px)] for y in range(py)]


def _sample_grid(grid: list[list[float]], px: int, py: int, u: float, v: float) -> float:
    gx = (u * px) % px
    gy = (v * py) % py
    x0 = int(gx)
    y0 = int(gy)
    x1 = (x0 + 1) % px
    y1 = (y0 + 1) % py
    fx = gx - x0
    fy = gy - y0
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    row0 = grid[y0]
    row1 = grid[y1]
    a = row0[x0]
    b = row0[x1]
    c = row1[x0]
    d = row1[x1]
    return (a + (b - a) * ux) * (1.0 - uy) + (c + (d - c) * ux) * uy


def _write_png_rgb(path: str, width: int, height: int, rgb_bytes: bytearray) -> None:
    """Write a fast, deterministic 8-bit sRGB PNG without external libraries."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    stride = width * 3
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # Filter type 0 (None)
        row_start = y * stride
        raw.extend(rgb_bytes[row_start : row_start + stride])

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag)
        crc = zlib.crc32(data, crc) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(_chunk(b"IHDR", ihdr))
        f.write(_chunk(b"IDAT", idat))
        f.write(_chunk(b"IEND", b""))


def _clamp_luma_rgb(r: float, g: float, b: float) -> tuple[int, int, int]:
    """Keep sRGB luminance safely inside 0.18..0.88 per art-direction.md."""
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    if luma < 0.20 and luma > 1e-6:
        s = 0.20 / luma
        r, g, b = r * s, g * s, b * s
    elif luma > 0.85:
        s = 0.85 / luma
        r, g, b = r * s, g * s, b * s
    return (
        int(clamp(r, 0.0, 1.0) * 255.0 + 0.5),
        int(clamp(g, 0.0, 1.0) * 255.0 + 0.5),
        int(clamp(b, 0.0, 1.0) * 255.0 + 0.5),
    )


# ---------------------------------------------------------------------------
# 512x512 Seamless Procedural Textures (calm matte travel-poster palette)
# ---------------------------------------------------------------------------


def generate_bark_texture(path: str) -> None:
    """Clean, subtle vertical weathered willow bark grain (512x512 seamless).

    Matches the calm matte bark style of pp_broadleaf_new.png: soft vertical
    grain bands in warm weathered grey-brown willow bark with zero diamond,
    plaid, or cross-hatch artifacts.
    """
    n = TEX_SIZE
    g_strip1 = _make_grid(10, 2, 29.0)
    g_strip2 = _make_grid(20, 4, 48.3)
    g_macro1 = _make_grid(4, 2, 71.0)
    g_macro2 = _make_grid(8, 4, 90.3)

    groove_col = (0.31, 0.25, 0.20)   # calm warm weathered umber
    mid_bark = (0.41, 0.34, 0.27)     # warm riverbank willow bark
    warm_ridge = (0.51, 0.43, 0.35)   # soft sunlit weathered ridge

    buf = bytearray(n * n * 3)
    inv_n = 1.0 / n
    idx = 0

    for y in range(n):
        v = y * inv_n
        for x in range(n):
            u = x * inv_n
            strip = (
                0.67 * _sample_grid(g_strip1, 10, 2, u, v)
                + 0.33 * _sample_grid(g_strip2, 20, 4, u, v)
            )
            macro = (
                0.67 * _sample_grid(g_macro1, 4, 2, u, v)
                + 0.33 * _sample_grid(g_macro2, 8, 4, u, v)
            )
            h = clamp(strip * 0.62 + macro * 0.38, 0.0, 1.0)
            if h < 0.5:
                r, g, b = lerp3(groove_col, mid_bark, h / 0.5)
            else:
                r, g, b = lerp3(mid_bark, warm_ridge, (h - 0.5) / 0.5)

            ri, gi, bi = _clamp_luma_rgb(r, g, b)
            buf[idx] = ri
            buf[idx + 1] = gi
            buf[idx + 2] = bi
            idx += 3

    _write_png_rgb(path, n, n, buf)


def generate_foliage_texture(path: str) -> None:
    """Calm, subtle, low-contrast matte painterly willow-leaf texture (512x512 seamless).

    Matches the quiet travel-poster gouache elegance of pp_broadleaf_new.png:
    soft low-frequency painterly leaf dabs with ZERO zebra/fingerprint stripes,
    so smooth shading and continuous COLOR_0 light/shadow gradients carry the
    sculptural weeping canopy form cleanly.
    """
    n = TEX_SIZE
    g_macro1 = _make_grid(4, 4, 307.0)
    g_macro2 = _make_grid(8, 8, 326.3)
    g_dab1 = _make_grid(10, 8, 349.0)
    g_dab2 = _make_grid(20, 16, 368.3)

    # Fresh riverside willow-sage palette (calm, low-contrast, matte)
    deep_river = (0.31, 0.49, 0.30)   # calm cool river-green shadow
    mid_willow = (0.42, 0.60, 0.32)   # soft willow-sage mid-tone
    sunlit_sage = (0.53, 0.69, 0.36)  # warm sunlit willow-sage highlight

    buf = bytearray(n * n * 3)
    inv_n = 1.0 / n
    idx = 0

    for y in range(n):
        v = y * inv_n
        # Very gentle vertical lift (seamless wrap via soft cosine so V=0 and V=1 match)
        soft_v = 0.5 - 0.5 * math.cos(v * math.tau)
        for x in range(n):
            u = x * inv_n
            macro = (
                0.67 * _sample_grid(g_macro1, 4, 4, u, v)
                + 0.33 * _sample_grid(g_macro2, 8, 8, u, v)
            )
            dab = (
                0.67 * _sample_grid(g_dab1, 10, 8, u, v)
                + 0.33 * _sample_grid(g_dab2, 20, 16, u, v)
            )
            tone = clamp(
                0.46
                + (macro - 0.5) * 0.28
                + (dab - 0.5) * 0.16
                + (soft_v - 0.5) * 0.10,
                0.0,
                1.0,
            )
            if tone < 0.48:
                r, g, b = lerp3(deep_river, mid_willow, tone / 0.48)
            else:
                r, g, b = lerp3(mid_willow, sunlit_sage, (tone - 0.48) / 0.52)

            ri, gi, bi = _clamp_luma_rgb(r, g, b)
            buf[idx] = ri
            buf[idx + 1] = gi
            buf[idx + 2] = bi
            idx += 3

    _write_png_rgb(path, n, n, buf)


# ---------------------------------------------------------------------------
# Textured Matte Materials (roughness=0.96, metallic=0.0, specularFactor=0.0)
# ---------------------------------------------------------------------------

# (mat_name, tex_name, linear_tint_rgb)
MATERIAL_SPECS = [
    ("Willow_Bark",         BARK_TEX_NAME,    (1.00, 1.00, 1.00)),
    ("Willow_Foliage",      FOLIAGE_TEX_NAME, (1.00, 1.00, 1.00)),
    ("Willow_Foliage_Deep", FOLIAGE_TEX_NAME, (0.76, 0.86, 0.82)),  # Calm cooler river-green inner layer
]

MAT_IDX = {name: i for i, (name, _, _) in enumerate(MATERIAL_SPECS)}


def make_textured_material(
    name: str,
    tex_path: str,
    tint_linear: tuple[float, float, float],
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")

    img = bpy.data.images.load(tex_path, check_existing=True)
    img.colorspace_settings.name = "sRGB"

    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = img

    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Col"

    mix1 = nodes.new(type="ShaderNodeMix")
    mix1.data_type = "RGBA"
    mix1.blend_type = "MULTIPLY"
    mix1.inputs["Factor"].default_value = 1.0
    links.new(tex.outputs["Color"], mix1.inputs["A"])
    links.new(vc.outputs["Color"], mix1.inputs["B"])

    if tint_linear != (1.0, 1.0, 1.0):
        tint_node = nodes.new(type="ShaderNodeRGB")
        tint_node.outputs[0].default_value = (*tint_linear, 1.0)
        mix2 = nodes.new(type="ShaderNodeMix")
        mix2.data_type = "RGBA"
        mix2.blend_type = "MULTIPLY"
        mix2.inputs["Factor"].default_value = 1.0
        links.new(mix1.outputs["Result"], mix2.inputs["A"])
        links.new(tint_node.outputs[0], mix2.inputs["B"])
        links.new(mix2.outputs["Result"], bsdf.inputs["Base Color"])
    else:
        links.new(mix1.outputs["Result"], bsdf.inputs["Base Color"])

    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# BMesh geometry helpers
# ---------------------------------------------------------------------------


def _ensure_layers(bm: bmesh.types.BMesh):
    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.get("Col")
    if col_layer is None:
        col_layer = bm.loops.layers.color.new("Col")
    return uv_layer, col_layer


def _add_face_outward(
    bm: bmesh.types.BMesh,
    verts: tuple[bmesh.types.BMVert, ...],
    expected_normal: Vector,
    mat_idx: int,
    uv_layer,
    col_layer,
    uvs: tuple[tuple[float, float], ...],
    cols: tuple[tuple[float, float, float, float], ...],
    smooth: bool = True,
) -> bmesh.types.BMFace | None:
    try:
        f = bm.faces.new(verts)
    except ValueError:
        return None
    f.normal_update()
    if expected_normal.length_squared > 1e-8 and f.normal.dot(expected_normal) < 0.0:
        f.normal_flip()
        f.normal_update()
    f.material_index = mat_idx
    f.smooth = smooth

    v_map = {v: (uv, col) for v, uv, col in zip(verts, uvs, cols)}
    for loop in f.loops:
        uv, col = v_map[loop.vert]
        loop[uv_layer].uv = uv
        loop[col_layer] = col
    return f


def _bark_color(z: float, frac: float) -> tuple[float, float, float, float]:
    """Smooth continuous bark AO: shaded buried collar -> warm sunlit upper boughs."""
    if z < 0.0:
        t = clamp((z - ROOT_Z) / (-ROOT_Z), 0.0, 1.0)
        v = lerp(0.64, 0.76, t)
        return safe_srgb_col(v * 0.98, v * 0.99, v * 0.95)
    t = clamp(z / 5.8, 0.0, 1.0)
    v = lerp(0.76, 0.96, 0.68 * t + 0.32 * frac)
    return safe_srgb_col(v * 1.02, v * 0.99, v * 0.95)


def add_tube_chain(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    points: list[Vector],
    radii: list[float],
    sides: int,
    mat_idx: int,
    seed: float,
    flute_lobes: int = 0,
    flute_amp: float = 0.0,
    lobe_angles: list[float] | None = None,
    flatten_bottom_z: float | None = None,
    cap_bottom: bool = True,
    cap_top: bool = True,
    uv_v_offset: float = 0.0,
) -> None:
    """Smooth sculptural tapered bark tube with optional root-aligned fluting."""
    n_pts = len(points)
    assert n_pts >= 2 and len(radii) == n_pts

    rings: list[list[bmesh.types.BMVert]] = []
    phase = hash1(seed, 1.7) * math.tau

    prev_u: Vector | None = None
    for i, (p, r) in enumerate(zip(points, radii)):
        if i == 0:
            t = (points[1] - points[0]).normalized()
        elif i == n_pts - 1:
            t = (points[-1] - points[-2]).normalized()
        else:
            t = (points[i + 1] - points[i - 1]).normalized()

        if prev_u is None:
            ref = Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.9 else Vector((1.0, 0.0, 0.0))
            u = t.cross(ref).normalized()
        else:
            u = prev_u - t * prev_u.dot(t)
            if u.length_squared < 1e-6:
                ref = Vector((1.0, 0.0, 0.0)) if abs(t.x) < 0.9 else Vector((0.0, 1.0, 0.0))
                u = t.cross(ref)
            u.normalize()
        v = t.cross(u).normalized()
        prev_u = u

        frac = i / max(1, n_pts - 1)
        ring: list[bmesh.types.BMVert] = []
        for s in range(sides):
            ang = (s / sides) * math.tau
            flute = 1.0
            if lobe_angles is not None and flute_amp > 0.0:
                fade = clamp(1.0 - frac * 1.12, 0.0, 1.0)
                world_dir = u * math.cos(ang) + v * math.sin(ang)
                w_ang = math.atan2(world_dir.y, world_dir.x)
                bump = 0.0
                for la in lobe_angles:
                    d = math.atan2(math.sin(w_ang - la), math.cos(w_ang - la))
                    bump = max(bump, math.exp(-(d * d) / 0.28))
                flute += flute_amp * fade * (bump - 0.22)
            elif flute_lobes > 0 and flute_amp > 0.0:
                fade = clamp(1.0 - frac * 1.15, 0.0, 1.0)
                flute += flute_amp * fade * math.cos(ang * flute_lobes + phase)
            wob = 1.0 + 0.03 * math.sin(ang * 2.0 + i * 1.1 + phase)
            rr = r * flute * wob
            co = p + (u * math.cos(ang) + v * math.sin(ang)) * rr
            if i == 0 and flatten_bottom_z is not None:
                co.z = flatten_bottom_z
            ring.append(bm.verts.new(co))
        rings.append(ring)

    dist_acc = 0.0
    for i in range(n_pts - 1):
        seg_len = (points[i + 1] - points[i]).length
        v0 = uv_v_offset + dist_acc * 0.36
        dist_acc += seg_len
        v1 = uv_v_offset + dist_acc * 0.36

        f0 = i / max(1, n_pts - 1)
        f1 = (i + 1) / max(1, n_pts - 1)
        c0 = _bark_color(points[i].z, f0)
        c1 = _bark_color(points[i + 1].z, f1)
        mid = (points[i] + points[i + 1]) * 0.5

        for s in range(sides):
            sn = (s + 1) % sides
            va, vb, vc, vd = rings[i][s], rings[i][sn], rings[i + 1][sn], rings[i + 1][s]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid,
                mat_idx,
                uv_layer,
                col_layer,
                ((s / sides, v0), ((s + 1) / sides, v0), ((s + 1) / sides, v1), (s / sides, v1)),
                (c0, c0, c1, c1),
                smooth=True,
            )

    if cap_bottom:
        start_dir = (points[1] - points[0]).normalized()
        bot_n = Vector((0.0, 0.0, -1.0)) if flatten_bottom_z is not None else -start_dir
        cz = flatten_bottom_z if flatten_bottom_z is not None else points[0].z
        bc = Vector((points[0].x, points[0].y, cz))
        if flatten_bottom_z is None:
            bc -= start_dir * (radii[0] * 0.2)
        cap_b = bm.verts.new(bc)
        c_bot = _bark_color(cz, 0.0)
        for s in range(sides):
            sn = (s + 1) % sides
            _add_face_outward(
                bm,
                (rings[0][sn], rings[0][s], cap_b),
                bot_n,
                mat_idx,
                uv_layer,
                col_layer,
                ((s / sides, uv_v_offset), ((s + 1) / sides, uv_v_offset), (0.5, uv_v_offset)),
                (c_bot, c_bot, c_bot),
                smooth=False,
            )

    if cap_top:
        end_dir = (points[-1] - points[-2]).normalized()
        cap_t = bm.verts.new(points[-1] + end_dir * (radii[-1] * 0.35))
        c_top = _bark_color(points[-1].z, 1.0)
        v_top = uv_v_offset + dist_acc * 0.36
        for s in range(sides):
            sn = (s + 1) % sides
            _add_face_outward(
                bm,
                (rings[-1][s], rings[-1][sn], cap_t),
                end_dir,
                mat_idx,
                uv_layer,
                col_layer,
                ((s / sides, v_top), ((s + 1) / sides, v_top), (0.5, v_top + 0.1)),
                (c_top, c_top, c_top),
                smooth=True,
            )


def _foliage_color(
    pos: Vector,
    normal: Vector,
    dome_center: Vector,
    dome_radius: float,
    z_lo: float,
    z_hi: float,
    tone_bias: float = 0.0,
) -> tuple[float, float, float, float]:
    """Soft velvety continuous vertex colour field for stylized willow foliage.

    Warm sunlit willow-sage upper crowns & outer shoulders transitioning gently
    into calm cooler river-green undersides while keeping linear COLOR_0 >= 0.29.
    """
    nz = clamp(normal.z * 0.5 + 0.5, 0.0, 1.0)
    hz = clamp((pos.z - z_lo) / max(0.5, z_hi - z_lo), 0.0, 1.0)
    radial = Vector((pos.x - dome_center.x, pos.y - dome_center.y, 0.0)).length
    outward = clamp(radial / max(0.5, dome_radius), 0.0, 1.0)
    sun_dot = clamp(normal.dot(Vector((-0.38, -0.34, 0.86)).normalized()) * 0.5 + 0.5, 0.0, 1.0)

    # Rich travel-poster tonal separation between sunlit top planes and cool shaded undersides
    lit = clamp(0.32 * hz + 0.36 * sun_dot + 0.24 * nz + 0.08 * outward + tone_bias, 0.0, 1.0)
    lit = smoothstep(0.06, 0.94, lit)
    r = lerp(0.58, 1.00, lit)
    g = lerp(0.69, 1.00, lit)
    b = lerp(0.68, 0.84, lit)
    return safe_srgb_col(r, g, b)


def add_willow_cushion(
    bm_out: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radii: tuple[float, float, float],
    dome_center: Vector,
    dome_radius: float,
    mat_idx: int,
    seed: float,
    tone_bias: float = 0.0,
    tilt_dir: Vector | None = None,
    tilt_rad: float = 0.0,
    droop_skirt: float = 0.16,
) -> None:
    """Sculpted smooth-shaded billowing willow leaf cushion (subdivisions=2, 80 tris).

    Soft oblate foliage pillow with gentle organic lobes, arched sunlit crown,
    softly drooping outer rim, and optional outward shoulder tilt so upper
    cushions transition seamlessly into the cascading weeping bough veils.
    """
    rx, ry, rz = radii
    bm_tmp = bmesh.new()
    bmesh.ops.create_icosphere(bm_tmp, subdivisions=2, radius=1.0)

    p1 = hash1(seed, 1.1) * math.tau
    p2 = hash1(seed, 2.3) * math.tau
    p3 = hash1(seed, 3.7) * math.tau

    rot_mat = Matrix.Identity(3)
    if tilt_dir is not None and abs(tilt_rad) > 1e-4:
        d_xy = Vector((tilt_dir.x, tilt_dir.y, 0.0))
        if d_xy.length_squared > 1e-6:
            d_xy.normalize()
            axis = Vector((-d_xy.y, d_xy.x, 0.0))
            rot_mat = Matrix.Rotation(tilt_rad, 3, axis)

    for v in bm_tmp.verts:
        x, y, z = v.co.x, v.co.y, v.co.z
        ang = math.atan2(y, x)
        lobe = (
            1.0
            + 0.10 * math.sin(ang * 2.0 + p1)
            + 0.08 * math.cos(ang * 3.0 + p2)
            + 0.04 * math.sin(ang * 5.0 + p3)
        )
        # Soft pillowy dome top, gently broadened shoulder, softly tucked underside
        shoulder = 1.0 + 0.10 * math.exp(-((z + 0.18) / 0.48) ** 2)
        z_shaped = z * (0.76 if z < 0.0 else 1.02)
        droop = -droop_skirt * (1.0 - z * z)
        local = Vector((
            x * rx * lobe * shoulder,
            y * ry * lobe * shoulder,
            (z_shaped + droop) * rz,
        ))
        v.co = center + (rot_mat @ local)

    bm_tmp.normal_update()
    v_map = {v: bm_out.verts.new(v.co) for v in bm_tmp.verts}

    for f in bm_tmp.faces:
        fverts = tuple(v_map[v] for v in f.verts)
        uvs = []
        cols = []
        for v in f.verts:
            rel = v.co - center
            u = 0.5 + (rel.x * 0.24 + rel.y * 0.12) / max(0.5, rx)
            vv = 0.5 + (rel.y * 0.18 + rel.z * 0.28) / max(0.5, rz)
            uvs.append((u, vv))
            cols.append(
                _foliage_color(
                    v.co,
                    v.normal,
                    dome_center,
                    dome_radius,
                    z_lo=2.0,
                    z_hi=9.0,
                    tone_bias=tone_bias,
                )
            )
        _add_face_outward(
            bm_out,
            fverts,
            f.normal,
            mat_idx,
            uv_layer,
            col_layer,
            tuple(uvs),
            tuple(cols),
            smooth=True,
        )

    bm_tmp.free()


def add_willow_bough_veil(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    anchor: Vector,
    out_dir: Vector,
    length_m: float,
    width_tan: float,
    thick_rad: float,
    sway_out: float,
    dome_center: Vector,
    dome_radius: float,
    mat_idx: int,
    seed: float,
    tone_bias: float = 0.0,
) -> None:
    """Graceful, softly scalloped drooping willow bough veil (solid opaque 3D, 60 tris).

    6-sided gently curved lenticular foliage curtain that arches off the canopy
    shoulder like a cascading willow bough and tapers smoothly into a soft,
    gently rounded scalloped leaf-cluster hem (NO fat sausage tubes, NO sharp
    needle-point icicles!).
    """
    rad_dir = Vector((out_dir.x, out_dir.y, 0.0))
    if rad_dir.length_squared < 1e-6:
        rad_dir = Vector((1.0, 0.0, 0.0))
    rad_dir.normalize()
    tan_dir = Vector((-rad_dir.y, rad_dir.x, 0.0))

    phase = hash1(seed, 2.9) * math.tau
    u_off = hash1(seed, 5.1)
    v_off = hash1(seed, 6.7)
    drift_tan = lerp(-0.14, 0.14, hash1(seed, 4.3))
    scallop_amp = lerp(0.06, 0.13, hash1(seed, 7.1))
    tip_flare = lerp(-0.04, 0.10, hash1(seed, 8.3))

    sides = 6
    # 5 vertical stations: tucked shoulder -> lush arched upper bough -> soft cascading veil
    # -> graceful taper -> softly rounded scalloped willow hem
    t_vals =  [0.00, 0.24, 0.56, 0.84, 1.00]
    w_scale = [0.92, 1.04, 0.86, 0.56, 0.22]
    r_scale = [0.90, 1.00, 0.82, 0.52, 0.22]

    centers: list[Vector] = []
    rings: list[list[bmesh.types.BMVert]] = []

    for ri, t in enumerate(t_vals):
        # Graceful waterfall curve: sweeps outward over the shoulder then drapes softly plumb
        arch = sway_out * (1.0 - (1.0 - t) ** 2.1) + tip_flare * (t * t)
        gentle_sway = drift_tan * math.sin(t * math.pi * 1.05 + phase * 0.4)
        c = (
            anchor
            + rad_dir * arch
            + tan_dir * gentle_sway
            + Vector((0.0, 0.0, -length_m * t))
        )
        centers.append(c)

        ring: list[bmesh.types.BMVert] = []
        for s in range(sides):
            ang = (s / sides) * math.tau
            ca, sa = math.cos(ang), math.sin(ang)
            # Subtle convex bow so the veil wraps organically around the dome curvature
            bow = -0.18 * (sa * sa) * width_tan * w_scale[ri]
            lobe = 1.0 + 0.07 * math.sin(ang * 2.0 + phase)
            hem_w = smoothstep(0.45, 1.0, t)
            z_scallop = -scallop_amp * hem_w * (0.5 + 0.5 * math.cos(ang * 2.0 + phase))
            off = (
                rad_dir * (ca * thick_rad * r_scale[ri] * lobe + bow)
                + tan_dir * (sa * width_tan * w_scale[ri] * lobe)
                + Vector((0.0, 0.0, z_scallop))
            )
            ring.append(bm.verts.new(c + off))
        rings.append(ring)

    # Smooth continuous vertex colours across the veil
    ring_cols: list[list[tuple[float, float, float, float]]] = []
    for ri, (c, ring) in enumerate(zip(centers, rings)):
        t = t_vals[ri]
        cols_r = []
        for v in ring:
            n_approx = v.co - c
            if n_approx.length_squared < 1e-6:
                n_approx = rad_dir
            else:
                n_approx.normalize()
            n_approx = (n_approx + Vector((0.0, 0.0, lerp(0.55, -0.32, t)))).normalized()
            cols_r.append(
                _foliage_color(
                    v.co,
                    n_approx,
                    dome_center,
                    dome_radius,
                    z_lo=2.0,
                    z_hi=9.0,
                    tone_bias=tone_bias,
                )
            )
        ring_cols.append(cols_r)

    # Side quads with calm low-frequency painterly UVs
    uv_v_scale = clamp(length_m / 3.8, 0.45, 0.95)
    for ri in range(len(t_vals) - 1):
        v0 = v_off + t_vals[ri] * uv_v_scale
        v1 = v_off + t_vals[ri + 1] * uv_v_scale
        mid = (centers[ri] + centers[ri + 1]) * 0.5
        for s in range(sides):
            sn = (s + 1) % sides
            va, vb, vc, vd = rings[ri][s], rings[ri][sn], rings[ri + 1][sn], rings[ri + 1][s]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            u0 = u_off + (s / sides) * 0.55
            u1 = u_off + ((s + 1) / sides) * 0.55
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid,
                mat_idx,
                uv_layer,
                col_layer,
                ((u0, v0), (u1, v0), (u1, v1), (u0, v1)),
                (ring_cols[ri][s], ring_cols[ri][sn], ring_cols[ri + 1][sn], ring_cols[ri + 1][s]),
                smooth=True,
            )

    # Closed rounded top cap tucked cleanly into upper cushions
    top_v = bm.verts.new(centers[0] + Vector((0.0, 0.0, thick_rad * 0.55)))
    c_top = _foliage_color(
        top_v.co,
        Vector((0.0, 0.0, 1.0)),
        dome_center,
        dome_radius,
        z_lo=2.0,
        z_hi=9.0,
        tone_bias=tone_bias,
    )
    for s in range(sides):
        sn = (s + 1) % sides
        u0 = u_off + (s / sides) * 0.55
        u1 = u_off + ((s + 1) / sides) * 0.55
        _add_face_outward(
            bm,
            (rings[0][s], rings[0][sn], top_v),
            Vector((0.0, 0.0, 1.0)),
            mat_idx,
            uv_layer,
            col_layer,
            ((u0, v_off), (u1, v_off), (u_off + 0.27, v_off)),
            (ring_cols[0][s], ring_cols[0][sn], c_top),
            smooth=True,
        )

    # Closed softly rounded cushion hem bottom (soft rounded tip, never a sharp needle!)
    bot_v = bm.verts.new(centers[-1] + Vector((0.0, 0.0, -0.09)))
    c_bot = _foliage_color(
        bot_v.co,
        Vector((0.0, 0.0, -1.0)),
        dome_center,
        dome_radius,
        z_lo=2.0,
        z_hi=9.0,
        tone_bias=tone_bias,
    )
    for s in range(sides):
        sn = (s + 1) % sides
        u0 = u_off + (s / sides) * 0.55
        u1 = u_off + ((s + 1) / sides) * 0.55
        _add_face_outward(
            bm,
            (rings[-1][sn], rings[-1][s], bot_v),
            Vector((0.0, 0.0, -1.0)),
            mat_idx,
            uv_layer,
            col_layer,
            ((u0, v_off + uv_v_scale), (u1, v_off + uv_v_scale), (u_off + 0.27, v_off + uv_v_scale)),
            (ring_cols[-1][sn], ring_cols[-1][s], c_bot),
            smooth=True,
        )


# ---------------------------------------------------------------------------
# Build pp_willow_2
# ---------------------------------------------------------------------------


def build_willow_2(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer, col_layer = _ensure_layers(bm)
    bark_mat = MAT_IDX["Willow_Bark"]
    fol_sun = MAT_IDX["Willow_Foliage"]
    fol_deep = MAT_IDX["Willow_Foliage_Deep"]

    # ------------------------------------------------------------------
    # 1. Clean Sculptural Root Crown & Tightly Flared Riverbank Buttresses
    #    (matching pp_broadleaf_new.png's compact muscular base, down to Z = -2.20 m)
    # ------------------------------------------------------------------
    root_specs = [
        # (ang_deg, reach_m, shoulder_z, rad_collar, curve_deg)
        (-166.0, 1.06, 0.92, 0.34,   8.0),  # Counterweight under Trunk A
        (-108.0, 0.92, 0.78, 0.29,  -6.0),  # Front-left riverbank anchor
        ( -40.0, 0.88, 0.72, 0.28,   9.0),  # Front-right gripping root
        (  14.0, 1.08, 0.88, 0.33,  -8.0),  # Riverward brace under Trunk B
        (  76.0, 0.86, 0.74, 0.27,   6.0),  # Back-right bank root
        ( 138.0, 0.96, 0.84, 0.30,  -7.0),  # Back-left gripping root
    ]
    lobe_angles = [math.radians(a) for a, _, _, _, _ in root_specs]

    # Compact fluted root crown merging seamlessly into the buttresses & twin trunks
    crown_pts = [
        Vector(( 0.01, -0.01, ROOT_Z)),
        Vector(( 0.02, -0.01, -1.30)),
        Vector(( 0.02,  0.00, -0.45)),
        Vector(( 0.01,  0.00,  0.04)),
        Vector(( 0.00,  0.00,  0.42)),
        Vector(( 0.00,  0.00,  FORK_Z + 0.14)),
    ]
    crown_rads = [0.68, 0.74, 0.78, 0.72, 0.58, 0.48]
    add_tube_chain(
        bm,
        uv_layer,
        col_layer,
        points=crown_pts,
        radii=crown_rads,
        sides=10,
        mat_idx=bark_mat,
        seed=11.0,
        flute_amp=0.18,
        lobe_angles=lobe_angles,
        flatten_bottom_z=ROOT_Z,
        cap_bottom=True,
        cap_top=True,
    )

    for ri, (ang_d, reach, top_z, rc, curve_d) in enumerate(root_specs):
        ang = math.radians(ang_d)
        ang_mid = math.radians(ang_d + curve_d * 0.5)
        ang_bot = math.radians(ang_d + curve_d)
        d0 = Vector((math.cos(ang), math.sin(ang), 0.0))
        dm = Vector((math.cos(ang_mid), math.sin(ang_mid), 0.0))
        db = Vector((math.cos(ang_bot), math.sin(ang_bot), 0.0))

        # Tightly hugging flared buttress knee down to Z = -2.20 m
        r_pts = [
            db * (reach * 0.80) + Vector((0.0, 0.0, ROOT_Z)),
            dm * (reach * 0.92) + Vector((0.0, 0.0, ROOT_Z * 0.48)),
            dm * (reach * 0.96) + Vector((0.0, 0.0, 0.00)),
            d0 * (reach * 0.52) + Vector((0.0, 0.0, top_z * 0.48)),
            d0 * 0.18 + Vector((0.0, 0.0, top_z)),
        ]
        r_rads = [rc * 0.80, rc * 0.94, rc * 1.00, rc * 0.76, rc * 0.40]
        add_tube_chain(
            bm,
            uv_layer,
            col_layer,
            points=r_pts,
            radii=r_rads,
            sides=6,
            mat_idx=bark_mat,
            seed=30.0 + ri * 17.0,
            flatten_bottom_z=ROOT_Z,
            cap_bottom=True,
            cap_top=True,
            uv_v_offset=0.17 * ri,
        )

    # ------------------------------------------------------------------
    # 2. Graceful Twin Diverging Arched Trunks (sculptural multi-stem silhouette)
    # ------------------------------------------------------------------
    # Trunk A (Primary, sweeps gracefully toward -X / +Y into the taller left dome)
    trunk_a_pts = [
        Vector((-0.11,  0.03, FORK_Z - 0.24)),
        Vector((-0.36,  0.09, 1.38)),
        Vector((-0.74,  0.18, 2.30)),
        Vector((-1.08,  0.25, 3.38)),
        Vector((-1.28,  0.28, 4.52)),
        Vector((-1.32,  0.26, 5.60)),
        Vector((-1.24,  0.22, 6.45)),
    ]
    trunk_a_rads = [0.38, 0.34, 0.29, 0.24, 0.19, 0.14, 0.09]
    add_tube_chain(
        bm,
        uv_layer,
        col_layer,
        points=trunk_a_pts,
        radii=trunk_a_rads,
        sides=10,
        mat_idx=bark_mat,
        seed=101.0,
        flute_lobes=4,
        flute_amp=0.05,
        cap_bottom=True,
        cap_top=True,
        uv_v_offset=0.35,
    )

    # Trunk B (Secondary, arches warmly toward +X / -Y into the broader lower dome)
    trunk_b_pts = [
        Vector(( 0.12, -0.03, FORK_Z - 0.24)),
        Vector(( 0.44, -0.10, 1.30)),
        Vector(( 0.88, -0.20, 2.12)),
        Vector(( 1.28, -0.28, 3.08)),
        Vector(( 1.52, -0.31, 4.10)),
        Vector(( 1.58, -0.29, 5.02)),
        Vector(( 1.50, -0.25, 5.75)),
    ]
    trunk_b_rads = [0.34, 0.30, 0.26, 0.21, 0.17, 0.12, 0.08]
    add_tube_chain(
        bm,
        uv_layer,
        col_layer,
        points=trunk_b_pts,
        radii=trunk_b_rads,
        sides=10,
        mat_idx=bark_mat,
        seed=202.0,
        flute_lobes=4,
        flute_amp=0.05,
        cap_bottom=True,
        cap_top=True,
        uv_v_offset=0.60,
    )

    # ------------------------------------------------------------------
    # 3. Arching Primary Boughs supporting the Double-Dome Umbrella
    # ------------------------------------------------------------------
    bough_specs = [
        # Trunk A boughs (taller left dome)
        ([Vector((-1.02, 0.23, 3.22)), Vector((-1.82,  0.48, 4.25)), Vector((-2.52,  0.72, 5.10)), Vector((-2.88,  0.80, 5.48))], [0.15, 0.12, 0.08, 0.05]),
        ([Vector((-1.16, 0.26, 3.82)), Vector((-1.78, -0.42, 4.82)), Vector((-2.35, -1.02, 5.55)), Vector((-2.62, -1.28, 5.80))], [0.14, 0.11, 0.08, 0.05]),
        ([Vector((-1.26, 0.27, 4.42)), Vector((-1.18,  1.18, 5.45)), Vector((-1.05,  2.00, 6.18)), Vector((-0.94,  2.42, 6.42))], [0.14, 0.11, 0.08, 0.05]),
        ([Vector((-1.28, 0.26, 5.00)), Vector((-0.62,  0.14, 5.95)), Vector(( 0.02,  0.06, 6.58)), Vector(( 0.45,  0.02, 6.72))], [0.13, 0.10, 0.07, 0.04]),
        # Trunk B boughs (sweeping lower right dome)
        ([Vector(( 1.24, -0.26, 3.02)), Vector(( 2.02, -0.54, 3.88)), Vector(( 2.70, -0.78, 4.60)), Vector(( 3.05, -0.84, 4.92))], [0.14, 0.11, 0.08, 0.05]),
        ([Vector(( 1.40, -0.30, 3.52)), Vector(( 1.96,  0.44, 4.40)), Vector(( 2.44,  1.10, 5.02)), Vector(( 2.70,  1.38, 5.22))], [0.13, 0.10, 0.07, 0.04]),
        ([Vector(( 1.52, -0.31, 4.06)), Vector(( 1.40, -1.18, 4.92)), Vector(( 1.22, -1.94, 5.50)), Vector(( 1.06, -2.32, 5.68))], [0.13, 0.10, 0.07, 0.04]),
        ([Vector(( 1.55, -0.29, 4.65)), Vector(( 0.86, -0.10, 5.50)), Vector(( 0.26, -0.02, 6.00)), Vector((-0.14,  0.04, 6.14))], [0.12, 0.09, 0.06, 0.04]),
    ]
    for bi, (bpts, brads) in enumerate(bough_specs):
        add_tube_chain(
            bm,
            uv_layer,
            col_layer,
            points=bpts,
            radii=brads,
            sides=5,
            mat_idx=bark_mat,
            seed=300.0 + bi * 19.0,
            cap_bottom=False,
            cap_top=True,
            uv_v_offset=0.2 * bi,
        )

    # ------------------------------------------------------------------
    # 4. Sculpted Overlapping Double-Dome Willow Leaf Cushions (13 cushions)
    #    Warm sunlit willow-sage crests transitioning softly over the shoulders
    # ------------------------------------------------------------------
    dome_a = Vector((-1.32,  0.24, 6.72))
    dome_b = Vector(( 1.48, -0.26, 5.95))

    # (center, radii, dome_ref, dome_rad, mat_idx, tone_bias, tilt_dir, tilt_deg)
    cushion_specs = [
        # Left taller dome crown (crests Z ~ 8.95 m)
        (Vector((-1.32,  0.24, 7.72)), (2.10, 1.98, 1.22), dome_a, 2.8, fol_sun,  0.16, None, 0.0),
        (Vector((-2.38,  0.65, 6.78)), (1.58, 1.50, 0.98), dome_a, 2.8, fol_sun,  0.08, Vector((-1.0,  0.3, 0.0)), 14.0),
        (Vector((-2.10, -1.08, 6.62)), (1.52, 1.46, 0.96), dome_a, 2.8, fol_sun,  0.05, Vector((-0.8, -0.6, 0.0)), 14.0),
        (Vector((-0.82,  1.92, 6.78)), (1.55, 1.48, 0.96), dome_a, 2.8, fol_sun,  0.09, Vector(( 0.2,  1.0, 0.0)), 14.0),
        (Vector((-2.72, -0.18, 6.08)), (1.28, 1.25, 0.86), dome_a, 2.8, fol_sun,  0.02, Vector((-1.0, -0.1, 0.0)), 18.0),
        # Center bridging saddle between twin domes
        (Vector(( 0.10,  0.06, 7.05)), (1.76, 1.72, 1.04), dome_a, 2.9, fol_sun,  0.10, None, 0.0),
        # Right broader, lower sweeping dome (crests Z ~ 8.00 m)
        (Vector(( 1.50, -0.26, 6.82)), (2.06, 1.96, 1.18), dome_b, 2.8, fol_sun,  0.14, None, 0.0),
        (Vector(( 2.55, -0.72, 5.96)), (1.54, 1.48, 0.94), dome_b, 2.8, fol_sun,  0.06, Vector(( 1.0, -0.3, 0.0)), 14.0),
        (Vector(( 2.25,  1.12, 6.02)), (1.50, 1.44, 0.92), dome_b, 2.8, fol_sun,  0.05, Vector(( 0.7,  0.7, 0.0)), 14.0),
        (Vector(( 0.92, -1.96, 6.02)), (1.52, 1.48, 0.94), dome_b, 2.8, fol_sun,  0.04, Vector((-0.2, -1.0, 0.0)), 14.0),
        (Vector(( 2.88,  0.16, 5.38)), (1.24, 1.22, 0.84), dome_b, 2.8, fol_sun,  0.01, Vector(( 1.0,  0.1, 0.0)), 18.0),
        # Calm cooler river-green inner underside cushions (rich depth beneath canopy)
        (Vector((-1.32,  0.24, 5.88)), (1.62, 1.56, 0.78), dome_a, 2.8, fol_deep, -0.10, None, 0.0),
        (Vector(( 1.48, -0.26, 5.22)), (1.58, 1.52, 0.76), dome_b, 2.8, fol_deep, -0.10, None, 0.0),
    ]
    for ci, (cen, rads, dref, drad, midx, tbias, tdir, tdeg) in enumerate(cushion_specs):
        add_willow_cushion(
            bm,
            uv_layer,
            col_layer,
            center=cen,
            radii=rads,
            dome_center=dref,
            dome_radius=drad,
            mat_idx=midx,
            seed=400.0 + ci * 23.0,
            tone_bias=tbias,
            tilt_dir=tdir,
            tilt_rad=math.radians(tdeg),
        )

    # ------------------------------------------------------------------
    # 5. Soft Sculpted Scalloped Drooping Bough Veils (26 veils total)
    #    Two-tier cascading weeping skirts (upper shoulder sweeps + lower
    #    graceful scalloped drapes + cool inner depth veils) — flatter,
    #    curved leaf-curtain profiles, ZERO sausage tubes & ZERO sharp spikes!
    # ------------------------------------------------------------------
    def _populate_dome_veils(
        dome_c: Vector,
        ang_start_deg: float,
        ang_span_deg: float,
        n_outer: int,
        n_upper: int,
        n_inner: int,
        z_rim: float,
        z_upper: float,
        seed_base: float,
    ) -> None:
        # Tier 1: Outer sweeping scalloped weeping bough veils (staggered soft hems Z ~ 2.20..3.65 m)
        for i in range(n_outer):
            frac = (i + 0.5) / n_outer
            ang_d = ang_start_deg + frac * ang_span_deg + (hash1(seed_base + i * 3.1, 1.2) - 0.5) * 6.0
            ang = math.radians(ang_d)
            odir = Vector((math.cos(ang), math.sin(ang), 0.0))

            r_xy = lerp(1.94, 2.26, hash1(seed_base + i * 5.3, 2.4))
            zt = z_rim + lerp(-0.14, 0.24, hash1(seed_base + i * 7.7, 3.6))
            if i % 2 == 0:
                zb = lerp(2.20, 2.75, hash1(seed_base + i * 11.1, 4.8))
            else:
                zb = lerp(2.95, 3.65, hash1(seed_base + i * 13.7, 5.2))

            wt = lerp(0.68, 0.90, hash1(seed_base + i * 17.3, 6.1))
            tr = lerp(0.19, 0.25, hash1(seed_base + i * 19.1, 7.3))
            sw = lerp(0.42, 0.64, hash1(seed_base + i * 23.3, 8.5))
            mat_i = fol_sun if (i % 4 != 2) else fol_deep
            tb = lerp(0.02, 0.10, hash1(seed_base + i * 29.1, 9.1)) if mat_i == fol_sun else -0.02

            anc = Vector((dome_c.x + odir.x * r_xy, dome_c.y + odir.y * r_xy, zt))
            add_willow_bough_veil(
                bm, uv_layer, col_layer,
                anchor=anc, out_dir=odir, length_m=zt - zb,
                width_tan=wt, thick_rad=tr, sway_out=sw,
                dome_center=dome_c, dome_radius=2.8,
                mat_idx=mat_i, seed=seed_base + 100.0 + i * 13.0, tone_bias=tb,
            )

        # Tier 2: Upper sunlit shoulder cascades bridging cushions into lower veil
        for i in range(n_upper):
            frac = (i + 0.5) / n_upper
            ang_d = ang_start_deg + 14.0 + frac * (ang_span_deg - 28.0) + (hash1(seed_base + i * 4.7, 2.1) - 0.5) * 8.0
            ang = math.radians(ang_d)
            odir = Vector((math.cos(ang), math.sin(ang), 0.0))

            r_xy = lerp(1.62, 1.90, hash1(seed_base + i * 6.9, 3.3))
            zt = z_upper + lerp(-0.10, 0.20, hash1(seed_base + i * 8.3, 4.5))
            zb = lerp(4.05, 4.85, hash1(seed_base + i * 12.1, 5.7))
            wt = lerp(0.78, 0.98, hash1(seed_base + i * 15.7, 6.9))
            tr = lerp(0.22, 0.28, hash1(seed_base + i * 18.9, 7.1))
            sw = lerp(0.45, 0.62, hash1(seed_base + i * 21.3, 8.3))

            anc = Vector((dome_c.x + odir.x * r_xy, dome_c.y + odir.y * r_xy, zt))
            add_willow_bough_veil(
                bm, uv_layer, col_layer,
                anchor=anc, out_dir=odir, length_m=zt - zb,
                width_tan=wt, thick_rad=tr, sway_out=sw,
                dome_center=dome_c, dome_radius=2.8,
                mat_idx=fol_sun, seed=seed_base + 300.0 + i * 17.0, tone_bias=0.10,
            )

        # Tier 3: Recessed calm river-green inner veils behind the outer skirt
        for i in range(n_inner):
            frac = (i + 0.5) / n_inner
            ang_d = ang_start_deg + 22.0 + frac * (ang_span_deg - 44.0)
            ang = math.radians(ang_d)
            odir = Vector((math.cos(ang), math.sin(ang), 0.0))

            r_xy = lerp(1.48, 1.72, hash1(seed_base + i * 9.1, 1.9))
            zt = z_rim - 0.30 + lerp(-0.12, 0.12, hash1(seed_base + i * 10.3, 2.7))
            zb = lerp(2.85, 3.60, hash1(seed_base + i * 14.9, 3.9))
            wt = lerp(0.68, 0.86, hash1(seed_base + i * 16.3, 4.1))
            tr = lerp(0.18, 0.24, hash1(seed_base + i * 20.7, 5.3))
            sw = lerp(0.22, 0.36, hash1(seed_base + i * 24.1, 6.5))

            anc = Vector((dome_c.x + odir.x * r_xy, dome_c.y + odir.y * r_xy, zt))
            add_willow_bough_veil(
                bm, uv_layer, col_layer,
                anchor=anc, out_dir=odir, length_m=zt - zb,
                width_tan=wt, thick_rad=tr, sway_out=sw,
                dome_center=dome_c, dome_radius=2.8,
                mat_idx=fol_deep, seed=seed_base + 500.0 + i * 19.0, tone_bias=-0.07,
            )

    # Dome A (left taller umbrella): sweeps around 54..274 deg (keeps twin-trunk crotch visible!)
    _populate_dome_veils(
        dome_c=dome_a,
        ang_start_deg=54.0,
        ang_span_deg=220.0,
        n_outer=7,
        n_upper=3,
        n_inner=2,
        z_rim=6.55,
        z_upper=7.25,
        seed_base=600.0,
    )

    # Dome B (right broader lower umbrella): sweeps around -126..+94 deg
    _populate_dome_veils(
        dome_c=dome_b,
        ang_start_deg=-126.0,
        ang_span_deg=220.0,
        n_outer=7,
        n_upper=3,
        n_inner=2,
        z_rim=5.92,
        z_upper=6.55,
        seed_base=900.0,
    )

    # 2 soft bridging saddle veils front & back between the twin domes
    saddle_specs = [
        (Vector(( 0.06, -1.96, 6.18)), Vector(( 0.04, -1.0, 0.0)), 2.85, 0.82, 0.22, 0.44, fol_sun,  0.04),
        (Vector(( 0.04,  2.02, 6.32)), Vector(( 0.00,  1.0, 0.0)), 2.95, 0.82, 0.22, 0.44, fol_sun,  0.05),
    ]
    for si, (anc, odir, ln, wt, tr, sw, midx, tb) in enumerate(saddle_specs):
        add_willow_bough_veil(
            bm, uv_layer, col_layer,
            anchor=anc, out_dir=odir, length_m=ln,
            width_tan=wt, thick_rad=tr, sway_out=sw,
            dome_center=Vector((0.0, 0.0, 6.4)), dome_radius=2.9,
            mat_idx=midx, seed=1200.0 + si * 29.0, tone_bias=tb,
        )

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    for m in mats:
        mesh.materials.append(m)

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------------------
# glTF export + strict verification
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")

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
        raise RuntimeError(f"glTF export failed: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Rewrite external image URIs to ../textures/willow_2_*.png & clean stray copies
    tex_map = {
        "bark": BARK_TEX_NAME,
        "foliage": FOLIAGE_TEX_NAME,
    }
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        name_l = (img.get("name", "") + " " + old).lower()
        chosen = BARK_TEX_NAME if "bark" in name_l else FOLIAGE_TEX_NAME
        for key, tname in tex_map.items():
            if key in name_l:
                chosen = tname
                break
        img["uri"] = f"../textures/{chosen}"
        img["name"] = chosen
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    tint_by_name = {name: tint for name, _, tint in MATERIAL_SPECS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        tr, tg, tb = tint_by_name.get(mat["name"], (1.0, 1.0, 1.0))
        pbr["baseColorFactor"] = [round(tr, 4), round(tg, 4), round(tb, 4), 1.0]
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

    img_uris = [img.get("uri", "") for img in doc.get("images", [])]
    assert len(img_uris) >= 2, f"expected >=2 external textures, got {img_uris}"
    for uri in img_uris:
        assert uri.startswith("../textures/willow_2_"), f"bad image uri '{uri}'"
        tex_abs = os.path.normpath(os.path.join(os.path.dirname(path), uri))
        assert os.path.isfile(tex_abs), f"missing external texture {tex_abs}"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] >= 0.96
        assert "baseColorTexture" in pbr, f"material {mat['name']} missing baseColorTexture"
        spec = mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor")
        assert spec == 0.0

    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    total_tris = 0
    c0_min = 1.0
    c0_max = 0.0

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "COLOR_0" in attrs, "missing COLOR_0"
        assert "COLOR_1" not in attrs, "unexpected COLOR_1"
        assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"

        positions = _read_accessor(doc, blob, attrs["POSITION"])
        indices = _read_accessor(doc, blob, prim["indices"])
        colors = _read_accessor(doc, blob, attrs["COLOR_0"])

        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
        for c in colors:
            c0_min = min(c0_min, min(c[:3]))
            c0_max = max(c0_max, max(c[:3]))

        total_tris += len(indices) // 3

    assert c0_min >= 0.27, f"COLOR_0 min {c0_min:.4f} < 0.27"
    assert abs(mins[1] - ROOT_Z) < 0.02, f"buried root min Y={mins[1]:.3f} != {ROOT_Z}"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    return dict(
        triangles=total_tris,
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_max_m=[round(v, 3) for v in maxs],
        aabb_size_m=size,
        height_above_ground_m=round(maxs[1], 3),
        buried_depth_m=round(mins[1], 3),
        c0_min=round(c0_min, 4),
        c0_max=round(c0_max, 4),
        material_count=len(doc["materials"]),
        textures=sorted(set(img_uris)),
    )


# ---------------------------------------------------------------------------
# 3-panel preview sheet (front 3/4 + side 3/4 + 28° riverbank slope test)
# ---------------------------------------------------------------------------


def _make_preview_mat(name: str, rgba_val: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba_val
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
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def render_final_preview(src: bpy.types.Object) -> str:
    """Render 3-panel preview sheet to tools/models/previews/pp_willow_2.png:
    - Left:   Front 3/4 view on flat alpine meadow ground (Z = 0.0)
    - Center: Side/opposite 3/4 view on flat alpine meadow ground (Z = 0.0)
    - Right:  28-degree riverbank slope-grounding test (semi-translucent 28°
              riverbank wedge showing zero hovering gap & buried roots to -2.20 m)
    """
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    created = []
    meadow_mat = _make_preview_mat("MeadowPad", (0.48, 0.56, 0.44, 1.0), alpha=1.0)
    slope_mat = _make_preview_mat("RiverbankSlope28", (0.44, 0.52, 0.40, 1.0), alpha=0.55)
    datum_mat = _make_preview_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95)
    ref_mat = _make_preview_mat("ScaleRef180", (0.86, 0.42, 0.14, 1.0), alpha=1.0)

    # Panel 1 (left): Front 3/4 on flat ground Z = 0.0
    dup1 = src.copy()
    dup1.name = "panel1_front_34"
    dup1.location = (-9.6, 0.0, 0.0)
    dup1.rotation_euler = (0.0, 0.0, math.radians(-16.0))
    dup1.hide_render = False
    bpy.context.collection.objects.link(dup1)
    created.append(dup1)

    # Clean flat meadow turf ground slab under Panels 1 & 2 (hides buried roots on flat ground)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-4.8, 0.0, -1.40))
    ground = bpy.context.active_object
    ground.scale = (19.6, 12.0, 2.80)
    ground.data.materials.append(meadow_mat)
    created.append(ground)

    # 1.8 m cyclist height reference post beside Panel 1
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.14, depth=1.80, location=(-13.2, -1.2, 0.90))
    post = bpy.context.active_object
    post.data.materials.append(ref_mat)
    created.append(post)

    # Panel 2 (center): Side/opposite 3/4 on flat ground Z = 0.0
    dup2 = src.copy()
    dup2.name = "panel2_side_34"
    dup2.location = (0.0, 0.0, 0.0)
    dup2.rotation_euler = (0.0, 0.0, math.radians(104.0))
    dup2.hide_render = False
    bpy.context.collection.objects.link(dup2)
    created.append(dup2)

    # Panel 3 (right): 28° riverbank slope-grounding test (buried roots to Z = -2.20 m)
    dup3 = src.copy()
    dup3.name = "panel3_slope_28"
    dup3.location = (9.6, 0.0, 0.0)
    dup3.rotation_euler = (0.0, 0.0, math.radians(24.0))
    dup3.hide_render = False
    bpy.context.collection.objects.link(dup3)
    created.append(dup3)

    slope_deg = 28.0
    slope_rad = math.radians(slope_deg)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(9.6, 0.0, 0.0))
    slope = bpy.context.active_object
    slope.scale = (8.2, 6.2, 0.22)
    slope.rotation_euler = (0.0, slope_rad, 0.0)
    slope.location = (
        9.6 - 0.11 * math.sin(slope_rad),
        0.0,
        -0.11 * math.cos(slope_rad),
    )
    slope.data.materials.append(slope_mat)
    created.append(slope)

    # Crisp horizontal Z = 0.0 reference bar in front of Panel 3
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(9.6, -3.25, 0.0))
    dline = bpy.context.active_object
    dline.scale = (7.4, 0.04, 0.04)
    dline.data.materials.append(datum_mat)
    created.append(dline)

    bpy.context.view_layer.update()

    scene = bpy.context.scene
    scene.render.resolution_x = 1800
    scene.render.resolution_y = 760
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.52, 0.67, 0.80, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(40), 0.0, math.radians(-30))

    bpy.ops.object.light_add(type="AREA", location=(12.0, -24.0, 9.0))
    fill = bpy.context.active_object
    fill.data.energy = 900.0
    fill.data.size = 20.0
    fill.data.color = (0.85, 0.92, 1.0)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 30.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 200.0
    _aim_camera(cam, Vector((0.0, -34.0, 8.2)), Vector((0.0, 0.0, 3.6)))
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 32
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()

    bark_tex_path = os.path.join(TEX_DIR, BARK_TEX_NAME)
    foliage_tex_path = os.path.join(TEX_DIR, FOLIAGE_TEX_NAME)
    generate_bark_texture(bark_tex_path)
    generate_foliage_texture(foliage_tex_path)

    tex_paths = {
        BARK_TEX_NAME: bark_tex_path,
        FOLIAGE_TEX_NAME: foliage_tex_path,
    }
    mats = [
        make_textured_material(name, tex_paths[tname], tint)
        for name, tname, tint in MATERIAL_SPECS
    ]

    obj = build_willow_2(mats)
    gltf_path = export_gltf(obj)
    info = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    print(
        f"VERIFIED {ASSET_ID}: tris={info['triangles']} mats={info['material_count']} "
        f"textures={info['textures']} "
        f"aabb_min={info['aabb_min_m']} aabb_max={info['aabb_max_m']} "
        f"aabb_size={info['aabb_size_m']} height_above_ground={info['height_above_ground_m']} m "
        f"buried_depth={info['buried_depth_m']} m "
        f"c0=[{info['c0_min']}, {info['c0_max']}]"
    )
    print(f"PREVIEW: {preview_path}")
    print("PP_WILLOW_2_REWORK_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
