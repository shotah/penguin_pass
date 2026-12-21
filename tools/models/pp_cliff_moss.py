# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized travel-poster mossy jungle karst cliff rib (`pp_cliff_moss_a`).

Midground tropical rainforest karst counterpart to alpine `pp_cliff_granite_a/b`
and desert `pp_cliff_sandstone_a`:
- Deeply fused, multi-tiered geological karst limestone rib sculpted via
  deterministic half-space cleavage planes (`bmesh.ops.bisect_plane`) sharing a
  consistent geological bedding dip, with 9 interlocking stepped karst ledges,
  asymmetric cleaved karst crown spires, projecting front/rear fracture
  buttresses, crisp 1-segment chamfer bevels on primary arêtes, default smooth
  shading (`face.smooth = True`), and selective sharp creases (`EDGE_SPLIT`) on
  true geological arêtes and stepped ledge drop-offs.
- Authors shared seamlessly tileable 512x512 matte material texture
  `../textures/stone_karst_mossy.png` anchored strictly to the jungle biome
  palette (`#546158` weathered karst limestone with calm painterly mineral
  planes, subtle vertical rain-dissolution fluting, restrained broken bedding
  fissures, and organic `#2F5934` / `#24543D` forest-moss patina — zero zebra
  stripes, zero camo blotches, zero neon lime).
- Flared solid buried bedrock skirt extending to Blender `Z = -5.50 m`
  (`glTF Y = -5.50 m`) so the rib seats cleanly on 35+ deg jungle hillsides.

Outputs:
- `godot/assets/penguin-pass/textures/stone_karst_mossy.png` (shared material texture)
- `godot/assets/penguin-pass/models/pp_cliff_moss_a.gltf` (+ `.bin`)
- `tools/models/previews/pp_cliff_moss_a.png` (4-panel verification sheet)
- `tools/models/previews/pp_cliff_moss_a_tile.png` (2x2 seamless tile check)

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_cliff_moss.py"
Pass `--preview-only` to skip writing assets into `godot/assets/penguin-pass/`.
Pass `--regen-tex` to force-regenerate `stone_karst_mossy.png`.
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
TEX_NAME = "stone_karst_mossy.png"
TEX_SIZE = 512

SKIRT_DEPTH_M = 5.50
SKIRT_FLARE = 1.12
TARGET_ABOVE_GROUND_M = 9.80
SHARP_ANGLE_DEG = 38.0
TRI_BUDGET_MIN = 300
TRI_BUDGET_MAX = 800

# Shared geological karst limestone bedding dip across all fused tiers (~6.5 deg dip)
BEDDING_DIP_NORMAL = Vector((-0.095, 0.055, 1.0)).normalized()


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


def _np_smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


# ---------------------------------------------------------------------------
# Shared Material-Named Tileable Texture: `stone_karst_mossy.png`
# ---------------------------------------------------------------------------


def ensure_karst_mossy_texture(out_dir: str, force: bool = False) -> str:
    """Create shared seamlessly tileable 512x512 matte `stone_karst_mossy.png`.

    Stylized travel-poster tropical karst limestone (no zebra stripes, no camo):
    - Calm, broad weathered karst limestone base centered cleanly on `#546158`
      (0.329, 0.380, 0.345), lifting to pale mineral planes `#6E7B70` and
      dipping to cool humid karst shade `#3F4D46`.
    - Gentle anisotropic horizontal limestone bedding & broken hairline joints
      (never periodic wavy ribbons!) + subtle vertical tropical rain-wash
      dissolution fluting.
    - Restrained organic forest-moss patina (`#2F5934` / `#24543D`) tucked into
      weathered crevices and damp vertical seepage pockets so 3D karst geometry
      and stepped mossy shelves read with crisp *Firewatch* clarity.
    """
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, TEX_NAME)
    if not force and os.path.isfile(path):
        print(f"reusing existing {path}")
        return path

    n = TEX_SIZE

    # All strictly periodic on [0, 1)^2 -> guaranteed seamless 2x2 repeat
    broad = _fbm_periodic_grid(n, 3, 3, 3, seed=907)
    med = _fbm_periodic_grid(n, 6, 6, 3, seed=919)
    # Anisotropic horizontal limestone stratification (4:1 horizontal:vertical,
    # non-periodic waves -> calm natural broken limestone strata, zero zebra stripes)
    strata_h = _fbm_periodic_grid(n, 2, 7, 3, seed=929)
    strata_fine = _fbm_periodic_grid(n, 3, 14, 2, seed=947)
    # Anisotropic vertical karst rain-dissolution fluting (3:1 vertical:horizontal)
    flute_v = _fbm_periodic_grid(n, 8, 2, 3, seed=941)
    # Soft organic weathered moss & damp limestone patina fields (no contour-ring loops!)
    moss_macro = _fbm_periodic_grid(n, 4, 5, 3, seed=977)
    moss_h = _fbm_periodic_grid(n, 3, 8, 3, seed=983)
    moss_detail = _fbm_periodic_grid(n, 10, 10, 2, seed=991)
    grain = _fbm_periodic_grid(n, 28, 28, 2, seed=1009)

    # 1) Calm, broad weathered karst limestone mineral base anchored on #546158
    dark_karst = np.array([0.274, 0.328, 0.300], dtype=np.float32)   # #46544D cool humid karst recess
    mid_karst = np.array([0.352, 0.402, 0.366], dtype=np.float32)    # #5A675D anchored on #546158
    lit_karst = np.array([0.468, 0.512, 0.470], dtype=np.float32)    # #778378 sunlit weathered limestone

    # Blend broad stone planes + calm horizontal bedding + gentle vertical karst fluting
    base_t = np.clip(
        0.42 * broad + 0.28 * strata_h + 0.16 * flute_v + 0.08 * med + 0.06 * strata_fine,
        0.0,
        1.0,
    )
    rock = np.where(
        base_t[..., None] < 0.5,
        dark_karst + (mid_karst - dark_karst) * (base_t[..., None] * 2.0),
        mid_karst + (lit_karst - mid_karst) * ((base_t[..., None] - 0.5) * 2.0),
    )

    # Subtle pale vertical travertine/calcite mineral wash on dry karst ribs
    calcite = _np_smoothstep(0.62, 0.86, 0.58 * flute_v + 0.42 * broad) * 0.24
    calcite_col = np.array([0.525, 0.562, 0.520], dtype=np.float32)
    rock = rock * (1.0 - calcite[..., None]) + calcite_col * calcite[..., None]

    # Gentle horizontal weathered bedding recesses (soft darkened mineral bands, zero squiggles)
    bed_recess = _np_smoothstep(0.32, 0.14, 0.65 * strata_h + 0.35 * strata_fine) * 0.38
    recess_col = np.array([0.240, 0.294, 0.270], dtype=np.float32)
    rock = rock * (1.0 - bed_recess[..., None]) + recess_col * bed_recess[..., None]

    # 2) Restrained, painterly forest moss (#2F5934 / #24543D) nestled softly into
    # horizontal bedding recesses and damp vertical karst flutes (~14-18% cover, zero camo!)
    deep_moss = np.array([0.150, 0.312, 0.220], dtype=np.float32)    # #265038 deep crevice moss
    core_moss = np.array([0.184, 0.349, 0.204], dtype=np.float32)    # #2F5934 exact palette anchor
    olive_moss = np.array([0.236, 0.392, 0.230], dtype=np.float32)   # #3C643B muted weathered moss

    mt = np.clip(0.55 * broad + 0.30 * moss_detail + 0.15 * flute_v, 0.0, 1.0)
    moss = np.where(
        mt[..., None] < 0.5,
        deep_moss + (core_moss - deep_moss) * (mt[..., None] * 2.0),
        core_moss + (olive_moss - core_moss) * ((mt[..., None] - 0.5) * 2.0),
    )

    # Moss prefers horizontal karst bedding niches + damp shaded vertical rain-flutes
    niche_field = 0.42 * (1.0 - strata_h) + 0.34 * moss_h + 0.24 * moss_detail
    niche_moss = _np_smoothstep(0.58, 0.78, niche_field) * 0.72
    seep_field = 0.48 * (1.0 - flute_v) + 0.32 * moss_macro + 0.20 * moss_detail
    seep_moss = _np_smoothstep(0.62, 0.80, seep_field) * 0.62
    moss_mask = np.clip(np.maximum(niche_moss, seep_moss), 0.0, 0.80)

    # Soft muted lichen transition halo so moss blends organically into limestone
    lichen_w = _np_smoothstep(0.49, 0.63, np.maximum(niche_field, seep_field)) * (1.0 - moss_mask) * 0.26
    lichen_col = np.array([0.295, 0.385, 0.312], dtype=np.float32)

    rgb = rock * (1.0 - lichen_w[..., None]) + lichen_col * lichen_w[..., None]
    rgb = rgb * (1.0 - moss_mask[..., None]) + moss * moss_mask[..., None]

    # Calm matte mineral grain (zero high-frequency grit at 800p)
    rgb *= (0.975 + 0.050 * (grain - 0.5))[..., None]
    rgb = np.clip(rgb, 0.0, 1.0)

    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    lmin, lmean, lmax = float(luma.min()), float(luma.mean()), float(luma.max())
    if lmin < 0.18 or lmax > 0.88:
        raise RuntimeError(
            f"{TEX_NAME}: sRGB luma [{lmin:.3f}..{lmax:.3f}] outside safe matte [0.18..0.88]"
        )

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
    moss_frac = float(np.mean(moss_mask > 0.30)) * 100.0
    print(
        f"wrote {path} ({n}x{n}, sRGB luma min={lmin:.3f} mean={lmean:.3f} max={lmax:.3f}, "
        f"moss_cover={moss_frac:.1f}%)"
    )
    return path


def render_tile_preview(tex_path: str, out_path: str) -> None:
    """Write a clean 2x2 repeat PNG of `stone_karst_mossy.png` to inspect tile seams."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    im = bpy.data.images.load(tex_path, check_existing=False)
    w, h = im.size[0], im.size[1]
    pix = np.empty(w * h * 4, dtype=np.float32)
    im.pixels.foreach_get(pix)
    bpy.data.images.remove(im)
    tile = pix.reshape(h, w, 4)
    tiled = np.tile(tile, (2, 2, 1))
    out_img = bpy.data.images.new(os.path.basename(out_path), w * 2, h * 2, alpha=False)
    out_img.pixels.foreach_set(tiled.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"wrote {out_path} ({w * 2}x{h * 2} 2x2 tile check)")


# ---------------------------------------------------------------------------
# Stepped Geological Karst Cliff Rib Builder (Smooth + Selective Sharp Creases)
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


def build_karst_lobe(
    seed: int,
    radii: tuple[float, float, float],
    side_cuts: int,
    top_cuts: int,
    chip_cuts: int,
    taper_tilt: tuple[float, float],
    terrace_top: bool = True,
    terrace_tilt_jitter: float = 0.06,
    custom_planes: list[tuple[Vector, Vector]] | None = None,
    bevel_width: float = 0.14,
    bevel_min_angle_deg: float = 32.0,
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bmesh.types.BMesh:
    """Carve one stepped geological karst rock tier via deterministic fracture planes."""
    rx, ry, rz = radii
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=max(rx, ry, rz) * 4.4)
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector((0.0, 0.0, rz * 0.45)))

    z_floor = -(max(rx, ry) * 0.50 + 0.30)
    _bisect_solid(bm, Vector((0.0, 0.0, z_floor)), Vector((0.0, 0.0, -1.0)))

    # 1. Steep, uneven vertical karst fracture flanks (slight batter widest at base)
    for i in range(side_cuts):
        base_ang = (i / side_cuts) * math.tau
        jitter = (hash1(seed * 17.3 + i * 5.1) - 0.5) * (math.tau / side_cuts) * 0.58
        ang = base_ang + jitter
        tilt = taper_tilt[0] + (taper_tilt[1] - taper_tilt[0]) * hash1(seed * 23.1 + i * 7.7)
        n = Vector(
            (math.cos(ang) * math.cos(tilt), math.sin(ang) * math.cos(tilt), math.sin(tilt))
        ).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = r_dir * (0.76 + 0.28 * hash1(seed * 31.7 + i * 11.3))
        _bisect_solid(bm, n * d + Vector((0.0, 0.0, rz * 0.20)), n)

    # 2. Shared-dip geological karst bedding terrace shelf
    if terrace_top:
        jx = (hash1(seed * 41.2) - 0.5) * terrace_tilt_jitter
        jy = (hash1(seed * 43.8) - 0.5) * terrace_tilt_jitter
        top_n = (BEDDING_DIP_NORMAL + Vector((jx, jy, 0.0))).normalized()
        _bisect_solid(bm, Vector((0.0, 0.0, rz)), top_n)

    # 3. Explicit sculptural cleavage planes (stepped shoulders, ridges, overhangs)
    if custom_planes:
        for p_co, p_no in custom_planes:
            _bisect_solid(bm, p_co, p_no)

    # 4. Secondary upper shoulder cleavage facets
    for i in range(top_cuts):
        ang = hash1(seed * 53.9 + i * 13.7) * math.tau
        elev = 0.50 + 0.48 * hash1(seed * 59.1 + i * 17.3)
        n = Vector(
            (math.cos(ang) * math.cos(elev), math.sin(ang) * math.cos(elev), math.sin(elev))
        ).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = (r_dir * math.cos(elev) + rz * math.sin(elev)) * (
            0.75 + 0.19 * hash1(seed * 67.3 + i * 19.1)
        )
        _bisect_solid(bm, n * d, n)

    # 5. Asymmetric corner fracture chips to break symmetry and add secondary ledges
    for i in range(chip_cuts):
        ang = hash1(seed * 83.3 + i * 29.1) * math.tau
        elev = 0.18 + 0.64 * hash1(seed * 89.7 + i * 31.3)
        n = Vector(
            (math.cos(ang) * math.cos(elev), math.sin(ang) * math.cos(elev), math.sin(elev))
        ).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = (r_dir * math.cos(elev) + rz * math.sin(elev)) * (
            0.78 + 0.22 * hash1(seed * 97.1 + i * 37.9)
        )
        _bisect_solid(bm, n * d, n)

    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.045)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])

    # Crisp 1-segment chamfer bevel on primary exterior geological arêtes so sunlight
    # catches the ridges cleanly at 1280x800 while keeping total tris inside 300-800.
    if bevel_width > 0.0:
        bm.normal_update()
        min_ang = math.radians(bevel_min_angle_deg)
        ridge_edges = [
            e
            for e in bm.edges
            if len(e.link_faces) == 2
            and e.calc_face_angle(0.0) > min_ang
            and e.calc_length() > bevel_width * 2.1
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
            bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.025)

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


def build_cliff_moss_a(tex_path: str) -> bpy.types.Object:
    """Build `pp_cliff_moss_a`: dramatic 10-tier stepped mossy karst rib (~700-790 tris)."""
    lobes = [
        # 1. Primary soaring karst spire (~9.8 m) with dramatic asymmetric cleaved karst crown
        build_karst_lobe(
            seed=401,
            radii=(2.45, 1.95, 10.20),
            side_cuts=9,
            top_cuts=3,
            chip_cuts=3,
            taper_tilt=(0.08, 0.23),
            terrace_top=False,
            custom_planes=[
                # Sweeping asymmetric karst peak bevel sloping toward +X / -Y
                (Vector((0.25, -0.10, 9.20)), Vector((0.46, -0.22, 0.86))),
                # Counter-cleavage forming a proud karst knife-crest (never a blunt block!)
                (Vector((-0.55, 0.30, 9.05)), Vector((-0.54, 0.34, 0.77))),
                # Upper stepped karst shelf notch cut cleanly into the front-right brow
                (Vector((0.85, -0.85, 7.65)), Vector((0.28, -0.48, 0.83))),
            ],
            bevel_width=0.14,
            offset=(-0.45, 0.20, 0.0),
            rot_deg=(1.5, -2.5, 10.0),
        ),
        # 2. Secondary karst escarpment peak (~7.4 m) — clear height step below main spire
        build_karst_lobe(
            seed=419,
            radii=(2.40, 1.90, 7.65),
            side_cuts=8,
            top_cuts=2,
            chip_cuts=3,
            taper_tilt=(0.08, 0.22),
            terrace_top=False,
            custom_planes=[
                # Slanted karst cap dipping down-right for strong asymmetric step
                (Vector((0.30, 0.08, 7.05)), Vector((0.48, -0.20, 0.85))),
                (Vector((-0.70, 0.32, 6.95)), Vector((-0.44, 0.32, 0.84))),
            ],
            bevel_width=0.13,
            offset=(1.45, 0.40, -0.05),
            rot_deg=(-1.0, 2.5, -16.0),
        ),
        # 3. High left-flank stepped karst shoulder ledge (~6.3 m) with tilted bedding terrace
        build_karst_lobe(
            seed=433,
            radii=(2.55, 2.05, 6.45),
            side_cuts=8,
            top_cuts=2,
            chip_cuts=3,
            taper_tilt=(0.09, 0.23),
            terrace_top=True,
            terrace_tilt_jitter=0.05,
            custom_planes=[
                # Diagonal karst shoulder cleave dropping off to the left
                (Vector((-1.35, -0.45, 5.35)), Vector((-0.55, -0.25, 0.80))),
            ],
            bevel_width=0.13,
            offset=(-1.75, 0.20, -0.06),
            rot_deg=(1.5, -2.0, 24.0),
        ),
        # 4. Mid-front projecting karst escarpment prow (~5.2 m)
        build_karst_lobe(
            seed=449,
            radii=(2.60, 1.95, 5.35),
            side_cuts=8,
            top_cuts=2,
            chip_cuts=3,
            taper_tilt=(0.09, 0.24),
            terrace_top=True,
            terrace_tilt_jitter=0.05,
            custom_planes=[
                (Vector((0.40, -1.40, 4.30)), Vector((0.24, -0.54, 0.81))),
            ],
            bevel_width=0.12,
            offset=(0.55, -1.25, -0.08),
            rot_deg=(-1.5, 1.5, -18.0),
        ),
        # 5. Rear stepped karst counter-bastion (~5.8 m) — dramatic 360-deg silhouette
        build_karst_lobe(
            seed=463,
            radii=(2.70, 1.95, 5.95),
            side_cuts=8,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.08, 0.22),
            terrace_top=True,
            terrace_tilt_jitter=0.05,
            custom_planes=[
                (Vector((-0.30, 1.35, 4.85)), Vector((-0.26, 0.56, 0.79))),
            ],
            bevel_width=0.12,
            offset=(-0.35, 1.55, -0.06),
            rot_deg=(-1.5, -1.5, 158.0),
        ),
        # 6. Mid-right stepped limestone terrace spur (~4.3 m)
        build_karst_lobe(
            seed=479,
            radii=(2.45, 1.95, 4.45),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.11, 0.27),
            terrace_top=True,
            terrace_tilt_jitter=0.05,
            custom_planes=[
                (Vector((1.30, -0.50, 3.55)), Vector((0.52, -0.32, 0.79))),
            ],
            bevel_width=0.11,
            offset=(2.20, -0.50, -0.08),
            rot_deg=(-1.0, 2.0, -32.0),
        ),
        # 7. Lower-left stepped bedding terrace bench (~3.3 m)
        build_karst_lobe(
            seed=491,
            radii=(2.60, 2.10, 3.40),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.13, 0.29),
            terrace_top=True,
            terrace_tilt_jitter=0.04,
            custom_planes=[
                (Vector((-1.35, -0.80, 2.60)), Vector((-0.48, -0.40, 0.78))),
            ],
            bevel_width=0.11,
            offset=(-2.25, -1.00, -0.08),
            rot_deg=(1.5, -1.5, 36.0),
        ),
        # 8. Low front-centre fractured karst footstool / talus ledge (~2.5 m)
        build_karst_lobe(
            seed=503,
            radii=(2.50, 1.95, 2.60),
            side_cuts=7,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.15, 0.34),
            terrace_top=True,
            terrace_tilt_jitter=0.04,
            bevel_width=0.10,
            offset=(-0.40, -1.90, -0.08),
            rot_deg=(2.0, 1.0, -12.0),
        ),
        # 9. Low rear-right stepped karst apron (~3.1 m)
        build_karst_lobe(
            seed=521,
            radii=(2.50, 2.05, 3.20),
            side_cuts=7,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.14, 0.30),
            terrace_top=True,
            terrace_tilt_jitter=0.04,
            bevel_width=0.10,
            offset=(1.45, 1.65, -0.08),
            rot_deg=(-1.5, 1.5, 128.0),
        ),
        # 10. Low front-right stepped bedrock outcrop bench (~2.1 m) anchoring right flank
        build_karst_lobe(
            seed=541,
            radii=(2.35, 1.85, 2.20),
            side_cuts=6,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.16, 0.35),
            terrace_top=True,
            terrace_tilt_jitter=0.04,
            bevel_width=0.10,
            offset=(2.35, -1.45, -0.08),
            rot_deg=(-1.0, 2.0, -42.0),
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

    # Extrude buried skirts and combine watertight 2-manifold karst lobes
    combined = bmesh.new()
    for lobe in lobes:
        _extrude_buried_skirt(lobe, ASSET_ID, SKIRT_DEPTH_M, SKIRT_FLARE)
        bmesh.ops.triangulate(lobe, faces=lobe.faces[:])
        bmesh.ops.recalc_face_normals(lobe, faces=lobe.faces[:])
        tmp = bpy.data.meshes.new("_tmp_lobe")
        lobe.to_mesh(tmp)
        lobe.free()
        combined.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)

    non_manifold = sum(1 for e in combined.edges if len(e.link_faces) != 2)
    if non_manifold != 0:
        raise RuntimeError(f"{ASSET_ID}: {non_manifold} non-manifold edges")

    combined.normal_update()

    # Default smooth shading on all faces (except flat -5.50 m bottom cap) paired with
    # selective sharp creases on true geological arêtes (>= SHARP_ANGLE_DEG).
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

    # Paint world-aligned UVs & smooth continuous karst/moss vertex colours BEFORE EdgeSplit
    _assign_karst_uvs(obj)
    _paint_karst_vertex_colors(obj)
    obj.data.update()

    # Apply EDGE_SPLIT strictly on our marked selective sharp creases so both Cycles
    # previews and glTF export preserve crisp geological arêtes & smooth continuous planes.
    es = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    es.use_edge_angle = False
    es.use_edge_sharp = True

    tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    print(f"built {ASSET_ID}: tris={tris}, sharp_creases={sharp_edges}")
    return obj


def _assign_karst_uvs(obj: bpy.types.Object) -> None:
    """World-aligned seamless triplanar UVs keeping karst bedding strata continuous."""
    mesh = obj.data
    if not mesh.uv_layers:
        mesh.uv_layers.new(name="UVMap")
    uv_data = mesh.uv_layers.active.data

    uv_scale = 0.165
    v_scale = 0.175

    for poly in mesh.polygons:
        n = poly.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            if az >= 0.72:
                u = co.x * uv_scale
                v = co.y * uv_scale
            else:
                u = (co.x if ay >= ax else co.y) * uv_scale
                v = (co.z + 0.095 * co.x - 0.055 * co.y) * v_scale
            uv_data[li].uv = (u, v)


def _paint_karst_vertex_colors(obj: bpy.types.Object) -> None:
    """Smooth continuous linear COLOR_0 shading (karst limestone + `#2F5934` forest moss).

    Note: Blender `FLOAT_COLOR` stores linear RGB directly into glTF `COLOR_0`.
    - Exposed steep karst walls stay clean and readable (`0.90..1.00` linear) so
      `stone_karst_mossy.png` reads crisply at `#546158` weathered karst.
    - Upward-facing stepped karst ledges & fracture shelves shift smoothly into
      forest moss `#2F5934` (linear multiplier `(0.38, 0.84, 0.42)`, zero neon!).
    - Cool humid shadow AO (`#254A54` bias) grounds overhangs, the base collar,
      and the `-5.50 m` skirt while staying strictly `>= 0.34` linear.
    """
    mesh = obj.data
    for layer in list(mesh.color_attributes):
        mesh.color_attributes.remove(layer)
    col_layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0

    z_max = max(v.co.z for v in mesh.vertices)
    above_areas = sorted(p.area for p in mesh.polygons if p.center.z >= -1e-4)
    bevel_thresh = above_areas[len(above_areas) // 3] if above_areas else 0.0

    for poly in mesh.polygons:
        fn = poly.normal
        is_buried = poly.center.z < -1e-4
        # Crisp sunlit rim highlight on narrow chamfered karst arêtes
        is_chamfer = (not is_buried) and (poly.area <= bevel_thresh) and (fn.z > -0.10)
        edge_lift = 0.07 if is_chamfer else 0.0

        # Upward-facing stepped karst shelves collect velvety forest moss (#2F5934)
        ledge_w = smoothstep(0.52, 0.82, fn.z)
        under_w = smoothstep(0.08, 0.60, -fn.z)

        for li in poly.loop_indices:
            vert = mesh.vertices[mesh.loops[li].vertex_index]
            co = vert.co
            h_norm = clamp(co.z / max(z_max, 1e-4), 0.0, 1.0)

            macro = fbm3_scalar(co.x * 0.28, co.y * 0.28, co.z * 0.24, 419.3)
            runoff_n = fbm3_scalar(co.x * 0.50, co.y * 0.50, co.z * 0.14, 613.7)

            # Exposed karst limestone walls stay crisp & clean (~0.92..1.00 linear)
            rock_lum = 0.91 + 0.07 * h_norm + 0.05 * (macro - 0.5) + edge_lift
            r = rock_lum * 0.97
            g = rock_lum * 1.00
            b = rock_lum * 0.97

            # Rich forest moss (#2F5934) on stepped horizontal karst ledges & upper shelf lips
            above_fade = smoothstep(-0.05, 0.70, co.z)
            wall_seep = (
                0.22
                * (1.0 - ledge_w)
                * smoothstep(0.56, 0.82, runoff_n)
                * smoothstep(0.20, 0.64, h_norm)
                * (1.0 - under_w)
            )
            moss_w = clamp((0.92 * ledge_w * (0.82 + 0.22 * macro) + wall_seep) * above_fade, 0.0, 0.95)

            # Linear multiplier turning weathered karst cleanly into #2F5934 forest moss
            moss_r = 0.38 + 0.05 * (macro - 0.5) + 0.03 * h_norm
            moss_g = 0.84 + 0.07 * (macro - 0.5) + 0.04 * h_norm
            moss_b = 0.42 + 0.05 * (macro - 0.5)

            r = r * (1.0 - moss_w) + moss_r * moss_w
            g = g * (1.0 - moss_w) + moss_g * moss_w
            b = b * (1.0 - moss_w) + moss_b * moss_w

            # Cool humid shadow on overhangs & downward-angled facets
            if under_w > 0.0:
                r *= 1.0 - 0.26 * under_w
                g *= 1.0 - 0.18 * under_w
                b *= 1.0 - 0.12 * under_w

            # Continuous cool humid grounding AO at base collar & down -5.50 m buried skirt
            if co.z < 0.0:
                d = clamp(-co.z / SKIRT_DEPTH_M, 0.0, 1.0)
                ao = 0.80 - 0.22 * (d ** 0.85)
                r *= ao * 0.86
                g *= ao * 0.95
                b *= ao * 1.02
            else:
                base_ao = (1.0 - smoothstep(0.0, 1.8, co.z)) * 0.18
                r *= 1.0 - base_ao * 1.12
                g *= 1.0 - base_ao * 0.92
                b *= 1.0 - base_ao * 0.82

            col_layer.data[li].color = (
                clamp(r, 0.34, 1.0),
                clamp(g, 0.44, 1.0),
                clamp(b, 0.38, 1.0),
                1.0,
            )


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
    """Verify glTF contract, bounds, tri budget, outward normals, closed shells, and COLOR_0."""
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
    if not (TRI_BUDGET_MIN <= tris <= TRI_BUDGET_MAX):
        raise RuntimeError(
            f"{path}: triangles={tris} outside [{TRI_BUDGET_MIN}..{TRI_BUDGET_MAX}]"
        )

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
    if c0_min < 0.27 or c0_min > 0.90 or (c0_max - c0_min) < 0.12:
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
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=12, radius=0.075, depth=1.8, location=(loc[0], loc[1], loc[2] + 0.9)
    )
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
        bg.inputs[0].default_value = (0.56, 0.72, 0.68, 1.0)
        bg.inputs[1].default_value = 0.85

    lights: list[bpy.types.Object] = []
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.85
    sun.data.color = (1.0, 0.96, 0.84)
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-38))
    lights.append(sun)

    bpy.ops.object.light_add(type="AREA", location=(centre.x - 4.0, mn.y - 18.0, centre.z + 8.0))
    fill = bpy.context.active_object
    fill.data.energy = 900.0
    fill.data.size = 24.0
    fill.data.color = (0.78, 0.91, 0.90)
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

    floor_rgba = (0.08, 0.16, 0.09, 1.0)

    # Panel 0: Front 3/4 with 1.8 m reference post
    p0_objs = [
        make_dup("p0_cliff", (0.0, 0.0, 0.0), -18.0),
        _add_reference_post((post_x, -1.0, 0.0)),
    ]
    g0 = _add_slope_plane(
        -32.0, 32.0, 32.0, lambda _x: 0.0, _make_simple_mat("JungleFloor", floor_rgba), "Ground0"
    )
    _render_panel(p0_objs, tmp_paths[0], pw, ph, elev_factor=0.22, clip_below_z0=True)
    for ob in p0_objs + [g0]:
        bpy.data.objects.remove(ob, do_unlink=True)

    # Panel 1: Rear/side 3/4 (145 deg yaw)
    p1_objs = [
        make_dup("p1_cliff", (0.0, 0.0, 0.0), 145.0),
        _add_reference_post((post_x, -1.0, 0.0)),
    ]
    g1 = _add_slope_plane(
        -32.0, 32.0, 32.0, lambda _x: 0.0, _make_simple_mat("JungleFloor1", floor_rgba), "Ground1"
    )
    _render_panel(p1_objs, tmp_paths[1], pw, ph, elev_factor=0.22, clip_below_z0=True)
    for ob in p1_objs + [g1]:
        bpy.data.objects.remove(ob, do_unlink=True)

    # Panel 2: Translucent Z=0 datum plane revealing -5.50 m buried bedrock skirt
    p2_cliff = make_dup("p2_cliff", (0.0, 0.0, 0.0), -18.0)
    p2_post = _add_reference_post((post_x, -1.0, 0.0))
    p2_plane = _add_slope_plane(
        -9.6,
        9.6,
        6.0,
        lambda _x: 0.0,
        _make_simple_mat("DatumZ0", (0.12, 0.28, 0.14, 1.0), alpha=0.42),
        "DatumPlane",
    )
    p2_bar = _add_datum_bar(
        -9.6, 9.6, -5.95, lambda _x: 0.0, 0.12, _make_simple_mat("DatumWhite", (0.95, 0.98, 1.0, 1.0)), "DatumBar"
    )
    _render_panel([p2_cliff, p2_post, p2_plane], tmp_paths[2], pw, ph, elev_factor=0.14, clip_below_z0=False)
    for ob in (p2_cliff, p2_post, p2_plane, p2_bar):
        bpy.data.objects.remove(ob, do_unlink=True)

    # Panel 3: 35-degree steep jungle hillside grounding test
    tan35 = math.tan(math.radians(35.0))

    def slope_z(x: float) -> float:
        return -x * tan35

    p3_cliff = make_dup("p3_cliff", (0.0, 0.0, 0.0), -22.0)
    p3_plane = _add_slope_plane(
        -10.2,
        10.2,
        6.0,
        slope_z,
        _make_simple_mat("Slope35", (0.14, 0.30, 0.14, 1.0), alpha=0.60),
        "SlopePlane",
    )
    p3_bar = _add_datum_bar(
        -10.2, 10.2, -5.95, slope_z, 0.13, _make_simple_mat("SlopeYellow", (0.98, 0.86, 0.34, 1.0)), "SlopeBar"
    )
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
    tex_path = ensure_karst_mossy_texture(tex_dir, force=force_tex)
    render_tile_preview(tex_path, os.path.join(PREVIEW_DIR, f"{ASSET_ID}_tile.png"))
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
