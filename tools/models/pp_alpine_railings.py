# SPDX-License-Identifier: CC0-1.0
"""Modular 4.00 m alpine roadside railing & pass-barrier kit for Penguin Pass.

Authors three distinct Swiss/Austrian mountain-pass barrier families (each with a
primary + weighted `variant_of` sibling, exact 4.00 m tileable span along glTF X
`-2.00..+2.00 m`, deeply buried roots/skirts to `Y = -1.25 m`, `origin_at_base: false`):

1. `pp_alpine_parapet` & `pp_alpine_parapet_b` (`RoadFurniture::Parapet`):
   Heavy battered dry-laid alpine granite pass parapet (~0.92 m tall) with beveled
   granite coping slabs, drainage weep-slots, and stepped stone buttress piers
   (variant B adds an arched alpine overlook embrasure / twin pier cap).
2. `pp_pass_bollards` & `pp_pass_bollards_b` (`RoadFurniture::PassBollards`):
   Iconic Swiss/Italian alpine pass raw granite guide stones (*Prellsteine*, ~0.90 m tall,
   1 bollard per 4.0 m span -> 4.0 m center-to-center spacing) linked by a sagging
   forged-iron catenary chain with chunky alternating 3D links meeting seamlessly at
   `X = ±2.00 m` (variant A is pure dressed granite + forged-iron collar/chain;
   variant B adds a dark-iron framed amber roadside reflector inset).
3. `pp_timber_guardrail` & `pp_timber_guardrail_b` (`RoadFurniture::TimberRail`):
   Authentic Alpine forest-gorge heavy larch timber-faced steel guardrail (~0.88 m tall)
   bolted to dark forged-iron I-posts (buried to `-1.25 m`) with steel backing strap
   (variant B adds crisp alpine amber/white chevron reflector tabs).

Reuses shared read-only textures from `godot/assets/penguin-pass/textures/`:
`mat_alpine_stone.png`, `mat_granite_curb.png`, `fence_timber.png`, `mat_forged_iron.png`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_alpine_railings.py"
"""

from __future__ import annotations

import json
import math
import os

import bmesh
import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

HALF_SPAN = 2.00
ROOT_Z = -1.25

SHARED_TEXTURES = {
    "stone": "mat_alpine_stone.png",
    "curb": "mat_granite_curb.png",
    "timber": "fence_timber.png",
    "iron": "mat_forged_iron.png",
}

MAT_STONE = 0
MAT_CURB = 1
MAT_TIMBER = 2
MAT_IRON = 3
MAT_SAFETY_RED = 4
MAT_SAFETY_WHITE = 5
MAT_AMBER = 6

MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("AlpineStone", "stone", None),
    ("GraniteCoping", "curb", None),
    ("LarchTimber", "timber", None),
    ("ForgedIron", "iron", None),
    ("PassSafetyRed", None, 0xC63C34),
    ("PassSafetyWhite", None, 0xE6EAEF),
    ("ReflectorAmber", None, 0xE4A632),
]


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (((h >> 16) & 0xFF) / 255.0, ((h >> 8) & 0xFF) / 255.0, (h & 0xFF) / 255.0)


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(
    v: float, r_mul: float = 1.0, g_mul: float = 1.0, b_mul: float = 1.0
) -> tuple[float, float, float, float]:
    v = max(0.68, min(1.0, v))
    return (
        max(0.66, clamp01(v * r_mul)),
        max(0.66, clamp01(v * g_mul)),
        max(0.66, clamp01(v * b_mul)),
        1.0,
    )


def load_shared_textures() -> dict[str, str]:
    out: dict[str, str] = {}
    for k, fname in SHARED_TEXTURES.items():
        p = os.path.join(TEX_DIR, fname)
        if not os.path.isfile(p):
            raise FileNotFoundError(f"Missing shared texture: {p}")
        out[k] = p
    return out


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    img_cache: dict[str, bpy.types.Image] = {}
    for name, tex_key, flat_hex in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=name)
        mat.use_nodes = True
        mat.use_backface_culling = True
        nt = mat.node_tree
        nt.nodes.clear()
        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Col"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0

        if tex_key is not None:
            tex_n = nt.nodes.new("ShaderNodeTexImage")
            p = tex_paths[tex_key]
            if p not in img_cache:
                img = bpy.data.images.load(p, check_existing=True)
                img.colorspace_settings.name = "sRGB"
                img_cache[p] = img
            tex_n.image = img_cache[p]
            nt.links.new(tex_n.outputs["Color"], mix.inputs["A"])
        else:
            rgb = nt.nodes.new("ShaderNodeRGB")
            rgb.outputs["Color"].default_value = hex_lin_rgba(flat_hex or 0xCCCCCC)
            nt.links.new(rgb.outputs["Color"], mix.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        mats.append(mat)
    return mats


def _box_uv(p: Vector, n: Vector, scale: float = 0.45) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ax >= ay:
        return (p.y * scale, p.z * scale)
    return (p.x * scale, p.z * scale)


def add_face(bm, uv, col, verts, expected_out: Vector, mat_idx: int, colors, uv_scale: float = 0.45):
    if len(verts) < 3:
        return None
    n = (verts[1].co - verts[0].co).cross(verts[2].co - verts[0].co)
    if n.length_squared < 1e-12:
        return None
    if n.dot(expected_out) < 0.0:
        verts = list(reversed(verts))
        colors = list(reversed(colors))
        n = -n
    n = n.normalized()
    try:
        f = bm.faces.new(verts)
    except ValueError:
        return None
    f.material_index = mat_idx
    f.smooth = True
    for i, loop in enumerate(f.loops):
        loop[uv].uv = _box_uv(loop.vert.co, n, uv_scale)
        loop[col] = colors[i]
    return f


def add_box(bm, uv, col, x0, x1, y0, y1, z0, z1, mat_idx, c_bot, c_top, uv_scale: float = 0.45) -> None:
    if x1 <= x0 + 1e-5 or y1 <= y0 + 1e-5 or z1 <= z0 + 1e-5:
        return
    pts = [
        Vector((x0, y0, z0)), Vector((x1, y0, z0)), Vector((x1, y1, z0)), Vector((x0, y1, z0)),
        Vector((x0, y0, z1)), Vector((x1, y0, z1)), Vector((x1, y1, z1)), Vector((x0, y1, z1)),
    ]
    vs = [bm.verts.new(p) for p in pts]
    cs = [c_bot] * 4 + [c_top] * 4
    for idxs, out_n in (
        ([0, 3, 2, 1], Vector((0, 0, -1))),
        ([4, 5, 6, 7], Vector((0, 0, 1))),
        ([0, 1, 5, 4], Vector((0, -1, 0))),
        ([1, 2, 6, 5], Vector((1, 0, 0))),
        ([2, 3, 7, 6], Vector((0, 1, 0))),
        ([3, 0, 4, 7], Vector((-1, 0, 0))),
    ):
        add_face(bm, uv, col, [vs[i] for i in idxs], out_n, mat_idx, [cs[i] for i in idxs], uv_scale)


def add_tapered_prism_z(
    bm, uv, col, x0_b, x1_b, y0_b, y1_b, z0, x0_t, x1_t, y0_t, y1_t, z1, mat_idx, c_bot, c_top, uv_scale: float = 0.45
) -> None:
    pts = [
        Vector((x0_b, y0_b, z0)), Vector((x1_b, y0_b, z0)), Vector((x1_b, y1_b, z0)), Vector((x0_b, y1_b, z0)),
        Vector((x0_t, y0_t, z1)), Vector((x1_t, y0_t, z1)), Vector((x1_t, y1_t, z1)), Vector((x0_t, y1_t, z1)),
    ]
    vs = [bm.verts.new(p) for p in pts]
    cs = [c_bot] * 4 + [c_top] * 4
    ctr = sum(pts, Vector((0, 0, 0))) / 8.0
    for idxs in ([0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]):
        fc = sum((pts[i] for i in idxs), Vector((0, 0, 0))) / 4.0
        add_face(bm, uv, col, [vs[i] for i in idxs], fc - ctr, mat_idx, [cs[i] for i in idxs], uv_scale)


def add_cylinder(bm, uv, col, p0: Vector, p1: Vector, r0: float, r1: float, segs: int, mat_idx: int, c_bot, c_top) -> None:
    d = p1 - p0
    if d.length < 1e-5:
        return
    ax = d.normalized()
    up = Vector((0, 0, 1)) if abs(ax.z) < 0.92 else Vector((1, 0, 0))
    u = ax.cross(up).normalized()
    v = ax.cross(u).normalized()
    r0v = [bm.verts.new(p0 + (u * math.cos(2 * math.pi * i / segs) + v * math.sin(2 * math.pi * i / segs)) * r0) for i in range(segs)]
    r1v = [bm.verts.new(p1 + (u * math.cos(2 * math.pi * i / segs) + v * math.sin(2 * math.pi * i / segs)) * r1) for i in range(segs)]
    add_face(bm, uv, col, list(reversed(r0v)), -ax, mat_idx, [c_bot] * segs)
    add_face(bm, uv, col, r1v, ax, mat_idx, [c_top] * segs)
    for i in range(segs):
        j = (i + 1) % segs
        ang = 2 * math.pi * (i + 0.5) / segs
        out_n = u * math.cos(ang) + v * math.sin(ang)
        add_face(bm, uv, col, [r0v[i], r0v[j], r1v[j], r1v[i]], out_n, mat_idx, [c_bot, c_bot, c_top, c_top])


def _finalize(bm: bmesh.types.BMesh, mats: list[bpy.types.Material], asset_id: str) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(asset_id)
    bm.to_mesh(mesh)
    bm.free()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for m in mats:
        mesh.materials.append(m)
    obj = bpy.data.objects.new(asset_id, mesh)
    bpy.context.collection.objects.link(obj)
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(44.0)
    mod.use_edge_sharp = True
    return obj


# ---------------------------------------------------------------------------
# 1) Alpine Mountain-Pass Granite Parapet (`pp_alpine_parapet` & `_b`)
# ---------------------------------------------------------------------------


def build_alpine_parapet(mats: list[bpy.types.Material], asset_id: str, variant_b: bool = False) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    c_st_deep = ao_col(0.74, 0.96, 0.98, 1.02)
    c_st_lo = ao_col(0.84, 0.98, 0.99, 1.01)
    c_st_hi = ao_col(0.98, 1.00, 1.00, 1.00)
    c_cap_lo = ao_col(0.88, 0.98, 0.99, 1.00)
    c_cap_hi = ao_col(1.00, 1.00, 1.00, 1.00)

    # Buried retaining foundation skirt (-2.00..+2.00 m exact tileable span)
    add_box(bm, uv, col, -HALF_SPAN, HALF_SPAN, -0.34, 0.34, ROOT_Z, 0.02, MAT_STONE, c_st_deep, c_st_lo, 0.35)

    if not variant_b:
        # Solid battered alpine masonry parapet wall (Z = 0.0..0.80 m)
        add_tapered_prism_z(
            bm, uv, col,
            -HALF_SPAN, HALF_SPAN, -0.32, 0.32, 0.0,
            -HALF_SPAN, HALF_SPAN, -0.24, 0.24, 0.80,
            MAT_STONE, c_st_lo, c_st_hi, 0.38,
        )
        # Chunky segmented beveled granite coping slabs across the top (4 slabs per 4 m)
        for i in range(4):
            x0 = -HALF_SPAN + i * 1.0 + 0.015
            x1 = x0 + 0.97
            add_tapered_prism_z(
                bm, uv, col,
                x0, x1, -0.29, 0.29, 0.79,
                x0 + 0.03, x1 - 0.03, -0.25, 0.25, 0.93,
                MAT_CURB, c_cap_lo, c_cap_hi, 0.45,
            )
        # Stepped mountain-pass stone buttress pier at X = -1.78 m (tiles every 4 m!)
        add_tapered_prism_z(
            bm, uv, col,
            -2.00, -1.48, -0.38, 0.38, -0.40,
            -2.00, -1.52, -0.32, 0.32, 0.98,
            MAT_STONE, c_st_lo, c_st_hi, 0.38,
        )
        add_tapered_prism_z(
            bm, uv, col,
            -2.00, -1.46, -0.36, 0.36, 0.96,
            -1.98, -1.50, -0.29, 0.29, 1.08,
            MAT_CURB, c_cap_lo, c_cap_hi, 0.45,
        )
    else:
        # Variant B: Crenellated / stepped pass overlook parapet with recessed middle bay + stone drainage scupper!
        # Lower base wall (Z = 0.0..0.46 m)
        add_tapered_prism_z(
            bm, uv, col,
            -HALF_SPAN, HALF_SPAN, -0.32, 0.32, 0.0,
            -HALF_SPAN, HALF_SPAN, -0.26, 0.26, 0.48,
            MAT_STONE, c_st_lo, c_st_hi, 0.38,
        )
        # Flanking solid wall sections leaving a crisp 1.40 m wide dipped overlook sill in the middle
        for sx0, sx1 in ((-HALF_SPAN, -0.72), (0.72, HALF_SPAN)):
            add_tapered_prism_z(
                bm, uv, col,
                sx0, sx1, -0.27, 0.27, 0.46,
                sx0, sx1, -0.23, 0.23, 0.84,
                MAT_STONE, c_st_lo, c_st_hi, 0.38,
            )
            add_tapered_prism_z(
                bm, uv, col,
                sx0 + 0.01, sx1 - 0.01, -0.29, 0.29, 0.83,
                sx0 + 0.03, sx1 - 0.03, -0.24, 0.24, 0.96,
                MAT_CURB, c_cap_lo, c_cap_hi, 0.45,
            )
        # Center overlook coping sill + heavy forged-iron bar rail spanning the viewing dip!
        add_tapered_prism_z(
            bm, uv, col,
            -0.74, 0.74, -0.29, 0.29, 0.46,
            -0.72, 0.72, -0.25, 0.25, 0.58,
            MAT_CURB, c_cap_lo, c_cap_hi, 0.45,
        )
        add_cylinder(
            bm, uv, col,
            Vector((-0.78, 0.0, 0.84)), Vector((0.78, 0.0, 0.84)),
            0.048, 0.048, 8, MAT_IRON, ao_col(0.80), ao_col(0.96),
        )

    return _finalize(bm, mats, asset_id)


# ---------------------------------------------------------------------------
# 2) Swiss Pass Granite Bollards / Prellsteine (`pp_pass_bollards` & `_b`)
# ---------------------------------------------------------------------------


def add_oriented_box(
    bm,
    uv,
    col,
    center: Vector,
    ax: Vector,
    ay: Vector,
    az: Vector,
    hx: float,
    hy: float,
    hz: float,
    mat_idx: int,
    c_bot,
    c_top,
    uv_scale: float = 0.5,
) -> None:
    """Create a solid outward-wound oriented box in frame `(ax, ay, az)`."""
    pts = [
        center + ax * sx * hx + ay * sy * hy + az * sz * hz
        for sz in (-1.0, 1.0)
        for sx, sy in ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0))
    ]
    vs = [bm.verts.new(p) for p in pts]
    cs = [c_bot] * 4 + [c_top] * 4
    for idxs, out_n in (
        ([0, 3, 2, 1], -az),
        ([4, 5, 6, 7], az),
        ([0, 1, 5, 4], -ay),
        ([1, 2, 6, 5], ax),
        ([2, 3, 7, 6], ay),
        ([3, 0, 4, 7], -ax),
    ):
        add_face(bm, uv, col, [vs[i] for i in idxs], out_n, mat_idx, [cs[i] for i in idxs], uv_scale)


def _add_chain_link(
    bm,
    uv,
    col,
    center: Vector,
    tangent: Vector,
    twist_90: bool,
    length: float,
    width: float,
    bar: float,
    mat_idx: int,
    c_bot,
    c_top,
) -> None:
    """Chunky 4-bar solid forged-iron oval/stadium chain link along `tangent`."""
    ax = tangent.normalized()
    ref = Vector((0.0, 1.0, 0.0)) if twist_90 else Vector((0.0, 0.0, 1.0))
    ay = ref - ax * ref.dot(ax)
    if ay.length < 1e-4:
        ay = Vector((0.0, 1.0, 0.0))
    else:
        ay = ay.normalized()
    az = ax.cross(ay).normalized()

    half_l = 0.5 * length
    half_w = 0.5 * width
    hb = 0.5 * bar
    inner_half_l = max(hb, half_l - bar)
    inner_half_w = max(hb, half_w - bar)

    # Two long side rails along ax
    for s in (-1.0, 1.0):
        add_oriented_box(
            bm, uv, col,
            center + ay * (s * (half_w - hb)),
            ax, ay, az,
            half_l, hb, hb,
            mat_idx, c_bot, c_top,
        )
    # Two end bars closing the loop along ay
    for s in (-1.0, 1.0):
        add_oriented_box(
            bm, uv, col,
            center + ax * (s * (inner_half_l + hb)),
            ax, ay, az,
            hb, inner_half_w, hb,
            mat_idx, c_bot, c_top,
        )


def build_pass_bollards(mats: list[bpy.types.Material], asset_id: str, variant_b: bool = False) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    c_st_deep = ao_col(0.74, 0.96, 0.98, 1.02)
    c_st_lo = ao_col(0.85, 0.98, 0.99, 1.01)
    c_st_hi = ao_col(1.00, 1.00, 1.00, 1.00)
    c_ir_lo = ao_col(0.76, 0.96, 0.98, 1.02)
    c_ir_hi = ao_col(0.95, 0.98, 1.00, 1.02)

    # Single chunky raw alpine granite pass bollard centered at X = 0.0 (exact 4.0 m spacing!)
    bx = 0.0
    # Buried granite root anchor down to Z = -1.25 m
    add_box(bm, uv, col, bx - 0.21, bx + 0.21, -0.21, 0.21, ROOT_Z, 0.05, MAT_STONE, c_st_deep, c_st_lo, 0.45)
    # Stepped granite base plinth collar (Z = 0.00..0.14 m)
    add_tapered_prism_z(
        bm, uv, col,
        bx - 0.235, bx + 0.235, -0.225, 0.225, 0.0,
        bx - 0.205, bx + 0.205, -0.195, 0.195, 0.14,
        MAT_STONE, c_st_lo, c_st_hi, 0.48,
    )
    # Tapered trapezoidal raw alpine granite bollard shaft (Z = 0.12..0.72 m)
    add_tapered_prism_z(
        bm, uv, col,
        bx - 0.205, bx + 0.205, -0.195, 0.195, 0.12,
        bx - 0.155, bx + 0.155, -0.15, 0.15, 0.72,
        MAT_CURB, c_st_lo, c_st_hi, 0.50,
    )
    # Classic chamfered raw granite pyramid cap (no red/white Santa hat!)
    cap_top_z = 0.93 if variant_b else 0.90
    add_tapered_prism_z(
        bm, uv, col,
        bx - 0.156, bx + 0.156, -0.151, 0.151, 0.71,
        bx - 0.102, bx + 0.102, -0.098, 0.098, cap_top_z,
        MAT_CURB, c_st_lo, c_st_hi, 0.50,
    )

    # Heavy forged-iron collar band around the upper shaft + twin chain clevis brackets
    attach_z = 0.64
    add_box(bm, uv, col, -0.172, 0.172, -0.168, 0.168, attach_z - 0.042, attach_z + 0.042, MAT_IRON, c_ir_lo, c_ir_hi, 0.5)
    for side in (-1.0, 1.0):
        x0 = min(side * 0.165, side * 0.245)
        x1 = max(side * 0.165, side * 0.245)
        add_box(bm, uv, col, x0, x1, -0.036, 0.036, attach_z - 0.036, attach_z + 0.036, MAT_IRON, c_ir_lo, c_ir_hi, 0.5)

    # Variant B: subtle dark-iron framed amber mountain reflector plaque inset on road faces
    if variant_b:
        for sy in (-1.0, 1.0):
            y_in = sy * 0.155
            y_bezel = sy * 0.185
            y_lens = sy * 0.193
            add_box(
                bm, uv, col,
                -0.072, 0.072, min(y_in, y_bezel), max(y_in, y_bezel), 0.39, 0.53,
                MAT_IRON, c_ir_lo, c_ir_hi, 0.5,
            )
            add_box(
                bm, uv, col,
                -0.052, 0.052, min(y_bezel, y_lens), max(y_bezel, y_lens), 0.41, 0.51,
                MAT_AMBER, ao_col(0.90), ao_col(1.00), 0.5,
            )

    # Sagging forged-iron catenary chain connecting bollard to bollard across -2.00..+2.00 m.
    # Zero slope at X = ±2.00 m (z = 0.44 m) so adjacent 4.0 m spans join smoothly!
    attach_x = 0.22
    sag_z = 0.44
    sag_amp = attach_z - sag_z
    span_half = HALF_SPAN - attach_x
    links_per_side = 8

    def chain_z(ax_abs: float) -> float:
        u = max(0.0, min(1.0, (HALF_SPAN - ax_abs) / span_half))
        return sag_z + sag_amp * (u * u)

    def chain_dz_dx(x_val: float) -> float:
        ax_abs = abs(x_val)
        u = max(0.0, min(1.0, (HALF_SPAN - ax_abs) / span_half))
        sign = 1.0 if x_val >= 0.0 else -1.0
        return -sign * (2.0 * sag_amp / span_half) * u

    step_x = span_half / links_per_side
    link_len = step_x * 1.24  # interlocking overlap between adjacent links
    link_w = 0.092
    link_bar = 0.028

    for side in (-1.0, 1.0):
        for i in range(links_per_side):
            x_abs = attach_x + (i + 0.5) * step_x
            xc = side * x_abs
            zc = chain_z(x_abs)
            dz = chain_dz_dx(xc)
            tangent = Vector((1.0, 0.0, dz)).normalized()
            # Alternate 0/90 deg twist cleanly across X = ±2.00 seam (even i at seam on +X, odd on -X)
            twist = (i % 2 == 0) if side > 0.0 else (i % 2 == 1)
            _add_chain_link(
                bm, uv, col,
                Vector((xc, 0.0, zc)),
                tangent,
                twist,
                link_len,
                link_w,
                link_bar,
                MAT_IRON,
                c_ir_lo,
                c_ir_hi,
            )

    return _finalize(bm, mats, asset_id)


# ---------------------------------------------------------------------------
# 3) Heavy Alpine Timber-Faced Steel Guardrail (`pp_timber_guardrail` & `_b`)
# ---------------------------------------------------------------------------


def build_timber_guardrail(mats: list[bpy.types.Material], asset_id: str, variant_b: bool = False) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    c_wd_lo = ao_col(0.80, 0.98, 0.90, 0.78)
    c_wd_hi = ao_col(0.98, 1.00, 0.94, 0.84)
    c_ir_lo = ao_col(0.76, 0.96, 0.98, 1.02)
    c_ir_hi = ao_col(0.94, 0.98, 1.00, 1.02)

    # 2 heavy dark forged-iron I-posts per 4 m span (-1.00 m and +1.00 m -> seamless 2 m post spacing!)
    for px in (-1.00, 1.00):
        # Buried steel post root down to Z = -1.25 m
        add_box(bm, uv, col, px - 0.065, px + 0.065, -0.09, 0.09, ROOT_Z, 0.86, MAT_IRON, c_ir_lo, c_ir_hi, 0.5)
        # Front & rear I-beam flanges above ground
        add_box(bm, uv, col, px - 0.085, px + 0.085, -0.11, -0.06, -0.20, 0.88, MAT_IRON, c_ir_lo, c_ir_hi, 0.5)
        add_box(bm, uv, col, px - 0.085, px + 0.085, 0.06, 0.11, -0.20, 0.88, MAT_IRON, c_ir_lo, c_ir_hi, 0.5)
        # Timber spacer block between post & main guard beam
        add_box(bm, uv, col, px - 0.09, px + 0.09, -0.18, 0.18, 0.44, 0.78, MAT_IRON, c_ir_lo, c_ir_hi, 0.5)

    # Main heavy rounded-chamfer larch guard beam spanning full -2.00..+2.00 m
    add_cylinder(
        bm, uv, col,
        Vector((-HALF_SPAN, 0.0, 0.62)), Vector((HALF_SPAN, 0.0, 0.62)),
        0.135, 0.135, 8, MAT_TIMBER, c_wd_lo, c_wd_hi,
    )
    # Steel backing safety strap bolted along rear face of the timber beam
    add_box(bm, uv, col, -HALF_SPAN, HALF_SPAN, -0.145, -0.095, 0.55, 0.69, MAT_IRON, c_ir_lo, c_ir_hi, 0.5)
    # Secondary lower rub-rail beam (classic Austrian/Swiss alpine pass timber double-rail!)
    add_box(bm, uv, col, -HALF_SPAN, HALF_SPAN, -0.12, 0.12, 0.24, 0.36, MAT_TIMBER, c_wd_lo, c_wd_hi, 0.45)

    # Crisp bolt-head plates on beam front face at each post
    for px in (-1.00, 1.00):
        add_box(bm, uv, col, px - 0.055, px + 0.055, 0.11, 0.165, 0.56, 0.68, MAT_IRON, c_ir_lo, c_ir_hi, 0.5)

    if variant_b:
        # Variant B: Crisp alpine amber & white reflector post caps on top of each I-post!
        for px in (-1.00, 1.00):
            add_box(bm, uv, col, px - 0.075, px + 0.075, -0.075, 0.075, 0.86, 1.04, MAT_SAFETY_WHITE, ao_col(0.92), ao_col(1.00), 0.5)
            add_box(bm, uv, col, px - 0.082, px + 0.082, -0.082, 0.082, 0.90, 0.98, MAT_AMBER, ao_col(0.90), ao_col(1.00), 0.5)

    return _finalize(bm, mats, asset_id)


def export_gltf(obj: bpy.types.Object, asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    out_path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_attributes=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_texture_dir="../textures",
        export_keep_originals=True,
    )
    with open(out_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    images = data.get("images", [])
    uri_to_idx: dict[str, int] = {}
    remap: dict[int, int] = {}
    new_images = []
    for i, img in enumerate(images):
        rel = f"../textures/{os.path.basename(img.get('uri', ''))}"
        if rel not in uri_to_idx:
            uri_to_idx[rel] = len(new_images)
            ni = dict(img)
            ni["uri"] = rel
            new_images.append(ni)
        remap[i] = uri_to_idx[rel]
    if images:
        data["images"] = new_images
        for tex in data.get("textures", []):
            if "source" in tex and tex["source"] in remap:
                tex["source"] = remap[tex["source"]]
    used_ext = set(data.get("extensionsUsed", []))
    used_ext.add("KHR_materials_specular")
    data["extensionsUsed"] = sorted(used_ext)
    for m in data.get("materials", []):
        m["doubleSided"] = False
        m["alphaMode"] = "OPAQUE"
        m.pop("alphaCutoff", None)
        pbr = m.setdefault("pbrMetallicRoughness", {})
        pbr["roughnessFactor"] = 0.96
        pbr["metallicFactor"] = 0.0
        m.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}
    for mesh in data.get("meshes", []):
        for prim in mesh.get("primitives", []):
            prim.get("attributes", {}).pop("COLOR_1", None)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return out_path


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.95
    return m


def _aim_camera(cam, loc: Vector, target: Vector, lens: float = 42.0) -> None:
    cam.location = loc
    cam.data.lens = lens
    cam.rotation_euler = (target - loc).to_track_quat("-Z", "Y").to_euler()


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = []
    for p in paths:
        im = bpy.data.images.load(p)
        w, h = im.size[0], im.size[1]
        imgs.append(np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4))
        bpy.data.images.remove(im)
    h, w, _ = imgs[0].shape
    canvas = np.zeros((h * 2, w * 2, 4), dtype=np.float32)
    canvas[h:, :w] = imgs[0]
    canvas[h:, w:] = imgs[1]
    canvas[:h, :w] = imgs[2]
    canvas[:h, w:] = imgs[3]
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08
    out_img = bpy.data.images.new("_sheet", w * 2, h * 2, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)


def render_kit_preview(objs: dict[str, bpy.types.Object]) -> str:
    """Renders 4-panel preview: Parapets (top-left), Bollards (top-right), Timber Rails (bottom-left), All 3 lined up (bottom-right)."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, "pp_alpine_railings.png")

    # Arrange each pair chained end-to-end (-2.00 and +2.00 -> 8.0 m seamless run) in 3 parallel rows
    objs["pp_alpine_parapet"].location = Vector((-2.0, -3.0, 0.0))
    objs["pp_alpine_parapet_b"].location = Vector((2.0, -3.0, 0.0))
    objs["pp_pass_bollards"].location = Vector((-2.0, 0.0, 0.0))
    objs["pp_pass_bollards_b"].location = Vector((2.0, 0.0, 0.0))
    objs["pp_timber_guardrail"].location = Vector((-2.0, 3.0, 0.0))
    objs["pp_timber_guardrail_b"].location = Vector((2.0, 3.0, 0.0))

    created = []
    bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0, 0, 0))
    ground = bpy.context.active_object
    ground.data.materials.append(_make_simple_mat("RoadVerge", hex_lin_rgba(0x7B868F)))
    created.append(ground)

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 640
    scene.render.resolution_y = 400
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_lin_rgba(0x88ADC9)
        bg.inputs[1].default_value = 0.90

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.7
    sun.data.color = (1.0, 0.96, 0.90)
    sun.rotation_euler = (math.radians(44), 0.0, math.radians(140))
    created.append(sun)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    scene.camera = cam
    created.append(cam)

    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_railings_{i}.png") for i in range(4)]

    def show_only(keys: set[str]):
        for k, o in objs.items():
            o.hide_render = k not in keys

    panels = [
        ({"pp_alpine_parapet", "pp_alpine_parapet_b"}, Vector((4.2, 2.2, 2.1)), Vector((0.0, -3.0, 0.45)), 38.0),
        ({"pp_pass_bollards", "pp_pass_bollards_b"}, Vector((4.2, 5.2, 2.1)), Vector((0.0, 0.0, 0.45)), 38.0),
        ({"pp_timber_guardrail", "pp_timber_guardrail_b"}, Vector((4.2, 8.2, 2.1)), Vector((0.0, 3.0, 0.45)), 38.0),
        (set(objs.keys()), Vector((8.2, 7.6, 5.2)), Vector((0.0, 0.0, 0.45)), 34.0),
    ]
    for i, (keys, loc, tgt, lens) in enumerate(panels):
        show_only(keys)
        _aim_camera(cam, loc, tgt, lens)
        scene.render.filepath = tmps[i]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)

    _stitch_2x2(tmps, out_path)
    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    tex_paths = load_shared_textures()
    mats = make_materials(tex_paths)

    builders = [
        ("pp_alpine_parapet", build_alpine_parapet, False),
        ("pp_alpine_parapet_b", build_alpine_parapet, True),
        ("pp_pass_bollards", build_pass_bollards, False),
        ("pp_pass_bollards_b", build_pass_bollards, True),
        ("pp_timber_guardrail", build_timber_guardrail, False),
        ("pp_timber_guardrail_b", build_timber_guardrail, True),
    ]
    objs: dict[str, bpy.types.Object] = {}
    for asset_id, fn, var_b in builders:
        obj = fn(mats, asset_id, variant_b=var_b)
        p = export_gltf(obj, asset_id)
        objs[asset_id] = obj
        print(f"exported {asset_id} -> {p}")

    prev = render_kit_preview(objs)
    print(f"Preview: {prev}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
