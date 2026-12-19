# SPDX-License-Identifier: CC0-1.0
"""Col du Pingouin Summit Stone Obelisk & Terrace (`pp_pass_monument`) — Pass 2 Polish.

Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Front elevation plaque & penguin medallion face Blender `+Y` (glTF `-Z`).
- Footprint: ~5.2 m wide (X) x ~4.6 m deep (Y) two-step chamfered granite
  selfie terrace, rising to ~6.8 m tall obelisk crown & iron summit finial.
- Buried battered stone foundation extends solidly down to Z = -1.95 m (closed
  bottom cap) so even a steep 35-degree alpine crest has zero floating edges
  (`origin_at_base: false`, `lift_m: 0.0`).
- Reuses ONLY the four canonical read-only matte textures in
  `godot/assets/penguin-pass/textures/` (zero new PNGs, deduplicated `images[]`):
    - `mat_alpine_stone.png`
    - `mat_granite_flagstone.png`
    - `mat_alpine_wood.png`
    - `mat_forged_iron.png`
- Every closed shell is wound outward directly (never global
  `bmesh.ops.recalc_face_normals`), verified for 0 inverted closed shells,
  0 normal mismatches, linear `COLOR_0 >= 0.27`, zero `COLOR_1`, opaque matte
  PBR (`roughnessFactor = 0.96`, `metallicFactor = 0.0`, `specularFactor = 0.0`,
  `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_pass_monument.py"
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

ASSET_ID = "pp_pass_monument"
FOOT_Z0 = -1.95

# Shared canonical material textures (LOAD READ-ONLY; never create/overwrite)
TEX_FILES = {
    "stone": "mat_alpine_stone.png",
    "flagstone": "mat_granite_flagstone.png",
    "wood": "mat_alpine_wood.png",
    "iron": "mat_forged_iron.png",
}

# Material definitions: (name, tex_key, optional sRGB tint hex or None for white)
MATERIAL_DEFS = [
    ("MonumentStone", "stone", None),
    ("MonumentFlagstone", "flagstone", 0xEBE5DC),
    ("MonumentWood", "wood", None),
    ("MonumentIron", "iron", None),
    ("MonumentBronze", "flagstone", 0xC69754),
    ("MonumentSnow", "flagstone", 0xF5F9FF),
]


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
    """Smooth sRGB vertex colour kept >= 0.63 so exported linear COLOR_0 stays >= 0.35."""
    v = max(0.63, min(0.99, v))
    return (
        clamp01(v - cool * 0.032 + warm * 0.024),
        clamp01(v - cool * 0.014 + warm * 0.010),
        clamp01(v + cool * 0.034 - warm * 0.018),
        1.0,
    )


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
# Per-shell outward-wound BMesh builders (NEVER global recalc_face_normals!)
# ---------------------------------------------------------------------------


def _ensure_shell_outward(faces: list[bmesh.types.BMFace]) -> None:
    """Compute signed volume of a closed face shell and flip ONLY if negative."""
    vol6 = 0.0
    for f in faces:
        verts = f.verts
        if len(verts) < 3:
            continue
        p0 = verts[0].co
        for k in range(1, len(verts) - 1):
            p1 = verts[k].co
            p2 = verts[k + 1].co
            vol6 += p0.dot(p1.cross(p2))
    if vol6 < 0.0:
        for f in faces:
            f.normal_flip()


def _tag_shell(
    faces: list[bmesh.types.BMFace],
    uv_layer,
    col_layer,
    mat_idx: int,
    uv_scale: float = 0.42,
    ao_lo: float = 0.72,
    ao_hi: float = 0.98,
    z_lo: float = -1.95,
    z_hi: float = 6.82,
    grain_axis: str = "world",
) -> None:
    _ensure_shell_outward(faces)
    span = max(0.05, z_hi - z_lo)
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        f.normal_update()
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            p = loop.vert.co
            if grain_axis == "snow_patch":
                # Sample exclusively inside the smooth grout-free pale patch of
                # `mat_granite_flagstone.png` (u in [0.14, 0.42], v in [0.12, 0.40])
                u = 0.16 + 0.24 * (0.5 + 0.5 * math.sin(p.x * 1.4 + p.y * 0.9))
                v = 0.14 + 0.24 * (0.5 + 0.5 * math.cos(p.y * 1.3 + p.z * 1.1))
            elif grain_axis == "smooth_plate":
                # Smooth grout-free patch on `mat_granite_flagstone.png` for matte bronze plaque
                u = 0.16 + 0.24 * clamp01(0.5 + p.x * 0.35)
                v = 0.14 + 0.24 * clamp01((p.z - z_lo) / span)
            elif grain_axis == "wood_x":
                if az >= ay and az >= ax:
                    u, v = p.y * uv_scale, p.x * uv_scale
                else:
                    u, v = p.z * uv_scale, p.x * uv_scale
            elif grain_axis == "wood_z":
                if az >= ax and az >= ay:
                    u, v = p.x * uv_scale, p.y * uv_scale
                elif ax >= ay:
                    u, v = p.y * uv_scale, p.z * uv_scale
                else:
                    u, v = p.x * uv_scale, p.z * uv_scale
            else:
                if az >= ax and az >= ay:
                    u, v = p.x * uv_scale + 0.5, p.y * uv_scale + 0.5
                elif ax >= ay:
                    u, v = p.y * uv_scale + 0.5, p.z * uv_scale + 0.5
                else:
                    u, v = p.x * uv_scale + 0.5, p.z * uv_scale + 0.5
            loop[uv_layer].uv = (u, v)

            if grain_axis == "snow_patch":
                # Matte alpine snow: crisp bright sunlit crest, cool slate-blue shaded underside
                up_w = clamp01((n.z + 0.45) / 1.45)
                shade = ao_lo + (ao_hi - ao_lo) * up_w
                cool_w = clamp01(1.0 - up_w * 0.85) * 1.15
                loop[col_layer] = (
                    clamp01(shade - cool_w * 0.055),
                    clamp01(shade - cool_w * 0.018),
                    clamp01(shade + cool_w * 0.025),
                    1.0,
                )
            else:
                t_z = clamp01((p.z - z_lo) / span)
                base_ao = ao_lo + (ao_hi - ao_lo) * (0.28 + 0.72 * t_z)
                up_lift = 0.04 * max(0.0, n.z)
                down_drop = 0.09 * max(0.0, -n.z)
                front_lift = 0.025 * max(0.0, n.y)
                rear_cool = 0.65 * max(0.0, -n.y) + 0.55 * max(0.0, -n.z) + 0.45 * (1.0 - t_z)
                sun_warm = 0.55 * max(0.0, n.z) + 0.35 * max(0.0, n.y)
                shade = base_ao + up_lift + front_lift - down_drop
                if p.z < 0.0:
                    buried_t = clamp01(-p.z / abs(FOOT_Z0))
                    shade = max(0.66, shade - 0.08 * buried_t)
                    rear_cool += 0.5 * buried_t
                loop[col_layer] = ao_col(shade, cool=clamp01(rear_cool), warm=clamp01(sun_warm))


def _chamfer_oct_ring(cx: float, cy: float, w: float, d: float, c: float) -> list[tuple[float, float]]:
    """CCW 8-vertex chamfered rectangle (octagon) in XY centered at (cx, cy)."""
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
    uv_scale: float = 0.42,
    ao_lo: float = 0.72,
    ao_hi: float = 0.98,
    grain_axis: str = "world",
) -> None:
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
    _tag_shell(faces, uv_layer, col_layer, mat_idx, uv_scale, ao_lo, ao_hi, z0, z1, grain_axis)


def add_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
    rot_x: float = 0.0,
    rot_y: float = 0.0,
    rot_z: float = 0.0,
    uv_scale: float = 0.45,
    ao_lo: float = 0.74,
    ao_hi: float = 0.98,
    grain_axis: str = "world",
) -> None:
    mat = (
        Matrix.Translation((cx, cy, cz))
        @ Matrix.Rotation(rot_z, 4, "Z")
        @ Matrix.Rotation(rot_y, 4, "Y")
        @ Matrix.Rotation(rot_x, 4, "X")
        @ Matrix.Diagonal((sx, sy, sz, 1.0))
    )
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    verts = ret["verts"]
    faces = list({f for v in verts for f in v.link_faces})
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx, uv_scale, ao_lo, ao_hi,
        cz - sz * 0.5, cz + sz * 0.5, grain_axis,
    )


def add_tapered_box(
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
    uv_scale: float = 0.45,
    ao_lo: float = 0.74,
    ao_hi: float = 0.98,
) -> None:
    hx0, hy0 = w0 * 0.5, d0 * 0.5
    hx1, hy1 = w1 * 0.5, d1 * 0.5
    v0 = bm.verts.new((cx - hx0, cy - hy0, z0))
    v1 = bm.verts.new((cx + hx0, cy - hy0, z0))
    v2 = bm.verts.new((cx + hx0, cy + hy0, z0))
    v3 = bm.verts.new((cx - hx0, cy + hy0, z0))
    v4 = bm.verts.new((cx - hx1, cy - hy1, z1))
    v5 = bm.verts.new((cx + hx1, cy - hy1, z1))
    v6 = bm.verts.new((cx + hx1, cy + hy1, z1))
    v7 = bm.verts.new((cx - hx1, cy + hy1, z1))
    faces = [
        bm.faces.new((v0, v3, v2, v1)),
        bm.faces.new((v4, v5, v6, v7)),
        bm.faces.new((v0, v1, v5, v4)),
        bm.faces.new((v1, v2, v6, v5)),
        bm.faces.new((v2, v3, v7, v6)),
        bm.faces.new((v3, v0, v4, v7)),
    ]
    _tag_shell(faces, uv_layer, col_layer, mat_idx, uv_scale, ao_lo, ao_hi, z0, z1)


def add_cylinder_axis(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    p0: Vector,
    p1: Vector,
    r0: float,
    r1: float,
    segs: int = 12,
    uv_scale: float = 0.55,
    ao_lo: float = 0.74,
    ao_hi: float = 0.98,
) -> None:
    axis = p1 - p0
    if axis.length < 1e-5:
        return
    z_dir = axis.normalized()
    up = Vector((0.0, 0.0, 1.0)) if abs(z_dir.z) < 0.95 else Vector((1.0, 0.0, 0.0))
    x_dir = up.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()
    ring0, ring1 = [], []
    for k in range(segs):
        a = 2.0 * math.pi * k / segs
        d = x_dir * math.cos(a) + y_dir * math.sin(a)
        ring0.append(bm.verts.new(p0 + d * r0))
        ring1.append(bm.verts.new(p1 + d * r1))
    faces = [
        bm.faces.new(tuple(reversed(ring0))),
        bm.faces.new(tuple(ring1)),
    ]
    for k in range(segs):
        kn = (k + 1) % segs
        faces.append(bm.faces.new((ring0[k], ring0[kn], ring1[kn], ring1[k])))
    _tag_shell(faces, uv_layer, col_layer, mat_idx, uv_scale, ao_lo, ao_hi, min(p0.z, p1.z), max(p0.z, p1.z))


def add_extruded_poly_local(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    pts_xz: list[tuple[float, float]],
    y0: float,
    y1: float,
    xform: Matrix,
    uv_scale: float = 0.55,
    ao_lo: float = 0.76,
    ao_hi: float = 0.98,
    grain_axis: str = "world",
) -> None:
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
    _tag_shell(faces, uv_layer, col_layer, mat_idx, uv_scale, ao_lo, ao_hi, min(zs), max(zs), grain_axis)


def add_beveled_bar_local(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cz: float,
    w0: float,
    h0: float,
    w1: float,
    h1: float,
    y0: float,
    y1: float,
    xform: Matrix,
    uv_scale: float = 0.90,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
) -> None:
    """Closed tapered/beveled relief tablet in local XZ extruded from y0 to y1."""
    b0 = [
        bm.verts.new(xform @ Vector((cx - w0 * 0.5, y0, cz - h0 * 0.5))),
        bm.verts.new(xform @ Vector((cx + w0 * 0.5, y0, cz - h0 * 0.5))),
        bm.verts.new(xform @ Vector((cx + w0 * 0.5, y0, cz + h0 * 0.5))),
        bm.verts.new(xform @ Vector((cx - w0 * 0.5, y0, cz + h0 * 0.5))),
    ]
    f0 = [
        bm.verts.new(xform @ Vector((cx - w1 * 0.5, y1, cz - h1 * 0.5))),
        bm.verts.new(xform @ Vector((cx + w1 * 0.5, y1, cz - h1 * 0.5))),
        bm.verts.new(xform @ Vector((cx + w1 * 0.5, y1, cz + h1 * 0.5))),
        bm.verts.new(xform @ Vector((cx - w1 * 0.5, y1, cz + h1 * 0.5))),
    ]
    faces = [
        bm.faces.new(tuple(b0)),
        bm.faces.new(tuple(reversed(f0))),
    ]
    for i in range(4):
        j = (i + 1) % 4
        faces.append(bm.faces.new((b0[i], f0[i], f0[j], b0[j])))
    zs = [v.co.z for v in b0 + f0]
    _tag_shell(faces, uv_layer, col_layer, mat_idx, uv_scale, ao_lo, ao_hi, min(zs), max(zs))


def add_uv_sphere(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    center: Vector,
    radius: float,
    segs: int = 10,
    rings: int = 5,
    uv_scale: float = 0.80,
    ao_lo: float = 0.76,
    ao_hi: float = 0.98,
) -> None:
    ret = bmesh.ops.create_uvsphere(
        bm,
        u_segments=segs,
        v_segments=rings,
        radius=radius,
        matrix=Matrix.Translation(center),
    )
    verts = ret["verts"]
    faces = list({f for v in verts for f in v.link_faces})
    _tag_shell(faces, uv_layer, col_layer, mat_idx, uv_scale, ao_lo, ao_hi, center.z - radius, center.z + radius)


def add_snow_pillow(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    z_base: float,
    rx: float,
    ry: float,
    height: float,
    segs: int = 10,
    rings: int = 3,
    drift_x: float = 0.0,
    drift_y: float = 0.0,
) -> None:
    """Sculpted smooth matte alpine snow cushion with flat tucked underside and wind-drifted dome."""
    ring_verts = []
    for ri in range(rings):
        t = ri / rings  # 0 at skirt rim, approaching 1 near crown
        phi = t * (math.pi * 0.44)
        rr = math.cos(phi)
        zz = z_base + height * (math.sin(phi) ** 0.82)
        ring = []
        for s in range(segs):
            a = 2.0 * math.pi * s / segs
            ca, sa = math.cos(a), math.sin(a)
            # Gentle organic drift wave without harsh creases
            wob = 1.0 + 0.07 * math.sin(2.0 * a + 0.6) + 0.04 * math.cos(3.0 * a - 0.4)
            px = cx + rx * rr * ca * wob + drift_x * (t ** 1.2)
            py = cy + ry * rr * sa * wob + drift_y * (t ** 1.2)
            pz = zz + (0.014 * height * math.sin(a + 0.7) if ri > 0 else 0.0)
            ring.append(bm.verts.new((px, py, pz)))
        ring_verts.append(ring)

    apex = bm.verts.new((cx + drift_x, cy + drift_y, z_base + height))
    faces = [bm.faces.new(tuple(reversed(ring_verts[0])))]
    for ri in range(rings - 1):
        ra, rb = ring_verts[ri], ring_verts[ri + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            faces.append(bm.faces.new((ra[s], ra[sn], rb[sn], rb[s])))
    top_r = ring_verts[-1]
    for s in range(segs):
        sn = (s + 1) % segs
        faces.append(bm.faces.new((top_r[s], top_r[sn], apex)))

    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=0.1, ao_lo=0.88, ao_hi=0.99,
        z_lo=z_base, z_hi=z_base + height, grain_axis="snow_patch",
    )


def add_chain_span(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    p0: Vector,
    p1: Vector,
    sag: float = 0.24,
    links: int = 7,
) -> None:
    """Chunky travel-poster wrought-iron catenary chain between two bollards.

    Uses alternating vertical/horizontal forged link blocks along a true parabolic
    catenary with generous >= 4.2 cm thickness so it never shimmers at 800p.
    """
    pts = []
    for i in range(links + 1):
        t = i / links
        p = p0.lerp(p1, t)
        p.z -= 4.0 * sag * t * (1.0 - t)
        pts.append(p)

    # Anchor eyelet rings at both bollard collar ends
    span_dir = (p1 - p0).normalized()
    for end_pt, sgn in ((p0, 1.0), (p1, -1.0)):
        eye_c = end_pt + span_dir * (sgn * 0.04)
        add_box(
            bm, uv_layer, col_layer, mat_idx,
            eye_c.x, eye_c.y, eye_c.z,
            sx=0.09, sy=0.09, sz=0.09,
            uv_scale=1.0, ao_lo=0.76, ao_hi=0.94,
        )

    for i in range(links):
        a, b = pts[i], pts[i + 1]
        mid = (a + b) * 0.5
        seg = b - a
        seg_len = seg.length
        fwd = seg.normalized()
        up = Vector((0.0, 0.0, 1.0))
        side = fwd.cross(up)
        if side.length < 1e-4:
            side = Vector((1.0, 0.0, 0.0))
        else:
            side.normalize()
        true_up = side.cross(fwd).normalized()

        # Alternate link orientation: even links taller vertically, odd links wider horizontally
        if i % 2 == 0:
            w_side, h_up = 0.048, 0.098
        else:
            w_side, h_up = 0.096, 0.050

        # Build local link box aligned with (fwd, side, true_up), slightly overlapping neighbours
        half_l = seg_len * 0.56
        basis = Matrix((
            (fwd.x, side.x, true_up.x, mid.x),
            (fwd.y, side.y, true_up.y, mid.y),
            (fwd.z, side.z, true_up.z, mid.z),
            (0.0,   0.0,    0.0,       1.0),
        ))
        mat = basis @ Matrix.Diagonal((half_l * 2.0, w_side, h_up, 1.0))
        ret = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
        verts = ret["verts"]
        faces = list({f for v in verts for f in v.link_faces})
        _tag_shell(
            faces, uv_layer, col_layer, mat_idx,
            uv_scale=1.0, ao_lo=0.74, ao_hi=0.94,
            z_lo=mid.z - 0.1, z_hi=mid.z + 0.1,
        )


# ---------------------------------------------------------------------------
# Hero Geometry Assembly — `pp_pass_monument` (Pass 2 High-Detail Polish)
# ---------------------------------------------------------------------------


def build_pass_monument(mats: list[bpy.types.Material], m: dict[str, int]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("COLOR_0")

    stone = m["MonumentStone"]
    flag = m["MonumentFlagstone"]
    wood = m["MonumentWood"]
    iron = m["MonumentIron"]
    bronze = m["MonumentBronze"]
    snow = m["MonumentSnow"]

    # -----------------------------------------------------------------------
    # 1. BURIED BATTERED GRANITE FOUNDATION (Z = -1.95 .. +0.04 m)
    #    Deep enough for 100% zero floating edges on 35-deg alpine slopes!
    # -----------------------------------------------------------------------
    add_chamfer_prism(
        bm, uv_layer, col_layer, stone,
        0.0, 0.0, FOOT_Z0, 0.04,
        w0=5.32, d0=4.72, c0=0.88,
        w1=4.94, d1=4.34, c1=0.80,
        uv_scale=0.38, ao_lo=0.68, ao_hi=0.86,
    )

    # -----------------------------------------------------------------------
    # 2. TWO-STEP CHAMFERED OCTAGONAL GRANITE PLAZA PLATFORM (Z = 0.00..0.70)
    # -----------------------------------------------------------------------
    add_chamfer_prism(
        bm, uv_layer, col_layer, stone,
        0.0, 0.0, 0.00, 0.26,
        w0=4.96, d0=4.36, c0=0.80,
        w1=4.92, d1=4.32, c1=0.80,
        uv_scale=0.40, ao_lo=0.74, ao_hi=0.90,
    )
    add_chamfer_prism(
        bm, uv_layer, col_layer, flag,
        0.0, 0.0, 0.25, 0.34,
        w0=5.04, d0=4.44, c0=0.82,
        w1=5.00, d1=4.40, c1=0.82,
        uv_scale=0.34, ao_lo=0.84, ao_hi=0.98,
    )
    add_chamfer_prism(
        bm, uv_layer, col_layer, stone,
        0.0, 0.0, 0.33, 0.61,
        w0=3.78, d0=3.30, c0=0.62,
        w1=3.74, d1=3.26, c1=0.62,
        uv_scale=0.40, ao_lo=0.76, ao_hi=0.92,
    )
    add_chamfer_prism(
        bm, uv_layer, col_layer, flag,
        0.0, 0.0, 0.60, 0.70,
        w0=3.86, d0=3.38, c0=0.64,
        w1=3.82, d1=3.34, c1=0.64,
        uv_scale=0.34, ao_lo=0.86, ao_hi=0.99,
    )
    # Welcoming front (+Y) approach step linking Step 1 to Step 2
    add_box(
        bm, uv_layer, col_layer, flag,
        0.0, 1.88, 0.43,
        sx=2.10, sy=0.52, sz=0.18,
        uv_scale=0.36, ao_lo=0.84, ao_hi=0.98,
    )

    # -----------------------------------------------------------------------
    # 3. FOUR CORNER STONE BOLLARDS + SNOW CAPS + REAR/SIDE WROUGHT-IRON CHAINS
    #    (+Y front selfie stair stays wide open!)
    # -----------------------------------------------------------------------
    bollard_xy = [(-1.98, 1.66), (1.98, 1.66), (1.98, -1.66), (-1.98, -1.66)]
    for bi, (bx, by) in enumerate(bollard_xy):
        add_chamfer_prism(
            bm, uv_layer, col_layer, stone,
            bx, by, 0.32, 1.02,
            w0=0.40, d0=0.40, c0=0.09,
            w1=0.32, d1=0.32, c1=0.07,
            uv_scale=0.55, ao_lo=0.76, ao_hi=0.94,
        )
        add_chamfer_prism(
            bm, uv_layer, col_layer, iron,
            bx, by, 0.88, 0.96,
            w0=0.35, d0=0.35, c0=0.08,
            w1=0.35, d1=0.35, c1=0.08,
            uv_scale=0.80, ao_lo=0.78, ao_hi=0.94,
        )
        add_tapered_box(
            bm, uv_layer, col_layer, flag,
            bx, by, 1.01, 1.17,
            w0=0.36, d0=0.36, w1=0.12, d1=0.12,
            uv_scale=0.55, ao_lo=0.86, ao_hi=0.99,
        )
        # Sculpted wind-drifted alpine snow cushion crowning each bollard cap
        add_snow_pillow(
            bm, uv_layer, col_layer, snow,
            bx, by, 1.11,
            rx=0.175, ry=0.175, height=0.115,
            segs=6, rings=2,
            drift_x=-0.025 if bi % 2 == 0 else -0.015,
            drift_y=-0.020,
        )

    # Chunky wrought-iron chains linking left (-X), right (+X), and rear (-Y) bollards
    chain_z = 0.92
    # Left side (-X): front-left to rear-left
    add_chain_span(
        bm, uv_layer, col_layer, iron,
        Vector((-1.98, 1.50, chain_z)), Vector((-1.98, -1.50, chain_z)),
        sag=0.25, links=6,
    )
    # Right side (+X): front-right to rear-right
    add_chain_span(
        bm, uv_layer, col_layer, iron,
        Vector((1.98, 1.50, chain_z)), Vector((1.98, -1.50, chain_z)),
        sag=0.25, links=6,
    )
    # Rear (-Y): rear-left to rear-right
    add_chain_span(
        bm, uv_layer, col_layer, iron,
        Vector((-1.82, -1.66, chain_z)), Vector((1.82, -1.66, chain_z)),
        sag=0.28, links=6,
    )

    # -----------------------------------------------------------------------
    # 4. MONUMENTAL GRANITE OBELISK / STELE (Z = 0.68 .. 6.18 m)
    # -----------------------------------------------------------------------
    add_chamfer_prism(
        bm, uv_layer, col_layer, stone,
        0.0, 0.0, 0.68, 1.48,
        w0=2.32, d0=1.86, c0=0.36,
        w1=2.12, d1=1.70, c1=0.32,
        uv_scale=0.42, ao_lo=0.76, ao_hi=0.94,
    )
    add_chamfer_prism(
        bm, uv_layer, col_layer, flag,
        0.0, 0.0, 1.47, 1.66,
        w0=2.28, d0=1.84, c0=0.36,
        w1=2.22, d1=1.78, c1=0.35,
        uv_scale=0.40, ao_lo=0.84, ao_hi=0.98,
    )
    add_chamfer_prism(
        bm, uv_layer, col_layer, stone,
        0.0, 0.0, 1.65, 1.88,
        w0=2.04, d0=1.62, c0=0.32,
        w1=1.74, d1=1.32, c1=0.27,
        uv_scale=0.44, ao_lo=0.78, ao_hi=0.95,
    )

    shaft_z0, shaft_z1 = 1.86, 5.42
    shaft_w0, shaft_d0 = 1.72, 1.30
    shaft_w1, shaft_d1 = 1.16, 0.88
    add_chamfer_prism(
        bm, uv_layer, col_layer, stone,
        0.0, 0.0, shaft_z0, shaft_z1,
        w0=shaft_w0, d0=shaft_d0, c0=0.26,
        w1=shaft_w1, d1=shaft_d1, c1=0.18,
        uv_scale=0.42, ao_lo=0.78, ao_hi=0.97,
    )

    batter_dy = (shaft_d0 - shaft_d1) * 0.5
    batter_dz = shaft_z1 - shaft_z0
    batter_pitch = math.atan2(batter_dy, batter_dz)

    def front_y(z: float) -> float:
        t = (z - shaft_z0) / batter_dz
        return (shaft_d0 * 0.5) * (1.0 - t) + (shaft_d1 * 0.5) * t

    # Upper collar cornice belt + stepped cap collar + pyramidal stone crown
    add_chamfer_prism(
        bm, uv_layer, col_layer, flag,
        0.0, 0.0, 5.40, 5.64,
        w0=1.34, d0=1.04, c0=0.22,
        w1=1.44, d1=1.14, c1=0.24,
        uv_scale=0.46, ao_lo=0.86, ao_hi=0.99,
    )
    add_chamfer_prism(
        bm, uv_layer, col_layer, stone,
        0.0, 0.0, 5.63, 5.76,
        w0=1.26, d0=0.98, c0=0.20,
        w1=1.18, d1=0.92, c1=0.19,
        uv_scale=0.48, ao_lo=0.84, ao_hi=0.98,
    )
    add_chamfer_prism(
        bm, uv_layer, col_layer, stone,
        0.0, 0.0, 5.75, 6.18,
        w0=1.18, d0=0.92, c0=0.19,
        w1=0.28, d1=0.24, c1=0.05,
        uv_scale=0.50, ao_lo=0.86, ao_hi=0.99,
    )

    # Sculpted alpine snow mantle resting on the pyramidal crown & upper cornice ledges
    add_snow_pillow(
        bm, uv_layer, col_layer, snow,
        0.0, 0.28, 5.84,
        rx=0.47, ry=0.23, height=0.27,
        segs=8, rings=2, drift_x=-0.04, drift_y=-0.10,
    )
    add_snow_pillow(
        bm, uv_layer, col_layer, snow,
        0.0, -0.28, 5.84,
        rx=0.49, ry=0.24, height=0.28,
        segs=8, rings=2, drift_x=-0.03, drift_y=0.10,
    )
    add_snow_pillow(
        bm, uv_layer, col_layer, snow,
        -0.38, 0.0, 5.82,
        rx=0.24, ry=0.38, height=0.27,
        segs=6, rings=2, drift_x=0.10, drift_y=-0.02,
    )
    add_snow_pillow(
        bm, uv_layer, col_layer, snow,
        0.36, 0.0, 5.82,
        rx=0.23, ry=0.36, height=0.25,
        segs=6, rings=2, drift_x=-0.09, drift_y=-0.02,
    )
    # Soft snow drifts perched along the projecting upper cornice shelf (Z = 5.62..5.74)
    for scx, scy, srx, sry in (
        (-0.22, 0.50, 0.44, 0.125),
        (0.26, -0.50, 0.46, 0.125),
        (-0.62, 0.06, 0.135, 0.34),
        (0.62, -0.06, 0.135, 0.32),
    ):
        add_snow_pillow(
            bm, uv_layer, col_layer, snow,
            scx, scy, 5.61,
            rx=srx, ry=sry, height=0.115,
            segs=6, rings=2, drift_x=-0.02, drift_y=-0.01,
        )

    # -----------------------------------------------------------------------
    # 5. UPGRADED BRONZE ELEVATION PLAQUE ON +Y FACE
    #    Corbelled stone sill, pediment hood, forged-iron frame & beveled relief bands
    # -----------------------------------------------------------------------
    plaque_cz = 2.94
    plaque_cy = front_y(plaque_cz)
    plaque_xf = (
        Matrix.Translation((0.0, plaque_cy, plaque_cz))
        @ Matrix.Rotation(batter_pitch, 4, "X")
    )

    pw, ph = 0.86, 1.12
    # Warm matte bronze recessed elevation plate (grout-free smooth patch UV!)
    add_extruded_poly_local(
        bm, uv_layer, col_layer, bronze,
        [(-pw * 0.5, -ph * 0.5), (pw * 0.5, -ph * 0.5), (pw * 0.5, ph * 0.5), (-pw * 0.5, ph * 0.5)],
        y0=-0.05, y1=0.042, xform=plaque_xf, uv_scale=0.45, ao_lo=0.84, ao_hi=0.98,
        grain_axis="smooth_plate",
    )

    # Forged-iron outer border frame (4 rails + 4 corner bolt studs)
    bw = 0.085
    fw, fh = pw + bw * 1.6, ph + bw * 1.6
    for sz_sign in (-1.0, 1.0):
        zc = sz_sign * (ph * 0.5 + bw * 0.35)
        add_extruded_poly_local(
            bm, uv_layer, col_layer, iron,
            [(-fw * 0.5, zc - bw * 0.5), (fw * 0.5, zc - bw * 0.5),
             (fw * 0.5, zc + bw * 0.5), (-fw * 0.5, zc + bw * 0.5)],
            y0=-0.05, y1=0.088, xform=plaque_xf, uv_scale=0.80, ao_lo=0.78, ao_hi=0.96,
        )
    for sx_sign in (-1.0, 1.0):
        xc = sx_sign * (pw * 0.5 + bw * 0.35)
        add_extruded_poly_local(
            bm, uv_layer, col_layer, iron,
            [(xc - bw * 0.5, -ph * 0.5 + 0.01), (xc + bw * 0.5, -ph * 0.5 + 0.01),
             (xc + bw * 0.5, ph * 0.5 - 0.01), (xc - bw * 0.5, ph * 0.5 - 0.01)],
            y0=-0.05, y1=0.088, xform=plaque_xf, uv_scale=0.80, ao_lo=0.78, ao_hi=0.96,
        )
    for sx_sign in (-1.0, 1.0):
        for sz_sign in (-1.0, 1.0):
            bx = sx_sign * (pw * 0.5 + bw * 0.35)
            bz = sz_sign * (ph * 0.5 + bw * 0.35)
            add_beveled_bar_local(
                bm, uv_layer, col_layer, iron,
                bx, bz, 0.095, 0.095, 0.062, 0.062,
                y0=0.065, y1=0.125, xform=plaque_xf, uv_scale=1.0, ao_lo=0.82, ao_hi=0.98,
            )

    # Beveled relief bands on the bronze elevation plate:
    # 1) Upper pass-name header band (beveled iron plaque bar)
    add_beveled_bar_local(
        bm, uv_layer, col_layer, iron,
        0.0, 0.33, 0.68, 0.11, 0.62, 0.075,
        y0=0.032, y1=0.074, xform=plaque_xf, uv_scale=0.90, ao_lo=0.80, ao_hi=0.97,
    )
    # 2) Central bold stepped "830 M" elevation badge tablet (beveled bronze outer + iron inner band)
    add_beveled_bar_local(
        bm, uv_layer, col_layer, flag,
        0.0, 0.05, 0.66, 0.25, 0.60, 0.20,
        y0=0.034, y1=0.066, xform=plaque_xf, uv_scale=0.60, ao_lo=0.88, ao_hi=0.99,
    )
    add_beveled_bar_local(
        bm, uv_layer, col_layer, iron,
        0.0, 0.05, 0.52, 0.13, 0.48, 0.10,
        y0=0.055, y1=0.084, xform=plaque_xf, uv_scale=0.90, ao_lo=0.80, ao_hi=0.97,
    )
    # 3) Lower beveled alpine chevron mountain-pass motif & footer rule
    add_beveled_bar_local(
        bm, uv_layer, col_layer, iron,
        0.0, -0.34, 0.62, 0.075, 0.58, 0.052,
        y0=0.032, y1=0.068, xform=plaque_xf, uv_scale=0.90, ao_lo=0.80, ao_hi=0.96,
    )
    # Sculpted alpine twin-peak chevron emblem above footer rule
    peak_emblem_xz = [
        (-0.24, -0.25),
        (0.24, -0.25),
        (0.10, -0.14),
        (0.03, -0.20),
        (-0.08, -0.11),
    ]
    add_extruded_poly_local(
        bm, uv_layer, col_layer, iron,
        peak_emblem_xz, y0=0.032, y1=0.072, xform=plaque_xf, uv_scale=0.95, ao_lo=0.80, ao_hi=0.96,
    )

    # Corbelled stone sill shelf beneath plaque + two stepped stone corbel brackets!
    sill_z = -ph * 0.5 - bw - 0.03
    add_beveled_bar_local(
        bm, uv_layer, col_layer, flag,
        0.0, sill_z, fw + 0.18, 0.11, fw + 0.12, 0.08,
        y0=-0.06, y1=0.165, xform=plaque_xf, uv_scale=0.48, ao_lo=0.84, ao_hi=0.99,
    )
    for cx_corb in (-0.36, 0.36):
        add_beveled_bar_local(
            bm, uv_layer, col_layer, stone,
            cx_corb, sill_z - 0.11, 0.16, 0.15, 0.11, 0.09,
            y0=-0.05, y1=0.13, xform=plaque_xf, uv_scale=0.55, ao_lo=0.76, ao_hi=0.94,
        )

    # Sculpted triangular/chamfered stone pediment hood crowning the plaque!
    hood_z0 = ph * 0.5 + bw - 0.01
    pediment_xz = [
        (-fw * 0.5 - 0.10, hood_z0),
        (fw * 0.5 + 0.10, hood_z0),
        (fw * 0.5 + 0.07, hood_z0 + 0.08),
        (0.10, hood_z0 + 0.25),
        (-0.10, hood_z0 + 0.25),
        (-fw * 0.5 - 0.07, hood_z0 + 0.08),
    ]
    add_extruded_poly_local(
        bm, uv_layer, col_layer, flag,
        pediment_xz, y0=-0.06, y1=0.16, xform=plaque_xf, uv_scale=0.46, ao_lo=0.86, ao_hi=0.99,
    )
    # Recessed stone tympanum triangle inside pediment hood
    tymp_xz = [
        (-fw * 0.36, hood_z0 + 0.03),
        (fw * 0.36, hood_z0 + 0.03),
        (0.0, hood_z0 + 0.18),
    ]
    add_extruded_poly_local(
        bm, uv_layer, col_layer, stone,
        tymp_xz, y0=0.08, y1=0.175, xform=plaque_xf, uv_scale=0.55, ao_lo=0.78, ao_hi=0.95,
    )

    # -----------------------------------------------------------------------
    # 6. REFINED CARVED CIRCULAR PENGUIN-CREST MEDALLION (+Y FACE, Z = 4.52 m)
    #    18-sided smooth stone ring, 8 compass-notch lugs, sculpted flipper,
    #    brow/eye step, and 2-part proud amber wedge beak!
    # -----------------------------------------------------------------------
    med_cz = 4.54
    med_cy = front_y(med_cz)
    med_xf = (
        Matrix.Translation((0.0, med_cy, med_cz))
        @ Matrix.Rotation(batter_pitch, 4, "X")
    )
    med_normal = (med_xf.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
    med_center = Vector((0.0, med_cy, med_cz))

    # Outer beveled dressed stone bezel disc (16-sided, velvety smooth)
    add_cylinder_axis(
        bm, uv_layer, col_layer, flag,
        med_center - med_normal * 0.05,
        med_center + med_normal * 0.080,
        r0=0.50, r1=0.45, segs=16, uv_scale=0.55, ao_lo=0.84, ao_hi=0.99,
    )
    # 8 carved stone compass-notch bezel lugs (4 bold N/S/E/W + 4 smaller NE/NW/SE/SW)
    for k in range(8):
        ang = k * (math.pi * 0.25)
        is_cardinal = (k % 2 == 0)
        r_mid = 0.485 if is_cardinal else 0.470
        lw = 0.095 if is_cardinal else 0.065
        lh = 0.070 if is_cardinal else 0.050
        lx = r_mid * math.cos(ang)
        lz = r_mid * math.sin(ang)
        lug_xf = med_xf @ Matrix.Translation((lx, 0.0, lz)) @ Matrix.Rotation(ang, 4, "Y")
        add_beveled_bar_local(
            bm, uv_layer, col_layer, flag,
            0.0, 0.0, lw, lh, lw * 0.78, lh * 0.76,
            y0=-0.02, y1=0.095, xform=lug_xf, uv_scale=0.60, ao_lo=0.86, ao_hi=0.99,
        )

    # Recessed forged-iron inner bezel ring
    add_cylinder_axis(
        bm, uv_layer, col_layer, iron,
        med_center + med_normal * 0.060,
        med_center + med_normal * 0.100,
        r0=0.39, r1=0.37, segs=16, uv_scale=0.80, ao_lo=0.78, ao_hi=0.95,
    )
    # Pale carved granite crest field
    add_cylinder_axis(
        bm, uv_layer, col_layer, flag,
        med_center + med_normal * 0.085,
        med_center + med_normal * 0.112,
        r0=0.335, r1=0.335, segs=16, uv_scale=0.60, ao_lo=0.88, ao_hi=0.99,
    )

    # Sculpted Penguin-Crest Relief (facing right +X in proud profile):
    # 1) Dark slate head, proud brow crown, back sweep, and lower body
    penguin_body_xz = [
        (-0.14, -0.25),
        (0.15, -0.25),
        (0.17, -0.07),
        (0.13, 0.07),
        (0.11, 0.14),
        (0.13, 0.19),   # proud sculpted brow ridge!
        (0.05, 0.25),   # crown crest
        (-0.06, 0.25),
        (-0.15, 0.18),
        (-0.18, 0.05),
        (-0.20, -0.11),
    ]
    add_extruded_poly_local(
        bm, uv_layer, col_layer, iron,
        penguin_body_xz, y0=0.100, y1=0.152, xform=med_xf, uv_scale=0.95, ao_lo=0.80, ao_hi=0.96,
    )
    # 2) Pale carved granite belly & curved cheek sweep
    penguin_belly_xz = [
        (-0.03, -0.22),
        (0.12, -0.22),
        (0.14, -0.06),
        (0.10, 0.06),
        (0.04, 0.11),
        (-0.03, 0.06),
        (-0.06, -0.08),
    ]
    add_extruded_poly_local(
        bm, uv_layer, col_layer, flag,
        penguin_belly_xz, y0=0.142, y1=0.168, xform=med_xf, uv_scale=0.80, ao_lo=0.90, ao_hi=0.99,
    )
    # 3) Sculpted raised dark slate flipper relief sweeping down-back across chest!
    penguin_flipper_xz = [
        (-0.12, 0.05),
        (-0.03, 0.03),
        (0.04, -0.14),
        (-0.04, -0.19),
        (-0.13, -0.09),
    ]
    add_extruded_poly_local(
        bm, uv_layer, col_layer, iron,
        penguin_flipper_xz, y0=0.154, y1=0.184, xform=med_xf, uv_scale=0.95, ao_lo=0.78, ao_hi=0.95,
    )
    # 4) Sculpted brow/eye step: rounded pale cheek highlight + crisp hexagonal dark eye boss
    eye_cheek_xz = [
        (0.005, 0.155),
        (0.035, 0.128),
        (0.078, 0.135),
        (0.092, 0.168),
        (0.072, 0.198),
        (0.025, 0.195),
    ]
    add_extruded_poly_local(
        bm, uv_layer, col_layer, flag,
        eye_cheek_xz, y0=0.145, y1=0.168, xform=med_xf, uv_scale=0.80, ao_lo=0.92, ao_hi=0.99,
    )
    eye_center = med_xf @ Vector((0.052, 0.162, 0.166))
    add_cylinder_axis(
        bm, uv_layer, col_layer, iron,
        eye_center, eye_center + med_normal * 0.024,
        r0=0.024, r1=0.017, segs=6, uv_scale=1.0, ao_lo=0.76, ao_hi=0.94,
    )
    # 5) Crisper 2-part sculpted warm bronze-amber wedge beak (upper hooked ridge + lower jaw)
    beak_upper_xz = [
        (0.09, 0.135),
        (0.285, 0.138),
        (0.255, 0.162),
        (0.10, 0.202),
    ]
    add_extruded_poly_local(
        bm, uv_layer, col_layer, bronze,
        beak_upper_xz, y0=0.108, y1=0.188, xform=med_xf, uv_scale=0.90, ao_lo=0.88, ao_hi=0.99,
    )
    beak_lower_xz = [
        (0.09, 0.102),
        (0.235, 0.125),
        (0.095, 0.138),
    ]
    add_extruded_poly_local(
        bm, uv_layer, col_layer, bronze,
        beak_lower_xz, y0=0.108, y1=0.174, xform=med_xf, uv_scale=0.90, ao_lo=0.80, ao_hi=0.94,
    )

    # -----------------------------------------------------------------------
    # 6B. REAR (-Y) CARVED COMPASS MEDALLION & CARVED ALTITUDE TABLET
    #     Gives full 360-degree alpine monument polish!
    # -----------------------------------------------------------------------
    rear_med_z = 4.46
    rear_med_c = Vector((0.0, -front_y(rear_med_z), rear_med_z))
    rear_med_xf = (
        Matrix.Translation(rear_med_c)
        @ Matrix.Rotation(-batter_pitch, 4, "X")
        @ Matrix.Rotation(math.pi, 4, "Z")  # local +Y points outward along world -Y
    )
    rear_normal = (rear_med_xf.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
    add_cylinder_axis(
        bm, uv_layer, col_layer, flag,
        rear_med_c - rear_normal * 0.05,
        rear_med_c + rear_normal * 0.070,
        r0=0.39, r1=0.35, segs=12, uv_scale=0.55, ao_lo=0.82, ao_hi=0.97,
    )
    add_cylinder_axis(
        bm, uv_layer, col_layer, iron,
        rear_med_c + rear_normal * 0.055,
        rear_med_c + rear_normal * 0.095,
        r0=0.18, r1=0.14, segs=12, uv_scale=0.85, ao_lo=0.78, ao_hi=0.94,
    )
    # 4 cardinal compass pointers on rear medallion
    for k in range(4):
        ang = k * (math.pi * 0.5)
        lx, lz = 0.25 * math.cos(ang), 0.25 * math.sin(ang)
        lug_xf = rear_med_xf @ Matrix.Translation((lx, 0.0, lz)) @ Matrix.Rotation(ang, 4, "Y")
        add_beveled_bar_local(
            bm, uv_layer, col_layer, iron,
            0.0, 0.0, 0.13, 0.055, 0.09, 0.038,
            y0=0.05, y1=0.095, xform=lug_xf, uv_scale=0.90, ao_lo=0.78, ao_hi=0.95,
        )

    # Carved Rear Altitude Tablet on -Y face (Z = 2.40 .. 3.45 m)
    rtab_cz = 2.94
    rtab_cy = -front_y(rtab_cz)
    rtab_xf = (
        Matrix.Translation((0.0, rtab_cy, rtab_cz))
        @ Matrix.Rotation(-batter_pitch, 4, "X")
        @ Matrix.Rotation(math.pi, 4, "Z")  # local +Y points outward along world -Y
    )
    # Outer beveled stone tablet surround
    add_beveled_bar_local(
        bm, uv_layer, col_layer, flag,
        0.0, 0.0, 0.88, 1.02, 0.80, 0.94,
        y0=-0.05, y1=0.075, xform=rtab_xf, uv_scale=0.46, ao_lo=0.82, ao_hi=0.97,
    )
    # Recessed inner granite inscription field
    add_beveled_bar_local(
        bm, uv_layer, col_layer, stone,
        0.0, 0.0, 0.68, 0.82, 0.64, 0.78,
        y0=0.055, y1=0.088, xform=rtab_xf, uv_scale=0.52, ao_lo=0.76, ao_hi=0.94,
    )
    # Corbelled stone sill & cap moulding on rear tablet
    add_beveled_bar_local(
        bm, uv_layer, col_layer, flag,
        0.0, -0.54, 0.98, 0.11, 0.92, 0.08,
        y0=-0.05, y1=0.135, xform=rtab_xf, uv_scale=0.48, ao_lo=0.82, ao_hi=0.97,
    )
    add_beveled_bar_local(
        bm, uv_layer, col_layer, flag,
        0.0, 0.54, 0.96, 0.10, 0.90, 0.075,
        y0=-0.05, y1=0.130, xform=rtab_xf, uv_scale=0.48, ao_lo=0.84, ao_hi=0.98,
    )
    # Carved forged-iron altitude inscription bars + 4 corner bronze pins
    for rz, rw, rh in ((0.20, 0.48, 0.085), (-0.02, 0.38, 0.125), (-0.24, 0.44, 0.060)):
        add_beveled_bar_local(
            bm, uv_layer, col_layer, iron,
            0.0, rz, rw, rh, rw - 0.03, rh - 0.02,
            y0=0.075, y1=0.108, xform=rtab_xf, uv_scale=0.95, ao_lo=0.78, ao_hi=0.95,
        )
    for sx_s in (-1.0, 1.0):
        for sz_s in (-1.0, 1.0):
            add_beveled_bar_local(
                bm, uv_layer, col_layer, bronze,
                sx_s * 0.36, sz_s * 0.42, 0.055, 0.055, 0.038, 0.038,
                y0=0.06, y1=0.105, xform=rtab_xf, uv_scale=1.0, ao_lo=0.84, ao_hi=0.98,
            )

    # -----------------------------------------------------------------------
    # 7. FLANKING TIMBER PASS-SIGNPOST WING BOARDS & COLLAR SIGNBOARD
    #    Upgraded with chamfered end-grain trim, iron corner studs, knee braces,
    #    and sculpted alpine snow cushions along the drip cap & post caps!
    # -----------------------------------------------------------------------
    for sx in (-1.0, 1.0):
        px = sx * 1.44
        py = 0.08
        # Stone collar footing on Step 2 terrace
        add_chamfer_prism(
            bm, uv_layer, col_layer, stone,
            px, py, 0.68, 1.02,
            w0=0.40, d0=0.40, c0=0.08,
            w1=0.34, d1=0.34, c1=0.07,
            uv_scale=0.55, ao_lo=0.76, ao_hi=0.92,
        )
        # Heavy chamfered alpine timber signpost
        add_chamfer_prism(
            bm, uv_layer, col_layer, wood,
            px, py, 0.98, 2.86,
            w0=0.22, d0=0.22, c0=0.035,
            w1=0.20, d1=0.20, c1=0.032,
            uv_scale=0.55, ao_lo=0.76, ao_hi=0.96, grain_axis="wood_z",
        )
        # Iron post cap + tiny alpine snow puff on top
        add_tapered_box(
            bm, uv_layer, col_layer, iron,
            px, py, 2.84, 2.98,
            w0=0.26, d0=0.26, w1=0.10, d1=0.10,
            uv_scale=0.80, ao_lo=0.78, ao_hi=0.96,
        )
        add_snow_pillow(
            bm, uv_layer, col_layer, snow,
            px, py, 2.93,
            rx=0.115, ry=0.115, height=0.078,
            segs=6, rings=2, drift_x=-0.015, drift_y=-0.01,
        )

        # Arrow-pointed directional wing signboard projecting outward to X = +/-2.58 m
        if sx > 0:
            wing_pts = [
                (0.74, 2.04),
                (2.22, 2.04),
                (2.58, 2.28),
                (2.22, 2.52),
                (0.74, 2.52),
            ]
        else:
            wing_pts = [
                (-2.22, 2.04),
                (-0.74, 2.04),
                (-0.74, 2.52),
                (-2.22, 2.52),
                (-2.58, 2.28),
            ]
        add_extruded_poly_local(
            bm, uv_layer, col_layer, wood,
            wing_pts, y0=py - 0.055, y1=py + 0.055, xform=Matrix.Identity(4),
            uv_scale=0.52, ao_lo=0.78, ao_hi=0.98, grain_axis="wood_x",
        )
        # Chamfered timber top/bottom trim battens along each wing board
        for tz in (2.03, 2.53):
            add_box(
                bm, uv_layer, col_layer, wood,
                sx * 1.49, py, tz,
                sx=1.46, sy=0.145, sz=0.045,
                uv_scale=0.55, ao_lo=0.80, ao_hi=0.98, grain_axis="wood_x",
            )
        # Subtle snow drift perched along top edge of each directional wing board
        add_snow_pillow(
            bm, uv_layer, col_layer, snow,
            sx * 1.92, py, 2.54,
            rx=0.34, ry=0.075, height=0.072,
            segs=6, rings=2, drift_x=-0.02, drift_y=-0.008,
        )
        # Forged-iron mounting strap wrapping post & wing board + corner studs
        add_box(
            bm, uv_layer, col_layer, iron,
            px, py, 2.28,
            sx=0.14, sy=0.26, sz=0.56,
            uv_scale=0.90, ao_lo=0.76, ao_hi=0.94,
        )
        for stz in (2.11, 2.45):
            for sty in (py - 0.07, py + 0.07):
                add_box(
                    bm, uv_layer, col_layer, iron,
                    sx * 2.12, sty, stz,
                    sx=0.055, sy=0.045, sz=0.055,
                    uv_scale=1.0, ao_lo=0.80, ao_hi=0.96,
                )
        # Forged-iron diagonal knee brace supporting the outer wing from the timber post
        brace_p0 = Vector((px + sx * 0.08, py, 1.68))
        brace_p1 = Vector((px + sx * 0.62, py, 2.04))
        add_cylinder_axis(
            bm, uv_layer, col_layer, iron,
            brace_p0, brace_p1, r0=0.036, r1=0.034, segs=6,
            uv_scale=0.95, ao_lo=0.76, ao_hi=0.94,
        )
        # Forged-iron collar tie clamping wing board into the obelisk flank
        add_box(
            bm, uv_layer, col_layer, iron,
            sx * 0.88, py, 2.28,
            sx=0.26, sy=0.16, sz=0.14,
            uv_scale=0.90, ao_lo=0.76, ao_hi=0.94,
        )

    # Bold horizontal timber "Col du Pingouin" pass-name collar signboard across front (+Y) waist
    add_box(
        bm, uv_layer, col_layer, wood,
        0.0, 0.98, 1.76,
        sx=2.64, sy=0.12, sz=0.42,
        uv_scale=0.48, ao_lo=0.80, ao_hi=0.98, grain_axis="wood_x",
    )
    # Chamfered end-grain timber trim cleats capping left & right board ends
    for sx in (-1.0, 1.0):
        add_tapered_box(
            bm, uv_layer, col_layer, wood,
            sx * 1.33, 0.98, 1.54, 1.98,
            w0=0.10, d0=0.165, w1=0.09, d1=0.16,
            uv_scale=0.55, ao_lo=0.76, ao_hi=0.96,
        )
    # Protective overhanging timber drip cap along top of collar signboard
    add_box(
        bm, uv_layer, col_layer, wood,
        0.0, 0.99, 2.00,
        sx=2.82, sy=0.19, sz=0.08,
        uv_scale=0.50, ao_lo=0.84, ao_hi=0.99, grain_axis="wood_x",
    )
    # Sculpted alpine snow cushions resting naturally along the signboard drip cap!
    for scx, srx, sh in ((-0.82, 0.44, 0.088), (0.05, 0.56, 0.098), (0.88, 0.40, 0.082)):
        add_snow_pillow(
            bm, uv_layer, col_layer, snow,
            scx, 0.99, 2.03,
            rx=srx, ry=0.095, height=sh,
            segs=6, rings=2, drift_x=-0.03, drift_y=0.008,
        )
    # Forged-iron mounting brackets + outer end-binding straps + 4 iron corner studs
    for bx in (-0.72, 0.72):
        add_box(
            bm, uv_layer, col_layer, iron,
            bx, 0.87, 1.76,
            sx=0.10, sy=0.38, sz=0.46,
            uv_scale=0.90, ao_lo=0.76, ao_hi=0.94,
        )
    for bx in (-1.22, 1.22):
        add_box(
            bm, uv_layer, col_layer, iron,
            bx, 0.98, 1.76,
            sx=0.08, sy=0.16, sz=0.45,
            uv_scale=0.90, ao_lo=0.76, ao_hi=0.94,
        )
        for bz in (1.63, 1.89):
            add_box(
                bm, uv_layer, col_layer, bronze,
                bx, 1.07, bz,
                sx=0.05, sy=0.04, sz=0.05,
                uv_scale=1.0, ao_lo=0.84, ao_hi=0.98,
            )
    # Centered bronze pass-title relief bar across front of collar signboard
    add_beveled_bar_local(
        bm, uv_layer, col_layer, bronze,
        0.0, 1.76, 1.18, 0.14, 1.12, 0.10,
        y0=1.02, y1=1.065, xform=Matrix.Identity(4), uv_scale=0.65, ao_lo=0.86, ao_hi=0.99,
    )

    # -----------------------------------------------------------------------
    # 8. FORGED-IRON ALPINE SUMMIT FINIAL / WEATHERVANE (Z = 6.16 .. 6.82 m)
    # -----------------------------------------------------------------------
    add_chamfer_prism(
        bm, uv_layer, col_layer, iron,
        0.0, 0.0, 6.15, 6.26,
        w0=0.28, d0=0.24, c0=0.05,
        w1=0.20, d1=0.18, c1=0.04,
        uv_scale=0.90, ao_lo=0.80, ao_hi=0.96,
    )
    add_cylinder_axis(
        bm, uv_layer, col_layer, iron,
        Vector((0.0, 0.0, 6.24)),
        Vector((0.0, 0.0, 6.82)),
        r0=0.055, r1=0.032, segs=8, uv_scale=0.90, ao_lo=0.80, ao_hi=0.97,
    )
    add_uv_sphere(
        bm, uv_layer, col_layer, iron,
        Vector((0.0, 0.0, 6.38)), radius=0.11, segs=8, rings=4,
        uv_scale=0.90, ao_lo=0.82, ao_hi=0.98,
    )
    add_box(
        bm, uv_layer, col_layer, iron,
        0.0, 0.0, 6.60,
        sx=1.08, sy=0.055, sz=0.065,
        uv_scale=0.90, ao_lo=0.82, ao_hi=0.98,
    )
    add_extruded_poly_local(
        bm, uv_layer, col_layer, iron,
        [(0.44, 6.46), (0.76, 6.60), (0.44, 6.74)],
        y0=-0.032, y1=0.032, xform=Matrix.Identity(4),
        uv_scale=0.95, ao_lo=0.84, ao_hi=0.98,
    )
    add_extruded_poly_local(
        bm, uv_layer, col_layer, iron,
        [(-0.74, 6.44), (-0.42, 6.53), (-0.42, 6.67), (-0.74, 6.76), (-0.62, 6.60)],
        y0=-0.030, y1=0.030, xform=Matrix.Identity(4),
        uv_scale=0.95, ao_lo=0.84, ao_hi=0.98,
    )
    add_box(
        bm, uv_layer, col_layer, iron,
        0.0, 0.0, 6.48,
        sx=0.055, sy=0.72, sz=0.055,
        uv_scale=0.90, ao_lo=0.80, ao_hi=0.97,
    )

    # -----------------------------------------------------------------------
    # Finalize mesh: smooth shading by default + selective sharp creases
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
# glTF Export & Strict Contract Verification (with deduplicated `images[]`)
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

    # Normalize & strictly deduplicate `images[]` URIs and `textures[]` references!
    old_images = doc.get("images", [])
    dedup_images: list[dict] = []
    uri_to_new_img: dict[str, int] = {}
    old_to_new_img: dict[int, int] = {}

    for old_idx, img in enumerate(old_images):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old_uri).lower()
        chosen = TEX_FILES["stone"]
        for fname in TEX_FILES.values():
            stem = os.path.splitext(fname)[0].lower()
            if stem in raw:
                chosen = fname
                break
        uri = f"../textures/{chosen}"
        if uri not in uri_to_new_img:
            uri_to_new_img[uri] = len(dedup_images)
            dedup_images.append({"name": chosen, "uri": uri})
        old_to_new_img[old_idx] = uri_to_new_img[uri]

    doc["images"] = dedup_images

    # Deduplicate `textures[]` pointing at the same (sampler, source) pair
    old_textures = doc.get("textures", [])
    dedup_textures: list[dict] = []
    tex_key_to_new: dict[tuple[int | None, int], int] = {}
    old_to_new_tex: dict[int, int] = {}
    for old_tidx, tentry in enumerate(old_textures):
        new_src = old_to_new_img[tentry["source"]]
        sampler = tentry.get("sampler")
        tkey = (sampler, new_src)
        if tkey not in tex_key_to_new:
            tex_key_to_new[tkey] = len(dedup_textures)
            nt_entry = {"source": new_src}
            if sampler is not None:
                nt_entry["sampler"] = sampler
            dedup_textures.append(nt_entry)
        old_to_new_tex[old_tidx] = tex_key_to_new[tkey]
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
            old_ti = pbr["baseColorTexture"]["index"]
            pbr["baseColorTexture"]["index"] = old_to_new_tex[old_ti]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in def_by_name:
            _, thex = def_by_name[mname]
            pbr["baseColorFactor"] = list(hex_lin_rgba(thex)) if thex is not None else [1.0, 1.0, 1.0, 1.0]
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

    # Check texture URIs are unique, read-only canonical shared textures
    uris = [img.get("uri", "") for img in doc.get("images", [])]
    assert len(uris) == len(set(uris)), f"Duplicate image URIs found: {uris}"
    allowed_uris = {f"../textures/{fn}" for fn in TEX_FILES.values()}
    for uri in uris:
        assert uri in allowed_uris, f"Unexpected image URI: {uri}"
        assert os.path.isfile(os.path.join(os.path.dirname(path), uri)), f"Missing texture: {uri}"

    for mat in doc.get("materials", []):
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        pbr = mat.get("pbrMetallicRoughness", {})
        assert abs(pbr.get("roughnessFactor", 0.0) - 0.96) < 1e-4
        assert abs(pbr.get("metallicFactor", 1.0)) < 1e-4

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    all_tris = []
    normal_mismatches = 0

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs and "COLOR_0" in attrs, f"Missing attrs: {list(attrs)}"
            assert "COLOR_1" not in attrs, "COLOR_1 must not be exported!"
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
                max_r = max(max_r, math.hypot(p[0], p[2]))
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
    inverted_shells = 0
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
        edge_counts: dict = defaultdict(int)
        for ci in comp:
            k0, k1, k2 = tri_keys[ci]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                edge_counts[(a, b) if a < b else (b, a)] += 1
        if all(c == 2 for c in edge_counts.values()):
            closed_shells += 1
            vol6 = 0.0
            for ci in comp:
                p0, p1, p2 = all_tris[ci]
                vol6 += (
                    p0[0] * (p1[1] * p2[2] - p1[2] * p2[1])
                    + p0[1] * (p1[2] * p2[0] - p1[0] * p2[2])
                    + p0[2] * (p1[0] * p2[1] - p1[1] * p2[0])
                )
            if vol6 < 0.0:
                inverted_shells += 1

    assert inverted_shells == 0, f"INVERTED CLOSED SHELLS: {inverted_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 below floor: {min_c0}"
    assert min_c0 < 0.90, f"COLOR_0 looks fake-white: min={min_c0}"
    return {
        "tris": total_tris,
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "height_above_ground": mx[1],
        "footprint_radius": max_r,
        "closed_shells": closed_shells,
        "inverted_shells": inverted_shells,
        "normal_mismatches": normal_mismatches,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "image_uris": uris,
    }


# ---------------------------------------------------------------------------
# Final 4-Panel Cycles Preview (24 samples, 640x400 -> 1280x800)
# Panels: 1) Front-Left 3/4, 2) Medallion & Plaque Close-Up,
#         3) Rear 3/4,       4) 35-Degree Snowy Slope Grounding Check
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba_lin: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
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
    world = scene.world or bpy.data.worlds.new("AlpinePassPreviewWorld")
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
    ramp.color_ramp.elements[1].position = 0.50
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x3B6D8C)

    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.92
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Warm crisp alpine morning key sun from (+X, +Y, +Z) onto +Y front plaque & medallion
    sun_d = bpy.data.lights.new("AlpineSun", type="SUN")
    sun_d.energy = 3.2
    sun_d.color = (1.0, 0.96, 0.89)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("AlpineSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = Vector((-0.55, -0.58, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()

    # Cool alpine sky bounce fill from rear-left so Panel 3 (rear 3/4) stays crisp & legible
    fill_d = bpy.data.lights.new("AlpineFill", type="SUN")
    fill_d.energy = 0.95
    fill_d.color = (0.72, 0.84, 1.0)
    fill_o = bpy.data.objects.new("AlpineFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = Vector((0.62, 0.48, -0.55)).normalized().to_track_quat("-Z", "Y").to_euler()


def _render_panel(scene, cam_o, loc, target, lens, res_x, res_y, out_path):
    cam_o.location = Vector(loc)
    fwd = (Vector(target) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam_o.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam_o.data.lens = lens
    cam_o.data.clip_start = 0.1
    cam_o.data.clip_end = 500.0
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
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    for im, (ox, oy) in zip(imgs, placements):
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        canvas[oy : oy + h, ox : ox + w, :] = px
        bpy.data.images.remove(im)
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08

    out_img = bpy.data.images.new("_monument_final_sheet", cw, ch, alpha=False)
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

    # Flat snowy alpine saddle floor at Z = 0.0 (Panels 1-3)
    bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_saddle_snow"
    ground.data.materials.append(_make_flat_mat("_SnowSaddleMat", hex_lin_rgba(0xDCE4EC), alpha=1.0))

    # Steep 35-degree snowy alpine slope passing through (0, 0, 0) for Panel 4 grounding check!
    # Tilted -35 deg around X so +Y drops steeply downhill (z = -y * tan(35 deg)) and -Y rises uphill
    bpy.ops.mesh.primitive_plane_add(size=42.0, location=(0.0, 0.0, 0.0))
    slope35 = bpy.context.active_object
    slope35.name = "_preview_slope_35deg"
    slope35.rotation_euler = (math.radians(-35.0), 0.0, 0.0)
    slope35.data.materials.append(_make_flat_mat("_SnowSlope35Mat", hex_lin_rgba(0xD4E0EA), alpha=1.0))
    slope35.hide_render = True

    cam_d = bpy.data.cameras.new("PreviewCam")
    cam_o = bpy.data.objects.new("PreviewCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]

    # Panel 1 (Top-Left): Front-left 3/4 hero view
    ground.hide_render = False
    slope35.hide_render = True
    _render_panel(scene, cam_o, (-8.8, 11.4, 4.4), (0.0, 0.0, 3.35), 35.0, pw, ph, tmp[0])

    # Panel 2 (Top-Right): Tight close-up of carved penguin medallion, pedimented bronze plaque & collar signboard
    _render_panel(scene, cam_o, (-2.1, 6.35, 3.85), (0.0, 0.45, 3.45), 38.0, pw, ph, tmp[1])

    # Panel 3 (Bottom-Left): Rear 3/4 view (rear carved altitude tablet, compass boss & wrought-iron chains)
    _render_panel(scene, cam_o, (9.0, -11.2, 4.5), (0.0, 0.0, 3.35), 35.0, pw, ph, tmp[2])

    # Panel 4 (Bottom-Right): 35-degree snowy slope grounding check (downhill side clearly visible!)
    ground.hide_render = True
    slope35.hide_render = False
    _render_panel(scene, cam_o, (11.6, 8.8, 2.7), (0.0, 0.1, 2.45), 33.0, pw, ph, tmp[3])

    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    _stitch_2x2(tmp, out_path)
    for p in tmp:
        if os.path.isfile(p):
            os.remove(p)

    for helper in (ground, slope35, cam_o):
        bpy.data.objects.remove(helper, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats, idx_by_name = make_materials()
    obj = build_pass_monument(mats, idx_by_name)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj) if "--no-render" not in sys.argv else "(skipped)"

    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} Pass 2 Final Summary ===")
    print(f"glTF:             {gltf_path}")
    print(f"Preview:          {preview_path}")
    print(f"Triangles:        {stats['tris']}")
    print(f"AABB min (glTF):  X={mn[0]:.3f} Y={mn[1]:.3f} Z={mn[2]:.3f}")
    print(f"AABB max (glTF):  X={mx[0]:.3f} Y={mx[1]:.3f} Z={mx[2]:.3f}")
    print(f"Size (W x H x D): {sz[0]:.3f} x {sz[1]:.3f} x {sz[2]:.3f} m (above Z=0: {stats['height_above_ground']:.3f} m)")
    print(f"Footprint radius: {stats['footprint_radius']:.3f} m")
    print(f"Closed shells:    {stats['closed_shells']} (inverted={stats['inverted_shells']}, nrm_err={stats['normal_mismatches']})")
    print(f"COLOR_0 linear:   min={stats['min_color0_lin']:.4f} max={stats['max_color0_lin']:.4f}")
    print(f"Image URIs ({len(stats['image_uris'])}):   {stats['image_uris']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
