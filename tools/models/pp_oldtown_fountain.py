# SPDX-License-Identifier: CC0-1.0
"""Grand octagonal Market Square fountain (`pp_oldtown_fountain`) for Millbrook Old Town.

Hero civic Marktbrunnen centerpiece for Millbrook Crossing's Market Square
(`docs/courses/millbrook-old-town.md` section 5), matching the alpine-Burgundian
market town palette (`docs/art-direction.md`, `docs/blender-assets.md`):
- Centered on origin (0, 0), strictly within X, Z = ±2.60 m (5.16 x 5.16 m steps,
  4.40 m carved granite basin across), height 5.40 m above glTF Y = 0.0, buried
  octagonal masonry footing down to glTF Y = -1.20 m (`origin_at_base: false`).
- Primary front facade faces Blender `-Y` -> glTF `+Z`, detailed cleanly from
  all 360 degrees.
- Two chamfered dark-stone octagonal steps, carved octagonal granite basin with
  corner pilasters, forged-iron tension clamps, recessed relief panels, four
  cardinal aged-bronze heraldic shields (crowned on the `-Y` front), concentric
  rippled turquoise-blue opaque water surface with four splash foam rings,
  fluted 16-lobe granite column with four forged-iron & bronze spouts + scroll
  brackets, four primary opaque parabolic water-arc jets, flared capital with
  iron braces, wide gadrooned upper catch bowl with upper water arcs, and an
  aged-bronze urn, scroll volutes, and civic heraldic finial crest.
- 5 opaque matte PBR materials reusing shared read-only textures:
  `CarvedGranite` (`mat_alpine_plaster.png`), `DarkStoneSteps` (`mat_alpine_stone.png`),
  `FountainWater` (flat luminous aqua-turquoise), `ForgedIron` (`mat_forged_iron.png`),
  `AgedBronze` (flat warm antique patinated bronze).
- Strictly outward-wound closed manifold shells, smooth shading + 46 deg EDGE_SPLIT,
  linear `COLOR_0 >= 0.27`, zero `COLOR_1`, opaque matte PBR (`roughness = 0.96`,
  `metallic = 0.0`, `specularFactor = 0.0`, `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_oldtown_fountain.py"
"""

from __future__ import annotations

import json
import math
import os
import sys
from collections import defaultdict

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
TARGET_DIR = os.path.join(ROOT, "target")

ASSET_ID = "pp_oldtown_fountain"
FOOT_Z0 = -1.20
HEIGHT_TOP = 5.40
OCT_OFFSET = math.pi / 8.0  # 22.5 deg -> flat sides face +/-X and +/-Y
COS_OCT = math.cos(OCT_OFFSET)

SHARED_TEXTURES = {
    "granite": "mat_alpine_plaster.png",
    "steps": "mat_alpine_stone.png",
    "iron": "mat_forged_iron.png",
}

MAT_GRANITE = 0
MAT_STEPS = 1
MAT_WATER = 2
MAT_IRON = 3
MAT_BRONZE = 4

# Exact 5 materials from docs/courses/millbrook-old-town.md section 5
MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("CarvedGranite", "granite", None),
    ("DarkStoneSteps", "steps", None),
    ("FountainWater", None, 0x96E5F0),
    ("ForgedIron", "iron", None),
    ("AgedBronze", None, 0xB48E48),
]


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def safe_vcol(r: float, g: float, b: float) -> tuple[float, float, float, float]:
    """Clamp sRGB vertex color >= 0.58 so linear COLOR_0 stays >= 0.30 (>= 0.27)."""
    return (
        max(0.58, min(1.0, r)),
        max(0.58, min(1.0, g)),
        max(0.58, min(1.0, b)),
        1.0,
    )


def col_granite(v: float) -> tuple[float, float, float, float]:
    """Cool dressed alpine granite tint over plaster mineral texture (#959FA8 range)."""
    t = clamp01(v)
    return safe_vcol(lerp(0.61, 0.79, t), lerp(0.65, 0.83, t), lerp(0.71, 0.88, t))


def col_steps(v: float) -> tuple[float, float, float, float]:
    """Dark cool slate-granite kerb tint over alpine ashlar stone."""
    t = clamp01(v)
    return safe_vcol(lerp(0.64, 0.81, t), lerp(0.67, 0.84, t), lerp(0.72, 0.89, t))


def col_water(foam: float) -> tuple[float, float, float, float]:
    """Blend from deep luminous turquoise (0.0) to bright aqua foam (1.0)."""
    t = clamp01(foam)
    return safe_vcol(lerp(0.58, 0.98, t), lerp(0.74, 0.99, t), lerp(0.80, 1.00, t))


def col_iron(v: float) -> tuple[float, float, float, float]:
    """Forged iron kept >= 0.18 sRGB final luminance."""
    t = clamp01(v)
    return safe_vcol(lerp(0.80, 0.98, t), lerp(0.83, 0.99, t), lerp(0.88, 1.00, t))


def col_bronze(v: float) -> tuple[float, float, float, float]:
    """Aged bronze: patinated olive-bronze in shadows, warm antique bronze on crests."""
    t = clamp01(v)
    return safe_vcol(lerp(0.64, 0.98, t), lerp(0.75, 0.95, t), lerp(0.73, 0.87, t))


def load_shared_textures() -> dict[str, str]:
    out: dict[str, str] = {}
    for k, fname in SHARED_TEXTURES.items():
        p = os.path.join(TEX_DIR, fname)
        if not os.path.isfile(p):
            raise FileNotFoundError(f"Missing shared texture: {p}")
        out[k] = p
    return out


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    img_cache: dict[str, bpy.types.Image] = {}
    for name, tex_key, flat_hex in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=name)
        mat.use_backface_culling = True
        nt = mat.node_tree
        nt.nodes.clear()

        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Col"

        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0

        if tex_key is not None:
            tex_n = nt.nodes.new("ShaderNodeTexImage")
            p = tex_paths[tex_key]
            if p not in img_cache:
                img = bpy.data.images.load(p, check_existing=True)
                img.colorspace_settings.name = "sRGB"
                img_cache[p] = img
            tex_n.image = img_cache[p]
            nt.links.new(tex_n.outputs["Color"], mix.inputs["A"])
        else:
            rgb = nt.nodes.new("ShaderNodeRGB")
            rgb.outputs["Color"].default_value = hex_lin_rgba(flat_hex or 0xCCCCCC)
            nt.links.new(rgb.outputs["Color"], mix.inputs["A"])

        nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# Strictly outward-wound closed manifold geometry helpers
# ---------------------------------------------------------------------------


def _box_uv(p: Vector, n: Vector, scale: float = 0.42) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ax >= ay:
        return (p.y * scale, p.z * scale)
    return (p.x * scale, p.z * scale)


def _cyl_uv(p: Vector, scale_u: float = 0.45, scale_v: float = 0.45) -> tuple[float, float]:
    ang = math.atan2(p.y, p.x)
    r = math.hypot(p.x, p.y)
    return (ang * max(r, 0.25) * scale_u, p.z * scale_v)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: list[bmesh.types.BMVert],
    expected_out: Vector,
    mat_idx: int,
    colors: list[tuple[float, float, float, float]],
    uv_scale: float = 0.42,
    explicit_uvs: list[tuple[float, float]] | None = None,
) -> bmesh.types.BMFace | None:
    if len(verts) < 3:
        return None
    p0, p1, p2 = verts[0].co, verts[1].co, verts[2].co
    n = (p1 - p0).cross(p2 - p0)
    if n.length_squared < 1e-12:
        return None
    if n.dot(expected_out) < 0.0:
        verts = list(reversed(verts))
        colors = list(reversed(colors))
        if explicit_uvs is not None:
            explicit_uvs = list(reversed(explicit_uvs))
        n = -n
    n = n.normalized()
    try:
        f = bm.faces.new(verts)
    except ValueError:
        return None
    f.material_index = mat_idx
    f.smooth = True
    for i, loop in enumerate(f.loops):
        loop[uv_layer].uv = (
            explicit_uvs[i] if explicit_uvs is not None else _box_uv(loop.vert.co, n, uv_scale)
        )
        loop[col_layer] = colors[i]
    return f


def add_lathe_solid(
    bm: bmesh.types.BMesh,
    uv,
    col,
    profile: list[tuple[float, float, tuple[float, float, float, float]]],
    n_sides: int,
    angle_offset: float,
    mat_idx: int,
    r_mod=None,
    c_mod=None,
    uv_scale: float = 0.42,
    cap_bottom: bool = True,
    cap_top: bool = True,
) -> None:
    """Closed manifold revolved solid from ascending (r, z, color) profile."""
    rings: list[list[bmesh.types.BMVert]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []
    for r_base, z, c_base in profile:
        ring = []
        cols = []
        for i in range(n_sides):
            ang = angle_offset + (i / n_sides) * math.tau
            r = r_mod(r_base, i, n_sides, z) if r_mod is not None else r_base
            c = c_mod(c_base, i, n_sides, z) if c_mod is not None else c_base
            ring.append(bm.verts.new(Vector((r * math.cos(ang), r * math.sin(ang), z))))
            cols.append(c)
        rings.append(ring)
        ring_cols.append(cols)

    # Side quads
    for k in range(len(profile) - 1):
        r0, z0, _ = profile[k]
        r1, z1, _ = profile[k + 1]
        dr = r1 - r0
        dz = z1 - z0
        for i in range(n_sides):
            j = (i + 1) % n_sides
            ang_m = angle_offset + ((i + 0.5) / n_sides) * math.tau
            rad = Vector((math.cos(ang_m), math.sin(ang_m), 0.0))
            out_n = rad * dz + Vector((0.0, 0.0, -dr))
            if out_n.length_squared < 1e-10:
                out_n = rad
            v_quad = [rings[k][i], rings[k][j], rings[k + 1][j], rings[k + 1][i]]
            c_quad = [ring_cols[k][i], ring_cols[k][j], ring_cols[k + 1][j], ring_cols[k + 1][i]]
            add_face(bm, uv, col, v_quad, out_n, mat_idx, c_quad, uv_scale)

    if cap_bottom and profile[0][0] > 1e-4:
        c_bot = bm.verts.new(Vector((0.0, 0.0, profile[0][1])))
        for i in range(n_sides):
            j = (i + 1) % n_sides
            add_face(
                bm, uv, col,
                [rings[0][j], rings[0][i], c_bot],
                Vector((0.0, 0.0, -1.0)),
                mat_idx,
                [ring_cols[0][j], ring_cols[0][i], profile[0][2]],
                uv_scale,
            )
    if cap_top and profile[-1][0] > 1e-4:
        c_top = bm.verts.new(Vector((0.0, 0.0, profile[-1][1])))
        for i in range(n_sides):
            j = (i + 1) % n_sides
            add_face(
                bm, uv, col,
                [rings[-1][i], rings[-1][j], c_top],
                Vector((0.0, 0.0, 1.0)),
                mat_idx,
                [ring_cols[-1][i], ring_cols[-1][j], profile[-1][2]],
                uv_scale,
            )


def add_lathe_ring(
    bm: bmesh.types.BMesh,
    uv,
    col,
    loop_rzc: list[tuple[float, float, tuple[float, float, float, float]]],
    n_sides: int,
    angle_offset: float,
    mat_idx: int,
    r_mod=None,
    uv_scale: float = 0.42,
) -> None:
    """Closed manifold hollow revolved torus/basin from a CCW (r, z, color) loop.

    Loop must be CCW in (r, z) so (dz, -dr) points outward from the solid wall:
    outer wall ascending -> top coping inward -> inner wall descending -> bottom outward.
    """
    m = len(loop_rzc)
    # Check signed 2D area in (r, z) and ensure CCW (> 0)
    area2 = 0.0
    for k in range(m):
        r0, z0, _ = loop_rzc[k]
        r1, z1, _ = loop_rzc[(k + 1) % m]
        area2 += r0 * z1 - r1 * z0
    if area2 < 0.0:
        loop_rzc = list(reversed(loop_rzc))

    rings: list[list[bmesh.types.BMVert]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []
    for r_base, z, c_base in loop_rzc:
        ring = []
        cols = []
        for i in range(n_sides):
            ang = angle_offset + (i / n_sides) * math.tau
            r = r_mod(r_base, i, n_sides, z) if r_mod is not None else r_base
            ring.append(bm.verts.new(Vector((r * math.cos(ang), r * math.sin(ang), z))))
            cols.append(c_base)
        rings.append(ring)
        ring_cols.append(cols)

    for k in range(m):
        kn = (k + 1) % m
        r0, z0, _ = loop_rzc[k]
        r1, z1, _ = loop_rzc[kn]
        dr = r1 - r0
        dz = z1 - z0
        for i in range(n_sides):
            j = (i + 1) % n_sides
            ang_m = angle_offset + ((i + 0.5) / n_sides) * math.tau
            rad = Vector((math.cos(ang_m), math.sin(ang_m), 0.0))
            out_n = rad * dz + Vector((0.0, 0.0, -dr))
            if out_n.length_squared < 1e-10:
                continue
            v_quad = [rings[k][i], rings[k][j], rings[kn][j], rings[kn][i]]
            c_quad = [ring_cols[k][i], ring_cols[k][j], ring_cols[kn][j], ring_cols[kn][i]]
            add_face(bm, uv, col, v_quad, out_n, mat_idx, c_quad, uv_scale)


def add_swept_tube(
    bm: bmesh.types.BMesh,
    uv,
    col,
    points: list[Vector],
    radii: list[float],
    colors: list[tuple[float, float, float, float]],
    n_sides: int,
    mat_idx: int,
    uv_scale: float = 0.65,
    cap_start: bool = True,
    cap_end: bool = True,
) -> None:
    """Closed manifold tube swept along a 3D polyline using parallel-transport frames."""
    m = len(points)
    assert m >= 2 and len(radii) == m and len(colors) == m

    # Tangents
    tangents: list[Vector] = []
    for k in range(m):
        if k == 0:
            t = (points[1] - points[0]).normalized()
        elif k == m - 1:
            t = (points[-1] - points[-2]).normalized()
        else:
            t = (points[k + 1] - points[k - 1]).normalized()
        tangents.append(t)

    # Parallel-transport orthonormal frames
    t0 = tangents[0]
    ref = Vector((0.0, 0.0, 1.0)) if abs(t0.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    u_vec = ref.cross(t0).normalized()
    v_vec = t0.cross(u_vec).normalized()
    frames = [(u_vec, v_vec)]
    for k in range(1, m):
        tk = tangents[k]
        u_prev = frames[-1][0]
        u_new = u_prev - tk * u_prev.dot(tk)
        if u_new.length < 1e-6:
            r2 = Vector((0.0, 0.0, 1.0)) if abs(tk.z) < 0.9 else Vector((1.0, 0.0, 0.0))
            u_new = r2.cross(tk)
        u_new.normalize()
        v_new = tk.cross(u_new).normalized()
        frames.append((u_new, v_new))

    rings: list[list[bmesh.types.BMVert]] = []
    for k in range(m):
        p = points[k]
        r = radii[k]
        u_k, v_k = frames[k]
        ring = []
        for i in range(n_sides):
            ang = (i / n_sides) * math.tau
            pos = p + u_k * (math.cos(ang) * r) + v_k * (math.sin(ang) * r)
            ring.append(bm.verts.new(pos))
        rings.append(ring)

    for k in range(m - 1):
        u_m = (frames[k][0] + frames[k + 1][0]).normalized()
        v_m = (frames[k][1] + frames[k + 1][1]).normalized()
        for i in range(n_sides):
            j = (i + 1) % n_sides
            am = ((i + 0.5) / n_sides) * math.tau
            out_n = u_m * math.cos(am) + v_m * math.sin(am)
            q = [rings[k][i], rings[k][j], rings[k + 1][j], rings[k + 1][i]]
            add_face(
                bm, uv, col, q, out_n, mat_idx,
                [colors[k], colors[k], colors[k + 1], colors[k + 1]],
                uv_scale,
            )

    if cap_start:
        c0 = bm.verts.new(points[0])
        for i in range(n_sides):
            j = (i + 1) % n_sides
            add_face(
                bm, uv, col,
                [rings[0][j], rings[0][i], c0],
                -tangents[0], mat_idx,
                [colors[0], colors[0], colors[0]],
                uv_scale,
            )
    if cap_end:
        c1 = bm.verts.new(points[-1])
        for i in range(n_sides):
            j = (i + 1) % n_sides
            add_face(
                bm, uv, col,
                [rings[-1][i], rings[-1][j], c1],
                tangents[-1], mat_idx,
                [colors[-1], colors[-1], colors[-1]],
                uv_scale,
            )


def add_radial_box(
    bm: bmesh.types.BMesh,
    uv,
    col,
    angle: float,
    r0: float,
    r1: float,
    half_w: float,
    z0: float,
    z1: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
    uv_scale: float = 0.45,
) -> None:
    """Closed manifold box oriented radially at azimuth `angle`."""
    rad = Vector((math.cos(angle), math.sin(angle), 0.0))
    tan = Vector((-math.sin(angle), math.cos(angle), 0.0))
    up = Vector((0.0, 0.0, 1.0))
    pts = [
        rad * r0 - tan * half_w + up * z0,
        rad * r1 - tan * half_w + up * z0,
        rad * r1 + tan * half_w + up * z0,
        rad * r0 + tan * half_w + up * z0,
        rad * r0 - tan * half_w + up * z1,
        rad * r1 - tan * half_w + up * z1,
        rad * r1 + tan * half_w + up * z1,
        rad * r0 + tan * half_w + up * z1,
    ]
    vs = [bm.verts.new(p) for p in pts]
    cs = [c_bot] * 4 + [c_top] * 4
    ctr = sum(pts, Vector((0, 0, 0))) / 8.0
    for idxs in (
        [0, 3, 2, 1],
        [4, 5, 6, 7],
        [0, 1, 5, 4],
        [1, 2, 6, 5],
        [2, 3, 7, 6],
        [3, 0, 4, 7],
    ):
        fc = sum((pts[i] for i in idxs), Vector((0, 0, 0))) / 4.0
        add_face(bm, uv, col, [vs[i] for i in idxs], fc - ctr, mat_idx, [cs[i] for i in idxs], uv_scale)


def add_radial_plaque(
    bm: bmesh.types.BMesh,
    uv,
    col,
    angle: float,
    r_base: float,
    r_face: float,
    half_w: float,
    z0: float,
    z1: float,
    bevel: float,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
    uv_scale: float = 0.48,
) -> None:
    """Closed manifold chamfered relief plaque mounted on a radial face."""
    rad = Vector((math.cos(angle), math.sin(angle), 0.0))
    tan = Vector((-math.sin(angle), math.cos(angle), 0.0))
    up = Vector((0.0, 0.0, 1.0))

    b_pts = [
        rad * r_base - tan * half_w + up * z0,
        rad * r_base + tan * half_w + up * z0,
        rad * r_base + tan * half_w + up * z1,
        rad * r_base - tan * half_w + up * z1,
    ]
    f_pts = [
        rad * r_face - tan * (half_w - bevel) + up * (z0 + bevel),
        rad * r_face + tan * (half_w - bevel) + up * (z0 + bevel),
        rad * r_face + tan * (half_w - bevel) + up * (z1 - bevel),
        rad * r_face - tan * (half_w - bevel) + up * (z1 - bevel),
    ]
    vb = [bm.verts.new(p) for p in b_pts]
    vf = [bm.verts.new(p) for p in f_pts]
    cb = [c_bot, c_bot, c_top, c_top]
    ctr = sum(b_pts + f_pts, Vector((0, 0, 0))) / 8.0

    add_face(bm, uv, col, [vb[3], vb[2], vb[1], vb[0]], -rad, mat_idx, [cb[3], cb[2], cb[1], cb[0]], uv_scale)
    add_face(bm, uv, col, [vf[0], vf[1], vf[2], vf[3]], rad, mat_idx, cb, uv_scale)
    for i in range(4):
        j = (i + 1) % 4
        q = [vb[i], vb[j], vf[j], vf[i]]
        fc = (q[0].co + q[1].co + q[2].co + q[3].co) * 0.25
        add_face(bm, uv, col, q, fc - ctr, mat_idx, [cb[i], cb[j], cb[j], cb[i]], uv_scale)


def add_radial_shield(
    bm: bmesh.types.BMesh,
    uv,
    col,
    angle: float,
    r_base: float,
    r_face: float,
    r_boss: float,
    zc: float,
    half_w: float,
    half_h: float,
    mat_idx: int,
    c_edge: tuple[float, float, float, float],
    c_boss: tuple[float, float, float, float],
    uv_scale: float = 0.65,
) -> None:
    """Sculpted faceted heater shield mounted on a radial face at azimuth `angle`."""
    rad = Vector((math.cos(angle), math.sin(angle), 0.0))
    tan = Vector((-math.sin(angle), math.cos(angle), 0.0))
    up = Vector((0.0, 0.0, 1.0))

    # 6-point crisp heraldic heater shield outline in (t, z_off)
    outline = [
        (-half_w, half_h),
        (half_w, half_h),
        (half_w * 0.94, 0.02 * half_h),
        (half_w * 0.48, -half_h * 0.64),
        (0.0, -half_h),
        (-half_w * 0.48, -half_h * 0.64),
        (-half_w * 0.94, 0.02 * half_h),
    ]
    n = len(outline)
    v_back = [bm.verts.new(rad * r_base + tan * t + up * (zc + z)) for t, z in outline]
    v_front = [bm.verts.new(rad * r_face + tan * t + up * (zc + z)) for t, z in outline]
    v_back_c = bm.verts.new(rad * r_base + up * zc)
    v_boss_c = bm.verts.new(rad * r_boss + up * (zc + half_h * 0.08))

    # Back cap (facing -rad)
    for i in range(n):
        j = (i + 1) % n
        add_face(bm, uv, col, [v_back[j], v_back[i], v_back_c], -rad, mat_idx, [c_edge, c_edge, c_edge], uv_scale)
    # Chamfered perimeter rim
    for i in range(n):
        j = (i + 1) % n
        tm = 0.5 * (outline[i][0] + outline[j][0])
        zm = 0.5 * (outline[i][1] + outline[j][1])
        out_n = (tan * tm + up * zm).normalized()
        add_face(
            bm, uv, col,
            [v_back[i], v_back[j], v_front[j], v_front[i]],
            out_n, mat_idx,
            [c_edge, c_edge, c_edge, c_edge],
            uv_scale,
        )
    # Raised faceted front faces meeting at central boss
    for i in range(n):
        j = (i + 1) % n
        add_face(
            bm, uv, col,
            [v_front[i], v_front[j], v_boss_c],
            rad, mat_idx,
            [c_edge, c_edge, c_boss],
            uv_scale,
        )


def add_radial_rosette(
    bm: bmesh.types.BMesh,
    uv,
    col,
    angle: float,
    r_base: float,
    r_tip: float,
    zc: float,
    radius: float,
    n_sides: int,
    mat_idx: int,
    c_rim: tuple[float, float, float, float],
    c_tip: tuple[float, float, float, float],
) -> None:
    """Closed radial medallion/rosette boss mounted at azimuth `angle`."""
    rad = Vector((math.cos(angle), math.sin(angle), 0.0))
    tan = Vector((-math.sin(angle), math.cos(angle), 0.0))
    up = Vector((0.0, 0.0, 1.0))

    r_mid = lerp(r_base, r_tip, 0.58)
    v_b = []
    v_m = []
    for i in range(n_sides):
        a = (i / n_sides) * math.tau
        ca, sa = math.cos(a), math.sin(a)
        v_b.append(bm.verts.new(rad * r_base + tan * (ca * radius) + up * (zc + sa * radius)))
        v_m.append(bm.verts.new(rad * r_mid + tan * (ca * radius * 0.78) + up * (zc + sa * radius * 0.78)))
    vc_b = bm.verts.new(rad * r_base + up * zc)
    vc_t = bm.verts.new(rad * r_tip + up * zc)

    for i in range(n_sides):
        j = (i + 1) % n_sides
        am = ((i + 0.5) / n_sides) * math.tau
        side_n = (tan * math.cos(am) + up * math.sin(am) + rad * 0.4).normalized()
        add_face(bm, uv, col, [v_b[j], v_b[i], vc_b], -rad, mat_idx, [c_rim, c_rim, c_rim], 0.8)
        add_face(bm, uv, col, [v_b[i], v_b[j], v_m[j], v_m[i]], side_n, mat_idx, [c_rim, c_rim, c_tip, c_tip], 0.8)
        add_face(bm, uv, col, [v_m[i], v_m[j], vc_t], rad, mat_idx, [c_tip, c_tip, c_tip], 0.8)


def add_water_ring(
    bm: bmesh.types.BMesh,
    uv,
    col,
    center: Vector,
    r_major: float,
    r_minor: float,
    z_squash: float,
    n_seg: int,
    n_tube: int,
    mat_idx: int,
    c_bot: tuple[float, float, float, float],
    c_top: tuple[float, float, float, float],
) -> None:
    """Closed manifold frothy splash ring torus resting in the basin water."""
    rings: list[list[bmesh.types.BMVert]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []
    for i in range(n_seg):
        a = (i / n_seg) * math.tau
        rad = Vector((math.cos(a), math.sin(a), 0.0))
        ring = []
        cols = []
        for j in range(n_tube):
            b = (j / n_tube) * math.tau
            cb, sb = math.cos(b), math.sin(b)
            pos = center + rad * (r_major + cb * r_minor) + Vector((0.0, 0.0, sb * r_minor * z_squash))
            ring.append(bm.verts.new(pos))
            t = 0.5 * (sb + 1.0)
            cols.append(tuple(lerp(c_bot[k], c_top[k], t) for k in range(4)))
        rings.append(ring)
        ring_cols.append(cols)

    for i in range(n_seg):
        inext = (i + 1) % n_seg
        a_mid = ((i + 0.5) / n_seg) * math.tau
        rad_mid = Vector((math.cos(a_mid), math.sin(a_mid), 0.0))
        for j in range(n_tube):
            jnext = (j + 1) % n_tube
            b_mid = ((j + 0.5) / n_tube) * math.tau
            out_n = rad_mid * math.cos(b_mid) + Vector((0.0, 0.0, math.sin(b_mid) / max(z_squash, 0.1)))
            q = [rings[i][j], rings[inext][j], rings[inext][jnext], rings[i][jnext]]
            add_face(
                bm, uv, col, q, out_n, mat_idx,
                [ring_cols[i][j], ring_cols[inext][j], ring_cols[inext][jnext], ring_cols[i][jnext]],
                0.8,
            )


# ---------------------------------------------------------------------------
# Main Fountain Builder (`pp_oldtown_fountain`)
# ---------------------------------------------------------------------------


def build_fountain(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    def oct_r(apothem: float) -> float:
        return apothem / COS_OCT

    # ------------------------------------------------------------------
    # 1. Buried octagonal masonry footing (Z = -1.20 .. 0.00) +
    #    Two dark-stone octagonal steps (Z = 0.00 .. 0.40)
    #    Apothem 2.58 m -> strictly inside X, Z = +/-2.60 m (5.16 x 5.16 m)
    # ------------------------------------------------------------------
    step1_profile = [
        (oct_r(2.58), FOOT_Z0, col_steps(0.05)),
        (oct_r(2.58), 0.17, col_steps(0.68)),
        (oct_r(2.54), 0.20, col_steps(0.96)),
    ]
    add_lathe_solid(bm, uv, col, step1_profile, 8, OCT_OFFSET, MAT_STEPS, uv_scale=0.38)

    step2_profile = [
        (oct_r(2.34), 0.18, col_steps(0.45)),
        (oct_r(2.34), 0.37, col_steps(0.78)),
        (oct_r(2.30), 0.40, col_steps(1.00)),
    ]
    add_lathe_solid(bm, uv, col, step2_profile, 8, OCT_OFFSET, MAT_STEPS, uv_scale=0.38)

    # ------------------------------------------------------------------
    # 2. Carved octagonal granite basin (4.40 m across at coping rim!)
    #    Hollow watertight ring: Z = 0.38 .. 1.44 m
    # ------------------------------------------------------------------
    basin_loop = [
        # Outer plinth base & moulded step
        (oct_r(2.14), 0.38, col_granite(0.18)),
        (oct_r(2.14), 0.50, col_granite(0.42)),
        (oct_r(2.02), 0.55, col_granite(0.56)),
        # Main octagonal wall
        (oct_r(2.02), 1.25, col_granite(0.72)),
        # Overhanging moulded coping rim (apothem 2.20 m -> 4.40 m exact across!)
        (oct_r(2.20), 1.32, col_granite(0.86)),
        (oct_r(2.20), 1.40, col_granite(0.96)),
        (oct_r(2.14), 1.44, col_granite(1.00)),
        # Inner coping lip & basin wall down to submerged floor
        (oct_r(1.66), 1.44, col_granite(0.94)),
        (oct_r(1.64), 1.33, col_granite(0.58)),
        (oct_r(1.70), 1.26, col_granite(0.45)),
        (oct_r(1.70), 0.38, col_granite(0.16)),
    ]
    add_lathe_ring(bm, uv, col, basin_loop, 8, OCT_OFFSET, MAT_GRANITE, uv_scale=0.38)

    # Solid basin interior floor slab (seals interior beneath water)
    floor_profile = [
        (oct_r(1.76), 0.38, col_granite(0.15)),
        (oct_r(1.76), 0.78, col_granite(0.30)),
    ]
    add_lathe_solid(bm, uv, col, floor_profile, 8, OCT_OFFSET, MAT_GRANITE, uv_scale=0.38)

    # 8 carved corner pilasters + forged-iron corner clamp straps
    for i in range(8):
        ang_corner = OCT_OFFSET + i * (math.pi / 4.0)
        rc = oct_r(2.02)
        # Carved vertical granite pilaster stile at each octagon vertex
        add_radial_box(
            bm, uv, col, ang_corner,
            rc - 0.14, rc + 0.06, 0.10,
            0.50, 1.28, MAT_GRANITE,
            col_granite(0.42), col_granite(0.90), uv_scale=0.45,
        )
        # Forged-iron tension clamp strap hugging upper corner joint
        add_radial_box(
            bm, uv, col, ang_corner,
            rc - 0.02, rc + 0.09, 0.14,
            1.15, 1.23, MAT_IRON,
            col_iron(0.28), col_iron(0.88), uv_scale=0.6,
        )

    # 8 outer basin faces: chamfered relief plaques + 4 cardinal bronze heraldic shields
    # Front facade is Blender -Y (angle = -pi/2) -> glTF +Z!
    cardinal_angles = [-math.pi * 0.5, 0.0, math.pi * 0.5, math.pi]
    for i in range(8):
        ang = -math.pi * 0.5 + i * (math.pi / 4.0)
        is_cardinal = (i % 2 == 0)
        is_front = (i == 0)
        r_wall = 2.02

        # Chamfered carved granite relief plaque framing each face
        add_radial_plaque(
            bm, uv, col, ang,
            r_wall - 0.02, r_wall + 0.052,
            half_w=0.60, z0=0.62, z1=1.20, bevel=0.055,
            mat_idx=MAT_GRANITE,
            c_bot=col_granite(0.46), c_top=col_granite(0.95),
            uv_scale=0.46,
        )

        if is_cardinal:
            # Sculpted AgedBronze heraldic crest shield on cardinal faces
            sh_w = 0.27 if is_front else 0.23
            sh_h = 0.25 if is_front else 0.22
            add_radial_shield(
                bm, uv, col, ang,
                r_wall + 0.03, r_wall + 0.095, r_wall + 0.15,
                0.90, sh_w, sh_h,
                MAT_BRONZE, col_bronze(0.28), col_bronze(0.98),
            )
            if is_front:
                # Subtle bronze civic crown bar above the front (-Y -> glTF +Z) heraldic shield
                add_radial_box(
                    bm, uv, col, ang, r_wall + 0.02, r_wall + 0.115, 0.19,
                    1.15, 1.24, MAT_BRONZE, col_bronze(0.40), col_bronze(1.00), 0.7,
                )
        else:
            # Diagonal faces: forged-iron central rosette medallion stud
            add_radial_rosette(
                bm, uv, col, ang, r_wall + 0.03, r_wall + 0.115, 0.91,
                0.15, 6, MAT_IRON, col_iron(0.32), col_iron(0.94),
            )

    # ------------------------------------------------------------------
    # 3. Luminous Turquoise-Blue Opaque Basin Water + Concentric Ripples
    #    + 4 Sculpted Foam Splash Rings (Z = 0.78 .. 1.26 m)
    # ------------------------------------------------------------------
    water_z = 1.20
    # Concentric 8-sided rippled octagonal water surface (closed thick volume)
    w_rings_spec = [
        (oct_r(0.64), water_z + 0.014, col_water(0.32)),  # meniscus around column base
        (oct_r(1.18), water_z + 0.022, col_water(0.58)),  # bright ripple crest at splash radius
        (oct_r(1.73), water_z + 0.004, col_water(0.18)),  # tucked 3 cm into inner basin wall
    ]
    n_w = 8
    w_top_rings = []
    w_top_cols = []
    for r_w, z_w, c_w in w_rings_spec:
        ring = []
        cols = []
        for i in range(n_w):
            a = OCT_OFFSET + (i / n_w) * math.tau
            ring.append(bm.verts.new(Vector((r_w * math.cos(a), r_w * math.sin(a), z_w))))
            cols.append(c_w)
        w_top_rings.append(ring)
        w_top_cols.append(cols)

    # Bottom ring of water slab (seals watertight manifold)
    w_bot_ring = []
    w_bot_col = col_water(0.05)
    for i in range(n_w):
        p = w_top_rings[-1][i].co
        w_bot_ring.append(bm.verts.new(Vector((p.x, p.y, 0.78))))
    w_bot_c = bm.verts.new(Vector((0.0, 0.0, 0.78)))
    w_top_c = bm.verts.new(Vector((0.0, 0.0, water_z)))

    # Top water ripples
    for i in range(n_w):
        j = (i + 1) % n_w
        add_face(
            bm, uv, col,
            [w_top_c, w_top_rings[0][i], w_top_rings[0][j]],
            Vector((0.0, 0.0, 1.0)), MAT_WATER,
            [col_water(0.24), w_top_cols[0][i], w_top_cols[0][j]], 0.5,
        )
    for k in range(len(w_rings_spec) - 1):
        for i in range(n_w):
            j = (i + 1) % n_w
            q = [w_top_rings[k][i], w_top_rings[k + 1][i], w_top_rings[k + 1][j], w_top_rings[k][j]]
            add_face(
                bm, uv, col, q, Vector((0.0, 0.0, 1.0)), MAT_WATER,
                [w_top_cols[k][i], w_top_cols[k + 1][i], w_top_cols[k + 1][j], w_top_cols[k][j]], 0.5,
            )
    # Outer vertical side & bottom cap of water slab
    for i in range(n_w):
        j = (i + 1) % n_w
        pm = (w_top_rings[-1][i].co + w_top_rings[-1][j].co) * 0.5
        out_r = Vector((pm.x, pm.y, 0.0)).normalized()
        add_face(
            bm, uv, col,
            [w_bot_ring[i], w_bot_ring[j], w_top_rings[-1][j], w_top_rings[-1][i]],
            out_r, MAT_WATER,
            [w_bot_col, w_bot_col, w_top_cols[-1][j], w_top_cols[-1][i]], 0.5,
        )
        add_face(
            bm, uv, col,
            [w_bot_ring[j], w_bot_ring[i], w_bot_c],
            Vector((0.0, 0.0, -1.0)), MAT_WATER,
            [w_bot_col, w_bot_col, w_bot_col], 0.5,
        )

    # Four sculpted splash foam rings where the 4 cardinal water jets hit the basin
    splash_r = 1.18
    for ang in cardinal_angles:
        sc = Vector((math.cos(ang) * splash_r, math.sin(ang) * splash_r, water_z + 0.015))
        add_water_ring(
            bm, uv, col, sc,
            r_major=0.16, r_minor=0.064, z_squash=0.72,
            n_seg=6, n_tube=4, mat_idx=MAT_WATER,
            c_bot=col_water(0.55), c_top=col_water(1.00),
        )

    # ------------------------------------------------------------------
    # 4. Central Octagonal Pedestal, Fluted 16-Lobe Granite Column,
    #    and Flared Corbelled Capital (Z = 0.72 .. 3.64 m)
    # ------------------------------------------------------------------
    ped_profile = [
        (oct_r(0.64), 0.72, col_granite(0.18)),
        (oct_r(0.64), 1.32, col_granite(0.46)),
        (oct_r(0.54), 1.42, col_granite(0.65)),
        (oct_r(0.58), 1.70, col_granite(0.92)),
        (oct_r(0.44), 1.82, col_granite(0.76)),
    ]
    add_lathe_solid(bm, uv, col, ped_profile, 8, OCT_OFFSET, MAT_GRANITE, uv_scale=0.45)

    # 4 carved pedestal buttress consoles facing cardinals
    for ang in cardinal_angles:
        add_radial_box(
            bm, uv, col, ang, 0.44, 0.66, 0.14,
            1.14, 1.70, MAT_GRANITE, col_granite(0.38), col_granite(0.88), 0.5,
        )

    # Fluted granite column shaft (16-sided alternating ridges & flutes: Z = 1.78 .. 3.30)
    def flute_mod(r_base: float, i: int, n: int, z: float) -> float:
        f_env = clamp01((z - 1.86) / 0.14) * clamp01((3.22 - z) / 0.14)
        delta = 0.032 if (i % 2 == 0) else -0.034
        return r_base + delta * f_env

    def flute_col_mod(c_base: tuple[float, float, float, float], i: int, n: int, z: float):
        f_env = clamp01((z - 1.86) / 0.14) * clamp01((3.22 - z) / 0.14)
        shift = (0.04 if (i % 2 == 0) else -0.10) * f_env
        return safe_vcol(c_base[0] + shift, c_base[1] + shift, c_base[2] + shift * 0.85)

    col_profile = [
        (0.41, 1.78, col_granite(0.48)),
        (0.35, 1.92, col_granite(0.68)),
        (0.34, 2.40, col_granite(0.78)),
        (0.39, 2.52, col_granite(0.92)),
        (0.33, 2.66, col_granite(0.74)),
        (0.30, 3.18, col_granite(0.84)),
        (0.32, 3.30, col_granite(0.76)),
    ]
    add_lathe_solid(
        bm, uv, col, col_profile, 16, 0.0, MAT_GRANITE,
        r_mod=flute_mod, c_mod=flute_col_mod, uv_scale=0.52,
    )

    # Octagonal forged-iron collar band framing the spout mounting level
    iron_collar = [
        (oct_r(0.37), 2.43, col_iron(0.35)),
        (oct_r(0.405), 2.46, col_iron(0.85)),
        (oct_r(0.405), 2.59, col_iron(0.92)),
        (oct_r(0.37), 2.62, col_iron(0.40)),
    ]
    add_lathe_ring(bm, uv, col, iron_collar, 8, OCT_OFFSET, MAT_IRON, uv_scale=0.8)

    # Flared octagonal corbelled granite capital supporting the upper catch bowl
    cap_profile = [
        (oct_r(0.30), 3.26, col_granite(0.50)),
        (oct_r(0.40), 3.40, col_granite(0.74)),
        (oct_r(0.56), 3.56, col_granite(0.94)),
        (oct_r(0.54), 3.64, col_granite(0.70)),
    ]
    add_lathe_solid(bm, uv, col, cap_profile, 8, OCT_OFFSET, MAT_GRANITE, uv_scale=0.48)

    # ------------------------------------------------------------------
    # 5. Four Forged-Iron & Aged-Bronze Spouts + Scroll Brackets
    #    + Four Sculpted Parabolic Opaque Water-Arc Jets
    # ------------------------------------------------------------------
    for ang in cardinal_angles:
        rad = Vector((math.cos(ang), math.sin(ang), 0.0))

        # AgedBronze sculptural rosette medallion mounted at column spout band
        add_radial_rosette(
            bm, uv, col, ang, 0.35, 0.48, 2.52,
            0.145, 5, MAT_BRONZE, col_bronze(0.35), col_bronze(0.98),
        )

        # Curved ForgedIron spout pipe projecting from r = 0.39 to r = 0.75
        spout_pts = [
            rad * 0.39 + Vector((0.0, 0.0, 2.52)),
            rad * 0.60 + Vector((0.0, 0.0, 2.54)),
            rad * 0.75 + Vector((0.0, 0.0, 2.47)),
        ]
        spout_r = [0.056, 0.047, 0.040]
        spout_c = [col_iron(0.45), col_iron(0.84), col_iron(0.70)]
        add_swept_tube(bm, uv, col, spout_pts, spout_r, spout_c, 5, MAT_IRON, uv_scale=0.9)

        # AgedBronze flared nozzle cuff at spout tip
        noz_pts = [
            rad * 0.69 + Vector((0.0, 0.0, 2.51)),
            rad * 0.78 + Vector((0.0, 0.0, 2.44)),
        ]
        add_swept_tube(
            bm, uv, col, noz_pts,
            [0.056, 0.050],
            [col_bronze(0.60), col_bronze(0.98)],
            6, MAT_BRONZE, uv_scale=0.9,
        )

        # ForgedIron S-scroll support bracket beneath each spout back to column
        brk_pts = [
            rad * 0.33 + Vector((0.0, 0.0, 2.20)),
            rad * 0.50 + Vector((0.0, 0.0, 2.30)),
            rad * 0.62 + Vector((0.0, 0.0, 2.50)),
        ]
        add_swept_tube(
            bm, uv, col, brk_pts,
            [0.034, 0.028, 0.030],
            [col_iron(0.35), col_iron(0.75), col_iron(0.78)],
            4, MAT_IRON, uv_scale=0.9,
        )

        # Sculpted Parabolic Opaque Water-Arc Jet (spout nozzle -> splash ring center)
        n_arc = 6
        arc_pts = []
        arc_r = []
        arc_c = []
        for s in range(n_arc):
            t = s / (n_arc - 1)
            r_cur = lerp(0.75, splash_r, t)
            z_cur = 2.45 - 0.14 * t - 1.13 * (t * t)
            arc_pts.append(rad * r_cur + Vector((0.0, 0.0, z_cur)))
            arc_r.append(lerp(0.042, 0.058, t * t))
            arc_c.append(col_water(lerp(0.58, 0.96, t)))
        add_swept_tube(bm, uv, col, arc_pts, arc_r, arc_c, 5, MAT_WATER, uv_scale=0.7)

    # 4 ForgedIron scroll braces hugging the underside of the upper catch bowl
    for i in range(4):
        ang = math.pi * 0.25 + i * (math.pi * 0.5)
        rad = Vector((math.cos(ang), math.sin(ang), 0.0))
        cb_pts = [
            rad * 0.30 + Vector((0.0, 0.0, 3.16)),
            rad * 0.54 + Vector((0.0, 0.0, 3.40)),
            rad * 0.72 + Vector((0.0, 0.0, 3.74)),
        ]
        add_swept_tube(
            bm, uv, col, cb_pts,
            [0.040, 0.034, 0.038],
            [col_iron(0.38), col_iron(0.78), col_iron(0.72)],
            4, MAT_IRON, uv_scale=0.85,
        )

    # ------------------------------------------------------------------
    # 6. Upper Carved Granite Catch Bowl (Z = 3.56 .. 4.16 m, dia 2.16 m)
    #    + Upper Water Plane + 4 Upper Water-Arc Jets
    # ------------------------------------------------------------------
    def bowl_gadroon(r_base: float, i: int, n: int, z: float) -> float:
        if r_base > 0.65 and 3.66 < z < 4.02:
            return r_base + (0.022 if i % 2 == 0 else -0.016)
        return r_base

    bowl_loop = [
        (0.50, 3.56, col_granite(0.30)),
        (0.82, 3.74, col_granite(0.62)),
        (1.03, 3.98, col_granite(0.86)),
        # Rolled overhanging coping lip (2.16 m diameter)
        (1.08, 4.08, col_granite(0.98)),
        (1.02, 4.16, col_granite(1.00)),
        # Inner lip & concave catch cavity
        (0.88, 4.16, col_granite(0.90)),
        (0.82, 3.96, col_granite(0.50)),
        (0.24, 3.88, col_granite(0.35)),
        (0.24, 3.56, col_granite(0.25)),
    ]
    add_lathe_ring(bm, uv, col, bowl_loop, 12, 0.0, MAT_GRANITE, r_mod=bowl_gadroon, uv_scale=0.50)

    # Solid core plug sealing center of upper bowl floor
    add_lathe_solid(
        bm, uv, col,
        [(0.28, 3.56, col_granite(0.28)), (0.28, 3.92, col_granite(0.42))],
        8, 0.0, MAT_GRANITE, uv_scale=0.5,
    )

    # Upper bowl luminous turquoise water plane (Z = 3.92 .. 4.06 m)
    upper_water_profile = [
        (0.86, 3.92, col_water(0.20)),
        (0.86, 4.06, col_water(0.68)),
    ]
    add_lathe_solid(bm, uv, col, upper_water_profile, 12, 0.0, MAT_WATER, uv_scale=0.6)

    # Frothy ring around the upper water catch basin
    add_water_ring(
        bm, uv, col, Vector((0.0, 0.0, 4.065)),
        r_major=0.58, r_minor=0.044, z_squash=0.55,
        n_seg=8, n_tube=4, mat_idx=MAT_WATER,
        c_bot=col_water(0.48), c_top=col_water(0.98),
    )

    # ------------------------------------------------------------------
    # 7. Upper Granite Neck + 4 Upper Water Jets + Aged-Bronze Finial Crest
    #    Peak at exact Z = 5.40 m!
    # ------------------------------------------------------------------
    neck_profile = [
        (0.27, 3.90, col_granite(0.45)),
        (0.21, 4.44, col_granite(0.82)),
        (0.25, 4.52, col_granite(0.94)),
        (0.22, 4.58, col_granite(0.96)),
    ]
    add_lathe_solid(bm, uv, col, neck_profile, 8, OCT_OFFSET, MAT_GRANITE, uv_scale=0.6)

    # 4 upper bronze weep-spouts & graceful upper water arcs landing in upper catch bowl
    for i in range(4):
        ang = math.pi * 0.25 + i * (math.pi * 0.5)
        rad = Vector((math.cos(ang), math.sin(ang), 0.0))
        add_swept_tube(
            bm, uv, col,
            [rad * 0.19 + Vector((0.0, 0.0, 4.46)), rad * 0.31 + Vector((0.0, 0.0, 4.44))],
            [0.036, 0.028],
            [col_bronze(0.55), col_bronze(0.96)],
            5, MAT_BRONZE, uv_scale=1.0,
        )
        u_pts, u_r, u_c = [], [], []
        for s in range(4):
            t = s / 3.0
            rc = lerp(0.29, 0.58, t)
            zc = 4.44 + 0.06 * t - 0.46 * (t * t)
            u_pts.append(rad * rc + Vector((0.0, 0.0, zc)))
            u_r.append(lerp(0.028, 0.038, t))
            u_c.append(col_water(lerp(0.62, 0.98, t)))
        add_swept_tube(bm, uv, col, u_pts, u_r, u_c, 5, MAT_WATER, uv_scale=0.8)

    # Aged-Bronze Turned Finial Urn & Faceted Civic Spire (Z = 4.56 .. 5.40 m)
    def urn_ribs(r_base: float, i: int, n: int, z: float) -> float:
        if 4.68 < z < 4.94:
            return r_base + (0.018 if i % 2 == 0 else -0.012)
        return r_base

    finial_profile = [
        (0.21, 4.56, col_bronze(0.30)),
        (0.14, 4.64, col_bronze(0.48)),
        (0.24, 4.82, col_bronze(0.94)),
        (0.11, 4.98, col_bronze(0.56)),
        # Crown collar + sculpted civic fleur diamond tapering cleanly to Z = 5.40 m
        (0.18, 5.08, col_bronze(0.98)),
        (0.11, 5.20, col_bronze(0.92)),
        (0.018, HEIGHT_TOP, col_bronze(1.00)),
    ]
    add_lathe_solid(bm, uv, col, finial_profile, 8, OCT_OFFSET, MAT_BRONZE, r_mod=urn_ribs, uv_scale=0.8)

    # Four ornate Aged-Bronze scroll volutes curving out from the finial urn (cardinal axes)
    for ang in cardinal_angles:
        rad = Vector((math.cos(ang), math.sin(ang), 0.0))
        vol_pts = [
            rad * 0.16 + Vector((0.0, 0.0, 4.62)),
            rad * 0.32 + Vector((0.0, 0.0, 4.84)),
            rad * 0.14 + Vector((0.0, 0.0, 5.06)),
        ]
        add_swept_tube(
            bm, uv, col, vol_pts,
            [0.034, 0.030, 0.024],
            [col_bronze(0.40), col_bronze(0.94), col_bronze(0.90)],
            4, MAT_BRONZE, uv_scale=1.0,
        )

    # ------------------------------------------------------------------
    # Finalize mesh & selective hard-crease EdgeSplit
    # ------------------------------------------------------------------
    bmesh.ops.triangulate(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for m in mats:
        mesh.materials.append(m)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(46.0)
    mod.use_edge_sharp = True
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


# ---------------------------------------------------------------------------
# Export, Sanitize & Verify glTF
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    out_path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_vertex_color="ACTIVE",
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_texture_dir="../textures",
        export_keep_originals=True,
    )
    sanitize_gltf(out_path)
    return out_path


def sanitize_gltf(gltf_path: str) -> None:
    with open(gltf_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Deduplicate image URIs and force relative ../textures/<name>
    images = data.get("images", [])
    uri_to_idx: dict[str, int] = {}
    remap: dict[int, int] = {}
    new_images = []
    for i, img in enumerate(images):
        base = os.path.basename(img.get("uri", ""))
        rel = f"../textures/{base}"
        if rel not in uri_to_idx:
            uri_to_idx[rel] = len(new_images)
            new_img = dict(img)
            new_img["uri"] = rel
            new_images.append(new_img)
        remap[i] = uri_to_idx[rel]
    if images:
        data["images"] = new_images
        for tex in data.get("textures", []):
            if "source" in tex and tex["source"] in remap:
                tex["source"] = remap[tex["source"]]

    # Force opaque matte PBR + specularFactor = 0.0
    used_ext = set(data.get("extensionsUsed", []))
    used_ext.add("KHR_materials_specular")
    data["extensionsUsed"] = sorted(used_ext)

    flat_hex_by_name = {name: h for name, _, h in MATERIAL_DEFS if h is not None}
    for m in data.get("materials", []):
        m["doubleSided"] = False
        m["alphaMode"] = "OPAQUE"
        m.pop("alphaCutoff", None)
        pbr = m.setdefault("pbrMetallicRoughness", {})
        pbr["roughnessFactor"] = 0.96
        pbr["metallicFactor"] = 0.0
        mname = m.get("name", "")
        if mname in flat_hex_by_name:
            pbr["baseColorFactor"] = list(hex_lin_rgba(flat_hex_by_name[mname]))
        ext = m.setdefault("extensions", {})
        ext["KHR_materials_specular"] = {"specularFactor": 0.0}

    # Drop any node transforms and any COLOR_1 attribute
    for node in data.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)
    for mesh in data.get("meshes", []):
        for prim in mesh.get("primitives", []):
            prim.get("attributes", {}).pop("COLOR_1", None)

    with open(gltf_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def verify_gltf(gltf_path: str) -> dict:
    with open(gltf_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    bin_path = os.path.join(os.path.dirname(gltf_path), data["buffers"][0]["uri"])
    with open(bin_path, "rb") as f:
        buf = f.read()

    def read_acc(idx: int) -> np.ndarray:
        acc = data["accessors"][idx]
        bv = data["bufferViews"][acc["bufferView"]]
        off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        ct_map = {
            5120: np.int8,
            5121: np.uint8,
            5122: np.int16,
            5123: np.uint16,
            5125: np.uint32,
            5126: np.float32,
        }
        comp_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
        dt = ct_map[acc["componentType"]]
        nc = comp_map[acc["type"]]
        arr = np.frombuffer(buf, dtype=dt, count=acc["count"] * nc, offset=off).reshape(acc["count"], nc)
        if acc.get("normalized") and dt == np.uint16:
            return arr.astype(np.float32) / 65535.0
        if acc.get("normalized") and dt == np.uint8:
            return arr.astype(np.float32) / 255.0
        return arr

    mat_names = [m.get("name", f"mat_{i}") for i, m in enumerate(data.get("materials", []))]
    per_mat: dict[str, int] = {}
    all_pos = []
    tris = 0
    min_c0, max_c0 = 1.0, 0.0
    inverted = 0
    closed = 0

    assert len(data["meshes"]) == 1, f"expected 1 mesh, got {len(data['meshes'])}"
    for prim in data["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "COLOR_0" in attrs, "missing COLOR_0"
        assert "COLOR_1" not in attrs, "unexpected COLOR_1"
        pos = read_acc(attrs["POSITION"])
        all_pos.append(pos)
        idx = read_acc(prim["indices"]).ravel()
        ptris = len(idx) // 3
        tris += ptris
        mname = mat_names[prim["material"]]
        per_mat[mname] = per_mat.get(mname, 0) + ptris

        c0 = read_acc(attrs["COLOR_0"])[:, :3]
        min_c0 = min(min_c0, float(c0.min()))
        max_c0 = max(max_c0, float(c0.max()))

        # Shell signed-volume check via quantized vertex connectivity
        qpos = [tuple(np.round(p * 10000.0).astype(int)) for p in pos]
        tlist = idx.reshape(-1, 3)
        q_to_tris: dict[tuple, list[int]] = defaultdict(list)
        for ti, (a, b, c) in enumerate(tlist):
            for v in (qpos[a], qpos[b], qpos[c]):
                q_to_tris[v].append(ti)
        seen = [False] * len(tlist)
        for ti in range(len(tlist)):
            if seen[ti]:
                continue
            stack = [ti]
            seen[ti] = True
            vol6 = 0.0
            while stack:
                cur = stack.pop()
                a, b, c = tlist[cur]
                pa, pb, pc = pos[a], pos[b], pos[c]
                vol6 += float(np.dot(pa, np.cross(pb, pc)))
                for v in (qpos[a], qpos[b], qpos[c]):
                    for nb in q_to_tris[v]:
                        if not seen[nb]:
                            seen[nb] = True
                            stack.append(nb)
            closed += 1
            if vol6 < -1e-6:
                inverted += 1
                print(f"INVERTED SHELL: mat={mname} vol6={vol6:.6f} start_pos={pos[tlist[ti][0]].tolist()}")

    cat = np.vstack(all_pos)
    mn = cat.min(axis=0).tolist()
    mx = cat.max(axis=0).tolist()
    sz = (cat.max(axis=0) - cat.min(axis=0)).tolist()

    assert min_c0 >= 0.27, f"COLOR_0 linear floor violation: {min_c0:.4f}"
    assert inverted == 0, f"inverted shells detected: {inverted}"
    assert abs(mn[0]) <= 2.601 and abs(mx[0]) <= 2.601, f"X out of +/-2.6 bounds: {mn[0]:.3f}..{mx[0]:.3f}"
    assert abs(mn[2]) <= 2.601 and abs(mx[2]) <= 2.601, f"Z out of +/-2.6 bounds: {mn[2]:.3f}..{mx[2]:.3f}"
    assert abs(mn[1] - FOOT_Z0) < 0.05, f"buried footing {mn[1]:.3f} != {FOOT_Z0}"
    assert abs(mx[1] - HEIGHT_TOP) < 0.05, f"height {mx[1]:.3f} != {HEIGHT_TOP}"
    assert tris <= 5000, f"triangle budget exceeded: {tris}"
    assert len(mat_names) <= 5, f"material budget exceeded: {len(mat_names)}"

    stats = {
        "id": ASSET_ID,
        "triangles": tris,
        "aabb_min": [round(v, 4) for v in mn],
        "aabb_max": [round(v, 4) for v in mx],
        "aabb_size": [round(v, 4) for v in sz],
        "per_material_triangles": per_mat,
        "materials": [{"name": k, "triangles": v} for k, v in per_mat.items()],
        "textures": [img["uri"] for img in data.get("images", [])],
        "c0_linear_min": round(min_c0, 4),
        "c0_linear_max": round(max_c0, 4),
        "closed_shells": closed,
        "inverted_shells": inverted,
    }
    os.makedirs(TARGET_DIR, exist_ok=True)
    stats_path = os.path.join(TARGET_DIR, f"{ASSET_ID}_stats.json")
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")
    return stats


# ---------------------------------------------------------------------------
# 3-panel contact sheet preview: Front 3/4, Straight Front, Rear 3/4
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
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
    return mat


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam.location = loc
    forward = (target - loc).normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def render_preview(obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    # Front facade faces Blender -Y (glTF +Z); camera sits on -Y looking +Y.
    # Panel 1 (Left):   Front 3/4 (-32 deg yaw)
    # Panel 2 (Center): Straight front (0 deg yaw)
    # Panel 3 (Right):  Rear 3/4 (+148 deg yaw)
    placements = [
        (obj, -7.2, -32.0, "front34"),
        (obj,  0.0,   0.0, "front"),
        (obj,  7.2, 148.0, "rear34"),
    ]
    created = []
    for src, x_pos, yaw_deg, name in placements:
        dup = src.copy()
        dup.name = name
        dup.location = (x_pos, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    # Translucent Z = 0 datum plane (limestone-plaza tone) + white datum line
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (23.0, 8.5, 1.0)
    gplane.data.materials.append(_make_simple_mat("PlazaDatum", (0.58, 0.54, 0.48, 1.0), alpha=0.45))
    created.append(gplane)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -4.25, 0.0))
    dline = bpy.context.active_object
    dline.scale = (23.0, 0.05, 0.05)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.96, 0.98, 1.0, 1.0), alpha=0.95))
    created.append(dline)

    bpy.context.view_layer.update()

    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for dup in created[:3]:
        for vert in dup.data.vertices:
            w = dup.matrix_world @ vert.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    centre = (mn + mx) * 0.5
    span = mx - mn

    scene = bpy.context.scene
    scene.render.resolution_x = 1800
    scene.render.resolution_y = 720
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.48, 0.62, 0.74, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-28))
    created.append(sun)

    bpy.ops.object.light_add(type="AREA", location=(12.0, -22.0, 11.0))
    fill = bpy.context.active_object
    fill.data.energy = 850.0
    fill.data.size = 18.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(24))
    created.append(fill)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.08
    height = span.z * 1.24
    vis_h = width * scene.render.resolution_y / scene.render.resolution_x
    if vis_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 150.0
    # Gentle ~22 deg elevation so basin water, upper catch bowl, and silhouette all read clearly
    _aim_camera(cam, centre + Vector((0.0, -(span.y * 0.5 + 26.0), 10.5)), centre + Vector((0.0, 0.0, 0.1)))
    scene.camera = cam
    created.append(cam)

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 32
                scene.cycles.use_denoising = True
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    tex_paths = load_shared_textures()
    mats = make_materials(tex_paths)
    obj = build_fountain(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    preview_path = render_preview(obj)

    print(f"=== {ASSET_ID} Summary ===")
    print(f"glTF:       {gltf_path}")
    print(f"Preview:    {preview_path}")
    print(f"Stats:      {os.path.join(TARGET_DIR, f'{ASSET_ID}_stats.json')}")
    print(f"AABB min:   {stats['aabb_min']}  max: {stats['aabb_max']}  size: {stats['aabb_size']}")
    print(f"Triangles:  {stats['triangles']}  per_material: {stats['per_material_triangles']}")
    print(f"Textures:   {stats['textures']}")
    print(f"COLOR_0:    [{stats['c0_linear_min']:.4f}, {stats['c0_linear_max']:.4f}]")
    print(f"Shells:     {stats['closed_shells']} (inverted={stats['inverted_shells']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
