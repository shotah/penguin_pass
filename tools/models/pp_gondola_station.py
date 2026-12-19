# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (High-Detail Polish) for `pp_gondola_station` (Alpine Gondola Summit Terminal).

Authors the iconic Col du Pingouin Act 4 high-alpine cable-car summit station in
Blender 5.3 matching the Stylized Graphic Travel-Poster aesthetic
(`docs/art-direction.md`) and Blender-to-Godot contract (`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Cable-departure open launch bay faces Blender `+Y` -> glTF `-Z`.
- Footprint: ~13.0 m long (Y) x ~9.3 m wide (X), ~11.2 m tall above Z = 0.0.
- Buried foundation & sub-stairs: heavy battered granite mountain-pier foundation
  extending solidly to Z = -3.30 m (clearing a full 35-degree alpine cross-slope
  through the origin with zero floating corners), plus 9 descending solid granite
  sub-stairs below Z = 0.0 down to Z = -2.20 m with a stepped granite cheek wall
  under the unified rear boarding & service entrance landing
  (`origin_at_base: false`, `lift_m: 0.0`).
- Rear Station House (Y = -4.5..+1.5 m): battered granite machinery base
  (Z = 0..4.2 m) with alternating chamfered granite corner quoins, dressed stone
  stringcourse, shuttered service windows, louvered iron intake, and recessed
  rear timber machinery door with keystone lintel; warm timber upper boarding
  hall (Z = 4.2..7.8 m) with recessed `-X` boarding door, sunlit alpine timber
  signboard above the `-X` boarding terrace, shuttered panoramic windows,
  half-timber gable framing, timber knee braces under broad eaves, and sculpted
  alpine snow drift cushions.
- Cantilevered Gondola Launch Gantry (Y = +1.5..+7.3 m): forged-iron lattice
  truss with gusseted diagonal cantilever struts, retro Swiss header plaque,
  16-sided grooved iron bullwheel (~3.48 m dia) with 8 radial spokes & stepped
  gearbox/motor drum, visible haul cable, twin chamfered steel I-beam guide rails,
  and grooved exit-mouth cable guide roller sheaves.
- Hero Suspended Retro Swiss Gondola Cabin: chamfered retro alpine red cabin
  (~1.70 x 2.20 x 2.40 m) with beveled alpine-gold belt-stripe trim, beveled
  panoramic window mullions, twin aerodynamic roof vent cowls, curved swan-neck
  hanger arm with rail trolley rollers & cable grip jaw engaged on the +X I-beam
  rail, and 4 exterior ski-quiver pockets with alpine ski tips.
- Shared read-only textures ONLY from `godot/assets/penguin-pass/textures/`
  (zero new PNGs, zero duplicates in `models/`, deduplicated `images[]` and
  `textures[]`).
- Outward-wound closed manifold shells verified directly on exported glTF
  (0 inverted closed shells, 0 normal mismatches, never calls global
  `recalc_face_normals`), smooth shading by default with selective `EDGE_SPLIT`
  creases, linear `COLOR_0 >= 0.27`, zero `COLOR_1`, opaque matte PBR
  (`roughnessFactor: 0.96`, `metallicFactor: 0.0`, `specularFactor: 0.0`,
  `doubleSided: false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_gondola_station.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
from collections import defaultdict

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_gondola_station"
FOOT_Z0 = -3.30       # Deep battered granite footing clearing full 35-deg cross-slope
SUB_STAIR_Z0 = -2.20  # Descending sub-stairs depth below Z = 0.0

# Shared read-only texture filenames (NEVER created or modified by this script)
SHARED_TEXTURES: dict[str, str] = {
    "stone": "mat_alpine_stone.png",
    "wood": "mat_alpine_wood.png",
    "plaster": "mat_alpine_plaster.png",
    "roof": "mat_alpine_roof_slate.png",
    "iron": "mat_forged_iron.png",
    "red": "bridge_covered_red.png",
    "glass": "lookout_tower_glass.png",
}

# Material slot indices
MAT_STONE = 0
MAT_WOOD = 1
MAT_WOOD_DARK = 2
MAT_ROOF = 3
MAT_IRON = 4
MAT_CABIN_RED = 5
MAT_GLASS = 6
MAT_CABIN_CREAM = 7
MAT_CABIN_GOLD = 8
MAT_SNOW = 9

# (mat_name, tex_key_or_None, base_color_hex_or_None)
MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("AlpineStone", "stone", None),
    ("AlpineTimber", "wood", None),
    ("AlpineTimberDark", "wood", 0xC29C7E),
    ("AlpineRoofSlate", "roof", 0x9EA6AE),
    ("ForgedIron", "iron", 0xCCD6E0),
    ("CabinRed", "red", None),
    ("StationGlass", "glass", None),
    ("CabinTrimCream", "plaster", 0xF5EBD6),
    ("CabinTrimGold", None, 0xEEBA42),
    ("AlpineSnow", "plaster", 0xE6F2FF),
]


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


def ao_col(
    v: float, cool: float = 0.0, warm: float = 0.0
) -> tuple[float, float, float, float]:
    """Smooth sRGB vertex colour kept >= 0.65 sRGB (linear >= 0.38 >= 0.27)."""
    v = max(0.65, min(1.0, v))
    r = clamp01(v - cool * 0.035 + warm * 0.028)
    g = clamp01(v - cool * 0.012 + warm * 0.014)
    b = clamp01(v + cool * 0.032 - warm * 0.022)
    return (max(0.64, r), max(0.64, g), max(0.64, b), 1.0)


# ---------------------------------------------------------------------------
# Materials (read-only shared textures)
# ---------------------------------------------------------------------------


def verify_shared_textures() -> dict[str, str]:
    paths: dict[str, str] = {}
    for key, fname in SHARED_TEXTURES.items():
        p = os.path.join(TEX_DIR, fname)
        if not os.path.isfile(p):
            raise FileNotFoundError(f"Missing required shared texture: {p}")
        paths[key] = p
    return paths


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    loaded_images: dict[str, bpy.types.Image] = {}
    for key, p in tex_paths.items():
        img = bpy.data.images.load(p, check_existing=True)
        img.name = SHARED_TEXTURES[key]
        loaded_images[key] = img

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
            tex.image = loaded_images[tex_key]
            src_socket = tex.outputs["Color"]
            if tint_hex is not None:
                tint_node = nodes.new(type="ShaderNodeRGB")
                tint_node.outputs[0].default_value = hex_lin_rgba(tint_hex)
                m_tint = nodes.new(type="ShaderNodeMix")
                m_tint.data_type = "RGBA"
                m_tint.blend_type = "MULTIPLY"
                m_tint.inputs["Factor"].default_value = 1.0
                links.new(src_socket, m_tint.inputs["A"])
                links.new(tint_node.outputs[0], m_tint.inputs["B"])
                src_socket = m_tint.outputs["Result"]
        else:
            rgb = nodes.new(type="ShaderNodeRGB")
            rgb.outputs[0].default_value = hex_lin_rgba(tint_hex or 0xE6E0D0)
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
# Outward-wound manifold BMesh primitives (zero global recalc_face_normals!)
# ---------------------------------------------------------------------------


def _poly_normal(pts: list[Vector]) -> Vector:
    n = Vector((0.0, 0.0, 0.0))
    cnt = len(pts)
    for i in range(cnt):
        a = pts[i]
        b = pts[(i + 1) % cnt]
        n.x += (a.y - b.y) * (a.z + b.z)
        n.y += (a.z - b.z) * (a.x + b.x)
        n.z += (a.x - b.x) * (a.y + b.y)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _auto_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_STONE:
        su, sv = 1.0 / 2.15, 1.0 / 1.72
    elif mat_idx in (MAT_WOOD, MAT_WOOD_DARK):
        su, sv = 0.55, 0.55
    elif mat_idx == MAT_ROOF:
        su, sv = 0.42, 0.48
    elif mat_idx == MAT_IRON:
        su, sv = 0.65, 0.65
    elif mat_idx == MAT_CABIN_RED:
        su, sv = 0.85, 0.85
    elif mat_idx == MAT_SNOW:
        su, sv = 0.35, 0.35
    else:
        su, sv = 0.50, 0.50

    if az >= ax and az >= ay:
        return (p.x * su, p.y * sv)
    if ax >= ay:
        return (p.y * su, p.z * sv)
    return (p.x * su, p.z * sv)


def _new_face_from_verts(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: list[bmesh.types.BMVert],
    mat_idx: int,
    cols: list[tuple[float, float, float, float]],
    expected_out: Vector,
    explicit_uvs: list[tuple[float, float]] | None = None,
) -> bmesh.types.BMFace:
    pts = [v.co.copy() for v in verts]
    n = _poly_normal(pts)
    uv_list = list(explicit_uvs) if explicit_uvs is not None else None
    col_list = list(cols)
    if n.dot(expected_out) < 0.0:
        verts = list(reversed(verts))
        pts = list(reversed(pts))
        col_list = list(reversed(col_list))
        if uv_list is not None:
            uv_list = list(reversed(uv_list))
        n = -n
    face = bm.faces.new(verts)
    face.normal_update()
    if face.normal.dot(expected_out) < 0.0:
        face.normal_flip()
        face.normal_update()
        n = face.normal.copy()
    assert face.normal.dot(expected_out) > 0.0, (
        f"Face winding mismatch: normal={face.normal} expected={expected_out}"
    )
    face.material_index = mat_idx
    face.smooth = True
    for loop in face.loops:
        p = loop.vert.co
        idx = verts.index(loop.vert)
        loop[uv_layer].uv = (
            uv_list[idx] if uv_list is not None else _auto_uv(p, n, mat_idx)
        )
        loop[col_layer] = col_list[idx]
    return face


def build_closed_shell(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    coords: list[Vector],
    face_specs: list[tuple[list[int], int, list[tuple[float, float]] | None]],
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
) -> None:
    """Emit a guaranteed outward-wound closed manifold shell using signed volume check."""
    vol6 = 0.0
    for idxs, _m, _uvs in face_specs:
        p0 = coords[idxs[0]]
        for k in range(1, len(idxs) - 1):
            p1 = coords[idxs[k]]
            p2 = coords[idxs[k + 1]]
            vol6 += p0.dot(p1.cross(p2))
    flip = vol6 < 0.0

    z_lo = min(p.z for p in coords)
    z_hi = max(p.z for p in coords)
    dz = max(1e-5, z_hi - z_lo)

    bm_verts = [bm.verts.new(p) for p in coords]
    v_cols = []
    for p in coords:
        t = clamp01((p.z - z_lo) / dz)
        v_cols.append(
            (
                c_bot[0] + (c_top[0] - c_bot[0]) * t,
                c_bot[1] + (c_top[1] - c_bot[1]) * t,
                c_bot[2] + (c_top[2] - c_bot[2]) * t,
                1.0,
            )
        )

    for idxs, mat_idx, euv in face_specs:
        f_idxs = list(reversed(idxs)) if flip else list(idxs)
        f_uvs = list(reversed(euv)) if (flip and euv is not None) else euv
        fverts = [bm_verts[i] for i in f_idxs]
        face = bm.faces.new(fverts)
        face.normal_update()
        face.material_index = mat_idx
        face.smooth = True
        fn = face.normal.copy()
        for loop in face.loops:
            pos_in_f = fverts.index(loop.vert)
            vi = f_idxs[pos_in_f]
            loop[col_layer] = v_cols[vi]
            loop[uv_layer].uv = (
                f_uvs[pos_in_f]
                if f_uvs is not None
                else _auto_uv(loop.vert.co, fn, mat_idx)
            )


def add_closed_hex(
    bm: bmesh.types.BMesh,
    uv,
    col,
    bot_pts: list[Vector],
    top_pts: list[Vector],
    mat_idx: int,
    c_bot=None,
    c_top=None,
    glass_uv: bool = False,
    roof_slope_uv: bool = False,
) -> None:
    """Closed 6-face hexahedron from 4 bottom CCW points and 4 top CCW points."""
    if c_bot is None:
        c_bot = ao_col(0.82, cool=0.06)
    if c_top is None:
        c_top = ao_col(0.98, warm=0.02)

    vb = [bm.verts.new(Vector(p)) for p in bot_pts]
    vt = [bm.verts.new(Vector(p)) for p in top_pts]
    center = sum((v.co for v in vb + vt), Vector((0.0, 0.0, 0.0))) / 8.0

    specs = [
        ([vb[0], vb[3], vb[2], vb[1]], [c_bot] * 4),
        ([vt[0], vt[1], vt[2], vt[3]], [c_top] * 4),
        ([vb[0], vb[1], vt[1], vt[0]], [c_bot, c_bot, c_top, c_top]),
        ([vb[1], vb[2], vt[2], vt[1]], [c_bot, c_bot, c_top, c_top]),
        ([vb[2], vb[3], vt[3], vt[2]], [c_bot, c_bot, c_top, c_top]),
        ([vb[3], vb[0], vt[0], vt[3]], [c_bot, c_bot, c_top, c_top]),
    ]
    guv = [(0.04, 0.04), (0.96, 0.04), (0.96, 0.96), (0.04, 0.96)]
    for fi, (fverts, fcols) in enumerate(specs):
        fc = sum((v.co for v in fverts), Vector((0.0, 0.0, 0.0))) / 4.0
        exp = (fc - center).normalized()
        euv = None
        if glass_uv and fi >= 2:
            euv = guv
        elif roof_slope_uv and fi == 1:
            euv = []
            for v in fverts:
                slope_s = math.hypot(v.co.x, v.co.z - 11.0)
                euv.append((v.co.y * 0.44, slope_s * 0.46))
        _new_face_from_verts(bm, uv, col, fverts, mat_idx, fcols, exp, explicit_uvs=euv)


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
    assert x0 < x1 and y0 < y1 and z0 < z1, (
        f"Invalid box ({x0},{x1}) ({y0},{y1}) ({z0},{z1})"
    )
    bot = [
        Vector((x0, y0, z0)),
        Vector((x1, y0, z0)),
        Vector((x1, y1, z0)),
        Vector((x0, y1, z0)),
    ]
    top = [
        Vector((x0, y0, z1)),
        Vector((x1, y0, z1)),
        Vector((x1, y1, z1)),
        Vector((x0, y1, z1)),
    ]
    add_closed_hex(bm, uv, col, bot, top, mat_idx, c_bot, c_top, glass_uv=glass_uv)


def add_tapered_box(
    bm,
    uv,
    col,
    x0_b: float,
    x1_b: float,
    y0_b: float,
    y1_b: float,
    z0: float,
    x0_t: float,
    x1_t: float,
    y0_t: float,
    y1_t: float,
    z1: float,
    mat_idx: int,
    c_bot=None,
    c_top=None,
) -> None:
    bot = [
        Vector((x0_b, y0_b, z0)),
        Vector((x1_b, y0_b, z0)),
        Vector((x1_b, y1_b, z0)),
        Vector((x0_b, y1_b, z0)),
    ]
    top = [
        Vector((x0_t, y0_t, z1)),
        Vector((x1_t, y0_t, z1)),
        Vector((x1_t, y1_t, z1)),
        Vector((x0_t, y1_t, z1)),
    ]
    add_closed_hex(bm, uv, col, bot, top, mat_idx, c_bot, c_top)


def add_beam(
    bm,
    uv,
    col,
    p0: Vector,
    p1: Vector,
    w: float,
    h: float,
    mat_idx: int,
    c_bot=None,
    c_top=None,
    up_hint: Vector | None = None,
) -> None:
    """Closed oriented rectangular strut from p0 to p1 with cross-section w x h."""
    p0 = Vector(p0)
    p1 = Vector(p1)
    axis = p1 - p0
    if axis.length < 1e-5:
        return
    fwd = axis.normalized()
    up = Vector((0.0, 0.0, 1.0)) if up_hint is None else Vector(up_hint).normalized()
    if abs(fwd.dot(up)) > 0.96:
        up = Vector((1.0, 0.0, 0.0))
    side = fwd.cross(up).normalized()
    ortho_up = side.cross(fwd).normalized()
    hw, hh = w * 0.5, h * 0.5

    bot = [
        p0 - side * hw - ortho_up * hh,
        p0 + side * hw - ortho_up * hh,
        p0 + side * hw + ortho_up * hh,
        p0 - side * hw + ortho_up * hh,
    ]
    top = [
        p1 - side * hw - ortho_up * hh,
        p1 + side * hw - ortho_up * hh,
        p1 + side * hw + ortho_up * hh,
        p1 - side * hw + ortho_up * hh,
    ]
    add_closed_hex(bm, uv, col, bot, top, mat_idx, c_bot, c_top)


def add_tube_segment(
    bm,
    uv,
    col,
    p0: Vector,
    p1: Vector,
    r0: float,
    r1: float,
    segs: int,
    mat_idx: int,
    c_bot=None,
    c_top=None,
) -> None:
    """Closed oriented polygonal cylinder/frustum from p0 to p1."""
    if c_bot is None:
        c_bot = ao_col(0.76, cool=0.08)
    if c_top is None:
        c_top = ao_col(0.96, warm=0.02)
    p0 = Vector(p0)
    p1 = Vector(p1)
    axis = p1 - p0
    if axis.length < 1e-5:
        return
    fwd = axis.normalized()
    up = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.95 else Vector((1.0, 0.0, 0.0))
    u = fwd.cross(up).normalized()
    v = fwd.cross(u).normalized()

    coords: list[Vector] = []
    for i in range(segs):
        ang = (i / segs) * math.tau
        ca, sa = math.cos(ang), math.sin(ang)
        coords.append(p0 + (u * ca + v * sa) * r0)
    for i in range(segs):
        ang = (i / segs) * math.tau
        ca, sa = math.cos(ang), math.sin(ang)
        coords.append(p1 + (u * ca + v * sa) * r1)

    specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        (list(reversed(range(segs))), mat_idx, None),
        (list(range(segs, 2 * segs)), mat_idx, None),
    ]
    for i in range(segs):
        j = (i + 1) % segs
        specs.append(([i, j, segs + j, segs + i], mat_idx, None))
    build_closed_shell(bm, uv, col, coords, specs, c_bot, c_top)


def add_revolved_profile_z(
    bm,
    uv,
    col,
    cx: float,
    cy: float,
    profile_rz: list[tuple[float, float]],
    segs: int,
    mat_idx: int,
    c_bot=None,
    c_top=None,
) -> None:
    """Closed Z-axis revolved ring from a closed 2D (radius, z) profile loop."""
    if c_bot is None:
        c_bot = ao_col(0.74, cool=0.10)
    if c_top is None:
        c_top = ao_col(0.96, warm=0.02)
    m = len(profile_rz)
    coords: list[Vector] = []
    for s in range(segs):
        ang = (s / segs) * math.tau
        ca, sa = math.cos(ang), math.sin(ang)
        for r, z in profile_rz:
            coords.append(Vector((cx + r * ca, cy + r * sa, z)))
    specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = []
    for s in range(segs):
        s_next = (s + 1) % segs
        b0 = s * m
        b1 = s_next * m
        for i in range(m):
            j = (i + 1) % m
            specs.append(([b0 + i, b1 + i, b1 + j, b0 + j], mat_idx, None))
    build_closed_shell(bm, uv, col, coords, specs, c_bot, c_top)


def add_grooved_sheave_x(
    bm,
    uv,
    col,
    cx: float,
    cy: float,
    cz: float,
    half_w: float,
    r_flange: float,
    r_groove: float,
    segs: int,
    mat_idx: int,
    c_bot=None,
    c_top=None,
) -> None:
    """Compact 3-ring closed X-axis grooved cable guide sheave."""
    if c_bot is None:
        c_bot = ao_col(0.74, cool=0.10)
    if c_top is None:
        c_top = ao_col(0.96, warm=0.02)
    ring_xr = [
        (-half_w, r_flange),
        (0.0, r_groove),
        (half_w, r_flange),
    ]
    n_r = len(ring_xr)
    coords: list[Vector] = []
    for dx, rad in ring_xr:
        for i in range(segs):
            ang = (i / segs) * math.tau
            coords.append(
                Vector((cx + dx, cy + rad * math.cos(ang), cz + rad * math.sin(ang)))
            )
    specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        (list(reversed(range(segs))), mat_idx, None),
        (list(range((n_r - 1) * segs, n_r * segs)), mat_idx, None),
    ]
    for ri in range(n_r - 1):
        b0 = ri * segs
        b1 = (ri + 1) * segs
        for i in range(segs):
            j = (i + 1) % segs
            specs.append(([b0 + i, b0 + j, b1 + j, b1 + i], mat_idx, None))
    build_closed_shell(bm, uv, col, coords, specs, c_bot, c_top)


def add_lofted_ribbon(
    bm,
    uv,
    col,
    sections: list[list[Vector]],
    mat_idx: int,
    c_bot=None,
    c_top=None,
) -> None:
    """Closed smooth lofted manifold shell from ordered convex cross-section rings."""
    if c_bot is None:
        c_bot = ao_col(0.86, cool=0.14)
    if c_top is None:
        c_top = ao_col(1.00, warm=0.01)
    n_st = len(sections)
    m = len(sections[0])
    coords = [p for sec in sections for p in sec]
    last = (n_st - 1) * m
    specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        (list(reversed(range(m))), mat_idx, None),
        (list(range(last, last + m)), mat_idx, None),
    ]
    for s_i in range(n_st - 1):
        b0 = s_i * m
        b1 = (s_i + 1) * m
        for i in range(m):
            j = (i + 1) % m
            specs.append(([b0 + i, b0 + j, b1 + j, b1 + i], mat_idx, None))
    build_closed_shell(bm, uv, col, coords, specs, c_bot, c_top)


def add_gable_prism(
    bm,
    uv,
    col,
    x_half: float,
    y0: float,
    y1: float,
    z_base: float,
    z_peak: float,
    mat_idx: int,
    c_bot=None,
    c_top=None,
) -> None:
    """Closed triangular gable wall prism spanning X in [-x_half, +x_half], Y in [y0, y1]."""
    if c_bot is None:
        c_bot = ao_col(0.84, cool=0.05)
    if c_top is None:
        c_top = ao_col(0.96, warm=0.02)

    v_l0 = bm.verts.new(Vector((-x_half, y0, z_base)))
    v_r0 = bm.verts.new(Vector((x_half, y0, z_base)))
    v_p0 = bm.verts.new(Vector((0.0, y0, z_peak)))
    v_l1 = bm.verts.new(Vector((-x_half, y1, z_base)))
    v_r1 = bm.verts.new(Vector((x_half, y1, z_base)))
    v_p1 = bm.verts.new(Vector((0.0, y1, z_peak)))

    center = Vector((0.0, 0.5 * (y0 + y1), z_base + (z_peak - z_base) / 3.0))
    specs = [
        ([v_l0, v_r0, v_p0], [c_bot, c_bot, c_top], Vector((0.0, -1.0, 0.0))),
        ([v_r1, v_l1, v_p1], [c_bot, c_bot, c_top], Vector((0.0, 1.0, 0.0))),
        ([v_l0, v_l1, v_r1, v_r0], [c_bot] * 4, Vector((0.0, 0.0, -1.0))),
        ([v_l1, v_l0, v_p0, v_p1], [c_bot, c_bot, c_top, c_top], None),
        ([v_r0, v_r1, v_p1, v_p0], [c_bot, c_bot, c_top, c_top], None),
    ]
    for fverts, fcols, exp in specs:
        if exp is None:
            fc = sum((v.co for v in fverts), Vector((0.0, 0.0, 0.0))) / len(fverts)
            exp = (fc - center).normalized()
        _new_face_from_verts(bm, uv, col, fverts, mat_idx, fcols, exp)


def add_cylinder_z(
    bm,
    uv,
    col,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    r_bot: float,
    r_top: float,
    segs: int,
    mat_idx: int,
    c_bot=None,
    c_top=None,
) -> None:
    """Closed Z-axis cylinder/frustum with shared ring vertices."""
    if c_bot is None:
        c_bot = ao_col(0.80, cool=0.06)
    if c_top is None:
        c_top = ao_col(0.96, warm=0.02)

    vb = []
    vt = []
    for i in range(segs):
        ang = (i / segs) * math.tau
        ca, sa = math.cos(ang), math.sin(ang)
        vb.append(bm.verts.new(Vector((cx + r_bot * ca, cy + r_bot * sa, z0))))
        vt.append(bm.verts.new(Vector((cx + r_top * ca, cy + r_top * sa, z1))))

    _new_face_from_verts(
        bm, uv, col, list(reversed(vb)), mat_idx, [c_bot] * segs, Vector((0.0, 0.0, -1.0))
    )
    _new_face_from_verts(
        bm, uv, col, vt, mat_idx, [c_top] * segs, Vector((0.0, 0.0, 1.0))
    )
    for i in range(segs):
        j = (i + 1) % segs
        ang_mid = ((i + 0.5) / segs) * math.tau
        exp = Vector((math.cos(ang_mid), math.sin(ang_mid), 0.0))
        _new_face_from_verts(
            bm,
            uv,
            col,
            [vb[i], vb[j], vt[j], vt[i]],
            mat_idx,
            [c_bot, c_bot, c_top, c_top],
            exp,
        )


def add_chamfered_prism_z(
    bm,
    uv,
    col,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    hx_b: float,
    hy_b: float,
    ch_b: float,
    hx_t: float,
    hy_t: float,
    ch_t: float,
    mat_idx: int,
    c_bot=None,
    c_top=None,
    glass_uv: bool = False,
) -> None:
    """Closed 8-sided chamfered rectangular frustum along Z."""
    if c_bot is None:
        c_bot = ao_col(0.84, cool=0.04)
    if c_top is None:
        c_top = ao_col(0.99, warm=0.02)

    def _ring(hx: float, hy: float, ch: float, z: float) -> list[Vector]:
        pts2 = [
            (-hx + ch, -hy),
            (hx - ch, -hy),
            (hx, -hy + ch),
            (hx, hy - ch),
            (hx - ch, hy),
            (-hx + ch, hy),
            (-hx, hy - ch),
            (-hx, -hy + ch),
        ]
        return [Vector((cx + px, cy + py, z)) for px, py in pts2]

    vb = [bm.verts.new(p) for p in _ring(hx_b, hy_b, ch_b, z0)]
    vt = [bm.verts.new(p) for p in _ring(hx_t, hy_t, ch_t, z1)]
    n_pts = 8
    _new_face_from_verts(
        bm, uv, col, list(reversed(vb)), mat_idx, [c_bot] * n_pts, Vector((0.0, 0.0, -1.0))
    )
    _new_face_from_verts(
        bm, uv, col, vt, mat_idx, [c_top] * n_pts, Vector((0.0, 0.0, 1.0))
    )
    guv = [(0.04, 0.04), (0.96, 0.04), (0.96, 0.96), (0.04, 0.96)]
    for i in range(n_pts):
        j = (i + 1) % n_pts
        mid = (vb[i].co + vb[j].co + vt[j].co + vt[i].co) * 0.25
        exp = Vector((mid.x - cx, mid.y - cy, 0.0)).normalized()
        _new_face_from_verts(
            bm,
            uv,
            col,
            [vb[i], vb[j], vt[j], vt[i]],
            mat_idx,
            [c_bot, c_bot, c_top, c_top],
            exp,
            explicit_uvs=guv if glass_uv else None,
        )


def add_shuttered_stone_window(
    bm,
    uv,
    col,
    side_x: float,
    out_dir: float,
    yc: float,
    z0: float,
    z1: float,
    half_w: float,
) -> None:
    """Compact recessed dressed-granite service window with 2x2 mullions & alpine-red shutters."""
    c_s_mid = ao_col(0.86, cool=0.05)
    c_s_top = ao_col(0.99, warm=0.02)
    c_d_bot = ao_col(0.76, cool=0.06)
    c_d_top = ao_col(0.94, warm=0.02)
    c_g_bot = ao_col(0.86, cool=0.04)
    c_g_top = ao_col(1.00, warm=0.02)
    c_r_bot = ao_col(0.82, cool=0.04)
    c_r_top = ao_col(0.98, warm=0.02)

    def _xpair(d_in: float, d_out: float) -> tuple[float, float]:
        a = side_x + out_dir * d_in
        b = side_x + out_dir * d_out
        return (min(a, b), max(a, b))

    # Unified dressed granite surround block + proud sill & lintel
    fx0, fx1 = _xpair(-0.14, 0.09)
    add_box(bm, uv, col, fx0, fx1, yc - half_w - 0.14, yc + half_w + 0.14, z0 - 0.02, z1 + 0.02, MAT_STONE, c_s_mid, c_s_top)
    sx0, sx1 = _xpair(-0.12, 0.16)
    add_box(bm, uv, col, sx0, sx1, yc - half_w - 0.18, yc + half_w + 0.18, z0 - 0.15, z0 + 0.01, MAT_STONE, c_s_mid, c_s_top)
    lx0, lx1 = _xpair(-0.12, 0.14)
    add_box(bm, uv, col, lx0, lx1, yc - half_w - 0.18, yc + half_w + 0.18, z1 - 0.01, z1 + 0.16, MAT_STONE, c_s_mid, c_s_top)
    # Glazed pane + cross mullions
    gx0, gx1 = _xpair(0.03, 0.11)
    add_box(bm, uv, col, gx0, gx1, yc - half_w + 0.02, yc + half_w - 0.02, z0 + 0.02, z1 - 0.02, MAT_GLASS, c_g_bot, c_g_top, glass_uv=True)
    mx0, mx1 = _xpair(0.07, 0.13)
    add_box(bm, uv, col, mx0, mx1, yc - 0.04, yc + 0.04, z0 + 0.01, z1 - 0.01, MAT_WOOD_DARK, c_d_bot, c_d_top)
    zm = 0.5 * (z0 + z1)
    add_box(bm, uv, col, mx0, mx1, yc - half_w + 0.01, yc + half_w - 0.01, zm - 0.04, zm + 0.04, MAT_WOOD_DARK, c_d_bot, c_d_top)
    # Flanking open alpine-red shutters
    shx0, shx1 = _xpair(-0.02, 0.11)
    sh_w = half_w * 0.86
    for sy in (-1.0, 1.0):
        ys0 = yc + sy * (half_w + 0.15)
        ys1 = yc + sy * (half_w + 0.15 + sh_w)
        ya, yb = min(ys0, ys1), max(ys0, ys1)
        add_box(bm, uv, col, shx0, shx1, ya, yb, z0 + 0.02, z1 - 0.02, MAT_CABIN_RED, c_r_bot, c_r_top)


# ---------------------------------------------------------------------------
# Architectural builders for `pp_gondola_station`
# ---------------------------------------------------------------------------


def build_foundation_and_stone_base(bm, uv, col) -> None:
    """Battered granite mountain-pier foundation (Z = -3.30..0.0) & ashlar stone machinery hall."""
    c_deep = ao_col(0.68, cool=0.12)
    c_grd = ao_col(0.80, cool=0.08)
    c_mid = ao_col(0.89, cool=0.04)
    c_top = ao_col(0.98, warm=0.02)
    c_quoin_b = ao_col(0.88, cool=0.02)
    c_quoin_t = ao_col(1.00, warm=0.03)
    c_d_bot = ao_col(0.75, cool=0.06)
    c_d_top = ao_col(0.92, warm=0.02)
    c_i_bot = ao_col(0.74, cool=0.08)
    c_i_top = ao_col(0.94, warm=0.02)

    # 1. Deep continuous battered granite mountain pier (Z = -3.30..0.03 m)
    add_tapered_box(
        bm, uv, col,
        -4.12, 4.12, -5.02, 2.02, FOOT_Z0,
        -3.78, 3.78, -4.68, 1.68, 0.03,
        MAT_STONE, c_deep, c_grd,
    )

    # 2. Stepped granite water-table plinth belt (Z = -0.02..0.58 m)
    add_tapered_box(
        bm, uv, col,
        -3.84, 3.84, -4.74, 1.74, -0.02,
        -3.66, 3.66, -4.58, 1.60, 0.58,
        MAT_STONE, c_grd, c_mid,
    )

    # 3. Main battered granite lower machinery hall (Z = 0.55..4.09 m)
    add_tapered_box(
        bm, uv, col,
        -3.62, 3.62, -4.54, 1.56, 0.55,
        -3.36, 3.36, -4.38, 1.44, 4.09,
        MAT_STONE, c_mid, c_top,
    )

    # 4. Corner granite buttress pilasters (grounded to FOOT_Z0) + 3 bold alternating corner quoins!
    for sx in (-1.0, 1.0):
        for sy, y_c in ((-1.0, -4.46), (1.0, 1.48)):
            x_c = sx * 3.50
            add_tapered_box(
                bm, uv, col,
                x_c - 0.54, x_c + 0.54, y_c - 0.50, y_c + 0.50, FOOT_Z0,
                x_c - 0.36, x_c + 0.36, y_c - 0.36, y_c + 0.36, 4.12,
                MAT_STONE, c_deep, c_top,
            )
            # 3 bold alternating chamfered granite corner quoins up each corner
            for qi in range(3):
                qz0 = 0.80 + qi * 1.02
                qz1 = qz0 + 0.72
                t_b = (qz0 - 0.55) / (4.08 - 0.55)
                wx_out = sx * (3.92 - 0.14 * t_b)
                wy_out = y_c + sy * (0.43 - 0.08 * t_b)
                lx = 0.78 if qi % 2 == 0 else 0.52
                ly = 0.50 if qi % 2 == 0 else 0.74
                qx0 = min(wx_out, wx_out - sx * lx)
                qx1 = max(wx_out, wx_out - sx * lx)
                qy0 = min(wy_out, wy_out - sy * ly)
                qy1 = max(wy_out, wy_out - sy * ly)
                add_tapered_box(
                    bm, uv, col,
                    qx0, qx1, qy0, qy1, qz0,
                    qx0 + 0.03, qx1 - 0.03, qy0 + 0.03, qy1 - 0.03, qz1,
                    MAT_STONE, c_quoin_b, c_quoin_t,
                )

    # 6. Projecting beveled granite belt cornice separating stone base from timber hall (Z = 4.04..4.32 m)
    add_tapered_box(
        bm, uv, col,
        -3.52, 3.52, -4.52, 1.62, 4.04,
        -3.62, 3.62, -4.60, 1.70, 4.32,
        MAT_STONE, c_mid, c_top,
    )

    # 7. Heavy front granite corbel piers on +Y face anchoring gantry cantilever struts!
    for sx in (-1.0, 1.0):
        xc = sx * 2.55
        add_tapered_box(
            bm, uv, col,
            xc - 0.52, xc + 0.52, 1.40, 2.12, FOOT_Z0,
            xc - 0.40, xc + 0.40, 1.40, 2.32, 2.38,
            MAT_STONE, c_deep, c_top,
        )
        add_box(bm, uv, col, xc - 0.36, xc + 0.36, 1.50, 2.28, 2.36, 2.56, MAT_IRON, c_i_bot, c_i_top)

    # 8. Rear (-Y) stone machinery service portal with dressed surround, keystone lintel & batten door!
    add_box(bm, uv, col, 1.12, 2.96, -4.74, -4.46, 0.52, 2.98, MAT_STONE, c_quoin_b, c_quoin_t)
    add_box(bm, uv, col, 1.38, 2.70, -4.79, -4.66, 0.54, 2.86, MAT_WOOD_DARK, c_d_bot, c_d_top)
    for rz in (0.90, 2.48):
        add_box(bm, uv, col, 1.42, 2.66, -4.83, -4.75, rz - 0.08, rz + 0.08, MAT_WOOD, ao_col(0.80, cool=0.04), ao_col(0.95, warm=0.02))
    add_beam(bm, uv, col, Vector((1.50, -4.80, 0.94)), Vector((2.58, -4.80, 2.44)), 0.08, 0.12, MAT_WOOD, ao_col(0.80), ao_col(0.94))
    add_box(bm, uv, col, 1.48, 1.62, -4.86, -4.76, 1.56, 1.78, MAT_IRON, c_i_bot, c_i_top)
    # Chamfered stone lintel + proud central keystone
    add_tapered_box(bm, uv, col, 0.98, 3.10, -4.84, -4.46, 2.94, 1.04, 3.04, -4.80, -4.46, 3.24, MAT_STONE, c_quoin_b, c_quoin_t)
    add_tapered_box(bm, uv, col, 1.84, 2.24, -4.89, -4.46, 2.92, 1.76, 2.32, -4.89, -4.46, 3.34, MAT_STONE, c_quoin_b, c_quoin_t)

    # 9. 360-degree lower stone walls: shuttered service windows on -X and +X + iron louver intake!
    add_shuttered_stone_window(bm, uv, col, -3.50, -1.0, -1.60, 1.92, 2.86, 0.56)
    add_shuttered_stone_window(bm, uv, col, 3.50, 1.0, -2.80, 1.92, 2.86, 0.54)
    # Forged-iron louvered machinery ventilation intake at Y = -0.35 on +X stone wall
    yv = -0.35
    add_box(bm, uv, col, 3.34, 3.66, yv - 0.62, yv + 0.62, 1.84, 2.88, MAT_STONE, c_quoin_b, c_quoin_t)
    add_box(bm, uv, col, 3.54, 3.70, yv - 0.46, yv + 0.46, 1.98, 2.74, MAT_IRON, c_i_bot, c_i_top)
    add_box(bm, uv, col, 3.66, 3.74, yv - 0.42, yv + 0.42, 2.32, 2.40, MAT_IRON, c_i_bot, c_i_top)


def build_timber_boarding_hall(bm, uv, col) -> None:
    """Warm timber upper boarding hall (Z = 4.28..7.82 m) with boarding door, signboard & shutters."""
    c_w_bot = ao_col(0.80, cool=0.05)
    c_w_top = ao_col(0.98, warm=0.03)
    c_d_bot = ao_col(0.75, cool=0.06)
    c_d_top = ao_col(0.94, warm=0.02)
    c_g_bot = ao_col(0.86, cool=0.04)
    c_g_top = ao_col(1.00, warm=0.02)
    c_r_bot = ao_col(0.82, cool=0.04)
    c_r_top = ao_col(0.98, warm=0.02)
    c_cr_b = ao_col(0.88, cool=0.02)
    c_cr_t = ao_col(1.00, warm=0.02)
    c_gd_b = ao_col(0.86, cool=0.02)
    c_gd_t = ao_col(1.00, warm=0.02)
    c_i_bot = ao_col(0.74, cool=0.08)
    c_i_top = ao_col(0.94, warm=0.02)

    # 1. Rear closed timber volume (Y = -4.32..-0.30 m)
    add_box(bm, uv, col, -3.28, 3.28, -4.32, -0.30, 4.28, 7.80, MAT_WOOD, c_w_bot, c_w_top)

    # 2. Front boarding bay side walls (Y = -0.34..+1.50 m), grand open central launch portal X in [-2.22, +2.22]
    for sx in (-1.0, 1.0):
        x0 = 2.22 if sx > 0 else -3.28
        x1 = 3.28 if sx > 0 else -2.22
        add_box(bm, uv, col, x0, x1, -0.34, 1.50, 4.28, 7.80, MAT_WOOD, c_w_bot, c_w_top)

    # 3. Heavy timber portal header beam, jambs, diagonal braces & dark interior floor
    add_box(bm, uv, col, -3.38, 3.38, 0.95, 1.60, 7.32, 7.86, MAT_WOOD_DARK, c_d_bot, c_d_top)
    add_box(bm, uv, col, -2.30, 2.30, -0.38, 1.56, 4.26, 4.42, MAT_WOOD_DARK, c_d_bot, c_d_top)
    for sx in (-1.0, 1.0):
        xc = sx * 2.24
        add_box(bm, uv, col, xc - 0.16, xc + 0.16, 1.26, 1.60, 4.28, 7.42, MAT_WOOD_DARK, c_d_bot, c_d_top)
        add_beam(bm, uv, col, Vector((sx * 2.22, 1.44, 6.45)), Vector((sx * 1.42, 1.44, 7.36)), 0.14, 0.16, MAT_WOOD_DARK, c_d_bot, c_d_top)

    # 4. Structural timber corner posts & upper eave fascia trim wrapping all 4 walls
    add_box(bm, uv, col, -3.38, 3.38, -4.40, 1.58, 7.64, 7.84, MAT_WOOD_DARK, c_d_bot, c_d_top)
    for sx in (-1.0, 1.0):
        xc = sx * 3.30
        for yp in (-4.32, 1.48):
            add_box(bm, uv, col, xc - 0.15, xc + 0.15, yp - 0.15, yp + 0.15, 4.26, 7.86, MAT_WOOD_DARK, c_d_bot, c_d_top)

    # 5a. Recessed Alpine Boarding Doorway on -X facade (Y = -3.72..-2.58, Z = 4.30..6.80) opening onto -X deck!
    dy0, dy1 = -3.72, -2.58
    add_box(bm, uv, col, -3.43, -3.24, dy0 - 0.14, dy1 + 0.14, 4.30, 6.92, MAT_WOOD_DARK, c_d_bot, c_d_top)
    add_box(bm, uv, col, -3.47, -3.39, dy0 + 0.12, dy1 - 0.12, 4.48, 5.36, MAT_CABIN_RED, c_r_bot, c_r_top)
    add_box(bm, uv, col, -3.46, -3.39, dy0 + 0.04, dy1 - 0.04, 5.44, 6.74, MAT_GLASS, c_g_bot, c_g_top, glass_uv=True)
    add_box(bm, uv, col, -3.49, -3.41, -3.19, -3.11, 5.42, 6.76, MAT_WOOD_DARK, c_d_bot, c_d_top)

    # Compact upper glazed timber window helper (6 boxes -> crisp sill, surround, mullions & red shutters)
    def _add_upper_window_x(sx: float, wy0: float, wy1: float) -> None:
        xw = sx * 3.28
        fx0 = xw - 0.04 if sx > 0 else xw - 0.16
        fx1 = xw + 0.16 if sx > 0 else xw + 0.04
        # Outer dark timber frame block + projecting sill
        add_box(bm, uv, col, fx0, fx1, wy0 - 0.14, wy1 + 0.14, 5.20, 6.92, MAT_WOOD_DARK, c_d_bot, c_d_top)
        add_box(
            bm, uv, col,
            fx0 - (0.0 if sx > 0 else 0.09), fx1 + (0.09 if sx > 0 else 0.0),
            wy0 - 0.18, wy1 + 0.18, 5.12, 5.30, MAT_WOOD_DARK, c_d_bot, c_d_top,
        )
        # Glazed pane + central vertical mullion
        gx0 = xw + 0.08 if sx > 0 else xw - 0.19
        gx1 = xw + 0.19 if sx > 0 else xw - 0.08
        add_box(bm, uv, col, gx0, gx1, wy0 + 0.02, wy1 - 0.02, 5.32, 6.74, MAT_GLASS, c_g_bot, c_g_top, glass_uv=True)
        mx0 = xw + 0.14 if sx > 0 else xw - 0.22
        mx1 = xw + 0.22 if sx > 0 else xw - 0.14
        ym = 0.5 * (wy0 + wy1)
        add_box(bm, uv, col, mx0, mx1, ym - 0.055, ym + 0.055, 5.30, 6.76, MAT_WOOD_DARK, c_d_bot, c_d_top)
        # Flanking open alpine-red shutters
        sh0 = xw + 0.03 if sx > 0 else xw - 0.16
        sh1 = xw + 0.16 if sx > 0 else xw - 0.03
        for y_s0, y_s1 in ((wy0 - 0.52, wy0 - 0.15), (wy1 + 0.15, wy1 + 0.52)):
            add_box(bm, uv, col, sh0, sh1, y_s0, y_s1, 5.32, 6.74, MAT_CABIN_RED, c_r_bot, c_r_top)

    _add_upper_window_x(-1.0, -1.52, -0.14)
    _add_upper_window_x(1.0, -3.65, -2.35)
    _add_upper_window_x(1.0, -1.42, -0.12)

    # 5c. SUNLIT ALPINE TIMBER SIGNBOARD mounted proudly along the -X Boarding Terrace Eave Fascia!
    # Positioned at X = -4.64..-4.44, Y = -3.35..-0.45, Z = 6.56..7.22 so it reads clearly in full sunlight
    # above the -X boarding terrace without being hidden under the roof overhang!
    sb_y0, sb_y1 = -3.35, -0.45
    # Twin forged-iron / timber hanger posts suspending signboard cleanly from the -X eave beam
    for yc_b in (sb_y0 + 0.34, sb_y1 - 0.34):
        add_box(bm, uv, col, -4.54, -4.40, yc_b - 0.06, yc_b + 0.06, 6.54, 7.46, MAT_WOOD_DARK, c_d_bot, c_d_top)
    # Chamfered dark-timber outer signboard frame
    add_box(bm, uv, col, -4.62, -4.44, sb_y0, sb_y1, 6.56, 7.20, MAT_WOOD_DARK, c_d_bot, c_d_top)
    # Warm cream inner panel + bold alpine-red center field + alpine-gold center stripe
    add_box(bm, uv, col, -4.66, -4.56, sb_y0 + 0.10, sb_y1 - 0.10, 6.64, 7.12, MAT_CABIN_CREAM, c_cr_b, c_cr_t)
    add_box(bm, uv, col, -4.69, -4.60, sb_y0 + 0.22, sb_y1 - 0.22, 6.72, 7.04, MAT_CABIN_RED, c_r_bot, c_r_top)
    add_box(bm, uv, col, -4.71, -4.64, -2.20, -1.60, 6.84, 6.92, MAT_CABIN_GOLD, c_gd_b, c_gd_t)

    # 6. Rear (-Y) Wide Panoramic Observation Window with Mullions & Open Alpine-Red Shutters!
    add_box(bm, uv, col, -2.22, 2.22, -4.52, -4.30, 5.20, 6.94, MAT_WOOD_DARK, c_d_bot, c_d_top)
    add_box(bm, uv, col, -2.28, 2.28, -4.60, -4.30, 5.12, 5.30, MAT_WOOD_DARK, c_d_bot, c_d_top)
    add_box(bm, uv, col, -2.06, 2.06, -4.56, -4.46, 5.32, 6.78, MAT_GLASS, c_g_bot, c_g_top, glass_uv=True)
    for xm in (-0.70, 0.70):
        add_box(bm, uv, col, xm - 0.06, xm + 0.06, -4.59, -4.50, 5.30, 6.80, MAT_WOOD_DARK, c_d_bot, c_d_top)
    add_box(bm, uv, col, -2.08, 2.08, -4.59, -4.50, 6.02, 6.10, MAT_WOOD_DARK, c_d_bot, c_d_top)
    for x_s0, x_s1 in ((-2.84, -2.24), (2.24, 2.84)):
        add_box(bm, uv, col, x_s0, x_s1, -4.48, -4.32, 5.32, 6.78, MAT_CABIN_RED, c_r_bot, c_r_top)


def build_decks_railings_and_stairs(bm, uv, col) -> None:
    """-X boarding terrace, exterior alpine staircase, unified rear stoop & descending sub-stairs, +X balcony."""
    c_w_bot = ao_col(0.80, cool=0.06)
    c_w_top = ao_col(0.96, warm=0.02)
    c_d_bot = ao_col(0.75, cool=0.06)
    c_d_top = ao_col(0.92, warm=0.02)
    c_s_deep = ao_col(0.68, cool=0.12)
    c_s_mid = ao_col(0.86, cool=0.05)
    c_s_top = ao_col(0.97, warm=0.02)

    # --- -X Side Boarding Deck (X = -4.52..-3.26, Y = -5.48..+1.35, Z = 4.04..4.28 m) ---
    add_box(bm, uv, col, -4.52, -3.26, -5.48, 1.35, 4.04, 4.28, MAT_WOOD_DARK, c_d_bot, c_d_top)
    for yb in (-3.85, -1.55, 0.95):
        add_beam(bm, uv, col, Vector((-3.44, yb, 2.75)), Vector((-4.38, yb, 4.06)), 0.18, 0.18, MAT_WOOD_DARK, c_d_bot, c_d_top)

    # -X Deck balustrade posts, rails & crisp vertical balusters
    for yp in (-5.40, -3.15, -0.95, 1.26):
        add_box(bm, uv, col, -4.52, -4.36, yp - 0.08, yp + 0.08, 4.26, 5.34, MAT_WOOD_DARK, c_d_bot, c_d_top)
    add_box(bm, uv, col, -4.54, -4.34, -5.48, 1.34, 5.20, 5.32, MAT_WOOD, c_w_bot, c_w_top)
    add_box(bm, uv, col, -4.50, -4.38, -5.44, 1.28, 4.66, 4.76, MAT_WOOD, c_w_bot, c_w_top)
    for yb in (-4.28, -2.05, 0.16):
        add_box(bm, uv, col, -4.48, -4.40, yb - 0.05, yb + 0.05, 4.28, 5.20, MAT_WOOD, c_w_bot, c_w_top)
    add_box(bm, uv, col, -4.52, -3.24, 1.18, 1.34, 5.20, 5.32, MAT_WOOD, c_w_bot, c_w_top)
    add_box(bm, uv, col, -4.46, -3.26, 1.20, 1.32, 4.66, 4.76, MAT_WOOD, c_w_bot, c_w_top)
    add_box(bm, uv, col, -3.93, -3.77, -5.48, -5.32, 4.26, 5.34, MAT_WOOD_DARK, c_d_bot, c_d_top)
    add_box(bm, uv, col, -4.52, -3.76, -5.48, -5.32, 5.20, 5.32, MAT_WOOD, c_w_bot, c_w_top)

    # Rear-left stair landing support column (continuous tapered stone pier buried to FOOT_Z0 = -3.30 m!)
    add_tapered_box(
        bm, uv, col,
        -4.56, -3.86, -5.52, -4.82, FOOT_Z0,
        -4.46, -3.92, -5.42, -4.88, 0.38,
        MAT_STONE, c_s_deep, c_s_top,
    )
    add_box(bm, uv, col, -4.40, -4.08, -5.38, -5.06, 0.34, 4.06, MAT_WOOD_DARK, c_d_bot, c_d_top)

    # --- Upper Exterior Alpine Timber Staircase (X = -3.72, Z = 4.12 down to X = +0.28, Z = 0.16) ---
    for ys in (-5.38, -4.64):
        add_beam(bm, uv, col, Vector((0.28, ys, 0.16)), Vector((-3.72, ys, 4.12)), 0.14, 0.28, MAT_WOOD_DARK, c_d_bot, c_d_top)
    n_steps = 7
    for i in range(n_steps):
        t = (i + 0.5) / n_steps
        sx = 0.16 + (-3.58 - 0.16) * t
        sz = 0.28 + (4.00 - 0.28) * t
        add_box(bm, uv, col, sx - 0.24, sx + 0.24, -5.38, -4.64, sz - 0.06, sz + 0.06, MAT_WOOD, c_w_bot, c_w_top)
    add_box(bm, uv, col, 0.22, 0.38, -5.48, -5.32, 0.14, 1.24, MAT_WOOD_DARK, c_d_bot, c_d_top)
    add_box(bm, uv, col, -1.82, -1.66, -5.48, -5.32, 2.08, 3.24, MAT_WOOD_DARK, c_d_bot, c_d_top)
    add_beam(bm, uv, col, Vector((0.30, -5.40, 1.18)), Vector((-3.85, -5.40, 5.24)), 0.12, 0.12, MAT_WOOD, c_w_bot, c_w_top)

    # --- Unified Rear Granite Entrance Landing + Rear Service Door Steps + Descending Sub-Stairs! ---
    # 1. Rear machinery service door granite threshold stoop + step onto unified landing
    add_box(bm, uv, col, 1.18, 2.88, -5.24, -4.50, FOOT_Z0, 0.54, MAT_STONE, c_s_deep, c_s_top)
    add_box(bm, uv, col, 0.82, 1.22, -5.24, -4.52, FOOT_Z0, 0.35, MAT_STONE, c_s_deep, c_s_top)
    # 2. Unified rear stair & service entrance stone landing (X = +0.06..+0.86, Z = FOOT_Z0..0.16)
    add_box(bm, uv, col, 0.06, 0.86, -5.54, -4.50, FOOT_Z0, 0.16, MAT_STONE, c_s_deep, c_s_top)

    # 3. DESCENDING GRANITE SUB-STAIRS below Z = 0.0 down to SUB_STAIR_Z0 = -2.20 m!
    # 8 bold dressed granite steps descending parallel to the rear -Y facade from
    # X = +0.16 (Z = 0.00) down to X = -3.50 (Z = -2.20) (~31 deg pitch) so on flat ground
    # they stay 100% buried below Z = 0.0, while on a 35-deg hillside they emerge continuously
    # and walk cleanly down into the snow with zero sheer drop!
    n_sub = 8
    sub_x0 = 0.16
    sub_x1 = -3.50
    sub_dx = (sub_x1 - sub_x0) / n_sub  # ~-0.458 m tread run
    sub_dz = SUB_STAIR_Z0 / n_sub       # -0.275 m riser
    # Solid sloped buried granite sub-stair spine anchored down to FOOT_Z0 = -3.30 m
    add_closed_hex(
        bm, uv, col,
        bot_pts=[
            Vector((sub_x1 - 0.12, -5.44, FOOT_Z0)),
            Vector((sub_x0 + 0.04, -5.44, FOOT_Z0)),
            Vector((sub_x0 + 0.04, -4.52, FOOT_Z0)),
            Vector((sub_x1 - 0.12, -4.52, FOOT_Z0)),
        ],
        top_pts=[
            Vector((sub_x1 - 0.12, -5.44, SUB_STAIR_Z0 - 0.10)),
            Vector((sub_x0 + 0.04, -5.44, -0.04)),
            Vector((sub_x0 + 0.04, -4.52, -0.04)),
            Vector((sub_x1 - 0.12, -4.52, SUB_STAIR_Z0 - 0.10)),
        ],
        mat_idx=MAT_STONE, c_bot=c_s_deep, c_top=c_s_mid,
    )
    # 8 solid dressed granite sub-stair treads seated cleanly into the spine
    for si in range(n_sub):
        xa = sub_x0 + (si + 1) * sub_dx
        xb = sub_x0 + si * sub_dx + 0.05
        zt = (si + 1) * sub_dz + 0.22
        if si == n_sub - 1:
            zt = SUB_STAIR_Z0 + 0.04
        zb = zt - 0.44
        add_box(bm, uv, col, xa, xb, -5.44, -4.54, zb, zt, MAT_STONE, c_s_mid, c_s_top)

    # Outer stepped granite cheek wall flanking the sub-stairs (strictly <= -0.02 m so hidden on flat ground!)
    cheek_tiers = [
        (-0.92, 0.12, -0.02),
        (-1.92, -0.88, -0.64),
        (-2.86, -1.88, -1.26),
    ]
    for cx0, cx1, cz_top in cheek_tiers:
        add_box(bm, uv, col, cx0, cx1, -5.62, -5.38, FOOT_Z0, cz_top, MAT_STONE, c_s_deep, c_s_top)

    # --- +X Side Observation Balcony (X = +3.26..+4.46 m, Y = -3.85..+1.15 m, Z = 4.04..4.28 m) ---
    add_box(bm, uv, col, 3.26, 4.46, -3.85, 1.15, 4.04, 4.28, MAT_WOOD_DARK, c_d_bot, c_d_top)
    for yb in (-3.45, -1.35, 0.78):
        add_beam(bm, uv, col, Vector((3.44, yb, 2.75)), Vector((4.34, yb, 4.06)), 0.18, 0.18, MAT_WOOD_DARK, c_d_bot, c_d_top)
    for yp in (-3.76, -1.35, 1.06):
        add_box(bm, uv, col, 4.30, 4.46, yp - 0.08, yp + 0.08, 4.26, 5.34, MAT_WOOD_DARK, c_d_bot, c_d_top)
    add_box(bm, uv, col, 4.28, 4.48, -3.84, 1.14, 5.20, 5.32, MAT_WOOD, c_w_bot, c_w_top)
    add_box(bm, uv, col, 4.32, 4.44, -3.80, 1.10, 4.66, 4.76, MAT_WOOD, c_w_bot, c_w_top)
    for yb in (-2.55, -0.15):
        add_box(bm, uv, col, 4.34, 4.42, yb - 0.05, yb + 0.05, 4.28, 5.20, MAT_WOOD, c_w_bot, c_w_top)
    for ye in (-3.76, 1.06):
        add_box(bm, uv, col, 3.24, 4.46, ye - 0.08, ye + 0.08, 5.20, 5.32, MAT_WOOD, c_w_bot, c_w_top)
        add_box(bm, uv, col, 3.26, 4.40, ye - 0.06, ye + 0.06, 4.66, 4.76, MAT_WOOD, c_w_bot, c_w_top)


def _add_ridge_snow_cushion(
    bm, uv, col,
    y_start: float, y_end: float, n_st: int,
    drape_base: float, thick_base: float, zr: float, slope: float,
) -> None:
    """Smooth closed lofted snow saddle draping cleanly over a pitched gable ridge."""
    c_sn_b = ao_col(0.86, cool=0.22)
    c_sn_t = ao_col(1.00, warm=0.01)
    secs: list[list[Vector]] = []
    for k in range(n_st):
        t = k / (n_st - 1)
        y = y_start + (y_end - y_start) * t
        end_taper = 0.80 + 0.20 * math.sin(math.pi * t)
        wave = 1.0 + 0.12 * math.sin(y * 1.45 + 0.5)
        drape = drape_base * end_taper * wave
        th = thick_base * end_taper * (0.94 + 0.10 * math.cos(y * 1.9))
        z_edge = zr - drape * slope
        sec = [
            Vector((-drape, y, z_edge - 0.02)),
            Vector((-drape * 0.54, y, zr - drape * 0.54 * slope + th * 0.86)),
            Vector((0.0, y, zr + th + 0.06)),
            Vector((drape * 0.54, y, zr - drape * 0.54 * slope + th * 0.86)),
            Vector((drape, y, z_edge - 0.02)),
            Vector((0.0, y, zr - 0.08)),
        ]
        secs.append(sec)
    m = 6
    co = [p for sec in secs for p in sec]
    last = (n_st - 1) * m
    specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        ([5, 2, 1, 0], MAT_SNOW, None),
        ([5, 4, 3, 2], MAT_SNOW, None),
        ([last + 0, last + 1, last + 2, last + 5], MAT_SNOW, None),
        ([last + 2, last + 3, last + 4, last + 5], MAT_SNOW, None),
    ]
    for s_i in range(n_st - 1):
        b0 = s_i * m
        b1 = (s_i + 1) * m
        for i in range(m):
            j = (i + 1) % m
            specs.append(([b0 + i, b0 + j, b1 + j, b1 + i], MAT_SNOW, None))
    build_closed_shell(bm, uv, col, co, specs, c_sn_b, c_sn_t)


def _add_eave_snow_cushion(
    bm, uv, col,
    side_sign: float, y_start: float, y_end: float, n_st: int,
    eave_x: float, eave_z: float, slope: float,
    width_in: float, thick: float,
) -> None:
    """Smooth closed lofted alpine snow drift cushion hugging a roof eave drip edge."""
    c_sn_b = ao_col(0.85, cool=0.24)
    c_sn_t = ao_col(1.00, warm=0.01)
    secs: list[list[Vector]] = []
    for k in range(n_st):
        t = k / (n_st - 1)
        y = y_start + (y_end - y_start) * t
        end_t = 0.74 + 0.26 * math.sin(math.pi * t)
        w_in = (width_in + 0.14 * math.sin(y * 1.35 + side_sign * 0.9)) * end_t
        th = (thick + 0.045 * math.cos(y * 1.85 + side_sign)) * end_t
        x_out = side_sign * (eave_x + 0.09)
        x_mid = side_sign * (eave_x - w_in * 0.45)
        x_in = side_sign * (eave_x - w_in)
        z_mid = eave_z + w_in * 0.45 * slope
        z_in = eave_z + w_in * slope
        pts = [
            Vector((x_out, y, eave_z - 0.08)),
            Vector((x_out, y, eave_z + th * 0.80)),
            Vector((x_mid, y, z_mid + th)),
            Vector((x_in, y, z_in - 0.02)),
        ]
        if side_sign < 0:
            pts.reverse()
        secs.append(pts)
    add_lofted_ribbon(bm, uv, col, secs, MAT_SNOW, c_sn_b, c_sn_t)


def build_alpine_roof(bm, uv, col) -> None:
    """Steep alpine slate roof with half-timber gables, knee braces, purlins & snow drift cushions."""
    c_r_bot = ao_col(0.76, cool=0.08)
    c_r_top = ao_col(0.98, warm=0.02)
    c_w_bot = ao_col(0.80, cool=0.05)
    c_w_top = ao_col(0.96, warm=0.02)
    c_d_bot = ao_col(0.74, cool=0.06)
    c_d_top = ao_col(0.92, warm=0.02)
    c_cr_b = ao_col(0.88, cool=0.02)
    c_cr_t = ao_col(1.00, warm=0.02)
    c_gd_b = ao_col(0.86, cool=0.02)
    c_gd_t = ao_col(1.00, warm=0.02)

    y_rear = -5.45
    y_front = 2.38
    eave_x = 4.55
    eave_z = 7.30
    ridge_z = 10.92
    slab_t = 0.28
    roof_slope = (ridge_z - eave_z) / eave_x

    # 1. Closed recessed timber gable walls tucked cleanly inside roof slab
    add_gable_prism(bm, uv, col, 3.28, -4.32, 1.50, 7.78, 10.58, MAT_WOOD, c_w_bot, c_w_top)

    # 2. Half-timber gable framing on BOTH rear & front gables!
    for y_g, dir_y in ((-4.32, -1.0), (1.50, 1.0)):
        gy0 = min(y_g, y_g + dir_y * 0.12)
        gy1 = max(y_g, y_g + dir_y * 0.12)
        add_box(bm, uv, col, -0.10, 0.10, gy0, gy1, 7.78, 10.42, MAT_WOOD_DARK, c_d_bot, c_d_top)
        add_box(bm, uv, col, -2.05, 2.05, gy0, gy1, 8.76, 8.94, MAT_WOOD_DARK, c_d_bot, c_d_top)
        for sx in (-1.0, 1.0):
            add_beam(
                bm, uv, col,
                Vector((sx * 1.95, y_g + dir_y * 0.05, 7.84)),
                Vector((sx * 0.12, y_g + dir_y * 0.05, 8.84)),
                0.10, 0.12, MAT_WOOD_DARK, c_d_bot, c_d_top,
            )
    # Rear gable attic louvered vent + front gable retro station altitude medallion
    add_box(bm, uv, col, -0.52, 0.52, -4.48, -4.30, 9.02, 9.80, MAT_WOOD_DARK, c_d_bot, c_d_top)
    add_box(bm, uv, col, -0.38, 0.38, -4.52, -4.42, 9.14, 9.68, MAT_IRON, ao_col(0.72, cool=0.08), ao_col(0.90, cool=0.04))
    add_tube_segment(bm, uv, col, Vector((0.0, 1.48, 9.52)), Vector((0.0, 1.64, 9.52)), 0.52, 0.52, 8, MAT_CABIN_GOLD, c_gd_b, c_gd_t)
    add_tube_segment(bm, uv, col, Vector((0.0, 1.60, 9.52)), Vector((0.0, 1.68, 9.52)), 0.40, 0.40, 8, MAT_CABIN_CREAM, c_cr_b, c_cr_t)

    # 3. Left (-X) and Right (+X) pitched slate roof slabs with real thickness
    for sx in (-1.0, 1.0):
        x_out = sx * eave_x
        if sx < 0:
            bot_pts = [
                Vector((x_out, y_rear, eave_z - slab_t)),
                Vector((0.0, y_rear, ridge_z - slab_t)),
                Vector((0.0, y_front, ridge_z - slab_t)),
                Vector((x_out, y_front, eave_z - slab_t)),
            ]
            top_pts = [
                Vector((x_out, y_rear, eave_z)),
                Vector((0.0, y_rear, ridge_z)),
                Vector((0.0, y_front, ridge_z)),
                Vector((x_out, y_front, eave_z)),
            ]
        else:
            bot_pts = [
                Vector((0.0, y_rear, ridge_z - slab_t)),
                Vector((x_out, y_rear, eave_z - slab_t)),
                Vector((x_out, y_front, eave_z - slab_t)),
                Vector((0.0, y_front, ridge_z - slab_t)),
            ]
            top_pts = [
                Vector((0.0, y_rear, ridge_z)),
                Vector((x_out, y_rear, eave_z)),
                Vector((x_out, y_front, eave_z)),
                Vector((0.0, y_front, ridge_z)),
            ]
        add_closed_hex(bm, uv, col, bot_pts, top_pts, MAT_ROOF, c_r_bot, c_r_top, roof_slope_uv=True)

    # 4. Bold ridge cap beam + 5 exposed heavy timber purlins projecting past both gables
    add_box(bm, uv, col, -0.24, 0.24, y_rear - 0.08, y_front + 0.08, 10.76, 11.06, MAT_WOOD_DARK, c_d_bot, c_d_top)
    for px, pz in ((0.0, 10.28), (-1.85, 8.95), (1.85, 8.95), (-3.65, 7.62), (3.65, 7.62)):
        add_box(bm, uv, col, px - 0.14, px + 0.14, y_rear - 0.26, y_front + 0.26, pz - 0.16, pz + 0.14, MAT_WOOD_DARK, c_d_bot, c_d_top)

    # 5. Timber knee braces under broad side eaves & gable overhang purlins!
    for sx in (-1.0, 1.0):
        for yb in (-4.10, -1.45, 1.25):
            add_beam(bm, uv, col, Vector((sx * 3.24, yb, 6.66)), Vector((sx * 4.30, yb, 7.36)), 0.16, 0.18, MAT_WOOD_DARK, c_d_bot, c_d_top)
    for y_wall, dir_y in ((-4.30, -1.0), (1.48, 1.0)):
        for px, pz in ((-1.85, 8.85), (1.85, 8.85)):
            add_beam(bm, uv, col, Vector((px, y_wall, pz - 0.88)), Vector((px, y_wall + dir_y * 0.92, pz)), 0.14, 0.16, MAT_WOOD_DARK, c_d_bot, c_d_top)

    # 6. Sculpted matte alpine snow drift cushions along main roof eaves & ridge!
    _add_ridge_snow_cushion(bm, uv, col, y_rear - 0.04, y_front + 0.04, 4, 0.62, 0.22, ridge_z + 0.06, roof_slope)
    for sx in (-1.0, 1.0):
        _add_eave_snow_cushion(bm, uv, col, sx, y_rear + 0.02, y_front - 0.02, 4, eave_x, eave_z, roof_slope, 0.72, 0.21)


def build_launch_gantry_and_bullwheel(bm, uv, col) -> None:
    """Cantilevered gantry truss, 16-sided grooved bullwheel, gearbox, sheaves & I-beam guide rails."""
    c_i_bot = ao_col(0.74, cool=0.10)
    c_i_top = ao_col(0.95, warm=0.02)
    c_w_bot = ao_col(0.78, cool=0.06)
    c_w_top = ao_col(0.95, warm=0.02)
    c_r_bot = ao_col(0.76, cool=0.08)
    c_r_top = ao_col(0.96, warm=0.02)
    c_gd_b = ao_col(0.86, cool=0.02)
    c_gd_t = ao_col(1.00, warm=0.02)
    c_cr_b = ao_col(0.88, cool=0.02)
    c_cr_t = ao_col(1.00, warm=0.02)
    c_rd_b = ao_col(0.84, cool=0.02)
    c_rd_t = ao_col(0.99, warm=0.02)

    gx = 2.55
    y_start = 1.25
    y_end = 6.55
    z_low = 7.72
    z_high = 8.85

    # 1. Twin massive diagonal forged-iron cantilever struts + gusset plates & inner knee struts
    for sx in (-1.0, 1.0):
        xc = sx * gx
        add_beam(bm, uv, col, Vector((xc, 1.90, 2.48)), Vector((xc, 4.45, z_low + 0.06)), 0.28, 0.30, MAT_IRON, c_i_bot, c_i_top)
        add_beam(bm, uv, col, Vector((xc, 1.50, 5.55)), Vector((xc, 3.45, 5.55)), 0.18, 0.20, MAT_IRON, c_i_bot, c_i_top)
        add_box(bm, uv, col, xc - 0.18, xc + 0.18, 4.10, 4.78, z_low - 0.30, z_low + 0.12, MAT_IRON, c_i_bot, c_i_top)

    # 2. Twin overhead forged-iron lattice truss booms (3 bold open bays showcasing the bullwheel!)
    post_ys = [1.45, 3.15, 4.82, 6.45]
    for sx in (-1.0, 1.0):
        xc = sx * gx
        add_box(bm, uv, col, xc - 0.14, xc + 0.14, y_start, y_end, z_low - 0.12, z_low + 0.12, MAT_IRON, c_i_bot, c_i_top)
        add_box(bm, uv, col, xc - 0.14, xc + 0.14, y_start, y_end, z_high - 0.12, z_high + 0.12, MAT_IRON, c_i_bot, c_i_top)
        for yp in post_ys:
            add_box(bm, uv, col, xc - 0.10, xc + 0.10, yp - 0.10, yp + 0.10, z_low + 0.08, z_high - 0.08, MAT_IRON, c_i_bot, c_i_top)
        for i in range(len(post_ys) - 1):
            ya, yb = post_ys[i], post_ys[i + 1]
            za = z_low if i % 2 == 0 else z_high
            zb = z_high if i % 2 == 0 else z_low
            add_beam(bm, uv, col, Vector((xc, ya, za)), Vector((xc, yb, zb)), 0.11, 0.11, MAT_IRON, c_i_bot, c_i_top)

    # 3. Overhead cross-girders + heavy central bullwheel drive-bridge girder
    for yc in (3.15, 6.45):
        add_box(bm, uv, col, -gx - 0.16, gx + 0.16, yc - 0.14, yc + 0.14, z_high - 0.12, z_high + 0.16, MAT_IRON, c_i_bot, c_i_top)
    add_box(bm, uv, col, -gx + 0.10, gx - 0.10, 4.42, 5.08, 7.98, 8.74, MAT_IRON, c_i_bot, c_i_top)

    # Retro Swiss alpine station header plaque on front +Y gantry crossbeam
    add_box(bm, uv, col, -2.02, 2.02, 6.48, 6.64, 8.22, 9.00, MAT_CABIN_CREAM, c_cr_b, c_cr_t)
    add_box(bm, uv, col, -1.90, 1.90, 6.56, 6.68, 8.32, 8.90, MAT_CABIN_GOLD, c_gd_b, c_gd_t)
    add_box(bm, uv, col, -1.80, 1.80, 6.60, 6.72, 8.40, 8.82, MAT_CABIN_RED, c_rd_b, c_rd_t)
    add_box(bm, uv, col, -0.22, 0.22, 6.66, 6.75, 8.56, 8.66, MAT_CABIN_CREAM, c_cr_b, c_cr_t)
    add_box(bm, uv, col, -0.06, 0.06, 6.66, 6.75, 8.44, 8.78, MAT_CABIN_CREAM, c_cr_b, c_cr_t)

    # 4. Compact pitched timber-&-slate drive shelter hood (Y = +2.05..+4.65 m) + snow cushions!
    hood_y0, hood_y1 = 2.05, 4.65
    hood_ex = 2.98
    hood_ez = 8.92
    hood_rz = 9.84
    hood_t = 0.18
    hood_slope = (hood_rz - hood_ez) / hood_ex
    for sx in (-1.0, 1.0):
        x_out = sx * hood_ex
        if sx < 0:
            bp = [Vector((x_out, hood_y0, hood_ez - hood_t)), Vector((0.0, hood_y0, hood_rz - hood_t)),
                  Vector((0.0, hood_y1, hood_rz - hood_t)), Vector((x_out, hood_y1, hood_ez - hood_t))]
            tp = [Vector((x_out, hood_y0, hood_ez)), Vector((0.0, hood_y0, hood_rz)),
                  Vector((0.0, hood_y1, hood_rz)), Vector((x_out, hood_y1, hood_ez))]
        else:
            bp = [Vector((0.0, hood_y0, hood_rz - hood_t)), Vector((x_out, hood_y0, hood_ez - hood_t)),
                  Vector((x_out, hood_y1, hood_ez - hood_t)), Vector((0.0, hood_y1, hood_rz - hood_t))]
            tp = [Vector((0.0, hood_y0, hood_rz)), Vector((x_out, hood_y0, hood_ez)),
                  Vector((x_out, hood_y1, hood_ez)), Vector((0.0, hood_y1, hood_rz))]
        add_closed_hex(bm, uv, col, bp, tp, MAT_ROOF, c_r_bot, c_r_top, roof_slope_uv=True)
    add_box(bm, uv, col, -0.14, 0.14, hood_y0 - 0.12, hood_y1 + 0.12, hood_rz - 0.16, hood_rz + 0.06, MAT_WOOD_DARK, c_w_bot, c_w_top)
    _add_ridge_snow_cushion(bm, uv, col, hood_y0 - 0.02, hood_y1 + 0.02, 2, 0.42, 0.15, hood_rz + 0.02, hood_slope)
    for sx in (-1.0, 1.0):
        _add_eave_snow_cushion(bm, uv, col, sx, hood_y0 + 0.02, hood_y1 - 0.02, 2, hood_ex, hood_ez, hood_slope, 0.46, 0.14)

    # 5. UPGRADED 16-SIDED GROOVED IRON BULLWHEEL, 8 SPOKES & STEPPED GEARBOX/MOTOR HOUSING!
    bw_cx, bw_cy, bw_cz = 0.0, 4.75, 7.22
    # 5a. Clean 16-sided grooved V-profile drive wheel rim (6-pt profile: 192 tris!)
    bw_profile = [
        (1.34, bw_cz - 0.19),
        (1.74, bw_cz - 0.19),
        (1.57, bw_cz),
        (1.74, bw_cz + 0.19),
        (1.34, bw_cz + 0.19),
        (1.34, bw_cz),
    ]
    add_revolved_profile_z(bm, uv, col, bw_cx, bw_cy, bw_profile, 16, MAT_IRON, c_i_bot, c_i_top)

    # 5b. Bold 16-sided alpine-gold beveled safety flange lip around lower rim (96 tris!)
    gold_band = [
        (1.66, bw_cz - 0.21),
        (1.77, bw_cz - 0.17),
        (1.66, bw_cz - 0.13),
    ]
    add_revolved_profile_z(bm, uv, col, bw_cx, bw_cy, gold_band, 16, MAT_CABIN_GOLD, c_gd_b, c_gd_t)

    # 5c. 8 radial forged-iron bullwheel spokes
    for k in range(8):
        ang = (k / 8.0) * math.tau
        ca, sa = math.cos(ang), math.sin(ang)
        add_beam(
            bm, uv, col,
            Vector((bw_cx + 0.44 * ca, bw_cy + 0.44 * sa, bw_cz)),
            Vector((bw_cx + 1.38 * ca, bw_cy + 1.38 * sa, bw_cz)),
            0.13, 0.17, MAT_IRON, c_i_bot, c_i_top,
        )

    # 5d. Central drive hub, stepped gearbox drum & upper motor cap!
    add_cylinder_z(bm, uv, col, bw_cx, bw_cy, bw_cz - 0.42, bw_cz + 0.24, 0.34, 0.56, 10, MAT_IRON, c_i_bot, c_i_top)
    add_cylinder_z(bm, uv, col, bw_cx, bw_cy, bw_cz + 0.22, 8.02, 0.34, 0.34, 8, MAT_IRON, c_i_bot, c_i_top)
    add_cylinder_z(bm, uv, col, bw_cx, bw_cy, 7.88, 9.02, 0.66, 0.56, 10, MAT_IRON, c_i_bot, c_i_top)
    add_cylinder_z(bm, uv, col, bw_cx, bw_cy, 9.00, 9.32, 0.38, 0.26, 8, MAT_CABIN_GOLD, c_gd_b, c_gd_t)

    # 5e. Visible forged-iron haul cable wrapping the rear 180 deg of the bullwheel groove & exiting +Y!
    c_r_cable = 1.63
    n_arc = 4
    for i in range(n_arc):
        a0 = math.pi + (i / n_arc) * math.pi
        a1 = math.pi + ((i + 1) / n_arc) * math.pi
        p0 = Vector((bw_cx + c_r_cable * math.cos(a0), bw_cy + c_r_cable * math.sin(a0), bw_cz))
        p1 = Vector((bw_cx + c_r_cable * math.cos(a1), bw_cy + c_r_cable * math.sin(a1), bw_cz))
        add_beam(bm, uv, col, p0, p1, 0.08, 0.08, MAT_IRON, c_i_bot, c_i_top)
    for sx in (-1.0, 1.0):
        add_beam(
            bm, uv, col,
            Vector((sx * c_r_cable, bw_cy, bw_cz)),
            Vector((sx * c_r_cable, 7.36, bw_cz - 0.08)),
            0.08, 0.08, MAT_IRON, c_i_bot, c_i_top,
        )

    # 6. CHAMFERED STEEL I-BEAM GUIDE RAILS + 2-SHEAVE EXIT-MOUTH CABLE GUIDE ROLLER BATTERIES!
    for sx in (-1.0, 1.0):
        rx = sx * 1.70
        # Chamfered I-beam guide rail (Y = -0.30..+6.92 m): bottom flange, central web, top flange!
        add_tapered_box(bm, uv, col, rx - 0.13, rx + 0.13, -0.30, 6.92, 7.06, rx - 0.11, rx + 0.11, -0.30, 6.92, 7.13, MAT_IRON, c_i_bot, c_i_top)
        add_box(bm, uv, col, rx - 0.045, rx + 0.045, -0.30, 6.92, 7.12, 7.30, MAT_IRON, c_i_bot, c_i_top)
        add_tapered_box(bm, uv, col, rx - 0.11, rx + 0.11, -0.30, 6.92, 7.29, rx - 0.13, rx + 0.13, -0.30, 6.92, 7.36, MAT_IRON, c_i_bot, c_i_top)

        # Vertical hanger brackets tying I-beam rails up to overhead gantry cross-beams
        for yh in (3.15, 6.45):
            add_box(bm, uv, col, rx - 0.08, rx + 0.08, yh - 0.08, yh + 0.08, 7.34, z_high - 0.08, MAT_IRON, c_i_bot, c_i_top)

        # Exit-mouth roller battery housing (twin forged-iron cheek plates + 2 bold grooved guide sheaves!)
        for dx_c in (-0.17, 0.17):
            add_box(bm, uv, col, rx + dx_c - 0.035, rx + dx_c + 0.035, 6.18, 7.14, 6.92, 7.36, MAT_IRON, c_i_bot, c_i_top)
        for ys_r in (6.40, 6.94):
            add_grooved_sheave_x(
                bm, uv, col,
                rx, ys_r, 7.10, 0.12, 0.24, 0.15, 8,
                MAT_IRON, c_i_bot, c_i_top,
            )
            add_box(bm, uv, col, rx - 0.23, rx + 0.23, ys_r - 0.055, ys_r + 0.055, 7.045, 7.155, MAT_CABIN_GOLD, c_gd_b, c_gd_t)
        add_box(bm, uv, col, rx - 0.20, rx + 0.20, 7.12, 7.24, 6.96, 7.32, MAT_CABIN_GOLD, c_gd_b, c_gd_t)


def build_hero_gondola_cabin(bm, uv, col) -> None:
    """Hero retro Swiss gondola cabin with beveled mullions, gold trim, roof vents, grip jaw & ski quivers."""
    cx, cy = 1.70, 5.65
    z_bot = 3.00
    hx, hy = 0.85, 1.10
    ch = 0.28

    c_r_bot = ao_col(0.80, cool=0.04)
    c_r_mid = ao_col(0.95, warm=0.02)
    c_r_top = ao_col(1.00, warm=0.02)
    c_cr_b = ao_col(0.86, cool=0.02)
    c_cr_t = ao_col(1.00, warm=0.02)
    c_gd_b = ao_col(0.86, cool=0.02)
    c_gd_t = ao_col(1.00, warm=0.02)
    c_g_bot = ao_col(0.88, cool=0.03)
    c_g_top = ao_col(1.00, warm=0.02)
    c_i_bot = ao_col(0.74, cool=0.08)
    c_i_top = ao_col(0.95, warm=0.02)

    # 1. Beveled dark-iron lower hull skid & bumper pan (Z = 3.00..3.20 m)
    add_chamfered_prism_z(
        bm, uv, col, cx, cy, z_bot, z_bot + 0.20,
        hx - 0.14, hy - 0.16, ch * 0.82,
        hx - 0.01, hy - 0.01, ch,
        MAT_IRON, c_i_bot, c_i_top,
    )

    # 2. Matte alpine-red lower cabin hull (Z = 3.18..4.00 m)
    add_chamfered_prism_z(
        bm, uv, col, cx, cy, z_bot + 0.18, z_bot + 1.00,
        hx - 0.02, hy - 0.02, ch,
        hx, hy, ch,
        MAT_CABIN_RED, c_r_bot, c_r_mid,
    )

    # 3. Beveled alpine-gold waist belt-stripe + warm cream upper window-sill bevel!
    add_chamfered_prism_z(
        bm, uv, col, cx, cy, z_bot + 0.98, z_bot + 1.20,
        hx + 0.034, hy + 0.034, ch,
        hx + 0.034, hy + 0.034, ch,
        MAT_CABIN_GOLD, c_gd_b, c_gd_t,
    )
    add_chamfered_prism_z(
        bm, uv, col, cx, cy, z_bot + 1.19, z_bot + 1.27,
        hx + 0.028, hy + 0.028, ch,
        hx - 0.01, hy - 0.01, ch * 0.96,
        MAT_CABIN_CREAM, c_cr_b, c_cr_t,
    )

    # 4. Wraparound panoramic glazed upper cabin core (Z = 4.24..4.98 m, gentle inward tumblehome)
    add_chamfered_prism_z(
        bm, uv, col, cx, cy, z_bot + 1.24, z_bot + 1.98,
        hx - 0.04, hy - 0.04, ch * 0.95,
        hx - 0.11, hy - 0.11, ch * 0.88,
        MAT_GLASS, c_g_bot, c_g_top, glass_uv=True,
    )

    # 5. Beveled panoramic window mullions, bi-parting door frames & upper transom band!
    add_chamfered_prism_z(
        bm, uv, col, cx, cy, z_bot + 1.77, z_bot + 1.84,
        hx - 0.06, hy - 0.06, ch * 0.92,
        hx - 0.07, hy - 0.07, ch * 0.91,
        MAT_CABIN_CREAM, c_cr_b, c_cr_t,
    )
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            p0 = Vector((cx + sx * (hx - 0.13), cy + sy * (hy - 0.13), z_bot + 1.22))
            p1 = Vector((cx + sx * (hx - 0.20), cy + sy * (hy - 0.20), z_bot + 1.99))
            add_beam(bm, uv, col, p0, p1, 0.13, 0.13, MAT_CABIN_CREAM, c_cr_b, c_cr_t)
        for dy_d in (-0.34, 0.34):
            p0 = Vector((cx + sx * (hx - 0.025), cy + dy_d, z_bot + 1.22))
            p1 = Vector((cx + sx * (hx - 0.095), cy + dy_d, z_bot + 1.99))
            add_beam(bm, uv, col, p0, p1, 0.095, 0.095, MAT_CABIN_CREAM, c_cr_b, c_cr_t)
        # Central dark-iron sliding door seam
        add_beam(
            bm, uv, col,
            Vector((cx + sx * (hx - 0.01), cy, z_bot + 0.22)),
            Vector((cx + sx * (hx - 0.08), cy, z_bot + 1.98)),
            0.04, 0.04, MAT_IRON, c_i_bot, c_i_top,
        )
    for sy in (-1.0, 1.0):
        p0 = Vector((cx, cy + sy * (hy - 0.025), z_bot + 1.22))
        p1 = Vector((cx, cy + sy * (hy - 0.095), z_bot + 1.99))
        add_beam(bm, uv, col, p0, p1, 0.10, 0.10, MAT_CABIN_CREAM, c_cr_b, c_cr_t)

    # 6. Stepped cream & red retro cabin roof cap + Twin Aerodynamic Roof Vent Cowls!
    add_chamfered_prism_z(
        bm, uv, col, cx, cy, z_bot + 1.94, z_bot + 2.11,
        hx - 0.05, hy - 0.05, ch * 0.94,
        hx - 0.12, hy - 0.12, ch * 0.88,
        MAT_CABIN_CREAM, c_cr_b, c_cr_t,
    )
    add_chamfered_prism_z(
        bm, uv, col, cx, cy, z_bot + 2.09, z_bot + 2.24,
        hx - 0.13, hy - 0.13, ch * 0.88,
        hx - 0.36, hy - 0.40, ch * 0.70,
        MAT_CABIN_RED, c_r_mid, c_r_top,
    )
    for sy in (-1.0, 1.0):
        vy = cy + sy * 0.54
        add_tapered_box(
            bm, uv, col,
            cx - 0.26, cx + 0.26, vy - 0.18, vy + 0.18, z_bot + 2.20,
            cx - 0.19, cx + 0.19, vy - 0.12, vy + 0.12, z_bot + 2.38,
            MAT_CABIN_CREAM, c_cr_b, c_cr_t,
        )
        gy_v0 = vy + sy * 0.11 if sy > 0 else vy + sy * 0.21
        gy_v1 = vy + sy * 0.21 if sy > 0 else vy + sy * 0.11
        add_box(bm, uv, col, cx - 0.18, cx + 0.18, gy_v0, gy_v1, z_bot + 2.23, z_bot + 2.34, MAT_IRON, c_i_bot, c_i_top)

    # 7. Exterior Swiss Ski-Quiver Pockets (2 pairs embedded cleanly on ±X lower flanks) + Alpine Ski Tips!
    for sx in (-1.0, 1.0):
        qx = cx + sx * (hx + 0.065)
        for q_idx, dy_q in enumerate((-0.62, 0.62)):
            qy = cy + dy_q
            add_tapered_box(
                bm, uv, col,
                qx - 0.095, qx + 0.095, qy - 0.11, qy + 0.11, z_bot + 0.24,
                qx - 0.115, qx + 0.115, qy - 0.145, qy + 0.145, z_bot + 0.96,
                MAT_IRON, c_i_bot, c_i_top,
            )
            add_box(
                bm, uv, col,
                qx - 0.125, qx + 0.125, qy - 0.155, qy + 0.155, z_bot + 0.93, z_bot + 1.02,
                MAT_CABIN_GOLD, c_gd_b, c_gd_t,
            )
            if q_idx == 1:
                for y_off, smat in ((-0.045, MAT_CABIN_CREAM), (0.045, MAT_CABIN_GOLD)):
                    add_beam(
                        bm, uv, col,
                        Vector((qx, qy + y_off, z_bot + 0.94)),
                        Vector((qx + sx * 0.03, qy + y_off, z_bot + 1.54)),
                        0.034, 0.088, smat, c_cr_b, c_cr_t,
                    )
                    add_beam(
                        bm, uv, col,
                        Vector((qx + sx * 0.03, qy + y_off, z_bot + 1.52)),
                        Vector((qx + sx * 0.11, qy + y_off, z_bot + 1.66)),
                        0.030, 0.076, MAT_CABIN_RED, c_r_mid, c_r_top,
                    )

    # 8. Curved Swan-Neck Hanger Arm + Rail Trolley Rollers & Cable Grip Jaw!
    add_cylinder_z(bm, uv, col, cx, cy, z_bot + 2.20, z_bot + 2.46, 0.28, 0.16, 8, MAT_CABIN_GOLD, c_gd_b, c_gd_t)

    arm_pts = [
        Vector((cx, cy, z_bot + 2.42)),
        Vector((cx + 0.28, cy, z_bot + 2.98)),
        Vector((cx + 0.42, cy, z_bot + 3.60)),
        Vector((cx + 0.22, cy, 7.12)),
        Vector((cx, cy, 7.28)),
    ]
    for i in range(len(arm_pts) - 1):
        add_beam(
            bm, uv, col,
            arm_pts[i], arm_pts[i + 1],
            0.13, 0.16, MAT_IRON, c_i_bot, c_i_top,
            up_hint=Vector((0.0, 1.0, 0.0)),
        )

    # Overhead detachable rail trolley carriage & cable grip jaw engaged on the +X I-beam rail!
    add_box(bm, uv, col, cx - 0.16, cx + 0.16, cy - 0.46, cy + 0.46, 7.12, 7.46, MAT_IRON, c_i_bot, c_i_top)
    for dy_w in (-0.30, 0.30):
        add_tube_segment(
            bm, uv, col,
            Vector((cx - 0.19, cy + dy_w, 7.44)),
            Vector((cx + 0.19, cy + dy_w, 7.44)),
            0.115, 0.115, 6, MAT_IRON, c_i_bot, c_i_top,
        )
    # Detachable cable grip jaw clamping the haul cable + bold alpine-gold spring actuation lever!
    add_box(bm, uv, col, cx - 0.28, cx - 0.06, cy - 0.22, cy + 0.22, 7.06, 7.36, MAT_IRON, c_i_bot, c_i_top)
    add_beam(
        bm, uv, col,
        Vector((cx - 0.18, cy, 7.34)),
        Vector((cx - 0.44, cy, 7.66)),
        0.08, 0.08, MAT_CABIN_GOLD, c_gd_b, c_gd_t,
    )


def build_gondola_station(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    build_foundation_and_stone_base(bm, uv, col)
    build_timber_boarding_hall(bm, uv, col)
    build_decks_railings_and_stairs(bm, uv, col)
    build_alpine_roof(bm, uv, col)
    build_launch_gantry_and_bullwheel(bm, uv, col)
    build_hero_gondola_cabin(bm, uv, col)

    # IMPORTANT: NEVER call global bmesh.ops.recalc_face_normals(bm, faces=bm.faces)!
    # Every closed shell is already outward-wound directly.

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    for m in mats:
        mesh.materials.append(m)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    # Smooth shading by default with selective sharp creases via EDGE_SPLIT (~46 deg)
    edge_split = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    edge_split.use_edge_angle = True
    edge_split.split_angle = math.radians(46.0)
    edge_split.use_edge_sharp = True
    bpy.ops.object.modifier_apply(modifier=edge_split.name)

    return obj


# ---------------------------------------------------------------------------
# glTF export (with strict images[] & textures[] deduplication) & verification
# ---------------------------------------------------------------------------


def _remap_texture_indices(node, old_to_new: dict[int, int]) -> None:
    if isinstance(node, dict):
        for k, v in node.items():
            if k.endswith("Texture") and isinstance(v, dict) and "index" in v:
                if v["index"] in old_to_new:
                    v["index"] = old_to_new[v["index"]]
            else:
                _remap_texture_indices(v, old_to_new)
    elif isinstance(node, list):
        for item in node:
            _remap_texture_indices(item, old_to_new)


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

    # 1. Remap external URIs to ../textures/<shared>.png, delete any stray PNG in models/,
    #    and strictly deduplicate glTF images[].
    allowed_fnames = list(SHARED_TEXTURES.values())
    dedup_images: list[dict] = []
    uri_to_img_idx: dict[str, int] = {}
    old_img_to_new: dict[int, int] = {}

    for old_idx, img in enumerate(doc.get("images", [])):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        chosen = None
        for fname in allowed_fnames:
            stem = os.path.splitext(fname)[0].lower()
            if stem in raw:
                chosen = fname
                break
        if chosen is None:
            raise RuntimeError(
                f"Unrecognized exported image: name={img.get('name')} uri={old}"
            )
        uri = f"../textures/{chosen}"
        if uri not in uri_to_img_idx:
            uri_to_img_idx[uri] = len(dedup_images)
            dedup_images.append({"name": chosen, "uri": uri})
        old_img_to_new[old_idx] = uri_to_img_idx[uri]

    if "images" in doc:
        doc["images"] = dedup_images

    # 2. Remap textures[].source and strictly deduplicate glTF textures[]!
    dedup_textures: list[dict] = []
    key_to_tex_idx: dict[tuple, int] = {}
    old_tex_to_new: dict[int, int] = {}

    for old_tidx, tex in enumerate(doc.get("textures", [])):
        new_tex = dict(tex)
        if "source" in new_tex and new_tex["source"] in old_img_to_new:
            new_tex["source"] = old_img_to_new[new_tex["source"]]
        tkey = (new_tex.get("source"), new_tex.get("sampler"))
        if tkey not in key_to_tex_idx:
            key_to_tex_idx[tkey] = len(dedup_textures)
            dedup_textures.append(new_tex)
        old_tex_to_new[old_tidx] = key_to_tex_idx[tkey]

    if "textures" in doc:
        doc["textures"] = dedup_textures
    for mat in doc.get("materials", []):
        _remap_texture_indices(mat, old_tex_to_new)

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
            _tkey, thex = def_by_name[mname]
            if thex is not None:
                pbr["baseColorFactor"] = list(hex_lin_rgba(thex))
            else:
                pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        exts = mat.setdefault("extensions", {})
        exts["KHR_materials_specular"] = {"specularFactor": 0.0}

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
        return [
            struct.unpack_from("<3f", blob, start + i * stride)
            for i in range(acc["count"])
        ]
    if atype == "SCALAR" and ctype == 5123:
        stride = bv.get("byteStride") or 2
        return [
            struct.unpack_from("<H", blob, start + i * stride)[0]
            for i in range(acc["count"])
        ]
    if atype == "SCALAR" and ctype == 5125:
        stride = bv.get("byteStride") or 4
        return [
            struct.unpack_from("<I", blob, start + i * stride)[0]
            for i in range(acc["count"])
        ]
    if atype in ("VEC3", "VEC4") and ctype == 5123:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 2)
        return [
            tuple(
                v / 65535.0
                for v in struct.unpack_from(f"<{comps}H", blob, start + i * stride)
            )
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
    images = doc.get("images", [])
    uris = [img.get("uri", "") for img in images]
    assert len(uris) == len(set(uris)), f"duplicate glTF images[]: {uris}"
    for u in uris:
        assert u in allowed_uris, f"unexpected image URI: {u}"
        disk = os.path.normpath(os.path.join(MODELS_DIR, u))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"

    textures = doc.get("textures", [])
    tex_keys = [(t.get("source"), t.get("sampler")) for t in textures]
    assert len(tex_keys) == len(set(tex_keys)), f"duplicate glTF textures[]: {tex_keys}"

    for fname in os.listdir(MODELS_DIR):
        assert not (fname.startswith(ASSET_ID) and fname.endswith(".png")), (
            f"stray texture in models/: {fname}"
        )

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
    max_r_xz = 0.0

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
                navg = (
                    n0[0] + n1[0] + n2[0],
                    n0[1] + n1[1] + n2[1],
                    n0[2] + n1[2] + n2[2],
                )
                if fn[0] * navg[0] + fn[1] * navg[1] + fn[2] * navg[2] < 0.0:
                    normal_mismatches += 1
                all_tris.append((p0, p1, p2))
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
                max_r_xz = max(max_r_xz, math.hypot(p[0], p[2]))
            cols = _read_accessor(doc, blob, attrs["COLOR_0"])
            for c in cols:
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, (
        f"triangle normal/winding mismatches: {normal_mismatches}"
    )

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

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "height_above_ground": mx[1],
        "footprint_radius": max_r_xz,
        "tris": total_tris,
        "closed_shells": closed_shells,
        "open_shells": open_shells,
        "inverted_shells": inverted_shells,
        "normal_mismatches": normal_mismatches,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(doc.get("materials", [])),
        "images_count": len(images),
        "textures_count": len(textures),
        "textures": sorted(uris),
    }


# ---------------------------------------------------------------------------
# Final 4-panel Cycles preview (24 samples, 640x400 -> 1280x800)
# ---------------------------------------------------------------------------


def _make_simple_mat(
    name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0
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
    canvas[h - 2 : h + 2, :, :3] = 0.07
    canvas[:, w - 2 : w + 2, :3] = 0.07

    out_img = bpy.data.images.new("_gondola_final_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def render_final_preview(obj: bpy.types.Object) -> str:
    """Final 4-panel Cycles preview (24 samples, 640x400 each -> 1280x800)."""
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)

    obj.hide_render = False
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)

    created = []
    # Opaque alpine snow summit ground plane at Z = 0.0 for Panels 0-2
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.5, 0.0))
    snow_ground = bpy.context.active_object
    snow_ground.scale = (60.0, 60.0, 1.0)
    snow_ground.data.materials.append(
        _make_simple_mat("AlpineSnowGround", hex_lin_rgba(0xDCE4EC), alpha=1.0)
    )
    created.append(snow_ground)

    # Genuine 35-degree snowy alpine slope for Panel 3:
    # Top surface passes through (0, 0, 0) and descends downhill toward -X so the
    # -X boarding terrace, exterior stairs, and descending granite sub-stairs face downhill!
    theta = -math.radians(35.0)
    slab_h = 8.0
    bpy.ops.mesh.primitive_cube_add(
        size=1.0,
        location=(
            -(slab_h * 0.5) * math.sin(theta),
            0.0,
            -(slab_h * 0.5) * math.cos(theta),
        ),
    )
    slope35 = bpy.context.active_object
    slope35.scale = (48.0, 48.0, slab_h)
    slope35.rotation_euler = (0.0, theta, 0.0)
    slope35.data.materials.append(
        _make_simple_mat("AlpineSnowSlope35", hex_lin_rgba(0xD2DDE8), alpha=1.0)
    )
    slope35.hide_render = True
    created.append(slope35)

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.05

    world = scene.world or bpy.data.worlds.new("GondolaFinalWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_lin_rgba(0x7FA8C4)
        bg.inputs[1].default_value = 0.85

    sun_d = bpy.data.lights.new("AlpineSun", type="SUN")
    sun_d.energy = 3.2
    sun_d.color = (1.0, 0.96, 0.89)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("AlpineSun", sun_d)
    bpy.context.collection.objects.link(sun_o)

    fill_d = bpy.data.lights.new("SkyFill", type="SUN")
    fill_d.energy = 1.2
    fill_d.color = (0.76, 0.88, 1.0)
    fill_o = bpy.data.objects.new("SkyFill", fill_d)
    bpy.context.collection.objects.link(fill_o)

    cam_d = bpy.data.cameras.new("FinalCam")
    cam_o = bpy.data.objects.new("FinalCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    cam_o.data.type = "PERSP"
    cam_o.data.clip_start = 0.1
    cam_o.data.clip_end = 250.0
    scene.camera = cam_o

    pw, ph = 640, 400
    scene.render.resolution_x = pw
    scene.render.resolution_y = ph
    tmp_paths = [os.path.join(PREVIEW_DIR, f"_tmp_gondola_final_{i}.png") for i in range(4)]

    # 4 views: (cam_loc, target, lens_mm, sun_dir, fill_dir, is_slope35)
    # 0 (Top-Left):     Front-left 3/4 launch bay + -X boarding terrace & sunlit signboard
    # 1 (Top-Right):    Close-up looking cleanly up at grooved 16-sided bullwheel, sheaves, grip jaw & full cabin
    # 2 (Bottom-Left):  Rear 3/4 (gable framing, shutters, stairs, service door on flat ground)
    # 3 (Bottom-Right): 35-deg snowy slope grounding check (boarding terrace & sub-stairs facing downhill!)
    views = [
        (
            Vector((-15.8, 18.0, 9.0)),
            Vector((0.2, 0.8, 5.2)),
            36.0,
            Vector((-0.42, -0.58, -0.69)),
            Vector((0.55, 0.50, -0.65)),
            False,
        ),
        (
            Vector((9.2, 13.8, 4.7)),
            Vector((0.85, 5.10, 5.95)),
            38.0,
            Vector((-0.55, -0.50, -0.66)),
            Vector((0.45, 0.55, -0.70)),
            False,
        ),
        (
            Vector((-15.6, -18.8, 9.2)),
            Vector((-0.2, -0.7, 4.9)),
            36.0,
            Vector((0.46, 0.56, -0.68)),
            Vector((-0.52, -0.45, -0.72)),
            False,
        ),
        (
            Vector((-20.2, -20.4, 5.8)),
            Vector((-0.7, -1.6, 3.8)),
            33.0,
            Vector((0.48, 0.54, -0.69)),
            Vector((-0.55, -0.42, -0.72)),
            True,
        ),
    ]

    for idx, (loc, tgt, lens, sdir, fdir, is_slope) in enumerate(views):
        snow_ground.hide_render = is_slope
        slope35.hide_render = not is_slope
        cam_o.data.lens = lens
        sun_o.rotation_euler = sdir.normalized().to_track_quat("-Z", "Y").to_euler()
        fill_o.rotation_euler = fdir.normalized().to_track_quat("-Z", "Y").to_euler()
        _aim_camera(cam_o, loc, tgt)
        scene.render.filepath = tmp_paths[idx]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)
        print(f"rendered panel {idx}: {tmp_paths[idx]}")

    _stitch_2x2(tmp_paths, out_path)
    for p in tmp_paths:
        if os.path.isfile(p):
            os.remove(p)
    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_paths = verify_shared_textures()
    mats = make_materials(tex_paths)
    obj = build_gondola_station(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_gondola_station Pass 2 (Final Polish) Summary ===")
    print(f"glTF:             {gltf_path}")
    print(f"Preview:          {preview_path}")
    print(f"Images/Textures:  {stats['images_count']} images, {stats['textures_count']} textures (deduplicated)")
    print(f"Texture URIs:     {', '.join(stats['textures'])}")
    print("Facing:           Blender +Y -> glTF -Z (open launch bay faces +Y / glTF -Z)")
    print(f"AABB min (glTF):  X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m")
    print(f"AABB max (glTF):  X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m")
    print(
        f"Size (glTF):      W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m "
        f"(above ground={stats['height_above_ground']:.3f} m), L(Z)={sz[2]:.3f} m"
    )
    print(f"Footprint radius: {stats['footprint_radius']:.3f} m")
    print(f"Buried depth:     glTF Y = {mn[1]:.3f} m (sub-stairs down to {SUB_STAIR_Z0:.2f} m)")
    print(f"Triangles:        {stats['tris']} (target 3,800..4,800)")
    print(
        f"Shells:           closed={stats['closed_shells']}, open={stats['open_shells']}, "
        f"inverted={stats['inverted_shells']}, normal_mismatches={stats['normal_mismatches']}"
    )
    print(
        f"Materials:        {stats['materials']} "
        "(OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)"
    )
    print(
        f"COLOR_0 linear:   [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}] (>= 0.27)"
    )
    print("PP_GONDOLA_STATION_FINAL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
