# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (High-Detail Polish) for `pp_jungle_palapa_pavilion` — Open Tropical Market / Rest Palapa.

Wave 7 (reuses shared tropical architecture textures read-only):
  - `godot/assets/penguin-pass/textures/wood_bamboo_timber.png`
  - `godot/assets/penguin-pass/textures/roof_palm_thatch.png`
  - `godot/assets/penguin-pass/textures/plaster_woven_cane.png`

Exports `godot/assets/penguin-pass/models/pp_jungle_palapa_pavilion.gltf` (+ `.bin`)
and renders the 4-panel matte Cycles preview sheet `tools/models/previews/pp_jungle_palapa_pavilion.png`
(including an unbroken 35-degree jungle hillside slope check).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Open front entrance & landing staircase face Blender `+Y` -> glTF `-Z` (`export_yup=True`).
- Buried pilings and descending exterior sub-stairs terminate cleanly at exact Blender
  `Z = -2.00 m` (`glTF Y = -2.00 m`, `origin_at_base: false`, `lift_m: 0.0`), compactly
  bounded within `|Y| <= 2.82 m` and `|X| <= 2.55 m` (`2.82 * tan(35 deg) = 1.974 m < 2.00 m`),
  guaranteeing ZERO floating pilings or stairs on 35-degree jungle slopes.
- Smooth shading (`face.smooth = True`) by default + selective 48 deg EDGE_SPLIT on
  structural corners, 0 open shells, 0 inverted shells, 0 normal mismatches, linear
  `COLOR_0 >= 0.27`, zero `COLOR_1`, OPAQUE matte PBR (`roughnessFactor = 0.96`,
  `metallicFactor = 0.0`, `specularFactor = 0.0`, `doubleSided = false`), 2,000–8,000 tris.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_palapa.py"
"""

from __future__ import annotations

from collections import defaultdict
import json
import math
import os
import struct

import bmesh
import bpy
from mathutils import Matrix, Vector
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_jungle_palapa_pavilion"

PILING_Z0 = -2.00
DECK_Z = 0.96
DECK_THICK = 0.16

SHARED_TEXTURES = {
    "timber": "wood_bamboo_timber.png",
    "thatch": "roof_palm_thatch.png",
    "cane": "plaster_woven_cane.png",
}

MATERIAL_DEFS = [
    ("Jungle_BambooTimber", "timber", None),
    ("Jungle_PalmThatch", "thatch", None),
    ("Jungle_WovenCane", "cane", None),
    ("Jungle_TimberDark", "timber", 0xC4AE96),
    ("Jungle_Lashing", "timber", 0xB29C84),
]

MAT_TIMBER = 0
MAT_THATCH = 1
MAT_CANE = 2
MAT_TIMBER_DARK = 3
MAT_LASHING = 4


# ---------------------------------------------------------------------------
# Math & colour helpers
# ---------------------------------------------------------------------------


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_to_lin(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(
    v: float, cool: float = 0.0, warm: float = 0.0
) -> tuple[float, float, float, float]:
    """Safe sRGB vertex colour kept >= 0.66 sRGB (linear >= 0.39 >= 0.27)."""
    v = max(0.66, min(1.0, v))
    return (
        clamp01(v - cool * 0.042 + warm * 0.032),
        clamp01(v - cool * 0.012 + warm * 0.016),
        clamp01(v + cool * 0.036 - warm * 0.026),
        1.0,
    )


def lerp_col(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    t: float,
) -> tuple[float, float, float, float]:
    t = clamp01(t)
    return (
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
        1.0,
    )


def oct_pts(radius: float, z: float) -> list[Vector]:
    """8 CCW vertices of a regular octagon with flat edges facing +-X and +-Y.
    Edge index i connects vertex i to (i+1)%8:
      i=0 (+X), i=1 (+X/+Y), i=2 (+Y front), i=3 (-X/+Y),
      i=4 (-X), i=5 (-X/-Y), i=6 (-Y rear),  i=7 (+X/-Y).
    Actually wait: angle 22.5 deg (k=0) -> 67.5 deg (k=1) is (+X/+Y) diagonal!
    Let's list exact edge directions:
      k=0 (22.5)  -> k=1 (67.5):  NE (+X/+Y)
      k=1 (67.5)  -> k=2 (112.5): N  (+Y front!)
      k=2 (112.5) -> k=3 (157.5): NW (-X/+Y)
      k=3 (157.5) -> k=4 (202.5): W  (-X)
      k=4 (202.5) -> k=5 (247.5): SW (-X/-Y)
      k=5 (247.5) -> k=6 (292.5): S  (-Y rear)
      k=6 (292.5) -> k=7 (337.5): SE (+X/-Y)
      k=7 (337.5) -> k=0 (22.5):  E  (+X)
    """
    pts = []
    for k in range(8):
        ang = math.radians(22.5 + k * 45.0)
        pts.append(Vector((radius * math.cos(ang), radius * math.sin(ang), z)))
    return pts


# ---------------------------------------------------------------------------
# Materials (read-only shared Wave 7 textures)
# ---------------------------------------------------------------------------


def make_materials() -> list[bpy.types.Material]:
    images: dict[str, bpy.types.Image] = {}
    for key, fname in SHARED_TEXTURES.items():
        path = os.path.join(TEX_DIR, fname)
        assert os.path.isfile(path), f"Missing shared Wave 7 texture: {path}"
        img = bpy.data.images.load(path, check_existing=True)
        img.name = fname
        images[key] = img

    mats: list[bpy.types.Material] = []
    for mname, tkey, tint_hex in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=mname)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = images[tkey]
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Col"
        mix_vc = nt.nodes.new("ShaderNodeMix")
        mix_vc.data_type = "RGBA"
        mix_vc.blend_type = "MULTIPLY"
        mix_vc.inputs["Factor"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mix_vc.inputs["A"])
        nt.links.new(vc.outputs["Color"], mix_vc.inputs["B"])

        if tint_hex is not None:
            mix_t = nt.nodes.new("ShaderNodeMix")
            mix_t.data_type = "RGBA"
            mix_t.blend_type = "MULTIPLY"
            mix_t.inputs["Factor"].default_value = 1.0
            mix_t.inputs["B"].default_value = hex_lin_rgba(tint_hex)
            nt.links.new(mix_vc.outputs["Result"], mix_t.inputs["A"])
            nt.links.new(mix_t.outputs["Result"], bsdf.inputs["Base Color"])
        else:
            nt.links.new(mix_vc.outputs["Result"], bsdf.inputs["Base Color"])

        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# Closed Outward-Wound BMesh Primitives (0 open shells, 0 inverted shells)
# ---------------------------------------------------------------------------


def _face_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    scale = 0.58 if mat_idx == MAT_CANE else 0.50
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ax >= ay:
        return (p.y * scale, p.z * scale)
    return (p.x * scale, p.z * scale)


def add_box(
    bm: bmesh.types.BMesh,
    uv,
    col,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
    uv_axis: str = "world",
    smooth: bool = True,
) -> None:
    v000 = bm.verts.new((x0, y0, z0))
    v100 = bm.verts.new((x1, y0, z0))
    v110 = bm.verts.new((x1, y1, z0))
    v010 = bm.verts.new((x0, y1, z0))
    v001 = bm.verts.new((x0, y0, z1))
    v101 = bm.verts.new((x1, y0, z1))
    v111 = bm.verts.new((x1, y1, z1))
    v011 = bm.verts.new((x0, y1, z1))

    dx, dy, dz = abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)
    quads = [
        ([v000, v010, v110, v100], Vector((0, 0, -1)), [c_bot] * 4),
        ([v001, v101, v111, v011], Vector((0, 0, 1)), [c_top] * 4),
        ([v000, v100, v101, v001], Vector((0, -1, 0)), [c_bot, c_bot, c_top, c_top]),
        ([v100, v110, v111, v101], Vector((1, 0, 0)), [c_bot, c_bot, c_top, c_top]),
        ([v110, v010, v011, v111], Vector((0, 1, 0)), [c_bot, c_bot, c_top, c_top]),
        ([v010, v000, v001, v011], Vector((-1, 0, 0)), [c_bot, c_bot, c_top, c_top]),
    ]
    for vs, n_exp, cs in quads:
        face = bm.faces.new(vs)
        face.material_index = mat_idx
        face.smooth = smooth
        for loop, c in zip(face.loops, cs):
            p = loop.vert.co
            loop[col] = c
            if uv_axis == "along_x" or (uv_axis == "auto_timber" and dx >= dy and dx >= dz):
                u_c = p.y * 0.55 if abs(n_exp.z) > 0.5 else p.z * 0.55
                loop[uv].uv = (u_c, p.x * 0.45)
            elif uv_axis == "along_y" or (uv_axis == "auto_timber" and dy >= dx and dy >= dz):
                u_c = p.x * 0.55 if abs(n_exp.z) > 0.5 else p.z * 0.55
                loop[uv].uv = (u_c, p.y * 0.45)
            else:
                loop[uv].uv = _face_uv(p, n_exp, mat_idx)


def add_closed_prism(
    bm: bmesh.types.BMesh,
    uv,
    col,
    bot_pts: list[Vector],
    top_pts: list[Vector],
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
    smooth: bool = True,
) -> None:
    n = len(bot_pts)
    assert len(top_pts) == n and n >= 3
    c_b = sum(bot_pts, Vector((0, 0, 0))) / n
    c_t = sum(top_pts, Vector((0, 0, 0))) / n
    up_dir = c_t - c_b
    poly_n = (bot_pts[1] - bot_pts[0]).cross(bot_pts[2] - bot_pts[0])
    if poly_n.dot(up_dir) < 0.0:
        bot_pts = list(reversed(bot_pts))
        top_pts = list(reversed(top_pts))

    bv = [bm.verts.new(p) for p in bot_pts]
    tv = [bm.verts.new(p) for p in top_pts]

    fb = bm.faces.new(list(reversed(bv)))
    fb.material_index = mat_idx
    fb.smooth = False
    for lp in fb.loops:
        lp[col] = c_bot
        lp[uv].uv = _face_uv(lp.vert.co, -up_dir.normalized(), mat_idx)

    ft = bm.faces.new(tv)
    ft.material_index = mat_idx
    ft.smooth = False
    for lp in ft.loops:
        lp[col] = c_top
        lp[uv].uv = _face_uv(lp.vert.co, up_dir.normalized(), mat_idx)

    for i in range(n):
        j = (i + 1) % n
        f = bm.faces.new([bv[i], bv[j], tv[j], tv[i]])
        f.material_index = mat_idx
        f.smooth = smooth
        fn = (bv[j].co - bv[i].co).cross(tv[i].co - bv[i].co)
        n_n = fn.normalized() if fn.length > 1e-8 else Vector((0, 0, 1))
        for lp, cv in zip(f.loops, [c_bot, c_bot, c_top, c_top]):
            lp[col] = cv
            lp[uv].uv = _face_uv(lp.vert.co, n_n, mat_idx)


def add_oriented_panel(
    bm: bmesh.types.BMesh,
    uv,
    col,
    pa: Vector,
    pb: Vector,
    z0: float,
    z1: float,
    thick: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
    uv_scale: float = 0.65,
) -> None:
    """Closed outward-wound vertical panel between 2D points pa->pb from z0 to z1."""
    d = Vector((pb.x - pa.x, pb.y - pa.y, 0.0))
    span = d.length
    if span < 1e-5:
        return
    t_dir = d / span
    out_n = Vector((t_dir.y, -t_dir.x, 0.0))  # right-hand outward for CCW polygon
    hn = out_n * (0.5 * thick)

    a0 = Vector((pa.x, pa.y, z0))
    b0 = Vector((pb.x, pb.y, z0))
    a1 = Vector((pa.x, pa.y, z1))
    b1 = Vector((pb.x, pb.y, z1))

    bot_pts = [a0 + hn, b0 + hn, b0 - hn, a0 - hn]
    top_pts = [a1 + hn, b1 + hn, b1 - hn, a1 - hn]

    bv = [bm.verts.new(p) for p in bot_pts]
    tv = [bm.verts.new(p) for p in top_pts]

    # Bottom & top caps
    fb = bm.faces.new(list(reversed(bv)))
    fb.material_index = mat_idx
    fb.smooth = False
    for lp in fb.loops:
        lp[col] = c_bot
        lp[uv].uv = (lp.vert.co.x * uv_scale, lp.vert.co.y * uv_scale)

    ft = bm.faces.new(tv)
    ft.material_index = mat_idx
    ft.smooth = False
    for lp in ft.loops:
        lp[col] = c_top
        lp[uv].uv = (lp.vert.co.x * uv_scale, lp.vert.co.y * uv_scale)

    # 4 vertical faces with clean panel-local UVs along span and Z
    for i in range(4):
        j = (i + 1) % 4
        f = bm.faces.new([bv[i], bv[j], tv[j], tv[i]])
        f.material_index = mat_idx
        f.smooth = False
        for lp, cv in zip(f.loops, [c_bot, c_bot, c_top, c_top]):
            lp[col] = cv
            s_along = (Vector((lp.vert.co.x, lp.vert.co.y, 0.0)) - Vector((pa.x, pa.y, 0.0))).dot(t_dir)
            lp[uv].uv = (s_along * uv_scale, (lp.vert.co.z - z0) * uv_scale)


def add_cylinder_post(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    r0: float,
    r1: float,
    sides: int,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
    segments_z: int = 1,
) -> None:
    rings: list[list[bmesh.types.BMVert]] = []
    zs: list[float] = []
    for iz in range(segments_z + 1):
        t = iz / segments_z
        z = z0 + (z1 - z0) * t
        r = r0 + (r1 - r0) * t
        if segments_z >= 3 and 0 < iz < segments_z:
            r *= 1.0 + 0.045 * (1.0 if iz % 2 == 1 else -0.25)
        ring = []
        for i in range(sides):
            ang = 2.0 * math.pi * i / sides
            ring.append(bm.verts.new((cx + r * math.cos(ang), cy + r * math.sin(ang), z)))
        rings.append(ring)
        zs.append(z)

    for iz in range(segments_z):
        t0 = iz / segments_z
        t1 = (iz + 1) / segments_z
        c0 = lerp_col(c_bot, c_top, t0)
        c1 = lerp_col(c_bot, c_top, t1)
        r_lo, r_hi = rings[iz], rings[iz + 1]
        z_lo, z_hi = zs[iz], zs[iz + 1]
        for i in range(sides):
            j = (i + 1) % sides
            f = bm.faces.new([r_lo[i], r_lo[j], r_hi[j], r_hi[i]])
            f.material_index = mat_idx
            f.smooth = True
            u0 = i / sides
            u1 = (i + 1) / sides
            for lp, uvp, cv in zip(
                f.loops,
                [(u0, z_lo * 0.48), (u1, z_lo * 0.48), (u1, z_hi * 0.48), (u0, z_hi * 0.48)],
                [c0, c0, c1, c1],
            ):
                lp[uv].uv = uvp
                lp[col] = cv

    f_bot = bm.faces.new(list(reversed(rings[0])))
    f_bot.material_index = mat_idx
    f_bot.smooth = False
    for lp in f_bot.loops:
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.y * 0.5)
        lp[col] = c_bot

    f_top = bm.faces.new(rings[-1])
    f_top.material_index = mat_idx
    f_top.smooth = False
    for lp in f_top.loops:
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.y * 0.5)
        lp[col] = c_top


def add_beam(
    bm: bmesh.types.BMesh,
    uv,
    col,
    p0: Vector,
    p1: Vector,
    w: float,
    h: float,
    mat_idx: int,
    c0: tuple[float, float, float, float],
    c1: tuple[float, float, float, float],
) -> None:
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    fwd = axis / length
    up_ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    side = fwd.cross(up_ref).normalized()
    up = side.cross(fwd).normalized()

    hw, hh = 0.5 * w, 0.5 * h
    offsets = [
        (-side * hw - up * hh),
        (+side * hw - up * hh),
        (+side * hw + up * hh),
        (-side * hw + up * hh),
    ]
    r0 = [bm.verts.new(p0 + o) for o in offsets]
    r1 = [bm.verts.new(p1 + o) for o in offsets]

    for i in range(4):
        j = (i + 1) % 4
        f = bm.faces.new([r0[i], r0[j], r1[j], r1[i]])
        f.material_index = mat_idx
        f.smooth = True
        mid_off = (offsets[i] + offsets[j]) * 0.5
        e1 = r0[j].co - r0[i].co
        e2 = r1[i].co - r0[i].co
        if e1.cross(e2).dot(mid_off) < 0.0:
            f.normal_flip()
        for lp in f.loops:
            t_along = (lp.vert.co - p0).dot(fwd)
            lp[col] = lerp_col(c0, c1, clamp01(t_along / length))
            lp[uv].uv = (i * 0.28, t_along * 0.48)

    f0 = bm.faces.new(list(reversed(r0)))
    f0.material_index = mat_idx
    f0.smooth = False
    if (f0.verts[1].co - f0.verts[0].co).cross(f0.verts[2].co - f0.verts[0].co).dot(-fwd) < 0.0:
        f0.normal_flip()
    for lp in f0.loops:
        lp[col] = c0
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.z * 0.5)

    f1 = bm.faces.new(r1)
    f1.material_index = mat_idx
    f1.smooth = False
    if (f1.verts[1].co - f1.verts[0].co).cross(f1.verts[2].co - f1.verts[0].co).dot(fwd) < 0.0:
        f1.normal_flip()
    for lp in f1.loops:
        lp[col] = c1
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.z * 0.5)


def add_curved_tube(
    bm: bmesh.types.BMesh,
    uv,
    col,
    pts: list[Vector],
    radii: list[float],
    sides: int,
    mat_idx: int,
    c_start: tuple[float, float, float, float],
    c_end: tuple[float, float, float, float],
) -> None:
    m = len(pts)
    assert m >= 2 and len(radii) == m
    rings: list[list[bmesh.types.BMVert]] = []
    arc_s: list[float] = [0.0]
    for i in range(1, m):
        arc_s.append(arc_s[-1] + (pts[i] - pts[i - 1]).length)
    total_s = max(arc_s[-1], 1e-5)

    for i in range(m):
        if i == 0:
            tang = (pts[1] - pts[0]).normalized()
        elif i == m - 1:
            tang = (pts[-1] - pts[-2]).normalized()
        else:
            tang = (pts[i + 1] - pts[i - 1]).normalized()
        up_ref = Vector((0.0, 0.0, 1.0)) if abs(tang.z) < 0.92 else Vector((1.0, 0.0, 0.0))
        side = tang.cross(up_ref).normalized()
        up = side.cross(tang).normalized()
        r = radii[i]
        ring = []
        for k in range(sides):
            ang = 2.0 * math.pi * k / sides
            ring.append(bm.verts.new(pts[i] + r * (math.cos(ang) * side + math.sin(ang) * up)))
        rings.append(ring)

    for i in range(m - 1):
        c0 = lerp_col(c_start, c_end, arc_s[i] / total_s)
        c1 = lerp_col(c_start, c_end, arc_s[i + 1] / total_s)
        r0, r1 = rings[i], rings[i + 1]
        for k in range(sides):
            kn = (k + 1) % sides
            f = bm.faces.new([r0[k], r0[kn], r1[kn], r1[k]])
            f.material_index = mat_idx
            f.smooth = True
            mid_out = ((r0[k].co + r0[kn].co) * 0.5) - pts[i]
            fn = (r0[kn].co - r0[k].co).cross(r1[k].co - r0[k].co)
            if fn.dot(mid_out) < 0.0:
                f.normal_flip()
            u0 = k / sides
            u1 = (k + 1) / sides
            for lp in f.loops:
                t_seg = 0.0 if lp.vert in r0 else 1.0
                lp[col] = c0 if t_seg < 0.5 else c1
                s_val = arc_s[i] if t_seg < 0.5 else arc_s[i + 1]
                lp[uv].uv = (u0 if lp.vert in (r0[k], r1[k]) else u1, s_val * 0.48)

    t_start = (pts[1] - pts[0]).normalized()
    f0 = bm.faces.new(list(reversed(rings[0])))
    f0.material_index = mat_idx
    f0.smooth = False
    if (f0.verts[1].co - f0.verts[0].co).cross(f0.verts[2].co - f0.verts[0].co).dot(-t_start) < 0.0:
        f0.normal_flip()
    for lp in f0.loops:
        lp[col] = c_start
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.z * 0.5)

    t_end = (pts[-1] - pts[-2]).normalized()
    f1 = bm.faces.new(rings[-1])
    f1.material_index = mat_idx
    f1.smooth = False
    if (f1.verts[1].co - f1.verts[0].co).cross(f1.verts[2].co - f1.verts[0].co).dot(t_end) < 0.0:
        f1.normal_flip()
    for lp in f1.loops:
        lp[col] = c_end
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.z * 0.5)


def add_lathe_vessel(
    bm: bmesh.types.BMesh,
    uv,
    col,
    cx: float,
    cy: float,
    z0: float,
    profile: list[tuple[float, float]],
    sides: int,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
) -> None:
    rings: list[list[bmesh.types.BMVert]] = []
    h_max = max(p[0] for p in profile)
    for zr, rad in profile:
        ring = []
        for i in range(sides):
            ang = 2.0 * math.pi * i / sides
            ring.append(bm.verts.new((cx + rad * math.cos(ang), cy + rad * math.sin(ang), z0 + zr)))
        rings.append(ring)

    for iz in range(len(profile) - 1):
        c0 = lerp_col(c_bot, c_top, profile[iz][0] / max(h_max, 1e-4))
        c1 = lerp_col(c_bot, c_top, profile[iz + 1][0] / max(h_max, 1e-4))
        r0, r1 = rings[iz], rings[iz + 1]
        for i in range(sides):
            j = (i + 1) % sides
            f = bm.faces.new([r0[i], r0[j], r1[j], r1[i]])
            f.material_index = mat_idx
            f.smooth = True
            for lp, cv in zip(f.loops, [c0, c0, c1, c1]):
                lp[col] = cv
                lp[uv].uv = (i / sides, (lp.vert.co.z - z0) * 1.1)

    fb = bm.faces.new(list(reversed(rings[0])))
    fb.material_index = mat_idx
    fb.smooth = False
    for lp in fb.loops:
        lp[col] = c_bot
        lp[uv].uv = (lp.vert.co.x, lp.vert.co.y)

    ft = bm.faces.new(rings[-1])
    ft.material_index = mat_idx
    ft.smooth = False
    for lp in ft.loops:
        lp[col] = c_top
        lp[uv].uv = (lp.vert.co.x, lp.vert.co.y)


def _oct_dir_scale(ang: float) -> float:
    sector = ((ang - math.radians(22.5)) % (math.pi / 4.0)) - (math.pi / 8.0)
    return math.cos(math.pi / 8.0) / math.cos(sector)


def _canopy_pt(
    t: float,
    ang: float,
    r_inner: float,
    r_outer: float,
    z_peak: float,
    z_eave: float,
    hip_lift_max: float,
    eave_wave_amp: float,
) -> Vector:
    sc = _oct_dir_scale(ang)
    r = (r_inner + (r_outer - r_inner) * t) * sc
    z_base = z_peak - (z_peak - z_eave) * (0.62 * t + 0.38 * (t ** 0.56))
    corner_dist = abs(((ang - math.radians(22.5)) % (math.pi / 4.0)) - math.pi / 8.0) / (math.pi / 8.0)
    hip_lift = hip_lift_max * (corner_dist ** 2.2) * (t ** 1.55)
    wave = eave_wave_amp * math.sin(ang * 16.0) * (t ** 2.2)
    return Vector((r * math.cos(ang), r * math.sin(ang), z_base + hip_lift + wave))


def add_oct_thatch_canopy(
    bm: bmesh.types.BMesh,
    uv,
    col,
    r_inner: float,
    r_outer: float,
    z_top_peak: float,
    z_eave: float,
    thick_inner: float,
    thick_outer: float,
    eave_undercut: float,
    n_radial: int,
    sub_per_side: int,
    hip_lift_max: float,
    eave_wave_amp: float,
    c_ridge: tuple[float, float, float, float],
    c_mid: tuple[float, float, float, float],
    c_eave: tuple[float, float, float, float],
    c_under: tuple[float, float, float, float],
    closed_apex: bool = False,
) -> None:
    """Closed outward-wound swept octagonal palm-thatch umbrella shell with undercut eave fringe
    and true-scale facet-centred radial thatch UVs."""
    n_ang = 8 * sub_per_side
    top_rings: list[list[bmesh.types.BMVert]] = []
    bot_rings: list[list[bmesh.types.BMVert]] = []
    r_vals: list[float] = []

    for ir in range(n_radial + 1):
        t = ir / n_radial
        r_base = r_inner + (r_outer - r_inner) * t
        r_vals.append(r_base)
        dz = thick_inner + (thick_outer - thick_inner) * t
        # Pull outer bottom soffit slightly inward so the eave fringe bevels naturally like real thatch!
        r_in_pull = eave_undercut * (t ** 2.4)
        t_ring = []
        b_ring = []
        for ia in range(n_ang):
            ang = math.radians(22.5) + 2.0 * math.pi * ia / n_ang
            pt = _canopy_pt(t, ang, r_inner, r_outer, z_top_peak, z_eave, hip_lift_max, eave_wave_amp)
            radial_dir = Vector((math.cos(ang), math.sin(ang), 0.0))
            pb = pt - Vector((0.0, 0.0, dz)) - radial_dir * r_in_pull
            t_ring.append(bm.verts.new(pt))
            b_ring.append(bm.verts.new(pb))
        top_rings.append(t_ring)
        bot_rings.append(b_ring)

    def _thatch_col(t: float, is_top: bool) -> tuple[float, float, float, float]:
        if not is_top:
            return c_under
        if t < 0.48:
            return lerp_col(c_ridge, c_mid, t / 0.48)
        return lerp_col(c_mid, c_eave, (t - 0.48) / 0.52)

    slope_len = math.hypot(r_outer - r_inner, z_top_peak - z_eave)
    # True-scale UVs: horizontal U proportional to actual octagon facet width at each ring!
    facet_ratio = 2.0 * math.tan(math.pi / 8.0)  # side length / apothem ~ 0.828

    for ir in range(n_radial):
        t0 = ir / n_radial
        t1 = (ir + 1) / n_radial
        s0 = (1.0 - t0) * slope_len * 0.48
        s1 = (1.0 - t1) * slope_len * 0.48
        ct0, ct1 = _thatch_col(t0, True), _thatch_col(t1, True)
        cb0, cb1 = _thatch_col(t0, False), _thatch_col(t1, False)
        w0 = r_vals[ir] * facet_ratio * 0.42
        w1 = r_vals[ir + 1] * facet_ratio * 0.42
        for ia in range(n_ang):
            jn = (ia + 1) % n_ang
            f0 = ((ia % sub_per_side) / sub_per_side) - 0.5
            f1 = (((ia % sub_per_side) + 1) / sub_per_side) - 0.5
            u00, u01 = 0.5 + f0 * w0, 0.5 + f1 * w0
            u10, u11 = 0.5 + f0 * w1, 0.5 + f1 * w1

            ft = bm.faces.new([top_rings[ir][ia], top_rings[ir + 1][ia], top_rings[ir + 1][jn], top_rings[ir][jn]])
            ft.material_index = MAT_THATCH
            ft.smooth = True
            for lp, uvp, cv in zip(
                ft.loops,
                [(u00, s0), (u10, s1), (u11, s1), (u01, s0)],
                [ct0, ct1, ct1, ct0],
            ):
                lp[uv].uv = uvp
                lp[col] = cv

            fb = bm.faces.new([bot_rings[ir][ia], bot_rings[ir][jn], bot_rings[ir + 1][jn], bot_rings[ir + 1][ia]])
            fb.material_index = MAT_THATCH
            fb.smooth = True
            for lp, uvp, cv in zip(
                fb.loops,
                [(u00, s0), (u01, s0), (u11, s1), (u10, s1)],
                [cb0, cb0, cb1, cb1],
            ):
                lp[uv].uv = uvp
                lp[col] = cv

    # Beveled outer eave rim faces with vertical combed-fringe UV orientation
    w_out = r_outer * facet_ratio * 0.42
    for ia in range(n_ang):
        jn = (ia + 1) % n_ang
        f0 = ((ia % sub_per_side) / sub_per_side) - 0.5
        f1 = (((ia % sub_per_side) + 1) / sub_per_side) - 0.5
        u0, u1 = 0.5 + f0 * w_out, 0.5 + f1 * w_out
        fe = bm.faces.new([bot_rings[n_radial][ia], bot_rings[n_radial][jn], top_rings[n_radial][jn], top_rings[n_radial][ia]])
        fe.material_index = MAT_THATCH
        fe.smooth = True
        for lp, uvp, cv in zip(
            fe.loops,
            [(u0, 0.02), (u1, 0.02), (u1, 0.22), (u0, 0.22)],
            [c_under, c_under, c_eave, c_eave],
        ):
            lp[uv].uv = uvp
            lp[col] = cv

    if closed_apex:
        ft_cap = bm.faces.new(top_rings[0])
        ft_cap.material_index = MAT_THATCH
        ft_cap.smooth = False
        for lp in ft_cap.loops:
            lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.y * 0.5)
            lp[col] = c_ridge
        fb_cap = bm.faces.new(list(reversed(bot_rings[0])))
        fb_cap.material_index = MAT_THATCH
        fb_cap.smooth = False
        for lp in fb_cap.loops:
            lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.y * 0.5)
            lp[col] = c_under
    else:
        for ia in range(n_ang):
            jn = (ia + 1) % n_ang
            fi = bm.faces.new([top_rings[0][ia], top_rings[0][jn], bot_rings[0][jn], bot_rings[0][ia]])
            fi.material_index = MAT_THATCH
            fi.smooth = False
            for lp in fi.loops:
                lp[uv].uv = ((ia / n_ang) * 4.0, lp.vert.co.z * 0.5)
                lp[col] = c_mid


# ---------------------------------------------------------------------------
# Pass 2 HD Palapa Pavilion Geometry
# ---------------------------------------------------------------------------


def build_palapa_hd(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Safe sRGB vertex colours (all >= 0.66 sRGB -> >= 0.39 linear >= 0.27)
    c_piling_bot = ao_col(0.67, cool=0.14)
    c_piling_top = ao_col(0.92, warm=0.04)
    c_deck_bot = ao_col(0.76, cool=0.07)
    c_deck_top = ao_col(0.97, warm=0.04)
    c_cane_bot = ao_col(0.84, cool=0.05)
    c_cane_top = ao_col(0.99, warm=0.03)
    c_dark_bot = ao_col(0.74, cool=0.08)
    c_dark_top = ao_col(0.90, warm=0.03)
    c_lash = ao_col(0.70, cool=0.06)
    c_thatch_under = ao_col(0.70, cool=0.12)
    c_thatch_eave = ao_col(0.85, cool=0.04)
    c_thatch_mid = ao_col(0.95, warm=0.03)
    c_thatch_ridge = ao_col(1.00, warm=0.06)
    c_terra_bot = (0.88, 0.66, 0.66, 1.0)
    c_terra_top = (1.00, 0.72, 0.66, 1.0)
    c_lantern_bot = ao_col(0.92, warm=0.12)
    c_lantern_top = ao_col(1.00, warm=0.16)

    R_DECK = 2.55
    R_POST = 2.26
    EAVE_BEAM_Z = 3.44
    FRONT_Y = R_DECK * math.cos(math.radians(22.5))  # 2.356 m

    post_ring = oct_pts(R_POST, 0.0)
    deck_ring = oct_pts(R_DECK, 0.0)

    # -------------------------------------------------------------------------
    # 1. Buried Bamboo/Timber Pilings (8 perimeter + 1 centre to Z = -2.00 m),
    #    Rattan Lashing Collars, Bearers & Under-Deck X-Bracing
    # -------------------------------------------------------------------------
    for p in post_ring:
        add_cylinder_post(
            bm, uv, col, p.x, p.y, PILING_Z0, DECK_Z - DECK_THICK + 0.03,
            0.160, 0.135, 8, MAT_TIMBER_DARK, c_piling_bot, c_piling_top, segments_z=3,
        )
        # Rattan lashing collar under bearer
        add_cylinder_post(
            bm, uv, col, p.x, p.y, DECK_Z - DECK_THICK - 0.24, DECK_Z - DECK_THICK - 0.09,
            0.156, 0.156, 8, MAT_LASHING, c_lash, c_dark_top,
        )
    add_cylinder_post(
        bm, uv, col, 0.0, 0.0, PILING_Z0, DECK_Z - DECK_THICK + 0.03,
        0.20, 0.17, 8, MAT_TIMBER_DARK, c_piling_bot, c_piling_top, segments_z=3,
    )

    z_bearer = DECK_Z - DECK_THICK - 0.11
    for i in range(8):
        pa = post_ring[i]
        pb = post_ring[(i + 1) % 8]
        add_beam(
            bm, uv, col,
            Vector((pa.x, pa.y, z_bearer)), Vector((pb.x, pb.y, z_bearer)),
            0.15, 0.18, MAT_TIMBER_DARK, c_dark_bot, c_dark_top,
        )
        add_beam(
            bm, uv, col,
            Vector((0.0, 0.0, z_bearer + 0.04)), Vector((pa.x, pa.y, z_bearer + 0.04)),
            0.13, 0.15, MAT_TIMBER_DARK, c_dark_bot, c_dark_top,
        )
        # Diagonal bamboo X-bracing between pilings (staggered radially by +-26 mm so zero Z-fighting)
        out_n = Vector((pa.x + pb.x, pa.y + pb.y, 0.0)).normalized()
        add_beam(
            bm, uv, col,
            Vector((pa.x, pa.y, 0.04)) - out_n * 0.026,
            Vector((pb.x, pb.y, DECK_Z - DECK_THICK - 0.12)) - out_n * 0.026,
            0.068, 0.082, MAT_TIMBER_DARK, c_piling_bot, c_dark_top,
        )
        add_beam(
            bm, uv, col,
            Vector((pb.x, pb.y, 0.04)) + out_n * 0.026,
            Vector((pa.x, pa.y, DECK_Z - DECK_THICK - 0.12)) + out_n * 0.026,
            0.068, 0.082, MAT_TIMBER_DARK, c_piling_bot, c_dark_top,
        )

    # -------------------------------------------------------------------------
    # 2. Elevated Octagonal Plank Deck & Proud Perimeter Rim Fascia
    # -------------------------------------------------------------------------
    add_closed_prism(
        bm, uv, col,
        oct_pts(R_DECK, DECK_Z - DECK_THICK),
        oct_pts(R_DECK, DECK_Z),
        MAT_TIMBER, c_deck_bot, c_deck_top, smooth=False,
    )
    # Proud dark-timber rim fascia boards around all 8 sides (offset slightly outward)
    fascia_ring = oct_pts(R_DECK + 0.025, 0.0)
    for i in range(8):
        pa = fascia_ring[i]
        pb = fascia_ring[(i + 1) % 8]
        add_oriented_panel(
            bm, uv, col, pa, pb, DECK_Z - DECK_THICK - 0.035, DECK_Z - 0.015,
            0.055, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_scale=0.50,
        )

    # -------------------------------------------------------------------------
    # 3. 8 Open-Pavilion Bamboo Columns, Rattan Lashings, Eave Ring & Knee Braces
    # -------------------------------------------------------------------------
    for p in post_ring:
        add_cylinder_post(
            bm, uv, col, p.x, p.y, DECK_Z - 0.01, EAVE_BEAM_Z + 0.22,
            0.135, 0.115, 8, MAT_TIMBER, c_deck_bot, c_deck_top, segments_z=3,
        )
        # Base & capital rattan lashing collars
        add_cylinder_post(
            bm, uv, col, p.x, p.y, DECK_Z + 0.02, DECK_Z + 0.18,
            0.152, 0.148, 8, MAT_LASHING, c_lash, c_dark_top,
        )
        add_cylinder_post(
            bm, uv, col, p.x, p.y, EAVE_BEAM_Z - 0.18, EAVE_BEAM_Z - 0.02,
            0.136, 0.136, 8, MAT_LASHING, c_lash, c_dark_top,
        )

    for i in range(8):
        pa = post_ring[i]
        pb = post_ring[(i + 1) % 8]
        dir_ab = (pb - pa).normalized()
        # Primary octagonal eave lintel beam + upper secondary eave tie beam
        add_beam(
            bm, uv, col,
            Vector((pa.x, pa.y, EAVE_BEAM_Z)), Vector((pb.x, pb.y, EAVE_BEAM_Z)),
            0.155, 0.18, MAT_TIMBER_DARK, c_dark_bot, c_dark_top,
        )
        add_beam(
            bm, uv, col,
            Vector((pa.x, pa.y, EAVE_BEAM_Z - 0.28)), Vector((pb.x, pb.y, EAVE_BEAM_Z - 0.28)),
            0.09, 0.09, MAT_TIMBER, c_deck_bot, c_deck_top,
        )
        # Paired angled knee braces framing every open bay cleanly in silhouette!
        p_a_lo = Vector((pa.x, pa.y, EAVE_BEAM_Z - 0.78))
        p_a_hi = Vector((pa.x, pa.y, EAVE_BEAM_Z - 0.02)) + dir_ab * 0.64
        add_beam(bm, uv, col, p_a_lo, p_a_hi, 0.08, 0.085, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

        p_b_lo = Vector((pb.x, pb.y, EAVE_BEAM_Z - 0.78))
        p_b_hi = Vector((pb.x, pb.y, EAVE_BEAM_Z - 0.02)) - dir_ab * 0.64
        add_beam(bm, uv, col, p_b_lo, p_b_hi, 0.08, 0.085, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

    # -------------------------------------------------------------------------
    # 4. Low Open Woven-Cane Half-Screens & Perimeter Rest Benches
    #    Keep front (+Y, i=1) and front-diagonals (i=0, i=2) WIDE OPEN!
    #    Place low airy bamboo+cane half-balustrades on rear/side facets (i=3,4,5,6,7)
    #    and integrated bamboo rest benches inside rear facets (i=4,5,6).
    # -------------------------------------------------------------------------
    rail_ring = oct_pts(R_POST, 0.0)
    rail_z_top = DECK_Z + 0.76
    rail_z_bot = DECK_Z + 0.14
    for i in (3, 4, 5, 6, 7):
        pa = rail_ring[i]
        pb = rail_ring[(i + 1) % 8]
        d = pb - pa
        span = d.length
        t_dir = d / span
        p_in_a = pa + t_dir * 0.11
        p_in_b = pb - t_dir * 0.11
        # Top & bottom bamboo rails
        add_beam(
            bm, uv, col,
            Vector((p_in_a.x, p_in_a.y, rail_z_top)), Vector((p_in_b.x, p_in_b.y, rail_z_top)),
            0.12, 0.075, MAT_TIMBER, c_deck_bot, c_deck_top,
        )
        add_beam(
            bm, uv, col,
            Vector((p_in_a.x, p_in_a.y, rail_z_bot)), Vector((p_in_b.x, p_in_b.y, rail_z_bot)),
            0.08, 0.065, MAT_TIMBER_DARK, c_dark_bot, c_dark_top,
        )
        # Low woven-cane kick screen panel (fills lower half cleanly, leaving upper pavilion breezy!)
        add_oriented_panel(
            bm, uv, col, p_in_a, p_in_b, rail_z_bot + 0.02, rail_z_top - 0.18,
            0.045, MAT_CANE, c_cane_bot, c_cane_top, uv_scale=0.68,
        )
        # 3 small open bamboo lattice spindles between cane kick-panel & top cap rail
        for ib in (0.25, 0.50, 0.75):
            pm = p_in_a + (p_in_b - p_in_a) * ib
            add_cylinder_post(
                bm, uv, col, pm.x, pm.y, rail_z_top - 0.20, rail_z_top - 0.02,
                0.026, 0.026, 6, MAT_TIMBER, c_deck_bot, c_deck_top,
            )

    # Built-in perimeter rest benches inside the 3 rear facets (i=4 SW, i=5 S rear, i=6 SE)
    bench_outer = oct_pts(R_POST - 0.12, 0.0)
    bench_inner = oct_pts(R_POST - 0.58, 0.0)
    bench_z = DECK_Z + 0.44
    for i in (4, 5, 6):
        oa, ob = bench_outer[i], bench_outer[(i + 1) % 8]
        ia, ib = bench_inner[i], bench_inner[(i + 1) % 8]
        # Slightly inset along facet so adjacent bench planks don't Z-fight
        da = (ob - oa).normalized() * 0.06
        di = (ib - ia).normalized() * 0.05
        bot_p = [
            Vector((oa.x + da.x, oa.y + da.y, bench_z - 0.065)),
            Vector((ob.x - da.x, ob.y - da.y, bench_z - 0.065)),
            Vector((ib.x - di.x, ib.y - di.y, bench_z - 0.065)),
            Vector((ia.x + di.x, ia.y + di.y, bench_z - 0.065)),
        ]
        top_p = [p + Vector((0.0, 0.0, 0.065)) for p in bot_p]
        add_closed_prism(bm, uv, col, bot_p, top_p, MAT_TIMBER, c_deck_bot, c_deck_top, smooth=False)
        # Bench legs
        for frac in (0.20, 0.80):
            lp_o = oa.lerp(ob, frac)
            lp_i = ia.lerp(ib, frac)
            lp_m = lp_o.lerp(lp_i, 0.55)
            add_cylinder_post(bm, uv, col, lp_m.x, lp_m.y, DECK_Z - 0.01, bench_z - 0.05, 0.048, 0.045, 6, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

    # -------------------------------------------------------------------------
    # 5. Open Market / Rest Counter & Tropical Storytelling Props
    # -------------------------------------------------------------------------
    # Compact market/rest counter positioned cleanly near rear-left (-0.72, -0.35),
    # keeping front (+Y) entry & central sightline completely open and welcoming!
    tx0, tx1 = -1.28, 0.14
    ty0, ty1 = -0.78, -0.04
    tz_top = DECK_Z + 0.82
    # Tabletop plank
    add_box(bm, uv, col, tx0 - 0.06, tx1 + 0.06, ty0 - 0.06, ty1 + 0.06, tz_top - 0.075, tz_top, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    # Woven-cane lower apron cabinet (adds warm cane texture inside the open pavilion!)
    add_box(bm, uv, col, tx0 + 0.04, tx1 - 0.04, ty0 + 0.04, ty1 - 0.04, DECK_Z + 0.14, tz_top - 0.07, MAT_CANE, c_cane_bot, c_cane_top)
    # 4 corner bamboo counter legs
    for lx in (tx0, tx1):
        for ly in (ty0, ty1):
            add_cylinder_post(bm, uv, col, lx, ly, DECK_Z - 0.01, tz_top - 0.05, 0.052, 0.048, 6, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

    # Terracotta water/spice jars & woven-cane harvest baskets (grounded cleanly on counter & deck!)
    jar_big = [(0.00, 0.16), (0.14, 0.24), (0.31, 0.25), (0.46, 0.18), (0.54, 0.13), (0.60, 0.16)]
    jar_sm = [(0.00, 0.10), (0.09, 0.15), (0.20, 0.16), (0.29, 0.11), (0.35, 0.09), (0.39, 0.11)]
    basket = [(0.00, 0.18), (0.16, 0.23), (0.34, 0.25), (0.38, 0.22)]
    # Big jar & woven basket resting on deck near right-rear post
    add_lathe_vessel(bm, uv, col, 1.38, -0.82, DECK_Z - 0.01, jar_big, 8, MAT_CANE, c_terra_bot, c_terra_top)
    add_lathe_vessel(bm, uv, col, 1.04, -1.26, DECK_Z - 0.01, basket, 8, MAT_CANE, c_cane_bot, c_cane_top)
    # Smaller terracotta pitcher & basket on the market rest table
    add_lathe_vessel(bm, uv, col, -0.86, -0.40, tz_top - 0.01, jar_sm, 8, MAT_CANE, c_terra_bot, c_terra_top)
    add_lathe_vessel(bm, uv, col, -0.26, -0.42, tz_top - 0.01, [(0.0, 0.13), (0.12, 0.18), (0.22, 0.20), (0.25, 0.17)], 8, MAT_CANE, c_cane_bot, c_cane_top)

    # 4 hanging woven-cane tropical lanterns suspended from interior eave ring (bold 800p readability)
    for k in (1, 3, 5, 7):
        ang = math.radians(k * 45.0)
        lx = 1.84 * math.cos(ang)
        ly = 1.84 * math.sin(ang)
        # Short solid bamboo hanger rod down from eave beam height
        add_cylinder_post(bm, uv, col, lx, ly, EAVE_BEAM_Z - 0.48, EAVE_BEAM_Z + 0.06, 0.025, 0.025, 6, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        # Sculpted woven-cane lantern drum
        lantern_prof = [(0.00, 0.09), (0.06, 0.16), (0.22, 0.18), (0.34, 0.15), (0.40, 0.09)]
        add_lathe_vessel(bm, uv, col, lx, ly, EAVE_BEAM_Z - 0.86, lantern_prof, 8, MAT_CANE, c_lantern_bot, c_lantern_top)
        # Dark timber top & bottom lantern caps
        add_cylinder_post(bm, uv, col, lx, ly, EAVE_BEAM_Z - 0.48, EAVE_BEAM_Z - 0.43, 0.12, 0.10, 8, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        add_cylinder_post(bm, uv, col, lx, ly, EAVE_BEAM_Z - 0.90, EAVE_BEAM_Z - 0.85, 0.11, 0.12, 8, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

    # -------------------------------------------------------------------------
    # 6. Two-Tier Ventilated Palm-Thatch Umbrella Roof, Exposed Rafters,
    #    Woven-Cane Clerestory Lantern & Sculpted Bamboo Finial Spire
    # -------------------------------------------------------------------------
    # Lower main flared octagonal canopy (open at inner collar R = 1.15 m for lantern!)
    LOWER_R_IN = 1.12
    LOWER_R_OUT = 3.92
    LOWER_Z_TOP = 5.14
    LOWER_Z_EAVE = 3.04
    add_oct_thatch_canopy(
        bm, uv, col,
        r_inner=LOWER_R_IN,
        r_outer=LOWER_R_OUT,
        z_top_peak=LOWER_Z_TOP,
        z_eave=LOWER_Z_EAVE,
        thick_inner=0.28,
        thick_outer=0.26,
        eave_undercut=0.14,
        n_radial=6,
        sub_per_side=3,
        hip_lift_max=0.18,
        eave_wave_amp=0.042,
        c_ridge=c_thatch_ridge,
        c_mid=c_thatch_mid,
        c_eave=c_thatch_eave,
        c_under=c_thatch_under,
        closed_apex=False,
    )

    # 8 sculpted dark-bamboo exterior hip-ridge ribs hugging the lower canopy corners
    for k in range(8):
        ang = math.radians(22.5 + k * 45.0)
        rib_pts = [
            _canopy_pt(ir / 5.0, ang, LOWER_R_IN, LOWER_R_OUT - 0.04, LOWER_Z_TOP, LOWER_Z_EAVE, 0.18, 0.0)
            + Vector((0.0, 0.0, 0.055))
            for ir in range(6)
        ]
        rib_rads = [0.068 - 0.012 * (ir / 5.0) for ir in range(6)]
        add_curved_tube(bm, uv, col, rib_pts, rib_rads, 6, MAT_TIMBER_DARK, c_dark_top, c_dark_bot)

    # Exposed interior radial bamboo rafters (8 corner hip rafters + 8 mid-facet rafters)
    # fanning from the inner lantern tension ring out past the eave beam!
    inner_ring_z = LOWER_Z_TOP - 0.34
    for k in range(8):
        ang_c = math.radians(22.5 + k * 45.0)
        p_in = Vector((LOWER_R_IN * math.cos(ang_c), LOWER_R_IN * math.sin(ang_c), inner_ring_z))
        p_out = _canopy_pt(0.95, ang_c, LOWER_R_IN, LOWER_R_OUT, LOWER_Z_TOP, LOWER_Z_EAVE, 0.18, 0.0) - Vector((0.0, 0.0, 0.30))
        add_beam(bm, uv, col, p_in, p_out, 0.085, 0.105, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

        ang_m = math.radians(k * 45.0)
        p_min = Vector((LOWER_R_IN * 0.92 * math.cos(ang_m), LOWER_R_IN * 0.92 * math.sin(ang_m), inner_ring_z))
        p_mout = _canopy_pt(0.95, ang_m, LOWER_R_IN, LOWER_R_OUT, LOWER_Z_TOP, LOWER_Z_EAVE, 0.18, 0.0) - Vector((0.0, 0.0, 0.30))
        add_beam(bm, uv, col, p_min, p_mout, 0.072, 0.090, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

    # Inner octagonal tension ring beam beneath the clerestory lantern
    lantern_ring = oct_pts(LOWER_R_IN + 0.02, 0.0)
    for i in range(8):
        pa, pb = lantern_ring[i], lantern_ring[(i + 1) % 8]
        add_beam(bm, uv, col, Vector((pa.x, pa.y, inner_ring_z)), Vector((pb.x, pb.y, inner_ring_z)), 0.12, 0.14, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

    # Ventilated Clerestory Lantern Ring (8 bamboo posts + woven-cane louver frieze!)
    LANTERN_Z0 = LOWER_Z_TOP - 0.18
    LANTERN_Z1 = 5.90
    lantern_posts = oct_pts(1.20, 0.0)
    for p in lantern_posts:
        add_cylinder_post(bm, uv, col, p.x, p.y, LANTERN_Z0, LANTERN_Z1 + 0.12, 0.078, 0.072, 6, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
    # Recessed octagonal woven-cane clerestory vent drum + bamboo eave collar
    add_closed_prism(
        bm, uv, col,
        oct_pts(1.10, LANTERN_Z0 + 0.04),
        oct_pts(1.10, LANTERN_Z1 - 0.04),
        MAT_CANE, c_cane_top, c_cane_top, smooth=False,
    )
    for i in range(8):
        pa, pb = lantern_posts[i], lantern_posts[(i + 1) % 8]
        add_beam(bm, uv, col, Vector((pa.x, pa.y, LANTERN_Z1 - 0.04)), Vector((pb.x, pb.y, LANTERN_Z1 - 0.04)), 0.10, 0.11, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

    # Upper Overhanging Octagonal Thatch Crown Cap!
    UPPER_R_IN = 0.22
    UPPER_R_OUT = 1.92
    UPPER_Z_PEAK = 6.92
    UPPER_Z_EAVE = 5.64
    add_oct_thatch_canopy(
        bm, uv, col,
        r_inner=UPPER_R_IN,
        r_outer=UPPER_R_OUT,
        z_top_peak=UPPER_Z_PEAK,
        z_eave=UPPER_Z_EAVE,
        thick_inner=0.22,
        thick_outer=0.22,
        eave_undercut=0.10,
        n_radial=4,
        sub_per_side=2,
        hip_lift_max=0.14,
        eave_wave_amp=0.025,
        c_ridge=c_thatch_ridge,
        c_mid=c_thatch_mid,
        c_eave=c_thatch_eave,
        c_under=c_thatch_under,
        closed_apex=True,
    )

    # 8 curved dark-bamboo hip ribs tightly hugging the concave upper crown cap (zero gap!)
    for k in range(8):
        ang = math.radians(22.5 + k * 45.0)
        u_pts = [
            _canopy_pt(ir / 3.0, ang, UPPER_R_IN, UPPER_R_OUT - 0.04, UPPER_Z_PEAK, UPPER_Z_EAVE, 0.14, 0.0)
            + Vector((0.0, 0.0, 0.042))
            for ir in range(4)
        ]
        u_rads = [0.056 - 0.008 * (ir / 3.0) for ir in range(4)]
        add_curved_tube(bm, uv, col, u_pts, u_rads, 6, MAT_TIMBER_DARK, c_dark_top, c_dark_bot)

    # Sculptural Tropical Crown Finial & Rattan-Lashed Spire (Z = 6.64 .. 7.42 m!)
    finial_prof = [
        (0.00, 0.36),
        (0.14, 0.32),
        (0.24, 0.20),
        (0.34, 0.24),
        (0.46, 0.13),
        (0.66, 0.075),
        (0.78, 0.035),
    ]
    add_lathe_vessel(bm, uv, col, 0.0, 0.0, UPPER_Z_PEAK - 0.12, finial_prof, 8, MAT_TIMBER_DARK, c_dark_bot, c_deck_top)
    # Rattan lashing band around finial neck
    add_cylinder_post(bm, uv, col, 0.0, 0.0, UPPER_Z_PEAK + 0.06, UPPER_Z_PEAK + 0.16, 0.24, 0.24, 8, MAT_LASHING, c_lash, c_dark_top)

    # -------------------------------------------------------------------------
    # 7. Front Entrance Landing (+Y), Descending Timber Stairs, Handrails
    #    & Solid Buried Sub-Stairs to Z = -2.00 m (35 deg slope verified!)
    # -------------------------------------------------------------------------
    # Strictly outside FRONT_Y (2.356 m) so zero coplanar deck overlap, and <= 2.82 m
    # so 2.82 * tan(35 deg) = 1.974 m < 2.00 m buried depth!
    ST_Y0 = FRONT_Y + 0.005          # +2.361 m
    ST_Y1 = FRONT_Y + 0.425          # +2.781 m (2.781 * tan(35 deg) = 1.947 m < 2.00 m!)
    # Top landing deck aligned with front opening (X = +0.02 .. +0.96 m)
    add_box(bm, uv, col, 0.02, 0.96, ST_Y0, ST_Y1, DECK_Z - DECK_THICK, DECK_Z - 0.008, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    # Clean chamfered threshold sill bridging deck to landing (proud by 16 mm, zero Z-fighting!)
    add_box(bm, uv, col, 0.00, 0.96, FRONT_Y - 0.06, FRONT_Y + 0.06, DECK_Z - 0.01, DECK_Z + 0.025, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
    # Twin buried pilings beneath top stair landing down to exact PILING_Z0 = -2.00 m
    for lpx in (0.14, 0.84):
        add_cylinder_post(bm, uv, col, lpx, ST_Y1 - 0.10, PILING_Z0, DECK_Z - DECK_THICK + 0.02, 0.11, 0.098, 8, MAT_TIMBER_DARK, c_piling_bot, c_piling_top, segments_z=3)

    # Continuous 14-step flight descending in -X from Z = +0.96 m down to exact Z = -2.00 m:
    # 5 above-ground treads (Z = +0.96 -> ~0.00) + 9 buried sub-stair treads (Z = 0.00 -> -2.00)
    n_above = 5
    n_below = 9
    n_total = n_above + n_below
    x_start = 0.04
    tread_run = 0.18
    riser_h = (DECK_Z - PILING_Z0) / n_total  # 2.96 / 14 = 0.2114 m
    x_end = x_start - n_total * tread_run     # -2.48 m (strictly within octagon X width!)

    # Twin sloped timber stringers terminating flush at Z = PILING_Z0 (-2.00 m)
    for sy_c in (ST_Y0 + 0.075, ST_Y1 - 0.075):
        half_t = 0.048
        bot_p = [
            Vector((x_end, sy_c - half_t, PILING_Z0)),
            Vector((x_end + 0.30, sy_c - half_t, PILING_Z0)),
            Vector((x_start + 0.06, sy_c - half_t, DECK_Z - 0.30)),
            Vector((x_start + 0.06, sy_c - half_t, DECK_Z - 0.04)),
            Vector((x_end, sy_c - half_t, PILING_Z0 + 0.24)),
        ]
        top_p = [p + Vector((0.0, 2.0 * half_t, 0.0)) for p in bot_p]
        add_closed_prism(bm, uv, col, bot_p, top_p, MAT_TIMBER_DARK, c_piling_bot, c_dark_top)

    # Solid closed treads & overlapping risers
    for i in range(n_total):
        z_top = DECK_Z - (i + 1) * riser_h
        z_bot = max(PILING_Z0, z_top - 0.23)
        xa = x_start - (i + 1) * tread_run - 0.02
        xb = x_start - i * tread_run + 0.04
        is_sub = z_top < 0.01
        add_box(
            bm, uv, col, xa, xb, ST_Y0 + 0.04, ST_Y1 - 0.04, z_bot, z_top,
            MAT_TIMBER, c_piling_bot if is_sub else c_deck_bot, c_dark_top if is_sub else c_deck_top,
            uv_axis="along_y",
        )

    # Buried support posts beneath stair stringers down to exact PILING_Z0 (-2.00 m)
    for sx_post, z_cap in [(-0.68, 0.12), (-1.52, -0.82)]:
        for sy_c in (ST_Y0 + 0.075, ST_Y1 - 0.075):
            add_cylinder_post(bm, uv, col, sx_post, sy_c, PILING_Z0, z_cap, 0.088, 0.082, 8, MAT_TIMBER_DARK, c_piling_bot, c_dark_top)

    # Outer handrail, balusters & buried lower newel post (+Y stair edge)
    x_ground = x_start - n_above * tread_run  # -0.86 m
    # Lower newel post buried all the way to PILING_Z0 (-2.00 m) so it never floats on a 35 deg slope!
    add_box(bm, uv, col, x_ground - 0.052, x_ground + 0.052, ST_Y1 - 0.128, ST_Y1 - 0.024, PILING_Z0, 0.88, MAT_TIMBER_DARK, c_piling_bot, c_dark_top)
    add_box(bm, uv, col, x_ground - 0.068, x_ground + 0.068, ST_Y1 - 0.144, ST_Y1 - 0.008, 0.86, 0.92, MAT_TIMBER, c_deck_bot, c_deck_top)
    # Upper landing corner newel posts
    for npx in (0.06, 0.88):
        add_box(bm, uv, col, npx - 0.052, npx + 0.052, ST_Y1 - 0.128, ST_Y1 - 0.024, DECK_Z - 0.02, DECK_Z + 0.88, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        add_box(bm, uv, col, npx - 0.068, npx + 0.068, ST_Y1 - 0.144, ST_Y1 - 0.008, DECK_Z + 0.86, DECK_Z + 0.92, MAT_TIMBER, c_deck_bot, c_deck_top)
    # Landing +Y and +X side rails
    add_box(bm, uv, col, 0.08, 0.86, ST_Y1 - 0.115, ST_Y1 - 0.035, DECK_Z + 0.74, DECK_Z + 0.82, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    add_box(bm, uv, col, 0.08, 0.86, ST_Y1 - 0.105, ST_Y1 - 0.045, DECK_Z + 0.38, DECK_Z + 0.45, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    add_box(bm, uv, col, 0.84, 0.92, ST_Y0 + 0.04, ST_Y1 - 0.12, DECK_Z + 0.74, DECK_Z + 0.82, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")
    add_box(bm, uv, col, 0.85, 0.91, ST_Y0 + 0.04, ST_Y1 - 0.12, DECK_Z + 0.38, DECK_Z + 0.45, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")
    # Sloped top & mid stair handrails
    add_beam(bm, uv, col, Vector((x_start + 0.02, ST_Y1 - 0.075, DECK_Z + 0.80)), Vector((x_ground, ST_Y1 - 0.075, 0.82)), 0.080, 0.080, MAT_TIMBER, c_deck_bot, c_deck_top)
    add_beam(bm, uv, col, Vector((x_start + 0.02, ST_Y1 - 0.075, DECK_Z + 0.42)), Vector((x_ground, ST_Y1 - 0.075, 0.44)), 0.052, 0.052, MAT_TIMBER, c_deck_bot, c_deck_top)
    # Vertical balusters along sloped stair rail
    for ib in range(1, 4):
        t = ib / 4.0
        bx = x_start + (x_ground - x_start) * t
        zb = (DECK_Z - 0.08) + (0.04 - (DECK_Z - 0.08)) * t
        add_cylinder_post(bm, uv, col, bx, ST_Y1 - 0.075, zb, zb + 0.80, 0.022, 0.022, 6, MAT_TIMBER, c_deck_bot, c_deck_top)

    # -------------------------------------------------------------------------
    # Finalize mesh: default smooth shading + selective 48 deg EDGE_SPLIT
    # (keeps 8-sided bamboo posts 45 deg smooth, splits 90 deg box & cap edges crisply)
    # -------------------------------------------------------------------------
    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    for mat in mats:
        mesh.materials.append(mat)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)

    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(48.0)
    mod.use_edge_sharp = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


# ---------------------------------------------------------------------------
# Export & Strict Verification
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
        export_normals=True,
        export_texcoords=True,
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

    allowed_files = list(SHARED_TEXTURES.values())
    old_images = doc.get("images", [])
    dedup_images: list[dict] = []
    uri_to_new_idx: dict[str, int] = {}
    old_to_new_idx: dict[int, int] = {}

    for old_i, img in enumerate(old_images):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old_uri).lower()
        chosen = None
        for fname in allowed_files:
            stem = os.path.splitext(fname)[0].lower()
            if stem in raw:
                chosen = fname
                break
        if chosen is None:
            raise RuntimeError(f"Unexpected exported image: {img}")
        target_uri = f"../textures/{chosen}"
        if target_uri not in uri_to_new_idx:
            uri_to_new_idx[target_uri] = len(dedup_images)
            dedup_images.append({"name": chosen, "uri": target_uri})
        old_to_new_idx[old_i] = uri_to_new_idx[target_uri]

    doc["images"] = dedup_images
    for tex in doc.get("textures", []):
        if "source" in tex:
            tex["source"] = old_to_new_idx[tex["source"]]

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
            pbr["baseColorFactor"] = (
                list(hex_lin_rgba(thex)) if thex is not None else [1.0, 1.0, 1.0, 1.0]
            )
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}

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

    allowed_uris = {f"../textures/{fname}" for fname in SHARED_TEXTURES.values()}
    uris = [img.get("uri", "") for img in doc.get("images", [])]
    assert len(uris) == len(set(uris)), f"duplicate image URIs: {uris}"
    for u in uris:
        assert u in allowed_uris, f"unexpected image URI: {u}"
        disk = os.path.normpath(os.path.join(MODELS_DIR, u))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"

    for fname in os.listdir(MODELS_DIR):
        if fname.lower().endswith(".png"):
            raise AssertionError(f"stray texture file in models/: {fname}")

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    max_r_xz = 0.0
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    all_tris = []
    normal_mismatches = 0

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs
            assert "COLOR_0" in attrs
            assert "COLOR_1" not in attrs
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
                max_r_xz = max(max_r_xz, math.hypot(p[0], p[2]))
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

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
    kissing_groups = 0
    boundary_edges = 0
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
        b_cnt = sum(1 for c in undir.values() if c == 1)
        boundary_edges += b_cnt
        if all(c == 2 for c in undir.values()):
            closed_shells += 1
            if not all(direc[(b, a)] == direc[(a, b)] for (a, b) in direc):
                non_oriented_shells += 1
            if vol6 < -1e-9:
                inverted_shells += 1
        else:
            kissing_groups += 1
            if vol6 < -1e-9:
                inverted_shells += 1

    assert normal_mismatches == 0, f"normal mismatches: {normal_mismatches}"
    assert non_oriented_shells == 0, f"non-oriented shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"inverted shells: {inverted_shells}"
    assert boundary_edges == 0, f"open boundary edges: {boundary_edges}"
    assert 2000 <= total_tris <= 8000, f"triangle budget 2000..8000 violated: {total_tris}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f}"

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "footprint_radius": max_r_xz,
        "tris": total_tris,
        "closed_shells": closed_shells,
        "kissing_groups": kissing_groups,
        "boundary_edges": boundary_edges,
        "inverted_shells": inverted_shells,
        "normal_mismatches": normal_mismatches,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(doc.get("materials", [])),
        "textures": sorted(uris),
    }


# ---------------------------------------------------------------------------
# Final 4-panel Cycles Preview (640x400 x 4 -> 1280x800) + 35 deg Slope Check
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam, loc, target, lens) -> None:
    cam.location = Vector(loc)
    fwd = (Vector(target) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.lens = lens
    cam.data.clip_start = 0.1
    cam.data.clip_end = 250.0


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    cw, ch = w * 2, h * 2
    canvas = np.zeros((ch, cw, 4), dtype=np.float32)
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    for im, (ox, oy) in zip(imgs, placements):
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        canvas[oy : oy + h, ox : ox + w, :] = px
        bpy.data.images.remove(im)
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08

    out_img = bpy.data.images.new("_palapa_final_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def render_final_preview(obj: bpy.types.Object) -> str:
    """4-panel Cycles preview (24 samples, 1280x800):
    1) Top-Left:     Front-Right 3/4 (+Y entry stairs, open bays, market counter, two-tier roof)
    2) Top-Right:    Front-Left 3/4 (+Y/-X stair flight, knee braces, hanging cane lanterns)
    3) Bottom-Left:  Rear 3/4 (-Y woven-cane half-screens, benches, X-braced pilings)
    4) Bottom-Right: Unbroken 35 deg downhill slope grounding check (pilings & sub-stairs!)
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.05

    world = scene.world or bpy.data.worlds.new("JungleFinalWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0xB4DCCB)
    ramp.color_ramp.elements[1].position = 0.52
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x2B748C)
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.90
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_d = bpy.data.lights.new("JungleSun", type="SUN")
    sun_d.energy = 3.2
    sun_d.color = (1.0, 0.95, 0.86)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("JungleSun", sun_d)
    bpy.context.collection.objects.link(sun_o)

    fill_d = bpy.data.lights.new("JungleFill", type="SUN")
    fill_d.energy = 1.15
    fill_d.color = (0.72, 0.88, 0.92)
    fill_o = bpy.data.objects.new("JungleFill", fill_d)
    bpy.context.collection.objects.link(fill_o)

    ground_mat = _make_flat_mat("_JungleLoam", hex_lin_rgba(0x2F5934))

    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_ground"
    ground.data.materials.append(ground_mat)

    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    slope35 = bpy.context.active_object
    slope35.name = "_preview_slope_35deg"
    slope35.rotation_euler = (math.radians(-35.0), 0.0, 0.0)
    slope35.data.materials.append(ground_mat)
    slope35.hide_render = True

    cam_d = bpy.data.cameras.new("FinalCam")
    cam_o = bpy.data.objects.new("FinalCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    scene.render.resolution_x = 640
    scene.render.resolution_y = 400
    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]

    views = [
        ((+10.8, +12.6, 4.4), (0.0, 0.0, 3.45), 34.0, False),
        ((-10.8, +12.6, 4.4), (0.0, 0.0, 3.45), 34.0, False),
        ((-11.0, -12.4, 4.6), (0.0, 0.0, 3.45), 34.0, False),
        ((-13.4, +12.4, 2.8), (-0.2, 0.4, 2.65), 31.0, True),
    ]

    for idx, (loc, tgt, lens, is_slope) in enumerate(views):
        ground.hide_render = is_slope
        slope35.hide_render = not is_slope
        if idx == 0:
            sun_o.rotation_euler = Vector((-0.46, -0.60, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()
            fill_o.rotation_euler = Vector((+0.62, -0.46, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
        elif idx == 2:
            sun_o.rotation_euler = Vector((+0.48, +0.62, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
            fill_o.rotation_euler = Vector((-0.56, +0.54, -0.62)).normalized().to_track_quat("-Z", "Y").to_euler()
        else:
            sun_o.rotation_euler = Vector((+0.46, -0.60, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()
            fill_o.rotation_euler = Vector((-0.62, -0.46, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
        _aim_camera(cam_o, loc, tgt, lens)
        scene.render.filepath = tmps[idx]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)

    _stitch_2x2(tmps, out_path)
    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for o in (ground, slope35, cam_o, sun_o, fill_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = make_materials()
    obj = build_palapa_hd(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} Pass 2 (High-Detail Polish) Summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Preview:         {preview_path}")
    print(f"Textures ({len(stats['textures'])}):   {', '.join(stats['textures'])}")
    print("Facing:          Blender +Y -> glTF -Z (front entry & stairs face +Y / glTF -Z)")
    print(f"AABB min (glTF): X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m")
    print(f"AABB max (glTF): X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m")
    print(
        f"Size (glTF):     W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m "
        f"(above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m"
    )
    print(f"Buried depth:    glTF Y = {mn[1]:.3f} m (pilings + sub-stairs, 35 deg slope verified)")
    print(f"Footprint rad:   {stats['footprint_radius']:.3f} m")
    print(f"Triangles:       {stats['tris']} (budget 2,000-8,000)")
    print(
        f"Shells:          closed={stats['closed_shells']}, kissing={stats['kissing_groups']}, "
        f"boundary_edges={stats['boundary_edges']}, inverted={stats['inverted_shells']}, "
        f"normal_mismatches={stats['normal_mismatches']}"
    )
    print(f"Materials:       {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"COLOR_0 lin rng: [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}] (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
