# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (High-Detail Polish) for `pp_ski_rack_bench`.

Alpine Refuge Terrace Bench, Ski Rack & Trail-Map Kiosk — summit terrace
set-piece dressing `pp_hut` (Col du Pingouin), `pp_gondola_station`, and
`pp_alpine_lodge` plazas.

Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Front faces Blender `+Y` -> glTF `-Z` (`export_yup=True`).
- Footprint: ~4.48 m wide (X) x ~1.72 m deep (Y), ~2.53 m tall to snow-capped
  kiosk ridge.
- Buried footings: all stone plinth legs & post footings extend solidly down to
  Z = -0.80 m with closed downward bottom caps (`origin_at_base: false`,
  `lift_m: 0.0`) for zero floating edges on 35 deg alpine slopes.
- Three cohesive high-craft zones across X:
  1. Left (`X ~ -2.16..-0.28 m`): Roofed Alpine Trail-Map Kiosk — two battered
     stone-footed larch posts, exposed notched rafter tails, timber joinery
     pegs, recessed perimeter-moulded trail-map signboard (twin snow peaks,
     red route, compass rose, elevation legend ticks, summit marker pin), and
     a steep mini pitched roof crowned with a sculpted matte snow-drift cushion.
  2. Center (`X ~ -0.22..+1.16 m`): Heavy Larch Refuge Bench — thick chamfered
     timber plank seat & angled backrest on chunky stone-and-timber trestles
     with locked stretcher through-tenon pegs.
  3. Right (`X ~ +1.26..+2.28 m`): Timber A-Frame Ski Rack with wooden ski-tail
     tread plank, holding 4 distinct pairs of colorful chunky retro matte skis
     (curved upturned ski tips, distinct toe/heel binding clamp silhouettes,
     contrasting retro forebody racing stripes) plus 3 leaning ski poles with
     ergonomic grips, wrist loops, and round snow baskets.
- Shared textures loaded READ-ONLY from `godot/assets/penguin-pass/textures/`
  (NEVER created or overwritten):
  - `mat_alpine_wood.png`
  - `mat_alpine_stone.png`
  - `mat_alpine_roof_slate.png`
  - `bridge_covered_red.png`
  - `road_props_paint.png`
- Technical contract:
  - Per-shell outward winding strictly verified (NEVER calls global
    `bmesh.ops.recalc_face_normals`), 0 open shells, 0 inverted closed shells,
    0 normal mismatches on exported glTF.
  - Smooth shading by default + selective 44 deg `EDGE_SPLIT` creases.
  - Linear `COLOR_0 >= 0.27`, zero `COLOR_1`, `alphaMode: "OPAQUE"`,
    `doubleSided: false`, `roughnessFactor: 0.96`, `metallicFactor: 0.0`,
    `specularFactor: 0.0`, deduplicated external `../textures/...` image URIs.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_ski_rack_bench.py"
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
from mathutils import Euler, Matrix, Vector
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_ski_rack_bench"
FOOT_Z0 = -0.80

# Shared read-only textures (NEVER create or overwrite!)
TEX_FILES = {
    "wood": "mat_alpine_wood.png",
    "stone": "mat_alpine_stone.png",
    "roof": "mat_alpine_roof_slate.png",
    "red": "bridge_covered_red.png",
    "paint": "road_props_paint.png",
}

# Material definitions: (name, tex_key, optional sRGB tint hex for baseColorFactor)
MATERIAL_DEFS: list[tuple[str, str, int | None]] = [
    ("AlpineWood", "wood", None),             # 0: Larch kiosk, bench, ski rack
    ("AlpineStone", "stone", None),           # 1: Battered stone footings & piers
    ("KioskRoofSlate", "roof", 0xB8C2CC),     # 2: Weathered alpine shingle/slate hood
    ("RetroRed", "red", None),                # 3: Red retro skis, map route, accents
    ("SkiGlacierBlue", "paint", 0x45A8CC),    # 4: Glacier-blue retro skis & pole grips
    ("SkiSunYellow", "paint", 0xF0BE3C),      # 5: Sun-yellow retro skis & accents
    ("SkiSpruceGreen", "paint", 0x3D8056),    # 6: Spruce-green retro skis
    ("TrailMapPaint", "paint", None),         # 7: Snow drift, trail-map topo, poles, bindings
]

MAT_WOOD = 0
MAT_STONE = 1
MAT_ROOF = 2
MAT_RED = 3
MAT_BLUE = 4
MAT_YELLOW = 5
MAT_GREEN = 6
MAT_PAINT = 7


# ---------------------------------------------------------------------------
# Colour helpers (sRGB <-> Linear)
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
    v: float,
    cool: float = 0.0,
    warm: float = 0.0,
) -> tuple[float, float, float, float]:
    """Safe sRGB vertex AO colour (all channels >= 0.62 sRGB -> linear >= 0.34 >= 0.27)."""
    v = max(0.64, min(0.99, v))
    r = max(0.62, clamp01(v - cool * 0.036 + warm * 0.026))
    g = max(0.62, clamp01(v - cool * 0.014 + warm * 0.012))
    b = max(0.62, clamp01(v + cool * 0.034 - warm * 0.018))
    return (r, g, b, 1.0)


def safe_srgb_tint(r: float, g: float, b: float) -> tuple[float, float, float, float]:
    """Clamp painted sRGB vertex tint >= 0.60 per channel so linear COLOR_0 stays >= 0.31."""
    return (
        max(0.60, min(0.99, r)),
        max(0.60, min(0.99, g)),
        max(0.60, min(0.99, b)),
        1.0,
    )


# ---------------------------------------------------------------------------
# Read-only shared matte materials
# ---------------------------------------------------------------------------


def make_materials() -> list[bpy.types.Material]:
    images: dict[str, bpy.types.Image] = {}
    for key, fname in TEX_FILES.items():
        path = os.path.join(TEX_DIR, fname)
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Required shared texture missing: {path}")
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
        vcol.layer_name = "Col"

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
# Per-shell outward-wound BMesh builders (NEVER global recalc_face_normals!)
# ---------------------------------------------------------------------------


def _ensure_shell_outward(faces: list[bmesh.types.BMFace]) -> None:
    """Verify positive signed volume of a closed face shell; flip ONLY if negative."""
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


def _tag_shell(
    faces: list[bmesh.types.BMFace],
    uv_layer,
    col_layer,
    mat_idx: int,
    uv_scale: float = 0.55,
    ao_lo: float = 0.74,
    ao_hi: float = 0.98,
    z_lo: float = FOOT_Z0,
    z_hi: float = 2.55,
    uv_mode: str = "world",
    flat_tint: tuple[float, float, float, float] | None = None,
    wood_lane: int = 0,
) -> None:
    _ensure_shell_outward(faces)
    span = max(0.05, z_hi - z_lo)
    # Single clean vertical plank lane in mat_alpine_wood.png (avoids dark seam lines)
    u_lane_lo = (wood_lane % 4) * 0.25 + 0.035
    u_lane_hi = ((wood_lane % 4) + 1) * 0.25 - 0.035

    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        f.normal_update()
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            p = loop.vert.co
            if uv_mode == "wood_x":
                perp = p.y if (az >= ay and az >= ax) else p.z
                u = u_lane_lo + ((perp * 1.1) % 1.0) * (u_lane_hi - u_lane_lo)
                v = p.x * uv_scale
            elif uv_mode == "wood_y":
                perp = p.x if (az >= ax and az >= ay) else p.z
                u = u_lane_lo + ((perp * 1.1) % 1.0) * (u_lane_hi - u_lane_lo)
                v = p.y * uv_scale
            elif uv_mode == "wood_z":
                perp = p.y if ax >= ay else p.x
                u = u_lane_lo + ((perp * 1.3) % 1.0) * (u_lane_hi - u_lane_lo)
                v = p.z * uv_scale
            elif uv_mode == "roof_x":
                u = p.x * 0.88 + 0.5
                v = (p.y * 0.80 + p.z * 0.60) * 1.10
            elif uv_mode == "red_panel":
                u = 0.165 + ((p.x + p.y) * 0.08 % 0.05)
                v = p.z * 0.55 + 0.25
            elif uv_mode == "ski_red":
                u = 0.165 + ((p.x * 0.4) % 0.05)
                v = p.z * 0.45 + 0.10
            elif uv_mode == "snow":
                u = p.x * 0.35 + 0.5
                v = p.y * 0.35 + 0.5
            elif uv_mode == "paint":
                u = (p.x + p.y) * 0.40 + 0.5
                v = p.z * 0.40 + 0.5
            else:
                if az >= ax and az >= ay:
                    u, v = p.x * uv_scale + 0.5, p.y * uv_scale + 0.5
                elif ax >= ay:
                    u, v = p.y * uv_scale + 0.5, p.z * uv_scale + 0.5
                else:
                    u, v = p.x * uv_scale + 0.5, p.z * uv_scale + 0.5
            loop[uv_layer].uv = (u, v)

            if uv_mode == "snow":
                # Smooth alpine sunlit snow top vs cool blue-slate shaded eaves/underside
                up_t = clamp01(0.5 * (n.z + 1.0))
                r = 0.78 + 0.19 * up_t + 0.02 * max(0.0, n.y)
                g = 0.84 + 0.14 * up_t + 0.01 * max(0.0, n.y)
                b = 0.91 + 0.08 * up_t
                loop[col_layer] = safe_srgb_tint(r, g, b)
            elif flat_tint is not None:
                lift = 0.03 * max(0.0, n.z) + 0.02 * max(0.0, n.y) - 0.04 * max(0.0, -n.z)
                loop[col_layer] = safe_srgb_tint(
                    flat_tint[0] + lift,
                    flat_tint[1] + lift,
                    flat_tint[2] + lift,
                )
            else:
                t_z = clamp01((p.z - z_lo) / span)
                base_ao = ao_lo + (ao_hi - ao_lo) * (0.25 + 0.75 * t_z)
                up_lift = 0.04 * max(0.0, n.z)
                front_lift = 0.025 * max(0.0, n.y)
                down_drop = 0.08 * max(0.0, -n.z)
                rear_cool = 0.55 * max(0.0, -n.y) + 0.45 * max(0.0, -n.z) + 0.35 * (1.0 - t_z)
                sun_warm = 0.50 * max(0.0, n.z) + 0.30 * max(0.0, n.y)
                shade = base_ao + up_lift + front_lift - down_drop
                if p.z < 0.0:
                    buried_t = clamp01(-p.z / abs(FOOT_Z0))
                    shade = max(0.66, shade - 0.07 * buried_t)
                    rear_cool += 0.45 * buried_t
                loop[col_layer] = ao_col(shade, cool=clamp01(rear_cool), warm=clamp01(sun_warm))


def _chamfer_oct_ring(cx: float, cy: float, w: float, d: float, c: float) -> list[tuple[float, float]]:
    hx, hy = w * 0.5, d * 0.5
    c = min(c, hx * 0.80, hy * 0.80)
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
    uv_scale: float = 0.55,
    ao_lo: float = 0.72,
    ao_hi: float = 0.96,
    uv_mode: str = "world",
    wood_lane: int = 0,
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
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=z0, z_hi=z1, uv_mode=uv_mode, wood_lane=wood_lane,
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
    uv_scale: float = 0.65,
    ao_lo: float = 0.72,
    ao_hi: float = 0.96,
    uv_mode: str = "world",
    wood_lane: int = 0,
) -> None:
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
    uv_scale: float = 0.55,
    ao_lo: float = 0.76,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    flat_tint: tuple[float, float, float, float] | None = None,
    wood_lane: int = 0,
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
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=cz - sz * 0.5, z_hi=cz + sz * 0.5,
        uv_mode=uv_mode, flat_tint=flat_tint, wood_lane=wood_lane,
    )


def add_chamfer_plank_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    x0: float,
    x1: float,
    cy: float,
    cz: float,
    depth_y: float,
    thick_z: float,
    chamfer: float,
    rot_x: float = 0.0,
    ao_lo: float = 0.80,
    ao_hi: float = 0.98,
    wood_lane: int = 0,
) -> None:
    hy, hz = depth_y * 0.5, thick_z * 0.5
    c = min(chamfer, hy * 0.35, hz * 0.35)
    prof = [
        (-hy, -hz),
        (hy, -hz),
        (hy, hz - c),
        (hy - c, hz),
        (-hy + c, hz),
        (-hy, hz - c),
    ]
    rm = Matrix.Translation((0.0, cy, cz)) @ Matrix.Rotation(rot_x, 4, "X")
    r0 = [bm.verts.new(rm @ Vector((x0, py, pz))) for py, pz in prof]
    r1 = [bm.verts.new(rm @ Vector((x1, py, pz))) for py, pz in prof]
    n = len(prof)
    faces = [
        bm.faces.new(tuple(reversed(r0))),
        bm.faces.new(tuple(r1)),
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((r0[i], r0[j], r1[j], r1[i])))
    zs = [v.co.z for v in r0 + r1]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=0.52, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs), uv_mode="wood_x", wood_lane=wood_lane,
    )


def add_extruded_poly_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    pts_yz: list[tuple[float, float]],
    x0: float,
    x1: float,
    uv_scale: float = 0.65,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    flat_tint: tuple[float, float, float, float] | None = None,
    wood_lane: int = 0,
) -> None:
    r0 = [bm.verts.new((x0, y, z)) for y, z in pts_yz]
    r1 = [bm.verts.new((x1, y, z)) for y, z in pts_yz]
    n = len(pts_yz)
    faces = [
        bm.faces.new(tuple(reversed(r0))),
        bm.faces.new(tuple(r1)),
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((r0[i], r0[j], r1[j], r1[i])))
    zs = [z for _, z in pts_yz]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs), uv_mode=uv_mode, flat_tint=flat_tint, wood_lane=wood_lane,
    )


def add_extruded_poly_y(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    pts_xz: list[tuple[float, float]],
    y0: float,
    y1: float,
    uv_scale: float = 0.65,
    ao_lo: float = 0.80,
    ao_hi: float = 0.98,
    uv_mode: str = "paint",
    flat_tint: tuple[float, float, float, float] | None = None,
    wood_lane: int = 0,
) -> None:
    r0 = [bm.verts.new((x, y0, z)) for x, z in pts_xz]
    r1 = [bm.verts.new((x, y1, z)) for x, z in pts_xz]
    n = len(pts_xz)
    faces = [
        bm.faces.new(tuple(r0)),
        bm.faces.new(tuple(reversed(r1))),
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((r0[i], r1[i], r1[j], r0[j])))
    zs = [z for _, z in pts_xz]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs), uv_mode=uv_mode, flat_tint=flat_tint, wood_lane=wood_lane,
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
    segs: int = 6,
    ao_lo: float = 0.76,
    ao_hi: float = 0.98,
    uv_mode: str = "paint",
    flat_tint: tuple[float, float, float, float] | None = None,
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
        a = math.tau * k / segs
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
        uv_scale=0.65, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(p0.z, p1.z), z_hi=max(p0.z, p1.z),
        uv_mode=uv_mode, flat_tint=flat_tint,
    )


def add_beam_between(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    p0: Vector,
    p1: Vector,
    wx: float,
    wy: float,
    uv_mode: str = "wood_z",
    ao_lo: float = 0.76,
    ao_hi: float = 0.96,
    wood_lane: int = 0,
) -> None:
    axis = p1 - p0
    if axis.length < 1e-5:
        return
    z_dir = axis.normalized()
    if abs(z_dir.x) < 0.85:
        x_dir = Vector((1.0, 0.0, 0.0))
        y_dir = z_dir.cross(x_dir).normalized()
        x_dir = y_dir.cross(z_dir).normalized()
    else:
        y_dir = Vector((0.0, 1.0, 0.0))
        x_dir = y_dir.cross(z_dir).normalized()
        y_dir = z_dir.cross(x_dir).normalized()

    hx, hy = wx * 0.5, wy * 0.5
    corners = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
    r0 = [bm.verts.new(p0 + x_dir * cx + y_dir * cy) for cx, cy in corners]
    r1 = [bm.verts.new(p1 + x_dir * cx + y_dir * cy) for cx, cy in corners]
    faces = [
        bm.faces.new(tuple(reversed(r0))),
        bm.faces.new(tuple(r1)),
    ]
    for i in range(4):
        j = (i + 1) % 4
        faces.append(bm.faces.new((r0[i], r0[j], r1[j], r1[i])))
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=0.52, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(p0.z, p1.z), z_hi=max(p0.z, p1.z),
        uv_mode=uv_mode, wood_lane=wood_lane,
    )


def add_snow_drift_cap(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    k_y: float,
    eave_hy: float,
    z_eave_top: float,
    z_ridge_top: float,
) -> None:
    """Sculpted matte alpine snow-drift cushion draping organically along the kiosk roof ridge & eaves.

    Smooth-shaded single closed manifold shell (~92 tris) with scalloped snow reaches
    so warm terracotta-slate shingles peek out along the lower leeward & side edges.
    """
    n_slices = 5  # 4 longitudinal spans -> crisp organic drift waves within Pass 2 budget
    rings: list[list[bmesh.types.BMVert]] = []

    def roof_z(dy: float) -> float:
        frac = min(1.0, abs(dy) / eave_hy)
        return z_ridge_top + (z_eave_top - z_ridge_top) * frac

    for si in range(n_slices):
        t = si / (n_slices - 1)  # 0..1 along X
        x = x0 + (x1 - x0) * t
        # Soft pillowed taper near left & right roof gable edges
        end_taper = math.sin(math.pi * t) ** 0.35 if 0 < si < n_slices - 1 else 0.32
        # Asymmetric alpine wind-drift reach down front (+Y) and rear (-Y) roof slopes
        front_reach = eave_hy * (0.64 + 0.16 * math.sin(t * math.pi * 2.2 + 0.4))
        rear_reach = eave_hy * (0.76 + 0.12 * math.cos(t * math.pi * 1.8 - 0.3))
        if si in (0, n_slices - 1):
            front_reach *= 0.72
            rear_reach *= 0.76

        # Cushion vertical thickness: plump at ridge (~10 cm), rounded snow lip at edges (~4 cm)
        th_ridge = (0.095 + 0.022 * math.sin(t * math.pi * 2.5)) * (0.55 + 0.45 * end_taper)
        th_mid_f = (0.072 + 0.018 * math.cos(t * math.pi * 3.0)) * (0.55 + 0.45 * end_taper)
        th_mid_r = (0.080 + 0.016 * math.sin(t * math.pi * 2.0 + 1.0)) * (0.55 + 0.45 * end_taper)
        th_edge = 0.036 * (0.55 + 0.45 * end_taper)

        # 8-point smooth closed cross-section resting 1.2 cm into roof slab (zero hover gap!)
        dy_r = -rear_reach
        dy_rm = -rear_reach * 0.48
        dy_fm = front_reach * 0.48
        dy_f = front_reach

        prof_yz = [
            (k_y + dy_r,  roof_z(dy_r) - 0.010),              # 0: rear underside edge
            (k_y,         z_ridge_top - 0.010),               # 1: ridge underside
            (k_y + dy_f,  roof_z(dy_f) - 0.010),              # 2: front underside edge
            (k_y + dy_f + 0.025 * end_taper, roof_z(dy_f) + th_edge),  # 3: rounded front snow lip
            (k_y + dy_fm, roof_z(dy_fm) + th_mid_f),          # 4: front slope pillow
            (k_y,         z_ridge_top + th_ridge),            # 5: plump ridge snow crown
            (k_y + dy_rm, roof_z(dy_rm) + th_mid_r),          # 6: rear slope pillow
            (k_y + dy_r - 0.025 * end_taper, roof_z(dy_r) + th_edge),  # 7: rounded rear snow lip
        ]
        rings.append([bm.verts.new((x, py, pz)) for py, pz in prof_yz])

    n = len(rings[0])
    faces: list[bmesh.types.BMFace] = [
        bm.faces.new(tuple(reversed(rings[0]))),
        bm.faces.new(tuple(rings[-1])),
    ]
    for s in range(n_slices - 1):
        r0, r1 = rings[s], rings[s + 1]
        for k in range(n):
            kn = (k + 1) % n
            faces.append(bm.faces.new((r0[k], r0[kn], r1[kn], r1[k])))

    zs = [v.co.z for r in rings for v in r]
    _tag_shell(
        faces, uv_layer, col_layer, MAT_PAINT,
        uv_scale=0.35, ao_lo=0.80, ao_hi=0.99,
        z_lo=min(zs), z_hi=max(zs), uv_mode="snow",
    )


def add_retro_ski(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    stripe_mat: int,
    stripe_tint: tuple[float, float, float, float] | None,
    base_x: float,
    base_y: float,
    base_z: float,
    length: float,
    lean_back_deg: float,
    cant_x_deg: float,
    yaw_deg: float,
    uv_mode: str = "paint",
    ao_lo: float = 0.80,
    ao_hi: float = 0.99,
) -> None:
    """Chunky retro alpine ski with curved upturned shovel tip, distinct toe & heel
    binding clamp silhouettes, and bold contrasting forebody retro racing stripe!
    """
    rot = (
        Matrix.Translation((base_x, base_y, base_z))
        @ Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
        @ Matrix.Rotation(math.radians(cant_x_deg), 4, "Y")
        @ Matrix.Rotation(math.radians(lean_back_deg), 4, "X")
    )

    stations = [
        (0.00, 0.000, 0.072, 0.028),   # tail end
        (0.75, 0.004, 0.078, 0.028),   # waist -> forebody widening into shovel
        (0.86, 0.042, 0.080, 0.025),   # tip bend start (curving forward toward +Y)
        (0.94, 0.112, 0.066, 0.022),   # steep upturned shovel curve
        (1.00, 0.185, 0.032, 0.018),   # classic rounded/blunted retro ski tip
    ]

    rings: list[list[bmesh.types.BMVert]] = []
    for i, (fs, ly, w, t) in enumerate(stations):
        lz = fs * length
        if i == 0:
            dy = stations[1][1] - ly
            dz = (stations[1][0] - fs) * length
        elif i == len(stations) - 1:
            dy = ly - stations[i - 1][1]
            dz = (fs - stations[i - 1][0]) * length
        else:
            dy = stations[i + 1][1] - stations[i - 1][1]
            dz = (stations[i + 1][0] - stations[i - 1][0]) * length
        tang = Vector((0.0, dy, dz)).normalized()
        n_top = Vector((0.0, tang.z, -tang.y)).normalized()
        hx, ht = w * 0.5, t * 0.5
        c_pt = Vector((0.0, ly, lz))
        pts = [
            c_pt + Vector((-hx, 0.0, 0.0)) - n_top * ht,
            c_pt + Vector((hx, 0.0, 0.0)) - n_top * ht,
            c_pt + Vector((hx, 0.0, 0.0)) + n_top * ht,
            c_pt + Vector((-hx, 0.0, 0.0)) + n_top * ht,
        ]
        rings.append([bm.verts.new(rot @ p) for p in pts])

    faces: list[bmesh.types.BMFace] = [
        bm.faces.new(tuple(reversed(rings[0]))),
        bm.faces.new(tuple(rings[-1])),
    ]
    for s in range(len(rings) - 1):
        r0, r1 = rings[s], rings[s + 1]
        for k in range(4):
            kn = (k + 1) % 4
            faces.append(bm.faces.new((r0[k], r0[kn], r1[kn], r1[k])))

    zs = [v.co.z for r in rings for v in r]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=0.55, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs), uv_mode=uv_mode,
    )

    def _local_box(
        local_pos: Vector,
        sx: float,
        sy: float,
        sz: float,
        tilt_x_deg: float,
        m_idx: int,
        m_uv: str,
        tint: tuple[float, float, float, float] | None,
    ) -> None:
        m = (
            rot
            @ Matrix.Translation(local_pos)
            @ Matrix.Rotation(math.radians(tilt_x_deg), 4, "X")
            @ Matrix.Diagonal((sx, sy, sz, 1.0))
        )
        ret = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
        bfaces = list({f for v in ret["verts"] for f in v.link_faces})
        wp = rot @ local_pos
        _tag_shell(
            bfaces, uv_layer, col_layer, m_idx,
            uv_scale=0.65, ao_lo=0.78, ao_hi=0.98,
            z_lo=wp.z - sz * 0.5, z_hi=wp.z + sz * 0.5,
            uv_mode=m_uv, flat_tint=tint,
        )

    # Pass 2: Distinct Toe Binding Clamp (upper waist, wider sculpted toe wings)
    _local_box(
        Vector((0.0, 0.028, length * 0.495)),
        sx=0.068, sy=0.040, sz=0.064, tilt_x_deg=-8.0,
        m_idx=MAT_PAINT, m_uv="paint", tint=safe_srgb_tint(0.62, 0.66, 0.72),
    )
    # Pass 2: Distinct Heel Binding Clamp (lower waist, taller angled heel-release lever!)
    _local_box(
        Vector((0.0, 0.036, length * 0.365)),
        sx=0.056, sy=0.056, sz=0.088, tilt_x_deg=18.0,
        m_idx=MAT_PAINT, m_uv="paint", tint=safe_srgb_tint(0.66, 0.70, 0.76),
    )
    # Pass 2: Contrasting Retro Forebody Racing Stripe Band (reads boldly from 30 m!)
    _local_box(
        Vector((0.0, 0.013, length * 0.68)),
        sx=0.075, sy=0.014, sz=0.115, tilt_x_deg=0.0,
        m_idx=stripe_mat,
        m_uv="red_panel" if stripe_mat == MAT_RED else "paint",
        tint=stripe_tint,
    )


def add_ski_pole(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p_tip: Vector,
    p_grip: Vector,
    grip_mat: int,
    loop_dir: Vector,
) -> None:
    """Chunky retro alpine ski pole with shaft, ergonomic grip, wrist loop, and round snow basket."""
    axis = p_grip - p_tip
    u = axis.normalized()
    # Matte alpine-slate alloy shaft
    add_cylinder_axis(
        bm, uv_layer, col_layer, MAT_PAINT,
        p_tip, p_grip - u * 0.14,
        r0=0.015, r1=0.018, segs=5,
        ao_lo=0.80, ao_hi=0.96, uv_mode="paint",
        flat_tint=safe_srgb_tint(0.76, 0.80, 0.86),
    )
    # Bold coloured ergonomic handle grip at top
    add_cylinder_axis(
        bm, uv_layer, col_layer, grip_mat,
        p_grip - u * 0.16, p_grip,
        r0=0.025, r1=0.028, segs=5,
        ao_lo=0.84, ao_hi=0.98,
        uv_mode="red_panel" if grip_mat == MAT_RED else "paint",
    )
    # Pass 2: Readable retro wrist-strap loop hanging gracefully from top grip collar
    ld = (loop_dir - u * loop_dir.dot(u)).normalized()
    strap_top = p_grip - u * 0.022 + ld * 0.016
    strap_bot = p_grip - u * 0.135 + ld * 0.072
    add_beam_between(
        bm, uv_layer, col_layer, MAT_PAINT,
        strap_top, strap_bot,
        wx=0.016, wy=0.022,
        uv_mode="paint", ao_lo=0.66, ao_hi=0.82,
    )
    # Classic retro round snow basket near tip
    b_p0 = p_tip + u * 0.095
    b_p1 = p_tip + u * 0.125
    add_cylinder_axis(
        bm, uv_layer, col_layer, MAT_PAINT,
        b_p0, b_p1,
        r0=0.068, r1=0.064, segs=7,
        ao_lo=0.78, ao_hi=0.95, uv_mode="paint",
        flat_tint=safe_srgb_tint(0.64, 0.68, 0.74),
    )


# ---------------------------------------------------------------------------
# Main Hero Assembly — `pp_ski_rack_bench` (Pass 2 High-Detail Polish)
# ---------------------------------------------------------------------------


def build_ski_rack_bench(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # =======================================================================
    # ZONE 1 (LEFT, X = -2.14..-0.30 m): ROOFED ALPINE TRAIL-MAP KIOSK
    # =======================================================================
    k_post_xs = (-1.88, -0.56)
    k_cx = -1.22
    k_y = -0.04

    # 1a. Two chunky battered stone post footings buried solidly to Z = -0.80 m
    for idx, px in enumerate(k_post_xs):
        add_tapered_box(
            bm, uv_layer, col_layer, MAT_STONE,
            px, k_y, FOOT_Z0, 0.42,
            w0=0.40, d0=0.44, w1=0.30, d1=0.32,
            uv_scale=0.58, ao_lo=0.68, ao_hi=0.92,
        )
        add_box(
            bm, uv_layer, col_layer, MAT_STONE,
            px, k_y, 0.445,
            sx=0.35, sy=0.37, sz=0.07,
            uv_scale=0.60, ao_lo=0.84, ao_hi=0.98,
        )
        # Heavy chamfered larch main post (Z = 0.46 .. 2.08 m)
        add_chamfer_prism(
            bm, uv_layer, col_layer, MAT_WOOD,
            px, k_y, 0.46, 2.08,
            w0=0.15, d0=0.15, c0=0.020,
            w1=0.15, d1=0.15, c1=0.020,
            uv_scale=0.52, ao_lo=0.76, ao_hi=0.96,
            uv_mode="wood_z", wood_lane=idx * 2,
        )
        # Alpine eave crossbeam with classic notched sloped rafter-tail ends!
        eave_tie_yz = [
            (k_y - 0.72, 1.93),
            (k_y - 0.64, 1.90),
            (k_y + 0.64, 1.90),
            (k_y + 0.72, 1.93),
            (k_y + 0.72, 2.00),
            (k_y - 0.72, 2.00),
        ]
        add_extruded_poly_x(
            bm, uv_layer, col_layer, MAT_WOOD,
            eave_tie_yz, px - 0.06, px + 0.06,
            uv_scale=0.52, ao_lo=0.76, ao_hi=0.95,
            uv_mode="wood_y", wood_lane=idx + 1,
        )
        # 2 angled alpine knee braces per post supporting the overhanging eaves
        for sy_dir in (-1.0, 1.0):
            add_beam_between(
                bm, uv_layer, col_layer, MAT_WOOD,
                Vector((px, k_y + sy_dir * 0.05, 1.60)),
                Vector((px, k_y + sy_dir * 0.44, 1.93)),
                wx=0.085, wy=0.085,
                uv_mode="wood_z", ao_lo=0.76, ao_hi=0.94, wood_lane=3,
            )
        # Pass 2: Proud timber joinery trunnel pegs pinning post-to-crossbeam & lower brace joints
        add_box(
            bm, uv_layer, col_layer, MAT_WOOD,
            px, k_y, 1.95,
            sx=0.20, sy=0.036, sz=0.036,
            uv_scale=0.80, ao_lo=0.68, ao_hi=0.80,
            uv_mode="wood_x", wood_lane=2,
        )
        add_box(
            bm, uv_layer, col_layer, MAT_WOOD,
            px, k_y, 1.64,
            sx=0.195, sy=0.034, sz=0.034,
            uv_scale=0.80, ao_lo=0.68, ao_hi=0.80,
            uv_mode="wood_x", wood_lane=1,
        )

    # 1b. Framed Trail-Map Signboard (~1.24 m wide x 0.94 m tall, Z = 0.88..1.82 m)
    add_box(
        bm, uv_layer, col_layer, MAT_WOOD,
        k_cx, k_y + 0.015, 0.89,
        sx=1.32, sy=0.16, sz=0.10,
        uv_scale=0.50, ao_lo=0.78, ao_hi=0.97,
        uv_mode="wood_x", wood_lane=1,
    )
    add_box(
        bm, uv_layer, col_layer, MAT_WOOD,
        k_cx, k_y + 0.005, 1.80,
        sx=1.32, sy=0.13, sz=0.09,
        uv_scale=0.50, ao_lo=0.78, ao_hi=0.96,
        uv_mode="wood_x", wood_lane=2,
    )
    # Solid timber backing panel + rear cross-brace batten
    add_box(
        bm, uv_layer, col_layer, MAT_WOOD,
        k_cx, k_y - 0.015, 1.345,
        sx=1.22, sy=0.065, sz=0.84,
        uv_scale=0.52, ao_lo=0.76, ao_hi=0.95,
        uv_mode="wood_z", wood_lane=0,
    )
    add_box(
        bm, uv_layer, col_layer, MAT_WOOD,
        k_cx, k_y - 0.060, 1.345,
        sx=1.24, sy=0.045, sz=0.10,
        uv_scale=0.50, ao_lo=0.76, ao_hi=0.94,
        uv_mode="wood_x", wood_lane=3,
    )

    # Pass 2: Recessed Perimeter Timber Moulding Frame bordering the trail-map canvas
    map_y_back = k_y + 0.015
    map_y_face = k_y + 0.040
    # Top & bottom moulding strips
    for mz in (0.955, 1.735):
        add_box(
            bm, uv_layer, col_layer, MAT_WOOD,
            k_cx, map_y_face + 0.016, mz,
            sx=1.20, sy=0.042, sz=0.036,
            uv_scale=0.65, ao_lo=0.72, ao_hi=0.90,
            uv_mode="wood_x", wood_lane=0,
        )
    # Left & right vertical moulding stiles
    for mx in (k_cx - 0.585, k_cx + 0.585):
        add_box(
            bm, uv_layer, col_layer, MAT_WOOD,
            mx, map_y_face + 0.016, 1.345,
            sx=0.038, sy=0.042, sz=0.75,
            uv_scale=0.65, ao_lo=0.72, ao_hi=0.90,
            uv_mode="wood_z", wood_lane=1,
        )

    # Base snow-cream map canvas recessed crisply inside the moulding frame
    add_box(
        bm, uv_layer, col_layer, MAT_PAINT,
        k_cx, 0.5 * (map_y_back + map_y_face), 1.345,
        sx=1.15, sy=map_y_face - map_y_back, sz=0.76,
        uv_mode="paint", flat_tint=safe_srgb_tint(0.95, 0.94, 0.89),
    )
    # Top travel-poster red header banner strip on trail map
    add_box(
        bm, uv_layer, col_layer, MAT_RED,
        k_cx, map_y_face + 0.008, 1.655,
        sx=1.08, sy=0.018, sz=0.095,
        uv_mode="red_panel", ao_lo=0.88, ao_hi=0.99,
    )
    # Glacier-blue alpine sky / summit tarn colour band
    add_box(
        bm, uv_layer, col_layer, MAT_PAINT,
        k_cx, map_y_face + 0.005, 1.495,
        sx=1.08, sy=0.012, sz=0.20,
        uv_mode="paint", flat_tint=safe_srgb_tint(0.60, 0.83, 0.96),
    )
    # Alpine meadow green valley band along bottom of trail map
    add_box(
        bm, uv_layer, col_layer, MAT_PAINT,
        k_cx, map_y_face + 0.006, 1.09,
        sx=1.08, sy=0.014, sz=0.21,
        uv_mode="paint", flat_tint=safe_srgb_tint(0.61, 0.84, 0.63),
    )
    # Stylized graphic twin mountain peaks (granite slopes + snow cap!)
    add_extruded_poly_y(
        bm, uv_layer, col_layer, MAT_PAINT,
        [(-1.70, 1.18), (-1.04, 1.18), (-1.38, 1.56)],
        y0=map_y_face + 0.004, y1=map_y_face + 0.019,
        uv_mode="paint", flat_tint=safe_srgb_tint(0.70, 0.75, 0.81),
    )
    add_extruded_poly_y(
        bm, uv_layer, col_layer, MAT_PAINT,
        [(-1.49, 1.43), (-1.27, 1.43), (-1.38, 1.56)],
        y0=map_y_face + 0.014, y1=map_y_face + 0.025,
        uv_mode="paint", flat_tint=safe_srgb_tint(0.96, 0.98, 0.99),
    )
    add_extruded_poly_y(
        bm, uv_layer, col_layer, MAT_PAINT,
        [(-1.24, 1.18), (-0.72, 1.18), (-0.96, 1.49)],
        y0=map_y_face + 0.004, y1=map_y_face + 0.018,
        uv_mode="paint", flat_tint=safe_srgb_tint(0.66, 0.72, 0.79),
    )
    # Bold red ski-pass zig-zag route line across the map face
    route_segs = [
        ((-1.60, 1.07), (-1.30, 1.24), 0.023),
        ((-1.30, 1.24), (-1.06, 1.32), 0.026),
        ((-1.06, 1.32), (-0.82, 1.14), 0.023),
    ]
    for (ax0, az0), (ax1, az1), y_off in route_segs:
        dx, dz = ax1 - ax0, az1 - az0
        seg_len = math.hypot(dx, dz)
        ang = math.atan2(dz, dx)
        add_box(
            bm, uv_layer, col_layer, MAT_RED,
            0.5 * (ax0 + ax1), map_y_face + y_off, 0.5 * (az0 + az1),
            sx=seg_len + 0.025, sy=0.015, sz=0.032,
            rot_y=-ang,
            uv_mode="red_panel", ao_lo=0.90, ao_hi=0.99,
        )
    # Pass 2: Crisp Summit Marker Pin crowning the tallest map peak (-1.38, 1.56)
    add_box(
        bm, uv_layer, col_layer, MAT_RED,
        -1.38, map_y_face + 0.028, 1.555,
        sx=0.044, sy=0.020, sz=0.044,
        rot_y=math.radians(45.0),
        uv_mode="red_panel", ao_lo=0.92, ao_hi=0.99,
    )
    # Pass 2: Subtle Graphic Compass Rose in upper-right map sky (-0.81, 1.51)
    add_box(
        bm, uv_layer, col_layer, MAT_RED,
        -0.81, map_y_face + 0.020, 1.515,
        sx=0.020, sy=0.014, sz=0.095,
        uv_mode="red_panel", ao_lo=0.90, ao_hi=0.99,
    )
    add_box(
        bm, uv_layer, col_layer, MAT_PAINT,
        -0.81, map_y_face + 0.017, 1.515,
        sx=0.088, sy=0.012, sz=0.018,
        uv_mode="paint", flat_tint=safe_srgb_tint(0.62, 0.66, 0.72),
    )
    # Pass 2: Elevation Legend Ticks along the left margin of the trail map
    for tick_z, tick_w in ((1.52, 0.085), (1.38, 0.068), (1.24, 0.085)):
        add_box(
            bm, uv_layer, col_layer, MAT_PAINT,
            -1.69, map_y_face + 0.020, tick_z,
            sx=tick_w, sy=0.012, sz=0.018,
            uv_mode="paint", flat_tint=safe_srgb_tint(0.62, 0.66, 0.72),
        )

    # 1c. Steep Mini Pitched Alpine Roof Hood + Notched Rafter Tails + Sculpted Snow Drift!
    roof_x0, roof_x1 = -2.14, -0.30
    eave_hy = 0.84
    z_eave_bot = 1.87
    z_eave_top = 1.96
    z_ridge_bot = 2.34
    z_ridge_top = 2.43

    # Single unified 6-vertex chevron roof slab -> 0 internal ridge seams!
    roof_chevron_yz = [
        (k_y - eave_hy, z_eave_bot),
        (k_y, z_ridge_bot),
        (k_y + eave_hy, z_eave_bot),
        (k_y + eave_hy, z_eave_top),
        (k_y, z_ridge_top),
        (k_y - eave_hy, z_eave_top),
    ]
    add_extruded_poly_x(
        bm, uv_layer, col_layer, MAT_ROOF,
        roof_chevron_yz, roof_x0, roof_x1,
        uv_mode="roof_x", ao_lo=0.78, ao_hi=0.99,
    )
    # Pass 2: Sculpted matte alpine snow-drift cushion draping across the roof ridge & slopes!
    add_snow_drift_cap(
        bm, uv_layer, col_layer,
        x0=roof_x0 + 0.01, x1=roof_x1 - 0.01,
        k_y=k_y, eave_hy=eave_hy,
        z_eave_top=z_eave_top, z_ridge_top=z_ridge_top,
    )
    # Warm timber ridge cap beam peeking proudly out at both gable ends
    add_box(
        bm, uv_layer, col_layer, MAT_WOOD,
        k_cx, k_y, 2.422,
        sx=(roof_x1 - roof_x0) + 0.08, sy=0.13, sz=0.064,
        uv_scale=0.50, ao_lo=0.86, ao_hi=0.99,
        uv_mode="wood_x", wood_lane=0,
    )
    # Pass 2: 3 Exposed Notched Rafters running beneath the roof soffit (visible under eaves!)
    rafter_yz = [
        (k_y - eave_hy + 0.04, z_eave_bot - 0.045),
        (k_y,                  z_ridge_bot - 0.070),
        (k_y + eave_hy - 0.04, z_eave_bot - 0.045),
        (k_y + eave_hy - 0.02, z_eave_bot + 0.010),
        (k_y,                  z_ridge_bot + 0.010),
        (k_y - eave_hy + 0.02, z_eave_bot + 0.010),
    ]
    for raf_x in (-1.56, -1.22, -0.88):
        add_extruded_poly_x(
            bm, uv_layer, col_layer, MAT_WOOD,
            rafter_yz, raf_x - 0.034, raf_x + 0.034,
            uv_scale=0.55, ao_lo=0.74, ao_hi=0.92,
            uv_mode="wood_y", wood_lane=2,
        )
    # Recessed open-eave timber gable infill panels tucked neatly inside the posts
    gable_yz = [
        (k_y - 0.56, 1.96),
        (k_y + 0.56, 1.96),
        (k_y, 2.33),
    ]
    for gx in k_post_xs:
        add_extruded_poly_x(
            bm, uv_layer, col_layer, MAT_WOOD,
            gable_yz, gx - 0.045, gx + 0.045,
            uv_mode="wood_y", ao_lo=0.78, ao_hi=0.95, wood_lane=2,
        )
    # Exposed larch purlin ridge beam running beneath the gable peak & past the posts
    add_box(
        bm, uv_layer, col_layer, MAT_WOOD,
        k_cx, k_y, 2.26,
        sx=1.80, sy=0.11, sz=0.11,
        uv_scale=0.52, ao_lo=0.76, ao_hi=0.94,
        uv_mode="wood_x", wood_lane=1,
    )

    # =======================================================================
    # ZONE 2 (CENTER, X = -0.22..+1.16 m): HEAVY LARCH REFUGE BENCH
    # =======================================================================
    bench_x0, bench_x1 = -0.22, 1.16
    bench_cx = 0.5 * (bench_x0 + bench_x1)
    trestle_xs = (0.02, 0.92)
    bench_y = 0.16

    for t_idx, tx in enumerate(trestle_xs):
        add_tapered_box(
            bm, uv_layer, col_layer, MAT_STONE,
            tx, bench_y, FOOT_Z0, 0.25,
            w0=0.30, d0=0.68, w1=0.22, d1=0.58,
            uv_scale=0.60, ao_lo=0.68, ao_hi=0.93,
        )
        add_box(
            bm, uv_layer, col_layer, MAT_STONE,
            tx, bench_y, 0.265,
            sx=0.25, sy=0.61, sz=0.055,
            uv_scale=0.60, ao_lo=0.84, ao_hi=0.98,
        )
        add_box(
            bm, uv_layer, col_layer, MAT_WOOD,
            tx, bench_y + 0.01, 0.37,
            sx=0.14, sy=0.56, sz=0.16,
            uv_scale=0.52, ao_lo=0.76, ao_hi=0.95,
            uv_mode="wood_y", wood_lane=t_idx * 2,
        )
        add_beam_between(
            bm, uv_layer, col_layer, MAT_WOOD,
            Vector((tx, bench_y - 0.19, 0.28)),
            Vector((tx, bench_y - 0.37, 0.96)),
            wx=0.11, wy=0.10,
            uv_mode="wood_z", ao_lo=0.76, ao_hi=0.96, wood_lane=t_idx + 1,
        )
        # Pass 2: Wedged wooden through-tenon locking peg pinning the bench stretcher mortise!
        peg_x = tx - 0.105 if t_idx == 0 else tx + 0.105
        add_box(
            bm, uv_layer, col_layer, MAT_WOOD,
            peg_x, bench_y + 0.02, 0.34,
            sx=0.032, sy=0.038, sz=0.175,
            rot_y=math.radians(8.0 if t_idx == 0 else -8.0),
            uv_scale=0.80, ao_lo=0.68, ao_hi=0.82,
            uv_mode="wood_z", wood_lane=2,
        )

    # Sturdy horizontal larch stretcher beam tying the two bench trestles together
    add_box(
        bm, uv_layer, col_layer, MAT_WOOD,
        bench_cx, bench_y + 0.02, 0.34,
        sx=1.22, sy=0.10, sz=0.11,
        uv_scale=0.52, ao_lo=0.75, ao_hi=0.93,
        uv_mode="wood_x", wood_lane=3,
    )

    # 3 thick chamfered larch seat planks
    seat_tilt = math.radians(3.0)
    for s_idx, (dy, dz) in enumerate(((0.195, 0.008), (0.015, 0.000), (-0.165, -0.009))):
        add_chamfer_plank_x(
            bm, uv_layer, col_layer, MAT_WOOD,
            bench_x0, bench_x1,
            cy=bench_y + dy, cz=0.475 + dz,
            depth_y=0.155, thick_z=0.064, chamfer=0.014,
            rot_x=seat_tilt,
            ao_lo=0.82, ao_hi=0.99, wood_lane=(s_idx + 1) % 4,
        )

    # 2 bold angled chamfered larch backrest planks
    back_tilt = math.radians(15.0)
    for b_idx, (by_off, bz) in enumerate(((-0.265, 0.70), (-0.312, 0.89))):
        add_chamfer_plank_x(
            bm, uv_layer, col_layer, MAT_WOOD,
            bench_x0, bench_x1,
            cy=bench_y + by_off, cz=bz,
            depth_y=0.056, thick_z=0.155, chamfer=0.012,
            rot_x=back_tilt,
            ao_lo=0.82, ao_hi=0.99, wood_lane=(b_idx * 2) % 4,
        )

    # =======================================================================
    # ZONE 3 (RIGHT, X = +1.26..+2.28 m): TIMBER SKI RACK WITH RETRO SKIS & POLES
    # =======================================================================
    rack_xs = (1.28, 2.16)
    rack_cx = 0.5 * (rack_xs[0] + rack_xs[1])
    rack_y_back = -0.52
    rack_y_front = 0.38
    rack_y_apex = -0.08
    rack_z_apex = 1.18

    # 3a. Two buried stone sill footings (Z = -0.80 .. +0.14 m) + A-frame timber standards
    for r_idx, rx in enumerate(rack_xs):
        add_tapered_box(
            bm, uv_layer, col_layer, MAT_STONE,
            rx, 0.5 * (rack_y_back + rack_y_front), FOOT_Z0, 0.14,
            w0=0.26, d0=1.06, w1=0.20, d1=0.98,
            uv_scale=0.60, ao_lo=0.68, ao_hi=0.92,
        )
        add_beam_between(
            bm, uv_layer, col_layer, MAT_WOOD,
            Vector((rx, rack_y_front, 0.11)),
            Vector((rx, rack_y_apex + 0.02, rack_z_apex)),
            wx=0.100, wy=0.100,
            uv_mode="wood_z", ao_lo=0.78, ao_hi=0.97, wood_lane=r_idx,
        )
        add_beam_between(
            bm, uv_layer, col_layer, MAT_WOOD,
            Vector((rx, rack_y_back, 0.11)),
            Vector((rx, rack_y_apex - 0.02, rack_z_apex)),
            wx=0.100, wy=0.100,
            uv_mode="wood_z", ao_lo=0.74, ao_hi=0.94, wood_lane=r_idx + 2,
        )
        add_box(
            bm, uv_layer, col_layer, MAT_WOOD,
            rx, -0.07, 0.56,
            sx=0.095, sy=0.60, sz=0.09,
            uv_scale=0.55, ao_lo=0.76, ao_hi=0.94,
            uv_mode="wood_y", wood_lane=2,
        )
        # Pass 2: Timber joinery apex dowel pinning the A-frame saddle rail
        add_box(
            bm, uv_layer, col_layer, MAT_WOOD,
            rx, rack_y_apex + 0.01, 1.12,
            sx=0.145, sy=0.036, sz=0.036,
            uv_scale=0.80, ao_lo=0.68, ao_hi=0.80,
            uv_mode="wood_x", wood_lane=1,
        )

    # Pass 2: Heavy timber ski-tail tread plank spanning between the two stone sills
    # so ski tails & ski pole tips seat solidly even on a steep 35 deg downhill slope!
    add_box(
        bm, uv_layer, col_layer, MAT_WOOD,
        rack_cx, 0.25, 0.09,
        sx=1.08, sy=0.36, sz=0.07,
        uv_scale=0.52, ao_lo=0.76, ao_hi=0.94,
        uv_mode="wood_x", wood_lane=2,
    )
    # Upper horizontal ski-rest saddle rail
    add_box(
        bm, uv_layer, col_layer, MAT_WOOD,
        rack_cx, rack_y_apex + 0.04, 1.12,
        sx=1.08, sy=0.13, sz=0.11,
        uv_scale=0.52, ao_lo=0.82, ao_hi=0.98,
        uv_mode="wood_x", wood_lane=0,
    )
    # Lower front ski heel-stop timber rail
    add_box(
        bm, uv_layer, col_layer, MAT_WOOD,
        rack_cx, rack_y_front + 0.01, 0.17,
        sx=1.04, sy=0.12, sz=0.10,
        uv_scale=0.52, ao_lo=0.78, ao_hi=0.95,
        uv_mode="wood_x", wood_lane=1,
    )
    # Rear cross-brace rail
    add_box(
        bm, uv_layer, col_layer, MAT_WOOD,
        rack_cx, rack_y_back + 0.16, 0.56,
        sx=1.00, sy=0.09, sz=0.09,
        uv_scale=0.52, ao_lo=0.75, ao_hi=0.92,
        uv_mode="wood_x", wood_lane=3,
    )

    # 3b. FOUR DISTINCT PAIRS OF COLORFUL CHUNKY RETRO MATTE SKIS (8 skis total!)
    # Resting tails solidly on the timber tread plank (Z = 0.115 m) so ZERO float on 35 deg slopes!
    cream_tint = safe_srgb_tint(0.96, 0.95, 0.89)
    ski_pairs = [
        # (pair_center_x, mat_idx, stripe_mat, stripe_tint, uv_mode, length_m, lean_deg, yaw_deg)
        (1.42, MAT_RED,    MAT_PAINT,  cream_tint, "ski_red", 1.84, 11.4,  3.0),  # Red + cream stripe
        (1.62, MAT_BLUE,   MAT_YELLOW, None,       "paint",   1.73, 14.0, -2.0),  # Blue + yellow stripe
        (1.82, MAT_YELLOW, MAT_RED,    None,       "paint",   1.80, 12.0,  2.2),  # Yellow + red stripe
        (2.02, MAT_GREEN,  MAT_PAINT,  cream_tint, "paint",   1.66, 14.5, -2.8),  # Green + cream stripe
    ]
    for p_cx, s_mat, st_mat, st_tint, s_uv, s_len, s_lean, s_yaw in ski_pairs:
        for side_i, (dx, dc, dl) in enumerate(((-0.036, -1.2, 0.015), (0.036, 1.2, -0.010))):
            add_retro_ski(
                bm, uv_layer, col_layer, s_mat, st_mat, st_tint,
                base_x=p_cx + dx,
                base_y=0.255 + (0.014 if side_i else 0.0),
                base_z=0.115,
                length=s_len + dl,
                lean_back_deg=s_lean,
                cant_x_deg=dc,
                yaw_deg=s_yaw,
                uv_mode=s_uv,
                ao_lo=0.82,
                ao_hi=0.99,
            )

    # 3c. Leaning Ski Poles with Grips, Wrist Loops, and Round Snow Baskets
    # Tips planted cleanly onto the timber tread plank / stone sill cap (Z = 0.115 m)!
    pole_specs = [
        (Vector((2.20, 0.34, 0.115)), Vector((2.13, -0.02, 1.34)), MAT_RED,  Vector((1.0, 0.5, 0.0))),
        (Vector((2.24, 0.22, 0.115)), Vector((2.18, -0.09, 1.29)), MAT_RED,  Vector((1.0, 0.3, 0.0))),
        (Vector((1.34, 0.36, 0.115)), Vector((1.29,  0.00, 1.32)), MAT_BLUE, Vector((-0.6, 0.8, 0.0))),
    ]
    for p_tip, p_grip, g_mat, l_dir in pole_specs:
        add_ski_pole(bm, uv_layer, col_layer, p_tip, p_grip, g_mat, l_dir)

    # =======================================================================
    # Finalize Mesh: Smooth Shading + Selective 44 deg EDGE_SPLIT Creases
    # =======================================================================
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
    mod.split_angle = math.radians(44.0)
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

    # Canonicalize & deduplicate images[] URIs to ../textures/<shared>.png
    dedup_images: list[dict] = []
    uri_to_new_idx: dict[str, int] = {}
    old_to_new_idx: dict[int, int] = {}

    for old_i, img in enumerate(doc.get("images", [])):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        chosen = None
        for fname in TEX_FILES.values():
            stem = os.path.splitext(fname)[0].lower()
            if stem in raw:
                chosen = fname
                break
        assert chosen is not None, f"Could not match texture URI for image: {img}"
        canon_uri = f"../textures/{chosen}"
        if canon_uri not in uri_to_new_idx:
            uri_to_new_idx[canon_uri] = len(dedup_images)
            dedup_images.append({"name": chosen, "uri": canon_uri})
        old_to_new_idx[old_i] = uri_to_new_idx[canon_uri]

    doc["images"] = dedup_images
    for tex in doc.get("textures", []):
        if "source" in tex and tex["source"] in old_to_new_idx:
            tex["source"] = old_to_new_idx[tex["source"]]

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    def_by_name = {name: (tkey, thex) for name, tkey, thex in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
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

    expected_uris = {f"../textures/{fname}" for fname in TEX_FILES.values()}
    seen_uris = []
    for img in doc.get("images", []):
        uri = img.get("uri", "")
        assert uri in expected_uris, f"Unexpected image URI: {uri}"
        disk = os.path.normpath(os.path.join(os.path.dirname(path), uri))
        assert os.path.isfile(disk), f"Missing texture on disk: {disk}"
        seen_uris.append(uri)
    assert len(seen_uris) == len(set(seen_uris)), f"Duplicate image URIs: {seen_uris}"
    assert set(seen_uris) == expected_uris, f"Expected all 5 shared textures, got: {seen_uris}"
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
            tcnt = len(idx) // 3
            total_tris += tcnt
            surfaces.append((doc["materials"][prim["material"]]["name"], tcnt))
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
    open_shells = 0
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
        else:
            open_shells += 1

    assert open_shells == 0, f"OPEN SHELLS FOUND: {open_shells}"
    assert inverted_shells == 0, f"INVERTED CLOSED SHELLS: {inverted_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 below floor: {min_c0:.4f}"
    assert abs(mn[1] - FOOT_Z0) < 1e-3, f"Expected buried depth {FOOT_Z0:.3f} m, got {mn[1]:.4f}"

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
        "normal_mismatches": normal_mismatches,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "surfaces": surfaces,
        "textures": sorted(seen_uris),
    }


# ---------------------------------------------------------------------------
# Final 4-Panel Cycles Preview (24 samples, 640x400 -> 1280x800)
#   Top-Left:     Front-Left 3/4 (+Y front, full hero composition)
#   Top-Right:    Hero Close-Up of Skis, Bindings, Poles & Trail-Map Signboard
#   Bottom-Left:  Rear 3/4 (-Y rear carpentry, snow drift, rafter tails, A-frame)
#   Bottom-Right: 35-degree Snowy Slope Grounding Check (zero floating edges!)
# ---------------------------------------------------------------------------


def _make_flat_mat(
    name: str,
    rgba_lin: tuple[float, float, float, float],
    alpha: float = 1.0,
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
    world = scene.world or bpy.data.worlds.new("AlpineTerraceFinalWorld")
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

    sun_d = bpy.data.lights.new("AlpineSun", type="SUN")
    sun_d.energy = 3.1
    sun_d.color = (1.0, 0.96, 0.89)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("AlpineSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = Vector((-0.45, -0.62, -0.64)).normalized().to_track_quat("-Z", "Y").to_euler()

    fill_d = bpy.data.lights.new("AlpineFill", type="SUN")
    fill_d.energy = 1.05
    fill_d.color = (0.74, 0.86, 1.0)
    fill_o = bpy.data.objects.new("AlpineFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = Vector((0.58, 0.55, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()


def _render_panel(scene, cam_o, loc, target, lens, res_x, res_y, out_path):
    cam_o.location = Vector(loc)
    fwd = (Vector(target) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam_o.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam_o.data.lens = lens
    cam_o.data.clip_start = 0.1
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

    # Flat alpine snow-dusted terrace ground at Z = 0.0 for Panels 1-3
    bpy.ops.mesh.primitive_plane_add(size=50.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_terrace_ground"
    ground.data.materials.append(_make_flat_mat("_TerraceSnowMat", hex_lin_rgba(0xD8E2EC), alpha=1.0))

    # 35-degree snowy mountain slope block for Panel 4 (top face passes cleanly through (0,0,0)
    # pitching 35 deg downhill toward +Y so all 6 stone piers visibly bury with zero floating!)
    slope_rad = math.radians(-35.0)
    n_slope = Matrix.Rotation(slope_rad, 3, "X") @ Vector((0.0, 0.0, 1.0))
    slope_thick = 2.4
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=-n_slope * (slope_thick * 0.5))
    slope_obj = bpy.context.active_object
    slope_obj.name = "_preview_35deg_snow_slope"
    slope_obj.scale = (26.0, 18.0, slope_thick)
    slope_obj.rotation_euler = (slope_rad, 0.0, 0.0)
    slope_obj.data.materials.append(_make_flat_mat("_SlopeSnowMat", hex_lin_rgba(0xDCE6F0), alpha=1.0))
    slope_obj.hide_render = True

    # Subtle matte granite slope-skirt backdrop stripe at lower hillside so slope angle reads crisply
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=-n_slope * (slope_thick * 0.5) + Vector((0.0, 0.0, -0.002)))
    slope_line = bpy.context.active_object
    slope_line.name = "_preview_slope_ref_line"
    slope_line.scale = (5.4, 0.05, 0.025)
    slope_line.location = Vector((0.0, 1.35, -1.35 * math.tan(math.radians(35.0)) + 0.01))
    slope_line.rotation_euler = (slope_rad, 0.0, 0.0)
    slope_line.data.materials.append(_make_flat_mat("_SlopeRefBar", hex_lin_rgba(0x5288A8), alpha=1.0))
    slope_line.hide_render = True

    cam_d = bpy.data.cameras.new("FinalCam")
    cam_o = bpy.data.objects.new("FinalCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_final_{ASSET_ID}_{i}.png") for i in range(4)]

    # Panel 1 (Top-Left): Front-Left 3/4 (+Y front hero view)
    ground.hide_render = False
    slope_obj.hide_render = True
    slope_line.hide_render = True
    _render_panel(scene, cam_o, (-3.5, 5.4, 2.25), (0.0, 0.0, 1.18), 38.0, pw, ph, tmp[0])

    # Panel 2 (Top-Right): Close-Up of Skis, Bindings, Stripes, Poles & Trail-Map Signboard
    _render_panel(scene, cam_o, (2.75, 4.10, 1.48), (0.38, 0.0, 1.18), 36.0, pw, ph, tmp[1])

    # Panel 3 (Bottom-Left): Rear 3/4 (+X, -Y looking at back carpentry, snow drift & A-frame)
    _render_panel(scene, cam_o, (3.8, -5.4, 2.35), (0.0, 0.0, 1.18), 38.0, pw, ph, tmp[2])

    # Panel 4 (Bottom-Right): 35-degree Snowy Slope Grounding Check (side-front 3/4 clearly
    # displaying the 35 deg downhill pitch & every stone pier solidly buried with zero float!)
    ground.hide_render = True
    slope_obj.hide_render = False
    slope_line.hide_render = False
    _render_panel(scene, cam_o, (-4.3, 4.4, 1.45), (0.0, 0.0, 0.95), 36.0, pw, ph, tmp[3])

    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    _stitch_2x2(tmp, out_path)
    for p in tmp:
        if os.path.isfile(p):
            os.remove(p)

    for helper in (ground, slope_obj, slope_line, cam_o):
        bpy.data.objects.remove(helper, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = make_materials()
    obj = build_ski_rack_bench(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj) if "--no-render" not in sys.argv else "(skipped)"

    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} Pass 2 Final Polish Summary ===")
    print(f"glTF:             {gltf_path}")
    print(f"Preview:          {preview_path}")
    print(f"Textures ({len(stats['textures'])}):     {', '.join(stats['textures'])}")
    print(f"Triangles:        {stats['tris']} ({', '.join(f'{m}:{t}' for m, t in stats['surfaces'])})")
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
        f"normal_mismatches={stats['normal_mismatches']})"
    )
    print(
        f"COLOR_0 linear:   min={stats['min_color0_lin']:.4f} "
        f"max={stats['max_color0_lin']:.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
