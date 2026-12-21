# SPDX-License-Identifier: CC0-1.0
"""Sculpted, stylized Graphic Travel-Poster pasture animals for Penguin Pass.

Authors four multi-part rigid animal glTF models in Blender 5.3 matching
Penguin Pass's Stylized Graphic Travel-Poster aesthetic (docs/art-direction.md,
docs/blender-assets.md):

1. `pp_cow_holstein` — Classic black-and-white Holstein dairy cow (~2.15 m long,
   ~1.38 m withers height, ~1.48 m head/horn height, ~0.72 m wide) with
   asymmetric charcoal-slate patches on warm dairy cream, rosy-tan muzzle,
   ivory-tan horns, cupped ears, pink udder with 4 teats, and alpine leather
   collar with brass cowbell.
2. `pp_cow_brown` — Alpine Swiss Brown / Simmental mountain cow (same sculpted
   anatomical build, warm chestnut/caramel hide, creamy white facial blaze,
   belly, lower stockings, and tail tuft, brass alpine cowbell).
3. `pp_sheep` — Chunky woolly alpine pasture sheep (~1.18 m long, ~0.82 m tall,
   ~0.58 m wide) built from layered overlapping sculpted `subdivisions=2`
   faceted wool cushions, warm ivory-cream fleece, dark charcoal-brown face,
   drooping ears, forehead wool cap, slender legs, and stubby woolly tail.
4. `pp_pig` — Stocky cheerful farm pig (~1.15 m long, ~0.72 m tall, ~0.52 m wide)
   with plump faceted barrel torso, warm dusty terracotta-pink hide, upturned
   snout disc with recessed nostrils, forward-folding floppy ears, dark
   split-hoof trotters, and 3D corkscrew curly tail.

Multi-part rigid glTF contract:
- 1 unit = 1 metre. Built in Blender Z-up (`export_yup=True` maps `(x, y, z)`
  to glTF `(x, z, -y)`).
- Animal faces Blender `+Y` -> glTF `-Z` (nose at `-Z`, rump at `+Z`, left at
  `-X`, right at `+X`, up at `+Y`). Standing hooves rest at `Z = 0.0` (glTF `Y = 0.0`).
- Exactly 7 named mesh objects per glTF (`Body`, `Head`, `Tail`, `LegFL`,
  `LegFR`, `LegBL`, `LegBR`) with joint pivot translations preserved on each
  node and vertices in part-local coordinates.
- Shared 512x512 subtle neutral matte coat grain texture
  `../textures/animal_coat.png`, flat shading, single-sided OPAQUE matte PBR
  (`metallic=0.0`, `roughness=0.96`, `specularFactor=0.0`), linear `COLOR_0`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_animals.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
MANIFEST_PATH = os.path.join(ROOT, "godot", "assets", "manifests", "cast.json")

TEX_NAME = "animal_coat.png"
TEX_SIZE = 512
ROUGHNESS_MATTE = 0.96
TEX_MEAN_SRGB = 0.875  # Used to calibrate vertex colours against texture brightness

PART_NAMES = ("Body", "Head", "Tail", "LegFL", "LegFR", "LegBL", "LegBR")


# ---------------------------------------------------------------------------
# Colour, math, and deterministic noise helpers
# ---------------------------------------------------------------------------


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def lerp3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    t = clamp01(t)
    return (
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
    )


def shade_travel_poster(
    target_srgb: tuple[float, float, float],
    normal: Vector,
    ao: float = 1.0,
    min_lum: float = 0.185,
) -> tuple[float, float, float, float]:
    """Compute Blender sRGB vertex colour for a face so `tex * vc` lands on
    `target_srgb` with gentle Graphic Travel-Poster directional shading:
    - warm sunlit top lift (+4%)
    - cool slate-tinted underside shadow (down to ~0.72 * ao)
    - strict lower luminance floor (`>= 0.18` effective sRGB, never crushed black)
    """
    nz = normal.z
    if nz >= 0.0:
        lift = 1.0 + 0.045 * (nz ** 0.85)
        r = target_srgb[0] * lift * 1.005
        g = target_srgb[1] * lift
        b = target_srgb[2] * lift * 0.990
    else:
        t = (-nz) ** 0.85
        # Cool sky-tinted underside shadow, never muddy black
        shade = 1.0 - 0.24 * t
        r = target_srgb[0] * shade * (1.0 - 0.04 * t)
        g = target_srgb[1] * shade * (1.0 - 0.01 * t)
        b = target_srgb[2] * shade * (1.0 + 0.06 * t)

    # Apply AO with cool tint bias
    ao_c = max(0.60, min(1.05, ao))
    r *= ao_c
    g *= ao_c
    b *= ao_c * (1.0 + 0.03 * (1.0 - min(1.0, ao_c)))

    # Enforce effective sRGB luminance floor (after multiplying by TEX_MEAN_SRGB)
    eff_lum = srgb_lum((r, g, b))
    if eff_lum < min_lum and eff_lum > 1e-5:
        scale = min_lum / eff_lum
        r *= scale
        g *= scale
        b *= scale

    # Compensate for neutral bright coat texture (~0.875) while staying <= 1.0
    inv = 1.0 / TEX_MEAN_SRGB
    return (
        clamp01(r * inv),
        clamp01(g * inv),
        clamp01(b * inv),
        1.0,
    )


def _fract(x: float) -> float:
    return x - math.floor(x)


def _hash2(x: int, y: int, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def _vnoise(u: float, v: float, px: int, py: int, seed: float) -> float:
    x = u * px
    y = v * py
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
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
    val = 0.0
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        val += amp * _vnoise(u, v, fx, fy, seed + o * 17.3)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def _hash3(ix: int, iy: int, iz: int, seed: float) -> float:
    return _fract(
        math.sin(ix * 127.1 + iy * 311.7 + iz * 74.7 + seed * 19.19) * 43758.5453123
    )


def _vnoise3(x: float, y: float, z: float, seed: float) -> float:
    ix, iy, iz = math.floor(x), math.floor(y), math.floor(z)
    fx, fy, fz = x - ix, y - iy, z - iz
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    uz = fz * fz * (3.0 - 2.0 * fz)
    c000 = _hash3(ix, iy, iz, seed)
    c100 = _hash3(ix + 1, iy, iz, seed)
    c010 = _hash3(ix, iy + 1, iz, seed)
    c110 = _hash3(ix + 1, iy + 1, iz, seed)
    c001 = _hash3(ix, iy, iz + 1, seed)
    c101 = _hash3(ix + 1, iy, iz + 1, seed)
    c011 = _hash3(ix, iy + 1, iz + 1, seed)
    c111 = _hash3(ix + 1, iy + 1, iz + 1, seed)
    x00 = c000 * (1.0 - ux) + c100 * ux
    x10 = c010 * (1.0 - ux) + c110 * ux
    x01 = c001 * (1.0 - ux) + c101 * ux
    x11 = c011 * (1.0 - ux) + c111 * ux
    y0 = x00 * (1.0 - uy) + x10 * uy
    y1 = x01 * (1.0 - uy) + x11 * uy
    return y0 * (1.0 - uz) + y1 * uz


# ---------------------------------------------------------------------------
# Shared 512x512 subtle neutral bright matte coat-grain texture
# ---------------------------------------------------------------------------


def generate_coat_texture() -> str:
    """Generate 512x512 seamless subtle neutral bright matte coat grain
    (`animal_coat.png`). Low-frequency painterly warmth/coolness variation
    strictly within sRGB luminance [0.82, 0.90] so linear COLOR_0 carries
    the exact Graphic Travel-Poster hues."""
    os.makedirs(TEX_DIR, exist_ok=True)
    img = bpy.data.images.new(TEX_NAME, TEX_SIZE, TEX_SIZE, alpha=False)
    buf = [0.0] * (TEX_SIZE * TEX_SIZE * 4)
    lum_min = 1.0
    lum_max = 0.0
    lum_sum = 0.0

    for y in range(TEX_SIZE):
        v = y / TEX_SIZE
        for x in range(TEX_SIZE):
            u = x / TEX_SIZE
            # Broad painterly tonal drift + gentle brushed directional coat grain
            broad = _fbm(u, v, 4, 4, 2, 3.7)
            brush = _fbm(u, v, 6, 16, 2, 21.1)
            tuft = _vnoise(u, v, 12, 12, 41.9)

            base = 0.872 + (broad - 0.5) * 0.036 + (brush - 0.5) * 0.022 + (tuft - 0.5) * 0.012
            warm = (broad - 0.5) * 0.010
            r = clamp01(base + warm)
            g = clamp01(base + warm * 0.35)
            b = clamp01(base - warm * 0.55)
            lum = srgb_lum((r, g, b))
            if lum < lum_min:
                lum_min = lum
            if lum > lum_max:
                lum_max = lum
            lum_sum += lum
            i = (y * TEX_SIZE + x) * 4
            buf[i : i + 4] = (r, g, b, 1.0)

    avg = lum_sum / (TEX_SIZE * TEX_SIZE)
    assert 0.80 <= lum_min and lum_max <= 0.91, (
        f"{TEX_NAME}: sRGB luma [{lum_min:.4f}, {lum_max:.4f}] out of expected bright-matte range"
    )
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, TEX_NAME)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} ({TEX_SIZE}x{TEX_SIZE}, luma min={lum_min:.3f} avg={avg:.3f} max={lum_max:.3f})")
    return path


def make_coat_material(image_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name="AnimalCoat")
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(image_path, check_existing=True)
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
# Watertight manifold sculpted BMesh primitives
# ---------------------------------------------------------------------------


def _face_normal_verts(verts: list[bmesh.types.BMVert]) -> Vector:
    a = verts[1].co - verts[0].co
    b = verts[2].co - verts[0].co
    n = a.cross(b)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _uv_from_world(p: Vector) -> tuple[float, float]:
    # Smooth seam-free planar-projected UV inside [0.05, 0.95]
    u = 0.5 + (p.y * 0.35 + p.x * 0.25)
    v = 0.5 + (p.z * 0.45 + p.x * 0.12)
    return (u, v)


def _add_face_outward(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: list[bmesh.types.BMVert],
    expected_normal: Vector,
    color_fn,
    material: int = 0,
) -> None:
    vs = list(verts)
    exp = expected_normal.normalized() if expected_normal.length > 1e-8 else Vector((0, 0, 1))
    fn = _face_normal_verts(vs)
    if fn.dot(exp) < 0.0:
        vs.reverse()
        fn = -fn
    face = bm.faces.new(vs)
    face.material_index = material
    face.smooth = False
    cen = sum((v.co for v in vs), Vector((0.0, 0.0, 0.0))) / len(vs)
    c_rgba = color_fn(cen, fn)
    for loop in face.loops:
        loop[uv_layer].uv = _uv_from_world(loop.vert.co)
        loop[col_layer] = c_rgba


def add_loft_shell(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    rings: list[list[Vector]],
    color_fn,
    start_tip: Vector | None = None,
    end_tip: Vector | None = None,
) -> None:
    """Build a 100% watertight outward-wound sculpted loft from a sequence of
    equal-length cross-section rings.
    If `start_tip` / `end_tip` is provided, closes that end with a tapered apex
    fan; otherwise closes it with a flat centroid fan."""
    n_rings = len(rings)
    assert n_rings >= 2
    n_sides = len(rings[0])

    b_rings: list[list[bmesh.types.BMVert]] = [
        [bm.verts.new(p) for p in ring] for ring in rings
    ]
    ring_centers = [
        sum(ring, Vector((0.0, 0.0, 0.0))) / n_sides for ring in rings
    ]

    # Side quads between consecutive rings
    for k in range(n_rings - 1):
        ra, rb = b_rings[k], b_rings[k + 1]
        ca, cb = ring_centers[k], ring_centers[k + 1]
        axis_mid = 0.5 * (ca + cb)
        seg_dir = (cb - ca)
        for i in range(n_sides):
            j = (i + 1) % n_sides
            quad = [ra[i], ra[j], rb[j], rb[i]]
            mid = (ra[i].co + ra[j].co + rb[j].co + rb[i].co) * 0.25
            radial = mid - axis_mid
            # Remove component along spine so radial points strictly outward
            if seg_dir.length > 1e-6:
                sd = seg_dir.normalized()
                radial = radial - sd * radial.dot(sd)
            if radial.length < 1e-6:
                radial = _face_normal_verts(quad)
            _add_face_outward(bm, uv_layer, col_layer, quad, radial, color_fn)

    # Start cap
    r0 = b_rings[0]
    c0 = ring_centers[0]
    cap_dir_0 = (c0 - ring_centers[1]).normalized() if (c0 - ring_centers[1]).length > 1e-6 else Vector((0, -1, 0))
    tip0_pos = start_tip if start_tip is not None else c0
    v_tip0 = bm.verts.new(tip0_pos)
    for i in range(n_sides):
        j = (i + 1) % n_sides
        tri = [r0[j], r0[i], v_tip0]
        if start_tip is not None:
            mid = (r0[i].co + r0[j].co + v_tip0.co) / 3.0
            exp = (mid - c0) * 0.65 + cap_dir_0 * 0.65
        else:
            exp = cap_dir_0
        _add_face_outward(bm, uv_layer, col_layer, tri, exp, color_fn)

    # End cap
    rn = b_rings[-1]
    cn = ring_centers[-1]
    cap_dir_n = (cn - ring_centers[-2]).normalized() if (cn - ring_centers[-2]).length > 1e-6 else Vector((0, 1, 0))
    tipn_pos = end_tip if end_tip is not None else cn
    v_tipn = bm.verts.new(tipn_pos)
    for i in range(n_sides):
        j = (i + 1) % n_sides
        tri = [rn[i], rn[j], v_tipn]
        if end_tip is not None:
            mid = (rn[i].co + rn[j].co + v_tipn.co) / 3.0
            exp = (mid - cn) * 0.65 + cap_dir_n * 0.65
        else:
            exp = cap_dir_n
        _add_face_outward(bm, uv_layer, col_layer, tri, exp, color_fn)


def make_ellipse_ring(
    center: Vector,
    right: Vector,
    up: Vector,
    rx: float,
    rz: float,
    n_sides: int,
    top_flat: float = 0.0,
    bot_flat: float = 0.0,
    pear: float = 0.0,
    phase: float = 0.0,
) -> list[Vector]:
    """Sculpted anatomical cross-section ring:
    - `top_flat`: flattens upper back/ridge (0..0.35)
    - `bot_flat`: flattens underside/belly/sole (0..0.35)
    - `pear`: >0 widens lower belly relative to upper withers; <0 widens shoulders
    """
    pts: list[Vector] = []
    for i in range(n_sides):
        ang = phase + 2.0 * math.pi * i / n_sides
        ca = math.cos(ang)
        sa = math.sin(ang)
        x = ca * rx * (1.0 - pear * sa)
        z = sa * rz
        if sa > 0.0 and top_flat > 0.0:
            z *= 1.0 - top_flat * (sa ** 2)
        elif sa < 0.0 and bot_flat > 0.0:
            z *= 1.0 - bot_flat * (sa ** 2)
        pts.append(center + right * x + up * z)
    return pts


def add_sculpted_puff(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    scale: tuple[float, float, float],
    color_fn,
    subdivisions: int = 2,
    lump_amp: float = 0.08,
    lump_freq: float = 3.2,
    seed: float = 1.0,
    rot_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> None:
    """Add a closed watertight sculpted faceted cushion (`subdivisions=2` = 80 tris)
    with gentle low-frequency organic lumpiness (never a raw smooth sphere)."""
    tmp = bmesh.new()
    bmesh.ops.create_icosphere(tmp, subdivisions=subdivisions, radius=1.0)
    rot_m = Euler(rot_euler, "XYZ").to_matrix()

    vmap: dict[int, bmesh.types.BMVert] = {}
    for v in tmp.verts:
        p = v.co.normalized()
        n = _vnoise3(
            p.x * lump_freq + seed * 3.1,
            p.y * lump_freq - seed * 1.7,
            p.z * lump_freq + seed * 2.3,
            seed,
        )
        r_mult = 1.0 + (n - 0.5) * 2.0 * lump_amp
        local = Vector((p.x * scale[0] * r_mult, p.y * scale[1] * r_mult, p.z * scale[2] * r_mult))
        world = center + rot_m @ local
        vmap[v.index] = bm.verts.new(world)

    for f in tmp.faces:
        vs = [vmap[v.index] for v in f.verts]
        mid = sum((v.co for v in vs), Vector((0.0, 0.0, 0.0))) / len(vs)
        exp = (mid - center)
        _add_face_outward(bm, uv_layer, col_layer, vs, exp, color_fn)
    tmp.free()


def add_swept_tube(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    path: list[tuple[Vector, float, float]],
    n_sides: int,
    color_fn,
    start_tip: Vector | None = None,
    end_tip: Vector | None = None,
) -> None:
    """Sweep an elliptical cross-section along an arbitrary 3D curve `path` of
    `(center, rx, rz)` tuples with parallel-transported frames (zero twist)."""
    assert len(path) >= 2
    rings: list[list[Vector]] = []
    prev_t: Vector | None = None
    prev_n: Vector | None = None

    for k, (pos, rx, rz) in enumerate(path):
        if k == 0:
            t = (path[1][0] - pos).normalized()
        elif k == len(path) - 1:
            t = (pos - path[k - 1][0]).normalized()
        else:
            t = (path[k + 1][0] - path[k - 1][0]).normalized()

        if prev_t is None or prev_n is None:
            ref = Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.85 else Vector((1.0, 0.0, 0.0))
            right = t.cross(ref).normalized()
            up = right.cross(t).normalized()
        else:
            rot_axis = prev_t.cross(t)
            if rot_axis.length > 1e-6:
                ang = math.acos(max(-1.0, min(1.0, prev_t.dot(t))))
                q = Matrix.Rotation(ang, 3, rot_axis.normalized())
                right = (q @ prev_n).normalized()
            else:
                right = prev_n
            # Re-orthogonalize
            right = (right - t * right.dot(t)).normalized()
            up = t.cross(right).normalized()

        prev_t = t
        prev_n = right
        rings.append(make_ellipse_ring(pos, right, up, rx, rz, n_sides))

    add_loft_shell(bm, uv_layer, col_layer, rings, color_fn, start_tip=start_tip, end_tip=end_tip)


def finalize_part(
    name: str,
    bm: bmesh.types.BMesh,
    pivot_world: Vector,
    mat: bpy.types.Material,
    asset_id: str,
) -> bpy.types.Object:
    """Triangulate, verify watertight manifoldness, shift vertices into
    part-local coordinates relative to `pivot_world`, and create the Blender
    mesh object positioned at `pivot_world`."""
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bad = [e for e in bm.edges if (not e.is_manifold) or len(e.link_faces) != 2]
    assert not bad, f"{asset_id}.{name}: {len(bad)} non-manifold edges detected"
    vol = bm.calc_volume(signed=True)
    assert vol > 0.0, f"{asset_id}.{name}: non-positive signed volume ({vol:.6f})"

    # Shift vertices from world build coordinates into part-local space
    for v in bm.verts:
        v.co -= pivot_world

    mesh = bpy.data.meshes.new(f"{asset_id}_{name}")
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(f"{asset_id}__{name}", mesh)
    obj["pp_part_name"] = name
    obj.location = pivot_world
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------------------
# 1 & 2) Alpine Cows: `pp_cow_holstein` & `pp_cow_brown`
# ---------------------------------------------------------------------------


def _holstein_patch_mask(p: Vector) -> bool:
    """Asymmetric, crisp, iconic Holstein black-and-white cow patch pattern
    evaluated in world build space so patches flow seamlessly across Body,
    Head, and upper Legs."""
    # Organic 3D warp so patch silhouettes look natural, not geometric spheres
    wx = (_vnoise3(p.x * 3.1, p.y * 3.1, p.z * 3.1, 7.1) - 0.5) * 0.14
    wy = (_vnoise3(p.x * 3.1, p.y * 3.1, p.z * 3.1, 13.7) - 0.5) * 0.16
    wz = (_vnoise3(p.x * 3.1, p.y * 3.1, p.z * 3.1, 23.3) - 0.5) * 0.14
    q = Vector((p.x + wx, p.y + wy, p.z + wz))

    # Asymmetric bold patches (left flank saddle, right shoulder patch, rump cap,
    # neck/head hood leaving a crisp white blaze down the forehead)
    patches = [
        # (center, radii)
        (Vector((-0.24, -0.04, 1.08)), Vector((0.30, 0.38, 0.30))),  # Left saddle & rib
        (Vector((0.26, 0.24, 1.06)), Vector((0.28, 0.34, 0.30))),    # Right shoulder
        (Vector((0.18, -0.52, 1.12)), Vector((0.30, 0.30, 0.28))),   # Right rump/hip
        (Vector((-0.20, 0.52, 1.10)), Vector((0.24, 0.24, 0.24))),   # Left neck/shoulder
        (Vector((0.00, 0.96, 1.24)), Vector((0.28, 0.24, 0.24))),    # Head cheeks/poll
    ]
    for c, r in patches:
        d = ((q.x - c.x) / r.x) ** 2 + ((q.y - c.y) / r.y) ** 2 + ((q.z - c.z) / r.z) ** 2
        if d < 1.0:
            # Preserve a charming creamy white blaze down the centre of the face
            if p.y > 0.94 and abs(p.x) < 0.062 and p.z > 0.98 and p.z < 1.33:
                return False
            return True
    return False


def _cow_coat_color_fn(variant: str):
    """Return a face colour function `(world_pos, world_normal) -> sRGB RGBA`
    for either `holstein` or `brown` alpine cow."""
    # Holstein palette
    h_cream = hex_srgb(0xEBE5D7)
    h_dark = hex_srgb(0x313741)   # Rich charcoal-slate, sRGB luma ~0.21 >= 0.18

    # Alpine Swiss Brown / Simmental palette
    b_chestnut = hex_srgb(0x965E3B)
    b_caramel = hex_srgb(0xA87048)
    b_cream = hex_srgb(0xEAE2D2)

    def color_fn(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        # Gentle vertical belly AO
        ao = 0.84 + 0.16 * clamp01((p.z - 0.55) / 0.65)
        if variant == "holstein":
            base = h_dark if _holstein_patch_mask(p) else h_cream
            return shade_travel_poster(base, n, ao=ao, min_lum=0.19)
        else:
            # Brown alpine cow: creamy white facial blaze, lower belly, stockings
            w = (_vnoise3(p.x * 4.0, p.y * 4.0, p.z * 4.0, 9.2) - 0.5) * 0.07
            is_blaze = (p.y > 0.93 and abs(p.x) < 0.068 and p.z > 0.95 and p.z < 1.34)
            is_belly = (p.z + w < 0.77 and p.y > -0.58 and p.y < 0.52 and abs(p.x) < 0.30)
            is_stocking = (p.z + w < 0.36)
            if is_blaze or is_belly or is_stocking:
                base = b_cream
            else:
                # Subtle warm caramel highlight on upper shoulders/back vs chestnut flanks
                mix_t = clamp01((p.z - 0.95) / 0.42 + w * 2.0)
                base = lerp3(b_chestnut, b_caramel, mix_t)
            return shade_travel_poster(base, n, ao=ao, min_lum=0.19)

    return color_fn


def _build_cow_leg(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x_side: float,
    y_hip: float,
    is_front: bool,
    coat_fn,
    variant: str,
) -> None:
    """Build one sculpted anatomical cow leg from rounded upper shoulder/thigh
    socket inside the torso down to a dark chamfered hoof resting at Z = 0.0."""
    hoof_col = hex_srgb(0x31343A)
    cream_col = hex_srgb(0xEAE2D2)

    def leg_color(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        if p.z < 0.088:
            return shade_travel_poster(hoof_col, n, ao=0.92, min_lum=0.185)
        if variant == "holstein":
            # Holstein lower legs are mostly clean dairy cream with occasional knee patch
            if p.z < 0.52:
                return shade_travel_poster(cream_col, n, ao=0.88 + 0.12 * clamp01(p.z / 0.6), min_lum=0.19)
            return coat_fn(p, n)
        else:
            return coat_fn(p, n)

    if is_front:
        # Front leg: muscular shoulder cap embedded in chest, straight knee, cannon, fetlock, hoof
        stations = [
            # (z, dy, rx, ry)
            (0.95, -0.02, 0.105, 0.135),   # Rounded upper shoulder cap inside torso
            (0.84, -0.01, 0.112, 0.145),   # Shoulder joint
            (0.64,  0.00, 0.082, 0.098),   # Upper forearm
            (0.42,  0.01, 0.056, 0.062),   # Knee
            (0.18,  0.00, 0.044, 0.048),   # Cannon bone
            (0.10,  0.01, 0.050, 0.056),   # Fetlock
            (0.06,  0.02, 0.052, 0.064),   # Hoof crown
            (0.00,  0.03, 0.056, 0.072),   # Hoof sole at exact Z = 0.0
        ]
    else:
        # Rear leg: broad muscular thigh cap inside hip, classic slight rear hock bend, cannon, hoof
        stations = [
            (0.98,  0.02, 0.115, 0.155),   # Rounded upper thigh cap inside rump
            (0.85,  0.01, 0.120, 0.160),   # Hip/thigh
            (0.64, -0.02, 0.086, 0.115),   # Lower thigh / stifle
            (0.44, -0.06, 0.058, 0.072),   # Hock (classic backward angle!)
            (0.18, -0.03, 0.045, 0.050),   # Rear cannon bone
            (0.10, -0.02, 0.050, 0.056),   # Fetlock
            (0.06, -0.01, 0.052, 0.064),   # Hoof crown
            (0.00,  0.00, 0.056, 0.072),   # Hoof sole at exact Z = 0.0
        ]

    n_sides = 6
    right = Vector((1.0, 0.0, 0.0))
    fwd = Vector((0.0, 1.0, 0.0))
    rings: list[list[Vector]] = []
    for z, dy, rx, ry in stations:
        c = Vector((x_side, y_hip + dy, z))
        # Subtle inward tuck at upper socket so shoulder flows smoothly into torso
        rings.append(make_ellipse_ring(c, right, fwd, rx, ry, n_sides, phase=math.pi / 6.0))

    top_tip = Vector((x_side, y_hip + stations[0][1], stations[0][0] + 0.055))
    add_loft_shell(bm, uv_layer, col_layer, rings, leg_color, start_tip=top_tip, end_tip=None)


def build_cow(asset_id: str, variant: str, mat: bpy.types.Material) -> list[bpy.types.Object]:
    """Build all 7 rigid parts of `pp_cow_holstein` or `pp_cow_brown`."""
    coat_fn = _cow_coat_color_fn(variant)
    muzzle_srgb = hex_srgb(0xD4A694) if variant == "holstein" else hex_srgb(0xD6B298)
    nostril_srgb = hex_srgb(0x6E4E48)
    horn_base_srgb = hex_srgb(0xD8CCA8)
    horn_tip_srgb = hex_srgb(0x706354)
    eye_srgb = hex_srgb(0x2A2D33)
    ear_inner_srgb = hex_srgb(0xD8A89B)
    udder_srgb = hex_srgb(0xE4B4A8)
    leather_srgb = hex_srgb(0x6B4229)
    brass_srgb = hex_srgb(0xD6A542)
    brass_dark_srgb = hex_srgb(0x9A722B)
    tuft_srgb = hex_srgb(0x2F353E) if variant == "holstein" else hex_srgb(0xEAE2D2)

    # Shared anatomical joint pivots (Blender world coords)
    body_pivot = Vector((0.0, 0.0, 0.96))
    head_pivot = Vector((0.0, 0.57, 0.94))
    tail_pivot = Vector((0.0, -0.74, 1.24))
    leg_fl_pivot = Vector((-0.20, 0.44, 0.80))
    leg_fr_pivot = Vector((0.20, 0.44, 0.80))
    leg_bl_pivot = Vector((-0.20, -0.52, 0.82))
    leg_br_pivot = Vector((0.20, -0.52, 0.82))

    # --- 1) BODY: sculpted barrel torso, chest brisket/dewlap, udder + 4 teats, collar + brass cowbell ---
    bm_body = bmesh.new()
    uv_b = bm_body.loops.layers.uv.new("UVMap")
    col_b = bm_body.loops.layers.color.new("Col")

    # Torso cross-sections from rump (-Y) to chest brisket (+Y)
    # (y, z_center, rx, rz, top_flat, bot_flat, pear)
    torso_spec = [
        (-0.76, 1.09, 0.17, 0.19, 0.14, 0.06, -0.05),  # Rear rump taper
        (-0.66, 1.08, 0.27, 0.27, 0.18, 0.08,  0.00),  # Broad hip/pelvis
        (-0.50, 1.05, 0.31, 0.30, 0.20, 0.10,  0.04),  # Rear flank / loin
        (-0.28, 1.00, 0.33, 0.34, 0.18, 0.14,  0.10),  # Rear barrel / gentle back sway
        (-0.02, 0.99, 0.35, 0.36, 0.16, 0.15,  0.12),  # Deepest ribcage barrel
        ( 0.24, 1.01, 0.33, 0.37, 0.14, 0.12,  0.06),  # Front ribs / heart girth
        ( 0.46, 1.03, 0.31, 0.36, 0.12, 0.08, -0.04),  # Muscular shoulders & withers peak (1.38 m)
        ( 0.62, 0.97, 0.25, 0.30, 0.10, 0.06, -0.04),  # Chest brisket
        ( 0.72, 0.91, 0.15, 0.21, 0.08, 0.04,  0.00),  # Front chest prow / dewlap
    ]
    right = Vector((1.0, 0.0, 0.0))
    up = Vector((0.0, 0.0, 1.0))
    torso_rings = [
        make_ellipse_ring(
            Vector((0.0, y, zc)), right, up, rx, rz, 10,
            top_flat=tf, bot_flat=bf, pear=pr, phase=math.pi / 10.0,
        )
        for y, zc, rx, rz, tf, bf, pr in torso_spec
    ]
    add_loft_shell(
        bm_body, uv_b, col_b, torso_rings, coat_fn,
        start_tip=Vector((0.0, -0.80, 1.12)),
        end_tip=Vector((0.0, 0.77, 0.90)),
    )

    # Dewlap keel tucked under lower chest/throat
    dewlap_rings = [
        make_ellipse_ring(Vector((0.0, 0.34, 0.70)), right, up, 0.075, 0.09, 6),
        make_ellipse_ring(Vector((0.0, 0.54, 0.72)), right, up, 0.080, 0.11, 6),
        make_ellipse_ring(Vector((0.0, 0.68, 0.77)), right, up, 0.065, 0.09, 6),
    ]
    add_loft_shell(
        bm_body, uv_b, col_b, dewlap_rings, coat_fn,
        start_tip=Vector((0.0, 0.24, 0.72)),
        end_tip=Vector((0.0, 0.74, 0.82)),
    )

    # Soft pink udder tucked cleanly under rear belly + 4 subtle tapered teats
    udder_fn = lambda p, n: shade_travel_poster(udder_srgb, n, ao=0.88, min_lum=0.22)
    add_sculpted_puff(
        bm_body, uv_b, col_b,
        center=Vector((0.0, -0.35, 0.63)),
        scale=(0.135, 0.165, 0.105),
        color_fn=udder_fn,
        subdivisions=1,
        lump_amp=0.04,
        seed=4.2,
    )
    for tx in (-0.058, 0.058):
        for ty in (-0.40, -0.29):
            t_rings = [
                make_ellipse_ring(Vector((tx, ty, 0.56)), right, Vector((0, 1, 0)), 0.019, 0.019, 5),
                make_ellipse_ring(Vector((tx, ty, 0.505)), right, Vector((0, 1, 0)), 0.012, 0.012, 5),
            ]
            add_loft_shell(
                bm_body, uv_b, col_b, t_rings, udder_fn,
                start_tip=Vector((tx, ty, 0.58)),
                end_tip=Vector((tx, ty, 0.49)),
            )

    # Alpine leather strap collar wrapping snugly around the chest-neck junction
    leather_fn = lambda p, n: shade_travel_poster(leather_srgb, n, ao=0.92, min_lum=0.185)
    collar_pts: list[tuple[Vector, float, float]] = []
    n_c = 12
    for i in range(n_c + 1):
        ang = 2.0 * math.pi * i / n_c
        # Oval collar seated snugly against the chest/withers so it never floats when grazing
        cx = 0.205 * math.cos(ang)
        cz = 0.955 + 0.205 * math.sin(ang)
        cy = 0.585 + 0.035 * math.sin(ang)
        collar_pts.append((Vector((cx, cy, cz)), 0.020, 0.030))
    # Build closed torus-like collar band (loft around loop)
    c_rings: list[list[Vector]] = []
    for i in range(n_c):
        p_cur = collar_pts[i][0]
        p_nxt = collar_pts[(i + 1) % n_c][0]
        p_prv = collar_pts[(i - 1) % n_c][0]
        tang = (p_nxt - p_prv).normalized()
        out_r = Vector((p_cur.x, 0.0, p_cur.z - 0.955)).normalized()
        side = tang.cross(out_r).normalized()
        c_rings.append(make_ellipse_ring(p_cur, out_r, side, 0.017, 0.032, 4, phase=math.pi / 4.0))
    # Close collar loop cleanly as a closed manifold tube
    b_cr = [[bm_body.verts.new(pt) for pt in ring] for ring in c_rings]
    for i in range(n_c):
        ra = b_cr[i]
        rb = b_cr[(i + 1) % n_c]
        ca = sum((v.co for v in ra), Vector((0, 0, 0))) / 4.0
        cb = sum((v.co for v in rb), Vector((0, 0, 0))) / 4.0
        amid = 0.5 * (ca + cb)
        for s in range(4):
            sn = (s + 1) % 4
            q = [ra[s], ra[sn], rb[sn], rb[s]]
            mid = (ra[s].co + ra[sn].co + rb[sn].co + rb[s].co) * 0.25
            _add_face_outward(bm_body, uv_b, col_b, q, mid - amid, leather_fn)

    # Sculpted alpine brass cowbell hanging cleanly under the throat!
    def bell_fn(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        if n.z < -0.7:
            return shade_travel_poster(brass_dark_srgb, n, ao=0.80, min_lum=0.19)
        return shade_travel_poster(brass_srgb, n, ao=0.96, min_lum=0.22)

    bell_y = 0.625
    # Suspension loop + trapezoidal flattened alpine bell body
    bell_rings = [
        make_ellipse_ring(Vector((0.0, bell_y, 0.745)), right, Vector((0, 1, 0)), 0.030, 0.022, 6, phase=math.pi / 6.0),
        make_ellipse_ring(Vector((0.0, bell_y, 0.715)), right, Vector((0, 1, 0)), 0.056, 0.040, 6, phase=math.pi / 6.0),
        make_ellipse_ring(Vector((0.0, bell_y, 0.620)), right, Vector((0, 1, 0)), 0.072, 0.050, 6, phase=math.pi / 6.0),
        make_ellipse_ring(Vector((0.0, bell_y, 0.575)), right, Vector((0, 1, 0)), 0.064, 0.044, 6, phase=math.pi / 6.0),
    ]
    add_loft_shell(
        bm_body, uv_b, col_b, bell_rings, bell_fn,
        start_tip=Vector((0.0, bell_y, 0.765)),
        end_tip=None,
    )
    # Subtle clapper peeking slightly beneath bell mouth
    add_sculpted_puff(
        bm_body, uv_b, col_b,
        center=Vector((0.0, bell_y, 0.562)),
        scale=(0.020, 0.020, 0.024),
        color_fn=lambda p, n: shade_travel_poster(brass_dark_srgb, n, ao=0.85, min_lum=0.19),
        subdivisions=1,
        lump_amp=0.0,
        seed=1.0,
    )

    obj_body = finalize_part("Body", bm_body, body_pivot, mat, asset_id)

    # --- 2) HEAD: rounded neck socket inside chest, tapered neck, sculpted cranium, muzzle, horns, ears, eyes ---
    bm_head = bmesh.new()
    uv_h = bm_head.loops.layers.uv.new("UVMap")
    col_h = bm_head.loops.layers.color.new("Col")

    def head_color(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        # Broad rosy-tan / warm-tan muzzle at the front of the face
        if p.y > 1.135:
            # Subtle darker nostril planes on upper-front sides of muzzle
            if p.y > 1.245 and abs(p.x) > 0.030 and abs(p.x) < 0.088 and p.z > 1.02 and p.z < 1.095 and n.y > 0.35:
                return shade_travel_poster(nostril_srgb, n, ao=0.85, min_lum=0.185)
            return shade_travel_poster(muzzle_srgb, n, ao=0.95, min_lum=0.22)
        return coat_fn(p, n)

    # Neck + Head + Muzzle sculpted continuous loft (starts deep inside chest at y=0.40!)
    # (center, rx, rz, pitch_deg, top_flat, bot_flat, pear)
    nh_spec = [
        (Vector((0.0, 0.40, 0.94)), 0.19, 0.22,  0.0, 0.10, 0.08, 0.00),  # Deep chest socket ball
        (Vector((0.0, 0.56, 0.99)), 0.19, 0.23, 18.0, 0.10, 0.08, 0.02),  # Joint pivot collar
        (Vector((0.0, 0.74, 1.11)), 0.15, 0.19, 26.0, 0.10, 0.08, 0.04),  # Mid muscular neck
        (Vector((0.0, 0.89, 1.21)), 0.13, 0.16, 15.0, 0.12, 0.06, 0.02),  # Upper neck / throatlatch
        (Vector((0.0, 0.96, 1.24)), 0.145, 0.165, -18.0, 0.18, 0.10, -0.06),  # Cranium / poll
        (Vector((0.0, 1.05, 1.18)), 0.135, 0.145, -28.0, 0.22, 0.12, -0.05),  # Brow ridge & cheeks
        (Vector((0.0, 1.15, 1.09)), 0.105, 0.112, -26.0, 0.20, 0.16, 0.04),   # Bridge of nose
        (Vector((0.0, 1.24, 1.03)), 0.112, 0.102, -20.0, 0.22, 0.22, 0.06),   # Broad rectangular muzzle
        (Vector((0.0, 1.30, 1.00)), 0.095, 0.082, -16.0, 0.24, 0.24, 0.04),   # Soft-chamfered muzzle front
    ]
    nh_rings: list[list[Vector]] = []
    for pos, rx, rz, pitch_deg, tf, bf, pr in nh_spec:
        prad = math.radians(pitch_deg)
        local_up = Vector((0.0, -math.sin(prad), math.cos(prad)))
        nh_rings.append(
            make_ellipse_ring(pos, right, local_up, rx, rz, 8, top_flat=tf, bot_flat=bf, pear=pr, phase=math.pi / 8.0)
        )
    add_loft_shell(
        bm_head, uv_h, col_h, nh_rings, head_color,
        start_tip=Vector((0.0, 0.34, 0.92)),
        end_tip=Vector((0.0, 1.32, 0.99)),
    )

    # Gently curving ivory-tan horns with darker tips
    for sx in (-1.0, 1.0):
        horn_path = [
            (Vector((sx * 0.095, 0.95, 1.34)), 0.032, 0.032),
            (Vector((sx * 0.165, 0.97, 1.37)), 0.025, 0.025),
            (Vector((sx * 0.225, 1.02, 1.42)), 0.017, 0.017),
            (Vector((sx * 0.245, 1.07, 1.47)), 0.009, 0.009),
        ]
        horn_tip = Vector((sx * 0.248, 1.10, 1.50))

        def horn_fn(p: Vector, n: Vector, _sx=sx) -> tuple[float, float, float, float]:
            t = clamp01((abs(p.x) - 0.17) / 0.08)
            c = lerp3(horn_base_srgb, horn_tip_srgb, t)
            return shade_travel_poster(c, n, ao=0.96, min_lum=0.20)

        add_swept_tube(bm_head, uv_h, col_h, horn_path, 6, horn_fn, end_tip=horn_tip)

    # Cupped outward-angled 3D ears (solid faceted leaf shells angled slightly forward)
    for sx in (-1.0, 1.0):
        ear_path = [
            (Vector((sx * 0.115, 0.97, 1.245)), 0.022, 0.034),
            (Vector((sx * 0.200, 1.00, 1.255)), 0.018, 0.056),
            (Vector((sx * 0.278, 1.03, 1.250)), 0.014, 0.048),
            (Vector((sx * 0.325, 1.045, 1.240)), 0.008, 0.024),
        ]
        ear_tip = Vector((sx * 0.345, 1.055, 1.235))

        def ear_fn(p: Vector, n: Vector) -> tuple[float, float, float, float]:
            if n.y > 0.35:
                return shade_travel_poster(ear_inner_srgb, n, ao=0.90, min_lum=0.22)
            return coat_fn(p, n)

        add_swept_tube(bm_head, uv_h, col_h, ear_path, 6, ear_fn, end_tip=ear_tip)

    # Subtle dark eyes set cleanly on the sides of the head under the brow ridge
    eye_fn = lambda p, n: shade_travel_poster(eye_srgb, n, ao=0.95, min_lum=0.185)
    for sx in (-1.0, 1.0):
        add_sculpted_puff(
            bm_head, uv_h, col_h,
            center=Vector((sx * 0.125, 1.055, 1.205)),
            scale=(0.020, 0.024, 0.022),
            color_fn=eye_fn,
            subdivisions=1,
            lump_amp=0.0,
            seed=2.0,
        )

    obj_head = finalize_part("Head", bm_head, head_pivot, mat, asset_id)

    # --- 3) TAIL: embedded rump root ball, slender tail, dark/cream hair tuft ---
    bm_tail = bmesh.new()
    uv_t = bm_tail.loops.layers.uv.new("UVMap")
    col_t = bm_tail.loops.layers.color.new("Col")

    def tail_color(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        if p.z < 0.72:
            return shade_travel_poster(tuft_srgb, n, ao=0.90, min_lum=0.19)
        return coat_fn(p, n)

    tail_path = [
        (Vector((0.0, -0.68, 1.24)), 0.042, 0.042),  # Embedded inside rump
        (Vector((0.0, -0.78, 1.22)), 0.032, 0.032),  # Tail root exit
        (Vector((0.0, -0.84, 1.06)), 0.022, 0.022),
        (Vector((0.0, -0.86, 0.86)), 0.018, 0.018),
        (Vector((0.0, -0.87, 0.70)), 0.024, 0.024),
        (Vector((0.0, -0.88, 0.60)), 0.046, 0.046),  # Teardrop hair tuft widest
        (Vector((0.0, -0.88, 0.53)), 0.026, 0.026),
    ]
    add_swept_tube(
        bm_tail, uv_t, col_t, tail_path, 6, tail_color,
        start_tip=Vector((0.0, -0.65, 1.24)),
        end_tip=Vector((0.0, -0.88, 0.48)),
    )
    obj_tail = finalize_part("Tail", bm_tail, tail_pivot, mat, asset_id)

    # --- 4..7) FOUR ANATOMICAL LEGS ---
    leg_objs: list[bpy.types.Object] = []
    leg_specs = [
        ("LegFL", leg_fl_pivot, True),
        ("LegFR", leg_fr_pivot, True),
        ("LegBL", leg_bl_pivot, False),
        ("LegBR", leg_br_pivot, False),
    ]
    for pname, piv, is_front in leg_specs:
        bm_l = bmesh.new()
        uv_l = bm_l.loops.layers.uv.new("UVMap")
        col_l = bm_l.loops.layers.color.new("Col")
        _build_cow_leg(bm_l, uv_l, col_l, piv.x, piv.y, is_front, coat_fn, variant)
        leg_objs.append(finalize_part(pname, bm_l, piv, mat, asset_id))

    return [obj_body, obj_head, obj_tail, *leg_objs]


# ---------------------------------------------------------------------------
# 3) Chunky Woolly Alpine Sheep: `pp_sheep`
# ---------------------------------------------------------------------------


def build_sheep(mat: bpy.types.Material) -> list[bpy.types.Object]:
    """Build all 7 rigid parts of `pp_sheep` (~1.18 m long, ~0.82 m tall,
    ~0.58 m wide) using layered overlapping sculpted `subdivisions=2` wool
    cushions over torso, chest, rump, and forehead cap."""
    asset_id = "pp_sheep"
    fleece_lit = hex_srgb(0xE2DCC8)  # Warm ivory-cream fleece, holds crisp facets under sun
    fleece_mid = hex_srgb(0xD3CCB6)
    face_srgb = hex_srgb(0x46424A)   # Warm dark charcoal-brown face/legs so dark eyes pop
    hoof_srgb = hex_srgb(0x2F2E33)
    ear_inner = hex_srgb(0x7A6E70)
    eye_srgb = hex_srgb(0x222429)
    muzzle_srgb = hex_srgb(0x524D55)

    def fleece_fn(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        # Soft height-graded creamy wool with cool-shadow underside
        t = clamp01((p.z - 0.34) / 0.44)
        base = lerp3(fleece_mid, fleece_lit, t)
        ao = 0.80 + 0.20 * t
        return shade_travel_poster(base, n, ao=ao, min_lum=0.22)

    def dark_face_fn(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        base = muzzle_srgb if p.y > 0.60 else face_srgb
        return shade_travel_poster(base, n, ao=0.92, min_lum=0.19)

    body_pivot = Vector((0.0, 0.0, 0.54))
    head_pivot = Vector((0.0, 0.33, 0.58))
    tail_pivot = Vector((0.0, -0.39, 0.55))
    leg_fl_pivot = Vector((-0.135, 0.22, 0.40))
    leg_fr_pivot = Vector((0.135, 0.22, 0.40))
    leg_bl_pivot = Vector((-0.135, -0.24, 0.40))
    leg_br_pivot = Vector((0.135, -0.24, 0.40))

    # --- 1) BODY: 10 overlapping sculpted `subdivisions=2` wool cushions ---
    bm_body = bmesh.new()
    uv_b = bm_body.loops.layers.uv.new("UVMap")
    col_b = bm_body.loops.layers.color.new("Col")

    # Carefully sculpted cloud-like fleece silhouette (deep chest, broad woolly
    # barrel sides, slightly crowned back, plump rump)
    wool_puffs = [
        # (center, scale(x, y, z), seed, rot)
        (Vector(( 0.00,  0.00, 0.54)), (0.24, 0.33, 0.23),  1.1, (0.0, 0.0, 0.0)),    # Core barrel
        (Vector(( 0.00,  0.26, 0.56)), (0.21, 0.19, 0.20),  2.3, (0.1, 0.0, 0.0)),    # Chest / shoulder puff
        (Vector(( 0.00, -0.27, 0.55)), (0.22, 0.19, 0.21),  3.7, (-0.1, 0.0, 0.0)),   # Plump rump puff
        (Vector((-0.14,  0.10, 0.55)), (0.16, 0.21, 0.18),  4.9, (0.0, 0.1, 0.1)),    # Left front fleece lobe
        (Vector(( 0.14,  0.10, 0.55)), (0.16, 0.21, 0.18),  6.1, (0.0, -0.1, -0.1)),  # Right front fleece lobe
        (Vector((-0.14, -0.12, 0.54)), (0.16, 0.20, 0.18),  7.4, (0.0, 0.1, -0.1)),   # Left rear fleece lobe
        (Vector(( 0.14, -0.12, 0.54)), (0.16, 0.20, 0.18),  8.8, (0.0, -0.1, 0.1)),   # Right rear fleece lobe
        (Vector(( 0.00,  0.08, 0.65)), (0.19, 0.21, 0.15), 10.2, (0.0, 0.0, 0.0)),    # Upper withers wool crown
        (Vector(( 0.00, -0.12, 0.64)), (0.19, 0.20, 0.15), 11.6, (0.0, 0.0, 0.0)),    # Upper loin wool crown
        (Vector(( 0.00,  0.00, 0.43)), (0.19, 0.26, 0.14), 12.9, (0.0, 0.0, 0.0)),    # Soft woolly belly
    ]
    for c, sc, sd, rot in wool_puffs:
        add_sculpted_puff(
            bm_body, uv_b, col_b, c, sc, fleece_fn,
            subdivisions=2, lump_amp=0.09, lump_freq=2.8, seed=sd, rot_euler=rot,
        )
    obj_body = finalize_part("Body", bm_body, body_pivot, mat, asset_id)

    # --- 2) HEAD: neck socket, sculpted dark face, Roman nose, drooping ears, eyes, forehead wool cap ---
    bm_head = bmesh.new()
    uv_h = bm_head.loops.layers.uv.new("UVMap")
    col_h = bm_head.loops.layers.color.new("Col")

    right = Vector((1.0, 0.0, 0.0))
    # Neck + tapered sheep face (starts embedded inside chest wool at y=0.22!)
    sh_spec = [
        (Vector((0.0, 0.22, 0.57)), 0.105, 0.115,  10.0, 0.10, 0.10),  # Chest socket
        (Vector((0.0, 0.34, 0.61)), 0.095, 0.105,  15.0, 0.10, 0.10),  # Neck pivot
        (Vector((0.0, 0.45, 0.65)), 0.092, 0.102, -15.0, 0.14, 0.10),  # Cranium / cheeks
        (Vector((0.0, 0.55, 0.61)), 0.072, 0.082, -24.0, 0.16, 0.14),  # Roman nose bridge
        (Vector((0.0, 0.63, 0.57)), 0.052, 0.056, -20.0, 0.18, 0.18),  # Tapered muzzle
    ]
    sh_rings: list[list[Vector]] = []
    for pos, rx, rz, pdeg, tf, bf in sh_spec:
        prad = math.radians(pdeg)
        lu = Vector((0.0, -math.sin(prad), math.cos(prad)))
        sh_rings.append(make_ellipse_ring(pos, right, lu, rx, rz, 8, top_flat=tf, bot_flat=bf, phase=math.pi / 8.0))
    add_loft_shell(
        bm_head, uv_h, col_h, sh_rings, dark_face_fn,
        start_tip=Vector((0.0, 0.18, 0.56)),
        end_tip=Vector((0.0, 0.66, 0.56)),
    )

    # Charming puffy forehead wool cap sitting on top of the sheep's crown
    add_sculpted_puff(
        bm_head, uv_h, col_h,
        center=Vector((0.0, 0.45, 0.725)),
        scale=(0.098, 0.105, 0.082),
        color_fn=fleece_fn,
        subdivisions=2,
        lump_amp=0.10,
        lump_freq=3.2,
        seed=15.3,
    )

    # Drooping outward-angled sheep ears
    for sx in (-1.0, 1.0):
        ear_path = [
            (Vector((sx * 0.075, 0.44, 0.66)), 0.018, 0.024),
            (Vector((sx * 0.135, 0.45, 0.63)), 0.015, 0.036),
            (Vector((sx * 0.180, 0.46, 0.59)), 0.011, 0.028),
        ]
        ear_tip = Vector((sx * 0.200, 0.465, 0.565))

        def s_ear_fn(p: Vector, n: Vector) -> tuple[float, float, float, float]:
            if n.z < -0.25:
                return shade_travel_poster(ear_inner, n, ao=0.88, min_lum=0.20)
            return dark_face_fn(p, n)

        add_swept_tube(bm_head, uv_h, col_h, ear_path, 6, s_ear_fn, end_tip=ear_tip)

    # Expressive dark eyes on head sides
    eye_fn = lambda p, n: shade_travel_poster(eye_srgb, n, ao=0.95, min_lum=0.185)
    for sx in (-1.0, 1.0):
        add_sculpted_puff(
            bm_head, uv_h, col_h,
            center=Vector((sx * 0.078, 0.505, 0.645)),
            scale=(0.016, 0.019, 0.018),
            color_fn=eye_fn,
            subdivisions=1,
            lump_amp=0.0,
            seed=3.0,
        )

    obj_head = finalize_part("Head", bm_head, head_pivot, mat, asset_id)

    # --- 3) TAIL: stubby wagging woolly puff embedded in rump ---
    bm_tail = bmesh.new()
    uv_t = bm_tail.loops.layers.uv.new("UVMap")
    col_t = bm_tail.loops.layers.color.new("Col")
    add_sculpted_puff(
        bm_tail, uv_t, col_t,
        center=Vector((0.0, -0.44, 0.49)),
        scale=(0.068, 0.075, 0.105),
        color_fn=fleece_fn,
        subdivisions=2,
        lump_amp=0.09,
        lump_freq=3.0,
        seed=19.4,
        rot_euler=(math.radians(24.0), 0.0, 0.0),
    )
    obj_tail = finalize_part("Tail", bm_tail, tail_pivot, mat, asset_id)

    # --- 4..7) FOUR SLENDER DARK SHEEP LEGS ---
    def sheep_leg_fn(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        if p.z < 0.06:
            return shade_travel_poster(hoof_srgb, n, ao=0.90, min_lum=0.185)
        return shade_travel_poster(face_srgb, n, ao=0.88 + 0.10 * clamp01(p.z / 0.45), min_lum=0.19)

    leg_objs: list[bpy.types.Object] = []
    for pname, piv, is_front in (
        ("LegFL", leg_fl_pivot, True),
        ("LegFR", leg_fr_pivot, True),
        ("LegBL", leg_bl_pivot, False),
        ("LegBR", leg_br_pivot, False),
    ):
        bm_l = bmesh.new()
        uv_l = bm_l.loops.layers.uv.new("UVMap")
        col_l = bm_l.loops.layers.color.new("Col")
        hock_dy = 0.0 if is_front else -0.025
        stations = [
            (0.51, 0.00, 0.056, 0.064),    # Rounded socket inside fleece
            (0.40, 0.00, 0.052, 0.058),    # Upper leg
            (0.24, hock_dy, 0.036, 0.040), # Knee / hock
            (0.08, 0.00, 0.031, 0.034),    # Cannon
            (0.04, 0.005, 0.033, 0.040),   # Hoof crown
            (0.00, 0.010, 0.035, 0.044),   # Hoof sole at exact Z = 0.0
        ]
        rings = [
            make_ellipse_ring(
                Vector((piv.x, piv.y + dy, z)), right, Vector((0, 1, 0)), rx, ry, 6, phase=math.pi / 6.0
            )
            for z, dy, rx, ry in stations
        ]
        add_loft_shell(
            bm_l, uv_l, col_l, rings, sheep_leg_fn,
            start_tip=Vector((piv.x, piv.y, 0.55)),
            end_tip=None,
        )
        leg_objs.append(finalize_part(pname, bm_l, piv, mat, asset_id))

    return [obj_body, obj_head, obj_tail, *leg_objs]


# ---------------------------------------------------------------------------
# 4) Stocky Cheerful Farm Pig: `pp_pig`
# ---------------------------------------------------------------------------


def build_pig(mat: bpy.types.Material) -> list[bpy.types.Object]:
    """Build all 7 rigid parts of `pp_pig` (~1.15 m long, ~0.72 m tall,
    ~0.52 m wide) with warm dusty terracotta-pink hide, plump barrel torso,
    upturned snout disc with recessed nostrils, forward-folding floppy ears,
    dark split-hoof trotters, and 3D corkscrew curly tail."""
    asset_id = "pp_pig"
    hide_lit = hex_srgb(0xDF9C8E)      # Warm dusty terracotta-pink (NOT neon bubblegum!)
    hide_mid = hex_srgb(0xCE8779)
    hide_belly = hex_srgb(0xBF766A)
    snout_disc = hex_srgb(0xE6A79A)
    nostril_col = hex_srgb(0x5B3B39)
    hoof_col = hex_srgb(0x4E3B39)
    ear_inner = hex_srgb(0xE8B2A5)
    eye_col = hex_srgb(0x2A2C32)

    def pig_hide_fn(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        t = clamp01((p.z - 0.24) / 0.44)
        base = lerp3(hide_belly, hide_lit, t)
        if abs(n.z) < 0.35:
            base = lerp3(base, hide_mid, 0.25)
        ao = 0.84 + 0.16 * t
        return shade_travel_poster(base, n, ao=ao, min_lum=0.20)

    body_pivot = Vector((0.0, 0.0, 0.44))
    head_pivot = Vector((0.0, 0.29, 0.44))
    tail_pivot = Vector((0.0, -0.41, 0.53))
    leg_fl_pivot = Vector((-0.13, 0.22, 0.30))
    leg_fr_pivot = Vector((0.13, 0.22, 0.30))
    leg_bl_pivot = Vector((-0.13, -0.26, 0.31))
    leg_br_pivot = Vector((0.13, -0.26, 0.31))

    right = Vector((1.0, 0.0, 0.0))
    up = Vector((0.0, 0.0, 1.0))

    # --- 1) BODY: plump barrel torso with sturdy shoulders and rounded ham rump ---
    bm_body = bmesh.new()
    uv_b = bm_body.loops.layers.uv.new("UVMap")
    col_b = bm_body.loops.layers.color.new("Col")

    # (y, zc, rx, rz, top_flat, bot_flat, pear)
    pig_torso_spec = [
        (-0.44, 0.47, 0.13, 0.15, 0.08, 0.06, 0.00),  # Rounded ham end
        (-0.36, 0.47, 0.21, 0.21, 0.10, 0.08, 0.04),  # Plump ham rump
        (-0.20, 0.47, 0.245, 0.24, 0.10, 0.12, 0.08), # Rear barrel
        ( 0.00, 0.46, 0.255, 0.25, 0.10, 0.14, 0.10), # Full plump mid-belly (0.71 m tall, 0.51 m wide)
        ( 0.20, 0.45, 0.245, 0.24, 0.10, 0.12, 0.06), # Sturdy shoulders
        ( 0.34, 0.44, 0.195, 0.20, 0.10, 0.10, 0.02), # Thick neck-shoulder collar
        ( 0.41, 0.43, 0.13, 0.14, 0.08, 0.08, 0.00),  # Front chest cap
    ]
    p_rings = [
        make_ellipse_ring(
            Vector((0.0, y, zc)), right, up, rx, rz, 10,
            top_flat=tf, bot_flat=bf, pear=pr, phase=math.pi / 10.0,
        )
        for y, zc, rx, rz, tf, bf, pr in pig_torso_spec
    ]
    add_loft_shell(
        bm_body, uv_b, col_b, p_rings, pig_hide_fn,
        start_tip=Vector((0.0, -0.47, 0.48)),
        end_tip=Vector((0.0, 0.44, 0.43)),
    )
    obj_body = finalize_part("Body", bm_body, body_pivot, mat, asset_id)

    # --- 2) HEAD: thick neck socket, chubby jowls, upturned snout disc + recessed nostrils, floppy ears, eyes ---
    bm_head = bmesh.new()
    uv_h = bm_head.loops.layers.uv.new("UVMap")
    col_h = bm_head.loops.layers.color.new("Col")

    def pig_head_fn(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        if p.y > 0.565:
            return shade_travel_poster(snout_disc, n, ao=0.96, min_lum=0.22)
        return pig_hide_fn(p, n)

    # Sculpted pig head & snout (embedded back to y=0.20 inside shoulders!)
    ph_spec = [
        (Vector((0.0, 0.20, 0.44)), 0.16, 0.17,  0.0, 0.08, 0.08, 0.04),  # Deep shoulder socket
        (Vector((0.0, 0.31, 0.46)), 0.165, 0.175, 4.0, 0.08, 0.10, 0.08), # Thick pig neck / jowl base
        (Vector((0.0, 0.41, 0.48)), 0.155, 0.165, -8.0, 0.10, 0.14, 0.10),# Chubby cheeks & forehead
        (Vector((0.0, 0.50, 0.46)), 0.108, 0.112, -6.0, 0.12, 0.14, 0.06),# Tapered face
        (Vector((0.0, 0.565, 0.45)), 0.076, 0.072, 10.0, 0.10, 0.10, 0.00),# Snout bridge (slight upturn!)
        (Vector((0.0, 0.618, 0.462)), 0.082, 0.066, 14.0, 0.12, 0.12, 0.00),# Flared upturned snout disc rim
        (Vector((0.0, 0.628, 0.465)), 0.074, 0.058, 14.0, 0.12, 0.12, 0.00),# Crisp chamfered flat front disc
    ]
    ph_rings: list[list[Vector]] = []
    for pos, rx, rz, pdeg, tf, bf, pr in ph_spec:
        prad = math.radians(pdeg)
        lu = Vector((0.0, -math.sin(prad), math.cos(prad)))
        ph_rings.append(
            make_ellipse_ring(pos, right, lu, rx, rz, 8, top_flat=tf, bot_flat=bf, pear=pr, phase=math.pi / 8.0)
        )
    add_loft_shell(
        bm_head, uv_h, col_h, ph_rings, pig_head_fn,
        start_tip=Vector((0.0, 0.16, 0.44)),
        end_tip=None,
    )

    # Two distinct dark sculpted nostril accents seated cleanly on the flat snout face
    nostril_fn = lambda p, n: shade_travel_poster(nostril_col, n, ao=0.88, min_lum=0.185)
    for sx in (-1.0, 1.0):
        add_sculpted_puff(
            bm_head, uv_h, col_h,
            center=Vector((sx * 0.030, 0.628, 0.468)),
            scale=(0.013, 0.008, 0.017),
            color_fn=nostril_fn,
            subdivisions=1,
            lump_amp=0.0,
            seed=1.0,
        )

    # Cute forward-folding floppy ears (broad triangular-leaf flaps folding snugly over brow!)
    for sx in (-1.0, 1.0):
        ear_path = [
            (Vector((sx * 0.088, 0.39, 0.565)), 0.018, 0.038),
            (Vector((sx * 0.135, 0.435, 0.590)), 0.015, 0.056),
            (Vector((sx * 0.148, 0.495, 0.578)), 0.012, 0.048),
            (Vector((sx * 0.138, 0.545, 0.550)), 0.008, 0.026),
        ]
        ear_tip = Vector((sx * 0.128, 0.568, 0.532))

        def p_ear_fn(p: Vector, n: Vector) -> tuple[float, float, float, float]:
            if n.z < -0.25:
                return shade_travel_poster(ear_inner, n, ao=0.92, min_lum=0.22)
            return pig_hide_fn(p, n)

        add_swept_tube(bm_head, uv_h, col_h, ear_path, 6, p_ear_fn, end_tip=ear_tip)

    # Expressive dark eyes set cleanly on the sides of the head
    eye_fn = lambda p, n: shade_travel_poster(eye_col, n, ao=0.95, min_lum=0.185)
    for sx in (-1.0, 1.0):
        add_sculpted_puff(
            bm_head, uv_h, col_h,
            center=Vector((sx * 0.118, 0.475, 0.525)),
            scale=(0.017, 0.020, 0.019),
            color_fn=eye_fn,
            subdivisions=1,
            lump_amp=0.0,
            seed=5.0,
        )

    obj_head = finalize_part("Head", bm_head, head_pivot, mat, asset_id)

    # --- 3) TAIL: unmistakable 3D corkscrew curly pig tail! ---
    bm_tail = bmesh.new()
    uv_t = bm_tail.loops.layers.uv.new("UVMap")
    col_t = bm_tail.loops.layers.color.new("Col")

    # Spiral curling outward-back-up-around through 1.25 turns so it reads from every angle
    curl_path: list[tuple[Vector, float, float]] = [
        (Vector((0.0, -0.37, 0.53)), 0.025, 0.025),  # Embedded cleanly inside rump
        (Vector((0.0, -0.43, 0.535)), 0.022, 0.022), # Tail exit
    ]
    n_curl = 11
    for i in range(n_curl):
        t = (i + 1) / n_curl
        ang = t * 2.0 * math.pi * 1.25  # 450-degree corkscrew curl!
        loop_r = 0.050 * (1.0 - 0.30 * t)
        cx = math.sin(ang) * loop_r
        cy = -0.46 - 0.070 * t - 0.020 * (1.0 - math.cos(ang))
        cz = 0.555 + (1.0 - math.cos(ang)) * loop_r * 0.88
        rad = 0.020 * (1.0 - 0.48 * t)
        curl_path.append((Vector((cx, cy, cz)), rad, rad))

    last_p = curl_path[-1][0]
    prev_p = curl_path[-2][0]
    curl_tip = last_p + (last_p - prev_p).normalized() * 0.018
    add_swept_tube(
        bm_tail, uv_t, col_t, curl_path, 5, pig_hide_fn,
        start_tip=Vector((0.0, -0.35, 0.53)),
        end_tip=curl_tip,
    )
    obj_tail = finalize_part("Tail", bm_tail, tail_pivot, mat, asset_id)

    # --- 4..7) FOUR STURDY SHORT TROTTER LEGS WITH DARK SPLIT-HOOF TIPS ---
    def pig_leg_fn(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        if p.z < 0.068:
            return shade_travel_poster(hoof_col, n, ao=0.92, min_lum=0.185)
        return pig_hide_fn(p, n)

    leg_objs: list[bpy.types.Object] = []
    for pname, piv, is_front in (
        ("LegFL", leg_fl_pivot, True),
        ("LegFR", leg_fr_pivot, True),
        ("LegBL", leg_bl_pivot, False),
        ("LegBR", leg_br_pivot, False),
    ):
        bm_l = bmesh.new()
        uv_l = bm_l.loops.layers.uv.new("UVMap")
        col_l = bm_l.loops.layers.color.new("Col")
        hock_dy = 0.0 if is_front else -0.022
        stations = [
            (0.41, 0.00, 0.072, 0.082),     # Rounded shoulder/ham socket inside body
            (0.30, 0.00, 0.068, 0.076),     # Upper trotter
            (0.18, hock_dy, 0.048, 0.052),  # Knee / hock
            (0.08, 0.00, 0.038, 0.042),     # Lower trotter
            (0.045, 0.006, 0.040, 0.048),   # Hoof crown
            (0.00, 0.012, 0.043, 0.054),    # Hoof sole at exact Z = 0.0
        ]
        rings = [
            make_ellipse_ring(
                Vector((piv.x, piv.y + dy, z)), right, Vector((0, 1, 0)), rx, ry, 6, phase=math.pi / 6.0
            )
            for z, dy, rx, ry in stations
        ]
        add_loft_shell(
            bm_l, uv_l, col_l, rings, pig_leg_fn,
            start_tip=Vector((piv.x, piv.y, 0.45)),
            end_tip=None,
        )
        leg_objs.append(finalize_part(pname, bm_l, piv, mat, asset_id))

    return [obj_body, obj_head, obj_tail, *leg_objs]


# ---------------------------------------------------------------------------
# Multi-part glTF export and strict programmatic verification
# ---------------------------------------------------------------------------


def export_animal_gltf(parts: list[bpy.types.Object], asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in parts:
        obj.hide_render = False
        obj.hide_viewport = False
        obj.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]

    kw = dict(
        filepath=path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=False,  # Preserve part pivot translations!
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
        raise RuntimeError(f"export failed for {asset_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Point external texture URI strictly to ../textures/animal_coat.png & prune stray copies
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

    # Enforce strict opaque matte PBR contract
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
        exts = mat.setdefault("extensions", {})
        exts["KHR_materials_specular"] = {"specularFactor": 0.0}

    # PRESERVE `translation` on every exported glTF node!
    # Normalize node names to canonical part names (strip `{asset_id}__` prefix)
    # and only pop near-identity `rotation` and `scale`.
    prefix = f"{asset_id}__"
    for node in doc.get("nodes", []):
        nname = node.get("name", "")
        if nname.startswith(prefix):
            node["name"] = nname[len(prefix) :]
        rot = node.get("rotation")
        if rot is not None and abs(rot[0]) < 1e-5 and abs(rot[1]) < 1e-5 and abs(rot[2]) < 1e-5 and abs(abs(rot[3]) - 1.0) < 1e-5:
            node.pop("rotation", None)
        sc = node.get("scale")
        if sc is not None and all(abs(v - 1.0) < 1e-5 for v in sc):
            node.pop("scale", None)
        # Round tiny floating-point noise on translation cleanly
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


def verify_animal_gltf(path: str, asset_id: str, tri_range: tuple[int, int]) -> dict:
    """Strictly verify exported 7-part rigid animal glTF against the contract."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    nodes = doc.get("nodes", [])
    node_names = [n.get("name") for n in nodes]
    assert set(node_names) == set(PART_NAMES) and len(nodes) == 7, (
        f"{asset_id}: expected exact 7 parts {PART_NAMES}, got {node_names}"
    )

    # Strict PBR material checks
    assert len(doc.get("materials", [])) == 1, f"{asset_id}: expected 1 shared material"
    mat = doc["materials"][0]
    pbr = mat["pbrMetallicRoughness"]
    assert mat.get("alphaMode") == "OPAQUE", f"{asset_id}: alphaMode != OPAQUE"
    assert mat.get("doubleSided") is False, f"{asset_id}: doubleSided not false"
    assert pbr["metallicFactor"] == 0.0, f"{asset_id}: metallic != 0"
    assert abs(pbr["roughnessFactor"] - ROUGHNESS_MATTE) < 1e-4, f"{asset_id}: roughness mismatch"
    spec = mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor")
    assert spec == 0.0, f"{asset_id}: specularFactor != 0"
    assert doc["images"][0]["uri"] == f"../textures/{TEX_NAME}", f"{asset_id}: wrong texture URI"

    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    max_r = 0.0
    total_tris = 0
    c0_min = 1.0
    c0_max = 0.0
    pivots: dict[str, list[float]] = {}

    for node in nodes:
        pname = node["name"]
        for forbidden in ("rotation", "scale", "matrix"):
            assert forbidden not in node, f"{asset_id}.{pname}: unexpected '{forbidden}' transform"
        tx, ty, tz = node.get("translation", [0.0, 0.0, 0.0])
        pivots[pname] = [round(tx, 4), round(ty, 4), round(tz, 4)]

        mesh_def = doc["meshes"][node["mesh"]]
        for prim in mesh_def["primitives"]:
            attrs = prim["attributes"]
            assert "COLOR_0" in attrs, f"{asset_id}.{pname}: missing COLOR_0"
            assert "COLOR_1" not in attrs, f"{asset_id}.{pname}: unexpected COLOR_1"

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

    assert tri_range[0] <= total_tris <= tri_range[1], (
        f"{asset_id}: total tris={total_tris} outside target {tri_range}"
    )
    assert abs(mins[1]) < 0.005, f"{asset_id}: hooves min Y={mins[1]:.5f} != 0.0"
    assert c0_max > 0.40, f"{asset_id}: suspicious linear COLOR_0 max={c0_max:.4f}"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    mins_r = [round(v, 3) for v in mins]
    return dict(
        id=asset_id,
        triangles=total_tris,
        height_m=size[1],
        footprint_radius_m=round(max_r, 3),
        aabb_min_m=mins_r,
        aabb_size_m=size,
        material_count=1,
        mesh_count=7,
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


# ---------------------------------------------------------------------------
# Preview renders: lineup, 2x2 detail hero shots, and pose verification
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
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
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam.location = loc
    forward = (target - loc).normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def _spawn_animal_instance(
    parts: list[bpy.types.Object],
    prefix: str,
    world_pos: tuple[float, float, float],
    yaw_deg: float = 0.0,
    part_rotations: dict[str, tuple[float, float, float]] | None = None,
) -> list[bpy.types.Object]:
    """Instantiate a 7-part animal under a root Empty at `world_pos` / `yaw_deg`
    with optional per-part local Euler rotations (in degrees) around each part's
    joint pivot!"""
    root = bpy.data.objects.new(f"{prefix}_root", None)
    root.location = world_pos
    root.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    bpy.context.collection.objects.link(root)

    created = [root]
    rots = part_rotations or {}
    for src in parts:
        part_name = src.get("pp_part_name", src.name)
        dup = src.copy()
        dup.name = f"{prefix}_{part_name}"
        dup.parent = root
        dup.location = src.location.copy()
        rx, ry, rz = rots.get(part_name, (0.0, 0.0, 0.0))
        dup.rotation_euler = (math.radians(rx), math.radians(ry), math.radians(rz))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)
    return created


def _setup_studio_lighting(sky_rgba=(0.56, 0.72, 0.84, 1.0)) -> list[bpy.types.Object]:
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("AnimalStudioWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = sky_rgba
        bg.inputs[1].default_value = 0.82

    created: list[bpy.types.Object] = []
    # Warm morning alpine key light from front-left-above (camera side!)
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.75
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(48), math.radians(8), math.radians(-32))
    created.append(sun)

    # Cool alpine sky fill from front-right (camera side!)
    bpy.ops.object.light_add(type="AREA", location=(6.0, -9.0, 4.5))
    fill = bpy.context.active_object
    fill.data.energy = 320.0
    fill.data.size = 10.0
    fill.data.color = (0.82, 0.91, 1.0)
    fill.rotation_euler = (math.radians(65), 0.0, math.radians(28))
    created.append(fill)

    # Gentle back rim light to separate silhouettes cleanly
    bpy.ops.object.light_add(type="AREA", location=(-4.0, 8.0, 4.2))
    rim = bpy.context.active_object
    rim.data.energy = 140.0
    rim.data.size = 8.0
    rim.data.color = (1.0, 0.95, 0.86)
    rim.rotation_euler = (math.radians(-62), 0.0, math.radians(160))
    created.append(rim)
    return created


def _render_frame(out_path: str, width: int, height: int, samples: int = 36) -> None:
    scene = bpy.context.scene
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
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)


def _clear_preview_objects(created: list[bpy.types.Object]) -> None:
    for o in created:
        if o and o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)


def render_previews(animals: dict[str, list[bpy.types.Object]]) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    # Hide original template parts from render
    for parts in animals.values():
        for p in parts:
            p.hide_render = True

    mat_floor = _make_simple_mat("StudioPasture", (0.34, 0.48, 0.27, 1.0))
    mat_scale = _make_simple_mat("ScalePostOrange", (0.92, 0.36, 0.10, 1.0))
    mat_band = _make_simple_mat("ScaleBandWhite", (0.95, 0.96, 0.98, 1.0))

    # --- 1) LINEUP: all 4 side-by-side 3/4 view + Z=0 studio floor + 1.8m scale post ---
    created = _setup_studio_lighting()
    bpy.ops.mesh.primitive_plane_add(size=24.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.data.materials.append(mat_floor)
    created.append(floor)

    # Yaw -128 deg so animals face front-right toward the camera on -Y (showing 3/4 side + face!)
    lineup_pos = [
        ("pp_cow_holstein", (-2.70, 0.0, 0.0), -122.0),
        ("pp_cow_brown",    (-0.45, 0.0, 0.0), -122.0),
        ("pp_sheep",        ( 1.45, 0.0, 0.0), -124.0),
        ("pp_pig",          ( 2.95, 0.0, 0.0), -124.0),
    ]
    for aid, pos, yaw in lineup_pos:
        created.extend(_spawn_animal_instance(animals[aid], f"lineup_{aid}", pos, yaw))

    # 1.80 m scale reference post with 1.00 m white tick band on the far right
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(4.05, 0.0, 0.90))
    sp = bpy.context.active_object
    sp.scale = (0.08, 0.08, 1.80)
    sp.data.materials.append(mat_scale)
    created.append(sp)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(4.05, 0.0, 1.00))
    sb = bpy.context.active_object
    sb.scale = (0.095, 0.095, 0.04)
    sb.data.materials.append(mat_band)
    created.append(sb)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 45.0
    _aim_camera(cam, Vector((0.35, -10.8, 2.35)), Vector((0.35, 0.0, 0.72)))
    bpy.context.scene.camera = cam
    created.append(cam)

    _render_frame(os.path.join(PREVIEW_DIR, "pp_animals_lineup.png"), 1280, 640, samples=36)
    _clear_preview_objects(created)

    # --- 2) DETAIL 2x2: close-up 3/4 hero views of each animal ---
    tile_w, tile_h = 640, 480
    detail_specs = [
        ("pp_cow_holstein", -125.0, Vector((0.15, -3.55, 1.25)), Vector((0.05, 0.05, 0.80))),
        ("pp_cow_brown",    -125.0, Vector((0.15, -3.55, 1.25)), Vector((0.05, 0.05, 0.80))),
        ("pp_sheep",        -128.0, Vector((0.08, -2.15, 0.82)), Vector((0.02, 0.02, 0.46))),
        ("pp_pig",          -128.0, Vector((0.08, -2.05, 0.76)), Vector((0.02, 0.02, 0.40))),
    ]
    tile_paths: list[str] = []
    for idx, (aid, yaw, cam_loc, cam_tgt) in enumerate(detail_specs):
        created = _setup_studio_lighting()
        bpy.ops.mesh.primitive_plane_add(size=16.0, location=(0.0, 0.0, 0.0))
        fl = bpy.context.active_object
        fl.data.materials.append(mat_floor)
        created.append(fl)

        created.extend(_spawn_animal_instance(animals[aid], f"detail_{aid}", (0.0, 0.0, 0.0), yaw))
        bpy.ops.object.camera_add()
        cam = bpy.context.active_object
        cam.data.type = "PERSP"
        cam.data.lens = 50.0
        _aim_camera(cam, cam_loc, cam_tgt)
        bpy.context.scene.camera = cam
        created.append(cam)

        tpath = os.path.join(PREVIEW_DIR, f"_tmp_detail_{idx}.png")
        _render_frame(tpath, tile_w, tile_h, samples=32)
        tile_paths.append(tpath)
        _clear_preview_objects(created)

    # Composite 2x2 grid into pp_animals_detail.png (top-left=holstein, top-right=brown, bot-left=sheep, bot-right=pig)
    out_w, out_h = tile_w * 2, tile_h * 2
    comp = bpy.data.images.new("DetailComp", out_w, out_h, alpha=False)
    comp_buf = [0.0] * (out_w * out_h * 4)
    # Blender image buffer y=0 is bottom row
    placements = [
        (0, tile_h),      # 0: Holstein (top-left)
        (tile_w, tile_h), # 1: Brown (top-right)
        (0, 0),           # 2: Sheep (bottom-left)
        (tile_w, 0),      # 3: Pig (bottom-right)
    ]
    for tpath, (ox, oy) in zip(tile_paths, placements):
        timg = bpy.data.images.load(tpath)
        px = list(timg.pixels)
        for row in range(tile_h):
            src_start = row * tile_w * 4
            dst_start = ((oy + row) * out_w + ox) * 4
            comp_buf[dst_start : dst_start + tile_w * 4] = px[src_start : src_start + tile_w * 4]
        bpy.data.images.remove(timg)
        if os.path.isfile(tpath):
            os.remove(tpath)

    comp.pixels.foreach_set(comp_buf)
    comp.update()
    detail_out = os.path.join(PREVIEW_DIR, "pp_animals_detail.png")
    comp.filepath_raw = detail_out
    comp.file_format = "PNG"
    comp.save()
    bpy.data.images.remove(comp)
    print(f"composited {detail_out} ({out_w}x{out_h})")

    # --- 3) POSES: grazing Holstein cow, walking sheep mid-stride, trotting pig mid-stride ---
    created = _setup_studio_lighting()
    bpy.ops.mesh.primitive_plane_add(size=22.0, location=(0.0, 0.0, 0.0))
    fl = bpy.context.active_object
    fl.data.materials.append(mat_floor)
    created.append(fl)

    # Grazing Holstein cow: Head pitched -58 deg down to grass, Tail swung 18 deg
    created.extend(
        _spawn_animal_instance(
            animals["pp_cow_holstein"],
            "pose_cow",
            (-1.95, 0.0, 0.0),
            yaw_deg=-108.0,
            part_rotations={
                "Head": (-58.0, 0.0, 0.0),
                "Tail": (6.0, 0.0, 18.0),
            },
        )
    )
    # Walking sheep mid-stride: diagonal legs swung +-22 deg
    created.extend(
        _spawn_animal_instance(
            animals["pp_sheep"],
            "pose_sheep",
            (0.45, 0.0, 0.0),
            yaw_deg=-106.0,
            part_rotations={
                "Head": (-10.0, 0.0, 0.0),
                "Tail": (0.0, 0.0, 16.0),
                "LegFL": (22.0, 0.0, 0.0),
                "LegBR": (22.0, 0.0, 0.0),
                "LegFR": (-22.0, 0.0, 0.0),
                "LegBL": (-22.0, 0.0, 0.0),
            },
        )
    )
    # Trotting pig mid-stride: diagonal legs swung +-22 deg
    created.extend(
        _spawn_animal_instance(
            animals["pp_pig"],
            "pose_pig",
            (2.25, 0.0, 0.0),
            yaw_deg=-106.0,
            part_rotations={
                "Head": (6.0, 0.0, 0.0),
                "Tail": (0.0, 0.0, -20.0),
                "LegFL": (22.0, 0.0, 0.0),
                "LegBR": (22.0, 0.0, 0.0),
                "LegFR": (-22.0, 0.0, 0.0),
                "LegBL": (-22.0, 0.0, 0.0),
            },
        )
    )

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 45.0
    _aim_camera(cam, Vector((0.15, -8.6, 1.85)), Vector((0.15, 0.0, 0.65)))
    bpy.context.scene.camera = cam
    created.append(cam)

    _render_frame(os.path.join(PREVIEW_DIR, "pp_animals_poses.png"), 1280, 640, samples=36)
    _clear_preview_objects(created)


# ---------------------------------------------------------------------------
# Manifest upsert (preserves all existing entries)
# ---------------------------------------------------------------------------


def upsert_manifest(entries: list[dict]) -> None:
    with open(MANIFEST_PATH, encoding="utf-8") as f:
        manifest = json.load(f)

    assets: list[dict] = manifest["assets"]
    by_id = {e["id"]: e for e in entries}
    seen: set[str] = set()
    for i, item in enumerate(assets):
        aid = item.get("id")
        if aid in by_id:
            assets[i] = by_id[aid]
            seen.add(aid)
    for e in entries:
        if e["id"] not in seen:
            assets.append(e)

    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")
    print(f"updated {MANIFEST_PATH} ({len(entries)} animal entries upserted)")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_path = generate_coat_texture()
    mat_coat = make_coat_material(tex_path)

    animals: dict[str, list[bpy.types.Object]] = {
        "pp_cow_holstein": build_cow("pp_cow_holstein", "holstein", mat_coat),
        "pp_cow_brown": build_cow("pp_cow_brown", "brown", mat_coat),
        "pp_sheep": build_sheep(mat_coat),
        "pp_pig": build_pig(mat_coat),
    }

    specs = [
        (
            "pp_cow_holstein",
            (900, 1600),
            "Sculpted 7-part rigid Holstein dairy cow (~2.15 m long, facing glTF -Z, standing hooves at Y = 0.0). Asymmetric charcoal-slate patches on warm dairy cream, rosy-tan muzzle, ivory-tan horns, cupped ears, udder with 4 teats, alpine leather collar & brass cowbell. Preserves joint pivot translations on Body, Head, Tail, LegFL, LegFR, LegBL, LegBR. tools/models/pp_animals.py.",
        ),
        (
            "pp_cow_brown",
            (900, 1600),
            "Sculpted 7-part rigid Alpine Swiss Brown / Simmental mountain cow (~2.15 m long, facing glTF -Z, standing hooves at Y = 0.0). Warm chestnut/caramel hide, creamy white facial blaze, belly, lower stockings, and tail tuft, brass alpine cowbell. Preserves joint pivot translations on Body, Head, Tail, LegFL, LegFR, LegBL, LegBR. tools/models/pp_animals.py.",
        ),
        (
            "pp_sheep",
            (800, 1500),
            "Sculpted 7-part rigid chunky woolly alpine sheep (~1.18 m long, facing glTF -Z, standing hooves at Y = 0.0). Layered overlapping subdivisions=2 faceted ivory-cream wool cushions, dark charcoal-brown face, drooping ears, forehead wool cap, slender legs, and stubby woolly tail. Preserves joint pivot translations on Body, Head, Tail, LegFL, LegFR, LegBL, LegBR. tools/models/pp_animals.py.",
        ),
        (
            "pp_pig",
            (700, 1350),
            "Sculpted 7-part rigid stocky farm pig (~1.15 m long, facing glTF -Z, standing hooves at Y = 0.0). Plump faceted barrel torso, warm dusty terracotta-pink hide, upturned snout disc with recessed nostrils, forward-folding floppy ears, dark split-hoof trotters, and 3D corkscrew curly tail. Preserves joint pivot translations on Body, Head, Tail, LegFL, LegFR, LegBL, LegBR. tools/models/pp_animals.py.",
        ),
    ]

    manifest_entries: list[dict] = []
    stats_report: list[dict] = []
    for asset_id, tri_range, notes in specs:
        gltf_path = export_animal_gltf(animals[asset_id], asset_id)
        info = verify_animal_gltf(gltf_path, asset_id, tri_range)
        stats_report.append(info)
        print(
            f"VERIFIED {asset_id}: tris={info['triangles']} parts={info['mesh_count']} "
            f"aabb_min={info['aabb_min_m']} aabb_size={info['aabb_size_m']} "
            f"c0=[{info['c0_min']}, {info['c0_max']}]"
        )
        print(f"  pivots: {json.dumps(info['pivots'])}")
        manifest_entries.append(
            {
                "id": asset_id,
                "pack": "penguin-pass",
                "kind": "animal",
                "path": f"res://assets/penguin-pass/models/{asset_id}.gltf",
                "license": "CC0-1.0",
                "triangles": info["triangles"],
                "height_m": info["height_m"],
                "footprint_radius_m": info["footprint_radius_m"],
                "origin_at_base": True,
                "lift_m": 0.0,
                "up_axis": "Y",
                "scale": "1 unit = 1 metre. 7 rigid part nodes preserve joint pivot translations in glTF Y-up space.",
                "material_count": info["material_count"],
                "mesh_count": info["mesh_count"],
                "alpha_cutout": False,
                "vertex_color": True,
                "vertex_color_use_as_albedo": False,
                "aabb_min_m": info["aabb_min_m"],
                "aabb_size_m": info["aabb_size_m"],
                "surfaces": info["surfaces"],
                "notes": notes,
            }
        )

    upsert_manifest(manifest_entries)
    render_previews(animals)
    print("PP_ANIMALS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
