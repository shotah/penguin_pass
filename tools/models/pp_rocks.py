# SPDX-License-Identifier: CC0-1.0
"""Procedural angular rock family: 6 boulder archetypes x 3 biomes + 4 cliff buttresses.

Shapes are carved by deterministic half-space fracture planes
(bmesh.ops.bisect_plane) into unequal flat cleavage facets with a light
1-segment ridge bevel and flat shading, matching `docs/art-direction.md`'s
Stylized Graphic Travel-Poster look (~160-310 tris for boulders, ~260-550 tris
for large 7-12 m alpine/desert cliff buttresses).

Writes 18 boulder glTFs (`pp_rock_*`), 4 large cliff buttress glTFs
(`pp_cliff_granite_a`, `pp_cliff_granite_b`, `pp_cliff_granite_c`, `pp_cliff_sandstone_a`), and 3
shared 512x512 seamless textures (`rock_granite.png`, `rock_sandstone.png`,
`rock_basalt.png`) under `godot/assets/penguin-pass/`, verifies sRGB luminance
bounds, vertex colors (`COLOR_0`), and glTF bounds, and renders previews under
`tools/models/previews/`. Pass `--preview-only` to skip asset export.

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

# Target palette anchors from docs/art-direction.md (sRGB):
#   Granite:   #7E868C -> (0.494, 0.525, 0.549)
#   Sandstone: #D4965C -> (0.831, 0.588, 0.361), #B86D42 -> (0.722, 0.427, 0.259)
#   Basalt:    #494E57 -> (0.286, 0.306, 0.341)


def _srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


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
    """Generate seamlessly tileable 512x512 matte travel-poster rock textures.

    Tuned to `docs/art-direction.md`:
    - Granite:   cool alpine grey #7E868C (no darks below 0.18, no olive blotches)
    - Sandstone: warm banded ochre #D4965C / #B86D42
    - Basalt:    matte volcanic slate #494E57 (strictly >= 0.18 sRGB luminance)
    """
    os.makedirs(out_dir, exist_ok=True)
    size = TEX_SIZE
    paths: dict[str, str] = {}

    def granite_px(u: float, v: float) -> tuple[float, float, float]:
        # Calm matte travel-poster alpine granite centered cleanly on #7E868C.
        broad = fbm_periodic(u, v, 3, 3, 1.1)
        med = fbm_periodic(u, v, 8, 2, 7.4)
        fine = value_noise_periodic(u, v, 32, 15.2)
        dark_stone = (0.410, 0.442, 0.478)   # cool slate shadow rock
        mid_stone = (0.494, 0.525, 0.549)    # #7E868C granite target
        light_stone = (0.585, 0.612, 0.638)  # sunlit alpine granite plane
        t = max(0.0, min(1.0, broad * 0.72 + med * 0.28))
        if t < 0.5:
            base = mix3(dark_stone, mid_stone, t * 2.0)
        else:
            base = mix3(mid_stone, light_stone, (t - 0.5) * 2.0)
        # Subtle diagonal quartz/cleavage drift (low-frequency painterly plane break).
        vein = fbm_periodic((u + v * 0.35) % 1.0, (v - u * 0.20) % 1.0, 4, 2, 33.7)
        if vein > 0.68:
            m = min(0.20, (vein - 0.68) * 0.75)
            base = mix3(base, (0.625, 0.652, 0.678), m)
        # Restrained mineral speckle (avoid noisy high-frequency grit at 800p).
        grain = 0.965 + 0.065 * (fine - 0.5)
        c = (base[0] * grain, base[1] * grain, base[2] * grain)
        return (max(0.24, min(0.74, c[0])), max(0.26, min(0.76, c[1])), max(0.28, min(0.78, c[2])))

    # Warm desert sedimentary strata anchored on #D4965C (sunlit) & #B86D42 (mesa clay).
    strata = (
        (0.00, 0.17, (0.812, 0.568, 0.348)),  # warm ochre near #D4965C
        (0.17, 0.27, (0.718, 0.432, 0.264)),  # terraced clay #B86D42
        (0.27, 0.47, (0.848, 0.614, 0.388)),  # bright sunlit sandstone
        (0.47, 0.55, (0.672, 0.398, 0.248)),  # deeper terracotta bed
        (0.55, 0.74, (0.824, 0.582, 0.358)),  # #D4965C main ochre
        (0.74, 0.83, (0.735, 0.456, 0.278)),  # warm burnt sienna band
        (0.83, 0.94, (0.838, 0.606, 0.382)),  # golden sand bench
        (0.94, 1.00, (0.710, 0.435, 0.268)),  # clay parting
    )

    def sandstone_px(u: float, v: float) -> tuple[float, float, float]:
        warp = 0.011 * math.sin(u * math.tau * 2.0 + 0.5) + 0.005 * math.sin(u * math.tau * 4.0 - 1.1)
        vw = (v + warp) % 1.0
        bed_col = strata[0][2]
        seam = 0.0
        n_strata = len(strata)
        for i, (v0, v1, col) in enumerate(strata):
            if v0 <= vw < v1:
                bed_col = col
                blend_w = 0.028
                if vw - v0 < blend_w:
                    prev_col = strata[(i - 1) % n_strata][2]
                    bed_col = mix3(prev_col, col, 0.5 + 0.5 * (vw - v0) / blend_w)
                elif v1 - vw < blend_w:
                    next_col = strata[(i + 1) % n_strata][2]
                    bed_col = mix3(col, next_col, 0.5 - 0.5 * (v1 - vw) / blend_w)
                d_edge = min(vw - v0, v1 - vw)
                if d_edge < 0.008:
                    seam = (1.0 - d_edge / 0.008) ** 2
                break
        broad = fbm_periodic(u, v, 4, 2, 21.3)
        fine = value_noise_periodic(u, v, 32, 41.9)
        shade = (0.945 + 0.095 * (broad - 0.5) + 0.045 * (fine - 0.5)) * (1.0 - 0.11 * seam)
        return (
            max(0.32, min(0.88, bed_col[0] * shade)),
            max(0.22, min(0.72, bed_col[1] * shade)),
            max(0.15, min(0.52, bed_col[2] * shade)),
        )

    def basalt_px(u: float, v: float) -> tuple[float, float, float]:
        # Matte volcanic slate centered on #494E57, strictly >= 0.18 sRGB luminance.
        broad = fbm_periodic(u, v, 4, 3, 55.1)
        med = fbm_periodic(u, v, 10, 2, 61.8)
        fine = value_noise_periodic(u, v, 32, 63.4)
        dark_slate = (0.228, 0.246, 0.282)   # sRGB lum ~0.245 (>= 0.18!)
        mid_slate = (0.286, 0.306, 0.341)    # #494E57 basalt target
        light_slate = (0.358, 0.382, 0.422)  # cool dusty slate highlight
        t = max(0.0, min(1.0, broad * 0.68 + med * 0.32))
        if t < 0.5:
            base = mix3(dark_slate, mid_slate, t * 2.0)
        else:
            base = mix3(mid_slate, light_slate, (t - 0.5) * 2.0)
        # Soft periodic volcanic vesicles / light mineral pits (restrained for matte 800p).
        grid = 8
        gx = (u * grid) % grid
        gy = (v * grid) % grid
        cx, cy = int(math.floor(gx)), int(math.floor(gy))
        pit = 0.0
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                ix = (cx + ox) % grid
                iy = (cy + oy) % grid
                if hash2(ix, iy, 88.2) < 0.66:
                    continue
                px = cx + ox + 0.25 + 0.5 * hash2(ix, iy, 12.1)
                py = cy + oy + 0.25 + 0.5 * hash2(ix, iy, 29.7)
                rad = 0.14 + 0.10 * hash2(ix, iy, 44.5)
                d = math.hypot(gx - px, gy - py) / rad
                if d < 1.0:
                    if hash2(ix, iy, 71.0) > 0.45:
                        pit -= 0.032 * (1.0 - d) ** 2
                    else:
                        pit += 0.042 * (1.0 - d) ** 2
        delta = pit + 0.026 * (fine - 0.5)
        r = max(0.19, min(0.48, base[0] + delta))
        g = max(0.20, min(0.50, base[1] + delta))
        b = max(0.23, min(0.54, base[2] + delta))
        return (r, g, b)

    painters = {
        "rock_granite.png": granite_px,
        "rock_sandstone.png": sandstone_px,
        "rock_basalt.png": basalt_px,
    }
    for name, fn in painters.items():
        img = bpy.data.images.new(name, size, size, alpha=False)
        buf = [0.0] * (size * size * 4)
        min_lum, max_lum, sum_lum = 1.0, 0.0, 0.0
        for y in range(size):
            v = y / size
            row = y * size
            for x in range(size):
                r, g, b = fn(x / size, v)
                lum = _srgb_lum((r, g, b))
                min_lum = min(min_lum, lum)
                max_lum = max(max_lum, lum)
                sum_lum += lum
                i = (row + x) * 4
                buf[i] = r
                buf[i + 1] = g
                buf[i + 2] = b
                buf[i + 3] = 1.0
        mean_lum = sum_lum / (size * size)
        if min_lum < 0.18 or max_lum > 0.88:
            raise RuntimeError(
                f"{name}: sRGB luminance out of art-direction [0.18..0.88]: "
                f"min={min_lum:.3f} max={max_lum:.3f}"
            )
        img.pixels.foreach_set(buf)
        img.file_format = "PNG"
        path = os.path.join(out_dir, name)
        img.filepath_raw = path
        img.save()
        img.reload()
        paths[name] = path
        print(f"wrote {path} (sRGB lum min={min_lum:.3f} mean={mean_lum:.3f} max={max_lum:.3f})")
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

    # 1. Deep bottom cut well below z = 0 so tilted/offset lobes still extend solidly
    # through the world Z = 0 ground plane before merge_lobes slices every lobe cleanly.
    z_floor = -(max(rx, ry) * 0.45 + 0.15)
    _bisect_solid(bm, Vector((0.0, 0.0, z_floor)), Vector((0.0, 0.0, -1.0)))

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


def _extrude_buried_root(
    bm: bmesh.types.BMesh,
    name: str,
    root_depth_m: float,
    root_flare: float,
) -> None:
    """Extrude a lobe's flat bottom cap downward into a continuous battered bedrock root."""
    bm.faces.ensure_lookup_table()
    bm.normal_update()
    lobe_z_min = min(v.co.z for v in bm.verts)
    bot_faces = [
        f
        for f in bm.faces
        if f.normal.z < -0.9 and all(abs(v.co.z - lobe_z_min) < 1e-3 for v in f.verts)
    ]
    if not bot_faces:
        raise RuntimeError(
            f"{name}: lobe missing flat bottom cap at z={lobe_z_min:.3f} before root extrusion"
        )
    # Snap ground-contact ring cleanly to exact Z=0 if this lobe already sits on Z=0.
    if abs(lobe_z_min) < 1e-3:
        for f in bot_faces:
            for v in f.verts:
                v.co.z = 0.0

    res = bmesh.ops.extrude_face_region(bm, geom=bot_faces)
    ext_verts = [g for g in res["geom"] if isinstance(g, bmesh.types.BMVert)]
    if not ext_verts:
        raise RuntimeError(f"{name}: extrude_face_region produced no vertices")

    # Delete any remaining original cap faces so no internal diaphragm remains.
    stale_caps = [f for f in bot_faces if f.is_valid]
    if stale_caps:
        bmesh.ops.delete(bm, geom=stale_caps, context="FACES_ONLY")

    # Slightly flare the bottom ring outward around the lobe's footprint centroid so
    # the silhouette flows continuously through Z=0 with a natural bedrock batter.
    lx = sum(v.co.x for v in ext_verts) / len(ext_verts)
    ly = sum(v.co.y for v in ext_verts) / len(ext_verts)
    for v in ext_verts:
        v.co.x = lx + (v.co.x - lx) * root_flare
        v.co.y = ly + (v.co.y - ly) * root_flare
        v.co.z = -root_depth_m

    # Verify closed 2-manifold topology (no holes and no internal diaphragm).
    non_manifold = sum(1 for e in bm.edges if len(e.link_faces) != 2)
    if non_manifold != 0:
        raise RuntimeError(f"{name}: buried root lobe has {non_manifold} non-manifold edges")


def merge_lobes(
    name: str,
    lobes: list[bmesh.types.BMesh],
    target_height_m: float | None = None,
    root_depth_m: float = 0.0,
    root_flare: float = 1.10,
) -> bpy.types.Object:
    """Combine rock lobes into one mesh, keep ground contact at Z = 0, and extrude buried root."""
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    # Slice every lobe cleanly across its full horizontal cross-section at world Z = 0.0
    # so tilted/offset lobes sit 100% flush with zero floating lips or bottom-bevel notches.
    for lobe in lobes:
        _bisect_solid(lobe, Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, -1.0)))
        bmesh.ops.remove_doubles(lobe, verts=lobe.verts[:], dist=1e-4)
        bmesh.ops.recalc_face_normals(lobe, faces=lobe.faces[:])

    z_min = min(v.co.z for lobe in lobes for v in lobe.verts)
    for lobe in lobes:
        bmesh.ops.translate(lobe, verts=lobe.verts[:], vec=Vector((0.0, 0.0, -z_min)))

    # Optional uniform scale to hit exact above-ground target height.
    if target_height_m is not None:
        z_max = max(v.co.z for lobe in lobes for v in lobe.verts)
        if z_max > 1e-4:
            s = target_height_m / z_max
            for lobe in lobes:
                bmesh.ops.scale(lobe, vec=Vector((s, s, s)), verts=lobe.verts[:])

    # Centre above-ground footprint in X and Y, keeping ground contact at Z = 0.0.
    xs = [v.co.x for lobe in lobes for v in lobe.verts]
    ys = [v.co.y for lobe in lobes for v in lobe.verts]
    zs = [v.co.z for lobe in lobes for v in lobe.verts]
    cx = 0.5 * (min(xs) + max(xs))
    cy = 0.5 * (min(ys) + max(ys))
    cz = min(zs)
    for lobe in lobes:
        bmesh.ops.translate(lobe, verts=lobe.verts[:], vec=Vector((-cx, -cy, -cz)))

    # Extrude each lobe's Z=0 base solidly below Z=0 into a buried bedrock root.
    combined = bmesh.new()
    for lobe in lobes:
        if root_depth_m > 0.0:
            _extrude_buried_root(lobe, name, root_depth_m, root_flare)
        bmesh.ops.triangulate(lobe, faces=lobe.faces[:])
        bmesh.ops.recalc_face_normals(lobe, faces=lobe.faces[:])
        tmp = bpy.data.meshes.new("_tmp_lobe")
        lobe.to_mesh(tmp)
        lobe.free()
        combined.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)

    # Flat shading keeps crisp cleavage planes and bevel highlights (never smooth-egg).
    for f in combined.faces:
        f.smooth = False

    combined.to_mesh(mesh)
    combined.free()
    mesh.update()
    return obj


def build_archetypes() -> list[tuple[str, bpy.types.Object, float, float]]:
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

    built: list[tuple[str, bpy.types.Object, float, float]] = []
    for shape_id, lobes, target_h in specs:
        root_depth_m = 0.50 if shape_id == "cobble" else 1.60
        root_flare = 1.08 if shape_id == "cobble" else 1.10
        obj = merge_lobes(
            f"pp_rock_{shape_id}",
            lobes,
            target_height_m=target_h,
            root_depth_m=root_depth_m,
            root_flare=root_flare,
        )
        tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
        xs = [v.co.x for v in obj.data.vertices]
        ys = [v.co.y for v in obj.data.vertices]
        zs = [v.co.z for v in obj.data.vertices]
        print(
            f"shape={shape_id:8s} tris={tris:4d} "
            f"size=({max(xs)-min(xs):.2f} x {max(ys)-min(ys):.2f} x {max(zs)-min(zs):.2f} m) "
            f"z=[{min(zs):.2f}..{max(zs):.2f}]"
        )
        built.append((shape_id, obj, target_h, root_depth_m))
    return built


def build_cliffs() -> list[tuple[str, str, str, bpy.types.Object, float, float, tuple[int, int]]]:
    """Build 4 massive interlocking cliff buttress outcrops for switchbacks and gorges.

    Each cliff uses deeply overlapping fracture lobes sharing a broad continuous
    base so it reads as one solid geological cliff face rather than separated
    pillars. Returns `(asset_id, rock_type, tex_name, obj, (tri_min, tri_max))`.
    """
    specs = [
        # 1. pp_cliff_granite_a: ~8.2 m tall angular alpine cliff buttress (260-450 tris).
        (
            "pp_cliff_granite_a",
            "granite",
            "rock_granite.png",
            [
                # Tall primary angular cliff face with steep diagonal cleavage
                build_rock_lobe(
                    131,
                    (3.35, 2.55, 8.60),
                    7,
                    4,
                    4,
                    taper_tilt=(0.12, 0.30),
                    bevel_width=0.10,
                    offset=(-0.30, 0.20, 0.0),
                    rot_deg=(3.0, -6.0, 12.0),
                ),
                # Deeply fused mid-height flanking buttress shoulder (~5.6 m)
                build_rock_lobe(
                    139,
                    (2.85, 2.25, 5.80),
                    6,
                    3,
                    3,
                    taper_tilt=(0.14, 0.32),
                    bevel_width=0.09,
                    offset=(1.45, -0.30, -0.10),
                    rot_deg=(-2.0, 6.0, -22.0),
                ),
                # Broad grounded lower talus/buttress apron (~3.4 m) anchoring the base
                build_rock_lobe(
                    149,
                    (3.10, 2.35, 3.60),
                    6,
                    3,
                    2,
                    taper_tilt=(0.18, 0.40),
                    bevel_width=0.08,
                    offset=(-1.35, -0.75, -0.08),
                    rot_deg=(3.0, -4.0, 38.0),
                ),
            ],
            8.20,
            (300, 520),
        ),
        # 2. pp_cliff_granite_b: ~11.2 m tall stepped rocky outcrop wall (320-550 tris).
        (
            "pp_cliff_granite_b",
            "granite",
            "rock_granite.png",
            [
                # Primary massive alpine cliff bastion (~11.2 m)
                build_rock_lobe(
                    163,
                    (4.10, 2.95, 11.40),
                    7,
                    4,
                    4,
                    taper_tilt=(0.10, 0.28),
                    bevel_width=0.12,
                    offset=(-0.80, 0.35, 0.0),
                    rot_deg=(2.0, -5.0, 8.0),
                ),
                # Tightly interlocked right cliff escarpment wing (~8.2 m)
                build_rock_lobe(
                    173,
                    (3.65, 2.65, 8.50),
                    7,
                    3,
                    3,
                    taper_tilt=(0.12, 0.30),
                    bevel_width=0.11,
                    offset=(1.95, -0.10, -0.10),
                    rot_deg=(-3.0, 4.0, -16.0),
                ),
                # Projecting stepped prow ledge (~5.8 m) fused into front face
                build_rock_lobe(
                    181,
                    (3.15, 2.40, 6.00),
                    6,
                    3,
                    2,
                    taper_tilt=(0.15, 0.34),
                    bevel_width=0.095,
                    offset=(0.15, -1.25, -0.08),
                    rot_deg=(4.0, 3.0, 28.0),
                ),
                # Broad lower flank bench (~4.2 m) grounding the left wall cleanly
                build_rock_lobe(
                    191,
                    (3.20, 2.45, 4.40),
                    6,
                    2,
                    2,
                    taper_tilt=(0.16, 0.38),
                    bevel_width=0.09,
                    offset=(-2.95, -0.45, -0.08),
                    rot_deg=(-2.0, -4.0, -34.0),
                ),
            ],
            11.20,
            (380, 650),
        ),
        # 3. pp_cliff_granite_c: clone of granite_b, tweaked into a split-crown granite face.
        (
            "pp_cliff_granite_c",
            "granite",
            "rock_granite.png",
            [
                # Primary bastion, a little shorter and more upright than granite_b
                build_rock_lobe(
                    263,
                    (3.70, 2.70, 10.20),
                    7,
                    4,
                    4,
                    taper_tilt=(0.11, 0.26),
                    bevel_width=0.11,
                    offset=(-0.35, 0.15, 0.0),
                    rot_deg=(1.0, -8.0, -4.0),
                ),
                # Left split-crown shoulder
                build_rock_lobe(
                    271,
                    (3.05, 2.35, 7.40),
                    7,
                    3,
                    3,
                    taper_tilt=(0.13, 0.31),
                    bevel_width=0.10,
                    offset=(-2.15, -0.20, -0.08),
                    rot_deg=(-2.0, 5.0, 18.0),
                ),
                # Right broken prow
                build_rock_lobe(
                    281,
                    (2.85, 2.20, 6.40),
                    6,
                    3,
                    2,
                    taper_tilt=(0.14, 0.33),
                    bevel_width=0.095,
                    offset=(1.85, -0.85, -0.10),
                    rot_deg=(3.0, -3.0, -24.0),
                ),
                # Low grounding bench
                build_rock_lobe(
                    293,
                    (3.40, 2.50, 3.90),
                    6,
                    2,
                    2,
                    taper_tilt=(0.17, 0.36),
                    bevel_width=0.09,
                    offset=(0.40, 0.55, -0.08),
                    rot_deg=(-3.0, 2.0, 32.0),
                ),
            ],
            10.40,
            (380, 680),
        ),
        # 4. pp_cliff_sandstone_a: ~9.2 m tall terraced desert sandstone cliff buttress (300-500 tris).
        (
            "pp_cliff_sandstone_a",
            "sandstone",
            "rock_sandstone.png",
            [
                # Broad lower canyon terrace bench (~3.3 m flat-topped)
                build_rock_lobe(
                    211,
                    (4.75, 3.25, 3.40),
                    7,
                    2,
                    2,
                    flat_top=True,
                    taper_tilt=(0.06, 0.20),
                    bevel_width=0.09,
                    offset=(0.35, -0.45, 0.0),
                    rot_deg=(1.0, -1.0, 6.0),
                ),
                # Mid-lower stepped mesa tier (~5.8 m flat-topped)
                build_rock_lobe(
                    223,
                    (3.85, 2.75, 5.95),
                    7,
                    2,
                    2,
                    flat_top=True,
                    taper_tilt=(0.05, 0.18),
                    bevel_width=0.095,
                    offset=(-0.85, 0.20, -0.05),
                    rot_deg=(-1.0, 1.0, -10.0),
                ),
                # Upper stepped mesa shoulder (~7.7 m flat-topped)
                build_rock_lobe(
                    233,
                    (3.05, 2.30, 7.90),
                    6,
                    2,
                    2,
                    flat_top=True,
                    taper_tilt=(0.05, 0.16),
                    bevel_width=0.095,
                    offset=(1.05, 0.45, -0.05),
                    rot_deg=(1.0, -1.0, 16.0),
                ),
                # Broad flat-topped crown mesa cap (~9.2 m plateau, no narrow stub)
                build_rock_lobe(
                    241,
                    (2.85, 2.25, 9.45),
                    6,
                    1,
                    2,
                    flat_top=True,
                    taper_tilt=(0.04, 0.15),
                    bevel_width=0.095,
                    offset=(-0.25, 0.55, -0.05),
                    rot_deg=(-0.8, 0.8, -6.0),
                ),
            ],
            9.20,
            (380, 680),
        ),
    ]

    built: list[tuple[str, str, str, bpy.types.Object, float, float, tuple[int, int]]] = []
    cliff_root_depth_m = 5.50
    cliff_root_flare = 1.10
    for asset_id, rock_type, tex_name, lobes, target_h, tri_budget in specs:
        obj = merge_lobes(
            f"_tpl_{asset_id}",
            lobes,
            target_height_m=target_h,
            root_depth_m=cliff_root_depth_m,
            root_flare=cliff_root_flare,
        )
        tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
        xs = [v.co.x for v in obj.data.vertices]
        ys = [v.co.y for v in obj.data.vertices]
        zs = [v.co.z for v in obj.data.vertices]
        print(
            f"cliff={asset_id:22s} tris={tris:4d} "
            f"size=({max(xs)-min(xs):.2f} x {max(ys)-min(ys):.2f} x {max(zs)-min(zs):.2f} m) "
            f"z=[{min(zs):.2f}..{max(zs):.2f}]"
        )
        built.append((asset_id, rock_type, tex_name, obj, target_h, cliff_root_depth_m, tri_budget))
    return built


def assign_uvs(obj: bpy.types.Object, rock_type: str, is_cliff: bool = False) -> None:
    """Seam-free triplanar UVs per face; sandstone keeps V strictly horizontal (world Z)."""
    mesh = obj.data
    if not mesh.uv_layers:
        mesh.uv_layers.new(name="UVMap")
    uv_data = mesh.uv_layers.active.data
    if is_cliff:
        uv_scale = 0.18
        v_scale = 0.22 if rock_type == "sandstone" else uv_scale
    else:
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
    """Biome-aware grounding AO near Z=0 & down buried root + upward-facet lift for matte lighting."""
    mesh = obj.data
    for layer in list(mesh.color_attributes):
        mesh.color_attributes.remove(layer)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0
    zs = [v.co.z for v in mesh.vertices]
    z_min, z_max = min(zs), max(zs)
    above_span = max(z_max, 1e-6)
    root_depth = max(-z_min, 1e-6)

    # Keep above-ground ridge highlight threshold identical to pre-root meshes.
    above_areas = sorted(p.area for p in mesh.polygons if p.center.z >= -1e-4)
    bevel_thresh = above_areas[len(above_areas) // 3] if above_areas else 0.0

    for poly in mesh.polygons:
        fn = poly.normal
        is_buried = poly.center.z < -1e-4
        # Subtle stylized facet differentiation: top planes catch slightly brighter sky bounce,
        # narrow chamfer bevels along exposed ridges get a crisp painterly edge highlight.
        edge_lift = 0.08 if (not is_buried and poly.area <= bevel_thresh and fn.z > -0.1) else 0.0
        sky_lift = 0.96 + edge_lift + 0.08 * max(0.0, fn.z - 0.30) - 0.22 * max(0.0, -fn.z)
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            r = g = b = sky_lift
            if co.z < 0.0:
                # Continuous ground-contact AO darkening from Z=0 down the buried bedrock root
                # while keeping linear values >= 0.55 so steep downhill faces never crush black.
                d = min(1.0, -co.z / root_depth)
                u = 1.0 + 0.45 * (d ** 0.85)
            else:
                t = co.z / above_span
                u = (1.0 - t / 0.22) ** 1.35 if t < 0.22 else 0.0
            if u > 0.0:
                if rock_type == "granite":
                    # Clean cool slate grounding AO at base (no olive-green mud).
                    r *= 1.0 - 0.20 * u
                    g *= 1.0 - 0.17 * u
                    b *= 1.0 - 0.12 * u
                elif rock_type == "sandstone":
                    # Warm canyon-clay shadow grounding at desert base.
                    r *= 1.0 - 0.16 * u
                    g *= 1.0 - 0.21 * u
                    b *= 1.0 - 0.24 * u
                else:
                    # Clean cool charcoal-slate grounding for basalt.
                    r *= 1.0 - 0.17 * u
                    g *= 1.0 - 0.16 * u
                    b *= 1.0 - 0.12 * u
            layer.data[li].color = (
                max(0.55, min(1.0, r)),
                max(0.55, min(1.0, g)),
                max(0.55, min(1.0, b)),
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
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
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


def _make_simple_mat(
    name: str,
    rgba: tuple[float, float, float, float],
    alpha: float = 1.0,
) -> bpy.types.Material:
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


def _add_slope_plane(
    x0: float,
    x1: float,
    y_half: float,
    z_at_x,
    mat: bpy.types.Material,
    name: str,
) -> bpy.types.Object:
    """Create a tilted plane spanning [x0..x1] x [-y_half..+y_half] at height z_at_x(x)."""
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    z0, z1 = z_at_x(x0), z_at_x(x1)
    verts = [
        (x0, -y_half, z0),
        (x1, -y_half, z1),
        (x1, y_half, z1),
        (x0, y_half, z0),
    ]
    mesh.from_pydata(verts, [], [(0, 1, 2, 3)])
    mesh.update()
    obj.data.materials.append(mat)
    return obj


def _add_slope_edge_bar(
    x0: float,
    x1: float,
    y_pos: float,
    z_at_x,
    thickness: float,
    mat: bpy.types.Material,
    name: str,
) -> bpy.types.Object:
    """Crisp thin datum bar tracing a ground or 35-degree slope line along the front edge."""
    z0, z1 = z_at_x(x0), z_at_x(x1)
    cx = 0.5 * (x0 + x1)
    cz = 0.5 * (z0 + z1)
    dx = x1 - x0
    dz = z1 - z0
    length = math.hypot(dx, dz)
    angle = math.atan2(dz, dx)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx, y_pos, cz))
    bar = bpy.context.active_object
    bar.name = name
    bar.scale = (length, thickness, thickness)
    bar.rotation_euler = (0.0, -angle, 0.0)
    bar.visible_shadow = False
    bar.data.materials.append(mat)
    return bar


def render_sheet(
    objects: list[bpy.types.Object],
    out_path: str,
    res_x: int,
    res_y: int,
    elev_factor: float = 0.38,
    bg_rgb: tuple[float, float, float] = (0.56, 0.62, 0.68),
    translucent_ground: bool = False,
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
    if not translucent_ground:
        mn.z = max(mn.z, 0.0)
    centre = (mn + mx) * 0.5
    span = mx - mn

    scene = bpy.context.scene
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    world = scene.world or bpy.data.worlds.new("Preview")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (*bg_rgb, 1.0)
        bg.inputs[1].default_value = 0.85

    extras: list[bpy.types.Object] = []
    # Ground plane at Z = 0.0 m (translucent option reveals buried bedrock roots).
    plane_w = max(span.x * 1.25, 10.0) if translucent_ground else max(span.x, span.y) * 4.0
    plane_d = max(span.y * 2.2, 5.0) if translucent_ground else max(span.x, span.y) * 4.0
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(centre.x, centre.y, 0.0))
    ground = bpy.context.active_object
    ground.scale = (plane_w, plane_d, 1.0)
    if translucent_ground:
        ground.data.materials.append(_make_simple_mat("MeadowDatum", (0.30, 0.44, 0.25, 1.0), alpha=0.44))
        datum_mat = _make_simple_mat("DatumLine", (0.94, 0.97, 1.0, 1.0), alpha=0.95)
        extras.append(
            _add_slope_edge_bar(
                centre.x - 0.5 * plane_w,
                centre.x + 0.5 * plane_w,
                centre.y - 0.5 * plane_d + 0.04,
                lambda _x: 0.0,
                0.045,
                datum_mat,
                "Z0DatumLine",
            )
        )
    else:
        ground.data.materials.append(_make_simple_mat("Ground", (0.52, 0.55, 0.50, 1.0), alpha=1.0))
    extras.append(ground)

    # Morning alpine sun from front-left-above + soft front fill.
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.95, 0.86)
    sun.rotation_euler = (math.radians(48), 0.0, math.radians(-34))
    extras.append(sun)

    bpy.ops.object.light_add(type="AREA", location=(centre.x, mn.y - 14.0, centre.z + 6.0))
    fill = bpy.context.active_object
    fill.data.energy = 380.0
    fill.data.size = 18.0
    fill.rotation_euler = (math.radians(70), 0.0, 0.0)
    extras.append(fill)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.10
    proj_h = (span.z * 0.95 + span.y * elev_factor) * 1.30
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
    extras.append(cam)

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

    for ob in extras:
        bpy.data.objects.remove(ob, do_unlink=True)


def render_cliffs_preview(
    cliffs: list[tuple[str, str, str, bpy.types.Object, float, float, tuple[int, int]]],
    archetypes: list[tuple[str, bpy.types.Object, float, float]],
    textures: dict[str, str],
    out_path: str,
) -> None:
    """Render pp_cliffs.png with BOTH a translucent Z=0 datum plane AND a 35-degree hillside test."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    created: list[bpy.types.Object] = []
    framed: list[bpy.types.Object] = []

    # --- Left panel: 4 cliff buttresses + 1.8 m scale post on translucent Z = 0 datum plane ---
    cliff_x = (-24.0, -14.5, -5.0, 4.2)
    cliff_rot = (-20.0, -14.0, -18.0, -24.0)
    post = add_reference_post(-26.4)
    created.append(post)
    framed.append(post)

    cliff_map: dict[str, tuple[str, str, bpy.types.Object]] = {}
    for idx, (asset_id, rock_type, tex_name, base_obj, _, _, _) in enumerate(cliffs):
        cliff_map[asset_id] = (rock_type, tex_name, base_obj)
        dup = base_obj.copy()
        dup.data = base_obj.data.copy()
        dup.name = f"preview_{asset_id}"
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        dup.location = (cliff_x[idx], 0.0, 0.0)
        dup.rotation_euler.z = math.radians(cliff_rot[idx])
        assign_uvs(dup, rock_type, is_cliff=True)
        paint_vertex_colors(dup, rock_type)
        dup.data.materials.clear()
        dup.data.materials.append(make_material(f"Cliff_{asset_id}", textures[tex_name]))
        created.append(dup)
        framed.append(dup)

    flat_mat = _make_simple_mat("FlatDatumZ0", (0.28, 0.44, 0.24, 1.0), alpha=0.42)
    datum_mat = _make_simple_mat("DatumLineWhite", (0.95, 0.98, 1.0, 1.0), alpha=0.95)
    created.append(_add_slope_plane(-28.5, 7.8, 5.8, lambda _x: 0.0, flat_mat, "FlatGroundZ0"))
    created.append(_add_slope_edge_bar(-28.5, 7.8, -5.75, lambda _x: 0.0, 0.14, datum_mat, "FlatDatumBar"))

    # --- Right panel: 35-degree sloped hillside reference with upright cliff + boulders + cobble ---
    tan35 = math.tan(math.radians(35.0))
    slope_x0, slope_x1 = 10.5, 31.5

    def slope_z(x: float) -> float:
        return 1.2 + (20.5 - x) * tan35

    slope_mat = _make_simple_mat("Slope35Hillside", (0.36, 0.48, 0.26, 1.0), alpha=0.58)
    slope_bar_mat = _make_simple_mat("Slope35Bar", (0.98, 0.86, 0.34, 1.0), alpha=0.95)
    slope_plane = _add_slope_plane(slope_x0, slope_x1, 5.8, slope_z, slope_mat, "Slope35Ground")
    created.append(slope_plane)
    framed.append(slope_plane)
    created.append(
        _add_slope_edge_bar(slope_x0, slope_x1, -5.75, slope_z, 0.14, slope_bar_mat, "Slope35DatumBar")
    )

    arch_map = {sid: ob for sid, ob, _, _ in archetypes}
    slope_props: list[tuple[str, bpy.types.Object, str, str, bool, float, float]] = [
        # (name, src_obj, rock_type, tex_name, is_cliff, x_pos, yaw_deg)
        ("slope_cliff_sand", cliff_map["pp_cliff_sandstone_a"][2], "sandstone", "rock_sandstone.png", True, 15.8, -22.0),
        ("slope_rock_crag", arch_map["crag"], "granite", "rock_granite.png", False, 22.8, -18.0),
        ("slope_rock_block_a", arch_map["block_a"], "granite", "rock_granite.png", False, 26.2, 24.0),
        ("slope_rock_cobble", arch_map["cobble"], "basalt", "rock_basalt.png", False, 29.0, -12.0),
    ]
    for pname, src_ob, rtype, tname, is_cl, xpos, yaw in slope_props:
        dup = src_ob.copy()
        dup.data = src_ob.data.copy()
        dup.name = pname
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        dup.location = (xpos, 0.0, slope_z(xpos))
        dup.rotation_euler.z = math.radians(yaw)
        assign_uvs(dup, rtype, is_cliff=is_cl)
        paint_vertex_colors(dup, rtype)
        dup.data.materials.clear()
        dup.data.materials.append(make_material(f"SlopeMat_{pname}", textures[tname]))
        created.append(dup)
        framed.append(dup)

    bpy.context.view_layer.update()
    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for ob in framed:
        for v in ob.data.vertices:
            w = ob.matrix_world @ v.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    centre = (mn + mx) * 0.5
    span = mx - mn

    res_x, res_y = 2200, 920
    scene = bpy.context.scene
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    world = scene.world or bpy.data.worlds.new("Preview")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.60, 0.71, 0.82, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.95, 0.86)
    sun.rotation_euler = (math.radians(48), 0.0, math.radians(-30))
    created.append(sun)

    bpy.ops.object.light_add(type="AREA", location=(centre.x, -36.0, centre.z + 10.0))
    fill = bpy.context.active_object
    fill.data.energy = 2400.0
    fill.data.size = 36.0
    fill.data.color = (0.86, 0.93, 1.0)
    fill.rotation_euler = (math.radians(74), 0.0, 0.0)
    created.append(fill)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    elev_factor = 0.14
    width = span.x * 1.07
    proj_h = (span.z * 1.04 + span.y * elev_factor) * 1.18
    vis_h = width * res_y / res_x
    if vis_h < proj_h:
        width = proj_h * res_x / res_y
    cam.data.ortho_scale = width
    dist = max(span.x, span.y, span.z) * 2.2 + 24.0
    cam.location = centre + Vector((0.0, -dist, dist * elev_factor))
    forward = (centre - cam.location).normalized()
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()
    cam.data.clip_start = 0.1
    cam.data.clip_end = dist * 6.0
    scene.camera = cam
    created.append(cam)

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 36
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {eng}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    for ob in created:
        bpy.data.objects.remove(ob, do_unlink=True)


def _read_accessor(doc: dict, blob: bytes, acc_idx: int) -> list:
    """Decode any glTF accessor (SCALAR or VEC2/VEC3/VEC4) from the binary buffer."""
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    ctype = acc["componentType"]
    fmt_map = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
    ncomp_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    fmt_char, comp_bytes = fmt_map[ctype]
    ncomp = ncomp_map[acc["type"]]
    stride = bv.get("byteStride") or (ncomp * comp_bytes)
    normalized = bool(acc.get("normalized", False))
    norm_div = 65535.0 if (normalized and ctype == 5123) else (255.0 if (normalized and ctype == 5121) else 1.0)
    out = []
    pack_fmt = f"<{ncomp}{fmt_char}"
    for i in range(acc["count"]):
        vals = struct.unpack_from(pack_fmt, blob, start + i * stride)
        if norm_div != 1.0:
            vals = tuple(v / norm_div for v in vals)
        out.append(vals[0] if ncomp == 1 else vals)
    return out


def export_gltf(obj: bpy.types.Object, out_id: str, tex_name: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{out_id}.gltf")
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)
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

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["name"] = "Rock"
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


def inspect_gltf(
    path: str,
    expected_y_min: float,
    expected_y_max: float,
) -> dict:
    """Verify glTF bounds, PBR contract, linear COLOR_0, zero node transforms, and outward normals."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    # Zero node transforms
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            if k in node:
                raise RuntimeError(f"{path}: unexpected node transform '{k}'")

    # PBR matte opaque contract
    if "KHR_materials_specular" not in doc.get("extensionsUsed", []):
        raise RuntimeError(f"{path}: missing KHR_materials_specular in extensionsUsed")
    for mat in doc.get("materials", []):
        pbr = mat.get("pbrMetallicRoughness", {})
        if mat.get("alphaMode") != "OPAQUE":
            raise RuntimeError(f"{path}: alphaMode != OPAQUE ({mat.get('alphaMode')})")
        if mat.get("doubleSided") is not False:
            raise RuntimeError(f"{path}: doubleSided must be False")
        if pbr.get("metallicFactor") != 0.0 or pbr.get("roughnessFactor") != 0.96:
            raise RuntimeError(f"{path}: bad PBR factors {pbr}")
        spec = mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor")
        if spec != 0.0:
            raise RuntimeError(f"{path}: KHR_materials_specular.specularFactor != 0.0 ({spec})")

    prim = doc["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]
    has_c0 = "COLOR_0" in attrs
    has_c1 = "COLOR_1" in attrs
    if not has_c0 or has_c1:
        raise RuntimeError(f"{path}: bad vertex color slots has_c0={has_c0} has_c1={has_c1}")

    positions = _read_accessor(doc, blob, attrs["POSITION"])
    normals = _read_accessor(doc, blob, attrs["NORMAL"])
    indices = _read_accessor(doc, blob, prim["indices"])
    colors = _read_accessor(doc, blob, attrs["COLOR_0"])

    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    for x, y, z in positions:
        mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
        maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
        max_r = max(max_r, math.hypot(x, z))
    size = [maxs[i] - mins[i] for i in range(3)]
    tris = len(indices) // 3

    c0_min = min(min(c[:3]) for c in colors)
    c0_max = max(max(c[:3]) for c in colors)
    if c0_min < 0.50 or c0_min > 0.92 or (c0_max - c0_min) < 0.04:
        raise RuntimeError(
            f"{path}: bad linear COLOR_0 range [{c0_min:.3f}..{c0_max:.3f}]"
        )

    # Programmatic outward normal & positive enclosed volume verification in glTF Y-up space
    outward_ok = 0
    outward_total = 0
    signed_vol6 = 0.0
    for t in range(0, len(indices), 3):
        ia, ib, ic = indices[t], indices[t + 1], indices[t + 2]
        pa, pb, pc = Vector(positions[ia]), Vector(positions[ib]), Vector(positions[ic])
        geo_n = (pb - pa).cross(pc - pa)
        signed_vol6 += pa.dot(pb.cross(pc))
        if geo_n.length < 1e-8:
            continue
        avg_n = Vector(normals[ia]) + Vector(normals[ib]) + Vector(normals[ic])
        outward_total += 1
        if geo_n.dot(avg_n) > 0.0:
            outward_ok += 1
    if outward_total == 0 or outward_ok != outward_total:
        raise RuntimeError(f"{path}: outward normal mismatch {outward_ok}/{outward_total}")
    if signed_vol6 <= 0.0:
        raise RuntimeError(f"{path}: non-positive enclosed signed volume ({signed_vol6 / 6.0:.4f} m3)")

    # Verify exact buried bedrock root depth and preserved above-ground height
    if abs(mins[1] - expected_y_min) > 0.005:
        raise RuntimeError(f"{path}: aabb_min_m[1]={mins[1]:.4f} != expected {expected_y_min:.4f}")
    if abs(maxs[1] - expected_y_max) > 0.015:
        raise RuntimeError(f"{path}: aabb_max_m[1]={maxs[1]:.4f} != expected {expected_y_max:.4f}")

    return {
        "triangles": tris,
        "height_m": round(size[1], 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(v, 3) for v in mins],
        "aabb_size_m": [round(v, 3) for v in size],
        "c0_min": round(c0_min, 3),
        "c0_max": round(c0_max, 3),
        "outward_normals": f"{outward_ok}/{outward_total}",
        "signed_vol_m3": round(signed_vol6 / 6.0, 3),
    }


def main() -> int:
    do_export = "--export" in sys.argv or "--preview-only" not in sys.argv
    tex_dir = TEX_DIR if do_export else PREVIEW_TEX_DIR
    clear_scene()
    textures = paint_textures(tex_dir)
    archetypes = build_archetypes()
    cliffs = build_cliffs()

    if do_export:
        manifest_rows = []
        for shape_id, base_obj, target_h, root_depth_m in archetypes:
            for rock_type, tex_name in ROCK_TYPES:
                dup = base_obj.copy()
                dup.data = base_obj.data.copy()
                dup.name = f"pp_rock_{shape_id}_{rock_type}"
                bpy.context.collection.objects.link(dup)
                assign_uvs(dup, rock_type, is_cliff=False)
                paint_vertex_colors(dup, rock_type)
                dup.data.materials.clear()
                dup.data.materials.append(make_material("Rock", textures[tex_name]))
                path = export_gltf(dup, dup.name, tex_name)
                stats = inspect_gltf(path, expected_y_min=-root_depth_m, expected_y_max=target_h)
                print(
                    f"exported {dup.name:24s} tris={stats['triangles']:3d} "
                    f"h={stats['height_m']:.3f} ymin={stats['aabb_min_m'][1]:.3f} "
                    f"r={stats['footprint_radius_m']:.3f} c0=[{stats['c0_min']:.3f}..{stats['c0_max']:.3f}] "
                    f"normals={stats['outward_normals']} vol={stats['signed_vol_m3']:.2f}m3"
                )
                manifest_rows.append((dup.name, shape_id, rock_type, stats))
                bpy.data.objects.remove(dup, do_unlink=True)

        for asset_id, rock_type, tex_name, base_obj, target_h, root_depth_m, (tri_min, tri_max) in cliffs:
            dup = base_obj.copy()
            dup.data = base_obj.data.copy()
            dup.name = asset_id
            bpy.context.collection.objects.link(dup)
            assign_uvs(dup, rock_type, is_cliff=True)
            paint_vertex_colors(dup, rock_type)
            dup.data.materials.clear()
            dup.data.materials.append(make_material("Rock", textures[tex_name]))
            path = export_gltf(dup, asset_id, tex_name)
            stats = inspect_gltf(path, expected_y_min=-root_depth_m, expected_y_max=target_h)
            if not (tri_min <= stats["triangles"] <= tri_max):
                print(
                    f"WARNING {asset_id}: triangles={stats['triangles']} "
                    f"outside target [{tri_min}..{tri_max}]",
                    file=sys.stderr,
                )
            print(
                f"exported {asset_id:24s} tris={stats['triangles']:3d} "
                f"h={stats['height_m']:.3f} ymin={stats['aabb_min_m'][1]:.3f} "
                f"r={stats['footprint_radius_m']:.3f} c0=[{stats['c0_min']:.3f}..{stats['c0_max']:.3f}] "
                f"normals={stats['outward_normals']} vol={stats['signed_vol_m3']:.2f}m3"
            )
            manifest_rows.append((asset_id, "cliff", rock_type, stats))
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
    for _, ob, _, _ in archetypes:
        ob.hide_render = True
    for _, _, _, ob, _, _, _ in cliffs:
        ob.hide_render = True

    # 1) Single-row granite lineup with 1.8 m reference post + translucent Z=0 datum plane.
    lineup: list[bpy.types.Object] = []
    pitch_x = 3.55
    start_x = -0.5 * (len(archetypes) - 1) * pitch_x
    post = add_reference_post(start_x - 1.95)
    lineup.append(post)
    for col, (shape_id, base_obj, _, _) in enumerate(archetypes):
        dup = base_obj.copy()
        dup.data = base_obj.data.copy()
        dup.name = f"lineup_{shape_id}"
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        dup.location = (start_x + col * pitch_x, 0.0, 0.0)
        dup.rotation_euler.z = math.radians(-22.0)
        assign_uvs(dup, "granite", is_cliff=False)
        paint_vertex_colors(dup, "granite")
        dup.data.materials.clear()
        dup.data.materials.append(make_material(f"Granite_{shape_id}", textures["rock_granite.png"]))
        lineup.append(dup)
    render_sheet(
        lineup,
        os.path.join(PREVIEW_DIR, "pp_rocks_shapes.png"),
        1800,
        720,
        elev_factor=0.20,
        translucent_ground=True,
    )
    for ob in lineup:
        bpy.data.objects.remove(ob, do_unlink=True)

    # 2) Full 3x6 matrix: Granite (front), Sandstone (middle), Basalt (back).
    matrix_objs: list[bpy.types.Object] = []
    pitch_y = 4.2
    for row, (rock_type, tex_name) in enumerate(ROCK_TYPES):
        mat = make_material(f"Mat_{rock_type}", textures[tex_name])
        for col, (shape_id, base_obj, _, _) in enumerate(archetypes):
            dup = base_obj.copy()
            dup.data = base_obj.data.copy()
            dup.name = f"grid_{rock_type}_{shape_id}"
            dup.hide_render = False
            bpy.context.collection.objects.link(dup)
            dup.location = (start_x + col * pitch_x, (row - 1) * pitch_y, 0.0)
            dup.rotation_euler.z = math.radians(-20.0 + row * 12.0)
            assign_uvs(dup, rock_type, is_cliff=False)
            paint_vertex_colors(dup, rock_type)
            dup.data.materials.clear()
            dup.data.materials.append(mat)
            matrix_objs.append(dup)
    render_sheet(
        matrix_objs,
        os.path.join(PREVIEW_DIR, "pp_rocks_matrix.png"),
        1800,
        1080,
        elev_factor=0.58,
        translucent_ground=False,
    )
    for ob in matrix_objs:
        bpy.data.objects.remove(ob, do_unlink=True)

    # 3) Large cliff-buttress lineup (translucent Z=0 plane) + 35-degree hillside grounding check.
    render_cliffs_preview(
        cliffs,
        archetypes,
        textures,
        os.path.join(PREVIEW_DIR, "pp_cliffs.png"),
    )

    print("PP_ROCKS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
