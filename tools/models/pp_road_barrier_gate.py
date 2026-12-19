# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (High-Detail Polish) for `pp_road_barrier_gate` (Alpine Pass-Closure Swing Gate).

Grounded European alpine red-and-cream striped road-closure swing gate placed
~18-25 m down closed fake connecting roads ("Old Quarry Rd — Closed",
"Glacier Pass — Winter Closed"). Communicates a real closed mountain pass while
letting riders see the spur road continuing into the distance.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Spans across Blender X = ~-3.88..+3.80 m (~7.68 m total width), clearing
  ~6.08 m of carriageway between the battered stone piers.
- Front elevation (road-closed diamond sign face, boom cat's-eye reflectors,
  hanging padlock) faces approaching traffic along Blender +Y (-> glTF -Z).
- Boom height ~1.18 m center (top ~1.28 m), pivot pier rising to ~1.65 m,
  latch pier rising to ~1.50 m, warning diamond sign rising to ~2.15 m above Z = 0.0.
- Buried footings: left pivot pier and right latch pier granite bases extend
  solidly down to Z = -1.200 m with closed downward caps (`origin_at_base: false`,
  `lift_m: 0.0`) so edges never float on steep 35 deg alpine junctions.
- Pass 2 high-detail craft:
    - Forged-iron washer-bolt heads along the twin-post pivot fork cheeks,
      axle end-boss retaining cotter pins, and stepped cast-iron ribs + top
      lifting eye on the -X counterweight block.
    - Sculpted forged-iron locking drop-pin across the right Y-cradle mouth,
      chunky alpine padlock with brass/cream lockplate on the latch post, and
      thick link-chain collar (>= 3.8 cm thick for 800p readability).
    - Refined warning diamond sign with corner forged rivet bosses, beveled
      inner shadow groove around the tapered red prohibition bar, rear -Y clamp
      bolts, boom cat's-eye reflector studs, iron post anchor straps on both
      stone pier caps, and subtle matte snow-cap wedges on the pier shoulders.
- Shared read-only textures from `godot/assets/penguin-pass/textures/`:
    - `mat_alpine_stone.png`   (battered stone pier bases & dressed caps)
    - `mat_alpine_wood.png`    (timber hinge fork posts, latch post, boom tail)
    - `mat_forged_iron.png`    (pivot hardware, counterweight, latch/chain, truss, sign bezel)
    - `bridge_covered_red.png` (matte alpine-red barrier stripes & sign warning border/bar)
    - `mat_alpine_plaster.png` (warm cream barrier stripes, sign field, reflectors, snow wedges)
- Per-shell outward winding enforced directly (never global
  `bmesh.ops.recalc_face_normals`); verifies 0 inverted closed shells, 0 open
  shells, 0 normal mismatches, deduplicated `images[]` URIs, smooth shading with
  selective 42 deg `EDGE_SPLIT`, linear `COLOR_0 >= 0.27`, zero `COLOR_1`,
  `OPAQUE`, `doubleSided: false`, `roughnessFactor: 0.96`, `metallicFactor: 0.0`,
  `specularFactor: 0.0`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_road_barrier_gate.py"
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

ASSET_ID = "pp_road_barrier_gate"
FOOT_Z0 = -1.200

# Shared read-only canonical textures (never create or overwrite!)
TEX_FILES = {
    "stone": "mat_alpine_stone.png",
    "wood": "mat_alpine_wood.png",
    "iron": "mat_forged_iron.png",
    "red": "bridge_covered_red.png",
    "cream": "mat_alpine_plaster.png",
}

MATERIAL_DEFS = [
    ("GateStone", "stone"),
    ("GateWood", "wood"),
    ("GateIron", "iron"),
    ("GateRed", "red"),
    ("GateCream", "cream"),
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
) -> tuple[float, float, float, float]:
    """Smooth sRGB vertex colour kept >= 0.64 so exported linear COLOR_0 stays >= 0.36 >= 0.27."""
    v = max(0.64, min(0.995, v))
    return (
        clamp01(v - cool * 0.036 + warm * 0.024),
        clamp01(v - cool * 0.014 + warm * 0.010),
        clamp01(v + cool * 0.038 - warm * 0.020),
        1.0,
    )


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
        bsdf.inputs["Roughness"].default_value = 0.96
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


def _wood_u_lane(t01: float, lane: int) -> float:
    """Keep U strictly inside one of the 4 vertical plank lanes of mat_alpine_wood.png."""
    lane = lane % 4
    u0 = lane * 0.25 + 0.036
    u1 = (lane + 1) * 0.25 - 0.036
    return u0 + clamp01(t01) * (u1 - u0)


def _red_u_panel(t01: float, panel: int = 0) -> float:
    """Keep U strictly inside one smooth panel between batten ribs of bridge_covered_red.png."""
    panel = panel % 8
    u0 = panel * 0.125 + 0.028
    u1 = (panel + 1) * 0.125 - 0.028
    return u0 + clamp01(t01) * (u1 - u0)


def _tag_shell(
    faces: list[bmesh.types.BMFace],
    uv_layer,
    col_layer,
    mat_idx: int,
    uv_mode: str = "world",
    uv_scale: float = 0.50,
    ao_lo: float = 0.74,
    ao_hi: float = 0.98,
    z_lo: float = -1.20,
    z_hi: float = 2.15,
    lane: int = 0,
    warm_bias: float = 0.0,
    cool_bias: float = 0.0,
) -> None:
    _ensure_shell_outward(faces)
    span = max(0.05, z_hi - z_lo)

    all_pts = [v.co for f in faces for v in f.verts]
    xs = [p.x for p in all_pts]
    ys = [p.y for p in all_pts]
    zs = [p.z for p in all_pts]
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    zmin, zmax = min(zs), max(zs)
    dx = max(1e-5, xmax - xmin)
    dy = max(1e-5, ymax - ymin)
    dz = max(1e-5, zmax - zmin)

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
                    u = _wood_u_lane((p.x - xmin) / dx, lane)
                    v = (p.y - ymin) * uv_scale
                elif ax >= ay:
                    u = _wood_u_lane((p.y - ymin) / dy, lane)
                    v = p.z * uv_scale
                else:
                    u = _wood_u_lane((p.x - xmin) / dx, lane)
                    v = p.z * uv_scale
            elif uv_mode == "wood_x":
                if az >= ax and az >= ay:
                    u = _wood_u_lane((p.y - ymin) / dy, lane)
                    v = p.x * uv_scale
                elif ay >= ax:
                    u = _wood_u_lane((p.z - zmin) / dz, lane)
                    v = p.x * uv_scale
                else:
                    u = _wood_u_lane((p.y - ymin) / dy, lane)
                    v = p.z * uv_scale
            elif uv_mode == "red_panel":
                if ay >= ax and ay >= az:
                    u = _red_u_panel((p.x - xmin) / dx, lane)
                    v = p.z * uv_scale
                elif az >= ax:
                    u = _red_u_panel((p.y - ymin) / dy, lane)
                    v = p.x * uv_scale
                else:
                    u = _red_u_panel((p.y - ymin) / dy, lane)
                    v = p.z * uv_scale
            else:
                if az >= ax and az >= ay:
                    u, v = p.x * uv_scale + 0.5, p.y * uv_scale + 0.5
                elif ax >= ay:
                    u, v = p.y * uv_scale + 0.5, p.z * uv_scale + 0.5
                else:
                    u, v = p.x * uv_scale + 0.5, p.z * uv_scale + 0.5
            loop[uv_layer].uv = (u, v)

            t_z = clamp01((p.z - z_lo) / span)
            base_ao = ao_lo + (ao_hi - ao_lo) * (0.25 + 0.75 * t_z)
            up_lift = 0.045 * max(0.0, n.z)
            down_drop = 0.085 * max(0.0, -n.z)
            front_lift = 0.025 * max(0.0, n.y)
            rear_cool = (
                0.55 * max(0.0, -n.y)
                + 0.60 * max(0.0, -n.z)
                + 0.35 * (1.0 - t_z)
                + cool_bias
            )
            sun_warm = clamp01(0.55 * max(0.0, n.z) + 0.30 * max(0.0, n.y) + warm_bias)
            shade = base_ao + up_lift + front_lift - down_drop
            if p.z < 0.0:
                buried_t = clamp01(-p.z / abs(FOOT_Z0))
                shade = max(0.65, shade - 0.10 * buried_t)
                rear_cool += 0.45 * buried_t
            loop[col_layer] = ao_col(shade, cool=clamp01(rear_cool), warm=sun_warm)


def _chamfer_oct_ring(
    cx: float, cy: float, w: float, d: float, c: float
) -> list[tuple[float, float]]:
    """CCW 8-vertex chamfered rectangle in XY centered at (cx, cy)."""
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
    uv_mode: str = "world",
    uv_scale: float = 0.52,
    ao_lo: float = 0.72,
    ao_hi: float = 0.96,
    lane: int = 0,
    warm_bias: float = 0.0,
) -> None:
    """Tapered closed chamfered-octagon prism along Z (strictly outward-wound)."""
    pts0 = _chamfer_oct_ring(cx, cy, w0, d0, c0)
    pts1 = _chamfer_oct_ring(cx, cy, w1, d1, c1)
    r0 = [bm.verts.new((x, y, z0)) for x, y in pts0]
    r1 = [bm.verts.new((x, y, z1)) for x, y in pts1]
    n = len(r0)
    faces = [
        bm.faces.new(tuple(reversed(r0))),  # bottom (-Z)
        bm.faces.new(tuple(r1)),            # top (+Z)
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((r0[i], r0[j], r1[j], r1[i])))
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_mode=uv_mode, uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=z0, z_hi=z1, lane=lane, warm_bias=warm_bias,
    )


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
    uv_mode: str = "world",
    uv_scale: float = 0.65,
    ao_lo: float = 0.76,
    ao_hi: float = 0.96,
    lane: int = 0,
    warm_bias: float = 0.0,
    cool_bias: float = 0.0,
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
        faces, uv_layer, col_layer, mat_idx,
        uv_mode=uv_mode, uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=cz - sz * 0.5, z_hi=cz + sz * 0.5, lane=lane,
        warm_bias=warm_bias, cool_bias=cool_bias,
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
    uv_mode: str = "world",
    uv_scale: float = 0.65,
    ao_lo: float = 0.76,
    ao_hi: float = 0.97,
    lane: int = 0,
    warm_bias: float = 0.0,
    cool_bias: float = 0.0,
    top_dx: float = 0.0,
    top_dy: float = 0.0,
) -> None:
    hx0, hy0 = w0 * 0.5, d0 * 0.5
    hx1, hy1 = w1 * 0.5, d1 * 0.5
    v0 = bm.verts.new((cx - hx0, cy - hy0, z0))
    v1 = bm.verts.new((cx + hx0, cy - hy0, z0))
    v2 = bm.verts.new((cx + hx0, cy + hy0, z0))
    v3 = bm.verts.new((cx - hx0, cy + hy0, z0))
    v4 = bm.verts.new((cx + top_dx - hx1, cy + top_dy - hy1, z1))
    v5 = bm.verts.new((cx + top_dx + hx1, cy + top_dy - hy1, z1))
    v6 = bm.verts.new((cx + top_dx + hx1, cy + top_dy + hy1, z1))
    v7 = bm.verts.new((cx + top_dx - hx1, cy + top_dy + hy1, z1))
    faces = [
        bm.faces.new((v0, v3, v2, v1)),
        bm.faces.new((v4, v5, v6, v7)),
        bm.faces.new((v0, v1, v5, v4)),
        bm.faces.new((v1, v2, v6, v5)),
        bm.faces.new((v2, v3, v7, v6)),
        bm.faces.new((v3, v0, v4, v7)),
    ]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_mode=uv_mode, uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=z0, z_hi=z1, lane=lane, warm_bias=warm_bias, cool_bias=cool_bias,
    )


def add_frustum_y(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cz: float,
    y0: float,
    y1: float,
    w0: float,
    h0: float,
    w1: float,
    h1: float,
    uv_mode: str = "world",
    uv_scale: float = 0.75,
    ao_lo: float = 0.80,
    ao_hi: float = 0.99,
    lane: int = 0,
    warm_bias: float = 0.0,
) -> None:
    """Closed 6-face tapered rectangular frustum along Y (12 tris), strictly outward-wound."""
    hx0, hz0 = w0 * 0.5, h0 * 0.5
    hx1, hz1 = w1 * 0.5, h1 * 0.5
    r0 = [
        bm.verts.new((cx - hx0, y0, cz - hz0)),
        bm.verts.new((cx + hx0, y0, cz - hz0)),
        bm.verts.new((cx + hx0, y0, cz + hz0)),
        bm.verts.new((cx - hx0, y0, cz + hz0)),
    ]
    r1 = [
        bm.verts.new((cx - hx1, y1, cz - hz1)),
        bm.verts.new((cx + hx1, y1, cz - hz1)),
        bm.verts.new((cx + hx1, y1, cz + hz1)),
        bm.verts.new((cx - hx1, y1, cz + hz1)),
    ]
    faces = [
        bm.faces.new(tuple(r0)),
        bm.faces.new(tuple(reversed(r1))),
    ]
    for i in range(4):
        j = (i + 1) % 4
        faces.append(bm.faces.new((r0[i], r1[i], r1[j], r0[j])))
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_mode=uv_mode, uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=cz - max(hz0, hz1), z_hi=cz + max(hz0, hz1), lane=lane, warm_bias=warm_bias,
    )


def add_pyramid_stud_y(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cz: float,
    y_base: float,
    y_tip: float,
    half_w: float,
    half_h: float,
    uv_mode: str = "world",
    uv_scale: float = 0.90,
    ao_lo: float = 0.84,
    ao_hi: float = 0.995,
    lane: int = 0,
    warm_bias: float = 0.0,
) -> None:
    """Closed 5-vertex beveled square pyramid stud protruding along +/-Y (6 tris)."""
    b0 = bm.verts.new((cx - half_w, y_base, cz - half_h))
    b1 = bm.verts.new((cx + half_w, y_base, cz - half_h))
    b2 = bm.verts.new((cx + half_w, y_base, cz + half_h))
    b3 = bm.verts.new((cx - half_w, y_base, cz + half_h))
    tip = bm.verts.new((cx, y_tip, cz))
    faces = [
        bm.faces.new((b0, b1, b2, b3)),
        bm.faces.new((b0, tip, b1)),
        bm.faces.new((b1, tip, b2)),
        bm.faces.new((b2, tip, b3)),
        bm.faces.new((b3, tip, b0)),
    ]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_mode=uv_mode, uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=cz - half_h, z_hi=cz + half_h, lane=lane, warm_bias=warm_bias,
    )


def add_strut_between(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    p0: Vector,
    p1: Vector,
    thickness_y: float,
    width_perp: float,
    uv_scale: float = 0.85,
    ao_lo: float = 0.76,
    ao_hi: float = 0.95,
) -> None:
    """Closed rectangular forged-iron strut bar connecting p0 to p1 in the XZ plane."""
    d = p1 - p0
    length = d.length
    if length < 1e-5:
        return
    u = d / length
    perp = Vector((-u.z, 0.0, u.x)).normalized()
    ey = Vector((0.0, 1.0, 0.0))
    hy = thickness_y * 0.5
    hw = width_perp * 0.5

    def _ring(pt: Vector):
        return [
            bm.verts.new(pt - perp * hw - ey * hy),
            bm.verts.new(pt + perp * hw - ey * hy),
            bm.verts.new(pt + perp * hw + ey * hy),
            bm.verts.new(pt - perp * hw + ey * hy),
        ]

    r0 = _ring(p0)
    r1 = _ring(p1)
    faces = [
        bm.faces.new(tuple(reversed(r0))),
        bm.faces.new(tuple(r1)),
    ]
    for i in range(4):
        j = (i + 1) % 4
        faces.append(bm.faces.new((r0[i], r0[j], r1[j], r1[i])))
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_mode="world", uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(p0.z, p1.z), z_hi=max(p0.z, p1.z),
    )


def add_cylinder_axis(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    p0: Vector,
    p1: Vector,
    r0: float,
    r1: float,
    segs: int = 8,
    uv_scale: float = 0.85,
    ao_lo: float = 0.78,
    ao_hi: float = 0.96,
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
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_mode="world", uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(p0.z, p1.z), z_hi=max(p0.z, p1.z),
    )


def add_boom_segment(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    x0: float,
    x1: float,
    y_center: float,
    z_center: float,
    half_y: float,
    half_z: float,
    chamfer: float,
    shear_left: float,
    shear_right: float,
    uv_mode: str,
    uv_scale: float = 0.55,
    ao_lo: float = 0.84,
    ao_hi: float = 0.99,
    lane: int = 0,
    warm_bias: float = 0.0,
) -> None:
    """Closed 6-sided chamfered horizontal boom segment along X with optional diagonal
    chevron cut planes (`x_cut(z) = x_mid + (z - z_center) * shear`)."""
    c = min(chamfer, half_y * 0.45, half_z * 0.35)
    profile_yz = [
        (0.0, -half_z),              # bottom keel
        (half_y, -half_z + c),       # front bottom edge
        (half_y, half_z - c),        # front top edge
        (0.0, half_z),               # top ridge
        (-half_y, half_z - c),       # back top edge
        (-half_y, -half_z + c),      # back bottom edge
    ]

    r0 = [
        bm.verts.new((x0 + dz * shear_left, y_center + dy, z_center + dz))
        for (dy, dz) in profile_yz
    ]
    r1 = [
        bm.verts.new((x1 + dz * shear_right, y_center + dy, z_center + dz))
        for (dy, dz) in profile_yz
    ]
    n = len(r0)
    faces = [
        bm.faces.new(tuple(reversed(r0))),  # -X end cap
        bm.faces.new(tuple(r1)),            # +X end cap
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((r0[i], r0[j], r1[j], r1[i])))

    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_mode=uv_mode, uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=z_center - half_z, z_hi=z_center + half_z, lane=lane, warm_bias=warm_bias,
    )


def add_diamond_plate_y(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cz: float,
    y0: float,
    y1: float,
    half_diag: float,
    tip_cut: float,
    uv_mode: str,
    uv_scale: float = 0.70,
    ao_lo: float = 0.86,
    ao_hi: float = 0.99,
    lane: int = 0,
    warm_bias: float = 0.0,
) -> None:
    """Closed chamfered-diamond sign plate in the XZ plane extruded from y0 to y1 (y1 > y0)."""
    r = half_diag
    c = min(tip_cut, r * 0.25)
    pts_xz = [
        (cx - c, cz - r + c),        # bottom-left
        (cx + c, cz - r + c),        # bottom-right
        (cx + r - c, cz - c),        # right-lower
        (cx + r - c, cz + c),        # right-upper
        (cx + c, cz + r - c),        # top-right
        (cx - c, cz + r - c),        # top-left
        (cx - r + c, cz + c),        # left-upper
        (cx - r + c, cz - c),        # left-lower
    ]
    n = len(pts_xz)
    back = [bm.verts.new((px, y0, pz)) for (px, pz) in pts_xz]
    front = [bm.verts.new((px, y1, pz)) for (px, pz) in pts_xz]
    faces = [
        bm.faces.new(tuple(back)),
        bm.faces.new(tuple(reversed(front))),
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((back[i], front[i], front[j], back[j])))
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_mode=uv_mode, uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=cz - r, z_hi=cz + r, lane=lane, warm_bias=warm_bias,
    )


# ---------------------------------------------------------------------------
# Main Gate Builder — `pp_road_barrier_gate` (Pass 2 High-Detail Polish)
# ---------------------------------------------------------------------------


def build_road_barrier_gate(
    mats: list[bpy.types.Material], m: dict[str, int]
) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("COLOR_0")

    stone = m["GateStone"]
    wood = m["GateWood"]
    iron = m["GateIron"]
    red = m["GateRed"]
    cream = m["GateCream"]

    left_x = -3.40
    right_x = 3.40
    boom_z = 1.18
    boom_hy = 0.065   # 0.13 m thick
    boom_hz = 0.100   # 0.20 m tall (bold, readable at 800p)

    # -----------------------------------------------------------------------
    # 1. LEFT PIVOT PIER (X = -3.40 m):
    #    Battered granite base (Z = -1.20..+0.82 m) + iron post anchor straps +
    #    matte snow-cap wedge + twin-post timber hinge fork + forged-iron cheek
    #    washer-bolts + pivot axle with vertical end-boss retaining cotter pins
    # -----------------------------------------------------------------------
    add_chamfer_prism(
        bm, uv_layer, col_layer, stone,
        cx=left_x, cy=0.0, z0=FOOT_Z0, z1=0.74,
        w0=0.80, d0=0.88, c0=0.11,
        w1=0.60, d1=0.68, c1=0.08,
        uv_mode="world", uv_scale=0.52, ao_lo=0.72, ao_hi=0.92,
    )
    add_chamfer_prism(
        bm, uv_layer, col_layer, stone,
        cx=left_x, cy=0.0, z0=0.72, z1=0.82,
        w0=0.68, d0=0.76, c0=0.09,
        w1=0.64, d1=0.72, c1=0.09,
        uv_mode="world", uv_scale=0.46, ao_lo=0.84, ao_hi=0.98,
    )

    # Iron post anchor straps bolting twin fork posts onto dressed granite cap
    for sy in (-1.0, 1.0):
        add_box(
            bm, uv_layer, col_layer, iron,
            cx=left_x, cy=sy * 0.258, cz=0.845,
            sx=0.115, sy=0.068, sz=0.155,
            uv_mode="world", uv_scale=0.95, ao_lo=0.78, ao_hi=0.95,
        )

    # Subtle matte alpine snow-cap wedge seated flush inside outer (-X) shoulder of left pier cap
    add_tapered_box(
        bm, uv_layer, col_layer, cream,
        cx=left_x - 0.185, cy=0.0, z0=0.812, z1=0.884,
        w0=0.18, d0=0.44, w1=0.09, d1=0.30,
        uv_mode="world", uv_scale=0.48, ao_lo=0.95, ao_hi=0.995,
        cool_bias=0.42, top_dx=0.02, top_dy=0.0,
    )

    # Twin timber hinge fork posts flanking boom at Y = -0.165 and +0.165 (Z = 0.80..1.60 m)
    for idx, sy in enumerate((-1.0, 1.0)):
        py = sy * 0.165
        add_chamfer_prism(
            bm, uv_layer, col_layer, wood,
            cx=left_x, cy=py, z0=0.80, z1=1.60,
            w0=0.19, d0=0.15, c0=0.025,
            w1=0.17, d1=0.14, c1=0.022,
            uv_mode="wood_z", uv_scale=0.55, ao_lo=0.78, ao_hi=0.96, lane=idx * 2,
        )
        add_tapered_box(
            bm, uv_layer, col_layer, iron,
            cx=left_x, cy=py, z0=1.58, z1=1.65,
            w0=0.21, d0=0.17, w1=0.11, d1=0.09,
            uv_mode="world", uv_scale=0.90, ao_lo=0.80, ao_hi=0.96,
        )

    # Forged-iron fork saddle collar tying twin posts just below boom (Z = 0.82..0.94 m)
    add_box(
        bm, uv_layer, col_layer, iron,
        cx=left_x, cy=0.0, cz=0.88,
        sx=0.24, sy=0.50, sz=0.12,
        uv_mode="world", uv_scale=0.90, ao_lo=0.76, ao_hi=0.94,
    )
    # Forged-iron pivot side bearing cheeks + beveled forged bolt heads on both cheeks (+Y & -Y)
    for sy in (-1.0, 1.0):
        add_box(
            bm, uv_layer, col_layer, iron,
            cx=left_x, cy=sy * 0.245, cz=boom_z,
            sx=0.24, sy=0.045, sz=0.26,
            uv_mode="world", uv_scale=0.90, ao_lo=0.78, ao_hi=0.95,
        )
        # Upper-left & upper-right forged-iron bolt heads cleanly flanking the pivot axle
        for dx_bolt in (-0.076, 0.076):
            add_pyramid_stud_y(
                bm, uv_layer, col_layer, iron,
                cx=left_x + dx_bolt, cz=boom_z + 0.082,
                y_base=sy * 0.262, y_tip=sy * 0.298,
                half_w=0.032, half_h=0.032,
                uv_mode="world", uv_scale=1.10, ao_lo=0.88, ao_hi=0.99,
            )

    # Heavy forged-iron horizontal pivot axle pin piercing fork & boom (along Y)
    add_cylinder_axis(
        bm, uv_layer, col_layer, iron,
        p0=Vector((left_x, -0.325, boom_z)),
        p1=Vector((left_x, 0.325, boom_z)),
        r0=0.044, r1=0.044, segs=8, uv_scale=0.95, ao_lo=0.82, ao_hi=0.98,
    )
    # Vertical forged-iron end-boss retaining cotter pins locking both ends of the pivot axle
    for sy in (-1.0, 1.0):
        add_box(
            bm, uv_layer, col_layer, iron,
            cx=left_x, cy=sy * 0.296, cz=boom_z + 0.006,
            sx=0.036, sy=0.034, sz=0.148,
            uv_mode="world", uv_scale=1.05, ao_lo=0.84, ao_hi=0.98,
        )

    # -----------------------------------------------------------------------
    # 2. HEAVY REAR COUNTERWEIGHT BLOCK ON -X TAIL (X = -3.88..-3.54 m):
    #    Cast ballast block + straps + stepped cast-iron end ribs + top lifting eye
    # -----------------------------------------------------------------------
    add_chamfer_prism(
        bm, uv_layer, col_layer, iron,
        cx=-3.71, cy=0.0, z0=boom_z - 0.16, z1=boom_z + 0.16,
        w0=0.30, d0=0.28, c0=0.045,
        w1=0.28, d1=0.26, c1=0.042,
        uv_mode="world", uv_scale=0.85, ao_lo=0.76, ao_hi=0.95,
    )
    for bx in (-3.80, -3.62):
        add_box(
            bm, uv_layer, col_layer, iron,
            cx=bx, cy=0.0, cz=boom_z,
            sx=0.048, sy=0.305, sz=0.345,
            uv_mode="world", uv_scale=0.95, ao_lo=0.80, ao_hi=0.96,
        )
    # Stepped cast-iron ribs along outer -X face of counterweight block
    for dz_rib in (-0.072, 0.072):
        add_box(
            bm, uv_layer, col_layer, iron,
            cx=-3.858, cy=0.0, cz=boom_z + dz_rib,
            sx=0.044, sy=0.235, sz=0.048,
            uv_mode="world", uv_scale=1.00, ao_lo=0.82, ao_hi=0.98,
        )
    # Forged-iron top lifting eye loop atop counterweight block (3 chunky >= 3.8 cm bars)
    eye_z0 = boom_z + 0.155
    eye_z1 = boom_z + 0.258
    for dx_leg in (-0.068, 0.068):
        add_box(
            bm, uv_layer, col_layer, iron,
            cx=-3.71 + dx_leg, cy=0.0, cz=0.5 * (eye_z0 + eye_z1),
            sx=0.040, sy=0.044, sz=(eye_z1 - eye_z0) + 0.016,
            uv_mode="world", uv_scale=1.00, ao_lo=0.82, ao_hi=0.97,
        )
    add_box(
        bm, uv_layer, col_layer, iron,
        cx=-3.71, cy=0.0, cz=eye_z1 + 0.014,
        sx=0.178, sy=0.046, sz=0.042,
        uv_mode="world", uv_scale=1.00, ao_lo=0.84, ao_hi=0.98,
    )

    # -----------------------------------------------------------------------
    # 3. RIGHT LATCH PIER (X = +3.40 m):
    #    Matching granite masonry base + iron post anchor straps + snow wedge +
    #    cradle support stub + outboard lock post + forged-iron Y-cradle +
    #    locking drop-pin + chunky alpine padlock + thick link-chain collar
    # -----------------------------------------------------------------------
    add_chamfer_prism(
        bm, uv_layer, col_layer, stone,
        cx=right_x, cy=0.0, z0=FOOT_Z0, z1=0.74,
        w0=0.80, d0=0.88, c0=0.11,
        w1=0.60, d1=0.68, c1=0.08,
        uv_mode="world", uv_scale=0.52, ao_lo=0.72, ao_hi=0.92,
    )
    add_chamfer_prism(
        bm, uv_layer, col_layer, stone,
        cx=right_x, cy=0.0, z0=0.72, z1=0.82,
        w0=0.68, d0=0.76, c0=0.09,
        w1=0.64, d1=0.72, c1=0.09,
        uv_mode="world", uv_scale=0.46, ao_lo=0.84, ao_hi=0.98,
    )

    # Iron post anchor straps bolting main latch-lock post squarely onto right stone pier cap
    for sy in (-1.0, 1.0):
        add_box(
            bm, uv_layer, col_layer, iron,
            cx=right_x + 0.14, cy=sy * 0.108, cz=0.845,
            sx=0.115, sy=0.062, sz=0.155,
            uv_mode="world", uv_scale=0.95, ao_lo=0.78, ao_hi=0.95,
        )

    # Subtle matte alpine snow-cap wedge seated flush on rear-outer (-Y) shoulder of right pier cap
    add_tapered_box(
        bm, uv_layer, col_layer, cream,
        cx=right_x - 0.01, cy=-0.220, z0=0.812, z1=0.882,
        w0=0.40, d0=0.18, w1=0.26, d1=0.09,
        uv_mode="world", uv_scale=0.48, ao_lo=0.95, ao_hi=0.995,
        cool_bias=0.42, top_dx=0.015, top_dy=0.015,
    )

    # Timber cradle-support stub directly beneath the iron Y-cradle (X = +3.34 m, Z = 0.80..1.06 m)
    add_box(
        bm, uv_layer, col_layer, wood,
        cx=right_x - 0.06, cy=0.0, cz=0.93,
        sx=0.18, sy=0.19, sz=0.26,
        uv_mode="wood_z", uv_scale=0.55, ao_lo=0.78, ao_hi=0.95, lane=1,
    )
    # Taller outboard timber latch-lock post standing cleanly past boom nose (X = +3.54 m, Z = 0.80..1.45 m)
    add_chamfer_prism(
        bm, uv_layer, col_layer, wood,
        cx=right_x + 0.14, cy=0.0, z0=0.80, z1=1.45,
        w0=0.17, d0=0.19, c0=0.024,
        w1=0.16, d1=0.18, c1=0.022,
        uv_mode="wood_z", uv_scale=0.55, ao_lo=0.78, ao_hi=0.96, lane=3,
    )
    add_tapered_box(
        bm, uv_layer, col_layer, iron,
        cx=right_x + 0.14, cy=0.0, z0=1.43, z1=1.50,
        w0=0.20, d0=0.22, w1=0.10, d1=0.11,
        uv_mode="world", uv_scale=0.90, ao_lo=0.80, ao_hi=0.96,
    )
    # Forged-iron collar tie clamping both latch post & cradle stub (Z = 0.96..1.07 m)
    add_box(
        bm, uv_layer, col_layer, iron,
        cx=right_x + 0.04, cy=0.0, cz=1.015,
        sx=0.44, sy=0.24, sz=0.10,
        uv_mode="world", uv_scale=0.90, ao_lo=0.78, ao_hi=0.94,
    )
    # Forged-iron Y-cradle latch cheeks seated atop cradle stub (X = +3.34 m)
    for sy in (-1.0, 1.0):
        add_box(
            bm, uv_layer, col_layer, iron,
            cx=right_x - 0.06, cy=sy * 0.112, cz=boom_z + 0.02,
            sx=0.22, sy=0.048, sz=0.30,
            rot_x=sy * math.radians(-11.0),
            uv_mode="world", uv_scale=0.90, ao_lo=0.78, ao_hi=0.96,
        )
    add_box(
        bm, uv_layer, col_layer, iron,
        cx=right_x - 0.06, cy=0.0, cz=boom_z - 0.115,
        sx=0.24, sy=0.23, sz=0.055,
        uv_mode="world", uv_scale=0.90, ao_lo=0.76, ao_hi=0.94,
    )

    # Sculpted forged-iron locking drop-pin bridging across top of Y-cradle mouth (+Y grip handle)
    pin_z = boom_z + 0.132
    add_box(
        bm, uv_layer, col_layer, iron,
        cx=right_x - 0.06, cy=0.0, cz=pin_z,
        sx=0.044, sy=0.36, sz=0.044,
        uv_mode="world", uv_scale=1.00, ao_lo=0.82, ao_hi=0.98,
    )
    add_box(
        bm, uv_layer, col_layer, iron,
        cx=right_x - 0.06, cy=0.172, cz=pin_z + 0.045,
        sx=0.044, sy=0.044, sz=0.115,
        rot_x=math.radians(-18.0),
        uv_mode="world", uv_scale=1.00, ao_lo=0.84, ao_hi=0.98,
    )

    # Chunky alpine padlock hanging cleanly against the warm timber latch-lock post (+Y front)
    pad_x = right_x + 0.145
    pad_y = 0.122
    pad_cz = 1.165
    # Heavy forged-iron padlock body
    add_frustum_y(
        bm, uv_layer, col_layer, iron,
        cx=pad_x, cz=pad_cz, y0=pad_y - 0.030, y1=pad_y + 0.034,
        w0=0.112, h0=0.118, w1=0.096, h1=0.102,
        uv_mode="world", uv_scale=1.05, ao_lo=0.80, ao_hi=0.96,
    )
    # Warm brass-cream keyhole shield face on +Y so padlock reads vividly against dark iron & timber
    add_frustum_y(
        bm, uv_layer, col_layer, cream,
        cx=pad_x, cz=pad_cz, y0=pad_y + 0.028, y1=pad_y + 0.048,
        w0=0.072, h0=0.076, w1=0.056, h1=0.060,
        uv_mode="world", uv_scale=0.80, ao_lo=0.92, ao_hi=0.995, warm_bias=0.35,
    )
    # Chunky inverted-U forged-iron padlock shackle (>= 3.6 cm thick bars)
    for dx_sh in (-0.036, 0.036):
        add_box(
            bm, uv_layer, col_layer, iron,
            cx=pad_x + dx_sh, cy=pad_y, cz=pad_cz + 0.088,
            sx=0.036, sy=0.036, sz=0.095,
            uv_mode="world", uv_scale=1.05, ao_lo=0.84, ao_hi=0.98,
        )
    add_box(
        bm, uv_layer, col_layer, iron,
        cx=pad_x, cy=pad_y, cz=pad_cz + 0.138,
        sx=0.108, sy=0.038, sz=0.038,
        uv_mode="world", uv_scale=1.05, ao_lo=0.86, ao_hi=0.99,
    )

    # Short thick link-chain collar (>= 3.8 cm thick alternating iron links) draping cleanly
    # from drop-pin front grip (X = +3.34, Z = 1.35) across to padlock shackle (X = +3.545, Z = 1.30)
    chain_specs = [
        # (cx, cy, cz, sx, sy, sz, rot_x, rot_y, rot_z)
        (right_x - 0.005, 0.162, 1.340, 0.096, 0.042, 0.052, 0.15, 0.35, -0.18),
        (right_x + 0.065, 0.146, 1.318, 0.092, 0.054, 0.042, -0.25, 0.18, -0.22),
        (right_x + 0.145, 0.136, 1.072, 0.058, 0.042, 0.094, 0.18, 0.08, 0.0),
    ]
    for cx, cy, cz, sx, sy, sz, rx, ry, rz in chain_specs:
        add_box(
            bm, uv_layer, col_layer, iron,
            cx=cx, cy=cy, cz=cz, sx=sx, sy=sy, sz=sz,
            rot_x=rx, rot_y=ry, rot_z=rz,
            uv_mode="world", uv_scale=1.05, ao_lo=0.80, ao_hi=0.97,
        )

    # -----------------------------------------------------------------------
    # 4. STRIPED BOOM ARM (X = -3.86..+3.44 m, Z = 1.18 m):
    #    Timber core & pivot tail + 9 bold diagonal red/cream segments +
    #    4 faceted cat's-eye reflector studs on front (+Y) + iron nose shoe
    # -----------------------------------------------------------------------
    add_box(
        bm, uv_layer, col_layer, wood,
        cx=-0.20, cy=0.0, cz=boom_z,
        sx=7.24, sy=(boom_hy - 0.014) * 2.0, sz=(boom_hz - 0.014) * 2.0,
        uv_mode="wood_x", uv_scale=0.50, ao_lo=0.72, ao_hi=0.88, lane=2,
    )

    stripe_x0 = -3.05
    stripe_x1 = 3.25
    stripe_count = 9
    stripe_w = (stripe_x1 - stripe_x0) / stripe_count  # 0.700 m per bold stripe
    seam_half = 0.0015
    diag_shear = math.tan(math.radians(24.0))

    add_boom_segment(
        bm, uv_layer, col_layer, wood,
        x0=-3.86, x1=stripe_x0 - seam_half,
        y_center=0.0, z_center=boom_z,
        half_y=boom_hy, half_z=boom_hz, chamfer=0.028,
        shear_left=0.0, shear_right=diag_shear,
        uv_mode="wood_x", uv_scale=0.50, ao_lo=0.78, ao_hi=0.95, lane=3,
    )
    add_box(
        bm, uv_layer, col_layer, iron,
        cx=left_x, cy=0.0, cz=boom_z,
        sx=0.34, sy=boom_hy * 2.0 + 0.036, sz=boom_hz * 2.0 + 0.032,
        uv_mode="world", uv_scale=0.90, ao_lo=0.78, ao_hi=0.95,
    )

    for i in range(stripe_count):
        sx0 = stripe_x0 + i * stripe_w + seam_half
        sx1 = stripe_x0 + (i + 1) * stripe_w - seam_half
        is_red = (i % 2 == 0)
        sh_l = diag_shear
        sh_r = diag_shear if i < stripe_count - 1 else 0.0
        if is_red:
            add_boom_segment(
                bm, uv_layer, col_layer, red,
                x0=sx0, x1=sx1,
                y_center=0.0, z_center=boom_z,
                half_y=boom_hy, half_z=boom_hz, chamfer=0.028,
                shear_left=sh_l, shear_right=sh_r,
                uv_mode="red_panel", uv_scale=0.55, ao_lo=0.86, ao_hi=0.99,
                lane=i % 8, warm_bias=0.12,
            )
            # Subtle faceted cat's-eye reflector studs on the 4 non-center red stripes (+Y front)
            if i != 4:
                ref_x = 0.5 * (sx0 + sx1)
                add_pyramid_stud_y(
                    bm, uv_layer, col_layer, cream,
                    cx=ref_x, cz=boom_z,
                    y_base=boom_hy - 0.004, y_tip=boom_hy + 0.024,
                    half_w=0.052, half_h=0.034,
                    uv_mode="world", uv_scale=0.80, ao_lo=0.94, ao_hi=0.995,
                    warm_bias=0.22,
                )
        else:
            add_boom_segment(
                bm, uv_layer, col_layer, cream,
                x0=sx0, x1=sx1,
                y_center=0.0, z_center=boom_z,
                half_y=boom_hy, half_z=boom_hz, chamfer=0.028,
                shear_left=sh_l, shear_right=sh_r,
                uv_mode="world", uv_scale=0.45, ao_lo=0.91, ao_hi=0.995,
                warm_bias=0.08,
            )

    add_box(
        bm, uv_layer, col_layer, iron,
        cx=3.34, cy=0.0, cz=boom_z,
        sx=0.22, sy=boom_hy * 2.0 + 0.018, sz=boom_hz * 2.0 + 0.016,
        uv_mode="world", uv_scale=0.90, ao_lo=0.78, ao_hi=0.96,
    )

    # -----------------------------------------------------------------------
    # 5. LOWER HANGING FORGED-IRON SKIRT TRUSS (X = -2.42..+2.42 m, Z = 0.66..1.10 m)
    # -----------------------------------------------------------------------
    skirt_z = 0.68
    skirt_half_x = 2.42
    add_box(
        bm, uv_layer, col_layer, iron,
        cx=0.0, cy=0.0, cz=skirt_z,
        sx=skirt_half_x * 2.0, sy=0.055, sz=0.062,
        uv_mode="world", uv_scale=0.85, ao_lo=0.78, ao_hi=0.95,
    )
    for vx in (-2.30, -1.15, 0.0, 1.15, 2.30):
        add_box(
            bm, uv_layer, col_layer, iron,
            cx=vx, cy=0.0, cz=0.5 * (skirt_z + boom_z - 0.06),
            sx=0.055, sy=0.050, sz=(boom_z - 0.06) - skirt_z + 0.06,
            uv_mode="world", uv_scale=0.90, ao_lo=0.78, ao_hi=0.95,
        )
    for x_low, x_hi in ((-2.30, -1.15), (-1.15, 0.0), (1.15, 0.0), (2.30, 1.15)):
        add_strut_between(
            bm, uv_layer, col_layer, iron,
            p0=Vector((x_low, 0.0, skirt_z)),
            p1=Vector((x_hi, 0.0, boom_z - 0.06)),
            thickness_y=0.044, width_perp=0.048,
        )

    # -----------------------------------------------------------------------
    # 6. REFINED ROAD-CLOSED WARNING DIAMOND SIGN AT CENTER (Z = 1.29..2.15 m)
    #    Faces +Y -> glTF -Z; includes corner rivet bosses, beveled inner
    #    shadow groove around tapered red prohibition bar, and rear -Y clamp bolts
    # -----------------------------------------------------------------------
    sign_cz = 1.72
    sign_r = 0.465
    sign_cut = 0.035

    for sx in (-1.0, 1.0):
        add_box(
            bm, uv_layer, col_layer, iron,
            cx=sx * 0.15, cy=0.01, cz=1.48,
            sx=0.058, sy=0.150, sz=0.86,
            uv_mode="world", uv_scale=0.90, ao_lo=0.78, ao_hi=0.95,
        )

    # Forged-iron outer diamond bezel housing (top edge exact Z = 2.150 m)
    add_diamond_plate_y(
        bm, uv_layer, col_layer, iron,
        cx=0.0, cz=sign_cz, y0=-0.020, y1=0.075,
        half_diag=sign_r, tip_cut=sign_cut,
        uv_mode="world", uv_scale=0.85, ao_lo=0.78, ao_hi=0.96,
    )
    # Matte alpine-red diamond border frame (+Y)
    add_diamond_plate_y(
        bm, uv_layer, col_layer, red,
        cx=0.0, cz=sign_cz, y0=0.068, y1=0.098,
        half_diag=sign_r - 0.032, tip_cut=sign_cut * 0.90,
        uv_mode="red_panel", uv_scale=0.60, ao_lo=0.88, ao_hi=0.995,
        lane=2, warm_bias=0.14,
    )
    # Warm cream inner diamond field (+Y)
    add_diamond_plate_y(
        bm, uv_layer, col_layer, cream,
        cx=0.0, cz=sign_cz, y0=0.092, y1=0.114,
        half_diag=sign_r - 0.118, tip_cut=sign_cut * 0.72,
        uv_mode="world", uv_scale=0.50, ao_lo=0.93, ao_hi=0.995,
        warm_bias=0.08,
    )
    # 4 forged-iron corner rivet bosses around the red border (+Y)
    rivet_off = 0.365
    for rx, rz in (
        (0.0, sign_cz + rivet_off),
        (0.0, sign_cz - rivet_off),
        (-rivet_off, sign_cz),
        (rivet_off, sign_cz),
    ):
        add_pyramid_stud_y(
            bm, uv_layer, col_layer, iron,
            cx=rx, cz=rz,
            y_base=0.094, y_tip=0.122,
            half_w=0.026, half_h=0.026,
            uv_mode="world", uv_scale=1.10, ao_lo=0.84, ao_hi=0.98,
        )

    # Beveled inner shadow groove backing frame behind the red prohibition bar (+Y)
    add_frustum_y(
        bm, uv_layer, col_layer, iron,
        cx=0.0, cz=sign_cz, y0=0.106, y1=0.121,
        w0=0.476, h0=0.142, w1=0.456, h1=0.124,
        uv_mode="world", uv_scale=1.00, ao_lo=0.72, ao_hi=0.86,
    )
    # Tapered beveled matte alpine-red "ROAD CLOSED / NO ENTRY" prohibition bar (+Y)
    add_frustum_y(
        bm, uv_layer, col_layer, red,
        cx=0.0, cz=sign_cz, y0=0.116, y1=0.140,
        w0=0.436, h0=0.106, w1=0.398, h1=0.080,
        uv_mode="red_panel", uv_scale=0.65, ao_lo=0.88, ao_hi=0.995,
        lane=5, warm_bias=0.16,
    )

    # Rear (-Y) horizontal forged-iron stiffening bar + 2 clamp bolt bosses on -Y
    add_box(
        bm, uv_layer, col_layer, iron,
        cx=0.0, cy=-0.036, cz=sign_cz,
        sx=0.52, sy=0.044, sz=0.068,
        uv_mode="world", uv_scale=0.90, ao_lo=0.76, ao_hi=0.94,
    )
    for sx in (-1.0, 1.0):
        add_frustum_y(
            bm, uv_layer, col_layer, iron,
            cx=sx * 0.15, cz=sign_cz, y0=-0.084, y1=-0.052,
            w0=0.052, h0=0.052, w1=0.072, h1=0.072,
            uv_mode="world", uv_scale=1.05, ao_lo=0.82, ao_hi=0.97,
        )

    # -----------------------------------------------------------------------
    # Finalize mesh: smooth shading by default + selective 42 deg EDGE_SPLIT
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
# glTF Export & Strict Contract Verification (with images[] URI deduplication)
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

    # Normalize & deduplicate `images[]` URIs and remap `textures[].source` cleanly
    dedup_images: list[dict] = []
    uri_to_new_idx: dict[str, int] = {}
    old_to_new_idx: dict[int, int] = {}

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
        if uri not in uri_to_new_idx:
            uri_to_new_idx[uri] = len(dedup_images)
            dedup_images.append({"name": chosen, "uri": uri})
        old_to_new_idx[old_idx] = uri_to_new_idx[uri]

    doc["images"] = dedup_images
    for tex in doc.get("textures", []):
        if "source" in tex and tex["source"] in old_to_new_idx:
            tex["source"] = old_to_new_idx[tex["source"]]

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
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
    for fname in TEX_FILES.values():
        assert not os.path.exists(os.path.join(MODELS_DIR, fname)), (
            f"Stray duplicate texture left in models/: {fname}"
        )

    for mat in doc.get("materials", []):
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        pbr = mat.get("pbrMetallicRoughness", {})
        assert abs(pbr.get("roughnessFactor", 0.0) - 0.96) < 1e-4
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
    assert abs(mn[1] - FOOT_Z0) < 1e-3, f"expected buried footing at {FOOT_Z0:.3f} m, got {mn[1]:.4f}"

    return {
        "tris": total_tris,
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "height_above_ground": mx[1],
        "footprint_radius": max_r,
        "closed_shells": closed_shells,
        "open_shells": open_shells,
        "inverted_shells": inverted_shells,
        "non_oriented_shells": non_oriented_shells,
        "normal_mismatches": normal_mismatches,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "surfaces": surfaces,
        "textures": sorted(uris),
    }


# ---------------------------------------------------------------------------
# Final 4-Panel Cycles Preview (24 samples, 1280x800)
#   Top-Left:     Front-Left 3/4 (+Y approach on alpine spur road)
#   Top-Right:    3-way Detail Close-up Triptych (Pivot | Warning Sign | Latch/Padlock/Chain)
#   Bottom-Left:  Rear 3/4 (-Y elevation, rear sign clamp bolts, truss, counterweight)
#   Bottom-Right: 35-deg alpine slope grounding check (verifying zero floating edges!)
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
    world = scene.world or bpy.data.worlds.new("AlpineGatePreviewWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")

    # Crisp morning alpine sky gradient matching docs/art-direction.md
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0x9DBAC8)
    ramp.color_ramp.elements[1].position = 0.50
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x3B6D8C)

    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.92
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Warm morning alpine key sun lighting the +Y front elevation
    sun_d = bpy.data.lights.new("AlpineSun", type="SUN")
    sun_d.energy = 3.1
    sun_d.color = (1.0, 0.96, 0.89)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("AlpineSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = (
        Vector((-0.48, -0.62, -0.62)).normalized().to_track_quat("-Z", "Y").to_euler()
    )

    # Cool alpine sky bounce fill so Rear 3/4 and shaded faces stay crisp & vivid
    fill_d = bpy.data.lights.new("AlpineFill", type="SUN")
    fill_d.energy = 1.05
    fill_d.color = (0.76, 0.88, 1.0)
    fill_o = bpy.data.objects.new("AlpineFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = (
        Vector((0.55, 0.55, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()
    )


def _render_panel(scene, cam_o, loc, target, lens, res_x, res_y, out_path):
    cam_o.location = Vector(loc)
    fwd = (Vector(target) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam_o.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam_o.data.lens = lens
    cam_o.data.clip_start = 0.08
    cam_o.data.clip_end = 500.0
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)


def _stitch_triptych(paths: list[str], out_path: str) -> None:
    """Stitch 3 detail close-ups horizontally into one 640x400 panel."""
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
        canvas[:, max(0, cx - 1) : min(total_w, cx + 1), :3] = 0.10

    out_img = bpy.data.images.new(f"_{ASSET_ID}_triptych", total_w, h, alpha=False)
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
    """Render final 4-panel Cycles preview (24 samples, 1280x800)."""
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

    # Flat alpine verge + mountain spur road at Z = 0.0 (Panels 1, 2, 3)
    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, -0.008))
    verge = bpy.context.active_object
    verge.name = "_preview_verge"
    verge.data.materials.append(_make_flat_mat("_VergeMat", hex_lin_rgba(0x7B8C64), alpha=1.0))

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    road = bpy.context.active_object
    road.name = "_preview_spur_road"
    road.scale = (5.8, 80.0, 1.0)
    road.data.materials.append(_make_flat_mat("_SpurRoadMat", hex_lin_rgba(0x404752), alpha=1.0))

    # 35-degree alpine slope grounding check ground + spur road (Panel 4)
    # Pitches steeply downhill along +Y by exact 35 deg around (0, 0, 0)
    slope_rot = math.radians(-35.0)
    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    slope_verge = bpy.context.active_object
    slope_verge.name = "_preview_slope35_verge"
    slope_verge.rotation_euler = (slope_rot, 0.0, 0.0)
    slope_verge.data.materials.append(
        _make_flat_mat("_SlopeVergeMat", hex_lin_rgba(0x6D8652), alpha=1.0)
    )
    slope_verge.hide_render = True

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.012))
    slope_road = bpy.context.active_object
    slope_road.name = "_preview_slope35_road"
    slope_road.scale = (5.8, 80.0, 1.0)
    slope_road.rotation_euler = (slope_rot, 0.0, 0.0)
    slope_road.data.materials.append(
        _make_flat_mat("_SlopeRoadMat", hex_lin_rgba(0x404752), alpha=1.0)
    )
    slope_road.hide_render = True

    cam_d = bpy.data.cameras.new("FinalCam")
    cam_o = bpy.data.objects.new("FinalCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_p{i}.png") for i in range(4)]
    tmp_sub = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_sub{i}.png") for i in range(3)]

    # Panel 1 (Top-Left): Front-Left 3/4 (+Y approach, full gate silhouette)
    verge.hide_render = False
    road.hide_render = False
    slope_verge.hide_render = True
    slope_road.hide_render = True
    _render_panel(scene, cam_o, (-5.8, 7.5, 2.30), (-0.10, 0.0, 0.96), 35.0, pw, ph, tmp[0])

    # Panel 2 (Top-Right): 3-way Close-up Triptych (Pivot/Counterweight | Warning Sign | Latch/Padlock/Chain)
    # Left crop (212x400): Tight close-up on Left Pivot Fork, Bolts, Retaining Pins, Counterweight & Snow Wedge
    _render_panel(
        scene, cam_o, (-4.35, 1.55, 1.52), (-3.54, 0.0, 1.18), 46.0, 212, ph, tmp_sub[0]
    )
    # Center crop (216x400): Tight close-up on Warning Diamond Sign + flanking cat's-eye studs
    _render_panel(
        scene, cam_o, (-0.42, 2.75, 1.68), (0.0, 0.06, 1.52), 36.0, 216, ph, tmp_sub[1]
    )
    # Right crop (212x400): Tight close-up on Right Latch Y-Cradle, Drop-Pin, Padlock & Thick Link-Chain
    _render_panel(
        scene, cam_o, (4.05, 1.48, 1.46), (3.44, 0.06, 1.14), 48.0, 212, ph, tmp_sub[2]
    )
    _stitch_triptych(tmp_sub, tmp[1])

    # Panel 3 (Bottom-Left): Rear 3/4 (-Y elevation, rear sign clamp bolts, truss, snow caps)
    _render_panel(scene, cam_o, (5.8, -7.7, 2.35), (0.0, 0.0, 0.96), 35.0, pw, ph, tmp[2])

    # Panel 4 (Bottom-Right): 35-deg alpine slope grounding check (zero floating edges!)
    verge.hide_render = True
    road.hide_render = True
    slope_verge.hide_render = False
    slope_road.hide_render = False
    _render_panel(scene, cam_o, (-6.2, 7.6, -1.85), (0.0, 0.0, 0.72), 35.0, pw, ph, tmp[3])

    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    _stitch_2x2(tmp, out_path)
    for p in tmp + tmp_sub:
        if os.path.isfile(p):
            os.remove(p)

    for helper in (verge, road, slope_verge, slope_road, cam_o):
        bpy.data.objects.remove(helper, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats, idx_by_name = make_materials()
    obj = build_road_barrier_gate(mats, idx_by_name)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj) if "--no-render" not in sys.argv else "(skipped)"

    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} Pass 2 Final Summary ===")
    print(f"glTF:             {gltf_path}")
    print(f"Preview:          {preview_path}")
    print(f"Textures ({len(stats['textures'])}):     {', '.join(stats['textures'])}")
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
    print(f"Footprint radius: {stats['footprint_radius']:.3f} m")
    print(
        f"Closed shells:    {stats['closed_shells']} "
        f"(open={stats['open_shells']}, inverted={stats['inverted_shells']}, "
        f"non_oriented={stats['non_oriented_shells']}, "
        f"normal_mismatches={stats['normal_mismatches']})"
    )
    print(f"COLOR_0 linear:   min={stats['min_color0_lin']:.4f} max={stats['max_color0_lin']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
