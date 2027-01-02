# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (High-Detail Polish) for `pp_gondola_pylon` (Alpine Ski-Lift / Cable-Car Truss Pylon + Passing Cabin).

Authors the heroic high-alpine cable-car truss pylon for Penguin Pass (Acts 3 & 4)
in Blender 5.3 matching the Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`)
and Blender-to-Godot contract (`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m; cable runs along Blender Y -> glTF Z):
- Footprint: ~4.4 x 4.4 m battered chamfered granite footing pier with stepped corner quoins
  and forged-iron anchor bolt heads, extending solidly down to Z = -2.50 m (closed bottom cap)
  for zero floating edges on steep 35-deg alpine slopes.
- Height: 18.50 m above Z = 0.0 to top maintenance mast beacon.
- Tapered forged-iron 4-leg lattice tower (Z = 2.20..16.80 m) with bold chamfered corner
  legs (~0.28 m thick), 5 clear bays of diagonal X-struts (>= 0.16 m) cleanly below the
  catwalk, bolted triangular crossarm/lattice gusset plates, vertical service ladder with
  top safety cage hoop, bold sun-yellow/iron pylon number plaque ("4"), and upper
  maintenance catwalk (Z = 15.18 m) with top rail, mid-rail, and toe-kick boards.
- Wide cantilevered T-crossarm (Z = 16.30..16.82 m, X = -3.8..+3.8 m) with knee-braces
  and twin curved sheave-wheel rocker batteries featuring 12-sided flanged grooved sheave
  wheels with forged-iron hub caps, articulated twin rocker sub-bars, and chamfered
  haul-cable stubs threading through both -X and +X wheel grooves.
- Suspended passing retro matte-red & sun-yellow gondola cabin (~2.1 x 1.6 x 2.1 m)
  hanging from the +X haul cable with exterior ski-quiver racks, recessed door seam &
  galvanized handle trim, roof vent louver, and continuous curved swan-neck hanger with
  spring-loaded grip jaw housing.
- Shared read-only textures from `godot/assets/penguin-pass/textures/` (never created or
  overwritten here; deduplicated `images[]` URIs in glTF): `mat_alpine_stone.png`,
  `mat_forged_iron.png`, `bridge_covered_red.png`, `lookout_tower_glass.png`.
- Strictly outward-wound closed manifold shells (never calls global recalc_face_normals),
  smooth shading with selective sharp creases (`EDGE_SPLIT` at 46 deg), linear
  `COLOR_0 >= 0.27`, zero `COLOR_1`, opaque matte PBR (`roughness = 0.96`, `metallic = 0.0`,
  `specularFactor = 0.0`, `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_gondola_pylon.py"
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
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_gondola_pylon"
FOOT_Z0 = -2.50

SHARED_TEXTURES = {
    "stone": "mat_alpine_stone.png",
    "iron": "mat_forged_iron.png",
    "red": "bridge_covered_red.png",
    "glass": "lookout_tower_glass.png",
}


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


def ao_col(v: float, cool: float = 0.0, warm: float = 0.0) -> tuple[float, float, float, float]:
    """Smooth sRGB AO vertex colour kept >= 0.66 sRGB (linear >= 0.39 >= 0.27)."""
    v = max(0.66, min(1.0, v))
    return (
        clamp01(v - cool * 0.032 + warm * 0.024),
        clamp01(v - cool * 0.010 + warm * 0.010),
        clamp01(v + cool * 0.030 - warm * 0.018),
        1.0,
    )


# ---------------------------------------------------------------------------
# Materials (read-only shared textures + matte graphic accent slots)
# ---------------------------------------------------------------------------

MAT_STONE = 0         # mat_alpine_stone.png (granite mountain footing pier & quoins)
MAT_IRON = 1          # mat_forged_iron.png (steel lattice tower, crossarm, gussets, hanger)
MAT_CABIN_RED = 2     # bridge_covered_red.png (matte-red retro gondola cabin)
MAT_GLASS = 3         # lookout_tower_glass.png (sky-reflecting cabin windows)
MAT_CABIN_YELLOW = 4  # matte retro alpine sun-yellow belt, safety rail, plaque & beacon (#E2B248)
MAT_STEEL_LIGHT = 5   # matte galvanized alpine steel for sheaves, deck, ladder & trim (#8D9BA8)

MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("AlpineStone", "stone", None),
    ("ForgedIron", "iron", None),
    ("GondolaRed", "red", None),
    ("CabinGlass", "glass", None),
    ("GondolaYellow", None, 0xE2B248),
    ("GalvanizedSteel", None, 0x8D9BA8),
]


def load_shared_textures() -> dict[str, str]:
    """Verify and return absolute paths to existing read-only shared PNGs."""
    paths: dict[str, str] = {}
    for key, fname in SHARED_TEXTURES.items():
        fpath = os.path.join(TEX_DIR, fname)
        assert os.path.isfile(fpath), f"Missing required shared texture: {fpath}"
        paths[key] = fpath
    return paths


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    for name, tex_key, tint_hex in MATERIAL_DEFS:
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
            src_socket = tex.outputs["Color"]
        else:
            rgb = nodes.new(type="ShaderNodeRGB")
            rgb.outputs[0].default_value = hex_lin_rgba(tint_hex or 0xCCCCCC)
            src_socket = rgb.outputs[0]

        mix_ao = nodes.new(type="ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0
        links.new(src_socket, mix_ao.inputs["A"])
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
# Watertight strictly outward-wound BMesh primitives
# ---------------------------------------------------------------------------


def _face_normal(pts: list[Vector]) -> Vector:
    n = Vector((0.0, 0.0, 0.0))
    count = len(pts)
    for i in range(count):
        a = pts[i]
        b = pts[(i + 1) % count]
        n.x += (a.y - b.y) * (a.z + b.z)
        n.y += (a.z - b.z) * (a.x + b.x)
        n.z += (a.x - b.x) * (a.y + b.y)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _auto_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_STONE:
        su, sv = 1.0 / 2.20, 1.0 / 1.80
    elif mat_idx == MAT_IRON:
        su, sv = 0.45, 0.45
    elif mat_idx == MAT_CABIN_RED:
        su, sv = 0.36, 0.45
    else:
        su, sv = 0.50, 0.50

    if az >= ax and az >= ay:
        return (p.x * su, p.y * sv)
    if ax >= ay:
        return (p.y * su, p.z * sv)
    return (p.x * su, p.z * sv)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: list[Vector],
    mat_idx: int,
    cols: list[tuple[float, float, float, float]] | tuple[float, float, float, float],
    expected_out: Vector | None = None,
    explicit_uvs: list[tuple[float, float]] | None = None,
) -> bmesh.types.BMFace:
    pts = [Vector(p) for p in pts]
    col_list = [cols] * len(pts) if isinstance(cols, tuple) else list(cols)
    uv_list = list(explicit_uvs) if explicit_uvs is not None else None
    n = _face_normal(pts)
    if expected_out is not None and n.dot(expected_out) < 0.0:
        pts = list(reversed(pts))
        col_list = list(reversed(col_list))
        if uv_list is not None:
            uv_list = list(reversed(uv_list))
        n = -n
    verts = [bm.verts.new(p) for p in pts]
    face = bm.faces.new(verts)
    face.normal_update()
    if expected_out is not None and face.normal.dot(expected_out) < 0.0:
        face.normal_flip()
        face.normal_update()
        n = face.normal.copy()
    assert expected_out is None or face.normal.dot(expected_out) > 0.0, (
        f"face normal {face.normal} does not match expected_out {expected_out}"
    )
    face.material_index = mat_idx
    face.smooth = True
    for i, (loop, p, c) in enumerate(zip(face.loops, pts, col_list)):
        loop[uv_layer].uv = uv_list[i] if uv_list is not None else _auto_uv(p, n, mat_idx)
        loop[col_layer] = c
    return face


def add_box(
    bm,
    uv,
    col,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    c_bot=None,
    c_top=None,
    glass_uv: bool = False,
) -> None:
    """Watertight 6-face outward-wound axis-aligned box."""
    assert x0 < x1 and y0 < y1 and z0 < z1, f"invalid box: ({x0},{x1}) ({y0},{y1}) ({z0},{z1})"
    if c_bot is None:
        c_bot = ao_col(0.86, 0.04)
    if c_top is None:
        c_top = ao_col(0.99, 0.0)
    p000 = Vector((x0, y0, z0))
    p100 = Vector((x1, y0, z0))
    p110 = Vector((x1, y1, z0))
    p010 = Vector((x0, y1, z0))
    p001 = Vector((x0, y0, z1))
    p101 = Vector((x1, y0, z1))
    p111 = Vector((x1, y1, z1))
    p011 = Vector((x0, y1, z1))
    guv = [(0.05, 0.05), (0.95, 0.05), (0.95, 0.95), (0.05, 0.95)] if glass_uv else None
    quads = [
        ([p000, p100, p101, p001], [c_bot, c_bot, c_top, c_top], Vector((0, -1, 0)), guv),
        ([p110, p010, p011, p111], [c_bot, c_bot, c_top, c_top], Vector((0, 1, 0)), guv),
        ([p010, p000, p001, p011], [c_bot, c_bot, c_top, c_top], Vector((-1, 0, 0)), guv),
        ([p100, p110, p111, p101], [c_bot, c_bot, c_top, c_top], Vector((1, 0, 0)), guv),
        ([p001, p101, p111, p011], [c_top] * 4, Vector((0, 0, 1)), None),
        ([p010, p110, p100, p000], [c_bot] * 4, Vector((0, 0, -1)), None),
    ]
    for pts, cols, exp, euv in quads:
        add_face(bm, uv, col, pts, mat_idx, cols, exp, explicit_uvs=euv)


def add_rect_ring_z(
    bm,
    uv,
    col,
    ox: float,
    oy: float,
    ix: float,
    iy: float,
    z0: float,
    z1: float,
    mat_idx: int,
    c_bot,
    c_top,
) -> None:
    """Watertight mitered rectangular perimeter ring (32 tris, zero corner overlaps)."""
    assert ox > ix > 0 and oy > iy > 0 and z1 > z0
    ob = [Vector((-ox, -oy, z0)), Vector((ox, -oy, z0)), Vector((ox, oy, z0)), Vector((-ox, oy, z0))]
    ot = [Vector((-ox, -oy, z1)), Vector((ox, -oy, z1)), Vector((ox, oy, z1)), Vector((-ox, oy, z1))]
    ib = [Vector((-ix, -iy, z0)), Vector((ix, -iy, z0)), Vector((ix, iy, z0)), Vector((-ix, iy, z0))]
    it = [Vector((-ix, -iy, z1)), Vector((ix, -iy, z1)), Vector((ix, iy, z1)), Vector((-ix, iy, z1))]
    out_n = [Vector((0, -1, 0)), Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((-1, 0, 0))]
    for s in range(4):
        s2 = (s + 1) % 4
        # Outer wall
        add_face(bm, uv, col, [ob[s], ob[s2], ot[s2], ot[s]], mat_idx, [c_bot, c_bot, c_top, c_top], out_n[s])
        # Inner wall (facing inward)
        add_face(bm, uv, col, [ib[s2], ib[s], it[s], it[s2]], mat_idx, [c_bot, c_bot, c_top, c_top], -out_n[s])
        # Top cap strip
        add_face(bm, uv, col, [ot[s], ot[s2], it[s2], it[s]], mat_idx, [c_top] * 4, Vector((0, 0, 1)))
        # Bottom cap strip
        add_face(bm, uv, col, [ib[s], ib[s2], ob[s2], ob[s]], mat_idx, [c_bot] * 4, Vector((0, 0, -1)))


def add_pyramid_stud(
    bm,
    uv,
    col,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    half_w: float,
    mat_idx: int,
    c_bot,
    c_top,
) -> None:
    """Watertight 5-face beveled bolt/rivet stud (6 tris, strictly outward-wound)."""
    b0 = Vector((cx - half_w, cy - half_w, z0))
    b1 = Vector((cx + half_w, cy - half_w, z0))
    b2 = Vector((cx + half_w, cy + half_w, z0))
    b3 = Vector((cx - half_w, cy + half_w, z0))
    apex = Vector((cx, cy, z1))
    add_face(bm, uv, col, [b0, b1, apex], mat_idx, [c_bot, c_bot, c_top], Vector((0, -1, 0.5)).normalized())
    add_face(bm, uv, col, [b1, b2, apex], mat_idx, [c_bot, c_bot, c_top], Vector((1, 0, 0.5)).normalized())
    add_face(bm, uv, col, [b2, b3, apex], mat_idx, [c_bot, c_bot, c_top], Vector((0, 1, 0.5)).normalized())
    add_face(bm, uv, col, [b3, b0, apex], mat_idx, [c_bot, c_bot, c_top], Vector((-1, 0, 0.5)).normalized())
    add_face(bm, uv, col, [b3, b2, b1, b0], mat_idx, [c_bot] * 4, Vector((0, 0, -1)))


def add_tri_gusset_xz(
    bm,
    uv,
    col,
    p0: Vector,
    p1: Vector,
    p2: Vector,
    y_center: float,
    half_y: float,
    mat_idx: int,
    c_bot,
    c_top,
) -> None:
    """Watertight 5-face triangular gusset plate prism extruded along Y (8 tris)."""
    # Ensure p0->p1->p2 is CCW in XZ when viewed from -Y (i.e. cross product points -Y)
    e1 = p1 - p0
    e2 = p2 - p0
    if e1.cross(e2).y > 0.0:
        p1, p2 = p2, p1
    f_pts = [Vector((p.x, y_center - half_y, p.z)) for p in (p0, p1, p2)]
    b_pts = [Vector((p.x, y_center + half_y, p.z)) for p in (p0, p1, p2)]
    z_min = min(p0.z, p1.z, p2.z)
    z_max = max(p0.z, p1.z, p2.z)
    span = max(z_max - z_min, 1e-4)

    def zcol(z: float):
        t = clamp01((z - z_min) / span)
        return tuple(c_bot[k] + (c_top[k] - c_bot[k]) * t for k in range(4))

    cols = [zcol(p.z) for p in (p0, p1, p2)]
    add_face(bm, uv, col, f_pts, mat_idx, cols, Vector((0, -1, 0)))
    add_face(bm, uv, col, list(reversed(b_pts)), mat_idx, list(reversed(cols)), Vector((0, 1, 0)))
    center = (p0 + p1 + p2) / 3.0
    for i in range(3):
        j = (i + 1) % 3
        edge = (p0, p1, p2)[j] - (p0, p1, p2)[i]
        # Outward edge normal in XZ plane
        en = Vector((edge.z, 0.0, -edge.x)).normalized()
        mid = ((p0, p1, p2)[i] + (p0, p1, p2)[j]) * 0.5
        if en.dot(mid - center) < 0.0:
            en = -en
        add_face(
            bm, uv, col,
            [f_pts[i], f_pts[j], b_pts[j], b_pts[i]],
            mat_idx, [cols[i], cols[j], cols[j], cols[i]], en,
        )


def _chamfer_rect_ring(
    cx: float, cy: float, hx: float, hy: float, ch: float, z: float
) -> list[Vector]:
    """8-vertex CCW chamfered rectangle ring centered at (cx, cy, z)."""
    ch = min(ch, hx * 0.45, hy * 0.45)
    return [
        Vector((cx - hx + ch, cy - hy, z)),
        Vector((cx + hx - ch, cy - hy, z)),
        Vector((cx + hx, cy - hy + ch, z)),
        Vector((cx + hx, cy + hy - ch, z)),
        Vector((cx + hx - ch, cy + hy, z)),
        Vector((cx - hx + ch, cy + hy, z)),
        Vector((cx - hx, cy + hy - ch, z)),
        Vector((cx - hx, cy - hy + ch, z)),
    ]


def add_chamfered_frustum(
    bm,
    uv,
    col,
    cx: float,
    cy: float,
    bhx: float,
    bhy: float,
    bch: float,
    z0: float,
    thx: float,
    thy: float,
    tch: float,
    z1: float,
    mat_idx: int,
    c_bot,
    c_top,
) -> None:
    """Watertight 8-sided chamfered rectangular frustum with outward-wound faces."""
    assert z1 > z0 and bhx > 0 and bhy > 0 and thx > 0 and thy > 0
    r0 = _chamfer_rect_ring(cx, cy, bhx, bhy, bch, z0)
    r1 = _chamfer_rect_ring(cx, cy, thx, thy, tch, z1)
    n_pts = len(r0)
    for i in range(n_pts):
        j = (i + 1) % n_pts
        mid_xy = ((r0[i] + r0[j] + r1[i] + r1[j]) * 0.25) - Vector((cx, cy, (z0 + z1) * 0.5))
        exp = Vector((mid_xy.x, mid_xy.y, 0.0)).normalized()
        add_face(
            bm, uv, col,
            [r0[i], r0[j], r1[j], r1[i]],
            mat_idx, [c_bot, c_bot, c_top, c_top], exp,
        )
    add_face(bm, uv, col, r1, mat_idx, [c_top] * n_pts, Vector((0, 0, 1)))
    add_face(bm, uv, col, list(reversed(r0)), mat_idx, [c_bot] * n_pts, Vector((0, 0, -1)))


def add_oriented_beam(
    bm,
    uv,
    col,
    a: Vector,
    b: Vector,
    half_w: float,
    half_h: float,
    mat_idx: int,
    c_bot,
    c_top,
    chamfer: float = 0.0,
    up_hint: Vector | None = None,
) -> None:
    """Watertight rectangular or 8-sided chamfered beam running from `a` to `b`."""
    axis = b - a
    if axis.length < 1e-6:
        return
    fwd = axis.normalized()
    if up_hint is not None and abs(fwd.dot(up_hint.normalized())) < 0.96:
        ref = up_hint.normalized()
    else:
        ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    right = fwd.cross(ref).normalized()
    up = right.cross(fwd).normalized()

    if chamfer > 1e-4:
        ch = min(chamfer, half_w * 0.42, half_h * 0.42)
        offsets = [
            (-half_w + ch, -half_h),
            (half_w - ch, -half_h),
            (half_w, -half_h + ch),
            (half_w, half_h - ch),
            (half_w - ch, half_h),
            (-half_w + ch, half_h),
            (-half_w, half_h - ch),
            (-half_w, -half_h + ch),
        ]
    else:
        offsets = [
            (-half_w, -half_h),
            (half_w, -half_h),
            (half_w, half_h),
            (-half_w, half_h),
        ]

    r0 = [a + right * ox + up * oy for ox, oy in offsets]
    r1 = [b + right * ox + up * oy for ox, oy in offsets]
    n_pts = len(offsets)
    for i in range(n_pts):
        j = (i + 1) % n_pts
        ox_m = 0.5 * (offsets[i][0] + offsets[j][0])
        oy_m = 0.5 * (offsets[i][1] + offsets[j][1])
        exp = (right * ox_m + up * oy_m).normalized()
        t_i = 0.5 + 0.5 * (offsets[i][1] / max(half_h, 1e-4))
        t_j = 0.5 + 0.5 * (offsets[j][1] / max(half_h, 1e-4))
        ci = tuple(c_bot[k] + (c_top[k] - c_bot[k]) * clamp01(t_i) for k in range(4))
        cj = tuple(c_bot[k] + (c_top[k] - c_bot[k]) * clamp01(t_j) for k in range(4))
        add_face(bm, uv, col, [r0[i], r0[j], r1[j], r1[i]], mat_idx, [ci, cj, cj, ci], exp)
    add_face(bm, uv, col, list(reversed(r0)), mat_idx, [c_bot] * n_pts, -fwd)
    add_face(bm, uv, col, r1, mat_idx, [c_top] * n_pts, fwd)


def add_poly_tube(
    bm,
    uv,
    col,
    pts: list[Vector],
    half_w: float,
    half_h: float,
    mat_idx: int,
    c_bot,
    c_top,
    up_hint: Vector = Vector((0.0, 0.0, 1.0)),
    diamond: bool = False,
) -> None:
    """Watertight continuous multi-segment 4-sided extruded tube with smooth mitered bends."""
    assert len(pts) >= 2
    offsets = (
        [(0.0, -half_h), (half_w, 0.0), (0.0, half_h), (-half_w, 0.0)]
        if diamond
        else [(-half_w, -half_h), (half_w, -half_h), (half_w, half_h), (-half_w, half_h)]
    )
    rings: list[list[Vector]] = []
    tangents: list[Vector] = []
    for idx, p in enumerate(pts):
        if idx == 0:
            fwd = (pts[1] - pts[0]).normalized()
        elif idx == len(pts) - 1:
            fwd = (pts[-1] - pts[-2]).normalized()
        else:
            t0 = (pts[idx] - pts[idx - 1]).normalized()
            t1 = (pts[idx + 1] - pts[idx]).normalized()
            fwd = (t0 + t1).normalized() if (t0 + t1).length > 1e-4 else t0
        tangents.append(fwd)
        ref = up_hint.normalized() if abs(fwd.dot(up_hint.normalized())) < 0.94 else Vector((1.0, 0.0, 0.0))
        right = fwd.cross(ref).normalized()
        up = right.cross(fwd).normalized()
        rings.append([p + right * ox + up * oy for ox, oy in offsets])

    for s in range(len(rings) - 1):
        r0, r1 = rings[s], rings[s + 1]
        c_mid = (pts[s] + pts[s + 1]) * 0.5
        for i in range(4):
            j = (i + 1) % 4
            f_mid = (r0[i] + r0[j] + r1[j] + r1[i]) * 0.25
            exp = (f_mid - c_mid).normalized()
            t_i = 0.5 + 0.5 * (offsets[i][1] / max(half_h, 1e-4))
            t_j = 0.5 + 0.5 * (offsets[j][1] / max(half_h, 1e-4))
            ci = tuple(c_bot[k] + (c_top[k] - c_bot[k]) * clamp01(t_i) for k in range(4))
            cj = tuple(c_bot[k] + (c_top[k] - c_bot[k]) * clamp01(t_j) for k in range(4))
            add_face(bm, uv, col, [r0[i], r0[j], r1[j], r1[i]], mat_idx, [ci, cj, cj, ci], exp)

    add_face(bm, uv, col, list(reversed(rings[0])), mat_idx, [c_bot] * 4, -tangents[0])
    add_face(bm, uv, col, rings[-1], mat_idx, [c_top] * 4, tangents[-1])


def add_cylinder_axis(
    bm,
    uv,
    col,
    a: Vector,
    b: Vector,
    r0: float,
    r1: float,
    segs: int,
    mat_idx: int,
    c0,
    c1,
) -> None:
    """Watertight tapered cylinder/drum along arbitrary axis a -> b."""
    axis = b - a
    length = axis.length
    assert length > 1e-6 and r0 > 0.0 and r1 > 0.0 and segs >= 3
    fwd = axis / length
    ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u_ax = fwd.cross(ref).normalized()
    v_ax = fwd.cross(u_ax).normalized()

    ring0 = [
        a + (u_ax * math.cos(i * math.tau / segs) + v_ax * math.sin(i * math.tau / segs)) * r0
        for i in range(segs)
    ]
    ring1 = [
        b + (u_ax * math.cos(i * math.tau / segs) + v_ax * math.sin(i * math.tau / segs)) * r1
        for i in range(segs)
    ]
    for i in range(segs):
        j = (i + 1) % segs
        ang = (i + 0.5) * math.tau / segs
        exp = u_ax * math.cos(ang) + v_ax * math.sin(ang)
        add_face(bm, uv, col, [ring0[i], ring0[j], ring1[j], ring1[i]], mat_idx, [c0, c0, c1, c1], exp)
    add_face(bm, uv, col, list(reversed(ring0)), mat_idx, [c0] * segs, -fwd)
    add_face(bm, uv, col, ring1, mat_idx, [c1] * segs, fwd)


def add_grooved_sheave_wheel_x(
    bm,
    uv,
    col,
    cx: float,
    cy: float,
    cz: float,
    r_flange: float,
    r_groove: float,
    half_x: float,
    segs: int,
    wheel_mat: int,
    hub_mat: int,
) -> None:
    """Watertight 12-sided flanged grooved cable sheave wheel (axis along X) + forged-iron hub cap."""
    # 4 revolved stations along X forming bold outer flanges + deep central haul-cable groove!
    stations = [
        (cx - half_x, r_flange, ao_col(0.88, 0.02)),
        (cx - half_x * 0.34, r_groove, ao_col(0.76, 0.05)),
        (cx + half_x * 0.34, r_groove, ao_col(0.76, 0.05)),
        (cx + half_x, r_flange, ao_col(0.98, 0.0, 0.01)),
    ]
    rings: list[list[Vector]] = []
    cols: list[tuple[float, float, float, float]] = []
    for sx, rad, scol in stations:
        rings.append([
            Vector((sx, cy + rad * math.cos(i * math.tau / segs), cz + rad * math.sin(i * math.tau / segs)))
            for i in range(segs)
        ])
        cols.append(scol)

    for s in range(len(rings) - 1):
        r0, r1 = rings[s], rings[s + 1]
        c0, c1 = cols[s], cols[s + 1]
        dx = stations[s + 1][0] - stations[s][0]
        dr = stations[s + 1][1] - stations[s][1]
        for i in range(segs):
            j = (i + 1) % segs
            ang = (i + 0.5) * math.tau / segs
            rad_dir = Vector((0.0, math.cos(ang), math.sin(ang)))
            # Outward normal to the revolved frustum band
            exp = (rad_dir * dx - Vector((1.0, 0.0, 0.0)) * dr).normalized()
            add_face(bm, uv, col, [r0[i], r0[j], r1[j], r1[i]], wheel_mat, [c0, c0, c1, c1], exp)

    # Outer flange flat side faces
    add_face(bm, uv, col, list(reversed(rings[0])), wheel_mat, [cols[0]] * segs, Vector((-1, 0, 0)))
    add_face(bm, uv, col, rings[-1], wheel_mat, [cols[-1]] * segs, Vector((1, 0, 0)))

    # Contrasting forged-iron axle hub cap boss piercing the wheel center
    add_box(
        bm, uv, col,
        cx - (half_x + 0.045), cx + (half_x + 0.045),
        cy - 0.075, cy + 0.075,
        cz - 0.075, cz + 0.075,
        hub_mat, ao_col(0.82, 0.04), ao_col(0.98),
    )


# ---------------------------------------------------------------------------
# Sub-assemblies: Curved Sheave-Wheel Rocker Battery, Plaque & Passing Cabin
# ---------------------------------------------------------------------------


def add_sheave_battery(
    bm,
    uv,
    col,
    cx: float,
    z_arm_bot: float,
) -> float:
    """High-detail alpine cable-car sheave-wheel rocker battery aligned along Blender Y.

    Features 12-sided flanged grooved sheave wheels with forged-iron hub caps, articulated
    twin rocker sub-bars, and a short chamfered haul-cable stub threading the wheel grooves!
    Returns the haul-cable Z height at Y = 0 for gripping the passing cabin.
    """
    c_iron_lo = ao_col(0.84, 0.04)
    c_iron_hi = ao_col(0.98, 0.01)
    c_rim_lo = ao_col(0.86, 0.03)
    c_rim_hi = ao_col(1.00, 0.0, 0.01)

    z_pivot = z_arm_bot - 0.34
    # Heavy vertical pivot yoke connecting crossarm underside to curved rocker bar
    add_box(
        bm, uv, col,
        cx - 0.16, cx + 0.16, -0.22, 0.22, z_pivot - 0.10, z_arm_bot + 0.06,
        MAT_IRON, c_iron_lo, c_iron_hi,
    )
    # Main pivot axle cap drum
    add_cylinder_axis(
        bm, uv, col,
        Vector((cx - 0.23, 0.0, z_pivot)), Vector((cx + 0.23, 0.0, z_pivot)),
        0.13, 0.13, 6, MAT_STEEL_LIGHT, c_rim_lo, c_rim_hi,
    )

    # Continuous 3-segment gently arched main rocker balance beam along Y (-1.68 .. +1.68 m)
    pts_y = [
        Vector((cx, -1.68, z_pivot - 0.34)),
        Vector((cx, -0.62, z_pivot - 0.04)),
        Vector((cx,  0.62, z_pivot - 0.04)),
        Vector((cx,  1.68, z_pivot - 0.34)),
    ]
    add_poly_tube(
        bm, uv, col, pts_y, 0.115, 0.125, MAT_IRON, c_iron_lo, c_iron_hi,
        up_hint=Vector((0.0, 0.0, 1.0)),
    )

    # Articulated twin lower rocker sub-bars linking the front pair and rear pair of sheaves!
    wheel_stations = [
        (-1.26, z_pivot - 0.44),
        (-0.44, z_pivot - 0.26),
        ( 0.44, z_pivot - 0.26),
        ( 1.26, z_pivot - 0.44),
    ]
    for (wy0, wz0), (wy1, wz1) in ((wheel_stations[0], wheel_stations[1]), (wheel_stations[2], wheel_stations[3])):
        # Offset slightly upward (+0.08 m) between wheel axles like real Doppelmayr rocker bogies
        add_oriented_beam(
            bm, uv, col,
            Vector((cx, wy0, wz0 + 0.06)),
            Vector((cx, wy1, wz1 + 0.06)),
            0.135, 0.072, MAT_IRON, c_iron_lo, c_iron_hi,
            up_hint=Vector((0.0, 0.0, 1.0)),
        )

    # 4 flanged grooved 12-sided galvanized sheave roller wheels + dark forged-iron hub caps
    r_flange = 0.27
    r_groove = 0.20
    for wy, wz in wheel_stations:
        add_grooved_sheave_wheel_x(
            bm, uv, col, cx, wy, wz,
            r_flange=r_flange, r_groove=r_groove, half_x=0.095, segs=12,
            wheel_mat=MAT_STEEL_LIGHT, hub_mat=MAT_IRON,
        )

    # Short chamfered haul-cable stub threading cleanly through the bottom groove of all 4 sheaves!
    z_cable_mid = (z_pivot - 0.26) - r_groove
    z_cable_end = (z_pivot - 0.44) - r_groove
    cable_pts = [
        Vector((cx, -2.25, z_cable_end - 0.24)),
        Vector((cx, -1.26, z_cable_end)),
        Vector((cx, -0.44, z_cable_mid)),
        Vector((cx,  0.44, z_cable_mid)),
        Vector((cx,  1.26, z_cable_end)),
        Vector((cx,  2.25, z_cable_end - 0.24)),
    ]
    # Keep haul cable cleanly 4-sided diamond profile (0.14 m thickness -> zero 800p aliasing!)
    # Use 3 clean stations (-2.25, -0.60, +0.60, +2.25) so cable smoothly kisses every groove
    cable_pts_clean = [
        Vector((cx, -2.20, z_cable_end - 0.22)),
        Vector((cx, -0.58, z_cable_mid)),
        Vector((cx,  0.58, z_cable_mid)),
        Vector((cx,  2.20, z_cable_end - 0.22)),
    ]
    add_poly_tube(
        bm, uv, col, cable_pts_clean, 0.072, 0.072, MAT_IRON,
        ao_col(0.86, 0.03), ao_col(1.00), up_hint=Vector((0.0, 0.0, 1.0)), diamond=True,
    )

    # Yellow cable-catcher guide horns at -Y and +Y ends of rocker battery
    for sy in (-1.0, 1.0):
        add_oriented_beam(
            bm, uv, col,
            Vector((cx, sy * 1.64, z_pivot - 0.34)),
            Vector((cx, sy * 1.98, z_pivot - 0.56)),
            0.09, 0.09, MAT_CABIN_YELLOW, ao_col(0.88), ao_col(1.00, 0.0, 0.02),
        )

    return z_cable_mid


def add_pylon_number_plaque(
    bm,
    uv,
    col,
    y_face: float,
    z_center: float,
    numeral: str = "4",
) -> None:
    """Bold matte sun-yellow & forged-iron alpine pylon number plaque ('4' or '2') on the -Y face."""
    pw, ph = 0.44, 0.50
    # Forged-iron mounting backing plate
    add_box(
        bm, uv, col,
        -pw - 0.07, pw + 0.07, y_face - 0.09, y_face + 0.05,
        z_center - ph - 0.07, z_center + ph + 0.07,
        MAT_IRON, ao_col(0.82, 0.04), ao_col(0.96),
    )
    # Proud matte sun-yellow enameled face plate
    add_box(
        bm, uv, col,
        -pw, pw, y_face - 0.14, y_face - 0.07,
        z_center - ph, z_center + ph,
        MAT_CABIN_YELLOW, ao_col(0.90), ao_col(1.00, 0.0, 0.02),
    )
    # Crisp raised forged-iron graphic numeral (readable from the saddle!)
    y_num0, y_num1 = y_face - 0.185, y_face - 0.13
    if numeral == "2":
        # Top bar, upper-right stem, middle bar, lower-left stem, bottom bar
        for bx0, bx1, bz0, bz1 in (
            (-0.24, 0.24, 0.23, 0.34),
            (0.12, 0.24, -0.05, 0.25),
            (-0.24, 0.24, -0.055, 0.055),
            (-0.24, -0.12, -0.25, 0.05),
            (-0.24, 0.24, -0.34, -0.23),
        ):
            add_box(
                bm, uv, col,
                bx0, bx1, y_num0, y_num1,
                z_center + bz0, z_center + bz1,
                MAT_IRON, ao_col(0.82, 0.04), ao_col(0.94),
            )
    else:
        # Right vertical stem of "4"
        add_box(
            bm, uv, col,
            0.06, 0.21, y_num0, y_num1,
            z_center - 0.34, z_center + 0.34,
            MAT_IRON, ao_col(0.82, 0.04), ao_col(0.94),
        )
        # Horizontal crossbar of "4"
        add_box(
            bm, uv, col,
            -0.25, 0.28, y_num0, y_num1,
            z_center - 0.11, z_center + 0.03,
            MAT_IRON, ao_col(0.82, 0.04), ao_col(0.94),
        )
        # Left upper vertical/angled leg of "4"
        add_box(
            bm, uv, col,
            -0.24, -0.10, y_num0, y_num1,
            z_center - 0.02, z_center + 0.34,
            MAT_IRON, ao_col(0.82, 0.04), ao_col(0.94),
        )


def add_gondola_cabin(
    bm,
    uv,
    col,
    cx: float,
    z_grip: float,
) -> None:
    """High-detail suspended retro matte-red & sun-yellow alpine gondola cabin (~2.1 x 1.6 x 2.1 m).

    Polished with exterior ski-quiver racks, recessed door seam & galvanized handle trim,
    roof vent louver cowl, and continuous curved swan-neck hanger with spring-loaded grip jaw!
    """
    z_bot = 12.20
    z_skirt = 12.46
    z_belt0 = 13.06
    z_belt1 = 13.26
    z_win1 = 14.04
    z_roof0 = 14.16
    z_roof1 = 14.32

    hx = 0.80  # 1.60 m wide along X
    hy = 1.05  # 2.10 m long along Y (cable direction)
    ch = 0.22  # generous retro chamfered corners

    c_red_lo = ao_col(0.80, 0.05)
    c_red_hi = ao_col(0.99, 0.0, 0.02)
    c_yel_lo = ao_col(0.88, 0.02)
    c_yel_hi = ao_col(1.00, 0.0, 0.02)
    c_iron_lo = ao_col(0.84, 0.04)
    c_iron_hi = ao_col(0.98, 0.01)
    c_stl_lo = ao_col(0.86, 0.03)
    c_stl_hi = ao_col(1.00)

    # 1) Gently tapered lower retro under-skirt (Z = 12.20 .. 12.48 m)
    add_chamfered_frustum(
        bm, uv, col, cx, 0.0,
        hx - 0.14, hy - 0.14, ch * 0.85, z_bot,
        hx - 0.01, hy - 0.01, ch, z_skirt + 0.02,
        MAT_CABIN_RED, ao_col(0.74, 0.06), c_red_lo,
    )

    # 2) Main matte-red lower cabin hull (Z = 12.46 .. 13.08 m)
    add_chamfered_frustum(
        bm, uv, col, cx, 0.0,
        hx, hy, ch, z_skirt,
        hx + 0.02, hy + 0.02, ch, z_belt0 + 0.02,
        MAT_CABIN_RED, c_red_lo, c_red_hi,
    )

    # 3) Iconic proud sun-yellow horizontal retro alpine belt band (Z = 13.06 .. 13.26 m)
    add_chamfered_frustum(
        bm, uv, col, cx, 0.0,
        hx + 0.045, hy + 0.045, ch, z_belt0,
        hx + 0.045, hy + 0.045, ch, z_belt1,
        MAT_CABIN_YELLOW, c_yel_lo, c_yel_hi,
    )

    # 4) Recessed panoramic 360-deg glazed window block (Z = 13.24 .. 14.06 m)
    add_box(
        bm, uv, col,
        cx - (hx - 0.13), cx + (hx - 0.13),
        -(hy - 0.13), (hy - 0.13),
        z_belt1 - 0.02, z_win1 + 0.02,
        MAT_GLASS, ao_col(0.90, 0.01), ao_col(1.00), glass_uv=True,
    )
    # 4 bold forged-iron corner window posts seated cleanly inside chamfered hull
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            px = cx + sx * (hx - 0.18)
            py = sy * (hy - 0.18)
            add_box(
                bm, uv, col,
                px - 0.08, px + 0.08, py - 0.08, py + 0.08,
                z_belt1 - 0.02, z_win1 + 0.03,
                MAT_IRON, c_iron_lo, c_iron_hi,
            )

    # Center vertical bi-parting door seam & galvanized handle bar trim on both +/-X sides!
    for sx in (-1.0, 1.0):
        px = cx + sx * (hx - 0.10)
        # Full-height vertical door seam post across window + lower hull
        add_box(
            bm, uv, col,
            px - 0.07, px + 0.07, -0.07, 0.07,
            z_skirt + 0.04, z_win1 + 0.02,
            MAT_IRON, c_iron_lo, c_iron_hi,
        )
        # Galvanized vertical grab handle & recessed door lock plate beside door seam
        hx_bar = cx + sx * (hx + 0.045)
        add_box(
            bm, uv, col,
            hx_bar - 0.055, hx_bar + 0.055, 0.09, 0.21,
            z_belt0 - 0.14, z_belt1 + 0.18,
            MAT_STEEL_LIGHT, c_stl_lo, c_stl_hi,
        )

    # Exterior alpine ski-quiver racks mounted on the outer +X flank & downhill -Y end!
    # Rack A: +X outer side (-Y side of door, Y = -0.72..-0.26)
    rx0, rx1 = cx + hx + 0.02, cx + hx + 0.21
    add_box(bm, uv, col, rx0 - 0.04, rx1, -0.72, -0.26, z_skirt + 0.04, z_skirt + 0.22, MAT_IRON, c_iron_lo, c_iron_hi)
    add_box(bm, uv, col, rx0 - 0.04, rx1, -0.70, -0.28, z_belt1 + 0.04, z_belt1 + 0.16, MAT_IRON, c_iron_lo, c_iron_hi)
    # Pair of crisp alpine skis standing in the +X quiver rack
    add_box(bm, uv, col, rx0 + 0.03, rx1 - 0.03, -0.58, -0.40, z_skirt + 0.18, z_win1 - 0.10, MAT_STEEL_LIGHT, c_stl_lo, c_stl_hi)

    # Rack B: -Y downhill cabin end (offset neatly to right side so panoramic front glass stays open!)
    ry0, ry1 = -hy - 0.20, -hy - 0.02
    add_box(bm, uv, col, cx + 0.06, cx + 0.48, ry0, ry1 + 0.04, z_skirt + 0.04, z_skirt + 0.22, MAT_IRON, c_iron_lo, c_iron_hi)
    add_box(bm, uv, col, cx + 0.08, cx + 0.46, ry0, ry1 + 0.04, z_belt1 + 0.04, z_belt1 + 0.16, MAT_IRON, c_iron_lo, c_iron_hi)
    add_box(bm, uv, col, cx + 0.19, cx + 0.35, ry0 + 0.03, ry1 - 0.02, z_skirt + 0.18, z_win1 - 0.12, MAT_STEEL_LIGHT, c_stl_lo, c_stl_hi)

    # 5) Upper matte-red roof frieze & gently domed retro roof cap (Z = 14.04 .. 14.32 m)
    add_chamfered_frustum(
        bm, uv, col, cx, 0.0,
        hx + 0.03, hy + 0.03, ch, z_win1,
        hx - 0.02, hy - 0.02, ch, z_roof0 + 0.015,
        MAT_CABIN_RED, c_red_lo, c_red_hi,
    )
    add_chamfered_frustum(
        bm, uv, col, cx, 0.0,
        hx - 0.035, hy - 0.035, ch, z_roof0,
        hx - 0.24, hy - 0.28, ch * 0.80, z_roof1,
        MAT_CABIN_RED, c_red_hi, ao_col(1.00, 0.0, 0.02),
    )

    # Roof ventilation louver cowl & louvered hood on the front/rear roof crown
    add_box(
        bm, uv, col,
        cx - 0.28, cx + 0.28, -0.62, -0.28,
        z_roof1 - 0.04, z_roof1 + 0.14,
        MAT_IRON, c_iron_lo, c_iron_hi,
    )
    add_box(
        bm, uv, col,
        cx - 0.32, cx + 0.32, -0.66, -0.24,
        z_roof1 + 0.12, z_roof1 + 0.22,
        MAT_STEEL_LIGHT, c_stl_lo, c_stl_hi,
    )

    # 6) Roof suspension yoke, continuous curved swan-neck hanger & spring-loaded grip jaw!
    add_box(
        bm, uv, col,
        cx - 0.24, cx + 0.24, -0.22, 0.26, z_roof1 - 0.04, z_roof1 + 0.17,
        MAT_STEEL_LIGHT, c_stl_lo, c_stl_hi,
    )
    # Continuous smooth 4-segment curved swan-neck forged-iron hanger tube
    hanger_pts = [
        Vector((cx, 0.02, z_roof1 + 0.13)),
        Vector((cx + 0.28, 0.02, z_roof1 + 0.40)),
        Vector((cx + 0.36, 0.02, z_roof1 + 0.72)),
        Vector((cx + 0.26, 0.02, z_grip - 0.18)),
        Vector((cx, 0.02, z_grip)),
    ]
    add_poly_tube(
        bm, uv, col, hanger_pts, 0.092, 0.092, MAT_IRON, c_iron_lo, c_iron_hi,
        up_hint=Vector((0.0, 1.0, 0.0)),
    )
    # Refined grip jaw assembly: spring-loaded horizontal cylinder housing + upper clamp cheeks
    add_box(
        bm, uv, col,
        cx - 0.18, cx + 0.18, -0.28, 0.28, z_grip - 0.12, z_grip + 0.12,
        MAT_STEEL_LIGHT, c_stl_lo, c_stl_hi,
    )
    # Side spring-loaded detachable grip actuator drum (+X side of clamp)
    add_box(
        bm, uv, col,
        cx + 0.14, cx + 0.36, -0.14, 0.18, z_grip - 0.16, z_grip + 0.06,
        MAT_CABIN_YELLOW, c_yel_lo, c_yel_hi,
    )


# ---------------------------------------------------------------------------
# Main model builder: pp_gondola_pylon (Pass 2 High-Detail Polish)
# ---------------------------------------------------------------------------


def build_gondola_pylon(
    mats: list[bpy.types.Material],
    *,
    asset_id: str = ASSET_ID,
    with_cabin: bool = True,
    plaque_numeral: str = "4",
) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Key elevation planes
    z_pier_top = 2.20
    z_catwalk = 15.18
    z_tower_top = 16.80
    z_arm_bot = 16.30
    z_arm_top = 16.82
    z_mast_top = 18.50

    # Tapered 4-leg centerline half-width: 1.60 m (3.20 m square) at Z = 2.20 m
    # tapering cleanly to 0.65 m (1.30 m square) at Z = 16.80 m.
    half_bot = 1.60
    half_top = 0.65

    def leg_half_at(z: float) -> float:
        t = (z - z_pier_top) / (z_tower_top - z_pier_top)
        return half_bot + (half_top - half_bot) * t

    corners = [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)]
    faces_4 = [
        (0, 1, Vector((0.0, -1.0, 0.0))),  # Front (-Y, downhill along cable)
        (1, 2, Vector((1.0, 0.0, 0.0))),   # Right (+X, cabin side)
        (2, 3, Vector((0.0, 1.0, 0.0))),   # Back (+Y, uphill along cable)
        (3, 0, Vector((-1.0, 0.0, 0.0))),  # Left (-X)
    ]

    c_iron_lo = ao_col(0.82, 0.04)
    c_iron_hi = ao_col(0.99, 0.01)
    c_stl_lo = ao_col(0.84, 0.03)
    c_stl_hi = ao_col(0.99)

    # -----------------------------------------------------------------------
    # 1) Buried Battered Chamfered Granite Base Pier + Quoins & Anchor Bolts
    # -----------------------------------------------------------------------
    # Heavy battered mountain stone footing block: 4.40 x 4.40 m at Z = -2.50 m
    # tapering to 3.76 x 3.76 m at Z = +1.96 m (closed bottom cap!).
    add_chamfered_frustum(
        bm, uv, col, 0.0, 0.0,
        2.20, 2.20, 0.34, FOOT_Z0,
        1.88, 1.88, 0.28, z_pier_top - 0.22,
        MAT_STONE, ao_col(0.68, 0.07), ao_col(0.94, 0.02),
    )
    # Chamfered overhanging stone plinth cap slab (Z = 1.96 .. 2.22 m)
    add_chamfered_frustum(
        bm, uv, col, 0.0, 0.0,
        1.99, 1.99, 0.29, z_pier_top - 0.24,
        1.82, 1.82, 0.24, z_pier_top + 0.02,
        MAT_STONE, ao_col(0.86, 0.03), ao_col(1.00, 0.0, 0.01),
    )
    # 4 proud battered granite corner quoin buttresses plunging all the way to Z = -2.50 m
    # so zero ends ever poke out on steep 35-deg alpine slopes!
    for sx, sy in corners:
        qx_b, qy_b = sx * 2.09, sy * 2.09
        qx_t, qy_t = sx * 1.78, sy * 1.78
        add_oriented_beam(
            bm, uv, col,
            Vector((qx_b, qy_b, FOOT_Z0 + 0.02)),
            Vector((qx_t, qy_t, z_pier_top - 0.22)),
            0.22, 0.22, MAT_STONE, ao_col(0.70, 0.06), ao_col(0.98, 0.0, 0.01),
        )

    # 4 heavy galvanized steel anchor plates + twin forged-iron anchor bolt studs per leg
    for sx, sy in corners:
        ax = sx * half_bot
        ay = sy * half_bot
        add_box(
            bm, uv, col,
            ax - 0.30, ax + 0.30, ay - 0.30, ay + 0.30,
            z_pier_top - 0.02, z_pier_top + 0.22,
            MAT_STEEL_LIGHT, ao_col(0.80, 0.04), ao_col(0.96),
        )
        # 2 proud forged-iron anchor bolt studs on the two exposed outer corners of each plate
        for bx, by in ((ax + sx * 0.19, ay - sy * 0.16), (ax - sx * 0.16, ay + sy * 0.19)):
            add_pyramid_stud(
                bm, uv, col, bx, by,
                z_pier_top + 0.21, z_pier_top + 0.33, 0.075,
                MAT_IRON, c_iron_lo, c_iron_hi,
            )

    # -----------------------------------------------------------------------
    # 2) Tapered Forged-Iron Lattice Tower (5 Clear Bays cleanly below catwalk!)
    # -----------------------------------------------------------------------
    # Four bold chamfered corner steel legs (~0.28 m thick: half_w = 0.14 m!)
    for sx, sy in corners:
        p0 = Vector((sx * half_bot, sy * half_bot, z_pier_top + 0.08))
        p1 = Vector((sx * half_top, sy * half_top, z_tower_top))
        add_oriented_beam(
            bm, uv, col, p0, p1,
            0.14, 0.14, MAT_IRON, c_iron_lo, c_iron_hi,
            chamfer=0.045,
        )

    # 5 clear lattice bays cleanly BELOW the Z = 15.18 m catwalk deck!
    bay_zs = [2.42, 5.15, 7.80, 10.35, 12.80, 15.08]

    # Clean mitered rectangular perimeter girt rings at upper 5 bay levels (32 tris each!)
    for zi, zb in enumerate(bay_zs[1:]):
        hb = leg_half_at(zb)
        c_g0 = ao_col(0.82 + 0.025 * zi, 0.04)
        c_g1 = ao_col(0.92 + 0.015 * zi, 0.01)
        add_rect_ring_z(
            bm, uv, col,
            hb + 0.08, hb + 0.08, hb - 0.08, hb - 0.08,
            zb - 0.085, zb + 0.085,
            MAT_IRON, c_g0, c_g1,
        )

    # Bold diagonal X-struts (~0.16 m thick -> half = 0.08 m) on all 4 faces across all 5 bays
    # + bolted forged-iron X-center gusset plates on lower & upper hero bays!
    for bi in range(5):
        za, zb = bay_zs[bi], bay_zs[bi + 1]
        ha, hb = leg_half_at(za), leg_half_at(zb)
        c_x0 = ao_col(0.80 + 0.028 * bi, 0.04)
        c_x1 = ao_col(0.92 + 0.015 * bi, 0.01)
        for fi, (c0, c1, fn) in enumerate(faces_4):
            sx0, sy0 = corners[c0]
            sx1, sy1 = corners[c1]
            p_bl = Vector((sx0 * ha, sy0 * ha, za))
            p_br = Vector((sx1 * ha, sy1 * ha, za))
            p_tr = Vector((sx1 * hb, sy1 * hb, zb))
            p_tl = Vector((sx0 * hb, sy0 * hb, zb))
            add_oriented_beam(
                bm, uv, col, p_bl + fn * 0.028, p_tr + fn * 0.028,
                0.08, 0.08, MAT_IRON, c_x0, c_x1,
            )
            add_oriented_beam(
                bm, uv, col, p_br - fn * 0.028, p_tl - fn * 0.028,
                0.08, 0.08, MAT_IRON, c_x0, c_x1,
            )
            # Bolted steel center gusset collars on the 4 prominent lower bays (Bay 0 all 4 faces)
            if bi == 0:
                mid = (p_bl + p_br + p_tr + p_tl) * 0.25
                add_box(
                    bm, uv, col,
                    mid.x - 0.17, mid.x + 0.17,
                    mid.y - 0.17, mid.y + 0.17,
                    mid.z - 0.17, mid.z + 0.17,
                    MAT_STEEL_LIGHT, c_stl_lo, c_stl_hi,
                )

    # Bold sun-yellow & forged-iron Pylon Number Plaque mounted on Front (-Y) face (Bay 1)!
    z_plaque = 6.48
    add_pylon_number_plaque(
        bm, uv, col, y_face=-(leg_half_at(z_plaque) + 0.12), z_center=z_plaque, numeral=plaque_numeral
    )

    # Vertical Maintenance Service Ladder on Front (-Y) face (Z = 2.20 .. 15.25 m)
    # Offset slightly to X = -0.58 m so it sits neatly beside the centered pylon number plaque ("4")!
    lad_cx = -0.58
    lad_hw = 0.26
    for lx in (lad_cx - lad_hw, lad_cx + lad_hw):
        y_bot = -(leg_half_at(2.22) + 0.22)
        y_top = -(leg_half_at(z_catwalk) + 0.22)
        add_oriented_beam(
            bm, uv, col,
            Vector((lx, y_bot, 2.20)),
            Vector((lx, y_top, z_catwalk + 0.12)),
            0.072, 0.072, MAT_STEEL_LIGHT, c_stl_lo, c_stl_hi,
        )
    n_rungs = 9
    for ri in range(n_rungs):
        rz = 2.95 + ri * ((z_catwalk - 3.35) / (n_rungs - 1))
        ry = -(leg_half_at(rz) + 0.22)
        add_box(
            bm, uv, col,
            lad_cx - lad_hw - 0.02, lad_cx + lad_hw + 0.02,
            ry - 0.07, ry + 0.07,
            rz - 0.07, rz + 0.07,
            MAT_STEEL_LIGHT, c_stl_lo, c_stl_hi,
        )
    # Top ladder safety cage hoop arching cleanly behind the upper ladder arrival (Z = 14.35 m)
    y_hoop_att = -(leg_half_at(14.35) + 0.22)
    hoop_pts = [
        Vector((lad_cx - lad_hw - 0.06, y_hoop_att, 14.35)),
        Vector((lad_cx - lad_hw - 0.16, y_hoop_att - 0.56, 14.35)),
        Vector((lad_cx + lad_hw + 0.16, y_hoop_att - 0.56, 14.35)),
        Vector((lad_cx + lad_hw + 0.06, y_hoop_att, 14.35)),
    ]
    add_poly_tube(
        bm, uv, col, hoop_pts, 0.070, 0.070, MAT_IRON, c_iron_lo, c_iron_hi,
        up_hint=Vector((0.0, 0.0, 1.0)),
    )

    # -----------------------------------------------------------------------
    # 3) Upper Maintenance Catwalk (Z = 15.18 m): Deck, Toe-Kick, Mid & Top Rails
    # -----------------------------------------------------------------------
    cw_x, cw_y = 1.64, 1.58
    # Solid steel grated maintenance deck slab
    add_box(
        bm, uv, col,
        -cw_x, cw_x, -cw_y, cw_y, z_catwalk - 0.14, z_catwalk + 0.04,
        MAT_STEEL_LIGHT, ao_col(0.82, 0.04), ao_col(0.98),
    )
    # 4 diagonal under-platform support knee brackets back to tower legs
    h_br = leg_half_at(13.95)
    for sx, sy in corners:
        add_oriented_beam(
            bm, uv, col,
            Vector((sx * h_br, sy * h_br, 13.95)),
            Vector((sx * (cw_x - 0.14), sy * (cw_y - 0.14), z_catwalk - 0.10)),
            0.075, 0.085, MAT_IRON, c_iron_lo, c_iron_hi,
        )
    # 4 corner safety railing stanchion posts (0.14 m thick)
    z_rail_top = z_catwalk + 0.90
    z_rail_mid = z_catwalk + 0.48
    for sx, sy in corners:
        px = sx * (cw_x - 0.08)
        py = sy * (cw_y - 0.08)
        add_box(
            bm, uv, col,
            px - 0.07, px + 0.07, py - 0.07, py + 0.07,
            z_catwalk, z_rail_top + 0.07,
            MAT_IRON, c_iron_lo, c_iron_hi,
        )
    # Clean mitered continuous safety toe-kick board (slightly inset/sunk to avoid coplanar edge sharing)
    add_rect_ring_z(
        bm, uv, col,
        cw_x - 0.015, cw_y - 0.015, cw_x - 0.155, cw_y - 0.155,
        z_catwalk + 0.02, z_catwalk + 0.19,
        MAT_IRON, c_iron_lo, c_iron_hi,
    )
    # Clean mitered continuous intermediate safety mid-rail (Z = 15.66 m)
    add_rect_ring_z(
        bm, uv, col,
        cw_x - 0.01, cw_y - 0.01, cw_x - 0.15, cw_y - 0.15,
        z_rail_mid - 0.07, z_rail_mid + 0.07,
        MAT_STEEL_LIGHT, c_stl_lo, c_stl_hi,
    )
    # Clean mitered continuous matte sun-yellow top safety rail (Z = 16.08 m)
    add_rect_ring_z(
        bm, uv, col,
        cw_x, cw_y, cw_x - 0.14, cw_y - 0.14,
        z_rail_top - 0.07, z_rail_top + 0.07,
        MAT_CABIN_YELLOW, ao_col(0.88), ao_col(1.00, 0.0, 0.02),
    )

    # -----------------------------------------------------------------------
    # 4) Wide Cantilevered T-Crossarm, Bolted Triangular Gussets & Mast
    # -----------------------------------------------------------------------
    arm_half_x = 3.80
    # Heavy box-girder steel cross-beam
    add_box(
        bm, uv, col,
        -arm_half_x, arm_half_x, -0.34, 0.34, z_arm_bot, z_arm_top,
        MAT_IRON, c_iron_lo, c_iron_hi,
    )
    # Crisp galvanized top flange cap along the crossarm
    add_box(
        bm, uv, col,
        -arm_half_x - 0.04, arm_half_x + 0.04, -0.38, 0.38, z_arm_top - 0.02, z_arm_top + 0.12,
        MAT_STEEL_LIGHT, ao_col(0.88, 0.02), ao_col(1.00),
    )
    # Dramatic diagonal cantilever knee-braces + vertical stiffener struts
    h_arm_br = leg_half_at(14.05)
    for sx in (-1.0, 1.0):
        for sy in (-0.22, 0.22):
            add_oriented_beam(
                bm, uv, col,
                Vector((sx * h_arm_br, sy, 14.05)),
                Vector((sx * 3.35, sy, z_arm_bot + 0.06)),
                0.10, 0.11, MAT_IRON, c_iron_lo, c_iron_hi,
            )
        # Mid-span vertical strut stiffening the cantilever triangle
        add_box(
            bm, uv, col,
            sx * 2.20 - 0.08, sx * 2.20 + 0.08, -0.26, 0.26,
            15.10, z_arm_bot + 0.04,
            MAT_IRON, c_iron_lo, c_iron_hi,
        )
        # Bolted triangular forged-iron gusset plates at tower-neck-to-crossarm & outer-knee joints!
        for sy_g in (-0.30, 0.30):
            # Inner crossarm-to-leg triangular gusset plate
            add_tri_gusset_xz(
                bm, uv, col,
                Vector((sx * 0.68, 0.0, z_arm_bot + 0.04)),
                Vector((sx * 1.48, 0.0, z_arm_bot + 0.04)),
                Vector((sx * 0.78, 0.0, z_arm_bot - 0.72)),
                y_center=sy_g, half_y=0.072,
                mat_idx=MAT_STEEL_LIGHT, c_bot=c_stl_lo, c_top=c_stl_hi,
            )
            # Outer knee-brace-to-crossarm triangular gusset plate
            add_tri_gusset_xz(
                bm, uv, col,
                Vector((sx * 2.72, 0.0, z_arm_bot + 0.04)),
                Vector((sx * 3.50, 0.0, z_arm_bot + 0.04)),
                Vector((sx * 2.72, 0.0, z_arm_bot - 0.56)),
                y_center=sy_g, half_y=0.072,
                mat_idx=MAT_STEEL_LIGHT, c_bot=c_stl_lo, c_top=c_stl_hi,
            )

    # Top Maintenance / Hoist & Anemometer Mast rising cleanly to Z = 18.50 m!
    add_cylinder_axis(
        bm, uv, col,
        Vector((0.0, 0.0, z_arm_top + 0.08)), Vector((0.0, 0.0, z_mast_top - 0.18)),
        0.14, 0.09, 8, MAT_IRON, c_iron_lo, c_iron_hi,
    )
    add_cylinder_axis(
        bm, uv, col,
        Vector((0.0, 0.0, z_mast_top - 0.22)), Vector((0.0, 0.0, z_mast_top)),
        0.14, 0.11, 8, MAT_CABIN_YELLOW, ao_col(0.90), ao_col(1.00, 0.0, 0.02),
    )
    add_box(
        bm, uv, col,
        -0.55, 0.55, -0.08, 0.08, z_mast_top - 0.62, z_mast_top - 0.46,
        MAT_STEEL_LIGHT, ao_col(0.88), ao_col(1.00),
    )

    # -----------------------------------------------------------------------
    # 5) Twin Curved Sheave-Wheel Rocker Batteries (-X and +X) + Passing Cabin
    # -----------------------------------------------------------------------
    add_sheave_battery(bm, uv, col, cx=-3.40, z_arm_bot=z_arm_bot)
    z_grip_pos = add_sheave_battery(bm, uv, col, cx=3.40, z_arm_bot=z_arm_bot)

    # Suspended Passing Retro Matte-Red & Sun-Yellow Gondola Cabin on +X arm (optional)!
    if with_cabin:
        add_gondola_cabin(bm, uv, col, cx=3.40, z_grip=z_grip_pos)

    # CRITICAL: Every face is wound strictly outward per closed shell via add_face.
    # NEVER call global bmesh.ops.recalc_face_normals(bm, faces=bm.faces)!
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
    mod.split_angle = math.radians(46.0)
    mod.use_edge_sharp = True
    return obj


# ---------------------------------------------------------------------------
# glTF export, image URI deduplication & strict per-shell verification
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

    # Rewrite and deduplicate images[] URIs to external ../textures/<name>, removing stray copies
    old_images = doc.get("images", [])
    dedup_images: list[dict] = []
    uri_to_new_idx: dict[str, int] = {}
    old_to_new_idx: dict[int, int] = {}

    for old_idx, img in enumerate(old_images):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old_uri).lower()
        chosen = None
        for fname in SHARED_TEXTURES.values():
            if fname[:-4].lower() in raw:
                chosen = fname
                break
        if chosen is None:
            for k, fname in SHARED_TEXTURES.items():
                if k in raw:
                    chosen = fname
                    break
        assert chosen is not None, f"Could not match exported image to shared texture: {img}"
        canon_uri = f"../textures/{chosen}"
        if canon_uri not in uri_to_new_idx:
            uri_to_new_idx[canon_uri] = len(dedup_images)
            dedup_images.append({"name": chosen, "uri": canon_uri})
        old_to_new_idx[old_idx] = uri_to_new_idx[canon_uri]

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
            if thex is not None:
                pbr["baseColorFactor"] = list(hex_lin_rgba(thex))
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

    allowed_uris = {f"../textures/{fn}" for fn in SHARED_TEXTURES.values()}
    uris = [img.get("uri", "") for img in doc.get("images", [])]
    assert len(uris) == len(set(uris)), f"duplicate image URIs in glTF: {uris}"
    for u in uris:
        assert u in allowed_uris, f"unexpected image URI: {u}"
        disk = os.path.normpath(os.path.join(MODELS_DIR, u))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"
        stray = os.path.join(MODELS_DIR, os.path.basename(u))
        assert not os.path.exists(stray), f"duplicate texture left in models/: {stray}"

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
    max_c0 = -math.inf
    all_tris = []
    normal_mismatches = 0

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"
            assert "COLOR_0" in attrs, "missing COLOR_0"
            assert "COLOR_1" not in attrs, "unexpected COLOR_1"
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
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"triangle normal/winding mismatches: {normal_mismatches}"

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
    open_shells = 0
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
        if all(c == 2 for c in undir.values()):
            closed_shells += 1
            if not all(direc[(b, a)] == direc[(a, b)] for (a, b) in direc):
                non_oriented_shells += 1
            if vol6 < -1e-9:
                inverted_shells += 1
        else:
            open_shells += 1

    assert non_oriented_shells == 0, f"non-oriented closed shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"closed inverted shells: {inverted_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"

    r_full = max(
        math.hypot(mn[0], mn[2]),
        math.hypot(mx[0], mx[2]),
        math.hypot(mn[0], mx[2]),
        math.hypot(mx[0], mn[2]),
    )
    r_base = 0.0
    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            for p in _read_accessor(doc, blob, prim["attributes"]["POSITION"]):
                if p[1] <= 3.0:
                    r_base = max(r_base, math.hypot(p[0], p[2]))

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "tris": total_tris,
        "closed_shells": closed_shells,
        "open_shells": open_shells,
        "inverted_shells": inverted_shells,
        "non_oriented_shells": non_oriented_shells,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(doc.get("materials", [])),
        "textures": sorted(uris),
        "footprint_radius_base_m": r_base,
        "footprint_radius_full_m": r_full,
    }


# ---------------------------------------------------------------------------
# Final 4-panel Cycles Preview (24 samples, 640x400 x 4 -> 1280x800)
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


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector, lens: float) -> None:
    cam.location = loc
    forward = (target - loc).normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()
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
    canvas[h - 2 : h + 2, :, :3] = 0.06
    canvas[:, w - 2 : w + 2, :3] = 0.06

    out_img = bpy.data.images.new("_final_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def render_final_preview(obj: bpy.types.Object, asset_id: str = ASSET_ID) -> str:
    """Final 4-panel Cycles preview (24 samples, 640x400/panel -> 1280x800).

    Panels:
      1 (Top-Left):     Full 3/4 Front-Left on flat alpine snowfield
      2 (Top-Right):    Full 3/4 Front-Right showcasing +X retro cabin & ski racks (or bare sheaves)
      3 (Bottom-Left):  Hero close-up of 12-sided grooved sheaves, cable stubs, catwalk & cabin
      4 (Bottom-Right): 35-deg snowy alpine slope grounding check verifying zero floating edges!
    """
    out_path = os.path.join(PREVIEW_DIR, f"{asset_id}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)

    obj.hide_render = False
    created = []

    # Flat alpine snowfield ground plane at Z = 0.0 for Panels 1-3
    bpy.ops.mesh.primitive_plane_add(size=120.0, location=(0.0, 0.0, 0.0))
    snow_ground = bpy.context.active_object
    snow_ground.data.materials.append(_make_simple_mat("AlpineSnow", hex_lin_rgba(0xDCE5EE), alpha=1.0))
    created.append(snow_ground)

    # True 35-degree tilted snowy alpine slope passing through (0, 0, 0) for Panel 4!
    # Tilted 35 deg down toward -Y (cable runs uphill along +Y, matching mountain lift lines!)
    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    slope_35 = bpy.context.active_object
    slope_35.rotation_euler = (math.radians(35.0), 0.0, 0.0)
    slope_35.data.materials.append(_make_simple_mat("AlpineSnowSlope35", hex_lin_rgba(0xD6E2EE), alpha=1.0))
    slope_35.hide_render = True
    created.append(slope_35)

    # Subtle rock outcrop stripe below the slope so the 35-deg pitch angle reads unmistakably
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -4.6, -3.22))
    slope_ref = bpy.context.active_object
    slope_ref.scale = (14.0, 0.14, 0.14)
    slope_ref.data.materials.append(_make_simple_mat("SlopeMarker", hex_lin_rgba(0x4E6882), alpha=1.0))
    slope_ref.hide_render = True
    created.append(slope_ref)

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("AlpinePreviewWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_lin_rgba(0x7DA6C2)
        bg.inputs[1].default_value = 0.92

    # Crisp alpine morning sun from front-left-above
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.75
    sun.data.color = (1.0, 0.96, 0.90)
    sun.rotation_euler = (math.radians(44), 0.0, math.radians(-30))

    # Cool alpine sky fill light from front-right
    bpy.ops.object.light_add(type="AREA", location=(18.0, -24.0, 14.0))
    fill = bpy.context.active_object
    fill.data.energy = 1400.0
    fill.data.size = 20.0
    fill.data.color = (0.80, 0.90, 1.0)
    fill.rotation_euler = (math.radians(66), 0.0, math.radians(32))

    # Back-rim fill so iron lattice & rear cabin stay legible on all angles
    bpy.ops.object.light_add(type="AREA", location=(-16.0, 22.0, 15.0))
    rim = bpy.context.active_object
    rim.data.energy = 900.0
    rim.data.size = 18.0
    rim.data.color = (0.84, 0.92, 1.0)
    rim.rotation_euler = (math.radians(-62), 0.0, math.radians(-148))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    scene.camera = cam

    pw, ph = 640, 400
    scene.render.resolution_x = pw
    scene.render.resolution_y = ph
    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{asset_id}_p2_{i}.png") for i in range(4)]

    # Panel 1 (Top-Left): Full 3/4 Front-Left on flat snow
    snow_ground.hide_render = False
    slope_35.hide_render = True
    slope_ref.hide_render = True
    _aim_camera(cam, Vector((-22.5, -29.5, 11.4)), Vector((0.5, 0.0, 9.4)), lens=35.0)
    scene.render.filepath = tmps[0]
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)

    # Panel 2 (Top-Right): Full 3/4 Front-Right on flat snow
    _aim_camera(cam, Vector((24.0, -28.5, 11.8)), Vector((0.5, 0.0, 9.4)), lens=35.0)
    scene.render.filepath = tmps[1]
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)

    # Panel 3 (Bottom-Left): Hero close-up of 12-sided grooved sheaves, cable stubs, catwalk & cabin
    _aim_camera(cam, Vector((9.2, -11.6, 15.1)), Vector((1.65, 0.0, 14.55)), lens=40.0)
    scene.render.filepath = tmps[2]
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)

    # Panel 4 (Bottom-Right): 35-deg snowy alpine slope grounding check (zero floating edges!)
    snow_ground.hide_render = True
    slope_35.hide_render = False
    slope_ref.hide_render = False
    _aim_camera(cam, Vector((-14.0, -13.5, 2.2)), Vector((0.0, 0.0, 1.8)), lens=34.0)
    scene.render.filepath = tmps[3]
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)

    _stitch_2x2(tmps, out_path)
    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    variants = [
        (ASSET_ID, True, "4"),
        ("pp_gondola_pylon_bare", False, "2"),
    ]
    for asset_id, with_cabin, numeral in variants:
        clear_scene()
        tex_paths = load_shared_textures()
        mats = make_materials(tex_paths)
        obj = build_gondola_pylon(
            mats, asset_id=asset_id, with_cabin=with_cabin, plaque_numeral=numeral
        )
        gltf_path = export_gltf(obj, asset_id)
        stats = verify_gltf(gltf_path)
        preview_path = render_final_preview(obj, asset_id=asset_id)

        mn = stats["aabb_min"]
        mx = stats["aabb_max"]
        sz = stats["size"]
        print(f"=== {asset_id} Pass 2 (High-Detail Polish) Summary ===")
        print(f"glTF:                   {gltf_path}")
        print(f"Preview:                {preview_path}")
        print(f"Textures ({len(stats['textures'])}):          {', '.join(stats['textures'])}")
        print(f"Cable axis:             Blender Y -> glTF Z (crossarm along X)")
        print(f"AABB min (glTF Y-up):   X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m")
        print(f"AABB max (glTF Y-up):   X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m")
        print(f"Size (glTF Y-up):       W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
        print(f"Buried depth:           glTF Y = {mn[1]:.3f} m (target -2.500 m)")
        print(f"Footprint radius:       base={stats['footprint_radius_base_m']:.3f} m, full_overhead={stats['footprint_radius_full_m']:.3f} m")
        print(f"Triangles:              {stats['tris']}")
        print(f"Closed shells:          {stats['closed_shells']} (open={stats['open_shells']}, inverted={stats['inverted_shells']}, non_oriented={stats['non_oriented_shells']})")
        print(f"Materials:              {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
        print(f"COLOR_0 linear range:   [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}] (floor >= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
