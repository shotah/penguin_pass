# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (High-Detail Polish) for `pp_snow_fence` (Modular Alpine Timber Snow Fence).

Classic Swiss/Austrian angled slatted-timber avalanche / drift snow barrier for
high-altitude snowy ridge shelves (> 500 m elevation on Act 3 & Act 4).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Runs along Blender Y = -3.000..+3.000 m (glTF Z = -3.000..+3.000 m), exact
  6.000 m modular tile length so adjacent panels chain seamlessly along the road.
- Depth along X: ~1.71 m (within -0.90..+0.90 m); height above Z = 0.0: ~2.28 m.
- Front slatted windward face sits on -X and leans cleanly backward (+X) by 18 deg.
- Three chunky timber A-frame trestles at Y = -2.20, 0.00, +2.20 m with
  chamfered sloped front posts, rear compression struts, lower sill ties, and
  mid collar ties.
- Five bold horizontal weathered-larch snow-catching planks (~0.24 m tall x 0.09 m
  thick) subdivided into 3 spans along Y with subtle handcrafted bow/bevel
  variation while keeping exact Y = +/-3.000 m end profiles identical for seamless
  chaining.
- Forged-iron joinery: 15 two-tier beveled washer plates + proud forged bolt heads
  on the front planks, wrap-through forged-iron apex gussets + proud through-bolts,
  mid-tie through-bolts, rear lower-tie iron collar straps, and post-crown
  forged-iron weather-cap straps.
- Sculpted matte alpine snow: undulating snow ridges along the upper two plank
  bevels, post-crown snow pillows, and a smooth wind-carved snow-drift cushion
  tucked cleanly behind the bottom sill with a buried -0.78 m snow skirt (seamless
  at Y = +/-3.000 m).
- Buried footings: all sloped front posts and rear compression struts extend
  solidly down to Z = -0.900 m with closed downward caps (`origin_at_base: false`,
  `lift_m: 0.0`) so nothing floats even on 35 deg snowy mountain slopes.
- Shared read-only textures ONLY (zero new PNGs, zero duplicates in models/):
  `../textures/mat_alpine_wood.png`, `../textures/mat_forged_iron.png`, and
  `../textures/mount_penguin_rock.png` (for matte alpine snow).
- Per-shell outward winding strictly enforced (never calls global
  `bmesh.ops.recalc_face_normals`); verifies 0 inverted closed shells, 0 normal
  mismatches, exact 6.000 m glTF Z tile length, linear `COLOR_0 >= 0.27`, zero
  `COLOR_1`, `OPAQUE`, `doubleSided: false`, `roughnessFactor: 0.96`,
  `metallicFactor: 0.0`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_snow_fence.py"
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

ASSET_ID = "pp_snow_fence"

TILE_HALF_Y = 3.000
BURIED_Z0 = -0.900
POST_TOP_Z = 2.220
TILT_DEG = 18.0
TILT_RAD = math.radians(TILT_DEG)

TRESTLE_YS = (-2.200, 0.000, 2.200)

TEX_WOOD = "mat_alpine_wood.png"
TEX_IRON = "mat_forged_iron.png"
TEX_SNOW = "mount_penguin_rock.png"

MAT_WOOD = 0
MAT_IRON = 1
MAT_SNOW = 2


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
    """Safe sRGB vertex AO colour (clamped >= 0.62 sRGB -> linear >= 0.34 >= 0.27)."""
    v = max(0.62, min(1.0, v))
    r = clamp01(v - cool * 0.050 + warm * 0.028)
    g = clamp01(v - cool * 0.015 + warm * 0.012)
    b = clamp01(v + cool * 0.042 - warm * 0.022)
    return (r, g, b, 1.0)


def snow_col(light: float) -> tuple[float, float, float, float]:
    """Matte alpine snow vertex colour: sunlit crisp off-white to cool glacier shadow."""
    t = clamp01(light)
    # Shadow: (0.74, 0.82, 0.91) sRGB -> linear ~0.51..0.81 >= 0.27
    # Sunlit: (0.95, 0.97, 1.00) sRGB -> stays matte, never blown out
    return (
        0.74 + 0.21 * t,
        0.82 + 0.15 * t,
        0.91 + 0.09 * t,
        1.0,
    )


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


# ---------------------------------------------------------------------------
# Read-only shared matte materials (texture * COLOR_0)
# ---------------------------------------------------------------------------


def load_readonly_matte_material(name: str, tex_filename: str) -> bpy.types.Material:
    tex_path = os.path.join(TEX_DIR, tex_filename)
    if not os.path.isfile(tex_path):
        raise FileNotFoundError(f"Required shared texture missing: {tex_path}")

    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(tex_path, check_existing=True)

    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Col"

    mix = nodes.new(type="ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0

    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# BMesh closed-shell geometry builders (strictly outward-wound per shell)
# ---------------------------------------------------------------------------


def _wood_u_in_lane(t01: float, lane: int) -> float:
    """Keep U cleanly inside one of the 4 vertical plank lanes of mat_alpine_wood.png
    so dark vertical seam lines (at 0.00, 0.25, 0.50, 0.75) never cut across a beam."""
    lane = lane % 4
    u0 = lane * 0.25 + 0.032
    u1 = (lane + 1) * 0.25 - 0.032
    return u0 + clamp01(t01) * (u1 - u0)


def _shell_signed_volume(faces: list[bmesh.types.BMFace]) -> float:
    vol6 = 0.0
    for f in faces:
        verts = [v.co for v in f.verts]
        p0 = verts[0]
        for i in range(1, len(verts) - 1):
            p1, p2 = verts[i], verts[i + 1]
            vol6 += p0.dot(p1.cross(p2))
    return vol6 / 6.0


def _world_box_uv(p: Vector, normal: Vector, scale: float) -> tuple[float, float]:
    ax, ay, az = abs(normal.x), abs(normal.y), abs(normal.z)
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ax >= ay:
        return (p.y * scale, p.z * scale)
    return (p.x * scale, p.z * scale)


def _add_closed_multi_loft(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    rings: list[list[Vector]],
    ring_cols: list[list[tuple[float, float, float, float]]],
    mat_idx: int,
    uv_mode: str,
    wood_lane: int = 0,
    v_scale: float = 0.42,
    v_offset: float = 0.0,
    world_uv_scale: float = 1.6,
) -> list[bmesh.types.BMFace]:
    """Build a strictly outward-wound closed manifold shell lofting across `rings[0..M-1]`.

    All rings must share the same vertex count `n >= 3` and be ordered CCW when
    viewed from `rings[-1]` looking back toward `rings[0]`.
    """
    m = len(rings)
    assert m >= 2
    n = len(rings[0])
    assert n >= 3
    for r in rings:
        assert len(r) == n

    v_rings = [[bm.verts.new(p) for p in r] for r in rings]

    # Cumulative axial distance for continuous grain UV along multi-span timber
    centers = [sum(r, Vector((0.0, 0.0, 0.0))) / n for r in rings]
    cum_s = [0.0]
    for s_idx in range(1, m):
        cum_s.append(cum_s[-1] + (centers[s_idx] - centers[s_idx - 1]).length)

    # Average ring perimeter parameterization for wood lane U mapping
    perim_t = [0.0]
    total_p = 0.0
    for i in range(n):
        j = (i + 1) % n
        seg_len = sum((r[j] - r[i]).length for r in rings) / m
        total_p += seg_len
        perim_t.append(total_p)
    if total_p < 1e-6:
        total_p = 1.0

    faces: list[bmesh.types.BMFace] = []

    for s_idx in range(m - 1):
        va = v_rings[s_idx]
        vb = v_rings[s_idx + 1]
        ca = ring_cols[s_idx]
        cb = ring_cols[s_idx + 1]
        v0 = v_offset + cum_s[s_idx] * v_scale
        v1 = v_offset + cum_s[s_idx + 1] * v_scale

        for i in range(n):
            j = (i + 1) % n
            f = bm.faces.new((va[i], va[j], vb[j], vb[i]))
            f.material_index = mat_idx
            f.smooth = True
            f.normal_update()
            fn = f.normal.copy()
            face_cols = (ca[i], ca[j], cb[j], cb[i])

            if uv_mode == "wood":
                u0 = _wood_u_in_lane(perim_t[i] / total_p, wood_lane)
                u1 = _wood_u_in_lane(perim_t[i + 1] / total_p, wood_lane)
                if i == n - 1:
                    u0 = _wood_u_in_lane(0.08, wood_lane)
                    u1 = _wood_u_in_lane(0.92, wood_lane)
                uvs = ((u0, v0), (u1, v0), (u1, v1), (u0, v1))
                for k, loop in enumerate(f.loops):
                    loop[uv_layer].uv = uvs[k]
                    loop[col_layer] = face_cols[k]
            else:
                for k, loop in enumerate(f.loops):
                    loop[uv_layer].uv = _world_box_uv(loop.vert.co, fn, world_uv_scale)
                    loop[col_layer] = face_cols[k]
            faces.append(f)

    # End cap at rings[-1] (+axial): CCW [vb[0], vb[1], ..., vb[n-1]]
    vb_last = v_rings[-1]
    cb_last = ring_cols[-1]
    fb = bm.faces.new(tuple(vb_last))
    fb.material_index = mat_idx
    fb.smooth = True
    fb.normal_update()
    fbn = fb.normal.copy()
    for k, loop in enumerate(fb.loops):
        if uv_mode == "wood":
            ang = 2.0 * math.pi * k / n
            loop[uv_layer].uv = (
                _wood_u_in_lane(0.5 + 0.35 * math.cos(ang), wood_lane),
                v_offset + cum_s[-1] * v_scale + 0.08 * math.sin(ang),
            )
        else:
            loop[uv_layer].uv = _world_box_uv(loop.vert.co, fbn, world_uv_scale)
        loop[col_layer] = cb_last[k]
    faces.append(fb)

    # Start cap at rings[0] (-axial): reversed [va[n-1], ..., va[0]]
    va_first = v_rings[0]
    ca_first = list(reversed(ring_cols[0]))
    fa = bm.faces.new(tuple(reversed(va_first)))
    fa.material_index = mat_idx
    fa.smooth = True
    fa.normal_update()
    fan = fa.normal.copy()
    for k, loop in enumerate(fa.loops):
        if uv_mode == "wood":
            ang = 2.0 * math.pi * k / n
            loop[uv_layer].uv = (
                _wood_u_in_lane(0.5 + 0.35 * math.cos(ang), wood_lane),
                v_offset + 0.08 * math.sin(ang),
            )
        else:
            loop[uv_layer].uv = _world_box_uv(loop.vert.co, fan, world_uv_scale)
        loop[col_layer] = ca_first[k]
    faces.append(fa)

    vol = _shell_signed_volume(faces)
    if vol < 0.0:
        raise RuntimeError(f"Inverted closed shell detected during construction (vol={vol:.6f})")
    return faces


def _add_closed_loft(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    ring_a: list[Vector],
    ring_b: list[Vector],
    cols_a: list[tuple[float, float, float, float]],
    cols_b: list[tuple[float, float, float, float]],
    mat_idx: int,
    uv_mode: str,
    wood_lane: int = 0,
    v_scale: float = 0.42,
    v_offset: float = 0.0,
    world_uv_scale: float = 1.6,
) -> list[bmesh.types.BMFace]:
    return _add_closed_multi_loft(
        bm,
        uv_layer,
        col_layer,
        [ring_a, ring_b],
        [cols_a, cols_b],
        mat_idx=mat_idx,
        uv_mode=uv_mode,
        wood_lane=wood_lane,
        v_scale=v_scale,
        v_offset=v_offset,
        world_uv_scale=world_uv_scale,
    )


def _rect_2d(hx: float, hy: float) -> list[tuple[float, float]]:
    """CCW 4-point rectangle centered at origin."""
    return [
        (hx, -hy),
        (hx, hy),
        (-hx, hy),
        (-hx, -hy),
    ]


def _front_chamfered_rect_2d(hx: float, hy: float, c: float) -> list[tuple[float, float]]:
    """CCW 6-point rectangle with beveled -X (front) vertical arrises."""
    c = min(c, hx * 0.45, hy * 0.45)
    return [
        (hx, -hy),
        (hx, hy),
        (-hx + c, hy),
        (-hx, hy - c),
        (-hx, -hy + c),
        (-hx + c, -hy),
    ]


def _add_sloped_beam(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    y_center: float,
    x_at_z0: float,
    dx_dz: float,
    z0: float,
    z1: float,
    half_depth_perp: float,
    half_width_y: float,
    chamfer: float,
    top_slope_dz: float,
    mat_idx: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    wood_lane: int,
    v_offset: float,
) -> None:
    """Sloped timber beam sliced flat horizontally at z0 (buried footing)
    and optionally weather-beveled at z1."""
    sec = math.hypot(1.0, dx_dz)
    hx = half_depth_perp * sec
    hy = half_width_y
    if chamfer > 1e-4:
        pts2d = _front_chamfered_rect_2d(hx, hy, chamfer)
    else:
        pts2d = _rect_2d(hx, hy)

    xc0 = x_at_z0 + dx_dz * z0
    ring_a = [Vector((xc0 + px, y_center + py, z0)) for (px, py) in pts2d]
    ring_b = []
    for px, py in pts2d:
        frac_x = (px / hx) if hx > 1e-6 else 0.0
        z_here = z1 - 0.5 * (frac_x + 1.0) * top_slope_dz
        x_here = x_at_z0 + dx_dz * z_here + px
        ring_b.append(Vector((x_here, y_center + py, z_here)))

    cols_a = []
    cols_b = []
    for px, _py in pts2d:
        front_bias = -px / max(hx, 1e-6)
        ca = lerp_rgba(col_bot, ao_col(0.68, cool=0.35), 0.25 * (front_bias + 1.0) * 0.5)
        cb = lerp_rgba(
            col_top,
            ao_col(min(1.0, col_top[0] + 0.04), warm=0.18),
            0.5 * (front_bias + 1.0),
        )
        cols_a.append(ca)
        cols_b.append(cb)

    _add_closed_loft(
        bm,
        uv_layer,
        col_layer,
        ring_a,
        ring_b,
        cols_a,
        cols_b,
        mat_idx=mat_idx,
        uv_mode="wood",
        wood_lane=wood_lane,
        v_scale=0.42,
        v_offset=v_offset,
    )


def _add_box_along_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y_center: float,
    hy: float,
    z0: float,
    z1: float,
    mat_idx: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    uv_mode: str = "wood",
    wood_lane: int = 0,
    v_offset: float = 0.0,
) -> None:
    """Axis-aligned closed beam running from x0 to x1 (x1 > x0)."""
    y0, y1 = y_center - hy, y_center + hy
    ring_a = [
        Vector((x0, y0, z0)),
        Vector((x0, y1, z0)),
        Vector((x0, y1, z1)),
        Vector((x0, y0, z1)),
    ]
    ring_b = [
        Vector((x1, y0, z0)),
        Vector((x1, y1, z0)),
        Vector((x1, y1, z1)),
        Vector((x1, y0, z1)),
    ]
    cols = [col_bot, col_bot, col_top, col_top]
    _add_closed_loft(
        bm,
        uv_layer,
        col_layer,
        ring_a,
        ring_b,
        cols,
        cols,
        mat_idx=mat_idx,
        uv_mode=uv_mode,
        wood_lane=wood_lane,
        v_scale=0.45,
        v_offset=v_offset,
        world_uv_scale=1.8,
    )


def _add_y_extruded_polygon(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    y0: float,
    y1: float,
    pts_xz: list[tuple[float, float]],
    mat_idx: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    uv_scale: float = 1.8,
) -> None:
    """Extrude a closed XZ polygon along +Y (y1 > y0).

    `pts_xz` must be ordered CCW when viewed from +Y (i.e. CW in standard X-right, Z-up).
    """
    zs = [z for (_, z) in pts_xz]
    zmin, zmax = min(zs), max(zs)
    dz = max(1e-6, zmax - zmin)

    ring_a = [Vector((px, y0, pz)) for (px, pz) in pts_xz]
    ring_b = [Vector((px, y1, pz)) for (px, pz) in pts_xz]
    cols = [lerp_rgba(col_bot, col_top, (pz - zmin) / dz) for (_, pz) in pts_xz]

    _add_closed_loft(
        bm,
        uv_layer,
        col_layer,
        ring_a,
        ring_b,
        cols,
        cols,
        mat_idx=mat_idx,
        uv_mode="iron" if mat_idx == MAT_IRON else "snow",
        world_uv_scale=uv_scale,
    )


def _add_subdivided_plank_y(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    y_stops: tuple[float, ...],
    bow_d_list: tuple[float, ...],
    bow_s_list: tuple[float, ...],
    x_front_ground: float,
    s_center: float,
    plank_h: float,
    d_back: float,
    plank_t: float,
    chamfer: float,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    wood_lane: int,
    v_offset: float,
) -> None:
    """3-span horizontal weathered-larch snow plank running along Y (-3.0..+3.0 m)
    with a crisp beveled front-top arris (5-sided section, 36 tris per closed plank)
    and subtle handcrafted timber bow at interior spans while keeping exact identical
    end profiles at Y = +/-3.000 m."""
    u_post = Vector((math.sin(TILT_RAD), 0.0, math.cos(TILT_RAD)))
    n_front = Vector((-math.cos(TILT_RAD), 0.0, math.sin(TILT_RAD)))
    origin = Vector((x_front_ground, 0.0, 0.0))

    rings: list[list[Vector]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []

    for y_val, bd, bs in zip(y_stops, bow_d_list, bow_s_list):
        s0 = s_center - 0.5 * plank_h + bs
        s1 = s_center + 0.5 * plank_h + bs
        df = d_back + plank_t + bd
        c = min(chamfer, (df - d_back) * 0.35, (s1 - s0) * 0.25)

        # CCW in (d along n_front, s along u_post) -> outward normal +Y
        profile_ds = [
            (d_back, s0),       # back bottom
            (df, s0),           # front bottom (crisp graphic shadow edge)
            (df, s1 - c),       # front top bevel start
            (df - c, s1),       # front top bevel end (sunlit chamfer)
            (d_back, s1),       # back top
        ]
        ring = []
        cols = []
        # Subtle mid-span weathering warmth shift (zero at ends for seamless tiling!)
        end_mask = 1.0 - min(1.0, abs(y_val) / TILE_HALF_Y)
        for d_v, s_v in profile_ds:
            base_xz = origin + u_post * s_v + n_front * d_v
            ring.append(Vector((base_xz.x, y_val, base_xz.z)))
            t_s = (s_v - s0) / max(1e-6, s1 - s0)
            front_t = (d_v - d_back) / max(1e-6, df - d_back)
            col = lerp_rgba(col_bot, col_top, t_s)
            col = lerp_rgba(ao_col(col[0] - 0.05, cool=0.22), col, 0.35 + 0.65 * front_t)
            if end_mask > 0.01:
                col = lerp_rgba(col, ao_col(min(1.0, col[0] + 0.025), warm=0.12), 0.35 * end_mask)
            cols.append(col)
        rings.append(ring)
        ring_cols.append(cols)

    _add_closed_multi_loft(
        bm,
        uv_layer,
        col_layer,
        rings,
        ring_cols,
        mat_idx=MAT_WOOD,
        uv_mode="wood",
        wood_lane=wood_lane,
        v_scale=0.36,
        v_offset=v_offset,
    )


def _eval_piecewise_linear(xs: tuple[float, ...], vals: tuple[float, ...], x: float) -> float:
    if x <= xs[0]:
        return vals[0]
    if x >= xs[-1]:
        return vals[-1]
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            t = (x - xs[i]) / max(1e-9, xs[i + 1] - xs[i])
            return vals[i] + (vals[i + 1] - vals[i]) * t
    return vals[-1]


def _add_front_washer_bolt(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    y_center: float,
    x_front_ground: float,
    s_center: float,
    d_surface: float,
) -> None:
    """Two-tier closed forged-iron beveled washer plate + proud square bolt head
    (3 rings -> 20 triangles) protruding cleanly along +n_front."""
    u_post = Vector((math.sin(TILT_RAD), 0.0, math.cos(TILT_RAD)))
    n_front = Vector((-math.cos(TILT_RAD), 0.0, math.sin(TILT_RAD)))
    axis_y = Vector((0.0, 1.0, 0.0))
    origin = Vector((x_front_ground, y_center, 0.0)) + u_post * s_center

    # Ring 0: wide square washer embedded 7 mm into plank face
    # Ring 1: beveled washer plate rim sitting 11 mm proud of plank
    # Ring 2: proud forged-iron square bolt head crest at 31 mm proud of plank
    specs = [
        (d_surface - 0.007, 0.056, ao_col(0.76, cool=0.24)),
        (d_surface + 0.011, 0.048, ao_col(0.88, cool=0.10)),
        (d_surface + 0.031, 0.023, ao_col(0.98, cool=0.02)),
    ]
    rings = []
    ring_cols = []
    for d_val, h_sz, col in specs:
        sq = _rect_2d(h_sz, h_sz)
        rings.append([origin + n_front * d_val + u_post * pu + axis_y * pv for (pu, pv) in sq])
        ring_cols.append([col] * 4)

    _add_closed_multi_loft(
        bm,
        uv_layer,
        col_layer,
        rings,
        ring_cols,
        mat_idx=MAT_IRON,
        uv_mode="iron",
        world_uv_scale=2.2,
    )


def _add_plank_snow_ridge(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    y_stops: tuple[float, ...],
    bow_d_list: tuple[float, ...],
    bow_s_list: tuple[float, ...],
    crest_heights: tuple[float, ...],
    x_front_ground: float,
    s_top: float,
    d_back: float,
    plank_t: float,
) -> None:
    """Sculpted 3-span undulating matte alpine snow ridge resting seamlessly along
    the top bevel of a horizontal plank (3-gon cross-section -> 20 tris)."""
    u_post = Vector((math.sin(TILT_RAD), 0.0, math.cos(TILT_RAD)))
    n_front = Vector((-math.cos(TILT_RAD), 0.0, math.sin(TILT_RAD)))
    origin = Vector((x_front_ground, 0.0, 0.0))

    rings: list[list[Vector]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []

    for y_val, bd, bs, ch in zip(y_stops, bow_d_list, bow_s_list, crest_heights):
        st = s_top + bs
        df = d_back + plank_t + bd
        # Embed snow underside 12 mm into plank top so zero gap appears anywhere
        # CCW in (d along n_front, s along u_post) -> outward normal +Y
        profile_ds = [
            (d_back + 0.008, st - 0.012),           # rear base tucked on plank top
            (df - 0.006, st - 0.014),               # front snow lip overhanging bevel slightly
            (0.5 * (d_back + df) + 0.008, st + ch), # smooth sunlit snow crest
        ]
        ring = []
        for d_v, s_v in profile_ds:
            base_xz = origin + u_post * s_v + n_front * d_v
            ring.append(Vector((base_xz.x, y_val, base_xz.z)))
        rings.append(ring)
        ring_cols.append([snow_col(0.35), snow_col(0.68), snow_col(1.00)])

    _add_closed_multi_loft(
        bm,
        uv_layer,
        col_layer,
        rings,
        ring_cols,
        mat_idx=MAT_SNOW,
        uv_mode="snow",
        world_uv_scale=0.65,
    )


def _add_post_snow_pillow(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    y_center: float,
    x_at_z0: float,
    dx_dz: float,
    z_top: float,
    half_x: float,
    half_y: float,
    top_slope_dz: float,
    pillow_h: float,
) -> None:
    """Sculpted beveled alpine snow pillow resting atop an exposed front post crown."""
    xc_base = x_at_z0 + dx_dz * (z_top - 0.015)
    xc_top = x_at_z0 + dx_dz * (z_top + pillow_h)

    sq_b = _rect_2d(half_x * 1.06, half_y * 1.06)
    sq_t = _rect_2d(half_x * 0.54, half_y * 0.58)

    ring_a = []
    ring_b = []
    for (px_b, py_b), (px_t, py_t) in zip(sq_b, sq_t):
        frac_x = px_b / max(half_x, 1e-6)
        zb = z_top - 0.014 - 0.5 * (frac_x + 1.0) * top_slope_dz
        zt = z_top + pillow_h - 0.35 * (frac_x + 1.0) * top_slope_dz
        ring_a.append(Vector((xc_base + px_b, y_center + py_b, zb)))
        ring_b.append(Vector((xc_top + px_t, y_center + py_t, zt)))

    cols_a = [snow_col(0.45)] * 4
    cols_b = [snow_col(1.00)] * 4
    _add_closed_loft(
        bm,
        uv_layer,
        col_layer,
        ring_a,
        ring_b,
        cols_a,
        cols_b,
        mat_idx=MAT_SNOW,
        uv_mode="snow",
        world_uv_scale=0.80,
    )


def _add_snow_drift_cushion(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    y_stops: tuple[float, ...],
    wave_dz: tuple[float, ...] = (0.000, 0.045, -0.022, 0.000),
    wave_dx: tuple[float, ...] = (0.000, 0.035, -0.025, 0.000),
) -> None:
    """Low wind-carved matte snow-drift cushion tucked cleanly behind the bottom sill,
    seamless at Y = +/-3.000 m, with a buried -0.78 m skirt so it never floats on
    steep 35 deg snowy slopes (3 spans, 6-gon section -> 44 tris)."""
    skirt_z = -0.780

    rings: list[list[Vector]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []

    for y_val, dz, dx in zip(y_stops, wave_dz, wave_dx):
        # Ordered CCW when viewed from +Y (i.e. CW in standard X-right, Z-up):
        #   buried front skirt -> front toe -> front rise -> crest -> rear toe -> buried rear skirt
        # Tucked cleanly inside the A-frame belly (between front posts & rear struts) so on a
        # 35 deg slope the snow drift merges naturally into the hillside with zero boxy overhang
        # while both posts, struts, and drift skirt stay solidly buried (> 30 cm below slope).
        pts_xz = [
            (-0.380, skirt_z),                  # 0: buried front skirt bottom
            (-0.420, -0.100),                   # 1: front toe curving cleanly beneath Z = 0
            (-0.160 + dx, 0.185 + dz * 0.75),   # 2: windward breast rising behind front posts
            (0.160 + dx, 0.255 + dz),           # 3: smooth wind-carved lee crest over sill
            (0.510, 0.020),                     # 4: lee tail tucked right inside rear strut base
            (0.630, skirt_z),                   # 5: sloped buried rear skirt following strut pitch
        ]
        cols = [
            snow_col(0.10),  # deep buried shadow
            snow_col(0.45),  # front snow toe
            snow_col(0.88),  # sunlit windward shoulder
            snow_col(1.00),  # brightest wind-carved snow crest
            snow_col(0.42),  # shaded lee tail
            snow_col(0.10),  # deep buried shadow
        ]
        rings.append([Vector((px, y_val, pz)) for (px, pz) in pts_xz])
        ring_cols.append(cols)

    _add_closed_multi_loft(
        bm,
        uv_layer,
        col_layer,
        rings,
        ring_cols,
        mat_idx=MAT_SNOW,
        uv_mode="snow",
        world_uv_scale=0.55,
    )


# ---------------------------------------------------------------------------
# Main snow fence builder (Pass 2 High-Detail Polish)
# ---------------------------------------------------------------------------


def build_snow_fence(
    mats: list[bpy.types.Material],
    asset_id: str = ASSET_ID,
    variant: str = "balanced",
) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # Core structural layout
    x_front_ground = -0.440
    dx_dz_front = math.tan(TILT_RAD)  # +0.32492 (18 deg backward lean)

    z_apex = 1.720
    x_apex = x_front_ground + dx_dz_front * z_apex + 0.020
    x_rear_ground = 0.580
    dx_dz_rear = (x_apex - x_rear_ground) / z_apex

    post_hd = 0.080
    post_hy = 0.085
    strut_hd = 0.072
    strut_hy = 0.075
    sec_front = math.hypot(1.0, dx_dz_front)

    # ------------------------------------------------------------------
    # 1. Three chunky timber A-frame trestles (Y = -2.20, 0.00, +2.20 m)
    # ------------------------------------------------------------------
    for t_idx, ty in enumerate(TRESTLE_YS):
        # 1a) Main sloped front timber post (6-sided front-chamfered, Z = -0.90..+2.22 m)
        _add_sloped_beam(
            bm,
            uv_layer,
            col_layer,
            y_center=ty,
            x_at_z0=x_front_ground,
            dx_dz=dx_dz_front,
            z0=BURIED_Z0,
            z1=POST_TOP_Z,
            half_depth_perp=post_hd,
            half_width_y=post_hy,
            chamfer=0.022,
            top_slope_dz=0.045,
            mat_idx=MAT_WOOD,
            col_bot=ao_col(0.64, cool=0.50),
            col_top=ao_col(0.96, warm=0.14),
            wood_lane=(t_idx * 2) % 4,
            v_offset=t_idx * 0.27,
        )

        # 1b) Rear A-frame compression strut (Z = -0.90..+1.76 m)
        _add_sloped_beam(
            bm,
            uv_layer,
            col_layer,
            y_center=ty,
            x_at_z0=x_rear_ground,
            dx_dz=dx_dz_rear,
            z0=BURIED_Z0,
            z1=z_apex + 0.040,
            half_depth_perp=strut_hd,
            half_width_y=strut_hy,
            chamfer=0.0,
            top_slope_dz=0.0,
            mat_idx=MAT_WOOD,
            col_bot=ao_col(0.63, cool=0.55),
            col_top=ao_col(0.88, cool=0.10),
            wood_lane=(t_idx * 2 + 1) % 4,
            v_offset=0.15 + t_idx * 0.31,
        )

        # 1c) Lower horizontal sill tie beam (Z = +0.11..+0.24 m, cradled by snow drift)
        z_low_mid = 0.175
        x_low_f = x_front_ground + dx_dz_front * z_low_mid - 0.025
        x_low_r = x_rear_ground + dx_dz_rear * z_low_mid + 0.135
        _add_box_along_x(
            bm,
            uv_layer,
            col_layer,
            x0=x_low_f,
            x1=x_low_r,
            y_center=ty,
            hy=0.064,
            z0=0.110,
            z1=0.245,
            mat_idx=MAT_WOOD,
            col_bot=ao_col(0.73, cool=0.32),
            col_top=ao_col(0.88, warm=0.06),
            uv_mode="wood",
            wood_lane=(t_idx + 2) % 4,
            v_offset=0.41 + t_idx * 0.19,
        )

        # 1d) Mid horizontal collar tie beam (Z = +0.92..+1.04 m)
        z_mid = 0.980
        x_mid_f = x_front_ground + dx_dz_front * z_mid - 0.015
        x_mid_r = x_rear_ground + dx_dz_rear * z_mid + 0.115
        _add_box_along_x(
            bm,
            uv_layer,
            col_layer,
            x0=x_mid_f,
            x1=x_mid_r,
            y_center=ty,
            hy=0.058,
            z0=0.920,
            z1=1.040,
            mat_idx=MAT_WOOD,
            col_bot=ao_col(0.78, cool=0.20),
            col_top=ao_col(0.92, warm=0.10),
            uv_mode="wood",
            wood_lane=(t_idx + 3) % 4,
            v_offset=0.13 + t_idx * 0.23,
        )

        # 1e) Wrap-through forged-iron apex gusset bracket clasping both cheeks (-Y/+Y)
        gx0 = x_front_ground + dx_dz_front * 1.56 - 0.018
        gx1 = x_front_ground + dx_dz_front * 1.80 + 0.012
        gx2 = x_rear_ground + dx_dz_rear * 1.76 + 0.095
        gx3 = x_rear_ground + dx_dz_rear * 1.56 + 0.095
        apex_pts = [
            (gx0, 1.560),
            (gx1, 1.790),
            (gx2, 1.760),
            (gx3, 1.560),
        ]
        _add_y_extruded_polygon(
            bm,
            uv_layer,
            col_layer,
            y0=ty - post_hy - 0.020,
            y1=ty + post_hy + 0.020,
            pts_xz=apex_pts,
            mat_idx=MAT_IRON,
            col_bot=ao_col(0.83, cool=0.16),
            col_top=ao_col(0.96, cool=0.04),
        )

        # 1f) Proud forged-iron through-bolt pinning both cheeks of the apex gusset
        bx_apex = 0.5 * (gx0 + gx3) + 0.015
        bz_apex = 1.675
        hb_apex = 0.030
        _add_y_extruded_polygon(
            bm,
            uv_layer,
            col_layer,
            y0=ty - post_hy - 0.048,
            y1=ty + post_hy + 0.048,
            pts_xz=[
                (bx_apex - hb_apex, bz_apex - hb_apex),
                (bx_apex - hb_apex, bz_apex + hb_apex),
                (bx_apex + hb_apex, bz_apex + hb_apex),
                (bx_apex + hb_apex, bz_apex - hb_apex),
            ],
            mat_idx=MAT_IRON,
            col_bot=ao_col(0.88, cool=0.10),
            col_top=ao_col(1.00, cool=0.00),
            uv_scale=2.2,
        )

        # 1g) Proud forged-iron through-bolt pinning the mid collar tie to rear strut
        bx_mid = x_rear_ground + dx_dz_rear * z_mid
        hb_mid = 0.026
        _add_y_extruded_polygon(
            bm,
            uv_layer,
            col_layer,
            y0=ty - strut_hy - 0.036,
            y1=ty + strut_hy + 0.036,
            pts_xz=[
                (bx_mid - hb_mid, z_mid - hb_mid),
                (bx_mid - hb_mid, z_mid + hb_mid),
                (bx_mid + hb_mid, z_mid + hb_mid),
                (bx_mid + hb_mid, z_mid - hb_mid),
            ],
            mat_idx=MAT_IRON,
            col_bot=ao_col(0.86, cool=0.12),
            col_top=ao_col(0.98, cool=0.02),
            uv_scale=2.2,
        )

        # 1h) Forged-iron collar strap wrapping the rear-strut / lower-tie joint
        rx_joint = x_rear_ground + dx_dz_rear * z_low_mid
        _add_box_along_x(
            bm,
            uv_layer,
            col_layer,
            x0=rx_joint - 0.110,
            x1=rx_joint + 0.110,
            y_center=ty,
            hy=strut_hy + 0.018,
            z0=0.104,
            z1=0.252,
            mat_idx=MAT_IRON,
            col_bot=ao_col(0.80, cool=0.20),
            col_top=ao_col(0.95, cool=0.04),
            uv_mode="iron",
        )

        # 1i) Forged-iron weather-cap strap clamping the exposed front post crown
        z_cap0 = POST_TOP_Z - 0.105
        z_cap1 = POST_TOP_Z - 0.042
        xc_cap0 = x_front_ground + dx_dz_front * z_cap0
        xc_cap1 = x_front_ground + dx_dz_front * z_cap1
        hx_cap = (post_hd + 0.014) * sec_front
        _add_y_extruded_polygon(
            bm,
            uv_layer,
            col_layer,
            y0=ty - post_hy - 0.016,
            y1=ty + post_hy + 0.016,
            pts_xz=[
                (xc_cap0 - hx_cap, z_cap0),
                (xc_cap1 - hx_cap, z_cap1),
                (xc_cap1 + hx_cap, z_cap1 - 0.018),
                (xc_cap0 + hx_cap, z_cap0 - 0.018),
            ],
            mat_idx=MAT_IRON,
            col_bot=ao_col(0.84, cool=0.14),
            col_top=ao_col(0.98, cool=0.02),
            uv_scale=2.0,
        )

        # 1j) Sculpted matte alpine snow pillow cap atop each front post crown
        _add_post_snow_pillow(
            bm,
            uv_layer,
            col_layer,
            y_center=ty,
            x_at_z0=x_front_ground,
            dx_dz=dx_dz_front,
            z_top=POST_TOP_Z,
            half_x=post_hd * sec_front,
            half_y=post_hy,
            top_slope_dz=0.045,
            pillow_h=0.068 + (0.010 if t_idx == 1 else 0.0),
        )

    # ------------------------------------------------------------------
    # 2. Five bold subdivided weathered-larch planks (Y = -3.000..+3.000 m)
    #    3 spans with subtle handcrafted timber bow & top-front sun chamfer;
    #    end profiles at Y = +/-3.000 m are strictly un-bowed for seamless chaining.
    # ------------------------------------------------------------------
    y_stops = (-TILE_HALF_Y, -1.000, 1.000, TILE_HALF_Y)

    if variant == "drifted":
        # Heavy alpine snow-drift variant: snow ridges on top 3 planks + deeper lee drift
        plank_specs = [
            (
                0.420, 0.244, 0.092,
                (0.0, 0.004, -0.006, 0.0), (0.0, -0.003, 0.004, 0.0),
                ao_col(0.80, cool=0.24), ao_col(0.91, warm=0.04), 0, 0.12, None,
            ),
            (
                0.830, 0.238, 0.088,
                (0.0, -0.006, 0.005, 0.0), (0.0, 0.004, -0.005, 0.0),
                ao_col(0.84, cool=0.18), ao_col(0.94, warm=0.08), 2, 0.48, None,
            ),
            (
                1.240, 0.242, 0.091,
                (0.0, 0.005, 0.006, 0.0), (0.0, -0.004, 0.005, 0.0),
                ao_col(0.86, cool=0.14), ao_col(0.96, warm=0.10), 1, 0.82,
                (0.026, 0.046, 0.038, 0.026),  # extra snow ledge on 3rd plank
            ),
            (
                1.650, 0.236, 0.089,
                (0.0, -0.005, -0.004, 0.0), (0.0, 0.005, -0.004, 0.0),
                ao_col(0.89, cool=0.10), ao_col(0.98, warm=0.14), 3, 0.29,
                (0.048, 0.078, 0.068, 0.048),  # thick snow cushion on 4th plank
            ),
            (
                2.060, 0.244, 0.092,
                (0.0, 0.006, -0.004, 0.0), (0.0, -0.003, 0.005, 0.0),
                ao_col(0.91, cool=0.06), ao_col(1.00, warm=0.18), 0, 0.67,
                (0.064, 0.104, 0.092, 0.064),  # deep sculpted snow crest along top plank
            ),
        ]
        drift_dz = (0.000, 0.210, 0.155, 0.000)
        drift_dx = (0.000, 0.055, 0.025, 0.000)
    elif variant == "weathered":
        # Wind-scoured bare-timber variant: minimal snow dust, one fresh pale replacement plank
        plank_specs = [
            (
                0.420, 0.244, 0.092,
                (0.0, -0.007, 0.006, 0.0), (0.0, 0.005, -0.004, 0.0),
                ao_col(0.79, cool=0.26), ao_col(0.90, warm=0.02), 1, 0.18, None,
            ),
            (
                0.830, 0.238, 0.088,
                (0.0, 0.008, -0.006, 0.0), (0.0, -0.006, 0.005, 0.0),
                ao_col(0.83, cool=0.20), ao_col(0.93, warm=0.06), 3, 0.55, None,
            ),
            (
                1.240, 0.242, 0.091,
                (0.0, -0.004, 0.007, 0.0), (0.0, 0.004, -0.005, 0.0),
                ao_col(0.92, warm=0.16), ao_col(1.00, warm=0.26), 0, 0.34, None,  # fresh pale replacement larch plank
            ),
            (
                1.650, 0.236, 0.089,
                (0.0, 0.006, 0.005, 0.0), (0.0, -0.005, 0.004, 0.0),
                ao_col(0.87, cool=0.14), ao_col(0.96, warm=0.10), 2, 0.72, None,
            ),
            (
                2.060, 0.244, 0.092,
                (0.0, -0.005, 0.006, 0.0), (0.0, 0.004, -0.005, 0.0),
                ao_col(0.90, cool=0.08), ao_col(0.99, warm=0.15), 1, 0.09,
                (0.026, 0.036, 0.028, 0.026),  # light wind-scoured snow rim on top plank only
            ),
        ]
        drift_dz = (0.000, -0.055, -0.075, 0.000)
        drift_dx = (0.000, -0.025, -0.035, 0.000)
    else:
        plank_specs = [
            # (s_c, height, thick, bow_d, bow_s, ao_bot, ao_top, lane, v_off, snow_crests)
            (
                0.420, 0.244, 0.092,
                (0.0, 0.006, -0.005, 0.0),
                (0.0, -0.004, 0.005, 0.0),
                ao_col(0.80, cool=0.24), ao_col(0.91, warm=0.04), 0, 0.05, None,
            ),
            (
                0.830, 0.238, 0.088,
                (0.0, -0.005, 0.007, 0.0),
                (0.0, 0.005, -0.004, 0.0),
                ao_col(0.84, cool=0.18), ao_col(0.94, warm=0.08), 2, 0.42, None,
            ),
            (
                1.240, 0.242, 0.091,
                (0.0, 0.007, 0.004, 0.0),
                (0.0, -0.005, 0.004, 0.0),
                ao_col(0.86, cool=0.14), ao_col(0.96, warm=0.10), 1, 0.78, None,
            ),
            (
                1.650, 0.236, 0.089,
                (0.0, -0.004, -0.006, 0.0),
                (0.0, 0.004, -0.005, 0.0),
                ao_col(0.89, cool=0.10), ao_col(0.98, warm=0.14), 3, 0.23,
                (0.036, 0.054, 0.042, 0.036),  # medium snow ledge along 4th plank
            ),
            (
                2.060, 0.244, 0.092,
                (0.0, 0.005, -0.005, 0.0),
                (0.0, -0.004, 0.006, 0.0),
                ao_col(0.91, cool=0.06), ao_col(1.00, warm=0.18), 0, 0.61,
                (0.052, 0.076, 0.062, 0.052),  # bold snow ridge along top plank
            ),
        ]
        drift_dz = (0.000, 0.045, -0.022, 0.000)
        drift_dx = (0.000, 0.035, -0.025, 0.000)

    d_back = post_hd - 0.008
    for s_c, p_h, p_t, bd_list, bs_list, c_bot, c_top, lane, v_off, snow_h in plank_specs:
        _add_subdivided_plank_y(
            bm,
            uv_layer,
            col_layer,
            y_stops=y_stops,
            bow_d_list=bd_list,
            bow_s_list=bs_list,
            x_front_ground=x_front_ground,
            s_center=s_c,
            plank_h=p_h,
            d_back=d_back,
            plank_t=p_t,
            chamfer=0.022,
            col_bot=c_bot,
            col_top=c_top,
            wood_lane=lane,
            v_offset=v_off,
        )

        # Upgraded 2-tier beveled washer plate + proud forged-iron bolt head at each trestle
        for ty in TRESTLE_YS:
            bd_here = _eval_piecewise_linear(y_stops, bd_list, ty)
            bs_here = _eval_piecewise_linear(y_stops, bs_list, ty)
            _add_front_washer_bolt(
                bm,
                uv_layer,
                col_layer,
                y_center=ty,
                x_front_ground=x_front_ground,
                s_center=s_c + bs_here,
                d_surface=d_back + p_t + bd_here,
            )

        # Subtle matte snow ridge resting along upper plank top bevels
        if snow_h is not None:
            _add_plank_snow_ridge(
                bm,
                uv_layer,
                col_layer,
                y_stops=y_stops,
                bow_d_list=bd_list,
                bow_s_list=bs_list,
                crest_heights=snow_h,
                x_front_ground=x_front_ground,
                s_top=s_c + 0.5 * p_h,
                d_back=d_back,
                plank_t=p_t,
            )

    # ------------------------------------------------------------------
    # 3. Wind-carved matte snow-drift cushion behind bottom sill
    #    Seamless at Y = +/-3.000 m, buried to Z = -0.78 m for 35 deg slopes
    # ------------------------------------------------------------------
    _add_snow_drift_cushion(bm, uv_layer, col_layer, y_stops=y_stops, wave_dz=drift_dz, wave_dx=drift_dx)

    # Smooth shading by default (selective sharp creases via EDGE_SPLIT below)
    for f in bm.faces:
        f.smooth = True

    mesh = bpy.data.meshes.new(asset_id)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    for m in mats:
        mesh.materials.append(m)
    mesh.update()

    obj = bpy.data.objects.new(asset_id, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)

    # Selective sharp creases at 46 deg via EDGE_SPLIT (keeps sculpted snow drift smooth)
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(46.0)
    mod.use_edge_sharp = False
    return obj


# ---------------------------------------------------------------------------
# glTF export & programmatic verification (deduplicated shared URIs)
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

    # Normalize URIs to shared ../textures/*.png, remove stray copies in models/, and deduplicate images[]
    old_images = doc.get("images", [])
    dedup_images = []
    uri_to_new_idx: dict[str, int] = {}
    old_to_new_idx: dict[int, int] = {}

    for old_idx, img in enumerate(old_images):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old_uri).lower()
        if "iron" in raw:
            name = TEX_IRON
        elif "penguin" in raw or "snow" in raw or "rock" in raw or "plaster" in raw:
            name = TEX_SNOW
        else:
            name = TEX_WOOD
        uri = f"../textures/{name}"
        if uri not in uri_to_new_idx:
            uri_to_new_idx[uri] = len(dedup_images)
            dedup_images.append({"name": name, "uri": uri})
        old_to_new_idx[old_idx] = uri_to_new_idx[uri]

    doc["images"] = dedup_images
    for tex in doc.get("textures", []):
        if "source" in tex:
            tex["source"] = old_to_new_idx[tex["source"]]

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        exts = mat.setdefault("extensions", {})
        exts["KHR_materials_specular"] = {"specularFactor": 0.0}

    for node in doc.get("nodes", []):
        node.pop("translation", None)
        node.pop("rotation", None)
        node.pop("scale", None)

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

    allowed_uris = {
        f"../textures/{TEX_WOOD}",
        f"../textures/{TEX_IRON}",
        f"../textures/{TEX_SNOW}",
    }
    uris = []
    for img in doc.get("images", []):
        uri = img.get("uri", "")
        assert uri in allowed_uris, f"unexpected texture URI: {uri}"
        disk = os.path.normpath(os.path.join(os.path.dirname(path), uri))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"
        uris.append(uri)
    assert len(uris) == len(set(uris)), f"duplicate image URIs in glTF: {uris}"
    for fname in (TEX_WOOD, TEX_IRON, TEX_SNOW):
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

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    all_tris = []
    normal_mismatches = 0
    surfaces = []
    max_xz_r = 0.0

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
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"

    tile_len_z = mx[2] - mn[2]
    assert abs(tile_len_z - 6.0) < 1e-3, f"expected exact 6.000 m glTF Z tile length, got {tile_len_z:.4f}"
    assert abs(mn[1] - BURIED_Z0) < 1e-3, f"expected buried depth {BURIED_Z0:.3f} m, got {mn[1]:.4f}"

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
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(doc.get("materials", [])),
        "surfaces": surfaces,
        "textures": uris,
    }


# ---------------------------------------------------------------------------
# Final 4-Panel Cycles Preview (24 samples, 640x400 each -> 1280x800)
#   Top-Left:     Front 3/4 (slatted windward face, snow caps, drift, washer-bolts)
#   Top-Right:    Rear A-frame close-up (gussets, through-bolts, collars, crown straps)
#   Bottom-Left:  2-tile seamless chain check (Y = -3.0 & +3.0 -> 12.0 m span)
#   Bottom-Right: 35 deg snowy slope grounding check (verifying zero floating edges)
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
    slope_deg: float = 0.0,
    sun_yaw_deg: float = -35.0,
    fill_loc: Vector = Vector((-10.0, -10.0, 6.0)),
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

    if abs(slope_deg) > 0.1:
        # Steep 35 deg snowy alpine mountainside dropping down toward +X
        # (passing cleanly through origin Z = 0 at X = 0)
        bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0.0, 0.0, 0.0))
        splane = bpy.context.active_object
        splane.rotation_euler = (0.0, math.radians(slope_deg), 0.0)
        splane.data.materials.append(
            _make_simple_mat("SnowSlope35", hex_lin_rgba(0xDCE5EE), alpha=1.0)
        )
        created.append(splane)

        # Subtle cool rock/snow cliff band along the near slope edge so the 35 deg pitch reads crisply
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -3.55, 0.0))
        sbar = bpy.context.active_object
        sbar.scale = (6.8, 0.04, 0.04)
        sbar.rotation_euler = (0.0, math.radians(slope_deg), 0.0)
        sbar.data.materials.append(
            _make_simple_mat("SlopeGradeLine", (0.14, 0.66, 0.82, 1.0), alpha=1.0)
        )
        created.append(sbar)
    else:
        # Matte alpine snowy ridge ground at Z = 0.0
        bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
        gplane = bpy.context.active_object
        gplane.data.materials.append(
            _make_simple_mat("AlpineSnowGround", hex_lin_rgba(0xD8E2EC), alpha=1.0)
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
    sun.data.energy = 2.65
    sun.data.color = (1.0, 0.96, 0.90)
    sun.rotation_euler = (math.radians(44.0), 0.0, math.radians(sun_yaw_deg))

    bpy.ops.object.light_add(type="AREA", location=fill_loc)
    fill = bpy.context.active_object
    fill.data.energy = 420.0
    fill.data.size = 10.0
    fill.data.color = (0.80, 0.90, 1.0)
    _aim_camera(fill, fill_loc, cam_target)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = lens
    cam.data.clip_start = 0.1
    cam.data.clip_end = 160.0
    _aim_camera(cam, cam_loc, cam_target)
    scene.camera = cam

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    bpy.ops.render.render(write_still=True)

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)


def render_final_preview(obj: bpy.types.Object) -> str:
    """Render final 4-panel Cycles preview (24 samples, 640x400 per panel -> 1280x800)."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")

    p_tl = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_tl.png")
    p_tr = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_tr.png")
    p_bl = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_bl.png")
    p_br = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_br.png")

    pw, ph = 640, 400

    # Top-Left: Front 3/4 view (slatted windward face, snow ridges, washer-bolts, drift)
    _render_panel(
        obj,
        [(0.0, 0.0, 0.0, "front34")],
        p_tl,
        cam_loc=Vector((-6.5, -5.7, 2.50)),
        cam_target=Vector((0.0, 0.0, 1.08)),
        lens=44.0,
        slope_deg=0.0,
        sun_yaw_deg=-52.0,
        fill_loc=Vector((-8.0, 6.0, 5.0)),
        res_x=pw,
        res_y=ph,
        samples=24,
    )

    # Top-Right: Rear A-frame close-up (apex gussets, through-bolts, collars, crown caps, drift)
    _render_panel(
        obj,
        [(0.0, 0.0, 0.0, "rear_closeup")],
        p_tr,
        cam_loc=Vector((3.95, -2.85, 1.75)),
        cam_target=Vector((0.08, 0.25, 1.16)),
        lens=44.0,
        slope_deg=0.0,
        sun_yaw_deg=54.0,
        fill_loc=Vector((6.5, 4.5, 4.5)),
        res_x=pw,
        res_y=ph,
        samples=24,
    )

    # Bottom-Left: 2-tile seamless chain check (Y = -3.0 & Y = +3.0 -> seam at Y = 0.0)
    _render_panel(
        obj,
        [
            (0.0, -TILE_HALF_Y, 0.0, "tile_0"),
            (0.0, TILE_HALF_Y, 0.0, "tile_1"),
        ],
        p_bl,
        cam_loc=Vector((-11.8, -9.6, 3.65)),
        cam_target=Vector((0.0, 0.15, 1.02)),
        lens=40.0,
        slope_deg=0.0,
        sun_yaw_deg=-48.0,
        fill_loc=Vector((-10.0, 8.0, 6.0)),
        res_x=pw,
        res_y=ph,
        samples=24,
    )

    # Bottom-Right: 35 deg snowy slope grounding check (verifying zero floating edges!)
    _render_panel(
        obj,
        [(0.0, 0.0, 0.0, "slope35")],
        p_br,
        cam_loc=Vector((3.10, -7.80, 1.15)),
        cam_target=Vector((0.15, 0.0, 0.72)),
        lens=44.0,
        slope_deg=35.0,
        sun_yaw_deg=38.0,
        fill_loc=Vector((-6.0, -8.0, 5.0)),
        res_x=pw,
        res_y=ph,
        samples=24,
    )

    # Composite 2x2 grid into exact 1280x800 PNG (Blender pixel buffer is bottom-to-top)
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
        dst_y = y
        src_off = y * row_stride
        dst_off_l = (dst_y * full_w) * 4
        dst_off_r = (dst_y * full_w + pw) * 4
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

    print(f"rendered 4-panel final preview {out_path} ({full_w}x{full_h})")
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def render_snow_fence_variants_preview(
    sf_drifted: bpy.types.Object,
    sf_balanced: bpy.types.Object,
    sf_weathered: bpy.types.Object,
) -> str:
    """Cycles render of all 3 snow fence variants chained along Y (18 m ridge run)."""
    out_path = os.path.join(PREVIEW_DIR, "pp_snow_fence_variants.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT") or o.name.startswith("Preview"):
            bpy.data.objects.remove(o, do_unlink=True)

    sf_drifted.location = Vector((0.0, -6.0, 0.0))
    sf_balanced.location = Vector((0.0, 0.0, 0.0))
    sf_weathered.location = Vector((0.0, 6.0, 0.0))

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 640
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = bpy.data.worlds.new("SnowFenceVariantsWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.60, 0.78, 0.94, 1.0)
        bg.inputs["Strength"].default_value = 0.90

    sun_d = bpy.data.lights.new("SunSF", type="SUN")
    sun_d.energy = 3.2
    sun_d.color = (1.0, 0.96, 0.88)
    sun_o = bpy.data.objects.new("SunSF", sun_d)
    bpy.context.collection.objects.link(sun_o)
    sun_o.rotation_euler = Vector((0.55, 0.45, -0.70)).normalized().to_track_quat("-Z", "Y").to_euler()

    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "PreviewSnowGroundSF"
    ground.data.materials.append(_make_simple_mat("AlpineSnowGround", (0.78, 0.84, 0.90, 1.0)))

    cam_d = bpy.data.cameras.new("CamSF")
    cam_d.lens = 36.0
    cam_o = bpy.data.objects.new("CamSF", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    _aim_camera(cam_o, Vector((-14.5, -8.5, 4.2)), Vector((0.0, 0.0, 1.1)))

    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    for sf in (sf_drifted, sf_balanced, sf_weathered):
        sf.location = Vector((0.0, 0.0, 0.0))
    return out_path


def main() -> int:
    clear_scene()
    mats = [
        load_readonly_matte_material("AlpineLarch", TEX_WOOD),
        load_readonly_matte_material("ForgedIron", TEX_IRON),
        load_readonly_matte_material("AlpineSnow", TEX_SNOW),
    ]
    sf_balanced = build_snow_fence(mats, ASSET_ID, variant="balanced")
    sf_drifted = build_snow_fence(mats, "pp_snow_fence_drifted", variant="drifted")
    sf_weathered = build_snow_fence(mats, "pp_snow_fence_weathered", variant="weathered")

    for aid, obj in (
        (ASSET_ID, sf_balanced),
        ("pp_snow_fence_drifted", sf_drifted),
        ("pp_snow_fence_weathered", sf_weathered),
    ):
        gltf_path = export_gltf(obj, aid)
        stats = verify_gltf(gltf_path)
        mn = stats["aabb_min"]
        mx = stats["aabb_max"]
        sz = stats["size"]
        print(
            f"VERIFIED {aid}: tris={stats['tris']} surfs={stats['surfaces']} "
            f"aabb_min={[round(v, 3) for v in mn]} aabb_size={[round(v, 3) for v in sz]} "
            f"rad={stats['footprint_radius_m']:.3f} shells={stats['closed_shells']} "
            f"c0=[{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}]"
        )

    preview_path = render_snow_fence_variants_preview(sf_drifted, sf_balanced, sf_weathered)
    print(f"PREVIEW: {preview_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
