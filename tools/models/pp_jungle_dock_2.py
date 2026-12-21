# SPDX-License-Identifier: CC0-1.0
"""Author `pp_jungle_dock_2` — Companion Sweeping Riverbank Mangrove Tree.

Pair mate for accepted `pp_jungle_dock_1` (`Theme.water.dock_tree_pair_id`).
Intentionally contrasts with `dock_1`'s upright V-forked twin-stem double dome:
`dock_2` is a lower, broader, strongly asymmetrical "walking mangrove" with a
sweeping S-curved leaning primary trunk, a muscular cantilevered horizontal
river-skimming limb supported by a colonnade of 3 descending aerial prop-root
pillars, a swept-back bank counter-bough, and 3 clearly staggered terraced
umbrella foliage shelves (high windswept crown, mid bank shelf, low water-
skimming river shelf).

Outputs:
- godot/assets/penguin-pass/models/pp_jungle_dock_2.gltf (+ pp_jungle_dock_2.bin)
- tools/models/previews/pp_jungle_dock_2.png (3-panel preview: front 3/4,
  side/opposite 3/4, and 35-degree riverbank slope-grounding test)
- tools/models/previews/pp_jungle_dock_2_pair.png (side-by-side silhouette &
  harmony check alongside read-only `pp_jungle_dock_1.gltf`)

Reuses existing shared pack textures read-only (never overwrites them):
- ../textures/jungle_bark.png
- ../textures/jungle_foliage.png

Coordinate contract (Blender Z-up, 1 unit = 1 m):
- Above-ground height: ~9.4–9.6 m above Z = 0.0 (lower, wider companion to
  `dock_1`'s ~10.75 m upright V-crown)
- Broad asymmetric riverbank span: ~10.6–11.2 m across
- Buried roots: gnarled fluted rootstock core + 7 asymmetric stilt-root arches
  + 3 forked knee-braces + 3 descending aerial prop-root pillars beneath the
  cantilevered river limb, all extending cleanly to closed flat bottom caps at
  Z = -2.40 m (`origin_at_base: false`, `lift_m: 0.0`) and tucked within safe
  35-degree slope clearance radius (`r <= 3.05 m` at Z = 0, `r <= 2.65 m` at
  Z = -2.40 m).
- 100% solid opaque matte 3D geometry (2,300–3,600 tris, zero alpha cards),
  smooth shading by default, zero inverted closed shells, safe linear
  COLOR_0 >= 0.27, no COLOR_1.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_dock_2.py"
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

ASSET_ID = "pp_jungle_dock_2"
PAIR_MATE_ID = "pp_jungle_dock_1"
BARK_TEX_NAME = "jungle_bark.png"
FOLIAGE_TEX_NAME = "jungle_foliage.png"

# Key structural constants (Blender Z-up, metres)
ROOT_Z = -2.40  # Required buried prop-root depth (-2.4 m)

# (mat_name, tex_name, linear_tint_rgb)
MATERIAL_SPECS = [
    ("Bark_Jungle", BARK_TEX_NAME, (1.00, 1.00, 1.00)),
    ("Foliage_Jungle", FOLIAGE_TEX_NAME, (1.00, 1.00, 1.00)),
    ("Foliage_Jungle_Deep", FOLIAGE_TEX_NAME, (0.76, 0.89, 0.87)),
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
    """Smooth continuous bark AO: damp mossy riverbank roots -> warm sunlit boughs."""
    if z < 0.0:
        t = clamp((z - ROOT_Z) / (-ROOT_Z), 0.0, 1.0)
        v = lerp(0.62, 0.75, t)
        return safe_srgb_col(v * 0.96, v * 1.00, v * 0.92)
    t = clamp(z / 6.8, 0.0, 1.0)
    v = lerp(0.75, 0.98, 0.65 * t + 0.35 * frac)
    moss = (1.0 - smoothstep(0.0, 2.9, z)) * (0.07 + mossy_bias)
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
                    bump = max(bump, math.exp(-(d * d) / 0.28))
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

    Per-tier height normalization ensures each staggered canopy shelf carries a
    sunlit tropical lime-emerald cap and a cool shaded jade-teal underside while
    keeping linear COLOR_0 >= 0.29.
    """
    nz = clamp(normal.z * 0.5 + 0.5, 0.0, 1.0)
    hz = clamp((pos.z - z_lo) / max(0.5, z_hi - z_lo), 0.0, 1.0)
    radial = Vector((pos.x - dome_center.x, pos.y - dome_center.y, 0.0)).length
    outward = clamp(radial / max(0.5, dome_radius), 0.0, 1.0)
    sun_dot = clamp(normal.dot(Vector((0.36, -0.34, 0.87)).normalized()) * 0.5 + 0.5, 0.0, 1.0)

    lit = clamp(0.28 * hz + 0.36 * sun_dot + 0.28 * nz + 0.08 * outward + tone_bias, 0.0, 1.0)
    lit = smoothstep(0.05, 0.94, lit)
    # Cool lagoon teal-jade underside -> sunlit warm tropical emerald crown
    r = lerp(0.58, 1.00, lit)
    g = lerp(0.71, 1.00, lit)
    b = lerp(0.77, 0.77, lit)
    return safe_srgb_col(r, g, b)


def add_tropical_cushion(
    bm_out: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radii: tuple[float, float, float],
    dome_center: Vector,
    dome_radius: float,
    z_lo: float,
    z_hi: float,
    mat_idx: int,
    seed: float,
    tone_bias: float = 0.0,
    tilt_dir: Vector | None = None,
    tilt_rad: float = 0.0,
    umbrella_flat: float = 0.58,
) -> None:
    """Smooth-shaded terraced tropical umbrella leaf shelf (subdivisions=2, 80 tris).

    Slightly flatter, more windswept pagoda-like shelf than `dock_1` so the
    three staggered tiers read with crisp architectural horizontal layering.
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
        lobe = (
            1.0
            + 0.10 * math.sin(ang * 2.0 + p1)
            + 0.07 * math.cos(ang * 3.0 + p2)
            + 0.04 * math.sin(ang * 5.0 + p3)
        )
        # Pronounced windswept cantilevered umbrella shoulder
        shoulder = 1.0 + 0.15 * math.exp(-((z + 0.22) / 0.44) ** 2)
        ripple = 0.038 * math.sin(x * 2.1 + p4) * math.cos(y * 2.0 + p1)
        z_shaped = z * (umbrella_flat if z < 0.0 else 0.96) + ripple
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
                    z_lo=z_lo,
                    z_hi=z_hi,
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


def add_epiphyte_frond(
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
    """Smooth-shaded closed 3D epiphytic tropical fern frond (~72 tris)."""
    rad = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))

    n_st = 6
    centers: list[Vector] = []
    ts: list[float] = []
    sway_amp = (hash1(seed, 2.3) - 0.5) * 0.16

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
        hw = max(0.042, max_width * 0.5 * env)
        hw_l = hw * (0.74 if i == 3 else 1.0)
        hw_r = hw * (0.78 if i == 4 else 1.0)
        th = lerp(0.052, 0.026, t)
        curl = lerp(0.025, 0.095, env)

        c = centers[i]
        pts = [
            c + up_vec * (th * 0.95),
            c + s_vec * (hw_l * 0.55) + up_vec * (th * 0.50 - curl * 0.25),
            c + s_vec * hw_l - up_vec * curl,
            c - up_vec * (th * 0.85),
            c - s_vec * hw_r - up_vec * curl,
            c - s_vec * (hw_r * 0.55) + up_vec * (th * 0.50 - curl * 0.25),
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
    tip = bm.verts.new(centers[-1] + tdir * 0.12 - Vector((0.0, 0.0, 0.03)))
    ct = safe_srgb_col(0.94, 1.00, 0.64)
    for k in range(6):
        kn = (k + 1) % 6
        _add_face_outward(
            bm, (rings[-1][k], rings[-1][kn], tip), tdir, mat_idx, uv_layer, col_layer,
            ((0.5, 0.9), (0.3, 0.9), (0.5, 0.97)), (ct, ct, ct), smooth=True,
        )


# ---------------------------------------------------------------------------
# Build pp_jungle_dock_2
# ---------------------------------------------------------------------------


def build_jungle_dock_2(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer, col_layer = _ensure_layers(bm)
    bark_mat = MAT_IDX["Bark_Jungle"]
    fol_sun = MAT_IDX["Foliage_Jungle"]
    fol_deep = MAT_IDX["Foliage_Jungle_Deep"]

    # ------------------------------------------------------------------
    # 1. Gnarled Leaning Rootstock Core + Asymmetric Striding Prop-Root Cage
    #    Every root plunges cleanly to a closed flat cap at Z = -2.40 m
    #    and stays inside r <= 3.05 m (Z=0) / r <= 2.65 m (Z=-2.40) so
    #    even 35-degree riverbanks bury 100% of the roots with zero hover.
    # ------------------------------------------------------------------
    # (ang_deg, attach_xyz, knee_r, knee_z, ground_r, bot_r, rad_mid, curve_deg, has_fork)
    stilt_specs = [
        # Bank-side tension counter-anchors (-X) gripping high onto the leaning trunk back
        (174.0, Vector((0.46, 0.06, 2.08)), 1.78, 1.05, 2.32, 1.92, 0.19,   7.0, True),
        (134.0, Vector((0.28, 0.18, 1.74)), 1.56, 0.88, 2.02, 1.66, 0.17,  -8.0, False),
        (-142.0, Vector((0.30, -0.14, 1.82)), 1.62, 0.92, 2.12, 1.74, 0.18,  8.0, True),
        # Side bank stabilizers (+Y / -Y)
        ( 72.0, Vector((0.36, 0.22, 1.58)), 1.38, 0.78, 1.74, 1.44, 0.16,   6.0, False),
        (-86.0, Vector((0.42, -0.18, 1.62)), 1.42, 0.80, 1.80, 1.48, 0.16,  -7.0, False),
        # Waterward forward-striding prop arches (+X) supporting the leaning main stem
        ( 22.0, Vector((0.76, 0.16, 2.12)), 1.86, 1.12, 2.26, 1.88, 0.18,  -8.0, False),
        (-28.0, Vector((0.88, -0.06, 2.28)), 1.96, 1.18, 2.38, 1.98, 0.19,   9.0, True),
    ]
    lobe_angles = [math.radians(a) for a, *_ in stilt_specs]

    # Leaning fluted mossy rootstock core (Z = -2.40 .. +2.08 m)
    # Slimmer tapered central taproot lets the arching mangrove stilt-cage breathe
    core_pts = [
        Vector((0.00,  0.00, ROOT_Z)),
        Vector((0.03,  0.01, -1.40)),
        Vector((0.08,  0.02, -0.45)),
        Vector((0.18,  0.03,  0.26)),
        Vector((0.38,  0.06,  0.98)),
        Vector((0.64,  0.08,  1.66)),
        Vector((0.84,  0.09,  2.08)),
    ]
    core_rads = [0.46, 0.50, 0.49, 0.44, 0.40, 0.38, 0.35]
    add_tube_chain(
        bm, uv_layer, col_layer,
        points=core_pts, radii=core_rads, sides=10, mat_idx=bark_mat, seed=17.0,
        flute_amp=0.16, lobe_angles=lobe_angles, flatten_bottom_z=ROOT_Z,
        cap_bottom=True, cap_top=True, mossy_bias=0.06,
    )

    for si, (ang_d, p_att, knee_r, knee_z, gr_r, bot_r, rm, curve_d, has_fork) in enumerate(stilt_specs):
        a0 = math.radians(ang_d)
        am = math.radians(ang_d + curve_d * 0.5)
        ab = math.radians(ang_d + curve_d)
        d0 = Vector((math.cos(a0), math.sin(a0), 0.0))
        dm = Vector((math.cos(am), math.sin(am), 0.0))
        db = Vector((math.cos(ab), math.sin(ab), 0.0))

        p_shl = Vector((
            lerp(p_att.x, dm.x * knee_r, 0.48),
            lerp(p_att.y, dm.y * knee_r, 0.48),
            lerp(knee_z, p_att.z, 0.68),
        )) + d0 * 0.10
        p_knee = dm * knee_r + Vector((0.0, 0.0, knee_z))
        p_grd = db * gr_r + Vector((0.0, 0.0, 0.00))
        p_sub = db * lerp(gr_r, bot_r, 0.50) + Vector((0.0, 0.0, ROOT_Z * 0.48))
        p_bot = db * bot_r + Vector((0.0, 0.0, ROOT_Z))

        r_pts = [p_bot, p_sub, p_grd, p_knee, p_shl, p_att]
        r_rads = [rm * 0.86, rm * 1.00, rm * 1.08, rm * 0.96, rm * 0.84, rm * 0.72]
        add_tube_chain(
            bm, uv_layer, col_layer,
            points=r_pts, radii=r_rads, sides=6, mat_idx=bark_mat,
            seed=55.0 + si * 19.0, flatten_bottom_z=ROOT_Z,
            cap_bottom=True, cap_top=True, uv_v_offset=0.21 * si, mossy_bias=0.07,
        )

        if has_fork:
            fa = math.radians(ang_d + (24.0 if si % 2 == 0 else -24.0))
            fd = Vector((math.cos(fa), math.sin(fa), 0.0))
            fp_att = p_knee.lerp(p_shl, 0.30)
            fp_knee = fd * min(2.45, knee_r * 1.20) + Vector((0.0, 0.0, knee_z * 0.56))
            fp_grd = fd * min(2.82, gr_r * 1.18) + Vector((0.0, 0.0, 0.00))
            fp_sub = fd * min(2.58, lerp(gr_r, bot_r, 0.45) * 1.15) + Vector((0.0, 0.0, ROOT_Z * 0.48))
            fp_bot = fd * min(2.35, bot_r * 1.12) + Vector((0.0, 0.0, ROOT_Z))
            add_tube_chain(
                bm, uv_layer, col_layer,
                points=[fp_bot, fp_sub, fp_grd, fp_knee, fp_att],
                radii=[rm * 0.64, rm * 0.74, rm * 0.80, rm * 0.70, rm * 0.58],
                sides=5, mat_idx=bark_mat, seed=115.0 + si * 23.0,
                flatten_bottom_z=ROOT_Z, cap_bottom=True, cap_top=True,
                uv_v_offset=0.33 * si, mossy_bias=0.08,
            )

    # ------------------------------------------------------------------
    # 2. Dramatic Sweeping S-Curved Single Dominant Trunk
    #    Leans boldly over the river (+X), bends at a muscular elbow at
    #    Z = 3.4 m, then arcs gracefully upward into the high crown.
    # ------------------------------------------------------------------
    main_trunk_pts = [
        Vector((0.64,  0.08, 1.66)),
        Vector((1.10,  0.10, 2.46)),
        Vector((1.56,  0.06, 3.38)),
        Vector((1.84, -0.04, 4.44)),
        Vector((1.78, -0.15, 5.52)),
        Vector((1.48, -0.22, 6.48)),
        Vector((1.12, -0.24, 7.26)),
    ]
    main_trunk_rads = [0.39, 0.35, 0.31, 0.26, 0.21, 0.16, 0.11]
    add_tube_chain(
        bm, uv_layer, col_layer,
        points=main_trunk_pts, radii=main_trunk_rads, sides=10, mat_idx=bark_mat,
        seed=141.0, flute_lobes=4, flute_amp=0.06,
        cap_bottom=True, cap_top=True, uv_v_offset=0.28,
    )

    # ------------------------------------------------------------------
    # 3. Muscular Cantilevered Low River-Skimming Limb (+X)
    #    Launches horizontally out over the water from the trunk elbow,
    #    held aloft by the walking aerial prop-root colonnade below.
    # ------------------------------------------------------------------
    river_limb_pts = [
        Vector((1.44,  0.06, 3.36)),
        Vector((2.14, -0.10, 3.64)),
        Vector((2.90, -0.28, 3.86)),
        Vector((3.56, -0.40, 4.18)),
        Vector((4.06, -0.44, 4.66)),
        Vector((4.34, -0.42, 5.14)),
    ]
    river_limb_rads = [0.25, 0.21, 0.18, 0.14, 0.10, 0.065]
    add_tube_chain(
        bm, uv_layer, col_layer,
        points=river_limb_pts, radii=river_limb_rads, sides=8, mat_idx=bark_mat,
        seed=183.0, flute_lobes=3, flute_amp=0.04,
        cap_bottom=True, cap_top=True, uv_v_offset=0.45,
    )

    # ------------------------------------------------------------------
    # 4. Swept-Back Bank Counter-Bough (-X Mid Tier)
    #    Graceful organic S-arch flowing off the leaning trunk's back
    #    shoulder to carry the staggered mid-height bank umbrella shelf.
    # ------------------------------------------------------------------
    bank_bough_pts = [
        Vector((1.12,  0.10, 2.66)),
        Vector((0.28,  0.22, 3.22)),
        Vector((-0.68, 0.34, 3.74)),
        Vector((-1.56, 0.42, 4.46)),
        Vector((-2.24, 0.46, 5.26)),
        Vector((-2.66, 0.44, 5.88)),
    ]
    bank_bough_rads = [0.24, 0.20, 0.165, 0.135, 0.098, 0.06]
    add_tube_chain(
        bm, uv_layer, col_layer,
        points=bank_bough_pts, radii=bank_bough_rads, sides=8, mat_idx=bark_mat,
        seed=227.0, flute_lobes=3, flute_amp=0.04,
        cap_bottom=True, cap_top=True, uv_v_offset=0.62,
    )

    # ------------------------------------------------------------------
    # 5. Primary & Secondary Crown Fanning Boughs (8 sculpted boughs)
    # ------------------------------------------------------------------
    bough_specs = [
        # High windswept crown boughs (off upper main trunk)
        ([Vector((1.78, -0.06, 4.72)), Vector((2.34,  0.68, 5.62)), Vector((2.76,  1.42, 6.52)), Vector((2.96,  1.86, 6.96))], [0.16, 0.12, 0.085, 0.05]),
        ([Vector((1.74, -0.14, 5.36)), Vector((2.08, -1.04, 6.24)), Vector((2.26, -1.86, 7.02)), Vector((2.28, -2.28, 7.36))], [0.15, 0.115, 0.08, 0.05]),
        ([Vector((1.58, -0.20, 6.12)), Vector((0.80, -0.58, 6.92)), Vector((0.06, -0.84, 7.46)), Vector((-0.44, -0.92, 7.72))], [0.14, 0.105, 0.075, 0.045]),
        ([Vector((1.44, -0.22, 6.54)), Vector((2.20,  0.04, 7.32)), Vector((2.78,  0.22, 7.82)), Vector((3.08,  0.30, 8.06))], [0.13, 0.10, 0.07, 0.045]),
        # Low cantilevered river-shelf sub-branches (off river limb)
        ([Vector((2.64, -0.22, 3.80)), Vector((3.12, -1.10, 4.42)), Vector((3.48, -1.82, 4.98)), Vector((3.64, -2.18, 5.26))], [0.14, 0.105, 0.075, 0.045]),
        ([Vector((3.16, -0.34, 4.00)), Vector((3.68,  0.48, 4.62)), Vector((4.06,  1.20, 5.18)), Vector((4.22,  1.52, 5.42))], [0.13, 0.095, 0.07, 0.045]),
        # Mid bank-shelf sub-branches (off bank counter-bough)
        ([Vector((-0.96, 0.37, 3.96)), Vector((-1.46, -0.44, 4.86)), Vector((-1.80, -1.16, 5.62)), Vector((-1.94, -1.52, 5.96))], [0.13, 0.095, 0.07, 0.045]),
        ([Vector((-1.52, 0.42, 4.46)), Vector((-1.74,  1.24, 5.36)), Vector((-1.84,  1.92, 6.04)), Vector((-1.86,  2.26, 6.32))], [0.125, 0.095, 0.068, 0.045]),
    ]
    for bi, (bpts, brads) in enumerate(bough_specs):
        add_tube_chain(
            bm, uv_layer, col_layer,
            points=bpts, radii=brads, sides=5, mat_idx=bark_mat,
            seed=310.0 + bi * 17.0, cap_bottom=True, cap_top=True, uv_v_offset=0.23 * bi,
        )

    # ------------------------------------------------------------------
    # 6. Signature Walking Aerial Prop-Root Colonnade (3 bowed pillars)
    #    Descending organically from the cantilevered river limb into the
    #    bank/shallows to Z = -2.40 m with varied botanical bow & splay,
    #    framing open mangrove archways beneath the overhanging limb.
    # ------------------------------------------------------------------
    pillar_specs = [
        # (pt_top, pt_mid_hi, pt_mid_lo, pt_grd, pt_bot, rad_base)
        # Inner colonnade arch — bows gently bankward then plunges down
        (
            Vector((2.08, -0.08, 3.64)),
            Vector((2.04,  0.04, 2.38)),
            Vector((2.20, -0.02, 1.12)),
            Vector((2.26, -0.06, 0.00)),
            Vector((1.96, -0.04, ROOT_Z)),
            0.136,
        ),
        # Hero outer walking prop-root pillar — graceful outward mangrove bow
        # (r=2.99 at Z=0, r=2.61 at Z=-2.40 -> 35° slope safe!)
        (
            Vector((2.92, -0.28, 3.88)),
            Vector((3.22, -0.34, 2.45)),
            Vector((3.26, -0.38, 1.16)),
            Vector((2.96, -0.40, 0.00)),
            Vector((2.58, -0.34, ROOT_Z)),
            0.132,
        ),
        # Front-side splaying companion prop stilt dropping from forward river branch
        (
            Vector((2.82, -0.66, 4.08)),
            Vector((2.76, -1.04, 2.58)),
            Vector((2.64, -1.24, 1.18)),
            Vector((2.46, -1.28, 0.00)),
            Vector((2.14, -1.10, ROOT_Z)),
            0.112,
        ),
    ]
    for pi, (pt_top, pt_mhi, pt_mlo, pt_grd, pt_bot, pr) in enumerate(pillar_specs):
        p_pts = [
            pt_bot,
            pt_bot.lerp(pt_grd, 0.50),
            pt_grd,
            pt_mlo,
            pt_mhi,
            pt_top + Vector((0.0, 0.0, 0.06)),
        ]
        p_rads = [pr * 0.88, pr * 1.04, pr * 1.16, pr * 0.98, pr * 0.88, pr * 0.82]
        add_tube_chain(
            bm, uv_layer, col_layer,
            points=p_pts, radii=p_rads, sides=6, mat_idx=bark_mat,
            seed=390.0 + pi * 29.0, flatten_bottom_z=ROOT_Z,
            cap_bottom=True, cap_top=True, mossy_bias=0.09,
        )

    # 2 smooth 9-station hanging liana festoons bridging the tiered boughs
    vine_pairs = [
        (Vector((2.28,  0.56, 5.56)), Vector((3.30, -0.34, 4.06)), 0.95,  0.22),
        (Vector((1.58, -0.02, 5.10)), Vector((-0.72, 0.34, 3.80)), 1.08, -0.20),
    ]
    for vi, (va_top, va_end, sag, sw) in enumerate(vine_pairs):
        v_pts: list[Vector] = []
        v_rads: list[float] = []
        sway_dir = (va_top - va_end).cross(Vector((0.0, 0.0, 1.0))).normalized()
        for k in range(9):
            t = k / 8.0
            p = va_top.lerp(va_end, t)
            p += Vector((0.0, 0.0, -math.sin(t * math.pi) * sag))
            p += sway_dir * (math.sin(t * math.pi) * sw)
            v_pts.append(p)
            v_rads.append(lerp(0.064, 0.052, abs(t - 0.5) * 2.0))
        add_tube_chain(
            bm, uv_layer, col_layer,
            points=v_pts, radii=v_rads, sides=4, mat_idx=bark_mat,
            seed=435.0 + vi * 31.0, cap_bottom=True, cap_top=True, mossy_bias=0.10,
        )

    # ------------------------------------------------------------------
    # 7. Cohesive Asymmetric Epiphytic Mangrove Fern Nest perched in the
    #    Mossy Bough Fork (Z = 2.68..3.15 m) — reads cleanly from all 360°
    #    with zero stray detached fronds on lower root knees.
    # ------------------------------------------------------------------
    epiphyte_fronds = [
        # (origin_xyz, yaw_deg, length, rise, droop, max_w)
        (Vector((1.10,  0.00, 2.74)),  -58.0, 1.66, 1.06, 0.52, 0.58),  # Front-waterward hero frond
        (Vector((1.32,  0.14, 3.06)),   28.0, 1.54, 0.98, 0.48, 0.54),  # Upper sunlit frond
        (Vector((0.96,  0.22, 2.78)),  118.0, 1.58, 1.00, 0.48, 0.54),  # Rear-bankward lush frond
        (Vector((0.92, -0.04, 2.72)), -138.0, 1.48, 0.94, 0.46, 0.52),  # Front-bankward balancing frond
    ]
    for fi, (orig, yd, flen, frise, fdroop, fw) in enumerate(epiphyte_fronds):
        add_epiphyte_frond(
            bm, uv_layer, col_layer,
            origin=orig, yaw=math.radians(yd), length=flen, rise=frise, droop=fdroop,
            max_width=fw, mat_idx=fol_sun, seed=480.0 + fi * 19.0,
        )

    # ------------------------------------------------------------------
    # 8. Three Staggered Terraced Umbrella Canopy Tiers (17 cushions)
    #    Unmistakable stair-stepped silhouette:
    #      - Tier 1 (High windswept crown):       crests Z ~ 9.40 m (center X ~ +1.3 m)
    #      - Tier 2 (Mid bank counter-shelf):     crests Z ~ 7.35 m (center X ~ -2.2 m)
    #      - Tier 3 (Low water-skimming shelf):   crests Z ~ 6.32 m (center X ~ +4.0 m)
    #    Clean negative-space sky notches separate the 3 shelves!
    # ------------------------------------------------------------------
    dome_hi = Vector(( 1.38, -0.12, 7.60))
    dome_mid = Vector((-2.05,  0.42, 6.15))
    dome_low = Vector(( 3.85, -0.42, 5.28))

    # (center, radii, dome_ref, dome_rad, z_lo, z_hi, mat_idx, tone_bias, tilt_dir, tilt_deg)
    cushion_specs = [
        # --- TIER 1: High Windswept Crown (7 cushions, Z ~ 6.4 .. 9.40 m) ---
        (Vector(( 1.32, -0.18, 8.38)), (2.20, 2.02, 1.02), dome_hi, 3.0, 6.4, 9.4, fol_sun,  0.22, Vector(( 1.0, -0.1, 0.0)),  6.0),
        (Vector(( 2.68,  0.28, 7.72)), (1.66, 1.54, 0.82), dome_hi, 3.0, 6.4, 9.4, fol_sun,  0.14, Vector(( 1.0,  0.2, 0.0)), 11.0),
        (Vector(( 2.46,  1.64, 7.56)), (1.62, 1.52, 0.82), dome_hi, 3.0, 6.4, 9.4, fol_sun,  0.11, Vector(( 0.7,  0.7, 0.0)), 11.0),
        (Vector(( 2.04, -1.92, 7.68)), (1.62, 1.50, 0.82), dome_hi, 3.0, 6.4, 9.4, fol_sun,  0.10, Vector(( 0.4, -0.9, 0.0)), 11.0),
        (Vector((-0.14, -0.78, 7.78)), (1.60, 1.50, 0.82), dome_hi, 3.0, 6.4, 9.4, fol_sun,  0.11, Vector((-0.8, -0.5, 0.0)),  9.0),
        (Vector(( 0.56,  1.40, 7.66)), (1.50, 1.42, 0.78), dome_hi, 3.0, 6.4, 9.4, fol_sun,  0.08, Vector((-0.2,  1.0, 0.0)), 10.0),
        (Vector(( 1.60, -0.18, 6.90)), (1.94, 1.80, 0.64), dome_hi, 3.0, 6.4, 9.4, fol_deep, -0.10, Vector(( 1.0, -0.1, 0.0)),  8.0),

        # --- TIER 2: Mid Bank-Side Counter-Shelf (5 cushions, Z ~ 5.0 .. 7.35 m) ---
        (Vector((-2.24,  0.42, 6.42)), (1.92, 1.80, 0.88), dome_mid, 2.7, 5.0, 7.4, fol_sun,  0.14, Vector((-1.0,  0.2, 0.0)),  7.0),
        (Vector((-3.24,  0.52, 5.86)), (1.44, 1.36, 0.74), dome_mid, 2.7, 5.0, 7.4, fol_sun,  0.07, Vector((-1.0,  0.2, 0.0)), 11.0),
        (Vector((-1.86, -1.24, 6.14)), (1.46, 1.36, 0.74), dome_mid, 2.7, 5.0, 7.4, fol_sun,  0.06, Vector((-0.6, -0.8, 0.0)), 11.0),
        (Vector((-1.78,  1.90, 6.28)), (1.44, 1.36, 0.74), dome_mid, 2.7, 5.0, 7.4, fol_sun,  0.07, Vector((-0.4,  0.9, 0.0)), 11.0),
        (Vector((-2.16,  0.38, 5.54)), (1.64, 1.54, 0.58), dome_mid, 2.7, 5.0, 7.4, fol_deep, -0.10, Vector((-1.0,  0.2, 0.0)),  8.0),

        # --- TIER 3: Low Water-Skimming River Shelf (5 cushions, Z ~ 4.2 .. 6.35 m) ---
        (Vector(( 4.02, -0.42, 5.52)), (1.88, 1.78, 0.84), dome_low, 2.7, 4.2, 6.4, fol_sun,  0.16, Vector(( 1.0, -0.1, 0.0)),  8.0),
        (Vector(( 4.92, -0.46, 5.00)), (1.38, 1.30, 0.72), dome_low, 2.7, 4.2, 6.4, fol_sun,  0.09, Vector(( 1.0, -0.1, 0.0)), 12.0),
        (Vector(( 3.52, -1.88, 5.30)), (1.44, 1.36, 0.72), dome_low, 2.7, 4.2, 6.4, fol_sun,  0.07, Vector(( 0.6, -0.8, 0.0)), 11.0),
        (Vector(( 3.96,  1.20, 5.40)), (1.42, 1.34, 0.72), dome_low, 2.7, 4.2, 6.4, fol_sun,  0.08, Vector(( 0.6,  0.8, 0.0)), 11.0),
        (Vector(( 3.90, -0.44, 4.74)), (1.62, 1.52, 0.56), dome_low, 2.7, 4.2, 6.4, fol_deep, -0.10, Vector(( 1.0, -0.1, 0.0)),  9.0),
    ]
    for ci, (cen, rads, dref, drad, zlo, zhi, midx, tbias, tdir, tdeg) in enumerate(cushion_specs):
        add_tropical_cushion(
            bm, uv_layer, col_layer,
            center=cen, radii=rads, dome_center=dref, dome_radius=drad,
            z_lo=zlo, z_hi=zhi, mat_idx=midx, seed=540.0 + ci * 23.0,
            tone_bias=tbias, tilt_dir=tdir, tilt_rad=math.radians(tdeg),
        )

    # Every face was wound outward directly via _add_face_outward; never call
    # global recalc_face_normals across overlapping shells.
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
    max_root_r_ground = 0.0
    max_root_r_bottom = 0.0
    total_tris = 0
    total_shells = 0
    total_inverted = 0
    c0_min = 1.0
    c0_max = 0.0
    out_ok = 0
    out_tot = 0
    surface_tris: dict[str, int] = {}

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
            r_xz = math.hypot(x, z)
            max_r = max(max_r, r_xz)
            if abs(y) < 0.08:
                max_root_r_ground = max(max_root_r_ground, r_xz)
            if y < ROOT_Z + 0.08:
                max_root_r_bottom = max(max_root_r_bottom, r_xz)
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
        ptris = len(indices) // 3
        total_tris += ptris
        mname = doc["materials"][prim["material"]]["name"]
        surface_tris[mname] = surface_tris.get(mname, 0) + ptris

    assert 2300 <= total_tris <= 3600, f"triangles {total_tris} outside budget 2300..3600"
    assert c0_min >= 0.27, f"COLOR_0 min {c0_min:.4f} < 0.27"
    assert abs(mins[1] - ROOT_Z) < 0.02, f"buried root min Y={mins[1]:.3f} != {ROOT_Z}"
    assert total_inverted == 0, f"found {total_inverted} inverted closed shells"
    assert out_ok == out_tot, f"outward normals mismatch {out_ok}/{out_tot}"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    return dict(
        triangles=total_tris,
        surface_tris=surface_tris,
        shells=total_shells,
        inverted_shells=total_inverted,
        normals_ok=f"{out_ok}/{out_tot}",
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_max_m=[round(v, 3) for v in maxs],
        aabb_size_m=size,
        height_above_ground_m=round(maxs[1], 3),
        buried_depth_m=round(mins[1], 3),
        footprint_radius_m=round(max_r, 3),
        max_root_r_ground_m=round(max_root_r_ground, 3),
        max_root_r_bottom_m=round(max_root_r_bottom, 3),
        c0_min=round(c0_min, 4),
        c0_max=round(c0_max, 4),
        material_count=len(doc["materials"]),
        textures=sorted(set(img_uris)),
    )


# ---------------------------------------------------------------------------
# Previews:
#   1) 3-panel preview sheet (front 3/4 + side/back 3/4 + 35° slope test)
#   2) Side-by-side pair comparison against read-only pp_jungle_dock_1.gltf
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


def _setup_lighting_and_world(scene: bpy.types.Scene) -> None:
    scene.render.image_settings.file_format = "PNG"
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


def _render_still(scene: bpy.types.Scene, out_path: str) -> None:
    scene.render.filepath = out_path
    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 32
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"all render engines failed for {out_path}")


def render_final_preview(src: bpy.types.Object) -> str:
    """Render 3-panel preview sheet to tools/models/previews/pp_jungle_dock_2.png:
    - Left:   Front 3/4 view on flat jungle riverbank (Z = 0.0) with 1.8 m cyclist ref
    - Center: Side/opposite 3/4 view on flat jungle riverbank (Z = 0.0)
    - Right:  35-degree riverbank slope-grounding test (translucent 35° bank wedge
              sloping downhill under the +X river-reaching prop roots + Z = 0.0 datum bar)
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
    slope_mat = _make_preview_mat("RiverbankSlope35", (0.36, 0.46, 0.33, 1.0), alpha=0.52)
    datum_mat = _make_preview_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95)
    ref_mat = _make_preview_mat("ScaleRef180", (0.88, 0.42, 0.14, 1.0), alpha=1.0)

    # Panel 1 (left): Front 3/4 on flat ground Z = 0.0
    dup1 = src.copy()
    dup1.name = "panel1_front_34"
    dup1.location = (-12.0, 0.0, 0.0)
    dup1.rotation_euler = (0.0, 0.0, math.radians(-12.0))
    dup1.hide_render = False
    bpy.context.collection.objects.link(dup1)
    created.append(dup1)

    # Clean flat jungle riverbank turf slab under Panels 1 & 2
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-6.0, 0.0, -1.50))
    ground = bpy.context.active_object
    ground.scale = (25.0, 14.0, 3.00)
    ground.data.materials.append(bank_mat)
    created.append(ground)

    # Lagoon water edge strip under the overhanging +X river limb of Panel 1
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-7.6, 0.0, 0.01))
    water = bpy.context.active_object
    water.scale = (4.2, 13.0, 0.02)
    water.data.materials.append(water_mat)
    created.append(water)

    # 1.8 m cyclist height reference post beside Panel 1
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.14, depth=1.80, location=(-16.2, -1.2, 0.90))
    post = bpy.context.active_object
    post.data.materials.append(ref_mat)
    created.append(post)

    # Panel 2 (center): Side/opposite 3/4 on flat ground Z = 0.0
    dup2 = src.copy()
    dup2.name = "panel2_side_34"
    dup2.location = (0.2, 0.0, 0.0)
    dup2.rotation_euler = (0.0, 0.0, math.radians(118.0))
    dup2.hide_render = False
    bpy.context.collection.objects.link(dup2)
    created.append(dup2)

    # Panel 3 (right): 35° riverbank slope-grounding test (buried roots to Z = -2.40 m)
    dup3 = src.copy()
    dup3.name = "panel3_slope_35"
    dup3.location = (12.0, 0.0, 0.0)
    dup3.rotation_euler = (0.0, 0.0, math.radians(8.0))
    dup3.hide_render = False
    bpy.context.collection.objects.link(dup3)
    created.append(dup3)

    slope_deg = 35.0
    slope_rad = math.radians(slope_deg)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(12.0, 0.0, 0.0))
    slope = bpy.context.active_object
    slope.scale = (10.2, 7.0, 0.22)
    slope.rotation_euler = (0.0, slope_rad, 0.0)
    slope.location = (
        12.0 - 0.11 * math.sin(slope_rad),
        0.0,
        -0.11 * math.cos(slope_rad),
    )
    slope.data.materials.append(slope_mat)
    created.append(slope)

    # Crisp horizontal Z = 0.0 reference bar in front of Panel 3
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(12.0, -3.6, 0.0))
    dline = bpy.context.active_object
    dline.scale = (9.2, 0.05, 0.05)
    dline.data.materials.append(datum_mat)
    created.append(dline)

    bpy.context.view_layer.update()

    scene = bpy.context.scene
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 780
    _setup_lighting_and_world(scene)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 37.5
    cam.data.clip_start = 0.1
    cam.data.clip_end = 220.0
    _aim_camera(cam, Vector((0.6, -40.0, 8.8)), Vector((0.6, 0.0, 3.8)))
    scene.camera = cam

    _render_still(scene, out_path)

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def render_pair_preview(src: bpy.types.Object) -> str | None:
    """Render side-by-side comparison of accepted pp_jungle_dock_1 (read-only) and pp_jungle_dock_2."""
    mate_path = os.path.join(MODELS_DIR, f"{PAIR_MATE_ID}.gltf")
    if not os.path.isfile(mate_path):
        return None

    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_pair.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=mate_path)
    imported = [o for o in bpy.data.objects if o not in before]

    created = list(imported)
    for o in imported:
        o.hide_render = False
        if o.parent is None:
            o.location = (-6.2, 0.0, 0.0)
            o.rotation_euler = (0.0, 0.0, math.radians(-14.0))

    dup2 = src.copy()
    dup2.name = "pair_dock_2"
    dup2.location = (5.8, 0.0, 0.0)
    dup2.rotation_euler = (0.0, 0.0, math.radians(-12.0))
    dup2.hide_render = False
    bpy.context.collection.objects.link(dup2)
    created.append(dup2)

    bank_mat = _make_preview_mat("PairBank", (0.38, 0.48, 0.34, 1.0))
    water_mat = _make_preview_mat("PairWater", (0.20, 0.47, 0.54, 1.0))
    ref_mat = _make_preview_mat("PairRef180", (0.88, 0.42, 0.14, 1.0))

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, -1.50))
    ground = bpy.context.active_object
    ground.scale = (28.0, 14.0, 3.00)
    ground.data.materials.append(bank_mat)
    created.append(ground)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -3.8, 0.01))
    water = bpy.context.active_object
    water.scale = (28.0, 4.4, 0.02)
    water.data.materials.append(water_mat)
    created.append(water)

    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.14, depth=1.80, location=(-0.2, -1.4, 0.90))
    post = bpy.context.active_object
    post.data.materials.append(ref_mat)
    created.append(post)

    bpy.context.view_layer.update()

    scene = bpy.context.scene
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 780
    _setup_lighting_and_world(scene)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 26.5
    cam.data.clip_start = 0.1
    cam.data.clip_end = 220.0
    _aim_camera(cam, Vector((0.2, -36.0, 8.8)), Vector((0.2, 0.0, 4.6)))
    scene.camera = cam

    _render_still(scene, out_path)

    for o in created:
        if o.name in bpy.data.objects:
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

    obj = build_jungle_dock_2(mats)
    gltf_path = export_gltf(obj)
    info = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)
    pair_preview_path = render_pair_preview(obj)

    print(
        f"VERIFIED {ASSET_ID}: tris={info['triangles']} surface_tris={info['surface_tris']} "
        f"shells={info['shells']} inverted={info['inverted_shells']} normals={info['normals_ok']} "
        f"mats={info['material_count']} textures={info['textures']} "
        f"aabb_min={info['aabb_min_m']} aabb_max={info['aabb_max_m']} "
        f"aabb_size={info['aabb_size_m']} height_above_ground={info['height_above_ground_m']} m "
        f"buried_depth={info['buried_depth_m']} m footprint_r={info['footprint_radius_m']} m "
        f"root_r_ground={info['max_root_r_ground_m']} m root_r_bot={info['max_root_r_bottom_m']} m "
        f"c0=[{info['c0_min']}, {info['c0_max']}]"
    )
    print(f"PREVIEW: {preview_path}")
    if pair_preview_path:
        print(f"PAIR_PREVIEW: {pair_preview_path}")
    print("PP_JUNGLE_DOCK_2_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
