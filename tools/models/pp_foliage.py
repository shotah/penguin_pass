# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized valley foliage: alpine meadow grass clumps & broadleaf trees.

Outputs to godot/assets/penguin-pass/ (models + textures) and renders
tools/models/previews/pp_foliage_lineup.png and
tools/models/previews/pp_broadleaf_new.png:
- pp_grass_1.gltf, pp_grass_2.gltf: bold, opaque, flat-shaded 3D faceted alpine
  grass blade clumps (0.45-0.75 m tall, ~50-85 tris, wide blades so zero 800p
  shimmer, matching concept-valley-village.jpg).
- pp_broadleaf_1.gltf, pp_broadleaf_2.gltf: stylized alpine valley broadleaf
  trees (7.4-8.6 m tall above ground, ~2,300-2,750 tris, 10-12-sided sculptural
  trunks with 5-6 flared root buttresses buried 2.0-2.4 m below Z=0, primary +
  secondary forked limbs, and 11-13 overlapping sculpted faceted leaf cushions,
  zero alpha-cutout cards).
- pp_broadleaf_3.gltf: Silver Birch Clump (~8.8 m above ground, -2.10 m buried
  mossy root crown, 3 slender diverging silver-bark trunks, 13 airy spring
  chartreuse leaf cushions, foliage_birch_bark.png + foliage_broadleaf.png).
- pp_broadleaf_4.gltf: Autumn Amber Mountain Maple / Chestnut (~8.1 m above
  ground, -2.20 m buried roots, gnarled 12-sided trunk, 14 warm sunlit
  gold-ochre / amber / russet leaf cushions, pine_bark.png + foliage_autumn.png).
- pp_broadleaf_5.gltf: Towering Ancient Spreading Oak / Elm (~10.4 m above
  ground, ~9.0 m canopy spread, -2.50 m buried gnarled buttresses, 16 deep
  heritage olive-sage leaf cushions, pine_bark.png + foliage_broadleaf.png).
- foliage_grass.png, foliage_broadleaf.png, foliage_birch_bark.png,
  foliage_autumn.png (512x512 matte stylized textures, no photo scans).

Run (export glTFs + textures + previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_foliage.py"

Pass --preview-only to skip writing into godot/assets/penguin-pass/.
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
SCRATCH_TEX_DIR = os.path.join(PREVIEW_DIR, "_foliage_tex")

TEX_SIZE = 512
BARK_TEX_NAME = "pine_bark.png"
BIRCH_BARK_TEX_NAME = "foliage_birch_bark.png"
GRASS_TEX_NAME = "foliage_grass.png"
BROADLEAF_TEX_NAME = "foliage_broadleaf.png"
AUTUMN_TEX_NAME = "foliage_autumn.png"

GOLDEN_ANGLE = 2.399963229728653


# ---------------------------------------------------------------------------
# Deterministic noise & math helpers
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(x: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + seed * 311.7) * 43758.5453123)


def hash2(x: float, y: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def value_noise_2d(x: float, y: float, period_x: int, period_y: int, seed: float) -> float:
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)

    x0 = ix % period_x
    x1 = (ix + 1) % period_x
    y0 = iy % period_y
    y1 = (iy + 1) % period_y

    a = hash2(x0, y0, seed)
    b = hash2(x1, y0, seed)
    c = hash2(x0, y1, seed)
    d = hash2(x1, y1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def fbm_periodic(u: float, v: float, freq_x: int, freq_y: int, octaves: int, seed: float) -> float:
    val = 0.0
    amp = 0.5
    norm = 0.0
    fx = freq_x
    fy = freq_y
    for o in range(octaves):
        val += amp * value_noise_2d(u * fx, v * fy, fx, fy, seed + o * 19.3)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    return (lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t))


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp01((x - e0) / (e1 - e0)) if abs(e1 - e0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


# ---------------------------------------------------------------------------
# Procedural matte stylized textures: foliage_grass.png & foliage_broadleaf.png
# ---------------------------------------------------------------------------


def ensure_bark_texture(tex_dir: str) -> str:
    """Reuse pine_bark.png from godot/assets/penguin-pass/textures/ if present."""
    shared = os.path.join(TEX_DIR, BARK_TEX_NAME)
    if os.path.isfile(shared):
        return shared
    os.makedirs(tex_dir, exist_ok=True)
    path = os.path.join(tex_dir, BARK_TEX_NAME)
    if os.path.isfile(path):
        return path

    # Fallback warm matte stylized bark (~#5B4333) if run standalone before pp_pines.py
    n = TEX_SIZE
    groove_col = (0.29, 0.21, 0.16)
    mid_bark = (0.37, 0.27, 0.20)
    warm_ridge = (0.47, 0.35, 0.26)
    buf = [0.0] * (n * n * 4)
    for py in range(n):
        v = py / n
        row = py * n
        for px in range(n):
            u = px / n
            strip = fbm_periodic(u, v, 8, 2, 2, 29.0)
            macro = fbm_periodic(u, v, 4, 3, 2, 71.0)
            h = clamp01(strip * 0.65 + macro * 0.35)
            col = lerp3(groove_col, mid_bark, h / 0.5) if h < 0.5 else lerp3(mid_bark, warm_ridge, (h - 0.5) / 0.5)
            i = (row + px) * 4
            buf[i], buf[i + 1], buf[i + 2], buf[i + 3] = col[0], col[1], col[2], 1.0
    img = bpy.data.images.new(BARK_TEX_NAME, n, n, alpha=False)
    img.pixels.foreach_set(buf)
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = path
    img.save()
    bpy.data.images.remove(img)
    print(f"wrote {path}")
    return path


def _save_image_atomic(img_name: str, buf: list[float], path: str, n: int = TEX_SIZE) -> None:
    """Save an RGBA float buffer as PNG atomically via a sibling temp file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = f"{path}.{os.getpid()}.tmp.png"
    img = bpy.data.images.new(img_name, n, n, alpha=False)
    img.pixels.foreach_set(buf)
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = tmp_path
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp_path, path)
    print(f"wrote {path}")


def generate_grass_texture(out_dir: str) -> str:
    """512x512 opaque stylized matte alpine meadow grass texture.

    Anchored on art-direction.md alpine meadow palette (#4E6E36 mid to #6D8C46
    sunlit meadow), lifted slightly so COLOR_0 (0.64..1.0 sRGB) hits target cleanly.
    v = 0 is blade base, v = 1 is sunlit blade tip.
    """
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, GRASS_TEX_NAME)
    n = TEX_SIZE

    base_meadow = (0.33, 0.47, 0.24)  # slightly lifted #4E6E36
    mid_meadow = (0.42, 0.57, 0.28)  # warm crisp meadow mid
    tip_meadow = (0.51, 0.66, 0.33)  # sunlit meadow tip (#6D8C46 lifted for COLOR_0)

    buf = [0.0] * (n * n * 4)
    for py in range(n):
        v = py / n
        row = py * n
        grad = smoothstep(0.04, 0.92, v)
        for px in range(n):
            u = px / n
            rib = fbm_periodic(u, v, 10, 2, 2, 211.0)
            macro = fbm_periodic(u, v, 4, 4, 2, 241.0)
            tone = clamp01(0.18 + 0.66 * grad + (rib - 0.5) * 0.14 + (macro - 0.5) * 0.14)
            if tone < 0.48:
                col = lerp3(base_meadow, mid_meadow, tone / 0.48)
            else:
                col = lerp3(mid_meadow, tip_meadow, (tone - 0.48) / 0.52)
            i = (row + px) * 4
            buf[i] = clamp01(col[0])
            buf[i + 1] = clamp01(col[1])
            buf[i + 2] = clamp01(col[2])
            buf[i + 3] = 1.0

    _save_image_atomic(GRASS_TEX_NAME, buf, path, n)
    return path


def generate_broadleaf_texture(out_dir: str) -> str:
    """512x512 opaque stylized matte alpine valley broadleaf canopy texture.

    Lush alpine emerald to warm sunlit meadow-lime separating cleanly from
    darker blue-spruce conifers while keeping sRGB luminance safely >= 0.28
    so shaded underside facets stay cool pine-emerald rather than black.
    """
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, BROADLEAF_TEX_NAME)
    n = TEX_SIZE

    deep_emerald = (0.27, 0.47, 0.26)  # lush shaded alpine pine-emerald
    mid_leaf = (0.38, 0.57, 0.28)  # vibrant alpine valley emerald-olive
    sunlit_leaf = (0.52, 0.68, 0.32)  # warm sunlit meadow-lime highlight

    buf = [0.0] * (n * n * 4)
    for py in range(n):
        v = py / n
        row = py * n
        for px in range(n):
            u = px / n
            # Soft painterly low-frequency gouache leaf dabs (matte, zero photo grit)
            macro = fbm_periodic(u, v, 4, 4, 2, 307.0)
            dab = fbm_periodic(u, v, 10, 10, 2, 349.0)
            vert_grad = smoothstep(0.05, 0.95, v)
            tone = clamp01(0.24 + 0.44 * vert_grad + (macro - 0.5) * 0.30 + (dab - 0.5) * 0.16)
            if tone < 0.48:
                col = lerp3(deep_emerald, mid_leaf, tone / 0.48)
            else:
                col = lerp3(mid_leaf, sunlit_leaf, (tone - 0.48) / 0.52)
            i = (row + px) * 4
            buf[i] = clamp01(col[0])
            buf[i + 1] = clamp01(col[1])
            buf[i + 2] = clamp01(col[2])
            buf[i + 3] = 1.0

    _save_image_atomic(BROADLEAF_TEX_NAME, buf, path, n)
    return path


def generate_birch_bark_texture(out_dir: str) -> str:
    """512x512 opaque stylized matte chalky silver-birch bark with horizontal lenticels.

    Seamless in both U (circumference) and V (height). Pale cream-silver papery
    bands (~0.76..0.88 sRGB) accented by bold, readable charcoal-umber horizontal
    lenticel dashes and bark-peel scars (~0.28..0.38 sRGB) so the silver birch
    reads unmistakably at 800p without noisy photographic speckle.
    """
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, BIRCH_BARK_TEX_NAME)
    n = TEX_SIZE

    paper_shadow = (0.71, 0.72, 0.69)  # cool silver-slate papery shadow band
    paper_mid = (0.82, 0.81, 0.77)  # chalky warm cream-silver base
    paper_bright = (0.88, 0.87, 0.83)  # sunlit chalky cream highlight (<= 0.88 luma)
    lenticel_dark = (0.28, 0.25, 0.23)  # warm charcoal-umber lenticel mark
    peel_tan = (0.60, 0.56, 0.50)  # subtle warm papery peel edge

    # Pre-generate deterministic periodic horizontal lenticels & knot marks
    # (cu, cv, half_w_u, half_h_v, strength, is_knot)
    marks: list[tuple[float, float, float, float, float, bool]] = []
    for k in range(52):
        cu = hash1(k * 13.7, 501.0)
        cv = hash1(k * 29.3, 503.0)
        hw = lerp(0.035, 0.115, hash1(k * 7.1, 509.0))
        hh = lerp(0.0045, 0.0105, hash1(k * 11.9, 521.0))
        strength = lerp(0.58, 0.92, hash1(k * 17.3, 523.0))
        marks.append((cu, cv, hw, hh, strength, False))
    # Bolder horizontal-stretched branch-scar knots (read clearly from ride distance)
    for k in range(10):
        cu = hash1(k * 19.1, 541.0)
        cv = hash1(k * 37.7, 547.0)
        hw = lerp(0.085, 0.175, hash1(k * 23.3, 557.0))
        hh = lerp(0.010, 0.017, hash1(k * 31.1, 563.0))
        strength = lerp(0.80, 0.94, hash1(k * 41.9, 569.0))
        marks.append((cu, cv, hw, hh, strength, True))

    buf = [0.0] * (n * n * 4)
    for py in range(n):
        v = py / n
        row = py * n
        for px in range(n):
            u = px / n
            band = fbm_periodic(u, v, 2, 12, 2, 571.0)
            macro = fbm_periodic(u, v, 4, 4, 2, 577.0)
            tone = clamp01(0.45 * band + 0.55 * macro)
            if tone < 0.45:
                col = lerp3(paper_shadow, paper_mid, tone / 0.45)
            else:
                col = lerp3(paper_mid, paper_bright, (tone - 0.45) / 0.55)

            # Soft horizontal papery seam accent
            peel_wave = fbm_periodic(u, v, 3, 24, 2, 587.0)
            if peel_wave > 0.70:
                col = lerp3(col, peel_tan, smoothstep(0.70, 0.88, peel_wave) * 0.40)

            # Organic wobble for hand-painted lenticel shapes
            wob = (fbm_periodic(u, v, 8, 8, 2, 593.0) - 0.5) * 0.008

            # Composite wrapped horizontal lenticel dashes & dark knots
            dark_w = 0.0
            for cu, cv, hw, hh, strength, is_knot in marks:
                du = u - cu
                if du > 0.5:
                    du -= 1.0
                elif du < -0.5:
                    du += 1.0
                dv = v - cv + wob
                if dv > 0.5:
                    dv -= 1.0
                elif dv < -0.5:
                    dv += 1.0
                au = abs(du) / hw
                if au >= 1.15:
                    continue
                # Organic tapered horizontal band: slightly fuller center, smooth rounded ends
                taper = max(0.24, 1.0 - 0.72 * au * au) if not is_knot else max(0.20, 1.0 - 0.74 * (au ** 1.5))
                av = abs(dv) / (hh * taper)
                if av >= 1.25:
                    continue
                d = math.hypot(au * 0.90, av)
                if d < 1.0:
                    w = smoothstep(1.0, 0.34, d) * strength
                    if w > dark_w:
                        dark_w = w

            if dark_w > 0.0:
                col = lerp3(col, lenticel_dark, dark_w)

            i = (row + px) * 4
            buf[i] = clamp01(col[0])
            buf[i + 1] = clamp01(col[1])
            buf[i + 2] = clamp01(col[2])
            buf[i + 3] = 1.0

    _save_image_atomic(BIRCH_BARK_TEX_NAME, buf, path, n)
    return path


def generate_autumn_texture(out_dir: str) -> str:
    """512x512 opaque stylized matte autumn mountain-maple canopy texture.

    Warm Firewatch travel-poster palette: sunlit gold-ochre crown highlights,
    burnished autumn amber mid-tones, and rich terracotta-russet shadow dabs
    (sRGB luminance ~0.32..0.74, never muddy olive-brown or crushed darks).
    """
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, AUTUMN_TEX_NAME)
    n = TEX_SIZE

    deep_russet = (0.63, 0.27, 0.15)  # rich burnished terracotta-russet
    mid_amber = (0.83, 0.47, 0.17)  # vibrant mountain-maple amber-orange
    sunlit_gold = (0.93, 0.73, 0.25)  # warm sunlit gold-ochre highlight

    buf = [0.0] * (n * n * 4)
    for py in range(n):
        v = py / n
        row = py * n
        for px in range(n):
            u = px / n
            macro = fbm_periodic(u, v, 4, 4, 2, 409.0)
            dab = fbm_periodic(u, v, 10, 10, 2, 443.0)
            vert_grad = smoothstep(0.05, 0.95, v)
            tone = clamp01(0.22 + 0.46 * vert_grad + (macro - 0.5) * 0.30 + (dab - 0.5) * 0.16)
            if tone < 0.48:
                col = lerp3(deep_russet, mid_amber, tone / 0.48)
            else:
                col = lerp3(mid_amber, sunlit_gold, (tone - 0.48) / 0.52)
            i = (row + px) * 4
            buf[i] = clamp01(col[0])
            buf[i + 1] = clamp01(col[1])
            buf[i + 2] = clamp01(col[2])
            buf[i + 3] = 1.0

    _save_image_atomic(AUTUMN_TEX_NAME, buf, path, n)
    return path


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------


def _orthonormal_frame(tangent: Vector) -> tuple[Vector, Vector]:
    n = tangent.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(n.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u = n.cross(ref).normalized()
    v = n.cross(u).normalized()
    return u, v


def _add_face_outward(
    bm: bmesh.types.BMesh,
    verts: tuple[bmesh.types.BMVert, ...],
    expected_out: Vector,
    mat_idx: int,
    uv_layer,
    col_layer,
    uvs: tuple[tuple[float, float], ...],
    cols: tuple[tuple[float, float, float, float], ...],
) -> bmesh.types.BMFace:
    v_list = list(verts)
    u_list = list(uvs)
    c_list = list(cols)
    e1 = v_list[1].co - v_list[0].co
    e2 = v_list[2].co - v_list[0].co
    if e1.cross(e2).dot(expected_out) < 0.0:
        v_list.reverse()
        u_list.reverse()
        c_list.reverse()
    face = bm.faces.new(v_list)
    face.material_index = mat_idx
    face.smooth = False
    for loop, uv, col in zip(face.loops, u_list, c_list):
        loop[uv_layer].uv = uv
        loop[col_layer] = col
    return face


# ---------------------------------------------------------------------------
# 1. Stylized alpine grass clumps (pp_grass_1, pp_grass_2)
# ---------------------------------------------------------------------------


def _add_grass_blade(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    base_xy: tuple[float, float],
    yaw: float,
    height_m: float,
    lean_out_m: float,
    base_width_m: float,
    thickness_m: float,
    blade_tone: float,
) -> None:
    """One bold, closed 3D faceted grass blade (9 tris, solid single-sided)."""
    rad_dir = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side_dir = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
    p0 = Vector((base_xy[0], base_xy[1], 0.0))
    p1 = p0 + rad_dir * (lean_out_m * 0.42) + Vector((0.0, 0.0, height_m * 0.54))
    p2 = p0 + rad_dir * lean_out_m + Vector((0.0, 0.0, height_m))

    hw0 = base_width_m * 0.5
    hw1 = base_width_m * 0.36
    th0 = thickness_m
    th1 = thickness_m * 0.65

    # Triangular cross-section: left edge, right edge, raised front-spine ridge
    # (gives crisp 2-tone sunlit/shaded facet fold and solid backface from every angle)
    b_l = bm.verts.new(p0 - side_dir * hw0 - rad_dir * (th0 * 0.35))
    b_r = bm.verts.new(p0 + side_dir * hw0 - rad_dir * (th0 * 0.35))
    b_f = bm.verts.new(p0 + rad_dir * (th0 * 0.65))

    m_l = bm.verts.new(p1 - side_dir * hw1 - rad_dir * (th1 * 0.35))
    m_r = bm.verts.new(p1 + side_dir * hw1 - rad_dir * (th1 * 0.35))
    m_f = bm.verts.new(p1 + rad_dir * (th1 * 0.65))

    tip = bm.verts.new(p2)

    # COLOR_0 gradient: darker meadow base (>= 0.62 sRGB) -> warm sunlit tips
    c_bot = (
        clamp01(max(0.62, 0.66 * blade_tone)),
        clamp01(max(0.66, 0.72 * blade_tone)),
        clamp01(max(0.63, 0.67 * blade_tone)),
        1.0,
    )
    c_mid = (
        clamp01(0.86 * blade_tone),
        clamp01(0.90 * blade_tone),
        clamp01(0.81 * blade_tone),
        1.0,
    )
    c_tip = (
        clamp01(1.00 * blade_tone),
        clamp01(1.00 * blade_tone),
        clamp01(0.89 * blade_tone),
        1.0,
    )

    ring0 = (b_l, b_f, b_r)
    ring1 = (m_l, m_f, m_r)
    us = (0.15, 0.50, 0.85)
    c0_mid = (p0 + p1) * 0.5
    c1_mid = (p1 + p2) * 0.5

    for idx in range(3):
        nxt = (idx + 1) % 3
        va, vb, vc, vd = ring0[idx], ring0[nxt], ring1[nxt], ring1[idx]
        fc = (va.co + vb.co + vc.co + vd.co) * 0.25
        _add_face_outward(
            bm,
            (va, vb, vc, vd),
            fc - c0_mid,
            0,
            uv_layer,
            col_layer,
            ((us[idx], 0.05), (us[nxt], 0.05), (us[nxt], 0.56), (us[idx], 0.56)),
            (c_bot, c_bot, c_mid, c_mid),
        )

        # Upper tip triangle
        ta, tb, tc = ring1[idx], ring1[nxt], tip
        fc_t = (ta.co + tb.co + tc.co) / 3.0
        _add_face_outward(
            bm,
            (ta, tb, tc),
            fc_t - c1_mid,
            0,
            uv_layer,
            col_layer,
            ((us[idx], 0.56), (us[nxt], 0.56), (0.50, 0.98)),
            (c_mid, c_mid, c_tip),
        )


GRASS_SPECS = [
    # 1. pp_grass_1: Compact 0.54 m sculpted alpine meadow tuft (6 bold blades, 54 tris)
    dict(
        id="pp_grass_1",
        seed=17,
        blades=[
            # (yaw_deg, rad_offset, height_m, lean_out_m, width_m, thick_m, tone)
            (18.0, 0.04, 0.54, 0.19, 0.132, 0.042, 1.00),
            (84.0, 0.08, 0.44, 0.28, 0.128, 0.040, 0.93),
            (142.0, 0.06, 0.50, 0.24, 0.132, 0.041, 0.97),
            (206.0, 0.09, 0.39, 0.31, 0.122, 0.038, 0.90),
            (268.0, 0.06, 0.48, 0.22, 0.130, 0.040, 0.96),
            (324.0, 0.08, 0.42, 0.29, 0.125, 0.039, 0.92),
        ],
    ),
    # 2. pp_grass_2: Taller 0.72 m fanning valley grass clump (8 bold blades, 72 tris)
    dict(
        id="pp_grass_2",
        seed=43,
        blades=[
            (10.0, 0.04, 0.72, 0.21, 0.145, 0.046, 1.00),
            (58.0, 0.10, 0.56, 0.39, 0.134, 0.042, 0.93),
            (108.0, 0.06, 0.65, 0.29, 0.140, 0.044, 0.98),
            (156.0, 0.11, 0.48, 0.43, 0.130, 0.040, 0.89),
            (204.0, 0.05, 0.68, 0.26, 0.142, 0.045, 0.96),
            (248.0, 0.11, 0.52, 0.41, 0.132, 0.041, 0.91),
            (296.0, 0.07, 0.61, 0.32, 0.136, 0.043, 0.95),
            (340.0, 0.10, 0.46, 0.40, 0.128, 0.039, 0.90),
        ],
    ),
]


def build_grass(spec: dict, grass_mat: bpy.types.Material) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(spec["id"])
    obj = bpy.data.objects.new(spec["id"], mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(grass_mat)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    for yaw_deg, r_off, h_m, lean_m, w_m, th_m, tone in spec["blades"]:
        yaw = math.radians(yaw_deg)
        bx = math.cos(yaw) * r_off
        by = math.sin(yaw) * r_off
        _add_grass_blade(
            bm,
            uv_layer,
            col_layer,
            base_xy=(bx, by),
            yaw=yaw,
            height_m=h_m,
            lean_out_m=lean_m,
            base_width_m=w_m,
            thickness_m=th_m,
            blade_tone=tone,
        )

    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY")
    z_min = min(v.co.z for v in bm.verts)
    if abs(z_min) > 1e-5:
        bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector((0.0, 0.0, -z_min)))

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# 2. Stylized alpine valley broadleaf trees (pp_broadleaf_1 .. pp_broadleaf_5)
# ---------------------------------------------------------------------------


def _bark_ao_color(
    z_m: float,
    root_depth_m: float,
    col_start: float,
    col_end: float,
    t_along: float,
    bark_style: str = "default",
) -> tuple[float, float, float, float]:
    """Safe bark vertex AO that deepens smoothly on buried roots without crushing black."""
    if bark_style == "birch":
        # Pale chalky cream-silver upper birch trunks with dark mossy base collar (Z < 1.15 m)
        base = lerp(col_start, col_end, t_along)
        if z_m < 1.15:
            collar_t = smoothstep(1.15, 0.05, z_m)
            # Dark mossy charcoal-olive collar & buried root crown (>= 0.54 sRGB on pale birch tex -> luma >= 0.16)
            r = lerp(base, 0.54, collar_t)
            g = lerp(base * 0.99, 0.57, collar_t)
            b = lerp(base * 0.97, 0.52, collar_t)
            return (clamp01(max(0.54, r)), clamp01(max(0.56, g)), clamp01(max(0.52, b)), 1.0)
        b_val = clamp01(max(0.76, base))
        return (b_val, clamp01(b_val * 0.995), clamp01(b_val * 0.98), 1.0)

    if bark_style in ("maple", "oak"):
        # Calibrated buried-root AO floor (>= 0.68 sRGB) so pine_bark grooves stay >= 0.155 sRGB luma
        base = lerp(col_start, col_end, t_along)
        if root_depth_m > 0.0 and z_m < 0.35:
            depth_t = smoothstep(0.35, -root_depth_m, z_m)
            base = lerp(base, 0.68, depth_t * 0.85)
            r = max(0.68, base)
            g = max(0.66, base * lerp(0.98, 0.95, depth_t))
            b = max(0.65, base * lerp(0.95, 0.92, depth_t))
            return (clamp01(r), clamp01(g), clamp01(b), 1.0)
        b_val = max(0.70, base)
        if bark_style == "oak":
            return (clamp01(b_val * 0.97), clamp01(b_val * 0.95), clamp01(b_val * 0.91), 1.0)
        return (clamp01(b_val), clamp01(b_val * 0.98), clamp01(b_val * 0.95), 1.0)

    base = lerp(col_start, col_end, t_along)
    if root_depth_m > 0.0 and z_m < 0.35:
        depth_t = smoothstep(0.35, -root_depth_m, z_m)
        # Transition smoothly from root collar into deep buried earth-shaded bark (>= 0.58 sRGB)
        base = lerp(base, 0.58, depth_t * 0.85)
        r = max(0.58, base)
        g = max(0.56, base * lerp(0.98, 0.95, depth_t))
        b = max(0.55, base * lerp(0.95, 0.92, depth_t))
        return (clamp01(r), clamp01(g), clamp01(b), 1.0)
    b_val = max(0.66, base)
    return (clamp01(b_val), clamp01(b_val * 0.98), clamp01(b_val * 0.95), 1.0)


def _add_tube_chain(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    points: list[Vector],
    radii: list[float],
    sides: int,
    seed: float,
    col_start: float,
    col_end: float,
    root_lobes: int = 0,
    lobe_phase: float = 0.0,
    root_depth_m: float = 0.0,
    flatten_bottom_z: float | None = None,
    cap_bottom: bool = False,
    cap_top: bool = True,
    uv_v_offset: float = 0.0,
    bark_style: str = "default",
) -> None:
    """Flat-shaded tapered bark trunk, root buttress, or branching bough limb."""
    rings: list[list[bmesh.types.BMVert]] = []
    use_vertical_frame = root_lobes > 0 or flatten_bottom_z is not None

    for idx, (pt, rad) in enumerate(zip(points, radii)):
        tang = (
            (points[idx + 1] - pt).normalized()
            if idx < len(points) - 1
            else (pt - points[idx - 1]).normalized()
        )
        # Keep a consistent twist-free frame along the whole chain
        if use_vertical_frame and abs(tang.y) < 0.92:
            ref = Vector((0.0, 1.0, 0.0))
            u_ax = ref.cross(tang).normalized()
            v_ax = tang.cross(u_ax).normalized()
        else:
            u_ax, v_ax = _orthonormal_frame(tang)

        # Compute buttress fluting envelope around the ground line (Z = 0)
        flute_amp = 0.0
        flare_scale = 1.0
        if root_lobes > 0:
            # Strongest root buttress flare around Z = -0.35..+0.45 m, tapering smoothly above & below
            if pt.z >= 0.0:
                collar = 1.0 - smoothstep(0.0, 1.45, pt.z)
                flare_scale = 1.0 + 0.16 * collar
                flute_amp = 0.28 * collar
            else:
                deep = smoothstep(0.0, -max(root_depth_m, 0.5), pt.z)
                flare_scale = lerp(1.16, 1.02, deep)
                flute_amp = lerp(0.28, 0.14, deep)

        ring = []
        for si in range(sides):
            ang = (si / sides) * math.tau
            r = rad * flare_scale
            if root_lobes > 0 and flute_amp > 1e-4:
                lobe = 0.5 + 0.5 * math.cos(ang * root_lobes + lobe_phase)
                r *= 1.0 + flute_amp * (lobe * 1.45 - 0.35)
            r *= 0.96 + 0.08 * hash2(idx, si, seed + 11.0)
            p = pt + (u_ax * math.cos(ang) + v_ax * math.sin(ang)) * r
            if flatten_bottom_z is not None and idx == 0:
                p.z = flatten_bottom_z
            ring.append(bm.verts.new(p))
        rings.append(ring)

    dist_acc = 0.0
    n_segs = max(len(rings) - 1, 1)
    for idx in range(len(rings) - 1):
        seg_len = (points[idx + 1] - points[idx]).length
        v0 = uv_v_offset + dist_acc * 0.55
        dist_acc += seg_len
        v1 = uv_v_offset + dist_acc * 0.55
        f0 = idx / n_segs
        f1 = (idx + 1) / n_segs
        c0 = _bark_ao_color(points[idx].z, root_depth_m, col_start, col_end, f0, bark_style=bark_style)
        c1 = _bark_ao_color(points[idx + 1].z, root_depth_m, col_start, col_end, f1, bark_style=bark_style)
        mid_pt = (points[idx] + points[idx + 1]) * 0.5

        for si in range(sides):
            sj = (si + 1) % sides
            va, vb, vc, vd = rings[idx][si], rings[idx][sj], rings[idx + 1][sj], rings[idx + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid_pt,
                0,
                uv_layer,
                col_layer,
                ((si / sides, v0), ((si + 1) / sides, v0), ((si + 1) / sides, v1), (si / sides, v1)),
                (c0, c0, c1, c1),
            )

    # Clean flat bottom cap (for buried roots or closed branch bases)
    if cap_bottom:
        start_dir = (points[1] - points[0]).normalized()
        bot_out = Vector((0.0, 0.0, -1.0)) if flatten_bottom_z is not None else -start_dir
        center_z = flatten_bottom_z if flatten_bottom_z is not None else points[0].z
        bot_center = Vector((points[0].x, points[0].y, center_z))
        if flatten_bottom_z is None:
            bot_center -= start_dir * (radii[0] * 0.25)
        cap_b = bm.verts.new(bot_center)
        c_bot = _bark_ao_color(center_z, root_depth_m, col_start, col_end, 0.0, bark_style=bark_style)
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm,
                (rings[0][sj], rings[0][si], cap_b),
                bot_out,
                0,
                uv_layer,
                col_layer,
                ((si / sides, uv_v_offset), ((si + 1) / sides, uv_v_offset), (0.5, uv_v_offset)),
                (c_bot, c_bot, c_bot),
            )

    # Cap top end inside the crown
    if cap_top:
        end_dir = (points[-1] - points[-2]).normalized()
        cap_v = bm.verts.new(points[-1] + end_dir * (radii[-1] * 0.42))
        c_end = _bark_ao_color(points[-1].z, root_depth_m, col_start, col_end, 1.0, bark_style=bark_style)
        v_top = uv_v_offset + dist_acc * 0.55
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm,
                (rings[-1][si], rings[-1][sj], cap_v),
                end_dir,
                0,
                uv_layer,
                col_layer,
                ((si / sides, v_top), ((si + 1) / sides, v_top), (0.5, v_top + 0.15)),
                (c_end, c_end, c_end),
            )


def _add_root_buttresses(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    n_roots: int,
    lobe_phase: float,
    base_radius: float,
    root_depth_m: float,
    seed: float,
    bark_style: str = "default",
    reach_scale: float = 1.0,
    top_z_scale: float = 1.0,
) -> None:
    """Sculpt 5-6 tight, muscular flared root buttresses hugging the trunk deep underground."""
    for ri in range(n_roots):
        ang = (ri / n_roots) * math.tau - lobe_phase + (hash1(seed + ri * 7.3, 4.1) - 0.5) * 0.14
        dir_xy = Vector((math.cos(ang), math.sin(ang), 0.0))
        # Hug the trunk collar closely so buttresses form a solid unified flared base (no gaps!)
        reach = base_radius * lerp(1.10, 1.32, hash1(seed + ri * 11.7, 5.9)) * reach_scale
        top_z = lerp(0.68, 0.96, hash1(seed + ri * 13.1, 6.3)) * top_z_scale
        bot_reach = reach * lerp(0.76, 0.88, hash1(seed + ri * 17.9, 7.1))

        # Order from buried tip (-root_depth_m) up into the trunk so UV v flows continuously upward
        pts = [
            dir_xy * bot_reach + Vector((0.0, 0.0, -root_depth_m)),
            dir_xy * (reach * 0.92) + Vector((0.0, 0.0, -root_depth_m * 0.48)),
            dir_xy * reach + Vector((0.0, 0.0, 0.02)),
            dir_xy * (reach * 0.54) + Vector((0.0, 0.0, top_z * 0.50)),
            dir_xy * (base_radius * 0.18) + Vector((0.0, 0.0, top_z)),
        ]
        r_collar = base_radius * lerp(0.46, 0.54, hash1(seed + ri * 19.3, 8.7))
        rads = [
            r_collar * 0.78,
            r_collar * 0.94,
            r_collar * 1.00,
            r_collar * 0.78,
            r_collar * 0.44,
        ]
        _add_tube_chain(
            bm,
            uv_layer,
            col_layer,
            points=pts,
            radii=rads,
            sides=5,
            seed=seed + 53.0 * (ri + 1),
            col_start=0.80,
            col_end=0.77,
            root_lobes=0,
            root_depth_m=root_depth_m,
            flatten_bottom_z=-root_depth_m,
            cap_bottom=True,
            cap_top=True,
            uv_v_offset=0.12 * ri,
            bark_style=bark_style,
        )


def _add_cleaved_crown_puff(
    bm_out: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radii: tuple[float, float, float],
    crown_center_xy: tuple[float, float],
    crown_max_r: float,
    tree_z_range: tuple[float, float],
    puff_tone: float,
    warm_shift: float,
    seed: float,
    leaf_palette: str = "alpine_emerald",
) -> None:
    """Sculpt one lush, organic multi-faceted broadleaf leaf cushion (~115-155 tris).

    Starts from a subdivisions=2 icosphere (80 tris), shapes it into an asymmetric
    oblate leaf pad (slightly flattened underside, broad sunlit shoulders, gentle
    low-frequency 3D organic lobes), and carves purposeful graphic travel-poster
    cleavage planes so clusters read as crisp handcrafted foliage cushions rather
    than smooth balls or noisy blobs.
    """
    rx, ry, rz = radii
    bm_tmp = bmesh.new()
    bmesh.ops.create_icosphere(bm_tmp, subdivisions=2, radius=1.0)

    # Low-frequency 3D organic sculpting (smooth leaf cushion lobes, zero spiky noise)
    p1 = hash1(seed, 1.3) * math.tau
    p2 = hash1(seed, 2.7) * math.tau
    p3 = hash1(seed, 3.9) * math.tau
    p4 = hash1(seed, 4.5) * math.tau
    p5 = hash1(seed, 6.1) * math.tau
    for v in bm_tmp.verts:
        x, y, z = v.co.x, v.co.y, v.co.z
        ang = math.atan2(y, x)
        # Asymmetric horizontal leaf-bough lobes
        lobe = (
            1.0
            + 0.11 * math.sin(ang * 2.0 + p1)
            + 0.08 * math.cos(ang * 3.0 + p2)
            + 0.04 * math.sin(ang * 4.0 + p3)
        )
        # Gentle 3D billowing cushion undulation
        wave3d = 1.0 + 0.06 * math.sin(x * 2.4 + p4) * math.cos(y * 2.3 + p5) + 0.04 * math.cos(z * 2.7 + p2)
        # Broaden lower-mid shoulder & slightly flatten underside like real broadleaf bough pads
        shoulder = 1.0 + 0.12 * math.exp(-((z + 0.16) / 0.46) ** 2)
        z_shaped = z * (0.76 if z < 0.0 else 1.02)
        v.co = Vector((
            x * rx * lobe * shoulder * wave3d,
            y * ry * lobe * shoulder * wave3d,
            z_shaped * rz * wave3d,
        ))

    # Crisp travel-poster cleavage planes: gently flattened tilted underside shelf,
    # broad sunlit roof plane, and 3 perimeter bevel planes (bold graphic facets, zero slivers).
    planes: list[tuple[Vector, float]] = [
        # Gently flattened, organically tilted underside shelf
        (
            Vector(((hash1(seed, 5.1) - 0.5) * 0.34, (hash1(seed, 5.7) - 0.5) * 0.34, -1.0)).normalized(),
            rz * lerp(0.66, 0.74, hash1(seed, 6.8)),
        ),
        # Primary sunlit upper-crown roof facet
        (
            Vector((lerp(0.18, 0.34, hash1(seed, 7.1)), lerp(0.10, 0.24, hash1(seed, 7.4)), 0.94)).normalized(),
            rz * lerp(0.86, 0.93, hash1(seed, 7.7)),
        ),
    ]
    n_side_cuts = 3
    base_yaw = hash1(seed, 7.9) * math.tau
    for ci in range(n_side_cuts):
        a = base_yaw + (ci / n_side_cuts) * math.tau + (hash1(seed + ci * 9.1, 8.3) - 0.5) * 0.45
        elev = lerp(-0.10, 0.42, hash1(seed + ci * 13.7, 9.1))
        n_vec = Vector((math.cos(a) * math.cos(elev), math.sin(a) * math.cos(elev), math.sin(elev))).normalized()
        eff_r = math.sqrt((n_vec.x * rx) ** 2 + (n_vec.y * ry) ** 2 + (n_vec.z * rz) ** 2)
        cut_d = eff_r * lerp(0.86, 0.94, hash1(seed + ci * 17.3, 10.7))
        planes.append((n_vec, cut_d))

    for n_vec, cut_d in planes:
        geom = bm_tmp.verts[:] + bm_tmp.edges[:] + bm_tmp.faces[:]
        ret = bmesh.ops.bisect_plane(
            bm_tmp,
            geom=geom,
            plane_co=n_vec * cut_d,
            plane_no=n_vec,
            clear_outer=True,
            clear_inner=False,
        )
        cut_edges = [e for e in ret["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        if cut_edges:
            bmesh.ops.contextual_create(bm_tmp, geom=cut_edges)

    merge_dist = min(0.055, min(rx, ry, rz) * 0.048)
    bmesh.ops.remove_doubles(bm_tmp, verts=bm_tmp.verts[:], dist=merge_dist)
    bmesh.ops.triangulate(bm_tmp, faces=bm_tmp.faces[:], quad_method="BEAUTY", ngon_method="BEAUTY")
    bmesh.ops.recalc_face_normals(bm_tmp, faces=bm_tmp.faces[:])

    # Copy sculpted puff into main tree bmesh with flat shading, clean UVs, and rich COLOR_0 gradient
    vert_map: dict[bmesh.types.BMVert, bmesh.types.BMVert] = {}
    for v in bm_tmp.verts:
        vert_map[v] = bm_out.verts.new(v.co + center)

    z0, z1 = tree_z_range
    cx, cy = crown_center_xy
    for f in bm_tmp.faces:
        if len(f.verts) < 3:
            continue
        fn = f.normal.normalized()
        new_verts = tuple(vert_map[v] for v in f.verts)
        uvs = []
        cols = []
        for v in f.verts:
            wp = v.co + center
            # Continuous seam-free planar/spherical UVs inside [0.06..0.94]
            u_ang = (math.atan2(v.co.y, v.co.x) / math.tau + 0.5) * 0.88 + 0.06
            v_h = clamp01((v.co.z / max(rz, 0.1) + 0.9) / 1.8) * 0.88 + 0.06
            uvs.append((u_ang, v_h))

            # Layered vertical + radial + upward-facet + per-cluster lighting depth:
            # - Warm sunlit meadow-lime tops
            # - Rich alpine emerald mid-crown
            # - Cool shaded pine/plum undersides (never crushed black, sRGB >= 0.58)
            global_h = clamp01((wp.z - z0) / max(z1 - z0, 0.1))
            local_h = clamp01((v.co.z / max(rz, 0.1) + 0.72) / 1.58)
            up_bias = clamp01((fn.z + 0.85) / 1.85)
            radial_out = clamp01(math.hypot(wp.x - cx, wp.y - cy) / max(crown_max_r, 0.5))

            # Sun direction bias (warm sunlight from upper-front-right)
            sun_bias = clamp01(fn.dot(Vector((0.42, -0.32, 0.85)).normalized()) * 0.5 + 0.5)
            light_mix = clamp01(
                0.30 * global_h
                + 0.28 * local_h
                + 0.24 * up_bias
                + 0.10 * radial_out
                + 0.08 * sun_bias
            )
            shade = lerp(0.60, 1.0, light_mix)
            val = shade * puff_tone

            # Cool pine/plum shadow on shaded undersides -> lush emerald mid -> warm meadow-lime top
            warmth = clamp01(0.50 * up_bias + 0.30 * global_h + 0.20 * local_h + warm_shift * 0.38)
            if leaf_palette == "birch_chartreuse":
                # Airy sunlit spring chartreuse / bright birch meadow-green
                val_b = lerp(0.68, 1.0, light_mix) * puff_tone
                r = clamp01(max(0.66, val_b * lerp(0.98, 1.28, warmth)))
                g = clamp01(max(0.70, val_b * lerp(1.00, 1.14, 0.5 * local_h + 0.5 * global_h)))
                b = clamp01(max(0.58, val_b * lerp(0.94, 0.64, warmth)))
            elif leaf_palette == "autumn_maple":
                # Paired with foliage_autumn.png: warm gold-ochre tops -> burnished amber -> cool russet AO
                val_a = lerp(0.64, 1.0, light_mix) * puff_tone
                r = clamp01(max(0.64, val_a * lerp(0.94, 1.06, warmth)))
                g = clamp01(max(0.58, val_a * lerp(0.84, 1.04, warmth)))
                b = clamp01(max(0.58, val_a * lerp(0.96, 0.80, warmth)))
            elif leaf_palette == "heritage_olive":
                # Rich deep-olive / heritage forest-sage with warm sunlit crown facets
                val_o = lerp(0.57, 0.94, light_mix) * puff_tone
                r = clamp01(max(0.58, val_o * lerp(0.80, 1.04, warmth)))
                g = clamp01(max(0.59, val_o * lerp(0.84, 0.94, 0.5 * local_h + 0.5 * global_h)))
                b = clamp01(max(0.59, val_o * lerp(1.06, 0.72, warmth)))
            else:
                r = clamp01(max(0.58, val * lerp(0.86, 1.12, warmth)))
                g = clamp01(max(0.62, val * lerp(0.93, 1.05, 0.5 * local_h + 0.5 * global_h)))
                b = clamp01(max(0.60, val * lerp(1.16, 0.79, warmth)))
            cols.append((r, g, b, 1.0))

        _add_face_outward(
            bm_out,
            new_verts,
            fn,
            1,
            uv_layer,
            col_layer,
            tuple(uvs),
            tuple(cols),
        )

    bm_tmp.free()


BROADLEAF_SPECS = [
    # 1. pp_broadleaf_1: ~7.45 m lush alpine valley maple/linden
    #    - 10-sided fluted sculptural trunk + 5 flared root buttresses buried to Z = -2.00 m
    #    - 5 primary boughs + 5 secondary fork branches reaching into the canopy
    #    - 11 multi-scale sculpted subdivisions=2 leaf cushions
    dict(
        id="pp_broadleaf_1",
        seed=601,
        root_depth_m=2.00,
        trunk_sides=10,
        root_lobes=5,
        trunk=[
            (Vector((0.00, 0.00, -2.00)), 0.33),
            (Vector((0.00, 0.00, -1.25)), 0.35),
            (Vector((0.00, 0.00, -0.50)), 0.37),
            (Vector((0.00, 0.00, 0.00)), 0.34),
            (Vector((0.03, -0.01, 0.55)), 0.27),
            (Vector((0.07, -0.02, 1.25)), 0.23),
            (Vector((0.10, 0.02, 2.05)), 0.20),
            (Vector((0.06, 0.05, 2.85)), 0.17),
        ],
        primary_limbs=[
            # 1. Left wide sweeping bough
            (
                [
                    Vector((0.08, 0.03, 2.40)),
                    Vector((-0.62, -0.24, 3.12)),
                    Vector((-1.36, -0.52, 3.86)),
                    Vector((-1.92, -0.72, 4.38)),
                ],
                [0.145, 0.115, 0.085, 0.054],
            ),
            # 2. Right mid-high spreading bough
            (
                [
                    Vector((0.06, 0.04, 2.62)),
                    Vector((0.72, -0.10, 3.38)),
                    Vector((1.44, -0.20, 4.26)),
                    Vector((1.98, -0.25, 4.96)),
                ],
                [0.140, 0.110, 0.082, 0.052],
            ),
            # 3. Rear lush bough
            (
                [
                    Vector((0.06, 0.05, 2.72)),
                    Vector((0.09, 0.66, 3.55)),
                    Vector((0.14, 1.28, 4.38)),
                    Vector((0.16, 1.62, 5.02)),
                ],
                [0.135, 0.104, 0.078, 0.050],
            ),
            # 4. Front spreading bough
            (
                [
                    Vector((0.07, 0.03, 2.54)),
                    Vector((-0.08, -0.60, 3.34)),
                    Vector((-0.18, -1.20, 4.08)),
                    Vector((-0.24, -1.48, 4.62)),
                ],
                [0.125, 0.096, 0.072, 0.048],
            ),
            # 5. Central sunlit crown leader
            (
                [
                    Vector((0.06, 0.05, 2.80)),
                    Vector((-0.02, 0.07, 3.92)),
                    Vector((-0.10, 0.09, 5.02)),
                    Vector((-0.14, 0.06, 5.88)),
                ],
                [0.140, 0.108, 0.080, 0.052],
            ),
        ],
        secondary_limbs=[
            # 1a. Front-left lower fork off left bough
            (
                [Vector((-0.96, -0.37, 3.48)), Vector((-1.32, -0.98, 3.92)), Vector((-1.54, -1.36, 4.18))],
                [0.084, 0.060, 0.040],
            ),
            # 2a. Upper-right fork off right bough
            (
                [Vector((1.05, -0.15, 3.82)), Vector((1.18, 0.12, 4.68)), Vector((1.24, 0.22, 5.56))],
                [0.082, 0.058, 0.040],
            ),
            # 2b. Front-right lower spur off right bough
            (
                [Vector((0.92, -0.13, 3.66)), Vector((1.28, -0.78, 4.14)), Vector((1.52, -1.18, 4.44))],
                [0.078, 0.056, 0.038],
            ),
            # 3a. Rear-left fork off rear bough
            (
                [Vector((0.11, 0.96, 3.96)), Vector((-0.58, 1.26, 4.60)), Vector((-1.12, 1.44, 5.04))],
                [0.080, 0.056, 0.038],
            ),
            # 5a. Upper-left crown fork off central leader
            (
                [Vector((-0.05, 0.08, 4.38)), Vector((-0.66, 0.18, 5.04)), Vector((-1.12, 0.20, 5.42))],
                [0.084, 0.060, 0.040],
            ),
        ],
        puffs=[
            # (center, (rx, ry, rz), puff_tone, warm_shift)
            # Hero canopy domes (4) — staggered heights for an organic alpine silhouette
            (Vector((-0.14, 0.06, 6.22)), (1.68, 1.56, 1.34), 1.02, 0.38),  # Grand sunlit crown dome
            (Vector((1.22, 0.22, 5.72)), (1.46, 1.36, 1.14), 1.00, 0.28),  # Upper-right sunlit shoulder
            (Vector((-1.14, 0.20, 5.44)), (1.42, 1.34, 1.10), 0.96, -0.14),  # Upper-left lush lobe
            (Vector((0.15, 1.32, 5.38)), (1.44, 1.34, 1.12), 0.93, -0.26),  # Rear-upper crown mass
            # Mid spreading bough cushions (4) — asymmetric stepped lower eaves
            (Vector((-1.95, -0.72, 4.46)), (1.36, 1.24, 0.98), 0.94, -0.18),  # Sweeping lower-left bough pad
            (Vector((2.02, -0.25, 5.04)), (1.38, 1.26, 1.00), 0.98, 0.24),  # Higher right sunlit bough pad
            (Vector((-0.24, -1.44, 4.70)), (1.30, 1.20, 0.96), 0.96, 0.08),  # Front mid bough pad
            (Vector((-1.15, 1.44, 5.06)), (1.26, 1.16, 0.92), 0.91, -0.30),  # Rear-left mid cushion
            # Outer secondary sprig puffs breaking up the silhouette (3) -> 11 clusters total
            (Vector((1.52, -1.20, 4.48)), (1.06, 0.98, 0.80), 0.93, 0.14),  # Front-right lower sprig
            (Vector((-1.54, -1.40, 4.22)), (1.02, 0.94, 0.78), 0.90, -0.22),  # Front-left low accent sprig
            (Vector((0.72, -0.42, 6.32)), (1.02, 0.94, 0.80), 1.03, 0.42),  # High-right sunlit crest tuft
        ],
    ),
    # 2. pp_broadleaf_2: ~8.60 m tall wind-sculpted alpine valley beech/oak
    #    - 12-sided fluted sculptural trunk + 6 flared root buttresses buried to Z = -2.40 m
    #    - 5 primary boughs + 6 secondary fork branches framing open negative space
    #    - 13 multi-scale sculpted subdivisions=2 leaf cushions
    dict(
        id="pp_broadleaf_2",
        seed=709,
        root_depth_m=2.40,
        trunk_sides=12,
        root_lobes=6,
        trunk=[
            (Vector((0.00, 0.00, -2.40)), 0.37),
            (Vector((0.00, 0.00, -1.55)), 0.39),
            (Vector((0.00, 0.00, -0.65)), 0.42),
            (Vector((0.00, 0.00, 0.00)), 0.38),
            (Vector((-0.04, 0.03, 0.65)), 0.30),
            (Vector((-0.10, 0.07, 1.50)), 0.25),
            (Vector((-0.13, 0.09, 2.40)), 0.215),
            (Vector((-0.06, 0.06, 3.32)), 0.185),
        ],
        primary_limbs=[
            # 1. Wide left counterweight bough
            (
                [
                    Vector((-0.10, 0.07, 2.88)),
                    Vector((-0.86, -0.24, 3.64)),
                    Vector((-1.64, -0.54, 4.38)),
                    Vector((-2.26, -0.76, 4.88)),
                ],
                [0.155, 0.120, 0.088, 0.056],
            ),
            # 2. High right dominant bough
            (
                [
                    Vector((-0.06, 0.06, 3.18)),
                    Vector((0.78, 0.28, 4.16)),
                    Vector((1.58, 0.54, 5.18)),
                    Vector((2.24, 0.76, 5.90)),
                ],
                [0.150, 0.116, 0.086, 0.055],
            ),
            # 3. Front-right lower spreading bough
            (
                [
                    Vector((-0.07, 0.06, 3.08)),
                    Vector((0.26, -0.68, 4.08)),
                    Vector((0.54, -1.36, 4.92)),
                    Vector((0.72, -1.72, 5.38)),
                ],
                [0.136, 0.102, 0.076, 0.050],
            ),
            # 4. Rear-left spreading bough
            (
                [
                    Vector((-0.06, 0.07, 3.22)),
                    Vector((-0.30, 0.82, 4.22)),
                    Vector((-0.54, 1.52, 5.12)),
                    Vector((-0.70, 1.88, 5.62)),
                ],
                [0.136, 0.102, 0.076, 0.050],
            ),
            # 5. Tall central crown leader
            (
                [
                    Vector((-0.06, 0.06, 3.28)),
                    Vector((-0.15, 0.16, 4.62)),
                    Vector((-0.23, 0.22, 5.92)),
                    Vector((-0.28, 0.20, 6.86)),
                ],
                [0.150, 0.114, 0.084, 0.054],
            ),
        ],
        secondary_limbs=[
            # 1a. Front-left fork off left bough
            (
                [Vector((-1.22, -0.38, 4.00)), Vector((-1.58, -1.08, 4.48)), Vector((-1.84, -1.52, 4.78))],
                [0.086, 0.062, 0.042],
            ),
            # 1b. Upper-left crown fork off left bough
            (
                [Vector((-1.14, -0.36, 3.96)), Vector((-1.32, 0.16, 4.96)), Vector((-1.44, 0.44, 5.92))],
                [0.086, 0.062, 0.042],
            ),
            # 2a. Front-right lower spur off high right bough
            (
                [Vector((1.10, 0.38, 4.62)), Vector((1.58, -0.44, 5.02)), Vector((1.92, -0.92, 5.24))],
                [0.084, 0.060, 0.042],
            ),
            # 2b. Upper-right shoulder fork off high right bough
            (
                [Vector((1.15, 0.40, 4.68)), Vector((1.26, 0.32, 5.72)), Vector((1.34, 0.26, 6.54))],
                [0.088, 0.064, 0.044],
            ),
            # 3a. Front-left dip fork off front-right bough
            (
                [Vector((0.36, -0.96, 4.42)), Vector((-0.22, -1.42, 4.92)), Vector((-0.58, -1.72, 5.22))],
                [0.080, 0.056, 0.040],
            ),
            # 5a. Rear-right upper crown fork off central leader
            (
                [Vector((-0.18, 0.18, 5.20)), Vector((0.46, 0.94, 5.94)), Vector((0.82, 1.38, 6.34))],
                [0.084, 0.060, 0.042],
            ),
        ],
        puffs=[
            # Hero upper canopy masses (4) — tall stepped beech/oak silhouette
            (Vector((-0.28, 0.20, 7.22)), (1.74, 1.64, 1.42), 1.02, 0.40),  # Tall sunlit crown peak
            (Vector((1.34, 0.26, 6.66)), (1.52, 1.42, 1.18), 1.00, 0.30),  # High-right sunlit shoulder
            (Vector((-1.44, 0.44, 6.04)), (1.46, 1.36, 1.12), 0.96, -0.16),  # Upper-left crown lobe
            (Vector((0.82, 1.40, 6.38)), (1.40, 1.32, 1.10), 0.94, -0.24),  # Rear-upper lush dome
            # Mid spreading bough cushions (5) — organic staggered bough heights (no flat shelf!)
            (Vector((2.12, 0.72, 5.96)), (1.42, 1.30, 1.02), 0.99, 0.24),  # High-right sweeping bough
            (Vector((-2.14, -0.72, 4.94)), (1.44, 1.34, 1.04), 0.93, -0.20),  # Lower-left counterweight bough
            (Vector((0.74, -1.72, 5.44)), (1.34, 1.24, 1.00), 0.97, 0.14),  # Front-right mid bough pad
            (Vector((-0.72, 1.88, 5.64)), (1.36, 1.26, 1.00), 0.91, -0.32),  # Rear-left bough pad
            (Vector((1.94, -0.92, 5.26)), (1.24, 1.14, 0.92), 0.95, 0.18),  # Lower-right front pad
            # Outer secondary sprig puffs (4) -> 13 clusters total
            (Vector((-1.86, -1.56, 4.82)), (1.12, 1.04, 0.84), 0.90, -0.24),  # Front-left low outer pad
            (Vector((-0.58, -1.74, 5.26)), (1.06, 0.98, 0.80), 0.94, -0.02),  # Front-center mid sprig
            (Vector((0.46, -0.30, 7.42)), (1.02, 0.94, 0.80), 1.03, 0.44),  # High crest sunlit tuft
            (Vector((-0.18, 1.98, 6.10)), (1.04, 0.96, 0.78), 0.92, -0.26),  # Far-rear outer sprig
        ],
    ),
    # 3. pp_broadleaf_3: ~8.85 m Silver Birch Clump (Multi-Stem Alpine Birch)
    #    - 3 slender diverging curved silver-white birch trunks emerging from a
    #      shared flared mossy root crown buried solidly to Z = -2.10 m
    #    - 6 slender primary limbs + 6 secondary twigs
    #    - 13 airy layered subdivisions=2 sculpted spring-chartreuse leaf cushions
    dict(
        id="pp_broadleaf_3",
        seed=811,
        root_depth_m=2.10,
        trunk_sides=10,
        root_lobes=5,
        bark_style="birch",
        leaf_palette="birch_chartreuse",
        bark_mat_key="birch",
        leaf_mat_key="broadleaf",
        trunk_col=(0.95, 0.90),
        limb_col=(0.92, 0.84),
        sec_col=(0.88, 0.80),
        # Shared flared mossy root crown -> Tall central-rear primary birch stem
        trunk=[
            (Vector((0.00, 0.00, -2.10)), 0.34),
            (Vector((0.00, 0.00, -1.25)), 0.36),
            (Vector((0.00, 0.00, -0.45)), 0.39),
            (Vector((0.00, 0.00, 0.00)), 0.36),
            (Vector((0.04, 0.04, 0.55)), 0.21),
            (Vector((0.10, 0.14, 1.60)), 0.148),
            (Vector((0.18, 0.24, 3.00)), 0.122),
            (Vector((0.22, 0.28, 4.50)), 0.096),
            (Vector((0.16, 0.22, 6.00)), 0.072),
            (Vector((0.08, 0.14, 7.35)), 0.048),
        ],
        # Two sibling diverging curved birch stems fused solidly inside the root crown
        extra_trunks=[
            # Stem 2: Graceful S-curved sweeping left birch stem
            (
                8,
                [
                    Vector((-0.07, 0.02, -0.75)),
                    Vector((-0.18, 0.05, 0.15)),
                    Vector((-0.56, 0.12, 1.25)),
                    Vector((-0.98, 0.18, 2.55)),
                    Vector((-1.24, 0.18, 3.95)),
                    Vector((-1.34, 0.10, 5.30)),
                    Vector((-1.36, 0.02, 6.45)),
                ],
                [0.20, 0.175, 0.138, 0.112, 0.088, 0.064, 0.044],
            ),
            # Stem 3: Slender S-curved arching right-front birch stem
            (
                8,
                [
                    Vector((0.08, -0.05, -0.75)),
                    Vector((0.20, -0.11, 0.15)),
                    Vector((0.56, -0.25, 1.20)),
                    Vector((0.92, -0.40, 2.40)),
                    Vector((1.16, -0.48, 3.65)),
                    Vector((1.28, -0.52, 4.75)),
                    Vector((1.34, -0.50, 5.60)),
                ],
                [0.19, 0.165, 0.128, 0.102, 0.080, 0.058, 0.040],
            ),
        ],
        primary_limbs=[
            # 1. Off Stem 1 going rear-right
            (
                [
                    Vector((0.20, 0.26, 3.85)),
                    Vector((0.68, 0.58, 4.48)),
                    Vector((1.12, 0.86, 5.05)),
                    Vector((1.46, 1.06, 5.55)),
                ],
                [0.095, 0.074, 0.056, 0.038],
            ),
            # 2. Off Stem 1 going high-right
            (
                [
                    Vector((0.19, 0.25, 5.15)),
                    Vector((0.56, 0.14, 5.72)),
                    Vector((0.90, 0.04, 6.22)),
                    Vector((1.16, -0.06, 6.65)),
                ],
                [0.088, 0.068, 0.052, 0.036],
            ),
            # 3. Off Stem 1 going rear-left
            (
                [
                    Vector((0.18, 0.24, 4.40)),
                    Vector((-0.24, 0.68, 5.00)),
                    Vector((-0.60, 1.08, 5.50)),
                    Vector((-0.88, 1.38, 5.92)),
                ],
                [0.090, 0.070, 0.052, 0.036],
            ),
            # 4. Off Stem 2 going far-left cascading bough
            (
                [
                    Vector((-1.12, 0.18, 3.45)),
                    Vector((-1.50, -0.05, 3.96)),
                    Vector((-1.86, -0.26, 4.42)),
                    Vector((-2.12, -0.44, 4.78)),
                ],
                [0.092, 0.072, 0.054, 0.036],
            ),
            # 5. Off Stem 2 going front-left airy limb
            (
                [
                    Vector((-1.26, 0.15, 4.45)),
                    Vector((-1.14, -0.34, 4.92)),
                    Vector((-1.00, -0.78, 5.32)),
                    Vector((-0.88, -1.16, 5.64)),
                ],
                [0.082, 0.062, 0.046, 0.032],
            ),
            # 6. Off Stem 3 going far-right airy bough
            (
                [
                    Vector((1.06, -0.45, 3.25)),
                    Vector((1.44, -0.60, 3.72)),
                    Vector((1.78, -0.74, 4.14)),
                    Vector((2.06, -0.84, 4.48)),
                ],
                [0.084, 0.064, 0.048, 0.034],
            ),
        ],
        secondary_limbs=[
            # 1a. Off Stem 1 high-left crown twig
            (
                [Vector((0.14, 0.20, 6.10)), Vector((-0.42, 0.16, 6.75)), Vector((-0.86, 0.14, 7.22))],
                [0.064, 0.046, 0.030],
            ),
            # 2a. Off Stem 1 front-center twig
            (
                [Vector((0.20, 0.26, 4.75)), Vector((0.04, -0.48, 5.45)), Vector((-0.08, -1.02, 6.00))],
                [0.066, 0.048, 0.032],
            ),
            # 3a. Off Stem 2 rear-left upper twig
            (
                [Vector((-1.26, 0.12, 4.95)), Vector((-1.58, 0.72, 5.55)), Vector((-1.82, 1.12, 6.02))],
                [0.062, 0.044, 0.030],
            ),
            # 4a. Off Stem 3 front-low twig
            (
                [Vector((1.08, -0.46, 3.80)), Vector((0.86, -1.06, 4.32)), Vector((0.68, -1.48, 4.68))],
                [0.060, 0.044, 0.030],
            ),
            # 5a. Off Limb 1 rising into high-right cushion
            (
                [Vector((0.90, 0.72, 4.78)), Vector((1.06, 0.34, 5.72)), Vector((1.16, 0.02, 6.45))],
                [0.056, 0.042, 0.028],
            ),
            # 6a. Off Stem 2 inner fork rising toward central crown
            (
                [Vector((-1.20, 0.14, 4.60)), Vector((-0.96, 0.14, 5.75)), Vector((-0.82, 0.14, 6.85))],
                [0.058, 0.042, 0.028],
            ),
        ],
        puffs=[
            # 13 airy, layered spring-chartreuse birch leaf cushions
            (Vector((0.08, 0.14, 7.64)), (1.36, 1.28, 1.20), 1.03, 0.42),  # 1. Sunlit birch crown spire
            (Vector((-0.88, 0.14, 7.30)), (1.18, 1.10, 0.96), 1.01, 0.24),  # 2. High-left airy crest
            (Vector((1.18, -0.06, 6.74)), (1.24, 1.14, 0.98), 1.02, 0.36),  # 3. High-right sunlit cushion
            (Vector((-1.38, 0.02, 6.56)), (1.28, 1.18, 1.02), 0.98, 0.12),  # 4. Left-stem main dome
            (Vector((1.48, 1.08, 5.66)), (1.22, 1.14, 0.96), 0.95, -0.14),  # 5. Rear-right layered dome
            (Vector((-0.88, 1.40, 6.00)), (1.20, 1.12, 0.94), 0.94, -0.18),  # 6. Rear-left mid-high dome
            (Vector((-0.08, -1.04, 6.08)), (1.16, 1.08, 0.92), 1.00, 0.22),  # 7. Front-center airy pad
            (Vector((1.38, -0.50, 5.70)), (1.24, 1.14, 0.96), 1.01, 0.30),  # 8. Right-stem main dome
            (Vector((-2.14, -0.44, 4.86)), (1.18, 1.08, 0.88), 0.95, -0.08),  # 9. Far-left cascading pad
            (Vector((-0.88, -1.18, 5.70)), (1.04, 0.96, 0.82), 0.98, 0.14),  # 10. Front-left mid sprig
            (Vector((-1.82, 1.14, 6.08)), (1.06, 0.98, 0.84), 0.93, -0.20),  # 11. Rear-left outer sprig
            (Vector((2.08, -0.84, 4.54)), (1.14, 1.04, 0.86), 0.99, 0.24),  # 12. Far-right lower pad
            (Vector((0.68, -1.50, 4.74)), (1.00, 0.92, 0.78), 0.97, 0.16),  # 13. Front-right lower accent
        ],
    ),
    # 4. pp_broadleaf_4: ~8.15 m Autumn Amber Mountain Maple / Chestnut
    #    - Sturdy gnarled 12-sided dark oak-brown trunk + 5 root buttresses buried to Z = -2.20 m
    #    - 5 thick spreading primary limbs + 6 secondary twigs
    #    - 14 lush overlapping subdivisions=2 leaf cushions in sunlit gold-ochre,
    #      burnished amber, and deep terracotta-russet underside AO (foliage_autumn.png)
    dict(
        id="pp_broadleaf_4",
        seed=919,
        root_depth_m=2.20,
        trunk_sides=12,
        root_lobes=5,
        bark_style="maple",
        leaf_palette="autumn_maple",
        bark_mat_key="bark",
        leaf_mat_key="autumn",
        trunk=[
            (Vector((0.00, 0.00, -2.20)), 0.36),
            (Vector((0.00, 0.00, -1.40)), 0.38),
            (Vector((0.00, 0.00, -0.55)), 0.41),
            (Vector((0.00, 0.00, 0.00)), 0.37),
            (Vector((0.06, -0.03, 0.62)), 0.30),
            (Vector((0.14, -0.06, 1.38)), 0.255),
            (Vector((0.08, -0.02, 2.20)), 0.225),
            (Vector((-0.04, 0.03, 2.98)), 0.195),
        ],
        primary_limbs=[
            # 1. Left sweeping maple bough
            (
                [
                    Vector((-0.01, 0.01, 2.62)),
                    Vector((-0.78, -0.22, 3.36)),
                    Vector((-1.56, -0.44, 4.08)),
                    Vector((-2.18, -0.60, 4.56)),
                ],
                [0.155, 0.120, 0.088, 0.056],
            ),
            # 2. Right sweeping sunlit bough
            (
                [
                    Vector((-0.03, 0.02, 2.74)),
                    Vector((0.74, 0.14, 3.52)),
                    Vector((1.52, 0.28, 4.34)),
                    Vector((2.14, 0.38, 4.94)),
                ],
                [0.152, 0.118, 0.086, 0.055],
            ),
            # 3. Front-left low lantern bough
            (
                [
                    Vector((0.02, -0.01, 2.52)),
                    Vector((-0.28, -0.76, 3.28)),
                    Vector((-0.54, -1.44, 3.96)),
                    Vector((-0.72, -1.84, 4.40)),
                ],
                [0.138, 0.104, 0.076, 0.050],
            ),
            # 4. Rear spreading bough
            (
                [
                    Vector((-0.04, 0.03, 2.86)),
                    Vector((0.14, 0.78, 3.74)),
                    Vector((0.30, 1.48, 4.58)),
                    Vector((0.42, 1.88, 5.12)),
                ],
                [0.140, 0.106, 0.078, 0.050],
            ),
            # 5. Strong central maple crown leader
            (
                [
                    Vector((-0.04, 0.03, 2.94)),
                    Vector((-0.12, 0.06, 4.22)),
                    Vector((-0.04, 0.08, 5.45)),
                    Vector((0.04, 0.05, 6.46)),
                ],
                [0.152, 0.116, 0.086, 0.056],
            ),
        ],
        secondary_limbs=[
            # 1a. Off Limb 1 upper-left shoulder
            (
                [Vector((-1.14, -0.32, 3.72)), Vector((-1.34, 0.28, 4.62)), Vector((-1.46, 0.62, 5.46))],
                [0.088, 0.064, 0.042],
            ),
            # 1b. Off Limb 1 front-left sprig
            (
                [Vector((-1.08, -0.30, 3.66)), Vector((-1.52, -0.96, 4.02)), Vector((-1.82, -1.38, 4.26))],
                [0.084, 0.060, 0.040],
            ),
            # 2a. Off Limb 2 upper-right dome
            (
                [Vector((1.12, 0.21, 3.94)), Vector((1.28, 0.04, 4.96)), Vector((1.36, -0.08, 5.84))],
                [0.090, 0.064, 0.042],
            ),
            # 2b. Off Limb 2 front-right bough
            (
                [Vector((1.02, 0.19, 3.82)), Vector((1.42, -0.62, 4.26)), Vector((1.74, -1.16, 4.56))],
                [0.084, 0.060, 0.040],
            ),
            # 4a. Off Limb 4 rear-left shoulder
            (
                [Vector((0.22, 1.12, 4.16)), Vector((-0.48, 1.46, 4.82)), Vector((-1.04, 1.66, 5.26))],
                [0.084, 0.060, 0.040],
            ),
            # 5a. Off Leader 5 upper-front-left crown
            (
                [Vector((-0.08, 0.07, 4.78)), Vector((-0.64, -0.58, 5.48)), Vector((-0.98, -0.98, 5.88))],
                [0.088, 0.062, 0.042],
            ),
        ],
        puffs=[
            # 14 lush overlapping autumn amber / gold-ochre / terracotta-russet cushions
            (Vector((0.04, 0.05, 6.76)), (1.76, 1.66, 1.38), 1.03, 0.44),  # 1. Grand sunlit golden crown dome
            (Vector((0.76, -0.36, 6.96)), (1.06, 0.98, 0.82), 1.04, 0.48),  # 2. Sunlit gold crest tuft
            (Vector((1.36, -0.08, 5.96)), (1.50, 1.40, 1.16), 1.01, 0.34),  # 3. Upper-right golden-amber shoulder
            (Vector((-1.46, 0.62, 5.56)), (1.46, 1.36, 1.12), 0.96, -0.08),  # 4. Upper-left burnished amber dome
            (Vector((-0.98, -0.98, 5.96)), (1.36, 1.26, 1.04), 0.99, 0.22),  # 5. Upper-front-left amber dome
            (Vector((0.42, 1.88, 5.22)), (1.44, 1.34, 1.10), 0.93, -0.24),  # 6. Rear-upper deep amber mass
            (Vector((2.16, 0.38, 5.02)), (1.42, 1.30, 1.02), 1.00, 0.28),  # 7. Far-right sunlit lantern bough
            (Vector((-2.20, -0.60, 4.62)), (1.42, 1.32, 1.00), 0.94, -0.16),  # 8. Far-left copper-amber bough
            (Vector((1.76, -1.16, 4.62)), (1.28, 1.18, 0.94), 0.97, 0.16),  # 9. Front-right mid bough pad
            (Vector((-0.72, -1.84, 4.46)), (1.30, 1.20, 0.94), 0.95, 0.04),  # 10. Front-left low lantern pad
            (Vector((-1.04, 1.66, 5.30)), (1.26, 1.16, 0.92), 0.91, -0.30),  # 11. Rear-left russet cushion
            (Vector((-1.82, -1.38, 4.30)), (1.06, 0.98, 0.80), 0.92, -0.18),  # 12. Front-left outer sprig
            (Vector((0.74, -1.62, 5.18)), (1.12, 1.04, 0.86), 0.99, 0.24),  # 13. Front-right sunlit accent pad
            (Vector((1.46, 1.48, 5.44)), (1.18, 1.08, 0.88), 0.95, -0.10),  # 14. Rear-right outer shoulder
        ],
    ),
    # 5. pp_broadleaf_5: ~10.4 m Towering Ancient Spreading Oak / Elm (~9.1 m wide canopy)
    #    - Massive 12-sided fluted trunk + 6 deep gnarled buttress roots buried to Z = -2.50 m
    #    - 6 wide cantilevered horizontal boughs + 8 visible secondary forks
    #    - 16 overlapping multi-scale subdivisions=2 heritage olive-sage leaf cushions
    dict(
        id="pp_broadleaf_5",
        seed=1031,
        root_depth_m=2.50,
        trunk_sides=12,
        root_lobes=6,
        bark_style="oak",
        leaf_palette="heritage_olive",
        bark_mat_key="bark",
        leaf_mat_key="broadleaf",
        root_reach_scale=1.18,
        root_top_z_scale=1.22,
        trunk=[
            (Vector((0.00, 0.00, -2.50)), 0.47),
            (Vector((0.00, 0.00, -1.60)), 0.50),
            (Vector((0.00, 0.00, -0.68)), 0.54),
            (Vector((0.00, 0.00, 0.00)), 0.49),
            (Vector((-0.04, 0.02, 0.78)), 0.39),
            (Vector((-0.10, 0.05, 1.78)), 0.33),
            (Vector((-0.12, 0.06, 2.82)), 0.29),
            (Vector((-0.06, 0.04, 3.88)), 0.25),
        ],
        primary_limbs=[
            # 1. Massive left cantilevered horizontal bough
            (
                [
                    Vector((-0.10, 0.05, 3.36)),
                    Vector((-1.18, -0.18, 3.96)),
                    Vector((-2.28, -0.34, 4.44)),
                    Vector((-3.16, -0.46, 4.84)),
                ],
                [0.215, 0.165, 0.118, 0.074],
            ),
            # 2. Massive right high spreading bough
            (
                [
                    Vector((-0.06, 0.04, 3.58)),
                    Vector((1.16, 0.24, 4.38)),
                    Vector((2.26, 0.44, 5.14)),
                    Vector((3.14, 0.60, 5.68)),
                ],
                [0.210, 0.160, 0.116, 0.072],
            ),
            # 3. Wide front-right spreading bough
            (
                [
                    Vector((-0.07, 0.04, 3.45)),
                    Vector((0.58, -1.04, 4.38)),
                    Vector((1.18, -2.02, 5.14)),
                    Vector((1.58, -2.62, 5.56)),
                ],
                [0.175, 0.132, 0.096, 0.062],
            ),
            # 4. Wide front-left spreading bough
            (
                [
                    Vector((-0.09, 0.05, 3.40)),
                    Vector((-0.72, -1.02, 4.22)),
                    Vector((-1.38, -1.96, 4.86)),
                    Vector((-1.82, -2.48, 5.20)),
                ],
                [0.170, 0.128, 0.092, 0.060],
            ),
            # 5. Wide rear cathedral bough
            (
                [
                    Vector((-0.06, 0.05, 3.68)),
                    Vector((-0.42, 1.14, 4.72)),
                    Vector((-0.82, 2.18, 5.66)),
                    Vector((-1.08, 2.74, 6.22)),
                ],
                [0.180, 0.136, 0.098, 0.062],
            ),
            # 6. Majestic central oak crown leader
            (
                [
                    Vector((-0.06, 0.04, 3.82)),
                    Vector((0.04, 0.14, 5.45)),
                    Vector((0.08, 0.20, 7.05)),
                    Vector((0.02, 0.16, 8.48)),
                ],
                [0.200, 0.152, 0.110, 0.070],
            ),
        ],
        secondary_limbs=[
            # 1a. Off Left bough 1 upward left dome
            (
                [Vector((-1.56, -0.25, 4.28)), Vector((-1.88, 0.28, 5.52)), Vector((-2.10, 0.62, 6.58))],
                [0.115, 0.080, 0.048],
            ),
            # 1b. Off Left bough 1 rear-left outer arm
            (
                [Vector((-1.74, -0.28, 4.40)), Vector((-2.34, 0.72, 4.98)), Vector((-2.78, 1.38, 5.38))],
                [0.105, 0.074, 0.045],
            ),
            # 2a. Off Right bough 2 upward right dome
            (
                [Vector((1.52, 0.34, 4.82)), Vector((1.78, 0.16, 6.18)), Vector((1.96, 0.04, 7.38))],
                [0.118, 0.082, 0.048],
            ),
            # 2b. Off Right bough 2 front-right cantilevered spur
            (
                [Vector((1.62, 0.36, 4.90)), Vector((2.32, -0.78, 5.26)), Vector((2.78, -1.48, 5.52))],
                [0.108, 0.076, 0.046],
            ),
            # 3a. Off Front-right bough 3 center-front arch
            (
                [Vector((0.86, -1.52, 4.76)), Vector((0.24, -2.08, 5.58)), Vector((-0.18, -2.38, 6.18))],
                [0.102, 0.072, 0.044],
            ),
            # 5a. Off Rear bough 5 rear-right spreading arm
            (
                [Vector((-0.56, 1.56, 5.12)), Vector((0.48, 2.02, 5.96)), Vector((1.28, 2.28, 6.54))],
                [0.108, 0.076, 0.046],
            ),
            # 6a. Off Central leader 6 high-left oak dome
            (
                [Vector((0.05, 0.16, 6.12)), Vector((-0.86, 0.28, 7.12)), Vector((-1.42, 0.34, 7.82))],
                [0.116, 0.080, 0.048],
            ),
            # 6b. Off Central leader 6 high-rear-right oak dome
            (
                [Vector((0.07, 0.18, 6.55)), Vector((0.86, 1.02, 7.42)), Vector((1.36, 1.48, 7.96))],
                [0.112, 0.078, 0.046],
            ),
        ],
        puffs=[
            # 16 overlapping multi-scale heritage olive-sage ancient oak cushions (~9.4 m wide x ~10.4 m tall)
            # Broad, stately spreading crown domes (4)
            (Vector((0.02, 0.16, 9.02)), (2.18, 2.02, 1.40), 1.02, 0.44),  # 1. Towering sunlit oak crown
            (Vector((1.24, -0.34, 8.76)), (1.42, 1.30, 0.94), 1.03, 0.48),  # 2. High-right sunlit crest tuft
            (Vector((-1.58, 0.34, 8.06)), (1.84, 1.70, 1.24), 0.97, -0.10),  # 3. High-left heritage dome
            (Vector((1.48, 1.48, 8.12)), (1.74, 1.62, 1.18), 0.95, -0.18),  # 4. High-rear-right dome
            # Upper-mid broad shoulders (4)
            (Vector((2.14, 0.04, 7.42)), (1.82, 1.68, 1.18), 1.00, 0.32),  # 5. Upper-right sunlit shoulder
            (Vector((-2.28, 0.62, 6.66)), (1.76, 1.62, 1.16), 0.95, -0.16),  # 6. Upper-left shoulder
            (Vector((1.34, 2.28, 6.64)), (1.64, 1.50, 1.12), 0.92, -0.28),  # 7. Rear-right broad cushion
            (Vector((-0.18, -2.38, 6.26)), (1.58, 1.44, 1.06), 0.98, 0.14),  # 8. Front-center elevated cushion
            # Wide cantilevered outer bough pads (6)
            (Vector((-3.20, -0.46, 4.94)), (1.60, 1.46, 1.02), 0.93, -0.20),  # 9. Far-left cantilevered pad
            (Vector((3.18, 0.60, 5.78)), (1.60, 1.46, 1.02), 0.99, 0.26),  # 10. Far-right cantilevered pad
            (Vector((2.86, -1.48, 5.54)), (1.46, 1.34, 0.98), 0.97, 0.20),  # 11. Front-right outer pad
            (Vector((-2.86, 1.38, 5.38)), (1.48, 1.36, 0.98), 0.91, -0.30),  # 12. Rear-left outer pad
            (Vector((1.62, -2.62, 5.62)), (1.48, 1.36, 0.98), 0.98, 0.18),  # 13. Front-right spreading pad
            (Vector((-1.86, -2.48, 5.24)), (1.46, 1.34, 0.96), 0.93, -0.14),  # 14. Front-left spreading pad
            # Rear & mid-front cathedral framing cushions (2)
            (Vector((-1.08, 2.74, 6.30)), (1.54, 1.42, 1.04), 0.91, -0.32),  # 15. Far-rear cathedral pad
            (Vector((-1.32, -1.48, 6.70)), (1.40, 1.28, 0.96), 0.96, 0.04),  # 16. Mid-front-left connecting brow
        ],
    ),
]


def build_broadleaf(
    spec: dict,
    bark_mat: bpy.types.Material,
    leaf_mat: bpy.types.Material,
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(spec["id"])
    obj = bpy.data.objects.new(spec["id"], mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(bark_mat)
    obj.data.materials.append(leaf_mat)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")
    seed = spec["seed"]
    root_depth_m = spec["root_depth_m"]
    lobe_phase = hash1(seed, 3.3) * math.tau
    bark_style = spec.get("bark_style", "default")
    leaf_palette = spec.get("leaf_palette", "alpine_emerald")
    trunk_col_start, trunk_col_end = spec.get("trunk_col", (0.83, 0.73))
    limb_col_start, limb_col_end = spec.get("limb_col", (0.78, 0.70))
    sec_col_start, sec_col_end = spec.get("sec_col", (0.75, 0.68))

    # 1. Detailed sculptural 10-12-sided fluted trunk extending solidly down to -root_depth_m
    t_pts = [p for p, _ in spec["trunk"]]
    t_rads = [r for _, r in spec["trunk"]]
    _add_tube_chain(
        bm,
        uv_layer,
        col_layer,
        t_pts,
        t_rads,
        sides=spec["trunk_sides"],
        seed=seed,
        col_start=trunk_col_start,
        col_end=trunk_col_end,
        root_lobes=spec["root_lobes"],
        lobe_phase=lobe_phase,
        root_depth_m=root_depth_m,
        flatten_bottom_z=-root_depth_m,
        cap_bottom=True,
        cap_top=True,
        bark_style=bark_style,
    )

    # 1b. Optional extra diverging stems for multi-stem clumps (e.g. Silver Birch)
    for ei, (e_sides, e_pts, e_rads) in enumerate(spec.get("extra_trunks", [])):
        _add_tube_chain(
            bm,
            uv_layer,
            col_layer,
            e_pts,
            e_rads,
            sides=e_sides,
            seed=seed + 19.0 * (ei + 1),
            col_start=trunk_col_start,
            col_end=trunk_col_end,
            root_lobes=0,
            root_depth_m=root_depth_m,
            cap_bottom=True,
            cap_top=True,
            uv_v_offset=0.41 * (ei + 1),
            bark_style=bark_style,
        )

    # 2. 5-6 flared root buttresses gripping the hillside down to -root_depth_m
    collar_radius = next(r for p, r in spec["trunk"] if abs(p.z) < 0.05)
    _add_root_buttresses(
        bm,
        uv_layer,
        col_layer,
        n_roots=spec["root_lobes"],
        lobe_phase=lobe_phase,
        base_radius=collar_radius,
        root_depth_m=root_depth_m,
        seed=seed + 29.0,
        bark_style=bark_style,
        reach_scale=spec.get("root_reach_scale", 1.0),
        top_z_scale=spec.get("root_top_z_scale", 1.0),
    )

    # 3. Primary spreading fork boughs
    for li, (l_pts, l_rads) in enumerate(spec["primary_limbs"]):
        _add_tube_chain(
            bm,
            uv_layer,
            col_layer,
            l_pts,
            l_rads,
            sides=5,
            seed=seed + 37.0 * (li + 1),
            col_start=limb_col_start,
            col_end=limb_col_end,
            cap_bottom=True,
            cap_top=True,
            uv_v_offset=0.25 * li,
            bark_style=bark_style,
        )

    # 4. Secondary fork branches tucking into mid & outer canopy clusters
    for si, (s_pts, s_rads) in enumerate(spec["secondary_limbs"]):
        _add_tube_chain(
            bm,
            uv_layer,
            col_layer,
            s_pts,
            s_rads,
            sides=4,
            seed=seed + 71.0 * (si + 1),
            col_start=sec_col_start,
            col_end=sec_col_end,
            cap_bottom=True,
            cap_top=True,
            uv_v_offset=0.35 * si,
            bark_style=bark_style,
        )

    # 5. Sculpted multi-cluster subdivisions=2 faceted canopy cushions
    puffs = spec["puffs"]
    z_min_c = min(c.z - r[2] for c, r, _, _ in puffs)
    z_max_c = max(c.z + r[2] for c, r, _, _ in puffs)
    cx = sum(c.x for c, _, _, _ in puffs) / len(puffs)
    cy = sum(c.y for c, _, _, _ in puffs) / len(puffs)
    crown_max_r = max(math.hypot(c.x - cx, c.y - cy) + max(r[0], r[1]) for c, r, _, _ in puffs)

    for pi, (center, radii, tone, warm_shift) in enumerate(puffs):
        _add_cleaved_crown_puff(
            bm,
            uv_layer,
            col_layer,
            center=center,
            radii=radii,
            crown_center_xy=(cx, cy),
            crown_max_r=crown_max_r,
            tree_z_range=(z_min_c, z_max_c),
            puff_tone=tone,
            warm_shift=warm_shift,
            seed=seed + 101.3 * (pi + 1),
            leaf_palette=leaf_palette,
        )

    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY")
    # Preserve exact Z = 0.0 ground plane (buried roots stay at -root_depth_m)

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# Materials (100% OPAQUE single-sided matte)
# ---------------------------------------------------------------------------


def _make_opaque_mat(name: str, tex_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(tex_path, check_existing=True)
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


# ---------------------------------------------------------------------------
# Export + glTF verification
# ---------------------------------------------------------------------------


def _read_vec3_accessor(doc: dict, blob: bytes, acc_idx: int) -> list[tuple[float, float, float]]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 12)
    return [struct.unpack_from("<3f", blob, start + i * stride) for i in range(acc["count"])]


def _read_indices_accessor(doc: dict, blob: bytes, acc_idx: int) -> list[int]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    ctype = acc["componentType"]
    if ctype == 5123:
        fmt, step = "<H", 2
    elif ctype == 5125:
        fmt, step = "<I", 4
    elif ctype == 5121:
        fmt, step = "<B", 1
    else:
        raise RuntimeError(f"Unsupported index componentType {ctype}")
    stride = bv.get("byteStride", step)
    return [struct.unpack_from(fmt, blob, start + i * stride)[0] for i in range(acc["count"])]


def _lin_to_srgb(c: float) -> float:
    c = clamp01(c)
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def _srgb_to_lin(c: float) -> float:
    c = clamp01(c)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _read_vec2_accessor(doc: dict, blob: bytes, acc_idx: int) -> list[tuple[float, float]]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 8)
    return [struct.unpack_from("<2f", blob, start + i * stride) for i in range(acc["count"])]


def _read_color0_accessor(doc: dict, blob: bytes, acc_idx: int) -> list[tuple[float, float, float]]:
    cacc = doc["accessors"][acc_idx]
    cbv = doc["bufferViews"][cacc["bufferView"]]
    cstart = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
    ctype = cacc["componentType"]
    comps = 4 if cacc["type"] == "VEC4" else 3
    out: list[tuple[float, float, float]] = []
    if ctype == 5123:
        cstride = cbv.get("byteStride", comps * 2)
        for i in range(cacc["count"]):
            vals = struct.unpack_from(f"<{comps}H", blob, cstart + i * cstride)
            out.append((vals[0] / 65535.0, vals[1] / 65535.0, vals[2] / 65535.0))
    elif ctype == 5126:
        cstride = cbv.get("byteStride", comps * 4)
        for i in range(cacc["count"]):
            vals = struct.unpack_from(f"<{comps}f", blob, cstart + i * cstride)
            out.append((vals[0], vals[1], vals[2]))
    elif ctype == 5121:
        cstride = cbv.get("byteStride", comps)
        for i in range(cacc["count"]):
            vals = struct.unpack_from(f"<{comps}B", blob, cstart + i * cstride)
            out.append((vals[0] / 255.0, vals[1] / 255.0, vals[2] / 255.0))
    return out


def inspect_gltf(path: str, expected_min_y: float = 0.0) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    total_tris = 0
    total_verts = 0
    surfaces = []
    materials = []
    c0_min = 1.0
    c0_max = 0.0
    srgb_luma_min = 1.0
    srgb_luma_max = 0.0
    has_c0 = True
    has_c1 = False
    outward_ok = 0
    outward_total = 0

    # Cache loaded texture pixel buffers (in sRGB 0..1) for accurate effective sRGB luma audit
    tex_pixels: dict[str, tuple[int, int, list[float]]] = {}
    base_dir = os.path.dirname(path)
    for img_entry in doc.get("images", []):
        uri = img_entry.get("uri", "")
        if not uri:
            continue
        full_tex = os.path.normpath(os.path.join(base_dir, uri))
        if os.path.isfile(full_tex) and uri not in tex_pixels:
            bimg = bpy.data.images.load(full_tex, check_existing=True)
            w, h = bimg.size[0], bimg.size[1]
            tex_pixels[uri] = (w, h, list(bimg.pixels[:]))

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        if "COLOR_1" in attrs:
            has_c1 = True
        if "COLOR_0" not in attrs:
            has_c0 = False
        positions = _read_vec3_accessor(doc, blob, attrs["POSITION"])
        normals = _read_vec3_accessor(doc, blob, attrs["NORMAL"])
        indices = _read_indices_accessor(doc, blob, prim["indices"])
        uvs = _read_vec2_accessor(doc, blob, attrs["TEXCOORD_0"]) if "TEXCOORD_0" in attrs else []
        cols = _read_color0_accessor(doc, blob, attrs["COLOR_0"]) if "COLOR_0" in attrs else []
        total_verts += len(positions)

        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))

        for t_i in range(0, len(indices), 3):
            ia, ib, ic = indices[t_i], indices[t_i + 1], indices[t_i + 2]
            pa, pb, pc = Vector(positions[ia]), Vector(positions[ib]), Vector(positions[ic])
            geo_n = (pb - pa).cross(pc - pa)
            if geo_n.length < 1e-8:
                continue
            avg_n = Vector(normals[ia]) + Vector(normals[ib]) + Vector(normals[ic])
            outward_total += 1
            if geo_n.dot(avg_n) > 0.0:
                outward_ok += 1

        mat = doc["materials"][prim["material"]]
        tex_uri = None
        pbr = mat.get("pbrMetallicRoughness", {})
        if "baseColorTexture" in pbr:
            tex_idx = pbr["baseColorTexture"]["index"]
            img_idx = doc["textures"][tex_idx]["source"]
            tex_uri = doc["images"][img_idx].get("uri")
        tex_data = tex_pixels.get(tex_uri) if tex_uri else None

        for vi, col_lin in enumerate(cols):
            c0_min = min(c0_min, min(col_lin))
            c0_max = max(c0_max, max(col_lin))
            if tex_data is not None and vi < len(uvs):
                tw, th, pix = tex_data
                u, v = uvs[vi]
                px = int(math.floor(_fract(u) * tw)) % tw
                # glTF UV v=0 is top of image; Blender Image.pixels row 0 is bottom
                py = int(math.floor(_fract(1.0 - v) * th)) % th
                pi = (py * tw + px) * 4
                tr, tg, tb = _srgb_to_lin(pix[pi]), _srgb_to_lin(pix[pi + 1]), _srgb_to_lin(pix[pi + 2])
                sr = _lin_to_srgb(tr * col_lin[0])
                sg = _lin_to_srgb(tg * col_lin[1])
                sb = _lin_to_srgb(tb * col_lin[2])
                luma = 0.2126 * sr + 0.7152 * sg + 0.0722 * sb
                srgb_luma_min = min(srgb_luma_min, luma)
                srgb_luma_max = max(srgb_luma_max, luma)

        tris = len(indices) // 3
        total_tris += tris
        materials.append(mat["name"])
        surfaces.append(
            dict(
                material=mat["name"],
                triangles=tris,
                transparency="disabled",
                alpha_scissor_threshold=0.0,
                cull_disabled=bool(mat.get("doubleSided", False)),
                vertex_color="COLOR_0" in attrs,
            )
        )

    textures = [img.get("uri", img.get("name", "")) for img in doc.get("images", [])]
    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    stats = dict(
        path=os.path.basename(path),
        triangles=total_tris,
        vertices=total_verts,
        height_m=round(size[1], 3),
        footprint_radius_m=round(max_r, 3),
        min_y_m=round(mins[1], 3),
        max_y_m=round(maxs[1], 3),
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_size_m=size,
        origin_at_base=(expected_min_y >= -0.005),
        lift_m=0.0,
        c0_min=round(c0_min, 3),
        c0_max=round(c0_max, 3),
        srgb_luma_min=round(srgb_luma_min, 3),
        srgb_luma_max=round(srgb_luma_max, 3),
        has_c0=has_c0,
        has_c1=has_c1,
        normals_ok=f"{outward_ok}/{outward_total}",
        materials=materials,
        textures=textures,
        surfaces=surfaces,
    )
    print(
        f"  {stats['path']}: tris={total_tris} verts={total_verts} "
        f"size={size} y=[{stats['min_y_m']}..{stats['max_y_m']}]m r={stats['footprint_radius_m']}m "
        f"c0=[{stats['c0_min']}..{stats['c0_max']}] srgb_luma=[{stats['srgb_luma_min']}..{stats['srgb_luma_max']}] "
        f"has_c0={has_c0} has_c1={has_c1} normals={stats['normals_ok']}"
    )
    if not has_c0 or has_c1 or c0_min > 0.95 or c0_min < 0.18:
        raise RuntimeError(f"COLOR_0 verification failed on {path}: c0=[{c0_min}..{c0_max}], has_c0={has_c0}, has_c1={has_c1}")
    if abs(mins[1] - expected_min_y) > 0.01:
        raise RuntimeError(f"Base grounding failed on {path}: y_min={mins[1]} (expected {expected_min_y})")
    if outward_ok != outward_total:
        raise RuntimeError(f"Winding/normal mismatch on {path}: {outward_ok}/{outward_total}")
    return stats


def export_asset(
    obj: bpy.types.Object,
    asset_id: str,
    tex_map: dict[str, str],
    expected_min_y: float = 0.0,
) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.hide_viewport = False
    obj.hide_render = False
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

    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        name_l = (img.get("name", "") + " " + old).lower()
        chosen = None
        for key, tex_name in tex_map.items():
            if key in name_l:
                chosen = tex_name
                break
        if chosen is None:
            chosen = next(iter(tex_map.values()))
        img["uri"] = f"../textures/{chosen}"
        img["name"] = chosen
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    for mat in doc.get("materials", []):
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    return inspect_gltf(path, expected_min_y=expected_min_y)


# ---------------------------------------------------------------------------
# Preview rendering: pp_foliage_lineup.png (broadleaf trees + foreground grass tufts)
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return mat


def _clear_preview_extras() -> None:
    for ob in list(bpy.data.objects):
        if ob.name.startswith("_prev_"):
            bpy.data.objects.remove(ob, do_unlink=True)


def _setup_preview_scene(filepath: str, res_x: int, res_y: int) -> bpy.types.Scene:
    scene = bpy.context.scene
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = filepath
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 32
    scene.cycles.use_denoising = True

    world = scene.world or bpy.data.worlds.new("FoliagePreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.56, 0.71, 0.84, 1.0)
        bg.inputs[1].default_value = 0.72
    return scene


def _stack_pngs_vertical(top_path: str, bot_path: str, out_path: str) -> None:
    """Combine two equal-width PNG renders vertically into one PNG via Blender."""
    top_img = bpy.data.images.load(top_path, check_existing=False)
    bot_img = bpy.data.images.load(bot_path, check_existing=False)
    w = top_img.size[0]
    ht = top_img.size[1]
    hb = bot_img.size[1]
    if bot_img.size[0] != w:
        raise RuntimeError(f"Width mismatch stacking previews: {w} vs {bot_img.size[0]}")

    # Blender Image.pixels is bottom-to-top: bottom image goes first, then top image
    combined = list(bot_img.pixels[:]) + list(top_img.pixels[:])
    out_img = bpy.data.images.new("_prev_stacked", w, ht + hb, alpha=True)
    out_img.pixels.foreach_set(combined)
    out_img.update()
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()

    bpy.data.images.remove(out_img)
    bpy.data.images.remove(top_img)
    bpy.data.images.remove(bot_img)
    for tmp in (top_path, bot_path):
        if os.path.isfile(tmp):
            os.remove(tmp)
    print(f"wrote {out_path}")


def render_lineup(
    grass_objs: list[bpy.types.Object],
    broadleaf_objs: list[bpy.types.Object],
) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for ob in grass_objs + broadleaf_objs:
        ob.hide_render = True

    _clear_preview_extras()
    # Warm matte gravel-sage preview plinth so grass tufts, birch bark, amber maple, and olive oak pop cleanly
    ground_mat = _make_flat_mat("_prev_ground_mat", (0.50, 0.52, 0.44, 1.0))
    scale_mat = _make_flat_mat("_prev_scale_mat", (0.95, 0.34, 0.08, 1.0))

    bpy.ops.mesh.primitive_plane_add(size=240.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_prev_ground"
    ground.data.materials.append(ground_mat)

    # Full 5-tree broadleaf lineup: pp_broadleaf_1 .. pp_broadleaf_5 + 1.8 m reference cylinder
    tree_layout = [
        (-16.6, 0.25),  # pp_broadleaf_1
        (-8.6, -0.35),  # pp_broadleaf_2
        (-0.8, 0.12),   # pp_broadleaf_3 (Silver Birch Clump)
        (7.0, -0.22),   # pp_broadleaf_4 (Autumn Amber Maple)
        (16.2, 0.18),   # pp_broadleaf_5 (Ancient Spreading Oak)
    ]
    for idx, (src, (pos_x, rot_z)) in enumerate(zip(broadleaf_objs, tree_layout)):
        dup = src.copy()
        dup.data = src.data
        dup.name = f"_prev_bl_{idx}"
        dup.location = (pos_x, 2.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, rot_z)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)

    bpy.ops.mesh.primitive_cylinder_add(radius=0.19, depth=1.8, location=(-4.6, 0.4, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(scale_mat)

    # Foreground row: grass clumps clearly framed in front (left: pp_grass_1 x2, right: pp_grass_2 x2)
    grass_placements = [
        (grass_objs[0], (-6.4, -22.5, 0.0), 0.2),
        (grass_objs[0], (-2.2, -23.4, 0.0), 2.1),
        (grass_objs[1], (2.2, -23.4, 0.0), 0.4),
        (grass_objs[1], (6.4, -22.5, 0.0), 2.4),
    ]
    for idx, (src, loc, rot_z) in enumerate(grass_placements):
        dup = src.copy()
        dup.data = src.data
        dup.name = f"_prev_gr_{idx}"
        dup.location = loc
        dup.rotation_euler = (0.0, 0.0, rot_z)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.0
    sun.data.color = (1.0, 0.95, 0.87)
    sun.rotation_euler = (math.radians(52.0), math.radians(12.0), math.radians(-36.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 35.0
    target = Vector((0.2, 1.0, 4.3))
    cam.location = Vector((0.2, -45.5, 6.2))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_end = 350.0

    scene = _setup_preview_scene(os.path.join(PREVIEW_DIR, "pp_foliage_lineup.png"), 1600, 820)
    scene.camera = cam
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"wrote {scene.render.filepath}")

    _clear_preview_extras()
    for ob in grass_objs + broadleaf_objs:
        ob.hide_render = False


def render_broadleaf_new(
    grass_objs: list[bpy.types.Object],
    broadleaf_objs: list[bpy.types.Object],
) -> None:
    """Render tools/models/previews/pp_broadleaf_new.png:
    Top panel: hero close-up of pp_broadleaf_3, pp_broadleaf_4, pp_broadleaf_5 + 1.8m scale cylinder.
    Bottom panel: 35-deg alpine slope grounding check (left) + translucent Z=0 buried-root X-ray (right).
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for ob in grass_objs + broadleaf_objs:
        ob.hide_render = True

    new_trees = broadleaf_objs[2:5]  # pp_broadleaf_3, pp_broadleaf_4, pp_broadleaf_5
    ground_mat = _make_flat_mat("_prev_ground_mat_new", (0.48, 0.51, 0.42, 1.0))
    scale_mat = _make_flat_mat("_prev_scale_mat_new", (0.95, 0.34, 0.08, 1.0))

    top_tmp = os.path.join(PREVIEW_DIR, "_pp_broadleaf_new_top.png")
    bot_tmp = os.path.join(PREVIEW_DIR, "_pp_broadleaf_new_bot.png")

    # --- Top panel: Hero close-up of pp_broadleaf_3, pp_broadleaf_4, pp_broadleaf_5 ---
    _clear_preview_extras()
    bpy.ops.mesh.primitive_plane_add(size=180.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_prev_ground"
    ground.data.materials.append(ground_mat)

    hero_layout = [
        (-8.4, 0.10),  # pp_broadleaf_3 (Silver Birch Clump)
        (-0.5, -0.20),  # pp_broadleaf_4 (Autumn Amber Maple)
        (8.8, 0.15),   # pp_broadleaf_5 (Ancient Spreading Oak)
    ]
    for idx, (src, (pos_x, rot_z)) in enumerate(zip(new_trees, hero_layout)):
        dup = src.copy()
        dup.data = src.data
        dup.name = f"_prev_hero_{idx}"
        dup.location = (pos_x, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, rot_z)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)

    bpy.ops.mesh.primitive_cylinder_add(radius=0.19, depth=1.8, location=(-4.4, -1.6, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(scale_mat)

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.0
    sun.data.color = (1.0, 0.95, 0.87)
    sun.rotation_euler = (math.radians(54.0), math.radians(10.0), math.radians(-34.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 38.0
    target = Vector((0.6, 0.0, 4.9))
    cam.location = Vector((0.6, -32.2, 5.4))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_end = 300.0

    scene = _setup_preview_scene(top_tmp, 1440, 760)
    scene.camera = cam
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)

    # --- Bottom panel: 35-deg slope check (left) + translucent Z = 0.0 buried-root X-ray (right) ---
    _clear_preview_extras()
    glass_mat = bpy.data.materials.new(name="_prev_datum_mat")
    gnodes = glass_mat.node_tree.nodes
    glinks = glass_mat.node_tree.links
    gnodes.clear()
    gout = gnodes.new(type="ShaderNodeOutputMaterial")
    gmix = gnodes.new(type="ShaderNodeMixShader")
    gmix.inputs["Fac"].default_value = 0.42
    gtrans = gnodes.new(type="ShaderNodeBsdfTransparent")
    gdiff = gnodes.new(type="ShaderNodeBsdfDiffuse")
    gdiff.inputs["Color"].default_value = (0.38, 0.50, 0.28, 1.0)
    glinks.new(gtrans.outputs["BSDF"], gmix.inputs[1])
    glinks.new(gdiff.outputs["BSDF"], gmix.inputs[2])
    glinks.new(gmix.outputs["Shader"], gout.inputs["Surface"])

    # Left: steep 35-deg alpine slope descending toward +X
    slope_ang = math.radians(35.0)
    slope_cx, slope_cz = -6.6, -0.45
    bpy.ops.mesh.primitive_plane_add(size=15.0, location=(slope_cx, 0.0, slope_cz))
    slope = bpy.context.active_object
    slope.name = "_prev_slope"
    slope.rotation_euler = (0.0, slope_ang, 0.0)
    slope.data.materials.append(ground_mat)

    for idx, (src, pos_x) in enumerate(zip(new_trees, (-10.2, -6.6, -2.8))):
        slope_z = slope_cz - (pos_x - slope_cx) * math.tan(slope_ang)
        dup = src.copy()
        dup.data = src.data
        dup.name = f"_prev_slope_bl_{idx}"
        dup.location = (pos_x, 0.0, slope_z)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)

    # Right: translucent Z = 0.0 datum plane showing full buried root crowns & buttresses
    bpy.ops.mesh.primitive_plane_add(size=13.0, location=(6.6, 0.0, 0.0))
    datum = bpy.context.active_object
    datum.name = "_prev_datum"
    datum.data.materials.append(glass_mat)

    for idx, (src, pos_x) in enumerate(zip(new_trees, (2.9, 6.6, 10.4))):
        dup = src.copy()
        dup.data = src.data
        dup.name = f"_prev_xray_bl_{idx}"
        dup.location = (pos_x, 0.0, 0.0)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.0
    sun.data.color = (1.0, 0.95, 0.87)
    sun.rotation_euler = (math.radians(52.0), math.radians(8.0), math.radians(-26.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 40.0
    target = Vector((0.2, 0.0, 0.1))
    cam.location = Vector((0.2, -31.5, 1.5))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_end = 300.0

    scene = _setup_preview_scene(bot_tmp, 1440, 600)
    scene.camera = cam
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)

    _stack_pngs_vertical(top_tmp, bot_tmp, os.path.join(PREVIEW_DIR, "pp_broadleaf_new.png"))

    _clear_preview_extras()
    for ob in grass_objs + broadleaf_objs:
        ob.hide_render = False


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    do_export = "--preview-only" not in argv
    tex_dir = TEX_DIR if do_export else SCRATCH_TEX_DIR

    clear_scene()
    bark_path = ensure_bark_texture(tex_dir)
    birch_bark_path = generate_birch_bark_texture(tex_dir)
    grass_path = generate_grass_texture(tex_dir)
    broadleaf_path = generate_broadleaf_texture(tex_dir)
    autumn_path = generate_autumn_texture(tex_dir)

    bark_mats = {
        "bark": _make_opaque_mat("Bark_Broadleaf", bark_path),
        "birch": _make_opaque_mat("Bark_Birch", birch_bark_path),
    }
    leaf_mats = {
        "broadleaf": _make_opaque_mat("Foliage_Broadleaf", broadleaf_path),
        "autumn": _make_opaque_mat("Foliage_Autumn", autumn_path),
    }
    grass_mat = _make_opaque_mat("Grass", grass_path)

    grass_objs: list[bpy.types.Object] = []
    for spec in GRASS_SPECS:
        obj = build_grass(spec, grass_mat)
        grass_objs.append(obj)
        tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
        print(f"built {spec['id']}: tris={tris}")

    broadleaf_objs: list[bpy.types.Object] = []
    for spec in BROADLEAF_SPECS:
        b_mat = bark_mats[spec.get("bark_mat_key", "bark")]
        l_mat = leaf_mats[spec.get("leaf_mat_key", "broadleaf")]
        obj = build_broadleaf(spec, b_mat, l_mat)
        broadleaf_objs.append(obj)
        tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
        print(f"built {spec['id']}: tris={tris}")

    if do_export:
        print("Exporting glTFs...")
        all_stats = []
        for spec, obj in zip(GRASS_SPECS, grass_objs):
            all_stats.append(export_asset(obj, spec["id"], {"grass": GRASS_TEX_NAME}, expected_min_y=0.0))
        tex_name_by_key = {
            "bark": BARK_TEX_NAME,
            "birch": BIRCH_BARK_TEX_NAME,
            "broadleaf": BROADLEAF_TEX_NAME,
            "autumn": AUTUMN_TEX_NAME,
        }
        for spec, obj in zip(BROADLEAF_SPECS, broadleaf_objs):
            bk = spec.get("bark_mat_key", "bark")
            lk = spec.get("leaf_mat_key", "broadleaf")
            all_stats.append(
                export_asset(
                    obj,
                    spec["id"],
                    {bk: tex_name_by_key[bk], lk: tex_name_by_key[lk]},
                    expected_min_y=-spec["root_depth_m"],
                )
            )
        stats_path = os.path.join(ROOT, "target", "pp_foliage_stats.json")
        os.makedirs(os.path.dirname(stats_path), exist_ok=True)
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump(all_stats, f, indent=2)
            f.write("\n")
        print(f"wrote {stats_path}")

    render_lineup(grass_objs, broadleaf_objs)
    render_broadleaf_new(grass_objs, broadleaf_objs)


if __name__ == "__main__":
    main()
