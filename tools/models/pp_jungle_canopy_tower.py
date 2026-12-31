# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (High-Detail Polish) for `pp_jungle_canopy_tower` — Tropical Canopy Lookout Tower.

Wave 7 (parallel sibling to `pp_jungle_palapa.py`): reuses Wave 7 shared textures read-only:
  - `godot/assets/penguin-pass/textures/wood_bamboo_timber.png`
  - `godot/assets/penguin-pass/textures/roof_palm_thatch.png`
  - `godot/assets/penguin-pass/textures/plaster_woven_cane.png`
and exports `godot/assets/penguin-pass/models/pp_jungle_canopy_tower.gltf` (+ `.bin`).

Visual style: Stylized Graphic Travel-Poster (`docs/art-direction.md`,
`docs/courses/jungle-kit.md`, `docs/blender-assets.md`, `docs/img/art/concept-jungle-day.jpg`,
`docs/img/art/concept-jungle-golden.jpg`), material-matched to `pp_jungle_stilt_house`.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Front entry stoop, portal & sub-stairs face Blender `+Y` -> glTF `-Z` (`export_yup=True`).
- Buried battered corner leg footings, timber cribbing collars, and descending exterior
  sub-stairs terminate cleanly at exact Blender `Z = -1.80 m` (`glTF Y = -1.80 m`,
  `origin_at_base: false`, `lift_m: 0.0`), compactly bounded at ground level within
  `|X| <= 2.45 m, |Y| <= 2.46 m` so ZERO footings or sub-stairs float even on an
  unbroken 35-degree jungle hillside slope.
- Walkable 3-flight interior switchback timber staircase with intermediate plank
  landings, structural bearers, bamboo handrails, and a true stairwell hatch opening
  onto the cantilevered 360-degree canopy observation deck (`Z = 8.40 m`).
- Open-air woven-cane pavilion lookout with propped-open tropical sunshade awnings,
  interior map/spotting table & terracotta water jar, crowned by a sculpted two-tier
  flared palm-thatch roof with curved bamboo hip ridges, exposed rafter tails,
  louvered cupola drum, and bamboo finial spire (`Z ~ 14.5 m`).
- Smooth shading (`face.smooth = True`) by default + selective 46 deg EDGE_SPLIT on
  structural corners, 0 open shells, 0 inverted shells, linear `COLOR_0 >= 0.27`,
  zero `COLOR_1`, OPAQUE matte PBR (`roughnessFactor = 0.96`, `metallicFactor = 0.0`,
  `specularFactor = 0.0`, `doubleSided = false`), 2,000–8,000 tris budget.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_canopy_tower.py"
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

ASSET_ID = "pp_jungle_canopy_tower"
FOOT_Z0 = -1.80
DECK_Z = 8.40
DECK_THICK = 0.18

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


# ---------------------------------------------------------------------------
# Materials (read-only Wave 7 textures)
# ---------------------------------------------------------------------------


def make_materials() -> list[bpy.types.Material]:
    images: dict[str, bpy.types.Image] = {}
    for key, fname in SHARED_TEXTURES.items():
        path = os.path.join(TEX_DIR, fname)
        assert os.path.isfile(path), f"Missing Wave 7 texture: {path}"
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
    scale = 0.55 if mat_idx == MAT_CANE else 0.50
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
    """Closed outward-wound welded axis-aligned box."""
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
    """Closed outward-wound prism connecting polygon bot_pts to top_pts."""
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
    """Closed outward-wound tapered bamboo/timber post with optional bamboo node bulges."""
    rings: list[list[bmesh.types.BMVert]] = []
    zs: list[float] = []
    for iz in range(segments_z + 1):
        t = iz / segments_z
        z = z0 + (z1 - z0) * t
        r = r0 + (r1 - r0) * t
        if segments_z >= 3 and 0 < iz < segments_z:
            r *= 1.0 + 0.045 * (1.0 if iz % 2 == 1 else -0.3)
        ring = []
        for i in range(sides):
            ang = 2.0 * math.pi * i / sides
            ring.append(bm.verts.new((cx + r * math.cos(ang), cy + r * math.sin(ang), z)))
        rings.append(ring)
        zs.append(z)

    for iz in range(segments_z):
        t0, t1 = iz / segments_z, (iz + 1) / segments_z
        c0, c1 = lerp_col(c_bot, c_top, t0), lerp_col(c_bot, c_top, t1)
        r_lo, r_hi = rings[iz], rings[iz + 1]
        z_lo, z_hi = zs[iz], zs[iz + 1]
        for i in range(sides):
            j = (i + 1) % sides
            f = bm.faces.new([r_lo[i], r_lo[j], r_hi[j], r_hi[i]])
            f.material_index = mat_idx
            f.smooth = True
            u0, u1 = i / sides, (i + 1) / sides
            for lp, uvp, cv in zip(
                f.loops,
                [(u0, z_lo * 0.48), (u1, z_lo * 0.48), (u1, z_hi * 0.48), (u0, z_hi * 0.48)],
                [c0, c0, c1, c1],
            ):
                lp[uv].uv = uvp
                lp[col] = cv

    fb = bm.faces.new(list(reversed(rings[0])))
    fb.material_index = mat_idx
    fb.smooth = False
    for lp in fb.loops:
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.y * 0.5)
        lp[col] = c_bot

    ft = bm.faces.new(rings[-1])
    ft.material_index = mat_idx
    ft.smooth = False
    for lp in ft.loops:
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
    """Closed outward-wound oriented rectangular timber beam from p0 to p1."""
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
    """Closed smooth outward-wound cylindrical bamboo pole following a 3D polyline."""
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
            p = pts[i] + r * (math.cos(ang) * side + math.sin(ang) * up)
            ring.append(bm.verts.new(p))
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
            u0, u1 = k / sides, (k + 1) / sides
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


def add_tapered_leg(
    bm: bmesh.types.BMesh,
    uv,
    col,
    p0: Vector,
    p1: Vector,
    r0: float,
    r1: float,
    sides: int,
    mat_idx: int,
    c0: tuple[float, float, float, float],
    c1: tuple[float, float, float, float],
    segments: int = 1,
) -> None:
    """Closed outward-wound battered circular leg with horizontal bottom/top caps."""
    rings: list[list[bmesh.types.BMVert]] = []
    zs: list[float] = []
    for iseg in range(segments + 1):
        t = iseg / segments
        pc = p0.lerp(p1, t)
        r = r0 + (r1 - r0) * t
        if segments >= 3 and 0 < iseg < segments:
            r *= 1.0 + 0.03 * (1.0 if iseg % 2 == 1 else -0.25)
        ring = []
        for i in range(sides):
            ang = 2.0 * math.pi * i / sides
            ring.append(bm.verts.new((pc.x + r * math.cos(ang), pc.y + r * math.sin(ang), pc.z)))
        rings.append(ring)
        zs.append(pc.z)

    for iseg in range(segments):
        ca = lerp_col(c0, c1, iseg / segments)
        cb = lerp_col(c0, c1, (iseg + 1) / segments)
        r_lo, r_hi = rings[iseg], rings[iseg + 1]
        z_lo, z_hi = zs[iseg], zs[iseg + 1]
        for i in range(sides):
            j = (i + 1) % sides
            f = bm.faces.new([r_lo[i], r_lo[j], r_hi[j], r_hi[i]])
            f.material_index = mat_idx
            f.smooth = True
            u0, u1 = i / sides, (i + 1) / sides
            for lp, uvp, cv in zip(
                f.loops,
                [(u0, z_lo * 0.45), (u1, z_lo * 0.45), (u1, z_hi * 0.45), (u0, z_hi * 0.45)],
                [ca, ca, cb, cb],
            ):
                lp[uv].uv = uvp
                lp[col] = cv

    fb = bm.faces.new(list(reversed(rings[0])))
    fb.material_index = mat_idx
    fb.smooth = False
    for lp in fb.loops:
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.y * 0.5)
        lp[col] = c0

    ft = bm.faces.new(rings[-1])
    ft.material_index = mat_idx
    ft.smooth = False
    for lp in ft.loops:
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.y * 0.5)
        lp[col] = c1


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
    """Closed outward-wound ceramic/woven vessel from (z_rel, radius) profile."""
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
        lp[col] = c_bot
        lp[uv].uv = (lp.vert.co.x, lp.vert.co.y)


# ---------------------------------------------------------------------------
# Sweeping Pyramidal Palm-Thatch Roof Tier (with hip point sampler)
# ---------------------------------------------------------------------------


def eval_pyramidal_pt(
    t: float,
    side_idx: int,
    s_frac: float,
    z_eave: float,
    z_peak: float,
    half_eave: float,
    half_top: float,
    flare_corner: float,
    eave_wave_amp: float = 0.04,
) -> Vector:
    half_w = half_eave + (half_top - half_eave) * (t ** 0.85)
    u = -1.0 + 2.0 * s_frac
    if side_idx == 0:
        x, y = u * half_w, -half_w
    elif side_idx == 1:
        x, y = half_w, u * half_w
    elif side_idx == 2:
        x, y = -u * half_w, half_w
    else:
        x, y = -half_w, -u * half_w
    corner_w = abs(u) ** 2.15
    z_curve = z_eave + (z_peak - z_eave) * (0.66 * t + 0.34 * (t ** 1.75))
    z_flare = flare_corner * corner_w * ((1.0 - t) ** 1.55)
    wave = eave_wave_amp * math.sin(s_frac * math.pi * 4.0) * ((1.0 - t) ** 2.2)
    out_sweep = 1.0 + 0.075 * corner_w * ((1.0 - t) ** 1.5)
    return Vector((x * out_sweep, y * out_sweep, z_curve + z_flare + wave))


def add_pyramidal_thatch_tier(
    bm: bmesh.types.BMesh,
    uv,
    col,
    z_eave: float,
    z_peak: float,
    half_eave: float,
    half_top: float,
    thick: float,
    flare_corner: float,
    c_under: tuple[float, float, float, float],
    c_eave: tuple[float, float, float, float],
    c_mid: tuple[float, float, float, float],
    c_ridge: tuple[float, float, float, float],
    n_rings: int = 5,
    n_side: int = 6,
    eave_wave_amp: float = 0.04,
) -> None:
    """Closed outward-wound sweeping flared 4-sided pyramidal palm-thatch roof tier."""
    perim_n = 4 * n_side
    top_rings: list[list[bmesh.types.BMVert]] = []
    bot_rings: list[list[bmesh.types.BMVert]] = []
    slope_len = math.hypot(half_eave - half_top, z_peak - z_eave)

    for ir in range(n_rings + 1):
        t = ir / n_rings
        rt = []
        rb = []
        dz = thick * (1.14 - 0.30 * t)
        for side_idx in range(4):
            for k in range(n_side):
                pt = eval_pyramidal_pt(
                    t, side_idx, k / n_side, z_eave, z_peak, half_eave, half_top, flare_corner, eave_wave_amp
                )
                rt.append(bm.verts.new(pt))
                rb.append(bm.verts.new(pt - Vector((0.0, 0.0, dz))))
        top_rings.append(rt)
        bot_rings.append(rb)

    def _th_col(t: float, is_top: bool):
        if not is_top:
            return c_under
        if t < 0.48:
            return lerp_col(c_eave, c_mid, t / 0.48)
        return lerp_col(c_mid, c_ridge, (t - 0.48) / 0.52)

    def _slope_uv(p: Vector, side_idx: int, t: float) -> tuple[float, float]:
        # World-proportional horizontal coordinate along the roof face prevents pinching
        # while V increases smoothly upslope (matching roof_palm_thatch.png scalloped courses)
        horiz = p.x if side_idx in (0, 2) else p.y
        return (horiz * 0.44, t * slope_len * 0.54)

    for ir in range(n_rings):
        t0, t1 = ir / n_rings, (ir + 1) / n_rings
        c0t, c1t = _th_col(t0, True), _th_col(t1, True)
        c0b, c1b = _th_col(t0, False), _th_col(t1, False)
        for j in range(perim_n):
            jn = (j + 1) % perim_n
            side_idx = j // n_side
            vt = [top_rings[ir][j], top_rings[ir][jn], top_rings[ir + 1][jn], top_rings[ir + 1][j]]
            ft = bm.faces.new(vt)
            ft.material_index = MAT_THATCH
            ft.smooth = True
            for lp, tv, cv in zip(ft.loops, [t0, t0, t1, t1], [c0t, c0t, c1t, c1t]):
                lp[uv].uv = _slope_uv(lp.vert.co, side_idx, tv)
                lp[col] = cv

            vb = [bot_rings[ir][j], bot_rings[ir + 1][j], bot_rings[ir + 1][jn], bot_rings[ir][jn]]
            fb = bm.faces.new(vb)
            fb.material_index = MAT_THATCH
            fb.smooth = True
            for lp, tv, cv in zip(fb.loops, [t0, t1, t1, t0], [c0b, c1b, c1b, c0b]):
                lp[uv].uv = _slope_uv(lp.vert.co, side_idx, tv)
                lp[col] = cv

    # Eave fascia ring
    for j in range(perim_n):
        jn = (j + 1) % perim_n
        side_idx = j // n_side
        fe = bm.faces.new([bot_rings[0][j], bot_rings[0][jn], top_rings[0][jn], top_rings[0][j]])
        fe.material_index = MAT_THATCH
        fe.smooth = False
        for lp in fe.loops:
            h_coord = lp.vert.co.x if side_idx in (0, 2) else lp.vert.co.y
            lp[uv].uv = (h_coord * 0.55, lp.vert.co.z * 0.78)
            lp[col] = c_eave

    ft_cap = bm.faces.new(top_rings[-1])
    ft_cap.material_index = MAT_THATCH
    ft_cap.smooth = False
    for lp in ft_cap.loops:
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.y * 0.5)
        lp[col] = c_ridge

    fb_cap = bm.faces.new(list(reversed(bot_rings[-1])))
    fb_cap.material_index = MAT_THATCH
    fb_cap.smooth = False
    for lp in fb_cap.loops:
        lp[uv].uv = (lp.vert.co.x * 0.5, lp.vert.co.y * 0.5)
        lp[col] = c_under


# ---------------------------------------------------------------------------
# Pass 2 HD Canopy Lookout Tower Geometry
# ---------------------------------------------------------------------------


def leg_xy(z: float) -> float:
    """Linear batter from ±2.18 m at Z=0.0 up to ±1.48 m at Z=DECK_Z, flaring to ±2.36 m at Z=-1.80."""
    if z < 0.0:
        t = clamp01(-z / abs(FOOT_Z0))
        return 2.18 + 0.18 * t
    t = clamp01(z / DECK_Z)
    return 2.18 + (1.48 - 2.18) * t


def build_canopy_tower(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Safe sRGB vertex colours (all >= 0.66 sRGB -> >= 0.39 linear >= 0.27)
    c_foot_bot = ao_col(0.67, cool=0.14)
    c_foot_top = ao_col(0.92, warm=0.04)
    c_deck_bot = ao_col(0.76, cool=0.07)
    c_deck_top = ao_col(0.97, warm=0.04)
    c_cane_bot = ao_col(0.85, cool=0.04)
    c_cane_top = ao_col(0.99, warm=0.03)
    c_dark_bot = ao_col(0.74, cool=0.08)
    c_dark_top = ao_col(0.90, warm=0.03)
    c_lash = ao_col(0.70, cool=0.06)
    c_thatch_under = ao_col(0.70, cool=0.12)
    c_thatch_eave = ao_col(0.84, cool=0.04)
    c_thatch_mid = ao_col(0.94, warm=0.03)
    c_thatch_ridge = ao_col(1.00, warm=0.06)
    # Terracotta water jar accent (matching pp_jungle_stilt_house)
    c_terra_bot = (0.88, 0.66, 0.66, 1.0)
    c_terra_top = (1.00, 0.72, 0.66, 1.0)

    leg_signs = [(-1.0, -1.0), (+1.0, -1.0), (+1.0, +1.0), (-1.0, +1.0)]
    bay_zs = [0.42, 3.08, 5.74, DECK_Z - DECK_THICK - 0.14]

    # -------------------------------------------------------------------------
    # 1. Four Battered Heavy Timber Legs (Z = -1.80 m -> DECK_Z) + Collared Footings
    # -------------------------------------------------------------------------
    for sx, sy in leg_signs:
        p_foot = Vector((sx * leg_xy(FOOT_Z0), sy * leg_xy(FOOT_Z0), FOOT_Z0))
        p_gnd = Vector((sx * leg_xy(0.0), sy * leg_xy(0.0), 0.0))
        p_top = Vector((sx * leg_xy(DECK_Z), sy * leg_xy(DECK_Z), DECK_Z - DECK_THICK + 0.03))
        # Heavy buried lower footing pier (-1.80 -> +0.46) with flared base cribbing collar
        p_col_top = Vector((sx * leg_xy(0.48), sy * leg_xy(0.48), 0.48))
        add_tapered_leg(bm, uv, col, p_foot, p_col_top, 0.255, 0.225, 8, MAT_TIMBER_DARK, c_foot_bot, c_dark_top, segments=2)
        # Main battered upper leg trunk (+0.42 -> DECK_Z)
        add_tapered_leg(bm, uv, col, p_gnd, p_top, 0.205, 0.162, 8, MAT_TIMBER_DARK, c_dark_bot, c_foot_top, segments=4)
        # Stepped timber footing collar ring right at ground grade (-0.30 .. +0.34)
        add_tapered_leg(
            bm, uv, col,
            Vector((sx * leg_xy(-0.30), sy * leg_xy(-0.30), -0.30)),
            Vector((sx * leg_xy(0.32), sy * leg_xy(0.32), 0.32)),
            0.295, 0.265, 8, MAT_TIMBER, c_foot_bot, c_deck_top,
        )
        # Rattan lashing bands at each bay girt junction
        for bz in bay_zs:
            add_tapered_leg(
                bm, uv, col,
                Vector((sx * leg_xy(bz - 0.13), sy * leg_xy(bz - 0.13), bz - 0.13)),
                Vector((sx * leg_xy(bz + 0.13), sy * leg_xy(bz + 0.13), bz + 0.13)),
                0.22, 0.22, 8, MAT_LASHING, c_lash, c_dark_top,
            )

    # -------------------------------------------------------------------------
    # 2. Horizontal Bay Girts & Staggered Diagonal X-Bracing (3 Bays)
    # -------------------------------------------------------------------------
    for bi, bz in enumerate(bay_zs):
        w = leg_xy(bz)
        for sy in (-1.0, +1.0):
            # Keep front (+Y) ground girt clear of the entry stairs opening on X > +0.40
            if bi == 0 and sy > 0.0:
                add_beam(bm, uv, col, Vector((-w, w, bz)), Vector((0.46, w, bz)), 0.16, 0.18, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
            else:
                add_beam(bm, uv, col, Vector((-w, sy * w, bz)), Vector((+w, sy * w, bz)), 0.16, 0.18, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        for sx in (-1.0, +1.0):
            add_beam(bm, uv, col, Vector((sx * w, -w, bz)), Vector((sx * w, +w, bz)), 0.16, 0.18, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

    for bi in range(len(bay_zs) - 1):
        za, zb = bay_zs[bi], bay_zs[bi + 1]
        wa, wb = leg_xy(za), leg_xy(zb)
        # Rear (-Y) and both side (±X) bays get full dramatic X-bracing;
        # Front (+Y) bay 0 gets a framed stair-portal header + knee braces so the stairs aren't blocked!
        for sy in (-1.0, +1.0):
            if bi == 0 and sy > 0.0:
                # Portal header beam at Z = 2.95 m + diagonal portal knee-braces
                add_beam(bm, uv, col, Vector((-wa, wa - 0.03, za)), Vector((0.0, wb - 0.03, zb)), 0.105, 0.115, MAT_TIMBER, c_dark_bot, c_deck_top)
                add_beam(bm, uv, col, Vector((+wb, wb + 0.02, zb - 0.85)), Vector((+wb - 0.85, wb + 0.02, zb)), 0.10, 0.11, MAT_TIMBER, c_dark_bot, c_deck_top)
            else:
                add_beam(bm, uv, col, Vector((-wa, sy * (wa - 0.03), za)), Vector((+wb, sy * (wb - 0.03), zb)), 0.10, 0.11, MAT_TIMBER, c_dark_bot, c_deck_top)
                add_beam(bm, uv, col, Vector((+wa, sy * (wa + 0.03), za)), Vector((-wb, sy * (wb + 0.03), zb)), 0.10, 0.11, MAT_TIMBER, c_dark_bot, c_deck_top)
        for sx in (-1.0, +1.0):
            add_beam(bm, uv, col, Vector((sx * (wa - 0.03), -wa, za)), Vector((sx * (wb - 0.03), +wb, zb)), 0.10, 0.11, MAT_TIMBER, c_dark_bot, c_deck_top)
            add_beam(bm, uv, col, Vector((sx * (wa + 0.03), +wa, za)), Vector((sx * (wb + 0.03), -wb, zb)), 0.10, 0.11, MAT_TIMBER, c_dark_bot, c_deck_top)

    # -------------------------------------------------------------------------
    # 3. Cantilevered 360-Deg Canopy Observation Deck (Z = 8.40 m, ±2.82 m)
    #    with Real Stairwell Hatch Opening (X = -1.58..-0.74, Y = -0.18..+1.42)
    # -------------------------------------------------------------------------
    DECK_HALF = 2.82
    HX0, HX1 = -1.58, -0.74
    HY0, HY1 = -0.18, +1.42

    # Four flush non-overlapping timber plank deck slabs forming a real stairwell opening
    add_box(bm, uv, col, HX1, DECK_HALF, -DECK_HALF, DECK_HALF, DECK_Z - DECK_THICK, DECK_Z, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    add_box(bm, uv, col, -DECK_HALF, HX0, -DECK_HALF, DECK_HALF, DECK_Z - DECK_THICK, DECK_Z, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    add_box(bm, uv, col, HX0, HX1, -DECK_HALF, HY0, DECK_Z - DECK_THICK, DECK_Z, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    add_box(bm, uv, col, HX0, HX1, HY1, DECK_HALF, DECK_Z - DECK_THICK, DECK_Z, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")

    # Proud chamfered rim fascia skirt around deck perimeter (matching pp_jungle_stilt_house)
    add_box(bm, uv, col, -DECK_HALF - 0.035, DECK_HALF + 0.035, DECK_HALF - 0.01, DECK_HALF + 0.04, DECK_Z - DECK_THICK - 0.04, DECK_Z - 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
    add_box(bm, uv, col, -DECK_HALF - 0.035, DECK_HALF + 0.035, -DECK_HALF - 0.04, -DECK_HALF + 0.01, DECK_Z - DECK_THICK - 0.04, DECK_Z - 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
    add_box(bm, uv, col, -DECK_HALF - 0.04, -DECK_HALF + 0.01, -DECK_HALF, DECK_HALF, DECK_Z - DECK_THICK - 0.04, DECK_Z - 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_y")
    add_box(bm, uv, col, DECK_HALF - 0.01, DECK_HALF + 0.04, -DECK_HALF, DECK_HALF, DECK_Z - DECK_THICK - 0.04, DECK_Z - 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_y")

    # Under-deck primary cantilever bearer beams (along X and Y) & intermediate joists
    for by in (-DECK_HALF + 0.22, -1.48, +1.48, DECK_HALF - 0.22):
        add_box(bm, uv, col, -DECK_HALF + 0.08, DECK_HALF - 0.08, by - 0.095, by + 0.095, DECK_Z - DECK_THICK - 0.20, DECK_Z - DECK_THICK - 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
    for bx in (-DECK_HALF + 0.22, -1.48, 0.0, +1.48, DECK_HALF - 0.22):
        add_box(bm, uv, col, bx - 0.08, bx + 0.08, -DECK_HALF + 0.08, DECK_HALF - 0.08, DECK_Z - DECK_THICK - 0.11, DECK_Z - DECK_THICK + 0.01, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_y")

    # Bold diagonal corbel knee-struts springing from legs out to deck corners + mid-edges
    w_corb = leg_xy(DECK_Z - 1.65)
    for sx, sy in leg_signs:
        # Diagonal corner cantilever brace
        add_beam(
            bm, uv, col,
            Vector((sx * w_corb, sy * w_corb, DECK_Z - 1.65)),
            Vector((sx * (DECK_HALF - 0.20), sy * (DECK_HALF - 0.20), DECK_Z - DECK_THICK - 0.06)),
            0.14, 0.16, MAT_TIMBER_DARK, c_dark_bot, c_dark_top,
        )
        # Side-edge cantilever struts (in X and Y from each leg)
        add_beam(
            bm, uv, col,
            Vector((sx * leg_xy(DECK_Z - 1.25), sy * leg_xy(DECK_Z - 1.25), DECK_Z - 1.25)),
            Vector((sx * (DECK_HALF - 0.22), sy * 1.48, DECK_Z - DECK_THICK - 0.06)),
            0.11, 0.13, MAT_TIMBER_DARK, c_dark_bot, c_dark_top,
        )
        add_beam(
            bm, uv, col,
            Vector((sx * leg_xy(DECK_Z - 1.25), sy * leg_xy(DECK_Z - 1.25), DECK_Z - 1.25)),
            Vector((sx * 1.48, sy * (DECK_HALF - 0.22), DECK_Z - DECK_THICK - 0.06)),
            0.11, 0.13, MAT_TIMBER_DARK, c_dark_bot, c_dark_top,
        )

    # Full Wraparound Bamboo Catwalk Balustrade (matching pp_jungle_stilt_house)
    rail_z_top = DECK_Z + 1.00
    rail_z_mid = DECK_Z + 0.52
    rail_z_bot = DECK_Z + 0.15
    R_OFF = DECK_HALF - 0.11
    post_coords = [-R_OFF, -0.92, +0.92, +R_OFF]
    for sy in (-R_OFF, +R_OFF):
        for px in post_coords:
            add_box(bm, uv, col, px - 0.068, px + 0.068, sy - 0.068, sy + 0.068, DECK_Z - 0.01, rail_z_top + 0.11, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
            add_box(bm, uv, col, px - 0.086, px + 0.086, sy - 0.086, sy + 0.086, rail_z_top + 0.09, rail_z_top + 0.15, MAT_TIMBER, c_deck_bot, c_deck_top)
        add_box(bm, uv, col, -R_OFF + 0.05, R_OFF - 0.05, sy - 0.082, sy + 0.082, rail_z_top - 0.075, rail_z_top + 0.01, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
        add_box(bm, uv, col, -R_OFF + 0.05, R_OFF - 0.05, sy - 0.036, sy + 0.036, rail_z_mid - 0.04, rail_z_mid + 0.04, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
        add_box(bm, uv, col, -R_OFF + 0.05, R_OFF - 0.05, sy - 0.036, sy + 0.036, rail_z_bot - 0.035, rail_z_bot + 0.035, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
        for ib in range(1, 12):
            bx = -R_OFF + (2.0 * R_OFF) * ib / 12.0
            if any(abs(bx - px) < 0.16 for px in post_coords):
                continue
            add_box(bm, uv, col, bx - 0.022, bx + 0.022, sy - 0.022, sy + 0.022, rail_z_bot + 0.02, rail_z_top - 0.06, MAT_TIMBER, c_deck_bot, c_deck_top)

    for sx in (-R_OFF, +R_OFF):
        for py in (-0.92, +0.92):
            add_box(bm, uv, col, sx - 0.068, sx + 0.068, py - 0.068, py + 0.068, DECK_Z - 0.01, rail_z_top + 0.11, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
            add_box(bm, uv, col, sx - 0.086, sx + 0.086, py - 0.086, py + 0.086, rail_z_top + 0.09, rail_z_top + 0.15, MAT_TIMBER, c_deck_bot, c_deck_top)
        add_box(bm, uv, col, sx - 0.082, sx + 0.082, -R_OFF + 0.05, R_OFF - 0.05, rail_z_top - 0.075, rail_z_top + 0.01, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")
        add_box(bm, uv, col, sx - 0.036, sx + 0.036, -R_OFF + 0.05, R_OFF - 0.05, rail_z_mid - 0.04, rail_z_mid + 0.04, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")
        add_box(bm, uv, col, sx - 0.036, sx + 0.036, -R_OFF + 0.05, R_OFF - 0.05, rail_z_bot - 0.035, rail_z_bot + 0.035, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")
        for ib in range(1, 12):
            by = -R_OFF + (2.0 * R_OFF) * ib / 12.0
            if any(abs(by - py) < 0.16 for py in post_coords):
                continue
            add_box(bm, uv, col, sx - 0.022, sx + 0.022, by - 0.022, by + 0.022, rail_z_bot + 0.02, rail_z_top - 0.06, MAT_TIMBER, c_deck_bot, c_deck_top)

    # Interior stairwell hatch safety rail (3 sides: -X, +X, -Y; +Y open for stepping onto deck!)
    for (px, py) in [(HX0 - 0.03, HY0 - 0.03), (HX1 + 0.03, HY0 - 0.03), (HX0 - 0.03, HY1), (HX1 + 0.03, HY1)]:
        add_box(bm, uv, col, px - 0.045, px + 0.045, py - 0.045, py + 0.045, DECK_Z - 0.01, DECK_Z + 0.96, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
    for rz in (DECK_Z + 0.48, DECK_Z + 0.90):
        add_box(bm, uv, col, HX0 - 0.03, HX1 + 0.03, HY0 - 0.06, HY0, rz - 0.035, rz + 0.035, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
        add_box(bm, uv, col, HX0 - 0.06, HX0, HY0, HY1, rz - 0.035, rz + 0.035, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")
        add_box(bm, uv, col, HX1, HX1 + 0.06, HY0, HY1, rz - 0.035, rz + 0.035, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")

    # -------------------------------------------------------------------------
    # 4. Open-Air Woven-Cane Pavilion Lookout Core (Z = 8.40 -> 11.20 m, ±1.80 m)
    #    with Propped-Open Woven-Cane Sunshade Awnings & Interior Lookout Details
    # -------------------------------------------------------------------------
    CAB_H = 1.80
    WAIN_Z1 = DECK_Z + 1.06
    EAVE_Z = DECK_Z + 2.80
    WALL_T = 0.14

    # 4 heavy bamboo-timber pavilion corner columns + rattan lashing collars
    for sx, sy in leg_signs:
        add_cylinder_post(bm, uv, col, sx * CAB_H, sy * CAB_H, DECK_Z - 0.01, EAVE_Z + 0.24, 0.138, 0.120, 8, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, segments_z=2)
        add_cylinder_post(bm, uv, col, sx * CAB_H, sy * CAB_H, EAVE_Z - 0.20, EAVE_Z - 0.04, 0.148, 0.148, 8, MAT_LASHING, c_lash, c_dark_top)
        # Diagonal knee-braces into roof eave ring beams (both directions)
        add_beam(bm, uv, col, Vector((sx * CAB_H, sy * CAB_H, EAVE_Z - 0.72)), Vector((sx * (CAB_H - 0.72), sy * CAB_H, EAVE_Z - 0.02)), 0.085, 0.085, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        add_beam(bm, uv, col, Vector((sx * CAB_H, sy * CAB_H, EAVE_Z - 0.72)), Vector((sx * CAB_H, sy * (CAB_H - 0.72), EAVE_Z - 0.02)), 0.085, 0.085, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

    # Top roof wall-plate ring beams around pavilion
    for sy in (-CAB_H, +CAB_H):
        add_box(bm, uv, col, -CAB_H - 0.14, CAB_H + 0.14, sy - 0.095, sy + 0.095, EAVE_Z - 0.14, EAVE_Z + 0.06, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
    for sx in (-CAB_H, +CAB_H):
        add_box(bm, uv, col, sx - 0.095, sx + 0.095, -CAB_H - 0.14, CAB_H + 0.14, EAVE_Z - 0.14, EAVE_Z + 0.06, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_y")

    # Open-sided waist-high woven-cane windbreak walls (with doorway opening on +Y at X = -1.58..-0.54!)
    # Rear (-Y) wainscot panel
    add_box(bm, uv, col, -CAB_H + 0.08, CAB_H - 0.08, -CAB_H - 0.5 * WALL_T, -CAB_H + 0.5 * WALL_T, DECK_Z + 0.04, WAIN_Z1 - 0.04, MAT_CANE, c_cane_bot, c_cane_top)
    add_box(bm, uv, col, -CAB_H + 0.04, CAB_H - 0.04, -CAB_H - 0.10, -CAB_H + 0.10, WAIN_Z1 - 0.06, WAIN_Z1 + 0.05, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    add_box(bm, uv, col, -CAB_H + 0.04, CAB_H - 0.04, -CAB_H - 0.09, -CAB_H + 0.09, DECK_Z - 0.01, DECK_Z + 0.09, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
    # Front (+Y) partial wainscot panel (X = -0.48 .. +CAB_H - 0.08), leaving wide doorway directly aligned with stairwell!
    add_box(bm, uv, col, -0.48, CAB_H - 0.08, CAB_H - 0.5 * WALL_T, CAB_H + 0.5 * WALL_T, DECK_Z + 0.04, WAIN_Z1 - 0.04, MAT_CANE, c_cane_bot, c_cane_top)
    add_box(bm, uv, col, -0.52, CAB_H - 0.04, CAB_H - 0.10, CAB_H + 0.10, WAIN_Z1 - 0.06, WAIN_Z1 + 0.05, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    add_box(bm, uv, col, -0.52, CAB_H - 0.04, CAB_H - 0.09, CAB_H + 0.09, DECK_Z - 0.01, DECK_Z + 0.09, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
    # Doorway vertical jamb post at X = -0.52, Y = +CAB_H
    add_box(bm, uv, col, -0.60, -0.46, CAB_H - 0.085, CAB_H + 0.085, DECK_Z - 0.01, EAVE_Z - 0.10, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
    # Side (-X and +X) wainscot panels
    for sx in (-CAB_H, +CAB_H):
        add_box(bm, uv, col, sx - 0.5 * WALL_T, sx + 0.5 * WALL_T, -CAB_H + 0.08, CAB_H - 0.08, DECK_Z + 0.04, WAIN_Z1 - 0.04, MAT_CANE, c_cane_bot, c_cane_top)
        add_box(bm, uv, col, sx - 0.10, sx + 0.10, -CAB_H + 0.04, CAB_H - 0.04, WAIN_Z1 - 0.06, WAIN_Z1 + 0.05, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")
        add_box(bm, uv, col, sx - 0.09, sx + 0.09, -CAB_H + 0.04, CAB_H - 0.04, DECK_Z - 0.01, DECK_Z + 0.09, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_y")
        # Mid timber mullion stud on each side wainscot
        add_box(bm, uv, col, sx - 0.085, sx + 0.085, -0.06, 0.06, DECK_Z + 0.04, WAIN_Z1 - 0.02, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
    # Mid stud on rear wainscot & front right wainscot
    add_box(bm, uv, col, -0.06, 0.06, -CAB_H - 0.085, -CAB_H + 0.085, DECK_Z + 0.04, WAIN_Z1 - 0.02, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
    add_box(bm, uv, col, 0.58, 0.70, CAB_H - 0.085, CAB_H + 0.085, DECK_Z + 0.04, WAIN_Z1 - 0.02, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

    # Propped-open woven-cane tropical sunshade awnings on 3 main viewing bays (-Y, -X, +X)
    # plus partial awning over the +Y window bay (leaving the doorway clear!)
    def add_propped_awning_y(wx0: float, wx1: float, y_wall: float, sign_y: float) -> None:
        sh_h = 0.92
        ang = math.radians(40.0)
        y_hinge = y_wall + sign_y * 0.09
        z_hinge = EAVE_Z - 0.28
        y_tip = y_hinge + sign_y * sh_h * math.sin(ang)
        z_tip = z_hinge - sh_h * math.cos(ang)
        thick = 0.055
        n_out = Vector((0.0, sign_y * math.cos(ang), math.sin(ang))) * thick
        bot_p = [
            Vector((wx0, y_tip, z_tip)),
            Vector((wx1, y_tip, z_tip)),
            Vector((wx1, y_hinge, z_hinge)),
            Vector((wx0, y_hinge, z_hinge)),
        ]
        top_p = [p + n_out for p in bot_p]
        add_closed_prism(bm, uv, col, bot_p, top_p, MAT_CANE, c_cane_top, ao_col(1.00, warm=0.05))
        # Outer timber batten lip
        add_beam(bm, uv, col, Vector((wx0 - 0.02, y_tip, z_tip)) + n_out * 0.5, Vector((wx1 + 0.02, y_tip, z_tip)) + n_out * 0.5, 0.065, 0.075, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        # Twin bamboo prop sticks down to wainscot sill
        for px_s in (wx0 + 0.16, wx1 - 0.16):
            add_beam(bm, uv, col, Vector((px_s, y_wall + sign_y * 0.06, WAIN_Z1 + 0.02)), Vector((px_s, y_tip, z_tip + 0.01)), 0.030, 0.030, MAT_TIMBER, c_deck_bot, c_deck_top)

    def add_propped_awning_x(wy0: float, wy1: float, x_wall: float, sign_x: float) -> None:
        sh_h = 0.92
        ang = math.radians(40.0)
        x_hinge = x_wall + sign_x * 0.09
        z_hinge = EAVE_Z - 0.28
        x_tip = x_hinge + sign_x * sh_h * math.sin(ang)
        z_tip = z_hinge - sh_h * math.cos(ang)
        thick = 0.055
        n_out = Vector((sign_x * math.cos(ang), 0.0, math.sin(ang))) * thick
        bot_p = [
            Vector((x_tip, wy0, z_tip)),
            Vector((x_tip, wy1, z_tip)),
            Vector((x_hinge, wy1, z_hinge)),
            Vector((x_hinge, wy0, z_hinge)),
        ]
        top_p = [p + n_out for p in bot_p]
        add_closed_prism(bm, uv, col, bot_p, top_p, MAT_CANE, c_cane_top, ao_col(1.00, warm=0.05))
        add_beam(bm, uv, col, Vector((x_tip, wy0 - 0.02, z_tip)) + n_out * 0.5, Vector((x_tip, wy1 + 0.02, z_tip)) + n_out * 0.5, 0.065, 0.075, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        for py_s in (wy0 + 0.16, wy1 - 0.16):
            add_beam(bm, uv, col, Vector((x_wall + sign_x * 0.06, py_s, WAIN_Z1 + 0.02)), Vector((x_tip, py_s, z_tip + 0.01)), 0.030, 0.030, MAT_TIMBER, c_deck_bot, c_deck_top)

    add_propped_awning_y(-1.42, +1.42, -CAB_H, -1.0)
    add_propped_awning_y(-0.36, +1.50, +CAB_H, +1.0)
    add_propped_awning_x(-1.42, +1.42, -CAB_H, -1.0)
    add_propped_awning_x(-1.42, +1.42, +CAB_H, +1.0)

    # Interior Lookout Storytelling Accents (spotting map table + bench + terracotta water jar)
    # Spotting map table on east side of pavilion interior (X = +0.25..+1.15, Y = -0.55..+0.45)
    add_box(bm, uv, col, 0.25, 1.15, -0.55, 0.45, DECK_Z + 0.84, DECK_Z + 0.92, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    for tx in (0.34, 1.06):
        for ty in (-0.46, 0.36):
            add_box(bm, uv, col, tx - 0.04, tx + 0.04, ty - 0.04, ty + 0.04, DECK_Z - 0.01, DECK_Z + 0.85, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
    # Terracotta water jar on front-right observation catwalk corner
    jar_profile = [
        (0.00, 0.16),
        (0.14, 0.24),
        (0.32, 0.26),
        (0.48, 0.19),
        (0.56, 0.14),
        (0.62, 0.17),
    ]
    add_lathe_vessel(bm, uv, col, +2.24, +2.18, DECK_Z - 0.01, jar_profile, 10, MAT_CANE, c_terra_bot, c_terra_top)

    # -------------------------------------------------------------------------
    # 5. Two-Tier Sweeping Flared Palm-Thatch Canopy Roof Cap & Exposed Framing
    # -------------------------------------------------------------------------
    Z_EAVE1 = EAVE_Z - 0.34
    Z_PEAK1 = EAVE_Z + 1.88
    HALF_EAVE1 = 3.45
    HALF_TOP1 = 0.94
    THICK1 = 0.34
    FLARE1 = 0.46

    # Lower sweeping flared umbrella thatch tier
    add_pyramidal_thatch_tier(
        bm, uv, col,
        z_eave=Z_EAVE1,
        z_peak=Z_PEAK1,
        half_eave=HALF_EAVE1,
        half_top=HALF_TOP1,
        thick=THICK1,
        flare_corner=FLARE1,
        c_under=c_thatch_under,
        c_eave=c_thatch_eave,
        c_mid=c_thatch_mid,
        c_ridge=c_thatch_ridge,
        n_rings=5,
        n_side=5,
        eave_wave_amp=0.042,
    )

    # 4 Bold curved bamboo hip-ridge battens hugging each hip from upturned corner horn to cupola!
    for side_idx in range(4):
        hip_pts = []
        hip_rads = []
        p0_eave = eval_pyramidal_pt(0.0, side_idx, 0.0, Z_EAVE1, Z_PEAK1, HALF_EAVE1, HALF_TOP1, FLARE1, 0.042)
        horn_dir = Vector((p0_eave.x, p0_eave.y, 0.0)).normalized()
        hip_pts.append(p0_eave + horn_dir * 0.18 + Vector((0.0, 0.0, 0.16)))
        hip_rads.append(0.075)
        for ir in range(6):
            t = ir / 5.0
            p = eval_pyramidal_pt(t, side_idx, 0.0, Z_EAVE1, Z_PEAK1, HALF_EAVE1, HALF_TOP1, FLARE1, 0.042)
            hip_pts.append(p + Vector((0.0, 0.0, 0.075)))
            hip_rads.append(0.115 - 0.025 * t)
        add_curved_tube(bm, uv, col, hip_pts, hip_rads, 6, MAT_TIMBER_DARK, c_dark_top, c_dark_top)

        # Exposed underside hip rafter springing from pavilion corner post out to eave corner
        p_hip_in = eval_pyramidal_pt(0.75, side_idx, 0.0, Z_EAVE1, Z_PEAK1, HALF_EAVE1, HALF_TOP1, FLARE1, 0.0) - Vector((0, 0, THICK1 + 0.08))
        p_hip_out = eval_pyramidal_pt(0.05, side_idx, 0.0, Z_EAVE1, Z_PEAK1, HALF_EAVE1, HALF_TOP1, FLARE1, 0.0) - Vector((0, 0, THICK1 + 0.08))
        add_beam(bm, uv, col, p_hip_in, p_hip_out, 0.11, 0.13, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

        # Intermediate exposed underside rafter tails (3 per roof face)
        for s_r in (0.25, 0.50, 0.75):
            p_r0 = eval_pyramidal_pt(0.78, side_idx, s_r, Z_EAVE1, Z_PEAK1, HALF_EAVE1, HALF_TOP1, FLARE1, 0.0) - Vector((0, 0, THICK1 + 0.07))
            p_r1 = eval_pyramidal_pt(0.06, side_idx, s_r, Z_EAVE1, Z_PEAK1, HALF_EAVE1, HALF_TOP1, FLARE1, 0.0) - Vector((0, 0, THICK1 + 0.07))
            add_beam(bm, uv, col, p_r0, p_r1, 0.075, 0.105, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)

    # Vented Cupola Lantern Drum (4 corner posts + horizontal bamboo louver slats on all 4 sides)
    CUP_H = 0.76
    CUP_Z0 = EAVE_Z + 1.56
    CUP_Z1 = EAVE_Z + 2.38
    for sx, sy in leg_signs:
        add_cylinder_post(bm, uv, col, sx * CUP_H, sy * CUP_H, CUP_Z0, CUP_Z1, 0.075, 0.068, 8, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
    for il in range(3):
        lz = CUP_Z0 + 0.34 + il * 0.17
        for sy in (-CUP_H, +CUP_H):
            add_box(bm, uv, col, -CUP_H + 0.04, CUP_H - 0.04, sy - 0.032, sy + 0.032, lz - 0.03, lz + 0.03, MAT_TIMBER, c_dark_bot, c_deck_top, uv_axis="along_x")
        for sx in (-CUP_H, +CUP_H):
            add_box(bm, uv, col, sx - 0.032, sx + 0.032, -CUP_H + 0.04, CUP_H - 0.04, lz - 0.03, lz + 0.03, MAT_TIMBER, c_dark_bot, c_deck_top, uv_axis="along_y")

    # Upper Cupola Thatch Crown + Hip Battens + Sculpted Bamboo Finial Spire
    Z_EAVE2 = EAVE_Z + 2.12
    Z_PEAK2 = EAVE_Z + 3.22
    HALF_EAVE2 = 1.48
    HALF_TOP2 = 0.16
    FLARE2 = 0.20
    add_pyramidal_thatch_tier(
        bm, uv, col,
        z_eave=Z_EAVE2,
        z_peak=Z_PEAK2,
        half_eave=HALF_EAVE2,
        half_top=HALF_TOP2,
        thick=0.23,
        flare_corner=FLARE2,
        c_under=c_thatch_under,
        c_eave=c_thatch_eave,
        c_mid=c_thatch_mid,
        c_ridge=c_thatch_ridge,
        n_rings=4,
        n_side=4,
        eave_wave_amp=0.022,
    )
    for side_idx in range(4):
        hip2 = [
            eval_pyramidal_pt(ir / 4.0, side_idx, 0.0, Z_EAVE2, Z_PEAK2, HALF_EAVE2, HALF_TOP2, FLARE2, 0.022) + Vector((0, 0, 0.048))
            for ir in range(5)
        ]
        add_curved_tube(bm, uv, col, hip2, [0.072 - 0.014 * (ir / 4.0) for ir in range(5)], 6, MAT_TIMBER_DARK, c_dark_top, c_dark_top)

    # Finial cap collar, lashing rings, and tapered bamboo spire
    add_cylinder_post(bm, uv, col, 0.0, 0.0, Z_PEAK2 - 0.08, Z_PEAK2 + 0.16, 0.21, 0.13, 10, MAT_LASHING, c_lash, c_dark_top)
    add_cylinder_post(bm, uv, col, 0.0, 0.0, Z_PEAK2 + 0.08, Z_PEAK2 + 0.96, 0.078, 0.026, 8, MAT_TIMBER, c_dark_top, c_deck_top, segments_z=3)

    # -------------------------------------------------------------------------
    # 6. Front Entry Stoop (+Y, Z = 1.15 m) + Buried Sub-Stairs to Exact Z = -1.80 m
    # -------------------------------------------------------------------------
    STOOP_Z = 1.15
    ST_Y0, ST_Y1 = 1.76, 2.44  # max Y = +2.44 m -> 2.44 * tan(35 deg) = 1.71 m < 1.80 m!
    add_box(bm, uv, col, 0.56, 1.68, ST_Y0, ST_Y1, STOOP_Z - 0.16, STOOP_Z, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
    # Four stoop pilings down to exact FOOT_Z0 = -1.80 m
    for lpx in (0.68, 1.56):
        for lpy in (ST_Y0 + 0.10, ST_Y1 - 0.10):
            add_cylinder_post(bm, uv, col, lpx, lpy, FOOT_Z0, STOOP_Z - 0.14, 0.112, 0.102, 8, MAT_TIMBER_DARK, c_foot_bot, c_dark_top)

    # Stoop corner newel posts & guard rails (+X edge and +Y outer edge)
    for npx, npy in [(1.58, ST_Y1 - 0.08), (1.58, ST_Y0 + 0.08), (0.62, ST_Y1 - 0.08)]:
        add_box(bm, uv, col, npx - 0.055, npx + 0.055, npy - 0.055, npy + 0.055, STOOP_Z - 0.01, STOOP_Z + 1.00, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        add_box(bm, uv, col, npx - 0.072, npx + 0.072, npy - 0.072, npy + 0.072, STOOP_Z + 0.98, STOOP_Z + 1.04, MAT_TIMBER, c_deck_bot, c_deck_top)
    for rz in (STOOP_Z + 0.48, STOOP_Z + 0.90):
        add_box(bm, uv, col, 0.62, 1.58, ST_Y1 - 0.115, ST_Y1 - 0.045, rz - 0.038, rz + 0.038, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
        add_box(bm, uv, col, 1.545, 1.615, ST_Y0 + 0.08, ST_Y1 - 0.08, rz - 0.038, rz + 0.038, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")

    # Continuous exterior timber stairs + buried sub-stairs along -X (Z = +1.15 -> -1.80 m)
    # 6 above-ground steps + 9 buried sub-stair steps = 15 steps total (riser = 0.1967 m, run = 0.195 m)
    n_above = 6
    n_below = 9
    n_ext = n_above + n_below
    x_s0 = 0.56
    tread_run = 0.195
    riser_h = (STOOP_Z - FOOT_Z0) / n_ext
    x_s1 = x_s0 - n_ext * tread_run  # -2.365 m (compactly within tower width!)

    # Twin sloped closed stringers terminating FLUSH at Z = FOOT_Z0 (-1.80 m)
    for sy_c in (ST_Y0 + 0.075, ST_Y1 - 0.075):
        ht = 0.052
        bot_p = [
            Vector((x_s1, sy_c - ht, FOOT_Z0)),
            Vector((x_s1 + 0.34, sy_c - ht, FOOT_Z0)),
            Vector((x_s0 + 0.06, sy_c - ht, STOOP_Z - 0.30)),
            Vector((x_s0 + 0.06, sy_c - ht, STOOP_Z - 0.03)),
            Vector((x_s1, sy_c - ht, FOOT_Z0 + 0.24)),
        ]
        top_p = [p + Vector((0.0, 2.0 * ht, 0.0)) for p in bot_p]
        add_closed_prism(bm, uv, col, bot_p, top_p, MAT_TIMBER_DARK, c_foot_bot, c_dark_top)

    # Solid closed treads + risers down to -1.80 m
    for i in range(n_ext):
        zt = STOOP_Z - (i + 1) * riser_h
        zb = max(FOOT_Z0, zt - 0.22)
        xa = x_s0 - (i + 1) * tread_run - 0.02
        xb = x_s0 - i * tread_run + 0.045
        is_sub = zt < 0.01
        add_box(
            bm, uv, col, xa, xb, ST_Y0 + 0.04, ST_Y1 - 0.04, zb, zt,
            MAT_TIMBER, c_foot_bot if is_sub else c_deck_bot, c_dark_top if is_sub else c_deck_top,
            uv_axis="along_y",
        )

    # Buried support posts beneath stringers down to exact FOOT_Z0 = -1.80 m
    for sx_p, z_cap in [(-0.12, 0.34), (-0.98, -0.46), (-1.78, -1.16)]:
        for sy_c in (ST_Y0 + 0.075, ST_Y1 - 0.075):
            add_cylinder_post(bm, uv, col, sx_p, sy_c, FOOT_Z0, z_cap, 0.092, 0.086, 8, MAT_TIMBER_DARK, c_foot_bot, c_dark_top)

    # Outer handrail + balusters along above-ground exterior stair run (+Y edge) + buried lower newel
    x_gnd = x_s0 - n_above * tread_run  # -0.61 m
    add_box(bm, uv, col, x_gnd - 0.055, x_gnd + 0.055, ST_Y1 - 0.135, ST_Y1 - 0.025, FOOT_Z0, 0.92, MAT_TIMBER_DARK, c_foot_bot, c_dark_top)
    add_box(bm, uv, col, x_gnd - 0.072, x_gnd + 0.072, ST_Y1 - 0.152, ST_Y1 - 0.008, 0.90, 0.96, MAT_TIMBER, c_deck_bot, c_deck_top)
    add_beam(bm, uv, col, Vector((x_s0 + 0.06, ST_Y1 - 0.08, STOOP_Z + 0.90)), Vector((x_gnd, ST_Y1 - 0.08, 0.88)), 0.082, 0.082, MAT_TIMBER, c_deck_bot, c_deck_top)
    add_beam(bm, uv, col, Vector((x_s0 + 0.06, ST_Y1 - 0.08, STOOP_Z + 0.48)), Vector((x_gnd, ST_Y1 - 0.08, 0.46)), 0.052, 0.052, MAT_TIMBER, c_deck_bot, c_deck_top)
    for ib in range(1, 5):
        t = ib / 5.0
        bx = x_s0 + (x_gnd - x_s0) * t
        zb = (STOOP_Z - 0.08) + (0.04 - (STOOP_Z - 0.08)) * t
        add_box(bm, uv, col, bx - 0.022, bx + 0.022, ST_Y1 - 0.102, ST_Y1 - 0.058, zb, zb + 0.86, MAT_TIMBER, c_deck_bot, c_deck_top)

    # -------------------------------------------------------------------------
    # 7. Interior 3-Flight Switchback Timber Staircase (Z = 1.15 -> 8.40 m)
    #    with Structural Landing Bearers, Guardrails & Balusters
    # -------------------------------------------------------------------------
    L1_Z = 3.55
    L2_Z = 5.95
    # Landing 1 (+X, -Y) at Z = 3.55 m
    L1 = (0.72, 1.66, -1.66, -0.74, L1_Z)
    # Landing 2 (-X, -Y) at Z = 5.95 m
    L2 = (-1.60, -0.74, -1.58, -0.72, L2_Z)

    for (lx0, lx1, ly0, ly1, lz) in (L1, L2):
        add_box(bm, uv, col, lx0, lx1, ly0, ly1, lz - 0.14, lz, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")
        # Full-span structural bearer beams anchoring the landing cleanly into the trestle frame
        wb = leg_xy(lz - 0.22)
        add_box(bm, uv, col, -wb, wb, ly0 + 0.04, ly0 + 0.18, lz - 0.26, lz - 0.13, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
        add_box(bm, uv, col, -wb, wb, ly1 - 0.18, ly1 - 0.04, lz - 0.26, lz - 0.13, MAT_TIMBER_DARK, c_dark_bot, c_dark_top, uv_axis="along_x")
        # Landing corner posts & outer bamboo guard rails
        for px in (lx0 + 0.05, lx1 - 0.05):
            for py in (ly0 + 0.05, ly1 - 0.05):
                add_box(bm, uv, col, px - 0.042, px + 0.042, py - 0.042, py + 0.042, lz - 0.01, lz + 0.94, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
        # Rear (-Y) guardrail on both landings
        for rz in (lz + 0.46, lz + 0.88):
            add_box(bm, uv, col, lx0 + 0.04, lx1 - 0.04, ly0 + 0.02, ly0 + 0.08, rz - 0.032, rz + 0.032, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")

    # Outer side guardrails on Landing 1 (+X) and Landing 2 (-X)
    for rz in (L1_Z + 0.46, L1_Z + 0.88):
        add_box(bm, uv, col, L1[1] - 0.08, L1[1] - 0.02, L1[2] + 0.04, L1[3] - 0.04, rz - 0.032, rz + 0.032, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")
    for rz in (L2_Z + 0.46, L2_Z + 0.88):
        add_box(bm, uv, col, L2[0] + 0.02, L2[0] + 0.08, L2[2] + 0.04, L2[3] - 0.04, rz - 0.032, rz + 0.032, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")

    def add_interior_flight(p_lo: Vector, p_hi: Vector, width: float, n_steps: int) -> None:
        dxy = Vector((p_hi.x - p_lo.x, p_hi.y - p_lo.y, 0.0))
        fwd2 = dxy.normalized()
        perp = Vector((-fwd2.y, fwd2.x, 0.0))
        for s_off in (-0.43 * width, +0.43 * width):
            off = perp * s_off
            # Twin sloped timber stringers
            add_beam(bm, uv, col, p_lo + off - Vector((0, 0, 0.13)), p_hi + off - Vector((0, 0, 0.13)), 0.085, 0.18, MAT_TIMBER_DARK, c_dark_bot, c_dark_top)
            # Top & mid bamboo handrails
            add_beam(bm, uv, col, p_lo + off + Vector((0, 0, 0.90)), p_hi + off + Vector((0, 0, 0.90)), 0.068, 0.068, MAT_TIMBER, c_deck_bot, c_deck_top)
            add_beam(bm, uv, col, p_lo + off + Vector((0, 0, 0.48)), p_hi + off + Vector((0, 0, 0.48)), 0.044, 0.044, MAT_TIMBER, c_deck_bot, c_deck_top)
            # Vertical handrail balusters along flight
            for ib in range(1, 4):
                pt_b = p_lo.lerp(p_hi, ib / 4.0) + off
                add_box(bm, uv, col, pt_b.x - 0.022, pt_b.x + 0.022, pt_b.y - 0.022, pt_b.y + 0.022, pt_b.z - 0.10, pt_b.z + 0.88, MAT_TIMBER, c_deck_bot, c_deck_top)
        # Solid timber stair treads
        for i in range(n_steps):
            t = (i + 0.5) / n_steps
            pt = p_lo.lerp(p_hi, t)
            if abs(fwd2.x) >= abs(fwd2.y):
                add_box(bm, uv, col, pt.x - 0.125, pt.x + 0.125, pt.y - 0.48 * width, pt.y + 0.48 * width, pt.z - 0.065, pt.z, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_y")
            else:
                add_box(bm, uv, col, pt.x - 0.48 * width, pt.x + 0.48 * width, pt.y - 0.125, pt.y + 0.125, pt.z - 0.065, pt.z, MAT_TIMBER, c_deck_bot, c_deck_top, uv_axis="along_x")

    # Flight 1: Stoop (+1.16, +1.76, 1.15) -> Landing 1 (+1.16, -0.74, 3.55)
    add_interior_flight(Vector((1.16, 1.76, STOOP_Z)), Vector((1.16, -0.74, L1_Z)), 0.86, 11)
    # Flight 2: Landing 1 (+0.72, -1.18, 3.55) -> Landing 2 (-0.74, -1.18, 5.95)
    add_interior_flight(Vector((0.72, -1.18, L1_Z)), Vector((-0.74, -1.18, L2_Z)), 0.84, 10)
    # Flight 3: Landing 2 (-1.16, -0.72, 5.95) -> Deck Stairwell Arrival (-1.16, +1.42, DECK_Z)
    add_interior_flight(Vector((-1.16, -0.72, L2_Z)), Vector((-1.16, HY1, DECK_Z)), 0.82, 11)

    # -------------------------------------------------------------------------
    # Finalize mesh: default smooth shading + selective 46 deg EDGE_SPLIT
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
    mod.split_angle = math.radians(46.0)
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

    out_img = bpy.data.images.new("_canopy_tower_final_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def render_final_preview(obj: bpy.types.Object) -> str:
    """4-panel Cycles preview (24 samples, 1280x800):
    1) Top-Left:     Front-Right 3/4 (+Y entry portal, stairs, deck, flared two-tier thatch cap)
    2) Top-Right:    Upper Canopy Deck & Pavilion Close-Up (balustrade, awnings, hip ridges, cupola)
    3) Bottom-Left:  Rear-Left 3/4 (-Y X-bracing, landings, interior stairs, awnings)
    4) Bottom-Right: Unbroken 35 deg downhill slope grounding check (footings & sub-stairs!)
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

    bpy.ops.mesh.primitive_plane_add(size=100.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_ground"
    ground.data.materials.append(ground_mat)

    # Unbroken 35-degree jungle hillside slope passing through (0, 0, 0), sloping downhill toward +Y!
    bpy.ops.mesh.primitive_plane_add(size=100.0, location=(0.0, 0.0, 0.0))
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
        # Panel 0 (Top-Left): Full Front-Right 3/4 (+Y entry portal, stairs, full tower silhouette)
        ((+17.2, +20.0, 8.6), (0.0, 0.0, 7.5), 33.0, False),
        # Panel 1 (Top-Right): Upper Observation Deck & Two-Tier Thatch Cap Close-Up
        ((-10.2, +11.8, 12.6), (0.0, 0.0, 11.1), 34.0, False),
        # Panel 2 (Bottom-Left): Rear-Left 3/4 (-Y X-bracing, landings, propped awnings)
        ((-17.4, -19.6, 8.8), (0.0, 0.0, 7.5), 33.0, False),
        # Panel 3 (Bottom-Right): 35-deg downhill jungle hillside slope grounding check (footings & sub-stairs!)
        ((-15.8, +18.0, 4.6), (-0.1, 0.4, 6.2), 27.0, True),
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
    obj = build_canopy_tower(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} Pass 2 (High-Detail Polish) Summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Preview:         {preview_path}")
    print(f"Textures ({len(stats['textures'])}):   {', '.join(stats['textures'])}")
    print("Facing:          Blender +Y -> glTF -Z (front entry stoop, portal & sub-stairs face +Y / glTF -Z)")
    print(f"AABB min (glTF): X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m")
    print(f"AABB max (glTF): X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m")
    print(
        f"Size (glTF):     W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m "
        f"(above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m"
    )
    print(f"Buried depth:    glTF Y = {mn[1]:.3f} m (footings + sub-stairs, 35 deg slope verified)")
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
