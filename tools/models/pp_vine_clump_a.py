# SPDX-License-Identifier: CC0-1.0
"""Final pass: Midground hillside vineyard clump (`pp_vine_clump_a`).

Merged 5-row organic hillside vineyard block for midground wine-country slopes
(`96..520 m`, visibility `1 100 m`, `forest_clump` slot in `trees.json`):
- Five parallel trellised vine rows (`~13.6 m` along +X by `~9.6 m` across Y,
  placement radius `<= 8.60 m`, leafy crown tops `~2.15..2.38 m` above Z = 0).
- Zero above-ground timber beams / planter boxes: every row opens cleanly onto
  the hillside earth (`0.0..0.68 m`) revealing tapered weathered chestnut
  trellis stakes and gnarled dark-wood grapevine trunks, all anchored solidly
  down to `Z = -1.40 m` (`origin_at_base: false`, `lift_m: 0.0`) so distant
  hillside blocks never hover on 30-35 deg slopes.
- Zero extruded caterpillar tubes: each row is sculpted from 6 overlapping
  irregular multi-lobe vine-plant foliage billows plus airy sunlit upper
  crown-shoot tufts and subtle tucked dusty wine-indigo grape accents,
  matching `pp_vine_row`'s proportions, silhouette rhythm, and Tuscan palette.
- Reuses `foliage_vine_leaf.png`, `wood_vine_post.png`, `mat_forged_iron.png`
  read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_vine_clump_a.py"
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

ASSET_ID = "pp_vine_clump_a"
LEAF_TEX = "foliage_vine_leaf.png"
POST_TEX = "wood_vine_post.png"
IRON_TEX = "mat_forged_iron.png"

ROW_YS = (-4.40, -2.20, 0.00, 2.20, 4.40)
POST_XS = (-6.35, -2.12, 2.12, 6.35)
TRUNK_XS = (-5.10, -2.65, -0.08, 2.55, 5.05)
ROW_HALF_LEN = 6.65
POST_TOP_Z = 1.92
CORDON_Z = 0.68
BURIED_Z = -1.40
SEED = 6731

MAT_WOOD = 0
MAT_LEAF = 1
MAT_IRON = 2
MAT_GRAPE = 3

GRAPE_SRGB = (0.28, 0.19, 0.35)


# ---------------------------------------------------------------------------
# Math & safe colour helpers
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(x: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + seed * 311.7) * 43758.5453123)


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


def srgb_to_lin(c: float) -> float:
    c = clamp01(c)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def col_rgba(srgb: tuple[float, float, float], min_ch: float = 0.58) -> tuple[float, float, float, float]:
    # Blender bmesh color layer stores sRGB and converts to linear on glTF export.
    return (
        max(min_ch, min(1.0, srgb[0])),
        max(min_ch, min(1.0, srgb[1])),
        max(min_ch, min(1.0, srgb[2])),
        1.0,
    )


# ---------------------------------------------------------------------------
# Materials (read-only reuse of shared textures)
# ---------------------------------------------------------------------------


def make_materials(post_path: str, leaf_path: str, iron_path: str):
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
        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "COLOR_0"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mix.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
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
    vcol = nt.nodes.new("ShaderNodeVertexColor")
    vcol.layer_name = "COLOR_0"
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
    nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.48
    bsdf.inputs["Metallic"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    return (
        _tex_mat("Wood_VinePost", post_path, 0.84, 0.0, 0.10),
        _tex_mat("Leaves_Vine", leaf_path, 0.82, 0.0, 0.12),
        _tex_mat("Iron_VineWire", iron_path, 0.48, 0.68, 0.35),
        grape,
    )


# ---------------------------------------------------------------------------
# Outward-wound organic geometry builders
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
    flatten_bottom_z: float | None = None,
    uv_scale: float = 0.85,
) -> None:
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
        rv = []
        for s in range(sides):
            ang = (s / sides) * math.tau
            pos = p + u_ax * (math.cos(ang) * rad) + v_ax * (math.sin(ang) * rad)
            if flatten_bottom_z is not None and i == 0:
                pos.z = flatten_bottom_z
            rv.append(bm.verts.new(pos))
        rings.append(rv)

    z_min = min(p.z for p in pts)
    z_max = max(p.z for p in pts)
    span = max(z_max - z_min, 0.10)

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
                bm, (va, vb, vc, vd), fc - mid, mat_idx, uv_layer, col_layer,
                ((s / sides, v0), ((s + 1) / sides, v0), ((s + 1) / sides, v1), (s / sides, v1)),
                (_c(va.co), _c(vb.co), _c(vc.co), _c(vd.co)),
                smooth=True,
            )

    b_dir = Vector((0.0, 0.0, -1.0)) if flatten_bottom_z is not None else -(pts[1] - pts[0]).normalized()
    c0_pos = Vector((pts[0].x, pts[0].y, flatten_bottom_z)) if flatten_bottom_z is not None else pts[0]
    c0 = bm.verts.new(c0_pos)
    c0_col = _c(c0_pos)
    for s in range(sides):
        ns = (s + 1) % sides
        _add_face_outward(
            bm, (rings[0][ns], rings[0][s], c0), b_dir, mat_idx, uv_layer, col_layer,
            ((ns / sides, 0.0), (s / sides, 0.0), (0.5, 0.05)),
            (_c(rings[0][ns].co), _c(rings[0][s].co), c0_col),
            smooth=False,
        )

    t_dir = (pts[-1] - pts[-2]).normalized()
    c1_pos = pts[-1] + t_dir * (radii[-1] * 0.22)
    c1 = bm.verts.new(c1_pos)
    c1_col = _c(c1_pos)
    vt = dist * uv_scale
    for s in range(sides):
        ns = (s + 1) % sides
        _add_face_outward(
            bm, (rings[-1][s], rings[-1][ns], c1), t_dir, mat_idx, uv_layer, col_layer,
            ((s / sides, vt), (ns / sides, vt), (0.5, vt + 0.05)),
            (_c(rings[-1][s].co), _c(rings[-1][ns].co), c1_col),
            smooth=False,
        )


def _add_vine_foliage_billow(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    rx: float,
    ry: float,
    rz: float,
    seed: float,
    row_warm: float,
    n_lon: int = 8,
    n_lat: int = 4,
    is_crown_tuft: bool = False,
) -> None:
    """Sculpted, irregular multi-lobe vine foliage cluster (zero smooth tube/loaf!)."""
    rings: list[list[bmesh.types.BMVert]] = []
    sun = Vector((0.35, -0.45, 0.82)).normalized()

    def _pt(dx: float, dy: float, dz: float) -> Vector:
        ang = math.atan2(dy, dx)
        lobe = (
            1.0
            + 0.20 * math.sin(ang * 3.0 + dz * 2.4 + seed)
            + 0.14 * math.cos(ang * 2.0 - dz * 3.2 + seed * 1.6)
            + 0.08 * math.sin(dx * 4.5 + dy * 4.8 + seed * 2.1)
        )
        # Slightly fuller cascading lower drape; airy tapered upper shoots
        side_flare = 1.10 if dz < -0.1 else lerp(1.04, 0.78, max(0.0, dz))
        px = center.x + dx * rx * lobe
        py = center.y + dy * ry * lobe * side_flare
        pz = center.z + dz * rz * lobe
        if not is_crown_tuft and dz < -0.5:
            pz = max(0.60, pz)
        return Vector((px, py, pz))

    bot_v = bm.verts.new(_pt(0.0, 0.0, -1.0))
    top_v = bm.verts.new(_pt(0.0, 0.0, 1.0))
    for li in range(1, n_lat):
        phi = -0.5 * math.pi + math.pi * (li / n_lat)
        cphi, sphi = math.cos(phi), math.sin(phi)
        rv = []
        for si in range(n_lon):
            th = (si / n_lon) * math.tau
            rv.append(bm.verts.new(_pt(cphi * math.cos(th), cphi * math.sin(th), sphi)))
        rings.append(rv)

    u_off = hash1(seed, 3.1)
    v_off = hash1(seed, 7.7)

    def _uv(p: Vector) -> tuple[float, float]:
        return (u_off + p.x * 0.62, v_off + (p.z + (p.y - center.y) * 0.65) * 0.72)

    def _col(p: Vector, out_n: Vector) -> tuple[float, float, float, float]:
        ht = clamp01((p.z - 0.58) / 1.75)
        nd = clamp01(out_n.normalized().dot(sun) * 0.5 + 0.5)
        val = clamp01(ht * 0.56 + nd * 0.44)
        if is_crown_tuft:
            rgb = lerp3((0.72, 0.80, 0.64), (0.98, 1.00, 0.76), val)
        else:
            cool_sh = (0.59, 0.66, 0.62)
            mid_v = (0.78, 0.85, 0.72)
            sun_v = (0.94, 0.98, 0.78)
            rgb = lerp3(cool_sh, mid_v, val / 0.52) if val < 0.52 else lerp3(mid_v, sun_v, (val - 0.52) / 0.48)
        return col_rgba((rgb[0] * row_warm, rgb[1], rgb[2]))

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


def _add_midground_grape_accent(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    top: Vector,
    scale: float,
) -> None:
    """Compact 16-tri smooth shouldered conical grape bunch peeking beneath the canopy."""
    sides = 5
    sun = Vector((0.35, -0.45, 0.82)).normalized()
    pts_rings = [
        (top + Vector((0.0, 0.0, -0.05 * scale)), 0.095 * scale),
        (top + Vector((0.0, 0.0, -0.15 * scale)), 0.072 * scale),
    ]
    top_v = bm.verts.new(top)
    bot_v = bm.verts.new(top + Vector((0.0, 0.0, -0.25 * scale)))
    rings = []
    for ctr, r in pts_rings:
        rv = []
        for s in range(sides):
            ang = (s / sides) * math.tau
            rv.append(bm.verts.new(ctr + Vector((math.cos(ang) * r, math.sin(ang) * r, 0.0))))
        rings.append(rv)
    center = top + Vector((0.0, 0.0, -0.11 * scale))

    def _c(p: Vector) -> tuple[float, float, float, float]:
        nd = clamp01((p - center).normalized().dot(sun) * 0.5 + 0.5)
        return col_rgba(lerp3((0.62, 0.58, 0.70), (0.90, 0.88, 1.00), nd))

    for s in range(sides):
        ns = (s + 1) % sides
        va, vb = rings[0][s], rings[0][ns]
        _add_face_outward(
            bm, (va, vb, top_v), ((va.co + vb.co + top_v.co) / 3.0) - center, MAT_GRAPE, uv_layer, col_layer,
            ((0.5, 0.5), (0.5, 0.5), (0.5, 0.5)), (_c(va.co), _c(vb.co), _c(top_v.co)), smooth=True,
        )
        vc, vd = rings[1][ns], rings[1][s]
        _add_face_outward(
            bm, (va, vb, vc, vd), ((va.co + vb.co + vc.co + vd.co) * 0.25) - center, MAT_GRAPE, uv_layer, col_layer,
            ((0.5, 0.5), (0.5, 0.5), (0.5, 0.5), (0.5, 0.5)), (_c(va.co), _c(vb.co), _c(vc.co), _c(vd.co)), smooth=True,
        )
        _add_face_outward(
            bm, (vc, vd, bot_v), ((vc.co + vd.co + bot_v.co) / 3.0) - center, MAT_GRAPE, uv_layer, col_layer,
            ((0.5, 0.5), (0.5, 0.5), (0.5, 0.5)), (_c(vc.co), _c(vd.co), _c(bot_v.co)), smooth=True,
        )


def build_vine_clump(wood_mat, leaf_mat, iron_mat, grape_mat) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("COLOR_0")

    stake_bot = (0.74, 0.72, 0.68)
    stake_top = (0.98, 0.96, 0.90)
    trunk_bot = (0.60, 0.58, 0.58)
    trunk_top = (0.80, 0.72, 0.64)
    wire_c0 = (0.86, 0.85, 0.80)
    wire_c1 = (0.96, 0.95, 0.88)

    for r_idx, ry in enumerate(ROW_YS):
        r_seed = r_idx * 43.7 + 11.1
        row_warm = lerp(0.93, 1.07, hash1(r_idx + 17.3, SEED))

        # 1) 4 tapered weathered chestnut trellis stakes per row, buried cleanly to -1.40 m
        for pi, px in enumerate(POST_XS):
            ps = r_seed + pi * 9.3
            lx = (hash1(ps + 1.1, SEED) - 0.5) * 0.08
            ly = (hash1(ps + 2.7, SEED) - 0.5) * 0.08
            pz_top = POST_TOP_Z + (hash1(ps + 4.3, SEED) - 0.5) * 0.14
            _add_tube(
                bm, uv_layer, col_layer,
                [
                    Vector((px, ry, BURIED_Z)),
                    Vector((px, ry, 0.0)),
                    Vector((px + lx, ry + ly, pz_top)),
                ],
                [0.068, 0.056, 0.042], 5, MAT_WOOD,
                stake_bot, stake_top, flatten_bottom_z=BURIED_Z, uv_scale=0.8,
            )

        # 2) 5 gnarled dark-wood grapevine trunks per row rising cleanly from soil (buried to -1.40 m)
        for ti, tx in enumerate(TRUNK_XS):
            ts = r_seed + ti * 13.7 + 50.0
            jx = (hash1(ts + 1.3, SEED) - 0.5) * 0.35
            twx = (hash1(ts + 3.1, SEED) - 0.5) * 0.18
            twy = (hash1(ts + 5.7, SEED) - 0.5) * 0.14
            bx = max(-ROW_HALF_LEN + 0.5, min(ROW_HALF_LEN - 0.5, tx + jx))
            _add_tube(
                bm, uv_layer, col_layer,
                [
                    Vector((bx, ry, BURIED_Z)),
                    Vector((bx, ry, 0.0)),
                    Vector((bx + twx, ry + twy, 0.38)),
                    Vector((bx + twx * 0.4, ry - twy * 0.3, 0.82)),
                ],
                [0.078, 0.064, 0.050, 0.044], 4, MAT_WOOD,
                trunk_bot, trunk_top, flatten_bottom_z=BURIED_Z, uv_scale=0.95,
            )

        # 3) Subtle galvanized catch wire along each row (no boxy dark-blue bar)
        _add_tube(
            bm, uv_layer, col_layer,
            [Vector((POST_XS[0], ry, 1.48)), Vector((0.0, ry, 1.48)), Vector((POST_XS[-1], ry, 1.48))],
            [0.015, 0.015, 0.015], 4, MAT_IRON, wire_c0, wire_c1,
        )

        # 4) 6 overlapping irregular sculpted vine-plant foliage billows along each row
        # (natural plant-to-plant rhythm, zero extruded caterpillar tubes!)
        n_billows = 6
        for bi in range(n_billows):
            bs = r_seed + bi * 19.3 + 120.0
            bt = (bi + 0.5) / n_billows
            bx = lerp(-ROW_HALF_LEN + 0.85, ROW_HALF_LEN - 0.85, bt) + (hash1(bs + 1.1, SEED) - 0.5) * 0.32
            by = ry + (hash1(bs + 2.3, SEED) - 0.5) * 0.14
            bz = lerp(1.28, 1.50, hash1(bs + 3.7, SEED))
            end_s = 0.86 if (bi == 0 or bi == n_billows - 1) else 1.0
            rx = lerp(1.26, 1.52, hash1(bs + 5.1, SEED)) * end_s
            ry_b = lerp(0.36, 0.48, hash1(bs + 6.7, SEED))
            rz = lerp(0.56, 0.72, hash1(bs + 8.3, SEED))
            _add_vine_foliage_billow(
                bm, uv_layer, col_layer, Vector((bx, by, bz)), rx, ry_b, rz,
                bs, row_warm, n_lon=8, n_lat=4, is_crown_tuft=False,
            )

        # 5) 4 smaller airy sunlit crown-shoot tufts perched organically along each row crest
        for ci in range(4):
            cs = r_seed + ci * 23.1 + 300.0
            cx = lerp(-ROW_HALF_LEN + 1.15, ROW_HALF_LEN - 1.15, (ci + 0.5) / 4.0) + (hash1(cs + 1.7, SEED) - 0.5) * 0.75
            cy = ry + (hash1(cs + 3.1, SEED) - 0.5) * 0.24
            cz = lerp(1.78, 2.02, hash1(cs + 4.9, SEED))
            _add_vine_foliage_billow(
                bm, uv_layer, col_layer, Vector((cx, cy, cz)),
                lerp(0.55, 0.80, hash1(cs + 6.1, SEED)),
                lerp(0.24, 0.34, hash1(cs + 7.3, SEED)),
                lerp(0.26, 0.36, hash1(cs + 8.9, SEED)),
                cs, row_warm, n_lon=6, n_lat=3, is_crown_tuft=True,
            )

        # 6) Subtle tucked wine-grape cluster accents peeking beneath the canopy skirt
        for gi in range(2 if r_idx in (1, 2, 3) else 3):
            gs = r_seed + gi * 31.7 + 500.0
            gx = lerp(-4.8, 4.8, (gi + 0.4) / 3.0) + (hash1(gs + 1.3, SEED) - 0.5) * 1.1
            side = -1.0 if ((r_idx + gi) % 2 == 0) else 1.0
            gy = ry + side * 0.26
            gz = lerp(0.76, 0.90, hash1(gs + 2.9, SEED))
            _add_midground_grape_accent(bm, uv_layer, col_layer, Vector((gx, gy, gz)), lerp(0.95, 1.20, hash1(gs + 5.1, SEED)))

    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY")

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for m in (wood_mat, leaf_mat, iron_mat, grape_mat):
        mesh.materials.append(m)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


# ---------------------------------------------------------------------------
# Export & strict verification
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
            pbr["roughnessFactor"] = 0.82 if "Leaf" in mname else 0.84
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
    assert c0_min >= 0.27, f"COLOR_0 floor {c0_min:.4f}"
    assert abs(mins[1] - BURIED_Z) < 0.05, f"buried depth {mins[1]:.3f}"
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
# Warm Tuscan daylight previews
# ---------------------------------------------------------------------------


def _flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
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
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def render_previews(obj: bpy.types.Object) -> list[str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720

    world = bpy.data.worlds.new("VineClumpWorld")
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
    sun_o = bpy.data.objects.new("Sun", sun_d)
    sun_o.rotation_euler = Vector((-0.42, 0.50, -0.75)).normalized().to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(sun_o)

    fill_d = bpy.data.lights.new("Fill", type="SUN")
    fill_d.energy = 1.15
    fill_d.color = (0.80, 0.89, 1.0)
    fill_o = bpy.data.objects.new("Fill", fill_d)
    fill_o.rotation_euler = Vector((0.55, -0.60, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(fill_o)

    soil_mat = _flat_mat("SoilPreview", (0.34, 0.25, 0.16, 1.0))
    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.data.materials.append(soil_mat)

    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 38.0
    cam_o = bpy.data.objects.new("Cam", cam_d)
    cam_o.location = Vector((11.5, -14.8, 6.2))
    cam_o.rotation_euler = (Vector((0.0, 0.0, 1.05)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    p1 = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final.png")
    scene.render.filepath = p1
    bpy.ops.render.render(write_still=True)

    # Low rider's-eye angle showing open trunk zone + clean soil seating (no timber beams!)
    cam_o.location = Vector((10.5, -11.5, 2.2))
    cam_o.rotation_euler = (Vector((0.0, -1.5, 1.15)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    p2 = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_low.png")
    scene.render.filepath = p2
    bpy.ops.render.render(write_still=True)

    for o in (sun_o, fill_o, ground, cam_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return [p1, p2]


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    post_path = os.path.join(TEX_DIR, POST_TEX)
    leaf_path = os.path.join(TEX_DIR, LEAF_TEX)
    iron_path = os.path.join(TEX_DIR, IRON_TEX)
    for p in (post_path, leaf_path, iron_path):
        if not os.path.isfile(p):
            raise FileNotFoundError(f"missing shared texture {p}")
    wood_mat, leaf_mat, iron_mat, grape_mat = make_materials(post_path, leaf_path, iron_path)
    obj = build_vine_clump(wood_mat, leaf_mat, iron_mat, grape_mat)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    prevs = render_previews(obj)
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    for p in prevs:
        print(f"PREVIEW: {p}")
    print("PP_VINE_CLUMP_A_ORGANIC_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
