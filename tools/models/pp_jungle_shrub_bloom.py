# SPDX-License-Identifier: CC0-1.0
"""Author `pp_jungle_shrub_bloom` — Tropical Rainforest Flowering Shrub.

Replaces `pp_shrub_flowering` in jungle scatter and landmark kits: a lush,
smooth-shaded tropical roadside shrub with gnarled mossy woody stems, terraced
asymmetric emerald-jade foliage cushions, broad arching tropical collar leaves,
and restrained terracotta (`#D96B43`) hibiscus blossoms (BVH-snapped flush to
the foliage exterior) plus two chunky architectural heliconia ('lobster-claw')
plumes — a restrained botanical accent, never a flower carpet.

Outputs:
- godot/assets/penguin-pass/models/pp_jungle_shrub_bloom.gltf
- godot/assets/penguin-pass/models/pp_jungle_shrub_bloom.bin
- tools/models/previews/pp_jungle_shrub_bloom_turntable.png
  (3 turntable angles + 1.0/1.8 m scale post + 35-deg steep slope grounding test)
- tools/models/previews/pp_jungle_shrub_bloom_closeup.png
  (closer 3/4 rider's-eye hero inspection of hibiscus, heliconia, leaves & base)

Reuses existing shared pack textures read-only (never overwrites them):
- ../textures/jungle_bark.png
- ../textures/jungle_foliage.png
- ../textures/undergrowth_matte.png

Coordinate contract (Blender Z-up, 1 unit = 1 m):
- Above-ground height: ~1.22 m above Z = 0.0
- Footprint radius: ~0.88 m (~1.68 m broad lush spread)
- Buried woody root-collar + anchored stems: exact Z = -0.45 m
  (`origin_at_base: false`, `lift_m: 0.0`)
- Budget: 900–1,800 tris (target ~1,550–1,720 tris), 100% opaque single-sided
  matte, smooth shading by default with selective botanical edge creases,
  zero inverted closed shells, linear COLOR_0 >= 0.27, no COLOR_1.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_shrub_bloom.py"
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
from mathutils.bvhtree import BVHTree

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_jungle_shrub_bloom"
BARK_TEX_NAME = "jungle_bark.png"
FOLIAGE_TEX_NAME = "jungle_foliage.png"
MATTE_TEX_NAME = "undergrowth_matte.png"

ROOT_Z = -0.45  # Required bush buried depth below Z = 0.0 m

# Material table: (material_name, shared_texture_filename, linear_baseColorFactor_rgb)
# - Bark_Jungle & Foliage_Jungle harmonize directly with accepted Wave 1 pp_jungle_1..4.
# - Flower_Jungle_Terracotta reuses undergrowth_matte.png with a warm terracotta
#   linear baseColorFactor so mid petals land right on #D96B43 while every vertex
#   keeps sRGB COLOR_0 >= 0.58 (linear >= 0.29) and triggers Godot LAMBERT_WRAP.
MATERIAL_SPECS = [
    ("Bark_Jungle",              BARK_TEX_NAME,    (1.0000, 1.0000, 1.0000)),
    ("Foliage_Jungle",           FOLIAGE_TEX_NAME, (1.0000, 1.0000, 1.0000)),
    ("Flower_Jungle_Terracotta", MATTE_TEX_NAME,   (0.9350, 0.3810, 0.1070)),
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


def clamp01(v: float) -> float:
    return clamp(v, 0.0, 1.0)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(e0: float, e1: float, x: float) -> float:
    if abs(e1 - e0) < 1e-8:
        return 0.0
    t = clamp01((x - e0) / (e1 - e0))
    return t * t * (3.0 - 2.0 * t)


def srgb_luma(rgb: tuple[float, float, float]) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def safe_srgb_col(r: float, g: float, b: float) -> tuple[float, float, float, float]:
    """Clamp sRGB vertex colour channels >= 0.58 so exported linear COLOR_0 >= 0.29."""
    return (
        clamp(r, 0.58, 1.0),
        clamp(g, 0.58, 1.0),
        clamp(b, 0.58, 1.0),
        1.0,
    )


# ---------------------------------------------------------------------------
# Textured Matte Materials (read-only reuse of shared PNGs)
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
# Smooth outward-wound BMesh builders
# ---------------------------------------------------------------------------


def _ensure_layers(bm: bmesh.types.BMesh):
    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.get("Col")
    if col_layer is None:
        col_layer = bm.loops.layers.color.new("Col")
    return uv_layer, col_layer


def _orthonormal_frame(tangent: Vector) -> tuple[Vector, Vector]:
    n = tangent.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(n.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u = n.cross(ref).normalized()
    v = n.cross(u).normalized()
    return u, v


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
    if len(set(vl)) < 3:
        return None
    e1 = vl[1].co - vl[0].co
    e2 = vl[2].co - vl[0].co
    cross = e1.cross(e2)
    if cross.length_squared < 1e-12:
        return None
    if expected_normal.length_squared > 1e-10 and cross.dot(expected_normal) < 0.0:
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


def _bark_vcol(z_m: float, frac: float) -> tuple[float, float, float, float]:
    """Smooth mossy tropical wood colour: damp buried rootstock -> warm upper stem."""
    if z_m < 0.0:
        t = clamp01((z_m - ROOT_Z) / (-ROOT_Z))
        v = lerp(0.59, 0.70, t)
        return safe_srgb_col(v * 0.96, v * 1.00, v * 0.92)
    t = clamp01(z_m / 0.55)
    v = lerp(0.70, 0.88, 0.55 * t + 0.45 * frac)
    moss = (1.0 - smoothstep(0.0, 0.30, z_m)) * 0.08
    return safe_srgb_col(v * (1.00 - moss * 0.5), v * (1.00 + moss * 0.5), v * 0.93)


def _foliage_vcol(
    pos: Vector,
    normal: Vector,
    bush_core: Vector,
    z_max: float,
    tone_bias: float = 0.0,
) -> tuple[float, float, float, float]:
    """Continuous world-coherent rainforest emerald COLOR_0 matching pp_jungle_1..4.

    Rich cool teal-jade undersides (#24543D range) stepping smoothly into sunlit
    emerald-olive upper crowns (#6BA346 range) for clean travel-poster contrast.
    """
    sun_dir = Vector((0.38, -0.34, 0.86)).normalized()
    gh = clamp01(pos.z / max(z_max, 0.3))
    nz = clamp01(normal.z * 0.5 + 0.5)
    sb = clamp01(normal.dot(sun_dir) * 0.5 + 0.5)
    ro = clamp01((pos - bush_core).length / 0.82)
    macro = 0.032 * math.sin(pos.x * 2.4 + pos.y * 1.9) * math.cos(pos.y * 2.1 - pos.z * 1.8)

    lit = clamp01(0.30 * gh + 0.35 * sb + 0.25 * nz + 0.10 * ro + tone_bias + macro)
    lit = smoothstep(0.06, 0.94, lit)
    # Deeper cool jade undersides vs luminous warm emerald crown
    r = lerp(0.58, 0.94, lit)
    g = lerp(0.67, 0.99, lit)
    b = lerp(0.79, 0.83, lit)
    return safe_srgb_col(r, g, b)


def add_buried_root_collar(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    rx_collar: float,
    ry_collar: float,
    rx_bot: float,
    ry_bot: float,
    z_top: float,
    z_bottom: float,
    sides: int,
    mat_idx: int,
    seed: float,
    sharp_edges_out: list[bmesh.types.BMEdge],
) -> None:
    """Compact buried mossy root-crown tucked cleanly beneath Z = 0 down to -0.45 m.

    Stays unobtrusive beneath the low foliage & stems on flat ground (zero
    'flowerpot stump' look) while anchoring solidly on 35-deg jungle hillsides.
    """
    levels = [
        (z_bottom, rx_bot, ry_bot, 0.00),
        (lerp(z_bottom, 0.0, 0.45), rx_collar * 1.06, ry_collar * 1.06, 0.42),
        (-0.01, rx_collar, ry_collar, 0.78),
        (z_top, rx_collar * 0.62, ry_collar * 0.62, 1.00),
    ]
    p1 = hash1(seed, 1.9) * math.tau
    p2 = hash1(seed, 4.3) * math.tau
    rings: list[list[bmesh.types.BMVert]] = []
    ring_cols: list[tuple[float, float, float, float]] = []
    ring_vs: list[float] = []

    for li, (zv, rx, ry, vf) in enumerate(levels):
        ring = []
        for si in range(sides):
            ang = (si / sides) * math.tau
            flute = 1.0 + 0.14 * math.sin(ang * 3.0 + p1) + 0.08 * math.cos(ang * 5.0 + p2 + li * 0.3)
            ring.append(bm.verts.new(Vector((math.cos(ang) * rx * flute, math.sin(ang) * ry * flute, zv))))
        rings.append(ring)
        ring_cols.append(_bark_vcol(zv, vf))
        ring_vs.append(0.10 + 0.75 * vf)

    for li in range(len(rings) - 1):
        mid_pt = Vector((0.0, 0.0, (levels[li][0] + levels[li + 1][0]) * 0.5))
        c0, c1 = ring_cols[li], ring_cols[li + 1]
        v0, v1 = ring_vs[li], ring_vs[li + 1]
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb = rings[li][si], rings[li][sj]
            vc, vd = rings[li + 1][sj], rings[li + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm, (va, vb, vc, vd), fc - mid_pt, mat_idx, uv_layer, col_layer,
                ((si / sides, v0), ((si + 1) / sides, v0), ((si + 1) / sides, v1), (si / sides, v1)),
                (c0, c0, c1, c1), smooth=True,
            )

    # Flat closed bottom cap at exact z_bottom (-0.45 m) with crisp crease
    v_bot = bm.verts.new(Vector((0.0, 0.0, z_bottom)))
    cb = ring_cols[0]
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm, (rings[0][sj], rings[0][si], v_bot), Vector((0.0, 0.0, -1.0)),
            mat_idx, uv_layer, col_layer,
            ((0.2, 0.1), (0.8, 0.1), (0.5, 0.2)), (cb, cb, cb), smooth=False,
        )
        e = bm.edges.get((rings[0][si], rings[0][sj]))
        if e is not None:
            sharp_edges_out.append(e)

    v_top = bm.verts.new(Vector((0.0, 0.0, z_top + 0.03)))
    ct = ring_cols[-1]
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm, (rings[-1][si], rings[-1][sj], v_top), Vector((0.0, 0.0, 1.0)),
            mat_idx, uv_layer, col_layer,
            ((0.2, 0.8), (0.8, 0.8), (0.5, 0.9)), (ct, ct, ct), smooth=True,
        )


def add_woody_stem(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    points: list[Vector],
    radii: list[float],
    sides: int,
    mat_idx: int,
    flatten_bottom_z: float | None = None,
    sharp_edges_out: list[bmesh.types.BMEdge] | None = None,
) -> None:
    """Closed smooth-shaded gnarled tropical shrub stem with parallel-transport frames."""
    n_pts = len(points)
    rings: list[list[bmesh.types.BMVert]] = []
    prev_u: Vector | None = None

    for i, (pt, rad) in enumerate(zip(points, radii)):
        if i == 0:
            t = (points[1] - points[0]).normalized()
        elif i == n_pts - 1:
            t = (points[-1] - points[-2]).normalized()
        else:
            t = (points[i + 1] - points[i - 1]).normalized()

        if prev_u is None:
            u, v = _orthonormal_frame(t)
        else:
            u = prev_u - t * prev_u.dot(t)
            if u.length_squared < 1e-6:
                u, _ = _orthonormal_frame(t)
            else:
                u.normalize()
            v = t.cross(u).normalized()
        prev_u = u

        ring = []
        for s in range(sides):
            ang = (s / sides) * math.tau + 0.25
            co = pt + (u * math.cos(ang) + v * math.sin(ang)) * rad
            if i == 0 and flatten_bottom_z is not None:
                co.z = flatten_bottom_z
            ring.append(bm.verts.new(co))
        rings.append(ring)

    dist = 0.0
    for i in range(n_pts - 1):
        seg = (points[i + 1] - points[i]).length
        v0 = dist * 0.85
        dist += seg
        v1 = dist * 0.85
        c0 = _bark_vcol(points[i].z, i / (n_pts - 1))
        c1 = _bark_vcol(points[i + 1].z, (i + 1) / (n_pts - 1))
        mid = (points[i] + points[i + 1]) * 0.5
        for s in range(sides):
            sn = (s + 1) % sides
            va, vb, vc, vd = rings[i][s], rings[i][sn], rings[i + 1][sn], rings[i + 1][s]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm, (va, vb, vc, vd), fc - mid, mat_idx, uv_layer, col_layer,
                ((s / sides, v0), ((s + 1) / sides, v0), ((s + 1) / sides, v1), (s / sides, v1)),
                (c0, c0, c1, c1), smooth=True,
            )

    sdir = (points[1] - points[0]).normalized()
    bot_n = Vector((0.0, 0.0, -1.0)) if flatten_bottom_z is not None else -sdir
    cz = flatten_bottom_z if flatten_bottom_z is not None else points[0].z
    cb_v = bm.verts.new(Vector((points[0].x, points[0].y, cz)))
    cb_c = _bark_vcol(cz, 0.0)
    for s in range(sides):
        sn = (s + 1) % sides
        _add_face_outward(
            bm, (rings[0][sn], rings[0][s], cb_v), bot_n, mat_idx, uv_layer, col_layer,
            ((0.2, 0.0), (0.8, 0.0), (0.5, 0.1)), (cb_c, cb_c, cb_c), smooth=False,
        )
        if sharp_edges_out is not None and flatten_bottom_z is not None:
            e = bm.edges.get((rings[0][s], rings[0][sn]))
            if e is not None:
                sharp_edges_out.append(e)

    edir = (points[-1] - points[-2]).normalized()
    ct_v = bm.verts.new(points[-1] + edir * (radii[-1] * 0.45))
    ct_c = _bark_vcol(points[-1].z, 1.0)
    for s in range(sides):
        sn = (s + 1) % sides
        _add_face_outward(
            bm, (rings[-1][s], rings[-1][sn], ct_v), edir, mat_idx, uv_layer, col_layer,
            ((0.2, 0.8), (0.8, 0.8), (0.5, 0.9)), (ct_c, ct_c, ct_c), smooth=True,
        )


def add_smooth_shrub_cushion(
    bm_out: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radii: tuple[float, float, float],
    bush_core: Vector,
    z_max: float,
    mat_idx: int,
    tone_bias: float,
    seed: float,
    tilt_dir: Vector | None = None,
    tilt_rad: float = 0.0,
    n_rad: int = 12,
    n_rings: int = 3,
    underside_flat: float = 0.62,
) -> None:
    """Smooth-shaded terraced tropical rainforest foliage shelf (~72–112 tris).

    Broad cantilevered umbrella-shrub silhouette with organic scalloped lobes,
    velvety smooth upper billows, and softly flattened cool-shaded undersides.
    """
    rx, ry, rz = radii
    bm_t = bmesh.new()

    p1 = hash1(seed, 1.3) * math.tau
    p2 = hash1(seed, 2.7) * math.tau
    p3 = hash1(seed, 4.1) * math.tau
    p4 = hash1(seed, 5.9) * math.tau

    rot_mat = Matrix.Identity(3)
    if tilt_dir is not None and abs(tilt_rad) > 1e-4:
        d_xy = Vector((tilt_dir.x, tilt_dir.y, 0.0))
        if d_xy.length_squared > 1e-6:
            d_xy.normalize()
            axis = Vector((-d_xy.y, d_xy.x, 0.0))
            rot_mat = Matrix.Rotation(tilt_rad, 3, axis)

    if n_rings >= 4:
        phis = (-0.84, -0.14, 0.46, 1.08)
    else:
        phis = (-0.76, -0.02, 0.78)

    def _sculpt(x: float, y: float, z: float) -> Vector:
        r_xy = math.hypot(x, y)
        ang = math.atan2(y, x)
        lw = smoothstep(0.0, 0.50, r_xy)
        lobe = 1.0 + lw * (
            0.13 * math.sin(ang * 2.0 + p1)
            + 0.10 * math.cos(ang * 3.0 + p2)
            + 0.06 * math.sin(ang * 4.0 + p3)
        )
        # Broad cantilevered tropical foliage shoulder just below equator
        shoulder = 1.0 + 0.14 * math.exp(-((z + 0.16) / 0.46) ** 2)
        if z >= 0.0:
            z_s = z * (0.94 + lw * (0.11 * math.cos(ang * 2.0 + p4) + 0.08 * math.sin(ang * 3.0 + p1)))
        else:
            z_s = z * underside_flat * (1.0 + lw * (0.12 * math.sin(ang * 3.0 + p2)))
        local = Vector((x * rx * lobe * shoulder, y * ry * lobe * shoulder, z_s * rz))
        return center + (rot_mat @ local)

    v_bot = bm_t.verts.new(_sculpt(0.0, 0.0, -1.0))
    rings: list[list[bmesh.types.BMVert]] = []
    for ri, phi in enumerate(phis):
        cphi, sphi = math.cos(phi), math.sin(phi)
        ang_off = (0.5 / n_rad) * math.tau if (ri % 2 == 1) else 0.0
        ring = []
        for si in range(n_rad):
            ang = ang_off + (si / n_rad) * math.tau
            ring.append(bm_t.verts.new(_sculpt(math.cos(ang) * cphi, math.sin(ang) * cphi, sphi)))
        rings.append(ring)
    v_top = bm_t.verts.new(_sculpt(0.0, 0.0, 1.0))

    for si in range(n_rad):
        sj = (si + 1) % n_rad
        bm_t.faces.new((v_bot, rings[0][sj], rings[0][si]))
    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        for si in range(n_rad):
            sj = (si + 1) % n_rad
            bm_t.faces.new((r0[si], r0[sj], r1[sj], r1[si]))
    for si in range(n_rad):
        sj = (si + 1) % n_rad
        bm_t.faces.new((rings[-1][si], rings[-1][sj], v_top))

    bmesh.ops.triangulate(bm_t, faces=bm_t.faces[:], quad_method="SHORT_EDGE")
    bmesh.ops.recalc_face_normals(bm_t, faces=bm_t.faces[:])
    bm_t.normal_update()

    vmap = {v: bm_out.verts.new(v.co) for v in bm_t.verts}
    vcols = {
        v: _foliage_vcol(v.co, v.normal.normalized(), bush_core, z_max, tone_bias=tone_bias)
        for v in bm_t.verts
    }

    for f in bm_t.faces:
        fverts = tuple(vmap[v] for v in f.verts)
        uvs = []
        cols = []
        for v in f.verts:
            rel = v.co - center
            u = clamp(0.5 + (rel.x * 0.34 + rel.y * 0.18) / max(rx, 0.2), 0.08, 0.92)
            vv = clamp(0.45 + (rel.z * 0.42 + rel.y * 0.12) / max(rz, 0.2), 0.14, 0.76)
            uvs.append((u, vv))
            cols.append(vcols[v])
        _add_face_outward(
            bm_out, fverts, f.normal, mat_idx, uv_layer, col_layer,
            tuple(uvs), tuple(cols), smooth=True,
        )

    bm_t.free()


def add_broad_tropical_leaf(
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
    bush_core: Vector,
    z_max: float,
    tone_bias: float,
    seed: float,
    roll_rad: float = 0.0,
    sharp_edges_out: list[bmesh.types.BMEdge] | None = None,
) -> None:
    """Smooth-shaded lush broad tropical paddle leaf (~48 tris, closed solid V-arch).

    Echoes `pp_jungle_4` and concept-jungle-day's graceful roadside blades:
    generous arching length & width so the shrub reads unmistakably tropical.
    """
    rad = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
    sway = (hash1(seed, 2.7) - 0.5) * 0.08

    ts = (0.00, 0.30, 0.64, 0.88)
    centers: list[Vector] = []
    for t in ts:
        s = length * lerp(0.04, 0.88, t)
        z = rise * math.sin(t * math.pi * 0.64) - droop * (t ** 2.05)
        sw = math.sin(t * math.pi) * sway
        centers.append(origin + rad * s + side * sw + Vector((0.0, 0.0, z)))

    rings: list[list[bmesh.types.BMVert]] = []
    ring_cols: list[tuple[tuple[float, float, float, float], ...]] = []

    for i, t in enumerate(ts):
        if i == 0:
            tang = (centers[1] - centers[0]).normalized()
        elif i == len(ts) - 1:
            tang = (centers[i] - centers[i - 1]).normalized()
        else:
            tang = (centers[i + 1] - centers[i - 1]).normalized()
        s_vec = Vector((0.0, 0.0, 1.0)).cross(tang)
        s_vec = s_vec.normalized() if s_vec.length > 1e-4 else side
        up_vec = tang.cross(s_vec).normalized()

        if abs(roll_rad) > 1e-4:
            ang_r = roll_rad * smoothstep(0.10, 0.95, t)
            cr, sr = math.cos(ang_r), math.sin(ang_r)
            s_new = (s_vec * cr + up_vec * sr).normalized()
            up_vec = (up_vec * cr - s_vec * sr).normalized()
            s_vec = s_new

        env = math.sin(clamp01(t * 0.92 + 0.08) * math.pi) ** 0.50
        hw = max(0.026, max_width * 0.5 * env)
        th = lerp(0.026, 0.012, t)
        dome = 0.046 * env
        curl = 0.028 * env

        c = centers[i]
        pts = [
            c + up_vec * (th * 0.55),
            c + s_vec * (hw * 0.52) + up_vec * (th * 0.55 + dome),
            c + s_vec * hw + up_vec * (th * 0.10 - curl),
            c - up_vec * (th * 0.95),
            c - s_vec * hw + up_vec * (th * 0.10 - curl),
            c - s_vec * (hw * 0.52) + up_vec * (th * 0.55 + dome),
        ]
        verts = [bm.verts.new(p) for p in pts]
        rings.append(verts)

        est_ns = (
            up_vec,
            (up_vec * 0.88 + s_vec * 0.47).normalized(),
            (up_vec * 0.52 + s_vec * 0.85).normalized(),
            -up_vec,
            (up_vec * 0.52 - s_vec * 0.85).normalized(),
            (up_vec * 0.88 - s_vec * 0.47).normalized(),
        )
        cols = []
        for k, (p, n_e) in enumerate(zip(pts, est_ns)):
            tb = tone_bias + (0.07 if k == 0 else (-0.14 if k == 3 else 0.03 * t))
            cols.append(_foliage_vcol(p, n_e, bush_core, z_max, tone_bias=tb))
        ring_cols.append(tuple(cols))

    us = (0.50, 0.28, 0.08, 0.50, 0.92, 0.72)
    for i in range(len(ts) - 1):
        v0 = lerp(0.16, 0.76, ts[i])
        v1 = lerp(0.16, 0.76, ts[i + 1])
        tang_mid = (centers[i + 1] - centers[i]).normalized()
        for k in range(6):
            kn = (k + 1) % 6
            va, vb, vc, vd = rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]
            edge_ccw = (vb.co - va.co) + (vc.co - vd.co)
            out_n = tang_mid.cross(edge_ccw)
            if out_n.length_squared < 1e-10:
                out_n = (va.co + vb.co + vc.co + vd.co) * 0.25 - (centers[i] + centers[i + 1]) * 0.5
            _add_face_outward(
                bm, (va, vb, vc, vd), out_n, mat_idx, uv_layer, col_layer,
                ((us[k], v0), (us[kn], v0), (us[kn], v1), (us[k], v1)),
                (ring_cols[i][k], ring_cols[i][kn], ring_cols[i + 1][kn], ring_cols[i + 1][k]),
                smooth=True,
            )
        if sharp_edges_out is not None:
            for ck in (0, 2, 3, 4):
                e = bm.edges.get((rings[i][ck], rings[i + 1][ck]))
                if e is not None:
                    sharp_edges_out.append(e)

    bdir = (centers[0] - centers[1]).normalized()
    bctr = bm.verts.new(centers[0] + bdir * 0.03)
    cb = ring_cols[0][3]
    for k in range(6):
        kn = (k + 1) % 6
        _add_face_outward(
            bm, (rings[0][kn], rings[0][k], bctr), bdir, mat_idx, uv_layer, col_layer,
            ((0.5, 0.14), (0.3, 0.14), (0.5, 0.10)), (cb, cb, cb), smooth=True,
        )

    tdir = (centers[-1] - centers[-2]).normalized()
    tip_p = centers[-1] + tdir * (length * 0.14) - Vector((0.0, 0.0, 0.02))
    v_tip = bm.verts.new(tip_p)
    ct = ring_cols[-1][0]
    for k in range(6):
        kn = (k + 1) % 6
        _add_face_outward(
            bm, (rings[-1][k], rings[-1][kn], v_tip), tdir, mat_idx, uv_layer, col_layer,
            ((us[k], 0.76), (us[kn], 0.76), (0.5, 0.80)),
            (ring_cols[-1][k], ring_cols[-1][kn], ct), smooth=True,
        )


def add_hibiscus_bloom(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    axis: Vector,
    radius_m: float,
    depth_m: float,
    mat_flower: int,
    mat_foliage: int,
    seed: float,
    sharp_edges_out: list[bmesh.types.BMEdge] | None = None,
) -> None:
    """Sculpted smooth-shaded 5-petal tropical hibiscus blossom (~60 tris, 100% solid).

    Features:
    - 5 broad overlapping pinwheel-tilted terracotta petals (#D96B43 mid,
      luminous sunlit outer rim, deep warm terracotta-crimson throat)
    - Iconic protruding golden-mango stamen column emerging from the throat
    - Anchored emerald calyx cone embedded deeply into the foliage cushion.
    """
    n_ax = axis.normalized()
    u_ax, v_ax = _orthonormal_frame(n_ax)
    phase = hash1(seed, 1.7) * math.tau

    # Vertex colours (all channels >= 0.58 sRGB -> linear >= 0.29)
    # Multiplied by Flower_Jungle_Terracotta baseColorFactor -> #D86941 mid, #E67647 rim, #A95430 throat, #EA9D39 stamen
    c_throat = safe_srgb_col(0.70, 0.58, 0.60)
    c_mid    = safe_srgb_col(0.92, 0.68, 0.77)
    c_rim    = safe_srgb_col(0.99, 0.77, 0.85)
    c_back   = safe_srgb_col(0.78, 0.60, 0.64)
    c_stam_b = safe_srgb_col(0.86, 0.64, 0.64)
    c_stam_t = safe_srgb_col(1.00, 1.00, 0.66)
    c_calyx  = safe_srgb_col(0.59, 0.72, 0.76)

    petals = 5
    for i in range(petals):
        ang = phase + (i / petals) * math.tau
        r_var = radius_m * (0.94 + 0.12 * hash1(seed + i * 3.1, 2.3))
        cup_var = depth_m * (0.92 + 0.16 * hash1(seed + i * 5.7, 4.1))
        p_rad = u_ax * math.cos(ang) + v_ax * math.sin(ang)
        p_side = -u_ax * math.sin(ang) + v_ax * math.cos(ang)

        # Broad rounded hibiscus petal with organic pinwheel overlap
        w_mid = r_var * 0.58
        th_mid = max(0.012, depth_m * 0.26)
        twist_z = depth_m * 0.16

        v_base = bm.verts.new(center - n_ax * (depth_m * 0.18) + p_rad * (r_var * 0.06))
        v_ml = bm.verts.new(center + p_rad * (r_var * 0.62) - p_side * w_mid + n_ax * (cup_var * 0.56 + twist_z))
        v_mr = bm.verts.new(center + p_rad * (r_var * 0.62) + p_side * w_mid + n_ax * (cup_var * 0.56 - twist_z))
        v_mc = bm.verts.new(center + p_rad * (r_var * 0.58) + n_ax * (cup_var * 0.36))
        v_mb = bm.verts.new(center + p_rad * (r_var * 0.55) + n_ax * (cup_var * 0.36 - th_mid))
        v_tip = bm.verts.new(center + p_rad * r_var + n_ax * (cup_var * 0.62))

        _add_face_outward(bm, (v_base, v_ml, v_mc), n_ax, mat_flower, uv_layer, col_layer,
                          ((0.50, 0.14), (0.14, 0.58), (0.50, 0.54)), (c_throat, c_mid, c_mid), smooth=True)
        _add_face_outward(bm, (v_base, v_mc, v_mr), n_ax, mat_flower, uv_layer, col_layer,
                          ((0.50, 0.14), (0.50, 0.54), (0.86, 0.58)), (c_throat, c_mid, c_mid), smooth=True)
        _add_face_outward(bm, (v_mc, v_ml, v_tip), n_ax, mat_flower, uv_layer, col_layer,
                          ((0.50, 0.54), (0.14, 0.58), (0.50, 0.90)), (c_mid, c_mid, c_rim), smooth=True)
        _add_face_outward(bm, (v_mc, v_tip, v_mr), n_ax, mat_flower, uv_layer, col_layer,
                          ((0.50, 0.54), (0.50, 0.90), (0.86, 0.58)), (c_mid, c_rim, c_mid), smooth=True)

        out_l = (-n_ax * 0.80 - p_side * 0.50 + p_rad * 0.25).normalized()
        out_r = (-n_ax * 0.80 + p_side * 0.50 + p_rad * 0.25).normalized()
        _add_face_outward(bm, (v_base, v_mb, v_ml), out_l, mat_flower, uv_layer, col_layer,
                          ((0.50, 0.14), (0.50, 0.50), (0.14, 0.58)), (c_throat, c_back, c_mid), smooth=True)
        _add_face_outward(bm, (v_base, v_mr, v_mb), out_r, mat_flower, uv_layer, col_layer,
                          ((0.50, 0.14), (0.86, 0.58), (0.50, 0.50)), (c_throat, c_mid, c_back), smooth=True)
        _add_face_outward(bm, (v_mb, v_tip, v_ml), out_l, mat_flower, uv_layer, col_layer,
                          ((0.50, 0.50), (0.50, 0.90), (0.14, 0.58)), (c_back, c_rim, c_mid), smooth=True)
        _add_face_outward(bm, (v_mb, v_mr, v_tip), out_r, mat_flower, uv_layer, col_layer,
                          ((0.50, 0.50), (0.86, 0.58), (0.50, 0.90)), (c_back, c_mid, c_rim), smooth=True)

        if sharp_edges_out is not None:
            for va, vb in ((v_base, v_ml), (v_ml, v_tip), (v_tip, v_mr), (v_mr, v_base)):
                e = bm.edges.get((va, vb))
                if e is not None:
                    sharp_edges_out.append(e)

    # Protruding hibiscus stamen column with golden-mango pollen tip
    st_len = depth_m * 1.65
    st_r0 = radius_m * 0.11
    st_r1 = radius_m * 0.17
    p_st0 = center - n_ax * (depth_m * 0.10)
    p_st1 = center + n_ax * (st_len * 0.76)
    p_st2 = center + n_ax * st_len
    r0_v = []
    r1_v = []
    for k in range(3):
        a = phase + 0.35 + (k / 3.0) * math.tau
        d = u_ax * math.cos(a) + v_ax * math.sin(a)
        r0_v.append(bm.verts.new(p_st0 + d * st_r0))
        r1_v.append(bm.verts.new(p_st1 + d * st_r1))
    v_st_bot = bm.verts.new(p_st0 - n_ax * 0.01)
    v_st_tip = bm.verts.new(p_st2)
    for k in range(3):
        kn = (k + 1) % 3
        mid_s = (r0_v[k].co + r0_v[kn].co + r1_v[kn].co + r1_v[k].co) * 0.25 - (p_st0 + p_st1) * 0.5
        _add_face_outward(bm, (r0_v[k], r0_v[kn], r1_v[kn], r1_v[k]), mid_s, mat_flower, uv_layer, col_layer,
                          ((0.2, 0.2), (0.8, 0.2), (0.8, 0.8), (0.2, 0.8)),
                          (c_stam_b, c_stam_b, c_stam_t, c_stam_t), smooth=True)
        _add_face_outward(bm, (r1_v[k], r1_v[kn], v_st_tip), n_ax, mat_flower, uv_layer, col_layer,
                          ((0.2, 0.8), (0.8, 0.8), (0.5, 0.95)), (c_stam_t, c_stam_t, c_stam_t), smooth=True)
        _add_face_outward(bm, (r0_v[kn], r0_v[k], v_st_bot), -n_ax, mat_flower, uv_layer, col_layer,
                          ((0.8, 0.1), (0.2, 0.1), (0.5, 0.05)), (c_stam_b, c_stam_b, c_stam_b), smooth=False)

    # Deeply anchored emerald calyx cone embedded into the foliage cushion
    cal_r = radius_m * 0.34
    p_cal_top = center - n_ax * (depth_m * 0.04)
    p_cal_bot = center - n_ax * (depth_m * 2.20)
    cal_ring = []
    for k in range(4):
        a = phase + (k / 4.0) * math.tau
        d = u_ax * math.cos(a) + v_ax * math.sin(a)
        cal_ring.append(bm.verts.new(p_cal_top + d * cal_r))
    v_cal_bot = bm.verts.new(p_cal_bot)
    v_cal_top = bm.verts.new(p_cal_top + n_ax * 0.01)
    for k in range(4):
        kn = (k + 1) % 4
        out_c = ((cal_ring[k].co + cal_ring[kn].co) * 0.5 - p_cal_top).normalized() - n_ax * 0.45
        _add_face_outward(bm, (cal_ring[kn], cal_ring[k], v_cal_bot), out_c, mat_foliage, uv_layer, col_layer,
                          ((0.2, 0.3), (0.8, 0.3), (0.5, 0.1)), (c_calyx, c_calyx, c_calyx), smooth=True)
        _add_face_outward(bm, (cal_ring[k], cal_ring[kn], v_cal_top), n_ax, mat_foliage, uv_layer, col_layer,
                          ((0.2, 0.4), (0.8, 0.4), (0.5, 0.5)), (c_calyx, c_calyx, c_calyx), smooth=False)


def add_heliconia_plume(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    base: Vector,
    plane_dir: Vector,
    height_m: float,
    scale: float,
    mat_flower: int,
    mat_foliage: int,
    seed: float,
    sharp_edges_out: list[bmesh.types.BMEdge] | None = None,
) -> None:
    """Chunky architectural Heliconia bihai ('lobster-claw') plume (~54 tris, 100% solid).

    Tightly stacked, bold alternating boat-shaped terracotta bracts (#D96B43)
    forming a cohesive vertical zigzag fan emerging directly from the shrub
    crown (no skinny antenna stick). Reads unmistakably as tropical heliconia
    from 10 m to 80 m at 1280x800.
    """
    d_xy = Vector((plane_dir.x, plane_dir.y, 0.0))
    if d_xy.length_squared < 1e-6:
        d_xy = Vector((1.0, 0.0, 0.0))
    d_xy.normalize()
    s_xy = Vector((-d_xy.y, d_xy.x, 0.0))

    # Short stout emerald base stem anchored deeply inside the foliage cushion (18 tris)
    p0 = base - Vector((0.0, 0.0, 0.24))
    p1 = base + d_xy * (height_m * 0.05) + Vector((0.0, 0.0, height_m * 0.16))
    p2 = base + d_xy * (height_m * 0.10) + Vector((0.0, 0.0, height_m * 0.88))
    pts = [p0, p1, p2]
    rads = [0.032 * scale, 0.028 * scale, 0.017 * scale]

    c_stk0 = safe_srgb_col(0.60, 0.74, 0.76)
    c_stk1 = safe_srgb_col(0.76, 0.88, 0.78)
    rings = []
    for i, (pt, rad) in enumerate(zip(pts, rads)):
        t = (pts[min(i + 1, 2)] - pts[max(i - 1, 0)]).normalized()
        u, v = _orthonormal_frame(t)
        rings.append([bm.verts.new(pt + (u * math.cos(k * math.tau / 3.0) + v * math.sin(k * math.tau / 3.0)) * rad) for k in range(3)])
    for i in range(2):
        c0 = c_stk0 if i == 0 else c_stk1
        mid = (pts[i] + pts[i + 1]) * 0.5
        for k in range(3):
            kn = (k + 1) % 3
            va, vb, vc, vd = rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]
            _add_face_outward(bm, (va, vb, vc, vd), (va.co + vb.co + vc.co + vd.co) * 0.25 - mid,
                              mat_foliage, uv_layer, col_layer,
                              ((0.2, 0.2), (0.8, 0.2), (0.8, 0.8), (0.2, 0.8)), (c0, c0, c_stk1, c_stk1), smooth=True)
    v_sb = bm.verts.new(p0 - Vector((0.0, 0.0, 0.01)))
    v_st = bm.verts.new(p2 + Vector((0.0, 0.0, 0.02 * scale)))
    for k in range(3):
        kn = (k + 1) % 3
        _add_face_outward(bm, (rings[0][kn], rings[0][k], v_sb), Vector((0.0, 0.0, -1.0)),
                          mat_foliage, uv_layer, col_layer,
                          ((0.2, 0.1), (0.8, 0.1), (0.5, 0.05)), (c_stk0, c_stk0, c_stk0), smooth=False)
        _add_face_outward(bm, (rings[2][k], rings[2][kn], v_st), Vector((0.0, 0.0, 1.0)),
                          mat_foliage, uv_layer, col_layer,
                          ((0.2, 0.8), (0.8, 0.8), (0.5, 0.9)), (c_stk1, c_stk1, c_stk1), smooth=True)

    # 4 tightly-stacked overlapping lobster-claw boat bracts (4 * 8 = 32 tris -> cohesive graphic plume!)
    c_keel = safe_srgb_col(0.75, 0.59, 0.62)
    c_body = safe_srgb_col(0.93, 0.69, 0.77)
    c_lip  = safe_srgb_col(1.00, 0.94, 0.68)

    bract_specs = [
        # (z_frac, side_sign, length, depth, width, pitch_up)
        (0.24,  1.0, 0.240 * scale, 0.096 * scale, 0.082 * scale, 0.38),
        (0.46, -1.0, 0.222 * scale, 0.088 * scale, 0.074 * scale, 0.50),
        (0.67,  1.0, 0.198 * scale, 0.080 * scale, 0.066 * scale, 0.64),
        (0.86, -1.0, 0.168 * scale, 0.068 * scale, 0.056 * scale, 0.86),
    ]
    for bi, (zf, sgn, blen, bdep, bwid, pup) in enumerate(bract_specs):
        anchor = p1.lerp(p2, clamp01((zf - 0.18) / 0.72))
        yaw_jit = (hash1(seed + bi * 7.1, 3.3) - 0.5) * 0.14
        b_out = (d_xy * (sgn * math.cos(yaw_jit)) + s_xy * math.sin(yaw_jit)).normalized()
        b_side = Vector((-b_out.y, b_out.x, 0.0))
        b_dir = (b_out + Vector((0.0, 0.0, pup))).normalized()
        b_up = b_side.cross(b_dir).normalized()
        if b_up.z < 0.0:
            b_up = -b_up

        # Bold curved lobster-claw boat bract (6 verts, 8 smooth tris)
        v_a = bm.verts.new(anchor - b_dir * (blen * 0.18) - b_up * (bdep * 0.12))
        v_t = bm.verts.new(anchor + b_dir * blen + b_up * (bdep * 0.36))
        v_k = bm.verts.new(anchor + b_dir * (blen * 0.44) - b_up * (bdep * 0.68))
        v_l = bm.verts.new(anchor + b_dir * (blen * 0.50) - b_side * (bwid * 0.52) + b_up * (bdep * 0.34))
        v_r = bm.verts.new(anchor + b_dir * (blen * 0.50) + b_side * (bwid * 0.52) + b_up * (bdep * 0.34))
        v_c = bm.verts.new(anchor + b_dir * (blen * 0.46) + b_up * (bdep * 0.16))

        _add_face_outward(bm, (v_a, v_l, v_c), b_up, mat_flower, uv_layer, col_layer,
                          ((0.5, 0.12), (0.16, 0.52), (0.5, 0.50)), (c_body, c_lip, c_body), smooth=True)
        _add_face_outward(bm, (v_a, v_c, v_r), b_up, mat_flower, uv_layer, col_layer,
                          ((0.5, 0.12), (0.5, 0.50), (0.84, 0.52)), (c_body, c_body, c_lip), smooth=True)
        _add_face_outward(bm, (v_c, v_l, v_t), b_up, mat_flower, uv_layer, col_layer,
                          ((0.5, 0.50), (0.16, 0.52), (0.5, 0.92)), (c_body, c_lip, c_lip), smooth=True)
        _add_face_outward(bm, (v_c, v_t, v_r), b_up, mat_flower, uv_layer, col_layer,
                          ((0.5, 0.50), (0.5, 0.92), (0.84, 0.52)), (c_body, c_lip, c_lip), smooth=True)

        out_l = (-b_side * 0.72 - b_up * 0.68).normalized()
        out_r = (b_side * 0.72 - b_up * 0.68).normalized()
        _add_face_outward(bm, (v_a, v_k, v_l), out_l, mat_flower, uv_layer, col_layer,
                          ((0.5, 0.12), (0.5, 0.50), (0.16, 0.52)), (c_keel, c_keel, c_lip), smooth=True)
        _add_face_outward(bm, (v_a, v_r, v_k), out_r, mat_flower, uv_layer, col_layer,
                          ((0.5, 0.12), (0.84, 0.52), (0.5, 0.50)), (c_keel, c_lip, c_keel), smooth=True)
        _add_face_outward(bm, (v_k, v_t, v_l), out_l, mat_flower, uv_layer, col_layer,
                          ((0.5, 0.50), (0.5, 0.92), (0.16, 0.52)), (c_keel, c_lip, c_lip), smooth=True)
        _add_face_outward(bm, (v_k, v_r, v_t), out_r, mat_flower, uv_layer, col_layer,
                          ((0.5, 0.50), (0.84, 0.52), (0.5, 0.92)), (c_keel, c_lip, c_lip), smooth=True)

        if sharp_edges_out is not None:
            for va, vb in ((v_a, v_l), (v_l, v_t), (v_t, v_r), (v_r, v_a), (v_a, v_k), (v_k, v_t)):
                e = bm.edges.get((va, vb))
                if e is not None:
                    sharp_edges_out.append(e)


# ---------------------------------------------------------------------------
# Build pp_jungle_shrub_bloom
# ---------------------------------------------------------------------------


def build_jungle_shrub_bloom(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer, col_layer = _ensure_layers(bm)
    sharp_edges: list[bmesh.types.BMEdge] = []

    mat_bark = MAT_IDX["Bark_Jungle"]
    mat_fol = MAT_IDX["Foliage_Jungle"]
    mat_flw = MAT_IDX["Flower_Jungle_Terracotta"]

    z_max = 1.24
    bush_core = Vector((0.0, 0.0, 0.36))

    # ------------------------------------------------------------------
    # 1. 7 Terraced Smooth-Shaded Rainforest Foliage Cushions (~544 tris)
    #    Built FIRST so BVH ray-casting snaps every hibiscus bloom flush
    #    onto the exterior cushion surface (zero buried or floating blooms!).
    #    Wider, lower-slung terraced profile hugs the ground naturally.
    # ------------------------------------------------------------------
    # (center, radii, tone_bias, seed, tilt_dir, tilt_deg, n_rad, n_rings)
    cushion_specs = [
        # Hero asymmetric upper crown shelf (velvety 16-seg smooth outline)
        (Vector(( 0.06,  0.04, 0.72)), (0.48, 0.43, 0.32),  0.18, 101.0, Vector(( 0.7, -0.3, 0.0)),  6.0, 16, 4),
        # Mid-upper stepped shoulders
        (Vector((-0.34, -0.06, 0.52)), (0.42, 0.37, 0.27),  0.06, 137.0, Vector((-0.9, -0.3, 0.0)), 11.0, 12, 3),
        (Vector(( 0.38, -0.04, 0.49)), (0.40, 0.36, 0.26),  0.10, 173.0, Vector(( 0.9, -0.2, 0.0)), 12.0, 12, 3),
        # Low-slung wrapping rainforest flanks (hug down near Z = 0.08..0.12 m, hiding the root collar)
        (Vector((-0.02, -0.36, 0.31)), (0.42, 0.34, 0.24),  0.03, 211.0, Vector(( 0.0, -1.0, 0.0)), 12.0, 12, 3),
        (Vector((-0.48, -0.22, 0.26)), (0.34, 0.30, 0.22), -0.05, 251.0, Vector((-0.8, -0.6, 0.0)), 13.0, 12, 3),
        (Vector(( 0.48, -0.20, 0.27)), (0.34, 0.30, 0.22),  0.02, 293.0, Vector(( 0.8, -0.6, 0.0)), 13.0, 12, 3),
        (Vector((-0.04,  0.35, 0.38)), (0.44, 0.36, 0.27), -0.08, 331.0, Vector((-0.1,  1.0, 0.0)), 10.0, 12, 3),
    ]
    for cen, rads, tbias, sd, tdir, tdeg, nr, nrg in cushion_specs:
        add_smooth_shrub_cushion(
            bm, uv_layer, col_layer,
            center=cen, radii=rads, bush_core=bush_core, z_max=z_max,
            mat_idx=mat_fol, tone_bias=tbias, seed=sd,
            tilt_dir=tdir, tilt_rad=math.radians(tdeg),
            n_rad=nr, n_rings=nrg, underside_flat=0.60,
        )

    # Build BVH strictly on the sculpted foliage cushion shell so every hibiscus
    # sits cleanly ON the outer emerald foliage — never swallowed and never hovering!
    bvh_foliage = BVHTree.FromBMesh(bm)

    # ------------------------------------------------------------------
    # 2. Compact Buried Root-Collar & 5 Gnarled Woody Stems -> Z = -0.45 m
    #    Natural stem glimpses under the foliage on flat ground; 100% solid
    #    anchoring on 35-deg jungle hillsides.
    # ------------------------------------------------------------------
    add_buried_root_collar(
        bm, uv_layer, col_layer,
        rx_collar=0.30, ry_collar=0.27,
        rx_bot=0.24, ry_bot=0.21,
        z_top=0.16, z_bottom=ROOT_Z,
        sides=8, mat_idx=mat_bark, seed=41.0,
        sharp_edges_out=sharp_edges,
    )

    stem_specs = [
        ([Vector((-0.08, -0.07, ROOT_Z)), Vector((-0.15, -0.13, 0.02)), Vector((-0.34, -0.19, 0.18)), Vector((-0.44, -0.20, 0.32))], [0.044, 0.042, 0.032, 0.020]),
        ([Vector(( 0.09, -0.06, ROOT_Z)), Vector(( 0.16, -0.11, 0.02)), Vector(( 0.35, -0.16, 0.19)), Vector(( 0.45, -0.15, 0.33))], [0.044, 0.042, 0.032, 0.020]),
        ([Vector((-0.02, -0.09, ROOT_Z)), Vector((-0.03, -0.17, 0.02)), Vector((-0.05, -0.32, 0.16)), Vector((-0.04, -0.38, 0.28))], [0.042, 0.040, 0.030, 0.018]),
        ([Vector((-0.07,  0.08, ROOT_Z)), Vector((-0.13,  0.16, 0.03)), Vector((-0.24,  0.28, 0.21)), Vector((-0.28,  0.34, 0.36))], [0.042, 0.040, 0.030, 0.018]),
        ([Vector(( 0.08,  0.08, ROOT_Z)), Vector(( 0.15,  0.15, 0.03)), Vector(( 0.26,  0.26, 0.20)), Vector(( 0.31,  0.32, 0.35))], [0.042, 0.040, 0.030, 0.018]),
    ]
    for pts, rads in stem_specs:
        add_woody_stem(
            bm, uv_layer, col_layer,
            points=pts, radii=rads, sides=5, mat_idx=mat_bark,
            flatten_bottom_z=ROOT_Z, sharp_edges_out=sharp_edges,
        )

    # ------------------------------------------------------------------
    # 3. 8 Generous Broad Arching Tropical Understory Leaves (~384 tris)
    #    Sweeping philodendron / heliconia-style paddle blades that flare
    #    proudly past the cushions to give an unmistakable tropical silhouette.
    # ------------------------------------------------------------------
    # (origin, yaw_deg, length, rise, droop, max_width, tone_bias, roll_deg)
    leaf_specs = [
        (Vector((-0.16, -0.16, 0.16)), -124.0, 0.80, 0.42, 0.28, 0.38,  0.07,  11.0),  # Front-left sweeping hero blade
        (Vector(( 0.16, -0.16, 0.18)),  -52.0, 0.78, 0.42, 0.27, 0.36,  0.10, -12.0),  # Front-right sunlit blade
        (Vector((-0.26,  0.02, 0.22)),  172.0, 0.76, 0.40, 0.26, 0.35, -0.02,   9.0),  # West bold wing
        (Vector(( 0.26,  0.04, 0.22)),   10.0, 0.76, 0.41, 0.26, 0.35,  0.08, -10.0),  # East bold wing
        (Vector((-0.20,  0.18, 0.24)),  130.0, 0.74, 0.42, 0.26, 0.34, -0.06,  11.0),  # Back-left lush paddle
        (Vector(( 0.18,  0.20, 0.26)),   56.0, 0.74, 0.42, 0.26, 0.34, -0.04, -10.0),  # Back-right lush paddle
        (Vector(( 0.02, -0.10, 0.48)),  -86.0, 0.62, 0.36, 0.20, 0.28,  0.14,   7.0),  # Mid-front graceful upper flare
        (Vector(( 0.12,  0.08, 0.60)),   28.0, 0.58, 0.34, 0.18, 0.26,  0.16,  -8.0),  # Upper crown accent flare
    ]
    for li, (orig, yd, flen, frise, fdroop, fw, tb, rdeg) in enumerate(leaf_specs):
        add_broad_tropical_leaf(
            bm, uv_layer, col_layer,
            origin=orig, yaw=math.radians(yd), length=flen, rise=frise, droop=fdroop,
            max_width=fw, mat_idx=mat_fol, bush_core=bush_core, z_max=z_max,
            tone_bias=tb, seed=410.0 + li * 23.0, roll_rad=math.radians(rdeg),
            sharp_edges_out=sharp_edges,
        )

    # ------------------------------------------------------------------
    # 4. Restrained Terracotta (#D96B43) Tropical Blooms (NOT a flower carpet!)
    #    - 6 sculptural 5-petal hibiscus blossoms BVH-snapped flush onto
    #      sunlit cushion exteriors in 3 asymmetrical botanical clusters
    #      (positioned in clean pockets framed by, never clipped by, the leaves)
    #    - 2 chunky architectural heliconia ('lobster-claw') plumes
    # ------------------------------------------------------------------
    # (target_in_bush, outward_dir, radius_m, depth_m, seed)
    hibiscus_rays = [
        # Cluster A — Front-left sunlit shoulder (hero focal pair)
        (Vector((-0.30, -0.14, 0.54)), Vector((-0.56, -0.72, 0.42)), 0.128, 0.054, 601.0),
        (Vector((-0.44, -0.14, 0.36)), Vector((-0.86, -0.44, 0.28)), 0.106, 0.046, 619.0),
        # Cluster B — Front-right upper crown (sunlit accent pair, clear of front leaves)
        (Vector(( 0.26, -0.06, 0.66)), Vector(( 0.58, -0.54, 0.61)), 0.124, 0.052, 643.0),
        (Vector(( 0.10, -0.24, 0.46)), Vector(( 0.18, -0.82, 0.54)), 0.106, 0.046, 673.0),
        # Cluster C — Rear & opposite flank (balanced 360-deg read, clear of rear leaves)
        (Vector((-0.18,  0.24, 0.56)), Vector((-0.46,  0.70, 0.54)), 0.122, 0.050, 701.0),
        (Vector(( 0.26,  0.22, 0.50)), Vector(( 0.66,  0.58, 0.48)), 0.112, 0.048, 733.0),
    ]
    placed_hibiscus = 0
    for target, out_dir, rad, dep, sd in hibiscus_rays:
        d = out_dir.normalized()
        hit_loc, hit_norm, _fidx, _dist = bvh_foliage.ray_cast(target + d * 2.5, -d, 3.5)
        assert hit_loc is not None, f"Hibiscus ray {sd} missed foliage shell"
        axis = (hit_norm.normalized() * 0.62 + d * 0.38).normalized()
        pos = hit_loc + axis * 0.026
        add_hibiscus_bloom(
            bm, uv_layer, col_layer,
            center=pos, axis=axis, radius_m=rad, depth_m=dep,
            mat_flower=mat_flw, mat_foliage=mat_fol, seed=sd,
            sharp_edges_out=sharp_edges,
        )
        placed_hibiscus += 1
    assert placed_hibiscus == 6, f"expected 6 hibiscus blossoms, placed {placed_hibiscus}"

    # 2 Chunky tightly-stacked architectural heliconia lobster-claw plumes
    # Base sits just at the cushion exterior with stem anchored 0.24 m deep inside,
    # so all 4 overlapping terracotta boat-bracts read cleanly above the foliage!
    heliconia_specs = [
        # Hero plume rising proudly from the upper-left crown (crests Z ~ 1.28 m)
        (Vector((-0.16,  0.04, 0.90)), Vector(( 0.86, -0.50, 0.0)), 0.38, 1.02, 809.0),
        # Companion plume emerging cleanly on the outer right-rear shoulder (crests Z ~ 1.08 m)
        (Vector(( 0.46,  0.18, 0.72)), Vector((-0.55,  0.84, 0.0)), 0.36, 0.90, 853.0),
    ]
    for base_p, pdir, h_m, scl, sd in heliconia_specs:
        add_heliconia_plume(
            bm, uv_layer, col_layer,
            base=base_p, plane_dir=pdir, height_m=h_m, scale=scl,
            mat_flower=mat_flw, mat_foliage=mat_fol, seed=sd,
            sharp_edges_out=sharp_edges,
        )

    # Apply selective crisp edge splits while keeping curved cushions, stems & petals velvety smooth
    valid_sharp = list({e for e in sharp_edges if e is not None and e.is_valid})
    if valid_sharp:
        bmesh.ops.split_edges(bm, edges=valid_sharp)

    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY")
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
# glTF export + strict verification (winding, bounds, COLOR_0, textures)
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")

    bpy.ops.object.select_all(action="DESELECT")
    obj.hide_viewport = False
    obj.hide_render = False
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

    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        name_l = (img.get("name", "") + " " + old).lower()
        if "bark" in name_l:
            chosen = BARK_TEX_NAME
        elif "foliage" in name_l:
            chosen = FOLIAGE_TEX_NAME
        else:
            chosen = MATTE_TEX_NAME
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
        node.pop("matrix", None)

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
    q_id: dict[tuple[float, float, float], int] = {}
    v_to_q = []
    for p in positions:
        k = (round(p[0], 4), round(p[1], 4), round(p[2], 4))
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

    allowed_uris = {
        f"../textures/{BARK_TEX_NAME}",
        f"../textures/{FOLIAGE_TEX_NAME}",
        f"../textures/{MATTE_TEX_NAME}",
    }
    img_uris = [img.get("uri", "") for img in doc.get("images", [])]
    assert len(img_uris) == 3, f"expected 3 external textures, got {img_uris}"
    for uri in img_uris:
        assert uri in allowed_uris, f"bad image uri '{uri}'"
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
    total_verts = 0
    total_shells = 0
    total_inverted = 0
    c0_min = 1.0
    c0_max = 0.0
    out_ok = 0
    out_tot = 0
    surfaces = []

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "COLOR_0" in attrs, "missing COLOR_0"
        assert "COLOR_1" not in attrs, "unexpected COLOR_1"
        assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"

        positions = _read_accessor(doc, blob, attrs["POSITION"])
        normals = _read_accessor(doc, blob, attrs["NORMAL"])
        indices = _read_accessor(doc, blob, prim["indices"])
        colors = _read_accessor(doc, blob, attrs["COLOR_0"])
        total_verts += len(positions)

        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))
        for c in colors:
            c0_min = min(c0_min, min(c[:3]))
            c0_max = max(c0_max, max(c[:3]))
        for ti in range(0, len(indices), 3):
            pa = Vector(positions[indices[ti]])
            pb = Vector(positions[indices[ti + 1]])
            pc = Vector(positions[indices[ti + 2]])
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
        tris = len(indices) // 3
        total_tris += tris
        mat = doc["materials"][prim["material"]]
        surfaces.append(dict(material=mat["name"], triangles=tris))

    assert 900 <= total_tris <= 1800, f"triangle count {total_tris} outside bush budget 900..1800"
    assert c0_min >= 0.27, f"COLOR_0 linear min {c0_min:.4f} < 0.27"
    assert abs(mins[1] - ROOT_Z) <= 0.005, f"buried root min Y={mins[1]:.4f} != {ROOT_Z}"
    assert total_inverted == 0, f"found {total_inverted} inverted closed shells"
    assert out_ok == out_tot, f"outward normals mismatch {out_ok}/{out_tot}"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    return dict(
        id=ASSET_ID,
        triangles=total_tris,
        vertices=total_verts,
        shells=total_shells,
        inverted_shells=total_inverted,
        normals_ok=f"{out_ok}/{out_tot}",
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_max_m=[round(v, 3) for v in maxs],
        aabb_size_m=size,
        height_above_ground_m=round(maxs[1], 3),
        buried_depth_m=round(mins[1], 3),
        footprint_radius_m=round(max_r, 3),
        c0_linear_min=round(c0_min, 4),
        c0_linear_max=round(c0_max, 4),
        material_count=len(doc["materials"]),
        surfaces=surfaces,
        textures=sorted(set(img_uris)),
    )


# ---------------------------------------------------------------------------
# Previews:
#   1. pp_jungle_shrub_bloom_turntable.png (3 angles + scale post + 35-deg slope)
#   2. pp_jungle_shrub_bloom_closeup.png   (rider's-eye close-up of blooms & leaves)
# ---------------------------------------------------------------------------


def _make_preview_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    if alpha < 0.99 and hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    return mat


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam.location = loc
    forward = (target - loc).normalized()
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def _setup_lighting_and_world(scene: bpy.types.Scene) -> list[bpy.types.Object]:
    created = []
    world = scene.world or bpy.data.worlds.new("JungleShrubPreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.58, 0.76, 0.75, 1.0)
        bg.inputs[1].default_value = 0.80

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 3.0
    sun.data.color = (1.0, 0.96, 0.86)
    sun.rotation_euler = (math.radians(46.0), math.radians(10.0), math.radians(-30.0))
    created.append(sun)

    bpy.ops.object.light_add(type="AREA", location=(4.0, -9.0, 4.2))
    fill = bpy.context.active_object
    fill.data.energy = 140.0
    fill.data.size = 7.0
    fill.data.color = (0.82, 0.94, 0.95)
    fill.rotation_euler = (math.radians(66.0), 0.0, math.radians(24.0))
    created.append(fill)
    return created


def _render_scene(scene: bpy.types.Scene, out_path: str, rx: int, ry: int) -> None:
    scene.render.resolution_x = rx
    scene.render.resolution_y = ry
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    bpy.context.view_layer.update()

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 36
                scene.cycles.use_denoising = True
            bpy.ops.render.render(write_still=True)
            print(f"wrote {out_path} ({eng})")
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"all render engines failed for {out_path}")


def _add_scale_post(loc_x: float, loc_y: float) -> list[bpy.types.Object]:
    """1.0 m warm-orange + 0.8 m cream = 1.8 m cyclist reference post."""
    m_low = _make_preview_mat("_prev_1m", (0.90, 0.36, 0.12, 1.0))
    m_hi = _make_preview_mat("_prev_18m", (0.92, 0.90, 0.84, 1.0))
    m_band = _make_preview_mat("_prev_band", (0.14, 0.18, 0.24, 1.0))
    objs = []
    for rad, dep, zc, mat in (
        (0.055, 1.00, 0.50, m_low),
        (0.060, 0.03, 1.00, m_band),
        (0.052, 0.80, 1.40, m_hi),
    ):
        bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=rad, depth=dep, location=(loc_x, loc_y, zc))
        o = bpy.context.active_object
        o.data.materials.append(mat)
        objs.append(o)
    return objs


def render_previews(src: bpy.types.Object) -> tuple[str, str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    src.hide_render = True
    scene = bpy.context.scene

    laterite_mat = _make_preview_mat("_prev_laterite", (0.54, 0.38, 0.27, 1.0))
    loam_mat = _make_preview_mat("_prev_loam", (0.25, 0.39, 0.25, 1.0))
    slope_mat = _make_preview_mat("_prev_slope35", (0.36, 0.44, 0.30, 1.0), alpha=0.45)
    datum_mat = _make_preview_mat("_prev_datum", (0.95, 0.97, 1.0, 1.0))

    # 1. Turntable + 35-degree slope grounding test
    created = _setup_lighting_and_world(scene)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-1.4, 0.0, -0.60))
    ground = bpy.context.active_object
    ground.scale = (7.4, 4.6, 1.20)
    ground.data.materials.append(laterite_mat)
    created.append(ground)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-1.4, 1.35, 0.005))
    strip = bpy.context.active_object
    strip.scale = (7.4, 1.9, 0.01)
    strip.data.materials.append(loam_mat)
    created.append(strip)

    created.extend(_add_scale_post(-4.65, 0.0))

    for idx, (px, deg) in enumerate(((-3.20, 0.0), (-1.15, 120.0), (0.90, 240.0))):
        dup = src.copy()
        dup.data = src.data
        dup.name = f"_prev_turn_{idx}"
        dup.location = (px, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    slope_x = 3.35
    dup_slp = src.copy()
    dup_slp.data = src.data
    dup_slp.name = "_prev_slope_shrub"
    dup_slp.location = (slope_x, 0.0, 0.0)
    dup_slp.rotation_euler = (0.0, 0.0, math.radians(24.0))
    dup_slp.hide_render = False
    bpy.context.collection.objects.link(dup_slp)
    created.append(dup_slp)

    ang35 = math.radians(35.0)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(slope_x, 0.0, 0.0))
    slp = bpy.context.active_object
    slp.scale = (2.35, 1.90, 0.06)
    slp.rotation_euler = (0.0, ang35, 0.0)
    slp.location = (slope_x - 0.03 * math.sin(ang35), 0.0, -0.03 * math.cos(ang35))
    slp.data.materials.append(slope_mat)
    created.append(slp)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(slope_x, -1.05, 0.0))
    dline = bpy.context.active_object
    dline.scale = (2.20, 0.02, 0.02)
    dline.data.materials.append(datum_mat)
    created.append(dline)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 10.8
    cam.data.clip_end = 100.0
    _aim_camera(cam, Vector((-0.25, -14.0, 3.25)), Vector((-0.25, 0.0, 0.42)))
    scene.camera = cam
    created.append(cam)

    turn_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_turntable.png")
    _render_scene(scene, turn_path, 1800, 680)

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)

    # 2. Close-up rider's-eye 3/4 view (front hero + rear-side 3/4)
    created2 = _setup_lighting_and_world(scene)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, -0.50))
    ground2 = bpy.context.active_object
    ground2.scale = (10.0, 8.0, 1.00)
    ground2.data.materials.append(laterite_mat)
    created2.append(ground2)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 1.8, 0.004))
    strip2 = bpy.context.active_object
    strip2.scale = (10.0, 4.4, 0.008)
    strip2.data.materials.append(loam_mat)
    created2.append(strip2)

    for idx, (px, deg) in enumerate(((-1.05, -8.0), (1.05, 168.0))):
        dup = src.copy()
        dup.data = src.data
        dup.name = f"_prev_close_{idx}"
        dup.location = (px, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created2.append(dup)

    bpy.ops.object.camera_add()
    cam2 = bpy.context.active_object
    cam2.data.type = "PERSP"
    cam2.data.lens = 48.0
    cam2.data.clip_end = 100.0
    _aim_camera(cam2, Vector((0.0, -4.95, 1.72)), Vector((0.0, 0.0, 0.50)))
    scene.camera = cam2
    created2.append(cam2)

    close_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_closeup.png")
    _render_scene(scene, close_path, 1440, 820)

    for o in created2:
        bpy.data.objects.remove(o, do_unlink=True)
    src.hide_render = False
    return turn_path, close_path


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
        MATTE_TEX_NAME: os.path.join(TEX_DIR, MATTE_TEX_NAME),
    }
    mats = [
        make_textured_material(name, tex_paths[tname], tint)
        for name, tname, tint in MATERIAL_SPECS
    ]

    obj = build_jungle_shrub_bloom(mats)
    gltf_path = export_gltf(obj)
    info = verify_gltf(gltf_path)
    turn_path, close_path = render_previews(obj)

    print(
        f"VERIFIED {ASSET_ID}: tris={info['triangles']} verts={info['vertices']} "
        f"shells={info['shells']} inverted={info['inverted_shells']} "
        f"normals={info['normals_ok']} mats={info['material_count']} "
        f"surfaces={info['surfaces']} textures={info['textures']} "
        f"aabb_min={info['aabb_min_m']} aabb_max={info['aabb_max_m']} "
        f"aabb_size={info['aabb_size_m']} height_above_ground={info['height_above_ground_m']}m "
        f"buried_depth={info['buried_depth_m']}m footprint_r={info['footprint_radius_m']}m "
        f"c0_lin=[{info['c0_linear_min']}..{info['c0_linear_max']}]"
    )
    print(f"PREVIEWS: {turn_path} | {close_path}")
    print("PP_JUNGLE_SHRUB_BLOOM_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
