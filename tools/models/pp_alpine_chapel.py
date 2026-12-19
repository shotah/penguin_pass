# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (High-Detail Polish) for `pp_alpine_chapel` — High-Altitude Alpine Mountain Chapel.

Poetic, unmistakable high-mountain sightline landmark perched on an alpine rock/snow
outcrop overlooking Penguin Pass's Act 3 upper switchbacks (classic Dolomites
Santa Maddalena / Swiss Col chapel silhouette).

Visual style: Stylized Graphic Travel-Poster (`docs/art-direction.md`,
`docs/blender-assets.md`, `docs/alpine-village.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Entrance porch & stone entry steps face Blender `+Y` (exports to glTF `-Z`).
- 3-sided polygonal apse sits at the rear (`-Y`, glTF `+Z`).
- Footprint: ~7.0 m wide (X) x ~9.6 m long (Y), ~13.8 m tall to iron finial tip.
- Buried battered granite mountain-outcrop plinth extends solidly down to
  Blender Z = -2.50 m (closed bottom cap) so it seats cleanly on 35 deg cliffside
  slopes with zero floating edges (`origin_at_base: false`, `lift_m: 0.0`).
- Reuses ONLY the 6 existing read-only shared textures in
  `godot/assets/penguin-pass/textures/` (zero new PNGs, zero duplicates in `models/`).
- Outward winding enforced per closed shell (never calls global
  `bmesh.ops.recalc_face_normals`), verified for 0 inverted closed shells on glTF.
- Default smooth shading (`face.smooth = True`) + selective 46 deg EDGE_SPLIT,
  smooth linear COLOR_0 >= 0.27, zero COLOR_1, OPAQUE matte PBR
  (`roughnessFactor = 0.96`, `metallicFactor = 0.0`, `specularFactor = 0.0`,
  `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_alpine_chapel.py"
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

ASSET_ID = "pp_alpine_chapel"
FOOT_Z0 = -2.50   # Deep battered granite footing so even a full 35 deg cliffside cross-slope has zero gap!
PLINTH_Z1 = 1.10

# Shared textures — LOAD READ-ONLY (do NOT create or overwrite PNGs!)
SHARED_TEXTURES = {
    "plaster": "mat_alpine_plaster.png",
    "stone": "mat_alpine_stone.png",
    "wood": "mat_alpine_wood.png",
    "roof": "mat_alpine_roof_slate.png",
    "copper": "town_hall_copper.png",
    "glass": "lookout_tower_glass.png",
}

# (material_name, shared_tex_key, base_color_factor_srgb_hex_or_None)
MATERIAL_DEFS = [
    ("Chapel_Plaster", "plaster", None),
    ("Chapel_Stone", "stone", None),
    ("Chapel_Wood", "wood", None),
    ("Chapel_Roof", "roof", None),
    ("Chapel_Copper", "copper", None),
    ("Chapel_Glass", "glass", 0xFFE6A8),     # warm golden sunlit lancet glow
    ("Chapel_Iron", "plaster", 0x455368),    # matte alpine forged iron (sRGB luma >= 0.24)
    ("Chapel_Bronze", "plaster", 0xDFB15A),  # warm matte bell bronze & finial orb
    ("Chapel_Snow", "plaster", 0xE6F2FF),    # crisp cool matte alpine snow accent
]

MAT_PLASTER = 0
MAT_STONE = 1
MAT_WOOD = 2
MAT_ROOF = 3
MAT_COPPER = 4
MAT_GLASS = 5
MAT_IRON = 6
MAT_BRONZE = 7
MAT_SNOW = 8


# ---------------------------------------------------------------------------
# Colour utilities (sRGB <-> Linear)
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
    """Safe sRGB vertex colour kept >= 0.66 sRGB (linear >= 0.39, well above 0.27 floor)."""
    v = max(0.66, min(1.0, v))
    return (
        clamp01(v - cool * 0.038 + warm * 0.025),
        clamp01(v - cool * 0.012 + warm * 0.012),
        clamp01(v + cool * 0.034 - warm * 0.020),
        1.0,
    )


# ---------------------------------------------------------------------------
# Materials (read-only shared textures, OPAQUE matte PBR)
# ---------------------------------------------------------------------------


def make_materials() -> list[bpy.types.Material]:
    images: dict[str, bpy.types.Image] = {}
    for key, fname in SHARED_TEXTURES.items():
        path = os.path.join(TEX_DIR, fname)
        assert os.path.isfile(path), f"Missing required shared texture: {path}"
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
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0

        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = images[tkey]

        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "COLOR_0"

        mix_ao = nt.nodes.new("ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0

        if tint_hex is not None:
            mix_tint = nt.nodes.new("ShaderNodeMix")
            mix_tint.data_type = "RGBA"
            mix_tint.blend_type = "MULTIPLY"
            mix_tint.inputs["Factor"].default_value = 1.0
            mix_tint.inputs["B"].default_value = hex_lin_rgba(tint_hex)
            nt.links.new(tex.outputs["Color"], mix_tint.inputs["A"])
            nt.links.new(mix_tint.outputs["Result"], mix_ao.inputs["A"])
        else:
            nt.links.new(tex.outputs["Color"], mix_ao.inputs["A"])

        nt.links.new(vcol.outputs["Color"], mix_ao.inputs["B"])
        nt.links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# Outward-wound closed-shell BMesh builders
# ---------------------------------------------------------------------------


def _ensure_shell_outward(faces: list[bmesh.types.BMFace]) -> None:
    """Verify positive signed volume on a single closed solid shell; flip ONLY if negative."""
    vol6 = 0.0
    for f in faces:
        verts = f.verts
        if len(verts) < 3:
            continue
        p0 = verts[0].co
        for k in range(1, len(verts) - 1):
            vol6 += p0.dot(verts[k].co.cross(verts[k + 1].co))
    if vol6 < 0.0:
        for f in faces:
            f.normal_flip()
    for f in faces:
        f.normal_update()


def _world_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_STONE:
        su, sv = 1.0 / 1.92, 1.0 / 1.20
    elif mat_idx == MAT_WOOD:
        su, sv = 0.65, 0.55
    elif mat_idx == MAT_ROOF:
        su, sv = 0.48, 0.48
    elif mat_idx == MAT_COPPER:
        su, sv = 0.55, 0.45
    else:
        su, sv = 0.35, 0.35

    if az >= ax and az >= ay:
        return (p.x * su, p.y * sv)
    if ax >= ay:
        return (p.y * su, p.z * sv)
    return (p.x * su, p.z * sv)


def _shade_col(
    p: Vector,
    n: Vector,
    z_lo: float,
    z_hi: float,
    ao_min: float,
    ao_max: float,
    cool: float = 0.0,
    warm: float = 0.0,
) -> tuple[float, float, float, float]:
    span = max(0.05, z_hi - z_lo)
    t = clamp01((p.z - z_lo) / span)
    v = ao_min + (ao_max - ao_min) * (0.30 + 0.70 * t)
    if n.z < -0.35:
        v = max(0.68, v - 0.10)
        cool += 0.35
    elif n.z > 0.45:
        v = min(1.0, v + 0.03)
    return ao_col(v, cool=cool, warm=warm)


def _build_closed_shell(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts_co: list[Vector],
    face_specs: list[tuple[list[int], int, list[tuple[float, float]] | None]],
    ao_min: float = 0.76,
    ao_max: float = 0.99,
    z_lo: float = 0.0,
    z_hi: float = 10.0,
    cool: float = 0.0,
    warm: float = 0.0,
) -> list[bmesh.types.BMFace]:
    """Create a watertight closed solid shell with shared vertices, outward winding, smooth shading."""
    bverts = [bm.verts.new(co) for co in verts_co]
    faces: list[bmesh.types.BMFace] = []
    face_meta = []
    for idxs, mat_idx, exp_uvs in face_specs:
        f = bm.faces.new([bverts[i] for i in idxs])
        f.material_index = mat_idx
        f.smooth = True
        faces.append(f)
        face_meta.append((mat_idx, exp_uvs, idxs))

    _ensure_shell_outward(faces)

    for f, (mat_idx, exp_uvs, orig_idxs) in zip(faces, face_meta):
        n = f.normal
        uv_by_v = None
        if exp_uvs is not None:
            uv_by_v = {bverts[vi]: uv_pt for vi, uv_pt in zip(orig_idxs, exp_uvs)}
        for loop in f.loops:
            p = loop.vert.co
            if uv_by_v is not None:
                loop[uv_layer].uv = uv_by_v[loop.vert]
            else:
                loop[uv_layer].uv = _world_uv(p, n, mat_idx)
            loop[col_layer] = _shade_col(p, n, z_lo, z_hi, ao_min, ao_max, cool=cool, warm=warm)
    return faces


def add_box(
    bm,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    ao_min: float = 0.78,
    ao_max: float = 0.99,
    cool: float = 0.0,
    warm: float = 0.0,
) -> None:
    assert x0 < x1 and y0 < y1 and z0 < z1, f"invalid box: {x0},{x1} {y0},{y1} {z0},{z1}"
    co = [
        Vector((x0, y0, z0)),
        Vector((x1, y0, z0)),
        Vector((x1, y1, z0)),
        Vector((x0, y1, z0)),
        Vector((x0, y0, z1)),
        Vector((x1, y0, z1)),
        Vector((x1, y1, z1)),
        Vector((x0, y1, z1)),
    ]
    specs = [
        ([0, 3, 2, 1], mat_idx, None),
        ([4, 5, 6, 7], mat_idx, None),
        ([0, 1, 5, 4], mat_idx, None),
        ([2, 3, 7, 6], mat_idx, None),
        ([3, 0, 4, 7], mat_idx, None),
        ([1, 2, 6, 5], mat_idx, None),
    ]
    _build_closed_shell(bm, uv_layer, col_layer, co, specs, ao_min, ao_max, z0, z1, cool, warm)


def add_chamfered_block(
    bm,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    bevel_xy: float,
    bevel_z: float,
    mat_idx: int,
    ao_min: float = 0.78,
    ao_max: float = 0.99,
    cool: float = 0.06,
) -> None:
    """Closed dressed-granite block with crisp sunlit top chamfer bevel lip (20 tris)."""
    assert x1 - x0 > 2.0 * bevel_xy and y1 - y0 > 2.0 * bevel_xy and z1 - z0 > bevel_z + 1e-4
    rings = [
        (z0, x0, x1, y0, y1),
        (z1 - bevel_z, x0, x1, y0, y1),
        (z1, x0 + bevel_xy, x1 - bevel_xy, y0 + bevel_xy, y1 - bevel_xy),
    ]
    co: list[Vector] = []
    for z, ax0, ax1, ay0, ay1 in rings:
        co += [
            Vector((ax0, ay0, z)),
            Vector((ax1, ay0, z)),
            Vector((ax1, ay1, z)),
            Vector((ax0, ay1, z)),
        ]
    specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        ([0, 3, 2, 1], mat_idx, None),    # bottom cap
        ([8, 9, 10, 11], mat_idx, None),  # top chamfer cap
    ]
    for r in range(2):
        b0 = r * 4
        b1 = (r + 1) * 4
        for i in range(4):
            j = (i + 1) % 4
            specs.append(([b0 + i, b0 + j, b1 + j, b1 + i], mat_idx, None))
    _build_closed_shell(bm, uv_layer, col_layer, co, specs, ao_min, ao_max, z0, z1, cool=cool)


def add_triangular_bar(
    bm,
    uv_layer,
    col_layer,
    a: Vector,
    b: Vector,
    radius: float,
    mat_idx: int,
    ao_min: float = 0.78,
    ao_max: float = 0.94,
    up_hint: Vector | None = None,
) -> None:
    """Closed 3-sided prism bar (8 tris) for crisp window mullions and diamond leading muntins."""
    axis = b - a
    length = axis.length
    if length < 1e-5:
        return
    fwd = axis / length
    if up_hint is not None and abs(fwd.dot(up_hint.normalized())) < 0.95:
        ref = up_hint.normalized()
    else:
        ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    right = fwd.cross(ref).normalized()
    up = right.cross(fwd).normalized()

    def ring(p: Vector) -> list[Vector]:
        return [
            p + up * radius,
            p - right * (radius * 0.92) - up * (radius * 0.55),
            p + right * (radius * 0.92) - up * (radius * 0.55),
        ]

    co = ring(a) + ring(b)
    specs = [
        ([0, 2, 1], mat_idx, None),
        ([3, 4, 5], mat_idx, None),
        ([0, 1, 4, 3], mat_idx, None),
        ([1, 2, 5, 4], mat_idx, None),
        ([2, 0, 3, 5], mat_idx, None),
    ]
    z_lo = min(v.z for v in co)
    z_hi = max(v.z for v in co)
    _build_closed_shell(bm, uv_layer, col_layer, co, specs, ao_min, ao_max, z_lo, z_hi)


def add_frustum_xy(
    bm,
    uv_layer,
    col_layer,
    bot_poly: list[tuple[float, float]],
    top_poly: list[tuple[float, float]],
    z0: float,
    z1: float,
    mat_idx: int,
    ao_min: float = 0.74,
    ao_max: float = 0.97,
    cool: float = 0.08,
    warm: float = 0.0,
) -> None:
    n = len(bot_poly)
    assert n == len(top_poly) and n >= 3 and z1 > z0
    co = [Vector((x, y, z0)) for x, y in bot_poly] + [Vector((x, y, z1)) for x, y in top_poly]
    specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        (list(range(n - 1, -1, -1)), mat_idx, None),
        (list(range(n, 2 * n)), mat_idx, None),
    ]
    for i in range(n):
        j = (i + 1) % n
        specs.append(([i, j, n + j, n + i], mat_idx, None))
    _build_closed_shell(bm, uv_layer, col_layer, co, specs, ao_min, ao_max, z0, z1, cool, warm)


def add_rect_frustum(
    bm,
    uv_layer,
    col_layer,
    bx0: float,
    bx1: float,
    by0: float,
    by1: float,
    tx0: float,
    tx1: float,
    ty0: float,
    ty1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    ao_min: float = 0.74,
    ao_max: float = 0.97,
    cool: float = 0.08,
    warm: float = 0.0,
) -> None:
    add_frustum_xy(
        bm,
        uv_layer,
        col_layer,
        [(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)],
        [(tx0, ty0), (tx1, ty0), (tx1, ty1), (tx0, ty1)],
        z0,
        z1,
        mat_idx,
        ao_min,
        ao_max,
        cool,
        warm,
    )


def add_extruded_xz_profile(
    bm,
    uv_layer,
    col_layer,
    profile_xz: list[tuple[float, float]],
    y0: float,
    y1: float,
    mat_idx: int,
    ao_min: float = 0.86,
    ao_max: float = 1.00,
    cool: float = 0.0,
    warm: float = 0.0,
) -> None:
    """Closed extruded prism from a 2D (x, z) profile along Y=[y0, y1]."""
    n = len(profile_xz)
    assert n >= 3 and y1 > y0
    co = [Vector((x, y0, z)) for x, z in profile_xz] + [Vector((x, y1, z)) for x, z in profile_xz]
    specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        (list(range(n)), mat_idx, None),
        (list(range(2 * n - 1, n - 1, -1)), mat_idx, None),
    ]
    for i in range(n):
        j = (i + 1) % n
        specs.append(([i, n + i, n + j, j], mat_idx, None))
    z_lo = min(z for _, z in profile_xz)
    z_hi = max(z for _, z in profile_xz)
    _build_closed_shell(bm, uv_layer, col_layer, co, specs, ao_min, ao_max, z_lo, z_hi, cool, warm)


def add_extruded_yz_profile(
    bm,
    uv_layer,
    col_layer,
    profile_yz: list[tuple[float, float]],
    x0: float,
    x1: float,
    mat_idx: int,
    ao_min: float = 0.78,
    ao_max: float = 0.98,
    cool: float = 0.0,
    warm: float = 0.0,
) -> None:
    """Closed extruded prism from a 2D (y, z) profile along X=[x0, x1]."""
    n = len(profile_yz)
    assert n >= 3 and x1 > x0
    co = [Vector((x0, y, z)) for y, z in profile_yz] + [Vector((x1, y, z)) for y, z in profile_yz]
    specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        (list(range(n)), mat_idx, None),
        (list(range(2 * n - 1, n - 1, -1)), mat_idx, None),
    ]
    for i in range(n):
        j = (i + 1) % n
        specs.append(([i, n + i, n + j, j], mat_idx, None))
    z_lo = min(z for _, z in profile_yz)
    z_hi = max(z for _, z in profile_yz)
    _build_closed_shell(bm, uv_layer, col_layer, co, specs, ao_min, ao_max, z_lo, z_hi, cool, warm)


def add_oriented_beam(
    bm,
    uv_layer,
    col_layer,
    a: Vector,
    b: Vector,
    half_w: float,
    half_h: float,
    mat_idx: int,
    ao_min: float = 0.78,
    ao_max: float = 0.96,
    up_hint: Vector | None = None,
) -> None:
    """Closed rectangular timber/stone/iron beam from `a` to `b`."""
    axis = b - a
    length = axis.length
    if length < 1e-5:
        return
    fwd = axis / length
    if up_hint is not None and abs(fwd.dot(up_hint.normalized())) < 0.95:
        ref = up_hint.normalized()
    else:
        ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    right = fwd.cross(ref).normalized()
    up = right.cross(fwd).normalized()

    def ring(p: Vector) -> list[Vector]:
        return [
            p - right * half_w - up * half_h,
            p + right * half_w - up * half_h,
            p + right * half_w + up * half_h,
            p - right * half_w + up * half_h,
        ]

    co = ring(a) + ring(b)
    v_len = length * 0.55
    u_w = max(0.18, half_w * 1.4)
    specs = [
        ([0, 3, 2, 1], mat_idx, [(0.0, 0.0), (u_w, 0.0), (u_w, u_w), (0.0, u_w)]),
        ([4, 5, 6, 7], mat_idx, [(0.0, 0.0), (u_w, 0.0), (u_w, u_w), (0.0, u_w)]),
        ([0, 1, 5, 4], mat_idx, [(0.0, 0.0), (u_w, 0.0), (u_w, v_len), (0.0, v_len)]),
        ([1, 2, 6, 5], mat_idx, [(0.0, 0.0), (u_w, 0.0), (u_w, v_len), (0.0, v_len)]),
        ([2, 3, 7, 6], mat_idx, [(0.0, 0.0), (u_w, 0.0), (u_w, v_len), (0.0, v_len)]),
        ([3, 0, 4, 7], mat_idx, [(0.0, 0.0), (u_w, 0.0), (u_w, v_len), (0.0, v_len)]),
    ]
    z_lo = min(v.z for v in co)
    z_hi = max(v.z for v in co)
    _build_closed_shell(bm, uv_layer, col_layer, co, specs, ao_min, ao_max, z_lo, z_hi)


def add_revolved_shell(
    bm,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    profile: list[tuple[float, float]],
    segs: int,
    mat_idx: int,
    ao_min: float = 0.78,
    ao_max: float = 1.00,
    u_tiles: float = 2.0,
    v_scale: float = 0.55,
    cool: float = 0.0,
    warm: float = 0.0,
) -> None:
    """Closed smooth revolved solid from [(z, r), ...] with clean cylindrical UVs."""
    assert len(profile) >= 2 and segs >= 4
    co: list[Vector] = []
    arc_v = [0.0]
    for k in range(1, len(profile)):
        dz = profile[k][0] - profile[k - 1][0]
        dr = profile[k][1] - profile[k - 1][1]
        arc_v.append(arc_v[-1] + math.hypot(dz, dr) * v_scale)

    for z, r in profile:
        r_safe = max(0.012, r)
        for i in range(segs):
            th = (i + 0.5) * math.tau / segs
            co.append(Vector((cx + r_safe * math.cos(th), cy + r_safe * math.sin(th), z)))

    specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        (list(range(segs - 1, -1, -1)), mat_idx, None),
        (list(range((len(profile) - 1) * segs, len(profile) * segs)), mat_idx, None),
    ]
    for k in range(len(profile) - 1):
        b0 = k * segs
        b1 = (k + 1) * segs
        v0 = arc_v[k]
        v1 = arc_v[k + 1]
        for i in range(segs):
            j = (i + 1) % segs
            u0 = (i / segs) * u_tiles
            u1 = ((i + 1) / segs) * u_tiles
            specs.append(([b0 + i, b0 + j, b1 + j, b1 + i], mat_idx, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]))

    z_lo = min(z for z, _ in profile)
    z_hi = max(z for z, _ in profile)
    _build_closed_shell(bm, uv_layer, col_layer, co, specs, ao_min, ao_max, z_lo, z_hi, cool, warm)


def add_lofted_ribbon(
    bm,
    uv_layer,
    col_layer,
    sections: list[list[Vector]],
    mat_idx: int,
    ao_min: float = 0.86,
    ao_max: float = 1.00,
    cool: float = 0.45,
) -> None:
    """Closed smooth lofted solid connecting matching polygonal cross-sections (used for sculpted snow drifts!)."""
    n_sec = len(sections)
    m = len(sections[0])
    assert n_sec >= 2 and m >= 3
    co = [p for sec in sections for p in sec]
    specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        (list(range(m - 1, -1, -1)), mat_idx, None),
        (list(range((n_sec - 1) * m, n_sec * m)), mat_idx, None),
    ]
    for s in range(n_sec - 1):
        b0 = s * m
        b1 = (s + 1) * m
        for i in range(m):
            j = (i + 1) % m
            specs.append(([b0 + i, b0 + j, b1 + j, b1 + i], mat_idx, None))
    z_lo = min(v.z for v in co)
    z_hi = max(v.z for v in co)
    _build_closed_shell(bm, uv_layer, col_layer, co, specs, ao_min, ao_max, z_lo, z_hi, cool=cool)


def add_pitched_roof_slab(
    bm,
    uv_layer,
    col_layer,
    side_sign: float,
    x_eave: float,
    z_eave_top: float,
    z_ridge_top: float,
    y0: float,
    y1: float,
    slab_dz: float,
    roof_mat: int,
    trim_mat: int,
) -> None:
    """Closed roof slope slab for side_sign in (-1.0, +1.0) with true ridge/slope shingle UVs."""
    xr = 0.0
    xe = side_sign * x_eave
    zt_r, zb_r = z_ridge_top, z_ridge_top - slab_dz
    zt_e, zb_e = z_eave_top, z_eave_top - slab_dz

    slope_len = math.hypot(x_eave, z_ridge_top - z_eave_top)
    u0, u1 = y0 * 0.48, y1 * 0.48
    v0, v1 = 0.0, slope_len * 0.56

    co = [
        Vector((xr, y0, zt_r)),
        Vector((xe, y0, zt_e)),
        Vector((xe, y1, zt_e)),
        Vector((xr, y1, zt_r)),
        Vector((xr, y0, zb_r)),
        Vector((xe, y0, zb_e)),
        Vector((xe, y1, zb_e)),
        Vector((xr, y1, zb_r)),
    ]
    specs = [
        ([0, 1, 2, 3], roof_mat, [(u0, v1), (u0, v0), (u1, v0), (u1, v1)]),
        ([4, 7, 6, 5], trim_mat, None),
        ([1, 5, 6, 2], trim_mat, None),
        ([0, 4, 5, 1], trim_mat, None),
        ([3, 2, 6, 7], trim_mat, None),
        ([0, 3, 7, 4], trim_mat, None),
    ]
    _build_closed_shell(
        bm, uv_layer, col_layer, co, specs,
        ao_min=0.76, ao_max=1.00, z_lo=zb_e, z_hi=zt_r,
    )


def add_scalloped_bargeboard(
    bm,
    uv_layer,
    col_layer,
    y_center: float,
    x_eave: float,
    z_eave_bot: float,
    z_ridge_bot: float,
    tooth_count: int,
    drop_h: float,
    board_thick: float,
) -> None:
    """Carved scalloped alpine oak vergeboard trim built from strictly convex quads (zero concave n-gons!)."""
    y0, y1 = y_center - board_thick * 0.5, y_center + board_thick * 0.5
    for s in (-1.0, 1.0):
        # Continuous strictly convex scalloped strip: 2*tooth_count convex vertical-ish quad slices along the rake
        n_steps = tooth_count * 2
        top_pts: list[tuple[float, float]] = []
        bot_pts: list[tuple[float, float]] = []
        for k in range(n_steps + 1):
            frac = k / n_steps
            px = s * x_eave * frac
            z_base = z_ridge_bot + (z_eave_bot - z_ridge_bot) * frac
            depth = drop_h if (k % 2 == 1) else drop_h * 0.44
            top_pts.append((px, z_base + 0.05))
            bot_pts.append((px, z_base - depth))
        m = n_steps + 1
        # Vertices: 0..m-1 top_y0, m..2m-1 bot_y0, 2m..3m-1 top_y1, 3m..4m-1 bot_y1
        co = (
            [Vector((x, y0, z)) for x, z in top_pts]
            + [Vector((x, y0, z)) for x, z in bot_pts]
            + [Vector((x, y1, z)) for x, z in top_pts]
            + [Vector((x, y1, z)) for x, z in bot_pts]
        )
        specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = []
        for k in range(n_steps):
            t0, t1 = k, k + 1
            b0, b1 = m + k, m + k + 1
            T0, T1 = 2 * m + k, 2 * m + k + 1
            B0, B1 = 3 * m + k, 3 * m + k + 1
            specs.append(([t0, t1, b1, b0], MAT_WOOD, None))  # -Y face
            specs.append(([T0, B0, B1, T1], MAT_WOOD, None))  # +Y face
            specs.append(([t0, T0, T1, t1], MAT_WOOD, None))  # top rake edge
            specs.append(([b0, b1, B1, B0], MAT_WOOD, None))  # scalloped bottom edge
        # End caps at ridge (k=0) and eave (k=n_steps)
        specs.append(([0, m, 3 * m, 2 * m], MAT_WOOD, None))
        specs.append(([n_steps, 2 * m + n_steps, 3 * m + n_steps, m + n_steps], MAT_WOOD, None))
        z_lo = min(z for _, z in bot_pts)
        z_hi = max(z for _, z in top_pts)
        _build_closed_shell(bm, uv_layer, col_layer, co, specs, ao_min=0.74, ao_max=0.94, z_lo=z_lo, z_hi=z_hi)


def add_curved_knee_brace(
    bm,
    uv_layer,
    col_layer,
    corner_pt: Vector,
    horiz_dir: Vector,
    span_h: float,
    span_v: float,
    thick: float,
    mat_idx: int,
) -> None:
    """Carved concave-arch alpine timber knee brace built from strictly convex quad segments."""
    hd = horiz_dir.normalized()
    up = Vector((0.0, 0.0, 1.0))
    side = hd.cross(up).normalized()
    half_t = thick * 0.5
    # 3 convex quad ribs fanning from the outer corner (0, 0) to the curved inner arch!
    arch_pts = [
        (0.0, -span_v),
        (0.11, -span_v),
        (span_h * 0.34, -span_v * 0.62),
        (span_h * 0.62, -span_v * 0.32),
        (span_h, -0.10),
        (span_h, 0.0),
    ]
    # Center vertex 0 is corner_pt; 1..6 are arch_pts on -side; 7..13 on +side
    m = len(arch_pts)
    co = (
        [corner_pt - side * half_t]
        + [corner_pt + hd * u + up * v - side * half_t for u, v in arch_pts]
        + [corner_pt + side * half_t]
        + [corner_pt + hd * u + up * v + side * half_t for u, v in arch_pts]
    )
    off = m + 1
    specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = []
    for k in range(m - 1):
        a, b = 1 + k, 2 + k
        A, B = off + 1 + k, off + 2 + k
        specs.append(([0, a, b], mat_idx, None))          # -side fan triangle (strictly convex!)
        specs.append(([off, B, A], mat_idx, None))        # +side fan triangle
        specs.append(([a, A, B, b], mat_idx, None))       # curved inner arch rim
    # Two outer edges meeting the post and beam
    specs.append(([0, off, off + 1, 1], mat_idx, None))
    specs.append(([0, m, off + m, off], mat_idx, None))
    z_lo = min(v.z for v in co)
    z_hi = max(v.z for v in co)
    _build_closed_shell(bm, uv_layer, col_layer, co, specs, ao_min=0.76, ao_max=0.95, z_lo=z_lo, z_hi=z_hi)


def add_lancet_window(
    bm,
    uv_layer,
    col_layer,
    wall_pt: Vector,
    out_dir: Vector,
    width: float,
    height: float,
    z_sill: float,
) -> None:
    """Pass 2 high-detail recessed pointed-arch alpine lancet window:
    - Beveled projecting sloped granite water-table sill
    - Continuous mitered granite pointed-arch stone surround
    - Recessed pointed-arch timber inner sub-frame
    - Warm glowing arched glass (`lookout_tower_glass.png`)
    - Vertical timber mullion, horizontal spring-line transom, and X-diamond leading bars!
    """
    fwd = out_dir.normalized()
    up = Vector((0.0, 0.0, 1.0))
    right = up.cross(fwd).normalized()

    hw = width * 0.5
    arch_h = hw * 1.15
    straight_h = max(0.35, height - arch_h)
    z_spring = z_sill + straight_h
    z_apex = z_sill + height

    def pt(r_off: float, f_off: float, z: float) -> Vector:
        return Vector((wall_pt.x, wall_pt.y, 0.0)) + right * r_off + fwd * f_off + up * z

    # 1. Beveled projecting sloped granite water-table sill (12-tri sloped prism shedding snow/rain!)
    sill_hw = hw + 0.16
    sill_prof_fz = [
        (-0.06, z_sill - 0.13),
        (+0.19, z_sill - 0.11),
        (+0.18, z_sill - 0.03),
        (-0.06, z_sill + 0.015),
    ]
    sn = len(sill_prof_fz)
    s_co = (
        [pt(-sill_hw, f_o, z) for f_o, z in sill_prof_fz]
        + [pt(+sill_hw, f_o, z) for f_o, z in sill_prof_fz]
    )
    s_specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        (list(range(sn)), MAT_STONE, None),
        (list(range(2 * sn - 1, sn - 1, -1)), MAT_STONE, None),
    ]
    for i in range(sn):
        j = (i + 1) % sn
        s_specs.append(([i, sn + i, sn + j, j], MAT_STONE, None))
    _build_closed_shell(bm, uv_layer, col_layer, s_co, s_specs, ao_min=0.76, ao_max=0.98, z_lo=z_sill - 0.14, z_hi=z_sill + 0.02)

    def _add_arch_frame(inner_pts, outer_pts, f_back: float, f_front: float, mat_idx: int) -> None:
        n_p = len(inner_pts)
        f_co = (
            [pt(r_o, f_back, z) for r_o, z in inner_pts]
            + [pt(r_o, f_back, z) for r_o, z in outer_pts]
            + [pt(r_o, f_front, z) for r_o, z in inner_pts]
            + [pt(r_o, f_front, z) for r_o, z in outer_pts]
        )
        f_specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = []
        for k in range(n_p - 1):
            ib0, ib1 = k, k + 1
            ob0, ob1 = n_p + k, n_p + k + 1
            if0, if1 = 2 * n_p + k, 2 * n_p + k + 1
            of0, of1 = 3 * n_p + k, 3 * n_p + k + 1
            f_specs.append(([ib0, ob0, ob1, ib1], mat_idx, None))
            f_specs.append(([if0, if1, of1, of0], mat_idx, None))
            f_specs.append(([ob0, of0, of1, ob1], mat_idx, None))
            f_specs.append(([ib0, ib1, if1, if0], mat_idx, None))
        f_specs.append(([0, 2 * n_p, 3 * n_p, n_p], mat_idx, None))
        f_specs.append(([n_p - 1, 2 * n_p - 1, 4 * n_p - 1, 3 * n_p - 1], mat_idx, None))
        _build_closed_shell(bm, uv_layer, col_layer, f_co, f_specs, ao_min=0.78, ao_max=0.98, z_lo=z_sill, z_hi=z_apex + 0.16)

    # 2. Continuous mitered granite stone arch surround
    fw = 0.12
    st_in = [(-hw, z_sill), (-hw, z_spring), (0.0, z_apex), (+hw, z_spring), (+hw, z_sill)]
    st_out = [
        (-hw - fw, z_sill),
        (-hw - fw, z_spring + 0.05),
        (0.0, z_apex + fw * 1.28),
        (+hw + fw, z_spring + 0.05),
        (+hw + fw, z_sill),
    ]
    _add_arch_frame(st_in, st_out, -0.05, 0.125, MAT_STONE)

    # 3. Recessed pointed-arch timber inner sub-frame lining the stone reveal
    tw = 0.048
    wd_in = [
        (-hw + tw, z_sill + 0.02),
        (-hw + tw, z_spring - 0.02),
        (0.0, z_apex - tw * 1.25),
        (+hw - tw, z_spring - 0.02),
        (+hw - tw, z_sill + 0.02),
    ]
    _add_arch_frame(wd_in, st_in, -0.02, 0.068, MAT_WOOD)

    # 4. Recessed glowing pointed-arch glass pane
    g_prof = [(-hw + 0.02, z_sill), (+hw - 0.02, z_sill), (+hw - 0.02, z_spring), (0.0, z_apex - 0.02), (-hw + 0.02, z_spring)]
    m = len(g_prof)
    g_co = [pt(r_o, -0.04, z) for r_o, z in g_prof] + [pt(r_o, 0.032, z) for r_o, z in g_prof]
    g_uvs = [
        (0.08 + 0.84 * ((r_o + hw) / max(0.01, width)), 0.06 + 0.88 * ((z - z_sill) / max(0.01, height)))
        for r_o, z in g_prof
    ]
    g_specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        (list(range(m - 1, -1, -1)), MAT_GLASS, list(reversed(g_uvs))),
        (list(range(m, 2 * m)), MAT_GLASS, g_uvs),
    ]
    for i in range(m):
        j = (i + 1) % m
        g_specs.append(([i, j, m + j, m + i], MAT_WOOD, None))
    _build_closed_shell(bm, uv_layer, col_layer, g_co, g_specs, ao_min=0.90, ao_max=1.00, z_lo=z_sill, z_hi=z_apex, warm=0.35)

    # 5. Center timber mullion + spring-line horizontal transom + diagonal diamond leading bars!
    add_triangular_bar(
        bm, uv_layer, col_layer,
        pt(0.0, 0.044, z_sill + 0.01),
        pt(0.0, 0.044, z_apex - 0.04),
        0.032, MAT_WOOD, ao_min=0.78, ao_max=0.94, up_hint=fwd,
    )
    add_triangular_bar(
        bm, uv_layer, col_layer,
        pt(-hw + tw * 0.6, 0.044, z_spring - 0.03),
        pt(+hw - tw * 0.6, 0.044, z_spring - 0.03),
        0.030, MAT_WOOD, ao_min=0.78, ao_max=0.94, up_hint=fwd,
    )
    # Crisp diamond leaded muntin X-bars in main lower glass bay
    z_d0 = z_sill + straight_h * 0.14
    z_d1 = z_spring - 0.06
    r_d = hw - tw * 0.8
    add_triangular_bar(
        bm, uv_layer, col_layer,
        pt(-r_d, 0.038, z_d0), pt(+r_d, 0.038, z_d1),
        0.022, MAT_IRON, ao_min=0.80, ao_max=0.94, up_hint=fwd,
    )
    add_triangular_bar(
        bm, uv_layer, col_layer,
        pt(+r_d, 0.038, z_d0), pt(-r_d, 0.038, z_d1),
        0.022, MAT_IRON, ao_min=0.80, ao_max=0.94, up_hint=fwd,
    )


def add_stone_ring_frame(
    bm,
    uv_layer,
    col_layer,
    cx: float,
    y0: float,
    y1: float,
    cz: float,
    r_in: float,
    r_out: float,
    segs: int,
    mat_idx: int,
) -> None:
    """Clean single closed polygonal ring frame in the XZ plane."""
    co: list[Vector] = []
    for y in (y0, y1):
        for r in (r_in, r_out):
            for i in range(segs):
                a = (i + 0.5) * math.tau / segs
                co.append(Vector((cx + r * math.cos(a), y, cz + r * math.sin(a))))
    specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = []
    for i in range(segs):
        j = (i + 1) % segs
        in0, ou0 = i, segs + i
        in0_j, ou0_j = j, segs + j
        in1, ou1 = 2 * segs + i, 3 * segs + i
        in1_j, ou1_j = 2 * segs + j, 3 * segs + j
        specs.append(([in0, in0_j, ou0_j, ou0], mat_idx, None))
        specs.append(([ou1, ou1_j, in1_j, in1], mat_idx, None))
        specs.append(([ou0, ou0_j, ou1_j, ou1], mat_idx, None))
        specs.append(([in1, in1_j, in0_j, in0], mat_idx, None))
    _build_closed_shell(bm, uv_layer, col_layer, co, specs, ao_min=0.80, ao_max=0.98, z_lo=cz - r_out, z_hi=cz + r_out)


# ---------------------------------------------------------------------------
# Main chapel assembly (`pp_alpine_chapel` Pass 2 High-Detail Polish)
# ---------------------------------------------------------------------------


def build_alpine_chapel(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    # -----------------------------------------------------------------------
    # 1. BATTERED GRANITE MOUNTAIN-OUTCROP PLINTH (Z = -2.50 .. +1.10 m)
    # -----------------------------------------------------------------------
    add_rect_frustum(
        bm, uv, col,
        -3.36, +3.36, -2.62, +3.32,
        -2.88, +2.88, -2.35, +3.02,
        FOOT_Z0, 0.18, MAT_STONE, ao_min=0.70, ao_max=0.92, cool=0.12,
    )
    add_box(
        bm, uv, col,
        -2.76, +2.76, -2.24, +2.94,
        0.16, 1.04, MAT_STONE, ao_min=0.76, ao_max=0.96, cool=0.08,
    )
    add_rect_frustum(
        bm, uv, col,
        -2.82, +2.82, -2.30, +3.00,
        -2.66, +2.66, -2.16, +2.86,
        0.98, 1.14, MAT_STONE, ao_min=0.82, ao_max=0.98, cool=0.05,
    )

    def apse_ring(pad_x: float, pad_y: float) -> list[tuple[float, float]]:
        return [
            (-1.86 - pad_x, -1.85),
            (-1.86 - pad_x, -3.12 - pad_y * 0.35),
            (-0.92 - pad_x * 0.55, -4.18 - pad_y),
            (+0.92 + pad_x * 0.55, -4.18 - pad_y),
            (+1.86 + pad_x, -3.12 - pad_y * 0.35),
            (+1.86 + pad_x, -1.85),
        ]

    add_frustum_xy(
        bm, uv, col,
        apse_ring(0.62, 0.56), apse_ring(0.28, 0.28),
        FOOT_Z0, 0.18, MAT_STONE, ao_min=0.70, ao_max=0.92, cool=0.12,
    )
    add_frustum_xy(
        bm, uv, col,
        apse_ring(0.18, 0.18), apse_ring(0.16, 0.16),
        0.16, 1.04, MAT_STONE, ao_min=0.76, ao_max=0.96, cool=0.08,
    )
    add_frustum_xy(
        bm, uv, col,
        apse_ring(0.22, 0.22), apse_ring(0.08, 0.08),
        0.98, 1.14, MAT_STONE, ao_min=0.82, ao_max=0.98, cool=0.05,
    )

    # Porch foundation & stone entry steps facing +Y (anchored solidly to Z = -2.50 m)
    add_rect_frustum(
        bm, uv, col,
        -1.96, +1.96, +2.70, +4.64,
        -1.52, +1.52, +2.70, +4.08,
        FOOT_Z0, PLINTH_Z1, MAT_STONE, ao_min=0.72, ao_max=0.96, cool=0.10,
    )
    add_rect_frustum(
        bm, uv, col,
        -1.74, +1.74, +3.85, +4.96,
        -1.38, +1.38, +3.94, +4.80,
        FOOT_Z0, 0.12, MAT_STONE, ao_min=0.70, ao_max=0.90, cool=0.12,
    )
    for sy0, sy1, sz0, sz1 in (
        (4.00, 4.24, 0.62, 0.86),
        (4.00, 4.45, 0.36, 0.62),
        (4.00, 4.64, 0.12, 0.36),
        (4.00, 4.82, -0.06, 0.14),
    ):
        add_box(bm, uv, col, -1.16, +1.16, sy0, sy1, sz0, sz1, MAT_STONE, ao_min=0.80, ao_max=0.98)

    # Flanking stair cheeks with overhanging dressed beveled granite coping cap ledges!
    for s in (-1.0, 1.0):
        xa, xb = min(s * 1.14, s * 1.42), max(s * 1.14, s * 1.42)
        add_box(bm, uv, col, xa, xb, 3.96, 4.38, 0.10, 1.16, MAT_STONE, ao_min=0.78, ao_max=0.96)
        add_box(bm, uv, col, xa, xb, 4.34, 4.78, 0.04, 0.64, MAT_STONE, ao_min=0.78, ao_max=0.96)
        # Dressed overhanging beveled granite coping ledges on upper & lower cheek tiers
        add_chamfered_block(
            bm, uv, col, xa - 0.045, xb + 0.045, 3.92, 4.42, 1.14, 1.27, 0.032, 0.032, MAT_STONE, ao_min=0.82, ao_max=0.99
        )
        add_chamfered_block(
            bm, uv, col, xa - 0.045, xb + 0.045, 4.34, 4.83, 0.62, 0.74, 0.032, 0.032, MAT_STONE, ao_min=0.82, ao_max=0.99
        )

    # -----------------------------------------------------------------------
    # 2. SEAMLESS WHITEWASHED PLASTER NAVE + GABLES, APSE, QUOINS & BUTTRESSES
    # -----------------------------------------------------------------------
    nave_hw = 2.60
    nave_y0 = -2.10
    nave_y1 = +2.80

    nave_profile_xz = [
        (-nave_hw, PLINTH_Z1 - 0.04),
        (+nave_hw, PLINTH_Z1 - 0.04),
        (+nave_hw, 5.64),
        (0.0, 8.91),
        (-nave_hw, 5.64),
    ]
    add_extruded_xz_profile(
        bm, uv, col, nave_profile_xz, nave_y0, nave_y1, MAT_PLASTER, ao_min=0.88, ao_max=1.00
    )

    add_frustum_xy(
        bm, uv, col,
        apse_ring(0.0, 0.0), apse_ring(0.0, 0.0),
        PLINTH_Z1 - 0.04, 4.76, MAT_PLASTER, ao_min=0.86, ao_max=1.00, cool=0.02,
    )

    # Chamfered alternating long/short dressed granite corner quoins (4 nave corners + 2 rear apse cant corners)
    for qi, qz in enumerate((1.28, 2.40, 3.52, 4.64)):
        lx = 0.60 if qi % 2 == 0 else 0.36
        ly = 0.36 if qi % 2 == 0 else 0.60
        qh = 0.54
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                cx = sx * (nave_hw + 0.06)
                cy = nave_y1 + 0.06 if sy > 0 else nave_y0 - 0.06
                add_chamfered_block(
                    bm, uv, col,
                    min(cx, cx - sx * lx), max(cx, cx - sx * lx),
                    min(cy, cy - sy * ly), max(cy, cy - sy * ly),
                    qz, qz + qh, 0.032, 0.045, MAT_STONE, ao_min=0.80, ao_max=0.98,
                )
    for sx in (-1.0, 1.0):
        for qz in (1.32, 2.60, 3.88):
            add_chamfered_block(
                bm, uv, col,
                sx * 0.92 - 0.17, sx * 0.92 + 0.17,
                -4.25, -4.06,
                qz, qz + 0.50, 0.030, 0.042, MAT_STONE, ao_min=0.80, ao_max=0.98,
            )

    # Stepped granite buttress shoulders clasping the nave-to-apse junction (-Y corners)
    for sx in (-1.0, 1.0):
        bx0 = min(sx * 1.84, sx * 2.66)
        bx1 = max(sx * 1.84, sx * 2.66)
        ux0 = min(sx * 1.84, sx * 2.52)
        ux1 = max(sx * 1.84, sx * 2.52)
        # Lower buttress pier extending into buried footing
        add_box(bm, uv, col, bx0, bx1, -2.66, -2.02, FOOT_Z0, 2.40, MAT_STONE, ao_min=0.72, ao_max=0.96, cool=0.08)
        # Lower sloped granite weathering cap
        add_rect_frustum(
            bm, uv, col,
            bx0 - 0.03, bx1 + 0.03, -2.70, -2.02,
            ux0, ux1, -2.46, -2.02,
            2.38, 2.68, MAT_STONE, ao_min=0.82, ao_max=0.99,
        )
        # Upper stepped buttress pier + sloped shoulder cap tucked beneath nave eaves
        add_box(bm, uv, col, ux0, ux1, -2.46, -2.02, 2.64, 4.28, MAT_STONE, ao_min=0.78, ao_max=0.96)
        add_rect_frustum(
            bm, uv, col,
            ux0 - 0.03, ux1 + 0.03, -2.50, -2.02,
            ux0 + 0.06, ux1 - 0.06, -2.14, -2.02,
            4.26, 4.58, MAT_STONE, ao_min=0.84, ao_max=0.99,
        )

    # -----------------------------------------------------------------------
    # 3. HIGH-DETAIL RECESSED ARCHED LANCET WINDOWS & FRONT GABLE OCULUS
    # -----------------------------------------------------------------------
    for sx in (-1.0, 1.0):
        for wy in (-0.82, +1.28):
            add_lancet_window(
                bm, uv, col,
                Vector((sx * nave_hw, wy, 0.0)),
                Vector((sx, 0.0, 0.0)),
                width=0.72, height=2.05, z_sill=2.24,
            )

    add_lancet_window(
        bm, uv, col,
        Vector((0.0, -4.18, 0.0)),
        Vector((0.0, -1.0, 0.0)),
        width=0.74, height=1.82, z_sill=2.16,
    )
    for sx in (-1.0, 1.0):
        p0 = Vector((sx * 1.86, -3.12, 0.0))
        p1 = Vector((sx * 0.92, -4.18, 0.0))
        mid = (p0 + p1) * 0.5
        edge = p1 - p0
        out = Vector((edge.y, -edge.x, 0.0)).normalized()
        if out.dot(mid) < 0.0:
            out = -out
        add_lancet_window(bm, uv, col, mid, out, width=0.54, height=1.56, z_sill=2.24)

    # Front gable circular oculus window with stone outer ring, timber rim & glowing glass + cross mullions
    oc_z = 6.26
    oc_segs = 8
    oc_r_in, oc_r_out = 0.35, 0.52
    add_stone_ring_frame(bm, uv, col, 0.0, nave_y1 - 0.05, nave_y1 + 0.12, oc_z, oc_r_in, oc_r_out, oc_segs, MAT_STONE)
    oc_co = (
        [Vector((oc_r_in * math.cos((i + 0.5) * math.tau / oc_segs), nave_y1 - 0.04, oc_z + oc_r_in * math.sin((i + 0.5) * math.tau / oc_segs))) for i in range(oc_segs)]
        + [Vector((oc_r_in * math.cos((i + 0.5) * math.tau / oc_segs), nave_y1 + 0.045, oc_z + oc_r_in * math.sin((i + 0.5) * math.tau / oc_segs))) for i in range(oc_segs)]
    )
    oc_uvs = [
        (0.5 + 0.42 * math.cos((i + 0.5) * math.tau / oc_segs), 0.5 + 0.42 * math.sin((i + 0.5) * math.tau / oc_segs))
        for i in range(oc_segs)
    ]
    oc_specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        (list(range(oc_segs - 1, -1, -1)), MAT_GLASS, list(reversed(oc_uvs))),
        (list(range(oc_segs, 2 * oc_segs)), MAT_GLASS, oc_uvs),
    ]
    for i in range(oc_segs):
        j = (i + 1) % oc_segs
        oc_specs.append(([i, j, oc_segs + j, oc_segs + i], MAT_WOOD, None))
    _build_closed_shell(bm, uv, col, oc_co, oc_specs, ao_min=0.90, ao_max=1.00, z_lo=oc_z - 0.4, z_hi=oc_z + 0.4, warm=0.35)
    add_box(bm, uv, col, -0.028, +0.028, nave_y1 + 0.02, nave_y1 + 0.072, oc_z - oc_r_in, oc_z + oc_r_in, MAT_WOOD)
    add_box(bm, uv, col, -oc_r_in, +oc_r_in, nave_y1 + 0.02, nave_y1 + 0.072, oc_z - 0.028, oc_z + 0.028, MAT_WOOD)

    # -----------------------------------------------------------------------
    # 4. STEEP HEROIC ALPINE ROOF (~51.5 deg pitch, FULLER RAFTER CADENCE & SCALLOPED BARGEBOARDS)
    # -----------------------------------------------------------------------
    roof_y0 = -2.56
    roof_y1 = +3.58
    roof_xe = 3.44
    roof_ze = 4.86
    roof_zr = 9.18
    roof_dz = 0.35

    for s in (-1.0, 1.0):
        add_pitched_roof_slab(
            bm, uv, col, s, roof_xe, roof_ze, roof_zr, roof_y0, roof_y1, roof_dz, MAT_ROOF, MAT_WOOD
        )

    # Ridge cap, projecting ridge beam, gable pendant finial, and exposed purlins
    add_box(bm, uv, col, -0.14, +0.14, roof_y0 - 0.04, roof_y1 + 0.04, roof_zr - 0.14, roof_zr + 0.10, MAT_ROOF)
    add_box(bm, uv, col, -0.11, +0.11, roof_y0 - 0.24, roof_y1 + 0.26, roof_zr - 0.44, roof_zr - 0.18, MAT_WOOD)
    # Carved gable drop-pendant hanging beneath front (+Y) main ridge peak
    add_revolved_shell(
        bm, uv, col, 0.0, roof_y1 - 0.08,
        [(roof_zr - 1.06, 0.025), (roof_zr - 0.88, 0.085), (roof_zr - 0.40, 0.068)],
        segs=6, mat_idx=MAT_WOOD, ao_min=0.76, ao_max=0.95,
    )
    # Bold carved scalloped alpine bargeboards along front (+Y) and rear (-Y) main gable overhangs!
    add_scalloped_bargeboard(bm, uv, col, roof_y1 - 0.05, roof_xe, roof_ze - roof_dz, roof_zr - roof_dz, 4, 0.25, 0.09)
    add_scalloped_bargeboard(bm, uv, col, roof_y0 + 0.05, roof_xe, roof_ze - roof_dz, roof_zr - roof_dz, 4, 0.23, 0.09)

    for s in (-1.0, 1.0):
        for frac in (0.36, 0.72):
            px = s * roof_xe * frac
            pz = roof_zr - (roof_zr - roof_ze) * frac - roof_dz - 0.07
            add_box(
                bm, uv, col,
                px - 0.09, px + 0.09,
                roof_y0 - 0.18, roof_y1 + 0.20,
                pz - 0.09, pz + 0.09, MAT_WOOD, ao_min=0.74, ao_max=0.92,
            )
        # Wall-plate beam & fuller 6-pair rhythmic eave rafter cadence!
        wx = s * (nave_hw + 0.04)
        add_box(bm, uv, col, wx - 0.10, wx + 0.10, nave_y0 - 0.16, nave_y1 + 0.16, 5.26, 5.48, MAT_WOOD)
        for ry in (-2.10, -1.05, 0.00, +1.05, +2.10, +3.15):
            a = Vector((s * (nave_hw - 0.05), ry, 5.48))
            b = Vector((s * (roof_xe - 0.08), ry, roof_ze - roof_dz + 0.08))
            add_oriented_beam(bm, uv, col, a, b, 0.060, 0.072, MAT_WOOD, ao_min=0.72, ao_max=0.90)

    # 3-sided polygonal apse hipped roof (5-facet closed thick shell with down-slope shingle UVs)
    ap_z_eave = 4.50
    ap_z_peak = 7.10
    ap_dz = 0.24
    e_pts = [
        Vector((-2.38, -2.02, ap_z_eave)),
        Vector((-2.38, -3.30, ap_z_eave)),
        Vector((-1.16, -4.64, ap_z_eave)),
        Vector((+1.16, -4.64, ap_z_eave)),
        Vector((+2.38, -3.30, ap_z_eave)),
        Vector((+2.38, -2.02, ap_z_eave)),
    ]
    r_back = Vector((0.0, -2.02, ap_z_peak))
    r_apex = Vector((0.0, -3.14, ap_z_peak))
    top_co = e_pts + [r_back, r_apex]
    bot_co = [Vector((p.x, p.y, p.z - ap_dz)) for p in top_co]
    ap_co = top_co + bot_co

    def facet_uvs(idxs: list[int], eave_a: int, eave_b: int) -> list[tuple[float, float]]:
        pa, pb = ap_co[eave_a], ap_co[eave_b]
        u_dir = (pb - pa).normalized()
        uvs = []
        for vi in idxs:
            p = ap_co[vi]
            u = (p - pa).dot(u_dir) * 0.48
            proj = pa + u_dir * (p - pa).dot(u_dir)
            v = (p - proj).length * 0.56
            uvs.append((u, v))
        return uvs

    ap_specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        ([0, 1, 7, 6], MAT_ROOF, facet_uvs([0, 1, 7, 6], 0, 1)),
        ([1, 2, 7], MAT_ROOF, facet_uvs([1, 2, 7], 1, 2)),
        ([2, 3, 7], MAT_ROOF, facet_uvs([2, 3, 7], 2, 3)),
        ([3, 4, 7], MAT_ROOF, facet_uvs([3, 4, 7], 3, 4)),
        ([4, 5, 6, 7], MAT_ROOF, facet_uvs([4, 5, 6, 7], 4, 5)),
        ([8, 14, 15, 9], MAT_WOOD, None),
        ([9, 15, 10], MAT_WOOD, None),
        ([10, 15, 11], MAT_WOOD, None),
        ([11, 15, 12], MAT_WOOD, None),
        ([12, 15, 14, 13], MAT_WOOD, None),
        ([0, 8, 9, 1], MAT_WOOD, None),
        ([1, 9, 10, 2], MAT_WOOD, None),
        ([2, 10, 11, 3], MAT_WOOD, None),
        ([3, 11, 12, 4], MAT_WOOD, None),
        ([4, 12, 13, 5], MAT_WOOD, None),
        ([5, 13, 14, 6], MAT_WOOD, None),
        ([6, 14, 8, 0], MAT_WOOD, None),
    ]
    _build_closed_shell(bm, uv, col, ap_co, ap_specs, ao_min=0.76, ao_max=0.99, z_lo=ap_z_eave - ap_dz, z_hi=ap_z_peak)
    add_box(bm, uv, col, -0.10, +0.10, -3.22, -1.96, ap_z_peak - 0.08, ap_z_peak + 0.08, MAT_ROOF)

    # -----------------------------------------------------------------------
    # 5. SHELTERED TIMBER ENTRANCE PORCH & ARCHED OAK DOOR (+Y, Y = +2.80..+4.50 m)
    # -----------------------------------------------------------------------
    door_hw = 0.64
    door_z0 = PLINTH_Z1 - 0.02
    door_z_spr = 2.52
    door_z_top = 3.12

    # Continuous mitered granite doorway surround
    d_in = [(-door_hw, door_z0), (-door_hw, door_z_spr)]
    d_out = [(-door_hw - 0.22, door_z0), (-door_hw - 0.22, door_z_spr + 0.04)]
    for k in range(1, 4):
        th = math.pi * (1.0 - k / 4.0)
        d_in.append((door_hw * math.cos(th), door_z_spr + (door_z_top - door_z_spr) * math.sin(th)))
        d_out.append(((door_hw + 0.22) * math.cos(th), door_z_spr + (door_z_top - door_z_spr + 0.20) * math.sin(th)))
    d_in += [(+door_hw, door_z_spr), (+door_hw, door_z0)]
    d_out += [(+door_hw + 0.22, door_z_spr + 0.04), (+door_hw + 0.22, door_z0)]

    dn = len(d_in)
    ds_co = (
        [Vector((x, nave_y1 - 0.10, z)) for x, z in d_in]
        + [Vector((x, nave_y1 - 0.10, z)) for x, z in d_out]
        + [Vector((x, nave_y1 + 0.15, z)) for x, z in d_in]
        + [Vector((x, nave_y1 + 0.15, z)) for x, z in d_out]
    )
    ds_specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = []
    for k in range(dn - 1):
        ib0, ib1 = k, k + 1
        ob0, ob1 = dn + k, dn + k + 1
        if0, if1 = 2 * dn + k, 2 * dn + k + 1
        of0, of1 = 3 * dn + k, 3 * dn + k + 1
        ds_specs.append(([ib0, ob0, ob1, ib1], MAT_STONE, None))
        ds_specs.append(([if0, if1, of1, of0], MAT_STONE, None))
        ds_specs.append(([ob0, of0, of1, ob1], MAT_STONE, None))
        ds_specs.append(([ib0, ib1, if1, if0], MAT_STONE, None))
    ds_specs.append(([0, 2 * dn, 3 * dn, dn], MAT_STONE, None))
    ds_specs.append(([dn - 1, 2 * dn - 1, 4 * dn - 1, 3 * dn - 1], MAT_STONE, None))
    _build_closed_shell(bm, uv, col, ds_co, ds_specs, ao_min=0.78, ao_max=0.98, z_lo=door_z0, z_hi=door_z_top + 0.22)

    # Carved tapered granite lintel keystone crowning the doorway arch!
    keystone_prof = [(-0.14, 3.04), (+0.14, 3.04), (+0.21, 3.44), (-0.21, 3.44)]
    add_extruded_xz_profile(bm, uv, col, keystone_prof, nave_y1 - 0.04, nave_y1 + 0.20, MAT_STONE, ao_min=0.84, ao_max=0.99)

    # Recessed arched oak double door with vertical plank panel relief, iron strap hinges & pull ring!
    d_prof = [(-door_hw, door_z0), (+door_hw, door_z0)]
    for k in range(5):
        th = math.pi * (k / 4.0)
        d_prof.append((door_hw * math.cos(th), door_z_spr + (door_z_top - door_z_spr) * math.sin(th)))
    dm = len(d_prof)
    d_co = (
        [Vector((x, nave_y1 - 0.18, z)) for x, z in d_prof]
        + [Vector((x, nave_y1 + 0.03, z)) for x, z in d_prof]
    )
    d_specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        (list(range(dm - 1, -1, -1)), MAT_WOOD, None),
        (list(range(dm, 2 * dm)), MAT_WOOD, None),
    ]
    for i in range(dm):
        j = (i + 1) % dm
        d_specs.append(([i, j, dm + j, dm + i], MAT_WOOD, None))
    _build_closed_shell(bm, uv, col, d_co, d_specs, ao_min=0.76, ao_max=0.94, z_lo=door_z0, z_hi=door_z_top)

    # Center stile + raised plank panel battens + horizontal kick rail for tactile matte depth
    add_box(bm, uv, col, -0.042, +0.042, nave_y1 + 0.01, nave_y1 + 0.068, door_z0 + 0.02, door_z_top - 0.03, MAT_WOOD)
    add_box(bm, uv, col, -door_hw + 0.03, +door_hw - 0.03, nave_y1 + 0.01, nave_y1 + 0.058, door_z0 + 0.04, door_z0 + 0.24, MAT_WOOD)
    for bx in (-0.42, -0.21, +0.21, +0.42):
        # Clamp batten top beneath the semicircular door arch
        top_b = door_z_spr + (door_z_top - door_z_spr) * math.sqrt(max(0.0, 1.0 - (bx / door_hw) ** 2)) - 0.05
        add_box(bm, uv, col, bx - 0.045, bx + 0.045, nave_y1 + 0.01, nave_y1 + 0.056, door_z0 + 0.22, top_b, MAT_WOOD, ao_min=0.74, ao_max=0.92)
    # Wrought-iron strap hinges with flared tips
    for hz in (1.56, 2.38):
        add_box(bm, uv, col, -door_hw + 0.03, -0.10, nave_y1 + 0.02, nave_y1 + 0.065, hz - 0.038, hz + 0.038, MAT_IRON)
        add_box(bm, uv, col, +0.10, +door_hw - 0.03, nave_y1 + 0.02, nave_y1 + 0.065, hz - 0.038, hz + 0.038, MAT_IRON)
    # Forged-iron door pull ring & escutcheon boss on right door leaf
    add_box(bm, uv, col, 0.11, 0.21, nave_y1 + 0.02, nave_y1 + 0.075, 1.90, 2.04, MAT_IRON)
    add_stone_ring_frame(bm, uv, col, 0.16, nave_y1 + 0.055, nave_y1 + 0.095, 1.90, 0.045, 0.085, 6, MAT_IRON)

    # Porch chamfered oak posts on beveled stone bases + CARVED CONCAVE KNEE BRACES + steep hood roof
    porch_px = 1.18
    porch_py = 3.86
    porch_z_beam = 3.24
    for s in (-1.0, 1.0):
        px = s * porch_px
        add_rect_frustum(
            bm, uv, col,
            px - 0.19, px + 0.19, porch_py - 0.19, porch_py + 0.19,
            px - 0.15, px + 0.15, porch_py - 0.15, porch_py + 0.15,
            PLINTH_Z1 - 0.04, PLINTH_Z1 + 0.30, MAT_STONE,
        )
        add_revolved_shell(
            bm, uv, col, px, porch_py,
            [(PLINTH_Z1 + 0.28, 0.135), (porch_z_beam + 0.06, 0.125)],
            segs=8, mat_idx=MAT_WOOD, ao_min=0.78, ao_max=0.96, u_tiles=1.0, v_scale=0.6,
        )
        add_box(bm, uv, col, px - 0.10, px + 0.10, nave_y1 - 0.12, porch_py + 0.20, porch_z_beam - 0.10, porch_z_beam + 0.12, MAT_WOOD)
        # Carved curved concave alpine timber knee braces!
        add_curved_knee_brace(
            bm, uv, col,
            Vector((px - s * 0.08, porch_py, porch_z_beam - 0.08)),
            Vector((-s, 0.0, 0.0)), span_h=0.56, span_v=0.64, thick=0.11, mat_idx=MAT_WOOD,
        )
        add_curved_knee_brace(
            bm, uv, col,
            Vector((px, porch_py - 0.08, porch_z_beam - 0.08)),
            Vector((0.0, -1.0, 0.0)), span_h=0.56, span_v=0.62, thick=0.11, mat_idx=MAT_WOOD,
        )
        # 2 pairs of exposed rafter tails beneath porch canopy eaves
        for ry in (3.26, 4.16):
            add_oriented_beam(
                bm, uv, col,
                Vector((s * (porch_px - 0.06), ry, 3.36)),
                Vector((s * 1.72, ry, 2.88)),
                0.045, 0.055, MAT_WOOD, ao_min=0.72, ao_max=0.90,
            )

    add_box(bm, uv, col, -porch_px - 0.18, +porch_px + 0.18, porch_py - 0.10, porch_py + 0.10, porch_z_beam - 0.10, porch_z_beam + 0.12, MAT_WOOD)
    add_box(bm, uv, col, -0.08, +0.08, porch_py - 0.08, porch_py + 0.08, porch_z_beam + 0.08, 4.46, MAT_WOOD)

    pr_xe, pr_ze, pr_zr, pr_dz = 1.76, 3.04, 4.62, 0.20
    for s in (-1.0, 1.0):
        add_pitched_roof_slab(
            bm, uv, col, s, pr_xe, pr_ze, pr_zr, nave_y1 - 0.10, 4.48, pr_dz, MAT_ROOF, MAT_WOOD
        )
    add_box(bm, uv, col, -0.10, +0.10, nave_y1 - 0.12, 4.58, pr_zr - 0.10, pr_zr + 0.08, MAT_ROOF)
    # Bold scalloped alpine porch bargeboard & turned oak porch ridge pendant!
    add_scalloped_bargeboard(bm, uv, col, 4.44, pr_xe, pr_ze - pr_dz, pr_zr - pr_dz, 3, 0.16, 0.075)
    add_revolved_shell(
        bm, uv, col, 0.0, 4.42,
        [(pr_zr - 0.60, 0.018), (pr_zr - 0.46, 0.062), (pr_zr - 0.18, 0.052)],
        segs=6, mat_idx=MAT_WOOD, ao_min=0.76, ao_max=0.95,
    )

    # -----------------------------------------------------------------------
    # 6. SLENDER COPPER ONION-BULB / NEEDLE BELLCOTE SPIRE & LOUVERED BELFRY
    # -----------------------------------------------------------------------
    ty = +1.72
    add_box(bm, uv, col, -0.68, +0.68, ty - 0.68, ty + 0.68, 7.60, 9.48, MAT_PLASTER, ao_min=0.86, ao_max=1.00)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            add_box(
                bm, uv, col,
                sx * 0.65 - 0.08, sx * 0.65 + 0.08,
                ty + sy * 0.65 - 0.08, ty + sy * 0.65 + 0.08,
                8.15, 9.50, MAT_WOOD,
            )
    add_rect_frustum(
        bm, uv, col,
        -0.84, +0.84, ty - 0.84, ty + 0.84,
        -0.68, +0.68, ty - 0.68, ty + 0.68,
        9.24, 9.54, MAT_COPPER, ao_min=0.82, ao_max=0.98,
    )

    # Open timber-and-plaster belfry lantern (Z = 9.50 .. 10.99 m)
    add_box(bm, uv, col, -0.64, +0.64, ty - 0.64, ty + 0.64, 9.50, 9.88, MAT_WOOD, ao_min=0.78, ao_max=0.95)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx, cy = sx * 0.51, ty + sy * 0.51
            add_box(bm, uv, col, cx - 0.12, cx + 0.12, cy - 0.12, cy + 0.12, 9.86, 10.88, MAT_WOOD)

    # Chamfered arched header spandrels + ANGLED WOODEN LOUVER SLATS in lower quarter (bell stays 100% visible!)
    for s in (-1.0, 1.0):
        arch_prof = [(-0.42, 10.44), (-0.18, 10.68), (+0.18, 10.68), (+0.42, 10.44), (+0.42, 10.86), (-0.42, 10.86)]
        add_extruded_xz_profile(bm, uv, col, arch_prof, ty + s * 0.51 - 0.08, ty + s * 0.51 + 0.08, MAT_WOOD, ao_min=0.78, ao_max=0.95)
        add_extruded_yz_profile(
            bm, uv, col,
            [(ty + dy, z) for dy, z in arch_prof],
            s * 0.51 - 0.08, s * 0.51 + 0.08, MAT_WOOD, ao_min=0.78, ao_max=0.95,
        )
        # 2 angled oak weather-louver slats per side strictly in lower quarter (Z = 9.93 & 10.05)
        for lz in (9.93, 10.05):
            # +-Y sides (slat pitched downward outward along s * Y)
            slat_yz = [
                (ty + s * 0.44, lz + 0.045),
                (ty + s * 0.59, lz - 0.035),
                (ty + s * 0.58, lz - 0.065),
                (ty + s * 0.43, lz + 0.015),
            ]
            add_extruded_yz_profile(bm, uv, col, slat_yz, -0.41, +0.41, MAT_WOOD, ao_min=0.74, ao_max=0.92)
            # +-X sides (slat pitched downward outward along s * X)
            slat_xz = [
                (s * 0.44, lz + 0.045),
                (s * 0.59, lz - 0.035),
                (s * 0.58, lz - 0.065),
                (s * 0.43, lz + 0.015),
            ]
            add_extruded_xz_profile(bm, uv, col, slat_xz, ty - 0.41, ty + 0.41, MAT_WOOD, ao_min=0.74, ao_max=0.92)

    add_rect_frustum(
        bm, uv, col,
        -0.68, +0.68, ty - 0.68, ty + 0.68,
        -0.78, +0.78, ty - 0.78, ty + 0.78,
        10.82, 10.99, MAT_WOOD, ao_min=0.78, ao_max=0.96,
    )

    # Visible hung bronze mountain chapel bell centered clearly above the lower louvers!
    add_box(bm, uv, col, -0.58, +0.58, ty - 0.08, ty + 0.08, 10.60, 10.74, MAT_WOOD)
    bell_profile = [
        (10.12, 0.255),
        (10.22, 0.205),
        (10.36, 0.155),
        (10.52, 0.135),
        (10.64, 0.045),
    ]
    add_revolved_shell(
        bm, uv, col, 0.0, ty, bell_profile, segs=8, mat_idx=MAT_BRONZE,
        ao_min=0.84, ao_max=1.00, warm=0.20,
    )
    add_revolved_shell(
        bm, uv, col, 0.0, ty,
        [(10.04, 0.025), (10.09, 0.060), (10.16, 0.025)],
        segs=6, mat_idx=MAT_IRON, ao_min=0.80, ao_max=0.95,
    )

    # Graceful flared patina-copper alpine onion-bulb + slender needle spire (Z = 10.96 .. 13.14 m)
    spire_profile = [
        (10.96, 0.92),
        (11.15, 0.56),
        (11.38, 0.79),
        (11.58, 0.81),
        (11.78, 0.60),
        (11.94, 0.30),
        (12.56, 0.135),
        (13.14, 0.045),
    ]
    add_revolved_shell(
        bm, uv, col, 0.0, ty, spire_profile, segs=10, mat_idx=MAT_COPPER,
        ao_min=0.82, ao_max=1.00, u_tiles=3.0, v_scale=0.55,
    )

    # Finial bronze orb + forged-iron alpine cross reaching Z = 13.82 m
    add_revolved_shell(
        bm, uv, col, 0.0, ty,
        [(13.08, 0.055), (13.16, 0.105), (13.26, 0.040)],
        segs=6, mat_idx=MAT_BRONZE, ao_min=0.88, ao_max=1.00,
    )
    add_box(bm, uv, col, -0.035, +0.035, ty - 0.035, ty + 0.035, 13.20, 13.82, MAT_IRON, ao_min=0.84, ao_max=0.98)
    add_box(bm, uv, col, -0.27, +0.27, ty - 0.032, ty + 0.032, 13.52, 13.59, MAT_IRON, ao_min=0.84, ao_max=0.98)
    add_box(bm, uv, col, -0.065, +0.065, ty - 0.045, ty + 0.045, 13.50, 13.61, MAT_IRON, ao_min=0.86, ao_max=1.00)

    # -----------------------------------------------------------------------
    # 7. CRISP SCULPTED MATTE ALPINE SNOW ACCENTS (ridge, eaves, porch, bellcote flashing!)
    # -----------------------------------------------------------------------
    roof_slope = (roof_zr - roof_ze) / roof_xe  # 1.2558

    # 7a. Main nave roof ridge snow saddle (convex split end-caps, full coverage over ridge cap!)
    def _add_ridge_snow(y_start: float, y_end: float, n_st: int, drape_base: float, thick_base: float, zr: float, slope: float) -> None:
        secs: list[list[Vector]] = []
        for k in range(n_st):
            t = k / (n_st - 1)
            y = y_start + (y_end - y_start) * t
            end_taper = 0.80 + 0.20 * math.sin(math.pi * t)
            wave = 1.0 + 0.14 * math.sin(y * 1.9 + 0.6)
            drape = drape_base * end_taper * wave
            th = thick_base * end_taper * (0.94 + 0.10 * math.cos(y * 2.3))
            z_edge = zr - drape * slope
            sec = [
                Vector((-drape, y, z_edge - 0.03)),
                Vector((-drape * 0.55, y, zr - drape * 0.55 * slope + th * 0.88)),
                Vector((0.0, y, zr + th + 0.07)),
                Vector((+drape * 0.55, y, zr - drape * 0.55 * slope + th * 0.88)),
                Vector((+drape, y, z_edge - 0.03)),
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
        z_lo = min(v.z for v in co)
        z_hi = max(v.z for v in co)
        _build_closed_shell(bm, uv, col, co, specs, ao_min=0.88, ao_max=1.00, z_lo=z_lo, z_hi=z_hi, cool=0.55)

    # Rear ridge behind bellcote + front ridge nose in front of bellcote
    _add_ridge_snow(roof_y0 - 0.04, ty - 0.66, 4, 0.56, 0.20, roof_zr, roof_slope)
    _add_ridge_snow(ty + 0.66, roof_y1 + 0.04, 3, 0.50, 0.18, roof_zr, roof_slope)

    # 7b. Main nave lower eave snow pillows (left & right eaves, clean 4-pt convex snow pillow cross-section)
    for s in (-1.0, 1.0):
        secs: list[list[Vector]] = []
        n_st = 4
        for k in range(n_st):
            t = k / (n_st - 1)
            y = (roof_y0 + 0.02) + (roof_y1 - roof_y0 - 0.04) * t
            end_t = 0.76 + 0.24 * math.sin(math.pi * t)
            w_in = (0.60 + 0.14 * math.sin(y * 1.6 + s * 1.1)) * end_t
            th = (0.18 + 0.04 * math.cos(y * 2.1 + s)) * end_t
            x_out = s * (roof_xe + 0.08)
            x_mid = s * (roof_xe - w_in * 0.45)
            x_in = s * (roof_xe - w_in)
            z_out = roof_ze - 0.04
            z_mid = roof_ze + w_in * 0.45 * roof_slope
            z_in = roof_ze + w_in * roof_slope
            pts = [
                Vector((x_out, y, z_out - 0.06)),
                Vector((x_out, y, z_out + th * 0.80)),
                Vector((x_mid, y, z_mid + th)),
                Vector((x_in, y, z_in - 0.02)),
            ]
            if s < 0:
                pts.reverse()
            secs.append(pts)
        add_lofted_ribbon(bm, uv, col, secs, MAT_SNOW, ao_min=0.86, ao_max=1.00, cool=0.55)

    # 7c. Porch canopy ridge snow cap + eave snow lips
    pr_slope = (pr_zr - pr_ze) / pr_xe
    _add_ridge_snow(nave_y1 - 0.04, 4.56, 3, 0.38, 0.14, pr_zr, pr_slope)
    for s in (-1.0, 1.0):
        secs = []
        for k in range(3):
            t = k / 2.0
            y = (nave_y1 + 0.02) + (4.46 - nave_y1 - 0.02) * t
            w_in = 0.36 * (0.80 + 0.20 * math.sin(math.pi * t))
            th = 0.13 * (0.82 + 0.18 * math.sin(math.pi * t))
            x_out = s * (pr_xe + 0.06)
            x_mid = s * (pr_xe - w_in * 0.45)
            x_in = s * (pr_xe - w_in)
            z_mid = pr_ze + w_in * 0.45 * pr_slope
            z_in = pr_ze + w_in * pr_slope
            pts = [
                Vector((x_out, y, pr_ze - 0.07)),
                Vector((x_out, y, pr_ze + th * 0.78)),
                Vector((x_mid, y, z_mid + th)),
                Vector((x_in, y, z_in - 0.02)),
            ]
            if s < 0:
                pts.reverse()
            secs.append(pts)
        add_lofted_ribbon(bm, uv, col, secs, MAT_SNOW, ao_min=0.86, ao_max=1.00, cool=0.55)

    # 7d. Apse roof ridge snow pillow & rear apse eave snow lip
    _add_ridge_snow(-3.24, -1.98, 2, 0.44, 0.16, ap_z_peak, 1.10)
    ap_eave_pts = [e_pts[1], e_pts[2], e_pts[3], e_pts[4]]
    for k in range(len(ap_eave_pts) - 1):
        pa, pb = ap_eave_pts[k], ap_eave_pts[k + 1]
        in_a = (r_apex - pa).normalized()
        in_b = (r_apex - pb).normalized()
        secs = []
        for p_e, d_in in ((pa, in_a), (pb, in_b)):
            p_out = p_e - Vector((d_in.x, d_in.y, 0.0)).normalized() * 0.05
            p_m = p_e + d_in * 0.24
            p_i = p_e + d_in * 0.48
            secs.append([
                Vector((p_out.x, p_out.y, p_e.z - 0.07)),
                Vector((p_out.x, p_out.y, p_e.z + 0.09)),
                Vector((p_m.x, p_m.y, p_m.z + 0.13)),
                Vector((p_i.x, p_i.y, p_i.z - 0.02)),
            ])
        add_lofted_ribbon(bm, uv, col, secs, MAT_SNOW, ao_min=0.86, ao_max=1.00, cool=0.55)

    # 7e. Sculpted wind-packed alpine snow drift pillow tucked around the copper bellcote flashing collar!
    for s in (-1.0, 1.0):
        # Soft snow cushions along the 4 edges of the flared copper saddle apron (Z = 9.30 .. 9.56 m)
        add_rect_frustum(
            bm, uv, col,
            -0.86, +0.86, ty + s * 0.66 - 0.14, ty + s * 0.66 + 0.14,
            -0.72, +0.72, ty + s * 0.64 - 0.08, ty + s * 0.64 + 0.08,
            9.34, 9.55, MAT_SNOW, ao_min=0.88, ao_max=1.00, cool=0.55,
        )
        add_rect_frustum(
            bm, uv, col,
            s * 0.66 - 0.14, s * 0.66 + 0.14, ty - 0.80, ty + 0.80,
            s * 0.64 - 0.08, s * 0.64 + 0.08, ty - 0.68, ty + 0.68,
            9.34, 9.54, MAT_SNOW, ao_min=0.88, ao_max=1.00, cool=0.55,
        )

    # -----------------------------------------------------------------------
    # Finalize mesh with default smooth shading + selective 46 deg EDGE_SPLIT
    # -----------------------------------------------------------------------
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
# glTF export & strict verification (0 inverted shells, deduplicated shared URIs)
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
    assert len(uris) == len(set(uris)), f"duplicate image URIs in glTF: {uris}"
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
                max_r_xz = max(max_r_xz, math.hypot(p[0], p[2]))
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

    assert non_oriented_shells == 0, f"non-oriented closed shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"closed inverted shells: {inverted_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "footprint_radius": max_r_xz,
        "tris": total_tris,
        "closed_shells": closed_shells,
        "inverted_shells": inverted_shells,
        "normal_mismatches": normal_mismatches,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(doc.get("materials", [])),
        "textures": sorted(uris),
    }


# ---------------------------------------------------------------------------
# Final 4-panel Cycles preview (24 samples, 640x400 x 4 -> 1280x800)
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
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
    bsdf.inputs["Alpha"].default_value = alpha
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam: bpy.types.Object, loc: tuple[float, float, float], target: tuple[float, float, float], lens: float) -> None:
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

    out_img = bpy.data.images.new("_chapel_final_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def render_final_preview(obj: bpy.types.Object) -> str:
    """Final 4-panel Cycles preview (24 samples, 640x400 per panel -> 1280x800):
    1) Top-Left:     Front-Left 3/4 (+Y entrance porch, door relief, bellcote & snow accents)
    2) Top-Right:    Front-Right 3/4 (+Y entrance porch, lancet leadings & opposite nave wall)
    3) Bottom-Left:  Rear Apse 3/4 (-Y 3-sided polygonal apse, stepped buttresses & roof cascade)
    4) Bottom-Right: 35-degree cliffside rock-and-snow slope grounding test (verifies zero floating edges!)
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

    world = scene.world or bpy.data.worlds.new("AlpineChapelFinalWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0x9DBAC8)
    ramp.color_ramp.elements[1].position = 0.52
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x3B6D8C)
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.90
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_d = bpy.data.lights.new("AlpineSun", type="SUN")
    sun_d.energy = 3.1
    sun_d.color = (1.0, 0.96, 0.89)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("AlpineSun", sun_d)
    bpy.context.collection.objects.link(sun_o)

    fill_d = bpy.data.lights.new("SkyFill", type="SUN")
    fill_d.energy = 0.95
    fill_d.color = (0.76, 0.86, 1.0)
    fill_o = bpy.data.objects.new("SkyFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = Vector((0.62, 0.52, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()

    # Flat alpine snow-meadow floor at Z = 0.0 for Panels 1..3
    bpy.ops.mesh.primitive_plane_add(size=100.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_ground"
    ground.data.materials.append(_make_flat_mat("_AlpineSnowMeadow", hex_lin_rgba(0xCED8DF), alpha=1.0))

    # Solid 35-degree alpine cliffside rock/snow test slope passing cleanly through (0, 0, 0)
    # Pitched 35 deg around Y so +X drops steeply downhill (-2.30 m at X=+3.28 m) verifying -2.50 m plinth!
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    slope_slab = bpy.context.active_object
    slope_slab.name = "_preview_cliff_slope_35"
    ang35 = math.radians(35.0)
    # Shift slab down along its own -Z normal by half its thickness so top surface passes through (0, 0, 0)
    slab_thick = 12.0
    slope_slab.scale = (44.0, 44.0, slab_thick)
    slope_slab.rotation_euler = (0.0, ang35, 0.0)
    slope_slab.location = (
        -math.sin(ang35) * slab_thick * 0.5,
        0.0,
        -math.cos(ang35) * slab_thick * 0.5,
    )
    slope_slab.data.materials.append(_make_flat_mat("_AlpineCliffRock", hex_lin_rgba(0x7D8894), alpha=1.0))
    slope_slab.hide_render = True

    cam_d = bpy.data.cameras.new("FinalCam")
    cam_o = bpy.data.objects.new("FinalCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    scene.render.resolution_x = pw
    scene.render.resolution_y = ph
    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_final_{i}.png") for i in range(4)]

    views = [
        # Panel 0 (Top-Left): Front-Left 3/4 (+Y entrance porch)
        ((-15.2, +20.8, 7.6), (0.0, 0.3, 6.7), 33.0, False),
        # Panel 1 (Top-Right): Front-Right 3/4 (+Y entrance porch)
        ((+15.6, +20.4, 7.6), (0.0, 0.3, 6.7), 33.0, False),
        # Panel 2 (Bottom-Left): Rear Apse 3/4 (-Y polygonal apse & stepped buttresses)
        ((-15.0, -20.6, 7.8), (0.0, -0.3, 6.6), 33.0, False),
        # Panel 3 (Bottom-Right): 35-degree cliffside slope check (low downhill camera looking uphill along +X!)
        ((+17.5, +17.5, 4.6), (0.4, 0.3, 5.4), 30.0, True),
    ]

    for idx, (loc, tgt, lens, is_slope) in enumerate(views):
        ground.hide_render = is_slope
        slope_slab.hide_render = not is_slope
        if idx == 2:
            sun_o.rotation_euler = Vector((0.52, 0.62, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()
        elif idx == 3:
            # Crisp raking alpine sun onto the downhill cliff face so ground contact reads unmistakably
            sun_o.rotation_euler = Vector((-0.62, -0.45, -0.64)).normalized().to_track_quat("-Z", "Y").to_euler()
        else:
            sun_o.rotation_euler = Vector((-0.55, -0.58, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
        _aim_camera(cam_o, loc, tgt, lens)
        scene.render.filepath = tmps[idx]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)

    _stitch_2x2(tmps, out_path)
    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for o in (ground, slope_slab, cam_o, sun_o, fill_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = make_materials()
    obj = build_alpine_chapel(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print(f"=== {ASSET_ID} Pass 2 (High-Detail Polish) Summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Preview:         {preview_path}")
    print(f"Textures ({len(stats['textures'])}):    {', '.join(stats['textures'])}")
    print(f"Facing:          Blender +Y -> glTF -Z (entrance porch & steps face +Y / glTF -Z)")
    print(f"AABB min (glTF): X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m")
    print(f"AABB max (glTF): X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m")
    print(f"Size (glTF):     W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried depth:    glTF Y = {mn[1]:.3f} m (35-deg cross-slope cleared!)")
    print(f"Footprint rad:   {stats['footprint_radius']:.3f} m")
    print(f"Triangles:       {stats['tris']} (target 3,000-4,200)")
    print(f"Closed shells:   {stats['closed_shells']} (inverted={stats['inverted_shells']}, normal_mismatches={stats['normal_mismatches']})")
    print(f"Materials:       {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"COLOR_0 lin:     [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}] (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
