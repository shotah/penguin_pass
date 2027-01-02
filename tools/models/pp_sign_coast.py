# SPDX-License-Identifier: CC0-1.0
"""Coastal Boardwalk & Harbour Signboard (`pp_sign_coast`).

Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/blender-assets.md`, `docs/signs.md` Section 4).

Structural contract (Blender Z-up, 1 unit = 1 m; glTF Y-up export):
- Orientation:
  - Front blank signboard face points along glTF `+Z` (Blender `-Y`), normal `(0, 0, +1)` in glTF.
  - Back blank signboard face points along glTF `-Z` (Blender `+Y`), normal `(0, 0, -1)` in glTF.
- Exact blank text zone (both faces completely flat, clean, unobstructed):
  - `board_width_m = 1.80 m` (`X in [-0.90, +0.90]`)
  - `board_height_m = 0.80 m` (`glTF Y in [1.40, 2.20]`, centered at `center_y_m = 1.80 m`)
  - Physical front board surface at `glTF Z = +0.042 m` (Blender `Y = -0.042 m`)
  - Physical back board surface at `glTF Z = -0.042 m` (Blender `Y = +0.042 m`)
  - Shaded `Label3D` mount planes (+0.015 m proud clearance):
    `front_face_z_m = +0.057 m`, `back_face_z_m = -0.057 m`.
- Grounding:
  - Ground contact at `glTF Y = 0.0 m` (Blender `Z = 0.0 m`).
  - Solid closed buried pier pilings + coastal seawall granite cobble collars extend
    down to `glTF Y = -0.90 m` (`origin_at_base: false`, `lift_m: 0.0`).
- Clearance:
  - Total footprint radius strictly `<= 1.20 m` so the sign fits on the shoulder at
    `road_m = 4.5 m` without encroaching on the carriageway.
- Shared textures loaded READ-ONLY from `godot/assets/penguin-pass/textures/`
  (never creates or overwrites PNGs):
  - `wood_coast_hull.png`      (pale salt-bleached cream/driftwood blank plank board face)
  - `paint_hull_coastal.png`   (weathered coastal slate-blue outer frame trim)
  - `wood_harbour_timber.png`  (twin sturdy weathered harbour pier piling posts & caps)
  - `wood_coast_weathered.png` (chunky nautical hemp rope collars & driftwood drip cap)
  - `stone_coast_seawall.png`  (coastal seawall granite cobble base collars & buried footings)
  - `quay_wall_iron.png`       (forged-iron strap brackets, bolt bosses, knee braces & cap hoops)
- Every closed shell is wound outward directly (never calls global
  `bmesh.ops.recalc_face_normals`), verified programmatically for 0 inverted
  closed shells on the exported glTF, smooth shading with selective sharp creases
  (`EDGE_SPLIT`), linear `COLOR_0 >= 0.27`, zero `COLOR_1`, `OPAQUE`,
  `doubleSided: false`, matte roughness (`0.88..0.95`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_sign_coast.py"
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

ASSET_ID = "pp_sign_coast"

# Exact sign contract constants (Blender Z = glTF Y; Blender -Y = glTF +Z)
BURIED_Z0 = -0.900
BOARD_CENTER_Z = 1.800
TEXT_ZONE_W = 1.800
TEXT_ZONE_H = 0.800
TEXT_X_MIN = -TEXT_ZONE_W * 0.5  # -0.900
TEXT_X_MAX = +TEXT_ZONE_W * 0.5  # +0.900
TEXT_Z_MIN = BOARD_CENTER_Z - TEXT_ZONE_H * 0.5  # 1.400
TEXT_Z_MAX = BOARD_CENTER_Z + TEXT_ZONE_H * 0.5  # 2.200

BOARD_HALF_T = 0.042  # Front face glTF +Z = +0.042, back face glTF -Z = -0.042
LABEL_PROUD_M = 0.015
FRONT_LABEL_Z_GLTF = BOARD_HALF_T + LABEL_PROUD_M  # +0.057 m
BACK_LABEL_Z_GLTF = -(BOARD_HALF_T + LABEL_PROUD_M)  # -0.057 m

POST_X = 1.032
POST_TOP_Z = 2.745
BOARD_PANEL_HALF_W = 0.942  # Extends 4.2 cm past +-0.900 text zone into side stiles
BOARD_PANEL_Z0 = 1.375      # 2.5 cm below 1.400 text zone into bottom rail
BOARD_PANEL_Z1_EDGE = 2.218 # 1.8 cm above 2.200 text zone at outer edge
BOARD_ARCH_LIFT = 0.132     # Gentle coastal arch crest -> Z = 2.350 at X = 0

# Shared canonical textures (LOAD READ-ONLY — never create or overwrite)
TEX_FILES = {
    "plank": "wood_coast_hull.png",
    "trim": "paint_hull_coastal.png",
    "piling": "wood_harbour_timber.png",
    "rope": "wood_coast_weathered.png",
    "stone": "stone_coast_seawall.png",
    "iron": "quay_wall_iron.png",
}

# Material definitions: (name, tex_key, roughness, optional sRGB tint hex or None)
MATERIAL_DEFS = [
    ("SignCoastPlank", "plank", 0.92, 0xFFFBF2),   # pale salt-bleached cream plank (~0.76 sRGB lum)
    ("SignCoastTrim", "trim", 0.90, None),         # weathered coastal slate-blue painted hull trim
    ("SignPierTimber", "piling", 0.92, None),      # sturdy weathered harbour pier timber
    ("SignRopeHemp", "rope", 0.95, 0xF7EEDB),      # chunky sandy-hemp nautical rope & driftwood cap
    ("SignSeawallStone", "stone", 0.94, None),     # coastal seawall granite cobble collars
    ("SignHarbourIron", "iron", 0.88, None),       # forged maritime iron strap brackets & bolts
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
    salt: float = 0.0,
) -> tuple[float, float, float, float]:
    """Smooth sRGB vertex colour kept >= 0.64 so exported linear COLOR_0 stays >= 0.36."""
    v = max(0.64, min(0.99, v))
    return (
        clamp01(v - cool * 0.030 + warm * 0.022 + salt * 0.014),
        clamp01(v - cool * 0.010 + warm * 0.010 + salt * 0.014),
        clamp01(v + cool * 0.034 - warm * 0.016 + salt * 0.010),
        1.0,
    )


def arch_z(x: float, base_z: float = BOARD_PANEL_Z1_EDGE, half_w: float = BOARD_PANEL_HALF_W, lift: float = BOARD_ARCH_LIFT) -> float:
    """Smooth shallow coastal arch profile peaking at X = 0."""
    t = clamp01(abs(x) / max(1e-4, half_w))
    return base_z + lift * (1.0 - t * t)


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

    for i, (mname, tkey, rough, tint_hex) in enumerate(MATERIAL_DEFS):
        mat = bpy.data.materials.new(mname)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = rough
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
    even_board: bool = False,
) -> tuple[float, float, float, float]:
    span = max(0.05, z_hi - z_lo)
    t_z = clamp01((p.z - z_lo) / span)
    if even_board:
        # Clean, even, bright salt-bleached board surface so deep harbour navy ink pops cleanly
        shade = ao_lo + (ao_hi - ao_lo) * (0.45 + 0.55 * t_z)
        return ao_col(shade, cool=0.05, warm=0.18, salt=0.35)

    base_ao = ao_lo + (ao_hi - ao_lo) * (0.30 + 0.70 * t_z)
    up_lift = 0.042 * max(0.0, n.z)
    down_drop = 0.075 * max(0.0, -n.z)
    # Front faces Blender -Y (glTF +Z); give subtle balanced coastal breeze light on both sides
    face_lift = 0.020 * max(0.0, -n.y) + 0.012 * max(0.0, n.y)
    cool = 0.42 * max(0.0, -n.z) + 0.30 * (1.0 - t_z)
    warm = 0.48 * max(0.0, n.z) + 0.25 * max(0.0, -n.y)
    salt = 0.0
    if weather_base and -0.05 <= p.z <= 0.45:
        t_w = 1.0 - clamp01((p.z + 0.05) / 0.50)
        cool += 0.35 * t_w
        base_ao -= 0.05 * t_w
    elif p.z > 2.20:
        salt = 0.30 * clamp01((p.z - 2.20) / 0.55)
    shade = base_ao + up_lift + face_lift - down_drop
    if p.z < 0.0:
        buried_t = clamp01(-p.z / abs(BURIED_Z0))
        shade = max(0.66, shade - 0.06 * buried_t)
        cool += 0.38 * buried_t
    return ao_col(shade, cool=clamp01(cool), warm=clamp01(warm), salt=clamp01(salt))


def _tag_shell(
    faces: list[bmesh.types.BMFace],
    uv_layer,
    col_layer,
    mat_idx: int,
    uv_scale: float = 0.65,
    ao_lo: float = 0.76,
    ao_hi: float = 0.98,
    z_lo: float = BURIED_Z0,
    z_hi: float = POST_TOP_Z,
    uv_mode: str = "world",
    uv_origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
    weather_base: bool = False,
    even_board: bool = False,
    smooth: bool = True,
) -> None:
    _ensure_shell_outward(faces)
    ox, oy, oz = uv_origin
    for f in faces:
        f.material_index = mat_idx
        f.smooth = smooth
        f.normal_update()
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            p = loop.vert.co
            if uv_mode == "board_plank":
                # Map ~3 wide horizontal salt-bleached planks across the board height
                # (2 subtle seams so title & subtitle sit cleanly on wide planks)
                u = (p.x - ox) * 0.42 + 0.50
                v = (p.z - BOARD_PANEL_Z0) * 0.34 + 0.045
            elif uv_mode == "piling_cyl":
                # Keep piling U cleanly inside one knotty wood-grain lane of wood_harbour_timber.png
                # (6 vertical lanes -> avoid dark plank seam lines striping the round log & dome cap!)
                ang = math.atan2(p.y - oy, p.x - ox)
                lane = 1 if ox >= 0.0 else 3
                u0 = lane / 6.0 + 0.022
                u1 = (lane + 1) / 6.0 - 0.022
                # Smooth triangle wave in [0, 1] around the circumference (seamless at -pi/+pi)
                t_cyl = abs(ang) / math.pi
                if az >= 0.72:
                    # Dome cap top: planar radial grain inside same lane so no beach-ball seam pinch
                    u = u0 + clamp01(0.5 + (p.x - ox) * 3.5) * (u1 - u0)
                    v = 0.5 + (p.y - oy) * 2.2
                else:
                    u = u0 + t_cyl * (u1 - u0)
                    v = (p.z - oz) * uv_scale + 0.25
            elif uv_mode == "horiz_x":
                # Horizontal grain running along X (top/bottom rails & drip cap)
                u = (p.z + p.y) * 1.45 + 0.50
                v = p.x * uv_scale + 0.50
            elif uv_mode == "vert_z":
                # Vertical grain running along Z (stiles)
                u = (p.x + p.y) * 1.45 + 0.50
                v = p.z * uv_scale + 0.25
            else:
                if az >= ax and az >= ay:
                    u, v = p.x * uv_scale + 0.5, p.y * uv_scale + 0.5
                elif ax >= ay:
                    u, v = p.y * uv_scale + 0.5, p.z * uv_scale + 0.5
                else:
                    u, v = p.x * uv_scale + 0.5, p.z * uv_scale + 0.5
            loop[uv_layer].uv = (u, v)
            loop[col_layer] = _shade_vert(
                p, n, ao_lo, ao_hi, z_lo, z_hi,
                weather_base=weather_base, even_board=even_board,
            )


def _chamfer_oct_ring(
    cx: float, cy: float, w: float, d: float, c: float
) -> list[tuple[float, float]]:
    """CCW 8-vertex chamfered octagon in XY centered at (cx, cy)."""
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
    uv_scale: float = 0.72,
    ao_lo: float = 0.72,
    ao_hi: float = 0.94,
    uv_mode: str = "world",
    weather_base: bool = False,
) -> None:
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
        z_lo=min(zs), z_hi=max(zs), uv_mode=uv_mode,
        uv_origin=(cx, cy, min(zs)), weather_base=weather_base,
    )


def add_lathe_z(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    profile_rz: list[tuple[float, float]],
    segs: int = 12,
    uv_scale: float = 0.52,
    ao_lo: float = 0.76,
    ao_hi: float = 0.98,
    uv_mode: str = "piling_cyl",
    weather_base: bool = False,
) -> None:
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
        z_lo=min(zs), z_hi=max(zs), uv_mode=uv_mode,
        uv_origin=(cx, cy, min(zs)), weather_base=weather_base,
    )


def add_extruded_poly_y(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    pts_xz: list[tuple[float, float]],
    y0: float,
    y1: float,
    uv_scale: float = 0.60,
    ao_lo: float = 0.80,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    even_board: bool = False,
    smooth: bool = True,
) -> None:
    """Extrude a CCW 2D polygon in (X, Z) across Blender Y in [y0, y1]."""
    n = len(pts_xz)
    front = [bm.verts.new((x, y0, z)) for x, z in pts_xz]  # Blender -Y = glTF +Z
    back = [bm.verts.new((x, y1, z)) for x, z in pts_xz]   # Blender +Y = glTF -Z
    faces = [
        bm.faces.new(tuple(front)),
        bm.faces.new(tuple(reversed(back))),
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((front[i], back[i], back[j], front[j])))
    zs = [z for _, z in pts_xz]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs), uv_mode=uv_mode,
        even_board=even_board, smooth=smooth,
    )


def add_box(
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
    uv_scale: float = 0.80,
    ao_lo: float = 0.82,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
) -> None:
    add_extruded_poly_y(
        bm, uv_layer, col_layer, mat_idx,
        [(x0, z0), (x1, z0), (x1, z1), (x0, z1)],
        y0=y0, y1=y1, uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        uv_mode=uv_mode,
    )


def add_chamfer_beam_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    x0: float,
    x1: float,
    cy: float,
    cz: float,
    thick_y: float,
    height_z: float,
    chamfer: float,
    uv_scale: float = 0.55,
    ao_lo: float = 0.84,
    ao_hi: float = 0.98,
    uv_mode: str = "horiz_x",
) -> None:
    """Horizontal chamfered octagonal-section beam running along X in [x0, x1]."""
    hy, hz = thick_y * 0.5, height_z * 0.5
    c = min(chamfer, hy * 0.7, hz * 0.7)
    sec_yz = [
        (cy - hy + c, cz - hz),
        (cy + hy - c, cz - hz),
        (cy + hy, cz - hz + c),
        (cy + hy, cz + hz - c),
        (cy + hy - c, cz + hz),
        (cy - hy + c, cz + hz),
        (cy - hy, cz + hz - c),
        (cy - hy, cz - hz + c),
    ]
    r0 = [bm.verts.new((x0, y, z)) for y, z in sec_yz]
    r1 = [bm.verts.new((x1, y, z)) for y, z in sec_yz]
    n = len(sec_yz)
    faces = [
        bm.faces.new(tuple(reversed(r0))),
        bm.faces.new(tuple(r1)),
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((r0[i], r0[j], r1[j], r1[i])))
    zs = [z for _, z in sec_yz]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs), uv_mode=uv_mode,
    )


def add_swept_arch_beam(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    xs: list[float],
    z_bot_fn,
    z_top_fn,
    half_y: float,
    bevel_y: float,
    bevel_z: float,
    uv_scale: float = 0.55,
    ao_lo: float = 0.84,
    ao_hi: float = 0.99,
    uv_mode: str = "horiz_x",
) -> None:
    """Closed chamfered arched beam swept across X stations."""
    rings = []
    for x in xs:
        zb = z_bot_fn(x)
        zt = z_top_fn(x)
        by = min(bevel_y, half_y * 0.45)
        bz = min(bevel_z, (zt - zb) * 0.35)
        sec_yz = [
            (-half_y + by, zb),
            (+half_y - by, zb),
            (+half_y, zb + bz),
            (+half_y, zt - bz),
            (+half_y - by, zt),
            (-half_y + by, zt),
            (-half_y, zt - bz),
            (-half_y, zb + bz),
        ]
        rings.append([bm.verts.new((x, y, z)) for y, z in sec_yz])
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
    zs = [v.co.z for r in rings for v in r]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs), uv_mode=uv_mode,
    )


def add_rope_coil(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    cz: float,
    major_r: float,
    tube_r: float,
    tilt_x_deg: float = 0.0,
    tilt_y_deg: float = 0.0,
    segs_major: int = 12,
    segs_tube: int = 8,
    ao_lo: float = 0.80,
    ao_hi: float = 0.99,
) -> None:
    """Plump closed nautical rope turn around a piling with diagonal twisted-hemp UVs."""
    rot = (
        Matrix.Rotation(math.radians(tilt_x_deg), 3, "X")
        @ Matrix.Rotation(math.radians(tilt_y_deg), 3, "Y")
    )
    center = Vector((cx, cy, cz))
    rings = []
    for i in range(segs_major):
        phi = 2.0 * math.pi * i / segs_major
        c_p, s_p = math.cos(phi), math.sin(phi)
        # Subtle organic hand-wound bulge along circumference
        bulge = 1.0 + 0.045 * math.sin(phi * 3.0 + cz * 7.0)
        ring = []
        for j in range(segs_tube):
            th = 2.0 * math.pi * j / segs_tube
            r_local = major_r + tube_r * bulge * math.cos(th)
            z_local = tube_r * 1.06 * math.sin(th)
            lp = Vector((r_local * c_p, r_local * s_p, z_local))
            wp = center + (rot @ lp)
            ring.append(bm.verts.new(wp))
        rings.append(ring)

    faces = []
    for i in range(segs_major):
        inext = (i + 1) % segs_major
        ra, rb = rings[i], rings[inext]
        for j in range(segs_tube):
            jnext = (j + 1) % segs_tube
            faces.append(bm.faces.new((ra[j], ra[jnext], rb[jnext], rb[j])))

    _ensure_shell_outward(faces)
    z_lo = cz - tube_r * 1.2
    z_hi = cz + tube_r * 1.2
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        f.normal_update()
        n = f.normal
        for loop in f.loops:
            p = loop.vert.co
            dp = p - center
            ang = math.atan2(dp.y, dp.x)
            # Diagonal twist UVs so wood_coast_weathered grain wraps like twisted hemp strands!
            u = (ang / (2.0 * math.pi)) * 2.5 + (dp.z / max(0.01, tube_r)) * 0.45 + 0.5
            v = (dp.z / max(0.01, tube_r)) * 0.65 + (ang / (2.0 * math.pi)) * 1.25 + 0.5
            loop[uv_layer].uv = (u, v)
            # Slight inner crevice AO where coils touch each other and piling
            r_xy = math.hypot(dp.x, dp.y)
            outer_t = clamp01((r_xy - (major_r - tube_r)) / (2.0 * tube_r))
            shade = ao_lo + (ao_hi - ao_lo) * (0.35 + 0.65 * outer_t)
            shade += 0.045 * max(0.0, n.z) - 0.055 * max(0.0, -n.z)
            loop[col_layer] = ao_col(
                shade,
                cool=clamp01(0.35 * max(0.0, -n.z)),
                warm=clamp01(0.45 * max(0.0, n.z) + 0.25),
            )


def add_swept_brace_xz(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    stations: list[tuple[float, float, float]],
    half_y: float,
    uv_scale: float = 1.40,
    ao_lo: float = 0.84,
    ao_hi: float = 0.98,
) -> None:
    """Swept rectangular forged-iron knee-brace ribbon along (X, Z) stations `(x, z, half_w)`."""
    m = len(stations)
    rings = []
    for i, (px, pz, hw) in enumerate(stations):
        if i == 0:
            dx, dz = stations[1][0] - px, stations[1][1] - pz
        elif i == m - 1:
            dx, dz = px - stations[m - 2][0], pz - stations[m - 2][1]
        else:
            dx = stations[i + 1][0] - stations[i - 1][0]
            dz = stations[i + 1][1] - stations[i - 1][1]
        tlen = max(1e-6, math.hypot(dx, dz))
        nx, nz = -dz / tlen, dx / tlen
        pts = [
            (px - nx * hw, -half_y, pz - nz * hw),
            (px + nx * hw, -half_y, pz + nz * hw),
            (px + nx * hw, +half_y, pz + nz * hw),
            (px - nx * hw, +half_y, pz - nz * hw),
        ]
        rings.append([bm.verts.new(p) for p in pts])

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
    )


def add_sculpted_cobble(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    z_top: float,
    rx: float,
    ry: float,
    yaw_deg: float,
) -> None:
    """Chunky beveled coastal seawall cobble stone with deep buried root down to BURIED_Z0."""
    rot = Matrix.Rotation(math.radians(yaw_deg), 3, "Z")
    center = Vector((cx, cy, 0.0))
    # 6-sided organic angular cobble loft extending cleanly to BURIED_Z0 so 35 deg slopes never hover
    ang_base = [0.0, 1.02, 2.15, 3.18, 4.25, 5.30]
    rad_j = [1.00, 0.92, 1.04, 0.95, 1.03, 0.90]
    layers = [
        (BURIED_Z0, 0.88),
        (0.000,     1.04),
        (z_top * 0.66, 0.94),
        (z_top,     0.60),
    ]
    rings = []
    for z, sc in layers:
        ring = []
        for a, rj in zip(ang_base, rad_j):
            lp = Vector((rx * sc * rj * math.cos(a), ry * sc * rj * math.sin(a), z))
            ring.append(bm.verts.new(center + (rot @ lp)))
        rings.append(ring)

    n = len(ang_base)
    faces = [
        bm.faces.new(tuple(reversed(rings[0]))),
        bm.faces.new(tuple(rings[-1])),
    ]
    for ri in range(len(rings) - 1):
        ra, rb = rings[ri], rings[ri + 1]
        for i in range(n):
            j = (i + 1) % n
            faces.append(bm.faces.new((ra[i], ra[j], rb[j], rb[i])))
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=0.82, ao_lo=0.72, ao_hi=0.95,
        z_lo=BURIED_Z0, z_hi=z_top, weather_base=True,
    )


def add_swept_rope_tail(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    stations: list[tuple[float, float, float, float]],
    segs: int = 8,
    ao_lo: float = 0.80,
    ao_hi: float = 0.98,
) -> None:
    """Closed smooth-shaded tucked nautical rope knot/tail along 3D stations `(x, y, z, radius)`."""
    pts = [Vector((x, y, z)) for x, y, z, _ in stations]
    rads = [r for _, _, _, r in stations]
    m = len(pts)
    rings = []
    for i in range(m):
        if i == 0:
            t = (pts[1] - pts[0]).normalized()
        elif i == m - 1:
            t = (pts[-1] - pts[-2]).normalized()
        else:
            t = (pts[i + 1] - pts[i - 1]).normalized()
        ref = Vector((0.0, 1.0, 0.0)) if abs(t.y) < 0.85 else Vector((1.0, 0.0, 0.0))
        u_vec = t.cross(ref).normalized()
        v_vec = t.cross(u_vec).normalized()
        r = rads[i]
        ring = []
        for k in range(segs):
            a = 2.0 * math.pi * k / segs
            p = pts[i] + u_vec * (r * math.cos(a)) + v_vec * (r * math.sin(a))
            ring.append(bm.verts.new(p))
        rings.append(ring)

    faces = [
        bm.faces.new(tuple(reversed(rings[0]))),
        bm.faces.new(tuple(rings[-1])),
    ]
    for ri in range(m - 1):
        ra, rb = rings[ri], rings[ri + 1]
        for k in range(segs):
            kn = (k + 1) % segs
            faces.append(bm.faces.new((ra[k], ra[kn], rb[kn], rb[k])))
    zs = [p.z for p in pts]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=1.55, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs),
    )


# ---------------------------------------------------------------------------
# Hero Geometry Assembly — `pp_sign_coast`
# ---------------------------------------------------------------------------


def build_coast_sign(
    mats: list[bpy.types.Material], m: dict[str, int]
) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("COLOR_0")

    plank = m["SignCoastPlank"]
    trim = m["SignCoastTrim"]
    piling = m["SignPierTimber"]
    rope = m["SignRopeHemp"]
    stone = m["SignSeawallStone"]
    iron = m["SignHarbourIron"]

    # -----------------------------------------------------------------------
    # 1. FLAT BLANK SALT-BLEACHED COASTAL SIGNBOARD CORE
    #    - Exact flat front face at Blender Y = -0.042 (glTF +Z = +0.042 m)
    #    - Exact flat back face at Blender Y = +0.042 (glTF -Z = -0.042 m)
    #    - Covers X in [-0.942, +0.942], Z in [1.375, 2.218..2.350 arched]
    #      leaving the full 1.80 x 0.80 m text zone ([-0.90, +0.90] x [1.40, 2.20])
    #      100% planar, blank, pale cream/driftwood, and unobstructed!
    # -----------------------------------------------------------------------
    arch_segs = 12
    board_pts: list[tuple[float, float]] = [
        (-BOARD_PANEL_HALF_W, BOARD_PANEL_Z0),
        (+BOARD_PANEL_HALF_W, BOARD_PANEL_Z0),
    ]
    for i in range(arch_segs + 1):
        t = i / arch_segs
        x = BOARD_PANEL_HALF_W - t * (2.0 * BOARD_PANEL_HALF_W)
        board_pts.append((x, arch_z(x)))

    add_extruded_poly_y(
        bm, uv_layer, col_layer, plank,
        board_pts, y0=-BOARD_HALF_T, y1=+BOARD_HALF_T,
        uv_scale=0.45, ao_lo=0.95, ao_hi=0.99,
        uv_mode="board_plank", even_board=True, smooth=False,
    )

    # -----------------------------------------------------------------------
    # 2. WEATHERED COASTAL SLATE-BLUE ARCHED & CHAMFERED OUTER FRAME TRIM
    #    Strictly OUTSIDE the 1.80 x 0.80 m text zone!
    #    - Left/right stiles at |X| in [0.916, 0.985] (1.6 cm clear of +-0.900)
    #    - Bottom rail at Z in [1.280, 1.384] (1.6 cm clear of 1.400)
    #    - Arched top rail at Z >= 2.222 (2.2 cm clear of 2.200)
    # -----------------------------------------------------------------------
    # 2a) Arched coastal slate-blue upper frame rail
    arch_xs = [
        -0.985 + (i / arch_segs) * 1.970 for i in range(arch_segs + 1)
    ]
    add_swept_arch_beam(
        bm, uv_layer, col_layer, trim,
        xs=arch_xs,
        z_bot_fn=lambda x: arch_z(x, base_z=2.212, half_w=0.985, lift=BOARD_ARCH_LIFT),
        z_top_fn=lambda x: arch_z(x, base_z=2.302, half_w=0.985, lift=BOARD_ARCH_LIFT + 0.008),
        half_y=0.064, bevel_y=0.016, bevel_z=0.016,
        uv_scale=0.60, ao_lo=0.88, ao_hi=0.99, uv_mode="horiz_x",
    )

    # 2b) Overhanging weathered-driftwood arched weather-drip cap atop the blue rail
    cap_xs = [
        -1.015 + (i / arch_segs) * 2.030 for i in range(arch_segs + 1)
    ]
    add_swept_arch_beam(
        bm, uv_layer, col_layer, rope,
        xs=cap_xs,
        z_bot_fn=lambda x: arch_z(x, base_z=2.294, half_w=1.015, lift=BOARD_ARCH_LIFT + 0.008),
        z_top_fn=lambda x: arch_z(x, base_z=2.348, half_w=1.015, lift=BOARD_ARCH_LIFT + 0.014),
        half_y=0.088, bevel_y=0.024, bevel_z=0.016,
        uv_scale=0.55, ao_lo=0.86, ao_hi=0.99, uv_mode="horiz_x",
    )

    # 2c) Chamfered coastal slate-blue bottom frame rail (Z = 1.280 .. 1.384 m)
    add_chamfer_beam_x(
        bm, uv_layer, col_layer, trim,
        x0=-0.985, x1=+0.985, cy=0.0, cz=1.332,
        thick_y=0.128, height_z=0.104, chamfer=0.018,
        uv_scale=0.58, ao_lo=0.86, ao_hi=0.98, uv_mode="horiz_x",
    )

    # 2d) Warm weathered driftwood lower sill/drip bead under bottom rail (Z = 1.242 .. 1.288 m)
    add_chamfer_beam_x(
        bm, uv_layer, col_layer, rope,
        x0=-0.960, x1=+0.960, cy=0.0, cz=1.265,
        thick_y=0.146, height_z=0.046, chamfer=0.012,
        uv_scale=0.58, ao_lo=0.82, ao_hi=0.96, uv_mode="horiz_x",
    )

    # 2e) Left & right coastal slate-blue vertical stiles (|X| in [0.918, 0.985], Z in [1.345, 2.250])
    for side in (-1.0, 1.0):
        sx0 = 0.918 if side > 0.0 else -0.985
        sx1 = 0.985 if side > 0.0 else -0.918
        # Chamfered octagonal stile in XY extruded along Z
        cx = 0.5 * (sx0 + sx1)
        add_chamfer_loft(
            bm, uv_layer, col_layer, trim,
            cx, 0.0,
            [
                (1.345, 0.067, 0.124, 0.014),
                (2.255, 0.067, 0.124, 0.014),
            ],
            uv_scale=0.60, ao_lo=0.86, ao_hi=0.98, uv_mode="vert_z",
        )

    # 2f) Curved forged-iron arch crown saddle clasp hugging the arch peak (well above text zone)
    clasp_xs = [-0.165, -0.090, 0.0, +0.090, +0.165]
    add_swept_arch_beam(
        bm, uv_layer, col_layer, iron,
        xs=clasp_xs,
        z_bot_fn=lambda x: arch_z(x, base_z=2.334, half_w=1.015, lift=BOARD_ARCH_LIFT + 0.014),
        z_top_fn=lambda x: arch_z(x, base_z=2.368, half_w=1.015, lift=BOARD_ARCH_LIFT + 0.016),
        half_y=0.094, bevel_y=0.014, bevel_z=0.010,
        uv_scale=1.35, ao_lo=0.88, ao_hi=0.99, uv_mode="world",
    )
    # Subtle beveled marine crest fin & twin forged rivets on the crown clasp
    add_extruded_poly_y(
        bm, uv_layer, col_layer, iron,
        [(-0.078, 2.502), (+0.078, 2.502), (+0.052, 2.548), (-0.052, 2.548)],
        y0=-0.024, y1=+0.024, uv_scale=1.55, ao_lo=0.90, ao_hi=0.99,
    )
    for bx in (-0.105, +0.105):
        bz_r = arch_z(bx, base_z=2.346, half_w=1.015, lift=BOARD_ARCH_LIFT + 0.014)
        add_box(
            bm, uv_layer, col_layer, iron,
            bx - 0.015, bx + 0.015, -0.102, +0.102, bz_r - 0.014, bz_r + 0.014,
            uv_scale=1.70, ao_lo=0.90, ao_hi=0.99,
        )

    # -----------------------------------------------------------------------
    # 3. TWIN STURDY WEATHERED HARBOUR PIER PILING POSTS, ROUNDED CAPS,
    #    CHUNKY NAUTICAL ROPE COLLARS, GRANITE COBBLE BASES & IRON BRACKETS
    # -----------------------------------------------------------------------
    for side in (-1.0, 1.0):
        px = side * POST_X

        # 3a) Sturdy weathered harbour pier piling shaft + beveled/rounded bollard cap
        #     Solid continuous timber down to Z = -0.900 m (closed bottom cap)
        add_lathe_z(
            bm, uv_layer, col_layer, piling,
            px, 0.0,
            [
                (0.116, BURIED_Z0),
                (0.110, 0.000),
                (0.105, 0.360),
                (0.102, 1.240),
                (0.100, 2.260),
                (0.097, 2.485),  # neck tuck under rounded piling cap
                (0.114, 2.512),  # flared bollard cap rim
                (0.114, 2.578),  # cap cylinder band
                (0.098, 2.650),  # rounded/beveled shoulder
                (0.064, 2.705),  # rounded dome
                (0.024, 2.732),  # dome crown
            ],
            segs=12, uv_scale=0.50, ao_lo=0.76, ao_hi=0.98,
            uv_mode="piling_cyl", weather_base=True,
        )

        # 3b) Forged-iron piling cap reinforcing hoop + top apex cap plate
        add_lathe_z(
            bm, uv_layer, col_layer, iron,
            px, 0.0,
            [
                (0.119, 2.524),
                (0.120, 2.564),
            ],
            segs=12, uv_scale=1.30, ao_lo=0.86, ao_hi=0.99,
            uv_mode="world",
        )
        add_lathe_z(
            bm, uv_layer, col_layer, iron,
            px, 0.0,
            [
                (0.042, 2.712),
                (0.036, 2.745),
            ],
            segs=8, uv_scale=1.60, ao_lo=0.88, ao_hi=0.99,
            uv_mode="world",
        )

        # 3c) Chunky Upper Nautical Rope Collar (3 bold stacked hemp hawser turns, Z = 2.28..2.47 m)
        upper_coils = [
            (2.306, 0.111, 0.034, +2.6 * side, -1.8),
            (2.370, 0.113, 0.035, -1.8 * side, +2.2),
            (2.434, 0.110, 0.033, +2.2 * side, -1.5),
        ]
        for cz, mr, tr, tx, ty in upper_coils:
            add_rope_coil(
                bm, uv_layer, col_layer, rope,
                px, 0.0, cz, major_r=mr, tube_r=tr,
                tilt_x_deg=tx, tilt_y_deg=ty,
                segs_major=10, segs_tube=8,
                ao_lo=0.80, ao_hi=0.99,
            )

        # Organically tucked nautical rope knot & gently curving whipped tail hugging outer piling
        add_swept_rope_tail(
            bm, uv_layer, col_layer, rope,
            [
                (px + side * 0.110, -0.025, 2.345, 0.028),
                (px + side * 0.130, -0.040, 2.300, 0.032),  # tucked knot bulge
                (px + side * 0.122, -0.048, 2.240, 0.027),  # curves snugly back along piling
                (px + side * 0.106, -0.052, 2.185, 0.023),
                (px + side * 0.098, -0.050, 2.145, 0.014),  # whipped taper tip
            ],
            segs=8, ao_lo=0.80, ao_hi=0.98,
        )

        # 3d) Matching 2-turn Lower Nautical Rope Collar below lower rail (Z = 1.15..1.25 m)
        for cz, mr, tr, tx in (
            (1.176, 0.110, 0.027, +1.8 * side),
            (1.226, 0.112, 0.027, -1.8 * side),
        ):
            add_rope_coil(
                bm, uv_layer, col_layer, rope,
                px, 0.0, cz, major_r=mr, tube_r=tr,
                tilt_x_deg=tx, tilt_y_deg=1.4,
                segs_major=10, segs_tube=8,
                ao_lo=0.78, ao_hi=0.96,
            )

        # 3e) Upper & Lower Forged-Iron Strap Brackets tying pilings to outer frame stiles
        #     Strictly OUTSIDE +-0.900 text zone (straps terminate at |X| = 0.916 m!)
        for bz in (2.155, 1.335):
            # Forged-iron piling clamp band
            add_lathe_z(
                bm, uv_layer, col_layer, iron,
                px, 0.0,
                [
                    (0.112, bz - 0.036),
                    (0.112, bz + 0.036),
                ],
                segs=12, uv_scale=1.35, ao_lo=0.86, ao_hi=0.98,
                uv_mode="world",
            )
            # Inward forged strap plates clamping front & back of the outer frame stile
            sx0 = 0.916 if side > 0.0 else -1.032
            sx1 = 1.032 if side > 0.0 else -0.916
            add_box(
                bm, uv_layer, col_layer, iron,
                sx0, sx1, -0.072, +0.072, bz - 0.030, bz + 0.030,
                uv_scale=1.40, ao_lo=0.86, ao_hi=0.99,
            )
            # Protruding square forged-iron bolt heads (front & back, at |X| = 0.948 m)
            bx = side * 0.948
            add_box(
                bm, uv_layer, col_layer, iron,
                bx - 0.017, bx + 0.017, -0.086, +0.086, bz - 0.017, bz + 0.017,
                uv_scale=1.70, ao_lo=0.90, ao_hi=0.99,
            )

        # 3f) Swept Forged-Iron Lower Harbour Knee-Brace beneath the bottom rail (Z = 0.96..1.28 m)
        brace_stations = [
            (side * 0.938, 0.965, 0.022),
            (side * 0.890, 1.060, 0.019),
            (side * 0.815, 1.155, 0.018),
            (side * 0.720, 1.225, 0.019),
            (side * 0.610, 1.268, 0.022),
        ]
        add_swept_brace_xz(
            bm, uv_layer, col_layer, iron,
            brace_stations, half_y=0.022,
            uv_scale=1.45, ao_lo=0.84, ao_hi=0.98,
        )
        # Small iron mounting collar & bolt where knee-brace meets piling at Z = 0.965 m
        add_lathe_z(
            bm, uv_layer, col_layer, iron,
            px, 0.0,
            [(0.111, 0.938), (0.111, 0.992)],
            segs=12, uv_scale=1.40, ao_lo=0.84, ao_hi=0.96,
            uv_mode="world",
        )

        # 3g) Coastal Seawall Granite Cobble Base Collar + Buried Footing (Z = -0.90..+0.34 m)
        #     Centered slightly inward (X = +-0.990 m) so total asset footprint stays <= 1.185 m!
        collar_cx = side * 0.990
        add_chamfer_loft(
            bm, uv_layer, col_layer, stone,
            collar_cx, 0.0,
            [
                (BURIED_Z0, 0.370, 0.430, 0.105),
                (0.000,     0.360, 0.420, 0.100),
                (0.165,     0.340, 0.390, 0.092),
            ],
            uv_scale=0.72, ao_lo=0.72, ao_hi=0.93, weather_base=True,
        )
        # Stepped upper granite collar hugging the pier piling shaft (Z = 0.155 .. 0.345 m)
        add_chamfer_loft(
            bm, uv_layer, col_layer, stone,
            side * 1.018, 0.0,
            [
                (0.155, 0.310, 0.335, 0.082),
                (0.285, 0.278, 0.295, 0.074),
                (0.345, 0.245, 0.255, 0.064),
            ],
            uv_scale=0.76, ao_lo=0.78, ao_hi=0.96, weather_base=True,
        )

        # 3 sculpted coastal seawall cobble stones nestled tightly around inner/front/back shoulders
        # Each cobble extends solidly down to BURIED_Z0 (-0.90 m) so 35 deg slopes never expose hover gaps!
        cobble_specs = [
            # (dx_from_post, dy, z_top, rx, ry, yaw_deg)
            (-side * 0.215, -0.090, 0.165, 0.115, 0.105, 18.0 * side),
            (-side * 0.185, +0.120, 0.145, 0.108, 0.098, -28.0 * side),
            (-side * 0.020, -0.205, 0.138, 0.112, 0.092, 12.0 * side),
        ]
        for dx, dy, cz1, rx, ry, cyaw in cobble_specs:
            add_sculpted_cobble(
                bm, uv_layer, col_layer, stone,
                px + dx, dy, cz1, rx, ry, cyaw,
            )

    # -----------------------------------------------------------------------
    # Finalize mesh: smooth shading on curved surfaces + selective sharp creases
    # (`EDGE_SPLIT` at 48 deg keeps 12-sided pilings (30 deg) & 12x8 rope coils
    # (30/45 deg) velvety smooth while cleanly creasing 90 deg architectural
    # edges and splitting the flat blank board planes from their rim!)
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
    mod.split_angle = math.radians(48.0)
    mod.use_edge_angle = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)

    if len(obj.data.color_attributes) > 0:
        obj.data.color_attributes.active_color_index = 0
        obj.data.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# glTF Export & Strict Contract Verification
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

    def_by_name = {name: (tkey, rough, thex) for name, tkey, rough, thex in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        if "baseColorTexture" in pbr:
            old_tidx = pbr["baseColorTexture"]["index"]
            pbr["baseColorTexture"]["index"] = old_to_new_tex[old_tidx]
        pbr["metallicFactor"] = 0.0
        mname = mat.get("name", "")
        if mname in def_by_name:
            _, rough, thex = def_by_name[mname]
            pbr["roughnessFactor"] = rough
            pbr["baseColorFactor"] = (
                list(hex_lin_rgba(thex)) if thex is not None else [1.0, 1.0, 1.0, 1.0]
            )
        else:
            pbr["roughnessFactor"] = 0.94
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
        rf = pbr.get("roughnessFactor", 0.0)
        assert 0.85 <= rf <= 0.98, f"Unexpected matte roughness {rf} on {mat.get('name')}"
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

    front_plank_zs: list[float] = []
    back_plank_zs: list[float] = []
    text_zone_intrusions = 0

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

                # Measure exact blank board faces & verify zero intrusions in text zone
                if mat_name == "SignCoastPlank":
                    if navg[2] > 2.5:  # Front face (+Z in glTF)
                        front_plank_zs.extend([p0[2], p1[2], p2[2]])
                    elif navg[2] < -2.5:  # Back face (-Z in glTF)
                        back_plank_zs.extend([p0[2], p1[2], p2[2]])
                else:
                    # Check if any non-plank triangle AABB overlaps the 1.80 x 0.80 m text zone
                    tx0, tx1 = min(p0[0], p1[0], p2[0]), max(p0[0], p1[0], p2[0])
                    ty0, ty1 = min(p0[1], p1[1], p2[1]), max(p0[1], p1[1], p2[1])
                    if tx1 > TEXT_X_MIN + 1e-4 and tx0 < TEXT_X_MAX - 1e-4 and ty1 > TEXT_Z_MIN + 1e-4 and ty0 < TEXT_Z_MAX - 1e-4:
                        text_zone_intrusions += 1

            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
                r_xz = math.hypot(p[0], p[2])
                max_r = max(max_r, r_xz)
                if p[1] <= 0.40:
                    base_r = max(base_r, r_xz)
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"normal mismatches: {normal_mismatches}"
    assert text_zone_intrusions == 0, f"Non-board geometry intrudes into 1.80x0.80 text zone: {text_zone_intrusions} tris"
    assert front_plank_zs and back_plank_zs, "Missing flat front or back blank board faces!"
    front_z = sum(front_plank_zs) / len(front_plank_zs)
    back_z = sum(back_plank_zs) / len(back_plank_zs)
    assert max(abs(z - front_z) for z in front_plank_zs) < 1e-4, "Front blank face is not flat!"
    assert max(abs(z - back_z) for z in back_plank_zs) < 1e-4, "Back blank face is not flat!"
    assert abs(front_z - BOARD_HALF_T) < 1e-4, f"Front face Z mismatch: {front_z}"
    assert abs(back_z + BOARD_HALF_T) < 1e-4, f"Back face Z mismatch: {back_z}"
    assert max_r <= 1.200, f"Footprint radius exceeds 1.20 m contract: {max_r:.4f} m"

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
        "front_board_z_gltf": front_z,
        "back_board_z_gltf": back_z,
        "front_label_z_gltf": front_z + LABEL_PROUD_M,
        "back_label_z_gltf": back_z - LABEL_PROUD_M,
        "text_zone_intrusions": text_zone_intrusions,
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
# 4-Panel Cycles Preview (24 samples, 640x400 each -> 1280x800)
#   Top-Left:     Front-Left 3/4 (glTF +Z / Blender -Y front face on coastal verge)
#   Top-Right:    Front Elevation close-up (verify blank 1.80x0.80 m board & rope collars)
#   Bottom-Left:  Rear 3/4 (glTF -Z / Blender +Y back face & brackets)
#   Bottom-Right: 35 deg coastal headland slope grounding check
# ---------------------------------------------------------------------------


def _make_flat_mat(
    name: str, rgba_lin: tuple[float, float, float, float], alpha: float = 1.0
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = rgba_lin
    bsdf.inputs["Roughness"].default_value = 0.94
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    return mat


def _setup_preview_lighting(scene: bpy.types.Scene) -> None:
    world = scene.world or bpy.data.worlds.new("CoastSignPreviewWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")

    # Crisp coastal morning sky gradient
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0xB8D8E4)
    ramp.color_ramp.elements[1].position = 0.50
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x3D7EB0)

    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.95
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Warm coastal sun illuminating the front (-Y Blender / +Z glTF) face at 3/4 angle
    sun_d = bpy.data.lights.new("CoastSun", type="SUN")
    sun_d.energy = 3.10
    sun_d.color = (1.0, 0.96, 0.88)
    sun_d.angle = math.radians(1.6)
    sun_o = bpy.data.objects.new("CoastSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = (
        Vector((-0.48, 0.62, -0.62)).normalized().to_track_quat("-Z", "Y").to_euler()
    )

    # Cool ocean-sky bounce fill illuminating rear (+Y Blender / -Z glTF) face
    fill_d = bpy.data.lights.new("CoastFill", type="SUN")
    fill_d.energy = 1.25
    fill_d.color = (0.76, 0.88, 1.0)
    fill_o = bpy.data.objects.new("CoastFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = (
        Vector((0.55, -0.58, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()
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
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    for im, (ox, oy) in zip(imgs, placements):
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        canvas[oy : oy + h, ox : ox + w, :] = px
        bpy.data.images.remove(im)
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08

    out_img = bpy.data.images.new(f"_{ASSET_ID}_preview_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)


def render_preview(obj: bpy.types.Object) -> str:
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

    # Flat coastal headland turf/sand verge at Z = 0.0
    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_coast_ground"
    ground.data.materials.append(
        _make_flat_mat("_CoastVergeMat", hex_lin_rgba(0x74885A), alpha=1.0)
    )

    # 35 deg coastal hillside slope passing through (0, 0, 0) for Panel 4
    bpy.ops.mesh.primitive_plane_add(size=36.0, location=(0.0, 0.0, 0.0))
    slope35 = bpy.context.active_object
    slope35.name = "_preview_slope_35deg"
    slope35.rotation_euler = (0.0, math.radians(35.0), 0.0)
    slope35.data.materials.append(
        _make_flat_mat("_CoastSlopeMat", hex_lin_rgba(0x7C8F62), alpha=1.0)
    )
    slope35.hide_render = True

    cam_d = bpy.data.cameras.new("PreviewCam")
    cam_o = bpy.data.objects.new("PreviewCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]

    # Panel 1 (Top-Left): Front-Left 3/4 (viewing Blender -Y = glTF +Z front face)
    ground.hide_render = False
    slope35.hide_render = True
    _render_panel(scene, cam_o, (-2.85, -4.75, 2.05), (0.0, 0.0, 1.38), 36.0, pw, ph, tmp[0])

    # Panel 2 (Top-Right): Rider's-eye Front Elevation close-up of blank board, arch & rope collars
    _render_panel(scene, cam_o, (0.0, -3.75, 1.85), (0.0, 0.0, 1.92), 40.0, pw, ph, tmp[1])

    # Panel 3 (Bottom-Left): Rear 3/4 (viewing Blender +Y = glTF -Z back face)
    _render_panel(scene, cam_o, (2.90, 4.75, 2.05), (0.0, 0.0, 1.38), 36.0, pw, ph, tmp[2])

    # Panel 4 (Bottom-Right): 35 deg coastal slope grounding check
    ground.hide_render = True
    slope35.hide_render = False
    _render_panel(scene, cam_o, (1.85, -5.25, 1.78), (0.0, 0.0, 1.18), 33.0, pw, ph, tmp[3])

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
    obj = build_coast_sign(mats, idx_by_name)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_preview(obj) if "--no-render" not in sys.argv else "(skipped)"

    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} Summary ===")
    print(f"glTF:             {gltf_path}")
    print(f"Preview:          {preview_path}")
    print(
        f"Textures:         {', '.join(stats['textures'])} "
        f"(images={stats['images_count']}, textures={stats['textures_count']})"
    )
    print(
        f"Triangles:        {stats['tris']} "
        f"({', '.join(f'{name}:{t}' for name, t in stats['surfaces'])})"
    )
    print(f"AABB min (glTF):  X={mn[0]:.3f} Y={mn[1]:.3f} Z={mn[2]:.3f}")
    print(f"AABB max (glTF):  X={mx[0]:.3f} Y={mx[1]:.3f} Z={mx[2]:.3f}")
    print(
        f"Size (W x H x D): {sz[0]:.3f} x {sz[1]:.3f} x {sz[2]:.3f} m "
        f"(above Y=0: {stats['height_above_ground']:.3f} m, buried: {mn[1]:.3f} m)"
    )
    print(
        f"Footprint radius: {stats['footprint_radius']:.3f} m "
        f"(base radius: {stats['base_radius']:.3f} m)"
    )
    print(
        f"Blank text zone:  W={TEXT_ZONE_W:.2f} m x H={TEXT_ZONE_H:.2f} m, "
        f"center_y_m={BOARD_CENTER_Z:.3f} m, intrusions={stats['text_zone_intrusions']}"
    )
    print(
        f"Board face Z:     front={stats['front_board_z_gltf']:+.3f} m (label3d={stats['front_label_z_gltf']:+.3f} m), "
        f"back={stats['back_board_z_gltf']:+.3f} m (label3d={stats['back_label_z_gltf']:+.3f} m)"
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
