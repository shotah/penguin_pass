# SPDX-License-Identifier: CC0-1.0
"""Coastal headland cliff crease A (`pp_cliff_coast_a`) + shared `rock_coast_headland.png`.

Spec (`docs/courses/coast-kit.md`):
- Target above-ground height: 14.8 m; footprint ~11.2 m diameter.
- Buried flared bedrock skirt to Blender Z = -5.50 m (glTF Y = -5.50 m).
- Triangle budget: 300-800 tris (high in cliff band).
- Stratified coastal crease with a steep sea-cut face and a landward shoulder,
  two clear bedding strata ledges, chamfered arêtes, and wet-dark toe.
- Authors shared 512x512 seamless matte `rock_coast_headland.png` anchored on
  Tidewater palette `#8A8176` (headland rock) and `#2C4558` (cool sea shadow).
- Smooth shading by default, selective sharp creases (~38 deg EDGE_SPLIT),
  linear COLOR_0 >= 0.27, albedo sRGB luma 0.18..0.88, closed outward manifold.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_cliff_coast_a.py"
"""

from __future__ import annotations

import json
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_cliff_coast_a"
TEX_NAME = "rock_coast_headland.png"
TEX_SIZE = 512

SKIRT_DEPTH_M = 5.50
SKIRT_FLARE = 1.12
TARGET_ABOVE_GROUND_M = 14.80
SHARP_ANGLE_DEG = 38.0
TRI_BUDGET_MIN = 300
TRI_BUDGET_MAX = 800

BEDDING_DIP_NORMAL = Vector((0.085, -0.060, 1.0)).normalized()


def clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else (hi if x > hi else x)


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0) if abs(e1 - e0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


def hash1(seed: float) -> float:
    v = math.sin(seed * 127.1 + 311.7) * 43758.5453123
    return v - math.floor(v)


def fbm3_scalar(x: float, y: float, z: float, salt: float) -> float:
    total = 0.0
    amp = 0.5
    norm = 0.0
    freq = 1.0
    for i in range(3):
        p = salt + i * 17.3
        v = (
            math.sin(x * freq * 1.7 + p) * math.cos(y * freq * 1.9 - p * 0.7)
            + math.sin(y * freq * 2.1 + z * freq * 1.3 + p * 1.3) * 0.7
            + math.cos(z * freq * 1.6 - x * freq * 1.4 + p * 0.4) * 0.5
        )
        total += amp * (0.5 + 0.5 * clamp(v / 2.2, -1.0, 1.0))
        norm += amp
        amp *= 0.5
        freq *= 2.03
    return total / norm


def _fbm_periodic_grid(n: int, fx: int, fy: int, octaves: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)
    acc = np.zeros((n, n), dtype=np.float32)
    amp, norm = 0.5, 0.0
    cx, cy = fx, fy
    for _ in range(octaves):
        grid = rng.random((cy, cx), dtype=np.float32)
        gx, gy = uu * cx, vv * cy
        x0 = np.floor(gx).astype(np.int32) % cx
        y0 = np.floor(gy).astype(np.int32) % cy
        x1, y1 = (x0 + 1) % cx, (y0 + 1) % cy
        tx, ty = gx - np.floor(gx), gy - np.floor(gy)
        sx = tx * tx * (3.0 - 2.0 * tx)
        sy = ty * ty * (3.0 - 2.0 * ty)
        a, b = grid[y0, x0], grid[y0, x1]
        c, d = grid[y1, x0], grid[y1, x1]
        val = (a * (1.0 - sx) + b * sx) * (1.0 - sy) + (c * (1.0 - sx) + d * sx) * sy
        acc += amp * val
        norm += amp
        amp *= 0.5
        cx *= 2
        cy *= 2
    return acc / norm


def _np_smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def ensure_coast_rock_texture(out_dir: str, force: bool = False) -> str:
    """Author shared seamless 512x512 matte `rock_coast_headland.png`.

    Anchored on Tidewater palette `#8A8176` (warm salt-weathered headland grey-taupe)
    with cool sea-spray shade recesses (`#54606A`) and pale sunlit quartz-feldspar
    cleavage facets (`#AEA496`). Broad graphic planes that stay calm at 1280x800.
    """
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, TEX_NAME)
    if not force and os.path.isfile(path):
        print(f"reusing existing {path}")
        return path

    n = TEX_SIZE
    broad = _fbm_periodic_grid(n, 3, 3, 3, seed=3101)
    med = _fbm_periodic_grid(n, 6, 6, 3, seed=3107)
    strata_h = _fbm_periodic_grid(n, 2, 7, 3, seed=3119)
    strata_fine = _fbm_periodic_grid(n, 3, 13, 2, seed=3137)
    joint_v = _fbm_periodic_grid(n, 8, 2, 3, seed=3163)
    lichen_f = _fbm_periodic_grid(n, 5, 5, 3, seed=3181)
    grain = _fbm_periodic_grid(n, 24, 24, 2, seed=3191)

    dark_rock = np.array([0.365, 0.388, 0.408], dtype=np.float32)   # cool sea-spray shade
    mid_rock = np.array([0.541, 0.506, 0.463], dtype=np.float32)    # #8A8176 headland rock
    lit_rock = np.array([0.675, 0.635, 0.578], dtype=np.float32)    # sunlit weathered stone

    t = np.clip(
        0.40 * broad + 0.28 * strata_h + 0.16 * joint_v + 0.10 * med + 0.06 * strata_fine,
        0.0,
        1.0,
    )
    rgb = np.where(
        t[..., None] < 0.48,
        dark_rock + (mid_rock - dark_rock) * (t[..., None] / 0.48),
        mid_rock + (lit_rock - mid_rock) * ((t[..., None] - 0.48) / 0.52),
    )

    # Broken horizontal coastal bedding fissures
    fissure = _np_smoothstep(0.30, 0.12, 0.64 * strata_h + 0.36 * strata_fine) * 0.40
    fissure_col = np.array([0.290, 0.330, 0.365], dtype=np.float32)
    rgb = rgb * (1.0 - fissure[..., None]) + fissure_col * fissure[..., None]

    # Subtle coastal ochre-olive sea-lichen patches (restrained, never busy)
    lichen_mask = _np_smoothstep(0.64, 0.84, 0.62 * lichen_f + 0.38 * broad) * 0.22
    lichen_col = np.array([0.530, 0.545, 0.415], dtype=np.float32)
    rgb = rgb * (1.0 - lichen_mask[..., None]) + lichen_col * lichen_mask[..., None]

    # Soft salt-bleached mineral streaks
    salt_w = _np_smoothstep(0.66, 0.88, 0.55 * joint_v + 0.45 * broad) * 0.16
    salt_col = np.array([0.745, 0.725, 0.685], dtype=np.float32)
    rgb = rgb * (1.0 - salt_w[..., None]) + salt_col * salt_w[..., None]

    rgb *= (0.975 + 0.050 * (grain - 0.5))[..., None]
    rgb = np.clip(rgb, 0.0, 1.0)

    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    lmin, lmean, lmax = float(luma.min()), float(luma.mean()), float(luma.max())
    if lmin < 0.18 or lmax > 0.88:
        raise RuntimeError(f"{TEX_NAME}: sRGB luma [{lmin:.3f}..{lmax:.3f}] outside 0.18..0.88")

    rgba = np.ones((n, n, 4), dtype=np.float32)
    rgba[..., :3] = rgb
    tmp_path = path + f".{os.getpid()}.tmp.png"
    img = bpy.data.images.new(TEX_NAME, n, n, alpha=False)
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = tmp_path
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp_path, path)
    print(f"wrote {path} ({n}x{n}, sRGB luma [{lmin:.3f}..{lmax:.3f}] mean={lmean:.3f})")
    return path


def _bisect_solid(bm: bmesh.types.BMesh, plane_co: Vector, plane_no: Vector) -> None:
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
    taper_tilt: tuple[float, float],
    terrace_top: bool = True,
    custom_planes: list[tuple[Vector, Vector]] | None = None,
    bevel_width: float = 0.14,
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bmesh.types.BMesh:
    rx, ry, rz = radii
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=max(rx, ry, rz) * 4.4)
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector((0.0, 0.0, rz * 0.45)))

    z_floor = -(max(rx, ry) * 0.50 + 0.30)
    _bisect_solid(bm, Vector((0.0, 0.0, z_floor)), Vector((0.0, 0.0, -1.0)))

    for i in range(side_cuts):
        base_ang = (i / side_cuts) * math.tau
        jitter = (hash1(seed * 17.3 + i * 5.1) - 0.5) * (math.tau / side_cuts) * 0.52
        ang = base_ang + jitter
        tilt = taper_tilt[0] + (taper_tilt[1] - taper_tilt[0]) * hash1(seed * 23.1 + i * 7.7)
        n = Vector(
            (math.cos(ang) * math.cos(tilt), math.sin(ang) * math.cos(tilt), math.sin(tilt))
        ).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = r_dir * (0.78 + 0.26 * hash1(seed * 31.7 + i * 11.3))
        _bisect_solid(bm, n * d + Vector((0.0, 0.0, rz * 0.20)), n)

    if terrace_top:
        jx = (hash1(seed * 41.2) - 0.5) * 0.06
        jy = (hash1(seed * 43.8) - 0.5) * 0.06
        top_n = (BEDDING_DIP_NORMAL + Vector((jx, jy, 0.0))).normalized()
        _bisect_solid(bm, Vector((0.0, 0.0, rz)), top_n)

    if custom_planes:
        for p_co, p_no in custom_planes:
            _bisect_solid(bm, p_co, p_no)

    for i in range(top_cuts):
        ang = hash1(seed * 53.9 + i * 13.7) * math.tau
        elev = 0.52 + 0.44 * hash1(seed * 59.1 + i * 17.3)
        n = Vector(
            (math.cos(ang) * math.cos(elev), math.sin(ang) * math.cos(elev), math.sin(elev))
        ).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = (r_dir * math.cos(elev) + rz * math.sin(elev)) * (
            0.76 + 0.18 * hash1(seed * 67.3 + i * 19.1)
        )
        _bisect_solid(bm, n * d, n)

    for i in range(chip_cuts):
        ang = hash1(seed * 83.3 + i * 29.1) * math.tau
        elev = 0.20 + 0.62 * hash1(seed * 89.7 + i * 31.3)
        n = Vector(
            (math.cos(ang) * math.cos(elev), math.sin(ang) * math.cos(elev), math.sin(elev))
        ).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = (r_dir * math.cos(elev) + rz * math.sin(elev)) * (
            0.80 + 0.20 * hash1(seed * 97.1 + i * 37.9)
        )
        _bisect_solid(bm, n * d, n)

    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.05)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])

    if bevel_width > 0.0:
        bm.normal_update()
        min_ang = math.radians(34.0)
        ridge_edges = [
            e
            for e in bm.edges
            if len(e.link_faces) == 2
            and e.calc_face_angle(0.0) > min_ang
            and e.calc_length() > bevel_width * 2.2
            and all(v.co.z > z_floor + 0.25 for v in e.verts)
        ]
        if ridge_edges:
            bmesh.ops.bevel(
                bm,
                geom=ridge_edges,
                offset=bevel_width,
                offset_type="OFFSET",
                segments=1,
                profile=0.5,
                affect="EDGES",
                clamp_overlap=True,
            )
            bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.03)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    rot_m = Euler(tuple(math.radians(a) for a in rot_deg), "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=Matrix.Translation(Vector(offset)) @ rot_m, verts=bm.verts[:])
    return bm


def _extrude_buried_skirt(bm: bmesh.types.BMesh, name: str, depth_m: float, flare: float) -> None:
    bm.faces.ensure_lookup_table()
    bm.normal_update()
    z_min = min(v.co.z for v in bm.verts)
    bot_faces = [
        f
        for f in bm.faces
        if f.normal.z < -0.9 and all(abs(v.co.z - z_min) < 1e-3 for v in f.verts)
    ]
    if not bot_faces:
        raise RuntimeError(f"{name}: missing flat Z=0 bottom cap before buried skirt extrusion")
    for f in bot_faces:
        for v in f.verts:
            v.co.z = 0.0
    res = bmesh.ops.extrude_face_region(bm, geom=bot_faces)
    ext_verts = [g for g in res["geom"] if isinstance(g, bmesh.types.BMVert)]
    stale_caps = [f for f in bot_faces if f.is_valid]
    if stale_caps:
        bmesh.ops.delete(bm, geom=stale_caps, context="FACES_ONLY")
    lx = sum(v.co.x for v in ext_verts) / len(ext_verts)
    ly = sum(v.co.y for v in ext_verts) / len(ext_verts)
    for v in ext_verts:
        v.co.x = lx + (v.co.x - lx) * flare
        v.co.y = ly + (v.co.y - ly) * flare
        v.co.z = -depth_m
    non_manifold = sum(1 for e in bm.edges if len(e.link_faces) != 2)
    if non_manifold != 0:
        raise RuntimeError(f"{name}: buried skirt produced {non_manifold} non-manifold edges")


def make_coast_rock_material(tex_path: str, mat_name: str = "Rock_Coast") -> bpy.types.Material:
    mat = bpy.data.materials.new(name=mat_name)
    mat.use_backface_culling = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    vc = nodes.new(type="ShaderNodeVertexColor")
    mix = nodes.new(type="ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    img = bpy.data.images.load(tex_path, check_existing=True)
    img.colorspace_settings.name = "sRGB"
    img.reload()
    tex.image = img
    tex.extension = "REPEAT"
    vc.layer_name = "Col"
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def finalize_rock_asset(
    lobes: list[bmesh.types.BMesh],
    asset_id: str,
    tex_path: str,
    target_height_m: float,
    skirt_depth_m: float,
    skirt_flare: float,
    wet_band_m: float = 2.6,
    grass_cap: bool = True,
    target_footprint_m: float | None = None,
    sharp_angle_deg: float = SHARP_ANGLE_DEG,
) -> bpy.types.Object:
    for lobe in lobes:
        _bisect_solid(lobe, Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, -1.0)))
        bmesh.ops.remove_doubles(lobe, verts=lobe.verts[:], dist=1e-4)
        bmesh.ops.recalc_face_normals(lobe, faces=lobe.faces[:])

    z_min = min(v.co.z for lobe in lobes for v in lobe.verts)
    for lobe in lobes:
        bmesh.ops.translate(lobe, verts=lobe.verts[:], vec=Vector((0.0, 0.0, -z_min)))

    z_max = max(v.co.z for lobe in lobes for v in lobe.verts)
    sz = target_height_m / max(z_max, 1e-4)
    xs = [v.co.x for lobe in lobes for v in lobe.verts]
    ys = [v.co.y for lobe in lobes for v in lobe.verts]
    cx, cy = 0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys))
    for lobe in lobes:
        bmesh.ops.translate(lobe, verts=lobe.verts[:], vec=Vector((-cx, -cy, 0.0)))

    cur_span = max(max(xs) - min(xs), max(ys) - min(ys))
    sxy = (target_footprint_m / max(cur_span, 1e-4)) if target_footprint_m is not None else sz
    for lobe in lobes:
        bmesh.ops.scale(lobe, vec=Vector((sxy, sxy, sz)), verts=lobe.verts[:])

    combined = bmesh.new()
    for lobe in lobes:
        _extrude_buried_skirt(lobe, asset_id, skirt_depth_m, skirt_flare)
        bmesh.ops.triangulate(lobe, faces=lobe.faces[:])
        bmesh.ops.recalc_face_normals(lobe, faces=lobe.faces[:])
        vol6 = sum(
            f.verts[0].co.dot(f.verts[1].co.cross(f.verts[2].co))
            for f in lobe.faces
            if len(f.verts) >= 3
        )
        if vol6 < 0.0:
            bmesh.ops.reverse_faces(lobe, faces=lobe.faces[:])
        tmp = bpy.data.meshes.new("_tmp_lobe")
        lobe.to_mesh(tmp)
        lobe.free()
        combined.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)

    non_manifold = sum(1 for e in combined.edges if len(e.link_faces) != 2)
    if non_manifold != 0:
        raise RuntimeError(f"{asset_id}: {non_manifold} non-manifold edges")
    combined.normal_update()

    sharp_rad = math.radians(sharp_angle_deg)
    for f in combined.faces:
        is_bot = f.normal.z < -0.92 and all(v.co.z < -skirt_depth_m + 0.05 for v in f.verts)
        f.smooth = not is_bot
    for e in combined.edges:
        has_flat = any(not f.smooth for f in e.link_faces)
        e.smooth = (not has_flat) and (e.calc_face_angle(0.0) < sharp_rad)

    mesh = bpy.data.meshes.new(asset_id)
    combined.to_mesh(mesh)
    combined.free()
    mesh.update()

    obj = bpy.data.objects.new(asset_id, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(make_coast_rock_material(tex_path))

    # Triplanar world-aligned UVs keeping coastal bedding strata continuous
    uv_layer = mesh.uv_layers.new(name="UVMap")
    uv_data = uv_layer.data
    uv_scale = 0.17 if target_height_m > 8.0 else 0.28
    v_scale = 0.19 if target_height_m > 8.0 else 0.30
    for poly in mesh.polygons:
        n = poly.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            if az >= 0.72:
                u, v = co.x * uv_scale, co.y * uv_scale
            else:
                u = (co.x if ay >= ax else co.y) * uv_scale
                v = (co.z - 0.085 * co.x + 0.060 * co.y) * v_scale
            uv_data[li].uv = (u, v)

    # Smooth continuous linear COLOR_0 (wet cool sea-spray toe, sunlit headland stone,
    # subtle warm dune-grass cap on upper landward benches; strictly >= 0.32 linear)
    for layer in list(mesh.color_attributes):
        mesh.color_attributes.remove(layer)
    col_layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0

    z_top = max(v.co.z for v in mesh.vertices)
    above_areas = sorted(p.area for p in mesh.polygons if p.center.z >= -1e-4)
    bevel_thresh = above_areas[len(above_areas) // 3] if above_areas else 0.0

    for poly in mesh.polygons:
        fn = poly.normal
        is_buried = poly.center.z < -1e-4
        is_chamfer = (not is_buried) and (poly.area <= bevel_thresh) and (fn.z > -0.10)
        edge_lift = 0.06 if is_chamfer else 0.0
        ledge_w = smoothstep(0.58, 0.86, fn.z)
        under_w = smoothstep(0.08, 0.58, -fn.z)
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            h_norm = clamp(co.z / max(z_top, 1e-4), 0.0, 1.0)
            macro = fbm3_scalar(co.x * 0.26, co.y * 0.26, co.z * 0.22, 307.1)

            # Warm sunlit headland rock core
            lum = 0.86 + 0.10 * h_norm + 0.05 * (macro - 0.5) + edge_lift
            r = lum * 1.00
            g = lum * 0.97
            b = lum * 0.93

            # Subtle dry dune-turf tint on high flat ledges (optional)
            if grass_cap:
                cap_w = ledge_w * smoothstep(z_top * 0.32, z_top * 0.72, co.z) * 0.38
                r = r * (1.0 - cap_w) + 0.76 * cap_w
                g = g * (1.0 - cap_w) + 0.86 * cap_w
                b = b * (1.0 - cap_w) + 0.52 * cap_w

            # Cool sea-spray shadow on overhangs
            if under_w > 0.0:
                r *= 1.0 - 0.28 * under_w
                g *= 1.0 - 0.20 * under_w
                b *= 1.0 - 0.10 * under_w

            # Wet dark coastal tide toe & buried bedrock skirt (cool `#2C4558` shadow bias)
            if co.z < 0.0:
                d = clamp(-co.z / max(skirt_depth_m, 0.1), 0.0, 1.0)
                ao = 0.66 - 0.18 * (d ** 0.85)
                r *= ao * 0.80
                g *= ao * 0.92
                b *= ao * 1.06
            elif co.z < wet_band_m:
                wet_t = 1.0 - smoothstep(0.0, wet_band_m, co.z)
                r *= 1.0 - 0.32 * wet_t
                g *= 1.0 - 0.22 * wet_t
                b *= 1.0 - 0.10 * wet_t

            col_layer.data[li].color = (
                clamp(r, 0.30, 1.0),
                clamp(g, 0.34, 1.0),
                clamp(b, 0.36, 1.0),
                1.0,
            )

    obj.data.update()
    es = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    es.use_edge_angle = False
    es.use_edge_sharp = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=es.name)
    return obj


def _read_accessor(doc: dict, blob: bytes, acc_idx: int) -> np.ndarray:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    ctype = acc["componentType"]
    dtype_map = {5120: "<i1", 5121: "<u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
    ncomp_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    dt = np.dtype(dtype_map[ctype])
    ncomp = ncomp_map[acc["type"]]
    arr = np.frombuffer(blob, dtype=dt, count=acc["count"] * ncomp, offset=start).astype(np.float64)
    if acc.get("normalized", False):
        if ctype == 5123:
            arr /= 65535.0
        elif ctype == 5121:
            arr /= 255.0
    return arr if ncomp == 1 else arr.reshape(-1, ncomp)


def _check_closed_shells(pos: np.ndarray, indices: np.ndarray) -> tuple[int, int]:
    quant = np.round(pos * 1e4).astype(np.int64)
    key_map: dict[tuple[int, int, int], int] = {}
    vid = np.empty(pos.shape[0], dtype=np.int32)
    for i, k in enumerate(map(tuple, quant)):
        idx = key_map.get(k)
        if idx is None:
            idx = len(key_map)
            key_map[k] = idx
        vid[i] = idx
    parent = list(range(len(key_map)))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for t in indices:
        ra, rb, rc = find(int(vid[t[0]])), find(int(vid[t[1]])), find(int(vid[t[2]]))
        if ra != rb:
            parent[ra] = rb
        ra2 = find(rb)
        if ra2 != rc:
            parent[ra2] = rc

    shell_vol: dict[int, float] = {}
    for t in indices:
        v0, v1, v2 = pos[t[0]], pos[t[1]], pos[t[2]]
        root = find(int(vid[t[0]]))
        shell_vol[root] = shell_vol.get(root, 0.0) + float(np.dot(v0, np.cross(v1, v2)))
    inverted = sum(1 for v6 in shell_vol.values() if v6 <= 0.0)
    return len(shell_vol), inverted


def export_and_verify_rock(
    obj: bpy.types.Object,
    asset_id: str,
    tex_name: str,
    skirt_depth_m: float,
    target_height_m: float,
    tri_min: int = TRI_BUDGET_MIN,
    tri_max: int = TRI_BUDGET_MAX,
) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    kw = dict(
        filepath=path,
        export_format="GLTF_SEPARATE",
        export_texture_dir="../textures",
        export_keep_originals=True,
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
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
    doc["images"] = [{"name": tex_name, "uri": uri}]
    if "textures" in doc and doc["textures"]:
        t0 = dict(doc["textures"][0])
        t0["source"] = 0
        doc["textures"] = [t0]

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")
    for mat in doc.get("materials", []):
        mat["name"] = "Rock_Coast"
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

    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    prim = doc["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]
    assert "COLOR_0" in attrs and "COLOR_1" not in attrs
    pos = _read_accessor(doc, blob, attrs["POSITION"])
    nrm = _read_accessor(doc, blob, attrs["NORMAL"])
    col = _read_accessor(doc, blob, attrs["COLOR_0"])[:, :3]
    idx = _read_accessor(doc, blob, prim["indices"]).astype(np.int32).reshape(-1, 3)

    tris = int(idx.shape[0])
    assert tri_min <= tris <= tri_max, f"{asset_id}: tris={tris} outside [{tri_min}..{tri_max}]"
    c0_min, c0_max = float(col.min()), float(col.max())
    assert c0_min >= 0.27, f"{asset_id}: COLOR_0 linear min {c0_min:.4f} < 0.27"
    shells, inverted = _check_closed_shells(pos, idx)
    assert inverted == 0, f"{asset_id}: {inverted} inverted closed shells"

    v0, v1, v2 = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    flen = np.linalg.norm(fn, axis=1)
    valid = flen > 1e-8
    fn_u = fn[valid] / flen[valid, None]
    avg_n = nrm[idx[valid, 0]] + nrm[idx[valid, 1]] + nrm[idx[valid, 2]]
    avg_n /= np.maximum(np.linalg.norm(avg_n, axis=1, keepdims=True), 1e-8)
    outward_ok = int(np.sum(np.einsum("ij,ij->i", fn_u, avg_n) > 0.20))
    outward_total = int(np.sum(valid))
    assert outward_ok == outward_total, f"{asset_id}: outward normals {outward_ok}/{outward_total}"

    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)
    size = maxs - mins
    max_r = float(np.max(np.hypot(pos[:, 0], pos[:, 2])))
    assert abs(float(mins[1]) - (-skirt_depth_m)) <= 0.03, f"{asset_id}: min_y={mins[1]:.3f}"
    assert abs(float(maxs[1]) - target_height_m) <= 0.12, f"{asset_id}: max_y={maxs[1]:.3f}"

    stats = {
        "id": asset_id,
        "triangles": tris,
        "height_m": round(float(size[1]), 3),
        "above_ground_m": round(float(maxs[1]), 3),
        "buried_depth_m": round(float(-mins[1]), 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(float(v), 3) for v in mins],
        "aabb_size_m": [round(float(v), 3) for v in size],
        "c0_linear": [round(c0_min, 3), round(c0_max, 3)],
        "shells": shells,
        "outward_normals": f"{outward_ok}/{outward_total}",
        "texture": uri,
    }
    print(f"VERIFIED {asset_id}: {json.dumps(stats)}")
    return stats


def build_cliff_coast_a(tex_path: str) -> bpy.types.Object:
    """Stratified sea-cut coastal cliff crease with landward shoulder & two strata ledges."""
    lobes = [
        # 1. Primary steep sea-cut headland face (~14.8 m)
        build_rock_lobe(
            seed=601,
            radii=(2.60, 2.15, 14.80),
            side_cuts=8,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.06, 0.18),
            terrace_top=False,
            custom_planes=[
                # Steep sea-cut front face (-Y -> glTF +Z)
                (Vector((0.0, -1.70, 7.0)), Vector((0.04, -0.96, 0.24))),
                # Crown cleavage dipping inland
                (Vector((0.30, 0.20, 14.0)), Vector((0.28, 0.34, 0.90))),
                (Vector((-0.60, -0.20, 13.7)), Vector((-0.42, -0.18, 0.89))),
            ],
            bevel_width=0.14,
            offset=(-0.40, 0.0, 0.0),
            rot_deg=(0.0, -1.5, 8.0),
        ),
        # 2. Landward stepped shoulder (~11.0 m)
        build_rock_lobe(
            seed=613,
            radii=(2.75, 2.35, 11.20),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.08, 0.20),
            terrace_top=True,
            custom_planes=[
                (Vector((1.40, 0.60, 9.8)), Vector((0.44, 0.24, 0.86))),
            ],
            bevel_width=0.13,
            offset=(1.75, 0.85, -0.05),
            rot_deg=(-1.0, 2.0, -14.0),
        ),
        # 3. Upper strata ledge flank (~8.4 m)
        build_rock_lobe(
            seed=631,
            radii=(2.55, 2.05, 8.60),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=1,
            taper_tilt=(0.09, 0.22),
            terrace_top=True,
            bevel_width=0.12,
            offset=(-2.15, 0.45, -0.06),
            rot_deg=(1.0, -1.5, 20.0),
        ),
        # 4. Lower strata bench (~4.8 m)
        build_rock_lobe(
            seed=647,
            radii=(2.85, 2.25, 4.95),
            side_cuts=6,
            top_cuts=1,
            chip_cuts=1,
            taper_tilt=(0.12, 0.26),
            terrace_top=True,
            bevel_width=0.11,
            offset=(0.65, -1.40, -0.08),
            rot_deg=(0.5, 1.0, -24.0),
        ),
        # 5. Rear landward talus buttress (~6.4 m)
        build_rock_lobe(
            seed=661,
            radii=(2.60, 2.20, 6.60),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.11, 0.25),
            terrace_top=True,
            bevel_width=0.11,
            offset=(-0.80, 1.80, -0.06),
            rot_deg=(-1.0, -1.0, 145.0),
        ),
        # 6. Mid-west cantilevered coastal crag tooth (~11.6 m)
        build_rock_lobe(
            seed=677,
            radii=(2.10, 1.85, 11.70),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.07, 0.19),
            terrace_top=False,
            custom_planes=[
                (Vector((-0.40, -0.30, 10.9)), Vector((-0.48, -0.26, 0.84))),
            ],
            bevel_width=0.12,
            offset=(-2.05, -0.65, -0.04),
            rot_deg=(1.0, -2.0, 28.0),
        ),
        # 7. East coastal ledge spur (~7.2 m)
        build_rock_lobe(
            seed=691,
            radii=(2.35, 1.95, 7.35),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.10, 0.23),
            terrace_top=True,
            bevel_width=0.11,
            offset=(2.55, -0.55, -0.06),
            rot_deg=(-0.5, 1.5, -28.0),
        ),
        # 8. Low sea-front wave-cut reef bench (~3.1 m)
        build_rock_lobe(
            seed=709,
            radii=(2.55, 1.95, 3.25),
            side_cuts=6,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.14, 0.30),
            terrace_top=True,
            bevel_width=0.10,
            offset=(-1.25, -1.75, -0.08),
            rot_deg=(1.0, 0.5, 16.0),
        ),
    ]
    return finalize_rock_asset(
        lobes=lobes,
        asset_id=ASSET_ID,
        tex_path=tex_path,
        target_height_m=TARGET_ABOVE_GROUND_M,
        skirt_depth_m=SKIRT_DEPTH_M,
        skirt_flare=SKIRT_FLARE,
        wet_band_m=2.8,
        grass_cap=True,
        target_footprint_m=10.8,
    )


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    force_tex = "--regen-tex" in sys.argv
    tex_path = ensure_coast_rock_texture(TEX_DIR, force=force_tex)
    obj = build_cliff_coast_a(tex_path)
    export_and_verify_rock(
        obj, ASSET_ID, TEX_NAME, SKIRT_DEPTH_M, TARGET_ABOVE_GROUND_M
    )
    print("PP_CLIFF_COAST_A_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
