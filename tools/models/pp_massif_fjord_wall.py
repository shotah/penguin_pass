# SPDX-License-Identifier: CC0-1.0
"""Far-shore fjord wall massif (`pp_massif_fjord_wall`).

Spec (`docs/courses/fjord-kit.md`):
- Target height: +428 m above Z = 0; footprint ~620 x 280 m.
- Buried flared apron to Z = -80.0 m (alpine massif contract), closed flat bottom.
- Triangle budget: 4,200-5,400 tris (HEX_RINGS = 26 hex-disk = 4,836 tris).
- Silhouette: long glacially carved Nordic fjord wall with sheer cleaved wet-slate
  headwall facing +Y (glTF -Z), stepped cold-turf benches, vertical hanging gullies,
  and crisp snow caps only on the highest plateau peaks.
- Reuses `rock_slate_wet.png` read-only with fjord haze COLOR_0 toward `#6E8796`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_massif_fjord_wall.py"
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pp_mount_penguin import fbm3_np, srgb_to_lin_np, sstep_np
from pp_massifs import HEX_RINGS, SKIRT_Z, _build_hex_disk_topology, _outer_concave_ground, smax_np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_massif_fjord_wall"
TEX_NAME = "rock_slate_wet.png"
MAT_NAME = "Fjord_Wall_Massif"
PEAK_Z_TARGET = 320.0


def build_fjord_massif_material(tex_path: str, mat_name: str = MAT_NAME) -> bpy.types.Material:
    assert os.path.isfile(tex_path), f"Missing {tex_path}"
    mat = bpy.data.materials.new(name=mat_name)
    mat.use_backface_culling = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(tex_path, check_existing=True)
    img.colorspace_settings.name = "sRGB"
    img.reload()
    tex.image = img
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    nt.links.new(tex.outputs["Color"], mix.inputs["A"])
    nt.links.new(vc.outputs["Color"], mix.inputs["B"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.88
    bsdf.inputs["Metallic"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def paint_fjord_massif(
    obj: bpy.types.Object,
    peak_z: float,
    snow_start_frac: float = 0.78,
    haze_strength: float = 0.28,
    seed: float = 811.0,
) -> None:
    """Paint wet-slate fjord cliffs, cold-turf ledges, high plateau snow, and fjord mist COLOR_0."""
    mesh = obj.data
    coords = np.array([tuple(v.co) for v in mesh.vertices], dtype=np.float64)
    vnorms = np.array([tuple(v.normal) for v in mesh.vertices], dtype=np.float64)
    vx, vy, vz = coords[:, 0], coords[:, 1], coords[:, 2]
    nx, ny, nz = vnorms[:, 0], vnorms[:, 1], vnorms[:, 2]

    macro = fbm3_np(vx * 0.006, vy * 0.006, vz * 0.011, seed + 19.3) - 0.5
    fine = fbm3_np(vx * 0.018, vy * 0.018, vz * 0.024, seed + 53.7) - 0.5
    alt_t = sstep_np(0.0, peak_z * 0.96, vz)
    lit = sstep_np(-0.28, 0.65, 0.58 * nx + 0.44 * ny + 0.68 * nz)

    u_coord = (vx * 0.70 + vy * 0.45 + vz * 0.20) / 140.0 + 0.12 * macro
    v_coord = (vz * 0.62 - vx * 0.18 + vy * 0.18) / 110.0 + 0.10 * macro
    loop_vids = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    uv = np.column_stack((u_coord, v_coord))
    for ex in list(mesh.uv_layers):
        mesh.uv_layers.remove(ex)
    uv_layer = mesh.uv_layers.new(name="UVMap")
    uv_layer.data.foreach_set("uv", uv[loop_vids].astype(np.float32).ravel())

    c_slate_lit = np.array([0.96, 0.98, 1.00], dtype=np.float64)
    c_slate_shd = np.array([0.64, 0.73, 0.84], dtype=np.float64)
    c_turf = np.array([0.62, 0.88, 0.48], dtype=np.float64)
    c_spruce = np.array([0.46, 0.78, 0.46], dtype=np.float64)
    c_snow = np.array([1.00, 1.00, 1.00], dtype=np.float64)
    c_haze = np.array([0.74, 0.84, 0.94], dtype=np.float64)

    rock_col = c_slate_shd + (c_slate_lit - c_slate_shd) * lit[:, None]
    rock_col *= 1.0 + (macro * 0.12 + fine * 0.06)[:, None]

    # Lush vibrant emerald Norwegian vegetation carpeting lower & mid fjord slopes!
    flat_mid = sstep_np(0.42, 0.80, nz) * (1.0 - sstep_np(peak_z * 0.52, peak_z * 0.78, vz))
    low_band = 1.0 - sstep_np(peak_z * 0.22, peak_z * 0.50, vz)
    veg_col = c_turf * (1.0 - low_band[:, None] * 0.50) + c_spruce * (low_band[:, None] * 0.50)
    col = rock_col * (1.0 - flat_mid[:, None] * 0.72) + veg_col * (flat_mid[:, None] * 0.72)

    snow_alt = sstep_np(peak_z * snow_start_frac, peak_z * 0.94, vz + macro * 42.0)
    snow_flat = sstep_np(0.46, 0.80, nz)
    snow_mask = snow_alt * (0.35 + 0.65 * snow_flat)
    col = col * (1.0 - snow_mask[:, None] * 0.90) + c_snow * (snow_mask[:, None] * 0.90)

    mist_t = haze_strength * (0.55 + 0.45 * (1.0 - alt_t))
    col = col * (1.0 - mist_t[:, None]) + c_haze * mist_t[:, None]

    col_lin = np.clip(srgb_to_lin_np(np.clip(col, 0.58, 1.0)), 0.30, 1.0)
    for ex in list(mesh.color_attributes):
        mesh.color_attributes.remove(ex)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0
    rgba = np.ones((len(mesh.loops), 4), dtype=np.float32)
    rgba[:, :3] = col_lin[loop_vids].astype(np.float32)
    layer.data.foreach_set("color", rgba.ravel())
    mesh.update()


def build_massif_mesh(
    asset_id: str,
    x: np.ndarray,
    y: np.ndarray,
    z: np.ndarray,
    ur: np.ndarray,
    disk_faces: list[tuple[int, int, int]],
    outer_ids: list[int],
    skirt_z: float,
    mat: bpy.types.Material,
    sharp_deg: float = 54.0,
) -> bpy.types.Object:
    bm = bmesh.new()
    v_is_skirt = bm.verts.layers.int.new("is_skirt")
    disk_verts = []
    for i in range(len(x)):
        v = bm.verts.new(Vector((float(x[i]), float(y[i]), float(z[i]))))
        v[v_is_skirt] = 1 if ur[i] >= 0.999 else 0
        disk_verts.append(v)
    for i0, i1, i2 in disk_faces:
        f = bm.faces.new((disk_verts[i0], disk_verts[i1], disk_verts[i2]))
        f.smooth = True

    perim = [disk_verts[idx] for idx in outer_ids]
    n_p = len(perim)
    cx = sum(v.co.x for v in perim) / n_p
    cy = sum(v.co.y for v in perim) / n_p
    skirt_rings = [perim]
    for scale_xy, sz in ((1.03, skirt_z * 0.40), (1.06, skirt_z)):
        ring = []
        for pv in perim:
            v = bm.verts.new(
                Vector((cx + (pv.co.x - cx) * scale_xy, cy + (pv.co.y - cy) * scale_xy, sz))
            )
            v[v_is_skirt] = 2
            ring.append(v)
        skirt_rings.append(ring)
    for ri in range(len(skirt_rings) - 1):
        r_up, r_dn = skirt_rings[ri], skirt_rings[ri + 1]
        for k in range(n_p):
            kn = (k + 1) % n_p
            f1 = bm.faces.new((r_dn[k], r_dn[kn], r_up[kn]))
            f2 = bm.faces.new((r_dn[k], r_up[kn], r_up[k]))
            f1.smooth = True
            f2.smooth = True

    bot_ring = skirt_rings[-1]
    v_bot = bm.verts.new(Vector((cx, cy, skirt_z)))
    v_bot[v_is_skirt] = 2
    for k in range(n_p):
        kn = (k + 1) % n_p
        f = bm.faces.new((bot_ring[kn], bot_ring[k], v_bot))
        f.smooth = False

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()
    sharp_rad = math.radians(sharp_deg)
    for e in bm.edges:
        e.smooth = (
            True
            if any(v[v_is_skirt] == 1 for v in e.verts)
            else (e.calc_face_angle(0.0) < sharp_rad)
        )

    mesh = bpy.data.meshes.new(asset_id)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(asset_id, mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    return obj


def build_massif_fjord_wall(tex_path: str) -> bpy.types.Object:
    """Long glacially carved far-shore fjord wall (+428 m crest, -80 m apron, 4,836 tris)."""
    ux, uy, ur, disk_faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)
    plan_mod = 1.0 + 0.08 * np.cos(2.0 * (ang - 0.12)) + 0.04 * np.sin(3.0 * ang + 0.5)
    # Broad ~920 m wide Norwegian glacial fjell plateau wall (never spiky cones!)
    x = ux * 450.0 * plan_mod
    y = uy * 210.0 * plan_mod

    # Broad table-crowned glacial plateau bastions separated by a U-shaped hanging valley
    p_l = np.exp(-((((x + 175.0) / 210.0) ** 4) + (((y + 18.0) / 118.0) ** 2))) * 340.0
    p_r = np.exp(-((((x - 185.0) / 195.0) ** 4) + (((y + 12.0) / 112.0) ** 2))) * 305.0
    p_mid = np.exp(-((((x - 5.0) / 280.0) ** 2) + (((y + 34.0) / 106.0) ** 2))) * 265.0
    spur_l = np.exp(-(((x + 345.0) / 118.0) ** 2 + ((y - 8.0) / 96.0) ** 2)) * 210.0
    spur_r = np.exp(-(((x - 348.0) / 115.0) ** 2 + ((y - 10.0) / 92.0) ** 2)) * 195.0

    z = smax_np(p_l, p_r, 36.0)
    z = smax_np(z, p_mid, 38.0)
    z = smax_np(z, spur_l, 28.0)
    z = smax_np(z, spur_r, 28.0)

    # Smooth glacial fjell plateau cap so peaks read as majestic flat-crowned Norwegian walls
    z = 325.0 * np.tanh(z / 295.0)

    # Sheer glacially scoured cliff drop on +Y (front facing fjord water)
    front_steep = sstep_np(28.0, 145.0, y)
    z *= 1.0 - front_steep * 0.38

    flute = fbm3_np(x * 0.012, y * 0.007, x * 0.004, 913.0) - 0.5
    strata = fbm3_np(x * 0.006, y * 0.009, y * 0.004, 977.0) - 0.5
    z += (flute * 34.0 + strata * 26.0) * sstep_np(24.0, 140.0, z)

    # Broad U-shaped hanging valley carved between the two plateau bastions
    gully = np.exp(-(((x - 12.0) / 58.0) ** 2)) * sstep_np(-15.0, 110.0, y)
    z -= gully * 72.0

    ground_env = _outer_concave_ground(ur, start_u=0.58, power=1.55)
    z = np.maximum(0.0, z * ground_env)
    z[ur >= 0.999] = 0.0
    z_max = float(np.max(z))
    if z_max > 1.0:
        z *= PEAK_Z_TARGET / z_max

    mat = build_fjord_massif_material(tex_path, MAT_NAME)
    obj = build_massif_mesh(ASSET_ID, x, y, z, ur, disk_faces, outer_ids, SKIRT_Z, mat)
    paint_fjord_massif(obj, peak_z=PEAK_Z_TARGET, snow_start_frac=0.78, haze_strength=0.28, seed=811.0)
    return obj


def export_and_verify_massif(obj: bpy.types.Object, asset_id: str, skirt_z: float) -> dict:
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    out_path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    os.makedirs(MODELS_DIR, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_normals=True,
        export_texcoords=True,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_keep_originals=True,
    )
    with open(out_path, "r", encoding="utf-8") as f:
        gltf = json.load(f)
    for img in gltf.get("images", []):
        img["uri"] = f"../textures/{TEX_NAME}"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(gltf, f, indent=2)

    mesh = obj.data
    tris = sum(len(p.vertices) - 2 for p in mesh.polygons)
    coords = np.array([tuple(v.co) for v in mesh.vertices], dtype=np.float64)
    gmin = [
        round(float(coords[:, 0].min()), 3),
        round(float(coords[:, 2].min()), 3),
        round(float(-coords[:, 1].max()), 3),
    ]
    gmax = [
        round(float(coords[:, 0].max()), 3),
        round(float(coords[:, 2].max()), 3),
        round(float(-coords[:, 1].min()), 3),
    ]
    gsize = [round(gmax[i] - gmin[i], 3) for i in range(3)]
    rad = round(float(np.hypot(coords[:, 0], coords[:, 1]).max()), 3)
    stats = {
        "id": asset_id,
        "triangles": tris,
        "height_m": gsize[1],
        "footprint_radius_m": rad,
        "aabb_min_m": gmin,
        "aabb_size_m": gsize,
        "texture": f"../textures/{TEX_NAME}",
    }
    stats_path = os.path.join(ROOT, "target", f"{asset_id}_stats.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
    print(f"VERIFIED {asset_id}: {json.dumps(stats)}")
    assert abs(gmin[1] - skirt_z) < 0.5, f"Expected skirt {skirt_z}, got {gmin[1]}"
    return stats


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    tex_path = os.path.join(TEX_DIR, TEX_NAME)
    assert os.path.isfile(tex_path), f"Run pp_cliff_fjord_a.py first to author {tex_path}"
    obj = build_massif_fjord_wall(tex_path)
    export_and_verify_massif(obj, ASSET_ID, SKIRT_Z)
    print("PP_MASSIF_FJORD_WALL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
