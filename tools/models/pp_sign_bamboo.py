# SPDX-License-Identifier: CC0-1.0
"""Tropical Bamboo Roadside Signboard (`pp_sign_bamboo`).

Stylized Graphic Travel-Poster tropical/jungle roadside signboard following
`docs/signs.md` (Section 4), `docs/art-direction.md`, and `docs/blender-assets.md`.

Structural & Orientation Contract (Blender Z-up -> glTF Y-up via `export_yup=True`):
- Blender `(x, y, z)` exports to glTF `(x, z, -y)`.
- Front blank plaque face sits at Blender `Y = -0.048 m` -> **glTF `Z = +0.048 m`**
  (facing approaching riders along glTF `+Z`).
- Back blank plaque face sits at Blender `Y = +0.048 m` -> **glTF `Z = -0.048 m`**
  (facing reverse riders along glTF `-Z`).
- Exact unobstructed text zone on BOTH faces:
    - Width:  `1.80 m` (`X in [-0.90, +0.90]`)
    - Height: `0.80 m` (`glTF Y / Blender Z in [1.45, 2.25]`)
    - Center: `X = 0.00 m`, `glTF Y / Blender Z = 1.85 m`
  The exposed flat warm-cream plaque surface spans `1.82 x 0.82 m` so zero
  framing or cordage encroaches inside the `1.80 x 0.80 m` text zone.
- Grounding: ground contact at `glTF Y = 0.0 m`; solid closed mossy-karst stone
  footings and buried bamboo post cores extend to `glTF Y = -0.90 m`
  (`origin_at_base: false`, `lift_m: 0.0`), seating cleanly on 35 deg verges.
- Clearance: footprint radius strictly `<= 1.20 m`.
- Reuses existing shared textures READ-ONLY from `godot/assets/penguin-pass/textures/`:
    - `wood_bamboo_timber.png`  (segmented golden-ochre/olive bamboo culms, crossbars, split trim)
    - `roof_palm_thatch.png`    (flared multi-tier pitched palm-thatch rain cap)
    - `plaster_woven_cane.png`  (woven cane border mat, gable pediment infill, chunky rattan lashings)
    - `stone_karst_mossy.png`   (mossy karst collar plinths, cairn stones, buried footings)
    - `road_props_paint.png`    (warm pale cream blank plaque faces, ~0.75 sRGB luminance)
- Outward-wound closed shells (0 open/inverted shells verified on exported glTF),
  smooth shading with selective 42 deg `EDGE_SPLIT` (planar faces flat on the two
  blank text panels), linear `COLOR_0 >= 0.27`, zero `COLOR_1`, `OPAQUE`,
  `doubleSided: false`, matte roughness `0.90..0.95`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_sign_bamboo.py"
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

ASSET_ID = "pp_sign_bamboo"

# Exact shared contract constants (metres, Blender Z = glTF Y)
BURIED_Z0 = -0.900
BOARD_CENTER_Z = 1.850
TEXT_ZONE_W = 1.800
TEXT_ZONE_H = 0.800
BOARD_HALF_W = 0.910          # 1.82 m flat exposed cream face (> 1.80 m text zone)
BOARD_HALF_H = 0.410          # 0.82 m flat exposed cream face (> 0.80 m text zone)
BOARD_HALF_Y = 0.048          # Front face at Blender Y = -0.048 (glTF +Z = +0.048)
                              # Back  face at Blender Y = +0.048 (glTF -Z = -0.048)

POST_X = 1.015                # Twin bamboo culm post centers
LOWER_BAR_Z = 1.355           # Below text zone (1.45 - 0.095)
UPPER_BAR_Z = 2.345           # Above text zone (2.25 + 0.095)
EAVE_TIE_Z = 2.575            # Upper eave-rafter tie beam
RIDGE_Z = 2.975               # Protruding bamboo ridge pole center (sits proudly atop thatch!)

# Shared canonical textures (LOAD READ-ONLY — never create or overwrite)
TEX_FILES = {
    "bamboo": "wood_bamboo_timber.png",
    "thatch": "roof_palm_thatch.png",
    "cane": "plaster_woven_cane.png",
    "karst": "stone_karst_mossy.png",
    "paint": "road_props_paint.png",
}

# Material definitions: (name, tex_key, optional sRGB tint hex, roughness)
MATERIAL_DEFS = [
    # Warm golden-olive tropical bamboo culms (bright golden hue with olive freshness)
    ("BambooCulm", "bamboo", 0xF5E7B8, 0.90),
    # Richer roasted amber bamboo for split-bamboo plaque frame, rafters & ridge horns
    ("BambooRoasted", "bamboo", 0xC69F72, 0.91),
    # Lush golden palm-thatch rain cap
    ("PalmThatch", "thatch", 0xF7E6BC, 0.95),
    # Warm pale cream blank signboard plaque (~0.76-0.79 sRGB luminance for crisp #24201A ink)
    ("SignBoardCream", "paint", 0xEFE1C0, 0.92),
    # Natural woven-cane mat border & gable pediment
    ("WovenCane", "cane", 0xEAD8B8, 0.93),
    # Chunky toasted rattan/hemp cordage lashings (darker contrast against golden culms)
    ("RattanLashing", "cane", 0xA8845B, 0.94),
    # Mossy karst stone collar bases & buried footings
    ("KarstStone", "karst", 0xF6FAF0, 0.94),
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
    """Smooth sRGB vertex colour kept >= 0.64 so exported linear COLOR_0 stays >= 0.36."""
    v = max(0.64, min(0.99, v))
    return (
        clamp01(v - cool * 0.036 + warm * 0.024 - moss * 0.026),
        clamp01(v - cool * 0.012 + warm * 0.012 + moss * 0.020),
        clamp01(v + cool * 0.036 - warm * 0.020 - moss * 0.022),
        1.0,
    )


def _bamboo_u_in_lane(t01: float, lane: int) -> float:
    """Keep bamboo U inside one culm lane of wood_bamboo_timber.png (6 lanes)."""
    lane = lane % 6
    u0 = lane / 6.0 + 0.018
    u1 = (lane + 1) / 6.0 - 0.018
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

    for i, (mname, tkey, tint_hex, rough) in enumerate(MATERIAL_DEFS):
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
    under_eave_ao: bool = False,
) -> tuple[float, float, float, float]:
    span = max(0.05, z_hi - z_lo)
    t_z = clamp01((p.z - z_lo) / span)
    base_ao = ao_lo + (ao_hi - ao_lo) * (0.28 + 0.72 * t_z)
    up_lift = 0.042 * max(0.0, n.z)
    down_drop = 0.082 * max(0.0, -n.z)
    front_lift = 0.018 * max(0.0, -n.y)
    rear_cool = 0.48 * max(0.0, -n.z) + 0.34 * (1.0 - t_z)
    sun_warm = 0.52 * max(0.0, n.z) + 0.25 * max(0.0, -n.y)
    moss = 0.0
    if weather_base and -0.10 <= p.z <= 0.45:
        moss = 0.65 * (1.0 - clamp01((p.z + 0.10) / 0.55)) * (0.6 + 0.4 * max(0.0, n.z))
    shade = base_ao + up_lift + front_lift - down_drop
    if under_eave_ao and p.z > 2.25:
        # Gentle warm-cool shade directly beneath the flared palm-thatch overhang
        eave_t = clamp01((p.z - 2.25) / 0.38)
        shade -= 0.065 * eave_t
        rear_cool += 0.30 * eave_t
    if p.z < 0.0:
        buried_t = clamp01(-p.z / abs(BURIED_Z0))
        shade = max(0.65, shade - 0.075 * buried_t)
        rear_cool += 0.45 * buried_t
    return ao_col(shade, cool=clamp01(rear_cool), warm=clamp01(sun_warm), moss=clamp01(moss))


def _tag_shell(
    faces: list[bmesh.types.BMFace],
    uv_layer,
    col_layer,
    mat_idx: int,
    uv_scale: float = 0.65,
    ao_lo: float = 0.76,
    ao_hi: float = 0.98,
    z_lo: float = BURIED_Z0,
    z_hi: float = 3.05,
    uv_mode: str = "world",
    lane: int = 0,
    local_inv: Matrix | None = None,
    weather_base: bool = False,
    under_eave_ao: bool = False,
    flat_faces: bool = False,
) -> None:
    _ensure_shell_outward(faces)
    for f in faces:
        f.material_index = mat_idx
        f.smooth = not flat_faces
        f.normal_update()
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            p = loop.vert.co
            if uv_mode == "bamboo_local_z" and local_inv is not None:
                pl = local_inv @ p
                ang = (math.atan2(pl.y, pl.x) / (2.0 * math.pi)) % 1.0
                u = _bamboo_u_in_lane(ang, lane)
                v = pl.z * uv_scale + 0.15
            elif uv_mode == "bamboo_x":
                ang = (math.atan2(p.z - BOARD_CENTER_Z, p.y) / (2.0 * math.pi)) % 1.0
                u = _bamboo_u_in_lane(ang, lane)
                v = p.x * uv_scale + 0.35
            elif uv_mode == "bamboo_z":
                ang = (math.atan2(p.y, p.x) / (2.0 * math.pi)) % 1.0
                u = _bamboo_u_in_lane(ang, lane)
                v = p.z * uv_scale + 0.25
            elif uv_mode == "thatch_slope":
                # Wavy horizontal thatch courses along X, straw running down the Y-Z slope
                u = p.x * 0.58 + 0.5
                slope_s = math.hypot(p.y, max(0.0, 2.94 - p.z))
                v = 1.0 - slope_s * 1.18
            elif uv_mode == "board_face":
                u = p.x * 0.45 + 0.5
                v = (p.z - BOARD_CENTER_Z) * 0.45 + 0.5
            elif uv_mode == "cane_local" and local_inv is not None:
                pl = local_inv @ p
                u = (pl.x + pl.y) * uv_scale + 0.5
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
                p, n, ao_lo, ao_hi, z_lo, z_hi,
                weather_base=weather_base,
                under_eave_ao=under_eave_ao,
            )


def _chamfer_oct_ring(
    cx: float, cy: float, w: float, d: float, c: float
) -> list[tuple[float, float]]:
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
    ao_lo: float = 0.70,
    ao_hi: float = 0.94,
    weather_base: bool = True,
    yaw_rad: float = 0.0,
) -> None:
    """Closed multi-ring chamfered octagon loft along Z (strictly outward-wound)."""
    cos_a, sin_a = math.cos(yaw_rad), math.sin(yaw_rad)
    rings = []
    for z, w, d, c in rings_spec:
        ring = []
        for x, y in _chamfer_oct_ring(0.0, 0.0, w, d, c):
            rx = cx + x * cos_a - y * sin_a
            ry = cy + x * sin_a + y * cos_a
            ring.append(bm.verts.new((rx, ry, z)))
        rings.append(ring)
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
        z_lo=min(zs), z_hi=max(zs), weather_base=weather_base,
    )


def add_bamboo_culm(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    p0: Vector,
    p1: Vector,
    r0: float,
    r1: float,
    node_spacing: float = 0.36,
    node_flare: float = 0.19,
    segs: int = 10,
    lane: int = 0,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
    weather_base: bool = False,
    under_eave_ao: bool = False,
    bow_vec: Vector | None = None,
    node_start_s: float = 0.0,
) -> None:
    """Segmented bamboo culm from p0 -> p1 with sculpted flared node ridges & subtle internode waist."""
    axis = p1 - p0
    length = axis.length
    assert length > 1e-4
    z_dir = axis / length
    ref = Vector((0.0, 1.0, 0.0)) if abs(z_dir.y) < 0.9 else Vector((1.0, 0.0, 0.0))
    x_dir = ref.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()

    xform = Matrix((
        (x_dir.x, y_dir.x, z_dir.x, p0.x),
        (x_dir.y, y_dir.y, z_dir.y, p0.y),
        (x_dir.z, y_dir.z, z_dir.z, p0.z),
        (0.0, 0.0, 0.0, 1.0),
    ))

    # Build longitudinal stations: chamfered start cap -> repeated (internode waist + 3-ring node ridge) -> chamfered end cap
    stations: list[tuple[float, float]] = []
    cap_d = min(0.014, length * 0.06)
    stations.append((0.0, r0 * 0.76))
    stations.append((cap_d, r0 * 1.00))

    # Place distinct bamboo node rings every `node_spacing` along exposed culm
    s = max(node_start_s, node_spacing * 0.65)
    prev_s = cap_d
    while s < length - node_spacing * 0.30:
        if s - prev_s > 0.14 and prev_s >= node_start_s * 0.5:
            mid_s = 0.5 * (prev_s + s)
            t_mid = mid_s / length
            r_mid = (r0 * (1.0 - t_mid) + r1 * t_mid) * 0.955  # subtle organic internode waist
            stations.append((mid_s, r_mid))

        t_n = s / length
        r_base = r0 * (1.0 - t_n) + r1 * t_n
        nw = min(0.024, node_spacing * 0.09)
        stations.append((s - nw, r_base * 0.99))
        stations.append((s, r_base * (1.0 + node_flare)))  # proud flared bamboo node ridge!
        stations.append((s + nw, r_base * 0.99))
        prev_s = s + nw
        s += node_spacing

    # Final internode waist before end cap
    mid_end = 0.5 * (prev_s + (length - cap_d))
    if mid_end > prev_s + 0.06:
        t_m = mid_end / length
        stations.append((mid_end, (r0 * (1.0 - t_m) + r1 * t_m) * 0.96))

    stations.append((length - cap_d, r1 * 1.00))
    stations.append((length, r1 * 0.76))

    rings = []
    for z_l, rad in stations:
        t = z_l / length
        bow = (bow_vec * math.sin(math.pi * t)) if bow_vec is not None else Vector((0.0, 0.0, 0.0))
        ring = []
        for k in range(segs):
            a = 2.0 * math.pi * k / segs
            lp = Vector((rad * math.cos(a), rad * math.sin(a), z_l))
            wp = (xform @ lp) + bow
            ring.append(bm.verts.new(wp))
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

    zs = [v.co.z for r in rings for v in r]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=0.68, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs),
        uv_mode="bamboo_local_z", lane=lane,
        local_inv=xform.inverted(),
        weather_base=weather_base,
        under_eave_ao=under_eave_ao,
    )


def add_lashing_band(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    center: Vector,
    rot_euler: tuple[float, float, float],
    rx: float,
    ry: float,
    band_h: float,
    tube_t: float,
    segs: int = 8,
    ao_lo: float = 0.74,
    ao_hi: float = 0.94,
) -> None:
    """Chunky closed 3D cordage/rattan strap wrapped around a bamboo joint."""
    xf = Matrix.Translation(center) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    # Closed toroidal elliptical ring with chunky beveled diamond cordage cross-section (4 verts)
    half_h = band_h * 0.5
    profile = [
        (-tube_t * 0.65, 0.0),
        (+tube_t * 0.30, -half_h),
        (+tube_t * 0.95, 0.0),
        (+tube_t * 0.30, +half_h),
    ]
    np_len = len(profile)
    rings = []
    for k in range(segs):
        a = 2.0 * math.pi * k / segs
        ca, sa = math.cos(a), math.sin(a)
        nx, ny = ca, sa
        ring = []
        for dr, dz in profile:
            px = (rx + dr) * nx
            py = (ry + dr) * ny
            ring.append(bm.verts.new(xf @ Vector((px, py, dz))))
        rings.append(ring)

    faces = []
    for k in range(segs):
        kn = (k + 1) % segs
        ra, rb = rings[k], rings[kn]
        for pi in range(np_len):
            pn = (pi + 1) % np_len
            faces.append(bm.faces.new((ra[pi], ra[pn], rb[pn], rb[pi])))

    zs = [v.co.z for r in rings for v in r]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=2.2, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs),
        uv_mode="cane_local", local_inv=xf.inverted(),
    )


def add_cross_lashing(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    center: Vector,
    rx: float = 0.088,
    ry: float = 0.086,
    band_h: float = 0.036,
    tube_t: float = 0.017,
) -> None:
    """Traditional chunky diagonal X-lashing + collar band binding a post & crossbar."""
    # Two bold diagonal figure-X cordage wraps (tilted +-42 deg in XZ plane -> Y-axis rotation)
    add_lashing_band(
        bm, uv_layer, col_layer, mat_idx,
        center, (0.0, math.radians(42.0), 0.0),
        rx=rx, ry=ry, band_h=band_h, tube_t=tube_t, segs=8,
    )
    add_lashing_band(
        bm, uv_layer, col_layer, mat_idx,
        center, (0.0, math.radians(-42.0), 0.0),
        rx=rx, ry=ry, band_h=band_h, tube_t=tube_t, segs=8,
    )
    # Horizontal frapping collar locking the X-wrap tight around the joint
    add_lashing_band(
        bm, uv_layer, col_layer, mat_idx,
        center, (0.0, 0.0, 0.0),
        rx=rx * 0.92, ry=ry * 0.92, band_h=band_h * 0.85, tube_t=tube_t * 0.95, segs=8,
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
    uv_scale: float = 0.65,
    ao_lo: float = 0.78,
    ao_hi: float = 0.98,
    uv_mode: str = "world",
    lane: int = 0,
    under_eave_ao: bool = False,
    flat_faces: bool = False,
) -> None:
    pts_xz = [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]
    back = [bm.verts.new(xform @ Vector((x, y0, z))) for x, z in pts_xz]
    front = [bm.verts.new(xform @ Vector((x, y1, z))) for x, z in pts_xz]
    faces = [
        bm.faces.new(tuple(back)),
        bm.faces.new(tuple(reversed(front))),
    ]
    for i in range(4):
        j = (i + 1) % 4
        faces.append(bm.faces.new((back[i], front[i], front[j], back[j])))
    zs = [v.co.z for v in back + front]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs),
        uv_mode=uv_mode, lane=lane,
        local_inv=xform.inverted(),
        under_eave_ao=under_eave_ao,
        flat_faces=flat_faces,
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
    uv_scale: float = 0.70,
    ao_lo: float = 0.76,
    ao_hi: float = 0.96,
    uv_mode: str = "world",
    under_eave_ao: bool = False,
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
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs),
        uv_mode=uv_mode, local_inv=xform.inverted(),
        under_eave_ao=under_eave_ao,
    )


def add_flared_thatch_tier(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    x_half_top: float,
    x_half_eave: float,
    profile_yz: list[tuple[float, float, float]],
    nx: int = 18,
    scallop_amp: float = 0.024,
    scallop_freq: float = 6.0,
    ao_lo: float = 0.76,
    ao_hi: float = 0.99,
) -> None:
    """Flared concave symmetric pitched palm-thatch roof tier with thick scalloped eaves.

    `profile_yz` lists stations from ridge to eave as `(y_abs, z_top, thickness)`:
      - Station 0 is at the ridge (`y_abs = 0.0`)
      - Last station is the flared eave (`y_abs = max`)
    Builds a single closed, watertight, strictly outward-wound shell spanning `-X..+X`.
    """
    # Build a closed cross-section loop in (Y, Z) at each X station:
    # Top surface from -Y eave -> ridge -> +Y eave, then underside from +Y eave -> ridge -> -Y eave.
    m = len(profile_yz)
    assert m >= 2

    rings = []
    for ix in range(nx + 1):
        u = -1.0 + 2.0 * ix / nx  # -1 .. +1
        abs_u = abs(u)
        # Subtle organic palm-thatch eave scallop wave along X (zero at gable tips for clean corners)
        taper_env = math.sin(math.pi * (ix / nx))
        wave = math.sin(ix / nx * math.pi * scallop_freq) * scallop_amp * taper_env
        # Slight upward tropical pagoda-like flare at gable tips!
        gable_lift = 0.032 * (abs_u ** 2.6)

        # Build top and bottom curves from -Y eave -> ridge -> +Y eave (length L = 2*m - 1)
        top_pts: list[tuple[float, float, float]] = []
        bot_pts: list[tuple[float, float, float]] = []

        # Half 1: -Y eave up to ridge (s_idx = m-1 .. 0)
        for s_idx in range(m - 1, -1, -1):
            y_abs, z_top, thick = profile_yz[s_idx]
            frac = s_idx / (m - 1)
            xh = x_half_top + (x_half_eave - x_half_top) * (frac ** 1.15)
            px = u * xh
            py_t = -y_abs - wave * 0.45 * frac
            pz_t = z_top + gable_lift * (0.35 + 0.65 * frac) - abs(wave) * 0.55 * frac
            py_b = -y_abs * 0.94 - wave * 0.25 * frac
            pz_b = (z_top - thick) + gable_lift * (0.35 + 0.65 * frac) - abs(wave) * 0.45 * frac
            top_pts.append((px, py_t, pz_t))
            bot_pts.append((px, py_b, pz_b))

        # Half 2: ridge down to +Y eave (s_idx = 1 .. m-1)
        for s_idx in range(1, m):
            y_abs, z_top, thick = profile_yz[s_idx]
            frac = s_idx / (m - 1)
            xh = x_half_top + (x_half_eave - x_half_top) * (frac ** 1.15)
            px = u * xh
            py_t = +y_abs + wave * 0.45 * frac
            pz_t = z_top + gable_lift * (0.35 + 0.65 * frac) - abs(wave) * 0.55 * frac
            py_b = +y_abs * 0.94 + wave * 0.25 * frac
            pz_b = (z_top - thick) + gable_lift * (0.35 + 0.65 * frac) - abs(wave) * 0.45 * frac
            top_pts.append((px, py_t, pz_t))
            bot_pts.append((px, py_b, pz_b))

        # Perimeter ring: top_pts (-Y -> +Y) then reversed bot_pts (+Y -> -Y)
        sec_pts = top_pts + list(reversed(bot_pts))
        rings.append([bm.verts.new(p) for p in sec_pts])

    L = 2 * m - 1
    nsec = len(rings[0])  # == 2 * L
    faces = []
    # Cap -X end (rings[0]) and +X end (rings[-1]) with clean convex quads (zero concave N-gons!)
    r_start = rings[0]
    r_end = rings[-1]
    for k in range(L - 1):
        # In ring: top[k] is index k, bot[k] is index (2*L - 1 - k)
        t0, t1 = k, k + 1
        b0, b1 = 2 * L - 1 - k, 2 * L - 1 - (k + 1)
        faces.append(bm.faces.new((r_start[t0], r_start[t1], r_start[b1], r_start[b0])))
        faces.append(bm.faces.new((r_end[t1], r_end[t0], r_end[b0], r_end[b1])))

    for ix in range(nx):
        ra, rb = rings[ix], rings[ix + 1]
        for k in range(nsec):
            kn = (k + 1) % nsec
            faces.append(bm.faces.new((ra[k], rb[k], rb[kn], ra[kn])))

    zs = [v.co.z for r in rings for v in r]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=0.80, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs),
        uv_mode="thatch_slope",
    )


# ---------------------------------------------------------------------------
# Hero Geometry Assembly — `pp_sign_bamboo`
# ---------------------------------------------------------------------------


def build_bamboo_sign(
    mats: list[bpy.types.Material], m: dict[str, int]
) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("COLOR_0")

    bamboo = m["BambooCulm"]
    bamboo_dark = m["BambooRoasted"]
    thatch = m["PalmThatch"]
    cream = m["SignBoardCream"]
    cane = m["WovenCane"]
    lashing = m["RattanLashing"]
    karst = m["KarstStone"]

    # -----------------------------------------------------------------------
    # 1. MOSSY KARST STONE COLLAR BASES & BURIED FOOTINGS (Z = -0.90 .. +0.44 m)
    #    Each post sits in a sculpted battered mossy karst plinth extending
    #    solidly to Z = -0.90 m (closed bottom cap) so 35 deg slopes never show
    #    a hovering gap. Compact radial reach keeps footprint_radius <= 1.20 m.
    # -----------------------------------------------------------------------
    for side in (-1.0, 1.0):
        px = side * POST_X
        # Primary battered mossy karst footing + stepped collar socket
        add_chamfer_loft(
            bm, uv_layer, col_layer, karst,
            px, 0.0,
            [
                (BURIED_Z0, 0.30, 0.34, 0.070),
                (-0.35, 0.31, 0.35, 0.072),
                (0.00, 0.30, 0.34, 0.072),
                (0.18, 0.27, 0.30, 0.068),
                (0.32, 0.23, 0.25, 0.060),
                (0.41, 0.19, 0.20, 0.048),
            ],
            uv_scale=0.85, ao_lo=0.76, ao_hi=0.98, weather_base=True,
            yaw_rad=math.radians(6.0 * side),
        )
        # Sculpted flanking karst cairn stones tucked at inner/front/back shoulders
        # (extending down to Z = -0.85 m so they seat solidly on 35 deg slopes too)
        add_chamfer_loft(
            bm, uv_layer, col_layer, karst,
            px - side * 0.165, -0.075 * side,
            [
                (-0.85, 0.22, 0.20, 0.055),
                (0.00, 0.21, 0.19, 0.052),
                (0.14, 0.18, 0.16, 0.045),
                (0.24, 0.11, 0.10, 0.028),
            ],
            uv_scale=0.95, ao_lo=0.78, ao_hi=0.98, weather_base=True,
            yaw_rad=math.radians(24.0 * side),
        )
        add_chamfer_loft(
            bm, uv_layer, col_layer, karst,
            px - side * 0.095, 0.145 * side,
            [
                (-0.85, 0.19, 0.18, 0.048),
                (0.00, 0.18, 0.17, 0.045),
                (0.12, 0.15, 0.14, 0.038),
                (0.20, 0.09, 0.09, 0.024),
            ],
            uv_scale=0.95, ao_lo=0.77, ao_hi=0.97, weather_base=True,
            yaw_rad=math.radians(-18.0 * side),
        )

    # -----------------------------------------------------------------------
    # 2. TWIN SEGMENTED BAMBOO CULM POSTS (Z = -0.90 .. +2.70 m)
    #    Distinct flared bamboo node rings every ~0.36 m, subtle organic taper
    #    and gentle inward tropical camber, buried solidly down to Z = -0.90 m.
    # -----------------------------------------------------------------------
    for idx, side in enumerate((-1.0, 1.0)):
        px = side * POST_X
        add_bamboo_culm(
            bm, uv_layer, col_layer, bamboo,
            p0=Vector((px, 0.0, BURIED_Z0)),
            p1=Vector((px, 0.0, 2.685)),
            r0=0.068,
            r1=0.058,
            node_spacing=0.38,
            node_flare=0.22,
            segs=8,
            lane=idx * 2 + 1,
            ao_lo=0.78,
            ao_hi=0.98,
            weather_base=True,
            under_eave_ao=True,
            bow_vec=Vector((-side * 0.010, 0.0, 0.0)),
            node_start_s=1.42,  # start sculpted nodes above the karst collar (Z ~ +0.52 m)
        )
        # Decorative split-rattan base collar right above the mossy karst socket (Z = 0.42 m)
        add_lashing_band(
            bm, uv_layer, col_layer, lashing,
            Vector((px, 0.0, 0.435)), (0.0, 0.0, 0.0),
            rx=0.072, ry=0.072, band_h=0.044, tube_t=0.015, segs=8,
        )

    # -----------------------------------------------------------------------
    # 3. HORIZONTAL BAMBOO CROSSBARS, LOWER KNEE BRACES & EAVE FRAMING
    #    All strictly outside Z in [1.45, 2.25] so the blank plaque stays clean!
    # -----------------------------------------------------------------------
    # Lower horizontal bamboo crossbar (Z = 1.355 m, spanning X = -1.14 .. +1.14 m)
    add_bamboo_culm(
        bm, uv_layer, col_layer, bamboo,
        p0=Vector((-1.145, 0.0, LOWER_BAR_Z)),
        p1=Vector((+1.145, 0.0, LOWER_BAR_Z)),
        r0=0.045, r1=0.045,
        node_spacing=0.42, node_flare=0.20, segs=8, lane=0,
        ao_lo=0.78, ao_hi=0.98,
    )
    # Upper horizontal bamboo crossbar (Z = 2.345 m, spanning X = -1.155 .. +1.155 m)
    add_bamboo_culm(
        bm, uv_layer, col_layer, bamboo,
        p0=Vector((-1.155, 0.0, UPPER_BAR_Z)),
        p1=Vector((+1.155, 0.0, UPPER_BAR_Z)),
        r0=0.046, r1=0.046,
        node_spacing=0.42, node_flare=0.20, segs=8, lane=3,
        ao_lo=0.76, ao_hi=0.97, under_eave_ao=True,
    )
    # Eave-level horizontal roof beam (Z = 2.575 m, spanning X = -1.12 .. +1.12 m)
    add_bamboo_culm(
        bm, uv_layer, col_layer, bamboo_dark,
        p0=Vector((-1.115, 0.0, EAVE_TIE_Z)),
        p1=Vector((+1.115, 0.0, EAVE_TIE_Z)),
        r0=0.038, r1=0.038,
        node_spacing=0.52, node_flare=0.16, segs=6, lane=2,
        ao_lo=0.74, ao_hi=0.95, under_eave_ao=True,
    )

    # Front & rear exposed bamboo eave purlins nestled beneath the flared thatch eaves
    for y_sign in (-1.0, 1.0):
        add_bamboo_culm(
            bm, uv_layer, col_layer, bamboo_dark,
            p0=Vector((-1.135, y_sign * 0.255, 2.540)),
            p1=Vector((+1.135, y_sign * 0.255, 2.540)),
            r0=0.028, r1=0.028,
            node_spacing=0.54, node_flare=0.15, segs=6, lane=4,
            ao_lo=0.74, ao_hi=0.94, under_eave_ao=True,
        )

    # Lower diagonal bamboo knee-braces (from posts at Z = 0.96 m up to lower crossbar at X = +-0.68 m)
    # Adds unmistakable handcrafted tropical joinery while staying well below Z = 1.45 m!
    for side in (-1.0, 1.0):
        add_bamboo_culm(
            bm, uv_layer, col_layer, bamboo_dark,
            p0=Vector((side * (POST_X - 0.005), 0.0, 0.955)),
            p1=Vector((side * 0.675, 0.0, LOWER_BAR_Z + 0.005)),
            r0=0.032, r1=0.030,
            node_spacing=0.30, node_flare=0.16, segs=6, lane=5,
            ao_lo=0.76, ao_hi=0.96,
        )
        # Snug horizontal rattan collar around post + brace toe, and vertical collar on lower crossbar
        add_lashing_band(
            bm, uv_layer, col_layer, lashing,
            Vector((side * POST_X, 0.0, 0.965)),
            (0.0, 0.0, 0.0),
            rx=0.072, ry=0.070, band_h=0.044, tube_t=0.015, segs=8,
        )
        add_lashing_band(
            bm, uv_layer, col_layer, lashing,
            Vector((side * 0.685, 0.0, LOWER_BAR_Z)),
            (0.0, math.radians(90.0), 0.0),
            rx=0.056, ry=0.054, band_h=0.040, tube_t=0.014, segs=8,
        )

        # Twin flared roof-eave rafters at each gable end (supporting front & rear thatch eaves)
        for y_sign in (-1.0, 1.0):
            add_bamboo_culm(
                bm, uv_layer, col_layer, bamboo_dark,
                p0=Vector((side * POST_X, y_sign * 0.012, 2.450)),
                p1=Vector((side * POST_X, y_sign * 0.275, 2.555)),
                r0=0.025, r1=0.024,
                node_spacing=0.30, node_flare=0.12, segs=6, lane=1,
                ao_lo=0.74, ao_hi=0.93, under_eave_ao=True,
            )
            # Sloped gable roof rafter from ridge down to eave purlin
            add_bamboo_culm(
                bm, uv_layer, col_layer, bamboo_dark,
                p0=Vector((side * 1.015, y_sign * 0.012, 2.845)),
                p1=Vector((side * 1.015, y_sign * 0.305, 2.525)),
                r0=0.028, r1=0.025,
                node_spacing=0.32, node_flare=0.14, segs=6, lane=2,
                ao_lo=0.75, ao_hi=0.94, under_eave_ao=True,
            )

    # -----------------------------------------------------------------------
    # 4. CHUNKY DIAGONAL RATTAN / CORDAGE LASHINGS
    #    Bold X-lashings at all 4 main post-crossbar joints + eave joints +
    #    4 plaque-suspension cordage loops (100% clear of the 1.80 x 0.80 m zone!)
    # -----------------------------------------------------------------------
    for side in (-1.0, 1.0):
        px = side * POST_X
        # Main lower & upper post-crossbar X-lashings
        add_cross_lashing(
            bm, uv_layer, col_layer, lashing,
            Vector((px, 0.0, LOWER_BAR_Z)),
            rx=0.086, ry=0.082, band_h=0.036, tube_t=0.017,
        )
        add_cross_lashing(
            bm, uv_layer, col_layer, lashing,
            Vector((px, 0.0, UPPER_BAR_Z)),
            rx=0.086, ry=0.082, band_h=0.036, tube_t=0.017,
        )
        # Upper eave-beam X-lashing
        add_cross_lashing(
            bm, uv_layer, col_layer, lashing,
            Vector((px, 0.0, EAVE_TIE_Z)),
            rx=0.074, ry=0.070, band_h=0.030, tube_t=0.014,
        )

    # 4 vertical cordage suspension loops tying the framed signboard plaque to upper & lower crossbars
    for sx in (-0.58, 0.58):
        # Upper tie loop (wraps from Z = 2.260 to 2.390, strictly above Z = 2.250 m!)
        add_lashing_band(
            bm, uv_layer, col_layer, lashing,
            Vector((sx, 0.0, 2.325)),
            (0.0, math.radians(90.0), 0.0),
            rx=0.052, ry=0.058, band_h=0.042, tube_t=0.013, segs=8,
        )
        # Lower tie loop (wraps from Z = 1.310 to 1.440, strictly below Z = 1.450 m!)
        add_lashing_band(
            bm, uv_layer, col_layer, lashing,
            Vector((sx, 0.0, 1.375)),
            (0.0, math.radians(90.0), 0.0),
            rx=0.052, ry=0.058, band_h=0.042, tube_t=0.013, segs=8,
        )

    # -----------------------------------------------------------------------
    # 5. DOUBLE-SIDED CLEAN BLANK SIGNBOARD PLAQUE + WOVEN-CANE BORDER +
    #    LASHED SPLIT-BAMBOO FRAME
    #    CRITICAL:
    #      - Front face at Blender Y = -0.048 m -> glTF Z = +0.048 m
    #      - Back  face at Blender Y = +0.048 m -> glTF Z = -0.048 m
    #      - Flat blank cream surface spans X = -0.91..+0.91 m (1.82 m),
    #        Z = 1.44..2.26 m (0.82 m), safely enclosing exact 1.80 x 0.80 m
    #        text zone centered at (X = 0.0, Z = 1.85 m) with ZERO obstructions!
    # -----------------------------------------------------------------------
    # 5a) Main solid warm-cream blank plaque panel (hard-flat planar front/back faces)
    add_box_local(
        bm, uv_layer, col_layer, cream,
        -BOARD_HALF_W, BOARD_HALF_W,
        -BOARD_HALF_Y, BOARD_HALF_Y,
        BOARD_CENTER_Z - BOARD_HALF_H, BOARD_CENTER_Z + BOARD_HALF_H,
        xform=Matrix.Identity(4),
        uv_scale=0.45,
        ao_lo=0.91,
        ao_hi=0.96,
        uv_mode="board_face",
        flat_faces=True,
    )

    # 5b) Woven-cane backing mat reveal framing the outside of the cream panel
    #     (recessed cleanly behind the +-0.048 m faces? No: stays strictly outside
    #      |X| >= 0.908 and |Z - 1.85| >= 0.408 so it frames the plaque without ever
    #      overlapping the 1.80 x 0.80 m blank zone!)
    mat_y = 0.043
    # Top & bottom woven-cane strips
    add_box_local(
        bm, uv_layer, col_layer, cane,
        -0.955, 0.955, -mat_y, mat_y,
        BOARD_CENTER_Z + BOARD_HALF_H - 0.002, BOARD_CENTER_Z + BOARD_HALF_H + 0.036,
        xform=Matrix.Identity(4), uv_scale=1.6, ao_lo=0.80, ao_hi=0.96,
    )
    add_box_local(
        bm, uv_layer, col_layer, cane,
        -0.955, 0.955, -mat_y, mat_y,
        BOARD_CENTER_Z - BOARD_HALF_H - 0.036, BOARD_CENTER_Z - BOARD_HALF_H + 0.002,
        xform=Matrix.Identity(4), uv_scale=1.6, ao_lo=0.78, ao_hi=0.94,
    )
    # Left & right woven-cane strips
    for side in (-1.0, 1.0):
        x_in = side * (BOARD_HALF_W - 0.002)
        x_out = side * (BOARD_HALF_W + 0.045)
        add_box_local(
            bm, uv_layer, col_layer, cane,
            min(x_in, x_out), max(x_in, x_out), -mat_y, mat_y,
            BOARD_CENTER_Z - BOARD_HALF_H - 0.034, BOARD_CENTER_Z + BOARD_HALF_H + 0.034,
            xform=Matrix.Identity(4), uv_scale=1.6, ao_lo=0.79, ao_hi=0.95,
        )

    # 5c) Split-bamboo rounded outer trim molding framing all 4 edges of the plaque
    #     Inner clearance: X = +-0.916 m, Z = 1.434..2.266 m -> 100% outside 1.80 x 0.80 m!
    #     Protrudes gently to Y = +-0.060 m (just 12 mm proud of the +-0.048 m plaque faces).
    trim_r = 0.025
    # Top split-bamboo frame rail (center Z = 2.290 -> bottom at 2.265 > 2.250!)
    add_bamboo_culm(
        bm, uv_layer, col_layer, bamboo_dark,
        p0=Vector((-0.975, 0.0, 2.290)),
        p1=Vector((+0.975, 0.0, 2.290)),
        r0=trim_r, r1=trim_r,
        node_spacing=0.62, node_flare=0.14, segs=6, lane=1,
        ao_lo=0.78, ao_hi=0.96, under_eave_ao=True,
    )
    # Bottom split-bamboo frame rail (center Z = 1.410 -> top at 1.435 < 1.450!)
    add_bamboo_culm(
        bm, uv_layer, col_layer, bamboo_dark,
        p0=Vector((-0.975, 0.0, 1.410)),
        p1=Vector((+0.975, 0.0, 1.410)),
        r0=trim_r, r1=trim_r,
        node_spacing=0.62, node_flare=0.14, segs=6, lane=3,
        ao_lo=0.76, ao_hi=0.95,
    )
    # Front & rear chamfered split-bamboo lip beads along top/bottom for crisp double-sided border
    for y_sign in (-1.0, 1.0):
        add_box_local(
            bm, uv_layer, col_layer, bamboo_dark,
            -0.958, 0.958,
            min(y_sign * 0.044, y_sign * 0.060), max(y_sign * 0.044, y_sign * 0.060),
            2.268, 2.304,
            xform=Matrix.Identity(4), uv_scale=0.8, ao_lo=0.78, ao_hi=0.96,
            uv_mode="bamboo_x", lane=1,
        )
        add_box_local(
            bm, uv_layer, col_layer, bamboo_dark,
            -0.958, 0.958,
            min(y_sign * 0.044, y_sign * 0.060), max(y_sign * 0.044, y_sign * 0.060),
            1.396, 1.432,
            xform=Matrix.Identity(4), uv_scale=0.8, ao_lo=0.76, ao_hi=0.94,
            uv_mode="bamboo_x", lane=3,
        )
    # Left & right split-bamboo vertical frame stiles (center X = +-0.946 -> inner at +-0.921 > 0.900!)
    for side in (-1.0, 1.0):
        add_bamboo_culm(
            bm, uv_layer, col_layer, bamboo_dark,
            p0=Vector((side * 0.946, 0.0, 1.392)),
            p1=Vector((side * 0.946, 0.0, 2.308)),
            r0=trim_r, r1=trim_r,
            node_spacing=0.44, node_flare=0.14, segs=6, lane=2,
            ao_lo=0.77, ao_hi=0.96,
        )
        # Side bamboo frame lip beads (front & rear, strictly |X| >= 0.918!)
        for y_sign in (-1.0, 1.0):
            x_a = side * 0.918
            x_b = side * 0.958
            add_box_local(
                bm, uv_layer, col_layer, bamboo_dark,
                min(x_a, x_b), max(x_a, x_b),
                min(y_sign * 0.044, y_sign * 0.060), max(y_sign * 0.044, y_sign * 0.060),
                1.398, 2.302,
                xform=Matrix.Identity(4), uv_scale=0.8, ao_lo=0.77, ao_hi=0.95,
                uv_mode="bamboo_z", lane=4,
            )

    # -----------------------------------------------------------------------
    # 6. CUTE FLARED PITCHED PALM-THATCH RAIN CAP, WOVEN-CANE GABLES,
    #    PROTRUDING BAMBOO RIDGE POLE & CROSSED RIDGE HORNS (Z = 2.48..3.04 m)
    # -----------------------------------------------------------------------
    # 6a) Woven-cane triangular gable pediments tucked cleanly inside the thatch hood
    gable_pts = [
        (-0.220, 2.575),
        (+0.220, 2.575),
        (0.000, 2.835),
    ]
    # Rotate (Y, Z) triangle into X-extruded gable walls at left & right post lines
    gable_xf_rot = Matrix.Rotation(math.radians(90.0), 4, "Z")
    for side in (-1.0, 1.0):
        g_xf = Matrix.Translation((side * 0.995, 0.0, 0.0)) @ gable_xf_rot
        add_extruded_poly_local(
            bm, uv_layer, col_layer, cane,
            gable_pts, y0=-0.022, y1=0.022, xform=g_xf,
            uv_scale=1.5, ao_lo=0.74, ao_hi=0.93, under_eave_ao=True,
        )

    # 6b) Main lower flared palm-thatch roof canopy (concave swooping tropical pitch!)
    #     Eave corner check: hypot(1.130, 0.350) = 1.183 m <= 1.20 m!
    lower_thatch_profile = [
        (0.000, 2.915, 0.115),   # ridge crest
        (0.115, 2.810, 0.115),   # steep upper pitch
        (0.235, 2.685, 0.125),   # graceful mid flare
        (0.350, 2.580, 0.132),   # flared lush scalloped eave lip
    ]
    add_flared_thatch_tier(
        bm, uv_layer, col_layer, thatch,
        x_half_top=1.085,
        x_half_eave=1.130,
        profile_yz=lower_thatch_profile,
        nx=12,
        scallop_amp=0.020,
        scallop_freq=7.0,
        ao_lo=0.75,
        ao_hi=0.98,
    )

    # 6c) Upper overlapping palm-thatch crown blanket (layered tropical thatch silhouette!)
    #     Slightly narrower in X so the stepped gable & protruding ridge pole read boldly!
    upper_thatch_profile = [
        (0.000, 2.950, 0.088),   # lush crowned ridge thatch cradling the proud bamboo ridge pole
        (0.095, 2.875, 0.088),   # upper shoulder
        (0.195, 2.780, 0.085),   # stepped overhanging mid-tier skirt
    ]
    add_flared_thatch_tier(
        bm, uv_layer, col_layer, thatch,
        x_half_top=1.030,
        x_half_eave=1.068,
        profile_yz=upper_thatch_profile,
        nx=12,
        scallop_amp=0.018,
        scallop_freq=6.0,
        ao_lo=0.80,
        ao_hi=0.99,
    )

    # 6d) Proud protruding segmented bamboo ridge pole crowning the thatch roof!
    #     Sits visibly atop the crest at Z = 2.975 m and projects boldly 16 cm past the upper gable
    #     to X = +-1.190 m -> max_r = hypot(1.190, 0.048) = 1.191 m <= 1.20 m!
    add_bamboo_culm(
        bm, uv_layer, col_layer, bamboo,
        p0=Vector((-1.190, 0.0, RIDGE_Z)),
        p1=Vector((+1.190, 0.0, RIDGE_Z)),
        r0=0.048, r1=0.048,
        node_spacing=0.40, node_flare=0.22, segs=8, lane=0,
        ao_lo=0.85, ao_hi=0.99,
    )

    # 6e) Charming crossed bamboo ridge-saddle scissor-horns locking the thatch ridge cap!
    for side in (-1.0, 1.0):
        rx = side * 0.875
        for tilt in (-1.0, 1.0):
            add_bamboo_culm(
                bm, uv_layer, col_layer, bamboo_dark,
                p0=Vector((rx, tilt * 0.145, 2.845)),
                p1=Vector((rx, -tilt * 0.095, 3.105)),
                r0=0.026, r1=0.021,
                node_spacing=0.26, node_flare=0.15, segs=6, lane=5,
                ao_lo=0.82, ao_hi=0.99,
            )
        # Compact rattan lashing tying the crossed ridge-horns onto the proud bamboo ridge pole
        add_lashing_band(
            bm, uv_layer, col_layer, lashing,
            Vector((rx, 0.0, RIDGE_Z)),
            (0.0, math.radians(90.0), 0.0),
            rx=0.064, ry=0.064, band_h=0.042, tube_t=0.016, segs=8,
        )

    # -----------------------------------------------------------------------
    # Finalize mesh: smooth shading by default + selective 42 deg EDGE_SPLIT
    # (Preserves crisp flat normals on the two blank plaque panels & architectural
    #  chamfers while keeping bamboo culms, nodes, lashings & thatch velvety!)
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

    def_by_name = {name: (tkey, thex, rough) for name, tkey, thex, rough in MATERIAL_DEFS}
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
            _, thex, rough = def_by_name[mname]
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
        rough = pbr.get("roughnessFactor", 0.0)
        assert 0.88 <= rough <= 0.96, f"Roughness out of matte band: {rough}"
        assert abs(pbr.get("metallicFactor", 1.0)) < 1e-4
        assert abs(mat["extensions"]["KHR_materials_specular"]["specularFactor"]) < 1e-4

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    all_tris = []
    normal_mismatches = 0
    surfaces = []

    # Measure front (+Z) and back (-Z) blank board faces and verify zero obstruction!
    front_board_zs = []
    back_board_zs = []
    front_board_xs = []
    front_board_ys = []
    obstructing_tris = 0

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

                if mat_name == "SignBoardCream":
                    fn_len = max(1e-9, math.sqrt(fn[0] ** 2 + fn[1] ** 2 + fn[2] ** 2))
                    nz = fn[2] / fn_len
                    if nz > 0.99:
                        for pt in (p0, p1, p2):
                            front_board_zs.append(pt[2])
                            front_board_xs.append(pt[0])
                            front_board_ys.append(pt[1])
                    elif nz < -0.99:
                        for pt in (p0, p1, p2):
                            back_board_zs.append(pt[2])
                else:
                    # Check if any non-board triangle enters the 1.80 x 0.80 m text zone proud of board face
                    tx_min = min(p0[0], p1[0], p2[0])
                    tx_max = max(p0[0], p1[0], p2[0])
                    ty_min = min(p0[1], p1[1], p2[1])
                    ty_max = max(p0[1], p1[1], p2[1])
                    tz_abs = max(abs(p0[2]), abs(p1[2]), abs(p2[2]))
                    if (
                        tx_max > -0.899 and tx_min < 0.899
                        and ty_max > (BOARD_CENTER_Z - 0.399)
                        and ty_min < (BOARD_CENTER_Z + 0.399)
                        and tz_abs > BOARD_HALF_Y + 0.001
                    ):
                        obstructing_tris += 1

            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
                r_xz = math.hypot(p[0], p[2])
                max_r = max(max_r, r_xz)
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"normal mismatches: {normal_mismatches}"
    assert obstructing_tris == 0, f"Text zone obstructed by {obstructing_tris} triangles!"
    assert front_board_zs and back_board_zs, "Missing front or back blank plaque faces!"

    front_z = sum(front_board_zs) / len(front_board_zs)
    back_z = sum(back_board_zs) / len(back_board_zs)
    assert max(abs(z - front_z) for z in front_board_zs) < 1e-4, "Front face not flat!"
    assert max(abs(z - back_z) for z in back_board_zs) < 1e-4, "Back face not flat!"
    assert abs(front_z - BOARD_HALF_Y) < 1e-4
    assert abs(back_z + BOARD_HALF_Y) < 1e-4

    board_w_actual = max(front_board_xs) - min(front_board_xs)
    board_h_actual = max(front_board_ys) - min(front_board_ys)
    board_cy_actual = 0.5 * (max(front_board_ys) + min(front_board_ys))
    assert board_w_actual >= TEXT_ZONE_W - 1e-4
    assert board_h_actual >= TEXT_ZONE_H - 1e-4
    assert abs(board_cy_actual - BOARD_CENTER_Z) < 1e-4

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

    assert open_shells == 0, f"OPEN SHELLS: {open_shells}"
    assert non_oriented_shells == 0, f"non-oriented closed shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"INVERTED CLOSED SHELLS: {inverted_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 below linear floor: {min_c0:.4f}"
    assert min_c0 < 0.90, f"COLOR_0 looks fake-white: min={min_c0:.4f}"
    assert abs(mn[1] - BURIED_Z0) < 1e-3, f"Expected buried depth {BURIED_Z0}, got {mn[1]:.4f}"
    assert max_r <= 1.201, f"Footprint radius exceeds 1.20 m clearance: {max_r:.4f}"

    return {
        "tris": total_tris,
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "height_above_ground": mx[1],
        "footprint_radius": max_r,
        "center_y_m": board_cy_actual,
        "front_face_z_m": front_z,
        "back_face_z_m": back_z,
        "exposed_board_w_m": board_w_actual,
        "exposed_board_h_m": board_h_actual,
        "closed_shells": closed_shells,
        "open_shells": open_shells,
        "inverted_shells": inverted_shells,
        "normal_mismatches": normal_mismatches,
        "obstructing_tris": obstructing_tris,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "surfaces": surfaces,
        "textures": sorted(uris),
        "images_count": len(doc.get("images", [])),
        "textures_count": len(doc.get("textures", [])),
    }


# ---------------------------------------------------------------------------
# 4-Panel Cycles Preview (24 samples, 640x400 each -> 1280x800)
#   Top-Left:     Front 3/4 (glTF +Z / Blender -Y blank face on jungle verge)
#   Top-Right:    Close-up of bamboo node rings, rattan lashings, thatch & plaque corner
#   Bottom-Left:  Rear 3/4 (glTF -Z / Blender +Y blank face & rear framing)
#   Bottom-Right: 35 deg jungle hillside slope grounding check (zero floating!)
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
    return mat


def _setup_preview_lighting(scene: bpy.types.Scene) -> None:
    world = scene.world or bpy.data.worlds.new("BambooSignPreviewWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")

    # Crisp tropical jungle day sky gradient matching `docs/art-direction.md`
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0xB4E2DA)
    ramp.color_ramp.elements[1].position = 0.52
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x2D88B3)

    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.92
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Warm tropical morning sun shining onto front face (Blender -Y -> glTF +Z)
    sun_d = bpy.data.lights.new("JungleSun", type="SUN")
    sun_d.energy = 3.10
    sun_d.color = (1.0, 0.96, 0.87)
    sun_d.angle = math.radians(1.8)
    sun_o = bpy.data.objects.new("JungleSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = (
        Vector((-0.45, 0.65, -0.61)).normalized().to_track_quat("-Z", "Y").to_euler()
    )

    # Cool jade-sky bounce fill from rear-right so Panel 3 (rear 3/4) stays luminous
    fill_d = bpy.data.lights.new("JungleFill", type="SUN")
    fill_d.energy = 1.15
    fill_d.color = (0.76, 0.92, 0.96)
    fill_o = bpy.data.objects.new("JungleFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = (
        Vector((0.55, -0.58, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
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

    out_img = bpy.data.images.new(f"_{ASSET_ID}_sheet", cw, ch, alpha=False)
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

    # Flat matte tropical jungle loam/verge ground plane at Z = 0.0 for Panels 1-3
    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_jungle_verge"
    ground.data.materials.append(
        _make_flat_mat("_JungleVergeMat", hex_lin_rgba(0x466B3E), alpha=1.0)
    )

    # 35 deg jungle hillside slope plane passing through (0, 0, 0) for Panel 4
    bpy.ops.mesh.primitive_plane_add(size=36.0, location=(0.0, 0.0, 0.0))
    slope35 = bpy.context.active_object
    slope35.name = "_preview_slope_35deg"
    slope35.rotation_euler = (0.0, math.radians(35.0), 0.0)
    slope35.data.materials.append(
        _make_flat_mat("_JungleSlopeMat", hex_lin_rgba(0x6E553D), alpha=1.0)
    )
    slope35.hide_render = True

    cam_d = bpy.data.cameras.new("PreviewCam")
    cam_o = bpy.data.objects.new("PreviewCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]

    # Panel 1 (Top-Left): Front 3/4 view (Blender -Y -> glTF +Z front blank face!)
    ground.hide_render = False
    slope35.hide_render = True
    _render_panel(scene, cam_o, (-2.65, -4.95, 2.15), (0.0, 0.0, 1.56), 34.0, pw, ph, tmp[0])

    # Panel 2 (Top-Right): Tight close-up of top-right bamboo node rings, lashings, thatch & protruding ridge pole
    _render_panel(scene, cam_o, (2.15, -2.05, 2.75), (0.68, 0.0, 2.48), 44.0, pw, ph, tmp[1])

    # Panel 3 (Bottom-Left): Rear 3/4 view (Blender +Y -> glTF -Z back blank face!)
    _render_panel(scene, cam_o, (2.65, 4.95, 2.15), (0.0, 0.0, 1.56), 34.0, pw, ph, tmp[2])

    # Panel 4 (Bottom-Right): 35 deg hillside slope grounding check (downhill right post seated!)
    ground.hide_render = True
    slope35.hide_render = False
    _render_panel(scene, cam_o, (1.85, -5.85, 1.68), (0.05, 0.0, 1.28), 32.0, pw, ph, tmp[3])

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
    obj = build_bamboo_sign(mats, idx_by_name)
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
        f"({', '.join(f'{m}:{t}' for m, t in stats['surfaces'])})"
    )
    print(f"AABB min (glTF):  X={mn[0]:.3f} Y={mn[1]:.3f} Z={mn[2]:.3f}")
    print(f"AABB max (glTF):  X={mx[0]:.3f} Y={mx[1]:.3f} Z={mx[2]:.3f}")
    print(
        f"Size (W x H x D): {sz[0]:.3f} x {sz[1]:.3f} x {sz[2]:.3f} m "
        f"(above Y=0: {stats['height_above_ground']:.3f} m, buried: {mn[1]:.3f} m)"
    )
    print(f"Footprint radius: {stats['footprint_radius']:.3f} m")
    print(
        f"Board contract:   center_y_m={stats['center_y_m']:.3f}, "
        f"front_face_z_m={stats['front_face_z_m']:+.3f} (glTF +Z), "
        f"back_face_z_m={stats['back_face_z_m']:+.3f} (glTF -Z), "
        f"exposed={stats['exposed_board_w_m']:.3f}x{stats['exposed_board_h_m']:.3f} m "
        f"(text zone={TEXT_ZONE_W:.2f}x{TEXT_ZONE_H:.2f} m, obstructing_tris={stats['obstructing_tris']})"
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
