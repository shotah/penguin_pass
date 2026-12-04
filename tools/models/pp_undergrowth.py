# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized undergrowth kit for Penguin Pass.

Outputs 7 opaque, flat-shaded matte glTF meshes (+ .bin) under
godot/assets/penguin-pass/models/, one shared 512x512 matte texture
(godot/assets/penguin-pass/textures/undergrowth_matte.png), and two preview
renders under tools/models/previews/:

1. pp_shrub_alpine_a.gltf   — lush multi-tiered faceted alpine bush (~1.1m tall, ~1.55m wide, buried root to -0.45m)
2. pp_shrub_alpine_b.gltf   — lower spreading juniper/heather bush (~0.75m tall, ~1.75m wide, buried root to -0.45m)
3. pp_shrub_flowering.gltf  — sculpted alpine bush with 20+ 5-petal rose/coral & cream-gold blooms (buried root to -0.45m)
4. pp_fern.gltf             — opaque stylized alpine fern rosette (~0.65m tall, ~1.15m wide)
5. pp_flowers_alpine_a.gltf — buttercup yellow & edelweiss cream wildflower patch
6. pp_flowers_alpine_b.gltf — alpine gentian blue & soft lilac wildflower patch
7. pp_desert_sage.gltf      — gnarled woody desert sagebrush with silver-sage & warm ochre tufts (~0.85m tall, ~1.30m wide, buried root to -0.45m)

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_undergrowth.py"

Pass --preview-only to skip writing into godot/assets/penguin-pass/.
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Euler, Vector
from mathutils.bvhtree import BVHTree

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
SCRATCH_TEX_DIR = os.path.join(PREVIEW_DIR, "_undergrowth_tex")

TEX_SIZE = 512
MATTE_TEX_NAME = "undergrowth_matte.png"


# ---------------------------------------------------------------------------
# Deterministic noise, colour, and math helpers
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(x: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + seed * 311.7) * 43758.5453123)


def hash2(x: float, y: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def value_noise_2d(x: float, y: float, period_x: int, period_y: int, seed: float) -> float:
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)

    x0 = ix % period_x
    x1 = (ix + 1) % period_x
    y0 = iy % period_y
    y1 = (iy + 1) % period_y

    a = hash2(x0, y0, seed)
    b = hash2(x1, y0, seed)
    c = hash2(x0, y1, seed)
    d = hash2(x1, y1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def fbm_periodic(u: float, v: float, freq_x: int, freq_y: int, octaves: int, seed: float) -> float:
    val = 0.0
    amp = 0.5
    norm = 0.0
    fx = freq_x
    fy = freq_y
    for o in range(octaves):
        val += amp * value_noise_2d(u * fx, v * fy, fx, fy, seed + o * 19.3)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    t = clamp01(t)
    return (lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t))


def hex_rgb(code: str) -> tuple[float, float, float]:
    s = code.lstrip("#")
    return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)


def srgb_luma(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def safe_rgba(
    c: tuple[float, float, float],
    ao: float = 1.0,
    min_luma: float = 0.20,
    max_luma: float = 0.90,
) -> tuple[float, float, float, float]:
    """Apply AO (clamped >= 0.58) and keep sRGB luminance in [min_luma, max_luma]."""
    ao_c = max(0.58, min(1.06, ao))
    r = clamp01(c[0] * ao_c)
    g = clamp01(c[1] * ao_c)
    b = clamp01(c[2] * ao_c)
    luma = srgb_luma((r, g, b))
    if luma < min_luma and luma > 1e-5:
        boost = min_luma / luma
        r, g, b = clamp01(r * boost), clamp01(g * boost), clamp01(b * boost)
    elif luma > max_luma:
        scale = max_luma / luma
        r, g, b = clamp01(r * scale), clamp01(g * scale), clamp01(b * scale)
    return (r, g, b, 1.0)


def ramp3(
    c_dark: tuple[float, float, float],
    c_mid: tuple[float, float, float],
    c_light: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    t = clamp01(t)
    if t < 0.5:
        return lerp3(c_dark, c_mid, t * 2.0)
    return lerp3(c_mid, c_light, (t - 0.5) * 2.0)


# ---------------------------------------------------------------------------
# Shared 512x512 neutral matte painterly texture (undergrowth_matte.png)
# ---------------------------------------------------------------------------


def generate_matte_texture(out_dir: str) -> str:
    """512x512 neutral bright matte gouache texture.

    Values sit in sRGB 0.90..1.00 with soft low-frequency painterly grain so
    vertex colours (COLOR_0) carry clean biome hues without muddiness while
    preserving subtle travel-poster surface warmth and baseColorFactor=[1,1,1,1].
    """
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, MATTE_TEX_NAME)
    n = TEX_SIZE
    buf = [0.0] * (n * n * 4)

    for py in range(n):
        v = py / n
        row = py * n
        for px in range(n):
            u = px / n
            macro = fbm_periodic(u, v, 4, 4, 2, 103.0)
            dab = fbm_periodic(u, v, 10, 10, 2, 167.0)
            weave = fbm_periodic(u, v, 6, 12, 1, 223.0)
            tone = 0.945 + (macro - 0.5) * 0.070 + (dab - 0.5) * 0.045 + (weave - 0.5) * 0.020
            r = clamp01(tone + (macro - 0.5) * 0.012)
            g = clamp01(tone + (dab - 0.5) * 0.008)
            b = clamp01(tone - (macro - 0.5) * 0.014)
            i = (row + px) * 4
            buf[i] = r
            buf[i + 1] = g
            buf[i + 2] = b
            buf[i + 3] = 1.0

    img = bpy.data.images.new(MATTE_TEX_NAME, n, n, alpha=False)
    img.pixels.foreach_set(buf)
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = path
    img.save()
    bpy.data.images.remove(img)
    print(f"wrote {path}")
    return path


# ---------------------------------------------------------------------------
# Geometry primitives (100% OPAQUE, flat-shaded, outward-wound)
# ---------------------------------------------------------------------------


def _orthonormal_frame(tangent: Vector) -> tuple[Vector, Vector]:
    n = tangent.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(n.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u = n.cross(ref).normalized()
    v = n.cross(u).normalized()
    return u, v


def _add_face_outward(
    bm: bmesh.types.BMesh,
    verts: tuple[bmesh.types.BMVert, ...],
    expected_out: Vector,
    uv_layer,
    col_layer,
    uvs: tuple[tuple[float, float], ...],
    cols: tuple[tuple[float, float, float, float], ...],
) -> bmesh.types.BMFace | None:
    v_list = list(verts)
    u_list = list(uvs)
    c_list = list(cols)
    if len(set(v_list)) < 3:
        return None
    e1 = v_list[1].co - v_list[0].co
    e2 = v_list[2].co - v_list[0].co
    cross = e1.cross(e2)
    if cross.length < 1e-9:
        return None
    if cross.dot(expected_out) < 0.0:
        v_list.reverse()
        u_list.reverse()
        c_list.reverse()
    try:
        face = bm.faces.new(v_list)
    except ValueError:
        return None
    face.material_index = 0
    face.smooth = False
    for loop, uv, col in zip(face.loops, u_list, c_list):
        loop[uv_layer].uv = uv
        loop[col_layer] = col
    return face


def _add_cleaved_foliage_lobe(
    bm_out: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radii: tuple[float, float, float],
    bush_z_max: float,
    palette: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]],
    lobe_tone: float,
    seed: float,
    side_cuts: int = 3,
    flat_top_bias: float = 0.0,
    ground_slice_z: float | None = None,
    tilt_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
    weld_dist: float | None = None,
    subdivisions: int = 2,
    bush_core: Vector | None = None,
    upright_bias: float = 0.0,
    min_z_clamp: float = -0.43,
    bottom_cut_ratio: float | None = None,
) -> None:
    """Sculpt one faceted matte foliage puff (subdivisions=2 -> ~55-85 tris).

    Uses a subdivided icosphere with organic botanical multi-lobe billowing,
    gentle directional plane trims (subtle underside undercut + soft crown/side
    bevels so the silhouette reads as lush cut-paper foliage rather than blocky
    fractured rock), and radial core-to-crown AO shading.
    """
    rx, ry, rz = radii
    if weld_dist is None:
        weld_dist = max(0.014, min(rx, ry, rz) * 0.14)
    if bush_core is None:
        bush_core = Vector((0.0, 0.0, bush_z_max * 0.34))

    bm_tmp = bmesh.new()
    bmesh.ops.create_icosphere(bm_tmp, subdivisions=subdivisions, radius=1.0)

    p1 = hash1(seed, 1.3) * math.tau
    p2 = hash1(seed, 2.7) * math.tau
    p3 = hash1(seed, 4.1) * math.tau
    p4 = hash1(seed, 5.9) * math.tau
    for v in bm_tmp.verts:
        x, y, z = v.co.x, v.co.y, v.co.z
        ang = math.atan2(y, x)
        # Multi-harmonic leafy billowing (breaks spherical symmetry into botanical tufts)
        lobe = (
            1.0
            + 0.12 * math.sin(ang * 3.0 + p1)
            + 0.08 * math.cos(ang * 4.0 + p2)
            + 0.07 * math.sin(ang * 2.0 + z * 2.6 + p3)
            + 0.05 * math.cos(z * 3.4 + p4)
        )
        # Cushion profile: plump mid-lower belly, slight undercut beneath, optional flat juniper pad
        if flat_top_bias > 0.05:
            shoulder = 1.0 + 0.16 * math.exp(-((z - 0.05) / 0.48) ** 2) - 0.14 * max(0.0, -z)
            z_shaped = z * (0.76 if z > 0.0 else 0.92) + 0.06 * math.sin(ang * 3.0 + p2) * (1.0 - abs(z))
        else:
            shoulder = 1.0 + 0.14 * math.exp(-((z + 0.12) / 0.52) ** 2) - 0.10 * max(0.0, z) - 0.12 * max(0.0, -z - 0.25)
            z_shaped = z + 0.06 * math.sin(ang * 3.0 + p1) * max(0.0, 1.0 - abs(z))
        if upright_bias > 0.0:
            # Slightly narrower waist and flared sunlit upper crown for desert sage tufts
            waist = 1.0 - upright_bias * 0.26 * max(0.0, -z) + upright_bias * 0.14 * max(0.0, z)
            shoulder *= waist
            z_shaped += upright_bias * 0.10 * max(0.0, z) * (0.5 + 0.5 * math.cos(ang * 3.0 + p3))
        v.co = Vector((x * rx * lobe * shoulder, y * ry * lobe * shoulder, z_shaped * rz))

    # Gentle directional graphic bevels (much lighter than rock cleavage so facets stay leafy & lush)
    bot_ratio = bottom_cut_ratio if bottom_cut_ratio is not None else lerp(0.84, 0.72, flat_top_bias)
    planes: list[tuple[Vector, float]] = [
        # Subtle shaded underside shelf
        (
            Vector(((hash1(seed, 5.1) - 0.5) * 0.20, (hash1(seed, 5.7) - 0.5) * 0.20, -1.0)).normalized(),
            rz * bot_ratio,
        ),
    ]
    if side_cuts > 0:
        top_tilt_x = (hash1(seed, 6.1) - 0.44) * 0.34
        top_tilt_y = (hash1(seed, 6.7) - 0.46) * 0.34
        planes.append(
            (
                Vector((top_tilt_x, top_tilt_y, 1.0)).normalized(),
                rz * lerp(0.95, 0.80, flat_top_bias),
            )
        )

    base_yaw = hash1(seed, 7.9) * math.tau
    for ci in range(side_cuts):
        a = base_yaw + (ci / max(side_cuts, 1)) * math.tau + (hash1(seed + ci * 9.1, 8.3) - 0.5) * 0.60
        elev = lerp(-0.10, 0.36 + 0.16 * flat_top_bias, hash1(seed + ci * 13.7, 9.1))
        n_vec = Vector((math.cos(a) * math.cos(elev), math.sin(a) * math.cos(elev), math.sin(elev))).normalized()
        eff_r = math.sqrt((n_vec.x * rx) ** 2 + (n_vec.y * ry) ** 2 + (n_vec.z * rz) ** 2)
        cut_d = eff_r * lerp(0.90, 0.97, hash1(seed + ci * 17.3, 10.7))
        planes.append((n_vec, cut_d))

    for n_vec, cut_d in planes:
        geom = bm_tmp.verts[:] + bm_tmp.edges[:] + bm_tmp.faces[:]
        ret = bmesh.ops.bisect_plane(
            bm_tmp,
            geom=geom,
            plane_co=n_vec * cut_d,
            plane_no=n_vec,
            clear_outer=True,
            clear_inner=False,
        )
        cut_edges = [e for e in ret["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        if cut_edges:
            bmesh.ops.contextual_create(bm_tmp, geom=cut_edges)

    rot = Euler(tilt_euler, "XYZ").to_matrix()
    for v in bm_tmp.verts:
        v.co = (rot @ v.co) + center
        if v.co.z < min_z_clamp:
            v.co.z = min_z_clamp

    if ground_slice_z is not None:
        z_low = min(v.co.z for v in bm_tmp.verts)
        if z_low < ground_slice_z:
            geom = bm_tmp.verts[:] + bm_tmp.edges[:] + bm_tmp.faces[:]
            ret = bmesh.ops.bisect_plane(
                bm_tmp,
                geom=geom,
                plane_co=Vector((0.0, 0.0, ground_slice_z)),
                plane_no=Vector((0.0, 0.0, -1.0)),
                clear_outer=True,
                clear_inner=False,
            )
            cut_edges = [e for e in ret["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
            if cut_edges:
                bmesh.ops.contextual_create(bm_tmp, geom=cut_edges)

    bmesh.ops.remove_doubles(bm_tmp, verts=bm_tmp.verts[:], dist=weld_dist)
    bmesh.ops.triangulate(bm_tmp, faces=bm_tmp.faces[:], quad_method="BEAUTY", ngon_method="BEAUTY")
    bmesh.ops.recalc_face_normals(bm_tmp, faces=bm_tmp.faces[:])

    c_dark, c_mid, c_light = palette
    vert_map: dict[bmesh.types.BMVert, bmesh.types.BMVert] = {}
    for v in bm_tmp.verts:
        vert_map[v] = bm_out.verts.new(v.co)

    for f in bm_tmp.faces:
        if len(f.verts) < 3:
            continue
        fn = f.normal.normalized()
        if ground_slice_z is not None and abs(ground_slice_z) < 1e-4 and fn.z < -0.98 and all(v.co.z <= 0.002 for v in f.verts):
            continue
        new_verts = tuple(vert_map[v] for v in f.verts)
        uvs = []
        cols = []
        up_bias = clamp01((fn.z + 0.72) / 1.72)
        sun_bias = clamp01((fn.x * 0.45 - fn.y * 0.35 + fn.z * 0.82 + 0.65) / 1.65)
        fc = f.calc_center_median()
        facet_jitter = (hash2(round(fc.x * 13.0, 2), round(fc.y * 13.0 + fc.z * 7.0, 2), seed) - 0.5) * 0.045
        for v in f.verts:
            wp = v.co
            loc = wp - center
            u_ang = (math.atan2(loc.y, loc.x) / math.tau + 0.5) * 0.84 + 0.08
            v_h = clamp01((loc.z / max(rz, 0.1) + 1.0) * 0.5) * 0.84 + 0.08
            uvs.append((u_ang, v_h))

            global_h = clamp01(wp.z / max(bush_z_max, 0.1))
            local_h = clamp01((loc.z / max(rz, 0.1) + 0.85) / 1.70)
            core_dist = (wp - bush_core).length
            core_ao = clamp01((core_dist - 0.12) / max(bush_z_max * 0.75, 0.45))
            t = clamp01(
                0.34 * global_h
                + 0.22 * local_h
                + 0.22 * up_bias
                + 0.14 * sun_bias
                + 0.08 * core_ao
                + facet_jitter
            )
            base_c = ramp3(c_dark, c_mid, c_light, t)
            ao = lerp(0.80, 1.04, clamp01(0.45 * global_h + 0.35 * up_bias + 0.20 * core_ao)) * lobe_tone
            cols.append(safe_rgba(base_c, ao=ao, min_luma=0.21, max_luma=0.89))

        _add_face_outward(bm_out, new_verts, fn, uv_layer, col_layer, tuple(uvs), tuple(cols))

    bm_tmp.free()


def _add_buried_root_skirt(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    rx_top: float,
    ry_top: float,
    rx_bot: float,
    ry_bot: float,
    z_top: float,
    z_collar: float,
    z_bottom: float,
    sides: int,
    col_top: tuple[float, float, float],
    col_mid: tuple[float, float, float],
    col_bot: tuple[float, float, float],
    seed: float,
) -> None:
    """Solid tapered buried lower foliage/root skirt down to z_bottom (-0.45 m).

    Prevents any flat floating bottom on sloped alpine/desert hills while staying
    100% hidden beneath Z=0 on flat ground and seamlessly shaded on steep slopes.
    """
    levels = [
        (z_top, rx_top * 0.86, ry_top * 0.86, col_top, 0.84, 0.18),
        (z_collar, rx_top, ry_top, col_top, 0.80, 0.40),
        (lerp(z_collar, z_bottom, 0.45), lerp(rx_top, rx_bot, 0.48), lerp(ry_top, ry_bot, 0.48), col_mid, 0.76, 0.65),
        (z_bottom, rx_bot, ry_bot, col_bot, 0.72, 0.88),
    ]
    p1 = hash1(seed, 2.1) * math.tau
    p2 = hash1(seed, 4.7) * math.tau
    rings: list[list[bmesh.types.BMVert]] = []
    ring_cols: list[tuple[float, float, float, float]] = []
    ring_vs: list[float] = []

    for lvl_i, (z_val, rx, ry, col, ao, v_coord) in enumerate(levels):
        ring = []
        for si in range(sides):
            ang = (si / sides) * math.tau
            undul = 1.0 + 0.11 * math.sin(ang * 3.0 + p1) + 0.07 * math.cos(ang * 5.0 + p2 + lvl_i * 0.4)
            px = math.cos(ang) * rx * undul
            py = math.sin(ang) * ry * undul
            ring.append(bm.verts.new(Vector((px, py, z_val))))
        rings.append(ring)
        ring_cols.append(safe_rgba(col, ao=ao, min_luma=0.21, max_luma=0.86))
        ring_vs.append(v_coord)

    # Top cap (tucked cleanly inside the bush interior)
    v_top_c = bm.verts.new(Vector((0.0, 0.0, z_top + 0.03)))
    c_top = ring_cols[0]
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm,
            (v_top_c, rings[0][si], rings[0][sj]),
            Vector((0.0, 0.0, 1.0)),
            uv_layer,
            col_layer,
            ((0.5, 0.5), (0.2, 0.2), (0.8, 0.2)),
            (c_top, c_top, c_top),
        )

    # Side wall bands
    for li in range(len(rings) - 1):
        z_mid = (levels[li][0] + levels[li + 1][0]) * 0.5
        mid_pt = Vector((0.0, 0.0, z_mid))
        c0, c1 = ring_cols[li], ring_cols[li + 1]
        v0, v1 = ring_vs[li], ring_vs[li + 1]
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb = rings[li][si], rings[li][sj]
            vc, vd = rings[li + 1][sj], rings[li + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid_pt,
                uv_layer,
                col_layer,
                (
                    (0.1 + 0.8 * (si / sides), v0),
                    (0.1 + 0.8 * ((si + 1) / sides), v0),
                    (0.1 + 0.8 * ((si + 1) / sides), v1),
                    (0.1 + 0.8 * (si / sides), v1),
                ),
                (c0, c0, c1, c1),
            )

    # Bottom cap at exact z_bottom (-0.45 m)
    v_bot_c = bm.verts.new(Vector((0.0, 0.0, z_bottom)))
    c_bot = ring_cols[-1]
    for si in range(sides):
        sj = (si + 1) % sides
        _add_face_outward(
            bm,
            (v_bot_c, rings[-1][sj], rings[-1][si]),
            Vector((0.0, 0.0, -1.0)),
            uv_layer,
            col_layer,
            ((0.5, 0.5), (0.8, 0.8), (0.2, 0.8)),
            (c_bot, c_bot, c_bot),
        )


def _add_tapered_prism_stem(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    points: list[Vector],
    radii: list[float],
    sides: int,
    col_base: tuple[float, float, float],
    col_top: tuple[float, float, float],
    cap_end: bool = True,
    clamp_base_z0: bool = True,
    cap_start: bool = False,
) -> None:
    """Sturdy opaque flat-shaded tapered stem / woody branch (never hair-thin)."""
    rings: list[list[bmesh.types.BMVert]] = []
    for idx, (pt, rad) in enumerate(zip(points, radii)):
        tang = (
            (points[idx + 1] - pt).normalized()
            if idx < len(points) - 1
            else (pt - points[idx - 1]).normalized()
        )
        u_ax, v_ax = _orthonormal_frame(tang)
        ring = []
        for si in range(sides):
            ang = (si / sides) * math.tau + 0.35
            p = pt + (u_ax * math.cos(ang) + v_ax * math.sin(ang)) * rad
            if idx == 0:
                if clamp_base_z0:
                    p.z = max(0.0, p.z)
                else:
                    p.z = pt.z
            ring.append(bm.verts.new(p))
        rings.append(ring)

    n_segs = len(rings) - 1
    for idx in range(n_segs):
        t0 = idx / max(n_segs, 1)
        t1 = (idx + 1) / max(n_segs, 1)
        c0 = safe_rgba(lerp3(col_base, col_top, t0), ao=lerp(0.80, 0.98, t0), min_luma=0.22)
        c1 = safe_rgba(lerp3(col_base, col_top, t1), ao=lerp(0.80, 0.98, t1), min_luma=0.22)
        mid_pt = (points[idx] + points[idx + 1]) * 0.5
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb, vc, vd = rings[idx][si], rings[idx][sj], rings[idx + 1][sj], rings[idx + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid_pt,
                uv_layer,
                col_layer,
                ((0.15 + 0.7 * (si / sides), 0.1 + 0.8 * t0),
                 (0.15 + 0.7 * ((si + 1) / sides), 0.1 + 0.8 * t0),
                 (0.15 + 0.7 * ((si + 1) / sides), 0.1 + 0.8 * t1),
                 (0.15 + 0.7 * (si / sides), 0.1 + 0.8 * t1)),
                (c0, c0, c1, c1),
            )

    if cap_start:
        start_dir = (points[0] - points[1]).normalized()
        cap_v0 = bm.verts.new(points[0])
        c_start = safe_rgba(col_base, ao=0.76, min_luma=0.21)
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm,
                (rings[0][sj], rings[0][si], cap_v0),
                start_dir,
                uv_layer,
                col_layer,
                ((0.2, 0.2), (0.8, 0.2), (0.5, 0.8)),
                (c_start, c_start, c_start),
            )

    if cap_end:
        end_dir = (points[-1] - points[-2]).normalized()
        cap_v = bm.verts.new(points[-1] + end_dir * (radii[-1] * 0.45))
        c_end = safe_rgba(col_top, ao=0.98, min_luma=0.22)
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm,
                (rings[-1][si], rings[-1][sj], cap_v),
                end_dir,
                uv_layer,
                col_layer,
                ((0.2, 0.2), (0.8, 0.2), (0.5, 0.8)),
                (c_end, c_end, c_end),
            )


def _add_faceted_blossom_cup(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    axis: Vector,
    radius_m: float,
    depth_m: float,
    petals: int,
    petal_outer_col: tuple[float, float, float],
    petal_inner_col: tuple[float, float, float],
    core_col: tuple[float, float, float],
    seed: float,
    style: str = "cup",
    calyx_col: tuple[float, float, float] | None = None,
) -> None:
    """Bold graphic faceted 3D blossom (15-30 tris, 100% opaque single-sided).

    styles:
    - "cup":        open buttercup / alpine rose faceted rosette (5 petals + raised centre button)
    - "trumpet":    deep alpine gentian 5-point star funnel
    - "star":       edelweiss graphic star-petal rosette with warm golden button
    - "rosette":    compact 15-tri bush blossom (5 sunlit petals + centre button + solid calyx)
    - "alpine_cup": rich 30-tri scalloped 5-petal alpine cup with warm gold centre and buried calyx
    """
    n_ax = axis.normalized()
    u_ax, v_ax = _orthonormal_frame(n_ax)
    phase = hash1(seed, 1.7) * math.tau

    if style == "alpine_cup":
        v_back = bm.verts.new(center - n_ax * (depth_m * 1.10))
        v_core_top = bm.verts.new(center + n_ax * (depth_m * 0.44))

        ring_inner: list[bmesh.types.BMVert] = []
        ring_notch: list[bmesh.types.BMVert] = []
        ring_outer: list[bmesh.types.BMVert] = []
        for i in range(petals):
            ang = phase + (i / petals) * math.tau
            ang_mid = phase + ((i + 0.5) / petals) * math.tau
            rad_dir = u_ax * math.cos(ang) + v_ax * math.sin(ang)
            mid_dir = u_ax * math.cos(ang_mid) + v_ax * math.sin(ang_mid)

            ring_inner.append(bm.verts.new(center + mid_dir * (radius_m * 0.36) + n_ax * (depth_m * 0.10)))
            ring_notch.append(bm.verts.new(center + mid_dir * (radius_m * 0.62) + n_ax * (depth_m * 0.25)))

            r_var = radius_m * (0.94 + 0.12 * hash1(seed + i * 3.7, 5.1))
            lift_var = depth_m * 0.44 * (0.90 + 0.18 * hash1(seed + i * 7.3, 9.2))
            ring_outer.append(bm.verts.new(center + rad_dir * r_var + n_ax * lift_var))

        c_core = safe_rgba(core_col, ao=1.00, min_luma=0.26, max_luma=0.89)
        c_in = safe_rgba(petal_inner_col, ao=0.90, min_luma=0.24, max_luma=0.86)
        c_mid = safe_rgba(lerp3(petal_inner_col, petal_outer_col, 0.55), ao=0.95, min_luma=0.25, max_luma=0.88)
        c_out = safe_rgba(petal_outer_col, ao=1.00, min_luma=0.26, max_luma=0.89)
        c_back = safe_rgba(petal_inner_col, ao=0.78, min_luma=0.22, max_luma=0.82)
        c_calyx = safe_rgba(calyx_col if calyx_col is not None else petal_inner_col, ao=0.76, min_luma=0.21, max_luma=0.78)

        for i in range(petals):
            j = (i + 1) % petals
            vi0, vi1 = ring_inner[i], ring_inner[j]
            vn0, vn1 = ring_notch[i], ring_notch[j]
            vo1 = ring_outer[j]

            # 1. Raised warm sun-gold center button
            _add_face_outward(
                bm, (v_core_top, vi0, vi1), n_ax, uv_layer, col_layer,
                ((0.50, 0.50), (0.35, 0.45), (0.65, 0.45)), (c_core, c_core, c_core),
            )
            # 2. Central petal cup blade
            p_mid = (vi0.co + vi1.co + vo1.co) / 3.0
            exp_top = (n_ax * 0.88 - (p_mid - center).normalized() * 0.18).normalized()
            _add_face_outward(
                bm, (vi0, vo1, vi1), exp_top, uv_layer, col_layer,
                ((0.35, 0.30), (0.50, 0.90), (0.65, 0.30)), (c_in, c_out, c_in),
            )
            # 3. Left scalloped petal wing
            p_l = (vi0.co + vn0.co + vo1.co) / 3.0
            exp_l = (n_ax * 0.85 + (p_l - center).normalized() * 0.18).normalized()
            _add_face_outward(
                bm, (vi0, vn0, vo1), exp_l, uv_layer, col_layer,
                ((0.35, 0.30), (0.20, 0.62), (0.50, 0.90)), (c_in, c_mid, c_out),
            )
            # 4. Right scalloped petal wing
            p_r = (vi1.co + vo1.co + vn1.co) / 3.0
            exp_r = (n_ax * 0.85 + (p_r - center).normalized() * 0.18).normalized()
            _add_face_outward(
                bm, (vi1, vo1, vn1), exp_r, uv_layer, col_layer,
                ((0.65, 0.30), (0.50, 0.90), (0.80, 0.62)), (c_in, c_out, c_mid),
            )
            # 5-6. Solid buried calyx underside (left & right)
            c_bl = (v_back.co + vn0.co + vo1.co) / 3.0
            exp_bl = ((c_bl - center).normalized() * 0.72 - n_ax * 0.68).normalized()
            _add_face_outward(
                bm, (v_back, vn0, vo1), exp_bl, uv_layer, col_layer,
                ((0.50, 0.12), (0.20, 0.65), (0.50, 0.88)), (c_calyx, c_back, c_out),
            )
            c_br = (v_back.co + vo1.co + vn1.co) / 3.0
            exp_br = ((c_br - center).normalized() * 0.72 - n_ax * 0.68).normalized()
            _add_face_outward(
                bm, (v_back, vo1, vn1), exp_br, uv_layer, col_layer,
                ((0.50, 0.12), (0.50, 0.88), (0.80, 0.65)), (c_calyx, c_out, c_back),
            )
        return

    back_pt = center - n_ax * (depth_m * (0.95 if style == "trumpet" else 0.50))
    v_back = bm.verts.new(back_pt)

    core_lift = depth_m * (0.20 if style == "trumpet" else 0.48)
    v_core_top = bm.verts.new(center + n_ax * core_lift)

    inner_r = radius_m * (0.35 if style == "trumpet" else (0.39 if style == "star" else 0.37))
    rim_lift = depth_m * (0.80 if style == "trumpet" else (0.26 if style == "star" else 0.44))

    ring_inner: list[bmesh.types.BMVert] = []
    ring_outer: list[bmesh.types.BMVert] = []

    for i in range(petals):
        ang = phase + (i / petals) * math.tau
        ang_mid = phase + ((i + 0.5) / petals) * math.tau
        rad_dir = u_ax * math.cos(ang) + v_ax * math.sin(ang)
        mid_dir = u_ax * math.cos(ang_mid) + v_ax * math.sin(ang_mid)

        inner_z = depth_m * (0.04 if style == "trumpet" else 0.16)
        ring_inner.append(bm.verts.new(center + mid_dir * inner_r + n_ax * inner_z))

        r_var = radius_m * (0.94 + 0.12 * hash1(seed + i * 3.7, 5.1))
        lift_var = rim_lift * (0.90 + 0.16 * hash1(seed + i * 7.3, 9.2))
        ring_outer.append(bm.verts.new(center + rad_dir * r_var + n_ax * lift_var))

    c_core = safe_rgba(core_col, ao=0.98, min_luma=0.25, max_luma=0.89)
    c_in = safe_rgba(petal_inner_col, ao=0.90, min_luma=0.24, max_luma=0.86)
    c_out = safe_rgba(petal_outer_col, ao=0.98, min_luma=0.25, max_luma=0.89)
    c_back = safe_rgba(petal_inner_col, ao=0.78, min_luma=0.22, max_luma=0.82)

    for i in range(petals):
        j = (i + 1) % petals
        vi0 = ring_inner[i]
        vi1 = ring_inner[j]
        vo0 = ring_outer[i]
        vo1 = ring_outer[j]

        # 1. Raised centre button facet
        _add_face_outward(
            bm,
            (v_core_top, vi0, vi1),
            n_ax,
            uv_layer,
            col_layer,
            ((0.50, 0.50), (0.35, 0.45), (0.65, 0.45)),
            (c_core, c_core, c_core),
        )

        # 2. Inner sunlit petal facet
        p_mid = (vi0.co + vi1.co + vo1.co) / 3.0
        exp_in = (n_ax * 0.85 - (p_mid - center).normalized() * 0.25).normalized()
        _add_face_outward(
            bm,
            (vi0, vo1, vi1),
            exp_in,
            uv_layer,
            col_layer,
            ((0.35, 0.35), (0.50, 0.85), (0.65, 0.35)),
            (c_in, c_out, c_in),
        )

        # 3. Outer rim bridge triangle (full cup silhouette)
        if style not in ("star", "rosette"):
            p_rim = (vi0.co + vo0.co + vo1.co) / 3.0
            exp_rim = (n_ax * 0.85 + (p_rim - center).normalized() * 0.20).normalized()
            _add_face_outward(
                bm,
                (vi0, vo0, vo1),
                exp_rim,
                uv_layer,
                col_layer,
                ((0.35, 0.35), (0.20, 0.85), (0.80, 0.85)),
                (c_in, c_out, c_out),
            )

        # 4. Solid outer calyx underside
        out_c = (v_back.co + vo0.co + vo1.co) / 3.0
        exp_back = ((out_c - center).normalized() * 0.72 - n_ax * 0.68).normalized()
        _add_face_outward(
            bm,
            (v_back, vo0, vo1),
            exp_back,
            uv_layer,
            col_layer,
            ((0.50, 0.15), (0.20, 0.75), (0.80, 0.75)),
            (c_back, c_out, c_out),
        )


def _add_basal_leaf(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    base: Vector,
    yaw: float,
    length_m: float,
    width_m: float,
    arch_h_m: float,
    tip_z_m: float,
    thickness_m: float,
    c_base: tuple[float, float, float],
    c_tip: tuple[float, float, float],
) -> None:
    """One broad, solid, V-folded 3D faceted basal leaf (6 tris, zero shimmer)."""
    rad = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
    up = Vector((0.0, 0.0, 1.0))

    p0 = Vector((base.x, base.y, max(0.004, base.z)))
    p1 = p0 + rad * (length_m * 0.45) + up * arch_h_m
    p2 = p0 + rad * length_m + up * max(0.015, tip_z_m)

    hw = width_m * 0.5
    v_b = bm.verts.new(p0)
    v_ml = bm.verts.new(p1 - side * hw + up * (thickness_m * 0.55))
    v_mr = bm.verts.new(p1 + side * hw + up * (thickness_m * 0.55))
    v_mk = bm.verts.new(p1 - up * (thickness_m * 0.95))
    v_t = bm.verts.new(p2)

    cb = safe_rgba(c_base, ao=0.84, min_luma=0.22)
    cm = safe_rgba(lerp3(c_base, c_tip, 0.55), ao=0.96, min_luma=0.24)
    cm_k = safe_rgba(c_base, ao=0.78, min_luma=0.22)
    ct = safe_rgba(c_tip, ao=1.02, min_luma=0.25)

    _add_face_outward(bm, (v_b, v_ml, v_t), up, uv_layer, col_layer, ((0.5, 0.1), (0.15, 0.5), (0.5, 0.9)), (cb, cm, ct))
    _add_face_outward(bm, (v_b, v_t, v_mr), up, uv_layer, col_layer, ((0.5, 0.1), (0.5, 0.9), (0.85, 0.5)), (cb, ct, cm))
    _add_face_outward(bm, (v_b, v_mk, v_ml), (-side - up).normalized(), uv_layer, col_layer, ((0.5, 0.1), (0.5, 0.5), (0.15, 0.5)), (cb, cm_k, cm))
    _add_face_outward(bm, (v_b, v_mr, v_mk), (side - up).normalized(), uv_layer, col_layer, ((0.5, 0.1), (0.85, 0.5), (0.5, 0.5)), (cb, cm, cm_k))
    _add_face_outward(bm, (v_ml, v_mk, v_t), (-side - up).normalized(), uv_layer, col_layer, ((0.15, 0.5), (0.5, 0.5), (0.5, 0.9)), (cm, cm_k, ct))
    _add_face_outward(bm, (v_mk, v_mr, v_t), (side - up).normalized(), uv_layer, col_layer, ((0.5, 0.5), (0.85, 0.5), (0.5, 0.9)), (cm_k, cm, ct))


def _add_fern_frond(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    root_r_m: float,
    yaw: float,
    reach_m: float,
    peak_z_m: float,
    tip_z_m: float,
    max_width_m: float,
    keel_depth_m: float,
    palette: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]],
    tone: float,
) -> None:
    """One bold, gracefully arched, deeply notched 3D alpine fern frond (24 tris, 100% opaque).

    Uses a 3-vertex V-keel solid cross-section (left pinna edge, right pinna edge,
    solid lower midrib keel) across 4 lengthwise intervals so we get BOTH a smooth
    fountain-like fern arch AND bold unmistakable chevron pinna notches inside ~24 tris!
    """
    rad = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
    up = Vector((0.0, 0.0, 1.0))
    c_dark, c_mid, c_light = palette

    # Smooth fountain-arch curve with 2 pronounced graphic fern pinna pairs + pinched notch waist:
    # (s_frac, arch_height_frac, half_width_frac, keel_frac)
    stations = [
        (0.00, 0.05, 0.15, 0.60),   # grounded petiole at crown rim
        (0.28, 0.62, 0.52, 0.95),   # broad lower pinna pair
        (0.46, 0.86, 0.25, 0.80),   # crisp graphic fern notch waist!
        (0.68, 1.00, 0.44, 0.68),   # bold upper pinna pair
        (0.84, 0.88, 0.22, 0.50),   # upper notch narrowing to lance tip
    ]

    rings: list[tuple[bmesh.types.BMVert, bmesh.types.BMVert, bmesh.types.BMVert]] = []
    ring_cols: list[tuple[tuple[float, float, float, float], ...]] = []
    ring_centers: list[Vector] = []

    for s, h_f, hw_f, k_f in stations:
        dist = root_r_m + s * (reach_m - root_r_m)
        # Smooth upward rise to peak_z at s=0.68, gentle graceful droop to tip_z at s=1.0
        if s <= 0.68:
            z_h = lerp(0.02, peak_z_m, h_f)
        else:
            u_d = (s - 0.68) / 0.32
            z_h = lerp(peak_z_m, tip_z_m, u_d * u_d * 0.85)
        cp = rad * dist + up * z_h
        ring_centers.append(cp)

        hw = max_width_m * hw_f
        kd = keel_depth_m * k_f
        # Crisp upward-cupped pinna wingtips + lowered solid midrib keel
        wing_lift = hw * 0.18
        v_l = bm.verts.new(cp - side * hw + up * wing_lift)
        v_r = bm.verts.new(cp + side * hw + up * wing_lift)
        v_k = bm.verts.new(cp - up * kd)
        rings.append((v_l, v_r, v_k))

        t = clamp01(s)
        c_wing = safe_rgba(ramp3(c_dark, c_mid, c_light, clamp01(t * 0.95 + 0.10)), ao=lerp(0.84, 1.04, t) * tone, min_luma=0.22)
        c_keel = safe_rgba(ramp3(c_dark, c_mid, c_light, clamp01(t * 0.60)), ao=lerp(0.74, 0.90, t) * tone, min_luma=0.22)
        ring_cols.append((c_wing, c_wing, c_keel))

    tip_p = rad * reach_m + up * tip_z_m
    v_tip = bm.verts.new(tip_p)
    c_tip = safe_rgba(c_light, ao=1.03 * tone, min_luma=0.25)

    us = (0.14, 0.86, 0.50)
    vs = (0.08, 0.30, 0.50, 0.72, 0.86)
    for idx in range(len(rings) - 1):
        c_mid_seg = (ring_centers[idx] + ring_centers[idx + 1]) * 0.5
        for k in range(3):
            kn = (k + 1) % 3
            va, vb, vc, vd = rings[idx][k], rings[idx][kn], rings[idx + 1][kn], rings[idx + 1][k]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            # Top face (k=0 -> v_l to v_r) points clearly upward along the frond arch
            exp = up if k == 0 else (fc - c_mid_seg)
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                exp,
                uv_layer,
                col_layer,
                ((us[k], vs[idx]), (us[kn], vs[idx]), (us[kn], vs[idx + 1]), (us[k], vs[idx + 1])),
                (ring_cols[idx][k], ring_cols[idx][kn], ring_cols[idx + 1][kn], ring_cols[idx + 1][k]),
            )

    # Tip pyramid (3 tris)
    c_tip_seg = (ring_centers[-1] + tip_p) * 0.5
    for k in range(3):
        kn = (k + 1) % 3
        ta, tb, tc = rings[-1][k], rings[-1][kn], v_tip
        fc = (ta.co + tb.co + tc.co) / 3.0
        exp = up if k == 0 else (fc - c_tip_seg)
        _add_face_outward(
            bm,
            (ta, tb, tc),
            exp,
            uv_layer,
            col_layer,
            ((us[k], 0.86), (us[kn], 0.86), (0.50, 0.97)),
            (ring_cols[-1][k], ring_cols[-1][kn], c_tip),
        )


def _finalize_mesh(
    name: str,
    bm: bmesh.types.BMesh,
    mat: bpy.types.Material,
    preserve_origin: bool = False,
) -> bpy.types.Object:
    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY", ngon_method="BEAUTY")
    if not preserve_origin:
        z_min = min(v.co.z for v in bm.verts)
        if abs(z_min) > 1e-5:
            bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector((0.0, 0.0, -z_min)))

    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# Builders for all 7 undergrowth models
# ---------------------------------------------------------------------------


def _shift_palette(
    palette: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]],
    target: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]],
    amount: float,
) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]:
    return (
        lerp3(palette[0], target[0], amount),
        lerp3(palette[1], target[1], amount),
        lerp3(palette[2], target[2], amount),
    )


def build_shrub_alpine_a(mat: bpy.types.Material) -> bpy.types.Object:
    """1. pp_shrub_alpine_a: lush multi-tiered alpine bush (~1.1m tall, ~1.55m wide, buried root to -0.45m)."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    base_pal = (hex_rgb("#2B5337"), hex_rgb("#487941"), hex_rgb("#74964B"))
    warm_pal = (hex_rgb("#315B39"), hex_rgb("#548543"), hex_rgb("#82A350"))
    cool_pal = (hex_rgb("#254A39"), hex_rgb("#3A6B46"), hex_rgb("#5E864D"))
    wood_dark = hex_rgb("#5E4A3A")
    wood_light = hex_rgb("#806851")

    # Buried lower foliage/moss root skirt down to exact Z = -0.45 m (tucked cleanly inside lower lobes)
    _add_buried_root_skirt(
        bm, uv_layer, col_layer,
        rx_top=0.44, ry_top=0.39, rx_bot=0.28, ry_bot=0.24,
        z_top=0.14, z_collar=-0.02, z_bottom=-0.45,
        sides=8,
        col_top=hex_rgb("#294F35"),
        col_mid=hex_rgb("#3A4D36"),
        col_bot=hex_rgb("#524539"),
        seed=109.0,
    )

    # Gnarled woody stem forks anchored to -0.45 m, peeking cleanly at the shaded base
    stem_forks = [
        ([Vector((-0.08, -0.06, -0.45)), Vector((-0.24, -0.18, 0.05)), Vector((-0.44, -0.26, 0.24))], [0.052, 0.042, 0.025]),
        ([Vector((0.08, -0.05, -0.45)), Vector((0.25, -0.17, 0.06)), Vector((0.46, -0.22, 0.23))], [0.050, 0.040, 0.024]),
        ([Vector((-0.02, -0.10, -0.45)), Vector((-0.04, -0.28, 0.04)), Vector((-0.12, -0.44, 0.17))], [0.046, 0.036, 0.022]),
        ([Vector((0.02, 0.09, -0.45)), Vector((0.12, 0.24, 0.06)), Vector((0.24, 0.36, 0.25))], [0.048, 0.038, 0.024]),
    ]
    for pts, rads in stem_forks:
        _add_tapered_prism_stem(
            bm, uv_layer, col_layer,
            points=pts, radii=rads, sides=4,
            col_base=wood_dark, col_top=wood_light,
            cap_end=False, clamp_base_z0=False, cap_start=True,
        )

    # 14 overlapping sculpted subdivisions=2 foliage puffs (seamless front-to-crown massing, ~1.10 m tall, ~1.55 m wide):
    # (center, (rx, ry, rz), tone, hue_mode, seed, side_cuts, tilt)
    lobes = [
        # 4 hero inner / crown cushions (solid lush body with zero gaps, peak ~1.10 m)
        (Vector((0.05, 0.03, 0.77)), (0.37, 0.34, 0.38), 1.03, 0.35, 101.0, 1, (0.04, -0.05, 0.14)),
        (Vector((-0.26, -0.06, 0.60)), (0.35, 0.33, 0.34), 0.98, -0.15, 137.0, 1, (-0.06, 0.07, -0.22)),
        (Vector((0.28, 0.04, 0.56)), (0.34, 0.32, 0.33), 1.00, 0.15, 173.0, 1, (0.05, 0.07, 0.28)),
        (Vector((-0.02, -0.24, 0.49)), (0.31, 0.29, 0.29), 0.99, 0.10, 197.0, 1, (-0.04, 0.08, 0.10)),
        # 5 mid-tier layered cushions wrapping 360 deg (~1.55 m wide)
        (Vector((-0.44, -0.22, 0.34)), (0.29, 0.27, 0.27), 0.95, -0.25, 211.0, 1, (-0.08, 0.09, -0.35)),
        (Vector((0.44, -0.21, 0.32)), (0.30, 0.27, 0.26), 0.99, 0.20, 251.0, 1, (0.07, 0.10, 0.32)),
        (Vector((0.04, -0.39, 0.28)), (0.29, 0.26, 0.25), 0.97, 0.05, 293.0, 1, (-0.05, 0.09, 0.16)),
        (Vector((-0.30, 0.31, 0.43)), (0.31, 0.28, 0.30), 0.93, -0.40, 331.0, 1, (-0.06, -0.08, 0.40)),
        (Vector((0.30, 0.32, 0.38)), (0.29, 0.27, 0.28), 0.94, -0.30, 367.0, 1, (0.06, -0.07, -0.28)),
        # 5 outer sprig clusters & crown accents breaking up the silhouette
        (Vector((-0.54, 0.05, 0.26)), (0.23, 0.22, 0.21), 0.92, -0.35, 401.0, 1, (-0.10, 0.05, 0.22)),
        (Vector((0.54, -0.02, 0.26)), (0.23, 0.21, 0.20), 0.99, 0.35, 439.0, 1, (0.10, 0.04, -0.18)),
        (Vector((-0.19, -0.17, 0.82)), (0.21, 0.19, 0.20), 1.03, 0.50, 463.0, 1, (-0.05, 0.06, 0.26)),
        (Vector((0.32, -0.14, 0.69)), (0.20, 0.19, 0.19), 1.04, 0.55, 499.0, 1, (0.06, 0.05, -0.24)),
        (Vector((-0.03, 0.40, 0.63)), (0.22, 0.20, 0.20), 0.96, -0.20, 557.0, 1, (0.04, -0.08, -0.16)),
    ]
    z_max = 1.11
    bush_core = Vector((0.0, 0.0, 0.38))
    for center, radii, tone, hue_mode, seed, cuts, tilt in lobes:
        if hue_mode > 0.0:
            pal = _shift_palette(base_pal, warm_pal, hue_mode)
        elif hue_mode < 0.0:
            pal = _shift_palette(base_pal, cool_pal, -hue_mode)
        else:
            pal = base_pal
        _add_cleaved_foliage_lobe(
            bm, uv_layer, col_layer,
            center=center, radii=radii, bush_z_max=z_max,
            palette=pal, lobe_tone=tone, seed=seed,
            side_cuts=cuts, flat_top_bias=0.06, ground_slice_z=None, tilt_euler=tilt,
            weld_dist=max(0.034, min(radii) * 0.26),
            subdivisions=2, bush_core=bush_core,
        )

    return _finalize_mesh("pp_shrub_alpine_a", bm, mat, preserve_origin=True)


def build_shrub_alpine_b(mat: bpy.types.Material) -> bpy.types.Object:
    """2. pp_shrub_alpine_b: spreading juniper/heather alpine bush (~0.75m tall, ~1.75m wide, buried root to -0.45m)."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    base_pal = (hex_rgb("#264F47"), hex_rgb("#3A6F5E"), hex_rgb("#5E9375"))
    warm_pal = (hex_rgb("#2D5849"), hex_rgb("#487C63"), hex_rgb("#6E9E79"))
    cool_pal = (hex_rgb("#22494B"), hex_rgb("#326360"), hex_rgb("#508378"))
    wood_dark = hex_rgb("#5C4C3F")
    wood_light = hex_rgb("#7A6655")

    # Wide low-slung buried root skirt down to exact Z = -0.45 m
    _add_buried_root_skirt(
        bm, uv_layer, col_layer,
        rx_top=0.50, ry_top=0.42, rx_bot=0.31, ry_bot=0.25,
        z_top=0.09, z_collar=-0.02, z_bottom=-0.45,
        sides=8,
        col_top=hex_rgb("#254A44"),
        col_mid=hex_rgb("#384B44"),
        col_bot=hex_rgb("#50453B"),
        seed=317.0,
    )

    # Creeping gnarled dark-warm juniper stems sprawling out beneath cantilevered pads
    creeping_stems = [
        ([Vector((-0.08, -0.04, -0.45)), Vector((-0.31, -0.10, 0.04)), Vector((-0.56, -0.08, 0.13))], [0.048, 0.036, 0.022]),
        ([Vector((0.08, -0.05, -0.45)), Vector((0.32, -0.11, 0.05)), Vector((0.58, -0.11, 0.15))], [0.048, 0.036, 0.022]),
        ([Vector((0.02, -0.08, -0.45)), Vector((0.04, -0.26, 0.03)), Vector((0.08, -0.44, 0.12))], [0.044, 0.034, 0.020]),
        ([Vector((-0.06, 0.08, -0.45)), Vector((-0.18, 0.24, 0.04)), Vector((-0.33, 0.39, 0.16))], [0.044, 0.034, 0.020]),
        ([Vector((0.06, 0.07, -0.45)), Vector((0.22, 0.22, 0.04)), Vector((0.40, 0.34, 0.16))], [0.044, 0.034, 0.020]),
    ]
    for pts, rads in creeping_stems:
        _add_tapered_prism_stem(
            bm, uv_layer, col_layer,
            points=pts, radii=rads, sides=4,
            col_base=wood_dark, col_top=wood_light,
            cap_end=False, clamp_base_z0=False, cap_start=True,
        )

    # 14 asymmetric horizontal layered subdivisions=2 juniper foliage pads & outer shoots (~0.75 m tall, ~1.75 m wide)
    lobes = [
        # 4 central / upper stepped horizontal pads (fills center seamlessly, peak ~0.75 m)
        (Vector((-0.05, 0.05, 0.56)), (0.39, 0.34, 0.24), 1.03, 0.30, 311.0, 1, (0.04, -0.06, 0.14)),
        (Vector((-0.31, 0.04, 0.44)), (0.35, 0.30, 0.20), 0.97, -0.15, 349.0, 0, (-0.06, 0.08, -0.20)),
        (Vector((0.32, -0.03, 0.42)), (0.36, 0.30, 0.20), 1.00, 0.20, 383.0, 0, (0.06, 0.09, 0.24)),
        (Vector((-0.02, -0.22, 0.37)), (0.34, 0.27, 0.18), 0.98, 0.15, 409.0, 0, (-0.04, 0.09, 0.08)),
        # 6 sweeping mid-ring cantilevered juniper shelves (~1.75 m total width)
        (Vector((0.54, -0.10, 0.25)), (0.29, 0.25, 0.16), 0.99, 0.25, 419.0, 0, (0.08, 0.11, -0.16)),
        (Vector((-0.55, -0.08, 0.23)), (0.28, 0.24, 0.15), 0.94, -0.25, 457.0, 0, (-0.08, 0.10, 0.28)),
        (Vector((0.06, -0.39, 0.22)), (0.32, 0.25, 0.16), 0.97, 0.10, 491.0, 0, (-0.05, 0.10, 0.18)),
        (Vector((-0.34, -0.31, 0.19)), (0.28, 0.24, 0.15), 0.93, -0.20, 527.0, 0, (-0.07, 0.11, -0.30)),
        (Vector((0.28, 0.34, 0.31)), (0.32, 0.26, 0.17), 0.94, -0.30, 563.0, 0, (0.06, -0.08, 0.12)),
        (Vector((-0.26, 0.35, 0.28)), (0.31, 0.25, 0.16), 0.91, -0.40, 599.0, 0, (-0.05, -0.09, -0.22)),
        # 4 low outer prostrate shoots & upper cantilevered plumes
        (Vector((0.38, -0.34, 0.16)), (0.22, 0.19, 0.13), 0.98, 0.35, 631.0, 0, (0.07, 0.12, -0.18)),
        (Vector((-0.66, 0.09, 0.15)), (0.20, 0.17, 0.12), 0.93, -0.30, 661.0, 0, (-0.11, 0.05, 0.20)),
        (Vector((0.66, 0.11, 0.16)), (0.20, 0.17, 0.12), 1.00, 0.30, 691.0, 0, (0.11, 0.04, -0.20)),
        (Vector((0.22, 0.14, 0.59)), (0.23, 0.19, 0.14), 1.04, 0.45, 727.0, 0, (0.05, -0.04, 0.26)),
    ]
    z_max = 0.76
    bush_core = Vector((0.0, 0.0, 0.24))
    for center, radii, tone, hue_mode, seed, cuts, tilt in lobes:
        if hue_mode > 0.0:
            pal = _shift_palette(base_pal, warm_pal, hue_mode)
        elif hue_mode < 0.0:
            pal = _shift_palette(base_pal, cool_pal, -hue_mode)
        else:
            pal = base_pal
        _add_cleaved_foliage_lobe(
            bm, uv_layer, col_layer,
            center=center, radii=radii, bush_z_max=z_max,
            palette=pal, lobe_tone=tone, seed=seed,
            side_cuts=cuts, flat_top_bias=0.42, ground_slice_z=None, tilt_euler=tilt,
            weld_dist=max(0.036, min(radii) * 0.30),
            subdivisions=2, bush_core=bush_core,
        )

    return _finalize_mesh("pp_shrub_alpine_b", bm, mat, preserve_origin=True)


def build_shrub_flowering(mat: bpy.types.Material) -> bpy.types.Object:
    """3. pp_shrub_flowering: sculpted alpine bush with 20+ surface-snapped 5-petal rose & cream cups."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    foliage_base = (hex_rgb("#264D36"), hex_rgb("#3D6D41"), hex_rgb("#5D854A"))
    foliage_warm = (hex_rgb("#2C5639"), hex_rgb("#497A44"), hex_rgb("#6E944E"))
    foliage_cool = (hex_rgb("#224638"), hex_rgb("#346144"), hex_rgb("#50784C"))
    wood_dark = hex_rgb("#5A4738")
    wood_light = hex_rgb("#77604B")

    # 12 sculpted subdivisions=2 alpine foliage puffs built FIRST (~1.10 m tall, ~1.50 m wide)
    lobes = [
        # 3 hero inner / crown puffs (peak ~1.09 m)
        (Vector((0.03, 0.03, 0.76)), (0.35, 0.33, 0.38), 1.02, 0.30, 521.0, 0, (0.04, -0.04, 0.10)),
        (Vector((-0.24, -0.07, 0.58)), (0.32, 0.30, 0.33), 0.97, -0.15, 563.0, 0, (-0.05, 0.06, -0.20)),
        (Vector((0.26, -0.04, 0.55)), (0.32, 0.30, 0.32), 1.00, 0.15, 601.0, 0, (0.05, 0.06, 0.25)),
        # 5 mid-ring rounded cushions (~1.50 m wide)
        (Vector((-0.41, -0.21, 0.34)), (0.27, 0.25, 0.26), 0.95, -0.20, 641.0, 0, (-0.07, 0.08, -0.28)),
        (Vector((0.42, -0.19, 0.32)), (0.28, 0.25, 0.26), 0.98, 0.15, 683.0, 0, (0.07, 0.08, 0.28)),
        (Vector((0.02, -0.36, 0.31)), (0.28, 0.25, 0.26), 0.97, 0.05, 719.0, 0, (-0.04, 0.08, 0.15)),
        (Vector((-0.24, 0.30, 0.44)), (0.29, 0.27, 0.29), 0.93, -0.35, 751.0, 0, (-0.05, -0.07, 0.34)),
        (Vector((0.25, 0.30, 0.40)), (0.28, 0.26, 0.28), 0.94, -0.25, 787.0, 0, (0.05, -0.06, -0.22)),
        # 4 outer silhouette-breaking sprig clusters
        (Vector((-0.48, 0.06, 0.27)), (0.22, 0.21, 0.21), 0.93, -0.30, 823.0, 0, (-0.09, 0.04, 0.18)),
        (Vector((0.48, 0.04, 0.26)), (0.22, 0.20, 0.20), 0.98, 0.25, 859.0, 0, (0.09, 0.04, -0.18)),
        (Vector((-0.17, -0.15, 0.81)), (0.20, 0.18, 0.19), 1.03, 0.45, 887.0, 0, (-0.04, 0.05, 0.22)),
        (Vector((0.21, 0.15, 0.72)), (0.20, 0.18, 0.19), 1.01, 0.35, 919.0, 0, (0.05, -0.05, -0.18)),
    ]
    z_max = 1.10
    bush_core = Vector((0.0, 0.0, 0.37))
    for center, radii, tone, hue_mode, seed, cuts, tilt in lobes:
        if hue_mode > 0.0:
            pal = _shift_palette(foliage_base, foliage_warm, hue_mode)
        elif hue_mode < 0.0:
            pal = _shift_palette(foliage_base, foliage_cool, -hue_mode)
        else:
            pal = foliage_base
        _add_cleaved_foliage_lobe(
            bm, uv_layer, col_layer,
            center=center, radii=radii, bush_z_max=z_max,
            palette=pal, lobe_tone=tone, seed=seed,
            side_cuts=cuts, flat_top_bias=0.08, ground_slice_z=None, tilt_euler=tilt,
            weld_dist=max(0.065, min(radii) * 0.36),
            subdivisions=2, bush_core=bush_core,
            bottom_cut_ratio=0.45,
        )

    # Build BVH strictly on the sculpted foliage shell so EVERY blossom nests flush into a foliage facet
    bvh = BVHTree.FromBMesh(bm)

    rose_out = hex_rgb("#F08C76")
    rose_in = hex_rgb("#D46250")
    rose_core = hex_rgb("#F6D472")

    cream_out = hex_rgb("#F2E4C2")
    cream_in = hex_rgb("#DFC892")
    cream_core = hex_rgb("#E89D3C")
    calyx_green = hex_rgb("#35613B")

    # 21 natural alpine-rose & cream-white blossom rays arranged in botanical 2-3 bloom clusters 360 deg
    cluster_rays = [
        # (target_in_bush, outward_dir, radius_m, depth_m, is_rose, seed)
        # Crown sunlit cluster (4 blooms)
        (Vector((0.04, 0.02, 0.72)), Vector((0.16, -0.26, 0.95)), 0.072, 0.038, True, 701.0),
        (Vector((-0.14, -0.10, 0.72)), Vector((-0.34, -0.24, 0.91)), 0.064, 0.034, False, 719.0),
        (Vector((0.18, 0.12, 0.66)), Vector((0.40, 0.24, 0.88)), 0.068, 0.036, True, 733.0),
        (Vector((-0.02, 0.16, 0.70)), Vector((-0.10, 0.44, 0.89)), 0.062, 0.034, False, 743.0),
        # Front-left shoulder cluster (4 blooms)
        (Vector((-0.26, -0.10, 0.54)), Vector((-0.52, -0.68, 0.51)), 0.072, 0.038, True, 751.0),
        (Vector((-0.34, -0.16, 0.38)), Vector((-0.72, -0.58, 0.38)), 0.064, 0.034, False, 769.0),
        (Vector((-0.22, -0.06, 0.58)), Vector((-0.46, -0.44, 0.77)), 0.066, 0.035, False, 779.0),
        (Vector((-0.40, 0.04, 0.34)), Vector((-0.90, -0.16, 0.40)), 0.068, 0.036, True, 781.0),
        # Front-right shoulder cluster (4 blooms)
        (Vector((0.26, -0.08, 0.52)), Vector((0.58, -0.56, 0.59)), 0.070, 0.036, False, 787.0),
        (Vector((0.34, -0.14, 0.38)), Vector((0.76, -0.48, 0.44)), 0.070, 0.036, True, 809.0),
        (Vector((0.40, 0.04, 0.32)), Vector((0.88, -0.06, 0.47)), 0.064, 0.034, True, 817.0),
        (Vector((0.20, -0.04, 0.60)), Vector((0.42, -0.34, 0.84)), 0.062, 0.034, True, 821.0),
        # Front-center welcoming cluster (4 blooms)
        (Vector((0.02, -0.24, 0.36)), Vector((-0.08, -0.84, 0.54)), 0.072, 0.038, True, 823.0),
        (Vector((0.12, -0.24, 0.34)), Vector((0.32, -0.82, 0.48)), 0.064, 0.034, False, 839.0),
        (Vector((-0.06, -0.18, 0.52)), Vector((-0.16, -0.62, 0.77)), 0.068, 0.036, True, 847.0),
        (Vector((-0.16, -0.28, 0.30)), Vector((-0.42, -0.82, 0.39)), 0.062, 0.034, True, 853.0),
        # Rear & flank clusters for lush 360-degree coverage (3 blooms -> 19 total)
        (Vector((-0.20, 0.24, 0.46)), Vector((-0.56, 0.66, 0.50)), 0.070, 0.036, True, 857.0),
        (Vector((0.20, 0.24, 0.44)), Vector((0.52, 0.68, 0.52)), 0.066, 0.035, False, 877.0),
        (Vector((-0.02, 0.26, 0.50)), Vector((-0.04, 0.74, 0.67)), 0.068, 0.036, True, 893.0),
    ]

    placed_centers: list[Vector] = []
    for target, out_dir, rad, dep, is_rose, seed in cluster_rays:
        d = out_dir.normalized()
        ray_origin = target + d * 2.0
        hit_loc, hit_norm, _face_idx, _dist = bvh.ray_cast(ray_origin, -d, 2.5)
        if hit_loc is None or hit_loc.z < 0.22:
            continue
        if any((hit_loc - prev).length < 0.135 for prev in placed_centers):
            continue
        placed_centers.append(hit_loc.copy())
        # Orient cleanly along the surface facet normal; tuck calyx deeply inside so zero blossoms ever float!
        axis = (hit_norm.normalized() * 0.68 + d * 0.32).normalized()
        pos = hit_loc + axis * 0.011
        if is_rose:
            _add_faceted_blossom_cup(
                bm, uv_layer, col_layer,
                center=pos, axis=axis, radius_m=rad, depth_m=dep, petals=5,
                petal_outer_col=rose_out, petal_inner_col=rose_in, core_col=rose_core,
                seed=seed, style="alpine_cup", calyx_col=calyx_green,
            )
        else:
            _add_faceted_blossom_cup(
                bm, uv_layer, col_layer,
                center=pos, axis=axis, radius_m=rad, depth_m=dep, petals=5,
                petal_outer_col=cream_out, petal_inner_col=cream_in, core_col=cream_core,
                seed=seed, style="alpine_cup", calyx_col=calyx_green,
            )

    # Buried lower root-skirt & base woody stems down to exact Z = -0.45 m (tucked cleanly inside outer foliage)
    _add_buried_root_skirt(
        bm, uv_layer, col_layer,
        rx_top=0.38, ry_top=0.34, rx_bot=0.24, ry_bot=0.21,
        z_top=0.12, z_collar=-0.02, z_bottom=-0.45,
        sides=6,
        col_top=hex_rgb("#264A34"),
        col_mid=hex_rgb("#374A36"),
        col_bot=hex_rgb("#504438"),
        seed=541.0,
    )
    stem_forks = [
        ([Vector((-0.07, -0.05, -0.45)), Vector((-0.21, -0.16, 0.04)), Vector((-0.36, -0.22, 0.22))], [0.044, 0.034, 0.022]),
        ([Vector((0.07, -0.04, -0.45)), Vector((0.22, -0.14, 0.04)), Vector((0.38, -0.19, 0.21))], [0.044, 0.034, 0.022]),
        ([Vector((0.01, 0.07, -0.45)), Vector((0.06, 0.20, 0.05)), Vector((0.14, 0.32, 0.23))], [0.042, 0.032, 0.020]),
    ]
    for pts, rads in stem_forks:
        _add_tapered_prism_stem(
            bm, uv_layer, col_layer,
            points=pts, radii=rads, sides=4,
            col_base=wood_dark, col_top=wood_light,
            cap_end=False, clamp_base_z0=False, cap_start=True,
        )

    return _finalize_mesh("pp_shrub_flowering", bm, mat, preserve_origin=True)


def build_fern(mat: bpy.types.Material) -> bpy.types.Object:
    """4. pp_fern: bold opaque stylized alpine fern rosette (~0.65m tall, ~1.15m wide)."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    palette = (hex_rgb("#2C5835"), hex_rgb("#487C3D"), hex_rgb("#739947"))

    # 5 sweeping outer notched fronds + 3 taller arching inner fronds = 8 fronds (~216 tris)
    outer_fronds = [
        # (yaw_deg, root_r, reach_m, peak_z_m, tip_z_m, max_width_m, keel_m, tone)
        (12.0, 0.06, 0.59, 0.44, 0.28, 0.25, 0.032, 1.00),
        (84.0, 0.06, 0.56, 0.41, 0.25, 0.24, 0.030, 0.95),
        (156.0, 0.06, 0.60, 0.46, 0.29, 0.25, 0.032, 0.98),
        (228.0, 0.06, 0.57, 0.42, 0.26, 0.24, 0.030, 0.93),
        (300.0, 0.06, 0.58, 0.43, 0.27, 0.25, 0.031, 0.97),
    ]
    inner_fronds = [
        (48.0, 0.03, 0.44, 0.64, 0.52, 0.21, 0.027, 1.03),
        (184.0, 0.03, 0.42, 0.61, 0.49, 0.20, 0.026, 1.00),
        (272.0, 0.03, 0.41, 0.58, 0.47, 0.20, 0.026, 1.02),
    ]

    for yaw_deg, root_r, reach, peak_z, tip_z, width, keel, tone in outer_fronds + inner_fronds:
        _add_fern_frond(
            bm, uv_layer, col_layer,
            root_r_m=root_r,
            yaw=math.radians(yaw_deg),
            reach_m=reach,
            peak_z_m=peak_z,
            tip_z_m=tip_z,
            max_width_m=width,
            keel_depth_m=keel,
            palette=palette,
            tone=tone,
        )

    return _finalize_mesh("pp_fern", bm, mat)


def build_flowers_alpine_a(mat: bpy.types.Material) -> bpy.types.Object:
    """5. pp_flowers_alpine_a: buttercup yellow (#F0C850) & edelweiss cream (#F4F2E8) patch."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    leaf_base = hex_rgb("#356138")
    leaf_tip = hex_rgb("#5A8644")
    stem_base = hex_rgb("#39663A")
    stem_top = hex_rgb("#5E8845")

    butter_out = hex_rgb("#F4D058")
    butter_in = hex_rgb("#E2B034")
    butter_core = hex_rgb("#C97E20")

    # Slightly toned edelweiss cream so sRGB luma stays <= 0.89 (holds sunlit facets cleanly)
    edel_out = hex_rgb("#ECE9DC")
    edel_in = hex_rgb("#D2CFC2")
    edel_core = hex_rgb("#EBB63A")

    leaves = [
        (0.04, 0.02, 18.0, 0.39, 0.148, 0.15, 0.06),
        (-0.06, 0.05, 72.0, 0.36, 0.140, 0.14, 0.05),
        (-0.08, -0.02, 132.0, 0.40, 0.148, 0.16, 0.07),
        (-0.05, -0.06, 188.0, 0.37, 0.142, 0.14, 0.06),
        (0.02, -0.08, 242.0, 0.38, 0.144, 0.15, 0.06),
        (0.08, -0.04, 298.0, 0.36, 0.138, 0.14, 0.05),
        (0.14, 0.08, 352.0, 0.31, 0.128, 0.18, 0.11),
        (-0.14, -0.04, 214.0, 0.32, 0.128, 0.17, 0.10),
    ]
    for bx, by, yaw_deg, length, width, arch_h, tip_z in leaves:
        _add_basal_leaf(
            bm, uv_layer, col_layer,
            base=Vector((bx, by, 0.0)),
            yaw=math.radians(yaw_deg),
            length_m=length,
            width_m=width,
            arch_h_m=arch_h,
            tip_z_m=tip_z,
            thickness_m=0.026,
            c_base=leaf_base,
            c_tip=leaf_tip,
        )

    # 7 sturdy stems + bold blooms (~14-16 cm diameter) tilted gently outward for strong graphic read
    stems = [
        ((0.02, 0.02), Vector((0.06, -0.05, 0.43)), 0.076, 0.038, True, 901.0),
        ((-0.09, -0.04), Vector((-0.24, -0.15, 0.35)), 0.072, 0.036, True, 919.0),
        ((0.10, -0.06), Vector((0.26, -0.18, 0.31)), 0.070, 0.036, True, 937.0),
        ((-0.04, 0.10), Vector((-0.14, 0.24, 0.38)), 0.072, 0.036, True, 953.0),
        ((0.12, 0.06), Vector((0.28, 0.15, 0.37)), 0.076, 0.032, False, 971.0),
        ((-0.14, 0.06), Vector((-0.30, 0.11, 0.29)), 0.070, 0.030, False, 991.0),
        ((0.00, -0.10), Vector((0.02, -0.27, 0.28)), 0.068, 0.030, False, 1009.0),
    ]
    for (bx, by), top, b_rad, b_dep, is_butter, seed in stems:
        p0 = Vector((bx, by, 0.0))
        mid = Vector((lerp(bx, top.x, 0.45), lerp(by, top.y, 0.45), top.z * 0.56))
        _add_tapered_prism_stem(
            bm, uv_layer, col_layer,
            points=[p0, mid, top],
            radii=[0.018, 0.014, 0.010],
            sides=3,
            col_base=stem_base,
            col_top=stem_top,
            cap_end=False,
        )
        stem_dir = (top - mid).normalized()
        bloom_axis = (stem_dir * 0.65 + Vector((0.0, 0.0, 0.78))).normalized()
        if is_butter:
            _add_faceted_blossom_cup(
                bm, uv_layer, col_layer,
                center=top, axis=bloom_axis, radius_m=b_rad, depth_m=b_dep, petals=5,
                petal_outer_col=butter_out, petal_inner_col=butter_in, core_col=butter_core,
                seed=seed, style="cup",
            )
        else:
            _add_faceted_blossom_cup(
                bm, uv_layer, col_layer,
                center=top, axis=bloom_axis, radius_m=b_rad, depth_m=b_dep, petals=5,
                petal_outer_col=edel_out, petal_inner_col=edel_in, core_col=edel_core,
                seed=seed, style="star",
            )

    return _finalize_mesh("pp_flowers_alpine_a", bm, mat)


def build_flowers_alpine_b(mat: bpy.types.Material) -> bpy.types.Object:
    """6. pp_flowers_alpine_b: alpine gentian blue (#4B82D1) & soft lilac (#9B86C9) patch."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    leaf_base = hex_rgb("#2E5C3B")
    leaf_tip = hex_rgb("#517E43")
    stem_base = hex_rgb("#33603D")
    stem_top = hex_rgb("#548046")

    gent_out = hex_rgb("#5C93E0")
    gent_in = hex_rgb("#3C6EC2")
    gent_core = hex_rgb("#F2CA52")

    lilac_out = hex_rgb("#B39EDD")
    lilac_in = hex_rgb("#8F78C0")
    lilac_core = hex_rgb("#F0C850")

    leaves = [
        (-0.08, 0.02, 28.0, 0.37, 0.142, 0.14, 0.05),
        (-0.04, 0.06, 86.0, 0.39, 0.146, 0.15, 0.06),
        (0.02, 0.04, 146.0, 0.36, 0.140, 0.14, 0.05),
        (-0.06, -0.05, 202.0, 0.40, 0.146, 0.15, 0.06),
        (0.04, -0.07, 258.0, 0.38, 0.144, 0.14, 0.06),
        (0.10, -0.02, 316.0, 0.39, 0.146, 0.15, 0.06),
        (-0.14, 0.06, 166.0, 0.31, 0.128, 0.17, 0.10),
        (0.14, -0.04, 344.0, 0.30, 0.128, 0.16, 0.09),
    ]
    for bx, by, yaw_deg, length, width, arch_h, tip_z in leaves:
        _add_basal_leaf(
            bm, uv_layer, col_layer,
            base=Vector((bx, by, 0.0)),
            yaw=math.radians(yaw_deg),
            length_m=length,
            width_m=width,
            arch_h_m=arch_h,
            tip_z_m=tip_z,
            thickness_m=0.025,
            c_base=leaf_base,
            c_tip=leaf_tip,
        )

    stems = [
        ((-0.04, -0.02), Vector((-0.09, -0.11, 0.36)), 0.074, 0.052, True, 1103.0),
        ((0.08, -0.04), Vector((0.24, -0.15, 0.31)), 0.072, 0.050, True, 1123.0),
        ((-0.12, 0.06), Vector((-0.29, 0.12, 0.28)), 0.070, 0.048, True, 1151.0),
        ((0.06, 0.10), Vector((0.18, 0.24, 0.34)), 0.072, 0.050, True, 1171.0),
        ((0.02, 0.02), Vector((0.08, 0.03, 0.40)), 0.074, 0.038, False, 1193.0),
        ((-0.08, -0.08), Vector((-0.21, -0.25, 0.27)), 0.070, 0.036, False, 1213.0),
        ((0.14, 0.02), Vector((0.31, 0.04, 0.26)), 0.068, 0.036, False, 1231.0),
    ]
    for (bx, by), top, b_rad, b_dep, is_gentian, seed in stems:
        p0 = Vector((bx, by, 0.0))
        mid = Vector((lerp(bx, top.x, 0.45), lerp(by, top.y, 0.45), top.z * 0.56))
        _add_tapered_prism_stem(
            bm, uv_layer, col_layer,
            points=[p0, mid, top],
            radii=[0.018, 0.014, 0.010],
            sides=3,
            col_base=stem_base,
            col_top=stem_top,
            cap_end=False,
        )
        stem_dir = (top - mid).normalized()
        bloom_axis = (stem_dir * 0.62 + Vector((0.0, 0.0, 0.80))).normalized()
        if is_gentian:
            _add_faceted_blossom_cup(
                bm, uv_layer, col_layer,
                center=top, axis=bloom_axis, radius_m=b_rad, depth_m=b_dep, petals=5,
                petal_outer_col=gent_out, petal_inner_col=gent_in, core_col=gent_core,
                seed=seed, style="trumpet",
            )
        else:
            _add_faceted_blossom_cup(
                bm, uv_layer, col_layer,
                center=top, axis=bloom_axis, radius_m=b_rad, depth_m=b_dep, petals=5,
                petal_outer_col=lilac_out, petal_inner_col=lilac_in, core_col=lilac_core,
                seed=seed, style="cup",
            )

    return _finalize_mesh("pp_flowers_alpine_b", bm, mat)


def build_desert_sage(mat: bpy.types.Material) -> bpy.types.Object:
    """7. pp_desert_sage: gnarled woody desert sagebrush with 14 silver-sage & warm ochre tufts (~0.85m tall, ~1.30m wide, buried root to -0.45m)."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # Gnarled sun-bleached desert sagebrush rootstock + visible twisted branching woody stems
    wood_root = hex_rgb("#736557")
    wood_dark = hex_rgb("#887867")
    wood_light = hex_rgb("#B0A08B")

    # Solid buried woody root-core plunging to exact Z = -0.45 m
    _add_buried_root_skirt(
        bm, uv_layer, col_layer,
        rx_top=0.17, ry_top=0.15, rx_bot=0.11, ry_bot=0.10,
        z_top=0.15, z_collar=0.01, z_bottom=-0.45,
        sides=6,
        col_top=wood_dark,
        col_mid=wood_root,
        col_bot=wood_root,
        seed=1307.0,
    )

    # 3 flared woody buttress roots plunging to -0.45 m
    root_buttresses = [
        ([Vector((-0.17, -0.09, -0.45)), Vector((-0.13, -0.07, -0.07)), Vector((-0.04, -0.02, 0.13))], [0.046, 0.052, 0.040]),
        ([Vector((0.17, -0.08, -0.45)), Vector((0.13, -0.06, -0.06)), Vector((0.04, -0.02, 0.14))], [0.046, 0.052, 0.040]),
        ([Vector((0.01, 0.17, -0.45)), Vector((0.01, 0.13, -0.07)), Vector((0.00, 0.03, 0.13))], [0.044, 0.050, 0.038]),
    ]
    for pts, rads in root_buttresses:
        _add_tapered_prism_stem(
            bm, uv_layer, col_layer,
            points=pts, radii=rads, sides=4,
            col_base=wood_root, col_top=wood_dark,
            cap_end=False, clamp_base_z0=False, cap_start=True,
        )

    # Crooked branching woody stems clearly visible beneath the airy desert sagebrush canopy
    branches = [
        # Main central twisted trunk fork
        ([Vector((-0.02, 0.01, -0.05)), Vector((-0.06, 0.02, 0.21)), Vector((-0.02, 0.02, 0.46)), Vector((0.02, 0.00, 0.62))], [0.056, 0.044, 0.030, 0.018]),
        # Front-left gnarled spreading limb + upward sub-branch
        ([Vector((-0.05, -0.03, -0.02)), Vector((-0.21, -0.15, 0.15)), Vector((-0.37, -0.22, 0.29)), Vector((-0.46, -0.19, 0.40))], [0.048, 0.038, 0.026, 0.017]),
        ([Vector((-0.21, -0.15, 0.15)), Vector((-0.26, -0.03, 0.31)), Vector((-0.31, 0.06, 0.49))], [0.032, 0.024, 0.016]),
        # Front-right gnarled spreading limb + upward sub-branch
        ([Vector((0.05, -0.04, -0.02)), Vector((0.22, -0.13, 0.16)), Vector((0.39, -0.16, 0.31)), Vector((0.47, -0.11, 0.42))], [0.048, 0.038, 0.026, 0.017]),
        ([Vector((0.22, -0.13, 0.16)), Vector((0.27, -0.01, 0.32)), Vector((0.30, 0.08, 0.50))], [0.030, 0.022, 0.015]),
        # Front-center forward crooked bough
        ([Vector((0.01, -0.05, -0.01)), Vector((0.03, -0.22, 0.14)), Vector((0.05, -0.35, 0.27)), Vector((0.06, -0.41, 0.37))], [0.044, 0.033, 0.023, 0.015]),
        # Rear-left & rear-right branching arms
        ([Vector((-0.03, 0.05, -0.02)), Vector((-0.14, 0.20, 0.18)), Vector((-0.26, 0.31, 0.34)), Vector((-0.31, 0.37, 0.46))], [0.044, 0.034, 0.024, 0.015]),
        ([Vector((0.04, 0.05, -0.02)), Vector((0.16, 0.19, 0.19)), Vector((0.27, 0.29, 0.36)), Vector((0.32, 0.34, 0.47))], [0.044, 0.034, 0.024, 0.015]),
    ]
    for pts, rads in branches:
        _add_tapered_prism_stem(
            bm, uv_layer, col_layer,
            points=pts, radii=rads, sides=4,
            col_base=wood_dark, col_top=wood_light,
            cap_end=False, clamp_base_z0=False, cap_start=False,
        )

    # 14 finer sculpted subdivisions=2 sagebrush tufts (crisp flared desert-scrub pads, NOT spherical balls)
    sage_silver = (hex_rgb("#747F65"), hex_rgb("#A8B393"), hex_rgb("#C7CDB4"))
    sage_ochre = (hex_rgb("#827C5B"), hex_rgb("#B4AB7F"), hex_rgb("#CCC39A"))
    sage_cool = (hex_rgb("#687868"), hex_rgb("#95A68E"), hex_rgb("#B6C3AE"))

    # (center, (rx, ry, rz), tone, palette_blend, seed, cuts, tilt)
    tufts = [
        # Upper crown clusters (peaking ~0.85 m)
        (Vector((0.01, 0.02, 0.67)), (0.24, 0.22, 0.20), 1.03, 0.20, 1301.0, 0, (0.04, -0.05, 0.15)),
        (Vector((-0.18, -0.04, 0.60)), (0.21, 0.19, 0.17), 0.99, -0.35, 1327.0, 0, (-0.08, 0.07, -0.22)),
        (Vector((0.20, 0.05, 0.59)), (0.21, 0.19, 0.17), 1.02, 0.45, 1361.0, 0, (0.08, -0.06, 0.28)),
        # Mid-canopy clusters crowning the visible crooked woody branches (~1.30 m wide)
        (Vector((-0.33, 0.06, 0.52)), (0.22, 0.20, 0.16), 0.97, -0.30, 1399.0, 0, (-0.12, 0.06, 0.18)),
        (Vector((0.32, 0.07, 0.53)), (0.22, 0.20, 0.16), 1.00, 0.50, 1429.0, 0, (0.11, -0.08, -0.24)),
        (Vector((-0.44, -0.19, 0.43)), (0.21, 0.19, 0.15), 0.96, 0.35, 1453.0, 0, (-0.13, 0.11, -0.32)),
        (Vector((0.45, -0.13, 0.44)), (0.21, 0.19, 0.15), 1.01, -0.25, 1471.0, 0, (0.12, 0.10, 0.30)),
        (Vector((0.05, -0.38, 0.40)), (0.22, 0.19, 0.15), 0.98, 0.40, 1499.0, 0, (-0.05, 0.12, 0.12)),
        (Vector((-0.28, 0.33, 0.48)), (0.21, 0.19, 0.16), 0.94, -0.40, 1523.0, 0, (-0.08, -0.11, 0.26)),
        (Vector((0.29, 0.31, 0.49)), (0.21, 0.19, 0.16), 0.96, 0.30, 1553.0, 0, (0.08, -0.10, -0.20)),
        # Smaller outer sprig tufts adding airy desert-scrub silhouette richness
        (Vector((-0.24, -0.32, 0.37)), (0.17, 0.16, 0.13), 0.95, -0.20, 1583.0, 0, (-0.09, 0.13, -0.18)),
        (Vector((0.26, -0.30, 0.38)), (0.17, 0.16, 0.13), 0.99, 0.55, 1609.0, 0, (0.09, 0.12, 0.22)),
        (Vector((-0.02, 0.39, 0.51)), (0.18, 0.17, 0.14), 0.95, -0.30, 1637.0, 0, (0.03, -0.12, 0.14)),
        (Vector((-0.05, -0.18, 0.53)), (0.18, 0.17, 0.14), 1.01, 0.15, 1667.0, 0, (-0.04, 0.08, -0.14)),
    ]
    z_max = 0.85
    bush_core = Vector((0.0, 0.0, 0.40))
    for center, radii, tone, blend, seed, cuts, tilt in tufts:
        if blend > 0.0:
            pal = _shift_palette(sage_silver, sage_ochre, blend)
        elif blend < 0.0:
            pal = _shift_palette(sage_silver, sage_cool, -blend)
        else:
            pal = sage_silver
        _add_cleaved_foliage_lobe(
            bm, uv_layer, col_layer,
            center=center, radii=radii, bush_z_max=z_max,
            palette=pal, lobe_tone=tone, seed=seed,
            side_cuts=cuts, flat_top_bias=0.22, ground_slice_z=None, tilt_euler=tilt,
            weld_dist=max(0.032, min(radii) * 0.30),
            subdivisions=2, bush_core=bush_core, upright_bias=0.38,
        )

    return _finalize_mesh("pp_desert_sage", bm, mat, preserve_origin=True)


# ---------------------------------------------------------------------------
# Materials (100% OPAQUE single-sided matte)
# ---------------------------------------------------------------------------


def _make_opaque_mat(name: str, tex_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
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
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# Export + glTF verification
# ---------------------------------------------------------------------------


def _read_vec3_accessor(doc: dict, blob: bytes, acc_idx: int) -> list[tuple[float, float, float]]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 12)
    return [struct.unpack_from("<3f", blob, start + i * stride) for i in range(acc["count"])]


def _read_indices_accessor(doc: dict, blob: bytes, acc_idx: int) -> list[int]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    ctype = acc["componentType"]
    if ctype == 5123:
        fmt, step = "<H", 2
    elif ctype == 5125:
        fmt, step = "<I", 4
    elif ctype == 5121:
        fmt, step = "<B", 1
    else:
        raise RuntimeError(f"Unsupported index componentType {ctype}")
    stride = bv.get("byteStride", step)
    return [struct.unpack_from(fmt, blob, start + i * stride)[0] for i in range(acc["count"])]


def inspect_gltf(path: str, kind: str, expected_y_min: float = 0.0) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    accessors = doc["accessors"]
    views = doc["bufferViews"]
    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    total_tris = 0
    total_verts = 0
    surfaces = []
    luma_min = 1.0
    luma_max = 0.0
    has_c0 = False
    has_c1 = False
    outward_ok = 0
    outward_total = 0

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        if "COLOR_0" in attrs:
            has_c0 = True
        if "COLOR_1" in attrs:
            has_c1 = True
        positions = _read_vec3_accessor(doc, blob, attrs["POSITION"])
        normals = _read_vec3_accessor(doc, blob, attrs["NORMAL"])
        indices = _read_indices_accessor(doc, blob, prim["indices"])
        total_verts += len(positions)

        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))

        for t_i in range(0, len(indices), 3):
            ia, ib, ic = indices[t_i], indices[t_i + 1], indices[t_i + 2]
            pa, pb, pc = Vector(positions[ia]), Vector(positions[ib]), Vector(positions[ic])
            geo_n = (pb - pa).cross(pc - pa)
            if geo_n.length < 1e-8:
                continue
            avg_n = Vector(normals[ia]) + Vector(normals[ib]) + Vector(normals[ic])
            outward_total += 1
            if geo_n.dot(avg_n) > 0.0:
                outward_ok += 1

        if "COLOR_0" in attrs:
            cacc = accessors[attrs["COLOR_0"]]
            cbv = views[cacc["bufferView"]]
            cstart = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
            ctype = cacc["componentType"]
            comps = 4 if cacc["type"] == "VEC4" else 3
            if ctype == 5123:
                cstride = cbv.get("byteStride", comps * 2)
                scale = 1.0 / 65535.0
                fmt = f"<{comps}H"
            elif ctype == 5126:
                cstride = cbv.get("byteStride", comps * 4)
                scale = 1.0
                fmt = f"<{comps}f"
            elif ctype == 5121:
                cstride = cbv.get("byteStride", comps)
                scale = 1.0 / 255.0
                fmt = f"<{comps}B"
            else:
                raise RuntimeError(f"Unsupported COLOR_0 componentType {ctype}")

            for i in range(cacc["count"]):
                vals = struct.unpack_from(fmt, blob, cstart + i * cstride)
                sr = (vals[0] * scale) ** (1.0 / 2.2)
                sg = (vals[1] * scale) ** (1.0 / 2.2)
                sb = (vals[2] * scale) ** (1.0 / 2.2)
                luma = srgb_luma((sr, sg, sb))
                luma_min = min(luma_min, luma)
                luma_max = max(luma_max, luma)

        tris = len(indices) // 3
        total_tris += tris
        mat = doc["materials"][prim["material"]]
        surfaces.append(
            dict(
                material=mat["name"],
                triangles=tris,
                transparency="disabled",
                alpha_scissor_threshold=0.0,
                cull_disabled=bool(mat.get("doubleSided", False)),
                vertex_color="COLOR_0" in attrs,
            )
        )

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    asset_id = os.path.splitext(os.path.basename(path))[0]
    origin_at_base = expected_y_min >= -0.005
    materials = [m["name"] for m in doc.get("materials", [])]
    textures = [img.get("uri", "") for img in doc.get("images", [])]
    stats = dict(
        id=asset_id,
        kind=kind,
        path=f"res://assets/penguin-pass/models/{asset_id}.gltf",
        triangles=total_tris,
        vertices=total_verts,
        height_m=round(maxs[1], 3),
        footprint_radius_m=round(max_r, 3),
        origin_at_base=origin_at_base,
        lift_m=0.0,
        min_y_m=round(mins[1], 3),
        max_y_m=round(maxs[1], 3),
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_size_m=size,
        materials=materials,
        textures=textures,
        srgb_luma_min=round(luma_min, 3),
        srgb_luma_max=round(luma_max, 3),
        has_c0=has_c0,
        has_c1=has_c1,
        normals_ok=f"{outward_ok}/{outward_total}",
        surfaces=surfaces,
    )
    print(
        f"  {asset_id}: tris={total_tris} verts={total_verts} "
        f"size={size} min_y={stats['min_y_m']} max_y={stats['max_y_m']} "
        f"r={stats['footprint_radius_m']}m origin_at_base={origin_at_base} "
        f"srgb_luma=[{stats['srgb_luma_min']}..{stats['srgb_luma_max']}] "
        f"has_c0={has_c0} has_c1={has_c1} normals={stats['normals_ok']}"
    )
    if not has_c0 or has_c1 or luma_min > 0.94 or luma_min < 0.20 or (luma_max - luma_min) < 0.04:
        raise RuntimeError(
            f"COLOR_0 verification failed on {path}: "
            f"srgb_luma=[{luma_min:.3f}..{luma_max:.3f}], has_c0={has_c0}, has_c1={has_c1}"
        )
    if abs(mins[1] - expected_y_min) > 0.005:
        raise RuntimeError(f"Base grounding failed on {path}: y_min={mins[1]:.4f} != expected {expected_y_min:.4f}")
    if outward_ok != outward_total:
        raise RuntimeError(f"Winding/normal mismatch on {path}: {outward_ok}/{outward_total}")
    return stats


def export_asset(obj: bpy.types.Object, asset_id: str, kind: str, expected_y_min: float = 0.0) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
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
        raise RuntimeError(f"glTF export failed for {asset_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        img["uri"] = f"../textures/{MATTE_TEX_NAME}"
        img["name"] = MATTE_TEX_NAME
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    for mat in doc.get("materials", []):
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    return inspect_gltf(path, kind, expected_y_min=expected_y_min)


# ---------------------------------------------------------------------------
# Preview rendering:
#   1. pp_undergrowth_lineup.png  (all 7 models + 1.0m / 1.8m scale post)
#   2. pp_undergrowth_flowers.png (closer 3/4 view of flowering bush, fern, wildflowers, sage)
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return mat


def _clear_preview_extras() -> None:
    for ob in list(bpy.data.objects):
        if ob.name.startswith("_prev_"):
            bpy.data.objects.remove(ob, do_unlink=True)


def _setup_preview_lighting_and_ground(ground_rgba: tuple[float, float, float, float]) -> None:
    ground_mat = _make_flat_mat("_prev_ground_mat", ground_rgba)
    bpy.ops.mesh.primitive_plane_add(size=120.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_prev_ground"
    ground.data.materials.append(ground_mat)

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 2.9
    sun.data.color = (1.0, 0.96, 0.89)
    sun.rotation_euler = (math.radians(50.0), math.radians(10.0), math.radians(-32.0))

    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 32
    scene.cycles.use_denoising = True

    world = scene.world or bpy.data.worlds.new("UndergrowthPreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.58, 0.73, 0.84, 1.0)
        bg.inputs[1].default_value = 0.72


def _add_scale_post(loc_x: float, loc_y: float) -> None:
    """Two-band scale post: lower 1.0 m warm orange + upper 0.8 m cream = 1.8 m rider height."""
    mat_low = _make_flat_mat("_prev_scale_1m", (0.94, 0.36, 0.10, 1.0))
    mat_high = _make_flat_mat("_prev_scale_18m", (0.92, 0.90, 0.84, 1.0))
    mat_band = _make_flat_mat("_prev_scale_mark", (0.14, 0.18, 0.24, 1.0))

    bpy.ops.mesh.primitive_cylinder_add(radius=0.055, depth=1.0, location=(loc_x, loc_y, 0.5))
    low = bpy.context.active_object
    low.name = "_prev_post_1m"
    low.data.materials.append(mat_low)

    bpy.ops.mesh.primitive_cylinder_add(radius=0.058, depth=0.035, location=(loc_x, loc_y, 1.0))
    ring = bpy.context.active_object
    ring.name = "_prev_post_mark"
    ring.data.materials.append(mat_band)

    bpy.ops.mesh.primitive_cylinder_add(radius=0.052, depth=0.8, location=(loc_x, loc_y, 1.4))
    high = bpy.context.active_object
    high.name = "_prev_post_18m"
    high.data.materials.append(mat_high)


def render_previews(objs: dict[str, bpy.types.Object]) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for ob in objs.values():
        ob.hide_render = True

    # ------------------------------------------------------------------
    # 1. Full lineup: all 7 models + 1.0m / 1.8m scale post (~18 deg elev)
    # ------------------------------------------------------------------
    _clear_preview_extras()
    _setup_preview_lighting_and_ground((0.48, 0.49, 0.43, 1.0))

    _add_scale_post(-5.55, 0.0)
    lineup = [
        ("pp_shrub_alpine_a", -4.15, 0.0, 0.18),
        ("pp_shrub_alpine_b", -2.25, 0.0, -0.22),
        ("pp_shrub_flowering", -0.35, 0.0, 0.08),
        ("pp_fern", 1.25, 0.0, 0.25),
        ("pp_flowers_alpine_a", 2.55, -0.10, 0.12),
        ("pp_flowers_alpine_b", 3.80, -0.10, -0.18),
        ("pp_desert_sage", 5.15, 0.0, 0.16),
    ]
    for idx, (aid, px, py, rz) in enumerate(lineup):
        src = objs[aid]
        dup = src.copy()
        dup.data = src.data
        dup.name = f"_prev_lineup_{idx}"
        dup.location = (px, py, 0.0)
        dup.rotation_euler = (0.0, 0.0, rz)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 42.0
    target = Vector((0.05, 0.0, 0.56))
    dist = 15.6
    elev = math.radians(18.0)
    cam.location = target + Vector((0.0, -dist * math.cos(elev), dist * math.sin(elev)))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_end = 200.0

    scene = bpy.context.scene
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 640
    scene.render.filepath = os.path.join(PREVIEW_DIR, "pp_undergrowth_lineup.png")
    scene.camera = cam
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"wrote {scene.render.filepath}")

    # ------------------------------------------------------------------
    # 2. Closer 3/4 detail shot of flowering bush, fern, wildflowers, sage
    # ------------------------------------------------------------------
    _clear_preview_extras()
    _setup_preview_lighting_and_ground((0.46, 0.48, 0.42, 1.0))

    detail = [
        ("pp_shrub_flowering", -2.30, 0.15, 0.12),
        ("pp_fern", -0.80, -0.12, 0.25),
        ("pp_flowers_alpine_a", 0.34, -0.32, 0.10),
        ("pp_flowers_alpine_b", 1.38, -0.30, -0.16),
        ("pp_desert_sage", 2.52, 0.10, 0.16),
    ]
    for idx, (aid, px, py, rz) in enumerate(detail):
        src = objs[aid]
        dup = src.copy()
        dup.data = src.data
        dup.name = f"_prev_detail_{idx}"
        dup.location = (px, py, 0.0)
        dup.rotation_euler = (0.0, 0.0, rz)
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)

    bpy.ops.object.camera_add()
    cam2 = bpy.context.active_object
    cam2.name = "_prev_cam"
    cam2.data.type = "PERSP"
    cam2.data.lens = 45.0
    target2 = Vector((0.12, -0.05, 0.40))
    dist2 = 9.0
    elev2 = math.radians(20.0)
    cam2.location = target2 + Vector((0.25, -dist2 * math.cos(elev2), dist2 * math.sin(elev2)))
    cam2.rotation_euler = (target2 - cam2.location).to_track_quat("-Z", "Y").to_euler()
    cam2.data.clip_end = 200.0

    scene.render.resolution_x = 1600
    scene.render.resolution_y = 720
    scene.render.filepath = os.path.join(PREVIEW_DIR, "pp_undergrowth_flowers.png")
    scene.camera = cam2
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"wrote {scene.render.filepath}")

    _clear_preview_extras()
    for ob in objs.values():
        ob.hide_render = False


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    do_export = "--preview-only" not in argv
    tex_dir = TEX_DIR if do_export else SCRATCH_TEX_DIR

    clear_scene()
    matte_path = generate_matte_texture(tex_dir)

    specs = [
        ("pp_shrub_alpine_a", "bush", "Bush_Alpine", build_shrub_alpine_a, -0.45),
        ("pp_shrub_alpine_b", "bush", "Bush_Alpine_Juniper", build_shrub_alpine_b, -0.45),
        ("pp_shrub_flowering", "bush", "Bush_Flowering", build_shrub_flowering, -0.45),
        ("pp_fern", "bush", "Fern_Alpine", build_fern, 0.0),
        ("pp_flowers_alpine_a", "flower", "Flower_Alpine_Warm", build_flowers_alpine_a, 0.0),
        ("pp_flowers_alpine_b", "flower", "Flower_Alpine_Gentian", build_flowers_alpine_b, 0.0),
        ("pp_desert_sage", "bush", "Bush_Desert_Sage", build_desert_sage, -0.45),
    ]

    objs: dict[str, bpy.types.Object] = {}
    for asset_id, _kind, mat_name, builder, _exp_ymin in specs:
        mat = _make_opaque_mat(mat_name, matte_path)
        obj = builder(mat)
        objs[asset_id] = obj
        tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
        print(f"built {asset_id}: tris={tris}")

    if do_export:
        print("Exporting glTFs...")
        all_stats = []
        for asset_id, kind, _mat_name, _builder, exp_ymin in specs:
            all_stats.append(export_asset(objs[asset_id], asset_id, kind, expected_y_min=exp_ymin))
        stats_path = os.path.join(ROOT, "target", "pp_undergrowth_stats.json")
        os.makedirs(os.path.dirname(stats_path), exist_ok=True)
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump(all_stats, f, indent=2)
            f.write("\n")
        print(f"wrote {stats_path}")

    render_previews(objs)


if __name__ == "__main__":
    main()
