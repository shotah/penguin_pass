# SPDX-License-Identifier: CC0-1.0
"""Author `pp_jungle_dock_1` — Heroic Tropical Riverbank Mangrove Tree.

Replaces weeping willow as the jungle `water.dock_tree_id`: a sweeping,
water-leaning tropical mangrove with an iconic arching stilt-root cage,
sculptural diverging twin stems, visible primary/secondary boughs, anchored
aerial drop-roots and liana loops, lush riverside collar fronds, and a broad
two-tier smooth-shaded emerald-jade umbrella canopy.

Outputs:
- godot/assets/penguin-pass/models/pp_jungle_dock_1.gltf (+ pp_jungle_dock_1.bin)
- tools/models/previews/pp_jungle_dock_1.png (3-panel preview: front 3/4,
  side 3/4, and 35-degree riverbank slope-grounding test)

Reuses existing shared pack textures read-only (never overwrites them):
- ../textures/jungle_bark.png
- ../textures/jungle_foliage.png

Coordinate contract (Blender Z-up, 1 unit = 1 m):
- Above-ground height: ~10.6–10.9 m above Z = 0.0
- Broad leaning tropical umbrella spread: ~10.5 m across
- Buried roots: central fluted taproot core + 8 arching mangrove stilt roots
  + 3 forked knee-braces + 2 outer aerial drop-roots all extending cleanly to
  closed flat bottom caps at Z = -2.60 m (`origin_at_base: false`, `lift_m: 0.0`)
- 100% solid opaque matte 3D geometry (~3,100–3,600 tris, zero alpha cards),
  smooth shading by default, zero inverted closed shells, safe linear
  COLOR_0 >= 0.27, no COLOR_1.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_dock.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys
from collections import defaultdict

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_jungle_dock_1"
BARK_TEX_NAME = "jungle_bark.png"
FOLIAGE_TEX_NAME = "jungle_foliage.png"

# Key structural constants (Blender Z-up, metres)
ROOT_Z = -2.60          # Deep buried riverbank root anchor plane (safe on 35-deg slopes)
COLLAR_Z = 1.52         # Main twin-stem crotch above the stilt-root cage

# (mat_name, tex_name, linear_tint_rgb)
MATERIAL_SPECS = [
    ("Bark_Jungle",         BARK_TEX_NAME,    (1.00, 1.00, 1.00)),
    ("Foliage_Jungle",      FOLIAGE_TEX_NAME, (1.00, 1.00, 1.00)),
    ("Foliage_Jungle_Deep", FOLIAGE_TEX_NAME, (0.78, 0.90, 0.88)),
]
MAT_IDX = {name: i for i, (name, _, _) in enumerate(MATERIAL_SPECS)}


# ---------------------------------------------------------------------------
# Deterministic math & colour helpers
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(x: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + seed * 311.7) * 43758.5453123)


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(e0: float, e1: float, x: float) -> float:
    if abs(e1 - e0) < 1e-8:
        return 0.0
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def safe_srgb_col(r: float, g: float, b: float) -> tuple[float, float, float, float]:
    """Clamp sRGB vertex colour >= 0.58 so exported linear COLOR_0 stays >= 0.29."""
    return (
        clamp(r, 0.58, 1.0),
        clamp(g, 0.58, 1.0),
        clamp(b, 0.58, 1.0),
        1.0,
    )


# ---------------------------------------------------------------------------
# Textured Matte Materials (read-only reuse of shared jungle_*.png)
# ---------------------------------------------------------------------------


def make_textured_material(
    name: str,
    tex_path: str,
    tint_linear: tuple[float, float, float],
) -> bpy.types.Material:
    if not os.path.isfile(tex_path):
        raise FileNotFoundError(f"Expected shared texture missing: {tex_path}")
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")

    img = bpy.data.images.load(tex_path, check_existing=True)
    img.colorspace_settings.name = "sRGB"

    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = img

    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Col"

    mix1 = nodes.new(type="ShaderNodeMix")
    mix1.data_type = "RGBA"
    mix1.blend_type = "MULTIPLY"
    mix1.inputs["Factor"].default_value = 1.0
    links.new(tex.outputs["Color"], mix1.inputs["A"])
    links.new(vc.outputs["Color"], mix1.inputs["B"])

    if tint_linear != (1.0, 1.0, 1.0):
        tint_node = nodes.new(type="ShaderNodeRGB")
        tint_node.outputs[0].default_value = (*tint_linear, 1.0)
        mix2 = nodes.new(type="ShaderNodeMix")
        mix2.data_type = "RGBA"
        mix2.blend_type = "MULTIPLY"
        mix2.inputs["Factor"].default_value = 1.0
        links.new(mix1.outputs["Result"], mix2.inputs["A"])
        links.new(tint_node.outputs[0], mix2.inputs["B"])
        links.new(mix2.outputs["Result"], bsdf.inputs["Base Color"])
    else:
        links.new(mix1.outputs["Result"], bsdf.inputs["Base Color"])

    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# BMesh smooth outward-wound geometry builders
# ---------------------------------------------------------------------------


def _ensure_layers(bm: bmesh.types.BMesh):
    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.get("Col")
    if col_layer is None:
        col_layer = bm.loops.layers.color.new("Col")
    return uv_layer, col_layer


def _add_face_outward(
    bm: bmesh.types.BMesh,
    verts: tuple[bmesh.types.BMVert, ...],
    expected_normal: Vector,
    mat_idx: int,
    uv_layer,
    col_layer,
    uvs: tuple[tuple[float, float], ...],
    cols: tuple[tuple[float, float, float, float], ...],
    smooth: bool = True,
) -> bmesh.types.BMFace | None:
    vl, ul, cl = list(verts), list(uvs), list(cols)
    e1 = vl[1].co - vl[0].co
    e2 = vl[2].co - vl[0].co
    if expected_normal.length_squared > 1e-10 and e1.cross(e2).dot(expected_normal) < 0.0:
        vl.reverse()
        ul.reverse()
        cl.reverse()
    try:
        f = bm.faces.new(vl)
    except ValueError:
        return None
    f.material_index = mat_idx
    f.smooth = smooth
    for loop, uv, col in zip(f.loops, ul, cl):
        loop[uv_layer].uv = uv
        loop[col_layer] = col
    return f


def _bark_color(z: float, frac: float, mossy_bias: float = 0.0) -> tuple[float, float, float, float]:
    """Smooth continuous bark AO: deep damp riverbank root -> warm sunlit upper limbs."""
    if z < 0.0:
        t = clamp((z - ROOT_Z) / (-ROOT_Z), 0.0, 1.0)
        v = lerp(0.62, 0.75, t)
        return safe_srgb_col(v * 0.96, v * 1.00, v * 0.92)
    t = clamp(z / 7.2, 0.0, 1.0)
    v = lerp(0.75, 0.98, 0.65 * t + 0.35 * frac)
    # Subtle cool-moss tint near the water collar, warmer sun-bleached bark higher up
    moss = (1.0 - smoothstep(0.0, 2.8, z)) * (0.06 + mossy_bias)
    r = v * (1.01 - moss * 0.6)
    g = v * (0.99 + moss * 0.5)
    b = v * (0.93 - moss * 0.2)
    return safe_srgb_col(r, g, b)


def add_tube_chain(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    points: list[Vector],
    radii: list[float],
    sides: int,
    mat_idx: int,
    seed: float,
    flute_lobes: int = 0,
    flute_amp: float = 0.0,
    lobe_angles: list[float] | None = None,
    flatten_bottom_z: float | None = None,
    cap_bottom: bool = True,
    cap_top: bool = True,
    uv_v_scale: float = 0.38,
    uv_v_offset: float = 0.0,
    mossy_bias: float = 0.0,
) -> None:
    """Closed smooth-shaded tapered bark tube with parallel-transport frames."""
    n_pts = len(points)
    assert n_pts >= 2 and len(radii) == n_pts

    rings: list[list[bmesh.types.BMVert]] = []
    phase = hash1(seed, 1.7) * math.tau

    prev_u: Vector | None = None
    for i, (p, r) in enumerate(zip(points, radii)):
        if i == 0:
            t = (points[1] - points[0]).normalized()
        elif i == n_pts - 1:
            t = (points[-1] - points[-2]).normalized()
        else:
            t = (points[i + 1] - points[i - 1]).normalized()

        if prev_u is None:
            ref = Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.9 else Vector((1.0, 0.0, 0.0))
            u = t.cross(ref).normalized()
        else:
            u = prev_u - t * prev_u.dot(t)
            if u.length_squared < 1e-6:
                ref = Vector((1.0, 0.0, 0.0)) if abs(t.x) < 0.9 else Vector((0.0, 1.0, 0.0))
                u = t.cross(ref)
            u.normalize()
        v = t.cross(u).normalized()
        prev_u = u

        frac = i / max(1, n_pts - 1)
        ring: list[bmesh.types.BMVert] = []
        for s in range(sides):
            ang = (s / sides) * math.tau
            flute = 1.0
            if lobe_angles is not None and flute_amp > 0.0:
                fade = clamp(1.0 - frac * 0.95, 0.0, 1.0)
                world_dir = u * math.cos(ang) + v * math.sin(ang)
                w_ang = math.atan2(world_dir.y, world_dir.x)
                bump = 0.0
                for la in lobe_angles:
                    d = math.atan2(math.sin(w_ang - la), math.cos(w_ang - la))
                    bump = max(bump, math.exp(-(d * d) / 0.26))
                flute += flute_amp * fade * (bump - 0.22)
            elif flute_lobes > 0 and flute_amp > 0.0:
                fade = clamp(1.0 - frac * 1.1, 0.0, 1.0)
                flute += flute_amp * fade * math.cos(ang * flute_lobes + phase)
            wob = 1.0 + 0.025 * math.sin(ang * 2.0 + i * 1.05 + phase)
            rr = r * flute * wob
            co = p + (u * math.cos(ang) + v * math.sin(ang)) * rr
            if i == 0 and flatten_bottom_z is not None:
                co.z = flatten_bottom_z
            ring.append(bm.verts.new(co))
        rings.append(ring)

    dist_acc = 0.0
    for i in range(n_pts - 1):
        seg_len = (points[i + 1] - points[i]).length
        v0 = uv_v_offset + dist_acc * uv_v_scale
        dist_acc += seg_len
        v1 = uv_v_offset + dist_acc * uv_v_scale

        f0 = i / max(1, n_pts - 1)
        f1 = (i + 1) / max(1, n_pts - 1)
        c0 = _bark_color(points[i].z, f0, mossy_bias)
        c1 = _bark_color(points[i + 1].z, f1, mossy_bias)
        mid = (points[i] + points[i + 1]) * 0.5

        for s in range(sides):
            sn = (s + 1) % sides
            va, vb, vc, vd = rings[i][s], rings[i][sn], rings[i + 1][sn], rings[i + 1][s]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid,
                mat_idx,
                uv_layer,
                col_layer,
                ((s / sides, v0), ((s + 1) / sides, v0), ((s + 1) / sides, v1), (s / sides, v1)),
                (c0, c0, c1, c1),
                smooth=True,
            )

    if cap_bottom:
        start_dir = (points[1] - points[0]).normalized()
        bot_n = Vector((0.0, 0.0, -1.0)) if flatten_bottom_z is not None else -start_dir
        cz = flatten_bottom_z if flatten_bottom_z is not None else points[0].z
        bc = Vector((points[0].x, points[0].y, cz))
        if flatten_bottom_z is None:
            bc -= start_dir * (radii[0] * 0.22)
        cap_b = bm.verts.new(bc)
        c_bot = _bark_color(cz, 0.0, mossy_bias)
        for s in range(sides):
            sn = (s + 1) % sides
            _add_face_outward(
                bm,
                (rings[0][sn], rings[0][s], cap_b),
                bot_n,
                mat_idx,
                uv_layer,
                col_layer,
                ((s / sides, uv_v_offset), ((s + 1) / sides, uv_v_offset), (0.5, uv_v_offset)),
                (c_bot, c_bot, c_bot),
                smooth=False,
            )

    if cap_top:
        end_dir = (points[-1] - points[-2]).normalized()
        cap_t = bm.verts.new(points[-1] + end_dir * (radii[-1] * 0.35))
        c_top = _bark_color(points[-1].z, 1.0, mossy_bias)
        v_top = uv_v_offset + dist_acc * uv_v_scale
        for s in range(sides):
            sn = (s + 1) % sides
            _add_face_outward(
                bm,
                (rings[-1][s], rings[-1][sn], cap_t),
                end_dir,
                mat_idx,
                uv_layer,
                col_layer,
                ((s / sides, v_top), ((s + 1) / sides, v_top), (0.5, v_top + 0.1)),
                (c_top, c_top, c_top),
                smooth=True,
            )


def _foliage_color(
    pos: Vector,
    normal: Vector,
    dome_center: Vector,
    dome_radius: float,
    z_lo: float,
    z_hi: float,
    tone_bias: float = 0.0,
) -> tuple[float, float, float, float]:
    """Smooth continuous tropical mangrove foliage vertex colour field.

    Warm sunlit tropical lime-emerald crowns stepping cleanly down into cool
    shaded lagoon-jade undersides while keeping linear COLOR_0 >= 0.29.
    """
    nz = clamp(normal.z * 0.5 + 0.5, 0.0, 1.0)
    hz = clamp((pos.z - z_lo) / max(0.5, z_hi - z_lo), 0.0, 1.0)
    radial = Vector((pos.x - dome_center.x, pos.y - dome_center.y, 0.0)).length
    outward = clamp(radial / max(0.5, dome_radius), 0.0, 1.0)
    sun_dot = clamp(normal.dot(Vector((0.36, -0.34, 0.87)).normalized()) * 0.5 + 0.5, 0.0, 1.0)

    lit = clamp(0.30 * hz + 0.36 * sun_dot + 0.26 * nz + 0.08 * outward + tone_bias, 0.0, 1.0)
    lit = smoothstep(0.05, 0.94, lit)
    # Cool teal-jade shade -> vibrant warm tropical sunlit emerald-gold
    r = lerp(0.58, 1.00, lit)
    g = lerp(0.71, 1.00, lit)
    b = lerp(0.76, 0.78, lit)
    return safe_srgb_col(r, g, b)


def add_tropical_cushion(
    bm_out: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radii: tuple[float, float, float],
    dome_center: Vector,
    dome_radius: float,
    mat_idx: int,
    seed: float,
    tone_bias: float = 0.0,
    tilt_dir: Vector | None = None,
    tilt_rad: float = 0.0,
    umbrella_flat: float = 0.64,
) -> None:
    """Smooth-shaded terraced tropical umbrella leaf cushion (subdivisions=2, 80 tris).

    Broad windswept mangrove foliage shelf: gently arched sunlit crown, bold
    organic scalloped perimeter lobes, and a softly flattened cool-shaded
    underside (no generic round spheres and no weeping willow curtains).
    """
    rx, ry, rz = radii
    bm_tmp = bmesh.new()
    bmesh.ops.create_icosphere(bm_tmp, subdivisions=2, radius=1.0)

    p1 = hash1(seed, 1.1) * math.tau
    p2 = hash1(seed, 2.3) * math.tau
    p3 = hash1(seed, 3.7) * math.tau
    p4 = hash1(seed, 5.1) * math.tau

    rot_mat = Matrix.Identity(3)
    if tilt_dir is not None and abs(tilt_rad) > 1e-4:
        d_xy = Vector((tilt_dir.x, tilt_dir.y, 0.0))
        if d_xy.length_squared > 1e-6:
            d_xy.normalize()
            axis = Vector((-d_xy.y, d_xy.x, 0.0))
            rot_mat = Matrix.Rotation(tilt_rad, 3, axis)

    for v in bm_tmp.verts:
        x, y, z = v.co.x, v.co.y, v.co.z
        ang = math.atan2(y, x)
        # Sculptural multi-lobe tropical crown silhouette (smooth, never pinched)
        lobe = (
            1.0
            + 0.09 * math.sin(ang * 2.0 + p1)
            + 0.07 * math.cos(ang * 3.0 + p2)
            + 0.04 * math.sin(ang * 5.0 + p3)
        )
        # Broad cantilevered umbrella shoulder slightly below equator
        shoulder = 1.0 + 0.13 * math.exp(-((z + 0.20) / 0.46) ** 2)
        # Subtle layered wave across upper canopy planes
        ripple = 0.04 * math.sin(x * 2.2 + p4) * math.cos(y * 2.0 + p1)
        z_shaped = z * (umbrella_flat if z < 0.0 else 0.98) + ripple
        local = Vector((
            x * rx * lobe * shoulder,
            y * ry * lobe * shoulder,
            z_shaped * rz,
        ))
        v.co = center + (rot_mat @ local)

    bm_tmp.normal_update()
    v_map = {v: bm_out.verts.new(v.co) for v in bm_tmp.verts}

    for f in bm_tmp.faces:
        fverts = tuple(v_map[v] for v in f.verts)
        uvs = []
        cols = []
        for v in f.verts:
            rel = v.co - center
            u = 0.5 + (rel.x * 0.22 + rel.y * 0.12) / max(0.5, rx)
            vv = 0.5 + (rel.y * 0.18 + rel.z * 0.30) / max(0.5, rz)
            uvs.append((u, vv))
            cols.append(
                _foliage_color(
                    v.co,
                    v.normal,
                    dome_center,
                    dome_radius,
                    z_lo=5.0,
                    z_hi=10.8,
                    tone_bias=tone_bias,
                )
            )
        _add_face_outward(
            bm_out,
            fverts,
            f.normal,
            mat_idx,
            uv_layer,
            col_layer,
            tuple(uvs),
            tuple(cols),
            smooth=True,
        )

    bm_tmp.free()


def add_tropical_collar_frond(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    yaw: float,
    length: float,
    rise: float,
    droop: float,
    max_width: float,
    mat_idx: int,
    seed: float,
) -> None:
    """Smooth-shaded closed 3D tropical bank-fern / elephant-ear frond (~72 tris).

    Tucked into the mossy root collar so the base reads lushly tropical at
    cyclist eye level without ever clipping below Z = 0 on flat ground.
    """
    rad = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))

    n_st = 6
    centers: list[Vector] = []
    ts: list[float] = []
    sway_amp = (hash1(seed, 2.3) - 0.5) * 0.18

    for i in range(n_st):
        t = i / (n_st - 1)
        ts.append(t)
        s = length * lerp(0.06, 1.0, t)
        z = rise * math.sin(t * math.pi * 0.68) - droop * (t ** 2.15)
        sw = math.sin(t * math.pi) * sway_amp
        centers.append(origin + rad * s + side * sw + Vector((0.0, 0.0, z)))

    rings: list[list[bmesh.types.BMVert]] = []
    for i in range(n_st):
        t = ts[i]
        tang = (
            (centers[i + 1] - centers[i]).normalized()
            if i < n_st - 1
            else (centers[i] - centers[i - 1]).normalized()
        )
        s_vec = Vector((0.0, 0.0, 1.0)).cross(tang)
        s_vec = s_vec.normalized() if s_vec.length > 1e-4 else side
        up_vec = tang.cross(s_vec).normalized()

        env = math.sin(clamp(t * 0.90 + 0.08, 0.0, 1.0) * math.pi) ** 0.58
        # Gentle tropical wind-split indentation on one side
        hw = max(0.045, max_width * 0.5 * env)
        hw_l = hw * (0.72 if i == 3 else 1.0)
        hw_r = hw * (0.76 if i == 4 else 1.0)
        th = lerp(0.055, 0.028, t)
        curl = lerp(0.03, 0.11, env)

        c = centers[i]
        pts = [
            c + up_vec * (th * 0.95),                                       # 0: top midrib
            c + s_vec * (hw_l * 0.55) + up_vec * (th * 0.50 - curl * 0.25), # 1: L upper shoulder
            c + s_vec * hw_l - up_vec * curl,                               # 2: L edge
            c - up_vec * (th * 0.85),                                       # 3: bottom keel
            c - s_vec * hw_r - up_vec * curl,                               # 4: R edge
            c - s_vec * (hw_r * 0.55) + up_vec * (th * 0.50 - curl * 0.25), # 5: R upper shoulder
        ]
        rings.append([bm.verts.new(p) for p in pts])

    us = (0.50, 0.28, 0.08, 0.50, 0.92, 0.72)
    for i in range(n_st - 1):
        t0, t1 = ts[i], ts[i + 1]
        mid = (centers[i] + centers[i + 1]) * 0.5
        c_top0 = safe_srgb_col(lerp(0.78, 0.96, t0), lerp(0.88, 1.00, t0), lerp(0.62, 0.64, t0))
        c_top1 = safe_srgb_col(lerp(0.78, 0.96, t1), lerp(0.88, 1.00, t1), lerp(0.62, 0.64, t1))
        c_edg0 = safe_srgb_col(lerp(0.72, 0.88, t0), lerp(0.84, 0.94, t0), lerp(0.64, 0.64, t0))
        c_edg1 = safe_srgb_col(lerp(0.72, 0.88, t1), lerp(0.84, 0.94, t1), lerp(0.64, 0.64, t1))
        c_und0 = safe_srgb_col(0.58, 0.72, 0.72)
        c_und1 = safe_srgb_col(0.58, 0.72, 0.72)
        rc0 = (c_top0, c_top0, c_edg0, c_und0, c_edg0, c_top0)
        rc1 = (c_top1, c_top1, c_edg1, c_und1, c_edg1, c_top1)
        for k in range(6):
            kn = (k + 1) % 6
            va, vb, vc, vd = rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid,
                mat_idx,
                uv_layer,
                col_layer,
                ((us[k], 0.1 + 0.8 * t0), (us[kn], 0.1 + 0.8 * t0), (us[kn], 0.1 + 0.8 * t1), (us[k], 0.1 + 0.8 * t1)),
                (rc0[k], rc0[kn], rc1[kn], rc1[k]),
                smooth=True,
            )

    bdir = (centers[0] - centers[1]).normalized()
    bctr = bm.verts.new(centers[0] + bdir * 0.04)
    cb = safe_srgb_col(0.64, 0.78, 0.66)
    for k in range(6):
        kn = (k + 1) % 6
        _add_face_outward(
            bm, (rings[0][kn], rings[0][k], bctr), bdir, mat_idx, uv_layer, col_layer,
            ((0.5, 0.1), (0.3, 0.1), (0.5, 0.06)), (cb, cb, cb), smooth=True,
        )

    tdir = (centers[-1] - centers[-2]).normalized()
    tip = bm.verts.new(centers[-1] + tdir * 0.14 - Vector((0.0, 0.0, 0.04)))
    ct = safe_srgb_col(0.94, 1.00, 0.64)
    for k in range(6):
        kn = (k + 1) % 6
        _add_face_outward(
            bm, (rings[-1][k], rings[-1][kn], tip), tdir, mat_idx, uv_layer, col_layer,
            ((0.5, 0.9), (0.3, 0.9), (0.5, 0.97)), (ct, ct, ct), smooth=True,
        )


# ---------------------------------------------------------------------------
# Build pp_jungle_dock_1
# ---------------------------------------------------------------------------


def build_jungle_dock_1(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer, col_layer = _ensure_layers(bm)
    bark_mat = MAT_IDX["Bark_Jungle"]
    fol_sun = MAT_IDX["Foliage_Jungle"]
    fol_deep = MAT_IDX["Foliage_Jungle_Deep"]

    # ------------------------------------------------------------------
    # 1. Iconic Arching Mangrove Stilt-Root Cage + Central Taproot Core
    #    Every root plunges cleanly down to a closed flat cap at Z = -2.40 m
    # ------------------------------------------------------------------
    # (ang_deg, attach_z, knee_r, knee_z, ground_r, bot_r, rad_mid, curve_deg, has_fork)
    stilt_specs = [
        (  -8.0, 2.25, 1.62, 0.92, 2.02, 1.68, 0.19,   7.0, True),   # Hero waterward prop (+X)
        (  32.0, 1.85, 1.44, 0.78, 1.82, 1.50, 0.17,  -8.0, False),  # Front-waterward arch
        (  74.0, 1.58, 1.24, 0.68, 1.54, 1.28, 0.16,   6.0, False),  # Side bank brace (+Y)
        ( 122.0, 1.72, 1.38, 0.76, 1.72, 1.44, 0.17,  -7.0, True),   # Back-left counter-brace
        ( 166.0, 2.05, 1.56, 0.88, 1.94, 1.60, 0.18,   8.0, False),  # Strong counterweight (-X)
        (-146.0, 1.68, 1.36, 0.74, 1.68, 1.40, 0.16,  -6.0, False),  # Rear-left bank stilt
        (-102.0, 1.52, 1.22, 0.66, 1.52, 1.26, 0.15,   7.0, False),  # Front bank arch (-Y)
        ( -54.0, 1.92, 1.50, 0.84, 1.88, 1.56, 0.18,  -8.0, True),   # Hero front-waterward arch
    ]
    lobe_angles = [math.radians(a) for a, *_ in stilt_specs]

    # Central fluted mossy taproot core & gnarled collar (Z = -2.40 .. +1.68 m)
    core_pts = [
        Vector(( 0.00,  0.00, ROOT_Z)),
        Vector(( 0.01,  0.00, -1.50)),
        Vector(( 0.02,  0.00, -0.55)),
        Vector(( 0.02,  0.00,  0.12)),
        Vector(( 0.05, -0.02,  0.80)),
        Vector(( 0.08, -0.03,  COLLAR_Z)),
        Vector(( 0.10, -0.03,  COLLAR_Z + 0.24)),
    ]
    core_rads = [0.56, 0.62, 0.64, 0.56, 0.48, 0.46, 0.40]
    add_tube_chain(
        bm, uv_layer, col_layer,
        points=core_pts, radii=core_rads, sides=10, mat_idx=bark_mat, seed=11.0,
        flute_amp=0.16, lobe_angles=lobe_angles, flatten_bottom_z=ROOT_Z,
        cap_bottom=True, cap_top=True, mossy_bias=0.05,
    )

    for si, (ang_d, att_z, knee_r, knee_z, gr_r, bot_r, rm, curve_d, has_fork) in enumerate(stilt_specs):
        a0 = math.radians(ang_d)
        am = math.radians(ang_d + curve_d * 0.5)
        ab = math.radians(ang_d + curve_d)
        d0 = Vector((math.cos(a0), math.sin(a0), 0.0))
        dm = Vector((math.cos(am), math.sin(am), 0.0))
        db = Vector((math.cos(ab), math.sin(ab), 0.0))

        # Slight trunk offset at attachment height (trunk leans subtly toward +X)
        trunk_bias = Vector((clamp((att_z - 1.2) * 0.34, 0.0, 0.42), -clamp((att_z - 1.2) * 0.06, 0.0, 0.08), 0.0))
        p_att = trunk_bias + d0 * 0.18 + Vector((0.0, 0.0, att_z))
        p_shl = trunk_bias * 0.65 + d0 * (knee_r * 0.56) + Vector((0.0, 0.0, lerp(knee_z, att_z, 0.64)))
        p_knee = dm * knee_r + Vector((0.0, 0.0, knee_z))
        p_grd = db * gr_r + Vector((0.0, 0.0, 0.00))
        p_sub = db * lerp(gr_r, bot_r, 0.52) + Vector((0.0, 0.0, ROOT_Z * 0.48))
        p_bot = db * bot_r + Vector((0.0, 0.0, ROOT_Z))

        r_pts = [p_bot, p_sub, p_grd, p_knee, p_shl, p_att]
        r_rads = [rm * 0.86, rm * 1.00, rm * 1.06, rm * 0.96, rm * 0.84, rm * 0.72]
        add_tube_chain(
            bm, uv_layer, col_layer,
            points=r_pts, radii=r_rads, sides=6, mat_idx=bark_mat,
            seed=40.0 + si * 17.0, flatten_bottom_z=ROOT_Z,
            cap_bottom=True, cap_top=True, uv_v_offset=0.19 * si, mossy_bias=0.06,
        )

        # Secondary branching mangrove prop-root knee-brace
        if has_fork:
            fa = math.radians(ang_d + (24.0 if si % 2 == 0 else -24.0))
            fd = Vector((math.cos(fa), math.sin(fa), 0.0))
            fp_att = p_knee.lerp(p_shl, 0.25)
            fp_knee = fd * (knee_r * 1.18) + Vector((0.0, 0.0, knee_z * 0.58))
            fp_grd = fd * (gr_r * 1.16) + Vector((0.0, 0.0, 0.00))
            fp_sub = fd * (bot_r * 1.10) + Vector((0.0, 0.0, ROOT_Z * 0.48))
            fp_bot = fd * (bot_r * 1.02) + Vector((0.0, 0.0, ROOT_Z))
            add_tube_chain(
                bm, uv_layer, col_layer,
                points=[fp_bot, fp_sub, fp_grd, fp_knee, fp_att],
                radii=[rm * 0.64, rm * 0.74, rm * 0.78, rm * 0.70, rm * 0.58],
                sides=5, mat_idx=bark_mat, seed=90.0 + si * 23.0,
                flatten_bottom_z=ROOT_Z, cap_bottom=True, cap_top=True,
                uv_v_offset=0.31 * si, mossy_bias=0.07,
            )

    # ------------------------------------------------------------------
    # 2. Sweeping Water-Leaning Primary Trunk + Expressive Companion Stem
    #    Cohesive wind/riverward S-curve leaning boldly over the water (+X)
    # ------------------------------------------------------------------
    # Trunk A: Heroic sweeping mangrove trunk reaching boldly out toward +X (waterward)
    trunk_a_pts = [
        Vector(( 0.06, -0.02, COLLAR_Z - 0.34)),
        Vector(( 0.56, -0.10, 2.28)),
        Vector(( 1.24, -0.18, 3.35)),
        Vector(( 1.76, -0.22, 4.55)),
        Vector(( 2.04, -0.21, 5.82)),
        Vector(( 2.06, -0.18, 7.00)),
        Vector(( 1.88, -0.14, 7.95)),
    ]
    trunk_a_rads = [0.40, 0.35, 0.30, 0.25, 0.20, 0.15, 0.10]
    add_tube_chain(
        bm, uv_layer, col_layer,
        points=trunk_a_pts, radii=trunk_a_rads, sides=10, mat_idx=bark_mat,
        seed=101.0, flute_lobes=4, flute_amp=0.06,
        cap_bottom=True, cap_top=True, uv_v_offset=0.25,
    )

    # Trunk B: Organic curving counter-stem arching out then lifting softly skyward
    trunk_b_pts = [
        Vector((-0.02,  0.02, COLLAR_Z - 0.30)),
        Vector((-0.52,  0.14, 2.18)),
        Vector((-1.08,  0.26, 3.16)),
        Vector((-1.48,  0.34, 4.24)),
        Vector((-1.62,  0.35, 5.34)),
        Vector((-1.52,  0.32, 6.26)),
        Vector((-1.32,  0.28, 7.02)),
    ]
    trunk_b_rads = [0.33, 0.29, 0.24, 0.20, 0.16, 0.12, 0.08]
    add_tube_chain(
        bm, uv_layer, col_layer,
        points=trunk_b_pts, radii=trunk_b_rads, sides=10, mat_idx=bark_mat,
        seed=202.0, flute_lobes=4, flute_amp=0.05,
        cap_bottom=True, cap_top=True, uv_v_offset=0.55,
    )

    # ------------------------------------------------------------------
    # 3. Muscular Arching Primary Boughs
    # ------------------------------------------------------------------
    bough_specs = [
        # Trunk A (hero overhanging waterward canopy)
        ([Vector((1.70, -0.21, 4.62)), Vector((2.58, -0.44, 5.42)), Vector((3.36, -0.66, 6.32)), Vector((3.82, -0.76, 6.94))], [0.19, 0.15, 0.10, 0.06]),
        ([Vector((1.90, -0.21, 5.28)), Vector((2.56,  0.62, 6.26)), Vector((3.10,  1.42, 7.22)), Vector((3.38,  1.88, 7.66))], [0.17, 0.13, 0.09, 0.05]),
        ([Vector((1.98, -0.21, 5.65)), Vector((2.16, -1.20, 6.62)), Vector((2.22, -2.08, 7.46)), Vector((2.20, -2.52, 7.82))], [0.17, 0.13, 0.09, 0.05]),
        ([Vector((2.04, -0.19, 6.45)), Vector((1.22, -0.08, 7.36)), Vector((0.46,  0.04, 7.98)), Vector((-0.08, 0.10, 8.20))], [0.15, 0.12, 0.08, 0.05]),
        ([Vector((2.02, -0.17, 6.95)), Vector((2.76,  0.12, 7.82)), Vector((3.34,  0.34, 8.42)), Vector((3.64,  0.44, 8.68))], [0.14, 0.11, 0.07, 0.05]),
        # Trunk B (counter-leaning bank canopy)
        ([Vector((-1.42, 0.32, 4.22)), Vector((-2.28,  0.58, 4.96)), Vector((-2.98,  0.80, 5.76)), Vector((-3.34,  0.90, 6.18))], [0.17, 0.13, 0.09, 0.05]),
        ([Vector((-1.56, 0.35, 4.86)), Vector((-1.98, -0.52, 5.72)), Vector((-2.28, -1.32, 6.44)), Vector((-2.42, -1.72, 6.76))], [0.15, 0.11, 0.08, 0.05]),
        ([Vector((-1.60, 0.34, 5.36)), Vector((-1.36,  1.22, 6.26)), Vector((-1.08,  2.02, 6.96)), Vector((-0.88,  2.42, 7.24))], [0.15, 0.11, 0.08, 0.05]),
        ([Vector((-1.54, 0.32, 5.95)), Vector((-0.76,  0.22, 6.82)), Vector((-0.04,  0.12, 7.42)), Vector(( 0.44,  0.06, 7.62))], [0.14, 0.10, 0.07, 0.04]),
    ]
    for bi, (bpts, brads) in enumerate(bough_specs):
        add_tube_chain(
            bm, uv_layer, col_layer,
            points=bpts, radii=brads, sides=5, mat_idx=bark_mat,
            seed=300.0 + bi * 19.0, cap_bottom=True, cap_top=True, uv_v_offset=0.22 * bi,
        )

    # ------------------------------------------------------------------
    # 4. Sculptural Aerial Mangrove Drop-Roots & Silky Anchored Liana Loops
    #    - 2 sinuous outer aerial drop-roots plunging cleanly down to Z = -2.60 m
    #    - 2 smooth 9-station hanging jungle vine loops anchored at both ends
    # ------------------------------------------------------------------
    drop_specs = [
        # Descending from overhanging waterward bough into the bank/waterline
        (Vector((2.52, -0.44, 5.44)), Vector((2.58, -0.48, 0.00)), Vector((2.36, -0.44, ROOT_Z)), 0.105,  0.22),
        # Descending from front-side overhanging bough into the bank
        (Vector((2.12, -1.16, 6.56)), Vector((2.04, -1.32, 0.00)), Vector((1.88, -1.22, ROOT_Z)), 0.092, -0.18),
    ]
    for di, (pt_top, pt_grd, pt_bot, dr, sw) in enumerate(drop_specs):
        d_pts = [
            pt_bot,
            pt_bot.lerp(pt_grd, 0.50) + Vector((0.05, sw * 0.25, 0.0)),
            pt_grd,
            pt_grd.lerp(pt_top, 0.28) + Vector((sw * 0.85, sw * 0.55, 0.0)),
            pt_grd.lerp(pt_top, 0.56) + Vector((-sw * 0.45, sw * 0.65, 0.0)),
            pt_grd.lerp(pt_top, 0.82) + Vector((sw * 0.35, -sw * 0.25, 0.0)),
            pt_top + Vector((0.0, 0.0, 0.08)),
        ]
        d_rads = [dr * 0.88, dr * 1.04, dr * 1.18, dr * 0.92, dr * 0.82, dr * 0.78, dr * 0.76]
        add_tube_chain(
            bm, uv_layer, col_layer,
            points=d_pts, radii=d_rads, sides=5, mat_idx=bark_mat,
            seed=380.0 + di * 29.0, flatten_bottom_z=ROOT_Z,
            cap_bottom=True, cap_top=True, mossy_bias=0.08,
        )

    # 2 smooth 9-station hanging tropical liana loops anchored cleanly between boughs & trunks
    vine_pairs = [
        (Vector((2.46,  0.54, 6.18)), Vector((0.92, -0.14, 2.95)), 1.48,  0.24),
        (Vector((-2.02, 0.50, 4.78)), Vector((-0.66, 0.17, 2.48)), 1.25, -0.22),
    ]
    for vi, (va_top, va_tr, sag, sw) in enumerate(vine_pairs):
        v_pts: list[Vector] = []
        v_rads: list[float] = []
        sway_dir = (va_top - va_tr).cross(Vector((0.0, 0.0, 1.0))).normalized()
        for k in range(9):
            t = k / 8.0
            p = va_top.lerp(va_tr, t)
            p += Vector((0.0, 0.0, -math.sin(t * math.pi) * sag))
            p += sway_dir * (math.sin(t * math.pi) * sw)
            v_pts.append(p)
            v_rads.append(lerp(0.068, 0.056, abs(t - 0.5) * 2.0))
        add_tube_chain(
            bm, uv_layer, col_layer,
            points=v_pts, radii=v_rads, sides=4, mat_idx=bark_mat,
            seed=410.0 + vi * 31.0, cap_bottom=True, cap_top=True, mossy_bias=0.10,
        )

    # ------------------------------------------------------------------
    # 5. Asymmetric Epiphytic Tropical Fern Cluster nestled on the Mossy Collar
    #    Perched naturally at Z = 1.05..1.42 m in the crotch & lower trunk shoulder
    #    (stays well clear of 30-35° bank slopes and avoids radial-starburst symmetry)
    # ------------------------------------------------------------------
    collar_fronds = [
        # (origin_xyz, yaw_deg, length, rise, droop, max_w)
        (Vector(( 0.22, -0.24, 1.26)),  -34.0, 1.92, 1.18, 0.64, 0.66),  # Hero waterward frond
        (Vector(( 0.34,  0.14, 1.38)),   24.0, 1.64, 1.02, 0.52, 0.58),  # Upper sunlit companion
        (Vector((-0.02, -0.32, 1.16)),  -82.0, 1.56, 0.96, 0.52, 0.54),  # Front-facing accent
        (Vector((-0.26,  0.22, 1.22)),  136.0, 1.68, 1.04, 0.56, 0.58),  # Back-left lush frond
        (Vector(( 0.08,  0.28, 1.30)),   78.0, 1.48, 0.92, 0.48, 0.52),  # Rear mossy shoulder frond
    ]
    for fi, (orig, yd, flen, frise, fdroop, fw) in enumerate(collar_fronds):
        add_tropical_collar_frond(
            bm, uv_layer, col_layer,
            origin=orig, yaw=math.radians(yd), length=flen, rise=frise, droop=fdroop,
            max_width=fw, mat_idx=fol_sun, seed=460.0 + fi * 19.0,
        )

    # ------------------------------------------------------------------
    # 6. Broad Two-Tier Wind-Sculpted Tropical Mangrove Canopy (17 cushions)
    #    Heroic terraced umbrella silhouette (~10.7 m tall, ~10.1 m wide)
    # ------------------------------------------------------------------
    dome_a = Vector(( 1.95, -0.18, 8.45))
    dome_b = Vector((-1.48,  0.30, 7.35))

    # (center, radii, dome_ref, dome_rad, mat_idx, tone_bias, tilt_dir, tilt_deg)
    cushion_specs = [
        # Upper hero waterward umbrella crown (crests Z ~ 10.75 m)
        (Vector(( 1.92, -0.16, 9.62)), (2.34, 2.20, 1.16), dome_a, 3.1, fol_sun,  0.22, Vector(( 1.0, -0.1, 0.0)),  6.0),
        (Vector(( 3.38, -0.58, 8.58)), (1.84, 1.72, 0.92), dome_a, 3.1, fol_sun,  0.14, Vector(( 1.0, -0.2, 0.0)), 13.0),
        (Vector(( 3.12,  1.38, 8.70)), (1.76, 1.66, 0.90), dome_a, 3.1, fol_sun,  0.11, Vector(( 0.8,  0.6, 0.0)), 12.0),
        (Vector(( 2.18, -2.18, 8.60)), (1.74, 1.64, 0.90), dome_a, 3.1, fol_sun,  0.10, Vector(( 0.3, -1.0, 0.0)), 13.0),
        (Vector(( 3.96,  0.28, 7.78)), (1.48, 1.40, 0.78), dome_a, 3.1, fol_sun,  0.07, Vector(( 1.0,  0.1, 0.0)), 16.0),
        (Vector(( 1.32,  1.96, 8.42)), (1.62, 1.50, 0.86), dome_a, 3.1, fol_sun,  0.06, Vector(( 0.2,  1.0, 0.0)), 11.0),
        (Vector(( 3.48, -1.68, 7.66)), (1.46, 1.38, 0.76), dome_a, 3.1, fol_sun,  0.05, Vector(( 0.9, -0.5, 0.0)), 16.0),
        # Bridging saddle cushions linking the two stems with rich mid-layer depth
        (Vector(( 0.32,  0.08, 8.95)), (1.96, 1.86, 1.00), dome_a, 3.2, fol_sun,  0.15, None, 0.0),
        (Vector(( 0.42, -1.65, 8.00)), (1.46, 1.38, 0.78), dome_a, 3.1, fol_sun,  0.04, Vector(( 0.1, -1.0, 0.0)), 13.0),
        (Vector(( 0.15,  0.32, 7.55)), (1.42, 1.34, 0.70), dome_a, 3.1, fol_deep, -0.08, None, 0.0),
        # Lower counter-leaning bank umbrella crown (crests Z ~ 9.35 m)
        (Vector((-1.46,  0.30, 8.22)), (2.10, 1.98, 1.04), dome_b, 2.9, fol_sun,  0.15, Vector((-1.0,  0.2, 0.0)),  6.0),
        (Vector((-2.98,  0.80, 7.22)), (1.66, 1.56, 0.86), dome_b, 2.9, fol_sun,  0.07, Vector((-1.0,  0.3, 0.0)), 13.0),
        (Vector((-2.22, -1.48, 7.28)), (1.58, 1.50, 0.84), dome_b, 2.9, fol_sun,  0.06, Vector((-0.7, -0.7, 0.0)), 13.0),
        (Vector((-0.96,  2.18, 7.45)), (1.58, 1.50, 0.84), dome_b, 2.9, fol_sun,  0.07, Vector((-0.2,  1.0, 0.0)), 13.0),
        # Deep cool-jade inner/underside shelf cushions for strong travel-poster shadow depth
        (Vector(( 2.22, -0.28, 7.66)), (1.92, 1.80, 0.70), dome_a, 3.1, fol_deep, -0.10, Vector(( 1.0, -0.1, 0.0)),  9.0),
        (Vector(( 3.02, -0.52, 6.95)), (1.48, 1.40, 0.62), dome_a, 3.1, fol_deep, -0.12, Vector(( 1.0, -0.2, 0.0)), 13.0),
        (Vector((-1.62,  0.34, 6.62)), (1.76, 1.66, 0.66), dome_b, 2.9, fol_deep, -0.10, Vector((-1.0,  0.2, 0.0)),  9.0),
    ]
    for ci, (cen, rads, dref, drad, midx, tbias, tdir, tdeg) in enumerate(cushion_specs):
        add_tropical_cushion(
            bm, uv_layer, col_layer,
            center=cen, radii=rads, dome_center=dref, dome_radius=drad,
            mat_idx=midx, seed=520.0 + ci * 23.0, tone_bias=tbias,
            tilt_dir=tdir, tilt_rad=math.radians(tdeg),
        )

    # Note: Do NOT call global bmesh.ops.recalc_face_normals across overlapping shells!
    # Every face was wound outward directly via _add_face_outward.
    bm.normal_update()

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    for m in mats:
        mesh.materials.append(m)

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------------------
# glTF export + strict verification (including per-shell signed volume check)
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")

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
        raise RuntimeError(f"glTF export failed: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Rewrite external image URIs to ../textures/jungle_*.png & delete any stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        name_l = (img.get("name", "") + " " + old).lower()
        chosen = BARK_TEX_NAME if "bark" in name_l else FOLIAGE_TEX_NAME
        img["uri"] = f"../textures/{chosen}"
        img["name"] = chosen
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    tint_by_name = {name: tint for name, _, tint in MATERIAL_SPECS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        tr, tg, tb = tint_by_name.get(mat["name"], (1.0, 1.0, 1.0))
        pbr["baseColorFactor"] = [round(tr, 4), round(tg, 4), round(tb, 4), 1.0]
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


def _check_shell_winding(positions: list[tuple[float, float, float]], indices: list[int]) -> tuple[int, int]:
    """Check connected shells welded by quantized position for inverted winding."""
    def qkey(p):
        return (round(p[0], 4), round(p[1], 4), round(p[2], 4))

    q_id: dict[tuple[float, float, float], int] = {}
    v_to_q = []
    for p in positions:
        k = qkey(p)
        if k not in q_id:
            q_id[k] = len(q_id)
        v_to_q.append(q_id[k])

    adj: dict[int, set[int]] = defaultdict(set)
    tris = []
    for ti in range(0, len(indices), 3):
        a, b, c = indices[ti], indices[ti + 1], indices[ti + 2]
        qa, qb, qc = v_to_q[a], v_to_q[b], v_to_q[c]
        tris.append((a, b, c, qa, qb, qc))
        adj[qa].add(qb)
        adj[qb].add(qa)
        adj[qb].add(qc)
        adj[qc].add(qb)
        adj[qc].add(qa)
        adj[qa].add(qc)

    comp: dict[int, int] = {}
    cid = 0
    for q in adj:
        if q in comp:
            continue
        stack = [q]
        comp[q] = cid
        while stack:
            cur = stack.pop()
            for nb in adj[cur]:
                if nb not in comp:
                    comp[nb] = cid
                    stack.append(nb)
        cid += 1

    vols = [0.0] * cid
    for a, b, c, qa, _, _ in tris:
        pa, pb, pc = Vector(positions[a]), Vector(positions[b]), Vector(positions[c])
        vols[comp[qa]] += pa.dot(pb.cross(pc)) / 6.0

    inverted = sum(1 for v in vols if v < -1e-5)
    return cid, inverted


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"unexpected node transform '{k}'"

    img_uris = [img.get("uri", "") for img in doc.get("images", [])]
    assert len(img_uris) >= 2, f"expected >=2 external textures, got {img_uris}"
    for uri in img_uris:
        assert uri in ("../textures/jungle_bark.png", "../textures/jungle_foliage.png"), f"bad image uri '{uri}'"
        tex_abs = os.path.normpath(os.path.join(os.path.dirname(path), uri))
        assert os.path.isfile(tex_abs), f"missing external texture {tex_abs}"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] >= 0.96
        assert "baseColorTexture" in pbr, f"material {mat['name']} missing baseColorTexture"
        spec = mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor")
        assert spec == 0.0

    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    max_r = 0.0
    total_tris = 0
    total_shells = 0
    total_inverted = 0
    c0_min = 1.0
    c0_max = 0.0
    out_ok = 0
    out_tot = 0

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "COLOR_0" in attrs, "missing COLOR_0"
        assert "COLOR_1" not in attrs, "unexpected COLOR_1"
        assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"

        positions = _read_accessor(doc, blob, attrs["POSITION"])
        normals = _read_accessor(doc, blob, attrs["NORMAL"])
        indices = _read_accessor(doc, blob, prim["indices"])
        colors = _read_accessor(doc, blob, attrs["COLOR_0"])

        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))
        for c in colors:
            c0_min = min(c0_min, min(c[:3]))
            c0_max = max(c0_max, max(c[:3]))
        for ti in range(0, len(indices), 3):
            pa, pb, pc = Vector(positions[indices[ti]]), Vector(positions[indices[ti + 1]]), Vector(positions[indices[ti + 2]])
            gn = (pb - pa).cross(pc - pa)
            if gn.length < 1e-8:
                continue
            an = Vector(normals[indices[ti]]) + Vector(normals[indices[ti + 1]]) + Vector(normals[indices[ti + 2]])
            out_tot += 1
            if gn.dot(an) > 0.0:
                out_ok += 1

        shells, inv = _check_shell_winding(positions, indices)
        total_shells += shells
        total_inverted += inv
        total_tris += len(indices) // 3

    assert c0_min >= 0.27, f"COLOR_0 min {c0_min:.4f} < 0.27"
    assert abs(mins[1] - ROOT_Z) < 0.02, f"buried root min Y={mins[1]:.3f} != {ROOT_Z}"
    assert total_inverted == 0, f"found {total_inverted} inverted closed shells"
    assert out_ok == out_tot, f"outward normals mismatch {out_ok}/{out_tot}"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    return dict(
        triangles=total_tris,
        shells=total_shells,
        inverted_shells=total_inverted,
        normals_ok=f"{out_ok}/{out_tot}",
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_max_m=[round(v, 3) for v in maxs],
        aabb_size_m=size,
        height_above_ground_m=round(maxs[1], 3),
        buried_depth_m=round(mins[1], 3),
        footprint_radius_m=round(max_r, 3),
        c0_min=round(c0_min, 4),
        c0_max=round(c0_max, 4),
        material_count=len(doc["materials"]),
        textures=sorted(set(img_uris)),
    )


# ---------------------------------------------------------------------------
# 3-panel preview sheet (front 3/4 + side 3/4 + 30° riverbank slope test)
# ---------------------------------------------------------------------------


def _make_preview_mat(name: str, rgba_val: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba_val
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
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def render_final_preview(src: bpy.types.Object) -> str:
    """Render 3-panel preview sheet to tools/models/previews/pp_jungle_dock_1.png:
    - Left:   Front 3/4 view on flat jungle riverbank (Z = 0.0) with 1.8 m cyclist ref
    - Center: Side/opposite 3/4 view on flat jungle riverbank (Z = 0.0)
    - Right:  30-degree riverbank slope-grounding test (semi-translucent 30°
              bank wedge + Z = 0.0 datum bar showing zero hover & roots to -2.40 m)
    """
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    created = []
    bank_mat = _make_preview_mat("JungleBankPad", (0.38, 0.48, 0.34, 1.0), alpha=1.0)
    water_mat = _make_preview_mat("JungleWaterStrip", (0.20, 0.47, 0.54, 1.0), alpha=1.0)
    slope_mat = _make_preview_mat("RiverbankSlope30", (0.36, 0.46, 0.33, 1.0), alpha=0.52)
    datum_mat = _make_preview_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95)
    ref_mat = _make_preview_mat("ScaleRef180", (0.88, 0.42, 0.14, 1.0), alpha=1.0)

    # Panel 1 (left): Front 3/4 on flat ground Z = 0.0
    dup1 = src.copy()
    dup1.name = "panel1_front_34"
    dup1.location = (-11.2, 0.0, 0.0)
    dup1.rotation_euler = (0.0, 0.0, math.radians(-14.0))
    dup1.hide_render = False
    bpy.context.collection.objects.link(dup1)
    created.append(dup1)

    # Clean flat jungle riverbank turf slab under Panels 1 & 2
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-5.6, 0.0, -1.50))
    ground = bpy.context.active_object
    ground.scale = (23.0, 13.5, 3.00)
    ground.data.materials.append(bank_mat)
    created.append(ground)

    # Subtle lagoon water edge strip under the overhanging +X crown of Panel 1
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-7.4, 0.0, 0.01))
    water = bpy.context.active_object
    water.scale = (3.4, 12.6, 0.02)
    water.data.materials.append(water_mat)
    created.append(water)

    # 1.8 m cyclist height reference post beside Panel 1
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.14, depth=1.80, location=(-15.0, -1.2, 0.90))
    post = bpy.context.active_object
    post.data.materials.append(ref_mat)
    created.append(post)

    # Panel 2 (center): Side/opposite 3/4 on flat ground Z = 0.0
    dup2 = src.copy()
    dup2.name = "panel2_side_34"
    dup2.location = (0.0, 0.0, 0.0)
    dup2.rotation_euler = (0.0, 0.0, math.radians(112.0))
    dup2.hide_render = False
    bpy.context.collection.objects.link(dup2)
    created.append(dup2)

    # Panel 3 (right): 35° riverbank slope-grounding test (buried roots to Z = -2.60 m)
    dup3 = src.copy()
    dup3.name = "panel3_slope_35"
    dup3.location = (11.2, 0.0, 0.0)
    dup3.rotation_euler = (0.0, 0.0, math.radians(16.0))
    dup3.hide_render = False
    bpy.context.collection.objects.link(dup3)
    created.append(dup3)

    slope_deg = 35.0
    slope_rad = math.radians(slope_deg)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(11.2, 0.0, 0.0))
    slope = bpy.context.active_object
    slope.scale = (9.4, 6.8, 0.22)
    slope.rotation_euler = (0.0, slope_rad, 0.0)
    slope.location = (
        11.2 - 0.11 * math.sin(slope_rad),
        0.0,
        -0.11 * math.cos(slope_rad),
    )
    slope.data.materials.append(slope_mat)
    created.append(slope)

    # Crisp horizontal Z = 0.0 reference bar in front of Panel 3
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(11.2, -3.6, 0.0))
    dline = bpy.context.active_object
    dline.scale = (8.6, 0.05, 0.05)
    dline.data.materials.append(datum_mat)
    created.append(dline)

    bpy.context.view_layer.update()

    scene = bpy.context.scene
    scene.render.resolution_x = 1860
    scene.render.resolution_y = 780
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("JungleDockPreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.56, 0.74, 0.76, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.9
    sun.data.color = (1.0, 0.95, 0.84)
    sun.rotation_euler = (math.radians(42), 0.0, math.radians(-32))

    bpy.ops.object.light_add(type="AREA", location=(12.0, -26.0, 9.5))
    fill = bpy.context.active_object
    fill.data.energy = 950.0
    fill.data.size = 22.0
    fill.data.color = (0.84, 0.94, 0.96)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(22))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 34.5
    cam.data.clip_start = 0.1
    cam.data.clip_end = 220.0
    _aim_camera(cam, Vector((0.2, -38.0, 9.4)), Vector((0.2, 0.0, 4.2)))
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 32
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()

    tex_paths = {
        BARK_TEX_NAME: os.path.join(TEX_DIR, BARK_TEX_NAME),
        FOLIAGE_TEX_NAME: os.path.join(TEX_DIR, FOLIAGE_TEX_NAME),
    }
    mats = [
        make_textured_material(name, tex_paths[tname], tint)
        for name, tname, tint in MATERIAL_SPECS
    ]

    obj = build_jungle_dock_1(mats)
    gltf_path = export_gltf(obj)
    info = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    print(
        f"VERIFIED {ASSET_ID}: tris={info['triangles']} shells={info['shells']} "
        f"inverted={info['inverted_shells']} normals={info['normals_ok']} "
        f"mats={info['material_count']} textures={info['textures']} "
        f"aabb_min={info['aabb_min_m']} aabb_max={info['aabb_max_m']} "
        f"aabb_size={info['aabb_size_m']} height_above_ground={info['height_above_ground_m']} m "
        f"buried_depth={info['buried_depth_m']} m footprint_r={info['footprint_radius_m']} m "
        f"c0=[{info['c0_min']}, {info['c0_max']}]"
    )
    print(f"PREVIEW: {preview_path}")
    print("PP_JUNGLE_DOCK_1_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
