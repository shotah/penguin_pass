# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (High-Detail Polish) for `pp_snow_pole_marker` (Alpine Winter Snow-Depth Road Guide Pole).

Classic Swiss/Austrian tall orange-and-slate banded winter snow-plow guide pole
(3.20 m above Z = 0.0) lining high-altitude snowy road verges (> 500 m elevation
on Act 3 & Act 4).

Structural contract (Blender Z-up, 1 unit = 1 m; front reflector faces +Y -> glTF -Z):
- Footprint: ~0.28 x 0.28 m chamfered forged-iron base socket collar at Z = 0.0.
- Height above Z = 0.0: 3.200 m (total AABB height 4.000 m including buried footing).
- Buried footing: solid chamfered forged-iron socket extending cleanly down to
  Z = -0.800 m with a closed downward bottom cap (`origin_at_base: false`,
  `lift_m: 0.0`) so it never hovers on 35 deg snowy slopes, anchored by forged-iron
  hex clamp bolt / pin bosses at Z = 0.180 m.
- Tapered octagonal timber guide pole (~0.112 m base diameter tapering to ~0.086 m
  at top) with a crisp proud chamfered weathered-timber collar ring directly above
  the iron base socket, bold matte alpine signal-orange shaft (`#E87838`), and
  three dark-slate snow-depth measurement bands (`#2D384B`, sRGB luminance >= 0.18)
  with subtle 3.8 mm raised/beveled painted-collar steps across Z = 1.66..2.82 m
  that catch grazing alpine sun along the shaft.
- Forged-iron top cap mounting bracket (Z = 2.89..2.985 m) with hex clamp bolt /
  pin bosses at Z = 2.936 m, supporting a chamfered angled top marker paddle /
  reflector cap (Z = 2.95..3.20 m) crowned with a pitched snow-shedding ridge bevel
  and warm snow-cream (`#F2ECE0`) beveled reflector plaques framed in signal-orange
  (`#E87838`) on both hero +Y (glTF -Z) and reverse -Y (glTF +Z) faces.
- Shared read-only textures (never created or overwritten; deduplicated 1:1 in
  glTF `images[]` and `textures[]`):
    - `../textures/mat_alpine_wood.png`
    - `../textures/road_props_paint.png`
    - `../textures/mat_forged_iron.png`
- Strictly outward-wound closed manifold shells (never calls global
  `bmesh.ops.recalc_face_normals`), smooth shading by default with selective
  48 deg `EDGE_SPLIT` creases, linear `COLOR_0 >= 0.27`, zero `COLOR_1`,
  `alphaMode: "OPAQUE"`, `doubleSided: false`, `roughnessFactor: 0.96`,
  `metallicFactor: 0.0`, `specularFactor: 0.0`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_snow_pole_marker.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
from collections import defaultdict

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_snow_pole_marker"

BURIED_Z0 = -0.800
TOP_Z1 = 3.200

TEX_WOOD = "mat_alpine_wood.png"
TEX_PAINT = "road_props_paint.png"
TEX_IRON = "mat_forged_iron.png"

TEX_FILES = {
    "wood": TEX_WOOD,
    "paint": TEX_PAINT,
    "iron": TEX_IRON,
}

# Material slots: (name, tex_key, optional sRGB tint hex for baseColorFactor)
# Note: Keeping hue in baseColorFactor + shared matte texture keeps linear COLOR_0
# strictly >= 0.27 across every vertex (smooth AO only) while delivering crisp
# alpine signal-orange (#E87838), dark-slate (#2D384B, luma 0.216 >= 0.18), and
# warm snow-cream (#F2ECE0).
MAT_IRON = 0
MAT_WOOD = 1
MAT_ORANGE = 2
MAT_SLATE = 3
MAT_CREAM = 4

MATERIAL_DEFS: list[tuple[str, str, int | None]] = [
    ("ForgedIron", "iron", None),
    ("AlpineTimber", "wood", None),
    ("SignalOrange", "paint", 0xE87838),
    ("DepthSlate", "paint", 0x2D384B),
    ("ReflectorCream", "paint", 0xF2ECE0),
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
    """Safe sRGB vertex AO colour (clamped >= 0.66 sRGB -> linear >= 0.39 >= 0.27)."""
    v = max(0.66, min(1.0, v))
    r = clamp01(v - cool * 0.040 + warm * 0.022)
    g = clamp01(v - cool * 0.014 + warm * 0.010)
    b = clamp01(v + cool * 0.038 - warm * 0.018)
    return (r, g, b, 1.0)


# ---------------------------------------------------------------------------
# Read-only shared matte materials (TexImage * baseColorFactor * COLOR_0)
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
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        nodes.clear()

        out = nodes.new(type="ShaderNodeOutputMaterial")
        bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0

        tex = nodes.new(type="ShaderNodeTexImage")
        tex.image = images[tkey]

        vc = nodes.new(type="ShaderNodeVertexColor")
        vc.layer_name = "Col"

        mix_ao = nodes.new(type="ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0

        if tint_hex is not None:
            mix_tint = nodes.new(type="ShaderNodeMix")
            mix_tint.data_type = "RGBA"
            mix_tint.blend_type = "MULTIPLY"
            mix_tint.inputs["Factor"].default_value = 1.0
            mix_tint.inputs["B"].default_value = hex_lin_rgba(tint_hex)
            links.new(tex.outputs["Color"], mix_tint.inputs["A"])
            links.new(mix_tint.outputs["Result"], mix_ao.inputs["A"])
        else:
            links.new(tex.outputs["Color"], mix_ao.inputs["A"])

        links.new(vc.outputs["Color"], mix_ao.inputs["B"])
        links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# Strictly outward-wound closed manifold BMesh helpers
# ---------------------------------------------------------------------------


def _wood_u_in_lane(t01: float, lane: int = 1) -> float:
    """Keep U cleanly inside one vertical plank lane of mat_alpine_wood.png."""
    lane = lane % 4
    u0 = lane * 0.25 + 0.036
    u1 = (lane + 1) * 0.25 - 0.036
    return u0 + clamp01(t01) * (u1 - u0)


def _planar_uv(p: Vector, normal: Vector, scale: float) -> tuple[float, float]:
    ax, ay, az = abs(normal.x), abs(normal.y), abs(normal.z)
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ay >= ax:
        return (p.x * scale, p.z * scale)
    return (p.y * scale, p.z * scale)


def _shell_signed_volume(faces: list[bmesh.types.BMFace]) -> float:
    vol6 = 0.0
    for f in faces:
        verts = [v.co for v in f.verts]
        p0 = verts[0]
        for i in range(1, len(verts) - 1):
            p1, p2 = verts[i], verts[i + 1]
            vol6 += p0.dot(p1.cross(p2))
    return vol6 / 6.0


def _chamfered_square_ring(hx: float, hy: float, c: float, z: float) -> list[Vector]:
    """8-point CCW chamfered rectangle ring at constant Z (viewed from +Z)."""
    c = min(c, hx * 0.45, hy * 0.45)
    pts2d = [
        (hx - c, -hy),
        (hx, -hy + c),
        (hx, hy - c),
        (hx - c, hy),
        (-hx + c, hy),
        (-hx, hy - c),
        (-hx, -hy + c),
        (-hx + c, -hy),
    ]
    return [Vector((x, y, z)) for (x, y) in pts2d]


def _octagon_ring(radius: float, z: float) -> list[Vector]:
    """Regular 8-point CCW octagon ring at constant Z with flat faces on +/-X, +/-Y."""
    pts: list[Vector] = []
    # Rotate by pi/8 so flat faces align cleanly with +Y (reflector front) and +/-X
    for i in range(8):
        ang = (i + 0.5) * (2.0 * math.pi / 8.0)
        pts.append(Vector((radius * math.cos(ang), radius * math.sin(ang), z)))
    return pts


def _add_closed_multi_loft(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    rings: list[list[Vector]],
    ring_cols: list[list[tuple[float, float, float, float]]],
    band_mats: list[int],
    band_uv_modes: list[str],
    cap_bot_mat: int,
    cap_top_mat: int,
    cap_bot_uv_mode: str = "iron",
    cap_top_uv_mode: str = "paint",
    wood_lane: int = 1,
    uv_scale: float = 1.6,
) -> list[bmesh.types.BMFace]:
    """Build one strictly outward-wound closed manifold shell from a stack of CCW rings.

    Each consecutive ring pair (rings[s] -> rings[s+1]) forms one side band with its
    own material and UV mode; caps close rings[0] (facing -axis) and rings[-1] (+axis).
    """
    m = len(rings)
    assert m >= 2 and len(band_mats) == m - 1 and len(band_uv_modes) == m - 1
    n = len(rings[0])
    assert n >= 3

    v_rings = [[bm.verts.new(p) for p in ring] for ring in rings]
    faces: list[bmesh.types.BMFace] = []

    def _assign_uv(loop, fn: Vector, mode: str, seg_idx: int, side_idx: int, is_top_edge: bool):
        p = loop.vert.co
        if mode == "wood":
            u0 = _wood_u_in_lane(side_idx / n, wood_lane)
            u1 = _wood_u_in_lane((side_idx + 1) / n, wood_lane)
            if side_idx == n - 1:
                u0 = _wood_u_in_lane(0.10, wood_lane)
                u1 = _wood_u_in_lane(0.90, wood_lane)
            u = u1 if (loop == loop.face.loops[1] or loop == loop.face.loops[2]) else u0
            v = p.z * 0.55
            loop[uv_layer].uv = (u, v)
        elif mode == "iron":
            loop[uv_layer].uv = _planar_uv(p, fn, uv_scale)
        else:
            loop[uv_layer].uv = _planar_uv(p, fn, 0.85)

    for s in range(m - 1):
        va, vb = v_rings[s], v_rings[s + 1]
        ca, cb = ring_cols[s], ring_cols[s + 1]
        mat_idx = band_mats[s]
        mode = band_uv_modes[s]
        for i in range(n):
            j = (i + 1) % n
            f = bm.faces.new((va[i], va[j], vb[j], vb[i]))
            f.material_index = mat_idx
            f.smooth = True
            f.normal_update()
            fn = f.normal.copy()
            fcols = (ca[i], ca[j], cb[j], cb[i])
            for k, loop in enumerate(f.loops):
                _assign_uv(loop, fn, mode, s, i, k >= 2)
                loop[col_layer] = fcols[k]
            faces.append(f)

    # Top cap (+axial): CCW
    ft = bm.faces.new(tuple(v_rings[-1]))
    ft.material_index = cap_top_mat
    ft.smooth = True
    ft.normal_update()
    ftn = ft.normal.copy()
    for k, loop in enumerate(ft.loops):
        if cap_top_uv_mode == "wood":
            ang = 2.0 * math.pi * k / n
            loop[uv_layer].uv = (_wood_u_in_lane(0.5 + 0.3 * math.cos(ang), wood_lane), 0.5 + 0.2 * math.sin(ang))
        else:
            loop[uv_layer].uv = _planar_uv(loop.vert.co, ftn, uv_scale if cap_top_uv_mode == "iron" else 0.85)
        loop[col_layer] = ring_cols[-1][k]
    faces.append(ft)

    # Bottom cap (-axial): reversed order
    fb = bm.faces.new(tuple(reversed(v_rings[0])))
    fb.material_index = cap_bot_mat
    fb.smooth = True
    fb.normal_update()
    fbn = fb.normal.copy()
    rev_c0 = list(reversed(ring_cols[0]))
    for k, loop in enumerate(fb.loops):
        if cap_bot_uv_mode == "wood":
            ang = 2.0 * math.pi * k / n
            loop[uv_layer].uv = (_wood_u_in_lane(0.5 + 0.3 * math.cos(ang), wood_lane), 0.5 + 0.2 * math.sin(ang))
        else:
            loop[uv_layer].uv = _planar_uv(loop.vert.co, fbn, uv_scale if cap_bot_uv_mode == "iron" else 0.85)
        loop[col_layer] = rev_c0[k]
    faces.append(fb)

    vol = _shell_signed_volume(faces)
    if vol <= 0.0:
        raise RuntimeError(f"Inverted closed shell detected during construction (vol={vol:.6f})")
    return faces


def _ring_directional_cols(
    ring: list[Vector],
    base_ao: float,
    cool: float = 0.0,
    warm: float = 0.0,
) -> list[tuple[float, float, float, float]]:
    """Subtle continuous directional highlight toward +Y/+X (sunlit front)."""
    cols = []
    for p in ring:
        r_xy = math.hypot(p.x, p.y)
        front_bias = (p.y / r_xy) if r_xy > 1e-6 else 0.0
        v = clamp01(base_ao + 0.025 * front_bias)
        cols.append(ao_col(v, cool=max(0.0, cool - 0.15 * front_bias), warm=max(0.0, warm + 0.15 * front_bias)))
    return cols


def _add_hex_through_bolt_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x_half: float,
    z_center: float,
    radius: float,
    y_center: float = 0.0,
) -> list[bmesh.types.BMFace]:
    """Closed outward-wound 6-sided forged-iron hex clamp bolt / pin boss along X.

    Viewing from +X toward -X, (+Y) x (+Z) = +X, so CCW in (Y, Z) runs
    y = y_center + r * cos(ang), z = z_center + r * sin(ang).
    """
    rings: list[list[Vector]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []
    for x_pos in (-x_half, x_half):
        ring: list[Vector] = []
        cols: list[tuple[float, float, float, float]] = []
        for i in range(6):
            ang = i * (2.0 * math.pi / 6.0)
            cy = math.cos(ang)
            sz = math.sin(ang)
            ring.append(Vector((x_pos, y_center + radius * cy, z_center + radius * sz)))
            # Brighter sunlit top hex flats, cool shaded undersides so bosses pop against collar
            v = clamp01(0.90 + 0.08 * sz + 0.02 * cy)
            cols.append(ao_col(v, cool=max(0.0, -0.22 * sz), warm=max(0.0, 0.14 * sz)))
        rings.append(ring)
        ring_cols.append(cols)

    return _add_closed_multi_loft(
        bm,
        uv_layer,
        col_layer,
        rings=rings,
        ring_cols=ring_cols,
        band_mats=[MAT_IRON],
        band_uv_modes=["iron"],
        cap_bot_mat=MAT_IRON,
        cap_top_mat=MAT_IRON,
        cap_bot_uv_mode="iron",
        cap_top_uv_mode="iron",
        uv_scale=3.0,
    )


def _add_extruded_y_multi_plate(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    profiles_xz: list[list[tuple[float, float]]],
    ys: list[float],
    mat_idx: int,
    uv_mode: str,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    y_boosts: list[float] | None = None,
) -> list[bmesh.types.BMFace]:
    """Loft a closed manifold plate through multiple Y planes (strictly increasing ys).

    When looking from +Y back toward -Y, +Z x +X = +Y, so CCW in the (+Y viewer)
    plane is CLOCKWISE in standard (X-right, Z-up) coordinates.
    """
    m = len(ys)
    assert m >= 2 and len(profiles_xz) == m
    for s in range(m - 1):
        assert ys[s + 1] > ys[s]
        assert len(profiles_xz[s + 1]) == len(profiles_xz[0])

    all_zs = [pz for prof in profiles_xz for (_, pz) in prof]
    zmin, zmax = min(all_zs), max(all_zs)
    dz = max(1e-6, zmax - zmin)
    boosts = y_boosts if y_boosts is not None else [0.0] * m

    def _lerp_c(t: float, boost: float) -> tuple[float, float, float, float]:
        t = clamp01(t)
        return (
            clamp01(col_bot[0] + (col_top[0] - col_bot[0]) * t + boost),
            clamp01(col_bot[1] + (col_top[1] - col_bot[1]) * t + boost),
            clamp01(col_bot[2] + (col_top[2] - col_bot[2]) * t + boost),
            1.0,
        )

    rings = [
        [Vector((px, ys[s], pz)) for (px, pz) in profiles_xz[s]]
        for s in range(m)
    ]
    ring_cols = [
        [_lerp_c((pz - zmin) / dz, boosts[s]) for (_, pz) in profiles_xz[s]]
        for s in range(m)
    ]

    return _add_closed_multi_loft(
        bm,
        uv_layer,
        col_layer,
        rings=rings,
        ring_cols=ring_cols,
        band_mats=[mat_idx] * (m - 1),
        band_uv_modes=[uv_mode] * (m - 1),
        cap_bot_mat=mat_idx,
        cap_top_mat=mat_idx,
        cap_bot_uv_mode=uv_mode,
        cap_top_uv_mode=uv_mode,
    )


def _add_extruded_y_plate(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts_xz_back: list[tuple[float, float]],
    pts_xz_front: list[tuple[float, float]],
    y0: float,
    y1: float,
    mat_idx: int,
    uv_mode: str,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
) -> list[bmesh.types.BMFace]:
    """Two-ring convenience wrapper around `_add_extruded_y_multi_plate`."""
    return _add_extruded_y_multi_plate(
        bm,
        uv_layer,
        col_layer,
        profiles_xz=[pts_xz_back, pts_xz_front],
        ys=[y0, y1],
        mat_idx=mat_idx,
        uv_mode=uv_mode,
        col_bot=col_bot,
        col_top=col_top,
        y_boosts=[-0.02, +0.01],
    )


# ---------------------------------------------------------------------------
# Main snow pole marker builder (Pass 2 High-Detail Polish, ~448 tris)
# ---------------------------------------------------------------------------


def build_snow_pole_marker(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # ------------------------------------------------------------------
    # 1. Grounded chamfered dark-iron base socket collar (Z = -0.80..+0.25 m)
    #    Footprint at Z = 0.0: ~0.28 x 0.28 m chamfered square flange plunging
    #    continuously to Z = -0.800 m (zero Z=0 kink on 35 deg snowy slopes).
    #    Forged-iron hex clamp bolt / pin bosses lock the sleeve at Z = 0.180 m.
    # ------------------------------------------------------------------
    base_rings = [
        _chamfered_square_ring(0.136, 0.136, 0.040, BURIED_Z0),  # Z = -0.80 buried footing
        _chamfered_square_ring(0.140, 0.140, 0.042, 0.075),      # Z = +0.075 flange shoulder (0.28x0.28)
        _chamfered_square_ring(0.088, 0.088, 0.026, 0.105),      # Z = +0.105 stepped socket neck
        _chamfered_square_ring(0.068, 0.068, 0.021, 0.250),      # Z = +0.250 tapered sleeve lip
    ]
    base_cols = [
        _ring_directional_cols(base_rings[0], 0.68, cool=0.45),
        _ring_directional_cols(base_rings[1], 0.87, cool=0.16),
        _ring_directional_cols(base_rings[2], 0.90, cool=0.12),
        _ring_directional_cols(base_rings[3], 0.96, cool=0.06),
    ]
    _add_closed_multi_loft(
        bm,
        uv_layer,
        col_layer,
        rings=base_rings,
        ring_cols=base_cols,
        band_mats=[MAT_IRON] * 3,
        band_uv_modes=["iron"] * 3,
        cap_bot_mat=MAT_IRON,
        cap_top_mat=MAT_IRON,
        cap_bot_uv_mode="iron",
        cap_top_uv_mode="iron",
        uv_scale=2.2,
    )

    # Forged-iron hex clamp bolt / pin bosses through base socket sleeve (Z = 0.180 m)
    _add_hex_through_bolt_x(
        bm,
        uv_layer,
        col_layer,
        x_half=0.097,
        z_center=0.180,
        radius=0.017,
    )

    # ------------------------------------------------------------------
    # 2. Tapered octagonal timber guide pole (Z = 0.23..2.96 m)
    #    - Crisp proud chamfered weathered-timber collar ring directly above
    #      the base socket (Z = 0.25..0.395 m, r = 0.063 m -> 48.1 deg bevel).
    #    - Bold matte alpine signal-orange shaft (`#E87838`) tapering from
    #      ~0.111 m diameter down to ~0.086 m at the top.
    #    - Three dark-slate snow-depth measurement bands (`#2D384B`) across
    #      Z = 1.66..2.82 m with 3.8 mm raised/beveled painted-collar steps
    #      (3.2 mm vertical bevel -> ~50 deg grazing-sun catchlight edges).
    # ------------------------------------------------------------------
    z_pole_0 = 0.230
    z_pole_1 = 2.960
    r_pole_0 = 0.056  # 0.112 m base shaft diameter
    r_pole_1 = 0.043  # 0.086 m top shaft diameter

    def _pole_r(z: float) -> float:
        t = (z - z_pole_0) / (z_pole_1 - z_pole_0)
        return r_pole_0 + (r_pole_1 - r_pole_0) * clamp01(t)

    band_step_r = 0.0038  # 3.8 mm raised painted-collar step (within 3-4 mm)
    band_bev_z = 0.0032   # 3.2 mm bevel height -> 49.9 deg crisp sunlit lip
    collar_r = 0.0630     # proud weathered timber collar ring above iron socket

    # Ring spec: (z, radius, ao_level, cool, warm)
    ring_specs: list[tuple[float, float, float, float, float]] = [
        (0.230, collar_r, 0.78, 0.24, 0.04),               # tucked 2 cm inside iron socket
        (0.388, collar_r, 0.90, 0.12, 0.08),               # top of proud timber collar ring
        (0.395, _pole_r(0.395), 0.96, 0.06, 0.14),         # crisp chamfered timber collar bevel
    ]
    pole_band_mats: list[int] = [
        MAT_WOOD,  # 0.230..0.388 proud weathered alpine timber collar ring
        MAT_WOOD,  # 0.388..0.395 crisp chamfered timber collar shoulder bevel
    ]
    pole_band_uvs: list[str] = ["wood", "wood"]

    slate_bands = [
        (1.660, 1.900),
        (2.120, 2.360),
        (2.580, 2.820),
    ]
    for b_idx, (zb, zt) in enumerate(slate_bands):
        base_ao = 0.94 + 0.015 * b_idx
        ring_specs.extend([
            (zb, _pole_r(zb), base_ao - 0.04, 0.18, 0.04),
            (zb + band_bev_z, _pole_r(zb + band_bev_z) + band_step_r, base_ao, 0.10, 0.08),
            (zt - band_bev_z, _pole_r(zt - band_bev_z) + band_step_r, base_ao + 0.01, 0.06, 0.10),
            (zt, _pole_r(zt), min(0.99, base_ao + 0.03), 0.04, 0.15),
        ])
        pole_band_mats.extend([
            MAT_ORANGE,  # orange shaft leading up to slate band
            MAT_SLATE,   # lower beveled painted-collar step
            MAT_SLATE,   # raised main slate snow-depth band face
            MAT_SLATE,   # upper sunlit beveled painted-collar step
        ])
        pole_band_uvs.extend(["paint", "paint", "paint", "paint"])

    ring_specs.append((2.960, _pole_r(2.960), 0.98, 0.06, 0.10))
    pole_band_mats.append(MAT_ORANGE)  # 2.820..2.960 upper orange neck
    pole_band_uvs.append("paint")

    pole_rings = [_octagon_ring(r, z) for (z, r, _ao, _cool, _warm) in ring_specs]
    pole_cols = [
        _ring_directional_cols(pole_rings[idx], ao, cool=cool, warm=warm)
        for idx, (_z, _r, ao, cool, warm) in enumerate(ring_specs)
    ]
    _add_closed_multi_loft(
        bm,
        uv_layer,
        col_layer,
        rings=pole_rings,
        ring_cols=pole_cols,
        band_mats=pole_band_mats,
        band_uv_modes=pole_band_uvs,
        cap_bot_mat=MAT_WOOD,
        cap_top_mat=MAT_ORANGE,
        cap_bot_uv_mode="wood",
        cap_top_uv_mode="paint",
        wood_lane=1,
    )

    # ------------------------------------------------------------------
    # 3. Forged-iron top cap mounting bracket collar (Z = 2.89..2.985 m)
    #    + hex clamp bolt / pin bosses at Z = 2.935 m
    # ------------------------------------------------------------------
    brk_rings = [
        _octagon_ring(0.052, 2.890),
        _octagon_ring(0.058, 2.985),
    ]
    brk_cols = [
        _ring_directional_cols(brk_rings[0], 0.84, cool=0.18),
        _ring_directional_cols(brk_rings[1], 0.96, cool=0.06),
    ]
    _add_closed_multi_loft(
        bm,
        uv_layer,
        col_layer,
        rings=brk_rings,
        ring_cols=brk_cols,
        band_mats=[MAT_IRON],
        band_uv_modes=["iron"],
        cap_bot_mat=MAT_IRON,
        cap_top_mat=MAT_IRON,
        cap_bot_uv_mode="iron",
        cap_top_uv_mode="iron",
        uv_scale=2.4,
    )

    # Forged-iron hex clamp bolt / pin bosses on top mounting bracket (Z = 2.935 m)
    _add_hex_through_bolt_x(
        bm,
        uv_layer,
        col_layer,
        x_half=0.075,
        z_center=2.935,
        radius=0.014,
    )

    # ------------------------------------------------------------------
    # 4. Chamfered angled top marker paddle / reflector cap (Z = 2.95..3.20 m)
    #    - 3-ring Y-loft signal-orange shield crowned with a pitched
    #      snow-shedding ridge bevel (central ridge crest reaches exact
    #      TOP_Z1 = 3.200 m; front & rear crown edges drop 16 mm -> ~50 deg
    #      crisp gabled snow-shedding ridge along the top cap!).
    #    - High-contrast warm snow-cream proud beveled reflector plaque on
    #      hero +Y face (glTF -Z) + smaller reverse cream reflector on -Y.
    # ------------------------------------------------------------------
    pad_hx = 0.112   # 0.224 m wide paddle (zero shimmer at 800p!)
    pad_z0 = 2.950
    pad_z1_l = 3.136  # angled alpine crown: left (-X) lower
    pad_c = 0.028
    # Solve unchamfered right corner z1_r so central ridge apex hits exact TOP_Z1 (3.200 m):
    c_frac = pad_c / (2.0 * pad_hx)
    pad_z1_r = (TOP_Z1 - c_frac * pad_z1_l) / (1.0 - c_frac)

    def _angled_shield_xz(
        hx: float,
        z0: float,
        z1_l: float,
        z1_r: float,
        c: float,
    ) -> list[tuple[float, float]]:
        slope = (z1_r - z1_l) / (2.0 * hx)
        return [
            (-hx + c, z0),
            (-hx, z0 + c),
            (-hx, z1_l - c),
            (-hx + c, z1_l + slope * c),
            (hx - c, z1_r - slope * c),
            (hx, z1_r - c),
            (hx, z0 + c),
            (hx - c, z0),
        ]

    ridge_drop = 0.016  # 16 mm pitched snow-shedding ridge bevel drop on front & rear
    side_bev = 0.003    # subtle 3 mm perimeter edge bevel on front & rear faces
    pad_pts_ridge = _angled_shield_xz(pad_hx, pad_z0, pad_z1_l, pad_z1_r, pad_c)
    pad_pts_face = _angled_shield_xz(
        pad_hx - side_bev,
        pad_z0 + side_bev,
        pad_z1_l - ridge_drop,
        pad_z1_r - ridge_drop,
        pad_c - 0.002,
    )
    _add_extruded_y_multi_plate(
        bm,
        uv_layer,
        col_layer,
        profiles_xz=[pad_pts_face, pad_pts_ridge, pad_pts_face],
        ys=[-0.036, -0.002, 0.032],
        mat_idx=MAT_ORANGE,
        uv_mode="paint",
        col_bot=ao_col(0.91, warm=0.06),
        col_top=ao_col(0.98, warm=0.14),
        y_boosts=[-0.04, +0.02, +0.00],
    )

    # Hero +Y (glTF -Z) proud beveled warm snow-cream reflector plaque
    # Inset uniformly (~30 mm orange frame) inside the beveled front face.
    ref_hx = 0.080
    ref_z0 = 2.982
    ref_z1_l = 3.098
    ref_z1_r = 3.148
    ref_bev = 0.008  # crisp chamfer bevel on proud front face

    def _angled_quad_xz(hx: float, z0: float, z1_l: float, z1_r: float) -> list[tuple[float, float]]:
        return [
            (-hx, z0),
            (-hx, z1_l),
            (hx, z1_r),
            (hx, z0),
        ]

    front_ref_back = _angled_quad_xz(ref_hx, ref_z0, ref_z1_l, ref_z1_r)
    front_ref_tip = _angled_quad_xz(
        ref_hx - ref_bev,
        ref_z0 + ref_bev,
        ref_z1_l - ref_bev,
        ref_z1_r - ref_bev,
    )
    _add_extruded_y_plate(
        bm,
        uv_layer,
        col_layer,
        pts_xz_back=front_ref_back,
        pts_xz_front=front_ref_tip,
        y0=0.027,   # embedded 5 mm into paddle front face (zero gap)
        y1=0.045,   # 13 mm proud bevelled reflector
        mat_idx=MAT_CREAM,
        uv_mode="paint",
        col_bot=ao_col(0.94, warm=0.04),
        col_top=ao_col(0.99, warm=0.08),
    )

    # Secondary -Y (glTF +Z) smaller warm snow-cream reverse reflector bar (for reverse rides)
    rev_hx = 0.066
    rev_z0 = 3.012
    rev_z1_l = 3.074
    rev_z1_r = 3.112
    back_ref_outer = _angled_quad_xz(
        rev_hx - 0.005,
        rev_z0 + 0.005,
        rev_z1_l - 0.005,
        rev_z1_r - 0.005,
    )
    back_ref_inner = _angled_quad_xz(rev_hx, rev_z0, rev_z1_l, rev_z1_r)
    _add_extruded_y_plate(
        bm,
        uv_layer,
        col_layer,
        pts_xz_back=back_ref_outer,
        pts_xz_front=back_ref_inner,
        y0=-0.045,  # 9 mm proud on -Y reverse face
        y1=-0.031,  # embedded 5 mm into paddle rear face
        mat_idx=MAT_CREAM,
        uv_mode="paint",
        col_bot=ao_col(0.90, cool=0.06),
        col_top=ao_col(0.96, warm=0.04),
    )

    # Smooth shading by default (selective sharp creases via EDGE_SPLIT below)
    for f in bm.faces:
        f.smooth = True

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    for m in mats:
        mesh.materials.append(m)
    mesh.update()

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)

    # Selective sharp creases at 48 deg:
    # - Keeps the 8-sided tapered pole smooth-shaded (45 deg < 48 deg)
    # - Splits crisp architectural creases on iron base steps, bracket lips, and paddle edges
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(48.0)
    mod.use_edge_sharp = False
    return obj


# ---------------------------------------------------------------------------
# glTF export & strict programmatic verification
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

    # Enforce external ../textures/... URIs, deduplicate images[] & textures[] 1:1,
    # and clean any stray copies in models/.
    raw_images = doc.get("images", [])
    dedup_images: list[dict] = []
    uri_to_img_idx: dict[str, int] = {}
    old_to_new_img: dict[int, int] = {}
    for old_idx, img in enumerate(raw_images):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "iron" in raw:
            name = TEX_IRON
        elif "wood" in raw:
            name = TEX_WOOD
        else:
            name = TEX_PAINT
        uri = f"../textures/{name}"
        if uri not in uri_to_img_idx:
            uri_to_img_idx[uri] = len(dedup_images)
            dedup_images.append({"name": name, "uri": uri})
        old_to_new_img[old_idx] = uri_to_img_idx[uri]
    if raw_images:
        doc["images"] = dedup_images

    raw_textures = doc.get("textures", [])
    dedup_textures: list[dict] = []
    tex_key_to_idx: dict[tuple[int | None, int | None], int] = {}
    old_to_new_tex: dict[int, int] = {}
    for old_idx, tex in enumerate(raw_textures):
        new_tex = dict(tex)
        if "source" in new_tex and new_tex["source"] in old_to_new_img:
            new_tex["source"] = old_to_new_img[new_tex["source"]]
        tkey = (new_tex.get("sampler"), new_tex.get("source"))
        if tkey not in tex_key_to_idx:
            tex_key_to_idx[tkey] = len(dedup_textures)
            dedup_textures.append(new_tex)
        old_to_new_tex[old_idx] = tex_key_to_idx[tkey]
    if raw_textures:
        doc["textures"] = dedup_textures

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    tint_by_name = {mname: tint_hex for (mname, _tkey, tint_hex) in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        for slot in ("baseColorTexture", "metallicRoughnessTexture"):
            if slot in pbr and "index" in pbr[slot]:
                pbr[slot]["index"] = old_to_new_tex.get(pbr[slot]["index"], pbr[slot]["index"])
        for slot in ("normalTexture", "occlusionTexture", "emissiveTexture"):
            if slot in mat and "index" in mat[slot]:
                mat[slot]["index"] = old_to_new_tex.get(mat[slot]["index"], mat[slot]["index"])
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        thex = tint_by_name.get(mat.get("name", ""))
        pbr["baseColorFactor"] = (
            [round(c, 5) for c in hex_lin_rgba(thex)]
            if thex is not None
            else [1.0, 1.0, 1.0, 1.0]
        )
        exts = mat.setdefault("extensions", {})
        exts["KHR_materials_specular"] = {"specularFactor": 0.0}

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

    expected_uris = {f"../textures/{fname}" for fname in TEX_FILES.values()}
    uris = []
    for img in doc.get("images", []):
        uri = img.get("uri", "")
        assert uri in expected_uris, f"unexpected texture URI: {uri}"
        disk = os.path.normpath(os.path.join(os.path.dirname(path), uri))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"
        uris.append(uri)
    assert len(uris) == len(expected_uris) and set(uris) == expected_uris, (
        f"expected exactly 3 deduplicated shared image URIs, got {uris}"
    )

    textures = doc.get("textures", [])
    tex_keys = [(t.get("sampler"), t.get("source")) for t in textures]
    assert len(textures) == len(expected_uris) and len(set(tex_keys)) == len(textures), (
        f"expected exactly 3 deduplicated textures[], got {textures}"
    )

    for fname in TEX_FILES.values():
        assert not os.path.exists(os.path.join(MODELS_DIR, fname)), (
            f"stray texture copy left in models/: {fname}"
        )

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0
        if "baseColorTexture" in pbr:
            tidx = pbr["baseColorTexture"]["index"]
            assert 0 <= tidx < len(textures), f"out-of-range baseColorTexture index {tidx}"

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    all_tris = []
    normal_mismatches = 0
    surfaces = []
    max_xz_r = 0.0
    hero_reflector_front_hits = 0

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"
            assert "COLOR_0" in attrs, "missing COLOR_0"
            assert "COLOR_1" not in attrs, "unexpected COLOR_1"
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
                # Check hero reflector plaque faces glTF -Z (Blender +Y)
                cz = (p0[2] + p1[2] + p2[2]) / 3.0
                cy = (p0[1] + p1[1] + p2[1]) / 3.0
                fn_len = math.sqrt(fn[0] ** 2 + fn[1] ** 2 + fn[2] ** 2)
                if mat_name == "ReflectorCream" and cy > 2.95 and cz < -0.04 and fn_len > 1e-8:
                    if (fn[2] / fn_len) < -0.9:
                        hero_reflector_front_hits += 1
                all_tris.append((p0, p1, p2))
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
                max_xz_r = max(max_xz_r, math.hypot(p[0], p[2]))
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"triangle normal/winding mismatches: {normal_mismatches}"
    assert hero_reflector_front_hits > 0, "hero ReflectorCream face not pointing glTF -Z (Blender +Y)"

    # Verify every closed connected shell has consistent half-edge orientation & positive volume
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
    assert open_shells == 0, f"unexpected open shells: {open_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    assert abs(mn[1] - BURIED_Z0) < 1e-3, f"expected buried footing {BURIED_Z0:.3f} m, got {mn[1]:.4f}"
    assert abs(mx[1] - TOP_Z1) < 1e-3, f"expected top height {TOP_Z1:.3f} m, got {mx[1]:.4f}"

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "footprint_radius_m": max_xz_r,
        "tris": total_tris,
        "closed_shells": closed_shells,
        "open_shells": open_shells,
        "inverted_shells": inverted_shells,
        "non_oriented_shells": non_oriented_shells,
        "normal_mismatches": normal_mismatches,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(doc.get("materials", [])),
        "images_count": len(doc.get("images", [])),
        "textures_count": len(textures),
        "surfaces": surfaces,
        "textures": sorted(set(uris)),
    }


# ---------------------------------------------------------------------------
# Final 4-Panel Cycles Preview (24 samples, 640x400 per panel -> 1280x800)
#   Top-Left:     Front 3/4 (+Y reflector hero view, alpine snow ground)
#   Top-Right:    Close-up of raised-bevel banded upper pole, bolt bosses & ridge paddle
#   Bottom-Left:  Row of 3 spaced along a snowy road verge (rider's-eye rhythm)
#   Bottom-Right: 35 deg snowy slope grounding check (zero floating edges + base bolts/collar)
# ---------------------------------------------------------------------------


def _make_simple_mat(
    name: str,
    rgba_lin: tuple[float, float, float, float],
    alpha: float = 1.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba_lin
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


def _render_panel(
    obj: bpy.types.Object,
    placements: list[tuple[float, float, float, str]],
    out_path: str,
    cam_loc: Vector,
    cam_target: Vector,
    lens: float,
    mode: str = "snow",
    sun_yaw_deg: float = 140.0,
    sun_elev_deg: float = 44.0,
    fill_loc: Vector = Vector((-6.0, 8.0, 5.0)),
    res_x: int = 640,
    res_y: int = 400,
    samples: int = 24,
) -> None:
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    created = []
    for x_pos, y_pos, yaw_deg, name in placements:
        dup = obj.copy()
        dup.name = name
        dup.location = (x_pos, y_pos, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    if mode == "slope35":
        # Real 35-degree pitched snowy alpine hillside passing through (0, 0, 0):
        # rotation around +Y by +35 deg raises -X uphill (+Z) and drops +X downhill (-Z).
        slope_rad = math.radians(35.0)
        bpy.ops.mesh.primitive_plane_add(size=18.0, location=(0.0, 0.0, 0.0))
        splane = bpy.context.active_object
        splane.rotation_euler = (0.0, slope_rad, 0.0)
        splane.data.materials.append(
            _make_simple_mat("AlpineSnowSlope35", hex_lin_rgba(0xDCE5EE), alpha=1.0)
        )
        created.append(splane)
    elif mode == "road":
        # Snowy alpine verge ground
        bpy.ops.mesh.primitive_plane_add(size=120.0, location=(0.0, -10.0, 0.0))
        gplane = bpy.context.active_object
        gplane.data.materials.append(
            _make_simple_mat("AlpineSnowGround", hex_lin_rgba(0xDCE5EE), alpha=1.0)
        )
        created.append(gplane)

        # Matte charcoal alpine road ribbon on -X side (X = -5.5..+0.0)
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-2.75, -10.0, 0.006))
        road = bpy.context.active_object
        road.scale = (5.5, 48.0, 1.0)
        road.data.materials.append(
            _make_simple_mat("RoadRibbon", hex_lin_rgba(0x39404A), alpha=1.0)
        )
        created.append(road)

        # Crisp off-white road edge line at X = -0.18 m
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-0.18, -10.0, 0.012))
        eline = bpy.context.active_object
        eline.scale = (0.14, 48.0, 1.0)
        eline.data.materials.append(
            _make_simple_mat("RoadEdgeLine", hex_lin_rgba(0xE8ECF2), alpha=1.0)
        )
        created.append(eline)
    else:
        bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
        gplane = bpy.context.active_object
        gplane.data.materials.append(
            _make_simple_mat("AlpineSnowGround", hex_lin_rgba(0xDCE5EE), alpha=1.0)
        )
        created.append(gplane)

    bpy.context.view_layer.update()

    scene = bpy.context.scene
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("AlpinePreviewWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_lin_rgba(0x7DA7C4)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.85
    sun.data.color = (1.0, 0.96, 0.90)
    sun.rotation_euler = (math.radians(sun_elev_deg), 0.0, math.radians(sun_yaw_deg))

    bpy.ops.object.light_add(type="AREA", location=fill_loc)
    fill = bpy.context.active_object
    fill.data.energy = 380.0
    fill.data.size = 8.0
    fill.data.color = (0.82, 0.91, 1.0)
    _aim_camera(fill, fill_loc, cam_target)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = lens
    cam.data.clip_start = 0.05
    cam.data.clip_end = 180.0
    _aim_camera(cam, cam_loc, cam_target)
    scene.camera = cam

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    bpy.ops.render.render(write_still=True)

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)


def render_final_preview(obj: bpy.types.Object) -> str:
    """Render final 4-panel Cycles preview (24 samples, 640x400 each -> 1280x800)."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")

    p_tl = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_tl.png")
    p_tr = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_tr.png")
    p_bl = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_bl.png")
    p_br = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_br.png")

    pw, ph = 640, 400

    # Top-Left: Front 3/4 (+Y hero reflector side, full 0..3.20 m pole + margin)
    _render_panel(
        obj,
        [(0.0, 0.0, 0.0, "front34")],
        p_tl,
        cam_loc=Vector((2.75, 5.85, 2.00)),
        cam_target=Vector((0.0, 0.0, 1.58)),
        lens=36.0,
        mode="snow",
        sun_yaw_deg=138.0,
        sun_elev_deg=42.0,
        fill_loc=Vector((-5.5, 6.5, 4.5)),
        res_x=pw,
        res_y=ph,
        samples=24,
    )

    # Top-Right: Close-up of raised-bevel banded upper pole, hex bolt bosses & ridge paddle
    _render_panel(
        obj,
        [(0.0, 0.0, 0.0, "upper_closeup")],
        p_tr,
        cam_loc=Vector((1.28, 2.62, 2.58)),
        cam_target=Vector((0.0, 0.0, 2.44)),
        lens=36.0,
        mode="snow",
        sun_yaw_deg=130.0,
        sun_elev_deg=36.0,
        fill_loc=Vector((-4.5, 5.5, 4.5)),
        res_x=pw,
        res_y=ph,
        samples=24,
    )

    # Bottom-Left: Row of 3 poles spaced along a snowy road verge
    _render_panel(
        obj,
        [
            (0.82, 0.0, 0.0, "verge_0"),
            (0.82, -6.5, 0.0, "verge_1"),
            (0.82, -13.0, 0.0, "verge_2"),
        ],
        p_bl,
        cam_loc=Vector((-1.75, 6.40, 1.80)),
        cam_target=Vector((0.35, -5.50, 1.55)),
        lens=36.0,
        mode="road",
        sun_yaw_deg=135.0,
        sun_elev_deg=42.0,
        fill_loc=Vector((-7.0, 8.0, 6.0)),
        res_x=pw,
        res_y=ph,
        samples=24,
    )

    # Bottom-Right: 35-degree snowy slope grounding check (verifies zero floating edges
    # on downhill side + shows base socket hex clamp bolts and chamfered timber collar!)
    _render_panel(
        obj,
        [(0.0, 0.0, 0.0, "slope35_check")],
        p_br,
        cam_loc=Vector((0.82, 2.55, 0.62)),
        cam_target=Vector((0.0, 0.0, 0.36)),
        lens=42.0,
        mode="slope35",
        sun_yaw_deg=132.0,
        sun_elev_deg=38.0,
        fill_loc=Vector((-4.5, 5.5, 3.2)),
        res_x=pw,
        res_y=ph,
        samples=24,
    )

    img_tl = bpy.data.images.load(p_tl, check_existing=False)
    img_tr = bpy.data.images.load(p_tr, check_existing=False)
    img_bl = bpy.data.images.load(p_bl, check_existing=False)
    img_br = bpy.data.images.load(p_br, check_existing=False)

    px_tl = list(img_tl.pixels[:])
    px_tr = list(img_tr.pixels[:])
    px_bl = list(img_bl.pixels[:])
    px_br = list(img_br.pixels[:])

    full_w, full_h = pw * 2, ph * 2
    out_px = [0.0] * (full_w * full_h * 4)
    row_stride = pw * 4

    for y in range(ph):
        src_off = y * row_stride
        dst_off_l = (y * full_w) * 4
        dst_off_r = (y * full_w + pw) * 4
        out_px[dst_off_l : dst_off_l + row_stride] = px_bl[src_off : src_off + row_stride]
        out_px[dst_off_r : dst_off_r + row_stride] = px_br[src_off : src_off + row_stride]

    for y in range(ph):
        dst_y = ph + y
        src_off = y * row_stride
        dst_off_l = (dst_y * full_w) * 4
        dst_off_r = (dst_y * full_w + pw) * 4
        out_px[dst_off_l : dst_off_l + row_stride] = px_tl[src_off : src_off + row_stride]
        out_px[dst_off_r : dst_off_r + row_stride] = px_tr[src_off : src_off + row_stride]

    div_col = [0.10, 0.14, 0.20, 1.0]
    for x in range(full_w):
        for dy in (ph - 1, ph):
            idx = (dy * full_w + x) * 4
            out_px[idx : idx + 4] = div_col
    for y in range(full_h):
        for dx in (pw - 1, pw):
            idx = (y * full_w + dx) * 4
            out_px[idx : idx + 4] = div_col

    sheet = bpy.data.images.new(f"{ASSET_ID}_final_sheet", full_w, full_h, alpha=False)
    sheet.pixels.foreach_set(out_px)
    sheet.update()
    sheet.filepath_raw = out_path
    sheet.file_format = "PNG"
    sheet.save()

    for im in (img_tl, img_tr, img_bl, img_br, sheet):
        bpy.data.images.remove(im)
    for tmp in (p_tl, p_tr, p_bl, p_br):
        if os.path.isfile(tmp):
            os.remove(tmp)

    print(f"rendered 4-panel final preview {out_path} ({full_w}x{full_h}, 24 samples)")
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    mats = make_materials()
    obj = build_snow_pole_marker(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_snow_pole_marker Pass 2 (High-Detail Polish) Summary ===")
    print(f"glTF:             {gltf_path}")
    print(f"Preview:          {preview_path}")
    print(
        f"Textures:         {', '.join(stats['textures'])} "
        f"(images={stats['images_count']}, textures={stats['textures_count']})"
    )
    print(f"AABB min (glTF):  X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m")
    print(f"AABB max (glTF):  X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m")
    print(
        f"Size (glTF):      W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m "
        f"(above_ground={mx[1]:.3f} m, buried={mn[1]:.3f} m), D(Z)={sz[2]:.3f} m"
    )
    print(f"Footprint radius: {stats['footprint_radius_m']:.3f} m")
    print(
        f"Triangles:        {stats['tris']} "
        f"({', '.join(f'{m}:{t}' for m, t in stats['surfaces'])})"
    )
    print(
        f"Shells:           {stats['closed_shells']} closed "
        f"(open={stats['open_shells']}, inverted={stats['inverted_shells']}, "
        f"non_oriented={stats['non_oriented_shells']}, "
        f"normal_mismatches={stats['normal_mismatches']})"
    )
    print(
        f"Materials:        {stats['materials']} "
        "(OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)"
    )
    print(
        f"COLOR_0 linear:   [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}] (>= 0.27)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
