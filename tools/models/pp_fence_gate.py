# SPDX-License-Identifier: CC0-1.0
"""Modular 4.000 m wooden alpine pasture / farm gate (`pp_fence_gate`) for Penguin Pass.

Drops seamlessly into the exact 4.000 m `gate_col` opening of `pp_fence` pens
(`build_fence_pen` in `crates/pp-godot/src/world/landmarks.rs`), matching
`pp_fence.gltf` and `pp_fence_post.gltf` in span, rail heights, timber grain,
and Stylized Graphic Travel-Poster craftsmanship (`docs/art-direction.md`,
`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Exact 4.000 m modular width along Blender X (`-2.000 .. +2.000 m`).
- Two stout 8-sided chamfered gate hinge/latch anchor posts centered at
  `X = -1.900 m` and `X = +1.900 m` (`hx = hy = 0.100 m` at buried base and
  overhanging weather cap collar -> exact `±2.000 m` outer extent), rising to
  `Z = +1.400 m` pyramidal timber weather caps with forged-iron cap bands and
  chunky through-bolts, plunging cleanly to `Z = -0.800 m` buried footings
  with closed bottom caps (`origin_at_base: false`, `lift_m: 0.0`).
- Twin-leaf cross-braced alpine timber farm gate (`X = -1.755 .. +1.755 m`):
  - Two symmetrical `1.739 m` leaves separated by a crisp `3.2 cm` center
    reveal gap (`X = -0.016 .. +0.016 m`) and `5.2 cm` hinge gaps at each post.
  - Bottom ground clearance `16.0 cm` under stiles (`17.0 cm` under bottom
    rail) so the gate reads unmistakably as a swinging pasture gate above grass.
  - Four chamfered 6-sided horizontal timber rails per leaf (`Z = 0.215, 0.450,
    0.690, 0.940 m`), locking directly onto `pp_fence`'s `0.44 m` & `0.90 m`
    rail lines, framed by vertical chamfered hinge stiles (`Z = 1.170 m`) and
    center meeting stiles (`Z = 1.120 m`).
  - Chunky diagonal Z-braces on both leaves rising from bottom hinge corners to
    top center stiles in a bold alpine chevron.
  - Four forged-iron strap hinges & pintles (post pintle bracket, hexagonal
    barrel knuckle pin, tapered front & rear iron straps, forged through-bolts).
  - Central forged-iron sliding latch bar with upturned handle, twin keeper
    staples, rear strike bar & through-bolts, top gravity drop-latch across the
    center reveal gap, and chunky hanging pasture lock chain links.
- Read-only shared textures from `godot/assets/penguin-pass/textures/`:
  - `../textures/mat_alpine_wood.png` (matching `pp_fence.gltf`!)
  - `../textures/mat_forged_iron.png`
- Smooth shading (`face.smooth = True`) + selective 42 deg `EDGE_SPLIT`.
- Strictly verifies 0 inverted closed shells, 0 open shells, 0 normal
  mismatches, linear `COLOR_0 >= 0.27`, zero `COLOR_1`, `OPAQUE`,
  `doubleSided: false`, `roughnessFactor: 0.96`, `metallicFactor: 0.0`,
  `KHR_materials_specular: 0.0`, deduplicated `images[]` / `textures[]`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fence_gate.py"
"""

from __future__ import annotations

from collections import defaultdict
import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_fence_gate"

# ---------------------------------------------------------------------------
# Exact modular dimensions (matching pp_fence.gltf to the millimetre)
# ---------------------------------------------------------------------------

GATE_HALF_LEN = 2.000      # Exact 4.000 m modular tile span along X (-2.000..+2.000)
POST_ROOT_Z = -0.800       # Buried footing depth matching pp_fence & pp_fence_post
POST_CX = 1.900            # Gate anchor post centers at X = +-1.900 m
POST_APEX_Z = 1.400        # Stout hero gate post pyramid peak (above 1.12 m fence)

GATE_BOTTOM_Z = 0.160      # Crisp 16 cm ground clearance under stiles
HINGE_STILE_TOP_Z = 1.170  # Outer hinge stile cap peak
MID_STILE_TOP_Z = 1.120    # Center meeting stile cap peak (echoes pp_fence 1.12 m)

# Horizontal rail center heights (rails #2 @ 0.450 & #4 @ 0.940 align with pp_fence 0.44 & 0.90)
RAIL_ZS = (0.215, 0.450, 0.690, 0.940)
RAIL_HALF_HS = (0.045, 0.042, 0.042, 0.054)   # Chunkier top & bottom frame rails
RAIL_HALF_YS = (0.033, 0.031, 0.031, 0.037)   # Narrower than stiles (0.048) & Z-brace (0.040)

ROUGHNESS_MATTE = 0.96

# Read-only canonical shared textures (ZERO new PNGs, ZERO overwrites!)
TEX_FILES = {
    "wood": "mat_alpine_wood.png",
    "iron": "mat_forged_iron.png",
}

MATERIAL_DEFS = [
    ("Timber", "wood"),
    ("ForgedIron", "iron"),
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


def lerp_rgba(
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


def mul_rgba(
    c: tuple[float, float, float, float],
    tint: tuple[float, float, float],
) -> tuple[float, float, float, float]:
    # Enforce sRGB floor >= 0.60 so linear COLOR_0 stays >= 0.318 (strictly >= 0.27)
    return (
        max(0.60, clamp01(c[0] * tint[0])),
        max(0.60, clamp01(c[1] * tint[1])),
        max(0.60, clamp01(c[2] * tint[2])),
        1.0,
    )


def _shade_by_normal(
    n: Vector,
    col_top: tuple[float, float, float, float],
    col_side: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """Smooth directional travel-poster shading: sunlit top, cedar side, cool underside."""
    if n.z >= 0.0:
        return lerp_rgba(col_side, col_top, n.z ** 0.75)
    return lerp_rgba(col_side, col_bot, (-n.z) ** 0.80)


def _wood_u_lane(t01: float, lane: int) -> float:
    """Keep U cleanly inside one of the 4 plank lanes of mat_alpine_wood.png
    so dark vertical seam lines never cut awkwardly across narrow timber members."""
    lane = lane % 4
    u0 = lane * 0.25 + 0.036
    u1 = (lane + 1) * 0.25 - 0.036
    return u0 + clamp01(t01) * (u1 - u0)


# ---------------------------------------------------------------------------
# Read-only shared matte materials (texture * COLOR_0)
# ---------------------------------------------------------------------------


def make_materials() -> tuple[list[bpy.types.Material], dict[str, int]]:
    mats: list[bpy.types.Material] = []
    idx_by_name: dict[str, int] = {}
    images: dict[str, bpy.types.Image] = {}

    for key, fname in TEX_FILES.items():
        path = os.path.join(TEX_DIR, fname)
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Required shared texture missing: {path}")
        img = bpy.data.images.load(path, check_existing=True)
        img.name = fname
        images[key] = img

    for i, (mname, tkey) in enumerate(MATERIAL_DEFS):
        mat = bpy.data.materials.new(mname)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = ROUGHNESS_MATTE
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0

        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = images[tkey]

        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "COLOR_0"

        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0

        nt.links.new(tex.outputs["Color"], mix.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        mats.append(mat)
        idx_by_name[mname] = i

    return mats, idx_by_name


# ---------------------------------------------------------------------------
# Per-shell outward-wound BMesh builders (smooth shading + selective creases)
# ---------------------------------------------------------------------------


def _face_normal_verts(verts: list[bmesh.types.BMVert]) -> Vector:
    a = verts[1].co - verts[0].co
    b = verts[2].co - verts[0].co
    n = a.cross(b)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _ensure_shell_outward(faces: list[bmesh.types.BMFace]) -> None:
    """Verify signed volume of a closed face shell and flip ONLY if negative."""
    vol6 = 0.0
    for f in faces:
        vs = f.verts
        if len(vs) < 3:
            continue
        p0 = vs[0].co
        for k in range(1, len(vs) - 1):
            vol6 += p0.dot(vs[k].co.cross(vs[k + 1].co))
    if vol6 < 0.0:
        for f in faces:
            f.normal_flip()


def _add_shell_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: list[bmesh.types.BMVert],
    uvs: list[tuple[float, float]],
    cols: list[tuple[float, float, float, float]],
    expected_normal: Vector,
    material: int = 0,
) -> bmesh.types.BMFace:
    """Add one manifold face using existing shared BMVerts; aligns winding to expected_normal."""
    vs = list(verts)
    us = list(uvs)
    cs = list(cols)
    exp = expected_normal.normalized() if expected_normal.length > 1e-8 else Vector((0, 0, 1))
    if _face_normal_verts(vs).dot(exp) < 0.0:
        vs.reverse()
        us.reverse()
        cs.reverse()
    face = bm.faces.new(vs)
    face.material_index = material
    face.smooth = True
    for loop, uv_val, c_val in zip(face.loops, us, cs):
        loop[uv_layer].uv = uv_val
        loop[col_layer] = c_val
    return face


def _chamfer_ring_coords(
    cx: float,
    cy: float,
    hx: float,
    hy: float,
    chamfer: float,
    z: float,
) -> list[Vector]:
    """8-vertex CCW chamfered timber cross-section ring at height Z."""
    c = min(chamfer, hx * 0.44, hy * 0.44)
    raw = [
        (-hx + c, -hy),
        (hx - c, -hy),
        (hx, -hy + c),
        (hx, hy - c),
        (hx - c, hy),
        (-hx + c, hy),
        (-hx, hy - c),
        (-hx, -hy + c),
    ]
    return [Vector((cx + dx, cy + dy, z)) for dx, dy in raw]


def add_chamfered_post(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    rings_spec: list[tuple[float, float, float, float, tuple[float, float, float, float]]],
    apex_z: float,
    col_apex: tuple[float, float, float, float],
    lane: int = 0,
    uv_v_scale: float = 0.65,
    material: int = 0,
) -> None:
    """Watertight 8-sided chamfered timber post with beveled pyramidal weather cap."""
    n_sides = 8
    ring_verts: list[list[bmesh.types.BMVert]] = []
    ring_zs: list[float] = []
    ring_cols: list[tuple[float, float, float, float]] = []
    faces: list[bmesh.types.BMFace] = []

    for z, hx, hy, ch, c_ring in rings_spec:
        coords = _chamfer_ring_coords(cx, cy, hx, hy, ch, z)
        ring_verts.append([bm.verts.new(p) for p in coords])
        ring_zs.append(z)
        ring_cols.append(c_ring)

    z_base = ring_zs[0]

    # Closed bottom cap (fan-triangulated on shared ring_verts[0])
    r0 = ring_verts[0]
    c_root = ring_cols[0]
    for i in range(1, n_sides - 1):
        tri = [r0[0], r0[i + 1], r0[i]]
        uvs = [(_wood_u_lane(0.25 + 0.5 * (idx / 2.0), lane), 0.15 + 0.15 * idx) for idx in range(3)]
        faces.append(
            _add_shell_face(bm, uv_layer, col_layer, tri, uvs, [c_root] * 3, Vector((0, 0, -1)), material)
        )

    # Side lofts between consecutive rings
    for k in range(len(ring_verts) - 1):
        ra, rb = ring_verts[k], ring_verts[k + 1]
        za, zb = ring_zs[k], ring_zs[k + 1]
        ca, cb = ring_cols[k], ring_cols[k + 1]
        va = (za - z_base) * uv_v_scale
        vb = (zb - z_base) * uv_v_scale
        for i in range(n_sides):
            j = (i + 1) % n_sides
            quad = [ra[i], ra[j], rb[j], rb[i]]
            mid = (ra[i].co + ra[j].co + rb[j].co + rb[i].co) * 0.25
            radial = Vector((mid.x - cx, mid.y - cy, 0.0))
            n_cand = _face_normal_verts(quad)
            if abs(zb - za) < 1e-4:
                r_a = math.hypot(ra[i].co.x - cx, ra[i].co.y - cy)
                r_b = math.hypot(rb[i].co.x - cx, rb[i].co.y - cy)
                exp = Vector((0.0, 0.0, -1.0 if r_b > r_a else 1.0))
            else:
                exp = n_cand if n_cand.dot(radial) >= 0.0 else -n_cand

            face_tint = (1.0, 1.0, 1.0)
            if exp.z < -0.35:
                face_tint = (0.78, 0.80, 0.86)
            elif exp.z > 0.35:
                face_tint = (1.05, 1.03, 0.99)
            elif abs(exp.x) > 0.45 and abs(exp.y) > 0.45:
                face_tint = (1.03, 1.01, 0.98) if exp.y > 0.0 else (0.95, 0.96, 0.99)

            ca_f = mul_rgba(ca, face_tint)
            cb_f = mul_rgba(cb, face_tint)
            u0 = _wood_u_lane((i % 2) * 0.5, lane + (i // 2))
            u1 = _wood_u_lane((i % 2) * 0.5 + 0.5, lane + (i // 2))
            uvs = [(u0, va), (u1, va), (u1, vb), (u0, vb)]
            faces.append(
                _add_shell_face(bm, uv_layer, col_layer, quad, uvs, [ca_f, ca_f, cb_f, cb_f], exp, material)
            )

    # Beveled pyramidal weather cap
    r_top = ring_verts[-1]
    z_top = ring_zs[-1]
    c_top_base = lerp_rgba(ring_cols[-1], col_apex, 0.45)
    v_apex = bm.verts.new(Vector((cx, cy, apex_z)))
    vt_a = (z_top - z_base) * uv_v_scale
    vt_b = (apex_z - z_base) * uv_v_scale

    for i in range(n_sides):
        j = (i + 1) % n_sides
        tri = [r_top[i], r_top[j], v_apex]
        mid = (r_top[i].co + r_top[j].co + v_apex.co) / 3.0
        out_hint = Vector((mid.x - cx, mid.y - cy, 0.65)).normalized()
        u0 = _wood_u_lane(0.15, lane + (i // 2))
        u1 = _wood_u_lane(0.85, lane + (i // 2))
        uvs = [(u0, vt_a), (u1, vt_a), (0.5 * (u0 + u1), vt_b)]
        faces.append(
            _add_shell_face(
                bm, uv_layer, col_layer, tri, uvs, [c_top_base, c_top_base, col_apex], out_hint, material
            )
        )

    _ensure_shell_outward(faces)


def add_chamfered_prism_z(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    hx: float,
    hy: float,
    chamfer: float,
    col_top: tuple[float, float, float, float],
    col_side: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
    material: int,
    uv_scale: float = 1.6,
) -> None:
    """Closed 8-sided chamfered vertical prism (used for forged-iron post cap bands)."""
    n_sides = 8
    r_bot = [bm.verts.new(p) for p in _chamfer_ring_coords(cx, cy, hx, hy, chamfer, z0)]
    r_top = [bm.verts.new(p) for p in _chamfer_ring_coords(cx, cy, hx, hy, chamfer, z1)]
    faces: list[bmesh.types.BMFace] = []

    for i in range(1, n_sides - 1):
        tri_b = [r_bot[0], r_bot[i + 1], r_bot[i]]
        uvs_b = [(v.co.x * uv_scale, v.co.y * uv_scale) for v in tri_b]
        faces.append(
            _add_shell_face(bm, uv_layer, col_layer, tri_b, uvs_b, [col_bot] * 3, Vector((0, 0, -1)), material)
        )
        tri_t = [r_top[0], r_top[i], r_top[i + 1]]
        uvs_t = [(v.co.x * uv_scale, v.co.y * uv_scale) for v in tri_t]
        faces.append(
            _add_shell_face(bm, uv_layer, col_layer, tri_t, uvs_t, [col_top] * 3, Vector((0, 0, 1)), material)
        )

    for i in range(n_sides):
        j = (i + 1) % n_sides
        quad = [r_bot[i], r_bot[j], r_top[j], r_top[i]]
        mid = (r_bot[i].co + r_bot[j].co + r_top[j].co + r_top[i].co) * 0.25
        out_n = Vector((mid.x - cx, mid.y - cy, 0.0)).normalized()
        c_lo = lerp_rgba(col_bot, col_side, 0.65)
        c_hi = lerp_rgba(col_side, col_top, 0.35)
        u0 = (i / n_sides) * 1.2
        u1 = ((i + 1) / n_sides) * 1.2
        uvs = [(u0, z0 * uv_scale), (u1, z0 * uv_scale), (u1, z1 * uv_scale), (u0, z1 * uv_scale)]
        faces.append(
            _add_shell_face(bm, uv_layer, col_layer, quad, uvs, [c_lo, c_lo, c_hi, c_hi], out_n, material)
        )

    _ensure_shell_outward(faces)


def _hex_beam_ring(
    center: Vector,
    right: Vector,
    up: Vector,
    hy: float,
    hz: float,
    bevel_frac: float = 0.24,
) -> list[Vector]:
    """Symmetric 6-sided chamfered timber beam profile matching pp_fence rails."""
    by = hy * (1.0 - bevel_frac)
    pts_2d = [
        (-by, -hz),
        (by, -hz),
        (hy, 0.0),
        (by, hz),
        (-by, hz),
        (-hy, 0.0),
    ]
    return [center + right * ly + up * lz for ly, lz in pts_2d]


def add_hewn_beam(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    hy: float,
    hz: float,
    col_top: tuple[float, float, float, float],
    col_side: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
    lane: int = 0,
    uv_v_scale: float = 0.45,
    material: int = 0,
    ao_ends: float = 0.94,
) -> None:
    """Watertight 6-sided chamfered timber rail or diagonal Z-brace from p0 to p1."""
    n_sides = 6
    t = (p1 - p0)
    length = t.length
    t.normalize()
    right = Vector((0.0, 1.0, 0.0))
    up = t.cross(right)
    if up.length < 1e-6:
        right = Vector((1.0, 0.0, 0.0))
        up = t.cross(right)
    up.normalize()
    if up.z < 0.0:
        up = -up
        right = -right

    r0 = [bm.verts.new(p) for p in _hex_beam_ring(p0, right, up, hy, hz)]
    r1 = [bm.verts.new(p) for p in _hex_beam_ring(p1, right, up, hy, hz)]
    faces: list[bmesh.types.BMFace] = []

    v0, v1 = 0.0, length * uv_v_scale
    seg_mid = 0.5 * (p0 + p1)
    for i in range(n_sides):
        j = (i + 1) % n_sides
        quad = [r0[i], r0[j], r1[j], r1[i]]
        f_mid = (r0[i].co + r0[j].co + r1[j].co + r1[i].co) * 0.25
        out_n = (f_mid - seg_mid).normalized()
        base_c = _shade_by_normal(out_n, col_top, col_side, col_bot)
        ca = mul_rgba(base_c, (ao_ends, ao_ends, ao_ends))
        cb = mul_rgba(base_c, (ao_ends, ao_ends, ao_ends))
        u0 = _wood_u_lane((i / n_sides), lane)
        u1 = _wood_u_lane(((i + 1) / n_sides), lane)
        uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
        faces.append(
            _add_shell_face(bm, uv_layer, col_layer, quad, uvs, [ca, ca, cb, cb], out_n, material)
        )

    c_end = mul_rgba(col_side, (0.88, 0.87, 0.88))
    for i in range(1, n_sides - 1):
        tri0 = [r0[0], r0[i + 1], r0[i]]
        uvs0 = [(_wood_u_lane(0.2 + 0.3 * idx, lane), 0.12) for idx in range(3)]
        faces.append(
            _add_shell_face(bm, uv_layer, col_layer, tri0, uvs0, [c_end] * 3, -t, material)
        )
        tri1 = [r1[0], r1[i], r1[i + 1]]
        uvs1 = [(_wood_u_lane(0.2 + 0.3 * idx, lane), 0.82) for idx in range(3)]
        faces.append(
            _add_shell_face(bm, uv_layer, col_layer, tri1, uvs1, [c_end] * 3, t, material)
        )

    _ensure_shell_outward(faces)


def add_hex_cylinder_z(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    radius: float,
    col_top: tuple[float, float, float, float],
    col_side: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
    material: int,
    uv_scale: float = 2.0,
) -> None:
    """Watertight 6-sided vertical cylinder (forged-iron hinge knuckle barrels & pins)."""
    n_sides = 6
    r0 = []
    r1 = []
    for i in range(n_sides):
        ang = (2.0 * math.pi * i) / n_sides
        dx = math.cos(ang) * radius
        dy = math.sin(ang) * radius
        r0.append(bm.verts.new(Vector((cx + dx, cy + dy, z0))))
        r1.append(bm.verts.new(Vector((cx + dx, cy + dy, z1))))

    faces: list[bmesh.types.BMFace] = []
    for i in range(1, n_sides - 1):
        tri_b = [r0[0], r0[i + 1], r0[i]]
        uvs_b = [(v.co.x * uv_scale, v.co.y * uv_scale) for v in tri_b]
        faces.append(
            _add_shell_face(bm, uv_layer, col_layer, tri_b, uvs_b, [col_bot] * 3, Vector((0, 0, -1)), material)
        )
        tri_t = [r1[0], r1[i], r1[i + 1]]
        uvs_t = [(v.co.x * uv_scale, v.co.y * uv_scale) for v in tri_t]
        faces.append(
            _add_shell_face(bm, uv_layer, col_layer, tri_t, uvs_t, [col_top] * 3, Vector((0, 0, 1)), material)
        )

    for i in range(n_sides):
        j = (i + 1) % n_sides
        quad = [r0[i], r0[j], r1[j], r1[i]]
        mid = (r0[i].co + r0[j].co + r1[j].co + r1[i].co) * 0.25
        out_n = Vector((mid.x - cx, mid.y - cy, 0.0)).normalized()
        c_lo = lerp_rgba(col_bot, col_side, 0.65)
        c_hi = lerp_rgba(col_side, col_top, 0.45)
        uvs = [(i / n_sides, z0 * uv_scale), ((i + 1) / n_sides, z0 * uv_scale),
               ((i + 1) / n_sides, z1 * uv_scale), (i / n_sides, z1 * uv_scale)]
        faces.append(
            _add_shell_face(bm, uv_layer, col_layer, quad, uvs, [c_lo, c_lo, c_hi, c_hi], out_n, material)
        )

    _ensure_shell_outward(faces)


def add_tapered_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    hy0: float,
    hz0: float,
    hy1: float,
    hz1: float,
    col_top: tuple[float, float, float, float],
    col_side: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
    material: int,
    uv_scale: float = 1.8,
) -> None:
    """Watertight 12-triangle rectangular/tapered bar from p0 to p1 (iron straps, bars, bolts, links)."""
    t = p1 - p0
    length = t.length
    t.normalize()
    ref = Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    right = t.cross(ref).normalized()
    up = right.cross(t).normalized()
    if up.z < 0.0 and abs(t.z) < 0.92:
        up = -up
        right = -right

    def ring(center: Vector, ry: float, rz: float) -> list[bmesh.types.BMVert]:
        pts = [
            center - right * ry - up * rz,
            center + right * ry - up * rz,
            center + right * ry + up * rz,
            center - right * ry + up * rz,
        ]
        return [bm.verts.new(p) for p in pts]

    r0 = ring(p0, hy0, hz0)
    r1 = ring(p1, hy1, hz1)
    faces: list[bmesh.types.BMFace] = []
    seg_mid = 0.5 * (p0 + p1)

    for i in range(4):
        j = (i + 1) % 4
        quad = [r0[i], r0[j], r1[j], r1[i]]
        f_mid = (r0[i].co + r0[j].co + r1[j].co + r1[i].co) * 0.25
        out_n = (f_mid - seg_mid).normalized()
        c_face = _shade_by_normal(out_n, col_top, col_side, col_bot)
        uvs = [(i * 0.25, 0.0), ((i + 1) * 0.25, 0.0),
               ((i + 1) * 0.25, length * uv_scale), (i * 0.25, length * uv_scale)]
        faces.append(
            _add_shell_face(bm, uv_layer, col_layer, quad, uvs, [c_face] * 4, out_n, material)
        )

    c_end = lerp_rgba(col_bot, col_side, 0.65)
    uv_end = [(0.1, 0.1), (0.3, 0.1), (0.3, 0.3), (0.1, 0.3)]
    faces.append(
        _add_shell_face(bm, uv_layer, col_layer, [r0[0], r0[3], r0[2], r0[1]], uv_end, [c_end] * 4, -t, material)
    )
    faces.append(
        _add_shell_face(bm, uv_layer, col_layer, [r1[0], r1[1], r1[2], r1[3]], uv_end, [c_end] * 4, t, material)
    )

    _ensure_shell_outward(faces)


def add_diamond_bolt_y(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cz: float,
    half_len_y: float,
    radius: float,
    col_top: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
    material: int,
) -> None:
    """Watertight 12-tri forged-iron coach through-bolt piercing cleanly along Y
    so crisp diamond bolt heads read proudly on BOTH front (+Y) and rear (-Y) faces."""
    offs = [(0.0, -radius), (radius, 0.0), (0.0, radius), (-radius, 0.0)]
    r_back = [bm.verts.new(Vector((cx + dx, -half_len_y, cz + dz))) for dx, dz in offs]
    r_front = [bm.verts.new(Vector((cx + dx, half_len_y, cz + dz))) for dx, dz in offs]
    faces: list[bmesh.types.BMFace] = []

    for i in range(4):
        j = (i + 1) % 4
        quad = [r_back[i], r_back[j], r_front[j], r_front[i]]
        mid = (r_back[i].co + r_back[j].co + r_front[j].co + r_front[i].co) * 0.25
        out_n = Vector((mid.x - cx, 0.0, mid.z - cz)).normalized()
        c_face = col_top if out_n.z > 0.0 else col_bot
        uvs = [(i * 0.25, 0.1), ((i + 1) * 0.25, 0.1), ((i + 1) * 0.25, 0.4), (i * 0.25, 0.4)]
        faces.append(_add_shell_face(bm, uv_layer, col_layer, quad, uvs, [c_face] * 4, out_n, material))

    c_end = lerp_rgba(col_bot, col_top, 0.65)
    uv_e = [(0.15, 0.15), (0.35, 0.15), (0.35, 0.35), (0.15, 0.35)]
    faces.append(
        _add_shell_face(bm, uv_layer, col_layer, [r_back[0], r_back[1], r_back[2], r_back[3]], uv_e, [c_end] * 4, Vector((0, -1, 0)), material)
    )
    faces.append(
        _add_shell_face(bm, uv_layer, col_layer, [r_front[0], r_front[3], r_front[2], r_front[1]], uv_e, [c_end] * 4, Vector((0, 1, 0)), material)
    )
    _ensure_shell_outward(faces)


# ---------------------------------------------------------------------------
# Main Model Builder: pp_fence_gate
# ---------------------------------------------------------------------------


def build_fence_gate(
    mats: list[bpy.types.Material],
    idx: dict[str, int],
) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    m_wood = idx["Timber"]
    m_iron = idx["ForgedIron"]

    # Palette calibrated directly against pp_fence.gltf (mat_alpine_wood.png * COLOR_0)
    # Every sRGB channel stays >= 0.60 -> exported linear COLOR_0 stays >= 0.318 >= 0.27!
    c_post_root = (0.61, 0.60, 0.62, 1.0)
    c_post_gnd = (0.68, 0.65, 0.64, 1.0)
    c_post_shaft = (0.85, 0.81, 0.76, 1.0)
    c_post_collar = (0.93, 0.89, 0.83, 1.0)
    c_post_apex = (0.99, 0.96, 0.90, 1.0)

    c_stile_bot = (0.78, 0.74, 0.70, 1.0)
    c_stile_top = (0.89, 0.84, 0.77, 1.0)
    c_stile_apex = (0.98, 0.95, 0.88, 1.0)

    c_rail_top = (0.99, 0.95, 0.87, 1.0)
    c_rail_side = (0.93, 0.87, 0.78, 1.0)
    c_rail_bot = (0.65, 0.67, 0.73, 1.0)

    # Diagonal Z-brace: warm golden-umber contrast against horizontal rails
    c_brace_top = (0.96, 0.90, 0.80, 1.0)
    c_brace_side = (0.86, 0.80, 0.71, 1.0)
    c_brace_bot = (0.63, 0.65, 0.71, 1.0)

    # Forged iron: readable cool matte slate-charcoal (never crushed black)
    c_iron_top = (0.99, 0.98, 0.97, 1.0)
    c_iron_side = (0.86, 0.88, 0.93, 1.0)
    c_iron_bot = (0.72, 0.75, 0.82, 1.0)

    # -----------------------------------------------------------------------
    # 1) Two Stout Chamfered Gate Anchor Posts (X = -1.900 & +1.900 m)
    #    Outer extent hits EXACT X = +-2.000 m at buried footing & cap collar.
    #    Buried roots plunge solidly to Z = -0.800 m with closed bottom caps.
    # -----------------------------------------------------------------------
    for p_idx, sx in enumerate((-1.0, 1.0)):
        px = sx * POST_CX
        rings = [
            (POST_ROOT_Z, 0.100, 0.100, 0.023, c_post_root),   # exact +-2.000 m root
            (0.000,       0.097, 0.097, 0.022, c_post_gnd),    # ground contact AO
            (1.180,       0.092, 0.092, 0.021, c_post_shaft),  # stout 18.4 cm shaft
            (1.258,       0.100, 0.100, 0.023, c_post_collar), # overhanging collar (exact +-2.000)
            (1.300,       0.098, 0.098, 0.022, c_post_collar), # cap eaves shoulder
        ]
        add_chamfered_post(
            bm, uv, col, px, 0.0, rings, POST_APEX_Z, c_post_apex,
            lane=p_idx * 2, uv_v_scale=0.64, material=m_wood,
        )

        # Forged-iron post cap band hugging upper neck beneath overhanging timber cap
        add_chamfered_prism_z(
            bm, uv, col, px, 0.0, 1.182, 1.240, 0.097, 0.097, 0.022,
            c_iron_top, c_iron_side, c_iron_bot, material=m_iron, uv_scale=2.2,
        )
        # Chunky forged-iron through-bolt pinning the cap band (protrudes both +Y & -Y)
        add_diamond_bolt_y(
            bm, uv, col, px, 1.211, 0.111, 0.017, c_iron_top, c_iron_bot, material=m_iron,
        )

    # -----------------------------------------------------------------------
    # 2) Twin-Leaf Cross-Braced Alpine Timber Gate (X = -1.755 .. +1.755 m)
    #    - 5.2 cm daylight hinge gaps at each post (showing pintles & hinges)
    #    - 3.2 cm crisp center vertical reveal gap at X = 0.000
    #    - 16.0 cm ground clearance under stiles (17.0 cm under bottom rails)
    # -----------------------------------------------------------------------
    for leaf_idx, sx in enumerate((-1.0, 1.0)):
        # Outer hinge stile (cx = +-1.700, width 11.0 cm -> outer edge +-1.755 m)
        hinge_cx = sx * 1.700
        hinge_rings = [
            (GATE_BOTTOM_Z,         0.055, 0.048, 0.012, c_stile_bot),
            (HINGE_STILE_TOP_Z - 0.055, 0.055, 0.048, 0.012, c_stile_top),
        ]
        add_chamfered_post(
            bm, uv, col, hinge_cx, 0.0, hinge_rings, HINGE_STILE_TOP_Z, c_stile_apex,
            lane=(leaf_idx + 1) % 4, uv_v_scale=0.68, material=m_wood,
        )

        # Center meeting stile (cx = +-0.068, width 10.4 cm -> inner edge +-0.016 m)
        mid_cx = sx * 0.068
        mid_rings = [
            (GATE_BOTTOM_Z,       0.052, 0.046, 0.011, c_stile_bot),
            (MID_STILE_TOP_Z - 0.050, 0.052, 0.046, 0.011, c_stile_top),
        ]
        add_chamfered_post(
            bm, uv, col, mid_cx, 0.0, mid_rings, MID_STILE_TOP_Z, c_stile_apex,
            lane=(leaf_idx + 3) % 4, uv_v_scale=0.68, material=m_wood,
        )

        # Four chamfered 6-sided horizontal timber rails spanning hinge stile to center stile
        # Ends embed 1.8 cm cleanly inside both stiles (zero gap, zero coplanar z-fighting)
        x_outer = sx * 1.662
        x_inner = sx * 0.102
        p_left_x, p_right_x = (x_outer, x_inner) if sx < 0 else (x_inner, x_outer)

        for r_idx, (rz, rhz, rhy) in enumerate(zip(RAIL_ZS, RAIL_HALF_HS, RAIL_HALF_YS)):
            add_hewn_beam(
                bm, uv, col,
                Vector((p_left_x, 0.0, rz)),
                Vector((p_right_x, 0.0, rz)),
                hy=rhy, hz=rhz,
                col_top=c_rail_top, col_side=c_rail_side, col_bot=c_rail_bot,
                lane=(leaf_idx * 2 + r_idx) % 4, uv_v_scale=0.46, material=m_wood,
            )

        # Chunky diagonal Z-brace rising from bottom hinge corner to top center stile
        # hy = 0.040 > rails (0.031..0.037) and < stiles (0.046..0.048) -> proud relief, zero z-fighting!
        brace_p0 = Vector((sx * 1.655, 0.0, RAIL_ZS[0] + 0.025))
        brace_p1 = Vector((sx * 0.108, 0.0, RAIL_ZS[-1] - 0.015))
        add_hewn_beam(
            bm, uv, col, brace_p0, brace_p1,
            hy=0.040, hz=0.048,
            col_top=c_brace_top, col_side=c_brace_side, col_bot=c_brace_bot,
            lane=(leaf_idx + 2) % 4, uv_v_scale=0.48, material=m_wood,
        )

        # -------------------------------------------------------------------
        # 3) Two Forged-Iron Strap Hinges & Pintles per leaf (top & bottom rails)
        # -------------------------------------------------------------------
        for h_z, h_rhy in ((RAIL_ZS[0], RAIL_HALF_YS[0]), (RAIL_ZS[-1], RAIL_HALF_YS[-1])):
            # Pintle L-bracket anchored solidly into inner face of gate post
            pintle_x0 = sx * 1.835   # embedded 2.8 cm into gate post shaft
            pintle_x1 = sx * 1.778   # reaches vertical pintle axis
            add_tapered_box(
                bm, uv, col,
                Vector((pintle_x0, 0.0, h_z)),
                Vector((pintle_x1, 0.0, h_z)),
                hy0=0.026, hz0=0.034, hy1=0.022, hz1=0.028,
                col_top=c_iron_top, col_side=c_iron_side, col_bot=c_iron_bot,
                material=m_iron,
            )

            # Vertical hexagonal forged-iron hinge knuckle & pintle pin in the 5.2 cm gap
            add_hex_cylinder_z(
                bm, uv, col,
                cx=sx * 1.780, cy=0.0,
                z0=h_z - 0.058, z1=h_z + 0.058,
                radius=0.022,
                col_top=c_iron_top, col_side=c_iron_side, col_bot=c_iron_bot,
                material=m_iron,
            )

            # Front (+Y) and Rear (-Y) tapered forged-iron strap arms wrapping hinge stile & rail
            # Tip hugs the exact rail half-thickness (h_rhy + 0.004) so there is zero floating gap!
            tip_y = h_rhy + 0.004
            for sy in (-1.0, 1.0):
                add_tapered_box(
                    bm, uv, col,
                    Vector((sx * 1.782, sy * 0.050, h_z)),
                    Vector((sx * 1.360, sy * tip_y, h_z)),
                    hy0=0.011, hz0=0.029, hy1=0.009, hz1=0.017,
                    col_top=c_iron_top, col_side=c_iron_side, col_bot=c_iron_bot,
                    material=m_iron,
                )

            # Two forged-iron coach through-bolts pinning front & back straps through stile/rail
            for bx, by_half in ((sx * 1.695, 0.068), (sx * 1.465, tip_y + 0.016)):
                add_diamond_bolt_y(
                    bm, uv, col, bx, h_z, by_half, 0.015,
                    c_iron_top, c_iron_bot, material=m_iron,
                )

    # -----------------------------------------------------------------------
    # 4) Central Forged-Iron Sliding Bar, Rear Strike, Top Drop-Latch & Chain
    #    Spans cleanly across the 3.2 cm center reveal gap (360-deg craft!)
    # -----------------------------------------------------------------------
    latch_z = 0.815  # Cleanly between rail #3 (0.690) and top rail #4 (0.940)

    # Front (+Y) horizontal forged-iron sliding latch bar crossing the center gap
    add_tapered_box(
        bm, uv, col,
        Vector((-0.230, 0.062, latch_z)),
        Vector((0.175, 0.062, latch_z)),
        hy0=0.011, hz0=0.020, hy1=0.011, hz1=0.018,
        col_top=c_iron_top, col_side=c_iron_side, col_bot=c_iron_bot,
        material=m_iron,
    )
    # Clean vertical forged handle grip on left end of sliding bar (clear of diagonal Z-brace)
    add_tapered_box(
        bm, uv, col,
        Vector((-0.222, 0.064, latch_z - 0.016)),
        Vector((-0.226, 0.070, latch_z + 0.078)),
        hy0=0.013, hz0=0.015, hy1=0.015, hz1=0.017,
        col_top=c_iron_top, col_side=c_iron_side, col_bot=c_iron_bot,
        material=m_iron,
    )
    # Two front forged-iron keeper staples straddling the sliding bar on both center stiles
    for sx in (-1.0, 1.0):
        add_tapered_box(
            bm, uv, col,
            Vector((sx * 0.072, 0.036, latch_z)),
            Vector((sx * 0.072, 0.084, latch_z)),
            hy0=0.022, hz0=0.038, hy1=0.019, hz1=0.033,
            col_top=c_iron_top, col_side=c_iron_side, col_bot=c_iron_bot,
            material=m_iron,
        )

    # Rear (-Y) matching forged-iron back-plate strike bar & twin through-bolts
    add_tapered_box(
        bm, uv, col,
        Vector((-0.145, -0.056, latch_z)),
        Vector((0.145, -0.056, latch_z)),
        hy0=0.010, hz0=0.022, hy1=0.010, hz1=0.022,
        col_top=c_iron_top, col_side=c_iron_side, col_bot=c_iron_bot,
        material=m_iron,
    )
    for sx in (-1.0, 1.0):
        add_diamond_bolt_y(
            bm, uv, col, sx * 0.072, latch_z, 0.073, 0.014,
            c_iron_top, c_iron_bot, material=m_iron,
        )

    # Top forged-iron gravity drop-latch bar across center reveal gap (Z = 1.035 m)
    # Visible clearly in silhouette from BOTH front and rear!
    drop_z = 1.035
    add_tapered_box(
        bm, uv, col,
        Vector((-0.118, 0.0, drop_z + 0.008)),
        Vector((0.118, 0.0, drop_z - 0.006)),
        hy0=0.056, hz0=0.018, hy1=0.056, hz1=0.016,
        col_top=c_iron_top, col_side=c_iron_side, col_bot=c_iron_bot,
        material=m_iron,
    )
    # Pivot boss on left meeting stile & upright catch hook on right meeting stile
    add_diamond_bolt_y(
        bm, uv, col, -0.072, drop_z + 0.006, 0.068, 0.016,
        c_iron_top, c_iron_bot, material=m_iron,
    )
    add_tapered_box(
        bm, uv, col,
        Vector((0.072, 0.0, drop_z - 0.032)),
        Vector((0.072, 0.0, drop_z + 0.040)),
        hy0=0.063, hz0=0.018, hy1=0.063, hz1=0.015,
        col_top=c_iron_top, col_side=c_iron_side, col_bot=c_iron_bot,
        material=m_iron,
    )

    # Chunky forged-iron draped locking chain (3 tight interlocking chain segments below latch)
    chain_pts = [
        (Vector((-0.074, 0.058, latch_z - 0.026)), Vector((-0.032, 0.065, latch_z - 0.114))),
        (Vector((-0.042, 0.065, latch_z - 0.110)), Vector((0.042, 0.065, latch_z - 0.110))),
        (Vector((0.032, 0.065, latch_z - 0.114)), Vector((0.074, 0.058, latch_z - 0.026))),
    ]
    for cp0, cp1 in chain_pts:
        add_tapered_box(
            bm, uv, col, cp0, cp1,
            hy0=0.013, hz0=0.013, hy1=0.013, hz1=0.013,
            col_top=c_iron_top, col_side=c_iron_side, col_bot=c_iron_bot,
            material=m_iron,
        )

    # -----------------------------------------------------------------------
    # Finalize mesh: smooth shading by default + selective 42 deg EDGE_SPLIT
    # -----------------------------------------------------------------------
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bad_edges = [e for e in bm.edges if (not e.is_manifold) or len(e.link_faces) != 2]
    assert not bad_edges, f"{ASSET_ID}: {len(bad_edges)} non-manifold/open edges in BMesh"

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if len(mesh.color_attributes) > 0:
        mesh.color_attributes.active_color_index = 0
        mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for mat in mats:
        obj.data.materials.append(mat)

    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.split_angle = math.radians(42.0)
    mod.use_edge_angle = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)

    if len(obj.data.color_attributes) > 0:
        obj.data.color_attributes.active_color_index = 0
        obj.data.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# glTF Export & Strict Contract Verification (deduplicated images/textures)
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object, asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)

    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    kw = dict(
        filepath=path,
        export_format="GLTF_SEPARATE",
        export_texture_dir="../textures",
        export_keep_originals=True,
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_normals=True,
        export_texcoords=True,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
        export_materials="EXPORT",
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

    # Normalize & deduplicate `images[]` URIs and `textures[]` cleanly
    dedup_images: list[dict] = []
    uri_to_new_img: dict[str, int] = {}
    old_to_new_img: dict[int, int] = {}

    for old_idx, img in enumerate(doc.get("images", [])):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old_uri).lower()
        chosen = None
        for fname in TEX_FILES.values():
            stem = os.path.splitext(fname)[0].lower()
            if stem in raw:
                chosen = fname
                break
        if chosen is None:
            raise RuntimeError(f"Could not map exported image to shared texture: {img}")
        uri = f"../textures/{chosen}"
        if uri not in uri_to_new_img:
            uri_to_new_img[uri] = len(dedup_images)
            dedup_images.append({"name": chosen, "uri": uri})
        old_to_new_img[old_idx] = uri_to_new_img[uri]

    doc["images"] = dedup_images

    dedup_textures: list[dict] = []
    tex_key_to_new: dict[tuple[int | None, int | None], int] = {}
    old_to_new_tex: dict[int, int] = {}
    for old_tidx, tex in enumerate(doc.get("textures", [])):
        src = old_to_new_img.get(tex.get("source"))
        smp = tex.get("sampler")
        key = (smp, src)
        if key not in tex_key_to_new:
            tex_key_to_new[key] = len(dedup_textures)
            entry = {}
            if smp is not None:
                entry["sampler"] = smp
            if src is not None:
                entry["source"] = src
            dedup_textures.append(entry)
        old_to_new_tex[old_tidx] = tex_key_to_new[key]
    doc["textures"] = dedup_textures

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        if "baseColorTexture" in pbr and "index" in pbr["baseColorTexture"]:
            pbr["baseColorTexture"]["index"] = old_to_new_tex[pbr["baseColorTexture"]["index"]]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = ROUGHNESS_MATTE
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    for fname in TEX_FILES.values():
        dup = os.path.join(MODELS_DIR, fname)
        if os.path.isfile(dup):
            os.remove(dup)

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
    if atype in ("VEC3", "VEC4") and ctype == 5121:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or comps
        return [
            tuple(v / 255.0 for v in struct.unpack_from(f"<{comps}B", blob, start + i * stride))
            for i in range(acc["count"])
        ]
    if atype in ("VEC3", "VEC4") and ctype == 5126:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 4)
        return [struct.unpack_from(f"<{comps}f", blob, start + i * stride) for i in range(acc["count"])]
    raise RuntimeError(f"Unsupported accessor {atype}/{ctype}")


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    bin_path = os.path.join(os.path.dirname(path), doc["buffers"][0]["uri"])
    with open(bin_path, "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"Unexpected node transform: {k}"

    expected_uris = {f"../textures/{fname}" for fname in TEX_FILES.values()}
    uris = []
    for img in doc.get("images", []):
        uri = img.get("uri", "")
        assert uri in expected_uris, f"Unexpected image URI: {uri}"
        disk = os.path.normpath(os.path.join(os.path.dirname(path), uri))
        assert os.path.isfile(disk), f"Missing texture on disk: {disk}"
        uris.append(uri)
    assert len(uris) == len(set(uris)), f"Duplicate URIs in images[]: {uris}"
    assert len(doc.get("textures", [])) == len(uris), "Duplicate textures[] entries detected"
    for fname in TEX_FILES.values():
        assert not os.path.exists(os.path.join(MODELS_DIR, fname)), (
            f"Stray duplicate texture left in models/: {fname}"
        )

    for mat in doc.get("materials", []):
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        pbr = mat.get("pbrMetallicRoughness", {})
        assert abs(pbr.get("roughnessFactor", 0.0) - ROUGHNESS_MATTE) < 1e-4
        assert abs(pbr.get("metallicFactor", 1.0)) < 1e-4
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    all_tris = []
    normal_mismatches = 0
    surfaces = []

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs and "COLOR_0" in attrs, f"Missing attrs: {list(attrs)}"
            assert "COLOR_1" not in attrs, "COLOR_1 must not be exported!"
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            nrm = _read_accessor(doc, blob, attrs["NORMAL"])
            idx = _read_accessor(doc, blob, prim["indices"])
            tri_count = len(idx) // 3
            total_tris += tri_count
            mat_name = doc["materials"][prim["material"]]["name"]
            surfaces.append((mat_name, tri_count))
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
                max_r = max(max_r, math.hypot(p[0], p[2]))
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"normal/winding mismatches: {normal_mismatches}"

    def _vk(v):
        return (round(v[0], 4), round(v[1], 4), round(v[2], 4))

    edge_to_tris: dict = defaultdict(list)
    tri_keys = []
    for ti, (p0, p1, p2) in enumerate(all_tris):
        k0, k1, k2 = _vk(p0), _vk(p1), _vk(p2)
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
        for ci in comp:
            p0, p1, p2 = all_tris[ci]
            k0, k1, k2 = tri_keys[ci]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                direc[(a, b)] += 1
                undir[(a, b) if a < b else (b, a)] += 1
            vol6 += (
                p0[0] * (p1[1] * p2[2] - p1[2] * p2[1])
                + p0[1] * (p1[2] * p2[0] - p1[0] * p2[2])
                + p0[2] * (p1[0] * p2[1] - p1[1] * p2[0])
            )
        if all(c == 2 for c in undir.values()):
            closed_shells += 1
            if not all(direc[(b, a)] == direc[(a, b)] for (a, b) in direc):
                non_oriented_shells += 1
            if vol6 < -1e-9:
                inverted_shells += 1
        else:
            open_shells += 1

    assert open_shells == 0, f"open shells detected: {open_shells}"
    assert non_oriented_shells == 0, f"non-oriented closed shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"INVERTED CLOSED SHELLS: {inverted_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    assert min_c0 < 0.90, f"COLOR_0 looks fake-white: min={min_c0:.4f}"
    assert abs(mn[0] - (-GATE_HALF_LEN)) < 1e-3 and abs(mx[0] - GATE_HALF_LEN) < 1e-3, (
        f"Expected exact X span [-2.000, +2.000], got [{mn[0]:.4f}, {mx[0]:.4f}]"
    )
    assert abs(mn[1] - POST_ROOT_Z) < 1e-3, f"Expected buried footing at {POST_ROOT_Z:.3f} m, got {mn[1]:.4f}"
    assert 650 <= total_tris <= 1050, f"Triangle count {total_tris} outside target 650..1050"

    return {
        "triangles": total_tris,
        "aabb_min_m": [round(v, 3) for v in mn],
        "aabb_size_m": [round(mx[i] - mn[i], 3) for i in range(3)],
        "height_m": round(mx[1] - mn[1], 3),
        "height_above_ground_m": round(mx[1], 3),
        "footprint_radius_m": round(max_r, 3),
        "closed_shells": closed_shells,
        "open_shells": open_shells,
        "inverted_shells": inverted_shells,
        "non_oriented_shells": non_oriented_shells,
        "normal_mismatches": normal_mismatches,
        "color0_lin_min": round(min_c0, 4),
        "color0_lin_max": round(max_c0, 4),
        "surfaces": surfaces,
        "textures": sorted(uris),
    }


# ---------------------------------------------------------------------------
# 4-Panel Cycles Verification Preview (24 samples, 1280x800)
#   Top-Left:     Front 3/4 of pp_fence_gate flanked by two real imported
#                 pp_fence.gltf sections (X = -6..-2 and X = +2..+6)
#   Top-Right:    2-way Detail Close-up Diptych (Forged-iron strap hinges &
#                 Z-brace corner | Central drop-latch, slide bar & chain)
#   Bottom-Left:  Rear 3/4 view verifying 360-degree craftsmanship
#   Bottom-Right: 35-degree grassy alpine slope grounding test (-0.80 m roots)
# ---------------------------------------------------------------------------


def _make_flat_mat(
    name: str, rgba_lin: tuple[float, float, float, float]
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = rgba_lin
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return mat


def _setup_preview_lighting(scene: bpy.types.Scene) -> None:
    world = scene.world or bpy.data.worlds.new("FenceGatePreviewWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")

    # Morning alpine sky gradient matching docs/art-direction.md
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0x9DBAC8)
    ramp.color_ramp.elements[1].position = 0.52
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x3B6D8C)

    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.92
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Warm morning alpine key sun lighting the front (+Y) elevation
    sun_d = bpy.data.lights.new("AlpineSun", type="SUN")
    sun_d.energy = 3.1
    sun_d.color = (1.0, 0.96, 0.89)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("AlpineSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = (
        Vector((-0.45, -0.62, -0.64)).normalized().to_track_quat("-Z", "Y").to_euler()
    )

    # Cool alpine sky bounce fill so Rear 3/4 and shaded faces read crisply
    fill_d = bpy.data.lights.new("AlpineFill", type="SUN")
    fill_d.energy = 1.15
    fill_d.color = (0.78, 0.89, 1.0)
    fill_o = bpy.data.objects.new("AlpineFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = (
        Vector((0.52, 0.56, -0.64)).normalized().to_track_quat("-Z", "Y").to_euler()
    )


def _render_panel(scene, cam_o, loc, target, lens, res_x, res_y, out_path):
    cam_o.location = Vector(loc)
    fwd = (Vector(target) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam_o.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam_o.data.lens = lens
    cam_o.data.clip_start = 0.05
    cam_o.data.clip_end = 200.0
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)


def _stitch_horizontal(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    h = imgs[0].size[1]
    total_w = sum(im.size[0] for im in imgs)
    canvas = np.zeros((h, total_w, 4), dtype=np.float32)
    ox = 0
    cuts = []
    for im in imgs:
        w = im.size[0]
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        canvas[:, ox : ox + w, :] = px
        ox += w
        cuts.append(ox)
        bpy.data.images.remove(im)
    for cx in cuts[:-1]:
        canvas[:, max(0, cx - 1) : min(total_w, cx + 1), :3] = 0.08
    out_img = bpy.data.images.new(f"_{ASSET_ID}_diptych", total_w, h, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    cw, ch = w * 2, h * 2
    canvas = np.zeros((ch, cw, 4), dtype=np.float32)
    placements = [(0, h), (w, h), (0, 0), (w, 0)]  # TL, TR, BL, BR
    for im, (ox, oy) in zip(imgs, placements):
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        canvas[oy : oy + h, ox : ox + w, :] = px
        bpy.data.images.remove(im)
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08

    out_img = bpy.data.images.new(f"_{ASSET_ID}_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)


def _import_fence_flanker(name: str, loc_x: float) -> list[bpy.types.Object]:
    """Import real pp_fence.gltf and position cleanly at (loc_x, 0, 0) in Blender space."""
    fence_path = os.path.join(MODELS_DIR, "pp_fence.gltf")
    if not os.path.isfile(fence_path):
        raise FileNotFoundError(f"Expected pp_fence.gltf at {fence_path}")
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=fence_path)
    added = [o for o in bpy.data.objects if o not in before]
    for o in added:
        o.name = f"{name}_{o.name}"
        if o.parent is None:
            o.location = (loc_x, 0.0, 0.0)
        if o.type == "MESH":
            for m in o.data.materials:
                if m and m.node_tree:
                    bsdf = m.node_tree.nodes.get("Principled BSDF")
                    if bsdf:
                        bsdf.inputs["Roughness"].default_value = 0.96
                        bsdf.inputs["Metallic"].default_value = 0.0
                        if "Specular IOR Level" in bsdf.inputs:
                            bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return added


def render_preview(gate_obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.05

    _setup_preview_lighting(scene)

    # Flat sunlit alpine pasture meadow at Z = 0.0 (Panels 1, 2, 3)
    bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0.0, 0.0, 0.0))
    meadow = bpy.context.active_object
    meadow.name = "_preview_meadow"
    meadow.data.materials.append(_make_flat_mat("_MeadowMat", hex_lin_rgba(0x5E7E3E)))

    # Subtle dirt/gravel farm track passing cleanly under the gate opening
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.004))
    track = bpy.context.active_object
    track.name = "_preview_track"
    track.scale = (3.4, 24.0, 1.0)
    track.data.materials.append(_make_flat_mat("_TrackMat", hex_lin_rgba(0x8B7C62)))

    # 35-degree steep alpine grassy slope (Panel 4)
    # Tilted -35.0 deg around X and -2.5 deg around Y -> 35.1 deg steepest slope!
    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0.0, 0.0, 0.0))
    slope = bpy.context.active_object
    slope.name = "_preview_slope35"
    slope.rotation_euler = (math.radians(-35.0), math.radians(-2.5), 0.0)
    slope.data.materials.append(_make_flat_mat("_Slope35Mat", hex_lin_rgba(0x547436)))
    slope.hide_render = True

    # Import two REAL pp_fence.gltf sections flanking the gate at X = -4.0 (-6..-2) & +4.0 (+2..+6)
    flankers = _import_fence_flanker("flank_L", -4.0) + _import_fence_flanker("flank_R", 4.0)

    cam_d = bpy.data.cameras.new("PreviewCam")
    cam_o = bpy.data.objects.new("PreviewCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    tmp_dir = os.path.join(ROOT, "target", "_preview_tmp_fence_gate")
    os.makedirs(tmp_dir, exist_ok=True)
    p1 = os.path.join(tmp_dir, "p1_front_flanked.png")
    p2a = os.path.join(tmp_dir, "p2a_hinge_closeup.png")
    p2b = os.path.join(tmp_dir, "p2b_latch_closeup.png")
    p2 = os.path.join(tmp_dir, "p2_details.png")
    p3 = os.path.join(tmp_dir, "p3_rear.png")
    p4 = os.path.join(tmp_dir, "p4_slope35.png")

    # Panel 1 (Top-Left): Front 3/4 of gate flanked by pp_fence on left & right (X = -6..+6)
    _render_panel(
        scene, cam_o,
        loc=(-2.95, 7.20, 1.85),
        target=(0.0, 0.0, 0.62),
        lens=36.0, res_x=640, res_y=400, out_path=p1,
    )

    # Panel 2 (Top-Right): 2-way Detail Close-up Diptych
    #   Left half:  Left gate post iron cap band + forged-iron strap hinges/pintles + Z-brace corner
    #   Right half: Central meeting stiles + sliding bar, drop-latch, hanging chain & upper Z-brace
    _render_panel(
        scene, cam_o,
        loc=(-1.05, 1.56, 0.80),
        target=(-1.66, 0.0, 0.66),
        lens=52.0, res_x=320, res_y=400, out_path=p2a,
    )
    _render_panel(
        scene, cam_o,
        loc=(-0.44, 1.36, 0.92),
        target=(0.0, 0.0, 0.84),
        lens=56.0, res_x=320, res_y=400, out_path=p2b,
    )
    _stitch_horizontal([p2a, p2b], p2)

    # Panel 3 (Bottom-Left): Rear 3/4 view (standalone gate verifying 360-deg craft)
    for o in flankers:
        o.hide_render = True
    _render_panel(
        scene, cam_o,
        loc=(2.70, -4.35, 1.52),
        target=(0.0, 0.0, 0.66),
        lens=42.0, res_x=640, res_y=400, out_path=p3,
    )

    # Panel 4 (Bottom-Right): 35-degree grassy slope test verifying buried -0.80 m footings
    meadow.hide_render = True
    track.hide_render = True
    slope.hide_render = False
    _render_panel(
        scene, cam_o,
        loc=(-4.10, 3.10, 0.64),
        target=(0.0, 0.0, 0.44),
        lens=36.0, res_x=640, res_y=400, out_path=p4,
    )

    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    _stitch_2x2([p1, p2, p3, p4], out_path)
    return out_path


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    mats, idx = make_materials()
    gate_obj = build_fence_gate(mats, idx)
    gltf_path = export_gltf(gate_obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_preview(gate_obj)

    print("\n=== PP_FENCE_GATE VERIFIED ===")
    print(json.dumps(stats, indent=2))
    print(f"gltf:    {gltf_path}")
    print(f"preview: {preview_path}")
    print("PP_FENCE_GATE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
