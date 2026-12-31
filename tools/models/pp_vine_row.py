# SPDX-License-Identifier: CC0-1.0
"""Heroic Tuscan / Napa trellised grapevine row (`pp_vine_row`).

Handcrafted organic VSP (Vertical Shoot Positioning) grapevine row built for
unmistakable real-vineyard readability from 2 m to 80 m on the bike:
- Open lower woody trunk & fruiting zone (`0.0..0.72 m`):
  - 3 irregular split-chestnut trellis stakes (buried to `-0.80 m`, weathered
    silvery-tan chestnut tone distinct from vine wood).
  - 4 gnarled, twisted old grapevine trunks (buried to `-0.80 m`, flaring into
    the soil collar) rising to knobby vine heads that Y-fork into bilateral
    horizontal woody cordon arms with stubby pruning spurs.
  - Neutral warm-galvanized fruiting & paired catch wires plus a subtly sagging
    matte charcoal drip-irrigation line.
- Organic, non-tubular multi-tier foliage canopy (`0.68..1.98 m`):
  - Zero green sausage core: built from 18 irregular, multi-lobed sculpted inner
    foliage clusters grouped naturally around the 4 vines with subtle dips
    between plants so the row breathes as living vines.
  - 20 curved green ascending shoots sprouting directly from the woody pruning
    spurs and arching gracefully outward at the sunlit crown.
  - ~136 deeply-lobed 5-point palmate 3D grape leaves (folded along the midrib
    and gracefully arched downward) anchored directly to shoots and clusters,
    shingled outward along the canopy faces plus breezy sunlit young-leaf sprays
    along the arching crown tips — zero detached floating leaves, zero alpha cards.
- 10 heavy, shouldered 12-berry dusty wine-indigo grape clusters hanging from
  woody-green peduncle stems, nestled naturally beneath overhanging lower leaves.

Authors shared `foliage_vine_leaf.png` (seamless 3-layer painterly overlapping
5-lobed grape-leaf texture) and `wood_vine_post.png` (weathered chestnut /
shredded vine-bark grain), and reuses `mat_forged_iron.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_vine_row.py"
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
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
TARGET_DIR = os.path.join(ROOT, "target")

ASSET_ID = "pp_vine_row"
TEX_SIZE = 512
LEAF_TEX = "foliage_vine_leaf.png"
POST_TEX = "wood_vine_post.png"
IRON_TEX = "mat_forged_iron.png"

HALF_LEN = 3.00
BURIED_Z = -0.80
POST_XS = (-2.85, 0.04, 2.86)
POST_TOP_Z = 1.76
TRUNK_XS = (-2.16, -0.74, 0.72, 2.18)
CORDON_Z = 0.66
DRIP_Z = 0.36
SEED = 4187

MAT_WOOD = 0
MAT_LEAF = 1
MAT_IRON = 2
MAT_GRAPE = 3

# Dusty bloom-frosted Cabernet / Sangiovese wine-grape sRGB base (luma ~0.22 >= 0.18)
GRAPE_SRGB = (0.28, 0.19, 0.35)

# True 5-lobed palmate Vitis vinifera grape leaf outline (10 perimeter points:
# petiole notch at origin, apical tip at +Y, deeply indented sinuses between lobes).
LEAF_PERIM = (
    (0.00, 1.00),    # 0: sharp apical lobe tip
    (-0.24, 0.62),   # 1: upper-left sinus (indented!)
    (-0.78, 0.56),   # 2: upper-left lateral lobe tip
    (-0.46, 0.22),   # 3: lower-left sinus (indented!)
    (-0.76, -0.06),  # 4: lower-left basal lobe tip
    (0.00, -0.04),   # 5: cordate petiole notch
    (0.76, -0.06),   # 6: lower-right basal lobe tip
    (0.46, 0.22),    # 7: lower-right sinus (indented!)
    (0.78, 0.56),    # 8: upper-right lateral lobe tip
    (0.24, 0.62),    # 9: upper-right sinus (indented!)
)


# ---------------------------------------------------------------------------
# Math, noise & safe colour helpers
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(x: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + seed * 311.7) * 43758.5453123)


def hash2(x: float, y: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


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


def srgb_luma(r: float, g: float, b: float) -> float:
    return 0.2126 * r + 0.7152 * g + 0.7220 * 0.1 * b


def srgb_luma_true(rgb: tuple[float, float, float]) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def srgb_to_lin(c: float) -> float:
    c = clamp01(c)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin_to_srgb(c: float) -> float:
    c = clamp01(c)
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def col_rgba(srgb: tuple[float, float, float], min_ch: float = 0.58) -> tuple[float, float, float, float]:
    """Clamp sRGB vertex colour safely above linear 0.27 (sRGB ~0.556)."""
    return (
        max(min_ch, min(1.0, srgb[0])),
        max(min_ch, min(1.0, srgb[1])),
        max(min_ch, min(1.0, srgb[2])),
        1.0,
    )


def _vnoise2(x: float, y: float, px: int, py: int, seed: float) -> float:
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    ux, uy = fx * fx * (3.0 - 2.0 * fx), fy * fy * (3.0 - 2.0 * fy)
    a = hash2(ix % px, iy % py, seed)
    b = hash2((ix + 1) % px, iy % py, seed)
    c = hash2(ix % px, (iy + 1) % py, seed)
    d = hash2((ix + 1) % px, (iy + 1) % py, seed)
    return lerp(lerp(a, b, ux), lerp(c, d, ux), uy)


def _fbm(u: float, v: float, fx: int, fy: int, octaves: int, seed: float) -> float:
    val, amp, norm = 0.0, 1.0, 0.0
    for o in range(octaves):
        val += amp * _vnoise2(u * fx, v * fy, fx, fy, seed + o * 17.3)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def _save_png(name: str, buf: list[float], path: str, n: int) -> None:
    tmp = os.path.join(os.path.dirname(path), f".{name}.{os.getpid()}.tmp.png")
    img = bpy.data.images.new(name, n, n, alpha=False)
    img.pixels.foreach_set(buf)
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = tmp
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# Shared procedural textures (painterly layered grape leaves + weathered bark)
# ---------------------------------------------------------------------------


def _grape_leaf_polar_radius(ang: float) -> float:
    """5-lobed palmate grape-leaf radius function around leaf center."""
    # Main apical tip along +Y (ang = 0), two strong side lobes (~±66 deg),
    # two basal lobes (~±128 deg), cordate petiole notch at ±180 deg.
    a = abs(ang)
    # 5 Gaussian-like lobes + gentle serration
    l0 = 0.42 * math.exp(-((a / 0.46) ** 2))
    l1 = 0.34 * math.exp(-(((a - 1.12) / 0.38) ** 2))
    l2 = 0.24 * math.exp(-(((a - 2.15) / 0.36) ** 2))
    notch = -0.34 * math.exp(-(((math.pi - a) / 0.42) ** 2))
    serr = 0.032 * math.sin(a * 11.0)
    return max(0.22, 0.56 + l0 + l1 + l2 + notch + serr)


def generate_textures() -> tuple[str, str]:
    """Author shared seamless `foliage_vine_leaf.png` and `wood_vine_post.png`."""
    os.makedirs(TEX_DIR, exist_ok=True)
    leaf_path = os.path.join(TEX_DIR, LEAF_TEX)
    post_path = os.path.join(TEX_DIR, POST_TEX)
    n = TEX_SIZE

    # 1) Seamless 3-layer painterly overlapping 5-lobed grapevine leaf mosaic.
    # Rich Tuscan palette centered on art-direction.md vine leaf #4F6B38, with
    # cool shaded emerald-olive hollows and warm sunlit chartreuse-olive rims.
    deep_hollow = (0.19, 0.31, 0.16)
    shade_leaf = (0.24, 0.39, 0.18)
    mid_leaf = (0.33, 0.48, 0.22)
    sun_leaf = (0.46, 0.62, 0.25)
    tip_warm = (0.58, 0.72, 0.29)
    vein_col = (0.56, 0.68, 0.32)

    # Scatter 3 overlapping depth layers of 5-lobed grape leaves across the tile
    leaves_2d: list[tuple[float, float, float, float, int, float]] = []
    layer_specs = (
        # (cols, rows, radius, layer, seed_off)
        (4, 4, 0.165, 0, 101.0),
        (5, 5, 0.135, 1, 223.0),
        (4, 4, 0.125, 2, 359.0),
    )
    for cols, rows, rad_b, layer, soff in layer_specs:
        for r in range(rows):
            for c in range(cols):
                idx = r * cols + c
                jx = (hash1(idx * 3.1, soff + 2.3) - 0.5) * (0.72 / cols)
                jy = (hash1(idx * 5.7, soff + 6.1) - 0.5) * (0.72 / rows)
                cx = ((c + (0.5 if (r % 2) else 0.0)) / cols + jx) % 1.0
                cy = ((r + 0.5) / rows + jy) % 1.0
                rad = rad_b * lerp(0.84, 1.18, hash1(idx * 7.3, soff + 9.7))
                # Gentle varied leaf orientation (mostly draping downward/outward)
                rot = (hash1(idx * 11.1, soff + 13.3) - 0.5) * 1.45 + (math.pi if (idx % 3 == 0) else 0.0)
                tvar = (hash1(idx * 13.7, soff + 19.1) - 0.5) * 0.18
                leaves_2d.append((cx, cy, rad, rot, layer, tvar))

    grid_n = 8
    buckets: list[list[int]] = [[] for _ in range(grid_n * grid_n)]
    for li, (cx, cy, rad, _rot, _layer, _tvar) in enumerate(leaves_2d):
        pad = rad * 1.25 + 0.03
        gx0, gx1 = math.floor((cx - pad) * grid_n), math.floor((cx + pad) * grid_n)
        gy0, gy1 = math.floor((cy - pad) * grid_n), math.floor((cy + pad) * grid_n)
        seen_b: set[int] = set()
        for gy in range(gy0, gy1 + 1):
            for gx in range(gx0, gx1 + 1):
                bi = (gy % grid_n) * grid_n + (gx % grid_n)
                if bi not in seen_b:
                    seen_b.add(bi)
                    buckets[bi].append(li)

    buf_l = [0.0] * (n * n * 4)
    for py in range(n):
        v = py / n
        gy = int(v * grid_n) % grid_n
        row = py * n
        for px in range(n):
            u = px / n
            gx = int(u * grid_n) % grid_n
            macro = _fbm(u, v, 3, 3, 3, 21.4)
            fine = _fbm(u, v, 8, 8, 2, 57.1)
            col = lerp3(deep_hollow, shade_leaf, clamp01(0.25 + 0.50 * macro))

            best_layer = -1
            best_score = -1.0
            shadow_occl = 0.0

            for li in buckets[gy * grid_n + gx]:
                cx, cy, rad, rot, layer, tvar = leaves_2d[li]
                dx = u - cx
                if dx > 0.5:
                    dx -= 1.0
                elif dx < -0.5:
                    dx += 1.0
                dy = v - cy
                if dy > 0.5:
                    dy -= 1.0
                elif dy < -0.5:
                    dy += 1.0

                dist = math.hypot(dx, dy)
                if dist > rad * 1.24:
                    continue

                ca, sa = math.cos(-rot), math.sin(-rot)
                lx = dx * ca - dy * sa
                ly = dx * sa + dy * ca
                ang = math.atan2(lx, ly)
                rmax = rad * _grape_leaf_polar_radius(ang)

                # Soft shadow rim slightly below each upper leaf
                s_dx = dx + 0.012
                s_dy = dy - 0.018
                s_dist = math.hypot(s_dx, s_dy)
                if s_dist < rmax * 1.08 and dist >= rmax * 0.92:
                    sh = (1.0 - clamp01((s_dist - rmax * 0.72) / (rmax * 0.36)))
                    shadow_occl = max(shadow_occl, sh * (0.28 + 0.14 * layer))

                if dist > rmax:
                    continue

                edge = clamp01((rmax - dist) / max(rmax * 0.16, 0.012))
                rn = dist / max(rmax, 1e-4)
                score = layer * 2.0 + edge * 0.3 + (1.0 - rn) * 0.15
                if layer > best_layer or (layer == best_layer and score > best_score):
                    best_layer = layer
                    best_score = score

                    # Radiating palmate grape-leaf ribs
                    a_abs = abs(ang)
                    d_rib = min(
                        a_abs,
                        abs(a_abs - 1.10),
                        abs(a_abs - 2.08),
                    ) * rn
                    vein_t = (1.0 - smoothstep(0.014, 0.048, d_rib)) * smoothstep(0.05, 0.18, rn) * (1.0 - smoothstep(0.72, 0.96, rn))

                    # Subtle directional sun catch across each leaf blade
                    blade_sun = clamp01(0.45 + 0.35 * (ly / max(rad, 1e-4)) - 0.15 * (lx / max(rad, 1e-4)))
                    layer_lift = (-0.12, 0.12, 0.32)[layer]
                    ltone = clamp01(0.28 + layer_lift + 0.30 * blade_sun + 0.12 * rn + tvar + (fine - 0.5) * 0.14)
                    if ltone < 0.38:
                        lcol = lerp3(shade_leaf, mid_leaf, ltone / 0.38)
                    elif ltone < 0.74:
                        lcol = lerp3(mid_leaf, sun_leaf, (ltone - 0.38) / 0.36)
                    else:
                        lcol = lerp3(sun_leaf, tip_warm, (ltone - 0.74) / 0.26)
                    lcol = lerp3(lcol, vein_col, vein_t * 0.42)
                    col = lerp3(col, lcol, smoothstep(0.0, 0.65, edge))

            if shadow_occl > 0.01:
                col = lerp3(col, deep_hollow, clamp01(shadow_occl * 0.62))

            lum = srgb_luma_true(col)
            if lum < 0.20:
                s = 0.20 / max(lum, 1e-4)
                col = (clamp01(col[0] * s), clamp01(col[1] * s), clamp01(col[2] * s))
            idx = (row + px) * 4
            buf_l[idx], buf_l[idx + 1], buf_l[idx + 2], buf_l[idx + 3] = col[0], col[1], col[2], 1.0
    _save_png(LEAF_TEX, buf_l, leaf_path, n)

    # 2) Weathered chestnut stake & fibrous shredding grapevine bark
    buf_p = [0.0] * (n * n * 4)
    groove = (0.28, 0.23, 0.18)
    mid_w = (0.48, 0.41, 0.32)
    ridge = (0.66, 0.58, 0.46)
    silver = (0.72, 0.67, 0.59)
    for py in range(n):
        v = py / n
        row = py * n
        for px in range(n):
            u = px / n
            warp = (_fbm(u, v, 3, 2, 2, 11.2) - 0.5) * 0.07
            u2 = (u + warp) % 1.0
            grain = _fbm(u2, v, 12, 3, 3, 33.7)
            strip = 0.5 + 0.5 * math.sin((u2 * 14.0 + grain * 2.2) * math.tau)
            patch = _fbm(u, v, 3, 4, 2, 71.5)
            t = clamp01(0.20 + 0.48 * grain + 0.24 * strip + (patch - 0.5) * 0.14)
            col = lerp3(groove, mid_w, t / 0.5) if t < 0.5 else lerp3(mid_w, ridge, (t - 0.5) / 0.5)
            if t > 0.72 and patch > 0.52:
                col = lerp3(col, silver, 0.28)
            lum = srgb_luma_true(col)
            if lum < 0.20:
                s = 0.20 / max(lum, 1e-4)
                col = (clamp01(col[0] * s), clamp01(col[1] * s), clamp01(col[2] * s))
            idx = (row + px) * 4
            buf_p[idx], buf_p[idx + 1], buf_p[idx + 2], buf_p[idx + 3] = col[0], col[1], col[2], 1.0
    _save_png(POST_TEX, buf_p, post_path, n)
    return post_path, leaf_path


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------


def make_materials(post_path: str, leaf_path: str, iron_path: str) -> list[bpy.types.Material]:
    def _tex_mat(name: str, path: str, rough: float, metal: float = 0.0, spec: float = 0.12):
        mat = bpy.data.materials.new(name=name)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(path, check_existing=True)
        img.colorspace_settings.name = "sRGB"
        img.reload()
        tex.image = img
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "COLOR_0"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mix.inputs["A"])
        nt.links.new(vc.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = spec
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        return mat

    grape = bpy.data.materials.new(name="Grapes_Vine")
    nt = grape.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "COLOR_0"
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    mix.inputs["A"].default_value = (
        srgb_to_lin(GRAPE_SRGB[0]),
        srgb_to_lin(GRAPE_SRGB[1]),
        srgb_to_lin(GRAPE_SRGB[2]),
        1.0,
    )
    nt.links.new(vc.outputs["Color"], mix.inputs["B"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.48
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.22
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    return [
        _tex_mat("Wood_VinePost", post_path, 0.84, 0.0, 0.10),
        _tex_mat("Leaves_Vine", leaf_path, 0.80, 0.0, 0.12),
        _tex_mat("Iron_VineWire", iron_path, 0.48, 0.68, 0.35),
        grape,
    ]


# ---------------------------------------------------------------------------
# Outward-wound geometry builders (zero global recalc_face_normals!)
# ---------------------------------------------------------------------------


def _add_face_outward(
    bm: bmesh.types.BMesh,
    verts: tuple[bmesh.types.BMVert, ...],
    expected_out: Vector,
    mat_idx: int,
    uv_layer,
    col_layer,
    uvs: tuple[tuple[float, float], ...],
    cols: tuple[tuple[float, float, float, float], ...],
    smooth: bool = True,
) -> bmesh.types.BMFace:
    vl, ul, cl = list(verts), list(uvs), list(cols)
    e1, e2 = vl[1].co - vl[0].co, vl[2].co - vl[0].co
    if e1.cross(e2).dot(expected_out) < 0.0:
        vl.reverse()
        ul.reverse()
        cl.reverse()
    f = bm.faces.new(vl)
    f.material_index = mat_idx
    f.smooth = smooth
    for lp, uv, c in zip(f.loops, ul, cl):
        lp[uv_layer].uv = uv
        lp[col_layer] = c
    return f


def _frame(tang: Vector) -> tuple[Vector, Vector]:
    t = tang.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.90 else Vector((1.0, 0.0, 0.0))
    u = ref.cross(t).normalized()
    v = t.cross(u).normalized()
    return u, v


def _add_tube(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: list[Vector],
    radii: list[float],
    sides: int,
    mat_idx: int,
    c_bot: tuple[float, float, float],
    c_top: tuple[float, float, float],
    twist_rate: float = 0.0,
    rib_amp: float = 0.0,
    seed: float = 0.0,
    flatten_bottom_z: float | None = None,
    uv_scale: float = 0.9,
) -> None:
    """Closed, outward-wound organic tube with optional gnarled twist & bark ribs."""
    rings: list[list[bmesh.types.BMVert]] = []
    t0 = (pts[1] - pts[0]).normalized()
    u_ax, v_ax = _frame(t0)
    prev_t = t0

    for i, (p, rad) in enumerate(zip(pts, radii)):
        if i == 0:
            t = (pts[1] - pts[0]).normalized()
        elif i == len(pts) - 1:
            t = (pts[-1] - pts[-2]).normalized()
        else:
            t = (pts[i + 1] - pts[i - 1]).normalized()
        if i > 0:
            q = prev_t.rotation_difference(t)
            u_ax = (q @ u_ax).normalized()
            v_ax = t.cross(u_ax).normalized()
            prev_t = t
        frac = i / max(len(pts) - 1, 1)
        twist = frac * twist_rate
        rv = []
        for s in range(sides):
            ang = (s / sides) * math.tau + twist
            r = rad
            if rib_amp > 1e-4:
                r *= 1.0 + rib_amp * math.sin(ang * 3.0 + frac * 5.0 + seed)
            pos = p + u_ax * (math.cos(ang) * r) + v_ax * (math.sin(ang) * r)
            if flatten_bottom_z is not None and i == 0:
                pos.z = flatten_bottom_z
            rv.append(bm.verts.new(pos))
        rings.append(rv)

    z_min = min(p.z for p in pts)
    z_max = max(p.z for p in pts)
    span = max(z_max - z_min, 0.08)

    def _c(p: Vector) -> tuple[float, float, float, float]:
        th = clamp01((p.z - z_min) / span)
        return col_rgba(lerp3(c_bot, c_top, th))

    dist = 0.0
    for i in range(len(rings) - 1):
        v0 = dist * uv_scale
        dist += (pts[i + 1] - pts[i]).length
        v1 = dist * uv_scale
        mid = (pts[i] + pts[i + 1]) * 0.5
        ra, rb = rings[i], rings[i + 1]
        for s in range(sides):
            ns = (s + 1) % sides
            va, vb, vc, vd = ra[s], ra[ns], rb[ns], rb[s]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid,
                mat_idx,
                uv_layer,
                col_layer,
                ((s / sides, v0), ((s + 1) / sides, v0), ((s + 1) / sides, v1), (s / sides, v1)),
                (_c(va.co), _c(vb.co), _c(vc.co), _c(vd.co)),
                smooth=True,
            )

    # Bottom cap
    b_dir = Vector((0.0, 0.0, -1.0)) if flatten_bottom_z is not None else -(pts[1] - pts[0]).normalized()
    c0_pos = Vector((pts[0].x, pts[0].y, flatten_bottom_z)) if flatten_bottom_z is not None else pts[0]
    c0 = bm.verts.new(c0_pos)
    c0_col = _c(c0_pos)
    for s in range(sides):
        ns = (s + 1) % sides
        _add_face_outward(
            bm,
            (rings[0][ns], rings[0][s], c0),
            b_dir,
            mat_idx,
            uv_layer,
            col_layer,
            ((ns / sides, 0.0), (s / sides, 0.0), (0.5, 0.05)),
            (_c(rings[0][ns].co), _c(rings[0][s].co), c0_col),
            smooth=False,
        )

    # Top cap
    t_dir = (pts[-1] - pts[-2]).normalized()
    c1_pos = pts[-1] + t_dir * (radii[-1] * 0.25)
    c1 = bm.verts.new(c1_pos)
    c1_col = _c(c1_pos)
    vt = dist * uv_scale
    for s in range(sides):
        ns = (s + 1) % sides
        _add_face_outward(
            bm,
            (rings[-1][s], rings[-1][ns], c1),
            t_dir,
            mat_idx,
            uv_layer,
            col_layer,
            ((s / sides, vt), (ns / sides, vt), (0.5, vt + 0.06)),
            (_c(rings[-1][s].co), _c(rings[-1][ns].co), c1_col),
            smooth=False,
        )


def _add_organic_foliage_cluster(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    rx: float,
    ry: float,
    rz: float,
    seed: float,
) -> None:
    """Sculpted, irregular multi-lobed inner foliage cushion (NOT a smooth tube or egg).

    Built as an 8x4 smooth-shaded closed volume with directional leafy tuft ridges
    and shaded vineyard interior coloration so draped 3D outer leaves pop in front.
    """
    n_lon = 8
    n_lat = 4  # 3 inner latitude rings + top & bottom poles = 64 tris
    rings: list[list[bmesh.types.BMVert]] = []
    sun = Vector((0.35, -0.45, 0.82)).normalized()

    def _displace(dx: float, dy: float, dz: float) -> Vector:
        ang = math.atan2(dy, dx)
        # Organic leafy tuft ridges (breaks up any egg/sausage read!)
        lobe = (
            1.0
            + 0.20 * math.sin(ang * 3.0 + dz * 2.6 + seed)
            + 0.14 * math.cos(ang * 2.0 - dz * 3.1 + seed * 1.7)
            + 0.10 * math.sin(dx * 5.2 + dy * 4.7 + seed * 2.3)
        )
        # Slightly fuller hanging lower drape, taper gently at crown
        lat_s = 1.08 if dz < 0.0 else lerp(1.0, 0.84, dz)
        return Vector((
            center.x + dx * rx * lobe,
            center.y + dy * ry * lobe * lat_s,
            center.z + dz * rz * lobe,
        ))

    bot_v = bm.verts.new(_displace(0.0, 0.0, -1.0))
    top_v = bm.verts.new(_displace(0.0, 0.0, 1.0))
    for li in range(1, n_lat):
        phi = -0.5 * math.pi + math.pi * (li / n_lat)
        cphi, sphi = math.cos(phi), math.sin(phi)
        rv = []
        for si in range(n_lon):
            th = (si / n_lon) * math.tau
            rv.append(bm.verts.new(_displace(cphi * math.cos(th), cphi * math.sin(th), sphi)))
        rings.append(rv)

    u_off = hash1(seed, 3.1)
    v_off = hash1(seed, 7.7)

    def _uv(p: Vector) -> tuple[float, float]:
        return (u_off + p.x * 0.85, v_off + (p.z + p.y * 0.55) * 0.85)

    def _col(p: Vector, out_n: Vector) -> tuple[float, float, float, float]:
        ht = clamp01((p.z - 0.68) / 1.15)
        nd = clamp01(out_n.normalized().dot(sun) * 0.5 + 0.5)
        val = clamp01(ht * 0.52 + nd * 0.48)
        # Slightly cooler & deeper than outer draped leaves -> lush layered depth!
        cool_in = (0.59, 0.66, 0.62)
        mid_in = (0.76, 0.83, 0.72)
        warm_top = (0.88, 0.92, 0.76)
        rgb = lerp3(cool_in, mid_in, val / 0.55) if val < 0.55 else lerp3(mid_in, warm_top, (val - 0.55) / 0.45)
        return col_rgba(rgb)

    # Bottom cap fan
    for si in range(n_lon):
        ns = (si + 1) % n_lon
        va, vb = rings[0][ns], rings[0][si]
        out = ((va.co + vb.co + bot_v.co) / 3.0) - center
        _add_face_outward(
            bm, (va, vb, bot_v), out, MAT_LEAF, uv_layer, col_layer,
            (_uv(va.co), _uv(vb.co), _uv(bot_v.co)),
            (_col(va.co, va.co - center), _col(vb.co, vb.co - center), _col(bot_v.co, bot_v.co - center)),
            smooth=True,
        )

    # Middle bands
    for ri in range(len(rings) - 1):
        ra, rb = rings[ri], rings[ri + 1]
        for si in range(n_lon):
            ns = (si + 1) % n_lon
            va, vb, vc, vd = ra[si], ra[ns], rb[ns], rb[si]
            out = ((va.co + vb.co + vc.co + vd.co) * 0.25) - center
            _add_face_outward(
                bm, (va, vb, vc, vd), out, MAT_LEAF, uv_layer, col_layer,
                (_uv(va.co), _uv(vb.co), _uv(vc.co), _uv(vd.co)),
                (
                    _col(va.co, va.co - center),
                    _col(vb.co, vb.co - center),
                    _col(vc.co, vc.co - center),
                    _col(vd.co, vd.co - center),
                ),
                smooth=True,
            )

    # Top cap fan
    for si in range(n_lon):
        ns = (si + 1) % n_lon
        va, vb = rings[-1][si], rings[-1][ns]
        out = ((va.co + vb.co + top_v.co) / 3.0) - center
        _add_face_outward(
            bm, (va, vb, top_v), out, MAT_LEAF, uv_layer, col_layer,
            (_uv(va.co), _uv(vb.co), _uv(top_v.co)),
            (_col(va.co, va.co - center), _col(vb.co, vb.co - center), _col(top_v.co, top_v.co - center)),
            smooth=True,
        )


def _add_draped_grape_leaf(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    petiole: Vector,
    tip_dir: Vector,
    face_norm: Vector,
    size: float,
    seed: float,
    young_tip: bool = False,
) -> None:
    """Closed solid 3D deeply-lobed 5-point grape leaf (20 tris, zero alpha cards).

    Folded organically in a gentle V-crease along the midrib and arched downward
    toward the tip so it drapes and shingles like real Vitis vinifera foliage.
    """
    tip = tip_dir.normalized()
    nrm = face_norm.normalized()
    across = tip.cross(nrm)
    if across.length < 1e-5:
        across = tip.cross(Vector((0.0, 0.0, 1.0)))
    across.normalize()
    nrm = across.cross(tip).normalized()

    thick = 0.012
    n_p = len(LEAF_PERIM)
    # Central midrib hub tucked slightly inward to form a natural V-fold along the leaf.
    # Front and back fans share exact perimeter coordinates (separate verts for crisp
    # front/back normals, zero gap, strictly positive closed biconvex volume).
    c_pos = petiole + tip * (0.36 * size) - nrm * (0.045 * size)
    vf_c = bm.verts.new(c_pos + nrm * (thick * 0.5))
    vb_c = bm.verts.new(c_pos - nrm * (thick * 0.5))

    # Vary UV patch subtly per leaf so no two leaves look stamped
    u_base = hash1(seed + 4.1, SEED) * 0.55
    v_base = hash1(seed + 9.7, SEED) * 0.55
    uv_span = 0.42

    vf_ring: list[bmesh.types.BMVert] = []
    vb_ring: list[bmesh.types.BMVert] = []
    uvs: list[tuple[float, float]] = []
    for i, (ox, oy) in enumerate(LEAF_PERIM):
        jx = (hash1(seed + i * 3.7, SEED) - 0.5) * 0.05
        jy = (hash1(seed + i * 7.1, SEED) - 0.5) * 0.05
        lx = (ox + jx) * size * 0.64
        ly = (oy + jy) * size * 0.78
        # Organic V-fold along midrib (+nrm on outer lobes) + graceful downward tip droop (-nrm at tip)
        v_fold = 0.075 * size * abs(ox)
        tip_droop = -0.15 * size * max(0.0, oy) ** 1.7
        curl = 0.025 * size * math.sin(ox * 3.5 + seed)
        wp = petiole + across * lx + tip * ly + nrm * (v_fold + tip_droop + curl)
        vf_ring.append(bm.verts.new(wp))
        vb_ring.append(bm.verts.new(wp))
        uvs.append((u_base + (0.5 + ox * 0.46) * uv_span, v_base + (0.18 + oy * 0.74) * uv_span))

    sun = Vector((0.35, -0.45, 0.82)).normalized()
    warm_var = lerp(0.93, 1.08, hash1(seed + 19.3, SEED))

    def _leaf_col(p: Vector, fn: Vector) -> tuple[float, float, float, float]:
        ht = clamp01((p.z - 0.65) / 1.25)
        nd = clamp01(fn.dot(sun) * 0.5 + 0.5)
        val = clamp01(ht * 0.55 + nd * 0.45)
        if young_tip:
            # Bright sunlit chartreuse-olive young crown shoot leaves
            rgb = lerp3((0.76, 0.86, 0.64), (1.00, 1.00, 0.74), val)
        else:
            # Rich shaded olive-green -> warm sunlit Tuscan vine green
            rgb = lerp3((0.62, 0.70, 0.61), (0.94, 0.98, 0.76), val)
        return col_rgba((rgb[0] * warm_var, rgb[1], rgb[2]))

    c_uv = (u_base + 0.5 * uv_span, v_base + 0.42 * uv_span)
    cf_col = _leaf_col(vf_c.co, nrm)
    cb_col = _leaf_col(vb_c.co, -nrm)

    for i in range(n_p):
        ni = (i + 1) % n_p
        _add_face_outward(
            bm,
            (vf_c, vf_ring[i], vf_ring[ni]),
            nrm,
            MAT_LEAF,
            uv_layer,
            col_layer,
            (c_uv, uvs[i], uvs[ni]),
            (cf_col, _leaf_col(vf_ring[i].co, nrm), _leaf_col(vf_ring[ni].co, nrm)),
            smooth=True,
        )
        _add_face_outward(
            bm,
            (vb_c, vb_ring[ni], vb_ring[i]),
            -nrm,
            MAT_LEAF,
            uv_layer,
            col_layer,
            (c_uv, uvs[ni], uvs[i]),
            (cb_col, _leaf_col(vb_ring[ni].co, -nrm), _leaf_col(vb_ring[i].co, -nrm)),
            smooth=True,
        )


def _add_plump_berry(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    rad: float,
    sun: Vector,
    bloom_lift: float,
) -> None:
    """Smooth-shaded 12-tri plump ellipsoidal wine grape berry (closed, outward-wound)."""
    sides = 6
    bot = bm.verts.new(center + Vector((0.0, 0.0, -rad * 1.08)))
    top = bm.verts.new(center + Vector((0.0, 0.0, rad * 1.04)))
    eq = []
    for s in range(sides):
        ang = (s / sides) * math.tau
        eq.append(bm.verts.new(center + Vector((math.cos(ang) * rad, math.sin(ang) * rad, 0.0))))

    def _c(p: Vector) -> tuple[float, float, float, float]:
        n = (p - center).normalized()
        nd = clamp01(n.dot(sun) * 0.5 + 0.5)
        # Silvery-lilac waxy grape-skin bloom on sunlit upper shoulders
        t = clamp01(nd * 0.72 + bloom_lift * 0.28)
        rgb = lerp3((0.62, 0.58, 0.70), (0.90, 0.89, 1.00), t)
        return col_rgba(rgb)

    for s in range(sides):
        ns = (s + 1) % sides
        # Upper cone
        va, vb = eq[s], eq[ns]
        out_u = ((va.co + vb.co + top.co) / 3.0) - center
        _add_face_outward(
            bm, (va, vb, top), out_u, MAT_GRAPE, uv_layer, col_layer,
            ((0.5, 0.5), (0.5, 0.5), (0.5, 0.5)),
            (_c(va.co), _c(vb.co), _c(top.co)),
            smooth=True,
        )
        # Lower cone
        out_d = ((vb.co + va.co + bot.co) / 3.0) - center
        _add_face_outward(
            bm, (vb, va, bot), out_d, MAT_GRAPE, uv_layer, col_layer,
            ((0.5, 0.5), (0.5, 0.5), (0.5, 0.5)),
            (_c(vb.co), _c(va.co), _c(bot.co)),
            smooth=True,
        )


def _add_grape_cluster(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    attach_top: Vector,
    scale: float,
    phase: float,
) -> None:
    """Heavy, shouldered conical Cabernet wine-grape bunch (12 tight plump berries + stem)."""
    # Short woody-green peduncle stem dropping straight from cordon/shoot into bunch
    stem_pts = [
        attach_top + Vector((0.0, 0.0, 0.03)),
        attach_top + Vector((0.008 * math.cos(phase), 0.008 * math.sin(phase), -0.025 * scale)),
        attach_top + Vector((0.0, 0.0, -0.065 * scale)),
    ]
    _add_tube(
        bm, uv_layer, col_layer, stem_pts,
        [0.007 * scale, 0.006 * scale, 0.005 * scale], 4, MAT_WOOD,
        (0.66, 0.68, 0.58), (0.78, 0.80, 0.66), uv_scale=1.5,
    )

    # 12 tightly overlapping berries forming a lush shouldered conical wine-grape bunch
    # (wide upper shoulders + side wing, packed core, tapering smoothly to blunt tip)
    berries = (
        # Upper shoulder ring (5 berries + wing)
        (0.000, 0.000, -0.055, 0.036, 0.85),
        (-0.044, 0.018, -0.062, 0.035, 0.90),
        (0.046, 0.012, -0.066, 0.035, 0.85),
        (-0.022, -0.036, -0.072, 0.034, 0.72),
        (0.026, -0.032, -0.076, 0.034, 0.70),
        (0.056, -0.016, -0.088, 0.031, 0.65),  # characteristic grape-bunch shoulder wing
        # Mid-body dense ring (4 berries)
        (-0.030, 0.020, -0.108, 0.034, 0.70),
        (0.028, 0.016, -0.112, 0.033, 0.68),
        (-0.016, -0.024, -0.122, 0.033, 0.55),
        (0.018, -0.018, -0.126, 0.032, 0.52),
        # Lower taper & blunt apex (2 berries)
        (-0.012, 0.008, -0.158, 0.030, 0.50),
        (0.006, -0.006, -0.188, 0.027, 0.45),
    )
    sun = Vector((0.35, -0.45, 0.82)).normalized()
    ca, sa = math.cos(phase), math.sin(phase)
    for ox, oy, oz, rad, bloom in berries:
        rx = ox * ca - oy * sa
        ry = ox * sa + oy * ca
        ctr = Vector((attach_top.x + rx * scale, attach_top.y + ry * scale, attach_top.z + oz * scale))
        _add_plump_berry(bm, uv_layer, col_layer, ctr, rad * scale, sun, bloom)


# ---------------------------------------------------------------------------
# Main vine row assembly
# ---------------------------------------------------------------------------


def _eval_poly(pts: list[Vector], t: float) -> tuple[Vector, Vector]:
    """Evaluate position and tangent along a polyline for t in [0, 1]."""
    n = len(pts) - 1
    u = clamp01(t) * n
    i = min(int(u), n - 1)
    f = u - i
    p = pts[i].lerp(pts[i + 1], f)
    tang = (pts[i + 1] - pts[i]).normalized()
    return p, tang


def build_vine_row(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    # 1) 3 weathered split-chestnut trellis stakes (buried to -0.80 m)
    # Pale silvery-tan weathered tone via COLOR_0 so stakes clearly separate from vine wood!
    stake_bot = (0.76, 0.75, 0.72)
    stake_top = (0.98, 0.96, 0.92)
    for i, px in enumerate(POST_XS):
        lx = (hash1(i + 3.1, SEED) - 0.5) * 0.045
        ly = (hash1(i + 9.7, SEED) - 0.5) * 0.045
        top_z = POST_TOP_Z + (hash1(i + 15.3, SEED) - 0.5) * 0.08
        pts = [
            Vector((px, 0.0, BURIED_Z)),
            Vector((px, 0.0, 0.0)),
            Vector((px + lx * 0.45, ly * 0.45, 0.88)),
            Vector((px + lx, ly, top_z)),
        ]
        _add_tube(
            bm, uv, col, pts, [0.052, 0.045, 0.040, 0.035], 6, MAT_WOOD,
            stake_bot, stake_top, twist_rate=0.25, rib_amp=0.06,
            seed=i * 7.3, flatten_bottom_z=BURIED_Z, uv_scale=0.85,
        )

    # 2) 4 gnarled, twisted old grapevine trunks -> Y-forked bilateral cordons -> pruning spurs
    # Rich darker warm-umber old-vine wood via COLOR_0 (linear >= 0.27!)
    vine_bot = (0.61, 0.58, 0.58)
    vine_top = (0.80, 0.72, 0.65)
    spur_anchors: list[tuple[Vector, int]] = []  # (spur_tip_pos, vine_idx)

    for vi, tx in enumerate(TRUNK_XS):
        s_v = vi * 23.7 + 11.3
        twx = (hash1(s_v + 1.1, SEED) - 0.5) * 0.16
        twy = (hash1(s_v + 2.7, SEED) - 0.5) * 0.12
        head_z = CORDON_Z - 0.04 + (hash1(s_v + 4.3, SEED) - 0.5) * 0.06
        head_pos = Vector((tx + twx * 0.25, twy * 0.20, head_z))

        # Flared gnarled rootstock & twisting trunk buried to -0.80 m
        t_pts = [
            Vector((tx, 0.0, BURIED_Z)),
            Vector((tx, 0.0, -0.18)),
            Vector((tx + twx * 0.15, twy * 0.15, 0.02)),
            Vector((tx + twx * 0.80, twy * 0.85, 0.24)),
            Vector((tx - twx * 0.45, -twy * 0.35, 0.44)),
            head_pos,
        ]
        _add_tube(
            bm, uv, col, t_pts, [0.068, 0.062, 0.056, 0.044, 0.040, 0.048], 7, MAT_WOOD,
            vine_bot, vine_top, twist_rate=1.8, rib_amp=0.14,
            seed=s_v, flatten_bottom_z=BURIED_Z, uv_scale=1.1,
        )

        # Y-forked bilateral gnarled cordon arms wrapping along the fruiting wire
        for arm_sgn in (-1.0, 1.0):
            s_a = s_v + (100.0 if arm_sgn > 0 else 200.0)
            arm_len = lerp(0.60, 0.72, hash1(s_a + 1.9, SEED))
            wy1 = (hash1(s_a + 3.1, SEED) - 0.5) * 0.06
            wy2 = (hash1(s_a + 5.7, SEED) - 0.5) * 0.07
            a_pts = [
                head_pos - Vector((0.0, 0.0, 0.02)),
                head_pos + Vector((arm_sgn * 0.16, wy1 * 0.5, 0.06)),
                Vector((tx + arm_sgn * arm_len * 0.52, wy1, CORDON_Z + 0.03)),
                Vector((tx + arm_sgn * arm_len * 0.82, wy2, CORDON_Z + 0.01)),
                Vector((tx + arm_sgn * arm_len, wy2 * 0.5, CORDON_Z - 0.01)),
            ]
            _add_tube(
                bm, uv, col, a_pts, [0.036, 0.032, 0.026, 0.022, 0.017], 5, MAT_WOOD,
                vine_bot, vine_top, twist_rate=1.4, rib_amp=0.12,
                seed=s_a, uv_scale=1.2,
            )

            # 2-3 gnarled upward-pointing woody pruning spurs per cordon arm
            n_spurs = 2 if (vi in (0, 3) and arm_sgn == (-1.0 if vi == 0 else 1.0)) else 3
            for spi in range(n_spurs):
                st = lerp(0.28, 0.90, (spi + 0.35) / n_spurs)
                sp_base, _ = _eval_poly(a_pts, st)
                sp_lean_x = (hash1(s_a + spi * 7.3, SEED) - 0.5) * 0.05
                sp_lean_y = (hash1(s_a + spi * 11.1, SEED) - 0.5) * 0.06
                sp_tip = sp_base + Vector((sp_lean_x, sp_lean_y, lerp(0.06, 0.10, hash1(s_a + spi * 13.7, SEED))))
                _add_tube(
                    bm, uv, col, [sp_base - Vector((0.0, 0.0, 0.01)), sp_tip],
                    [0.016, 0.011], 4, MAT_WOOD, vine_bot, vine_top, uv_scale=1.4,
                )
                spur_anchors.append((sp_tip, vi))

    # 3) Drip-irrigation line (subtle catenary sag) + fruiting wire + paired catch wires
    # Neutral warm galvanized silver-grey (no dark navy blue cast!)
    wire_c0 = (0.86, 0.85, 0.80)
    wire_c1 = (0.98, 0.96, 0.90)
    drip_c0 = (0.58, 0.58, 0.58)
    drip_c1 = (0.64, 0.64, 0.62)

    # Drip line with realistic gentle sag between stakes
    drip_pts = []
    for k in range(9):
        t = k / 8.0
        x = lerp(-HALF_LEN + 0.04, HALF_LEN - 0.04, t)
        # Sag smoothly between stakes (-2.85, 0.04, +2.86)
        span_phase = abs(math.sin(t * math.pi * 2.0))
        drip_pts.append(Vector((x, 0.025, DRIP_Z - 0.024 * span_phase)))
    _add_tube(bm, uv, col, drip_pts, [0.009] * len(drip_pts), 5, MAT_IRON, drip_c0, drip_c1, uv_scale=1.0)

    # Fruiting wire (tucked cleanly along cordon line)
    _add_tube(
        bm, uv, col,
        [Vector((-HALF_LEN + 0.02, 0.0, CORDON_Z)), Vector((0.0, 0.0, CORDON_Z)), Vector((HALF_LEN - 0.02, 0.0, CORDON_Z))],
        [0.008, 0.008, 0.008], 4, MAT_IRON, wire_c0, wire_c1,
    )
    # Paired VSP catch wires clasping the canopy cleanly on ±Y
    for wz in (1.06, 1.44):
        for wy in (-0.055, 0.055):
            _add_tube(
                bm, uv, col,
                [Vector((-HALF_LEN + 0.02, wy, wz)), Vector((0.0, wy, wz)), Vector((HALF_LEN - 0.02, wy, wz))],
                [0.0065, 0.0065, 0.0065], 4, MAT_IRON, wire_c0, wire_c1,
            )

    # 4) Organic clustered inner foliage masses (replaces the extruded green sausage!)
    # 18 irregular sculpted clusters grouped around the 4 vines with natural dips between plants.
    for vi, tx in enumerate(TRUNK_XS):
        v_seed = vi * 31.3 + 4.7
        # 4-5 overlapping leafy clusters per vine plant, varying in height & width
        sub_specs = (
            (-0.46, 0.02, 1.06, 0.30, 0.17, 0.27),
            (-0.14, -0.03, 1.24, 0.34, 0.19, 0.31),
            (0.18, 0.03, 1.18, 0.33, 0.18, 0.30),
            (0.48, -0.02, 1.08, 0.28, 0.16, 0.26),
        )
        for ci, (ox, oy, cz, rx, ry, rz) in enumerate(sub_specs):
            cs = v_seed + ci * 13.1
            px = max(-HALF_LEN + 0.28, min(HALF_LEN - 0.28, tx + ox + (hash1(cs + 1.1, SEED) - 0.5) * 0.10))
            py = oy + (hash1(cs + 2.3, SEED) - 0.5) * 0.06
            pz = cz + (hash1(cs + 3.7, SEED) - 0.5) * 0.12
            sc = lerp(0.88, 1.14, hash1(cs + 5.9, SEED))
            _add_organic_foliage_cluster(bm, uv, col, Vector((px, py, pz)), rx * sc, ry * sc, rz * sc, cs)

    # 5) 22 curved ascending green vine shoots sprouting directly from the woody pruning spurs,
    # carrying anchored, shingled draped 3D grape leaves + breezy arching young-leaf crown sprays!
    for si, (sp_tip, vi) in enumerate(spur_anchors):
        s_seed = si * 17.3 + 7.9
        # Vary shoot heights naturally across the row so the crown silhouette breathes
        shoot_h = lerp(1.52, 1.94, hash1(s_seed + 1.3, SEED))
        arch_side = 1.0 if ((si + vi) % 2 == 0) else -1.0
        arch_y = arch_side * lerp(0.14, 0.30, hash1(s_seed + 2.9, SEED))
        drift_x = (hash1(s_seed + 4.7, SEED) - 0.5) * 0.28
        mid_y = (hash1(s_seed + 6.1, SEED) - 0.5) * 0.12

        # 5-point curved botanical shoot rising through catch wires & arching gracefully at crown!
        shoot_pts = [
            sp_tip - Vector((0.0, 0.0, 0.02)),
            Vector((sp_tip.x + drift_x * 0.22, sp_tip.y + mid_y * 0.5, lerp(sp_tip.z, shoot_h, 0.28))),
            Vector((sp_tip.x + drift_x * 0.52, mid_y, lerp(sp_tip.z, shoot_h, 0.60))),
            Vector((sp_tip.x + drift_x * 0.82, mid_y * 0.4 + arch_y * 0.55, lerp(sp_tip.z, shoot_h, 0.86))),
            Vector((sp_tip.x + drift_x, arch_y, shoot_h - 0.03 * abs(arch_y))),
        ]
        _add_tube(
            bm, uv, col, shoot_pts,
            [0.012, 0.010, 0.0085, 0.007, 0.005], 4, MAT_LEAF,
            (0.68, 0.76, 0.60), (0.94, 1.00, 0.72), uv_scale=1.2,
        )

        # Anchor 4 draped mid-canopy shingled leaves along the shoot body (both ±Y faces!)
        for li in range(4):
            lt = lerp(0.14, 0.74, (li + 0.25) / 4.0)
            l_seed = s_seed + li * 5.3 + 21.0
            base_p, _ = _eval_poly(shoot_pts, lt)
            side_y = 1.0 if ((si + li) % 2 == 0) else -1.0
            # Anchor petiole tightly into the shoot/cluster outer surface (ZERO floating leaves!)
            petiole = Vector((
                base_p.x + (hash1(l_seed + 1.1, SEED) - 0.5) * 0.06,
                base_p.y * 0.35 + side_y * lerp(0.08, 0.15, hash1(l_seed + 2.3, SEED)),
                base_p.z + (hash1(l_seed + 3.1, SEED) - 0.5) * 0.05,
            ))
            # KEY ORGANIC FIX: Shingled draping orientation!
            # Tip points outward & steeply downward (-0.45..-0.82 Z) so broad 5-lobed blades
            # cascade like real vineyard drapery rather than sticking out as horizontal coasters!
            yaw_x = (hash1(l_seed + 4.9, SEED) - 0.5) * 0.65
            tip_dir = Vector((
                yaw_x,
                side_y * lerp(0.45, 0.78, hash1(l_seed + 6.7, SEED)),
                lerp(-0.82, -0.32, lt * 0.65 + hash1(l_seed + 8.3, SEED) * 0.35),
            )).normalized()
            # Face normal points outward toward the alley (±Y) and gently upward toward the sun!
            face_nrm = Vector((yaw_x * 0.20, side_y * 0.84, lerp(0.42, 0.62, lt))).normalized()
            l_size = lerp(0.32, 0.25, lt) * lerp(0.90, 1.14, hash1(l_seed + 10.7, SEED))
            _add_draped_grape_leaf(bm, uv, col, petiole, tip_dir, face_nrm, l_size, l_seed, young_tip=False)

        # Anchor 2-3 breezy young crown leaves DIRECTLY onto the arching upper shoot tip!
        n_crown = 3 if (si % 2 == 0) else 2
        for ci in range(n_crown):
            ct = lerp(0.78, 0.99, ci / max(n_crown - 1, 1))
            c_seed = s_seed + ci * 7.1 + 77.0
            c_pos, c_tang = _eval_poly(shoot_pts, ct)
            c_side = arch_side if (ci % 2 == 0) else -arch_side
            yaw_c = (hash1(c_seed + 1.7, SEED) - 0.5) * 0.70
            # Arching crown leaves fan along the curving shoot tip (never detached!)
            c_tip = (c_tang * 0.55 + Vector((yaw_c * 0.45, c_side * 0.55, lerp(0.25, -0.25, ci / max(n_crown, 1))))).normalized()
            c_nrm = Vector((yaw_c * 0.22, c_side * 0.62, 0.75)).normalized()
            c_size = lerp(0.22, 0.14, ci / max(n_crown - 1, 1)) * lerp(0.90, 1.12, hash1(c_seed + 3.9, SEED))
            _add_draped_grape_leaf(bm, uv, col, c_pos, c_tip, c_nrm, c_size, c_seed, young_tip=True)

    # 6) 10 heavy, shouldered wine-grape clusters hanging from woody-green stems
    # nestled cleanly beneath the lower overhanging grape leaves!
    grape_sites = (
        (-2.42, -1.0),
        (-1.82, 1.0),
        (-1.12, -1.0),
        (-0.46, 1.0),
        (0.18, -1.0),
        (0.56, 1.0),
        (1.06, -1.0),
        (1.66, 1.0),
        (2.12, -1.0),
        (2.50, 1.0),
    )
    for gi, (gx, side_s) in enumerate(grape_sites):
        g_seed = gi * 11.3 + 4.1
        gy = side_s * lerp(0.11, 0.17, hash1(g_seed + 1.7, SEED))
        gz = lerp(CORDON_Z + 0.02, CORDON_Z + 0.11, hash1(g_seed + 3.3, SEED))
        gsc = lerp(0.94, 1.16, hash1(g_seed + 5.9, SEED))
        _add_grape_cluster(bm, uv, col, Vector((gx, gy, gz)), gsc, g_seed)

    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY")

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for m in mats:
        mesh.materials.append(m)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


# ---------------------------------------------------------------------------
# Export & strict glTF verification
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
        export_texcoords=True,
        export_normals=True,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
        export_materials="EXPORT",
        export_yup=True,
        export_image_format="AUTO",
        export_texture_dir="../textures",
        export_keep_originals=True,
    )
    try:
        bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_all_vertex_colors", None)
        bpy.ops.export_scene.gltf(**kw)

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        name = os.path.basename(old or img.get("name", "")).lower()
        if "leaf" in name or "vine_leaf" in name:
            img["uri"] = f"../textures/{LEAF_TEX}"
            img["name"] = LEAF_TEX
        elif "post" in name:
            img["uri"] = f"../textures/{POST_TEX}"
            img["name"] = POST_TEX
        elif "iron" in name:
            img["uri"] = f"../textures/{IRON_TEX}"
            img["name"] = IRON_TEX
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        mname = mat.get("name", "")
        if "Iron" in mname:
            pbr["metallicFactor"] = 0.68
            pbr["roughnessFactor"] = 0.48
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        elif "Grape" in mname:
            pbr["metallicFactor"] = 0.0
            pbr["roughnessFactor"] = 0.48
            pbr["baseColorFactor"] = [
                srgb_to_lin(GRAPE_SRGB[0]),
                srgb_to_lin(GRAPE_SRGB[1]),
                srgb_to_lin(GRAPE_SRGB[2]),
                1.0,
            ]
        else:
            pbr["metallicFactor"] = 0.0
            pbr["roughnessFactor"] = 0.80 if "Leaf" in mname else 0.84
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


def _read_accessor(doc: dict, blob: bytes, index: int):
    acc = doc["accessors"][index]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    atype, ctype = acc["type"], acc["componentType"]
    if atype == "VEC3" and ctype == 5126:
        stride = bv.get("byteStride") or 12
        return [struct.unpack_from("<3f", blob, start + i * stride) for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5123:
        stride = bv.get("byteStride") or 2
        return [struct.unpack_from("<H", blob, start + i * stride)[0] for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5125:
        stride = bv.get("byteStride") or 4
        return [struct.unpack_from("<I", blob, start + i * stride)[0] for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5126:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 4)
        return [struct.unpack_from(f"<{comps}f", blob, start + i * stride) for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5123:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 2)
        return [tuple(v / 65535.0 for v in struct.unpack_from(f"<{comps}H", blob, start + i * stride)) for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5121:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or comps
        return [tuple(v / 255.0 for v in struct.unpack_from(f"<{comps}B", blob, start + i * stride)) for i in range(acc["count"])]
    raise RuntimeError(f"unsupported accessor {atype} {ctype}")


def _check_shell_winding(positions, indices) -> tuple[int, int]:
    q_id: dict[tuple[float, float, float], int] = {}
    v_to_q = []
    for p in positions:
        k = (round(p[0], 4), round(p[1], 4), round(p[2], 4))
        if k not in q_id:
            q_id[k] = len(q_id)
        v_to_q.append(q_id[k])
    adj: dict[int, set[int]] = defaultdict(set)
    for ti in range(0, len(indices), 3):
        qa, qb, qc = v_to_q[indices[ti]], v_to_q[indices[ti + 1]], v_to_q[indices[ti + 2]]
        adj[qa].update((qb, qc))
        adj[qb].update((qa, qc))
        adj[qc].update((qa, qb))
    comp: dict[int, int] = {}
    cid = 0
    for q in adj:
        if q in comp:
            continue
        stack = [q]
        comp[q] = cid
        while stack:
            cur = stack.pop()
            for nb in adj[cur]:
                if nb not in comp:
                    comp[nb] = cid
                    stack.append(nb)
        cid += 1
    vols = [0.0] * cid
    for ti in range(0, len(indices), 3):
        ia, ib, ic = indices[ti], indices[ti + 1], indices[ti + 2]
        a, b, c = Vector(positions[ia]), Vector(positions[ib]), Vector(positions[ic])
        vols[comp[v_to_q[ia]]] += a.dot(b.cross(c))
    # Ignore thin double-faced leaf blades (near-zero enclosed volume); check solid shells
    inverted = sum(1 for v in vols if v < -1e-4)
    return cid, inverted


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    mins, maxs = [math.inf] * 3, [-math.inf] * 3
    max_r, tris = 0.0, 0
    c0_min, c0_max = 1.0, 0.0
    surfaces = []
    total_shells = 0
    total_inverted = 0
    mats = [m.get("name", "") for m in doc.get("materials", [])]
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "COLOR_0" in attrs and "COLOR_1" not in attrs
        positions = _read_accessor(doc, blob, attrs["POSITION"])
        indices = _read_accessor(doc, blob, prim["indices"])
        colors = _read_accessor(doc, blob, attrs["COLOR_0"])
        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))
        for c in colors:
            c0_min = min(c0_min, min(c[:3]))
            c0_max = max(c0_max, max(c[:3]))
        sh, inv = _check_shell_winding(positions, indices)
        total_shells += sh
        total_inverted += inv
        ptris = len(indices) // 3
        tris += ptris
        surfaces.append({"material": mats[prim["material"]], "triangles": ptris})
    assert c0_min >= 0.27, f"COLOR_0 floor {c0_min:.4f} < 0.27"
    assert abs(mins[1] - BURIED_Z) < 0.05, f"buried depth {mins[1]:.3f} != {BURIED_Z}"
    assert total_inverted == 0, f"inverted solid shells: {total_inverted}"
    stats = {
        "id": ASSET_ID,
        "triangles": tris,
        "shells": total_shells,
        "inverted_shells": total_inverted,
        "aabb_min_m": [round(v, 3) for v in mins],
        "aabb_max_m": [round(v, 3) for v in maxs],
        "aabb_size_m": [round(maxs[i] - mins[i], 3) for i in range(3)],
        "height_m": round(maxs[1] - mins[1], 3),
        "height_above_m": round(maxs[1], 3),
        "buried_m": round(mins[1], 3),
        "footprint_radius_m": round(max_r, 3),
        "c0_linear_min": round(c0_min, 4),
        "c0_linear_max": round(c0_max, 4),
        "surfaces": surfaces,
        "textures": [i.get("uri", "") for i in doc.get("images", [])],
    }
    os.makedirs(TARGET_DIR, exist_ok=True)
    with open(os.path.join(TARGET_DIR, f"{ASSET_ID}_stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")
    return stats


# ---------------------------------------------------------------------------
# Multi-angle Tuscan daylight previews (three-quarter, detail, turntable, roots)
# ---------------------------------------------------------------------------


def _flat_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.94
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    if alpha < 0.999:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _setup_preview_studio():
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"

    world = bpy.data.worlds.new("VineWorld")
    scene.world = world
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.58, 0.74, 0.88, 1.0)
    bg.inputs["Strength"].default_value = 0.88
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_d = bpy.data.lights.new("Sun", type="SUN")
    sun_d.energy = 3.4
    sun_d.color = (1.0, 0.96, 0.86)
    sun_o = bpy.data.objects.new("_prev_Sun", sun_d)
    sun_o.rotation_euler = Vector((-0.42, 0.50, -0.75)).normalized().to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(sun_o)

    fill_d = bpy.data.lights.new("Fill", type="SUN")
    fill_d.energy = 1.15
    fill_d.color = (0.80, 0.89, 1.0)
    fill_o = bpy.data.objects.new("_prev_Fill", fill_d)
    fill_o.rotation_euler = Vector((0.55, -0.60, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(fill_o)
    return sun_o, fill_o


def _clear_prev() -> None:
    for ob in list(bpy.data.objects):
        if ob.name.startswith("_prev_"):
            bpy.data.objects.remove(ob, do_unlink=True)


def render_previews(obj: bpy.types.Object) -> list[str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    soil_mat = _flat_mat("_prev_soil", (0.34, 0.25, 0.16, 1.0))
    slope_mat = _flat_mat("_prev_slope_mat", (0.36, 0.29, 0.18, 1.0))
    datum_mat = _flat_mat("_prev_datum_mat", (0.76, 0.84, 0.72, 1.0), alpha=0.32)
    written: list[str] = []

    # 1) Hero three-quarter view
    _clear_prev()
    _setup_preview_studio()
    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_prev_ground"
    g.data.materials.append(soil_mat)
    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 45.0
    cam_o = bpy.data.objects.new("_prev_Cam", cam_d)
    cam_o.location = Vector((4.4, -5.6, 1.95))
    cam_o.rotation_euler = (Vector((0.0, 0.0, 1.02)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    p1 = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_threequarter.png")
    scene.render.filepath = p1
    bpy.ops.render.render(write_still=True)
    written.append(p1)

    # 2) Close-up detail shot (gnarled trunk, Y-cordon, draped 5-lobed leaves, grape bunches)
    cam_o.location = Vector((1.65, -2.55, 1.12))
    cam_o.rotation_euler = (Vector((0.55, 0.0, 0.96)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    p2 = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_detail.png")
    scene.render.filepath = p2
    bpy.ops.render.render(write_still=True)
    written.append(p2)

    # 3) 35-degree hillside slope + buried stakes/trunks check
    _clear_prev()
    _setup_preview_studio()
    obj.hide_render = True

    def _dup(name: str, loc: tuple[float, float, float], rot_z: float = 0.0):
        d = obj.copy()
        d.data = obj.data
        d.name = name
        d.location = loc
        d.rotation_euler = (0.0, 0.0, rot_z)
        d.hide_render = False
        bpy.context.collection.objects.link(d)

    bpy.ops.mesh.primitive_plane_add(size=8.0, location=(-3.6, 0.0, 0.0))
    slp = bpy.context.active_object
    slp.name = "_prev_slope"
    slp.rotation_euler = (math.radians(32.0), 0.0, 0.0)
    slp.data.materials.append(slope_mat)
    _dup("_prev_on_slope", (-3.6, 0.0, 0.0))

    bpy.ops.mesh.primitive_plane_add(size=8.0, location=(3.6, 0.0, 0.0))
    dat = bpy.context.active_object
    dat.name = "_prev_datum"
    dat.data.materials.append(datum_mat)
    _dup("_prev_roots", (3.6, 0.0, 0.0))

    cam_d2 = bpy.data.cameras.new("CamRoots")
    cam_d2.type = "ORTHO"
    cam_d2.ortho_scale = 14.5
    cam_o2 = bpy.data.objects.new("_prev_CamRoots", cam_d2)
    cam_o2.location = Vector((0.0, -14.0, 1.8))
    cam_o2.rotation_euler = (Vector((0.0, 0.0, 0.45)) - cam_o2.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(cam_o2)
    scene.camera = cam_o2
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 640
    p3 = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_roots.png")
    scene.render.filepath = p3
    bpy.ops.render.render(write_still=True)
    written.append(p3)

    _clear_prev()
    obj.hide_render = False
    return written


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    iron_path = os.path.join(TEX_DIR, IRON_TEX)
    if not os.path.isfile(iron_path):
        raise FileNotFoundError(f"missing shared iron texture {iron_path}")
    post_path, leaf_path = generate_textures()
    mats = make_materials(post_path, leaf_path, iron_path)
    obj = build_vine_row(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    prevs = render_previews(obj)
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    for p in prevs:
        print(f"PREVIEW: {p}")
    print("PP_VINE_ROW_ORGANIC_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
