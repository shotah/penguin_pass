# SPDX-License-Identifier: CC0-1.0
"""Reusable base stylized human spectator module for Penguin Pass (Blender 5.3).

Stage 1A foundation imported by `tools/models/pp_fans.py` (Stage 2) to dress
5 roadside fan outfits and attach props (cowbells, flags, signs, backpacks).

Multi-part rigid glTF contract:
- 1 unit = 1 metre. Built in Blender Z-up (`export_yup=True` maps `(x, y, z)`
  to glTF `(x, z, -y)`).
- Person faces Blender `+Y` -> glTF `-Z` (left `-X`, right `+X`, up `+Z`).
- Standing shoe soles rest cleanly at Blender `Z = 0.0` (glTF `Y = 0.0`).
- Exactly 5 named rigid parts (`Legs`, `Torso`, `Head`, `ArmL`, `ArmR`) with
  joint pivot translations preserved and generous overlapping sockets so
  cheering/waving animations stay 100% gap-free.
- Shared 512x512 subtle neutral matte fabric texture `../textures/fan_fabric.png`,
  flat shading, single-sided OPAQUE matte PBR (`metallic=0.0`, `roughness=0.96`,
  `specularFactor=0.0`), linear `COLOR_0`.

Run standalone to generate texture + base/cheering preview:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fans_base.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys
from dataclasses import dataclass

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
MANIFEST_PATH = os.path.join(ROOT, "godot", "assets", "manifests", "cast.json")

TEX_NAME = "fan_fabric.png"
TEX_SIZE = 512
ROUGHNESS_MATTE = 0.96
TEX_MEAN_SRGB = 0.880  # Calibrates vertex colors against neutral fabric luma

PART_NAMES = ("Legs", "Torso", "Head", "UpperArmL", "ForearmL", "UpperArmR", "ForearmR")


# ---------------------------------------------------------------------------
# Color, math, and deterministic noise helpers
# ---------------------------------------------------------------------------


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_to_linear(c: tuple[float, float, float]) -> tuple[float, float, float]:
    def _ch(v: float) -> float:
        v = clamp01(v)
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return (_ch(c[0]), _ch(c[1]), _ch(c[2]))


def srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def shade_travel_poster(
    target_srgb: tuple[float, float, float],
    normal: Vector,
    ao: float = 1.0,
    min_lum: float = 0.185,
) -> tuple[float, float, float, float]:
    """Subtle Travel-Poster directional tint (sRGB vertex color for Blender).
    Gentle normal lift/shade so smooth vertex normals carry lighting cleanly without facet banding."""
    nz = normal.z
    if nz >= 0.0:
        lift = 1.0 + 0.024 * (nz**0.85)
        r = target_srgb[0] * lift * 1.004
        g = target_srgb[1] * lift
        b = target_srgb[2] * lift * 0.992
    else:
        t = (-nz) ** 0.85
        shade = 1.0 - 0.10 * t
        r = target_srgb[0] * shade * (1.0 - 0.02 * t)
        g = target_srgb[1] * shade * (1.0 - 0.005 * t)
        b = target_srgb[2] * shade * (1.0 + 0.03 * t)

    ao_c = max(0.62, min(1.04, ao))
    r *= ao_c
    g *= ao_c
    b *= ao_c * (1.0 + 0.02 * (1.0 - min(1.0, ao_c)))

    lum = srgb_lum((r, g, b))
    if lum < min_lum and lum > 1e-5:
        sc = min_lum / lum
        r, g, b = r * sc, g * sc, b * sc
    elif lum > 0.88:
        sc = 0.88 / lum
        r, g, b = r * sc, g * sc, b * sc

    inv = 1.0 / TEX_MEAN_SRGB
    return (clamp01(r * inv), clamp01(g * inv), clamp01(b * inv), 1.0)


def _fract(x: float) -> float:
    return x - math.floor(x)


def _hash2(x: int, y: int, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def _vnoise(u: float, v: float, px: int, py: int, seed: float) -> float:
    x, y = u * px, v * py
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0, x1 = ix % px, (ix + 1) % px
    y0, y1 = iy % py, (iy + 1) % py
    a = _hash2(x0, y0, seed)
    b = _hash2(x1, y0, seed)
    c = _hash2(x0, y1, seed)
    d = _hash2(x1, y1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _fbm(u: float, v: float, fx: int, fy: int, octaves: int, seed: float) -> float:
    val, amp, norm = 0.0, 0.5, 0.0
    for o in range(octaves):
        val += amp * _vnoise(u, v, fx, fy, seed + o * 17.3)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


# ---------------------------------------------------------------------------
# Shared 512x512 neutral matte fabric/knit grain texture & material
# ---------------------------------------------------------------------------


def ensure_texture(force: bool = False) -> str:
    """Generate 512x512 seamless subtle neutral bright matte fabric/knit grain
    texture (`fan_fabric.png`) strictly within sRGB luma ~0.86..0.90."""
    os.makedirs(TEX_DIR, exist_ok=True)
    path = os.path.join(TEX_DIR, TEX_NAME)
    if not force and os.path.isfile(path):
        return path

    img = bpy.data.images.new(TEX_NAME, TEX_SIZE, TEX_SIZE, alpha=False)
    buf = [0.0] * (TEX_SIZE * TEX_SIZE * 4)
    lum_min, lum_max, lum_sum = 1.0, 0.0, 0.0

    for y in range(TEX_SIZE):
        v = y / TEX_SIZE
        # Subtle horizontal/vertical knit weave waves (seamless integer periods)
        weft = math.sin(v * 2.0 * math.pi * 64.0)
        for x in range(TEX_SIZE):
            u = x / TEX_SIZE
            warp = math.sin(u * 2.0 * math.pi * 64.0)
            weave = (warp * 0.5 + weft * 0.5) * 0.0055
            broad = _fbm(u, v, 4, 4, 2, 7.1)
            grain = _vnoise(u, v, 24, 24, 31.4)

            base = 0.880 + (broad - 0.5) * 0.022 + (grain - 0.5) * 0.010 + weave
            warm = (broad - 0.5) * 0.006
            r = clamp01(base + warm)
            g = clamp01(base + warm * 0.3)
            b = clamp01(base - warm * 0.45)
            lum = srgb_lum((r, g, b))
            lum_min = min(lum_min, lum)
            lum_max = max(lum_max, lum)
            lum_sum += lum
            i = (y * TEX_SIZE + x) * 4
            buf[i : i + 4] = (r, g, b, 1.0)

    avg = lum_sum / (TEX_SIZE * TEX_SIZE)
    assert 0.85 <= lum_min and lum_max <= 0.91, (
        f"{TEX_NAME}: sRGB luma [{lum_min:.4f}, {lum_max:.4f}] out of range"
    )
    img.pixels.foreach_set(buf)
    img.update()
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} ({TEX_SIZE}x{TEX_SIZE}, luma min={lum_min:.3f} avg={avg:.3f} max={lum_max:.3f})")
    return path


def make_fan_material(tex_path: str) -> bpy.types.Material:
    """Single matte opaque PBR material: `fan_fabric.png` multiplied by `COLOR_0`."""
    mat = bpy.data.materials.new(name="FanFabric")
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(tex_path, check_existing=True)
    tex.image.reload()
    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Col"
    mix = nodes.new(type="ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = ROUGHNESS_MATTE
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# Watertight outward-wound flat-shaded BMesh sculpting helpers
# ---------------------------------------------------------------------------


def _ensure_layers(bm: bmesh.types.BMesh):
    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.get("Col") or bm.loops.layers.color.new("Col")
    return uv_layer, col_layer


def _face_normal_verts(verts: list[bmesh.types.BMVert]) -> Vector:
    n = (verts[1].co - verts[0].co).cross(verts[2].co - verts[0].co)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _uv_from_pos(p: Vector) -> tuple[float, float]:
    return (0.5 + p.x * 0.45 + p.y * 0.25, 0.5 + p.z * 0.45 + p.y * 0.15)


def _add_face_outward(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: list[bmesh.types.BMVert],
    expected_normal: Vector,
    color_fn,
    smooth: bool = True,
) -> None:
    vs = list(verts)
    exp = expected_normal.normalized() if expected_normal.length > 1e-8 else Vector((0, 0, 1))
    fn = _face_normal_verts(vs)
    if fn.dot(exp) < 0.0:
        vs.reverse()
        fn = -fn
    face = bm.faces.new(vs)
    face.material_index = 0
    face.smooth = smooth
    cen = sum((v.co for v in vs), Vector((0.0, 0.0, 0.0))) / len(vs)
    rgba = color_fn(cen, fn)
    for loop in face.loops:
        loop[uv_layer].uv = _uv_from_pos(loop.vert.co)
        loop[col_layer] = rgba


def shade_part_colors(bm: bmesh.types.BMesh, color_fn, smooth: bool = True) -> None:
    """Apply UVs and `Col` vertex colors across every face in `bm`."""
    uv_layer, col_layer = _ensure_layers(bm)
    bm.faces.ensure_lookup_table()
    for face in bm.faces:
        face.smooth = smooth
        cen = face.calc_center_median()
        fn = face.normal.normalized() if face.normal.length > 1e-8 else Vector((0, 0, 1))
        rgba = color_fn(cen, fn)
        for loop in face.loops:
            loop[uv_layer].uv = _uv_from_pos(loop.vert.co)
            loop[col_layer] = rgba


def make_ellipse_ring(
    center: Vector,
    right: Vector,
    up: Vector,
    rx: float,
    ry: float,
    n_sides: int,
    front_flat: float = 0.0,
    back_flat: float = 0.0,
    phase: float = 0.0,
    jaw_taper: float = 0.0,
    cheek_flare: float = 0.0,
) -> list[Vector]:
    pts: list[Vector] = []
    for i in range(n_sides):
        ang = phase + 2.0 * math.pi * i / n_sides
        ca, sa = math.cos(ang), math.sin(ang)  # ca = right (+X), sa = front (+Y)
        x_sc = 1.0 - jaw_taper * (max(0.0, sa) ** 1.6)
        cheek = cheek_flare * (max(0.0, sa) ** 1.2) * (ca * ca)
        x = ca * rx * x_sc + ca * cheek
        y = sa * ry + sa * cheek * 0.45
        if sa > 0.0 and front_flat > 0.0:
            y *= 1.0 - front_flat * (sa * sa)
        elif sa < 0.0 and back_flat > 0.0:
            y *= 1.0 - back_flat * (sa * sa)
        pts.append(center + right * x + up * y)
    return pts


def add_faceted_loft(
    bm: bmesh.types.BMesh,
    rings: list[list[Vector]],
    color_fn,
    start_tip: Vector | None = None,
    end_tip: Vector | None = None,
    smooth: bool = True,
) -> None:
    """Watertight outward-wound sculpted loft from equal-length cross-section rings."""
    uv_layer, col_layer = _ensure_layers(bm)
    n_rings = len(rings)
    assert n_rings >= 2
    n_sides = len(rings[0])
    b_rings = [[bm.verts.new(p) for p in ring] for ring in rings]
    centers = [sum(ring, Vector((0, 0, 0))) / n_sides for ring in rings]

    for k in range(n_rings - 1):
        ra, rb = b_rings[k], b_rings[k + 1]
        ca, cb = centers[k], centers[k + 1]
        axis_mid = 0.5 * (ca + cb)
        seg = cb - ca
        sd = seg.normalized() if seg.length > 1e-6 else Vector((0, 0, 1))
        for i in range(n_sides):
            j = (i + 1) % n_sides
            quad = [ra[i], ra[j], rb[j], rb[i]]
            mid = (ra[i].co + ra[j].co + rb[j].co + rb[i].co) * 0.25
            radial = mid - axis_mid
            radial = radial - sd * radial.dot(sd)
            if radial.length < 1e-6:
                radial = _face_normal_verts(quad)
            _add_face_outward(bm, uv_layer, col_layer, quad, radial, color_fn, smooth=smooth)

    # Start cap (dome caps smooth, flat lids crisp so side normals stay unpinched)
    r0, c0 = b_rings[0], centers[0]
    d0 = (c0 - centers[1]).normalized() if (c0 - centers[1]).length > 1e-6 else Vector((0, 0, -1))
    v_tip0 = bm.verts.new(start_tip if start_tip is not None else c0)
    cap0_smooth = smooth and (start_tip is not None)
    for i in range(n_sides):
        j = (i + 1) % n_sides
        tri = [r0[j], r0[i], v_tip0]
        exp = ((r0[i].co + r0[j].co + v_tip0.co) / 3.0 - c0) * 0.65 + d0 * 0.65 if start_tip else d0
        _add_face_outward(bm, uv_layer, col_layer, tri, exp, color_fn, smooth=cap0_smooth)

    # End cap
    rn, cn = b_rings[-1], centers[-1]
    dn = (cn - centers[-2]).normalized() if (cn - centers[-2]).length > 1e-6 else Vector((0, 0, 1))
    v_tipn = bm.verts.new(end_tip if end_tip is not None else cn)
    capn_smooth = smooth and (end_tip is not None)
    for i in range(n_sides):
        j = (i + 1) % n_sides
        tri = [rn[i], rn[j], v_tipn]
        exp = ((rn[i].co + rn[j].co + v_tipn.co) / 3.0 - cn) * 0.65 + dn * 0.65 if end_tip else dn
        _add_face_outward(bm, uv_layer, col_layer, tri, exp, color_fn, smooth=capn_smooth)


def add_open_grid_shell(
    bm: bmesh.types.BMesh,
    outer_grid: list[list[Vector]],
    inner_grid: list[list[Vector]],
    color_fn,
    smooth: bool = True,
) -> None:
    """Watertight outward-wound smooth contoured shell between an outer and inner NxM grid."""
    uv_layer, col_layer = _ensure_layers(bm)
    rows = len(outer_grid)
    cols = len(outer_grid[0])
    out_v = [[bm.verts.new(p) for p in row] for row in outer_grid]
    in_v = [[bm.verts.new(p) for p in row] for row in inner_grid]

    # Outer & inner faces (outward normal points from inner_grid toward outer_grid)
    for r in range(rows - 1):
        for c in range(cols - 1):
            q_out = [out_v[r][c], out_v[r][c + 1], out_v[r + 1][c + 1], out_v[r + 1][c]]
            mid_o = (q_out[0].co + q_out[1].co + q_out[2].co + q_out[3].co) * 0.25
            mid_i = (in_v[r][c].co + in_v[r][c + 1].co + in_v[r + 1][c + 1].co + in_v[r + 1][c].co) * 0.25
            out_dir = mid_o - mid_i
            _add_face_outward(bm, uv_layer, col_layer, q_out, out_dir, color_fn, smooth=smooth)
            q_in = [in_v[r][c], in_v[r + 1][c], in_v[r + 1][c + 1], in_v[r][c + 1]]
            _add_face_outward(bm, uv_layer, col_layer, q_in, -out_dir, color_fn, smooth=smooth)

    # Bottom & top rims
    for c in range(cols - 1):
        q_bot = [out_v[0][c], in_v[0][c], in_v[0][c + 1], out_v[0][c + 1]]
        d_bot = (out_v[0][c].co - out_v[1][c].co) + (out_v[0][c + 1].co - out_v[1][c + 1].co)
        _add_face_outward(bm, uv_layer, col_layer, q_bot, d_bot, color_fn, smooth=smooth)
        q_top = [out_v[-1][c], out_v[-1][c + 1], in_v[-1][c + 1], in_v[-1][c]]
        d_top = (out_v[-1][c].co - out_v[-2][c].co) + (out_v[-1][c + 1].co - out_v[-2][c + 1].co)
        _add_face_outward(bm, uv_layer, col_layer, q_top, d_top, color_fn, smooth=smooth)

    # Left & right rims
    for r in range(rows - 1):
        q_l = [out_v[r][0], out_v[r + 1][0], in_v[r + 1][0], in_v[r][0]]
        d_l = (out_v[r][0].co - out_v[r][1].co) + (out_v[r + 1][0].co - out_v[r + 1][1].co)
        _add_face_outward(bm, uv_layer, col_layer, q_l, d_l, color_fn, smooth=smooth)
        q_r = [out_v[r][-1], in_v[r][-1], in_v[r + 1][-1], out_v[r + 1][-1]]
        d_r = (out_v[r][-1].co - out_v[r][-2].co) + (out_v[r + 1][-1].co - out_v[r + 1][-2].co)
        _add_face_outward(bm, uv_layer, col_layer, q_r, d_r, color_fn, smooth=smooth)


def add_capsule(
    bm: bmesh.types.BMesh,
    p0: Vector | tuple[float, float, float],
    p1: Vector | tuple[float, float, float],
    r0: float,
    r1: float,
    segs: int = 12,
    color_fn=None,
    smooth: bool = True,
) -> None:
    """Watertight tapered smooth capsule between `p0` and `p1` with rounded dome ends."""
    v0, v1 = Vector(p0), Vector(p1)
    axis = v1 - v0
    length = axis.length
    assert length > 1e-6
    fwd = axis / length
    ref = Vector((1.0, 0.0, 0.0)) if abs(fwd.x) < 0.85 else Vector((0.0, 1.0, 0.0))
    u = fwd.cross(ref).normalized()
    v = fwd.cross(u).normalized()

    rings: list[list[Vector]] = []
    rings.append(make_ellipse_ring(v0 - fwd * (r0 * 0.72), u, v, r0 * 0.58, r0 * 0.58, segs))
    rings.append(make_ellipse_ring(v0 - fwd * (r0 * 0.30), u, v, r0 * 0.92, r0 * 0.92, segs))
    rings.append(make_ellipse_ring(v0, u, v, r0, r0, segs))
    rings.append(make_ellipse_ring(v1, u, v, r1, r1, segs))
    rings.append(make_ellipse_ring(v1 + fwd * (r1 * 0.30), u, v, r1 * 0.92, r1 * 0.92, segs))
    rings.append(make_ellipse_ring(v1 + fwd * (r1 * 0.72), u, v, r1 * 0.58, r1 * 0.58, segs))
    add_faceted_loft(
        bm,
        rings,
        color_fn,
        start_tip=v0 - fwd * r0,
        end_tip=v1 + fwd * r1,
        smooth=smooth,
    )


def add_faceted_sphere(
    bm: bmesh.types.BMesh,
    center: Vector | tuple[float, float, float],
    rx: float,
    ry: float,
    rz: float,
    color_fn,
    subdivisions: int = 2,
    rot_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
    smooth: bool = True,
) -> None:
    """Watertight smooth ellipsoid (`subdivisions=2`: 80 tris, `3`: 320 tris)."""
    uv_layer, col_layer = _ensure_layers(bm)
    c = Vector(center)
    tmp = bmesh.new()
    bmesh.ops.create_icosphere(tmp, subdivisions=subdivisions, radius=1.0)
    rot_m = Euler(rot_euler, "XYZ").to_matrix()
    vmap = {}
    for v in tmp.verts:
        p = v.co.normalized()
        local = Vector((p.x * rx, p.y * ry, p.z * rz))
        vmap[v.index] = bm.verts.new(c + rot_m @ local)
    for f in tmp.faces:
        vs = [vmap[v.index] for v in f.verts]
        mid = sum((v.co for v in vs), Vector((0, 0, 0))) / len(vs)
        _add_face_outward(bm, uv_layer, col_layer, vs, mid - c, color_fn, smooth=smooth)
    tmp.free()


# ---------------------------------------------------------------------------
# PersonSpec & base 5-part stylized human builder
# ---------------------------------------------------------------------------


@dataclass
class PersonSpec:
    height_m: float = 1.72
    shoulder_w: float = 0.42
    hip_w: float = 0.23
    torso_depth: float = 0.22
    waist_taper: float = 0.88      # 0.78 slender/hourglass, 0.86 athletic, 0.98 broad
    stance_spread: float = 1.28    # 1.15 narrow/petite .. 1.38 relaxed athletic stance
    toe_out_deg: float = 11.0      # Natural outward foot splay (kills toy-soldier parallel feet)
    head_scale: float = 1.08       # 1.06-1.10 warm stylized adult; ~1.18 youth
    jacket_flare: float = 1.0
    shorts: bool = False
    skirt: bool = False
    sandals: bool = False
    sleeve_style: str = "long"     # "long", "short", "rolled", "sleeveless", "vest"
    sleeve_color: tuple[float, float, float] | None = None
    hair_style: str = "crop"       # "crop", "fringe", "bob", "ponytail_base", "bun", "curly", "hat_tuck"
    sunglasses: bool = False
    glasses: bool = False
    beard: bool = False
    chest_stripe: bool = False
    skin: tuple[float, float, float] = hex_srgb(0xE0AC88)
    pants: tuple[float, float, float] = hex_srgb(0x3B4D61)
    shoes: tuple[float, float, float] = hex_srgb(0x4E3D34)
    socks: tuple[float, float, float] = hex_srgb(0xE8E4D8)
    shirt_main: tuple[float, float, float] = hex_srgb(0xD45A38)
    shirt_trim: tuple[float, float, float] = hex_srgb(0xF0DEC4)
    eyes: tuple[float, float, float] = hex_srgb(0x2A2D34)
    hair: tuple[float, float, float] = hex_srgb(0x4E3829)
    lips: tuple[float, float, float] = hex_srgb(0x9E594B)


def part_pivots(spec: PersonSpec) -> dict[str, tuple[float, float, float]]:
    """Canonical Blender Z-up joint pivot positions for all 7 articulated rigid parts."""
    s = spec.height_m / 1.72
    # Place shoulder pivot anatomically inside the sloped deltoid silhouette (not bolted outside!)
    sx = spec.shoulder_w * 0.445
    sh_z = 1.315 * s
    el_dx = 0.046 * s
    el_y = -0.014 * s
    el_z = sh_z - 0.254 * s
    return {
        "Legs": (0.0, 0.0, round(0.84 * s, 5)),
        "Torso": (0.0, 0.0, round(0.89 * s, 5)),
        "Head": (0.0, 0.0, round(1.40 * s, 5)),
        "UpperArmL": (round(-sx, 5), 0.0, round(sh_z, 5)),
        "ForearmL": (round(-(sx + el_dx), 5), round(el_y, 5), round(el_z, 5)),
        "UpperArmR": (round(sx, 5), 0.0, round(sh_z, 5)),
        "ForearmR": (round(sx + el_dx, 5), round(el_y, 5), round(el_z, 5)),
    }


def hand_grip_local(spec: PersonSpec, side: int = 1) -> tuple[float, float, float]:
    """Exact local XYZ of the hand grip center relative to `ForearmL` (-1) or `ForearmR` (+1) pivot."""
    s = spec.height_m / 1.72
    sgn = 1.0 if side >= 0 else -1.0
    return (round(sgn * 0.008 * s, 5), round(0.068 * s, 5), round(-0.278 * s, 5))


def _build_legs(spec: PersonSpec, pivot: Vector) -> bmesh.types.BMesh:
    s = spec.height_m / 1.72
    bm = bmesh.new()
    rx_unit, ry_unit = Vector((1, 0, 0)), Vector((0, 1, 0))
    hip_z = pivot.z
    base_leg_x = spec.hip_w * 0.41
    spread = spec.stance_spread
    toe_rad = math.radians(spec.toe_out_deg)

    def leg_color(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        wz = p.z + hip_z
        if spec.sandals:
            if wz < 0.018 * s:
                return shade_travel_poster(spec.shoes, n, ao=0.90)
            if wz < 0.052 * s and (p.y > 0.032 * s or abs(p.y - 0.005 * s) < 0.014 * s):
                return shade_travel_poster(spec.shoes, n, ao=0.96)
            if wz < 0.38 * s:
                return shade_travel_poster(spec.skin, n, ao=0.98)
        else:
            if wz < 0.018 * s:
                return shade_travel_poster(hex_srgb(0xECE8DE), n, ao=0.92)
            if wz < 0.088 * s:
                return shade_travel_poster(spec.shoes, n, ao=0.97)
        if spec.shorts:
            if not spec.sandals and wz < 0.19 * s:
                return shade_travel_poster(spec.socks, n, ao=0.97)
            if wz < 0.49 * s:
                return shade_travel_poster(spec.skin, n, ao=0.98)
        if spec.skirt and wz < 0.36 * s:
            return shade_travel_poster(spec.skin if spec.sandals else spec.socks, n, ao=0.96)
        ao = 0.90 if wz > 0.72 * s and abs(p.x) < 0.05 * s else 0.98
        return shade_travel_poster(spec.pants, n, ao=ao)

    # Smooth sculpted pelvis / hips (or flowing A-line midi skirt when spec.skirt is True!)
    if spec.skirt:
        skirt_stations = [
            (0.360 * s, -0.004 * s, spec.hip_w * 1.10, spec.torso_depth * 0.74),
            (0.460 * s, -0.003 * s, spec.hip_w * 1.00, spec.torso_depth * 0.68),
            (0.580 * s, -0.002 * s, spec.hip_w * 0.90, spec.torso_depth * 0.62),
            (0.710 * s, -0.001 * s, spec.hip_w * 0.80, spec.torso_depth * 0.54),
            (0.820 * s, 0.000 * s, spec.hip_w * 0.73, spec.torso_depth * 0.48),
            (0.905 * s, 0.000 * s, spec.hip_w * 0.62, spec.torso_depth * 0.42),
            (0.955 * s, 0.000 * s, spec.hip_w * 0.48, spec.torso_depth * 0.34),
        ]
        sk_rings = [
            make_ellipse_ring(Vector((0, y, z - hip_z)), rx_unit, ry_unit, rx, ry, 24, phase=math.pi / 24)
            for z, y, rx, ry in skirt_stations
        ]
        add_faceted_loft(
            bm,
            sk_rings,
            leg_color,
            start_tip=None,
            end_tip=Vector((0, 0, 0.970 * s - hip_z)),
            smooth=True,
        )
    else:
        pelvis_stations = [
            (0.720 * s, -0.005 * s, spec.hip_w * 0.54, spec.torso_depth * 0.37),
            (0.765 * s, -0.006 * s, spec.hip_w * 0.64, spec.torso_depth * 0.43),
            (0.815 * s, -0.006 * s, spec.hip_w * 0.67, spec.torso_depth * 0.45),
            (0.865 * s, -0.004 * s, spec.hip_w * 0.65, spec.torso_depth * 0.44),
            (0.915 * s, -0.001 * s, spec.hip_w * 0.56, spec.torso_depth * 0.39),
            (0.955 * s, 0.000 * s, spec.hip_w * 0.46, spec.torso_depth * 0.33),
        ]
        p_rings = [
            make_ellipse_ring(
                Vector((0, y, z - hip_z)),
                rx_unit,
                ry_unit,
                rx,
                ry,
                20,
                front_flat=0.05,
                back_flat=0.02,
                phase=math.pi / 20,
            )
            for z, y, rx, ry in pelvis_stations
        ]
        add_faceted_loft(
            bm,
            p_rings,
            leg_color,
            start_tip=Vector((0, -0.005 * s, 0.695 * s - hip_z)),
            end_tip=Vector((0, 0, 0.970 * s - hip_z)),
            smooth=True,
        )

    # Relaxed grounded stance legs + outward-splayed rounded shoes at exact Z = 0.0
    for side in (-1.0, 1.0):
        # Smooth hip -> angled thigh -> relaxed subtly-bent knee -> athletic calf -> grounded ankle
        def _lx(frac: float) -> float:
            return side * base_leg_x * (0.82 + (spread - 0.82) * frac)

        stations = [
            (0.825 * s, _lx(0.00), -0.004 * s, 0.068 * s, 0.075 * s),
            (0.735 * s, _lx(0.14), -0.002 * s, 0.067 * s, 0.073 * s),
            (0.615 * s, _lx(0.32), 0.006 * s, 0.061 * s, 0.066 * s),
            (0.485 * s, _lx(0.52), 0.015 * s, 0.053 * s, 0.056 * s),  # Relaxed knee ease
            (0.395 * s, _lx(0.64), 0.006 * s, 0.051 * s, 0.054 * s),
            (0.295 * s, _lx(0.78), -0.008 * s, 0.054 * s, 0.058 * s), # Calf curve
            (0.195 * s, _lx(0.90), -0.008 * s, 0.044 * s, 0.047 * s),
            (0.125 * s, _lx(0.97), -0.004 * s, 0.039 * s, 0.042 * s),
            (0.080 * s, _lx(1.00), 0.000 * s, 0.041 * s, 0.045 * s),  # Ankle into shoe
        ]
        rings = [
            make_ellipse_ring(Vector((x, y, z - hip_z)), rx_unit, ry_unit, rx, ry, 16, phase=math.pi / 16)
            for z, x, y, rx, ry in stations
        ]
        add_faceted_loft(
            bm,
            rings,
            leg_color,
            start_tip=Vector((_lx(-0.08), -0.004 * s, 0.865 * s - hip_z)),
            end_tip=None,
            smooth=True,
        )

        # Outward-splayed shoe/boot with exact flat sole at Z = 0.0 (local z = -hip_z)
        fx = _lx(1.00)
        rot_z = Euler((0.0, 0.0, -side * toe_rad), "XYZ").to_matrix()
        srx = rot_z @ rx_unit
        sry = rot_z @ ry_unit
        shoe_stations = [
            (0.000, 0.038 * s, 0.046 * s, 0.114 * s),       # Flat sole at Z = 0.0
            (0.014 * s, 0.041 * s, 0.049 * s, 0.119 * s),   # Midsole bumper
            (0.036 * s, 0.036 * s, 0.047 * s, 0.109 * s),   # Rounded toe box
            (0.060 * s, 0.022 * s, 0.044 * s, 0.082 * s),   # Instep slope
            (0.088 * s, 0.003 * s, 0.043 * s, 0.054 * s),   # Ankle collar
        ]
        s_rings = [
            make_ellipse_ring(
                Vector((fx, 0.0, z - hip_z)) + sry * dy,
                srx,
                sry,
                rx,
                ry,
                16,
                back_flat=0.08,
                phase=math.pi / 16,
            )
            for z, dy, rx, ry in shoe_stations
        ]
        add_faceted_loft(bm, s_rings, leg_color, start_tip=None, end_tip=None, smooth=True)

    return bm


def _build_torso(spec: PersonSpec, pivot: Vector) -> bmesh.types.BMesh:
    s = spec.height_m / 1.72
    bm = bmesh.new()
    rx_unit, ry_unit = Vector((1, 0, 0)), Vector((0, 1, 0))
    wz0 = pivot.z
    fl = spec.jacket_flare
    wt = spec.waist_taper

    def torso_color(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        wz = p.z + wz0
        if wz < 0.895 * s or wz > 1.385 * s:
            return shade_travel_poster(spec.shirt_trim, n, ao=0.96)
        if spec.chest_stripe and 1.175 * s <= wz <= 1.230 * s:
            return shade_travel_poster(spec.shirt_trim, n, ao=0.99)
        return shade_travel_poster(spec.shirt_main, n, ao=0.98)

    # Natural S-curve human torso: hip tuck -> waist taper -> ribcage -> chest fullness -> sloping trapezius -> neck collar
    # Sloping shoulders eliminate the flat wooden-soldier nutcracker shelf!
    stations = [
        (0.800 * s, -0.005 * s, spec.hip_w * 0.56, spec.torso_depth * 0.39),
        (0.855 * s, -0.005 * s, spec.hip_w * 0.77 * fl, spec.torso_depth * 0.51 * fl),
        (0.930 * s, -0.003 * s, spec.hip_w * 0.68 * wt * fl, spec.torso_depth * 0.46 * (0.85 + 0.15 * wt) * fl),
        (1.015 * s, 0.001 * s, spec.hip_w * 0.66 * wt * fl + spec.shoulder_w * 0.07, spec.torso_depth * 0.47 * (0.80 + 0.20 * fl)),
        (1.105 * s, 0.008 * s, spec.shoulder_w * 0.415 * (0.76 + 0.24 * fl), spec.torso_depth * 0.52 * (0.80 + 0.20 * fl)),
        (1.185 * s, 0.013 * s, spec.shoulder_w * 0.450 * (0.82 + 0.18 * fl), spec.torso_depth * 0.54),
        (1.255 * s, 0.012 * s, spec.shoulder_w * 0.468, spec.torso_depth * 0.52),
        (1.310 * s, 0.007 * s, spec.shoulder_w * 0.455, spec.torso_depth * 0.46),  # Smooth natural shoulder taper
        (1.352 * s, 0.004 * s, spec.shoulder_w * 0.370, spec.torso_depth * 0.39),  # Sloping trapezius
        (1.385 * s, 0.003 * s, spec.shoulder_w * 0.245, spec.torso_depth * 0.31),  # Upper trapezius into neck
        (1.412 * s, 0.004 * s, 0.074 * s, 0.074 * s),                              # Natural collar base
        (1.430 * s, 0.004 * s, 0.056 * s, 0.056 * s),
    ]
    rings = [
        make_ellipse_ring(
            Vector((0, y, z - wz0)),
            rx_unit,
            ry_unit,
            rx,
            ry,
            22,
            front_flat=0.05,
            back_flat=0.06,
            phase=math.pi / 22,
        )
        for z, y, rx, ry in stations
    ]
    add_faceted_loft(
        bm,
        rings,
        torso_color,
        start_tip=Vector((0, -0.005 * s, 0.775 * s - wz0)),
        end_tip=Vector((0, 0.004 * s, 1.440 * s - wz0)),
        smooth=True,
    )
    return bm


def _add_fan_sunglasses(bm: bmesh.types.BMesh, hs: float) -> None:
    """Sleek curved panoramic cycling sunglasses scaled by head_scale `hs`."""
    lens_fn = lambda p, n: shade_travel_poster(hex_srgb(0x1E2530), n, ao=0.92, min_lum=0.14)
    rim_fn = lambda p, n: shade_travel_poster(hex_srgb(0x2D3542), n, ao=0.95, min_lum=0.18)

    n_c = 15
    n_r = 4
    half_w = 0.080 * hs
    wrap_back = 0.048 * hs
    y_front = 0.107 * hs
    z_mid = 0.147 * hs
    thick = 0.005 * hs
    outer_g: list[list[Vector]] = []
    inner_g: list[list[Vector]] = []
    for r in range(n_r):
        vr = r / (n_r - 1)
        ro: list[Vector] = []
        ri: list[Vector] = []
        for c in range(n_c):
            ut = -1.0 + 2.0 * (c / (n_c - 1))
            ang = ut * 1.15
            x = math.sin(ang) * half_w
            y = y_front - (1.0 - math.cos(ang)) * wrap_back
            nose_cut = 0.009 * hs * math.exp(-((ut * 4.0) ** 2))
            z_bot = (z_mid - 0.017 * hs) + nose_cut + 0.006 * hs * (ut * ut)
            z_top = (z_mid + 0.018 * hs) - 0.003 * hs * (ut * ut)
            z = z_bot + (z_top - z_bot) * vr
            nx, ny = math.sin(ang), math.cos(ang)
            bow = 0.003 * hs * math.sin(vr * math.pi)
            ro.append(Vector((x + nx * bow, y + ny * bow, z)))
            ri.append(Vector((x - nx * thick, y - ny * thick, z)))
        outer_g.append(ro)
        inner_g.append(ri)
    add_open_grid_shell(bm, outer_g, inner_g, lens_fn, smooth=True)

    rim_o: list[list[Vector]] = []
    rim_i: list[list[Vector]] = []
    for r in range(3):
        vr = r / 2.0
        ro = []
        ri = []
        for c in range(n_c):
            ut = -1.0 + 2.0 * (c / (n_c - 1))
            ang = ut * 1.18
            x = math.sin(ang) * (half_w + 0.002 * hs)
            y = (y_front + 0.002 * hs) - (1.0 - math.cos(ang)) * (wrap_back + 0.002 * hs)
            z = (z_mid + 0.015 * hs) - 0.003 * hs * (ut * ut) + vr * 0.006 * hs
            nx, ny = math.sin(ang), math.cos(ang)
            ro.append(Vector((x + nx * 0.002 * hs, y + ny * 0.002 * hs, z)))
            ri.append(Vector((x - nx * 0.006 * hs, y - ny * 0.006 * hs, z)))
        rim_o.append(ro)
        rim_i.append(ri)
    add_open_grid_shell(bm, rim_o, rim_i, rim_fn, smooth=True)

    for side in (-1.0, 1.0):
        add_capsule(
            bm,
            Vector((side * 0.072 * hs, 0.068 * hs, z_mid + 0.012 * hs)),
            Vector((side * 0.084 * hs, -0.005 * hs, 0.144 * hs)),
            0.0042 * hs,
            0.0036 * hs,
            segs=8,
            color_fn=rim_fn,
            smooth=True,
        )


def _add_round_glasses(bm: bmesh.types.BMesh, hs: float) -> None:
    """Friendly round wire-rim spectacles."""
    frame_fn = lambda p, n: shade_travel_poster(hex_srgb(0x3B302A), n, ao=0.95, min_lum=0.18)
    z_eye = 0.148 * hs
    y_frame = 0.107 * hs
    r_lens = 0.022 * hs
    for side in (-1.0, 1.0):
        cx = side * 0.032 * hs
        n_seg = 14
        for i in range(n_seg):
            a0 = 2.0 * math.pi * i / n_seg
            a1 = 2.0 * math.pi * (i + 1) / n_seg
            p0 = Vector((cx + math.cos(a0) * r_lens, y_frame - 0.004 * hs * abs(math.cos(a0)), z_eye + math.sin(a0) * r_lens))
            p1 = Vector((cx + math.cos(a1) * r_lens, y_frame - 0.004 * hs * abs(math.cos(a1)), z_eye + math.sin(a1) * r_lens))
            add_capsule(bm, p0, p1, 0.0030 * hs, 0.0030 * hs, segs=6, color_fn=frame_fn, smooth=True)
        add_capsule(
            bm,
            Vector((cx + side * r_lens, y_frame - 0.004 * hs, z_eye + 0.004 * hs)),
            Vector((side * 0.084 * hs, -0.004 * hs, 0.142 * hs)),
            0.0028 * hs,
            0.0024 * hs,
            segs=6,
            color_fn=frame_fn,
            smooth=True,
        )
    add_capsule(
        bm,
        Vector((-0.011 * hs, y_frame, z_eye + 0.003 * hs)),
        Vector((0.011 * hs, y_frame, z_eye + 0.003 * hs)),
        0.0030 * hs,
        0.0030 * hs,
        segs=6,
        color_fn=frame_fn,
        smooth=True,
    )


def _add_hair_style(bm: bmesh.types.BMesh, spec: PersonSpec, hs: float, hair_fn) -> None:
    """Rich library of sculpted natural hair styles (`crop`, `fringe`, `bob`, `ponytail_base`, `bun`, `curly`, `hat_tuck`)."""
    rx_unit, ry_unit = Vector((1, 0, 0)), Vector((0, 1, 0))
    style = spec.hair_style

    # Base cranial hair shell shared cleanly by most styles
    base_stations = [
        (0.098 * hs, -0.044 * hs, 0.064 * hs, 0.050 * hs),
        (0.128 * hs, -0.036 * hs, 0.081 * hs, 0.067 * hs),
        (0.160 * hs, -0.022 * hs, 0.091 * hs, 0.087 * hs),
        (0.192 * hs, -0.008 * hs, 0.095 * hs, 0.102 * hs),
        (0.224 * hs, -0.008 * hs, 0.089 * hs, 0.098 * hs),
        (0.252 * hs, -0.008 * hs, 0.068 * hs, 0.076 * hs),
        (0.268 * hs, -0.008 * hs, 0.034 * hs, 0.038 * hs),
    ]
    if style == "hat_tuck":
        # Slimmer crown cap so hats sit naturally low without clipping, with hair peeking at temples & nape
        base_stations = [
            (0.096 * hs, -0.044 * hs, 0.066 * hs, 0.052 * hs),
            (0.128 * hs, -0.036 * hs, 0.082 * hs, 0.068 * hs),
            (0.162 * hs, -0.020 * hs, 0.089 * hs, 0.085 * hs),
            (0.192 * hs, -0.010 * hs, 0.088 * hs, 0.094 * hs),
            (0.224 * hs, -0.008 * hs, 0.078 * hs, 0.086 * hs),
            (0.248 * hs, -0.008 * hs, 0.052 * hs, 0.058 * hs),
        ]
    h_rings = [
        make_ellipse_ring(Vector((0.0, y, z)), rx_unit, ry_unit, rx, ry, 24, phase=math.pi / 24)
        for z, y, rx, ry in base_stations
    ]
    add_faceted_loft(
        bm,
        h_rings,
        hair_fn,
        start_tip=Vector((0.0, -0.044 * hs, 0.086 * hs)),
        end_tip=Vector((0.0, -0.008 * hs, base_stations[-1][0] + 0.008 * hs)),
        smooth=True,
    )

    if style == "crop":
        # Soft side-swept top wave + neat sideburns
        add_faceted_sphere(
            bm,
            Vector((-0.014 * hs, 0.028 * hs, 0.236 * hs)),
            0.076 * hs,
            0.068 * hs,
            0.042 * hs,
            hair_fn,
            subdivisions=2,
            rot_euler=(math.radians(-12.0), math.radians(10.0), math.radians(-14.0)),
            smooth=True,
        )
        for side in (-1.0, 1.0):
            add_capsule(
                bm,
                Vector((side * 0.083 * hs, 0.014 * hs, 0.172 * hs)),
                Vector((side * 0.080 * hs, 0.016 * hs, 0.138 * hs)),
                0.011 * hs,
                0.007 * hs,
                segs=8,
                color_fn=hair_fn,
                smooth=True,
            )
    elif style == "fringe":
        # Fuller tousled swept bangs across brow & layered locks at temples
        add_faceted_sphere(
            bm,
            Vector((0.016 * hs, 0.048 * hs, 0.228 * hs)),
            0.084 * hs,
            0.066 * hs,
            0.048 * hs,
            hair_fn,
            subdivisions=2,
            rot_euler=(math.radians(14.0), math.radians(-12.0), math.radians(18.0)),
            smooth=True,
        )
        add_faceted_sphere(
            bm,
            Vector((-0.046 * hs, 0.046 * hs, 0.206 * hs)),
            0.048 * hs,
            0.054 * hs,
            0.042 * hs,
            hair_fn,
            subdivisions=2,
            rot_euler=(math.radians(8.0), math.radians(15.0), 0.0),
            smooth=True,
        )
        for side in (-1.0, 1.0):
            add_capsule(
                bm,
                Vector((side * 0.084 * hs, 0.018 * hs, 0.178 * hs)),
                Vector((side * 0.084 * hs, 0.006 * hs, 0.118 * hs)),
                0.016 * hs,
                0.011 * hs,
                segs=8,
                color_fn=hair_fn,
                smooth=True,
            )
    elif style == "bob":
        # Warm chin-length curved bob sweeping around cheeks and nape
        bob_stations = [
            (0.058 * hs, -0.020 * hs, 0.098 * hs, 0.092 * hs),
            (0.102 * hs, -0.018 * hs, 0.108 * hs, 0.104 * hs),
            (0.156 * hs, -0.014 * hs, 0.106 * hs, 0.106 * hs),
            (0.204 * hs, -0.010 * hs, 0.099 * hs, 0.105 * hs),
        ]
        # Build left & right cheek curtains framing the face so face stays open in +Y
        for side in (-1.0, 1.0):
            add_capsule(
                bm,
                Vector((side * 0.086 * hs, 0.018 * hs, 0.194 * hs)),
                Vector((side * 0.088 * hs, 0.022 * hs, 0.072 * hs)),
                0.026 * hs,
                0.022 * hs,
                segs=10,
                color_fn=hair_fn,
                smooth=True,
            )
            add_capsule(
                bm,
                Vector((side * 0.074 * hs, -0.042 * hs, 0.178 * hs)),
                Vector((side * 0.068 * hs, -0.054 * hs, 0.064 * hs)),
                0.032 * hs,
                0.026 * hs,
                segs=10,
                color_fn=hair_fn,
                smooth=True,
            )
        add_faceted_sphere(
            bm,
            Vector((0.0, -0.062 * hs, 0.115 * hs)),
            0.082 * hs,
            0.046 * hs,
            0.068 * hs,
            hair_fn,
            subdivisions=2,
            smooth=True,
        )
        # Soft side-part bangs tucked cleanly below sun hat brim
        add_faceted_sphere(
            bm,
            Vector((-0.026 * hs, 0.052 * hs, 0.196 * hs)),
            0.060 * hs,
            0.044 * hs,
            0.028 * hs,
            hair_fn,
            subdivisions=2,
            rot_euler=(math.radians(8.0), math.radians(10.0), math.radians(-16.0)),
            smooth=True,
        )
    elif style == "ponytail_base":
        # Sleek side-parted front wisps framing face nicely (ponytail itself added in pp_fans.py)
        for side in (-1.0, 1.0):
            add_faceted_sphere(
                bm,
                Vector((side * 0.038 * hs, 0.054 * hs, 0.212 * hs)),
                0.052 * hs,
                0.046 * hs,
                0.032 * hs,
                hair_fn,
                subdivisions=2,
                rot_euler=(math.radians(10.0), -side * math.radians(14.0), side * math.radians(14.0)),
                smooth=True,
            )
    elif style == "bun":
        # Soft parted waves + cozy sculpted chignon bun at back of head (-Y)
        for side in (-1.0, 1.0):
            add_faceted_sphere(
                bm,
                Vector((side * 0.044 * hs, 0.042 * hs, 0.216 * hs)),
                0.056 * hs,
                0.052 * hs,
                0.036 * hs,
                hair_fn,
                subdivisions=2,
                rot_euler=(math.radians(6.0), -side * math.radians(12.0), 0.0),
                smooth=True,
            )
        add_faceted_sphere(
            bm,
            Vector((0.0, -0.118 * hs, 0.168 * hs)),
            0.046 * hs,
            0.042 * hs,
            0.044 * hs,
            hair_fn,
            subdivisions=2,
            smooth=True,
        )
    elif style == "curly":
        # Voluminous playful multi-puff sculpted curls around forehead, temples, crown, and back
        puffs = [
            (0.0, 0.054, 0.228, 0.052, 0.046, 0.044),
            (-0.056, 0.044, 0.218, 0.048, 0.046, 0.044),
            (0.056, 0.044, 0.218, 0.048, 0.046, 0.044),
            (-0.088, 0.008, 0.188, 0.044, 0.048, 0.046),
            (0.088, 0.008, 0.188, 0.044, 0.048, 0.046),
            (-0.068, -0.052, 0.224, 0.054, 0.054, 0.050),
            (0.068, -0.052, 0.224, 0.054, 0.054, 0.050),
            (0.0, -0.012, 0.264, 0.068, 0.064, 0.048),
            (0.0, -0.082, 0.184, 0.064, 0.054, 0.056),
            (-0.072, -0.058, 0.146, 0.044, 0.044, 0.044),
            (0.072, -0.058, 0.146, 0.044, 0.044, 0.044),
        ]
        for px, py, pz, rx, ry, rz in puffs:
            add_faceted_sphere(
                bm,
                Vector((px * hs, py * hs, pz * hs)),
                rx * hs,
                ry * hs,
                rz * hs,
                hair_fn,
                subdivisions=2,
                smooth=True,
            )


def _build_head(spec: PersonSpec, pivot: Vector) -> bmesh.types.BMesh:
    s = spec.height_m / 1.72
    hs = s * spec.head_scale
    bm = bmesh.new()
    rx_unit, ry_unit = Vector((1, 0, 0)), Vector((0, 1, 0))

    def skin_fn(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        # Subtle warm rosy cheek blush + gentle under-chin/neck ambient occlusion
        ao = 0.92 if p.z < 0.035 * hs else 1.0
        rgb = spec.skin
        if p.y > 0.062 * hs and 0.095 * hs < p.z < 0.136 * hs and 0.024 * hs < abs(p.x) < 0.072 * hs:
            blush = 0.16 * max(0.0, 1.0 - abs(abs(p.x) - 0.048 * hs) / (0.026 * hs))
            rgb = (
                clamp01(rgb[0] * (1.0 - blush) + 0.90 * blush),
                clamp01(rgb[1] * (1.0 - blush) + 0.50 * blush),
                clamp01(rgb[2] * (1.0 - blush) + 0.48 * blush),
            )
        return shade_travel_poster(rgb, n, ao=ao)

    hair_fn = lambda p, n: shade_travel_poster(spec.hair, n, ao=0.97)
    sclera_fn = lambda p, n: shade_travel_poster(hex_srgb(0xF6F3EC), n, ao=0.99)
    eye_fn = lambda p, n: shade_travel_poster(spec.eyes, n, ao=0.88, min_lum=0.14)
    lip_fn = lambda p, n: shade_travel_poster(spec.lips, n, ao=0.96)

    # Shorter natural anatomical neck tucked seamlessly into Torso (kills tall nutcracker peg neck!)
    neck_rings = [
        make_ellipse_ring(Vector((0, -0.002 * hs, -0.065 * s)), rx_unit, ry_unit, 0.046 * hs, 0.046 * hs, 16),
        make_ellipse_ring(Vector((0, 0.002 * hs, -0.012 * s)), rx_unit, ry_unit, 0.045 * hs, 0.046 * hs, 16),
        make_ellipse_ring(Vector((0, 0.006 * hs, 0.030 * hs)), rx_unit, ry_unit, 0.046 * hs, 0.048 * hs, 16),
        make_ellipse_ring(Vector((0, 0.010 * hs, 0.064 * hs)), rx_unit, ry_unit, 0.048 * hs, 0.050 * hs, 16),
    ]
    add_faceted_loft(bm, neck_rings, skin_fn, start_tip=Vector((0, -0.002 * hs, -0.080 * s)), end_tip=None, smooth=True)

    # Unified 24-segment warm stylized human head seated naturally on neck (chin at 0.036*hs!)
    head_stations = [
        (0.038 * hs, 0.030 * hs, 0.028 * hs, 0.034 * hs, 0.34, 0.000),  # Rounded chin tip
        (0.054 * hs, 0.028 * hs, 0.050 * hs, 0.060 * hs, 0.25, 0.000),  # Lower chin/jaw
        (0.076 * hs, 0.024 * hs, 0.067 * hs, 0.078 * hs, 0.15, 0.003),  # Jawline & smile
        (0.102 * hs, 0.018 * hs, 0.078 * hs, 0.088 * hs, 0.07, 0.007),  # Warm cheeks
        (0.130 * hs, 0.014 * hs, 0.084 * hs, 0.094 * hs, 0.02, 0.008),  # Cheekbones / nose bridge
        (0.158 * hs, 0.010 * hs, 0.087 * hs, 0.097 * hs, 0.00, 0.003),  # Eyes & brow
        (0.188 * hs, 0.004 * hs, 0.086 * hs, 0.096 * hs, 0.00, 0.000),  # Forehead
        (0.218 * hs, -0.003 * hs, 0.079 * hs, 0.089 * hs, 0.00, 0.000), # Upper cranium
        (0.242 * hs, -0.006 * hs, 0.059 * hs, 0.068 * hs, 0.00, 0.000), # Crown taper
        (0.257 * hs, -0.008 * hs, 0.029 * hs, 0.033 * hs, 0.00, 0.000), # Top pole ring
    ]
    h_rings = [
        make_ellipse_ring(
            Vector((0, y, z)),
            rx_unit,
            ry_unit,
            rx,
            ry,
            24,
            front_flat=0.04,
            phase=math.pi / 24,
            jaw_taper=jt,
            cheek_flare=cf * hs,
        )
        for z, y, rx, ry, jt, cf in head_stations
    ]
    add_faceted_loft(
        bm,
        h_rings,
        skin_fn,
        start_tip=Vector((0, 0.028 * hs, 0.030 * hs)),
        end_tip=Vector((0, -0.008 * hs, 0.263 * hs)),
        smooth=True,
    )

    # Soft sculpted nose loft
    nose_stations = [
        (0.148 * hs, 0.085 * hs, 0.0075 * hs, 0.0095 * hs),
        (0.135 * hs, 0.097 * hs, 0.0085 * hs, 0.0105 * hs),
        (0.122 * hs, 0.108 * hs, 0.0110 * hs, 0.0125 * hs),
        (0.115 * hs, 0.105 * hs, 0.0080 * hs, 0.0085 * hs),
    ]
    n_rings = [
        make_ellipse_ring(Vector((0.0, y, z)), rx_unit, ry_unit, rx, ry, 12)
        for z, y, rx, ry in nose_stations
    ]
    add_faceted_loft(bm, n_rings, skin_fn, start_tip=None, end_tip=Vector((0.0, 0.102 * hs, 0.110 * hs)), smooth=True)

    # Smooth sculpted ears (±X)
    for side in (-1.0, 1.0):
        add_faceted_sphere(
            bm,
            Vector((side * 0.085 * hs, -0.004 * hs, 0.132 * hs)),
            0.012 * hs,
            0.020 * hs,
            0.027 * hs,
            skin_fn,
            subdivisions=2,
            rot_euler=(math.radians(-8.0), 0.0, side * math.radians(-16.0)),
            smooth=True,
        )

    # Eyewear or warm expressive friendly eyes (crisp sclera + iris) + eyebrows
    if spec.sunglasses:
        _add_fan_sunglasses(bm, hs)
    else:
        for side in (-1.0, 1.0):
            # Subtle white sclera backing + crisp warm dark iris (far livelier than dark pinprick dots!)
            add_faceted_sphere(
                bm,
                Vector((side * 0.032 * hs, 0.092 * hs, 0.146 * hs)),
                0.0155 * hs,
                0.0065 * hs,
                0.0115 * hs,
                sclera_fn,
                subdivisions=2,
                smooth=True,
            )
            add_faceted_sphere(
                bm,
                Vector((side * 0.031 * hs, 0.0965 * hs, 0.146 * hs)),
                0.0095 * hs,
                0.0055 * hs,
                0.0095 * hs,
                eye_fn,
                subdivisions=2,
                smooth=True,
            )
            # Soft arched cheerful eyebrows
            add_capsule(
                bm,
                Vector((side * 0.017 * hs, 0.098 * hs, 0.168 * hs)),
                Vector((side * 0.048 * hs, 0.088 * hs, 0.169 * hs)),
                0.0042 * hs,
                0.0033 * hs,
                segs=8,
                color_fn=hair_fn,
                smooth=True,
            )
        if spec.glasses:
            _add_round_glasses(bm, hs)

    # Warm smile or trimmed beard
    if spec.beard:
        beard_stations = [
            (0.031 * hs, 0.035 * hs, 0.038 * hs, 0.044 * hs, 0.24),
            (0.050 * hs, 0.033 * hs, 0.058 * hs, 0.068 * hs, 0.15),
            (0.072 * hs, 0.027 * hs, 0.072 * hs, 0.080 * hs, 0.08),
            (0.096 * hs, 0.018 * hs, 0.080 * hs, 0.082 * hs, 0.03),
            (0.114 * hs, 0.006 * hs, 0.082 * hs, 0.068 * hs, 0.00),
        ]
        bd_rings = [
            make_ellipse_ring(Vector((0.0, y, z)), rx_unit, ry_unit, rx, ry, 20, jaw_taper=jt)
            for z, y, rx, ry, jt in beard_stations
        ]
        add_faceted_loft(bm, bd_rings, hair_fn, start_tip=Vector((0.0, 0.035 * hs, 0.024 * hs)), end_tip=None, smooth=True)
        for side in (-1.0, 1.0):
            add_capsule(
                bm,
                Vector((0.0, 0.105 * hs, 0.096 * hs)),
                Vector((side * 0.032 * hs, 0.092 * hs, 0.086 * hs)),
                0.0085 * hs,
                0.0065 * hs,
                segs=8,
                color_fn=hair_fn,
                smooth=True,
            )
    else:
        p_l = Vector((-0.023 * hs, 0.094 * hs, 0.088 * hs))
        p_c = Vector((0.0, 0.102 * hs, 0.082 * hs))
        p_r = Vector((0.023 * hs, 0.094 * hs, 0.088 * hs))
        add_capsule(bm, p_l, p_c, 0.0038 * hs, 0.0048 * hs, segs=8, color_fn=lip_fn, smooth=True)
        add_capsule(bm, p_c, p_r, 0.0048 * hs, 0.0038 * hs, segs=8, color_fn=lip_fn, smooth=True)

    _add_hair_style(bm, spec, hs, hair_fn)
    return bm


def _build_upper_arm(spec: PersonSpec, side: int) -> bmesh.types.BMesh:
    """Upper arm from shoulder pivot `(0, 0, 0)` to elbow hinge `(sgn*0.046*s, -0.014*s, -0.254*s)`."""
    s = spec.height_m / 1.72
    sgn = 1.0 if side >= 0 else -1.0
    bm = bmesh.new()
    sleeve_rgb = spec.sleeve_color if spec.sleeve_color is not None else spec.shirt_main

    def upper_color(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        if spec.sleeve_style == "sleeveless":
            return shade_travel_poster(spec.skin, n, ao=0.98)
        if spec.sleeve_style == "short":
            if p.z > -0.155 * s:
                return shade_travel_poster(sleeve_rgb, n, ao=0.98)
            if p.z > -0.178 * s:
                return shade_travel_poster(spec.shirt_trim, n, ao=0.97)
            return shade_travel_poster(spec.skin, n, ao=0.98)
        # "long" or "rolled": full upper arm is sleeved
        return shade_travel_poster(sleeve_rgb, n, ao=0.98)

    p_dome2 = Vector((-sgn * 0.008 * s, 0.002 * s, 0.036 * s))
    p_dome1 = Vector((-sgn * 0.005 * s, 0.002 * s, 0.020 * s))
    p_top = Vector((sgn * 0.001 * s, 0.001 * s, -0.004 * s))
    p_sh = Vector((sgn * 0.014 * s, -0.002 * s, -0.048 * s))
    p_el = Vector((sgn * 0.046 * s, -0.014 * s, -0.254 * s))
    path = [
        (p_dome2, 0.028 * s),
        (p_dome1, 0.044 * s),
        (p_top, 0.051 * s),
        (p_sh, 0.048 * s),
        (p_sh.lerp(p_el, 0.35), 0.044 * s),
        (p_sh.lerp(p_el, 0.72), 0.040 * s),
        (p_el, 0.038 * s),
        (p_el + Vector((sgn * 0.002 * s, -0.002 * s, -0.020 * s)), 0.031 * s),
    ]
    rings: list[list[Vector]] = []
    for idx, (pt, rad) in enumerate(path):
        if idx == 0:
            fwd = (path[1][0] - pt).normalized()
        elif idx == len(path) - 1:
            fwd = (pt - path[idx - 1][0]).normalized()
        else:
            fwd = (path[idx + 1][0] - path[idx - 1][0]).normalized()
        ref = Vector((0.0, 1.0, 0.0))
        u = fwd.cross(ref).normalized()
        v = fwd.cross(u).normalized()
        rings.append(make_ellipse_ring(pt, u, v, rad, rad * 0.94, 16))
    add_faceted_loft(
        bm,
        rings,
        upper_color,
        start_tip=Vector((-sgn * 0.009 * s, 0.002 * s, 0.044 * s)),
        end_tip=p_el + Vector((sgn * 0.003 * s, -0.002 * s, -0.036 * s)),
        smooth=True,
    )
    # Spherical elbow joint ball embedded at exact elbow center so 0..130 deg flexion stays gap-free
    add_faceted_sphere(
        bm,
        p_el,
        0.039 * s,
        0.039 * s,
        0.039 * s,
        upper_color,
        subdivisions=2,
        smooth=True,
    )
    return bm


def _build_forearm(spec: PersonSpec, side: int) -> bmesh.types.BMesh:
    """Articulated forearm + sculpted hand rooted at the exact elbow pivot `(0, 0, 0)`."""
    s = spec.height_m / 1.72
    sgn = 1.0 if side >= 0 else -1.0
    bm = bmesh.new()
    sleeve_rgb = spec.sleeve_color if spec.sleeve_color is not None else spec.shirt_main

    def forearm_color(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        if spec.sleeve_style in ("sleeveless", "short"):
            return shade_travel_poster(spec.skin, n, ao=0.98)
        if spec.sleeve_style == "rolled":
            if p.z > -0.068 * s:
                return shade_travel_poster(sleeve_rgb, n, ao=0.98)
            if p.z > -0.095 * s:
                return shade_travel_poster(spec.shirt_trim, n, ao=0.96)
            return shade_travel_poster(spec.skin, n, ao=0.98)
        # Long sleeve down to wrist cuff
        if p.z > -0.195 * s:
            return shade_travel_poster(sleeve_rgb, n, ao=0.98)
        if p.z > -0.228 * s:
            return shade_travel_poster(spec.shirt_trim if spec.sleeve_color is None else sleeve_rgb, n, ao=0.95)
        return shade_travel_poster(spec.skin, n, ao=0.98)

    p_el_top = Vector((0.0, 0.0, 0.022 * s))
    p_el = Vector((0.0, 0.0, 0.0))
    p_mid = Vector((sgn * 0.004 * s, 0.024 * s, -0.095 * s))
    p_wr = Vector((sgn * 0.006 * s, 0.056 * s, -0.224 * s))
    p_palm_base = Vector((sgn * 0.007 * s, 0.064 * s, -0.256 * s))
    path = [
        (p_el_top, 0.026 * s),
        (p_el, 0.038 * s),
        (p_el.lerp(p_mid, 0.45), 0.038 * s),
        (p_mid, 0.035 * s),
        (p_mid.lerp(p_wr, 0.55), 0.030 * s),
        (p_wr, 0.025 * s),
        (p_palm_base, 0.024 * s),
    ]
    rings: list[list[Vector]] = []
    for idx, (pt, rad) in enumerate(path):
        if idx == 0:
            fwd = (path[1][0] - pt).normalized()
        elif idx == len(path) - 1:
            fwd = (pt - path[idx - 1][0]).normalized()
        else:
            fwd = (path[idx + 1][0] - path[idx - 1][0]).normalized()
        ref = Vector((0.0, 1.0, 0.0))
        u = fwd.cross(ref).normalized()
        v = fwd.cross(u).normalized()
        rings.append(make_ellipse_ring(pt, u, v, rad, rad * 0.94, 16))
    add_faceted_loft(
        bm,
        rings,
        forearm_color,
        start_tip=Vector((0.0, 0.0, 0.036 * s)),
        end_tip=p_palm_base + Vector((0.0, 0.004 * s, -0.015 * s)),
        smooth=True,
    )

    # Sculpted stylized hand: tapered palm wedge + curled fingers cushion + natural angled thumb
    grip = Vector(hand_grip_local(spec, side))
    skin_fn = lambda p, n: shade_travel_poster(spec.skin, n, ao=0.97)
    # Palm
    add_faceted_sphere(
        bm,
        grip + Vector((0.0, -0.002 * s, 0.010 * s)),
        0.024 * s,
        0.034 * s,
        0.036 * s,
        skin_fn,
        subdivisions=2,
        rot_euler=(math.radians(14.0), 0.0, 0.0),
        smooth=True,
    )
    # Slightly curled fingers block extending softly below palm
    add_faceted_sphere(
        bm,
        grip + Vector((-sgn * 0.004 * s, 0.012 * s, -0.022 * s)),
        0.021 * s,
        0.030 * s,
        0.030 * s,
        skin_fn,
        subdivisions=2,
        rot_euler=(math.radians(22.0), 0.0, 0.0),
        smooth=True,
    )
    # Natural angled thumb on inner side (-sgn * X, +Y)
    add_capsule(
        bm,
        grip + Vector((-sgn * 0.014 * s, 0.016 * s, 0.022 * s)),
        grip + Vector((-sgn * 0.025 * s, 0.032 * s, -0.004 * s)),
        0.0115 * s,
        0.0090 * s,
        segs=10,
        color_fn=skin_fn,
        smooth=True,
    )
    return bm


def build_base_person(
    spec: PersonSpec,
    mat: bpy.types.Material | None = None,
    prefix: str = "",
) -> dict[str, tuple[bmesh.types.BMesh, tuple[float, float, float]]]:
    """Build the 7 articulated rigid anatomical part BMesh geometries in each part's local space.
    Returns `dict[part_name -> (bm, pivot_blender_xyz)]` ready for Stage 2 outfit additions."""
    _ = (mat, prefix)
    pivs = part_pivots(spec)
    return {
        "Legs": (_build_legs(spec, Vector(pivs["Legs"])), pivs["Legs"]),
        "Torso": (_build_torso(spec, Vector(pivs["Torso"])), pivs["Torso"]),
        "Head": (_build_head(spec, Vector(pivs["Head"])), pivs["Head"]),
        "UpperArmL": (_build_upper_arm(spec, -1), pivs["UpperArmL"]),
        "ForearmL": (_build_forearm(spec, -1), pivs["ForearmL"]),
        "UpperArmR": (_build_upper_arm(spec, 1), pivs["UpperArmR"]),
        "ForearmR": (_build_forearm(spec, 1), pivs["ForearmR"]),
    }


def finalize_parts_to_objects(
    parts_dict: dict[str, tuple[bmesh.types.BMesh, tuple[float, float, float]]],
    mat: bpy.types.Material,
    name_prefix: str = "",
) -> list[bpy.types.Object]:
    """Triangulate, verify watertight manifoldness, and create 5 named Blender objects."""
    objs: list[bpy.types.Object] = []
    pfx = f"{name_prefix}__" if name_prefix else ""
    for pname in PART_NAMES:
        bm, pivot = parts_dict[pname]
        bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="FIXED")
        bad = [e for e in bm.edges if (not e.is_manifold) or len(e.link_faces) != 2]
        assert not bad, f"{name_prefix}.{pname}: {len(bad)} non-manifold edges"
        vol = bm.calc_volume(signed=True)
        assert vol > 0.0, f"{name_prefix}.{pname}: non-positive signed volume ({vol:.6f})"

        mesh = bpy.data.meshes.new(f"{pfx}{pname}_mesh")
        bm.to_mesh(mesh)
        bm.free()
        mesh.update()
        if mesh.color_attributes:
            mesh.color_attributes.active_color = mesh.color_attributes[0]
            mesh.color_attributes.render_color_index = 0

        obj = bpy.data.objects.new(f"{pfx}{pname}", mesh)
        obj["pp_part_name"] = pname
        obj.location = Vector(pivot)
        obj.rotation_euler = (0.0, 0.0, 0.0)
        obj.scale = (1.0, 1.0, 1.0)
        obj.data.materials.append(mat)
        bpy.context.collection.objects.link(obj)
        objs.append(obj)
    return objs


# ---------------------------------------------------------------------------
# Multi-part glTF export, verification, and manifest upsert
# ---------------------------------------------------------------------------


def export_fan_gltf(objs: list[bpy.types.Object], asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objs:
        obj.hide_render = False
        obj.hide_viewport = False
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]

    kw = dict(
        filepath=path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=False,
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

    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        img["uri"] = f"../textures/{TEX_NAME}"
        img["name"] = TEX_NAME
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = ROUGHNESS_MATTE
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}

    prefix = f"{asset_id}__"
    for node in doc.get("nodes", []):
        nname = node.get("name", "")
        if nname.startswith(prefix):
            node["name"] = nname[len(prefix) :]
        rot = node.get("rotation")
        if rot and max(abs(rot[0]), abs(rot[1]), abs(rot[2])) < 1e-5 and abs(abs(rot[3]) - 1.0) < 1e-5:
            node.pop("rotation", None)
        sc = node.get("scale")
        if sc and all(abs(v - 1.0) < 1e-5 for v in sc):
            node.pop("scale", None)
        if "translation" in node:
            node["translation"] = [round(v, 5) if abs(v) > 1e-6 else 0.0 for v in node["translation"]]

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


def _read_accessor(doc: dict, blob: bytes, index: int):
    acc = doc["accessors"][index]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    atype, ctype = acc["type"], acc["componentType"]
    if atype == "VEC3" and ctype == 5126:
        st = bv.get("byteStride") or 12
        return [struct.unpack_from("<3f", blob, start + i * st) for i in range(acc["count"])]
    if atype == "SCALAR" and ctype in (5123, 5125):
        fmt, sz = ("<H", 2) if ctype == 5123 else ("<I", 4)
        st = bv.get("byteStride") or sz
        return [struct.unpack_from(fmt, blob, start + i * st)[0] for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype in (5123, 5126):
        comps = 4 if atype == "VEC4" else 3
        if ctype == 5123:
            st = bv.get("byteStride") or (comps * 2)
            return [tuple(v / 65535.0 for v in struct.unpack_from(f"<{comps}H", blob, start + i * st)) for i in range(acc["count"])]
        st = bv.get("byteStride") or (comps * 4)
        return [struct.unpack_from(f"<{comps}f", blob, start + i * st) for i in range(acc["count"])]
    raise RuntimeError(f"Unsupported accessor {atype}/{ctype}")


def verify_fan_gltf(path: str, asset_id: str, tri_range: tuple[int, int] = (500, 2800)) -> dict:
    """Verify exported 7-part articulated fan glTF against Penguin Pass contracts."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    nodes = doc.get("nodes", [])
    node_names = [n.get("name") for n in nodes]
    assert set(node_names) == set(PART_NAMES) and len(nodes) == len(PART_NAMES), (
        f"{asset_id}: expected exact {len(PART_NAMES)} parts {PART_NAMES}, got {node_names}"
    )

    assert len(doc.get("materials", [])) == 1
    mat = doc["materials"][0]
    pbr = mat["pbrMetallicRoughness"]
    assert mat.get("alphaMode") == "OPAQUE" and mat.get("doubleSided") is False
    assert pbr["metallicFactor"] == 0.0 and abs(pbr["roughnessFactor"] - ROUGHNESS_MATTE) < 1e-4
    assert mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor") == 0.0
    assert doc["images"][0]["uri"] == f"../textures/{TEX_NAME}"

    mins, maxs = [math.inf] * 3, [-math.inf] * 3
    max_r, total_tris, c0_min, c0_max = 0.0, 0, 1.0, 0.0
    pivots: dict[str, list[float]] = {}

    for node in nodes:
        pname = node["name"]
        for forbidden in ("rotation", "scale", "matrix"):
            assert forbidden not in node, f"{asset_id}.{pname}: unexpected {forbidden}"
        tx, ty, tz = node.get("translation", [0.0, 0.0, 0.0])
        pivots[pname] = [round(tx, 4), round(ty, 4), round(tz, 4)]

        for prim in doc["meshes"][node["mesh"]]["primitives"]:
            attrs = prim["attributes"]
            assert "COLOR_0" in attrs and "COLOR_1" not in attrs
            positions = _read_accessor(doc, blob, attrs["POSITION"])
            indices = _read_accessor(doc, blob, prim["indices"])
            colors = _read_accessor(doc, blob, attrs["COLOR_0"])
            for x, y, z in positions:
                wx, wy, wz = x + tx, y + ty, z + tz
                mins[0], mins[1], mins[2] = min(mins[0], wx), min(mins[1], wy), min(mins[2], wz)
                maxs[0], maxs[1], maxs[2] = max(maxs[0], wx), max(maxs[1], wy), max(maxs[2], wz)
                max_r = max(max_r, math.hypot(wx, wz))
            for c in colors:
                c0_min = min(c0_min, min(c[:3]))
                c0_max = max(c0_max, max(c[:3]))
            total_tris += len(indices) // 3

    assert tri_range[0] <= total_tris <= tri_range[1], f"{asset_id}: tris={total_tris} outside {tri_range}"
    assert -0.02 <= mins[1] <= 0.02, f"{asset_id}: min_y={mins[1]:.4f} not grounded"
    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    return dict(
        id=asset_id,
        triangles=total_tris,
        height_m=size[1],
        footprint_radius_m=round(max_r, 3),
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_size_m=size,
        material_count=1,
        mesh_count=len(PART_NAMES),
        pivots=pivots,
        c0_min=round(c0_min, 4),
        c0_max=round(c0_max, 4),
        surfaces=[
            dict(
                material=mat["name"],
                triangles=total_tris,
                transparency="none",
                alpha_scissor_threshold=None,
                cull_disabled=False,
                vertex_color=True,
            )
        ],
    )


def upsert_manifest(entries: list[dict]) -> None:
    with open(MANIFEST_PATH, encoding="utf-8") as f:
        manifest = json.load(f)
    assets: list[dict] = manifest["assets"]
    by_id = {e["id"]: e for e in entries}
    seen: set[str] = set()
    for i, item in enumerate(assets):
        if item.get("id") in by_id:
            assets[i] = by_id[item["id"]]
            seen.add(item["id"])
    for e in entries:
        if e["id"] not in seen:
            assets.append(e)
    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")


# ---------------------------------------------------------------------------
# Reusable studio preview renderer (with 1.8m scale post & posed fan spawning)
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam.location = loc
    fwd = (target - loc).normalized()
    right = fwd.cross(Vector((0, 0, 1))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()


def spawn_posed_fan(
    parts: list[bpy.types.Object],
    prefix: str,
    world_pos: tuple[float, float, float],
    yaw_deg: float = 160.0,
    part_rotations: dict[str, tuple[float, float, float]] | None = None,
) -> list[bpy.types.Object]:
    """Instantiate a 7-part articulated fan with true parent-child hierarchy:
    Root -> Legs, Root -> Torso -> (Head, UpperArmL -> ForearmL, UpperArmR -> ForearmR)."""
    root = bpy.data.objects.new(f"{prefix}_root", None)
    root.location = world_pos
    root.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    bpy.context.collection.objects.link(root)

    created = [root]
    rots = part_rotations or {}
    by_name: dict[str, bpy.types.Object] = {}
    src_locs: dict[str, Vector] = {}
    for src in parts:
        pname = src.get("pp_part_name", src.name)
        dup = src.copy()
        dup.name = f"{prefix}_{pname}"
        rx, ry, rz = rots.get(pname, (0.0, 0.0, 0.0))
        dup.rotation_euler = (math.radians(rx), math.radians(ry), math.radians(rz))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        by_name[pname] = dup
        src_locs[pname] = src.location.copy()
        created.append(dup)

    parent_map = {
        "Legs": None,
        "Torso": None,
        "Head": "Torso",
        "UpperArmL": "Torso",
        "ForearmL": "UpperArmL",
        "UpperArmR": "Torso",
        "ForearmR": "UpperArmR",
    }
    for pname, dup in by_name.items():
        par_name = parent_map.get(pname)
        if par_name and par_name in by_name:
            dup.parent = by_name[par_name]
            dup.location = src_locs[pname] - src_locs[par_name]
        else:
            dup.parent = root
            dup.location = src_locs[pname]
    return created


def render_studio_scene(
    instances: list[tuple[list[bpy.types.Object], str, tuple[float, float, float], float, dict | None]],
    out_path: str,
    cam_loc: tuple[float, float, float],
    cam_target: tuple[float, float, float],
    width: int = 1200,
    height: int = 760,
    samples: int = 36,
    scale_post_x: float | None = 1.25,
) -> None:
    """Render posed fan instances on a Z=0 studio floor with optional 1.8m scale post."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("FanStudioWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.60, 0.75, 0.86, 1.0)
        bg.inputs[1].default_value = 0.85

    created: list[bpy.types.Object] = []
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.7
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(48), math.radians(8), math.radians(-30))
    created.append(sun)

    bpy.ops.object.light_add(type="AREA", location=(5.0, -8.0, 4.2))
    fill = bpy.context.active_object
    fill.data.energy = 280.0
    fill.data.size = 9.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(65), 0.0, math.radians(28))
    created.append(fill)

    bpy.ops.object.light_add(type="AREA", location=(-3.5, 7.0, 3.8))
    rim = bpy.context.active_object
    rim.data.energy = 130.0
    rim.data.size = 7.0
    rim.data.color = (1.0, 0.95, 0.88)
    rim.rotation_euler = (math.radians(-62), 0.0, math.radians(160))
    created.append(rim)

    mat_floor = _make_simple_mat("StudioFloor", (0.36, 0.44, 0.32, 1.0))
    bpy.ops.mesh.primitive_plane_add(size=24.0, location=(0.0, 0.0, 0.0))
    fl = bpy.context.active_object
    fl.data.materials.append(mat_floor)
    created.append(fl)

    if scale_post_x is not None:
        mat_post = _make_simple_mat("ScalePostOrange", (0.90, 0.36, 0.12, 1.0))
        mat_tick = _make_simple_mat("ScaleTickWhite", (0.95, 0.96, 0.98, 1.0))
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(scale_post_x, 0.0, 0.90))
        sp = bpy.context.active_object
        sp.scale = (0.07, 0.07, 1.80)
        sp.data.materials.append(mat_post)
        created.append(sp)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(scale_post_x, 0.0, 1.00))
        st = bpy.context.active_object
        st.scale = (0.085, 0.085, 0.035)
        st.data.materials.append(mat_tick)
        created.append(st)

    for parts, pfx, pos, yaw, rots in instances:
        created.extend(spawn_posed_fan(parts, pfx, pos, yaw, rots))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 50.0
    _aim_camera(cam, Vector(cam_loc), Vector(cam_target))
    scene.camera = cam
    created.append(cam)

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = samples
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} ({width}x{height}) with {eng}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    for o in created:
        if o and o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


# ---------------------------------------------------------------------------
# Standalone entry point: texture + neutral vs cheering studio preview
# ---------------------------------------------------------------------------


def main() -> int:
    clear_scene()
    tex_path = ensure_texture(force=True)
    mat = make_fan_material(tex_path)

    spec = PersonSpec()
    parts_dict = build_base_person(spec, mat, prefix="base")
    objs = finalize_parts_to_objects(parts_dict, mat, name_prefix="base")

    total_tris = sum(len(o.data.polygons) for o in objs)
    pivs = part_pivots(spec)
    print(f"BASE_PERSON: tris={total_tris} height_m={spec.height_m:.2f} pivots={json.dumps(pivs)}")
    print(f"  hand_grip_local L={hand_grip_local(spec, -1)} R={hand_grip_local(spec, 1)}")
    for o in objs:
        o.hide_render = True

    # Left: relaxed idle with natural 16 deg elbow bend
    # Right: dynamic bent-elbow cheering pose (Torso lean + Head turn + UpperArm + Forearm bend!)
    idle_rots = {
        "ForearmL": (16.0, 0.0, 0.0),
        "ForearmR": (18.0, 0.0, 0.0),
    }
    cheer_rots = {
        "Torso": (-5.0, 4.0, 8.0),
        "Head": (4.0, 0.0, 22.0),
        "UpperArmL": (32.0, -18.0, 12.0),
        "ForearmL": (92.0, 0.0, -14.0),
        "UpperArmR": (122.0, 24.0, 0.0),
        "ForearmR": (46.0, 0.0, 12.0),
    }
    preview_path = os.path.join(PREVIEW_DIR, "pp_fans_base.png")
    render_studio_scene(
        instances=[
            (objs, "neutral", (-0.62, 0.0, 0.0), 158.0, idle_rots),
            (objs, "cheering", (0.56, 0.0, 0.0), 158.0, cheer_rots),
        ],
        out_path=preview_path,
        cam_loc=(0.18, -4.35, 1.38),
        cam_target=(0.14, 0.0, 0.96),
        width=1200,
        height=760,
        samples=36,
        scale_post_x=1.42,
    )
    print("PP_FANS_BASE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
