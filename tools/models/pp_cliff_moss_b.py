# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized travel-poster stepped mossy jungle karst shoulder (`pp_cliff_moss_b`).

Pair mate of `pp_cliff_moss_a` (soaring vertical karst rib):
- Broad, asymmetric cascading stepped karst shoulder sculpted via deterministic
  half-space cleavage planes (`bmesh.ops.bisect_plane`) sharing a consistent
  limestone bedding dip, stepping down from a bold off-centre cantilevered karst
  crown (~8.10 m) across broad mossy limestone terraces and projecting fracture
  bastions to sweeping lower shoulder aprons (~11.5 m lateral spread).
- Reuses `godot/assets/penguin-pass/textures/stone_karst_mossy.png` read-only.
- Default smooth shading (`face.smooth = True`), crisp 1-segment chamfer bevels
  on primary geological arêtes, selective sharp creases (`EDGE_SPLIT` at 38 deg),
  smooth continuous `COLOR_0` (mossy stepped karst shelves + clean weathered karst
  walls + cool humid grounding AO), and flared solid `-5.50 m` buried bedrock skirt
  (`glTF Y = -5.50 m`) for 35+ deg jungle hillsides.

Outputs:
- `godot/assets/penguin-pass/models/pp_cliff_moss_b.gltf` (+ `.bin`)
- `tools/models/previews/pp_cliff_moss_b.png` (4-panel verification sheet)

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_cliff_moss_b.py"
Pass `--preview-only` to skip writing glTF/bin into `godot/assets/penguin-pass/`.
"""

from __future__ import annotations

import json
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import pp_cliff_moss as cliff_a  # read-only helper reuse

ROOT = cliff_a.ROOT
MODELS_DIR = cliff_a.MODELS_DIR
TEX_DIR = cliff_a.TEX_DIR
PREVIEW_DIR = cliff_a.PREVIEW_DIR

ASSET_ID = "pp_cliff_moss_b"
TEX_NAME = cliff_a.TEX_NAME
TEX_PATH = os.path.join(TEX_DIR, TEX_NAME)

SKIRT_DEPTH_M = 5.50
SKIRT_FLARE = 1.12
TARGET_ABOVE_GROUND_M = 8.10
SHARP_ANGLE_DEG = 38.0
TRI_BUDGET_MIN = 300
TRI_BUDGET_MAX = 800


def _build_shoulder_lobe(
    seed: int,
    radii: tuple[float, float, float],
    side_cuts: int,
    top_cuts: int,
    chip_cuts: int,
    taper_tilt: tuple[float, float],
    terrace_top: bool = True,
    terrace_tilt_jitter: float = 0.05,
    custom_planes: list[tuple[Vector, Vector]] | None = None,
    bevel_width: float = 0.13,
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bmesh.types.BMesh:
    return cliff_a.build_karst_lobe(
        seed=seed,
        radii=radii,
        side_cuts=side_cuts,
        top_cuts=top_cuts,
        chip_cuts=chip_cuts,
        taper_tilt=taper_tilt,
        terrace_top=terrace_top,
        terrace_tilt_jitter=terrace_tilt_jitter,
        custom_planes=custom_planes,
        bevel_width=bevel_width,
        bevel_min_angle_deg=34.0,
        offset=offset,
        rot_deg=rot_deg,
    )


def _paint_shoulder_vertex_colors(obj: bpy.types.Object) -> None:
    """Smooth continuous linear COLOR_0 emphasizing stepped mossy karst shoulder shelves.

    - Exposed steep karst walls read cleanly at weathered karst limestone `#546158`.
    - Broad upward-facing stepped karst terraces shift smoothly into velvety forest
      moss `#2F5934` so the descending shoulder benches read boldly from the saddle.
    - Cool humid shadow AO (`#254A54` bias) grounds overhangs, base collar, and
      `-5.50 m` buried bedrock skirt while remaining strictly >= 0.34 linear.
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
        is_chamfer = (not is_buried) and (poly.area <= bevel_thresh) and (fn.z > -0.10)
        edge_lift = 0.075 if is_chamfer else 0.0

        # Broad horizontal shoulder shelves collect rich forest moss (#2F5934)
        ledge_w = cliff_a.smoothstep(0.48, 0.80, fn.z)
        under_w = cliff_a.smoothstep(0.08, 0.58, -fn.z)

        for li in poly.loop_indices:
            vert = mesh.vertices[mesh.loops[li].vertex_index]
            co = vert.co
            h_norm = cliff_a.clamp(co.z / max(z_max, 1e-4), 0.0, 1.0)

            macro = cliff_a.fbm3_scalar(co.x * 0.25, co.y * 0.25, co.z * 0.22, 719.3)
            runoff_n = cliff_a.fbm3_scalar(co.x * 0.46, co.y * 0.46, co.z * 0.14, 881.7)

            # Exposed karst limestone walls stay clean and readable (~0.91..1.00 linear)
            rock_lum = 0.91 + 0.07 * h_norm + 0.05 * (macro - 0.5) + edge_lift
            r = rock_lum * 0.97
            g = rock_lum * 1.00
            b = rock_lum * 0.97

            # Velvety forest moss (#2F5934) across stepped karst terraces + gentle wall seepage
            above_fade = cliff_a.smoothstep(-0.05, 0.65, co.z)
            wall_seep = (
                0.20
                * (1.0 - ledge_w)
                * cliff_a.smoothstep(0.57, 0.83, runoff_n)
                * cliff_a.smoothstep(0.18, 0.66, h_norm)
                * (1.0 - under_w)
            )
            moss_w = cliff_a.clamp(
                (0.94 * ledge_w * (0.83 + 0.20 * macro) + wall_seep) * above_fade, 0.0, 0.95
            )

            moss_r = 0.37 + 0.05 * (macro - 0.5) + 0.03 * h_norm
            moss_g = 0.85 + 0.07 * (macro - 0.5) + 0.04 * h_norm
            moss_b = 0.41 + 0.05 * (macro - 0.5)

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
                d = cliff_a.clamp(-co.z / SKIRT_DEPTH_M, 0.0, 1.0)
                ao = 0.80 - 0.22 * (d ** 0.85)
                r *= ao * 0.86
                g *= ao * 0.95
                b *= ao * 1.02
            else:
                base_ao = (1.0 - cliff_a.smoothstep(0.0, 1.85, co.z)) * 0.18
                r *= 1.0 - base_ao * 1.12
                g *= 1.0 - base_ao * 0.92
                b *= 1.0 - base_ao * 0.82

            col_layer.data[li].color = (
                cliff_a.clamp(r, 0.34, 1.0),
                cliff_a.clamp(g, 0.44, 1.0),
                cliff_a.clamp(b, 0.38, 1.0),
                1.0,
            )


def build_cliff_moss_b(tex_path: str) -> bpy.types.Object:
    """Build HD `pp_cliff_moss_b`: 9-tier stepped cascading karst shoulder (~620-780 tris)."""
    lobes = [
        # 1. High left-centre karst crown shoulder (~8.1 m) — broad cleaved escarpment crest
        _build_shoulder_lobe(
            seed=701,
            radii=(2.85, 2.25, 8.20),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.09, 0.22),
            terrace_top=True,
            terrace_tilt_jitter=0.05,
            custom_planes=[
                # Sweeping asymmetric karst shoulder brow sloping down toward +X
                (Vector((0.80, -0.25, 7.15)), Vector((0.44, -0.18, 0.88))),
                # Subtle front-left escarpment bevel so crown reads sculptural rather than blocky
                (Vector((-1.35, -1.15, 6.95)), Vector((-0.42, -0.45, 0.79))),
                # Crisp steep left escarpment cleave
                (Vector((-2.25, -0.10, 5.20)), Vector((-0.88, -0.20, 0.43))),
            ],
            bevel_width=0.14,
            offset=(-2.00, 0.45, 0.0),
            rot_deg=(1.0, -2.0, 8.0),
        ),
        # 2. Upper-left shoulder buttress (~6.4 m) — steep stepped flank
        _build_shoulder_lobe(
            seed=719,
            radii=(2.45, 2.05, 6.50),
            side_cuts=7,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.10, 0.24),
            terrace_top=True,
            terrace_tilt_jitter=0.05,
            custom_planes=[
                (Vector((-1.35, -0.40, 5.55)), Vector((-0.52, -0.26, 0.81))),
            ],
            bevel_width=0.13,
            offset=(-3.40, -0.35, -0.05),
            rot_deg=(1.5, -1.5, 22.0),
        ),
        # 3. Upper-center broad karst terrace shelf (~5.9 m) — strong horizontal step below crown
        _build_shoulder_lobe(
            seed=733,
            radii=(3.00, 2.25, 6.00),
            side_cuts=7,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.09, 0.22),
            terrace_top=True,
            terrace_tilt_jitter=0.04,
            custom_planes=[
                (Vector((1.50, -0.35, 5.05)), Vector((0.48, -0.18, 0.86))),
            ],
            bevel_width=0.13,
            offset=(0.25, 0.55, -0.05),
            rot_deg=(-1.0, 2.0, -10.0),
        ),
        # 4. Mid-front projecting karst prow (~4.8 m)
        _build_shoulder_lobe(
            seed=751,
            radii=(2.75, 2.05, 4.90),
            side_cuts=7,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.10, 0.25),
            terrace_top=True,
            terrace_tilt_jitter=0.04,
            custom_planes=[
                (Vector((0.25, -1.40, 4.05)), Vector((0.20, -0.52, 0.83))),
            ],
            bevel_width=0.12,
            offset=(-1.35, -1.35, -0.08),
            rot_deg=(-1.0, 1.5, -14.0),
        ),
        # 5. Mid-right cascading shoulder bench (~4.3 m)
        _build_shoulder_lobe(
            seed=769,
            radii=(2.90, 2.15, 4.40),
            side_cuts=7,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.11, 0.26),
            terrace_top=True,
            terrace_tilt_jitter=0.04,
            custom_planes=[
                (Vector((1.55, -0.35, 3.55)), Vector((0.50, -0.22, 0.84))),
            ],
            bevel_width=0.12,
            offset=(2.25, 0.15, -0.08),
            rot_deg=(-1.0, 2.0, -24.0),
        ),
        # 6. Rear stepped counter-shoulder (~5.3 m) for dramatic 360-degree silhouette
        _build_shoulder_lobe(
            seed=787,
            radii=(2.95, 2.10, 5.35),
            side_cuts=7,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.09, 0.23),
            terrace_top=True,
            terrace_tilt_jitter=0.04,
            custom_planes=[
                (Vector((-0.20, 1.35, 4.45)), Vector((-0.22, 0.54, 0.81))),
            ],
            bevel_width=0.12,
            offset=(-0.40, 1.85, -0.06),
            rot_deg=(-1.5, -1.0, 162.0),
        ),
        # 7. Far-right sweeping lower shoulder apron (~2.9 m) — broadens horizontal shoulder sweep
        _build_shoulder_lobe(
            seed=809,
            radii=(2.90, 2.15, 2.95),
            side_cuts=6,
            top_cuts=1,
            chip_cuts=1,
            taper_tilt=(0.14, 0.30),
            terrace_top=True,
            terrace_tilt_jitter=0.04,
            bevel_width=0.11,
            offset=(4.00, -0.50, -0.08),
            rot_deg=(-1.0, 2.5, -34.0),
        ),
        # 8. Low front-right stepped talus shelf (~2.3 m)
        _build_shoulder_lobe(
            seed=823,
            radii=(2.65, 1.95, 2.35),
            side_cuts=6,
            top_cuts=1,
            chip_cuts=1,
            taper_tilt=(0.15, 0.33),
            terrace_top=True,
            terrace_tilt_jitter=0.04,
            bevel_width=0.10,
            offset=(1.25, -1.80, -0.08),
            rot_deg=(1.5, 1.5, -18.0),
        ),
        # 9. Low far-left heel buttress (~2.9 m) — grounds steep left flank cleanly
        _build_shoulder_lobe(
            seed=839,
            radii=(2.50, 2.00, 3.00),
            side_cuts=6,
            top_cuts=1,
            chip_cuts=1,
            taper_tilt=(0.14, 0.30),
            terrace_top=True,
            terrace_tilt_jitter=0.04,
            bevel_width=0.11,
            offset=(-3.85, 0.70, -0.08),
            rot_deg=(1.5, -1.5, 36.0),
        ),
    ]

    # Slice cleanly at Z = 0.0, scale above-ground height to exact TARGET_ABOVE_GROUND_M,
    # centre X/Y footprint, then extrude continuous flared -5.50 m buried bedrock skirts.
    for lobe in lobes:
        cliff_a._bisect_solid(lobe, Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, -1.0)))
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

    # Extrude buried -5.50 m bedrock skirts and combine watertight 2-manifold karst lobes
    combined = bmesh.new()
    for lobe in lobes:
        cliff_a._extrude_buried_skirt(lobe, ASSET_ID, SKIRT_DEPTH_M, SKIRT_FLARE)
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
    obj.data.materials.append(cliff_a._make_rock_material(tex_path))

    # Paint world-aligned UVs & smooth continuous karst/moss vertex colours BEFORE EdgeSplit
    cliff_a._assign_karst_uvs(obj)
    _paint_shoulder_vertex_colors(obj)
    obj.data.update()

    # Apply EDGE_SPLIT strictly on marked selective sharp creases so both Cycles previews
    # and glTF export preserve crisp geological arêtes & smooth continuous planes.
    es = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    es.use_edge_angle = False
    es.use_edge_sharp = True

    tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    print(f"built {ASSET_ID}: tris={tris}, sharp_creases={sharp_edges}")
    return obj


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

    pos = cliff_a._read_accessor(doc, blob, attrs["POSITION"])
    nrm = cliff_a._read_accessor(doc, blob, attrs["NORMAL"])
    col = cliff_a._read_accessor(doc, blob, attrs["COLOR_0"])[:, :3]
    idx = cliff_a._read_accessor(doc, blob, prim["indices"]).astype(np.int32).reshape(-1, 3)

    tris = int(idx.shape[0])
    verts = int(pos.shape[0])
    if not (TRI_BUDGET_MIN <= tris <= TRI_BUDGET_MAX):
        raise RuntimeError(
            f"{path}: triangles={tris} outside [{TRI_BUDGET_MIN}..{TRI_BUDGET_MAX}]"
        )

    c0_min, c0_max = float(col.min()), float(col.max())
    shells, inverted = cliff_a._check_closed_shells(pos, idx)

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


def render_verification_sheet(base_obj: bpy.types.Object, out_path: str) -> None:
    """Render 2x2 verification sheet (`tools/models/previews/pp_cliff_moss_b.png`):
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
        make_dup("p0_cliff", (0.0, 0.0, 0.0), -16.0),
        cliff_a._add_reference_post((post_x, -1.0, 0.0)),
    ]
    g0 = cliff_a._add_slope_plane(
        -36.0, 36.0, 36.0, lambda _x: 0.0, cliff_a._make_simple_mat("JungleFloor", floor_rgba), "Ground0"
    )
    cliff_a._render_panel(p0_objs, tmp_paths[0], pw, ph, elev_factor=0.22, clip_below_z0=True)
    for ob in p0_objs + [g0]:
        bpy.data.objects.remove(ob, do_unlink=True)

    # Panel 1: Rear/side 3/4 (145 deg yaw)
    p1_objs = [
        make_dup("p1_cliff", (0.0, 0.0, 0.0), 145.0),
        cliff_a._add_reference_post((post_x, -1.0, 0.0)),
    ]
    g1 = cliff_a._add_slope_plane(
        -36.0, 36.0, 36.0, lambda _x: 0.0, cliff_a._make_simple_mat("JungleFloor1", floor_rgba), "Ground1"
    )
    cliff_a._render_panel(p1_objs, tmp_paths[1], pw, ph, elev_factor=0.22, clip_below_z0=True)
    for ob in p1_objs + [g1]:
        bpy.data.objects.remove(ob, do_unlink=True)

    # Panel 2: Translucent Z=0 datum plane revealing -5.50 m buried bedrock skirt
    p2_cliff = make_dup("p2_cliff", (0.0, 0.0, 0.0), -16.0)
    p2_post = cliff_a._add_reference_post((post_x, -1.0, 0.0))
    p2_plane = cliff_a._add_slope_plane(
        -11.2,
        11.2,
        6.5,
        lambda _x: 0.0,
        cliff_a._make_simple_mat("DatumZ0", (0.12, 0.28, 0.14, 1.0), alpha=0.42),
        "DatumPlane",
    )
    p2_bar = cliff_a._add_datum_bar(
        -11.2,
        11.2,
        -6.45,
        lambda _x: 0.0,
        0.12,
        cliff_a._make_simple_mat("DatumWhite", (0.95, 0.98, 1.0, 1.0)),
        "DatumBar",
    )
    cliff_a._render_panel(
        [p2_cliff, p2_post, p2_plane], tmp_paths[2], pw, ph, elev_factor=0.14, clip_below_z0=False
    )
    for ob in (p2_cliff, p2_post, p2_plane, p2_bar):
        bpy.data.objects.remove(ob, do_unlink=True)

    # Panel 3: 35-degree steep jungle hillside grounding test
    tan35 = math.tan(math.radians(35.0))

    def slope_z(x: float) -> float:
        return -x * tan35

    p3_cliff = make_dup("p3_cliff", (0.0, 0.0, 0.0), -18.0)
    p3_plane = cliff_a._add_slope_plane(
        -11.6,
        11.6,
        6.5,
        slope_z,
        cliff_a._make_simple_mat("Slope35", (0.14, 0.30, 0.14, 1.0), alpha=0.60),
        "SlopePlane",
    )
    p3_bar = cliff_a._add_datum_bar(
        -11.6,
        11.6,
        -6.45,
        slope_z,
        0.13,
        cliff_a._make_simple_mat("SlopeYellow", (0.98, 0.86, 0.34, 1.0)),
        "SlopeBar",
    )
    cliff_a._render_panel(
        [p3_cliff, p3_plane], tmp_paths[3], pw, ph, elev_factor=0.14, clip_below_z0=False
    )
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
    if not os.path.isfile(TEX_PATH):
        raise RuntimeError(f"Missing required read-only shared texture: {TEX_PATH}")

    cliff_a.clear_scene()
    obj = build_cliff_moss_b(TEX_PATH)

    if do_export:
        gltf_path = export_gltf(obj)
        stats = inspect_gltf(gltf_path)
        print(f"exported {gltf_path}")
        print(json.dumps(stats, indent=2))

    preview_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    render_verification_sheet(obj, preview_path)
    print("PP_CLIFF_MOSS_B_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
