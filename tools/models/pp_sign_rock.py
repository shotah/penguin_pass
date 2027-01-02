# SPDX-License-Identifier: CC0-1.0
"""Roadside Carved Stone Stele Signboard (`pp_sign_rock`) — Pass 2 Polish.

Stylized Graphic Travel-Poster carved stone monolith / stele marker designed for
desert, volcanic, vineyard, salt, and high-alpine pass biomes (`docs/signs.md`
Section 4, `docs/art-direction.md`, `docs/blender-assets.md`).

Structural & sign-face contract (Blender Z-up, 1 unit = 1 m; glTF Y-up export
maps Blender `(X, Y, Z)` -> glTF `(X, Z, -Y)`):
- Single-sided recessed front plaque faces **glTF `+Z`** (Blender `-Y`),
  completely FLAT, SMOOTH, UNCLUTTERED, BLANK (zero baked text or markings).
- Exact text zone: **width = 1.50 m**, **height = 0.90 m**, centered at
  **glTF `X = 0.0`, `Y = 1.45 m`** (Blender `Z = 1.45 m`).
- Recessed smooth dark warm-slate / dressed-granite plaque opening spans
  1.54 m x 0.94 m (`X in [-0.770, +0.770]`, `Z in [0.980, 1.920]`) at exact
  Blender `Y = -0.210 m` (**glTF `Z = +0.210 m`**), giving clean 2.0 cm breathing
  clearance all around the 1.50 x 0.90 m text zone inside a deeply chamfered
  lighter warm weathered-stone border frame recessed cleanly *within* the
  monolith face.
- Chunky heroic tapered natural dressed-stone stele (~2.22 m tall above ground,
  ~1.96 m wide at base tapering organically into broad chamfered/slightly arched
  rocky shoulders & crest) flanked by nested stacked trail-cairn boulders whose
  flared bedrock skirts extend solidly down to `glTF Y = -0.90 m`
  (`origin_at_base: false`, `lift_m: 0.0`, `footprint_radius_m <= 1.20 m`).
- Reuses shared textures READ-ONLY from `godot/assets/penguin-pass/textures/`
  (never creates or overwrites PNGs):
    - `plaster_warm_wine.png` (rich painterly warm weathered stone grain on monolith & frame)
    - `rock_granite.png`      (recessed warm-slate granite plaque & warm-tinted granite cairns)
    - `mat_forged_iron.png`   (dark forged-iron corner rosette studs on outer frame)
- Every closed shell is wound outward directly, verified for 0 inverted closed
  shells & 0 open shells on the exported glTF, smooth shading with selective
  sharp creases (`EDGE_SPLIT`), linear `COLOR_0 >= 0.27`, zero `COLOR_1`,
  `OPAQUE`, `doubleSided: false`, matte roughness (`0.90..0.95`),
  `metallicFactor: 0.0`, `specularFactor: 0.0`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_sign_rock.py"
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

ASSET_ID = "pp_sign_rock"

# Exact sign-face & grounding constants (Blender Z = glTF Y; Blender -Y = glTF +Z)
BURIED_Z0 = -0.900
CROWN_TOP_Z = 2.220

BOARD_WIDTH_M = 1.500
BOARD_HEIGHT_M = 0.900
BOARD_CENTER_Z = 1.450          # glTF Y = 1.450 m
PLAQUE_FACE_Y = -0.210          # glTF Z = +0.210 m (exact flat front face)
PLAQUE_PROUD_OFFSET_M = 0.015   # Label3D proud clearance per docs/signs.md
MAX_FOOTPRINT_RADIUS_M = 1.200

# Shared textures (LOAD READ-ONLY — never create or overwrite)
TEX_FILES = {
    "weathered": "plaster_warm_wine.png",
    "granite": "rock_granite.png",
    "iron": "mat_forged_iron.png",
}

# Material definitions: (name, tex_key, sRGB tint hex, roughness)
# Calibrated against measured texture mean sRGB:
#   plaster_warm_wine.png: (0.795, 0.732, 0.620) lum=0.737
#   rock_granite.png:      (0.476, 0.506, 0.530) lum=0.501
#   mat_forged_iron.png:   (0.196, 0.260, 0.350) lum=0.253
# Effective lit-face sRGB luminance (with COLOR_0 ~0.90-0.96 sRGB):
#   SteleStone  ~ 0.54-0.59 (warm weathered carved monolith stone)
#   SteleFrame  ~ 0.60-0.65 (lighter dressed chamfered frame, sill, corbels, brow)
#   SignPlaque  ~ 0.29-0.31 (medium-dark warm slate/dressed granite for #EFE6D4 ink)
#   CairnRock   ~ 0.45-0.49 (warm-harmonized natural granite flanking cairn boulders)
#   SignIron    ~ 0.20-0.23 (dark charcoal forged-iron corner rosette studs)
MATERIAL_DEFS = [
    ("SteleStone", "weathered", 0xCCC5BC, 0.94),
    ("SteleFrame", "weathered", 0xE2DDD4, 0.92),
    ("SignPlaque", "granite", 0xAA9E91, 0.90),
    ("CairnRock", "granite", 0xFFE2BA, 0.95),
    ("SignIron", "iron", 0xE2CFC0, 0.92),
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
    earth: float = 0.0,
) -> tuple[float, float, float, float]:
    """Smooth sRGB vertex colour kept >= 0.64 so exported linear COLOR_0 stays >= 0.36."""
    v = max(0.64, min(0.99, v))
    return (
        clamp01(v - cool * 0.030 + warm * 0.022 + earth * 0.016),
        clamp01(v - cool * 0.012 + warm * 0.008 + earth * 0.004),
        clamp01(v + cool * 0.032 - warm * 0.018 - earth * 0.030),
        1.0,
    )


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
# Outward-wound per-shell BMesh builders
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
    earth_base: bool = False,
) -> tuple[float, float, float, float]:
    """Smooth position/normal-driven shading (front = -Y, up = +Z)."""
    span = max(0.05, z_hi - z_lo)
    t_z = clamp01((p.z - z_lo) / span)
    base_ao = ao_lo + (ao_hi - ao_lo) * (0.24 + 0.76 * t_z)
    up_lift = 0.054 * max(0.0, n.z)
    down_drop = 0.090 * max(0.0, -n.z)
    front_lift = 0.026 * max(0.0, -n.y)
    # Subtle side/facet contrast so sculpted rock planes turn cleanly in daylight
    side_cool = 0.45 * max(0.0, n.y) + 0.48 * max(0.0, -n.z) + 0.32 * (1.0 - t_z)
    sun_warm = 0.60 * max(0.0, n.z) + 0.36 * max(0.0, -n.y)
    earth = 0.0
    if earth_base and -0.10 <= p.z <= 0.46:
        earth = 0.62 * (1.0 - clamp01((p.z + 0.10) / 0.56))
    shade = base_ao + up_lift + front_lift - down_drop
    if p.z < 0.0:
        buried_t = clamp01(-p.z / abs(BURIED_Z0))
        shade = max(0.66, shade - 0.07 * buried_t)
        side_cool += 0.35 * buried_t
    return ao_col(shade, cool=clamp01(side_cool), warm=clamp01(sun_warm), earth=clamp01(earth))


def _tag_shell(
    faces: list[bmesh.types.BMFace],
    uv_layer,
    col_layer,
    mat_idx: int,
    uv_scale: float = 0.55,
    ao_lo: float = 0.73,
    ao_hi: float = 0.98,
    z_lo: float = BURIED_Z0,
    z_hi: float = CROWN_TOP_Z,
    uv_mode: str = "stone",
    earth_base: bool = False,
    flat_front_y: bool = False,
) -> None:
    _ensure_shell_outward(faces)
    for f in faces:
        f.material_index = mat_idx
        f.normal_update()
        n = f.normal
        # Keep planar recessed front plaque face strictly flat-shaded so
        # normals stay exact (0, -1, 0) -> glTF (0, 0, +1) with zero bend.
        if flat_front_y and n.y < -0.95:
            f.smooth = False
        else:
            f.smooth = True
        for loop in f.loops:
            p = loop.vert.co
            if uv_mode == "plaque":
                # Clean, calm, low-frequency granite grain across recessed plaque
                u = 0.14 + 0.72 * clamp01((p.x + 0.80) / 1.60)
                v = 0.16 + 0.68 * clamp01((p.z - 0.94) / 1.02)
            elif uv_mode == "stone":
                # Continuous seam-free position-based rock UV (no face-boundary jumps!)
                u = (p.x * 0.82 + p.y * 0.58) * uv_scale + 0.5
                v = (p.z * 0.88 + p.y * 0.22) * uv_scale + 0.35
            else:
                u = (p.x * 0.75 + p.y * 0.65) * uv_scale + 0.5
                v = (p.z * 0.90 + p.x * 0.20) * uv_scale + 0.5
            loop[uv_layer].uv = (u, v)
            if uv_mode == "plaque":
                tz = clamp01((p.z - 0.96) / 0.98)
                v_plaque = 0.925 + 0.050 * tz
                loop[col_layer] = ao_col(v_plaque, warm=0.22)
            else:
                loop[col_layer] = _shade_vert(
                    p, n, ao_lo, ao_hi, z_lo, z_hi, earth_base=earth_base
                )


# ---------------------------------------------------------------------------
# 1. Sculpted Heroic Tapered Stone Monolith Body
#    Wider and taller than the recessed carved frame on ALL 4 sides so the
#    frame reads as genuinely carved INTO a massive natural stone stele!
# ---------------------------------------------------------------------------


def _stele_ring_points(
    z: float,
    hw_l: float,
    hw_r: float,
    y_front: float,
    y_back: float,
    chamf_f: float,
    chamf_b: float,
    back_spine: float = 0.075,
    back_asym_x: float = -0.14,
    front_bulge: float = 0.0,
    crown_arch: float = 0.0,
    l_shoulder_z: float = 0.0,
    r_shoulder_z: float = 0.0,
) -> list[tuple[float, float, float]]:
    """Build a 12-vertex CCW cross-section ring in XY at height `z`.

    - Front face (`-Y`) stays strictly planar (`y_front`) across the recessed
      plaque backing zone (`X in [-0.88, +0.88]`), while stepping forward on
      the outer rocky flanks and lower base plinth.
    - Back face (`+Y`) forms a bold, cleaved asymmetric granite ridge so the
      rear 3/4 view reads as a monumental mountain boulder rather than a flat slab.
    - `crown_arch > 0` lifts central vertices into a broad, slightly asymmetric
      chamfered rocky crown peaking ~21 cm above the top of the carved frame!
    """
    x_fl = -hw_l + chamf_f
    x_fr = hw_r - chamf_f
    x_bl = -hw_l + chamf_b
    x_br = hw_r - chamf_b

    def _z_at(x: float, y: float) -> float:
        dz = 0.0
        if crown_arch > 0.0:
            nx = clamp01(abs(x + 0.06) / max(0.35, 0.5 * (hw_l + hw_r)))
            arch = math.cos(nx * math.pi * 0.5) ** 1.15
            ny = clamp01(abs(y) / max(0.14, max(abs(y_front), abs(y_back))))
            dz += crown_arch * arch - 0.025 * (ny ** 2)
        if x < -0.55:
            dz += l_shoulder_z * clamp01((-x - 0.55) / 0.45)
        elif x > 0.55:
            dz += r_shoulder_z * clamp01((x - 0.55) / 0.45)
        return z + dz

    raw_xy = [
        (x_fl, y_front),                                            # 0: front-left chamfer
        (-hw_l * 0.42, y_front - front_bulge),                      # 1: front mid-left
        (hw_r * 0.42, y_front - front_bulge),                       # 2: front mid-right
        (x_fr, y_front),                                            # 3: front-right chamfer
        (hw_r, y_front + chamf_f * 0.88),                           # 4: right front corner
        (hw_r * 0.96, y_back - chamf_b * 0.90),                     # 5: right back corner
        (x_br, y_back),                                             # 6: back-right chamfer
        (hw_r * 0.30, y_back + back_spine * 0.72),                  # 7: back right cleave
        (back_asym_x, y_back + back_spine * 1.18),                  # 8: bold dorsal rock ridge
        (x_bl, y_back),                                             # 9: back-left chamfer
        (-hw_l * 0.96, y_back - chamf_b * 0.90),                    # 10: left back corner
        (-hw_l, y_front + chamf_f * 0.88),                          # 11: left front corner
    ]
    return [(x, y, _z_at(x, y)) for x, y in raw_xy]


def add_stele_monolith(
    bm: bmesh.types.BMesh, uv_layer, col_layer, stone_idx: int
) -> None:
    """Heroic tapered carved-stone stele monolith (Z = -0.90 .. +2.22 m).

    Stays wider than the carved frame (`±0.862 m`) all the way up to `Z = 2.01 m`
    (`±0.93..0.98 m`), then tapers & arches boldly into a broad chamfered rocky
    crown peaking at `Z ~ 2.22 m` well above the carved frame!
    """
    specs = [
        # (z, hw_l, hw_r, y_front, y_back, chamf_f, chamf_b, spine, back_asym_x, f_bulge, arch, l_dz, r_dz)
        (BURIED_Z0, 1.055, 1.045, -0.355, 0.365, 0.14, 0.18, 0.080, -0.14, 0.025, 0.000, 0.00, 0.00),
        (-0.20,     1.015, 1.005, -0.330, 0.340, 0.13, 0.17, 0.082, -0.14, 0.022, 0.000, 0.00, 0.00),
        (0.00,      0.990, 0.980, -0.312, 0.322, 0.13, 0.16, 0.085, -0.14, 0.020, 0.000, 0.00, 0.00),
        # Stepped rough-hewn lower rock plinth shoulder
        (0.42,      0.985, 0.968, -0.292, 0.308, 0.12, 0.16, 0.092, -0.15, 0.016, 0.000, 0.02, -0.01),
        (0.50,      0.958, 0.952, -0.248, 0.290, 0.12, 0.15, 0.095, -0.15, 0.008, 0.000, 0.01, 0.00),
        # Plaque-body flanks: strictly behind plaque (-0.188 > -0.210) & wider than frame!
        (0.84,      0.962, 0.955, -0.188, 0.285, 0.11, 0.15, 0.098, -0.14, 0.000, 0.000, 0.00, 0.01),
        (1.25,      0.975, 0.950, -0.186, 0.272, 0.11, 0.15, 0.092, -0.12, 0.000, 0.000, 0.02, -0.01),
        (1.68,      0.952, 0.962, -0.186, 0.252, 0.11, 0.15, 0.082, -0.10, 0.000, 0.000, -0.01, 0.02),
        (2.01,      0.930, 0.922, -0.188, 0.228, 0.12, 0.15, 0.068, -0.08, 0.000, 0.045, -0.01, -0.02),
        # Heroic chamfered & arched rocky monolith crown rising cleanly above the frame!
        (2.09,      0.815, 0.790, -0.172, 0.195, 0.14, 0.15, 0.048, -0.06, 0.000, 0.115, -0.02, -0.03),
        (2.12,      0.610, 0.585, -0.120, 0.138, 0.12, 0.13, 0.028, -0.05, 0.000, 0.095, 0.00, 0.00),
    ]

    rings = [
        [bm.verts.new(pt) for pt in _stele_ring_points(*sp)]
        for sp in specs
    ]
    n = len(rings[0])
    bot_c = bm.verts.new((0.0, 0.0, BURIED_Z0))
    top_r = rings[-1]
    top_cx = sum(v.co.x for v in top_r) / n
    top_cy = sum(v.co.y for v in top_r) / n
    top_cz = max(v.co.z for v in top_r) + 0.016
    top_c = bm.verts.new((top_cx, top_cy, top_cz))

    faces = []
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((bot_c, rings[0][j], rings[0][i])))
        faces.append(bm.faces.new((top_c, top_r[i], top_r[j])))
    for ri in range(len(rings) - 1):
        ra, rb = rings[ri], rings[ri + 1]
        for i in range(n):
            j = (i + 1) % n
            faces.append(bm.faces.new((ra[i], ra[j], rb[j], rb[i])))

    _tag_shell(
        faces, uv_layer, col_layer, stone_idx,
        uv_scale=0.52, ao_lo=0.72, ao_hi=0.97,
        z_lo=BURIED_Z0, z_hi=CROWN_TOP_Z,
        uv_mode="stone", earth_base=True,
    )


# ---------------------------------------------------------------------------
# 2. Carved Recessed Smooth Plaque, Inset Chamfered Frame, Sill, Corbels & Studs
# ---------------------------------------------------------------------------


def add_box_shell(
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
    uv_scale: float = 0.55,
    ao_lo: float = 0.80,
    ao_hi: float = 0.98,
    uv_mode: str = "stone",
    flat_front_y: bool = False,
) -> None:
    """Closed axis-aligned rectangular solid (strictly outward-wound)."""
    v = [
        bm.verts.new((x0, y0, z0)),  # 0
        bm.verts.new((x1, y0, z0)),  # 1
        bm.verts.new((x1, y1, z0)),  # 2
        bm.verts.new((x0, y1, z0)),  # 3
        bm.verts.new((x0, y0, z1)),  # 4
        bm.verts.new((x1, y0, z1)),  # 5
        bm.verts.new((x1, y1, z1)),  # 6
        bm.verts.new((x0, y1, z1)),  # 7
    ]
    faces = [
        bm.faces.new((v[0], v[3], v[2], v[1])),  # -Z bottom
        bm.faces.new((v[4], v[5], v[6], v[7])),  # +Z top
        bm.faces.new((v[0], v[1], v[5], v[4])),  # -Y front (glTF +Z)
        bm.faces.new((v[2], v[3], v[7], v[6])),  # +Y back  (glTF -Z)
        bm.faces.new((v[3], v[0], v[4], v[7])),  # -X left
        bm.faces.new((v[1], v[2], v[6], v[5])),  # +X right
    ]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=z0, z_hi=z1, uv_mode=uv_mode, flat_front_y=flat_front_y,
    )


def add_chamfered_slab_y(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cz: float,
    w_front: float,
    h_front: float,
    w_back: float,
    h_back: float,
    y_front: float,
    y_mid: float,
    y_back: float,
    corner_c: float = 0.03,
    uv_scale: float = 0.55,
    ao_lo: float = 0.80,
    ao_hi: float = 0.99,
    uv_mode: str = "stone",
    earth_base: bool = False,
) -> None:
    """Closed 8-sided chamfered architectural block extruded along Y (front at y_front)."""
    def _oct_xz(w: float, h: float, c: float, y: float) -> list[bmesh.types.BMVert]:
        hx, hz = w * 0.5, h * 0.5
        c = min(c, hx * 0.75, hz * 0.75)
        pts = [
            (cx - hx + c, y, cz - hz),
            (cx + hx - c, y, cz - hz),
            (cx + hx, y, cz - hz + c),
            (cx + hx, y, cz + hz - c),
            (cx + hx - c, y, cz + hz),
            (cx - hx + c, y, cz + hz),
            (cx - hx, y, cz + hz - c),
            (cx - hx, y, cz - hz + c),
        ]
        return [bm.verts.new(p) for p in pts]

    rf = _oct_xz(w_front, h_front, corner_c * 0.8, y_front)
    rm = _oct_xz(w_back, h_back, corner_c, y_mid)
    rb = _oct_xz(w_back, h_back, corner_c, y_back)
    n = len(rf)
    faces = [
        bm.faces.new(tuple(rf)),            # front cap (-Y normal)
        bm.faces.new(tuple(reversed(rb))),  # back cap (+Y normal)
    ]
    for ra, rc in ((rf, rm), (rm, rb)):
        for i in range(n):
            j = (i + 1) % n
            faces.append(bm.faces.new((ra[i], rc[i], rc[j], ra[j])))
    zs = [v.co.z for v in rf + rm + rb]
    _tag_shell(
        faces, uv_layer, col_layer, mat_idx,
        uv_scale=uv_scale, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs), uv_mode=uv_mode, earth_base=earth_base,
    )


def add_mitered_chamfer_frame(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    frame_idx: int,
) -> None:
    """Single closed, manifold, outward-wound mitered carved stone surround frame
    recessed cleanly *inside* the broader stone monolith face (genus-1 torus).

    Inner clear opening: 1.540 x 0.940 m (2.0 cm breathing room outside the
    exact 1.500 x 0.900 m text box). Outer border (`±0.862 m`, `Z <= 2.012 m`)
    stays comfortably inset inside the monolith flanks (`±0.94..0.97 m`) and
    beneath the arched rocky crown (`Z = 2.22 m`).
    """
    cz = BOARD_CENTER_Z
    profile_loops = [
        (0.770, 0.470, -0.204),  # 0: inner recess edge (tucks 6 mm past plaque -0.210)
        (0.808, 0.508, -0.268),  # 1: inner proud bevel lip (bold 6.4 cm deep carved recess!)
        (0.862, 0.562, -0.268),  # 2: outer proud frame face (5.4 cm dressed border)
        (0.892, 0.592, -0.222),  # 3: outer chamfer blending into monolith face
        (0.892, 0.592, -0.150),  # 4: back outer return embedded solidly into monolith
        (0.770, 0.470, -0.150),  # 5: back inner return embedded behind plaque
    ]

    corner_signs = [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)]
    grid: list[list[bmesh.types.BMVert]] = []
    for sx, sz in corner_signs:
        ring = [
            bm.verts.new((sx * hx, y, cz + sz * hz))
            for (hx, hz, y) in profile_loops
        ]
        grid.append(ring)

    faces: list[bmesh.types.BMFace] = []
    m = len(profile_loops)
    for ci in range(4):
        cj = (ci + 1) % 4
        ra, rb = grid[ci], grid[cj]
        for pi in range(m):
            pj = (pi + 1) % m
            faces.append(bm.faces.new((ra[pi], rb[pi], rb[pj], ra[pj])))

    _tag_shell(
        faces, uv_layer, col_layer, frame_idx,
        uv_scale=0.55, ao_lo=0.84, ao_hi=0.99,
        z_lo=cz - 0.60, z_hi=cz + 0.60,
        uv_mode="stone",
    )


def add_plaque_and_carved_trim(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    frame_idx: int,
    plaque_idx: int,
    iron_idx: int,
) -> None:
    """Recessed smooth blank slate plaque + inset chamfered frame + sill + corbels + studs."""
    cz = BOARD_CENTER_Z

    # 1. Recessed smooth dressed dark-slate plaque slab (exact front face at Y = -0.210 m)
    add_box_shell(
        bm, uv_layer, col_layer, plaque_idx,
        x0=-0.785, x1=0.785,
        y0=PLAQUE_FACE_Y, y1=-0.140,
        z0=cz - 0.485, z1=cz + 0.485,
        uv_scale=0.50, ao_lo=0.92, ao_hi=0.98,
        uv_mode="plaque", flat_front_y=True,
    )

    # 2. Bold continuous mitered chamfered stone surround frame (inset within monolith)
    add_mitered_chamfer_frame(bm, uv_layer, col_layer, frame_idx)

    # 3. Carved stepped stone sill ledge beneath the frame (Z = 0.780 .. 0.875 m)
    add_chamfered_slab_y(
        bm, uv_layer, col_layer, frame_idx,
        cx=0.0, cz=0.828,
        w_front=1.74, h_front=0.068,
        w_back=1.82, h_back=0.105,
        y_front=-0.296, y_mid=-0.264, y_back=-0.165,
        corner_c=0.026, uv_scale=0.55, ao_lo=0.80, ao_hi=0.98, uv_mode="stone",
    )

    # 4. Twin carved stone corbel blocks supporting the sill ledge (breaks up lower front face!)
    for sx in (-1.0, 1.0):
        add_chamfered_slab_y(
            bm, uv_layer, col_layer, frame_idx,
            cx=sx * 0.56, cz=0.695,
            w_front=0.18, h_front=0.15,
            w_back=0.24, h_back=0.20,
            y_front=-0.278, y_mid=-0.250, y_back=-0.165,
            corner_c=0.024, uv_scale=0.55, ao_lo=0.78, ao_hi=0.96, uv_mode="stone",
        )

    # 5. Subtle carved keystone crest tab crowning the top frame bar (strictly under monolith arch)
    add_chamfered_slab_y(
        bm, uv_layer, col_layer, frame_idx,
        cx=0.0, cz=2.035,
        w_front=0.46, h_front=0.072,
        w_back=0.56, h_back=0.112,
        y_front=-0.284, y_mid=-0.252, y_back=-0.160,
        corner_c=0.026, uv_scale=0.55, ao_lo=0.86, ao_hi=0.99, uv_mode="stone",
    )

    # 6. Four subtle dark forged-iron corner rosette studs mounted on the proud mitered frame corners
    #    Centers at (X = +/-0.835, Z = 1.45 +/- 0.535) -> strictly outside the 1.54 x 0.94 m
    #    plaque recess and 1.50 x 0.90 m text zone!
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            add_chamfered_slab_y(
                bm, uv_layer, col_layer, iron_idx,
                cx=sx * 0.835, cz=cz + sz * 0.535,
                w_front=0.032, h_front=0.032,
                w_back=0.046, h_back=0.046,
                y_front=-0.282, y_mid=-0.273, y_back=-0.252,
                corner_c=0.012, uv_scale=1.60, ao_lo=0.82, ao_hi=0.98, uv_mode="world",
            )

    # 7. Ground-line stepped dressed stone pedestal apron across the lower front base (Z = -0.90..+0.36 m)
    #    Tucks snugly between the flanking cairn boulders and seats deep to -0.90 m.
    add_chamfered_slab_y(
        bm, uv_layer, col_layer, frame_idx,
        cx=0.0, cz=-0.270,
        w_front=1.34, h_front=1.22,
        w_back=1.48, h_back=1.26,
        y_front=-0.352, y_mid=-0.315, y_back=-0.180,
        corner_c=0.045, uv_scale=0.50, ao_lo=0.72, ao_hi=0.94,
        uv_mode="stone", earth_base=True,
    )


# ---------------------------------------------------------------------------
# 3. Stylized Cleaved Cairn Boulders (Broad Flared Bedrock Skirts — Zero Mushroom Stems!)
# ---------------------------------------------------------------------------


def add_cleaved_boulder(
    bm_target: bmesh.types.BMesh,
    uv_layer_target,
    col_layer_target,
    mat_idx: int,
    center: tuple[float, float, float],
    radii: tuple[float, float, float],
    rot_deg: tuple[float, float, float],
    cuts: list[tuple[tuple[float, float, float], float]],
    buried_to_z0: bool = False,
    skirt_cut_z: float = 0.08,
    bevel_w: float = 0.020,
    ao_lo: float = 0.72,
    ao_hi: float = 0.96,
) -> None:
    """Build one sculpted, cleaved stylized rock boulder via deterministic
    half-space fracture planes (`bisect_plane` + cap) + 1-segment chamfer bevel.

    For ground-contacting boulders (`buried_to_z0=True`), slices right at the
    broad equatorial girth (`skirt_cut_z > 0`) and flares the bedrock skirt
    WIDER as it descends to `BURIED_Z0` (`-0.90 m`) so on a 35 deg slope it
    reads as a solid embedded rock outcrop — never a pinched mushroom stem!
    """
    b = bmesh.new()
    bmesh.ops.create_icosphere(b, subdivisions=2, radius=1.0)
    rx, ry, rz = radii
    for v in b.verts:
        v.co.x *= rx
        v.co.y *= ry
        v.co.z *= rz

    for n_raw, frac in cuts:
        nv = Vector(n_raw).normalized()
        max_proj = max(v.co.dot(nv) for v in b.verts)
        plane_co = nv * (max_proj * frac)
        geom = list(b.verts) + list(b.edges) + list(b.faces)
        res = bmesh.ops.bisect_plane(
            b, geom=geom, plane_co=plane_co, plane_no=nv,
            clear_outer=True, clear_inner=False,
        )
        cut_edges = [g for g in res["geom_cut"] if isinstance(g, bmesh.types.BMEdge)]
        if cut_edges:
            bmesh.ops.contextual_create(b, geom=cut_edges)

    rot_m = (
        Matrix.Rotation(math.radians(rot_deg[2]), 4, "Z")
        @ Matrix.Rotation(math.radians(rot_deg[1]), 4, "Y")
        @ Matrix.Rotation(math.radians(rot_deg[0]), 4, "X")
    )
    xform = Matrix.Translation(center) @ rot_m
    bmesh.ops.transform(b, matrix=xform, verts=list(b.verts))

    bmesh.ops.remove_doubles(b, verts=list(b.verts), dist=5e-4)
    bmesh.ops.recalc_face_normals(b, faces=list(b.faces))
    sharp_edges = [
        e for e in b.edges
        if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > math.radians(34.0)
    ]
    if sharp_edges and bevel_w > 0.0:
        bmesh.ops.bevel(
            b, geom=sharp_edges, offset=bevel_w, segments=1,
            affect="EDGES", clamp_overlap=True,
        )
        bmesh.ops.remove_doubles(b, verts=list(b.verts), dist=5e-4)

    if buried_to_z0:
        # Slice at the boulder's broad girth (`skirt_cut_z`) and stitch a flared
        # two-tier bedrock skirt down to BURIED_Z0 (-0.90 m) with closed cap.
        geom = list(b.verts) + list(b.edges) + list(b.faces)
        bmesh.ops.bisect_plane(
            b, geom=geom,
            plane_co=Vector((0.0, 0.0, skirt_cut_z)),
            plane_no=Vector((0.0, 0.0, -1.0)),
            clear_outer=True, clear_inner=False,
        )
        bmesh.ops.remove_doubles(b, verts=list(b.verts), dist=5e-4)
        b_edges = [e for e in b.edges if len(e.link_faces) == 1]
        if b_edges:
            adj: dict[bmesh.types.BMVert, list[bmesh.types.BMVert]] = defaultdict(list)
            for e in b_edges:
                v0, v1 = e.verts[0], e.verts[1]
                adj[v0].append(v1)
                adj[v1].append(v0)
            start = b_edges[0].verts[0]
            loop_top = [start]
            prev = None
            cur = start
            while True:
                nbs = [v for v in adj[cur] if v != prev]
                if not nbs or nbs[0] == start:
                    break
                prev, cur = cur, nbs[0]
                loop_top.append(cur)

            cx, cy, _ = center
            loop_mid = []
            loop_bot = []
            for v in loop_top:
                # Mid ring at Z = -0.18 m flares gently outward like seated rock
                mx = cx + (v.co.x - cx) * 1.10
                my = cy + (v.co.y - cy) * 1.10
                # Also pull inner vertices slightly toward stele core (0, 0) so
                # skirt merges solidly into the monolith base on steep slopes!
                r_m = math.hypot(mx, my)
                if r_m > 1.155:
                    sc = 1.155 / r_m
                    mx *= sc
                    my *= sc
                loop_mid.append(b.verts.new((mx, my, -0.18)))

                bx = cx + (v.co.x - cx) * 1.16
                by = cy + (v.co.y - cy) * 1.16
                r_b = math.hypot(bx, by)
                if r_b > 1.165:
                    sc = 1.165 / r_b
                    bx *= sc
                    by *= sc
                loop_bot.append(b.verts.new((bx, by, BURIED_Z0)))

            bot_cx = sum(v.co.x for v in loop_bot) / len(loop_bot)
            bot_cy = sum(v.co.y for v in loop_bot) / len(loop_bot)
            bot_c = b.verts.new((bot_cx, bot_cy, BURIED_Z0))
            m_loop = len(loop_top)
            for i in range(m_loop):
                j = (i + 1) % m_loop
                b.faces.new((loop_top[i], loop_top[j], loop_mid[j], loop_mid[i]))
                b.faces.new((loop_mid[i], loop_mid[j], loop_bot[j], loop_bot[i]))
                b.faces.new((bot_c, loop_bot[j], loop_bot[i]))

    for v in b.verts:
        r_xy = math.hypot(v.co.x, v.co.y)
        if r_xy > 1.175:
            sc = 1.175 / r_xy
            v.co.x *= sc
            v.co.y *= sc

    bmesh.ops.triangulate(b, faces=list(b.faces))
    bmesh.ops.recalc_face_normals(b, faces=list(b.faces))

    vmap: dict[bmesh.types.BMVert, bmesh.types.BMVert] = {}
    for v in b.verts:
        vmap[v] = bm_target.verts.new(v.co)
    new_faces: list[bmesh.types.BMFace] = []
    for f in b.faces:
        try:
            nf = bm_target.faces.new(tuple(vmap[v] for v in f.verts))
            new_faces.append(nf)
        except ValueError:
            pass
    b.free()

    zs = [v.co.z for v in vmap.values()]
    _tag_shell(
        new_faces, uv_layer_target, col_layer_target, mat_idx,
        uv_scale=0.65, ao_lo=ao_lo, ao_hi=ao_hi,
        z_lo=min(zs), z_hi=max(zs),
        uv_mode="world", earth_base=True,
    )


def add_cairn_boulders(
    bm: bmesh.types.BMesh, uv_layer, col_layer, cairn_idx: int
) -> None:
    """Flanking nested stacked trail-cairn boulders anchoring the monolith base."""
    # 1. Left (-X) broad anchor boulder tucked into the monolith haunch (flared skirt to -0.90 m)
    add_cleaved_boulder(
        bm, uv_layer, col_layer, cairn_idx,
        center=(-0.82, -0.14, 0.14),
        radii=(0.35, 0.30, 0.30),
        rot_deg=(3.0, -5.0, 16.0),
        cuts=[
            ((0.0, 0.0, 1.0), 0.78),
            ((-0.8, -0.4, 0.5), 0.80),
            ((-0.5, 0.7, 0.4), 0.82),
            ((0.2, -0.9, 0.3), 0.82),
            ((-0.9, 0.1, -0.1), 0.85),
        ],
        buried_to_z0=True, skirt_cut_z=0.10, bevel_w=0.022, ao_lo=0.73, ao_hi=0.95,
    )

    # 2. Left (-X) nested flat-bedded middle trail-cairn stone perched atop boulder #1
    add_cleaved_boulder(
        bm, uv_layer, col_layer, cairn_idx,
        center=(-0.81, -0.12, 0.46),
        radii=(0.25, 0.22, 0.15),
        rot_deg=(-4.0, 6.0, -14.0),
        cuts=[
            ((0.0, 0.0, 1.0), 0.74),
            ((0.0, 0.0, -1.0), 0.76),
            ((-0.7, -0.6, 0.35), 0.80),
            ((0.6, 0.5, 0.45), 0.82),
            ((-0.3, 0.8, 0.2), 0.84),
        ],
        buried_to_z0=False, bevel_w=0.018, ao_lo=0.78, ao_hi=0.97,
    )

    # 3. Left (-X) chunky rounded-cleaved capstone crowning the 3-stone trail cairn
    add_cleaved_boulder(
        bm, uv_layer, col_layer, cairn_idx,
        center=(-0.80, -0.11, 0.65),
        radii=(0.17, 0.15, 0.11),
        rot_deg=(3.0, -4.0, 18.0),
        cuts=[
            ((0.0, 0.0, 1.0), 0.84),
            ((0.0, 0.0, -1.0), 0.84),
            ((-0.7, -0.6, 0.3), 0.86),
            ((0.7, 0.5, 0.3), 0.86),
        ],
        buried_to_z0=False, bevel_w=0.012, ao_lo=0.82, ao_hi=0.99,
    )

    # 4. Right (+X) broad bedrock shoulder boulder hugging right haunch (flared skirt to -0.90 m)
    add_cleaved_boulder(
        bm, uv_layer, col_layer, cairn_idx,
        center=(0.82, -0.12, 0.16),
        radii=(0.35, 0.31, 0.35),
        rot_deg=(-3.0, 6.0, -18.0),
        cuts=[
            ((0.15, 0.1, 1.0), 0.80),
            ((0.8, -0.5, 0.45), 0.80),
            ((0.5, 0.7, 0.5), 0.82),
            ((-0.2, -0.9, 0.3), 0.82),
            ((0.9, 0.1, -0.1), 0.85),
        ],
        buried_to_z0=True, skirt_cut_z=0.12, bevel_w=0.024, ao_lo=0.73, ao_hi=0.96,
    )

    # 5. Front-right nestled verge boulder grounding the front plinth corner (flared skirt to -0.90 m)
    add_cleaved_boulder(
        bm, uv_layer, col_layer, cairn_idx,
        center=(0.56, -0.34, 0.08),
        radii=(0.27, 0.22, 0.21),
        rot_deg=(4.0, -4.0, 24.0),
        cuts=[
            ((0.0, -0.15, 1.0), 0.76),
            ((0.7, -0.6, 0.4), 0.82),
            ((-0.6, -0.7, 0.4), 0.82),
        ],
        buried_to_z0=True, skirt_cut_z=0.06, bevel_w=0.018, ao_lo=0.74, ao_hi=0.96,
    )

    # 6. Rear-left backing boulder anchoring the rear 3/4 silhouette (flared skirt to -0.90 m)
    add_cleaved_boulder(
        bm, uv_layer, col_layer, cairn_idx,
        center=(-0.56, 0.30, 0.14),
        radii=(0.30, 0.26, 0.28),
        rot_deg=(-4.0, 5.0, -24.0),
        cuts=[
            ((-0.1, 0.2, 1.0), 0.78),
            ((-0.7, 0.6, 0.4), 0.80),
            ((0.5, 0.7, 0.5), 0.82),
        ],
        buried_to_z0=True, skirt_cut_z=0.10, bevel_w=0.020, ao_lo=0.71, ao_hi=0.93,
    )


# ---------------------------------------------------------------------------
# Full Asset Assembly
# ---------------------------------------------------------------------------


def build_rock_sign(
    mats: list[bpy.types.Material], m: dict[str, int]
) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("COLOR_0")

    add_stele_monolith(bm, uv_layer, col_layer, m["SteleStone"])
    add_plaque_and_carved_trim(
        bm, uv_layer, col_layer,
        frame_idx=m["SteleFrame"],
        plaque_idx=m["SignPlaque"],
        iron_idx=m["SignIron"],
    )
    add_cairn_boulders(bm, uv_layer, col_layer, m["CairnRock"])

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

    # Selective sharp creases at 38 deg: crisply separates chamfered stone frame,
    # plaque recess, monolith rock shoulders, and boulder cleavage arêtes while
    # keeping gently curved rock crowns smooth.
    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.split_angle = math.radians(38.0)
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

    # Deduplicate images[] and rewrite URIs to canonical ../textures/<file>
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

    # Remap & deduplicate textures[]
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
        assert 0.89 <= rough <= 0.97, f"Unexpected roughnessFactor: {rough}"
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

    plaque_front_zs: list[float] = []
    plaque_front_xs: list[float] = []
    plaque_front_ys: list[float] = []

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

                if mat_name == "SignPlaque" and navg[2] > 2.8:
                    for p in (p0, p1, p2):
                        plaque_front_xs.append(p[0])
                        plaque_front_ys.append(p[1])
                        plaque_front_zs.append(p[2])

            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
                max_r = max(max_r, math.hypot(p[0], p[2]))
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"normal mismatches: {normal_mismatches}"
    assert plaque_front_zs, "SignPlaque +Z front face not found in exported glTF!"
    plaque_z_min, plaque_z_max = min(plaque_front_zs), max(plaque_front_zs)
    assert abs(plaque_z_max - plaque_z_min) < 1e-4, (
        f"Plaque front face is not flat: Z in [{plaque_z_min:.5f}, {plaque_z_max:.5f}]"
    )
    plaque_z_gltf = 0.5 * (plaque_z_min + plaque_z_max)
    assert abs(plaque_z_gltf - (-PLAQUE_FACE_Y)) < 1e-3, (
        f"Expected plaque front Z={-PLAQUE_FACE_Y:.3f}, got {plaque_z_gltf:.4f}"
    )
    assert min(plaque_front_xs) <= -BOARD_WIDTH_M * 0.5 and max(plaque_front_xs) >= BOARD_WIDTH_M * 0.5
    assert (
        min(plaque_front_ys) <= BOARD_CENTER_Z - BOARD_HEIGHT_M * 0.5
        and max(plaque_front_ys) >= BOARD_CENTER_Z + BOARD_HEIGHT_M * 0.5
    )

    tx_half = BOARD_WIDTH_M * 0.5
    ty_lo = BOARD_CENTER_Z - BOARD_HEIGHT_M * 0.5
    ty_hi = BOARD_CENTER_Z + BOARD_HEIGHT_M * 0.5
    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            mat_name = doc["materials"][prim["material"]]["name"]
            if mat_name == "SignPlaque":
                continue
            pos = _read_accessor(doc, blob, prim["attributes"]["POSITION"])
            for p in pos:
                if abs(p[0]) < tx_half - 1e-3 and ty_lo + 1e-3 < p[1] < ty_hi - 1e-3:
                    assert p[2] < plaque_z_gltf - 1e-3, (
                        f"Material '{mat_name}' intrudes into blank text zone at {p}"
                    )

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
    assert open_shells == 0, f"Unexpected open shells: {open_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 below linear floor: {min_c0:.4f}"
    assert min_c0 < 0.90, f"COLOR_0 looks fake-white: min={min_c0:.4f}"
    assert abs(mn[1] - BURIED_Z0) < 1e-3, f"Expected buried depth {BURIED_Z0}, got {mn[1]:.4f}"
    assert max_r <= MAX_FOOTPRINT_RADIUS_M, (
        f"Footprint radius {max_r:.3f} m exceeds {MAX_FOOTPRINT_RADIUS_M:.3f} m clearance!"
    )

    return {
        "tris": total_tris,
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "height_above_ground": mx[1],
        "footprint_radius": max_r,
        "plaque_face_z_gltf": plaque_z_gltf,
        "plaque_label_z_gltf": plaque_z_gltf + PLAQUE_PROUD_OFFSET_M,
        "plaque_center_y_gltf": 0.5 * (min(plaque_front_ys) + max(plaque_front_ys)),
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
# 4-Panel Cycles Contact Sheet Preview (1280x800)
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
    world = scene.world or bpy.data.worlds.new("SignRockPreviewWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")

    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0xB8D2DE)
    ramp.color_ramp.elements[1].position = 0.50
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x3E7BB0)

    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.92
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Warm sun shining from front-left-above (-X, -Y, +Z) onto the Blender -Y front plaque
    sun_d = bpy.data.lights.new("SunKey", type="SUN")
    sun_d.energy = 3.10
    sun_d.color = (1.0, 0.96, 0.89)
    sun_d.angle = math.radians(1.6)
    sun_o = bpy.data.objects.new("SunKey", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = (
        Vector((0.48, 0.62, -0.62)).normalized().to_track_quat("-Z", "Y").to_euler()
    )

    # Cool sky bounce fill from rear-right (+X, +Y, +Z)
    fill_d = bpy.data.lights.new("SkyFill", type="SUN")
    fill_d.energy = 1.15
    fill_d.color = (0.76, 0.87, 1.0)
    fill_o = bpy.data.objects.new("SkyFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = (
        Vector((-0.55, -0.52, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()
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

    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_verge_ground"
    ground.data.materials.append(
        _make_flat_mat("_VergeMat", hex_lin_rgba(0x9E8768), alpha=1.0)
    )

    bpy.ops.mesh.primitive_plane_add(size=36.0, location=(0.0, 0.0, 0.0))
    slope35 = bpy.context.active_object
    slope35.name = "_preview_slope_35deg"
    slope35.rotation_euler = (0.0, math.radians(35.0), 0.0)
    slope35.data.materials.append(
        _make_flat_mat("_SlopeMat", hex_lin_rgba(0x8C7B5E), alpha=1.0)
    )
    slope35.hide_render = True

    cam_d = bpy.data.cameras.new("PreviewCam")
    cam_o = bpy.data.objects.new("PreviewCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]

    # Panel 1 (Top-Left): Front-Left 3/4 view (full monolith + stacked cairn on flat verge)
    ground.hide_render = False
    slope35.hide_render = True
    _render_panel(scene, cam_o, (-2.40, -3.65, 1.66), (0.0, 0.0, 1.08), 36.0, pw, ph, tmp[0])

    # Panel 2 (Top-Right): Tight Front-On Close-up of recessed flat blank slate plaque & crown
    _render_panel(scene, cam_o, (0.0, -3.30, 1.48), (0.0, -0.20, 1.48), 44.0, pw, ph, tmp[1])

    # Panel 3 (Bottom-Left): Rear 3/4 view (sculpted granite monolith back & flanking boulders)
    _render_panel(scene, cam_o, (2.50, 3.75, 1.68), (0.0, 0.0, 1.08), 36.0, pw, ph, tmp[2])

    # Panel 4 (Bottom-Right): 35 deg slope grounding check (verifying broad flared outcrops!)
    ground.hide_render = True
    slope35.hide_render = False
    _render_panel(scene, cam_o, (1.70, -4.45, 1.45), (0.0, 0.0, 0.88), 32.0, pw, ph, tmp[3])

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
    obj = build_rock_sign(mats, idx_by_name)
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
    print(f"AABB min (glTF):  X={mn[0]:.4f} Y={mn[1]:.4f} Z={mn[2]:.4f}")
    print(f"AABB max (glTF):  X={mx[0]:.4f} Y={mx[1]:.4f} Z={mx[2]:.4f}")
    print(
        f"Size (W x H x D): {sz[0]:.4f} x {sz[1]:.4f} x {sz[2]:.4f} m "
        f"(above Y=0: {stats['height_above_ground']:.4f} m, buried: {mn[1]:.4f} m)"
    )
    print(f"Footprint radius: {stats['footprint_radius']:.4f} m (limit <= {MAX_FOOTPRINT_RADIUS_M:.2f} m)")
    print(
        f"Plaque face glTF: center_y_m={stats['plaque_center_y_gltf']:.4f}, "
        f"surface_z_m={stats['plaque_face_z_gltf']:.4f}, "
        f"front_face_z_m(+0.015)={stats['plaque_label_z_gltf']:.4f}, "
        f"back_face_z_m=None"
    )
    print(
        f"Text zone:        board_width_m={BOARD_WIDTH_M:.3f}, "
        f"board_height_m={BOARD_HEIGHT_M:.3f}"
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
