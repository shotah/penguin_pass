# SPDX-License-Identifier: CC0-1.0
"""Procedural angular rock family: 6 geological archetypes x 3 biome reskins.

Shapes are carved by deterministic half-space fracture planes
(bmesh.ops.bisect_plane) into unequal flat cleavage facets with a light
1-segment ridge bevel and flat/split shading, matching stylized low-poly
stone (~150-650 tris) rather than smooth subdivided spheres.

Writes 18 glTFs (6 shapes x 3 types) and 3 shared 512x512 seamless textures
under godot/assets/penguin-pass/, checks vertex colors (COLOR_0) and bounds,
and renders previews under tools/models/previews/. Pass --preview-only to skip
asset export.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_rocks.py"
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
PREVIEW_TEX_DIR = os.path.join(PREVIEW_DIR, "_rock_tex")

TEX_SIZE = 512

ROCK_TYPES = (
    ("granite", "rock_granite.png"),
    ("sandstone", "rock_sandstone.png"),
    ("basalt", "rock_basalt.png"),
)

# Neutral alpine granite palette (self-contained CC0 values, no third-party PNG dependency).
GRANITE_PALETTE = (
    (0.46, 0.48, 0.49),
    (0.40, 0.42, 0.44),
    (0.54, 0.55, 0.54),
    (0.35, 0.37, 0.39),
    (0.50, 0.51, 0.49),
    (0.43, 0.45, 0.44),
    (0.58, 0.58, 0.56),
    (0.37, 0.40, 0.41),
)


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(seed: float) -> float:
    return _fract(math.sin(seed * 127.1 + 311.7) * 43758.5453123)


def hash2(x: float, y: float, salt: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + salt * 74.7) * 43758.5453123)


def mix3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    return (
        a[0] * (1.0 - t) + b[0] * t,
        a[1] * (1.0 - t) + b[1] * t,
        a[2] * (1.0 - t) + b[2] * t,
    )


def value_noise_periodic(u: float, v: float, period: int, salt: float) -> float:
    """Seamlessly tileable 2D value noise on [0, 1)^2 with integer period."""
    fx = (u * period) % period
    fy = (v * period) % period
    ix = int(math.floor(fx))
    iy = int(math.floor(fy))
    tx = fx - ix
    ty = fy - iy
    sx = tx * tx * (3.0 - 2.0 * tx)
    sy = ty * ty * (3.0 - 2.0 * ty)
    x0, x1 = ix % period, (ix + 1) % period
    y0, y1 = iy % period, (iy + 1) % period
    n00 = hash2(x0, y0, salt)
    n10 = hash2(x1, y0, salt)
    n01 = hash2(x0, y1, salt)
    n11 = hash2(x1, y1, salt)
    a = n00 * (1.0 - sx) + n10 * sx
    b = n01 * (1.0 - sx) + n11 * sx
    return a * (1.0 - sy) + b * sy


def fbm_periodic(u: float, v: float, base_period: int, octaves: int, salt: float) -> float:
    total = 0.0
    amp = 0.5
    norm = 0.0
    period = base_period
    for i in range(octaves):
        total += amp * value_noise_periodic(u, v, period, salt + i * 19.3)
        norm += amp
        amp *= 0.5
        period *= 2
    return total / norm


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def paint_textures(out_dir: str) -> dict[str, str]:
    """Generate seamlessly tileable 512x512 granite, sandstone, and basalt textures."""
    os.makedirs(out_dir, exist_ok=True)
    size = TEX_SIZE
    paths: dict[str, str] = {}

    def granite_px(u: float, v: float) -> tuple[float, float, float]:
        # Clean painted alpine granite (smooth tonal variation, no contour-ring camo).
        broad = fbm_periodic(u, v, 4, 3, 1.1)
        med = fbm_periodic(u, v, 12, 3, 7.4)
        fine = value_noise_periodic(u, v, 64, 15.2)
        dark_stone = (0.37, 0.39, 0.41)
        mid_stone = (0.48, 0.50, 0.50)
        light_stone = (0.58, 0.59, 0.57)
        t = max(0.0, min(1.0, broad * 0.65 + med * 0.35))
        if t < 0.5:
            base = mix3(dark_stone, mid_stone, t * 2.0)
        else:
            base = mix3(mid_stone, light_stone, (t - 0.5) * 2.0)
        # Fine mineral sparkle (subtle quartz & mica flecks).
        grain = 0.94 + 0.10 * (fine - 0.5)
        if fine > 0.91:
            grain += 0.08
        elif fine < 0.07:
            grain -= 0.09
        c = (base[0] * grain, base[1] * grain, base[2] * grain)
        # Soft alpine lichen tint in sparse patches.
        lichen = fbm_periodic(u, v, 6, 2, 33.7)
        if lichen > 0.70:
            m = min(0.24, (lichen - 0.70) * 1.1)
            c = mix3(c, (0.44, 0.50, 0.38), m)
        return (max(0.18, min(0.76, c[0])), max(0.18, min(0.76, c[1])), max(0.18, min(0.76, c[2])))

    # Warm desert sedimentary strata (softer transitions + unequal thicknesses).
    strata = (
        (0.00, 0.16, (0.68, 0.49, 0.31)),
        (0.16, 0.25, (0.56, 0.38, 0.24)),
        (0.25, 0.44, (0.73, 0.55, 0.37)),
        (0.44, 0.52, (0.61, 0.42, 0.26)),
        (0.52, 0.70, (0.70, 0.52, 0.34)),
        (0.70, 0.78, (0.54, 0.36, 0.23)),
        (0.78, 0.92, (0.66, 0.48, 0.31)),
        (0.92, 1.00, (0.59, 0.41, 0.26)),
    )

    def sandstone_px(u: float, v: float) -> tuple[float, float, float]:
        warp = 0.014 * math.sin(u * math.tau * 2.0 + 0.5) + 0.007 * math.sin(u * math.tau * 5.0 - 1.1)
        vw = (v + warp) % 1.0
        bed_col = strata[0][2]
        seam = 0.0
        n_strata = len(strata)
        for i, (v0, v1, col) in enumerate(strata):
            if v0 <= vw < v1:
                bed_col = col
                # Softly blend 12% across bed borders so strata feel natural, not painted stripes.
                blend_w = 0.024
                if vw - v0 < blend_w:
                    prev_col = strata[(i - 1) % n_strata][2]
                    bed_col = mix3(prev_col, col, 0.5 + 0.5 * (vw - v0) / blend_w)
                elif v1 - vw < blend_w:
                    next_col = strata[(i + 1) % n_strata][2]
                    bed_col = mix3(col, next_col, 0.5 - 0.5 * (v1 - vw) / blend_w)
                d_edge = min(vw - v0, v1 - vw)
                if d_edge < 0.009:
                    seam = (1.0 - d_edge / 0.009) ** 2
                break
        grit = fbm_periodic(u, v, 14, 3, 21.3)
        fine = value_noise_periodic(u, v, 64, 41.9)
        shade = (0.91 + 0.15 * grit + 0.07 * (fine - 0.5)) * (1.0 - 0.16 * seam)
        return (
            max(0.18, min(0.84, bed_col[0] * shade)),
            max(0.12, min(0.68, bed_col[1] * shade)),
            max(0.08, min(0.48, bed_col[2] * shade)),
        )

    def basalt_px(u: float, v: float) -> tuple[float, float, float]:
        # Volcanic charcoal/blue-slate kept in 0.17..0.38 so facets read without specular.
        broad = fbm_periodic(u, v, 6, 3, 55.1)
        fine = value_noise_periodic(u, v, 48, 63.4)
        base = 0.19 + 0.09 * broad + 0.04 * (fine - 0.5)
        # Soft periodic volcanic vesicles / light mineral pits.
        grid = 10
        gx = (u * grid) % grid
        gy = (v * grid) % grid
        cx, cy = int(math.floor(gx)), int(math.floor(gy))
        pit = 0.0
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                ix = (cx + ox) % grid
                iy = (cy + oy) % grid
                if hash2(ix, iy, 88.2) < 0.62:
                    continue
                px = cx + ox + 0.25 + 0.5 * hash2(ix, iy, 12.1)
                py = cy + oy + 0.25 + 0.5 * hash2(ix, iy, 29.7)
                rad = 0.14 + 0.10 * hash2(ix, iy, 44.5)
                d = math.hypot(gx - px, gy - py) / rad
                if d < 1.0:
                    # Darker pit centre or pale dusty mineral rim.
                    if hash2(ix, iy, 71.0) > 0.45:
                        pit -= 0.055 * (1.0 - d) ** 2
                    else:
                        pit += 0.065 * (1.0 - d) ** 2
        val = max(0.14, min(0.42, base + pit))
        return (val * 0.90, val * 0.94, val * 1.02)

    painters = {
        "rock_granite.png": granite_px,
        "rock_sandstone.png": sandstone_px,
        "rock_basalt.png": basalt_px,
    }
    for name, fn in painters.items():
        img = bpy.data.images.new(name, size, size, alpha=False)
        buf = [0.0] * (size * size * 4)
        for y in range(size):
            v = y / size
            row = y * size
            for x in range(size):
                r, g, b = fn(x / size, v)
                i = (row + x) * 4
                buf[i] = r
                buf[i + 1] = g
                buf[i + 2] = b
                buf[i + 3] = 1.0
        img.pixels.foreach_set(buf)
        img.file_format = "PNG"
        path = os.path.join(out_dir, name)
        img.filepath_raw = path
        img.save()
        img.reload()
        paths[name] = path
        print(f"wrote {path}")
    return paths


def _bisect_solid(bm: bmesh.types.BMesh, plane_co: Vector, plane_no: Vector) -> None:
    """Slice a solid manifold bmesh by a half-space and cleanly cap the cut polygon."""
    n = plane_no.normalized()
    res = bmesh.ops.bisect_plane(
        bm,
        geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
        dist=1e-4,
        plane_co=plane_co,
        plane_no=n,
        use_snap_center=False,
        clear_outer=True,
        clear_inner=False,
    )
    cut_edges = [g for g in res["geom_cut"] if isinstance(g, bmesh.types.BMEdge)]
    if len(cut_edges) >= 3:
        try:
            bmesh.ops.contextual_create(bm, geom=cut_edges)
        except Exception:
            pass


def build_rock_lobe(
    seed: int,
    radii: tuple[float, float, float],
    side_cuts: int,
    top_cuts: int,
    chip_cuts: int,
    flat_top: bool = False,
    taper_tilt: tuple[float, float] = (0.28, 0.56),
    bevel_width: float = 0.032,
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bmesh.types.BMesh:
    """Carve one angular rock mass using deterministic fracture planes + light ridge bevel."""
    rx, ry, rz = radii
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=max(rx, ry, rz) * 4.0)
    # Shift box so its centre sits near (0, 0, rz * 0.45).
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector((0.0, 0.0, rz * 0.45)))

    # 1. Grounded flat bottom cut at z = 0.
    _bisect_solid(bm, Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, -1.0)))

    # 2. Unevenly spaced steep side fracture planes (wider at base, narrower at top).
    angles: list[float] = []
    for i in range(side_cuts):
        base_ang = (i / side_cuts) * math.tau
        jitter = (hash1(seed * 17.3 + i * 5.1) - 0.5) * (math.tau / side_cuts) * 0.62
        angles.append(base_ang + jitter)

    for i, ang in enumerate(angles):
        tilt = taper_tilt[0] + (taper_tilt[1] - taper_tilt[0]) * hash1(seed * 23.1 + i * 7.7)
        nx = math.cos(ang) * math.cos(tilt)
        ny = math.sin(ang) * math.cos(tilt)
        nz = math.sin(tilt)
        n = Vector((nx, ny, nz)).normalized()
        # Distance scaled to elliptical footprint + organic variation.
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = r_dir * (0.76 + 0.30 * hash1(seed * 31.7 + i * 11.3))
        _bisect_solid(bm, n * d + Vector((0.0, 0.0, rz * 0.22)), n)

    # 3. Broad top/shoulder cleavage planes.
    if flat_top:
        # Broad slightly-tilted mesa top plane (ideal for slabs/ledges).
        tilt_x = (hash1(seed * 41.2) - 0.5) * 0.16
        tilt_y = (hash1(seed * 43.8) - 0.5) * 0.16
        top_n = Vector((tilt_x, tilt_y, 1.0)).normalized()
        _bisect_solid(bm, Vector((0.0, 0.0, rz)), top_n)

    for i in range(top_cuts):
        ang = hash1(seed * 53.9 + i * 13.7) * math.tau
        # Moderately steep upper cleavage facets (35-65 deg from horizontal).
        elev = 0.62 + 0.55 * hash1(seed * 59.1 + i * 17.3)
        n = Vector((math.cos(ang) * math.cos(elev), math.sin(ang) * math.cos(elev), math.sin(elev))).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = (r_dir * math.cos(elev) + rz * math.sin(elev)) * (0.74 + 0.20 * hash1(seed * 67.3 + i * 19.1))
        _bisect_solid(bm, n * d, n)

    # 4. Smaller asymmetric corner/ridge chip planes to break up symmetry.
    for i in range(chip_cuts):
        ang = hash1(seed * 83.3 + i * 29.1) * math.tau
        elev = 0.18 + 0.72 * hash1(seed * 89.7 + i * 31.3)
        n = Vector((math.cos(ang) * math.cos(elev), math.sin(ang) * math.cos(elev), math.sin(elev))).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = (r_dir * math.cos(elev) + rz * math.sin(elev)) * (0.78 + 0.24 * hash1(seed * 97.1 + i * 37.9))
        _bisect_solid(bm, n * d, n)

    # Clean up tiny slivers before bevelling so bevel stays crisp.
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.025)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])

    # Light 1-segment chamfer on sharp exterior ridges catches stylized sunlight.
    if bevel_width > 0.0:
        sharp_edges = [
            e
            for e in bm.edges
            if len(e.link_faces) == 2
            and e.calc_face_angle(0.0) > math.radians(24.0)
            and e.calc_length() > bevel_width * 2.2
        ]
        if sharp_edges:
            bmesh.ops.bevel(
                bm,
                geom=sharp_edges,
                offset=bevel_width,
                offset_type="OFFSET",
                segments=1,
                profile=0.5,
                affect="EDGES",
                clamp_overlap=True,
            )

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])

    # Apply local rotation and offset for multi-lobe boulders/clusters.
    rot_m = Euler(tuple(math.radians(a) for a in rot_deg), "XYZ").to_matrix().to_4x4()
    xform = Matrix.Translation(Vector(offset)) @ rot_m
    bmesh.ops.transform(bm, matrix=xform, verts=bm.verts[:])
    return bm


def merge_lobes(name: str, lobes: list[bmesh.types.BMesh], target_height_m: float | None = None) -> bpy.types.Object:
    """Combine rock lobes into one mesh, ground at Z = 0, flat-shaded for crisp facets."""
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    combined = bmesh.new()
    for lobe in lobes:
        tmp = bpy.data.meshes.new("_tmp_lobe")
        lobe.to_mesh(tmp)
        lobe.free()
        combined.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)

    # Re-slice bottom cleanly across all combined lobes so tilted shoulders sit
    # flush on Z = 0 with zero overhanging lip.
    z_min = min(v.co.z for v in combined.verts)
    z_max = max(v.co.z for v in combined.verts)
    trim = max(0.03, (z_max - z_min) * 0.04)
    _bisect_solid(combined, Vector((0.0, 0.0, z_min + trim)), Vector((0.0, 0.0, -1.0)))
    bmesh.ops.triangulate(combined, faces=combined.faces[:])
    z_min = min(v.co.z for v in combined.verts)
    bmesh.ops.translate(combined, verts=combined.verts[:], vec=Vector((0.0, 0.0, -z_min)))

    # Optional uniform scale to hit exact target height.
    if target_height_m is not None:
        z_max = max(v.co.z for v in combined.verts)
        if z_max > 1e-4:
            s = target_height_m / z_max
            bmesh.ops.scale(combined, vec=Vector((s, s, s)), verts=combined.verts[:])

    # Centre footprint in X and Y, keep lowest vertex on Z = 0.
    xs = [v.co.x for v in combined.verts]
    ys = [v.co.y for v in combined.verts]
    zs = [v.co.z for v in combined.verts]
    cx = 0.5 * (min(xs) + max(xs))
    cy = 0.5 * (min(ys) + max(ys))
    cz = min(zs)
    bmesh.ops.translate(combined, verts=combined.verts[:], vec=Vector((-cx, -cy, -cz)))
    bmesh.ops.recalc_face_normals(combined, faces=combined.faces[:])

    # Flat shading keeps crisp cleavage planes and bevel highlights (never smooth-egg).
    for f in combined.faces:
        f.smooth = False

    combined.to_mesh(mesh)
    combined.free()
    mesh.update()
    return obj


def build_archetypes() -> list[tuple[str, bpy.types.Object]]:
    """Build 6 distinct geological rock shapes."""
    specs = [
        # 1. block_a: classic angular medium boulder with a lower buttress shoulder.
        (
            "block_a",
            [
                build_rock_lobe(11, (1.15, 0.92, 1.48), 7, 4, 4, taper_tilt=(0.24, 0.52), bevel_width=0.032),
                build_rock_lobe(
                    19,
                    (0.76, 0.68, 0.82),
                    6,
                    3,
                    2,
                    taper_tilt=(0.22, 0.48),
                    bevel_width=0.026,
                    offset=(0.68, 0.24, -0.05),
                    rot_deg=(4.0, -8.0, 32.0),
                ),
            ],
            1.45,
        ),
        # 2. block_b: broader, lower asymmetric boulder with strong angled crest.
        (
            "block_b",
            [
                build_rock_lobe(27, (1.42, 1.05, 1.28), 8, 4, 4, taper_tilt=(0.30, 0.62), bevel_width=0.034),
                build_rock_lobe(
                    33,
                    (0.78, 0.72, 0.92),
                    6,
                    3,
                    2,
                    taper_tilt=(0.28, 0.54),
                    bevel_width=0.026,
                    offset=(-0.62, -0.22, -0.04),
                    rot_deg=(-5.0, 7.0, -48.0),
                ),
            ],
            1.28,
        ),
        # 3. crag: tall jagged alpine outcrop / tilted vertical rock spire.
        (
            "crag",
            [
                build_rock_lobe(
                    41,
                    (1.05, 0.88, 2.65),
                    7,
                    5,
                    5,
                    taper_tilt=(0.14, 0.34),
                    bevel_width=0.036,
                    rot_deg=(5.0, -9.0, 12.0),
                ),
                build_rock_lobe(
                    47,
                    (0.88, 0.78, 1.45),
                    6,
                    3,
                    3,
                    taper_tilt=(0.22, 0.48),
                    bevel_width=0.030,
                    offset=(0.64, -0.18, -0.06),
                    rot_deg=(-4.0, 12.0, -28.0),
                ),
            ],
            2.50,
        ),
        # 4. slab: wide stepped flat-topped rock ledge (ideal for sandstone & alpine bedrock).
        (
            "slab",
            [
                build_rock_lobe(
                    61,
                    (1.68, 1.18, 0.88),
                    7,
                    2,
                    3,
                    flat_top=True,
                    taper_tilt=(0.12, 0.34),
                    bevel_width=0.032,
                ),
                build_rock_lobe(
                    67,
                    (1.12, 0.86, 1.24),
                    6,
                    2,
                    3,
                    flat_top=True,
                    taper_tilt=(0.14, 0.36),
                    bevel_width=0.028,
                    offset=(-0.38, 0.14, -0.04),
                    rot_deg=(2.0, -3.0, 18.0),
                ),
            ],
            1.18,
        ),
        # 5. cluster: three nested angular stones in one MultiMesh draw.
        (
            "cluster",
            [
                build_rock_lobe(
                    73,
                    (0.88, 0.74, 1.12),
                    6,
                    3,
                    3,
                    taper_tilt=(0.22, 0.48),
                    bevel_width=0.026,
                    offset=(-0.28, -0.10, 0.0),
                    rot_deg=(3.0, -6.0, 15.0),
                ),
                build_rock_lobe(
                    79,
                    (0.68, 0.56, 0.72),
                    6,
                    3,
                    2,
                    taper_tilt=(0.25, 0.52),
                    bevel_width=0.022,
                    offset=(0.66, 0.22, -0.03),
                    rot_deg=(-6.0, 8.0, 110.0),
                ),
                build_rock_lobe(
                    83,
                    (0.52, 0.44, 0.50),
                    5,
                    3,
                    2,
                    taper_tilt=(0.26, 0.55),
                    bevel_width=0.018,
                    offset=(0.12, -0.64, -0.02),
                    rot_deg=(5.0, 4.0, -65.0),
                ),
            ],
            1.12,
        ),
        # 6. cobble: crisp small roadside/trail stone pair (~0.42 m tall).
        (
            "cobble",
            [
                build_rock_lobe(
                    97,
                    (0.42, 0.34, 0.44),
                    6,
                    3,
                    2,
                    taper_tilt=(0.22, 0.50),
                    bevel_width=0.014,
                    offset=(-0.14, 0.0, 0.0),
                ),
                build_rock_lobe(
                    103,
                    (0.28, 0.24, 0.27),
                    5,
                    2,
                    2,
                    taper_tilt=(0.25, 0.52),
                    bevel_width=0.012,
                    offset=(0.26, 0.12, -0.02),
                    rot_deg=(4.0, -7.0, 62.0),
                ),
            ],
            0.42,
        ),
    ]

    built: list[tuple[str, bpy.types.Object]] = []
    for shape_id, lobes, target_h in specs:
        obj = merge_lobes(f"pp_rock_{shape_id}", lobes, target_height_m=target_h)
        tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
        xs = [v.co.x for v in obj.data.vertices]
        ys = [v.co.y for v in obj.data.vertices]
        zs = [v.co.z for v in obj.data.vertices]
        print(
            f"shape={shape_id:8s} tris={tris:4d} "
            f"size=({max(xs)-min(xs):.2f} x {max(ys)-min(ys):.2f} x {max(zs)-min(zs):.2f} m)"
        )
        built.append((shape_id, obj))
    return built


def assign_uvs(obj: bpy.types.Object, rock_type: str) -> None:
    """Seam-free triplanar UVs per face; sandstone keeps V strictly horizontal (world Z)."""
    mesh = obj.data
    if not mesh.uv_layers:
        mesh.uv_layers.new(name="UVMap")
    uv_data = mesh.uv_layers.active.data
    uv_scale = 0.42
    v_scale = 0.55 if rock_type == "sandstone" else uv_scale
    for poly in mesh.polygons:
        n = poly.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            if rock_type == "sandstone":
                # Keep horizontal sedimentary beds strictly level across every angled facet.
                u = (co.x if ay >= ax else co.y) * uv_scale
                v = co.z * v_scale
            else:
                if az >= ax and az >= ay:
                    u, v = co.x * uv_scale, co.y * uv_scale
                elif ay >= ax:
                    u, v = co.x * uv_scale, co.z * uv_scale
                else:
                    u, v = co.y * uv_scale, co.z * uv_scale
            uv_data[li].uv = (u, v)


def paint_vertex_colors(obj: bpy.types.Object, rock_type: str) -> None:
    """Biome-aware grounding AO near base + subtle upward-facet lift for matte Godot lighting."""
    mesh = obj.data
    for layer in list(mesh.color_attributes):
        mesh.color_attributes.remove(layer)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0
    zs = [v.co.z for v in mesh.vertices]
    z_min, z_max = min(zs), max(zs)
    span = max(z_max - z_min, 1e-6)

    areas = sorted(p.area for p in mesh.polygons)
    bevel_thresh = areas[len(areas) // 3] if areas else 0.0

    for poly in mesh.polygons:
        fn = poly.normal
        # Subtle stylized facet differentiation: top planes catch slightly brighter sky bounce,
        # narrow chamfer bevels along exposed ridges get a crisp painterly edge highlight.
        edge_lift = 0.09 if (poly.area <= bevel_thresh and fn.z > -0.1) else 0.0
        sky_lift = 1.0 + edge_lift + 0.08 * max(0.0, fn.z - 0.35) - 0.26 * max(0.0, -fn.z)
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            t = (co.z - z_min) / span
            r = g = b = sky_lift
            if t < 0.24:
                u = (1.0 - t / 0.24) ** 1.4
                if rock_type == "granite":
                    # Subtle earthy alpine moss tint right at the soil contact.
                    r *= 1.0 - 0.30 * u
                    g *= 1.0 - 0.14 * u
                    b *= 1.0 - 0.34 * u
                elif rock_type == "sandstone":
                    # Warm dusty shadow at the desert sand contact.
                    r *= 1.0 - 0.18 * u
                    g *= 1.0 - 0.22 * u
                    b *= 1.0 - 0.26 * u
                else:
                    # Clean cool charcoal grounding for basalt.
                    r *= 1.0 - 0.22 * u
                    g *= 1.0 - 0.22 * u
                    b *= 1.0 - 0.20 * u
            layer.data[li].color = (
                max(0.0, min(1.0, r)),
                max(0.0, min(1.0, g)),
                max(0.0, min(1.0, b)),
                1.0,
            )


def make_material(name: str, image_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    mult = nodes.new(type="ShaderNodeMixRGB")
    vc = nodes.new(type="ShaderNodeVertexColor")
    tex.image = bpy.data.images.load(image_path, check_existing=True)
    tex.image.reload()
    mult.blend_type = "MULTIPLY"
    mult.inputs["Fac"].default_value = 1.0
    vc.layer_name = "Col"
    links.new(tex.outputs["Color"], mult.inputs["Color1"])
    links.new(vc.outputs["Color"], mult.inputs["Color2"])
    links.new(mult.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.94
    bsdf.inputs["Metallic"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def add_reference_post(x_pos: float) -> bpy.types.Object:
    """1.8 m orange scale post (matches docs/img/assets/rocks.png reference)."""
    bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.07, depth=1.8, location=(x_pos, 0.0, 0.9))
    post = bpy.context.active_object
    post.name = "ref_post_1_8m"
    mat = bpy.data.materials.new(name="RefPost")
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.90, 0.34, 0.08, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.7
    post.data.materials.append(mat)
    return post


def render_sheet(
    objects: list[bpy.types.Object],
    out_path: str,
    res_x: int,
    res_y: int,
    elev_factor: float = 0.38,
    bg_rgb: tuple[float, float, float] = (0.56, 0.62, 0.68),
) -> None:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    bpy.context.view_layer.update()

    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for ob in objects:
        for v in ob.data.vertices:
            w = ob.matrix_world @ v.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    centre = (mn + mx) * 0.5
    span = mx - mn

    scene = bpy.context.scene
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    world = scene.world or bpy.data.worlds.new("Preview")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (*bg_rgb, 1.0)
        bg.inputs[1].default_value = 0.85

    # Ground plane under the rocks so shadows and grounding read clearly.
    bpy.ops.mesh.primitive_plane_add(size=max(span.x, span.y) * 4.0, location=(centre.x, centre.y, 0.0))
    ground = bpy.context.active_object
    gmat = bpy.data.materials.new("Ground")
    gbsdf = gmat.node_tree.nodes.get("Principled BSDF")
    if gbsdf:
        gbsdf.inputs["Base Color"].default_value = (0.52, 0.55, 0.50, 1.0)
        gbsdf.inputs["Roughness"].default_value = 0.96
    ground.data.materials.append(gmat)

    # Morning alpine sun from front-left-above + soft front fill.
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.95, 0.86)
    sun.rotation_euler = (math.radians(48), 0.0, math.radians(-34))

    bpy.ops.object.light_add(type="AREA", location=(centre.x, mn.y - 14.0, centre.z + 6.0))
    fill = bpy.context.active_object
    fill.data.energy = 380.0
    fill.data.size = 18.0
    fill.rotation_euler = (math.radians(70), 0.0, 0.0)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.10
    # Account for both vertical span and foreshortened depth span in multi-row grid.
    proj_h = (span.z * 0.95 + span.y * elev_factor) * 1.32
    vis_h = width * res_y / res_x
    if vis_h < proj_h:
        width = proj_h * res_x / res_y
    cam.data.ortho_scale = width
    dist = max(span.x, span.y, span.z) * 2.2 + 12.0
    cam.location = centre + Vector((0.0, -dist, dist * elev_factor))
    forward = (centre - cam.location).normalized()
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()
    cam.data.clip_start = 0.05
    cam.data.clip_end = dist * 6.0
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 28
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {eng}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    for ob in (cam, sun, fill, ground):
        bpy.data.objects.remove(ob, do_unlink=True)


def export_gltf(obj: bpy.types.Object, out_id: str, tex_name: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{out_id}.gltf")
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
        export_all_vertex_colors=False,
        export_vertex_color="ACTIVE",
    )
    try:
        bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_vertex_color", None)
        bpy.ops.export_scene.gltf(**kw)

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    uri = f"../textures/{tex_name}"
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        img["uri"] = uri
        img["name"] = tex_name
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    for mat in doc.get("materials", []):
        mat["name"] = "Rock"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.94
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


def inspect_gltf(path: str) -> dict:
    """Measure real glTF bounds, triangle count, and verify COLOR_0 is populated (not fake white)."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    accessors = doc["accessors"]
    views = doc["bufferViews"]
    prim = doc["meshes"][0]["primitives"][0]

    acc = accessors[prim["attributes"]["POSITION"]]
    bv = views[acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 12)
    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    for i in range(acc["count"]):
        x, y, z = struct.unpack_from("<3f", blob, start + i * stride)
        for a, val in enumerate((x, y, z)):
            mins[a] = min(mins[a], val)
            maxs[a] = max(maxs[a], val)
    size = [maxs[i] - mins[i] for i in range(3)]
    tris = accessors[prim["indices"]]["count"] // 3

    has_c0 = "COLOR_0" in prim["attributes"]
    has_c1 = "COLOR_1" in prim["attributes"]
    c0_min = 1.0
    if has_c0:
        cacc = accessors[prim["attributes"]["COLOR_0"]]
        cbv = views[cacc["bufferView"]]
        cstart = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
        ctype = cacc["componentType"]
        ncomp = 4 if cacc["type"] == "VEC4" else 3
        if ctype == 5123:  # UNSIGNED_SHORT normalized
            cstride = cbv.get("byteStride") or (ncomp * 2)
            for i in range(cacc["count"]):
                vals = struct.unpack_from(f"<{ncomp}H", blob, cstart + i * cstride)
                c0_min = min(c0_min, min(vals[:3]) / 65535.0)
        elif ctype == 5121:  # UNSIGNED_BYTE normalized
            cstride = cbv.get("byteStride") or ncomp
            for i in range(cacc["count"]):
                vals = struct.unpack_from(f"<{ncomp}B", blob, cstart + i * cstride)
                c0_min = min(c0_min, min(vals[:3]) / 255.0)
        elif ctype == 5126:  # FLOAT
            cstride = cbv.get("byteStride") or (ncomp * 4)
            for i in range(cacc["count"]):
                vals = struct.unpack_from(f"<{ncomp}f", blob, cstart + i * cstride)
                c0_min = min(c0_min, min(vals[:3]))
    if not has_c0 or has_c1 or c0_min > 0.92:
        raise RuntimeError(
            f"{path}: bad vertex colors has_c0={has_c0} has_c1={has_c1} c0_min={c0_min:.3f}"
        )
    footprint = round(
        max(abs(mins[0]), abs(maxs[0]), abs(mins[2]), abs(maxs[2])),
        3,
    )
    return {
        "triangles": tris,
        "height_m": round(size[1], 3),
        "footprint_radius_m": footprint,
        "aabb_min_m": [round(v, 3) for v in mins],
        "aabb_size_m": [round(v, 3) for v in size],
        "c0_min": round(c0_min, 3),
    }


def main() -> int:
    do_export = "--export" in sys.argv or "--preview-only" not in sys.argv
    tex_dir = TEX_DIR if do_export else PREVIEW_TEX_DIR
    clear_scene()
    textures = paint_textures(tex_dir)
    archetypes = build_archetypes()

    if do_export:
        manifest_rows = []
        for shape_id, base_obj in archetypes:
            for rock_type, tex_name in ROCK_TYPES:
                dup = base_obj.copy()
                dup.data = base_obj.data.copy()
                dup.name = f"pp_rock_{shape_id}_{rock_type}"
                bpy.context.collection.objects.link(dup)
                assign_uvs(dup, rock_type)
                paint_vertex_colors(dup, rock_type)
                dup.data.materials.clear()
                dup.data.materials.append(make_material("Rock", textures[tex_name]))
                path = export_gltf(dup, dup.name, tex_name)
                stats = inspect_gltf(path)
                print(
                    f"exported {dup.name:24s} tris={stats['triangles']:3d} "
                    f"h={stats['height_m']:.3f} r={stats['footprint_radius_m']:.3f} "
                    f"c0_min={stats['c0_min']:.3f}"
                )
                manifest_rows.append((dup.name, shape_id, rock_type, stats))
                bpy.data.objects.remove(dup, do_unlink=True)
        # Write machine-readable stats snapshot for manifest syncing (not committed).
        stats_path = os.path.join(ROOT, "target", "pp_rocks_stats.json")
        os.makedirs(os.path.dirname(stats_path), exist_ok=True)
        with open(stats_path, "w", encoding="utf-8") as sf:
            json.dump(
                [
                    {"id": rid, "shape": sid, "rock_type": rtype, **st}
                    for rid, sid, rtype, st in manifest_rows
                ],
                sf,
                indent=2,
            )

    # Hide base templates for rendering sheets.
    for _, ob in archetypes:
        ob.hide_render = True

    # 1) Single-row granite lineup with 1.8 m reference post (compare against Quaternius rocks.png).
    lineup: list[bpy.types.Object] = []
    pitch_x = 3.55
    start_x = -0.5 * (len(archetypes) - 1) * pitch_x
    post = add_reference_post(start_x - 1.95)
    lineup.append(post)
    for col, (shape_id, base_obj) in enumerate(archetypes):
        dup = base_obj.copy()
        dup.data = base_obj.data.copy()
        dup.name = f"lineup_{shape_id}"
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        dup.location = (start_x + col * pitch_x, 0.0, 0.0)
        dup.rotation_euler.z = math.radians(-22.0)
        assign_uvs(dup, "granite")
        paint_vertex_colors(dup, "granite")
        dup.data.materials.clear()
        dup.data.materials.append(make_material(f"Granite_{shape_id}", textures["rock_granite.png"]))
        lineup.append(dup)
    render_sheet(lineup, os.path.join(PREVIEW_DIR, "pp_rocks_shapes.png"), 1800, 600, elev_factor=0.30)
    for ob in lineup:
        bpy.data.objects.remove(ob, do_unlink=True)

    # 2) Full 3x6 matrix: Granite (front), Sandstone (middle), Basalt (back).
    matrix_objs: list[bpy.types.Object] = []
    pitch_y = 4.2
    for row, (rock_type, tex_name) in enumerate(ROCK_TYPES):
        mat = make_material(f"Mat_{rock_type}", textures[tex_name])
        for col, (shape_id, base_obj) in enumerate(archetypes):
            dup = base_obj.copy()
            dup.data = base_obj.data.copy()
            dup.name = f"grid_{rock_type}_{shape_id}"
            dup.hide_render = False
            bpy.context.collection.objects.link(dup)
            dup.location = (start_x + col * pitch_x, (row - 1) * pitch_y, 0.0)
            dup.rotation_euler.z = math.radians(-20.0 + row * 12.0)
            assign_uvs(dup, rock_type)
            paint_vertex_colors(dup, rock_type)
            dup.data.materials.clear()
            dup.data.materials.append(mat)
            matrix_objs.append(dup)
    render_sheet(matrix_objs, os.path.join(PREVIEW_DIR, "pp_rocks_matrix.png"), 1800, 1080, elev_factor=0.58)
    print("PP_ROCKS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
