# SPDX-License-Identifier: CC0-1.0
"""Alpine Road Junction Directional Signpost (`pp_road_junction_sign`) — Pass 2 Final Polish.

Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Main sign blade faces `+Y` (glTF `-Z`).
- Stone cairn/curb base footprint: ~0.90 x 0.90 m; total height above ground:
  ~3.82 m to sculpted forged-iron finial tip.
- Buried footing: battered granite cairn pedestal & weathered-oak core post both
  extend solidly down to Z = -0.90 m (closed bottom caps) for clean seating on
  35 deg alpine road verges (`origin_at_base: false`, `lift_m: 0.0`).
- Reuses shared canonical textures READ-ONLY from
  `godot/assets/penguin-pass/textures/` (never creates or overwrites PNGs):
    - `mat_alpine_stone.png`   (stepped granite cairn base)
    - `mat_alpine_wood.png`    (oak post, pitched weather hood, purlins, bargeboards, blade frames)
    - `mat_forged_iron.png`    (collars, swept S-scroll brackets, bolt bosses, sculpted finial, text bars)
    - `road_props_paint.png`   (warm cream / sun-yellow / ember painted blades & subtle alpine snow accents)
- Every closed shell is wound outward directly (never calls global
  `bmesh.ops.recalc_face_normals`), verified for 0 inverted closed shells on the
  exported glTF, smooth shading with selective sharp creases (`EDGE_SPLIT`),
  linear `COLOR_0 >= 0.27`, zero `COLOR_1`, `OPAQUE`, `doubleSided: false`,
  `roughnessFactor: 0.96`, `metallicFactor: 0.0`, `specularFactor: 0.0`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_road_junction_sign.py"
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

ASSET_ID = "pp_road_junction_sign"
BURIED_Z0 = -0.900
FINIAL_TOP_Z = 3.820

# Shared canonical textures (LOAD READ-ONLY — never create or overwrite)
TEX_FILES = {
    "stone": "mat_alpine_stone.png",
    "wood": "mat_alpine_wood.png",
    "iron": "mat_forged_iron.png",
    "paint": "road_props_paint.png",
}

# Material definitions: (name, tex_key, optional sRGB tint hex or None for white)
# Tints stay squarely within 0.18..0.88 sRGB matte albedo bounds.
MATERIAL_DEFS = [
    ("SignStone", "stone", None),
    ("SignWood", "wood", None),
    ("SignIron", "iron", None),
    ("SignPaintCream", "paint", 0xEFE6D4),   # warm alpine cream
    ("SignPaintSun", "paint", 0xF4C44E),     # European alpine pass sun-yellow
    ("SignPaintEmber", "paint", 0xE07A3E),   # Penguin Pass ember terracotta
    ("SignSnow", "paint", 0xE8F0F8),         # crisp matte alpine snow accent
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
    v: float,
    cool: float = 0.0,
    warm: float = 0.0,
    moss: float = 0.0,
) -> tuple[float, float, float, float]:
    """Smooth sRGB vertex colour kept >= 0.63 so exported linear COLOR_0 stays >= 0.35."""
    v = max(0.63, min(0.99, v))
    return (
        clamp01(v - cool * 0.036 + warm * 0.024 - moss * 0.028),
        clamp01(v - cool * 0.014 + warm * 0.010 + moss * 0.012),
        clamp01(v + cool * 0.038 - warm * 0.018 - moss * 0.016),
        1.0,
    )


def _wood_u_in_lane(t01: float, lane: int) -> float:
    """Keep wood U cleanly inside one plank lane of mat_alpine_wood.png (4 lanes)."""
    lane = lane % 4
    u0 = lane * 0.25 + 0.032
    u1 = (lane + 1) * 0.25 - 0.032
    return u0 + clamp01(t01) * (u1 - u0)


# ---------------------------------------------------------------------------
# Read-only shared matte materials
# ---------------------------------------------------------------------------


def make_materials() -> tuple[list[bpy.types.Material], dict[str, int]]:
    mats: list[bpy.types.Material] = []
    idx_by_name: dict[str, int] = {}
    images: dict[str, bpy.types.Image] = {}

    for key, fname in TEX_FILES.items():
        path = os.path.join(TEX_DIR, fname)
        assert os.path.isfile(path), f"Required shared texture missing: {path}"
        img = bpy.data.images.load(path, check_existing=True)
        img.name = fname
        images[key] = img

    for i, (mname, tkey, tint_hex) in enumerate(MATERIAL_DEFS):
        mat = bpy.data.materials.new(mname)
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
        idx_by_name[mname] = i

    return mats, idx_by_name


# ---------------------------------------------------------------------------
# Outward-wound per-shell BMesh builders (NEVER global recalc_face_normals!)
# ---------------------------------------------------------------------------


def _shell_signed_vol6(faces: list[bmesh.types.BMFace]) -> float:
    vol6 = 0.0
    for f in faces:
        verts = f.verts
        if len(verts) < 3:
            continue
        p0 = verts[0].co
        for k in range(1, len(verts) - 1):
            vol6 += p0.dot(verts[k].co.cross(verts[k + 1].co))
    return vol6


def _ensure_shell_outward(faces: list[bmesh.types.BMFace]) -> None:
    if _shell_signed_vol6(faces) < 0.0:
        for f in faces:
            f.normal_flip()
    assert _shell_signed_vol6(faces) > 0.0, "Degenerate or inverted closed shell"


def _shade_vert(
    p: Vector,
    n: Vector,
    ao_lo: float,
    ao_hi: float,
    z_lo: float,
    z_hi: float,
    weather_base: bool = False,
) -> tuple[float, float, float, float]:
    span = max(0.05, z_hi - z_lo)
    t_z = clamp01((p.z - z_lo) / span)
    base_ao = ao_lo + (ao_hi - ao_lo) * (0.28 + 0.72 * t_z)
    up_lift = 0.044 * max(0.0, n.z)
    down_drop = 0.088 * max(0.0, -n.z)
    front_lift = 0.025 * max(0.0, n.y)
    rear_cool = 0.56 * max(0.0, -n.y) + 0.55 * max(0.0, -n.z) + 0.38 * (1.0 - t_z)
    sun_warm = 0.55 * max(0.0, n.z) + 0.35 * max(0.0, n.y)
    moss = 0.0
    if weather_base and -0.05 <= p.z <= 0.42:
        # Subtle alpine lichen / damp curb weathering near Z = 0..0.38 m
        moss = 0.55 * (1.0 - clamp01((p.z + 0.05) / 0.47)) * (0.5 + 0.5 * max(0.0, -n.y))
    shade = base_ao + up_lift + front_lift - down_drop
    if p.z < 0.0:
        buried_t = clamp01(-p.z / abs(BURIED_Z0))
        shade = max(0.65, shade - 0.07 * buried_t)
        rear_cool += 0.45 * buried_t
    return ao_col(shade, cool=clamp01(rear_cool), warm=clamp01(sun_warm), moss=clamp01(moss))


def _tag_shell(
    faces: list[bmesh.types.BMFace],
    uv_layer,
    col_layer,
    mat_idx: int,
    uv_scale: float = 0.55,
    ao_lo: float = 0.74,
    ao_hi: float = 0.98,
    z_lo: float = BURIED_Z0,
    z_hi: float = FINIAL_TOP_Z,
    uv_mode: str = "world",
    wood_lane: int = 0,
    local_inv: Matrix | None = None,
    weather_base: bool = False,
) -> None:
    _ensure_shell_outward(faces)
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        f.normal_update()
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            p = loop.vert.co
            if uv_mode == "wood_z":
                if az >= ax and az >= ay:
                    u = _wood_u_in_lane(0.5 + p.x * 1.4, wood_lane)
                    v = p.y * uv_scale + 0.5
                elif ax >= ay:
                    u = _wood_u_in_lane(0.5 + p.y * 1.6, wood_lane)
                    v = p.z * uv_scale + 0.25
                else:
                    u = _wood_u_in_lane(0.5 + p.x * 1.6, wood_lane)
                    v = p.z * uv_scale + 0.25
            elif uv_mode == "wood_y":
                # Purlins & gable members running along Y
                u = _wood_u_in_lane(0.5 + (p.x + p.z) * 2.0, wood_lane)
                v = p.y * uv_scale + 0.35
            elif uv_mode == "wood_local_x" and local_inv is not None:
                pl = local_inv @ p
                u = _wood_u_in_lane(0.5 + (pl.z + pl.y) * 2.2, wood_lane)
                v = pl.x * uv_scale + 0.35
            elif uv_mode == "paint_local" and local_inv is not None:
                pl = local_inv @ p
                u = pl.x * uv_scale + 0.5
                v = pl.z * uv_scale + 0.5
            else:
                if az >= ax and az >= ay:
                    u, v = p.x * uv_scale + 0.5, p.y * uv_scale + 0.5
                elif ax >= ay:
                    u, v = p.y * uv_scale + 0.5, p.z * uv_scale + 0.5
                else:
                    u, v = p.x * uv_scale + 0.5, p.z * uv_scale + 0.5
            loop[uv_layer].uv = (u, v)
            loop[col_layer] = _shade_vert(
                p, n, ao_lo, ao_hi, z_lo, z_hi, weather_base=weather_base
            )


def _chamfer_oct_ring(
    cx: float, cy: float, w: float, d: float, c: float
) -> list[tuple[float, float]]:
    """CCW 8-vertex chamfered square/octagon in XY centered at (cx, cy)."""
    hx, hy = w * 0.5, d * 0.5
    c = min(c, hx * 0.85, hy * 0.85)
    return [
        (cx - hx + c, cy - hy),
        (cx + hx - c, cy - hy),
        (cx + hx, cy - hy + c),
        (cx + hx, cy + hy - c),
        (cx + hx - c, cy + hy),
        (cx - hx + c, cy + hy),
        (cx - hx, cy + hy - c),
        (cx - hx, cy - hy + c),
    ]


def add_chamfer_loft(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    rings_spec: list[tuple[float, float, float, float]],
    uv_scale: float = 0.68,
    ao_lo: float = 0.68,
    ao_hi: float = 0.94,
    uv_mode: str = "world",
    wood_lane: int = 0,
    weather_base: bool = False,
) -> None:
    """Multi-ring closed 8-sided chamfered loft `(z, w, d, c)` (strictly outward-wound)."""
    rings = [
        [bm.verts.new((x, y, z)) for x, y in _chamfer_oct_ring(cx, cy, w, d, c)]
        for z, w, d, c in rings_spec
    ]
    n = len(rings[0])
    faces = [
        bm.faces.new(tuple(reversed(rings[0]))),
        bm.faces.new(tuple(rings[-1])),
    ]
    for ri in range(len(rings) - 1):
        ra, rb = rings[ri], rings[ri + 1]
        for i in range(n):
            j = (i + 1) % n
            faces.append(bm.faces.new((ra[i], ra[j], rb[j], rb[i])))
    zs = [z for z, _, _, _ in rings_spec]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs), uv_mode=uv_mode, wood_lane=wood_lane,
        weather_base=weather_base,
    )


def add_chamfer_prism(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    w0: float,
    d0: float,
    c0: float,
    w1: float,
    d1: float,
    c1: float,
    uv_scale: float = 0.65,
    ao_lo: float = 0.72,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    wood_lane: int = 0,
    weather_base: bool = False,
) -> None:
    """Tapered closed 8-sided chamfered prism (28 tris, strictly outward-wound)."""
    pts0 = _chamfer_oct_ring(cx, cy, w0, d0, c0)
    pts1 = _chamfer_oct_ring(cx, cy, w1, d1, c1)
    r0 = [bm.verts.new((x, y, z0)) for x, y in pts0]
    r1 = [bm.verts.new((x, y, z1)) for x, y in pts1]
    n = len(r0)
    faces = [
        bm.faces.new(tuple(reversed(r0))),
        bm.faces.new(tuple(r1)),
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((r0[i], r0[j], r1[j], r1[i])))
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=z0, z_hi=z1, uv_mode=uv_mode, wood_lane=wood_lane,
        weather_base=weather_base,
    )


def add_lathe_z(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    profile_rz: list[tuple[float, float]],
    segs: int = 6,
    uv_scale: float = 1.2,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
) -> None:
    """Closed multi-ring vertical lathe shell along Z (strictly outward-wound)."""
    rings = []
    for r, z in profile_rz:
        ring = []
        for k in range(segs):
            a = 2.0 * math.pi * k / segs
            ring.append(bm.verts.new((cx + r * math.cos(a), cy + r * math.sin(a), z)))
        rings.append(ring)
    faces = [
        bm.faces.new(tuple(reversed(rings[0]))),
        bm.faces.new(tuple(rings[-1])),
    ]
    for ri in range(len(rings) - 1):
        ra, rb = rings[ri], rings[ri + 1]
        for k in range(segs):
            kn = (k + 1) % segs
            faces.append(bm.faces.new((ra[k], ra[kn], rb[kn], rb[k])))
    zs = [z for _, z in profile_rz]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs),
    )


def add_extruded_poly_local(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    pts_xz: list[tuple[float, float]],
    y0: float,
    y1: float,
    xform: Matrix,
    uv_scale: float = 0.60,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    wood_lane: int = 0,
) -> None:
    """Extrude a convex 2D polygon in local (X, Z) across local Y in [y0, y1]."""
    n = len(pts_xz)
    back = [bm.verts.new(xform @ Vector((x, y0, z))) for x, z in pts_xz]
    front = [bm.verts.new(xform @ Vector((x, y1, z))) for x, z in pts_xz]
    faces = [
        bm.faces.new(tuple(back)),
        bm.faces.new(tuple(reversed(front))),
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((back[i], front[i], front[j], back[j])))
    zs = [v.co.z for v in back + front]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs),
        uv_mode=uv_mode, wood_lane=wood_lane,
        local_inv=xform.inverted(),
    )


def add_box_local(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    xform: Matrix,
    uv_scale: float = 0.60,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    wood_lane: int = 0,
) -> None:
    add_extruded_poly_local(
        bm, uv_layer, col_layer, mat_idx,
        [(x0, z0), (x1, z0), (x1, z1), (x0, z1)],
        y0=y0, y1=y1, xform=xform,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        uv_mode=uv_mode, wood_lane=wood_lane,
    )


def add_tapered_box_z(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    w0: float,
    d0: float,
    w1: float,
    d1: float,
    uv_scale: float = 0.60,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    wood_lane: int = 0,
) -> None:
    """Closed tapered 4-sided prism along Z (12 tris, strictly outward-wound)."""
    hx0, hy0 = w0 * 0.5, d0 * 0.5
    hx1, hy1 = w1 * 0.5, d1 * 0.5
    r0 = [
        bm.verts.new((cx - hx0, cy - hy0, z0)),
        bm.verts.new((cx + hx0, cy - hy0, z0)),
        bm.verts.new((cx + hx0, cy + hy0, z0)),
        bm.verts.new((cx - hx0, cy + hy0, z0)),
    ]
    r1 = [
        bm.verts.new((cx - hx1, cy - hy1, z1)),
        bm.verts.new((cx + hx1, cy - hy1, z1)),
        bm.verts.new((cx + hx1, cy + hy1, z1)),
        bm.verts.new((cx - hx1, cy + hy1, z1)),
    ]
    faces = [
        bm.faces.new(tuple(reversed(r0))),
        bm.faces.new(tuple(r1)),
    ]
    for i in range(4):
        j = (i + 1) % 4
        faces.append(bm.faces.new((r0[i], r0[j], r1[j], r1[i])))
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=z0, z_hi=z1, uv_mode=uv_mode, wood_lane=wood_lane,
    )


def add_swept_scroll_local(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    stations: list[tuple[float, float, float]],
    half_y: float,
    xform: Matrix,
    uv_scale: float = 1.45,
    ao_lo: float = 0.76,
    ao_hi: float = 0.96,
) -> None:
    """Swept rectangular-bar S-scroll ribbon along local (X, Z) stations `(x, z, half_h)`.

    Strictly closed & outward-wound (`8 * (len(stations) - 1) + 4` tris).
    """
    m = len(stations)
    assert m >= 2
    rings = []
    for i, (px, pz, hh) in enumerate(stations):
        if i == 0:
            dx = stations[1][0] - px
            dz = stations[1][1] - pz
        elif i == m - 1:
            dx = px - stations[m - 2][0]
            dz = pz - stations[m - 2][1]
        else:
            dx = stations[i + 1][0] - stations[i - 1][0]
            dz = stations[i + 1][1] - stations[i - 1][1]
        tlen = max(1e-6, math.hypot(dx, dz))
        nx, nz = -dz / tlen, dx / tlen
        pts = [
            (px - nx * hh, -half_y, pz - nz * hh),
            (px + nx * hh, -half_y, pz + nz * hh),
            (px + nx * hh, +half_y, pz + nz * hh),
            (px - nx * hh, +half_y, pz - nz * hh),
        ]
        rings.append([bm.verts.new(xform @ Vector(p)) for p in pts])

    faces = [
        bm.faces.new(tuple(reversed(rings[0]))),
        bm.faces.new(tuple(rings[-1])),
    ]
    for i in range(m - 1):
        ra, rb = rings[i], rings[i + 1]
        for k in range(4):
            kn = (k + 1) % 4
            faces.append(bm.faces.new((ra[k], ra[kn], rb[kn], rb[k])))
    zs = [v.co.z for r in rings for v in r]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs),
        local_inv=xform.inverted(),
    )


# ---------------------------------------------------------------------------
# Hero Geometry Assembly — `pp_road_junction_sign` (Pass 2 High-Detail Polish)
# ---------------------------------------------------------------------------


def build_junction_sign(
    mats: list[bpy.types.Material], m: dict[str, int]
) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("COLOR_0")

    stone = m["SignStone"]
    wood = m["SignWood"]
    iron = m["SignIron"]
    cream = m["SignPaintCream"]
    sun = m["SignPaintSun"]
    ember = m["SignPaintEmber"]
    snow = m["SignSnow"]

    # -----------------------------------------------------------------------
    # 1. STEPPED GRANITE CAIRN / CURB BASE (Z = -0.90 .. +0.76 m)
    #    Footprint ~0.90 x 0.90 m, buried solidly to Z = -0.90 m (closed bottom)
    #    so it anchors cleanly on 35 deg alpine slopes with zero hover gaps.
    # -----------------------------------------------------------------------
    # Seamless battered buried granite footing -> ground-line stepped curb (Z = -0.90..+0.28 m)
    add_chamfer_loft(
        bm, uv_layer, col_layer, stone,
        0.0, 0.0,
        [
            (BURIED_Z0, 0.94, 0.94, 0.16),
            (0.00, 0.90, 0.90, 0.16),
            (0.28, 0.84, 0.84, 0.15),
        ],
        uv_scale=0.70, ao_lo=0.68, ao_hi=0.92, weather_base=True,
    )
    # Tapered chamfered granite cairn pedestal (Z = 0.26 .. 0.65 m)
    add_chamfer_prism(
        bm, uv_layer, col_layer, stone,
        0.0, 0.0, 0.26, 0.65,
        w0=0.72, d0=0.72, c0=0.13,
        w1=0.50, d1=0.50, c1=0.09,
        uv_scale=0.72, ao_lo=0.78, ao_hi=0.95, weather_base=True,
    )
    # Beveled granite capstone collar (Z = 0.64 .. 0.76 m)
    add_chamfer_prism(
        bm, uv_layer, col_layer, stone,
        0.0, 0.0, 0.64, 0.76,
        w0=0.58, d0=0.58, c0=0.11,
        w1=0.42, d1=0.42, c1=0.08,
        uv_scale=0.74, ao_lo=0.84, ao_hi=0.99,
    )
    # Forged-iron cairn tension strap around pedestal waist (Z = 0.42 .. 0.50 m)
    add_chamfer_prism(
        bm, uv_layer, col_layer, iron,
        0.0, 0.0, 0.42, 0.50,
        w0=0.66, d0=0.66, c0=0.12,
        w1=0.63, d1=0.63, c1=0.11,
        uv_scale=1.10, ao_lo=0.78, ao_hi=0.95,
    )
    # Collared bolt/rivet bosses protruding cleanly on all 4 faces of cairn waist strap
    add_box_local(
        bm, uv_layer, col_layer, iron,
        -0.365, 0.365, -0.024, 0.024, 0.436, 0.484,
        xform=Matrix.Identity(4), uv_scale=1.60, ao_lo=0.82, ao_hi=0.98,
    )
    add_box_local(
        bm, uv_layer, col_layer, iron,
        -0.024, 0.024, -0.365, 0.365, 0.436, 0.484,
        xform=Matrix.Identity(4), uv_scale=1.60, ao_lo=0.82, ao_hi=0.98,
    )

    # Forged-iron post-socket collar clamping oak post onto capstone (Z = 0.75 .. 0.90 m)
    add_chamfer_prism(
        bm, uv_layer, col_layer, iron,
        0.0, 0.0, 0.75, 0.90,
        w0=0.31, d0=0.31, c0=0.06,
        w1=0.29, d1=0.29, c1=0.055,
        uv_scale=1.25, ao_lo=0.78, ao_hi=0.95,
    )
    # Crossed socket-collar bolt bosses (left/right)
    add_box_local(
        bm, uv_layer, col_layer, iron,
        -0.180, 0.180, -0.022, 0.022, 0.805, 0.848,
        xform=Matrix.Identity(4), uv_scale=1.65, ao_lo=0.82, ao_hi=0.98,
    )

    # Subtle alpine snow-drift cushion tucked snugly inside the windward cairn curb shoulder
    snow_curb_xf = Matrix.Translation((-0.24, 0.21, 0.274)) @ Matrix.Rotation(math.radians(-42.0), 4, "Z")
    add_extruded_poly_local(
        bm, uv_layer, col_layer, snow,
        [(-0.18, 0.00), (0.17, 0.00), (0.11, 0.054), (-0.11, 0.058)],
        y0=-0.065, y1=0.065, xform=snow_curb_xf,
        uv_scale=0.85, ao_lo=0.90, ao_hi=0.99,
    )

    # -----------------------------------------------------------------------
    # 2. CHUNKY CHAMFERED WEATHERED-OAK MAIN POST (Z = -0.90 .. 3.55 m, ~0.24 m)
    #    Timber core post extends continuously down to Z = -0.90 m (closed cap).
    # -----------------------------------------------------------------------
    add_chamfer_prism(
        bm, uv_layer, col_layer, wood,
        0.0, 0.0, BURIED_Z0, 3.56,
        w0=0.25, d0=0.25, c0=0.045,
        w1=0.23, d1=0.23, c1=0.042,
        uv_scale=0.48, ao_lo=0.73, ao_hi=0.98,
        uv_mode="wood_z", wood_lane=1, weather_base=True,
    )

    # -----------------------------------------------------------------------
    # 3. PITCHED ALPINE WOODEN WEATHER-HOOD CAP, EXPOSED BARGEBOARDS & PURLINS,
    #    SCULPTED FORGED-IRON FINIAL & ALPINE EAVE SNOW DRIFT (Z = 3.44..3.82 m)
    # -----------------------------------------------------------------------
    # Flared timber corbel collar under weather hood (Z = 3.44 .. 3.54 m)
    add_tapered_box_z(
        bm, uv_layer, col_layer, wood,
        0.0, 0.0, 3.44, 3.54,
        w0=0.27, d0=0.27, w1=0.33, d1=0.33,
        uv_scale=0.58, ao_lo=0.80, ao_hi=0.97,
        uv_mode="wood_z", wood_lane=2,
    )
    # Recessed wooden gable core block inside hood (Z = 3.53 .. 3.66 m)
    add_box_local(
        bm, uv_layer, col_layer, wood,
        -0.19, 0.19, -0.18, 0.18, 3.53, 3.635,
        xform=Matrix.Identity(4), uv_scale=0.58, ao_lo=0.78, ao_hi=0.95,
        uv_mode="wood_z", wood_lane=0,
    )

    # Exposed front (+Y) and rear (-Y) pitched gable bargeboard frames (5-sided alpine gable fascia)
    barge_pts = [
        (-0.27, 3.535),
        (0.27, 3.535),
        (0.27, 3.555),
        (0.00, 3.688),
        (-0.27, 3.555),
    ]
    for y_start, y_end in ((0.215, 0.258), (-0.258, -0.215)):
        add_extruded_poly_local(
            bm, uv_layer, col_layer, wood,
            barge_pts, y0=y_start, y1=y_end, xform=Matrix.Identity(4),
            uv_scale=0.60, ao_lo=0.82, ao_hi=0.98,
            uv_mode="wood_z", wood_lane=2,
        )

    # Three proud exposed alpine purlin tails protruding past front & rear eaves (Y = -0.31..+0.31)
    # 1 ridge purlin + 2 eave purlins
    for px, pz, pw, ph in (
        (0.00, 3.635, 0.064, 0.056),
        (-0.23, 3.525, 0.056, 0.052),
        (0.23, 3.525, 0.056, 0.052),
    ):
        add_box_local(
            bm, uv_layer, col_layer, wood,
            px - pw * 0.5, px + pw * 0.5,
            -0.315, 0.315,
            pz - ph * 0.5, pz + ph * 0.5,
            xform=Matrix.Identity(4), uv_scale=0.62, ao_lo=0.80, ao_hi=0.98,
            uv_mode="wood_y", wood_lane=1,
        )

    # Left & right pitched wooden roof overhang slabs (bold 31 deg alpine eaves, real thickness)
    roof_pitch = math.radians(31.0)
    for side in (-1.0, 1.0):
        roof_xf = (
            Matrix.Translation((0.0, 0.0, 3.700))
            @ Matrix.Rotation(side * roof_pitch, 4, "Y")
        )
        if side < 0.0:
            rx0, rx1 = -0.365, 0.02
        else:
            rx0, rx1 = -0.02, 0.365
        add_box_local(
            bm, uv_layer, col_layer, wood,
            rx0, rx1, -0.275, 0.275, -0.052, 0.002,
            xform=roof_xf, uv_scale=0.58, ao_lo=0.82, ao_hi=0.99,
            uv_mode="wood_local_x", wood_lane=3,
        )

    # Subtle alpine snow-crust drift resting along the left (-X) windward roof eave & right ridge lip
    snow_left_xf = (
        Matrix.Translation((0.0, 0.0, 3.704))
        @ Matrix.Rotation(-roof_pitch, 4, "Y")
    )
    add_extruded_poly_local(
        bm, uv_layer, col_layer, snow,
        [(-0.375, -0.012), (-0.04, 0.000), (-0.08, 0.046), (-0.34, 0.036)],
        y0=-0.265, y1=0.255, xform=snow_left_xf,
        uv_scale=0.75, ao_lo=0.91, ao_hi=0.99,
    )
    snow_right_xf = (
        Matrix.Translation((0.0, 0.0, 3.704))
        @ Matrix.Rotation(roof_pitch, 4, "Y")
    )
    add_extruded_poly_local(
        bm, uv_layer, col_layer, snow,
        [(0.06, 0.000), (0.355, -0.010), (0.315, 0.032), (0.11, 0.040)],
        y0=-0.16, y1=0.265, xform=snow_right_xf,
        uv_scale=0.75, ao_lo=0.91, ao_hi=0.99,
    )

    # Forged-iron ridge saddle cap running along the hood peak (Z = 3.665 .. 3.720 m)
    add_box_local(
        bm, uv_layer, col_layer, iron,
        -0.068, 0.068, -0.285, 0.285, 3.668, 3.722,
        xform=Matrix.Identity(4), uv_scale=1.35, ao_lo=0.82, ao_hi=0.98,
    )
    # Sculpted forged-iron alpine finial spire/acorn peaking cleanly at Z = 3.820 m
    add_lathe_z(
        bm, uv_layer, col_layer, iron,
        0.0, 0.0,
        [
            (0.058, 3.695),
            (0.074, 3.748),
            (0.014, FINIAL_TOP_Z),
        ],
        segs=6, uv_scale=1.55, ao_lo=0.84, ao_hi=0.99,
    )
    # Forged-iron finial cross-fleur accent bar (Z = 3.752..3.780 m)
    add_box_local(
        bm, uv_layer, col_layer, iron,
        -0.125, 0.125, -0.022, 0.022, 3.750, 3.780,
        xform=Matrix.Identity(4), uv_scale=1.60, ao_lo=0.84, ao_hi=0.99,
    )

    # -----------------------------------------------------------------------
    # 4. THREE BOLD ANGLED EUROPEAN DIRECTIONAL ARROW BLADES
    #    Staggered heights Z = 2.45, 2.85, 3.25 m; ~1.25 m long x 0.26 m tall
    #    x 0.07 m thick with beveled oak top & bottom perimeter frame rails,
    #    sharp chevron divider seams, dual graphic route/destination relief bars,
    #    collared bolt bosses, and true swept S-scroll forged-iron brackets!
    #    Directions (fanned cleanly off all 3/4 sightlines):
    #      Z = 2.45 m: +X      (yaw  12 deg) -> Warm Cream + Sun-Yellow tip (dark iron text)
    #      Z = 2.85 m: -X/+Y   (yaw 160 deg) -> Sun-Yellow + Ember tip      (dark iron text)
    #      Z = 3.25 m: -X/-Y   (yaw -158 deg)-> Ember      + Warm Cream tip (cream text)
    # -----------------------------------------------------------------------
    blade_specs = [
        # (z_center, yaw_deg, body_mat, tip_mat, text_mat, wood_lane, bar1_len, bar2_len)
        (2.45, 12.0, cream, sun, iron, 0, 0.50, 0.30),
        (2.85, 160.0, sun, ember, iron, 2, 0.46, 0.34),
        (3.25, -158.0, ember, cream, cream, 3, 0.52, 0.26),
    ]

    for bz, yaw_deg, body_mat, tip_mat, text_mat, lane, bar1_len, bar2_len in blade_specs:
        yaw_rad = math.radians(yaw_deg)
        b_xf = Matrix.Translation((0.0, 0.0, bz)) @ Matrix.Rotation(yaw_rad, 4, "Z")

        # 4a) Forged-iron octagonal mounting collar clamping post at blade level
        add_chamfer_prism(
            bm, uv_layer, col_layer, iron,
            0.0, 0.0, bz - 0.148, bz + 0.148,
            w0=0.278, d0=0.278, c0=0.052,
            w1=0.278, d1=0.278, c1=0.052,
            uv_scale=1.25, ao_lo=0.78, ao_hi=0.95,
        )
        # Collared through-bolt boss protruding cleanly on front & rear cheeks of mounting collar
        add_box_local(
            bm, uv_layer, col_layer, iron,
            -0.022, 0.022, -0.165, 0.165, -0.022, 0.022,
            xform=b_xf, uv_scale=1.70, ao_lo=0.84, ao_hi=0.99,
        )

        # 4b) Painted directional sign board body (r = -0.10 .. +0.86 m, 0.26 m tall x 0.07 m thick)
        add_box_local(
            bm, uv_layer, col_layer, body_mat,
            -0.10, 0.86, -0.035, 0.035, -0.130, 0.130,
            xform=b_xf, uv_scale=0.65, ao_lo=0.84, ao_hi=0.99,
            uv_mode="paint_local",
        )

        # 4c) Sharp forged-iron chevron divider seam separating body from arrow tip
        add_box_local(
            bm, uv_layer, col_layer, iron,
            0.835, 0.868, -0.041, 0.041, -0.133, 0.133,
            xform=b_xf, uv_scale=1.40, ao_lo=0.80, ao_hi=0.96,
        )

        # 4d) High-contrast painted pointed chevron arrow tip (total blade length 1.25 m)
        chevron_pts = [
            (0.862, -0.130),
            (0.935, -0.130),
            (1.150, 0.000),
            (0.935, 0.130),
            (0.862, 0.130),
        ]
        add_extruded_poly_local(
            bm, uv_layer, col_layer, tip_mat,
            chevron_pts, y0=-0.037, y1=0.037, xform=b_xf,
            uv_scale=0.75, ao_lo=0.86, ao_hi=0.99,
            uv_mode="paint_local",
        )

        # 4e) Dual crisp graphic route-stripe / destination text relief bars (both faces!)
        add_box_local(
            bm, uv_layer, col_layer, text_mat,
            0.28, 0.28 + bar1_len, -0.043, 0.043, 0.018, 0.072,
            xform=b_xf, uv_scale=1.20, ao_lo=0.84, ao_hi=0.99,
            uv_mode="paint_local",
        )
        add_box_local(
            bm, uv_layer, col_layer, text_mat,
            0.28, 0.28 + bar2_len, -0.043, 0.043, -0.068, -0.026,
            xform=b_xf, uv_scale=1.20, ao_lo=0.84, ao_hi=0.99,
            uv_mode="paint_local",
        )

        # 4f) Beveled weathered-oak top weather-drip cap & bottom perimeter frame rail
        add_box_local(
            bm, uv_layer, col_layer, wood,
            -0.118, 0.945, -0.046, 0.046, 0.124, 0.160,
            xform=b_xf, uv_scale=0.55, ao_lo=0.82, ao_hi=0.99,
            uv_mode="wood_local_x", wood_lane=lane,
        )
        add_box_local(
            bm, uv_layer, col_layer, wood,
            -0.115, 0.940, -0.043, 0.043, -0.154, -0.124,
            xform=b_xf, uv_scale=0.55, ao_lo=0.78, ao_hi=0.96,
            uv_mode="wood_local_x", wood_lane=(lane + 1) % 4,
        )

        # 4g) Forged-iron root clamp strap + protruding collared bolt boss
        add_box_local(
            bm, uv_layer, col_layer, iron,
            0.165, 0.235, -0.048, 0.048, -0.160, 0.164,
            xform=b_xf, uv_scale=1.35, ao_lo=0.78, ao_hi=0.96,
        )
        add_box_local(
            bm, uv_layer, col_layer, iron,
            0.180, 0.220, -0.064, 0.064, -0.024, 0.024,
            xform=b_xf, uv_scale=1.70, ao_lo=0.84, ao_hi=0.99,
        )

        # 4h) True swept S-scroll forged-iron knee-bracket beneath blade (4-segment smooth S-curve)
        s_scroll_stations = [
            (0.105, -0.375, 0.024),   # bolted curl against oak post
            (0.215, -0.365, 0.021),   # lower outward S-belly
            (0.325, -0.255, 0.019),   # graceful diagonal inflection
            (0.465, -0.168, 0.021),   # upper arch rising to blade rail
            (0.615, -0.148, 0.023),   # flared mounting toe under oak bottom rail
        ]
        add_swept_scroll_local(
            bm, uv_layer, col_layer, iron,
            s_scroll_stations, half_y=0.022, xform=b_xf,
            uv_scale=1.45, ao_lo=0.76, ao_hi=0.96,
        )

    # -----------------------------------------------------------------------
    # Finalize mesh: smooth shading by default + selective sharp creases
    # (`EDGE_SPLIT` at 42 deg creases 45 deg chamfers & 90 deg architectural
    # corners while keeping smooth lathe/scroll curves velvety!)
    # -----------------------------------------------------------------------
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
# glTF Export & Strict Contract Verification (with URI & texture deduplication)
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

    # Normalize & deduplicate `images[]` URIs and `textures[]` entries strictly
    raw_images = doc.get("images", [])
    dedup_images: list[dict] = []
    uri_to_img_idx: dict[str, int] = {}
    old_to_new_img: dict[int, int] = {}

    for old_idx, img in enumerate(raw_images):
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
        assert chosen is not None, f"Could not resolve shared texture for image: {img}"
        uri = f"../textures/{chosen}"
        if uri not in uri_to_img_idx:
            uri_to_img_idx[uri] = len(dedup_images)
            dedup_images.append({"name": chosen, "uri": uri})
        old_to_new_img[old_idx] = uri_to_img_idx[uri]

    doc["images"] = dedup_images

    # Remap & deduplicate `textures[]` by (sampler, deduped_source)
    raw_textures = doc.get("textures", [])
    dedup_textures: list[dict] = []
    tex_key_to_idx: dict[tuple[int | None, int], int] = {}
    old_to_new_tex: dict[int, int] = {}

    for old_tidx, tex in enumerate(raw_textures):
        new_src = old_to_new_img[tex["source"]]
        sampler = tex.get("sampler")
        key = (sampler, new_src)
        if key not in tex_key_to_idx:
            tex_key_to_idx[key] = len(dedup_textures)
            entry = {"source": new_src}
            if sampler is not None:
                entry["sampler"] = sampler
            dedup_textures.append(entry)
        old_to_new_tex[old_tidx] = tex_key_to_idx[key]

    doc["textures"] = dedup_textures

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    def_by_name = {name: (tkey, thex) for name, tkey, thex in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        if "baseColorTexture" in pbr:
            old_tidx = pbr["baseColorTexture"]["index"]
            pbr["baseColorTexture"]["index"] = old_to_new_tex[old_tidx]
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
        return [
            struct.unpack_from(f"<{comps}f", blob, start + i * stride)
            for i in range(acc["count"])
        ]
    raise RuntimeError(f"Unsupported accessor {atype}/{ctype}")


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    bin_path = os.path.join(os.path.dirname(path), doc["buffers"][0]["uri"])
    with open(bin_path, "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"Unexpected node transform '{k}'"

    allowed_uris = {f"../textures/{fname}" for fname in TEX_FILES.values()}
    uris = []
    for img in doc.get("images", []):
        uri = img.get("uri", "")
        assert uri in allowed_uris, f"Unexpected image URI: {uri}"
        disk = os.path.normpath(os.path.join(os.path.dirname(path), uri))
        assert os.path.isfile(disk), f"Missing shared texture on disk: {disk}"
        uris.append(uri)
    assert len(uris) == len(set(uris)), f"Duplicate image URIs in glTF: {uris}"
    for fname in TEX_FILES.values():
        assert not os.path.exists(os.path.join(MODELS_DIR, fname)), (
            f"Duplicate texture found in models/: {fname}"
        )

    for mat in doc.get("materials", []):
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        pbr = mat.get("pbrMetallicRoughness", {})
        assert abs(pbr.get("roughnessFactor", 0.0) - 0.96) < 1e-4
        assert abs(pbr.get("metallicFactor", 1.0)) < 1e-4
        assert abs(mat["extensions"]["KHR_materials_specular"]["specularFactor"]) < 1e-4

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    base_r = 0.0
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
                r_xz = math.hypot(p[0], p[2])
                max_r = max(max_r, r_xz)
                if p[1] <= 0.80:
                    base_r = max(base_r, r_xz)
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"normal mismatches: {normal_mismatches}"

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

    assert non_oriented_shells == 0, f"non-oriented closed shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"INVERTED CLOSED SHELLS: {inverted_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 below linear floor: {min_c0:.4f}"
    assert min_c0 < 0.90, f"COLOR_0 looks fake-white: min={min_c0:.4f}"
    assert abs(mn[1] - BURIED_Z0) < 1e-3, f"Expected buried depth {BURIED_Z0}, got {mn[1]:.4f}"

    return {
        "tris": total_tris,
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "height_above_ground": mx[1],
        "footprint_radius": max_r,
        "base_radius": base_r,
        "closed_shells": closed_shells,
        "open_shells": open_shells,
        "inverted_shells": inverted_shells,
        "normal_mismatches": normal_mismatches,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "surfaces": surfaces,
        "textures": sorted(uris),
        "images_count": len(doc.get("images", [])),
        "textures_count": len(doc.get("textures", [])),
    }


# ---------------------------------------------------------------------------
# Final 4-Panel Cycles Preview (24 samples, 640x400 each -> 1280x800)
#   Top-Left:     Front-Left 3/4 (full signpost on flat alpine verge)
#   Top-Right:    Close-up of blades, S-scroll brackets, bolts & weather-hood cap
#   Bottom-Left:  Rear 3/4 (back-side relief bars, brackets, bargeboards & purlins)
#   Bottom-Right: 35 deg slope grounding check (verifying zero floating edges!)
# ---------------------------------------------------------------------------


def _make_flat_mat(
    name: str, rgba_lin: tuple[float, float, float, float], alpha: float = 1.0
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = rgba_lin
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    if alpha < 0.99 and hasattr(mat, "blend_method"):
        mat.blend_method = "BLEND"
    return mat


def _setup_preview_lighting(scene: bpy.types.Scene) -> None:
    world = scene.world or bpy.data.worlds.new("JunctionSignFinalPreviewWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")

    # Crisp morning alpine sky gradient matching `docs/art-direction.md`
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0x9DBAC8)
    ramp.color_ramp.elements[1].position = 0.50
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x3B6D8C)

    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.95
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Warm alpine morning sun shining from (+X, +Y, +Z) onto +Y front blades
    sun_d = bpy.data.lights.new("AlpineSun", type="SUN")
    sun_d.energy = 3.15
    sun_d.color = (1.0, 0.96, 0.89)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("AlpineSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = (
        Vector((-0.52, -0.60, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
    )

    # Cool alpine sky bounce fill from rear-left so Panel 3 (rear 3/4) stays crisp
    fill_d = bpy.data.lights.new("AlpineFill", type="SUN")
    fill_d.energy = 1.08
    fill_d.color = (0.74, 0.86, 1.0)
    fill_o = bpy.data.objects.new("AlpineFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = (
        Vector((0.60, 0.50, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()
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


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    cw, ch = w * 2, h * 2
    canvas = np.zeros((ch, cw, 4), dtype=np.float32)
    # Panel 0 top-left, 1 top-right, 2 bottom-left, 3 bottom-right
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    for im, (ox, oy) in zip(imgs, placements):
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        canvas[oy : oy + h, ox : ox + w, :] = px
        bpy.data.images.remove(im)
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08

    out_img = bpy.data.images.new(f"_{ASSET_ID}_final_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)


def render_final_preview(obj: bpy.types.Object) -> str:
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

    # Flat matte alpine meadow ground plane at Z = 0.0 for Panels 1-3
    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_verge_ground"
    ground.data.materials.append(
        _make_flat_mat("_AlpineVergeMat", hex_lin_rgba(0x5A7443), alpha=1.0)
    )

    # 35 deg alpine hillside slope plane passing cleanly through (0, 0, 0) for Panel 4
    # Downhill drops toward +X at exact 35 deg (rot_y = +35 deg -> z = -x * tan(35 deg))
    bpy.ops.mesh.primitive_plane_add(size=36.0, location=(0.0, 0.0, 0.0))
    slope35 = bpy.context.active_object
    slope35.name = "_preview_slope_35deg"
    slope35.rotation_euler = (0.0, math.radians(35.0), 0.0)
    slope35.data.materials.append(
        _make_flat_mat("_AlpineSlopeMat", hex_lin_rgba(0x637E49), alpha=1.0)
    )
    slope35.hide_render = True

    # Thin crisp slate reference strip embedded along the 35 deg slope line at Y = +0.58 m
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.62, 0.0))
    slope_bar = bpy.context.active_object
    slope_bar.name = "_preview_slope_marker"
    slope_bar.scale = (4.5, 0.05, 0.03)
    slope_bar.rotation_euler = (0.0, math.radians(35.0), 0.0)
    slope_bar.data.materials.append(
        _make_flat_mat("_SlopeMarkerMat", hex_lin_rgba(0x9BA8B4), alpha=1.0)
    )
    slope_bar.hide_render = True

    cam_d = bpy.data.cameras.new("FinalCam")
    cam_o = bpy.data.objects.new("FinalCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_p2_{i}.png") for i in range(4)]

    # Panel 1 (Top-Left): Front-Left 3/4 (full signpost on flat alpine verge)
    ground.hide_render = False
    slope35.hide_render = True
    slope_bar.hide_render = True
    _render_panel(scene, cam_o, (-4.1, 5.2, 2.55), (0.0, 0.0, 1.92), 36.0, pw, ph, tmp[0])

    # Panel 2 (Top-Right): Tight close-up of blades, S-scroll brackets, bolts & weather-hood cap
    _render_panel(scene, cam_o, (2.25, 3.05, 3.05), (0.05, 0.0, 3.02), 45.0, pw, ph, tmp[1])

    # Panel 3 (Bottom-Left): Rear 3/4 (full signpost showing rear relief bars, purlins, bargeboards)
    _render_panel(scene, cam_o, (4.2, -5.2, 2.55), (0.0, 0.0, 1.92), 36.0, pw, ph, tmp[2])

    # Panel 4 (Bottom-Right): 35 deg slope grounding check (full signpost + downhill cairn seating!)
    ground.hide_render = True
    slope35.hide_render = False
    slope_bar.hide_render = False
    _render_panel(scene, cam_o, (2.35, 6.25, 1.95), (0.0, 0.0, 1.65), 32.0, pw, ph, tmp[3])

    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    _stitch_2x2(tmp, out_path)
    for p in tmp:
        if os.path.isfile(p):
            os.remove(p)

    for helper in (ground, slope35, slope_bar, cam_o):
        bpy.data.objects.remove(helper, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats, idx_by_name = make_materials()
    obj = build_junction_sign(mats, idx_by_name)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj) if "--no-render" not in sys.argv else "(skipped)"

    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} Pass 2 Final Polish Summary ===")
    print(f"glTF:             {gltf_path}")
    print(f"Preview:          {preview_path}")
    print(
        f"Textures:         {', '.join(stats['textures'])} "
        f"(images={stats['images_count']}, textures={stats['textures_count']})"
    )
    print(
        f"Triangles:        {stats['tris']} "
        f"({', '.join(f'{m}:{t}' for m, t in stats['surfaces'])})"
    )
    print(f"AABB min (glTF):  X={mn[0]:.3f} Y={mn[1]:.3f} Z={mn[2]:.3f}")
    print(f"AABB max (glTF):  X={mx[0]:.3f} Y={mx[1]:.3f} Z={mx[2]:.3f}")
    print(
        f"Size (W x H x D): {sz[0]:.3f} x {sz[1]:.3f} x {sz[2]:.3f} m "
        f"(above Z=0: {stats['height_above_ground']:.3f} m, buried: {mn[1]:.3f} m)"
    )
    print(
        f"Footprint radius: {stats['footprint_radius']:.3f} m "
        f"(stone base radius: {stats['base_radius']:.3f} m)"
    )
    print(
        f"Closed shells:    {stats['closed_shells']} "
        f"(open={stats['open_shells']}, inverted={stats['inverted_shells']}, "
        f"normal_mismatches={stats['normal_mismatches']})"
    )
    print(
        f"COLOR_0 linear:   min={stats['min_color0_lin']:.4f} max={stats['max_color0_lin']:.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
