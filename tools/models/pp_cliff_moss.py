# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized travel-poster mossy jungle cliff rib (`pp_cliff_moss_a`).

Midground jungle counterpart to alpine `pp_cliff_granite_a`:
- 4 deeply fused, cleaved volcanic rock rib lobes (sculpted via deterministic
  half-space fracture planes `bmesh.ops.bisect_plane` for a bold asymmetric
  360-degree stepped ridge silhouette, refined with interior vertices for
  silky smooth-shaded basalt fluting and subtle weathered relief, and selective
  hard creases `e.smooth = False` along primary fracture arêtes and the
  `-5.50 m` bottom cap rim).
- Single shared material-named texture `../textures/rock_mossline.png` (512x512
  matte, U encodes continuous volcanic-rock-to-moss coverage just like
  `rock_snowline.png`, V encodes seamless vertical/diagonal strata) so lush
  sunlit emerald rainforest moss drapes organically across tilted shelves,
  crowns, and damp inter-lobe runoff clefts while sheer fracture walls stay
  exposed cool dark volcanic slate.
- Flared solid buried bedrock skirt extending to Blender `Z = -5.50 m`
  (`glTF Y = -5.50 m`) so the rib seats cleanly on 35+ deg jungle slopes.

Outputs:
- `godot/assets/penguin-pass/textures/rock_mossline.png` (shared material texture)
- `godot/assets/penguin-pass/models/pp_cliff_moss_a.gltf` (+ `.bin`)
- `tools/models/previews/pp_cliff_moss_a.png` (4-panel verification sheet)

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_cliff_moss.py"
Pass `--preview-only` to skip writing assets into `godot/assets/penguin-pass/`.
Pass `--regen-tex` to regenerate `rock_mossline.png`.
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
PREVIEW_TEX_DIR = os.path.join(PREVIEW_DIR, "_cliff_moss_tex")

ASSET_ID = "pp_cliff_moss_a"
TEX_NAME = "rock_mossline.png"
TEX_SIZE = 512

SKIRT_DEPTH_M = 5.50
SKIRT_FLARE = 1.11
TARGET_ABOVE_GROUND_M = 9.20
SHARP_ANGLE_DEG = 35.0


# ---------------------------------------------------------------------------
# Math & deterministic noise helpers
# ---------------------------------------------------------------------------


def clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else (hi if x > hi else x)


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0) if abs(e1 - e0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


def hash1(seed: float) -> float:
    v = math.sin(seed * 127.1 + 311.7) * 43758.5453123
    return v - math.floor(v)


def fbm3_scalar(x: float, y: float, z: float, salt: float) -> float:
    """Smooth low-frequency 3D trigonometric pseudo-fBm in [0..1]."""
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
    """Seamlessly tileable 2D periodic value-noise fBm on [0, 1)^2."""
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


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


# ---------------------------------------------------------------------------
# Shared Material-Named Texture: `rock_mossline.png`
# ---------------------------------------------------------------------------


def ensure_mossline_texture(out_dir: str, force: bool = False) -> str:
    """Create shared 512x512 matte `rock_mossline.png` (parallel-safe atomic write).

    - U in [0.00..0.46]: cool dark-mid volcanic basalt/andesite with calm painterly
      mineral grain and restrained bedding (sRGB luma ~0.28..0.48, zero zebra stripes).
    - U in [0.46..0.56]: feathery organic lichen/moss border warped periodically in V.
    - U in [0.56..1.00]: rich rainforest moss harmonized directly with `jungle_foliage.png`
      (deep damp jade margin -> lush emerald -> warm sunlit travel-poster lime-moss).
    """
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, TEX_NAME)
    if not force and os.path.isfile(path):
        print(f"reusing existing {path}")
        return path

    n = TEX_SIZE
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)[:, None]

    broad = _fbm_periodic_grid(n, 4, 4, 3, seed=601)
    med = _fbm_periodic_grid(n, 8, 8, 2, seed=613)
    fine = _fbm_periodic_grid(n, 24, 24, 2, seed=631)
    strata_n = _fbm_periodic_grid(n, 3, 6, 3, seed=647)

    # 1) Cool weathered tropical volcanic basalt/andesite (strong contrast vs sunlit moss!)
    dark_rock = np.array([0.255, 0.292, 0.322], dtype=np.float32)   # cool volcanic shadow slate
    mid_rock = np.array([0.345, 0.384, 0.402], dtype=np.float32)    # weathered jungle andesite
    lit_rock = np.array([0.455, 0.488, 0.485], dtype=np.float32)    # sunlit mineral plane

    rt = np.clip(0.58 * broad + 0.24 * strata_n + 0.18 * med, 0.0, 1.0)
    rock = np.where(
        rt[..., None] < 0.5,
        dark_rock + (mid_rock - dark_rock) * (rt[..., None] * 2.0),
        mid_rock + (lit_rock - mid_rock) * ((rt[..., None] - 0.5) * 2.0),
    )
    # Calm low-frequency bedding & restrained mineral grain (no high-freq grit or zebra lines)
    bed_wave = 0.5 + 0.5 * np.sin((v * 3.0 + 0.12 * broad) * math.tau)
    rock *= (0.97 + 0.045 * bed_wave + 0.045 * (fine - 0.5))[..., None]

    # 2) Lush rainforest moss ramp (exact sibling of jungle_foliage.png)
    deep_moss = np.array([0.220, 0.430, 0.255], dtype=np.float32)   # deep damp jade moss margin
    mid_moss = np.array([0.355, 0.590, 0.305], dtype=np.float32)    # rich mid emerald moss
    sun_moss = np.array([0.550, 0.735, 0.355], dtype=np.float32)    # sunlit travel-poster crest moss

    mt_base = np.clip((u - 0.52) / 0.46, 0.0, 1.0)
    mt = np.clip(0.70 * mt_base + 0.22 * broad + 0.12 * (med - 0.5) + 0.05 * (fine - 0.5), 0.0, 1.0)
    moss = np.where(
        mt[..., None] < 0.5,
        deep_moss + (mid_moss - deep_moss) * (mt[..., None] * 2.0),
        mid_moss + (sun_moss - mid_moss) * ((mt[..., None] - 0.5) * 2.0),
    )

    # 3) Organic feathery lichen/moss boundary around u = 0.50 (seamless in V)
    edge_warp = (
        0.054 * (broad - 0.5)
        + 0.030 * (med - 0.5)
        + 0.015 * (fine - 0.5)
        + 0.018 * np.sin(v * math.tau * 3.0 + 0.7)
    )
    edge_u = 0.50 + edge_warp
    blend = np.clip((u - (edge_u - 0.042)) / 0.084, 0.0, 1.0)
    blend = blend * blend * (3.0 - 2.0 * blend)

    # Subtle damp olive-lichen rim right along the rock/moss border
    lichen_band = np.exp(-(((u - (edge_u - 0.025)) / 0.045) ** 2))
    lichen_col = np.array([0.285, 0.405, 0.265], dtype=np.float32)
    rock_edged = rock * (1.0 - 0.42 * lichen_band[..., None]) + lichen_col * (0.42 * lichen_band[..., None])

    rgb = np.clip(rock_edged * (1.0 - blend[..., None]) + moss * blend[..., None], 0.0, 1.0)

    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    lmin, lmax = float(luma.min()), float(luma.max())
    if lmin < 0.20 or lmax > 0.85:
        raise RuntimeError(f"{TEX_NAME}: sRGB luma [{lmin:.3f}..{lmax:.3f}] outside safe matte bounds")

    rgba = np.ones((n, n, 4), dtype=np.float32)
    rgba[..., :3] = rgb
    tmp_path = path + ".tmp.png"
    img = bpy.data.images.new(TEX_NAME, n, n, alpha=False)
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = tmp_path
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp_path, path)
    print(f"wrote {path} ({n}x{n}, sRGB luma [{lmin:.3f}..{lmax:.3f}])")
    return path


# ---------------------------------------------------------------------------
# Cleaved Volcanic Cliff Rib Builder (Smooth Shading + Selective Creases)
# ---------------------------------------------------------------------------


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


def build_cleaved_rock_lobe(
    seed: int,
    radii: tuple[float, float, float],
    side_cuts: int,
    top_cuts: int,
    chip_cuts: int,
    taper_tilt: tuple[float, float],
    ridge_planes: list[tuple[Vector, Vector]],
    offset: tuple[float, float, float],
    rot_deg: tuple[float, float, float],
) -> bmesh.types.BMesh:
    """Carve one bold, angular volcanic cliff rib lobe via deterministic fracture planes."""
    rx, ry, rz = radii
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=max(rx, ry, rz) * 4.2)
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector((0.0, 0.0, rz * 0.45)))

    z_floor = -(max(rx, ry) * 0.50 + 0.30)
    _bisect_solid(bm, Vector((0.0, 0.0, z_floor)), Vector((0.0, 0.0, -1.0)))

    # 1. Steep asymmetric volcanic fracture flanks
    for i in range(side_cuts):
        base_ang = (i / side_cuts) * math.tau
        jitter = (hash1(seed * 17.3 + i * 5.1) - 0.5) * (math.tau / side_cuts) * 0.56
        ang = base_ang + jitter
        tilt = taper_tilt[0] + (taper_tilt[1] - taper_tilt[0]) * hash1(seed * 23.1 + i * 7.7)
        n = Vector((math.cos(ang) * math.cos(tilt), math.sin(ang) * math.cos(tilt), math.sin(tilt))).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = r_dir * (0.76 + 0.25 * hash1(seed * 31.7 + i * 11.3))
        _bisect_solid(bm, n * d + Vector((0.0, 0.0, rz * 0.22)), n)

    # 2. Intentional sculpted diagonal ridge & terrace cleavage planes
    for p_co, p_no in ridge_planes:
        _bisect_solid(bm, p_co, p_no)

    # 3. Secondary upper shoulder cleavage planes
    for i in range(top_cuts):
        ang = hash1(seed * 53.9 + i * 13.7) * math.tau
        elev = 0.54 + 0.46 * hash1(seed * 59.1 + i * 17.3)
        n = Vector((math.cos(ang) * math.cos(elev), math.sin(ang) * math.cos(elev), math.sin(elev))).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = (r_dir * math.cos(elev) + rz * math.sin(elev)) * (0.78 + 0.18 * hash1(seed * 67.3 + i * 19.1))
        _bisect_solid(bm, n * d, n)

    # 4. Asymmetric corner fracture chips
    for i in range(chip_cuts):
        ang = hash1(seed * 83.3 + i * 29.1) * math.tau
        elev = 0.22 + 0.62 * hash1(seed * 89.7 + i * 31.3)
        n = Vector((math.cos(ang) * math.cos(elev), math.sin(ang) * math.cos(elev), math.sin(elev))).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = (r_dir * math.cos(elev) + rz * math.sin(elev)) * (0.82 + 0.20 * hash1(seed * 97.1 + i * 37.9))
        _bisect_solid(bm, n * d, n)

    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.04)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])

    rot_m = Euler(tuple(math.radians(a) for a in rot_deg), "XYZ").to_matrix().to_4x4()
    xform = Matrix.Translation(Vector(offset)) @ rot_m
    bmesh.ops.transform(bm, matrix=xform, verts=bm.verts[:])
    return bm


def _extrude_buried_skirt(bm: bmesh.types.BMesh, name: str, depth_m: float, flare: float) -> None:
    """Extrude a lobe's flat Z=0 bottom cap solidly down to Z = -depth_m with bedrock batter."""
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


def _refine_and_sculpt_lobe(bm: bmesh.types.BMesh, seed: float, max_edge_m: float = 2.05) -> None:
    """Refine broad cleavage faces so vertices sit at ~1.4-2.0 m spacing for silky
    smooth shading, subtle volcanic basalt fluting, and organic wavy mossline contours,
    while preserving crisp selective hard creases along primary fracture arêtes.
    """
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()

    # Two controlled passes subdividing only long above-ground edges so big faces gain
    # smooth interior sculpting vertices without bloating the buried skirt.
    for thresh in (max_edge_m * 1.35, max_edge_m):
        long_edges = [
            e
            for e in bm.edges
            if e.calc_length() > thresh
            and all(v.co.z >= -0.02 for v in e.verts)
            and not all(abs(v.co.z) < 0.02 for v in e.verts)
        ]
        if long_edges:
            bmesh.ops.subdivide_edges(bm, edges=long_edges, cuts=1, use_grid_fill=False)
            bmesh.ops.triangulate(bm, faces=bm.faces[:])
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
            bm.normal_update()

    # Record primary fracture arête vertices before sculpting so ridges stay decisive
    # while interior rock faces take subtle concave basalt fluting & organic weathering!
    sharp_rad = math.radians(SHARP_ANGLE_DEG)
    v_disps: list[tuple[bmesh.types.BMVert, Vector]] = []
    for v in bm.verts:
        if v.co.z <= 0.15:
            continue
        is_ridge = any(e.calc_face_angle(0.0) >= sharp_rad for e in v.link_edges if len(e.link_faces) == 2)
        amp = 0.055 if is_ridge else 0.165
        n_val = fbm3_scalar(v.co.x * 0.34, v.co.y * 0.34, v.co.z * 0.24, seed * 7.1) - 0.5
        # Subtle vertical volcanic fluting along steep rock walls + soft shelf sag on tops
        wall_w = 1.0 - abs(v.normal.z)
        flute = math.sin(v.co.x * 1.18 + v.co.y * 0.96 + seed) * 0.075 * wall_w
        fade = smoothstep(0.15, 1.3, v.co.z)
        v_disps.append((v, v.normal * ((n_val * amp + flute) * fade)))

    for v, d in v_disps:
        v.co += d

    # Gentle 1-step interior-only smoothing so broad faces shade like silk while arêtes stay sharp
    smooth_deltas: list[tuple[bmesh.types.BMVert, Vector]] = []
    for v in bm.verts:
        if v.co.z <= 0.20:
            continue
        is_ridge = any(e.calc_face_angle(0.0) >= sharp_rad for e in v.link_edges if len(e.link_faces) == 2)
        if is_ridge:
            continue
        nbrs = [e.other_vert(v).co for e in v.link_edges]
        if nbrs:
            avg = sum(nbrs, Vector((0.0, 0.0, 0.0))) / len(nbrs)
            smooth_deltas.append((v, (avg - v.co) * 0.22))
    for v, d in smooth_deltas:
        v.co += d

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()


def _make_rock_material(tex_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name="Rock")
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
    tex.image = img
    # REPEAT matches glTF default sampler so unwrapped V tiles seamlessly with zero chevrons;
    # U is strictly clamped to [0.04..0.96] so it never wraps across rock/moss!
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


def build_cliff_moss_a(tex_path: str) -> bpy.types.Object:
    """Build `pp_cliff_moss_a`: 4 deeply fused cleaved mossy volcanic rib lobes (~620-780 tris)."""
    lobes = [
        # 1. Primary soaring volcanic cliff prow (~9.2 m) with sweeping diagonal ridge cleavage
        build_cleaved_rock_lobe(
            seed=137,
            radii=(2.95, 2.25, 9.45),
            side_cuts=7,
            top_cuts=3,
            chip_cuts=3,
            taper_tilt=(0.11, 0.27),
            ridge_planes=[
                # Sweeping diagonal upper cleavage plane sloping down toward +X / -Y
                (Vector((0.20, 0.0, 8.35)), Vector((0.50, -0.24, 0.83))),
                # Back-ridge counter-cleavage forming an asymmetric volcanic crest
                (Vector((-0.80, 0.35, 8.20)), Vector((-0.52, 0.38, 0.76))),
                # Stepped mid-height angled rock shoulder on front face
                (Vector((0.50, -1.40, 5.20)), Vector((0.18, -0.66, 0.73))),
            ],
            offset=(-0.25, 0.15, 0.0),
            rot_deg=(2.5, -5.5, 10.0),
        ),
        # 2. Deeply fused right-front stepped escarpment bastion (~6.4 m) forming dramatic V-cleft
        build_cleaved_rock_lobe(
            seed=151,
            radii=(2.60, 2.05, 6.55),
            side_cuts=6,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.13, 0.30),
            ridge_planes=[
                # Tilted stepped moss-bearing terrace sloping down-right
                (Vector((0.30, -0.18, 5.65)), Vector((0.40, -0.32, 0.86))),
                # Crisp inward bevel facing the V-cleft
                (Vector((-1.00, 0.15, 5.55)), Vector((-0.58, 0.16, 0.80))),
            ],
            offset=(1.55, -0.35, -0.10),
            rot_deg=(-2.5, 5.5, -20.0),
        ),
        # 3. Grounded front-left buttress spur & talus prow (~4.4 m) extending diagonal spine
        build_cleaved_rock_lobe(
            seed=167,
            radii=(2.65, 2.05, 4.50),
            side_cuts=6,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.16, 0.35),
            ridge_planes=[
                # Broad sloping mossy shoulder apron sweeping down-left
                (Vector((-0.40, -0.30, 3.65)), Vector((-0.46, -0.34, 0.82))),
            ],
            offset=(-1.55, -0.65, -0.08),
            rot_deg=(3.0, -4.0, 32.0),
        ),
        # 4. Rear-flank stepped counter-buttress (~5.6 m) so 360-deg random_yaw views read heroically!
        build_cleaved_rock_lobe(
            seed=193,
            radii=(2.45, 2.00, 5.75),
            side_cuts=6,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.14, 0.32),
            ridge_planes=[
                # Sloping rear mossy terrace facing +Y / -X
                (Vector((-0.25, 0.35, 4.95)), Vector((-0.34, 0.44, 0.83))),
            ],
            offset=(-0.85, 1.35, -0.08),
            rot_deg=(-3.0, -3.5, 154.0),
        ),
    ]

    # Slice cleanly at Z = 0.0, scale above-ground height to exact TARGET_ABOVE_GROUND_M,
    # centre X/Y footprint, then extrude continuous flared -5.50 m buried bedrock skirts.
    for lobe in lobes:
        _bisect_solid(lobe, Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, -1.0)))
        bmesh.ops.remove_doubles(lobe, verts=lobe.verts[:], dist=1e-4)
        bmesh.ops.recalc_face_normals(lobe, faces=lobe.faces[:])

    z_min = min(v.co.z for lobe in lobes for v in lobe.verts)
    for lobe in lobes:
        bmesh.ops.translate(lobe, verts=lobe.verts[:], vec=Vector((0.0, 0.0, -z_min)))

    z_max = max(v.co.z for lobe in lobes for v in lobe.verts)
    s = TARGET_ABOVE_GROUND_M / max(z_max, 1e-4)
    for lobe in lobes:
        bmesh.ops.scale(lobe, vec=Vector((s, s, s)), verts=lobe.verts[:])

    xs = [v.co.x for lobe in lobes for v in lobe.verts]
    ys = [v.co.y for lobe in lobes for v in lobe.verts]
    cx, cy = 0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys))
    for lobe in lobes:
        bmesh.ops.translate(lobe, verts=lobe.verts[:], vec=Vector((-cx, -cy, 0.0)))

    # Extrude buried skirts and refine/sculpt each lobe independently (watertight 2-manifold shells)
    combined = bmesh.new()
    for idx, lobe in enumerate(lobes):
        _extrude_buried_skirt(lobe, ASSET_ID, SKIRT_DEPTH_M, SKIRT_FLARE)
        _refine_and_sculpt_lobe(lobe, seed=10.0 + idx * 17.0, max_edge_m=2.05)
        tmp = bpy.data.meshes.new("_tmp_lobe")
        lobe.to_mesh(tmp)
        lobe.free()
        combined.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)

    # Re-snap exact above-ground Z max after gentle sculpting so bounds are exact
    z_max_now = max(v.co.z for v in combined.verts)
    if z_max_now > 1e-4 and abs(z_max_now - TARGET_ABOVE_GROUND_M) > 0.01:
        sz = TARGET_ABOVE_GROUND_M / z_max_now
        for v in combined.verts:
            if v.co.z > 0.0:
                v.co.z *= sz

    non_manifold = sum(1 for e in combined.edges if len(e.link_faces) != 2)
    if non_manifold != 0:
        raise RuntimeError(f"{ASSET_ID}: {non_manifold} non-manifold edges")

    combined.normal_update()

    # Smooth shading by default across the entire cliff rib, with SELECTIVE HARD CREASES
    # on true geological fracture arêtes (>= SHARP_ANGLE_DEG) and the flat -5.50 m bottom cap!
    sharp_rad = math.radians(SHARP_ANGLE_DEG)
    for f in combined.faces:
        is_bot_cap = f.normal.z < -0.92 and all(v.co.z < -SKIRT_DEPTH_M + 0.05 for v in f.verts)
        f.smooth = not is_bot_cap

    sharp_edges = 0
    for e in combined.edges:
        has_flat = any(not f.smooth for f in e.link_faces)
        if has_flat or e.calc_face_angle(0.0) >= sharp_rad:
            e.smooth = False
            sharp_edges += 1
        else:
            e.smooth = True

    mesh = bpy.data.meshes.new(ASSET_ID)
    combined.to_mesh(mesh)
    combined.free()
    mesh.update()

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(_make_rock_material(tex_path))

    _paint_mossline_uv_and_vcol(obj)
    obj.data.update()

    tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    print(f"built {ASSET_ID}: tris={tris}, sharp_creases={sharp_edges}")
    return obj


def _paint_mossline_uv_and_vcol(obj: bpy.types.Object) -> None:
    """Compute continuous unwrapped mossline UVs (`U = moss depth`, `V = rock strata`)
    and smooth continuous travel-poster AO vertex colours (`COLOR_0`).

    Important: `V` is NEVER modulo-wrapped on vertices (so triangles never interpolate
    backwards across the texture!). `U` stays strictly within `[0.04..0.96]`.
    """
    mesh = obj.data
    if not mesh.uv_layers:
        mesh.uv_layers.new(name="UVMap")
    uv_data = mesh.uv_layers.active.data

    for layer in list(mesh.color_attributes):
        mesh.color_attributes.remove(layer)
    col_layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0

    n_verts = len(mesh.vertices)
    z_max = max(v.co.z for v in mesh.vertices)

    u_per_v = np.zeros(n_verts, dtype=np.float64)
    v_per_v = np.zeros(n_verts, dtype=np.float64)
    rgb_per_v = np.ones((n_verts, 3), dtype=np.float64)

    for i, vert in enumerate(mesh.vertices):
        co = vert.co
        vn = vert.normal
        h_norm = clamp(co.z / max(z_max, 1e-4), 0.0, 1.0)

        # Continuous UNWRAPPED vertical/diagonal bedding coordinate V (zero chevron seams!)
        v_per_v[i] = (co.z + 0.24 * co.x + 0.14 * co.y + 8.0) * 0.11

        # Moss naturally colonizes upward-facing tilted shelves, upper ridge crowns,
        # and damp vertically elongated runoff streaks cascading down clefts & flanks!
        shelf = smoothstep(0.14, 0.62, vn.z)
        crown_boost = 0.26 * smoothstep(0.58, 0.94, h_norm) * smoothstep(-0.08, 0.35, vn.z)

        # Vertically elongated damp runoff tongues dripping down steep rock walls
        streak_n = fbm3_scalar(co.x * 0.48, co.y * 0.48, co.z * 0.12, 317.4)
        runoff = (
            smoothstep(0.49, 0.72, streak_n)
            * smoothstep(0.10, 0.48, h_norm)
            * (1.0 - smoothstep(0.45, 0.85, -vn.z))
        )

        # Subtle lower-slope moss creeping up the damp base collar (0.2..1.6 m)
        damp_foot = (
            0.22
            * (1.0 - smoothstep(0.4, 2.1, co.z))
            * smoothstep(0.0, 0.5, co.z)
            * smoothstep(0.42, 0.68, fbm3_scalar(co.x * 0.55, co.y * 0.55, co.z * 0.35, 619.2))
        )

        macro_drift = (fbm3_scalar(co.x * 0.28, co.y * 0.28, co.z * 0.25, 409.1) - 0.5) * 0.30

        moss_cover = 0.78 * shelf + crown_boost + 0.42 * runoff + damp_foot + macro_drift
        # Keep buried bedrock skirt cleanly exposed dark volcanic rock below Z = 0
        above_fade = smoothstep(-0.30, 0.75, co.z)
        moss_cover = clamp(moss_cover * above_fade, 0.0, 1.0)

        u_per_v[i] = clamp(0.06 + 0.88 * moss_cover, 0.04, 0.96)

        # Smooth continuous travel-poster AO & sunlit-crest vs cool-slate-base shift
        sky_lift = 0.86 + 0.14 * max(0.0, vn.z) - 0.14 * max(0.0, -vn.z)
        bed_var = (fbm3_scalar(co.x * 0.32, co.y * 0.32, co.z * 0.26, 521.7) - 0.5) * 0.10
        r = sky_lift + bed_var
        g = sky_lift + bed_var
        b = sky_lift + bed_var * 0.8

        if co.z < 0.0:
            # Cool volcanic slate grounding AO continuously down the -5.50 m buried skirt
            d = clamp(-co.z / SKIRT_DEPTH_M, 0.0, 1.0)
            ao = 1.0 - 0.22 * (0.55 + 0.45 * (d ** 0.85))
            r *= ao * 0.92
            g *= ao * 0.96
            b *= ao * 1.04
        else:
            base_ao = (1.0 - smoothstep(0.0, 2.0, co.z)) * 0.14
            r *= 1.0 - base_ao * 1.12
            g *= 1.0 - base_ao * 0.96
            b *= 1.0 - base_ao * 0.86

        rgb_per_v[i] = (
            clamp(r, 0.54, 1.0),
            clamp(g, 0.58, 1.0),
            clamp(b, 0.60, 1.0),
        )

    # Write loop UVs & COLOR_0; gently nudge U by face normal.z on tilted fracture shelves
    # so crisp rock/moss steps align naturally with hard fracture creases.
    for poly in mesh.polygons:
        fn = poly.normal
        face_shelf_delta = 0.12 * (smoothstep(0.24, 0.64, fn.z) - smoothstep(0.24, 0.64, 0.28))
        for li in poly.loop_indices:
            vi = mesh.loops[li].vertex_index
            co = mesh.vertices[vi].co
            above_fade = smoothstep(-0.20, 0.65, co.z)
            u_final = clamp(u_per_v[vi] + face_shelf_delta * above_fade, 0.04, 0.96)
            uv_data[li].uv = (u_final, v_per_v[vi])
            c = rgb_per_v[vi]
            col_layer.data[li].color = (float(c[0]), float(c[1]), float(c[2]), 1.0)


# ---------------------------------------------------------------------------
# glTF Export & Strict Automated Verification
# ---------------------------------------------------------------------------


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

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for t in indices:
        a, b, c = int(vid[t[0]]), int(vid[t[1]]), int(vid[t[2]])
        union(a, b)
        union(b, c)

    shell_vol: dict[int, float] = {}
    for t in indices:
        v0, v1, v2 = pos[t[0]], pos[t[1]], pos[t[2]]
        root = find(int(vid[t[0]]))
        shell_vol[root] = shell_vol.get(root, 0.0) + float(np.dot(v0, np.cross(v1, v2)))

    inverted = sum(1 for v6 in shell_vol.values() if v6 <= 0.0)
    return len(shell_vol), inverted


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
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

    uri = f"../textures/{TEX_NAME}"
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
    doc["images"] = [{"name": TEX_NAME, "uri": uri}]
    if "textures" in doc and doc["textures"]:
        t0 = dict(doc["textures"][0])
        t0["source"] = 0
        doc["textures"] = [t0]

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


def inspect_gltf(path: str) -> dict:
    """Verify glTF contract, bounds, outward normals, closed shells, smooth + creases, and COLOR_0."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            if k in node:
                raise RuntimeError(f"{path}: unexpected node transform '{k}'")

    if "KHR_materials_specular" not in doc.get("extensionsUsed", []):
        raise RuntimeError(f"{path}: missing KHR_materials_specular")

    uri = f"../textures/{TEX_NAME}"
    if len(doc.get("images", [])) != 1 or doc["images"][0].get("uri") != uri:
        raise RuntimeError(f"{path}: unexpected images {doc.get('images')}")

    for mat in doc.get("materials", []):
        pbr = mat.get("pbrMetallicRoughness", {})
        if mat.get("alphaMode") != "OPAQUE" or mat.get("doubleSided") is not False:
            raise RuntimeError(f"{path}: bad material flags on {mat.get('name')}")
        if pbr.get("metallicFactor") != 0.0 or pbr.get("roughnessFactor") != 0.96:
            raise RuntimeError(f"{path}: bad PBR factors {pbr}")
        spec = mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor")
        if spec != 0.0:
            raise RuntimeError(f"{path}: specularFactor != 0.0")

    prim = doc["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]
    if "COLOR_0" not in attrs or "COLOR_1" in attrs:
        raise RuntimeError(f"{path}: bad vertex colour slots {list(attrs.keys())}")

    pos = _read_accessor(doc, blob, attrs["POSITION"])
    nrm = _read_accessor(doc, blob, attrs["NORMAL"])
    col = _read_accessor(doc, blob, attrs["COLOR_0"])[:, :3]
    idx = _read_accessor(doc, blob, prim["indices"]).astype(np.int32).reshape(-1, 3)

    tris = int(idx.shape[0])
    verts = int(pos.shape[0])
    c0_min, c0_max = float(col.min()), float(col.max())
    shells, inverted = _check_closed_shells(pos, idx)

    v0, v1, v2 = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    flen = np.linalg.norm(fn, axis=1)
    valid = flen > 1e-8
    fn_u = fn[valid] / flen[valid, None]
    avg_n = nrm[idx[valid, 0]] + nrm[idx[valid, 1]] + nrm[idx[valid, 2]]
    avg_n /= np.maximum(np.linalg.norm(avg_n, axis=1, keepdims=True), 1e-8)
    outward_ok = int(np.sum(np.einsum("ij,ij->i", fn_u, avg_n) > 0.25))
    outward_total = int(np.sum(valid))

    if inverted != 0:
        raise RuntimeError(f"{path}: {inverted} inverted closed shells!")
    if outward_ok != outward_total:
        raise RuntimeError(f"{path}: outward normals {outward_ok}/{outward_total}")
    if c0_min < 0.27 or c0_min > 0.90 or (c0_max - c0_min) < 0.08:
        raise RuntimeError(f"{path}: bad linear COLOR_0 [{c0_min:.3f}..{c0_max:.3f}]")

    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)
    size = maxs - mins
    max_r = float(np.max(np.hypot(pos[:, 0], pos[:, 2])))

    if abs(float(mins[1]) - (-SKIRT_DEPTH_M)) > 0.01:
        raise RuntimeError(f"{path}: min_y={mins[1]:.4f} != -{SKIRT_DEPTH_M:.2f}")
    if abs(float(maxs[1]) - TARGET_ABOVE_GROUND_M) > 0.05:
        raise RuntimeError(f"{path}: max_y={maxs[1]:.4f} != {TARGET_ABOVE_GROUND_M:.2f}")

    return {
        "id": ASSET_ID,
        "triangles": tris,
        "vertices": verts,
        "height_m": round(float(size[1]), 3),
        "above_ground_m": round(float(maxs[1]), 3),
        "buried_depth_m": round(float(-mins[1]), 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(float(v), 3) for v in mins],
        "aabb_size_m": [round(float(v), 3) for v in size],
        "c0_linear": [round(c0_min, 3), round(c0_max, 3)],
        "shells": shells,
        "inverted_shells": inverted,
        "outward_normals": f"{outward_ok}/{outward_total}",
        "texture": uri,
    }


# ---------------------------------------------------------------------------
# 4-Panel Verification Sheet (Front 3/4, Rear 3/4, Z=0 Skirt, 35-deg Slope)
# ---------------------------------------------------------------------------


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


def _add_reference_post(loc: tuple[float, float, float]) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.075, depth=1.8, location=(loc[0], loc[1], loc[2] + 0.9))
    post = bpy.context.active_object
    post.name = "ref_post_1_8m"
    post.data.materials.append(_make_simple_mat("RefPost", (0.90, 0.34, 0.08, 1.0)))
    return post


def _add_slope_plane(
    x0: float,
    x1: float,
    y_half: float,
    z_at_x,
    mat: bpy.types.Material,
    name: str,
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    z0, z1 = z_at_x(x0), z_at_x(x1)
    verts = [(x0, -y_half, z0), (x1, -y_half, z1), (x1, y_half, z1), (x0, y_half, z0)]
    mesh.from_pydata(verts, [], [(0, 1, 2, 3)])
    mesh.update()
    obj.data.materials.append(mat)
    return obj


def _add_datum_bar(
    x0: float,
    x1: float,
    y_pos: float,
    z_at_x,
    thickness: float,
    mat: bpy.types.Material,
    name: str,
) -> bpy.types.Object:
    z0, z1 = z_at_x(x0), z_at_x(x1)
    cx, cz = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
    dx, dz = x1 - x0, z1 - z0
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx, y_pos, cz))
    bar = bpy.context.active_object
    bar.name = name
    bar.scale = (math.hypot(dx, dz), thickness, thickness)
    bar.rotation_euler = (0.0, -math.atan2(dz, dx), 0.0)
    bar.visible_shadow = False
    bar.data.materials.append(mat)
    return bar


def _render_panel(
    framed: list[bpy.types.Object],
    out_path: str,
    res_x: int,
    res_y: int,
    elev_factor: float,
    clip_below_z0: bool,
    samples: int = 32,
) -> None:
    bpy.context.view_layer.update()
    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for ob in framed:
        for v in ob.data.vertices:
            w = ob.matrix_world @ v.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    if clip_below_z0:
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
    world = scene.world or bpy.data.worlds.new("JunglePreview")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.58, 0.74, 0.69, 1.0)
        bg.inputs[1].default_value = 0.85

    lights: list[bpy.types.Object] = []
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.75
    sun.data.color = (1.0, 0.95, 0.82)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-38))
    lights.append(sun)

    bpy.ops.object.light_add(type="AREA", location=(centre.x - 4.0, mn.y - 18.0, centre.z + 8.0))
    fill = bpy.context.active_object
    fill.data.energy = 900.0
    fill.data.size = 24.0
    fill.data.color = (0.80, 0.92, 0.90)
    fill.rotation_euler = (math.radians(72), 0.0, 0.0)
    lights.append(fill)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.18
    proj_h = (span.z * 1.04 + span.y * elev_factor) * 1.24
    vis_h = width * res_y / res_x
    if vis_h < proj_h:
        width = proj_h * res_x / res_y
    cam.data.ortho_scale = width
    dist = max(span.x, span.y, span.z) * 2.4 + 16.0
    cam.location = centre + Vector((0.0, -dist, dist * elev_factor))
    fwd = (centre - cam.location).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.clip_start = 0.1
    cam.data.clip_end = dist * 6.0
    scene.camera = cam
    lights.append(cam)

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    bpy.ops.render.render(write_still=True)

    for ob in lights:
        bpy.data.objects.remove(ob, do_unlink=True)


def render_verification_sheet(base_obj: bpy.types.Object, out_path: str) -> None:
    """Render 2x2 verification sheet (`tools/models/previews/pp_cliff_moss_a.png`):
    Top-Left:     Front 3/4 on jungle floor (Z=0) with 1.8 m orange scale post
    Top-Right:    Rear/side 3/4 (145 deg yaw) on jungle floor (Z=0)
    Bottom-Left:  Translucent Z=0 datum plane revealing -5.50 m buried bedrock skirt
    Bottom-Right: 35-degree jungle hillside slope grounding test
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    base_obj.hide_render = True
    pw, ph = 960, 620
    tmp_paths = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_p{i}.png") for i in range(4)]

    # Place reference post cleanly outside the cliff's bounding radius
    max_r = max(math.hypot(v.co.x, v.co.y) for v in base_obj.data.vertices if v.co.z >= -0.05)
    post_x = -(max_r + 1.45)

    def make_dup(name: str, loc: tuple[float, float, float], yaw_deg: float) -> bpy.types.Object:
        dup = base_obj.copy()
        dup.data = base_obj.data.copy()
        dup.name = name
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        dup.location = loc
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        return dup

    # Panel 0: Front 3/4 with 1.8 m reference post
    p0_objs = [make_dup("p0_cliff", (0.0, 0.0, 0.0), -18.0), _add_reference_post((post_x, -1.0, 0.0))]
    g0 = _add_slope_plane(-32.0, 32.0, 32.0, lambda _x: 0.0, _make_simple_mat("JungleFloor", (0.20, 0.36, 0.20, 1.0)), "Ground0")
    _render_panel(p0_objs, tmp_paths[0], pw, ph, elev_factor=0.22, clip_below_z0=True)
    for ob in p0_objs + [g0]:
        bpy.data.objects.remove(ob, do_unlink=True)

    # Panel 1: Rear/side 3/4 (145 deg yaw)
    p1_objs = [make_dup("p1_cliff", (0.0, 0.0, 0.0), 145.0), _add_reference_post((post_x, -1.0, 0.0))]
    g1 = _add_slope_plane(-32.0, 32.0, 32.0, lambda _x: 0.0, _make_simple_mat("JungleFloor1", (0.20, 0.36, 0.20, 1.0)), "Ground1")
    _render_panel(p1_objs, tmp_paths[1], pw, ph, elev_factor=0.22, clip_below_z0=True)
    for ob in p1_objs + [g1]:
        bpy.data.objects.remove(ob, do_unlink=True)

    # Panel 2: Translucent Z=0 datum plane revealing -5.50 m buried bedrock skirt
    p2_cliff = make_dup("p2_cliff", (0.0, 0.0, 0.0), -18.0)
    p2_post = _add_reference_post((post_x, -1.0, 0.0))
    p2_plane = _add_slope_plane(-8.4, 8.4, 5.4, lambda _x: 0.0, _make_simple_mat("DatumZ0", (0.22, 0.42, 0.24, 1.0), alpha=0.42), "DatumPlane")
    p2_bar = _add_datum_bar(-8.4, 8.4, -5.35, lambda _x: 0.0, 0.11, _make_simple_mat("DatumWhite", (0.95, 0.98, 1.0, 1.0)), "DatumBar")
    _render_panel([p2_cliff, p2_post, p2_plane], tmp_paths[2], pw, ph, elev_factor=0.14, clip_below_z0=False)
    for ob in (p2_cliff, p2_post, p2_plane, p2_bar):
        bpy.data.objects.remove(ob, do_unlink=True)

    # Panel 3: 35-degree steep jungle hillside grounding test
    tan35 = math.tan(math.radians(35.0))

    def slope_z(x: float) -> float:
        return -x * tan35

    p3_cliff = make_dup("p3_cliff", (0.0, 0.0, 0.0), -22.0)
    p3_plane = _add_slope_plane(-9.2, 9.2, 5.6, slope_z, _make_simple_mat("Slope35", (0.24, 0.42, 0.22, 1.0), alpha=0.62), "SlopePlane")
    p3_bar = _add_datum_bar(-9.2, 9.2, -5.55, slope_z, 0.12, _make_simple_mat("SlopeYellow", (0.98, 0.86, 0.34, 1.0)), "SlopeBar")
    _render_panel([p3_cliff, p3_plane], tmp_paths[3], pw, ph, elev_factor=0.14, clip_below_z0=False)
    for ob in (p3_cliff, p3_plane, p3_bar):
        bpy.data.objects.remove(ob, do_unlink=True)

    border = 4
    full_w = pw * 2 + border
    full_h = ph * 2 + border
    canvas = np.full((full_h, full_w, 4), [0.10, 0.15, 0.14, 1.0], dtype=np.float32)

    placements = [
        (0, ph + border),
        (pw + border, ph + border),
        (0, 0),
        (pw + border, 0),
    ]
    for p_path, (ox, oy) in zip(tmp_paths, placements):
        im = bpy.data.images.load(p_path)
        pix = np.empty(pw * ph * 4, dtype=np.float32)
        im.pixels.foreach_get(pix)
        canvas[oy : oy + ph, ox : ox + pw, :] = pix.reshape(ph, pw, 4)
        bpy.data.images.remove(im)
        os.remove(p_path)

    out_img = bpy.data.images.new(os.path.basename(out_path), full_w, full_h, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"rendered {out_path} ({full_w}x{full_h})")


def main() -> int:
    do_export = "--preview-only" not in sys.argv
    force_tex = "--regen-tex" in sys.argv
    tex_dir = TEX_DIR if do_export else PREVIEW_TEX_DIR

    clear_scene()
    tex_path = ensure_mossline_texture(tex_dir, force=force_tex)
    obj = build_cliff_moss_a(tex_path)

    if do_export:
        gltf_path = export_gltf(obj)
        stats = inspect_gltf(gltf_path)
        print(f"exported {gltf_path}")
        print(json.dumps(stats, indent=2))

    preview_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    render_verification_sheet(obj, preview_path)
    print("PP_CLIFF_MOSS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
