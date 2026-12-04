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
MANIFEST_PATH = os.path.join(ROOT, "godot", "assets", "manifest.json")

TEX_NAME = "fan_fabric.png"
TEX_SIZE = 512
ROUGHNESS_MATTE = 0.96
TEX_MEAN_SRGB = 0.880  # Calibrates vertex colors against neutral fabric luma

PART_NAMES = ("Legs", "Torso", "Head", "ArmL", "ArmR")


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
    """Graphic Travel-Poster directional shading (sRGB vertex color for Blender).
    Compensates for `TEX_MEAN_SRGB`, keeps AO >= 0.56 and sRGB luma in [0.18, 0.88]."""
    nz = normal.z
    if nz >= 0.0:
        lift = 1.0 + 0.045 * (nz**0.85)
        r = target_srgb[0] * lift * 1.006
        g = target_srgb[1] * lift
        b = target_srgb[2] * lift * 0.988
    else:
        t = (-nz) ** 0.85
        shade = 1.0 - 0.22 * t
        r = target_srgb[0] * shade * (1.0 - 0.04 * t)
        g = target_srgb[1] * shade * (1.0 - 0.01 * t)
        b = target_srgb[2] * shade * (1.0 + 0.06 * t)

    ao_c = max(0.58, min(1.04, ao))
    r *= ao_c
    g *= ao_c
    b *= ao_c * (1.0 + 0.03 * (1.0 - min(1.0, ao_c)))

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
) -> None:
    vs = list(verts)
    exp = expected_normal.normalized() if expected_normal.length > 1e-8 else Vector((0, 0, 1))
    fn = _face_normal_verts(vs)
    if fn.dot(exp) < 0.0:
        vs.reverse()
        fn = -fn
    face = bm.faces.new(vs)
    face.material_index = 0
    face.smooth = False
    cen = sum((v.co for v in vs), Vector((0.0, 0.0, 0.0))) / len(vs)
    rgba = color_fn(cen, fn)
    for loop in face.loops:
        loop[uv_layer].uv = _uv_from_pos(loop.vert.co)
        loop[col_layer] = rgba


def shade_part_colors(bm: bmesh.types.BMesh, color_fn) -> None:
    """Apply flat-shaded UVs and `Col` vertex colors across every face in `bm`."""
    uv_layer, col_layer = _ensure_layers(bm)
    bm.faces.ensure_lookup_table()
    for face in bm.faces:
        face.smooth = False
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
) -> list[Vector]:
    pts: list[Vector] = []
    for i in range(n_sides):
        ang = phase + 2.0 * math.pi * i / n_sides
        ca, sa = math.cos(ang), math.sin(ang)
        x = ca * rx
        y = sa * ry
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
            _add_face_outward(bm, uv_layer, col_layer, quad, radial, color_fn)

    # Start cap
    r0, c0 = b_rings[0], centers[0]
    d0 = (c0 - centers[1]).normalized() if (c0 - centers[1]).length > 1e-6 else Vector((0, 0, -1))
    v_tip0 = bm.verts.new(start_tip if start_tip is not None else c0)
    for i in range(n_sides):
        j = (i + 1) % n_sides
        tri = [r0[j], r0[i], v_tip0]
        exp = ((r0[i].co + r0[j].co + v_tip0.co) / 3.0 - c0) * 0.65 + d0 * 0.65 if start_tip else d0
        _add_face_outward(bm, uv_layer, col_layer, tri, exp, color_fn)

    # End cap
    rn, cn = b_rings[-1], centers[-1]
    dn = (cn - centers[-2]).normalized() if (cn - centers[-2]).length > 1e-6 else Vector((0, 0, 1))
    v_tipn = bm.verts.new(end_tip if end_tip is not None else cn)
    for i in range(n_sides):
        j = (i + 1) % n_sides
        tri = [rn[i], rn[j], v_tipn]
        exp = ((rn[i].co + rn[j].co + v_tipn.co) / 3.0 - cn) * 0.65 + dn * 0.65 if end_tip else dn
        _add_face_outward(bm, uv_layer, col_layer, tri, exp, color_fn)


def add_capsule(
    bm: bmesh.types.BMesh,
    p0: Vector | tuple[float, float, float],
    p1: Vector | tuple[float, float, float],
    r0: float,
    r1: float,
    segs: int = 8,
    color_fn=None,
) -> None:
    """Watertight tapered capsule between `p0` and `p1` with rounded dome ends."""
    v0, v1 = Vector(p0), Vector(p1)
    axis = v1 - v0
    length = axis.length
    assert length > 1e-6
    fwd = axis / length
    ref = Vector((1.0, 0.0, 0.0)) if abs(fwd.x) < 0.85 else Vector((0.0, 1.0, 0.0))
    u = fwd.cross(ref).normalized()
    v = fwd.cross(u).normalized()

    rings: list[list[Vector]] = []
    # Start hemisphere ring + shaft ends + end hemisphere ring
    rings.append(make_ellipse_ring(v0 - fwd * (r0 * 0.55), u, v, r0 * 0.72, r0 * 0.72, segs))
    rings.append(make_ellipse_ring(v0, u, v, r0, r0, segs))
    rings.append(make_ellipse_ring(v1, u, v, r1, r1, segs))
    rings.append(make_ellipse_ring(v1 + fwd * (r1 * 0.55), u, v, r1 * 0.72, r1 * 0.72, segs))
    add_faceted_loft(
        bm,
        rings,
        color_fn,
        start_tip=v0 - fwd * r0,
        end_tip=v1 + fwd * r1,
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
) -> None:
    """Watertight flat-shaded faceted ellipsoid (`subdivisions=1`: 20 tris, `2`: 80 tris)."""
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
        _add_face_outward(bm, uv_layer, col_layer, vs, mid - c, color_fn)
    tmp.free()


# ---------------------------------------------------------------------------
# PersonSpec & base 5-part stylized human builder
# ---------------------------------------------------------------------------


@dataclass
class PersonSpec:
    height_m: float = 1.72
    shoulder_w: float = 0.42
    hip_w: float = 0.22
    torso_depth: float = 0.22
    jacket_flare: float = 1.0
    shorts: bool = False
    skin: tuple[float, float, float] = hex_srgb(0xE0AC88)
    pants: tuple[float, float, float] = hex_srgb(0x3B4D61)
    shoes: tuple[float, float, float] = hex_srgb(0x4E3D34)
    socks: tuple[float, float, float] = hex_srgb(0xE8E4D8)
    shirt_main: tuple[float, float, float] = hex_srgb(0xD45A38)
    shirt_trim: tuple[float, float, float] = hex_srgb(0xF0DEC4)
    eyes: tuple[float, float, float] = hex_srgb(0x2A2D34)
    hair: tuple[float, float, float] = hex_srgb(0x4E3829)


def part_pivots(spec: PersonSpec) -> dict[str, tuple[float, float, float]]:
    """Canonical Blender Z-up joint pivot positions for all 5 rigid parts."""
    s = spec.height_m / 1.72
    sx = spec.shoulder_w * 0.50
    return {
        "Legs": (0.0, 0.0, round(0.85 * s, 5)),
        "Torso": (0.0, 0.0, round(0.90 * s, 5)),
        "Head": (0.0, 0.0, round(1.42 * s, 5)),
        "ArmL": (round(-sx, 5), 0.0, round(1.34 * s, 5)),
        "ArmR": (round(sx, 5), 0.0, round(1.34 * s, 5)),
    }


def hand_grip_local(spec: PersonSpec, side: int = 1) -> tuple[float, float, float]:
    """Exact local XYZ of the closed fist center relative to `ArmL` (-1) or `ArmR` (+1) pivot."""
    s = spec.height_m / 1.72
    sgn = 1.0 if side >= 0 else -1.0
    return (round(sgn * 0.068 * s, 5), round(0.078 * s, 5), round(-0.555 * s, 5))


def _build_legs(spec: PersonSpec, pivot: Vector) -> bmesh.types.BMesh:
    s = spec.height_m / 1.72
    bm = bmesh.new()
    rx_unit, ry_unit = Vector((1, 0, 0)), Vector((0, 1, 0))
    hip_z = pivot.z
    leg_x = spec.hip_w * 0.44

    def leg_color(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        wz = p.z + hip_z
        if wz < 0.095 * s:
            return shade_travel_poster(spec.shoes, n, ao=0.88 if wz < 0.025 * s else 0.96)
        if spec.shorts:
            if wz < 0.20 * s:
                return shade_travel_poster(spec.socks, n, ao=0.96)
            if wz < 0.50 * s:
                return shade_travel_poster(spec.skin, n, ao=0.98)
        ao = 0.88 if wz > 0.72 * s and abs(p.x) < 0.05 * s else 0.98
        return shade_travel_poster(spec.pants, n, ao=ao)

    # Smooth pelvis / hip block enveloping both upper thighs and tucking inside Torso
    pelvis_stations = [
        (0.68 * s, spec.hip_w * 0.72, spec.torso_depth * 0.45),
        (0.76 * s, spec.hip_w * 0.76, spec.torso_depth * 0.48),
        (0.84 * s, spec.hip_w * 0.70, spec.torso_depth * 0.46),
        (0.90 * s, spec.hip_w * 0.58, spec.torso_depth * 0.40),
        (0.95 * s, spec.hip_w * 0.46, spec.torso_depth * 0.34),
    ]
    p_rings = [
        make_ellipse_ring(Vector((0, 0, z - hip_z)), rx_unit, ry_unit, rx, ry, 10, front_flat=0.06, back_flat=0.06, phase=math.pi / 10)
        for z, rx, ry in pelvis_stations
    ]
    add_faceted_loft(
        bm,
        p_rings,
        leg_color,
        start_tip=Vector((0, 0, 0.65 * s - hip_z)),
        end_tip=Vector((0, 0, 0.97 * s - hip_z)),
    )

    # Left and right legs + grounded chamfered boots/shoes resting cleanly at Z = 0.0
    for side in (-1.0, 1.0):
        # Leg column tucked inside pelvis at top, tapering cleanly to ankle
        stations = [
            (0.78 * s, side * (leg_x * 0.90), 0.000, 0.068 * s, 0.074 * s),
            (0.62 * s, side * (leg_x * 0.95), 0.004 * s, 0.064 * s, 0.069 * s),
            (0.46 * s, side * (leg_x * 0.99), 0.010 * s, 0.053 * s, 0.056 * s),  # Knee
            (0.30 * s, side * (leg_x * 1.02), -0.004 * s, 0.055 * s, 0.058 * s),  # Calf
            (0.16 * s, side * (leg_x * 1.04), -0.002 * s, 0.043 * s, 0.045 * s),
            (0.085 * s, side * (leg_x * 1.05), 0.002 * s, 0.042 * s, 0.046 * s),  # Ankle into shoe
        ]
        rings = [
            make_ellipse_ring(Vector((x, y, z - hip_z)), rx_unit, ry_unit, rx, ry, 8, phase=math.pi / 8)
            for z, x, y, rx, ry in stations
        ]
        add_faceted_loft(bm, rings, leg_color, start_tip=Vector((side * leg_x * 0.85, 0, 0.83 * s - hip_z)), end_tip=None)

        # Grounded chamfered shoe/boot with flat sole at exact Z = 0.0 (local z = -hip_z)
        fx = side * (leg_x * 1.05)
        shoe_stations = [
            (0.000, fx, 0.042 * s, 0.049 * s, 0.118 * s),       # Flat sole at Z = 0.0
            (0.024 * s, fx, 0.044 * s, 0.052 * s, 0.122 * s),   # Midsole bumper
            (0.058 * s, fx, 0.032 * s, 0.048 * s, 0.100 * s),   # Upper vamp
            (0.095 * s, fx, 0.004 * s, 0.046 * s, 0.056 * s),   # Ankle collar
        ]
        s_rings = [
            make_ellipse_ring(Vector((x, y, z - hip_z)), rx_unit, ry_unit, rx, ry, 8, back_flat=0.14, phase=math.pi / 8)
            for z, x, y, rx, ry in shoe_stations
        ]
        add_faceted_loft(bm, s_rings, leg_color, start_tip=None, end_tip=None)

    return bm


def _build_torso(spec: PersonSpec, pivot: Vector) -> bmesh.types.BMesh:
    s = spec.height_m / 1.72
    bm = bmesh.new()
    rx_unit, ry_unit = Vector((1, 0, 0)), Vector((0, 1, 0))
    wz0 = pivot.z
    fl = spec.jacket_flare

    def torso_color(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        wz = p.z + wz0
        if wz < 0.905 * s or wz > 1.41 * s:
            return shade_travel_poster(spec.shirt_trim, n, ao=0.95)
        if 1.19 * s <= wz <= 1.235 * s:
            return shade_travel_poster(spec.shirt_trim, n, ao=0.99)
        return shade_travel_poster(spec.shirt_main, n, ao=0.97)

    # Rounded hip tuck plug down to 0.81*s; jacket hem sits cleanly outside trousers at 0.87*s
    stations = [
        (0.81 * s, 0.0, spec.hip_w * 0.50, spec.torso_depth * 0.35),
        (0.865 * s, 0.0, spec.hip_w * 0.74 * fl, spec.torso_depth * 0.52 * fl),
        (0.96 * s, 0.0, spec.hip_w * 0.66 * fl, spec.torso_depth * 0.48 * fl),
        (1.13 * s, 0.006 * s, spec.shoulder_w * 0.43 * (0.65 + 0.35 * fl), spec.torso_depth * 0.53 * (0.7 + 0.3 * fl)),
        (1.28 * s, 0.008 * s, spec.shoulder_w * 0.50, spec.torso_depth * 0.53),
        (1.365 * s, 0.004 * s, spec.shoulder_w * 0.46, spec.torso_depth * 0.47),
        (1.425 * s, 0.002 * s, 0.098 * s, 0.092 * s),
        (1.455 * s, 0.002 * s, 0.072 * s, 0.072 * s),
    ]
    rings = [
        make_ellipse_ring(Vector((0, y, z - wz0)), rx_unit, ry_unit, rx, ry, 10, front_flat=0.08, back_flat=0.12, phase=math.pi / 10)
        for z, y, rx, ry in stations
    ]
    add_faceted_loft(
        bm,
        rings,
        torso_color,
        start_tip=Vector((0, 0, 0.785 * s - wz0)),
        end_tip=Vector((0, 0, 1.465 * s - wz0)),
    )
    return bm


def _build_head(spec: PersonSpec, pivot: Vector) -> bmesh.types.BMesh:
    s = spec.height_m / 1.72
    bm = bmesh.new()
    rx_unit, ry_unit = Vector((1, 0, 0)), Vector((0, 1, 0))

    skin_fn = lambda p, n: shade_travel_poster(spec.skin, n, ao=0.92 if p.z < 0.04 * s else 1.0)
    hair_fn = lambda p, n: shade_travel_poster(spec.hair, n, ao=0.96)
    eye_fn = lambda p, n: shade_travel_poster(spec.eyes, n, ao=0.90, min_lum=0.18)

    # Neck plug extending 0.07*s down into Torso so yaw/nod never reveals a gap
    neck_rings = [
        make_ellipse_ring(Vector((0, -0.004 * s, -0.07 * s)), rx_unit, ry_unit, 0.044 * s, 0.044 * s, 8),
        make_ellipse_ring(Vector((0, 0.0, 0.0)), rx_unit, ry_unit, 0.046 * s, 0.046 * s, 8),
        make_ellipse_ring(Vector((0, 0.004 * s, 0.075 * s)), rx_unit, ry_unit, 0.046 * s, 0.048 * s, 8),
    ]
    add_faceted_loft(bm, neck_rings, skin_fn, start_tip=Vector((0, -0.004 * s, -0.085 * s)), end_tip=None)

    # Sculpted faceted human head (chin/jaw -> cheeks -> brow -> cranium -> crown)
    head_stations = [
        (0.052 * s, 0.022 * s, 0.044 * s, 0.052 * s),  # Chin / underside of jaw
        (0.086 * s, 0.018 * s, 0.068 * s, 0.080 * s),  # Jawline / mouth
        (0.132 * s, 0.014 * s, 0.082 * s, 0.092 * s),  # Cheeks / nose level
        (0.182 * s, 0.008 * s, 0.085 * s, 0.094 * s),  # Brow / temples
        (0.226 * s, -0.002 * s, 0.080 * s, 0.090 * s), # Upper cranium (tucked inside hair)
        (0.262 * s, -0.006 * s, 0.056 * s, 0.066 * s), # Top dome
    ]
    h_rings = [
        make_ellipse_ring(Vector((0, y, z)), rx_unit, ry_unit, rx, ry, 10, front_flat=0.06, phase=math.pi / 10)
        for z, y, rx, ry in head_stations
    ]
    add_faceted_loft(
        bm,
        h_rings,
        skin_fn,
        start_tip=Vector((0, 0.015 * s, 0.038 * s)),
        end_tip=Vector((0, -0.006 * s, 0.278 * s)),
    )

    # Sculpted nose bridge & tip (+Y)
    add_capsule(
        bm,
        Vector((0.0, 0.088 * s, 0.162 * s)),
        Vector((0.0, 0.104 * s, 0.132 * s)),
        0.013 * s,
        0.015 * s,
        segs=6,
        color_fn=skin_fn,
    )

    # Ears (±X)
    for side in (-1.0, 1.0):
        add_faceted_sphere(
            bm,
            Vector((side * 0.084 * s, -0.004 * s, 0.146 * s)),
            0.014 * s,
            0.020 * s,
            0.028 * s,
            skin_fn,
            subdivisions=1,
        )

    # Expressive dark stylized eyes on upper face (+Y)
    for side in (-1.0, 1.0):
        add_faceted_sphere(
            bm,
            Vector((side * 0.032 * s, 0.086 * s, 0.164 * s)),
            0.013 * s,
            0.010 * s,
            0.012 * s,
            eye_fn,
            subdivisions=1,
        )

    # Clean sculpted hair cap sitting proudly over cranium with zero forehead z-fighting
    add_faceted_sphere(
        bm,
        Vector((0.0, -0.010 * s, 0.228 * s)),
        0.095 * s,
        0.106 * s,
        0.080 * s,
        hair_fn,
        subdivisions=2,
        rot_euler=(math.radians(-8.0), 0.0, 0.0),
    )
    # Back hair fullness
    add_faceted_sphere(
        bm,
        Vector((0.0, -0.036 * s, 0.162 * s)),
        0.086 * s,
        0.072 * s,
        0.068 * s,
        hair_fn,
        subdivisions=1,
    )
    return bm


def _build_arm(spec: PersonSpec, side: int) -> bmesh.types.BMesh:
    s = spec.height_m / 1.72
    sgn = 1.0 if side >= 0 else -1.0
    bm = bmesh.new()

    def arm_color(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        # Short sleeves when `spec.shorts` is True (cycling jersey style)
        if spec.shorts:
            if p.z > -0.17 * s:
                return shade_travel_poster(spec.shirt_main, n, ao=0.97)
            if p.z > -0.195 * s:
                return shade_travel_poster(spec.shirt_trim, n, ao=0.98)
            return shade_travel_poster(spec.skin, n, ao=0.98)
        if p.z > -0.455 * s:
            return shade_travel_poster(spec.shirt_main, n, ao=0.97)
        if p.z > -0.495 * s:
            return shade_travel_poster(spec.shirt_trim, n, ao=0.97)
        return shade_travel_poster(spec.skin, n, ao=0.98)

    # Rounded deltoid ball nested smoothly into torso shoulder socket (zero gap on +150 deg raise)
    add_faceted_sphere(
        bm,
        Vector((-sgn * 0.024 * s, 0.0, -0.004 * s)),
        0.062 * s,
        0.060 * s,
        0.060 * s,
        arm_color,
        subdivisions=2,
    )

    # Upper arm -> elbow (10 deg outward abduction) -> forearm (forward bend +Y) -> wrist into fist
    p_sh = Vector((0.0, 0.0, 0.0))
    p_el = Vector((sgn * 0.045 * s, -0.012 * s, -0.255 * s))
    p_wr = Vector((sgn * 0.064 * s, 0.058 * s, -0.492 * s))
    p_hand_in = Vector((sgn * 0.067 * s, 0.072 * s, -0.538 * s))
    path = [
        (p_sh, 0.052 * s),
        (p_sh.lerp(p_el, 0.45), 0.047 * s),
        (p_el, 0.043 * s),
        (p_el.lerp(p_wr, 0.50), 0.039 * s),
        (p_wr, 0.032 * s),
        (p_hand_in, 0.029 * s),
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
        rings.append(make_ellipse_ring(pt, u, v, rad, rad * 0.96, 8))
    add_faceted_loft(bm, rings, arm_color, start_tip=Vector((0, 0, 0.035 * s)), end_tip=p_hand_in + Vector((0, 0.005 * s, -0.015 * s)))

    # Closed sculpted fist at hand_grip_local + subtle thumb
    grip = Vector(hand_grip_local(spec, side))
    skin_fn = lambda p, n: shade_travel_poster(spec.skin, n, ao=0.96)
    add_faceted_sphere(bm, grip, 0.036 * s, 0.040 * s, 0.044 * s, skin_fn, subdivisions=1)
    add_faceted_sphere(
        bm,
        grip + Vector((-sgn * 0.022 * s, 0.022 * s, 0.014 * s)),
        0.018 * s,
        0.020 * s,
        0.018 * s,
        skin_fn,
        subdivisions=1,
    )
    return bm


def build_base_person(
    spec: PersonSpec,
    mat: bpy.types.Material | None = None,
    prefix: str = "",
) -> dict[str, tuple[bmesh.types.BMesh, tuple[float, float, float]]]:
    """Build the 5 rigid anatomical part BMesh geometries in each part's local space.
    Returns `dict[part_name -> (bm, pivot_blender_xyz)]` ready for Stage 2 outfit additions."""
    _ = (mat, prefix)
    pivs = part_pivots(spec)
    return {
        "Legs": (_build_legs(spec, Vector(pivs["Legs"])), pivs["Legs"]),
        "Torso": (_build_torso(spec, Vector(pivs["Torso"])), pivs["Torso"]),
        "Head": (_build_head(spec, Vector(pivs["Head"])), pivs["Head"]),
        "ArmL": (_build_arm(spec, -1), pivs["ArmL"]),
        "ArmR": (_build_arm(spec, 1), pivs["ArmR"]),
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
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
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
    """Verify exported 5-part fan glTF against Penguin Pass contracts."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    nodes = doc.get("nodes", [])
    node_names = [n.get("name") for n in nodes]
    assert set(node_names) == set(PART_NAMES) and len(nodes) == 5, (
        f"{asset_id}: expected exact 5 parts {PART_NAMES}, got {node_names}"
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
        mesh_count=5,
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
    """Instantiate a 5-part fan at `world_pos`/`yaw_deg` with per-part Euler degrees."""
    root = bpy.data.objects.new(f"{prefix}_root", None)
    root.location = world_pos
    root.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    bpy.context.collection.objects.link(root)

    created = [root]
    rots = part_rotations or {}
    for src in parts:
        pname = src.get("pp_part_name", src.name)
        dup = src.copy()
        dup.name = f"{prefix}_{pname}"
        dup.parent = root
        dup.location = src.location.copy()
        rx, ry, rz = rots.get(pname, (0.0, 0.0, 0.0))
        dup.rotation_euler = (math.radians(rx), math.radians(ry), math.radians(rz))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)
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

    # Left: neutral standing (yaw 158 deg faces camera at -Y in 3/4 view)
    # Right: cheering pose (arms raised +148 deg around +X with outward roll, head +35 deg left, torso tilted back)
    cheer_rots = {
        "Torso": (5.0, 0.0, 0.0),
        "Head": (4.0, 0.0, 35.0),
        "ArmL": (148.0, -14.0, 0.0),
        "ArmR": (148.0, 14.0, 0.0),
    }
    preview_path = os.path.join(PREVIEW_DIR, "pp_fans_base.png")
    render_studio_scene(
        instances=[
            (objs, "neutral", (-0.62, 0.0, 0.0), 158.0, None),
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
